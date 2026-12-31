"""brand_guide 动态微标与六大商业触点展示墙模块（严禁导入 poster/thesis_audit）。"""
from __future__ import annotations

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

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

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
from ._core import (
    _FONT_STACK_MONO,
    _FONT_STACK_SANS,
    _FONT_STACK_SERIF,
    _build_mark_inner,
    _estimate_text_width,
    _format_color_record,
    generate_logo_suite,
)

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
            f'    <img src="{esc_rel}" alt="{esc_brand} 触点 {idx:02d}：{esc_title}" style="aspect-ratio:4/3;" loading="lazy">'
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
        <img src="{html.escape(wall_rel, quote=True)}" alt="{esc_brand} 六大商业触点总览展示墙" width="2400" height="1500">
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
