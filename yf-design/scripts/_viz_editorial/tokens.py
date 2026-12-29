"""yf-design 商业图表配色令牌解析、文本排印、防碰撞求解与页眉页脚原语。"""
from __future__ import annotations

from html import escape
import json
import math
import re
from typing import Any

from _common import has_cjk
from palette import (
    ALL_PALETTES,
    build_poster_palette,
    check_wcag_contrast,
    colorblind_safe_series,
    ensure_contrast,
    ensure_contrast_all,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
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
    "small_multiples",
    "marimekko",
    "fan_forecast",
    "bullet_target",
    "cohort_heatmap",
    "stacked_bar_100",
    "sparkline_table",
    "hex_tile_map",
    "treemap",
    "ridgeline",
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
    "small_multiples": "分面小多图（幽灵参照背景线 + 同轴可比微面板）",
    "marimekko": "变宽 100% 堆叠梅科图（列宽映射规模 + WCAG 自适应直标）",
    "fan_forecast": "预测置信扇形带折线图（历史实线 + 预测虚线 + 多层置信带）",
    "bullet_target": "高管 KPI 目标达成子弹图（三层定性背景带 + 实绩条 + 目标靶标线）",
    "cohort_heatmap": "留存三角 / 二维矩阵热力图（OKLCH 连续色阶 + 三角留空 + WCAG 反色）",
    "stacked_bar_100": "100% 构成水平/垂直堆叠条形图（自动归一化 + WCAG 百分比直标）",
    "sparkline_table": "Datawrapper 级高管评分卡表（迷你折线 + 比例条 + 双向增量条 + OKLCH 热力底色）",
    "hex_tile_map": "等面积六边形瓦片地图（内置中国 34 省 / 全球 24 经济体 / 自定义网格 + WCAG 反色）",
    "treemap": "Squarified 黄金纵横比矩形树图（嵌套分组 + 同族 OKLCH 色阶 + 防溢出直标）",
    "ridgeline": "分组核密度分布山脊图（纯 NumPy Silverman KDE + 立体遮挡叠层 + 均值竖标）",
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
    """按视觉像素宽度智能换行（兼容中英文混排，防止中文末行 1–3 字孤字撕裂词组）。"""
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
    # 防中文孤字：若末行仅有 1–3 个字符且上一行含中文停顿标点，则优先在标点处提前优雅断行
    if len(lines) >= 2 and len(lines[-1]) <= 3 and has_cjk(lines[-1]):
        prev = lines[-2]
        last = lines[-1]
        rebalanced = False
        for punct in ("，", "；", "：", "、"):
            pos = prev.rfind(punct)
            if pos >= 3:
                cand_prev = prev[: pos + 1].rstrip()
                cand_last = (prev[pos + 1 :].lstrip() + last).strip()
                if (
                    cand_prev
                    and _estimate_text_width(cand_prev, font_size) <= max_width_px
                    and _estimate_text_width(cand_last, font_size) <= max_width_px
                ):
                    lines[-2] = cand_prev
                    lines[-1] = cand_last
                    rebalanced = True
                    break
        if not rebalanced and len(prev) >= 6:
            shift = min(3, len(prev) - 4)
            cand_prev = prev[:-shift].rstrip()
            cand_last = (prev[-shift:] + last).strip()
            if _estimate_text_width(cand_last, font_size) <= max_width_px:
                lines[-2] = cand_prev
                lines[-1] = cand_last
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

    # 2. 强结论主标题（窄幅多图简报面板自动收敛字号防挤压折行）
    title = str(spec.get("title") or "数据洞察图表").strip()
    if width <= 640:
        title_fs = 19.5 if st == "ft" else 19.0
        title_lh = 26.0
    else:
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
    """将缓存的页脚文本模板渲染为位于画布底部的落款 SVG。"""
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


def _best_ink_on_bg(bg_hex: str) -> str:
    """按 WCAG 2.1 对比度在纯白与深墨之间自动择优，保证色块内文字清晰可读。"""
    white_r = check_wcag_contrast("#FFFFFF", bg_hex)["ratio"]
    dark_r = check_wcag_contrast("#14191F", bg_hex)["ratio"]
    return "#FFFFFF" if white_r >= dark_r else "#14191F"


def _interpolate_oklch(hex_a: str, hex_b: str, t: float) -> str:
    """在 OKLCH 空间对两色平滑插值，并自动规避 Tailwind 默认原值色。"""
    u = max(0.0, min(1.0, float(t)))
    la, ca, ha = hex_to_oklch(hex_a)
    lb, cb, hb = hex_to_oklch(hex_b)
    if ca < 0.008:
        ha = hb
    elif cb < 0.008:
        hb = ha
    dh = (hb - ha + 180.0) % 360.0 - 180.0
    h = (ha + dh * u) % 360.0
    L = la + (lb - la) * u
    C = ca + (cb - ca) * u
    return nudge_away_from_tailwind(oklch_to_hex(L, C, h))


def _render_wrapped_legend(
    items: list[tuple[str, str]],
    x_start: float,
    y_top: float,
    max_width: float,
    tokens: dict[str, Any],
) -> tuple[str, float]:
    """渲染自动换行的顶部色块横向图例，返回 (svg_markup, occupied_height)。"""
    if not items:
        return "", 0.0
    parts: list[str] = []
    cur_x = x_start
    cur_y = y_top
    row_h = 20.0
    rows = 1
    for name, color in items:
        item_w = 14.0 + _estimate_text_width(name, 11.5) + 18.0
        if cur_x > x_start and (cur_x - x_start) + item_w > max_width:
            cur_x = x_start
            cur_y += row_h
            rows += 1
        parts.append(
            f'<rect x="{cur_x:.1f}" y="{cur_y - 9.0:.1f}" width="10" height="10" rx="2.5" fill="{color}" />'
        )
        parts.append(
            f'<text x="{cur_x + 14.0:.1f}" y="{cur_y:.1f}" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">{escape(name)}</text>'
        )
        cur_x += item_w
    return "\n".join(parts), rows * row_h + 6.0


def _truncate_text_to_width(text: str, max_width_px: float, font_size: float) -> str:
    """按像素宽度安全截断文本并加省略号，杜绝单元格或矩形框内文字溢出。"""
    s = str(text or "").strip()
    if not s or max_width_px <= 6.0:
        return ""
    if _estimate_text_width(s, font_size) <= max_width_px:
        return s
    ell_w = _estimate_text_width("…", font_size)
    if max_width_px <= ell_w:
        return ""
    lo, hi = 0, len(s)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _estimate_text_width(s[:mid], font_size) + ell_w <= max_width_px:
            lo = mid
        else:
            hi = mid - 1
    return (s[:lo].rstrip() + "…") if lo > 0 else ""
