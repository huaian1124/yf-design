"""yf-design 单文件离线交互式交付审阅看板生成器（零外部 CDN、零 Tailwind、浅/深双模式 OKLCH 语义令牌）。"""
from __future__ import annotations

import argparse
from datetime import datetime
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import (
    _parse_hex,
    build_poster_palette,
    build_semantic_tokens,
    contrast_ratio,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
)

SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    ".yf-design-runtime",
    "node_modules",
})
DOC_EXTS: frozenset[str] = frozenset({".docx", ".pdf", ".tex", ".xlsx"})
VISUAL_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg", ".psd"})
INLINE_IMG_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg"})
PAGE_EXTS: frozenset[str] = frozenset({".html"})
REPORT_EXTS: frozenset[str] = frozenset({".json"})
PAGE_SLICE_RE = re.compile(r"^page-\d+\.(?:png|jpe?g|webp)$", re.IGNORECASE)
RASTER_IMG_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_CORE_CARDS_PER_SECTION = 10


def _should_skip_dir(dirname: str) -> bool:
    low = dirname.lower()
    return dirname in SKIP_DIRS or low.endswith("_ui_audit") or low == "ui_audit"


def _is_aux_visual(rel_display: str, filename: str) -> bool:
    """识别逐页过程切片图（preview_*_pages / *_pages / *_visual_audit 下的 page-XX.png）以及 latex/ 子目录编译副本图。"""
    parent_parts = [p.lower() for p in Path(rel_display).parts[:-1]]
    if "latex" in parent_parts:
        return True
    if not PAGE_SLICE_RE.match(filename):
        return False
    return any(
        p.endswith("_pages") or p.startswith("preview_") or p.endswith("_visual_audit") or p == "pages_preview"
        for p in parent_parts
    )


def _probe_image_size(path: Path) -> tuple[int, int] | None:
    """极快读取位图宽高（不解码像素），用于识别纵向多页长图缩略图。"""
    try:
        from PIL import Image
        with Image.open(path) as img:
            w, h = img.size
            if w > 0 and h > 0:
                return int(w), int(h)
    except Exception:
        return None
    return None


def _ensure_contrast_all(
    fg_hex: str,
    bg_hexes: tuple[str, ...],
    *,
    dark_bg: bool,
    min_ratio: float = 4.85,
) -> str:
    """沿 OKLCH 亮度轴微调前景色，确保对所有目标背景均满足 WCAG 对比度且零 Tailwind 原值。"""
    bgs = [_parse_hex(b) for b in bg_hexes]
    cand = nudge_away_from_tailwind(fg_hex)
    if min(contrast_ratio(_parse_hex(cand), bg) for bg in bgs) >= min_ratio:
        return cand
    L, C, h = hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(34):
        L = max(0.04, min(0.97, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if min(contrast_ratio(_parse_hex(trial), bg) for bg in bgs) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def _ensure_contrast(fg_hex: str, bg_hex: str, *, dark_bg: bool, min_ratio: float = 4.65) -> str:
    """沿 OKLCH 亮度轴微调前景色，确保对目标背景满足 WCAG ≥4.65:1 且零 Tailwind 原值。"""
    cand = nudge_away_from_tailwind(fg_hex)
    if contrast_ratio(_parse_hex(cand), _parse_hex(bg_hex)) >= min_ratio:
        return cand
    L, C, h = hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(30):
        L = max(0.04, min(0.97, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if contrast_ratio(_parse_hex(trial), _parse_hex(bg_hex)) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def _human_size(num_bytes: int) -> str:
    size = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024.0 or unit == "GB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{num_bytes} B"


def _rel_href(target: Path, base_dir: Path) -> str:
    resolved_target = target.resolve()
    try:
        rel = os.path.relpath(str(resolved_target), str(base_dir.resolve()))
    except ValueError:
        return resolved_target.as_uri()
    posix = Path(rel).as_posix()
    return quote(posix, safe="/:@!$&'()*+,;=-._~")


def _parse_audit_json(path: Path) -> tuple[str | None, str]:
    """解析审计 JSON 报告，若含 ok / error_count / warning_count / issues 字段则返回 (徽章, 摘要)。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None, "无法解析 JSON"
    if not isinstance(data, dict):
        return None, "JSON 列表/标量"

    audit_keys = {"ok", "error_count", "warning_count", "issues", "findings"}
    if not (audit_keys & set(data.keys())):
        return None, f"{len(data)} 个键"

    ok_val = data.get("ok")
    err_cnt = int(data["error_count"]) if isinstance(data.get("error_count"), int) else 0
    warn_cnt = int(data["warning_count"]) if isinstance(data.get("warning_count"), int) else 0
    raw_issues = data.get("issues")
    if raw_issues is None:
        raw_issues = data.get("findings")
    issue_cnt = len(raw_issues) if isinstance(raw_issues, list) else 0

    if ok_val is False or err_cnt > 0:
        badge = "FAIL"
    elif warn_cnt > 0 or issue_cnt > 0:
        badge = "WARN"
    else:
        badge = "PASS"

    parts: list[str] = []
    if "error_count" in data:
        parts.append(f"错误 {err_cnt}")
    if "warning_count" in data:
        parts.append(f"预警 {warn_cnt}")
    if isinstance(raw_issues, list):
        parts.append(f"条目 {issue_cnt}")
    if not parts and isinstance(ok_val, bool):
        parts.append("通过" if ok_val else "未通过")
    return badge, " · ".join(parts)


def _scan_project(project_dir: Path, out_html: Path) -> dict[str, list[dict[str, Any]]]:
    root = project_dir.resolve()
    out_resolved = out_html.resolve()
    out_parent = out_resolved.parent
    buckets: dict[str, list[dict[str, Any]]] = {
        "documents": [],
        "visuals": [],
        "pages": [],
        "reports": [],
    }

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not _should_skip_dir(d))
        cur = Path(dirpath)
        for fname in sorted(filenames):
            fpath = cur / fname
            if fpath.resolve() == out_resolved:
                continue
            ext = fpath.suffix.lower()
            if ext in DOC_EXTS:
                cat = "documents"
            elif ext in VISUAL_EXTS:
                cat = "visuals"
            elif ext in PAGE_EXTS:
                cat = "pages"
            elif ext in REPORT_EXTS:
                cat = "reports"
            else:
                continue

            st = fpath.stat()
            rel_display = fpath.relative_to(root).as_posix()
            entry: dict[str, Any] = {
                "name": fpath.name,
                "rel_path": rel_display,
                "href": _rel_href(fpath, out_parent),
                "ext": ext.lstrip(".").upper(),
                "size_bytes": st.st_size,
                "size_human": _human_size(st.st_size),
                "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M"),
                "category": cat,
            }
            if cat == "visuals":
                entry["previewable"] = ext in INLINE_IMG_EXTS
                entry["auxiliary"] = _is_aux_visual(rel_display, fpath.name)
                if ext in RASTER_IMG_EXTS:
                    dims = _probe_image_size(fpath)
                    if dims is not None:
                        entry["width"], entry["height"] = dims
                        entry["is_tall"] = dims[1] > dims[0] * 2.2
            elif cat == "reports":
                badge, summary = _parse_audit_json(fpath)
                entry["badge"] = badge
                entry["summary"] = summary
            buckets[cat].append(entry)

    return buckets


def _build_mode_vars(mode_pal: dict[str, Any], *, is_dark: bool) -> dict[str, str]:
    surf1 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_1"])
    surf2 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_2"])
    surf3 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_3"])
    sem = mode_pal["semantic"]
    all_surfs = (surf1, surf2, surf3)

    fg = _ensure_contrast_all(sem["text_primary"], all_surfs, dark_bg=is_dark, min_ratio=7.0)
    fg_sec = _ensure_contrast_all(sem["text_secondary"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    fg_muted = _ensure_contrast_all(sem["text_muted"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_fg = _ensure_contrast_all(sem["accent_fg"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_btn_bg = nudge_away_from_tailwind(
        mode_pal["accent_scale"]["700"] if not is_dark else mode_pal["accent_scale"]["400"]
    )
    accent_btn_fg = _ensure_contrast(
        "#FAF8F5" if not is_dark else "#141210",
        accent_btn_bg,
        dark_bg=not is_dark,
        min_ratio=4.8,
    )
    border_subtle = nudge_away_from_tailwind(sem["border_subtle"])
    border_strong = nudge_away_from_tailwind(sem["border_strong"])
    focus_ring = _ensure_contrast(sem["focus_ring"], surf1, dark_bg=is_dark, min_ratio=3.5)

    pass_bg = nudge_away_from_tailwind(oklch_to_hex(0.24 if is_dark else 0.94, 0.035, 152.0))
    pass_fg = _ensure_contrast(sem["success"], pass_bg, dark_bg=is_dark, min_ratio=4.8)
    warn_bg = nudge_away_from_tailwind(oklch_to_hex(0.26 if is_dark else 0.94, 0.045, 76.0))
    warn_fg = _ensure_contrast(sem["warning"], warn_bg, dark_bg=is_dark, min_ratio=4.8)
    fail_bg = nudge_away_from_tailwind(oklch_to_hex(0.25 if is_dark else 0.94, 0.045, 25.0))
    fail_fg = _ensure_contrast(sem["error"], fail_bg, dark_bg=is_dark, min_ratio=4.8)

    return {
        "--bg": surf1,
        "--surface": surf2,
        "--surface-alt": surf3,
        "--fg": fg,
        "--fg-sec": fg_sec,
        "--fg-muted": fg_muted,
        "--accent": accent_fg,
        "--accent-btn-bg": accent_btn_bg,
        "--accent-btn-fg": accent_btn_fg,
        "--border": border_subtle,
        "--border-strong": border_strong,
        "--focus-ring": focus_ring,
        "--pass-bg": pass_bg,
        "--pass-fg": pass_fg,
        "--warn-bg": warn_bg,
        "--warn-fg": warn_fg,
        "--fail-bg": fail_bg,
        "--fail-fg": fail_fg,
        "--shadow": mode_pal["shadow_soft"],
    }


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _parent_dir_tag(rel_path: str) -> str:
    parts = Path(rel_path).parts[:-1]
    if not parts:
        return ""
    return "/".join(parts[-2:]) if len(parts) > 2 else "/".join(parts)


def _dup_names(items: list[dict[str, Any]]) -> set[str]:
    counts: dict[str, int] = {}
    for item in items:
        n = item["name"]
        counts[n] = counts.get(n, 0) + 1
    return {n for n, c in counts.items() if c > 1}


def _core_priority_key(item: dict[str, Any], cat: str) -> tuple[Any, ...]:
    rel = item["rel_path"]
    parts = Path(rel).parts
    depth = len(parts)
    ext = item["ext"]
    name_low = item["name"].lower()
    if cat == "visuals":
        is_preview = 0 if item.get("previewable") else 1
        is_featured = 0 if any(k in name_low for k in ("poster", "cover", "fig", "chart", "brand", "logo", "banner")) else 1
        return (depth, is_preview, is_featured, rel)
    if cat == "documents":
        ext_rank = 0 if ext in ("PDF", "DOCX") else (1 if ext == "XLSX" else 2)
        return (depth, ext_rank, rel)
    if cat == "pages":
        is_featured = 0 if any(k in name_low for k in ("studio", "index", "gallery", "poster", "board")) else 1
        return (depth, is_featured, rel)
    badge = item.get("badge")
    badge_rank = 0 if badge in ("FAIL", "WARN", "PASS") else 1
    return (depth, badge_rank, rel)


def _thumb_checker_class(item: dict[str, Any]) -> str:
    """为含透明通道的 Logo/图标/SVG 缩略图分配高对比度棋盘格衬底类，杜绝深色模式隐形。"""
    ext = str(item.get("ext") or "").upper()
    name_low = str(item.get("name") or "").lower()
    if any(k in name_low for k in ("mono-light", "mono_light", "white", "inverse", "dark-bg")):
        return " thumb-checker-dark"
    if ext == "SVG" or any(k in name_low for k in ("logo", "icon", "favicon", "cutout", "badge", "mark")):
        return " thumb-checker-light"
    return ""


def _render_visual_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_ext = html.escape(item["ext"])
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    if item.get("previewable"):
        img_cls = ("visual-thumb is-tall" if item.get("is_tall") else "visual-thumb") + _thumb_checker_class(item)
        preview = (
            f'<button type="button" class="visual-trigger" '
            f'data-src="{esc_href}" data-name="{esc_name}" data-rel="{esc_rel}" data-meta="{esc_meta}" '
            f'aria-label="放大预览 {esc_name}">'
            f'<img class="{img_cls}" src="{esc_href}" alt="{esc_name}">'
            f"</button>"
        )
    else:
        preview = (
            f'<div class="visual-placeholder">'
            f'<span class="ext-pill">{esc_ext}</span>'
            f'<span class="meta-text">源文件（非浏览器直览格式）</span>'
            f"</div>"
        )
    return (
        '<article class="card visual-card" data-category="visuals">'
        f"{preview}"
        '<div class="card-body">'
        f'<div class="card-head"><h3 class="card-title">{esc_name}</h3><span class="ext-pill">{esc_ext}</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">打开文件</a></div>'
        "</div></article>"
    )


def _render_doc_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_ext = html.escape(item["ext"])
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    return (
        '<article class="card item-card" data-category="documents">'
        f'<div class="card-head"><h3 class="card-title">{esc_name}</h3><span class="ext-pill">{esc_ext}</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">打开文档</a></div>'
        "</article>"
    )


def _render_page_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    return (
        '<article class="card item-card" data-category="pages">'
        f'<div class="card-head"><h3 class="card-title">{esc_name}</h3><span class="ext-pill">HTML</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">新窗口预览</a></div>'
        "</article>"
    )


def _render_report_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    badge = item.get("badge")
    if badge in ("PASS", "WARN", "FAIL"):
        badge_html = f'<span class="status-badge status-{badge.lower()}">{badge}</span>'
    else:
        badge_html = '<span class="ext-pill">JSON</span>'
    esc_summary = html.escape(str(item.get("summary") or ""))
    return (
        '<article class="card item-card" data-category="reports">'
        f'<div class="card-head"><h3 class="card-title">{esc_name}</h3>{badge_html}</div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<p class="report-summary">{esc_summary}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">查看 JSON</a></div>'
        "</article>"
    )


def _render_cards_html(buckets: dict[str, list[dict[str, Any]]]) -> str:
    sections: list[str] = []

    # 1. Visuals
    visuals = buckets["visuals"]
    if visuals:
        v_dups = _dup_names(visuals)
        core_visuals = [v for v in visuals if not v.get("auxiliary")]
        aux_visuals = [v for v in visuals if v.get("auxiliary")]
        if len(core_visuals) > MAX_CORE_CARDS_PER_SECTION:
            ranked_core = sorted(core_visuals, key=lambda it: _core_priority_key(it, "visuals"))
            shown_visuals = ranked_core[:MAX_CORE_CARDS_PER_SECTION]
            overflow_visuals = ranked_core[MAX_CORE_CARDS_PER_SECTION:]
        else:
            shown_visuals = core_visuals
            overflow_visuals = []
        drawer_visuals = overflow_visuals + aux_visuals
        core_cards = [_render_visual_card(item, show_dir_tag=(item["name"] in v_dups)) for item in shown_visuals]
        aux_html = ""
        if drawer_visuals:
            aux_cards = [_render_visual_card(item, show_dir_tag=(item["name"] in v_dups)) for item in drawer_visuals]
            if overflow_visuals and aux_visuals:
                drawer_label = f"展开其余 {len(drawer_visuals)} 项（含 {len(overflow_visuals)} 项更多视觉图与 {len(aux_visuals)} 项过程/编译副本图）"
            elif overflow_visuals:
                drawer_label = f"展开其余 {len(overflow_visuals)} 项视觉产物（共 {len(visuals)} 项）"
            else:
                drawer_label = f"过程逐页与辅助视图（含 {len(aux_visuals)} 项已折叠，点击展开）"
            aux_html = (
                '<details class="aux-drawer">'
                f'<summary class="aux-summary">{drawer_label}</summary>'
                f'<div class="visual-grid aux-grid">{"".join(aux_cards)}</div>'
                "</details>"
            )
        count_label = (
            f"{len(shown_visuals)} 项精选（其余 {len(drawer_visuals)} 项已折叠，共 {len(visuals)} 项）"
            if drawer_visuals
            else f"{len(visuals)} 项"
        )
        grid_html = f'<div class="visual-grid">{"".join(core_cards)}</div>' if core_cards else ""
        sections.append(
            '<section class="board-section" data-section="visuals" aria-labelledby="sec-visuals">'
            f'<div class="sec-head"><h2 id="sec-visuals">视觉产物</h2><span class="sec-count">{count_label}</span></div>'
            f"{grid_html}{aux_html}"
            "</section>"
        )

    # 2. Documents
    docs = buckets["documents"]
    if docs:
        d_dups = _dup_names(docs)
        if len(docs) > MAX_CORE_CARDS_PER_SECTION:
            ranked_docs = sorted(docs, key=lambda it: _core_priority_key(it, "documents"))
            shown_docs = ranked_docs[:MAX_CORE_CARDS_PER_SECTION]
            overflow_docs = ranked_docs[MAX_CORE_CARDS_PER_SECTION:]
        else:
            shown_docs = docs
            overflow_docs = []
        cards = [_render_doc_card(item, show_dir_tag=(item["name"] in d_dups)) for item in shown_docs]
        drawer_html = ""
        if overflow_docs:
            extra_cards = [_render_doc_card(item, show_dir_tag=(item["name"] in d_dups)) for item in overflow_docs]
            drawer_html = (
                '<details class="aux-drawer">'
                f'<summary class="aux-summary">展开其余 {len(overflow_docs)} 项出版文档（共 {len(docs)} 项）</summary>'
                f'<div class="card-grid aux-grid">{"".join(extra_cards)}</div>'
                "</details>"
            )
        count_label = f"{len(docs)} 项（已折叠 {len(overflow_docs)} 项）" if overflow_docs else f"{len(docs)} 项"
        sections.append(
            '<section class="board-section" data-section="documents" aria-labelledby="sec-documents">'
            f'<div class="sec-head"><h2 id="sec-documents">出版文档</h2><span class="sec-count">{count_label}</span></div>'
            f'<div class="card-grid">{"".join(cards)}</div>{drawer_html}'
            "</section>"
        )

    # 3. Pages
    pages = buckets["pages"]
    if pages:
        p_dups = _dup_names(pages)
        if len(pages) > MAX_CORE_CARDS_PER_SECTION:
            ranked_pages = sorted(pages, key=lambda it: _core_priority_key(it, "pages"))
            shown_pages = ranked_pages[:MAX_CORE_CARDS_PER_SECTION]
            overflow_pages = ranked_pages[MAX_CORE_CARDS_PER_SECTION:]
        else:
            shown_pages = pages
            overflow_pages = []
        cards = [_render_page_card(item, show_dir_tag=(item["name"] in p_dups)) for item in shown_pages]
        drawer_html = ""
        if overflow_pages:
            extra_cards = [_render_page_card(item, show_dir_tag=(item["name"] in p_dups)) for item in overflow_pages]
            drawer_html = (
                '<details class="aux-drawer">'
                f'<summary class="aux-summary">展开其余 {len(overflow_pages)} 项交互页面（共 {len(pages)} 项）</summary>'
                f'<div class="card-grid aux-grid">{"".join(extra_cards)}</div>'
                "</details>"
            )
        count_label = f"{len(pages)} 项（已折叠 {len(overflow_pages)} 项）" if overflow_pages else f"{len(pages)} 项"
        sections.append(
            '<section class="board-section" data-section="pages" aria-labelledby="sec-pages">'
            f'<div class="sec-head"><h2 id="sec-pages">交互页面</h2><span class="sec-count">{count_label}</span></div>'
            f'<div class="card-grid">{"".join(cards)}</div>{drawer_html}'
            "</section>"
        )

    # 4. Reports
    reports = buckets["reports"]
    if reports:
        r_dups = _dup_names(reports)
        if len(reports) > MAX_CORE_CARDS_PER_SECTION:
            ranked_reports = sorted(reports, key=lambda it: _core_priority_key(it, "reports"))
            shown_reports = ranked_reports[:MAX_CORE_CARDS_PER_SECTION]
            overflow_reports = ranked_reports[MAX_CORE_CARDS_PER_SECTION:]
        else:
            shown_reports = reports
            overflow_reports = []
        cards = [_render_report_card(item, show_dir_tag=(item["name"] in r_dups)) for item in shown_reports]
        drawer_html = ""
        if overflow_reports:
            extra_cards = [_render_report_card(item, show_dir_tag=(item["name"] in r_dups)) for item in overflow_reports]
            drawer_html = (
                '<details class="aux-drawer">'
                f'<summary class="aux-summary">展开其余 {len(overflow_reports)} 项审计报告（共 {len(reports)} 项）</summary>'
                f'<div class="card-grid aux-grid">{"".join(extra_cards)}</div>'
                "</details>"
            )
        count_label = f"{len(reports)} 项（已折叠 {len(overflow_reports)} 项）" if overflow_reports else f"{len(reports)} 项"
        sections.append(
            '<section class="board-section" data-section="reports" aria-labelledby="sec-reports">'
            f'<div class="sec-head"><h2 id="sec-reports">审计报告</h2><span class="sec-count">{count_label}</span></div>'
            f'<div class="card-grid">{"".join(cards)}</div>{drawer_html}'
            "</section>"
        )

    if not sections:
        sections.append(
            '<section class="empty-state"><p>当前目录尚未扫描到可归档的交付产物。</p></section>'
        )
    return "\n".join(sections)


def build_review_board(
    project_dir: Path,
    out_html: Path,
    *,
    title: str = "yf-design 交付审阅看板",
    palette_name: str = "warm-editorial",
) -> dict[str, Any]:
    """递归扫描项目目录并生成单文件离线交互式交付审阅看板（浅/深双模式 + 灰度切换 + 模态灯箱）。"""
    src_dir = Path(project_dir).resolve()
    if not src_dir.is_dir():
        raise FileNotFoundError(f"项目目录不存在：{src_dir}")
    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = _build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = _build_mode_vars(tokens["dark"], is_dark=True)

    buckets = _scan_project(src_dir, out_path)
    counts = {k: len(v) for k, v in buckets.items()}
    counts["total"] = sum(counts.values())
    counts["aux_visuals"] = sum(1 for v in buckets["visuals"] if v.get("auxiliary"))
    counts["core_visuals"] = counts["visuals"] - counts["aux_visuals"]

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_project = html.escape(src_dir.name)
    esc_palette = html.escape(palette_name)
    sections_html = _render_cards_html(buckets)

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--accent);
  overflow-wrap: anywhere;
}}
h1 {{
  margin: 0;
  font-size: clamp(1.4rem, 3vw, 2rem);
  line-height: 1.25;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 8px 0 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}}
.ctrl-btn, .tab-btn, .action-link, .dialog-close {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 14px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  font-weight: 600;
  line-height: 1.2;
  text-decoration: none;
  cursor: pointer;
  max-width: 100%;
  overflow-wrap: anywhere;
  transition: background-color 140ms ease, border-color 140ms ease, transform 140ms ease;
}}
.ctrl-btn:hover, .tab-btn:hover, .action-link:hover, .dialog-close:hover {{
  background-color: var(--surface-alt);
  border-color: var(--accent);
}}
.ctrl-btn[aria-pressed="true"], .tab-btn[aria-pressed="true"] {{
  background-color: var(--accent-btn-bg);
  border-color: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
}}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
}}
.kpi-label {{
  display: block;
  font-size: 0.875rem;
  color: var(--fg-muted);
}}
.kpi-value {{
  display: block;
  margin-top: 4px;
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--fg);
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 28px;
}}
.board-section {{
  margin-bottom: 32px;
}}
.board-section[hidden] {{
  display: none;
}}
.sec-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 14px;
}}
.sec-head h2 {{
  margin: 0;
  font-size: 1.25rem;
  color: var(--fg);
}}
.sec-count {{
  font-size: 0.875rem;
  color: var(--fg-muted);
}}
.visual-grid, .card-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(260px, 100%), 1fr));
  gap: 16px;
}}
.card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: var(--shadow);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.item-card {{
  padding: 16px;
  gap: 10px;
}}
.visual-trigger {{
  display: block;
  width: 100%;
  min-height: 44px;
  min-width: 44px;
  padding: 0;
  border: 0;
  border-bottom: 1px solid var(--border);
  background-color: var(--surface-alt);
  cursor: pointer;
  overflow: hidden;
}}
.visual-thumb {{
  display: block;
  width: 100%;
  aspect-ratio: 16 / 10;
  object-fit: contain;
  background-color: var(--surface-alt);
  transition: filter 160ms ease;
}}
.visual-thumb.is-tall {{
  object-fit: cover;
  object-position: top center;
}}
.visual-thumb.thumb-checker-light {{
  background-color: #ECEFF3;
  background-image:
    linear-gradient(45deg, #DFE4EA 25%, transparent 25%),
    linear-gradient(-45deg, #DFE4EA 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, #DFE4EA 75%),
    linear-gradient(-45deg, transparent 75%, #DFE4EA 75%);
  background-size: 14px 14px;
  background-position: 0 0, 0 7px, 7px -7px, -7px 0;
  padding: 6px;
}}
.visual-thumb.thumb-checker-dark {{
  background-color: #1E232A;
  background-image:
    linear-gradient(45deg, #2B323C 25%, transparent 25%),
    linear-gradient(-45deg, #2B323C 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, #2B323C 75%),
    linear-gradient(-45deg, transparent 75%, #2B323C 75%);
  background-size: 14px 14px;
  background-position: 0 0, 0 7px, 7px -7px, -7px 0;
  padding: 6px;
}}
.is-grayscale .visual-thumb,
.is-grayscale .lightbox-img {{
  filter: grayscale(1);
}}
:root[data-theme="dark"] .visual-trigger {{
  padding: 8px;
}}
:root[data-theme="dark"] .visual-thumb {{
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 8px;
  filter: brightness(0.94) contrast(0.98);
}}
:root[data-theme="dark"] .visual-thumb.thumb-checker-light,
:root[data-theme="dark"] .visual-thumb.thumb-checker-dark {{
  filter: none;
}}
:root[data-theme="dark"] .is-grayscale .visual-thumb {{
  filter: grayscale(1) brightness(0.94);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .visual-trigger {{
    padding: 8px;
  }}
  :root:not([data-theme="light"]) .visual-thumb {{
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 8px;
    filter: brightness(0.94) contrast(0.98);
  }}
  :root:not([data-theme="light"]) .visual-thumb.thumb-checker-light,
  :root:not([data-theme="light"]) .visual-thumb.thumb-checker-dark {{
    filter: none;
  }}
  :root:not([data-theme="light"]) .is-grayscale .visual-thumb {{
    filter: grayscale(1) brightness(0.94);
  }}
}}
.aux-drawer {{
  margin-top: 16px;
  border: 1px solid var(--border);
  border-radius: 12px;
  background-color: var(--surface);
  padding: 10px 14px;
}}
.aux-summary {{
  display: flex;
  align-items: center;
  min-height: 44px;
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--fg);
  cursor: pointer;
  list-style: disclosure-closed inside;
}}
.aux-drawer[open] .aux-summary {{
  list-style: disclosure-open inside;
  margin-bottom: 14px;
}}
.aux-grid {{
  margin-top: 4px;
}}
.visual-placeholder {{
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 140px;
  padding: 16px;
  border-bottom: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.visual-placeholder .meta-text {{
  color: var(--fg-sec);
}}
.card-body {{
  padding: 14px 16px 16px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  flex: 1 1 auto;
  min-width: 0;
}}
.card-head {{
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}}
.card-title {{
  margin: 0;
  font-size: 0.9rem;
  line-height: 1.35;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: break-word;
  word-break: normal;
  min-width: 0;
}}
.dir-pill {{
  display: inline-block;
  width: fit-content;
  max-width: 100%;
  padding: 2px 8px;
  border-radius: 6px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface-alt);
  color: var(--accent);
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1.35;
  overflow-wrap: anywhere;
}}
.card-path {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.875rem;
  color: var(--fg-muted);
  overflow-wrap: anywhere;
}}
.report-summary {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.card-foot {{
  margin-top: auto;
  padding-top: 8px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}
.meta-text {{
  font-size: 0.875rem;
  color: var(--fg-muted);
  overflow-wrap: anywhere;
}}
.ext-pill, .status-badge {{
  flex: 0 0 auto;
  display: inline-block;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.03em;
}}
.ext-pill {{
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg-sec);
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.empty-state {{
  padding: 36px 20px;
  text-align: center;
  background-color: var(--surface);
  border: 1px dashed var(--border-strong);
  border-radius: 14px;
  color: var(--fg-sec);
}}
dialog.lightbox {{
  width: min(92vw, 980px);
  max-width: 92vw;
  max-height: 90vh;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: 16px;
  background-color: var(--surface);
  color: var(--fg);
  box-shadow: var(--shadow);
}}
dialog.lightbox::backdrop {{
  background-color: rgba(15, 14, 13, 0.72);
}}
.lightbox-inner {{
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.lightbox-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.lightbox-title {{
  margin: 0;
  font-size: 1.0625rem;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.lightbox-img {{
  display: block;
  max-width: 100%;
  max-height: 68vh;
  margin: 0 auto;
  object-fit: contain;
  background-color: var(--surface-alt);
  border-radius: 10px;
}}
.lightbox-meta {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-muted);
  overflow-wrap: anywhere;
}}
@media (max-width: 640px) {{
  .shell {{
    padding: 14px 12px 32px;
  }}
  .topbar {{
    gap: 10px;
    padding-bottom: 12px;
  }}
  .kpi-strip {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 8px;
    margin: 12px 0;
  }}
  .kpi-card {{
    padding: 10px 12px;
  }}
  .kpi-value {{
    font-size: 1.25rem;
  }}
  .filter-bar {{
    gap: 6px;
    margin: 10px 0 18px;
  }}
  .board-section {{
    margin-bottom: 20px;
  }}
  .sec-head {{
    margin-bottom: 10px;
  }}
  .visual-grid, .card-grid {{
    gap: 10px;
  }}
  .item-card {{
    padding: 10px 12px;
    gap: 6px;
  }}
  .card-body {{
    padding: 10px 12px;
    gap: 6px;
  }}
  .visual-thumb {{
    aspect-ratio: auto;
    height: 130px;
  }}
  .visual-placeholder {{
    min-height: 96px;
    padding: 10px;
  }}
  .card-foot {{
    padding-top: 4px;
    gap: 6px;
  }}
  .aux-drawer {{
    margin-top: 10px;
    padding: 8px 10px;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
</style>
</head>
<body>
<div class="shell" id="board-root">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN OFFLINE REVIEW BOARD</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">目录：{esc_project} · 色板：{esc_palette} · 生成于 {generated_at}</p>
    </div>
    <div class="controls" role="group" aria-label="视图控制">
      <button type="button" class="ctrl-btn" id="btn-gray" aria-pressed="false">灰度预览：关</button>
      <button type="button" class="ctrl-btn" id="btn-theme" aria-pressed="false">切换深浅模式</button>
    </div>
  </header>

  <section class="kpi-strip" aria-label="产物统计">
    <div class="kpi-card"><span class="kpi-label">交付总数</span><span class="kpi-value">{counts["total"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">视觉产物</span><span class="kpi-value">{counts["visuals"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">出版文档</span><span class="kpi-value">{counts["documents"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">交互页面</span><span class="kpi-value">{counts["pages"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">审计报告</span><span class="kpi-value">{counts["reports"]}</span></div>
  </section>

  <nav class="filter-bar" aria-label="分类筛选">
    <button type="button" class="tab-btn" data-filter="all" aria-pressed="true">全部 ({counts["total"]})</button>
    <button type="button" class="tab-btn" data-filter="visuals" aria-pressed="false">视觉 ({counts["visuals"]})</button>
    <button type="button" class="tab-btn" data-filter="documents" aria-pressed="false">文档 ({counts["documents"]})</button>
    <button type="button" class="tab-btn" data-filter="pages" aria-pressed="false">页面 ({counts["pages"]})</button>
    <button type="button" class="tab-btn" data-filter="reports" aria-pressed="false">审计 ({counts["reports"]})</button>
  </nav>

  <main id="board-main">
    {sections_html}
  </main>
</div>

<dialog class="lightbox" id="lightbox" aria-labelledby="lightbox-title">
  <div class="lightbox-inner">
    <div class="lightbox-bar">
      <h2 class="lightbox-title" id="lightbox-title">预览</h2>
      <button type="button" class="dialog-close" id="lightbox-close">关闭</button>
    </div>
    <img class="lightbox-img" id="lightbox-img" src="" alt="">
    <p class="lightbox-meta" id="lightbox-meta"></p>
  </div>
</dialog>

<script>
(() => {{
  const rootEl = document.documentElement;
  const boardRoot = document.getElementById('board-root');
  const grayBtn = document.getElementById('btn-gray');
  const themeBtn = document.getElementById('btn-theme');
  const tabs = Array.from(document.querySelectorAll('.tab-btn'));
  const sections = Array.from(document.querySelectorAll('.board-section'));
  const dialog = document.getElementById('lightbox');
  const closeBtn = document.getElementById('lightbox-close');
  const lbImg = document.getElementById('lightbox-img');
  const lbTitle = document.getElementById('lightbox-title');
  const lbMeta = document.getElementById('lightbox-meta');
  let lastTrigger = null;

  tabs.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      const filter = btn.dataset.filter || 'all';
      tabs.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
      sections.forEach((sec) => {{
        const match = filter === 'all' || sec.dataset.section === filter;
        sec.hidden = !match;
      }});
    }});
  }});

  if (grayBtn && boardRoot) {{
    grayBtn.addEventListener('click', () => {{
      const active = boardRoot.classList.toggle('is-grayscale');
      if (dialog) dialog.classList.toggle('is-grayscale', active);
      grayBtn.setAttribute('aria-pressed', String(active));
      grayBtn.textContent = active ? '灰度预览：开' : '灰度预览：关';
    }});
  }}

  const effectiveTheme = () => {{
    const explicit = rootEl.getAttribute('data-theme');
    if (explicit === 'dark' || explicit === 'light') return explicit;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }};

  const applyTheme = (mode) => {{
    const resolved = mode === 'dark' ? 'dark' : 'light';
    rootEl.setAttribute('data-theme', resolved);
    if (themeBtn) {{
      themeBtn.setAttribute('aria-pressed', String(resolved === 'dark'));
      themeBtn.textContent = resolved === 'dark' ? '切换为浅色' : '切换为深色';
    }}
  }};

  applyTheme(effectiveTheme());

  if (themeBtn) {{
    themeBtn.addEventListener('click', () => {{
      const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    }});
  }}

  document.querySelectorAll('.visual-trigger').forEach((trigger) => {{
    trigger.addEventListener('click', () => {{
      if (!dialog || !lbImg || !lbTitle || !lbMeta) return;
      lastTrigger = trigger;
      lbImg.src = trigger.dataset.src || '';
      lbImg.alt = trigger.dataset.name || '';
      lbTitle.textContent = trigger.dataset.name || '预览';
      lbMeta.textContent = (trigger.dataset.rel || '') + ' · ' + (trigger.dataset.meta || '');
      if (typeof dialog.showModal === 'function') {{
        dialog.showModal();
      }} else {{
        dialog.setAttribute('open', 'open');
      }}
      if (closeBtn) closeBtn.focus();
    }});
  }});

  const restoreFocus = () => {{
    if (lastTrigger && typeof lastTrigger.focus === 'function') {{
      lastTrigger.focus();
      lastTrigger = null;
    }}
  }};

  if (closeBtn && dialog) {{
    closeBtn.addEventListener('click', () => {{
      if (typeof dialog.close === 'function') dialog.close();
      else dialog.removeAttribute('open');
    }});
    dialog.addEventListener('close', restoreFocus);
    dialog.addEventListener('click', (ev) => {{
      if (ev.target === dialog && typeof dialog.close === 'function') dialog.close();
    }});
  }}
}})();
</script>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out_path),
        "project_dir": str(src_dir),
        "title": title,
        "palette": palette_name,
        "counts": counts,
        "items": buckets,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 yf-design 单文件离线交互式交付审阅看板")
    parser.add_argument("project_dir", type=Path, help="要扫描的项目交付目录")
    parser.add_argument("--out", required=True, type=Path, help="输出离线 review.html 路径")
    parser.add_argument("--title", default="yf-design 交付审阅看板", help="看板标题")
    parser.add_argument("--palette", default="warm-editorial", help="OKLCH 策展或学术色板名")
    parser.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 摘要")
    args = parser.parse_args(argv)

    result = build_review_board(
        args.project_dir,
        args.out,
        title=args.title,
        palette_name=args.palette,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        c = result["counts"]
        print(
            f"[review_board] {result['output']} | 共 {c['total']} 项 "
            f"(视觉 {c['visuals']}, 文档 {c['documents']}, 页面 {c['pages']}, 审计 {c['reports']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
