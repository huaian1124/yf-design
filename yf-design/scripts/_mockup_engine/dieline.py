"""yf-design _mockup_engine 参数化物理毫米包装刀版图引擎。"""
from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Any

from _common import import_pymupdf, open_browser
from brand_kit import SVG_STYLES, _extract_monogram, _pick_badge_colors, render_mark_primitives
from palette import hex_to_oklch, nudge_away_from_tailwind, oklch_to_hex

from .barcode import (
    _FONT_STACK_MONO,
    _FONT_STACK_SANS,
    _FONT_STACK_SERIF,
    _fmt_num,
    generate_barcode_svg,
)
from .studio_3d import _resolve_studio_palette

DIELINE_TYPES: tuple[str, ...] = (
    "tuck-box",
    "bottle-label",
    "mailer-box",
    "pillow-box",
    "trifold-brochure",
)

# ── 参数化物理毫米包装刀版图引擎 ──────────────────────────────────────────────

def _build_mark_svg_group(
    brand: str,
    theme: dict[str, Any],
    style: str,
    cx: float,
    cy: float,
    size_mm: float,
) -> str:
    """复用 brand_kit.render_mark_primitives 在物理毫米坐标中渲染居中结构化品牌徽标。"""
    style_key = style if style in SVG_STYLES else "golden-spiral"
    accent = theme.get("accent", "#1F5E51")
    ink = theme.get("ink", "#18221D")
    badge_fill, on_accent = _pick_badge_colors(accent)
    L, C, h = hex_to_oklch(badge_fill)
    accent_dark = nudge_away_from_tailwind(oklch_to_hex(max(0.16, L - 0.12), C, h))
    accent_soft = nudge_away_from_tailwind(oklch_to_hex(min(0.95, L + 0.34), min(0.04, C * 0.4), h))
    border = nudge_away_from_tailwind(oklch_to_hex(0.76, min(0.03, C * 0.3), h))
    badge_ring = on_accent
    mono = _extract_monogram(brand)
    inner = render_mark_primitives(
        style_key,
        mono,
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border,
        ink=ink,
        mono_fg=ink,
    )
    scale = size_mm / 120.0
    tx = cx - size_mm * 0.5
    ty = cy - size_mm * 0.5
    return f'<g transform="translate({_fmt_num(tx)},{_fmt_num(ty)}) scale({_fmt_num(scale)})">{inner}</g>'


def _embed_barcode_in_mm(barcode_res: dict[str, Any], x: float, y: float, w_mm: float, h_mm: float) -> str:
    """将 generate_barcode_svg 生成的矢量条形码无损嵌套进物理毫米 SVG。"""
    svg_raw = barcode_res["svg"]
    start = svg_raw.find(">")
    end = svg_raw.rfind("</svg>")
    inner = svg_raw[start + 1 : end] if start != -1 and end != -1 else ""
    bw = barcode_res["width"]
    bh = barcode_res["height"]
    return (
        f'<g class="embedded-barcode" data-ean13="{html.escape(str(barcode_res["encoded_data"]))}">'
        f'<rect x="{_fmt_num(x - 1.2)}" y="{_fmt_num(y - 1.2)}" '
        f'width="{_fmt_num(w_mm + 2.4)}" height="{_fmt_num(h_mm + 2.4)}" rx="1.2" fill="#FFFFFF"/>'
        f'<svg x="{_fmt_num(x)}" y="{_fmt_num(y)}" width="{_fmt_num(w_mm)}" height="{_fmt_num(h_mm)}" '
        f'viewBox="0 0 {_fmt_num(bw)} {_fmt_num(bh)}" preserveAspectRatio="xMidYMid meet" '
        f'aria-label="EAN13 {html.escape(str(barcode_res["encoded_data"]))}">'
        f"{inner}</svg></g>"
    )


def _dim_h(x1: float, x2: float, y: float, label: str, tick_up: bool = True) -> str:
    """绘制水平毫米尺寸标注线（含端点短标尺与居中数字）。"""
    mid = (x1 + x2) * 0.5
    ty = y - 2.0 if tick_up else y + 4.4
    return (
        f'<g stroke="#4A4E54" stroke-width="0.24">'
        f'<line x1="{_fmt_num(x1)}" y1="{_fmt_num(y)}" x2="{_fmt_num(x2)}" y2="{_fmt_num(y)}"/>'
        f'<line x1="{_fmt_num(x1)}" y1="{_fmt_num(y - 1.6)}" x2="{_fmt_num(x1)}" y2="{_fmt_num(y + 1.6)}"/>'
        f'<line x1="{_fmt_num(x2)}" y1="{_fmt_num(y - 1.6)}" x2="{_fmt_num(x2)}" y2="{_fmt_num(y + 1.6)}"/>'
        f'</g>'
        f'<text x="{_fmt_num(mid)}" y="{_fmt_num(ty)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="3.1" fill="#2A2E33">{html.escape(label)}</text>'
    )


def _dim_v(x: float, y1: float, y2: float, label: str, text_left: bool = True) -> str:
    """绘制垂直毫米尺寸标注线（旋转 90 度清晰标注）。"""
    mid = (y1 + y2) * 0.5
    tx = x - 2.6 if text_left else x + 3.6
    return (
        f'<g stroke="#4A4E54" stroke-width="0.24">'
        f'<line x1="{_fmt_num(x)}" y1="{_fmt_num(y1)}" x2="{_fmt_num(x)}" y2="{_fmt_num(y2)}"/>'
        f'<line x1="{_fmt_num(x - 1.6)}" y1="{_fmt_num(y1)}" x2="{_fmt_num(x + 1.6)}" y2="{_fmt_num(y1)}"/>'
        f'<line x1="{_fmt_num(x - 1.6)}" y1="{_fmt_num(y2)}" x2="{_fmt_num(x + 1.6)}" y2="{_fmt_num(y2)}"/>'
        f'</g>'
        f'<text x="{_fmt_num(tx)}" y="{_fmt_num(mid)}" text-anchor="middle" '
        f'transform="rotate(-90 {_fmt_num(tx)} {_fmt_num(mid)})" '
        f'font-family="{_FONT_STACK_MONO}" font-size="3.1" fill="#2A2E33">{html.escape(label)}</text>'
    )


def _legend_and_footer(
    sheet_w: float,
    sheet_h: float,
    bleed_mm: float,
    title_text: str,
    *,
    subtitle_text: str = "",
    crease_label: str = "CREASE 压痕折线",
) -> str:
    """绘制工业标准右下角三色图例块、顶部标题与底部极简免责提示（置于留白区零压线）。"""
    box_w = 76.0 if len(crease_label) > 14 else 66.0
    lx = sheet_w - box_w - 12.0
    ly = sheet_h - 19.5
    sub_node = (
        f'<text x="12" y="12.2" font-family="{_FONT_STACK_MONO}" font-size="2.5" fill="#525860">'
        f'{html.escape(subtitle_text)}</text>'
        if subtitle_text
        else ""
    )
    return (
        f'<g id="dieline-legend">'
        f'<text x="12" y="8.0" font-family="{_FONT_STACK_SANS}" font-size="3.8" font-weight="600" fill="#1C2024">'
        f'{html.escape(title_text)}</text>'
        f'{sub_node}'
        f'<rect x="{_fmt_num(lx)}" y="{_fmt_num(ly)}" width="{_fmt_num(box_w)}" height="13.5" rx="1.4" '
        f'fill="#FFFFFF" fill-opacity="0.92" stroke="#D2D5D9" stroke-width="0.28"/>'
        f'<line x1="{_fmt_num(lx + 3.5)}" y1="{_fmt_num(ly + 3.4)}" x2="{_fmt_num(lx + 14.5)}" y2="{_fmt_num(ly + 3.4)}" '
        f'stroke="#E81C6B" stroke-width="0.55"/>'
        f'<text x="{_fmt_num(lx + 17.0)}" y="{_fmt_num(ly + 4.3)}" font-family="{_FONT_STACK_SANS}" font-size="2.7" fill="#22252A">CUT 模切实线</text>'
        f'<line x1="{_fmt_num(lx + 3.5)}" y1="{_fmt_num(ly + 7.2)}" x2="{_fmt_num(lx + 14.5)}" y2="{_fmt_num(ly + 7.2)}" '
        f'stroke="#0077B6" stroke-width="0.50" stroke-dasharray="2.5,1.8"/>'
        f'<text x="{_fmt_num(lx + 17.0)}" y="{_fmt_num(ly + 8.1)}" font-family="{_FONT_STACK_SANS}" font-size="2.7" fill="#22252A">{html.escape(crease_label)}</text>'
        f'<line x1="{_fmt_num(lx + 3.5)}" y1="{_fmt_num(ly + 11.0)}" x2="{_fmt_num(lx + 14.5)}" y2="{_fmt_num(ly + 11.0)}" '
        f'stroke="#2D8659" stroke-width="0.50" stroke-dasharray="1.5,1.5"/>'
        f'<text x="{_fmt_num(lx + 17.0)}" y="{_fmt_num(ly + 11.9)}" font-family="{_FONT_STACK_SANS}" font-size="2.7" fill="#22252A">'
        f'BLEED 出血 {_fmt_num(bleed_mm)}mm</text>'
        f'<text x="12" y="{_fmt_num(sheet_h - 6.5)}" font-family="{_FONT_STACK_SANS}" font-size="2.7" fill="#5A6066">'
        f'1:1 物理毫米刀版 · 按纸张克重与模切公差由包材厂终审刀缝</text>'
        f'</g>'
    )


def _export_dieline_pdf(svg_text: str, sheet_w: float, sheet_h: float, pdf_path: Path) -> None:
    """借助 Playwright @page 导出精准 1:1 物理毫米单页 PDF（Chromium 不可用时回退 PyMuPDF）。"""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    html_doc = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"@page {{ size: {sheet_w:.2f}mm {sheet_h:.2f}mm; margin: 0; }}"
        f"html, body {{ margin: 0; padding: 0; width: {sheet_w:.2f}mm; height: {sheet_h:.2f}mm; overflow: hidden; background: #FFFFFF; }}"
        f"svg {{ display: block; width: {sheet_w:.2f}mm; height: {sheet_h:.2f}mm; }}"
        "</style></head><body>"
        f"{svg_text}</body></html>"
    )
    try:
        with open_browser() as browser:
            page = browser.new_page(offline=True)
            try:
                page.set_content(html_doc, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(pdf_path),
                    width=f"{sheet_w:.2f}mm",
                    height=f"{sheet_h:.2f}mm",
                    print_background=True,
                    prefer_css_page_size=True,
                    margin={"top": "0mm", "right": "0mm", "bottom": "0mm", "left": "0mm"},
                )
            finally:
                page.close()
        return
    except Exception:
        # 兜底方案：PyMuPDF 直接按 1:1 mm 转 pt 写入矢量 SVG
        pymupdf = import_pymupdf()
        w_pt = sheet_w * 72.0 / 25.4
        h_pt = sheet_h * 72.0 / 25.4
        svg_doc = pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg")
        out_doc = pymupdf.open()
        try:
            p = out_doc.new_page(width=w_pt, height=h_pt)
            p.show_pdf_page(p.rect, svg_doc, 0)
            out_doc.save(str(pdf_path))
        finally:
            out_doc.close()
            svg_doc.close()


def _build_tuck_box_svg(
    *,
    W: float,
    D: float,
    H: float,
    bleed: float,
    brand: str,
    subtitle: str,
    product_name: str,
    net_content: str,
    barcode_res: dict[str, Any],
    theme: dict[str, Any],
    style: str,
) -> tuple[str, float, float]:
    """构建完整展开结构的管式插舌礼盒（tuck-box）1:1 物理毫米 SVG。"""
    G = 14.0  # 左侧斜角粘口宽度
    T = 15.0  # 圆角插舌长度
    slit = 1.2  # 插舌根部两侧避让切口内收量（mm）
    r_t = 5.0  # 插舌圆角半径
    dust_h = min(D * 0.72, 34.0)
    glue_bevel = min(6.0, H * 0.08)

    margin_l, margin_r = 22.0, 22.0
    margin_t, margin_b = 32.0, 30.0

    # 展开水平节点：粘口 G + 侧面1 D + 正面 W + 侧面2 D + 背面 W
    x_glue = margin_l
    x_s1 = x_glue + G
    x_front = x_s1 + D
    x_s2 = x_front + W
    x_back = x_s2 + D
    x_end = x_back + W

    # 展开垂直节点：顶部插舌 T + 顶盖 D + 盒身 H + 底盖 D + 底部插舌 T
    y_top_tongue = margin_t
    y_top_lid = y_top_tongue + T
    y_body_top = y_top_lid + D
    y_body_bot = y_body_top + H
    y_bot_lid = y_body_bot + D
    y_bot_tongue = y_bot_lid + T

    sheet_w = round(x_end + margin_r, 2)
    sheet_h = round(y_bot_tongue + margin_b, 2)

    bg_hex = theme.get("bg", "#F3F5F2")
    ink_hex = theme.get("ink", "#18221D")
    accent_hex = theme.get("accent", "#1F5E51")
    L, C, hue = hex_to_oklch(accent_hex)
    side_tint = nudge_away_from_tailwind(oklch_to_hex(min(0.95, max(0.88, L + 0.42)), min(0.025, C * 0.35), hue))

    # 1) 真实完整模切最外轮廓 +bleed 闭合外出血路径（完整包容粘口斜角、4 个防尘摇盖与顶/底圆角插舌，零断点）
    b = float(bleed)
    rb = r_t + b
    bleed_path_d = (
        # 左侧粘口外沿 +3mm 闭合外扩（粘口内部保持纯白无油墨，绿色外出血线与品红模切线分离零重叠）
        f"M{_fmt_num(x_glue - b)} {_fmt_num(y_body_bot - glue_bevel + b * 0.4)} "
        f"L{_fmt_num(x_glue - b)} {_fmt_num(y_body_top + glue_bevel - b * 0.4)} "
        f"L{_fmt_num(x_s1 - b)} {_fmt_num(y_body_top - b)} "
        # 顶部左侧防尘摇盖外出血
        f"L{_fmt_num(x_s1 + 2.5 - b)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_front - b)} {_fmt_num(y_body_top - dust_h - b)} "
        # 顶盖与顶部圆角插舌外出血
        f"L{_fmt_num(x_front - b)} {_fmt_num(y_top_tongue - b + rb)} "
        f"Q{_fmt_num(x_front - b)} {_fmt_num(y_top_tongue - b)} {_fmt_num(x_front - b + rb)} {_fmt_num(y_top_tongue - b)} "
        f"L{_fmt_num(x_s2 + b - rb)} {_fmt_num(y_top_tongue - b)} "
        f"Q{_fmt_num(x_s2 + b)} {_fmt_num(y_top_tongue - b)} {_fmt_num(x_s2 + b)} {_fmt_num(y_top_tongue - b + rb)} "
        f"L{_fmt_num(x_s2 + b)} {_fmt_num(y_body_top - dust_h - b)} "
        # 顶部右侧防尘摇盖外出血
        f"L{_fmt_num(x_back - 2.5 + b)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_back + b)} {_fmt_num(y_body_top - b)} "
        # 背面顶边、右外边与底部圆角插舌外出血
        f"L{_fmt_num(x_end + b)} {_fmt_num(y_body_top - b)} "
        f"L{_fmt_num(x_end + b)} {_fmt_num(y_bot_tongue + b - rb)} "
        f"Q{_fmt_num(x_end + b)} {_fmt_num(y_bot_tongue + b)} {_fmt_num(x_end + b - rb)} {_fmt_num(y_bot_tongue + b)} "
        f"L{_fmt_num(x_back - b + rb)} {_fmt_num(y_bot_tongue + b)} "
        f"Q{_fmt_num(x_back - b)} {_fmt_num(y_bot_tongue + b)} {_fmt_num(x_back - b)} {_fmt_num(y_bot_tongue + b - rb)} "
        f"L{_fmt_num(x_back - b)} {_fmt_num(y_body_bot + dust_h + b)} "
        # 底部右侧防尘摇盖外出血
        f"L{_fmt_num(x_s2 + 5.0 - b)} {_fmt_num(y_body_bot + dust_h + b)} "
        f"L{_fmt_num(x_s2 - b)} {_fmt_num(y_body_bot + dust_h * 0.45 + b)} "
        f"L{_fmt_num(x_s2 - b)} {_fmt_num(y_body_bot + b)} "
        # 正面底边外出血
        f"L{_fmt_num(x_front + b)} {_fmt_num(y_body_bot + b)} "
        # 底部左侧防尘摇盖外出血
        f"L{_fmt_num(x_front + b)} {_fmt_num(y_body_bot + dust_h * 0.45 + b)} "
        f"L{_fmt_num(x_front - 5.0 + b)} {_fmt_num(y_body_bot + dust_h + b)} "
        f"L{_fmt_num(x_s1 + 2.5 - b)} {_fmt_num(y_body_bot + dust_h + b)} "
        f"L{_fmt_num(x_s1 - b)} {_fmt_num(y_body_bot + b)} Z"
    )
    bleed_svg = (
        f'<g id="layer-bleed" fill="none" stroke="#2D8659" stroke-width="0.32" stroke-dasharray="1.5,1.5" stroke-linejoin="round">'
        f'<path d="{bleed_path_d}"/>'
        f'</g>'
    )

    # 2) 品牌印前画面图层（主体铺面 + 顶/底盖圆角贴合外出血轮廓 + 侧板向折线外扩 bleed 出血 + 粘口留白）
    mark_size = min(W * 0.46, 30.0)
    front_cx = x_front + W * 0.5
    back_cx = x_back + W * 0.5
    mark_group = _build_mark_svg_group(brand, theme, style, front_cx, y_body_top + H * 0.31, mark_size)
    bc_w = min(W - 12.0, 42.0)
    bc_h = round(bc_w * (barcode_res["height"] / max(1.0, float(barcode_res["width"]))), 2)
    bc_y = y_body_bot - bc_h - 12.0
    bc_embed = _embed_barcode_in_mm(barcode_res, back_cx - bc_w * 0.5, bc_y, bc_w, bc_h)

    # 顶盖与底盖底色填充路径：严格贴合圆角插舌 +3mm 外出血轮廓，且在防尘摇盖旁不向外突入白摇盖缺口
    top_lid_fill_d = (
        f"M{_fmt_num(x_front)} {_fmt_num(y_body_top)} "
        f"L{_fmt_num(x_front)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_front - b)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_front - b)} {_fmt_num(y_top_tongue - b + rb)} "
        f"Q{_fmt_num(x_front - b)} {_fmt_num(y_top_tongue - b)} {_fmt_num(x_front - b + rb)} {_fmt_num(y_top_tongue - b)} "
        f"L{_fmt_num(x_s2 + b - rb)} {_fmt_num(y_top_tongue - b)} "
        f"Q{_fmt_num(x_s2 + b)} {_fmt_num(y_top_tongue - b)} {_fmt_num(x_s2 + b)} {_fmt_num(y_top_tongue - b + rb)} "
        f"L{_fmt_num(x_s2 + b)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_s2)} {_fmt_num(y_body_top - dust_h - b)} "
        f"L{_fmt_num(x_s2)} {_fmt_num(y_body_top)} Z"
    )
    bot_lid_fill_d = (
        f"M{_fmt_num(x_back)} {_fmt_num(y_body_bot)} "
        f"L{_fmt_num(x_back)} {_fmt_num(y_body_bot + dust_h + b)} "
        f"L{_fmt_num(x_back - b)} {_fmt_num(y_body_bot + dust_h + b)} "
        f"L{_fmt_num(x_back - b)} {_fmt_num(y_bot_tongue + b - rb)} "
        f"Q{_fmt_num(x_back - b)} {_fmt_num(y_bot_tongue + b)} {_fmt_num(x_back - b + rb)} {_fmt_num(y_bot_tongue + b)} "
        f"L{_fmt_num(x_end + b - rb)} {_fmt_num(y_bot_tongue + b)} "
        f"Q{_fmt_num(x_end + b)} {_fmt_num(y_bot_tongue + b)} {_fmt_num(x_end + b)} {_fmt_num(y_bot_tongue + b - rb)} "
        f"L{_fmt_num(x_end + b)} {_fmt_num(y_body_bot)} Z"
    )

    artwork_svg = (
        f'<g id="layer-artwork">'
        # 主体与顶/底盖铺色（含 3mm 圆角外出血；粘口 x_glue..x_s1 保持纯白无油墨便于上胶）
        f'<rect x="{_fmt_num(x_s1)}" y="{_fmt_num(y_body_top - b)}" width="{_fmt_num(x_end - x_s1 + b)}" '
        f'height="{_fmt_num(H + b * 2)}" fill="{html.escape(bg_hex)}"/>'
        f'<path d="{top_lid_fill_d}" fill="{html.escape(bg_hex)}"/>'
        f'<path d="{bot_lid_fill_d}" fill="{html.escape(bg_hex)}"/>'
        # 左右青釉色侧板在上下折线处向外伸入顶/底防尘摇盖 bleed (3mm)，杜绝折痕模切露白边
        f'<rect x="{_fmt_num(x_s1)}" y="{_fmt_num(y_body_top - b)}" width="{_fmt_num(D)}" height="{_fmt_num(H + b * 2)}" fill="{html.escape(side_tint)}"/>'
        f'<rect x="{_fmt_num(x_s2)}" y="{_fmt_num(y_body_top - b)}" width="{_fmt_num(D)}" height="{_fmt_num(H + b * 2)}" fill="{html.escape(side_tint)}"/>'
        # 正面装饰细框与品牌主视觉
        f'<rect x="{_fmt_num(x_front + 4.0)}" y="{_fmt_num(y_body_top + 4.0)}" width="{_fmt_num(W - 8.0)}" '
        f'height="{_fmt_num(H - 8.0)}" fill="none" stroke="{html.escape(accent_hex)}" stroke-opacity="0.35" stroke-width="0.30"/>'
        f'{mark_group}'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y_body_top + H * 0.56)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="6.4" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y_body_top + H * 0.625)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.7" letter-spacing="0.18em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<line x1="{_fmt_num(front_cx - 10.0)}" y1="{_fmt_num(y_body_top + H * 0.67)}" x2="{_fmt_num(front_cx + 10.0)}" y2="{_fmt_num(y_body_top + H * 0.67)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-width="0.35"/>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y_body_top + H * 0.74)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.9" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y_body_bot - 10.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.7" fill="{html.escape(ink_hex)}" fill-opacity="0.72">{html.escape(net_content)}</text>'
        # 侧面 2 竖排副标
        f'<text x="{_fmt_num(x_s2 + D * 0.5)}" y="{_fmt_num(y_body_top + H * 0.5)}" text-anchor="middle" '
        f'transform="rotate(90 {_fmt_num(x_s2 + D * 0.5)} {_fmt_num(y_body_top + H * 0.5)})" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.0" letter-spacing="0.22em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        # 背面产品规格 + GS1 标高 EAN-13 矢量条形码
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y_body_top + 16.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.0" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y_body_top + 23.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.7" fill="{html.escape(ink_hex)}" fill-opacity="0.75">品牌方：{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y_body_top + 29.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.75">{html.escape(net_content)}</text>'
        f'<line x1="{_fmt_num(x_back + 8.0)}" y1="{_fmt_num(y_body_top + 35.0)}" x2="{_fmt_num(x_end - 8.0)}" y2="{_fmt_num(y_body_top + 35.0)}" '
        f'stroke="{html.escape(ink_hex)}" stroke-opacity="0.20" stroke-width="0.25"/>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y_body_top + 43.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.5" fill="{html.escape(ink_hex)}" fill-opacity="0.68">贮存条件：阴凉干燥避光处保存</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y_body_top + 49.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.5" fill="{html.escape(ink_hex)}" fill-opacity="0.68">尺寸规格：{int(round(W))} × {int(round(D))} × {int(round(H))} mm</text>'
        f'{bc_embed}'
        # 顶盖品牌小字
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y_top_lid + D * 0.54)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="4.2" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'</g>'
    )

    # 3) 压痕折线图层（#0077B6 虚线 2.5,1.8, stroke-width=0.32）
    crease_lines = [
        # 垂直压痕
        (x_s1, y_body_top, x_s1, y_body_bot),
        (x_front, y_body_top, x_front, y_body_bot),
        (x_s2, y_body_top, x_s2, y_body_bot),
        (x_back, y_body_top, x_back, y_body_bot),
        # 顶部盒盖与防尘摇盖折痕（插舌折痕避让两侧 1.2mm Slit Lock 切口）
        (x_s1, y_body_top, x_back, y_body_top),
        (x_front + slit, y_top_lid, x_s2 - slit, y_top_lid),
        # 底部盒盖与防尘摇盖折痕
        (x_s1, y_body_bot, x_end, y_body_bot),
        (x_back + slit, y_bot_lid, x_end - slit, y_bot_lid),
    ]
    crease_svg = (
        '<g id="layer-crease" fill="none" stroke="#0077B6" stroke-width="0.32" stroke-dasharray="2.5,1.8">'
        + "".join(
            f'<line x1="{_fmt_num(a)}" y1="{_fmt_num(b)}" x2="{_fmt_num(c)}" y2="{_fmt_num(d)}"/>'
            for a, b, c, d in crease_lines
        )
        + "</g>"
    )

    # 4) 模切外轮廓实线图层（#E81C6B 实线, stroke-width=0.38，含上下插舌 1.2mm Slit Lock 避让切口）
    cut_paths = [
        # 左侧斜角粘口
        f"M{_fmt_num(x_s1)} {_fmt_num(y_body_top)} L{_fmt_num(x_glue)} {_fmt_num(y_body_top + glue_bevel)} "
        f"L{_fmt_num(x_glue)} {_fmt_num(y_body_bot - glue_bevel)} L{_fmt_num(x_s1)} {_fmt_num(y_body_bot)}",
        # 顶部左侧防尘摇盖（侧面 1 上方）
        f"M{_fmt_num(x_s1)} {_fmt_num(y_body_top)} L{_fmt_num(x_s1 + 2.5)} {_fmt_num(y_body_top - dust_h)} "
        f"L{_fmt_num(x_front - 5.0)} {_fmt_num(y_body_top - dust_h)} L{_fmt_num(x_front)} {_fmt_num(y_body_top - dust_h * 0.45)} "
        f"L{_fmt_num(x_front)} {_fmt_num(y_body_top)}",
        # 顶部插舌主盖（正面 W 上方，折痕根部两侧内收 1.2mm Slit Lock 避让斜切）
        f"M{_fmt_num(x_front)} {_fmt_num(y_body_top)} L{_fmt_num(x_front)} {_fmt_num(y_top_lid)} "
        f"L{_fmt_num(x_front + slit)} {_fmt_num(y_top_lid)} "
        f"L{_fmt_num(x_front + slit)} {_fmt_num(y_top_tongue + r_t)} "
        f"Q{_fmt_num(x_front + slit)} {_fmt_num(y_top_tongue)} {_fmt_num(x_front + slit + r_t)} {_fmt_num(y_top_tongue)} "
        f"L{_fmt_num(x_s2 - slit - r_t)} {_fmt_num(y_top_tongue)} "
        f"Q{_fmt_num(x_s2 - slit)} {_fmt_num(y_top_tongue)} {_fmt_num(x_s2 - slit)} {_fmt_num(y_top_tongue + r_t)} "
        f"L{_fmt_num(x_s2 - slit)} {_fmt_num(y_top_lid)} L{_fmt_num(x_s2)} {_fmt_num(y_top_lid)} "
        f"L{_fmt_num(x_s2)} {_fmt_num(y_body_top)}",
        # 顶部右侧防尘摇盖（侧面 2 上方）
        f"M{_fmt_num(x_s2)} {_fmt_num(y_body_top)} L{_fmt_num(x_s2)} {_fmt_num(y_body_top - dust_h * 0.45)} "
        f"L{_fmt_num(x_s2 + 5.0)} {_fmt_num(y_body_top - dust_h)} L{_fmt_num(x_back - 2.5)} {_fmt_num(y_body_top - dust_h)} "
        f"L{_fmt_num(x_back)} {_fmt_num(y_body_top)}",
        # 背面顶边 + 右外边
        f"M{_fmt_num(x_back)} {_fmt_num(y_body_top)} L{_fmt_num(x_end)} {_fmt_num(y_body_top)} L{_fmt_num(x_end)} {_fmt_num(y_body_bot)}",
        # 底部插舌主盖（背面 W 下方，对称结构 + 折痕根部两侧 1.2mm Slit Lock 避让切口）
        f"M{_fmt_num(x_end)} {_fmt_num(y_body_bot)} L{_fmt_num(x_end)} {_fmt_num(y_bot_lid)} "
        f"L{_fmt_num(x_end - slit)} {_fmt_num(y_bot_lid)} "
        f"L{_fmt_num(x_end - slit)} {_fmt_num(y_bot_tongue - r_t)} "
        f"Q{_fmt_num(x_end - slit)} {_fmt_num(y_bot_tongue)} {_fmt_num(x_end - slit - r_t)} {_fmt_num(y_bot_tongue)} "
        f"L{_fmt_num(x_back + slit + r_t)} {_fmt_num(y_bot_tongue)} "
        f"Q{_fmt_num(x_back + slit)} {_fmt_num(y_bot_tongue)} {_fmt_num(x_back + slit)} {_fmt_num(y_bot_tongue - r_t)} "
        f"L{_fmt_num(x_back + slit)} {_fmt_num(y_bot_lid)} L{_fmt_num(x_back)} {_fmt_num(y_bot_lid)} "
        f"L{_fmt_num(x_back)} {_fmt_num(y_body_bot)}",
        # 底部右侧防尘摇盖（侧面 2 下方）
        f"M{_fmt_num(x_back)} {_fmt_num(y_body_bot)} L{_fmt_num(x_back - 2.5)} {_fmt_num(y_body_bot + dust_h)} "
        f"L{_fmt_num(x_s2 + 5.0)} {_fmt_num(y_body_bot + dust_h)} L{_fmt_num(x_s2)} {_fmt_num(y_body_bot + dust_h * 0.45)} "
        f"L{_fmt_num(x_s2)} {_fmt_num(y_body_bot)}",
        # 正面底边
        f"M{_fmt_num(x_s2)} {_fmt_num(y_body_bot)} L{_fmt_num(x_front)} {_fmt_num(y_body_bot)}",
        # 底部左侧防尘摇盖（侧面 1 下方）
        f"M{_fmt_num(x_front)} {_fmt_num(y_body_bot)} L{_fmt_num(x_front)} {_fmt_num(y_body_bot + dust_h * 0.45)} "
        f"L{_fmt_num(x_front - 5.0)} {_fmt_num(y_body_bot + dust_h)} L{_fmt_num(x_s1 + 2.5)} {_fmt_num(y_body_bot + dust_h)} "
        f"L{_fmt_num(x_s1)} {_fmt_num(y_body_bot)}",
    ]
    cut_svg = (
        '<g id="layer-cut" fill="none" stroke="#E81C6B" stroke-width="0.38" stroke-linejoin="round">'
        + "".join(f'<path d="{p}"/>' for p in cut_paths)
        + "</g>"
    )

    # 5) 尺寸标注图层（严格置于外侧留白区，与顶部标题保持 >= 8mm 净空）
    dim_y_top = margin_t - 7.0
    dim_x_left = margin_l - 9.0
    dim_x_right = x_end + 9.0
    dims_svg = (
        '<g id="layer-dimensions">'
        + _dim_h(x_glue, x_s1, dim_y_top, f"G {int(round(G))}mm")
        + _dim_h(x_s1, x_front, dim_y_top, f"D {int(round(D))}mm")
        + _dim_h(x_front, x_s2, dim_y_top, f"W {int(round(W))}mm")
        + _dim_h(x_s2, x_back, dim_y_top, f"D {int(round(D))}mm")
        + _dim_h(x_back, x_end, dim_y_top, f"W {int(round(W))}mm")
        + _dim_v(dim_x_left, y_body_top, y_body_bot, f"H {int(round(H))}mm", text_left=True)
        + _dim_v(dim_x_right, y_top_tongue, y_body_top, f"D+T {int(round(D + T))}mm", text_left=False)
        + _dim_v(dim_x_right, y_body_bot, y_bot_tongue, f"D+T {int(round(D + T))}mm", text_left=False)
        + _legend_and_footer(
            sheet_w,
            sheet_h,
            bleed,
            f"TUCK-BOX 包装刀版图 · {brand}",
            subtitle_text=f"{int(round(W))}×{int(round(D))}×{int(round(H))} mm · 1:1 物理尺寸",
            crease_label="CREASE 压痕折线",
        )
        + "</g>"
    )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.2f}mm" height="{sheet_h:.2f}mm" '
        f'viewBox="0 0 {sheet_w:.2f} {sheet_h:.2f}">\n'
        f'  <rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f"  {artwork_svg}\n"
        f"  {bleed_svg}\n"
        f"  {crease_svg}\n"
        f"  {cut_svg}\n"
        f"  {dims_svg}\n"
        f"</svg>\n"
    )
    return svg_text, sheet_w, sheet_h


def _build_bottle_label_svg(
    *,
    W: float,
    H: float,
    bleed: float,
    brand: str,
    subtitle: str,
    product_name: str,
    net_content: str,
    barcode_res: dict[str, Any],
    theme: dict[str, Any],
    style: str,
) -> tuple[str, float, float]:
    """构建瓶身环绕标签（bottle-label）1:1 物理毫米刀版 SVG。"""
    overlap = 8.0
    margin_l, margin_r = 20.0, 20.0
    margin_t, margin_b = 34.0, 28.0  # >= 26mm 顶部留白，确保主副标题与尺寸标注间 >= 8mm 净空

    x0, y0 = margin_l, margin_t
    x1, y1 = x0 + W, y0 + H
    sheet_w = round(x1 + margin_r, 2)
    sheet_h = round(y1 + margin_b, 2)

    bg_hex = theme.get("bg", "#F3F5F2")
    ink_hex = theme.get("ink", "#18221D")
    accent_hex = theme.get("accent", "#1F5E51")
    L, C, hue = hex_to_oklch(accent_hex)
    strip_hex = nudge_away_from_tailwind(oklch_to_hex(min(0.94, max(0.86, L + 0.40)), min(0.028, C * 0.38), hue))

    # 1) 外出血图层
    bleed_svg = (
        f'<g id="layer-bleed" fill="none" stroke="#2D8659" stroke-width="0.32" stroke-dasharray="1.5,1.5">'
        f'<rect x="{_fmt_num(x0 - bleed)}" y="{_fmt_num(y0 - bleed)}" '
        f'width="{_fmt_num(W + bleed * 2)}" height="{_fmt_num(H + bleed * 2)}"/>'
        f'</g>'
    )

    # 2) 标签印前画面（左区品牌理念 + 中央正标区 + 右侧背标与 GS1 标高 EAN-13 条形码）
    usable_x0 = x0 + overlap
    usable_w = max(40.0, W - overlap * 2)
    front_cx = usable_x0 + usable_w * 0.42
    back_x0 = usable_x0 + usable_w * 0.68
    back_w = usable_x0 + usable_w - back_x0
    back_cx = back_x0 + back_w * 0.5

    mark_size = min(H * 0.36, 24.0)
    mark_group = _build_mark_svg_group(brand, theme, style, front_cx, y0 + H * 0.30, mark_size)

    # 抬高背标条码并确保白底静区框底边与底部装饰横线 (y1 - 5.0) 之间保留 >= 3.5mm 清晰留白
    bc_w = min(back_w - 6.0, 38.0)
    bc_h = round(bc_w * (barcode_res["height"] / max(1.0, float(barcode_res["width"]))), 2)
    bc_y = y1 - 10.2 - bc_h  # 静区框底边 = bc_y + bc_h + 1.2 = y1 - 9.0，距底装饰线 (y1 - 5.0) 留白 4.0mm >= 3.5mm
    bc_embed = _embed_barcode_in_mm(barcode_res, back_cx - bc_w * 0.5, bc_y, bc_w, bc_h)

    artwork_svg = (
        f'<g id="layer-artwork">'
        f'<rect x="{_fmt_num(x0 - bleed)}" y="{_fmt_num(y0 - bleed)}" '
        f'width="{_fmt_num(W + bleed * 2)}" height="{_fmt_num(H + bleed * 2)}" fill="{html.escape(bg_hex)}"/>'
        f'<rect x="{_fmt_num(x0 - bleed)}" y="{_fmt_num(y0 - bleed)}" '
        f'width="{_fmt_num(overlap + bleed + usable_w * 0.19)}" height="{_fmt_num(H + bleed * 2)}" fill="{html.escape(strip_hex)}"/>'
        # 装饰横线左右各距搭接蓝虚线内缩 3mm，绝不顶死在参考线上
        f'<line x1="{_fmt_num(usable_x0 + 3.0)}" y1="{_fmt_num(y0 + 5.0)}" x2="{_fmt_num(x1 - overlap - 3.0)}" y2="{_fmt_num(y0 + 5.0)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-opacity="0.35" stroke-width="0.28"/>'
        f'<line x1="{_fmt_num(usable_x0 + 3.0)}" y1="{_fmt_num(y1 - 5.0)}" x2="{_fmt_num(x1 - overlap - 3.0)}" y2="{_fmt_num(y1 - 5.0)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-opacity="0.35" stroke-width="0.28"/>'
        # 左侧竖排副标
        f'<text x="{_fmt_num(usable_x0 + usable_w * 0.095)}" y="{_fmt_num(y0 + H * 0.50)}" text-anchor="middle" '
        f'transform="rotate(-90 {_fmt_num(usable_x0 + usable_w * 0.095)} {_fmt_num(y0 + H * 0.50)})" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.8" letter-spacing="0.20em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        # 中央正标区
        f'{mark_group}'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y0 + H * 0.61)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="6.0" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y0 + H * 0.74)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.6" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(y0 + H * 0.85)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.5" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        # 右侧背标区与清晰白底 GS1 标高 EAN-13 条形码
        f'<line x1="{_fmt_num(back_x0 - 2.0)}" y1="{_fmt_num(y0 + 9.0)}" x2="{_fmt_num(back_x0 - 2.0)}" y2="{_fmt_num(y1 - 9.0)}" '
        f'stroke="{html.escape(ink_hex)}" stroke-opacity="0.18" stroke-width="0.25"/>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y0 + 13.5)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.0" font-weight="600" fill="{html.escape(ink_hex)}">成分与净含量</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y0 + 20.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.80">{html.escape(net_content)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(y0 + 26.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.3" fill="{html.escape(ink_hex)}" fill-opacity="0.68">天然植物精油 · 避光阴凉保存</text>'
        f'{bc_embed}'
        f'</g>'
    )

    # 3) 左右 8mm 搭接参考线（保留 layer-crease 图层 ID 以维持接口与单测兼容）
    crease_svg = (
        f'<g id="layer-crease" fill="none" stroke="#0077B6" stroke-width="0.32" stroke-dasharray="2.5,1.8">'
        f'<line x1="{_fmt_num(x0 + overlap)}" y1="{_fmt_num(y0)}" x2="{_fmt_num(x0 + overlap)}" y2="{_fmt_num(y1)}"/>'
        f'<line x1="{_fmt_num(x1 - overlap)}" y1="{_fmt_num(y0)}" x2="{_fmt_num(x1 - overlap)}" y2="{_fmt_num(y1)}"/>'
        f'</g>'
    )

    # 4) 模切外轮廓实线
    cut_svg = (
        f'<g id="layer-cut" fill="none" stroke="#E81C6B" stroke-width="0.38">'
        f'<rect x="{_fmt_num(x0)}" y="{_fmt_num(y0)}" width="{_fmt_num(W)}" height="{_fmt_num(H)}"/>'
        f'</g>'
    )

    # 5) 尺寸标注与图例（横向标注置于刀版上沿外 7mm，图例严谨标注 OVERLAP 搭接参考线）
    dims_svg = (
        '<g id="layer-dimensions">'
        + _dim_h(x0, x1, y0 - 7.0, f"W {int(round(W))}mm（含左右 {int(overlap)}mm 搭接区）")
        + _dim_v(x0 - 8.5, y0, y1, f"H {int(round(H))}mm", text_left=True)
        + _legend_and_footer(
            sheet_w,
            sheet_h,
            bleed,
            f"BOTTLE-LABEL 瓶贴刀版图 · {brand}",
            subtitle_text=f"{int(round(W))}×{int(round(H))} mm · 1:1 物理尺寸",
            crease_label=f"OVERLAP 搭接参考线 ({int(overlap)}mm)",
        )
        + "</g>"
    )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.2f}mm" height="{sheet_h:.2f}mm" '
        f'viewBox="0 0 {sheet_w:.2f} {sheet_h:.2f}">\n'
        f'  <rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f"  {artwork_svg}\n"
        f"  {bleed_svg}\n"
        f"  {crease_svg}\n"
        f"  {cut_svg}\n"
        f"  {dims_svg}\n"
        f"</svg>\n"
    )
    return svg_text, sheet_w, sheet_h


def _build_mailer_box_svg(
    *,
    W: float,
    D: float,
    H: float,
    bleed: float,
    brand: str,
    subtitle: str,
    product_name: str,
    net_content: str,
    barcode_res: dict[str, Any],
    theme: dict[str, Any],
    style: str,
) -> tuple[str, float, float]:
    """构建 FEFCO 0427 电商飞机盒（mailer-box）1:1 物理毫米刀版 SVG。"""
    b = float(bleed)
    tuck_h = min(H, 48.0)
    wing_w = min(H * 0.78, 36.0)
    ear_h = min(H * 0.85, 38.0)
    lip_h = min(H * 0.42, 20.0)
    bevel = min(8.0, wing_w * 0.28)
    r_tuck = min(5.0, tuck_h * 0.18)
    ear_bevel = min(5.0, H * 0.14)

    margin_l, margin_r = 34.0, 34.0
    margin_t, margin_b = 34.0, 32.0

    # 水平节点：左内翻折壁 H + 左外侧壁 H + 底板/顶盖 W + 右外侧壁 H + 右内翻折壁 H
    x_li = margin_l
    x_lo = x_li + H
    x_bl = x_lo + H
    x_br = x_bl + W
    x_ro = x_br + H
    x_ri = x_ro + H

    # 垂直节点：顶盖前锁舌 tuck_h + 顶盖 D + 背墙 H + 底板 D + 前卷折墙 H + 折叠插耳 lip_h
    y_tuck = margin_t
    y_lid = y_tuck + tuck_h
    y_back = y_lid + D
    y_base = y_back + H
    y_front = y_base + D
    y_lip = y_front + H
    y_end = y_lip + lip_h

    # 双侧壁 4 个长圆锁口与配套 4 个外凸倒角圆头锁扣插舌几何参数
    slot_len = min(18.0, D * 0.16)
    slot_w = 3.2
    slot_y1 = y_base + D * 0.25 - slot_len * 0.5
    slot_y2 = y_base + D * 0.75 - slot_len * 0.5
    tab_depth = round(min(8.5, H * 0.20), 2)
    tab_chamfer = round(min(2.2, slot_len * 0.14), 2)
    r_tab = round(min(1.8, tab_depth * 0.22), 2)

    sheet_w = round(x_ri + margin_r, 2)
    sheet_h = round(y_end + margin_b, 2)

    bg_hex = theme.get("bg", "#F3F5F2")
    ink_hex = theme.get("ink", "#18221D")
    accent_hex = theme.get("accent", "#1F5E51")
    L_val, C_val, hue = hex_to_oklch(accent_hex)
    side_tint = nudge_away_from_tailwind(
        oklch_to_hex(min(0.95, max(0.88, L_val + 0.42)), min(0.025, C_val * 0.35), hue)
    )

    def _right_tab_cut(ty0: float, ty1: float) -> str:
        tx_out = x_ri + tab_depth
        return (
            f"L{_fmt_num(x_ri)} {_fmt_num(ty0)} "
            f"L{_fmt_num(tx_out - r_tab)} {_fmt_num(ty0 + tab_chamfer)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer)} {_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer + r_tab)} "
            f"L{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer - r_tab)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer)} {_fmt_num(tx_out - r_tab)} {_fmt_num(ty1 - tab_chamfer)} "
            f"L{_fmt_num(x_ri)} {_fmt_num(ty1)} "
        )

    def _left_tab_cut(ty0: float, ty1: float) -> str:
        tx_out = x_li - tab_depth
        return (
            f"L{_fmt_num(x_li)} {_fmt_num(ty1)} "
            f"L{_fmt_num(tx_out + r_tab)} {_fmt_num(ty1 - tab_chamfer)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer)} {_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer - r_tab)} "
            f"L{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer + r_tab)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer)} {_fmt_num(tx_out + r_tab)} {_fmt_num(ty0 + tab_chamfer)} "
            f"L{_fmt_num(x_li)} {_fmt_num(ty0)} "
        )

    def _right_tab_bleed(ty0: float, ty1: float) -> str:
        tx_out = x_ri + tab_depth + b
        return (
            f"L{_fmt_num(x_ri + b)} {_fmt_num(ty0 - b)} "
            f"L{_fmt_num(tx_out - r_tab)} {_fmt_num(ty0 + tab_chamfer - b)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer - b)} {_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer + r_tab - b * 0.5)} "
            f"L{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer - r_tab + b * 0.5)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer + b)} {_fmt_num(tx_out - r_tab)} {_fmt_num(ty1 - tab_chamfer + b)} "
            f"L{_fmt_num(x_ri + b)} {_fmt_num(ty1 + b)} "
        )

    def _left_tab_bleed(ty0: float, ty1: float) -> str:
        tx_out = x_li - tab_depth - b
        return (
            f"L{_fmt_num(x_li - b)} {_fmt_num(ty1 + b)} "
            f"L{_fmt_num(tx_out + r_tab)} {_fmt_num(ty1 - tab_chamfer + b)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer + b)} {_fmt_num(tx_out)} {_fmt_num(ty1 - tab_chamfer - r_tab + b * 0.5)} "
            f"L{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer + r_tab - b * 0.5)} "
            f"Q{_fmt_num(tx_out)} {_fmt_num(ty0 + tab_chamfer - b)} {_fmt_num(tx_out + r_tab)} {_fmt_num(ty0 + tab_chamfer - b)} "
            f"L{_fmt_num(x_li - b)} {_fmt_num(ty0 - b)} "
        )

    # 1) 完整外模切轮廓 +bleed 闭合外出血路径（紧贴外轮廓与 4 个凸出锁扣插舌外扩）
    rb = r_tuck + b
    bleed_path_d = (
        f"M{_fmt_num(x_bl - b)} {_fmt_num(y_tuck - b + rb)} "
        f"Q{_fmt_num(x_bl - b)} {_fmt_num(y_tuck - b)} {_fmt_num(x_bl - b + rb)} {_fmt_num(y_tuck - b)} "
        f"L{_fmt_num(x_br + b - rb)} {_fmt_num(y_tuck - b)} "
        f"Q{_fmt_num(x_br + b)} {_fmt_num(y_tuck - b)} {_fmt_num(x_br + b)} {_fmt_num(y_tuck - b + rb)} "
        f"L{_fmt_num(x_br + b)} {_fmt_num(y_lid - b)} "
        # 顶盖右侧倒角防尘插翼外出血
        f"L{_fmt_num(x_br + wing_w + b)} {_fmt_num(y_lid + bevel - b)} "
        f"L{_fmt_num(x_br + wing_w + b)} {_fmt_num(y_back - bevel + b)} "
        f"L{_fmt_num(x_br + b)} {_fmt_num(y_back + b)} "
        # 背墙右侧与右外侧壁上方梯形防尘耳翼外出血
        f"L{_fmt_num(x_br + b)} {_fmt_num(y_base - ear_h - b)} "
        f"L{_fmt_num(x_ro - ear_bevel + b)} {_fmt_num(y_base - ear_h - b)} "
        f"L{_fmt_num(x_ro + b)} {_fmt_num(y_base - b)} "
        # 右双层侧壁外轮廓外出血（含 2 个外凸锁扣插舌绕行）
        f"L{_fmt_num(x_ri + b)} {_fmt_num(y_base - b)} "
        + _right_tab_bleed(slot_y1, slot_y1 + slot_len)
        + _right_tab_bleed(slot_y2, slot_y2 + slot_len)
        + f"L{_fmt_num(x_ri + b)} {_fmt_num(y_front + b)} "
        f"L{_fmt_num(x_ro + b)} {_fmt_num(y_front + b)} "
        # 右外侧壁下方梯形防尘耳翼外出血
        f"L{_fmt_num(x_ro - ear_bevel + b)} {_fmt_num(y_front + ear_h + b)} "
        f"L{_fmt_num(x_br + b)} {_fmt_num(y_front + ear_h + b)} "
        # 前卷折墙与底部折叠插耳外出血
        f"L{_fmt_num(x_br + b)} {_fmt_num(y_lip + b)} "
        f"L{_fmt_num(x_br - bevel + b)} {_fmt_num(y_end + b)} "
        f"L{_fmt_num(x_bl + bevel - b)} {_fmt_num(y_end + b)} "
        f"L{_fmt_num(x_bl - b)} {_fmt_num(y_lip + b)} "
        # 左外侧壁下方梯形防尘耳翼外出血
        f"L{_fmt_num(x_bl - b)} {_fmt_num(y_front + ear_h + b)} "
        f"L{_fmt_num(x_lo + ear_bevel - b)} {_fmt_num(y_front + ear_h + b)} "
        f"L{_fmt_num(x_lo - b)} {_fmt_num(y_front + b)} "
        # 左双层侧壁外轮廓外出血（含 2 个外凸锁扣插舌绕行）
        f"L{_fmt_num(x_li - b)} {_fmt_num(y_front + b)} "
        + _left_tab_bleed(slot_y2, slot_y2 + slot_len)
        + _left_tab_bleed(slot_y1, slot_y1 + slot_len)
        + f"L{_fmt_num(x_li - b)} {_fmt_num(y_base - b)} "
        f"L{_fmt_num(x_lo - b)} {_fmt_num(y_base - b)} "
        # 左外侧壁上方梯形防尘耳翼外出血
        f"L{_fmt_num(x_lo + ear_bevel - b)} {_fmt_num(y_base - ear_h - b)} "
        f"L{_fmt_num(x_bl - b)} {_fmt_num(y_base - ear_h - b)} "
        # 背墙左侧与顶盖左侧倒角防尘插翼外出血
        f"L{_fmt_num(x_bl - b)} {_fmt_num(y_back + b)} "
        f"L{_fmt_num(x_bl - wing_w - b)} {_fmt_num(y_back - bevel + b)} "
        f"L{_fmt_num(x_bl - wing_w - b)} {_fmt_num(y_lid + bevel - b)} "
        f"L{_fmt_num(x_bl - b)} {_fmt_num(y_lid - b)} Z"
    )
    bleed_svg = (
        f'<g id="layer-bleed" fill="none" stroke="#2D8659" stroke-width="0.32" '
        f'stroke-dasharray="1.5,1.5" stroke-linejoin="round">'
        f'<path d="{bleed_path_d}"/>'
        f"</g>"
    )

    # 2) 印前画面图层（顶盖品牌主视觉旋转 180° 确保正面开盒正向阅读 + 底板规格与 EAN-13 条形码）
    cx = x_bl + W * 0.5
    lid_cx = cx
    lid_cy = y_lid + D * 0.5
    mark_size = min(W * 0.22, D * 0.34, 34.0)
    mark_group = _build_mark_svg_group(brand, theme, style, cx, y_lid + D * 0.30, mark_size)

    bc_w = min(W * 0.36, 46.0)
    bc_h = round(bc_w * (barcode_res["height"] / max(1.0, float(barcode_res["width"]))), 2)
    bc_x = cx - bc_w * 0.5
    bc_y = y_front - bc_h - 14.0
    bc_embed = _embed_barcode_in_mm(barcode_res, bc_x, bc_y, bc_w, bc_h)

    artwork_svg = (
        f'<g id="layer-artwork">'
        f'<g clip-path="url(#mailer-bleed-clip)">'
        f'<path d="{bleed_path_d}" fill="{html.escape(bg_hex)}"/>'
        f'<rect x="{_fmt_num(x_li - tab_depth - b)}" y="{_fmt_num(y_base - ear_h - b)}" '
        f'width="{_fmt_num(H * 2 + tab_depth + b)}" height="{_fmt_num(D + ear_h * 2 + b * 2)}" fill="{html.escape(side_tint)}"/>'
        f'<rect x="{_fmt_num(x_br)}" y="{_fmt_num(y_base - ear_h - b)}" '
        f'width="{_fmt_num(H * 2 + tab_depth + b)}" height="{_fmt_num(D + ear_h * 2 + b * 2)}" fill="{html.escape(side_tint)}"/>'
        f'<rect x="{_fmt_num(x_bl - b)}" y="{_fmt_num(y_back)}" width="{_fmt_num(W + b * 2)}" height="{_fmt_num(H)}" fill="{html.escape(side_tint)}"/>'
        f'<rect x="{_fmt_num(x_bl - b)}" y="{_fmt_num(y_front)}" width="{_fmt_num(W + b * 2)}" height="{_fmt_num(H + lip_h + b)}" fill="{html.escape(side_tint)}"/>'
        f"</g>"
        f'<g id="mailer-lid-artwork" transform="rotate(180 {_fmt_num(lid_cx)} {_fmt_num(lid_cy)})">'
        f'<rect x="{_fmt_num(x_bl + 6.0)}" y="{_fmt_num(y_lid + 6.0)}" width="{_fmt_num(W - 12.0)}" '
        f'height="{_fmt_num(D - 12.0)}" fill="none" stroke="{html.escape(accent_hex)}" stroke-opacity="0.35" stroke-width="0.32"/>'
        f"{mark_group}"
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_lid + D * 0.58)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="8.0" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_lid + D * 0.67)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.2" letter-spacing="0.22em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<line x1="{_fmt_num(cx - 22.0)}" y1="{_fmt_num(y_lid + D * 0.73)}" x2="{_fmt_num(cx + 22.0)}" y2="{_fmt_num(y_lid + D * 0.73)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-width="0.38"/>'
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_lid + D * 0.83)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.6" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f"</g>"
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_back + H * 0.56)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.4" letter-spacing="0.20em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_base + 18.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.4" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_base + 26.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.0" fill="{html.escape(ink_hex)}" fill-opacity="0.78">品牌方：{html.escape(brand)} · {html.escape(net_content)}</text>'
        f'<text x="{_fmt_num(cx)}" y="{_fmt_num(y_base + 33.5)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.8" fill="{html.escape(ink_hex)}" fill-opacity="0.72">'
        f"FEFCO 0427 · {int(round(W))} × {int(round(D))} × {int(round(H))} mm · 瓦楞 E 坑建议</text>"
        f'<line x1="{_fmt_num(x_bl + 18.0)}" y1="{_fmt_num(y_base + 40.0)}" x2="{_fmt_num(x_br - 18.0)}" y2="{_fmt_num(y_base + 40.0)}" '
        f'stroke="{html.escape(ink_hex)}" stroke-opacity="0.20" stroke-width="0.25"/>'
        f"{bc_embed}"
        f"</g>"
    )

    # 3) 压痕折线图层（#0077B6 虚线；底板左右压痕在 4 个品红长圆锁口处分段断开避让）
    crease_lines = [
        (x_bl, y_lid, x_br, y_lid),
        (x_bl, y_back, x_br, y_back),
        (x_lo, y_base, x_ro, y_base),
        (x_lo, y_front, x_ro, y_front),
        (x_bl, y_lip, x_br, y_lip),
        (x_bl, y_lid, x_bl, y_back),
        (x_br, y_lid, x_br, y_back),
        (x_lo, y_base, x_lo, y_front),
        (x_bl, y_base, x_bl, slot_y1),
        (x_bl, slot_y1 + slot_len, x_bl, slot_y2),
        (x_bl, slot_y2 + slot_len, x_bl, y_front),
        (x_br, y_base, x_br, slot_y1),
        (x_br, slot_y1 + slot_len, x_br, slot_y2),
        (x_br, slot_y2 + slot_len, x_br, y_front),
        (x_ro, y_base, x_ro, y_front),
    ]
    crease_svg = (
        '<g id="layer-crease" fill="none" stroke="#0077B6" stroke-width="0.32" stroke-dasharray="2.5,1.8">'
        + "".join(
            f'<line x1="{_fmt_num(a)}" y1="{_fmt_num(b)}" x2="{_fmt_num(c)}" y2="{_fmt_num(d)}"/>'
            for a, b, c, d in crease_lines
        )
        + "</g>"
    )

    # 4) 模切实线图层（#E81C6B 实线，含 4 条前后墙/防尘翼垂直开刀线、4 个锁口槽与 4 个外凸锁扣插舌）
    cut_paths = [
        f"M{_fmt_num(x_bl)} {_fmt_num(y_lid)} L{_fmt_num(x_bl)} {_fmt_num(y_tuck + r_tuck)} "
        f"Q{_fmt_num(x_bl)} {_fmt_num(y_tuck)} {_fmt_num(x_bl + r_tuck)} {_fmt_num(y_tuck)} "
        f"L{_fmt_num(x_br - r_tuck)} {_fmt_num(y_tuck)} "
        f"Q{_fmt_num(x_br)} {_fmt_num(y_tuck)} {_fmt_num(x_br)} {_fmt_num(y_tuck + r_tuck)} "
        f"L{_fmt_num(x_br)} {_fmt_num(y_lid)} "
        f"L{_fmt_num(x_br + wing_w)} {_fmt_num(y_lid + bevel)} "
        f"L{_fmt_num(x_br + wing_w)} {_fmt_num(y_back - bevel)} "
        f"L{_fmt_num(x_br)} {_fmt_num(y_back)} L{_fmt_num(x_br)} {_fmt_num(y_base)}",
        f"M{_fmt_num(x_br)} {_fmt_num(y_base)} L{_fmt_num(x_br)} {_fmt_num(y_base - ear_h)} "
        f"L{_fmt_num(x_ro - ear_bevel)} {_fmt_num(y_base - ear_h)} L{_fmt_num(x_ro)} {_fmt_num(y_base)} "
        f"L{_fmt_num(x_ri)} {_fmt_num(y_base)} "
        + _right_tab_cut(slot_y1, slot_y1 + slot_len)
        + _right_tab_cut(slot_y2, slot_y2 + slot_len)
        + f"L{_fmt_num(x_ri)} {_fmt_num(y_front)} "
        f"L{_fmt_num(x_ro)} {_fmt_num(y_front)} L{_fmt_num(x_ro - ear_bevel)} {_fmt_num(y_front + ear_h)} "
        f"L{_fmt_num(x_br)} {_fmt_num(y_front + ear_h)} L{_fmt_num(x_br)} {_fmt_num(y_front)}",
        f"M{_fmt_num(x_br)} {_fmt_num(y_front)} L{_fmt_num(x_br)} {_fmt_num(y_lip)} "
        f"L{_fmt_num(x_br - bevel)} {_fmt_num(y_end)} L{_fmt_num(x_bl + bevel)} {_fmt_num(y_end)} "
        f"L{_fmt_num(x_bl)} {_fmt_num(y_lip)} L{_fmt_num(x_bl)} {_fmt_num(y_front)}",
        f"M{_fmt_num(x_bl)} {_fmt_num(y_front)} L{_fmt_num(x_bl)} {_fmt_num(y_front + ear_h)} "
        f"L{_fmt_num(x_lo + ear_bevel)} {_fmt_num(y_front + ear_h)} L{_fmt_num(x_lo)} {_fmt_num(y_front)} "
        f"L{_fmt_num(x_li)} {_fmt_num(y_front)} "
        + _left_tab_cut(slot_y2, slot_y2 + slot_len)
        + _left_tab_cut(slot_y1, slot_y1 + slot_len)
        + f"L{_fmt_num(x_li)} {_fmt_num(y_base)} "
        f"L{_fmt_num(x_lo)} {_fmt_num(y_base)} L{_fmt_num(x_lo + ear_bevel)} {_fmt_num(y_base - ear_h)} "
        f"L{_fmt_num(x_bl)} {_fmt_num(y_base - ear_h)} L{_fmt_num(x_bl)} {_fmt_num(y_base)}",
        f"M{_fmt_num(x_bl)} {_fmt_num(y_base)} L{_fmt_num(x_bl)} {_fmt_num(y_back)} "
        f"L{_fmt_num(x_bl - wing_w)} {_fmt_num(y_back - bevel)} "
        f"L{_fmt_num(x_bl - wing_w)} {_fmt_num(y_lid + bevel)} L{_fmt_num(x_bl)} {_fmt_num(y_lid)}",
    ]
    ear_cut_slits = [
        (x_bl, y_back, x_bl, y_base),
        (x_br, y_back, x_br, y_base),
        (x_bl, y_front, x_bl, y_lip),
        (x_br, y_front, x_br, y_lip),
    ]
    lock_slots = [
        (x_bl - slot_w * 0.5, slot_y1, slot_w, slot_len),
        (x_bl - slot_w * 0.5, slot_y2, slot_w, slot_len),
        (x_br - slot_w * 0.5, slot_y1, slot_w, slot_len),
        (x_br - slot_w * 0.5, slot_y2, slot_w, slot_len),
    ]
    cut_svg = (
        '<g id="layer-cut" data-lock-tabs="4" fill="none" stroke="#E81C6B" stroke-width="0.38" stroke-linejoin="round">'
        + "".join(f'<path d="{p}"/>' for p in cut_paths)
        + "".join(
            f'<line data-role="ear-cut-slit" x1="{_fmt_num(a)}" y1="{_fmt_num(b)}" x2="{_fmt_num(c)}" y2="{_fmt_num(d)}"/>'
            for a, b, c, d in ear_cut_slits
        )
        + "".join(
            f'<rect x="{_fmt_num(sx0)}" y="{_fmt_num(sy0)}" width="{_fmt_num(sw)}" height="{_fmt_num(sh)}" rx="0.8"/>'
            for sx0, sy0, sw, sh in lock_slots
        )
        + "</g>"
    )

    # 5) 尺寸标注与图例
    dim_y_top = margin_t - 7.5
    dims_svg = (
        '<g id="layer-dimensions">'
        + _dim_h(x_li, x_lo, dim_y_top, f"H {int(round(H))}mm")
        + _dim_h(x_lo, x_bl, dim_y_top, f"H {int(round(H))}mm")
        + _dim_h(x_bl, x_br, dim_y_top, f"W {int(round(W))}mm")
        + _dim_h(x_br, x_ro, dim_y_top, f"H {int(round(H))}mm")
        + _dim_h(x_ro, x_ri, dim_y_top, f"H {int(round(H))}mm")
        + _dim_v(x_li - tab_depth - 10.0, y_lid, y_back, f"顶盖 D {int(round(D))}mm", text_left=True)
        + _dim_v(x_li - tab_depth - 10.0, y_base, y_front, f"底板 D {int(round(D))}mm", text_left=True)
        + _dim_v(x_ri + tab_depth + 10.0, y_back, y_base, f"背墙 H {int(round(H))}mm", text_left=False)
        + _dim_v(x_ri + tab_depth + 10.0, y_front, y_lip, f"前墙 H {int(round(H))}mm", text_left=False)
        + _legend_and_footer(
            sheet_w,
            sheet_h,
            bleed,
            f"MAILER-BOX 飞机盒刀版图 (FEFCO 0427) · {brand}",
            subtitle_text=f"{int(round(W))}×{int(round(D))}×{int(round(H))} mm · 1:1 物理尺寸",
            crease_label="CREASE 压痕折线",
        )
        + "</g>"
    )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.2f}mm" height="{sheet_h:.2f}mm" '
        f'viewBox="0 0 {sheet_w:.2f} {sheet_h:.2f}">\n'
        f'  <defs><clipPath id="mailer-bleed-clip"><path d="{bleed_path_d}"/></clipPath></defs>\n'
        f'  <rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f"  {artwork_svg}\n"
        f"  {bleed_svg}\n"
        f"  {crease_svg}\n"
        f"  {cut_svg}\n"
        f"  {dims_svg}\n"
        f"</svg>\n"
    )
    return svg_text, sheet_w, sheet_h


def _build_pillow_box_svg(
    *,
    W: float,
    H: float,
    bleed: float,
    brand: str,
    subtitle: str,
    product_name: str,
    net_content: str,
    barcode_res: dict[str, Any],
    theme: dict[str, Any],
    style: str,
) -> tuple[str, float, float]:
    """构建弧形枕头礼盒（pillow-box）1:1 物理毫米刀版 SVG。"""
    b = float(bleed)
    arc_h = round(min(26.0, W * 0.22), 2)
    glue_w = 14.0
    glue_bevel = min(8.0, H * 0.08)
    r_notch = 8.0

    # 经过弧端点与弧顶点的真实圆弧半径 R = ((W/2)^2 + arc_h^2) / (2 * arc_h)
    half_w = W * 0.5
    R = ((half_w * half_w) + (arc_h * arc_h)) / max(2.0 * arc_h, 1e-6)
    R_b = R + b

    margin_l, margin_r = 24.0, 24.0
    margin_t, margin_b = 34.0, 32.0

    x_front = margin_l
    x_back = x_front + W
    x_glue = x_back + W
    x_end = x_glue + glue_w

    y_top_peak = margin_t
    y_body_top = y_top_peak + arc_h
    y_body_bot = y_body_top + H
    y_bot_peak = y_body_bot + arc_h

    sheet_w = round(x_end + margin_r, 2)
    sheet_h = round(y_bot_peak + margin_b, 2)

    bg_hex = theme.get("bg", "#F3F5F2")
    ink_hex = theme.get("ink", "#18221D")
    accent_hex = theme.get("accent", "#1F5E51")
    L_val, C_val, hue = hex_to_oklch(accent_hex)
    back_tint = nudge_away_from_tailwind(
        oklch_to_hex(min(0.96, max(0.89, L_val + 0.44)), min(0.022, C_val * 0.30), hue)
    )

    # 1) 外出血闭合轮廓（外凸圆弧按 R+b 外扩 + 右侧粘口外扩）
    bleed_path_d = (
        f"M{_fmt_num(x_front - b)} {_fmt_num(y_body_top)} "
        f"A{_fmt_num(R_b)} {_fmt_num(R_b)} 0 0 1 {_fmt_num(x_back)} {_fmt_num(y_body_top - b)} "
        f"A{_fmt_num(R_b)} {_fmt_num(R_b)} 0 0 1 {_fmt_num(x_glue + b)} {_fmt_num(y_body_top)} "
        f"L{_fmt_num(x_end + b)} {_fmt_num(y_body_top + glue_bevel - b * 0.3)} "
        f"L{_fmt_num(x_end + b)} {_fmt_num(y_body_bot - glue_bevel + b * 0.3)} "
        f"L{_fmt_num(x_glue + b)} {_fmt_num(y_body_bot)} "
        f"A{_fmt_num(R_b)} {_fmt_num(R_b)} 0 0 1 {_fmt_num(x_back)} {_fmt_num(y_body_bot + b)} "
        f"A{_fmt_num(R_b)} {_fmt_num(R_b)} 0 0 1 {_fmt_num(x_front - b)} {_fmt_num(y_body_bot)} Z"
    )
    bleed_svg = (
        f'<g id="layer-bleed" fill="none" stroke="#2D8659" stroke-width="0.32" '
        f'stroke-dasharray="1.5,1.5" stroke-linejoin="round">'
        f'<path d="{bleed_path_d}"/>'
        f"</g>"
    )

    # 2) 印前画面（严格位于前板与背板中央安全区，避开上下内凹弧线）
    front_cx = x_front + W * 0.5
    back_cx = x_back + W * 0.5
    safe_top = y_body_top + arc_h + 6.0
    safe_bot = y_body_bot - arc_h - 6.0
    safe_h = max(30.0, safe_bot - safe_top)

    mark_size = min(W * 0.34, safe_h * 0.36, 28.0)
    mark_group = _build_mark_svg_group(brand, theme, style, front_cx, safe_top + safe_h * 0.28, mark_size)

    bc_w = min(W - 20.0, 42.0)
    bc_h = round(bc_w * (barcode_res["height"] / max(1.0, float(barcode_res["width"]))), 2)
    bc_y = safe_bot - bc_h - 4.0
    bc_embed = _embed_barcode_in_mm(barcode_res, back_cx - bc_w * 0.5, bc_y, bc_w, bc_h)

    artwork_svg = (
        f'<g id="layer-artwork">'
        f'<g clip-path="url(#pillow-bleed-clip)">'
        f'<path d="{bleed_path_d}" fill="{html.escape(bg_hex)}"/>'
        f'<rect x="{_fmt_num(x_back)}" y="{_fmt_num(y_top_peak - b - 10.0)}" '
        f'width="{_fmt_num(W + glue_w + b + 10.0)}" height="{_fmt_num(y_bot_peak - y_top_peak + b * 2 + 20.0)}" '
        f'fill="{html.escape(back_tint)}"/>'
        f"</g>"
        f"{mark_group}"
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(safe_top + safe_h * 0.62)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="6.8" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(safe_top + safe_h * 0.72)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.9" letter-spacing="0.18em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<line x1="{_fmt_num(front_cx - 14.0)}" y1="{_fmt_num(safe_top + safe_h * 0.79)}" x2="{_fmt_num(front_cx + 14.0)}" y2="{_fmt_num(safe_top + safe_h * 0.79)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-width="0.34"/>'
        f'<text x="{_fmt_num(front_cx)}" y="{_fmt_num(safe_top + safe_h * 0.90)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.0" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(safe_top + 10.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.0" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(safe_top + 18.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.8" fill="{html.escape(ink_hex)}" fill-opacity="0.78">品牌方：{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(safe_top + 25.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.75">{html.escape(net_content)}</text>'
        f'<text x="{_fmt_num(back_cx)}" y="{_fmt_num(safe_top + 32.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.5" fill="{html.escape(ink_hex)}" fill-opacity="0.68">'
        f"尺寸：{int(round(W))} × {int(round(H))} mm · 弧弦高 {_fmt_num(arc_h)} mm</text>"
        f"{bc_embed}"
        f"</g>"
    )

    # 3) 压痕折线图层：竖直折痕 + 上下两端内凹圆弧压痕（真实圆半径 R）
    crease_svg = (
        '<g id="layer-crease" fill="none" stroke="#0077B6" stroke-width="0.32" stroke-dasharray="2.5,1.8">'
        f'<line x1="{_fmt_num(x_back)}" y1="{_fmt_num(y_body_top)}" x2="{_fmt_num(x_back)}" y2="{_fmt_num(y_body_bot)}"/>'
        f'<line x1="{_fmt_num(x_glue)}" y1="{_fmt_num(y_body_top)}" x2="{_fmt_num(x_glue)}" y2="{_fmt_num(y_body_bot)}"/>'
        f'<path d="M{_fmt_num(x_front)} {_fmt_num(y_body_top)} A{_fmt_num(R)} {_fmt_num(R)} 0 0 0 {_fmt_num(x_back)} {_fmt_num(y_body_top)}"/>'
        f'<path d="M{_fmt_num(x_back)} {_fmt_num(y_body_top)} A{_fmt_num(R)} {_fmt_num(R)} 0 0 0 {_fmt_num(x_glue)} {_fmt_num(y_body_top)}"/>'
        f'<path d="M{_fmt_num(x_front)} {_fmt_num(y_body_bot)} A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_back)} {_fmt_num(y_body_bot)}"/>'
        f'<path d="M{_fmt_num(x_back)} {_fmt_num(y_body_bot)} A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_glue)} {_fmt_num(y_body_bot)}"/>'
        "</g>"
    )

    # 4) 模切外轮廓实线：外凸圆弧模切盖边 + 背板弧口中央 r=8mm 半圆指抠缺口 + 右侧倒角粘口
    notch_dy = R - math.sqrt(max(1.0, R * R - r_notch * r_notch))
    top_notch_y = y_top_peak + notch_dy
    bot_notch_y = y_bot_peak - notch_dy
    cut_path_d = (
        f"M{_fmt_num(x_front)} {_fmt_num(y_body_bot)} "
        f"L{_fmt_num(x_front)} {_fmt_num(y_body_top)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_back)} {_fmt_num(y_body_top)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(back_cx - r_notch)} {_fmt_num(top_notch_y)} "
        f"A{_fmt_num(r_notch)} {_fmt_num(r_notch)} 0 0 0 {_fmt_num(back_cx + r_notch)} {_fmt_num(top_notch_y)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_glue)} {_fmt_num(y_body_top)} "
        f"L{_fmt_num(x_end)} {_fmt_num(y_body_top + glue_bevel)} "
        f"L{_fmt_num(x_end)} {_fmt_num(y_body_bot - glue_bevel)} "
        f"L{_fmt_num(x_glue)} {_fmt_num(y_body_bot)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(back_cx + r_notch)} {_fmt_num(bot_notch_y)} "
        f"A{_fmt_num(r_notch)} {_fmt_num(r_notch)} 0 0 0 {_fmt_num(back_cx - r_notch)} {_fmt_num(bot_notch_y)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_back)} {_fmt_num(y_body_bot)} "
        f"A{_fmt_num(R)} {_fmt_num(R)} 0 0 1 {_fmt_num(x_front)} {_fmt_num(y_body_bot)} Z"
    )
    cut_svg = (
        f'<g id="layer-cut" fill="none" stroke="#E81C6B" stroke-width="0.38" stroke-linejoin="round">'
        f'<path d="{cut_path_d}"/>'
        f"</g>"
    )

    # 5) 尺寸标注与图例
    dim_y_top = margin_t - 7.5
    dims_svg = (
        '<g id="layer-dimensions">'
        + _dim_h(x_front, x_back, dim_y_top, f"前板 W {int(round(W))}mm")
        + _dim_h(x_back, x_glue, dim_y_top, f"背板 W {int(round(W))}mm（指抠 r={int(r_notch)}mm）")
        + _dim_h(x_glue, x_end, dim_y_top, f"G {int(round(glue_w))}mm")
        + _dim_v(margin_l - 9.5, y_body_top, y_body_bot, f"主体 H {int(round(H))}mm", text_left=True)
        + _dim_v(x_end + 9.5, y_top_peak, y_body_top, f"弧高 {_fmt_num(arc_h)}mm", text_left=False)
        + _legend_and_footer(
            sheet_w,
            sheet_h,
            bleed,
            f"PILLOW-BOX 弧形枕头礼盒刀版图 · {brand}",
            subtitle_text=f"{int(round(W))}×{int(round(H))} mm · 弧半径 R={_fmt_num(R)}mm · 1:1 物理尺寸",
            crease_label="CREASE 内凹弧压痕",
        )
        + "</g>"
    )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.2f}mm" height="{sheet_h:.2f}mm" '
        f'viewBox="0 0 {sheet_w:.2f} {sheet_h:.2f}">\n'
        f'  <defs><clipPath id="pillow-bleed-clip"><path d="{bleed_path_d}"/></clipPath></defs>\n'
        f'  <rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f"  {artwork_svg}\n"
        f"  {bleed_svg}\n"
        f"  {crease_svg}\n"
        f"  {cut_svg}\n"
        f"  {dims_svg}\n"
        f"</svg>\n"
    )
    return svg_text, sheet_w, sheet_h


def _build_trifold_brochure_svg(
    *,
    W: float,
    H: float,
    panel_widths: tuple[float, float, float],
    bleed: float,
    brand: str,
    subtitle: str,
    product_name: str,
    net_content: str,
    barcode_res: dict[str, Any],
    theme: dict[str, Any],
    style: str,
) -> tuple[str, float, float]:
    """构建 A4 三折页宣传册（trifold-brochure，外页自左至右 98mm 内折门 + 99mm 封底 + 100mm 封面，标准包心折 C-fold）1:1 物理毫米刀版 SVG。"""
    p1, p2, p3 = panel_widths
    b = float(bleed)
    safe_inset = 8.0

    margin_l, margin_r = 24.0, 24.0
    margin_t, margin_b = 42.0, 32.0

    x0 = margin_l
    x_c1 = x0 + p1
    x_c2 = x_c1 + p2
    x1 = x0 + W
    y0 = margin_t
    y1 = y0 + H

    sheet_w = round(x1 + margin_r, 2)
    sheet_h = round(y1 + margin_b, 2)

    bg_hex = theme.get("bg", "#F3F5F2")
    ink_hex = theme.get("ink", "#18221D")
    accent_hex = theme.get("accent", "#1F5E51")
    L_val, C_val, hue = hex_to_oklch(accent_hex)
    flap_tint = nudge_away_from_tailwind(
        oklch_to_hex(min(0.95, max(0.88, L_val + 0.42)), min(0.026, C_val * 0.36), hue)
    )

    # 1) 外围 3mm 闭合出血框
    bleed_svg = (
        f'<g id="layer-bleed" fill="none" stroke="#2D8659" stroke-width="0.32" stroke-dasharray="1.5,1.5">'
        f'<rect x="{_fmt_num(x0 - b)}" y="{_fmt_num(y0 - b)}" '
        f'width="{_fmt_num(W + b * 2)}" height="{_fmt_num(H + b * 2)}"/>'
        f"</g>"
    )

    # 2) 标准包心三折外页三栏版面：左栏 98mm 内折门、中栏 99mm 封底、右栏 100mm 封面
    c1_x0 = x0 + safe_inset + 4.0
    c2_cx = x_c1 + p2 * 0.5
    c3_cx = x_c2 + p3 * 0.5

    mark_size = min(p3 * 0.36, 32.0)
    mark_group = _build_mark_svg_group(brand, theme, style, c3_cx, y0 + H * 0.30, mark_size)

    bc_w = min(p2 - safe_inset * 2 - 8.0, 42.0)
    bc_h = round(bc_w * (barcode_res["height"] / max(1.0, float(barcode_res["width"]))), 2)
    bc_y = y1 - safe_inset - bc_h - 10.0
    bc_embed = _embed_barcode_in_mm(barcode_res, c2_cx - bc_w * 0.5, bc_y, bc_w, bc_h)

    artwork_svg = (
        f'<g id="layer-artwork">'
        f'<g clip-path="url(#trifold-bleed-clip)">'
        f'<rect x="{_fmt_num(x0 - b)}" y="{_fmt_num(y0 - b)}" width="{_fmt_num(W + b * 2)}" '
        f'height="{_fmt_num(H + b * 2)}" fill="{html.escape(bg_hex)}"/>'
        f'<rect x="{_fmt_num(x0 - b)}" y="{_fmt_num(y0 - b)}" width="{_fmt_num(p1 + b)}" '
        f'height="{_fmt_num(H + b * 2)}" fill="{html.escape(flap_tint)}"/>'
        f'<rect x="{_fmt_num(x_c2)}" y="{_fmt_num(y0 - b)}" width="{_fmt_num(p3 + b)}" '
        f'height="{_fmt_num(10.0 + b)}" fill="{html.escape(accent_hex)}"/>'
        f"</g>"
        f'<rect x="{_fmt_num(x_c2 + safe_inset)}" y="{_fmt_num(y0 + 16.0)}" width="{_fmt_num(p3 - safe_inset * 2)}" '
        f'height="{_fmt_num(H - 24.0)}" fill="none" stroke="{html.escape(accent_hex)}" stroke-opacity="0.32" stroke-width="0.30"/>'
        # 左栏（98mm 内折门 Inner Tuck Flap）
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 26.0)}" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="4.8" font-weight="700" fill="{html.escape(ink_hex)}">核心亮点</text>'
        f'<line x1="{_fmt_num(c1_x0)}" y1="{_fmt_num(y0 + 31.0)}" x2="{_fmt_num(x_c1 - safe_inset - 4.0)}" y2="{_fmt_num(y0 + 31.0)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-width="0.40"/>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 46.0)}" font-family="{_FONT_STACK_SANS}" font-size="3.2" font-weight="600" fill="{html.escape(accent_hex)}">01 · 工艺标准</text>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 53.0)}" font-family="{_FONT_STACK_SANS}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.78">157g–200g 哑粉纸包心三折</text>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 74.0)}" font-family="{_FONT_STACK_SANS}" font-size="3.2" font-weight="600" fill="{html.escape(accent_hex)}">02 · 版心安全</text>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 81.0)}" font-family="{_FONT_STACK_SANS}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.78">三栏均保留 8mm 安全内缩版心</text>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 102.0)}" font-family="{_FONT_STACK_SANS}" font-size="3.2" font-weight="600" fill="{html.escape(accent_hex)}">03 · 折门公差</text>'
        f'<text x="{_fmt_num(c1_x0)}" y="{_fmt_num(y0 + 109.0)}" font-family="{_FONT_STACK_SANS}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.78">内折门内缩 2mm 避免合页鼓包</text>'
        f'<rect x="{_fmt_num(c1_x0)}" y="{_fmt_num(y1 - 36.0)}" width="{_fmt_num(max(20.0, p1 - safe_inset * 2 - 8.0))}" height="18.0" rx="1.4" '
        f'fill="#FFFFFF" fill-opacity="0.75" stroke="{html.escape(accent_hex)}" stroke-opacity="0.35" stroke-width="0.28"/>'
        f'<text x="{_fmt_num(c1_x0 + 4.0)}" y="{_fmt_num(y1 - 28.5)}" font-family="{_FONT_STACK_MONO}" font-size="2.5" fill="{html.escape(ink_hex)}">ROLL-FOLD TOLERANCE</text>'
        f'<text x="{_fmt_num(c1_x0 + 4.0)}" y="{_fmt_num(y1 - 22.0)}" font-family="{_FONT_STACK_SANS}" font-size="2.4" fill="{html.escape(accent_hex)}">'
        f"{_fmt_num(p1)} + {_fmt_num(p2)} + {_fmt_num(p3)} = {_fmt_num(W)} mm</text>"
        # 中栏（99mm 封底 Back Cover）
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 24.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="5.6" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 32.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.7" letter-spacing="0.18em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<line x1="{_fmt_num(x_c1 + 16.0)}" y1="{_fmt_num(y0 + 40.0)}" x2="{_fmt_num(x_c2 - 16.0)}" y2="{_fmt_num(y0 + 40.0)}" '
        f'stroke="{html.escape(ink_hex)}" stroke-opacity="0.22" stroke-width="0.26"/>'
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 52.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.2" font-weight="600" fill="{html.escape(ink_hex)}">品牌联络与发行信息</text>'
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 62.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.76">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 70.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.5" fill="{html.escape(ink_hex)}" fill-opacity="0.72">{html.escape(net_content)}</text>'
        f'<text x="{_fmt_num(c2_cx)}" y="{_fmt_num(y0 + 82.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="2.5" fill="{html.escape(ink_hex)}" fill-opacity="0.68">封底版面 · 展开中栏 {_fmt_num(p2)}mm</text>'
        f"{bc_embed}"
        # 右栏（100mm 封面 Front Cover）
        f"{mark_group}"
        f'<text x="{_fmt_num(c3_cx)}" y="{_fmt_num(y0 + H * 0.54)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SERIF}" font-size="7.6" font-weight="700" fill="{html.escape(ink_hex)}">{html.escape(brand)}</text>'
        f'<text x="{_fmt_num(c3_cx)}" y="{_fmt_num(y0 + H * 0.61)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="3.0" letter-spacing="0.20em" fill="{html.escape(accent_hex)}">{html.escape(subtitle)}</text>'
        f'<line x1="{_fmt_num(c3_cx - 16.0)}" y1="{_fmt_num(y0 + H * 0.66)}" x2="{_fmt_num(c3_cx + 16.0)}" y2="{_fmt_num(y0 + H * 0.66)}" '
        f'stroke="{html.escape(accent_hex)}" stroke-width="0.40"/>'
        f'<text x="{_fmt_num(c3_cx)}" y="{_fmt_num(y0 + H * 0.74)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_SANS}" font-size="4.4" font-weight="600" fill="{html.escape(ink_hex)}">{html.escape(product_name)}</text>'
        f'<text x="{_fmt_num(c3_cx)}" y="{_fmt_num(y1 - 18.0)}" text-anchor="middle" '
        f'font-family="{_FONT_STACK_MONO}" font-size="2.6" fill="{html.escape(ink_hex)}" fill-opacity="0.72">COVER · {_fmt_num(p3)} × {_fmt_num(H)} mm</text>'
        f'<g fill="none" stroke="{html.escape(accent_hex)}" stroke-opacity="0.28" stroke-width="0.22" stroke-dasharray="1.8,1.8">'
        f'<rect x="{_fmt_num(x0 + safe_inset)}" y="{_fmt_num(y0 + safe_inset)}" width="{_fmt_num(p1 - safe_inset * 2)}" height="{_fmt_num(H - safe_inset * 2)}"/>'
        f'<rect x="{_fmt_num(x_c1 + safe_inset)}" y="{_fmt_num(y0 + safe_inset)}" width="{_fmt_num(p2 - safe_inset * 2)}" height="{_fmt_num(H - safe_inset * 2)}"/>'
        f'<rect x="{_fmt_num(x_c2 + safe_inset)}" y="{_fmt_num(y0 + safe_inset)}" width="{_fmt_num(p3 - safe_inset * 2)}" height="{_fmt_num(H - safe_inset * 2)}"/>'
        f"</g>"
        f"</g>"
    )

    # 3) 两条纵向压痕虚线（严格位于 x = x0 + p1 与 x = x0 + p1 + p2）
    crease_svg = (
        '<g id="layer-crease" fill="none" stroke="#0077B6" stroke-width="0.34" stroke-dasharray="2.5,1.8">'
        f'<line x1="{_fmt_num(x_c1)}" y1="{_fmt_num(y0)}" x2="{_fmt_num(x_c1)}" y2="{_fmt_num(y1)}"/>'
        f'<line x1="{_fmt_num(x_c2)}" y1="{_fmt_num(y0)}" x2="{_fmt_num(x_c2)}" y2="{_fmt_num(y1)}"/>'
        "</g>"
    )

    # 4) 模切成品外框实线
    cut_svg = (
        '<g id="layer-cut" fill="none" stroke="#E81C6B" stroke-width="0.38">'
        f'<rect x="{_fmt_num(x0)}" y="{_fmt_num(y0)}" width="{_fmt_num(W)}" height="{_fmt_num(H)}"/>'
        "</g>"
    )

    # 5) 尺寸标注与图例
    dims_svg = (
        '<g id="layer-dimensions">'
        + _dim_h(x0, x1, y0 - 15.5, f"总宽 {_fmt_num(W)}mm")
        + _dim_h(x0, x_c1, y0 - 7.0, f"内折门 {_fmt_num(p1)}mm (-2mm 防鼓包)")
        + _dim_h(x_c1, x_c2, y0 - 7.0, f"封底 {_fmt_num(p2)}mm")
        + _dim_h(x_c2, x1, y0 - 7.0, f"封面 {_fmt_num(p3)}mm")
        + _dim_v(x0 - 9.5, y0, y1, f"总高 {_fmt_num(H)}mm", text_left=True)
        + _legend_and_footer(
            sheet_w,
            sheet_h,
            bleed,
            f"TRIFOLD-BROCHURE 三折页刀版图 · {brand}",
            subtitle_text=f"{_fmt_num(p1)}+{_fmt_num(p2)}+{_fmt_num(p3)}={_fmt_num(W)}×{_fmt_num(H)} mm · 1:1 物理尺寸",
            crease_label="CREASE 纵向压痕折线",
        )
        + "</g>"
    )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w:.2f}mm" height="{sheet_h:.2f}mm" '
        f'viewBox="0 0 {sheet_w:.2f} {sheet_h:.2f}">\n'
        f'  <defs><clipPath id="trifold-bleed-clip">'
        f'<rect x="{_fmt_num(x0 - b)}" y="{_fmt_num(y0 - b)}" width="{_fmt_num(W + b * 2)}" height="{_fmt_num(H + b * 2)}"/>'
        f"</clipPath></defs>\n"
        f'  <rect width="100%" height="100%" fill="#FFFFFF"/>\n'
        f"  {artwork_svg}\n"
        f"  {bleed_svg}\n"
        f"  {crease_svg}\n"
        f"  {cut_svg}\n"
        f"  {dims_svg}\n"
        f"</svg>\n"
    )
    return svg_text, sheet_w, sheet_h


def build_packaging_dieline(
    dieline_type: str,
    out_dir: Path | str,
    *,
    brand: str = "青瓷工坊",
    subtitle: str = "CELADON STUDIO",
    product_name: str = "青釉冷杉香薰礼盒",
    net_content: str = "150 mL · 5.07 fl. oz.",
    barcode_data: str = "690123456789",
    palette_name: str = "celadon-craft",
    style: str = "golden-spiral",
    width_mm: float | None = None,
    depth_mm: float | None = None,
    height_mm: float | None = None,
    bleed_mm: float = 3.0,
    export_pdf: bool = True,
) -> dict[str, Any]:
    """参数化生成 1:1 物理毫米包装刀版矢量 SVG 与可选单页 1:1 物理毫米 PDF。"""
    dtype = str(dieline_type or "").strip().lower()
    if dtype not in DIELINE_TYPES:
        raise ValueError(f"未知刀版类型 {dieline_type!r}，可选：{', '.join(DIELINE_TYPES)}")
    if bleed_mm < 0:
        raise ValueError("bleed_mm 不可为负数。")

    theme = _resolve_studio_palette(palette_name)
    module_px = 2.2
    total_ean13_px = 113.0 * module_px

    if dtype == "tuck-box":
        W = float(width_mm if width_mm is not None else 68.0)
        D = float(depth_mm if depth_mm is not None else 48.0)
        H = float(height_mm if height_mm is not None else 125.0)
        if W <= 0 or D <= 0 or H <= 0:
            raise ValueError("tuck-box 的 width_mm / depth_mm / height_mm 必须均为正数。")
        bc_w_mm = min(W - 12.0, 42.0)
        # 按 GS1 推荐物理条高 (>= 19.0mm) 反算条码 SVG 内部像素高度
        target_bar_mm = min(19.5, max(12.0, H * 0.22))
        bar_h_px = round(target_bar_mm / max(0.05, bc_w_mm / total_ean13_px), 2)
        barcode_res = generate_barcode_svg(
            barcode_data,
            symbology="ean13",
            fg_hex="#16181A",
            bg_hex="#FFFFFF",
            module_px=module_px,
            bar_height=bar_h_px,
            show_text=True,
        )
        dims = {"width_mm": W, "depth_mm": D, "height_mm": H, "bleed_mm": float(bleed_mm)}
        svg_text, sheet_w, sheet_h = _build_tuck_box_svg(
            W=W,
            D=D,
            H=H,
            bleed=float(bleed_mm),
            brand=brand,
            subtitle=subtitle,
            product_name=product_name,
            net_content=net_content,
            barcode_res=barcode_res,
            theme=theme,
            style=style,
        )
    elif dtype == "bottle-label":
        W = float(width_mm if width_mm is not None else 188.0)
        H = float(height_mm if height_mm is not None else 74.0)
        if W <= 0 or H <= 0:
            raise ValueError("bottle-label 的 width_mm / height_mm 必须均为正数。")
        usable_w = max(40.0, W - 16.0)
        back_w = usable_w * 0.32
        bc_w_mm = min(back_w - 6.0, 38.0)
        # 按 GS1 最小推荐物理条高 (18.5mm) 反算条码 SVG 内部像素高度
        target_bar_mm = min(18.8, max(12.0, H * 0.28))
        bar_h_px = round(target_bar_mm / max(0.05, bc_w_mm / total_ean13_px), 2)
        barcode_res = generate_barcode_svg(
            barcode_data,
            symbology="ean13",
            fg_hex="#16181A",
            bg_hex="#FFFFFF",
            module_px=module_px,
            bar_height=bar_h_px,
            show_text=True,
        )
        dims = {"width_mm": W, "height_mm": H, "bleed_mm": float(bleed_mm)}
        svg_text, sheet_w, sheet_h = _build_bottle_label_svg(
            W=W,
            H=H,
            bleed=float(bleed_mm),
            brand=brand,
            subtitle=subtitle,
            product_name=product_name,
            net_content=net_content,
            barcode_res=barcode_res,
            theme=theme,
            style=style,
        )
    elif dtype == "mailer-box":
        W = float(width_mm if width_mm is not None else 180.0)
        D = float(depth_mm if depth_mm is not None else 120.0)
        H = float(height_mm if height_mm is not None else 48.0)
        if W <= 0 or D <= 0 or H <= 0:
            raise ValueError("mailer-box 的 width_mm / depth_mm / height_mm 必须均为正数。")
        bc_w_mm = min(W * 0.36, 46.0)
        target_bar_mm = min(22.0, max(14.0, D * 0.20))
        bar_h_px = round(target_bar_mm / max(0.05, bc_w_mm / total_ean13_px), 2)
        barcode_res = generate_barcode_svg(
            barcode_data,
            symbology="ean13",
            fg_hex="#16181A",
            bg_hex="#FFFFFF",
            module_px=module_px,
            bar_height=bar_h_px,
            show_text=True,
        )
        dims = {"width_mm": W, "depth_mm": D, "height_mm": H, "bleed_mm": float(bleed_mm)}
        svg_text, sheet_w, sheet_h = _build_mailer_box_svg(
            W=W,
            D=D,
            H=H,
            bleed=float(bleed_mm),
            brand=brand,
            subtitle=subtitle,
            product_name=product_name,
            net_content=net_content,
            barcode_res=barcode_res,
            theme=theme,
            style=style,
        )
    elif dtype == "pillow-box":
        W = float(width_mm if width_mm is not None else 115.0)
        H = float(height_mm if height_mm is not None else 155.0)
        if W <= 0 or H <= 0:
            raise ValueError("pillow-box 的 width_mm / height_mm 必须均为正数。")
        arc_h = round(min(26.0, W * 0.22), 2)
        bc_w_mm = min(W - 20.0, 42.0)
        target_bar_mm = min(19.5, max(12.0, (H - arc_h * 2) * 0.22))
        bar_h_px = round(target_bar_mm / max(0.05, bc_w_mm / total_ean13_px), 2)
        barcode_res = generate_barcode_svg(
            barcode_data,
            symbology="ean13",
            fg_hex="#16181A",
            bg_hex="#FFFFFF",
            module_px=module_px,
            bar_height=bar_h_px,
            show_text=True,
        )
        dims = {"width_mm": W, "height_mm": H, "arc_height_mm": arc_h, "bleed_mm": float(bleed_mm)}
        svg_text, sheet_w, sheet_h = _build_pillow_box_svg(
            W=W,
            H=H,
            bleed=float(bleed_mm),
            brand=brand,
            subtitle=subtitle,
            product_name=product_name,
            net_content=net_content,
            barcode_res=barcode_res,
            theme=theme,
            style=style,
        )
    else:
        W = float(width_mm if width_mm is not None else 297.0)
        H = float(height_mm if height_mm is not None else 210.0)
        if W <= 0 or H <= 0:
            raise ValueError("trifold-brochure 的 width_mm / height_mm 必须均为正数。")
        p1 = round(W * (98.0 / 297.0), 2)
        p2 = round(W * (99.0 / 297.0), 2)
        p3 = round(W - p1 - p2, 2)
        bc_w_mm = min(p2 - 24.0, 42.0)
        target_bar_mm = min(20.0, max(14.0, H * 0.11))
        bar_h_px = round(target_bar_mm / max(0.05, bc_w_mm / total_ean13_px), 2)
        barcode_res = generate_barcode_svg(
            barcode_data,
            symbology="ean13",
            fg_hex="#16181A",
            bg_hex="#FFFFFF",
            module_px=module_px,
            bar_height=bar_h_px,
            show_text=True,
        )
        dims = {
            "width_mm": W,
            "height_mm": H,
            "panel_widths_mm": [p1, p2, p3],
            "bleed_mm": float(bleed_mm),
        }
        svg_text, sheet_w, sheet_h = _build_trifold_brochure_svg(
            W=W,
            H=H,
            panel_widths=(p1, p2, p3),
            bleed=float(bleed_mm),
            brand=brand,
            subtitle=subtitle,
            product_name=product_name,
            net_content=net_content,
            barcode_res=barcode_res,
            theme=theme,
            style=style,
        )

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    svg_path = out_root / f"dieline-{dtype}.svg"
    svg_path.write_text(svg_text, encoding="utf-8")

    pdf_path: Path | None = None
    if export_pdf:
        pdf_path = out_root / f"dieline-{dtype}.pdf"
        _export_dieline_pdf(svg_text, sheet_w, sheet_h, pdf_path)

    return {
        "ok": True,
        "dieline_type": dtype,
        "dimensions_mm": dims,
        "sheet_mm": [sheet_w, sheet_h],
        "barcode_ean13": barcode_res["encoded_data"],
        "svg": str(svg_path),
        "pdf": str(pdf_path) if pdf_path else None,
        "note": "本刀版图为 1:1 物理毫米结构参考，实际打样前须按纸张克重与模切公差由包材厂终审刀缝。",
    }
