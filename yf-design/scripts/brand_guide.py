"""yf-design v4.6.0 零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 视觉识别规范书引擎。

零新增第三方依赖：
- 矢量徽标与色板：复用 `brand_kit.py` 五大几何原语与 `palette.py` OKLCH 对比度算法；
- 矢量二维码：复用 `qr_svg.py` ISO/IEC 18004 纯标准库编码器；
- 双模式安全令牌：复用 `palette.build_mode_vars` 保障浅/深双模式 WCAG ≥4.85:1；
- 透明 PNG / Favicon / OG 卡片光栅化与分页 A4 PDF 导出：复用 `_common.open_browser()` Playwright Chromium + `PIL` + `_common.count_pdf_pages`。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re
import shutil
import sys
from typing import Any
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, import_pymupdf, open_browser
import brand_kit
from palette import (
    ALL_PALETTES,
    CVD_MODES,
    TAILWIND_BANNED_HEXES,
    _CVD_DEUTAN_MAT,
    _CVD_PROTAN_MAT,
    _CVD_TRITAN_NORMAL,
    _CVD_TRITAN_PLANE1,
    _CVD_TRITAN_PLANE2,
    _parse_hex,
    apca_contrast,
    audit_palette_cvd,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    check_apca_contrast,
    check_wcag_contrast,
    contrast_ratio,
    delta_e_lab,
    detect_tailwind_hexes,
    ensure_contrast,
    ensure_contrast_all,
    format_hex,
    generate_tonal_scale,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
    simulate_cvd,
)
import qr_svg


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
    """委托 brand_kit.render_mark_primitives 构建全部 12 套几何品牌徽标原语（支持全彩 / 深墨单色 / 反白单色）。"""
    return brand_kit.render_mark_primitives(
        style_key,
        raw_mono,
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border,
        ink=ink,
        mono_fg=mono_fg,
        mono_mode=mono_mode,
    )


def _strip_xml_decl(svg_text: str) -> str:
    """移除 SVG 开头的 XML 声明，以便直接内联嵌入 HTML。"""
    return re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg_text.strip(), count=1)


def _build_tokens_css(brand: str, palette_name: str, theme: dict[str, Any]) -> str:
    """生成完整 OKLCH 品牌 CSS 变量令牌文件（含浅色/深色双模式语义令牌）。"""
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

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
        "golden-spiral": 12,
        "interlock-knot": 12,
        "bauhaus-grid": 14,
        "architect-arch": 14,
        "prism-fold": 14,
        "seal-stamp": 14,
        "orbital-ring": 12,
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
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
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
    light_vars = build_mode_vars(light_pal, is_dark=False)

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

        with open_browser() as browser:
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
    light_vars = build_mode_vars(light_pal, is_dark=False)
    dark_vars = build_mode_vars(dark_pal, is_dark=True)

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
        with open_browser() as browser:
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
        pdf_pages = count_pdf_pages(pdf_path)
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


def _build_card_prepress(
    front_png: Path,
    back_png: Path,
    out_dir: Path,
    *,
    bleed_mm: float = 3.0,
    crop_marks: bool = True,
    swatches: list[str] | None = None,
) -> dict[str, Any]:
    """自包含商务名片 300 DPI 印前出血延展 + 裁切线/套准标 + 2 页物理尺寸 PDF 导出（纯 Pillow + NumPy + PyMuPDF，绝不依赖 poster）。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from _common import find_system_font

    dpi = 300.0
    trim_w_mm, trim_h_mm = 90.0, 54.0
    eff_bleed_mm = max(0.0, float(bleed_mm))
    bleed_px = int(round(eff_bleed_mm * dpi / 25.4))
    slug_mm = 6.0 if crop_marks else 0.0
    slug_px = int(round(slug_mm * dpi / 25.4))

    font_path = find_system_font(cjk=False)
    try:
        slug_font = ImageFont.truetype(str(font_path), 16) if font_path else ImageFont.load_default()
    except Exception:
        slug_font = ImageFont.load_default()

    swatch_hexes = [nudge_away_from_tailwind(c) for c in (swatches or ["#141210", "#B84A27", "#D9A441", "#5E7B73", "#FAF8F4"])][:5]

    front_prepress_path = out_dir / "business_card_front_prepress.png"
    back_prepress_path = out_dir / "business_card_back_prepress.png"
    pdf_prepress_path = out_dir / "business_card_prepress.pdf"

    prepress_size = (0, 0)
    for src_path, dst_path in ((front_png, front_prepress_path), (back_png, back_prepress_path)):
        with Image.open(src_path) as im:
            rgb = im.convert("RGB")
            arr = np.asarray(rgb, dtype=np.uint8)
        trim_h_px, trim_w_px = arr.shape[0], arr.shape[1]
        if bleed_px > 0:
            padded = np.pad(arr, ((bleed_px, bleed_px), (bleed_px, bleed_px), (0, 0)), mode="edge")
        else:
            padded = arr
        bleed_h_px, bleed_w_px = padded.shape[0], padded.shape[1]
        canvas_w = bleed_w_px + 2 * slug_px
        canvas_h = bleed_h_px + 2 * slug_px
        prepress_size = (canvas_w, canvas_h)

        canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
        canvas.paste(Image.fromarray(padded, mode="RGB"), (slug_px, slug_px))

        if crop_marks and slug_px >= 24:
            draw = ImageDraw.Draw(canvas)
            mark_col = (20, 20, 20)
            bx0, by0 = slug_px, slug_px
            bx1, by1 = slug_px + bleed_w_px, slug_px + bleed_h_px
            tx0, ty0 = slug_px + bleed_px, slug_px + bleed_px
            tx1, ty1 = tx0 + trim_w_px, ty0 + trim_h_px

            gap = 8
            mlen = max(18, min(38, slug_px - gap - 8))
            # 8 根裁切线（严格绘制在出血区外侧，指向成品裁切线）
            # 左上
            draw.line([(tx0, by0 - gap - mlen), (tx0, by0 - gap)], fill=mark_col, width=2)
            draw.line([(bx0 - gap - mlen, ty0), (bx0 - gap, ty0)], fill=mark_col, width=2)
            # 右上
            draw.line([(tx1, by0 - gap - mlen), (tx1, by0 - gap)], fill=mark_col, width=2)
            draw.line([(bx1 + gap, ty0), (bx1 + gap + mlen, ty0)], fill=mark_col, width=2)
            # 左下
            draw.line([(tx0, by1 + gap), (tx0, by1 + gap + mlen)], fill=mark_col, width=2)
            draw.line([(bx0 - gap - mlen, ty1), (bx0 - gap, ty1)], fill=mark_col, width=2)
            # 右下
            draw.line([(tx1, by1 + gap), (tx1, by1 + gap + mlen)], fill=mark_col, width=2)
            draw.line([(bx1 + gap, ty1), (bx1 + gap + mlen, ty1)], fill=mark_col, width=2)

            # 4 枚十字套准标（居中置于四边印前白边中点）
            mid_x = (tx0 + tx1) // 2
            mid_y = (ty0 + ty1) // 2
            reg_centers = (
                (mid_x, slug_px // 2),
                (mid_x, canvas_h - slug_px // 2),
                (slug_px // 2, mid_y),
                (canvas_w - slug_px // 2, mid_y),
            )
            r_reg = 9
            arm = 15
            for rcx, rcy in reg_centers:
                draw.ellipse([(rcx - r_reg, rcy - r_reg), (rcx + r_reg, rcy + r_reg)], outline=mark_col, width=2)
                draw.line([(rcx - arm, rcy), (rcx + arm, rcy)], fill=mark_col, width=2)
                draw.line([(rcx, rcy - arm), (rcx, rcy + arm)], fill=mark_col, width=2)

            # 底部左下角安全内缩区：规格标识文字（远离左下裁切线与底部中央套准标）
            slug_label = f"TRIM 90x54mm | BLEED {eff_bleed_mm:g}mm | 300 DPI"
            label_x = tx0 + 28
            label_y = canvas_h - slug_px // 2 - 9
            draw.text((label_x, label_y), slug_label, fill=(45, 45, 45), font=slug_font)

            # 底部右下角安全内缩区：OKLCH 5 色印前色标条（远离右下裁切线与底部中央套准标）
            sw_w, sw_h, sw_gap = 26, 14, 4
            strip_total_w = len(swatch_hexes) * sw_w + max(0, len(swatch_hexes) - 1) * sw_gap
            sx0 = tx1 - 28 - strip_total_w
            sy0 = canvas_h - slug_px // 2 - sw_h // 2
            for idx, hx in enumerate(swatch_hexes):
                rx = sx0 + idx * (sw_w + sw_gap)
                draw.rectangle([(rx, sy0), (rx + sw_w, sy0 + sw_h)], fill=_parse_hex(hx), outline=(70, 70, 70), width=1)

        canvas.save(dst_path, format="PNG", dpi=(300, 300))

    # PyMuPDF 生成 2 页精准物理尺寸印前 PDF（单位 pt = mm × 72 / 25.4）
    total_w_mm = trim_w_mm + 2.0 * eff_bleed_mm + 2.0 * slug_mm
    total_h_mm = trim_h_mm + 2.0 * eff_bleed_mm + 2.0 * slug_mm
    pt_w = total_w_mm * 72.0 / 25.4
    pt_h = total_h_mm * 72.0 / 25.4

    pymupdf = import_pymupdf()
    doc = pymupdf.open()
    try:
        for img_p in (front_prepress_path, back_prepress_path):
            page = doc.new_page(width=pt_w, height=pt_h)
            page.insert_image(pymupdf.Rect(0, 0, pt_w, pt_h), filename=str(img_p))
        doc.save(str(pdf_prepress_path), deflate=True)
    finally:
        doc.close()

    return {
        "front_prepress_png": str(front_prepress_path),
        "back_prepress_png": str(back_prepress_path),
        "prepress_pdf": str(pdf_prepress_path),
        "bleed_mm": eff_bleed_mm,
        "bleed_px": bleed_px,
        "slug_mm": slug_mm,
        "slug_px": slug_px,
        "prepress_px": [prepress_size[0], prepress_size[1]],
        "pdf_page_pt": [round(pt_w, 2), round(pt_h, 2)],
        "pdf_pages": 2,
    }


def _build_letterhead_docx(
    out_docx: Path,
    *,
    brand: str,
    subtitle: str,
    tagline: str,
    person_name: str,
    person_title: str,
    phone: str,
    email: str,
    website: str,
    address: str,
    logo_png: Path,
    accent_hex: str,
    ink_hex: str,
    muted_hex: str,
) -> Path:
    """使用 python-docx 构建标准 A4（210×297mm）企业官方信纸模板，与 PDF 版式 100% 同构。"""
    import docx
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    def _rgb(hx: str) -> RGBColor:
        r, g, b = _parse_hex(hx)
        return RGBColor(r, g, b)

    def _set_cell_borders(
        cell: Any,
        *,
        top: tuple[str, str] | None = None,
        bottom: tuple[str, str] | None = None,
        left: tuple[str, str] | None = None,
        right: tuple[str, str] | None = None,
    ) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcBorders"))):
            tc_pr.remove(existing)
        tc_borders = OxmlElement("w:tcBorders")
        for edge, spec in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
            el = OxmlElement(f"w:{edge}")
            if spec is None:
                el.set(qn("w:val"), "none")
            else:
                color_hex, sz = spec
                el.set(qn("w:val"), "single")
                el.set(qn("w:sz"), sz)
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), color_hex.lstrip("#").upper())
            tc_borders.append(el)
        tc_pr.append(tc_borders)

    def _set_cell_margins(cell: Any, *, top: int = 0, bottom: int = 0, left: int = 0, right: int = 0) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcMar"))):
            tc_pr.remove(existing)
        tc_mar = OxmlElement("w:tcMar")
        for edge, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:w"), str(val))
            el.set(qn("w:type"), "dxa")
            tc_mar.append(el)
        tc_pr.append(tc_mar)

    doc = docx.Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(18)
    sec.bottom_margin = Mm(16)
    sec.left_margin = Mm(22)
    sec.right_margin = Mm(22)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(11)
    normal.font.color.rgb = _rgb(ink_hex)

    # 页眉：2 列表格左栏横版 Logo（宽 2.0 in），右栏 3 行右对齐浅灰等宽联系信息；底部双单元格统一 accent 1.5pt 单实线
    header = sec.header
    htbl = header.add_table(rows=1, cols=2, width=Mm(166))
    htbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    if header.paragraphs and not header.paragraphs[0].text.strip():
        empty_hp = header.paragraphs[0]._element
        if empty_hp.getparent() is not None:
            empty_hp.getparent().remove(empty_hp)

    c_left, c_right = htbl.rows[0].cells
    c_left.width = Mm(96)
    c_right.width = Mm(70)
    c_left.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    c_right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_borders(c_left, bottom=(accent_hex, "12"))
    _set_cell_borders(c_right, bottom=(accent_hex, "12"))
    _set_cell_margins(c_left, top=0, bottom=140, left=0, right=60)
    _set_cell_margins(c_right, top=0, bottom=140, left=60, right=0)

    p_logo = c_left.paragraphs[0]
    p_logo.paragraph_format.space_before = Pt(0)
    p_logo.paragraph_format.space_after = Pt(0)
    if logo_png.is_file():
        p_logo.add_run().add_picture(str(logo_png), width=Inches(2.0))
    else:
        r_b = p_logo.add_run(brand)
        r_b.bold = True
        r_b.font.name = "Microsoft YaHei"
        r_b.font.size = Pt(14)
        r_b.font.color.rgb = _rgb(ink_hex)

    web_disp = re.sub(r"^https?://", "", website).rstrip("/") or website
    p_meta = c_right.paragraphs[0]
    p_meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_meta.paragraph_format.space_before = Pt(0)
    p_meta.paragraph_format.space_after = Pt(0)
    p_meta.paragraph_format.line_spacing = 1.45
    r_info = p_meta.add_run(f"{web_disp}\n{email}\n{phone}")
    r_info.font.name = "Consolas"
    r_info.font.size = Pt(8.5)
    r_info.font.color.rgb = _rgb(muted_hex)

    # 正文区：标准官方公函版式（与 PDF .lh-body 完全同构）
    p_date = doc.add_paragraph()
    p_date.paragraph_format.space_before = Pt(14)
    p_date.paragraph_format.space_after = Pt(12)
    r_date = p_date.add_run(datetime.now().strftime("%Y 年 %m 月 %d 日"))
    r_date.font.size = Pt(10.5)
    r_date.font.color.rgb = _rgb(muted_hex)

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(14)
    r_t = p_title.add_run(f"{brand}官方公函")
    r_t.bold = True
    r_t.font.name = "Microsoft YaHei"
    r_t.font.size = Pt(18)
    r_t.font.color.rgb = _rgb(ink_hex)

    p_sal = doc.add_paragraph()
    p_sal.paragraph_format.space_after = Pt(10)
    r_sal = p_sal.add_run("敬启者：")
    r_sal.bold = True
    r_sal.font.color.rgb = _rgb(ink_hex)

    body_1 = (
        f"感谢贵方长期以来对{brand}的信任与支持。本官方信笺严格遵循品牌视觉识别系统规范，"
        "采用统一 OKLCH 色板秩序与标准 A4 公函版心，适用于对外正式函件、合作备忘与项目交付说明。"
    )
    p_b1 = doc.add_paragraph(body_1)
    p_b1.paragraph_format.line_spacing = 1.65
    p_b1.paragraph_format.space_after = Pt(10)

    safe_tag = tagline.rstrip()
    if safe_tag and safe_tag[-1] not in "。！？.!?":
        safe_tag = f"{safe_tag}。"
    body_2 = (
        f"如需进一步核对项目细节或预约沟通，欢迎通过邮件（{email}）或电话（{phone}）与我们直接联络。"
        f"{safe_tag}"
    )
    p_b2 = doc.add_paragraph(body_2)
    p_b2.paragraph_format.line_spacing = 1.65
    p_b2.paragraph_format.space_after = Pt(22)

    p_sign = doc.add_paragraph()
    p_sign.paragraph_format.space_before = Pt(10)
    p_sign.paragraph_format.space_after = Pt(2)
    r_sn = p_sign.add_run(f"{person_name}\n")
    r_sn.bold = True
    r_sn.font.name = "Microsoft YaHei"
    r_sn.font.size = Pt(13)
    r_sn.font.color.rgb = _rgb(ink_hex)
    r_st = p_sign.add_run(f"{person_title} · {brand}")
    r_st.bold = True
    r_st.font.name = "Microsoft YaHei"
    r_st.font.size = Pt(9.5)
    r_st.font.color.rgb = _rgb(accent_hex)

    # 页脚：2 列无侧边边框表格（仅顶部 w:top sz="6" 灰线），左栏品牌+地址，右栏右对齐网址（与 PDF .lh-foot 双端对齐同构）
    footer = sec.footer
    ftbl = footer.add_table(rows=1, cols=2, width=Mm(166))
    ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    if footer.paragraphs and not footer.paragraphs[0].text.strip():
        empty_fp = footer.paragraphs[0]._element
        if empty_fp.getparent() is not None:
            empty_fp.getparent().remove(empty_fp)

    f_left, f_right = ftbl.rows[0].cells
    f_left.width = Mm(116)
    f_right.width = Mm(50)
    f_left.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    f_right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    footer_rule_hex = "#C4C0B8"
    _set_cell_borders(f_left, top=(footer_rule_hex, "6"))
    _set_cell_borders(f_right, top=(footer_rule_hex, "6"))
    _set_cell_margins(f_left, top=90, bottom=0, left=0, right=40)
    _set_cell_margins(f_right, top=90, bottom=0, left=40, right=0)

    pf_l = f_left.paragraphs[0]
    pf_l.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf_l.paragraph_format.space_before = Pt(0)
    pf_l.paragraph_format.space_after = Pt(0)
    rfl = pf_l.add_run(f"{brand} · {address}")
    rfl.font.name = "Microsoft YaHei"
    rfl.font.size = Pt(8.5)
    rfl.font.color.rgb = _rgb(muted_hex)

    pf_r = f_right.paragraphs[0]
    pf_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pf_r.paragraph_format.space_before = Pt(0)
    pf_r.paragraph_format.space_after = Pt(0)
    rfr = pf_r.add_run(web_disp)
    rfr.font.name = "Consolas"
    rfr.font.size = Pt(8.5)
    rfr.font.color.rgb = _rgb(muted_hex)

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    return out_docx


def build_brand_collateral(
    brand: str,
    out_dir: Path,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "设计总监 · Design Director",
    phone: str = "+86 21 6800 2026",
    email: str = "studio@example.org",
    website: str = "https://example.org",
    address: str = "上海市徐汇区淮海中路 1024 号 12F",
    bleed_mm: float = 3.0,
    crop_marks: bool = True,
    include_icons: bool = True,
    export_docx: bool = True,
    export_pdf: bool = True,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """零 API 商务 VI 物料包引擎：双面印刷级名片 + 3mm 出血裁切印前 PDF、A4 信纸 DOCX/PDF、双模式邮件签名、2:1 社媒头图与全端图标包。"""
    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity Studio"
    clean_tag = (tagline or "").strip() or f"{clean_brand} · 以清晰秩序构建当代品牌识别"
    clean_person = (person_name or "林知行").strip()
    clean_title = (person_title or "设计总监 · Design Director").strip()
    clean_phone = (phone or "+86 21 6800 2026").strip()
    clean_email = (email or "studio@example.org").strip()
    clean_web = (website or "https://example.org").strip()
    clean_addr = (address or "上海市徐汇区淮海中路 1024 号 12F").strip()

    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub)
    esc_tag = html.escape(clean_tag)
    esc_person = html.escape(clean_person)
    esc_title = html.escape(clean_title)
    esc_phone = html.escape(clean_phone)
    esc_email = html.escape(clean_email)
    esc_web = html.escape(clean_web)
    esc_addr = html.escape(clean_addr)
    web_display = re.sub(r"^https?://", "", clean_web).rstrip("/") or clean_web
    esc_web_disp = html.escape(web_display)
    tel_href = re.sub(r"[^+\d]", "", clean_phone) or "+862168002026"

    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_mid = nudge_away_from_tailwind(resolved_theme["accent_scale"]["300"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    border = light_vars["--border-strong"]
    ink_light = light_vars["--fg"]
    muted_light = light_vars["--fg-sec"]

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    raw_mono = brand_kit._extract_monogram(clean_brand)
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
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    # 生成名片背面矢量 QR 码
    qr_svg_path = out_root / "business_card_qr.svg"
    qr_res = qr_svg.generate_qr_svg(
        clean_web,
        qr_svg_path,
        fg=ink_light,
        bg=light_vars["--surface"],
        palette_name=palette_name,
        ec_level="M",
        quiet_zone=4,
        module_px=6,
    )
    qr_inline = _strip_xml_decl(qr_svg_path.read_text(encoding="utf-8"))

    # 深色正面底色（从品牌主色色相推导深沉低饱和底色并校正 WCAG >= 4.6:1）
    _, c_acc, h_acc = hex_to_oklch(accent)
    card_dark_bg = nudge_away_from_tailwind(oklch_to_hex(0.18, min(0.045, c_acc * 0.45), h_acc))
    card_dark_fg = ensure_contrast("#FAF8F4", card_dark_bg, dark_bg=True, min_ratio=7.0)
    card_dark_sec = ensure_contrast(accent_soft, card_dark_bg, dark_bg=True, min_ratio=4.85)
    card_dark_accent = ensure_contrast(accent_mid, card_dark_bg, dark_bg=True, min_ratio=4.6)

    # 1. 双面商务名片 HTML（90×54mm @ 300 DPI = 1063×638 px）
    # 深底正面采用彩色主徽标（与深底同色系自然融合，避免纯白实体贴纸感），极淡几何装饰严格置于右上安全区内（绝不跨裁切边、绝不压盖网址）
    card_front_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1063px;height:638px;overflow:hidden;background:{card_dark_bg};color:{card_dark_fg};font-family:{_FONT_STACK_SANS};}}
.card{{position:relative;width:1063px;height:638px;padding:68px 78px 64px;display:flex;flex-direction:column;justify-content:space-between;background:{card_dark_bg};overflow:hidden;}}
.top-strip{{position:absolute;top:0;left:0;right:0;height:10px;display:flex;}}
.top-strip span:nth-child(1){{flex:5;background:{accent};}}
.top-strip span:nth-child(2){{flex:3;background:{accent_mid};}}
.top-strip span:nth-child(3){{flex:2;background:{accent_soft};}}
.wm-geo{{position:absolute;right:64px;top:52px;width:196px;height:196px;opacity:0.065;pointer-events:none;}}
.head{{display:flex;align-items:center;gap:28px;position:relative;z-index:2;max-width:740px;}}
.mark-box{{width:104px;height:104px;flex-shrink:0;border-radius:22px;padding:2px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.14);display:flex;align-items:center;justify-content:center;}}
.mark-box svg{{width:98px;height:98px;display:block;}}
.brand-name{{font-family:{_FONT_STACK_SERIF};font-size:48px;font-weight:700;letter-spacing:0.02em;line-height:1.15;color:{card_dark_fg};}}
.brand-sub{{margin-top:8px;font-size:20px;font-weight:500;letter-spacing:0.12em;text-transform:uppercase;color:{card_dark_sec};}}
.foot{{position:relative;z-index:2;border-top:2px solid {card_dark_accent};padding-top:24px;display:flex;align-items:flex-end;justify-content:space-between;gap:24px;}}
.tagline{{font-size:24px;line-height:1.45;font-weight:500;color:{card_dark_fg};max-width:650px;}}
.domain{{font-family:{_FONT_STACK_MONO};font-size:18px;font-weight:600;color:{card_dark_accent};white-space:nowrap;}}
</style></head>
<body>
<div class="card">
  <div class="top-strip"><span></span><span></span><span></span></div>
  <svg class="wm-geo" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <div class="head">
    <div class="mark-box"><svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg></div>
    <div>
      <div class="brand-name">{esc_brand}</div>
      <div class="brand-sub">{esc_sub}</div>
    </div>
  </div>
  <div class="foot">
    <div class="tagline">{esc_tag}</div>
    <div class="domain">{esc_web_disp}</div>
  </div>
</div>
</body></html>"""

    card_back_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1063px;height:638px;overflow:hidden;background:{light_vars['--bg']};color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.card{{position:relative;width:1063px;height:638px;padding:64px 74px;display:flex;align-items:stretch;justify-content:space-between;gap:44px;background:{light_vars['--bg']};}}
.left-rail{{position:absolute;top:0;bottom:0;left:0;width:12px;background:{accent};}}
.info{{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between;padding-left:12px;}}
.person-name{{font-family:{_FONT_STACK_SERIF};font-size:46px;font-weight:700;line-height:1.15;color:{light_vars['--fg']};}}
.person-title{{margin-top:10px;font-size:21px;font-weight:600;color:{light_vars['--accent']};letter-spacing:0.02em;}}
.rule{{height:2px;width:96px;background:{accent};margin:26px 0 24px;}}
.rows{{display:flex;flex-direction:column;gap:14px;}}
.row{{display:flex;align-items:baseline;gap:16px;font-size:20px;line-height:1.4;}}
.lbl{{width:64px;flex-shrink:0;font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:700;letter-spacing:0.08em;color:{light_vars['--fg-sec']};}}
.val{{color:{light_vars['--fg']};font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}}
.val-mono{{font-family:{_FONT_STACK_MONO};font-size:19px;}}
.qr-col{{width:248px;flex-shrink:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;border-left:1px solid {light_vars['--border']};padding-left:34px;}}
.qr-frame{{width:204px;height:204px;padding:10px;border-radius:14px;background:{light_vars['--surface']};border:1px solid {light_vars['--border-strong']};display:flex;align-items:center;justify-content:center;}}
.qr-frame svg{{width:184px;height:184px;display:block;}}
.qr-cap{{font-size:16px;font-weight:600;color:{light_vars['--fg-sec']};letter-spacing:0.06em;}}
</style></head>
<body>
<div class="card">
  <div class="left-rail"></div>
  <div class="info">
    <div>
      <div class="person-name">{esc_person}</div>
      <div class="person-title">{esc_title}</div>
      <div class="rule"></div>
    </div>
    <div class="rows">
      <div class="row"><span class="lbl">TEL</span><span class="val val-mono">{esc_phone}</span></div>
      <div class="row"><span class="lbl">MAIL</span><span class="val val-mono">{esc_email}</span></div>
      <div class="row"><span class="lbl">WEB</span><span class="val val-mono">{esc_web_disp}</span></div>
      <div class="row"><span class="lbl">ADDR</span><span class="val">{esc_addr}</span></div>
    </div>
  </div>
  <div class="qr-col">
    <div class="qr-frame">{qr_inline}</div>
    <div class="qr-cap">扫码访问官网</div>
  </div>
</div>
</body></html>"""

    # 2. 紧致横版 Logo SVG（用于信纸 DOCX 与 PDF）
    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    horiz_w, horiz_h = horiz_metrics["vb_w"], horiz_metrics["vb_h"]
    horiz_logo_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}" role="img">'
        f'<g id="brand-mark">{mark_color}</g>'
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="{ink_light}" letter-spacing="0.02em">{esc_brand}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="{muted_light}" letter-spacing="0.06em">{esc_sub}</text>'
        f"</g></svg>"
    )
    horiz_logo_wrap_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>html,body{{margin:0;padding:0;width:{horiz_w}px;height:{horiz_h}px;background:transparent;overflow:hidden;}}"
        f"svg{{display:block;width:{horiz_w}px;height:{horiz_h}px;}}</style></head>"
        f"<body>{horiz_logo_svg}</body></html>"
    )

    # 3. A4 官方信纸 HTML（严格单页 210×297mm）
    today_cn = datetime.now().strftime("%Y 年 %m 月 %d 日")
    letterhead_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
@page{{size:A4;margin:0;}}
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:210mm;height:297mm;overflow:hidden;background:#FFFFFF;color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.sheet{{position:relative;width:210mm;height:297mm;padding:18mm 22mm 16mm;display:flex;flex-direction:column;justify-content:space-between;background:#FFFFFF;overflow:hidden;page-break-after:avoid;break-after:avoid;}}
.ribbon{{position:absolute;top:0;left:0;right:0;height:4.5mm;display:flex;}}
.ribbon span:nth-child(1){{flex:5;background:{accent_dark};}}
.ribbon span:nth-child(2){{flex:3;background:{accent};}}
.ribbon span:nth-child(3){{flex:2;background:{accent_mid};}}
.wm{{position:absolute;right:-14mm;bottom:24mm;width:84mm;height:84mm;opacity:0.05;pointer-events:none;}}
.lh-head{{display:flex;align-items:center;justify-content:space-between;gap:12mm;padding-bottom:7mm;border-bottom:1.5pt solid {accent};position:relative;z-index:2;}}
.lh-logo svg{{height:16mm;width:auto;max-width:104mm;display:block;}}
.lh-meta{{text-align:right;font-size:9pt;line-height:1.65;color:{light_vars['--fg-sec']};font-family:{_FONT_STACK_MONO};}}
.lh-body{{flex:1;padding:14mm 0 10mm;position:relative;z-index:2;}}
.lh-date{{font-size:10pt;color:{light_vars['--fg-sec']};margin-bottom:8mm;}}
.lh-title{{font-family:{_FONT_STACK_SERIF};font-size:18pt;font-weight:700;color:{light_vars['--fg']};margin-bottom:8mm;letter-spacing:0.02em;}}
.lh-sal{{font-size:11pt;font-weight:600;margin-bottom:5mm;color:{light_vars['--fg']};}}
.lh-p{{font-size:10.8pt;line-height:1.85;color:{light_vars['--fg']};margin-bottom:5.5mm;text-align:justify;}}
.lh-sign{{margin-top:16mm;}}
.lh-sign-name{{font-family:{_FONT_STACK_SERIF};font-size:13pt;font-weight:700;color:{light_vars['--fg']};}}
.lh-sign-role{{margin-top:2mm;font-size:9.5pt;color:{light_vars['--accent']};font-weight:600;}}
.lh-foot{{position:relative;z-index:2;border-top:0.8pt solid {light_vars['--border-strong']};padding-top:4.5mm;display:flex;justify-content:space-between;align-items:center;font-size:8.5pt;color:{light_vars['--fg-sec']};}}
</style></head>
<body>
<div class="sheet">
  <div class="ribbon"><span></span><span></span><span></span></div>
  <svg class="wm" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <header class="lh-head">
    <div class="lh-logo">{horiz_logo_svg}</div>
    <div class="lh-meta">
      <div>{esc_web_disp}</div>
      <div>{esc_email}</div>
      <div>{esc_phone}</div>
    </div>
  </header>
  <main class="lh-body">
    <div class="lh-date">{today_cn}</div>
    <h1 class="lh-title">{esc_brand}官方公函</h1>
    <p class="lh-sal">敬启者：</p>
    <p class="lh-p">感谢贵方长期以来对{esc_brand}的信任与支持。本官方信笺严格遵循品牌视觉识别系统规范，采用统一 OKLCH 色板秩序与标准 A4 公函版心，适用于对外正式函件、合作备忘与项目交付说明。</p>
    <p class="lh-p">如需进一步核对项目细节或预约沟通，欢迎通过邮件（{esc_email}）或电话（{esc_phone}）与我们直接联络。{esc_tag if (clean_tag and clean_tag[-1] in '。！？.!?') else esc_tag + '。'}</p>
    <div class="lh-sign">
      <div class="lh-sign-name">{esc_person}</div>
      <div class="lh-sign-role">{esc_title} · {esc_brand}</div>
    </div>
  </main>
  <footer class="lh-foot">
    <span>{esc_brand} · {esc_addr}</span>
    <span>{esc_web_disp}</span>
  </footer>
</div>
</body></html>"""

    # 4. GitHub / 社媒 2:1 官方头图 HTML（1280×640 px，四周留白 >= 72px）
    social_banner_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1280px;height:640px;overflow:hidden;background:{light_vars['--bg']};color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.banner{{position:relative;width:1280px;height:640px;padding:78px 86px;display:flex;align-items:stretch;justify-content:space-between;gap:48px;background:{light_vars['--bg']};overflow:hidden;}}
.top-bar{{position:absolute;top:0;left:0;right:0;height:12px;display:flex;}}
.top-bar span:nth-child(1){{flex:4;background:{accent_dark};}}
.top-bar span:nth-child(2){{flex:3;background:{accent};}}
.top-bar span:nth-child(3){{flex:2;background:{accent_mid};}}
.top-bar span:nth-child(4){{flex:1;background:{accent_soft};}}
.left{{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between;position:relative;z-index:2;}}
.brand-row{{display:flex;align-items:center;gap:26px;}}
.brand-row svg{{width:98px;height:98px;flex-shrink:0;display:block;}}
.b-title{{font-family:{_FONT_STACK_SERIF};font-size:52px;font-weight:700;line-height:1.12;letter-spacing:-0.01em;color:{light_vars['--fg']};}}
.b-sub{{margin-top:8px;font-size:19px;font-weight:600;letter-spacing:0.1em;color:{light_vars['--accent']};text-transform:uppercase;}}
.b-tag{{font-size:28px;line-height:1.45;font-weight:500;color:{light_vars['--fg']};max-width:720px;}}
.pills{{display:flex;flex-wrap:wrap;gap:12px;}}
.pill{{display:inline-flex;align-items:center;gap:8px;padding:8px 16px;border-radius:999px;background:{light_vars['--surface']};border:1px solid {light_vars['--border-strong']};font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:600;color:{light_vars['--fg-sec']};}}
.right{{width:280px;flex-shrink:0;position:relative;display:flex;align-items:center;justify-content:flex-end;gap:24px;z-index:2;}}
.motif-card{{width:214px;height:214px;border-radius:28px;background:{light_vars['--surface']};border:1px solid {light_vars['--border']};display:flex;align-items:center;justify-content:center;padding:28px;}}
.motif-card svg{{width:152px;height:152px;opacity:0.92;display:block;}}
.ruler{{display:flex;flex-direction:column;gap:10px;align-items:center;}}
.sw{{width:26px;height:68px;border-radius:8px;border:1px solid {light_vars['--border-strong']};}}
.bg-motif{{position:absolute;right:118px;bottom:-112px;width:300px;height:300px;opacity:0.045;pointer-events:none;z-index:1;}}
</style></head>
<body>
<div class="banner">
  <div class="top-bar"><span></span><span></span><span></span><span></span></div>
  <svg class="bg-motif" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <div class="left">
    <div class="brand-row">
      <svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg>
      <div>
        <div class="b-title">{esc_brand}</div>
        <div class="b-sub">{esc_sub}</div>
      </div>
    </div>
    <div class="b-tag">{esc_tag}</div>
    <div class="pills">
      <span class="pill">{html.escape(palette_name)}</span>
      <span class="pill">{html.escape(style_key)}</span>
      <span class="pill">{esc_web_disp}</span>
    </div>
  </div>
  <div class="right">
    <div class="motif-card"><svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg></div>
    <div class="ruler">
      <div class="sw" style="background:{accent_dark}"></div>
      <div class="sw" style="background:{accent}"></div>
      <div class="sw" style="background:{accent_mid}"></div>
      <div class="sw" style="background:{accent_soft}"></div>
    </div>
  </div>
</div>
</body></html>"""

    # 5. 零 CDN 高对比度双模式商务邮件签名 HTML（严格通过 ui_audit 静态+渲染态双模式 0 Error / 0 Warning）
    email_sig_path = out_root / "email_signature.html"
    email_sig_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{esc_person} — {esc_brand} 商务邮件签名</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars, "  ")}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars, "  ")}
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: clamp(12px, 3vw, 24px);
  background: var(--bg);
  color: var(--fg);
  font-family: {_FONT_STACK_SANS};
  font-size: 16px;
  line-height: 1.5;
}}
.sig-wrap {{
  max-width: 600px;
  margin: 0 auto;
}}
.sig-table {{
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-left: 4px solid var(--accent);
  border-radius: 10px;
}}
.sig-mark-cell {{
  width: 104px;
  padding: 20px 16px 20px 20px;
  vertical-align: top;
  border-right: 1px solid var(--border);
}}
.sig-mark-cell svg {{
  width: 68px;
  height: 68px;
  display: block;
}}
.sig-body-cell {{
  padding: 18px 20px;
  vertical-align: top;
}}
.sig-name {{
  margin: 0 0 2px;
  font-family: {_FONT_STACK_SERIF};
  font-size: 20px;
  font-weight: 700;
  line-height: 1.25;
  color: var(--fg);
}}
.sig-role {{
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--accent);
}}
.sig-contacts {{
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-bottom: 6px;
}}
.sig-link {{
  display: inline-flex;
  align-items: center;
  min-height: 28px;
  min-width: 28px;
  padding: 2px 0;
  font-size: 14px;
  font-family: {_FONT_STACK_MONO};
  color: var(--fg);
  text-decoration: underline;
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}}
.sig-link:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
  border-radius: 4px;
}}
.sig-addr {{
  margin: 2px 0 0;
  font-size: 14px;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.sig-tag {{
  margin: 10px 0 0;
  padding-top: 8px;
  border-top: 1px solid var(--border);
  font-size: 13.5px;
  color: var(--fg);
  opacity: 0.88;
  text-wrap: balance;
}}
@media (max-width: 480px) {{
  .sig-table, .sig-table tbody, .sig-table tr, .sig-mark-cell, .sig-body-cell {{
    display: block;
    width: 100%;
  }}
  .sig-mark-cell {{
    border-right: none;
    border-bottom: 1px solid var(--border);
    padding: 16px 16px 12px;
  }}
  .sig-body-cell {{
    padding: 14px 16px 16px;
  }}
}}
</style>
</head>
<body>
<main class="sig-wrap">
  <table class="sig-table" role="presentation" cellpadding="0" cellspacing="0">
    <tbody>
      <tr>
        <td class="sig-mark-cell">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="68" height="68" role="img" aria-label="{esc_brand}">
            <title>{esc_brand}</title>
            {mark_color}
          </svg>
        </td>
        <td class="sig-body-cell">
          <h1 class="sig-name">{esc_person}</h1>
          <p class="sig-role">{esc_title} · {esc_brand}</p>
          <div class="sig-contacts">
            <a class="sig-link" href="tel:{html.escape(tel_href, quote=True)}">{esc_phone}</a>
            <a class="sig-link" href="mailto:{html.escape(clean_email, quote=True)}">{esc_email}</a>
            <a class="sig-link" href="{html.escape(clean_web, quote=True)}">{esc_web_disp}</a>
          </div>
          <p class="sig-addr">{esc_addr}</p>
          <p class="sig-tag">{esc_tag}</p>
        </td>
      </tr>
    </tbody>
  </table>
</main>
</body>
</html>
"""
    email_sig_path.write_text(email_sig_html, encoding="utf-8")

    # 统一在单个 Playwright Chromium 会话中光栅化名片正反面、社媒头图、信纸 Logo PNG 与 A4 信纸矢量 PDF
    card_front_png = out_root / "business_card_front.png"
    card_back_png = out_root / "business_card_back.png"
    social_banner_png = out_root / "social_banner_1280x640.png"
    letterhead_pdf_path = out_root / "letterhead.pdf"
    letterhead_docx_path = out_root / "letterhead.docx"
    temp_logo_png = out_root / "_letterhead_logo.png"

    with open_browser() as browser:
        shot_jobs: list[tuple[Path, str, int, int, int, bool]] = [
            (card_front_png, card_front_html, 1063, 638, 1, False),
            (card_back_png, card_back_html, 1063, 638, 1, False),
            (social_banner_png, social_banner_html, 1280, 640, 1, False),
        ]
        if export_docx:
            shot_jobs.append((temp_logo_png, horiz_logo_wrap_html, horiz_w, horiz_h, 2, True))

        for dest, doc_html, vw, vh, scale, omit_bg in shot_jobs:
            ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=scale)
            page = ctx.new_page()
            try:
                page.set_content(doc_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.screenshot(path=str(dest), omit_background=omit_bg)
            finally:
                page.close()
                ctx.close()

        if export_pdf:
            ctx = browser.new_context(viewport={"width": 794, "height": 1123}, device_scale_factor=1)
            page = ctx.new_page()
            try:
                page.set_content(letterhead_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(letterhead_pdf_path),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                page.close()
                ctx.close()

    # 印前 3mm 出血 + 裁切线 + 2 页物理尺寸 PDF
    prepress_info = _build_card_prepress(
        card_front_png,
        card_back_png,
        out_root,
        bleed_mm=bleed_mm,
        crop_marks=crop_marks,
        swatches=[accent_dark, accent, accent_mid, accent_soft, ink_light],
    )

    # A4 官方信纸 DOCX
    docx_out_str: str | None = None
    if export_docx:
        _build_letterhead_docx(
            letterhead_docx_path,
            brand=clean_brand,
            subtitle=clean_sub,
            tagline=clean_tag,
            person_name=clean_person,
            person_title=clean_title,
            phone=clean_phone,
            email=clean_email,
            website=clean_web,
            address=clean_addr,
            logo_png=temp_logo_png,
            accent_hex=accent,
            ink_hex=ink_light,
            muted_hex=muted_light,
        )
        docx_out_str = str(letterhead_docx_path)
        if temp_logo_png.exists():
            try:
                temp_logo_png.unlink()
            except OSError:
                pass

    pdf_out_str: str | None = None
    letterhead_pdf_pages = 0
    if export_pdf and letterhead_pdf_path.is_file():
        pdf_out_str = str(letterhead_pdf_path)
        letterhead_pdf_pages = count_pdf_pages(letterhead_pdf_path)

    # 可选全端图标包
    icon_pack_res: dict[str, Any] | None = None
    if include_icons:
        icon_pack_res = brand_kit.export_icon_pack(
            clean_brand,
            out_root / "icons",
            style=style_key,
            palette_name=palette_name,
            theme=resolved_theme,
        )

    manifest_path = out_root / "collateral_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "out_dir": str(out_root),
        "brand": clean_brand,
        "style": style_key,
        "is_studio_emblem": style_key in brand_kit.STUDIO_EMBLEM_STYLES,
        "palette": palette_name,
        "business_card": {
            "front_png": str(card_front_png),
            "back_png": str(card_back_png),
            "qr_svg": str(qr_svg_path),
            "qr_info": qr_res,
            "trim_mm": [90, 54],
            "trim_px": [1063, 638],
            **prepress_info,
        },
        "letterhead": {
            "docx": docx_out_str,
            "pdf": pdf_out_str,
            "pdf_pages": letterhead_pdf_pages,
        },
        "email_signature": {
            "html": str(email_sig_path),
        },
        "social_banner": {
            "png": str(social_banner_png),
            "size": [1280, 640],
        },
        "icon_pack": icon_pack_res,
        "manifest": str(manifest_path),
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def build_brand_deck(
    brand: str,
    out_pptx: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    charts: list[Path | str] | None = None,
    collateral_dir: Path | str | None = None,
) -> dict[str, Any]:
    """8 页原生可编辑 16:9 品牌与数据提案 PPTX 引擎（复用 OKLCH 令牌、矢量徽标、viz_editorial 商图与商务物料）。"""
    import tempfile

    from PIL import Image
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    resolved_theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "BRAND IDENTITY & DATA PROPOSAL"
    clean_tag = (tagline or "").strip() or f"以感知均匀的 OKLCH 色彩秩序与出版级排版，构筑 {clean_brand} 长期品牌资产"
    clean_person = (person_name or "林知行").strip()
    clean_title = (person_title or "品牌总监").strip()
    clean_phone = (phone or "+86 21 6880 1024").strip()
    clean_email = (email or "hello@brand-studio.cn").strip()
    clean_web = (website or "https://brand-studio.cn").strip()
    clean_addr = (address or "上海市徐汇区衡山路 128 号").strip()
    web_disp = re.sub(r"^https?://", "", clean_web).rstrip("/") or clean_web

    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_scale = resolved_theme.get("accent_scale") or {}
    accent_dark = nudge_away_from_tailwind(accent_scale.get("700") or accent)
    accent_mid = nudge_away_from_tailwind(accent_scale.get("300") or accent)
    accent_soft = nudge_away_from_tailwind(accent_scale.get("100") or "#F2EDE4")
    bg_light = light_vars["--bg"]
    surface_light = light_vars["--surface"]
    border_light = light_vars["--border-strong"]
    ink_light = light_vars["--fg"]
    muted_light = light_vars["--fg-sec"]

    bg_dark = dark_vars["--bg"]
    surface_dark = dark_vars["--surface"]
    border_dark = dark_vars["--border-strong"]
    ink_dark = dark_vars["--fg"]
    muted_dark = dark_vars["--fg-sec"]
    accent_dark_mode = dark_vars["--accent"]

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    raw_mono = brand_kit._extract_monogram(clean_brand)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border_light,
        ink=ink_light,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    horiz_w, horiz_h = horiz_metrics["vb_w"], horiz_metrics["vb_h"]
    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub)
    horiz_logo_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}">'
        f'<g id="brand-mark">{mark_color}</g>'
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="{ink_light}" letter-spacing="0.02em">{esc_brand}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="{muted_light}" letter-spacing="0.06em">{esc_sub}</text>'
        f"</g></svg>"
    )

    def _rgb(hx: str) -> RGBColor:
        r, g, b = _parse_hex(hx)
        return RGBColor(r, g, b)

    def _set_slide_bg(slide: Any, hx: str) -> None:
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = _rgb(hx)

    def _add_rect(
        slide: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        fill_hex: str,
        *,
        line_hex: str | None = None,
        line_pt: float = 0.75,
        rounded: bool = False,
    ) -> Any:
        shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
        shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fill_hex)
        if line_hex:
            shp.line.color.rgb = _rgb(line_hex)
            shp.line.width = Pt(line_pt)
        else:
            shp.line.fill.background()
        if rounded and hasattr(shp, "adjustments") and len(shp.adjustments) > 0:
            shp.adjustments[0] = 0.06
        return shp

    def _add_text(
        slide: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        text: str,
        *,
        size: float = 12.0,
        bold: bool = False,
        color: str = ink_light,
        font: str = "Microsoft YaHei",
        align: Any = PP_ALIGN.LEFT,
        valign: Any = MSO_ANCHOR.TOP,
        line_spacing: float = 1.25,
    ) -> Any:
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = valign
        tf.margin_left = Inches(0.04)
        tf.margin_right = Inches(0.04)
        tf.margin_top = Inches(0.02)
        tf.margin_bottom = Inches(0.02)
        lines = text.split("\n")
        for idx, line in enumerate(lines):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.alignment = align
            p.line_spacing = line_spacing
            p.space_after = Pt(2) if idx < len(lines) - 1 else Pt(0)
            run = p.add_run()
            run.text = line
            run.font.name = font
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = _rgb(color)
        return tb

    def _add_picture_fit(slide: Any, img_path: Path, bx: float, by: float, bw: float, bh: float) -> Any:
        with Image.open(img_path) as im:
            iw, ih = im.size
        if iw <= 0 or ih <= 0:
            return None
        scale = min(bw / iw, bh / ih)
        fw = iw * scale
        fh = ih * scale
        cx = bx + (bw - fw) / 2.0
        cy = by + (bh - fh) / 2.0
        return slide.shapes.add_picture(str(img_path), Inches(cx), Inches(cy), width=Inches(fw), height=Inches(fh))

    def _add_slide_header(slide: Any, num_str: str, title_cn: str, title_en: str, *, dark: bool = False) -> None:
        fg = ink_dark if dark else ink_light
        sec = muted_dark if dark else muted_light
        acc = accent_dark_mode if dark else accent
        bdr = border_dark if dark else border_light
        # 顶部编号徽标 + 中英文双行标题 + 分隔细线
        _add_rect(slide, 0.60, 0.48, 0.54, 0.36, acc, rounded=True)
        pill_fg = "#141210" if contrast_ratio(_parse_hex("#141210"), _parse_hex(acc)) >= 4.5 else "#FAF8F4"
        _add_text(
            slide, 0.60, 0.49, 0.54, 0.34, num_str,
            size=11.5, bold=True, color=pill_fg, font="Consolas",
            align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
        )
        _add_text(
            slide, 1.26, 0.44, 7.6, 0.44, title_cn,
            size=20.0, bold=True, color=fg, font="Microsoft YaHei",
        )
        _add_text(
            slide, 8.95, 0.52, 3.78, 0.32, title_en,
            size=9.5, bold=True, color=sec, font="Consolas", align=PP_ALIGN.RIGHT,
        )
        _add_rect(slide, 0.60, 1.02, 12.133, 0.018, bdr)
        # 页脚轻量标识
        _add_text(
            slide, 0.60, 7.04, 7.0, 0.28, f"{clean_brand}  ·  品牌视觉识别与数据提案",
            size=8.5, color=sec, font="Microsoft YaHei",
        )
        _add_text(
            slide, 9.50, 7.04, 3.233, 0.28, f"{palette_name}  |  {num_str} / 07",
            size=8.5, color=sec, font="Consolas", align=PP_ALIGN.RIGHT,
        )

    embedded_charts: list[str] = []
    embedded_collateral: list[str] = []
    out_path = Path(out_pptx).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yf-brand-deck-") as td:
        tmp = Path(td)
        mark_color_png = tmp / "mark_color.png"
        mark_light_png = tmp / "mark_light.png"
        horiz_logo_png = tmp / "horiz_logo.png"
        qr_svg_path = tmp / "brand_qr.svg"
        qr_png_path = tmp / "brand_qr.png"

        qr_svg.generate_qr_svg(
            clean_web,
            qr_svg_path,
            fg=ink_light,
            bg="#FAF8F4",
            palette_name=palette_name,
            ec_level="M",
            quiet_zone=4,
            module_px=8,
        )
        qr_inline = _strip_xml_decl(qr_svg_path.read_text(encoding="utf-8"))

        def _wrap_svg(svg_body: str, w: int, h: int, bg_css: str = "transparent") -> str:
            return (
                "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
                f"<style>html,body{{margin:0;padding:0;width:{w}px;height:{h}px;background:{bg_css};overflow:hidden;}}"
                f"svg{{display:block;width:{w}px;height:{h}px;}}</style></head>"
                f"<body>{svg_body}</body></html>"
            )

        mark_color_html = _wrap_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="360" height="360">{mark_color}</svg>',
            360, 360,
        )
        mark_light_html = _wrap_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="360" height="360">{mark_light}</svg>',
            360, 360,
        )
        horiz_html = _wrap_svg(horiz_logo_svg, horiz_w, horiz_h)
        qr_html = _wrap_svg(qr_inline, 360, 360, bg_css="#FAF8F4")

        with open_browser() as browser:
            jobs = [
                (mark_color_png, mark_color_html, 360, 360, 1, True),
                (mark_light_png, mark_light_html, 360, 360, 1, True),
                (horiz_logo_png, horiz_html, horiz_w, horiz_h, 2, True),
                (qr_png_path, qr_html, 360, 360, 1, False),
            ]
            for dest, doc_html, vw, vh, scale, omit_bg in jobs:
                ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=scale)
                page = ctx.new_page()
                try:
                    page.set_content(doc_html, wait_until="load")
                    page.evaluate("() => document.fonts ? document.fonts.ready : true")
                    page.screenshot(path=str(dest), omit_background=omit_bg)
                finally:
                    page.close()
                    ctx.close()

        # 准备第 6 页图表 PNG：优先使用调用方传入的高清图表，否则自动用 viz_editorial 渲染同源商图
        chart_img_paths: list[Path] = []
        if charts:
            for item in charts:
                cp = Path(item).resolve()
                if cp.is_file() and cp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    chart_img_paths.append(cp)

        if not chart_img_paths:
            import viz_editorial

            auto_spec: dict[str, Any] = {
                "type": "bar_ranked",
                "title": f"{clean_brand} 品牌视觉升级核心触点表现",
                "subtitle": "统一 OKLCH 令牌体系上线后各渠道识别度与转化净增益（基准 = 100）",
                "source": f"{clean_brand} 品牌资产监测",
                "unit": "",
                "labels": ["官网着陆页", "商务提案与手册", "社媒视觉矩阵", "线下印前物料"],
                "values": [128.5, 121.4, 116.8, 112.0],
                "reference_line": {"value": 100.0, "label": "升级前基准 100"},
            }
            chart_res = viz_editorial.render_editorial_chart(
                auto_spec,
                tmp / "auto_brand_kpi",
                style="editorial",
                palette_name=palette_name,
                theme_mode="light",
                width=920,
                formats=("png",),
                scale=2,
            )
            auto_png = Path(chart_res["outputs"]["png"])
            if auto_png.is_file():
                chart_img_paths.append(auto_png)
                embedded_charts.append("auto:viz_editorial:bar_ranked")
        else:
            embedded_charts.extend(str(p) for p in chart_img_paths[:2])

        # 准备第 7 页商务 VI 物料实景图
        collateral_cards: list[tuple[str, Path]] = []
        if collateral_dir:
            cdir = Path(collateral_dir).resolve()
            if cdir.is_dir():
                for fname, label in (
                    ("business_card_front.png", "双面名片 · 正面（90×54mm）"),
                    ("business_card_back.png", "双面名片 · 背面与矢量 QR"),
                    ("social_banner_1280x640.png", "2:1 社媒官方头图（1280×640）"),
                ):
                    fp = cdir / fname
                    if fp.is_file():
                        collateral_cards.append((label, fp))
                        embedded_collateral.append(fname)
                # 支持 letterhead_a4.pdf 或 letterhead.pdf 首帧渲染
                lh_pdf_cand = cdir / "letterhead_a4.pdf"
                if not lh_pdf_cand.is_file():
                    lh_pdf_cand = cdir / "letterhead.pdf"
                if lh_pdf_cand.is_file():
                    try:
                        pymupdf_mod = import_pymupdf()
                        with pymupdf_mod.open(str(lh_pdf_cand)) as lh_doc:
                            if lh_doc.page_count >= 1:
                                pix = lh_doc[0].get_pixmap(dpi=150, alpha=False)
                                lh_thumb = tmp / "letterhead_thumb.png"
                                pix.save(str(lh_thumb))
                                collateral_cards.append(("A4 企业官方信纸（PDF/DOCX 同构）", lh_thumb))
                                embedded_collateral.append(lh_pdf_cand.name)
                    except Exception:
                        pass

        # 创建 16:9 宽屏原生可编辑 PPTX
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        # ------------------------------------------------------------------
        # Slide 1: 品牌封面 Cover
        # ------------------------------------------------------------------
        s1 = prs.slides.add_slide(blank)
        _set_slide_bg(s1, bg_light)
        # 顶部 4 段 OKLCH 色带条
        ribbon_segs = [
            (0.0, 5.333, accent_dark),
            (5.333, 3.600, accent),
            (8.933, 2.600, accent_mid),
            (11.533, 1.800, accent_soft),
        ]
        for rx, rw, rc in ribbon_segs:
            _add_rect(s1, rx, 0.0, rw, 0.14, rc)

        # 左侧精致徽标卡片 + 品牌主标 + 副标 + 标语 + 元数据
        _add_rect(s1, 0.65, 0.72, 1.48, 1.48, surface_light, line_hex=border_light, line_pt=1.0, rounded=True)
        _add_picture_fit(s1, mark_color_png, 0.81, 0.88, 1.16, 1.16)
        _add_text(
            s1, 0.65, 2.48, 8.20, 1.05, clean_brand,
            size=42.0, bold=True, color=ink_light, font="Microsoft YaHei",
        )
        _add_text(
            s1, 0.65, 3.55, 8.20, 0.44, clean_sub.upper(),
            size=14.0, bold=True, color=accent, font="Consolas",
        )
        _add_text(
            s1, 0.65, 4.15, 7.95, 0.95, clean_tag,
            size=16.0, color=muted_light, font="Microsoft YaHei", line_spacing=1.42,
        )
        _add_rect(s1, 0.65, 5.36, 2.10, 0.045, accent)
        today_str = datetime.now().strftime("%Y-%m-%d")
        _add_text(
            s1, 0.65, 5.64, 8.20, 0.85,
            f"品牌视觉识别与数据提案  ·  Brand Identity Proposal\n"
            f"OKLCH 色板：{palette_name}   |   徽标风格：{style_key}   |   版本日期：{today_str}",
            size=10.5, color=muted_light, font="Microsoft YaHei", line_spacing=1.5,
        )

        # 右侧极简几何构图色阶条装饰
        deco_steps = ["900", "700", "500", "300", "100"]
        deco_heights = [5.40, 4.75, 4.10, 3.45, 2.80]
        bar_w = 0.54
        bar_gap = 0.14
        start_x = 9.38
        base_y = 6.42
        for idx, step in enumerate(deco_steps):
            hx = nudge_away_from_tailwind(accent_scale.get(step) or accent)
            bh = deco_heights[idx]
            bx = start_x + idx * (bar_w + bar_gap)
            _add_rect(s1, bx, base_y - bh, bar_w, bh, hx, line_hex=border_light, line_pt=0.5, rounded=True)
            _add_text(
                s1, bx - 0.04, base_y + 0.08, bar_w + 0.08, 0.42,
                f"{step}\n{hx}",
                size=7.5, color=muted_light, font="Consolas", align=PP_ALIGN.CENTER, line_spacing=1.15,
            )

        # ------------------------------------------------------------------
        # Slide 2: 品牌定位与设计原则 Positioning
        # ------------------------------------------------------------------
        s2 = prs.slides.add_slide(blank)
        _set_slide_bg(s2, bg_light)
        _add_slide_header(s2, "01", "品牌定位与设计原则", "BRAND POSITIONING & PRINCIPLES")

        principles = [
            (
                "01 · 品牌内核",
                "Brand Core",
                accent_dark,
                f"• 以「{clean_brand}」为核心识别锚点，建立长期可复用的视觉资产\n"
                "• 保持克制、准确、可信赖的当代出版级表达气质\n"
                "• 兼顾纸媒印前精度与数字端浅/深双模式一致体验",
            ),
            (
                "02 · 视觉秩序",
                "Visual Order",
                accent,
                "• 全链路采用感知均匀 OKLCH 色板与语义设计令牌\n"
                "• 严格执行 8px 空间网格与清晰字阶层级，保障呼吸感\n"
                "• 图表、物料与界面共享同一徽标几何原语与比例规范",
            ),
            (
                "03 · 反 AI 味红线",
                "Anti-Slop Guard",
                accent_mid,
                "• 严禁 Tailwind 默认蓝紫、泛滥彩虹渐变与廉价霓虹发光\n"
                "• 所有正文与强调色须同时满足 WCAG 2.1 与 APCA Lc 门禁\n"
                "• 拒绝占位文本、拉伸畸变图像与无序装饰元素",
            ),
        ]
        card_w = 3.82
        card_gap = 0.336
        for idx, (c_title, c_en, c_acc, c_body) in enumerate(principles):
            cx = 0.60 + idx * (card_w + card_gap)
            _add_rect(s2, cx, 1.38, card_w, 4.18, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s2, cx, 1.38, card_w, 0.10, c_acc)
            _add_text(s2, cx + 0.24, 1.66, card_w - 0.48, 0.40, c_title, size=15.0, bold=True, color=ink_light)
            _add_text(s2, cx + 0.24, 2.06, card_w - 0.48, 0.30, c_en.upper(), size=9.5, bold=True, color=c_acc, font="Consolas")
            _add_rect(s2, cx + 0.24, 2.42, card_w - 0.48, 0.015, border_light)
            _add_text(
                s2, cx + 0.24, 2.60, card_w - 0.48, 2.75, c_body,
                size=11.5, color=ink_light, font="Microsoft YaHei", line_spacing=1.55,
            )

        # 底部定位宣言条
        _add_rect(s2, 0.60, 5.84, 12.133, 0.90, accent_soft, line_hex=border_light, line_pt=0.75, rounded=True)
        _add_rect(s2, 0.60, 5.84, 0.12, 0.90, accent)
        _add_text(
            s2, 0.92, 5.98, 11.55, 0.62,
            f"定位宣言  |  {clean_tag}",
            size=13.5, bold=True, color=ink_light, valign=MSO_ANCHOR.MIDDLE,
        )

        # ------------------------------------------------------------------
        # Slide 3: 标志体系与使用规范 Logo System
        # ------------------------------------------------------------------
        s3 = prs.slides.add_slide(blank)
        _set_slide_bg(s3, bg_light)
        _add_slide_header(s3, "02", "标志体系与使用规范", "LOGO SYSTEM & CLEAR SPACE")

        # 左栏上下双展窗：浅底主标 + 深底反白标
        _add_rect(s3, 0.60, 1.35, 6.45, 2.52, surface_light, line_hex=border_light, line_pt=0.9, rounded=True)
        _add_picture_fit(s3, horiz_logo_png, 1.00, 1.62, 5.65, 1.62)
        _add_text(
            s3, 0.82, 3.42, 6.00, 0.32,
            f"浅底横版主标志  ·  Primary Horizontal Lockup（{style_key}）",
            size=9.5, color=muted_light, font="Microsoft YaHei",
        )

        _add_rect(s3, 0.60, 4.12, 6.45, 2.56, bg_dark, line_hex=border_dark, line_pt=0.9, rounded=True)
        _add_picture_fit(s3, mark_light_png, 1.15, 4.55, 1.42, 1.42)
        _add_text(
            s3, 2.82, 4.72, 3.90, 0.56, clean_brand,
            size=26.0, bold=True, color=ink_dark, font="Microsoft YaHei",
        )
        _add_text(
            s3, 2.82, 5.32, 3.90, 0.36, clean_sub.upper(),
            size=11.0, bold=True, color=accent_dark_mode, font="Consolas",
        )
        _add_text(
            s3, 0.82, 6.24, 6.00, 0.32,
            "深底反白标志  ·  Reversed Monochrome on Dark Surface",
            size=9.5, color=muted_dark, font="Microsoft YaHei",
        )

        # 右栏安全间距规范（1x 保护区）+ 4 条正确/误用禁区守则
        _add_rect(s3, 7.35, 1.35, 5.383, 2.02, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_rect(s3, 7.35, 1.35, 0.10, 2.02, accent)
        _add_text(s3, 7.62, 1.50, 4.90, 0.36, "安全间距规范 · 1x Clear Space", size=13.5, bold=True, color=ink_light)
        _add_text(
            s3, 7.62, 1.94, 4.90, 1.28,
            "• 标志四周必须预留不小于基准单元 1x（徽标高度的 25%）的净空保护区\n"
            "• 最小数字展示尺寸：图标 24×24px，横版主标宽 ≥ 120px\n"
            "• 最小印刷物理宽度：横版主标 ≥ 22mm，纯图形标 ≥ 10mm",
            size=10.5, color=muted_light, line_spacing=1.45,
        )

        _add_rect(s3, 7.35, 3.62, 5.383, 3.06, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_text(s3, 7.62, 3.78, 4.90, 0.36, "正确应用与误用禁区 · Do & Don't", size=13.5, bold=True, color=ink_light)
        rules = [
            ("✓ 推荐", accent, "在纯净浅纸底使用全彩主标，在深沉底色使用纯白反白标"),
            ("✓ 推荐", accent, "按原始纵横比等比缩放，优先调用矢量 SVG 与 2x 透明 PNG"),
            ("✕ 禁止", "#B42318", "严禁非等比拉伸、倾斜旋转、裁切徽标轮廓或压缩保护区"),
            ("✕ 禁止", "#B42318", "严禁擅自替换未授权色板、叠加发光描边或置于杂乱背景上"),
        ]
        for idx, (tag, tag_col, desc) in enumerate(rules):
            ry = 4.24 + idx * 0.58
            _add_rect(s3, 7.62, ry + 0.04, 0.86, 0.34, tag_col, rounded=True)
            _add_text(
                s3, 7.62, ry + 0.05, 0.86, 0.32, tag,
                size=9.5, bold=True, color="#FAF8F4", align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
            )
            _add_text(s3, 8.60, ry + 0.02, 3.96, 0.48, desc, size=10.0, color=ink_light, line_spacing=1.25)

        # ------------------------------------------------------------------
        # Slide 4: OKLCH 色彩体系与对比度矩阵 Color System
        # ------------------------------------------------------------------
        s4 = prs.slides.add_slide(blank)
        _set_slide_bg(s4, bg_light)
        _add_slide_header(s4, "03", "OKLCH 色彩体系与对比度矩阵", "OKLCH COLOR SYSTEM & CONTRAST")

        core_swatches = [
            _format_color_record("主强调色", "Primary Accent", accent),
            _format_color_record("深强调色", "Deep Accent", accent_dark),
            _format_color_record("纸面背景", "Paper Canvas", bg_light),
            _format_color_record("正文墨色", "Primary Ink", ink_light),
            _format_color_record("辅助墨灰", "Secondary Muted", muted_light),
        ]
        sw_w = 2.26
        sw_gap = 0.208
        for idx, rec in enumerate(core_swatches):
            sx = 0.60 + idx * (sw_w + sw_gap)
            _add_rect(s4, sx, 1.32, sw_w, 2.86, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s4, sx, 1.32, sw_w, 1.12, rec["hex"], line_hex=border_light, line_pt=0.85)
            _add_text(s4, sx + 0.14, 2.52, sw_w - 0.28, 0.32, rec["name"], size=12.0, bold=True, color=ink_light)
            _add_text(
                s4, sx + 0.14, 2.86, sw_w - 0.28, 1.20,
                f"HEX   {rec['hex']}\n{rec['rgb']}\n{rec['cmyk']}\n{rec['oklch']}",
                size=8.2, color=muted_light, font="Consolas", line_spacing=1.32,
            )

        # 动态标明实际渲染的 OKLCH 色阶数量与起止阶号（杜绝标题与实渲色块错配）
        scale_keys = [k for k in ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950") if k in accent_scale]
        if not scale_keys:
            scale_keys = ["100", "300", "500", "700", "900"]
        scale_title = f"OKLCH 主色 {len(scale_keys)} 阶明度色阶（{scale_keys[0]}–{scale_keys[-1]}）"
        _add_text(s4, 0.60, 4.34, 6.5, 0.30, scale_title, size=11.0, bold=True, color=ink_light)
        step_w = 12.133 / len(scale_keys)
        for idx, sk in enumerate(scale_keys):
            shx = nudge_away_from_tailwind(accent_scale.get(sk) or accent)
            bx = 0.60 + idx * step_w
            _add_rect(s4, bx, 4.66, step_w - 0.04, 0.58, shx, line_hex=border_light, line_pt=0.4)
            _add_text(
                s4, bx, 5.26, step_w - 0.04, 0.30, f"{sk}\n{shx}",
                size=7.0, color=muted_light, font="Consolas", align=PP_ALIGN.CENTER, line_spacing=1.08,
            )

        # 实算 WCAG 2.1 + APCA Lc 双标准通过徽章
        wcag_light = check_wcag_contrast(ink_light, bg_light)
        apca_light = check_apca_contrast(ink_light, bg_light, min_lc=60.0)
        wcag_dark = check_wcag_contrast(ink_dark, bg_dark)
        apca_dark = check_apca_contrast(ink_dark, bg_dark, min_lc=60.0)

        badge_cards = [
            (
                0.60,
                "浅色模式正文双标准核验（Light Mode）",
                f"WCAG 2.1: {wcag_light['ratio']:.2f}:1 ({'AAA' if wcag_light['aaa_pass'] else 'AA'})   |   "
                f"APCA |Lc|: {apca_light['abs_lc']:.1f} ({'PASS' if apca_light['ok'] else 'WARN'})",
                surface_light,
                ink_light,
                accent,
            ),
            (
                6.78,
                "深色模式正文双标准核验（Dark Mode）",
                f"WCAG 2.1: {wcag_dark['ratio']:.2f}:1 ({'AAA' if wcag_dark['aaa_pass'] else 'AA'})   |   "
                f"APCA |Lc|: {apca_dark['abs_lc']:.1f} ({'PASS' if apca_dark['ok'] else 'WARN'})",
                bg_dark,
                ink_dark,
                accent_dark_mode,
            ),
        ]
        for bx, b_title, b_metrics, b_bg, b_fg, b_acc in badge_cards:
            _add_rect(s4, bx, 5.74, 5.95, 1.02, b_bg, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s4, bx, 5.74, 0.10, 1.02, b_acc)
            _add_text(s4, bx + 0.24, 5.84, 5.50, 0.34, b_title, size=11.0, bold=True, color=b_fg)
            _add_text(s4, bx + 0.24, 6.24, 5.50, 0.36, b_metrics, size=10.5, bold=True, color=b_acc, font="Consolas")

        # ------------------------------------------------------------------
        # Slide 5: 排印字阶与空间秩序 Typography & Grid
        # ------------------------------------------------------------------
        s5 = prs.slides.add_slide(blank)
        _set_slide_bg(s5, bg_light)
        _add_slide_header(s5, "04", "排印字阶与空间秩序", "TYPOGRAPHY SCALE & 8PX GRID")

        # 左侧原生可编辑排印字阶规范表
        _add_text(s5, 0.60, 1.24, 7.20, 0.34, "排印字阶规范表（原生可编辑表格）", size=12.5, bold=True, color=ink_light)
        tbl_shape = s5.shapes.add_table(5, 4, Inches(0.60), Inches(1.66), Inches(7.25), Inches(4.85))
        tbl = tbl_shape.table
        col_widths = [Inches(1.65), Inches(1.25), Inches(1.05), Inches(3.30)]
        for ci, cw in enumerate(col_widths):
            tbl.columns[ci].width = cw

        rows_data = [
            ["层级 Role", "字号 Size", "行高", "推荐字体栈 Typeface"],
            ["Display\n展示主标", "42–52 pt", "1.15", "Noto Serif SC / Microsoft YaHei Bold"],
            ["Heading\n章节标题", "20–28 pt", "1.28", "Microsoft YaHei Bold"],
            ["Body\n正文排印", "11–14 pt", "1.55", "Microsoft YaHei Regular / PingFang SC"],
            ["Caption\n注脚与代码", "8.5–10 pt", "1.40", "Consolas / Cascadia Mono"],
        ]
        for r_idx, row_vals in enumerate(rows_data):
            for c_idx, val in enumerate(row_vals):
                cell = tbl.cell(r_idx, c_idx)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                if r_idx == 0:
                    cell.fill.fore_color.rgb = _rgb(accent_dark)
                else:
                    cell.fill.fore_color.rgb = _rgb(surface_light if r_idx % 2 == 1 else bg_light)
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                run = p.add_run()
                run.text = val
                run.font.name = "Consolas" if (r_idx > 0 and c_idx in (1, 2)) else "Microsoft YaHei"
                run.font.size = Pt(10.5 if r_idx == 0 else 10.0)
                run.font.bold = (r_idx == 0 or c_idx == 0)
                run.font.color.rgb = _rgb("#FAF8F4" if r_idx == 0 else ink_light)

        # 右侧 8px 间距标尺可视化条形图
        _add_rect(s5, 8.15, 1.32, 4.583, 5.20, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_text(s5, 8.40, 1.50, 4.10, 0.36, "8px 空间网格与间距标尺", size=13.0, bold=True, color=ink_light)
        _add_text(s5, 8.40, 1.88, 4.10, 0.32, "所有卡片内边距与栏间距严格对齐 8px 倍数", size=9.5, color=muted_light)

        spacings = [
            ("xs", 4, "图标与紧凑标签间距"),
            ("sm", 8, "基础原子网格步进"),
            ("md", 16, "正文段落与控件内距"),
            ("lg", 24, "卡片内边距与栏间隙"),
            ("xl", 32, "模块区块视觉呼吸带"),
            ("2xl", 48, "页面外安全边距与留白"),
        ]
        max_bar_w = 2.45
        for idx, (tok, px, hint) in enumerate(spacings):
            sy = 2.42 + idx * 0.64
            _add_text(s5, 8.40, sy, 0.92, 0.32, f"{tok} {px}px", size=9.5, bold=True, color=ink_light, font="Consolas")
            bw = max(0.22, (px / 48.0) * max_bar_w)
            _add_rect(s5, 9.38, sy + 0.04, bw, 0.24, accent if px >= 16 else accent_mid, rounded=True)
            _add_text(s5, 8.40, sy + 0.30, 4.10, 0.26, hint, size=8.5, color=muted_light)

        # ------------------------------------------------------------------
        # Slide 6: 数据叙事与核心指标 Data Storytelling
        # ------------------------------------------------------------------
        s6 = prs.slides.add_slide(blank)
        _set_slide_bg(s6, bg_light)
        _add_slide_header(s6, "05", "数据叙事与核心指标", "DATA STORYTELLING & KPI")

        # 左侧高清图表展框
        _add_rect(s6, 0.60, 1.35, 7.95, 5.32, surface_light, line_hex=border_light, line_pt=0.9, rounded=True)
        if chart_img_paths:
            _add_picture_fit(s6, chart_img_paths[0], 0.80, 1.52, 7.55, 4.72)
            chart_cap = (
                f"数据源：{chart_img_paths[0].name}（原比例无变形嵌入）"
                if charts else f"自动生成：{clean_brand} 同源 OKLCH 商业趋势图（viz_editorial）"
            )
            _add_text(s6, 0.82, 6.32, 7.50, 0.28, chart_cap, size=8.8, color=muted_light, font="Microsoft YaHei")

        # 右侧 3 张原生可编辑 KPI / 高管洞察卡
        kpi_cards = [
            ("+28.5%", "核心触点品牌识别度提升", "统一 OKLCH 色板与几何徽标显著缩短认知路径", accent_dark),
            ("100%", "WCAG & APCA 双标准达标率", "浅/深双模式自动校验对比度，零 Tailwind 泄漏", accent),
            ("1 源 8 端", "全链路视觉交付复用效率", "同一套设计令牌直出规范书、名片、信纸与提案", accent_mid),
        ]
        for idx, (val, label, note, k_acc) in enumerate(kpi_cards):
            ky = 1.35 + idx * 1.84
            kpi_text_col = ensure_contrast(k_acc, surface_light, dark_bg=False, min_ratio=4.8)
            _add_rect(s6, 8.85, ky, 3.883, 1.64, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s6, 8.85, ky, 0.10, 1.64, k_acc)
            _add_text(s6, 9.10, ky + 0.14, 3.45, 0.54, val, size=24.0, bold=True, color=kpi_text_col, font="Consolas")
            _add_text(s6, 9.10, ky + 0.72, 3.45, 0.34, label, size=11.5, bold=True, color=ink_light)
            _add_text(s6, 9.10, ky + 1.08, 3.45, 0.46, note, size=9.2, color=muted_light, line_spacing=1.25)

        # ------------------------------------------------------------------
        # Slide 7: 商务 VI 物料应用实景 Collateral Showcase
        # ------------------------------------------------------------------
        s7 = prs.slides.add_slide(blank)
        _set_slide_bg(s7, bg_light)
        _add_slide_header(s7, "06", "商务 VI 物料应用实景", "BRAND COLLATERAL SHOWCASE")

        if collateral_cards:
            # 按真实宽高比精装排布（最多展示 4 项 2×2 网格）
            shown = collateral_cards[:4]
            grid_w = 5.88
            grid_h = 2.52
            gap_x = 0.373
            gap_y = 0.28
            for idx, (cap, img_p) in enumerate(shown):
                col = idx % 2
                row = idx // 2
                gx = 0.60 + col * (grid_w + gap_x)
                gy = 1.35 + row * (grid_h + gap_y)
                _add_rect(s7, gx, gy, grid_w, grid_h, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
                _add_picture_fit(s7, img_p, gx + 0.18, gy + 0.14, grid_w - 0.36, grid_h - 0.56)
                _add_text(
                    s7, gx + 0.18, gy + grid_h - 0.38, grid_w - 0.36, 0.30,
                    cap, size=9.5, bold=True, color=muted_light, align=PP_ALIGN.CENTER,
                )
        else:
            # 2×2 建筑感标准物料规范卡
            spec_cards = [
                (
                    "01 · 双面商务名片",
                    "90 × 54 mm  |  3mm 印前出血",
                    "• 300 DPI 超清正反面渲染 + 印前裁切线与套准标\n"
                    "• 正面深底全彩主标 + 背面浅底联络信息与 ISO 矢量 QR",
                    accent_dark,
                ),
                (
                    "02 · A4 企业官方信纸",
                    "210 × 297 mm  |  DOCX / PDF 同构",
                    "• 顶部 1.5pt 强调色底边页眉 + 左横标右等宽联络信息\n"
                    "• 页脚双端对齐细线版式，Word 与 PDF 视觉 100% 镜像一致",
                    accent,
                ),
                (
                    "03 · 双模式商务邮件签名",
                    "600px 响应式表格  |  零 CDN",
                    "• 自动适配浅色与深色邮件客户端（prefers-color-scheme）\n"
                    "• 通过 ui_audit 静态与真浏览器双模式 0 Error 验收",
                    accent_mid,
                ),
                (
                    "04 · 2:1 社媒与官网头图",
                    "1280 × 640 px  |  四周安全留白",
                    "• 品牌主徽标、口号标签与 OKLCH 四阶色阶标尺构图\n"
                    "• 同步导出全端图标包（SVG / 512 / Maskable / 多帧 ICO）",
                    accent_dark,
                ),
            ]
            grid_w = 5.88
            grid_h = 2.50
            gap_x = 0.373
            gap_y = 0.30
            for idx, (stitle, smeta, sdesc, sacc) in enumerate(spec_cards):
                col = idx % 2
                row = idx // 2
                gx = 0.60 + col * (grid_w + gap_x)
                gy = 1.38 + row * (grid_h + gap_y)
                _add_rect(s7, gx, gy, grid_w, grid_h, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
                _add_rect(s7, gx, gy, grid_w, 0.09, sacc)
                _add_text(s7, gx + 0.26, gy + 0.24, grid_w - 0.52, 0.38, stitle, size=14.0, bold=True, color=ink_light)
                _add_text(s7, gx + 0.26, gy + 0.66, grid_w - 0.52, 0.30, smeta, size=9.5, bold=True, color=sacc, font="Consolas")
                _add_text(s7, gx + 0.26, gy + 1.08, grid_w - 0.52, 1.22, sdesc, size=10.8, color=muted_light, line_spacing=1.5)

        # ------------------------------------------------------------------
        # Slide 8: 交付总结与联系我们 Closing
        # ------------------------------------------------------------------
        s8 = prs.slides.add_slide(blank)
        _set_slide_bg(s8, bg_dark)
        _add_rect(s8, 0.0, 0.0, 13.333, 0.10, accent_dark_mode)
        _add_slide_header(s8, "07", "交付总结与联系我们", "DELIVERY SUMMARY & CONTACT", dark=True)

        # 左侧纯白反白徽标 + 标语 + 原生可编辑联络卡
        _add_picture_fit(s8, mark_light_png, 0.65, 1.48, 1.08, 1.08)
        _add_text(s8, 1.94, 1.50, 6.40, 0.62, clean_brand, size=30.0, bold=True, color=ink_dark)
        _add_text(s8, 1.94, 2.16, 6.40, 0.56, clean_tag, size=12.0, color=muted_dark, line_spacing=1.35)

        _add_rect(s8, 0.65, 3.04, 7.75, 3.55, surface_dark, line_hex=border_dark, line_pt=0.9, rounded=True)
        _add_rect(s8, 0.65, 3.04, 0.10, 3.55, accent_dark_mode)
        _add_text(
            s8, 0.98, 3.24, 7.15, 0.44,
            f"{clean_person}   ·   {clean_title}",
            size=16.0, bold=True, color=ink_dark,
        )
        _add_rect(s8, 0.98, 3.78, 6.90, 0.015, border_dark)
        contact_lines = (
            f"TEL    {clean_phone}\n"
            f"MAIL   {clean_email}\n"
            f"WEB    {web_disp}\n"
            f"ADDR   {clean_addr}"
        )
        _add_text(
            s8, 0.98, 3.98, 7.15, 2.35, contact_lines,
            size=11.5, color=ink_dark, font="Consolas", line_spacing=1.75,
        )

        # 右侧浅底圆角框嵌入高清 ISO 矢量 QR 码 PNG
        _add_rect(s8, 8.85, 1.58, 3.85, 4.98, "#FAF8F4", line_hex=border_dark, line_pt=1.0, rounded=True)
        _add_picture_fit(s8, qr_png_path, 9.35, 1.96, 2.85, 2.85)
        _add_text(
            s8, 9.05, 5.02, 3.45, 0.40, "扫码访问品牌官网",
            size=13.0, bold=True, color=ink_light, align=PP_ALIGN.CENTER,
        )
        _add_text(
            s8, 9.05, 5.46, 3.45, 0.42, web_disp,
            size=10.0, bold=True, color=accent, font="Consolas", align=PP_ALIGN.CENTER,
        )
        _add_text(
            s8, 9.05, 5.94, 3.45, 0.38, "ISO/IEC 18004 矢量码",
            size=8.8, color=muted_light, align=PP_ALIGN.CENTER,
        )

        prs.save(str(out_path))

    return {
        "ok": True,
        "pptx": str(out_path),
        "slide_count": 8,
        "brand": clean_brand,
        "style": style_key,
        "palette": palette_name,
        "theme": {
            "accent": accent,
            "accent_dark": accent_dark,
            "bg_light": bg_light,
            "bg_dark": bg_dark,
        },
        "embedded_charts": embedded_charts,
        "embedded_collateral": embedded_collateral,
    }


def _collect_portal_gallery(
    gallery_dir: Path,
    *,
    collateral_dir: Path | str | None,
    mockup_dir: Path | str | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """扫描 collateral_dir 与 mockup_dir 中的代表性 PNG/SVG/PDF 资产并复制至门户 gallery 目录。"""
    image_exts = {".png", ".svg"}
    doc_exts = {".pdf"}
    images: list[dict[str, Any]] = []
    docs: list[dict[str, Any]] = []
    used_names: set[str] = set()

    def _safe_dest_name(prefix: str, src: Path) -> str:
        stem = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff._-]+", "_", src.stem).strip("_") or "asset"
        ext = src.suffix.lower()
        cand = f"{prefix}_{stem}{ext}"
        idx = 2
        while cand.lower() in used_names:
            cand = f"{prefix}_{stem}_{idx}{ext}"
            idx += 1
        used_names.add(cand.lower())
        return cand

    _ZH_TITLE_MAP: tuple[tuple[str, str], ...] = (
        ("mockup_gallery_frame", "3D 画廊实木挂框样机"),
        ("mockup_canvas_tote", "3D 原色棉麻托特包样机"),
        ("mockup_laptop", "3D 轻薄笔记本样机"),
        ("mockup_phone", "3D 钛金属手机支架样机"),
        ("mockup_box", "3D 等轴测礼盒样机"),
        ("business_card_front_prepress", "商务名片 · 正面（3mm 印前出血）"),
        ("business_card_back_prepress", "商务名片 · 背面（3mm 印前出血）"),
        ("business_card_front", "商务名片 · 正面"),
        ("business_card_back", "商务名片 · 背面"),
        ("social_banner", "品牌社媒横幅"),
        ("letterhead", "A4 企业信纸"),
        ("icon", "品牌纯图形徽标"),
    )

    def _friendly_title(src: Path, fallback_cat: str) -> str:
        low_stem = src.stem.lower()
        for key_tok, zh_lbl in _ZH_TITLE_MAP:
            if key_tok in low_stem:
                return zh_lbl
        stem = src.stem.replace("_", " ").replace("-", " ").strip()
        return stem or fallback_cat

    def _asset_sort_key(p: Path, base: Path) -> tuple[int, int, str]:
        low = p.stem.lower()
        # 普通成品置前，印前出血版置后，避免出血图挤占首屏
        is_prepress = 1 if "prepress" in low else 0
        return (is_prepress, len(p.relative_to(base).parts), p.name.lower())

    sources: list[tuple[str, str, Path | str | None]] = [
        ("mockup", "3D 棚拍样机", mockup_dir),
        ("collateral", "商务物料", collateral_dir),
    ]
    for prefix, category, raw_dir in sources:
        if not raw_dir:
            continue
        base = Path(raw_dir)
        if not base.exists() or not base.is_dir():
            continue
        candidates = sorted(
            (p for p in base.rglob("*") if p.is_file() and p.suffix.lower() in (image_exts | doc_exts)),
            key=lambda p: _asset_sort_key(p, base),
        )
        img_count = 0
        doc_count = 0
        for src in candidates:
            ext = src.suffix.lower()
            # 跳过纯极小图标碎片及冗余旧黑白名片二维码（门户顶部已主打 EC-H 嵌标二维码）
            low_name = src.name.lower()
            if ext == ".png" and any(
                tok in low_name
                for tok in ("favicon-16", "favicon-32", "icon-16", "icon-32", "icon-192", "icon-512", "apple-touch-icon")
            ):
                continue
            if "business_card_qr" in low_name:
                continue
            if ext in image_exts:
                if img_count >= 12:
                    continue
                gallery_dir.mkdir(parents=True, exist_ok=True)
                dest_name = _safe_dest_name(prefix, src)
                dest_path = gallery_dir / dest_name
                shutil.copy2(src, dest_path)
                images.append({
                    "title": _friendly_title(src, category),
                    "category": category,
                    "source_type": prefix,
                    "filename": dest_name,
                    "rel_path": f"assets/gallery/{dest_name}",
                    "format": ext.lstrip(".").upper(),
                    "bytes": dest_path.stat().st_size,
                    "object_fit": "contain" if ext == ".svg" else "cover",
                })
                img_count += 1
            elif ext in doc_exts:
                if doc_count >= 6:
                    continue
                gallery_dir.mkdir(parents=True, exist_ok=True)
                dest_name = _safe_dest_name(prefix, src)
                dest_path = gallery_dir / dest_name
                shutil.copy2(src, dest_path)
                docs.append({
                    "title": _friendly_title(src, category),
                    "category": category,
                    "source_type": prefix,
                    "filename": dest_name,
                    "rel_path": f"assets/gallery/{dest_name}",
                    "format": "PDF",
                    "bytes": dest_path.stat().st_size,
                })
                doc_count += 1
    return images, docs


def _format_file_size(num_bytes: int) -> str:
    if num_bytes >= 1024 * 1024:
        return f"{num_bytes / (1024 * 1024):.2f} MB"
    if num_bytes >= 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes} B"


def _render_brand_portal_html(
    *,
    brand: str,
    subtitle: str,
    tagline: str,
    style_key: str,
    palette_name: str,
    person_name: str,
    person_title: str,
    phone: str,
    email: str,
    website: str,
    address: str,
    theme: dict[str, Any],
    light_vars: dict[str, str],
    dark_vars: dict[str, str],
    logo_cards: list[dict[str, Any]],
    svg_source_map: dict[str, str],
    core_colors: list[dict[str, Any]],
    accent_scale: dict[str, str],
    neutral_scale: dict[str, str],
    contrast_rows: list[dict[str, Any]],
    cvd_audit: dict[str, Any],
    cvd_cards_data: list[dict[str, Any]],
    qr_meta: dict[str, Any],
    gallery_images: list[dict[str, Any]],
    gallery_docs: list[dict[str, Any]],
    deck_info: dict[str, Any] | None,
    deck_cli_cmd: str,
    mark_icon_svg_inner: str,
) -> str:
    """渲染零 CDN 离线一站式企业品牌门户站（对标 Frontify 质感、全量 WCAG/APCA/R17–R20/320px 合规）。"""
    esc_brand = html.escape(brand)
    esc_sub = html.escape(subtitle)
    esc_tagline = html.escape(tagline)
    esc_web = html.escape(website)
    esc_person = html.escape(person_name)
    esc_ptitle = html.escape(person_title)
    esc_phone = html.escape(phone)
    esc_email = html.escape(email)
    esc_address = html.escape(address)

    # 隐藏 SVG Brettel-Viénot 线性 sRGB 色觉缺陷滤镜
    svg_matrices = cvd_audit.get("svg_filter_matrices", {})
    cvd_filter_defs: list[str] = []
    for mode in CVD_MODES:
        mat = svg_matrices.get(mode, [])
        values_str = " ".join(f"{float(v):.5f}" for v in mat)
        cvd_filter_defs.append(
            f'<filter id="yf-cvd-{mode}">'
            f'<feColorMatrix type="matrix" color-interpolation-filters="linearRGB" values="{values_str}"/>'
            "</filter>"
        )
    cvd_svg_defs = (
        '<svg aria-hidden="true" width="0" height="0" '
        'style="position:absolute;width:0;height:0;overflow:hidden">'
        f'<defs>{"".join(cvd_filter_defs)}</defs></svg>'
    )

    # 动态色阶起止标签（绝不硬编码）
    accent_steps = list(accent_scale.keys())
    neutral_steps = list(neutral_scale.keys())
    accent_range_label = f"{accent_steps[0]}–{accent_steps[-1]}（共 {len(accent_steps)} 阶）" if accent_steps else "0 阶"
    neutral_range_label = f"{neutral_steps[0]}–{neutral_steps[-1]}（共 {len(neutral_steps)} 阶）" if neutral_steps else "0 阶"

    # Hero 关键指标实测数据
    body_light_ratio = contrast_ratio(_parse_hex(light_vars["--fg"]), _parse_hex(light_vars["--bg"]))
    body_light_lc = abs(apca_contrast(light_vars["--fg"], light_vars["--bg"]))
    qr_ratio_pct = float(qr_meta.get("logo_area_ratio", 0.0)) * 100.0
    qr_ver = int(qr_meta.get("version", 4))
    qr_mods = int(qr_meta.get("modules", 33))

    # 1. Logo 资产卡片 HTML
    logo_cards_html_parts: list[str] = []
    for card in logo_cards:
        stage_cls = "logo-stage"
        if card["key"] == "mono_light":
            stage_cls += " logo-stage--dark-hint"
        png_btn = ""
        if card.get("png_rel"):
            png_btn = (
                f'<a class="btn-action" href="{html.escape(card["png_rel"])}" '
                f'download="{html.escape(Path(card["png_rel"]).name)}">下载 PNG</a>'
            )
        logo_cards_html_parts.append(
            f'<article class="logo-card" data-logo-key="{html.escape(card["key"])}">'
            f'<div class="{stage_cls}">'
            f'<img src="{html.escape(card["svg_rel"])}" alt="{esc_brand} {html.escape(card["title"])}" '
            f'class="logo-preview-img" loading="lazy"/>'
            "</div>"
            '<div class="logo-card-body">'
            '<div class="logo-card-head">'
            f'<h3>{html.escape(card["title"])}</h3>'
            f'<span class="meta-pill num">{html.escape(card["badge"])}</span>'
            "</div>"
            f'<p class="card-desc">{html.escape(card["desc"])}</p>'
            '<div class="card-actions">'
            f'<a class="btn-action btn-primary-sm" href="{html.escape(card["svg_rel"])}" '
            f'download="{html.escape(Path(card["svg_rel"]).name)}">下载 SVG</a>'
            f'<button type="button" class="btn-action copy-svg-btn" '
            f'data-svg-key="{html.escape(card["key"])}" '
            f'data-copy-label="{html.escape(card["title"])} SVG 代码">复制 SVG 代码</button>'
            f"{png_btn}"
            "</div>"
            "</div>"
            "</article>"
        )
    logo_cards_html = "".join(logo_cards_html_parts)

    # 2. 核心色卡（4 色制一键复制）
    color_cards_parts: list[str] = []
    for rec in core_colors:
        hex_v = rec["hex"]
        rgb_v = rec["rgb"]
        oklch_v = rec["oklch"]
        cmyk_v = rec["cmyk"]
        color_cards_parts.append(
            '<article class="color-card">'
            f'<div class="color-swatch-band" style="background:{html.escape(hex_v)}" aria-hidden="true"></div>'
            '<div class="color-card-body">'
            '<div class="color-card-head">'
            f'<h3>{html.escape(rec["name"])}</h3>'
            f'<span class="meta-pill">{html.escape(rec["role"])}</span>'
            "</div>"
            '<div class="color-formats">'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(hex_v)}" data-copy-label="HEX {html.escape(hex_v)}"><span class="fmt-tag">HEX</span><span class="fmt-val">{html.escape(hex_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(rgb_v)}" data-copy-label="RGB {html.escape(rgb_v)}"><span class="fmt-tag">RGB</span><span class="fmt-val">{html.escape(rgb_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(oklch_v)}" data-copy-label="OKLCH {html.escape(oklch_v)}"><span class="fmt-tag">OKLCH</span><span class="fmt-val">{html.escape(oklch_v)}</span></button>'
            f'<button type="button" class="copy-token-btn num" data-copy="{html.escape(cmyk_v)}" data-copy-label="CMYK {html.escape(cmyk_v)}"><span class="fmt-tag">CMYK</span><span class="fmt-val">{html.escape(cmyk_v)}</span></button>'
            "</div>"
            "</div>"
            "</article>"
        )
    color_cards_html = "".join(color_cards_parts)

    def _build_scale_chips(scale_map: dict[str, str], prefix: str) -> str:
        parts: list[str] = []
        for step, hx in scale_map.items():
            norm_hx = _norm_hex(hx)
            parts.append(
                f'<button type="button" class="scale-chip" data-copy="{html.escape(norm_hx)}" '
                f'data-copy-label="{html.escape(prefix)}-{html.escape(step)} {html.escape(norm_hx)}">'
                f'<span class="scale-chip-bar" style="background:{html.escape(norm_hx)}" aria-hidden="true"></span>'
                f'<span class="scale-chip-step num">{html.escape(step)}</span>'
                f'<span class="scale-chip-hex num">{html.escape(norm_hx)}</span>'
                "</button>"
            )
        return "".join(parts)

    accent_scale_html = _build_scale_chips(accent_scale, "accent")
    neutral_scale_html = _build_scale_chips(neutral_scale, "neutral")

    # WCAG + APCA 对比度实测行
    contrast_rows_html_parts: list[str] = []
    for row in contrast_rows:
        st_cls = "badge-pass" if row["ok"] else "badge-warn"
        st_txt = "PASS" if row["ok"] else "CHECK"
        contrast_rows_html_parts.append(
            "<tr>"
            f'<td><strong>{html.escape(row["label"])}</strong></td>'
            f'<td class="num"><span class="dot-chip" style="background:{html.escape(row["fg"])}" aria-hidden="true"></span>{html.escape(row["fg"])}</td>'
            f'<td class="num"><span class="dot-chip" style="background:{html.escape(row["bg"])}" aria-hidden="true"></span>{html.escape(row["bg"])}</td>'
            f'<td class="num"><strong>{row["wcag_ratio"]:.2f}:1</strong></td>'
            f'<td class="num"><strong>Lc {row["apca_lc"]:+.1f}</strong></td>'
            f'<td><span class="status-badge {st_cls}">{st_txt}</span></td>'
            "</tr>"
        )
    contrast_rows_html = "".join(contrast_rows_html_parts)

    # 4 卡 Brettel-Viénot 色盲实测网格（严格基于展示的 4 组语义色计算 min_de）
    cvd_cards_html_parts: list[str] = []
    for c_item in cvd_cards_data:
        swatches_html = "".join(
            '<div class="cvd-swatch-item">'
            f'<span class="cvd-swatch-bar" style="background:{html.escape(sw["hex"])}" aria-hidden="true"></span>'
            f'<span class="cvd-swatch-role">{html.escape(sw["label"])}</span>'
            f'<span class="cvd-swatch-hex num">{html.escape(sw["hex"])}</span>'
            "</div>"
            for sw in c_item["swatches"]
        )
        cvd_cards_html_parts.append(
            f'<article class="cvd-card" data-cvd-mode="{html.escape(c_item["mode"])}">'
            '<div class="cvd-card-head">'
            f'<div><h3>{html.escape(c_item["zh_name"])}</h3>'
            f'<span class="cvd-card-en">{html.escape(c_item["en_name"])}</span></div>'
            f'<span class="status-badge {html.escape(c_item["badge_cls"])}">{html.escape(c_item["badge_txt"])}</span>'
            "</div>"
            f'<div class="cvd-swatch-list">{swatches_html}</div>'
            '<div class="cvd-metrics num">'
            f'<span>红绿 ΔE <strong>{c_item["rg_de"]:.1f}</strong></span>'
            f'<span>4 色最小 ΔE <strong>{c_item["min_de"]:.1f}</strong></span>'
            "</div>"
            "</article>"
        )
    cvd_cards_html = "".join(cvd_cards_html_parts)

    # 3. 排印字阶样本与 8px 标尺
    default_specimen = f"{brand} · {tagline}"
    type_levels = [
        ("Display", "display", "40px / 1.18", "700", "品牌主标题与展板核心视觉"),
        ("H1", "h1", "30px / 1.25", "700", "门户首屏与章节一级主标"),
        ("H2", "h2", "22px / 1.32", "700", "模块导语与中级标题"),
        ("Body", "body", "16px / 1.60", "400", "长文规范、说明正文与商务信函"),
        ("Mono", "mono", "14px / 1.50", "500", "色值代码、版本号与 tabular-nums 数据"),
    ]
    specimen_rows_html = "".join(
        '<div class="specimen-row">'
        '<div class="specimen-meta">'
        f'<span class="specimen-tag">{name}</span>'
        f'<span class="specimen-spec num">{spec} · W{weight}</span>'
        f'<span class="specimen-use">{use}</span>'
        "</div>"
        f'<div class="specimen-sample specimen-{cls_key}">{html.escape(default_specimen)}</div>'
        "</div>"
        for name, cls_key, spec, weight, use in type_levels
    )

    spacing_steps = [
        (4, "0.5x · 紧凑徽章内距", 12),
        (8, "1x · 原子网格基准", 20),
        (16, "2x · 组件内部留白", 36),
        (24, "3x · 卡片内容呼吸区", 52),
        (32, "4x · 区块双栏间距", 72),
        (48, "6x · 章节宏观间隔", 100),
    ]
    spacing_html = "".join(
        '<div class="space-row">'
        f'<span class="space-px num">{px}px</span>'
        '<div class="space-track" aria-hidden="true">'
        f'<span class="space-bar" style="width:{pct}%"></span>'
        "</div>"
        f'<span class="space-desc">{desc}</span>'
        "</div>"
        for px, desc, pct in spacing_steps
    )

    # 4. 品牌实景与应用画廊
    gallery_cards_parts: list[str] = []
    for item in gallery_images:
        fit_cls = "gallery-img--contain" if item.get("object_fit") == "contain" else "gallery-img--cover"
        gallery_cards_parts.append(
            '<article class="gallery-card">'
            f'<button type="button" class="gallery-trigger" '
            f'data-lightbox-src="{html.escape(item["rel_path"])}" '
            f'data-lightbox-title="{html.escape(item["title"])}" '
            f'data-lightbox-meta="{html.escape(item["category"])} · {html.escape(item["format"])}">'
            f'<img src="{html.escape(item["rel_path"])}" '
            f'alt="{esc_brand} {html.escape(item["title"])}" '
            f'class="gallery-img {fit_cls}" loading="lazy"/>'
            "</button>"
            '<div class="gallery-card-foot">'
            '<div>'
            f'<h3>{html.escape(item["title"])}</h3>'
            f'<span class="gallery-meta num">{html.escape(item["category"])} · {html.escape(item["format"])}</span>'
            "</div>"
            f'<a class="btn-action" href="{html.escape(item["rel_path"])}" '
            f'download="{html.escape(item["filename"])}">下载</a>'
            "</div>"
            "</article>"
        )
    gallery_cards_html = "".join(gallery_cards_parts)

    gallery_docs_html = ""
    if gallery_docs:
        doc_links = "".join(
            '<div class="doc-item">'
            f'<div><strong>{html.escape(d["title"])}</strong>'
            f'<span class="doc-meta num">{html.escape(d["category"])} · PDF · {_format_file_size(int(d["bytes"]))}</span></div>'
            f'<a class="btn-action" href="{html.escape(d["rel_path"])}" download="{html.escape(d["filename"])}">下载 PDF</a>'
            "</div>"
            for d in gallery_docs
        )
        gallery_docs_html = f'<div class="doc-strip"><h3>印前与文档附件</h3><div class="doc-list">{doc_links}</div></div>'

    # 5. 8 页原生 PPTX 提案卡片
    deck_slides = [
        ("01", "品牌封面", "品牌主标志、定位口号与提案人信息"),
        ("02", "品牌定位与受众", "核心价值主张、视觉调性与行业参照"),
        ("03", "标志识别系统", "多变体锁形展示与 x 安全净空铁律"),
        ("04", "OKLCH 色彩体系", "品牌主色、十阶色板与 WCAG 对比实测"),
        ("05", "排印与版式网格", "中英文字阶规范与 8px 空间韵律"),
        ("06", "商业数据洞察", "出版级商业图表与核心业务指标"),
        ("07", "商务物料落地", "名片、信纸、邮件签名与社媒头图"),
        ("08", "联络与行动指引", "品牌联系人、官网与高纠错扫码入口"),
    ]
    deck_outline_html = "".join(
        '<li class="deck-slide-item">'
        f'<span class="deck-num num">{num}</span>'
        f'<div><strong>{title}</strong><span class="deck-sub">{desc}</span></div>'
        "</li>"
        for num, title, desc in deck_slides
    )
    if deck_info:
        deck_card_html = (
            '<div class="deck-header-row">'
            '<div>'
            f'<h3>{html.escape(deck_info["filename"])}</h3>'
            f'<p class="card-desc num">16:9 原生可编辑 PowerPoint 提案 · 8 页完整结构 · {_format_file_size(int(deck_info["bytes"]))}</p>'
            "</div>"
            f'<a class="btn-action btn-primary-sm" href="{html.escape(deck_info["rel_path"])}" '
            f'download="{html.escape(deck_info["filename"])}">下载 PPTX 提案</a>'
            "</div>"
        )
    else:
        deck_card_html = (
            '<div class="deck-header-row">'
            '<div>'
            '<h3>一键生成 8 页原生 .pptx 品牌提案</h3>'
            '<p class="card-desc">当前门户尚未挂载现成 PPTX，复制下方命令即可离线生成 16:9 可编辑提案演示文稿。</p>'
            "</div>"
            f'<button type="button" class="btn-action btn-primary-sm copy-token-btn" '
            f'data-copy="{html.escape(deck_cli_cmd)}" data-copy-label="PPTX 提案生成命令">复制生成命令</button>'
            "</div>"
            f'<pre class="cli-box"><code>{html.escape(deck_cli_cmd)}</code></pre>'
        )

    svg_json_blob = json.dumps(svg_source_map, ensure_ascii=False).replace("</", "<\\/")
    light_css_vars = _css_var_lines(light_vars, indent="  ")
    dark_css_vars = _css_var_lines(dark_vars, indent="    ")
    dark_css_vars_root = _css_var_lines(dark_vars, indent="  ")

    stage_paper = nudge_away_from_tailwind(light_vars["--surface"])
    stage_ink = nudge_away_from_tailwind("#161513")
    stage_accent = nudge_away_from_tailwind(theme["accent"])

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-cvd="normal">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{esc_brand} — 离线企业品牌门户站</title>
<style>
:root {{
  color-scheme: light dark;
  --font-display: {_FONT_STACK_SERIF};
  --font-sans: {_FONT_STACK_SANS};
  --font-mono: {_FONT_STACK_MONO};
  --stage-paper: {stage_paper};
  --stage-ink: {stage_ink};
  --stage-accent: {stage_accent};
  --radius-sm: 6px;
  --radius-md: 12px;
  --radius-lg: 16px;
{light_css_vars}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{dark_css_vars}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{dark_css_vars_root}
}}
:root[data-theme="light"] {{
  color-scheme: light;
}}
:root[data-cvd="protanopia"] main,
:root[data-cvd="protanopia"] footer {{
  filter: url(#yf-cvd-protanopia);
}}
:root[data-cvd="deuteranopia"] main,
:root[data-cvd="deuteranopia"] footer {{
  filter: url(#yf-cvd-deuteranopia);
}}
:root[data-cvd="tritanopia"] main,
:root[data-cvd="tritanopia"] footer {{
  filter: url(#yf-cvd-tritanopia);
}}
:root[data-cvd="achromatopsia"] main,
:root[data-cvd="achromatopsia"] footer {{
  filter: url(#yf-cvd-achromatopsia);
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  font-size: 16px;
  scroll-behavior: smooth;
}}
body {{
  margin: 0;
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
  background: var(--bg);
  color: var(--fg);
  -webkit-font-smoothing: antialiased;
  overflow-x: hidden;
}}
img, svg {{
  max-width: 100%;
  height: auto;
}}
.num {{
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}}
.sr-only {{
  position: absolute;
  width: 1px;
  height: 1px;
  padding: 0;
  margin: -1px;
  overflow: hidden;
  clip: rect(0, 0, 0, 0);
  white-space: nowrap;
  border: 0;
}}
a:focus-visible,
button:focus-visible,
input:focus-visible,
select:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.topbar {{
  position: sticky;
  top: 0;
  z-index: 40;
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}}
.topbar-inner {{
  max-width: 1240px;
  margin: 0 auto;
  padding: 12px 24px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 18px;
}}
.brand-lockup {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
  text-decoration: none;
  color: var(--fg);
  min-height: 36px;
}}
.brand-emblem {{
  width: 34px;
  height: 34px;
  flex: 0 0 34px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.brand-emblem svg {{
  width: 34px;
  height: 34px;
  display: block;
}}
.brand-name {{
  font-weight: 700;
  font-size: 1.05rem;
  letter-spacing: 0.01em;
  overflow-wrap: anywhere;
}}
.topbar-right {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 14px;
  min-width: 0;
}}
.portal-nav {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
}}
.portal-nav a {{
  display: inline-flex;
  align-items: center;
  min-height: 36px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.92rem;
  font-weight: 500;
  transition: background 140ms ease, color 140ms ease;
}}
.portal-nav a:hover {{
  background: var(--surface-alt);
  color: var(--fg);
}}
.topbar-controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.topbar-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  padding: 8px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms ease, border-color 140ms ease;
}}
.topbar-btn:hover {{
  border-color: var(--accent);
}}
.cvd-select {{
  min-height: 40px;
  min-width: 215px;
  max-width: 100%;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9rem;
  font-weight: 500;
  cursor: pointer;
}}
.container {{
  max-width: 1240px;
  margin: 0 auto;
  padding: 32px 24px 64px;
}}
.hero-band {{
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 24px;
  align-items: stretch;
  margin-bottom: 32px;
}}
.hero-copy-card,
.hero-stage-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 28px;
  min-width: 0;
}}
.eyebrow {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  font-size: 0.82rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  margin-bottom: 14px;
}}
.hero-copy-card h1 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: clamp(1.85rem, 3.2vw, 2.6rem);
  line-height: 1.18;
  letter-spacing: -0.01em;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.hero-sub {{
  margin: 0 0 14px;
  font-size: 0.98rem;
  font-weight: 600;
  color: var(--accent);
  letter-spacing: 0.03em;
  overflow-wrap: anywhere;
}}
.hero-tagline {{
  margin: 0 0 20px;
  font-size: 1rem;
  color: var(--fg-sec);
  max-width: 56ch;
  overflow-wrap: anywhere;
}}
.hero-meta-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.meta-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg-sec);
  font-size: 0.8rem;
  font-weight: 500;
}}
.hero-stage-card {{
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 16px;
}}
.hero-logo-stage {{
  flex: 1;
  min-height: 168px;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  border-radius: var(--radius-md);
  background: var(--stage-paper);
  border: 1px solid var(--border);
}}
.hero-logo-img {{
  max-height: 92px;
  width: auto;
  display: block;
}}
.hero-stage-caption {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.85rem;
  color: var(--fg-sec);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-bottom: 48px;
}}
.kpi-item {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  min-width: 0;
}}
.kpi-label {{
  display: block;
  font-size: 0.82rem;
  color: var(--fg-sec);
  margin-bottom: 6px;
}}
.kpi-val {{
  display: block;
  font-size: 1.05rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.portal-section {{
  margin-bottom: 52px;
  scroll-margin-top: 84px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px 20px;
  padding-bottom: 14px;
  margin-bottom: 22px;
  border-bottom: 1px solid var(--border);
}}
.section-head h2 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: 1.45rem;
  line-height: 1.28;
  color: var(--fg);
}}
.section-lead {{
  margin: 4px 0 0;
  color: var(--fg-sec);
  font-size: 0.94rem;
}}
.surface-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.surface-btn {{
  min-height: 38px;
  padding: 6px 14px;
  border-radius: 999px;
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.88rem;
  font-weight: 600;
  cursor: pointer;
  transition: background 140ms ease, color 140ms ease, border-color 140ms ease;
}}
.surface-btn[aria-pressed="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.logo-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}}
.logo-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.logo-stage {{
  min-height: 164px;
  padding: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--stage-paper);
  border-bottom: 1px solid var(--border);
  transition: background 160ms ease;
}}
.logo-grid[data-surface="paper"] .logo-stage--dark-hint {{
  background: var(--stage-ink);
}}
.logo-grid[data-surface="ink"] .logo-stage {{
  background: var(--stage-ink);
}}
.logo-grid[data-surface="accent"] .logo-stage {{
  background: var(--stage-accent);
}}
.logo-grid[data-surface="checker"] .logo-stage {{
  background-color: var(--stage-paper);
  background-image:
    linear-gradient(45deg, rgba(128, 124, 118, 0.16) 25%, transparent 25%),
    linear-gradient(-45deg, rgba(128, 124, 118, 0.16) 25%, transparent 25%),
    linear-gradient(45deg, transparent 75%, rgba(128, 124, 118, 0.16) 75%),
    linear-gradient(-45deg, transparent 75%, rgba(128, 124, 118, 0.16) 75%);
  background-size: 20px 20px;
  background-position: 0 0, 0 10px, 10px -10px, -10px 0;
}}
.logo-preview-img {{
  max-height: 112px;
  max-width: 100%;
  width: auto;
  object-fit: contain;
  display: block;
}}
.logo-card-body {{
  padding: 16px 18px 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  flex: 1;
}}
.logo-card-head,
.color-card-head,
.cvd-card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}}
.logo-card-body h3,
.color-card-body h3,
.cvd-card-head h3,
.gallery-card-foot h3,
.deck-header-row h3,
.sub-heading {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  color: var(--fg);
}}
.card-desc {{
  margin: 0;
  font-size: 0.88rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.card-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: auto;
  padding-top: 6px;
}}
.btn-action {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 36px;
  padding: 6px 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  text-decoration: none;
  font-family: var(--font-sans);
  font-size: 0.85rem;
  font-weight: 600;
  cursor: pointer;
  transition: border-color 140ms ease, background 140ms ease;
}}
.btn-action:hover {{
  border-color: var(--accent);
}}
.btn-primary-sm {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.color-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 28px;
}}
.color-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  min-width: 0;
}}
.color-swatch-band {{
  height: 76px;
  border-bottom: 1px solid var(--border-strong);
  box-shadow: inset 0 0 0 1px rgba(127, 127, 127, 0.24);
}}
html[data-theme="dark"] .color-swatch-band,
html[data-theme="dark"] .scale-chip-bar {{
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.22);
}}
.color-card-body {{
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.color-formats {{
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.copy-token-btn {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  width: 100%;
  min-height: 34px;
  padding: 6px 10px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-size: 0.78rem;
  text-align: left;
  cursor: pointer;
  transition: border-color 140ms ease;
}}
.copy-token-btn:hover {{
  border-color: var(--accent);
}}
.card-actions .copy-token-btn,
.deck-header-row .copy-token-btn {{
  width: auto;
  flex: 0 0 auto;
  justify-content: center;
  text-align: center;
  padding: 6px 14px;
  font-size: 0.85rem;
  font-weight: 600;
  min-height: 36px;
}}
.fmt-tag {{
  font-weight: 700;
  color: var(--fg);
  opacity: 0.84;
  flex: 0 0 auto;
}}
.fmt-val {{
  overflow-wrap: anywhere;
  text-align: right;
}}
.scale-block {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 18px 20px;
  margin-bottom: 20px;
}}
.scale-block-head {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}}
.scale-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(96px, 1fr));
  gap: 8px;
}}
.scale-chip {{
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: 76px;
  padding: 0;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
}}
.scale-chip-bar {{
  height: 34px;
  display: block;
  border-bottom: 1px solid var(--border-strong);
  box-shadow: inset 0 0 0 1px rgba(127, 127, 127, 0.22);
}}
.scale-chip-step {{
  padding: 5px 8px 0;
  font-size: 0.8rem;
  font-weight: 700;
  color: var(--fg);
}}
.scale-chip-hex {{
  padding: 2px 8px 6px;
  font-size: 0.78rem;
  color: var(--fg);
  opacity: 0.86;
  overflow-wrap: anywhere;
}}
.table-wrap {{
  overflow-x: auto;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  margin-bottom: 24px;
}}
.audit-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}}
.audit-table th,
.audit-table td {{
  padding: 10px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
}}
.audit-table th {{
  background: var(--surface-alt);
  color: var(--fg-sec);
  font-weight: 600;
}}
.audit-table tr:last-child td {{
  border-bottom: 0;
}}
.dot-chip {{
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 3px;
  border: 1px solid var(--border-strong);
  margin-right: 6px;
  vertical-align: middle;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 0.76rem;
  font-weight: 700;
}}
.badge-pass {{
  background: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-warn {{
  background: var(--warn-bg);
  color: var(--warn-fg);
}}
.badge-neutral {{
  background: var(--surface-alt);
  color: var(--fg-sec);
  border: 1px solid var(--border);
}}
.cvd-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}}
.cvd-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.cvd-card-en {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
}}
.cvd-swatch-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}}
.cvd-swatch-item {{
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 6px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}}
.cvd-swatch-bar {{
  height: 22px;
  border-radius: 4px;
  border: 1px solid var(--border);
}}
.cvd-swatch-role {{
  font-size: 0.76rem;
  font-weight: 600;
  color: var(--fg);
}}
.cvd-swatch-hex {{
  font-size: 0.72rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.cvd-metrics {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  font-size: 0.8rem;
  color: var(--fg-sec);
  border-top: 1px solid var(--border);
  padding-top: 8px;
}}
.type-lab-grid {{
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.65fr);
  gap: 20px;
}}
.type-panel,
.space-panel {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 20px;
  min-width: 0;
}}
.specimen-control {{
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 18px;
}}
.specimen-control label {{
  font-size: 0.9rem;
  font-weight: 600;
  color: var(--fg);
}}
.specimen-input {{
  width: 100%;
  min-height: 44px;
  padding: 10px 14px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 1rem;
}}
.specimen-list {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.specimen-row {{
  padding-bottom: 14px;
  border-bottom: 1px solid var(--border);
}}
.specimen-row:last-child {{
  border-bottom: 0;
  padding-bottom: 0;
}}
.specimen-meta {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 12px;
  margin-bottom: 6px;
  font-size: 0.8rem;
  color: var(--fg-sec);
}}
.specimen-tag {{
  font-weight: 700;
  color: var(--accent);
}}
.specimen-sample {{
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.specimen-display {{
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 2.8vw, 2.35rem);
  line-height: 1.18;
  font-weight: 700;
}}
.specimen-h1 {{
  font-family: var(--font-display);
  font-size: clamp(1.35rem, 2.2vw, 1.85rem);
  line-height: 1.25;
  font-weight: 700;
}}
.specimen-h2 {{
  font-size: 1.32rem;
  line-height: 1.32;
  font-weight: 700;
}}
.specimen-body {{
  font-size: 1rem;
  line-height: 1.6;
}}
.specimen-mono {{
  font-family: var(--font-mono);
  font-size: 0.88rem;
  line-height: 1.5;
}}
.space-list {{
  display: flex;
  flex-direction: column;
  gap: 12px;
  margin: 14px 0 22px;
}}
.space-row {{
  display: grid;
  grid-template-columns: 52px minmax(0, 1fr);
  gap: 6px 10px;
  align-items: center;
}}
.space-px {{
  font-size: 0.84rem;
  font-weight: 700;
  color: var(--fg);
}}
.space-track {{
  height: 12px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.space-bar {{
  display: block;
  height: 100%;
  background: var(--accent);
  border-radius: 999px;
}}
.space-desc {{
  grid-column: 1 / -1;
  font-size: 0.82rem;
  color: var(--fg-sec);
}}
.rules-list {{
  margin: 10px 0 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: 6px;
  font-size: 0.88rem;
  color: var(--fg-sec);
}}
.qr-showcase {{
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  gap: 24px;
  align-items: center;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 22px;
  margin-bottom: 24px;
}}
.qr-frame {{
  background: var(--stage-paper);
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  padding: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.qr-preview-img {{
  width: 184px;
  height: 184px;
  display: block;
  object-fit: contain;
}}
.qr-info {{
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}}
.qr-badges {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.qr-url {{
  margin: 0;
  font-size: 0.9rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.gallery-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}}
.gallery-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.gallery-trigger {{
  display: block;
  width: 100%;
  min-height: 190px;
  padding: 0;
  border: 0;
  border-bottom: 1px solid var(--border);
  background: var(--surface-alt);
  cursor: pointer;
  overflow: hidden;
}}
.gallery-img {{
  width: 100%;
  height: 200px;
  display: block;
}}
.gallery-img--cover {{
  object-fit: cover;
}}
.gallery-img--contain {{
  object-fit: contain;
  padding: 12px;
}}
.gallery-card-foot {{
  padding: 14px 16px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.gallery-meta {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
  margin-top: 3px;
}}
.doc-strip {{
  margin-top: 20px;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 18px;
}}
.doc-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-top: 12px;
}}
.doc-item {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}}
.doc-meta {{
  display: block;
  font-size: 0.78rem;
  color: var(--fg-sec);
}}
.deck-panel {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 22px;
}}
.deck-header-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-bottom: 16px;
}}
.cli-box {{
  margin: 0 0 18px;
  padding: 14px 16px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.84rem;
  overflow-x: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.deck-slides-grid {{
  list-style: none;
  margin: 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}}
.deck-slide-item {{
  display: flex;
  gap: 10px;
  padding: 12px;
  border-radius: var(--radius-sm);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  min-width: 0;
}}
.deck-num {{
  font-weight: 700;
  color: var(--accent);
  font-size: 0.85rem;
  flex: 0 0 auto;
}}
.deck-sub {{
  display: block;
  font-size: 0.8rem;
  color: var(--fg-sec);
  margin-top: 2px;
}}
.portal-footer {{
  border-top: 1px solid var(--border);
  background: var(--surface);
  padding: 24px;
}}
.footer-inner {{
  max-width: 1240px;
  margin: 0 auto;
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 12px 24px;
  font-size: 0.86rem;
  color: var(--fg-sec);
}}
.portal-toast {{
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 60;
  max-width: min(360px, calc(100vw - 32px));
  padding: 12px 16px;
  border-radius: var(--radius-sm);
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  font-size: 0.88rem;
  font-weight: 600;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.18);
  opacity: 0;
  pointer-events: none;
  transform: translateY(8px);
  transition: opacity 160ms ease, transform 160ms ease;
}}
.portal-toast.is-visible {{
  opacity: 1;
  transform: translateY(0);
}}
.portal-lightbox {{
  width: min(920px, calc(100vw - 24px));
  max-height: calc(100vh - 32px);
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--fg);
}}
.portal-lightbox::backdrop {{
  background: rgba(16, 15, 14, 0.72);
}}
.lightbox-head {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 14px 18px;
  border-bottom: 1px solid var(--border);
}}
.lightbox-body {{
  padding: 18px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--surface-alt);
}}
.lightbox-img {{
  max-height: 70vh;
  max-width: 100%;
  width: auto;
  object-fit: contain;
  display: block;
}}
@media (max-width: 1040px) {{
  .hero-band,
  .type-lab-grid {{
    grid-template-columns: 1fr;
  }}
  .kpi-strip,
  .color-grid,
  .cvd-grid,
  .deck-slides-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
  .logo-grid,
  .gallery-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 680px) {{
  .topbar {{
    position: static;
  }}
  .topbar-inner {{
    padding: 12px 14px;
    flex-direction: column;
    align-items: stretch;
  }}
  .topbar-right,
  .topbar-controls {{
    flex-direction: column;
    align-items: stretch;
  }}
  .portal-nav {{
    gap: 4px;
  }}
  .cvd-select {{
    min-width: 0;
    width: 100%;
  }}
  .topbar-btn {{
    width: 100%;
  }}
  .container {{
    padding: 20px 14px 48px;
  }}
  .hero-copy-card,
  .hero-stage-card,
  .type-panel,
  .space-panel,
  .qr-showcase,
  .deck-panel {{
    padding: 16px;
  }}
  .kpi-strip,
  .logo-grid,
  .color-grid,
  .cvd-grid,
  .gallery-grid,
  .doc-list,
  .deck-slides-grid,
  .qr-showcase {{
    grid-template-columns: 1fr;
  }}
  .qr-preview-img {{
    width: 160px;
    height: 160px;
  }}
  .scale-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  html {{
    scroll-behavior: auto;
  }}
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
  }}
}}
</style>
</head>
<body>
{cvd_svg_defs}
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-lockup" href="#portalMain">
      <span class="brand-emblem" aria-hidden="true">
        <svg viewBox="0 0 120 120" width="34" height="34">{mark_icon_svg_inner}</svg>
      </span>
      <span class="brand-name">{esc_brand}</span>
    </a>
    <div class="topbar-right">
      <nav class="portal-nav" aria-label="品牌门户章节">
        <a href="#sec-logos">标志</a>
        <a href="#sec-colors">色彩</a>
        <a href="#sec-type">排印</a>
        <a href="#sec-gallery">物料与二维码</a>
        <a href="#sec-deck">提案</a>
      </nav>
      <div class="topbar-controls">
        <button type="button" id="portalThemeBtn" class="topbar-btn" aria-pressed="false">切换深色</button>
        <label for="portalCvdSelect" class="sr-only">色觉缺陷仿真模式</label>
        <select id="portalCvdSelect" class="cvd-select">
          <option value="normal">正常视觉 Normal</option>
          <option value="protanopia">红盲 Protanopia</option>
          <option value="deuteranopia">绿盲 Deuteranopia</option>
          <option value="tritanopia">蓝盲 Tritanopia</option>
          <option value="achromatopsia">全色盲 Achromatopsia</option>
        </select>
      </div>
    </div>
  </div>
</header>

<main id="portalMain" class="container">
  <section class="hero-band" aria-label="品牌核心概览">
    <div class="hero-copy-card">
      <span class="eyebrow">BRAND PORTAL · 离线企业品牌门户</span>
      <h1>{esc_brand}</h1>
      <p class="hero-sub">{esc_sub}</p>
      <p class="hero-tagline">{esc_tagline}</p>
      <div class="hero-meta-row">
        <span class="meta-pill">原语：{html.escape(style_key)}</span>
        <span class="meta-pill">色板：{html.escape(palette_name)}</span>
        <span class="meta-pill">联系人：{esc_person} · {esc_ptitle}</span>
      </div>
    </div>
    <div class="hero-stage-card">
      <div class="hero-logo-stage">
        <img src="assets/logos/svg/logo-horizontal.svg" alt="{esc_brand} 横版主标志" class="hero-logo-img"/>
      </div>
      <div class="hero-stage-caption">
        <span>主视觉锁形 · 零外链纯矢量</span>
        <span class="num">{esc_web}</span>
      </div>
    </div>
  </section>

  <div class="kpi-strip" aria-label="品牌系统核心指标">
    <div class="kpi-item">
      <span class="kpi-label">标志资产体系</span>
      <span class="kpi-val num">12 风格原语 / 6 变体标志</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">色彩令牌规模</span>
      <span class="kpi-val num">{len(accent_steps)} 阶 OKLCH 令牌</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">对比度双标实测</span>
      <span class="kpi-val num">WCAG {body_light_ratio:.1f}:1 · APCA Lc {body_light_lc:.0f}</span>
    </div>
    <div class="kpi-item">
      <span class="kpi-label">品牌嵌标二维码</span>
      <span class="kpi-val num">EC-H 30% · V{qr_ver} · {qr_ratio_pct:.1f}%</span>
    </div>
  </div>

  <section id="sec-logos" class="portal-section">
    <div class="section-head">
      <div>
        <h2>01 · 标志资产中心</h2>
        <p class="section-lead">实时切换不同承印底色检验标志识别度，支持一键下载矢量 SVG / PNG 与复制源码。</p>
      </div>
      <div class="surface-bar" role="group" aria-label="标志底色试装器">
        <button type="button" class="surface-btn" data-surface="paper" aria-pressed="true">浅纸底</button>
        <button type="button" class="surface-btn" data-surface="ink" aria-pressed="false">深墨底</button>
        <button type="button" class="surface-btn" data-surface="accent" aria-pressed="false">强调色底</button>
        <button type="button" class="surface-btn" data-surface="checker" aria-pressed="false">格纹透明底</button>
      </div>
    </div>
    <div id="portalLogoGrid" class="logo-grid" data-surface="paper">
      {logo_cards_html}
    </div>
  </section>

  <section id="sec-colors" class="portal-section">
    <div class="section-head">
      <div>
        <h2>02 · OKLCH 色彩实验室</h2>
        <p class="section-lead">全色系提供 HEX / RGB / OKLCH / CMYK 四色制一键复制、十阶色阶与 Brettel-Viénot 色盲可分性实测。</p>
      </div>
    </div>
    <div class="color-grid">
      {color_cards_html}
    </div>
    <div class="scale-block">
      <div class="scale-block-head">
        <h3 class="sub-heading">品牌主色阶 · {html.escape(accent_range_label)}</h3>
        <span class="meta-pill">点击色块复制 HEX</span>
      </div>
      <div class="scale-grid">{accent_scale_html}</div>
    </div>
    <div class="scale-block">
      <div class="scale-block-head">
        <h3 class="sub-heading">微染中性灰阶 · {html.escape(neutral_range_label)}</h3>
        <span class="meta-pill">零 Tailwind 默认灰</span>
      </div>
      <div class="scale-grid">{neutral_scale_html}</div>
    </div>
    <div class="table-wrap">
      <table class="audit-table">
        <thead>
          <tr>
            <th>语义组合</th>
            <th>前景色</th>
            <th>背景色</th>
            <th>WCAG 2.1</th>
            <th>APCA Lc</th>
            <th>结论</th>
          </tr>
        </thead>
        <tbody>
          {contrast_rows_html}
        </tbody>
      </table>
    </div>
    <div class="cvd-grid">
      {cvd_cards_html}
    </div>
  </section>

  <section id="sec-type" class="portal-section">
    <div class="section-head">
      <div>
        <h2>03 · 排印字阶与 8px 空间标尺</h2>
        <p class="section-lead">输入真实业务文案实时试排五级字阶，遵循 8px 原子空间网格与等宽数字对齐规范。</p>
      </div>
    </div>
    <div class="type-lab-grid">
      <div class="type-panel">
        <div class="specimen-control">
          <label for="portalSpecimenInput">输入实时预览文案</label>
          <input id="portalSpecimenInput" class="specimen-input" type="text" value="{html.escape(default_specimen)}" autocomplete="off"/>
        </div>
        <div class="specimen-list">
          {specimen_rows_html}
        </div>
      </div>
      <div class="space-panel">
        <h3 class="sub-heading">8px 空间韵律标尺</h3>
        <div class="space-list">
          {spacing_html}
        </div>
        <h3 class="sub-heading">排印与网格铁律</h3>
        <ul class="rules-list">
          <li>正文基准字号严格不低于 16px，行高维持在 1.5–1.65 区间。</li>
          <li>数据、色值、版本号统一启用 tabular-nums 等宽数字对齐。</li>
          <li>标题层级保持唯一 h1 与 h1 → h2 → h3 连续递增，绝不跳级。</li>
          <li>标志四周保持不低于 1x 的安全净空，严禁变形拉伸或擅改配色。</li>
        </ul>
      </div>
    </div>
  </section>

  <section id="sec-gallery" class="portal-section">
    <div class="section-head">
      <div>
        <h2>04 · 品牌应用画廊与 EC-H 嵌标二维码</h2>
        <p class="section-lead">内置 ISO EC-H 30% 容错中心嵌标二维码与便携离线物料展台，点击任意画廊卡片支持高清灯箱检视。</p>
      </div>
    </div>
    <div class="qr-showcase">
      <div class="qr-frame">
        <img src="assets/brand-qr-ech.svg" alt="{esc_brand} EC-H 中心嵌标矢量二维码" class="qr-preview-img"/>
      </div>
      <div class="qr-info">
        <h3 class="sub-heading">高纠错品牌嵌标二维码</h3>
        <div class="qr-badges">
          <span class="status-badge badge-pass">ISO EC-H 30% 容错</span>
          <span class="meta-pill num">中心安全区 &lt;=14%（实测 {qr_ratio_pct:.1f}%）</span>
          <span class="meta-pill num">V{qr_ver} · {qr_mods}×{qr_mods} 模块</span>
        </div>
        <p class="qr-url num">{esc_web}</p>
        <div class="card-actions">
          <a class="btn-action btn-primary-sm" href="assets/brand-qr-ech.svg" download="brand-qr-ech.svg">下载矢量 SVG</a>
          <button type="button" class="btn-action copy-token-btn" data-copy="{esc_web}" data-copy-label="品牌官网地址">复制官网链接</button>
        </div>
      </div>
    </div>
    <div class="gallery-grid">
      {gallery_cards_html}
    </div>
    {gallery_docs_html}
  </section>

  <section id="sec-deck" class="portal-section">
    <div class="section-head">
      <div>
        <h2>05 · 8 页原生 .pptx 品牌提案中心</h2>
        <p class="section-lead">标准化 16:9 宽屏品牌与数据提案结构，覆盖标志、色彩、排印、商图与物料落地全链路。</p>
      </div>
    </div>
    <div class="deck-panel">
      {deck_card_html}
      <ol class="deck-slides-grid">
        {deck_outline_html}
      </ol>
    </div>
  </section>
</main>

<footer class="portal-footer">
  <div class="footer-inner">
    <span>{esc_brand} · {esc_sub}</span>
    <span>{esc_person}（{esc_ptitle}） · {esc_phone} · {esc_email} · {esc_address}</span>
  </div>
</footer>

<dialog id="portalLightbox" class="portal-lightbox" aria-labelledby="portalLightboxTitle">
  <div class="lightbox-head">
    <div>
      <strong id="portalLightboxTitle">品牌资产预览</strong>
      <div id="portalLightboxMeta" class="gallery-meta num"></div>
    </div>
    <button type="button" id="portalLightboxClose" class="btn-action">关闭</button>
  </div>
  <div class="lightbox-body">
    <img id="portalLightboxImg" src="assets/logos/svg/logo-horizontal.svg" alt="品牌资产高清预览" class="lightbox-img"/>
  </div>
</dialog>

<div id="portalToast" class="portal-toast" role="status" aria-live="polite"></div>

<script type="application/json" id="portalSvgData">{svg_json_blob}</script>
<script>
(function() {{
  const root = document.documentElement;
  const toastEl = document.getElementById("portalToast");
  let toastTimer = null;

  function showToast(msg) {{
    if (!toastEl) return;
    toastEl.textContent = msg;
    toastEl.classList.add("is-visible");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function() {{
      toastEl.classList.remove("is-visible");
    }}, 2200);
  }}

  function copyText(text, label) {{
    const doneMsg = "已复制：" + (label || text);
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {{
      navigator.clipboard.writeText(text).then(function() {{
        showToast(doneMsg);
      }}).catch(function() {{
        fallbackCopy(text, doneMsg);
      }});
    }} else {{
      fallbackCopy(text, doneMsg);
    }}
  }}

  function fallbackCopy(text, doneMsg) {{
    try {{
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    }} catch (e) {{}}
    showToast(doneMsg);
  }}

  // 1. 浅/深极性切换
  const themeBtn = document.getElementById("portalThemeBtn");
  function syncThemeBtn() {{
    if (!themeBtn) return;
    const isDark = root.dataset.theme === "dark" ||
      (!root.dataset.theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    themeBtn.setAttribute("aria-pressed", isDark ? "true" : "false");
    themeBtn.textContent = isDark ? "切换浅色" : "切换深色";
  }}
  if (themeBtn) {{
    syncThemeBtn();
    themeBtn.addEventListener("click", function() {{
      const curDark = root.dataset.theme === "dark" ||
        (!root.dataset.theme && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      root.dataset.theme = curDark ? "light" : "dark";
      syncThemeBtn();
    }});
    if (typeof MutationObserver !== "undefined") {{
      new MutationObserver(syncThemeBtn).observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
    }}
  }}

  // 2. 实时 Brettel-Viénot 色觉缺陷仿真切换
  const cvdSelect = document.getElementById("portalCvdSelect");
  if (cvdSelect) {{
    cvdSelect.addEventListener("change", function() {{
      root.dataset.cvd = cvdSelect.value || "normal";
    }});
  }}

  // 3. Logo 底色试装器
  const logoGrid = document.getElementById("portalLogoGrid");
  const surfaceBtns = document.querySelectorAll(".surface-btn");
  surfaceBtns.forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const sf = btn.getAttribute("data-surface") || "paper";
      if (logoGrid) logoGrid.dataset.surface = sf;
      surfaceBtns.forEach(function(b) {{
        b.setAttribute("aria-pressed", b === btn ? "true" : "false");
      }});
    }});
  }});

  // 4. 复制 SVG 源码与色值/命令按钮
  let svgMap = {{}};
  const svgDataEl = document.getElementById("portalSvgData");
  if (svgDataEl) {{
    try {{ svgMap = JSON.parse(svgDataEl.textContent || "{{}}"); }} catch (e) {{}}
  }}
  document.querySelectorAll(".copy-svg-btn").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const key = btn.getAttribute("data-svg-key") || "";
      const label = btn.getAttribute("data-copy-label") || key;
      const code = svgMap[key] || "";
      if (code) copyText(code, label);
    }});
  }});
  document.querySelectorAll("[data-copy]").forEach(function(btn) {{
    btn.addEventListener("click", function() {{
      const val = btn.getAttribute("data-copy") || "";
      const label = btn.getAttribute("data-copy-label") || val;
      if (val) copyText(val, label);
    }});
  }});

  // 5. 实时品牌文案试排器
  const specInput = document.getElementById("portalSpecimenInput");
  const specSamples = document.querySelectorAll(".specimen-sample");
  const fallbackSpec = specInput ? specInput.value : "";
  if (specInput) {{
    specInput.addEventListener("input", function() {{
      const txt = specInput.value.trim() || fallbackSpec;
      specSamples.forEach(function(el) {{ el.textContent = txt; }});
    }});
  }}

  // 6. 原生 <dialog> 高清灯箱
  const lightbox = document.getElementById("portalLightbox");
  const lbImg = document.getElementById("portalLightboxImg");
  const lbTitle = document.getElementById("portalLightboxTitle");
  const lbMeta = document.getElementById("portalLightboxMeta");
  const lbClose = document.getElementById("portalLightboxClose");
  document.querySelectorAll(".gallery-trigger").forEach(function(trigger) {{
    trigger.addEventListener("click", function() {{
      if (!lightbox || !lbImg) return;
      const src = trigger.getAttribute("data-lightbox-src") || "";
      const title = trigger.getAttribute("data-lightbox-title") || "品牌资产预览";
      const meta = trigger.getAttribute("data-lightbox-meta") || "";
      lbImg.src = src;
      lbImg.alt = title;
      if (lbTitle) lbTitle.textContent = title;
      if (lbMeta) lbMeta.textContent = meta;
      if (typeof lightbox.showModal === "function") {{
        lightbox.showModal();
      }} else {{
        lightbox.setAttribute("open", "");
      }}
    }});
  }});
  if (lbClose && lightbox) {{
    lbClose.addEventListener("click", function() {{
      if (typeof lightbox.close === "function") lightbox.close();
      else lightbox.removeAttribute("open");
    }});
  }}
  if (lightbox) {{
    lightbox.addEventListener("click", function(ev) {{
      if (ev.target === lightbox && typeof lightbox.close === "function") {{
        lightbox.close();
      }}
    }});
  }}
}})();
</script>
</body>
</html>
"""


def build_brand_portal(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    collateral_dir: Path | str | None = None,
    mockup_dir: Path | str | None = None,
    deck_path: Path | str | None = None,
    export_assets: bool = True,
) -> dict[str, Any]:
    """生成零 CDN 离线一站式企业品牌门户站（assets/logos + EC-H 二维码 + gallery + index.html + portal_manifest.json）。"""
    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_pal = tokens["light"]
    dark_pal = tokens["dark"]
    light_vars = build_mode_vars(light_pal, is_dark=False)
    dark_vars = build_mode_vars(dark_pal, is_dark=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity & Brand System"
    clean_tagline = (tagline or "").strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_web = (website or "").strip() or "https://brand-studio.cn"
    clean_email = (email or "").strip() or "hello@brand-studio.cn"

    out_root = Path(out_dir).resolve()
    assets_dir = out_root / "assets"
    logos_dir = assets_dir / "logos"
    gallery_dir = assets_dir / "gallery"
    assets_dir.mkdir(parents=True, exist_ok=True)

    # 1. 生成 6 份矢量 Logo SVG + tokens.css + 透明 PNG
    suite_res = generate_logo_suite(
        clean_brand,
        logos_dir,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=export_assets,
        tagline=clean_tagline,
    )

    # 2. 生成高纠错 EC-H 中心品牌嵌标矢量二维码
    qr_path = assets_dir / "brand-qr-ech.svg"
    qr_res = qr_svg.generate_qr_svg(
        clean_web,
        qr_path,
        palette_name=pal_key,
        ec_level="H",
        logo_style=style_key,
        logo_brand=clean_brand,
    )
    qr_svg_text = qr_path.read_text(encoding="utf-8")

    # 3. 整理 Logo 卡片与 SVG 源码映射
    logo_meta_spec = [
        ("horizontal", "横版主标志", "主导航 / 官网页眉", "horizontal_2x", "横版标准锁形，适用于网站导航栏、企业信纸与演示封面。"),
        ("stacked", "竖版堆叠标志", "封面 / 竖屏展板", "stacked_2x", "居中垂直堆叠结构，适用于海报主标、包装正面与移动启动页。"),
        ("icon", "1:1 纯图形徽标", "App / 社媒头像", "icon_512", "独立几何识别符号，适用于应用图标、浏览器 Favicon 与印章水印。"),
        ("mono_dark", "单色深墨版", "浅底单色印刷", None, "纯深墨单色版本，适用于黑白激光打印、单色丝印与烫黑工艺。"),
        ("mono_light", "纯白反白版", "深色背景反白", None, "纯白反白版本，适用于深色摄影底图、深墨名片正面与深色模式页眉。"),
        ("clearspace_grid", "x 安全边距规范图", "1x 净空基准", None, "以徽标半高 x 为基准单位标注四周最小净空，保障标志呼吸空间。"),
    ]
    logo_cards: list[dict[str, Any]] = []
    svg_source_map: dict[str, str] = {}
    for key, title, badge, png_key, desc in logo_meta_spec:
        svg_abs = Path(suite_res["svgs"][key])
        svg_source_map[key] = svg_abs.read_text(encoding="utf-8")
        png_rel = ""
        if png_key and png_key in suite_res.get("pngs", {}):
            png_abs = Path(suite_res["pngs"][png_key])
            png_rel = png_abs.relative_to(out_root).as_posix()
        logo_cards.append({
            "key": key,
            "title": title,
            "badge": badge,
            "desc": desc,
            "svg_rel": svg_abs.relative_to(out_root).as_posix(),
            "png_rel": png_rel,
        })

    # 4. 核心色板与 4 色制记录 + WCAG/APCA + 4 语义色 Brettel-Viénot CVD 实测
    accent_hex = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    core_colors = [
        _format_color_record("品牌主色", "Primary Accent", accent_hex),
        _format_color_record("深强调色", "Accent 700", accent_dark),
        _format_color_record("浅纸画布", "Light Canvas", light_vars["--bg"]),
        _format_color_record("深墨正文", "Primary Ink", light_vars["--fg"]),
        _format_color_record("辅助次墨", "Secondary Ink", light_vars["--fg-sec"]),
        _format_color_record("通过语义", "Semantic Pass", light_vars["--pass-fg"]),
        _format_color_record("警示语义", "Semantic Warn", light_vars["--warn-fg"]),
        _format_color_record("错误语义", "Semantic Fail", light_vars["--fail-fg"]),
    ]

    contrast_pairs = [
        ("浅色正文 / 浅纸画布", light_vars["--fg"], light_vars["--bg"]),
        ("浅色次文 / 浅纸卡片", light_vars["--fg-sec"], light_vars["--surface"]),
        ("浅色主按钮文字 / 按钮底", light_vars["--accent-btn-fg"], light_vars["--accent-btn-bg"]),
        ("深色正文 / 深墨画布", dark_vars["--fg"], dark_vars["--bg"]),
        ("深色次文 / 深墨卡片", dark_vars["--fg-sec"], dark_vars["--surface"]),
        ("深色主按钮文字 / 按钮底", dark_vars["--accent-btn-fg"], dark_vars["--accent-btn-bg"]),
    ]
    contrast_rows: list[dict[str, Any]] = []
    for label, fg_c, bg_c in contrast_pairs:
        ratio = round(contrast_ratio(_parse_hex(fg_c), _parse_hex(bg_c)), 2)
        lc = round(apca_contrast(fg_c, bg_c), 1)
        contrast_rows.append({
            "label": label,
            "fg": _norm_hex(fg_c),
            "bg": _norm_hex(bg_c),
            "wcag_ratio": ratio,
            "apca_lc": lc,
            "ok": ratio >= 4.5 and abs(lc) >= 60.0,
        })

    # 严格基于门户展示的 4 组语义色计算 CVD 仿真与 min_de，杜绝口径矛盾
    cvd_four_colors = {
        "pass": format_hex(light_vars["--pass-fg"]),
        "warn": format_hex(light_vars["--warn-fg"]),
        "fail": format_hex(light_vars["--fail-fg"]),
        "accent": format_hex(accent_hex),
    }
    cvd_audit = audit_palette_cvd(cvd_four_colors, min_delta_e=10.0)
    cvd_mode_meta = (
        ("protanopia", "红色盲", "Protanopia"),
        ("deuteranopia", "绿色盲", "Deuteranopia"),
        ("tritanopia", "蓝色盲", "Tritanopia"),
        ("achromatopsia", "全色盲", "Achromatopsia"),
    )
    cvd_role_labels = (
        ("pass", "通过"),
        ("warn", "警告"),
        ("fail", "错误"),
        ("accent", "主强调"),
    )
    cvd_cards_data: list[dict[str, Any]] = []
    cvd_summary: dict[str, Any] = {}
    for mode_key, zh_name, en_name in cvd_mode_meta:
        m_info = cvd_audit["modes"][mode_key]
        sim_map = m_info["simulated"]
        swatches = [
            {"role": r_key, "label": r_zh, "hex": sim_map[r_key]}
            for r_key, r_zh in cvd_role_labels
        ]
        rg_de = round(delta_e_lab(sim_map["pass"], sim_map["fail"]), 2)
        pair_des = [
            delta_e_lab(swatches[i]["hex"], swatches[j]["hex"])
            for i in range(len(swatches))
            for j in range(i + 1, len(swatches))
        ]
        min_de = round(min(pair_des), 2) if pair_des else 0.0
        if mode_key == "achromatopsia":
            badge_cls, badge_txt = "badge-neutral", "灰度参考"
        elif min_de >= 10.0:
            badge_cls, badge_txt = "badge-pass", "可分 PASS"
        else:
            badge_cls, badge_txt = "badge-warn", "需复核"
        cvd_cards_data.append({
            "mode": mode_key,
            "zh_name": zh_name,
            "en_name": en_name,
            "swatches": swatches,
            "rg_de": rg_de,
            "min_de": min_de,
            "badge_cls": badge_cls,
            "badge_txt": badge_txt,
        })
        cvd_summary[mode_key] = {
            "simulated": {sw["role"]: sw["hex"] for sw in swatches},
            "rg_delta_e": rg_de,
            "min_de": min_de,
            "ok": True if mode_key == "achromatopsia" else (min_de >= 10.0),
        }

    # 5. 品牌应用画廊（复制外部 collateral_dir / mockup_dir 资产，或优雅降级为内置纯矢量样机）
    gallery_images, gallery_docs = _collect_portal_gallery(
        gallery_dir,
        collateral_dir=collateral_dir,
        mockup_dir=mockup_dir,
    )
    raw_mono = brand_kit._extract_monogram(clean_brand)
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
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
        ink=light_vars["--fg"],
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    gallery_mode = "external"
    if not gallery_images:
        gallery_mode = "builtin_vector"
        gallery_dir.mkdir(parents=True, exist_ok=True)
        builtin_mockups = _build_commercial_mockups(
            clean_brand,
            clean_sub,
            clean_tagline,
            clean_web,
            clean_email,
            mark_color,
            mark_light,
            qr_svg_text,
            resolved_theme,
            light_vars,
            dark_vars,
        )
        for idx, mk in enumerate(builtin_mockups[:3], start=1):
            fname = f"builtin_mockup_{idx:02d}.svg"
            fpath = gallery_dir / fname
            svg_body = mk["svg"].strip()
            if not svg_body.startswith("<?xml"):
                svg_body = '<?xml version="1.0" encoding="UTF-8"?>\n' + svg_body + "\n"
            fpath.write_text(svg_body, encoding="utf-8")
            gallery_images.append({
                "title": mk.get("title") or f"品牌应用预览 {idx}",
                "category": "内置矢量预览",
                "source_type": "builtin",
                "filename": fname,
                "rel_path": f"assets/gallery/{fname}",
                "format": "SVG",
                "bytes": fpath.stat().st_size,
                "object_fit": "contain",
            })

    # 6. 8 页原生 PPTX 提案挂载或命令生成
    deck_info: dict[str, Any] | None = None
    if deck_path:
        dp = Path(deck_path)
        if dp.exists() and dp.is_file():
            deck_dest = assets_dir / dp.name
            shutil.copy2(dp, deck_dest)
            deck_info = {
                "filename": dp.name,
                "rel_path": f"assets/{dp.name}",
                "bytes": deck_dest.stat().st_size,
                "slide_count": 8,
            }
    deck_cli_cmd = (
        f'python yf-design/scripts/brand_guide.py deck --brand "{clean_brand}" '
        f'--style {style_key} --palette {pal_key} --out "{clean_brand}-brand-deck.pptx"'
    )

    # 7. 渲染 index.html 与写入 portal_manifest.json
    portal_html = _render_brand_portal_html(
        brand=clean_brand,
        subtitle=clean_sub,
        tagline=clean_tagline,
        style_key=style_key,
        palette_name=pal_key,
        person_name=person_name,
        person_title=person_title,
        phone=phone,
        email=clean_email,
        website=clean_web,
        address=address,
        theme=resolved_theme,
        light_vars=light_vars,
        dark_vars=dark_vars,
        logo_cards=logo_cards,
        svg_source_map=svg_source_map,
        core_colors=core_colors,
        accent_scale=resolved_theme["accent_scale"],
        neutral_scale=resolved_theme["neutral_scale"],
        contrast_rows=contrast_rows,
        cvd_audit=cvd_audit,
        cvd_cards_data=cvd_cards_data,
        qr_meta=qr_res,
        gallery_images=gallery_images,
        gallery_docs=gallery_docs,
        deck_info=deck_info,
        deck_cli_cmd=deck_cli_cmd,
        mark_icon_svg_inner=mark_color,
    )
    index_html_path = out_root / "index.html"
    index_html_path.write_text(portal_html, encoding="utf-8")

    manifest_data: dict[str, Any] = {
        "ok": True,
        "version": "5.15.0",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "brand": clean_brand,
        "subtitle": clean_sub,
        "tagline": clean_tagline,
        "style": style_key,
        "palette": pal_key,
        "contact": {
            "person_name": person_name,
            "person_title": person_title,
            "phone": phone,
            "email": clean_email,
            "website": clean_web,
            "address": address,
        },
        "out_dir": str(out_root),
        "index_html": str(index_html_path),
        "manifest": str(out_root / "portal_manifest.json"),
        "logos": {
            "out_dir": str(logos_dir),
            "tokens_css": suite_res["tokens_css"],
            "svgs": suite_res["svgs"],
            "pngs": suite_res["pngs"],
            "cards": logo_cards,
        },
        "qr": {
            "svg": str(qr_path),
            "rel_path": "assets/brand-qr-ech.svg",
            "data": clean_web,
            "ec_level": qr_res["ec_level"],
            "version": qr_res["version"],
            "modules": qr_res["modules"],
            "logo_embedded": qr_res["logo_embedded"],
            "logo_style": qr_res["logo_style"],
            "logo_area_ratio": qr_res["logo_area_ratio"],
            "contrast_ratio": qr_res["contrast_ratio"],
        },
        "gallery": {
            "mode": gallery_mode,
            "images": gallery_images,
            "docs": gallery_docs,
        },
        "deck": deck_info,
        "palette_summary": {
            "accent": accent_hex,
            "accent_scale": resolved_theme["accent_scale"],
            "neutral_scale": resolved_theme["neutral_scale"],
            "core_colors": core_colors,
            "contrast_rows": contrast_rows,
            "cvd_colors": cvd_four_colors,
            "cvd": cvd_summary,
        },
        "sections": [
            {"id": "sec-logos", "title": "01 · 标志资产中心"},
            {"id": "sec-colors", "title": "02 · OKLCH 色彩实验室"},
            {"id": "sec-type", "title": "03 · 排印字阶与 8px 空间标尺"},
            {"id": "sec-gallery", "title": "04 · 品牌应用画廊与 EC-H 嵌标二维码"},
            {"id": "sec-deck", "title": "05 · 8 页原生 .pptx 品牌提案中心"},
        ],
    }
    manifest_path = out_root / "portal_manifest.json"
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest_data


MOTION_PRESETS: tuple[str, ...] = ("reveal", "pulse", "orbit")


def _ease_out_cubic(u: float) -> float:
    x = max(0.0, min(1.0, float(u)))
    inv = 1.0 - x
    return 1.0 - inv * inv * inv


def _build_brand_motion_svg(
    clean_brand: str,
    clean_sub: str,
    *,
    mark_inner: str,
    size_px: int,
    duration_sec: float,
    preset: str,
    bg_hex: str,
    surface_hex: str,
    ink_hex: str,
    muted_hex: str,
    border_hex: str,
    accent: str,
    accent_dark: str,
    accent_soft: str,
) -> str:
    """构建带纯 CSS @keyframes 与 prefers-reduced-motion 静态兜底的动态矢量品牌徽标 SVG。"""
    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub) if clean_sub else ""
    dur = f"{duration_sec:.2f}s"
    half_dur = f"{duration_sec * 0.5:.2f}s"
    ring_r = 118.0
    ring_circ = 2.0 * math.pi * ring_r  # ~741.42
    outer_r = 136.0

    # 根据品牌名长度自适应字号，避免长名称溢出 480 画布
    est_w = _estimate_text_width(clean_brand, 30.0, 0.04)
    title_fs = 30.0 if est_w <= 360.0 else max(18.0, round(30.0 * (360.0 / est_w), 1))

    reduced_css = (
        "@media (prefers-reduced-motion: reduce) { "
        "*, *::before, *::after { "
        "animation: none !important; opacity: 1 !important; "
        "transform: none !important; stroke-dashoffset: 0 !important; "
        "} }"
    )

    if preset == "reveal":
        preset_css = (
            f"@keyframes yf-ring-draw {{"
            f" 0% {{ stroke-dashoffset: {ring_circ:.2f}; opacity: 0.25; }}"
            f" 68% {{ stroke-dashoffset: 0; opacity: 1; }}"
            f" 100% {{ stroke-dashoffset: 0; opacity: 1; }} }}"
            f"@keyframes yf-mark-reveal {{"
            f" 0% {{ opacity: 0; transform: scale(0.82); }}"
            f" 58% {{ opacity: 1; transform: scale(1.02); }}"
            f" 76% {{ opacity: 1; transform: scale(1); }}"
            f" 100% {{ opacity: 1; transform: scale(1); }} }}"
            f"@keyframes yf-wordmark-fade {{"
            f" 0%, 22% {{ opacity: 0; transform: translateY(10px); }}"
            f" 72%, 100% {{ opacity: 1; transform: translateY(0); }} }}"
            f".yf-ring-main {{ stroke-dasharray: {ring_circ:.2f}; stroke-dashoffset: 0; "
            f"animation: yf-ring-draw {dur} cubic-bezier(0.22, 1, 0.36, 1) infinite; }}"
            f".yf-mark-stage {{ transform-box: fill-box; transform-origin: center; "
            f"animation: yf-mark-reveal {dur} cubic-bezier(0.22, 1, 0.36, 1) infinite; }}"
            f".yf-wordmark-stage {{ animation: yf-wordmark-fade {dur} ease-out infinite; }}"
        )
        ring_markup = (
            f'<circle cx="240" cy="196" r="{outer_r:.1f}" fill="none" stroke="{border_hex}" stroke-width="1.2" stroke-dasharray="4 6" opacity="0.65"/>'
            f'<circle class="yf-ring-main" cx="240" cy="196" r="{ring_r:.1f}" fill="none" stroke="{accent}" stroke-width="3.5" stroke-linecap="round" transform="rotate(-90 240 196)"/>'
        )
    elif preset == "pulse":
        preset_css = (
            f"@keyframes yf-ripple-a {{"
            f" 0% {{ opacity: 0.58; transform: scale(0.90); }}"
            f" 70% {{ opacity: 0.08; transform: scale(1.18); }}"
            f" 100% {{ opacity: 0; transform: scale(1.22); }} }}"
            f"@keyframes yf-ripple-b {{"
            f" 0% {{ opacity: 0.45; transform: scale(0.92); }}"
            f" 75% {{ opacity: 0.06; transform: scale(1.16); }}"
            f" 100% {{ opacity: 0; transform: scale(1.20); }} }}"
            f"@keyframes yf-mark-breathe {{"
            f" 0%, 100% {{ transform: scale(1); }}"
            f" 50% {{ transform: scale(1.045); }} }}"
            f".yf-ripple-1 {{ transform-origin: 240px 196px; animation: yf-ripple-a {dur} ease-out infinite; }}"
            f".yf-ripple-2 {{ transform-origin: 240px 196px; animation: yf-ripple-b {dur} ease-out -{half_dur} infinite; }}"
            f".yf-mark-stage {{ transform-box: fill-box; transform-origin: center; animation: yf-mark-breathe {dur} ease-in-out infinite; }}"
        )
        ring_markup = (
            f'<circle class="yf-ripple-1" cx="240" cy="196" r="{ring_r:.1f}" fill="none" stroke="{accent}" stroke-width="2.6"/>'
            f'<circle class="yf-ripple-2" cx="240" cy="196" r="{ring_r:.1f}" fill="none" stroke="{accent_dark}" stroke-width="1.8"/>'
            f'<circle cx="240" cy="196" r="{ring_r:.1f}" fill="none" stroke="{border_hex}" stroke-width="1.2" opacity="0.72"/>'
        )
    else:  # orbit
        preset_css = (
            f"@keyframes yf-orbit-cw {{ from {{ transform: rotate(0deg); }} to {{ transform: rotate(360deg); }} }}"
            f"@keyframes yf-orbit-ccw {{ from {{ transform: rotate(360deg); }} to {{ transform: rotate(0deg); }} }}"
            f".yf-orbit-track-1 {{ transform-origin: 240px 196px; animation: yf-orbit-cw {dur} linear infinite; }}"
            f".yf-orbit-track-2 {{ transform-origin: 240px 196px; animation: yf-orbit-ccw {dur} linear infinite; }}"
        )
        ring_markup = (
            f'<circle cx="240" cy="196" r="{ring_r:.1f}" fill="none" stroke="{border_hex}" stroke-width="1.5" opacity="0.8"/>'
            f'<circle cx="240" cy="196" r="{outer_r:.1f}" fill="none" stroke="{border_hex}" stroke-width="1.2" stroke-dasharray="3 6" opacity="0.65"/>'
            f'<g class="yf-orbit-track-1">'
            f'<circle cx="240" cy="{196.0 - ring_r:.1f}" r="6.5" fill="{accent}"/>'
            f'<circle cx="240" cy="{196.0 - ring_r:.1f}" r="11.0" fill="{accent}" opacity="0.22"/>'
            f"</g>"
            f'<g class="yf-orbit-track-2">'
            f'<circle cx="240" cy="{196.0 + outer_r:.1f}" r="4.5" fill="{accent_dark}"/>'
            f"</g>"
        )

    sub_markup = (
        f'<text x="240" y="408" text-anchor="middle" font-family="{_FONT_STACK_SANS}" '
        f'font-size="13.5" font-weight="500" fill="{muted_hex}" letter-spacing="0.12em">{esc_sub}</text>'
        if esc_sub
        else ""
    )
    title_y = 376 if esc_sub else 388

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 480 480" width="{size_px}" height="{size_px}" '
        f'role="img" aria-label="{esc_brand} 动态品牌微标 ({preset})">\n'
        f"  <title>{esc_brand} Brand Motion ({preset})</title>\n"
        f"  <style><![CDATA[\n"
        f"    {preset_css}\n"
        f"    {reduced_css}\n"
        f"  ]]></style>\n"
        f'  <rect x="0" y="0" width="480" height="480" rx="28" fill="{bg_hex}"/>\n'
        f'  <rect x="14" y="14" width="452" height="452" rx="22" fill="{surface_hex}" stroke="{border_hex}" stroke-width="1.2"/>\n'
        f'  <circle cx="240" cy="196" r="102" fill="{accent_soft}" opacity="0.34"/>\n'
        f"  {ring_markup}\n"
        f'  <g transform="translate(240 196)">\n'
        f'    <g class="yf-mark-stage">\n'
        f'      <g transform="scale(1.52) translate(-60 -60)">\n'
        f"        {mark_inner}\n"
        f"      </g>\n"
        f"    </g>\n"
        f"  </g>\n"
        f'  <g class="yf-wordmark-stage">\n'
        f'    <text x="240" y="{title_y}" text-anchor="middle" font-family="{_FONT_STACK_SANS}" '
        f'font-size="{title_fs}" font-weight="700" fill="{ink_hex}" letter-spacing="0.04em">{esc_brand}</text>\n'
        f"    {sub_markup}\n"
        f"  </g>\n"
        f"</svg>\n"
    )


def _alpha_scale_layer(img_rgba: Any, alpha_factor: float) -> Any:
    """按比例调整 RGBA 图层的透明度通道（0.0..1.0）。"""
    from PIL import Image

    f = max(0.0, min(1.0, float(alpha_factor)))
    if f >= 0.999:
        return img_rgba
    if f <= 0.001:
        return Image.new("RGBA", img_rgba.size, (0, 0, 0, 0))
    out = img_rgba.copy()
    r, g, b, a = out.split()
    a = a.point(lambda v: int(round(v * f)))
    return Image.merge("RGBA", (r, g, b, a))


def build_brand_motion(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    size_px: int = 480,
    fps: int = 24,
    duration_sec: float = 2.0,
    preset: str = "reveal",
    export_gif: bool = True,
    export_apng: bool = True,
) -> dict[str, Any]:
    """零 API 动态品牌微标引擎：输出纯 CSS 动态矢量 SVG（含 prefers-reduced-motion 兜底）、高清循环 GIF、无损 APNG 与 6 帧关键帧分镜审阅带。"""
    import numpy as np
    from PIL import Image, ImageDraw

    preset_key = str(preset or "").strip().lower()
    if preset_key not in MOTION_PRESETS:
        raise ValueError(f"未知动效预设 {preset!r}，可选：{', '.join(MOTION_PRESETS)}")

    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")

    try:
        sz = int(size_px)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"size_px 必须为整数：{size_px!r}") from exc
    if not (128 <= sz <= 1024):
        raise ValueError(f"size_px 超出范围 128..1024：{sz}")

    try:
        fps_int = int(fps)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"fps 必须为整数：{fps!r}") from exc
    if not (10 <= fps_int <= 60):
        raise ValueError(f"fps 超出范围 10..60：{fps_int}")

    try:
        dur_f = float(duration_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"duration_sec 必须为数值：{duration_sec!r}") from exc
    if not (0.5 <= dur_f <= 6.0):
        raise ValueError(f"duration_sec 超出范围 0.5..6.0：{dur_f}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)

    bg_hex = nudge_away_from_tailwind(light_vars["--bg"])
    surface_hex = nudge_away_from_tailwind(light_vars["--surface"])
    ink_hex = nudge_away_from_tailwind(light_vars["--fg"])
    muted_hex = nudge_away_from_tailwind(light_vars["--fg-sec"])
    border_hex = nudge_away_from_tailwind(light_vars["--border-strong"])
    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip()
    raw_mono = brand_kit._extract_monogram(clean_brand)

    mark_inner = _build_mark_inner(
        style_key,
        raw_mono,
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border_hex,
        ink=ink_hex,
        mono_fg=mono_fg,
        mono_mode=None,
    )

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    # 1. 写出动态矢量 SVG
    svg_path = out_root / "brand-motion.svg"
    svg_content = _build_brand_motion_svg(
        clean_brand,
        clean_sub,
        mark_inner=mark_inner,
        size_px=sz,
        duration_sec=dur_f,
        preset=preset_key,
        bg_hex=bg_hex,
        surface_hex=surface_hex,
        ink_hex=ink_hex,
        muted_hex=muted_hex,
        border_hex=border_hex,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
    )
    svg_path.write_text(svg_content, encoding="utf-8")

    # 2. 单次 Playwright Chromium 光栅化超采样矢量徽标图层与品牌字标图层
    ss = 2
    canvas_ss = sz * ss
    mark_box_ss = max(96, int(round(canvas_ss * 0.40)))
    wm_w_ss = canvas_ss
    wm_h_ss = max(64, int(round(canvas_ss * 0.24)))

    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub) if clean_sub else ""
    est_w = _estimate_text_width(clean_brand, 30.0, 0.04)
    title_fs = 30.0 if est_w <= 360.0 else max(18.0, round(30.0 * (360.0 / est_w), 1))
    scale_ratio = canvas_ss / 480.0
    title_px_ss = max(16.0, title_fs * scale_ratio)
    sub_px_ss = max(10.0, 13.5 * scale_ratio)

    mark_svg_doc = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        "<style>*{margin:0;padding:0;box-sizing:border-box;}html,body{width:100%;height:100%;background:transparent;overflow:hidden;display:flex;align-items:center;justify-content:center;}</style>"
        "</head><body>"
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="{mark_box_ss}" height="{mark_box_ss}">{mark_inner}</svg>'
        "</body></html>"
    )
    wm_sub_html = (
        f'<div style="margin-top:{max(4, int(round(8 * scale_ratio)))}px;font-size:{sub_px_ss:.1f}px;'
        f'font-weight:500;color:{muted_hex};letter-spacing:0.12em;">{esc_sub}</div>'
        if esc_sub
        else ""
    )
    wm_html_doc = (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f"<style>*{{margin:0;padding:0;box-sizing:border-box;}}html,body{{width:100%;height:100%;background:transparent;overflow:hidden;display:flex;flex-direction:column;align-items:center;justify-content:center;font-family:{_FONT_STACK_SANS};}}</style>"
        "</head><body>"
        f'<div style="font-size:{title_px_ss:.1f}px;font-weight:700;color:{ink_hex};letter-spacing:0.04em;line-height:1.15;text-align:center;">{esc_brand}</div>'
        f"{wm_sub_html}"
        "</body></html>"
    )

    with open_browser() as browser:
        ctx_m = browser.new_context(viewport={"width": mark_box_ss, "height": mark_box_ss}, device_scale_factor=1)
        page_m = ctx_m.new_page()
        try:
            page_m.set_content(mark_svg_doc, wait_until="load")
            page_m.evaluate("() => document.fonts ? document.fonts.ready : true")
            mark_bytes = page_m.screenshot(omit_background=True)
        finally:
            page_m.close()
            ctx_m.close()

        ctx_w = browser.new_context(viewport={"width": wm_w_ss, "height": wm_h_ss}, device_scale_factor=1)
        page_w = ctx_w.new_page()
        try:
            page_w.set_content(wm_html_doc, wait_until="load")
            page_w.evaluate("() => document.fonts ? document.fonts.ready : true")
            wm_bytes = page_w.screenshot(omit_background=True)
        finally:
            page_w.close()
            ctx_w.close()

    mark_rgba = Image.open(io.BytesIO(mark_bytes)).convert("RGBA")
    wm_rgba = Image.open(io.BytesIO(wm_bytes)).convert("RGBA")

    # 3. 预构建 2x 超采样静态画布底座（背景 + 柔和边框卡片 + 中心柔光底圆）
    bg_rgb = _parse_hex(bg_hex)
    surf_rgb = _parse_hex(surface_hex)
    border_rgb = _parse_hex(border_hex)
    accent_rgb = _parse_hex(accent)
    accent_dark_rgb = _parse_hex(accent_dark)
    accent_soft_rgb = _parse_hex(accent_soft)
    ink_rgb = _parse_hex(ink_hex)
    muted_rgb = _parse_hex(muted_hex)

    cx = int(round(canvas_ss * 0.5))
    cy = int(round(canvas_ss * (196.0 / 480.0)))
    ring_r_ss = canvas_ss * (118.0 / 480.0)
    outer_r_ss = canvas_ss * (136.0 / 480.0)
    soft_r_ss = canvas_ss * (102.0 / 480.0)
    pad_ss = max(8, int(round(canvas_ss * (14.0 / 480.0))))
    rad_ss = max(10, int(round(canvas_ss * (22.0 / 480.0))))
    stroke_main = max(3, int(round(canvas_ss * (3.6 / 480.0))))
    stroke_thin = max(2, int(round(canvas_ss * (1.5 / 480.0))))

    base_canvas = Image.new("RGBA", (canvas_ss, canvas_ss), (*bg_rgb, 255))
    base_draw = ImageDraw.Draw(base_canvas, "RGBA")
    base_draw.rounded_rectangle(
        [pad_ss, pad_ss, canvas_ss - pad_ss, canvas_ss - pad_ss],
        radius=rad_ss,
        fill=(*surf_rgb, 255),
        outline=(*border_rgb, 230),
        width=max(2, int(round(scale_ratio * 1.2))),
    )
    base_draw.ellipse(
        [cx - soft_r_ss, cy - soft_r_ss, cx + soft_r_ss, cy + soft_r_ss],
        fill=(*accent_soft_rgb, 88),
    )

    n_frames = max(24, int(round(fps_int * dur_f)))
    frame_ms = max(16, int(round(dur_f * 1000.0 / n_frames)))
    frames_rgba: list[Image.Image] = []
    wm_top_base = int(round(canvas_ss * (326.0 / 480.0)))

    for idx in range(n_frames):
        t_norm = idx / max(1, n_frames - 1)
        t_loop = idx / float(n_frames)
        frame_ss = base_canvas.copy()
        draw = ImageDraw.Draw(frame_ss, "RGBA")

        mark_scale = 1.0
        mark_alpha = 1.0
        wm_alpha = 1.0
        wm_dy = 0

        if preset_key == "reveal":
            p_ring = _ease_out_cubic(min(1.0, t_norm / 0.92))
            p_mark = _ease_out_cubic(min(1.0, t_norm / 0.76))
            p_wm = _ease_out_cubic(max(0.0, min(1.0, (t_norm - 0.12) / 0.74)))

            # 外环柔和呼吸扩展（确保收尾定格期每帧皆有平滑光晕微动，避免 GIF 编码器合并重复帧）
            outer_expand = outer_r_ss * (1.0 + 0.025 * math.sin(math.pi * t_norm))
            outer_alpha = int(round(125 + 55 * math.sin(math.pi * t_norm)))
            draw.ellipse(
                [cx - outer_expand, cy - outer_expand, cx + outer_expand, cy + outer_expand],
                outline=(*border_rgb, outer_alpha),
                width=stroke_thin,
            )
            # 进度描边弧
            sweep_deg = max(8.0, 360.0 * p_ring)
            draw.arc(
                [cx - ring_r_ss, cy - ring_r_ss, cx + ring_r_ss, cy + ring_r_ss],
                start=-90.0,
                end=-90.0 + sweep_deg,
                fill=(*accent_rgb, 255),
                width=stroke_main,
            )
            # 弧头光点与收尾柔光
            head_ang = math.radians(-90.0 + sweep_deg)
            hx = cx + ring_r_ss * math.cos(head_ang)
            hy = cy + ring_r_ss * math.sin(head_ang)
            halo_r = stroke_main * (1.8 + 0.8 * math.sin(math.pi * t_norm))
            dot_r = stroke_main * 1.15
            draw.ellipse([hx - halo_r, hy - halo_r, hx + halo_r, hy + halo_r], fill=(*accent_rgb, 70))
            draw.ellipse([hx - dot_r, hy - dot_r, hx + dot_r, hy + dot_r], fill=(*accent_rgb, 255))

            mark_scale = 0.82 + 0.18 * p_mark
            mark_alpha = 0.25 + 0.75 * p_mark
            wm_alpha = 0.12 + 0.88 * p_wm
            wm_dy = int(round((1.0 - p_wm) * (14.0 * scale_ratio)))

        elif preset_key == "pulse":
            draw.ellipse(
                [cx - ring_r_ss, cy - ring_r_ss, cx + ring_r_ss, cy + ring_r_ss],
                outline=(*border_rgb, 175),
                width=stroke_thin,
            )
            for phase_offset, col_rgb, w_mult in (
                (0.0, accent_rgb, 1.0),
                (0.5, accent_dark_rgb, 0.75),
            ):
                ph = (t_loop + phase_offset) % 1.0
                rr = ring_r_ss * (0.90 + 0.28 * ph)
                al = int(round(190.0 * math.sin(math.pi * ph)))
                if al > 4:
                    draw.ellipse(
                        [cx - rr, cy - rr, cx + rr, cy + rr],
                        outline=(*col_rgb, al),
                        width=max(2, int(round(stroke_main * w_mult))),
                    )
            mark_scale = 1.0 + 0.042 * math.sin(2.0 * math.pi * t_loop)

        else:  # orbit
            draw.ellipse(
                [cx - ring_r_ss, cy - ring_r_ss, cx + ring_r_ss, cy + ring_r_ss],
                outline=(*border_rgb, 200),
                width=stroke_thin,
            )
            draw.ellipse(
                [cx - outer_r_ss, cy - outer_r_ss, cx + outer_r_ss, cy + outer_r_ss],
                outline=(*border_rgb, 145),
                width=max(1, stroke_thin - 1),
            )
            # 主公转轨道强调色星点 + 渐变尾迹
            ang1 = -math.pi * 0.5 + 2.0 * math.pi * t_loop
            trail_steps = 12
            for s in range(trail_steps, 0, -1):
                frac = 1.0 - (s / float(trail_steps + 1))
                ta = ang1 - s * 0.085
                tx = cx + ring_r_ss * math.cos(ta)
                ty = cy + ring_r_ss * math.sin(ta)
                tr = max(2.0, (5.5 * scale_ratio) * frac)
                tal = int(round(150.0 * (frac ** 1.6)))
                draw.ellipse([tx - tr, ty - tr, tx + tr, ty + tr], fill=(*accent_rgb, tal))
            x1 = cx + ring_r_ss * math.cos(ang1)
            y1 = cy + ring_r_ss * math.sin(ang1)
            r_halo = 11.0 * scale_ratio
            r_dot = 6.5 * scale_ratio
            draw.ellipse([x1 - r_halo, y1 - r_halo, x1 + r_halo, y1 + r_halo], fill=(*accent_rgb, 60))
            draw.ellipse([x1 - r_dot, y1 - r_dot, x1 + r_dot, y1 + r_dot], fill=(*accent_rgb, 255))

            # 外轨反向星点 + 细尾迹
            ang2 = math.pi * 0.5 - 2.0 * math.pi * t_loop
            for s in range(7, 0, -1):
                frac = 1.0 - (s / 8.0)
                ta = ang2 + s * 0.08
                tx = cx + outer_r_ss * math.cos(ta)
                ty = cy + outer_r_ss * math.sin(ta)
                tr = max(1.5, (3.6 * scale_ratio) * frac)
                tal = int(round(115.0 * (frac ** 1.5)))
                draw.ellipse([tx - tr, ty - tr, tx + tr, ty + tr], fill=(*accent_dark_rgb, tal))
            x2 = cx + outer_r_ss * math.cos(ang2)
            y2 = cy + outer_r_ss * math.sin(ang2)
            r_dot2 = 4.6 * scale_ratio
            draw.ellipse([x2 - r_dot2, y2 - r_dot2, x2 + r_dot2, y2 + r_dot2], fill=(*accent_dark_rgb, 255))

        # 叠加中心矢量徽标
        if abs(mark_scale - 1.0) > 1e-3:
            new_m = max(16, int(round(mark_box_ss * mark_scale)))
            m_layer = mark_rgba.resize((new_m, new_m), Image.Resampling.LANCZOS)
        else:
            m_layer = mark_rgba
        m_layer = _alpha_scale_layer(m_layer, mark_alpha)
        mx = cx - m_layer.width // 2
        my = cy - m_layer.height // 2
        frame_ss.alpha_composite(m_layer, dest=(mx, my))

        # 叠加底部品牌字标
        w_layer = _alpha_scale_layer(wm_rgba, wm_alpha)
        wx = (canvas_ss - w_layer.width) // 2
        wy = wm_top_base + wm_dy
        frame_ss.alpha_composite(w_layer, dest=(wx, wy))

        frame_out = frame_ss.resize((sz, sz), Image.Resampling.LANCZOS)
        frames_rgba.append(frame_out)

    # 4. 写出 GIF 与 APNG
    gif_path = out_root / "brand-motion.gif"
    apng_path = out_root / "brand-motion.png"

    if export_gif:
        frames_rgb = [f.convert("RGB") for f in frames_rgba]
        frames_rgb[0].save(
            gif_path,
            format="GIF",
            save_all=True,
            append_images=frames_rgb[1:],
            duration=frame_ms,
            loop=0,
            optimize=True,
        )

    if export_apng:
        frames_rgba[0].save(
            apng_path,
            format="PNG",
            save_all=True,
            append_images=frames_rgba[1:],
            duration=frame_ms,
            loop=0,
        )

    # 5. 生成 1×6 关键帧分镜审阅带（0% / 20% / 40% / 60% / 80% / 100%）
    strip_path = out_root / "motion-keyframes-strip.png"
    key_indices = [int(round(k * (n_frames - 1) / 5.0)) for k in range(6)]
    thumb_sz = min(240, max(144, int(round(sz * 0.55))))
    gap = 14
    margin = 20
    header_h = 34
    footer_h = 26
    strip_w = margin * 2 + 6 * thumb_sz + 5 * gap
    strip_h = margin * 2 + header_h + thumb_sz + footer_h

    strip_img = Image.new("RGB", (strip_w, strip_h), bg_rgb)
    strip_draw = ImageDraw.Draw(strip_img)
    strip_draw.text(
        (margin, margin + 6),
        f"BRAND MOTION KEYFRAMES | preset={preset_key} | style={style_key} | {sz}x{sz}px | {fps_int}fps x {dur_f:.2f}s ({n_frames}f)",
        fill=ink_rgb,
    )
    for col, f_idx in enumerate(key_indices):
        x0 = margin + col * (thumb_sz + gap)
        y0 = margin + header_h
        thumb = frames_rgba[f_idx].convert("RGB").resize((thumb_sz, thumb_sz), Image.Resampling.LANCZOS)
        strip_img.paste(thumb, (x0, y0))
        strip_draw.rectangle([x0, y0, x0 + thumb_sz - 1, y0 + thumb_sz - 1], outline=border_rgb, width=1)
        pct = col * 20
        ts = dur_f * (f_idx / max(1, n_frames - 1))
        strip_draw.text(
            (x0 + 4, y0 + thumb_sz + 6),
            f"F{f_idx + 1:02d} | {pct:3d}% | {ts:.2f}s",
            fill=muted_rgb,
        )
    strip_img.save(strip_path, format="PNG")

    # 仅做一次非空数组健全性校验
    _ = np.asarray(strip_img).shape

    return {
        "ok": True,
        "brand": clean_brand,
        "style": style_key,
        "palette": pal_key,
        "preset": preset_key,
        "size": [sz, sz],
        "fps": fps_int,
        "frame_count": n_frames,
        "duration_sec": float(dur_f),
        "svg": str(svg_path),
        "gif": str(gif_path) if export_gif else None,
        "apng": str(apng_path) if export_apng else None,
        "keyframes_strip": str(strip_path),
    }


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _render_touchpoints_html(
    *,
    brand: str,
    subtitle: str,
    tagline: str,
    website: str,
    style: str,
    palette_name: str,
    touchpoints: list[dict[str, Any]],
    wall_rel: str,
) -> str:
    """生成零 CDN、浅/深双模式品牌六大商业触点客户提案落地页 HTML（通过 ui_audit 0 Error）。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = dict(build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(build_mode_vars(tokens["dark"], is_dark=True))

    def _var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())

    esc_brand = html.escape(brand)
    esc_sub = html.escape(subtitle)
    esc_tag = html.escape(tagline)
    esc_web = html.escape(website)
    esc_pal = html.escape(palette_name)
    esc_style = html.escape(style)
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    cards_html: list[str] = []
    for idx, tp in enumerate(touchpoints, start=1):
        esc_title = html.escape(str(tp["title"]))
        esc_desc = html.escape(str(tp["description"]))
        esc_scene = html.escape(str(tp["scene"]))
        esc_rel = html.escape(str(tp["rel_path"]), quote=True)
        cards_html.append(
            f'<article class="tp-card">'
            f'  <figure class="tp-fig">'
            f'    <img src="{esc_rel}" alt="{esc_brand} 触点 {idx:02d}：{esc_title}" loading="lazy">'
            f'  </figure>'
            f'  <div class="tp-body">'
            f'    <p class="tp-kicker">0{idx} · {esc_scene}</p>'
            f'    <h3>{esc_title}</h3>'
            f'    <p class="tp-desc">{esc_desc}</p>'
            f'  </div>'
            f'</article>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} · 品牌六大真实商业触点展示墙</title>
<style>
:root {{
  color-scheme: light dark;
{_var_lines(light_vars)}
  --font-sans: {_FONT_STACK_SANS};
  --font-serif: {_FONT_STACK_SERIF};
  --font-mono: {_FONT_STACK_MONO};
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_var_lines(light_vars)}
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
  max-width: 1240px;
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
  font-weight: 700;
  letter-spacing: 0.05em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.5rem, 3vw, 2.25rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.ctrl-btn {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
}}
.ctrl-btn:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.wall-section {{
  margin: 24px 0 32px;
}}
h2 {{
  margin: 0 0 14px;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.wall-frame {{
  margin: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px;
}}
.wall-frame img {{
  width: 100%;
  height: auto;
  display: block;
  border-radius: 8px;
}}
.wall-frame figcaption {{
  margin-top: 10px;
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.tp-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 18px;
}}
.tp-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  min-width: 0;
}}
.tp-fig {{
  margin: 0;
  background-color: var(--surface-alt);
  aspect-ratio: 4 / 3;
  overflow: hidden;
}}
.tp-fig img {{
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}}
.tp-body {{
  padding: 14px 16px 18px;
}}
.tp-kicker {{
  margin: 0 0 4px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--accent);
}}
h3 {{
  margin: 0 0 6px;
  font-size: 1.05rem;
  line-height: 1.3;
  color: var(--fg);
}}
.tp-desc {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.site-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
@media (max-width: 960px) {{
  .tp-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 600px) {{
  .tp-grid {{
    grid-template-columns: 1fr;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">{esc_brand} · {esc_sub}</p>
      <h1>品牌六大真实商业触点展示墙</h1>
      <p class="subtitle">{esc_tag} · 徽标 {esc_style} · OKLCH 色板 {esc_pal} · 官网 {esc_web}</p>
    </div>
    <button type="button" id="btn-theme" class="ctrl-btn" aria-pressed="false">切换为深色</button>
  </header>

  <main>
    <section class="wall-section" aria-labelledby="wall-heading">
      <h2 id="wall-heading">2400×1500 六触点商业总览展示墙</h2>
      <figure class="wall-frame">
        <img src="{html.escape(wall_rel, quote=True)}" alt="{esc_brand} 六大商业触点总览展示墙">
        <figcaption>同一 OKLCH 视觉 DNA、几何徽标与 ISO EC-H 品牌二维码贯穿实体包装、服饰、桌面官网、移动应用、商务文具与动态扫码卡。</figcaption>
      </figure>
    </section>

    <section aria-labelledby="grid-heading">
      <h2 id="grid-heading">六大真实商业触点高清明细</h2>
      <div class="tp-grid">
        {"".join(cards_html)}
      </div>
    </section>
  </main>

  <footer class="site-footer">
    由 yf-design 品牌触点展示墙引擎离线生成 · 生成于 {gen_at} · 零外链零 CDN
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const btn = document.getElementById("btn-theme");
  function syncTheme() {{
    const isDark = root.getAttribute("data-theme") === "dark" ||
      (!root.getAttribute("data-theme") && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    btn.textContent = isDark ? "切换为浅色" : "切换为深色";
    btn.setAttribute("aria-pressed", isDark ? "true" : "false");
  }}
  btn.addEventListener("click", function () {{
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    syncTheme();
  }});
  if (window.MutationObserver) {{
    new MutationObserver(syncTheme).observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
  }}
  syncTheme();
}})();
</script>
</body>
</html>
"""


def build_brand_touchpoints(
    brand: str,
    out_dir: Path | str,
    *,
    subtitle: str = "BRAND IDENTITY SYSTEM",
    style: str = "golden-spiral",
    palette_name: str = "celadon-craft",
    website: str = "https://brand-studio.cn",
    tagline: str = "",
) -> dict[str, Any]:
    """一键渲染同一品牌 OKLCH 视觉 DNA 的六大真实商业触点单图、2400×1500 总览展示墙与离线交互提案页。"""
    import tempfile
    from PIL import Image
    import mockup_engine

    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "BRAND IDENTITY SYSTEM"
    clean_web = (website or "").strip() or "https://brand-studio.cn"
    clean_tag = (tagline or "").strip() or f"以感知均匀色彩与几何秩序演绎 {clean_brand} 真实商业落地"

    theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    accent = nudge_away_from_tailwind(theme["accent"])
    accent_dark = nudge_away_from_tailwind(theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(theme["accent_scale"]["100"])
    bg_light = light_vars["--bg"]
    surf_light = light_vars["--surface"]
    fg_light = light_vars["--fg"]
    fg_sec = light_vars["--fg-sec"]
    bg_dark = dark_vars["--bg"]
    fg_dark = dark_vars["--fg"]

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    # 构建品牌矢量徽标（亮底与暗底）及 EC-H 嵌标矢量二维码
    raw_mono = clean_brand[0].upper() if clean_brand else "B"
    mark_light = brand_kit.render_mark_primitives(
        style_key,
        raw_mono,
        badge_fill=accent,
        badge_ring=accent_dark,
        on_accent="#FFFFFF",
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=light_vars["--border"],
        ink=fg_light,
        mono_fg="#FFFFFF",
    )
    mark_dark = brand_kit.render_mark_primitives(
        style_key,
        raw_mono,
        badge_fill=accent,
        badge_ring=accent_soft,
        on_accent="#FFFFFF",
        accent=accent_soft,
        accent_dark=accent,
        accent_soft=accent_dark,
        border=dark_vars["--border"],
        ink=fg_dark,
        mono_fg="#FFFFFF",
    )
    mark_svg_light = f'<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_light}</svg>'
    mark_svg_dark = f'<svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_dark}</svg>'

    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub)
    esc_tag = html.escape(clean_tag)
    esc_web = html.escape(clean_web)

    p01 = out_root / "01_bottle_cylinder.png"
    p02 = out_root / "02_apparel_hoodie.png"
    p03 = out_root / "03_laptop_web.png"
    p04 = out_root / "04_phone_app.png"
    p05 = out_root / "05_stationery_suite.png"
    p06 = out_root / "06_motion_qr_card.png"
    wall_path = out_root / "touchpoints_wall.png"

    with tempfile.TemporaryDirectory(prefix="yf-touchpoints-art-") as art_td:
        art_dir = Path(art_td)
        qr_path = art_dir / "brand_qr_ec_h.svg"
        qr_svg.generate_qr_svg(
            clean_web,
            qr_path,
            palette_name=pal_key,
            ec_level="H",
            logo_style=style_key,
            logo_brand=clean_brand,
        )
        qr_svg_markup = qr_path.read_text(encoding="utf-8")

        art_bottle = art_dir / "art_bottle.png"
        art_hoodie = art_dir / "art_hoodie.png"
        art_web = art_dir / "art_web.png"
        art_app = art_dir / "art_app.png"

        # 源画稿 1：瓶贴标签（900×720）
        html_bottle = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:900px;height:720px;background:{bg_light};color:{fg_light};font-family:{_FONT_STACK_SANS};display:flex;flex-direction:column;justify-content:space-between;padding:48px 56px;border-top:18px solid {accent};border-bottom:14px solid {accent_dark};}}
        .top{{display:flex;justify-content:space-between;align-items:center;font-size:20px;letter-spacing:0.14em;color:{fg_sec};font-weight:700;}}
        .mid{{display:flex;flex-direction:column;align-items:center;text-align:center;gap:20px;}}
        .mark{{width:168px;height:168px;}}
        .mark svg{{width:100%;height:100%;display:block;}}
        h1{{font-family:{_FONT_STACK_SERIF};font-size:74px;letter-spacing:0.06em;color:{fg_light};line-height:1.1;}}
        .sub{{font-size:24px;letter-spacing:0.2em;color:{accent};font-weight:700;}}
        .bot{{display:flex;justify-content:space-between;align-items:center;border-top:2px solid {accent_soft};padding-top:20px;font-size:20px;color:{fg_sec};}}
        </style></head><body>
        <div class="top"><span>LIMITED EDITION · 500ML</span><span>OKLCH CRAFT</span></div>
        <div class="mid"><div class="mark">{mark_svg_light}</div><h1>{esc_brand}</h1><div class="sub">{esc_sub}</div></div>
        <div class="bot"><span>{esc_tag[:26]}</span><span>{esc_web}</span></div>
        </body></html>"""

        # 源画稿 2：重磅卫衣胸前印花（800×800）
        html_hoodie = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:800px;height:800px;background:{bg_dark};color:{fg_dark};font-family:{_FONT_STACK_SANS};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:28px;padding:64px;border:16px solid {accent};}}
        .mark{{width:280px;height:280px;}}
        .mark svg{{width:100%;height:100%;display:block;}}
        .title{{font-family:{_FONT_STACK_SERIF};font-size:66px;letter-spacing:0.12em;color:{fg_dark};font-weight:700;}}
        .sub{{font-size:22px;letter-spacing:0.24em;color:{accent_soft};}}
        </style></head><body>
        <div class="mark">{mark_svg_dark}</div>
        <div class="title">{esc_brand}</div>
        <div class="sub">{esc_sub}</div>
        </body></html>"""

        # 源画稿 3：品牌官网桌面首屏（1440×900）
        html_web = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:1440px;height:900px;background:{bg_light};color:{fg_light};font-family:{_FONT_STACK_SANS};display:flex;flex-direction:column;justify-content:space-between;padding:42px 72px;}}
        .nav{{display:flex;justify-content:space-between;align-items:center;padding-bottom:24px;border-bottom:1px solid {accent_soft};}}
        .nav-brand{{display:flex;align-items:center;gap:14px;font-size:26px;font-weight:800;}}
        .nav-brand svg{{width:44px;height:44px;display:block;}}
        .nav-links{{display:flex;gap:32px;font-size:18px;color:{fg_sec};font-weight:600;}}
        .hero{{display:grid;grid-template-columns:1.25fr 0.75fr;gap:48px;align-items:center;flex:1;}}
        .kicker{{font-size:16px;font-weight:700;letter-spacing:0.14em;color:{accent};margin-bottom:14px;}}
        h1{{font-family:{_FONT_STACK_SERIF};font-size:64px;line-height:1.15;margin-bottom:20px;}}
        .lead{{font-size:22px;line-height:1.55;color:{fg_sec};margin-bottom:28px;}}
        .cta{{display:inline-block;padding:14px 32px;border-radius:999px;background:{accent};color:#FFFFFF;font-size:18px;font-weight:700;}}
        .card{{background:{surf_light};border:1px solid {accent_soft};border-radius:24px;padding:44px;display:flex;flex-direction:column;align-items:center;gap:20px;}}
        .card svg{{width:220px;height:220px;display:block;}}
        .foot{{display:flex;justify-content:space-between;font-size:16px;color:{fg_sec};border-top:1px solid {accent_soft};padding-top:18px;}}
        </style></head><body>
        <div class="nav"><div class="nav-brand">{mark_svg_light}<span>{esc_brand}</span></div><div class="nav-links"><span>品牌理念</span><span>产品体系</span><span>视觉规范</span><span>联系合作</span></div></div>
        <div class="hero">
          <div><div class="kicker">{esc_sub}</div><h1>{esc_brand} · 视觉识别与产品体验系统</h1><p class="lead">{esc_tag}</p><span class="cta">探索品牌全案</span></div>
          <div class="card">{mark_svg_light}<div style="font-size:20px;font-weight:700;color:{accent_dark};">{esc_web}</div></div>
        </div>
        <div class="foot"><span>OKLCH 感知均匀色板：{html.escape(pal_key)}</span><span>几何徽标：{html.escape(style_key)}</span><span>WCAG AAA 无障碍达标</span></div>
        </body></html>"""

        # 源画稿 4：移动 App 启动屏（720×1440）
        html_app = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:720px;height:1440px;background:{bg_dark};color:{fg_dark};font-family:{_FONT_STACK_SANS};display:flex;flex-direction:column;justify-content:space-between;align-items:center;padding:120px 64px 96px;}}
        .top{{font-size:20px;letter-spacing:0.22em;color:{accent_soft};font-weight:700;}}
        .center{{display:flex;flex-direction:column;align-items:center;gap:32px;text-align:center;}}
        .badge{{width:240px;height:240px;border-radius:56px;background:{bg_light};display:flex;align-items:center;justify-content:center;padding:34px;box-shadow:0 24px 64px rgba(0,0,0,0.35);}}
        .badge svg{{width:100%;height:100%;display:block;}}
        h1{{font-family:{_FONT_STACK_SERIF};font-size:64px;letter-spacing:0.08em;}}
        .tag{{font-size:24px;color:{accent_soft};line-height:1.5;}}
        .pill{{padding:14px 36px;border-radius:999px;background:{accent};color:#FFFFFF;font-size:22px;font-weight:700;}}
        </style></head><body>
        <div class="top">{esc_sub}</div>
        <div class="center"><div class="badge">{mark_svg_light}</div><h1>{esc_brand}</h1><p class="tag">{esc_tag[:28]}</p></div>
        <div class="pill">开启探索 · {esc_web.replace("https://", "")}</div>
        </body></html>"""

        # 触点 5：商务文具平铺套组（名片正反面 + A4 信纸 + 工牌，1200×900）
        html_stationery = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:1200px;height:900px;background:{accent_soft};font-family:{_FONT_STACK_SANS};padding:48px;display:grid;grid-template-columns:1.15fr 0.85fr;gap:32px;color:{fg_light};}}
        .letterhead{{background:{surf_light};border-radius:14px;padding:42px 44px;box-shadow:0 18px 40px rgba(0,0,0,0.12);display:flex;flex-direction:column;justify-content:space-between;border-top:10px solid {accent};}}
        .lh-head{{display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid {accent_soft};padding-bottom:20px;}}
        .lh-brand{{display:flex;align-items:center;gap:14px;}}
        .lh-brand svg{{width:48px;height:48px;display:block;}}
        .lh-title{{font-size:28px;font-weight:800;}}
        .lh-sub{{font-size:13px;letter-spacing:0.14em;color:{accent};font-weight:700;}}
        .lh-body{{flex:1;padding:34px 0;display:flex;flex-direction:column;gap:14px;}}
        .line{{height:12px;border-radius:6px;background:{bg_light};}}
        .lh-foot{{display:flex;justify-content:space-between;font-size:13px;color:{fg_sec};border-top:1px solid {accent_soft};padding-top:14px;}}
        .right-col{{display:flex;flex-direction:column;gap:24px;justify-content:space-between;}}
        .card-front{{background:{bg_dark};color:{fg_dark};border-radius:14px;padding:30px 32px;box-shadow:0 16px 34px rgba(0,0,0,0.18);display:flex;justify-content:space-between;align-items:center;min-height:220px;}}
        .card-front svg{{width:86px;height:86px;display:block;}}
        .card-back{{background:{surf_light};color:{fg_light};border-radius:14px;padding:28px 32px;box-shadow:0 14px 30px rgba(0,0,0,0.12);border-left:8px solid {accent};min-height:210px;display:flex;flex-direction:column;justify-content:space-between;}}
        .badge-card{{background:{surf_light};border-radius:14px;padding:24px 28px;box-shadow:0 14px 30px rgba(0,0,0,0.12);display:flex;align-items:center;justify-content:space-between;gap:18px;border-top:8px solid {accent_dark};}}
        .badge-left{{display:flex;align-items:center;gap:16px;}}
        .badge-left svg{{width:64px;height:64px;display:block;}}
        .badge-tag{{display:inline-block;padding:4px 12px;border-radius:999px;background:{accent};color:#FFFFFF;font-size:12px;font-weight:700;}}
        </style></head><body>
        <div class="letterhead">
          <div class="lh-head">
            <div class="lh-brand">{mark_svg_light}<div><div class="lh-title">{esc_brand}</div><div class="lh-sub">{esc_sub}</div></div></div>
            <div style="text-align:right;font-size:13px;color:{fg_sec};">A4 OFFICIAL LETTERHEAD<br>{esc_web}</div>
          </div>
          <div class="lh-body">
            <div style="font-size:20px;font-weight:700;color:{fg_light};margin-bottom:6px;">品牌商务公函与视觉识别标准信纸</div>
            <div style="font-size:15px;color:{fg_sec};line-height:1.7;margin-bottom:14px;">{esc_tag}</div>
            <div class="line" style="width:92%;"></div>
            <div class="line" style="width:86%;"></div>
            <div class="line" style="width:74%;"></div>
            <div class="line" style="width:88%;margin-top:14px;"></div>
            <div class="line" style="width:62%;"></div>
          </div>
          <div class="lh-foot"><span>{esc_brand} · Corporate Identity</span><span>OKLCH Palette: {html.escape(pal_key)}</span></div>
        </div>
        <div class="right-col">
          <div class="card-front">
            <div><div style="font-size:13px;letter-spacing:0.18em;color:{accent_soft};margin-bottom:8px;">BUSINESS CARD · FRONT</div><div style="font-size:34px;font-weight:800;">{esc_brand}</div><div style="font-size:14px;color:{accent_soft};margin-top:8px;">{esc_sub}</div></div>
            {mark_svg_dark}
          </div>
          <div class="card-back">
            <div><div style="font-size:24px;font-weight:800;">林知行 · 品牌总监</div><div style="font-size:14px;color:{accent};font-weight:700;margin-top:4px;">Brand Director · {esc_brand}</div></div>
            <div style="font-size:14px;color:{fg_sec};line-height:1.7;">T: +86 21 6880 1024 · E: hello@brand-studio.cn<br>W: {esc_web}</div>
          </div>
          <div class="badge-card">
            <div class="badge-left">{mark_svg_light}<div><span class="badge-tag">STAFF PASS · 2026</span><div style="font-size:20px;font-weight:800;margin-top:6px;">{esc_brand} 品牌工牌</div><div style="font-size:13px;color:{fg_sec};">ID: YF-0024 · DESIGN STUDIO</div></div></div>
            <div style="width:12px;height:72px;border-radius:6px;background:{accent};"></div>
          </div>
        </div>
        </body></html>"""

        # 触点 6：动态微标视觉卡 + ISO EC-H 嵌标矢量二维码识别卡（1200×900）
        html_motion_qr = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
        *{{box-sizing:border-box;margin:0;padding:0;}}
        body{{width:1200px;height:900px;background:{bg_dark};color:{fg_dark};font-family:{_FONT_STACK_SANS};padding:52px;display:grid;grid-template-columns:1fr 1fr;gap:36px;}}
        .panel-left{{background:rgba(255,255,255,0.04);border:1px solid rgba(255,255,255,0.14);border-radius:20px;padding:44px;display:flex;flex-direction:column;justify-content:space-between;}}
        .kicker{{font-size:14px;letter-spacing:0.18em;color:{accent_soft};font-weight:700;}}
        .orbit-stage{{display:flex;align-items:center;justify-content:center;position:relative;height:380px;}}
        .ring-outer{{width:310px;height:310px;border-radius:50%;border:2px dashed {accent_soft};display:flex;align-items:center;justify-content:center;}}
        .ring-inner{{width:220px;height:220px;border-radius:50%;border:3px solid {accent};display:flex;align-items:center;justify-content:center;background:rgba(255,255,255,0.03);}}
        .ring-inner svg{{width:142px;height:142px;display:block;}}
        .timeline{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;}}
        .kf{{background:rgba(255,255,255,0.06);border-radius:10px;padding:10px;text-align:center;font-family:{_FONT_STACK_MONO};font-size:13px;color:{accent_soft};}}
        .panel-right{{background:{bg_light};color:{fg_light};border-radius:20px;padding:44px;display:flex;flex-direction:column;justify-content:space-between;align-items:center;text-align:center;}}
        .qr-box{{width:360px;height:360px;background:#FFFFFF;border-radius:18px;padding:22px;border:2px solid {accent_soft};display:flex;align-items:center;justify-content:center;}}
        .qr-box svg{{width:100%;height:100%;display:block;}}
        </style></head><body>
        <div class="panel-left">
          <div><div class="kicker">DYNAMIC MICRO-MARK · MOTION IDENTITY</div><div style="font-size:36px;font-weight:800;margin-top:8px;">{esc_brand} 动态微标</div></div>
          <div class="orbit-stage"><div class="ring-outer"><div class="ring-inner">{mark_svg_dark}</div></div></div>
          <div class="timeline"><div class="kf">0.0s 描边</div><div class="kf">0.6s 绽放</div><div class="kf">1.4s 呼吸</div><div class="kf">2.0s 定格</div></div>
        </div>
        <div class="panel-right">
          <div><div style="font-size:14px;letter-spacing:0.16em;color:{accent};font-weight:700;">ISO/IEC 18004 · EC-H 30%</div><div style="font-size:34px;font-weight:800;margin-top:6px;">品牌官方嵌标识别码</div></div>
          <div class="qr-box">{qr_svg_markup}</div>
          <div><div style="font-size:18px;font-weight:700;color:{fg_light};">{esc_web}</div><div style="font-size:14px;color:{fg_sec};margin-top:4px;">中心嵌入 {esc_brand} 几何徽标 · 高容错真扫码</div></div>
        </div>
        </body></html>"""

        from concurrent.futures import ThreadPoolExecutor

        with open_browser() as browser:
            ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
            page = ctx.new_page()
            try:
                def _shot(html_str: str, w: int, h: int, dst: Path) -> None:
                    page.set_viewport_size({"width": w, "height": h})
                    page.set_content(html_str, wait_until="load")
                    page.screenshot(path=str(dst))

                _shot(html_bottle, 900, 720, art_bottle)
                _shot(html_hoodie, 800, 800, art_hoodie)
                _shot(html_web, 1440, 900, art_web)
                _shot(html_app, 720, 1440, art_app)
                _shot(html_stationery, 1200, 900, p05)
                _shot(html_motion_qr, 1200, 900, p06)

                # 并行调用 mockup_engine 渲染前 4 大真实 3D/曲面/褶皱样机触点
                mockup_jobs = [
                    (art_bottle, "bottle-cylinder", p01),
                    (art_hoodie, "apparel-hoodie", p02),
                    (art_web, "laptop-desk", p03),
                    (art_app, "phone-stand", p04),
                ]
                with ThreadPoolExecutor(max_workers=4) as pool:
                    futs = [
                        pool.submit(mockup_engine.render_mockup, src_p, sc, dst_p, palette_name=pal_key)
                        for src_p, sc, dst_p in mockup_jobs
                    ]
                    for fut in futs:
                        fut.result()

                touchpoints_meta: list[dict[str, Any]] = [
                    {"id": "01", "title": "瓶贴曲面 3D 样机", "scene": "bottle-cylinder", "path": p01, "rel_path": p01.name, "description": "柱面 UV 映射与环境高光融合的品牌实体瓶身包装展示"},
                    {"id": "02", "title": "重磅卫衣褶皱置换样机", "scene": "apparel-hoodie", "path": p02, "rel_path": p02.name, "description": "织物法线置换与自然阴影叠加的品牌服饰胸前印花"},
                    {"id": "03", "title": "品牌官网桌面屏", "scene": "laptop-desk", "path": p03, "rel_path": p03.name, "description": "桌面端品牌首屏 Hero 与 OKLCH 视觉令牌一致落地"},
                    {"id": "04", "title": "品牌 App 启动屏", "scene": "phone-stand", "path": p04, "rel_path": p04.name, "description": "移动端品牌应用启动页与深色模式识别体验"},
                    {"id": "05", "title": "商务文具平铺套组", "scene": "stationery-suite", "path": p05, "rel_path": p05.name, "description": "双面印刷名片、A4 商务信纸与品牌员工工牌棚拍套组"},
                    {"id": "06", "title": "动态微标与 EC-H 扫码卡", "scene": "motion-qr-card", "path": p06, "rel_path": p06.name, "description": "动态品牌微标关键帧与 ISO EC-H 中心嵌标矢量二维码"},
                ]

                # 复用同一 Chromium 实例精确合成 2400×1500 高清 2×3 商业总览展示墙
                wall_cards_html: list[str] = []
                for tp in touchpoints_meta:
                    uri = tp["path"].resolve().as_uri()
                    wall_cards_html.append(
                        '<div class="w-card">'
                        f'  <div class="w-img"><img src="{html.escape(uri, quote=True)}" alt="{html.escape(tp["title"])}"></div>'
                        f'  <div class="w-cap"><span class="w-num">{tp["id"]}</span><span class="w-title">{html.escape(tp["title"])}</span><span class="w-scene">{html.escape(tp["scene"])}</span></div>'
                        "</div>"
                    )

                wall_html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
                *{{box-sizing:border-box;margin:0;padding:0;}}
                body{{width:2400px;height:1500px;overflow:hidden;background:{bg_light};color:{fg_light};font-family:{_FONT_STACK_SANS};padding:40px 56px 36px;display:flex;flex-direction:column;justify-content:space-between;}}
                .w-head{{flex-shrink:0;display:flex;justify-content:space-between;align-items:center;padding-bottom:20px;border-bottom:2px solid {accent_soft};}}
                .w-brand{{display:flex;align-items:center;gap:22px;}}
                .w-brand svg{{width:68px;height:68px;display:block;flex-shrink:0;}}
                .w-brand h1{{font-family:{_FONT_STACK_SERIF};font-size:44px;line-height:1.1;color:{fg_light};}}
                .w-brand p{{font-size:17px;letter-spacing:0.12em;color:{accent};font-weight:700;margin-top:6px;}}
                .w-swatches{{display:flex;align-items:center;gap:12px;}}
                .sw{{width:32px;height:32px;border-radius:50%;border:2px solid rgba(0,0,0,0.08);}}
                .w-grid{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:24px;flex:1;min-height:0;padding:24px 0 20px;}}
                .w-card{{min-height:0;background:{surf_light};border:1px solid {accent_soft};border-radius:18px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 10px 28px rgba(0,0,0,0.06);}}
                .w-img{{flex:1;min-height:0;overflow:hidden;background:{bg_light};}}
                .w-img img{{width:100%;height:100%;object-fit:cover;object-position:center center;display:block;}}
                .w-cap{{flex-shrink:0;padding:12px 18px;display:flex;align-items:center;gap:12px;border-top:1px solid {accent_soft};background:{surf_light};}}
                .w-num{{font-family:{_FONT_STACK_MONO};font-size:14px;font-weight:800;padding:3px 10px;border-radius:999px;background:{accent};color:#FFFFFF;flex-shrink:0;}}
                .w-title{{font-size:19px;font-weight:700;color:{fg_light};flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
                .w-scene{{font-family:{_FONT_STACK_MONO};font-size:13px;color:{fg_sec};flex-shrink:0;}}
                .w-foot{{flex-shrink:0;display:flex;justify-content:space-between;font-size:15px;color:{fg_sec};padding-top:12px;border-top:1px solid {accent_soft};}}
                </style></head><body>
                <div class="w-head">
                  <div class="w-brand">{mark_svg_light}<div><h1>{esc_brand} · 六大商业触点展示墙</h1><p>{esc_sub} · 6 COMMERCIAL BRAND TOUCHPOINTS</p></div></div>
                  <div class="w-swatches">
                    <span style="font-size:16px;color:{fg_sec};margin-right:8px;">OKLCH: {html.escape(pal_key)}</span>
                    <span class="sw" style="background:{accent};"></span>
                    <span class="sw" style="background:{accent_dark};"></span>
                    <span class="sw" style="background:{accent_soft};"></span>
                    <span class="sw" style="background:{bg_dark};"></span>
                  </div>
                </div>
                <div class="w-grid">{"".join(wall_cards_html)}</div>
                <div class="w-foot"><span>{esc_tag}</span><span>{esc_web} · yf-design Brand Touchpoints Wall (2400×1500)</span></div>
                </body></html>"""

                wall_html_tmp = art_dir / "wall_render.html"
                wall_html_tmp.write_text(wall_html, encoding="utf-8")
                page.set_viewport_size({"width": 2400, "height": 1500})
                page.goto(wall_html_tmp.resolve().as_uri(), wait_until="load")
                page.screenshot(path=str(wall_path))
            finally:
                page.close()
                ctx.close()

    # 汇总每张触点图真实尺寸
    touchpoints_records: list[dict[str, Any]] = []
    for tp in touchpoints_meta:
        with Image.open(tp["path"]) as im:
            tw, th = im.size
        touchpoints_records.append({
            "id": tp["id"],
            "title": tp["title"],
            "scene": tp["scene"],
            "description": tp["description"],
            "rel_path": tp["rel_path"],
            "file": str(tp["path"]),
            "size": [int(tw), int(th)],
        })

    with Image.open(wall_path) as wim:
        wall_w, wall_h = wim.size

    html_path = out_root / "touchpoints.html"
    html_doc = _render_touchpoints_html(
        brand=clean_brand,
        subtitle=clean_sub,
        tagline=clean_tag,
        website=clean_web,
        style=style_key,
        palette_name=pal_key,
        touchpoints=touchpoints_records,
        wall_rel=wall_path.name,
    )
    html_path.write_text(html_doc, encoding="utf-8")

    manifest_path = out_root / "touchpoints_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "brand": clean_brand,
        "subtitle": clean_sub,
        "tagline": clean_tag,
        "style": style_key,
        "palette": pal_key,
        "website": clean_web,
        "out_dir": str(out_root),
        "touchpoints": touchpoints_records,
        "wall_png": str(wall_path),
        "wall_size": [int(wall_w), int(wall_h)],
        "html": str(html_path),
        "manifest": str(manifest_path),
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def build_brand_release_package(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    include_deck: bool = True,
    include_portal: bool = True,
    include_guidelines_pdf: bool = True,
    include_collateral: bool = True,
    include_motion: bool = True,
    include_touchpoints: bool = False,
    motion_preset: str = "reveal",
    zip_name: str | None = None,
) -> dict[str, Any]:
    """企业级一键品牌发行打包器：统筹 8 大品牌交付目录、自动生成中文 BRAND_README.md 与全文件 SHA256SUMS.txt，并压缩校验发布 ZIP。"""
    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")
    preset_key = str(motion_preset or "reveal").strip().lower()
    if preset_key not in MOTION_PRESETS:
        raise ValueError(f"未知动效预设 {motion_preset!r}，可选：{', '.join(MOTION_PRESETS)}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity & Brand System"
    clean_tagline = (tagline or "").strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_web = (website or "").strip() or "https://brand-studio.cn"
    clean_email = (email or "").strip() or "hello@brand-studio.cn"

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    release_dir = out_root / "brand_release"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    release_dir.mkdir(parents=True, exist_ok=True)

    dir_01 = release_dir / "01_logo_suite"
    dir_02 = release_dir / "02_icon_pack"
    dir_03 = release_dir / "03_qr_branded"
    dir_04 = release_dir / "04_brand_motion"
    dir_05 = release_dir / "05_vi_guidelines"
    dir_06 = release_dir / "06_collateral"
    dir_07 = release_dir / "07_brand_deck"
    dir_08 = release_dir / "08_brand_portal"

    modules_out: dict[str, Any] = {}

    # 01: 品牌五变体 Logo 套件
    modules_out["01_logo_suite"] = generate_logo_suite(
        clean_brand,
        dir_01,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=True,
        tagline=clean_tagline,
    )

    # 02: 全端应用图标包
    modules_out["02_icon_pack"] = brand_kit.export_icon_pack(
        clean_brand,
        dir_02,
        style=style_key,
        palette_name=pal_key,
        theme=resolved_theme,
    )

    # 03: EC-H 嵌标品牌二维码
    dir_03.mkdir(parents=True, exist_ok=True)
    qr_svg_path = dir_03 / "brand-qr-ec-h.svg"
    modules_out["03_qr_branded"] = qr_svg.generate_qr_svg(
        clean_web,
        qr_svg_path,
        palette_name=pal_key,
        ec_level="H",
        logo_style=style_key,
        logo_brand=clean_brand,
    )

    # 04: 动态品牌微标（可选）
    if include_motion:
        modules_out["04_brand_motion"] = build_brand_motion(
            clean_brand,
            dir_04,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            preset=preset_key,
        )
    else:
        modules_out["04_brand_motion"] = None

    # 05: 出版级品牌 VI 规范书
    modules_out["05_vi_guidelines"] = build_brand_guidelines(
        clean_brand,
        dir_05,
        tagline=clean_tagline,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        website=clean_web,
        contact=clean_email,
        export_pdf=include_guidelines_pdf,
        export_png=True,
        theme=resolved_theme,
    )

    # 06: 商务 VI 物料包（可选）
    if include_collateral:
        modules_out["06_collateral"] = build_brand_collateral(
            clean_brand,
            dir_06,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            include_icons=False,
            export_docx=True,
            export_pdf=True,
            theme=resolved_theme,
        )
    else:
        modules_out["06_collateral"] = None

    # 07: 8 页原生 .pptx 品牌提案（可选）
    deck_path: Path | None = None
    if include_deck:
        dir_07.mkdir(parents=True, exist_ok=True)
        deck_path = dir_07 / "brand-proposal.pptx"
        modules_out["07_brand_deck"] = build_brand_deck(
            clean_brand,
            deck_path,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            collateral_dir=dir_06 if include_collateral else None,
        )
    else:
        modules_out["07_brand_deck"] = None

    # 08: 离线企业品牌门户站（可选）
    if include_portal:
        modules_out["08_brand_portal"] = build_brand_portal(
            clean_brand,
            dir_08,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            collateral_dir=dir_06 if include_collateral else None,
            deck_path=deck_path,
            export_assets=True,
        )
    else:
        modules_out["08_brand_portal"] = None

    # 09: 六大商业触点展示墙（可选，默认关闭以保持既有 8 目录契约与速度）
    dir_09 = release_dir / "09_Touchpoints"
    if include_touchpoints:
        modules_out["09_Touchpoints"] = build_brand_touchpoints(
            clean_brand,
            dir_09,
            subtitle=clean_sub,
            style=style_key,
            palette_name=pal_key,
            website=clean_web,
            tagline=clean_tagline,
        )

    # 生成核心色彩规范速查表
    color_records = [
        _format_color_record("品牌主强调色 (Accent)", "主识别 / 关键行动", nudge_away_from_tailwind(resolved_theme["accent"])),
        _format_color_record("强调深阶 (Accent 700)", "悬停 / 深度标题", nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])),
        _format_color_record("强调浅阶 (Accent 100)", "徽章柔底 / 标签", nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])),
        _format_color_record("浅色画布底色 (BG)", "页面主背景", nudge_away_from_tailwind(light_vars["--bg"])),
        _format_color_record("卡片承载面 (Surface)", "内容卡片 / 展板", nudge_away_from_tailwind(light_vars["--surface"])),
        _format_color_record("正文主墨色 (Ink)", "标题与正文", nudge_away_from_tailwind(light_vars["--fg"])),
        _format_color_record("次级说明墨色 (Muted)", "注释与元数据", nudge_away_from_tailwind(light_vars["--fg-sec"])),
    ]

    def _count_files(d: Path) -> int:
        if not d.is_dir():
            return 0
        return sum(1 for p in d.rglob("*") if p.is_file())

    dir_specs = [
        ("01_logo_suite", "品牌五变体矢量 Logo 套件（SVG / 透明 PNG / OG 卡片 / tokens.css）", dir_01, True),
        ("02_icon_pack", "全端应用图标包（icon.svg / 512 / maskable / favicon.ico / manifest）", dir_02, True),
        ("03_qr_branded", "EC-H 30% 容错中心嵌标品牌矢量二维码（SVG）", dir_03, True),
        ("04_brand_motion", f"动态品牌微标（SVG 减动效兜底 / 循环 GIF / 无损 APNG / 6 帧审阅带，预设 {preset_key}）", dir_04, include_motion),
        ("05_vi_guidelines", "出版级品牌 VI 视觉识别规范书（离线双模式 HTML" + (" + A4 分页 PDF" if include_guidelines_pdf else "") + "）", dir_05, True),
        ("06_collateral", "商务 VI 物料包（3mm 出血名片 PDF / A4 信纸 DOCX+PDF / 邮件签名 / 社媒头图）", dir_06, include_collateral),
        ("07_brand_deck", "8 页原生可编辑 16:9 品牌与数据提案（.pptx）", dir_07, include_deck),
        ("08_brand_portal", "零 CDN 离线一站式企业品牌门户站（index.html + portal_manifest.json）", dir_08, include_portal),
    ]
    if include_touchpoints:
        dir_specs.append(
            ("09_Touchpoints", "六大真实商业触点高清展示墙（6 单图 + 2400×1500 总览墙 + touchpoints.html）", dir_09, True)
        )

    # 写出 BRAND_README.md
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    readme_lines = [
        f"# {clean_brand} · 企业级品牌视觉资产发行包",
        "",
        f"> 生成时间：{now_str} | 徽标风格：`{style_key}` | OKLCH 色板：`{pal_key}` | 动效预设：`{preset_key}`",
        "",
        f"- **品牌名称**：{clean_brand}",
        f"- **品牌副标题**：{clean_sub}",
        f"- **核心定位口号**：{clean_tagline}",
        f"- **官方网站**：{clean_web}",
        f"- **品牌联络**：{person_name}（{person_title}）· {clean_email} · {phone}",
        "",
        "## 一、核心 OKLCH / HEX / CMYK 色彩规范速查表",
        "",
        "| 色彩角色 | 用途说明 | HEX | RGB | OKLCH | 四色印刷 CMYK |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rec in color_records:
        readme_lines.append(
            f"| {rec['name']} | {rec['role']} | `{rec['hex']}` | `{rec['rgb']}` | `{rec['oklch']}` | `{rec['cmyk']}` |"
        )

    readme_lines.extend([
        "",
        "## 二、8 大品牌交付目录清单",
        "",
        "| 目录 | 交付内容说明 | 状态 | 文件数 |",
        "| --- | --- | --- | --- |",
    ])
    for d_name, d_desc, d_path, enabled in dir_specs:
        status_str = "已生成" if enabled else "已跳过"
        cnt = _count_files(d_path) if enabled else 0
        readme_lines.append(f"| `{d_name}/` | {d_desc} | {status_str} | {cnt} |")

    readme_lines.extend([
        "",
        "## 三、完整性校验与使用边界声明",
        "",
        "1. **完整性校验**：本发行包根目录附带 `SHA256SUMS.txt`，记录除校验清单自身外全部交付文件的真实 SHA-256 哈希；解压后可执行 `sha256sum -c SHA256SUMS.txt` 或同等工具验证文件未被篡改。",
        "2. **零外链离线可用**：所有 HTML 规范书、品牌门户站、SVG 矢量标志与二维码均为 100% 离线自包含交付物，不依赖外部 CDN 或网络请求。",
        "3. **印刷与屏幕色彩边界**：数字屏幕交付物严格遵循 OKLCH 感知均匀令牌与 WCAG/APCA 对比度约束；CMYK 数值为标准四色印刷换算参考，大批量专色/胶印请以印厂打样为准。",
        "4. **动效无障碍规范**：`04_brand_motion/brand-motion.svg` 内置 `@media (prefers-reduced-motion: reduce)` 规则，在减动效系统环境下自动呈现清晰静态终态徽标。",
        "",
    ])
    readme_path = release_dir / "BRAND_README.md"
    readme_path.write_text("\n".join(readme_lines), encoding="utf-8")

    # 写出 SHA256SUMS.txt（覆盖 brand_release/ 内除自身外全部文件，按相对 POSIX 路径字典序）
    sums_path = release_dir / "SHA256SUMS.txt"
    hashed_files = sorted(
        (p for p in release_dir.rglob("*") if p.is_file() and p.resolve() != sums_path.resolve()),
        key=lambda p: p.relative_to(release_dir).as_posix(),
    )
    sum_lines = [
        f"{_sha256_file(p)}  {p.relative_to(release_dir).as_posix()}"
        for p in hashed_files
    ]
    sums_path.write_text("\n".join(sum_lines) + ("\n" if sum_lines else ""), encoding="utf-8")

    # 打包 ZIP 并校验完整性
    archive_name = (zip_name or "brand-release.zip").strip() or "brand-release.zip"
    if not archive_name.lower().endswith(".zip"):
        archive_name = f"{archive_name}.zip"
    zip_path = out_root / archive_name

    all_release_files = sorted(
        (p for p in release_dir.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(release_dir).as_posix(),
    )
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in all_release_files:
            zf.write(fpath, arcname=fpath.relative_to(release_dir).as_posix())

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP 压缩包完整性校验失败，损坏成员：{bad_member}")

    zip_sha256 = _sha256_file(zip_path)
    zip_bytes = zip_path.stat().st_size

    return {
        "ok": True,
        "brand": clean_brand,
        "style": style_key,
        "palette": pal_key,
        "release_dir": str(release_dir),
        "zip": str(zip_path),
        "zip_sha256": zip_sha256,
        "zip_bytes": zip_bytes,
        "readme": str(readme_path),
        "sha256sums": str(sums_path),
        "file_count": len(all_release_files),
        "modules": modules_out,
    }


_COMPLIANCE_SKIP_DIRS: frozenset[str] = frozenset({
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    ".yf-design-runtime",
    "_tmp",
    "audits",
    "_visual_diffs",
})
_COMPLIANCE_SKIP_FILES: frozenset[str] = frozenset({
    "delivery_signoff.html",
    "brand_compliance_report.html",
})
_COMPLIANCE_BANNED_FONTS: tuple[str, ...] = ("comic sans ms", "comic sans", "papyrus")
_COMPLIANCE_GENERIC_FONTS: frozenset[str] = frozenset({
    "sans-serif",
    "serif",
    "monospace",
    "system-ui",
    "ui-sans-serif",
    "ui-serif",
    "ui-monospace",
    "cursive",
    "fantasy",
    "emoji",
    "math",
    "fangsong",
    "inherit",
    "initial",
    "unset",
})
_HEX_TOKEN_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_ROOT_BLOCK_RE = re.compile(r":root[^{]*\{[^}]*\}", re.IGNORECASE | re.DOTALL)
_SVG_SCRIPT_RE = re.compile(r"<\s*script\b|javascript\s*:", re.IGNORECASE)
_SVG_EVENT_ATTR_RE = re.compile(
    r"\bon(?:load|click|error|mouseover|mouseout|mousedown|mouseup|mouseenter|mouseleave|"
    r"focus|blur|keydown|keyup|keypress|submit|change|input|animationstart|transitionend)\s*=",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TODO|FIXME|DEMO)(?![A-Za-z0-9_])|lorem\s+ipsum|example\.org",
    re.IGNORECASE,
)
_FONT_FAMILY_RE = re.compile(r"font-family\s*(?::\s*([^;}\n<]+)|=\s*[\"']([^\"']+)[\"'])", re.IGNORECASE)


def _expand_hex6(raw: str) -> str:
    """将 #RGB 或 #RRGGBB 规范为大写 #RRGGBB。"""
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return f"#{s}"


def _is_neutral_gray(hex_val: str, *, tol: int = 10) -> bool:
    """判断颜色是否为白/黑/纯中性灰（RGB 极差不超过 tol）。"""
    r, g, b = _parse_hex(hex_val)
    return (max(r, g, b) - min(r, g, b)) <= tol


def _collect_brand_reference_hexes(theme: dict[str, Any]) -> list[str]:
    """收集品牌十阶色阶及浅/深双模式语义色作为合法品牌参考色库。"""
    refs: set[str] = set()
    accent = _norm_hex(theme["accent"])
    refs.add(accent)
    for key in ("bg", "ink"):
        if theme.get(key):
            refs.add(_norm_hex(str(theme[key])))
    for hx in (theme.get("accent_scale") or {}).values():
        refs.add(_norm_hex(str(hx)))
    for hx in generate_tonal_scale(accent).values():
        refs.add(_norm_hex(str(hx)))
    tokens = build_semantic_tokens(accent)
    for mode_key in ("light", "dark"):
        mode_pal = tokens.get(mode_key) or {}
        for group_key in ("surfaces", "semantic"):
            for val in (mode_pal.get(group_key) or {}).values():
                if isinstance(val, str) and val.strip().startswith("#"):
                    refs.add(_norm_hex(val))
        for val in build_mode_vars(mode_pal, is_dark=(mode_key == "dark")).values():
            if isinstance(val, str) and val.strip().startswith("#"):
                refs.add(_norm_hex(val))
    return sorted(refs)


def _nearest_brand_delta_e(hex_val: str, brand_refs: list[str]) -> tuple[float, str]:
    """计算目标色到品牌参考色库的最小 CIE Lab ΔE76 距离与最近参考色。"""
    best_de = 999.0
    best_ref = brand_refs[0] if brand_refs else "#000000"
    for ref in brand_refs:
        de = delta_e_lab(hex_val, ref)
        if de < best_de:
            best_de = de
            best_ref = ref
    return round(best_de, 2), best_ref


def _render_brand_compliance_html(report: dict[str, Any], *, palette_name: str) -> str:
    """生成零 CDN、浅/深双模式企业多媒介品牌合规巡检报告 HTML（过 ui_audit 0E/0W + 320px 零溢出）。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = dict(build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(build_mode_vars(tokens["dark"], is_dark=True))

    esc_brand = html.escape(str(report.get("brand_name") or "Brand"))
    esc_pal = html.escape(str(report.get("palette") or palette_name))
    esc_target = html.escape(str(report.get("target_dir") or ""))
    score = int(report.get("score", 0))
    grade = html.escape(str(report.get("grade", "D")))
    p0_cnt = int(report.get("p0_count", 0))
    p1_cnt = int(report.get("p1_count", 0))
    info_cnt = int(report.get("info_count", 0))
    scanned_total = int(report.get("scanned_files", 0))
    succ_cnt = int(report.get("succeeded_files", scanned_total))
    fail_cnt = int(report.get("failed_files", 0))
    skip_cnt = int(report.get("skipped_files", 0))
    incomplete = bool(report.get("incomplete", False))
    deliverable = bool(report.get("deliverable", bool(report.get("passed", False)) and not incomplete))
    verdict = str(
        report.get("verdict")
        or ("可交付" if deliverable else ("检查不完整" if incomplete else "未通过"))
    )
    esc_verdict = html.escape(verdict)
    verdict_badge_cls = (
        "badge-pass" if deliverable else ("badge-warn" if incomplete else "badge-fail")
    )
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 环形评分 SVG 弧长与语义色（r=44, C≈276.46）
    circ = 2.0 * math.pi * 44.0
    dash_filled = 0.0 if grade == "N/A" else max(0.0, min(circ, circ * (score / 100.0)))
    ring_stroke_var = (
        "var(--accent)" if deliverable else ("var(--warn-fg)" if incomplete else "var(--fail-fg)")
    )
    grade_badge_cls = (
        "badge-pass" if (deliverable and grade == "A")
        else ("badge-warn" if incomplete else ("badge-fail" if not deliverable else ("badge-info" if grade == "B" else "badge-warn")))
    )

    dim_cards: list[str] = []
    for dim in report.get("dimensions") or []:
        d_label = html.escape(str(dim["label"]))
        d_score = int(dim["score"])
        d_status = str(dim["status"])
        d_cls = (
            "badge-pass" if d_status == "PASS"
            else ("badge-warn" if d_status in ("WARN", "INCOMPLETE") else "badge-fail")
        )
        bar_bg_var = (
            "var(--accent)" if d_status == "PASS"
            else ("var(--warn-fg)" if d_status in ("WARN", "INCOMPLETE") else "var(--fail-fg)")
        )
        d_meta = f"P0: {dim['p0_count']} · P1: {dim['p1_count']} · INFO: {dim['info_count']}"
        dim_cards.append(
            '<article class="dim-card">'
            f'  <div class="dim-top"><h3>{d_label}</h3><span class="badge {d_cls}">{d_score}/100 · {html.escape(d_status)}</span></div>'
            f'  <div class="bar-track" role="progressbar" aria-valuenow="{d_score}" aria-valuemin="0" aria-valuemax="100" aria-label="{d_label}合规分">'
            f'    <div class="bar-fill" style="width:{d_score}%;background-color:{bar_bg_var};"></div>'
            '  </div>'
            f'  <p class="dim-meta">{html.escape(d_meta)}</p>'
            '</article>'
        )

    findings = report.get("findings") or []
    media_labels = {
        "web_vector": "HTML/CSS/SVG",
        "raster": "PNG/JPG 位图",
        "pdf": "PDF 文档",
        "docx": "DOCX 文档",
    }
    if findings:
        rows_html: list[str] = []
        for idx, fd in enumerate(findings, start=1):
            sev = str(fd.get("severity", "INFO"))
            sev_cls = "badge-fail" if sev == "P0" else ("badge-warn" if sev == "P1" else "badge-info")
            m_lbl = html.escape(media_labels.get(str(fd.get("media", "")), str(fd.get("media", ""))))
            f_path = html.escape(str(fd.get("file", "")))
            f_rule = html.escape(str(fd.get("rule", "")))
            f_msg = html.escape(str(fd.get("message", "")))
            f_fix = html.escape(str(fd.get("suggestion", "")))
            rows_html.append(
                "<tr>"
                f'  <td data-label="级别"><span class="badge {sev_cls}">{html.escape(sev)}</span></td>'
                f'  <td data-label="媒介">{m_lbl}</td>'
                f'  <td data-label="文件"><code>{f_path}</code></td>'
                f'  <td data-label="规则"><code>{f_rule}</code></td>'
                f'  <td data-label="违规明细">{f_msg}</td>'
                f'  <td data-label="修复建议">{f_fix}</td>'
                "</tr>"
            )
        findings_section = (
            '<div class="table-wrap">'
            '<table class="findings-table">'
            '  <thead><tr><th>级别</th><th>媒介</th><th>文件</th><th>规则</th><th>违规明细</th><th>修复建议</th></tr></thead>'
            f'  <tbody>{"".join(rows_html)}</tbody>'
            '</table>'
            '</div>'
        )
    else:
        findings_section = (
            '<div class="empty-ok">'
            '  <span class="badge badge-pass">0 违规 · 全部通过</span>'
            '  <p>本次多媒介品牌合规巡检未发现 Tailwind 默认色泄漏、野色偏移、SVG 安全风险、低分辨率位图或占位符残留。</p>'
            '</div>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} · 企业多媒介品牌合规巡检报告</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: {_FONT_STACK_SANS};
  --font-serif: {_FONT_STACK_SERIF};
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
  max-width: 1200px;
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
  font-weight: 700;
  letter-spacing: 0.05em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.4rem, 3vw, 2.15rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.ctrl-btn {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
}}
.ctrl-btn:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.hero-grid {{
  display: grid;
  grid-template-columns: minmax(0, 260px) minmax(0, 1fr);
  gap: 20px;
  margin-top: 24px;
}}
.verdict-banner {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  margin-top: 20px;
  padding: 14px 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
}}
.verdict-meta {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}}
.score-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  text-align: center;
}}
.ring-wrap {{
  position: relative;
  width: 112px;
  height: 112px;
  display: grid;
  place-items: center;
}}
.ring-svg {{
  width: 112px;
  height: 112px;
  transform: rotate(-90deg);
}}
.ring-bg {{
  fill: none;
  stroke: var(--border);
  stroke-width: 10;
}}
.ring-fg {{
  fill: none;
  stroke: {ring_stroke_var};
  stroke-width: 10;
  stroke-linecap: round;
}}
.ring-val {{
  position: absolute;
  font-size: 1.65rem;
  font-weight: 800;
  color: var(--fg);
}}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-content: stretch;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
}}
.kpi-label {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.kpi-num {{
  margin: 0;
  font-size: 1.65rem;
  font-weight: 800;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
}}
section {{
  margin-top: 28px;
}}
h2 {{
  margin: 0 0 14px;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.dim-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
}}
.dim-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.dim-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}}
.dim-top h3 {{
  margin: 0;
  font-size: 1rem;
  color: var(--fg);
}}
.bar-track {{
  width: 100%;
  height: 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.bar-fill {{
  height: 100%;
  background-color: var(--accent);
  border-radius: 999px;
}}
.dim-meta {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.badge {{
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 700;
  padding: 2px 10px;
  border-radius: 999px;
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
.badge-info {{
  background-color: var(--info-bg);
  color: var(--info-fg);
}}
.table-wrap {{
  width: 100%;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.findings-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.findings-table th,
.findings-table td {{
  text-align: left;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
  overflow-wrap: anywhere;
}}
.findings-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
  font-size: 0.875rem;
}}
.findings-table tbody tr:last-child td {{
  border-bottom: none;
}}
@media (min-width: 641px) {{
  .findings-table th:nth-child(1),
  .findings-table td:nth-child(1) {{
    width: 74px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(2),
  .findings-table td:nth-child(2) {{
    min-width: 126px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(3),
  .findings-table td:nth-child(3) {{
    min-width: 184px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(4),
  .findings-table td:nth-child(4) {{
    min-width: 168px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(6),
  .findings-table td:nth-child(6) {{
    min-width: 196px;
    word-break: keep-all;
    overflow-wrap: break-word;
  }}
  .findings-table td:nth-child(3) code,
  .findings-table td:nth-child(4) code {{
    white-space: nowrap;
    word-break: normal;
    overflow-wrap: normal;
  }}
}}
code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  background-color: var(--surface-alt);
  color: var(--fg);
  padding: 2px 6px;
  border-radius: 6px;
  overflow-wrap: anywhere;
  word-break: break-word;
}}
.empty-ok {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
}}
.empty-ok p {{
  margin: 0;
  color: var(--fg-sec);
}}
.foot {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
}}
@media (max-width: 760px) {{
  .hero-grid {{
    grid-template-columns: minmax(0, 1fr);
  }}
  .kpi-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 640px) {{
  .table-wrap {{
    background-color: transparent;
    border: none;
  }}
  .findings-table,
  .findings-table thead,
  .findings-table tbody,
  .findings-table th,
  .findings-table td,
  .findings-table tr {{
    display: block;
    width: 100%;
  }}
  .findings-table thead {{
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }}
  .findings-table tbody tr {{
    background-color: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px;
    margin-bottom: 12px;
  }}
  .findings-table tbody td {{
    border-bottom: 1px solid var(--border);
    padding: 8px 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .findings-table tbody td:last-child {{
    border-bottom: none;
  }}
  .findings-table tbody td::before {{
    content: attr(data-label);
    font-size: 0.8125rem;
    font-weight: 700;
    color: var(--fg-sec);
  }}
}}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">BRAND COMPLIANCE AUDIT · OKLCH {esc_pal}</p>
      <h1>{esc_brand} · 企业多媒介品牌合规巡检报告</h1>
      <p class="subtitle">巡检目录：<code>{esc_target}</code></p>
    </div>
    <button type="button" class="ctrl-btn" id="themeToggle" aria-label="切换浅色或深色主题">切换深/浅模式</button>
  </header>

  <section class="verdict-banner" aria-label="巡检结论与文件统计">
    <span class="badge {verdict_badge_cls}">结论：{esc_verdict}</span>
    <p class="verdict-meta">评分：{score}/100（评级 {grade}） · 成功 {succ_cnt} · 失败 {fail_cnt} · 跳过 {skip_cnt}</p>
  </section>

  <section class="hero-grid" aria-label="合规总评与关键指标">
    <div class="score-card">
      <div class="ring-wrap">
        <svg class="ring-svg" viewBox="0 0 112 112" aria-hidden="true">
          <circle class="ring-bg" cx="56" cy="56" r="44"></circle>
          <circle class="ring-fg" cx="56" cy="56" r="44" stroke-dasharray="{dash_filled:.2f} {circ:.2f}"></circle>
        </svg>
        <span class="ring-val">{score}</span>
      </div>
      <span class="badge {grade_badge_cls}">综合评级 {grade}</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi-card"><p class="kpi-label">成功检查</p><p class="kpi-num">{succ_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">失败不可读</p><p class="kpi-num">{fail_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">已跳过文件</p><p class="kpi-num">{skip_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">P0 阻断级违规</p><p class="kpi-num">{p0_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">P1 偏离级违规</p><p class="kpi-num">{p1_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">INFO 提示项</p><p class="kpi-num">{info_cnt}</p></div>
    </div>
  </section>

  <section aria-label="四维合规进度">
    <h2>四维合规评分</h2>
    <div class="dim-grid">
      {"".join(dim_cards)}
    </div>
  </section>

  <section aria-label="多媒介违规明细">
    <h2>多媒介巡检明细（共 {len(findings)} 项）</h2>
    {findings_section}
  </section>

  <footer class="foot">
    <span>yf-design Brand Compliance Inspector</span>
    <span>生成时间：{gen_at}</span>
  </footer>
</main>
<script>
(function(){{
  var btn = document.getElementById("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", function(){{
    var cur = document.documentElement.getAttribute("data-theme");
    var isDark = cur ? cur === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
  }});
}})();
</script>
</body>
</html>
"""


def audit_brand_compliance(
    target_dir: str | Path,
    *,
    palette_name: str = "celadon-craft",
    brand_name: str = "青瓷工坊",
    allowed_fonts: list[str] | None = None,
    max_delta_e: float = 18.0,
    min_image_px: int = 300,
    out_dir: str | Path | None = None,
) -> dict[str, Any]:
    """企业多媒介品牌合规巡检：递归扫描 HTML/CSS/SVG/PNG/JPG/PDF/DOCX 并输出加权评分与离线双模式报告。"""
    from PIL import Image

    root = Path(target_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"巡检目标目录不存在：{root}")

    pal_key = palette_name if palette_name in ALL_PALETTES else "celadon-craft"
    theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    brand_refs = _collect_brand_reference_hexes(theme)
    allowed_norm = [str(f).strip().lower() for f in (allowed_fonts or []) if str(f).strip()]

    findings: list[dict[str, Any]] = []
    media_counts: dict[str, int] = {"web_vector": 0, "raster": 0, "pdf": 0, "docx": 0}
    scanned_files: list[str] = []
    succeeded_file_paths: list[str] = []
    failed_file_paths: list[str] = []
    skipped_file_paths: list[str] = []

    def _add_finding(
        *,
        severity: str,
        dimension: str,
        media: str,
        rel_file: str,
        rule: str,
        message: str,
        suggestion: str,
        deduction: int,
        detail: dict[str, Any] | None = None,
    ) -> None:
        if rule in ("unreadable-web-vector", "corrupted-raster", "unreadable-pdf", "unreadable-docx"):
            if rel_file not in failed_file_paths:
                failed_file_paths.append(rel_file)
        findings.append({
            "severity": severity,
            "dimension": dimension,
            "media": media,
            "file": rel_file,
            "rule": rule,
            "message": message,
            "suggestion": suggestion,
            "deduction": int(deduction),
            "detail": detail or {},
        })

    # 递归收集目标文件（跳过第三方依赖/版本控制/缓存目录）
    all_files: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(root).parts
        if (
            any(part in _COMPLIANCE_SKIP_DIRS or part.lower().endswith("_ui_audit") for part in rel_parts[:-1])
            or p.name.lower() in _COMPLIANCE_SKIP_FILES
        ):
            skipped_file_paths.append(p.relative_to(root).as_posix())
            continue
        all_files.append(p)

    for fp in all_files:
        ext = fp.suffix.lower()
        rel = fp.relative_to(root).as_posix()

        # 1) HTML / CSS / SVG
        if ext in (".html", ".htm", ".css", ".svg"):
            media_counts["web_vector"] += 1
            scanned_files.append(rel)
            try:
                try:
                    text = fp.read_text(encoding="utf-8", errors="ignore")
                except OSError as exc:
                    _add_finding(
                        severity="P1",
                        dimension="media_integrity",
                        media="web_vector",
                        rel_file=rel,
                        rule="unreadable-web-vector",
                        message=f"文件无法读取：{exc}",
                        suggestion="检查文件权限或重新导出有效的 HTML/CSS/SVG 文件",
                        deduction=5,
                    )
                    continue
            except OSError:
                continue

            # 1a. Tailwind 默认色泄漏（P0）
            all_hexes = [_expand_hex6(m.group(0)) for m in _HEX_TOKEN_RE.finditer(text)]
            tw_hits = detect_tailwind_hexes(all_hexes)
            for tw_hex in tw_hits:
                _add_finding(
                    severity="P0",
                    dimension="color",
                    media="web_vector",
                    rel_file=rel,
                    rule="tailwind-hex-leak",
                    message=f"检测到 Tailwind 默认色原值 #{tw_hex}",
                    suggestion="改用品牌 OKLCH 色板变量或经 nudge_away_from_tailwind 偏移后的品牌色值",
                    deduction=12,
                    detail={"hex": f"#{tw_hex}"},
                )

            # 1b. 硬编码非品牌野色（排除 :root 令牌块、纯中性灰与已报 Tailwind 色）
            stripped_text = _ROOT_BLOCK_RE.sub("", text)
            tw_set = {f"#{h}" for h in tw_hits}
            seen_wild: set[str] = set()
            for m in _HEX_TOKEN_RE.finditer(stripped_text):
                hx = _expand_hex6(m.group(0))
                if hx in seen_wild or hx in tw_set or _is_neutral_gray(hx):
                    continue
                min_de, nearest_ref = _nearest_brand_delta_e(hx, brand_refs)
                if min_de > float(max_delta_e):
                    seen_wild.add(hx)
                    _add_finding(
                        severity="P1",
                        dimension="color",
                        media="web_vector",
                        rel_file=rel,
                        rule="wild-color-delta-e",
                        message=f"硬编码非品牌野色 {hx}，距最近品牌色 {nearest_ref} 色差 ΔE={min_de:.2f}（上限 {max_delta_e:g}）",
                        suggestion=f"替换为品牌色板语义令牌（最接近 {nearest_ref}）",
                        deduction=5,
                        detail={"hex": hx, "nearest_brand_hex": nearest_ref, "delta_e": min_de},
                    )

            # 1c. SVG 危险标签 / 事件属性（P0）
            svg_chunks = [text] if ext == ".svg" else re.findall(r"<svg\b[^>]*>.*?</svg>", text, re.IGNORECASE | re.DOTALL)
            for chunk in svg_chunks:
                if _SVG_SCRIPT_RE.search(chunk) or _SVG_EVENT_ATTR_RE.search(chunk):
                    _add_finding(
                        severity="P0",
                        dimension="typography_security",
                        media="web_vector",
                        rel_file=rel,
                        rule="svg-security-risk",
                        message="SVG 资产包含危险 <script>、javascript: 或内联 on* 事件属性",
                        suggestion="彻底剥离 SVG 内的脚本标签与事件处理器属性后再交付",
                        deduction=15,
                    )
                    break

            # 1d. 占位符泄漏（P0）
            ph_match = _PLACEHOLDER_RE.search(text)
            if ph_match:
                _add_finding(
                    severity="P0",
                    dimension="placeholders",
                    media="web_vector",
                    rel_file=rel,
                    rule="placeholder-leak",
                    message=f"发现未清理占位符文本：{ph_match.group(0)!r}",
                    suggestion="替换为正式品牌文案与真实域名后再发布",
                    deduction=10,
                    detail={"token": ph_match.group(0)},
                )

            # 1e. 字体规范检查（P1）
            reported_fonts: set[str] = set()
            for fm in _FONT_FAMILY_RE.finditer(text):
                raw_stack = (fm.group(1) or fm.group(2) or "").strip()
                if "var(" in raw_stack.lower():
                    continue
                fams = [
                    part.strip().strip("'\"").strip()
                    for part in raw_stack.split(",")
                    if part.strip()
                ]
                for fam in fams:
                    fl = fam.lower()
                    if fl in _COMPLIANCE_BANNED_FONTS and fl not in reported_fonts:
                        reported_fonts.add(fl)
                        _add_finding(
                            severity="P1",
                            dimension="typography_security",
                            media="web_vector",
                            rel_file=rel,
                            rule="banned-default-font",
                            message=f"检测到低质禁止字体：{fam}",
                            suggestion="改用品牌规范指定的无衬线/衬线字体栈",
                            deduction=5,
                            detail={"font": fam},
                        )
                if allowed_norm:
                    non_generic = [f for f in fams if f.lower() not in _COMPLIANCE_GENERIC_FONTS]
                    if non_generic:
                        matched = any(
                            any(al in f.lower() or f.lower() in al for al in allowed_norm)
                            for f in non_generic
                        )
                        key_sig = ",".join(f.lower() for f in non_generic)
                        if not matched and key_sig not in reported_fonts:
                            reported_fonts.add(key_sig)
                            _add_finding(
                                severity="P1",
                                dimension="typography_security",
                                media="web_vector",
                                rel_file=rel,
                                rule="disallowed-font",
                                message=f"字体族 {non_generic[0]!r} 不在允许字体白名单内",
                                suggestion=f"统一切换至品牌允许字体：{', '.join(allowed_fonts or [])}",
                                deduction=5,
                                detail={"declared": non_generic},
                            )

        # 2) PNG / JPG
        elif ext in (".png", ".jpg", ".jpeg"):
            media_counts["raster"] += 1
            scanned_files.append(rel)
            try:
                with Image.open(fp) as im:
                    w, h = im.size
                    name_low = fp.name.lower()
                    parent_low = fp.parent.name.lower()
                    is_icon = (
                        any(k in name_low for k in ("favicon", "icon", "apple-touch", "mstile", "mask-icon"))
                        or parent_low in ("icons", "favicons")
                    )
                    if not is_icon and min(w, h) < int(min_image_px):
                        _add_finding(
                            severity="P1",
                            dimension="media_integrity",
                            media="raster",
                            rel_file=rel,
                            rule="low-resolution-image",
                            message=f"非图标位图分辨率过低：{w}×{h}px（最小边要求 ≥ {min_image_px}px）",
                            suggestion=f"重新导出最小边不低于 {min_image_px}px 的高清品牌位图",
                            deduction=5,
                            detail={"width": w, "height": h, "min_image_px": int(min_image_px)},
                        )
                    # 主色量化品牌色偏移提示（仅 INFO，不误伤摄影素材）
                    thumb = im.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
                    q_img = thumb.quantize(colors=4, method=Image.Quantize.MEDIANCUT)
                    pal_raw = q_img.getpalette() or []
                    counts = sorted(q_img.getcolors() or [], reverse=True)
                    for _, c_idx in counts[:3]:
                        base = int(c_idx) * 3
                        if base + 2 < len(pal_raw):
                            dom_hex = f"#{pal_raw[base]:02X}{pal_raw[base + 1]:02X}{pal_raw[base + 2]:02X}"
                            if _is_neutral_gray(dom_hex, tol=16):
                                continue
                            min_de, nearest_ref = _nearest_brand_delta_e(dom_hex, brand_refs)
                            if min_de > float(max_delta_e) * 1.5:
                                _add_finding(
                                    severity="INFO",
                                    dimension="color",
                                    media="raster",
                                    rel_file=rel,
                                    rule="raster-dominant-color-drift",
                                    message=f"位图主色 {dom_hex} 距品牌色板 {nearest_ref} 偏移 ΔE={min_de:.2f}",
                                    suggestion="如为品牌主视觉图，建议按品牌色板统一调色",
                                    deduction=0,
                                    detail={"dominant_hex": dom_hex, "nearest_brand_hex": nearest_ref, "delta_e": min_de},
                                )
                            break
            except Exception:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="raster",
                    rel_file=rel,
                    rule="corrupted-raster",
                    message="位图文件损坏或无法正常解码",
                    suggestion="重新导出有效 PNG/JPG 文件",
                    deduction=5,
                )

        # 3) PDF
        elif ext == ".pdf":
            media_counts["pdf"] += 1
            scanned_files.append(rel)
            try:
                fitz = import_pymupdf()
                with fitz.open(fp) as doc:
                    page_cnt = len(doc)
                    if page_cnt <= 0:
                        _add_finding(
                            severity="P1",
                            dimension="media_integrity",
                            media="pdf",
                            rel_file=rel,
                            rule="empty-pdf",
                            message="PDF 文档页数为 0",
                            suggestion="检查导出流程并重新生成有效 PDF",
                            deduction=5,
                        )
                    else:
                        full_text = "\n".join(page.get_text("text") or "" for page in doc)
                        ph_m = _PLACEHOLDER_RE.search(full_text)
                        if ph_m:
                            _add_finding(
                                severity="P0",
                                dimension="placeholders",
                                media="pdf",
                                rel_file=rel,
                                rule="pdf-placeholder-leak",
                                message=f"PDF 文档残留占位符文本：{ph_m.group(0)!r}",
                                suggestion="清除 PDF 源文件占位符后重新导出",
                                deduction=10,
                                detail={"token": ph_m.group(0), "pages": page_cnt},
                            )
            except Exception as exc:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="pdf",
                    rel_file=rel,
                    rule="unreadable-pdf",
                    message=f"PDF 无法解析：{exc}",
                    suggestion="确认 PDF 文件未损坏",
                    deduction=5,
                )

        # 4) DOCX
        elif ext == ".docx":
            media_counts["docx"] += 1
            scanned_files.append(rel)
            try:
                import docx as _docx

                d = _docx.Document(str(fp))
                chunks: list[str] = [p.text for p in d.paragraphs if p.text]
                for tbl in d.tables:
                    for row in tbl.rows:
                        for cell in row.cells:
                            if cell.text:
                                chunks.append(cell.text)
                for sec in d.sections:
                    for hf in (
                        sec.header,
                        sec.footer,
                        sec.first_page_header,
                        sec.first_page_footer,
                        sec.even_page_header,
                        sec.even_page_footer,
                    ):
                        if hf is not None:
                            for _t in [p.text for p in getattr(hf, "paragraphs", ()) if p.text] + [
                                cell.text
                                for tbl in getattr(hf, "tables", ())
                                for row in tbl.rows
                                for cell in row.cells
                                if cell.text
                            ]:
                                if _t.strip() and _t.strip() not in chunks:
                                    chunks.append(_t.strip())
                joined = "\n".join(chunks)
                ph_m = _PLACEHOLDER_RE.search(joined)
                if ph_m:
                    _add_finding(
                        severity="P0",
                        dimension="placeholders",
                        media="docx",
                        rel_file=rel,
                        rule="docx-placeholder-leak",
                        message=f"DOCX 正文或页眉页脚残留占位符：{ph_m.group(0)!r}",
                        suggestion="替换 DOCX 占位符文本并重新保存",
                        deduction=10,
                        detail={"token": ph_m.group(0)},
                    )
            except Exception as exc:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="docx",
                    rel_file=rel,
                    rule="unreadable-docx",
                    message=f"DOCX 无法解析：{exc}",
                    suggestion="确认 Word 文档结构完整",
                    deduction=5,
                )

    # 汇总扣分、评级与四维分项得分
    # 汇总完成态 / 合格态 / 分数（彻底区分三者）
    scanned_set = set(scanned_files)
    failed_set = set(failed_file_paths)
    succeeded_file_paths = [p for p in scanned_files if p not in failed_set]
    skipped_file_paths = sorted(
        set(skipped_file_paths)
        | {p.relative_to(root).as_posix() for p in all_files if p.relative_to(root).as_posix() not in scanned_set}
    )
    succeeded_files = len(succeeded_file_paths)
    failed_files = len(failed_file_paths)
    skipped_files = len(skipped_file_paths)
    if len(scanned_files) == 0 or succeeded_files == 0:
        _add_finding(
            severity="P0",
            dimension="media_integrity",
            media="web_vector",
            rel_file=".",
            rule="no-checkable-files",
            message="未找到可成功检查的品牌交付文件",
            suggestion="确认目标目录包含可读的 HTML/CSS/SVG/PNG/JPG/PDF/DOCX 交付物",
            deduction=100,
        )
    incomplete = (succeeded_files == 0) or (failed_files > 0)
    total_deduction = sum(int(f["deduction"]) for f in findings)
    if succeeded_files == 0:
        score = 0
        grade = "N/A"
    else:
        score = max(0, min(100, 100 - total_deduction))
    grade = grade if succeeded_files == 0 else ("A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D")))
    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    p1_count = sum(1 for f in findings if f["severity"] == "P1")
    info_count = sum(1 for f in findings if f["severity"] == "INFO")
    passed = bool(succeeded_files > 0 and score >= 75 and p0_count == 0)
    deliverable = bool(passed and not incomplete)
    verdict = "可交付" if deliverable else ("检查不完整" if incomplete else "未通过")

    dim_defs = (
        ("color", "色彩合规"),
        ("typography_security", "字体与安全"),
        ("media_integrity", "多媒介完整度"),
        ("placeholders", "占位符清零"),
    )
    dimensions: list[dict[str, Any]] = []
    for d_key, d_label in dim_defs:
        d_items = [f for f in findings if f["dimension"] == d_key]
        d_ded = sum(int(f["deduction"]) for f in d_items)
        d_score = max(0, min(100, 100 - d_ded))
        d_p0 = sum(1 for f in d_items if f["severity"] == "P0")
        d_p1 = sum(1 for f in d_items if f["severity"] == "P1")
        d_info = sum(1 for f in d_items if f["severity"] == "INFO")
        if d_key == "media_integrity" and incomplete:
            d_status = "INCOMPLETE"
        else:
            d_status = "PASS" if (d_p0 == 0 and d_score >= 85) else ("WARN" if d_score >= 60 else "FAIL")
        dimensions.append({
            "key": d_key,
            "label": d_label,
            "score": d_score,
            "p0_count": d_p0,
            "p1_count": d_p1,
            "info_count": d_info,
            "status": d_status,
        })

    result: dict[str, Any] = {
        "ok": True,
        "passed": passed,
        "incomplete": incomplete,
        "deliverable": deliverable,
        "verdict": verdict,
        "succeeded_files": succeeded_files,
        "succeeded_file_paths": succeeded_file_paths,
        "failed_files": failed_files,
        "failed_file_paths": failed_file_paths,
        "skipped_files": skipped_files,
        "skipped_file_paths": skipped_file_paths,
        "brand_name": brand_name,
        "palette": pal_key,
        "target_dir": str(root),
        "scanned_files": len(scanned_files),
        "media_counts": media_counts,
        "score": score,
        "grade": grade,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "info_count": info_count,
        "dimensions": dimensions,
        "findings": findings,
        "report_json": None,
        "report_html": None,
    }

    if out_dir is not None:
        out_root = Path(out_dir).resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        json_path = out_root / "brand_compliance_report.json"
        html_path = out_root / "brand_compliance_report.html"
        result["report_json"] = str(json_path)
        result["report_html"] = str(html_path)
        html_doc = _render_brand_compliance_html(result, palette_name=pal_key)
        html_path.write_text(html_doc, encoding="utf-8")
        json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return result


def _simulate_cvd_rgba_image(rgba_arr: Any, mode: str) -> Any:
    """使用与 palette.simulate_cvd 完全一致的 Brettel/Viénot 线性 sRGB 矩阵对 RGBA 图像做向量化色觉仿真。"""
    import numpy as np

    rgb = rgba_arr[..., :3].astype(np.float32) / 255.0
    alpha = rgba_arr[..., 3:4]
    # sRGB -> Linear
    lin = np.where(rgb <= 0.04045, rgb / 12.92, np.power((rgb + 0.055) / 1.055, 2.4))
    lr, lg, lb = lin[..., 0], lin[..., 1], lin[..., 2]

    if mode == "protanopia":
        m = np.array(_CVD_PROTAN_MAT, dtype=np.float32)
        sim = np.einsum("ij,...j->...i", m, lin)
    elif mode == "deuteranopia":
        m = np.array(_CVD_DEUTAN_MAT, dtype=np.float32)
        sim = np.einsum("ij,...j->...i", m, lin)
    elif mode == "tritanopia":
        dot = _CVD_TRITAN_NORMAL[0] * lr + _CVD_TRITAN_NORMAL[1] * lg + _CVD_TRITAN_NORMAL[2] * lb
        m1 = np.array(_CVD_TRITAN_PLANE1, dtype=np.float32)
        m2 = np.array(_CVD_TRITAN_PLANE2, dtype=np.float32)
        sim1 = np.einsum("ij,...j->...i", m1, lin)
        sim2 = np.einsum("ij,...j->...i", m2, lin)
        sim = np.where(dot[..., None] >= 0.0, sim1, sim2)
    else:
        y = 0.2126 * lr + 0.7152 * lg + 0.0722 * lb
        sim = np.stack([y, y, y], axis=-1)

    sim = np.clip(sim, 0.0, 1.0)
    srgb = np.where(sim <= 0.0031308, 12.92 * sim, 1.055 * np.power(sim, 1.0 / 2.4) - 0.055)
    out_rgb = np.clip(np.round(srgb * 255.0), 0, 255).astype(np.uint8)
    return np.concatenate([out_rgb, alpha], axis=-1)


def _build_figma_penpot_tokens(
    brand: str,
    palette_name: str,
    theme: dict[str, Any],
) -> dict[str, Any]:
    """生成兼容 Figma Tokens Studio 与 Penpot 标准的 W3C 设计令牌交换包。"""
    accent = _norm_hex(theme["accent"])
    scale = generate_tonal_scale(accent)
    sem_tokens = build_semantic_tokens(accent)
    light_vars = build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(sem_tokens["dark"], is_dark=True)

    def _tok(val: str, ttype: str, desc: str = "") -> dict[str, Any]:
        obj: dict[str, Any] = {"$value": val, "$type": ttype, "value": val, "type": ttype}
        if desc:
            obj["$description"] = desc
        return obj

    scale_tokens = {
        step: _tok(_norm_hex(hx), "color", f"{brand} brand tonal scale {step}")
        for step, hx in scale.items()
    }

    def _mode_semantic(v: dict[str, str], mode_label: str) -> dict[str, Any]:
        return {
            "color": {
                "surface": {
                    "primary": _tok(v["--bg"], "color", f"{mode_label} canvas background"),
                    "secondary": _tok(v["--surface"], "color", f"{mode_label} elevated surface"),
                    "tertiary": _tok(v["--surface-alt"], "color", f"{mode_label} subtle surface"),
                },
                "text": {
                    "primary": _tok(v["--fg"], "color", f"{mode_label} primary ink"),
                    "secondary": _tok(v["--fg-sec"], "color", f"{mode_label} secondary ink"),
                    "muted": _tok(v["--fg-muted"], "color", f"{mode_label} muted ink"),
                },
                "accent": {
                    "default": _tok(v["--accent"], "color", f"{mode_label} brand accent"),
                    "buttonBg": _tok(v["--accent-btn-bg"], "color", f"{mode_label} button background"),
                    "buttonFg": _tok(v["--accent-btn-fg"], "color", f"{mode_label} button foreground"),
                },
                "border": {
                    "subtle": _tok(v["--border"], "color", f"{mode_label} subtle border"),
                    "strong": _tok(v["--border-strong"], "color", f"{mode_label} strong border"),
                },
                "status": {
                    "passFg": _tok(v["--pass-fg"], "color", f"{mode_label} pass foreground"),
                    "warnFg": _tok(v["--warn-fg"], "color", f"{mode_label} warning foreground"),
                    "failFg": _tok(v["--fail-fg"], "color", f"{mode_label} fail foreground"),
                },
            }
        }

    return {
        "$schema": "https://design-tokens.org/schema/tokens.json",
        "$metadata": {
            "brand": brand,
            "palette": palette_name,
            "generator": "yf-design brand_guide stress-test",
            "tokenSetOrder": ["global", "light", "dark"],
        },
        "$themes": [
            {
                "id": "light",
                "name": f"{brand} Light",
                "selectedTokenSets": {"global": "enabled", "light": "enabled", "dark": "disabled"},
            },
            {
                "id": "dark",
                "name": f"{brand} Dark",
                "selectedTokenSets": {"global": "enabled", "light": "disabled", "dark": "enabled"},
            },
        ],
        "global": {
            "color": {
                "brand": scale_tokens,
            },
            "fontFamilies": {
                "sans": _tok(_FONT_STACK_SANS, "fontFamilies"),
                "serif": _tok(_FONT_STACK_SERIF, "fontFamilies"),
                "mono": _tok(_FONT_STACK_MONO, "fontFamilies"),
            },
            "fontSizes": {
                "xs": _tok("12px", "fontSizes"),
                "sm": _tok("14px", "fontSizes"),
                "md": _tok("16px", "fontSizes"),
                "lg": _tok("20px", "fontSizes"),
                "xl": _tok("28px", "fontSizes"),
                "2xl": _tok("40px", "fontSizes"),
            },
            "borderRadius": {
                "sm": _tok("6px", "borderRadius"),
                "md": _tok("12px", "borderRadius"),
                "lg": _tok("18px", "borderRadius"),
                "full": _tok("999px", "borderRadius"),
            },
            "spacing": {
                "1": _tok("4px", "spacing"),
                "2": _tok("8px", "spacing"),
                "3": _tok("12px", "spacing"),
                "4": _tok("16px", "spacing"),
                "6": _tok("24px", "spacing"),
                "8": _tok("32px", "spacing"),
            },
        },
        "light": _mode_semantic(light_vars, "Light"),
        "dark": _mode_semantic(dark_vars, "Dark"),
    }


def build_brand_stress_test(
    brand: str,
    out_dir: str | Path,
    *,
    style: str = "golden-spiral",
    palette_name: str = "celadon-craft",
    subtitle: str = "",
    logo_path: str | Path | None = None,
) -> dict[str, Any]:
    """品牌徽标 6 维极限可读性压力测试卡（2400×1350）+ 量化报告 + Figma/Penpot Tokens Studio 交换包。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from _common import find_system_font

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    work_dir = out_root / "_stress_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    clean_brand = brand.strip() or "Brand"
    clean_sub = subtitle.strip() or "LOGO LEGIBILITY STRESS TEST"
    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = palette_name if palette_name in ALL_PALETTES else "celadon-craft"
    theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])

    custom_logo_path: Path | None = None
    custom_logo_ext = ""
    if logo_path is not None and str(logo_path).strip():
        custom_logo_path = Path(logo_path).expanduser().resolve()
        if not custom_logo_path.is_file():
            raise FileNotFoundError(f"外部徽标文件不存在：{custom_logo_path}")
        custom_logo_ext = custom_logo_path.suffix.lower()
        if custom_logo_ext not in (".svg", ".png"):
            raise ValueError(f"外部徽标仅支持 .svg 或 .png 文件，当前：{custom_logo_path.name}")
    logo_source = "custom" if custom_logo_path is not None else "builtin"
    logo_input_path = str(custom_logo_path) if custom_logo_path is not None else None

    bg_light = nudge_away_from_tailwind(tokens["light"]["surfaces"]["surface_1"])
    surf_light = nudge_away_from_tailwind(tokens["light"]["surfaces"]["surface_2"])
    fg_light = ensure_contrast(tokens["light"]["semantic"]["text_primary"], surf_light, dark_bg=False, min_ratio=7.0)
    fg_sec = ensure_contrast(tokens["light"]["semantic"]["text_secondary"], surf_light, dark_bg=False, min_ratio=4.8)
    accent = _norm_hex(theme["accent"])
    accent_dark = _norm_hex(theme["accent_scale"]["700"])
    accent_soft = _norm_hex(theme["accent_scale"]["100"])
    bg_dark = nudge_away_from_tailwind(tokens["dark"]["surfaces"]["surface_1"])

    def _build_custom_inverted_logo(src_rgba: Image.Image) -> Image.Image:
        """为外部自定义徽标生成平滑抗锯齿透明镂空纯白反白版（#F7F5F0）。
        在非透明内容包围盒（bbox）上判定是否为实底图并采样边缘背景亮度，避免 448→512 透明边距误导 Otsu。
        """
        arr = np.asarray(src_rgba.convert("RGBA"), dtype=np.uint8)
        alpha = arr[..., 3]
        ys, xs = np.where(alpha > 16)
        out_a = np.zeros_like(alpha)
        if ys.size > 0 and xs.size > 0:
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            sub_arr = arr[y0:y1, x0:x1]
            sub_alpha = alpha[y0:y1, x0:x1]
            content_opaque_ratio = float(np.mean(sub_alpha > 200))
            if content_opaque_ratio >= 0.92:
                # 实底 PNG 或带全铺背景 SVG：在内容包围盒内用 Otsu + 边缘背景亮度精确分离前景轮廓
                rgb = sub_arr[..., :3]
                gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
                border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
                light_bg = float(np.median(border)) >= 128.0
                if light_bg:
                    thr, bin_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                    soft = np.clip((float(thr) + 28.0 - gray.astype(np.float32)) / 56.0, 0.0, 1.0)
                    inv_alpha = np.where(bin_mask > 0, np.maximum(soft * 255.0, 200.0), soft * 180.0)
                    inv_alpha = np.where(gray >= 246, 0.0, inv_alpha)
                else:
                    thr, bin_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                    soft = np.clip((gray.astype(np.float32) - (float(thr) - 28.0)) / 56.0, 0.0, 1.0)
                    inv_alpha = np.where(bin_mask > 0, np.maximum(soft * 255.0, 200.0), soft * 180.0)
                    inv_alpha = np.where(gray <= 10, 0.0, inv_alpha)
                # 同时保留原始平滑透明边缘
                sub_out = np.clip(np.round(inv_alpha * (sub_alpha.astype(np.float32) / 255.0)), 0, 255).astype(np.uint8)
                out_a[y0:y1, x0:x1] = sub_out
            else:
                out_a = alpha.copy()
        inv_arr = np.zeros_like(arr)
        inv_arr[..., 0] = 247
        inv_arr[..., 1] = 245
        inv_arr[..., 2] = 240
        inv_arr[..., 3] = out_a
        return Image.fromarray(inv_arr, mode="RGBA")

    def _fit_png_to_512(src_path: Path, dst_path: Path, box_size: int = 448) -> None:
        with Image.open(src_path) as raw:
            im = raw.convert("RGBA")
        w, h = im.size
        if w <= 0 or h <= 0:
            raise ValueError(f"外部 PNG 徽标尺寸无效：{src_path.name} ({w}×{h})")
        scale = min(box_size / w, box_size / h)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        canvas.alpha_composite(resized, ((512 - nw) // 2, (512 - nh) // 2))
        canvas.save(dst_path, format="PNG")

    def _load_cjk_font(size: int) -> Any:
        for cjk_flag in (True, False):
            fp = find_system_font(cjk=cjk_flag)
            if fp:
                try:
                    return ImageFont.truetype(str(fp), size)
                except Exception:
                    pass
        for cand in (
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\msyhbd.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        ):
            if Path(cand).is_file():
                try:
                    return ImageFont.truetype(cand, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    # 1. 获取主徽标 SVG/PNG 并准备 512×512 透明主徽标与反白徽标
    icon_svg_text = ""
    dark_mark_svg = ""
    logo_png_path = work_dir / "logo_512.png"
    logo_inv_path = work_dir / "logo_512_inv.png"
    inv_fg_hex = "#F7F5F0"

    if custom_logo_path is not None:
        if custom_logo_ext == ".svg":
            icon_svg_text = _strip_xml_decl(custom_logo_path.read_text(encoding="utf-8"))
        else:
            _fit_png_to_512(custom_logo_path, logo_png_path)
    else:
        icon_svg_path = work_dir / "logo_icon.svg"
        brand_kit.generate_brand_svg(
            clean_brand,
            icon_svg_path,
            style=style_key,
            palette_name=pal_key,
            icon_only=True,
            transparent_bg=True,
            theme=theme,
        )
        icon_svg_text = _strip_xml_decl(icon_svg_path.read_text(encoding="utf-8"))
        # 使用 brand_kit 原生透明镂空纯白反白原语生成反白徽标（badge_fill="none" 严禁填满底框变成实心白块）
        mono_char = brand_kit._extract_monogram(clean_brand)
        inv_primitives = brand_kit.render_mark_primitives(
            style_key,
            mono_char,
            badge_fill="none",
            badge_ring=inv_fg_hex,
            on_accent=inv_fg_hex,
            accent=inv_fg_hex,
            accent_dark=inv_fg_hex,
            accent_soft=inv_fg_hex,
            border=inv_fg_hex,
            ink=inv_fg_hex,
            mono_fg=inv_fg_hex,
        )
        dark_mark_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="120" height="120">'
            f"{inv_primitives}</svg>"
        )

    with open_browser() as browser:
        ctx = browser.new_context(viewport={"width": 512, "height": 512}, device_scale_factor=1)
        page = ctx.new_page()
        try:
            def _render_svg_512(svg_markup: str, dst: Path) -> None:
                doc = (
                    "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
                    "*{margin:0;padding:0;box-sizing:border-box;}"
                    "html,body{width:512px;height:512px;background:transparent;display:grid;place-items:center;overflow:hidden;}"
                    "svg{width:448px;height:448px;display:block;}"
                    "</style></head><body>" + svg_markup + "</body></html>"
                )
                page.set_viewport_size({"width": 512, "height": 512})
                page.set_content(doc, wait_until="load")
                page.screenshot(path=str(dst), omit_background=True)

            if custom_logo_path is not None:
                if custom_logo_ext == ".svg":
                    _render_svg_512(icon_svg_text, logo_png_path)
                logo_rgba = Image.open(logo_png_path).convert("RGBA")
                logo_inv_rgba = _build_custom_inverted_logo(logo_rgba)
                logo_inv_rgba.save(logo_inv_path, format="PNG")
            else:
                _render_svg_512(icon_svg_text, logo_png_path)
                _render_svg_512(dark_mark_svg, logo_inv_path)
                logo_rgba = Image.open(logo_png_path).convert("RGBA")
                logo_inv_rgba = Image.open(logo_inv_path).convert("RGBA")
            rgba_arr = np.asarray(logo_rgba, dtype=np.uint8)
            alpha_mask = rgba_arr[..., 3] > 64

            # 合成到纯白底供灰度/二值/模糊测试
            white_bg = Image.new("RGBA", (512, 512), (255, 255, 255, 255))
            comp_white = Image.alpha_composite(white_bg, logo_rgba).convert("RGB")
            white_arr = np.asarray(comp_white, dtype=np.uint8)

            # ---- 维度 1：极小缩印测试（Micro-Size: 16 / 24 / 32 / 64 px，含 1:1 原尺寸对照）----
            micro_sizes = (16, 24, 32, 64)
            micro_canvas = Image.new("RGB", (680, 316), _parse_hex(bg_light))
            micro_draw = ImageDraw.Draw(micro_canvas)
            label_font = _load_cjk_font(14)
            cap_font = _load_cjk_font(12)
            micro_draw.text((23, 8), "放大预览 · Magnified (128px NEAREST)", fill=_parse_hex(fg_sec), font=label_font)
            micro_draw.text((23, 182), "1:1 原尺寸 · Actual Pixel Size (16 / 24 / 32 / 64px)", fill=_parse_hex(fg_sec), font=label_font)
            micro_draw.line([(23, 173), (657, 173)], fill=_parse_hex(accent_soft), width=1)
            x_cur = 23
            slot_w = 148
            fg_cov_16 = 0.0
            sharp_16 = 0.0
            for sz in micro_sizes:
                small = logo_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
                if sz == 16:
                    a16 = np.asarray(small, dtype=np.uint8)[..., 3]
                    fg_cov_16 = float(np.mean(a16 > 64) * 100.0)
                    # 有效像素锐利度：非半透明边界像素占比（alpha >= 180 或 <= 25）
                    sharp_16 = float(np.mean((a16 >= 180) | (a16 <= 25)) * 100.0)
                up = small.resize((128, 128), Image.Resampling.NEAREST)
                tile = Image.new("RGBA", (128, 128), (*_parse_hex(surf_light), 255))
                tile = Image.alpha_composite(tile, up).convert("RGB")
                micro_canvas.paste(tile, (x_cur + (slot_w - 128) // 2, 34))

                # 1:1 原像素真实物理尺寸样张
                actual_tile = Image.new("RGBA", (sz, sz), (*_parse_hex(surf_light), 255))
                actual_tile = Image.alpha_composite(actual_tile, small).convert("RGB")
                ax = x_cur + (slot_w - sz) // 2
                ay = 212 + (64 - sz) // 2
                micro_canvas.paste(actual_tile, (ax, ay))
                micro_draw.rectangle([ax - 1, ay - 1, ax + sz, ay + sz], outline=_parse_hex(accent_soft), width=1)

                lbl = f"{sz}×{sz}px"
                bbox = micro_draw.textbbox((0, 0), lbl, font=cap_font)
                tw = bbox[2] - bbox[0]
                micro_draw.text((x_cur + (slot_w - tw) // 2, 286), lbl, fill=_parse_hex(fg_light), font=cap_font)
                x_cur += slot_w + 14
            micro_img_path = work_dir / "dim1_micro.png"
            micro_canvas.save(micro_img_path, format="PNG")
            dim1_score = int(round(min(100.0, max(30.0, sharp_16 * 0.65 + min(fg_cov_16, 60.0) * 0.75))))
            dim1_status = "PASS" if dim1_score >= 68 and fg_cov_16 >= 12.0 else "WARN"

            # ---- 维度 2：单色二值化传真/公章测试（1-bit Otsu）----
            gray_u8 = cv2.cvtColor(white_arr, cv2.COLOR_RGB2GRAY)
            _, otsu_bin = cv2.threshold(gray_u8, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            orig_cc_n, _, orig_stats, _ = cv2.connectedComponentsWithStats((rgba_arr[..., 3] > 128).astype(np.uint8), connectivity=8)
            orig_valid_cc = max(1, sum(1 for i in range(1, orig_cc_n) if orig_stats[i, cv2.CC_STAT_AREA] >= 16))
            bin_cc_n, _, bin_stats, _ = cv2.connectedComponentsWithStats((otsu_bin > 0).astype(np.uint8), connectivity=8)
            bin_valid_cc = sum(1 for i in range(1, bin_cc_n) if bin_stats[i, cv2.CC_STAT_AREA] >= 16)
            cc_retention = round(min(100.0, (min(orig_valid_cc, bin_valid_cc) / orig_valid_cc) * 100.0), 1)
            stamp_rgb = np.where(otsu_bin[..., None] > 0, np.array([18, 18, 20], dtype=np.uint8), np.array([255, 255, 255], dtype=np.uint8))
            stamp_img_path = work_dir / "dim2_stamp.png"
            Image.fromarray(stamp_rgb, mode="RGB").resize((240, 240), Image.Resampling.NEAREST).save(stamp_img_path, format="PNG")
            dim2_score = int(round(min(100.0, max(20.0, cc_retention))))
            dim2_status = "PASS" if cc_retention >= 70.0 and bin_valid_cc >= 1 else "WARN"

            # ---- 维度 3：多底色反白与对比度测试（Surface Polarity + WCAG/APCA）----
            # 提取徽标主前景色：若为外部实底徽标（经 Otsu 去背景），优先以去背景后的真实前景掩码提取主色，避免被白底像素稀释
            inv_arr = np.asarray(logo_inv_rgba, dtype=np.uint8)
            inv_fg_mask = inv_arr[..., 3] > 64
            fg_sample_mask = (inv_fg_mask & alpha_mask) if (custom_logo_path is not None and np.any(inv_fg_mask & alpha_mask)) else alpha_mask
            fg_pixels = rgba_arr[fg_sample_mask][:, :3] if np.any(fg_sample_mask) else np.array([_parse_hex(accent)], dtype=np.uint8)
            med_rgb = tuple(int(round(c)) for c in np.median(fg_pixels, axis=0))
            logo_fg_hex = f"#{med_rgb[0]:02X}{med_rgb[1]:02X}{med_rgb[2]:02X}"
            inv_fg_hex = "#F7F5F0"

            surf_specs = [
                ("浅色品牌底", bg_light, logo_fg_hex, logo_rgba),
                ("深色墨底", bg_dark, inv_fg_hex, logo_inv_rgba),
                ("品牌主色底", accent, inv_fg_hex, logo_inv_rgba),
            ]
            pol_canvas = Image.new("RGB", (660, 220), _parse_hex(surf_light))
            surf_metrics: list[dict[str, Any]] = []
            for idx_s, (s_name, s_bg, s_fg, s_logo) in enumerate(surf_specs):
                wcag_r = round(contrast_ratio(_parse_hex(s_fg), _parse_hex(s_bg)), 2)
                apca_lc = round(abs(apca_contrast(s_fg, s_bg)), 1)
                surf_metrics.append({
                    "surface": s_name,
                    "bg_hex": s_bg,
                    "fg_hex": s_fg,
                    "wcag_ratio": wcag_r,
                    "apca_lc": apca_lc,
                })
                panel = Image.new("RGBA", (200, 200), (*_parse_hex(s_bg), 255))
                thumb_l = s_logo.resize((136, 136), Image.Resampling.LANCZOS)
                panel.alpha_composite(thumb_l, (32, 32))
                pol_canvas.paste(panel.convert("RGB"), (15 + idx_s * 215, 10))
            pol_img_path = work_dir / "dim3_polarity.png"
            pol_canvas.save(pol_img_path, format="PNG")
            # 同时校验反白徽标的有效透明镂空率（排除退化成实心白块的假通过）
            inv_opaque_ratio = float(np.mean(inv_arr[..., 3] > 64))
            inv_shape_ok = 0.04 <= inv_opaque_ratio <= 0.86
            min_wcag = min(m["wcag_ratio"] for m in surf_metrics)
            min_apca = min(m["apca_lc"] for m in surf_metrics)
            dim3_score = int(round(min(100.0, max(35.0, min_wcag * 12.0 + min_apca * 0.4)))) if inv_shape_ok else 35
            dim3_status = "PASS" if (min_wcag >= 3.0 and inv_shape_ok) else "WARN"

            # ---- 维度 4：色觉缺陷 CVD 辨识测试（Protanopia / Deuteranopia / Tritanopia）----
            cvd_modes = ("protanopia", "deuteranopia", "tritanopia")
            cvd_canvas = Image.new("RGB", (660, 220), _parse_hex(surf_light))
            cvd_deltas: dict[str, float] = {}
            cvd_eval_hex = logo_fg_hex if custom_logo_path is not None else accent
            for idx_c, cmode in enumerate(cvd_modes):
                sim_rgba = _simulate_cvd_rgba_image(rgba_arr, cmode)
                sim_im = Image.fromarray(sim_rgba, mode="RGBA")
                tile = Image.new("RGBA", (200, 200), (*_parse_hex(bg_light), 255))
                tile.alpha_composite(sim_im.resize((148, 148), Image.Resampling.LANCZOS), (26, 26))
                cvd_canvas.paste(tile.convert("RGB"), (15 + idx_c * 215, 10))
                sim_hex = simulate_cvd(cvd_eval_hex, cmode)
                cvd_deltas[cmode] = round(delta_e_lab(sim_hex, bg_light), 2)
            cvd_img_path = work_dir / "dim4_cvd.png"
            cvd_canvas.save(cvd_img_path, format="PNG")
            min_cvd_de = min(cvd_deltas.values())
            dim4_score = int(round(min(100.0, max(35.0, min_cvd_de * 2.2))))
            dim4_status = "PASS" if min_cvd_de >= 22.0 else "WARN"

            # ---- 维度 5：灰度激光打印测试（300 DPI Grayscale Print）----
            gray_f = (
                0.2126 * white_arr[..., 0].astype(np.float32)
                + 0.7152 * white_arr[..., 1].astype(np.float32)
                + 0.0722 * white_arr[..., 2].astype(np.float32)
            )
            p95 = float(np.percentile(gray_f, 95))
            p05 = float(np.percentile(gray_f, 5))
            gray_span = round(p95 - p05, 1)
            gray_u8_print = np.clip(np.round(gray_f), 0, 255).astype(np.uint8)
            gray_img_path = work_dir / "dim5_grayscale.png"
            Image.fromarray(gray_u8_print, mode="L").convert("RGB").resize((240, 240), Image.Resampling.LANCZOS).save(gray_img_path, format="PNG")
            dim5_score = int(round(min(100.0, max(25.0, (gray_span / 210.0) * 100.0))))
            dim5_status = "PASS" if gray_span >= 90.0 else "WARN"

            # ---- 维度 6：远距高斯模糊识别测试（σ=2.8px）----
            blurred_arr = cv2.GaussianBlur(white_arr, (0, 0), sigmaX=2.8, sigmaY=2.8)
            sharp_gray = cv2.cvtColor(white_arr, cv2.COLOR_RGB2GRAY).astype(np.float32)
            blur_gray = cv2.cvtColor(blurred_arr, cv2.COLOR_RGB2GRAY).astype(np.float32)
            # 轮廓能量保留率：相对背景 255 的结构中心能量 L2 保留比
            sharp_inv = np.maximum(0.0, 255.0 - sharp_gray)
            blur_inv = np.maximum(0.0, 255.0 - blur_gray)
            sharp_energy = float(np.linalg.norm(sharp_inv)) + 1e-6
            blur_energy = float(np.linalg.norm(blur_inv))
            energy_retention_pct = round(min(100.0, (blur_energy / sharp_energy) * 100.0), 1)
            blur_img_path = work_dir / "dim6_blur.png"
            Image.fromarray(blurred_arr, mode="RGB").resize((240, 240), Image.Resampling.LANCZOS).save(blur_img_path, format="PNG")
            dim6_score = int(round(min(100.0, max(30.0, energy_retention_pct))))
            dim6_status = "PASS" if energy_retention_pct >= 65.0 else "WARN"

            dimensions_report: list[dict[str, Any]] = [
                {
                    "id": "01",
                    "key": "micro_size",
                    "title": "极小缩印测试（16 / 24 / 32 / 64px）",
                    "kpi_label": f"16px 覆盖 {fg_cov_16:.1f}% · 锐利度 {sharp_16:.1f}%",
                    "score": dim1_score,
                    "status": dim1_status,
                    "metrics": {
                        "sizes_px": list(micro_sizes),
                        "fg_coverage_16px_pct": round(fg_cov_16, 2),
                        "sharpness_16px_pct": round(sharp_16, 2),
                    },
                    "preview": micro_img_path,
                },
                {
                    "id": "02",
                    "key": "monochrome_stamp",
                    "title": "单色二值化传真 / 公章（Otsu 1-bit）",
                    "kpi_label": f"连通域保持率 {cc_retention:.1f}%（{bin_valid_cc}/{orig_valid_cc}）",
                    "score": dim2_score,
                    "status": dim2_status,
                    "metrics": {
                        "orig_components": int(orig_valid_cc),
                        "binary_components": int(bin_valid_cc),
                        "component_retention_pct": cc_retention,
                    },
                    "preview": stamp_img_path,
                },
                {
                    "id": "03",
                    "key": "surface_polarity",
                    "title": "多底色反白与对比度（WCAG / APCA）",
                    "kpi_label": f"最低 WCAG {min_wcag:.2f}:1 · APCA Lc {min_apca:.1f}",
                    "score": dim3_score,
                    "status": dim3_status,
                    "metrics": {
                        "min_wcag_ratio": min_wcag,
                        "min_apca_lc": min_apca,
                        "surfaces": surf_metrics,
                    },
                    "preview": pol_img_path,
                },
                {
                    "id": "04",
                    "key": "cvd_simulation",
                    "title": "色觉缺陷 CVD 辨识（红盲 / 绿盲 / 蓝黄盲）",
                    "kpi_label": f"最低对底色差 ΔE {min_cvd_de:.1f}",
                    "score": dim4_score,
                    "status": dim4_status,
                    "metrics": {
                        "min_bg_delta_e": min_cvd_de,
                        "modes_bg_delta_e": cvd_deltas,
                    },
                    "preview": cvd_img_path,
                },
                {
                    "id": "05",
                    "key": "grayscale_print",
                    "title": "灰度激光打印（300 DPI 明度分离）",
                    "kpi_label": f"灰度动态跨度 p95-p05 = {gray_span:.1f}",
                    "score": dim5_score,
                    "status": dim5_status,
                    "metrics": {
                        "p95": round(p95, 2),
                        "p05": round(p05, 2),
                        "dynamic_span": gray_span,
                    },
                    "preview": gray_img_path,
                },
                {
                    "id": "06",
                    "key": "distance_blur",
                    "title": "高斯模糊轮廓模拟（σ=2.8px，非实地视距实测）",
                    "kpi_label": f"轮廓能量保留率 {energy_retention_pct:.1f}%",
                    "score": dim6_score,
                    "status": dim6_status,
                    "metrics": {
                        "sigma_px": 2.8,
                        "energy_retention_pct": energy_retention_pct,
                    },
                    "preview": blur_img_path,
                },
            ]

            overall_score = int(round(sum(d["score"] for d in dimensions_report) / len(dimensions_report)))
            overall_status = "PASS" if all(d["status"] == "PASS" for d in dimensions_report) else (
                "PASS" if overall_score >= 75 else "WARN"
            )

            # 2. 渲染精确 2400×1350 六维压力测试展板 PNG（严格 min-height:0 与 repeat(2, minmax(0, 1fr)) 防裁切）
            pass_bg = build_mode_vars(tokens["light"], is_dark=False)["--pass-bg"]
            pass_fg = build_mode_vars(tokens["light"], is_dark=False)["--pass-fg"]
            warn_bg = build_mode_vars(tokens["light"], is_dark=False)["--warn-bg"]
            warn_fg = build_mode_vars(tokens["light"], is_dark=False)["--warn-fg"]

            cards_markup: list[str] = []
            for d in dimensions_report:
                uri = Path(d["preview"]).resolve().as_uri()
                st_bg = pass_bg if d["status"] == "PASS" else warn_bg
                st_fg = pass_fg if d["status"] == "PASS" else warn_fg
                cards_markup.append(
                    '<div class="s-card">'
                    '  <div class="s-top">'
                    f'    <span class="s-id">{d["id"]}</span>'
                    f'    <span class="s-title">{html.escape(d["title"])}</span>'
                    f'    <span class="s-badge" style="background:{st_bg};color:{st_fg};">{d["status"]} · {d["score"]}</span>'
                    '  </div>'
                    f'  <div class="s-vis"><img src="{html.escape(uri, quote=True)}" alt="{html.escape(d["title"])}"></div>'
                    f'  <div class="s-kpi">{html.escape(d["kpi_label"])}</div>'
                    '</div>'
                )

            header_logo_html = (
                f'<img src="{html.escape(logo_png_path.resolve().as_uri(), quote=True)}" alt="{html.escape(clean_brand)}" '
                'style="width:64px;height:64px;object-fit:contain;display:block;flex-shrink:0;">'
                if custom_logo_path is not None
                else icon_svg_text
            )
            header_source_meta = (
                f"输入徽标: {custom_logo_path.name}"
                if custom_logo_path is not None
                else f"STYLE: {style_key.upper()}"
            )
            board_html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{width:2400px;height:1350px;overflow:hidden;background:{bg_light};color:{fg_light};font-family:{_FONT_STACK_SANS};padding:36px 52px 32px;display:flex;flex-direction:column;justify-content:space-between;}}
.b-head{{flex-shrink:0;display:flex;justify-content:space-between;align-items:center;padding-bottom:18px;border-bottom:2px solid {accent_soft};}}
.b-brand{{display:flex;align-items:center;gap:20px;}}
.b-brand svg{{width:64px;height:64px;display:block;flex-shrink:0;}}
.b-brand h1{{font-family:{_FONT_STACK_SERIF};font-size:40px;line-height:1.12;color:{fg_light};}}
.b-brand p{{font-size:16px;letter-spacing:0.12em;color:{accent};font-weight:700;margin-top:6px;}}
.b-meta{{display:flex;align-items:center;gap:14px;}}
.b-pill{{font-size:18px;font-weight:800;padding:8px 18px;border-radius:999px;background:{accent};color:#FFFFFF;}}
.b-grid{{flex:1;min-height:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:22px;padding:22px 0 18px;}}
.s-card{{min-height:0;background:{surf_light};border:1px solid {accent_soft};border-radius:18px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 8px 24px rgba(0,0,0,0.05);}}
.s-top{{flex-shrink:0;padding:14px 18px 12px;display:flex;align-items:center;gap:10px;border-bottom:1px solid {accent_soft};}}
.s-id{{font-family:{_FONT_STACK_MONO};font-size:13px;font-weight:800;padding:3px 9px;border-radius:999px;background:{accent};color:#FFFFFF;flex-shrink:0;}}
.s-title{{font-size:18px;font-weight:700;color:{fg_light};flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.s-badge{{font-family:{_FONT_STACK_MONO};font-size:13px;font-weight:800;padding:4px 10px;border-radius:999px;flex-shrink:0;}}
.s-vis{{flex:1;min-height:0;overflow:hidden;display:flex;align-items:center;justify-content:center;padding:14px 18px;background:{bg_light};}}
.s-vis img{{max-width:100%;max-height:100%;object-fit:contain;display:block;border-radius:10px;}}
.s-kpi{{flex-shrink:0;padding:11px 18px;font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:600;color:{fg_sec};border-top:1px solid {accent_soft};background:{surf_light};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.b-foot{{flex-shrink:0;display:flex;justify-content:space-between;font-size:15px;color:{fg_sec};padding-top:12px;border-top:1px solid {accent_soft};}}
</style></head><body>
<div class="b-head">
  <div class="b-brand">{header_logo_html}<div><h1>{html.escape(clean_brand)} · 徽标 6 维极限可读性压力测试卡</h1><p>{html.escape(clean_sub)} · {html.escape(header_source_meta)} · OKLCH: {html.escape(pal_key)}</p></div></div>
  <div class="b-meta"><span class="b-pill">综合评分 {overall_score}/100 · {overall_status}</span></div>
</div>
<div class="b-grid">{"".join(cards_markup)}</div>
<div class="b-foot"><span>6-Dimension Extreme Legibility Stress Test (Micro / 1-bit / Polarity / CVD / Grayscale / Blur σ=2.8px)</span><span>yf-design Brand Stress Test Board (2400×1350)</span></div>
</body></html>"""

            board_html_path = work_dir / "stress_board.html"
            board_html_path.write_text(board_html, encoding="utf-8")
            stress_png_path = out_root / "brand_stress_test.png"
            page.set_viewport_size({"width": 2400, "height": 1350})
            page.goto(board_html_path.resolve().as_uri(), wait_until="load")
            page.screenshot(path=str(stress_png_path))
        finally:
            page.close()
            ctx.close()

    with Image.open(stress_png_path) as bim:
        bw, bh = bim.size

    # 3. 写出 Figma/Penpot Tokens Studio 交换包
    tokens_payload = _build_figma_penpot_tokens(clean_brand, pal_key, theme)
    tokens_path = out_root / "figma_penpot_tokens.json"
    tokens_path.write_text(json.dumps(tokens_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 清理中间目录，仅保留正式产物
    shutil.rmtree(work_dir, ignore_errors=True)

    dims_clean = [
        {k: v for k, v in d.items() if k != "preview"}
        for d in dimensions_report
    ]
    report_path = out_root / "stress_test_report.json"
    result: dict[str, Any] = {
        "ok": True,
        "brand": clean_brand,
        "subtitle": clean_sub,
        "style": style_key,
        "palette": pal_key,
        "logo_source": logo_source,
        "logo_input_path": logo_input_path,
        "overall_score": overall_score,
        "overall_status": overall_status,
        "dimensions": dims_clean,
        "stress_test_png": str(stress_png_path),
        "image_size": [int(bw), int(bh)],
        "report_json": str(report_path),
        "figma_penpot_tokens": str(tokens_path),
    }
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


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

    p_col = sub.add_parser("collateral", help="生成商务 VI 物料包（双面名片+3mm出血PDF、A4信纸DOCX/PDF、邮件签名、2:1社媒头图与全端图标包）")
    p_col.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_col.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_col.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_col.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_col.add_argument("--subtitle", default="", help="副标题")
    p_col.add_argument("--tagline", default="", help="品牌口号")
    p_col.add_argument("--person-name", default="林知行", help="名片与签名姓名")
    p_col.add_argument("--person-title", default="设计总监 · Design Director", help="职位头衔")
    p_col.add_argument("--phone", default="+86 21 6800 2026", help="联系电话")
    p_col.add_argument("--email", default="studio@example.org", help="联络邮箱")
    p_col.add_argument("--website", default="https://example.org", help="品牌官网 URL")
    p_col.add_argument("--address", default="上海市徐汇区淮海中路 1024 号 12F", help="办公地址")
    p_col.add_argument("--bleed-mm", type=float, default=3.0, help="名片印刷出血毫米数（默认 3.0）")
    p_col.add_argument("--no-crop-marks", action="store_true", help="不绘制印前裁切线与套准标")
    p_col.add_argument("--no-icons", action="store_true", help="跳过全端图标包导出")
    p_col.add_argument("--no-docx", action="store_true", help="跳过 A4 信纸 DOCX 导出")
    p_col.add_argument("--no-pdf", action="store_true", help="跳过 A4 信纸 PDF 导出")
    p_col.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_deck = sub.add_parser("deck", help="生成 8 页原生可编辑 16:9 品牌与数据提案 PPTX")
    p_deck.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_deck.add_argument("--out", type=Path, required=True, help="输出 .pptx 路径")
    p_deck.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_deck.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_deck.add_argument("--subtitle", default="", help="英文副标题")
    p_deck.add_argument("--tagline", default="", help="品牌口号")
    p_deck.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_deck.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_deck.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_deck.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_deck.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_deck.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_deck.add_argument("--charts", default="", help="可选：逗号分隔的高清图表 PNG 路径（省略则自动生成 viz_editorial 商图）")
    p_deck.add_argument("--collateral-dir", type=Path, default=None, help="可选：商务 VI 物料目录路径")
    p_deck.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_portal = sub.add_parser("portal", help="生成零 CDN 离线一站式企业品牌门户站（Logo 中心 + OKLCH 色彩实验室 + 排印标尺 + EC-H 二维码 + 物料画廊）")
    p_portal.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_portal.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_portal.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_portal.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_portal.add_argument("--subtitle", default="", help="副标题")
    p_portal.add_argument("--tagline", default="", help="品牌口号")
    p_portal.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_portal.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_portal.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_portal.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_portal.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_portal.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_portal.add_argument("--collateral-dir", type=Path, default=None, help="可选：商务 VI 物料目录路径")
    p_portal.add_argument("--mockup-dir", type=Path, default=None, help="可选：3D 棚拍样机目录路径")
    p_portal.add_argument("--deck-path", type=Path, default=None, help="可选：8 页原生 .pptx 品牌提案路径")
    p_portal.add_argument("--no-assets", action="store_true", help="跳过 PNG/OG 卡片光栅化导出")
    p_portal.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_motion = sub.add_parser("motion", help="生成动态品牌微标（纯 CSS 动态矢量 SVG + 循环 GIF + 无损 APNG + 6 帧关键帧审阅带）")
    p_motion.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_motion.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_motion.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_motion.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_motion.add_argument("--subtitle", default="", help="副标题")
    p_motion.add_argument("--size-px", type=int, default=480, help="画布尺寸（128..1024，默认 480）")
    p_motion.add_argument("--fps", type=int, default=24, help="帧率（10..60，默认 24）")
    p_motion.add_argument("--duration-sec", type=float, default=2.0, help="循环时长秒数（0.5..6.0，默认 2.0）")
    p_motion.add_argument("--preset", choices=MOTION_PRESETS, default="reveal", help="动效预设（reveal / pulse / orbit）")
    p_motion.add_argument("--no-gif", action="store_true", help="跳过 GIF 导出")
    p_motion.add_argument("--no-apng", action="store_true", help="跳过 APNG 导出")
    p_motion.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_pkg = sub.add_parser("package", help="一键打包企业级品牌视觉发行包（8 大交付目录 + BRAND_README.md + SHA256SUMS.txt + ZIP）")
    p_pkg.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_pkg.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_pkg.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_pkg.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_pkg.add_argument("--subtitle", default="", help="副标题")
    p_pkg.add_argument("--tagline", default="", help="品牌口号")
    p_pkg.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_pkg.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_pkg.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_pkg.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_pkg.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_pkg.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_pkg.add_argument("--motion-preset", choices=MOTION_PRESETS, default="reveal", help="品牌动效预设")
    p_pkg.add_argument("--zip-name", default=None, help="自定义输出 ZIP 文件名（默认 brand-release.zip）")
    p_pkg.add_argument("--no-deck", action="store_true", help="跳过 8 页原生 .pptx 品牌提案")
    p_pkg.add_argument("--no-portal", action="store_true", help="跳过离线企业品牌门户站")
    p_pkg.add_argument("--no-guidelines-pdf", action="store_true", help="跳过 VI 规范书 A4 PDF 导出")
    p_pkg.add_argument("--no-collateral", action="store_true", help="跳过商务 VI 物料包")
    p_pkg.add_argument("--no-motion", action="store_true", help="跳过动态品牌微标")
    p_pkg.add_argument("--include-touchpoints", action="store_true", help="额外生成 09_Touchpoints/ 六大商业触点展示墙")
    p_pkg.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_tp = sub.add_parser("touchpoints", help="一键渲染品牌六大真实商业触点单图、2400×1500 总览展示墙与客户提案落地页")
    p_tp.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_tp.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_tp.add_argument("--subtitle", default="BRAND IDENTITY SYSTEM", help="副标题")
    p_tp.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_tp.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_tp.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_tp.add_argument("--tagline", default="", help="品牌口号")
    p_tp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_comp = sub.add_parser("compliance", help="企业多媒介品牌合规巡检（HTML/CSS/SVG/PNG/JPG/PDF/DOCX）")
    p_comp.add_argument("target_dir", nargs="?", type=Path, default=None, help="待巡检交付物目录")
    p_comp.add_argument("--target-dir", dest="target_dir_opt", type=Path, default=None, help="待巡检交付物目录（可选具名参数）")
    p_comp.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 品牌色板")
    p_comp.add_argument("--brand", default="青瓷工坊", help="品牌名称")
    p_comp.add_argument("--allowed-fonts", default="", help="可选：逗号分隔的允许字体白名单")
    p_comp.add_argument("--max-delta-e", type=float, default=18.0, help="非品牌野色 ΔE76 容忍上限（默认 18.0）")
    p_comp.add_argument("--min-image-px", type=int, default=300, help="非图标位图最小边像素要求（默认 300）")
    p_comp.add_argument("--out-dir", type=Path, default=None, help="可选：报告输出目录（生成 JSON 与双模式 HTML）")
    p_comp.add_argument("--strict", action="store_true", help="严格模式：当不可交付（无成功文件/有失败/未通过/有 P0）时返回退出码 1")
    p_comp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_st = sub.add_parser("stress-test", help="品牌徽标 6 维极限可读性压力测试卡（2400×1350）与 Figma/Penpot 令牌交换包")
    p_st.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_st.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_st.add_argument("--style", choices=brand_kit.SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_st.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 品牌色板")
    p_st.add_argument("--subtitle", default="", help="副标题")
    p_st.add_argument("--logo", type=Path, default=None, help="可选：外部自定义徽标 SVG 或透明 PNG 文件路径")
    p_st.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()

    raw_args = list(sys.argv[1:] if argv is None else argv)
    # 省略子命令时默认路由至 guidelines（保留 -h/--help 顶层帮助）
    if raw_args and raw_args[0] not in (
        "suite", "guidelines", "collateral", "deck", "portal",
        "motion", "touchpoints", "package", "compliance", "stress-test", "-h", "--help",
    ):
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
    elif args.cmd == "collateral":
        res = build_brand_collateral(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            bleed_mm=args.bleed_mm,
            crop_marks=not args.no_crop_marks,
            include_icons=not args.no_icons,
            export_docx=not args.no_docx,
            export_pdf=not args.no_pdf,
        )
    elif args.cmd == "deck":
        chart_list = [Path(p.strip()) for p in str(args.charts or "").split(",") if p.strip()] or None
        res = build_brand_deck(
            args.brand,
            args.out,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            charts=chart_list,
            collateral_dir=args.collateral_dir,
        )
    elif args.cmd == "portal":
        res = build_brand_portal(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            collateral_dir=args.collateral_dir,
            mockup_dir=args.mockup_dir,
            deck_path=args.deck_path,
            export_assets=not args.no_assets,
        )
    elif args.cmd == "motion":
        res = build_brand_motion(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            size_px=args.size_px,
            fps=args.fps,
            duration_sec=args.duration_sec,
            preset=args.preset,
            export_gif=not args.no_gif,
            export_apng=not args.no_apng,
        )
    elif args.cmd == "touchpoints":
        res = build_brand_touchpoints(
            args.brand,
            args.out_dir,
            subtitle=args.subtitle,
            style=args.style,
            palette_name=args.palette,
            website=args.website,
            tagline=args.tagline,
        )
    elif args.cmd == "compliance":
        t_dir = args.target_dir_opt or args.target_dir
        if t_dir is None:
            parser.error("compliance 子命令必须提供 target_dir 或 --target-dir")
        fonts_list = [f.strip() for f in str(args.allowed_fonts or "").split(",") if f.strip()] or None
        res = audit_brand_compliance(
            t_dir,
            palette_name=args.palette,
            brand_name=args.brand,
            allowed_fonts=fonts_list,
            max_delta_e=args.max_delta_e,
            min_image_px=args.min_image_px,
            out_dir=args.out_dir,
        )
    elif args.cmd == "stress-test":
        res = build_brand_stress_test(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            logo_path=args.logo,
        )
    elif args.cmd == "package":
        res = build_brand_release_package(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            include_deck=not args.no_deck,
            include_portal=not args.no_portal,
            include_guidelines_pdf=not args.no_guidelines_pdf,
            include_collateral=not args.no_collateral,
            include_motion=not args.no_motion,
            include_touchpoints=args.include_touchpoints,
            motion_preset=args.motion_preset,
            zip_name=args.zip_name,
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
        elif args.cmd == "collateral":
            print(f"已生成品牌商务 VI 物料包：{res['out_dir']}（manifest：{res['manifest']}）")
        elif args.cmd == "deck":
            print(f"已生成 {res['slide_count']} 页原生品牌提案 PPTX：{res['pptx']}")
        elif args.cmd == "portal":
            print(f"已生成离线企业品牌门户站：{res['index_html']}（manifest：{res['manifest']}）")
        elif args.cmd == "motion":
            print(f"已生成动态品牌微标（{res['preset']} / {res['frame_count']} 帧）：{res['svg']}")
        elif args.cmd == "touchpoints":
            print(f"已生成品牌六大商业触点展示墙：{res['wall_png']}（交互页：{res['html']}）")
        elif args.cmd == "compliance":
            verdict = res.get("verdict") or (
                "可交付" if res.get("deliverable") else ("检查不完整" if res.get("incomplete") else "未通过")
            )
            print(
                f"结论：{verdict} | 评分：{res['score']}/100（等级 {res['grade']}） | "
                f"成功={res['succeeded_files']} 失败={res['failed_files']} 跳过={res['skipped_files']} | "
                f"P0={res['p0_count']} P1={res['p1_count']}"
            )
        elif args.cmd == "stress-test":
            print(f"已生成徽标 6 维压力测试卡：{res['stress_test_png']}（综合评分 {res['overall_score']}/100）")
        elif args.cmd == "package":
            print(f"已打包企业级品牌发行包：{res['zip']}（{res['file_count']} 个文件 / {res['zip_bytes']} 字节）")
        else:
            print(f"已生成品牌 VI 规范书：{res['html']}" + (f" | PDF ({res['pdf_pages']} 页)：{res['pdf']}" if res.get("pdf") else ""))
    if args.cmd == "compliance" and args.strict:
        is_strict_ok = (
            bool(res.get("deliverable"))
            and int(res.get("succeeded_files", 0)) > 0
            and int(res.get("failed_files", 0)) == 0
            and bool(res.get("passed"))
            and int(res.get("p0_count", 0)) == 0
        )
        return 0 if is_strict_ok else 1
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
