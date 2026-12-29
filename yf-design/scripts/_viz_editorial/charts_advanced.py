"""yf-design 8 类高阶商业与数据新闻 SVG 图表绘制引擎及瓦片地图/矩形树图布局原语。"""
from __future__ import annotations

from html import escape
import math
import re
from typing import Any

from palette import (
    colorblind_safe_series,
    ensure_contrast,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
)

from .tokens import (
    _best_ink_on_bg,
    _estimate_text_width,
    _fmt_num,
    _infer_decimals,
    _interpolate_oklch,
    _nice_ticks,
    _render_wrapped_legend,
    _truncate_text_to_width,
    solve_label_collisions,
)


def _draw_fan_forecast(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    x_labels = [str(v) for v in (spec.get("x") or spec.get("x_labels") or [])]
    raw_actual = spec.get("actual") or []
    raw_forecast = spec.get("forecast") or []
    raw_bands = spec.get("bands") or []
    if not x_labels or (not raw_actual and not raw_forecast):
        raise ValueError("fan_forecast 需要非空的 x 以及 actual / forecast。")

    n_x = len(x_labels)

    def _norm_opt_seq(seq: list[Any]) -> list[float | None]:
        out: list[float | None] = []
        for i in range(n_x):
            v = seq[i] if i < len(seq) else None
            out.append(None if v is None else float(v))
        return out

    actual = _norm_opt_seq(raw_actual)
    forecast = _norm_opt_seq(raw_forecast)
    bands: list[dict[str, Any]] = []
    all_vals: list[float] = [v for v in actual if v is not None] + [v for v in forecast if v is not None]
    for b_idx, b in enumerate(raw_bands):
        lo_seq = _norm_opt_seq(b.get("low") or [])
        hi_seq = _norm_opt_seq(b.get("high") or [])
        all_vals.extend(v for v in lo_seq if v is not None)
        all_vals.extend(v for v in hi_seq if v is not None)
        # 计算末端区间跨度以便按由宽到窄排序叠放
        span_end = 0.0
        for i in range(n_x - 1, -1, -1):
            if lo_seq[i] is not None and hi_seq[i] is not None:
                span_end = abs(hi_seq[i] - lo_seq[i])
                break
        bands.append({
            "label": str(b.get("label") or f"区间 {b_idx + 1}"),
            "low": lo_seq,
            "high": hi_seq,
            "span_end": span_end,
        })
    bands.sort(key=lambda b: b["span_end"], reverse=True)

    unit = str(spec.get("unit") or "")
    split_label = str(spec.get("split_label") or "预测起点").strip()
    val_dec = _infer_decimals(all_vals, max_dec=1)
    y_lo, y_hi, y_ticks = _nice_ticks(min(all_vals), max(all_vals), count=5, include_zero=bool(spec.get("y_zero", False)))
    tick_dec = _infer_decimals(y_ticks, max_dec=1)

    # 预估右侧廊道宽度
    end_f_idx = max((i for i, v in enumerate(forecast) if v is not None), default=n_x - 1)
    end_f_val = forecast[end_f_idx]
    corridor_entries: list[dict[str, Any]] = []
    if end_f_val is not None:
        corridor_entries.append({
            "val": end_f_val,
            "text": f"基准预测 {_fmt_num(end_f_val, unit, decimals=val_dec)}", "series": "基准预测",
            "color": ensure_contrast(tokens["accent"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5),
            "bold": True,
        })
    if bands:
        outer = bands[0]
        if outer["high"][end_f_idx] is not None and outer["low"][end_f_idx] is not None:
            hi_v = outer["high"][end_f_idx]
            lo_v = outer["low"][end_f_idx]
            assert hi_v is not None and lo_v is not None
            corridor_entries.append({
                "val": hi_v,
                "text": f"{outer['label']} 上界 {_fmt_num(hi_v, unit, decimals=val_dec)}", "series": outer["label"],
                "color": tokens["ink_sec"],
                "bold": False,
            })
            corridor_entries.append({
                "val": lo_v,
                "text": f"{outer['label']} 下界 {_fmt_num(lo_v, unit, decimals=val_dec)}", "series": outer["label"],
                "color": tokens["ink_muted"],
                "bold": False,
            })

    max_corr_w = max((_estimate_text_width(e["text"], 11.5) for e in corridor_entries), default=120.0)
    corridor_w = max(160.0, min(228.0, max_corr_w + 22.0))
    left_w = max(48.0, min(84.0, max(_estimate_text_width(_fmt_num(t, unit, decimals=tick_dec), 11.5) for t in y_ticks) + 14.0))

    px_left = pad_x + left_w
    px_right = width - pad_x - corridor_w
    py_top = plot_top + 28.0
    py_bot = plot_top + plot_h - 32.0
    inner_x = 14.0
    usable_w = max(80.0, (px_right - px_left) - 2 * inner_x)

    def x_at(i: int) -> float:
        if n_x == 1:
            return (px_left + px_right) * 0.5
        return px_left + inner_x + (i / float(n_x - 1)) * usable_w

    def y_at(v: float) -> float:
        return py_bot - ((v - y_lo) / max(1e-9, y_hi - y_lo)) * (py_bot - py_top)

    parts: list[str] = []
    # 水平网格线与 Y 刻度
    for tv in y_ticks:
        ty = y_at(tv)
        is_z = abs(tv) < 1e-9
        parts.append(
            f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
            f'stroke="{tokens["axis"] if is_z else tokens["grid"]}" stroke-width="{1.3 if is_z else 1}" />'
        )
        parts.append(
            f'<text x="{px_left - 8.0:.1f}" y="{ty + 4.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11.5">{escape(_fmt_num(tv, unit, decimals=tick_dec))}</text>'
        )

    # X 轴刻度
    max_x_w = max(_estimate_text_width(lbl, 11.5) for lbl in x_labels) + 14.0
    max_ticks = max(2, int(usable_w // max(36.0, max_x_w)))
    step = max(1, math.ceil(n_x / max_ticks))
    shown_idxs = list(range(0, n_x, step))
    if (n_x - 1) not in shown_idxs and x_at(n_x - 1) - x_at(shown_idxs[-1]) >= max_x_w * 0.68:
        shown_idxs.append(n_x - 1)
    for i in shown_idxs:
        xi = x_at(i)
        parts.append(
            f'<line x1="{xi:.1f}" y1="{py_bot:.1f}" x2="{xi:.1f}" y2="{py_bot + 5:.1f}" '
            f'stroke="{tokens["axis"]}" stroke-width="1" />'
        )
        parts.append(
            f'<text x="{xi:.1f}" y="{py_bot + 20.0:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5">{escape(x_labels[i])}</text>'
        )

    # 多层扇形置信带（由外向内透明度递增）
    fan_col = tokens["accent"]
    n_bands = len(bands)
    for b_idx, b in enumerate(bands):
        valid_idxs = [i for i in range(n_x) if b["low"][i] is not None and b["high"][i] is not None]
        if len(valid_idxs) < 2:
            continue
        upper_pts = [(x_at(i), y_at(float(b["high"][i]))) for i in valid_idxs]  # type: ignore[arg-type]
        lower_pts = [(x_at(i), y_at(float(b["low"][i]))) for i in reversed(valid_idxs)]  # type: ignore[arg-type]
        poly_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py in upper_pts + lower_pts) + " Z"
        frac = (b_idx + 1) / float(max(1, n_bands))
        op = 0.12 + 0.24 * frac
        tip = escape(
            f"{b['label']} 置信区间（{x_labels[valid_idxs[-1]]}）："
            f"{_fmt_num(float(b['low'][valid_idxs[-1]]), unit, decimals=val_dec)} – "
            f"{_fmt_num(float(b['high'][valid_idxs[-1]]), unit, decimals=val_dec)}"
        )
        parts.append(
            f'<path class="ed-mark fan-band" data-series="{escape(b["label"])}" d="{poly_d}" fill="{fan_col}" fill-opacity="{op:.2f}" '
            f'data-tip="{tip}" tabindex="0" />'
        )

    # 预测起点垂直虚线 + 顶部胶囊标签
    split_idxs = [i for i, v in enumerate(actual) if v is not None]
    split_idx = split_idxs[-1] if split_idxs else next((i for i, v in enumerate(forecast) if v is not None), 0)
    sx = x_at(split_idx)
    parts.append(
        f'<line class="fan-split-line" x1="{sx:.1f}" y1="{py_top - 4.0:.1f}" x2="{sx:.1f}" y2="{py_bot:.1f}" '
        f'stroke="{tokens["axis"]}" stroke-width="1.3" stroke-dasharray="4 3" />'
    )
    if split_label:
        pill_w = _estimate_text_width(split_label, 11.0) + 18.0
        pill_x = max(px_left, min(px_right - pill_w, sx - pill_w * 0.5))
        pill_y = py_top - 24.0
        parts.append(
            f'<rect class="fan-split-pill" x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="20" rx="10" '
            f'fill="{tokens["pill_bg"]}" stroke="{tokens["pill_border"]}" stroke-width="1" />'
        )
        parts.append(
            f'<text x="{pill_x + pill_w * 0.5:.1f}" y="{pill_y + 13.8:.1f}" text-anchor="middle" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11" font-weight="700">{escape(split_label)}</text>'
        )

    # 历史实测实线
    act_pts = [(i, x_at(i), y_at(v)) for i, v in enumerate(actual) if v is not None]
    if len(act_pts) >= 2:
        act_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for _, px, py in act_pts)
        parts.append(
            f'<path class="fan-actual" data-series="历史实测" d="{act_d}" fill="none" stroke="{tokens["ink"]}" stroke-width="2.8" '
            f'stroke-linecap="round" stroke-linejoin="round" />'
        )
    for i, px, py in act_pts:
        tip = escape(f"历史实测 · {x_labels[i]}：{_fmt_num(float(actual[i]), unit, decimals=val_dec)}")  # type: ignore[arg-type]
        parts.append(
            f'<circle class="ed-mark" data-series="历史实测" cx="{px:.1f}" cy="{py:.1f}" r="3.2" fill="{tokens["bg"]}" '
            f'stroke="{tokens["ink"]}" stroke-width="2" data-tip="{tip}" tabindex="0" />'
        )

    # 预测中位虚线
    fc_pts = [(i, x_at(i), y_at(v)) for i, v in enumerate(forecast) if v is not None]
    if len(fc_pts) >= 2:
        fc_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for _, px, py in fc_pts)
        parts.append(
            f'<path class="fan-forecast" data-series="基准预测" d="{fc_d}" fill="none" stroke="{fan_col}" stroke-width="2.6" '
            f'stroke-dasharray="6 4" stroke-linecap="round" stroke-linejoin="round" />'
        )
    for i, px, py in fc_pts:
        is_end = i == fc_pts[-1][0]
        tip = escape(f"基准预测 · {x_labels[i]}：{_fmt_num(float(forecast[i]), unit, decimals=val_dec)}")  # type: ignore[arg-type]
        parts.append(
            f'<circle class="ed-mark" data-series="基准预测" cx="{px:.1f}" cy="{py:.1f}" r="{"4.2" if is_end else "2.8"}" '
            f'fill="{fan_col if is_end else tokens["bg"]}" stroke="{fan_col}" stroke-width="2" '
            f'data-tip="{tip}" tabindex="0" />'
        )

    # 右侧廊道直标（防碰撞）
    if corridor_entries:
        raw_ys = [y_at(e["val"]) for e in corridor_entries]
        solved_ys = solve_label_collisions(raw_ys, min_gap=22.0, y_min=py_top + 8.0, y_max=py_bot - 6.0)
        lbl_x = px_right + 12.0
        end_x = x_at(end_f_idx)
        for entry, ey, sy in zip(corridor_entries, raw_ys, solved_ys):
            parts.append(
                f'<path class="ed-series-line" data-series="{escape(str(entry.get("series") or "基准预测"))}" d="M {end_x + 4.0:.1f},{ey:.1f} L {(end_x + lbl_x) * 0.5:.1f},{ey:.1f} L {lbl_x - 4.0:.1f},{sy:.1f}" '
                f'fill="none" stroke="{tokens["axis"]}" stroke-width="1" opacity="0.6" />'
            )
            parts.append(
                f'<text class="ed-mark" data-series="{escape(str(entry.get("series") or "基准预测"))}" tabindex="0" x="{lbl_x:.1f}" y="{sy + 4.0:.1f}" fill="{entry["color"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="{"700" if entry["bold"] else "600"}">'
                f'{escape(entry["text"])}</text>'
            )

    return "", "\n".join(parts)


def _draw_bullet_target(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    items = spec.get("items") or []
    if not items:
        raise ValueError("bullet_target 需要非空的 items。")
    default_unit = str(spec.get("unit") or "")

    # 三层定性背景带（差→良→优，自动适配浅/深色）
    if tokens["is_dark"]:
        band_poor = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.35)
        band_good = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.58)
        band_best = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.78)
    else:
        band_poor = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.42)
        band_good = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.66)
        band_best = _interpolate_oklch(tokens["axis"], tokens["bg"], 0.84)

    is_compact = width <= 600
    lbl_fs = 12.5 if is_compact else 13.0
    left_w = (
        max(74.0, min(width * 0.22, max(_estimate_text_width(str(it.get("label") or ""), lbl_fs) for it in items) + 12.0))
        if is_compact
        else max(92.0, min(width * 0.28, max(_estimate_text_width(str(it.get("label") or ""), lbl_fs) for it in items) + 18.0))
    )
    right_col_w = 104.0 if is_compact else 136.0
    px_left = pad_x + left_w
    px_right = width - pad_x - right_col_w - (8.0 if is_compact else 14.0)
    py_top = plot_top + 36.0
    py_bot = plot_top + plot_h - 14.0

    parts: list[str] = []
    # 顶部清晰图例（左对齐至内容左缘 pad_x，补充未达标警示说明）
    leg_y = plot_top + 14.0
    lx = pad_x
    parts.append(f'<rect x="{lx:.1f}" y="{leg_y - 6.0:.1f}" width="14" height="8" rx="2" fill="{tokens["accent"]}" />')
    parts.append(
        f'<text x="{lx + 18.0:.1f}" y="{leg_y + 2.0:.1f}" fill="{tokens["ink_sec"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">达标</text>'
    )
    lx += 48.0
    parts.append(f'<rect x="{lx:.1f}" y="{leg_y - 6.0:.1f}" width="14" height="8" rx="2" fill="{tokens["neg"]}" />')
    parts.append(
        f'<text x="{lx + 18.0:.1f}" y="{leg_y + 2.0:.1f}" fill="{tokens["ink_sec"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">未达标</text>'
    )
    lx += 60.0
    parts.append(
        f'<line x1="{lx:.1f}" y1="{leg_y - 8.0:.1f}" x2="{lx:.1f}" y2="{leg_y + 4.0:.1f}" '
        f'stroke="{tokens["ink"]}" stroke-width="3" stroke-linecap="round" />'
    )
    parts.append(
        f'<text x="{lx + 7.0:.1f}" y="{leg_y + 2.0:.1f}" fill="{tokens["ink_sec"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">目标</text>'
    )
    lx += 40.0
    for bi, bcol in enumerate((band_poor, band_good, band_best)):
        parts.append(f'<rect x="{lx + bi * 10.0:.1f}" y="{leg_y - 6.5:.1f}" width="9" height="9" fill="{bcol}" />')
    parts.append(
        f'<text x="{lx + 34.0:.1f}" y="{leg_y + 2.0:.1f}" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11">差/良/优</text>'
    )

    # 右侧双列表头
    val_col_x = width - pad_x - (44.0 if is_compact else 62.0)
    pct_col_x = width - pad_x
    parts.append(
        f'<text x="{val_col_x:.1f}" y="{leg_y + 2.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700">实绩</text>'
    )
    parts.append(
        f'<text x="{pct_col_x:.1f}" y="{leg_y + 2.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700">达成率</text>'
    )

    n = len(items)
    raw_row_h = (py_bot - py_top) / max(1, n)
    row_h = min(raw_row_h, 68.0) if is_compact else raw_row_h
    extra_top_pad = max(0.0, ((py_bot - py_top) - row_h * n) * 0.35)
    band_h = min(32.0, max(18.0, row_h * 0.52))
    bar_h = max(8.5, band_h * 0.44)
    track_w = max(80.0, px_right - px_left)

    for idx, it in enumerate(items):
        lbl = str(it.get("label") or f"指标 {idx + 1}")
        actual = float(it.get("actual", 0.0))
        target = float(it.get("target", 0.0))
        u = str(it.get("unit") if it.get("unit") is not None else default_unit)
        raw_ranges = [float(v) for v in (it.get("ranges") or [target * 0.6, target * 0.85, max(target * 1.2, actual * 1.1, 1.0)])]
        while len(raw_ranges) < 3:
            raw_ranges.append(raw_ranges[-1] * 1.25 if raw_ranges else 100.0)
        r_poor, r_good, r_max = sorted(raw_ranges[:3])
        scale_max = max(r_max, actual, target, 1e-6)

        cy = py_top + extra_top_pad + (idx + 0.5) * row_h - 4.0
        band_y = cy - band_h * 0.5
        bar_y = cy - bar_h * 0.5

        def x_at(v: float, _max: float = scale_max) -> float:
            return px_left + max(0.0, min(1.0, v / _max)) * track_w

        # 左侧指标名
        parts.append(
            f'<text x="{px_left - 10.0:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="{lbl_fs}" font-weight="600">{escape(lbl)}</text>'
        )

        # 三层阶梯定性背景带（由外到内：优/满分 -> 良 -> 差）
        for r_val, b_col, cls_name in (
            (r_max, band_best, "bullet-band-best"),
            (r_good, band_good, "bullet-band-good"),
            (r_poor, band_poor, "bullet-band-poor"),
        ):
            bw = max(2.0, x_at(r_val) - px_left)
            parts.append(
                f'<rect class="{cls_name}" x="{px_left:.1f}" y="{band_y:.1f}" width="{bw:.1f}" height="{band_h:.1f}" '
                f'rx="2.5" fill="{b_col}" />'
            )

        # 实绩条
        met = actual >= target
        act_col = tokens["accent"] if met else tokens["neg"]
        act_w = max(2.0, x_at(actual) - px_left)
        attain = (actual / target * 100.0) if abs(target) > 1e-9 else 0.0
        attain_txt = f"{attain:.0f}%" if abs(target) > 1e-9 else "—"
        act_txt = _fmt_num(actual, u)
        tgt_txt = _fmt_num(target, u)
        tip = escape(f"{lbl}：实绩 {act_txt} / 目标 {tgt_txt}（达成率 {attain_txt}）")
        parts.append(
            f'<rect class="ed-mark bullet-actual" x="{px_left:.1f}" y="{bar_y:.1f}" width="{act_w:.1f}" height="{bar_h:.1f}" '
            f'rx="2" fill="{act_col}" data-tip="{tip}" tabindex="0" />'
        )

        # 高对比目标垂直靶标线（高出背景带上下各 3px）
        tx = x_at(target)
        parts.append(
            f'<line class="bullet-target-line" x1="{tx:.1f}" y1="{band_y - 3.0:.1f}" x2="{tx:.1f}" y2="{band_y + band_h + 3.0:.1f}" '
            f'stroke="{tokens["ink"]}" stroke-width="3.2" stroke-linecap="round" />'
        )

        # 轻量微刻度（0 与满分，保证 A4 半栏印刷可读下限 >= 10.5px）
        parts.append(
            f'<text x="{px_left:.1f}" y="{band_y + band_h + 13.5:.1f}" text-anchor="start" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="10.5">0</text>'
        )
        parts.append(
            f'<text x="{x_at(r_max):.1f}" y="{band_y + band_h + 13.5:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="10.5">{escape(_fmt_num(r_max, u))}</text>'
        )

        # 右侧双列对齐：实绩值 + 目标达成率
        num_fs = 12.0 if is_compact else 12.5
        parts.append(
            f'<text x="{val_col_x:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_num"]}" font-size="{num_fs}" font-weight="700">{escape(act_txt)}</text>'
        )
        rate_col = ensure_contrast(tokens["pos"] if met else tokens["neg"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        parts.append(
            f'<text x="{pct_col_x:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{rate_col}" '
            f'font-family="{tokens["font_num"]}" font-size="{num_fs}" font-weight="700">{escape(attain_txt)}</text>'
        )

    return "", "\n".join(parts)


def _draw_cohort_heatmap(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    row_labels = [str(r) for r in (spec.get("rows") or [])]
    col_labels = [str(c) for c in (spec.get("cols") or [])]
    raw_vals = spec.get("values") or []
    if not row_labels or not col_labels or not raw_vals:
        raise ValueError("cohort_heatmap 需要非空的 rows、cols 与 values。")
    unit = str(spec.get("unit") if spec.get("unit") is not None else "%")

    finite_vals: list[float] = []
    for r_idx in range(len(row_labels)):
        row = raw_vals[r_idx] if r_idx < len(raw_vals) else []
        for c_idx in range(len(col_labels)):
            v = row[c_idx] if c_idx < len(row) else None
            if v is not None:
                fv = float(v)
                if math.isfinite(fv):
                    finite_vals.append(fv)
    if not finite_vals:
        raise ValueError("cohort_heatmap 缺少有效数值单元格。")

    vmin = float(spec["vmin"]) if spec.get("vmin") is not None else min(finite_vals)
    vmax = float(spec["vmax"]) if spec.get("vmax") is not None else max(finite_vals)
    if abs(vmax - vmin) < 1e-9:
        vmax = vmin + 1.0
    val_dec = _infer_decimals(finite_vals, max_dec=1)

    # OKLCH 主题连续单色阶两端色
    acc_L, acc_C, acc_h = hex_to_oklch(tokens["accent"])
    if tokens["is_dark"]:
        lo_hex = nudge_away_from_tailwind(oklch_to_hex(0.24, 0.025, acc_h))
        hi_hex = nudge_away_from_tailwind(oklch_to_hex(max(0.66, acc_L), max(0.11, acc_C), acc_h))
    else:
        lo_hex = nudge_away_from_tailwind(oklch_to_hex(0.95, 0.02, acc_h))
        hi_hex = nudge_away_from_tailwind(oklch_to_hex(min(0.42, acc_L), max(0.10, acc_C), acc_h))

    def color_for(v: float) -> str:
        t = (v - vmin) / max(1e-9, vmax - vmin)
        return _interpolate_oklch(lo_hex, hi_hex, t)

    defs: list[str] = []
    parts: list[str] = []

    # 顶部水平连续色带图例
    grad_id = "cohortHeatGrad"
    stops = "".join(
        f'<stop offset="{int(k * 25)}%" stop-color="{_interpolate_oklch(lo_hex, hi_hex, k * 0.25)}" />'
        for k in range(5)
    )
    defs.append(f'<linearGradient id="{grad_id}" x1="0" y1="0" x2="1" y2="0">{stops}</linearGradient>')

    bar_w = 170.0
    bar_h = 10.0
    vmin_txt = _fmt_num(vmin, unit, decimals=val_dec)
    vmax_txt = _fmt_num(vmax, unit, decimals=val_dec)
    vmax_w = _estimate_text_width(vmax_txt, 11.0)
    bar_x = width - pad_x - vmax_w - 8.0 - bar_w
    bar_y = plot_top + 6.0
    parts.append(
        f'<text x="{bar_x - 8.0:.1f}" y="{bar_y + 9.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_num"]}" font-size="11">{escape(vmin_txt)}</text>'
    )
    parts.append(
        f'<rect class="cohort-legend-bar" x="{bar_x:.1f}" y="{bar_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
        f'rx="4" fill="url(#{grad_id})" stroke="{tokens["grid"]}" stroke-width="0.8" />'
    )
    parts.append(
        f'<text x="{bar_x + bar_w + 8.0:.1f}" y="{bar_y + 9.0:.1f}" text-anchor="start" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_num"]}" font-size="11">{escape(vmax_txt)}</text>'
    )

    left_w = max(72.0, min(width * 0.26, max(_estimate_text_width(r, 12.0) for r in row_labels) + 18.0))
    px_left = pad_x + left_w
    px_right = width - pad_x
    py_top = plot_top + 48.0
    py_bot = plot_top + plot_h - 10.0

    n_rows = len(row_labels)
    n_cols = len(col_labels)
    gap = 3.0
    cell_w = max(24.0, (px_right - px_left - gap * (n_cols - 1)) / n_cols)
    cell_h = max(20.0, (py_bot - py_top - gap * (n_rows - 1)) / n_rows)

    # 列标题
    for ci, clbl in enumerate(col_labels):
        cx = px_left + ci * (cell_w + gap) + cell_w * 0.5
        parts.append(
            f'<text x="{cx:.1f}" y="{py_top - 10.0:.1f}" text-anchor="middle" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700">{escape(clbl)}</text>'
        )

    # 行标题 + 单元格
    cell_fs = 11.5 if cell_w >= 46.0 else 10.0
    for ri, rlbl in enumerate(row_labels):
        ry = py_top + ri * (cell_h + gap)
        parts.append(
            f'<text x="{px_left - 10.0:.1f}" y="{ry + cell_h * 0.5 + 4.0:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="600">{escape(rlbl)}</text>'
        )
        row = raw_vals[ri] if ri < len(raw_vals) else []
        for ci, clbl in enumerate(col_labels):
            v = row[ci] if ci < len(row) else None
            if v is None:
                continue
            fv = float(v)
            if not math.isfinite(fv):
                continue
            cx = px_left + ci * (cell_w + gap)
            ccol = color_for(fv)
            tcol = _best_ink_on_bg(ccol)
            v_txt = _fmt_num(fv, unit, decimals=val_dec)
            tip = escape(f"{rlbl} · {clbl}：{v_txt}")
            parts.append(
                f'<rect class="ed-mark cohort-cell" x="{cx:.1f}" y="{ry:.1f}" width="{cell_w:.1f}" height="{cell_h:.1f}" '
                f'rx="4" fill="{ccol}" data-tip="{tip}" tabindex="0" />'
            )
            parts.append(
                f'<text x="{cx + cell_w * 0.5:.1f}" y="{ry + cell_h * 0.5 + 4.0:.1f}" text-anchor="middle" '
                f'fill="{tcol}" font-family="{tokens["font_num"]}" font-size="{cell_fs}" font-weight="700">{escape(v_txt)}</text>'
            )

    return "\n".join(defs), "\n".join(parts)


def _draw_stacked_bar_100(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    categories = [str(c) for c in (spec.get("categories") or [])]
    raw_series = spec.get("series") or []
    if not categories or not raw_series:
        raise ValueError("stacked_bar_100 需要非空的 categories 与 series。")
    orientation = str(spec.get("orientation") or "horizontal").strip().lower()

    n_cat = len(categories)
    series_list: list[dict[str, Any]] = []
    for idx, s in enumerate(raw_series):
        vals = [max(0.0, float(v)) for v in (s.get("values") or [])]
        if len(vals) != n_cat:
            raise ValueError(f"stacked_bar_100 系列 {s.get('name', idx)!r} 长度与 categories 不一致。")
        col = str(s.get("color") or tokens["series"][idx % len(tokens["series"])])
        series_list.append({"name": str(s.get("name") or f"系列 {idx + 1}"), "values": vals, "color": col})

    # 自动归一化为 100%
    totals = [
        max(1e-9, sum(s["values"][ci] for s in series_list))
        for ci in range(n_cat)
    ]

    parts: list[str] = []
    leg_svg, leg_h = _render_wrapped_legend(
        [(s["name"], s["color"]) for s in series_list],
        pad_x,
        plot_top + 14.0,
        width - 2 * pad_x,
        tokens,
    )
    # 可点击/键盘聚焦的自动换行图例（与 _render_wrapped_legend 几何一致）
    cur_lx = pad_x
    cur_ly = plot_top + 14.0
    leg_row_h = 20.0
    leg_rows = 1 if series_list else 0
    for s in series_list:
        name = s["name"]
        color = s["color"]
        ser_attr = escape(name)
        item_w = 14.0 + _estimate_text_width(name, 11.5) + 18.0
        if cur_lx > pad_x and (cur_lx - pad_x) + item_w > (width - 2 * pad_x):
            cur_lx = pad_x
            cur_ly += leg_row_h
            leg_rows += 1
        parts.append(
            f'<rect class="ed-mark" data-series="{ser_attr}" tabindex="0" x="{cur_lx:.1f}" y="{cur_ly - 9.0:.1f}" width="10" height="10" rx="2.5" fill="{color}" />'
        )
        parts.append(
            f'<text class="ed-mark" data-series="{ser_attr}" tabindex="0" x="{cur_lx + 14.0:.1f}" y="{cur_ly:.1f}" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">{escape(name)}</text>'
        )
        cur_lx += item_w
    leg_h = (leg_rows * leg_row_h + 6.0) if leg_rows else 0.0

    if orientation == "vertical":
        left_w = 46.0
        px_left = pad_x + left_w
        px_right = width - pad_x - 10.0
        py_top = plot_top + leg_h + 12.0
        py_bot = plot_top + plot_h - 36.0
        area_h = max(80.0, py_bot - py_top)

        for pct in (0, 25, 50, 75, 100):
            ty = py_bot - (pct / 100.0) * area_h
            parts.append(
                f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
                f'stroke="{tokens["axis"] if pct == 0 else tokens["grid"]}" stroke-width="{1.2 if pct == 0 else 0.9}" />'
            )
            parts.append(
                f'<text x="{px_left - 8.0:.1f}" y="{ty + 4.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_num"]}" font-size="11">{pct}%</text>'
            )

        slot_w = (px_right - px_left) / n_cat
        bar_w = min(64.0, slot_w * 0.58)
        for ci, cat in enumerate(categories):
            cx = px_left + (ci + 0.5) * slot_w
            bx = cx - bar_w * 0.5
            acc_y = py_bot
            for s in series_list:
                pct = (s["values"][ci] / totals[ci]) * 100.0
                sh = (pct / 100.0) * area_h
                sy = acc_y - sh
                pct_txt = f"{pct:.0f}%" if pct >= 9.5 or abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
                tip = escape(f"{cat} · {s['name']}：{pct_txt}（原始值 {_fmt_num(s['values'][ci])}）")
                parts.append(
                    f'<rect class="ed-mark stacked-seg" data-series="{escape(s["name"])}" x="{bx:.1f}" y="{sy:.2f}" width="{bar_w:.1f}" height="{max(0.8, sh):.2f}" '
                    f'fill="{s["color"]}" stroke="{tokens["bg"]}" stroke-width="1" data-tip="{tip}" tabindex="0" />'
                )
                if sh >= 22.0 and bar_w >= 38.0:
                    tcol = _best_ink_on_bg(s["color"])
                    parts.append(
                        f'<text x="{cx:.1f}" y="{sy + sh * 0.5 + 4.0:.1f}" text-anchor="middle" fill="{tcol}" '
                        f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(pct_txt)}</text>'
                    )
                acc_y = sy
            parts.append(
                f'<text x="{cx:.1f}" y="{py_bot + 20.0:.1f}" text-anchor="middle" fill="{tokens["ink"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="600">{escape(cat)}</text>'
            )
        return "", "\n".join(parts)

    # 默认水平 100% 堆叠条形图（采用最大余数法保证每行整数百分比严格加总 100%，窄段外引不静默丢失）
    def _largest_remainder_pcts(raw_pcts: list[float]) -> list[int]:
        floors = [int(math.floor(p)) for p in raw_pcts]
        rem = 100 - sum(floors)
        order = sorted(range(len(raw_pcts)), key=lambda idx: raw_pcts[idx] - floors[idx], reverse=True)
        for idx in order[: max(0, rem)]:
            floors[idx] += 1
        return floors

    left_w = max(84.0, min(width * 0.30, max(_estimate_text_width(c, 13.0) for c in categories) + 18.0))
    px_left = pad_x + left_w
    px_right = width - pad_x - 14.0
    py_top = plot_top + leg_h + 14.0
    py_bot = plot_top + plot_h - 28.0
    track_w = max(80.0, px_right - px_left)

    for pct in (0, 25, 50, 75, 100):
        tx = px_left + (pct / 100.0) * track_w
        parts.append(
            f'<line x1="{tx:.1f}" y1="{py_top:.1f}" x2="{tx:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["axis"] if pct == 0 else tokens["grid"]}" stroke-width="{1.2 if pct == 0 else 0.9}" />'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{py_bot + 18.0:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11">{pct}%</text>'
        )

    row_h = (py_bot - py_top) / max(1, n_cat)
    bar_h = min(28.0, max(16.0, row_h * 0.52))
    for ci, cat in enumerate(categories):
        cy = py_top + (ci + 0.5) * row_h + 2.0
        by = cy - bar_h * 0.5
        parts.append(
            f'<text x="{px_left - 12.0:.1f}" y="{cy + 4.5:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="13" font-weight="600">{escape(cat)}</text>'
        )
        raw_pcts = [(s["values"][ci] / totals[ci]) * 100.0 for s in series_list]
        int_pcts = _largest_remainder_pcts(raw_pcts)
        cur_x = px_left
        for si, s in enumerate(series_list):
            pct = raw_pcts[si]
            sw = (pct / 100.0) * track_w
            pct_txt = f"{int_pcts[si]}%"
            tip = escape(f"{cat} · {s['name']}：{pct:.1f}%（原始值 {_fmt_num(s['values'][ci])}）")
            parts.append(
                f'<rect class="ed-mark stacked-seg" data-series="{escape(s["name"])}" x="{cur_x:.2f}" y="{by:.1f}" width="{max(0.8, sw):.2f}" height="{bar_h:.1f}" '
                f'fill="{s["color"]}" stroke="{tokens["bg"]}" stroke-width="1.2" data-tip="{tip}" tabindex="0" />'
            )
            lbl_w = _estimate_text_width(pct_txt, 11.5)
            if sw >= lbl_w + 10.0:
                tcol = _best_ink_on_bg(s["color"])
                parts.append(
                    f'<text x="{cur_x + sw * 0.5:.1f}" y="{cy + 4.2:.1f}" text-anchor="middle" fill="{tcol}" '
                    f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(pct_txt)}</text>'
                )
            elif pct >= 2.0:
                # 窄段采用柱上方清爽短引线标注，杜绝数据静默消失
                mx = cur_x + sw * 0.5
                tx_clamped = max(px_left + lbl_w * 0.5, min(px_right - lbl_w * 0.5, mx))
                parts.append(
                    f'<line x1="{mx:.1f}" y1="{by - 1.0:.1f}" x2="{mx:.1f}" y2="{by - 5.5:.1f}" '
                    f'stroke="{tokens["ink_sec"]}" stroke-width="1" />'
                )
                parts.append(
                    f'<text x="{tx_clamped:.1f}" y="{by - 7.5:.1f}" text-anchor="middle" fill="{tokens["ink_sec"]}" '
                    f'font-family="{tokens["font_num"]}" font-size="10.5" font-weight="700">{escape(pct_txt)}</text>'
                )
            cur_x += sw

    return "", "\n".join(parts)


def _draw_sparkline_table(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    """渲染 Datawrapper 风格高管评分卡表（支持 text / number / sparkline / bar / delta / heatmap）。"""
    raw_cols = spec.get("columns") or []
    raw_rows = spec.get("rows") or []
    if not raw_cols or not raw_rows:
        raise ValueError("sparkline_table 需要非空的 columns 与 rows。")

    default_weights = {
        "text": 1.65,
        "number": 0.95,
        "sparkline": 1.60,
        "bar": 1.45,
        "delta": 1.40,
        "heatmap": 0.95,
    }
    cols: list[dict[str, Any]] = []
    for idx, c in enumerate(raw_cols):
        if not isinstance(c, dict):
            continue
        ctype = str(c.get("type") or "text").strip().lower()
        if ctype not in default_weights:
            ctype = "text"
        key = str(c.get("key") or f"col_{idx}")
        label = str(c.get("label") or key)
        weight = float(c.get("width_weight") or default_weights[ctype])
        cols.append({
            "key": key,
            "label": label,
            "type": ctype,
            "unit": str(c.get("unit") or ""),
            "decimals": int(c["decimals"]) if c.get("decimals") is not None else None,
            "weight": max(0.4, weight),
        })
    if not cols:
        raise ValueError("sparkline_table 缺少有效列定义。")

    table_w = max(300.0, width - 2.0 * pad_x)
    total_w = sum(c["weight"] for c in cols)
    col_xs: list[float] = []
    col_ws: list[float] = []
    cur_x = pad_x
    for c in cols:
        cw = table_w * (c["weight"] / total_w)
        col_xs.append(cur_x)
        col_ws.append(cw)
        cur_x += cw

    # 预计算各数值列统计量（bar / delta / heatmap / number 统一精度）
    col_stats: list[dict[str, Any]] = []
    for c in cols:
        key = c["key"]
        ctype = c["type"]
        vals: list[float] = []
        for r in raw_rows:
            if not isinstance(r, dict):
                continue
            v = r.get(key)
            if ctype == "sparkline":
                if isinstance(v, (list, tuple)):
                    for sv in v:
                        if sv is not None and math.isfinite(float(sv)):
                            vals.append(float(sv))
            elif v is not None and ctype in ("number", "bar", "delta", "heatmap"):
                fv = float(v)
                if math.isfinite(fv):
                    vals.append(fv)
        dec = c["decimals"] if c["decimals"] is not None else _infer_decimals(vals, max_dec=1)
        col_stats.append({
            "min": min(vals) if vals else 0.0,
            "max": max(vals) if vals else 1.0,
            "abs_max": max((abs(v) for v in vals), default=1.0) or 1.0,
            "dec": dec,
        })

    # 热力列 OKLCH 连续色阶
    acc_L, acc_C, acc_h = hex_to_oklch(tokens["accent"])
    if tokens["is_dark"]:
        hm_lo = nudge_away_from_tailwind(oklch_to_hex(0.24, 0.025, acc_h))
        hm_hi = nudge_away_from_tailwind(oklch_to_hex(max(0.66, acc_L), max(0.11, acc_C), acc_h))
        hl_row_bg = _interpolate_oklch(tokens["accent"], tokens["bg"], 0.80)
        zebra_bg = _interpolate_oklch(tokens["surface"], tokens["bg"], 0.35)
    else:
        hm_lo = nudge_away_from_tailwind(oklch_to_hex(0.95, 0.02, acc_h))
        hm_hi = nudge_away_from_tailwind(oklch_to_hex(min(0.42, acc_L), max(0.10, acc_C), acc_h))
        hl_row_bg = _interpolate_oklch(tokens["accent"], tokens["bg"], 0.90)
        zebra_bg = tokens["surface"]

    header_h = 34.0
    n_rows = len(raw_rows)
    row_h = max(32.0, min(48.0, (plot_h - header_h - 8.0) / max(1, n_rows)))
    y_head = plot_top + 4.0
    y_body = y_head + header_h

    defs: list[str] = []
    parts: list[str] = []

    # 表头
    for ci, c in enumerate(cols):
        cx = col_xs[ci]
        cw = col_ws[ci]
        align = "end" if c["type"] == "number" else ("middle" if c["type"] in ("heatmap", "delta") else "start")
        tx = cx + cw - 10.0 if align == "end" else (cx + cw * 0.5 if align == "middle" else cx + 10.0)
        lbl_txt = _truncate_text_to_width(c["label"], cw - 14.0, 11.5)
        parts.append(
            f'<text x="{tx:.1f}" y="{y_head + 21.0:.1f}" text-anchor="{align}" fill="{tokens["ink_sec"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="700">{escape(lbl_txt)}</text>'
        )
    parts.append(
        f'<line x1="{pad_x:.1f}" y1="{y_body:.1f}" x2="{pad_x + table_w:.1f}" y2="{y_body:.1f}" '
        f'stroke="{tokens["axis"]}" stroke-width="1.6" />'
    )

    cell_pad = 10.0
    for ri, row in enumerate(raw_rows):
        if not isinstance(row, dict):
            continue
        ry = y_body + ri * row_h
        cy = ry + row_h * 0.5
        is_hl = bool(row.get("highlight"))
        row_bg = hl_row_bg if is_hl else (zebra_bg if ri % 2 == 1 else tokens["bg"])

        parts.append(
            f'<rect x="{pad_x:.1f}" y="{ry:.1f}" width="{table_w:.1f}" height="{row_h:.1f}" fill="{row_bg}" />'
        )
        if is_hl:
            parts.append(
                f'<rect x="{pad_x:.1f}" y="{ry + 1.0:.1f}" width="3.5" height="{row_h - 2.0:.1f}" fill="{tokens["accent"]}" />'
            )
        parts.append(
            f'<line x1="{pad_x:.1f}" y1="{ry + row_h:.1f}" x2="{pad_x + table_w:.1f}" y2="{ry + row_h:.1f}" '
            f'stroke="{tokens["grid"]}" stroke-width="0.8" />'
        )

        row_label = str(row.get(cols[0]["key"]) or f"第 {ri + 1} 行")
        for ci, c in enumerate(cols):
            cx = col_xs[ci]
            cw = col_ws[ci]
            ctype = c["type"]
            val = row.get(c["key"])
            st = col_stats[ci]
            clip_id = f"spt-clip-{ri}-{ci}"
            defs.append(
                f'<clipPath id="{clip_id}"><rect x="{cx + 2.0:.1f}" y="{ry + 1.0:.1f}" '
                f'width="{max(4.0, cw - 4.0):.1f}" height="{max(4.0, row_h - 2.0):.1f}" /></clipPath>'
            )

            if ctype == "text":
                raw_txt = "" if val is None else str(val)
                disp = _truncate_text_to_width(raw_txt, cw - 2.0 * cell_pad, 12.5)
                fw = "700" if (is_hl or ci == 0) else "500"
                tip = escape(f"{c['label']}：{raw_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<text x="{cx + cell_pad:.1f}" y="{cy + 4.3:.1f}" text-anchor="start" fill="{tokens["ink"]}" '
                    f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">{escape(disp)}</text></g>'
                )

            elif ctype == "number":
                if val is None:
                    num_txt = "—"
                else:
                    num_txt = _fmt_num(float(val), c["unit"], decimals=st["dec"])
                tip = escape(f"{row_label} · {c['label']}：{num_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<text x="{cx + cw - cell_pad:.1f}" y="{cy + 4.3:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
                    f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="{"700" if is_hl else "600"}">'
                    f'{escape(num_txt)}</text></g>'
                )

            elif ctype == "sparkline":
                pts = [float(v) for v in (val or []) if v is not None and math.isfinite(float(v))]
                if not pts:
                    continue
                end_txt = _fmt_num(pts[-1], c["unit"], decimals=st["dec"])
                lbl_w = max(36.0, _estimate_text_width(end_txt, 11.0) + 8.0)
                sx0 = cx + cell_pad
                sx1 = max(sx0 + 24.0, cx + cw - cell_pad - lbl_w)
                pad_v = max(9.0, row_h * 0.22)
                sy_top = ry + pad_v
                sy_bot = ry + row_h - pad_v
                base_y = ry + row_h - 4.5
                pmin, pmax = min(pts), max(pts)
                span = max(1e-9, pmax - pmin)
                n_pts = len(pts)
                coords: list[tuple[float, float]] = []
                for pi, pv in enumerate(pts):
                    px = sx0 + (sx1 - sx0) * (pi / max(1, n_pts - 1)) if n_pts > 1 else (sx0 + sx1) * 0.5
                    py = sy_bot - ((pv - pmin) / span) * (sy_bot - sy_top) if pmax > pmin else (sy_top + sy_bot) * 0.5
                    coords.append((px, py))
                line_d = " ".join(f"{'M' if i == 0 else 'L'} {x:.1f} {y:.1f}" for i, (x, y) in enumerate(coords))
                area_d = f"{line_d} L {coords[-1][0]:.1f} {base_y:.1f} L {coords[0][0]:.1f} {base_y:.1f} Z"
                scol = tokens["accent"] if is_hl else tokens["series"][0]
                tip = escape(f"{row_label} · {c['label']}：首值 {_fmt_num(pts[0], c['unit'], decimals=st['dec'])} → 末值 {end_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<path d="{area_d}" fill="{scol}" fill-opacity="0.14" />'
                    f'<path class="spark-line" d="{line_d}" fill="none" stroke="{scol}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" />'
                    f'<circle cx="{coords[0][0]:.1f}" cy="{coords[0][1]:.1f}" r="2.2" fill="{scol}" />'
                    f'<circle cx="{coords[-1][0]:.1f}" cy="{coords[-1][1]:.1f}" r="3.2" fill="{scol}" stroke="{row_bg}" stroke-width="1.2" />'
                    f'<text x="{cx + cw - cell_pad:.1f}" y="{cy + 4.0:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
                    f'font-family="{tokens["font_num"]}" font-size="11" font-weight="700">{escape(end_txt)}</text></g>'
                )

            elif ctype == "bar":
                if val is None:
                    continue
                fv = max(0.0, float(val))
                v_txt = _fmt_num(fv, c["unit"], decimals=st["dec"])
                lbl_w = max(40.0, _estimate_text_width(v_txt, 11.2) + 8.0)
                bx0 = cx + cell_pad
                track_w = max(24.0, cw - 2.0 * cell_pad - lbl_w)
                bmax = max(st["max"], 1e-9)
                bw = max(2.5, (fv / bmax) * track_w)
                bh = min(16.0, row_h * 0.44)
                by = cy - bh * 0.5
                bcol = tokens["accent"] if is_hl else tokens["series"][1 % len(tokens["series"])]
                track_bg = _interpolate_oklch(tokens["grid"], row_bg, 0.45)
                tip = escape(f"{row_label} · {c['label']}：{v_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<rect x="{bx0:.1f}" y="{by:.1f}" width="{track_w:.1f}" height="{bh:.1f}" rx="3" fill="{track_bg}" />'
                    f'<rect class="spark-bar" x="{bx0:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{bcol}" />'
                    f'<text x="{cx + cw - cell_pad:.1f}" y="{cy + 4.0:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
                    f'font-family="{tokens["font_num"]}" font-size="11.2" font-weight="700">{escape(v_txt)}</text></g>'
                )

            elif ctype == "delta":
                if val is None:
                    continue
                fv = float(val)
                d_txt = _fmt_num(fv, c["unit"], signed=True, decimals=st["dec"])
                lbl_w = max(46.0, _estimate_text_width(d_txt, 11.2) + 8.0)
                dx0 = cx + cell_pad
                track_w = max(32.0, cw - 2.0 * cell_pad - lbl_w)
                zero_x = dx0 + track_w * 0.5
                half_w = track_w * 0.5 - 2.0
                bw = max(2.0, (abs(fv) / st["abs_max"]) * half_w) if abs(fv) > 1e-9 else 0.0
                bh = min(14.0, row_h * 0.40)
                by = cy - bh * 0.5
                dcol = tokens["pos"] if fv >= 0 else tokens["neg"]
                d_ink = ensure_contrast(dcol, row_bg, dark_bg=tokens["is_dark"], min_ratio=4.5)
                bar_x = zero_x if fv >= 0 else (zero_x - bw)
                tip = escape(f"{row_label} · {c['label']}：{d_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<line x1="{zero_x:.1f}" y1="{ry + 6.0:.1f}" x2="{zero_x:.1f}" y2="{ry + row_h - 6.0:.1f}" '
                    f'stroke="{tokens["axis"]}" stroke-width="1" />'
                    f'<rect class="spark-delta" x="{bar_x:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2.5" fill="{dcol}" />'
                    f'<text x="{cx + cw - cell_pad:.1f}" y="{cy + 4.0:.1f}" text-anchor="end" fill="{d_ink}" '
                    f'font-family="{tokens["font_num"]}" font-size="11.2" font-weight="700">{escape(d_txt)}</text></g>'
                )

            elif ctype == "heatmap":
                if val is None:
                    continue
                fv = float(val)
                span = max(1e-9, st["max"] - st["min"])
                t_val = (fv - st["min"]) / span
                ccol = _interpolate_oklch(hm_lo, hm_hi, t_val)
                tcol = _best_ink_on_bg(ccol)
                v_txt = _fmt_num(fv, c["unit"], decimals=st["dec"])
                pad_in = 4.0
                tip = escape(f"{row_label} · {c['label']}：{v_txt}")
                parts.append(
                    f'<g class="ed-mark spark-cell" clip-path="url(#{clip_id})" data-tip="{tip}" tabindex="0">'
                    f'<rect class="spark-heat" x="{cx + pad_in:.1f}" y="{ry + pad_in:.1f}" '
                    f'width="{max(8.0, cw - 2.0 * pad_in):.1f}" height="{max(8.0, row_h - 2.0 * pad_in):.1f}" '
                    f'rx="4" fill="{ccol}" />'
                    f'<text x="{cx + cw * 0.5:.1f}" y="{cy + 4.2:.1f}" text-anchor="middle" fill="{tcol}" '
                    f'font-family="{tokens["font_num"]}" font-size="11.5" font-weight="700">{escape(v_txt)}</text></g>'
                )

    return "\n".join(defs), "\n".join(parts)


# 内置中国 34 个省级行政区等面积尖顶六边形瓦片拓扑模板 (id, short_label, full_name, col, row)
_CHINA_HEX_TILES: tuple[tuple[str, str, str, int, int], ...] = (
    ("黑", "黑", "黑龙江", 8, 0),
    ("新", "新", "新疆", 1, 1),
    ("蒙", "蒙", "内蒙古", 4, 1),
    ("吉", "吉", "吉林", 8, 1),
    ("甘", "甘", "甘肃", 2, 2),
    ("宁", "宁", "宁夏", 3, 2),
    ("晋", "晋", "山西", 4, 2),
    ("冀", "冀", "河北", 5, 2),
    ("京", "京", "北京", 6, 2),
    ("津", "津", "天津", 7, 2),
    ("辽", "辽", "辽宁", 8, 2),
    ("青", "青", "青海", 2, 3),
    ("陕", "陕", "陕西", 3, 3),
    ("豫", "豫", "河南", 4, 3),
    ("鲁", "鲁", "山东", 5, 3),
    ("藏", "藏", "西藏", 1, 4),
    ("川", "川", "四川", 2, 4),
    ("渝", "渝", "重庆", 3, 4),
    ("鄂", "鄂", "湖北", 4, 4),
    ("皖", "皖", "安徽", 5, 4),
    ("苏", "苏", "江苏", 6, 4),
    ("沪", "沪", "上海", 7, 4),
    ("云", "云", "云南", 2, 5),
    ("贵", "贵", "贵州", 3, 5),
    ("湘", "湘", "湖南", 4, 5),
    ("赣", "赣", "江西", 5, 5),
    ("浙", "浙", "浙江", 6, 5),
    ("桂", "桂", "广西", 3, 6),
    ("粤", "粤", "广东", 4, 6),
    ("闽", "闽", "福建", 5, 6),
    ("台", "台", "台湾", 6, 6),
    ("琼", "琼", "海南", 3, 7),
    ("澳", "澳", "澳门", 4, 7),
    ("港", "港", "香港", 5, 7),
)

_CHINA_ALIAS_MAP: dict[str, str] = {
    "京": "京", "北京": "京", "北京市": "京", "beijing": "京",
    "津": "津", "天津": "津", "天津市": "津", "tianjin": "津",
    "冀": "冀", "河北": "冀", "河北省": "冀", "hebei": "冀",
    "晋": "晋", "山西": "晋", "山西省": "晋", "shanxi": "晋",
    "蒙": "蒙", "内蒙古": "蒙", "内蒙古自治区": "蒙", "内蒙": "蒙", "inner mongolia": "蒙",
    "辽": "辽", "辽宁": "辽", "辽宁省": "辽", "liaoning": "辽",
    "吉": "吉", "吉林": "吉", "吉林省": "吉", "jilin": "吉",
    "黑": "黑", "黑龙江": "黑", "黑龙江省": "黑", "heilongjiang": "黑",
    "沪": "沪", "上海": "沪", "上海市": "沪", "shanghai": "沪",
    "苏": "苏", "江苏": "苏", "江苏省": "苏", "jiangsu": "苏",
    "浙": "浙", "浙江": "浙", "浙江省": "浙", "zhejiang": "浙",
    "皖": "皖", "安徽": "皖", "安徽省": "皖", "anhui": "皖",
    "闽": "闽", "福建": "闽", "福建省": "闽", "fujian": "闽",
    "赣": "赣", "江西": "赣", "江西省": "赣", "jiangxi": "赣",
    "鲁": "鲁", "山东": "鲁", "山东省": "鲁", "shandong": "鲁",
    "豫": "豫", "河南": "豫", "河南省": "豫", "henan": "豫",
    "鄂": "鄂", "湖北": "鄂", "湖北省": "鄂", "hubei": "鄂",
    "湘": "湘", "湖南": "湘", "湖南省": "湘", "hunan": "湘",
    "粤": "粤", "广东": "粤", "广东省": "粤", "guangdong": "粤",
    "桂": "桂", "广西": "桂", "广西壮族自治区": "桂", "guangxi": "桂",
    "琼": "琼", "海南": "琼", "海南省": "琼", "hainan": "琼",
    "渝": "渝", "重庆": "渝", "重庆市": "渝", "chongqing": "渝",
    "川": "川", "蜀": "川", "四川": "川", "四川省": "川", "sichuan": "川",
    "贵": "贵", "黔": "贵", "贵州": "贵", "贵州省": "贵", "guizhou": "贵",
    "云": "云", "滇": "云", "云南": "云", "云南省": "云", "yunnan": "云",
    "藏": "藏", "西藏": "藏", "西藏自治区": "藏", "tibet": "藏", "xizang": "藏",
    "陕": "陕", "秦": "陕", "陕西": "陕", "陕西省": "陕", "shaanxi": "陕",
    "甘": "甘", "陇": "甘", "甘肃": "甘", "甘肃省": "甘", "gansu": "甘",
    "青": "青", "青海": "青", "青海省": "青", "qinghai": "青",
    "宁": "宁", "宁夏": "宁", "宁夏回族自治区": "宁", "ningxia": "宁",
    "新": "新", "新疆": "新", "新疆维吾尔自治区": "新", "xinjiang": "新",
    "港": "港", "香港": "港", "香港特别行政区": "港", "hong kong": "港", "hk": "港",
    "澳": "澳", "澳门": "澳", "澳门特别行政区": "澳", "macau": "澳", "macao": "澳", "mo": "澳",
    "台": "台", "台湾": "台", "台湾省": "台", "中国台湾": "台", "taiwan": "台", "tw": "台",
}

# 内置全球 24 个主要经济体等面积六边形瓦片网格 (id, label, full_name, col, row)
_WORLD_HEX_TILES: tuple[tuple[str, str, str, int, int], ...] = (
    ("CA", "CA", "Canada", 0, 0),
    ("SE", "SE", "Sweden", 4, 0),
    ("RU", "RU", "Russia", 7, 0),
    ("US", "US", "United States", 0, 1),
    ("UK", "UK", "United Kingdom", 3, 1),
    ("NL", "NL", "Netherlands", 4, 1),
    ("DE", "DE", "Germany", 5, 1),
    ("PL", "PL", "Poland", 6, 1),
    ("JP", "JP", "Japan", 10, 1),
    ("MX", "MX", "Mexico", 0, 2),
    ("FR", "FR", "France", 3, 2),
    ("CH", "CH", "Switzerland", 4, 2),
    ("IT", "IT", "Italy", 5, 2),
    ("TR", "TR", "Turkey", 6, 2),
    ("CN", "CN", "China", 8, 2),
    ("KR", "KR", "South Korea", 9, 2),
    ("ES", "ES", "Spain", 3, 3),
    ("SA", "SA", "Saudi Arabia", 6, 3),
    ("AE", "AE", "UAE", 7, 3),
    ("IN", "IN", "India", 8, 3),
    ("BR", "BR", "Brazil", 2, 4),
    ("AR", "AR", "Argentina", 2, 5),
    ("ZA", "ZA", "South Africa", 5, 5),
    ("AU", "AU", "Australia", 9, 5),
)

_WORLD_ALIAS_MAP: dict[str, str] = {
    "US": "US", "USA": "US", "UNITED STATES": "US", "美国": "US",
    "CA": "CA", "CANADA": "CA", "加拿大": "CA",
    "MX": "MX", "MEXICO": "MX", "墨西哥": "MX",
    "BR": "BR", "BRAZIL": "BR", "巴西": "BR",
    "AR": "AR", "ARGENTINA": "AR", "阿根廷": "AR",
    "UK": "UK", "GB": "UK", "GBR": "UK", "UNITED KINGDOM": "UK", "英国": "UK",
    "FR": "FR", "FRANCE": "FR", "法国": "FR",
    "DE": "DE", "GERMANY": "DE", "德国": "DE",
    "ES": "ES", "SPAIN": "ES", "西班牙": "ES",
    "IT": "IT", "ITALY": "IT", "意大利": "IT",
    "NL": "NL", "NETHERLANDS": "NL", "荷兰": "NL",
    "SE": "SE", "SWEDEN": "SE", "瑞典": "SE",
    "PL": "PL", "POLAND": "PL", "波兰": "PL",
    "CH": "CH", "SWITZERLAND": "CH", "瑞士": "CH",
    "TR": "TR", "TURKEY": "TR", "TURKIYE": "TR", "土耳其": "TR",
    "SA": "SA", "SAUDI ARABIA": "SA", "沙特": "SA",
    "AE": "AE", "UAE": "AE", "阿联酋": "AE",
    "ZA": "ZA", "SOUTH AFRICA": "ZA", "南非": "ZA",
    "RU": "RU", "RUSSIA": "RU", "俄罗斯": "RU",
    "IN": "IN", "INDIA": "IN", "印度": "IN",
    "CN": "CN", "CHN": "CN", "CHINA": "CN", "中国": "CN",
    "JP": "JP", "JAPAN": "JP", "日本": "JP",
    "KR": "KR", "SOUTH KOREA": "KR", "KOREA": "KR", "韩国": "KR",
    "AU": "AU", "AUSTRALIA": "AU", "澳大利亚": "AU",
}


def _normalize_china_region(raw: str) -> str:
    """将中国省/市/自治区全称、简称或英文名归一为标准单字省简称。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    if s in _CHINA_ALIAS_MAP:
        return _CHINA_ALIAS_MAP[s]
    low = s.lower()
    if low in _CHINA_ALIAS_MAP:
        return _CHINA_ALIAS_MAP[low]
    stripped = re.sub(r"(?:维吾尔自治区|回族自治区|壮族自治区|特别行政区|自治区|省|市)$", "", s).strip()
    return _CHINA_ALIAS_MAP.get(stripped, s)


def _normalize_world_region(raw: str) -> str:
    """将全球主要经济体中英文名或 ISO 代码归一为标准双字母代码。"""
    s = str(raw or "").strip()
    if not s:
        return ""
    up = s.upper()
    return _WORLD_ALIAS_MAP.get(up, _WORLD_ALIAS_MAP.get(s, up))


def _draw_hex_tile_map(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    """渲染等面积尖顶六边形瓦片地图（内置中国 34 省 / 全球 24 经济体 / 自定义瓦片网格）。"""
    map_kind = str(spec.get("map") or ("custom" if spec.get("tiles") else "china")).strip().lower()
    unit = str(spec.get("unit") or "")
    color_mode = str(spec.get("color_mode") or "sequential").strip().lower()

    # 解析输入数据为 {region_id: float}
    raw_data = spec.get("data")
    data_map: dict[str, float] = {}
    if isinstance(raw_data, dict):
        for k, v in raw_data.items():
            if v is None:
                continue
            fv = float(v)
            if not math.isfinite(fv):
                continue
            rk = _normalize_china_region(k) if map_kind == "china" else (_normalize_world_region(k) if map_kind == "world" else str(k).strip())
            data_map[rk] = fv
    elif isinstance(raw_data, list):
        for item in raw_data:
            if not isinstance(item, dict):
                continue
            k = item.get("region") or item.get("id") or item.get("name") or ""
            v = item.get("value")
            if not k or v is None:
                continue
            fv = float(v)
            if not math.isfinite(fv):
                continue
            rk = _normalize_china_region(str(k)) if map_kind == "china" else (_normalize_world_region(str(k)) if map_kind == "world" else str(k).strip())
            data_map[rk] = fv

    tiles: list[dict[str, Any]] = []
    if map_kind == "china":
        for tid, lbl, full_name, col, row in _CHINA_HEX_TILES:
            tiles.append({"id": tid, "label": lbl, "full_name": full_name, "col": col, "row": row, "value": data_map.get(tid)})
    elif map_kind == "world":
        for tid, lbl, full_name, col, row in _WORLD_HEX_TILES:
            tiles.append({"id": tid, "label": lbl, "full_name": full_name, "col": col, "row": row, "value": data_map.get(tid)})
    else:
        for idx, t in enumerate(spec.get("tiles") or []):
            if not isinstance(t, dict):
                continue
            tid = str(t.get("id") or t.get("label") or f"T{idx + 1}")
            val = t.get("value")
            if val is None and tid in data_map:
                val = data_map[tid]
            tiles.append({
                "id": tid,
                "label": str(t.get("label") or tid),
                "full_name": str(t.get("name") or t.get("label") or tid),
                "col": int(t.get("col", 0)),
                "row": int(t.get("row", 0)),
                "value": float(val) if val is not None and math.isfinite(float(val)) else None,
            })

    if not tiles:
        raise ValueError("hex_tile_map 缺少有效瓦片网格定义。")

    finite_vals = [float(t["value"]) for t in tiles if t["value"] is not None]
    vmin = float(spec["vmin"]) if spec.get("vmin") is not None else (min(finite_vals) if finite_vals else 0.0)
    vmax = float(spec["vmax"]) if spec.get("vmax") is not None else (max(finite_vals) if finite_vals else 1.0)
    if abs(vmax - vmin) < 1e-9:
        vmax = vmin + 1.0
    if color_mode == "diverging":
        if spec.get("midpoint") is not None:
            vmid = float(spec["midpoint"])
        elif vmin < 0.0 < vmax:
            vmid = 0.0
        elif finite_vals:
            svals = sorted(finite_vals)
            vmid = svals[len(svals) // 2]
        else:
            vmid = (vmin + vmax) * 0.5
    else:
        vmid = (vmin + vmax) * 0.5
    val_dec = _infer_decimals(finite_vals, max_dec=1)

    # 连续/发散色阶（发散模式采用真正零彩度中性灰 + 分半支笛卡尔 sRGB 线性插值，彻底杜绝 OKLCH 极坐标短弧绕经紫区产生脏紫）
    acc_L, acc_C, acc_h = hex_to_oklch(tokens["accent"])
    if color_mode == "diverging":
        c_neg = tokens["neg"]
        c_mid = nudge_away_from_tailwind("#46484C" if tokens["is_dark"] else "#EAEAEA")
        c_pos = tokens["pos"]

        def _interp_srgb(h1: str, h2: str, frac: float) -> str:
            t_c = max(0.0, min(1.0, frac))
            s1, s2 = h1.lstrip("#"), h2.lstrip("#")
            r = int(round(int(s1[0:2], 16) * (1.0 - t_c) + int(s2[0:2], 16) * t_c))
            g = int(round(int(s1[2:4], 16) * (1.0 - t_c) + int(s2[2:4], 16) * t_c))
            b = int(round(int(s1[4:6], 16) * (1.0 - t_c) + int(s2[4:6], 16) * t_c))
            return nudge_away_from_tailwind(f"#{r:02X}{g:02X}{b:02X}")

        def _norm_diverging(v: float) -> float:
            if v < vmid:
                return max(0.0, min(0.5, 0.5 - 0.5 * (vmid - v) / max(1e-9, vmid - vmin)))
            return max(0.5, min(1.0, 0.5 + 0.5 * (v - vmid) / max(1e-9, vmax - vmid)))

        def _color_for_u(u: float) -> str:
            u_c = max(0.0, min(1.0, u))
            if u_c <= 0.5:
                return _interp_srgb(c_neg, c_mid, u_c / 0.5)
            return _interp_srgb(c_mid, c_pos, (u_c - 0.5) / 0.5)

        def color_for(v: float) -> str:
            return _color_for_u(_norm_diverging(v))
    else:
        if tokens["is_dark"]:
            c_lo = nudge_away_from_tailwind(oklch_to_hex(0.24, 0.025, acc_h))
            c_hi = nudge_away_from_tailwind(oklch_to_hex(max(0.66, acc_L), max(0.11, acc_C), acc_h))
        else:
            c_lo = nudge_away_from_tailwind(oklch_to_hex(0.94, 0.022, acc_h))
            c_hi = nudge_away_from_tailwind(oklch_to_hex(min(0.42, acc_L), max(0.10, acc_C), acc_h))

        def _color_for_u(u: float) -> str:
            return _interpolate_oklch(c_lo, c_hi, u)

        def color_for(v: float) -> str:
            t = (v - vmin) / max(1e-9, vmax - vmin)
            return _interpolate_oklch(c_lo, c_hi, t)

    defs: list[str] = []
    parts: list[str] = []
    empty_fill = nudge_away_from_tailwind("#20242A" if tokens["is_dark"] else "#ECEAE5")
    has_missing = any(t["value"] is None for t in tiles)

    # 顶部独立图例带（留足 >= 22px 垂直净距避免贴近最上方瓦片，发散模式中心块严格对应零点，缺测自动附 N/A 图例）
    leg_h = 54.0
    bar_w = 210.0
    bar_h = 10.0
    na_extra_w = 88.0 if has_missing else 0.0
    bar_x = width - pad_x - bar_w - na_extra_w - 8.0
    bar_y = plot_top + 4.0
    n_seg = 5
    seg_w = bar_w / n_seg
    for si in range(n_seg):
        frac = si / max(1, n_seg - 1)
        if color_mode == "diverging":
            scol = _color_for_u(frac)
        else:
            sv = vmin + frac * (vmax - vmin)
            scol = color_for(sv)
        rx_attr = ' rx="2"' if si in (0, n_seg - 1) else ""
        parts.append(
            f'<rect class="hex-legend-seg" x="{bar_x + si * seg_w:.1f}" y="{bar_y:.1f}" '
            f'width="{seg_w - 1.5:.1f}" height="{bar_h:.1f}"{rx_attr} fill="{scol}" />'
        )
    parts.append(
        f'<text x="{bar_x:.1f}" y="{bar_y + 23.0:.1f}" text-anchor="start" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_num"]}" font-size="10.5">{escape(_fmt_num(vmin, unit, decimals=val_dec))}</text>'
    )
    parts.append(
        f'<text x="{bar_x + bar_w * 0.5:.1f}" y="{bar_y + 23.0:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_num"]}" font-size="10.5">{escape(_fmt_num(vmid, unit, decimals=val_dec))}</text>'
    )
    parts.append(
        f'<text x="{bar_x + bar_w:.1f}" y="{bar_y + 23.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
        f'font-family="{tokens["font_num"]}" font-size="10.5">{escape(_fmt_num(vmax, unit, decimals=val_dec))}</text>'
    )
    if has_missing:
        na_x = bar_x + bar_w + 16.0
        parts.append(
            f'<rect class="hex-legend-na" x="{na_x:.1f}" y="{bar_y - 0.5:.1f}" width="11" height="11" rx="2" '
            f'fill="{empty_fill}" stroke="{tokens["axis"]}" stroke-width="0.9" stroke-dasharray="2.5 1.8" />'
        )
        parts.append(
            f'<text x="{na_x + 15.5:.1f}" y="{bar_y + 8.8:.1f}" text-anchor="start" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="10.2">N/A 无数据</text>'
        )

    # 计算六边形网格自适应半径 R，严格居中且零重叠（留 2.5px 净缝）
    gap = 2.5
    s3 = math.sqrt(3.0)
    unit_xs = [t["col"] + 0.5 * (t["row"] % 2) for t in tiles]
    unit_ys = [t["row"] for t in tiles]
    min_ux, max_ux = min(unit_xs), max(unit_xs)
    min_uy, max_uy = min(unit_ys), max(unit_ys)
    span_ux = max_ux - min_ux
    span_uy = max_uy - min_uy

    avail_w = max(200.0, width - 2.0 * pad_x - 16.0)
    avail_h = max(160.0, plot_h - leg_h - 10.0)
    r_by_w = (avail_w - span_ux * gap) / max(1e-6, s3 * (span_ux + 1.0))
    r_by_h = (avail_h - span_uy * gap * 0.866) / max(1e-6, 1.5 * span_uy + 2.0)
    R = max(14.0, min(38.0, r_by_w, r_by_h))

    dx = s3 * R + gap
    dy = 1.5 * R + gap * 0.866
    grid_w = span_ux * dx + s3 * R
    grid_h = span_uy * dy + 2.0 * R
    origin_x = pad_x + (width - 2.0 * pad_x - grid_w) * 0.5 + (s3 * R) * 0.5 - min_ux * dx
    origin_y = plot_top + leg_h + (avail_h - grid_h) * 0.5 + R - min_uy * dy

    lbl_fs = max(10.0, min(13.0, R * 0.44))
    val_fs = max(8.5, min(10.5, R * 0.34))

    for t in tiles:
        ux = t["col"] + 0.5 * (t["row"] % 2)
        cx = origin_x + ux * dx
        cy = origin_y + t["row"] * dy
        pts_str = " ".join(
            f"{cx + R * math.cos(math.radians(60 * k - 30)):.1f},{cy + R * math.sin(math.radians(60 * k - 30)):.1f}"
            for k in range(6)
        )
        v = t["value"]
        if v is None:
            tip = escape(f"{t['full_name']}：暂无数据")
            parts.append(
                f'<polygon class="ed-mark hex-tile" points="{pts_str}" fill="{empty_fill}" '
                f'stroke="{tokens["axis"]}" stroke-width="0.9" stroke-dasharray="3 2" data-tip="{tip}" tabindex="0" />'
            )
            parts.append(
                f'<text x="{cx:.1f}" y="{cy + lbl_fs * 0.36:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="{lbl_fs:.1f}" font-weight="600">{escape(t["label"])}</text>'
            )
        else:
            fill_col = color_for(v)
            ink_col = _best_ink_on_bg(fill_col)
            v_compact = _fmt_num(v, "", decimals=val_dec)
            v_full = _fmt_num(v, unit, decimals=val_dec)
            tip = escape(f"{t['full_name']}：{v_full}")
            parts.append(
                f'<polygon class="ed-mark hex-tile" points="{pts_str}" fill="{fill_col}" '
                f'stroke="{tokens["bg"]}" stroke-width="1.2" data-tip="{tip}" tabindex="0" />'
            )
            if R >= 20.0:
                parts.append(
                    f'<text x="{cx:.1f}" y="{cy - val_fs * 0.25:.1f}" text-anchor="middle" fill="{ink_col}" '
                    f'font-family="{tokens["font_sans"]}" font-size="{lbl_fs:.1f}" font-weight="700">{escape(t["label"])}</text>'
                )
                parts.append(
                    f'<text x="{cx:.1f}" y="{cy + val_fs * 1.08:.1f}" text-anchor="middle" fill="{ink_col}" '
                    f'font-family="{tokens["font_num"]}" font-size="{val_fs:.1f}" font-weight="600" opacity="0.92">{escape(v_compact)}</text>'
                )
            else:
                parts.append(
                    f'<text x="{cx:.1f}" y="{cy + lbl_fs * 0.36:.1f}" text-anchor="middle" fill="{ink_col}" '
                    f'font-family="{tokens["font_sans"]}" font-size="{lbl_fs:.1f}" font-weight="700">{escape(t["label"])}</text>'
                )

    return "\n".join(defs), "\n".join(parts)


def _squarify_layout(
    items: list[dict[str, Any]],
    x: float,
    y: float,
    w: float,
    h: float,
    *,
    prefer_wide_pair: bool = False,
) -> list[tuple[dict[str, Any], float, float, float, float]]:
    """Bruls-Huizing-van Wijk 标准 Squarified Treemap 布局算法，最小化矩形最大纵横比。"""
    pos_items = [it for it in items if float(it.get("value", 0.0)) > 0.0]
    if not pos_items or w <= 0.5 or h <= 0.5:
        return []
    pos_items.sort(key=lambda d: float(d["value"]), reverse=True)
    total_v = sum(float(it["value"]) for it in pos_items)
    if total_v <= 0.0:
        return []

    total_area = w * h
    scaled = [(it, float(it["value"]) / total_v * total_area) for it in pos_items]
    result: list[tuple[dict[str, Any], float, float, float, float]] = []

    def _worst(areas: list[float], side: float) -> float:
        if not areas or side <= 1e-9:
            return float("inf")
        s = sum(areas)
        if s <= 1e-9:
            return float("inf")
        s2 = s * s
        side2 = side * side
        rmax = max(areas)
        rmin = min(areas)
        return max((side2 * rmax) / s2, s2 / max(1e-9, side2 * rmin))

    rx, ry, rw, rh = x, y, w, h
    idx = 0
    n = len(scaled)
    while idx < n and rw > 0.5 and rh > 0.5:
        # 顶层分组仅剩最后两项且剩余区域接近方形/较小项若竖切会变窄竖条时，优先上下叠放占满剩余宽度（避免窄条截断顶标头）
        if prefer_wide_pair and (n - idx) == 2 and rw >= rh:
            it1, a1 = scaled[idx]
            it2, a2 = scaled[idx + 1]
            small_col_w = min(a1, a2) / max(1e-9, rh)
            if (rw / max(1e-9, rh)) <= 1.35 or small_col_w < 170.0:
                h1 = rh * (a1 / max(1e-9, a1 + a2))
                h2 = max(0.0, rh - h1)
                result.append((it1, rx, ry, rw, h1))
                result.append((it2, rx, ry + h1, rw, h2))
                break
        short_side = min(rw, rh)
        row: list[tuple[dict[str, Any], float]] = [scaled[idx]]
        row_areas: list[float] = [scaled[idx][1]]
        idx += 1
        while idx < n:
            cand_area = scaled[idx][1]
            if _worst(row_areas + [cand_area], short_side) <= _worst(row_areas, short_side):
                row.append(scaled[idx])
                row_areas.append(cand_area)
                idx += 1
            else:
                break
        row_sum = sum(row_areas)
        if rw >= rh:
            # 沿左侧竖直排布一列
            col_w = min(rw, row_sum / max(1e-9, rh))
            cur_y = ry
            for it, area in row:
                ih = area / max(1e-9, col_w)
                result.append((it, rx, cur_y, col_w, ih))
                cur_y += ih
            rx += col_w
            rw = max(0.0, rw - col_w)
        else:
            # 沿顶部水平排布一行
            row_h_px = min(rh, row_sum / max(1e-9, rw))
            cur_x = rx
            for it, area in row:
                iw = area / max(1e-9, row_h_px)
                result.append((it, cur_x, ry, iw, row_h_px))
                cur_x += iw
            ry += row_h_px
            rh = max(0.0, rh - row_h_px)

    return result


def _draw_treemap(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    """渲染 Bruls-Huizing-van Wijk Squarified 矩形树图（支持嵌套分组与小块防溢出脚注）。"""
    unit = str(spec.get("unit") or "")
    show_percent = bool(spec.get("show_percent", True))
    raw_groups = spec.get("groups")
    raw_items = spec.get("items")

    is_nested = isinstance(raw_groups, list) and len(raw_groups) > 0
    if not is_nested and not (isinstance(raw_items, list) and len(raw_items) > 0):
        raise ValueError("treemap 需要非空的 items 或 groups。")

    series_pool = list(tokens["series"])
    if len(series_pool) < 8:
        series_pool = colorblind_safe_series(10, accent_hex=tokens["accent"])

    def _shade_for_child(base_hex: str, child_idx: int, total_children: int) -> str:
        L, C, h = hex_to_oklch(base_hex)
        if total_children <= 1:
            return nudge_away_from_tailwind(base_hex)
        frac = child_idx / max(1, total_children - 1)
        if tokens["is_dark"]:
            new_L = max(0.32, min(0.72, L - 0.06 + frac * 0.16))
        elif L < 0.60:
            # 深/中深色系保持在 [0.30, 0.54] 明度带，配合 _best_ink_on_bg 稳定输出纯白字 #FFFFFF，杜绝中深蓝底配黑字发闷
            new_L = max(0.30, min(0.54, max(0.32, L - 0.04) + frac * 0.18))
        else:
            # 浅色系保持在 [0.76, 0.88] 明度带，确保配深墨字通透明亮
            new_L = max(0.76, min(0.88, min(0.78, L) + frac * 0.10))
        new_C = max(0.03, C * (1.04 - frac * 0.22))
        return nudge_away_from_tailwind(oklch_to_hex(new_L, new_C, h))

    parts: list[str] = []
    defs: list[str] = []
    hidden_items: list[tuple[str, float, float]] = []

    area_x = pad_x
    area_y = plot_top + 6.0
    area_w = max(240.0, width - 2.0 * pad_x)
    # 预留底部 22px 供极小块脚注说明使用
    area_h = max(180.0, plot_h - 28.0)

    def _render_leaf(
        name: str,
        val: float,
        pct: float,
        gx: float,
        gy: float,
        gw: float,
        gh: float,
        fill_col: str,
        group_name: str = "",
        tile_idx: int = 0,
    ) -> None:
        inset = 1.5
        tx = gx + inset
        ty = gy + inset
        tw = max(1.0, gw - 2.0 * inset)
        th = max(1.0, gh - 2.0 * inset)
        v_txt = _fmt_num(val, unit)
        p_txt = f"{pct:.1f}%"
        val_line = f"{v_txt} ({p_txt})" if show_percent else v_txt
        prefix = f"{group_name} · " if group_name else ""
        tip = escape(f"{prefix}{name}：{v_txt}（占比 {p_txt}）")

        clip_id = f"tm-clip-{tile_idx}"
        defs.append(
            f'<clipPath id="{clip_id}"><rect x="{tx + 2.0:.1f}" y="{ty + 2.0:.1f}" '
            f'width="{max(1.0, tw - 4.0):.1f}" height="{max(1.0, th - 4.0):.1f}" /></clipPath>'
        )
        parts.append(
            f'<rect class="ed-mark treemap-tile" x="{tx:.1f}" y="{ty:.1f}" width="{tw:.1f}" height="{th:.1f}" '
            f'rx="4" fill="{fill_col}" stroke="{tokens["bg"]}" stroke-width="1" data-tip="{tip}" tabindex="0" />'
        )
        ink_col = _best_ink_on_bg(fill_col)
        if tw >= 84.0 and th >= 44.0:
            name_fs = 13.0 if (tw >= 140.0 and th >= 72.0) else 11.5
            sub_fs = 11.0 if name_fs >= 13.0 else 10.2
            name_disp = _truncate_text_to_width(name, tw - 14.0, name_fs)
            val_disp = _truncate_text_to_width(val_line, tw - 14.0, sub_fs)
            parts.append(
                f'<g clip-path="url(#{clip_id})">'
                f'<text x="{tx + 8.0:.1f}" y="{ty + name_fs + 7.0:.1f}" fill="{ink_col}" '
                f'font-family="{tokens["font_sans"]}" font-size="{name_fs:.1f}" font-weight="700">{escape(name_disp)}</text>'
                f'<text x="{tx + 8.0:.1f}" y="{ty + name_fs + sub_fs + 12.0:.1f}" fill="{ink_col}" opacity="0.9" '
                f'font-family="{tokens["font_num"]}" font-size="{sub_fs:.1f}" font-weight="600">{escape(val_disp)}</text></g>'
            )
        elif tw >= 46.0 and th >= 24.0:
            name_fs = 10.5
            name_disp = _truncate_text_to_width(name, tw - 10.0, name_fs)
            if name_disp:
                parts.append(
                    f'<g clip-path="url(#{clip_id})">'
                    f'<text x="{tx + 6.0:.1f}" y="{ty + th * 0.5 + 3.8:.1f}" fill="{ink_col}" '
                    f'font-family="{tokens["font_sans"]}" font-size="{name_fs:.1f}" font-weight="600">{escape(name_disp)}</text></g>'
                )
        else:
            hidden_items.append((name, val, pct))

    leaf_counter = 0
    if is_nested:
        group_nodes: list[dict[str, Any]] = []
        grand_total = 0.0
        for gi, g in enumerate(raw_groups):
            if not isinstance(g, dict):
                continue
            children = [
                {"name": str(c.get("name") or f"项 {ci + 1}"), "value": float(c.get("value", 0.0)), "highlight": bool(c.get("highlight"))}
                for ci, c in enumerate(g.get("items") or [])
                if isinstance(c, dict) and float(c.get("value", 0.0)) > 0.0
            ]
            if not children:
                continue
            g_sum = sum(c["value"] for c in children)
            grand_total += g_sum
            group_nodes.append({
                "name": str(g.get("name") or f"分组 {gi + 1}"),
                "value": g_sum,
                "items": children,
                "color": str(g.get("color") or series_pool[gi % len(series_pool)]),
            })
        if grand_total <= 0.0:
            raise ValueError("treemap 分组数据总和必须大于 0。")

        g_rects = _squarify_layout(group_nodes, area_x, area_y, area_w, area_h, prefer_wide_pair=True)
        # 最大余数法精确到 0.1%，保证顶层分组展示百分比严格加总 100.0%
        raw_tenths = [g_node["value"] / grand_total * 1000.0 for g_node, *_ in g_rects]
        floor_tenths = [int(math.floor(rt)) for rt in raw_tenths]
        rem_t = 1000 - sum(floor_tenths)
        for idx_t in sorted(range(len(raw_tenths)), key=lambda k: raw_tenths[k] - floor_tenths[k], reverse=True)[: max(0, rem_t)]:
            floor_tenths[idx_t] += 1
        for gi_r, (g_node, gx, gy, gw, gh) in enumerate(g_rects):
            g_pad = 3.0
            bx, by = gx + g_pad, gy + g_pad
            bw, bh = max(4.0, gw - 2.0 * g_pad), max(4.0, gh - 2.0 * g_pad)
            g_hdr_h = 22.0 if (bw >= 64.0 and bh >= 48.0) else 0.0
            g_bg = _interpolate_oklch(g_node["color"], tokens["bg"], 0.88 if not tokens["is_dark"] else 0.80)
            parts.append(
                f'<rect class="treemap-group" x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" '
                f'rx="5" fill="{g_bg}" stroke="{tokens["grid"]}" stroke-width="1" />'
            )
            if g_hdr_h > 0.0:
                g_pct = floor_tenths[gi_r] / 10.0
                g_hdr_txt = _truncate_text_to_width(f"{g_node['name']} ({g_pct:.1f}%)", bw - 12.0, 11.0)
                g_ink = ensure_contrast(g_node["color"], g_bg, dark_bg=tokens["is_dark"], min_ratio=4.5)
                parts.append(
                    f'<text x="{bx + 7.0:.1f}" y="{by + 15.0:.1f}" fill="{g_ink}" '
                    f'font-family="{tokens["font_sans"]}" font-size="11" font-weight="700">{escape(g_hdr_txt)}</text>'
                )
            inner_rects = _squarify_layout(
                g_node["items"],
                bx + 2.0,
                by + g_hdr_h + 2.0,
                max(2.0, bw - 4.0),
                max(2.0, bh - g_hdr_h - 4.0),
            )
            n_ch = len(inner_rects)
            for ci, (ch, cx, cy_r, cw, ch_h) in enumerate(inner_rects):
                col = tokens["accent"] if ch["highlight"] else _shade_for_child(g_node["color"], ci, n_ch)
                _render_leaf(
                    ch["name"],
                    ch["value"],
                    ch["value"] / grand_total * 100.0,
                    cx,
                    cy_r,
                    cw,
                    ch_h,
                    col,
                    group_name=g_node["name"],
                    tile_idx=leaf_counter,
                )
                leaf_counter += 1
    else:
        flat_nodes: list[dict[str, Any]] = []
        group_color_map: dict[str, str] = {}
        for idx, it in enumerate(raw_items):
            if not isinstance(it, dict):
                continue
            val = float(it.get("value", 0.0))
            if val <= 0.0:
                continue
            grp = str(it.get("group") or "")
            if grp and grp not in group_color_map:
                group_color_map[grp] = series_pool[len(group_color_map) % len(series_pool)]
            flat_nodes.append({
                "name": str(it.get("name") or f"项 {idx + 1}"),
                "value": val,
                "group": grp,
                "highlight": bool(it.get("highlight")),
                "color": it.get("color"),
            })
        grand_total = sum(n["value"] for n in flat_nodes)
        if grand_total <= 0.0:
            raise ValueError("treemap 扁平数据总和必须大于 0。")
        rects = _squarify_layout(flat_nodes, area_x, area_y, area_w, area_h)
        grp_seen: dict[str, int] = {}
        grp_totals: dict[str, int] = {}
        for n in flat_nodes:
            if n["group"]:
                grp_totals[n["group"]] = grp_totals.get(n["group"], 0) + 1
        for idx, (node, rx, ry, rw, rh) in enumerate(rects):
            if node["color"]:
                col = nudge_away_from_tailwind(str(node["color"]))
            elif node["highlight"]:
                col = tokens["accent"]
            elif node["group"]:
                gi = grp_seen.get(node["group"], 0)
                grp_seen[node["group"]] = gi + 1
                col = _shade_for_child(group_color_map[node["group"]], gi, grp_totals[node["group"]])
            else:
                col = series_pool[idx % len(series_pool)]
            _render_leaf(
                node["name"],
                node["value"],
                node["value"] / grand_total * 100.0,
                rx,
                ry,
                rw,
                rh,
                col,
                group_name=node["group"],
                tile_idx=leaf_counter,
            )
            leaf_counter += 1

    if hidden_items:
        foot_items = [f"{nm} {_fmt_num(v, unit)} ({p:.1f}%)" for nm, v, p in hidden_items[:6]]
        extra = f" 等共 {len(hidden_items)} 项" if len(hidden_items) > 6 else ""
        foot_txt = _truncate_text_to_width("小面积项：" + "、".join(foot_items) + extra, area_w, 10.5)
        parts.append(
            f'<text class="treemap-footnote" x="{area_x:.1f}" y="{area_y + area_h + 17.0:.1f}" '
            f'fill="{tokens["ink_muted"]}" font-family="{tokens["font_sans"]}" font-size="10.5">{escape(foot_txt)}</text>'
        )

    return "\n".join(defs), "\n".join(parts)


def _draw_ridgeline(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    """渲染分组核密度分布山脊图（纯 NumPy Silverman 带宽高斯 KDE + Joy Plot 立体遮挡叠层）。"""
    import numpy as np

    raw_groups = spec.get("groups") or []
    if not raw_groups:
        raise ValueError("ridgeline 需要非空的 groups 列表。")

    unit = str(spec.get("unit") or "")
    overlap = max(0.0, min(0.82, float(spec.get("overlap", 0.45))))
    show_mean = bool(spec.get("show_mean", True))
    x_label = str(spec.get("x_label") or "").strip()

    parsed: list[dict[str, Any]] = []
    all_raw_x: list[float] = []
    max_bw = 0.0
    for idx, g in enumerate(raw_groups):
        if not isinstance(g, dict):
            continue
        name = str(g.get("name") or f"组 {idx + 1}")
        hl = bool(g.get("highlight"))
        if g.get("values") is not None:
            arr = np.asarray([float(v) for v in g["values"] if v is not None and math.isfinite(float(v))], dtype=float)
            if arr.size == 0:
                continue
            n = arr.size
            std = float(np.std(arr, ddof=1)) if n > 1 else 0.0
            iqr = float(np.percentile(arr, 75) - np.percentile(arr, 25)) if n > 1 else 0.0
            sigma = min(std, iqr / 1.34) if (iqr > 1e-9 and std > 1e-9) else max(std, iqr / 1.34)
            bw = 0.9 * sigma * (n ** (-0.2)) if sigma > 1e-9 else 0.0
            max_bw = max(max_bw, bw)
            all_raw_x.extend([float(np.min(arr)), float(np.max(arr))])
            parsed.append({"name": name, "highlight": hl, "mode": "values", "arr": arr, "bw": bw, "mean": float(np.mean(arr)), "color": g.get("color")})
        elif g.get("x") is not None and g.get("y") is not None:
            gx = np.asarray([float(v) for v in g["x"]], dtype=float)
            gy = np.asarray([max(0.0, float(v)) for v in g["y"]], dtype=float)
            if gx.size < 2 or gx.size != gy.size:
                continue
            order = np.argsort(gx)
            gx, gy = gx[order], gy[order]
            all_raw_x.extend([float(gx[0]), float(gx[-1])])
            wsum = float(np.sum(gy))
            mean_val = float(np.sum(gx * gy) / wsum) if wsum > 1e-9 else float(np.mean(gx))
            parsed.append({"name": name, "highlight": hl, "mode": "precomputed", "gx": gx, "gy": gy, "mean": mean_val, "color": g.get("color")})

    if not parsed:
        raise ValueError("ridgeline 缺少有效分布数据。")

    raw_lo, raw_hi = min(all_raw_x), max(all_raw_x)
    raw_span = max(1e-6, raw_hi - raw_lo)
    pad_domain = max(max_bw * 2.2, raw_span * 0.08)
    all_non_neg = (raw_lo >= 0.0) and bool(spec.get("clip_non_negative", True))
    if spec.get("x_min") is not None:
        domain_lo = float(spec["x_min"])
    elif all_non_neg:
        domain_lo = max(0.0, raw_lo - pad_domain)
    else:
        domain_lo = raw_lo - pad_domain
    x_lo, x_hi, x_ticks = _nice_ticks(domain_lo, raw_hi + pad_domain, count=6)
    if all_non_neg and x_lo < 0.0:
        x_lo = 0.0
        x_ticks = [tv for tv in x_ticks if tv >= -1e-9]
        if not x_ticks or abs(x_ticks[0]) > 1e-6:
            x_ticks = [0.0] + x_ticks
    xs = np.linspace(x_lo, x_hi, 160)

    # 计算并归一化各组密度曲线（非负物理量采用 x=0 镜像反射核密度边界修正并截断于 x >= 0）
    for item in parsed:
        if item["mode"] == "values":
            arr = item["arr"]
            bw = item["bw"] if item["bw"] > 1e-9 else max(1e-6, (x_hi - x_lo) * 0.035)
            diff = (xs[:, None] - arr[None, :]) / bw
            dens = np.mean(np.exp(-0.5 * diff * diff), axis=1) / (bw * math.sqrt(2.0 * math.pi))
            if all_non_neg:
                diff_ref = (xs[:, None] + arr[None, :]) / bw
                dens = dens + np.mean(np.exp(-0.5 * diff_ref * diff_ref), axis=1) / (bw * math.sqrt(2.0 * math.pi))
        else:
            dens = np.interp(xs, item["gx"], item["gy"], left=0.0, right=0.0)
        peak = float(np.max(dens))
        item["norm_y"] = (dens / peak) if peak > 1e-12 else np.zeros_like(xs)

    n_grp = len(parsed)
    val_dec = _infer_decimals([it["mean"] for it in parsed], max_dec=1)
    left_w = max(78.0, min(width * 0.24, max(_estimate_text_width(it["name"], 12.5) for it in parsed) + 18.0))
    right_w = (max(68.0, max(_estimate_text_width(f"均值 {_fmt_num(it['mean'], unit, decimals=val_dec)}", 10.5) for it in parsed) + 20.0)) if show_mean else 14.0
    px_left = pad_x + left_w
    px_right = width - pad_x - right_w
    py_top = plot_top + 14.0
    py_bot = plot_top + plot_h - (44.0 if x_label else 28.0)

    avail_h = max(90.0, py_bot - py_top)
    ridge_ratio = 1.0 / max(0.18, 1.0 - overlap)
    step_y = avail_h / max(1.0, (n_grp - 1) + ridge_ratio)
    ridge_h = step_y * ridge_ratio

    def x_at(v: float) -> float:
        return px_left + ((v - x_lo) / max(1e-9, x_hi - x_lo)) * (px_right - px_left)

    parts: list[str] = []
    # 垂直辅助网格线 + 底部 X 轴刻度
    for tv in x_ticks:
        tx = x_at(tv)
        parts.append(
            f'<line x1="{tx:.1f}" y1="{py_top:.1f}" x2="{tx:.1f}" y2="{py_bot:.1f}" '
            f'stroke="{tokens["grid"]}" stroke-width="0.85" />'
        )
        parts.append(
            f'<text x="{tx:.1f}" y="{py_bot + 16.0:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11">{escape(_fmt_num(tv, unit, decimals=val_dec))}</text>'
        )
    if x_label:
        parts.append(
            f'<text x="{(px_left + px_right) * 0.5:.1f}" y="{py_bot + 34.0:.1f}" text-anchor="middle" '
            f'fill="{tokens["ink_sec"]}" font-family="{tokens["font_sans"]}" font-size="11.5" font-weight="600">{escape(x_label)}</text>'
        )

    # 为各组分配不重复的高区分色：当存在 highlight 组时，将 accent 色保留给 highlight 组，首尾绝不撞色
    has_hl = any(it["highlight"] and not it["color"] for it in parsed)
    acc_hex_up = tokens["accent"].upper()
    _, _, acc_hue = hex_to_oklch(tokens["accent"])
    raw_pool = list(tokens["series"])
    if len(raw_pool) < n_grp + 2:
        raw_pool.extend(colorblind_safe_series(max(8, n_grp + 2), accent_hex=tokens["accent"]))
    non_hl_pool: list[str] = []
    seen_hues: list[float] = []
    for c_hex in raw_pool:
        c_up = nudge_away_from_tailwind(c_hex).upper()
        _, c_ch, c_h = hex_to_oklch(c_up)
        if has_hl and (c_up == acc_hex_up or (c_ch > 0.03 and min(abs(c_h - acc_hue), 360.0 - abs(c_h - acc_hue)) < 24.0)):
            continue
        if any(min(abs(c_h - sh), 360.0 - abs(c_h - sh)) < 18.0 for sh in seen_hues):
            continue
        non_hl_pool.append(c_up)
        seen_hues.append(c_h)
    if len(non_hl_pool) < n_grp:
        for c_hex in colorblind_safe_series(max(8, n_grp + 3), accent_hex=tokens["accent"]):
            c_up = nudge_away_from_tailwind(c_hex).upper()
            if c_up not in non_hl_pool and (not has_hl or c_up != acc_hex_up):
                non_hl_pool.append(c_up)
    if not non_hl_pool:
        non_hl_pool = list(tokens["series"])
    non_hl_idx = 0

    # 自上而下叠层绘制（经典 Joy Plot：下方山脊覆盖上方山脊，带背景色外描边呈现清晰层次）
    for gi, item in enumerate(parsed):
        base_y = py_top + ridge_h + gi * step_y
        ny = item["norm_y"]
        if item["color"]:
            col = nudge_away_from_tailwind(str(item["color"]))
        elif item["highlight"]:
            col = tokens["accent"]
        else:
            col = non_hl_pool[non_hl_idx % len(non_hl_pool)]
            non_hl_idx += 1

        top_pts = [(x_at(float(xv)), base_y - float(yv) * ridge_h) for xv, yv in zip(xs, ny)]
        curve_d = " ".join(f"{'M' if i == 0 else 'L'} {px:.1f} {py:.1f}" for i, (px, py) in enumerate(top_pts))
        area_d = f"{curve_d} L {px_right:.1f} {base_y:.1f} L {px_left:.1f} {base_y:.1f} Z"
        fill_op = "0.86" if item["highlight"] else "0.74"
        mean_txt = _fmt_num(item["mean"], unit, decimals=val_dec)
        tip = escape(f"{item['name']}：均值 {mean_txt}")

        parts.append(
            f'<path class="ridge-occlude" d="{area_d}" fill="{tokens["bg"]}" stroke="none" />'
        )

        parts.append(
            f'<path class="ed-mark ridge-path" data-series="{escape(item["name"])}" d="{area_d}" fill="{col}" fill-opacity="{fill_op}" '
            f'data-tip="{tip}" tabindex="0" />'
        )
        parts.append(
            f'<path class="ed-series-line" data-series="{escape(item["name"])}" d="{curve_d}" fill="none" stroke="{tokens["bg"]}" stroke-width="2.6" stroke-linejoin="round" />'
        )
        parts.append(
            f'<path class="ed-series-line" data-series="{escape(item["name"])}" d="{curve_d}" fill="none" stroke="{col}" stroke-width="1.8" stroke-linejoin="round" />'
        )
        parts.append(
            f'<line data-series="{escape(item["name"])}" x1="{px_left:.1f}" y1="{base_y:.1f}" x2="{px_right:.1f}" y2="{base_y:.1f}" '
            f'stroke="{tokens["axis"]}" stroke-width="0.9" />'
        )

        # 左侧清晰右对齐组名
        parts.append(
            f'<text class="ed-mark" data-series="{escape(item["name"])}" tabindex="0" x="{px_left - 12.0:.1f}" y="{base_y - 3.0:.1f}" text-anchor="end" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{"700" if item["highlight"] else "600"}">'
            f'{escape(item["name"])}</text>'
        )

        if show_mean:
            mx = max(px_left, min(px_right, x_at(item["mean"])))
            m_dens = float(np.interp(item["mean"], xs, ny))
            my_top = base_y - m_dens * ridge_h
            line_ink = _best_ink_on_bg(col)
            parts.append(
                f'<line class="ridge-mean-line" data-series="{escape(item["name"])}" x1="{mx:.1f}" y1="{my_top:.1f}" x2="{mx:.1f}" y2="{base_y:.1f}" '
                f'stroke="{line_ink}" stroke-width="1.5" stroke-dasharray="3 2.5" />'
            )
            pill_txt = f"均值 {mean_txt}"
            pill_w = _estimate_text_width(pill_txt, 10.5) + 12.0
            pill_x = px_right + 8.0
            pill_y = base_y - 16.0
            pill_col = ensure_contrast(col, tokens["pill_bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
            parts.append(
                f'<rect class="ridge-mean-pill" data-series="{escape(item["name"])}" x="{pill_x:.1f}" y="{pill_y:.1f}" width="{pill_w:.1f}" height="18" '
                f'rx="9" fill="{tokens["pill_bg"]}" stroke="{tokens["pill_border"]}" stroke-width="0.9" />'
            )
            parts.append(
                f'<text data-series="{escape(item["name"])}" x="{pill_x + pill_w * 0.5:.1f}" y="{pill_y + 12.6:.1f}" text-anchor="middle" fill="{pill_col}" '
                f'font-family="{tokens["font_num"]}" font-size="10.5" font-weight="700">{escape(pill_txt)}</text>'
            )

    return "", "\n".join(parts)


def _default_plot_height(chart_type: str, spec: dict[str, Any]) -> int:
    """按图型与数据规模计算默认绘图区逻辑高度（px）。"""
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
    if chart_type == "small_multiples":
        series = spec.get("series") or []
        cols = int(spec.get("cols") or (2 if len(series) <= 4 else 3))
        rows = max(1, math.ceil(len(series) / max(1, cols)))
        return rows * 170 + max(0, rows - 1) * 14 + 20
    if chart_type == "marimekko":
        return 390
    if chart_type == "fan_forecast":
        return 360
    if chart_type == "bullet_target":
        n = len(spec.get("items") or [])
        return max(260, min(620, n * 58 + 72))
    if chart_type == "cohort_heatmap":
        n = len(spec.get("rows") or [])
        return max(260, min(620, n * 42 + 96))
    if chart_type == "stacked_bar_100":
        orientation = str(spec.get("orientation") or "horizontal").strip().lower()
        if orientation == "vertical":
            return 370
        n = len(spec.get("categories") or [])
        return max(260, min(620, n * 46 + 88))
    if chart_type == "sparkline_table":
        n = len(spec.get("rows") or [])
        return max(220, min(720, 44 + n * 42 + 16))
    if chart_type == "hex_tile_map":
        return 470
    if chart_type == "treemap":
        return 420
    if chart_type == "ridgeline":
        n = len(spec.get("groups") or [])
        return max(280, min(680, n * 58 + 86))
    return 360
