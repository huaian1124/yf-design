"""yf-design 统一 OKLCH 感知均匀色彩引擎：7 套策展海报色板 + 学术文档色板 + 十阶色阶 + 深浅语义令牌 + WCAG 精确比对 + LaTeX 导出（零外部依赖）。"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path
from typing import Any

# 禁用/预警的 AI 紫蓝默认科技色系与 Tailwind 高频原值色板
AI_PURPLE_BLUE_HEXES: frozenset[str] = frozenset({
    "4F46E5", "6366F1", "818CF8", "8B5CF6", "A855F7", "9333EA", "7C3AED", "3B82F6", "2563EB", "60A5FA",
})
TAILWIND_BANNED_HEXES: frozenset[str] = frozenset({
    "0F172A", "1E293B", "334155", "475569", "64748B", "94A3B8", "CBD5E1", "E2E8F0", "F1F5F9", "F8FAFC",
    "111827", "1F2937", "374151", "4B5563", "6B7280", "9CA3AF", "D1D5DB", "E5E7EB", "F3F4F6", "F9FAFB",
    "EA580C", "FB923C", "F97316", "C2410C",
}) | AI_PURPLE_BLUE_HEXES

# 7 套零 Tailwind 平面海报策展色板（保持与 yf-image v2.1.0 100% 兼容）
CURATED_PALETTES: dict[str, dict[str, str]] = {
    "warm-editorial": {"polarity": "light", "bg": "#F6F2EA", "ink": "#1D1916", "accent": "#B84A27"},
    "botanical-night": {"polarity": "dark", "bg": "#13251E", "ink": "#FFF4D4", "accent": "#C7DB9B"},
    "ink-studio": {"polarity": "dark", "bg": "#151311", "ink": "#F3EFE7", "accent": "#C67B30"},
    "celadon-craft": {"polarity": "light", "bg": "#F3F5F2", "ink": "#18221D", "accent": "#1F5E51"},
    "cobalt-press": {"polarity": "light", "bg": "#F4F3EF", "ink": "#182130", "accent": "#234B8E"},
    "burgundy-folio": {"polarity": "light", "bg": "#F7F3EE", "ink": "#221A18", "accent": "#8F2636"},
    "obsidian-brass": {"polarity": "dark", "bg": "#13161B", "ink": "#EDEAE4", "accent": "#C88A2E"},
}

# 学术出版、Word/PDF 报告与数据表格专用零 Tailwind 色板
DOCUMENT_PALETTES: dict[str, dict[str, str]] = {
    "academic-paper": {"polarity": "light", "bg": "#FFFFFF", "ink": "#1A1C20", "accent": "#1F4E79"},
    "editorial-slate": {"polarity": "light", "bg": "#FAF9F6", "ink": "#1E2220", "accent": "#2B5B6C"},
    "finance-ink": {"polarity": "light", "bg": "#FCFCFA", "ink": "#182026", "accent": "#1B4D3E"},
}

ALL_PALETTES: dict[str, dict[str, str]] = {**CURATED_PALETTES, **DOCUMENT_PALETTES}

# 4 套平面海报三轨字体预设（展示大标 × 正文无衬线 × 精密数字）
FONT_PRESETS: dict[str, dict[str, str]] = {
    "editorial-tech": {
        "display": "'Noto Serif SC', 'Source Han Serif SC', 'Songti SC', Georgia, serif",
        "sans": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "num": "'Bahnschrift', 'DIN Alternate', 'Segoe UI', 'Noto Sans SC', sans-serif",
    },
    "poster-bold": {
        "display": "'Alibaba PuHuiTi 3.0', 'Noto Sans SC', 'Microsoft YaHei', 'Segoe UI', sans-serif",
        "sans": "'Noto Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "num": "'Bahnschrift', 'Oswald', 'Segoe UI', sans-serif",
    },
    "literary": {
        "display": "'Noto Serif SC', 'STSong', 'Songti SC', Georgia, serif",
        "sans": "'Noto Serif SC', 'Noto Sans SC', 'Microsoft YaHei', serif",
        "num": "Georgia, 'Noto Serif SC', serif",
    },
    "academic": {
        "display": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "sans": "'Noto Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "num": "'Bahnschrift', 'Consolas', 'Segoe UI', sans-serif",
    },
}

# 色盲友好科研图表序列（Okabe-Ito 变体，零 Tailwind，打印灰度可辨）
SCIENTIFIC_SERIES_HEXES: tuple[str, ...] = (
    "#1F4E79",  # 深海蓝
    "#C05621",  # 赤陶橙
    "#1F6F5B",  # 青瓷绿
    "#8F2D56",  # 绛红
    "#B68D2C",  # 赭石黄
    "#4B6C9B",  # 钢青蓝
    "#5E548E",  # 暮紫灰（非 Tailwind）
    "#3B4249",  # 炭墨灰
)

# 四类色觉缺陷（CVD）仿真模式：红色盲 / 绿色盲 / 蓝色盲 / 全色盲
CVD_MODES: tuple[str, ...] = ("protanopia", "deuteranopia", "tritanopia", "achromatopsia")

# 单种子色动态 OKLCH 主题和谐方案（融合 material-color-utilities & adobe/leonardo）
SEED_SCHEMES: tuple[str, ...] = ("tonal", "analogous", "split-complementary", "monochrome")
_HEX_STRICT_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

# Viénot, Brettel & Mollon (1999) 线性 sRGB 精确锥体投影矩阵
_CVD_PROTAN_MAT: tuple[tuple[float, float, float], ...] = (
    (0.152286, 1.052583, -0.204868),
    (0.114503, 0.786281, 0.099216),
    (-0.003882, -0.048116, 1.051998),
)
_CVD_DEUTAN_MAT: tuple[tuple[float, float, float], ...] = (
    (0.367322, 0.860646, -0.227968),
    (0.280085, 0.672501, 0.047413),
    (-0.011820, 0.042940, 0.968881),
)
# Brettel, Viénot & Mollon (1997) 蓝色盲双半平面线性 sRGB 投影模型（过等能白与 S 轴分离平面）
_CVD_TRITAN_NORMAL: tuple[float, float, float] = (0.03960, -0.02831, -0.01129)
_CVD_TRITAN_PLANE1: tuple[tuple[float, float, float], ...] = (
    (1.01354, 0.14268, -0.15622),
    (-0.01181, 0.87561, 0.13619),
    (0.07707, 0.81208, 0.11085),
)
_CVD_TRITAN_PLANE2: tuple[tuple[float, float, float], ...] = (
    (0.93337, 0.19999, -0.13336),
    (0.05809, 0.82565, 0.11626),
    (-0.37923, 1.13825, 0.24098),
)

# 离线 HTML SVG <feColorMatrix type="matrix"> 5×4 矩阵（按行展开 20 项）
_CVD_SVG_MATRICES: dict[str, list[float]] = {
    "protanopia": [
        0.152286, 1.052583, -0.204868, 0.0, 0.0,
        0.114503, 0.786281, 0.099216, 0.0, 0.0,
        -0.003882, -0.048116, 1.051998, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 0.0,
    ],
    "deuteranopia": [
        0.367322, 0.860646, -0.227968, 0.0, 0.0,
        0.280085, 0.672501, 0.047413, 0.0, 0.0,
        -0.011820, 0.042940, 0.968881, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 0.0,
    ],
    "tritanopia": [
        1.01354, 0.14268, -0.15622, 0.0, 0.0,
        -0.01181, 0.87561, 0.13619, 0.0, 0.0,
        0.07707, 0.81208, 0.11085, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 0.0,
    ],
    "achromatopsia": [
        0.2126, 0.7152, 0.0722, 0.0, 0.0,
        0.2126, 0.7152, 0.0722, 0.0, 0.0,
        0.2126, 0.7152, 0.0722, 0.0, 0.0,
        0.0, 0.0, 0.0, 1.0, 0.0,
    ],
}


def detect_tailwind_hexes(hex_values: list[str] | set[str]) -> list[str]:
    """返回颜色集合中命中的 Tailwind 默认原值清单（大写 6 位十六进制）。"""
    hits = {str(v or "").strip().lstrip("#").upper() for v in hex_values} & TAILWIND_BANNED_HEXES
    return sorted(hits)


def parse_hex(value: str, fallback: str = "B84A27") -> tuple[int, int, int]:
    """将 #RGB/#RRGGBB 解析为 (r, g, b) 整数三元组，非法值回退至 fallback。"""
    s = (value or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        s = fallback.lstrip("#")
    try:
        return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)
    except ValueError:
        fb = fallback.lstrip("#")
        return int(fb[0:2], 16), int(fb[2:4], 16), int(fb[4:6], 16)


def _parse_hex(raw: str, fallback: str = "B84A27") -> tuple[int, int, int]:
    return parse_hex(raw, fallback=fallback)


def format_hex(raw: str, *, hash_prefix: bool = True) -> str:
    """将颜色值规范化为大写 #RRGGBB 或 RRGGBB。"""
    r, g, b = parse_hex(raw)
    hex6 = f"{r:02X}{g:02X}{b:02X}"
    return f"#{hex6}" if hash_prefix else hex6


def _srgb_to_lin(v: float) -> float:
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4


def _lin_to_srgb(v: float) -> float:
    v = max(0.0, min(1.0, v))
    return 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1.0 / 2.4)) - 0.055


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    """计算 WCAG 2.1 相对亮度（0..1）。"""
    r, g, b = (_srgb_to_lin(c / 255.0) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(rgb1: tuple[int, int, int], rgb2: tuple[int, int, int]) -> float:
    """计算两种 sRGB 颜色的 WCAG 2.1 对比度（1..21）。"""
    l1, l2 = relative_luminance(rgb1), relative_luminance(rgb2)
    hi, lo = (l1, l2) if l1 >= l2 else (l2, l1)
    return (hi + 0.05) / (lo + 0.05)


def check_wcag_contrast(fg_hex: str, bg_hex: str, *, large_text: bool = False) -> dict[str, Any]:
    """按 yf-aesthetic 规则 14 执行不舍入 WCAG 对比度判定（普通文字 ≥4.5:1，大字/控件 ≥3.0:1）。"""
    ratio = contrast_ratio(_parse_hex(fg_hex), _parse_hex(bg_hex))
    threshold = 3.0 if large_text else 4.5
    return {
        "fg": "#" + "".join(f"{c:02X}" for c in _parse_hex(fg_hex)),
        "bg": "#" + "".join(f"{c:02X}" for c in _parse_hex(bg_hex)),
        "ratio": round(ratio, 4),
        "threshold": threshold,
        "large_text": large_text,
        "pass": ratio >= threshold,
        "aaa_pass": ratio >= (4.5 if large_text else 7.0),
    }


def apca_luminance(rgb: tuple[int, int, int]) -> float:
    """按 APCA-W3 0.0.98G-4g 计算感知相对亮度 Ys（含黑位软钳制）。"""
    r, g, b = (max(0.0, min(255.0, float(c))) / 255.0 for c in rgb)
    y = 0.2126729 * (r ** 2.4) + 0.7151522 * (g ** 2.4) + 0.0721750 * (b ** 2.4)
    if y < 0.022:
        y = y + (0.022 - y) ** 1.414
    return y


def apca_contrast(text_hex: str, bg_hex: str) -> float:
    """按 APCA-W3 0.0.98G-4g 返回带极性感知对比度 Lc（黑字白底 ≈ +106.0，白字黑底 ≈ -107.9）。"""
    norm_bg = 0.56
    norm_txt = 0.57
    rev_txt = 0.62
    rev_bg = 0.65
    scale_bow = 1.14
    scale_wob = 1.14
    lo_bow_offset = 0.027
    lo_wob_offset = 0.027
    lo_clip = 0.1
    delta_y_min = 0.0005

    txt_y = apca_luminance(_parse_hex(text_hex))
    bg_y = apca_luminance(_parse_hex(bg_hex))
    if abs(bg_y - txt_y) < delta_y_min:
        return 0.0

    if bg_y > txt_y:
        sapc = ((bg_y ** norm_bg) - (txt_y ** norm_txt)) * scale_bow
        output = 0.0 if sapc < lo_clip else (sapc - lo_bow_offset)
        return output * 100.0
    sapc = ((bg_y ** rev_bg) - (txt_y ** rev_txt)) * scale_wob
    output = 0.0 if sapc > -lo_clip else (sapc + lo_wob_offset)
    return output * 100.0


def check_apca_contrast(text_hex: str, bg_hex: str, *, min_lc: float = 60.0) -> dict[str, Any]:
    """执行 WCAG 3.0 APCA-W3 0.0.98G-4g 感知对比度分级判定。"""
    lc = apca_contrast(text_hex, bg_hex)
    abs_lc = abs(lc)
    if lc > 0:
        polarity = "dark-on-light"
    elif lc < 0:
        polarity = "light-on-dark"
    else:
        polarity = "equal"
    return {
        "text": format_hex(text_hex),
        "bg": format_hex(bg_hex),
        "lc": round(lc, 2),
        "abs_lc": round(abs_lc, 2),
        "polarity": polarity,
        "min_lc": float(min_lc),
        "pass_large_45": abs_lc >= 45.0,
        "pass_body_60": abs_lc >= 60.0,
        "pass_fluent_75": abs_lc >= 75.0,
        "ok": abs_lc >= float(min_lc),
    }


def ensure_apca_contrast(
    fg_hex: str,
    bg_hex: str,
    *,
    dark_bg: bool,
    min_lc: float = 60.0,
    min_wcag: float = 4.5,
) -> str:
    """沿 OKLCH 明度轴微调前景色，同时满足 APCA |Lc| >= min_lc、WCAG >= min_wcag 且零 Tailwind 原值。"""
    bg_norm = format_hex(bg_hex)
    bg_rgb = parse_hex(bg_norm)
    cand = nudge_away_from_tailwind(format_hex(fg_hex))

    def _ok(hex_val: str) -> bool:
        return (
            abs(apca_contrast(hex_val, bg_norm)) >= min_lc
            and contrast_ratio(parse_hex(hex_val), bg_rgb) >= min_wcag
        )

    if _ok(cand):
        return cand

    L, C, h = hex_to_oklch(cand)
    step = 0.025 if dark_bg else -0.025
    for _ in range(44):
        L = max(0.03, min(0.98, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if _ok(trial):
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.65

    fallback = "#FAF8F5" if dark_bg else "#141210"
    if _ok(fallback):
        return fallback
    alt = "#141210" if dark_bg else "#FAF8F5"
    if _ok(alt):
        return alt
    # Mid-luminance background where max achievable |Lc| < min_lc: prioritize WCAG compliance first
    fb_wcag = contrast_ratio(parse_hex(fallback), bg_rgb)
    alt_wcag = contrast_ratio(parse_hex(alt), bg_rgb)
    if (fb_wcag >= min_wcag) != (alt_wcag >= min_wcag):
        return fallback if fb_wcag >= min_wcag else alt
    if fb_wcag >= min_wcag and alt_wcag >= min_wcag:
        return fallback if abs(apca_contrast(fallback, bg_norm)) >= abs(apca_contrast(alt, bg_norm)) else alt
    return fallback if fb_wcag >= alt_wcag else alt


def hex_to_oklch(hex_str: str) -> tuple[float, float, float]:
    """将 #RRGGBB 精确转换为 OKLCH (L∈[0,1], C>=0, h∈[0,360))。"""
    r, g, b = (c / 255.0 for c in _parse_hex(hex_str))
    lr, lg, lb = _srgb_to_lin(r), _srgb_to_lin(g), _srgb_to_lin(b)
    l_ = math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb)
    m_ = math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb)
    s_ = math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb)
    L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_
    a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_
    b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_
    C = math.hypot(a, b_)
    h = (math.degrees(math.atan2(b_, a)) + 360.0) % 360.0
    return L, C, h


def _oklch_to_linear_rgb(L: float, C: float, h_deg: float) -> tuple[float, float, float]:
    hr = math.radians(h_deg)
    a, b = C * math.cos(hr), C * math.sin(hr)
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l3, m3, s3 = l_ ** 3, m_ ** 3, s_ ** 3
    lr = +4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3
    lg = -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3
    lb = -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3
    return lr, lg, lb


def oklch_to_hex(L: float, C: float, h_deg: float) -> str:
    """将 OKLCH 映射回合法 sRGB #RRGGBB，超出色域时保持亮度/色相二分收缩彩度。"""
    L = max(0.0, min(1.0, float(L)))
    C = max(0.0, float(C))

    def in_gamut(c_val: float) -> bool:
        lr, lg, lb = _oklch_to_linear_rgb(L, c_val, h_deg)
        return -1e-4 <= lr <= 1.0001 and -1e-4 <= lg <= 1.0001 and -1e-4 <= lb <= 1.0001

    if not in_gamut(C):
        lo, hi = 0.0, C
        for _ in range(18):
            mid = (lo + hi) * 0.5
            if in_gamut(mid):
                lo = mid
            else:
                hi = mid
        C = lo
    lr, lg, lb = _oklch_to_linear_rgb(L, C, h_deg)
    r, g, b = (round(_lin_to_srgb(v) * 255) for v in (lr, lg, lb))
    return f"#{r:02X}{g:02X}{b:02X}"


def nudge_away_from_tailwind(hex_str: str) -> str:
    """若颜色恰好落在 Tailwind 禁用原值，沿 OKLCH 微调亮度/色相以彻底避开。"""
    clean = hex_str.strip().lstrip("#").upper()
    if clean not in TAILWIND_BANNED_HEXES:
        return f"#{clean}"
    L, C, h = hex_to_oklch(clean)
    for dL, dh in ((0.014, 4.0), (-0.014, -4.0), (0.022, 8.0), (-0.022, -8.0)):
        cand = oklch_to_hex(max(0.06, min(0.96, L + dL)), C, (h + dh) % 360.0)
        if cand.lstrip("#").upper() not in TAILWIND_BANNED_HEXES:
            return cand
    return oklch_to_hex(max(0.08, min(0.94, L + 0.03)), max(0.01, C * 0.92), (h + 11.0) % 360.0)


def generate_tonal_scale(accent_hex: str) -> dict[str, str]:
    """按 yf-aesthetic 规则 09 生成十阶 OKLCH 品牌色阶（50、100 至 900，步长 100）。"""
    aL, aC, ah = hex_to_oklch(accent_hex)
    base_c = max(0.055, min(0.24, aC))
    stops = {
        "50": (0.97, base_c * 0.14),
        "100": (0.93, base_c * 0.28),
        "200": (0.86, base_c * 0.50),
        "300": (0.77, base_c * 0.74),
        "400": (0.69, base_c * 0.92),
        "500": (max(0.58, min(0.63, aL)), base_c),
        "600": (0.50, base_c * 0.96),
        "700": (0.42, base_c * 0.84),
        "800": (0.34, base_c * 0.68),
        "900": (0.26, base_c * 0.52),
    }
    return {k: nudge_away_from_tailwind(oklch_to_hex(L, C, ah)) for k, (L, C) in stops.items()}


def build_poster_palette(
    accent_hex: str = "#B84A27",
    polarity: str = "light",
    bg_hex: str | None = None,
    ink_hex: str | None = None,
) -> dict[str, Any]:
    """按 OKLCH 生成十级品牌色阶、品牌微染中性灰、三级表面、语义状态令牌与随境染色柔影。"""
    aL, aC, ah = hex_to_oklch(accent_hex)
    base_c = max(0.055, min(0.24, aC))
    accent_scale = generate_tonal_scale(accent_hex)

    nh = ah
    if bg_hex:
        _, bC, bh = hex_to_oklch(bg_hex)
        if bC >= 0.008:
            nh = bh
    neutral_stops = {
        "50": (0.975, 0.006),
        "100": (0.945, 0.008),
        "200": (0.895, 0.010),
        "300": (0.820, 0.011),
        "400": (0.685, 0.012),
        "500": (0.545, 0.012),
        "600": (0.430, 0.011),
        "700": (0.335, 0.010),
        "800": (0.255, 0.009),
        "900": (0.195, 0.008),
        "950": (0.145, 0.007),
    }
    neutral_scale = {k: nudge_away_from_tailwind(oklch_to_hex(L, C, nh)) for k, (L, C) in neutral_stops.items()}

    is_dark = str(polarity or "light").strip().lower() == "dark"
    if is_dark:
        surface_1 = bg_hex or neutral_scale["950"]
        s1_L, s1_C, s1_h = hex_to_oklch(surface_1)
        surf_h = s1_h if s1_C >= 0.008 else nh
        s2_L = min(0.42, s1_L + 0.062)
        s2_C = max(0.010, min(0.045, s1_C * 0.90)) if s1_C >= 0.010 else max(0.008, s1_C)
        s3_L = min(0.50, s1_L + 0.11)
        s3_C = max(0.010, min(0.048, s1_C * 0.86)) if s1_C >= 0.010 else max(0.009, s1_C)
        b_sub_L = min(0.62, s2_L + 0.135)
        b_sub_C = max(0.012, min(0.050, s1_C * 0.92)) if s1_C >= 0.010 else 0.012
        b_str_L = min(0.72, b_sub_L + 0.09)
        b_str_C = max(0.014, min(0.055, s1_C * 0.95)) if s1_C >= 0.010 else 0.014
        surfaces = {
            "surface_1": surface_1,
            "surface_2": nudge_away_from_tailwind(oklch_to_hex(s2_L, s2_C, surf_h)),
            "surface_3": nudge_away_from_tailwind(oklch_to_hex(s3_L, s3_C, surf_h)),
        }
        semantic = {
            "text_primary": ink_hex or neutral_scale["50"],
            "text_secondary": neutral_scale["300"],
            "text_muted": neutral_scale["400"],
            "border_subtle": nudge_away_from_tailwind(oklch_to_hex(b_sub_L, b_sub_C, surf_h)),
            "border_strong": nudge_away_from_tailwind(oklch_to_hex(b_str_L, b_str_C, surf_h)),
            "accent_fg": accent_scale["400"],
            "accent_soft": nudge_away_from_tailwind(oklch_to_hex(max(0.28, s2_L + 0.02), base_c * 0.42, ah)),
            "error": nudge_away_from_tailwind(oklch_to_hex(0.70, 0.16, 24.0)),
            "success": nudge_away_from_tailwind(oklch_to_hex(0.72, 0.13, 152.0)),
            "warning": nudge_away_from_tailwind(oklch_to_hex(0.78, 0.14, 78.0)),
            "focus_ring": accent_scale["300"],
        }
    else:
        surfaces = {
            "surface_1": bg_hex or neutral_scale["50"],
            "surface_2": "#FDFBF7" if abs(((nh - 70) + 180) % 360 - 180) < 90 else "#FCFDFE",
            "surface_3": neutral_scale["100"],
        }
        semantic = {
            "text_primary": ink_hex or neutral_scale["950"],
            "text_secondary": neutral_scale["700"],
            "text_muted": neutral_scale["500"],
            "border_subtle": neutral_scale["200"],
            "border_strong": neutral_scale["300"],
            "accent_fg": accent_scale["600"],
            "accent_soft": accent_scale["50"],
            "error": nudge_away_from_tailwind(oklch_to_hex(0.48, 0.18, 25.0)),
            "success": nudge_away_from_tailwind(oklch_to_hex(0.46, 0.14, 152.0)),
            "warning": nudge_away_from_tailwind(oklch_to_hex(0.54, 0.14, 72.0)),
            "focus_ring": accent_scale["600"],
        }

    shadow_tint = nudge_away_from_tailwind(oklch_to_hex(0.14, 0.028, nh))
    sr, sg, sb = _parse_hex(shadow_tint)
    return {
        "polarity": "dark" if is_dark else "light",
        "bg": surfaces["surface_1"],
        "ink": semantic["text_primary"],
        "accent": "#%02X%02X%02X" % _parse_hex(accent_hex),
        "accent_scale": accent_scale,
        "neutral_scale": neutral_scale,
        "surfaces": surfaces,
        "semantic": semantic,
        "shadow_tint": shadow_tint,
        "shadow_soft": f"0 12px 32px rgba({sr},{sg},{sb},{0.32 if is_dark else 0.14})",
        "shadow_elevated": f"0 24px 56px rgba({sr},{sg},{sb},{0.46 if is_dark else 0.22})",
    }


def build_semantic_tokens(accent_hex: str = "#B84A27") -> dict[str, Any]:
    """生成浅色/深色独立映射的 UI 语义令牌与核心对比度矩阵（融合 yf-aesthetic 规则 12/14/15）。"""
    light = build_poster_palette(accent_hex, polarity="light")
    dark = build_poster_palette(accent_hex, polarity="dark")
    return {
        "accent": "#%02X%02X%02X" % _parse_hex(accent_hex),
        "light": light,
        "dark": dark,
        "contrast_checks": {
            "light_body": check_wcag_contrast(light["semantic"]["text_primary"], light["bg"]),
            "light_secondary": check_wcag_contrast(light["semantic"]["text_secondary"], light["bg"]),
            "light_accent": check_wcag_contrast(light["semantic"]["accent_fg"], light["bg"], large_text=True),
            "dark_body": check_wcag_contrast(dark["semantic"]["text_primary"], dark["bg"]),
            "dark_secondary": check_wcag_contrast(dark["semantic"]["text_secondary"], dark["bg"]),
            "dark_accent": check_wcag_contrast(dark["semantic"]["accent_fg"], dark["bg"], large_text=True),
        },
    }


def colorblind_safe_series(n: int = 6, accent_hex: str | None = None) -> list[str]:
    """返回 n 个高辨识度、灰度可区分、零 Tailwind 的科研图表与表格系列色。"""
    base = list(SCIENTIFIC_SERIES_HEXES)
    if accent_hex:
        clean = nudge_away_from_tailwind("#%02X%02X%02X" % _parse_hex(accent_hex))
        base = [clean] + [c for c in base if c.upper() != clean.upper()]
    if n <= len(base):
        return base[:n]
    out = list(base)
    idx = 0
    while len(out) < n:
        h = (idx * 53.0 + 18.0) % 360.0
        L = 0.44 if idx % 2 == 0 else 0.62
        out.append(nudge_away_from_tailwind(oklch_to_hex(L, 0.13, h)))
        idx += 1
    return out[:n]


def export_latex_xcolor(theme: dict[str, Any]) -> str:
    """将统一主题色板导出为可直接 \\input 的 LaTeX xcolor 定义。"""
    def _hex6(v: str) -> str:
        r, g, b = _parse_hex(v)
        return f"{r:02X}{g:02X}{b:02X}"

    lines = [
        "% Auto-generated by yf-design palette.py (zero-Tailwind OKLCH tokens)",
        f"\\definecolor{{yfBg}}{{HTML}}{{{_hex6(theme['bg'])}}}",
        f"\\definecolor{{yfInk}}{{HTML}}{{{_hex6(theme['ink'])}}}",
        f"\\definecolor{{yfAccent}}{{HTML}}{{{_hex6(theme['accent'])}}}",
        f"\\definecolor{{yfAccentDark}}{{HTML}}{{{_hex6(theme['accent_scale']['700'])}}}",
        f"\\definecolor{{yfAccentSoft}}{{HTML}}{{{_hex6(theme['accent_scale']['100'])}}}",
        f"\\definecolor{{yfMuted}}{{HTML}}{{{_hex6(theme['semantic']['text_secondary'])}}}",
        f"\\definecolor{{yfBorder}}{{HTML}}{{{_hex6(theme['semantic']['border_subtle'])}}}",
    ]
    return "\n".join(lines) + "\n"


def _validate_seed_hex(seed_hex: str) -> str:
    """严格校验 #RGB/#RRGGBB 种子色输入并返回大写 #RRGGBB。"""
    if not isinstance(seed_hex, str) or not _HEX_STRICT_RE.fullmatch(seed_hex.strip()):
        raise ValueError(f"非法种子色 {seed_hex!r}，须为 #RGB 或 #RRGGBB 格式。")
    return format_hex(seed_hex)


def _solve_oklch_for_contrast(
    base_hex: str,
    bg_hexes: tuple[str, ...],
    *,
    dark_bg: bool,
    min_wcag: float = 4.5,
    min_lc: float = 0.0,
) -> str:
    """对标 Adobe Leonardo：沿 OKLCH 明度轴二分反推，在保持色相的前提下满足所有背景的 WCAG 与 APCA 对比度且零 Tailwind 泄漏。"""
    norm_bgs = tuple(format_hex(b) for b in bg_hexes)
    bg_rgbs = tuple(parse_hex(b) for b in norm_bgs)

    def _passes(cand_hex: str) -> bool:
        c_rgb = parse_hex(cand_hex)
        for bg_h, bg_rgb in zip(norm_bgs, bg_rgbs):
            if contrast_ratio(c_rgb, bg_rgb) < min_wcag:
                return False
            if min_lc > 0.0 and abs(apca_contrast(cand_hex, bg_h)) < min_lc:
                return False
        return True

    cand = nudge_away_from_tailwind(format_hex(base_hex))
    if not norm_bgs or _passes(cand):
        return cand

    L0, C0, h0 = hex_to_oklch(cand)
    chroma_scales = (1.0, 0.82, 0.62, 0.42, 0.24, 0.10, 0.0)
    for scale in chroma_scales:
        c_try = C0 * scale
        extreme_L = 0.985 if dark_bg else 0.03
        extreme_hex = nudge_away_from_tailwind(oklch_to_hex(extreme_L, c_try, h0))
        if not _passes(extreme_hex):
            continue
        # 二分查找距 L0 最近的合法明度
        if dark_bg:
            lo, hi = max(0.03, L0), extreme_L
            best = extreme_hex
            for _ in range(20):
                mid = (lo + hi) * 0.5
                trial = nudge_away_from_tailwind(oklch_to_hex(mid, c_try, h0))
                if _passes(trial):
                    best = trial
                    hi = mid
                else:
                    lo = mid
            return best
        lo, hi = extreme_L, min(0.985, L0)
        best = extreme_hex
        for _ in range(20):
            mid = (lo + hi) * 0.5
            trial = nudge_away_from_tailwind(oklch_to_hex(mid, c_try, h0))
            if _passes(trial):
                best = trial
                lo = mid
            else:
                hi = mid
        return best

    # 兜底：复用既有 ensure_apca_contrast / ensure_contrast_all
    if min_lc > 0.0 and norm_bgs:
        fb = ensure_apca_contrast(cand, norm_bgs[0], dark_bg=dark_bg, min_lc=min_lc, min_wcag=min_wcag)
        if _passes(fb):
            return nudge_away_from_tailwind(fb)
    return ensure_contrast_all(cand, norm_bgs, dark_bg=dark_bg, min_ratio=min_wcag)


RADIX_12_ROLES: dict[str, str] = {
    "1": "App background",
    "2": "Subtle background",
    "3": "UI element background",
    "4": "Hovered UI element",
    "5": "Active/Selected UI element",
    "6": "Subtle border/separator",
    "7": "UI element border & focus ring",
    "8": "Hovered UI element border",
    "9": "Solid background",
    "10": "Hovered solid background",
    "11": "Low-contrast text",
    "12": "High-contrast text",
}


def solve_oklch_contrast(
    base_hex: str,
    bg_hex: str,
    *,
    target_wcag: float = 4.5,
    target_lc: float | None = None,
    prefer_darker: bool | None = None,
) -> dict[str, Any]:
    """对标 Adobe Leonardo：保持原色 OKLCH 色相角，二分搜索最接近目标 WCAG/APCA 对比度的明度 L。"""
    norm_bg = format_hex(bg_hex)
    bg_rgb = parse_hex(norm_bg)
    norm_base = format_hex(base_hex)
    L0, C0, h0 = hex_to_oklch(norm_base)

    def _metrics(hx: str) -> tuple[float, float]:
        return contrast_ratio(parse_hex(hx), bg_rgb), apca_contrast(hx, norm_bg)

    def _passes(wcag_val: float, lc_val: float) -> bool:
        if wcag_val < target_wcag:
            return False
        if target_lc is not None and abs(lc_val) < target_lc:
            return False
        return True

    def _search_direction(go_darker: bool) -> dict[str, Any] | None:
        extreme_L = 0.015 if go_darker else 0.992
        chroma_scales = (1.0, 0.92, 0.80, 0.65, 0.45, 0.25, 0.0)
        for scale in chroma_scales:
            c_try = C0 * scale
            ext_hex = oklch_to_hex(extreme_L, c_try, h0)
            ext_w, ext_lc = _metrics(ext_hex)
            if not _passes(ext_w, ext_lc):
                continue
            if go_darker:
                lo, hi = extreme_L, min(0.992, max(extreme_L, L0))
                best_hex, best_w, best_lc = ext_hex, ext_w, ext_lc
                for _ in range(28):
                    mid = (lo + hi) * 0.5
                    trial = oklch_to_hex(mid, c_try, h0)
                    tw, tlc = _metrics(trial)
                    if _passes(tw, tlc):
                        best_hex, best_w, best_lc = trial, tw, tlc
                        lo = mid
                    else:
                        hi = mid
            else:
                lo, hi = max(0.015, min(extreme_L, L0)), extreme_L
                best_hex, best_w, best_lc = ext_hex, ext_w, ext_lc
                for _ in range(28):
                    mid = (lo + hi) * 0.5
                    trial = oklch_to_hex(mid, c_try, h0)
                    tw, tlc = _metrics(trial)
                    if _passes(tw, tlc):
                        best_hex, best_w, best_lc = trial, tw, tlc
                        hi = mid
                    else:
                        lo = mid
            nudged = nudge_away_from_tailwind(best_hex)
            nw, nlc = _metrics(nudged)
            if _passes(nw, nlc):
                best_hex, best_w, best_lc = nudged, nw, nlc
            bL, bC, bh = hex_to_oklch(best_hex)
            return {
                "hex": best_hex,
                "oklch": [round(bL, 4), round(bC, 4), round(bh, 2)],
                "wcag": round(best_w, 4),
                "apca_lc": round(best_lc, 2),
                "target_met": True,
                "bg": norm_bg,
            }
        return None

    base_w, base_lc = _metrics(norm_base)
    if _passes(base_w, base_lc):
        nudged = nudge_away_from_tailwind(norm_base)
        nw, nlc = _metrics(nudged)
        final_hex, final_w, final_lc = (nudged, nw, nlc) if _passes(nw, nlc) else (norm_base, base_w, base_lc)
        fL, fC, fh = hex_to_oklch(final_hex)
        return {
            "hex": final_hex,
            "oklch": [round(fL, 4), round(fC, 4), round(fh, 2)],
            "wcag": round(final_w, 4),
            "apca_lc": round(final_lc, 2),
            "target_met": True,
            "bg": norm_bg,
        }

    if prefer_darker is None:
        go_darker_primary = relative_luminance(bg_rgb) > 0.179
    else:
        go_darker_primary = bool(prefer_darker)

    found = _search_direction(go_darker_primary)
    if found is None:
        found = _search_direction(not go_darker_primary)
    if found is not None:
        return found

    bw, blc = _metrics("#000000")
    ww, wlc = _metrics("#FFFFFF")
    pick = ("#000000", bw, blc) if bw >= ww else ("#FFFFFF", ww, wlc)
    pL, pC, ph = hex_to_oklch(pick[0])
    return {
        "hex": pick[0],
        "oklch": [round(pL, 4), round(pC, 4), round(ph, 2)],
        "wcag": round(pick[1], 4),
        "apca_lc": round(pick[2], 2),
        "target_met": _passes(pick[1], pick[2]),
        "bg": norm_bg,
    }


def generate_radix_12_scale(seed_hex: str, *, polarity: str = "light") -> dict[str, Any]:
    """对标 Radix Colors 12 阶精确分工体系生成语义色阶，并经 solve_oklch_contrast 实测校准 11/12 阶文字对比度。"""
    pol = str(polarity or "light").strip().lower()
    if pol not in ("light", "dark"):
        raise ValueError(f"polarity 仅支持 'light' 或 'dark'，当前为: {polarity!r}")
    norm_seed = format_hex(seed_hex)
    aL, aC, ah = hex_to_oklch(norm_seed)
    base_c = max(0.03, min(0.22, aC))
    is_dark = pol == "dark"

    if not is_dark:
        raw_stops: list[tuple[float, float]] = [
            (0.992, base_c * 0.04),
            (0.974, base_c * 0.08),
            (0.946, base_c * 0.16),
            (0.912, base_c * 0.24),
            (0.876, base_c * 0.32),
            (0.830, base_c * 0.36),
            (0.758, base_c * 0.44),
            (0.676, base_c * 0.56),
            (max(0.46, min(0.60, aL)), base_c),
            (max(0.40, min(0.54, aL - 0.05)), min(0.24, base_c * 1.04)),
            (0.42, base_c * 0.78),
            (0.21, base_c * 0.36),
        ]
    else:
        raw_stops = [
            (0.115, base_c * 0.10),
            (0.145, base_c * 0.14),
            (0.195, base_c * 0.22),
            (0.235, base_c * 0.28),
            (0.275, base_c * 0.35),
            (0.325, base_c * 0.40),
            (0.395, base_c * 0.48),
            (0.485, base_c * 0.62),
            (max(0.50, min(0.64, aL)), base_c),
            (max(0.56, min(0.70, aL + 0.05)), min(0.24, base_c * 1.04)),
            (0.74, base_c * 0.62),
            (0.92, base_c * 0.20),
        ]

    steps: dict[str, str] = {}
    for idx, (L, C) in enumerate(raw_stops, start=1):
        steps[str(idx)] = nudge_away_from_tailwind(oklch_to_hex(L, C, ah))

    def _calibrate_against_bg12(base_hex_val: str, target_ratio: float) -> str:
        c1 = solve_oklch_contrast(base_hex_val, steps["1"], target_wcag=target_ratio, prefer_darker=(not is_dark))
        c2 = solve_oklch_contrast(base_hex_val, steps["2"], target_wcag=target_ratio, prefer_darker=(not is_dark))
        l1, l2 = relative_luminance(parse_hex(c1["hex"])), relative_luminance(parse_hex(c2["hex"]))
        if not is_dark:
            return c1["hex"] if l1 <= l2 else c2["hex"]
        return c1["hex"] if l1 >= l2 else c2["hex"]

    steps["11"] = _calibrate_against_bg12(steps["11"], 4.5)
    steps["12"] = _calibrate_against_bg12(steps["12"], 7.0)

    r11_1 = contrast_ratio(parse_hex(steps["11"]), parse_hex(steps["1"]))
    r12_1 = contrast_ratio(parse_hex(steps["12"]), parse_hex(steps["1"]))
    r11_2 = contrast_ratio(parse_hex(steps["11"]), parse_hex(steps["2"]))
    r12_2 = contrast_ratio(parse_hex(steps["12"]), parse_hex(steps["2"]))
    return {
        "seed": norm_seed,
        "polarity": pol,
        "steps": steps,
        "roles": dict(RADIX_12_ROLES),
        "contrast_checks": {
            "step11_vs_1": round(r11_1, 4),
            "step12_vs_1": round(r12_1, 4),
            "step11_vs_2": round(r11_2, 4),
            "step12_vs_2": round(r12_2, 4),
        },
    }


def _calibrate_semantic_cvd(
    *,
    is_dark: bool,
    bg_hexes: tuple[str, ...],
    accent_hex: str,
    min_de: float = 12.0,
) -> tuple[dict[str, str], dict[str, Any]]:
    """生成并校准 pass/warn/fail/info 四语义色，保证对背景 WCAG ≥ 4.5:1 且红盲/绿盲下 pass/fail ΔE ≥ min_de。"""
    if is_dark:
        pass_init = oklch_to_hex(0.78, 0.13, 172.0)
        warn_init = oklch_to_hex(0.82, 0.14, 82.0)
        fail_init = oklch_to_hex(0.64, 0.19, 24.0)
        info_init = oklch_to_hex(0.74, 0.13, 242.0)
    else:
        pass_init = oklch_to_hex(0.45, 0.13, 172.0)
        warn_init = oklch_to_hex(0.50, 0.14, 72.0)
        fail_init = oklch_to_hex(0.42, 0.19, 24.0)
        info_init = oklch_to_hex(0.44, 0.14, 242.0)

    pass_hex = _solve_oklch_for_contrast(pass_init, bg_hexes, dark_bg=is_dark, min_wcag=4.55)
    warn_hex = _solve_oklch_for_contrast(warn_init, bg_hexes, dark_bg=is_dark, min_wcag=4.55)
    fail_hex = _solve_oklch_for_contrast(fail_init, bg_hexes, dark_bg=is_dark, min_wcag=4.55)
    info_hex = _solve_oklch_for_contrast(info_init, bg_hexes, dark_bg=is_dark, min_wcag=4.55)

    def _pair_min_de(p_h: str, f_h: str) -> float:
        rep = audit_palette_cvd({"pass": p_h, "fail": f_h}, min_delta_e=min_de)
        return min(
            float(rep["modes"]["protanopia"]["min_delta_e"]),
            float(rep["modes"]["deuteranopia"]["min_delta_e"]),
        )

    if _pair_min_de(pass_hex, fail_hex) < min_de:
        # 拉开 pass（偏青绿、高明度/高对比）与 fail（偏深绯红、低明度或反向明度）在红绿色盲下的感知距离
        candidates = (
            ((0.82, 0.14, 188.0), (0.58, 0.21, 22.0))
            if is_dark
            else ((0.50, 0.13, 192.0), (0.34, 0.18, 22.0))
        )
        p_try = _solve_oklch_for_contrast(oklch_to_hex(*candidates[0]), bg_hexes, dark_bg=is_dark, min_wcag=4.55)
        f_try = _solve_oklch_for_contrast(oklch_to_hex(*candidates[1]), bg_hexes, dark_bg=is_dark, min_wcag=4.55)
        if _pair_min_de(p_try, f_try) >= _pair_min_de(pass_hex, fail_hex):
            pass_hex, fail_hex = p_try, f_try

        # 若仍不足，沿青蓝/深红微调多组候选确保 ΔE >= min_de
        if _pair_min_de(pass_hex, fail_hex) < min_de:
            step_grid = (
                ((0.86, 0.12, 196.0), (0.54, 0.20, 18.0)),
                ((0.88, 0.10, 202.0), (0.52, 0.19, 16.0)),
            ) if is_dark else (
                ((0.46, 0.14, 200.0), (0.30, 0.16, 18.0)),
                ((0.52, 0.12, 205.0), (0.26, 0.14, 16.0)),
            )
            for p_spec, f_spec in step_grid:
                p_c = _solve_oklch_for_contrast(oklch_to_hex(*p_spec), bg_hexes, dark_bg=is_dark, min_wcag=4.55)
                f_c = _solve_oklch_for_contrast(oklch_to_hex(*f_spec), bg_hexes, dark_bg=is_dark, min_wcag=4.55)
                if _pair_min_de(p_c, f_c) >= min_de:
                    pass_hex, fail_hex = p_c, f_c
                    break

    sem_colors = {
        "pass": nudge_away_from_tailwind(pass_hex),
        "warn": nudge_away_from_tailwind(warn_hex),
        "fail": nudge_away_from_tailwind(fail_hex),
        "info": nudge_away_from_tailwind(info_hex),
    }
    cvd_report = audit_palette_cvd(
        {**sem_colors, "accent": nudge_away_from_tailwind(accent_hex)},
        min_delta_e=min_de,
    )
    return sem_colors, cvd_report


def generate_theme_from_seed(
    seed_hex: str,
    *,
    scheme: str = "tonal",
    polarity: str = "light",
    target_body_lc: float = 75.0,
    name: str | None = None,
) -> dict[str, Any]:
    """单种子色动态 OKLCH 主题引擎：融合 Material Color Utilities 和谐派生与 Adobe Leonardo 目标对比度反推。"""
    seed_norm = _validate_seed_hex(seed_hex)
    scheme_key = str(scheme or "").strip().lower()
    if scheme_key not in SEED_SCHEMES:
        raise ValueError(f"未知和谐方案 {scheme!r}，可选：{', '.join(SEED_SCHEMES)}")
    pol_key = str(polarity or "").strip().lower()
    if pol_key not in ("light", "dark"):
        raise ValueError(f"未知极性 {polarity!r}，须为 'light' 或 'dark'。")
    is_dark = pol_key == "dark"
    req_body_lc = float(target_body_lc)

    sL, sC, sh = hex_to_oklch(seed_norm)
    eff_c = max(0.055, min(0.22, sC))

    # 1. 沿种子色相注入极低彩度（C <= 0.012）的微染中性灰十阶色阶
    neutral_stops = {
        "50": (0.975, 0.006),
        "100": (0.945, 0.008),
        "200": (0.895, 0.010),
        "300": (0.820, 0.011),
        "400": (0.685, 0.012),
        "500": (0.545, 0.012),
        "600": (0.430, 0.011),
        "700": (0.335, 0.010),
        "800": (0.255, 0.009),
        "900": (0.195, 0.008),
        "950": (0.145, 0.007),
    }
    neutral_scale = {
        k: nudge_away_from_tailwind(oklch_to_hex(L, min(0.012, C), sh))
        for k, (L, C) in neutral_stops.items()
    }

    if is_dark:
        surface_1 = neutral_scale["950"]
        surface_2 = neutral_scale["900"]
        surface_3 = nudge_away_from_tailwind(oklch_to_hex(0.245, 0.010, sh))
    else:
        surface_1 = neutral_scale["50"]
        surface_2 = nudge_away_from_tailwind(oklch_to_hex(0.990, 0.004, sh))
        surface_3 = neutral_scale["100"]

    surfaces = {
        "surface_1": surface_1,
        "surface_2": surface_2,
        "surface_3": surface_3,
    }
    bg = surface_1
    surface = surface_2
    bg_pair = (bg, surface)

    # 2. Primary（主强调色）：源自种子色，防撞色并对 bg 校准 WCAG >= 4.5:1
    accent = _solve_oklch_for_contrast(seed_norm, (bg,), dark_bg=is_dark, min_wcag=4.6)
    accent_scale = generate_tonal_scale(accent)

    # 3. Secondary（辅色）与 Tertiary（第三点缀色）：按 scheme 推导色相与彩度
    scheme_specs: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
        "tonal": ((8.0, 0.48), (-38.0, 0.65)),
        "analogous": ((32.0, 0.72), (-32.0, 0.72)),
        "split-complementary": ((150.0, 0.78), (210.0, 0.78)),
        "monochrome": ((0.0, 0.22), (12.0, 0.28)),
    }
    (sec_dh, sec_cf), (ter_dh, ter_cf) = scheme_specs[scheme_key]
    base_mid_L = 0.72 if is_dark else 0.46
    sec_raw = nudge_away_from_tailwind(oklch_to_hex(base_mid_L, eff_c * sec_cf, (sh + sec_dh) % 360.0))
    ter_raw = nudge_away_from_tailwind(oklch_to_hex(base_mid_L, eff_c * ter_cf, (sh + ter_dh) % 360.0))
    secondary = _solve_oklch_for_contrast(sec_raw, (bg,), dark_bg=is_dark, min_wcag=4.55)
    tertiary = _solve_oklch_for_contrast(ter_raw, (bg,), dark_bg=is_dark, min_wcag=4.55)
    secondary_scale = generate_tonal_scale(secondary)
    tertiary_scale = generate_tonal_scale(tertiary)

    # 4. 目标对比度二分反推：正文 ink 与次要文本 text_secondary
    ink_init = neutral_scale["50"] if is_dark else neutral_scale["950"]
    ink = _solve_oklch_for_contrast(ink_init, bg_pair, dark_bg=is_dark, min_wcag=4.55, min_lc=req_body_lc)

    sec_text_init = neutral_scale["300"] if is_dark else neutral_scale["700"]
    text_secondary = _solve_oklch_for_contrast(sec_text_init, bg_pair, dark_bg=is_dark, min_wcag=4.55, min_lc=60.0)

    muted_init = neutral_scale["400"] if is_dark else neutral_scale["500"]
    text_muted = _solve_oklch_for_contrast(muted_init, bg_pair, dark_bg=is_dark, min_wcag=4.55, min_lc=45.0)

    accent_fg = _solve_oklch_for_contrast(
        accent_scale["400"] if is_dark else accent_scale["600"],
        bg_pair,
        dark_bg=is_dark,
        min_wcag=4.55,
    )
    accent_soft = (
        nudge_away_from_tailwind(oklch_to_hex(0.28, eff_c * 0.42, sh))
        if is_dark
        else accent_scale["50"]
    )
    border_subtle = neutral_scale["700"] if is_dark else neutral_scale["200"]
    border_strong = neutral_scale["600"] if is_dark else neutral_scale["300"]
    focus_ring = _solve_oklch_for_contrast(
        accent_scale["300"] if is_dark else accent_scale["600"],
        (bg,),
        dark_bg=is_dark,
        min_wcag=3.2,
    )

    # 5. 四语义色 CVD 可分性校准（protanopia / deuteranopia 下 pass vs fail ΔE >= 12.0）
    sem_cvd, cvd_audit = _calibrate_semantic_cvd(
        is_dark=is_dark,
        bg_hexes=bg_pair,
        accent_hex=accent,
        min_de=12.0,
    )

    semantic: dict[str, str] = {
        "text_primary": ink,
        "text_secondary": text_secondary,
        "text_muted": text_muted,
        "border_subtle": border_subtle,
        "border_strong": border_strong,
        "accent_fg": accent_fg,
        "accent_soft": accent_soft,
        "pass": sem_cvd["pass"],
        "warn": sem_cvd["warn"],
        "fail": sem_cvd["fail"],
        "info": sem_cvd["info"],
        "success": sem_cvd["pass"],
        "warning": sem_cvd["warn"],
        "error": sem_cvd["fail"],
        "focus_ring": focus_ring,
    }

    series = [nudge_away_from_tailwind(c) for c in colorblind_safe_series(6, accent_hex=accent)]
    shadow_tint = nudge_away_from_tailwind(oklch_to_hex(0.14, 0.012, sh))
    sr, sg, sb = _parse_hex(shadow_tint)

    theme_name = (name or "").strip() or f"seed-{seed_norm.lstrip('#').lower()}-{scheme_key}-{pol_key}"
    body_lc = round(apca_contrast(ink, bg), 2)
    body_wcag = round(contrast_ratio(parse_hex(ink), parse_hex(bg)), 4)

    return {
        "name": theme_name,
        "palette_name": theme_name,
        "seed_hex": seed_norm,
        "scheme": scheme_key,
        "polarity": pol_key,
        "bg": bg,
        "surface": surface,
        "ink": ink,
        "accent": accent,
        "secondary": secondary,
        "tertiary": tertiary,
        "accent_scale": accent_scale,
        "secondary_scale": secondary_scale,
        "tertiary_scale": tertiary_scale,
        "neutral_scale": neutral_scale,
        "surfaces": surfaces,
        "semantic": semantic,
        "series": series,
        "shadow_tint": shadow_tint,
        "shadow_soft": f"0 12px 32px rgba({sr},{sg},{sb},{0.32 if is_dark else 0.14})",
        "shadow_elevated": f"0 24px 56px rgba({sr},{sg},{sb},{0.46 if is_dark else 0.22})",
        "apca_body_lc": body_lc,
        "wcag_body_ratio": body_wcag,
        "cvd_audit": cvd_audit,
    }


def resolve_theme(
    *,
    palette_name: str | None = None,
    theme_path: Path | None = None,
    font_style: str | None = None,
    saved_theme: str | None = None,
    default_palette: str | None = None,
    default_font: str | None = None,
    seed_hex: str | None = None,
    scheme: str = "tonal",
    polarity: str = "light",
) -> dict[str, Any] | None:
    """解析预设色板、外部 theme.json 或单种子动态色板，返回完整令牌字典（未指定则返回 None 保零入侵）。"""
    if seed_hex is not None:
        pal = generate_theme_from_seed(seed_hex, scheme=scheme, polarity=polarity)
        fs_key = str(font_style or default_font or "editorial-tech").strip().lower()
        if fs_key not in FONT_PRESETS:
            raise ValueError(f"未知字体预设 {fs_key!r}，可选：{', '.join(FONT_PRESETS)}")
        pal["font_style"] = fs_key
        pal["fonts"] = FONT_PRESETS[fs_key]
        return pal
    raw: dict[str, Any] = {}
    if theme_path is not None or saved_theme is not None:
        raw = json.loads(theme_path.read_text(encoding="utf-8-sig") if theme_path is not None else saved_theme)
        if not isinstance(raw, dict):
            raise ValueError("主题须为 JSON 对象。")
        for key in ("bg", "ink", "accent"):
            if key in raw:
                value = raw[key]
                if not isinstance(value, str) or not re.fullmatch(r"#?(?:[0-9a-fA-F]{3}){1,2}", value.strip()):
                    raise ValueError(f"主题 {key} 须为 #RGB 或 #RRGGBB。")
                raw[key] = "#" + value.strip().lstrip("#")
        if not isinstance(raw.get("palette", ""), str) or raw.get("polarity", "light") not in ("light", "dark"):
            raise ValueError("主题 palette 须为预设名，polarity 须为 light 或 dark。")
    if palette_name and theme_path is None:
        # 换色板时清除改稿内的旧色值，保留单独选择的字体。
        default_font = raw.get("font_style") or default_font
        raw = {}
    chosen_pal = (palette_name or raw.get("palette") or default_palette or "").strip().lower()
    if chosen_pal and chosen_pal not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {chosen_pal!r}，可选：{', '.join(ALL_PALETTES)}")
    if not chosen_pal and not raw and not font_style and not default_font:
        return None
    preset = ALL_PALETTES.get(chosen_pal, {})
    polarity = str(raw.get("polarity") or preset.get("polarity") or "light")
    bg = raw.get("bg") or preset.get("bg")
    ink = raw.get("ink") or preset.get("ink")
    accent = str(raw.get("accent") or preset.get("accent") or "#B84A27")
    pal = build_poster_palette(accent, polarity, bg_hex=bg, ink_hex=ink)
    fs_key = str(font_style or raw.get("font_style") or default_font or "editorial-tech").strip().lower()
    if fs_key not in FONT_PRESETS:
        raise ValueError(f"未知字体预设 {fs_key!r}，可选：{', '.join(FONT_PRESETS)}")
    pal["font_style"] = fs_key
    pal["fonts"] = FONT_PRESETS[fs_key]
    if chosen_pal:
        pal["palette_name"] = chosen_pal
    return pal


def build_base_css_tokens(theme: dict[str, Any] | None = None) -> str:
    """生成注入 <head> 的零副作用出版级光学排版、同心圆角与可选策展色板 CSS。"""
    fonts = (theme or {}).get("fonts") or FONT_PRESETS["editorial-tech"]
    lines = [
        f"--font-display:{fonts['display']};",
        f"--font-sans:{fonts['sans']};",
        f"--font-num:{fonts['num']};",
        "--r-outer:20px;--r-pad:14px;--r-inner:max(0px,calc(var(--r-outer) - var(--r-pad)));",
    ]
    if theme is not None:
        lines.append(f"--bg:{theme['bg']};--ink:{theme['ink']};--accent:{theme['accent']};")
        for k, v in theme["accent_scale"].items():
            lines.append(f"--accent-{k}:{v};")
        for k, v in theme["neutral_scale"].items():
            lines.append(f"--neutral-{k}:{v};")
        for k, v in theme["surfaces"].items():
            lines.append(f"--{k.replace('_', '-')}:{v};")
        for k, v in theme["semantic"].items():
            lines.append(f"--{k.replace('_', '-')}:{v};")
        lines.append(
            f"--shadow-tint:{theme['shadow_tint']};"
            f"--shadow-soft:{theme['shadow_soft']};"
            f"--shadow-elevated:{theme['shadow_elevated']};"
        )
    utility_css = (
        ":where([data-yf-poster]){font-kerning:normal;font-optical-sizing:auto;"
        "-webkit-font-smoothing:antialiased;}"
        ":where([data-yf-poster] h1,[data-yf-poster] h2,[data-yf-poster] h3){text-wrap:balance;}"
        ".num{font-family:var(--font-num);font-variant-numeric:tabular-nums;}"
        ".opt-list{list-style-position:outside;padding-left:1.1em;}"
        ".opt-quote{text-indent:-0.45em;}"
        ".r-concentric-wrap{border-radius:var(--r-outer);padding:var(--r-pad);}"
        ".r-concentric-inner{border-radius:var(--r-inner);}"
    )
    return f":root{{{''.join(lines)}}}{utility_css}"


def ensure_contrast_all(
    fg_hex: str,
    bg_hexes: tuple[str, ...],
    *,
    dark_bg: bool,
    min_ratio: float = 4.85,
) -> str:
    """沿 OKLCH 亮度轴微调前景色，确保对所有目标背景均满足 WCAG 对比度且零 Tailwind 原值。"""
    bgs = [parse_hex(b) for b in bg_hexes]
    cand = nudge_away_from_tailwind(fg_hex)
    if not bgs or min(contrast_ratio(parse_hex(cand), bg) for bg in bgs) >= min_ratio:
        return cand
    L, C, h = hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(34):
        L = max(0.04, min(0.97, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if min(contrast_ratio(parse_hex(trial), bg) for bg in bgs) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def ensure_contrast(fg_hex: str, bg_hex: str, *, dark_bg: bool, min_ratio: float = 4.65) -> str:
    """沿 OKLCH 亮度轴微调前景色，确保对目标背景满足 WCAG 对比度且零 Tailwind 原值。"""
    return ensure_contrast_all(fg_hex, (bg_hex,), dark_bg=dark_bg, min_ratio=min_ratio)


def build_mode_vars(mode_pal: dict[str, Any], *, is_dark: bool) -> dict[str, str]:
    """生成浅色/深色双模式安全 CSS 变量全集，覆盖所有离线审查台/工作台/指南页面所需令牌。"""
    surf1 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_1"])
    surf2 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_2"])
    surf3 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_3"])
    sem = mode_pal["semantic"]
    all_surfs = (surf1, surf2, surf3)

    fg = ensure_contrast_all(sem["text_primary"], all_surfs, dark_bg=is_dark, min_ratio=7.0)
    fg_sec = ensure_contrast_all(sem["text_secondary"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    fg_muted = ensure_contrast_all(sem["text_muted"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_fg = ensure_contrast_all(sem["accent_fg"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_btn_bg = nudge_away_from_tailwind(
        mode_pal["accent_scale"]["700"] if not is_dark else mode_pal["accent_scale"]["400"]
    )
    accent_btn_fg = ensure_contrast(
        "#FAF8F5" if not is_dark else "#141210",
        accent_btn_bg,
        dark_bg=not is_dark,
        min_ratio=4.85,
    )
    border_subtle = nudge_away_from_tailwind(sem["border_subtle"])
    border_strong = nudge_away_from_tailwind(sem["border_strong"])
    focus_ring = ensure_contrast(sem["focus_ring"], surf1, dark_bg=is_dark, min_ratio=3.5)

    pass_bg = nudge_away_from_tailwind(oklch_to_hex(0.24 if is_dark else 0.94, 0.035, 152.0))
    pass_fg = ensure_contrast(sem["success"], pass_bg, dark_bg=is_dark, min_ratio=4.85)
    warn_bg = nudge_away_from_tailwind(oklch_to_hex(0.26 if is_dark else 0.94, 0.045, 76.0))
    warn_fg = ensure_contrast(sem["warning"], warn_bg, dark_bg=is_dark, min_ratio=4.85)
    fail_bg = nudge_away_from_tailwind(oklch_to_hex(0.25 if is_dark else 0.94, 0.045, 25.0))
    fail_fg = ensure_contrast(sem["error"], fail_bg, dark_bg=is_dark, min_ratio=4.85)
    info_bg = nudge_away_from_tailwind(oklch_to_hex(0.25 if is_dark else 0.94, 0.030, 232.0))
    info_fg = ensure_contrast(sem["accent_fg"], info_bg, dark_bg=is_dark, min_ratio=4.85)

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
        "--dot-border": "rgba(255, 255, 255, 0.18)" if is_dark else border_strong,
        "--canvas-border": "rgba(255, 255, 255, 0.18)" if is_dark else border_subtle,
        "--focus-ring": focus_ring,
        "--pass-bg": pass_bg,
        "--pass-fg": pass_fg,
        "--warn-bg": warn_bg,
        "--warn-fg": warn_fg,
        "--fail-bg": fail_bg,
        "--fail-fg": fail_fg,
        "--info-bg": info_bg,
        "--info-fg": info_fg,
        "--shadow": mode_pal["shadow_soft"],
    }


def _apply_mat3(mat: tuple[tuple[float, float, float], ...], lr: float, lg: float, lb: float) -> tuple[float, float, float]:
    return (
        mat[0][0] * lr + mat[0][1] * lg + mat[0][2] * lb,
        mat[1][0] * lr + mat[1][1] * lg + mat[1][2] * lb,
        mat[2][0] * lr + mat[2][1] * lg + mat[2][2] * lb,
    )


def simulate_cvd(hex_str: str, mode: str, *, severity: float = 1.0) -> str:
    """基于 Brettel 1997 / Viénot 1999 线性 sRGB 锥体模型仿真四类色觉缺陷，返回大写 #RRGGBB。"""
    mode_key = str(mode or "").strip().lower()
    if mode_key not in CVD_MODES:
        raise ValueError(f"未知色觉缺陷模式 {mode!r}，可选：{', '.join(CVD_MODES)}")
    sev = max(0.0, min(1.0, float(severity)))
    r, g, b = _parse_hex(hex_str)
    if sev == 0.0:
        return f"#{r:02X}{g:02X}{b:02X}"

    lr, lg, lb = _srgb_to_lin(r / 255.0), _srgb_to_lin(g / 255.0), _srgb_to_lin(b / 255.0)
    if mode_key == "protanopia":
        sr, sg, sb = _apply_mat3(_CVD_PROTAN_MAT, lr, lg, lb)
    elif mode_key == "deuteranopia":
        sr, sg, sb = _apply_mat3(_CVD_DEUTAN_MAT, lr, lg, lb)
    elif mode_key == "tritanopia":
        # 按等能白与 S 轴分离平面法向量点积符号切换双半平面投影矩阵
        dot = _CVD_TRITAN_NORMAL[0] * lr + _CVD_TRITAN_NORMAL[1] * lg + _CVD_TRITAN_NORMAL[2] * lb
        mat = _CVD_TRITAN_PLANE1 if dot >= 0.0 else _CVD_TRITAN_PLANE2
        sr, sg, sb = _apply_mat3(mat, lr, lg, lb)
    else:
        # 全色盲：Rec.709 线性亮度灰度投影
        y = 0.2126 * lr + 0.7152 * lg + 0.0722 * lb
        sr, sg, sb = y, y, y

    out_r = max(0.0, min(1.0, lr + (sr - lr) * sev))
    out_g = max(0.0, min(1.0, lg + (sg - lg) * sev))
    out_b = max(0.0, min(1.0, lb + (sb - lb) * sev))
    rr, gg, bb = (round(_lin_to_srgb(v) * 255.0) for v in (out_r, out_g, out_b))
    return f"#{rr:02X}{gg:02X}{bb:02X}"


def _hex_to_cie_lab(hex_str: str) -> tuple[float, float, float]:
    """将 #RRGGBB 转换为 D65 标准照明体下的 CIE L*a*b* 坐标。"""
    r, g, b = _parse_hex(hex_str)
    lr, lg, lb = _srgb_to_lin(r / 255.0), _srgb_to_lin(g / 255.0), _srgb_to_lin(b / 255.0)
    x = 0.4124564 * lr + 0.3575761 * lg + 0.1804375 * lb
    y = 0.2126729 * lr + 0.7151522 * lg + 0.0721750 * lb
    z = 0.0193339 * lr + 0.1191920 * lg + 0.9503041 * lb

    def _f(t: float) -> float:
        return math.cbrt(t) if t > 0.008856451679035631 else (7.787037037037037 * t + 16.0 / 116.0)

    fx, fy, fz = _f(x / 0.95047), _f(y / 1.00000), _f(z / 1.08883)
    return 116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)


def delta_e_lab(hex1: str, hex2: str) -> float:
    """计算两色在 D65 CIE L*a*b* 空间的欧氏色差 ΔE76（保留 2 位小数）。"""
    L1, a1, b1 = _hex_to_cie_lab(hex1)
    L2, a2, b2 = _hex_to_cie_lab(hex2)
    return round(math.sqrt((L1 - L2) ** 2 + (a1 - a2) ** 2 + (b1 - b2) ** 2), 2)


def audit_palette_cvd(
    palette_or_colors: str | dict[str, str] | list[str],
    *,
    min_delta_e: float = 10.0,
) -> dict[str, Any]:
    """对策展色板或自定义颜色集合执行全 4 类色觉缺陷仿真与两两 ΔE 可分性审计。"""
    threshold = float(min_delta_e)
    colors: dict[str, str] = {}
    if isinstance(palette_or_colors, str):
        pal_name = palette_or_colors.strip().lower()
        theme = resolve_theme(palette_name=pal_name)
        assert theme is not None
        is_dark = theme["polarity"] == "dark"
        mode_vars = build_mode_vars(theme, is_dark=is_dark)
        colors = {
            "pass": format_hex(mode_vars["--pass-fg"]),
            "warn": format_hex(mode_vars["--warn-fg"]),
            "fail": format_hex(mode_vars["--fail-fg"]),
            "info": format_hex(mode_vars["--info-fg"]),
            "accent": format_hex(theme["accent"]),
        }
        source = f"palette:{pal_name}"
    elif isinstance(palette_or_colors, dict):
        colors = {str(k): format_hex(v) for k, v in palette_or_colors.items()}
        source = "custom-dict"
    elif isinstance(palette_or_colors, (list, tuple)):
        colors = {f"color_{idx + 1}": format_hex(v) for idx, v in enumerate(palette_or_colors)}
        source = "custom-list"
    else:
        raise TypeError("palette_or_colors 须为策展色板名、dict[role, hex] 或 list[hex]。")

    roles = list(colors.keys())
    modes_report: dict[str, Any] = {}
    for mode in CVD_MODES:
        simulated = {role: simulate_cvd(hex_val, mode) for role, hex_val in colors.items()}
        min_de: float | None = None
        min_pair: list[str] | None = None
        confusable_pairs: list[dict[str, Any]] = []
        for i in range(len(roles)):
            for j in range(i + 1, len(roles)):
                r1, r2 = roles[i], roles[j]
                de = delta_e_lab(simulated[r1], simulated[r2])
                if min_de is None or de < min_de:
                    min_de = de
                    min_pair = [r1, r2]
                if de < threshold:
                    confusable_pairs.append({
                        "pair": [r1, r2],
                        "orig": [colors[r1], colors[r2]],
                        "simulated": [simulated[r1], simulated[r2]],
                        "delta_e": de,
                    })
        modes_report[mode] = {
            "simulated": simulated,
            "min_delta_e": min_de if min_de is not None else 0.0,
            "min_pair": min_pair,
            "confusable_pairs": confusable_pairs,
            "ok": len(confusable_pairs) == 0,
        }

    # 主评估覆盖 3 种二色视；全色盲仅作灰度明度参考记录不误杀彩色色板
    overall_ok = all(modes_report[m]["ok"] for m in ("protanopia", "deuteranopia", "tritanopia"))
    return {
        "ok": overall_ok,
        "source": source,
        "min_delta_e_threshold": threshold,
        "colors": colors,
        "modes": modes_report,
        "svg_filter_matrices": {k: list(v) for k, v in _CVD_SVG_MATRICES.items()},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design OKLCH 色板、语义令牌、LaTeX xcolor、WCAG/APCA 与 CVD 色觉审计工具")
    parser.add_argument("--palette", default="warm-editorial", help="预设色板名")
    parser.add_argument("--accent", help="自定义品牌强调色 #RRGGBB（覆盖预设）")
    parser.add_argument("--seed", help="单种子色 #RGB/#RRGGBB，动态生成完整 OKLCH 主题与色阶")
    parser.add_argument("--scheme", choices=SEED_SCHEMES, default="tonal", help="配合 --seed 使用的和谐方案")
    parser.add_argument("--radix12", action="store_true", help="输出对标 Radix Colors 的 12 阶语义色阶 JSON（可配合 --seed 或 --palette）")
    parser.add_argument("--polarity", choices=("light", "dark"), default="light")
    parser.add_argument("--target-lc", type=float, default=75.0, help="配合 --seed 使用的正文目标 APCA |Lc|（默认 75.0）")
    parser.add_argument("--format", choices=("json", "css", "latex", "tokens"), default="json")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出")
    parser.add_argument("--contrast", nargs=2, metavar=("FG", "BG"), help="计算两个十六进制颜色的 WCAG 对比度")
    parser.add_argument("--large", action="store_true", help="配合 --contrast 使用大字/控件 3:1 门槛")
    parser.add_argument("--cvd", action="store_true", help="输出 Brettel/Viénot 色觉缺陷（CVD）仿真与可分性审计 JSON")
    parser.add_argument("--cvd-colors", help="配合 --cvd 使用逗号分隔的自定义颜色列表，如 \"#CC2222,#229944,#1F4E79\"")
    args = parser.parse_args(argv)

    if args.radix12:
        seed_val = args.seed or args.accent or ALL_PALETTES.get(args.palette, {}).get("accent", "#B84A27")
        radix_report = generate_radix_12_scale(seed_val, polarity=args.polarity)
        print(json.dumps(radix_report, ensure_ascii=False, indent=2))
        return 0

    if args.seed:
        theme = generate_theme_from_seed(
            args.seed,
            scheme=args.scheme,
            polarity=args.polarity,
            target_body_lc=args.target_lc,
        )
        if args.cvd or args.json or args.format == "json":
            print(json.dumps(theme, ensure_ascii=False, indent=2))
        elif args.format == "css":
            print(build_base_css_tokens(theme))
        elif args.format == "latex":
            print(export_latex_xcolor(theme))
        else:
            print(json.dumps(theme, ensure_ascii=False, indent=2))
        return 0

    if args.cvd:
        if args.cvd_colors:
            raw_list = [c.strip() for c in args.cvd_colors.split(",") if c.strip()]
            report = audit_palette_cvd(raw_list)
        elif args.accent:
            pal = build_poster_palette(args.accent, args.polarity)
            mv = build_mode_vars(pal, is_dark=(args.polarity == "dark"))
            report = audit_palette_cvd({
                "pass": mv["--pass-fg"],
                "warn": mv["--warn-fg"],
                "fail": mv["--fail-fg"],
                "info": mv["--info-fg"],
                "accent": pal["accent"],
            })
        else:
            report = audit_palette_cvd(args.palette)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0

    if args.contrast:
        res = check_wcag_contrast(args.contrast[0], args.contrast[1], large_text=args.large)
        res["apca"] = check_apca_contrast(
            args.contrast[0],
            args.contrast[1],
            min_lc=45.0 if args.large else 60.0,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["pass"] else 1

    if args.format == "tokens":
        accent = args.accent or ALL_PALETTES.get(args.palette, {}).get("accent", "#B84A27")
        print(json.dumps(build_semantic_tokens(accent), ensure_ascii=False, indent=2))
        return 0

    theme = build_poster_palette(args.accent, args.polarity) if args.accent else resolve_theme(palette_name=args.palette)
    assert theme is not None
    if args.format == "css":
        print(build_base_css_tokens(theme))
    elif args.format == "latex":
        print(export_latex_xcolor(theme))
    else:
        print(json.dumps(theme, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
