"""yf-design v5.3.0 商业与数据新闻级零 CDN SVG + Chromium 图表引擎（对标 FT / The Economist / McKinsey / Editorial）。"""
from __future__ import annotations

import argparse
from html import escape
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

from PIL import Image

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    configure_utf8_stdio,
    has_cjk,
    open_browser,
    read_json,
    write_json,
)
from palette import (
    ALL_PALETTES,
    build_poster_palette,
    check_wcag_contrast,
    colorblind_safe_series,
    ensure_contrast,
    ensure_contrast_all,
    nudge_away_from_tailwind,
    resolve_theme,
)

EDITORIAL_CHART_TYPES: tuple[str, ...] = (
    "story_line",
    "bar_ranked",
    "waterfall",
    "lollipop",
    "dumbbell_delta",
    "bump",
    "slope_story",
    "kpi_sparkgrid",
)

EDITORIAL_STYLES: dict[str, dict[str, Any]] = {
    "ft": {
        "label": "Financial Times 金融时报风",
        "desc": "暖鲑鱼粉纸底、顶左深墨短粗装饰条、酒红主焦与经典衬线大标",
        "bg": "#FFF1E5",
        "surface": "#FFF7F0",
        "ink": "#1D1D1B",
        "ink_sec": "#4D453F",
        "ink_muted": "#665E57",
        "grid": "#DFD3C8",
        "axis": "#A69B91",
        "top_bar": "#1D1D1B",
        "accent": "#990F3D",
        "series": ("#990F3D", "#0D7680", "#0F5499", "#B5651D", "#593380", "#2E7D32"),
        "pos": "#0D7680",
        "neg": "#990F3D",
        "muted_bar": "#D8C9BC",
        "font_title": "'Noto Serif SC', 'Source Han Serif SC', Georgia, 'Times New Roman', serif",
        "font_sans": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_num": "'Bahnschrift', 'DIN Alternate', 'Segoe UI', 'Noto Sans SC', sans-serif",
        "y_axis_side": "left",
    },
    "economist": {
        "label": "The Economist 经济学人风",
        "desc": "顶部通栏鲜红细线与标志鲜红矩形块、浅蓝灰编辑纸底与克制网格",
        "bg": "#F2F6F9",
        "surface": "#FFFFFF",
        "ink": "#14191F",
        "ink_sec": "#394652",
        "ink_muted": "#51606E",
        "grid": "#D3DFE8",
        "axis": "#8A9AA8",
        "top_bar": "#E3120B",
        "accent": "#076FA1",
        "series": ("#076FA1", "#E3120B", "#2E8B7A", "#8C6B4F", "#3D5A80", "#C05621"),
        "pos": "#2E8B7A",
        "neg": "#E3120B",
        "muted_bar": "#C5D4E0",
        "font_title": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_sans": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_num": "'Bahnschrift', 'DIN Alternate', 'Segoe UI', 'Noto Sans SC', sans-serif",
        "y_axis_side": "right",
    },
    "mckinsey": {
        "label": "McKinsey / BCG 咨询报告风",
        "desc": "纯净宣纸白底、权威深藏青主焦、湖蓝辅色与极高数据墨水比",
        "bg": "#FFFFFF",
        "surface": "#F7F9FB",
        "ink": "#101820",
        "ink_sec": "#364452",
        "ink_muted": "#52606D",
        "grid": "#E1E7ED",
        "axis": "#8C9AA8",
        "top_bar": "#0B3954",
        "accent": "#0B3954",
        "series": ("#0B3954", "#1C7C9C", "#5B8FB9", "#2B6E63", "#B55D3C", "#7A8794"),
        "pos": "#1C7C9C",
        "neg": "#B83B3B",
        "muted_bar": "#9EA8B3",
        "font_title": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_sans": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_num": "'Bahnschrift', 'DIN Alternate', 'Segoe UI', 'Noto Sans SC', sans-serif",
        "y_axis_side": "left",
    },
    "editorial": {
        "label": "Editorial OKLCH 策展双模式风",
        "desc": "无缝复用 palette.py 全套 10 套 OKLCH 策展色板，原生支持浅/深双模式高对比度",
        "default_palette": "editorial-slate",
        "font_title": "'Noto Serif SC', 'Source Han Serif SC', Georgia, serif",
        "font_sans": "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif",
        "font_num": "'Bahnschrift', 'DIN Alternate', 'Segoe UI', 'Noto Sans SC', sans-serif",
        "y_axis_side": "left",
    },
}

_CHART_META: dict[str, str] = {
    "story_line": "渐变面积 + 事件断点注释 + 右侧廊道防碰撞直标折线图",
    "bar_ranked": "圆角焦点排名水平/垂直条形图（含参考基准线）",
    "waterfall": "财务/指标正负增量拆解瀑布图（含虚线连接桥）",
    "lollipop": "极简棒棒糖图（低墨水噪音 + 焦点光环）",
    "dumbbell_delta": "前后对比哑铃增量图（含右侧对齐 Δ 增量列）",
    "bump": "多期排名变迁坡度图（三次贝塞尔曲线 + 排名徽章）",
    "slope_story": "两点对比斜率故事图（双侧垂直避碰标签）",
    "kpi_sparkgrid": "高管多指标迷你趋势网格（等宽数字 + 增量徽章 + 迷你面积图）",
}


def resolve_editorial_tokens(
    *,
    style: str = "ft",
    palette_name: str | None = None,
    theme_mode: str = "light",
) -> dict[str, Any]:
    """解析 4 套商业数据新闻视觉风格的完整色彩、对比度与排印令牌。"""
    st_key = (style or "ft").strip().lower()
    if st_key not in EDITORIAL_STYLES:
        raise ValueError(f"未知图表风格 {st_key!r}，可选：{', '.join(EDITORIAL_STYLES)}")
    mode = (theme_mode or "light").strip().lower()
    if mode not in ("light", "dark"):
        raise ValueError(f"未知 theme_mode {mode!r}，可选：light, dark")

    is_dark = mode == "dark"
    if st_key == "editorial":
        chosen_pal = (palette_name or EDITORIAL_STYLES["editorial"]["default_palette"]).strip().lower()
        if chosen_pal not in ALL_PALETTES:
            raise ValueError(f"未知策展色板 {chosen_pal!r}，可选：{', '.join(ALL_PALETTES)}")
        base_theme = resolve_theme(palette_name=chosen_pal)
        assert base_theme is not None
        if base_theme["polarity"] != mode:
            pal = build_poster_palette(base_theme["accent"], polarity=mode)
        else:
            pal = base_theme
        bg = nudge_away_from_tailwind(pal["surfaces"]["surface_1"])
        surface = nudge_away_from_tailwind(pal["surfaces"]["surface_2"])
        surfs = (bg, surface)
        sem = pal["semantic"]
        ink = ensure_contrast_all(sem["text_primary"], surfs, dark_bg=is_dark, min_ratio=7.0)
        ink_sec = ensure_contrast_all(sem["text_secondary"], surfs, dark_bg=is_dark, min_ratio=4.8)
        ink_muted = ensure_contrast_all(sem["text_muted"], surfs, dark_bg=is_dark, min_ratio=4.65)
        accent_raw = sem["accent_fg"] if is_dark else pal["accent"]
        accent = ensure_contrast_all(accent_raw, surfs, dark_bg=is_dark, min_ratio=4.65)
        pos = ensure_contrast_all(sem["success"], surfs, dark_bg=is_dark, min_ratio=4.65)
        neg = ensure_contrast_all(sem["error"], surfs, dark_bg=is_dark, min_ratio=4.65)
        grid = nudge_away_from_tailwind(sem["border_subtle"])
        axis = nudge_away_from_tailwind(sem["border_strong"])
        muted_bar = nudge_away_from_tailwind(pal["neutral_scale"]["700" if is_dark else "300"])
        raw_series = colorblind_safe_series(6, accent_hex=accent)
        series = tuple(
            ensure_contrast(c, bg, dark_bg=is_dark, min_ratio=3.5) for c in raw_series
        )
        badge_pos_bg = nudge_away_from_tailwind("#16352A" if is_dark else "#E6F4EE")
        badge_neg_bg = nudge_away_from_tailwind("#3D1B1D" if is_dark else "#FBE9E8")
        badge_pos_fg = ensure_contrast(pos, badge_pos_bg, dark_bg=is_dark, min_ratio=4.65)
        badge_neg_fg = ensure_contrast(neg, badge_neg_bg, dark_bg=is_dark, min_ratio=4.65)
        return {
            "style": "editorial",
            "palette_name": chosen_pal,
            "theme_mode": mode,
            "is_dark": is_dark,
            "bg": bg,
            "surface": surface,
            "ink": ink,
            "ink_sec": ink_sec,
            "ink_muted": ink_muted,
            "grid": grid,
            "axis": axis,
            "top_bar": accent,
            "accent": accent,
            "series": series,
            "pos": pos,
            "neg": neg,
            "muted_bar": muted_bar,
            "badge_pos_bg": badge_pos_bg,
            "badge_pos_fg": badge_pos_fg,
            "badge_neg_bg": badge_neg_bg,
            "badge_neg_fg": badge_neg_fg,
            "pill_bg": surface,
            "pill_border": axis,
            "tooltip_bg": "#F4F1EA" if is_dark else "#181B20",
            "tooltip_fg": "#181B20" if is_dark else "#F7F5F0",
            "font_title": EDITORIAL_STYLES["editorial"]["font_title"],
            "font_sans": EDITORIAL_STYLES["editorial"]["font_sans"],
            "font_num": EDITORIAL_STYLES["editorial"]["font_num"],
            "y_axis_side": "left",
        }

    st = EDITORIAL_STYLES[st_key]
    bg = st["bg"]
    surface = st["surface"]
    surfs = (bg, surface)
    ink = ensure_contrast_all(st["ink"], surfs, dark_bg=False, min_ratio=7.0)
    ink_sec = ensure_contrast_all(st["ink_sec"], surfs, dark_bg=False, min_ratio=4.8)
    ink_muted = ensure_contrast_all(st["ink_muted"], surfs, dark_bg=False, min_ratio=4.65)
    pos = st["pos"]
    neg = st["neg"]
    badge_pos_bg = "#E4F2EF" if st_key != "ft" else "#E6EFEF"
    badge_neg_bg = "#FCE8EC" if st_key == "ft" else "#FCE9E8"
    badge_pos_fg = ensure_contrast(pos, badge_pos_bg, dark_bg=False, min_ratio=4.65)
    badge_neg_fg = ensure_contrast(neg, badge_neg_bg, dark_bg=False, min_ratio=4.65)
    return {
        "style": st_key,
        "palette_name": palette_name or st_key,
        "theme_mode": "light",
        "is_dark": False,
        "bg": bg,
        "surface": surface,
        "ink": ink,
        "ink_sec": ink_sec,
        "ink_muted": ink_muted,
        "grid": st["grid"],
        "axis": st["axis"],
        "top_bar": st["top_bar"],
        "accent": st["accent"],
        "series": st["series"],
        "pos": pos,
        "neg": neg,
        "muted_bar": st["muted_bar"],
        "badge_pos_bg": badge_pos_bg,
        "badge_pos_fg": badge_pos_fg,
        "badge_neg_bg": badge_neg_bg,
        "badge_neg_fg": badge_neg_fg,
        "pill_bg": surface,
        "pill_border": st["grid"],
        "tooltip_bg": "#1D1D1B",
        "tooltip_fg": "#FFFDF9",
        "font_title": st["font_title"],
        "font_sans": st["font_sans"],
        "font_num": st["font_num"],
        "y_axis_side": st["y_axis_side"],
    }


def solve_label_collisions(
    target_ys: list[float],
    *,
    min_gap: float = 22.0,
    y_min: float = 0.0,
    y_max: float = 1000.0,
) -> list[float]:
    """垂直标签防碰撞最优求解器（PAVA 保序回归 + 边界钳位，严格保证相邻间距 >= min_gap 且留在 [y_min, y_max]）。"""
    n = len(target_ys)
    if n == 0:
        return []
    lo_bound = float(y_min)
    hi_bound = float(y_max)
    if hi_bound < lo_bound:
        lo_bound, hi_bound = hi_bound, lo_bound
    if n == 1:
        return [max(lo_bound, min(hi_bound, float(target_ys[0])))]

    span = hi_bound - lo_bound
    if span <= 0.0:
        return [lo_bound] * n

    eff_gap = float(min_gap)
    if eff_gap * (n - 1) > span:
        eff_gap = span / float(n - 1)

    order = sorted(range(n), key=lambda idx: (float(target_ys[idx]), idx))
    # 将 y_k >= y_{k-1} + eff_gap 转化为 u_k = y_k - k * eff_gap 的单调非降保序投影
    blocks: list[list[float]] = []  # [sum_val, count]
    for k, orig_idx in enumerate(order):
        u_val = float(target_ys[orig_idx]) - k * eff_gap
        blocks.append([u_val, 1.0])
        while len(blocks) >= 2 and (blocks[-2][0] / blocks[-2][1]) > (blocks[-1][0] / blocks[-1][1]):
            last = blocks.pop()
            blocks[-1][0] += last[0]
            blocks[-1][1] += last[1]

    u_max = hi_bound - (n - 1) * eff_gap
    solved_sorted: list[float] = []
    k = 0
    for b_sum, b_cnt in blocks:
        val = max(lo_bound, min(u_max, b_sum / b_cnt))
        cnt = int(round(b_cnt))
        for _ in range(cnt):
            solved_sorted.append(val + k * eff_gap)
            k += 1

    result = [0.0] * n
    for pos, orig_idx in enumerate(order):
        result[orig_idx] = round(solved_sorted[pos], 3)
    return result


def _estimate_text_width(text: str, font_size: float) -> float:
    """估算中英文混排 SVG 文本视觉宽度（像素），用于精准预留标签边距与防截断。"""
    total = 0.0
    for ch in str(text or ""):
        if has_cjk(ch):
            total += 1.02 * font_size
        elif ch.isupper():
            total += 0.68 * font_size
        elif ch in "mwMW@%":
            total += 0.82 * font_size
        elif ch in "ilIj1.,:;|! ":
            total += 0.34 * font_size
        else:
            total += 0.56 * font_size
    return total


def _infer_decimals(values: list[float], *, max_dec: int = 2) -> int:
    """根据同一序列或刻度组的数值精度推断统一小数位数，避免 61% 与 42.1% 混排。"""
    finite = [abs(float(v)) for v in values if math.isfinite(float(v))]
    if not finite:
        return 0
    if all(abs(v - round(v)) < 1e-6 for v in finite):
        return 0
    if max_dec >= 1 and all(abs(v * 10.0 - round(v * 10.0)) < 1e-5 for v in finite):
        return 1
    return min(max_dec, 2)


def _fmt_num(
    value: float,
    unit: str = "",
    *,
    signed: bool = False,
    decimals: int | None = None,
) -> str:
    """格式化等宽出版数值，负号采用真正排版减号 U+2212。"""
    v = float(value)
    if abs(v) < 1e-9:
        v = 0.0
    sign = ""
    if v < 0:
        sign = "\u2212"
    elif signed and v > 0:
        sign = "+"
    av = abs(v)
    if decimals is not None:
        if decimals <= 0:
            core = f"{int(round(av)):,}" if av >= 10000 else str(int(round(av)))
        else:
            core = f"{av:,.{decimals}f}" if av >= 10000 else f"{av:.{decimals}f}"
    elif abs(av - round(av)) < 1e-6:
        core = f"{int(round(av)):,}" if av >= 10000 else str(int(round(av)))
    elif av >= 100:
        core = f"{av:,.1f}".rstrip("0").rstrip(".") if av >= 10000 else f"{av:.1f}".rstrip("0").rstrip(".")
    else:
        core = f"{av:.2f}".rstrip("0").rstrip(".")
    u = str(unit or "")
    if not u:
        return f"{sign}{core}"
    if u in {"%", "‰", "°", "°C", "pp"}:
        return f"{sign}{core}{u}"
    if u in {"$", "¥", "€", "£"}:
        return f"{sign}{u}{core}"
    return f"{sign}{core} {u}"


def _nice_ticks(
    vmin: float,
    vmax: float,
    count: int = 5,
    *,
    include_zero: bool = False,
) -> tuple[float, float, list[float]]:
    """计算出版级整洁坐标轴刻度（1 / 2 / 2.5 / 5 × 10^n）。"""
    lo = float(vmin)
    hi = float(vmax)
    if include_zero:
        lo = min(0.0, lo)
        hi = max(0.0, hi)
    if hi < lo:
        lo, hi = hi, lo
    if abs(hi - lo) < 1e-9:
        pad = abs(hi) * 0.2 if abs(hi) > 1e-6 else 1.0
        lo = 0.0 if include_zero and hi >= 0 else lo - pad
        hi = hi + pad

    raw_range = hi - lo
    rough_step = raw_range / max(2, count - 1)
    mag = 10.0 ** math.floor(math.log10(rough_step))
    norm = rough_step / mag
    if norm <= 1.0:
        step = 1.0 * mag
    elif norm <= 2.0:
        step = 2.0 * mag
    elif norm <= 2.5:
        step = 2.5 * mag
    elif norm <= 5.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag

    nice_lo = math.floor(lo / step) * step
    nice_hi = math.ceil(hi / step) * step
    if include_zero and lo >= 0:
        nice_lo = 0.0
    ticks: list[float] = []
    cur = nice_lo
    guard = 0
    while cur <= nice_hi + step * 1e-6 and guard < 24:
        ticks.append(0.0 if abs(cur) < 1e-9 else round(cur, 6))
        cur += step
        guard += 1
    if len(ticks) < 2:
        ticks = [nice_lo, nice_hi]
    return ticks[0], ticks[-1], ticks


def _wrap_text(text: str, max_width_px: float, font_size: float) -> list[str]:
    """按视觉像素宽度智能换行（兼容中英文混排）。"""
    raw = str(text or "").strip()
    if not raw:
        return []
    if _estimate_text_width(raw, font_size) <= max_width_px:
        return [raw]
    lines: list[str] = []
    cur = ""
    tokens = re.findall(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]|\S+\s*|\s+", raw)
    for tok in tokens:
        cand = cur + tok
        if cur and _estimate_text_width(cand.rstrip(), font_size) > max_width_px:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
        else:
            cur = cand
    if cur.strip():
        lines.append(cur.rstrip())
    return lines or [raw]


def _render_subtitle_svg(
    subtitle: str,
    x: float,
    y: float,
    max_width: float,
    tokens: dict[str, Any],
    highlights: list[dict[str, str]] | None = None,
) -> tuple[str, float]:
    """渲染支持内联语义高亮词（**加粗高亮** 或 subtitle_highlights）的副标题。"""
    if not subtitle:
        return "", 0.0
    font_size = 14.5
    line_h = 22.0
    hl_map: dict[str, str] = {}
    if isinstance(highlights, list):
        for idx, item in enumerate(highlights):
            if isinstance(item, dict) and item.get("text"):
                col = item.get("color") or tokens["series"][idx % len(tokens["series"])]
                hl_map[str(item["text"])] = ensure_contrast(str(col), tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)

    clean_for_wrap = subtitle.replace("**", "")
    lines = _wrap_text(clean_for_wrap, max_width, font_size)

    # 支持 **关键词** 自动使用主色加粗高亮
    bold_terms = re.findall(r"\*\*([^*]+)\*\*", subtitle)
    for term in bold_terms:
        if term not in hl_map:
            hl_map[term] = ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)

    parts: list[str] = []
    for li, line in enumerate(lines):
        ly = y + li * line_h
        if not hl_map:
            parts.append(
                f'<text x="{x:.1f}" y="{ly:.1f}" fill="{tokens["ink_sec"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="{font_size}">{escape(line)}</text>'
            )
            continue
        pattern = "|".join(re.escape(k) for k in sorted(hl_map.keys(), key=len, reverse=True))
        spans: list[str] = []
        pos = 0
        for m in re.finditer(pattern, line):
            if m.start() > pos:
                spans.append(escape(line[pos : m.start()]))
            word = m.group(0)
            col = hl_map[word]
            spans.append(f'<tspan fill="{col}" font-weight="700">{escape(word)}</tspan>')
            pos = m.end()
        if pos < len(line):
            spans.append(escape(line[pos:]))
        parts.append(
            f'<text x="{x:.1f}" y="{ly:.1f}" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="{font_size}">{"".join(spans)}</text>'
        )
    return "\n".join(parts), len(lines) * line_h


def _render_header_and_footer(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    pad_x: float,
) -> tuple[str, float, str, float]:
    """构建四段式版面骨架的顶标装饰线、主副标题与底部来源/注释落款。"""
    st = tokens["style"]
    header_parts: list[str] = []
    cur_y = 22.0

    # 1. 风格化顶标装饰元素
    if st == "ft":
        header_parts.append(
            f'<rect x="{pad_x:.1f}" y="{cur_y:.1f}" width="64" height="5" fill="{tokens["top_bar"]}" />'
        )
        cur_y += 22.0
    elif st == "economist":
        header_parts.append(
            f'<rect x="0" y="0" width="{width}" height="2.5" fill="{tokens["top_bar"]}" />'
        )
        header_parts.append(
            f'<rect x="{pad_x:.1f}" y="2" width="44" height="14" fill="{tokens["top_bar"]}" />'
        )
        cur_y = 36.0
    elif st == "mckinsey":
        header_parts.append(
            f'<rect x="{pad_x:.1f}" y="{cur_y:.1f}" width="{width - 2 * pad_x:.1f}" height="2" fill="{tokens["top_bar"]}" />'
        )
        cur_y += 18.0
    else:
        header_parts.append(
            f'<rect x="{pad_x:.1f}" y="{cur_y:.1f}" width="48" height="4" rx="2" fill="{tokens["top_bar"]}" />'
        )
        cur_y += 20.0

    # 可选眉标 kicker
    kicker = str(spec.get("kicker") or "").strip()
    if kicker:
        k_col = ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        header_parts.append(
            f'<text x="{pad_x:.1f}" y="{cur_y + 10:.1f}" fill="{k_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700" '
            f'letter-spacing="0.08em">{escape(kicker.upper())}</text>'
        )
        cur_y += 22.0

    # 2. 强结论主标题
    title = str(spec.get("title") or "数据洞察图表").strip()
    title_fs = 23.0 if st == "ft" else 22.0
    title_lh = 31.0
    title_lines = _wrap_text(title, width - 2 * pad_x, title_fs)
    for li, line in enumerate(title_lines):
        ty = cur_y + 20.0 + li * title_lh
        header_parts.append(
            f'<text x="{pad_x:.1f}" y="{ty:.1f}" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_title"]}" font-size="{title_fs}" font-weight="700">{escape(line)}</text>'
        )
    cur_y += 20.0 + (len(title_lines) - 1) * title_lh + 14.0

    # 3. 解释性副标题
    subtitle = str(spec.get("subtitle") or "").strip()
    if subtitle:
        sub_svg, sub_h = _render_subtitle_svg(
            subtitle,
            pad_x,
            cur_y + 12.0,
            width - 2 * pad_x,
            tokens,
            spec.get("subtitle_highlights"),
        )
        header_parts.append(sub_svg)
        cur_y += sub_h + 14.0
    else:
        cur_y += 6.0

    # 4. 底部来源与注释落款（防重复前缀：杜绝「来源：数据来源：...」）
    source = str(spec.get("source") or "").strip()
    note = str(spec.get("note") or "").strip()
    footer_lines: list[str] = []
    if note:
        if re.match(r"^(?:Note\s*:|注\s*[:：])", note, re.IGNORECASE):
            footer_lines.append(note)
        else:
            footer_lines.append(f"注：{note}")
    if source:
        if re.match(r"^Source\s*:", source, re.IGNORECASE):
            footer_lines.append(source)
        else:
            clean_src = re.sub(r"^(?:数据)?来源\s*[:：]\s*", "", source).strip()
            footer_lines.append(f"来源：{clean_src}" if clean_src else source)
    footer_h = 24.0 + len(footer_lines) * 18.0 if footer_lines else 22.0

    footer_template = json.dumps(footer_lines, ensure_ascii=False)
    return "\n".join(header_parts), cur_y, footer_template, footer_h


def _finalize_footer(
    footer_template: str,
    tokens: dict[str, Any],
    width: int,
    height: int,
    pad_x: float,
    footer_h: float,
) -> str:
    footer_lines: list[str] = json.loads(footer_template)
    if not footer_lines:
        return ""
    rule_y = height - footer_h + 4.0
    parts = [
        f'<line x1="{pad_x:.1f}" y1="{rule_y:.1f}" x2="{width - pad_x:.1f}" y2="{rule_y:.1f}" '
        f'stroke="{tokens["grid"]}" stroke-width="1" />'
    ]
    for i, line in enumerate(footer_lines):
        ly = rule_y + 18.0 + i * 17.5
        parts.append(
            f'<text x="{pad_x:.1f}" y="{ly:.1f}" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5">{escape(line)}</text>'
        )
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 8 类商业与数据新闻图型绘制引擎
# ---------------------------------------------------------------------------

def _draw_story_line(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    x_labels = [str(v) for v in (spec.get("x") or [])]
    raw_series = spec.get("series") or []
    if not x_labels or not raw_series:
        raise ValueError("story_line 需要非空的 x 与 series。")
    unit = str(spec.get("unit") or "")
    y_zero = bool(spec.get("y_zero", False))
    annotations = spec.get("annotations") or []

    all_vals: list[float] = []
    series_list: list[dict[str, Any]] = []
    has_explicit_hl = any(bool(s.get("highlight")) for s in raw_series if isinstance(s, dict))
    for idx, s in enumerate(raw_series):
        vals = [float(v) for v in s.get("values", [])]
        if len(vals) != len(x_labels):
            raise ValueError(f"story_line 系列 {s.get('name', idx)!r} 长度与 x 不一致。")
        all_vals.extend(vals)
        is_hl = bool(s.get("highlight")) if has_explicit_hl else (idx == 0)
        col = str(s.get("color") or tokens["series"][idx % len(tokens["series"])])
        series_list.append({"name": str(s.get("name") or f"系列 {idx + 1}"), "values": vals, "highlight": is_hl, "color": col})

    y_lo, y_hi, y_ticks = _nice_ticks(min(all_vals), max(all_vals), count=5, include_zero=y_zero)
    y_tick_dec = _infer_decimals(y_ticks)

    # 动态预留右侧直标廊道宽度（165–205px，确保名称与最新值绝不裁切）
    max_end_w = max(
        _estimate_text_width(f"{s['name']}  {_fmt_num(s['values'][-1], unit)}", 12.5)
        for s in series_list
    )
    corridor_w = max(165.0, min(215.0, max_end_w + 26.0))
    max_ytick_w = max(_estimate_text_width(_fmt_num(t, unit, decimals=y_tick_dec), 11.5) for t in y_ticks)
    left_axis_w = max(48.0, min(88.0, max_ytick_w + 14.0))

    ann_headroom = 28.0 if annotations else 8.0
    px_left = pad_x + left_axis_w
    px_right = width - pad_x - corridor_w
    py_top = plot_top + ann_headroom
    py_bot = plot_top + plot_h - 32.0
    inner_x_pad = 16.0
    usable_w = max(80.0, (px_right - px_left) - 2 * inner_x_pad)

    def x_at(i: int) -> float:
        if len(x_labels) == 1:
            return px_left + (px_right - px_left) * 0.5
        return px_left + inner_x_pad + (i / float(len(x_labels) - 1)) * usable_w

    def y_at(v: float) -> float:
        ratio = (v - y_lo) / max(1e-9, y_hi - y_lo)
        return py_bot - ratio * (py_bot - py_top)

    defs: list[str] = []
    parts: list[str] = []

    # 水平网格线与 Y 轴刻度
    for tv in y_ticks:
        ty = y_at(tv)
        is_zero = abs(tv) < 1e-9
        stroke = tokens["axis"] if is_zero else tokens["grid"]
        sw = "1.4" if is_zero else "1"
        parts.append(
            f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
            f'stroke="{stroke}" stroke-width="{sw}" />'
        )
        parts.append(
            f'<text x="{px_left - 10:.1f}" y="{ty + 4:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(tv, unit, decimals=y_tick_dec))}</text>'
        )

    # X 轴刻度（智能稀疏，防止过密撞车）
    max_x_w = max(_estimate_text_width(lbl, 11.5) for lbl in x_labels) + 16.0
    max_ticks = max(2, int(usable_w // max(36.0, max_x_w)))
    step = max(1, math.ceil(len(x_labels) / max_ticks))
    shown_idxs = list(range(0, len(x_labels), step))
    if (len(x_labels) - 1) not in shown_idxs:
        if x_at(len(x_labels) - 1) - x_at(shown_idxs[-1]) >= max_x_w * 0.72:
            shown_idxs.append(len(x_labels) - 1)
    for i in shown_idxs:
        xi = x_at(i)
        parts.append(
            f'<line x1="{xi:.1f}" y1="{py_bot:.1f}" x2="{xi:.1f}" y2="{py_bot + 5:.1f}" '
            f'stroke="{tokens["axis"]}" stroke-width="1" />'
        )
        parts.append(
            f'<text x="{xi:.1f}" y="{py_bot + 20:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5">{escape(x_labels[i])}</text>'
        )

    # 事件断点注释（垂直虚线 + 顶部防重叠胶囊）
    used_ann_x: list[tuple[float, float]] = []
    for ai, ann in enumerate(annotations):
        if not isinstance(ann, dict):
            continue
        ax_key = str(ann.get("x", ""))
        if ax_key in x_labels:
            xi = x_at(x_labels.index(ax_key))
        else:
            try:
                xi = x_at(int(ann["x"]))
            except Exception:
                continue
        lbl = str(ann.get("label") or "").strip()
        parts.append(
            f'<line x1="{xi:.1f}" y1="{py_top - 4:.1f}" x2="{xi:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["axis"]}" stroke-width="1.2" stroke-dasharray="4 3" />'
        )
        if lbl:
            bw = _estimate_text_width(lbl, 11.0) + 16.0
            bx = max(px_left, min(px_right - bw, xi - bw * 0.5))
            by = py_top - 24.0
            for prev_l, prev_r in used_ann_x:
                if not (bx + bw + 4 < prev_l or bx > prev_r + 4):
                    by = py_top + 4.0
            used_ann_x.append((bx, bx + bw))
            parts.append(
                f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="20" rx="10" '
                f'fill="{tokens["pill_bg"]}" stroke="{tokens["pill_border"]}" stroke-width="1" />'
            )
            parts.append(
                f'<text x="{bx + bw * 0.5:.1f}" y="{by + 13.8:.1f}" text-anchor="middle" '
                f'fill="{tokens["ink_sec"]}" font-family="{tokens["font_sans"]}" font-size="11" font-weight="600">'
                f'{escape(lbl)}</text>'
            )

    # 渐变面积（主/焦点系列）+ 折线 + 节点
    area_drawn = False
    ordered_series = sorted(enumerate(series_list), key=lambda pair: (1 if pair[1]["highlight"] else 0, pair[0]))
    for orig_idx, s in ordered_series:
        pts = [(x_at(i), y_at(v)) for i, v in enumerate(s["values"])]
        path_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        col = s["color"]
        if (s["highlight"] or len(series_list) == 1) and not area_drawn:
            grad_id = f"storyAreaGrad_{orig_idx}"
            defs.append(
                f'<linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0%" stop-color="{col}" stop-opacity="0.22" />'
                f'<stop offset="100%" stop-color="{col}" stop-opacity="0.0" />'
                f"</linearGradient>"
            )
            area_d = f"{path_d} L {pts[-1][0]:.1f},{py_bot:.1f} L {pts[0][0]:.1f},{py_bot:.1f} Z"
            parts.append(f'<path d="{area_d}" fill="url(#{grad_id})" />')
            area_drawn = True

        sw = "3.2" if s["highlight"] else "2.2"
        op = "1" if s["highlight"] else "0.86"
        parts.append(
            f'<path d="{path_d}" fill="none" stroke="{col}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity="{op}" />'
        )
        for i, (px, py) in enumerate(pts):
            tip = escape(f"{s['name']} · {x_labels[i]}：{_fmt_num(s['values'][i], unit)}")
            r = "4.2" if (i == len(pts) - 1 and s["highlight"]) else ("3.5" if i == len(pts) - 1 else "2.8")
            fill_c = col if i == len(pts) - 1 else tokens["bg"]
            parts.append(
                f'<circle class="ed-mark" cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{fill_c}" '
                f'stroke="{col}" stroke-width="2" data-tip="{tip}" tabindex="0" />'
            )

    # 右侧直标廊道（垂直最小间距 22px 避碰）
    end_ys = [y_at(s["values"][-1]) for s in series_list]
    solved_ys = solve_label_collisions(end_ys, min_gap=22.0, y_min=py_top + 8.0, y_max=py_bot - 6.0)
    lbl_x = px_right + 14.0
    end_x = x_at(len(x_labels) - 1)
    for idx, s in enumerate(series_list):
        ey = end_ys[idx]
        sy = solved_ys[idx]
        col_txt = ensure_contrast(s["color"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        if abs(sy - ey) > 1.5 or (lbl_x - end_x) > 12.0:
            mid_x = end_x + (lbl_x - end_x) * 0.5
            parts.append(
                f'<path d="M {end_x + 5:.1f},{ey:.1f} L {mid_x:.1f},{ey:.1f} L {lbl_x - 4:.1f},{sy:.1f}" '
                f'fill="none" stroke="{s["color"]}" stroke-width="1.1" opacity="0.65" />'
            )
        val_txt = _fmt_num(s["values"][-1], unit)
        fw = "700" if s["highlight"] else "600"
        parts.append(
            f'<text x="{lbl_x:.1f}" y="{sy + 4:.1f}" fill="{col_txt}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">'
            f'{escape(s["name"])} <tspan font-family="{tokens["font_num"]}" font-weight="700">{escape(val_txt)}</tspan></text>'
        )

    return "\n".join(defs), "\n".join(parts)


def _draw_bar_ranked(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    labels = [str(v) for v in (spec.get("labels") or [])]
    values = [float(v) for v in (spec.get("values") or [])]
    if not labels or len(labels) != len(values):
        raise ValueError("bar_ranked 需要等长且非空的 labels 与 values。")
    unit = str(spec.get("unit") or "")
    orientation = str(spec.get("orientation") or "horizontal").strip().lower()
    sort_mode = str(spec.get("sort") or "desc").strip().lower()
    ref_line = spec.get("reference_line")

    rows = list(zip(labels, values))
    if sort_mode == "desc":
        rows.sort(key=lambda r: r[1], reverse=True)
    elif sort_mode == "asc":
        rows.sort(key=lambda r: r[1])

    hl_raw = spec.get("highlight")
    if hl_raw is None:
        max_v = max(v for _, v in rows)
        hl_set = {lbl for lbl, v in rows if v == max_v}
    elif isinstance(hl_raw, str):
        hl_set = {hl_raw}
    else:
        hl_set = {str(x) for x in hl_raw}

    all_v = [v for _, v in rows]
    if isinstance(ref_line, dict) and ref_line.get("value") is not None:
        all_v.append(float(ref_line["value"]))
    v_lo, v_hi, ticks = _nice_ticks(min(all_v), max(all_v), count=5, include_zero=True)
    parts: list[str] = []

    if orientation == "vertical":
        left_w = max(48.0, max(_estimate_text_width(_fmt_num(t, unit), 11.5) for t in ticks) + 14.0)
        px_left = pad_x + left_w
        px_right = width - pad_x - 12.0
        py_top = plot_top + 22.0
        py_bot = plot_top + plot_h - 40.0

        def y_at(v: float) -> float:
            return py_bot - ((v - v_lo) / max(1e-9, v_hi - v_lo)) * (py_bot - py_top)

        for t in ticks:
            ty = y_at(t)
            parts.append(
                f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
                f'stroke="{tokens["axis"] if abs(t) < 1e-9 else tokens["grid"]}" stroke-width="{1.3 if abs(t) < 1e-9 else 1}" />'
            )
            parts.append(
                f'<text x="{px_left - 8:.1f}" y="{ty + 4:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(t, unit))}</text>'
            )

        n = len(rows)
        slot_w = (px_right - px_left) / n
        bar_w = min(56.0, slot_w * 0.58)
        y0 = y_at(0.0)
        for i, (lbl, val) in enumerate(rows):
            cx = px_left + (i + 0.5) * slot_w
            bx = cx - bar_w * 0.5
            yv = y_at(val)
            by = min(y0, yv)
            bh = max(2.0, abs(y0 - yv))
            is_hl = lbl in hl_set
            fill = tokens["accent"] if is_hl else tokens["muted_bar"]
            tip = escape(f"{lbl}：{_fmt_num(val, unit)}")
            parts.append(
                f'<rect class="ed-mark" x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" '
                f'rx="4" fill="{fill}" data-tip="{tip}" tabindex="0" />'
            )
            lbl_y = by - 7.0 if val >= 0 else by + bh + 14.0
            val_col = ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5) if is_hl else tokens["ink_sec"]
            parts.append(
                f'<text x="{cx:.1f}" y="{lbl_y:.1f}" text-anchor="middle" fill="{val_col}" '
                f'font-family="{tokens["font_num"]}" font-size="12" font-weight="{"700" if is_hl else "600"}">'
                f'{escape(_fmt_num(val, unit))}</text>'
            )
            parts.append(
                f'<text x="{cx:.1f}" y="{py_bot + 20:.1f}" text-anchor="middle" fill="{tokens["ink"] if is_hl else tokens["ink_sec"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="{"700" if is_hl else "500"}">'
                f'{escape(lbl)}</text>'
            )

        if isinstance(ref_line, dict) and ref_line.get("value") is not None:
            rv = float(ref_line["value"])
            ry = y_at(rv)
            rlbl = str(ref_line.get("label") or _fmt_num(rv, unit))
            parts.append(
                f'<line x1="{px_left:.1f}" y1="{ry:.1f}" x2="{px_right:.1f}" y2="{ry:.1f}" '
                f'stroke="{tokens["neg"]}" stroke-width="1.5" stroke-dasharray="5 4" />'
            )
            parts.append(
                f'<text x="{px_right:.1f}" y="{ry - 6:.1f}" text-anchor="end" fill="{tokens["neg"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700">{escape(rlbl)}</text>'
            )
        return "", "\n".join(parts)

    # 水平排名条形图（默认）
    max_lbl_w = max(_estimate_text_width(lbl, 13.0) for lbl in labels)
    left_col_w = max(84.0, min(width * 0.34, max_lbl_w + 18.0))
    max_val_w = max(_estimate_text_width(_fmt_num(v, unit), 12.5) for _, v in rows)
    right_col_w = max(72.0, max_val_w + 20.0)

    px_left = pad_x + left_col_w
    px_right = width - pad_x - right_col_w
    py_top = plot_top + (26.0 if ref_line else 10.0)
    py_bot = plot_top + plot_h - 28.0

    def x_at(v: float) -> float:
        return px_left + ((v - v_lo) / max(1e-9, v_hi - v_lo)) * (px_right - px_left)

    for t in ticks:
        tx = x_at(t)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{py_top:.1f}" x2="{tx:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["axis"] if abs(t) < 1e-9 else tokens["grid"]}" stroke-width="{1.3 if abs(t) < 1e-9 else 1}" />'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{py_bot + 18:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(t, unit))}</text>'
        )

    n = len(rows)
    row_h = (py_bot - py_top) / max(1, n)
    bar_h = min(28.0, max(12.0, row_h * 0.56))
    x0 = x_at(0.0)
    val_dec = _infer_decimals([v for _, v in rows])
    ref_x: float | None = None
    ref_val: float | None = None
    if isinstance(ref_line, dict) and ref_line.get("value") is not None:
        ref_val = float(ref_line["value"])
        ref_x = x_at(ref_val)
        # 先画垂直参考虚线，确保层级位于柱条标签之下
        parts.append(
            f'<line x1="{ref_x:.1f}" y1="{py_top - 6:.1f}" x2="{ref_x:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["neg"]}" stroke-width="1.6" stroke-dasharray="5 4" />'
        )

    for i, (lbl, val) in enumerate(rows):
        cy = py_top + (i + 0.5) * row_h
        by = cy - bar_h * 0.5
        xv = x_at(val)
        bx = min(x0, xv)
        bw = max(3.0, abs(xv - x0))
        is_hl = lbl in hl_set
        fill = tokens["accent"] if is_hl else tokens["muted_bar"]
        val_txt = _fmt_num(val, unit, decimals=val_dec)
        tip = escape(f"{lbl}：{val_txt}")
        parts.append(
            f'<text x="{px_left - 12:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" '
            f'fill="{tokens["ink"] if is_hl else tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13" font-weight="{"700" if is_hl else "500"}">'
            f'{escape(lbl)}</text>'
        )
        parts.append(
            f'<rect class="ed-mark" x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" '
            f'rx="4" fill="{fill}" data-tip="{tip}" tabindex="0" />'
        )
        ext_x0 = bx + bw + 9.0
        ext_w = _estimate_text_width(val_txt, 12.5)
        hits_ref = ref_x is not None and (ext_x0 - 5.0 <= ref_x <= ext_x0 + ext_w + 5.0)
        if hits_ref and bw >= ext_w + 22.0:
            # 外部标签若与参考虚线相交且柱宽充裕，自动切为柱内右对齐并做 WCAG 对比度选色
            in_col = "#FFFFFF" if check_wcag_contrast("#FFFFFF", fill)["ratio"] >= 4.5 else tokens["ink"]
            parts.append(
                f'<text x="{bx + bw - 10:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{in_col}" '
                f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="700">'
                f'{escape(val_txt)}</text>'
            )
        else:
            val_col = ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5) if is_hl else tokens["ink_sec"]
            parts.append(
                f'<text x="{ext_x0:.1f}" y="{cy + 4.5:.1f}" text-anchor="start" fill="{val_col}" '
                f'paint-order="stroke" stroke="{tokens["bg"]}" stroke-width="5" stroke-linejoin="round" '
                f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="{"700" if is_hl else "600"}">'
                f'{escape(val_txt)}</text>'
            )

    if ref_x is not None and ref_val is not None and isinstance(ref_line, dict):
        rlbl = str(ref_line.get("label") or _fmt_num(ref_val, unit))
        pill_w = _estimate_text_width(rlbl, 11.0) + 16.0
        pill_x = max(px_left, min(width - pad_x - pill_w, ref_x - pill_w * 0.5))
        parts.append(
            f'<rect x="{pill_x:.1f}" y="{py_top - 24:.1f}" width="{pill_w:.1f}" height="19" rx="9.5" '
            f'fill="{tokens["pill_bg"]}" stroke="{tokens["neg"]}" stroke-width="1" />'
        )
        ref_txt_col = ensure_contrast(tokens["neg"], tokens["pill_bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        parts.append(
            f'<text x="{pill_x + pill_w * 0.5:.1f}" y="{py_top - 10.8:.1f}" text-anchor="middle" fill="{ref_txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="11" font-weight="700">{escape(rlbl)}</text>'
        )

    return "", "\n".join(parts)


def _draw_waterfall(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    raw_steps = spec.get("steps") or []
    if not raw_steps:
        raise ValueError("waterfall 需要非空的 steps。")
    unit = str(spec.get("unit") or "")

    computed: list[dict[str, Any]] = []
    running = 0.0
    extrema: list[float] = [0.0]
    for step in raw_steps:
        lbl = str(step.get("label") or "")
        kind = str(step.get("kind") or "delta").strip().lower()
        val = float(step.get("value", 0.0))
        if kind == "start":
            start_v, end_v = 0.0, val
            running = val
        elif kind == "total":
            target = val if "value" in step and step.get("value") is not None else running
            start_v, end_v = 0.0, target
            running = target
        else:
            start_v = running
            end_v = running + val
            running = end_v
        extrema.extend([start_v, end_v])
        computed.append(
            {"label": lbl, "kind": kind, "value": val, "start": start_v, "end": end_v, "running": running}
        )

    y_lo, y_hi, ticks = _nice_ticks(min(extrema), max(extrema), count=5, include_zero=True)
    # 留出柱顶/底直标净空
    y_span = max(1e-9, y_hi - y_lo)
    y_hi_pad = y_hi + y_span * 0.08
    y_lo_pad = y_lo - (y_span * 0.08 if y_lo < 0 else 0.0)

    left_w = max(52.0, max(_estimate_text_width(_fmt_num(t, unit), 11.5) for t in ticks) + 14.0)
    px_left = pad_x + left_w
    px_right = width - pad_x - 12.0
    py_top = plot_top + 16.0
    py_bot = plot_top + plot_h - 44.0

    def y_at(v: float) -> float:
        return py_bot - ((v - y_lo_pad) / max(1e-9, y_hi_pad - y_lo_pad)) * (py_bot - py_top)

    parts: list[str] = []
    for t in ticks:
        ty = y_at(t)
        is_z = abs(t) < 1e-9
        parts.append(
            f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
            f'stroke="{tokens["axis"] if is_z else tokens["grid"]}" stroke-width="{1.4 if is_z else 1}" />'
        )
        parts.append(
            f'<text x="{px_left - 8:.1f}" y="{ty + 4:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(t, unit))}</text>'
        )

    n = len(computed)
    slot_w = (px_right - px_left) / n
    bar_w = min(64.0, slot_w * 0.56)

    for i, item in enumerate(computed):
        cx = px_left + (i + 0.5) * slot_w
        bx = cx - bar_w * 0.5
        y_s = y_at(item["start"])
        y_e = y_at(item["end"])
        top_y = min(y_s, y_e)
        bh = max(3.0, abs(y_e - y_s))

        if item["kind"] in ("start", "total"):
            fill = tokens["accent"]
            txt_col = ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
            lbl_val = _fmt_num(item["end"], unit, signed=False)
        elif item["value"] >= 0:
            fill = tokens["pos"]
            txt_col = ensure_contrast(tokens["pos"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
            lbl_val = _fmt_num(item["value"], unit, signed=True)
        else:
            fill = tokens["neg"]
            txt_col = ensure_contrast(tokens["neg"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
            lbl_val = _fmt_num(item["value"], unit, signed=True)

        # 相邻柱水平虚线连接桥
        if i < n - 1:
            next_cx = px_left + (i + 1.5) * slot_w
            next_bx = next_cx - bar_w * 0.5
            bridge_y = y_e
            parts.append(
                f'<line x1="{bx + bar_w:.1f}" y1="{bridge_y:.1f}" x2="{next_bx:.1f}" y2="{bridge_y:.1f}" '
                f'stroke="{tokens["axis"]}" stroke-width="1.2" stroke-dasharray="3 3" />'
            )

        tip = escape(f"{item['label']}：{lbl_val}（累计 {_fmt_num(item['running'], unit)}）")
        parts.append(
            f'<rect class="ed-mark" x="{bx:.1f}" y="{top_y:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" '
            f'rx="3.5" fill="{fill}" data-tip="{tip}" tabindex="0" />'
        )
        val_y = top_y - 7.0 if (item["kind"] in ("start", "total") or item["value"] >= 0) else (top_y + bh + 14.5)
        parts.append(
            f'<text x="{cx:.1f}" y="{val_y:.1f}" text-anchor="middle" fill="{txt_col}" '
            f'font-family="{tokens["font_num"]}" font-size="12" font-weight="700">{escape(lbl_val)}</text>'
        )
        parts.append(
            f'<text x="{cx:.1f}" y="{py_bot + 21:.1f}" text-anchor="middle" '
            f'fill="{tokens["ink"] if item["kind"] in ("start", "total") else tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="12" '
            f'font-weight="{"700" if item["kind"] in ("start", "total") else "500"}">{escape(item["label"])}</text>'
        )

    return "", "\n".join(parts)


def _draw_lollipop(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    labels = [str(v) for v in (spec.get("labels") or [])]
    values = [float(v) for v in (spec.get("values") or [])]
    if not labels or len(labels) != len(values):
        raise ValueError("lollipop 需要等长且非空的 labels 与 values。")
    unit = str(spec.get("unit") or "")
    sort_mode = str(spec.get("sort") or "desc").strip().lower()

    rows = list(zip(labels, values))
    if sort_mode == "desc":
        rows.sort(key=lambda r: r[1], reverse=True)
    elif sort_mode == "asc":
        rows.sort(key=lambda r: r[1])

    hl_raw = spec.get("highlight")
    if hl_raw is None:
        max_v = max(v for _, v in rows)
        hl_set = {lbl for lbl, v in rows if v == max_v}
    elif isinstance(hl_raw, str):
        hl_set = {hl_raw}
    else:
        hl_set = {str(x) for x in hl_raw}

    v_lo, v_hi, ticks = _nice_ticks(min(values), max(values), count=5, include_zero=True)
    left_w = max(84.0, min(width * 0.34, max(_estimate_text_width(lbl, 13.0) for lbl in labels) + 18.0))
    right_w = max(76.0, max(_estimate_text_width(_fmt_num(v, unit), 12.5) for _, v in rows) + 24.0)
    px_left = pad_x + left_w
    px_right = width - pad_x - right_w
    py_top = plot_top + 10.0
    py_bot = plot_top + plot_h - 28.0

    def x_at(v: float) -> float:
        return px_left + ((v - v_lo) / max(1e-9, v_hi - v_lo)) * (px_right - px_left)

    parts: list[str] = []
    for t in ticks:
        tx = x_at(t)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{py_top:.1f}" x2="{tx:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["axis"] if abs(t) < 1e-9 else tokens["grid"]}" stroke-width="{1.3 if abs(t) < 1e-9 else 1}" />'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{py_bot + 18:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(t, unit))}</text>'
        )

    n = len(rows)
    row_h = (py_bot - py_top) / max(1, n)
    x0 = x_at(0.0)
    for i, (lbl, val) in enumerate(rows):
        cy = py_top + (i + 0.5) * row_h
        xv = x_at(val)
        is_hl = lbl in hl_set
        col = tokens["accent"] if is_hl else tokens["series"][1]
        stem_col = tokens["accent"] if is_hl else tokens["muted_bar"]
        tip = escape(f"{lbl}：{_fmt_num(val, unit)}")

        parts.append(
            f'<text x="{px_left - 12:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" '
            f'fill="{tokens["ink"] if is_hl else tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13" font-weight="{"700" if is_hl else "500"}">'
            f'{escape(lbl)}</text>'
        )
        parts.append(
            f'<line x1="{x0:.1f}" y1="{cy:.1f}" x2="{xv:.1f}" y2="{cy:.1f}" '
            f'stroke="{stem_col}" stroke-width="{"3.0" if is_hl else "2.2"}" stroke-linecap="round" />'
        )
        if is_hl:
            parts.append(f'<circle cx="{xv:.1f}" cy="{cy:.1f}" r="11.5" fill="{col}" opacity="0.18" />')
        parts.append(
            f'<circle class="ed-mark" cx="{xv:.1f}" cy="{cy:.1f}" r="{"7.0" if is_hl else "5.5"}" '
            f'fill="{col}" data-tip="{tip}" tabindex="0" />'
        )
        val_col = ensure_contrast(col, tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5) if is_hl else tokens["ink_sec"]
        parts.append(
            f'<text x="{xv + 14:.1f}" y="{cy + 4.5:.1f}" text-anchor="start" fill="{val_col}" '
            f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="{"700" if is_hl else "600"}">'
            f'{escape(_fmt_num(val, unit))}</text>'
        )
    return "", "\n".join(parts)


def _draw_dumbbell_delta(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    items = spec.get("items") or []
    if not items:
        raise ValueError("dumbbell_delta 需要非空的 items。")
    before_lbl = str(spec.get("before_label") or "改版前")
    after_lbl = str(spec.get("after_label") or "改版后")
    unit = str(spec.get("unit") or "")
    # 百分率指标的两期绝对差值默认采用百分点 pp（可用 delta_unit 显式覆盖）
    delta_unit = str(spec["delta_unit"]) if "delta_unit" in spec else ("pp" if unit == "%" else unit)

    all_v = [float(it["before"]) for it in items] + [float(it["after"]) for it in items]
    val_dec = _infer_decimals(all_v)
    v_lo, v_hi, ticks = _nice_ticks(min(all_v), max(all_v), count=5, include_zero=False)
    tick_dec = _infer_decimals(ticks)
    v_span = max(1e-9, v_hi - v_lo)
    # 两侧适当扩展留出起终点外侧直标空间
    x_lo = v_lo - v_span * 0.08
    x_hi = v_hi + v_span * 0.08

    left_w = max(84.0, min(width * 0.28, max(_estimate_text_width(str(it["label"]), 13.0) for it in items) + 18.0))
    delta_col_w = max(86.0, max(_estimate_text_width(_fmt_num(float(it["after"]) - float(it["before"]), delta_unit, signed=True, decimals=val_dec), 12.5) for it in items) + 28.0)
    px_left = pad_x + left_w
    px_right = width - pad_x - delta_col_w - 16.0
    py_top = plot_top + 32.0
    py_bot = plot_top + plot_h - 28.0

    def x_at(v: float) -> float:
        return px_left + ((v - x_lo) / max(1e-9, x_hi - x_lo)) * (px_right - px_left)

    parts: list[str] = []
    # 顶部双圆点图例（与最左刻度纵轴精确左对齐）+ 右侧 Δ 列标题
    leg_y = plot_top + 12.0
    leg_x = x_at(ticks[0]) if ticks else px_left
    parts.append(
        f'<circle cx="{leg_x + 5.5:.1f}" cy="{leg_y:.1f}" r="5.5" fill="{tokens["bg"]}" '
        f'stroke="{tokens["axis"]}" stroke-width="2.4" />'
    )
    parts.append(
        f'<text x="{leg_x + 17:.1f}" y="{leg_y + 4:.1f}" fill="{tokens["ink_sec"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="600">{escape(before_lbl)}</text>'
    )
    second_x = leg_x + 28.0 + _estimate_text_width(before_lbl, 12.0) + 16.0
    parts.append(f'<circle cx="{second_x:.1f}" cy="{leg_y:.1f}" r="5.5" fill="{tokens["accent"]}" />')
    parts.append(
        f'<text x="{second_x + 11:.1f}" y="{leg_y + 4:.1f}" fill="{tokens["ink"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="700">{escape(after_lbl)}</text>'
    )
    delta_x = width - pad_x
    parts.append(
        f'<text x="{delta_x:.1f}" y="{leg_y + 4:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="700">Δ 变化</text>'
    )

    for t in ticks:
        tx = x_at(t)
        if px_left <= tx <= px_right:
            parts.append(
                f'<line x1="{tx:.1f}" y1="{py_top:.1f}" x2="{tx:.1f}" y2="{py_bot:.1f}" '
                f'stroke="{tokens["grid"]}" stroke-width="1" />'
            )
            parts.append(
                f'<text x="{tx:.1f}" y="{py_bot + 18:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(t, unit, decimals=tick_dec))}</text>'
            )

    n = len(items)
    row_h = (py_bot - py_top) / max(1, n)
    for i, it in enumerate(items):
        lbl = str(it["label"])
        bv = float(it["before"])
        av = float(it["after"])
        delta = av - bv
        cy = py_top + (i + 0.5) * row_h
        xb, xa = x_at(bv), x_at(av)
        line_col = tokens["pos"] if delta >= 0 else tokens["neg"]
        b_txt = _fmt_num(bv, unit, decimals=val_dec)
        a_txt = _fmt_num(av, unit, decimals=val_dec)
        d_txt = _fmt_num(delta, delta_unit, signed=True, decimals=val_dec)
        tip = escape(
            f"{lbl}：{before_lbl} {b_txt} → {after_lbl} {a_txt}（Δ {d_txt}）"
        )

        # 轻量水平引导轨道
        parts.append(
            f'<line x1="{px_left:.1f}" y1="{cy:.1f}" x2="{px_right:.1f}" y2="{cy:.1f}" '
            f'stroke="{tokens["grid"]}" stroke-width="1" opacity="0.55" />'
        )
        parts.append(
            f'<text x="{px_left - 12:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13" font-weight="600">{escape(lbl)}</text>'
        )
        # 连接杠
        parts.append(
            f'<line class="ed-mark" x1="{xb:.1f}" y1="{cy:.1f}" x2="{xa:.1f}" y2="{cy:.1f}" '
            f'stroke="{line_col}" stroke-width="3.6" stroke-linecap="round" data-tip="{tip}" tabindex="0" />'
        )
        # 起点空心圆 & 终点实心主色圆
        parts.append(
            f'<circle class="ed-mark" cx="{xb:.1f}" cy="{cy:.1f}" r="6.0" fill="{tokens["bg"]}" '
            f'stroke="{tokens["axis"]}" stroke-width="2.4" data-tip="{tip}" />'
        )
        parts.append(
            f'<circle class="ed-mark" cx="{xa:.1f}" cy="{cy:.1f}" r="6.5" fill="{tokens["accent"]}" data-tip="{tip}" />'
        )

        # 起终点数值外侧避碰标注（值极接近时强制外侧错开，绝不压圆点）
        if abs(xa - xb) < 18.0:
            # 极接近时：左放较小/before，右放较大/after，距圆心留足 12px
            left_x = min(xb, xa) - 12.0
            right_x = max(xb, xa) + 12.0
            left_t, right_t = (b_txt, a_txt) if bv <= av else (a_txt, b_txt)
            left_c, right_c = (tokens["ink_muted"], tokens["ink"]) if bv <= av else (tokens["ink"], tokens["ink_muted"])
            parts.append(
                f'<text x="{left_x:.1f}" y="{cy + 4:.1f}" text-anchor="end" fill="{left_c}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(left_t)}</text>'
            )
            parts.append(
                f'<text x="{right_x:.1f}" y="{cy + 4:.1f}" text-anchor="start" fill="{right_c}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(right_t)}</text>'
            )
        else:
            b_anchor = "end" if xb <= xa else "start"
            b_dx = -11.0 if xb <= xa else 11.0
            a_anchor = "start" if xa >= xb else "end"
            a_dx = 11.0 if xa >= xb else -11.0
            parts.append(
                f'<text x="{xb + b_dx:.1f}" y="{cy + 4:.1f}" text-anchor="{b_anchor}" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(b_txt)}</text>'
            )
            parts.append(
                f'<text x="{xa + a_dx:.1f}" y="{cy + 4:.1f}" text-anchor="{a_anchor}" fill="{tokens["ink"]}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(a_txt)}</text>'
            )

        # 右侧专属对齐 Δ 增量列
        d_col = ensure_contrast(tokens["pos"] if delta > 0 else (tokens["neg"] if delta < 0 else tokens["ink_muted"]), tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        parts.append(
            f'<text x="{delta_x:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{d_col}" '
            f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="700">{escape(d_txt)}</text>'
        )

    return "", "\n".join(parts)


def _draw_bump(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    periods = [str(p) for p in (spec.get("periods") or [])]
    raw_series = spec.get("series") or []
    if len(periods) < 2 or not raw_series:
        raise ValueError("bump 需要至少 2 个 periods 与非空 series。")

    max_rank = max(int(r) for s in raw_series for r in s.get("ranks", []))
    has_hl = any(bool(s.get("highlight")) for s in raw_series if isinstance(s, dict))
    series_list = []
    for idx, s in enumerate(raw_series):
        ranks = [int(r) for r in s.get("ranks", [])]
        if len(ranks) != len(periods):
            raise ValueError(f"bump 系列 {s.get('name', idx)!r} 排名数与 periods 不一致。")
        is_hl = bool(s.get("highlight")) if has_hl else (idx < 2)
        col = str(s.get("color") or tokens["series"][idx % len(tokens["series"])])
        series_list.append({"name": str(s.get("name") or f"实体 {idx + 1}"), "ranks": ranks, "highlight": is_hl, "color": col})

    max_name_w = max(_estimate_text_width(s["name"], 12.5) for s in series_list)
    side_w = max(92.0, min(160.0, max_name_w + 22.0))
    px_left = pad_x + side_w
    px_right = width - pad_x - side_w
    py_top = plot_top + 32.0
    py_bot = plot_top + plot_h - 18.0

    def x_at(pi: int) -> float:
        return px_left + (pi / float(len(periods) - 1)) * (px_right - px_left)

    def y_at(rank: int) -> float:
        if max_rank <= 1:
            return (py_top + py_bot) * 0.5
        return py_top + ((rank - 1) / float(max_rank - 1)) * (py_bot - py_top)

    parts: list[str] = []
    # 周期标尺与细竖线
    for pi, p in enumerate(periods):
        xi = x_at(pi)
        parts.append(
            f'<line x1="{xi:.1f}" y1="{py_top - 6:.1f}" x2="{xi:.1f}" y2="{py_bot + 6:.1f}" '
            f'stroke="{tokens["grid"]}" stroke-width="1" stroke-dasharray="3 3" />'
        )
        parts.append(
            f'<text x="{xi:.1f}" y="{plot_top + 14:.1f}" text-anchor="middle" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="700">{escape(p)}</text>'
        )

    # 先画背景细线，再画焦点粗线
    ordered = sorted(enumerate(series_list), key=lambda pair: (1 if pair[1]["highlight"] else 0, pair[0]))
    for _, s in ordered:
        col = s["color"] if s["highlight"] else tokens["muted_bar"]
        sw = "3.6" if s["highlight"] else "2.0"
        op = "1" if s["highlight"] else "0.78"
        pts = [(x_at(i), y_at(r)) for i, r in enumerate(s["ranks"])]
        segs = [f"M {pts[0][0]:.1f},{pts[0][1]:.1f}"]
        for i in range(len(pts) - 1):
            x0, y0 = pts[i]
            x1, y1 = pts[i + 1]
            cx = (x0 + x1) * 0.5
            segs.append(f"C {cx:.1f},{y0:.1f} {cx:.1f},{y1:.1f} {x1:.1f},{y1:.1f}")
        parts.append(
            f'<path d="{" ".join(segs)}" fill="none" stroke="{col}" stroke-width="{sw}" '
            f'stroke-linecap="round" opacity="{op}" />'
        )
        for pi, (px, py) in enumerate(pts):
            rk = s["ranks"][pi]
            tip = escape(f"{s['name']} · {periods[pi]}：第 {rk} 名")
            if s["highlight"]:
                fill_c = col
                num_c = "#FFFFFF" if not tokens["is_dark"] else tokens["bg"]
                if check_wcag_contrast(num_c, fill_c)["ratio"] < 4.5:
                    num_c = "#141414" if check_wcag_contrast("#141414", fill_c)["ratio"] >= 4.5 else "#FFFFFF"
            else:
                fill_c = tokens["surface"]
                num_c = tokens["ink_sec"]
            r_rad = "11" if s["highlight"] else "9.5"
            parts.append(
                f'<circle class="ed-mark" cx="{px:.1f}" cy="{py:.1f}" r="{r_rad}" fill="{fill_c}" '
                f'stroke="{col}" stroke-width="2" data-tip="{tip}" tabindex="0" />'
            )
            parts.append(
                f'<text x="{px:.1f}" y="{py + 4:.1f}" text-anchor="middle" fill="{num_c}" '
                f'font-family="{tokens["font_num"]}" font-size="11" font-weight="700" pointer-events="none">{rk}</text>'
            )

    # 左右两侧实体名直标（经避碰确保绝不重叠）
    left_ys = solve_label_collisions([y_at(s["ranks"][0]) for s in series_list], min_gap=22.0, y_min=py_top, y_max=py_bot)
    right_ys = solve_label_collisions([y_at(s["ranks"][-1]) for s in series_list], min_gap=22.0, y_min=py_top, y_max=py_bot)
    for idx, s in enumerate(series_list):
        txt_col = (
            ensure_contrast(s["color"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
            if s["highlight"]
            else tokens["ink_muted"]
        )
        fw = "700" if s["highlight"] else "500"
        parts.append(
            f'<text x="{px_left - 18:.1f}" y="{left_ys[idx] + 4.5:.1f}" text-anchor="end" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">{escape(s["name"])}</text>'
        )
        parts.append(
            f'<text x="{px_right + 18:.1f}" y="{right_ys[idx] + 4.5:.1f}" text-anchor="start" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">{escape(s["name"])}</text>'
        )

    return "", "\n".join(parts)


def _draw_slope_story(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    items = spec.get("items") or []
    if not items:
        raise ValueError("slope_story 需要非空的 items。")
    left_p = str(spec.get("left_period") or "期初")
    right_p = str(spec.get("right_period") or "期末")
    unit = str(spec.get("unit") or "")

    vals = [float(it["left"]) for it in items] + [float(it["right"]) for it in items]
    val_dec = _infer_decimals(vals)
    v_lo, v_hi, _ = _nice_ticks(min(vals), max(vals), count=5, include_zero=False)

    max_l_w = max(_estimate_text_width(f"{it['label']}  {_fmt_num(float(it['left']), unit, decimals=val_dec)}", 12.5) for it in items)
    max_r_w = max(_estimate_text_width(f"{_fmt_num(float(it['right']), unit, decimals=val_dec)}  {it['label']}", 12.5) for it in items)
    left_side = max(140.0, min(width * 0.34, max_l_w + 26.0))
    right_side = max(140.0, min(width * 0.34, max_r_w + 26.0))
    x_l = pad_x + left_side
    x_r = width - pad_x - right_side
    py_top = plot_top + 34.0
    py_bot = plot_top + plot_h - 18.0

    def y_at(v: float) -> float:
        return py_bot - ((v - v_lo) / max(1e-9, v_hi - v_lo)) * (py_bot - py_top)

    parts: list[str] = []
    # 左右双垂直基准轴与期别标题
    for xp, p_lbl in ((x_l, left_p), (x_r, right_p)):
        parts.append(
            f'<line x1="{xp:.1f}" y1="{py_top - 6:.1f}" x2="{xp:.1f}" y2="{py_bot + 6:.1f}" '
            f'stroke="{tokens["axis"]}" stroke-width="1.4" />'
        )
        parts.append(
            f'<text x="{xp:.1f}" y="{plot_top + 15:.1f}" text-anchor="middle" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13.5" font-weight="700">{escape(p_lbl)}</text>'
        )

    raw_ly = [y_at(float(it["left"])) for it in items]
    raw_ry = [y_at(float(it["right"])) for it in items]
    solved_ly = solve_label_collisions(raw_ly, min_gap=22.0, y_min=py_top + 4.0, y_max=py_bot - 4.0)
    solved_ry = solve_label_collisions(raw_ry, min_gap=22.0, y_min=py_top + 4.0, y_max=py_bot - 4.0)

    has_hl = any(bool(it.get("highlight")) for it in items if isinstance(it, dict))
    ordered = sorted(enumerate(items), key=lambda pair: (1 if (bool(pair[1].get("highlight")) if has_hl else pair[0] == 0) else 0, pair[0]))

    for idx, it in ordered:
        is_hl = bool(it.get("highlight")) if has_hl else (idx == 0)
        lv, rv = float(it["left"]), float(it["right"])
        delta = rv - lv
        col = tokens["series"][idx % len(tokens["series"])] if is_hl else tokens["muted_bar"]
        txt_col = ensure_contrast(col, tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5) if is_hl else tokens["ink_sec"]
        ly, ry = raw_ly[idx], raw_ry[idx]
        sly, sry = solved_ly[idx], solved_ry[idx]
        tip = escape(
            f"{it['label']}：{left_p} {_fmt_num(lv, unit)} → {right_p} {_fmt_num(rv, unit)}（Δ {_fmt_num(delta, unit, signed=True)}）"
        )
        sw = "3.2" if is_hl else "1.8"
        parts.append(
            f'<line class="ed-mark" x1="{x_l:.1f}" y1="{ly:.1f}" x2="{x_r:.1f}" y2="{ry:.1f}" '
            f'stroke="{col}" stroke-width="{sw}" stroke-linecap="round" data-tip="{tip}" tabindex="0" />'
        )
        parts.append(f'<circle cx="{x_l:.1f}" cy="{ly:.1f}" r="{"5" if is_hl else "3.8"}" fill="{col}" />')
        parts.append(f'<circle cx="{x_r:.1f}" cy="{ry:.1f}" r="{"5" if is_hl else "3.8"}" fill="{col}" />')

        if abs(sly - ly) > 1.5:
            parts.append(
                f'<line x1="{x_l - 6:.1f}" y1="{ly:.1f}" x2="{x_l - 14:.1f}" y2="{sly:.1f}" '
                f'stroke="{col}" stroke-width="1" opacity="0.6" />'
            )
        if abs(sry - ry) > 1.5:
            parts.append(
                f'<line x1="{x_r + 6:.1f}" y1="{ry:.1f}" x2="{x_r + 14:.1f}" y2="{sry:.1f}" '
                f'stroke="{col}" stroke-width="1" opacity="0.6" />'
            )
        fw = "700" if is_hl else "500"
        parts.append(
            f'<text x="{x_l - 16:.1f}" y="{sly + 4.2:.1f}" text-anchor="end" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">'
            f'{escape(str(it["label"]))}  <tspan font-family="{tokens["font_num"]}" font-weight="700">{escape(_fmt_num(lv, unit, decimals=val_dec))}</tspan></text>'
        )
        parts.append(
            f'<text x="{x_r + 16:.1f}" y="{sry + 4.2:.1f}" text-anchor="start" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">'
            f'<tspan font-family="{tokens["font_num"]}" font-weight="700">{escape(_fmt_num(rv, unit, decimals=val_dec))}</tspan>  {escape(str(it["label"]))}</text>'
        )

    return "", "\n".join(parts)


def _draw_kpi_sparkgrid(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    cards = spec.get("cards") or []
    if not cards:
        raise ValueError("kpi_sparkgrid 需要非空的 cards。")
    cols = int(spec.get("cols") or (2 if len(cards) <= 4 else 3))
    cols = max(1, min(4, cols))
    rows_cnt = math.ceil(len(cards) / cols)
    gap = 16.0
    grid_w = width - 2 * pad_x
    card_w = (grid_w - gap * (cols - 1)) / cols
    card_h = (plot_h - gap * (rows_cnt - 1) - 12.0) / rows_cnt

    defs: list[str] = []
    parts: list[str] = []

    for idx, card in enumerate(cards):
        r = idx // cols
        c = idx % cols
        cx = pad_x + c * (card_w + gap)
        cy = plot_top + 6.0 + r * (card_h + gap)
        title = str(card.get("title") or f"指标 {idx + 1}")
        val_str = str(card.get("value") or "")
        delta_str = str(card.get("delta") or "")
        positive = card.get("positive")
        if positive is None:
            positive = not delta_str.strip().startswith(("-", "\u2212"))
        trend = [float(v) for v in (card.get("trend") or [])]

        tip = escape(f"{title}：{val_str}（{delta_str}）" if delta_str else f"{title}：{val_str}")
        parts.append(
            f'<rect class="ed-mark" x="{cx:.1f}" y="{cy:.1f}" width="{card_w:.1f}" height="{card_h:.1f}" '
            f'rx="10" fill="{tokens["surface"]}" stroke="{tokens["grid"]}" stroke-width="1.2" '
            f'data-tip="{tip}" tabindex="0" />'
        )
        # 顶部精致色条
        top_strip_col = tokens["accent"] if idx == 0 else (tokens["pos"] if positive else tokens["neg"])
        parts.append(
            f'<rect x="{cx + 16:.1f}" y="{cy:.1f}" width="36" height="3.5" rx="1.5" fill="{top_strip_col}" />'
        )

        # 标题
        parts.append(
            f'<text x="{cx + 18:.1f}" y="{cy + 28:.1f}" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13" font-weight="600">{escape(title)}</text>'
        )
        # 大号等宽主数字
        parts.append(
            f'<text x="{cx + 18:.1f}" y="{cy + 64:.1f}" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_num"]}" font-size="30" font-weight="700">{escape(val_str)}</text>'
        )
        # 增量胶囊徽章
        if delta_str:
            p_bg = tokens["badge_pos_bg"] if positive else tokens["badge_neg_bg"]
            p_fg = tokens["badge_pos_fg"] if positive else tokens["badge_neg_fg"]
            pw = _estimate_text_width(delta_str, 11.5) + 18.0
            px_b = cx + card_w - 18.0 - pw
            py_b = cy + 42.0
            parts.append(
                f'<rect x="{px_b:.1f}" y="{py_b:.1f}" width="{pw:.1f}" height="22" rx="11" fill="{p_bg}" />'
            )
            parts.append(
                f'<text x="{px_b + pw * 0.5:.1f}" y="{py_b + 14.8:.1f}" text-anchor="middle" fill="{p_fg}" '
                f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(delta_str)}</text>'
            )

        # 内嵌迷你渐变面积折线图
        if len(trend) >= 2:
            sx0 = cx + 18.0
            sx1 = cx + card_w - 18.0
            sy0 = cy + 82.0
            sy1 = cy + card_h - 16.0
            tmin, tmax = min(trend), max(trend)
            tspan = max(1e-9, tmax - tmin)
            pts = [
                (
                    sx0 + (i / float(len(trend) - 1)) * (sx1 - sx0),
                    sy1 - ((v - tmin) / tspan) * (sy1 - sy0),
                )
                for i, v in enumerate(trend)
            ]
            line_col = tokens["pos"] if positive else tokens["neg"]
            gid = f"kpiSparkGrad_{idx}"
            defs.append(
                f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
                f'<stop offset="0%" stop-color="{line_col}" stop-opacity="0.24" />'
                f'<stop offset="100%" stop-color="{line_col}" stop-opacity="0.0" />'
                f"</linearGradient>"
            )
            ld = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            ad = f"{ld} L {pts[-1][0]:.1f},{sy1:.1f} L {pts[0][0]:.1f},{sy1:.1f} Z"
            parts.append(f'<path d="{ad}" fill="url(#{gid})" />')
            parts.append(
                f'<path d="{ld}" fill="none" stroke="{line_col}" stroke-width="2.4" '
                f'stroke-linecap="round" stroke-linejoin="round" />'
            )
            parts.append(
                f'<circle cx="{pts[-1][0]:.1f}" cy="{pts[-1][1]:.1f}" r="4.2" fill="{line_col}" '
                f'stroke="{tokens["surface"]}" stroke-width="1.8" />'
            )

    return "\n".join(defs), "\n".join(parts)


def _default_plot_height(chart_type: str, spec: dict[str, Any]) -> int:
    if chart_type in ("bar_ranked", "lollipop"):
        n = len(spec.get("labels") or [])
        orientation = str(spec.get("orientation") or "horizontal").strip().lower()
        if orientation == "vertical":
            return 340
        return max(260, min(620, n * 44 + 52))
    if chart_type == "dumbbell_delta":
        n = len(spec.get("items") or [])
        return max(260, min(620, n * 48 + 72))
    if chart_type == "bump":
        n = len(spec.get("series") or [])
        return max(280, min(580, n * 58 + 72))
    if chart_type == "slope_story":
        n = len(spec.get("items") or [])
        return max(300, min(600, n * 44 + 80))
    if chart_type == "kpi_sparkgrid":
        cards = spec.get("cards") or []
        cols = int(spec.get("cols") or (2 if len(cards) <= 4 else 3))
        rows = max(1, math.ceil(len(cards) / max(1, cols)))
        return rows * 168 + max(0, rows - 1) * 16 + 20
    return 360


def render_editorial_svg(
    spec: dict[str, Any],
    *,
    style: str | None = None,
    palette_name: str | None = None,
    theme_mode: str = "light",
    width: int = 920,
    height: int | None = None,
) -> dict[str, Any]:
    """渲染独立纯净出版级矢量 SVG 图表并返回完整元信息字典。"""
    if not isinstance(spec, dict):
        raise ValueError("spec 须为字典对象。")
    chart_type = str(spec.get("type") or spec.get("chart_type") or "").strip().lower()
    if chart_type not in EDITORIAL_CHART_TYPES:
        raise ValueError(f"未知图表类型 {chart_type!r}，可选：{', '.join(EDITORIAL_CHART_TYPES)}")

    chosen_style = str(style or spec.get("style") or "ft").strip().lower()
    chosen_palette = palette_name or spec.get("palette")
    chosen_mode = str(theme_mode or spec.get("theme_mode") or "light").strip().lower()
    tokens = resolve_editorial_tokens(style=chosen_style, palette_name=chosen_palette, theme_mode=chosen_mode)

    w = max(560, int(width))
    pad_x = 34.0
    header_svg, plot_top, footer_tpl, footer_h = _render_header_and_footer(spec, tokens, w, pad_x)
    plot_h = float(_default_plot_height(chart_type, spec))
    if height is not None:
        h = max(int(plot_top + footer_h + 180), int(height))
        plot_h = h - plot_top - footer_h
    else:
        h = int(math.ceil(plot_top + plot_h + footer_h))

    draw_map = {
        "story_line": _draw_story_line,
        "bar_ranked": _draw_bar_ranked,
        "waterfall": _draw_waterfall,
        "lollipop": _draw_lollipop,
        "dumbbell_delta": _draw_dumbbell_delta,
        "bump": _draw_bump,
        "slope_story": _draw_slope_story,
        "kpi_sparkgrid": _draw_kpi_sparkgrid,
    }
    defs_svg, body_svg = draw_map[chart_type](spec, tokens, w, plot_top, plot_h, pad_x)
    footer_svg = _finalize_footer(footer_tpl, tokens, w, h, pad_x, footer_h)

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{escape(str(spec.get("title") or chart_type))}">\n'
        f"<defs>\n"
        f"<style>text{{font-variant-numeric:tabular-nums;}}.ed-mark{{cursor:pointer;}}</style>\n"
        f"{defs_svg}\n"
        f"</defs>\n"
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="{tokens["bg"]}" />\n'
        f"{header_svg}\n"
        f"{body_svg}\n"
        f"{footer_svg}\n"
        f"</svg>\n"
    )

    contrast_body = check_wcag_contrast(tokens["ink"], tokens["bg"])
    return {
        "svg": svg_text,
        "width": w,
        "height": h,
        "style": tokens["style"],
        "chart_type": chart_type,
        "meta": {
            "palette_name": tokens["palette_name"],
            "theme_mode": tokens["theme_mode"],
            "bg": tokens["bg"],
            "ink": tokens["ink"],
            "accent": tokens["accent"],
            "contrast_ratio": contrast_body["ratio"],
        },
    }


def _build_interactive_html(rendered: dict[str, Any], tokens: dict[str, Any], title: str) -> str:
    """构建零 CDN、通过 ui_audit 0 Error / 0 Warning 的原生 JS 悬停交互 HTML。"""
    scheme = "dark" if tokens["is_dark"] else "light"
    page_bg = tokens["bg"]
    fg = tokens["ink"]
    tip_bg = tokens["tooltip_bg"]
    tip_fg = tokens["tooltip_fg"]
    focus_col = ensure_contrast(tokens["accent"], page_bg, dark_bg=tokens["is_dark"], min_ratio=4.5)
    w = rendered["width"]
    safe_title = escape(title or "Editorial Chart")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{safe_title}</title>
<style>
:root {{
  color-scheme: {scheme};
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  font-size: 16px;
  line-height: 1.5;
  background-color: {page_bg};
  color: {fg};
  font-family: {tokens["font_sans"]};
}}
.stage {{
  max-width: {w + 48}px;
  margin: 0 auto;
  padding: 24px;
}}
.chart-frame {{
  width: 100%;
  overflow-x: auto;
}}
.chart-frame svg {{
  display: block;
  width: 100%;
  max-width: {w}px;
  height: auto;
  margin: 0 auto;
}}
.ed-mark:focus-visible {{
  outline: 2px solid {focus_col};
  outline-offset: 2px;
}}
#ed-tip {{
  position: fixed;
  z-index: 20;
  pointer-events: none;
  opacity: 0;
  padding: 8px 12px;
  border-radius: 6px;
  background-color: {tip_bg};
  color: {tip_fg};
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  max-width: 320px;
  transition: opacity 0.12s ease;
}}
#ed-tip.visible {{
  opacity: 1;
}}
@media (prefers-reduced-motion: reduce) {{
  #ed-tip {{
    transition: none;
  }}
}}
</style>
</head>
<body>
<main class="stage">
  <div class="chart-frame">
    {rendered["svg"]}
  </div>
</main>
<div id="ed-tip" role="status" aria-live="polite"></div>
<script>
(() => {{
  const tip = document.getElementById("ed-tip");
  if (!tip) return;
  const show = (el, x, y) => {{
    const text = el.getAttribute("data-tip");
    if (!text) return;
    tip.textContent = text;
    tip.classList.add("visible");
    const rect = tip.getBoundingClientRect();
    const left = Math.min(window.innerWidth - rect.width - 12, Math.max(12, x + 14));
    const top = Math.min(window.innerHeight - rect.height - 12, Math.max(12, y - rect.height - 12));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }};
  const hide = () => tip.classList.remove("visible");
  document.addEventListener("pointermove", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      show(target, e.clientX, e.clientY);
    }} else {{
      hide();
    }}
  }});
  document.addEventListener("focusin", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      const r = target.getBoundingClientRect();
      show(target, r.left + r.width / 2, r.top);
    }}
  }});
  document.addEventListener("focusout", hide);
}})();
</script>
</body>
</html>
"""


def _build_export_canvas_html(svg_text: str, width: int, height: int, bg: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>@page{{size:{width}px {height}px;margin:0;}}"
        f"html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background:{bg};}}"
        f"svg{{display:block;width:{width}px;height:{height}px;}}</style>"
        f"</head><body>{svg_text}</body></html>"
    )


def _artifact_path(out_base: Path, ext: str) -> Path:
    base = Path(out_base)
    if base.suffix.lower() in {".svg", ".png", ".pdf", ".html"}:
        return base.with_suffix(ext)
    return base.parent / f"{base.name}{ext}"


def render_editorial_chart(
    spec: dict[str, Any],
    out_base: Path,
    *,
    style: str | None = None,
    palette_name: str | None = None,
    theme_mode: str = "light",
    width: int = 920,
    height: int | None = None,
    formats: tuple[str, ...] = ("svg", "png", "pdf", "html"),
    scale: int = 3,
) -> dict[str, Any]:
    """一键导出出版级图表四件套（SVG / 300 DPI 超清 PNG / 等比矢量 PDF / 零 CDN 交互 HTML）。"""
    chosen_style = str(style or spec.get("style") or "ft").strip().lower()
    chosen_palette = palette_name or spec.get("palette")
    chosen_mode = str(theme_mode or spec.get("theme_mode") or "light").strip().lower()
    tokens = resolve_editorial_tokens(style=chosen_style, palette_name=chosen_palette, theme_mode=chosen_mode)

    rendered = render_editorial_svg(
        spec,
        style=chosen_style,
        palette_name=chosen_palette,
        theme_mode=chosen_mode,
        width=width,
        height=height,
    )
    out_base = Path(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    fmt_set = tuple(dict.fromkeys(str(f).strip().lower() for f in formats if str(f).strip()))
    outputs: dict[str, str] = {}

    if "svg" in fmt_set:
        svg_path = _artifact_path(out_base, ".svg")
        svg_path.write_text(rendered["svg"], encoding="utf-8")
        outputs["svg"] = str(svg_path)

    if "html" in fmt_set:
        html_path = _artifact_path(out_base, ".html")
        html_doc = _build_interactive_html(rendered, tokens, str(spec.get("title") or rendered["chart_type"]))
        html_path.write_text(html_doc, encoding="utf-8")
        outputs["html"] = str(html_path)

    if "png" in fmt_set or "pdf" in fmt_set:
        w = int(rendered["width"])
        h = int(rendered["height"])
        dpr = max(1, int(scale))
        export_html = _build_export_canvas_html(rendered["svg"], w, h, tokens["bg"])
        with open_browser() as browser:
            page = browser.new_page(
                viewport={"width": w, "height": h},
                offline=True,
                device_scale_factor=dpr,
            )
            try:
                page.set_content(export_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                if "png" in fmt_set:
                    png_path = _artifact_path(out_base, ".png")
                    raw_png = page.screenshot(type="png", full_page=False)
                    with Image.open(BytesIO(raw_png)) as im:
                        im.save(png_path, format="PNG", dpi=(300, 300))
                    outputs["png"] = str(png_path)
                if "pdf" in fmt_set:
                    pdf_path = _artifact_path(out_base, ".pdf")
                    page.pdf(
                        path=str(pdf_path),
                        width=f"{w}px",
                        height=f"{h}px",
                        print_background=True,
                        margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                    )
                    outputs["pdf"] = str(pdf_path)
            finally:
                page.close()

    return {
        "ok": True,
        "chart_type": rendered["chart_type"],
        "style": rendered["style"],
        "width": rendered["width"],
        "height": rendered["height"],
        "scale": int(scale),
        "outputs": outputs,
        "meta": rendered["meta"],
    }


def list_catalog() -> dict[str, Any]:
    """返回所有受支持的商业图型、视觉风格与 OKLCH 策展色板目录。"""
    return {
        "chart_types": [{"id": ct, "desc": _CHART_META[ct]} for ct in EDITORIAL_CHART_TYPES],
        "styles": [
            {"id": sid, "label": info["label"], "desc": info["desc"]}
            for sid, info in EDITORIAL_STYLES.items()
        ],
        "palettes": sorted(ALL_PALETTES.keys()),
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="viz_editorial.py",
        description="yf-design 商业与数据新闻级零 CDN SVG + Chromium 图表引擎（FT / Economist / McKinsey / Editorial）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出全部 8 类图型、4 套视觉风格与 10 套 OKLCH 色板")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出目录")

    p_render = sub.add_parser("render", help="按 JSON 规范渲染出版级图表并导出四件套")
    p_render.add_argument("spec", type=Path, help="图表数据与配置 JSON 文件路径")
    p_render.add_argument("--out", required=True, type=Path, help="输出基础路径（不含后缀或自动替换后缀）")
    p_render.add_argument("--style", choices=tuple(EDITORIAL_STYLES.keys()), default=None, help="视觉风格")
    p_render.add_argument("--palette", default=None, help="editorial 风格的 OKLCH 策展色板名")
    p_render.add_argument("--theme-mode", choices=("light", "dark"), default="light", help="浅/深模式")
    p_render.add_argument("--formats", default="svg,png,pdf,html", help="导出格式（逗号分隔：svg,png,pdf,html）")
    p_render.add_argument("--width", type=int, default=920, help="画布逻辑宽度（px）")
    p_render.add_argument("--height", type=int, default=None, help="可选画布逻辑高度（px）")
    p_render.add_argument("--scale", type=int, default=3, help="PNG 渲染倍频（默认 3x）")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出渲染结果")

    args = parser.parse_args(argv)
    if args.command == "list":
        cat = list_catalog()
        if args.json:
            print(json.dumps(cat, ensure_ascii=False, indent=2))
        else:
            print("图型列表：")
            for item in cat["chart_types"]:
                print(f"  - {item['id']:<16} {item['desc']}")
            print("视觉风格：")
            for item in cat["styles"]:
                print(f"  - {item['id']:<12} {item['label']} — {item['desc']}")
        return 0

    spec_obj = read_json(args.spec)
    fmts = tuple(f.strip().lower() for f in str(args.formats).split(",") if f.strip())
    res = render_editorial_chart(
        spec_obj,
        args.out,
        style=args.style,
        palette_name=args.palette,
        theme_mode=args.theme_mode,
        width=args.width,
        height=args.height,
        formats=fmts,
        scale=args.scale,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已生成 {res['style']} / {res['chart_type']} ({res['width']}x{res['height']}):")
        for k, v in res["outputs"].items():
            print(f"  [{k.upper()}] {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
