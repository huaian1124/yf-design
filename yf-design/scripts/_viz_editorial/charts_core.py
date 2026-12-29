"""yf-design 10 类基础商业与数据新闻 SVG 图表绘制引擎。"""
from __future__ import annotations

from html import escape
import math
from typing import Any

from palette import check_wcag_contrast, ensure_contrast

from .tokens import (
    _best_ink_on_bg,
    _estimate_text_width,
    _fmt_num,
    _infer_decimals,
    _nice_ticks,
    _render_wrapped_legend,
    solve_label_collisions,
)


def _draw_story_line(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    x_labels = [str(v) for v in (spec.get("x") or spec.get("x_labels") or spec.get("labels") or [])]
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
        ser_attr = escape(s["name"])
        parts.append(
            f'<path class="ed-series-line" data-series="{ser_attr}" d="{path_d}" fill="none" stroke="{col}" stroke-width="{sw}" '
            f'stroke-linecap="round" stroke-linejoin="round" opacity="{op}" />'
        )
        for i, (px, py) in enumerate(pts):
            tip = escape(f"{s['name']} · {x_labels[i]}：{_fmt_num(s['values'][i], unit)}")
            r = "4.2" if (i == len(pts) - 1 and s["highlight"]) else ("3.5" if i == len(pts) - 1 else "2.8")
            fill_c = col if i == len(pts) - 1 else tokens["bg"]
            parts.append(
                f'<circle class="ed-mark" data-series="{ser_attr}" cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{fill_c}" '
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
        ser_attr = escape(s["name"])
        col_txt = ensure_contrast(s["color"], tokens["bg"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        if abs(sy - ey) > 1.5 or (lbl_x - end_x) > 12.0:
            mid_x = end_x + (lbl_x - end_x) * 0.5
            parts.append(
                f'<path class="ed-series-line" data-series="{ser_attr}" d="M {end_x + 5:.1f},{ey:.1f} L {mid_x:.1f},{ey:.1f} L {lbl_x - 4:.1f},{sy:.1f}" '
                f'fill="none" stroke="{s["color"]}" stroke-width="1.1" opacity="0.65" />'
            )
        val_txt = _fmt_num(s["values"][-1], unit)
        fw = "700" if s["highlight"] else "600"
        parts.append(
            f'<text class="ed-mark" data-series="{ser_attr}" tabindex="0" x="{lbl_x:.1f}" y="{sy + 4:.1f}" fill="{col_txt}" '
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
    periods = [str(p) for p in (spec.get("periods") or spec.get("x") or spec.get("x_labels") or spec.get("labels") or [])]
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
            f'<path class="ed-series-line" data-series="{escape(s["name"])}" d="{" ".join(segs)}" fill="none" stroke="{col}" stroke-width="{sw}" '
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
                f'<circle class="ed-mark" data-series="{escape(s["name"])}" cx="{px:.1f}" cy="{py:.1f}" r="{r_rad}" fill="{fill_c}" '
                f'stroke="{col}" stroke-width="2" data-tip="{tip}" tabindex="0" />'
            )
            parts.append(
                f'<text data-series="{escape(s["name"])}" x="{px:.1f}" y="{py + 4:.1f}" text-anchor="middle" fill="{num_c}" '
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
            f'<text class="ed-mark" data-series="{escape(s["name"])}" tabindex="0" x="{px_left - 18:.1f}" y="{left_ys[idx] + 4.5:.1f}" text-anchor="end" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">{escape(s["name"])}</text>'
        )
        parts.append(
            f'<text class="ed-mark" data-series="{escape(s["name"])}" tabindex="0" x="{px_right + 18:.1f}" y="{right_ys[idx] + 4.5:.1f}" text-anchor="start" fill="{txt_col}" '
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
            f'<line class="ed-mark ed-series-line" data-series="{escape(str(it["label"]))}" x1="{x_l:.1f}" y1="{ly:.1f}" x2="{x_r:.1f}" y2="{ry:.1f}" '
            f'stroke="{col}" stroke-width="{sw}" stroke-linecap="round" data-tip="{tip}" tabindex="0" />'
        )
        parts.append(f'<circle class="ed-mark" data-series="{escape(str(it["label"]))}" cx="{x_l:.1f}" cy="{ly:.1f}" r="{"5" if is_hl else "3.8"}" fill="{col}" />')
        parts.append(f'<circle class="ed-mark" data-series="{escape(str(it["label"]))}" cx="{x_r:.1f}" cy="{ry:.1f}" r="{"5" if is_hl else "3.8"}" fill="{col}" />')

        if abs(sly - ly) > 1.5:
            parts.append(
                f'<line class="ed-series-line" data-series="{escape(str(it["label"]))}" x1="{x_l - 6:.1f}" y1="{ly:.1f}" x2="{x_l - 14:.1f}" y2="{sly:.1f}" '
                f'stroke="{col}" stroke-width="1" opacity="0.6" />'
            )
        if abs(sry - ry) > 1.5:
            parts.append(
                f'<line class="ed-series-line" data-series="{escape(str(it["label"]))}" x1="{x_r + 6:.1f}" y1="{ry:.1f}" x2="{x_r + 14:.1f}" y2="{sry:.1f}" '
                f'stroke="{col}" stroke-width="1" opacity="0.6" />'
            )
        fw = "700" if is_hl else "500"
        parts.append(
            f'<text class="ed-mark" data-series="{escape(str(it["label"]))}" tabindex="0" x="{x_l - 16:.1f}" y="{sly + 4.2:.1f}" text-anchor="end" fill="{txt_col}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="{fw}">'
            f'{escape(str(it["label"]))}  <tspan font-family="{tokens["font_num"]}" font-weight="700">{escape(_fmt_num(lv, unit, decimals=val_dec))}</tspan></text>'
        )
        parts.append(
            f'<text class="ed-mark" data-series="{escape(str(it["label"]))}" tabindex="0" x="{x_r + 16:.1f}" y="{sry + 4.2:.1f}" text-anchor="start" fill="{txt_col}" '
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


def _draw_small_multiples(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    x_labels = [str(v) for v in (spec.get("x") or spec.get("x_labels") or spec.get("labels") or [])]
    raw_series = spec.get("series") or []
    if not x_labels or not raw_series:
        raise ValueError("small_multiples 需要非空的 x 与 series。")
    unit = str(spec.get("unit") or "")
    shared_y = bool(spec.get("shared_y", True))
    show_ghost = bool(spec.get("show_ghost", True))
    n_series = len(raw_series)
    cols = max(1, min(n_series, int(spec.get("cols") or (2 if n_series <= 4 else 3))))
    rows = max(1, math.ceil(n_series / cols))

    all_vals: list[float] = []
    series_list: list[dict[str, Any]] = []
    for idx, s in enumerate(raw_series):
        vals = [float(v) for v in (s.get("values") or [])]
        if len(vals) != len(x_labels):
            raise ValueError(f"small_multiples 系列 {s.get('name', idx)!r} 长度与 x 不一致。")
        all_vals.extend(vals)
        col = str(s.get("color") or tokens["series"][idx % len(tokens["series"])])
        series_list.append({
            "name": str(s.get("name") or f"系列 {idx + 1}"),
            "values": vals,
            "highlight": bool(s.get("highlight", False)),
            "color": col,
        })

    val_dec = _infer_decimals(all_vals, max_dec=1)
    global_lo, global_hi, global_ticks = _nice_ticks(min(all_vals), max(all_vals), count=3, include_zero=bool(spec.get("y_zero", False)))
    tick_dec = _infer_decimals(global_ticks, max_dec=1)

    gap_x = 14.0
    gap_y = 14.0
    usable_w = width - 2 * pad_x
    usable_h = max(140.0, plot_h - 10.0)
    card_w = (usable_w - gap_x * (cols - 1)) / cols
    card_h = (usable_h - gap_y * (rows - 1)) / rows

    defs: list[str] = []
    parts: list[str] = []

    for idx, s in enumerate(series_list):
        r = idx // cols
        c = idx % cols
        cx = pad_x + c * (card_w + gap_x)
        cy = plot_top + 4.0 + r * (card_h + gap_y)
        col = s["color"]
        col_txt = ensure_contrast(col, tokens["surface"], dark_bg=tokens["is_dark"], min_ratio=4.5)
        border_col = col if s["highlight"] else tokens["grid"]
        border_w = "1.6" if s["highlight"] else "1"

        parts.append(
            f'<rect class="sm-panel" data-series="{escape(s["name"])}" x="{cx:.1f}" y="{cy:.1f}" width="{card_w:.1f}" height="{card_h:.1f}" '
            f'rx="8" fill="{tokens["surface"]}" stroke="{border_col}" stroke-width="{border_w}" />'
        )
        # 面板顶栏：左置系列名，右置期末值与较期初变化
        last_v = s["values"][-1]
        first_v = s["values"][0]
        delta_v = last_v - first_v
        delta_unit = "pp" if unit == "%" else unit
        delta_txt = _fmt_num(delta_v, delta_unit, signed=True, decimals=val_dec)
        end_txt = _fmt_num(last_v, unit, decimals=val_dec)
        delta_col = ensure_contrast(
            tokens["pos"] if delta_v >= 0 else tokens["neg"],
            tokens["surface"],
            dark_bg=tokens["is_dark"],
            min_ratio=4.5,
        )
        parts.append(
            f'<text class="ed-mark" data-series="{escape(s["name"])}" tabindex="0" x="{cx + 12.0:.1f}" y="{cy + 21.0:.1f}" fill="{tokens["ink"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="12.5" font-weight="700">{escape(s["name"])}</text>'
        )
        parts.append(
            f'<text class="ed-mark" data-series="{escape(s["name"])}" x="{cx + card_w - 12.0:.1f}" y="{cy + 21.0:.1f}" text-anchor="end" fill="{col_txt}" '
            f'font-family="{tokens["font_num"]}" font-size="12.5" font-weight="700">{escape(end_txt)} '
            f'<tspan fill="{delta_col}" font-size="10.5" font-weight="600">({escape(delta_txt)})</tspan></text>'
        )

        # 微面板内部绘图区
        if shared_y:
            y_lo, y_hi, y_ticks = global_lo, global_hi, global_ticks
            t_dec = tick_dec
        else:
            y_lo, y_hi, y_ticks = _nice_ticks(min(s["values"]), max(s["values"]), count=3, include_zero=bool(spec.get("y_zero", False)))
            t_dec = _infer_decimals(y_ticks, max_dec=1)

        show_y_labels = (c == 0) or (not shared_y)
        left_pad = (max(36.0, max(_estimate_text_width(_fmt_num(t, unit, decimals=t_dec), 10.0) for t in y_ticks) + 12.0)) if show_y_labels else 14.0
        px0 = cx + left_pad
        px1 = cx + card_w - 14.0
        py0 = cy + 36.0
        py1 = cy + card_h - 24.0

        def x_at(i: int, _px0: float = px0, _px1: float = px1) -> float:
            if len(x_labels) == 1:
                return (_px0 + _px1) * 0.5
            return _px0 + (i / float(len(x_labels) - 1)) * max(10.0, _px1 - _px0)

        def y_at(v: float, _lo: float = y_lo, _hi: float = y_hi, _py0: float = py0, _py1: float = py1) -> float:
            return _py1 - ((v - _lo) / max(1e-9, _hi - _lo)) * max(10.0, _py1 - _py0)

        # 水平参考网格与 Y 轴刻度（仅外侧/非共享时显示）
        for tv in y_ticks:
            ty = y_at(tv)
            parts.append(
                f'<line x1="{px0:.1f}" y1="{ty:.1f}" x2="{px1:.1f}" y2="{ty:.1f}" '
                f'stroke="{tokens["grid"]}" stroke-width="0.9" opacity="0.85" />'
            )
            if show_y_labels:
                parts.append(
                    f'<text x="{px0 - 6.0:.1f}" y="{ty + 3.5:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
                    f'font-family="{tokens["font_num"]}" font-size="10">{escape(_fmt_num(tv, unit, decimals=t_dec))}</text>'
                )

        # 幽灵参照背景线（其余所有系列）
        if show_ghost and n_series > 1:
            for g_idx, gs in enumerate(series_list):
                if g_idx == idx:
                    continue
                g_pts = [(x_at(i), y_at(v)) for i, v in enumerate(gs["values"])]
                g_d = "M " + " L ".join(f"{gx:.1f},{gy:.1f}" for gx, gy in g_pts)
                parts.append(
                    f'<path class="sm-ghost" data-series="{escape(gs["name"])}" d="{g_d}" fill="none" stroke="{tokens["axis"]}" '
                    f'stroke-width="1.15" stroke-linecap="round" stroke-linejoin="round" opacity="0.28" />'
                )

        # 当前焦点系列渐变面积 + 粗线 + 交互节点
        pts = [(x_at(i), y_at(v)) for i, v in enumerate(s["values"])]
        path_d = "M " + " L ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
        gid = f"smAreaGrad_{idx}"
        defs.append(
            f'<linearGradient id="{gid}" x1="0" y1="0" x2="0" y2="1">'
            f'<stop offset="0%" stop-color="{col}" stop-opacity="0.22" />'
            f'<stop offset="100%" stop-color="{col}" stop-opacity="0.0" />'
            f"</linearGradient>"
        )
        area_d = f"{path_d} L {pts[-1][0]:.1f},{py1:.1f} L {pts[0][0]:.1f},{py1:.1f} Z"
        parts.append(f'<path data-series="{escape(s["name"])}" d="{area_d}" fill="url(#{gid})" />')
        parts.append(
            f'<path class="ed-series-line" data-series="{escape(s["name"])}" d="{path_d}" fill="none" stroke="{col}" stroke-width="2.6" '
            f'stroke-linecap="round" stroke-linejoin="round" />'
        )
        for i, (px, py) in enumerate(pts):
            tip = escape(f"{s['name']} · {x_labels[i]}：{_fmt_num(s['values'][i], unit, decimals=val_dec)}")
            is_end = i == len(pts) - 1
            r_pt = "3.8" if is_end else "2.2"
            fill_pt = col if is_end else tokens["surface"]
            parts.append(
                f'<circle class="ed-mark" data-series="{escape(s["name"])}" cx="{px:.1f}" cy="{py:.1f}" r="{r_pt}" fill="{fill_pt}" '
                f'stroke="{col}" stroke-width="1.6" data-tip="{tip}" tabindex="0" />'
            )

        # 仅标首末 X 轴起止期别，彻底避免噪音
        parts.append(
            f'<text x="{px0:.1f}" y="{py1 + 15.0:.1f}" text-anchor="start" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_sans"]}" font-size="10">{escape(x_labels[0])}</text>'
        )
        if len(x_labels) > 1:
            parts.append(
                f'<text x="{px1:.1f}" y="{py1 + 15.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="10">{escape(x_labels[-1])}</text>'
            )

    return "\n".join(defs), "\n".join(parts)


def _draw_marimekko(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    width: int,
    plot_top: float,
    plot_h: float,
    pad_x: float,
) -> tuple[str, str]:
    raw_cols = spec.get("columns") or []
    if not raw_cols:
        raise ValueError("marimekko 需要非空的 columns。")
    size_unit = str(spec.get("size_unit") or spec.get("unit") or "")
    if size_unit == "%":
        size_unit = ""

    cols_data: list[dict[str, Any]] = []
    seg_order: list[str] = []
    for c_idx, col_item in enumerate(raw_cols):
        lbl = str(col_item.get("label") or f"列 {c_idx + 1}")
        raw_segs = col_item.get("segments") or []
        segs: list[dict[str, Any]] = []
        seg_sum = 0.0
        for s_item in raw_segs:
            sname = str(s_item.get("name") or "")
            sval = max(0.0, float(s_item.get("value", 0.0)))
            seg_sum += sval
            if sname and sname not in seg_order:
                seg_order.append(sname)
            segs.append({"name": sname, "value": sval})
        tot = float(col_item.get("total") if col_item.get("total") is not None else seg_sum)
        tot = max(1e-6, tot)
        cols_data.append({"label": lbl, "total": tot, "segments": segs, "seg_sum": max(1e-6, seg_sum)})

    grand_total = sum(c["total"] for c in cols_data)
    seg_colors = {
        name: tokens["series"][i % len(tokens["series"])]
        for i, name in enumerate(seg_order)
    }

    parts: list[str] = []
    leg_svg, leg_h = _render_wrapped_legend(
        [(name, seg_colors[name]) for name in seg_order],
        pad_x,
        plot_top + 14.0,
        width - 2 * pad_x,
        tokens,
    )
    # 可点击/键盘聚焦的自动换行图例（与 _render_wrapped_legend 几何一致）
    cur_lx = pad_x
    cur_ly = plot_top + 14.0
    leg_row_h = 20.0
    leg_rows = 1 if seg_order else 0
    for name in seg_order:
        color = seg_colors[name]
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

    left_w = 46.0
    px_left = pad_x + left_w
    px_right = width - pad_x - 8.0
    py_top = plot_top + leg_h + 36.0
    py_bot = plot_top + plot_h - 18.0
    area_h = max(80.0, py_bot - py_top)

    # 左侧 0% / 50% / 100% 刻度
    for pct in (0, 50, 100):
        ty = py_bot - (pct / 100.0) * area_h
        parts.append(
            f'<line x1="{px_left:.1f}" y1="{ty:.1f}" x2="{px_right:.1f}" y2="{ty:.1f}" '
            f'stroke="{tokens["axis"] if pct == 0 else tokens["grid"]}" stroke-width="{1.2 if pct == 0 else 0.9}" />'
        )
        parts.append(
            f'<text x="{px_left - 8.0:.1f}" y="{ty + 4.0:.1f}" text-anchor="end" fill="{tokens["ink_muted"]}" '
            f'font-family="{tokens["font_num"]}" font-size="11">{pct}%</text>'
        )

    col_gap = 2.5
    usable_w = max(80.0, (px_right - px_left) - col_gap * max(0, len(cols_data) - 1))
    cur_x = px_left

    for c_item in cols_data:
        share_x = c_item["total"] / grand_total
        cw = usable_w * share_x
        cx_mid = cur_x + cw * 0.5
        col_pct_str = f"{share_x * 100.0:.0f}%"
        size_str = _fmt_num(c_item["total"], size_unit) if size_unit else col_pct_str

        # 列顶标签（窄列自动精简避免重叠）
        if cw >= max(46.0, _estimate_text_width(c_item["label"], 12.0) + 6.0):
            parts.append(
                f'<text x="{cx_mid:.1f}" y="{py_top - 20.0:.1f}" text-anchor="middle" fill="{tokens["ink"]}" '
                f'font-family="{tokens["font_sans"]}" font-size="12" font-weight="700">{escape(c_item["label"])}</text>'
            )
            sub_hdr = f"{col_pct_str} · {size_str}" if (size_unit and cw >= 98.0) else col_pct_str
            parts.append(
                f'<text x="{cx_mid:.1f}" y="{py_top - 6.0:.1f}" text-anchor="middle" fill="{tokens["ink_muted"]}" '
                f'font-family="{tokens["font_num"]}" font-size="10.5" font-weight="600">{escape(sub_hdr)}</text>'
            )
        elif cw >= 24.0:
            parts.append(
                f'<text x="{cx_mid:.1f}" y="{py_top - 8.0:.1f}" text-anchor="middle" fill="{tokens["ink_sec"]}" '
                f'font-family="{tokens["font_num"]}" font-size="10" font-weight="700">{escape(col_pct_str)}</text>'
            )

        # 列内由下至上堆叠至 100%
        acc_y = py_bot
        for seg in c_item["segments"]:
            pct = (seg["value"] / c_item["seg_sum"]) * 100.0
            sh = (pct / 100.0) * area_h
            sy = acc_y - sh
            scol = seg_colors.get(seg["name"], tokens["accent"])
            pct_txt = f"{pct:.0f}%" if pct >= 9.5 or abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
            tip_size = f"（规模 {_fmt_num(c_item['total'], size_unit)}，列占比 {col_pct_str}）" if size_unit else f"（列占比 {col_pct_str}）"
            tip = escape(f"{c_item['label']} · {seg['name']}：{pct_txt}{tip_size}")
            parts.append(
                f'<rect class="ed-mark marimekko-cell" data-series="{escape(seg["name"])}" x="{cur_x:.2f}" y="{sy:.2f}" width="{cw:.2f}" height="{max(0.8, sh):.2f}" '
                f'fill="{scol}" stroke="{tokens["bg"]}" stroke-width="0.9" data-tip="{tip}" tabindex="0" />'
            )

            # 面积充足时内嵌 WCAG 高对比直标
            txt_col = _best_ink_on_bg(scol)
            need_pct_w = _estimate_text_width(pct_txt, 11.0) + 10.0
            need_name_w = _estimate_text_width(seg["name"], 11.0) + 12.0
            if cw >= max(68.0, need_name_w, need_pct_w) and sh >= 36.0:
                parts.append(
                    f'<text x="{cx_mid:.1f}" y="{sy + sh * 0.5 - 3.0:.1f}" text-anchor="middle" fill="{txt_col}" '
                    f'font-family="{tokens["font_sans"]}" font-size="11" font-weight="700">{escape(seg["name"])}</text>'
                )
                parts.append(
                    f'<text x="{cx_mid:.1f}" y="{sy + sh * 0.5 + 11.5:.1f}" text-anchor="middle" fill="{txt_col}" '
                    f'font-family="{tokens["font_num"]}" font-size="11" font-weight="600">{escape(pct_txt)}</text>'
                )
            elif cw >= max(34.0, need_pct_w) and sh >= 19.0:
                parts.append(
                    f'<text x="{cx_mid:.1f}" y="{sy + sh * 0.5 + 4.0:.1f}" text-anchor="middle" fill="{txt_col}" '
                    f'font-family="{tokens["font_num"]}" font-size="11" font-weight="700">{escape(pct_txt)}</text>'
                )
            acc_y = sy

        cur_x += cw + col_gap

    return "", "\n".join(parts)
