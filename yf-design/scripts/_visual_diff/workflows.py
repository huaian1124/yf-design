"""yf-design 视觉回归工作流编排：目录级套件、多页 PDF 双层回归、历史趋势治理与基线晋升。"""
from __future__ import annotations

from datetime import datetime, timezone
import difflib
import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from typing import Any

from .metrics import (
    _RASTER_EXTS,
    _SKIP_DIR_NAMES,
    _load_ignore_file_rules,
    _parse_ignore_fingerprints,
    compare_images,
)
from .report_html import (
    _render_pdf_diff_report_html,
    _render_regression_history_html,
    _render_regression_report_html,
)


def _scan_raster_tree(root: Path, *, exclude_dir: Path | None = None) -> dict[str, Path]:
    """递归扫描目录内全部位图文件（忽略隐藏目录、_tmp 与输出目录本身），返回 POSIX 相对路径映射。"""
    root_res = root.resolve()
    excl_res = exclude_dir.resolve() if exclude_dir is not None else None
    found: dict[str, Path] = {}
    if not root_res.is_dir():
        return found

    for dirpath, dirnames, filenames in os.walk(root_res):
        cur = Path(dirpath).resolve()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith(".") or d in _SKIP_DIR_NAMES:
                continue
            cand = (cur / d).resolve()
            if excl_res is not None and (cand == excl_res or excl_res in cand.parents):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname.startswith("."):
                continue
            fpath = cur / fname
            if fpath.suffix.lower() not in _RASTER_EXTS:
                continue
            rel = fpath.relative_to(root_res).as_posix()
            found[rel] = fpath
    return found


def _safe_item_slug(idx: int, rel_path: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", rel_path).strip("._-")
    if not stem:
        stem = "image"
    return f"{idx:03d}_{stem[:48]}"


def compare_directories(
    baseline_dir: Path | str,
    current_dir: Path | str,
    out_dir: Path | str,
    *,
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    resize_mode: str = "pad",
    update_baseline: bool = False,
    palette_name: str = "warm-editorial",
    title: str = "视觉回归测试套件报告",
    ignore_regions: list[str | tuple[float, float, float, float] | dict[str, Any]] | None = None,
    ignore_fingerprints: set[str] | list[str] | str | Path | None = None,
    ignore_file: str | Path | None = None,
) -> dict[str, Any]:
    """目录级黄金基线视觉回归测试套件：递归配对、支持 glob 忽略区域/指纹静默、分类 PASS/FAIL/ADDED/MISSING 并输出看板。"""
    base_root = Path(baseline_dir).resolve()
    curr_root = Path(current_dir).resolve()
    out_root = Path(out_dir).resolve()
    if not base_root.is_dir():
        raise FileNotFoundError(f"基线目录不存在：{base_root}")
    if not curr_root.is_dir():
        raise FileNotFoundError(f"当前目录不存在：{curr_root}")

    file_ignore_rules = _load_ignore_file_rules(ignore_file)
    global_fp_set = _parse_ignore_fingerprints(ignore_fingerprints)

    heatmaps_dir = out_root / "heatmaps"
    assets_dir = out_root / "assets"
    heatmaps_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    base_map = _scan_raster_tree(base_root, exclude_dir=out_root)
    curr_map = _scan_raster_tree(curr_root, exclude_dir=out_root)
    all_keys = sorted(set(base_map.keys()) | set(curr_map.keys()))

    items: list[dict[str, Any]] = []
    updated_files: list[str] = []

    for idx, rel in enumerate(all_keys):
        slug = _safe_item_slug(idx, rel)
        b_path = base_map.get(rel)
        c_path = curr_map.get(rel)

        baseline_asset: str | None = None
        current_asset: str | None = None
        if b_path is not None:
            b_dst = assets_dir / f"{slug}_baseline{b_path.suffix.lower()}"
            shutil.copy2(b_path, b_dst)
            baseline_asset = f"assets/{b_dst.name}"
        if c_path is not None:
            c_dst = assets_dir / f"{slug}_current{c_path.suffix.lower()}"
            shutil.copy2(c_path, c_dst)
            current_asset = f"assets/{c_dst.name}"

        if b_path is not None and c_path is not None:
            base_digest = hashlib.sha256(b_path.read_bytes()).hexdigest()[:12]
            item_regions: list[Any] = list(ignore_regions or [])
            item_fps: set[str] = set(global_fp_set)
            rel_name = Path(rel).name
            for pat, cfg in file_ignore_rules.items():
                if fnmatch.fnmatch(rel, pat) or fnmatch.fnmatch(rel_name, pat):
                    rule_digest = str(cfg.get("baseline_digest") or "").strip().lower()
                    if rule_digest and rule_digest != base_digest:
                        continue
                    item_regions.extend(cfg.get("regions") or [])
                    item_fps.update(_parse_ignore_fingerprints(cfg.get("fingerprints") or []))

            hm_path = heatmaps_dir / f"{slug}_diff.png"
            cmp_res = compare_images(
                b_path,
                c_path,
                out_heatmap=hm_path,
                delta_e_threshold=delta_e_threshold,
                max_diff_ratio=max_diff_ratio,
                ignore_antialiasing=ignore_antialiasing,
                resize_mode=resize_mode,
                ignore_regions=item_regions or None,
                ignore_fingerprints=item_fps or None,
                page_key=rel,
                baseline_digest=base_digest,
            )
            status = "PASS" if cmp_res["ok"] else "FAIL"
            entry: dict[str, Any] = {
                "rel_path": rel,
                "status": status,
                "ok": bool(cmp_res["ok"]),
                "baseline_path": str(b_path),
                "current_path": str(c_path),
                "baseline_asset": baseline_asset,
                "current_asset": current_asset,
                "heatmap_path": cmp_res["heatmap_path"],
                "heatmap_rel": f"heatmaps/{hm_path.name}",
                "ssim": cmp_res["ssim"],
                "delta_e_mean": cmp_res["delta_e_mean"],
                "delta_e_p95": cmp_res["delta_e_p95"],
                "delta_e_max": cmp_res["delta_e_max"],
                "diff_pixels": cmp_res["diff_pixels"],
                "aa_pixels": cmp_res["aa_pixels"],
                "total_pixels": cmp_res["total_pixels"],
                "diff_ratio": cmp_res["diff_ratio"],
                "diff_pct": cmp_res["diff_pct"],
                "size_mismatch": cmp_res["size_mismatch"],
                "ignore_regions": cmp_res["ignore_regions"],
                "diff_regions": cmp_res["diff_regions"],
                "active_fingerprints": cmp_res["active_fingerprints"],
                "silenced_fingerprints": cmp_res["silenced_fingerprints"],
                "silenced_count": cmp_res["silenced_count"],
                "status_reason": cmp_res["status_reason"],
                "no_effective_region": cmp_res["no_effective_region"],
                "masked_pixels": cmp_res["masked_pixels"],
                "masked_ratio": cmp_res["masked_ratio"],
                "effective_pixels": cmp_res["effective_pixels"],
                "effective_diff_ratio": cmp_res["effective_diff_ratio"],
                "effective_diff_pct": cmp_res["effective_diff_pct"],
                "baseline_digest": cmp_res["baseline_digest"],
                "legacy_fingerprint_warnings": cmp_res["legacy_fingerprint_warnings"],
                "silenced_by_fingerprint": cmp_res["silenced_by_fingerprint"],
            }
            items.append(entry)
            if update_baseline and status == "FAIL":
                shutil.copy2(c_path, b_path)
                updated_files.append(rel)
        elif c_path is not None:
            items.append({
                "rel_path": rel,
                "status": "ADDED",
                "ok": True,
                "baseline_path": None,
                "current_path": str(c_path),
                "baseline_asset": None,
                "current_asset": current_asset,
                "heatmap_path": None,
                "heatmap_rel": None,
                "ssim": None,
                "delta_e_mean": None,
                "delta_e_p95": None,
                "delta_e_max": None,
                "diff_pixels": 0,
                "aa_pixels": 0,
                "total_pixels": 0,
                "diff_ratio": 0.0,
                "diff_pct": 0.0,
                "size_mismatch": False,
            })
            if update_baseline:
                dest = base_root / Path(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(c_path, dest)
                updated_files.append(rel)
        else:
            items.append({
                "rel_path": rel,
                "status": "MISSING",
                "ok": False,
                "baseline_path": str(b_path),
                "current_path": None,
                "baseline_asset": baseline_asset,
                "current_asset": None,
                "heatmap_path": None,
                "heatmap_rel": None,
                "ssim": None,
                "delta_e_mean": None,
                "delta_e_p95": None,
                "delta_e_max": None,
                "diff_pixels": 0,
                "aa_pixels": 0,
                "total_pixels": 0,
                "diff_ratio": 0.0,
                "diff_pct": 0.0,
                "size_mismatch": False,
            })

    # 强制按严重度降序排列：FAIL -> MISSING -> ADDED -> PASS（同类按差异占比降序/路径升序），确保阻断项置顶首屏
    _status_rank = {"FAIL": 0, "MISSING": 1, "ADDED": 2, "PASS": 3}
    items.sort(
        key=lambda it: (
            _status_rank.get(str(it.get("status", "PASS")), 9),
            -float(it.get("diff_ratio") or 0.0),
            str(it.get("rel_path", "")),
        )
    )

    total = len(items)
    passed = sum(1 for it in items if it["status"] == "PASS")
    failed = sum(1 for it in items if it["status"] == "FAIL")
    added = sum(1 for it in items if it["status"] == "ADDED")
    missing = sum(1 for it in items if it["status"] == "MISSING")
    compared_ssims = [float(it["ssim"]) for it in items if it.get("ssim") is not None]
    avg_ssim = round(sum(compared_ssims) / len(compared_ssims), 4) if compared_ssims else 1.0
    pass_rate = round((passed / total) * 100.0, 2) if total > 0 else 100.0
    ok = failed == 0 and missing == 0

    summary: dict[str, Any] = {
        "total": total,
        "passed": passed,
        "failed": failed,
        "added": added,
        "missing": missing,
        "pass_rate": pass_rate,
        "avg_ssim": avg_ssim,
    }

    report_json_path = out_root / "visual_regression_report.json"
    report_html_path = out_root / "visual_regression_report.html"

    html_doc = _render_regression_report_html(
        title=title,
        baseline_dir=base_root,
        current_dir=curr_root,
        summary=summary,
        items=items,
        palette_name=palette_name,
        delta_e_threshold=float(delta_e_threshold),
        max_diff_ratio=float(max_diff_ratio),
    )
    report_html_path.write_text(html_doc, encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": ok,
        "summary": summary,
        "items": items,
        "updated_files": updated_files,
        "report_json": str(report_json_path),
        "report_html": str(report_html_path),
    }
    report_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _extract_normalized_page_lines(page: Any) -> list[str]:
    """从 PyMuPDF 页面抽取规范化非空文本行，用于逐页文本回归比对。"""
    raw = str(page.get_text("text") or "")
    lines: list[str] = []
    for ln in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = re.sub(r"\s+", " ", ln).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def compare_pdfs(
    baseline_pdf: Path | str,
    current_pdf: Path | str,
    out_dir: Path | str,
    *,
    dpi: int = 150,
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    palette_name: str = "warm-editorial",
    title: str = "多页 PDF 视觉与文本回归报告",
) -> dict[str, Any]:
    """多页 PDF 视觉与文本双层回归引擎：逐页栅格化比对 + 文本层 unified_diff + 严重度置顶离线报告。"""
    base_path = Path(baseline_pdf).resolve()
    curr_path = Path(current_pdf).resolve()
    out_root = Path(out_dir).resolve()
    if not base_path.is_file():
        raise FileNotFoundError(f"基线 PDF 不存在：{base_path}")
    if not curr_path.is_file():
        raise FileNotFoundError(f"当前 PDF 不存在：{curr_path}")
    if dpi <= 0:
        raise ValueError(f"dpi 必须大于 0，当前为 {dpi}")

    import _common

    fitz = _common.import_pymupdf()
    base_doc = fitz.open(str(base_path))
    curr_doc = fitz.open(str(curr_path))
    try:
        base_pages = int(len(base_doc))
        curr_pages = int(len(curr_doc))
        if base_pages == 0:
            raise ValueError(f"基线 PDF 页数为 0：{base_path}")
        if curr_pages == 0:
            raise ValueError(f"当前 PDF 页数为 0：{curr_path}")

        pages_dir = out_root / "pages"
        heatmaps_dir = out_root / "heatmaps"
        pages_dir.mkdir(parents=True, exist_ok=True)
        heatmaps_dir.mkdir(parents=True, exist_ok=True)

        scale = float(dpi) / 72.0
        matrix = fitz.Matrix(scale, scale)
        total_pages = max(base_pages, curr_pages)
        pages_result: list[dict[str, Any]] = []

        for pnum in range(1, total_pages + 1):
            b_png: Path | None = None
            c_png: Path | None = None
            b_lines: list[str] = []
            c_lines: list[str] = []

            if pnum <= base_pages:
                b_page = base_doc[pnum - 1]
                b_png = pages_dir / f"base_p{pnum:03d}.png"
                b_page.get_pixmap(matrix=matrix, alpha=False).save(str(b_png))
                b_lines = _extract_normalized_page_lines(b_page)

            if pnum <= curr_pages:
                c_page = curr_doc[pnum - 1]
                c_png = pages_dir / f"curr_p{pnum:03d}.png"
                c_page.get_pixmap(matrix=matrix, alpha=False).save(str(c_png))
                c_lines = _extract_normalized_page_lines(c_page)

            if pnum > base_pages and c_png is not None:
                pages_result.append({
                    "page_num": pnum,
                    "status": "ADDED_PAGE",
                    "ok": False,
                    "baseline_png": None,
                    "current_png": str(c_png),
                    "baseline_rel": None,
                    "current_rel": f"pages/{c_png.name}",
                    "heatmap_path": None,
                    "heatmap_rel": None,
                    "ssim": None,
                    "diff_ratio": 0.0,
                    "diff_pct": 0.0,
                    "delta_e_p95": None,
                    "diff_pixels": 0,
                    "aa_pixels": 0,
                    "total_pixels": 0,
                    "visual_changed": True,
                    "text_changed": bool(c_lines),
                    "added_lines": c_lines[:30],
                    "removed_lines": [],
                    "text_diff_lines": [f"+ {ln}" for ln in c_lines[:30]],
                })
            elif pnum > curr_pages and b_png is not None:
                pages_result.append({
                    "page_num": pnum,
                    "status": "REMOVED_PAGE",
                    "ok": False,
                    "baseline_png": str(b_png),
                    "current_png": None,
                    "baseline_rel": f"pages/{b_png.name}",
                    "current_rel": None,
                    "heatmap_path": None,
                    "heatmap_rel": None,
                    "ssim": None,
                    "diff_ratio": 0.0,
                    "diff_pct": 0.0,
                    "delta_e_p95": None,
                    "diff_pixels": 0,
                    "aa_pixels": 0,
                    "total_pixels": 0,
                    "visual_changed": True,
                    "text_changed": bool(b_lines),
                    "added_lines": [],
                    "removed_lines": b_lines[:30],
                    "text_diff_lines": [f"- {ln}" for ln in b_lines[:30]],
                })
            else:
                assert b_png is not None and c_png is not None
                hm_path = heatmaps_dir / f"page_{pnum:03d}_diff.png"
                img_cmp = compare_images(
                    b_png,
                    c_png,
                    out_heatmap=hm_path,
                    delta_e_threshold=delta_e_threshold,
                    max_diff_ratio=max_diff_ratio,
                    ignore_antialiasing=ignore_antialiasing,
                )
                raw_udiff = list(
                    difflib.unified_diff(
                        b_lines,
                        c_lines,
                        fromfile=f"baseline/page_{pnum:03d}",
                        tofile=f"current/page_{pnum:03d}",
                        lineterm="",
                        n=1,
                    )
                )
                added_lines = [ln[1:] for ln in raw_udiff if ln.startswith("+") and not ln.startswith("+++")]
                removed_lines = [ln[1:] for ln in raw_udiff if ln.startswith("-") and not ln.startswith("---")]
                text_changed = bool(added_lines or removed_lines)
                visual_changed = not bool(img_cmp["ok"])
                status = "CHANGED" if (visual_changed or text_changed) else "IDENTICAL"
                pages_result.append({
                    "page_num": pnum,
                    "status": status,
                    "ok": status == "IDENTICAL",
                    "baseline_png": str(b_png),
                    "current_png": str(c_png),
                    "baseline_rel": f"pages/{b_png.name}",
                    "current_rel": f"pages/{c_png.name}",
                    "heatmap_path": img_cmp["heatmap_path"],
                    "heatmap_rel": f"heatmaps/{hm_path.name}",
                    "ssim": img_cmp["ssim"],
                    "diff_ratio": img_cmp["diff_ratio"],
                    "diff_pct": img_cmp["diff_pct"],
                    "delta_e_p95": img_cmp["delta_e_p95"],
                    "diff_pixels": img_cmp["diff_pixels"],
                    "aa_pixels": img_cmp["aa_pixels"],
                    "total_pixels": img_cmp["total_pixels"],
                    "visual_changed": visual_changed,
                    "text_changed": text_changed,
                    "added_lines": added_lines,
                    "removed_lines": removed_lines,
                    "text_diff_lines": raw_udiff[:30],
                })
    finally:
        base_doc.close()
        curr_doc.close()

    # 严格按严重度排序：CHANGED -> ADDED_PAGE -> REMOVED_PAGE -> IDENTICAL（同级按 page_num 升序）
    _pdf_rank = {"CHANGED": 0, "ADDED_PAGE": 1, "REMOVED_PAGE": 2, "IDENTICAL": 3}
    pages_result.sort(
        key=lambda item: (_pdf_rank.get(str(item["status"]), 9), int(item["page_num"]))
    )

    changed = sum(1 for x in pages_result if x["status"] == "CHANGED")
    added = sum(1 for x in pages_result if x["status"] == "ADDED_PAGE")
    removed = sum(1 for x in pages_result if x["status"] == "REMOVED_PAGE")
    identical = sum(1 for x in pages_result if x["status"] == "IDENTICAL")
    common_ssims = [float(x["ssim"]) for x in pages_result if x.get("ssim") is not None]
    avg_ssim = round(sum(common_ssims) / len(common_ssims), 4) if common_ssims else 1.0
    ok = bool(changed == 0 and added == 0 and removed == 0)

    summary: dict[str, Any] = {
        "baseline_pages": base_pages,
        "current_pages": curr_pages,
        "total_pages": len(pages_result),
        "changed": changed,
        "added": added,
        "removed": removed,
        "identical": identical,
        "avg_ssim": avg_ssim,
    }

    report_json_path = out_root / "pdf_diff_report.json"
    report_html_path = out_root / "pdf_diff_report.html"

    html_doc = _render_pdf_diff_report_html(
        title=title,
        baseline_pdf=base_path,
        current_pdf=curr_path,
        summary=summary,
        pages=pages_result,
        palette_name=palette_name,
        dpi=int(dpi),
        delta_e_threshold=float(delta_e_threshold),
        max_diff_ratio=float(max_diff_ratio),
    )
    report_html_path.write_text(html_doc, encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": ok,
        "baseline_pdf": str(base_path),
        "current_pdf": str(curr_path),
        "summary": summary,
        "pages": pages_result,
        "report_json": str(report_json_path),
        "report_html": str(report_html_path),
    }
    report_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def build_regression_history(
    history_dir: Path | str,
    out_dir: Path | str,
    *,
    suite_reports: list[Path | str] | None = None,
    title: str = "视觉回归跨版本趋势治理看板",
    palette_name: str = "warm-editorial",
) -> dict[str, Any]:
    """Reg-Suit / BackstopJS 级跨版本视觉回归趋势治理：归档多轮 suite/pdf-diff JSON，输出双折线 SVG 看板与高频抖动排行。"""
    hist_root = Path(history_dir).resolve()
    out_root = Path(out_dir).resolve()
    hist_root.mkdir(parents=True, exist_ok=True)
    out_root.mkdir(parents=True, exist_ok=True)

    archived_paths: list[str] = []
    if suite_reports:
        existing_runs = sorted(hist_root.glob("run_*.json"))
        next_idx = 1
        for fp in existing_runs:
            m = re.match(r"^run_(\d+)", fp.stem)
            if m:
                next_idx = max(next_idx, int(m.group(1)) + 1)
        ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        for src in suite_reports:
            src_p = Path(src).resolve()
            if not src_p.is_file():
                raise FileNotFoundError(f"视觉回归报告 JSON 不存在：{src_p}")
            dst_p = hist_root / f"run_{next_idx:04d}_{ts_slug}.json"
            shutil.copy2(src_p, dst_p)
            archived_paths.append(str(dst_p))
            next_idx += 1

    json_files = sorted(
        p for p in hist_root.glob("*.json")
        if p.name not in ("history_manifest.json", "baseline_audit_log.json")
    )

    runs: list[dict[str, Any]] = []
    asset_stats: dict[str, dict[str, Any]] = {}

    for idx, jf in enumerate(json_files, start=1):
        try:
            data = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict) or "summary" not in data:
            continue
        summary = data.get("summary") or {}
        if "items" in data and isinstance(data["items"], list):
            kind = "suite"
            items = data["items"]
            total_items = int(summary.get("total", len(items)))
            passed = int(summary.get("passed", sum(1 for x in items if x.get("status") == "PASS")))
            changed_count = sum(1 for x in items if str(x.get("status", "PASS")) != "PASS")
            pass_rate_pct = float(
                summary.get("pass_rate", round((passed / total_items) * 100.0, 2) if total_items else 100.0)
            )
            ssims = [float(x["ssim"]) for x in items if x.get("ssim") is not None]
            mean_ssim = float(
                summary.get("avg_ssim", round(sum(ssims) / len(ssims), 4) if ssims else 1.0)
            )
            des = [float(x["delta_e_mean"]) for x in items if x.get("delta_e_mean") is not None]
            mean_delta_e = round(sum(des) / len(des), 3) if des else 0.0
            for x in items:
                asset_key = str(x.get("rel_path") or "unknown")
                st = str(x.get("status") or "PASS")
                rec = asset_stats.setdefault(asset_key, {
                    "asset": asset_key,
                    "changed_runs": 0,
                    "total_seen": 0,
                    "min_ssim": 1.0,
                    "max_delta_e": 0.0,
                    "last_status": st,
                })
                rec["total_seen"] += 1
                rec["last_status"] = st
                if x.get("ssim") is not None:
                    rec["min_ssim"] = min(rec["min_ssim"], float(x["ssim"]))
                if x.get("delta_e_mean") is not None:
                    rec["max_delta_e"] = max(rec["max_delta_e"], float(x["delta_e_mean"]))
                if st != "PASS":
                    rec["changed_runs"] += 1
        elif "pages" in data and isinstance(data["pages"], list):
            kind = "pdf-diff"
            pages = data["pages"]
            total_items = int(summary.get("total_pages", len(pages)))
            identical = int(summary.get("identical", sum(1 for x in pages if x.get("status") == "IDENTICAL")))
            changed_count = sum(1 for x in pages if str(x.get("status", "IDENTICAL")) != "IDENTICAL")
            pass_rate_pct = round((identical / total_items) * 100.0, 2) if total_items else 100.0
            ssims = [float(x["ssim"]) for x in pages if x.get("ssim") is not None]
            mean_ssim = float(
                summary.get("avg_ssim", round(sum(ssims) / len(ssims), 4) if ssims else 1.0)
            )
            des = [float(x["delta_e_mean"]) for x in pages if x.get("delta_e_mean") is not None]
            mean_delta_e = round(sum(des) / len(des), 3) if des else 0.0
            pdf_name = Path(str(data.get("current_pdf") or "document.pdf")).name
            for x in pages:
                asset_key = f"{pdf_name}#p{int(x.get('page_num', 0))}"
                st = str(x.get("status") or "IDENTICAL")
                rec = asset_stats.setdefault(asset_key, {
                    "asset": asset_key,
                    "changed_runs": 0,
                    "total_seen": 0,
                    "min_ssim": 1.0,
                    "max_delta_e": 0.0,
                    "last_status": st,
                })
                rec["total_seen"] += 1
                rec["last_status"] = st
                if x.get("ssim") is not None:
                    rec["min_ssim"] = min(rec["min_ssim"], float(x["ssim"]))
                if x.get("delta_e_mean") is not None:
                    rec["max_delta_e"] = max(rec["max_delta_e"], float(x["delta_e_mean"]))
                if st != "IDENTICAL":
                    rec["changed_runs"] += 1
        else:
            continue

        runs.append({
            "run_index": len(runs) + 1,
            "label": jf.stem,
            "source_file": str(jf),
            "kind": kind,
            "total_items": total_items,
            "changed_count": changed_count,
            "pass_rate_pct": round(pass_rate_pct, 2),
            "mean_ssim": round(mean_ssim, 4),
            "mean_delta_e": round(mean_delta_e, 3),
        })

    top_flaky: list[dict[str, Any]] = []
    for rec in asset_stats.values():
        if rec["changed_runs"] > 0:
            rec["change_rate_pct"] = round((rec["changed_runs"] / max(1, rec["total_seen"])) * 100.0, 2)
            rec["min_ssim"] = round(float(rec["min_ssim"]), 4)
            rec["max_delta_e"] = round(float(rec["max_delta_e"]), 3)
            top_flaky.append(rec)
    top_flaky.sort(key=lambda r: (-int(r["changed_runs"]), -float(r["max_delta_e"]), str(r["asset"])))

    if len(runs) >= 2:
        delta_ssim = round(float(runs[-1]["mean_ssim"]) - float(runs[-2]["mean_ssim"]), 4)
        delta_pass_rate = round(float(runs[-1]["pass_rate_pct"]) - float(runs[-2]["pass_rate_pct"]), 2)
    else:
        delta_ssim = 0.0
        delta_pass_rate = 0.0

    dashboard_path = out_root / "history_dashboard.html"
    manifest_path = out_root / "history_manifest.json"

    html_doc = _render_regression_history_html(
        title=title,
        palette_name=palette_name,
        runs=runs,
        top_flaky=top_flaky,
        delta_ssim=delta_ssim,
        delta_pass_rate=delta_pass_rate,
    )
    dashboard_path.write_text(html_doc, encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": True,
        "title": title,
        "palette": palette_name,
        "history_dir": str(hist_root),
        "out_dir": str(out_root),
        "archived_reports": archived_paths,
        "run_count": len(runs),
        "delta_ssim": delta_ssim,
        "delta_pass_rate": delta_pass_rate,
        "latest_run": runs[-1] if runs else None,
        "top_flaky_assets": top_flaky,
        "runs": runs,
        "dashboard_html": str(dashboard_path),
        "manifest_json": str(manifest_path),
    }
    manifest_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def approve_visual_baseline(
    current_dir: Path | str,
    baseline_dir: Path | str,
    *,
    items: list[str] | None = None,
    reviewer: str = "design-lead",
    note: str = "",
) -> dict[str, Any]:
    """受控晋升视觉基线：拒绝同目录自覆写、原子归档旧基线至 .baseline_archive/<UTC_TIMESTAMP>/ 并追加结构化审批日志。"""
    curr_root = Path(current_dir).resolve()
    base_root = Path(baseline_dir).resolve()
    if curr_root == base_root:
        raise ValueError("安全拦截：current_dir 与 baseline_dir 不能指向同一目录。")
    if not curr_root.is_dir():
        raise FileNotFoundError(f"当前图像目录不存在：{curr_root}")

    base_root.mkdir(parents=True, exist_ok=True)
    curr_images = _scan_raster_tree(curr_root)

    if items is not None:
        normalized_items = [str(it).strip().replace("\\", "/") for it in items if str(it).strip()]
        target_rels: list[str] = []
        for rel in normalized_items:
            if rel not in curr_images:
                raise FileNotFoundError(f"指定的待晋升文件在 current_dir 中不存在：{rel}")
            if rel not in target_rels:
                target_rels.append(rel)
    else:
        target_rels = sorted(curr_images.keys())

    utc_now = datetime.now(timezone.utc)
    ts_slug = utc_now.strftime("%Y%m%dT%H%M%SZ")
    archive_base = base_root / ".baseline_archive"
    archive_dir = archive_base / ts_slug
    suffix_idx = 1
    while archive_dir.exists():
        archive_dir = archive_base / f"{ts_slug}_{suffix_idx:02d}"
        suffix_idx += 1

    approved_files: list[str] = []
    archived_files: list[str] = []
    for rel in target_rels:
        src_fp = curr_images[rel]
        dst_fp = base_root / rel
        if dst_fp.is_file():
            arch_fp = archive_dir / rel
            arch_fp.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(dst_fp, arch_fp)
            archived_files.append(rel)
        dst_fp.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_fp, dst_fp)
        approved_files.append(rel)

    audit_log_path = base_root / "baseline_audit_log.json"
    existing_entries: list[dict[str, Any]] = []
    if audit_log_path.is_file():
        try:
            loaded = json.loads(audit_log_path.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                existing_entries = loaded
        except Exception:
            existing_entries = []

    entry: dict[str, Any] = {
        "timestamp_utc": utc_now.isoformat(),
        "reviewer": str(reviewer or "design-lead").strip() or "design-lead",
        "note": str(note or "").strip(),
        "current_dir": str(curr_root),
        "baseline_dir": str(base_root),
        "approved_files": approved_files,
        "archived_files": archived_files,
        "archive_dir": str(archive_dir) if archived_files else None,
    }
    existing_entries.append(entry)
    audit_log_path.write_text(json.dumps(existing_entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "reviewer": entry["reviewer"],
        "note": entry["note"],
        "approved_count": len(approved_files),
        "archived_count": len(archived_files),
        "approved_files": approved_files,
        "archived_files": archived_files,
        "archive_dir": entry["archive_dir"],
        "audit_log": str(audit_log_path),
        "audit_entries": len(existing_entries),
    }
