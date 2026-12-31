"""`marsilea`-Inspired Declarative Cross-Layout Matrix Engine (yf-design v5.46.0).

Pure NumPy + SciPy + Matplotlib + `_clinical_omics._shared` implementation, zero new deps, MIT.
Supports a central matrix (`heatmap` or `dot_matrix`) surrounded by declarative
`top`, `bottom`, `left`, and `right` side plotters (`bar`, `box`, `scatter`, `colors`,
`numbers`) with optional scipy Ward hierarchical clustering that consistently reorders
the central matrix and every aligned side track.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import leaves_list, linkage

from ._shared import (
    _build_diverging_cmap,
    _format_compact_num,
    _resolve_colors_and_theme,
    _sanitize,
    plt_max_n_locator,
)

# Default proportional inset sizes per plotter type (relative weights before budgeting)
_SIDE_DEFAULT_SIZES: dict[str, float] = {
    "colors": 0.048,
    "numbers": 0.088,
    "bar": 0.125,
    "box": 0.145,
    "scatter": 0.125,
}

_VALID_SIDES: tuple[str, ...] = ("top", "bottom", "left", "right")
_VALID_PLOTTER_TYPES: tuple[str, ...] = ("bar", "box", "scatter", "colors", "numbers")

# Strict outer budget constraints inside host axes [0, 1] x [0, 1]
_MAX_TOTAL_WIDTH: float = 0.94
_MAX_TOTAL_HEIGHT: float = 0.88


def _to_2d_float(raw: Any, name: str) -> np.ndarray:
    """Convert raw matrix-like input to a 2D float ndarray with validation."""
    if raw is None:
        raise ValueError(f"cross_layout requires '{name}' matrix")
    arr = np.asarray(raw, dtype=float)
    if arr.ndim != 2 or arr.shape[0] == 0 or arr.shape[1] == 0:
        raise ValueError(f"'{name}' must be a non-empty 2D matrix, got shape {arr.shape}")
    return arr


def _impute_for_clustering(mat: np.ndarray) -> np.ndarray:
    """Replace non-finite entries with column means (or 0.0) so Ward linkage never fails."""
    clean = np.array(mat, dtype=float, copy=True)
    if np.all(np.isfinite(clean)):
        return clean
    for j in range(clean.shape[1]):
        col = clean[:, j]
        mask = np.isfinite(col)
        fill = float(np.mean(col[mask])) if np.any(mask) else 0.0
        col[~mask] = fill
        clean[:, j] = col
    return clean


def _ward_order(mat: np.ndarray, axis: int) -> np.ndarray:
    """Compute scipy Ward hierarchical leaf order along axis (0=rows, 1=cols)."""
    data = _impute_for_clustering(mat)
    if axis == 1:
        data = data.T
    n = data.shape[0]
    if n < 2:
        return np.arange(n, dtype=int)
    # If all rows are identical, avoid degenerate zero-distance issues
    if np.allclose(data, data[0:1, :], atol=1e-12):
        return np.arange(n, dtype=int)
    z = linkage(data, method="ward")
    return np.asarray(leaves_list(z), dtype=int)


def _reorder_1d_like(values: Any, order: np.ndarray) -> Any:
    """Reorder a 1D list/tuple/ndarray (or list of sequences for boxplots) by integer indices."""
    if values is None:
        return None
    if isinstance(values, np.ndarray):
        if values.ndim >= 1 and values.shape[0] == len(order):
            return values[order]
        return values
    if isinstance(values, (list, tuple)):
        if len(values) == len(order):
            return [values[int(i)] for i in order]
        return list(values)
    return values


def _reorder_plotter(plotter: dict[str, Any], order: np.ndarray) -> dict[str, Any]:
    """Return a shallow copy of a side plotter dict with values and per-item colors reordered."""
    reordered = dict(plotter)
    reordered["values"] = _reorder_1d_like(plotter.get("values"), order)
    raw_colors = plotter.get("colors")
    if isinstance(raw_colors, (list, tuple, np.ndarray)) and len(raw_colors) == len(order):
        reordered["colors"] = _reorder_1d_like(raw_colors, order)
    return reordered


def _is_categorical_values(values: Any, plotter: dict[str, Any]) -> bool:
    """Determine whether a 'colors' side track is categorical or continuous."""
    if isinstance(plotter.get("colors"), dict):
        return True
    if plotter.get("cmap") is not None:
        # Explicit cmap signals continuous unless non-numeric strings are present
        if isinstance(values, np.ndarray):
            if np.issubdtype(values.dtype, np.number):
                return False
        else:
            try:
                arr = np.asarray(values, dtype=float)
                if np.all(np.isfinite(arr)):
                    return False
            except (TypeError, ValueError):
                return True
    if isinstance(values, np.ndarray) and np.issubdtype(values.dtype, np.number):
        return False
    seq = list(values) if values is not None else []
    if not seq:
        return True
    for item in seq:
        if isinstance(item, (bool, str)) or item is None:
            return True
        if not isinstance(item, (int, float, np.number)):
            return True
    return False


def _resolve_plotter_size(plotter: dict[str, Any]) -> float:
    """Extract normalized weight for a side plotter."""
    raw = plotter.get("size")
    if raw is not None:
        val = float(raw)
        if math.isfinite(val) and val > 0.0:
            return val
    ptype = str(plotter.get("type") or "bar").lower().strip()
    return _SIDE_DEFAULT_SIZES.get(ptype, 0.12)


def _compute_cross_layout_budget(
    top: list[dict[str, Any]],
    bottom: list[dict[str, Any]],
    left: list[dict[str, Any]],
    right: list[dict[str, Any]],
    *,
    has_title: bool,
    has_cbar: bool,
    has_cat_legend: bool,
    has_size_legend: bool,
    has_row_labels: bool,
    has_col_labels: bool,
) -> dict[str, Any]:
    """Compute non-overlapping inset-axes bounds inside host ax [0, 1] x [0, 1].

    Guarantees:
      - Total allocated width (all horizontal insets + gaps + sidebar) <= 0.94
      - Total allocated height (all vertical insets + gaps) <= 0.88
    """
    gap_h = 0.022
    gap_v = 0.024
    sidebar_w = 0.0
    if has_cbar or has_cat_legend or has_size_legend:
        sidebar_w = 0.145 if has_cat_legend else 0.085

    left_w_list = [_resolve_plotter_size(p) for p in left]
    right_w_list = [_resolve_plotter_size(p) for p in right]
    top_h_list = [_resolve_plotter_size(p) for p in top]
    bottom_h_list = [_resolve_plotter_size(p) for p in bottom]

    # Desired center span
    center_w = 0.44
    center_h = 0.44

    # Horizontal gaps: between left tracks, left-center, center-right, between right tracks, right-sidebar
    n_h_gaps = len(left) + len(right) + (1 if sidebar_w > 0.0 else 0)
    total_h_gaps = n_h_gaps * gap_h
    raw_content_w = sum(left_w_list) + center_w + sum(right_w_list) + sidebar_w
    max_content_w = _MAX_TOTAL_WIDTH - total_h_gaps

    if raw_content_w > max_content_w and raw_content_w > 0.0:
        scale_w = max_content_w / raw_content_w
        left_w_list = [w * scale_w for w in left_w_list]
        right_w_list = [w * scale_w for w in right_w_list]
        center_w *= scale_w
        sidebar_w *= scale_w

    total_w = sum(left_w_list) + center_w + sum(right_w_list) + sidebar_w + total_h_gaps
    # Left origin leaves modest space for row labels / side y-labels
    left_margin = 0.065 if (has_row_labels or left or top or bottom) else 0.03
    if left_margin + total_w > 0.985:
        left_margin = max(0.015, 0.985 - total_w)

    # Vertical gaps: between bottom tracks, bottom-center, center-top, between top tracks
    n_v_gaps = len(top) + len(bottom)
    total_v_gaps = n_v_gaps * gap_v
    raw_content_h = sum(top_h_list) + center_h + sum(bottom_h_list)
    max_content_h = _MAX_TOTAL_HEIGHT - total_v_gaps

    if raw_content_h > max_content_h and raw_content_h > 0.0:
        scale_h = max_content_h / raw_content_h
        top_h_list = [h * scale_h for h in top_h_list]
        bottom_h_list = [h * scale_h for h in bottom_h_list]
        center_h *= scale_h

    total_h = sum(top_h_list) + center_h + sum(bottom_h_list) + total_v_gaps
    bottom_margin = 0.075 if has_col_labels else 0.045
    top_reserve = 0.065 if has_title else 0.03
    if bottom_margin + total_h + top_reserve > 0.99:
        bottom_margin = max(0.025, 0.99 - total_h - top_reserve)

    # Compute exact rectangles [x0, y0, w, h]
    x_cursor = left_margin
    left_rects: list[list[float]] = []
    # List order 0 = innermost (closest to center) or outermost?
    # Convention: index 0 is closest to the center matrix (marsilea-style layering).
    # So from left to right on screen we draw reversed(left).
    for idx in range(len(left) - 1, -1, -1):
        w = left_w_list[idx]
        left_rects.append([x_cursor, 0.0, w, center_h])  # y0 filled below
        x_cursor += w + gap_h
    left_rects_by_idx: list[list[float]] = [[] for _ in left]
    for draw_pos, idx in enumerate(range(len(left) - 1, -1, -1)):
        left_rects_by_idx[idx] = left_rects[draw_pos]

    center_x0 = x_cursor
    x_cursor += center_w + (gap_h if right else 0.0)

    right_rects_by_idx: list[list[float]] = []
    for idx, w in enumerate(right):
        rw = right_w_list[idx]
        right_rects_by_idx.append([x_cursor, 0.0, rw, center_h])  # y0 filled below
        x_cursor += rw + gap_h

    sidebar_x0 = x_cursor if right else (center_x0 + center_w + gap_h)

    y_cursor = bottom_margin
    bottom_rects_by_idx: list[list[float]] = [[] for _ in bottom]
    # Convention: index 0 is closest to center; draw outermost at bottom first
    for idx in range(len(bottom) - 1, -1, -1):
        bh = bottom_h_list[idx]
        bottom_rects_by_idx[idx] = [center_x0, y_cursor, center_w, bh]
        y_cursor += bh + gap_v

    center_y0 = y_cursor
    y_cursor += center_h + (gap_v if top else 0.0)

    top_rects_by_idx: list[list[float]] = []
    for idx in range(len(top)):
        th = top_h_list[idx]
        top_rects_by_idx.append([center_x0, y_cursor, center_w, th])
        y_cursor += th + gap_v

    # Fill y0 = center_y0 for left and right tracks
    for rect in left_rects_by_idx:
        rect[1] = center_y0
    for rect in right_rects_by_idx:
        rect[1] = center_y0

    return {
        "center": [center_x0, center_y0, center_w, center_h],
        "top": top_rects_by_idx,
        "bottom": bottom_rects_by_idx,
        "left": left_rects_by_idx,
        "right": right_rects_by_idx,
        "sidebar": [sidebar_x0, bottom_margin, sidebar_w, total_h],
        "total_width": float(round(total_w, 6)),
        "total_height": float(round(total_h, 6)),
        "title_y": min(0.975, y_cursor + 0.015),
        "title_x": center_x0 + center_w * 0.5,
    }


def _symmetric_limits(arr: np.ndarray, *, include_zero: bool = True, pad_frac: float = 0.14) -> tuple[float, float]:
    """Compute clean axis limits with symmetric padding when negative values are present."""
    finite = arr[np.isfinite(arr)]
    if finite.size == 0:
        return (-1.0, 1.0)
    vmin = float(np.min(finite))
    vmax = float(np.max(finite))
    if include_zero:
        vmin = min(vmin, 0.0)
        vmax = max(vmax, 0.0)
    span = vmax - vmin
    if span <= 1e-12:
        pad = max(1.0, abs(vmax) * 0.25)
        return (vmin - pad, vmax + pad)
    pad = span * pad_frac
    if vmin < 0.0 and vmax > 0.0:
        abs_max = max(abs(vmin), abs(vmax)) * (1.0 + pad_frac)
        return (-abs_max, abs_max)
    if vmin < 0.0:
        return (vmin - pad, vmax if include_zero and vmax == 0.0 else vmax + pad * 0.5)
    return (vmin if include_zero and vmin == 0.0 else vmin - pad * 0.5, vmax + pad)


def _style_side_axes(sax, side: str, border_col: str, ink: str) -> None:
    """Apply clean publication spine styling for a side plotter axis."""
    for spine_name in ("top", "right", "bottom", "left"):
        sax.spines[spine_name].set_color(border_col)
        sax.spines[spine_name].set_linewidth(0.7)
    if side in ("top", "bottom"):
        sax.spines["top"].set_visible(False)
        sax.spines["right"].set_visible(False)
    else:
        sax.spines["top"].set_visible(False)
        sax.spines["right"].set_visible(False)
    sax.tick_params(colors=ink, labelsize=6.5, width=0.6, length=2.2, pad=2.0)


def _draw_side_plotter(
    sax,
    plotter: dict[str, Any],
    side: str,
    n_items: int,
    series_colors: list[str],
    theme: dict[str, Any],
    *,
    is_outermost_labels: bool,
    item_labels: list[str] | None,
) -> tuple[dict[str, Any], tuple[str, list[tuple[str, str]]] | None]:
    """Render one declarative side plotter onto `sax`.

    Returns (summary_dict, optional_categorical_legend_entry).
    """
    from matplotlib.patches import Rectangle

    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    border_col = theme["semantic"]["border_subtle"]
    ptype = str(plotter.get("type") or "bar").lower().strip()
    name = _sanitize(str(plotter.get("name") or ptype.capitalize()))
    values = plotter.get("values")
    raw_colors = plotter.get("colors")
    fmt = plotter.get("fmt")
    legend_entry: tuple[str, list[tuple[str, str]]] | None = None

    positions = np.arange(n_items, dtype=float)
    is_horiz_items = side in ("top", "bottom")

    if ptype == "bar":
        arr = np.asarray(values, dtype=float).ravel()
        has_neg = bool(np.any(arr[np.isfinite(arr)] < 0.0))
        lo, hi = _symmetric_limits(arr, include_zero=True, pad_frac=0.14)
        if isinstance(raw_colors, str) and raw_colors.strip():
            bar_colors: Any = raw_colors.strip()
        elif isinstance(raw_colors, (list, tuple, np.ndarray)) and len(raw_colors) == n_items:
            bar_colors = [str(c) for c in raw_colors]
        elif has_neg:
            pos_col = series_colors[1 % len(series_colors)]
            neg_col = series_colors[0]
            bar_colors = [pos_col if float(v) >= 0.0 else neg_col for v in arr]
        else:
            bar_colors = series_colors[0]

        if is_horiz_items:
            sax.bar(positions, arr, width=0.68, color=bar_colors, edgecolor="none", zorder=3)
            sax.set_xlim(-0.5, n_items - 0.5)
            sax.set_ylim(lo, hi)
            if has_neg:
                sax.axhline(0.0, color=sec, linewidth=0.7, zorder=2)
            sax.yaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_ylabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="x", which="both", bottom=False, top=False, labelbottom=False)
        else:
            sax.barh(positions, arr, height=0.68, color=bar_colors, edgecolor="none", zorder=3)
            sax.set_ylim(n_items - 0.5, -0.5)
            if side == "left":
                sax.set_xlim(hi, lo)
            else:
                sax.set_xlim(lo, hi)
            if has_neg:
                sax.axvline(0.0, color=sec, linewidth=0.7, zorder=2)
            sax.xaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_xlabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="y", which="both", left=False, right=False, labelleft=False)

    elif ptype == "box":
        if isinstance(values, np.ndarray) and values.ndim == 2:
            groups = [values[i, np.isfinite(values[i, :])] for i in range(values.shape[0])]
        else:
            groups = []
            for seq in (values if values is not None else []):
                g = np.asarray(seq, dtype=float).ravel()
                groups.append(g[np.isfinite(g)])
        all_vals = np.concatenate([g for g in groups if g.size > 0]) if any(g.size > 0 for g in groups) else np.array([0.0])
        lo, hi = _symmetric_limits(all_vals, include_zero=False, pad_frac=0.14)
        fill_col = str(raw_colors) if isinstance(raw_colors, str) else series_colors[2 % len(series_colors)]
        bp = sax.boxplot(
            groups,
            positions=positions,
            widths=0.58,
            orientation="vertical" if is_horiz_items else "horizontal",
            patch_artist=True,
            showfliers=False,
            medianprops={"color": ink, "linewidth": 1.0},
            whiskerprops={"color": sec, "linewidth": 0.75},
            capprops={"color": sec, "linewidth": 0.75},
            boxprops={"edgecolor": ink, "linewidth": 0.65, "facecolor": fill_col, "alpha": 0.75},
        )
        if isinstance(raw_colors, (list, tuple, np.ndarray)) and len(raw_colors) == len(bp["boxes"]):
            for patch, col in zip(bp["boxes"], raw_colors):
                patch.set_facecolor(str(col))
        if is_horiz_items:
            sax.set_xlim(-0.5, n_items - 0.5)
            sax.set_ylim(lo, hi)
            sax.yaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_ylabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="x", which="both", bottom=False, top=False, labelbottom=False)
        else:
            sax.set_ylim(n_items - 0.5, -0.5)
            if side == "left":
                sax.set_xlim(hi, lo)
            else:
                sax.set_xlim(lo, hi)
            sax.xaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_xlabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="y", which="both", left=False, right=False, labelleft=False)

    elif ptype == "scatter":
        sc_col = (
            raw_colors.strip()
            if isinstance(raw_colors, str) and raw_colors.strip()
            else (
                [str(c) for c in raw_colors]
                if isinstance(raw_colors, (list, tuple, np.ndarray)) and len(raw_colors) == n_items
                else series_colors[3 % len(series_colors)]
            )
        )
        # Support either 1D array or list of 1D arrays per index
        arr_1d = None
        try:
            cand = np.asarray(values, dtype=float)
            if cand.ndim == 1 and cand.shape[0] == n_items:
                arr_1d = cand
        except (TypeError, ValueError):
            arr_1d = None

        if arr_1d is not None:
            lo, hi = _symmetric_limits(arr_1d, include_zero=False, pad_frac=0.16)
            if is_horiz_items:
                sax.scatter(positions, arr_1d, s=24, c=sc_col, edgecolors="#FFFFFF", linewidths=0.45, zorder=3)
            else:
                sax.scatter(arr_1d, positions, s=24, c=sc_col, edgecolors="#FFFFFF", linewidths=0.45, zorder=3)
        else:
            xs_all: list[float] = []
            ys_all: list[float] = []
            for idx, seq in enumerate(values if values is not None else []):
                vals_i = np.asarray(seq, dtype=float).ravel()
                vals_i = vals_i[np.isfinite(vals_i)]
                for v in vals_i:
                    xs_all.append(float(idx))
                    ys_all.append(float(v))
            all_v = np.asarray(ys_all, dtype=float) if ys_all else np.array([0.0])
            lo, hi = _symmetric_limits(all_v, include_zero=False, pad_frac=0.16)
            if is_horiz_items:
                sax.scatter(xs_all, ys_all, s=16, c=series_colors[3 % len(series_colors)], alpha=0.82, edgecolors="none", zorder=3)
            else:
                sax.scatter(ys_all, xs_all, s=16, c=series_colors[3 % len(series_colors)], alpha=0.82, edgecolors="none", zorder=3)

        if is_horiz_items:
            sax.set_xlim(-0.5, n_items - 0.5)
            sax.set_ylim(lo, hi)
            sax.yaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_ylabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="x", which="both", bottom=False, top=False, labelbottom=False)
        else:
            sax.set_ylim(n_items - 0.5, -0.5)
            if side == "left":
                sax.set_xlim(hi, lo)
            else:
                sax.set_xlim(lo, hi)
            sax.xaxis.set_major_locator(plt_max_n_locator(3))
            _style_side_axes(sax, side, border_col, ink)
            sax.set_xlabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="y", which="both", left=False, right=False, labelleft=False)

    elif ptype == "colors":
        if _is_categorical_values(values, plotter):
            items = [str(v) for v in (values if values is not None else [])]
            unique_cats: list[str] = []
            for cat in items:
                if cat not in unique_cats:
                    unique_cats.append(cat)
            if isinstance(raw_colors, dict):
                color_map = {str(k): str(v) for k, v in raw_colors.items()}
                for idx, cat in enumerate(unique_cats):
                    if cat not in color_map:
                        color_map[cat] = series_colors[idx % len(series_colors)]
            else:
                color_map = {
                    cat: series_colors[idx % len(series_colors)]
                    for idx, cat in enumerate(unique_cats)
                }
            for idx, cat in enumerate(items):
                fc = color_map[cat]
                if is_horiz_items:
                    rect = Rectangle((idx - 0.5, 0.0), 1.0, 1.0, facecolor=fc, edgecolor="#FFFFFF", linewidth=0.55)
                else:
                    rect = Rectangle((0.0, idx - 0.5), 1.0, 1.0, facecolor=fc, edgecolor="#FFFFFF", linewidth=0.55)
                sax.add_patch(rect)
            legend_entry = (name, [(cat, color_map[cat]) for cat in unique_cats])
        else:
            arr = np.asarray(values, dtype=float).ravel()
            cmap_name = str(plotter.get("cmap") or "viridis")
            img_data = arr.reshape(1, -1) if is_horiz_items else arr.reshape(-1, 1)
            extent = (-0.5, n_items - 0.5, 0.0, 1.0) if is_horiz_items else (0.0, 1.0, n_items - 0.5, -0.5)
            sax.imshow(img_data, aspect="auto", cmap=cmap_name, interpolation="nearest", extent=extent)

        if is_horiz_items:
            sax.set_xlim(-0.5, n_items - 0.5)
            sax.set_ylim(0.0, 1.0)
            sax.set_yticks([])
            sax.set_ylabel(name, fontsize=7.0, color=ink, rotation=0, ha="right", va="center", labelpad=4.0)
            sax.tick_params(axis="x", which="both", bottom=False, top=False, labelbottom=False)
        else:
            sax.set_ylim(n_items - 0.5, -0.5)
            sax.set_xlim(0.0, 1.0)
            sax.set_xticks([])
            sax.set_xlabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="y", which="both", left=False, right=False, labelleft=False)
        for spine in sax.spines.values():
            spine.set_visible(True)
            spine.set_color(border_col)
            spine.set_linewidth(0.6)

    elif ptype == "numbers":
        arr = np.asarray(values, dtype=float).ravel()
        for idx in range(n_items):
            val = float(arr[idx])
            if not math.isfinite(val):
                txt = "NA"
            elif isinstance(fmt, str) and fmt.strip():
                txt = fmt.format(val)
            else:
                txt = _format_compact_num(val)
            if is_horiz_items:
                sax.text(float(idx), 0.5, txt, ha="center", va="center", fontsize=6.5, color=ink)
            else:
                sax.text(0.5, float(idx), txt, ha="center", va="center", fontsize=6.5, color=ink)
        if is_horiz_items:
            sax.set_xlim(-0.5, n_items - 0.5)
            sax.set_ylim(0.0, 1.0)
            sax.set_yticks([])
            sax.set_ylabel(name, fontsize=7.0, color=ink, rotation=0, ha="right", va="center", labelpad=4.0)
            sax.tick_params(axis="x", which="both", bottom=False, top=False, labelbottom=False)
        else:
            sax.set_ylim(n_items - 0.5, -0.5)
            sax.set_xlim(0.0, 1.0)
            sax.set_xticks([])
            sax.set_xlabel(name, fontsize=7.0, color=ink, labelpad=3.0)
            sax.tick_params(axis="y", which="both", left=False, right=False, labelleft=False)
        for spine in sax.spines.values():
            spine.set_visible(False)
    else:
        raise ValueError(f"Unsupported side plotter type '{ptype}'. Expected one of {_VALID_PLOTTER_TYPES}.")

    # Apply outer row/column tick labels cleanly only on the outermost track
    if is_outermost_labels and item_labels is not None:
        if side == "bottom":
            sax.set_xticks(positions)
            sax.set_xticklabels([_sanitize(lbl) for lbl in item_labels], fontsize=6.8, rotation=30, ha="right", color=ink)
            sax.tick_params(axis="x", bottom=True, labelbottom=True, length=2.0, pad=1.5)
        elif side == "left":
            sax.set_yticks(positions)
            sax.set_yticklabels([_sanitize(lbl) for lbl in item_labels], fontsize=6.8, color=ink)
            sax.tick_params(axis="y", left=True, labelleft=True, length=2.0, pad=2.0)

    summary = {"name": str(plotter.get("name") or ptype), "type": ptype, "count": int(n_items)}
    return summary, legend_entry


def draw_cross_layout_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a `marsilea`-inspired cross-layout matrix panel with aligned side plotters.

    Parameters
    ----------
    ax : matplotlib.axes.Axes
        Host axes container. Turned off and subdivided via proportional `inset_axes`.
    panel : dict
        Declarative specification:
          - center_type: "heatmap" (default) or "dot_matrix"
          - matrix: 2D array (for heatmap, or fallback for color_matrix)
          - size_matrix, color_matrix: 2D arrays (for dot_matrix)
          - row_labels, col_labels: optional sequences
          - top, bottom, left, right: optional lists of side plotter dicts
            `{type: "bar"|"box"|"scatter"|"colors"|"numbers", name, values, colors?, cmap?, size?, fmt?}`
          - cluster_rows, cluster_cols: optional bool (scipy Ward clustering)
          - cmap, vmin, vmax, title, annotate, fmt
    colors : list[str] | None
        Optional palette override.
    theme : dict | None
        Optional resolved theme dict.

    Returns
    -------
    dict[str, Any]
        `{"shape": (n_rows, n_cols), "center_type": str, "sides_summary": dict, "clustered": dict}`.
    """
    from matplotlib.patches import Rectangle

    series_colors, resolved_theme = _resolve_colors_and_theme(colors, theme)
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border_col = resolved_theme["semantic"]["border_subtle"]
    bg = resolved_theme["bg"]

    center_type = str(panel.get("center_type") or "heatmap").lower().strip()
    if center_type not in ("heatmap", "dot_matrix"):
        raise ValueError(f"Unsupported center_type '{center_type}'. Expected 'heatmap' or 'dot_matrix'.")

    if center_type == "heatmap":
        raw_mat = panel.get("matrix")
        if raw_mat is None:
            raw_mat = panel.get("color_matrix")
        mat_color = _to_2d_float(raw_mat, "matrix")
        mat_size: np.ndarray | None = None
    else:
        raw_color = panel.get("color_matrix")
        if raw_color is None:
            raw_color = panel.get("matrix")
        raw_size = panel.get("size_matrix")
        if raw_size is None:
            raw_size = raw_color
        mat_color = _to_2d_float(raw_color, "color_matrix")
        mat_size = _to_2d_float(raw_size, "size_matrix")
        if mat_size.shape != mat_color.shape:
            raise ValueError(
                f"size_matrix shape {mat_size.shape} must match color_matrix shape {mat_color.shape}"
            )

    n_rows, n_cols = mat_color.shape

    raw_row_labels = panel.get("row_labels")
    row_labels = [str(x) for x in raw_row_labels] if raw_row_labels is not None else [f"R{i + 1}" for i in range(n_rows)]
    raw_col_labels = panel.get("col_labels")
    col_labels = [str(x) for x in raw_col_labels] if raw_col_labels is not None else [f"C{j + 1}" for j in range(n_cols)]

    side_specs: dict[str, list[dict[str, Any]]] = {
        side: [dict(p) for p in (panel.get(side) or [])]
        for side in _VALID_SIDES
    }

    # Optional scipy Ward clustering reordering center + ALL aligned side plotters consistently
    do_cluster_rows = bool(panel.get("cluster_rows", False))
    do_cluster_cols = bool(panel.get("cluster_cols", False))
    row_order = _ward_order(mat_color, axis=0) if do_cluster_rows else np.arange(n_rows, dtype=int)
    col_order = _ward_order(mat_color, axis=1) if do_cluster_cols else np.arange(n_cols, dtype=int)

    mat_color = mat_color[np.ix_(row_order, col_order)]
    if mat_size is not None:
        mat_size = mat_size[np.ix_(row_order, col_order)]
    row_labels = [row_labels[int(i)] for i in row_order]
    col_labels = [col_labels[int(j)] for j in col_order]

    side_specs["left"] = [_reorder_plotter(p, row_order) for p in side_specs["left"]]
    side_specs["right"] = [_reorder_plotter(p, row_order) for p in side_specs["right"]]
    side_specs["top"] = [_reorder_plotter(p, col_order) for p in side_specs["top"]]
    side_specs["bottom"] = [_reorder_plotter(p, col_order) for p in side_specs["bottom"]]

    has_cat_legend = any(
        str(p.get("type") or "").lower().strip() == "colors"
        and _is_categorical_values(p.get("values"), p)
        for side in _VALID_SIDES
        for p in side_specs[side]
    )
    title = str(panel.get("title") or "").strip()

    budget = _compute_cross_layout_budget(
        side_specs["top"],
        side_specs["bottom"],
        side_specs["left"],
        side_specs["right"],
        has_title=bool(title),
        has_cbar=True,
        has_cat_legend=has_cat_legend,
        has_size_legend=(center_type == "dot_matrix"),
        has_row_labels=bool(row_labels),
        has_col_labels=bool(col_labels),
    )

    # Clear and hide host axes so only clean inset axes are visible
    ax.set_axis_off()
    ax.set_facecolor(bg)

    # Determine colormap & normalization
    finite_vals = mat_color[np.isfinite(mat_color)]
    has_neg_and_pos = finite_vals.size > 0 and float(np.min(finite_vals)) < 0.0 < float(np.max(finite_vals))
    raw_cmap = panel.get("cmap")
    if raw_cmap is not None:
        cmap_obj: Any = raw_cmap
    elif has_neg_and_pos:
        cmap_obj = _build_diverging_cmap("#1F4E79", "#F7F8FA", "#B83B2A")
    else:
        cmap_obj = "viridis"

    vmin = panel.get("vmin")
    vmax = panel.get("vmax")
    if vmin is None or vmax is None:
        if finite_vals.size == 0:
            v_lo, v_hi = -1.0, 1.0
        elif has_neg_and_pos and raw_cmap is None:
            abs_max = float(np.max(np.abs(finite_vals)))
            v_lo, v_hi = -abs_max, abs_max
        else:
            v_lo = float(np.min(finite_vals))
            v_hi = float(np.max(finite_vals))
            if abs(v_hi - v_lo) < 1e-12:
                v_lo -= 0.5
                v_hi += 0.5
        vmin = float(v_lo) if vmin is None else float(vmin)
        vmax = float(v_hi) if vmax is None else float(vmax)
    else:
        vmin = float(vmin)
        vmax = float(vmax)

    # Draw central matrix inset
    cax = ax.inset_axes(budget["center"])
    mappable: Any = None
    if center_type == "heatmap":
        mappable = cax.imshow(
            mat_color,
            aspect="auto",
            cmap=cmap_obj,
            vmin=vmin,
            vmax=vmax,
            interpolation="nearest",
        )
        if bool(panel.get("annotate", False)):
            num_fmt = str(panel.get("fmt") or "{:.2f}")
            mid_v = 0.5 * (vmin + vmax)
            half_span = max(0.5 * (vmax - vmin), 1e-9)
            for i in range(n_rows):
                for j in range(n_cols):
                    val = float(mat_color[i, j])
                    if not math.isfinite(val):
                        continue
                    txt_col = "#FFFFFF" if abs(val - mid_v) / half_span > 0.58 else ink
                    cax.text(j, i, num_fmt.format(val), ha="center", va="center", fontsize=6.0, color=txt_col)
    else:
        assert mat_size is not None
        xs, ys = np.meshgrid(np.arange(n_cols), np.arange(n_rows))
        c_flat = mat_color.ravel()
        s_flat = mat_size.ravel()
        s_finite = s_flat[np.isfinite(s_flat)]
        if s_finite.size > 0:
            s_min = float(np.min(s_finite))
            s_max = float(np.max(s_finite))
        else:
            s_min, s_max = 0.0, 1.0
        s_span = max(s_max - s_min, 1e-9)
        s_norm = np.clip((s_flat - s_min) / s_span, 0.0, 1.0)
        sizes_pt2 = 22.0 + s_norm * 190.0
        cax.set_facecolor("#FAFBFD")
        mappable = cax.scatter(
            xs.ravel(),
            ys.ravel(),
            s=sizes_pt2,
            c=c_flat,
            cmap=cmap_obj,
            vmin=vmin,
            vmax=vmax,
            edgecolors=border_col,
            linewidths=0.45,
            zorder=3,
        )
        # Subtle gridlines for dot matrix readability
        cax.set_xticks(np.arange(-0.5, n_cols, 1), minor=True)
        cax.set_yticks(np.arange(-0.5, n_rows, 1), minor=True)
        cax.grid(which="minor", color=border_col, linestyle="-", linewidth=0.4, alpha=0.65, zorder=1)
        cax.tick_params(which="minor", bottom=False, left=False)

    cax.set_xlim(-0.5, n_cols - 0.5)
    cax.set_ylim(n_rows - 0.5, -0.5)
    for spine in cax.spines.values():
        spine.set_color(border_col)
        spine.set_linewidth(0.75)

    if not side_specs["left"]:
        cax.set_yticks(np.arange(n_rows))
        cax.set_yticklabels([_sanitize(lbl) for lbl in row_labels], fontsize=6.8, color=ink)
        cax.tick_params(axis="y", left=True, labelleft=True, length=2.0, pad=2.0)
    else:
        cax.set_yticks([])

    if not side_specs["bottom"]:
        cax.set_xticks(np.arange(n_cols))
        cax.set_xticklabels([_sanitize(lbl) for lbl in col_labels], fontsize=6.8, rotation=30, ha="right", color=ink)
        cax.tick_params(axis="x", bottom=True, labelbottom=True, length=2.0, pad=1.5)
    else:
        cax.set_xticks([])

    # Draw all side plotters
    sides_summary: dict[str, list[dict[str, Any]]] = {}
    cat_legends: list[tuple[str, list[tuple[str, str]]]] = []

    for side in _VALID_SIDES:
        plist = side_specs[side]
        rects = budget[side]
        n_items = n_cols if side in ("top", "bottom") else n_rows
        labels_for_side = col_labels if side in ("top", "bottom") else row_labels
        summaries: list[dict[str, Any]] = []
        for idx, plotter in enumerate(plist):
            sax = ax.inset_axes(rects[idx])
            is_outer = (idx == len(plist) - 1) and (side in ("bottom", "left"))
            summary, leg = _draw_side_plotter(
                sax,
                plotter,
                side,
                n_items,
                series_colors,
                resolved_theme,
                is_outermost_labels=is_outer,
                item_labels=labels_for_side,
            )
            summaries.append(summary)
            if leg is not None:
                cat_legends.append(leg)
        sides_summary[side] = summaries

    # Draw non-overlapping sidebar: colorbar + optional dot-size legend + categorical legends
    sb_x0, sb_y0, sb_w, sb_h = budget["sidebar"]
    if sb_w > 0.0 and sb_h > 0.0:
        fig = ax.get_figure()
        # Reserve top fraction of sidebar for colorbar
        cbar_h = min(0.28, sb_h * 0.42)
        cbar_w = min(0.024, sb_w * 0.24)
        cbar_x0 = sb_x0 + 0.012
        cbar_y0 = sb_y0 + sb_h - cbar_h - 0.035
        cbar_ax = ax.inset_axes([cbar_x0, cbar_y0, cbar_w, cbar_h])
        cb = fig.colorbar(mappable, cax=cbar_ax)
        cb.outline.set_edgecolor(border_col)
        cb.outline.set_linewidth(0.6)
        cb.ax.tick_params(labelsize=6.3, colors=ink, width=0.5, length=2.0, pad=1.5)
        cbar_label = _sanitize(str(panel.get("cbar_label") or ("Value" if center_type == "heatmap" else "Color")))
        cbar_ax.set_title(cbar_label, fontsize=6.8, color=ink, pad=4.0, loc="left")

        cursor_y = cbar_y0 - 0.045
        # Render categorical legends stacked cleanly in host ax coordinates below colorbar
        if cat_legends:
            row_step = min(0.032, max(0.020, (cursor_y - sb_y0) / max(1, sum(len(entries) + 1.4 for _, entries in cat_legends))))
            swatch_w = min(0.018, sb_w * 0.16)
            swatch_h = row_step * 0.62
            for leg_title, entries in cat_legends:
                if cursor_y < sb_y0 + 0.01:
                    break
                ax.text(
                    cbar_x0,
                    cursor_y,
                    leg_title,
                    transform=ax.transAxes,
                    fontsize=6.8,
                    fontweight="bold",
                    color=ink,
                    va="top",
                    ha="left",
                )
                cursor_y -= row_step * 1.05
                for cat_label, cat_hex in entries:
                    if cursor_y < sb_y0:
                        break
                    sw = Rectangle(
                        (cbar_x0, cursor_y - swatch_h),
                        swatch_w,
                        swatch_h,
                        transform=ax.transAxes,
                        facecolor=cat_hex,
                        edgecolor=border_col,
                        linewidth=0.4,
                    )
                    ax.add_patch(sw)
                    ax.text(
                        cbar_x0 + swatch_w + 0.008,
                        cursor_y - swatch_h * 0.5,
                        _sanitize(cat_label),
                        transform=ax.transAxes,
                        fontsize=6.3,
                        color=sec,
                        va="center",
                        ha="left",
                    )
                    cursor_y -= row_step
                cursor_y -= row_step * 0.35

    if title:
        ax.text(
            budget["title_x"],
            budget["title_y"],
            _sanitize(title),
            transform=ax.transAxes,
            fontsize=9.5,
            fontweight="bold",
            color=ink,
            ha="center",
            va="bottom",
        )

    return {
        "shape": (int(n_rows), int(n_cols)),
        "center_type": center_type,
        "sides_summary": sides_summary,
        "clustered": {
            "rows": do_cluster_rows,
            "cols": do_cluster_cols,
            "row_order": [int(i) for i in row_order],
            "col_order": [int(j) for j in col_order],
        },
    }
