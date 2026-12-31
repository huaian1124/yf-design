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
