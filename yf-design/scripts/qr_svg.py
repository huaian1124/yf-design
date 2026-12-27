"""零第三方依赖 ISO/IEC 18004 标准 QR Code 编码与矢量 SVG 生成引擎（支持 Version 1–10、EC L/M/Q/H、中心品牌嵌标与 OKLCH 对比度保护）。"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import (
    _parse_hex,
    build_poster_palette,
    check_wcag_contrast,
    relative_luminance,
    resolve_theme,
)

# ISO/IEC 18004 Version 1–10 (L, M, Q, H) 容量与 Group 1 + Group 2 块划分表:
# (version, ec_level) -> (total_data_codewords, ec_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw)
_VERSION_SPECS: dict[tuple[int, str], tuple[int, int, int, int, int, int]] = {
    (1, "L"): (19, 7, 1, 19, 0, 0),
    (1, "M"): (16, 10, 1, 16, 0, 0),
    (1, "Q"): (13, 13, 1, 13, 0, 0),
    (1, "H"): (9, 17, 1, 9, 0, 0),
    (2, "L"): (34, 10, 1, 34, 0, 0),
    (2, "M"): (28, 16, 1, 28, 0, 0),
    (2, "Q"): (22, 22, 1, 22, 0, 0),
    (2, "H"): (16, 28, 1, 16, 0, 0),
    (3, "L"): (55, 15, 1, 55, 0, 0),
    (3, "M"): (44, 26, 1, 44, 0, 0),
    (3, "Q"): (34, 18, 2, 17, 0, 0),
    (3, "H"): (26, 22, 2, 13, 0, 0),
    (4, "L"): (80, 20, 1, 80, 0, 0),
    (4, "M"): (64, 18, 2, 32, 0, 0),
    (4, "Q"): (48, 26, 2, 24, 0, 0),
    (4, "H"): (36, 16, 4, 9, 0, 0),
    (5, "L"): (108, 26, 1, 108, 0, 0),
    (5, "M"): (86, 24, 2, 43, 0, 0),
    (5, "Q"): (62, 18, 2, 15, 2, 16),
    (5, "H"): (46, 22, 2, 11, 2, 12),
    (6, "L"): (136, 18, 2, 68, 0, 0),
    (6, "M"): (108, 16, 4, 27, 0, 0),
    (6, "Q"): (76, 24, 4, 19, 0, 0),
    (6, "H"): (60, 28, 4, 15, 0, 0),
    (7, "L"): (156, 20, 2, 78, 0, 0),
    (7, "M"): (124, 18, 4, 31, 0, 0),
    (7, "Q"): (88, 18, 2, 14, 4, 15),
    (7, "H"): (66, 26, 4, 13, 1, 14),
    (8, "L"): (194, 24, 2, 97, 0, 0),
    (8, "M"): (154, 22, 2, 38, 2, 39),
    (8, "Q"): (110, 22, 4, 18, 2, 19),
    (8, "H"): (86, 26, 4, 14, 2, 15),
    (9, "L"): (232, 30, 2, 116, 0, 0),
    (9, "M"): (182, 22, 3, 36, 2, 37),
    (9, "Q"): (132, 20, 4, 16, 4, 17),
    (9, "H"): (100, 24, 4, 12, 4, 13),
    (10, "L"): (274, 18, 2, 68, 2, 69),
    (10, "M"): (216, 26, 4, 43, 1, 44),
    (10, "Q"): (154, 24, 6, 19, 2, 20),
    (10, "H"): (122, 28, 6, 15, 2, 16),
}

_ALIGNMENT_CENTERS: dict[int, tuple[int, ...]] = {
    1: (),
    2: (6, 18),
    3: (6, 22),
    4: (6, 26),
    5: (6, 30),
    6: (6, 34),
    7: (6, 22, 38),
    8: (6, 24, 42),
    9: (6, 26, 46),
    10: (6, 28, 50),
}

_EC_FORMAT_BITS: dict[str, int] = {
    "L": 0b01,
    "M": 0b00,
    "Q": 0b11,
    "H": 0b10,
}

# GF(256) 指数/对数表（本原多项式 x^8 + x^4 + x^3 + x^2 + 1 = 0x11D）
_GF_EXP: list[int] = [0] * 512
_GF_LOG: list[int] = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]

_RS_GEN_CACHE: dict[int, list[int]] = {}


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _rs_generator_poly(ec_len: int) -> list[int]:
    if ec_len in _RS_GEN_CACHE:
        return _RS_GEN_CACHE[ec_len]
    poly = [1]
    for i in range(ec_len):
        factor = _GF_EXP[i]
        nxt = [0] * (len(poly) + 1)
        for j, coef in enumerate(poly):
            nxt[j] ^= coef
            nxt[j + 1] ^= _gf_mul(coef, factor)
        poly = nxt
    _RS_GEN_CACHE[ec_len] = poly
    return poly


def _rs_encode(data_block: list[int], ec_len: int) -> list[int]:
    gen = _rs_generator_poly(ec_len)
    rem = [0] * ec_len
    for byte in data_block:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for j in range(ec_len):
                rem[j] ^= _gf_mul(gen[j + 1], factor)
    return rem


def _append_bits(bits: list[int], value: int, width: int) -> None:
    for shift in range(width - 1, -1, -1):
        bits.append((value >> shift) & 1)


def _max_byte_capacity(version: int, ec_level: str) -> int:
    total_data = _VERSION_SPECS[(version, ec_level)][0]
    # Byte mode: V1–V9 为 4+8=12 bits (上限 total_data - 2)；V10 为 4+16=20 bits (上限 total_data - 3)
    return total_data - (2 if version <= 9 else 3)


def _encode_codewords(raw: bytes, version: int, ec_level: str) -> list[int]:
    total_data, ec_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw = _VERSION_SPECS[(version, ec_level)]
    bits: list[int] = []
    # Byte mode (0100) + 字符计数位宽（V1–V9: 8-bit; V10: 16-bit）
    count_bits = 8 if version <= 9 else 16
    _append_bits(bits, 0b0100, 4)
    _append_bits(bits, len(raw), count_bits)
    for b in raw:
        _append_bits(bits, b, 8)

    cap_bits = total_data * 8
    term_len = min(4, cap_bits - len(bits))
    bits.extend([0] * term_len)
    if len(bits) % 8 != 0:
        bits.extend([0] * (8 - (len(bits) % 8)))

    data_cw: list[int] = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i : i + 8]:
            val = (val << 1) | b
        data_cw.append(val)

    pad_bytes = (0xEC, 0x11)
    pad_idx = 0
    while len(data_cw) < total_data:
        data_cw.append(pad_bytes[pad_idx & 1])
        pad_idx += 1

    # 按 Group 1 + Group 2 顺序切分为数据块并计算各自 RS 纠错码字
    data_blocks: list[list[int]] = []
    offset = 0
    for _ in range(g1_blocks):
        data_blocks.append(data_cw[offset : offset + g1_data_cw])
        offset += g1_data_cw
    for _ in range(g2_blocks):
        data_blocks.append(data_cw[offset : offset + g2_data_cw])
        offset += g2_data_cw
    ec_blocks = [_rs_encode(blk, ec_per_block) for blk in data_blocks]

    # 交错输出数据码字（兼容不等长块） + 交错输出 EC 码字
    max_data_len = max(len(blk) for blk in data_blocks)
    interleaved: list[int] = []
    for i in range(max_data_len):
        for blk in data_blocks:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_per_block):
        for ec in ec_blocks:
            interleaved.append(ec[i])
    return interleaved


def _version_info_bits(version: int) -> int:
    """计算 ISO/IEC 18004 18-bit BCH(18,6) Version Information（生成多项式 0x1F25，仅 version >= 7）。"""
    if version < 7:
        return 0
    rem = version << 12
    for i in range(17, 11, -1):
        if (rem >> i) & 1:
            rem ^= 0x1F25 << (i - 12)
    return (version << 12) | rem


def _format_bits(ec_level: str, mask_id: int) -> int:
    data5 = (_EC_FORMAT_BITS[ec_level] << 3) | mask_id
    rem = data5 << 10
    for i in range(14, 9, -1):
        if (rem >> i) & 1:
            rem ^= 0x537 << (i - 10)
    return ((data5 << 10) | rem) ^ 0x5412


def _write_format_info(matrix: list[list[bool]], ec_level: str, mask_id: int) -> None:
    n = len(matrix)
    fmt = _format_bits(ec_level, mask_id)
    # Copy 1: 左上 Finder 周围（行 8 左起 + 列 8 下起）
    coords1 = [
        (8, 0), (8, 1), (8, 2), (8, 3), (8, 4), (8, 5), (8, 7), (8, 8),
        (7, 8), (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    ]
    # Copy 2: 左下 Finder 右侧 + 右上 Finder 下侧
    coords2 = [
        (n - 1, 8), (n - 2, 8), (n - 3, 8), (n - 4, 8), (n - 5, 8), (n - 6, 8), (n - 7, 8),
        (8, n - 8), (8, n - 7), (8, n - 6), (8, n - 5), (8, n - 4), (8, n - 3), (8, n - 2), (8, n - 1),
    ]
    for idx in range(15):
        bit = bool((fmt >> (14 - idx)) & 1)
        r1, c1 = coords1[idx]
        r2, c2 = coords2[idx]
        matrix[r1][c1] = bit
        matrix[r2][c2] = bit


def _mask_condition(mask_id: int, r: int, c: int) -> bool:
    if mask_id == 0:
        return (r + c) % 2 == 0
    if mask_id == 1:
        return r % 2 == 0
    if mask_id == 2:
        return c % 3 == 0
    if mask_id == 3:
        return (r + c) % 3 == 0
    if mask_id == 4:
        return ((r // 2) + (c // 3)) % 2 == 0
    if mask_id == 5:
        return ((r * c) % 2) + ((r * c) % 3) == 0
    if mask_id == 6:
        return (((r * c) % 2) + ((r * c) % 3)) % 2 == 0
    return (((r + c) % 2) + ((r * c) % 3)) % 2 == 0


def _penalty_score(matrix: list[list[bool]]) -> int:
    n = len(matrix)
    penalty = 0

    # Rule 1: 同行/同列连续 5+ 同色模块
    for r in range(n):
        row = matrix[r]
        run_val = row[0]
        run_len = 1
        for c in range(1, n):
            if row[c] == run_val:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_val = row[c]
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    for c in range(n):
        run_val = matrix[0][c]
        run_len = 1
        for r in range(1, n):
            val = matrix[r][c]
            if val == run_val:
                run_len += 1
            else:
                if run_len >= 5:
                    penalty += 3 + (run_len - 5)
                run_val = val
                run_len = 1
        if run_len >= 5:
            penalty += 3 + (run_len - 5)

    # Rule 2: 2x2 同色块
    for r in range(n - 1):
        row0 = matrix[r]
        row1 = matrix[r + 1]
        for c in range(n - 1):
            v = row0[c]
            if v == row0[c + 1] == row1[c] == row1[c + 1]:
                penalty += 3

    # Rule 3: 类 Finder 图案 10111010000 或 00001011101
    pat_a = (True, False, True, True, True, False, True, False, False, False, False)
    pat_b = (False, False, False, False, True, False, True, True, True, False, True)
    for r in range(n):
        row = tuple(matrix[r])
        for c in range(n - 10):
            seg = row[c : c + 11]
            if seg == pat_a or seg == pat_b:
                penalty += 40
    for c in range(n):
        col = tuple(matrix[r][c] for r in range(n))
        for r in range(n - 10):
            seg = col[r : r + 11]
            if seg == pat_a or seg == pat_b:
                penalty += 40

    # Rule 4: 深色模块占比偏离 50%
    dark = sum(1 for row in matrix for cell in row if cell)
    pct = (dark * 100.0) / (n * n)
    penalty += int(abs(pct - 50.0) // 5) * 10
    return penalty


def encode_qr_matrix(data: str, ec_level: str = "M", *, min_version: int = 1) -> tuple[list[list[bool]], int]:
    """将 UTF-8 字符串按 ISO/IEC 18004 Byte mode 编码为 QR 布尔矩阵与版本号（Version 1–10，支持 L/M/Q/H）。"""
    if not isinstance(data, str) or not data:
        raise ValueError("QR 编码内容必须为非空字符串。")
    ec = str(ec_level or "M").strip().upper()
    if ec not in _EC_FORMAT_BITS:
        raise ValueError(f"不支持的纠错等级 {ec_level!r}，仅支持 'L'、'M'、'Q' 或 'H'。")
    min_v = int(min_version)
    if min_v < 1 or min_v > 10:
        raise ValueError(f"min_version 必须在 1..10 范围内，当前为 {min_version!r}。")

    raw = data.encode("utf-8")
    version: int | None = None
    for v in range(min_v, 11):
        if len(raw) <= _max_byte_capacity(v, ec):
            version = v
            break
    if version is None:
        max_bytes = _max_byte_capacity(10, ec)
        raise ValueError(
            f"输入内容过长（{len(raw)} 字节），超出 QR Version 10 (EC={ec}) 最大容量 {max_bytes} 字节。"
        )

    codewords = _encode_codewords(raw, version, ec)
    data_bits: list[int] = []
    for cw in codewords:
        _append_bits(data_bits, cw, 8)

    n = 17 + 4 * version
    base = [[False] * n for _ in range(n)]
    is_func = [[False] * n for _ in range(n)]

    def set_func(r: int, c: int, val: bool) -> None:
        if 0 <= r < n and 0 <= c < n:
            base[r][c] = val
            is_func[r][c] = True

    # 1. 3 个 7x7 Finder patterns + 1-module 白边 separators
    for r0, c0 in ((0, 0), (0, n - 7), (n - 7, 0)):
        for dr in range(-1, 8):
            for dc in range(-1, 8):
                r, c = r0 + dr, c0 + dc
                if 0 <= r < n and 0 <= c < n:
                    if dr in (-1, 7) or dc in (-1, 7):
                        set_func(r, c, False)
                    else:
                        set_func(r, c, max(abs(dr - 3), abs(dc - 3)) != 2)

    # 2. Timing patterns（第 6 行与第 6 列）
    for i in range(8, n - 8):
        val = (i % 2) == 0
        set_func(6, i, val)
        set_func(i, 6, val)

    # 3. 预留 Format Information 区域 + Dark module
    for c in (0, 1, 2, 3, 4, 5, 7, 8):
        is_func[8][c] = True
    for r in (0, 1, 2, 3, 4, 5, 7, 8):
        is_func[r][8] = True
    for c in range(n - 8, n):
        is_func[8][c] = True
    for r in range(n - 7, n):
        is_func[r][8] = True
    set_func(4 * version + 9, 8, True)

    # 4. Version 2–10 Alignment patterns（避开 3 个 Finder 区域）
    centers = _ALIGNMENT_CENTERS[version]
    for cr in centers:
        for cc in centers:
            if (cr <= 8 and cc <= 8) or (cr <= 8 and cc >= n - 9) or (cr >= n - 9 and cc <= 8):
                continue
            for dr in range(-2, 3):
                for dc in range(-2, 3):
                    set_func(cr + dr, cc + dc, max(abs(dr), abs(dc)) != 1)

    # 4.5 Version >= 7 双区域 18-bit BCH(18,6) Version Information（须在数据填充与掩码前写入）
    if version >= 7:
        vbits = _version_info_bits(version)
        for i in range(18):
            bit = bool((vbits >> i) & 1)
            r_tr = i // 3
            c_tr = n - 11 + (i % 3)
            set_func(r_tr, c_tr, bit)
            set_func(c_tr, r_tr, bit)

    # 5. 标准蛇形两列数据填充（跳过第 6 列，上行/下行交替）
    bit_idx = 0
    col = n - 1
    upward = True
    while col > 0:
        if col == 6:
            col -= 1
        rows = range(n - 1, -1, -1) if upward else range(n)
        for r in rows:
            for dc in (0, -1):
                c = col + dc
                if not is_func[r][c]:
                    base[r][c] = bool(data_bits[bit_idx]) if bit_idx < len(data_bits) else False
                    bit_idx += 1
        upward = not upward
        col -= 2

    # 6. 8 种标准掩码择优（含完整 Format Information）
    best_matrix: list[list[bool]] | None = None
    best_score: int | None = None
    for mask_id in range(8):
        cand = [row[:] for row in base]
        for r in range(n):
            for c in range(n):
                if not is_func[r][c] and _mask_condition(mask_id, r, c):
                    cand[r][c] = not cand[r][c]
        _write_format_info(cand, ec, mask_id)
        score = _penalty_score(cand)
        if best_score is None or score < best_score:
            best_score = score
            best_matrix = cand

    assert best_matrix is not None
    return best_matrix, version


def _normalize_hex(raw: str) -> str:
    r, g, b = _parse_hex(raw)
    return f"#{r:02X}{g:02X}{b:02X}"


def generate_qr_svg(
    data: str,
    out_svg: Path,
    *,
    fg: str | None = None,
    bg: str | None = None,
    palette_name: str = "warm-editorial",
    ec_level: str = "M",
    quiet_zone: int = 4,
    module_px: int = 8,
    logo_style: str | None = None,
    logo_brand: str = "",
    logo_ratio: float = 0.22,
) -> dict[str, Any]:
    """生成紧凑单 <path> 的矢量 QR Code SVG，支持 EC L/M/Q/H、安全中心品牌徽标嵌码、深色极性保护与 WCAG 对比度审计。"""
    ec = str(ec_level or "M").strip().upper()
    if ec not in _EC_FORMAT_BITS:
        raise ValueError(f"不支持的纠错等级 {ec_level!r}，仅支持 'L'、'M'、'Q' 或 'H'。")
    warnings: list[str] = []

    logo_style_key: str | None = None
    brand_kit_mod: Any = None
    if logo_style is not None and str(logo_style).strip():
        import brand_kit as _brand_kit

        brand_kit_mod = _brand_kit
        cand_style = str(logo_style).strip().lower()
        if cand_style not in _brand_kit.SVG_STYLES:
            raise ValueError(
                f"未知品牌徽标风格 {logo_style!r}，可选：{', '.join(_brand_kit.SVG_STYLES)}"
            )
        logo_style_key = cand_style
        if ec not in ("Q", "H"):
            warnings.append(
                f"ec_upgraded_for_logo: 嵌入中心品牌徽标 {logo_style_key!r} 时已自动将纠错等级从 {ec} 升级至 'H'（30% 容错）。"
            )
            ec = "H"

    min_ver = 4 if logo_style_key is not None else 1
    matrix, version = encode_qr_matrix(data, ec_level=ec, min_version=min_ver)

    qz = int(quiet_zone)
    if qz < 4:
        warnings.append(f"quiet_zone_clamped: quiet_zone={qz} 小于 ISO 标准最小静区 4，已自动提升至 4。")
        qz = 4
    px_scale = max(1, int(module_px))

    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    explicit_colors = fg is not None or bg is not None
    fg_hex = _normalize_hex(fg if fg is not None else theme["ink"])
    bg_hex = _normalize_hex(bg if bg is not None else theme["bg"])

    fg_lum = relative_luminance(_parse_hex(fg_hex))
    bg_lum = relative_luminance(_parse_hex(bg_hex))
    inverted_warning = False

    if not explicit_colors and (theme.get("polarity") == "dark" or fg_lum > bg_lum):
        # 深色色板默认自动切换高对比浅底深码，保证通用扫码器识别率
        fg_hex = _normalize_hex(theme["bg"])
        bg_hex = "#FAF9F6"
        fg_lum = relative_luminance(_parse_hex(fg_hex))
        bg_lum = relative_luminance(_parse_hex(bg_hex))
        warnings.append(
            f"dark_palette_auto_light_bg: 色板 {palette_name!r} 为深色极性，已自动切换为浅底深码（bg={bg_hex}, fg={fg_hex}）以保障扫码可靠性。"
        )
    elif fg_lum > bg_lum:
        inverted_warning = True
        warnings.append(
            f"inverted_warning: 前景色 {fg_hex} 亮度高于背景色 {bg_hex}（反色 QR 码），部分扫码器可能无法稳定识别。"
        )

    wcag = check_wcag_contrast(fg_hex, bg_hex)
    ratio = float(wcag["ratio"])
    if ratio < 4.5:
        warnings.append(f"low_contrast_warning: QR 前景/背景对比度 {ratio:.2f}:1 低于 4.5:1 推荐阈值。")

    size = len(matrix)
    total_modules = size + 2 * qz
    px_size = total_modules * px_scale

    # 中心品牌徽标安全挖空区（严格对齐整数模块网格，遮挡面积占比严格 <= 0.14）
    logo_embedded = False
    logo_area_ratio = 0.0
    cut_start = -1
    cut_end = -1
    logo_group_svg = ""
    if logo_style_key is not None and brand_kit_mod is not None:
        clamped_ratio = max(0.16, min(0.26, float(logo_ratio)))
        box_mods = int(round(size * clamped_ratio))
        if box_mods % 2 == 0:
            box_mods += 1
        box_mods = max(5, box_mods)
        while (box_mods * box_mods) / (size * size) > 0.14 and box_mods > 5:
            box_mods -= 2
        cut_start = (size - box_mods) // 2
        cut_end = cut_start + box_mods
        logo_area_ratio = round((box_mods * box_mods) / (size * size), 4)
        logo_embedded = True

        accent_hex = _normalize_hex(theme["accent"])
        accent_dark = _normalize_hex(theme["accent_scale"]["700"])
        accent_soft = _normalize_hex(theme["accent_scale"]["100"])
        border_hex = _normalize_hex(theme["semantic"]["border_subtle"])
        badge_fill, on_accent = brand_kit_mod._pick_badge_colors(accent_hex, min_ratio=4.6)
        badge_ring = accent_dark if on_accent == "#141210" else accent_soft
        mono_fg = accent_dark
        if float(check_wcag_contrast(mono_fg, accent_soft)["ratio"]) < 4.6:
            _, mono_fg = brand_kit_mod._pick_badge_colors(accent_soft, min_ratio=4.6)
        raw_mono = brand_kit_mod._extract_monogram(logo_brand or "YF")
        mark_primitives = brand_kit_mod.render_mark_primitives(
            logo_style_key,
            raw_mono,
            badge_fill=badge_fill,
            badge_ring=badge_ring,
            on_accent=on_accent,
            accent=accent_hex,
            accent_dark=accent_dark,
            accent_soft=accent_soft,
            border=border_hex,
            ink=fg_hex,
            mono_fg=mono_fg,
            mono_mode=None,
        )

        plate_inset = 0.25
        plate_x = cut_start + qz + plate_inset
        plate_y = cut_start + qz + plate_inset
        plate_w = box_mods - 2.0 * plate_inset
        plate_rx = round(plate_w * 0.18, 3)
        stroke_w = round(max(0.18, plate_w * 0.032), 3)
        inner_pad = plate_w * 0.09
        mark_w = plate_w - 2.0 * inner_pad
        scale = mark_w / 120.0
        tx = plate_x + inner_pad
        ty = plate_y + inner_pad
        logo_group_svg = (
            '  <g id="qr-center-logo" shape-rendering="geometricPrecision">\n'
            f'    <rect x="{plate_x:.3f}" y="{plate_y:.3f}" width="{plate_w:.3f}" height="{plate_w:.3f}" '
            f'rx="{plate_rx:.3f}" fill="{bg_hex}" stroke="{accent_hex}" stroke-width="{stroke_w:.3f}"/>\n'
            f'    <g transform="translate({tx:.4f} {ty:.4f}) scale({scale:.6f})">{mark_primitives}</g>\n'
            "  </g>\n"
        )

    # 合并同行连续深色模块为紧凑单 <path> 指令（跳过中心徽标安全挖空区）
    path_parts: list[str] = []
    for r, row in enumerate(matrix):
        in_cut_row = logo_embedded and (cut_start <= r < cut_end)
        c = 0
        while c < size:
            is_dark = row[c] and not (in_cut_row and cut_start <= c < cut_end)
            if is_dark:
                start = c
                while c < size and row[c] and not (in_cut_row and cut_start <= c < cut_end):
                    c += 1
                run = c - start
                path_parts.append(f"M{start + qz} {r + qz}h{run}v1h-{run}z")
            else:
                c += 1
    path_d = "".join(path_parts)

    svg_doc = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_modules} {total_modules}" '
        f'width="{px_size}" height="{px_size}" shape-rendering="crispEdges" role="img">\n'
        f"  <title>{html.escape(data)}</title>\n"
        f'  <rect width="{total_modules}" height="{total_modules}" fill="{bg_hex}"/>\n'
        f'  <path d="{path_d}" fill="{fg_hex}"/>\n'
        f"{logo_group_svg}"
        "</svg>\n"
    )
    out_path = Path(out_svg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(svg_doc, encoding="utf-8")

    return {
        "ok": True,
        "output": str(out_path),
        "version": version,
        "modules": size,
        "quiet_zone": qz,
        "ec_level": ec,
        "fg": fg_hex,
        "bg": bg_hex,
        "contrast_ratio": ratio,
        "inverted_warning": inverted_warning,
        "warnings": warnings,
        "logo_embedded": logo_embedded,
        "logo_style": logo_style_key,
        "logo_area_ratio": logo_area_ratio,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 纯标准库 ISO/IEC 18004 矢量 QR Code SVG 生成器")
    parser.add_argument("data", help="待编码文本或 URL（UTF-8）")
    parser.add_argument("--out", type=Path, required=True, help="输出 .svg 文件路径")
    parser.add_argument("--fg", default=None, help="可选前景色 #RRGGBB")
    parser.add_argument("--bg", default=None, help="可选背景色 #RRGGBB")
    parser.add_argument("--palette", default="warm-editorial", help="OKLCH 预设色板名")
    parser.add_argument("--ec", choices=("L", "M", "Q", "H"), default="M", help="纠错等级（L/M/Q/H，默认 M）")
    parser.add_argument("--quiet-zone", type=int, default=4, help="静区模块数（默认 4）")
    parser.add_argument("--module-px", type=int, default=8, help="单模块输出像素宽度（默认 8）")
    parser.add_argument("--logo-style", default=None, help="可选：中心嵌入品牌徽标风格（如 golden-spiral/seal-stamp）")
    parser.add_argument("--logo-brand", default="", help="可选：中心品牌徽标首字/品牌名")
    parser.add_argument("--logo-ratio", type=float, default=0.22, help="中心徽标底框边长占 QR 宽比例（夹紧至 0.16–0.26）")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    res = generate_qr_svg(
        args.data,
        args.out,
        fg=args.fg,
        bg=args.bg,
        palette_name=args.palette,
        ec_level=args.ec,
        quiet_zone=args.quiet_zone,
        module_px=args.module_px,
        logo_style=args.logo_style,
        logo_brand=args.logo_brand,
        logo_ratio=args.logo_ratio,
    )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        logo_note = f" / 徽标={res['logo_style']}" if res["logo_embedded"] else ""
        print(
            f"已生成 QR SVG：{res['output']}（V{res['version']} / EC={res['ec_level']}{logo_note} / 对比度 {res['contrast_ratio']:.2f}:1）"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
