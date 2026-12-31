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
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    contrast_ratio,
    ensure_contrast,
    ensure_contrast_all,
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
    "_visual_diffs",
})
DOC_EXTS: frozenset[str] = frozenset({".docx", ".pdf", ".tex", ".xlsx"})
VISUAL_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg", ".psd"})
INLINE_IMG_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp", ".svg"})
PAGE_EXTS: frozenset[str] = frozenset({".html"})
REPORT_EXTS: frozenset[str] = frozenset({".json"})
PAGE_SLICE_RE = re.compile(r"^page-\d+\.(?:png|jpe?g|webp)$", re.IGNORECASE)
RASTER_IMG_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_CORE_CARDS_PER_SECTION = 10

DOMAIN_META: tuple[tuple[str, str], ...] = (
    ("brand", "品牌物料"),
    ("charts", "数据图表"),
    ("posters", "海报与卡片"),
    ("ui", "界面与组件"),
    ("docs", "出版文档"),
    ("audits", "审计报告"),
)

_BRAND_KEYWORDS: tuple[str, ...] = (
    "brand",
    "logo",
    "icon",
    "letterhead",
    "business_card",
    "email_signature",
    "social_banner",
    "collateral",
    "qr",
)
_CHART_KEYWORDS: tuple[str, ...] = (
    "chart",
    "figure",
    "editorial",
    "storyboard",
    "pgf",
    "plot",
    "stats",
    "composite",
)
_POSTER_KEYWORDS: tuple[str, ...] = (
    "poster",
    "card",
    "slide",
    "cutout",
    "prepress",
    "overview-grid",
    "product",
)
_UI_KEYWORDS: tuple[str, ...] = (
    "ui_kit",
    "ui-kit",
    "react",
    "scaffold",
    "compare",
    "refined",
    "tokens",
)


def _classify_asset_domain(rel_path: str, cat: str) -> str:
    """按路径关键词与分类将资产归入 6 大语义领域之一。"""
    if cat == "documents":
        return "docs"
    if cat == "reports":
        return "audits"
    low = str(rel_path or "").lower()
    if any(k in low for k in _BRAND_KEYWORDS):
        return "brand"
    if any(k in low for k in _CHART_KEYWORDS):
        return "charts"
    if any(k in low for k in _UI_KEYWORDS):
        return "ui"
    if any(k in low for k in _POSTER_KEYWORDS):
        return "posters"
    if cat == "pages":
        return "ui"
    return "posters"


def _should_skip_dir(dirname: str) -> bool:
    low = dirname.lower()
    return dirname in SKIP_DIRS or low == "_visual_diffs" or low.endswith("_ui_audit") or low == "ui_audit"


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


_ensure_contrast = ensure_contrast
_ensure_contrast_all = ensure_contrast_all
_build_mode_vars = build_mode_vars


def _format_display_name(raw: str) -> str:
    """对卡片展示文件名进行 HTML 转义，并在 _、-、/、. 后插入 <wbr> 软断点，防止长文件名生硬断词。"""
    escaped = html.escape(raw)
    return re.sub(r"([_\-/.])", r"\1<wbr>", escaped)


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
                "domain": _classify_asset_domain(rel_display, cat),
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
    display_name = _format_display_name(item["name"])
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
            f'<img class="{img_cls}" src="{esc_href}" alt="{esc_name}" style="aspect-ratio:4/3;">'
            f"</button>"
        )
    else:
        preview = (
            f'<div class="visual-placeholder">'
            f'<span class="ext-pill">{esc_ext}</span>'
            f'<span class="meta-text">源文件（非浏览器直览格式）</span>'
            f"</div>"
        )
    esc_domain = html.escape(str(item.get("domain") or _classify_asset_domain(item["rel_path"], "visuals")), quote=True)
    return (
        f'<article class="card visual-card" data-category="visuals" data-domain="{esc_domain}" data-asset="{esc_rel}">'
        f"{preview}"
        '<div class="card-body">'
        f'<div class="card-head"><h3 class="card-title" title="{esc_name}">{display_name}</h3><span class="ext-pill">{esc_ext}</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<span class="pin-count-badge" data-pin-count-for="{esc_rel}" hidden>0 批注</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">打开文件</a></div>'
        "</div></article>"
    )


def _render_doc_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    display_name = _format_display_name(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_ext = html.escape(item["ext"])
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    esc_domain = html.escape(str(item.get("domain") or "docs"), quote=True)
    return (
        f'<article class="card item-card" data-category="documents" data-domain="{esc_domain}">'
        f'<div class="card-head"><h3 class="card-title" title="{esc_name}">{display_name}</h3><span class="ext-pill">{esc_ext}</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">打开文档</a></div>'
        "</article>"
    )


def _render_page_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    display_name = _format_display_name(item["name"])
    esc_rel = html.escape(item["rel_path"])
    esc_href = html.escape(item["href"], quote=True)
    esc_meta = html.escape(f"{item['size_human']} · {item['mtime']}")
    dir_tag = _parent_dir_tag(item["rel_path"]) if show_dir_tag else ""
    dir_badge_html = f'<span class="dir-pill">{html.escape(dir_tag)}</span>' if dir_tag else ""
    esc_domain = html.escape(str(item.get("domain") or "ui"), quote=True)
    return (
        f'<article class="card item-card" data-category="pages" data-domain="{esc_domain}">'
        f'<div class="card-head"><h3 class="card-title" title="{esc_name}">{display_name}</h3><span class="ext-pill">HTML</span></div>'
        f"{dir_badge_html}"
        f'<p class="card-path">{esc_rel}</p>'
        f'<div class="card-foot"><span class="meta-text">{esc_meta}</span>'
        f'<a class="action-link" href="{esc_href}" target="_blank" rel="noopener">新窗口预览</a></div>'
        "</article>"
    )


def _render_report_card(item: dict[str, Any], *, show_dir_tag: bool = False) -> str:
    esc_name = html.escape(item["name"])
    display_name = _format_display_name(item["name"])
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
    esc_domain = html.escape(str(item.get("domain") or "audits"), quote=True)
    return (
        f'<article class="card item-card" data-category="reports" data-domain="{esc_domain}">'
        f'<div class="card-head"><h3 class="card-title" title="{esc_name}">{display_name}</h3>{badge_html}</div>'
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


def _resolve_comparisons(
    comparisons: list[dict[str, Any]] | None,
    src_dir: Path,
    out_parent: Path,
) -> list[dict[str, Any]]:
    """校验并规范化前后对比条目，对真实位图自动调用 visual_diff 生成差异热力图与 SSIM/ΔE 指标。"""
    if not comparisons:
        return []
    valid: list[dict[str, Any]] = []
    for idx, raw in enumerate(comparisons):
        if not isinstance(raw, dict):
            continue
        b_raw = raw.get("before_img") or raw.get("before")
        a_raw = raw.get("after_img") or raw.get("after")
        if not b_raw or not a_raw:
            continue
        b_path = Path(b_raw)
        if not b_path.is_absolute():
            b_path = (src_dir / b_path).resolve()
        else:
            b_path = b_path.resolve()
        a_path = Path(a_raw)
        if not a_path.is_absolute():
            a_path = (src_dir / a_path).resolve()
        else:
            a_path = a_path.resolve()
        if not (b_path.is_file() and a_path.is_file()):
            continue

        entry: dict[str, Any] = {
            "title": str(raw.get("title") or f"改版对比 #{idx + 1}"),
            "before_label": str(raw.get("before_label") or "改版前"),
            "after_label": str(raw.get("after_label") or "改版后"),
            "caption": str(raw.get("caption") or ""),
            "before_href": _rel_href(b_path, out_parent),
            "after_href": _rel_href(a_path, out_parent),
        }

        # 兼容显式传入 diff_img；若未提供且前后图均为真实位图，自动调用 visual_diff 生成热力图与指标
        explicit_diff_raw = raw.get("diff_img")
        explicit_diff_path: Path | None = None
        if explicit_diff_raw:
            cand_diff = Path(explicit_diff_raw)
            if not cand_diff.is_absolute():
                cand_diff = (src_dir / cand_diff).resolve()
            else:
                cand_diff = cand_diff.resolve()
            if cand_diff.is_file():
                explicit_diff_path = cand_diff
                entry["diff_href"] = _rel_href(cand_diff, out_parent)

        both_raster = (
            b_path.suffix.lower() in RASTER_IMG_EXTS
            and a_path.suffix.lower() in RASTER_IMG_EXTS
        )
        if both_raster:
            try:
                import visual_diff

                out_hm = (
                    None
                    if explicit_diff_path is not None
                    else out_parent / "_visual_diffs" / f"compare_diff_{idx:02d}.png"
                )
                vd = visual_diff.compare_images(b_path, a_path, out_heatmap=out_hm)
                if explicit_diff_path is None and vd.get("heatmap_path"):
                    entry["diff_href"] = _rel_href(Path(vd["heatmap_path"]), out_parent)
                entry["ssim"] = float(vd["ssim"])
                entry["diff_pct"] = float(vd["diff_pct"])
                entry["diff_pixels"] = int(vd["diff_pixels"])
                entry["delta_e_p95"] = float(vd["delta_e_p95"])
                entry["aa_pixels"] = int(vd["aa_pixels"])
                entry["diff_ok"] = bool(vd["ok"])
            except Exception:
                # 若视觉比对异常则温和降级，保留滑块与并排视图
                pass

        valid.append(entry)
    return valid


def _format_cmp_diff_pct(diff_pixels: int, diff_pct: float) -> str:
    """格式化看板内差异像素占比显示文本。"""
    if diff_pixels > 0 and diff_pct < 0.01:
        return "<0.01%"
    return f"{diff_pct:.2f}%"


def _render_comparisons_html(valid_comparisons: list[dict[str, Any]]) -> str:
    """渲染交互式三视图对比分区（滑块对比 / 差异热力图 / 并排对照 + SSIM/ΔE 指标徽章）。"""
    if not valid_comparisons:
        return ""
    cards: list[str] = []
    for idx, comp in enumerate(valid_comparisons):
        esc_title = html.escape(str(comp["title"]))
        esc_before = html.escape(str(comp["before_label"]))
        esc_after = html.escape(str(comp["after_label"]))
        esc_b_href = html.escape(str(comp["before_href"]), quote=True)
        esc_a_href = html.escape(str(comp["after_href"]), quote=True)
        esc_caption = html.escape(str(comp["caption"])) if comp.get("caption") else ""
        caption_html = f'<p class="compare-caption">{esc_caption}</p>' if esc_caption else ""

        has_diff = bool(comp.get("diff_href"))
        has_metrics = "ssim" in comp and "delta_e_p95" in comp

        # 顶部 SSIM 与 ΔE P95 指标徽章
        metrics_html = ""
        diff_summary_html = ""
        if has_metrics:
            ssim_val = float(comp["ssim"])
            de_p95 = float(comp["delta_e_p95"])
            diff_pct = float(comp.get("diff_pct", 0.0))
            diff_px = int(comp.get("diff_pixels", 0))
            aa_px = int(comp.get("aa_pixels", 0))
            diff_ok = bool(comp.get("diff_ok", True))
            pct_text = _format_cmp_diff_pct(diff_px, diff_pct)
            status_cls = "status-pass" if diff_ok else "status-fail"
            metrics_html = (
                '<div class="compare-metrics" aria-label="视觉回归指标">'
                f'<span class="metric-badge">SSIM {ssim_val:.4f}</span>'
                f'<span class="metric-badge">ΔE P95 {de_p95:.1f}</span>'
                f'<span class="metric-badge {status_cls}">差异 {pct_text}</span>'
                "</div>"
            )
            diff_summary_html = (
                '<div class="diff-summary-bar" aria-label="差异热力图实测摘要">'
                f'<span class="diff-stat">SSIM <strong>{ssim_val:.4f}</strong></span>'
                f'<span class="diff-stat">差异像素 <strong>{pct_text}</strong> ({diff_px:,} px)</span>'
                f'<span class="diff-stat">ΔE P95 <strong>{de_p95:.1f}</strong></span>'
                f'<span class="diff-stat">抗锯齿忽略 <strong>{aa_px:,}</strong> px</span>'
                "</div>"
            )

        # WAI-ARIA role="tablist" 三视图模式切换器
        tab_slider_id = f"cmp-{idx}-tab-slider"
        tab_diff_id = f"cmp-{idx}-tab-diff"
        tab_side_id = f"cmp-{idx}-tab-side"
        panel_slider_id = f"cmp-{idx}-panel-slider"
        panel_diff_id = f"cmp-{idx}-panel-diff"
        panel_side_id = f"cmp-{idx}-panel-side"

        diff_tab_btn = (
            f'<button type="button" class="compare-tab" role="tab" id="{tab_diff_id}" '
            f'aria-selected="false" aria-controls="{panel_diff_id}" data-view="diff" tabindex="-1">差异热力图</button>'
            if has_diff
            else ""
        )
        tablist_html = (
            '<div class="compare-tablist" role="tablist" aria-label="对比视图模式">'
            f'<button type="button" class="compare-tab" role="tab" id="{tab_slider_id}" '
            f'aria-selected="true" aria-controls="{panel_slider_id}" data-view="slider" tabindex="0">滑块对比</button>'
            f"{diff_tab_btn}"
            f'<button type="button" class="compare-tab" role="tab" id="{tab_side_id}" '
            f'aria-selected="false" aria-controls="{panel_side_id}" data-view="side" tabindex="-1">并排对照</button>'
            "</div>"
        )

        # 视图 2：差异热力图面板
        diff_panel_html = ""
        if has_diff:
            esc_d_href = html.escape(str(comp["diff_href"]), quote=True)
            diff_panel_html = (
                f'<div class="compare-panel" role="tabpanel" id="{panel_diff_id}" '
                f'aria-labelledby="{tab_diff_id}" data-panel="diff" hidden>'
                '<div class="diff-stage">'
                f'<img class="diff-img" src="{esc_d_href}" alt="{esc_title} - 差异热力图" style="aspect-ratio:4/3;">'
                "</div>"
                f"{diff_summary_html}"
                "</div>"
            )

        # 视图 3：并排对照面板
        side_panel_html = (
            f'<div class="compare-panel" role="tabpanel" id="{panel_side_id}" '
            f'aria-labelledby="{tab_side_id}" data-panel="side" hidden>'
            '<div class="sbs-grid">'
            '<figure class="sbs-figure">'
            f'<figcaption class="sbs-caption">{esc_before}</figcaption>'
            f'<img class="sbs-img" src="{esc_b_href}" alt="{esc_title} - {esc_before}" style="aspect-ratio:4/3;">'
            "</figure>"
            '<figure class="sbs-figure">'
            f'<figcaption class="sbs-caption">{esc_after}</figcaption>'
            f'<img class="sbs-img" src="{esc_a_href}" alt="{esc_title} - {esc_after}" style="aspect-ratio:4/3;">'
            "</figure>"
            "</div>"
            "</div>"
        )

        cards.append(
            f'<article class="compare-card" data-compare-index="{idx}">'
            '<div class="compare-head">'
            '<div class="compare-title-row">'
            f'<h3 class="compare-title">{esc_title}</h3>'
            f"{metrics_html}"
            "</div>"
            f"{tablist_html}"
            "</div>"
            f'<div class="compare-panel" role="tabpanel" id="{panel_slider_id}" '
            f'aria-labelledby="{tab_slider_id}" data-panel="slider">'
            '<div class="compare-labels">'
            f'<span class="compare-pill">左：{esc_before}</span>'
            f'<span class="compare-pill">右：{esc_after}</span>'
            "</div>"
            '<div class="ba-stage" style="--pos: 50%;">'
            f'<img class="ba-img ba-after" src="{esc_a_href}" alt="{esc_title} - {esc_after}" style="aspect-ratio:4/3;">'
            f'<img class="ba-img ba-before" src="{esc_b_href}" alt="{esc_title} - {esc_before}" style="aspect-ratio:4/3;">'
            '<div class="ba-divider" aria-hidden="true">'
            '<span class="ba-handle">'
            '<svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">'
            '<path d="M7 5L3 10L7 15M13 5L17 10L13 15" stroke="currentColor" stroke-width="2" '
            'stroke-linecap="round" stroke-linejoin="round"/>'
            "</svg>"
            "</span>"
            "</div>"
            "</div>"
            '<div class="ba-controls">'
            f'<input type="range" class="ba-range" min="0" max="100" value="50" '
            f'aria-label="拖动对比滑块：{esc_title}">'
            '<span class="ba-readout" aria-live="polite">50%</span>'
            '<div class="ba-presets" role="group" aria-label="快捷对比位置">'
            '<button type="button" class="ba-preset-btn" data-pos="0">0%</button>'
            '<button type="button" class="ba-preset-btn" data-pos="50">50%</button>'
            '<button type="button" class="ba-preset-btn" data-pos="100">100%</button>'
            "</div>"
            "</div>"
            "</div>"
            f"{diff_panel_html}"
            f"{side_panel_html}"
            f"{caption_html}"
            "</article>"
        )
    return (
        '<section class="board-section" data-section="comparisons" aria-labelledby="sec-comparisons">'
        f'<div class="sec-head"><h2 id="sec-comparisons">前后视觉对比</h2>'
        f'<span class="sec-count">{len(valid_comparisons)} 组</span></div>'
        f'<div class="compare-grid">{"".join(cards)}</div>'
        "</section>"
    )


def _render_domain_bar_html(buckets: dict[str, list[dict[str, Any]]]) -> str:
    """当扫描到 >=2 个不同语义业务领域时，渲染细粒度领域筛选胶囊栏。"""
    domain_counts: dict[str, int] = {}
    for items in buckets.values():
        for it in items:
            dom = str(it.get("domain") or "")
            if dom:
                domain_counts[dom] = domain_counts.get(dom, 0) + 1
    active_domains = [(k, lbl, domain_counts[k]) for k, lbl in DOMAIN_META if domain_counts.get(k, 0) > 0]
    if len(active_domains) < 2:
        return ""
    pills = [
        '<button type="button" class="domain-pill" data-domain="all" aria-pressed="true">全部领域</button>'
    ]
    for dom_key, dom_label, cnt in active_domains:
        pills.append(
            f'<button type="button" class="domain-pill" data-domain="{dom_key}" '
            f'aria-pressed="false">{html.escape(dom_label)} ({cnt})</button>'
        )
    return (
        '<div class="domain-bar" role="group" aria-label="按业务领域筛选">'
        f'{"".join(pills)}'
        "</div>"
    )


def _normalize_annotation(raw: Any, idx: int) -> dict[str, Any] | None:
    """规范化单条图钉批注条目，确保字段完整、坐标合法、严重度受控。"""
    if not isinstance(raw, dict):
        return None
    asset = str(raw.get("asset") or "").strip()
    comment = str(raw.get("comment") or "").strip()
    if not asset or not comment:
        return None
    try:
        x_val = float(raw.get("x_pct", 50.0))
    except (TypeError, ValueError):
        x_val = 50.0
    try:
        y_val = float(raw.get("y_pct", 50.0))
    except (TypeError, ValueError):
        y_val = 50.0
    x_pct = round(max(0.0, min(100.0, x_val)), 2)
    y_pct = round(max(0.0, min(100.0, y_val)), 2)
    sev = str(raw.get("severity") or "P1").strip().upper()
    if sev not in ("P0", "P1", "P2"):
        sev = "P1"
    ann_id = str(raw.get("id") or f"ann-{idx + 1}").strip() or f"ann-{idx + 1}"
    created_at = str(raw.get("created_at") or datetime.now().isoformat(timespec="seconds"))
    return {
        "id": ann_id,
        "asset": asset,
        "x_pct": x_pct,
        "y_pct": y_pct,
        "severity": sev,
        "comment": comment,
        "resolved": bool(raw.get("resolved", False)),
        "created_at": created_at,
    }


def _load_seed_annotations(
    annotations_file: Path | str | None,
    initial_annotations: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """安全解析预加载的 review_annotations.json 与内存传入的初始批注列表。"""
    raw_items: list[Any] = []
    if annotations_file is not None:
        ann_path = Path(annotations_file)
        if ann_path.is_file():
            try:
                parsed = json.loads(ann_path.read_text(encoding="utf-8-sig"))
                if isinstance(parsed, dict) and isinstance(parsed.get("annotations"), list):
                    raw_items.extend(parsed["annotations"])
                elif isinstance(parsed, list):
                    raw_items.extend(parsed)
            except Exception:
                pass
    if initial_annotations:
        raw_items.extend(initial_annotations)

    result: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_items):
        norm = _normalize_annotation(item, len(result))
        if norm is None:
            continue
        if norm["id"] in seen_ids:
            norm["id"] = f"{norm['id']}-{idx + 1}"
        seen_ids.add(norm["id"])
        result.append(norm)
    return result


def _safe_json_for_script(obj: Any) -> str:
    """安全序列化内嵌于 <script> 的 JSON，避免 </script> 注入。"""
    return json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")


def build_review_board(
    project_dir: Path,
    out_html: Path,
    *,
    title: str = "yf-design 交付审阅看板",
    palette_name: str = "warm-editorial",
    comparisons: list[dict[str, Any]] | None = None,
    annotations_file: Path | str | None = None,
    initial_annotations: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """递归扫描项目目录并生成单文件离线交互式交付审阅看板 v4（浅/深双模式 + 灰度切换 + 三视图对比 + 领域筛选 + 图钉批注闭环）。"""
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

    valid_comparisons = _resolve_comparisons(comparisons, src_dir, out_path.parent)
    counts["comparisons"] = len(valid_comparisons)
    seed_annotations = _load_seed_annotations(annotations_file, initial_annotations)
    seed_annotations_json = _safe_json_for_script(seed_annotations)
    board_title_json = _safe_json_for_script(title)

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_project = html.escape(src_dir.name)
    esc_palette = html.escape(palette_name)
    comparisons_html = _render_comparisons_html(valid_comparisons)
    domain_bar_html = _render_domain_bar_html(buckets)
    sections_html = _render_cards_html(buckets)
    annotations_section_html = (
        '<section class="board-section annotations-section" data-section="annotations" aria-labelledby="sec-annotations">'
        '<div class="sec-head">'
        '<h2 id="sec-annotations">图钉批注清单与 AI 返工闭环</h2>'
        f'<span class="sec-count" id="ann-total-summary">{len(seed_annotations)} 条批注</span>'
        "</div>"
        '<div class="ann-toolbar" role="group" aria-label="批注导入导出与返工摘要">'
        '<button type="button" class="ctrl-btn" id="btn-export-ann">导出 review_annotations.json</button>'
        '<label for="input-import-ann" class="ctrl-btn ann-import-label">导入 JSON'
        '<input type="file" id="input-import-ann" class="ann-file-input" accept=".json,application/json" aria-label="导入批注 JSON 文件">'
        "</label>"
        '<button type="button" class="ctrl-btn" id="btn-copy-rework">复制 AI 返工摘要</button>'
        '<span class="ann-status-msg" id="ann-status-msg" aria-live="polite"></span>'
        "</div>"
        '<div class="ann-list" id="ann-list"></div>'
        "</section>"
    )
    main_parts = [p for p in (comparisons_html, sections_html, annotations_section_html) if p]
    main_html = "\n".join(main_parts)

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
.ctrl-btn, .tab-btn, .domain-pill, .compare-tab, .ba-preset-btn, .action-link, .dialog-close {{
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
.ctrl-btn:hover, .tab-btn:hover, .domain-pill:hover, .compare-tab:hover, .ba-preset-btn:hover, .action-link:hover, .dialog-close:hover {{
  background-color: var(--surface-alt);
  border-color: var(--accent);
}}
.ctrl-btn[aria-pressed="true"], .tab-btn[aria-pressed="true"], .domain-pill[aria-pressed="true"], .compare-tab[aria-selected="true"] {{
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
  margin: 16px 0 12px;
}}
.domain-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 0 0 24px;
}}
.domain-pill {{
  border-radius: 999px;
  padding: 8px 14px;
  font-size: 0.875rem;
}}
.board-section {{
  margin-bottom: 32px;
}}
.board-section[hidden], .card[hidden], .aux-drawer[hidden] {{
  display: none;
}}
.compare-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(420px, 100%), 1fr));
  gap: 18px;
}}
.compare-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: var(--shadow);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.compare-head {{
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.compare-title-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}
.compare-title {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: break-word;
}}
.compare-metrics {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}}
.metric-badge {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  line-height: 1.3;
}}
.metric-badge.status-pass {{
  background-color: var(--pass-bg);
  border-color: var(--pass-fg);
  color: var(--pass-fg);
}}
.metric-badge.status-fail {{
  background-color: var(--fail-bg);
  border-color: var(--fail-fg);
  color: var(--fail-fg);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .metric-badge.status-fail,
  :root:not([data-theme="light"]) .status-fail {{
    background-color: #3D1917;
    border-color: #823B36;
    color: #FFB8B3;
  }}
  :root:not([data-theme="light"]) .metric-badge.status-pass,
  :root:not([data-theme="light"]) .status-pass {{
    background-color: #122B1B;
    border-color: #2E6440;
    color: #93E4AC;
  }}
}}
:root[data-theme="dark"] .metric-badge.status-fail,
:root[data-theme="dark"] .status-fail {{
  background-color: #3D1917;
  border-color: #823B36;
  color: #FFB8B3;
}}
:root[data-theme="dark"] .metric-badge.status-pass,
:root[data-theme="dark"] .status-pass {{
  background-color: #122B1B;
  border-color: #2E6440;
  color: #93E4AC;
}}
.compare-tablist {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.compare-tab {{
  padding: 8px 14px;
  font-size: 0.875rem;
}}
.compare-panel {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}}
.compare-panel[hidden] {{
  display: none;
}}
.diff-stage {{
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.diff-img {{
  display: block;
  width: 100%;
  max-width: 100%;
  height: auto;
}}
.diff-summary-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px 16px;
  padding: 10px 12px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
  font-size: 0.875rem;
  color: var(--fg-sec);
  font-variant-numeric: tabular-nums;
}}
.diff-stat strong {{
  color: var(--fg);
  font-family: var(--font-mono);
}}
.sbs-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}}
.sbs-figure {{
  margin: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
  padding: 8px;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.sbs-caption {{
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: break-word;
}}
.sbs-img {{
  display: block;
  width: 100%;
  max-width: 100%;
  height: auto;
  border-radius: 6px;
  transition: filter 160ms ease;
}}
.compare-labels {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.compare-pill {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  background-color: var(--surface);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-size: 0.8125rem;
  font-weight: 600;
}}
.ba-stage {{
  position: relative;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
  touch-action: none;
  user-select: none;
  cursor: ew-resize;
}}
.ba-img {{
  display: block;
  width: 100%;
  max-width: 100%;
  transition: filter 160ms ease;
}}
.ba-after {{
  height: auto;
}}
.ba-before {{
  position: absolute;
  inset: 0;
  height: 100%;
  object-fit: cover;
  object-position: left top;
  clip-path: inset(0 calc(100% - var(--pos, 50%)) 0 0);
}}
.ba-divider {{
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--pos, 50%);
  width: 3px;
  background-color: #FFFFFF;
  box-shadow: 0 0 0 1px rgba(15, 23, 20, 0.82), 0 0 10px rgba(0, 0, 0, 0.35);
  transform: translateX(-50%);
  pointer-events: none;
}}
.ba-handle {{
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  width: 38px;
  height: 38px;
  border-radius: 999px;
  background-color: #FFFFFF;
  color: #14171A;
  border: 2px solid #14171A;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 0 0 2px rgba(255, 255, 255, 0.92), 0 4px 12px rgba(0, 0, 0, 0.32);
}}
@media (max-width: 480px) {{
  .ba-handle {{
    width: 28px;
    height: 28px;
  }}
  .ba-handle svg {{
    width: 14px;
    height: 14px;
  }}
}}
.ba-controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.ba-range {{
  flex: 1 1 160px;
  min-width: 0;
  max-width: 100%;
  min-height: 44px;
  margin: 0;
  accent-color: var(--accent);
  cursor: ew-resize;
}}
.ba-readout {{
  min-width: 48px;
  text-align: right;
  font-family: var(--font-mono);
  font-size: 0.9375rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
}}
.ba-presets {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.ba-preset-btn {{
  padding: 8px 12px;
  font-size: 0.875rem;
}}
.compare-caption {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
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
  object-fit: scale-down;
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
.is-grayscale .lightbox-img,
.is-grayscale .ba-img,
.is-grayscale .sbs-img {{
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
:root[data-theme="dark"] .is-grayscale .visual-thumb,
:root[data-theme="dark"] .is-grayscale .ba-img {{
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
  :root:not([data-theme="light"]) .is-grayscale .visual-thumb,
  :root:not([data-theme="light"]) .is-grayscale .ba-img {{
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
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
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
  width: min(94vw, 1080px);
  max-width: 94vw;
  max-height: 90vh;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: 16px;
  background-color: var(--surface);
  color: var(--fg);
  box-shadow: var(--shadow);
  overflow: hidden;
}}
dialog.lightbox::backdrop {{
  background-color: rgba(15, 14, 13, 0.72);
}}
.lightbox-inner {{
  padding: 16px;
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  gap: 12px;
  overflow: hidden;
}}
.lightbox-bar {{
  flex: 0 0 auto;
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
.lightbox-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}}
.lightbox-workspace {{
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 330px;
  gap: 14px;
  align-items: start;
  overflow: hidden;
}}
.lightbox-canvas-col {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  align-items: center;
}}
.lightbox-stage {{
  position: relative;
  display: inline-block;
  max-width: 100%;
  border-radius: 10px;
  overflow: visible;
}}
.lightbox-stage.is-annotating {{
  cursor: crosshair;
  outline: 2px dashed var(--accent);
  outline-offset: 2px;
}}
.pin-layer {{
  position: absolute;
  inset: 0;
  pointer-events: none;
}}
.pin-dot {{
  position: absolute;
  transform: translate(-50%, -50%);
  width: 30px;
  height: 30px;
  border-radius: 999px;
  border: 2px solid #FFFFFF;
  color: #FFFFFF;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
  line-height: 1;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.42);
  pointer-events: auto;
  cursor: pointer;
  padding: 0;
}}
.pin-dot.sev-p0 {{
  background-color: #A81E2B;
}}
.pin-dot.sev-p1 {{
  background-color: #8C4D08;
}}
.pin-dot.sev-p2 {{
  background-color: #0C5E58;
}}
.pin-dot.is-resolved {{
  opacity: 0.62;
  text-decoration: line-through;
}}
.pin-form {{
  width: 100%;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  border-radius: 12px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.pin-form[hidden] {{
  display: none;
}}
.pin-form-coord {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--accent);
}}
.pin-field {{
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.pin-field label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg);
}}
.pin-select, .pin-textarea {{
  width: 100%;
  min-height: 44px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  line-height: 1.4;
}}
.pin-textarea {{
  min-height: 60px;
  resize: vertical;
}}
.pin-form-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.lightbox-pins-panel {{
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  max-height: 70vh;
  overflow-y: auto;
}}
.lightbox-pins-title {{
  margin: 0;
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--fg);
}}
.lb-pin-list {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.lb-pin-item {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 8px 10px;
  font-size: 0.875rem;
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.lb-pin-item.is-resolved {{
  opacity: 1;
  border-style: dashed;
  background-color: var(--surface-alt);
}}
.pin-count-badge {{
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  background-color: #A81E2B;
  color: #FFFFFF;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
}}
.pin-count-badge[hidden] {{
  display: none;
}}
.ann-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-bottom: 14px;
}}
.ann-import-label {{
  position: relative;
  overflow: hidden;
}}
.ann-file-input {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  min-width: 44px;
  min-height: 44px;
  opacity: 0;
  cursor: pointer;
}}
.ann-status-msg {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--accent);
  overflow-wrap: anywhere;
}}
.ann-list {{
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.ann-row {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}}
.ann-row.is-resolved {{
  opacity: 1;
  border-style: dashed;
  background-color: var(--surface-alt);
}}
#ann-total-summary {{
  color: var(--fg-sec);
  font-weight: 600;
}}
.ann-row-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.ann-num {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  color: #FFFFFF;
}}
.ann-num.sev-p0 {{
  background-color: #A81E2B;
}}
.ann-num.sev-p1 {{
  background-color: #8C4D08;
}}
.ann-num.sev-p2 {{
  background-color: #0C5E58;
}}
.sev-pill {{
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  color: #FFFFFF;
}}
.sev-pill.sev-p0 {{
  background-color: #A81E2B;
}}
.sev-pill.sev-p1 {{
  background-color: #8C4D08;
}}
.sev-pill.sev-p2 {{
  background-color: #0C5E58;
}}
.ann-asset {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.ann-coord {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.ann-comment {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.ann-row-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
@media (max-width: 820px) {{
  .lightbox-workspace {{
    grid-template-columns: 1fr;
  }}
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
  .sbs-grid {{
    grid-template-columns: 1fr;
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
  {domain_bar_html}

  <main id="board-main">
    {main_html}
  </main>
</div>

<dialog class="lightbox" id="lightbox" aria-labelledby="lightbox-title">
  <div class="lightbox-inner">
    <div class="lightbox-bar">
      <h2 class="lightbox-title" id="lightbox-title">预览</h2>
      <div class="lightbox-actions">
        <button type="button" class="ctrl-btn" id="btn-annotate-mode" aria-pressed="false">开启图钉批注</button>
        <button type="button" class="dialog-close" id="lightbox-close">关闭</button>
      </div>
    </div>
    <div class="lightbox-workspace">
      <div class="lightbox-canvas-col">
        <div class="lightbox-stage" id="lightbox-stage">
          <img class="lightbox-img" id="lightbox-img" src="" alt="灯箱放大预览">
          <div class="pin-layer" id="lightbox-pin-layer" aria-label="图钉批注画布"></div>
        </div>
      </div>
      <aside class="lightbox-pins-panel" aria-labelledby="lb-pins-heading">
        <form class="pin-form" id="pin-form" hidden>
          <p class="pin-form-coord" id="pin-coord-readout">落针坐标：(50.00%, 50.00%)</p>
          <div class="pin-field">
            <label for="pin-severity">严重度等级</label>
            <select id="pin-severity" class="pin-select" name="severity">
              <option value="P0">P0 阻断（必须修复）</option>
              <option value="P1" selected>P1 重要（建议修改）</option>
              <option value="P2">P2 优化（细节微调）</option>
            </select>
          </div>
          <div class="pin-field">
            <label for="pin-comment">修改意见</label>
            <textarea id="pin-comment" class="pin-textarea" name="comment" rows="2" placeholder="请输入具体修改意见或 AI 返工要求..." required></textarea>
          </div>
          <div class="pin-form-actions">
            <button type="submit" class="ctrl-btn" id="pin-save-btn">保存批注</button>
            <button type="button" class="ctrl-btn" id="pin-cancel-btn">取消</button>
          </div>
        </form>
        <h3 class="lightbox-pins-title" id="lb-pins-heading">当前图片批注 (<span id="lb-pin-count">0</span>)</h3>
        <ul class="lb-pin-list" id="lb-pin-list"></ul>
      </aside>
    </div>
    <p class="lightbox-meta" id="lightbox-meta"></p>
  </div>
</dialog>

<script type="application/json" id="yf-seed-annotations">{seed_annotations_json}</script>
<script>
(() => {{
  const BOARD_TITLE = {board_title_json};
  const rootEl = document.documentElement;
  const boardRoot = document.getElementById('board-root');
  const grayBtn = document.getElementById('btn-gray');
  const themeBtn = document.getElementById('btn-theme');
  const tabs = Array.from(document.querySelectorAll('.tab-btn'));
  const domainPills = Array.from(document.querySelectorAll('.domain-pill'));
  const sections = Array.from(document.querySelectorAll('.board-section'));
  const dialog = document.getElementById('lightbox');
  const closeBtn = document.getElementById('lightbox-close');
  const annotateBtn = document.getElementById('btn-annotate-mode');
  const lbStage = document.getElementById('lightbox-stage');
  const lbImg = document.getElementById('lightbox-img');
  const lbPinLayer = document.getElementById('lightbox-pin-layer');
  const lbPinList = document.getElementById('lb-pin-list');
  const lbPinCount = document.getElementById('lb-pin-count');
  const lbTitle = document.getElementById('lightbox-title');
  const lbMeta = document.getElementById('lightbox-meta');
  const pinForm = document.getElementById('pin-form');
  const pinCoordReadout = document.getElementById('pin-coord-readout');
  const pinSeverity = document.getElementById('pin-severity');
  const pinComment = document.getElementById('pin-comment');
  const pinCancelBtn = document.getElementById('pin-cancel-btn');
  const annListEl = document.getElementById('ann-list');
  const annTotalSummary = document.getElementById('ann-total-summary');
  const annStatusMsg = document.getElementById('ann-status-msg');
  const btnExportAnn = document.getElementById('btn-export-ann');
  const inputImportAnn = document.getElementById('input-import-ann');
  const btnCopyRework = document.getElementById('btn-copy-rework');
  let lastTrigger = null;
  let activeCat = 'all';
  let activeDomain = 'all';
  let currentAsset = '';
  let annotateMode = false;
  let pendingCoord = null;
  let annotations = [];

  try {{
    const seedEl = document.getElementById('yf-seed-annotations');
    const parsedSeed = seedEl ? JSON.parse(seedEl.textContent || '[]') : [];
    if (Array.isArray(parsedSeed)) {{
      annotations = parsedSeed;
    }}
  }} catch (_) {{
    annotations = [];
  }}

  const clampPct = (v) => {{
    const n = Number(v);
    if (!Number.isFinite(n)) return 50.0;
    return Number(Math.max(0, Math.min(100, n)).toFixed(2));
  }};

  const normSeverity = (s) => {{
    const up = String(s || 'P1').trim().toUpperCase();
    return (up === 'P0' || up === 'P1' || up === 'P2') ? up : 'P1';
  }};

  const normalizeAnn = (raw, fallbackIdx) => {{
    if (!raw || typeof raw !== 'object') return null;
    const asset = String(raw.asset || '').trim();
    const comment = String(raw.comment || '').trim();
    if (!asset || !comment) return null;
    return {{
      id: String(raw.id || ('ann-' + Date.now() + '-' + (fallbackIdx + 1))),
      asset,
      x_pct: clampPct(raw.x_pct),
      y_pct: clampPct(raw.y_pct),
      severity: normSeverity(raw.severity),
      comment,
      resolved: Boolean(raw.resolved),
      created_at: String(raw.created_at || new Date().toISOString()),
    }};
  }};

  const setStatusMsg = (msg) => {{
    if (annStatusMsg) annStatusMsg.textContent = msg;
  }};

  const applyFilters = () => {{
    sections.forEach((sec) => {{
      const secName = sec.dataset.section || '';
      if (secName === 'comparisons' || secName === 'annotations') {{
        sec.hidden = !(activeCat === 'all' && activeDomain === 'all');
        return;
      }}
      const catMatch = activeCat === 'all' || secName === activeCat;
      if (!catMatch) {{
        sec.hidden = true;
        return;
      }}
      const cards = Array.from(sec.querySelectorAll('.card[data-domain]'));
      if (cards.length === 0) {{
        sec.hidden = false;
        return;
      }}
      let visibleTotal = 0;
      cards.forEach((card) => {{
        const domMatch = activeDomain === 'all' || card.dataset.domain === activeDomain;
        card.hidden = !domMatch;
        if (domMatch) visibleTotal += 1;
      }});
      const drawer = sec.querySelector('.aux-drawer');
      if (drawer) {{
        const drawerCards = Array.from(drawer.querySelectorAll('.card[data-domain]'));
        const drawerVisible = drawerCards.filter((c) => !c.hidden).length;
        drawer.hidden = drawerVisible === 0;
        if (activeDomain !== 'all' && drawerVisible > 0) {{
          const primaryVisible = visibleTotal - drawerVisible;
          if (primaryVisible === 0) drawer.open = true;
        }}
      }}
      sec.hidden = visibleTotal === 0;
    }});
  }};

  tabs.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      activeCat = btn.dataset.filter || 'all';
      tabs.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
      applyFilters();
    }});
  }});

  domainPills.forEach((pill) => {{
    pill.addEventListener('click', () => {{
      activeDomain = pill.dataset.domain || 'all';
      domainPills.forEach((p) => p.setAttribute('aria-pressed', String(p === pill)));
      applyFilters();
    }});
  }});

  document.querySelectorAll('.compare-card').forEach((card) => {{
    const viewTabs = Array.from(card.querySelectorAll('.compare-tab[role="tab"]'));
    const viewPanels = Array.from(card.querySelectorAll('.compare-panel[role="tabpanel"]'));
    if (viewTabs.length > 0 && viewPanels.length > 0) {{
      const activateView = (targetTab, shouldFocus) => {{
        const targetPanelId = targetTab.getAttribute('aria-controls');
        viewTabs.forEach((t) => {{
          const isActive = t === targetTab;
          t.setAttribute('aria-selected', String(isActive));
          t.setAttribute('tabindex', isActive ? '0' : '-1');
        }});
        viewPanels.forEach((p) => {{
          p.hidden = p.id !== targetPanelId;
        }});
        if (shouldFocus) targetTab.focus();
      }};
      viewTabs.forEach((t, tIdx) => {{
        t.addEventListener('click', () => activateView(t, false));
        t.addEventListener('keydown', (ev) => {{
          let nextIdx = -1;
          if (ev.key === 'ArrowRight') nextIdx = (tIdx + 1) % viewTabs.length;
          else if (ev.key === 'ArrowLeft') nextIdx = (tIdx - 1 + viewTabs.length) % viewTabs.length;
          else if (ev.key === 'Home') nextIdx = 0;
          else if (ev.key === 'End') nextIdx = viewTabs.length - 1;
          if (nextIdx >= 0) {{
            ev.preventDefault();
            activateView(viewTabs[nextIdx], true);
          }}
        }});
      }});
    }}

    const stage = card.querySelector('.ba-stage');
    const range = card.querySelector('.ba-range');
    const readout = card.querySelector('.ba-readout');
    if (!stage || !range) return;

    const setPos = (val) => {{
      const pct = Math.max(0, Math.min(100, Math.round(Number(val) || 0)));
      stage.style.setProperty('--pos', pct + '%');
      range.value = String(pct);
      if (readout) readout.textContent = pct + '%';
    }};

    range.addEventListener('input', () => setPos(range.value));
    card.querySelectorAll('.ba-preset-btn').forEach((pbtn) => {{
      pbtn.addEventListener('click', () => setPos(pbtn.dataset.pos || 50));
    }});

    let dragging = false;
    const updateFromClientX = (clientX) => {{
      const rect = stage.getBoundingClientRect();
      if (rect.width <= 0) return;
      const pct = ((clientX - rect.left) / rect.width) * 100;
      setPos(pct);
    }};
    stage.addEventListener('pointerdown', (ev) => {{
      dragging = true;
      if (typeof stage.setPointerCapture === 'function') {{
        try {{ stage.setPointerCapture(ev.pointerId); }} catch (_) {{}}
      }}
      updateFromClientX(ev.clientX);
    }});
    stage.addEventListener('pointermove', (ev) => {{
      if (!dragging) return;
      updateFromClientX(ev.clientX);
    }});
    const stopDrag = () => {{ dragging = false; }};
    stage.addEventListener('pointerup', stopDrag);
    stage.addEventListener('pointercancel', stopDrag);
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

  const syncThemeBtn = () => {{
    if (!themeBtn) return;
    const isDark = effectiveTheme() === 'dark';
    themeBtn.setAttribute('aria-pressed', String(isDark));
    themeBtn.textContent = isDark ? '切换为浅色' : '切换为深色';
  }};

  const applyTheme = (mode) => {{
    const resolved = mode === 'dark' ? 'dark' : 'light';
    rootEl.setAttribute('data-theme', resolved);
    syncThemeBtn();
  }};

  applyTheme(effectiveTheme());
  if (typeof MutationObserver === 'function') {{
    const mo = new MutationObserver(() => syncThemeBtn());
    mo.observe(rootEl, {{ attributes: true, attributeFilter: ['data-theme'] }});
  }}

  if (themeBtn) {{
    themeBtn.addEventListener('click', () => {{
      const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    }});
  }}

  const openLightboxForTrigger = (trigger) => {{
    if (!dialog || !lbImg || !lbTitle || !lbMeta || !trigger) return;
    lastTrigger = trigger;
    currentAsset = trigger.dataset.rel || '';
    lbImg.src = trigger.dataset.src || '';
    lbImg.alt = trigger.dataset.name || '灯箱放大预览';
    lbTitle.textContent = trigger.dataset.name || '预览';
    lbMeta.textContent = currentAsset + ' · ' + (trigger.dataset.meta || '');
    if (pinForm) pinForm.hidden = true;
    pendingCoord = null;
    renderLightboxPins();
    if (typeof dialog.showModal === 'function') {{
      if (!dialog.open) dialog.showModal();
    }} else {{
      dialog.setAttribute('open', 'open');
    }}
    if (closeBtn) closeBtn.focus();
  }};

  const openLightboxForAsset = (assetPath) => {{
    const triggers = Array.from(document.querySelectorAll('.visual-trigger'));
    const match = triggers.find((t) => (t.dataset.rel || '') === assetPath);
    if (match) {{
      const drawer = match.closest('.aux-drawer');
      if (drawer) drawer.open = true;
      openLightboxForTrigger(match);
    }}
  }};

  const setAnnotateMode = (enabled) => {{
    annotateMode = Boolean(enabled);
    if (annotateBtn) {{
      annotateBtn.setAttribute('aria-pressed', String(annotateMode));
      annotateBtn.textContent = annotateMode ? '图钉批注：开（点击图片落针）' : '开启图钉批注';
    }}
    if (lbStage) lbStage.classList.toggle('is-annotating', annotateMode);
    if (!annotateMode && pinForm) {{
      pinForm.hidden = true;
      pendingCoord = null;
    }}
  }};

  const renderCardBadges = () => {{
    const countsByAsset = {{}};
    annotations.forEach((a) => {{
      countsByAsset[a.asset] = (countsByAsset[a.asset] || 0) + 1;
    }});
    document.querySelectorAll('.pin-count-badge[data-pin-count-for]').forEach((badge) => {{
      const asset = badge.getAttribute('data-pin-count-for') || '';
      const cnt = countsByAsset[asset] || 0;
      badge.textContent = cnt + ' 批注';
      badge.hidden = cnt === 0;
    }});
  }};

  const renderLightboxPins = () => {{
    if (!lbPinLayer || !lbPinList || !lbPinCount) return;
    lbPinLayer.innerHTML = '';
    lbPinList.innerHTML = '';
    const indexed = [];
    annotations.forEach((a, idx) => {{
      if (a.asset === currentAsset) indexed.push({{ ann: a, num: idx + 1 }});
    }});
    lbPinCount.textContent = String(indexed.length);
    if (indexed.length === 0) {{
      const emptyLi = document.createElement('li');
      emptyLi.className = 'lb-pin-item';
      emptyLi.textContent = '当前图片暂无图钉批注。';
      lbPinList.appendChild(emptyLi);
      return;
    }}
    indexed.forEach(({{ ann, num }}) => {{
      const sevCls = 'sev-' + ann.severity.toLowerCase();
      const dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'pin-dot ' + sevCls + (ann.resolved ? ' is-resolved' : '');
      dot.style.left = ann.x_pct + '%';
      dot.style.top = ann.y_pct + '%';
      dot.textContent = '#' + num;
      dot.dataset.pinId = ann.id;
      dot.setAttribute('aria-label', '图钉 #' + num + ' ' + ann.severity + ': ' + ann.comment);
      dot.title = '#' + num + ' [' + ann.severity + '] ' + ann.comment;
      lbPinLayer.appendChild(dot);

      const li = document.createElement('li');
      li.className = 'lb-pin-item' + (ann.resolved ? ' is-resolved' : '');
      const head = document.createElement('div');
      head.className = 'ann-row-head';
      const numSpan = document.createElement('span');
      numSpan.className = 'ann-num ' + sevCls;
      numSpan.textContent = '#' + num;
      const sevSpan = document.createElement('span');
      sevSpan.className = 'sev-pill ' + sevCls;
      sevSpan.textContent = ann.severity;
      const coordSpan = document.createElement('span');
      coordSpan.className = 'ann-coord';
      coordSpan.textContent = '(' + ann.x_pct.toFixed(2) + '%, ' + ann.y_pct.toFixed(2) + '%)';
      head.appendChild(numSpan);
      head.appendChild(sevSpan);
      head.appendChild(coordSpan);

      const body = document.createElement('p');
      body.className = 'ann-comment';
      body.textContent = ann.comment;

      li.appendChild(head);
      li.appendChild(body);
      lbPinList.appendChild(li);
    }});
  }};

  const renderAnnotationList = () => {{
    if (annTotalSummary) {{
      const unresolved = annotations.filter((a) => !a.resolved).length;
      annTotalSummary.textContent = annotations.length + ' 条批注（待解决 ' + unresolved + ' 条）';
    }}
    renderCardBadges();
    renderLightboxPins();
    if (!annListEl) return;
    annListEl.innerHTML = '';
    if (annotations.length === 0) {{
      const p = document.createElement('p');
      p.className = 'empty-state';
      p.textContent = '暂无图钉批注。点击任意视觉产物卡片打开灯箱，开启「开启图钉批注」并在图片上点击即可落针。';
      annListEl.appendChild(p);
      return;
    }}
    annotations.forEach((ann, idx) => {{
      const num = idx + 1;
      const sevCls = 'sev-' + ann.severity.toLowerCase();
      const row = document.createElement('article');
      row.className = 'ann-row' + (ann.resolved ? ' is-resolved' : '');
      row.dataset.annId = ann.id;

      const head = document.createElement('div');
      head.className = 'ann-row-head';
      const numEl = document.createElement('span');
      numEl.className = 'ann-num ' + sevCls;
      numEl.textContent = '#' + num;
      const sevEl = document.createElement('span');
      sevEl.className = 'sev-pill ' + sevCls;
      sevEl.textContent = ann.severity;
      const assetEl = document.createElement('span');
      assetEl.className = 'ann-asset';
      assetEl.textContent = ann.asset;
      const coordEl = document.createElement('span');
      coordEl.className = 'ann-coord';
      coordEl.textContent = '(' + ann.x_pct.toFixed(2) + '%, ' + ann.y_pct.toFixed(2) + '%)';
      head.appendChild(numEl);
      head.appendChild(sevEl);
      head.appendChild(assetEl);
      head.appendChild(coordEl);

      const commentEl = document.createElement('p');
      commentEl.className = 'ann-comment';
      commentEl.textContent = ann.comment;

      const actions = document.createElement('div');
      actions.className = 'ann-row-actions';

      const resolveBtn = document.createElement('button');
      resolveBtn.type = 'button';
      resolveBtn.className = 'ctrl-btn';
      resolveBtn.setAttribute('aria-pressed', String(ann.resolved));
      resolveBtn.textContent = ann.resolved ? '已解决 ✓' : '标记已解决';
      resolveBtn.addEventListener('click', () => {{
        ann.resolved = !ann.resolved;
        renderAnnotationList();
      }});

      const jumpBtn = document.createElement('button');
      jumpBtn.type = 'button';
      jumpBtn.className = 'ctrl-btn';
      jumpBtn.textContent = '跳转灯箱';
      jumpBtn.addEventListener('click', () => openLightboxForAsset(ann.asset));

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'ctrl-btn';
      delBtn.textContent = '删除';
      delBtn.addEventListener('click', () => {{
        annotations = annotations.filter((x) => x.id !== ann.id);
        renderAnnotationList();
      }});

      actions.appendChild(resolveBtn);
      actions.appendChild(jumpBtn);
      actions.appendChild(delBtn);

      row.appendChild(head);
      row.appendChild(commentEl);
      row.appendChild(actions);
      annListEl.appendChild(row);
    }});
  }};

  const addAnnotation = (raw) => {{
    const norm = normalizeAnn(raw, annotations.length);
    if (!norm) return null;
    annotations.push(norm);
    renderAnnotationList();
    return {{ ...norm }};
  }};

  const exportJson = () => ({{
    schema: 'yf-design-review-annotations/v1',
    board_title: BOARD_TITLE,
    exported_at: new Date().toISOString(),
    annotations: annotations.map((a) => ({{
      id: a.id,
      asset: a.asset,
      x_pct: a.x_pct,
      y_pct: a.y_pct,
      severity: a.severity,
      comment: a.comment,
      resolved: Boolean(a.resolved),
      created_at: a.created_at,
    }})),
  }});

  const importJson = (payload) => {{
    let parsed = payload;
    if (typeof payload === 'string') {{
      parsed = JSON.parse(payload);
    }}
    const arr = Array.isArray(parsed)
      ? parsed
      : (parsed && Array.isArray(parsed.annotations) ? parsed.annotations : []);
    const next = [];
    arr.forEach((item, i) => {{
      const norm = normalizeAnn(item, i);
      if (norm) next.push(norm);
    }});
    annotations = next;
    renderAnnotationList();
    return annotations.map((a) => ({{ ...a }}));
  }};

  window.__yfReviewBoard = {{
    getAnnotations: () => annotations.map((a) => ({{ ...a }})),
    addAnnotation,
    exportJson,
    importJson,
  }};

  if (annotateBtn) {{
    annotateBtn.addEventListener('click', () => setAnnotateMode(!annotateMode));
  }}

  if (lbStage && lbImg) {{
    lbStage.addEventListener('click', (ev) => {{
      if (!annotateMode || !currentAsset) return;
      if (ev.target && ev.target.closest && ev.target.closest('.pin-dot')) return;
      const rect = lbImg.getBoundingClientRect();
      if (rect.width <= 0 || rect.height <= 0) return;
      const xPct = clampPct(((ev.clientX - rect.left) / rect.width) * 100);
      const yPct = clampPct(((ev.clientY - rect.top) / rect.height) * 100);
      pendingCoord = {{ x_pct: xPct, y_pct: yPct }};
      if (pinCoordReadout) {{
        pinCoordReadout.textContent = '落针坐标：(' + xPct.toFixed(2) + '%, ' + yPct.toFixed(2) + '%)';
      }}
      if (pinForm) {{
        pinForm.hidden = false;
        if (pinComment) {{
          pinComment.value = '';
          pinComment.focus();
        }}
      }}
    }});
  }}

  if (pinForm) {{
    pinForm.addEventListener('submit', (ev) => {{
      ev.preventDefault();
      if (!currentAsset || !pendingCoord) return;
      const commentVal = pinComment ? pinComment.value.trim() : '';
      if (!commentVal) return;
      const sevVal = pinSeverity ? pinSeverity.value : 'P1';
      addAnnotation({{
        asset: currentAsset,
        x_pct: pendingCoord.x_pct,
        y_pct: pendingCoord.y_pct,
        severity: sevVal,
        comment: commentVal,
        resolved: false,
      }});
      pendingCoord = null;
      pinForm.hidden = true;
      if (pinComment) pinComment.value = '';
      setStatusMsg('已新增批注 #' + annotations.length);
    }});
  }}

  if (pinCancelBtn && pinForm) {{
    pinCancelBtn.addEventListener('click', () => {{
      pendingCoord = null;
      pinForm.hidden = true;
    }});
  }}

  if (btnExportAnn) {{
    btnExportAnn.addEventListener('click', () => {{
      const payload = exportJson();
      const blob = new Blob([JSON.stringify(payload, null, 2) + '\\n'], {{ type: 'application/json;charset=utf-8' }});
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'review_annotations.json';
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setStatusMsg('已导出 review_annotations.json（' + payload.annotations.length + ' 条）');
    }});
  }}

  if (inputImportAnn) {{
    inputImportAnn.addEventListener('change', () => {{
      const file = inputImportAnn.files && inputImportAnn.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {{
        try {{
          const loaded = importJson(String(reader.result || ''));
          setStatusMsg('已导入 ' + loaded.length + ' 条批注');
        }} catch (_) {{
          setStatusMsg('导入失败：JSON 格式无效');
        }}
      }};
      reader.readAsText(file, 'utf-8');
      inputImportAnn.value = '';
    }});
  }}

  if (btnCopyRework) {{
    btnCopyRework.addEventListener('click', async () => {{
      const unresolved = annotations.filter((a) => !a.resolved);
      if (unresolved.length === 0) {{
        setStatusMsg('当前无未解决批注可复制');
        return;
      }}
      const sevOrder = {{ P0: 0, P1: 1, P2: 2 }};
      const sorted = unresolved.slice().sort((a, b) => (sevOrder[a.severity] ?? 9) - (sevOrder[b.severity] ?? 9));
      const lines = ['## AI 返工清单（' + BOARD_TITLE + '）', ''];
      sorted.forEach((a, i) => {{
        lines.push((i + 1) + '. **[' + a.severity + ']** `' + a.asset + '` @ (' + a.x_pct.toFixed(2) + '%, ' + a.y_pct.toFixed(2) + '%) — ' + a.comment);
      }});
      const md = lines.join('\\n');
      try {{
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {{
          await navigator.clipboard.writeText(md);
          setStatusMsg('已复制 ' + sorted.length + ' 条未解决批注为 Markdown 返工摘要');
        }} else {{
          setStatusMsg('已生成 ' + sorted.length + ' 条返工摘要（当前环境无剪贴板权限）');
        }}
      }} catch (_) {{
        setStatusMsg('已生成 ' + sorted.length + ' 条返工摘要');
      }}
    }});
  }}

  document.querySelectorAll('.visual-trigger').forEach((trigger) => {{
    trigger.addEventListener('click', () => openLightboxForTrigger(trigger));
  }});

  const restoreFocus = () => {{
    setAnnotateMode(false);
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

  renderAnnotationList();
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
        "annotations_count": len(seed_annotations),
        "version": "v4",
    }


def _parse_compare_cli_arg(raw: str) -> dict[str, str]:
    """解析 CLI `--compare` 参数："标题|前图路径|后图路径" 或 "标题|前图路径|后图路径|前标签|后标签"。"""
    parts = [p.strip() for p in str(raw or "").split("|")]
    if len(parts) < 3 or not parts[1] or not parts[2]:
        raise ValueError(f"--compare 格式无效：{raw!r}，应为 '标题|前图路径|后图路径[|前标签|后标签]'")
    entry: dict[str, str] = {
        "title": parts[0] or "改版前后对比",
        "before_img": parts[1],
        "after_img": parts[2],
    }
    if len(parts) >= 4 and parts[3]:
        entry["before_label"] = parts[3]
    if len(parts) >= 5 and parts[4]:
        entry["after_label"] = parts[4]
    return entry


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成 yf-design 单文件离线交互式交付审阅看板")
    parser.add_argument("project_dir", type=Path, help="要扫描的项目交付目录")
    parser.add_argument("--out", required=True, type=Path, help="输出离线 review.html 路径")
    parser.add_argument("--title", default="yf-design 交付审阅看板", help="看板标题")
    parser.add_argument("--palette", default="warm-editorial", help="OKLCH 策展或学术色板名")
    parser.add_argument(
        "--compare",
        action="append",
        default=[],
        help='添加交互式前后对比滑块，格式 "标题|前图路径|后图路径" 或 "标题|前图路径|后图路径|前标签|后标签"',
    )
    parser.add_argument(
        "--annotations",
        type=Path,
        default=None,
        help="预加载已有 review_annotations.json 路径",
    )
    parser.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 摘要")
    args = parser.parse_args(argv)

    parsed_comparisons = [_parse_compare_cli_arg(c) for c in (args.compare or [])]
    result = build_review_board(
        args.project_dir,
        args.out,
        title=args.title,
        palette_name=args.palette,
        comparisons=parsed_comparisons or None,
        annotations_file=args.annotations,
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
