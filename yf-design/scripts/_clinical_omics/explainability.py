# SPDX-License-Identifier: MIT
"""Clinical AI explainability charts: SHAP beeswarm summary and waterfall panels.

Pure NumPy + Matplotlib + `_clinical_omics._shared` implementation with zero new
third-party dependencies.
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from ._shared import (
    _build_diverging_cmap,
    _fmt_signed,
    _format_compact_num,
    _has_cjk,
    _resolve_colors_and_theme,
    _sanitize,
    plt_max_n_locator,
)

_DEFAULT_POS_HEX = "#B83B2A"  # warm terracotta
_DEFAULT_NEG_HEX = "#1F4E79"  # steel blue
_DEFAULT_MID_HEX = "#E8EAED"  # soft neutral midpoint
_DEFAULT_MUTED_HEX = "#88929E"  # neutral slate grey for collapsed/missing values


def _resolve_cmap(cmap_spec: Any, low_hex: str, mid_hex: str, high_hex: str):
    """Resolve a Matplotlib colormap from a name, Colormap object, or CVD-safe default."""
    if cmap_spec is None or (isinstance(cmap_spec, str) and not cmap_spec.strip()):
        return _build_diverging_cmap(low_hex, mid_hex, high_hex)
    if isinstance(cmap_spec, str):
        import matplotlib as mpl

        return mpl.colormaps.get_cmap(cmap_spec.strip())
    return cmap_spec


def _normalize_feature_values(vals: np.ndarray) -> np.ndarray:
    """Normalize a 1D feature-value array to [0, 1] using 5th–95th percentiles.

    Non-finite entries remain NaN so callers can render them in neutral grey.
    """
    arr = np.asarray(vals, dtype=float).ravel()
    out = np.full(arr.shape, np.nan, dtype=float)
    finite_mask = np.isfinite(arr)
    if not np.any(finite_mask):
        return out
    finite_vals = arr[finite_mask]
    vmin = float(np.percentile(finite_vals, 5))
    vmax = float(np.percentile(finite_vals, 95))
    if not (math.isfinite(vmin) and math.isfinite(vmax)) or vmax <= vmin:
        out[finite_mask] = 0.5
    else:
        out[finite_mask] = np.clip((finite_vals - vmin) / (vmax - vmin), 0.0, 1.0)
    return out


def _density_beeswarm_offsets(
    xs: np.ndarray,
    *,
    max_jitter: float = 0.34,
) -> np.ndarray:
    """Compute deterministic density-proportional vertical beeswarm offsets."""
    n = len(xs)
    if n == 0:
        return np.zeros(0, dtype=float)
    if n == 1:
        return np.zeros(1, dtype=float)

    x_min = float(np.min(xs))
    x_max = float(np.max(xs))
    if not (math.isfinite(x_min) and math.isfinite(x_max)) or x_max <= x_min:
        nbins = 1
        bin_idx = np.zeros(n, dtype=int)
    else:
        nbins = max(12, min(40, int(round(math.sqrt(n) * 2.5))))
        edges = np.linspace(x_min, x_max, nbins + 1)
        bin_idx = np.clip(np.digitize(xs, edges, right=False) - 1, 0, nbins - 1)

    counts = np.bincount(bin_idx, minlength=nbins)
    max_count = int(np.max(counts))
    if max_count <= 1:
        return np.zeros(n, dtype=float)

    offsets = np.zeros(n, dtype=float)
    for b in range(nbins):
        members = np.flatnonzero(bin_idx == b)
        m = len(members)
        if m <= 1:
            continue
        # Stable ordering within each bin for deterministic symmetric fanning.
        order = members[np.argsort(xs[members], kind="mergesort")]
        half_span = max_jitter * math.sqrt(m / float(max_count))
        if m == 2:
            offsets[order[0]] = -0.5 * half_span
            offsets[order[1]] = 0.5 * half_span
        else:
            # Center first, then alternate +, - outward so dense regions peak symmetrically.
            slots = np.empty(m, dtype=float)
            slots[0] = 0.0
            for k in range(1, m):
                step = (k + 1) // 2
                sign = 1.0 if (k % 2 == 1) else -1.0
                slots[k] = sign * step
            max_slot = float(np.max(np.abs(slots)))
            if max_slot > 0.0:
                slots = slots / max_slot * half_span
            offsets[order] = slots
    return offsets


def _parse_beeswarm_input(
    panel: dict[str, Any],
) -> tuple[list[str], np.ndarray, np.ndarray | None]:
    """Parse beeswarm panel inputs into (feature_names, shap_2d, feature_values_2d|None)."""
    raw_items = panel.get("items")
    if isinstance(raw_items, list) and len(raw_items) > 0:
        names: list[str] = []
        shap_cols: list[np.ndarray] = []
        val_cols: list[np.ndarray | None] = []
        any_vals = False
        n_samples = 0
        for idx, item in enumerate(raw_items):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("feature") or f"F{idx + 1}")
            s_arr = np.asarray(item.get("shap"), dtype=float).ravel()
            if n_samples == 0:
                n_samples = len(s_arr)
            elif len(s_arr) != n_samples:
                raise ValueError(
                    f"Feature '{name}' has {len(s_arr)} SHAP values; expected {n_samples}."
                )
            raw_v = item.get("values")
            if raw_v is not None:
                v_arr = np.asarray(raw_v, dtype=float).ravel()
                if len(v_arr) != n_samples:
                    raise ValueError(
                        f"Feature '{name}' has {len(v_arr)} feature values; expected {n_samples}."
                    )
                val_cols.append(v_arr)
                any_vals = True
            else:
                val_cols.append(None)
            names.append(name)
            shap_cols.append(s_arr)
        if not names:
            return [], np.zeros((0, 0), dtype=float), None
        shap_mat = np.column_stack(shap_cols)
        val_mat: np.ndarray | None = None
        if any_vals:
            val_mat = np.column_stack([
                vc if vc is not None else np.full(n_samples, np.nan, dtype=float)
                for vc in val_cols
            ])
        return names, shap_mat, val_mat

    raw_shap = panel.get("shap_values")
    if raw_shap is None:
        return [], np.zeros((0, 0), dtype=float), None
    shap_mat = np.asarray(raw_shap, dtype=float)
    if shap_mat.ndim == 1:
        shap_mat = shap_mat.reshape(-1, 1)
    if shap_mat.ndim != 2:
        raise ValueError(f"shap_values must be 2D, got shape {shap_mat.shape}.")

    n_samples, n_features = shap_mat.shape
    raw_features = panel.get("features")
    if raw_features is not None:
        names = [str(f) for f in raw_features]
        if len(names) != n_features:
            raise ValueError(
                f"Expected {n_features} feature names, got {len(names)}."
            )
    else:
        names = [f"Feature {i + 1}" for i in range(n_features)]

    raw_fvals = panel.get("feature_values")
    val_mat = None
    if raw_fvals is not None:
        val_mat = np.asarray(raw_fvals, dtype=float)
        if val_mat.ndim == 1:
            val_mat = val_mat.reshape(-1, 1)
        if val_mat.shape != (n_samples, n_features):
            raise ValueError(
                f"feature_values shape {val_mat.shape} does not match shap_values shape {shap_mat.shape}."
            )
    return names, shap_mat, val_mat


def _format_feature_value(val: Any) -> str:
    """Format an optional feature value cleanly for waterfall y-axis labels."""
    if val is None:
        return ""
    if isinstance(val, (int, float, np.integer, np.floating)):
        fv = float(val)
        if not math.isfinite(fv):
            return "N/A"
        return _format_compact_num(fv).replace("-", "\u2212")
    return str(val).strip()


def _parse_waterfall_input(panel: dict[str, Any]) -> tuple[float, list[dict[str, Any]]]:
    """Parse waterfall panel inputs into (base_value, [{name, shap, value}, ...])."""
    raw_base = panel.get("base_value")
    base_value = float(raw_base) if raw_base is not None else 0.0
    if not math.isfinite(base_value):
        raise ValueError(f"base_value must be finite, got {raw_base!r}.")

    raw_features = panel.get("features")
    raw_shap = panel.get("shap_values")
    raw_fvals = panel.get("feature_values")

    entries: list[dict[str, Any]] = []
    if isinstance(raw_features, list) and len(raw_features) > 0 and isinstance(raw_features[0], dict):
        for idx, item in enumerate(raw_features):
            name = str(item.get("name") or item.get("feature") or f"F{idx + 1}")
            shap_val = float(item["shap"])
            if not math.isfinite(shap_val):
                continue
            entries.append({
                "name": name,
                "shap": shap_val,
                "value": item.get("value"),
            })
        return base_value, entries

    if raw_shap is None:
        return base_value, entries

    shap_arr = np.asarray(raw_shap, dtype=float).ravel()
    n = len(shap_arr)
    if raw_features is not None:
        names = [str(f) for f in raw_features]
        if len(names) != n:
            raise ValueError(f"Expected {n} feature names, got {len(names)}.")
    else:
        names = [f"Feature {i + 1}" for i in range(n)]

    vals_list: list[Any]
    if raw_fvals is not None:
        fv_arr = list(raw_fvals)
        if len(fv_arr) != n:
            raise ValueError(f"Expected {n} feature values, got {len(fv_arr)}.")
        vals_list = fv_arr
    else:
        vals_list = [None] * n

    for idx in range(n):
        sv = float(shap_arr[idx])
        if not math.isfinite(sv):
            continue
        entries.append({
            "name": names[idx],
            "shap": sv,
            "value": vals_list[idx],
        })
    return base_value, entries


def _set_inrange_xticks(ax, nbins: int = 6) -> None:
    """Apply clean MaxNLocator x-ticks filtered strictly within current x-limits."""
    x_lo, x_hi = ax.get_xlim()
    if not (math.isfinite(x_lo) and math.isfinite(x_hi)) or x_hi <= x_lo:
        return
    locator = plt_max_n_locator(nbins)
    raw_ticks = locator.tick_values(x_lo, x_hi)
    eps = 1e-9 * max(x_hi - x_lo, 1.0)
    ticks = [float(t) for t in raw_ticks if (x_lo - eps) <= float(t) <= (x_hi + eps)]
    if ticks:
        ax.set_xticks(ticks)


def draw_shap_beeswarm_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a publication-grade SHAP beeswarm summary plot on `ax`.

    Features are sorted descending by ``mean(|SHAP|)``. When the number of
    features exceeds ``max_display``, the tail features are collapsed into a
    single ``"Sum of N other features"`` row at the bottom. Points are laid out
    with deterministic density-proportional vertical jitter and colored by
    per-feature 5th–95th percentile normalization.
    """
    _, resolved_theme = _resolve_colors_and_theme(colors, theme)
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border_col = resolved_theme["semantic"]["border_subtle"]

    title = str(panel.get("title") or "")
    names, shap_mat, val_mat = _parse_beeswarm_input(panel)
    n_samples, n_features = shap_mat.shape if shap_mat.ndim == 2 else (0, 0)

    is_cjk = _has_cjk(title) or any(_has_cjk(nm) for nm in names)
    default_xlabel = "SHAP 值（对模型输出的影响）" if is_cjk else "SHAP value (impact on model output)"
    xlabel = str(panel.get("xlabel") or default_xlabel)
    max_display = int(panel.get("max_display", 12))
    if max_display < 1:
        max_display = 1

    if n_features == 0 or n_samples == 0:
        ax.text(
            0.5,
            0.5,
            _sanitize("无可用 SHAP 数据" if is_cjk else "No SHAP data available"),
            ha="center",
            va="center",
            transform=ax.transAxes,
            color=sec,
            fontsize=9.0,
        )
        ax.set_xticks([])
        ax.set_yticks([])
        if title:
            ax.set_title(_sanitize(title), fontsize=10.5, fontweight="bold", color=ink, pad=10)
        return {
            "ordered_features": [],
            "mean_abs_shap": {},
            "n_samples": int(n_samples),
            "n_features": int(n_features),
        }

    # Compute mean(|SHAP|) per feature and sort descending.
    raw_means = np.zeros(n_features, dtype=float)
    for j in range(n_features):
        col = shap_mat[:, j]
        finite = col[np.isfinite(col)]
        raw_means[j] = float(np.mean(np.abs(finite))) if finite.size > 0 else 0.0

    sort_idx = np.argsort(-raw_means, kind="mergesort")

    # Collapse tail into "Sum of N other features" when exceeding max_display.
    display_rows: list[dict[str, Any]] = []
    if n_features > max_display:
        keep_count = max(0, max_display - 1)
        kept_indices = sort_idx[:keep_count]
        tail_indices = sort_idx[keep_count:]
        for j in kept_indices:
            display_rows.append({
                "name": names[j],
                "shap": shap_mat[:, j],
                "values": val_mat[:, j] if val_mat is not None else None,
                "mean_abs": float(raw_means[j]),
                "is_other": False,
            })
        tail_sum = np.nansum(shap_mat[:, tail_indices], axis=1)
        tail_finite = tail_sum[np.isfinite(tail_sum)]
        tail_mean_abs = float(np.mean(np.abs(tail_finite))) if tail_finite.size > 0 else 0.0
        n_other = len(tail_indices)
        display_rows.append({
            "name": f"Sum of {n_other} other features",
            "shap": tail_sum,
            "values": None,
            "mean_abs": tail_mean_abs,
            "is_other": True,
        })
    else:
        for j in sort_idx:
            display_rows.append({
                "name": names[j],
                "shap": shap_mat[:, j],
                "values": val_mat[:, j] if val_mat is not None else None,
                "mean_abs": float(raw_means[j]),
                "is_other": False,
            })

    cmap = _resolve_cmap(
        panel.get("cmap"),
        _DEFAULT_NEG_HEX,
        _DEFAULT_MID_HEX,
        _DEFAULT_POS_HEX,
    )

    n_rows = len(display_rows)
    point_size = float(np.clip(260.0 / math.sqrt(max(n_samples, 1)), 10.0, 38.0))
    all_finite_x: list[float] = []

    ax.axvline(0.0, color=sec, linestyle="--", linewidth=0.9, alpha=0.85, zorder=1)

    for row_idx, row in enumerate(display_rows):
        # Top row has highest y index so largest mean(|SHAP|) sits at the top.
        y_base = float(n_rows - 1 - row_idx)
        ax.axhline(y_base, color=border_col, linestyle="-", linewidth=0.55, alpha=0.45, zorder=0)

        sx = np.asarray(row["shap"], dtype=float).ravel()
        finite_mask = np.isfinite(sx)
        if not np.any(finite_mask):
            continue
        xs = sx[finite_mask]
        all_finite_x.extend(xs.tolist())
        ys = y_base + _density_beeswarm_offsets(xs, max_jitter=0.34)

        fvals = row["values"]
        if row["is_other"] or fvals is None:
            point_color = _DEFAULT_MUTED_HEX if row["is_other"] else _DEFAULT_NEG_HEX
            ax.scatter(
                xs,
                ys,
                s=point_size,
                c=point_color,
                alpha=0.72,
                edgecolors="white",
                linewidths=0.25,
                zorder=3,
            )
        else:
            norm_vals = _normalize_feature_values(np.asarray(fvals, dtype=float)[finite_mask])
            valid_c = np.isfinite(norm_vals)
            if np.any(~valid_c):
                ax.scatter(
                    xs[~valid_c],
                    ys[~valid_c],
                    s=point_size,
                    c=_DEFAULT_MUTED_HEX,
                    alpha=0.65,
                    edgecolors="white",
                    linewidths=0.25,
                    zorder=2,
                )
            if np.any(valid_c):
                ax.scatter(
                    xs[valid_c],
                    ys[valid_c],
                    s=point_size,
                    c=norm_vals[valid_c],
                    cmap=cmap,
                    vmin=0.0,
                    vmax=1.0,
                    alpha=0.84,
                    edgecolors="white",
                    linewidths=0.22,
                    zorder=3,
                )

    # Configure axes limits and labels.
    if all_finite_x:
        x_lo = float(min(all_finite_x))
        x_hi = float(max(all_finite_x))
        x_lo = min(x_lo, 0.0)
        x_hi = max(x_hi, 0.0)
        span = max(x_hi - x_lo, 1e-3)
        ax.set_xlim(x_lo - 0.08 * span, x_hi + 0.08 * span)
    else:
        ax.set_xlim(-1.0, 1.0)

    ax.set_ylim(-0.6, n_rows - 0.4)
    ax.set_yticks([float(n_rows - 1 - i) for i in range(n_rows)])
    ax.set_yticklabels(
        [_sanitize(row["name"]) for row in display_rows],
        fontsize=8.2,
        color=ink,
    )
    _set_inrange_xticks(ax, nbins=6)
    ax.tick_params(axis="x", labelsize=8.0, colors=sec)
    ax.tick_params(axis="y", length=0, pad=5)
    ax.set_xlabel(_sanitize(xlabel), fontsize=8.8, color=ink, labelpad=6)

    if title:
        ax.set_title(_sanitize(title), fontsize=10.2, fontweight="bold", color=ink, pad=10, loc="left")

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(border_col)
    ax.spines["bottom"].set_linewidth(0.85)
    ax.grid(axis="x", linestyle=":", linewidth=0.6, color=border_col, alpha=0.5, zorder=0)

    # Clean right colorbar anchored to the panel axes.
    import matplotlib as mpl

    sm = mpl.cm.ScalarMappable(cmap=cmap, norm=mpl.colors.Normalize(vmin=0.0, vmax=1.0))
    sm.set_array([])
    cbar = ax.figure.colorbar(sm, ax=ax, fraction=0.032, pad=0.035, aspect=26)
    cbar.set_ticks([0.0, 1.0])
    cbar.set_ticklabels(
        [_sanitize("低" if is_cjk else "Low"), _sanitize("高" if is_cjk else "High")]
    )
    cbar.ax.tick_params(labelsize=7.5, colors=sec, length=0, pad=3)
    cbar.outline.set_linewidth(0.0)
    cbar.set_label(
        _sanitize("特征值" if is_cjk else "Feature value"),
        fontsize=8.0,
        color=sec,
        labelpad=-4,
    )

    ordered_features = [row["name"] for row in display_rows]
    mean_abs_map = {row["name"]: float(row["mean_abs"]) for row in display_rows}
    return {
        "ordered_features": ordered_features,
        "mean_abs_shap": mean_abs_map,
        "n_samples": int(n_samples),
        "n_features": int(n_features),
    }


def draw_shap_waterfall_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Render a publication-grade SHAP waterfall explanation plot on `ax`.

    Features are sorted descending by ``|SHAP|``. Tail features beyond
    ``max_display`` are collapsed into ``"Sum of N other features"`` while
    preserving exact additivity: ``base_value + sum(shap) == final_value``.
    """
    _, resolved_theme = _resolve_colors_and_theme(colors, theme)
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border_col = resolved_theme["semantic"]["border_subtle"]

    title = str(panel.get("title") or "")
    base_value, entries = _parse_waterfall_input(panel)
    is_cjk = _has_cjk(title) or any(_has_cjk(e["name"]) for e in entries)
    default_xlabel = "模型输出 f(x)" if is_cjk else "Model output f(x)"
    xlabel = str(panel.get("xlabel") or default_xlabel)
    max_display = int(panel.get("max_display", 10))
    if max_display < 1:
        max_display = 1

    if not entries:
        ax.text(
            0.5,
            0.5,
            _sanitize("无可用 SHAP 特征贡献" if is_cjk else "No SHAP contributions available"),
            ha="center",
            va="center",
            transform=ax.transAxes,
            color=sec,
            fontsize=9.0,
        )
        ax.set_xticks([])
        ax.set_yticks([])
        if title:
            ax.set_title(_sanitize(title), fontsize=10.2, fontweight="bold", color=ink, pad=10, loc="left")
        return {
            "base_value": float(base_value),
            "final_value": float(base_value),
            "sum_delta": 0.0,
            "top_features": [],
        }

    # Exact total delta and final prediction preserved across collapsing.
    sum_delta = float(math.fsum(e["shap"] for e in entries))
    final_value = float(base_value + sum_delta)

    sorted_entries = sorted(entries, key=lambda e: (-abs(e["shap"]), e["name"]))

    display_top_down: list[dict[str, Any]] = []
    if len(sorted_entries) > max_display:
        keep_count = max(0, max_display - 1)
        kept = sorted_entries[:keep_count]
        tail = sorted_entries[keep_count:]
        display_top_down.extend(kept)
        tail_sum = float(math.fsum(e["shap"] for e in tail))
        display_top_down.append({
            "name": f"Sum of {len(tail)} other features",
            "shap": tail_sum,
            "value": None,
            "is_other": True,
        })
    else:
        display_top_down.extend(sorted_entries)

    # Bottom-to-top accumulation so the largest |SHAP| feature lands at the top.
    bottom_up = list(reversed(display_top_down))
    n_rows = len(bottom_up)

    # First pass: compute exact cumulative step endpoints for clean x-limits.
    steps: list[tuple[float, float, float, dict[str, Any]]] = []
    cur = base_value
    all_x: list[float] = [base_value, final_value]
    for row in bottom_up:
        delta = float(row["shap"])
        nxt = cur + delta
        steps.append((cur, nxt, delta, row))
        all_x.append(nxt)
        cur = nxt

    x_lo = float(min(all_x))
    x_hi = float(max(all_x))
    raw_span = x_hi - x_lo
    span = max(raw_span, 0.2)
    xlim_lo = x_lo - 0.24 * span
    xlim_hi = x_hi + 0.24 * span
    label_gap = 0.022 * span
    bar_height = 0.60

    ax.set_xlim(xlim_lo, xlim_hi)
    ax.set_ylim(-1.10, n_rows - 0.02 + 0.35)

    for i, (start_x, end_x, delta, row) in enumerate(steps):
        y = float(i)
        is_pos = delta >= 0.0
        color = _DEFAULT_POS_HEX if is_pos else _DEFAULT_NEG_HEX
        left = min(start_x, end_x)
        width = abs(delta)

        ax.barh(
            y,
            width=max(width, 1e-6 * span),
            left=left,
            height=bar_height,
            color=color,
            edgecolor="white",
            linewidth=0.5,
            zorder=3,
        )

        # Dotted vertical connector from this bar's endpoint to the next bar's start.
        if i < n_rows - 1:
            ax.plot(
                [end_x, end_x],
                [y + bar_height * 0.5, y + 1.0 - bar_height * 0.5],
                color=sec,
                linestyle=":",
                linewidth=0.95,
                alpha=0.85,
                zorder=2,
            )

        # Signed delta label placed just outside the leading edge to avoid overflow.
        delta_txt = _fmt_signed(delta, decimals=2)
        if is_pos:
            ax.text(
                end_x + label_gap,
                y,
                delta_txt,
                ha="left",
                va="center",
                fontsize=7.8,
                fontweight="bold",
                color=color,
                zorder=4,
            )
        else:
            ax.text(
                end_x - label_gap,
                y,
                delta_txt,
                ha="right",
                va="center",
                fontsize=7.8,
                fontweight="bold",
                color=color,
                zorder=4,
            )

    # E[f(x)] baseline guide & callout placed strictly below bottom bar.
    base_str = _format_compact_num(base_value).replace("-", "\u2212")
    final_str = _format_compact_num(final_value).replace("-", "\u2212")

    ax.plot(
        [base_value, base_value],
        [-0.58, -bar_height * 0.5],
        color=sec,
        linestyle="--",
        linewidth=0.95,
        alpha=0.9,
        zorder=2,
    )
    ax.text(
        base_value,
        -0.66,
        f"E[f(x)] = {base_str}",
        ha="center",
        va="top",
        fontsize=8.0,
        color=sec,
        bbox={"boxstyle": "round,pad=0.18", "facecolor": "white", "edgecolor": border_col, "linewidth": 0.6},
        zorder=5,
    )

    # f(x) final prediction guide & callout placed strictly above top bar.
    top_y = float(n_rows - 1)
    ax.plot(
        [final_value, final_value],
        [top_y + bar_height * 0.5, top_y + 0.58],
        color=ink,
        linestyle="--",
        linewidth=1.0,
        alpha=0.9,
        zorder=2,
    )
    ax.text(
        final_value,
        top_y + 0.62,
        f"f(x) = {final_str}",
        ha="center",
        va="bottom",
        fontsize=8.2,
        fontweight="bold",
        color=ink,
        bbox={"boxstyle": "round,pad=0.18", "facecolor": "white", "edgecolor": ink, "linewidth": 0.7},
        zorder=5,
    )

    # Y-axis labels with optional feature values.
    ylabels: list[str] = []
    for row in bottom_up:
        val_txt = _format_feature_value(row.get("value"))
        if val_txt and not row.get("is_other"):
            ylabels.append(_sanitize(f"{row['name']} = {val_txt}"))
        else:
            ylabels.append(_sanitize(row["name"]))

    ax.set_yticks([float(i) for i in range(n_rows)])
    ax.set_yticklabels(ylabels, fontsize=8.1, color=ink)
    _set_inrange_xticks(ax, nbins=6)
    ax.tick_params(axis="x", labelsize=8.0, colors=sec)
    ax.tick_params(axis="y", length=0, pad=5)
    ax.set_xlabel(_sanitize(xlabel), fontsize=8.8, color=ink, labelpad=6)

    if title:
        ax.set_title(_sanitize(title), fontsize=10.2, fontweight="bold", color=ink, pad=12, loc="left")

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_visible(False)
    ax.spines["bottom"].set_color(border_col)
    ax.spines["bottom"].set_linewidth(0.85)
    ax.grid(axis="x", linestyle=":", linewidth=0.6, color=border_col, alpha=0.5, zorder=0)

    return {
        "base_value": float(base_value),
        "final_value": float(final_value),
        "sum_delta": float(sum_delta),
        "top_features": [
            {
                "name": row["name"],
                "shap": float(row["shap"]),
                "value": row.get("value"),
            }
            for row in display_top_down
        ],
    }
