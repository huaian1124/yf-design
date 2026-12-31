"""Spatial Transcriptomics Tissue Renderer (yf-design v5.46.0, MIT).

Supports Visium / CosMx / MERFISH-style spot plots with continuous gene expression
(percentile clipping, viridis colormap, colorbar) or categorical cell clusters
(CVD-safe palette, non-overlapping legend), optional tissue outline or automatic
ConvexHull background, physical scale bar, and zoomed ROI inset.

Zero new dependencies (NumPy + SciPy + Matplotlib + `_clinical_omics._shared`).
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np
from scipy.spatial import ConvexHull, QhullError, cKDTree

from ._shared import (
    _format_compact_num,
    _mix_hex,
    _resolve_colors_and_theme,
    _sanitize,
)

# Okabe-Ito inspired CVD-safe categorical palette for cell-type clusters.
_CVD_CLUSTER_PALETTE: tuple[str, ...] = (
    "#0072B2",  # blue
    "#E69F00",  # orange
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#56B4E9",  # sky blue
    "#D55E00",  # vermilion
    "#7A746C",  # warm slate
    "#8E6C88",  # muted plum
    "#4A7C9B",  # steel blue
    "#C28B2E",  # ochre
    "#3B7A57",  # forest teal
    "#6D597A",  # dusty violet
)

_CORNER_OPTIONS: tuple[str, ...] = ("lower right", "lower left", "upper right", "upper left")


def _nice_scale_length(span: float, target_fraction: float = 0.2) -> float:
    """Pick a clean 1/2/5 * 10^k physical scale bar length near target_fraction * span."""
    raw = max(float(span) * float(target_fraction), 1e-9)
    exp = math.floor(math.log10(raw))
    base = 10.0 ** exp
    frac = raw / base
    if frac < 1.5:
        nice = 1.0
    elif frac < 3.5:
        nice = 2.0
    elif frac < 7.5:
        nice = 5.0
    else:
        nice = 10.0
    return float(nice * base)


def _median_nn_spacing(xy: np.ndarray) -> float:
    """Estimate median nearest-neighbor spot spacing in data units via cKDTree."""
    n = xy.shape[0]
    if n < 2:
        return 1.0
    tree = cKDTree(xy)
    dists, _ = tree.query(xy, k=2)
    nn = dists[:, 1]
    pos = nn[np.isfinite(nn) & (nn > 0.0)]
    if pos.size == 0:
        span_x = float(np.max(xy[:, 0]) - np.min(xy[:, 0]))
        span_y = float(np.max(xy[:, 1]) - np.min(xy[:, 1]))
        return max(span_x, span_y, 1.0) * 0.05
    return float(np.median(pos))


def _estimate_spot_size(
    ax: Any,
    nn_spacing: float,
    data_span_x: float,
    data_span_y: float,
    *,
    fill_fraction: float = 0.78,
) -> float:
    """Convert median nearest-neighbor spacing into Matplotlib scatter area (pt^2)."""
    fig = ax.get_figure()
    if fig is not None:
        fw, fh = fig.get_size_inches()
        pos = ax.get_position()
        ax_w_pt = max(float(fw * pos.width * 72.0), 36.0)
        ax_h_pt = max(float(fh * pos.height * 72.0), 36.0)
    else:
        ax_w_pt, ax_h_pt = 288.0, 288.0

    sx = max(float(data_span_x), nn_spacing, 1e-9)
    sy = max(float(data_span_y), nn_spacing, 1e-9)
    pt_per_unit = min(ax_w_pt / sx, ax_h_pt / sy)
    diam_pt = max(nn_spacing * pt_per_unit * fill_fraction, 2.2)
    area_pt2 = math.pi * ((diam_pt * 0.5) ** 2)
    return float(np.clip(area_pt2, 6.0, 260.0))


def _resolve_spot_shape(raw_shape: Any, platform: Any = None) -> tuple[str, str]:
    """Return normalized shape name ('hexagon' | 'circle') and Matplotlib marker."""
    if raw_shape is not None and str(raw_shape).strip():
        s = str(raw_shape).strip().lower()
        if s in ("hexagon", "hex", "h"):
            return "hexagon", "h"
        if s in ("circle", "circ", "o", "dot"):
            return "circle", "o"
        raise ValueError(f"Unsupported spot_shape: {raw_shape!r} (expected 'hexagon' or 'circle')")
    plat = str(platform or "").strip().lower()
    if plat == "visium":
        return "hexagon", "h"
    return "circle", "o"


def _compute_hull_polygon(xy: np.ndarray, pad_dist: float) -> np.ndarray | None:
    """Compute a slightly padded ConvexHull polygon around tissue spots."""
    if xy.shape[0] < 3:
        return None
    try:
        hull = ConvexHull(xy)
    except QhullError:
        return None
    verts = xy[hull.vertices]
    centroid = np.mean(verts, axis=0)
    vectors = verts - centroid
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    return verts + (vectors / norms) * float(pad_dist)


def _choose_scale_bar_loc(requested: str | None, roi_loc: str | None) -> str:
    """Normalize scale bar corner and avoid colliding with zoom ROI inset."""
    loc = str(requested).strip().lower() if requested is not None and str(requested).strip() else None
    if loc is not None:
        if loc not in _CORNER_OPTIONS:
            raise ValueError(f"Unsupported scale_bar loc: {loc!r}")
        if roi_loc is not None and loc == roi_loc:
            # User asked for both in same corner: shift scale bar to opposite horizontal corner.
            return loc.replace("right", "left") if "right" in loc else loc.replace("left", "right")
        return loc
    if roi_loc == "lower right":
        return "lower left"
    return "lower right"


def _draw_scale_bar(
    ax: Any,
    *,
    length: float,
    label: str,
    loc: str,
    x_limits: tuple[float, float],
    y_limits: tuple[float, float],
    invert_y: bool,
    ink: str,
    bg: str,
) -> None:
    """Draw a physically accurate horizontal scale bar inside the main axes."""
    from matplotlib.patches import Rectangle

    x0, x1 = x_limits
    y0, y1 = y_limits
    x_span = max(x1 - x0, 1e-9)
    y_span = max(y1 - y0, 1e-9)
    pad_x = 0.045 * x_span
    pad_y = 0.055 * y_span
    bar_h = 0.016 * y_span

    if "right" in loc:
        bx1 = x1 - pad_x
        bx0 = bx1 - length
    else:
        bx0 = x0 + pad_x
        bx1 = bx0 + length

    is_lower = "lower" in loc
    if is_lower:
        by = (y1 - pad_y - bar_h) if invert_y else (y0 + pad_y)
        text_y = (by - 0.022 * y_span) if invert_y else (by + bar_h + 0.022 * y_span)
        va = "bottom"
    else:
        by = (y0 + pad_y) if invert_y else (y1 - pad_y - bar_h)
        text_y = (by + bar_h + 0.022 * y_span) if invert_y else (by - 0.022 * y_span)
        va = "top"

    rect = Rectangle(
        (bx0, by),
        length,
        bar_h,
        facecolor=ink,
        edgecolor=bg,
        linewidth=0.5,
        zorder=6,
    )
    ax.add_patch(rect)
    ax.text(
        0.5 * (bx0 + bx1),
        text_y,
        _sanitize(label),
        ha="center",
        va=va,
        fontsize=6.8,
        fontweight="bold",
        color=ink,
        bbox={
            "boxstyle": "round,pad=0.16",
            "facecolor": bg,
            "edgecolor": "none",
            "alpha": 0.78,
        },
        zorder=7,
    )


def _inset_bounds_for_loc(loc: str, size: float = 0.34, margin: float = 0.03) -> list[float]:
    """Return [x0, y0, width, height] in axes-fraction coordinates for a corner inset."""
    if loc == "upper right":
        return [1.0 - size - margin, 1.0 - size - margin, size, size]
    if loc == "upper left":
        return [margin, 1.0 - size - margin, size, size]
    if loc == "lower left":
        return [margin, margin, size, size]
    return [1.0 - size - margin, margin, size, size]


def draw_spatial_tissue_panel(
    ax: Any,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a spatial transcriptomics tissue panel onto a Matplotlib Axes.

    Parameters
    ----------
    ax:
        Target Matplotlib Axes.
    panel:
        Mapping supporting:
        - ``x``, ``y``: 1D spot coordinates (required).
        - ``values``: continuous expression array (mutually exclusive with ``clusters``).
        - ``clusters``: categorical cell-type labels (mutually exclusive with ``values``).
        - ``spot_shape``: ``"hexagon"`` (``"h"``) or ``"circle"`` (``"o"``).
        - ``spot_size``: optional explicit scatter area in pt^2.
        - ``cmap``: continuous colormap name/object (default ``"viridis"``).
        - ``clip_percentiles``: ``(low, high)`` tuple (default ``(2.0, 98.0)``).
        - ``vmin`` / ``vmax``: optional explicit continuous color limits.
        - ``show_colorbar``: whether to add a colorbar in continuous mode (default ``True``).
        - ``colorbar_label``: optional colorbar label.
        - ``cluster_colors``: optional dict mapping cluster name -> hex color.
        - ``cluster_order``: optional explicit ordering of cluster labels.
        - ``show_legend``: whether to add a non-overlapping legend in categorical mode (default ``True``).
        - ``tissue_outline``: optional ``(M, 2)`` polygon vertices for tissue contour.
        - ``show_tissue_outline``: when ``True`` and no polygon is supplied, draw automatic
          ``scipy.spatial.ConvexHull`` soft background.
        - ``scale_bar``: ``None``/``True``/dict(``length``, ``label``, ``loc``) or ``False``.
        - ``zoom_roi``: optional dict(``x0``, ``y0``, ``w``, ``h``, ``loc``).
        - ``invert_y``: optional bool (default ``False``).
        - ``title``, ``xlabel``, ``ylabel``: optional text annotations.
    colors, theme:
        Optional palette / theme resolved via ``_clinical_omics._shared``.

    Returns
    -------
    dict[str, Any]
        Summary containing ``mode``, ``n_spots``, ``has_scale_bar``, ``has_zoom_roi``,
        plus ``value_range`` (continuous) or ``n_clusters`` (categorical).
    """
    from matplotlib.colors import Normalize
    from matplotlib.lines import Line2D
    from matplotlib.patches import Polygon

    _, resolved_theme = _resolve_colors_and_theme(colors, theme)
    bg = str(resolved_theme.get("bg") or "#FFFFFF")
    ink = str(resolved_theme.get("ink") or "#1F2937")
    sem = resolved_theme.get("semantic") or {}
    border_col = str(sem.get("border_subtle") or "#CBD5E1")
    sec_col = str(sem.get("text_secondary") or "#475569")

    if panel.get("x") is None or panel.get("y") is None:
        raise ValueError("panel must provide 'x' and 'y' coordinate arrays")

    x_raw = np.asarray(panel["x"], dtype=float).ravel()
    y_raw = np.asarray(panel["y"], dtype=float).ravel()
    if x_raw.size == 0 or x_raw.size != y_raw.size:
        raise ValueError("'x' and 'y' must be non-empty 1D sequences of equal length")

    has_values = panel.get("values") is not None
    has_clusters = panel.get("clusters") is not None
    if has_values == has_clusters:
        raise ValueError("panel must provide either 'values' or 'clusters' (exclusively)")

    finite_xy = np.isfinite(x_raw) & np.isfinite(y_raw)
    if has_values:
        mode = "continuous"
        vals_raw = np.asarray(panel["values"], dtype=float).ravel()
        if vals_raw.size != x_raw.size:
            raise ValueError("'values' must have the same length as 'x' and 'y'")
        keep = finite_xy & np.isfinite(vals_raw)
        x = x_raw[keep]
        y = y_raw[keep]
        vals = vals_raw[keep]
        clusters = None
    else:
        mode = "categorical"
        clust_raw = np.asarray(panel["clusters"], dtype=object).ravel()
        if clust_raw.size != x_raw.size:
            raise ValueError("'clusters' must have the same length as 'x' and 'y'")
        keep = finite_xy & np.array([c is not None and str(c).strip() != "" for c in clust_raw], dtype=bool)
        x = x_raw[keep]
        y = y_raw[keep]
        vals = None
        clusters = np.array([str(c) for c in clust_raw[keep]], dtype=object)

    n_spots = int(x.size)
    if n_spots == 0:
        raise ValueError("No valid finite spots remain after filtering")

    xy = np.column_stack([x, y])
    nn_spacing = _median_nn_spacing(xy)
    x_min, x_max = float(np.min(x)), float(np.max(x))
    y_min, y_max = float(np.min(y)), float(np.max(y))
    x_span = max(x_max - x_min, nn_spacing, 1e-6)
    y_span = max(y_max - y_min, nn_spacing, 1e-6)

    pad_x_lo = max(0.08 * x_span, 1.0 * nn_spacing)
    pad_x_hi = max(0.08 * x_span, 1.0 * nn_spacing)
    pad_y_lo = max(0.08 * y_span, 1.0 * nn_spacing)
    pad_y_hi = max(0.08 * y_span, 1.0 * nn_spacing)

    # Reserve dedicated outer margin for zoom_roi inset so it never overlaps tissue spots.
    roi_cfg_pre = panel.get("zoom_roi")
    pre_roi_loc: str | None = None
    if isinstance(roi_cfg_pre, dict) and float(roi_cfg_pre.get("w", 0.0) or 0.0) > 0 and float(roi_cfg_pre.get("h", 0.0) or 0.0) > 0:
        req_pre = str(roi_cfg_pre.get("loc") or "upper right").strip().lower()
        pre_roi_loc = req_pre if req_pre in _CORNER_OPTIONS else "upper right"
        if "right" in pre_roi_loc:
            pad_x_hi += 0.48 * x_span
        else:
            pad_x_lo += 0.48 * x_span
        if "upper" in pre_roi_loc:
            pad_y_hi += 0.10 * y_span
        else:
            pad_y_lo += 0.10 * y_span

    # Reserve clean bottom/top outer margin for the physical scale bar outside the convex hull.
    raw_sb_pre = panel.get("scale_bar")
    if raw_sb_pre is not False:
        sb_loc_pre = _choose_scale_bar_loc(
            raw_sb_pre.get("loc") if isinstance(raw_sb_pre, dict) else None,
            pre_roi_loc,
        )
        if "lower" in sb_loc_pre:
            pad_y_lo = max(pad_y_lo, 0.20 * y_span, 2.2 * nn_spacing)
        else:
            pad_y_hi = max(pad_y_hi, 0.20 * y_span, 2.2 * nn_spacing)

    x_limits = (x_min - pad_x_lo, x_max + pad_x_hi)
    y_limits = (y_min - pad_y_lo, y_max + pad_y_hi)
    ax.set_xlim(*x_limits)
    ax.set_ylim(*y_limits)
    ax.set_aspect("equal", adjustable="box")
    ax.set_facecolor(bg)

    invert_y = bool(panel.get("invert_y", False))
    if invert_y:
        ax.invert_yaxis()

    spot_shape_name, marker = _resolve_spot_shape(panel.get("spot_shape"), panel.get("platform"))
    if panel.get("spot_size") is not None:
        spot_size = float(panel["spot_size"])
    else:
        spot_size = _estimate_spot_size(
            ax,
            nn_spacing,
            x_limits[1] - x_limits[0],
            y_limits[1] - y_limits[0],
        )

    # Optional tissue outline polygon or automatic ConvexHull soft background.
    has_tissue_outline = False
    raw_outline = panel.get("tissue_outline")
    outline_verts: np.ndarray | None = None
    if raw_outline is not None:
        arr_out = np.asarray(raw_outline, dtype=float)
        if arr_out.ndim == 2 and arr_out.shape[0] >= 3 and arr_out.shape[1] == 2:
            outline_verts = arr_out
    elif bool(panel.get("show_tissue_outline", False)):
        outline_verts = _compute_hull_polygon(xy, pad_dist=max(0.55 * nn_spacing, 0.02 * max(x_span, y_span)))

    hull_fill = _mix_hex(border_col, bg, weight_b=0.72)
    hull_edge = _mix_hex(border_col, ink, weight_b=0.22)
    if outline_verts is not None:
        ax.add_patch(
            Polygon(
                outline_verts,
                closed=True,
                facecolor=hull_fill,
                edgecolor=hull_edge,
                linewidth=0.9,
                linestyle="-",
                alpha=0.88,
                zorder=0.6,
            )
        )
        has_tissue_outline = True

    edge_color = str(panel.get("spot_edgecolor") or _mix_hex(bg, ink, weight_b=0.08))
    edge_lw = float(panel.get("spot_linewidth", 0.25))
    alpha = float(panel.get("spot_alpha", 0.94))

    result: dict[str, Any] = {
        "mode": mode,
        "n_spots": n_spots,
        "spot_shape": spot_shape_name,
        "has_tissue_outline": has_tissue_outline,
    }

    norm = None
    cmap_obj = None
    cluster_color_map: dict[str, str] = {}
    ordered_clusters: list[str] = []

    if mode == "continuous":
        assert vals is not None
        cmap_obj = panel.get("cmap") or "viridis"
        clip_pct = panel.get("clip_percentiles", (2.0, 98.0))
        lo_p, hi_p = float(clip_pct[0]), float(clip_pct[1])
        vmin = float(panel["vmin"]) if panel.get("vmin") is not None else float(np.percentile(vals, lo_p))
        vmax = float(panel["vmax"]) if panel.get("vmax") is not None else float(np.percentile(vals, hi_p))
        if not math.isfinite(vmin) or not math.isfinite(vmax):
            vmin, vmax = float(np.min(vals)), float(np.max(vals))
        if vmax <= vmin:
            eps = max(abs(vmin) * 0.05, 1e-6)
            vmin -= eps
            vmax += eps
        norm = Normalize(vmin=vmin, vmax=vmax, clip=True)

        sc = ax.scatter(
            x,
            y,
            c=vals,
            cmap=cmap_obj,
            norm=norm,
            s=spot_size,
            marker=marker,
            edgecolors=edge_color,
            linewidths=edge_lw,
            alpha=alpha,
            zorder=2.5,
        )

        if bool(panel.get("show_colorbar", True)):
            fig = ax.get_figure()
            if fig is not None:
                cbar = fig.colorbar(sc, ax=ax, fraction=0.042, pad=0.03, shrink=0.84)
                cbar_label = panel.get("colorbar_label") or panel.get("value_label") or "Expression"
                cbar.set_label(_sanitize(cbar_label), fontsize=7.5, color=ink, labelpad=4)
                cbar.ax.tick_params(labelsize=6.8, colors=sec_col, length=2.5, width=0.6)
                cbar.outline.set_edgecolor(border_col)
                cbar.outline.set_linewidth(0.6)

        result["value_range"] = (float(vmin), float(vmax))
    else:
        assert clusters is not None
        raw_order = panel.get("cluster_order")
        unique_set = set(clusters.tolist())
        if raw_order is not None:
            ordered_clusters = [str(c) for c in raw_order if str(c) in unique_set]
            for c in sorted(unique_set):
                if c not in ordered_clusters:
                    ordered_clusters.append(c)
        else:
            ordered_clusters = sorted(unique_set)

        user_map = panel.get("cluster_colors") if isinstance(panel.get("cluster_colors"), dict) else {}
        base_palette = list(colors) if isinstance(colors, (list, tuple)) and len(colors) >= len(ordered_clusters) else list(_CVD_CLUSTER_PALETTE)
        for idx, cname in enumerate(ordered_clusters):
            if cname in user_map:
                cluster_color_map[cname] = str(user_map[cname])
            else:
                cluster_color_map[cname] = str(base_palette[idx % len(base_palette)])

        point_colors = [cluster_color_map[str(c)] for c in clusters]
        ax.scatter(
            x,
            y,
            c=point_colors,
            s=spot_size,
            marker=marker,
            edgecolors=edge_color,
            linewidths=edge_lw,
            alpha=alpha,
            zorder=2.5,
        )

        if bool(panel.get("show_legend", True)):
            handles = [
                Line2D(
                    [0],
                    [0],
                    marker=marker,
                    color="none",
                    label=_sanitize(cname),
                    markerfacecolor=cluster_color_map[cname],
                    markeredgecolor=edge_color,
                    markeredgewidth=0.4,
                    markersize=6.2,
                )
                for cname in ordered_clusters
            ]
            ax.legend(
                handles=handles,
                loc="upper left",
                bbox_to_anchor=(1.02, 1.0),
                frameon=False,
                fontsize=7.0,
                handletextpad=0.45,
                labelspacing=0.45,
                borderaxespad=0.2,
                title=_sanitize(panel.get("legend_title") or "Cluster") if panel.get("legend_title") is not None else None,
                title_fontsize=7.2,
            )

        result["n_clusters"] = int(len(ordered_clusters))

    # Resolve zoom ROI first so scale bar can avoid corner collisions.
    has_zoom_roi = False
    roi_cfg = panel.get("zoom_roi")
    roi_loc: str | None = None
    if isinstance(roi_cfg, dict) and roi_cfg.get("x0") is not None and roi_cfg.get("y0") is not None:
        rx0 = float(roi_cfg["x0"])
        ry0 = float(roi_cfg["y0"])
        rw = float(roi_cfg.get("w", 0.0))
        rh = float(roi_cfg.get("h", 0.0))
        if rw > 0.0 and rh > 0.0:
            req_loc = str(roi_cfg.get("loc") or "upper right").strip().lower()
            roi_loc = req_loc if req_loc in _CORNER_OPTIONS else "upper right"
            bounds = _inset_bounds_for_loc(roi_loc, size=float(roi_cfg.get("size", 0.34)))
            axins = ax.inset_axes(bounds)
            axins.set_facecolor(bg)
            if outline_verts is not None:
                axins.add_patch(
                    Polygon(
                        outline_verts,
                        closed=True,
                        facecolor=hull_fill,
                        edgecolor=hull_edge,
                        linewidth=0.7,
                        alpha=0.88,
                        zorder=0.6,
                    )
                )
            inset_spot_size = float(np.clip(spot_size * 2.1, 14.0, 420.0))
            if mode == "continuous":
                assert vals is not None
                axins.scatter(
                    x,
                    y,
                    c=vals,
                    cmap=cmap_obj,
                    norm=norm,
                    s=inset_spot_size,
                    marker=marker,
                    edgecolors=edge_color,
                    linewidths=edge_lw,
                    alpha=alpha,
                    zorder=2.5,
                )
            else:
                assert clusters is not None
                point_colors_ins = [cluster_color_map[str(c)] for c in clusters]
                axins.scatter(
                    x,
                    y,
                    c=point_colors_ins,
                    s=inset_spot_size,
                    marker=marker,
                    edgecolors=edge_color,
                    linewidths=edge_lw,
                    alpha=alpha,
                    zorder=2.5,
                )
            axins.set_xlim(rx0, rx0 + rw)
            axins.set_ylim(ry0, ry0 + rh)
            axins.set_aspect("equal", adjustable="box")
            if invert_y:
                axins.invert_yaxis()
            axins.set_xticks([])
            axins.set_yticks([])
            for sp in axins.spines.values():
                sp.set_visible(True)
                sp.set_edgecolor(ink)
                sp.set_linewidth(0.95)
            ax.indicate_inset_zoom(axins, edgecolor=ink, linewidth=0.85, alpha=0.8)
            has_zoom_roi = True

    # Physical scale bar.
    has_scale_bar = False
    raw_sb = panel.get("scale_bar")
    if raw_sb is not False:
        sb_cfg = raw_sb if isinstance(raw_sb, dict) else {}
        sb_unit = str(sb_cfg.get("unit") or panel.get("unit") or "\u03bcm")
        if sb_cfg.get("length") is not None:
            sb_len = float(sb_cfg["length"])
        else:
            sb_len = _nice_scale_length(x_limits[1] - x_limits[0], target_fraction=0.2)
        if sb_len > 0.0 and sb_len < (x_limits[1] - x_limits[0]) * 0.9:
            sb_label = str(sb_cfg.get("label") or f"{_format_compact_num(sb_len)} {sb_unit}")
            sb_loc = _choose_scale_bar_loc(sb_cfg.get("loc"), roi_loc)
            _draw_scale_bar(
                ax,
                length=sb_len,
                label=sb_label,
                loc=sb_loc,
                x_limits=x_limits,
                y_limits=y_limits,
                invert_y=invert_y,
                ink=ink,
                bg=bg,
            )
            has_scale_bar = True

    result["has_scale_bar"] = has_scale_bar
    result["has_zoom_roi"] = has_zoom_roi

    # Clean axes chrome.
    ax.set_xticks([])
    ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_edgecolor(border_col)
        sp.set_linewidth(0.75)

    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=9.5, fontweight="bold", color=ink, pad=8)
    if panel.get("xlabel"):
        ax.set_xlabel(_sanitize(panel["xlabel"]), fontsize=7.8, color=sec_col, labelpad=4)
    if panel.get("ylabel"):
        ax.set_ylabel(_sanitize(panel["ylabel"]), fontsize=7.8, color=sec_col, labelpad=4)

    return result
