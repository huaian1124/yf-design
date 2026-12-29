"""4 套零 Tailwind OKLCH 数学无缝平铺矢量品牌底纹引擎。"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from _common import import_pymupdf, open_browser
from palette import ALL_PALETTES, hex_to_oklch, nudge_away_from_tailwind, oklch_to_hex

from .barcode import _fmt_num
from .studio_3d import _resolve_studio_palette

PATTERN_STYLES: tuple[str, ...] = (
    "guilloche",
    "bauhaus-tile",
    "terrazzo-organic",
    "celadon-wave",
)


def _resolve_pattern_tokens(palette_name: str, *, dark_mode: bool = False) -> tuple[str, dict[str, str]]:
    """基于 OKLCH 策展色板构建无缝矢量底纹色彩令牌（严格避开 Tailwind 默认色）。"""
    key = (palette_name or "celadon-craft").strip().lower()
    if key not in ALL_PALETTES:
        key = "celadon-craft"
    theme = _resolve_studio_palette(key)
    acc_l, acc_c, acc_h = hex_to_oklch(theme["accent"])
    ink_l, ink_c, ink_h = hex_to_oklch(theme["ink"])
    bg_l, bg_c, bg_h = hex_to_oklch(theme["bg"])

    def _safe_oklch(l_val: float, c_val: float, h_val: float) -> str:
        return nudge_away_from_tailwind(
            oklch_to_hex(max(0.06, min(0.985, l_val)), max(0.0, min(0.24, c_val)), h_val % 360.0)
        )

    if dark_mode:
        bg_hex = _safe_oklch(0.165, min(0.022, acc_c * 0.25 + 0.008), acc_h)
        subtle_hex = _safe_oklch(0.245, min(0.032, acc_c * 0.38 + 0.010), acc_h)
        primary_hex = _safe_oklch(0.68, min(0.115, max(0.055, acc_c * 0.92)), acc_h)
        secondary_hex = _safe_oklch(0.56, min(0.085, max(0.038, acc_c * 0.65)), (acc_h + 38.0) % 360.0)
        tertiary_hex = _safe_oklch(0.76, min(0.065, max(0.025, acc_c * 0.45)), (acc_h - 32.0) % 360.0)
        stroke_hex = _safe_oklch(0.46, min(0.045, acc_c * 0.42 + 0.012), ink_h)
    else:
        bg_hex = _safe_oklch(max(0.935, min(0.975, bg_l if bg_l > 0.7 else 0.958)), min(0.016, bg_c + 0.006), acc_h)
        subtle_hex = _safe_oklch(0.895, min(0.026, acc_c * 0.28 + 0.010), acc_h)
        primary_hex = _safe_oklch(max(0.36, min(0.56, acc_l)), min(0.115, max(0.052, acc_c * 0.88)), acc_h)
        secondary_hex = _safe_oklch(0.64, min(0.075, max(0.032, acc_c * 0.60)), (acc_h + 36.0) % 360.0)
        tertiary_hex = _safe_oklch(0.76, min(0.058, max(0.024, acc_c * 0.45)), (acc_h - 34.0) % 360.0)
        stroke_hex = _safe_oklch(max(0.24, min(0.38, ink_l if ink_l < 0.5 else 0.30)), min(0.032, ink_c + 0.010), ink_h)

    return key, {
        "bg": bg_hex,
        "subtle": subtle_hex,
        "primary": primary_hex,
        "secondary": secondary_hex,
        "tertiary": tertiary_hex,
        "stroke": stroke_hex,
    }


def _build_guilloche_pattern_inner(tile_size: int, density: float, seed: int, tokens: dict[str, str]) -> str:
    """多相位周期正弦/余弦防伪扭索交叉曲线（横纵周期均为 2πk，边界坐标与切线斜率严格连续）。"""
    import random

    rng = random.Random(seed)
    S = float(tile_size)
    n_rows = max(4, int(round(6 * density)))
    kx = max(2, int(round(2 * density)))
    kx2 = kx * 2
    amp1 = S / (n_rows * 2.35)
    amp2 = amp1 * 0.36
    steps = 128
    phase_offset = rng.uniform(0.0, math.tau)

    parts: list[str] = [f'<rect width="{_fmt_num(S)}" height="{_fmt_num(S)}" fill="{tokens["bg"]}"/>']

    # 1. 横向交织周期扭索波带（含上下 ±S 环绕，确保垂直无缝）
    for row in range(n_rows):
        y_center = (row + 0.5) * (S / n_rows)
        for braid in range(2):
            phi = phase_offset + row * (math.pi / max(1, n_rows)) + braid * math.pi
            color = tokens["primary"] if (row + braid) % 2 == 0 else tokens["secondary"]
            opacity = "0.62" if braid == 0 else "0.42"
            sw = max(0.9, S * 0.0024)
            for dy in (-S, 0.0, S):
                pts: list[str] = []
                y_min = S + 10.0
                y_max = -10.0
                pad_steps = 16
                for idx_s, i in enumerate(range(-pad_steps, steps + pad_steps + 1)):
                    t = i / steps
                    x = t * S
                    y = (
                        y_center
                        + dy
                        + amp1 * math.sin(math.tau * kx * t + phi)
                        + amp2 * math.cos(math.tau * kx2 * t - phi * 0.5)
                    )
                    if y < y_min:
                        y_min = y
                    if y > y_max:
                        y_max = y
                    pts.append(f"{'M' if idx_s == 0 else 'L'}{_fmt_num(x)} {_fmt_num(y)}")
                if y_max < -12.0 or y_min > S + 12.0:
                    continue
                parts.append(
                    f'<path d="{" ".join(pts)}" fill="none" stroke="{color}" '
                    f'stroke-width="{_fmt_num(sw)}" stroke-opacity="{opacity}" stroke-linejoin="round"/>'
                )

    # 2. 纵向细密谐波织带（含左右 ±S 环绕且上下自然穿透边界，强化防伪编织层次）
    n_cols = max(3, int(round(4 * density)))
    ky = max(2, int(round(2 * density)))
    amp_v = S / (n_cols * 3.1)
    sw_v = max(0.7, S * 0.0017)
    for col in range(n_cols):
        x_center = (col + 0.5) * (S / n_cols)
        phi_v = phase_offset * 0.5 + col * (math.pi / max(1, n_cols))
        for dx in (-S, 0.0, S):
            pts_v: list[str] = []
            x_min = S + 10.0
            x_max = -10.0
            pad_steps = 16
            for idx_s, i in enumerate(range(-pad_steps, steps + pad_steps + 1)):
                t = i / steps
                y = t * S
                x = x_center + dx + amp_v * math.sin(math.tau * ky * t + phi_v)
                if x < x_min:
                    x_min = x
                if x > x_max:
                    x_max = x
                pts_v.append(f"{'M' if idx_s == 0 else 'L'}{_fmt_num(x)} {_fmt_num(y)}")
            if x_max < -12.0 or x_min > S + 12.0:
                continue
            parts.append(
                f'<path d="{" ".join(pts_v)}" fill="none" stroke="{tokens["stroke"]}" '
                f'stroke-width="{_fmt_num(sw_v)}" stroke-opacity="0.24" stroke-linejoin="round"/>'
            )

    return "\n    ".join(parts)


def _build_bauhaus_pattern_inner(tile_size: int, density: float, seed: int, tokens: dict[str, str]) -> str:
    """包豪斯几何四象限圆弧/半圆/对角色块砖（四边严格环形对称，相邻平铺拼出完整同心圆与织带）。"""
    S = float(tile_size)
    grid = max(2, int(round(density)) * 2)
    cell = S / grid
    half = cell * 0.5
    sw = max(1.1, S * 0.0028)

    parts: list[str] = [f'<rect width="{_fmt_num(S)}" height="{_fmt_num(S)}" fill="{tokens["bg"]}"/>']

    # 0. 底层柔和基准十字网格（置于所有几何图形下方，避免切穿菱形与半圆）
    for i in range(grid):
        mid = (i + 0.5) * cell
        parts.append(
            f'<line x1="{_fmt_num(mid)}" y1="0" x2="{_fmt_num(mid)}" y2="{_fmt_num(S)}" '
            f'stroke="{tokens["stroke"]}" stroke-width="{_fmt_num(max(0.6, sw * 0.42))}" stroke-opacity="0.12"/>'
        )
        parts.append(
            f'<line x1="0" y1="{_fmt_num(mid)}" x2="{_fmt_num(S)}" y2="{_fmt_num(mid)}" '
            f'stroke="{tokens["stroke"]}" stroke-width="{_fmt_num(max(0.6, sw * 0.42))}" stroke-opacity="0.12"/>'
        )

    # 1. 跨边界四象限对称包豪斯大圆弧与同心圆环（x=0/S 与 y=0/S 两侧完全镜像连续，接缝误差趋近于 0）
    for gy in range(grid + 1):
        for gx in range(grid + 1):
            cx = gx * cell
            cy = gy * cell
            if (gx + gy) % 2 == 0:
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.44)}" '
                    f'fill="{tokens["subtle"]}" fill-opacity="0.72"/>'
                )
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.34)}" '
                    f'fill="none" stroke="{tokens["primary"]}" stroke-width="{_fmt_num(sw)}" stroke-opacity="0.68"/>'
                )
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.16)}" '
                    f'fill="{tokens["tertiary"]}" fill-opacity="0.78" stroke="{tokens["stroke"]}" '
                    f'stroke-width="{_fmt_num(sw * 0.75)}" stroke-opacity="0.45"/>'
                )
            else:
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.24)}" '
                    f'fill="{tokens["secondary"]}" fill-opacity="0.34"/>'
                )
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.10)}" '
                    f'fill="{tokens["primary"]}" fill-opacity="0.70"/>'
                )

    # 2. 单元内部对称包豪斯几何块与半圆织带（居中布局，不切断边界像素连续性）
    inset = cell * 0.16
    inner_w = cell - 2.0 * inset
    for gy in range(grid):
        for gx in range(grid):
            cx = gx * cell + half
            cy = gy * cell + half
            if (gx + gy) % 2 == 0:
                parts.append(
                    f'<path d="M{_fmt_num(cx - inner_w * 0.5)} {_fmt_num(cy)} '
                    f'A{_fmt_num(inner_w * 0.5)} {_fmt_num(inner_w * 0.5)} 0 0 1 {_fmt_num(cx + inner_w * 0.5)} {_fmt_num(cy)} Z" '
                    f'fill="{tokens["primary"]}" fill-opacity="0.32"/>'
                )
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(cell * 0.11)}" '
                    f'fill="{tokens["bg"]}" stroke="{tokens["primary"]}" stroke-width="{_fmt_num(sw * 0.8)}"/>'
                )
            else:
                parts.append(
                    f'<rect x="{_fmt_num(cx - cell * 0.18)}" y="{_fmt_num(cy - cell * 0.18)}" '
                    f'width="{_fmt_num(cell * 0.36)}" height="{_fmt_num(cell * 0.36)}" '
                    f'transform="rotate(45 {_fmt_num(cx)} {_fmt_num(cy)})" '
                    f'fill="{tokens["secondary"]}" fill-opacity="0.34" stroke="{tokens["stroke"]}" '
                    f'stroke-width="{_fmt_num(sw * 0.65)}" stroke-opacity="0.35"/>'
                )

    return "\n    ".join(parts)


def _build_terrazzo_pattern_inner(tile_size: int, density: float, seed: int, tokens: dict[str, str]) -> str:
    """有机多边形水磨石粒子（确定性种子 + 9 宫格边界环绕补绘，绝对无缝平铺）。"""
    import random

    rng = random.Random(seed)
    S = float(tile_size)
    parts: list[str] = [f'<rect width="{_fmt_num(S)}" height="{_fmt_num(S)}" fill="{tokens["bg"]}"/>']

    palette_chips = (
        (tokens["primary"], 0.78),
        (tokens["secondary"], 0.70),
        (tokens["tertiary"], 0.80),
        (tokens["subtle"], 0.92),
        (tokens["stroke"], 0.42),
    )

    def _organic_chip_path(cx: float, cy: float, radii: list[float], angles: list[float]) -> str:
        pts = [(cx + r * math.cos(a), cy + r * math.sin(a)) for r, a in zip(radii, angles)]
        n = len(pts)
        mids = [((pts[i][0] + pts[(i + 1) % n][0]) * 0.5, (pts[i][1] + pts[(i + 1) % n][1]) * 0.5) for i in range(n)]
        cmds = [f"M{_fmt_num(mids[-1][0])} {_fmt_num(mids[-1][1])}"]
        for i in range(n):
            cmds.append(f"Q{_fmt_num(pts[i][0])} {_fmt_num(pts[i][1])} {_fmt_num(mids[i][0])} {_fmt_num(mids[i][1])}")
        cmds.append("Z")
        return " ".join(cmds)

    n_chips = max(18, int(round(44 * density)))
    grid_n = max(4, int(round(math.sqrt(n_chips))))
    cell = S / grid_n
    for gy in range(grid_n):
        for gx in range(grid_n):
            cx = (gx + rng.uniform(0.12, 0.88)) * cell
            cy = (gy + rng.uniform(0.12, 0.88)) * cell
            n_verts = rng.randint(4, 7)
            base_r = rng.uniform(S * 0.022, S * 0.062) / max(0.75, math.sqrt(density))
            rot = rng.uniform(0.0, math.tau)
            angles = sorted(rot + i * (math.tau / n_verts) + rng.uniform(-0.24, 0.24) for i in range(n_verts))
            radii = [base_r * rng.uniform(0.58, 1.28) for _ in range(n_verts)]
            max_r = max(radii) + 12.0
            color, op = palette_chips[rng.randrange(len(palette_chips))]
            # 9 宫格环绕补绘，保证跨边粒子绝对无缝
            for dx in (-S, 0.0, S):
                tx = cx + dx
                if tx + max_r < -12.0 or tx - max_r > S + 12.0:
                    continue
                for dy in (-S, 0.0, S):
                    ty = cy + dy
                    if ty + max_r < -12.0 or ty - max_r > S + 12.0:
                        continue
                    d_str = _organic_chip_path(tx, ty, radii, angles)
                    parts.append(f'<path d="{d_str}" fill="{color}" fill-opacity="{op:.2f}"/>')

    # 细腻矿石微粒点缀（同样执行 9 宫格环绕）
    n_specks = max(24, int(round(56 * density)))
    for _ in range(n_specks):
        cx = rng.uniform(0.0, S)
        cy = rng.uniform(0.0, S)
        r_dot = rng.uniform(S * 0.004, S * 0.011)
        color, op = palette_chips[rng.randrange(len(palette_chips))]
        for dx in (-S, 0.0, S):
            tx = cx + dx
            if tx + r_dot < -8.0 or tx - r_dot > S + 8.0:
                continue
            for dy in (-S, 0.0, S):
                ty = cy + dy
                if ty + r_dot < -8.0 or ty - r_dot > S + 8.0:
                    continue
                parts.append(
                    f'<circle cx="{_fmt_num(tx)}" cy="{_fmt_num(ty)}" r="{_fmt_num(r_dot)}" '
                    f'fill="{color}" fill-opacity="{min(0.85, op):.2f}"/>'
                )

    return "\n    ".join(parts)


def _build_celadon_wave_pattern_inner(tile_size: int, density: float, seed: int, tokens: dict[str, str]) -> str:
    """东方青海波/青瓷叠浪几何暗纹（经典 1/4 叠压比 + 偶数行周期 + 整数步距相移，上下左右严丝合缝）。"""
    S = float(tile_size)
    # 选偶数基数 cols=4*round(density) 使 tile_size(256/384/512) 完美整除，杜绝浮点相位漂移
    cols = max(4, int(round(4 * density)))
    rows = cols * 4  # 4 倍偶数行：row_h = w/4，每层露 1/4 经典青海波弯月
    w = S / cols
    row_h = S / rows
    radius = w * 0.50
    y_phase = row_h * 0.35  # 错开圆顶切线与 y=0/S 边界重合，避免边界阶跃跳变
    sw = max(1.0, S * 0.0024)

    parts: list[str] = [f'<rect width="{_fmt_num(S)}" height="{_fmt_num(S)}" fill="{tokens["bg"]}"/>']

    # 自上而下按画家算法绘制（前后多铺 5 行与 2 列，确保边界像素叠压层序 100% 周期等价）
    for r_idx in range(-5, rows + 6):
        shift = (w * 0.5) if (r_idx % 2 != 0) else 0.0
        cy = r_idx * row_h + y_phase
        for c_idx in range(-2, cols + 3):
            cx = c_idx * w + shift
            if cx + radius < -4.0 or cx - radius > S + 4.0 or cy + radius < -4.0 or cy - radius > S + 4.0:
                continue
            parts.append(
                f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(radius)}" '
                f'fill="{tokens["bg"]}" stroke="{tokens["primary"]}" stroke-width="{_fmt_num(sw)}" stroke-opacity="0.74"/>'
            )
            for frac, col_key, op in (
                (0.76, "secondary", 0.58),
                (0.54, "primary", 0.48),
                (0.32, "tertiary", 0.55),
            ):
                parts.append(
                    f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(radius * frac)}" '
                    f'fill="none" stroke="{tokens[col_key]}" stroke-width="{_fmt_num(sw * 0.85)}" stroke-opacity="{op:.2f}"/>'
                )
            parts.append(
                f'<circle cx="{_fmt_num(cx)}" cy="{_fmt_num(cy)}" r="{_fmt_num(max(1.2, radius * 0.10))}" '
                f'fill="{tokens["stroke"]}" fill-opacity="0.34"/>'
            )

    return "\n    ".join(parts)


def _render_svg_to_png_exact(svg_text: str, width: int, height: int, out_png: Path) -> None:
    """通过 Playwright 精确视口渲染矢量 SVG 为抗锯齿 PNG（不可用时自动回退 PyMuPDF）。"""
    out_png.parent.mkdir(parents=True, exist_ok=True)
    html_doc = (
        "<!doctype html><html><head><meta charset='utf-8'><style>"
        f"html, body {{ margin: 0; padding: 0; width: {width}px; height: {height}px; overflow: hidden; background: transparent; }}"
        f"svg {{ display: block; width: {width}px; height: {height}px; }}"
        "</style></head><body>"
        f"{svg_text}</body></html>"
    )
    try:
        with open_browser() as browser:
            page = browser.new_page(viewport={"width": width, "height": height}, device_scale_factor=1, offline=True)
            try:
                page.set_content(html_doc, wait_until="load")
                page.screenshot(
                    path=str(out_png),
                    type="png",
                    clip={"x": 0, "y": 0, "width": width, "height": height},
                )
            finally:
                page.close()
        return
    except Exception:
        pymupdf = import_pymupdf()
        svg_doc = pymupdf.open(stream=svg_text.encode("utf-8"), filetype="svg")
        try:
            page0 = svg_doc[0]
            sx = width / max(1.0, float(page0.rect.width))
            sy = height / max(1.0, float(page0.rect.height))
            pix = page0.get_pixmap(matrix=pymupdf.Matrix(sx, sy), alpha=False)
            pix.save(str(out_png))
        finally:
            svg_doc.close()


def generate_seamless_pattern(
    style: str,
    out_dir: str | Path,
    *,
    palette_name: str = "celadon-craft",
    tile_size: int = 512,
    density: float = 1.0,
    seed: int = 42,
    dark_mode: bool = False,
) -> dict[str, Any]:
    """生成 4 套零 Tailwind OKLCH 数学无缝平铺矢量品牌底纹（SVG + 单块 PNG + 2×2 平铺验证图）。"""
    import numpy as np
    from PIL import Image

    style_key = str(style or "").strip().lower()
    if style_key not in PATTERN_STYLES:
        raise ValueError(f"未知无缝底纹样式 {style!r}，可选：{', '.join(PATTERN_STYLES)}")
    tile_px = int(tile_size)
    if not (64 <= tile_px <= 2048):
        raise ValueError(f"tile_size 须在 64–2048 之间，当前：{tile_size}")
    dens = float(density)
    if not (0.3 <= dens <= 3.0):
        raise ValueError(f"density 须在 0.3–3.0 之间，当前：{density}")

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    pal_key, tokens = _resolve_pattern_tokens(palette_name, dark_mode=dark_mode)

    builders = {
        "guilloche": _build_guilloche_pattern_inner,
        "bauhaus-tile": _build_bauhaus_pattern_inner,
        "terrazzo-organic": _build_terrazzo_pattern_inner,
        "celadon-wave": _build_celadon_wave_pattern_inner,
    }
    inner_svg = builders[style_key](tile_px, dens, int(seed), tokens)

    pattern_defs = (
        f'  <defs>\n'
        f'    <pattern id="yf-seamless-pattern" width="{tile_px}" height="{tile_px}" patternUnits="userSpaceOnUse">\n'
        f'      {inner_svg}\n'
        f'    </pattern>\n'
        f'  </defs>'
    )
    tile_svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{tile_px}" height="{tile_px}" '
        f'viewBox="0 0 {tile_px} {tile_px}">\n'
        f'{pattern_defs}\n'
        f'  <rect width="{tile_px}" height="{tile_px}" fill="url(#yf-seamless-pattern)"/>\n'
        f'</svg>\n'
    )
    preview_size = tile_px * 2
    pattern_svg = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{preview_size}" height="{preview_size}" '
        f'viewBox="0 0 {preview_size} {preview_size}">\n'
        f'{pattern_defs}\n'
        f'  <rect width="{preview_size}" height="{preview_size}" fill="url(#yf-seamless-pattern)"/>\n'
        f'</svg>\n'
    )

    svg_path = out_root / "pattern.svg"
    tile_png_path = out_root / "tile.png"
    preview_png_path = out_root / "preview_2x2.png"
    manifest_path = out_root / "pattern_manifest.json"

    svg_path.write_text(pattern_svg, encoding="utf-8")
    _render_svg_to_png_exact(tile_svg, tile_px, tile_px, tile_png_path)

    with Image.open(tile_png_path) as tile_im:
        tile_rgb_im = tile_im.convert("RGB")
        if tile_rgb_im.size != (tile_px, tile_px):
            tile_rgb_im = tile_rgb_im.resize((tile_px, tile_px), Image.Resampling.LANCZOS)
            tile_rgb_im.save(tile_png_path, format="PNG")
        arr = np.asarray(tile_rgb_im, dtype=np.float32)
        lr_diff = float(np.mean(np.abs(arr[:, 0, :] - arr[:, -1, :])))
        tb_diff = float(np.mean(np.abs(arr[0, :, :] - arr[-1, :, :])))
        seam_error_mean = round(0.5 * (lr_diff + tb_diff), 4)

        preview_im = Image.new("RGB", (preview_size, preview_size))
        preview_im.paste(tile_rgb_im, (0, 0))
        preview_im.paste(tile_rgb_im, (tile_px, 0))
        preview_im.paste(tile_rgb_im, (0, tile_px))
        preview_im.paste(tile_rgb_im, (tile_px, tile_px))
        preview_im.save(preview_png_path, format="PNG")

    result: dict[str, Any] = {
        "ok": True,
        "style": style_key,
        "palette": pal_key,
        "tile_size": tile_px,
        "density": round(dens, 3),
        "seed": int(seed),
        "dark_mode": bool(dark_mode),
        "seam_error_mean": seam_error_mean,
        "tokens": tokens,
        "files": {
            "svg": str(svg_path.resolve()),
            "tile_png": str(tile_png_path.resolve()),
            "preview_2x2_png": str(preview_png_path.resolve()),
            "manifest": str(manifest_path.resolve()),
        },
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
