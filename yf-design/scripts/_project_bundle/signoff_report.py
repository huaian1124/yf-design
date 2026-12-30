"""Artifact SHA-256 manifest computation and offline delivery signoff HTML renderer."""
from __future__ import annotations

import hashlib
import html as html_lib
import os
from pathlib import Path
from typing import Any

from _common import VERSION as _YF_VERSION

_PREFLIGHT_SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    "node_modules",
    ".yf-design-runtime",
    "audits",
    "_visual_diffs",
    "_tmp",
    "ui_audit",
})
_SIGNOFF_FILENAMES: frozenset[str] = frozenset({
    "delivery_signoff.html",
    "delivery_signoff.json",
})
_SIGNOFF_VERSION = f"v{_YF_VERSION}"


def _compute_artifact_manifest(dist_dir: Path | str) -> list[dict[str, Any]]:
    """计算交付目录所有正式产物的相对路径、字节数与 SHA-256 摘要（排除签发证明与临时文件）。"""
    root = Path(dist_dir).resolve()
    if not root.is_dir():
        return []

    manifest: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _PREFLIGHT_SKIP_DIRS
            and not d.lower().endswith("_ui_audit")
            and not d.startswith("_tmp")
        )
        cur = Path(dirpath)
        for fname in sorted(filenames):
            low = fname.lower()
            if low in _SIGNOFF_FILENAMES or low.startswith("delivery_signoff.") or low.startswith("_tmp"):
                continue
            fpath = cur / fname
            if not fpath.is_file():
                continue
            try:
                digest = hashlib.sha256()
                size = 0
                with fpath.open("rb") as fh:
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        size += len(chunk)
                        digest.update(chunk)
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            manifest.append({
                "path": rel,
                "bytes": size,
                "sha256": digest.hexdigest(),
            })
    manifest.sort(key=lambda item: item["path"])
    return manifest


def _format_byte_size(num_bytes: int) -> str:
    n = max(0, int(num_bytes))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _render_delivery_signoff_html(
    signoff_data: dict[str, Any],
    *,
    palette_name: str = "warm-editorial",
) -> str:
    """生成零 CDN、浅/深双模式离线交付签发证明 delivery_signoff.html。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    acc_hex = str(theme.get("accent") or "#B84A27")
    sem_tokens = palette_mod.build_semantic_tokens(acc_hex)
    light_vars = palette_mod.build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = palette_mod.build_mode_vars(sem_tokens["dark"], is_dark=True)

    status = str(signoff_data.get("signoff_status") or "REJECTED").upper()
    stamp_map = {
        "APPROVED": ("APPROVED · 准予交付", "status-pass"),
        "INCOMPLETE": ("INCOMPLETE · 检查不完整", "status-warn"),
        "REJECTED": ("REJECTED · 阻断拦截", "status-fail"),
    }
    stamp_label, stamp_cls = stamp_map.get(status, ("REJECTED · 阻断拦截", "status-fail"))

    issued_at = html_lib.escape(str(signoff_data.get("issued_at_utc") or ""))
    version = html_lib.escape(str(signoff_data.get("version") or _SIGNOFF_VERSION))
    pal_esc = html_lib.escape(str(signoff_data.get("palette") or palette_name))
    score = int(signoff_data.get("score") or 0)
    passed_dims = int(signoff_data.get("passed_dimensions") or 0)
    total_dims = int(signoff_data.get("total_dimensions") or 6)
    target_dir = html_lib.escape(str(signoff_data.get("out_dir") or ""))

    checks = signoff_data.get("checks") or {}
    brand_dna = checks.get("brand_dna") or {}
    placeholder_ck = checks.get("placeholder_leaks") or {}
    ui_apca = checks.get("ui_apca") or {}
    ui_render = checks.get("ui_render") or {}
    brand_comp = checks.get("brand_compliance") or {}
    pdf_ck = checks.get("pdf_integrity") or {}
    img_ck = checks.get("image_resolution") or {}
    vr_ck = checks.get("visual_regression") or {}

    def _card_status(flag: str) -> tuple[str, str]:
        if flag == "PASS":
            return ("PASS · 通过", "badge-pass")
        if flag == "WARN":
            return ("WARN · 提示", "badge-warn")
        if flag == "INCOMPLETE":
            return ("INCOMPLETE · 待补全", "badge-warn")
        if flag == "SKIP":
            return ("SKIP · 未启用", "badge-skip")
        return ("FAIL · 阻断", "badge-fail")

    dna_flag = "PASS" if brand_dna.get("ok") else "FAIL"
    dna_summary = (
        f"扫描 {int(brand_dna.get('scanned_files', 0))} 个文件，"
        f"一致性 {int(brand_dna.get('consistency_score', 0))}%，"
        f"泄漏 {int(brand_dna.get('error_count', 0))} 处"
    )

    ph_flag = "PASS" if placeholder_ck.get("ok") else "FAIL"
    ph_summary = (
        f"扫描 {int(placeholder_ck.get('scanned_files', 0))} 个文本文件，"
        f"占位符泄漏 {int(placeholder_ck.get('leak_count', 0))} 处"
    )

    if ui_render.get("enabled"):
        if int(ui_render.get("rendered_pages", 0)) == 0 or ui_render.get("incomplete"):
            ui_flag = "INCOMPLETE"
        elif ui_apca.get("ok") and ui_render.get("ok"):
            ui_flag = "PASS"
        else:
            ui_flag = "FAIL"
        ui_summary = (
            f"静态 HTML {int(ui_apca.get('html_scanned', 0))} 份，"
            f"真渲染 {int(ui_render.get('rendered_pages', 0))} 页，"
            f"渲染错误 {int(ui_render.get('error_count', 0))}"
        )
    else:
        ui_flag = "PASS" if ui_apca.get("ok") else "FAIL"
        ui_summary = (
            f"静态 HTML {int(ui_apca.get('html_scanned', 0))} 份，"
            f"错误 {int(ui_apca.get('ui_error_count', 0))}，未启用真渲染"
        )

    if not brand_comp or not brand_comp.get("enabled", False):
        bc_flag = "SKIP"
        bc_summary = "已通过参数跳过多媒介品牌合规巡检"
    elif brand_comp.get("skipped"):
        bc_flag = "WARN"
        bc_summary = str(brand_comp.get("reason") or "无可检多媒介文件")
    elif brand_comp.get("incomplete"):
        bc_flag = "INCOMPLETE"
        bc_summary = (
            f"成功 {int(brand_comp.get('succeeded_files', 0))} / "
            f"失败 {int(brand_comp.get('failed_files', 0))}，"
            f"评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )
    elif int(brand_comp.get("p0_count", 0)) > 0:
        bc_flag = "FAIL"
        bc_summary = (
            f"P0 阻断 {int(brand_comp.get('p0_count', 0))} 项，"
            f"评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )
    else:
        bc_flag = "PASS" if brand_comp.get("deliverable", True) else "WARN"
        bc_summary = (
            f"成功 {int(brand_comp.get('succeeded_files', 0))} 份，"
            f"P0 0 项，评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )

    media_ok = bool(pdf_ck.get("ok", True)) and bool(img_ck.get("ok", True))
    media_flag = "PASS" if media_ok else "FAIL"
    media_summary = (
        f"PDF {int(pdf_ck.get('valid_pdfs', 0))}/{int(pdf_ck.get('scanned_pdfs', 0))} 正常，"
        f"位图 {int(img_ck.get('valid_images', 0))}/{int(img_ck.get('scanned_images', 0))} 正常"
    )

    if not vr_ck:
        vr_flag = "SKIP"
        vr_summary = "未提供黄金基线目录（--baseline-dir）"
    else:
        vr_sum = vr_ck.get("summary") or {}
        vr_fail = int(vr_sum.get("failed", 0))
        vr_miss = int(vr_sum.get("missing", 0))
        vr_no_eff = int(vr_ck.get("no_effective_region_count", 0))
        vr_flag = "FAIL" if (vr_fail > 0 or vr_miss > 0 or vr_no_eff > 0) else "PASS"
        vr_summary = f"FAIL {vr_fail}，MISSING {vr_miss}，全遮罩无效区 {vr_no_eff}"

    dim_cards = [
        ("色彩与品牌 DNA", dna_flag, dna_summary),
        ("占位符清零", ph_flag, ph_summary),
        ("UI 审美与渲染", ui_flag, ui_summary),
        ("品牌多媒介合规", bc_flag, bc_summary),
        ("PDF / 位图完整度", media_flag, media_summary),
        ("视觉回归基线", vr_flag, vr_summary),
    ]
    skip_dims = sum(1 for _, fl, _ in dim_cards if fl == "SKIP")
    active_dims = len(dim_cards) - skip_dims
    active_passed = sum(1 for _, fl, _ in dim_cards if fl == "PASS")
    dims_display = (
        f"{active_passed} / {active_dims}（跳过 {skip_dims} 项）"
        if skip_dims > 0
        else f"{passed_dims} / {total_dims}"
    )
    cards_html_parts: list[str] = []
    for label, flag, desc in dim_cards:
        badge_text, badge_cls = _card_status(flag)
        cards_html_parts.append(
            f'<article class="dim-card">'
            f'<div class="dim-card-head">'
            f'<h3 class="dim-title">{html_lib.escape(label)}</h3>'
            f'<span class="badge {badge_cls}">{html_lib.escape(badge_text)}</span>'
            f'</div>'
            f'<p class="dim-desc">{html_lib.escape(desc)}</p>'
            f'</article>'
        )
    pdf_pub_ck = checks.get("pdf_pub_audit") or {}
    if pdf_pub_ck.get("enabled"):
        pp_err = int(pdf_pub_ck.get("error_count", 0))
        pp_warn = int(pdf_pub_ck.get("warning_count", 0))
        pp_audited = int(pdf_pub_ck.get("audited_pdfs", 0))
        pp_min_score = int(pdf_pub_ck.get("min_score", 0))
        pp_min_grade = str(pdf_pub_ck.get("min_grade") or "N/A")
        if pdf_pub_ck.get("incomplete") and pp_err == 0:
            pp_flag = "INCOMPLETE"
        elif pdf_pub_ck.get("ok"):
            pp_flag = "PASS"
        else:
            pp_flag = "FAIL"
        pp_summary_html = (
            f"检验 {pp_audited} 份，最低评分 {pp_min_score} ({html_lib.escape(pp_min_grade)})，"
            f'<span class="nowrap">Error {pp_err} / Warning {pp_warn}</span>'
        )
        pp_links_parts: list[str] = []
        for rep in pdf_pub_ck.get("reports") or []:
            rep_file = html_lib.escape(str(rep.get("file") or ""))
            rep_href_raw = str(rep.get("report_html") or "").strip()
            rep_score = int(rep.get("score", 0))
            rep_grade = html_lib.escape(str(rep.get("grade") or "N/A"))
            if rep_href_raw:
                rep_href = html_lib.escape(rep_href_raw)
                pp_links_parts.append(
                    f'<li><a href="{rep_href}">{rep_file}（{rep_score} / {rep_grade}）</a></li>'
                )
            else:
                pp_links_parts.append(f"<li>{rep_file}（未生成报告）</li>")
        pp_extra = f'<ul class="dim-links">{"".join(pp_links_parts)}</ul>' if pp_links_parts else ""
        pp_badge_text, pp_badge_cls = _card_status(pp_flag)
        cards_html_parts.append(
            f'<article class="dim-card">'
            f'<div class="dim-card-head">'
            f'<h3 class="dim-title">PDF 出版质量预检（7 维）</h3>'
            f'<span class="badge {pp_badge_cls}">{html_lib.escape(pp_badge_text)}</span>'
            f'</div>'
            f'<p class="dim-desc">{pp_summary_html}</p>'
            f'{pp_extra}'
            f'</article>'
        )
        active_dims += 1
        if pp_flag == "PASS":
            active_passed += 1
        dims_display = (
            f"{active_passed} / {active_dims}（跳过 {skip_dims} 项）"
            if skip_dims > 0
            else f"{passed_dims} / {total_dims}"
        )
    dims_matrix_heading = "七维核查卡片矩阵" if pdf_pub_ck.get("enabled") else "六维核查卡片矩阵"
    cards_html = "\n".join(cards_html_parts)

    manifest = signoff_data.get("artifact_manifest") or []
    rows_html_parts: list[str] = []
    for item in manifest:
        p_esc = html_lib.escape(str(item.get("path") or ""))
        sz_esc = html_lib.escape(_format_byte_size(int(item.get("bytes") or 0)))
        h_esc = html_lib.escape(str(item.get("sha256") or ""))
        rows_html_parts.append(
            f"<tr>"
            f'<td data-label="产物路径" class="col-path"><code>{p_esc}</code></td>'
            f'<td data-label="文件大小" class="col-size">{sz_esc}</td>'
            f'<td data-label="SHA-256 存证摘要" class="col-hash"><code>{h_esc}</code></td>'
            f"</tr>"
        )
    if not rows_html_parts:
        rows_html_parts.append(
            '<tr><td data-label="存证状态" colspan="3" class="empty-row">当前交付目录无正式产物文件可存证。</td></tr>'
        )
    rows_html = "\n".join(rows_html_parts)

    blocking_list = signoff_data.get("blocking_errors") or []
    warnings_list = signoff_data.get("warnings") or []
    issues_section = ""
    if blocking_list or warnings_list:
        b_items = "".join(f'<li class="issue-block">{html_lib.escape(str(x))}</li>' for x in blocking_list)
        w_items = "".join(f'<li class="issue-warn">{html_lib.escape(str(x))}</li>' for x in warnings_list)
        issues_section = (
            '<section class="section-block" aria-labelledby="issues-heading">'
            '<h2 id="issues-heading">阻断与提示明细</h2>'
            f'<ul class="issue-list">{b_items}{w_items}</ul>'
            '</section>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>交付签发证明 · {stamp_label}</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: {light_vars["--bg"]};
    --surface: {light_vars["--surface"]};
    --fg: {light_vars["--fg"]};
    --muted: {light_vars["--fg-sec"]};
    --border: {light_vars["--border"]};
    --accent: {light_vars["--accent"]};
    --pass-bg: {light_vars["--pass-bg"]};
    --pass-fg: {light_vars["--pass-fg"]};
    --pass-bd: {light_vars["--pass-fg"]};
    --warn-bg: {light_vars["--warn-bg"]};
    --warn-fg: {light_vars["--warn-fg"]};
    --warn-bd: {light_vars["--warn-fg"]};
    --fail-bg: {light_vars["--fail-bg"]};
    --fail-fg: {light_vars["--fail-fg"]};
    --fail-bd: {light_vars["--fail-fg"]};
    --skip-bg: {light_vars["--surface-alt"]};
    --skip-fg: {light_vars["--fg-sec"]};
    --skip-bd: {light_vars["--border-strong"]};
    --shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
  }}
  @media (prefers-color-scheme: dark) {{
    :root:not([data-theme="light"]) {{
      --bg: {dark_vars["--bg"]};
      --surface: {dark_vars["--surface"]};
      --fg: {dark_vars["--fg"]};
      --muted: {dark_vars["--fg-sec"]};
      --border: {dark_vars["--border"]};
      --accent: {dark_vars["--accent"]};
      --pass-bg: {dark_vars["--pass-bg"]};
      --pass-fg: {dark_vars["--pass-fg"]};
      --pass-bd: {dark_vars["--pass-fg"]};
      --warn-bg: {dark_vars["--warn-bg"]};
      --warn-fg: {dark_vars["--warn-fg"]};
      --warn-bd: {dark_vars["--warn-fg"]};
      --fail-bg: {dark_vars["--fail-bg"]};
      --fail-fg: {dark_vars["--fail-fg"]};
      --fail-bd: {dark_vars["--fail-fg"]};
      --skip-bg: {dark_vars["--surface-alt"]};
      --skip-fg: {dark_vars["--fg-sec"]};
      --skip-bd: {dark_vars["--border-strong"]};
      --shadow: 0 4px 16px rgba(0, 0, 0, 0.28);
    }}
  }}
  :root[data-theme="dark"] {{
    color-scheme: dark;
    --bg: {dark_vars["--bg"]};
    --surface: {dark_vars["--surface"]};
    --fg: {dark_vars["--fg"]};
    --muted: {dark_vars["--fg-sec"]};
    --border: {dark_vars["--border"]};
    --accent: {dark_vars["--accent"]};
    --pass-bg: {dark_vars["--pass-bg"]};
    --pass-fg: {dark_vars["--pass-fg"]};
    --pass-bd: {dark_vars["--pass-fg"]};
    --warn-bg: {dark_vars["--warn-bg"]};
    --warn-fg: {dark_vars["--warn-fg"]};
    --warn-bd: {dark_vars["--warn-fg"]};
    --fail-bg: {dark_vars["--fail-bg"]};
    --fail-fg: {dark_vars["--fail-fg"]};
    --fail-bd: {dark_vars["--fail-fg"]};
    --skip-bg: {dark_vars["--surface-alt"]};
    --skip-fg: {dark_vars["--fg-sec"]};
    --skip-bd: {dark_vars["--border-strong"]};
    --shadow: 0 4px 16px rgba(0, 0, 0, 0.28);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; padding: 0; background: var(--bg); color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    line-height: 1.55; -webkit-font-smoothing: antialiased; overflow-x: clip;
  }}
  .nowrap {{ white-space: nowrap; }}
  code {{ overflow-wrap: anywhere; word-break: break-all; font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 0.83rem; }}
  .page {{ max-width: 1080px; margin: 0 auto; padding: 24px 16px 48px; }}
  .hero {{ background: var(--surface); border: 1px solid var(--border); border-radius: 14px; padding: 24px 20px; box-shadow: var(--shadow); }}
  .hero-top {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 16px; }}
  .eyebrow {{ font-size: 0.875rem; font-weight: 600; color: var(--muted); letter-spacing: 0.04em; margin: 0; }}
  .theme-btn {{ appearance: none; background: var(--bg); color: var(--fg); border: 1px solid var(--border); border-radius: 8px; padding: 8px 14px; min-height: 36px; min-width: 88px; font-size: 0.875rem; font-weight: 600; cursor: pointer; }}
  .theme-btn:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
  .stamp {{ display: inline-block; max-width: 100%; padding: 10px 18px; border-radius: 10px; border: 2px solid currentColor; font-size: 1.05rem; font-weight: 700; letter-spacing: 0.03em; margin-bottom: 14px; overflow-wrap: anywhere; }}
  .status-pass {{ background: var(--pass-bg); color: var(--pass-fg); border-color: var(--pass-bd); }}
  .status-warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .status-fail {{ background: var(--fail-bg); color: var(--fail-fg); border-color: var(--fail-bd); }}
  h1 {{ font-size: 1.75rem; line-height: 1.25; margin: 0 0 12px; letter-spacing: -0.01em; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; margin-top: 16px; padding-top: 16px; border-top: 1px solid var(--border); }}
  @media (max-width: 640px) {{ .meta-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
  .meta-item {{ min-width: 0; }}
  .meta-label {{ display: block; font-size: 0.8rem; color: var(--muted); margin-bottom: 2px; }}
  .meta-value {{ font-size: 0.95rem; font-weight: 600; overflow-wrap: anywhere; word-break: break-all; }}
  .section-block {{ margin-top: 28px; }}
  h2 {{ font-size: 1.25rem; margin: 0 0 14px; line-height: 1.3; }}
  .dim-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr)); gap: 14px; }}
  .dim-card {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 16px; box-shadow: var(--shadow); }}
  .dim-card-head {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 8px; }}
  .dim-title {{ font-size: 1rem; margin: 0; line-height: 1.35; }}
  .dim-desc {{ margin: 0; font-size: 0.9rem; color: var(--muted); }}
  .dim-links {{ margin: 10px 0 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; font-size: 0.85rem; }}
  .dim-links a {{ color: var(--fg); text-decoration: underline; text-decoration-color: var(--accent); text-underline-offset: 2px; overflow-wrap: anywhere; }}
  .dim-links a:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
  .badge {{ display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.78rem; font-weight: 700; border: 1px solid transparent; white-space: nowrap; }}
  .badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); border-color: var(--pass-bd); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); border-color: var(--fail-bd); }}
  .badge-skip {{ background: var(--skip-bg); color: var(--skip-fg); border-color: var(--skip-bd); }}
  .issue-list {{ margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 8px; }}
  .issue-list li {{ padding: 10px 14px; border-radius: 8px; border: 1px solid var(--border); font-size: 0.9rem; word-break: break-word; }}
  .issue-block {{ background: var(--fail-bg); color: var(--fail-fg); border-color: var(--fail-bd); }}
  .issue-warn {{ background: var(--warn-bg); color: var(--warn-fg); border-color: var(--warn-bd); }}
  .table-wrap {{ background: var(--surface); border: 1px solid var(--border); border-radius: 12px; overflow: hidden; box-shadow: var(--shadow); }}
  table {{ width: 100%; border-collapse: collapse; table-layout: fixed; }}
  th, td {{ padding: 12px 14px; text-align: left; border-bottom: 1px solid var(--border); vertical-align: top; font-size: 0.88rem; }}
  thead th {{ background: var(--bg); font-weight: 700; color: var(--fg); }}
  .col-path {{ width: 34%; word-break: break-word; }}
  .col-size {{ width: 14%; white-space: nowrap; }}
  .col-hash {{ width: 52%; word-break: break-all; }}
  tbody tr:last-child td {{ border-bottom: none; }}
  .empty-row {{ color: var(--muted); text-align: center; }}
  .signoff-footer {{ margin-top: 28px; font-size: 0.85rem; color: var(--muted); }}
  @media (max-width: 640px) {{
    .page {{ padding: 16px 12px 36px; }}
    .hero {{ padding: 18px 14px; }}
    h1 {{ font-size: 1.45rem; }}
    table, thead, tbody, tr, td {{ display: block; width: 100%; }}
    thead {{ display: none; }}
    tbody tr {{ padding: 12px 14px; border-bottom: 1px solid var(--border); }}
    tbody tr:last-child {{ border-bottom: none; }}
    td {{ border-bottom: none; padding: 4px 0; width: 100%; }}
    .col-path, .col-size, .col-hash {{ width: 100%; white-space: normal; word-break: break-all; }}
    td::before {{ content: attr(data-label); display: block; font-size: 0.78rem; font-weight: 700; color: var(--muted); margin-bottom: 2px; }}
  }}
</style>
</head>
<body>
<main class="page">
  <header class="hero">
    <div class="hero-top">
      <p class="eyebrow">YF-DESIGN 企业级交付签发证明</p>
      <button type="button" class="theme-btn" id="themeToggle" aria-label="切换浅色或深色主题">切换主题</button>
    </div>
    <div class="stamp {stamp_cls}">{html_lib.escape(stamp_label)}</div>
    <h1>交付签发核验报告</h1>
    <div class="meta-grid">
      <div class="meta-item"><span class="meta-label">UTC 签发时间</span><span class="meta-value">{issued_at}</span></div>
      <div class="meta-item"><span class="meta-label">签发版本</span><span class="meta-value">{version}</span></div>
      <div class="meta-item"><span class="meta-label">通过维度</span><span class="meta-value">{dims_display}</span></div>
      <div class="meta-item"><span class="meta-label">综合评分</span><span class="meta-value">{score} / 100</span></div>
      <div class="meta-item"><span class="meta-label">品牌色板</span><span class="meta-value">{pal_esc}</span></div>
      <div class="meta-item"><span class="meta-label">产物存证数</span><span class="meta-value">{len(manifest)}</span></div>
    </div>
  </header>
  <section class="section-block" aria-labelledby="dims-heading">
    <h2 id="dims-heading">{dims_matrix_heading}</h2>
    <div class="dim-grid">{cards_html}</div>
  </section>
  {issues_section}
  <section class="section-block" aria-labelledby="manifest-heading">
    <h2 id="manifest-heading">交付产物 SHA-256 存证清单</h2>
    <div class="table-wrap">
      <table>
        <thead><tr><th class="col-path">产物路径</th><th class="col-size">文件大小</th><th class="col-hash">SHA-256 存证摘要</th></tr></thead>
        <tbody>{rows_html}</tbody>
      </table>
    </div>
  </section>
  <footer class="signoff-footer">目标目录：<code>{target_dir}</code> · 本报告完全离线渲染，零外部 CDN 依赖。</footer>
</main>
<script>
(function () {{
  var root = document.documentElement;
  var btn = document.getElementById("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", function () {{
    var cur = root.getAttribute("data-theme");
    if (cur === "dark") root.setAttribute("data-theme", "light");
    else if (cur === "light") root.setAttribute("data-theme", "dark");
    else {{
      var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      root.setAttribute("data-theme", prefersDark ? "light" : "dark");
    }}
  }});
}})();
</script>
</body>
</html>
"""
