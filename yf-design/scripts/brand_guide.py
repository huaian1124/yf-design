"""yf-design v4.6.0 零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 视觉识别规范书引擎。

零新增第三方依赖：
- 矢量徽标与色板：复用 `brand_kit.py` 五大几何原语与 `palette.py` OKLCH 对比度算法；
- 矢量二维码：复用 `qr_svg.py` ISO/IEC 18004 纯标准库编码器；
- 双模式安全令牌：复用 `thesis_audit._build_mode_vars` 保障浅/深双模式 WCAG ≥4.85:1；
- 透明 PNG / Favicon / OG 卡片光栅化与分页 A4 PDF 导出：复用 `poster.open_browser()` Playwright Chromium + `PIL` + `pymupdf`。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import html
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import brand_kit
from palette import (
    ALL_PALETTES,
    _parse_hex,
    build_poster_palette,
    build_semantic_tokens,
    check_wcag_contrast,
    contrast_ratio,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
)
import poster as poster_mod
import qr_svg
import thesis_audit

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]


_FONT_STACK_SANS = "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC','Segoe UI',system-ui,sans-serif"
_FONT_STACK_SERIF = "'Noto Serif SC','Source Han Serif SC','Songti SC',Georgia,serif"
_FONT_STACK_MONO = "'Consolas','Cascadia Mono','SFMono-Regular',ui-monospace,monospace"


def hex_to_cmyk(hex_color: str) -> tuple[int, int, int, int]:
    """将 #RRGGBB（或 #RGB）精确换算为四色印刷 CMYK 百分比整数元组 (0..100)。"""
    r, g, b = _parse_hex(hex_color)
    r_f, g_f, b_f = r / 255.0, g / 255.0, b / 255.0
    k = 1.0 - max(r_f, g_f, b_f)
    if k >= 1.0 - 1e-12:
        return (0, 0, 0, 100)
    denom = 1.0 - k
    c = (1.0 - r_f - k) / denom
    m = (1.0 - g_f - k) / denom
    y = (1.0 - b_f - k) / denom
    return (
        max(0, min(100, int(round(c * 100.0)))),
        max(0, min(100, int(round(m * 100.0)))),
        max(0, min(100, int(round(y * 100.0)))),
        max(0, min(100, int(round(k * 100.0)))),
    )


def _norm_hex(raw: str) -> str:
    r, g, b = _parse_hex(raw)
    return f"#{r:02X}{g:02X}{b:02X}"


def _format_color_record(name: str, role: str, hex_val: str) -> dict[str, Any]:
    """生成完整色值记录（HEX / RGB / OKLCH / CMYK）。"""
    hx = _norm_hex(hex_val)
    r, g, b = _parse_hex(hx)
    L, C, h = hex_to_oklch(hx)
    c, m, y, k = hex_to_cmyk(hx)
    return {
        "name": name,
        "role": role,
        "hex": hx,
        "rgb": f"rgb({r}, {g}, {b})",
        "oklch": f"oklch({L:.3f} {C:.3f} {h:.1f}°)",
        "cmyk": f"C{c} M{m} Y{y} K{k}",
        "cmyk_tuple": [c, m, y, k],
    }


def _estimate_text_width(text: str, font_size: float, letter_spacing_em: float = 0.02) -> float:
    """估算中英文混排字符串在 SVG 中的视觉宽度，用于动态扩展横版/竖版 viewBox。"""
    if not text:
        return 0.0
    total = 0.0
    for ch in text:
        code = ord(ch)
        if (
            0x2E80 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
        ):
            factor = 1.04
        elif ch in "WM@%&":
            factor = 0.88
        elif ch in "ilI1.,'|:; !":
            factor = 0.38
        elif ch.isupper():
            factor = 0.72
        else:
            factor = 0.62
        total += font_size * (factor + letter_spacing_em)
    return total


def _build_mark_inner(
    style_key: str,
    raw_mono: str,
    *,
    badge_fill: str,
    badge_ring: str,
    on_accent: str,
    accent: str,
    accent_dark: str,
    accent_soft: str,
    border: str,
    ink: str,
    mono_fg: str,
    mono_mode: str | None = None,
) -> str:
    """构建 120×120 坐标空间内的 5 种几何品牌徽标原语（支持全彩 / 单色深墨 / 单色反白）。"""
    mono = html.escape(raw_mono)
    mono_first = html.escape(raw_mono[0])
    mono_size = 34 if len(raw_mono) == 1 else 28

    if mono_mode in ("dark", "light"):
        m_fg = "#141210" if mono_mode == "dark" else "#FAF8F4"
        m_cut = "#FAF8F4" if mono_mode == "dark" else "#141210"
        if style_key == "hexagon":
            return (
                f'<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="{m_fg}"/>'
                f'<polygon points="60,21 94,40.5 94,79.5 60,99 26,79.5 26,40.5" fill="none" stroke="{m_cut}" stroke-opacity="0.72" stroke-width="2"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
            )
        if style_key == "monogram":
            return (
                f'<rect x="14" y="14" width="92" height="92" rx="22" fill="none" stroke="{m_fg}" stroke-width="3.5"/>'
                f'<line x1="28" y1="92" x2="92" y2="28" stroke="{m_fg}" stroke-opacity="0.32" stroke-width="2"/>'
                f'<circle cx="90" cy="30" r="5" fill="{m_fg}"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size + 2}" font-weight="700" fill="{m_fg}">{mono}</text>'
            )
        if style_key == "circle-badge":
            return (
                f'<circle cx="60" cy="60" r="48" fill="{m_fg}"/>'
                f'<circle cx="60" cy="60" r="39" fill="none" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-dasharray="4 3"/>'
                f'<line x1="28" y1="60" x2="36" y2="60" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-linecap="round"/>'
                f'<line x1="84" y1="60" x2="92" y2="60" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-linecap="round"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
            )
        if style_key == "minimal-grid":
            return (
                f'<rect x="16" y="16" width="40" height="40" rx="9" fill="{m_fg}"/>'
                f'<rect x="64" y="16" width="40" height="40" rx="9" fill="{m_fg}" fill-opacity="0.18" stroke="{m_fg}" stroke-width="2"/>'
                f'<rect x="16" y="64" width="40" height="40" rx="9" fill="{m_fg}" fill-opacity="0.62"/>'
                f'<circle cx="84" cy="84" r="20" fill="{m_fg}" fill-opacity="0.86"/>'
                f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="{m_cut}">{mono_first}</text>'
            )
        return (
            f'<polygon points="60,10 110,60 60,110 10,60" fill="{m_fg}" fill-opacity="0.78"/>'
            f'<polygon points="60,20 100,60 60,100 20,60" fill="{m_fg}" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
        )

    if style_key == "hexagon":
        return (
            f'<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="{badge_fill}"/>'
            f'<polygon points="60,21 94,40.5 94,79.5 60,99 26,79.5 26,40.5" fill="none" stroke="{badge_ring}" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )
    if style_key == "monogram":
        return (
            f'<rect x="14" y="14" width="92" height="92" rx="22" fill="{accent_soft}" stroke="{accent}" stroke-width="3"/>'
            f'<line x1="28" y1="92" x2="92" y2="28" stroke="{border}" stroke-width="2"/>'
            f'<circle cx="90" cy="30" r="5" fill="{accent}"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size + 2}" font-weight="700" fill="{mono_fg}">{mono}</text>'
        )
    if style_key == "circle-badge":
        return (
            f'<circle cx="60" cy="60" r="48" fill="{badge_fill}"/>'
            f'<circle cx="60" cy="60" r="39" fill="none" stroke="{badge_ring}" stroke-width="2" stroke-dasharray="4 3"/>'
            f'<line x1="28" y1="60" x2="36" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<line x1="84" y1="60" x2="92" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )
    if style_key == "minimal-grid":
        return (
            f'<rect x="16" y="16" width="40" height="40" rx="9" fill="{badge_fill}"/>'
            f'<rect x="64" y="16" width="40" height="40" rx="9" fill="{accent_soft}" stroke="{accent}" stroke-width="2"/>'
            f'<rect x="16" y="64" width="40" height="40" rx="9" fill="{accent_dark}"/>'
            f'<circle cx="84" cy="84" r="20" fill="{ink}"/>'
            f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="{on_accent}">{mono_first}</text>'
        )
    return (
        f'<polygon points="60,10 110,60 60,110 10,60" fill="{accent_dark}"/>'
        f'<polygon points="60,20 100,60 60,100 20,60" fill="{badge_fill}" stroke="{badge_ring}" stroke-width="2"/>'
        f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
    )


def _strip_xml_decl(svg_text: str) -> str:
    """移除 SVG 开头的 XML 声明，以便直接内联嵌入 HTML。"""
    return re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg_text.strip(), count=1)


def _build_tokens_css(brand: str, palette_name: str, theme: dict[str, Any]) -> str:
    """生成完整 OKLCH 品牌 CSS 变量令牌文件（含浅色/深色双模式语义令牌）。"""
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = thesis_audit._build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = thesis_audit._build_mode_vars(tokens["dark"], is_dark=True)

    lines = [
        f"/* {brand} — OKLCH Brand Design Tokens (palette: {palette_name}) */",
        "/* Auto-generated by yf-design brand_guide.py (zero-Tailwind) */",
        ":root {",
        "  color-scheme: light dark;",
        f"  --brand-font-display: {_FONT_STACK_SERIF};",
        f"  --brand-font-sans: {_FONT_STACK_SANS};",
        f"  --brand-font-mono: {_FONT_STACK_MONO};",
        f"  --brand-accent: {theme['accent']};",
    ]
    for step, hx in theme["accent_scale"].items():
        lines.append(f"  --brand-accent-{step}: {hx};")
    for step, hx in theme["neutral_scale"].items():
        lines.append(f"  --brand-neutral-{step}: {hx};")
    for k, v in light_vars.items():
        lines.append(f"  {k}: {v};")
    lines.append("}")
    lines.append("")
    lines.append("@media (prefers-color-scheme: dark) {")
    lines.append('  :root:not([data-theme="light"]) {')
    for k, v in dark_vars.items():
        lines.append(f"    {k}: {v};")
    lines.append("  }")
    lines.append("}")
    lines.append("")
    lines.append(':root[data-theme="dark"] {')
    lines.append("  color-scheme: dark;")
    for k, v in dark_vars.items():
        lines.append(f"  {k}: {v};")
    lines.append("}")
    lines.append("")
    return "\n".join(lines)


def _visual_char_units(text: str) -> float:
    """按 CJK=1.0、ASCII=0.58 计算字符串视觉字符宽度单位，用于紧致横版 Logo 包络估算。"""
    if not text:
        return 0.0
    units = 0.0
    for ch in text:
        code = ord(ch)
        if (
            0x2E80 <= code <= 0x9FFF
            or 0xF900 <= code <= 0xFAFF
            or 0xFF00 <= code <= 0xFFEF
        ):
            units += 1.0
        else:
            units += 0.58
    return units


def _split_balanced_tagline(text: str) -> tuple[str, ...]:
    """将 12–24 字长中文标语按视觉中点均衡拆分为两行，避免 15+2 寡行断句。"""
    clean = (text or "").strip()
    if not clean:
        return ("",)
    n = len(clean)
    cjk_count = sum(
        1
        for ch in clean
        if 0x2E80 <= ord(ch) <= 0x9FFF or 0xF900 <= ord(ch) <= 0xFAFF
    )
    if 12 <= n <= 24 and cjk_count >= 10:
        # 优先在贴近中点的标点或间隔符处断行
        lo, hi = int(n * 0.35), int(n * 0.65)
        for sep in ("，", "。", "；", "、", "：", ",", "·", " "):
            idx = clean.find(sep, lo, hi + 1)
            if idx != -1:
                if sep in ("·", " "):
                    left = clean[:idx].strip()
                    right = clean[idx + 1 :].strip()
                else:
                    left = clean[: idx + 1].strip()
                    right = clean[idx + 1 :].strip()
                if left and right:
                    return (left, right)
        mid = (n + 1) // 2
        return (clean[:mid], clean[mid:])
    return (clean,)


def _mark_left_inset(style_key: str) -> int:
    """返回 120×120 坐标空间内各几何原语的真实左边界坐标。"""
    return {
        "hexagon": 18,
        "monogram": 14,
        "circle-badge": 12,
        "minimal-grid": 16,
        "diamond": 10,
    }.get(style_key, 12)


def _compute_horiz_metrics(clean_brand: str, clean_sub: str, style_key: str) -> dict[str, int]:
    """按实际品牌名与副标视觉宽度精准计算紧致横版 Logo 画布与内容包络坐标。"""
    brand_vis_w = _visual_char_units(clean_brand)
    sub_vis_w = _visual_char_units(clean_sub) if clean_sub else 0.0
    text_w = max(brand_vis_w * 30.0, sub_vis_w * 13.5)
    vb_w = max(230, int(round(124.0 + text_w + 24.0)))
    mark_left = _mark_left_inset(style_key)
    content_right = min(vb_w - 14, max(124 + int(round(text_w)), 140))
    return {
        "vb_w": vb_w,
        "vb_h": 120,
        "mark_left": mark_left,
        "content_right": content_right,
        "content_w": content_right - mark_left,
        "content_h": 96,
    }


def _build_clearspace_svg(
    *,
    esc_brand: str,
    mark_color: str,
    wordmark_svg: str,
    metrics: dict[str, int],
    guide_accent: str,
    guide_muted: str,
    guide_bg: str,
    guide_border: str,
    accent_soft: str,
    inline_themed: bool = False,
) -> tuple[str, int, int]:
    """按徽标真实实体高度 96（半高 x = 48）与紧致内容包络盒生成制图与安全净空规范 SVG。"""
    unit_x = 48
    content_w = metrics["content_w"]
    content_h = metrics["content_h"]  # 96
    mark_left = metrics["mark_left"]
    pad_left = 56
    pad_right = 28
    pad_top = 24
    pad_bottom = 24
    box_x0 = pad_left
    box_y0 = pad_top
    box_w = content_w + 2 * unit_x
    box_h = content_h + 2 * unit_x
    inner_x0 = box_x0 + unit_x
    inner_y0 = box_y0 + unit_x
    logo_tx = inner_x0 - mark_left
    logo_ty = inner_y0 - 12
    cs_w = box_x0 + box_w + pad_right
    cs_h = box_y0 + box_h + pad_bottom

    arr_id = "cs-arr-inline" if inline_themed else "cs-arr"
    c_accent = "var(--accent)" if inline_themed else guide_accent
    c_muted = "var(--fg-sec)" if inline_themed else guide_muted
    c_border = "var(--border-strong)" if inline_themed else guide_border
    corner_fill = "var(--accent)" if inline_themed else accent_soft
    corner_opacity = "0.16" if inline_themed else "0.65"
    outer_bg_rect = (
        ""
        if inline_themed
        else f'  <rect x="0.5" y="0.5" width="{cs_w - 1}" height="{cs_h - 1}" rx="12" fill="{guide_bg}" stroke="{guide_border}"/>\n'
    )

    svg_text = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {cs_w} {cs_h}" width="{cs_w}" height="{cs_h}" role="img">\n'
        f"  <title>{esc_brand} — 标志制图与安全净空规范</title>\n"
        f"  <defs>\n"
        f'    <marker id="{arr_id}" viewBox="0 0 10 10" refX="5" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">\n'
        f'      <path d="M 1 2 L 8 5 L 1 8 z" fill="{c_accent}"/>\n'
        f"    </marker>\n"
        f"  </defs>\n"
        f"{outer_bg_rect}"
        # 四角 1x 安全净空指示方块（精确对齐真实实体包络盒）
        f'  <rect x="{box_x0}" y="{box_y0}" width="{unit_x}" height="{unit_x}" fill="{corner_fill}" fill-opacity="{corner_opacity}"/>\n'
        f'  <rect x="{inner_x0 + content_w}" y="{box_y0}" width="{unit_x}" height="{unit_x}" fill="{corner_fill}" fill-opacity="{corner_opacity}"/>\n'
        f'  <rect x="{box_x0}" y="{inner_y0 + content_h}" width="{unit_x}" height="{unit_x}" fill="{corner_fill}" fill-opacity="{corner_opacity}"/>\n'
        f'  <rect x="{inner_x0 + content_w}" y="{inner_y0 + content_h}" width="{unit_x}" height="{unit_x}" fill="{corner_fill}" fill-opacity="{corner_opacity}"/>\n'
        # 外侧 1x 虚线安全净空框
        f'  <rect x="{box_x0}" y="{box_y0}" width="{box_w}" height="{box_h}" fill="none" stroke="{c_accent}" stroke-width="1.6" stroke-dasharray="6 4"/>\n'
        # 内部真实内容包络虚线框与中心十字辅助线
        f'  <rect x="{inner_x0}" y="{inner_y0}" width="{content_w}" height="{content_h}" fill="none" stroke="{c_border}" stroke-width="1.1" stroke-dasharray="3 3"/>\n'
        f'  <line x1="{box_x0}" y1="{inner_y0 + unit_x}" x2="{box_x0 + box_w}" y2="{inner_y0 + unit_x}" stroke="{c_border}" stroke-width="1" stroke-dasharray="2 4"/>\n'
        f'  <line x1="{logo_tx + 108}" y1="{box_y0}" x2="{logo_tx + 108}" y2="{box_y0 + box_h}" stroke="{c_border}" stroke-width="1" stroke-dasharray="2 4"/>\n'
        # 顶部 / 底部 / 左侧 / 右侧 1x 双箭头标尺（14px bold 保障移动端清晰可读）
        f'  <line x1="{logo_tx + 60}" y1="{box_y0 + 4}" x2="{logo_tx + 60}" y2="{inner_y0 - 4}" stroke="{c_accent}" stroke-width="1.5" marker-start="url(#{arr_id})" marker-end="url(#{arr_id})"/>\n'
        f'  <text x="{logo_tx + 70}" y="{box_y0 + 29}" font-family="{_FONT_STACK_MONO}" font-size="14" font-weight="700" fill="{c_accent}">1x</text>\n'
        f'  <line x1="{logo_tx + 60}" y1="{inner_y0 + content_h + 4}" x2="{logo_tx + 60}" y2="{box_y0 + box_h - 4}" stroke="{c_accent}" stroke-width="1.5" marker-start="url(#{arr_id})" marker-end="url(#{arr_id})"/>\n'
        f'  <text x="{logo_tx + 70}" y="{inner_y0 + content_h + 29}" font-family="{_FONT_STACK_MONO}" font-size="14" font-weight="700" fill="{c_accent}">1x</text>\n'
        f'  <line x1="{box_x0 + 4}" y1="{inner_y0 + unit_x}" x2="{inner_x0 - 4}" y2="{inner_y0 + unit_x}" stroke="{c_accent}" stroke-width="1.5" marker-start="url(#{arr_id})" marker-end="url(#{arr_id})"/>\n'
        f'  <text x="{box_x0 + unit_x / 2:.1f}" y="{inner_y0 + unit_x - 10}" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="14" font-weight="700" fill="{c_accent}">1x</text>\n'
        f'  <line x1="{inner_x0 + content_w + 4}" y1="{inner_y0 + unit_x}" x2="{box_x0 + box_w - 4}" y2="{inner_y0 + unit_x}" stroke="{c_accent}" stroke-width="1.5" marker-start="url(#{arr_id})" marker-end="url(#{arr_id})"/>\n'
        f'  <text x="{inner_x0 + content_w + unit_x / 2:.1f}" y="{inner_y0 + unit_x - 10}" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="14" font-weight="700" fill="{c_accent}">1x</text>\n'
        # 左侧 2x 实体高度标注（对齐徽标顶底真实顶点 y=12..108）
        f'  <line x1="{box_x0 - 16}" y1="{inner_y0 + 4}" x2="{box_x0 - 16}" y2="{inner_y0 + content_h - 4}" stroke="{c_muted}" stroke-width="1.3" marker-start="url(#{arr_id})" marker-end="url(#{arr_id})"/>\n'
        f'  <text x="{box_x0 - 22}" y="{inner_y0 + unit_x + 5}" text-anchor="end" font-family="{_FONT_STACK_MONO}" font-size="14" font-weight="700" fill="{c_muted}">2x</text>\n'
        # 嵌入式主标（对齐真实内容顶点）
        f'  <g transform="translate({logo_tx}, {logo_ty})">\n'
        f'    <g id="brand-mark">{mark_color}</g>\n'
        f"    {wordmark_svg}\n"
        f"  </g>\n"
        "</svg>\n"
    )
    return svg_text, cs_w, cs_h


def _build_og_card_html(
    brand: str,
    subtitle: str,
    tagline: str,
    horizontal_svg: str,
    theme: dict[str, Any],
    accent_scale: dict[str, str],
) -> str:
    """构造 1200×630 商业级 Open Graph 社交分享卡片 HTML（用于单次 Chromium 会话光栅化）。"""
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = thesis_audit._build_mode_vars(tokens["light"], is_dark=False)
    esc_brand = html.escape(brand)
    esc_sub = html.escape(subtitle or "Brand Visual Identity System")
    raw_tagline = tagline or f"{brand} · 视觉识别与品牌设计系统"
    tag_lines = _split_balanced_tagline(raw_tagline)
    esc_tag_html = "<br/>".join(html.escape(line) for line in tag_lines)
    inline_logo = _strip_xml_decl(horizontal_svg)
    c500 = theme["accent"]
    c700 = accent_scale["700"]
    c300 = accent_scale["300"]
    c100 = accent_scale["100"]

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1200px;height:630px;overflow:hidden;background:{light_vars['--bg']};color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.og-canvas{{position:relative;width:1200px;height:630px;padding:60px 76px 52px;display:flex;flex-direction:column;justify-content:space-between;background:{light_vars['--bg']};}}
.og-bar{{position:absolute;top:0;left:0;right:0;height:14px;display:flex;}}
.og-bar span:nth-child(1){{flex:4;background:{c700};}}
.og-bar span:nth-child(2){{flex:3;background:{c500};}}
.og-bar span:nth-child(3){{flex:2;background:{c300};}}
.og-bar span:nth-child(4){{flex:1;background:{c100};}}
.og-geo{{position:absolute;inset:0;width:1200px;height:630px;opacity:0.15;pointer-events:none;z-index:1;}}
.og-top{{display:flex;align-items:center;justify-content:space-between;position:relative;z-index:2;}}
.og-logo svg{{height:84px;width:auto;max-width:760px;display:block;}}
.og-pill{{padding:8px 18px;border-radius:999px;background:{light_vars['--surface']};border:1px solid {light_vars['--border-strong']};font-size:16px;font-weight:600;color:{light_vars['--accent']};letter-spacing:0.06em;}}
.og-mid{{position:relative;z-index:2;max-width:754px;}}
.og-title{{font-family:{_FONT_STACK_SERIF};font-size:46px;line-height:1.26;font-weight:700;color:{light_vars['--fg']};letter-spacing:-0.01em;margin-bottom:18px;}}
.og-sub{{font-size:22px;line-height:1.5;color:{light_vars['--fg-sec']};font-weight:500;}}
.og-foot{{position:relative;z-index:2;display:flex;align-items:center;justify-content:space-between;border-top:1px solid {light_vars['--border']};padding-top:20px;background:{light_vars['--bg']};}}
.og-swatches{{display:flex;align-items:center;gap:12px;}}
.og-sw{{display:inline-flex;align-items:center;gap:8px;padding:6px 12px;border-radius:8px;background:{light_vars['--surface']};border:1px solid {light_vars['--border']};font-family:{_FONT_STACK_MONO};font-size:14px;color:{light_vars['--fg']};}}
.og-dot{{width:16px;height:16px;border-radius:4px;display:inline-block;}}
.og-meta{{font-size:15px;font-weight:600;color:{light_vars['--fg-sec']};letter-spacing:0.04em;}}
</style>
</head>
<body>
<div class="og-canvas">
  <div class="og-bar"><span></span><span></span><span></span><span></span></div>
  <svg class="og-geo" viewBox="0 0 1200 630" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
    <circle cx="1075" cy="360" r="142" fill="none" stroke="{c500}" stroke-width="22"/>
    <circle cx="1075" cy="360" r="90" fill="none" stroke="{c700}" stroke-width="11" stroke-dasharray="12 9"/>
  </svg>
  <div class="og-top">
    <div class="og-logo">{inline_logo}</div>
    <div class="og-pill">BRAND IDENTITY</div>
  </div>
  <div class="og-mid">
    <div class="og-title">{esc_tag_html}</div>
    <div class="og-sub">{esc_brand} · {esc_sub}</div>
  </div>
  <div class="og-foot">
    <div class="og-swatches">
      <div class="og-sw"><span class="og-dot" style="background:{c500}"></span>{c500}</div>
      <div class="og-sw"><span class="og-dot" style="background:{c700}"></span>{c700}</div>
      <div class="og-sw"><span class="og-dot" style="background:{light_vars['--fg']}"></span>{light_vars['--fg']}</div>
    </div>
    <div class="og-meta">OKLCH VECTOR SYSTEM · 1200×630</div>
  </div>
</div>
</body>
</html>"""


def generate_logo_suite(
    brand: str,
    out_dir: Path,
    *,
    style: str = "hexagon",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    theme: dict[str, Any] | None = None,
    export_png: bool = True,
    tagline: str = "",
) -> dict[str, Any]:
    """零 API 生成品牌五变体矢量 Logo 套件（6 份 SVG + tokens.css + 透明 PNG/Favicon/OG 卡片）。"""
    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_pal = tokens["light"]
    light_vars = thesis_audit._build_mode_vars(light_pal, is_dark=False)

    out_root = Path(out_dir).resolve()
    svg_dir = out_root / "svg"
    png_dir = out_root / "png"
    svg_dir.mkdir(parents=True, exist_ok=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = subtitle.strip()
    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub) if clean_sub else ""
    raw_mono = brand_kit._extract_monogram(clean_brand)

    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    border = light_vars["--border-strong"]
    ink_light = light_vars["--fg"]
    muted_light = light_vars["--fg-sec"]

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border,
        ink=ink_light,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_dark = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="dark")
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    # 动态收紧横版锁形画布宽度，消灭右侧虚空死区并支持长品牌名自动扩展
    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    horiz_w = horiz_metrics["vb_w"]
    horiz_h = horiz_metrics["vb_h"]

    def _horiz_wordmark(fg_main: str, fg_sub: str) -> str:
        if esc_sub:
            return (
                f'<g id="brand-wordmark">'
                f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="{fg_main}" letter-spacing="0.02em">{esc_brand}</text>'
                f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="{fg_sub}" letter-spacing="0.06em">{esc_sub}</text>'
                f"</g>"
            )
        return (
            f'<g id="brand-wordmark">'
            f'<text x="124" y="62.5" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="32" font-weight="700" fill="{fg_main}" letter-spacing="0.02em">{esc_brand}</text>'
            f"</g>"
        )

    # 1. 横版主标（透明底）
    svg_horizontal = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}" role="img">\n'
        f"  <title>{esc_brand} — 横版主标</title>\n"
        f'  <g id="brand-mark">{mark_color}</g>\n'
        f"  {_horiz_wordmark(ink_light, muted_light)}\n"
        "</svg>\n"
    )

    # 2. 竖版居中堆叠锁形（透明底）
    est_stack_brand_w = _estimate_text_width(clean_brand, 26, 0.02)
    est_stack_sub_w = _estimate_text_width(clean_sub, 13, 0.06) if clean_sub else 0.0
    stack_w = max(260, int(math.ceil((max(est_stack_brand_w, est_stack_sub_w) + 64.0) / 4.0) * 4))
    stack_h = 208 if esc_sub else 184
    mark_tx = (stack_w - 120) / 2.0
    cx = stack_w / 2.0
    stack_sub_el = (
        f'  <text x="{cx:.1f}" y="186" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="13" font-weight="500" fill="{muted_light}" letter-spacing="0.06em">{esc_sub}</text>\n'
        if esc_sub
        else ""
    )
    svg_stacked = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {stack_w} {stack_h}" width="{stack_w}" height="{stack_h}" role="img">\n'
        f"  <title>{esc_brand} — 竖版堆叠标</title>\n"
        f'  <g id="brand-mark" transform="translate({mark_tx:.1f}, 8)">{mark_color}</g>\n'
        f'  <text x="{cx:.1f}" y="158" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="26" font-weight="700" fill="{ink_light}" letter-spacing="0.02em">{esc_brand}</text>\n'
        f"{stack_sub_el}"
        "</svg>\n"
    )

    # 3. 1:1 纯图形徽标（透明底）
    svg_icon = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="120" height="120" role="img">\n'
        f"  <title>{esc_brand} — 纯图形徽标</title>\n"
        f'  <g id="brand-mark">{mark_color}</g>\n'
        "</svg>\n"
    )

    # 4. 单色深墨版（#141210）
    svg_mono_dark = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}" role="img">\n'
        f"  <title>{esc_brand} — 单色深墨版</title>\n"
        f'  <g id="brand-mark">{mark_dark}</g>\n'
        f"  {_horiz_wordmark('#141210', '#141210')}\n"
        "</svg>\n"
    )

    # 5. 单色反白版（#FAF8F4）
    svg_mono_light = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}" role="img">\n'
        f"  <title>{esc_brand} — 单色反白版</title>\n"
        f'  <g id="brand-mark">{mark_light}</g>\n'
        f"  {_horiz_wordmark('#FAF8F4', '#FAF8F4')}\n"
        "</svg>\n"
    )

    # 6. 专业制图与安全净空规范图（独立文件使用浅纸底 + 实体高度 96 / 半高 x=48 精确测绘）
    svg_clearspace, cs_w, cs_h = _build_clearspace_svg(
        esc_brand=esc_brand,
        mark_color=mark_color,
        wordmark_svg=_horiz_wordmark(ink_light, muted_light),
        metrics=horiz_metrics,
        guide_accent=light_vars["--accent"],
        guide_muted=light_vars["--fg-sec"],
        guide_bg=light_vars["--surface"],
        guide_border=light_vars["--border"],
        accent_soft=accent_soft,
        inline_themed=False,
    )

    svg_files = {
        "horizontal": (svg_dir / "logo-horizontal.svg", svg_horizontal),
        "stacked": (svg_dir / "logo-stacked.svg", svg_stacked),
        "icon": (svg_dir / "logo-icon.svg", svg_icon),
        "mono_dark": (svg_dir / "logo-mono-dark.svg", svg_mono_dark),
        "mono_light": (svg_dir / "logo-mono-light.svg", svg_mono_light),
        "clearspace_grid": (svg_dir / "logo-clearspace-grid.svg", svg_clearspace),
    }
    svgs_out: dict[str, str] = {}
    for key, (path, content) in svg_files.items():
        path.write_text(content, encoding="utf-8")
        svgs_out[key] = str(path)

    tokens_css_path = out_root / "tokens.css"
    tokens_css_path.write_text(_build_tokens_css(clean_brand, palette_name, resolved_theme), encoding="utf-8")

    pngs_out: dict[str, str] = {}
    if export_png:
        png_dir.mkdir(parents=True, exist_ok=True)
        og_html = _build_og_card_html(
            clean_brand,
            clean_sub,
            tagline,
            svg_horizontal,
            resolved_theme,
            resolved_theme["accent_scale"],
        )

        def _svg_wrap(raw_svg: str, w: int, h: int) -> str:
            body_svg = _strip_xml_decl(raw_svg)
            return (
                "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
                f"<style>html,body{{margin:0;padding:0;width:{w}px;height:{h}px;background:transparent;overflow:hidden;}}"
                f"svg{{display:block;width:{w}px;height:{h}px;}}</style></head>"
                f"<body>{body_svg}</body></html>"
            )

        render_jobs: list[tuple[str, Path, str, int, int, int, bool]] = [
            ("horizontal_2x", png_dir / "logo-horizontal@2x.png", _svg_wrap(svg_horizontal, horiz_w, horiz_h), horiz_w, horiz_h, 2, True),
            ("stacked_2x", png_dir / "logo-stacked@2x.png", _svg_wrap(svg_stacked, stack_w, stack_h), stack_w, stack_h, 2, True),
            ("icon_512", png_dir / "logo-icon-512.png", _svg_wrap(svg_icon, 512, 512), 512, 512, 1, True),
            ("favicon_64", png_dir / "favicon-64.png", _svg_wrap(svg_icon, 64, 64), 64, 64, 1, True),
            ("og_card", png_dir / "og-card-1200x630.png", og_html, 1200, 630, 1, False),
        ]

        with poster_mod.open_browser() as browser:
            for key, dest, doc_html, vw, vh, scale, omit_bg in render_jobs:
                ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=scale)
                page = ctx.new_page()
                try:
                    page.set_content(doc_html, wait_until="load")
                    page.evaluate("() => document.fonts ? document.fonts.ready : true")
                    page.screenshot(path=str(dest), omit_background=omit_bg)
                    pngs_out[key] = str(dest)
                finally:
                    page.close()
                    ctx.close()

    return {
        "ok": True,
        "brand": clean_brand,
        "style": style_key,
        "palette": palette_name,
        "out_dir": str(out_root),
        "svgs": svgs_out,
        "pngs": pngs_out,
        "tokens_css": str(tokens_css_path),
        "viewboxes": {
            "horizontal": f"0 0 {horiz_w} {horiz_h}",
            "stacked": f"0 0 {stack_w} {stack_h}",
            "icon": "0 0 120 120",
            "clearspace_grid": f"0 0 {cs_w} {cs_h}",
        },
    }


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _extract_svg_inner_and_viewbox(svg_text: str) -> tuple[str, str]:
    """提取 SVG 的 viewBox 属性和内部图形子节点，用于安全嵌入样机场景 SVG。"""
    vb_m = re.search(r'viewBox="([^"]+)"', svg_text)
    vb = vb_m.group(1) if vb_m else "0 0 120 120"
    inner_m = re.search(r"<svg[^>]*>(.*)</svg>", svg_text, re.DOTALL)
    inner = inner_m.group(1).strip() if inner_m else ""
    inner = re.sub(r"<title>.*?</title>", "", inner, flags=re.DOTALL)
    return vb, inner


def _build_bad_grad_mark(style_key: str, raw_mono: str) -> str:
    """构建与当前品牌几何原语一致的刺眼渐变反面示范图形（120×120 坐标空间）。"""
    mono = html.escape(raw_mono)
    mono_first = html.escape(raw_mono[0])
    mono_size = 34 if len(raw_mono) == 1 else 28
    if style_key == "hexagon":
        return (
            '<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="url(#bad-grad)"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="#FFE838">{mono}</text>'
        )
    if style_key == "circle-badge":
        return (
            '<circle cx="60" cy="60" r="48" fill="url(#bad-grad)"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="#FFE838">{mono}</text>'
        )
    if style_key == "minimal-grid":
        return (
            '<rect x="16" y="16" width="40" height="40" rx="9" fill="url(#bad-grad)"/>'
            '<rect x="64" y="16" width="40" height="40" rx="9" fill="url(#bad-grad)" fill-opacity="0.65"/>'
            '<rect x="16" y="64" width="40" height="40" rx="9" fill="url(#bad-grad)" fill-opacity="0.82"/>'
            '<circle cx="84" cy="84" r="20" fill="url(#bad-grad)"/>'
            f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="#FFE838">{mono_first}</text>'
        )
    if style_key == "diamond":
        return (
            '<polygon points="60,10 110,60 60,110 10,60" fill="url(#bad-grad)"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="#FFE838">{mono}</text>'
        )
    return (
        '<rect x="14" y="14" width="92" height="92" rx="22" fill="url(#bad-grad)"/>'
        f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size + 2}" font-weight="700" fill="#FFE838">{mono}</text>'
    )


def _build_dont_svgs(
    brand: str,
    style_key: str,
    mark_color: str,
    accent: str,
    accent_soft: str,
) -> list[dict[str, str]]:
    """构建 4 项品牌标志视觉误用禁区（Don'ts）透明底内联矢量示范（自动适配浅/深双模式）。"""
    esc_brand = html.escape(brand)
    short_brand = html.escape(brand[:10] + ("…" if len(brand) > 10 else ""))
    raw_mono = brand_kit._extract_monogram(brand)
    bad_grad_mark = _build_bad_grad_mark(style_key, raw_mono)
    # 误用 3 刻意使用非 Tailwind 刺眼洋红/青绿渐变以直观反面示范，且不触碰 AI_PURPLE_BLUE_HEXES
    dont_items = [
        {
            "title": "① 禁止非等比拉伸或压扁变形",
            "desc": "缩放标志时必须严格锁定原始纵横比，不得沿单轴拉宽或压扁导致字标失真。",
            "svg": (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 130" role="img" aria-label="误用示范：非等比拉伸">'
                f'<g transform="translate(22, 34) scale(1.36, 0.54)">'
                f'<g transform="scale(0.68)">{mark_color}</g>'
                f'<text x="92" y="50" font-family="{_FONT_STACK_SANS}" font-size="28" font-weight="700" fill="var(--fg)">{short_brand}</text>'
                f"</g>"
                f'<line x1="18" y1="18" x2="302" y2="112" stroke="var(--fail-fg)" stroke-width="2.5" stroke-opacity="0.82"/>'
                f"</svg>"
            ),
        },
        {
            "title": "② 禁止低对比度相近底色叠放",
            "desc": "不得将浅色或中灰主标直接置于相近明度的杂乱/灰暗背景上，导致识别度跌破 3:1。",
            "svg": (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 130" role="img" aria-label="误用示范：低对比底色">'
                f'<rect x="16" y="14" width="288" height="102" rx="8" fill="{accent_soft}"/>'
                f'<g transform="translate(36, 28) scale(0.62)" opacity="0.34">'
                f"{mark_color}"
                f'<text x="134" y="66" font-family="{_FONT_STACK_SANS}" font-size="32" font-weight="700" fill="{accent}">{short_brand}</text>'
                f"</g>"
                f'<line x1="18" y1="18" x2="302" y2="112" stroke="var(--fail-fg)" stroke-width="2.5" stroke-opacity="0.82"/>'
                f"</svg>"
            ),
        },
        {
            "title": "③ 禁止随意套用廉价刺眼渐变与改色",
            "desc": "严禁脱离规范色板，擅自为标志叠加高饱和霓虹渐变、重投影或非授权色彩。",
            "svg": (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 130" role="img" aria-label="误用示范：刺眼渐变改色">'
                f"<defs>"
                f'<linearGradient id="bad-grad" x1="0" y1="0" x2="1" y2="1">'
                f'<stop offset="0%" stop-color="#D9268E"/><stop offset="100%" stop-color="#19B87A"/>'
                f"</linearGradient>"
                f"</defs>"
                f'<g transform="translate(24, 21) scale(0.73)">{bad_grad_mark}</g>'
                f'<text x="122" y="72" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="url(#bad-grad)">{short_brand}</text>'
                f'<line x1="18" y1="18" x2="302" y2="112" stroke="var(--fail-fg)" stroke-width="2.5" stroke-opacity="0.82"/>'
                f"</svg>"
            ),
        },
        {
            "title": "④ 禁止文字或元素侵入 1x 安全净空",
            "desc": "标志四周 1x 净空区域内不得出现任何口号、装饰边框、按钮或其他辅助文字。",
            "svg": (
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 130" role="img" aria-label="误用示范：侵入安全净空">'
                f'<rect x="44" y="18" width="232" height="94" fill="none" stroke="var(--fail-fg)" stroke-width="1.5" stroke-dasharray="5 4"/>'
                f'<g transform="translate(58, 32) scale(0.56)">'
                f"{mark_color}"
                f'<text x="134" y="66" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="var(--fg)">{short_brand}</text>'
                f"</g>"
                f'<text x="52" y="34" font-family="{_FONT_STACK_SANS}" font-size="13" font-weight="700" fill="var(--fail-fg)">限时特惠·挤占净空</text>'
                f'<text x="164" y="104" font-family="{_FONT_STACK_SANS}" font-size="13" font-weight="700" fill="var(--fail-fg)">{esc_brand[:6]}活动报名</text>'
                f'<line x1="18" y1="18" x2="302" y2="112" stroke="var(--fail-fg)" stroke-width="2.5" stroke-opacity="0.82"/>'
                f"</svg>"
            ),
        },
    ]
    return dont_items


def _split_card_url(url_disp: str) -> tuple[str, ...]:
    """将名片背面网址按路径或中点折为 1–2 行，避免碰撞右侧 QR 码并保持字符 100% 完整。"""
    if len(url_disp) <= 24:
        return (url_disp,)
    slash_idx = url_disp.rfind("/")
    if 8 <= slash_idx <= len(url_disp) - 3:
        return (url_disp[:slash_idx], url_disp[slash_idx:])
    mid = (len(url_disp) + 1) // 2
    return (url_disp[:mid], url_disp[mid:])


def _build_commercial_mockups(
    brand: str,
    subtitle: str,
    tagline: str,
    website: str,
    contact: str,
    mark_color: str,
    mark_light: str,
    qr_svg_text: str,
    theme: dict[str, Any],
    light_vars: dict[str, str],
    dark_vars: dict[str, str],
) -> list[dict[str, str]]:
    """构建 6 大零 API 真实商业应用矢量样机场景 SVG（透明外舞台，自动融入深/浅双模式）。"""
    short_brand = html.escape(brand[:14] + ("…" if len(brand) > 14 else ""))
    esc_sub = html.escape((subtitle or "Visual Identity System")[:28])
    esc_tag = html.escape((tagline or f"{brand} · 秩序、清晰与恒久辨识")[:30])
    url_disp = website.replace("https://", "").replace("http://", "").rstrip("/")
    esc_web_full = html.escape(url_disp)
    esc_contact = html.escape(contact[:34])

    accent = theme["accent"]
    accent_dark = theme["accent_scale"]["700"]
    accent_soft = theme["accent_scale"]["100"]
    paper_bg = light_vars["--surface"]
    ink_dark = "#171614"
    ink_muted = "#57524C"
    dark_card = dark_vars["--bg"]
    dark_card_alt = dark_vars["--surface"]
    qr_vb, qr_inner = _extract_svg_inner_and_viewbox(qr_svg_text)

    # 1. 双面商务名片（正面深色品牌卡 + 背面浅色联络信息 & 矢量 QR 码，双圆角 clipPath 零叠字零撞码）
    card_contact_fs = 7.4 if len(contact) > 22 else 8.2
    card_front_contact_fs = 7.4 if len(contact) > 20 else 8.2
    url_lines = _split_card_url(url_disp)
    if len(url_lines) == 1:
        u_fs = 7.2 if len(url_lines[0]) > 20 else 8.2
        card_url_svg = (
            f'<text x="18" y="88" font-family="{_FONT_STACK_MONO}" font-size="{u_fs}" fill="{ink_muted}">{html.escape(url_lines[0])}</text>'
        )
        card_org_y = 114
    else:
        u_fs = 7.2 if max(len(url_lines[0]), len(url_lines[1])) > 20 else 7.6
        card_url_svg = (
            f'<text x="18" y="85" font-family="{_FONT_STACK_MONO}" font-size="{u_fs}" fill="{ink_muted}">{html.escape(url_lines[0])}</text>'
            f'<text x="18" y="96" font-family="{_FONT_STACK_MONO}" font-size="{u_fs}" fill="{ink_muted}">{html.escape(url_lines[1])}</text>'
        )
        card_org_y = 117

    mockup_card = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="双面商务名片样机">'
        f"<defs>"
        f'<clipPath id="card-front-clip"><rect width="236" height="132" rx="10"/></clipPath>'
        f'<clipPath id="card-back-clip"><rect width="236" height="132" rx="10"/></clipPath>'
        f"</defs>"
        # 正面深色卡片（重叠区位于本地 x∈[152,236], y∈[96,132]，所有文字均在完全不被遮挡的安全区）
        f'<g transform="translate(16, 16)">'
        f'<g clip-path="url(#card-front-clip)">'
        f'<rect width="236" height="132" rx="10" fill="{dark_card}"/>'
        f'<rect x="0" y="0" width="8" height="132" fill="{accent}"/>'
        f'<g transform="translate(22, 20) scale(0.42)">{mark_light}</g>'
        f'<text x="82" y="45" font-family="{_FONT_STACK_SANS}" font-size="15.5" font-weight="700" fill="#FAF8F4">{short_brand}</text>'
        f'<text x="82" y="63" font-family="{_FONT_STACK_SANS}" font-size="9" fill="#D4CFC7">{esc_sub}</text>'
        f'<text x="22" y="112" font-family="{_FONT_STACK_MONO}" font-size="{card_front_contact_fs}" fill="#C4BEB6">{esc_contact}</text>'
        f"</g>"
        f"</g>"
        # 背面浅色卡片（左侧文字严格位于 x∈[18,152]，右侧 QR 锚定 x=168 / 52×52，间距 ≥16 单位）
        f'<g transform="translate(168, 112)">'
        f'<g clip-path="url(#card-back-clip)">'
        f'<rect width="236" height="132" rx="10" fill="{paper_bg}"/>'
        f'<text x="18" y="29" font-family="{_FONT_STACK_SANS}" font-size="13" font-weight="700" fill="{ink_dark}">林清和 · Lin Qinghe</text>'
        f'<text x="18" y="45" font-family="{_FONT_STACK_SANS}" font-size="8.6" font-weight="600" fill="{accent_dark}">品牌视觉总监 · Brand Director</text>'
        f'<line x1="18" y1="55" x2="150" y2="55" stroke="{light_vars["--border"]}" stroke-width="1"/>'
        f'<text x="18" y="71" font-family="{_FONT_STACK_MONO}" font-size="{card_contact_fs}" fill="{ink_muted}">{esc_contact}</text>'
        f"{card_url_svg}"
        f'<text x="18" y="{card_org_y}" font-family="{_FONT_STACK_SANS}" font-size="8" fill="{ink_muted}">{short_brand} 视觉出版中心</text>'
        f'<svg x="168" y="50" width="52" height="52" viewBox="{qr_vb}">{qr_inner}</svg>'
        f"</g>"
        f'<rect width="236" height="132" rx="10" fill="none" stroke="{light_vars["--border-strong"]}" stroke-width="1"/>'
        f"</g>"
        f"</svg>"
    )

    # 2. 员工 / 访客工牌
    mockup_badge = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="员工工牌样机">'
        f'<g transform="translate(132, 16)">'
        f'<rect width="156" height="228" rx="14" fill="{paper_bg}" stroke="{light_vars["--border-strong"]}" stroke-width="1.2"/>'
        f'<path d="M 0 14 A 14 14 0 0 1 14 0 H 142 A 14 14 0 0 1 156 14 V 54 H 0 Z" fill="{accent_dark}"/>'
        # 顶部挂绳孔槽（与外层舞台颜色同步）
        f'<rect x="58" y="10" width="40" height="7" rx="3.5" fill="var(--surface-alt)"/>'
        f'<text x="78" y="38" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="11" font-weight="700" fill="#FAF8F4">{short_brand}</text>'
        # 居中徽标 + 姓名部门栏
        f'<g transform="translate(48, 66) scale(0.50)">{mark_color}</g>'
        f'<text x="78" y="148" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="700" fill="{ink_dark}">沈砚秋</text>'
        f'<text x="78" y="166" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="9.5" font-weight="600" fill="{accent_dark}">视觉设计部 · STAFF</text>'
        f'<rect x="26" y="178" width="104" height="1" fill="{light_vars["--border"]}"/>'
        f'<text x="78" y="194" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="9" fill="{ink_muted}">ID · VIS-2026-018</text>'
        # 底部条码装饰
        f'<g transform="translate(34, 203)" fill="{ink_dark}" opacity="0.72">'
        f'<rect x="0" width="3" height="14"/><rect x="6" width="1.5" height="14"/><rect x="10" width="4" height="14"/>'
        f'<rect x="17" width="2" height="14"/><rect x="22" width="5" height="14"/><rect x="30" width="2" height="14"/>'
        f'<rect x="35" width="3.5" height="14"/><rect x="42" width="1.5" height="14"/><rect x="46" width="4" height="14"/>'
        f'<rect x="53" width="2" height="14"/><rect x="58" width="4.5" height="14"/><rect x="66" width="2" height="14"/>'
        f'<rect x="71" width="3" height="14"/><rect x="77" width="2" height="14"/><rect x="82" width="5" height="14"/>'
        f"</g>"
        f"</g>"
        f"</svg>"
    )

    # 3. 官方 A4 信笺抬头
    lh_web_fs = 5.6 if len(url_disp) > 28 else 6.4
    mockup_letterhead = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="官方 A4 信笺抬头样机">'
        f'<defs><clipPath id="letterhead-clip"><rect width="184" height="232" rx="4"/></clipPath></defs>'
        f'<g transform="translate(118, 14)">'
        f'<g clip-path="url(#letterhead-clip)">'
        f'<rect width="184" height="232" rx="4" fill="#FFFFFF"/>'
        f'<rect x="0" y="0" width="184" height="5" fill="{accent}"/>'
        f'<g transform="translate(14, 14) scale(0.24)">{mark_color}</g>'
        f'<text x="48" y="28" font-family="{_FONT_STACK_SANS}" font-size="10.5" font-weight="700" fill="{ink_dark}">{short_brand}</text>'
        f'<text x="48" y="39" font-family="{_FONT_STACK_MONO}" font-size="{lh_web_fs}" fill="{ink_muted}">{esc_web_full}</text>'
        f'<line x1="14" y1="48" x2="170" y2="48" stroke="{accent}" stroke-width="1"/>'
        # 模拟公文版心
        f'<text x="14" y="68" font-family="{_FONT_STACK_SERIF}" font-size="9.5" font-weight="700" fill="{ink_dark}">官方视觉交付确认函</text>'
        f'<rect x="14" y="78" width="140" height="4" rx="2" fill="#D8D3CA"/>'
        f'<rect x="14" y="88" width="154" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="98" width="148" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="108" width="118" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="126" width="154" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="136" width="144" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="146" width="150" height="4" rx="2" fill="#E5E1D9"/>'
        f'<rect x="14" y="156" width="96" height="4" rx="2" fill="#E5E1D9"/>'
        # 页脚线与联络信息
        f'<line x1="14" y1="208" x2="170" y2="208" stroke="{light_vars["--border"]}" stroke-width="0.8"/>'
        f'<text x="14" y="220" font-family="{_FONT_STACK_MONO}" font-size="6.2" fill="{ink_muted}">{esc_contact}</text>'
        f'<text x="170" y="220" text-anchor="end" font-family="{_FONT_STACK_MONO}" font-size="6.2" fill="{ink_muted}">A4 · 210×297mm</text>'
        f"</g>"
        f'<rect width="184" height="232" rx="4" fill="none" stroke="{light_vars["--border-strong"]}" stroke-width="1"/>'
        f"</g>"
        f"</svg>"
    )

    # 4. 16:9 汇报 PPT 封面（圆角 clipPath 严格裁剪左侧竖条与右侧装饰块）
    mockup_ppt = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="16:9 汇报 PPT 封面样机">'
        f'<defs><clipPath id="ppt-slide-clip"><rect width="368" height="207" rx="8"/></clipPath></defs>'
        f'<g transform="translate(26, 26)">'
        f'<g clip-path="url(#ppt-slide-clip)">'
        f'<rect width="368" height="207" rx="8" fill="{paper_bg}"/>'
        f'<rect x="0" y="0" width="14" height="207" fill="{accent}"/>'
        f'<rect x="260" y="0" width="108" height="207" fill="{accent_soft}" fill-opacity="0.55"/>'
        f'<circle cx="314" cy="104" r="42" fill="none" stroke="{accent}" stroke-width="2" stroke-dasharray="6 4" opacity="0.65"/>'
        f'<g transform="translate(284, 74) scale(0.50)">{mark_color}</g>'
        f'<g transform="translate(32, 24) scale(0.26)">{mark_color}</g>'
        f'<text x="68" y="42" font-family="{_FONT_STACK_SANS}" font-size="11.5" font-weight="700" fill="{accent_dark}">{short_brand}</text>'
        f'<text x="32" y="102" font-family="{_FONT_STACK_SERIF}" font-size="21" font-weight="700" fill="{ink_dark}">年度视觉系统发布</text>'
        f'<text x="32" y="128" font-family="{_FONT_STACK_SANS}" font-size="11" fill="{ink_muted}">{esc_tag[:22]}</text>'
        f'<line x1="32" y1="152" x2="210" y2="152" stroke="{light_vars["--border"]}" stroke-width="1"/>'
        f'<text x="32" y="174" font-family="{_FONT_STACK_MONO}" font-size="9" fill="{ink_muted}">KEYNOTE DECK · 16:9 WIDESCREEN</text>'
        f"</g>"
        f'<rect width="368" height="207" rx="8" fill="none" stroke="{light_vars["--border-strong"]}" stroke-width="1"/>'
        f"</g>"
        f"</svg>"
    )

    # 5. 2:1 社媒 / GitHub 开源头图（专属圆角 clipPath 裁剪圆环与顶部色条 + 动态完整网址胶囊）
    pill_w = min(330, max(150, int(round(len(url_disp) * 5.6 + 24))))
    pill_cx = 28.0 + pill_w / 2.0
    pill_fs = 7.8 if len(url_disp) > 46 else 8.5
    mockup_banner = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="2:1 社媒与开源头图样机">'
        f'<defs><clipPath id="banner-card-clip"><rect width="380" height="190" rx="12"/></clipPath></defs>'
        f'<g transform="translate(20, 35)">'
        f'<g clip-path="url(#banner-card-clip)">'
        f'<rect width="380" height="190" rx="12" fill="{dark_card}"/>'
        f'<rect x="0" y="0" width="380" height="6" fill="{accent}"/>'
        f'<circle cx="332" cy="148" r="68" fill="none" stroke="{accent}" stroke-width="12" opacity="0.22"/>'
        f'<circle cx="332" cy="148" r="40" fill="none" stroke="#FAF8F4" stroke-width="2" stroke-dasharray="5 4" opacity="0.24"/>'
        f'<g transform="translate(28, 36) scale(0.56)">{mark_light}</g>'
        f'<text x="106" y="66" font-family="{_FONT_STACK_SANS}" font-size="20" font-weight="700" fill="#FAF8F4">{short_brand}</text>'
        f'<text x="106" y="88" font-family="{_FONT_STACK_SANS}" font-size="10.5" fill="#D4CFC7">{esc_sub}</text>'
        f'<text x="28" y="136" font-family="{_FONT_STACK_SERIF}" font-size="14" font-weight="600" fill="#FAF8F4">{esc_tag[:24]}</text>'
        f'<rect x="28" y="150" width="{pill_w}" height="24" rx="12" fill="{dark_card_alt}" stroke="{accent}" stroke-width="1"/>'
        f'<text x="{pill_cx:.1f}" y="165" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="{pill_fs}" fill="#FAF8F4">{esc_web_full}</text>'
        f"</g>"
        f"</g>"
        f"</svg>"
    )

    # 6. App 图标与 Favicon 尺寸族（96 / 64 / 40 / 24 px 真实比例圆角对照，文字遵循双模式 CSS 变量）
    mockup_icons = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 420 260" role="img" aria-label="App 图标与 Favicon 尺寸族样机">'
        # 96px App Icon
        f'<g transform="translate(32, 66)">'
        f'<rect width="96" height="96" rx="22" fill="{paper_bg}" stroke="{light_vars["--border-strong"]}" stroke-width="1.2"/>'
        f'<g transform="translate(10, 10) scale(0.633)">{mark_color}</g>'
        f'<text x="48" y="118" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="11" font-weight="700" fill="var(--fg)">96px</text>'
        f'<text x="48" y="134" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="9.5" fill="var(--fg-sec)">App 商店</text>'
        f"</g>"
        # 64px Desktop Icon
        f'<g transform="translate(160, 98)">'
        f'<rect width="64" height="64" rx="15" fill="{dark_card}"/>'
        f'<g transform="translate(6, 6) scale(0.433)">{mark_light}</g>'
        f'<text x="32" y="86" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="11" font-weight="700" fill="var(--fg)">64px</text>'
        f'<text x="32" y="102" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="9.5" fill="var(--fg-sec)">桌面图标</text>'
        f"</g>"
        # 40px Nav / Launcher
        f'<g transform="translate(260, 122)">'
        f'<rect width="40" height="40" rx="9" fill="{paper_bg}" stroke="{light_vars["--border-strong"]}" stroke-width="1"/>'
        f'<g transform="translate(4, 4) scale(0.266)">{mark_color}</g>'
        f'<text x="20" y="62" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="11" font-weight="700" fill="var(--fg)">40px</text>'
        f'<text x="20" y="78" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="9.5" fill="var(--fg-sec)">应用栏</text>'
        f"</g>"
        # 24px Favicon
        f'<g transform="translate(342, 138)">'
        f'<rect width="24" height="24" rx="5" fill="{paper_bg}" stroke="{light_vars["--border-strong"]}" stroke-width="1"/>'
        f'<g transform="translate(2, 2) scale(0.166)">{mark_color}</g>'
        f'<text x="12" y="46" text-anchor="middle" font-family="{_FONT_STACK_MONO}" font-size="11" font-weight="700" fill="var(--fg)">24px</text>'
        f'<text x="12" y="62" text-anchor="middle" font-family="{_FONT_STACK_SANS}" font-size="9.5" fill="var(--fg-sec)">Favicon</text>'
        f"</g>"
        f"</svg>"
    )

    return [
        {"title": "01 · 双面商务名片（90×54mm）", "desc": "正面深色品牌主视觉与强调边条，背面浅色联络信息并内嵌可扫描矢量 QR 码。", "svg": mockup_card},
        {"title": "02 · 员工 / 访客工牌", "desc": "顶部挂绳孔槽配合深色品牌眉条、居中品牌徽标与清晰身份识别区。", "svg": mockup_badge},
        {"title": "03 · 官方 A4 信笺抬头", "desc": "顶部微缩横标与品牌色细分隔线，留出充裕正文版心与页脚规范信息。", "svg": mockup_letterhead},
        {"title": "04 · 16:9 汇报 PPT 封面", "desc": "左侧强调色竖条锚定视线，右侧轻染几何品牌纹样平衡演示主标题。", "svg": mockup_ppt},
        {"title": "05 · 2:1 社媒 / GitHub 开源头图", "desc": "深底高对比反白锁形与简洁定位口号，适配 GitHub Social Preview 与社媒横幅。", "svg": mockup_banner},
        {"title": "06 · App 图标与 Favicon 尺寸族", "desc": "96 / 64 / 40 / 24 px 四级真实比例实寸对照，确保极小尺寸下轮廓依旧锐利。", "svg": mockup_icons},
    ]


def build_brand_guidelines(
    brand: str,
    out_dir: Path,
    *,
    query: str = "",
    tagline: str = "",
    style: str = "hexagon",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    website: str = "https://example.org",
    contact: str = "hello@example.org",
    export_pdf: bool = True,
    export_png: bool = True,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """生成完整品牌五变体 Logo 套件、离线双模式交互 VI 规范书 HTML 与出版级 A4 分页 PDF。"""
    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = subtitle.strip() or "Visual Identity & Design System"
    clean_tagline = tagline.strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_query = query.strip() or f"{clean_brand} 现代出版级视觉识别系统"

    # 1. 生成 6 份矢量 SVG + tokens.css + 透明 PNG/OG 卡片
    suite_res = generate_logo_suite(
        clean_brand,
        out_root,
        style=style,
        palette_name=palette_name,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=export_png,
        tagline=clean_tagline,
    )

    # 2. 生成品牌主页矢量 QR 码
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_pal = tokens["light"]
    dark_pal = tokens["dark"]
    light_vars = thesis_audit._build_mode_vars(light_pal, is_dark=False)
    dark_vars = thesis_audit._build_mode_vars(dark_pal, is_dark=True)

    qr_path = out_root / "svg" / "brand-qr.svg"
    qr_res = qr_svg.generate_qr_svg(
        website,
        qr_path,
        fg=light_vars["--fg"],
        bg="#FAF9F6",
        palette_name=palette_name,
        ec_level="M",
    )
    qr_svg_text = qr_path.read_text(encoding="utf-8")

    # 3. 检索行业与调性关键词（零外部依赖 BM25）
    industry_hits = brand_kit.search_domain("logo-industry", clean_query, limit=1)
    style_hits = brand_kit.search_domain("logo-style", clean_query, limit=2)
    tone_tags = [f"几何原语：{style}", f"策展色板：{palette_name}", "WCAG 无障碍校准", "零外链矢量系统"]
    if style_hits and style_hits[0].get("Mood/Tone"):
        first_mood = str(style_hits[0]["Mood/Tone"]).split(",")[0].strip()
        if first_mood:
            tone_tags.append(first_mood)
    industry_note = ""
    if industry_hits:
        rec_styles = industry_hits[0].get("Recommended Styles", "")
        if rec_styles:
            industry_note = f"行业视觉参照：{industry_hits[0].get('Industry', '')}（推荐方向：{rec_styles}）"

    # 4. 构建核心色板与 50–900 十阶色阶 + WCAG 对比度实测矩阵
    accent_hex = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    paper_bg = light_vars["--bg"]
    ink_hex = light_vars["--fg"]

    core_colors = [
        _format_color_record("主品牌色", "Primary Accent · 主标识与视觉焦点", accent_hex),
        _format_color_record("深强调色", "Accent 700 · 主按钮与高对比强调", accent_dark),
        _format_color_record("浅强调底", "Accent 100 · 轻染徽章与辅助底面", accent_soft),
        _format_color_record("纸面底色", "Paper Surface · 出版正文与留白基底", paper_bg),
        _format_color_record("深墨主色", "Primary Ink · 核心标题与正文文字", ink_hex),
    ]

    scale_steps = ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900"]
    accent_scale_items = [
        {"step": st, "hex": nudge_away_from_tailwind(resolved_theme["accent_scale"][st])}
        for st in scale_steps
        if st in resolved_theme["accent_scale"]
    ]

    contrast_pairs_raw = [
        ("深墨正文 / 纸面底色", ink_hex, paper_bg),
        ("深强调色 / 纸面底色", accent_dark, paper_bg),
        ("主品牌色 / 纸面底色", accent_hex, paper_bg),
        ("亮米白字 / 深强调色", "#FAF8F4", accent_dark),
        ("深强调色 / 浅强调底", accent_dark, accent_soft),
        ("纸面底色 / 深墨主色", paper_bg, ink_hex),
        ("浅强调底 / 纸面底色（反面示例）", accent_soft, paper_bg),
    ]
    contrast_matrix: list[dict[str, Any]] = []
    for label, fg_c, bg_c in contrast_pairs_raw:
        chk = check_wcag_contrast(fg_c, bg_c)
        ratio = float(chk["ratio"])
        if ratio >= 7.0:
            grade, cls = "AAA 级通过", "pass"
        elif ratio >= 4.5:
            grade, cls = "AA 级通过", "pass"
        elif ratio >= 3.0:
            grade, cls = "仅限大字 AA", "warn"
        else:
            grade, cls = "不推荐", "fail"
        contrast_matrix.append(
            {
                "label": label,
                "fg": chk["fg"],
                "bg": chk["bg"],
                "ratio": ratio,
                "ratio_text": f"{ratio:.2f}:1",
                "grade": grade,
                "badge_cls": cls,
            }
        )

    # 5. 读取生成的 SVG 源码用于内联展示，并构造双模式自适应内联安全净空图
    svg_horiz = _strip_xml_decl(Path(suite_res["svgs"]["horizontal"]).read_text(encoding="utf-8"))
    svg_stack = _strip_xml_decl(Path(suite_res["svgs"]["stacked"]).read_text(encoding="utf-8"))
    svg_icon = _strip_xml_decl(Path(suite_res["svgs"]["icon"]).read_text(encoding="utf-8"))
    svg_mdark = _strip_xml_decl(Path(suite_res["svgs"]["mono_dark"]).read_text(encoding="utf-8"))
    svg_mlight = _strip_xml_decl(Path(suite_res["svgs"]["mono_light"]).read_text(encoding="utf-8"))

    # 提取原语用于误用禁区、内联安全净空图与 6 大样机
    style_key = style.strip().lower()
    raw_mono = brand_kit._extract_monogram(clean_brand)
    badge_fill, on_accent = brand_kit._pick_badge_colors(accent_hex, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent_hex,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=light_vars["--border-strong"],
        ink=ink_hex,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    inline_wordmark = (
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="var(--fg)" letter-spacing="0.02em">{html.escape(clean_brand)}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="var(--fg-sec)" letter-spacing="0.06em">{html.escape(clean_sub)}</text>'
        f"</g>"
    )
    svg_cs_raw, _, _ = _build_clearspace_svg(
        esc_brand=html.escape(clean_brand),
        mark_color=mark_color,
        wordmark_svg=inline_wordmark,
        metrics=horiz_metrics,
        guide_accent=light_vars["--accent"],
        guide_muted=light_vars["--fg-sec"],
        guide_bg=light_vars["--surface"],
        guide_border=light_vars["--border"],
        accent_soft=accent_soft,
        inline_themed=True,
    )
    svg_cs = _strip_xml_decl(svg_cs_raw)

    dont_items = _build_dont_svgs(clean_brand, style_key, mark_color, accent_hex, accent_soft)
    mockup_items = _build_commercial_mockups(
        clean_brand,
        clean_sub,
        clean_tagline,
        website,
        contact,
        mark_color,
        mark_light,
        qr_svg_text,
        resolved_theme,
        light_vars,
        dark_vars,
    )

    # 6. 拼装 5 大章节 HTML 片段
    esc_brand = html.escape(clean_brand, quote=True)
    esc_sub = html.escape(clean_sub, quote=True)
    esc_tag = html.escape(clean_tagline, quote=True)
    esc_query = html.escape(clean_query, quote=True)
    esc_web = html.escape(website, quote=True)
    esc_contact = html.escape(contact, quote=True)
    esc_industry = html.escape(industry_note, quote=True)
    generated_date = datetime.now().strftime("%Y-%m-%d")

    pills_html = "".join(f'<span class="tone-pill">{html.escape(t)}</span>' for t in tone_tags)

    dont_cards_html = "".join(
        f'<article class="dont-card">'
        f'<div class="dont-preview">{item["svg"]}</div>'
        f'<div class="dont-head"><span class="badge badge-fail">禁止</span><h3>{html.escape(item["title"])}</h3></div>'
        f'<p class="card-desc">{html.escape(item["desc"])}</p>'
        f"</article>"
        for item in dont_items
    )

    swatch_cards_html = "".join(
        f'<article class="swatch-card">'
        f'<div class="swatch-bar" style="background:{c["hex"]}" aria-hidden="true"></div>'
        f'<div class="swatch-body">'
        f'<h3>{html.escape(c["name"])}</h3>'
        f'<p class="swatch-role">{html.escape(c["role"])}</p>'
        f'<dl class="swatch-specs">'
        f'<div><dt>HEX</dt><dd class="swatch-val">{c["hex"]}</dd></div>'
        f'<div><dt>RGB</dt><dd class="swatch-val">{c["rgb"]}</dd></div>'
        f'<div><dt>OKLCH</dt><dd class="swatch-val">{c["oklch"]}</dd></div>'
        f'<div><dt>CMYK</dt><dd class="swatch-val">{c["cmyk"]}</dd></div>'
        f"</dl></div></article>"
        for c in core_colors
    )

    scale_strip_html = "".join(
        f'<div class="scale-cell">'
        f'<div class="scale-chip" style="background:{it["hex"]}" aria-hidden="true"></div>'
        f'<span class="scale-step">{it["step"]}</span>'
        f'<span class="scale-hex">{it["hex"]}</span>'
        f"</div>"
        for it in accent_scale_items
    )

    wcag_rows_html = "".join(
        f"<tr>"
        f'<td data-label="配色组合">{html.escape(row["label"])}</td>'
        f'<td data-label="前景色"><span class="mini-dot" style="background:{row["fg"]}" aria-hidden="true"></span><code>{row["fg"]}</code></td>'
        f'<td data-label="背景色"><span class="mini-dot" style="background:{row["bg"]}" aria-hidden="true"></span><code>{row["bg"]}</code></td>'
        f'<td data-label="实测对比度"><strong>{row["ratio_text"]}</strong></td>'
        f'<td data-label="无障碍判定"><span class="badge badge-{row["badge_cls"]}">{html.escape(row["grade"])}</span></td>'
        f"</tr>"
        for row in contrast_matrix
    )

    type_levels = [
        ("Display", "36px / 1.18 / 700", "type-display", f"{clean_brand} 视觉秩序与清晰表达"),
        ("H1 主标题", "26px / 1.25 / 700", "type-h1", "第一章 标志系统与几何构造准则"),
        ("H2 节标题", "20px / 1.32 / 700", "type-h2", "OKLCH 感知均匀色板与无障碍对比度"),
        ("Body 正文", "16px / 1.60 / 400", "type-body", "正文采用无衬线中英混排字体栈，在屏幕与印刷介质均保持清晰易读的字怀与行距。"),
        ("Caption 注释", "13px / 1.50 / 500", "type-caption", "图注、色卡参数说明与页眉注记 · 对比度严格 ≥4.85:1"),
        ("Mono 代码/色值", "14px / 1.50 / 500", "type-mono", f"{accent_hex} · CMYK {core_colors[0]['cmyk']} · 0123456789"),
    ]
    type_rows_html = "".join(
        f'<div class="type-row">'
        f'<div class="type-meta"><span class="type-name">{html.escape(lbl)}</span><span class="type-spec">{html.escape(spec_s)}</span></div>'
        f'<div class="type-sample {cls}">{html.escape(sample)}</div>'
        f"</div>"
        for lbl, spec_s, cls, sample in type_levels
    )

    mockup_cards_html = "".join(
        f'<article class="mockup-card">'
        f'<div class="mockup-stage">{m["svg"]}</div>'
        f'<div class="mockup-body"><h3>{html.escape(m["title"])}</h3><p class="card-desc">{html.escape(m["desc"])}</p></div>'
        f"</article>"
        for m in mockup_items
    )

    print_header_text = clean_brand.replace('"', "'") + " · 品牌视觉识别规范手册 (VI)"
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 品牌视觉识别规范书 (VI Guidelines)</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --brand-accent-raw: {accent_hex};
  --brand-accent-700: {accent_dark};
  --brand-accent-100: {accent_soft};
  --preview-light-bg: #FAF8F4;
  --preview-dark-bg: #151311;
  --font-display: {_FONT_STACK_SERIF};
  --font-sans: {_FONT_STACK_SANS};
  --font-mono: {_FONT_STACK_MONO};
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
  max-width: 1180px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 64px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--border);
}}
.top-meta {{
  min-width: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--accent);
  letter-spacing: 0.04em;
  overflow-wrap: anywhere;
}}
.top-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}}
.theme-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}}
.theme-btn:hover {{
  background-color: var(--surface-alt);
}}
.theme-btn:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.hero {{
  margin-top: 24px;
  padding: clamp(20px, 3.5vw, 40px);
  border-radius: 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  box-shadow: var(--shadow);
}}
.hero-logo-wrap {{
  max-width: 560px;
  margin-bottom: 20px;
}}
.hero-logo-wrap svg {{
  width: 100%;
  max-width: 520px;
  height: auto;
  display: block;
}}
.hero-logo-dark {{
  display: none;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .hero-logo-light {{
    display: none;
  }}
  :root:not([data-theme="light"]) .hero-logo-dark {{
    display: block;
  }}
}}
:root[data-theme="dark"] .hero-logo-light {{
  display: none;
}}
:root[data-theme="dark"] .hero-logo-dark {{
  display: block;
}}
.hero h1 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 3vw, 2.2rem);
  line-height: 1.24;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.hero-tagline {{
  margin: 0 0 12px;
  font-size: 1.0625rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.hero-brief {{
  margin: 0 0 16px;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.pill-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.tone-pill {{
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg);
}}
.vi-section {{
  margin-top: 40px;
}}
.sec-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px 14px;
  margin-bottom: 18px;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--border);
}}
.sec-num {{
  font-family: var(--font-mono);
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--accent);
}}
.sec-head h2 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 2.2vw, 1.6rem);
  line-height: 1.25;
  color: var(--fg);
}}
.sec-lead {{
  margin: 0 0 18px;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.logo-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
}}
.card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
}}
.card h3 {{
  margin: 12px 0 4px;
  font-size: 1rem;
  line-height: 1.35;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.card-desc {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.logo-stage {{
  min-height: 136px;
  padding: 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.logo-stage-light {{
  background-color: var(--preview-light-bg);
}}
.logo-stage-dark {{
  background-color: var(--preview-dark-bg);
}}
.logo-stage svg {{
  max-width: 100%;
  max-height: 112px;
  width: auto;
  height: auto;
  display: block;
}}
.clearspace-box {{
  margin-top: 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 18px;
}}
.clearspace-box h3 {{
  margin: 0 0 12px;
  font-size: 1.0625rem;
  color: var(--fg);
}}
.clearspace-box svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.clearspace-note {{
  margin: 12px 0 0;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  line-height: 1.5;
  color: var(--fg-sec);
  text-align: center;
}}
.sub-heading {{
  margin: 26px 0 14px;
  font-size: 1.125rem;
  color: var(--fg);
}}
.dont-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  gap: 16px;
}}
.dont-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
}}
.dont-preview {{
  border-radius: 10px;
  overflow: hidden;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
}}
.dont-preview svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.dont-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 6px;
}}
.dont-head h3 {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.badge {{
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 700;
  white-space: nowrap;
}}
.badge-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.badge-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.swatch-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(225px, 1fr));
  gap: 14px;
}}
.swatch-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.swatch-bar {{
  height: 76px;
  border-bottom: 1px solid var(--border);
}}
.swatch-body {{
  padding: 14px;
}}
.swatch-body h3 {{
  margin: 0 0 4px;
  font-size: 1rem;
  color: var(--fg);
}}
.swatch-role {{
  margin: 0 0 10px;
  font-size: 0.8125rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.swatch-specs {{
  margin: 0;
  display: grid;
  gap: 4px;
}}
.swatch-specs div {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  font-size: 0.8125rem;
}}
.swatch-specs dt {{
  font-weight: 700;
  color: var(--fg-sec);
  flex-shrink: 0;
}}
.swatch-specs dd, .swatch-val {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.78rem;
  color: var(--fg);
  text-align: right;
  white-space: nowrap;
}}
.scale-block {{
  margin-top: 4px;
}}
.scale-strip {{
  margin-top: 16px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 92px), 1fr));
  gap: 8px;
}}
.scale-cell {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.scale-chip {{
  height: 36px;
  border-radius: 6px;
  border: 1px solid var(--border);
}}
.scale-step {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--fg);
}}
.scale-hex {{
  font-family: var(--font-mono);
  font-size: 0.75rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.table-wrap {{
  margin-top: 16px;
  width: 100%;
  overflow-x: auto;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
}}
.wcag-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.wcag-table th, .wcag-table td {{
  padding: 12px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}}
.wcag-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
  white-space: nowrap;
}}
.wcag-table tbody tr:last-child td {{
  border-bottom: none;
}}
.wcag-table code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  color: var(--fg);
}}
.mini-dot {{
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 6px;
}}
.font-stacks {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 14px;
  margin-bottom: 18px;
}}
.font-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}}
.font-card h3 {{
  margin: 0 0 6px;
  font-size: 0.9375rem;
  color: var(--accent);
}}
.font-card p {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.type-scale {{
  display: grid;
  gap: 10px;
}}
.type-row {{
  display: grid;
  grid-template-columns: minmax(150px, 220px) minmax(0, 1fr);
  gap: 12px 20px;
  align-items: baseline;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
}}
.type-meta {{
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}}
.type-name {{
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--accent);
}}
.type-spec {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.type-sample {{
  min-width: 0;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.type-display {{
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 3vw, 2.25rem);
  line-height: 1.18;
  font-weight: 700;
}}
.type-h1 {{
  font-family: var(--font-display);
  font-size: 1.625rem;
  line-height: 1.25;
  font-weight: 700;
}}
.type-h2 {{
  font-size: 1.25rem;
  line-height: 1.32;
  font-weight: 700;
}}
.type-body {{
  font-size: 1rem;
  line-height: 1.6;
}}
.type-caption {{
  font-size: 13px;
  line-height: 1.5;
  font-weight: 500;
  color: var(--fg-sec);
}}
.type-mono {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  line-height: 1.5;
  font-weight: 500;
}}
.mockup-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: 16px;
}}
.mockup-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.mockup-stage {{
  padding: 10px;
  background-color: var(--surface-alt);
  border-bottom: 1px solid var(--border);
}}
.mockup-stage svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.mockup-body {{
  padding: 14px 16px;
}}
.mockup-body h3 {{
  margin: 0 0 6px;
  font-size: 1rem;
  color: var(--fg);
}}
.vi-footer {{
  margin-top: 44px;
  padding-top: 18px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px 16px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
@media (max-width: 680px) {{
  .type-row {{
    grid-template-columns: 1fr;
  }}
  .wcag-table thead {{
    display: none;
  }}
  .wcag-table, .wcag-table tbody, .wcag-table tr, .wcag-table td {{
    display: block;
    width: 100%;
  }}
  .wcag-table tr {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
  }}
  .wcag-table td {{
    border: none;
    padding: 4px 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }}
  .wcag-table td::before {{
    content: attr(data-label);
    font-weight: 700;
    color: var(--fg-sec);
    flex-shrink: 0;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
@page {{
  size: A4;
  margin: 15mm 15mm 17mm 15mm;
  @top-center {{
    content: "{print_header_text}";
    font-size: 8.5pt;
    color: #5C564F;
  }}
  @bottom-center {{
    content: counter(page) " / " counter(pages);
    font-family: Georgia, 'Noto Serif SC', serif;
    font-size: 9pt;
    color: #5C564F;
  }}
}}
@media print {{
  :root, :root[data-theme="dark"], :root[data-theme="light"] {{
    color-scheme: light !important;
{_css_var_lines(light_vars, "    ")}
  }}
  .no-print, .theme-btn {{
    display: none !important;
  }}
  .hero-logo-light {{
    display: block !important;
  }}
  .hero-logo-dark {{
    display: none !important;
  }}
  .shell {{
    max-width: none;
    padding: 0;
  }}
  .hero, .card, .swatch-card, .dont-card, .mockup-card, .clearspace-box, .type-row, .table-wrap, .scale-block, .scale-strip, .scale-cell {{
    box-shadow: none !important;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .sec-head, .sub-heading, h2, h3 {{
    break-after: avoid;
    page-break-after: avoid;
  }}
  .swatch-grid {{
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }}
  .swatch-body {{
    padding: 10px 11px;
  }}
  .swatch-specs div {{
    gap: 6px;
  }}
  .swatch-specs dd, .swatch-val {{
    font-size: 0.69rem;
    letter-spacing: -0.01em;
    white-space: nowrap;
  }}
  .vi-section.print-break {{
    break-before: page;
    page-break-before: always;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="top-meta">BRAND VISUAL IDENTITY GUIDELINES · {esc_brand} · {generated_date}</div>
    <div class="top-actions no-print">
      <button type="button" id="theme-toggle" class="theme-btn" aria-label="切换深色或浅色预览模式">切换深浅模式</button>
    </div>
  </header>

  <section class="hero" aria-label="品牌规范书封面">
    <div class="hero-logo-wrap">
      <div class="hero-logo-light">{svg_horiz}</div>
      <div class="hero-logo-dark">{svg_mlight}</div>
    </div>
    <h1>{esc_brand} 品牌视觉识别规范书</h1>
    <p class="hero-tagline">{esc_tag}</p>
    <p class="hero-brief">定位简报：{esc_query}{(' · ' + esc_industry) if esc_industry else ''}</p>
    <div class="pill-row">{pills_html}</div>
  </section>

  <main>
    <section class="vi-section" id="sec-logo">
      <div class="sec-head">
        <span class="sec-num">01</span>
        <h2>标志系统（Logo System）</h2>
      </div>
      <p class="sec-lead">主标志包含横版锁形、竖版堆叠、1:1 纯图形徽标及单色深墨/反白五大标准变体，全部基于 OKLCH 感知色板与可编辑纯矢量几何原语构建。</p>
      <div class="logo-grid">
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_horiz}</div>
          <h3>横版主标（Horizontal Lockup）</h3>
          <p class="card-desc">首选标准应用形态，适用于官网导航、信笺抬头、汇报封面与横向展板。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_stack}</div>
          <h3>竖版堆叠标（Stacked Lockup）</h3>
          <p class="card-desc">适用于工牌、竖版海报、包装正面与居中对称版面。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_icon}</div>
          <h3>纯图形徽标（Icon Mark 1:1）</h3>
          <p class="card-desc">适用于 App 图标、Favicon、社交头像与极小尺寸印记。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_mdark}</div>
          <h3>单色深墨版（Mono Dark · #141210）</h3>
          <p class="card-desc">专供黑白打印、传真、盖章与极简浅底单色印刷工艺。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-dark">{svg_mlight}</div>
          <h3>单色反白版（Mono Light · #FAF8F4）</h3>
          <p class="card-desc">专供深色模式界面、深底摄影图叠加、丝印与烫银工艺。</p>
        </article>
      </div>

      <div class="clearspace-box">
        <h3>制图网格与安全净空规范（Clearspace &amp; Minimum Size）</h3>
        {svg_cs}
        <p class="clearspace-note">安全净空：四周 ≥ 1x（x = 徽标半高） · 最小应用尺寸：数字端高度 ≥ 24px / 印刷端高度 ≥ 12mm</p>
      </div>

      <h3 class="sub-heading">标志视觉误用禁区（Don'ts）</h3>
      <div class="dont-grid">{dont_cards_html}</div>
    </section>

    <section class="vi-section print-break" id="sec-color">
      <div class="sec-head">
        <span class="sec-num">02</span>
        <h2>色彩系统与无障碍对比度矩阵</h2>
      </div>
      <p class="sec-lead">基于 OKLCH 感知均匀色彩空间构建核心品牌色、50–900 十阶色阶与四色印刷 CMYK 对照表，全部文本与界面组合均经 WCAG 2.1 不舍入实测。</p>
      <div class="swatch-grid">{swatch_cards_html}</div>
      <div class="scale-block">
        <h3 class="sub-heading">主品牌色 50–900 十阶色阶（OKLCH Ramp）</h3>
        <div class="scale-strip">{scale_strip_html}</div>
      </div>
      <h3 class="sub-heading">WCAG 2.1 对比度实测矩阵</h3>
      <div class="table-wrap">
        <table class="wcag-table">
          <thead>
            <tr>
              <th>配色组合</th>
              <th>前景色</th>
              <th>背景色</th>
              <th>实测对比度</th>
              <th>无障碍判定</th>
            </tr>
          </thead>
          <tbody>{wcag_rows_html}</tbody>
        </table>
      </div>
    </section>

    <section class="vi-section" id="sec-type">
      <div class="sec-head">
        <span class="sec-num">03</span>
        <h2>字体与排版层级（Typography Scale）</h2>
      </div>
      <p class="sec-lead">离线系统字体栈确保零远程字体依赖下依旧保持出版级阅读节奏，六级字号覆盖展示大标、正文阅读与精密参数标注。</p>
      <div class="font-stacks">
        <div class="font-card"><h3>展示衬线栈（Display / Serif）</h3><p>{html.escape(_FONT_STACK_SERIF)}</p></div>
        <div class="font-card"><h3>界面无衬线栈（UI / Sans）</h3><p>{html.escape(_FONT_STACK_SANS)}</p></div>
        <div class="font-card"><h3>等宽参数栈（Code / Mono）</h3><p>{html.escape(_FONT_STACK_MONO)}</p></div>
      </div>
      <div class="type-scale">{type_rows_html}</div>
    </section>

    <section class="vi-section print-break" id="sec-mockups">
      <div class="sec-head">
        <span class="sec-num">04</span>
        <h2>商业应用样机预览（6 大零 API 矢量场景）</h2>
      </div>
      <p class="sec-lead">以下六组高频商业与数字触点样机均由真实品牌矢量徽标、色板令牌与可扫描 ISO 二维码直接渲染生成。</p>
      <div class="mockup-grid">{mockup_cards_html}</div>
    </section>
  </main>

  <footer class="vi-footer">
    <span>{esc_brand} · {esc_sub}</span>
    <span>主页：{esc_web} · 联络：{esc_contact}</span>
  </footer>
</div>
<script>
(function() {{
  const root = document.documentElement;
  const btn = document.getElementById('theme-toggle');
  if (!btn) return;
  const syncLabel = () => {{
    const cur = root.getAttribute('data-theme');
    const isDark = cur === 'dark' || (!cur && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    btn.textContent = isDark ? '切换浅色模式' : '切换深色模式';
  }};
  syncLabel();
  btn.addEventListener('click', () => {{
    const cur = root.getAttribute('data-theme');
    const sysDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    const next = cur ? (cur === 'dark' ? 'light' : 'dark') : (sysDark ? 'light' : 'dark');
    root.setAttribute('data-theme', next);
    syncLabel();
  }});
}})();
</script>
</body>
</html>
"""

    html_path = out_root / "brand-guidelines.html"
    html_path.write_text(html_doc, encoding="utf-8")

    pdf_path_str: str | None = None
    pdf_pages = 0
    if export_pdf:
        pdf_path = out_root / "brand-guidelines.pdf"
        with poster_mod.open_browser() as browser:
            page = browser.new_page(viewport={"width": 1240, "height": 1754}, offline=True, color_scheme="light")
            try:
                page.goto(html_path.resolve().as_uri(), wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(pdf_path),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                page.close()
        doc = pymupdf.open(str(pdf_path))
        try:
            pdf_pages = len(doc)
        finally:
            doc.close()
        pdf_path_str = str(pdf_path)

    return {
        "ok": bool(suite_res.get("ok") and (not export_pdf or (pdf_path_str and pdf_pages >= 2))),
        "brand": clean_brand,
        "style": style.strip().lower(),
        "palette": palette_name,
        "out_dir": str(out_root),
        "html": str(html_path),
        "pdf": pdf_path_str,
        "pdf_pages": pdf_pages,
        "qr_svg": str(qr_path),
        "qr_info": qr_res,
        "logo_suite": suite_res,
        "colors": core_colors,
        "contrast_matrix": contrast_matrix,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="yf-design v4.6.0 零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 规范书引擎",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_suite = sub.add_parser("suite", help="仅生成 6 份品牌矢量 SVG、tokens.css 与透明 PNG/OG 卡片")
    p_suite.add_argument("--brand", required=True, help="品牌名称（支持中英文与长名称）")
    p_suite.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_suite.add_argument("--style", choices=brand_kit.SVG_STYLES, default="hexagon", help="几何原语风格")
    p_suite.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_suite.add_argument("--subtitle", default="", help="副标题")
    p_suite.add_argument("--tagline", default="", help="定位口号（用于 OG 社交卡片）")
    p_suite.add_argument("--no-png", action="store_true", help="跳过 Playwright 光栅化 PNG 导出")
    p_suite.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_guide = sub.add_parser("guidelines", help="生成完整五变体 Logo 套件 + 离线双模式 VI 手册 HTML + A4 分页 PDF")
    p_guide.add_argument("--brand", required=True, help="品牌名称（支持中英文与长名称）")
    p_guide.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_guide.add_argument("--query", default="", help="行业与品牌定位简报关键词")
    p_guide.add_argument("--tagline", default="", help="品牌核心口号")
    p_guide.add_argument("--style", choices=brand_kit.SVG_STYLES, default="hexagon", help="几何原语风格")
    p_guide.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_guide.add_argument("--subtitle", default="", help="副标题")
    p_guide.add_argument("--website", default="https://example.org", help="品牌官网 URL（用于生成矢量 QR 码与样机）")
    p_guide.add_argument("--contact", default="hello@example.org", help="品牌联络邮箱")
    p_guide.add_argument("--no-pdf", action="store_true", help="跳过 A4 分页 PDF 导出")
    p_guide.add_argument("--no-png", action="store_true", help="跳过 PNG/OG 卡片光栅化")
    p_guide.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    raw_args = list(sys.argv[1:] if argv is None else argv)
    # 省略子命令时默认路由至 guidelines（保留 -h/--help 顶层帮助）
    if raw_args and raw_args[0] not in ("suite", "guidelines", "-h", "--help"):
        raw_args = ["guidelines", *raw_args]

    parser = _build_parser()
    args = parser.parse_args(raw_args)

    if args.cmd == "suite":
        res = generate_logo_suite(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            export_png=not args.no_png,
            tagline=args.tagline,
        )
    else:
        res = build_brand_guidelines(
            args.brand,
            args.out_dir,
            query=args.query,
            tagline=args.tagline,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            website=args.website,
            contact=args.contact,
            export_pdf=not args.no_pdf,
            export_png=not args.no_png,
        )

    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if args.cmd == "suite":
            print(f"已生成品牌五变体 Logo 套件：{res['out_dir']}（6 SVG / {len(res['pngs'])} PNG）")
        else:
            print(f"已生成品牌 VI 规范书：{res['html']}" + (f" | PDF ({res['pdf_pages']} 页)：{res['pdf']}" if res.get("pdf") else ""))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
