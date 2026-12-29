"""纯标准库 ISO/IEC 15420 (EAN-13) 与 ISO/IEC 15417 (Code 128B) 矢量条形码编码器。"""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

# ── 公开常量与字体栈 ────────────────────────────────────────────────────────────

BARCODE_SYMBOLOGIES: tuple[str, ...] = ("ean13", "code128")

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
