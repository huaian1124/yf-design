"""现代统计可视化引擎：SuperPlots（Lord et al. JCB / Nature Methods）与 DABEST 估计图（Gardner-Altman / Cumming）。

纯 NumPy + SciPy + Matplotlib + `_clinical_omics._shared` 实现，零新增第三方依赖。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy import stats as sp_stats

from ._shared import (
    _fmt_signed,
    _format_p_mathtext,
    _has_cjk,
    _resolve_colors_and_theme,
    _sanitize,
    plt_max_n_locator,
)

# Okabe-Ito 衍生的色盲安全学术色板（规避红绿冲突）
_COLORBLIND_REPLICATE_PALETTE: tuple[str, ...] = (
    "#2B5B84",  # 深海蓝
    "#D58025",  # 暖琥珀橙
    "#568E87",  # 青灰绿
    "#8E6C88",  # 烟熏紫
    "#4A7C9B",  # 钢青蓝
    "#C06C52",  # 柔赤陶
    "#7A746C",  # 暖石板灰
)

_REPLICATE_MARKERS: tuple[str, ...] = ("o", "s", "D", "^", "v", "P", "X")


def _clean_finite_1d(vals: Any) -> np.ndarray:
    """将任意序列清洗为有限浮点数一维 ndarray。"""
    arr = np.asarray(vals, dtype=float).ravel()
    return arr[np.isfinite(arr)]


def _normalize_opt_goal(raw: Any, default: str = "max") -> str:
    """标准化优化目标方向为 'min' 或 'max'。"""
    if raw is None or str(raw).strip() == "":
        return default
    s = str(raw).lower().strip()
    if s in ("min", "minimize", "lower", "low", "smaller"):
        return "min"
    if s in ("max", "maximize", "higher", "high", "larger"):
        return "max"
    raise ValueError(f"不支持的优化方向：{raw}（可选 'min' / 'max'）")


def _compute_pareto_indices(xs: np.ndarray, ys: np.ndarray, x_goal: str, y_goal: str) -> list[int]:
    """精确计算二维 Pareto 非支配前沿点索引（支持 4 种 min/max 组合方向）。"""
    tx = xs if x_goal == "max" else -xs
    ty = ys if y_goal == "max" else -ys
    n = len(xs)
    frontier: list[int] = []
    for i in range(n):
        dominated = False
        for j in range(n):
            if i == j:
                continue
            if tx[j] >= tx[i] and ty[j] >= ty[i] and (tx[j] > tx[i] or ty[j] > ty[i]):
                dominated = True
                break
        if not dominated:
            frontier.append(i)
    frontier.sort(key=lambda idx: (float(xs[idx]), float(ys[idx])))
    return frontier


def draw_pareto_frontier_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制顶刊级 AI/ML 帕累托前沿分析图（支持 4 向目标、支配域阴影、气泡大小、星标高亮与斥力避让）。"""
    series_colors, resolved_theme = _resolve_colors_and_theme(colors, theme)
    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border_col = resolved_theme["semantic"]["border_subtle"]
    accent = resolved_theme["accent"]

    x_goal = _normalize_opt_goal(panel.get("x_goal"), default="max")
    y_goal = _normalize_opt_goal(panel.get("y_goal"), default="max")
    xlabel = str(panel.get("xlabel") or "X Metric")
    ylabel = str(panel.get("ylabel") or "Y Metric")
    title = str(panel.get("title") or "")
    show_dominated = bool(panel.get("show_dominated_region", True))
    show_gain_callouts = bool(panel.get("show_gain_callouts", True))

    raw_points = panel.get("points")
    points: list[dict[str, Any]] = []
    if isinstance(raw_points, list) and raw_points:
        for idx, pt in enumerate(raw_points):
            if not isinstance(pt, dict):
                continue
            xv = float(pt["x"])
            yv = float(pt["y"])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            points.append({
                "name": str(pt.get("name") or pt.get("label") or f"P{idx + 1}"),
                "x": xv,
                "y": yv,
                "size": pt.get("size"),
                "group": str(pt["group"]) if pt.get("group") is not None else None,
                "color": pt.get("color"),
                "is_ours": bool(pt.get("is_ours") or pt.get("highlight")),
            })
    elif panel.get("x") is not None and panel.get("y") is not None:
        xs_in = list(panel["x"])
        ys_in = list(panel["y"])
        raw_names = panel.get("labels") if panel.get("labels") is not None else panel.get("names")
        names_in = list(raw_names) if raw_names is not None else [f"P{i + 1}" for i in range(len(xs_in))]
        sizes_in = list(panel["sizes"]) if panel.get("sizes") is not None else []
        groups_in = list(panel["groups"]) if panel.get("groups") is not None else []
        raw_ours = panel.get("is_ours") if panel.get("is_ours") is not None else panel.get("highlight")
        ours_in = list(raw_ours) if raw_ours is not None else []
        for idx, (xv_raw, yv_raw) in enumerate(zip(xs_in, ys_in)):
            xv, yv = float(xv_raw), float(yv_raw)
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            points.append({
                "name": str(names_in[idx]) if idx < len(names_in) else f"P{idx + 1}",
                "x": xv,
                "y": yv,
                "size": sizes_in[idx] if idx < len(sizes_in) else None,
                "group": str(groups_in[idx]) if idx < len(groups_in) else None,
                "color": None,
                "is_ours": bool(ours_in[idx]) if idx < len(ours_in) else False,
            })

    if len(points) < 2:
        raise ValueError("pareto_frontier 图表至少需要 2 个有效数据点")

    xs = np.array([p["x"] for p in points], dtype=float)
    ys = np.array([p["y"] for p in points], dtype=float)
    frontier_idxs = _compute_pareto_indices(xs, ys, x_goal, y_goal)
    frontier_set = set(frontier_idxs)
    frontier_names = [points[i]["name"] for i in frontier_idxs]
    highlight_names = [p["name"] for p in points if p["is_ours"]]

    raw_sizes = [float(p["size"]) for p in points if p["size"] is not None and math.isfinite(float(p["size"]))]
    has_sizes = len(raw_sizes) == len(points) and (max(raw_sizes) > min(raw_sizes))
    if has_sizes:
        s_min, s_max = min(raw_sizes), max(raw_sizes)
        marker_areas = [
            48.0 + 250.0 * (float(p["size"]) - s_min) / max(s_max - s_min, 1e-12)
            for p in points
        ]
    else:
        marker_areas = [78.0] * len(points)

    uniq_groups: list[str] = []
    for p in points:
        if p["group"] and p["group"] not in uniq_groups:
            uniq_groups.append(p["group"])
    grp_colors: dict[str, str] = {
        g: series_colors[gi % len(series_colors)] for gi, g in enumerate(uniq_groups)
    }

    x_min, x_max = float(np.min(xs)), float(np.max(xs))
    y_min, y_max = float(np.min(ys)), float(np.max(ys))
    x_span = max(x_max - x_min, abs(x_max) * 0.1, 1e-6)
    y_span = max(y_max - y_min, abs(y_max) * 0.1, 1e-6)
    xlim_lo, xlim_hi = x_min - x_span * 0.16, x_max + x_span * 0.22
    ylim_lo, ylim_hi = y_min - y_span * 0.16, y_max + y_span * 0.24

    ax.set_facecolor(bg)
    fx = [float(xs[i]) for i in frontier_idxs]
    fy = [float(ys[i]) for i in frontier_idxs]

    if show_dominated and len(frontier_idxs) >= 1:
        x_bad = xlim_lo if x_goal == "max" else xlim_hi
        y_bad = ylim_lo if y_goal == "max" else ylim_hi
        if x_goal == "max":
            ordered_f = sorted(zip(fx, fy), key=lambda t: t[0])
            poly_x = [x_bad, x_bad]
            poly_y = [y_bad, ordered_f[0][1]]
            for k in range(len(ordered_f)):
                cx, cy = ordered_f[k]
                poly_x.append(cx)
                poly_y.append(cy)
                if k + 1 < len(ordered_f):
                    poly_x.append(cx)
                    poly_y.append(ordered_f[k + 1][1])
            poly_x.append(ordered_f[-1][0])
            poly_y.append(y_bad)
        else:
            ordered_f = sorted(zip(fx, fy), key=lambda t: t[0], reverse=True)
            poly_x = [x_bad, x_bad]
            poly_y = [y_bad, ordered_f[0][1]]
            for k in range(len(ordered_f)):
                cx, cy = ordered_f[k]
                poly_x.append(cx)
                poly_y.append(cy)
                if k + 1 < len(ordered_f):
                    poly_x.append(cx)
                    poly_y.append(ordered_f[k + 1][1])
            poly_x.append(ordered_f[-1][0])
            poly_y.append(y_bad)
        ax.fill(poly_x, poly_y, color=border_col, alpha=0.22, zorder=0.5, label="Dominated region")

    ax.plot(
        fx,
        fy,
        color=accent,
        linewidth=1.8,
        linestyle="-",
        alpha=0.88,
        zorder=2.5,
        label="Pareto frontier",
    )

    for i, p in enumerate(points):
        is_f = i in frontier_set
        is_o = p["is_ours"]
        p_col = str(p["color"]) if p["color"] else (grp_colors.get(p["group"]) if p["group"] else (accent if (is_f or is_o) else sec))
        if is_o:
            ax.scatter(
                [p["x"]],
                [p["y"]],
                s=max(160.0, marker_areas[i] * 1.65),
                marker="*",
                color=p_col,
                edgecolors="white",
                linewidths=1.0,
                zorder=5.0,
            )
        else:
            ax.scatter(
                [p["x"]],
                [p["y"]],
                s=marker_areas[i],
                marker="o",
                color=p_col,
                alpha=0.92 if is_f else 0.72,
                edgecolors=ink if is_f else "white",
                linewidths=1.05 if is_f else 0.75,
                zorder=4.0 if is_f else 3.2,
            )

    non_ours_frontier = [points[i] for i in frontier_idxs if not points[i]["is_ours"]]
    if show_gain_callouts and non_ours_frontier:
        for p in points:
            if not p["is_ours"]:
                continue
            ref = min(
                non_ours_frontier,
                key=lambda q: ((p["x"] - q["x"]) / x_span) ** 2 + ((p["y"] - q["y"]) / y_span) ** 2,
            )
            ax.plot(
                [ref["x"], p["x"]],
                [ref["y"], p["y"]],
                color=accent,
                linestyle="--",
                linewidth=0.9,
                alpha=0.65,
                zorder=2.2,
            )
            dy = p["y"] - ref["y"]
            dx = p["x"] - ref["x"]
            mid_x = (p["x"] + ref["x"]) * 0.5
            mid_y = (p["y"] + ref["y"]) * 0.5
            if abs(dy) / y_span >= abs(dx) / x_span:
                gain_txt = f"\u0394y = {_fmt_signed(dy, 2)}"
            else:
                gain_txt = f"\u0394x = {_fmt_signed(dx, 2)}"
            ax.text(
                mid_x,
                mid_y,
                gain_txt,
                fontsize=6.7,
                color=accent,
                ha="center",
                va="center",
                bbox={"boxstyle": "round,pad=0.16", "fc": bg, "ec": border_col, "lw": 0.45, "alpha": 0.88},
                zorder=4.6,
            )

    for i, p in enumerate(points):
        is_o = p["is_ours"]
        is_f = i in frontier_set
        near_right = p["x"] > x_min + 0.85 * x_span
        near_left = p["x"] < x_min + 0.04 * x_span
        near_top = p["y"] > y_min + 0.88 * y_span
        near_bottom = p["y"] < y_min + 0.08 * y_span
        if is_f:
            # 将帕累托前沿标签置于非支配空白侧，避免与前沿连线相交
            prefer_left = (x_goal == "min" and not near_left) or near_right
            prefer_up = (y_goal == "max" and not near_top) or near_bottom
            ox = -8 if prefer_left else 8
            oy = 8 if prefer_up else -11
            ha_lbl = "right" if prefer_left else "left"
        else:
            ox = -6 if near_right else 6
            oy = -10
            ha_lbl = "right" if near_right else "left"
        ax.annotate(
            _sanitize(p["name"]),
            xy=(p["x"], p["y"]),
            xytext=(ox, oy),
            textcoords="offset points",
            ha=ha_lbl,
            fontsize=7.6 if is_o else 7.0,
            fontweight="bold" if (is_o or is_f) else "normal",
            color=ink if (is_o or is_f) else sec,
            zorder=5.5,
        )

    ax.set_xlim(xlim_lo, xlim_hi)
    ax.set_ylim(ylim_lo, ylim_hi)
    arrow_x = "\u2192 higher better" if x_goal == "max" else "\u2190 lower better"
    arrow_y = "\u2191 higher better" if y_goal == "max" else "\u2193 lower better"
    ax.set_xlabel(_sanitize(f"{xlabel}  ({arrow_x})" if panel.get("show_goal_hint", True) else xlabel), fontsize=9.0, color=ink)
    ax.set_ylabel(_sanitize(f"{ylabel}  ({arrow_y})" if panel.get("show_goal_hint", True) else ylabel), fontsize=9.0, color=ink)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(ink)
    ax.spines["bottom"].set_color(ink)
    ax.spines["left"].set_linewidth(0.85)
    ax.spines["bottom"].set_linewidth(0.85)
    ax.grid(True, linestyle="--", linewidth=0.5, alpha=0.22, color=border_col)
    ax.tick_params(labelsize=8.0, colors=ink)

    if uniq_groups:
        from matplotlib.lines import Line2D
        handles = [
            Line2D([0], [0], marker="o", color="none", markerfacecolor=grp_colors[g], markeredgecolor="white", markersize=6.5, label=_sanitize(g))
            for g in uniq_groups
        ]
        handles.append(Line2D([0], [0], color=accent, linewidth=1.8, label="Pareto frontier"))
        ax.legend(handles=handles, frameon=False, fontsize=7.2, loc="best")
    else:
        ax.legend(frameon=False, fontsize=7.2, loc="best")

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    try:
        import _figure_audit
        fig_ref = getattr(ax, "figure", None)
        if fig_ref is not None and getattr(fig_ref, "canvas", None) is not None and len(getattr(fig_ref, "axes", [])) == 1:
            _figure_audit.repel_figure_labels(fig_ref, max_iter=120, draw_leaders=True)
    except Exception:
        pass

    stats_summary: dict[str, Any] = {
        "type": "pareto_frontier",
        "x_goal": x_goal,
        "y_goal": y_goal,
        "pareto_frontier_names": frontier_names,
        "n_points": len(points),
        "n_frontier": len(frontier_idxs),
        "highlight_names": highlight_names,
        "frontier_points": [
            {"name": points[i]["name"], "x": points[i]["x"], "y": points[i]["y"]}
            for i in frontier_idxs
        ],
    }
    return {
        "pareto_frontier_names": frontier_names,
        "n_points": len(points),
        "n_frontier": len(frontier_idxs),
        "stats": stats_summary,
        "brackets": [],
    }


def _fit_power_law_bootstrap(
    xs: np.ndarray,
    ys: np.ndarray,
    grid_x: np.ndarray,
    *,
    n_bootstrap: int = 400,
    ci_level: float = 0.95,
    seed: int = 42,
) -> dict[str, Any]:
    """在 log-log 空间拟合幂律 y = a * x^alpha 并执行确定性 Bootstrap 置信区间估计。"""
    log_x = np.log(xs)
    log_y = np.log(ys)
    if float(np.ptp(log_x)) < 1e-12:
        raise ValueError("scaling_law 的自变量 x 至少需要两个不同的正值以拟合幂律斜率")
    slope, intercept = np.polyfit(log_x, log_y, 1)
    alpha = float(slope)
    a_coef = float(math.exp(intercept))
    pred_log_y = intercept + slope * log_x
    ss_res = float(np.sum((log_y - pred_log_y) ** 2))
    ss_tot = float(np.sum((log_y - np.mean(log_y)) ** 2))
    r2 = 1.0 - (ss_res / ss_tot) if ss_tot > 1e-18 else 1.0

    log_grid = np.log(grid_x)
    y_fit = np.exp(intercept + slope * log_grid)

    rng = np.random.default_rng(seed)
    n = len(xs)
    boot_preds: list[np.ndarray] = []
    boot_alphas: list[float] = []
    if n >= 3 and n_bootstrap > 0:
        for _ in range(n_bootstrap):
            idx = rng.integers(0, n, size=n)
            bx = log_x[idx]
            if np.ptp(bx) < 1e-12:
                continue
            bs, bi = np.polyfit(bx, log_y[idx], 1)
            boot_alphas.append(float(bs))
            boot_preds.append(np.exp(bi + bs * log_grid))

    tail = (1.0 - ci_level) * 50.0
    if boot_preds:
        arr_p = np.vstack(boot_preds)
        ci_low = np.percentile(arr_p, tail, axis=0)
        ci_high = np.percentile(arr_p, 100.0 - tail, axis=0)
        ci_low_alpha = float(np.percentile(boot_alphas, tail))
        ci_high_alpha = float(np.percentile(boot_alphas, 100.0 - tail))
    else:
        ci_low = y_fit.copy()
        ci_high = y_fit.copy()
        ci_low_alpha = alpha
        ci_high_alpha = alpha

    return {
        "alpha": alpha,
        "a": a_coef,
        "r2": float(r2),
        "y_fit": y_fit,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "ci_low_alpha": ci_low_alpha,
        "ci_high_alpha": ci_high_alpha,
    }


def draw_scaling_law_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制顶刊级 AI/ML Scaling Law 双对数幂律拟合图（y = a*x^alpha + Bootstrap 95% CI + 虚线外推）。"""
    series_colors, resolved_theme = _resolve_colors_and_theme(colors, theme)
    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    border_col = resolved_theme["semantic"]["border_subtle"]

    xlabel = str(panel.get("xlabel") or "Compute / Parameters (x)")
    ylabel = str(panel.get("ylabel") or "Test Loss (y)")
    title = str(panel.get("title") or "")
    ci_level = float(panel.get("ci_level", 0.95))
    n_bootstrap = int(panel.get("n_bootstrap", 400))
    seed = int(panel.get("seed", 42))
    global_extrap = panel.get("extrapolate_to")
    show_equations = bool(panel.get("show_equations", True))

    raw_series = panel.get("series")
    if not raw_series:
        if panel.get("x") is not None and panel.get("y") is not None:
            raw_series = [{
                "name": str(panel.get("name") or panel.get("label") or "Scaling fit"),
                "x": panel.get("x"),
                "y": panel.get("y"),
                "extrapolate_to": global_extrap,
            }]
        else:
            raise ValueError("scaling_law 图表需要非空 series 列表或成对的 x / y 数组")

    markers = ("o", "s", "^", "D", "v", "P")
    ax.set_facecolor(bg)
    ax.set_xscale("log")
    ax.set_yscale("log")

    fitted_series_meta: list[dict[str, Any]] = []
    for s_idx, s in enumerate(raw_series):
        if not isinstance(s, dict):
            continue
        s_name = str(s.get("name") or s.get("label") or f"Series {s_idx + 1}")
        xs_raw = np.asarray(s["x"] if s.get("x") is not None else [], dtype=float).ravel()
        ys_raw = np.asarray(s["y"] if s.get("y") is not None else [], dtype=float).ravel()
        n_pair = min(xs_raw.size, ys_raw.size)
        mask = np.isfinite(xs_raw[:n_pair]) & np.isfinite(ys_raw[:n_pair]) & (xs_raw[:n_pair] > 0) & (ys_raw[:n_pair] > 0)
        xs = xs_raw[:n_pair][mask]
        ys = ys_raw[:n_pair][mask]
        if xs.size < 2:
            raise ValueError(f"scaling_law 序列 '{s_name}' 至少需要 2 个正有限数据点")

        col = str(s.get("color") or series_colors[s_idx % len(series_colors)])
        mk = str(s.get("marker") or markers[s_idx % len(markers)])
        extrap_val = s.get("extrapolate_to", global_extrap)
        extrap_to = float(extrap_val) if (extrap_val is not None and math.isfinite(float(extrap_val)) and float(extrap_val) > 0) else None

        x_lo, x_hi = float(np.min(xs)), float(np.max(xs))
        grid_x = np.geomspace(x_lo, x_hi, 80)
        fit = _fit_power_law_bootstrap(
            xs,
            ys,
            grid_x,
            n_bootstrap=n_bootstrap,
            ci_level=ci_level,
            seed=seed + s_idx * 17,
        )

        ax.scatter(
            xs,
            ys,
            s=46,
            marker=mk,
            color=col,
            edgecolors="white",
            linewidths=0.75,
            zorder=4.0,
        )

        alpha_str = f"{fit['alpha']:.3f}".replace("-", "\u2212")
        leg_label = (
            f"{_sanitize(s_name)}\n$y = {fit['a']:.2g}x^{{{alpha_str}}}$ ($R^2={fit['r2']:.3f}$)"
            if show_equations
            else _sanitize(s_name)
        )
        ax.plot(grid_x, fit["y_fit"], color=col, linewidth=1.9, zorder=3.2, label=leg_label)
        ax.fill_between(
            grid_x,
            fit["ci_low"],
            fit["ci_high"],
            color=col,
            alpha=0.18,
            linewidth=0.0,
            zorder=2.0,
        )

        extrapolated_y: float | None = None
        if extrap_to is not None:
            extrapolated_y = float(fit["a"] * (extrap_to ** fit["alpha"]))
            if extrap_to > x_hi:
                ext_grid = np.geomspace(x_hi, extrap_to, 40)
            elif extrap_to < x_lo:
                ext_grid = np.geomspace(extrap_to, x_lo, 40)
            else:
                ext_grid = None
            if ext_grid is not None:
                ext_y = fit["a"] * (ext_grid ** fit["alpha"])
                ax.plot(ext_grid, ext_y, color=col, linestyle="--", linewidth=1.45, alpha=0.82, zorder=2.8)
                ax.scatter(
                    [extrap_to],
                    [extrapolated_y],
                    s=44,
                    marker="D",
                    facecolors=bg,
                    edgecolors=col,
                    linewidths=1.2,
                    zorder=4.2,
                )

        fitted_series_meta.append({
            "name": s_name,
            "alpha": fit["alpha"],
            "a": fit["a"],
            "r2": fit["r2"],
            "n_points": int(xs.size),
            "ci_low_alpha": fit["ci_low_alpha"],
            "ci_high_alpha": fit["ci_high_alpha"],
            "extrapolate_to": extrap_to,
            "extrapolated_y": extrapolated_y,
        })

    ax.set_xlabel(_sanitize(xlabel), fontsize=9.0, color=ink)
    ax.set_ylabel(_sanitize(ylabel), fontsize=9.0, color=ink)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(ink)
    ax.spines["bottom"].set_color(ink)
    ax.spines["left"].set_linewidth(0.85)
    ax.spines["bottom"].set_linewidth(0.85)
    ax.margins(x=0.10, y=0.12)
    # 仅保留位于当前可见 log 坐标范围内的刻度标签，避免离轴 10^k 刻度被裁切检测误判
    from matplotlib.ticker import FixedLocator, NullFormatter
    x_lo_v, x_hi_v = ax.get_xlim()
    y_lo_v, y_hi_v = ax.get_ylim()
    y_in_ticks = [t for t in ax.get_yticks() if y_lo_v * 1.02 <= t <= y_hi_v * 0.98]
    if len(y_in_ticks) < 3:
        y_in_ticks = [float(v) for v in np.geomspace(y_lo_v * 1.06, y_hi_v * 0.94, 4)]
        ax.yaxis.set_major_locator(FixedLocator(y_in_ticks))
        ax.set_yticklabels([f"{v:.2g}" for v in y_in_ticks], fontsize=8.0, color=ink)
        ax.yaxis.set_minor_formatter(NullFormatter())
    else:
        ax.yaxis.set_major_locator(FixedLocator(y_in_ticks))
        ax.yaxis.set_minor_formatter(NullFormatter())
    x_in_ticks = [t for t in ax.get_xticks() if x_lo_v * 1.02 <= t <= x_hi_v * 0.98]
    if x_in_ticks:
        ax.xaxis.set_major_locator(FixedLocator(x_in_ticks))
        ax.xaxis.set_minor_formatter(NullFormatter())
    ax.grid(True, which="major", linestyle="--", linewidth=0.55, alpha=0.25, color=border_col)
    ax.grid(True, which="minor", linestyle=":", linewidth=0.35, alpha=0.14, color=border_col)
    ax.tick_params(labelsize=8.0, colors=ink)
    ax.legend(frameon=True, facecolor=bg, edgecolor=border_col, fontsize=6.8, loc="best")

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    stats_summary: dict[str, Any] = {
        "type": "scaling_law",
        "n_bootstrap": n_bootstrap,
        "ci_level": ci_level,
        "series": fitted_series_meta,
    }
    return {
        "series": fitted_series_meta,
        "stats": stats_summary,
        "brackets": [],
    }


def _normalize_superplot_groups(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """标准化 SuperPlots 输入为 [{label, replicates: [{label, values}]}]。"""
    raw_groups = panel.get("groups") or []
    if not raw_groups:
        raise ValueError("superplot 图表需要非空的 groups 列表")

    normalized: list[dict[str, Any]] = []
    for gi, grp in enumerate(raw_groups):
        if not isinstance(grp, dict):
            raise ValueError(f"superplot 第 {gi + 1} 个组必须是字典")
        g_label = str(grp.get("label") or grp.get("name") or f"Group {gi + 1}")
        reps_out: list[dict[str, Any]] = []

        if grp.get("replicates"):
            for ri, rep in enumerate(grp["replicates"]):
                if not isinstance(rep, dict):
                    raise ValueError(f"superplot 组 {g_label} 第 {ri + 1} 个生物重复必须是字典")
                r_label = str(rep.get("label") or rep.get("id") or rep.get("name") or f"Rep {ri + 1}")
                vals = _clean_finite_1d(rep.get("values") or [])
                if vals.size == 0:
                    raise ValueError(f"superplot 组 {g_label} 的重复 {r_label} 缺少有效 values")
                reps_out.append({"label": r_label, "values": vals})
        elif grp.get("values") is not None and grp.get("replicate_ids") is not None:
            raw_vals = list(grp.get("values") or [])
            raw_ids = list(grp.get("replicate_ids") or [])
            if len(raw_vals) != len(raw_ids):
                raise ValueError(f"superplot 组 {g_label} 的 values 与 replicate_ids 长度不一致")
            buckets: dict[str, list[float]] = {}
            for val, rid in zip(raw_vals, raw_ids):
                try:
                    fv = float(val)
                except (TypeError, ValueError):
                    continue
                if not math.isfinite(fv):
                    continue
                key = str(rid)
                buckets.setdefault(key, []).append(fv)
            for key, vlist in buckets.items():
                if vlist:
                    reps_out.append({"label": key, "values": np.asarray(vlist, dtype=float)})
        else:
            raise ValueError(
                f"superplot 组 {g_label} 必须提供 replicates 列表，或同时提供 values 与 replicate_ids"
            )

        if not reps_out:
            raise ValueError(f"superplot 组 {g_label} 至少需要 1 个有效生物重复")
        normalized.append({"label": g_label, "replicates": reps_out})

    return normalized


def _deterministic_jitter(
    values: np.ndarray,
    *,
    width: float = 0.24,
    seed: int = 42,
) -> np.ndarray:
    """生成确定性的伪蜂群（beeswarm-like）横向抖动偏移，保证可复现。"""
    n = values.size
    if n == 0:
        return np.zeros(0, dtype=float)
    if n == 1:
        return np.zeros(1, dtype=float)

    rng = np.random.default_rng(seed)
    span = float(np.ptp(values))
    if span <= 1e-12:
        return np.linspace(-width * 0.85, width * 0.85, n)

    n_bins = max(8, min(28, int(math.sqrt(n) * 3.0)))
    edges = np.linspace(float(np.min(values)), float(np.max(values)), n_bins + 1)
    bin_idx = np.clip(np.digitize(values, edges) - 1, 0, n_bins - 1)

    offsets = np.zeros(n, dtype=float)
    for b in range(n_bins):
        members = np.where(bin_idx == b)[0]
        m = members.size
        if m == 0:
            continue
        if m == 1:
            offsets[members[0]] = float(rng.uniform(-width * 0.12, width * 0.12))
            continue
        spread = min(width, width * (0.35 + 0.65 * min(1.0, m / 6.0)))
        grid = np.linspace(-spread, spread, m)
        rng.shuffle(grid)
        offsets[members] = np.clip(
            grid + rng.uniform(-0.015 * width, 0.015 * width, size=m),
            -width,
            width,
        )
    return offsets


def _holm_adjust(p_values: list[float]) -> list[float]:
    """Holm-Bonferroni 逐步多重比较校正。"""
    m = len(p_values)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: p_values[i])
    adjusted = [1.0] * m
    running_max = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, p_values[idx] * (m - rank))
        running_max = max(running_max, val)
        adjusted[idx] = running_max
    return adjusted


def _pairwise_test(a: np.ndarray, b: np.ndarray, method: str) -> float:
    """严格基于生物重复均值数组执行两样本检验，返回精确 p 值。"""
    if a.size < 2 or b.size < 2:
        return float("nan")
    if method in ("mann_whitney", "mwu", "wilcoxon_ranksum"):
        res = sp_stats.mannwhitneyu(a, b, alternative="two-sided")
        return float(res.pvalue)
    if float(np.std(a)) == 0.0 and float(np.std(b)) == 0.0:
        return 1.0 if float(np.mean(a)) == float(np.mean(b)) else 0.0
    res = sp_stats.ttest_ind(a, b, equal_var=False)
    return float(res.pvalue)


def _draw_sig_bracket(
    ax,
    x1: float,
    x2: float,
    y: float,
    h: float,
    text: str,
    color: str,
) -> dict[str, Any]:
    """绘制顶部显著性桥接括号与 p 值标注。"""
    ax.plot(
        [x1, x1, x2, x2],
        [y, y + h, y + h, y],
        color=color,
        linewidth=1.05,
        solid_capstyle="round",
        zorder=6,
    )
    ax.text(
        (x1 + x2) * 0.5,
        y + h * 1.15,
        text,
        ha="center",
        va="bottom",
        fontsize=8.2,
        color=color,
        zorder=7,
    )
    return {"x1": float(x1), "x2": float(x2), "y": float(y), "label": text}


def draw_superplot_panel(
    ax,
    panel: dict[str, Any],
    style: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制 Lord et al. (JCB / Nature Methods) 规范的 SuperPlot 面板。

    硬原则：显著性检验严格基于生物学重复均值（N = replicates 数量），
    严禁使用细胞/技术观测总数 n 进行伪重复检验。
    """
    _, resolved_theme = _resolve_colors_and_theme(style, theme)
    ink = str(resolved_theme.get("ink", "#1E242B"))
    muted = str(resolved_theme.get("muted", "#5F6B7A"))

    groups = _normalize_superplot_groups(panel)
    n_groups = len(groups)

    rep_ids_ordered: list[str] = []
    for g in groups:
        for r in g["replicates"]:
            if r["label"] not in rep_ids_ordered:
                rep_ids_ordered.append(r["label"])

    rep_palette = list(_COLORBLIND_REPLICATE_PALETTE)
    if isinstance(style, (list, tuple)) and style:
        extra = [str(c) for c in style if str(c) not in rep_palette]
        rep_palette.extend(extra)

    rep_color_map = {
        rid: rep_palette[i % len(rep_palette)] for i, rid in enumerate(rep_ids_ordered)
    }
    rep_marker_map = {
        rid: _REPLICATE_MARKERS[i % len(_REPLICATE_MARKERS)] for i, rid in enumerate(rep_ids_ordered)
    }

    title = panel.get("title", "")
    xlabel = panel.get("xlabel", "")
    ylabel = panel.get("ylabel", "")
    is_cjk = _has_cjk(title) or _has_cjk(ylabel) or _has_cjk(xlabel)

    seed = int(panel.get("seed", 42))
    jitter_width = float(panel.get("jitter_width", 0.24))

    replicate_means_by_group: dict[str, list[float]] = {}
    group_means: dict[str, float] = {}
    group_sds: dict[str, float] = {}
    n_reps_per_group: dict[str, int] = {}
    n_obs_per_group: dict[str, int] = {}
    all_obs_values: list[float] = []

    for gi, grp in enumerate(groups):
        g_label = grp["label"]
        reps = grp["replicates"]
        rep_means_list: list[float] = []
        rep_obs_count = 0

        for ri, rep in enumerate(reps):
            vals = rep["values"]
            r_label = rep["label"]
            c = rep_color_map[r_label]
            mk = rep_marker_map[r_label]
            offsets = _deterministic_jitter(
                vals,
                width=jitter_width,
                seed=seed + gi * 101 + ri * 17,
            )
            ax.scatter(
                gi + offsets,
                vals,
                s=18,
                color=c,
                alpha=0.42,
                edgecolors="none",
                linewidths=0.0,
                marker=mk,
                zorder=2,
            )
            r_mean = float(np.mean(vals))
            rep_means_list.append(r_mean)
            rep_obs_count += int(vals.size)
            all_obs_values.extend(vals.tolist())

            ax.scatter(
                [gi],
                [r_mean],
                s=82,
                color=c,
                edgecolors="white",
                linewidths=1.25,
                marker=mk,
                zorder=4,
                label=r_label if gi == 0 else None,
            )

        rm_arr = np.asarray(rep_means_list, dtype=float)
        g_mean = float(np.mean(rm_arr))
        g_sd = float(np.std(rm_arr, ddof=1)) if rm_arr.size >= 2 else 0.0

        bar_half = 0.22
        ax.plot(
            [gi - bar_half, gi + bar_half],
            [g_mean, g_mean],
            color=ink,
            linewidth=2.5,
            solid_capstyle="butt",
            zorder=5,
        )
        if g_sd > 0.0:
            ax.errorbar(
                [gi],
                [g_mean],
                yerr=[[g_sd], [g_sd]],
                fmt="none",
                ecolor=ink,
                elinewidth=1.45,
                capsize=5.0,
                capthick=1.35,
                zorder=4.5,
            )

        replicate_means_by_group[g_label] = [float(x) for x in rep_means_list]
        group_means[g_label] = g_mean
        group_sds[g_label] = g_sd
        n_reps_per_group[g_label] = len(rep_means_list)
        n_obs_per_group[g_label] = rep_obs_count

    stats_cfg = panel.get("stats") if isinstance(panel.get("stats"), dict) else {}
    requested_method = str(
        panel.get("test") or stats_cfg.get("method") or "auto"
    ).strip().lower()

    if requested_method == "auto":
        test_method = "welch" if n_groups == 2 else "anova"
    else:
        test_method = requested_method

    anova_p: float | None = None
    rep_arrays = [np.asarray(replicate_means_by_group[g["label"]], dtype=float) for g in groups]

    if n_groups >= 3 and test_method in ("anova", "one_way_anova"):
        if all(arr.size >= 2 for arr in rep_arrays):
            f_res = sp_stats.f_oneway(*rep_arrays)
            anova_p = float(f_res.pvalue) if math.isfinite(float(f_res.pvalue)) else None
        pairwise_method = "welch"
    else:
        pairwise_method = test_method if test_method in ("mann_whitney", "mwu") else "welch"

    raw_pairs = stats_cfg.get("pairs")
    pair_indices: list[tuple[int, int]] = []
    if isinstance(raw_pairs, (list, tuple)) and raw_pairs:
        label_to_idx = {g["label"]: i for i, g in enumerate(groups)}
        for p_item in raw_pairs:
            if isinstance(p_item, (list, tuple)) and len(p_item) == 2:
                a_key, b_key = p_item
                if isinstance(a_key, int) and isinstance(b_key, int):
                    pair_indices.append((a_key, b_key))
                elif str(a_key) in label_to_idx and str(b_key) in label_to_idx:
                    pair_indices.append((label_to_idx[str(a_key)], label_to_idx[str(b_key)]))
    elif n_groups == 2:
        pair_indices = [(0, 1)]
    elif n_groups >= 3:
        pair_indices = [(i, j) for i in range(n_groups) for j in range(i + 1, n_groups)]

    raw_pvals: list[float] = []
    for i, j in pair_indices:
        raw_pvals.append(_pairwise_test(rep_arrays[i], rep_arrays[j], pairwise_method))

    adj_pvals = (
        _holm_adjust([p if math.isfinite(p) else 1.0 for p in raw_pvals])
        if len(raw_pvals) > 1
        else raw_pvals
    )

    p_values_records: list[dict[str, Any]] = []
    for (i, j), p_raw, p_adj in zip(pair_indices, raw_pvals, adj_pvals):
        p_values_records.append(
            {
                "group1": groups[i]["label"],
                "group2": groups[j]["label"],
                "p_raw": None if not math.isfinite(p_raw) else float(p_raw),
                "p_adj": None if not math.isfinite(p_adj) else float(p_adj),
                "method": pairwise_method,
                "n_replicates": [int(rep_arrays[i].size), int(rep_arrays[j].size)],
                "n_observations": [
                    int(n_obs_per_group[groups[i]["label"]]),
                    int(n_obs_per_group[groups[j]["label"]]),
                ],
            }
        )

    data_min = min(all_obs_values)
    data_max = max(all_obs_values)
    data_span = max(1e-6, data_max - data_min)
    base_y = data_max + data_span * 0.08
    step_y = data_span * 0.12
    bracket_h = data_span * 0.03

    drawn_brackets: list[dict[str, Any]] = []
    sorted_pairs = sorted(
        zip(pair_indices, p_values_records),
        key=lambda item: abs(item[0][1] - item[0][0]),
    )
    for k, ((i, j), rec) in enumerate(sorted_pairs):
        pv = rec["p_adj"] if len(pair_indices) > 1 else rec["p_raw"]
        label_txt = _format_p_mathtext(pv)
        drawn_brackets.append(
            _draw_sig_bracket(
                ax,
                float(i),
                float(j),
                base_y + k * step_y,
                bracket_h,
                label_txt,
                ink,
            )
        )

    top_y = base_y + max(0, len(sorted_pairs)) * step_y + data_span * 0.08
    bottom_y = data_min - data_span * 0.08
    ax.set_ylim(bottom_y, top_y)
    ax.set_xlim(-0.55, n_groups - 0.45)

    tick_labels = [
        f"{_sanitize(g['label'])}\n(N={n_reps_per_group[g['label']]}, n={n_obs_per_group[g['label']]})"
        for g in groups
    ]
    ax.set_xticks(range(n_groups))
    ax.set_xticklabels(tick_labels, fontsize=8.8, color=ink)
    ax.yaxis.set_major_locator(plt_max_n_locator(6))

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(ink)
    ax.spines["bottom"].set_color(ink)
    ax.spines["left"].set_linewidth(0.9)
    ax.spines["bottom"].set_linewidth(0.9)
    ax.grid(True, axis="y", linestyle="--", linewidth=0.55, alpha=0.20, color=muted)

    total_replicates = sum(n_reps_per_group.values())
    total_observations = sum(n_obs_per_group.values())
    rep_note = f"N={total_replicates} replicates, n={total_observations} obs"
    if anova_p is not None:
        rep_note = f"ANOVA {_format_p_mathtext(anova_p)} | {rep_note}"

    ax.text(
        0.99,
        0.02,
        rep_note,
        transform=ax.transAxes,
        ha="right",
        va="bottom",
        fontsize=7.3,
        color=muted,
    )

    if xlabel:
        ax.set_xlabel(_sanitize(xlabel), fontsize=9.6, color=ink)
    if ylabel:
        ax.set_ylabel(_sanitize(ylabel), fontsize=9.6, color=ink)
    if title:
        ax.set_title(_sanitize(title), fontsize=10.8, fontweight="bold", pad=9, loc="left", color=ink)

    if len(rep_ids_ordered) <= 8:
        ax.legend(
            loc="upper right",
            frameon=False,
            fontsize=7.4,
            title="重复" if is_cjk else "Replicate",
            title_fontsize=7.4,
            handletextpad=0.35,
            borderpad=0.2,
            ncol=1 if len(rep_ids_ordered) <= 4 else 2,
        )

    stats_summary: dict[str, Any] = {
        "type": "superplot",
        "test": test_method,
        "anova_p": anova_p,
        "replicate_means": replicate_means_by_group,
        "group_means": group_means,
        "group_sds": group_sds,
        "p_values": p_values_records,
        "n_replicates": total_replicates,
        "n_replicates_per_group": n_reps_per_group,
        "n_observations": total_observations,
        "n_observations_per_group": n_obs_per_group,
    }
    return {
        "type": "superplot",
        "stats": stats_summary,
        "replicate_means": replicate_means_by_group,
        "p_values": p_values_records,
        "n_replicates": total_replicates,
        "n_observations": total_observations,
        "brackets": drawn_brackets,
    }


def _normalize_estimation_groups(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """标准化估计图输入为 [{label, values: np.ndarray}]。"""
    raw_groups = panel.get("groups") or []
    if len(raw_groups) < 2:
        raise ValueError("estimation_plot 图表至少需要 2 个 group")

    out: list[dict[str, Any]] = []
    for gi, grp in enumerate(raw_groups):
        if not isinstance(grp, dict):
            raise ValueError(f"estimation_plot 第 {gi + 1} 个组必须是字典")
        g_label = str(grp.get("label") or grp.get("name") or f"Group {gi + 1}")
        if grp.get("values") is not None:
            vals = _clean_finite_1d(grp["values"])
        elif grp.get("replicates"):
            pooled: list[float] = []
            for rep in grp["replicates"]:
                if isinstance(rep, dict) and rep.get("values") is not None:
                    pooled.extend(_clean_finite_1d(rep["values"]).tolist())
            vals = np.asarray(pooled, dtype=float)
        else:
            raise ValueError(f"estimation_plot 组 {g_label} 缺少 values 数据")
        if vals.size == 0:
            raise ValueError(f"estimation_plot 组 {g_label} 的 values 为空或无有效数值")
        out.append({"label": g_label, "values": vals})
    return out


def _bootstrap_mean_diff(
    ctrl: np.ndarray,
    test: np.ndarray,
    *,
    n_bootstrap: int = 2000,
    paired: bool = False,
    seed: int = 42,
) -> tuple[np.ndarray, float, float, float]:
    """固定种子 Bootstrap 计算均值差分布与 95% 百分位置信区间。"""
    rng = np.random.default_rng(seed)
    n_boot = max(200, int(n_bootstrap))

    if paired:
        if ctrl.size != test.size:
            raise ValueError(
                f"paired=True 时两组样本量必须一致（control={ctrl.size}, test={test.size}）"
            )
        diffs = test - ctrl
        observed = float(np.mean(diffs))
        idx = rng.integers(0, diffs.size, size=(n_boot, diffs.size))
        boot_diffs = np.mean(diffs[idx], axis=1)
    else:
        observed = float(np.mean(test) - np.mean(ctrl))
        idx_c = rng.integers(0, ctrl.size, size=(n_boot, ctrl.size))
        idx_t = rng.integers(0, test.size, size=(n_boot, test.size))
        boot_diffs = np.mean(test[idx_t], axis=1) - np.mean(ctrl[idx_c], axis=1)

    ci_low, ci_high = np.percentile(boot_diffs, [2.5, 97.5])
    return boot_diffs, observed, float(ci_low), float(ci_high)


def _compute_half_violin(
    samples: np.ndarray,
    *,
    grid_size: int = 120,
) -> tuple[np.ndarray, np.ndarray]:
    """计算 Bootstrap 差值分布的单侧核密度曲线（带退化方差兜底）。"""
    lo = float(np.min(samples))
    hi = float(np.max(samples))
    span = hi - lo
    if span <= 1e-12:
        ys = np.linspace(lo - 0.5, hi + 0.5, grid_size)
        density = np.exp(-0.5 * ((ys - lo) / 0.12) ** 2)
        return ys, density

    pad = span * 0.08
    ys = np.linspace(lo - pad, hi + pad, grid_size)
    try:
        kde = sp_stats.gaussian_kde(samples)
        dens = kde(ys)
        mx = float(np.max(dens))
        if mx > 0.0 and math.isfinite(mx):
            return ys, dens / mx
    except Exception:
        pass

    hist, edges = np.histogram(samples, bins=24, range=(lo - pad, hi + pad), density=True)
    centers = 0.5 * (edges[:-1] + edges[1:])
    dens = np.interp(ys, centers, hist)
    mx = float(np.max(dens))
    return ys, dens / mx if mx > 0.0 else np.zeros_like(ys)


def draw_estimation_plot_panel(
    ax,
    panel: dict[str, Any],
    style: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制对标 ACCLAB/DABEST-python 的 Gardner-Altman / Cumming 估计图面板。

    在单个 ax 内通过 inset_axes 精确划分上下联动双区，兼容多面板与 figure_composer。
    """
    colors, resolved_theme = _resolve_colors_and_theme(style, theme)
    ink = str(resolved_theme.get("ink", "#1E242B"))
    muted = str(resolved_theme.get("muted", "#5F6B7A"))
    accent = str(resolved_theme.get("accent") or colors[0] or "#2B5B84")

    groups = _normalize_estimation_groups(panel)
    n_groups = len(groups)
    mode = str(panel.get("mode") or "").strip().lower()
    if mode not in ("gardner_altman", "cumming"):
        mode = "gardner_altman" if n_groups == 2 else "cumming"

    control_index = int(panel.get("control_index", 0))
    if not (0 <= control_index < n_groups):
        raise ValueError(f"control_index={control_index} 越界（共 {n_groups} 组）")

    n_bootstrap = int(panel.get("n_bootstrap", 2000))
    seed = int(panel.get("seed", 42))
    paired = bool(panel.get("paired", False))

    title = panel.get("title", "")
    xlabel = panel.get("xlabel", "")
    ylabel = panel.get("ylabel", "")
    is_cjk = _has_cjk(title) or _has_cjk(ylabel) or _has_cjk(xlabel)

    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.patch.set_alpha(0.0)
    if title:
        ax.set_title(_sanitize(title), fontsize=10.8, fontweight="bold", pad=10, loc="left", color=ink)

    ax_raw = ax.inset_axes([0.11, 0.51, 0.86, 0.41])
    ax_eff = ax.inset_axes([0.11, 0.11, 0.86, 0.31], sharex=ax_raw)

    series_colors = list(_COLORBLIND_REPLICATE_PALETTE)
    if colors:
        series_colors = [str(c) for c in colors] + [c for c in _COLORBLIND_REPLICATE_PALETTE if c not in colors]

    for gi, grp in enumerate(groups):
        vals = grp["values"]
        c = series_colors[gi % len(series_colors)]
        offsets = _deterministic_jitter(vals, width=0.18, seed=seed + gi * 31)
        ax_raw.scatter(
            gi + offsets,
            vals,
            s=19,
            color=c,
            alpha=0.68,
            edgecolors="white",
            linewidths=0.35,
            zorder=3,
        )
        m = float(np.mean(vals))
        sd = float(np.std(vals, ddof=1)) if vals.size >= 2 else 0.0

        bar_x = gi + 0.25
        ax_raw.plot([bar_x, bar_x], [m - sd, m + sd], color=ink, linewidth=1.6, zorder=4)
        ax_raw.scatter([bar_x], [m], s=38, color=ink, edgecolors="white", linewidths=0.7, zorder=5)

    if paired:
        ctrl_vals = groups[control_index]["values"]
        for gi, grp in enumerate(groups):
            if gi == control_index:
                continue
            t_vals = grp["values"]
            if t_vals.size == ctrl_vals.size:
                for k in range(ctrl_vals.size):
                    ax_raw.plot(
                        [control_index, gi],
                        [float(ctrl_vals[k]), float(t_vals[k])],
                        color=muted,
                        linewidth=0.55,
                        alpha=0.32,
                        zorder=1,
                    )

    ax_raw.set_xlim(-0.48, n_groups - 0.35)
    ax_raw.yaxis.set_major_locator(plt_max_n_locator(5))
    ax_raw.spines["top"].set_visible(False)
    ax_raw.spines["right"].set_visible(False)
    ax_raw.spines["bottom"].set_visible(False)
    ax_raw.spines["left"].set_color(ink)
    ax_raw.spines["left"].set_linewidth(0.85)
    ax_raw.tick_params(axis="x", which="both", bottom=False, labelbottom=False)
    ax_raw.tick_params(axis="y", labelsize=8.0, colors=ink)
    ax_raw.grid(True, axis="y", linestyle="--", linewidth=0.5, alpha=0.18, color=muted)
    if ylabel:
        ax_raw.set_ylabel(_sanitize(ylabel), fontsize=8.8, color=ink)

    ctrl_grp = groups[control_index]
    comparisons: list[dict[str, Any]] = []
    eff_all_y: list[float] = [0.0]

    ax_eff.axhline(0.0, color=ink, linestyle="--", linewidth=0.95, alpha=0.65, zorder=1)
    ax_eff.scatter([control_index], [0.0], s=26, color="white", edgecolors=muted, linewidths=1.0, zorder=3)

    for gi, grp in enumerate(groups):
        if gi == control_index:
            continue
        boot_diffs, mean_diff, ci_low, ci_high = _bootstrap_mean_diff(
            ctrl_grp["values"],
            grp["values"],
            n_bootstrap=n_bootstrap,
            paired=paired,
            seed=seed + gi * 97,
        )
        ys, dens = _compute_half_violin(boot_diffs)
        half_w = 0.28
        c = series_colors[gi % len(series_colors)]
        ax_eff.fill_betweenx(
            ys,
            gi,
            gi + dens * half_w,
            color=c if c else accent,
            alpha=0.45,
            linewidth=0.0,
            zorder=2,
        )
        ax_eff.plot(gi + dens * half_w, ys, color=c, linewidth=0.8, alpha=0.78, zorder=2.5)
        ax_eff.plot([gi, gi], [ci_low, ci_high], color=ink, linewidth=2.05, solid_capstyle="round", zorder=4)
        ax_eff.scatter([gi], [mean_diff], s=44, color=ink, edgecolors="white", linewidths=0.8, zorder=5)

        diff_txt = f"\u0394 = {_fmt_signed(mean_diff, 2)}\n[95% CI: {_fmt_signed(ci_low, 2)}, {_fmt_signed(ci_high, 2)}]"
        ax_eff.text(
            gi + 0.04,
            ci_high,
            diff_txt,
            ha="left",
            va="bottom",
            fontsize=7.0,
            color=ink,
            zorder=6,
        )

        eff_all_y.extend([float(np.min(ys)), float(np.max(ys)), ci_low, ci_high, mean_diff])
        comparisons.append(
            {
                "group": grp["label"],
                "control": ctrl_grp["label"],
                "mean_diff": mean_diff,
                "ci_low": ci_low,
                "ci_high": ci_high,
                "n_bootstrap": n_bootstrap,
                "paired": paired,
                "n_group": int(grp["values"].size),
                "n_control": int(ctrl_grp["values"].size),
            }
        )

    eff_min = min(eff_all_y)
    eff_max = max(eff_all_y)
    eff_span = max(1e-6, eff_max - eff_min)
    ax_eff.set_ylim(eff_min - eff_span * 0.14, eff_max + eff_span * 0.34)
    ax_eff.yaxis.set_major_locator(plt_max_n_locator(4))

    tick_labels = [
        f"{_sanitize(g['label'])}\n(n={int(g['values'].size)})"
        for g in groups
    ]
    ax_eff.set_xticks(range(n_groups))
    ax_eff.set_xticklabels(tick_labels, fontsize=8.4, color=ink)
    ax_eff.spines["top"].set_visible(False)
    ax_eff.spines["right"].set_visible(False)
    ax_eff.spines["left"].set_color(ink)
    ax_eff.spines["bottom"].set_color(ink)
    ax_eff.spines["left"].set_linewidth(0.85)
    ax_eff.spines["bottom"].set_linewidth(0.85)
    ax_eff.tick_params(axis="y", labelsize=8.0, colors=ink)
    ax_eff.grid(True, axis="y", linestyle="--", linewidth=0.5, alpha=0.18, color=muted)

    eff_ylabel = (
        ("配对均值差" if paired else "均值差 (\u0394)")
        if is_cjk
        else ("Paired diff." if paired else "Mean diff. (\u0394)")
    )
    ax_eff.set_ylabel(eff_ylabel, fontsize=8.6, color=ink)
    if xlabel:
        ax_eff.set_xlabel(_sanitize(xlabel), fontsize=9.0, color=ink)

    stats_summary: dict[str, Any] = {
        "type": "estimation_plot",
        "mode": mode,
        "control": ctrl_grp["label"],
        "paired": paired,
        "n_bootstrap": n_bootstrap,
        "comparisons": comparisons,
    }
    return {
        "type": "estimation_plot",
        "mode": mode,
        "comparisons": comparisons,
        "stats": stats_summary,
        "brackets": [],
    }
