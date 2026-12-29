"""yf-design v5.13.0 零新增依赖商业 3D 透视样机、纯标准库矢量条形码与物理毫米包装刀版图引擎。"""
from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, find_system_font, import_pymupdf, open_browser
from brand_kit import SVG_STYLES, _extract_monogram, _pick_badge_colors, render_mark_primitives
from palette import (
    ALL_PALETTES,
    build_poster_palette,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    parse_hex,
    resolve_theme,
)

# ── 公开常量 ────────────────────────────────────────────────────────────────────

BARCODE_SYMBOLOGIES: tuple[str, ...] = ("ean13", "code128")

MOCKUP_SCENES: tuple[str, ...] = (
    "poster-frame",
    "laptop-desk",
    "phone-stand",
    "packaging-box",
    "tote-studio",
    "bottle-cylinder",
    "apparel-hoodie",
)

DIELINE_TYPES: tuple[str, ...] = (
    "tuck-box",
    "bottle-label",
    "mailer-box",
    "pillow-box",
    "trifold-brochure",
)

PATTERN_STYLES: tuple[str, ...] = (
    "guilloche",
    "bauhaus-tile",
    "terrazzo-organic",
    "celadon-wave",
)

_FONT_STACK_SANS = (
    "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC','Segoe UI',sans-serif"
)
_FONT_STACK_SERIF = (
    "'Noto Serif SC','Source Han Serif SC','Songti SC',Georgia,serif"
)
_FONT_STACK_MONO = (
    "'Consolas','SFMono-Regular','DejaVu Sans Mono','Courier New',monospace"
)

# ── 一、ISO/IEC 15420 (EAN-13) 与 ISO/IEC 15417 (Code 128B) 编码表 ──────────────

_EAN13_L: tuple[str, ...] = (
    "0001101",
    "0011001",
    "0010011",
    "0111101",
    "0100011",
    "0110001",
    "0101111",
    "0111011",
    "0110111",
    "0001011",
)

_EAN13_G: tuple[str, ...] = (
    "0100111",
    "0110011",
    "0011011",
    "0100001",
    "0011101",
    "0111001",
    "0000101",
    "0010001",
    "0001001",
    "0010111",
)

_EAN13_R: tuple[str, ...] = (
    "1110010",
    "1100110",
    "1101100",
    "1000010",
    "1011100",
    "1001110",
    "1010000",
    "1000100",
    "1001000",
    "1110100",
)

_EAN13_PARITY: tuple[str, ...] = (
    "LLLLLL",
    "LLGLGG",
    "LLGGLG",
    "LLGGGL",
    "LGLLGG",
    "LGGLLG",
    "LGGGLL",
    "LGLGLG",
    "LGLGGL",
    "LGGLGL",
)

# 完整 ISO/IEC 15417 标准 107 条 Code 128 宽度编码表（0–105 为 6 宽度合 11 模块；106 为 7 宽度合 13 模块）
_CODE128_PATTERNS: tuple[tuple[int, ...], ...] = (
    (2, 1, 2, 2, 2, 2),  # 0
    (2, 2, 2, 1, 2, 2),  # 1
    (2, 2, 2, 2, 2, 1),  # 2
    (1, 2, 1, 2, 2, 3),  # 3
    (1, 2, 1, 3, 2, 2),  # 4
    (1, 3, 1, 2, 2, 2),  # 5
    (1, 2, 2, 2, 1, 3),  # 6
    (1, 2, 2, 3, 1, 2),  # 7
    (1, 3, 2, 2, 1, 2),  # 8
    (2, 2, 1, 2, 1, 3),  # 9
    (2, 2, 1, 3, 1, 2),  # 10
    (2, 3, 1, 2, 1, 2),  # 11
    (1, 1, 2, 2, 3, 2),  # 12
    (1, 2, 2, 1, 3, 2),  # 13
    (1, 2, 2, 2, 3, 1),  # 14
    (1, 1, 3, 2, 2, 2),  # 15
    (1, 2, 3, 1, 2, 2),  # 16
    (1, 2, 3, 2, 2, 1),  # 17
    (2, 2, 3, 2, 1, 1),  # 18
    (2, 2, 1, 1, 3, 2),  # 19
    (2, 2, 1, 2, 3, 1),  # 20
    (2, 1, 3, 2, 1, 2),  # 21
    (2, 2, 3, 1, 1, 2),  # 22
    (3, 1, 2, 1, 3, 1),  # 23
    (3, 1, 1, 2, 2, 2),  # 24
    (3, 2, 1, 1, 2, 2),  # 25
    (3, 2, 1, 2, 2, 1),  # 26
    (3, 1, 2, 2, 1, 2),  # 27
    (3, 2, 2, 1, 1, 2),  # 28
    (3, 2, 2, 2, 1, 1),  # 29
    (2, 1, 2, 1, 2, 3),  # 30
    (2, 1, 2, 3, 2, 1),  # 31
    (2, 3, 2, 1, 2, 1),  # 32
    (1, 1, 1, 3, 2, 3),  # 33
    (1, 3, 1, 1, 2, 3),  # 34
    (1, 3, 1, 3, 2, 1),  # 35
    (1, 1, 2, 3, 1, 3),  # 36
    (1, 3, 2, 1, 1, 3),  # 37
    (1, 3, 2, 3, 1, 1),  # 38
    (2, 1, 1, 3, 1, 3),  # 39
    (2, 3, 1, 1, 1, 3),  # 40
    (2, 3, 1, 3, 1, 1),  # 41
    (1, 1, 2, 1, 3, 3),  # 42
    (1, 1, 2, 3, 3, 1),  # 43
    (1, 3, 2, 1, 3, 1),  # 44
    (1, 1, 3, 1, 2, 3),  # 45
    (1, 1, 3, 3, 2, 1),  # 46
    (1, 3, 3, 1, 2, 1),  # 47
    (3, 1, 3, 1, 2, 1),  # 48
    (2, 1, 1, 3, 3, 1),  # 49
    (2, 3, 1, 1, 3, 1),  # 50
    (2, 1, 3, 1, 1, 3),  # 51
    (2, 1, 3, 3, 1, 1),  # 52
    (2, 1, 3, 1, 3, 1),  # 53
    (3, 1, 1, 1, 2, 3),  # 54
    (3, 1, 1, 3, 2, 1),  # 55
    (3, 3, 1, 1, 2, 1),  # 56
    (3, 1, 2, 1, 1, 3),  # 57
    (3, 1, 2, 3, 1, 1),  # 58
    (3, 3, 2, 1, 1, 1),  # 59
    (3, 1, 4, 1, 1, 1),  # 60
    (2, 2, 1, 4, 1, 1),  # 61
    (4, 3, 1, 1, 1, 1),  # 62
    (1, 1, 1, 2, 2, 4),  # 63
    (1, 1, 1, 4, 2, 2),  # 64
    (1, 2, 1, 1, 2, 4),  # 65
    (1, 2, 1, 4, 2, 1),  # 66
    (1, 4, 1, 1, 2, 2),  # 67
    (1, 4, 1, 2, 2, 1),  # 68
    (1, 1, 2, 2, 1, 4),  # 69
    (1, 1, 2, 4, 1, 2),  # 70
    (1, 2, 2, 1, 1, 4),  # 71
    (1, 2, 2, 4, 1, 1),  # 72
    (1, 4, 2, 1, 1, 2),  # 73
    (1, 4, 2, 2, 1, 1),  # 74
    (2, 4, 1, 2, 1, 1),  # 75
    (2, 2, 1, 1, 1, 4),  # 76
    (4, 1, 3, 1, 1, 1),  # 77
    (2, 4, 1, 1, 1, 2),  # 78
    (1, 3, 4, 1, 1, 1),  # 79
    (1, 1, 1, 2, 4, 2),  # 80
    (1, 2, 1, 1, 4, 2),  # 81
    (1, 2, 1, 2, 4, 1),  # 82
    (1, 1, 4, 2, 1, 2),  # 83
    (1, 2, 4, 1, 1, 2),  # 84
    (1, 2, 4, 2, 1, 1),  # 85
    (4, 1, 1, 2, 1, 2),  # 86
    (4, 2, 1, 1, 1, 2),  # 87
    (4, 2, 1, 2, 1, 1),  # 88
    (2, 1, 2, 1, 4, 1),  # 89
    (2, 1, 4, 1, 2, 1),  # 90
    (4, 1, 2, 1, 2, 1),  # 91
    (1, 1, 1, 1, 4, 3),  # 92
    (1, 1, 1, 3, 4, 1),  # 93
    (1, 3, 1, 1, 4, 1),  # 94
    (1, 1, 4, 1, 1, 3),  # 95
    (1, 1, 4, 3, 1, 1),  # 96
    (4, 1, 1, 1, 1, 3),  # 97
    (4, 1, 1, 3, 1, 1),  # 98
    (1, 1, 3, 1, 4, 1),  # 99
    (1, 1, 4, 1, 3, 1),  # 100
    (3, 1, 1, 1, 4, 1),  # 101
    (4, 1, 1, 1, 3, 1),  # 102
    (2, 1, 1, 4, 1, 2),  # 103 Start A
    (2, 1, 1, 2, 1, 4),  # 104 Start B
    (2, 1, 1, 2, 3, 2),  # 105 Start C
    (2, 3, 3, 1, 1, 1, 2),  # 106 Stop (13 modules)
)


def _fmt_num(val: float) -> str:
    """将浮点数格式化为紧凑 SVG 数值字符串。"""
    s = f"{val:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def compute_ean13_check_digit(digits12: str) -> str:
    """按 ISO/IEC 15420 规范计算 12 位数字的 EAN-13 第 13 位校验码。"""
    raw = str(digits12 or "").strip()
    if len(raw) != 12 or not (raw.isascii() and raw.isdigit()):
        raise ValueError(f"EAN-13 校验位计算需要恰好 12 位纯 ASCII 数字，收到：{digits12!r}")
    total = sum(int(ch) * (3 if idx % 2 else 1) for idx, ch in enumerate(raw))
    return str((10 - (total % 10)) % 10)


def _encode_ean13_bits(data: str) -> tuple[str, str, str]:
    """校验并编码 EAN-13 为精准 95 模块二进制位串，返回 (13位数字, 校验位, 95位串)。"""
    raw = str(data or "").strip()
    if not (raw.isascii() and raw.isdigit()):
        raise ValueError(f"EAN-13 仅接受纯数字输入，收到：{data!r}")
    if len(raw) == 12:
        check = compute_ean13_check_digit(raw)
        full = raw + check
    elif len(raw) == 13:
        expected = compute_ean13_check_digit(raw[:12])
        if raw[12] != expected:
            raise ValueError(f"EAN-13 第 13 位校验码错误：期望 {expected}，实际 {raw[12]}（输入 {raw}）")
        check = expected
        full = raw
    else:
        raise ValueError(f"EAN-13 需要 12 位或 13 位数字，收到 {len(raw)} 位：{data!r}")

    first = int(full[0])
    parity = _EAN13_PARITY[first]
    parts = ["101"]
    for idx, ch in enumerate(full[1:7]):
        d = int(ch)
        parts.append(_EAN13_L[d] if parity[idx] == "L" else _EAN13_G[d])
    parts.append("01010")
    for ch in full[7:13]:
        parts.append(_EAN13_R[int(ch)])
    parts.append("101")
    bits = "".join(parts)
    if len(bits) != 95:
        raise RuntimeError(f"EAN-13 编码模块数异常：{len(bits)}")
    return full, check, bits


def _encode_code128b_bits(data: str) -> tuple[str, str, str]:
    """校验并编码 Code 128B（ISO/IEC 15417），返回 (原文本, 校验值字符串, 位串)。"""
    if not isinstance(data, str) or not (1 <= len(data) <= 48):
        raise ValueError(f"Code 128B 需要 1–48 位可见 ASCII 字符，收到长度 {len(data) if isinstance(data, str) else '非法'}")
    values: list[int] = []
    for ch in data:
        code = ord(ch)
        if not (32 <= code <= 126):
            raise ValueError(f"Code 128B 仅支持可见 ASCII（32..126），发现非法字符 {ch!r} (U+{code:04X})")
        values.append(code - 32)

    start_b = 104
    checksum = (start_b + sum((idx + 1) * val for idx, val in enumerate(values))) % 103
    codes = [start_b, *values, checksum, 106]

    bits_parts: list[str] = []
    for sym_val in codes:
        pattern = _CODE128_PATTERNS[sym_val]
        is_bar = True
        for width in pattern:
            bits_parts.append(("1" if is_bar else "0") * width)
            is_bar = not is_bar
    return data, str(checksum), "".join(bits_parts)


def generate_barcode_svg(
    data: str,
    *,
    symbology: str = "ean13",
    out_svg: Path | str | None = None,
    fg_hex: str = "#16181A",
    bg_hex: str = "#FFFFFF",
    module_px: float = 2.4,
    bar_height: float = 72.0,
    show_text: bool = True,
) -> dict[str, Any]:
    """纯标准库生成符合 ISO/IEC 15420 (EAN-13) / ISO/IEC 15417 (Code 128B) 规范的矢量条形码 SVG。"""
    sym = str(symbology or "").strip().lower()
    if sym not in BARCODE_SYMBOLOGIES:
        raise ValueError(f"未知条形码制式 {symbology!r}，可选：{', '.join(BARCODE_SYMBOLOGIES)}")
    if module_px <= 0 or bar_height <= 0:
        raise ValueError("module_px 与 bar_height 必须为正数。")

    top_pad = round(max(6.0, module_px * 3.0), 2)
    guard_ext = 6.0 if sym == "ean13" else 0.0
    font_size = round(max(10.0, module_px * (6.6 if sym == "ean13" else 5.8)), 2)
    text_area = round(font_size * 1.45 + 4.0, 2) if show_text else round(max(6.0, module_px * 3.0), 2)

    if sym == "ean13":
        encoded_data, check_digit, bits = _encode_ean13_bits(data)
        quiet_left, quiet_right = 11, 7
        guard_indices = set(range(0, 3)) | set(range(45, 50)) | set(range(92, 95))
    else:
        encoded_data, check_digit, bits = _encode_code128b_bits(data)
        quiet_left, quiet_right = 10, 10
        guard_indices = set()

    modules = len(bits)
    total_modules = quiet_left + modules + quiet_right
    width = round(total_modules * module_px, 2)
    height = round(top_pad + bar_height + (guard_ext if not show_text else max(guard_ext, text_area)), 2)

    # 合并相邻同高度条形为单一 <path>，避免浏览器亚像素缩放产生微缝
    path_cmds: list[str] = []
    idx = 0
    while idx < modules:
        if bits[idx] != "1":
            idx += 1
            continue
        is_guard = idx in guard_indices
        run_end = idx + 1
        while run_end < modules and bits[run_end] == "1" and (run_end in guard_indices) == is_guard:
            run_end += 1
        x = (quiet_left + idx) * module_px
        w = (run_end - idx) * module_px
        h = bar_height + (guard_ext if is_guard else 0.0)
        path_cmds.append(f"M{_fmt_num(x)} {_fmt_num(top_pad)}h{_fmt_num(w)}v{_fmt_num(h)}h-{_fmt_num(w)}Z")
        idx = run_end

    text_nodes: list[str] = []
    if show_text:
        baseline_y = top_pad + bar_height + font_size * 1.02 + (2.0 if sym == "ean13" else 3.5)
        if sym == "ean13":
            # 首位数字置于左静区，左 6 位与右 6 位分别对齐各自数据段
            x_first = quiet_left * module_px * 0.50
            text_nodes.append(
                f'<text x="{_fmt_num(x_first)}" y="{_fmt_num(baseline_y)}" text-anchor="middle" '
                f'font-family="{_FONT_STACK_MONO}" font-size="{_fmt_num(font_size)}" '
                f'font-weight="600" fill="{html.escape(fg_hex)}">{encoded_data[0]}</text>'
            )
            for pos, ch in enumerate(encoded_data[1:7]):
                cx = (quiet_left + 3 + (pos + 0.5) * 7.0) * module_px
                text_nodes.append(
                    f'<text x="{_fmt_num(cx)}" y="{_fmt_num(baseline_y)}" text-anchor="middle" '
                    f'font-family="{_FONT_STACK_MONO}" font-size="{_fmt_num(font_size)}" '
                    f'font-weight="600" fill="{html.escape(fg_hex)}">{ch}</text>'
                )
            for pos, ch in enumerate(encoded_data[7:13]):
                cx = (quiet_left + 50 + (pos + 0.5) * 7.0) * module_px
                text_nodes.append(
                    f'<text x="{_fmt_num(cx)}" y="{_fmt_num(baseline_y)}" text-anchor="middle" '
                    f'font-family="{_FONT_STACK_MONO}" font-size="{_fmt_num(font_size)}" '
                    f'font-weight="600" fill="{html.escape(fg_hex)}">{ch}</text>'
                )
        else:
            cx = width * 0.5
            text_nodes.append(
                f'<text x="{_fmt_num(cx)}" y="{_fmt_num(baseline_y)}" text-anchor="middle" '
                f'font-family="{_FONT_STACK_MONO}" font-size="{_fmt_num(font_size)}" '
                f'font-weight="600" letter-spacing="0.06em" fill="{html.escape(fg_hex)}">'
                f'{html.escape(encoded_data)}</text>'
            )

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{_fmt_num(width)}" height="{_fmt_num(height)}" '
        f'viewBox="0 0 {_fmt_num(width)} {_fmt_num(height)}" role="img" '
        f'aria-label="{html.escape(sym.upper())} {html.escape(encoded_data)}">',
        f'  <rect width="100%" height="100%" fill="{html.escape(bg_hex)}"/>',
        f'  <path d="{"".join(path_cmds)}" fill="{html.escape(fg_hex)}" shape-rendering="crispEdges"/>',
    ]
    if text_nodes:
        svg_lines.append("  <g>" + "".join(text_nodes) + "</g>")
    svg_lines.append("</svg>")
    svg_text = "\n".join(svg_lines) + "\n"

    saved_path: str | None = None
    if out_svg is not None:
        target = Path(out_svg)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(svg_text, encoding="utf-8")
        saved_path = str(target)

    return {
        "ok": True,
        "symbology": sym,
        "encoded_data": encoded_data,
        "check_digit": check_digit,
        "modules": modules,
        "width": width,
        "height": height,
        "svg": svg_text,
        "svg_path": saved_path,
    }


# ── 二、5 套零 Blender 商业 3D 透视棚拍样机引擎 ────────────────────────────────

def _resolve_studio_palette(palette_name: str) -> dict[str, Any]:
    """解析主题色板并提炼温润建筑棚拍环境色（严禁 Tailwind 默认色）。"""
    key = (palette_name or "warm-editorial").strip().lower()
    if key in ALL_PALETTES:
        theme = resolve_theme(palette_name=key) or build_poster_palette()
    else:
        theme = resolve_theme(palette_name="warm-editorial") or build_poster_palette()
    return theme


def _hex_to_rgb_f32(hex_color: str) -> tuple[float, float, float]:
    r, g, b = parse_hex(hex_color)
    return float(r), float(g), float(b)


def _load_rgb_image(path: Path | str) -> Any:
    """读取图片为 uint8 RGB numpy 数组。"""
    import numpy as np
    from PIL import Image

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"找不到输入画稿文件：{p}")
    with Image.open(p) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _cover_crop(artwork_rgb: Any, target_aspect: float) -> Any:
    """按目标四边形纵横比对画稿执行居中 cover 裁切，绝不拉伸压扁。"""
    h, w = artwork_rgb.shape[:2]
    if h <= 0 or w <= 0 or target_aspect <= 0:
        return artwork_rgb
    src_aspect = w / float(h)
    if abs(src_aspect - target_aspect) < 1e-3:
        return artwork_rgb
    if src_aspect > target_aspect:
        new_w = max(2, int(round(h * target_aspect)))
        x0 = max(0, (w - new_w) // 2)
        return artwork_rgb[:, x0 : x0 + new_w]
    new_h = max(2, int(round(w / target_aspect)))
    y0 = max(0, (h - new_h) // 2)
    return artwork_rgb[y0 : y0 + new_h, :]


def _quad_aspect(quad: list[tuple[float, float]]) -> float:
    """估算目标四边形的物理宽高比。"""
    p0, p1, p2, p3 = quad
    w_top = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    w_bot = math.hypot(p2[0] - p3[0], p2[1] - p3[1])
    h_left = math.hypot(p3[0] - p0[0], p3[1] - p0[1])
    h_right = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    return max(0.15, min(8.0, (w_top + w_bot) / max(1.0, h_left + h_right)))


def _draw_aa_polygon(
    canvas_f32: Any,
    points: list[tuple[float, float]],
    color_rgb: tuple[float, float, float],
    *,
    alpha: float = 1.0,
    feather_sigma: float = 0.0,
    lighting: Any | None = None,
) -> None:
    """在浮点画布上以 2x 超采样抗锯齿方式绘制实心多边形。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    pts_hi = np.round(np.asarray(points, dtype=np.float32) * 2.0).astype(np.int32)
    cv2.fillPoly(mask_hi, [pts_hi], 255)
    mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    if feather_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=feather_sigma, sigmaY=feather_sigma)
    mask = np.clip(mask * float(alpha), 0.0, 1.0)

    fill = np.empty_like(canvas_f32)
    fill[..., 0] = color_rgb[0]
    fill[..., 1] = color_rgb[1]
    fill[..., 2] = color_rgb[2]
    if lighting is not None:
        fill = fill * lighting
    m3 = mask[..., None]
    canvas_f32[:] = canvas_f32 * (1.0 - m3) + fill * m3


def _draw_soft_shadow(
    canvas_f32: Any,
    points: list[tuple[float, float]],
    *,
    opacity: float = 0.28,
    blur_sigma: float = 18.0,
    tint_rgb: tuple[float, float, float] = (18.0, 16.0, 14.0),
) -> None:
    """绘制柔和物理投影（乘性+暗部偏色，避免死黑生硬边缘）。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    pts = np.round(np.asarray(points, dtype=np.float32)).astype(np.int32)
    cv2.fillPoly(mask, [pts], 1.0)
    if blur_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=blur_sigma, sigmaY=blur_sigma)
    alpha = np.clip(mask * float(opacity), 0.0, 0.92)[..., None]
    tint = np.asarray(tint_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - alpha) + tint * alpha


def _draw_soft_ellipse_shadow(
    canvas_f32: Any,
    center: tuple[float, float],
    axes: tuple[float, float],
    angle: float = 0.0,
    *,
    opacity: float = 0.30,
    blur_sigma: float = 16.0,
    tint_rgb: tuple[float, float, float] = (18.0, 16.0, 14.0),
) -> None:
    """绘制柔和椭圆落地影。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    cv2.ellipse(
        mask,
        (int(round(center[0])), int(round(center[1]))),
        (max(1, int(round(axes[0]))), max(1, int(round(axes[1])))),
        float(angle),
        0.0,
        360.0,
        1.0,
        -1,
    )
    if blur_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=blur_sigma, sigmaY=blur_sigma)
    alpha = np.clip(mask * float(opacity), 0.0, 0.92)[..., None]
    tint = np.asarray(tint_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - alpha) + tint * alpha


def _warp_plane_onto_canvas(
    canvas_rgb: Any,
    artwork_rgb: Any,
    dst_quad: list[tuple[float, float]],
    *,
    lighting_map: Any | None = None,
    specular_strength: float = 0.0,
    multiply_blend: float = 0.0,
    rounded_mask_px: int = 0,
) -> Any:
    """将画稿按 cover 裁切并经 LANCZOS4 透视映射到目标四边形，叠加抗锯齿掩码、物理光照、材质乘性融合与玻璃高光。"""
    import cv2
    import numpy as np

    h, w = canvas_rgb.shape[:2]
    target_aspect = _quad_aspect(dst_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]

    src_pts = np.array(
        [[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]],
        dtype=np.float32,
    )
    dst_pts = np.array(dst_quad, dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped = cv2.warpPerspective(
        cropped,
        matrix,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    # 构造平滑抗锯齿多边形掩码（支持圆角透视掩码）
    if rounded_mask_px > 0:
        mw, mh = 600, max(120, int(round(600.0 / target_aspect)))
        r = max(4, min(mw // 4, mh // 4, int(round(rounded_mask_px * (mw / max(240.0, float(aw)))))))
        src_mask = np.zeros((mh, mw), dtype=np.uint8)
        cv2.rectangle(src_mask, (r, 0), (mw - r, mh), 255, -1)
        cv2.rectangle(src_mask, (0, r), (mw, mh - r), 255, -1)
        for cx, cy in ((r, r), (mw - r, r), (mw - r, mh - r), (r, mh - r)):
            cv2.circle(src_mask, (cx, cy), r, 255, -1)
        m_src = np.array([[0.0, 0.0], [mw - 1.0, 0.0], [mw - 1.0, mh - 1.0], [0.0, mh - 1.0]], dtype=np.float32)
        m_mat = cv2.getPerspectiveTransform(m_src, dst_pts)
        mask = cv2.warpPerspective(
            src_mask.astype(np.float32) / 255.0,
            m_mat,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=0.65, sigmaY=0.65)
    else:
        mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        pts_hi = np.round(dst_pts * 2.0).astype(np.int32)
        cv2.fillPoly(mask_hi, [pts_hi], 255)
        mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=0.6, sigmaY=0.6)

    # 乘性材质纹理融合（例如棉麻托特包经纬纹理渗入）
    if multiply_blend > 0.0:
        mb = max(0.0, min(1.0, float(multiply_blend)))
        base_norm = np.clip(canvas_rgb.astype(np.float32) / 255.0, 0.0, 1.0)
        # 适度提亮底纹避免过暗，保留布纹与折痕立体感
        fabric_factor = 0.14 + 0.86 * base_norm
        multiplied = warped * fabric_factor
        warped = warped * (1.0 - mb) + multiplied * mb

    # 物理方向光衰减图
    if lighting_map is not None:
        lmap = np.asarray(lighting_map, dtype=np.float32)
        if lmap.ndim == 2:
            lmap = lmap[..., None]
        warped = warped * lmap

    # 斜向柔和玻璃 / 哑光棚拍高光（screen 混合）
    if specular_strength > 0.0:
        xs = dst_pts[:, 0]
        ys = dst_pts[:, 1]
        x0, x1 = float(xs.min()), float(xs.max())
        y0, y1 = float(ys.min()), float(ys.max())
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = (xx - x0) / max(1.0, x1 - x0)
        v = (yy - y0) / max(1.0, y1 - y0)
        diag = u * 0.72 + v * 0.48
        band1 = np.exp(-((diag - 0.34) / 0.16) ** 2)
        band2 = 0.45 * np.exp(-((diag - 0.66) / 0.08) ** 2)
        grad = np.clip((1.0 - u * 0.55 - v * 0.45), 0.0, 1.0) * 0.35
        spec = np.clip((band1 + band2 + grad) * float(specular_strength), 0.0, 0.75)[..., None]
        w_norm = np.clip(warped / 255.0, 0.0, 1.0)
        warped = (1.0 - (1.0 - w_norm) * (1.0 - spec)) * 255.0

    m3 = np.clip(mask, 0.0, 1.0)[..., None]
    out = canvas_rgb.astype(np.float32) * (1.0 - m3) + np.clip(warped, 0.0, 255.0) * m3
    return np.clip(out, 0.0, 255.0)


def _studio_backdrop(
    w: int,
    h: int,
    base_hex: str,
    *,
    horizon_ratio: float | None = None,
    warm_shift: float = 0.0,
    grain: float = 2.2,
) -> Any:
    """生成带物理棚拍渐变与细微建筑肌理的无拼接背景画布。"""
    import numpy as np

    L, C, hue = hex_to_oklch(base_hex)
    # 保证棚拍背景温润柔和不过曝不过暗
    wall_L = max(0.84, min(0.93, L if L >= 0.72 else 0.89))
    wall_C = min(0.022, max(0.006, C * 0.35 + warm_shift))
    top_rgb = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(min(0.96, wall_L + 0.03), wall_C, hue)))
    bot_rgb = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.76, wall_L - 0.07), wall_C * 1.15, hue)))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    yn = yy / max(1.0, float(h - 1))
    xn = xx / max(1.0, float(w - 1))

    # 棚拍左上方主光径向柔和衰减
    radial = np.exp(-(((xn - 0.28) ** 2) / 0.42 + ((yn - 0.22) ** 2) / 0.55))
    canvas = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        base = top_rgb[c] * (1.0 - yn * 0.85) + bot_rgb[c] * (yn * 0.85)
        canvas[..., c] = base * (0.92 + 0.10 * radial)

    if horizon_ratio is not None:
        hy = int(round(h * horizon_ratio))
        desk_top = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.74, wall_L - 0.08), wall_C * 1.3, hue)))
        desk_bot = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.68, wall_L - 0.14), wall_C * 1.35, hue)))
        t = np.clip((yy[hy:, :] - hy) / max(1.0, float(h - hy)), 0.0, 1.0)
        for c in range(3):
            canvas[hy:, :, c] = desk_top[c] * (1.0 - t) + desk_bot[c] * t
        # 墙面与台面交界柔和环境遮蔽线
        seam = np.exp(-((yy - hy) / 5.5) ** 2)[..., None]
        canvas *= 1.0 - 0.08 * seam

    # 确定性极细建筑微粒（零噪点感）
    if grain > 0:
        rng = np.random.default_rng(5130)
        noise = rng.normal(0.0, grain, size=(h, w, 1)).astype(np.float32)
        canvas = np.clip(canvas + noise, 0.0, 255.0)
    return canvas


def _build_auto_side_panel(theme: dict[str, Any], title: str, width: int = 560, height: int = 860) -> Any:
    """为 packaging-box 自动生成协调的商业包装品牌侧面板（纯色高质感面 + 细饰线 + 条码意象）。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    accent = theme.get("accent", "#B84A27")
    L, C, h = hex_to_oklch(accent)
    panel_hex = nudge_away_from_tailwind(oklch_to_hex(max(0.24, min(0.42, L * 0.78)), min(0.11, C * 0.85), h))
    fg_hex = "#F5F1E8"
    line_hex = nudge_away_from_tailwind(oklch_to_hex(0.78, min(0.04, C * 0.45), h))

    im = Image.new("RGB", (width, height), parse_hex(panel_hex))
    draw = ImageDraw.Draw(im)
    fg = parse_hex(fg_hex)
    line_c = parse_hex(line_hex)

    # 精致双层细框线
    draw.rectangle([34, 34, width - 34, height - 34], outline=line_c, width=2)
    draw.rectangle([48, 48, width - 48, height - 48], outline=line_c, width=1)

    # 顶部简约品牌几何徽记
    cx = width // 2
    draw.ellipse([cx - 34, 116, cx + 34, 184], outline=fg, width=3)
    draw.line([cx - 18, 150, cx + 18, 150], fill=fg, width=2)
    draw.line([cx, 132, cx, 168], fill=fg, width=2)

    font_path = find_system_font(cjk=True) or find_system_font(cjk=False)
    try:
        font_lg = ImageFont.truetype(str(font_path), 30) if font_path else ImageFont.load_default()
        font_sm = ImageFont.truetype(str(font_path), 18) if font_path else ImageFont.load_default()
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    label = (title or "STUDIO EDITION").strip()[:20]
    draw.text((cx, 248), label, fill=fg, font=font_lg, anchor="mm")
    draw.line([110, 294, width - 110, 294], fill=line_c, width=1)
    draw.text((cx, 336), "CRAFTED · ARCHIVAL QUALITY", fill=line_c, font=font_sm, anchor="mm")

    # 底部白色静音区小号条码饰块
    bx0, by0, bx1, by1 = 128, height - 210, width - 128, height - 96
    draw.rectangle([bx0, by0, bx1, by1], fill=(248, 246, 242))
    bar_x = bx0 + 26
    pattern = (2, 1, 3, 1, 2, 2, 1, 1, 3, 2, 1, 2, 1, 3, 1, 2, 2, 1, 2, 1, 3, 1, 2)
    for idx, w_unit in enumerate(pattern):
        bw = w_unit * 4
        if bar_x + bw >= bx1 - 24:
            break
        if idx % 2 == 0:
            draw.rectangle([bar_x, by0 + 18, bar_x + bw, by1 - 28], fill=(24, 24, 26))
        bar_x += bw + 3
    draw.text((cx, by1 - 14), "6 901234 567892", fill=(36, 36, 38), font=font_sm, anchor="mm")

    return np.asarray(im, dtype=np.uint8)


def _blend_aa_line(
    canvas_f32: Any,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color_rgb: tuple[float, float, float],
    *,
    thickness: int = 1,
    alpha: float = 0.14,
) -> None:
    """在浮点画布上绘制柔和半透明抗锯齿细线，避免生硬不透明亮边。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    cv2.line(
        mask,
        (int(round(p0[0])), int(round(p0[1]))),
        (int(round(p1[0])), int(round(p1[1]))),
        1.0,
        max(1, int(thickness)),
        cv2.LINE_AA,
    )
    a = np.clip(mask * float(alpha), 0.0, 1.0)[..., None]
    col = np.asarray(color_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - a) + col * a


def _sample_artwork_border_rgb(artwork_rgb: Any) -> tuple[float, float, float]:
    """采样画稿四周边缘主色中位数，供包装顶盖与手机状态栏严格承接主色调。"""
    import numpy as np

    h, w = artwork_rgb.shape[:2]
    bh = max(2, int(round(h * 0.06)))
    bw = max(2, int(round(w * 0.05)))
    strips = [
        artwork_rgb[:bh, :, :].reshape(-1, 3),
        artwork_rgb[:, :bw, :].reshape(-1, 3),
        artwork_rgb[:, max(0, w - bw) :, :].reshape(-1, 3),
    ]
    border = np.concatenate(strips, axis=0)
    med = np.median(border, axis=0)
    return float(med[0]), float(med[1]), float(med[2])


def _bilinear_quad_pt(quad: list[tuple[float, float]], u: float, v: float) -> tuple[float, float]:
    """在四边形 (tl, tr, br, bl) 内按双线性参数 (u, v) 插值坐标，保证内外透视严格同心。"""
    p0, p1, p2, p3 = quad
    tx = p0[0] * (1.0 - u) + p1[0] * u
    ty = p0[1] * (1.0 - u) + p1[1] * u
    bx = p3[0] * (1.0 - u) + p2[0] * u
    by = p3[1] * (1.0 - u) + p2[1] * u
    return (tx * (1.0 - v) + bx * v, ty * (1.0 - v) + by * v)


def _render_poster_frame(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 1：美术馆柔光暖灰墙面 + 物理透视校准 3/4 胡桃木 45° 斜拼相框 + 内凹白卡装裱。"""
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], warm_shift=0.006, grain=2.4)

    # 柔和美术馆窗影斜光
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    diag = (xx / w) * 0.78 + (yy / h) * 0.55
    sun_beam = np.exp(-((diag - 0.36) / 0.24) ** 2) * 0.065
    shadow_beam = np.exp(-((diag - 0.88) / 0.20) ** 2) * 0.055
    canvas = np.clip(canvas * (1.0 + sun_beam - shadow_beam)[..., None], 0.0, 255.0)

    # 严格校准右前方相机透视：右缘更近更高 (h_right=972 > h_left=916)，右侧胡桃木外侧厚边向墙面收敛
    outer = [(430.0, 142.0), (1160.0, 114.0), (1160.0, 1086.0), (430.0, 1058.0)]
    depth_dx, depth_dy = 28.0, 10.0
    side_right = [
        outer[1],
        (outer[1][0] + depth_dx, outer[1][1] + depth_dy),
        (outer[2][0] + depth_dx, outer[2][1] - depth_dy),
        outer[2],
    ]
    mat_quad = [
        _bilinear_quad_pt(outer, 0.062, 0.048),
        _bilinear_quad_pt(outer, 0.938, 0.048),
        _bilinear_quad_pt(outer, 0.938, 0.952),
        _bilinear_quad_pt(outer, 0.062, 0.952),
    ]
    art_quad = [
        _bilinear_quad_pt(outer, 0.145, 0.118),
        _bilinear_quad_pt(outer, 0.855, 0.118),
        _bilinear_quad_pt(outer, 0.855, 0.882),
        _bilinear_quad_pt(outer, 0.145, 0.882),
    ]

    # 墙面双层柔和投影（右下方柔影 + 贴墙接触影）
    shadow_far = [
        (outer[0][0] + 28.0, outer[0][1] + 34.0),
        (side_right[1][0] + 38.0, side_right[1][1] + 34.0),
        (side_right[2][0] + 42.0, side_right[2][1] + 42.0),
        (outer[3][0] + 30.0, outer[3][1] + 38.0),
    ]
    shadow_near = [
        (outer[0][0] + 10.0, outer[0][1] + 12.0),
        (side_right[1][0] + 14.0, side_right[1][1] + 12.0),
        (side_right[2][0] + 16.0, side_right[2][1] + 16.0),
        (outer[3][0] + 12.0, outer[3][1] + 14.0),
    ]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.20, blur_sigma=34.0)
    _draw_soft_shadow(canvas, shadow_near, opacity=0.28, blur_sigma=11.0)

    # 胡桃木外框与右侧立体厚度面（带细腻顺纹木质明暗）
    walnut_front = (76.0, 53.0, 39.0)
    walnut_side = (48.0, 33.0, 24.0)
    wood_grain_v = 1.0 + 0.035 * np.sin(xx * 0.42 + np.sin(yy * 0.03) * 1.4)
    wood_grain_h = 1.0 + 0.035 * np.sin(yy * 0.42 + np.sin(xx * 0.03) * 1.4)
    wood_light = (0.93 + 0.11 * (xx / w)) * (0.96 + 0.04 * (1.0 - yy / h))
    side_light = (0.92 + 0.08 * (1.0 - yy / h))[..., None]
    _draw_aa_polygon(canvas, side_right, walnut_side, lighting=side_light)
    # 分别绘制上下左右 4 根 45° 斜拼木条，使木纹方向自然垂直/水平交汇
    bar_top = [outer[0], outer[1], mat_quad[1], mat_quad[0]]
    bar_bot = [mat_quad[3], mat_quad[2], outer[2], outer[3]]
    bar_left = [outer[0], mat_quad[0], mat_quad[3], outer[3]]
    bar_right = [mat_quad[1], outer[1], outer[2], mat_quad[2]]
    _draw_aa_polygon(canvas, bar_top, (82.0, 58.0, 43.0), lighting=(wood_light * wood_grain_h)[..., None])
    _draw_aa_polygon(canvas, bar_bot, (68.0, 47.0, 35.0), lighting=(wood_light * wood_grain_h)[..., None])
    _draw_aa_polygon(canvas, bar_left, walnut_front, lighting=(wood_light * wood_grain_v)[..., None])
    _draw_aa_polygon(canvas, bar_right, (80.0, 56.0, 42.0), lighting=(wood_light * wood_grain_v)[..., None])

    # 四角精致 45° 斜拼木纹接缝线与右侧转角微光
    for idx in range(4):
        _blend_aa_line(canvas, outer[idx], mat_quad[idx], (26.0, 17.0, 12.0), thickness=2, alpha=0.55)
        _blend_aa_line(
            canvas,
            (outer[idx][0] + 1.2, outer[idx][1] + 1.2),
            (mat_quad[idx][0] + 1.2, mat_quad[idx][1] + 1.2),
            (132.0, 102.0, 82.0),
            thickness=1,
            alpha=0.22,
        )
    _blend_aa_line(canvas, outer[1], outer[2], (148.0, 118.0, 96.0), thickness=1, alpha=0.24)

    # 内凹白卡纸装裱留白 Matboard
    mat_color = (247.0, 244.0, 238.0)
    mat_light = (0.96 + 0.05 * (xx / w) - 0.03 * (yy / h))[..., None]
    _draw_aa_polygon(canvas, mat_quad, mat_color, lighting=mat_light)
    # 外框内缘投在卡纸上的柔和内凹阴影
    inner_shadow_top = [
        mat_quad[0],
        mat_quad[1],
        (mat_quad[1][0], mat_quad[1][1] + 12.0),
        (mat_quad[0][0], mat_quad[0][1] + 12.0),
    ]
    inner_shadow_right = [
        (mat_quad[1][0] - 12.0, mat_quad[1][1]),
        mat_quad[1],
        mat_quad[2],
        (mat_quad[2][0] - 12.0, mat_quad[2][1]),
    ]
    inner_shadow_left = [
        mat_quad[0],
        (mat_quad[0][0] + 7.0, mat_quad[0][1]),
        (mat_quad[3][0] + 7.0, mat_quad[3][1]),
        mat_quad[3],
    ]
    _draw_soft_shadow(canvas, inner_shadow_top, opacity=0.14, blur_sigma=4.5)
    _draw_soft_shadow(canvas, inner_shadow_right, opacity=0.13, blur_sigma=4.5)
    _draw_soft_shadow(canvas, inner_shadow_left, opacity=0.07, blur_sigma=3.5)

    # 卡纸画窗 45° 内凹斜边暗影与亮边
    bevel_quad = [
        (art_quad[0][0] - 4.0, art_quad[0][1] - 4.0),
        (art_quad[1][0] + 4.0, art_quad[1][1] - 4.0),
        (art_quad[2][0] + 4.0, art_quad[2][1] + 4.0),
        (art_quad[3][0] - 4.0, art_quad[3][1] + 4.0),
    ]
    _draw_aa_polygon(canvas, bevel_quad, (216.0, 211.0, 202.0))
    _blend_aa_line(canvas, bevel_quad[0], bevel_quad[1], (168.0, 162.0, 152.0), thickness=2, alpha=0.55)
    _blend_aa_line(canvas, bevel_quad[1], bevel_quad[2], (176.0, 170.0, 160.0), thickness=2, alpha=0.45)
    _blend_aa_line(canvas, bevel_quad[3], bevel_quad[2], (254.0, 252.0, 248.0), thickness=1, alpha=0.65)

    # 透视映射画作 + 棚拍柔和受光 + 玻璃斜光
    art_light = 0.96 + 0.06 * (xx / w)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        art_quad,
        lighting_map=art_light,
        specular_strength=0.13,
    )
    return canvas, art_quad


def _render_laptop_desk(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 2：极简建筑桌面 + 优雅 3/4 商业视角阳极氧化铝轻薄笔记本（高清错落 QWERTY 键帽 + 金属倒角触控板）。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw

    w, h = 1600, 1100
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.56, warm_shift=0.005, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 优雅 3/4 商业视角（右前方机位，右侧更近，屏幕与底座纵深自然收敛）
    lid_outer = [(376.0, 172.0), (1168.0, 144.0), (1138.0, 678.0), (404.0, 658.0)]
    lid_side_right = [
        lid_outer[1],
        (1179.0, 149.0),
        (1149.0, 678.0),
        lid_outer[2],
    ]
    screen_quad = [
        _bilinear_quad_pt(lid_outer, 0.036, 0.056),
        _bilinear_quad_pt(lid_outer, 0.964, 0.056),
        _bilinear_quad_pt(lid_outer, 0.964, 0.946),
        _bilinear_quad_pt(lid_outer, 0.036, 0.946),
    ]

    deck_top = [(404.0, 658.0), (1138.0, 678.0), (1362.0, 868.0), (220.0, 828.0)]
    deck_front = [(220.0, 828.0), (1362.0, 868.0), (1354.0, 892.0), (228.0, 852.0)]
    deck_side_right = [(1138.0, 678.0), (1149.0, 678.0), (1369.0, 864.0), (1362.0, 868.0)]

    # 桌面双层落地影
    shadow_far = [(194.0, 844.0), (1404.0, 886.0), (1378.0, 944.0), (218.0, 902.0)]
    shadow_contact = [(224.0, 846.0), (1358.0, 886.0), (1350.0, 904.0), (232.0, 864.0)]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.22, blur_sigma=30.0)
    _draw_soft_shadow(canvas, shadow_contact, opacity=0.42, blur_sigma=7.0)

    # 阳极氧化铝金属层次（顶面微径向拉丝反光 + 前缘暗面 + 屏幕外框）
    alu_light = (0.91 + 0.13 * (xx / w) - 0.04 * np.clip((yy - 650.0) / 260.0, 0.0, 1.0))[..., None]
    front_light = (0.86 + 0.16 * (xx / w))[..., None]
    _draw_aa_polygon(canvas, lid_side_right, (144.0, 147.0, 152.0))
    _draw_aa_polygon(canvas, lid_outer, (28.0, 30.0, 34.0))
    _draw_aa_polygon(canvas, deck_side_right, (124.0, 126.0, 132.0))
    _draw_aa_polygon(canvas, deck_top, (176.0, 179.0, 184.0), lighting=alu_light)
    _draw_aa_polygon(canvas, deck_front, (112.0, 115.0, 121.0), lighting=front_light)

    # 屏幕转轴暗槽与前缘开合凹槽细节
    hinge = [
        _bilinear_quad_pt(deck_top, 0.08, 0.0),
        _bilinear_quad_pt(deck_top, 0.92, 0.0),
        _bilinear_quad_pt(deck_top, 0.92, 0.055),
        _bilinear_quad_pt(deck_top, 0.08, 0.055),
    ]
    _draw_aa_polygon(canvas, hinge, (34.0, 36.0, 40.0))
    _blend_aa_line(canvas, deck_top[3], deck_top[2], (234.0, 237.0, 242.0), thickness=2, alpha=0.72)
    notch = [
        _bilinear_quad_pt(deck_front, 0.44, 0.05),
        _bilinear_quad_pt(deck_front, 0.56, 0.05),
        _bilinear_quad_pt(deck_front, 0.55, 0.44),
        _bilinear_quad_pt(deck_front, 0.45, 0.44),
    ]
    _draw_aa_polygon(canvas, notch, (82.0, 85.0, 90.0))

    # 正视高清绘制完整规整的错落 QWERTY 独立圆角键帽网格 + 金属倒角触控板
    kb_w, kb_h = 1200, 420
    kb_im = Image.new("RGB", (kb_w, kb_h), (168, 171, 176))
    kdraw = ImageDraw.Draw(kb_im)

    # 键盘凹槽底座（带微弱暗影倒角）
    well_x0, well_y0, well_x1, well_y1 = 44, 18, kb_w - 44, 248
    kdraw.rounded_rectangle([well_x0 - 2, well_y0 - 2, well_x1 + 2, well_y1 + 2], radius=14, fill=(138, 141, 146))
    kdraw.rounded_rectangle([well_x0, well_y0, well_x1, well_y1], radius=12, fill=(112, 115, 120))

    # 真实错落 QWERTY 6 行键宽权重定义
    row_specs: list[list[float]] = [
        [1.45, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.35],  # Esc + F1-F12 + Power
        [1.0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.8],    # ` 1-0 - = Backspace
        [1.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.3],    # Tab QWERTY... \
        [1.75, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.05],     # Caps ASDF... Return
        [2.25, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.55],        # LShift ZXCV... RShift
        [1.0, 1.0, 1.0, 1.25, 5.2, 1.25, 1.0, 1.0, 1.0, 1.1],  # Bottom + Space + Arrows
    ]
    row_heights = [22, 33, 33, 33, 33, 35]
    gap_x, gap_y = 6.0, 5.5
    inner_x0, inner_x1 = well_x0 + 12.0, well_x1 - 12.0
    cur_y = float(well_y0 + 10.0)

    for r_idx, weights in enumerate(row_specs):
        rh = float(row_heights[r_idx])
        total_w = sum(weights)
        usable_w = (inner_x1 - inner_x0) - gap_x * (len(weights) - 1)
        unit_w = usable_w / total_w
        cur_x = inner_x0
        for c_idx, weight in enumerate(weights):
            kw = weight * unit_w
            x0, x1 = int(round(cur_x)), int(round(cur_x + kw))
            y0, y1 = int(round(cur_y)), int(round(cur_y + rh))
            # 倒 T 方向键（最后一行第 8 列拆分上下半高键）
            if r_idx == 5 and c_idx == 8:
                mid_y = (y0 + y1) // 2
                for sub_y0, sub_y1 in ((y0, mid_y - 2), (mid_y + 2, y1)):
                    kdraw.rounded_rectangle([x0, sub_y0 + 1, x1, sub_y1 + 2], radius=4, fill=(18, 20, 23))
                    kdraw.rounded_rectangle([x0, sub_y0, x1, sub_y1], radius=4, fill=(40, 43, 48))
                    kdraw.rounded_rectangle([x0 + 1, sub_y0 + 1, x1 - 1, sub_y1 - 1], radius=3, outline=(62, 66, 72), width=1)
            else:
                # 键槽凹影 + 深灰圆角键帽 + 顶部微弱受光倒角
                kdraw.rounded_rectangle([x0, y0 + 2, x1, y1 + 3], radius=5, fill=(18, 20, 23))
                kdraw.rounded_rectangle([x0, y0, x1, y1], radius=5, fill=(38, 41, 46))
                kdraw.rounded_rectangle([x0 + 1, y0 + 1, x1 - 1, y1 - 1], radius=4, outline=(60, 64, 70), width=1)
            cur_x += kw + gap_x
        cur_y += rh + gap_y

    # 居中金属倒角玻璃触控板
    tp_x0, tp_y0, tp_x1, tp_y1 = 382, 266, 818, 404
    kdraw.rounded_rectangle([tp_x0 - 2, tp_y0 - 2, tp_x1 + 2, tp_y1 + 2], radius=14, fill=(196, 199, 204))
    kdraw.rounded_rectangle([tp_x0, tp_y0, tp_x1, tp_y1], radius=12, fill=(154, 158, 164), outline=(116, 120, 126), width=2)

    kb_tex = np.asarray(kb_im, dtype=np.uint8)
    kb_quad = [
        _bilinear_quad_pt(deck_top, 0.055, 0.095),
        _bilinear_quad_pt(deck_top, 0.945, 0.095),
        _bilinear_quad_pt(deck_top, 0.945, 0.935),
        _bilinear_quad_pt(deck_top, 0.055, 0.935),
    ]
    canvas = _warp_plane_onto_canvas(canvas, kb_tex, kb_quad, lighting_map=0.97)

    # 顶部微型摄像头与屏幕画稿透视映射
    cam_pt = _bilinear_quad_pt(lid_outer, 0.50, 0.028)
    cv2.circle(canvas, (int(round(cam_pt[0])), int(round(cam_pt[1]))), 4, (58.0, 62.0, 68.0), -1, cv2.LINE_AA)
    screen_light = 0.97 + 0.05 * (xx / w)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        screen_quad,
        lighting_map=screen_light,
        specular_strength=0.12,
    )
    return canvas, screen_quad


def _render_phone_stand(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 3：统一右前方 3D 透视 + 温润石材凹陷卡槽底座 + 高清超采样平滑圆角钛金属智能手机（44px 顶部状态栏安全带）。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    w, h = 1400, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.72, warm_shift=0.008, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 1) 统一右前方相机透视的温润石材底座（右缘更近更高，可见右侧暗面）
    ped_top = [(426.0, 804.0), (1056.0, 838.0), (986.0, 922.0), (346.0, 884.0)]
    ped_front = [(346.0, 884.0), (986.0, 922.0), (986.0, 1036.0), (346.0, 988.0)]
    ped_right = [(986.0, 922.0), (1056.0, 838.0), (1056.0, 944.0), (986.0, 1036.0)]

    _draw_soft_shadow(
        canvas,
        [(334.0, 992.0), (998.0, 1044.0), (1094.0, 956.0), (1076.0, 934.0), (382.0, 962.0)],
        opacity=0.26,
        blur_sigma=24.0,
    )
    _draw_soft_shadow(
        canvas,
        [(348.0, 988.0), (988.0, 1038.0), (1058.0, 946.0), (1048.0, 940.0), (984.0, 1026.0), (354.0, 982.0)],
        opacity=0.38,
        blur_sigma=6.0,
    )

    stone_light = (0.93 + 0.09 * (xx / w))[..., None]
    _draw_aa_polygon(canvas, ped_top, (226.0, 220.0, 210.0), lighting=stone_light)
    _draw_aa_polygon(canvas, ped_front, (206.0, 199.0, 189.0), lighting=stone_light)
    _draw_aa_polygon(canvas, ped_right, (176.0, 169.0, 159.0))
    _blend_aa_line(canvas, ped_front[0], ped_front[1], (244.0, 240.0, 232.0), thickness=1, alpha=0.45)
    _blend_aa_line(canvas, ped_front[1], ped_right[1], (238.0, 233.0, 224.0), thickness=1, alpha=0.35)

    # 底座顶部真实凹陷卡槽（Recessed Slot + 槽内深接触阴影），稳稳托住手机底边
    slot_outer = [
        _bilinear_quad_pt(ped_top, 0.19, 0.44),
        _bilinear_quad_pt(ped_top, 0.84, 0.44),
        _bilinear_quad_pt(ped_top, 0.84, 0.72),
        _bilinear_quad_pt(ped_top, 0.19, 0.72),
    ]
    slot_inner = [
        _bilinear_quad_pt(ped_top, 0.20, 0.49),
        _bilinear_quad_pt(ped_top, 0.83, 0.49),
        _bilinear_quad_pt(ped_top, 0.83, 0.70),
        _bilinear_quad_pt(ped_top, 0.20, 0.70),
    ]
    _draw_aa_polygon(canvas, slot_outer, (176.0, 169.0, 159.0))
    _draw_aa_polygon(canvas, slot_inner, (88.0, 83.0, 77.0))
    _draw_soft_shadow(canvas, slot_inner, opacity=0.45, blur_sigma=4.0)
    _draw_soft_ellipse_shadow(canvas, (692.0, 874.0), (220.0, 22.0), 3.0, opacity=0.30, blur_sigma=12.0)

    # 2) 在正视高清超采样平面 (720×1460) 绘制完整平滑圆角钛金属机身、黑色窄边框、44px 状态栏安全带与内屏画稿
    pw, ph = 720, 1460
    phone_im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(phone_im)
    # 钛金属外框 (R=92) + 精细中框倒角高光 + 黑色窄屏边框 (R=76)
    pdraw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=92, fill=(142, 140, 136, 255))
    pdraw.rounded_rectangle([4, 4, pw - 5, ph - 5], radius=88, outline=(190, 187, 181, 255), width=4)
    pdraw.rounded_rectangle([10, 10, pw - 11, ph - 11], radius=82, outline=(96, 94, 90, 255), width=3)
    pdraw.rounded_rectangle([16, 16, pw - 17, ph - 17], radius=76, fill=(18, 20, 24, 255))

    # 内嵌屏幕画布 (R=62)，顶部预留 44px 纯深色/主题协调状态栏安全带
    sx0, sy0, sx1, sy1 = 34, 34, pw - 34, ph - 34
    sw, sh = sx1 - sx0, sy1 - sy0
    status_h = 44

    # 采样画稿顶部边缘色并压暗作为主题协调深色状态栏底色
    top_med = _sample_artwork_border_rgb(artwork_rgb)
    sb_r = int(round(max(12.0, min(32.0, top_med[0] * 0.14))))
    sb_g = int(round(max(14.0, min(34.0, top_med[1] * 0.14))))
    sb_b = int(round(max(16.0, min(38.0, top_med[2] * 0.14))))
    screen_im = Image.new("RGB", (sw, sh), (sb_r, sb_g, sb_b))
    sdraw = ImageDraw.Draw(screen_im)

    # 用户网页/界面截图严格贴在 44px 状态栏正下方，100% 杜绝灵动岛遮挡顶部导航栏
    content_h = sh - status_h
    cropped = _cover_crop(artwork_rgb, sw / float(content_h))
    art_pil = Image.fromarray(cropped, mode="RGB").resize((sw, content_h), Image.Resampling.LANCZOS)
    screen_im.paste(art_pil, (0, status_h))

    # 状态栏微细节：居中灵动岛胶囊 + 左侧时间 + 右侧极简信号/电池
    pill_w, pill_h = 148, 24
    px0 = (sw - pill_w) // 2
    py0 = (status_h - pill_h) // 2
    sdraw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=12, fill=(6, 7, 9), outline=(42, 46, 54), width=1)
    sdraw.ellipse([px0 + pill_w - 24, py0 + 6, px0 + pill_w - 12, py0 + 18], fill=(22, 32, 48))

    font_path = find_system_font(cjk=False) or find_system_font(cjk=True)
    try:
        sb_font = ImageFont.truetype(str(font_path), 19) if font_path else ImageFont.load_default()
    except Exception:
        sb_font = ImageFont.load_default()
    sdraw.text((76, status_h // 2), "9:41", fill=(238, 240, 244), font=sb_font, anchor="mm")
    # 右侧极简信号条与电池轮廓
    bx = sw - 122
    for idx, bar_h in enumerate((6, 9, 12, 15)):
        sdraw.rectangle([bx + idx * 6, 29 - bar_h, bx + idx * 6 + 3, 29], fill=(234, 236, 240))
    bat_x = sw - 86
    sdraw.rounded_rectangle([bat_x, 16, bat_x + 28, 29], radius=3, outline=(234, 236, 240), width=2)
    sdraw.rectangle([bat_x + 3, 19, bat_x + 23, 26], fill=(234, 236, 240))
    sdraw.rectangle([bat_x + 29, 20, bat_x + 31, 25], fill=(234, 236, 240))

    # 圆角屏幕遮罩 (R=62) 合成至手机正视画布
    scr_mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(scr_mask).rounded_rectangle([0, 0, sw - 1, sh - 1], radius=62, fill=255)
    phone_im.paste(screen_im, (sx0, sy0), scr_mask)

    phone_rgba = np.asarray(phone_im, dtype=np.float32)
    full_screen_mask = np.zeros((ph, pw), dtype=np.float32)
    full_screen_mask[sy0:sy1, sx0:sx1] = np.asarray(scr_mask, dtype=np.float32) / 255.0

    # 3) 统一右前方相机 3D Homography：右侧更近更高 (h_right=772 > h_left=720)，右侧厚度平滑圆角挤出
    body_quad = [(482.0, 148.0), (878.0, 118.0), (878.0, 890.0), (482.0, 868.0)]
    body_back_quad = [(502.0, 156.0), (904.0, 128.0), (904.0, 878.0), (502.0, 860.0)]

    src_pts = np.array([[0.0, 0.0], [pw - 1.0, 0.0], [pw - 1.0, ph - 1.0], [0.0, ph - 1.0]], dtype=np.float32)
    front_dst = np.array(body_quad, dtype=np.float32)
    back_dst = np.array(body_back_quad, dtype=np.float32)
    chassis_alpha = phone_rgba[..., 3] / 255.0

    # 沿透视厚度向量分层平滑挤出哑光钛金属侧边（与圆角外框 100% 贴合无尖角）
    n_steps = 18
    for step in range(n_steps, 0, -1):
        t = step / float(n_steps)
        step_dst = front_dst * (1.0 - t) + back_dst * t
        mat_s = cv2.getPerspectiveTransform(src_pts, step_dst)
        warped_a = cv2.warpPerspective(
            chassis_alpha,
            mat_s,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        # 哑光钛金属侧边柔和柱面金属反光（中段微亮、靠后偏暗）
        metal_tone = 96.0 + 34.0 * math.exp(-((t - 0.38) / 0.28) ** 2) - 18.0 * t
        a3 = np.clip(warped_a, 0.0, 1.0)[..., None]
        col = np.array([metal_tone + 3.0, metal_tone + 1.0, metal_tone - 2.0], dtype=np.float32).reshape(1, 1, 3)
        canvas[:] = canvas * (1.0 - a3) + col * a3

    # 右侧物理电源键与音量键微凸起（随右侧透视贴合）
    def _side_button(v0: float, v1: float, protrude: float = 4.5) -> None:
        top_p = _bilinear_quad_pt([body_quad[1], body_back_quad[1], body_back_quad[2], body_quad[2]], 0.50, v0)
        bot_p = _bilinear_quad_pt([body_quad[1], body_back_quad[1], body_back_quad[2], body_quad[2]], 0.50, v1)
        poly = [
            (top_p[0] - 2.0, top_p[1]),
            (top_p[0] + protrude, top_p[1] + 1.5),
            (bot_p[0] + protrude, bot_p[1] - 1.5),
            (bot_p[0] - 2.0, bot_p[1]),
        ]
        _draw_aa_polygon(canvas, poly, (166.0, 163.0, 158.0))
        _blend_aa_line(canvas, poly[1], poly[2], (224.0, 220.0, 214.0), thickness=1, alpha=0.55)

    _side_button(0.24, 0.34, 4.2)  # 电源键
    _side_button(0.39, 0.45, 3.6)  # 侧边动作/快捷键

    # 同一组精确 3D Homography 透视映射完整圆角机身与内屏
    mat_front = cv2.getPerspectiveTransform(src_pts, front_dst)
    warped_front = cv2.warpPerspective(
        phone_rgba,
        mat_front,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0.0, 0.0, 0.0, 0.0),
    )
    warped_scr_mask = cv2.warpPerspective(
        full_screen_mask,
        mat_front,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.0,
    )
    front_rgb = np.clip(warped_front[..., :3], 0.0, 255.0)
    front_a = np.clip(warped_front[..., 3:4] / 255.0, 0.0, 1.0)
    phone_light = (0.96 + 0.06 * (xx / w))[..., None]
    front_rgb = np.clip(front_rgb * phone_light, 0.0, 255.0)

    # 斜向玻璃高光（严格裁切于圆角内屏区域）
    xs, ys = front_dst[:, 0], front_dst[:, 1]
    u = (xx - float(xs.min())) / max(1.0, float(xs.max() - xs.min()))
    v = (yy - float(ys.min())) / max(1.0, float(ys.max() - ys.min()))
    diag = u * 0.72 + v * 0.46
    spec_raw = np.exp(-((diag - 0.34) / 0.16) ** 2) + 0.42 * np.exp(-((diag - 0.66) / 0.08) ** 2)
    spec = np.clip(spec_raw * 0.14 * warped_scr_mask, 0.0, 0.45)[..., None]
    f_norm = np.clip(front_rgb / 255.0, 0.0, 1.0)
    front_rgb = (1.0 - (1.0 - f_norm) * (1.0 - spec)) * 255.0

    canvas[:] = canvas * (1.0 - front_a) + front_rgb * front_a

    # 底座凹陷卡槽前唇遮挡手机最底端 10px，形成真实插槽嵌合感
    slot_front_lip = [
        _bilinear_quad_pt(ped_top, 0.16, 0.70),
        _bilinear_quad_pt(ped_top, 0.87, 0.70),
        ped_top[2],
        ped_top[3],
    ]
    _draw_aa_polygon(canvas, slot_front_lip, (226.0, 220.0, 210.0), lighting=stone_light)
    _blend_aa_line(canvas, slot_front_lip[0], slot_front_lip[1], (156.0, 149.0, 140.0), thickness=2, alpha=0.45)

    # 精确变换屏幕主区域四角作为返回 quad
    scr_src = np.array(
        [[[sx0, sy0 + status_h], [sx1, sy0 + status_h], [sx1, sy1], [sx0, sy1]]],
        dtype=np.float32,
    )
    scr_dst = cv2.perspectiveTransform(scr_src, mat_front)[0]
    screen_quad = [(float(pt[0]), float(pt[1])) for pt in scr_dst]
    return canvas, screen_quad


def _render_packaging_box(
    artwork_rgb: Any,
    theme: dict[str, Any],
    *,
    side_artwork_rgb: Any | None = None,
    title: str = "",
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 4：棚拍桌面 3D 立体商业包装礼盒（顶盖严格承接主色 + 柔和自然折角微光 + 双层落地影）。"""
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.70, warm_shift=0.008, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 3D 立体礼盒 6 个可见顶点
    p_ftl = (456.0, 286.0)  # 正面左上
    p_ftr = (938.0, 326.0)  # 正面右上
    p_fbr = (938.0, 976.0)  # 正面右下
    p_fbl = (456.0, 912.0)  # 正面左下
    p_rtr = (1182.0, 246.0)  # 右侧右上
    p_rbr = (1182.0, 868.0)  # 右侧右下
    p_ttl = (712.0, 214.0)  # 顶面左上

    front_quad = [p_ftl, p_ftr, p_fbr, p_fbl]
    side_quad = [p_ftr, p_rtr, p_rbr, p_fbr]
    top_quad = [p_ttl, p_rtr, p_ftr, p_ftl]

    # 双层台面落地影（环境大影 + 盒底接触影）
    shadow_ambient = [(466.0, 916.0), (1186.0, 868.0), (1338.0, 962.0), (618.0, 1044.0)]
    shadow_contact = [(452.0, 914.0), (940.0, 980.0), (1188.0, 872.0), (1176.0, 886.0), (940.0, 996.0), (456.0, 926.0)]
    _draw_soft_shadow(canvas, shadow_ambient, opacity=0.22, blur_sigma=32.0)
    _draw_soft_shadow(canvas, shadow_contact, opacity=0.44, blur_sigma=7.0)

    # 顶盖面：严格继承主画稿边缘主色并做柔和棚拍顶部受光提亮 (~1.22x 渐变)，告别灰白发飘盖板感
    base_r, base_g, base_b = _sample_artwork_border_rgb(artwork_rgb)
    # 若边缘主色接近纯白（如高白底画稿），仍保持温和 1.04x；深色/中色主调则以 1.22x 柔和提亮
    lum = 0.2126 * base_r + 0.7152 * base_g + 0.0722 * base_b
    lift = 1.22 if lum < 170.0 else (1.10 if lum < 215.0 else 1.03)
    lid_rgb = (
        min(242.0, base_r * lift),
        min(242.0, base_g * lift),
        min(242.0, base_b * lift),
    )
    top_grad = (1.05 - 0.10 * np.clip((xx - 456.0) / 726.0, 0.0, 1.0) - 0.04 * np.clip((yy - 214.0) / 115.0, 0.0, 1.0))[..., None]
    _draw_aa_polygon(canvas, top_quad, lid_rgb, lighting=top_grad)

    # 正面（受光 100% 带微弱上亮下沉梯度）
    front_light = 0.97 + 0.05 * (1.0 - (yy - 280.0) / 700.0)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        front_quad,
        lighting_map=np.clip(front_light, 0.94, 1.03),
        specular_strength=0.04,
    )

    # 右侧面（阴影受光 78%）：优先使用用户侧面板，否则自动生成协调品牌侧面板
    side_img = side_artwork_rgb if side_artwork_rgb is not None else _build_auto_side_panel(theme, title)
    side_light = 0.78 - 0.04 * np.clip((xx - 938.0) / 260.0, 0.0, 1.0)
    canvas = _warp_plane_onto_canvas(
        canvas,
        side_img,
        side_quad,
        lighting_map=side_light,
        specular_strength=0.02,
    )

    # 克制的半透明微光折角过渡（opacity <= 0.16），彻底移除生硬亮白描边
    edge_tint = (
        min(250.0, lid_rgb[0] + 42.0),
        min(250.0, lid_rgb[1] + 42.0),
        min(250.0, lid_rgb[2] + 42.0),
    )
    _blend_aa_line(canvas, p_ftl, p_ftr, edge_tint, thickness=1, alpha=0.14)
    _blend_aa_line(canvas, p_ftr, p_rtr, edge_tint, thickness=1, alpha=0.12)
    _blend_aa_line(canvas, p_ftr, p_fbr, edge_tint, thickness=1, alpha=0.13)
    return canvas, front_quad


def _render_tote_studio(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 5：柔和展台背景 + 原色棉麻托特包（经纬斜纹肌理 + 垂坠布褶 + Box-X 提手走线 + 真乘性透墨织物融合与 remap 布褶位移）。"""
    import cv2
    import numpy as np

    w, h = 1500, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.80, warm_shift=0.007, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 构造自然柔和的棉麻托特包轮廓（平滑曲线侧边 + 圆润底角折边）
    bag_pts: list[tuple[float, float]] = []
    # 顶口略微自然垂弧
    for i in range(15):
        t = i / 14.0
        bx = 456.0 + 588.0 * t
        by = 424.0 + 4.5 * math.sin(math.pi * t)
        bag_pts.append((bx, by))
    # 右侧自然微鼓收底
    for i in range(1, 15):
        t = i / 14.0
        bx = 1044.0 + 18.0 * math.sin(math.pi * t) - 10.0 * (t ** 2)
        by = 424.0 + 588.0 * t
        bag_pts.append((bx, by))
    # 右下圆润底角折边
    for i in range(1, 9):
        ang = -0.05 + (math.pi * 0.52) * (i / 8.0)
        bag_pts.append((996.0 + 38.0 * math.cos(ang), 1012.0 + 40.0 * math.sin(ang)))
    # 底部微弧
    for i in range(1, 13):
        t = i / 12.0
        bx = 996.0 - 492.0 * t
        by = 1052.0 + 3.0 * math.sin(math.pi * t)
        bag_pts.append((bx, by))
    # 左下圆润底角折边
    for i in range(1, 9):
        ang = math.pi * 0.50 + (math.pi * 0.52) * (i / 8.0)
        bag_pts.append((504.0 + 38.0 * math.cos(ang), 1012.0 + 40.0 * math.sin(ang)))
    # 左侧自然微鼓向上
    for i in range(1, 14):
        t = i / 14.0
        u = 1.0 - t
        bx = 456.0 - 18.0 * math.sin(math.pi * u) + 10.0 * (u ** 2)
        by = 1012.0 - 588.0 * t
        bag_pts.append((bx, by))

    # 展台背景柔和投射影与底部接地影
    shadow_bg = [(p[0] + 24.0, p[1] + 20.0) for p in bag_pts]
    _draw_soft_shadow(canvas, shadow_bg, opacity=0.20, blur_sigma=28.0)
    _draw_soft_ellipse_shadow(canvas, (754.0, 1060.0), (288.0, 24.0), 0.0, opacity=0.34, blur_sigma=14.0)

    # 前后双层立体棉织带提手
    def _draw_handle(cx_offset: float, height_top: float, color: tuple[float, float, float], thickness: int) -> None:
        pts: list[tuple[int, int]] = []
        for idx in range(49):
            t = idx / 48.0
            ang = math.pi * (1.0 - t)
            hx = 750.0 + cx_offset + math.cos(ang) * 144.0
            hy = 438.0 - math.sin(ang) * (438.0 - height_top)
            pts.append((int(round(hx)), int(round(hy))))
        arr = np.array(pts, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(canvas, [arr], False, color, thickness, cv2.LINE_AA)

    _draw_handle(12.0, 136.0, (192.0, 182.0, 165.0), 26)
    _draw_handle(0.0, 122.0, (224.0, 215.0, 198.0), 30)
    _draw_handle(0.0, 122.0, (236.0, 228.0, 212.0), 14)

    # 程序化原色棉麻斜纹肌理（经纬交织 + 轻微棉结 + 柔和垂直垂坠布褶明暗图 fold_shade）
    xn_bag = (xx - 438.0) / 624.0
    yn_bag = (yy - 424.0) / 630.0
    rng = np.random.default_rng(5139)
    slub_x = cv2.GaussianBlur(rng.normal(0.0, 1.0, (1, w)).astype(np.float32), (1, 1), 0)
    slub_y = cv2.GaussianBlur(rng.normal(0.0, 1.0, (h, 1)).astype(np.float32), (1, 1), 0)
    twill = 0.014 * np.sin((xx + yy) * 1.15)
    weave = (
        1.0
        + 0.024 * np.sin(xx * 1.55)
        + 0.020 * np.sin(yy * 1.70)
        + twill
        + 0.008 * slub_x
        + 0.007 * slub_y
    )
    fold_wave = np.sin(xn_bag * math.pi * 3.2 + 0.35) * (0.35 + 0.65 * np.clip(yn_bag, 0.0, 1.0))
    fold_shade = (
        1.0
        - 0.055 * fold_wave
        - 0.048 * np.exp(-((xn_bag - 0.10) / 0.10) ** 2)
        - 0.068 * np.exp(-((xn_bag - 0.91) / 0.11) ** 2)
        + 0.036 * np.exp(-((xn_bag - 0.44) / 0.22) ** 2)
        - 0.055 * np.clip(yn_bag, 0.0, 1.0) ** 2
    )
    fabric_light = np.clip(weave * fold_shade, 0.78, 1.08)[..., None]
    _draw_aa_polygon(canvas, bag_pts, (234.0, 226.0, 211.0), lighting=fabric_light)

    # 袋口折边暗影、双道车缝线与左右提手 Box-X 加固走线片
    _blend_aa_line(canvas, (458.0, 458.0), (1042.0, 458.0), (194.0, 184.0, 168.0), thickness=2, alpha=0.65)
    for sx in range(466, 1036, 15):
        _blend_aa_line(canvas, (float(sx), 453.0), (float(sx + 8), 453.0), (168.0, 158.0, 142.0), thickness=1, alpha=0.80)
        _blend_aa_line(canvas, (float(sx + 3), 462.0), (float(sx + 11), 462.0), (176.0, 166.0, 150.0), thickness=1, alpha=0.65)

    for patch_cx in (606.0, 894.0):
        px0, py0, px1, py1 = patch_cx - 17.0, 428.0, patch_cx + 17.0, 476.0
        patch_poly = [(px0, py0), (px1, py0), (px1, py1), (px0, py1)]
        _draw_aa_polygon(canvas, patch_poly, (226.0, 217.0, 201.0), lighting=fabric_light)
        # Box-X 车缝框与 X 交叉加固线
        ix0, iy0, ix1, iy1 = px0 + 4.0, py0 + 5.0, px1 - 4.0, py1 - 5.0
        stitch_c = (158.0, 148.0, 132.0)
        for a, b in (
            ((ix0, iy0), (ix1, iy0)),
            ((ix1, iy0), (ix1, iy1)),
            ((ix1, iy1), (ix0, iy1)),
            ((ix0, iy1), (ix0, iy0)),
            ((ix0, iy0), (ix1, iy1)),
            ((ix1, iy0), (ix0, iy1)),
        ):
            _blend_aa_line(canvas, a, b, stitch_c, thickness=1, alpha=0.72)

    # 印刷区占比约包身宽度 66%、居中偏上留足包口缝线与包底褶角留白
    art_quad = [(552.0, 536.0), (948.0, 538.0), (942.0, 916.0), (558.0, 914.0)]
    target_aspect = _quad_aspect(art_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]
    src_pts = np.array([[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]], dtype=np.float32)
    dst_pts = np.array(art_quad, dtype=np.float32)
    hmat = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped_art = cv2.warpPerspective(
        cropped,
        hmat,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    # 柔和羽化印刷区掩码
    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(mask_hi, [np.round(dst_pts * 2.0).astype(np.int32)], 255)
    art_mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    art_mask = cv2.GaussianBlur(art_mask, (0, 0), sigmaX=3.5, sigmaY=3.5)

    # 轻微 2–4px cv2.remap 布面波纹位移，使图案随垂直布褶自然起伏
    disp_x = (2.8 * fold_wave).astype(np.float32)
    disp_y = (2.2 * np.cos(xn_bag * math.pi * 2.6 + 0.2) * np.clip(yn_bag, 0.0, 1.0)).astype(np.float32)
    map_x = np.clip(xx + disp_x, 0.0, float(w - 1))
    map_y = np.clip(yy + disp_y, 0.0, float(h - 1))
    warped_art = cv2.remap(warped_art, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    art_mask = cv2.remap(art_mask, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # 真织物乘性融合（Multiply Blend）：浅白底透墨系数接近 1.0，棉麻原色与经纬肌理 100% 穿透无白块贴纸感
    white_ref = max(float(np.percentile(cropped, 97)), 240.0)
    ink_transmittance = np.clip(warped_art / white_ref, 0.0, 1.0)
    printed_fabric = canvas * (0.12 + 0.88 * ink_transmittance)

    m3 = np.clip(art_mask, 0.0, 1.0)[..., None]
    canvas[:] = np.clip(canvas * (1.0 - m3) + printed_fabric * m3, 0.0, 255.0)
    return canvas, art_quad


def _render_bottle_cylinder(
    artwork_rgb: Any,
    theme: dict[str, Any],
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 6：圆柱曲面陶瓷/磨砂玻璃瓶真实贴标（cv2.remap 柱面投影反映射 + Lambertian 漫反射 + 菲涅尔压暗 + 双棚拍柔光箱高光）。"""
    import cv2
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.73, warm_shift=0.008, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    cx = 800.0
    radius = 178.0
    y_cap_top = 152.0
    y_cap_bot = 272.0
    y_neck_bot = 324.0
    y_shoulder_bot = 442.0
    y_base = 1004.0
    r_cap = 66.0
    r_neck = 61.0
    base_ry = 26.0

    # 双层桌面投影（环境大柔影 + 瓶底接触影）
    _draw_soft_ellipse_shadow(canvas, (852.0, y_base + 18.0), (268.0, 44.0), 0.0, opacity=0.20, blur_sigma=32.0)
    _draw_soft_ellipse_shadow(canvas, (cx + 4.0, y_base + 12.0), (radius + 10.0, 28.0), 0.0, opacity=0.46, blur_sigma=8.0)

    # 构建精致圆柱瓶体轮廓（含瓶底透视椭圆弧与圆润瓶肩弧）
    body_pts: list[tuple[float, float]] = []
    # 右侧瓶颈至瓶肩圆润过渡
    for i in range(25):
        t = i / 24.0
        s = 0.5 - 0.5 * math.cos(math.pi * t)
        rx = r_neck + (radius - r_neck) * (s ** 0.82)
        by = y_neck_bot + (y_shoulder_bot - y_neck_bot) * t
        body_pts.append((cx + rx, by))
    # 右侧直壁到瓶底
    body_pts.append((cx + radius, y_base))
    # 瓶底透视椭圆下半弧（右→左）
    for i in range(1, 33):
        ang = math.pi * (i / 32.0)
        bx = cx + radius * math.cos(ang)
        by = y_base + base_ry * math.sin(ang)
        body_pts.append((bx, by))
    # 左侧直壁到瓶肩再回瓶颈
    for i in range(24, -1, -1):
        t = i / 24.0
        s = 0.5 - 0.5 * math.cos(math.pi * t)
        rx = r_neck + (radius - r_neck) * (s ** 0.82)
        by = y_neck_bot + (y_shoulder_bot - y_neck_bot) * t
        body_pts.append((cx - rx, by))

    # 柱面法向与物理光照场（自适应局部半径，瓶肩与瓶身均保持立体感）
    local_r = np.full((h, w), radius, dtype=np.float32)
    in_shoulder = (yy >= y_neck_bot) & (yy < y_shoulder_bot)
    t_sh = np.clip((yy - y_neck_bot) / max(1.0, y_shoulder_bot - y_neck_bot), 0.0, 1.0)
    s_sh = 0.5 - 0.5 * np.cos(np.pi * t_sh)
    local_r = np.where(in_shoulder, r_neck + (radius - r_neck) * (s_sh ** 0.82), local_r)
    local_r = np.where(yy < y_neck_bot, r_neck, local_r)

    nx = np.clip((xx - cx) / np.maximum(local_r, 1.0), -1.0, 1.0)
    nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx))

    # Lambertian 漫反射（左上方棚拍主光）+ 边缘菲涅尔压暗
    lx, lz = -0.42, 0.9075
    lambert = np.clip(nx * lx + nz * lz, 0.0, 1.0)
    fresnel_dark = 1.0 - 0.25 * ((1.0 - nz) ** 2.1)
    shoulder_lift = np.where(in_shoulder, 0.07 * (1.0 - t_sh), 0.0)
    bottle_diffuse = np.clip((0.50 + 0.56 * lambert + shoulder_lift) * fresnel_dark, 0.30, 1.12)

    # 温润磨砂陶瓷/雾面玻璃瓶体底色（轻微呼应策展主色）
    base_l, base_c, base_h = hex_to_oklch(theme.get("bg", "#F4EFE6"))
    bottle_hex = nudge_away_from_tailwind(oklch_to_hex(min(0.92, max(0.84, base_l)), min(0.018, base_c * 0.65), base_h))
    bottle_rgb = _hex_to_rgb_f32(bottle_hex)
    _draw_aa_polygon(canvas, body_pts, bottle_rgb, lighting=bottle_diffuse[..., None])

    # 瓶颈过渡环（磨砂浅金属/香槟环）
    collar_pts = [
        (cx - r_neck - 4.0, y_cap_bot - 2.0),
        (cx + r_neck + 4.0, y_cap_bot - 2.0),
        (cx + r_neck + 4.0, y_neck_bot + 6.0),
        (cx - r_neck - 4.0, y_neck_bot + 6.0),
    ]
    nx_cap = np.clip((xx - cx) / max(1.0, r_cap), -1.0, 1.0)
    nz_cap = np.sqrt(np.maximum(0.0, 1.0 - nx_cap * nx_cap))
    metal_light = np.clip(
        0.56 + 0.44 * np.clip(nx_cap * lx + nz_cap * lz, 0.0, 1.0) + 0.22 * np.exp(-((nx_cap + 0.44) / 0.14) ** 2),
        0.35,
        1.18,
    )[..., None]
    _draw_aa_polygon(canvas, collar_pts, (192.0, 184.0, 171.0), lighting=metal_light)

    # 磨砂胡桃木/深炭金属圆柱瓶盖（含顶部椭圆透视盖面）
    cap_pts: list[tuple[float, float]] = [
        (cx - r_cap, y_cap_top),
        (cx + r_cap, y_cap_top),
        (cx + r_cap, y_cap_bot),
    ]
    for i in range(1, 17):
        ang = math.pi * (i / 16.0)
        cap_pts.append((cx + r_cap * math.cos(ang), y_cap_bot + 7.5 * math.sin(ang)))
    cap_wood_grain = 1.0 + 0.025 * np.sin(xx * 0.65 + np.sin(yy * 0.04))
    cap_light = np.clip((0.52 + 0.50 * np.clip(nx_cap * lx + nz_cap * lz, 0.0, 1.0)) * cap_wood_grain, 0.32, 1.12)[..., None]
    _draw_aa_polygon(canvas, cap_pts, (62.0, 52.0, 44.0), lighting=cap_light)

    cap_top_pts = [
        (cx + r_cap * math.cos(2.0 * math.pi * i / 36.0), y_cap_top + 11.0 * math.sin(2.0 * math.pi * i / 36.0))
        for i in range(36)
    ]
    _draw_aa_polygon(canvas, cap_top_pts, (86.0, 74.0, 64.0), lighting=1.04)

    # ── 真实圆柱投影反映射贴标（cv2.remap） ──
    y_lbl_top = 488.0
    y_lbl_bot = 928.0
    lbl_h = y_lbl_bot - y_lbl_top
    theta_max = math.radians(76.0)
    arc_drop = 24.0

    # 展开平面标签的物理宽高比 = 弧长 / 标签高
    arc_width = 2.0 * radius * theta_max
    cropped = _cover_crop(artwork_rgb, arc_width / lbl_h)
    ah, aw = cropped.shape[:2]

    # 柱面角 theta = arcsin(clip((x - xc) / R, -1, 1))，边缘产生真实余弦透视压缩
    nx_body = np.clip((xx - cx) / radius, -1.0, 1.0)
    theta = np.arcsin(nx_body)
    cos_t = np.cos(theta)

    # 垂直方向叠加 arc_drop * cos(theta)，使标签横线与文字随柱面自然下弯
    y_curve_top = y_lbl_top + arc_drop * cos_t
    map_x = ((theta / (2.0 * theta_max) + 0.5) * float(aw - 1)).astype(np.float32)
    map_y = (((yy - y_curve_top) / lbl_h) * float(ah - 1)).astype(np.float32)

    warped_label = cv2.remap(
        cropped.astype(np.float32),
        map_x,
        map_y,
        interpolation=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # 零锯齿解析软掩码（水平柱面角范围 + 垂直弯曲上下缘）
    in_cyl = np.abs(xx - cx) <= radius
    aa_theta = 1.6 / radius
    mask_h = np.clip((theta_max - np.abs(theta)) / aa_theta + 0.5, 0.0, 1.0) * in_cyl.astype(np.float32)
    y_curve_bot = y_lbl_bot + arc_drop * cos_t
    mask_top = np.clip((yy - y_curve_top) / 1.6 + 0.5, 0.0, 1.0)
    mask_bot = np.clip((y_curve_bot - yy) / 1.6 + 0.5, 0.0, 1.0)
    label_mask = np.clip(mask_h * mask_top * mask_bot, 0.0, 1.0)

    # 标签同步承接柱面 Lambertian 漫反射与边缘菲涅尔压暗
    lbl_shade = np.clip((0.58 + 0.48 * lambert) * (1.0 - 0.22 * ((1.0 - nz) ** 2.0)), 0.36, 1.06)[..., None]
    shaded_label = np.clip(warped_label * lbl_shade, 0.0, 255.0)
    m3 = label_mask[..., None]
    canvas[:] = canvas * (1.0 - m3) + shaded_label * m3

    # 瓶身 + 标签共用双条纵贯棚拍柔光箱高光（Screen 混合），彻底消除贴纸割裂感
    body_mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(body_mask_hi, [np.round(np.asarray(body_pts, dtype=np.float32) * 2.0).astype(np.int32)], 255)
    body_mask = cv2.resize(body_mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0

    spec_key = 0.42 * np.exp(-((nx + 0.45) / 0.12) ** 2)
    spec_rim = 0.24 * np.exp(-((nx - 0.67) / 0.085) ** 2)
    # 标签区偏哑光纸质，高光略柔和（0.58x）；裸瓶玻璃/陶瓷区高光更通透
    surface_gloss = 1.0 - 0.42 * label_mask
    spec_band = np.clip((spec_key + spec_rim) * surface_gloss * body_mask, 0.0, 0.65)[..., None]
    c_norm = np.clip(canvas / 255.0, 0.0, 1.0)
    canvas[:] = np.clip((1.0 - (1.0 - c_norm) * (1.0 - spec_band)) * 255.0, 0.0, 255.0)

    r_lbl = radius * math.sin(theta_max)
    label_quad = [
        (cx - r_lbl, y_lbl_top),
        (cx + r_lbl, y_lbl_top),
        (cx + r_lbl, y_lbl_bot + arc_drop),
        (cx - r_lbl, y_lbl_bot + arc_drop),
    ]
    return canvas, label_quad


def _smooth_closed_polygon(pts: list[tuple[float, float]], steps: int = 8) -> list[tuple[float, float]]:
    """使用封闭向心 Catmull-Rom 样条平滑轮廓折线，消除衣物与兜帽的 2D 多边形硬角。"""
    n = len(pts)
    if n < 3 or steps <= 1:
        return pts
    out: list[tuple[float, float]] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for s in range(steps):
            t = s / float(steps)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def _render_apparel_hoodie(
    artwork_rgb: Any,
    theme: dict[str, Any],
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 7：重磅纯棉连帽卫衣褶皱置换样机（光滑有机轮廓 + 腋下/垂坠物理褶皱高度场 + 显著 cv2.remap 畸变 + Multiply 织物融合）。"""
    import cv2
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=None, warm_shift=0.009, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    cx = 800.0
    # 构造自然垂坠重磅连帽卫衣控制点并经 Catmull-Rom 曲线平滑，彻底告别折线纸片感
    hoodie_ctrl: list[tuple[float, float]] = [
        (694.0, 214.0), (618.0, 240.0), (506.0, 292.0),
        (426.0, 396.0), (344.0, 566.0), (276.0, 774.0), (256.0, 890.0),
        (356.0, 916.0), (416.0, 764.0), (488.0, 594.0), (536.0, 518.0),
        (524.0, 738.0), (516.0, 964.0), (528.0, 1044.0),
        (660.0, 1056.0), (800.0, 1058.0), (940.0, 1056.0), (1072.0, 1044.0),
        (1084.0, 964.0), (1076.0, 738.0), (1064.0, 518.0),
        (1112.0, 594.0), (1184.0, 764.0), (1244.0, 916.0), (1344.0, 890.0),
        (1324.0, 774.0), (1256.0, 566.0), (1174.0, 396.0), (1094.0, 292.0),
        (982.0, 240.0), (906.0, 214.0),
    ]
    hoodie_pts = _smooth_closed_polygon(hoodie_ctrl, steps=6)

    hood_outer_pts = _smooth_closed_polygon([
        (686.0, 216.0), (664.0, 154.0), (718.0, 104.0), (800.0, 92.0),
        (882.0, 104.0), (936.0, 154.0), (914.0, 216.0),
        (868.0, 292.0), (800.0, 310.0), (732.0, 292.0),
    ], steps=8)
    hood_inner_pts = _smooth_closed_polygon([
        (716.0, 206.0), (730.0, 152.0), (800.0, 136.0), (870.0, 152.0),
        (884.0, 206.0), (850.0, 274.0), (800.0, 290.0), (750.0, 274.0),
    ], steps=8)

    # 双层平铺柔和落地投影
    shadow_far = [(p[0] + 18.0, p[1] + 24.0) for p in hoodie_pts]
    shadow_near = [(p[0] + 6.0, p[1] + 10.0) for p in hoodie_pts]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.22, blur_sigma=28.0)
    _draw_soft_shadow(canvas, shadow_near, opacity=0.32, blur_sigma=10.0)

    # 程序化生成物理垂坠褶皱高度场 H(x, y)：强化躯干大垂褶 + 左右腋下斜向拉力褶 + 袖管折痕
    xn = (xx - 516.0) / 568.0
    yn = (yy - 240.0) / 810.0
    # 躯干主垂坠波浪（非对称频率更像真实布料垂落）
    fold_drape = (
        0.58 * np.sin(xn * math.pi * 3.8 + 0.72 * yn + 0.35)
        + 0.36 * np.sin(xn * math.pi * 6.4 - 0.55 * yn + 1.15)
    ) * (0.48 + 0.52 * np.clip(yn, 0.0, 1.0))
    # 左/右腋下向胸中延伸的斜向自然拉力褶
    ax_l = np.exp(-((xn - 0.14) ** 2 / 0.065 + (yn - 0.38) ** 2 / 0.075))
    ax_r = np.exp(-((xn - 0.86) ** 2 / 0.065 + (yn - 0.38) ** 2 / 0.075))
    fold_diag_l = np.sin((xn * 4.2 - yn * 3.4) * math.pi) * (0.35 + 0.85 * ax_l) * np.exp(-((xn - 0.25) / 0.36) ** 2)
    fold_diag_r = np.sin(((1.0 - xn) * 4.2 - yn * 3.4) * math.pi) * (0.35 + 0.85 * ax_r) * np.exp(-((xn - 0.75) / 0.36) ** 2)
    # 胸中柔和斜向大起伏（让印花清晰随褶皱弯曲）
    chest_wave = 0.48 * np.sin((xn * 2.7 + yn * 1.45) * math.pi + 0.4) * np.exp(-((yn - 0.42) / 0.36) ** 2)
    # 局域自然肘弯单折（仅集中于左右肘弯，消除全袖等距斑马正弦纹）+ 袖筒自然圆润压暗
    elbow_l = np.exp(-(((xx - 372.0) / 86.0) ** 2 + ((yy - 635.0) / 56.0) ** 2))
    elbow_r = np.exp(-(((xx - 1228.0) / 86.0) ** 2 + ((yy - 635.0) / 56.0) ** 2))
    sleeve_fold = (
        0.26 * np.sin((yy - 635.0) * 0.042 + 0.4) * elbow_l
        + 0.26 * np.sin((yy - 640.0) * 0.039 - 0.3) * elbow_r
    ).astype(np.float32)

    height_field = (0.55 * fold_drape + 0.38 * fold_diag_l + 0.38 * fold_diag_r + chest_wave + sleeve_fold).astype(np.float32)
    height_field = cv2.GaussianBlur(height_field, (0, 0), sigmaX=7.0, sigmaY=7.0)
    # 归一化高度场使波峰波谷幅度稳定
    hf_std = max(0.25, float(np.std(height_field[260:1020, 520:1080])))
    height_field = (height_field / hf_std * 0.65).astype(np.float32)

    dh_dy, dh_dx = np.gradient(height_field)

    # 重磅纯棉经纬粗织纹理 + 强烈立体感棚拍侧光（亮脊 + 暗谷 + 躯干圆润体积压暗）
    rng = np.random.default_rng(5220)
    cotton_slub = rng.normal(0.0, 0.014, (h, w)).astype(np.float32)
    weave = 1.0 + 0.020 * np.sin(xx * 1.85) + 0.018 * np.sin(yy * 1.95) + cotton_slub
    torso_round = 0.13 * np.clip(((xn - 0.5) / 0.52) ** 2, 0.0, 1.4)
    collar_ao = 0.15 * np.exp(-(((xx - cx) / 145.0) ** 2 + ((yy - 308.0) / 58.0) ** 2))
    axilla_ao = 0.14 * (ax_l + ax_r)
    fold_shading = np.clip(
        0.96
        - 4.6 * dh_dx
        - 2.4 * dh_dy
        + 0.075 * height_field
        - torso_round
        - collar_ao
        - axilla_ao,
        0.64,
        1.11,
    )
    hoodie_light = np.clip(weave * fold_shading, 0.62, 1.12)[..., None]

    # 重磅燕麦本白棉卫衣底色
    cotton_base = (229.0, 224.0, 215.0)
    _draw_aa_polygon(canvas, hoodie_pts, cotton_base, lighting=hoodie_light)

    # 兜帽落胸柔影 + 立体双层兜帽外廓 + 深凹渐变内衬与后领贴边车线
    _draw_soft_shadow(canvas, [(p[0] + 6.0, p[1] + 18.0) for p in hood_outer_pts], opacity=0.22, blur_sigma=16.0)
    hood_fold = 0.94 + 0.09 * np.sin((xx - cx) * 0.042 + 0.4) - 0.12 * np.clip(((xx - cx) / 135.0) ** 2, 0.0, 1.2)
    hood_light = np.clip(hood_fold * weave, 0.70, 1.09)[..., None]
    _draw_aa_polygon(canvas, hood_outer_pts, (220.0, 214.0, 204.0), lighting=hood_light)

    # 兜帽深凹内腔：顶暗底柔 + 左右侧壁环绕阴影，彻底告别平涂八边形
    in_rx = (xx - cx) / 84.0
    in_ry = (yy - 222.0) / 82.0
    cavity_ao = np.clip(
        0.54
        + 0.28 * np.clip((yy - 140.0) / 150.0, 0.0, 1.0)
        - 0.16 * np.clip(in_rx * in_rx, 0.0, 1.2)
        + 0.05 * np.sin((xx - cx) * 0.08),
        0.38,
        0.84,
    )
    _draw_aa_polygon(canvas, hood_inner_pts, (172.0, 166.0, 157.0), lighting=(cavity_ao * weave)[..., None])
    # 兜帽帽口内侧暗边与后领车线弧（单次 cv2.polylines 极速抗锯齿渲染）
    hood_line_mask = np.zeros((h, w), dtype=np.float32)
    cv2.polylines(
        hood_line_mask,
        [np.round(np.asarray(hood_inner_pts, dtype=np.float32)).astype(np.int32).reshape((-1, 1, 2))],
        True,
        0.45,
        2,
        cv2.LINE_AA,
    )
    collar_stitch = [
        (cx - 56.0 + 112.0 * (k / 24.0), 258.0 + 14.0 * math.sin(math.pi * k / 24.0))
        for k in range(25)
    ]
    for k in range(0, len(collar_stitch) - 1, 2):
        p0 = (int(round(collar_stitch[k][0])), int(round(collar_stitch[k][1])))
        p1 = (int(round(collar_stitch[k + 1][0])), int(round(collar_stitch[k + 1][1])))
        cv2.line(hood_line_mask, p0, p1, 0.55, 1, cv2.LINE_AA)
    hlm = np.clip(hood_line_mask, 0.0, 1.0)[..., None]
    canvas[:] = canvas * (1.0 - hlm) + np.array([115.0, 109.0, 101.0], dtype=np.float32) * hlm

    # 领口金属气眼与带投射阴影的自然微弯棉质抽绳
    for side in (-1.0, 1.0):
        ex = cx + side * 34.0
        ey = 296.0
        cv2.circle(canvas, (int(ex), int(ey)), 5, (132.0, 126.0, 118.0), -1, cv2.LINE_AA)
        cv2.circle(canvas, (int(ex), int(ey)), 2, (82.0, 76.0, 70.0), -1, cv2.LINE_AA)
        cord_pts: list[tuple[int, int]] = []
        cord_sh_pts: list[tuple[int, int]] = []
        for idx in range(29):
            t = idx / 28.0
            px = ex + side * (8.5 * math.sin(t * math.pi * 1.15) + 5.5 * t)
            py = ey + 124.0 * t
            cord_pts.append((int(round(px)), int(round(py))))
            cord_sh_pts.append((int(round(px + 5.0)), int(round(py + 6.0))))
        # 先画抽绳在胸前的柔和阴影层
        sh_layer = np.zeros((h, w), dtype=np.float32)
        cv2.polylines(sh_layer, [np.array(cord_sh_pts, dtype=np.int32).reshape((-1, 1, 2))], False, 1.0, 7, cv2.LINE_AA)
        sh_layer = cv2.GaussianBlur(sh_layer, (0, 0), sigmaX=4.0, sigmaY=4.0) * 0.24
        canvas[:] = canvas * (1.0 - sh_layer[..., None])

        arr_c = np.array(cord_pts, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(canvas, [arr_c], False, (172.0, 166.0, 156.0), 6, cv2.LINE_AA)
        cv2.polylines(canvas, [arr_c], False, (238.0, 234.0, 226.0), 3, cv2.LINE_AA)
        ax, ay = cord_pts[-1]
        cv2.line(canvas, (ax, ay), (ax + int(side * 1), ay + 15), (138.0, 132.0, 124.0), 5, cv2.LINE_AA)
        cv2.line(canvas, (ax - 1, ay + 1), (ax, ay + 14), (206.0, 200.0, 192.0), 1, cv2.LINE_AA)

    # 罗纹下摆与左右罗纹袖口立体竖棱纹理
    rib_pattern = (0.94 + 0.065 * np.sin(xx * 1.05))[..., None]
    hem_pts = [(520.0, 976.0), (1080.0, 976.0), (1072.0, 1044.0), (800.0, 1058.0), (528.0, 1044.0)]
    _draw_aa_polygon(canvas, hem_pts, (220.0, 215.0, 206.0), lighting=hoodie_light * rib_pattern)
    _blend_aa_line(canvas, (522.0, 976.0), (1078.0, 976.0), (148.0, 142.0, 132.0), thickness=2, alpha=0.65)
    _blend_aa_line(canvas, (522.0, 980.0), (1078.0, 980.0), (244.0, 240.0, 232.0), thickness=1, alpha=0.45)

    for cuff_pts in (
        [(266.0, 838.0), (376.0, 864.0), (356.0, 916.0), (256.0, 890.0)],
        [(1224.0, 864.0), (1334.0, 838.0), (1344.0, 890.0), (1244.0, 916.0)],
    ):
        _draw_aa_polygon(canvas, cuff_pts, (220.0, 215.0, 206.0), lighting=hoodie_light * rib_pattern)
        _blend_aa_line(canvas, cuff_pts[0], cuff_pts[1], (148.0, 142.0, 132.0), thickness=2, alpha=0.60)

    # 立体袋鼠兜：柔和外投射影 + 微凸鼓胀光照 + 袋口斜切暗谷 + 双针车线
    pocket_ctrl = [
        (648.0, 772.0), (800.0, 768.0), (952.0, 772.0),
        (1008.0, 886.0), (992.0, 974.0), (800.0, 978.0), (608.0, 974.0), (592.0, 886.0),
    ]
    pocket_pts = _smooth_closed_polygon(pocket_ctrl, steps=5)
    _draw_soft_shadow(canvas, [(p[0] + 3.0, p[1] + 7.0) for p in pocket_pts], opacity=0.20, blur_sigma=9.0)
    pocket_puff = np.clip(1.03 - 0.08 * (((xx - cx) / 210.0) ** 2 + ((yy - 875.0) / 120.0) ** 2), 0.90, 1.05)[..., None]
    _draw_aa_polygon(canvas, pocket_pts, (225.0, 220.0, 211.0), lighting=hoodie_light * pocket_puff)
    # 两侧斜切袋口柔化暗谷阴影（带高斯柔边立体折入感）
    slit_mask = np.zeros((h, w), dtype=np.float32)
    cv2.line(slit_mask, (648, 774), (594, 886), 1.0, 9, cv2.LINE_AA)
    cv2.line(slit_mask, (952, 774), (1006, 886), 1.0, 9, cv2.LINE_AA)
    slit_sh = cv2.GaussianBlur(slit_mask, (0, 0), sigmaX=4.5, sigmaY=4.5) * 0.28
    canvas[:] = canvas * (1.0 - slit_sh[..., None])
    _blend_aa_line(canvas, (648.0, 774.0), (594.0, 886.0), (112.0, 106.0, 98.0), thickness=3, alpha=0.62)
    _blend_aa_line(canvas, (952.0, 774.0), (1006.0, 886.0), (112.0, 106.0, 98.0), thickness=3, alpha=0.62)
    # 袋鼠兜双针暗车缝虚线（单次掩码合成，毫秒级极速）
    pkt_line_mask = np.zeros((h, w), dtype=np.float32)
    for idx in range(0, len(pocket_pts), 2):
        p0 = (int(round(pocket_pts[idx][0])), int(round(pocket_pts[idx][1])))
        p1 = (int(round(pocket_pts[(idx + 1) % len(pocket_pts)][0])), int(round(pocket_pts[(idx + 1) % len(pocket_pts)][1])))
        cv2.line(pkt_line_mask, p0, p1, 0.65, 1, cv2.LINE_AA)
    plm = np.clip(pkt_line_mask, 0.0, 1.0)[..., None]
    canvas[:] = canvas * (1.0 - plm) + np.array([148.0, 142.0, 132.0], dtype=np.float32) * plm

    # ── 胸前印花区显著物理褶皱置换（cv2.remap）+ Multiply 正片叠底 + 亮脊漫反射高光 ──
    chest_quad = [(614.0, 398.0), (986.0, 398.0), (986.0, 738.0), (614.0, 738.0)]
    target_aspect = _quad_aspect(chest_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]

    src_pts = np.array([[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]], dtype=np.float32)
    dst_pts = np.array(chest_quad, dtype=np.float32)
    hmat = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped_art = cv2.warpPerspective(
        cropped,
        hmat,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(mask_hi, [np.round(dst_pts * 2.0).astype(np.int32)], 255)
    art_mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    art_mask = cv2.GaussianBlur(art_mask, (0, 0), sigmaX=2.2, sigmaY=2.2)

    # 利用高度场梯度 + 垂坠低频位移场对胸前印花施加清晰可见的布褶起伏畸变（±14px）
    disp_x = np.clip(dh_dx * 420.0 + height_field * 7.5, -15.0, 15.0).astype(np.float32)
    disp_y = np.clip(dh_dy * 420.0 + height_field * 6.0, -14.0, 14.0).astype(np.float32)
    map_x = np.clip(xx + disp_x, 0.0, float(w - 1))
    map_y = np.clip(yy + disp_y, 0.0, float(h - 1))

    warped_art = cv2.remap(warped_art, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    art_mask = cv2.remap(art_mask, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # Multiply 正片叠底：透出底层棉布经纬肌理与深沉褶皱暗谷，彻底告别白块贴纸感
    white_ref = max(float(np.percentile(cropped, 97)), 240.0)
    ink_transmittance = np.clip(warped_art / white_ref, 0.0, 1.0)
    multiplied = canvas * (0.09 + 0.91 * ink_transmittance)

    # 在褶皱亮脊叠加柔和织物漫反射高光，增强立体起伏
    ridge = np.clip(height_field, 0.0, 1.2)[..., None] * 0.085
    m_norm = np.clip(multiplied / 255.0, 0.0, 1.0)
    printed_hoodie = (1.0 - (1.0 - m_norm) * (1.0 - ridge)) * 255.0

    m3 = np.clip(art_mask, 0.0, 1.0)[..., None]
    canvas[:] = np.clip(canvas * (1.0 - m3) + printed_hoodie * m3, 0.0, 255.0)
    return canvas, chest_quad


def render_mockup(
    artwork_path: Path | str,
    scene: str,
    out_png: Path | str,
    *,
    palette_name: str = "warm-editorial",
    side_artwork_path: Path | str | None = None,
    title: str = "",
    custom_quad: list[tuple[float, float]] | None = None,
    scene_bg: Path | str | None = None,
) -> dict[str, Any]:
    """将平面画稿经透视/曲面/褶皱置换映射与棚拍光照渲染到 7 套内置 3D 样机或自定义底图并导出高清 PNG。"""
    import numpy as np
    from PIL import Image

    artwork_rgb = _load_rgb_image(artwork_path)
    theme = _resolve_studio_palette(palette_name)
    mapping_type = "planar"

    if custom_quad is not None and scene_bg is not None:
        if len(custom_quad) != 4:
            raise ValueError(f"custom_quad 必须包含 4 个顶点坐标，收到 {len(custom_quad)} 个。")
        bg_rgb = _load_rgb_image(scene_bg).astype(np.float32)
        quad = [(float(p[0]), float(p[1])) for p in custom_quad]
        out_f32 = _warp_plane_onto_canvas(
            bg_rgb,
            artwork_rgb,
            quad,
            lighting_map=0.98,
            specular_strength=0.06,
        )
        scene_label = (scene or "custom").strip().lower() or "custom"
    else:
        scene_key = str(scene or "").strip().lower()
        if scene_key not in MOCKUP_SCENES:
            raise ValueError(f"未知样机场景 {scene!r}，可选：{', '.join(MOCKUP_SCENES)}")
        scene_label = scene_key
        if scene_key == "poster-frame":
            out_f32, quad = _render_poster_frame(artwork_rgb, theme)
        elif scene_key == "laptop-desk":
            out_f32, quad = _render_laptop_desk(artwork_rgb, theme)
        elif scene_key == "phone-stand":
            out_f32, quad = _render_phone_stand(artwork_rgb, theme)
        elif scene_key == "packaging-box":
            side_rgb = _load_rgb_image(side_artwork_path) if side_artwork_path is not None else None
            out_f32, quad = _render_packaging_box(artwork_rgb, theme, side_artwork_rgb=side_rgb, title=title)
        elif scene_key == "tote-studio":
            out_f32, quad = _render_tote_studio(artwork_rgb, theme)
            mapping_type = "displacement"
        elif scene_key == "bottle-cylinder":
            out_f32, quad = _render_bottle_cylinder(artwork_rgb, theme)
            mapping_type = "cylindrical"
        else:
            out_f32, quad = _render_apparel_hoodie(artwork_rgb, theme)
            mapping_type = "displacement"

    out_u8 = np.clip(np.round(out_f32), 0, 255).astype(np.uint8)
    target = Path(out_png)
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_u8, mode="RGB").save(target, format="PNG", optimize=True)
    h, w = out_u8.shape[:2]

    return {
        "ok": True,
        "scene": scene_label,
        "output_png": str(target),
        "size": [int(w), int(h)],
        "quad": [[round(float(x), 2), round(float(y), 2)] for x, y in quad],
        "palette": palette_name,
        "mapping_type": mapping_type,
    }


# ── 三、参数化物理毫米包装刀版图引擎 ──────────────────────────────────────────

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


# ── 三·五、4 套零 Tailwind OKLCH 数学无缝平铺矢量品牌底纹引擎 ───────────────────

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


# ── 四、统一 CLI 入口 ───────────────────────────────────────────────────────────

def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="mockup_engine.py",
        description="yf-design 商业 3D 透视样机、纯标准库矢量条形码与物理毫米包装刀版图引擎",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出全部内置样机场景、刀版类型与条形码制式")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_render = sub.add_parser("render", help="将平面画稿渲染至 3D 透视棚拍样机")
    p_render.add_argument("artwork", help="输入画稿 PNG/JPG 路径")
    p_render.add_argument("--scene", required=True, help=f"样机场景：{', '.join(MOCKUP_SCENES)}")
    p_render.add_argument("--out", required=True, help="输出 PNG 路径")
    p_render.add_argument("--palette", default="warm-editorial", help="棚拍环境色板名")
    p_render.add_argument("--side-artwork", default=None, help="packaging-box 可选右侧面画稿路径")
    p_render.add_argument("--title", default="", help="packaging-box 自动侧面板标题")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_bc = sub.add_parser("barcode", help="生成纯标准库矢量条形码 SVG")
    p_bc.add_argument("data", help="待编码数据（EAN-13 为 12/13 位数字；Code 128B 为 1–48 位可见 ASCII）")
    p_bc.add_argument("--symbology", default="ean13", choices=BARCODE_SYMBOLOGIES, help="条形码制式")
    p_bc.add_argument("--out", required=True, help="输出 SVG 路径")
    p_bc.add_argument("--fg", default="#16181A", help="前景色十六进制")
    p_bc.add_argument("--bg", default="#FFFFFF", help="背景色十六进制")
    p_bc.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_die = sub.add_parser("dieline", help="生成 1:1 物理毫米包装刀版图 SVG/PDF")
    p_die.add_argument("--type", dest="dieline_type", required=True, choices=DIELINE_TYPES, help="刀版类型")
    p_die.add_argument("--out-dir", required=True, help="输出目录")
    p_die.add_argument("--brand", default="青瓷工坊", help="品牌名称")
    p_die.add_argument("--subtitle", default="CELADON STUDIO", help="品牌英文副标")
    p_die.add_argument("--product-name", default="青釉冷杉香薰礼盒", help="产品名称")
    p_die.add_argument("--net-content", default="150 mL · 5.07 fl. oz.", help="净含量/规格")
    p_die.add_argument("--barcode", default="690123456789", help="EAN-13 条码数据（12 或 13 位）")
    p_die.add_argument("--palette", default="celadon-craft", help="品牌色板名")
    p_die.add_argument("--style", default="golden-spiral", help="徽标样式")
    p_die.add_argument("--width-mm", type=float, default=None, help="宽度（毫米）")
    p_die.add_argument("--depth-mm", type=float, default=None, help="厚度/深度（毫米）")
    p_die.add_argument("--height-mm", type=float, default=None, help="高度（毫米）")
    p_die.add_argument("--bleed-mm", type=float, default=3.0, help="外出血（毫米）")
    p_die.add_argument("--no-pdf", action="store_true", help="仅导出 SVG，不导出 PDF")
    p_die.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_pat = sub.add_parser("pattern", help="生成数学无缝平铺矢量品牌底纹（SVG + 单块 PNG + 2×2 验证图）")
    p_pat.add_argument("style", choices=PATTERN_STYLES, help=f"无缝底纹样式：{', '.join(PATTERN_STYLES)}")
    p_pat.add_argument("--out-dir", required=True, help="输出目录")
    p_pat.add_argument("--palette", default="celadon-craft", help="OKLCH 策展色板名")
    p_pat.add_argument("--tile-size", type=int, default=512, help="单块平铺单元像素尺寸（默认 512）")
    p_pat.add_argument("--density", type=float, default=1.0, help="图案密度系数（0.3–3.0，默认 1.0）")
    p_pat.add_argument("--seed", type=int, default=42, help="确定性随机种子（默认 42）")
    p_pat.add_argument("--dark", action="store_true", help="启用深色模式底纹配色")
    p_pat.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    args = parser.parse_args(argv)

    if args.cmd == "list":
        payload = {
            "ok": True,
            "mockup_scenes": list(MOCKUP_SCENES),
            "dieline_types": list(DIELINE_TYPES),
            "barcode_symbologies": list(BARCODE_SYMBOLOGIES),
            "pattern_styles": list(PATTERN_STYLES),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("Mockup scenes:", ", ".join(MOCKUP_SCENES))
            print("Dieline types:", ", ".join(DIELINE_TYPES))
            print("Barcode symbologies:", ", ".join(BARCODE_SYMBOLOGIES))
            print("Pattern styles:", ", ".join(PATTERN_STYLES))
        return 0

    if args.cmd == "barcode":
        res = generate_barcode_svg(
            args.data,
            symbology=args.symbology,
            out_svg=args.out,
            fg_hex=args.fg,
            bg_hex=args.bg,
        )
        if args.json:
            out_payload = {k: v for k, v in res.items() if k != "svg"}
            print(json.dumps(out_payload, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] {res['symbology'].upper()} {res['encoded_data']} -> {res['svg_path']}")
        return 0

    if args.cmd == "render":
        res = render_mockup(
            args.artwork,
            args.scene,
            args.out,
            palette_name=args.palette,
            side_artwork_path=args.side_artwork,
            title=args.title,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] Mockup ({res['scene']}) {res['size'][0]}x{res['size'][1]} -> {res['output_png']}")
        return 0

    if args.cmd == "dieline":
        res = build_packaging_dieline(
            args.dieline_type,
            args.out_dir,
            brand=args.brand,
            subtitle=args.subtitle,
            product_name=args.product_name,
            net_content=args.net_content,
            barcode_data=args.barcode,
            palette_name=args.palette,
            style=args.style,
            width_mm=args.width_mm,
            depth_mm=args.depth_mm,
            height_mm=args.height_mm,
            bleed_mm=args.bleed_mm,
            export_pdf=not args.no_pdf,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] Dieline ({res['dieline_type']}) {res['sheet_mm']}mm -> {res['svg']}")
        return 0

    if args.cmd == "pattern":
        res = generate_seamless_pattern(
            args.style,
            args.out_dir,
            palette_name=args.palette,
            tile_size=args.tile_size,
            density=args.density,
            seed=args.seed,
            dark_mode=bool(args.dark),
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[OK] Pattern ({res['style']}) {res['tile_size']}px seam={res['seam_error_mean']:.3f} -> {res['files']['svg']}"
            )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
