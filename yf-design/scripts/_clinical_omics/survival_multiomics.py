"""临床生存分析与多组学基础图（Kaplan-Meier / Clustermap / PCA 椭圆 / Bland-Altman / Sankey / UpSet）。"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import dendrogram, fcluster, linkage
from scipy import stats as sp_stats

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import figure_advanced
import palette
import stats_engine
from ._shared import (
    _sanitize,
    _has_cjk,
    _fmt_signed,
    _format_p_mathtext,
    _build_diverging_cmap,
    _format_compact_num,
    _mix_hex,
    _char_display_units,
    _resolve_colors_and_theme,
    plt_max_n_locator,
)

def _draw_kaplan_meier(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 NEJM / Lancet 级 Kaplan-Meier 生存曲线与底部严格对齐的 Number at Risk 表（单 ax 内嵌）。"""
    groups = panel.get("groups") or panel.get("series") or []
    if not groups:
        raise ValueError("kaplan_meier 图表需要非空的 groups 列表（每组含 label/name、times、events）")

    show_ci = bool(panel.get("show_ci", True))
    show_censored = bool(panel.get("show_censored", True))
    show_risk_table = bool(panel.get("show_risk_table", True))
    show_median = bool(panel.get("show_median", True))
    ci_level = float(panel.get("ci", 0.95))
    xlabel = str(panel.get("xlabel", "Time (Months)"))
    ylabel = str(panel.get("ylabel", "Survival Probability"))
    title = str(panel.get("title", ""))

    # 预先获取全局最大时间以生成所有组共享的整齐在险时间刻度
    raw_max_t = 0.0
    for g in groups:
        t_clean, _ = stats_engine._clean_survival_arrays(g.get("times"), g.get("events"))
        raw_max_t = max(raw_max_t, float(np.max(t_clean)))

    if panel.get("at_risk_times") is not None:
        at_risk_times = [float(v) for v in panel["at_risk_times"]]
    else:
        at_risk_times = stats_engine._nice_survival_ticks(raw_max_t, target_count=6)

    km_results: list[tuple[str, str, dict[str, Any]]] = []
    for idx, g in enumerate(groups):
        lbl = str(g.get("label") or g.get("name") or f"Group {idx + 1}")
        col = str(g.get("color") or colors[idx % len(colors)])
        km = stats_engine.compute_kaplan_meier(
            g.get("times"),
            g.get("events"),
            ci=ci_level,
            at_risk_times=at_risk_times,
        )
        km_results.append((lbl, col, km))

    logrank = stats_engine.compute_logrank_test(groups) if len(groups) >= 2 else None

    # 检测右上角顶组 CI 上界是否过高，决定图例放置策略（外置顶栏彻底杜绝遮挡 CI 带）
    n_groups = len(km_results)
    max_ur_ci = 0.0
    ur_x_cut = raw_max_t * 0.55
    for _, _, km in km_results:
        tl = km["timeline"]
        hi_arr = km["ci_high"] if show_ci else km["survival"]
        for t_v, h_v in zip(tl, hi_arr):
            if float(t_v) >= ur_x_cut:
                max_ur_ci = max(max_ur_ci, float(h_v))
    explicit_leg_loc = panel.get("legend_loc")
    use_top_ext_legend = (explicit_leg_loc is None) and (max_ur_ci > 0.72 or n_groups > 3)

    # 关闭外层占位轴边框，在单个 ax 内使用 inset_axes 精确划分主曲线区与在险人数区
    ax.axis("off")
    km_top = 0.87 if use_top_ext_legend else 0.95
    if show_risk_table:
        risk_h = min(0.24, max(0.15, 0.048 * (n_groups + 1)))
        km_bottom = risk_h + 0.135
        km_h = max(0.45, km_top - km_bottom)
        left_pad = 0.19
        width_box = 0.79
        ax_km = ax.inset_axes([left_pad, km_bottom, width_box, km_h])
        ax_risk = ax.inset_axes([left_pad, 0.02, width_box, risk_h])
    else:
        ax_km = ax.inset_axes([0.11, 0.13, 0.87, km_top - 0.13])
        ax_risk = None

    sec = theme["semantic"]["text_secondary"]
    ink = theme["ink"]
    bg = theme["bg"]

    ax_km.set_facecolor(bg)
    ax_km.spines["top"].set_visible(False)
    ax_km.spines["right"].set_visible(False)
    ax_km.set_axisbelow(True)
    ax_km.grid(True, axis="y", linestyle="--", linewidth=0.55, alpha=0.22)

    if show_median:
        ax_km.axhline(0.5, color=sec, linestyle=":", linewidth=0.9, alpha=0.65, zorder=1)

    median_xs: list[float] = []
    for lbl, col, km in km_results:
        tl = km["timeline"]
        sv = km["survival"]
        ax_km.step(tl, sv, where="post", color=col, linewidth=2.0, label=_sanitize(lbl), zorder=4)
        if show_ci:
            ax_km.fill_between(
                tl,
                km["ci_low"],
                km["ci_high"],
                step="post",
                color=col,
                alpha=0.14,
                linewidth=0.0,
                zorder=2,
            )
        if show_censored and km["censored_times"]:
            ax_km.scatter(
                km["censored_times"],
                km["censored_survival"],
                marker="|",
                s=36,
                linewidths=1.3,
                color=col,
                zorder=5,
            )
        if show_median and km["median_survival"] is not None:
            mt = float(km["median_survival"])
            median_xs.append(mt)
            ax_km.plot([mt, mt], [0.0, 0.5], color=col, linestyle=":", linewidth=0.85, alpha=0.55, zorder=2)

    x_hi = max(max(at_risk_times), raw_max_t, 1e-6) * 1.03
    x_lo = -x_hi * 0.045
    y_lo, y_hi = -0.02, 1.07
    ax_km.set_xlim(x_lo, x_hi)
    ax_km.set_ylim(y_lo, y_hi)
    ax_km.set_xticks(at_risk_times)
    ax_km.set_xticklabels([_format_compact_num(t) for t in at_risk_times], fontsize=8.4)
    ax_km.set_yticks([0.0, 0.25, 0.5, 0.75, 1.0])
    ax_km.set_yticklabels(["0.00", "0.25", "0.50", "0.75", "1.00"], fontsize=8.4)
    ax_km.set_xlabel(_sanitize(xlabel), fontsize=9.0, labelpad=4)
    ax_km.set_ylabel(_sanitize(ylabel), fontsize=9.0, labelpad=5)

    # 图例布局：右上 CI 较高时外置居中水平排布，彻底零遮挡；否则收紧内嵌图例间距
    leg_in_rect: tuple[float, float, float, float] | None = None
    if explicit_leg_loc is not None:
        leg_loc = str(explicit_leg_loc)
        ax_km.legend(
            loc=leg_loc,
            frameon=False,
            fontsize=7.8,
            handlelength=1.4,
            labelspacing=0.22,
            borderpad=0.3,
        )
        if "upper" in leg_loc and "right" in leg_loc:
            leg_in_rect = (0.58, 0.70, 0.99, 0.99)
        elif "lower" in leg_loc and "left" in leg_loc:
            leg_in_rect = (0.01, 0.01, 0.42, 0.30)
    elif use_top_ext_legend:
        ax_km.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 1.02),
            ncol=min(3, n_groups),
            frameon=False,
            fontsize=7.8,
            handlelength=1.4,
            handletextpad=0.35,
            columnspacing=0.9,
            borderpad=0.2,
        )
    else:
        ax_km.legend(
            loc="upper right",
            frameon=False,
            fontsize=7.8,
            handlelength=1.4,
            labelspacing=0.22,
            borderpad=0.3,
        )
        leg_in_rect = (0.58, 0.72, 0.99, 0.99)

    if logrank is not None:
        p_txt = _format_p_mathtext(logrank["p_value"])
        lr_badge = f"Log-rank $\\chi^2 = {logrank['chi2']:.2f}$\n{p_txt}"
        x_span = max(x_hi - x_lo, 1e-6)
        y_span = y_hi - y_lo
        med_norms = [(mx - x_lo) / x_span for mx in median_xs]
        my_top = (0.5 - y_lo) / y_span
        my_bot = (0.0 - y_lo) / y_span

        # 采样所有曲线与 CI 带（归一化至 axes 坐标系）以计算确定性碰撞代价
        curve_samples: list[tuple[float, float, float, float]] = []
        for _, _, km in km_results:
            tl = km["timeline"]
            sv = km["survival"]
            clo = km["ci_low"] if show_ci else sv
            chi = km["ci_high"] if show_ci else sv
            for i_pt in range(len(tl)):
                px0 = (float(tl[i_pt]) - x_lo) / x_span
                py = (float(sv[i_pt]) - y_lo) / y_span
                plo = (float(clo[i_pt]) - y_lo) / y_span
                phi = (float(chi[i_pt]) - y_lo) / y_span
                curve_samples.append((px0, py, plo, phi))
                if i_pt + 1 < len(tl):
                    px1 = (float(tl[i_pt + 1]) - x_lo) / x_span
                    curve_samples.append(((px0 + px1) * 0.5, py, plo, phi))

        # 紧凑两行框的候选放置区域（左下紧凑 / 右上空闲或图例下方 / 右下 / 中下）
        candidates: list[tuple[float, float, str, str, tuple[float, float, float, float], float]] = [
            (0.025, 0.04, "left", "bottom", (0.02, 0.03, 0.30, 0.18), 0.0),
            (
                0.975,
                0.96 if leg_in_rect is None else 0.66,
                "right",
                "top",
                (0.69, 0.81, 0.98, 0.97) if leg_in_rect is None else (0.69, 0.51, 0.98, 0.67),
                0.15,
            ),
            (0.975, 0.04, "right", "bottom", (0.69, 0.03, 0.98, 0.18), 0.25),
            (0.50, 0.04, "center", "bottom", (0.36, 0.03, 0.64, 0.18), 0.35),
        ]

        best_cand = candidates[0]
        best_cost = float("inf")
        for cand in candidates:
            _, _, _, _, (rx0, ry0, rx1, ry1), tie_pen = cand
            cost = tie_pen
            # 1) 严禁撞击中位生存垂线
            if ry0 <= my_top + 0.02 and ry1 >= my_bot - 0.01:
                for mn in med_norms:
                    if rx0 - 0.025 <= mn <= rx1 + 0.025:
                        cost += 55.0
            # 2) 避让内置图例
            if leg_in_rect is not None:
                lx0, ly0, lx1, ly1 = leg_in_rect
                if rx0 < lx1 and rx1 > lx0 and ry0 < ly1 and ry1 > ly0:
                    cost += 100.0
            # 3) 避让曲线轨迹与 95% CI 阴影带
            for px, py, plo, phi in curve_samples:
                if rx0 - 0.015 <= px <= rx1 + 0.015:
                    if ry0 - 0.02 <= py <= ry1 + 0.02:
                        cost += 12.0
                    elif plo <= ry1 + 0.01 and phi >= ry0 - 0.01:
                        cost += 3.0
            if cost < best_cost:
                best_cost = cost
                best_cand = cand

        bx, by, ha_b, va_b, _, _ = best_cand
        ax_km.text(
            bx,
            by,
            lr_badge,
            transform=ax_km.transAxes,
            ha=ha_b,
            va=va_b,
            fontsize=7.6,
            linespacing=1.18,
            color=ink,
            bbox={"boxstyle": "round,pad=0.20", "fc": bg, "ec": theme["semantic"]["border_subtle"], "lw": 0.60, "alpha": 0.92},
            zorder=6,
        )

    if ax_risk is not None:
        is_zh_km = any(_has_cjk(s) for s in [title, xlabel, ylabel] + [lb for lb, _, _ in km_results])
        risk_title = str(panel.get("risk_table_title") or ("风险人数" if is_zh_km else "Number at risk"))
        ax_risk.set_facecolor(bg)
        ax_risk.set_xlim(x_lo, x_hi)
        ax_risk.set_ylim(-0.45, n_groups + 0.65)
        ax_risk.axis("off")
        # 顶部细灰分隔线与表头
        ax_risk.plot(
            [0.0, 1.0],
            [n_groups + 0.30, n_groups + 0.30],
            transform=ax_risk.get_yaxis_transform(),
            color=theme["semantic"]["border_subtle"],
            linewidth=0.8,
            clip_on=False,
        )
        ax_risk.text(
            -0.04,
            n_groups + 0.42,
            _sanitize(risk_title),
            transform=ax_risk.get_yaxis_transform(),
            ha="right",
            va="bottom",
            fontsize=7.9,
            fontweight="bold",
            color=ink,
            clip_on=False,
        )
        for idx, (lbl, col, km) in enumerate(km_results):
            y_row = float(n_groups - 1 - idx)
            short_lbl = lbl if len(lbl) <= 14 else (lbl[:13] + "…")
            ax_risk.text(
                -0.04,
                y_row,
                _sanitize(short_lbl),
                transform=ax_risk.get_yaxis_transform(),
                ha="right",
                va="center",
                fontsize=7.9,
                fontweight="bold",
                color=col,
                clip_on=False,
            )
            for rt, cnt in zip(at_risk_times, km["at_risk"]):
                ax_risk.text(
                    rt,
                    y_row,
                    str(cnt),
                    ha="center",
                    va="center",
                    fontsize=8.0,
                    color=ink,
                )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=10 if use_top_ext_legend else 8, loc="left")

    group_meta = [
        {
            "name": lbl,
            "n_total": km["n_total"],
            "n_events": km["n_events"],
            "n_censored": km["n_censored"],
            "median_survival": km["median_survival"],
            "median_ci": km["median_ci"],
            "at_risk": km["at_risk"],
        }
        for lbl, _, km in km_results
    ]
    return {
        "stats": {
            "logrank": logrank,
            "groups": group_meta,
            "at_risk_times": at_risk_times,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _resolve_split_blocks(
    split_spec: Any,
    order: list[int],
    linkage_mat: Any,
    n_items: int,
) -> tuple[list[int], list[list[int]], list[str] | None]:
    """将 row_split / col_split（int 或 list[str]）解析为连续分块索引与分块标签。"""
    if split_spec is None or split_spec is False or split_spec == 0 or split_spec == 1:
        return order, [list(range(n_items))], None

    if isinstance(split_spec, (int, np.integer)) and not isinstance(split_spec, bool):
        k = int(split_spec)
        if k < 2 or k >= n_items or linkage_mat is None:
            return order, [list(range(n_items))], None
        raw_clusters = fcluster(linkage_mat, t=k, criterion="maxclust")
        labels_ord = [f"Cluster {int(raw_clusters[i])}" for i in order]
        uniq_order: list[str] = []
        for lb in labels_ord:
            if lb not in uniq_order:
                uniq_order.append(lb)
        grouped_order: list[int] = []
        blocks: list[list[int]] = []
        block_labels: list[str] = []
        pos = 0
        for g_lb in uniq_order:
            idxs = [idx for idx, lb in zip(order, labels_ord) if lb == g_lb]
            if idxs:
                grouped_order.extend(idxs)
                blocks.append(list(range(pos, pos + len(idxs))))
                block_labels.append(g_lb)
                pos += len(idxs)
        return grouped_order, blocks, block_labels

    if isinstance(split_spec, (list, tuple, np.ndarray)):
        raw_list = [str(x) for x in split_spec]
        if len(raw_list) != n_items:
            raise ValueError(f"split 列表长度 ({len(raw_list)}) 须与矩阵维度 ({n_items}) 一致")
        labels_ord = [raw_list[i] for i in order]
        uniq_order = []
        for lb in labels_ord:
            if lb not in uniq_order:
                uniq_order.append(lb)
        if len(uniq_order) <= 1:
            return order, [list(range(n_items))], uniq_order
        grouped_order = []
        blocks = []
        block_labels = []
        pos = 0
        for g_lb in uniq_order:
            idxs = [idx for idx, lb in zip(order, labels_ord) if lb == g_lb]
            if idxs:
                grouped_order.extend(idxs)
                blocks.append(list(range(pos, pos + len(idxs))))
                block_labels.append(g_lb)
                pos += len(idxs)
        return grouped_order, blocks, block_labels

    return order, [list(range(n_items))], None


def _draw_clustermap_complex(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制支持多轨道 top_annotations / right_annotations 与 row_split / col_split 的层次聚类热图。"""
    import matplotlib.pyplot as plt
    from matplotlib.cm import ScalarMappable
    from matplotlib.colors import Normalize, to_rgb
    from matplotlib.patches import Patch

    raw_mat = panel.get("matrix")
    if raw_mat is None:
        raise ValueError("clustermap 图表需要 matrix 二维数值矩阵")
    mat = np.asarray(raw_mat, dtype=float)
    if mat.ndim != 2 or mat.shape[0] < 2 or mat.shape[1] < 2:
        raise ValueError(f"clustermap 矩阵至少为 2×2，当前形状 {mat.shape}")
    if not np.all(np.isfinite(mat)):
        col_means = np.nanmean(mat, axis=0)
        col_means = np.where(np.isfinite(col_means), col_means, 0.0)
        nan_r, nan_c = np.where(~np.isfinite(mat))
        mat = mat.copy()
        mat[nan_r, nan_c] = col_means[nan_c]

    n_rows, n_cols = mat.shape
    row_labels = [str(x) for x in (panel.get("row_labels") or [f"R{i + 1}" for i in range(n_rows)])]
    col_labels = [str(x) for x in (panel.get("col_labels") or [f"C{j + 1}" for j in range(n_cols)])]
    if len(row_labels) != n_rows or len(col_labels) != n_cols:
        raise ValueError("row_labels / col_labels 长度须与 matrix 行列数一致")

    row_groups = panel.get("row_groups")
    col_groups = panel.get("col_groups")
    if row_groups is not None and len(row_groups) != n_rows:
        raise ValueError("row_groups 长度须与 matrix 行数一致")
    if col_groups is not None and len(col_groups) != n_cols:
        raise ValueError("col_groups 长度须与 matrix 列数一致")

    top_annots_raw = list(panel.get("top_annotations") or [])
    right_annots_raw = list(panel.get("right_annotations") or [])
    for ann in top_annots_raw:
        if len(ann.get("values") or []) != n_cols:
            raise ValueError(f"top_annotations '{ann.get('name', '')}' 长度须与 matrix 列数 ({n_cols}) 一致")
    for ann in right_annots_raw:
        if len(ann.get("values") or []) != n_rows:
            raise ValueError(f"right_annotations '{ann.get('name', '')}' 长度须与 matrix 行数 ({n_rows}) 一致")

    zscore_raw = panel.get("zscore", "row")
    zscore = None if zscore_raw in (None, "", "none", False) else str(zscore_raw).lower().strip()
    cluster_rows = bool(panel.get("cluster_rows", True))
    cluster_cols = bool(panel.get("cluster_cols", True))
    linkage_method = str(panel.get("linkage_method", "ward")).lower().strip()
    title = str(panel.get("title", ""))
    row_split_spec = panel.get("row_split")
    col_split_spec = panel.get("col_split")

    data = mat.copy()
    if zscore == "row":
        mu = np.mean(data, axis=1, keepdims=True)
        sd = np.std(data, axis=1, keepdims=True)
        sd = np.where(sd > 1e-12, sd, 1.0)
        data = (data - mu) / sd
    elif zscore == "col":
        mu = np.mean(data, axis=0, keepdims=True)
        sd = np.std(data, axis=0, keepdims=True)
        sd = np.where(sd > 1e-12, sd, 1.0)
        data = (data - mu) / sd
    elif zscore is not None:
        raise ValueError(f"不支持的 zscore 模式：{zscore}（可选 row / col / None）")

    z_row = None
    if cluster_rows and n_rows >= 2:
        z_row = linkage(data, method=linkage_method)
        d_row = dendrogram(z_row, no_plot=True)
        row_order = [int(i) for i in d_row["leaves"]]
    else:
        d_row = None
        row_order = list(range(n_rows))

    z_col = None
    if cluster_cols and n_cols >= 2:
        z_col = linkage(data.T, method=linkage_method)
        d_col = dendrogram(z_col, no_plot=True)
        col_order = [int(j) for j in d_col["leaves"]]
    else:
        d_col = None
        col_order = list(range(n_cols))

    row_order, r_blocks, r_block_labels = _resolve_split_blocks(row_split_spec, row_order, z_row, n_rows)
    col_order, c_blocks, c_block_labels = _resolve_split_blocks(col_split_spec, col_order, z_col, n_cols)
    has_r_split = len(r_blocks) > 1
    has_c_split = len(c_blocks) > 1
    show_d_row = d_row is not None and not (has_r_split and isinstance(row_split_spec, (list, tuple, np.ndarray)))
    show_d_col = d_col is not None and not (has_c_split and isinstance(col_split_spec, (list, tuple, np.ndarray)))

    mat_ord = data[np.ix_(row_order, col_order)]
    r_lbls_ord = [row_labels[i] for i in row_order]
    c_lbls_ord = [col_labels[j] for j in col_order]
    r_grps_ord = [str(row_groups[i]) for i in row_order] if row_groups is not None else None
    c_grps_ord = [str(col_groups[j]) for j in col_order] if col_groups is not None else None

    ax.axis("off")
    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    border_col = theme["semantic"]["border_subtle"]

    gap = 0.010
    split_gap_r = 0.018 if has_r_split else 0.0
    split_gap_c = 0.018 if has_c_split else 0.0

    top_track_heights: list[float] = []
    for ann in top_annots_raw:
        t_kind = str(ann.get("type", "categorical")).lower().strip()
        default_h = 0.068 if t_kind == "bar" else 0.030
        top_track_heights.append(float(ann.get("height", default_h)))
    total_top_ann_h = sum(top_track_heights) + len(top_track_heights) * gap

    right_track_widths: list[float] = []
    for ann in right_annots_raw:
        t_kind = str(ann.get("type", "categorical")).lower().strip()
        default_w = 0.066 if t_kind == "bar" else 0.026
        right_track_widths.append(float(ann.get("width", ann.get("height", default_w))))
    total_right_ann_w = sum(right_track_widths) + len(right_track_widths) * gap

    w_rd = 0.11 if show_d_row else 0.0
    w_rb = 0.026 if r_grps_ord is not None else 0.0
    h_cd = 0.11 if show_d_col else 0.0
    h_cb = 0.032 if c_grps_ord is not None else 0.0

    has_cat_top = any(str(a.get("type", "categorical")).lower() == "categorical" for a in top_annots_raw)
    has_cat_right = any(str(a.get("type", "categorical")).lower() == "categorical" for a in right_annots_raw)
    has_cont_ann = any(
        str(a.get("type", "categorical")).lower() == "continuous"
        for a in top_annots_raw + right_annots_raw
    )
    has_annot_leg = (c_grps_ord is not None) or (r_grps_ord is not None) or has_cat_top or has_cat_right or has_cont_ann
    max_rl_len = max((len(lb) for lb in r_lbls_ord), default=5)
    right_lbl_space = min(0.120, max(0.066, 0.016 + max_rl_len * 0.0078))
    right_info_w = 0.175 if has_annot_leg else 0.085
    cbar_w = 0.022

    left_x = 0.025
    hm_x = left_x + w_rd + (gap if w_rd > 0 else 0.0) + w_rb + (gap if w_rb > 0 else 0.0)
    hm_w = max(0.28, 0.985 - hm_x - total_right_ann_w - right_lbl_space - right_info_w)

    bottom_lbl_space = 0.165
    hm_y = bottom_lbl_space
    top_cap = 0.930
    hm_h = max(
        0.30,
        top_cap - hm_y - h_cd - (gap if h_cd > 0 else 0.0) - h_cb - (gap if h_cb > 0 else 0.0) - total_top_ann_h,
    )

    cmap_opt = panel.get("cmap")
    cmap = cmap_opt if cmap_opt else _build_diverging_cmap(theme["accent"], "#F8F9FA", "#B83B2A")
    if zscore is not None:
        v_abs = float(max(np.abs(np.percentile(mat_ord, 2)), np.abs(np.percentile(mat_ord, 98)), 1.0))
        vmin, vmax = -v_abs, v_abs
    else:
        vmin, vmax = float(np.min(mat_ord)), float(np.max(mat_ord))
        if abs(vmax - vmin) < 1e-12:
            vmin, vmax = vmin - 1.0, vmax + 1.0

    avail_c_w = hm_w - split_gap_c * (len(c_blocks) - 1)
    c_block_spans: list[tuple[float, float]] = []
    cur_x = hm_x
    for blk in c_blocks:
        bw = avail_c_w * (len(blk) / n_cols)
        c_block_spans.append((cur_x, bw))
        cur_x += bw + split_gap_c

    avail_r_h = hm_h - split_gap_r * (len(r_blocks) - 1)
    r_block_spans: list[tuple[float, float]] = []
    cur_y_top = hm_y + hm_h
    for blk in r_blocks:
        bh = avail_r_h * (len(blk) / n_rows)
        r_block_spans.append((cur_y_top - bh, bh))
        cur_y_top -= bh + split_gap_r

    row_fs = max(5.8, min(8.4, 110.0 / max(n_rows, 1)))
    col_fs = max(6.0, min(8.4, 92.0 / max(n_cols, 1)))
    show_row_labels_on_hm = total_right_ann_w == 0.0

    im = None
    for ri_b, (r_idxs, (ry0, rh)) in enumerate(zip(r_blocks, r_block_spans)):
        for ci_b, (c_idxs, (cx0, cw)) in enumerate(zip(c_blocks, c_block_spans)):
            sub_mat = mat_ord[np.ix_(r_idxs, c_idxs)]
            ax_b = ax.inset_axes([cx0, ry0, cw, rh])
            im = ax_b.imshow(
                sub_mat, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest"
            )
            for sp in ax_b.spines.values():
                sp.set_visible(True)
                sp.set_color(border_col)
                sp.set_linewidth(0.6)
            ax_b.set_xticks(np.arange(len(c_idxs) + 1) - 0.5, minor=True)
            ax_b.set_yticks(np.arange(len(r_idxs) + 1) - 0.5, minor=True)
            ax_b.grid(which="minor", color=bg, linestyle="-", linewidth=0.65, alpha=0.85)
            ax_b.tick_params(which="minor", length=0)

            if ci_b == len(c_blocks) - 1 and show_row_labels_on_hm:
                ax_b.yaxis.tick_right()
                ax_b.set_yticks(np.arange(len(r_idxs)))
                ax_b.set_yticklabels([_sanitize(r_lbls_ord[k]) for k in r_idxs], fontsize=row_fs, color=ink)
            else:
                ax_b.set_yticks([])

            if ri_b == len(r_blocks) - 1:
                ax_b.set_xticks(np.arange(len(c_idxs)))
                ax_b.set_xticklabels(
                    [_sanitize(c_lbls_ord[k]) for k in c_idxs],
                    fontsize=col_fs,
                    rotation=40,
                    ha="right",
                    color=ink,
                )
            else:
                ax_b.set_xticks([])
            ax_b.tick_params(axis="both", which="major", length=2.0, width=0.55, pad=2.0)

    if show_d_row:
        ax_rd = ax.inset_axes([left_x, hm_y, w_rd, hm_h])
        ax_rd.set_facecolor(bg)
        max_d = max((max(dc) for dc in d_row["dcoord"]), default=1.0)
        for ic, dc in zip(d_row["icoord"], d_row["dcoord"]):
            ax_rd.plot(
                dc, ic, color=sec,
                linewidth=0.9 if not has_r_split else 0.75,
                alpha=1.0 if not has_r_split else 0.55,
                solid_capstyle="round",
            )
        ax_rd.set_ylim(10.0 * n_rows, 0.0)
        ax_rd.set_xlim(max_d * 1.06, 0.0)
        ax_rd.axis("off")

    top_stack_y_for_cd = hm_y + hm_h + gap + (h_cb + gap if c_grps_ord is not None else 0.0) + total_top_ann_h
    if show_d_col:
        ax_cd = ax.inset_axes([hm_x, top_stack_y_for_cd, hm_w, h_cd])
        ax_cd.set_facecolor(bg)
        max_d = max((max(dc) for dc in d_col["dcoord"]), default=1.0)
        for ic, dc in zip(d_col["icoord"], d_col["dcoord"]):
            ax_cd.plot(
                ic, dc, color=sec,
                linewidth=0.9 if not has_c_split else 0.75,
                alpha=1.0 if not has_c_split else 0.55,
                solid_capstyle="round",
            )
        ax_cd.set_xlim(0.0, 10.0 * n_cols)
        ax_cd.set_ylim(0.0, max_d * 1.06)
        ax_cd.axis("off")

    is_zh_cm = any(
        _has_cjk(s)
        for s in [title] + row_labels + col_labels + (r_grps_ord or []) + (c_grps_ord or [])
    )
    legend_blocks: list[tuple[str, list[Any]]] = []
    cont_bars: list[tuple[str, Any, float, float]] = []
    grp_palette = palette.colorblind_safe_series(8, accent_hex=colors[2 % len(colors)])

    def _map_cat_colors(
        vals: list[str], offset: int, explicit_colors: Any = None
    ) -> tuple[dict[str, str], list[Any]]:
        uniq: list[str] = []
        for v in vals:
            if v not in uniq:
                uniq.append(v)
        cmap_local: dict[str, str] = {}
        handles: list[Any] = []
        for i_u, g in enumerate(uniq):
            if isinstance(explicit_colors, dict) and g in explicit_colors:
                c_hex = str(explicit_colors[g])
            elif isinstance(explicit_colors, (list, tuple)) and i_u < len(explicit_colors):
                c_hex = str(explicit_colors[i_u])
            else:
                c_hex = grp_palette[(offset + i_u) % len(grp_palette)]
            cmap_local[g] = c_hex
            handles.append(Patch(facecolor=c_hex, edgecolor="none", label=_sanitize(g)))
        return cmap_local, handles

    if c_grps_ord is not None:
        cb_y = hm_y + hm_h + gap
        c_map, col_handles = _map_cat_colors(c_grps_ord, offset=0)
        for ci_b, (c_idxs, (cx0, cw)) in enumerate(zip(c_blocks, c_block_spans)):
            ax_cb = ax.inset_axes([cx0, cb_y, cw, h_cb])
            rgb_row = np.array([to_rgb(c_map[c_grps_ord[k]]) for k in c_idxs], dtype=float)
            ax_cb.imshow(rgb_row[None, :, :], aspect="auto", interpolation="nearest")
            ax_cb.axis("off")
            if ci_b == 0:
                col_track_lbl = str(panel.get("col_track_label") or ("分组" if is_zh_cm else "Group"))
                ax_cb.text(
                    -0.025, 0.5, _sanitize(col_track_lbl), transform=ax_cb.transAxes,
                    ha="right", va="center", fontsize=6.8, fontweight="bold", color=sec, clip_on=False,
                )
        col_leg_title = str(panel.get("col_group_title") or ("样本分组" if is_zh_cm else "Sample Group"))
        legend_blocks.append((col_leg_title, col_handles))

    if r_grps_ord is not None:
        rb_x = hm_x - gap - w_rb
        r_map, row_handles = _map_cat_colors(r_grps_ord, offset=3)
        for ri_b, (r_idxs, (ry0, rh)) in enumerate(zip(r_blocks, r_block_spans)):
            ax_rb = ax.inset_axes([rb_x, ry0, w_rb, rh])
            rgb_col = np.array([to_rgb(r_map[r_grps_ord[k]]) for k in r_idxs], dtype=float)
            ax_rb.imshow(rgb_col[:, None, :], aspect="auto", interpolation="nearest")
            ax_rb.axis("off")
            if ri_b == len(r_blocks) - 1:
                row_track_lbl = str(panel.get("row_track_label") or ("通路" if is_zh_cm else "Pathway"))
                ax_rb.text(
                    0.5, -0.025, _sanitize(row_track_lbl), transform=ax_rb.transAxes,
                    ha="center", va="top", fontsize=6.8, fontweight="bold", color=sec, clip_on=False,
                )
        row_leg_title = str(panel.get("row_group_title") or ("功能通路" if is_zh_cm else "Row Group"))
        legend_blocks.append((row_leg_title, row_handles))

    cur_top_y = hm_y + hm_h + gap + (h_cb + gap if c_grps_ord is not None else 0.0)
    for t_idx, (ann, th) in enumerate(zip(top_annots_raw, top_track_heights)):
        t_name = str(ann.get("name") or f"Track {t_idx + 1}")
        t_kind = str(ann.get("type", "categorical")).lower().strip()
        raw_vals = list(ann.get("values") or [])
        ord_vals = [raw_vals[j] for j in col_order]

        if t_kind == "categorical":
            str_vals = [str(v) for v in ord_vals]
            c_map, h_list = _map_cat_colors(str_vals, offset=(t_idx * 2) % 8, explicit_colors=ann.get("colors"))
            for ci_b, (c_idxs, (cx0, cw)) in enumerate(zip(c_blocks, c_block_spans)):
                ax_t = ax.inset_axes([cx0, cur_top_y, cw, th])
                rgb_arr = np.array([to_rgb(c_map[str_vals[k]]) for k in c_idxs], dtype=float)
                ax_t.imshow(rgb_arr[None, :, :], aspect="auto", interpolation="nearest")
                ax_t.axis("off")
                if ci_b == 0:
                    ax_t.text(
                        -0.025, 0.5, _sanitize(t_name), transform=ax_t.transAxes,
                        ha="right", va="center", fontsize=6.4, fontweight="bold", color=sec, clip_on=False,
                    )
            legend_blocks.append((t_name, h_list))
        elif t_kind == "continuous":
            num_vals = np.asarray(ord_vals, dtype=float)
            finite = num_vals[np.isfinite(num_vals)]
            nv_min = float(np.min(finite)) if finite.size else 0.0
            nv_max = float(np.max(finite)) if finite.size else 1.0
            if abs(nv_max - nv_min) < 1e-12:
                nv_min, nv_max = nv_min - 0.5, nv_max + 0.5
            cmap_t = plt.get_cmap(ann.get("cmap") or "viridis")
            norm_t = Normalize(vmin=nv_min, vmax=nv_max)
            for ci_b, (c_idxs, (cx0, cw)) in enumerate(zip(c_blocks, c_block_spans)):
                ax_t = ax.inset_axes([cx0, cur_top_y, cw, th])
                sub_v = num_vals[c_idxs]
                rgba = cmap_t(norm_t(np.where(np.isfinite(sub_v), sub_v, nv_min)))
                ax_t.imshow(rgba[None, :, :3], aspect="auto", interpolation="nearest")
                ax_t.axis("off")
                if ci_b == 0:
                    ax_t.text(
                        -0.025, 0.5, _sanitize(t_name), transform=ax_t.transAxes,
                        ha="right", va="center", fontsize=6.4, fontweight="bold", color=sec, clip_on=False,
                    )
            cont_bars.append((t_name, cmap_t, nv_min, nv_max))
        elif t_kind == "bar":
            num_vals = np.asarray(ord_vals, dtype=float)
            finite = num_vals[np.isfinite(num_vals)]
            y_lo = min(0.0, float(np.min(finite))) if finite.size else 0.0
            y_hi = max(0.0, float(np.max(finite))) if finite.size else 1.0
            if abs(y_hi - y_lo) < 1e-12:
                y_hi = y_lo + 1.0
            bar_color = ann.get("colors") or theme["accent"]
            for ci_b, (c_idxs, (cx0, cw)) in enumerate(zip(c_blocks, c_block_spans)):
                ax_t = ax.inset_axes([cx0, cur_top_y, cw, th])
                ax_t.set_facecolor(bg)
                sub_v = num_vals[c_idxs]
                sub_c = (
                    [bar_color[col_order[k] % len(bar_color)] for k in c_idxs]
                    if isinstance(bar_color, (list, tuple))
                    else bar_color
                )
                ax_t.bar(np.arange(len(c_idxs)), np.where(np.isfinite(sub_v), sub_v, 0.0), color=sub_c, width=0.72, edgecolor="none")
                ax_t.set_xlim(-0.5, len(c_idxs) - 0.5)
                ax_t.set_ylim(y_lo * 1.12 if y_lo < 0 else y_lo, y_hi * 1.12 if y_hi > 0 else y_hi)
                ax_t.spines["top"].set_visible(False)
                ax_t.spines["right"].set_visible(False)
                ax_t.spines["left"].set_color(border_col)
                ax_t.spines["bottom"].set_color(border_col)
                ax_t.set_xticks([])
                if ci_b == 0:
                    ax_t.tick_params(axis="y", labelsize=5.5, length=1.6, pad=1.2, colors=sec)
                    ax_t.yaxis.set_major_locator(plt_max_n_locator(2))
                    ax_t.text(
                        -0.14 if len(c_idxs) < 8 else -0.05, 0.5, _sanitize(t_name), transform=ax_t.transAxes,
                        ha="right", va="center", fontsize=6.2, fontweight="bold", color=sec, clip_on=False,
                    )
                else:
                    ax_t.spines["left"].set_visible(False)
                    ax_t.set_yticks([])
        else:
            raise ValueError(f"不支持的注释轨道类型：{t_kind}（可选 categorical / continuous / bar）")
        cur_top_y += th + gap

    cur_right_x = hm_x + hm_w + gap
    for r_idx, (ann, rw) in enumerate(zip(right_annots_raw, right_track_widths)):
        r_name = str(ann.get("name") or f"RTrack {r_idx + 1}")
        r_kind = str(ann.get("type", "categorical")).lower().strip()
        raw_vals = list(ann.get("values") or [])
        ord_vals = [raw_vals[i] for i in row_order]
        is_last_r = r_idx == len(right_annots_raw) - 1

        if r_kind == "categorical":
            str_vals = [str(v) for v in ord_vals]
            r_map, h_list = _map_cat_colors(str_vals, offset=(r_idx * 2 + 4) % 8, explicit_colors=ann.get("colors"))
            for ri_b, (r_idxs, (ry0, rh)) in enumerate(zip(r_blocks, r_block_spans)):
                ax_r = ax.inset_axes([cur_right_x, ry0, rw, rh])
                rgb_arr = np.array([to_rgb(r_map[str_vals[k]]) for k in r_idxs], dtype=float)
                ax_r.imshow(rgb_arr[:, None, :], aspect="auto", interpolation="nearest")
                if is_last_r:
                    ax_r.yaxis.tick_right()
                    ax_r.set_yticks(np.arange(len(r_idxs)))
                    ax_r.set_yticklabels([_sanitize(r_lbls_ord[k]) for k in r_idxs], fontsize=row_fs, color=ink)
                    ax_r.set_xticks([])
                    ax_r.tick_params(axis="y", length=1.8, width=0.5, pad=1.8)
                    for sp in ax_r.spines.values():
                        sp.set_visible(False)
                else:
                    ax_r.axis("off")
                if ri_b == len(r_blocks) - 1:
                    ax_r.text(
                        0.5, -0.095, _sanitize(r_name), transform=ax_r.transAxes,
                        ha="center", va="top", fontsize=6.0, fontweight="bold", color=sec, clip_on=False,
                    )
            legend_blocks.append((r_name, h_list))
        elif r_kind == "continuous":
            num_vals = np.asarray(ord_vals, dtype=float)
            finite = num_vals[np.isfinite(num_vals)]
            nv_min = float(np.min(finite)) if finite.size else 0.0
            nv_max = float(np.max(finite)) if finite.size else 1.0
            if abs(nv_max - nv_min) < 1e-12:
                nv_min, nv_max = nv_min - 0.5, nv_max + 0.5
            cmap_r = plt.get_cmap(ann.get("cmap") or "plasma")
            norm_r = Normalize(vmin=nv_min, vmax=nv_max)
            for ri_b, (r_idxs, (ry0, rh)) in enumerate(zip(r_blocks, r_block_spans)):
                ax_r = ax.inset_axes([cur_right_x, ry0, rw, rh])
                sub_v = num_vals[r_idxs]
                rgba = cmap_r(norm_r(np.where(np.isfinite(sub_v), sub_v, nv_min)))
                ax_r.imshow(rgba[:, None, :3], aspect="auto", interpolation="nearest")
                if is_last_r:
                    ax_r.yaxis.tick_right()
                    ax_r.set_yticks(np.arange(len(r_idxs)))
                    ax_r.set_yticklabels([_sanitize(r_lbls_ord[k]) for k in r_idxs], fontsize=row_fs, color=ink)
                    ax_r.set_xticks([])
                    ax_r.tick_params(axis="y", length=1.8, width=0.5, pad=1.8)
                    for sp in ax_r.spines.values():
                        sp.set_visible(False)
                else:
                    ax_r.axis("off")
                if ri_b == len(r_blocks) - 1:
                    ax_r.text(
                        0.5, -0.095, _sanitize(r_name), transform=ax_r.transAxes,
                        ha="center", va="top", fontsize=6.0, fontweight="bold", color=sec, clip_on=False,
                    )
            cont_bars.append((r_name, cmap_r, nv_min, nv_max))
        elif r_kind == "bar":
            num_vals = np.asarray(ord_vals, dtype=float)
            finite = num_vals[np.isfinite(num_vals)]
            x_lo = min(0.0, float(np.min(finite))) if finite.size else 0.0
            x_hi = max(0.0, float(np.max(finite))) if finite.size else 1.0
            if abs(x_hi - x_lo) < 1e-12:
                x_hi = x_lo + 1.0
            bar_color = ann.get("colors") or colors[1 % len(colors)]
            for ri_b, (r_idxs, (ry0, rh)) in enumerate(zip(r_blocks, r_block_spans)):
                ax_r = ax.inset_axes([cur_right_x, ry0, rw, rh])
                ax_r.set_facecolor(bg)
                sub_v = num_vals[r_idxs]
                sub_c = (
                    [bar_color[row_order[k] % len(bar_color)] for k in r_idxs]
                    if isinstance(bar_color, (list, tuple))
                    else bar_color
                )
                y_pos = np.arange(len(r_idxs))
                ax_r.barh(y_pos, np.where(np.isfinite(sub_v), sub_v, 0.0), color=sub_c, height=0.72, edgecolor="none")
                ax_r.set_ylim(len(r_idxs) - 0.5, -0.5)
                ax_r.set_xlim(x_lo * 1.12 if x_lo < 0 else x_lo, x_hi * 1.12 if x_hi > 0 else x_hi)
                ax_r.spines["top"].set_visible(False)
                ax_r.spines["right"].set_visible(False)
                ax_r.spines["left"].set_color(border_col)
                ax_r.spines["bottom"].set_color(border_col)
                if is_last_r:
                    ax_r.yaxis.tick_right()
                    ax_r.set_yticks(y_pos)
                    ax_r.set_yticklabels([_sanitize(r_lbls_ord[k]) for k in r_idxs], fontsize=row_fs, color=ink)
                    ax_r.tick_params(axis="y", length=1.8, width=0.5, pad=1.8)
                else:
                    ax_r.set_yticks([])
                if ri_b == len(r_blocks) - 1:
                    ax_r.tick_params(axis="x", labelsize=5.5, length=1.6, pad=1.2, colors=sec)
                    ax_r.xaxis.set_major_locator(plt_max_n_locator(2))
                    ax_r.text(
                        0.5, -0.20 if len(r_idxs) < 8 else -0.10, _sanitize(r_name), transform=ax_r.transAxes,
                        ha="center", va="top", fontsize=6.0, fontweight="bold", color=sec, clip_on=False,
                    )
                else:
                    ax_r.spines["bottom"].set_visible(False)
                    ax_r.set_xticks([])
        else:
            raise ValueError(f"不支持的注释轨道类型：{r_kind}（可选 categorical / continuous / bar）")
        cur_right_x += rw + gap

    info_x = hm_x + hm_w + total_right_ann_w + right_lbl_space + 0.010
    total_leg_items = sum(len(h) + 1 for _, h in legend_blocks) + len(cont_bars) * 2
    step_unit = 0.036 if total_leg_items <= 12 else max(0.024, 0.42 / max(total_leg_items, 1))
    leg_fs = 6.7 if total_leg_items <= 12 else 5.9
    leg_title_fs = leg_fs + 0.4
    leg_cursor_y = top_cap + 0.01

    for l_title, l_handles in legend_blocks:
        if not l_handles:
            continue
        leg_obj = ax.legend(
            handles=l_handles,
            title=_sanitize(l_title),
            loc="upper left",
            bbox_to_anchor=(info_x, leg_cursor_y),
            ncol=1,
            frameon=False,
            fontsize=leg_fs,
            title_fontsize=leg_title_fs,
            handlelength=0.88,
            handletextpad=0.36,
            labelspacing=0.20,
            borderaxespad=0.0,
            alignment="left",
        )
        if leg_obj.get_title() is not None:
            leg_obj.get_title().set_fontweight("bold")
            leg_obj.get_title().set_color(ink)
        ax.add_artist(leg_obj)
        leg_cursor_y -= (len(l_handles) + 1) * step_unit + 0.018

    for c_name, c_cmap, c_vmin, c_vmax in cont_bars:
        mini_h = 0.020
        mini_w = min(0.095, max(0.055, right_info_w - 0.04))
        mini_y = leg_cursor_y - mini_h - 0.024
        if mini_y > hm_y + 0.14:
            ax_mc = ax.inset_axes([info_x + 0.004, mini_y, mini_w, mini_h])
            sm = ScalarMappable(norm=Normalize(vmin=c_vmin, vmax=c_vmax), cmap=c_cmap)
            mc = ax.figure.colorbar(sm, cax=ax_mc, orientation="horizontal")
            mc.outline.set_linewidth(0.5)
            mc.outline.set_edgecolor(border_col)
            mc.set_ticks([c_vmin, c_vmax])
            mc.ax.set_xticklabels([_format_compact_num(c_vmin), _format_compact_num(c_vmax)], fontsize=5.6, color=sec)
            mc.ax.tick_params(length=1.4, pad=1.0)
            ax_mc.set_title(_sanitize(c_name), loc="left", fontsize=leg_title_fs - 0.2, fontweight="bold", color=ink, pad=2.0)
            leg_cursor_y = mini_y - 0.028

    if has_annot_leg:
        avail_cbar_h = max(0.14, leg_cursor_y - hm_y - 0.022)
        cbar_h = min(hm_h * 0.42, avail_cbar_h)
        cbar_y = hm_y
        cbar_x = info_x + 0.008
    else:
        cbar_h = hm_h * 0.65
        cbar_y = hm_y + (hm_h - cbar_h) * 0.5
        cbar_x = info_x

    ax_cbar = ax.inset_axes([cbar_x, cbar_y, cbar_w, cbar_h])
    cbar = ax.figure.colorbar(im, cax=ax_cbar)
    cbar.outline.set_linewidth(0.6)
    cbar.outline.set_edgecolor(border_col)
    cbar.ax.tick_params(labelsize=7.0, length=2.0, width=0.6)
    cbar_label = str(panel.get("cbar_label") or ("Z-score" if zscore else "Value"))
    cbar.set_label(_sanitize(cbar_label), fontsize=7.5, labelpad=3)

    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "shape": [n_rows, n_cols],
            "row_order": row_order,
            "col_order": col_order,
            "row_labels_ordered": r_lbls_ord,
            "col_labels_ordered": c_lbls_ord,
            "zscore": zscore,
            "linkage_method": linkage_method,
            "row_splits": r_block_labels,
            "col_splits": c_block_labels,
            "top_annotation_names": [str(a.get("name", "")) for a in top_annots_raw],
            "right_annotation_names": [str(a.get("name", "")) for a in right_annots_raw],
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_clustermap(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 Nature Biotech 级单 ax 内嵌层次聚类热图（向后兼容 + 多轨道注释与行列分块聚类）。"""
    if (
        panel.get("top_annotations")
        or panel.get("right_annotations")
        or panel.get("row_split") not in (None, False, 0, 1)
        or panel.get("col_split") not in (None, False, 0, 1)
    ):
        return _draw_clustermap_complex(ax, panel, colors, theme)
    return _draw_clustermap_base(ax, panel, colors, theme)


def _draw_clustermap_base(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 Nature Biotech 级单 ax 内嵌层次聚类热图（含行列树状图、样本分组注释色条与 Colorbar）。"""
    from matplotlib.colors import to_rgb
    from matplotlib.patches import Patch

    raw_mat = panel.get("matrix")
    if raw_mat is None:
        raise ValueError("clustermap 图表需要 matrix 二维数值矩阵")
    mat = np.asarray(raw_mat, dtype=float)
    if mat.ndim != 2 or mat.shape[0] < 2 or mat.shape[1] < 2:
        raise ValueError(f"clustermap 矩阵至少为 2×2，当前形状 {mat.shape}")
    if not np.all(np.isfinite(mat)):
        col_means = np.nanmean(mat, axis=0)
        col_means = np.where(np.isfinite(col_means), col_means, 0.0)
        nan_r, nan_c = np.where(~np.isfinite(mat))
        mat = mat.copy()
        mat[nan_r, nan_c] = col_means[nan_c]

    n_rows, n_cols = mat.shape
    row_labels = [str(x) for x in (panel.get("row_labels") or [f"R{i + 1}" for i in range(n_rows)])]
    col_labels = [str(x) for x in (panel.get("col_labels") or [f"C{j + 1}" for j in range(n_cols)])]
    if len(row_labels) != n_rows or len(col_labels) != n_cols:
        raise ValueError("row_labels / col_labels 长度须与 matrix 行列数一致")

    row_groups = panel.get("row_groups")
    col_groups = panel.get("col_groups")
    if row_groups is not None and len(row_groups) != n_rows:
        raise ValueError("row_groups 长度须与 matrix 行数一致")
    if col_groups is not None and len(col_groups) != n_cols:
        raise ValueError("col_groups 长度须与 matrix 列数一致")

    zscore_raw = panel.get("zscore", "row")
    zscore = None if zscore_raw in (None, "", "none", False) else str(zscore_raw).lower().strip()
    cluster_rows = bool(panel.get("cluster_rows", True))
    cluster_cols = bool(panel.get("cluster_cols", True))
    linkage_method = str(panel.get("linkage_method", "ward")).lower().strip()
    title = str(panel.get("title", ""))

    data = mat.copy()
    if zscore == "row":
        mu = np.mean(data, axis=1, keepdims=True)
        sd = np.std(data, axis=1, keepdims=True)
        sd = np.where(sd > 1e-12, sd, 1.0)
        data = (data - mu) / sd
    elif zscore == "col":
        mu = np.mean(data, axis=0, keepdims=True)
        sd = np.std(data, axis=0, keepdims=True)
        sd = np.where(sd > 1e-12, sd, 1.0)
        data = (data - mu) / sd
    elif zscore is not None:
        raise ValueError(f"不支持的 zscore 模式：{zscore}（可选 row / col / None）")

    # 计算行列层次聚类树与叶子重排顺序
    if cluster_rows and n_rows >= 2:
        z_row = linkage(data, method=linkage_method)
        d_row = dendrogram(z_row, no_plot=True)
        row_order = [int(i) for i in d_row["leaves"]]
    else:
        d_row = None
        row_order = list(range(n_rows))

    if cluster_cols and n_cols >= 2:
        z_col = linkage(data.T, method=linkage_method)
        d_col = dendrogram(z_col, no_plot=True)
        col_order = [int(j) for j in d_col["leaves"]]
    else:
        d_col = None
        col_order = list(range(n_cols))

    mat_ord = data[np.ix_(row_order, col_order)]
    r_lbls_ord = [row_labels[i] for i in row_order]
    c_lbls_ord = [col_labels[j] for j in col_order]
    r_grps_ord = [str(row_groups[i]) for i in row_order] if row_groups is not None else None
    c_grps_ord = [str(col_groups[j]) for j in col_order] if col_groups is not None else None

    ax.axis("off")
    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]

    # 精确计算 5 个嵌套子区边界，收紧右侧基因标签与 Colorbar 留白，并预留独立双图例信息列
    w_rd = 0.12 if d_row is not None else 0.0
    w_rb = 0.030 if r_grps_ord is not None else 0.0
    h_cd = 0.12 if d_col is not None else 0.0
    h_cb = 0.036 if c_grps_ord is not None else 0.0
    gap = 0.010

    has_annot_leg = (c_grps_ord is not None) or (r_grps_ord is not None)
    max_rl_len = max((len(lb) for lb in r_lbls_ord), default=5)
    right_lbl_space = min(0.125, max(0.072, 0.018 + max_rl_len * 0.0085))
    right_info_w = 0.155 if has_annot_leg else 0.085
    cbar_w = 0.024

    left_x = 0.02
    hm_x = left_x + w_rd + (gap if w_rd > 0 else 0.0) + w_rb + (gap if w_rb > 0 else 0.0)
    hm_w = max(0.36, 0.985 - hm_x - right_lbl_space - right_info_w)

    bottom_lbl_space = 0.165
    hm_y = bottom_lbl_space
    top_cap = 0.935
    hm_h = max(0.40, top_cap - hm_y - h_cd - (gap if h_cd > 0 else 0.0) - h_cb - (gap if h_cb > 0 else 0.0))

    # 1. 中央主热图
    ax_hm = ax.inset_axes([hm_x, hm_y, hm_w, hm_h])
    cmap_opt = panel.get("cmap")
    if cmap_opt:
        cmap = cmap_opt
    else:
        cmap = _build_diverging_cmap(theme["accent"], "#F8F9FA", "#B83B2A")

    if zscore is not None:
        v_abs = float(max(np.abs(np.percentile(mat_ord, 2)), np.abs(np.percentile(mat_ord, 98)), 1.0))
        vmin, vmax = -v_abs, v_abs
    else:
        vmin, vmax = float(np.min(mat_ord)), float(np.max(mat_ord))
        if abs(vmax - vmin) < 1e-12:
            vmin, vmax = vmin - 1.0, vmax + 1.0

    im = ax_hm.imshow(mat_ord, aspect="auto", cmap=cmap, vmin=vmin, vmax=vmax, interpolation="nearest")
    for sp in ax_hm.spines.values():
        sp.set_visible(True)
        sp.set_color(theme["semantic"]["border_subtle"])
        sp.set_linewidth(0.6)

    # 细腻白色网格分隔热图单元格
    ax_hm.set_xticks(np.arange(n_cols + 1) - 0.5, minor=True)
    ax_hm.set_yticks(np.arange(n_rows + 1) - 0.5, minor=True)
    ax_hm.grid(which="minor", color=bg, linestyle="-", linewidth=0.65, alpha=0.85)
    ax_hm.tick_params(which="minor", length=0)

    row_fs = max(6.2, min(8.6, 115.0 / max(n_rows, 1)))
    col_fs = max(6.4, min(8.6, 95.0 / max(n_cols, 1)))
    ax_hm.yaxis.tick_right()
    ax_hm.set_yticks(np.arange(n_rows))
    ax_hm.set_yticklabels([_sanitize(lb) for lb in r_lbls_ord], fontsize=row_fs, color=ink)
    ax_hm.set_xticks(np.arange(n_cols))
    ax_hm.set_xticklabels([_sanitize(lb) for lb in c_lbls_ord], fontsize=col_fs, rotation=40, ha="right", color=ink)
    ax_hm.tick_params(axis="both", which="major", length=2.5, width=0.6, pad=2.5)

    # 2. 左侧行树状图
    if d_row is not None:
        ax_rd = ax.inset_axes([left_x, hm_y, w_rd, hm_h])
        ax_rd.set_facecolor(bg)
        max_d = max((max(dc) for dc in d_row["dcoord"]), default=1.0)
        for ic, dc in zip(d_row["icoord"], d_row["dcoord"]):
            ax_rd.plot(dc, ic, color=sec, linewidth=0.9, solid_capstyle="round")
        ax_rd.set_ylim(10.0 * n_rows, 0.0)
        ax_rd.set_xlim(max_d * 1.06, 0.0)
        ax_rd.axis("off")

    # 3. 顶部列树状图
    if d_col is not None:
        cd_y = hm_y + hm_h + (gap + h_cb if h_cb > 0 else 0.0) + gap
        ax_cd = ax.inset_axes([hm_x, cd_y, hm_w, h_cd])
        ax_cd.set_facecolor(bg)
        max_d = max((max(dc) for dc in d_col["dcoord"]), default=1.0)
        for ic, dc in zip(d_col["icoord"], d_col["dcoord"]):
            ax_cd.plot(ic, dc, color=sec, linewidth=0.9, solid_capstyle="round")
        ax_cd.set_xlim(0.0, 10.0 * n_cols)
        ax_cd.set_ylim(0.0, max_d * 1.06)
        ax_cd.axis("off")

    # 4. 独立行列分组注释色条、短轨道名与双独立单列图例
    is_zh_cm = any(
        _has_cjk(s)
        for s in [title]
        + row_labels
        + col_labels
        + (r_grps_ord or [])
        + (c_grps_ord or [])
    )
    col_handles: list[Any] = []
    row_handles: list[Any] = []
    grp_palette = palette.colorblind_safe_series(8, accent_hex=colors[2 % len(colors)])

    def _map_group_colors(grps: list[str], offset: int, target_handles: list[Any]) -> np.ndarray:
        uniq: list[str] = []
        for g in grps:
            if g not in uniq:
                uniq.append(g)
        cmap_local: dict[str, str] = {}
        for i_u, g in enumerate(uniq):
            c_hex = grp_palette[(offset + i_u) % len(grp_palette)]
            cmap_local[g] = c_hex
            target_handles.append(Patch(facecolor=c_hex, edgecolor="none", label=_sanitize(g)))
        return np.array([to_rgb(cmap_local[g]) for g in grps], dtype=float)

    if c_grps_ord is not None:
        cb_y = hm_y + hm_h + gap
        ax_cb = ax.inset_axes([hm_x, cb_y, hm_w, h_cb])
        rgb_row = _map_group_colors(c_grps_ord, offset=0, target_handles=col_handles)
        ax_cb.imshow(rgb_row[None, :, :], aspect="auto", interpolation="nearest")
        ax_cb.axis("off")
        col_track_lbl = str(panel.get("col_track_label") or ("分组" if is_zh_cm else "Group"))
        ax_cb.text(
            -0.018,
            0.5,
            _sanitize(col_track_lbl),
            transform=ax_cb.transAxes,
            ha="right",
            va="center",
            fontsize=7.2,
            fontweight="bold",
            color=sec,
            clip_on=False,
        )

    if r_grps_ord is not None:
        rb_x = hm_x - gap - w_rb
        ax_rb = ax.inset_axes([rb_x, hm_y, w_rb, hm_h])
        rgb_col = _map_group_colors(r_grps_ord, offset=3, target_handles=row_handles)
        ax_rb.imshow(rgb_col[:, None, :], aspect="auto", interpolation="nearest")
        ax_rb.axis("off")
        row_track_lbl = str(panel.get("row_track_label") or ("通路" if is_zh_cm else "Pathway"))
        ax_rb.text(
            0.5,
            -0.025,
            _sanitize(row_track_lbl),
            transform=ax_rb.transAxes,
            ha="center",
            va="top",
            fontsize=7.2,
            fontweight="bold",
            color=sec,
            clip_on=False,
        )

    # 5. 右侧对齐信息列：上方独立双图例块 + 下方细瘦 Colorbar（严格零重叠）
    info_x = hm_x + hm_w + right_lbl_space + 0.012
    leg_cursor_y = top_cap + 0.01
    if col_handles:
        col_leg_title = str(panel.get("col_group_title") or ("样本分组" if is_zh_cm else "Sample Group"))
        leg_col = ax.legend(
            handles=col_handles,
            title=_sanitize(col_leg_title),
            loc="upper left",
            bbox_to_anchor=(info_x, leg_cursor_y),
            ncol=1,
            frameon=False,
            fontsize=7.2,
            title_fontsize=7.5,
            handlelength=0.95,
            handletextpad=0.4,
            labelspacing=0.28,
            borderaxespad=0.0,
            alignment="left",
        )
        if leg_col.get_title() is not None:
            leg_col.get_title().set_fontweight("bold")
            leg_col.get_title().set_color(ink)
        ax.add_artist(leg_col)
        leg_cursor_y -= (len(col_handles) + 1) * 0.044 + 0.032

    if row_handles:
        row_leg_title = str(panel.get("row_group_title") or ("功能通路" if is_zh_cm else "Row Group"))
        leg_row = ax.legend(
            handles=row_handles,
            title=_sanitize(row_leg_title),
            loc="upper left",
            bbox_to_anchor=(info_x, leg_cursor_y),
            ncol=1,
            frameon=False,
            fontsize=7.2,
            title_fontsize=7.5,
            handlelength=0.95,
            handletextpad=0.4,
            labelspacing=0.28,
            borderaxespad=0.0,
            alignment="left",
        )
        if leg_row.get_title() is not None:
            leg_row.get_title().set_fontweight("bold")
            leg_row.get_title().set_color(ink)
        ax.add_artist(leg_row)
        leg_cursor_y -= (len(row_handles) + 1) * 0.044 + 0.032

    if has_annot_leg:
        avail_cbar_h = max(0.20, leg_cursor_y - hm_y - 0.02)
        cbar_h = min(hm_h * 0.48, avail_cbar_h)
        cbar_y = hm_y
        cbar_x = info_x + 0.008
    else:
        cbar_h = hm_h * 0.65
        cbar_y = hm_y + (hm_h - cbar_h) * 0.5
        cbar_x = info_x

    ax_cbar = ax.inset_axes([cbar_x, cbar_y, cbar_w, cbar_h])
    cbar = ax.figure.colorbar(im, cax=ax_cbar)
    cbar.outline.set_linewidth(0.6)
    cbar.outline.set_edgecolor(theme["semantic"]["border_subtle"])
    cbar.ax.tick_params(labelsize=7.5, length=2.2, width=0.6)
    cbar_label = str(panel.get("cbar_label") or ("Z-score" if zscore else "Value"))
    cbar.set_label(_sanitize(cbar_label), fontsize=8.0, labelpad=4)

    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "shape": [n_rows, n_cols],
            "row_order": row_order,
            "col_order": col_order,
            "row_labels_ordered": r_lbls_ord,
            "col_labels_ordered": c_lbls_ord,
            "zscore": zscore,
            "linkage_method": linkage_method,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_pca_ellipse(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制降维散点 + 95% 置信椭圆 + 可选双标载荷箭头图（自动扩宽边界防裁切椭圆）。"""
    from matplotlib import patheffects
    from matplotlib.colors import to_rgba
    from matplotlib.patches import Ellipse

    groups = panel.get("groups")
    if groups is None:
        raise ValueError("pca_ellipse 图表需要 groups 分组标签列表")

    raw_mat = panel.get("matrix") if panel.get("matrix") is not None else panel.get("X")
    if raw_mat is not None:
        pts_input = raw_mat
        run_pca_opt = panel.get("run_pca", None)
    elif panel.get("x") is not None and panel.get("y") is not None:
        x_arr = np.asarray(panel["x"], dtype=float)
        y_arr = np.asarray(panel["y"], dtype=float)
        if x_arr.size != y_arr.size:
            raise ValueError("pca_ellipse 的 x 与 y 长度须一致")
        pts_input = np.column_stack([x_arr, y_arr])
        run_pca_opt = bool(panel.get("run_pca", False))
    else:
        raise ValueError("pca_ellipse 图表需要 matrix 或 x/y 坐标")

    ci_level = float(panel.get("ci", 0.95))
    standardize = bool(panel.get("standardize", True))
    feature_names = panel.get("feature_names")
    show_loadings = bool(panel.get("show_loadings", False))
    top_loadings = max(1, int(panel.get("top_loadings", 5)))
    show_centroids = bool(panel.get("show_centroids", True))
    title = str(panel.get("title", ""))

    res = stats_engine.compute_pca_ellipse(
        pts_input,
        groups,
        ci=ci_level,
        standardize=standardize,
        feature_names=feature_names,
        run_pca=run_pca_opt,
    )

    coords = np.asarray(res["coords"], dtype=float)
    grp_clean = res["groups"]
    group_order = res["group_order"]
    ell_map = {e["group"]: e for e in res["ellipses"]}

    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    ax.set_axisbelow(True)
    ax.axhline(0.0, color=sec, linestyle=":", linewidth=0.85, alpha=0.45, zorder=1)
    ax.axvline(0.0, color=sec, linestyle=":", linewidth=0.85, alpha=0.45, zorder=1)
    ax.grid(True, linestyle="--", linewidth=0.55, alpha=0.18)

    xs_bound: list[float] = coords[:, 0].tolist()
    ys_bound: list[float] = coords[:, 1].tolist()

    markers = ["o", "s", "^", "D", "v", "P", "X"]
    for idx, g_name in enumerate(group_order):
        col = colors[idx % len(colors)]
        mk = markers[idx % len(markers)]
        mask = np.array([g == g_name for g in grp_clean], dtype=bool)
        g_pts = coords[mask]

        if g_name in ell_map:
            el = ell_map[g_name]
            cx, cy = el["center"]
            w, h = el["width"], el["height"]
            ang = el["angle_deg"]
            ell_patch = Ellipse(
                (cx, cy),
                width=w,
                height=h,
                angle=ang,
                facecolor=to_rgba(col, 0.14),
                edgecolor=col,
                linewidth=1.4,
                linestyle="--",
                zorder=2,
            )
            ax.add_patch(ell_patch)
            # 精确计算旋转椭圆外接矩形，确保画布边界完整包裹椭圆
            rad = math.radians(ang)
            a_r = el["major_radius"]
            b_r = el["minor_radius"]
            rx = math.hypot(a_r * math.cos(rad), b_r * math.sin(rad))
            ry = math.hypot(a_r * math.sin(rad), b_r * math.cos(rad))
            xs_bound.extend([cx - rx, cx + rx])
            ys_bound.extend([cy - ry, cy + ry])

        ax.scatter(
            g_pts[:, 0],
            g_pts[:, 1],
            color=col,
            marker=mk,
            s=36,
            alpha=0.84,
            edgecolors=bg,
            linewidths=0.7,
            label=_sanitize(g_name),
            zorder=4,
        )
        if show_centroids and g_pts.shape[0] > 0:
            ax.scatter(
                [float(np.mean(g_pts[:, 0]))],
                [float(np.mean(g_pts[:, 1]))],
                color=col,
                marker="D",
                s=64,
                edgecolors=bg,
                linewidths=1.1,
                zorder=6,
            )

    # 可选双标载荷箭头（确定性碰撞评分：避让 95% 置信椭圆轮廓、散点与已放置标签）
    if show_loadings and res.get("loadings"):
        sorted_loads = sorted(res["loadings"], key=lambda d: d["norm"], reverse=True)[:top_loadings]
        max_score_r = float(np.max(np.hypot(coords[:, 0], coords[:, 1]))) if coords.size else 1.0
        max_load_r = max((d["norm"] for d in sorted_loads), default=1.0)
        arrow_scale = (max_score_r * 0.72) / max(max_load_r, 1e-12)

        # 采样所有置信椭圆轮廓点（每椭圆 72 点）作为障碍集
        ell_obs_list: list[np.ndarray] = []
        theta_grid = np.linspace(0.0, 2.0 * math.pi, 72, endpoint=False)
        cos_t = np.cos(theta_grid)
        sin_t = np.sin(theta_grid)
        for el in ell_map.values():
            cx_e, cy_e = el["center"]
            rad_e = math.radians(el["angle_deg"])
            ca_e, sa_e = math.cos(rad_e), math.sin(rad_e)
            ex = cx_e + el["major_radius"] * cos_t * ca_e - el["minor_radius"] * sin_t * sa_e
            ey = cy_e + el["major_radius"] * cos_t * sa_e + el["minor_radius"] * sin_t * ca_e
            ell_obs_list.append(np.column_stack([ex, ey]))
        ell_obs = np.vstack(ell_obs_list) if ell_obs_list else np.empty((0, 2), dtype=float)

        base_x_span = max(max(xs_bound) - min(xs_bound), 1e-6)
        base_y_span = max(max(ys_bound) - min(ys_bound), 1e-6)
        placed_boxes: list[tuple[float, float, float, float]] = []

        for ld in sorted_loads:
            vx = ld["pc1"] * arrow_scale
            vy = ld["pc2"] * arrow_scale
            ax.annotate(
                "",
                xy=(vx, vy),
                xytext=(0.0, 0.0),
                arrowprops={"arrowstyle": "-|>", "lw": 1.05, "color": sec, "mutation_scale": 9.5, "alpha": 0.82},
                zorder=5,
            )
            lbl_s = _sanitize(ld["feature"])
            box_w = max(0.06, 0.017 * len(lbl_s)) * base_x_span
            box_h = 0.055 * base_y_span
            v_r = math.hypot(vx, vy)
            base_ang = math.atan2(vy, vx)

            best_pos = (vx * 1.14, vy * 1.14, "left" if vx >= 0.0 else "right", "bottom" if vy >= 0.0 else "top")
            best_box = (vx * 1.14, vy * 1.14, vx * 1.14 + box_w, vy * 1.14 + box_h)
            best_score = float("inf")

            for mult in (1.10, 1.22, 1.34, 1.46):
                for d_deg in (0.0, 16.0, -16.0, 32.0, -32.0, 48.0, -48.0):
                    ang_c = base_ang + math.radians(d_deg)
                    tx = v_r * mult * math.cos(ang_c)
                    ty = v_r * mult * math.sin(ang_c)
                    ha_t = "left" if tx >= 0.0 else "right"
                    va_t = "bottom" if ty >= 0.0 else "top"
                    bx0 = tx if ha_t == "left" else tx - box_w
                    bx1 = tx + box_w if ha_t == "left" else tx
                    by0 = ty if va_t == "bottom" else ty - box_h
                    by1 = ty + box_h if va_t == "bottom" else ty

                    pad_x = 0.022 * base_x_span
                    pad_y = 0.022 * base_y_span
                    score = (mult - 1.10) * 6.0 + abs(d_deg) * 0.12

                    if ell_obs.size > 0:
                        hit_e = (
                            (ell_obs[:, 0] >= bx0 - pad_x)
                            & (ell_obs[:, 0] <= bx1 + pad_x)
                            & (ell_obs[:, 1] >= by0 - pad_y)
                            & (ell_obs[:, 1] <= by1 + pad_y)
                        )
                        score += float(np.sum(hit_e)) * 18.0

                    if coords.size > 0:
                        hit_s = (
                            (coords[:, 0] >= bx0 - pad_x * 0.8)
                            & (coords[:, 0] <= bx1 + pad_x * 0.8)
                            & (coords[:, 1] >= by0 - pad_y * 0.8)
                            & (coords[:, 1] <= by1 + pad_y * 0.8)
                        )
                        score += float(np.sum(hit_s)) * 10.0

                    for px0, py0, px1, py1 in placed_boxes:
                        if bx0 - pad_x < px1 and bx1 + pad_x > px0 and by0 - pad_y < py1 and by1 + pad_y > py0:
                            score += 90.0

                    if score < best_score:
                        best_score = score
                        best_pos = (tx, ty, ha_t, va_t)
                        best_box = (bx0, by0, bx1, by1)

            tx, ty, ha_t, va_t = best_pos
            placed_boxes.append(best_box)
            txt_ld = ax.text(
                tx,
                ty,
                lbl_s,
                fontsize=7.9,
                fontweight="bold",
                color=ink,
                ha=ha_t,
                va=va_t,
                zorder=7,
            )
            txt_ld.set_path_effects([
                patheffects.withStroke(linewidth=2.4, foreground="white", alpha=0.92),
            ])
            xs_bound.extend([best_box[0], best_box[2]])
            ys_bound.extend([best_box[1], best_box[3]])

    x_lo, x_hi = min(xs_bound), max(xs_bound)
    y_lo, y_hi = min(ys_bound), max(ys_bound)
    x_pad = max((x_hi - x_lo) * 0.11, 0.25)
    y_pad = max((y_hi - y_lo) * 0.11, 0.25)
    ax.set_xlim(x_lo - x_pad, x_hi + x_pad)
    ax.set_ylim(y_lo - y_pad, y_hi + y_pad)

    evr = res["explained_variance_ratio"]
    if panel.get("xlabel"):
        xlabel = str(panel["xlabel"])
    elif evr is not None:
        xlabel = f"PC1 ({evr[0] * 100.0:.1f}%)"
    else:
        xlabel = "Dim 1"
    if panel.get("ylabel"):
        ylabel = str(panel["ylabel"])
    elif evr is not None:
        ylabel = f"PC2 ({evr[1] * 100.0:.1f}%)"
    else:
        ylabel = "Dim 2"

    ax.set_xlabel(_sanitize(xlabel), fontsize=9.6, labelpad=6)
    ax.set_ylabel(_sanitize(ylabel), fontsize=9.6, labelpad=6)

    has_top_leg = not bool(panel.get("legend_loc"))
    if not has_top_leg:
        ax.legend(fontsize=8.4, frameon=False, loc=panel["legend_loc"])
    else:
        ax.legend(
            loc="lower center",
            bbox_to_anchor=(0.5, 1.015),
            ncol=min(len(group_order), 4),
            frameon=False,
            fontsize=8.3,
            handletextpad=0.35,
            columnspacing=1.0,
        )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=28 if has_top_leg else 10, loc="left")

    return {
        "stats": {
            "n": res["n"],
            "n_features": res["n_features"],
            "run_pca": res["run_pca"],
            "explained_variance_ratio": res["explained_variance_ratio"],
            "cumulative_var_2d": res["cumulative_var_2d"],
            "ellipses": res["ellipses"],
            "loadings": res["loadings"],
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_bland_altman(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制临床方法学一致性 Bland-Altman 图（右侧专属标签廊道防重叠 + 95% CI 阴影条带）。"""
    method_a = panel.get("method_a") if panel.get("method_a") is not None else panel.get("x")
    method_b = panel.get("method_b") if panel.get("method_b") is not None else panel.get("y")
    if method_a is None or method_b is None:
        raise ValueError("bland_altman 图表需要 method_a 与 method_b（或 x 与 y）")

    method_names = panel.get("method_names") or ["Method A", "Method B"]
    name_a = str(method_names[0]) if len(method_names) >= 1 else "Method A"
    name_b = str(method_names[1]) if len(method_names) >= 2 else "Method B"
    percent_diff = bool(panel.get("percent_diff", False))
    ci_level = float(panel.get("ci", 0.95))
    show_ci_bands = bool(panel.get("show_ci_bands", True))
    show_prop_bias = bool(panel.get("show_prop_bias", True))
    title = str(panel.get("title", ""))

    res = stats_engine.compute_bland_altman(method_a, method_b, ci=ci_level, percent_diff=percent_diff)
    means = np.asarray(res["means"], dtype=float)
    diffs = np.asarray(res["diffs"], dtype=float)
    bias = res["bias"]
    loa_hi = res["loa_upper"]
    loa_lo = res["loa_lower"]

    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    c_main = colors[0]
    c_warn = colors[1] if len(colors) > 1 else "#C05621"

    x_min = float(np.min(means))
    x_max = float(np.max(means))
    x_span = max(x_max - x_min, 1e-6)
    line_x_lo = x_min - x_span * 0.05
    line_x_hi = x_max + x_span * 0.04
    # 右侧延伸 +30% 留出干净标签廊道，杜绝文字与散点或图框碰撞
    ax.set_xlim(line_x_lo, x_max + x_span * 0.32)

    ax.set_axisbelow(True)
    ax.grid(True, axis="y", linestyle="--", linewidth=0.55, alpha=0.20)
    # y=0 基准线严格截齐至数据区右缘，避免向右延伸横切右侧数值标签
    ax.plot([line_x_lo, line_x_hi], [0.0, 0.0], color=sec, linestyle=":", linewidth=0.85, alpha=0.45, zorder=1)

    if show_ci_bands:
        ax.fill_between(
            [line_x_lo, line_x_hi],
            res["bias_ci"][0],
            res["bias_ci"][1],
            color=c_main,
            alpha=0.11,
            linewidth=0.0,
            zorder=1,
        )
        ax.fill_between(
            [line_x_lo, line_x_hi],
            res["loa_upper_ci"][0],
            res["loa_upper_ci"][1],
            color=c_warn,
            alpha=0.10,
            linewidth=0.0,
            zorder=1,
        )
        ax.fill_between(
            [line_x_lo, line_x_hi],
            res["loa_lower_ci"][0],
            res["loa_lower_ci"][1],
            color=c_warn,
            alpha=0.10,
            linewidth=0.0,
            zorder=1,
        )

    ax.plot([line_x_lo, line_x_hi], [bias, bias], color=c_main, linewidth=1.7, zorder=3)
    ax.plot([line_x_lo, line_x_hi], [loa_hi, loa_hi], color=c_warn, linestyle="--", linewidth=1.35, zorder=3)
    ax.plot([line_x_lo, line_x_hi], [loa_lo, loa_lo], color=c_warn, linestyle="--", linewidth=1.35, zorder=3)

    if show_prop_bias and abs(res["prop_bias_slope"]) > 1e-12:
        xs_reg = np.array([x_min, x_max], dtype=float)
        ys_reg = res["prop_bias_intercept"] + res["prop_bias_slope"] * xs_reg
        ax.plot(xs_reg, ys_reg, color=sec, linestyle="-.", linewidth=1.0, alpha=0.65, zorder=2)

    is_zh_ba = any(
        _has_cjk(s)
        for s in (title, name_a, name_b, panel.get("xlabel", ""), panel.get("ylabel", ""))
    )

    out_set = set(res["outlier_indices"])
    in_mask = np.array([i not in out_set for i in range(res["n"])], dtype=bool)
    n_outliers = int(np.sum(~in_mask))
    if np.any(in_mask):
        ax.scatter(
            means[in_mask],
            diffs[in_mask],
            color=c_main,
            s=36,
            alpha=0.82,
            edgecolors=bg,
            linewidths=0.7,
            zorder=4,
        )
    if n_outliers > 0:
        out_lbl = f"超限点 (n={n_outliers})" if is_zh_ba else f"Outliers (n={n_outliers})"
        ax.scatter(
            means[~in_mask],
            diffs[~in_mask],
            color=c_warn,
            marker="D",
            s=44,
            alpha=0.92,
            edgecolors=bg,
            linewidths=0.8,
            label=_sanitize(out_lbl),
            zorder=5,
        )

    unit_sfx = "%" if percent_diff else ""
    lbl_x = line_x_hi + x_span * 0.025
    ax.text(
        lbl_x,
        loa_hi,
        f"+1.96 SD\n{_fmt_signed(loa_hi)}{unit_sfx}",
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight="bold",
        color=c_warn,
        zorder=6,
    )
    ax.text(
        lbl_x,
        bias,
        f"Mean\n{_fmt_signed(bias)}{unit_sfx}",
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight="bold",
        color=c_main,
        zorder=6,
    )
    ax.text(
        lbl_x,
        loa_lo,
        f"\u22121.96 SD\n{_fmt_signed(loa_lo)}{unit_sfx}",
        ha="left",
        va="center",
        fontsize=8.0,
        fontweight="bold",
        color=c_warn,
        zorder=6,
    )

    y_all = [
        float(np.min(diffs)),
        float(np.max(diffs)),
        res["loa_lower_ci"][0],
        res["loa_upper_ci"][1],
    ]
    y_lo_d, y_hi_d = min(y_all), max(y_all)
    y_pad = max((y_hi_d - y_lo_d) * 0.14, 0.2)
    ax.set_ylim(y_lo_d - y_pad, y_hi_d + y_pad)

    # 底轴刻度截断在数据区间内，避免右侧标签廊道出现空挂刻度
    ax.spines["bottom"].set_bounds(line_x_lo, line_x_hi)
    cur_ticks = [float(t) for t in ax.get_xticks() if line_x_lo - 1e-9 <= float(t) <= line_x_hi + 1e-9]
    if cur_ticks:
        ax.set_xticks(cur_ticks)

    if n_outliers > 0:
        # 比较数据区左上角与左下角散点密度，择空置放紧凑超限点图例
        x_mid = x_min + x_span * 0.42
        y_mid = (y_lo_d + y_hi_d) * 0.5
        ul_cnt = int(np.sum((means <= x_mid) & (diffs >= y_mid)))
        ll_cnt = int(np.sum((means <= x_mid) & (diffs < y_mid)))
        out_leg_loc = "upper left" if ul_cnt <= ll_cnt else "lower left"
        ax.legend(
            loc=out_leg_loc,
            frameon=True,
            facecolor=bg,
            framealpha=0.82,
            edgecolor="none",
            fontsize=7.6,
            handletextpad=0.3,
            borderpad=0.25,
        )

    base_sub = (
        f"LoA 达标率: {res['within_loa_pct']:.1f}% ({res['within_loa_count']}/{res['n']})"
        if is_zh_ba
        else f"Within LoA: {res['within_loa_pct']:.1f}% ({res['within_loa_count']}/{res['n']})"
    )
    if show_prop_bias:
        r_str = f"{res['prop_bias_r']:.2f}".replace("-", "\u2212")
        prop_lbl = "比例偏倚" if is_zh_ba else "Prop. bias"
        sub_txt = f"{base_sub} \u00b7 {prop_lbl} $r = {r_str}$, {_format_p_mathtext(res['prop_bias_p'])}"
    else:
        sub_txt = base_sub
    ax.text(
        0.0,
        1.015,
        sub_txt,
        transform=ax.transAxes,
        ha="left",
        va="bottom",
        fontsize=8.0,
        color=sec,
    )

    default_xlabel = f"{name_a}与{name_b}均值" if is_zh_ba else f"Mean of {name_a} and {name_b}"
    if is_zh_ba:
        default_ylabel = f"差值（{name_a} \u2212 {name_b}，%）" if percent_diff else f"差值（{name_a} \u2212 {name_b}）"
    else:
        default_ylabel = f"Difference ({name_a} \u2212 {name_b}, %)" if percent_diff else f"Difference ({name_a} \u2212 {name_b})"
    xlabel = str(panel.get("xlabel") or default_xlabel)
    ylabel = str(panel.get("ylabel") or default_ylabel)
    ax.set_xlabel(_sanitize(xlabel), fontsize=9.6, labelpad=6)
    ax.set_ylabel(_sanitize(ylabel), fontsize=9.6, labelpad=6)
    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=20, loc="left")

    return {
        "stats": res,
        "brackets": [],
        "diagram_nodes": None,
    }


def _infer_sankey_stages(flows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """为未显式声明 stage_from/stage_to 的流向自动推断拓扑层级，并返回标准化流列表与总阶数。"""
    explicit = all(("stage_from" in f and "stage_to" in f) for f in flows)
    norm_flows: list[dict[str, Any]] = []
    if explicit:
        max_st = 0
        for f in flows:
            sf = int(f["stage_from"])
            st = int(f["stage_to"])
            val = float(f["value"])
            if val <= 0.0:
                continue
            max_st = max(max_st, sf, st)
            norm_flows.append({
                "source": (sf, str(f["source"])),
                "target": (st, str(f["target"])),
                "value": val,
                "stage_from": sf,
                "stage_to": st,
            })
        return norm_flows, max_st + 1

    # 基于有向图最长路径推断节点层级（带环路保护）
    nodes_order: list[str] = []
    out_edges: dict[str, list[str]] = {}
    in_deg: dict[str, int] = {}
    for f in flows:
        val = float(f["value"])
        if val <= 0.0:
            continue
        s = str(f["source"])
        t = str(f["target"])
        for nd in (s, t):
            if nd not in in_deg:
                in_deg[nd] = 0
                out_edges[nd] = []
                nodes_order.append(nd)
        out_edges[s].append(t)
        in_deg[t] += 1

    stage_of: dict[str, int] = {nd: 0 for nd in nodes_order}
    queue = [nd for nd in nodes_order if in_deg[nd] == 0]
    visited = 0
    while queue and visited <= len(nodes_order) * 4:
        cur = queue.pop(0)
        visited += 1
        for nxt in out_edges[cur]:
            if stage_of[nxt] < stage_of[cur] + 1:
                stage_of[nxt] = stage_of[cur] + 1
            in_deg[nxt] -= 1
            if in_deg[nxt] <= 0:
                queue.append(nxt)

    max_st = max(stage_of.values(), default=0)
    for f in flows:
        val = float(f["value"])
        if val <= 0.0:
            continue
        s = str(f["source"])
        t = str(f["target"])
        sf = int(f["stage_from"]) if "stage_from" in f else stage_of[s]
        st = int(f["stage_to"]) if "stage_to" in f else stage_of[t]
        max_st = max(max_st, sf, st)
        norm_flows.append({
            "source": (sf, s),
            "target": (st, t),
            "value": val,
            "stage_from": sf,
            "stage_to": st,
        })
    return norm_flows, max_st + 1


def _draw_sankey(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制多阶学术桑基 / 冲积流向图（Alluvial Diagram），含双向三次贝塞尔流带与零遮挡智能标注。"""
    from matplotlib.patches import FancyBboxPatch, PathPatch
    from matplotlib.path import Path

    raw_flows = panel.get("flows") or panel.get("links") or []
    if not raw_flows:
        raise ValueError("sankey 图表需要非空的 flows 列表（每项含 source、target、value）")

    norm_flows, n_stages = _infer_sankey_stages(raw_flows)
    if not norm_flows or n_stages < 2:
        raise ValueError("sankey 图表至少需要 2 个阶段与 1 条正流量连线")

    stages_titles = [str(s) for s in (panel.get("stages") or panel.get("stage_titles") or [])]
    node_colors_cfg: dict[str, str] = dict(panel.get("node_colors") or {})
    show_pct = bool(panel.get("show_pct", True))
    unit = str(panel.get("unit", ""))
    ribbon_alpha = float(panel.get("ribbon_alpha", 0.42))
    title = str(panel.get("title", ""))

    # 汇总每个节点的流入/流出流量并按阶段归组
    in_sum: dict[tuple[int, str], float] = {}
    out_sum: dict[tuple[int, str], float] = {}
    stage_nodes: dict[int, list[tuple[int, str]]] = {s: [] for s in range(n_stages)}
    for fl in norm_flows:
        src = fl["source"]
        dst = fl["target"]
        v = fl["value"]
        out_sum[src] = out_sum.get(src, 0.0) + v
        in_sum[dst] = in_sum.get(dst, 0.0) + v
        if src not in stage_nodes[src[0]]:
            stage_nodes[src[0]].append(src)
        if dst not in stage_nodes[dst[0]]:
            stage_nodes[dst[0]].append(dst)

    node_val: dict[tuple[int, str], float] = {}
    stage_totals: list[float] = []
    for s in range(n_stages):
        tot_s = 0.0
        for nd in stage_nodes[s]:
            nv = max(in_sum.get(nd, 0.0), out_sum.get(nd, 0.0))
            node_val[nd] = nv
            tot_s += nv
        stage_totals.append(tot_s)

    # 基于加权邻接重心排序减少流带交叉
    stage_nodes[0].sort(key=lambda nd: -node_val[nd])
    node_rank: dict[tuple[int, str], float] = {nd: float(i) for i, nd in enumerate(stage_nodes[0])}
    for s in range(1, n_stages):
        def _barycenter(nd: tuple[int, str]) -> tuple[float, float]:
            num = 0.0
            den = 0.0
            for fl in norm_flows:
                if fl["target"] == nd and fl["source"] in node_rank:
                    num += node_rank[fl["source"]] * fl["value"]
                    den += fl["value"]
            return (num / den if den > 0.0 else 0.0, -node_val[nd])
        stage_nodes[s].sort(key=_barycenter)
        for i, nd in enumerate(stage_nodes[s]):
            node_rank[nd] = float(i)

    # 垂直归一化坐标布局（顶部留白放置阶段标题）
    y_bottom_area = 0.05
    y_top_area = 0.87
    usable_h = y_top_area - y_bottom_area
    max_total = max(stage_totals) if stage_totals else 1.0
    max_nodes_in_col = max((len(v) for v in stage_nodes.values()), default=1)
    gap_y = min(0.032, 0.16 / max(max_nodes_in_col - 1, 1)) if max_nodes_in_col > 1 else 0.0

    # 计算全局统一的流量 -> 高度缩放比例，保证所有列比例尺严格一致
    max_needed_h = max(
        (stage_totals[s] / max_total) * (usable_h - gap_y * max(len(stage_nodes[s]) - 1, 0))
        for s in range(n_stages)
    )
    height_scale = min(
        (usable_h - gap_y * max(len(stage_nodes[s]) - 1, 0)) / max(stage_totals[s], 1e-12)
        for s in range(n_stages)
        if stage_totals[s] > 0.0
    )
    _ = max_needed_h

    bar_w = min(0.052, 0.20 / max(n_stages, 2))
    col_xs = np.linspace(0.02, 0.98 - bar_w, n_stages).tolist()

    # 为每个节点分配几何矩形与颜色
    node_rect: dict[tuple[int, str], tuple[float, float, float, float]] = {}
    node_col: dict[tuple[int, str], str] = {}
    color_idx = 0
    for s in range(n_stages):
        nds = stage_nodes[s]
        col_h = sum(node_val[nd] * height_scale for nd in nds) + gap_y * max(len(nds) - 1, 0)
        y_cursor = y_top_area - (usable_h - col_h) * 0.5
        for nd in nds:
            h_nd = node_val[nd] * height_scale
            y_bot = y_cursor - h_nd
            node_rect[nd] = (col_xs[s], y_bot, bar_w, h_nd)
            y_cursor = y_bot - gap_y
            nd_name = nd[1]
            if nd_name in node_colors_cfg:
                node_col[nd] = str(node_colors_cfg[nd_name])
            else:
                node_col[nd] = colors[color_idx % len(colors)]
                color_idx += 1

    ax.axis("off")
    ax.set_xlim(-0.30, 1.30)
    ax.set_ylim(0.0, 1.00)
    bg = theme["bg"]
    ink = theme["ink"]

    # 按目标 y 顺序分配源端出口偏移，按源 y 顺序分配目标入口偏移，使流带平滑无缠绕
    out_offsets: dict[tuple[int, str], float] = {nd: node_rect[nd][1] + node_rect[nd][3] for nd in node_rect}
    in_offsets: dict[tuple[int, str], float] = {nd: node_rect[nd][1] + node_rect[nd][3] for nd in node_rect}

    flows_sorted = sorted(
        norm_flows,
        key=lambda fl: (
            fl["stage_from"],
            -(node_rect[fl["source"]][1] + node_rect[fl["source"]][3] * 0.5),
            -(node_rect[fl["target"]][1] + node_rect[fl["target"]][3] * 0.5),
        ),
    )

    for fl in flows_sorted:
        src = fl["source"]
        dst = fl["target"]
        h_fl = fl["value"] * height_scale

        sx, _, sw, _ = node_rect[src]
        dx, _, _, _ = node_rect[dst]
        x0 = sx + sw
        x1 = dx
        y0_top = out_offsets[src]
        y0_bot = y0_top - h_fl
        out_offsets[src] = y0_bot

        y1_top = in_offsets[dst]
        y1_bot = y1_top - h_fl
        in_offsets[dst] = y1_bot

        cx = (x1 - x0) * 0.46
        verts = [
            (x0, y0_top),
            (x0 + cx, y0_top),
            (x1 - cx, y1_top),
            (x1, y1_top),
            (x1, y1_bot),
            (x1 - cx, y1_bot),
            (x0 + cx, y0_bot),
            (x0, y0_bot),
            (x0, y0_top),
        ]
        codes = [
            Path.MOVETO,
            Path.CURVE4,
            Path.CURVE4,
            Path.CURVE4,
            Path.LINETO,
            Path.CURVE4,
            Path.CURVE4,
            Path.CURVE4,
            Path.CLOSEPOLY,
        ]
        patch = PathPatch(
            Path(verts, codes),
            facecolor=node_col[src],
            edgecolor=bg,
            linewidth=0.45,
            alpha=ribbon_alpha,
            zorder=2,
        )
        ax.add_patch(patch)

    # 绘制圆角节点柱与零遮挡标签
    for s in range(n_stages):
        tot_s = max(stage_totals[s], 1e-12)
        for nd in stage_nodes[s]:
            rx, ry, rw, rh = node_rect[nd]
            col = node_col[nd]
            box = FancyBboxPatch(
                (rx, ry),
                rw,
                rh,
                boxstyle="round,pad=0.0,rounding_size=0.008",
                facecolor=col,
                edgecolor=bg,
                linewidth=0.8,
                zorder=4,
            )
            ax.add_patch(box)

            val_str = f"{_format_compact_num(node_val[nd])}{unit}"
            if show_pct:
                pct = node_val[nd] / tot_s * 100.0
                lbl_txt = f"{_sanitize(nd[1])}\n{val_str} ({pct:.1f}%)"
            else:
                lbl_txt = f"{_sanitize(nd[1])}\n{val_str}"

            yc = ry + rh * 0.5
            if s == 0:
                ax.text(
                    rx - 0.018,
                    yc,
                    lbl_txt,
                    ha="right",
                    va="center",
                    fontsize=8.0,
                    fontweight="bold",
                    color=ink,
                    linespacing=1.22,
                    zorder=6,
                )
            elif s == n_stages - 1:
                ax.text(
                    rx + rw + 0.018,
                    yc,
                    lbl_txt,
                    ha="left",
                    va="center",
                    fontsize=8.0,
                    fontweight="bold",
                    color=ink,
                    linespacing=1.22,
                    zorder=6,
                )
            else:
                ax.text(
                    rx + rw * 0.5,
                    yc,
                    lbl_txt,
                    ha="center",
                    va="center",
                    fontsize=7.6,
                    fontweight="bold",
                    color=ink,
                    linespacing=1.18,
                    bbox={"boxstyle": "round,pad=0.20", "fc": bg, "ec": col, "lw": 0.75, "alpha": 0.92},
                    zorder=6,
                )

    # 顶部各阶加粗列标题
    for s in range(n_stages):
        st_lbl = stages_titles[s] if s < len(stages_titles) else f"Stage {s + 1}"
        ax.text(
            col_xs[s] + bar_w * 0.5,
            0.935,
            _sanitize(st_lbl),
            ha="center",
            va="bottom",
            fontsize=9.0,
            fontweight="bold",
            color=ink,
            zorder=7,
        )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "n_stages": n_stages,
            "n_nodes": len(node_rect),
            "n_flows": len(norm_flows),
            "total_flow": float(stage_totals[0]) if stage_totals else 0.0,
            "stage_totals": [float(v) for v in stage_totals],
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_upset(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 Nature Methods 规范多集合交集矩阵图 UpSet（100% 单 ax 内嵌，兼容复合图编排）。"""
    max_inter = max(1, int(panel.get("max_intersections", 12)))
    sort_sets = bool(panel.get("sort_sets", True))
    title = str(panel.get("title", ""))

    memberships = panel.get("memberships")
    set_list: list[dict[str, Any]] = []
    inter_list: list[dict[str, Any]] = []
    total_elements = 0

    if isinstance(memberships, dict) and memberships:
        # 原始集合成员模式：自动精确计算全部互斥交集
        norm_sets: dict[str, set[Any]] = {}
        elem_to_sets: dict[Any, list[str]] = {}
        for s_name, members in memberships.items():
            sname = str(s_name)
            mset = set(members or [])
            norm_sets[sname] = mset
            for el in mset:
                elem_to_sets.setdefault(el, []).append(sname)

        for sname, mset in norm_sets.items():
            set_list.append({"name": sname, "size": len(mset)})

        combo_counts: dict[tuple[str, ...], int] = {}
        for el, s_names in elem_to_sets.items():
            key = tuple(sorted(set(s_names)))
            combo_counts[key] = combo_counts.get(key, 0) + 1

        ranked = sorted(combo_counts.items(), key=lambda kv: (-kv[1], len(kv[0]), kv[0]))
        hl_combos = {
            tuple(sorted(str(x) for x in h))
            for h in (panel.get("highlight_sets") or [])
            if isinstance(h, (list, tuple, set))
        }
        for combo, cnt in ranked[:max_inter]:
            inter_list.append({
                "sets": list(combo),
                "size": int(cnt),
                "highlight": combo in hl_combos,
            })
        total_elements = len(elem_to_sets)
    else:
        raw_sets = panel.get("sets") or []
        raw_inter = panel.get("intersections") or []
        if not raw_sets or not raw_inter:
            raise ValueError("upset 图表需要 sets + intersections 或 memberships 输入。")
        for idx, s in enumerate(raw_sets):
            if not isinstance(s, dict):
                continue
            set_list.append({
                "name": str(s.get("name") or s.get("label") or f"Set {idx + 1}"),
                "size": max(0, int(round(float(s.get("size", 0))))),
            })
        for it in raw_inter[:max_inter]:
            if not isinstance(it, dict):
                continue
            inter_list.append({
                "sets": [str(x) for x in (it.get("sets") or [])],
                "size": max(0, int(round(float(it.get("size", 0))))),
                "highlight": bool(it.get("highlight", False)),
            })
        if panel.get("total_elements") is not None:
            total_elements = int(panel["total_elements"])
        else:
            total_elements = sum(it["size"] for it in inter_list)

    if not set_list or not inter_list:
        raise ValueError("upset 缺少有效的集合或交集数据。")

    if sort_sets:
        set_list.sort(key=lambda d: (-d["size"], d["name"]))

    n_sets = len(set_list)
    n_inter = len(inter_list)
    set_names = [s["name"] for s in set_list]
    set_idx_map = {nm: i for i, nm in enumerate(set_names)}

    # 关闭外层占位轴边框，通过 inset_axes 在单 ax 内精确划分四区（左条 / 中名 / 右上柱 / 右下点阵）
    ax.axis("off")

    bot_y = 0.13
    mat_h = min(0.42, max(0.24, 0.068 * n_sets))
    bar_y = bot_y + mat_h + 0.055
    bar_h = max(0.30, 0.90 - bar_y)

    max_lbl_len = max((len(nm) for nm in set_names), default=4)
    left_w = 0.21
    lbl_w = min(0.22, max(0.11, max_lbl_len * 0.0115))
    gap_x = 0.014
    left_x = 0.03
    lbl_x = left_x + left_w + gap_x
    mat_x = lbl_x + lbl_w + gap_x
    mat_w = max(0.38, 0.98 - mat_x)

    ax_top = ax.inset_axes([mat_x, bar_y, mat_w, bar_h])
    ax_mat = ax.inset_axes([mat_x, bot_y, mat_w, mat_h])
    ax_sets = ax.inset_axes([left_x, bot_y, left_w, mat_h])
    ax_lbl = ax.inset_axes([lbl_x, bot_y, lbl_w, mat_h])

    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    accent_col = colors[0] if colors else "#0B4F6C"
    base_col = palette.ensure_contrast(colors[1] if len(colors) > 1 else ink, bg, dark_bg=False, min_ratio=3.5)
    muted_dot = palette.nudge_away_from_tailwind("#D4D8DF")
    zebra_bg = palette.nudge_away_from_tailwind("#F1F3F6")

    # 1. 右上区：交集基数柱状图
    ax_top.set_facecolor(bg)
    ax_top.spines["top"].set_visible(False)
    ax_top.spines["right"].set_visible(False)
    ax_top.spines["bottom"].set_color(sec)
    ax_top.spines["left"].set_color(sec)
    ax_top.set_axisbelow(True)
    ax_top.grid(True, axis="y", linestyle="--", linewidth=0.55, alpha=0.25)

    xs_inter = np.arange(n_inter, dtype=float)
    inter_sizes = [it["size"] for it in inter_list]
    max_int_sz = max(inter_sizes) if inter_sizes else 1
    bar_cols = [accent_col if it["highlight"] else base_col for it in inter_list]
    bar_w = min(0.62, max(0.36, 0.72 - 0.015 * n_inter))

    ax_top.bar(xs_inter, inter_sizes, width=bar_w, color=bar_cols, edgecolor="none", zorder=3)
    for ci, sz in enumerate(inter_sizes):
        ax_top.text(
            ci,
            sz + max_int_sz * 0.025,
            str(sz),
            ha="center",
            va="bottom",
            fontsize=7.4 if n_inter <= 10 else 6.6,
            fontweight="bold",
            color=accent_col if inter_list[ci]["highlight"] else ink,
            zorder=4,
        )
    ax_top.set_xlim(-0.5, n_inter - 0.5)
    ax_top.set_ylim(0, max_int_sz * 1.18 if max_int_sz > 0 else 1.0)
    ax_top.set_xticks([])
    ax_top.set_ylabel(_sanitize(panel.get("ylabel") or "Intersection Size"), fontsize=8.4, fontweight="bold", color=ink)
    ax_top.tick_params(axis="y", labelsize=7.5, colors=sec)

    # 2. 右下区：集合交集点阵（严格对齐上方柱中心 X）
    ax_mat.set_facecolor(bg)
    for sp in ax_mat.spines.values():
        sp.set_visible(False)
    ax_mat.set_xticks([])
    ax_mat.set_yticks([])
    ax_mat.set_xlim(-0.5, n_inter - 0.5)
    ax_mat.set_ylim(n_sets - 0.5, -0.5)

    for r in range(n_sets):
        if r % 2 == 1:
            ax_mat.axhspan(r - 0.5, r + 0.5, color=zebra_bg, alpha=0.65, zorder=0)

    dot_s = 58 if n_inter <= 10 else 42
    for ci, it in enumerate(inter_list):
        active_rows = sorted(set_idx_map[s] for s in it["sets"] if s in set_idx_map)
        col_c = accent_col if it["highlight"] else ink
        for r in range(n_sets):
            if r not in active_rows:
                ax_mat.scatter([ci], [r], s=dot_s * 0.85, color=muted_dot, edgecolors="none", zorder=2)
        if len(active_rows) >= 2:
            ax_mat.plot(
                [ci, ci],
                [active_rows[0], active_rows[-1]],
                color=col_c,
                linewidth=1.8,
                solid_capstyle="round",
                zorder=3,
            )
        if active_rows:
            ax_mat.scatter(
                [ci] * len(active_rows),
                active_rows,
                s=dot_s,
                color=col_c,
                edgecolors="none",
                zorder=4,
            )

    # 3. 左下区：各集合总规模水平条形图（向右对齐贴近集合名称栏，向左延伸）
    ax_sets.set_facecolor(bg)
    ax_sets.spines["top"].set_visible(False)
    ax_sets.spines["left"].set_visible(False)
    ax_sets.spines["right"].set_color(sec)
    ax_sets.spines["bottom"].set_color(sec)
    ax_sets.set_axisbelow(True)
    ax_sets.grid(True, axis="x", linestyle="--", linewidth=0.5, alpha=0.22)

    ys_sets = np.arange(n_sets, dtype=float)
    set_sizes = [s["size"] for s in set_list]
    max_set_sz = max(set_sizes) if set_sizes else 1
    set_bar_col = colors[2] if len(colors) > 2 else base_col
    ax_sets.barh(ys_sets, set_sizes, height=0.56, color=set_bar_col, edgecolor="none", zorder=3)
    for ri, sz in enumerate(set_sizes):
        ax_sets.text(
            sz + max_set_sz * 0.04,
            ri,
            str(sz),
            ha="right",
            va="center",
            fontsize=7.2,
            fontweight="bold",
            color=ink,
            zorder=4,
        )
    ax_sets.set_xlim(max_set_sz * 1.32 if max_set_sz > 0 else 1.0, 0.0)
    ax_sets.set_ylim(n_sets - 0.5, -0.5)
    ax_sets.set_yticks([])
    ax_sets.set_xlabel(_sanitize(panel.get("set_size_label") or "Set Size"), fontsize=8.0, fontweight="bold", color=ink)
    ax_sets.tick_params(axis="x", labelsize=7.2, colors=sec)

    # 4. 中间专属集合名称槽（严格与点阵与左侧条同行居中对齐，杜绝压线重叠）
    ax_lbl.set_facecolor(bg)
    ax_lbl.axis("off")
    ax_lbl.set_xlim(0.0, 1.0)
    ax_lbl.set_ylim(n_sets - 0.5, -0.5)
    lbl_fs = 8.2 if max_lbl_len <= 10 else (7.4 if max_lbl_len <= 15 else 6.6)
    for ri, nm in enumerate(set_names):
        ax_lbl.text(
            0.5,
            ri,
            _sanitize(nm),
            ha="center",
            va="center",
            fontsize=lbl_fs,
            fontweight="bold",
            color=ink,
        )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.2, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "n_sets": n_sets,
            "n_intersections": n_inter,
            "max_intersection": int(max_int_sz),
            "total_elements": int(total_elements),
        },
        "brackets": [],
        "diagram_nodes": None,
    }
