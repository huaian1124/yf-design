"""顶刊 11 类临床、生信与系统综述专业科研图独立引擎（Kaplan-Meier + Risk Table、单 ax 层次聚类热图 Clustermap、PCA 95% 置信椭圆双标图、Bland-Altman 一致性图、多阶学术桑基流向图 Sankey/Alluvial、UpSet 多集合交集图、PRISMA 2020 系统综述流程图、Meta 分析森林图 Forest Plot、环形弦图 Chord/Circos、GWAS 曼哈顿图+QQ 嵌图、临床预测模型校准曲线+DCA 决策曲线双联图）。"""
from __future__ import annotations

import math
import re
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy import stats as sp_stats

import figure_advanced
import palette
import stats_engine

CLINICAL_OMICS_PANEL_TYPES: frozenset[str] = frozenset({
    "kaplan_meier",
    "clustermap",
    "pca_ellipse",
    "bland_altman",
    "sankey",
    "upset",
    "prisma_flow",
    "forest_meta",
    "chord_circos",
    "manhattan_qq",
    "dca_calibration",
    "dotplot_sc",
    "rcs_spline",
    "nomogram",
    "oncoprint",
    "gsea_enrichment",
    "raincloud",
})


def _sanitize(text: Any) -> str:
    """复用 figure_advanced 文本清洗逻辑，避免中文字体下 Unicode 下标豆腐块。"""
    return figure_advanced.sanitize_mpl_text(text)


def _has_cjk(text: Any) -> bool:
    """检测文本中是否包含中文字符（用于自动切换中英文默认标注）。"""
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def _fmt_signed(val: float, decimals: int = 2) -> str:
    """格式化带正负号的数值，并将负号统一为 Unicode 真减号 U+2212。"""
    return f"{float(val):+.{decimals}f}".replace("-", "\u2212")


def _format_p_mathtext(p: float | None) -> str:
    """生成带斜体 p 的顶刊规范 mathtext 字符串（如 $p < 0.001$ 或 $p = 0.042$）。"""
    if p is None or not math.isfinite(float(p)):
        return "$p = \\mathrm{N/A}$"
    pv = float(p)
    if pv < 0.0001:
        return "$p < 0.0001$"
    if pv < 0.001:
        return "$p < 0.001$"
    if pv < 0.01:
        return f"$p = {pv:.4f}$"
    return f"$p = {pv:.3f}$"


def _build_diverging_cmap(low_hex: str, mid_hex: str, high_hex: str):
    """构建学术出版级对称发散色图（深海蓝 — 柔白 — 暖赤陶），杜绝默认刺眼 rainbow/jet。"""
    from matplotlib.colors import LinearSegmentedColormap

    def _to_unit(hx: str, fb: str) -> tuple[float, float, float]:
        r, g, b = palette._parse_hex(hx, fallback=fb)
        return (r / 255.0, g / 255.0, b / 255.0)

    c_lo = _to_unit(low_hex, "1F4E79")
    c_mid = _to_unit(mid_hex, "F8F9FA")
    c_hi = _to_unit(high_hex, "B83B2A")
    c_lo_soft = tuple(c_lo[i] * 0.48 + c_mid[i] * 0.52 for i in range(3))
    c_hi_soft = tuple(c_hi[i] * 0.48 + c_mid[i] * 0.52 for i in range(3))
    return LinearSegmentedColormap.from_list(
        "yf_academic_diverging",
        [c_lo, c_lo_soft, c_mid, c_hi_soft, c_hi],
        N=256,
    )


def _format_compact_num(val: float) -> str:
    """紧凑格式化刻度与流量数值。"""
    fv = float(val)
    if not math.isfinite(fv):
        return f"{fv:g}"
    if abs(fv - round(fv)) < 1e-6:
        return str(int(round(fv)))
    if abs(fv) >= 10.0:
        return f"{fv:.1f}"
    return f"{fv:.2f}"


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


def _draw_clustermap(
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


def _mix_hex(hex_a: str, hex_b: str, weight_b: float = 0.85) -> str:
    """将两种十六进制颜色按线性权重混合（weight_b 为 hex_b 占比），返回标准 #RRGGBB。"""
    ra, ga, ba = palette._parse_hex(hex_a, fallback="1F4E79")
    rb, gb, bb = palette._parse_hex(hex_b, fallback="FFFFFF")
    wb = max(0.0, min(1.0, float(weight_b)))
    wa = 1.0 - wb
    r = int(round(ra * wa + rb * wb))
    g = int(round(ga * wa + gb * wb))
    b = int(round(ba * wa + bb * wb))
    return f"#{r:02X}{g:02X}{b:02X}"


def _char_display_units(ch: str) -> float:
    """估算单字符显示宽度（CJK 宽字符约 1.85，ASCII 约 1.0）。"""
    o = ord(ch)
    if (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0x3000 <= o <= 0x303F
        or 0xFF00 <= o <= 0xFFEF
    ):
        return 1.85
    return 1.0


_PRISMA_COUNT_ATOM_RE = re.compile(
    r"\(\s*n\s*(?:=|<=|>=|<|>|≤|≥)\s*[0-9,]+(?:\.[0-9]+)?\s*\)[：:]?",
    re.IGNORECASE,
)


def _protect_prisma_counts(text: str) -> str:
    """将 (n = 204): 等括号计数单元锁定为不可劈裂的原子词元（以 \\u00A0 替代内部空格）。"""
    return _PRISMA_COUNT_ATOM_RE.sub(lambda m: m.group(0).replace(" ", "\u00A0"), str(text or ""))


def _char_width_pt(ch: str, fs: float) -> float:
    """按真实渲染字号估算单字符物理宽度（pt）：CJK 1.02*fs，英文平均 0.55*fs。"""
    if _char_display_units(ch) > 1.5:
        return 1.02 * fs
    if ch in (" ", "\u00A0"):
        return 0.30 * fs
    if ch in ".,:;!|'ilIjft()[]":
        return 0.36 * fs
    if ch in "MWQO@#%&":
        return 0.72 * fs
    return 0.55 * fs


def _estimate_text_width_pt(text: str, fs: float) -> float:
    """估算单行文本的物理宽度（pt）。"""
    return sum(_char_width_pt(c, fs) for c in str(text or ""))


def _tokenize_prisma_para(para: str) -> list[str]:
    """按英文词块（含原子计数单元）与单个 CJK 字符切分 token。"""
    protected = _protect_prisma_counts(para)
    tokens: list[str] = []
    buf = ""
    for ch in protected:
        if _char_display_units(ch) > 1.5:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    return tokens


def _wrap_prisma_by_pt(text: str, inner_w_pt: float, fs: float) -> list[str]:
    """按真实盒内物理宽度（pt）执行贪心折行，并原子保护 (n = xxx) 不被劈裂。"""
    max_pt = max(24.0, float(inner_w_pt))
    out: list[str] = []
    for raw_para in str(text or "").split("\n"):
        lead_indent = "  " if raw_para.startswith("  ") else ""
        para = raw_para.strip()
        if not para:
            continue
        tokens = _tokenize_prisma_para(para)
        cur = lead_indent
        cur_pt = _estimate_text_width_pt(cur, fs)
        for tok in tokens:
            tok_pt = _estimate_text_width_pt(tok, fs)
            if tok == " " and (not cur or cur == lead_indent):
                continue
            if cur and cur != lead_indent and cur_pt + tok_pt > max_pt:
                out.append(cur.rstrip())
                if tok == " ":
                    cur = lead_indent
                    cur_pt = _estimate_text_width_pt(cur, fs)
                else:
                    cur = lead_indent + tok
                    cur_pt = _estimate_text_width_pt(cur, fs)
            else:
                cur += tok
                cur_pt += tok_pt
        if cur.strip():
            out.append(cur.rstrip())
    return out or [""]


def _wrap_prisma_lines(text: str, max_units: float) -> list[str]:
    """中英文混排自适应换行，避免英文单词与 (n = xxx) 原子单元被劈裂且杜绝长句压框。"""
    max_u = max(10.0, float(max_units))
    out: list[str] = []
    for raw_para in str(text or "").split("\n"):
        para = raw_para.strip()
        if not para:
            continue
        tokens = _tokenize_prisma_para(para)

        cur = ""
        cur_u = 0.0
        for tok in tokens:
            tok_u = sum(_char_display_units(c) for c in tok)
            if tok == " " and not cur:
                continue
            if cur and cur_u + tok_u > max_u:
                out.append(cur.rstrip())
                cur = "" if tok == " " else tok
                cur_u = 0.0 if tok == " " else tok_u
            else:
                cur += tok
                cur_u += tok_u
        if cur.strip():
            out.append(cur.rstrip())
    return out or [""]


def _parse_nonneg_int(val: Any, field_name: str) -> int:
    """解析非负整数，非法或负值抛出 ValueError。"""
    if isinstance(val, bool) or val is None:
        raise ValueError(f"prisma_flow 字段 {field_name} 需要非负整数")
    try:
        fv = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"prisma_flow 字段 {field_name} 不是有效数值：{val!r}") from exc
    if not math.isfinite(fv) or fv < 0 or abs(fv - round(fv)) > 1e-6:
        raise ValueError(f"prisma_flow 字段 {field_name} 必须为非负整数：{val!r}")
    return int(round(fv))


_PRISMA_LABEL_MAP: dict[str, tuple[str, str]] = {
    "databases": ("Databases", "数据库检索"),
    "registers": ("Registers", "临床试验注册平台"),
    "duplicates": ("Duplicate records removed", "剔除重复文献"),
    "automation": ("Marked as ineligible by automation tools", "自动化工具标记不合格"),
    "other": ("Removed for other reasons", "其他原因剔除"),
    "websites": ("Websites", "相关网站"),
    "organisations": ("Organisations", "研究机构与组织"),
    "organizations": ("Organisations", "研究机构与组织"),
    "citation_searching": ("Citation searching", "引文追踪检索"),
    "citations": ("Citation searching", "引文追踪检索"),
}


def _parse_prisma_bucket(
    raw: Any,
    *,
    field_name: str,
    use_zh: bool,
    default_label: str,
) -> tuple[int, list[tuple[str, int]]]:
    """解析 PRISMA 多明细字段（dict / list[dict] / int），返回 (总计, [(标签, 数量), ...])。"""
    if raw is None:
        return 0, []
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        n = _parse_nonneg_int(raw, field_name)
        return n, [(default_label, n)]
    items: list[tuple[str, int]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is None:
                continue
            key_l = str(k).strip().lower()
            if isinstance(v, (list, tuple)):
                sub_tot = 0
                for sub in v:
                    if isinstance(sub, dict):
                        lbl = str(sub.get("label") or sub.get("name") or sub.get("reason") or k)
                        cnt = _parse_nonneg_int(sub.get("n", sub.get("count", 0)), f"{field_name}.{lbl}")
                        items.append((lbl, cnt))
                        sub_tot += cnt
                    elif isinstance(sub, (list, tuple)) and len(sub) == 2:
                        lbl = str(sub[0])
                        cnt = _parse_nonneg_int(sub[1], f"{field_name}.{lbl}")
                        items.append((lbl, cnt))
                        sub_tot += cnt
                continue
            cnt = _parse_nonneg_int(v, f"{field_name}.{k}")
            if key_l in _PRISMA_LABEL_MAP:
                lbl = _PRISMA_LABEL_MAP[key_l][1 if use_zh else 0]
            else:
                lbl = str(k).replace("_", " ").strip()
            items.append((lbl, cnt))
    elif isinstance(raw, (list, tuple)):
        for idx, entry in enumerate(raw):
            if isinstance(entry, dict):
                lbl = str(
                    entry.get("reason")
                    or entry.get("label")
                    or entry.get("name")
                    or f"{default_label} {idx + 1}"
                )
                cnt = _parse_nonneg_int(entry.get("n", entry.get("count", 0)), f"{field_name}[{idx}]")
                items.append((lbl, cnt))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                lbl = str(entry[0])
                cnt = _parse_nonneg_int(entry[1], f"{field_name}[{idx}]")
                items.append((lbl, cnt))
            else:
                raise ValueError(f"prisma_flow 字段 {field_name}[{idx}] 格式不受支持")
    else:
        raise ValueError(f"prisma_flow 字段 {field_name} 格式不受支持：{type(raw).__name__}")
    total = sum(cnt for _, cnt in items)
    return total, items


def _draw_prisma_flow(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 BMJ 2021 / PRISMA2020 规范的系统综述四阶段流程图（支持单轨/双轨与自动算术核验，单 ax 内嵌）。"""
    from matplotlib.patches import FancyBboxPatch

    title = str(panel.get("title", ""))
    db_raw = panel.get("databases")
    if db_raw is None:
        # 兼容顶层扁平传入
        flat_keys = ("identified", "screened", "sought", "assessed", "included_studies", "included")
        if any(panel.get(k) is not None for k in flat_keys):
            db_raw = panel
    if not isinstance(db_raw, dict) or not db_raw:
        raise ValueError("prisma_flow 需要非空的 databases 字典（或顶层 PRISMA 计数参数）")

    other_raw = panel.get("other_methods")
    has_other = isinstance(other_raw, dict) and bool(other_raw)

    # 语言检测（支持自动中英文或显式 language="zh"/"en"）
    lang_opt = str(panel.get("language", "auto")).lower().strip()
    probe_text = " ".join([
        title,
        str(panel.get("main_track_title", "")),
        str(panel.get("other_track_title", "")),
        str(db_raw.get("excluded_reasons", "")),
        str(other_raw.get("excluded_reasons", "") if has_other else ""),
    ])
    use_zh = (lang_opt == "zh") or (lang_opt == "auto" and _has_cjk(probe_text))

    # 解析主轨（Databases and Registers）数据
    id_total, id_items = _parse_prisma_bucket(
        db_raw.get("identified"),
        field_name="databases.identified",
        use_zh=use_zh,
        default_label="数据库检索" if use_zh else "Databases",
    )
    if not id_items and db_raw.get("screened") is None:
        raise ValueError("prisma_flow 缺少 databases.identified 文献检索数量")

    rem_total, rem_items = _parse_prisma_bucket(
        db_raw.get("removed_before_screening", db_raw.get("removed_before")),
        field_name="databases.removed_before_screening",
        use_zh=use_zh,
        default_label="筛选前剔除" if use_zh else "Removed before screening",
    )
    screened = (
        _parse_nonneg_int(db_raw["screened"], "databases.screened")
        if db_raw.get("screened") is not None
        else max(0, id_total - rem_total)
    )
    excl_screen = _parse_nonneg_int(
        db_raw.get("excluded_screening", db_raw.get("excluded", 0)),
        "databases.excluded_screening",
    )
    sought = (
        _parse_nonneg_int(db_raw["sought"], "databases.sought")
        if db_raw.get("sought") is not None
        else max(0, screened - excl_screen)
    )
    not_ret = _parse_nonneg_int(db_raw.get("not_retrieved", 0), "databases.not_retrieved")
    assessed = (
        _parse_nonneg_int(db_raw["assessed"], "databases.assessed")
        if db_raw.get("assessed") is not None
        else max(0, sought - not_ret)
    )
    excl_elig_total, excl_elig_items = _parse_prisma_bucket(
        db_raw.get("excluded_reasons", db_raw.get("reports_excluded")),
        field_name="databases.excluded_reasons",
        use_zh=use_zh,
        default_label="不符合纳入标准" if use_zh else "Excluded",
    )

    # 解析副轨（Other methods）数据
    o_id_total = 0
    o_id_items: list[tuple[str, int]] = []
    o_sought = 0
    o_not_ret = 0
    o_assessed = 0
    o_excl_total = 0
    o_excl_items: list[tuple[str, int]] = []
    o_incl_explicit: int | None = None
    if has_other:
        assert isinstance(other_raw, dict)
        o_id_total, o_id_items = _parse_prisma_bucket(
            other_raw.get("identified"),
            field_name="other_methods.identified",
            use_zh=use_zh,
            default_label="其他途径检索" if use_zh else "Other sources",
        )
        o_sought = (
            _parse_nonneg_int(other_raw["sought"], "other_methods.sought")
            if other_raw.get("sought") is not None
            else o_id_total
        )
        o_not_ret = _parse_nonneg_int(other_raw.get("not_retrieved", 0), "other_methods.not_retrieved")
        o_assessed = (
            _parse_nonneg_int(other_raw["assessed"], "other_methods.assessed")
            if other_raw.get("assessed") is not None
            else max(0, o_sought - o_not_ret)
        )
        o_excl_total, o_excl_items = _parse_prisma_bucket(
            other_raw.get("excluded_reasons", other_raw.get("reports_excluded")),
            field_name="other_methods.excluded_reasons",
            use_zh=use_zh,
            default_label="不符合纳入标准" if use_zh else "Excluded",
        )
        if other_raw.get("included_studies", other_raw.get("included")) is not None:
            o_incl_explicit = _parse_nonneg_int(
                other_raw.get("included_studies", other_raw.get("included")),
                "other_methods.included_studies",
            )

    # 解析最终纳入（Included）
    inc_block = panel.get("included") if isinstance(panel.get("included"), dict) else {}
    raw_inc_studies = (
        inc_block.get("studies")
        if inc_block.get("studies") is not None
        else db_raw.get("included_studies", panel.get("included_studies"))
    )
    if raw_inc_studies is None and isinstance(panel.get("included"), (int, float)):
        raw_inc_studies = panel.get("included")
    main_remaining = assessed - excl_elig_total
    other_remaining = (o_assessed - o_excl_total) if has_other else 0
    if raw_inc_studies is not None:
        included_studies = _parse_nonneg_int(raw_inc_studies, "included.studies")
    else:
        included_studies = max(0, main_remaining + other_remaining)

    raw_inc_reports = (
        inc_block.get("reports")
        if inc_block.get("reports") is not None
        else db_raw.get("included_reports", panel.get("included_reports"))
    )
    included_reports = (
        _parse_nonneg_int(raw_inc_reports, "included.reports")
        if raw_inc_reports is not None
        else None
    )

    # 算术一致性自动核验（arithmetic_check）
    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []

    def _add_check(step: str, expected: int, actual: int, formula: str) -> None:
        ok = (expected == actual)
        rec = {
            "step": step,
            "formula": formula,
            "expected": int(expected),
            "actual": int(actual),
            "ok": ok,
        }
        checks.append(rec)
        if not ok:
            mismatches.append({
                "step": step,
                "expected": int(expected),
                "actual": int(actual),
                "diff": int(actual - expected),
                "message": f"{step}: expected {expected} ({formula}), got {actual}",
            })

    _add_check(
        "main_identified_to_screened",
        id_total - rem_total,
        screened,
        f"{id_total} - {rem_total}",
    )
    _add_check(
        "main_screened_to_sought",
        screened - excl_screen,
        sought,
        f"{screened} - {excl_screen}",
    )
    _add_check(
        "main_sought_to_assessed",
        sought - not_ret,
        assessed,
        f"{sought} - {not_ret}",
    )
    if has_other:
        _add_check(
            "other_identified_to_sought",
            o_id_total,
            o_sought,
            f"{o_id_total}",
        )
        _add_check(
            "other_sought_to_assessed",
            o_sought - o_not_ret,
            o_assessed,
            f"{o_sought} - {o_not_ret}",
        )
        if o_incl_explicit is not None:
            _add_check(
                "other_assessed_to_included",
                o_assessed - o_excl_total,
                o_incl_explicit,
                f"{o_assessed} - {o_excl_total}",
            )
        _add_check(
            "total_assessed_to_included",
            main_remaining + other_remaining,
            included_studies,
            f"({assessed} - {excl_elig_total}) + ({o_assessed} - {o_excl_total})",
        )
    else:
        _add_check(
            "main_assessed_to_included",
            main_remaining,
            included_studies,
            f"{assessed} - {excl_elig_total}",
        )

    arith_ok = len(mismatches) == 0

    # 组织各节点文本内容
    def _fmt_bucket_card(header: str, items: list[tuple[str, int]], empty_zero: str | None = None) -> list[str]:
        lines = [header]
        if items:
            for lbl, cnt in items:
                lines.append(f"  {lbl} (n = {cnt:,})")
        elif empty_zero is not None:
            lines.append(f"  {empty_zero} (n = 0)")
        return lines

    main_id_hdr = (
        f"检索获得文献记录 (n = {id_total:,})："
        if use_zh
        else f"Records identified from (n = {id_total:,}):"
    )
    main_id_raw = _fmt_bucket_card(main_id_hdr, id_items)

    main_rem_hdr = (
        f"筛选前剔除记录 (n = {rem_total:,})："
        if use_zh
        else f"Records removed before screening (n = {rem_total:,}):"
    )
    main_rem_raw = _fmt_bucket_card(
        main_rem_hdr,
        rem_items,
        empty_zero="无" if use_zh else "None",
    )

    main_scr_raw = [
        f"初筛文献记录\n(n = {screened:,})" if use_zh else f"Records screened\n(n = {screened:,})"
    ]
    main_ex_scr_raw = [
        f"初筛排除文献\n(n = {excl_screen:,})" if use_zh else f"Records excluded\n(n = {excl_screen:,})"
    ]
    main_sgt_raw = [
        f"拟获取全文报告\n(n = {sought:,})" if use_zh else f"Reports sought for retrieval\n(n = {sought:,})"
    ]
    main_nr_raw = [
        f"未能获取全文报告\n(n = {not_ret:,})" if use_zh else f"Reports not retrieved\n(n = {not_ret:,})"
    ]
    main_ass_raw = [
        f"全文资格评估报告\n(n = {assessed:,})" if use_zh else f"Reports assessed for eligibility\n(n = {assessed:,})"
    ]
    main_ex_el_hdr = (
        f"全文排除报告 (n = {excl_elig_total:,})："
        if use_zh
        else f"Reports excluded (n = {excl_elig_total:,}):"
    )
    main_ex_el_raw = _fmt_bucket_card(
        main_ex_el_hdr,
        excl_elig_items,
        empty_zero="无" if use_zh else "None",
    )

    inc_lines = [
        f"最终纳入系统综述研究 (n = {included_studies:,})"
        if use_zh
        else f"Studies included in review (n = {included_studies:,})"
    ]
    if included_reports is not None:
        inc_lines.append(
            f"纳入研究对应报告数 (n = {included_reports:,})"
            if use_zh
            else f"Reports of included studies (n = {included_reports:,})"
        )

    other_id_raw: list[str] = []
    other_sgt_raw: list[str] = []
    other_nr_raw: list[str] = []
    other_ass_raw: list[str] = []
    other_ex_el_raw: list[str] = []
    if has_other:
        other_id_hdr = (
            f"其他途径检索记录 (n = {o_id_total:,})："
            if use_zh
            else f"Records identified from (n = {o_id_total:,}):"
        )
        other_id_raw = _fmt_bucket_card(other_id_hdr, o_id_items)
        other_sgt_raw = [
            f"拟获取全文报告\n(n = {o_sought:,})"
            if use_zh
            else f"Reports sought for retrieval\n(n = {o_sought:,})"
        ]
        other_nr_raw = [
            f"未能获取全文报告\n(n = {o_not_ret:,})"
            if use_zh
            else f"Reports not retrieved\n(n = {o_not_ret:,})"
        ]
        other_ass_raw = [
            f"全文资格评估报告\n(n = {o_assessed:,})"
            if use_zh
            else f"Reports assessed for eligibility\n(n = {o_assessed:,})"
        ]
        other_ex_hdr = (
            f"全文排除报告 (n = {o_excl_total:,})："
            if use_zh
            else f"Reports excluded (n = {o_excl_total:,}):"
        )
        other_ex_el_raw = _fmt_bucket_card(
            other_ex_hdr,
            o_excl_items,
            empty_zero="无" if use_zh else "None",
        )

    # 画布与色板令牌（严格满足 WCAG >= 4.5:1）
    ax.axis("off")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    ax.set_facecolor(bg)

    c_pri = colors[0] if colors else "#1F4E79"
    c_sec = colors[2] if len(colors) > 2 else "#1F6F5B"
    c_ter = colors[1] if len(colors) > 1 else "#C05621"
    card_bg = "#FFFFFF" if theme.get("polarity", "light") == "light" else _mix_hex(bg, "#FFFFFF", 0.08)
    card_edge = palette.nudge_away_from_tailwind("#B7C1CE")
    arrow_col = palette.ensure_contrast(sec, bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=4.6)

    banner_main_bg = _mix_hex(c_pri, "#FFFFFF", 0.84)
    banner_other_bg = _mix_hex(c_sec, "#FFFFFF", 0.84)
    stage_bgs = [
        _mix_hex(c_pri, "#FFFFFF", 0.83),  # Identification
        _mix_hex(c_sec, "#FFFFFF", 0.84),  # Screening
        _mix_hex(c_ter, "#FFFFFF", 0.84),  # Included
    ]
    stage_accents = [c_pri, c_sec, c_ter]
    banner_main_fg = palette.ensure_contrast(ink, banner_main_bg, dark_bg=False, min_ratio=5.2)
    banner_other_fg = palette.ensure_contrast(ink, banner_other_bg, dark_bg=False, min_ratio=5.2)
    stage_fgs = [
        palette.ensure_contrast(ink, sbg, dark_bg=False, min_ratio=5.2)
        for sbg in stage_bgs
    ]
    card_fg = palette.ensure_contrast(ink, card_bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=5.5)

    # 真实物理尺寸（英寸），用于按盒内可用物理宽度（pt）精准折行
    fig_obj = ax.figure
    ax_pos = ax.get_position()
    ax_w_in = float(fig_obj.get_size_inches()[0] * ax_pos.width) if fig_obj is not None else (11.0 if has_other else 8.6)
    ax_h_in = float(fig_obj.get_size_inches()[1] * ax_pos.height) if fig_obj is not None else 7.2
    ax_w_pt = max(160.0, ax_w_in * 72.0)
    ax_h_pt = max(160.0, ax_h_in * 72.0)

    # 横向列坐标（自动切换单轨 2 列 / 双轨 4 列）
    rail_x, rail_w = 0.012, 0.044
    if not has_other:
        c1_x, c1_w = 0.074, 0.422
        c2_x, c2_w = 0.542, 0.446
        banner_main = (c1_x, (c2_x + c2_w) - c1_x)
        banner_other = None
    else:
        c1_x, c1_w = 0.068, 0.215
        c2_x, c2_w = 0.305, 0.235
        c3_x, c3_w = 0.568, 0.195
        c4_x, c4_w = 0.785, 0.203
        banner_main = (c1_x, (c2_x + c2_w) - c1_x)
        banner_other = (c3_x, (c4_x + c4_w) - c3_x)

    pad_pt = 4.5 if ax_w_in >= 6.0 else 3.2

    def _box_inner_w_pt(box_w_norm: float, *, centered: bool = False) -> float:
        stripe_w = min(0.006, box_w_norm * 0.03)
        extra_left = 0.0 if centered else (stripe_w + 0.010) * ax_w_pt
        return max(28.0, box_w_norm * ax_w_pt - 2.0 * pad_pt - extra_left)

    def _wrap_block_pt(raw_list: list[str], box_w_norm: float, fs: float, *, centered: bool = False) -> list[str]:
        inner_w = _box_inner_w_pt(box_w_norm, centered=centered)
        wrapped: list[str] = []
        for ln in raw_list:
            wrapped.extend(_wrap_prisma_by_pt(ln, inner_w, fs))
        return wrapped

    y_banner_bot = 0.928
    y_banner_h = 0.052
    y_top_avail = 0.908
    y_bot_avail = 0.044 if panel.get("show_audit_badge") else 0.022
    gap_y = 0.026
    usable_h = (y_top_avail - y_bot_avail) - gap_y * 4

    # 两轮收敛：先以物理宽初估字号折行，再依据最紧凑行高微调字号并重折，确保满宽排布且零穿框
    init_fs = min(8.2 if not has_other else 7.2, max(5.2, ax_w_in * (0.95 if not has_other else 0.68)))
    base_fs = init_fs
    band_hs: list[float] = []
    band_lines: list[int] = []
    for _pass in range(2):
        w_main_id = _wrap_block_pt(main_id_raw, c1_w, base_fs)
        w_main_rem = _wrap_block_pt(main_rem_raw, c2_w, base_fs)
        w_main_scr = _wrap_block_pt(main_scr_raw, c1_w, base_fs, centered=True)
        w_main_ex_scr = _wrap_block_pt(main_ex_scr_raw, c2_w, base_fs, centered=True)
        w_main_sgt = _wrap_block_pt(main_sgt_raw, c1_w, base_fs, centered=True)
        w_main_nr = _wrap_block_pt(main_nr_raw, c2_w, base_fs, centered=True)
        w_main_ass = _wrap_block_pt(main_ass_raw, c1_w, base_fs, centered=True)
        w_main_ex_el = _wrap_block_pt(main_ex_el_raw, c2_w, base_fs)
        w_inc = _wrap_block_pt(inc_lines, c1_w, base_fs, centered=True)

        w_other_id = _wrap_block_pt(other_id_raw, c3_w, base_fs) if has_other else []
        w_other_sgt = _wrap_block_pt(other_sgt_raw, c3_w, base_fs, centered=True) if has_other else []
        w_other_nr = _wrap_block_pt(other_nr_raw, c4_w, base_fs, centered=True) if has_other else []
        w_other_ass = _wrap_block_pt(other_ass_raw, c3_w, base_fs, centered=True) if has_other else []
        w_other_ex_el = _wrap_block_pt(other_ex_el_raw, c4_w, base_fs) if has_other else []

        band_lines = [
            max(len(w_main_id), len(w_main_rem), len(w_other_id), 2),
            max(len(w_main_scr), len(w_main_ex_scr), 2),
            max(len(w_main_sgt), len(w_main_nr), len(w_other_sgt), len(w_other_nr), 2),
            max(len(w_main_ass), len(w_main_ex_el), len(w_other_ass), len(w_other_ex_el), 2),
            max(len(w_inc), 2),
        ]
        weights = [ln + 1.15 for ln in band_lines]
        w_sum = sum(weights)
        band_hs = [usable_h * (w / w_sum) for w in weights]

        # 检查每个水平带的实际物理可用行高（pt）
        max_fit_fs = init_fs
        for bh, ln_cnt in zip(band_hs, band_lines):
            avail_h_pt = max(14.0, bh * ax_h_pt - 6.0)
            fit_fs = avail_h_pt / max(1.0, ln_cnt * 1.28)
            if fit_fs < max_fit_fs:
                max_fit_fs = fit_fs
        new_fs = max(4.6, min(init_fs, max_fit_fs))
        if abs(new_fs - base_fs) < 0.15:
            base_fs = new_fs
            break
        base_fs = new_fs

    band_ys: list[tuple[float, float]] = []  # (y_bottom, height)
    cur_y = y_top_avail
    for bh in band_hs:
        cur_y -= bh
        band_ys.append((cur_y, bh))
        cur_y -= gap_y

    hdr_fs = min(8.6, base_fs + 0.5)

    # 1. 顶部阶段横幅（含物理宽度安全缩放，防止紧凑面板下标题穿框）
    def _fit_single_line_fs(txt_s: str, box_w_norm: float, box_h_norm: float, target_fs: float) -> float:
        avail_w = max(20.0, box_w_norm * ax_w_pt - 8.0)
        avail_h = max(10.0, box_h_norm * ax_h_pt - 4.0)
        est_w = max(1.0, _estimate_text_width_pt(txt_s, target_fs) * 1.06)
        fs_out = target_fs
        if est_w > avail_w:
            fs_out = min(fs_out, target_fs * (avail_w / est_w))
        if fs_out * 1.25 > avail_h:
            fs_out = min(fs_out, avail_h / 1.25)
        return max(4.4, fs_out)

    main_banner_title = str(
        panel.get("main_track_title")
        or ("通过数据库与注册平台检索文献" if use_zh else "Identification of studies via databases and registers")
    )
    ax.add_patch(
        FancyBboxPatch(
            (banner_main[0], y_banner_bot),
            banner_main[1],
            y_banner_h,
            boxstyle="round,pad=0.0,rounding_size=0.010",
            facecolor=banner_main_bg,
            edgecolor=c_pri,
            linewidth=0.85,
            zorder=2,
        )
    )
    main_banner_fs = _fit_single_line_fs(main_banner_title, banner_main[1], y_banner_h, hdr_fs)
    ax.text(
        banner_main[0] + banner_main[1] / 2.0,
        y_banner_bot + y_banner_h / 2.0,
        _sanitize(main_banner_title),
        ha="center",
        va="center",
        fontsize=main_banner_fs,
        fontweight="bold",
        color=banner_main_fg,
        zorder=3,
    )

    if has_other and banner_other is not None:
        other_banner_title = str(
            panel.get("other_track_title")
            or ("通过其他途径检索文献" if use_zh else "Identification of studies via other methods")
        )
        ax.add_patch(
            FancyBboxPatch(
                (banner_other[0], y_banner_bot),
                banner_other[1],
                y_banner_h,
                boxstyle="round,pad=0.0,rounding_size=0.010",
                facecolor=banner_other_bg,
                edgecolor=c_sec,
                linewidth=0.85,
                zorder=2,
            )
        )
        other_banner_fs = _fit_single_line_fs(other_banner_title, banner_other[1], y_banner_h, hdr_fs * 0.94)
        ax.text(
            banner_other[0] + banner_other[1] / 2.0,
            y_banner_bot + y_banner_h / 2.0,
            _sanitize(other_banner_title),
            ha="center",
            va="center",
            fontsize=other_banner_fs,
            fontweight="bold",
            color=banner_other_fg,
            zorder=3,
        )

    # 2. 左侧三阶段竖向色带标签栏（Identification / Screening / Included）
    custom_stages = panel.get("stage_labels")
    if isinstance(custom_stages, (list, tuple)) and len(custom_stages) >= 3:
        stage_names = [str(custom_stages[0]), str(custom_stages[1]), str(custom_stages[2])]
    elif use_zh:
        stage_names = ["检索识别", "文献筛选", "最终纳入"]
    else:
        stage_names = ["Identification", "Screening", "Included"]

    stage_spans = [
        (band_ys[0][0], band_ys[0][1]),
        (band_ys[3][0], (band_ys[1][0] + band_ys[1][1]) - band_ys[3][0]),
        (band_ys[4][0], band_ys[4][1]),
    ]
    for si, ((sy, sh), sname) in enumerate(zip(stage_spans, stage_names)):
        ax.add_patch(
            FancyBboxPatch(
                (rail_x, sy),
                rail_w,
                sh,
                boxstyle="round,pad=0.0,rounding_size=0.009",
                facecolor=stage_bgs[si],
                edgecolor=stage_accents[si],
                linewidth=0.85,
                zorder=2,
            )
        )
        # 旋转 90° 后文本长度沿 sh 方向，宽度沿 rail_w 方向，严格按物理尺寸防溢出
        avail_len_pt = max(16.0, sh * ax_h_pt - 6.0)
        avail_thick_pt = max(8.0, rail_w * ax_w_pt - 4.0)
        est_len_pt = max(1.0, _estimate_text_width_pt(sname, 8.0) * 1.08)
        rail_fs = min(8.0, 8.0 * (avail_len_pt / est_len_pt), avail_thick_pt * 0.72)
        rail_fs = max(4.4, rail_fs)
        ax.text(
            rail_x + rail_w / 2.0,
            sy + sh / 2.0,
            _sanitize(sname),
            ha="center",
            va="center",
            rotation=90,
            fontsize=rail_fs,
            fontweight="bold",
            color=stage_fgs[si],
            zorder=3,
        )

    # 3. 节点圆角卡片绘制辅助函数（含双重物理宽高安全兜底，100% 零穿框）
    def _draw_card(
        x: float,
        y: float,
        w: float,
        h: float,
        lines: list[str],
        accent_hex: str,
        *,
        center_text: bool = False,
    ) -> dict[str, float]:
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.0,rounding_size=0.010",
                facecolor=card_bg,
                edgecolor=card_edge,
                linewidth=0.85,
                zorder=2,
            )
        )
        # 左缘细色条点缀
        stripe_w = min(0.006, w * 0.03)
        ax.add_patch(
            FancyBboxPatch(
                (x, y + 0.003),
                stripe_w,
                max(0.004, h - 0.006),
                boxstyle="round,pad=0.0,rounding_size=0.003",
                facecolor=accent_hex,
                edgecolor="none",
                zorder=3,
            )
        )
        # 双重安全兜底：核验最长行估算宽度与总行高是否严格落于盒内
        card_fs = base_fs
        inner_w_pt = _box_inner_w_pt(w, centered=center_text)
        inner_h_pt = max(12.0, h * ax_h_pt - 5.0)
        max_ln_pt = max((_estimate_text_width_pt(ln, card_fs) for ln in lines), default=1.0)
        tot_h_pt = max(1.0, len(lines) * card_fs * 1.24)
        scale = 1.0
        if max_ln_pt > inner_w_pt * 0.96:
            scale = min(scale, (inner_w_pt * 0.96) / max_ln_pt)
        if tot_h_pt > inner_h_pt * 0.96:
            scale = min(scale, (inner_h_pt * 0.96) / tot_h_pt)
        if scale < 1.0:
            card_fs = max(4.2, card_fs * scale)

        txt = _sanitize("\n".join(lines))
        tx = x + w / 2.0 if center_text else x + stripe_w + (0.008 if ax_w_in < 6.0 else 0.010)
        ha = "center" if center_text else "left"
        ax.text(
            tx,
            y + h / 2.0,
            txt,
            ha=ha,
            va="center",
            fontsize=card_fs,
            linespacing=1.22,
            color=card_fg,
            zorder=4,
        )
        return {
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "cx": x + w / 2.0,
            "cy": y + h / 2.0,
            "left": x,
            "right": x + w,
            "top": y + h,
            "bottom": y,
        }

    # 绘制主轨卡片
    b_main_id = _draw_card(c1_x, band_ys[0][0], c1_w, band_ys[0][1], w_main_id, c_pri)
    b_main_rem = _draw_card(c2_x, band_ys[0][0], c2_w, band_ys[0][1], w_main_rem, c_pri)
    b_main_scr = _draw_card(c1_x, band_ys[1][0], c1_w, band_ys[1][1], w_main_scr, c_sec, center_text=True)
    b_main_ex_scr = _draw_card(c2_x, band_ys[1][0], c2_w, band_ys[1][1], w_main_ex_scr, c_sec, center_text=True)
    b_main_sgt = _draw_card(c1_x, band_ys[2][0], c1_w, band_ys[2][1], w_main_sgt, c_sec, center_text=True)
    b_main_nr = _draw_card(c2_x, band_ys[2][0], c2_w, band_ys[2][1], w_main_nr, c_sec, center_text=True)
    b_main_ass = _draw_card(c1_x, band_ys[3][0], c1_w, band_ys[3][1], w_main_ass, c_sec, center_text=True)
    b_main_ex_el = _draw_card(c2_x, band_ys[3][0], c2_w, band_ys[3][1], w_main_ex_el, c_sec)
    b_inc = _draw_card(c1_x, band_ys[4][0], c1_w, band_ys[4][1], w_inc, c_ter, center_text=True)

    # 4. 纯正交箭头连接器（端点精准落于盒体边缘中点）
    def _arrow(x0: float, y0: float, x1: float, y1: float) -> None:
        ax.annotate(
            "",
            xy=(x1, y1),
            xytext=(x0, y0),
            arrowprops={
                "arrowstyle": "-|>,head_length=0.45,head_width=0.22",
                "color": arrow_col,
                "lw": 1.05,
                "shrinkA": 0.0,
                "shrinkB": 0.0,
            },
            zorder=5,
        )

    # 主轨箭头
    _arrow(b_main_id["right"], b_main_id["cy"], b_main_rem["left"], b_main_rem["cy"])
    _arrow(b_main_id["cx"], b_main_id["bottom"], b_main_scr["cx"], b_main_scr["top"])
    _arrow(b_main_scr["right"], b_main_scr["cy"], b_main_ex_scr["left"], b_main_ex_scr["cy"])
    _arrow(b_main_scr["cx"], b_main_scr["bottom"], b_main_sgt["cx"], b_main_sgt["top"])
    _arrow(b_main_sgt["right"], b_main_sgt["cy"], b_main_nr["left"], b_main_nr["cy"])
    _arrow(b_main_sgt["cx"], b_main_sgt["bottom"], b_main_ass["cx"], b_main_ass["top"])
    _arrow(b_main_ass["right"], b_main_ass["cy"], b_main_ex_el["left"], b_main_ex_el["cy"])
    _arrow(b_main_ass["cx"], b_main_ass["bottom"], b_inc["cx"], b_inc["top"])

    # 双轨：绘制右侧 other_methods 路径并正交折线汇入 Included
    if has_other:
        b_o_id = _draw_card(c3_x, band_ys[0][0], c3_w, band_ys[0][1], w_other_id, c_pri)
        b_o_sgt = _draw_card(c3_x, band_ys[2][0], c3_w, band_ys[2][1], w_other_sgt, c_sec, center_text=True)
        b_o_nr = _draw_card(c4_x, band_ys[2][0], c4_w, band_ys[2][1], w_other_nr, c_sec, center_text=True)
        b_o_ass = _draw_card(c3_x, band_ys[3][0], c3_w, band_ys[3][1], w_other_ass, c_sec, center_text=True)
        b_o_ex = _draw_card(c4_x, band_ys[3][0], c4_w, band_ys[3][1], w_other_ex_el, c_sec)

        _arrow(b_o_id["cx"], b_o_id["bottom"], b_o_sgt["cx"], b_o_sgt["top"])
        _arrow(b_o_sgt["right"], b_o_sgt["cy"], b_o_nr["left"], b_o_nr["cy"])
        _arrow(b_o_sgt["cx"], b_o_sgt["bottom"], b_o_ass["cx"], b_o_ass["top"])
        _arrow(b_o_ass["right"], b_o_ass["cy"], b_o_ex["left"], b_o_ex["cy"])

        # L 型正交折线：从 b_o_ass 底边中点向下至 b_inc 中心高度，再水平向左接入 b_inc 右边缘中点
        elbow_x = b_o_ass["cx"]
        elbow_y = b_inc["cy"]
        ax.plot(
            [elbow_x, elbow_x],
            [b_o_ass["bottom"], elbow_y],
            color=arrow_col,
            linewidth=1.05,
            solid_capstyle="butt",
            zorder=5,
        )
        _arrow(elbow_x, elbow_y, b_inc["right"], elbow_y)

    # 可选极简算术核验角标
    if bool(panel.get("show_audit_badge", False)):
        badge_accent = "#1F6F5B" if arith_ok else "#B83B2A"
        badge_bg = _mix_hex(badge_accent, "#FFFFFF", 0.86)
        badge_fg = palette.ensure_contrast(badge_accent, badge_bg, dark_bg=False, min_ratio=4.8)
        badge_txt = (
            ("PRISMA 算术核验通过" if use_zh else "PRISMA Arithmetic Check: OK")
            if arith_ok
            else (
                f"算术核验异常 ({len(mismatches)} 项)"
                if use_zh
                else f"Arithmetic Mismatch ({len(mismatches)})"
            )
        )
        ax.text(
            0.985,
            0.012,
            _sanitize(badge_txt),
            ha="right",
            va="bottom",
            fontsize=6.5,
            fontweight="bold",
            color=badge_fg,
            bbox={
                "boxstyle": "round,pad=0.25",
                "facecolor": badge_bg,
                "edgecolor": badge_accent,
                "linewidth": 0.7,
            },
            zorder=6,
        )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    counts_payload: dict[str, Any] = {
        "identified": id_total,
        "removed_before": rem_total,
        "screened": screened,
        "excluded_screening": excl_screen,
        "sought": sought,
        "not_retrieved": not_ret,
        "assessed": assessed,
        "excluded_eligibility": excl_elig_total,
        "included_studies": included_studies,
        "included_reports": included_reports,
    }
    if has_other:
        counts_payload["other_methods"] = {
            "identified": o_id_total,
            "sought": o_sought,
            "not_retrieved": o_not_ret,
            "assessed": o_assessed,
            "excluded_eligibility": o_excl_total,
            "included_studies": o_incl_explicit if o_incl_explicit is not None else other_remaining,
        }

    return {
        "stats": {
            "kind": "prisma_flow",
            "tracks": 2 if has_other else 1,
            "counts": counts_payload,
            "arithmetic_check": {
                "ok": arith_ok,
                "checks": checks,
                "mismatches": mismatches,
            },
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _pool_meta_effects(
    yi: np.ndarray,
    vi: np.ndarray,
    *,
    is_ratio: bool,
    z_crit: float,
    ci_level: float,
) -> dict[str, Any]:
    """对分析尺度下的效应量数组 yi 与方差数组 vi 执行逆方差固定效应与 DerSimonian-Laird 随机效应合并。"""
    from scipy import stats as sp_stats

    k = int(yi.size)
    if k < 1:
        raise ValueError("Meta 分析至少需要 1 项研究")

    # 1. Fixed-Effect (Inverse-Variance)
    w_fe = 1.0 / vi
    sum_w_fe = float(np.sum(w_fe))
    theta_fe = float(np.sum(w_fe * yi) / sum_w_fe)
    se_fe = float(math.sqrt(1.0 / sum_w_fe))
    z_fe = theta_fe / se_fe if se_fe > 0 else 0.0
    p_fe = float(2.0 * sp_stats.norm.sf(abs(z_fe)))
    fe_lo_raw = theta_fe - z_crit * se_fe
    fe_hi_raw = theta_fe + z_crit * se_fe
    w_fe_pct = (w_fe / sum_w_fe) * 100.0

    # 2. Heterogeneity (Cochran's Q, df, p_Q, Higgins I², DerSimonian-Laird τ²)
    df = k - 1
    q_val = float(np.sum(w_fe * ((yi - theta_fe) ** 2))) if df > 0 else 0.0
    p_q = float(sp_stats.chi2.sf(q_val, df)) if df > 0 else 1.0
    i2 = float(max(0.0, (q_val - df) / q_val) * 100.0) if (df > 0 and q_val > 0.0) else 0.0
    c_denom = sum_w_fe - float(np.sum(w_fe ** 2) / sum_w_fe)
    tau2 = float(max(0.0, (q_val - df) / c_denom)) if (df > 0 and c_denom > 0.0) else 0.0
    tau = float(math.sqrt(tau2))

    # 3. Random-Effects (DerSimonian-Laird)
    w_re = 1.0 / (vi + tau2)
    sum_w_re = float(np.sum(w_re))
    theta_re = float(np.sum(w_re * yi) / sum_w_re)
    se_re = float(math.sqrt(1.0 / sum_w_re))
    z_re = theta_re / se_re if se_re > 0 else 0.0
    p_re = float(2.0 * sp_stats.norm.sf(abs(z_re)))
    re_lo_raw = theta_re - z_crit * se_re
    re_hi_raw = theta_re + z_crit * se_re
    w_re_pct = (w_re / sum_w_re) * 100.0

    # 4. 95% Prediction Interval (k >= 3)
    pi_payload: dict[str, Any] | None = None
    if k >= 3:
        t_crit = float(sp_stats.t.ppf(1.0 - (1.0 - ci_level) / 2.0, df=k - 2))
        pi_half = t_crit * math.sqrt(tau2 + se_re ** 2)
        pi_lo_raw = theta_re - pi_half
        pi_hi_raw = theta_re + pi_half
        pi_payload = {
            "low": float(math.exp(pi_lo_raw)) if is_ratio else float(pi_lo_raw),
            "high": float(math.exp(pi_hi_raw)) if is_ratio else float(pi_hi_raw),
            "df": int(k - 2),
        }

    def _to_display(val: float) -> float:
        return float(math.exp(val)) if is_ratio else float(val)

    return {
        "k": k,
        "fixed": {
            "effect": _to_display(theta_fe),
            "ci_low": _to_display(fe_lo_raw),
            "ci_high": _to_display(fe_hi_raw),
            "yi": theta_fe,
            "se": se_fe,
            "z": float(z_fe),
            "p_value": p_fe,
            "sum_w": sum_w_fe,
        },
        "random": {
            "effect": _to_display(theta_re),
            "ci_low": _to_display(re_lo_raw),
            "ci_high": _to_display(re_hi_raw),
            "yi": theta_re,
            "se": se_re,
            "z": float(z_re),
            "p_value": p_re,
            "sum_w": sum_w_re,
            "prediction_interval": pi_payload,
        },
        "heterogeneity": {
            "Q": q_val,
            "df": int(df),
            "p_Q": p_q,
            "I2": i2,
            "tau2": tau2,
            "tau": tau,
        },
        "weights_fixed_pct": [float(x) for x in w_fe_pct],
        "weights_random_pct": [float(x) for x in w_re_pct],
    }


def compute_meta_analysis(
    studies: list[dict[str, Any]],
    *,
    effect_measure: str = "OR",
    model: str = "random",
    ci: float = 0.95,
) -> dict[str, Any]:
    """纯 NumPy + SciPy 出版级 Meta 分析计算引擎（支持 OR/RR/HR/MD/SMD、2×2 计数 + Haldane-Anscombe 校正、IV 固定效应、DL 随机效应、预测区间与亚组检验）。"""
    from scipy import stats as sp_stats

    if not isinstance(studies, list) or len(studies) == 0:
        raise ValueError("forest_meta 需要非空的 studies 列表")

    measure = str(effect_measure or "OR").upper().strip()
    if measure not in ("OR", "RR", "HR", "MD", "SMD"):
        raise ValueError(f"不支持的效应量类型 effect_measure={effect_measure!r}（仅支持 OR/RR/HR/MD/SMD）")

    model_norm = str(model or "random").lower().strip()
    if model_norm not in ("random", "fixed", "both"):
        raise ValueError(f"不支持的模型类型 model={model!r}（仅支持 random/fixed/both）")

    ci_level = float(ci)
    if not (0.5 <= ci_level < 1.0):
        raise ValueError(f"置信水平 ci 必须在 [0.5, 1.0) 内：{ci}")

    is_ratio = measure in ("OR", "RR", "HR")
    null_value = 1.0 if is_ratio else 0.0
    z_crit = float(sp_stats.norm.ppf(1.0 - (1.0 - ci_level) / 2.0))

    parsed_studies: list[dict[str, Any]] = []
    yi_list: list[float] = []
    vi_list: list[float] = []

    for idx, raw in enumerate(studies):
        if not isinstance(raw, dict):
            raise ValueError(f"studies[{idx}] 必须为字典")
        name = str(raw.get("study") or raw.get("label") or raw.get("name") or f"Study {idx + 1}")
        subgroup = raw.get("subgroup")
        subgroup_str = str(subgroup).strip() if subgroup is not None and str(subgroup).strip() else None

        ev_t = raw.get("events_t", raw.get("et"))
        tot_t = raw.get("total_t", raw.get("nt"))
        ev_c = raw.get("events_c", raw.get("ec"))
        tot_c = raw.get("total_c", raw.get("nc"))
        has_counts = all(v is not None for v in (ev_t, tot_t, ev_c, tot_c))
        continuity_corrected = False

        if has_counts:
            if measure not in ("OR", "RR"):
                raise ValueError(f"2×2 原始计数仅支持 OR / RR，当前 effect_measure={measure}")
            a_i = float(ev_t)
            nt_i = float(tot_t)
            c_i = float(ev_c)
            nc_i = float(tot_c)
            if nt_i <= 0 or nc_i <= 0 or a_i < 0 or c_i < 0 or a_i > nt_i or c_i > nc_i:
                raise ValueError(f"研究 {name!r} 的 2×2 计数无效")
            b_i = nt_i - a_i
            d_i = nc_i - c_i
            if a_i == 0.0 or b_i == 0.0 or c_i == 0.0 or d_i == 0.0:
                a_i += 0.5
                b_i += 0.5
                c_i += 0.5
                d_i += 0.5
                continuity_corrected = True
            if measure == "OR":
                yi = math.log((a_i * d_i) / (b_i * c_i))
                vi = (1.0 / a_i) + (1.0 / b_i) + (1.0 / c_i) + (1.0 / d_i)
            else:  # RR (Katz log-RR)
                nt_adj = a_i + b_i
                nc_adj = c_i + d_i
                yi = math.log((a_i / nt_adj) / (c_i / nc_adj))
                vi = (1.0 / a_i) - (1.0 / nt_adj) + (1.0 / c_i) - (1.0 / nc_adj)
            se = math.sqrt(vi)
            eff_disp = math.exp(yi)
            lo_disp = math.exp(yi - z_crit * se)
            hi_disp = math.exp(yi + z_crit * se)
        else:
            raw_eff = None
            for k_alias in ("effect", "estimate", "es", measure.lower(), measure):
                if raw.get(k_alias) is not None:
                    raw_eff = raw.get(k_alias)
                    break
            if raw_eff is None:
                raise ValueError(f"研究 {name!r} 缺少 effect 或 2×2 计数数据")
            eff_val = float(raw_eff)
            if not math.isfinite(eff_val):
                raise ValueError(f"研究 {name!r} 的 effect 不是有限数值")
            if is_ratio:
                if eff_val <= 0.0:
                    raise ValueError(f"比值型效应量 {measure} 必须 > 0，研究 {name!r} 为 {eff_val}")
                yi = math.log(eff_val)
            else:
                yi = eff_val

            raw_se = raw.get("se", raw.get("sei"))
            raw_vi = raw.get("vi", raw.get("variance"))
            raw_lo = raw.get("ci_low", raw.get("lower"))
            raw_hi = raw.get("ci_high", raw.get("upper"))

            if raw_se is not None:
                se = float(raw_se)
                if not math.isfinite(se) or se <= 0.0:
                    raise ValueError(f"研究 {name!r} 的 se 必须 > 0")
                vi = se ** 2
                lo_disp = math.exp(yi - z_crit * se) if is_ratio else (yi - z_crit * se)
                hi_disp = math.exp(yi + z_crit * se) if is_ratio else (yi + z_crit * se)
            elif raw_vi is not None:
                vi = float(raw_vi)
                if not math.isfinite(vi) or vi <= 0.0:
                    raise ValueError(f"研究 {name!r} 的方差 vi 必须 > 0")
                se = math.sqrt(vi)
                lo_disp = math.exp(yi - z_crit * se) if is_ratio else (yi - z_crit * se)
                hi_disp = math.exp(yi + z_crit * se) if is_ratio else (yi + z_crit * se)
            elif raw_lo is not None and raw_hi is not None:
                lo_disp = float(raw_lo)
                hi_disp = float(raw_hi)
                if not (math.isfinite(lo_disp) and math.isfinite(hi_disp)):
                    raise ValueError(f"研究 {name!r} 的置信区间包含非有限值")
                if is_ratio:
                    if lo_disp <= 0.0 or hi_disp <= lo_disp:
                        raise ValueError(f"研究 {name!r} 的比值型置信区间无效：[{lo_disp}, {hi_disp}]")
                    se = (math.log(hi_disp) - math.log(lo_disp)) / (2.0 * z_crit)
                else:
                    if hi_disp <= lo_disp:
                        raise ValueError(f"研究 {name!r} 的置信区间无效：[{lo_disp}, {hi_disp}]")
                    se = (hi_disp - lo_disp) / (2.0 * z_crit)
                vi = se ** 2
            else:
                raise ValueError(f"研究 {name!r} 必须提供 se、vi 或 (ci_low, ci_high)")
            eff_disp = eff_val

        yi_list.append(yi)
        vi_list.append(vi)
        parsed_studies.append({
            "study": name,
            "subgroup": subgroup_str,
            "yi": float(yi),
            "vi": float(vi),
            "se": float(se),
            "effect": float(eff_disp),
            "ci_low": float(lo_disp),
            "ci_high": float(hi_disp),
            "events_t": int(round(float(ev_t))) if has_counts else None,
            "total_t": int(round(float(tot_t))) if has_counts else None,
            "events_c": int(round(float(ev_c))) if has_counts else None,
            "total_c": int(round(float(tot_c))) if has_counts else None,
            "continuity_corrected": continuity_corrected,
        })

    yi_arr = np.asarray(yi_list, dtype=float)
    vi_arr = np.asarray(vi_list, dtype=float)
    pooled = _pool_meta_effects(yi_arr, vi_arr, is_ratio=is_ratio, z_crit=z_crit, ci_level=ci_level)

    for idx, st in enumerate(parsed_studies):
        st["weight_fixed_pct"] = pooled["weights_fixed_pct"][idx]
        st["weight_random_pct"] = pooled["weights_random_pct"][idx]
        st["weight_pct"] = (
            st["weight_fixed_pct"] if model_norm == "fixed" else st["weight_random_pct"]
        )

    # 亚组分析与组间异质性检验（Q_between）
    subgroups_out: list[dict[str, Any]] = []
    subgroup_diff: dict[str, Any] | None = None
    has_subgroups = any(st["subgroup"] is not None for st in parsed_studies)
    if has_subgroups:
        order: list[str] = []
        grouped_idx: dict[str, list[int]] = {}
        for idx, st in enumerate(parsed_studies):
            sg = st["subgroup"] or "Other"
            if sg not in grouped_idx:
                order.append(sg)
                grouped_idx[sg] = []
            grouped_idx[sg].append(idx)

        sum_q_within_fe = 0.0
        sg_re_thetas: list[float] = []
        sg_re_weights: list[float] = []

        for sg in order:
            idxs = grouped_idx[sg]
            sg_pool = _pool_meta_effects(
                yi_arr[idxs],
                vi_arr[idxs],
                is_ratio=is_ratio,
                z_crit=z_crit,
                ci_level=ci_level,
            )
            sum_q_within_fe += sg_pool["heterogeneity"]["Q"]
            se_sg_re = sg_pool["random"]["se"]
            sg_re_thetas.append(sg_pool["random"]["yi"])
            sg_re_weights.append(1.0 / (se_sg_re ** 2) if se_sg_re > 0 else 0.0)
            subgroups_out.append({
                "name": sg,
                "k": sg_pool["k"],
                "indices": idxs,
                "fixed": {k: v for k, v in sg_pool["fixed"].items() if k != "sum_w"},
                "random": {k: v for k, v in sg_pool["random"].items() if k != "sum_w"},
                "heterogeneity": sg_pool["heterogeneity"],
                "weight_fixed_pct": float(sum(parsed_studies[i]["weight_fixed_pct"] for i in idxs)),
                "weight_random_pct": float(sum(parsed_studies[i]["weight_random_pct"] for i in idxs)),
            })

        if len(order) >= 2:
            df_b = len(order) - 1
            q_b_fe = max(0.0, pooled["heterogeneity"]["Q"] - sum_q_within_fe)
            p_b_fe = float(sp_stats.chi2.sf(q_b_fe, df_b))

            w_b_arr = np.asarray(sg_re_weights, dtype=float)
            th_b_arr = np.asarray(sg_re_thetas, dtype=float)
            w_b_sum = float(np.sum(w_b_arr))
            if w_b_sum > 0:
                th_b_bar = float(np.sum(w_b_arr * th_b_arr) / w_b_sum)
                q_b_re = float(np.sum(w_b_arr * ((th_b_arr - th_b_bar) ** 2)))
            else:
                q_b_re = 0.0
            p_b_re = float(sp_stats.chi2.sf(q_b_re, df_b))

            use_fe_diff = (model_norm == "fixed")
            subgroup_diff = {
                "Q_between": float(q_b_fe if use_fe_diff else q_b_re),
                "df": int(df_b),
                "p_between": float(p_b_fe if use_fe_diff else p_b_re),
                "fixed": {"Q_between": float(q_b_fe), "df": int(df_b), "p_between": p_b_fe},
                "random": {"Q_between": float(q_b_re), "df": int(df_b), "p_between": p_b_re},
            }

    fixed_clean = {k: v for k, v in pooled["fixed"].items() if k != "sum_w"}
    random_clean = {k: v for k, v in pooled["random"].items() if k != "sum_w"}

    return {
        "kind": "forest_meta",
        "effect_measure": measure,
        "scale": "log" if is_ratio else "linear",
        "null_value": null_value,
        "model": model_norm,
        "ci_level": ci_level,
        "k": pooled["k"],
        "studies": parsed_studies,
        "fixed": fixed_clean,
        "random": random_clean,
        "overall": fixed_clean if model_norm == "fixed" else random_clean,
        "heterogeneity": pooled["heterogeneity"],
        "subgroups": subgroups_out,
        "subgroup_differences": subgroup_diff,
    }


def _draw_forest_meta(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 NEJM / Lancet 出版级 Meta 分析森林图（单 ax 内嵌分栏三线表 + 权重方块 + 置信须 + 菱形合并效应 + 异质性脚注）。"""
    from matplotlib.patches import Polygon
    from matplotlib.ticker import FixedFormatter, FixedLocator

    studies_in = panel.get("studies")
    effect_measure = str(panel.get("effect_measure", "OR")).upper().strip()
    model = str(panel.get("model", "random")).lower().strip()
    ci_level = float(panel.get("ci", 0.95))
    title = str(panel.get("title", ""))
    show_pi = bool(panel.get("show_prediction_interval", False))

    meta = compute_meta_analysis(
        studies_in,
        effect_measure=effect_measure,
        model=model,
        ci=ci_level,
    )
    is_ratio = meta["scale"] == "log"
    null_val = meta["null_value"]
    parsed = meta["studies"]
    subgroups = meta["subgroups"]
    het = meta["heterogeneity"]
    has_counts = any(st["events_t"] is not None for st in parsed)

    # 计算当前面板物理宽高（英寸），自动区分单图宽版与 figure_composer 紧凑半宽面板
    fig_obj = ax.figure
    ax_pos = ax.get_position()
    ax_w_in = float(fig_obj.get_size_inches()[0] * ax_pos.width) if fig_obj is not None else 9.6
    ax_h_in = float(fig_obj.get_size_inches()[1] * ax_pos.height) if fig_obj is not None else 6.0
    ax_w_pt = max(180.0, ax_w_in * 72.0)
    ax_h_pt = max(150.0, ax_h_in * 72.0)
    compact = ax_w_in < 6.5

    # 构建表格行结构
    rows: list[dict[str, Any]] = []
    if subgroups:
        for sg in subgroups:
            rows.append({"kind": "subgroup_header", "label": sg["name"]})
            for idx in sg["indices"]:
                rows.append({"kind": "study", "data": parsed[idx]})
            sg_est = sg["fixed"] if model == "fixed" else sg["random"]
            sg_wt = sg["weight_fixed_pct"] if model == "fixed" else sg["weight_random_pct"]
            sg_het = sg["heterogeneity"]
            sg_lbl = (
                f"Subtotal ({sg['name']}; I²={sg_het['I2']:.0f}%)"
                if compact
                else f"Subtotal ({sg['name']}; I² = {sg_het['I2']:.1f}%)"
            )
            rows.append({
                "kind": "subgroup_summary",
                "label": sg_lbl,
                "effect": sg_est["effect"],
                "ci_low": sg_est["ci_low"],
                "ci_high": sg_est["ci_high"],
                "weight_pct": sg_wt,
            })
    else:
        for st in parsed:
            rows.append({"kind": "study", "data": st})

    if model == "both":
        rows.append({
            "kind": "overall_fixed",
            "label": "Overall (FE)" if compact else "Fixed-Effect (IV)",
            "effect": meta["fixed"]["effect"],
            "ci_low": meta["fixed"]["ci_low"],
            "ci_high": meta["fixed"]["ci_high"],
            "weight_pct": 100.0,
        })
        rows.append({
            "kind": "overall_random",
            "label": "Overall (RE, DL)" if compact else "Random-Effects (DL)",
            "effect": meta["random"]["effect"],
            "ci_low": meta["random"]["ci_low"],
            "ci_high": meta["random"]["ci_high"],
            "weight_pct": 100.0,
            "pi": meta["random"]["prediction_interval"] if show_pi else None,
        })
    elif model == "fixed":
        rows.append({
            "kind": "overall_fixed",
            "label": "Overall (FE)" if compact else "Overall (Fixed-Effect, IV)",
            "effect": meta["fixed"]["effect"],
            "ci_low": meta["fixed"]["ci_low"],
            "ci_high": meta["fixed"]["ci_high"],
            "weight_pct": 100.0,
        })
    else:
        rows.append({
            "kind": "overall_random",
            "label": "Overall (RE, DL)" if compact else "Overall (Random-Effects, DL)",
            "effect": meta["random"]["effect"],
            "ci_low": meta["random"]["ci_low"],
            "ci_high": meta["random"]["ci_high"],
            "weight_pct": 100.0,
            "pi": meta["random"]["prediction_interval"] if show_pi else None,
        })

    n_rows = len(rows)
    ax.axis("off")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)

    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    ax.set_facecolor(bg)

    c_pri = colors[0] if colors else "#1F4E79"
    c_acc = colors[1] if len(colors) > 1 else "#C05621"
    c_sub = colors[2] if len(colors) > 2 else "#1F6F5B"
    zebra_bg = palette.nudge_away_from_tailwind("#F4F5F7")
    rule_col = palette.ensure_contrast(sec, bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=3.2)

    def _fmt_eff(val: float) -> str:
        if is_ratio:
            return f"{val:.2f}"
        return f"{val:.2f}".replace("-", "\u2212")

    # 自适应字号（紧凑面板平滑缩放 6.2-7.4pt，宽图 8.0-9.0pt）
    if compact:
        w_ratio = max(0.0, min(1.0, (ax_w_in - 3.5) / (6.5 - 3.5)))
        fs_row = min(6.2 + 1.2 * w_ratio, max(5.9, 10.6 - n_rows * 0.22))
        fs_hdr = min(7.4, fs_row + 0.2)
    else:
        fs_row = max(7.2, min(9.0, 12.2 - n_rows * 0.24))
        fs_hdr = min(9.2, fs_row + 0.35)

    # 先构建底部异质性脚注，以便根据真实行数精准分配三层垂直留白（刻度 / Favours / 脚注）
    has_sg_diff = meta["subgroup_differences"] is not None
    ov = meta["overall"]
    p_q_str = _format_p_mathtext(het["p_Q"])
    p_ov_str = _format_p_mathtext(ov["p_value"])
    z_ov_str = f"{ov['z']:.2f}".replace("-", "\u2212")
    ci_pct_lbl = int(round(ci_level * 100))
    pi_obj = meta["random"]["prediction_interval"] if (show_pi and model in ("random", "both")) else None
    pi_note = (
        f"{ci_pct_lbl}% PI: [{_fmt_eff(pi_obj['low'])}, {_fmt_eff(pi_obj['high'])}]"
        if pi_obj is not None
        else ""
    )

    if compact:
        line1 = (
            f"Heterogeneity: $Q$ = {het['Q']:.2f}, $df$ = {het['df']}, {p_q_str}, "
            f"$I^2$ = {het['I2']:.1f}%"
        )
        line2 = f"Overall effect: $Z$ = {z_ov_str}, {p_ov_str}" + (f"  |  {pi_note}" if pi_note else "")
        foot_lines = [line1, line2]
    else:
        line1 = (
            f"Heterogeneity: $Q$ = {het['Q']:.2f}, $df$ = {het['df']}, {p_q_str}, "
            f"$I^2$ = {het['I2']:.1f}%, $\\tau^2$ = {het['tau2']:.4f}  |  "
            f"Overall effect: $Z$ = {z_ov_str}, {p_ov_str}"
        )
        foot_lines = [line1]
        if pi_note:
            foot_lines.append(f"Random-effects prediction interval (dashed line): {pi_note}")

    if has_sg_diff and meta["subgroup_differences"] is not None:
        sd = meta["subgroup_differences"]
        p_b_str = _format_p_mathtext(sd["p_between"])
        sg_prefix = "Subgroup diff.: " if compact else "Test for subgroup differences: "
        foot_lines.append(
            f"{sg_prefix}$Q_{{\\mathrm{{between}}}}$ = {sd['Q_between']:.2f}, "
            f"$df$ = {sd['df']}, {p_b_str}"
        )

    # 脚注字号限宽保护，确保绝不向右伸出面板 [0, 1] 边界
    foot_fs = max(5.5, fs_row - 0.55)
    max_foot_plain = max(
        len(re.sub(r"\$|\\mathrm\{|\}|\\tau|\^2|_\{[^}]*\}", "", ln))
        for ln in foot_lines
    )
    est_foot_w_pt = max_foot_plain * 0.50 * foot_fs
    avail_foot_pt = ax_w_pt * 0.96
    if est_foot_w_pt > avail_foot_pt:
        foot_fs = max(4.8, foot_fs * (avail_foot_pt / est_foot_w_pt))

    # 垂直布局：三层（刻度数字 / 双向 Favours / 异质性脚注）按真实物理高度严格错开零碰撞
    line_h_norm = (foot_fs * 1.32) / ax_h_pt
    y_foot = 0.010
    foot_top = y_foot + len(foot_lines) * line_h_norm
    y_fav = foot_top + max(0.038 if compact else 0.032, 1.55 * line_h_norm)
    y_tbl_bot = y_fav + max(0.076 if compact else 0.068, 2.85 * line_h_norm)
    y_tbl_bot = min(0.32, y_tbl_bot)
    y_tbl_top = 0.965
    y_tbl_h = max(0.45, y_tbl_top - y_tbl_bot)

    # 列宽分配（单 ax 内 0..1 归一化坐标，严格分界零侵入）
    if has_counts:
        if compact:
            x_study = 0.005
            study_max_w = 0.200
            x_ev_t = 0.265
            x_ev_c = 0.345
            fp_x0, fp_w = 0.365, 0.255
            x_ci_r = 0.875
            x_wt_r = 0.996
            wt_hdr_lbl = "Wt(%)"
        else:
            x_study = 0.015
            study_max_w = 0.215
            x_ev_t = 0.275
            x_ev_c = 0.365
            fp_x0, fp_w = 0.400, 0.305
            x_ci_r = 0.892
            x_wt_r = 0.985
            wt_hdr_lbl = "Weight"
    else:
        if compact:
            x_study = 0.005
            study_max_w = 0.245
            x_ev_t = 0.0
            x_ev_c = 0.0
            fp_x0, fp_w = 0.270, 0.340  # [0.27, 0.61]
            x_ci_r = 0.870              # 右对齐至 0.87，与 0.61 留足净空
            x_wt_r = 0.998              # 右对齐至 1.00，与 0.87 留足 0.13 宽距
            wt_hdr_lbl = "Wt(%)"
        else:
            x_study = 0.015
            study_max_w = 0.275
            x_ev_t = 0.0
            x_ev_c = 0.0
            fp_x0, fp_w = 0.300, 0.385
            x_ci_r = 0.885
            x_wt_r = 0.985
            wt_hdr_lbl = "Weight"

    span_label_max_w = max(study_max_w, fp_x0 - x_study - 0.012)

    def _clip_study_label(txt_s: str, fs: float, *, bold: bool = False, max_w: float | None = None) -> str:
        s_clean = _sanitize(txt_s)
        lim_w = study_max_w if max_w is None else max_w
        max_pt = max(24.0, lim_w * ax_w_pt)
        mul = 1.06 if bold else 1.0
        if _estimate_text_width_pt(s_clean, fs) * mul <= max_pt:
            return s_clean
        ell = "…"
        ell_pt = _estimate_text_width_pt(ell, fs) * mul
        acc = ""
        acc_pt = 0.0
        for ch in s_clean:
            cw = _char_width_pt(ch, fs) * mul
            if acc_pt + cw + ell_pt > max_pt:
                break
            acc += ch
            acc_pt += cw
        return (acc.rstrip(" ,;-") + ell) if acc else s_clean[:6]

    ax_tbl = ax.inset_axes([0.0, y_tbl_bot, 1.0, y_tbl_h])
    ax_tbl.set_facecolor(bg)
    ax_tbl.axis("off")
    ax_tbl.set_xlim(0.0, 1.0)
    # y=-1.35 为表头行，y=0..n_rows-1 为数据/汇总行
    y_lim_top = -1.85
    y_lim_bot = n_rows - 0.15
    ax_tbl.set_ylim(y_lim_bot, y_lim_top)

    ax_fp = ax.inset_axes([fp_x0, y_tbl_bot, fp_w, y_tbl_h])
    ax_fp.set_facecolor("none")
    ax_fp.set_ylim(y_lim_bot, y_lim_top)
    for sp_name in ("top", "left", "right"):
        ax_fp.spines[sp_name].set_visible(False)
    ax_fp.spines["bottom"].set_color(ink)
    ax_fp.spines["bottom"].set_linewidth(0.85)
    ax_fp.set_yticks([])

    # 计算森林图 x 轴范围与整齐刻度
    all_pts: list[float] = [null_val]
    for r in rows:
        if r["kind"] == "study":
            all_pts.extend([r["data"]["effect"], r["data"]["ci_low"], r["data"]["ci_high"]])
        elif r["kind"] in ("subgroup_summary", "overall_fixed", "overall_random"):
            all_pts.extend([r["effect"], r["ci_low"], r["ci_high"]])
            if r.get("pi"):
                all_pts.extend([r["pi"]["low"], r["pi"]["high"]])

    if is_ratio:
        ax_fp.set_xscale("log")
        # 若用户显式指定 xlim，尊重用户设置；否则按分位数防极端 CI 撑爆轴宽
        if panel.get("xlim") and len(panel["xlim"]) == 2:
            x_min, x_max = float(panel["xlim"][0]), float(panel["xlim"][1])
        else:
            pos_pts = [p for p in all_pts if p > 0 and math.isfinite(p)]
            raw_lo = min(pos_pts)
            raw_hi = max(pos_pts)
            # 限制单侧极端倍数，防止某研究超宽 CI 把主体压扁
            x_min = max(raw_lo * 0.85, 0.05)
            x_max = min(raw_hi * 1.18, 20.0)
            x_min = min(x_min, 0.5)
            x_max = max(x_max, 2.0)
        ax_fp.set_xlim(x_min, x_max)
        # 优先对称倍频刻度并保证相邻对数刻度间隔 >= 0.22 log10 单位（杜绝 0.20 与 0.25 拥挤）
        pref_ticks = [0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 10.0, 20.0]
        raw_ticks = [t for t in pref_ticks if x_min * 0.99 <= t <= x_max * 1.01]
        if 1.0 not in raw_ticks and x_min < 1.0 < x_max:
            raw_ticks.append(1.0)
            raw_ticks.sort()
        ticks: list[float] = []
        min_log_gap = 0.28 if compact else 0.22
        for t in raw_ticks:
            if not ticks:
                ticks.append(t)
            elif abs(math.log10(t) - math.log10(ticks[-1])) >= min_log_gap:
                ticks.append(t)
            elif abs(t - 1.0) < 1e-9:
                ticks[-1] = 1.0
        if len(ticks) > (5 if compact else 6):
            slim = [t for t in (0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 10.0) if x_min <= t <= x_max]
            ticks = slim if len(slim) >= 3 else ticks[::2]
        need_2dec = any((t < 1.0 and abs(round(t, 1) - t) > 1e-6) for t in ticks)

        def _fmt_log_tick(tv: float) -> str:
            if tv < 1.0:
                return f"{tv:.2f}" if need_2dec else f"{tv:.1f}"
            if tv < 10.0:
                return f"{tv:.1f}"
            return f"{int(round(tv))}"

        ax_fp.xaxis.set_major_locator(FixedLocator(ticks))
        ax_fp.xaxis.set_major_formatter(FixedFormatter([_fmt_log_tick(t) for t in ticks]))
        ax_fp.minorticks_off()
    else:
        if panel.get("xlim") and len(panel["xlim"]) == 2:
            x_min, x_max = float(panel["xlim"][0]), float(panel["xlim"][1])
        else:
            raw_lo = min(all_pts)
            raw_hi = max(all_pts)
            span = max(0.5, raw_hi - raw_lo)
            x_min = raw_lo - span * 0.12
            x_max = raw_hi + span * 0.12
        ax_fp.set_xlim(x_min, x_max)
        ax_fp.locator_params(axis="x", nbins=4 if compact else 5)

    ax_fp.tick_params(axis="x", labelsize=max(5.8, fs_row - 0.35), colors=ink, length=3.0, pad=2.5)

    # 三线表顶部粗线与表头下细线
    y_header_bottom = -0.62
    ax_tbl.plot([0.004, 0.996], [-1.75, -1.75], color=ink, linewidth=1.35, zorder=3)
    ax_tbl.plot([0.004, 0.996], [y_header_bottom, y_header_bottom], color=ink, linewidth=0.75, zorder=3)

    # 表头文字
    ax_tbl.text(x_study, -1.18, _sanitize(panel.get("study_header") or "Study"), ha="left", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    if has_counts:
        ax_tbl.text(x_ev_t, -1.18, _sanitize(panel.get("treatment_header") or "Treat\n(e/N)"), ha="right", va="center", fontsize=fs_hdr * 0.90, fontweight="bold", color=ink)
        ax_tbl.text(x_ev_c, -1.18, _sanitize(panel.get("control_header") or "Ctrl\n(e/N)"), ha="right", va="center", fontsize=fs_hdr * 0.90, fontweight="bold", color=ink)
    ax_tbl.text(fp_x0 + fp_w / 2.0, -1.18, _sanitize(f"{effect_measure} ({ci_pct_lbl}% CI)"), ha="center", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    ax_tbl.text(x_ci_r, -1.18, _sanitize(f"{effect_measure} [{ci_pct_lbl}% CI]"), ha="right", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    ax_tbl.text(x_wt_r, -1.18, wt_hdr_lbl, ha="right", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)

    # 零效应竖直虚线与总体合并效应参考线：严格截断于表头底横线正下方，绝不穿透表头文字
    y_ref_top = y_header_bottom + 0.04  # 注意 y 轴反向，+0.04 位于表头底横线正下方
    ax_fp.plot([null_val, null_val], [y_ref_top, y_lim_bot], color=rule_col, linestyle="--", linewidth=0.95, zorder=1, clip_on=True)
    overall_ref = meta["overall"]["effect"]
    if x_min < overall_ref < x_max:
        ax_fp.plot([overall_ref, overall_ref], [y_ref_top, y_lim_bot], color=c_acc, linestyle=":", linewidth=0.85, alpha=0.82, zorder=1, clip_on=True)

    # 绘制每一行
    study_row_counter = 0
    first_overall_y: float | None = None
    for row_idx, r in enumerate(rows):
        rk = r["kind"]
        if rk == "study":
            st = r["data"]
            if study_row_counter % 2 == 1:
                ax_tbl.axhspan(row_idx - 0.48, row_idx + 0.48, xmin=0.004, xmax=0.996, color=zebra_bg, alpha=0.62, zorder=0)
            study_row_counter += 1

            indent = "  " if subgroups else ""
            study_lbl = _clip_study_label(f"{indent}{st['study']}", fs_row)
            ax_tbl.text(x_study, row_idx, study_lbl, ha="left", va="center", fontsize=fs_row, color=ink, zorder=2)
            if has_counts:
                t_str = f"{st['events_t']}/{st['total_t']}" if st["events_t"] is not None else "—"
                c_str = f"{st['events_c']}/{st['total_c']}" if st["events_c"] is not None else "—"
                ax_tbl.text(x_ev_t, row_idx, t_str, ha="right", va="center", fontsize=fs_row * 0.92, color=sec, zorder=2)
                ax_tbl.text(x_ev_c, row_idx, c_str, ha="right", va="center", fontsize=fs_row * 0.92, color=sec, zorder=2)
            ci_txt = f"{_fmt_eff(st['effect'])} [{_fmt_eff(st['ci_low'])}, {_fmt_eff(st['ci_high'])}]"
            ax_tbl.text(x_ci_r, row_idx, ci_txt, ha="right", va="center", fontsize=fs_row, color=ink, zorder=2)
            ax_tbl.text(x_wt_r, row_idx, f"{st['weight_pct']:.1f}%", ha="right", va="center", fontsize=fs_row, color=sec, zorder=2)

            # 森林图误差须（严格裁剪在 [x_min, x_max] 内，超界时绘制外指小箭头）
            lo_v, hi_v, est_v = st["ci_low"], st["ci_high"], st["effect"]
            lo_clamped = max(lo_v, x_min)
            hi_clamped = min(hi_v, x_max)
            ax_fp.plot([lo_clamped, hi_clamped], [row_idx, row_idx], color=c_pri, linewidth=1.20 if compact else 1.25, solid_capstyle="round", zorder=3, clip_on=True)
            if lo_v < x_min:
                ax_fp.annotate(
                    "",
                    xy=(x_min, row_idx),
                    xytext=(lo_clamped * (1.12 if is_ratio else 1.0) + (0.0 if is_ratio else (x_max - x_min) * 0.04), row_idx),
                    arrowprops={"arrowstyle": "-|>,head_length=0.35,head_width=0.18", "color": c_pri, "lw": 1.1},
                    zorder=4,
                    annotation_clip=True,
                )
            if hi_v > x_max:
                ax_fp.annotate(
                    "",
                    xy=(x_max, row_idx),
                    xytext=(hi_clamped / (1.12 if is_ratio else 1.0) - (0.0 if is_ratio else (x_max - x_min) * 0.04), row_idx),
                    arrowprops={"arrowstyle": "-|>,head_length=0.35,head_width=0.18", "color": c_pri, "lw": 1.1},
                    zorder=4,
                    annotation_clip=True,
                )
            # 权重比例缩放实心方块（面积与权重成正比）
            if x_min <= est_v <= x_max:
                sq_area = max(12.0, min(85.0 if compact else 115.0, 12.0 + st["weight_pct"] * (1.8 if compact else 2.4)))
                ax_fp.scatter([est_v], [row_idx], marker="s", s=sq_area, color=c_pri, edgecolors="#FFFFFF", linewidths=0.45, zorder=4, clip_on=True)

        elif rk == "subgroup_header":
            sg_hdr_lbl = _clip_study_label(r["label"], fs_row, bold=True, max_w=span_label_max_w)
            ax_tbl.text(x_study, row_idx, sg_hdr_lbl, ha="left", va="center", fontsize=fs_row, fontweight="bold", color=c_pri, zorder=2)

        elif rk in ("subgroup_summary", "overall_fixed", "overall_random"):
            is_overall = rk in ("overall_fixed", "overall_random")
            if is_overall and first_overall_y is None:
                first_overall_y = row_idx - 0.52
                ax_tbl.plot([0.004, 0.996], [first_overall_y, first_overall_y], color=rule_col, linewidth=0.75, zorder=3)

            d_col = c_sub if rk == "subgroup_summary" else (c_pri if rk == "overall_fixed" else c_acc)
            sum_lbl = _clip_study_label(r["label"], fs_row, bold=True, max_w=span_label_max_w)
            ax_tbl.text(
                x_study,
                row_idx,
                sum_lbl,
                ha="left",
                va="center",
                fontsize=fs_row,
                fontweight="bold",
                color=d_col if is_overall else ink,
                zorder=2,
            )
            ci_txt = f"{_fmt_eff(r['effect'])} [{_fmt_eff(r['ci_low'])}, {_fmt_eff(r['ci_high'])}]"
            ax_tbl.text(x_ci_r, row_idx, ci_txt, ha="right", va="center", fontsize=fs_row, fontweight="bold", color=ink, zorder=2)
            ax_tbl.text(x_wt_r, row_idx, f"{r['weight_pct']:.1f}%", ha="right", va="center", fontsize=fs_row, fontweight="bold", color=ink, zorder=2)

            # 经典高质感合并菱形 Diamond
            lo_d = max(r["ci_low"], x_min)
            hi_d = min(r["ci_high"], x_max)
            est_d = min(max(r["effect"], x_min), x_max)
            dh = 0.28 if is_overall else 0.23
            diamond = Polygon(
                [(lo_d, row_idx), (est_d, row_idx - dh), (hi_d, row_idx), (est_d, row_idx + dh)],
                closed=True,
                facecolor=d_col,
                edgecolor=ink,
                linewidth=0.65,
                alpha=0.92,
                zorder=5,
                clip_on=True,
            )
            ax_fp.add_patch(diamond)

            # 可选 95% 预测区间水平须
            if r.get("pi"):
                pi_lo = max(r["pi"]["low"], x_min)
                pi_hi = min(r["pi"]["high"], x_max)
                ax_fp.plot([pi_lo, pi_hi], [row_idx + dh + 0.10, row_idx + dh + 0.10], color=d_col, linewidth=1.1, linestyle="--", alpha=0.85, zorder=4, clip_on=True)

    # 三线表底部粗线（仅覆盖非森林图区，避免与 ax_fp 底轴重复）
    ax_tbl.plot([0.004, fp_x0 - 0.006], [n_rows - 0.35, n_rows - 0.35], color=ink, linewidth=1.1, zorder=3)
    ax_tbl.plot([fp_x0 + fp_w + 0.006, 0.996], [n_rows - 0.35, n_rows - 0.35], color=ink, linewidth=1.1, zorder=3)

    # 森林图 x 轴下方双向提示语（严格对齐零效应线两侧，与刻度及异质性脚注零碰撞）
    if is_ratio:
        null_frac = (math.log(null_val) - math.log(x_min)) / max(1e-9, math.log(x_max) - math.log(x_min))
    else:
        null_frac = (null_val - x_min) / max(1e-9, x_max - x_min)
    null_frac = min(0.80, max(0.20, null_frac))
    null_ax_x = fp_x0 + fp_w * null_frac

    fav_left = str(panel.get("favours_left") or "Favours Treatment")
    fav_right = str(panel.get("favours_right") or "Favours Control")
    fav_fs = max(5.6, fs_row - 0.35)
    ax.text(null_ax_x - 0.012, y_fav, _sanitize(f"← {fav_left}"), ha="right", va="center", fontsize=fav_fs, fontweight="bold", color=c_pri)
    ax.text(null_ax_x + 0.012, y_fav, _sanitize(f"{fav_right} →"), ha="left", va="center", fontsize=fav_fs, fontweight="bold", color=sec)

    # 底部异质性与总效应统计脚注栏（已按面板宽度折行并限宽）
    ax.text(
        0.006 if compact else 0.015,
        y_foot,
        "\n".join(foot_lines),
        ha="left",
        va="bottom",
        fontsize=foot_fs,
        linespacing=1.28,
        color=sec,
    )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": meta,
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_chord_circos(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 pyCirclize 的纯 Matplotlib 单 ax 环形弦图（支持 matrix+labels 或 flows 两种输入）。"""
    from matplotlib.patches import PathPatch, Wedge
    from matplotlib.path import Path as MplPath

    raw_matrix = panel.get("matrix")
    raw_flows = panel.get("flows") or panel.get("links")
    labels_in = panel.get("labels")
    groups_in = panel.get("groups")

    if raw_matrix is not None:
        mat = np.asarray(raw_matrix, dtype=float)
        if mat.ndim != 2 or mat.shape[0] != mat.shape[1] or mat.shape[0] < 2:
            raise ValueError("chord_circos 的 matrix 必须为至少 2×2 的方阵")
        if np.any(~np.isfinite(mat)) or np.any(mat < 0):
            raise ValueError("chord_circos 的 matrix 元素必须为非负有限数值")
        n_nodes = int(mat.shape[0])
        if labels_in is not None:
            if len(labels_in) != n_nodes:
                raise ValueError(f"chord_circos 的 labels 长度 ({len(labels_in)}) 与 matrix 维度 ({n_nodes}) 不一致")
            labels = [str(x) for x in labels_in]
        else:
            labels = [f"Node {i + 1}" for i in range(n_nodes)]
    elif raw_flows is not None:
        if not isinstance(raw_flows, list) or len(raw_flows) == 0:
            raise ValueError("chord_circos 需要非空的 flows 列表或 matrix")
        node_order: list[str] = []
        node_idx: dict[str, int] = {}
        parsed_flows: list[tuple[int, int, float]] = []
        for item in raw_flows:
            if not isinstance(item, dict):
                continue
            src = str(item.get("source", "")).strip()
            dst = str(item.get("target", "")).strip()
            try:
                val = float(item.get("value", 0.0))
            except (TypeError, ValueError):
                continue
            if not src or not dst or not math.isfinite(val) or val <= 0:
                continue
            if src not in node_idx:
                node_idx[src] = len(node_order)
                node_order.append(src)
            if dst not in node_idx:
                node_idx[dst] = len(node_order)
                node_order.append(dst)
            parsed_flows.append((node_idx[src], node_idx[dst], val))
        if len(node_order) < 2 or not parsed_flows:
            raise ValueError("chord_circos 的 flows 至少需要 2 个不同节点与正流量边")
        labels = node_order
        n_nodes = len(labels)
        mat = np.zeros((n_nodes, n_nodes), dtype=float)
        for s_i, t_i, v in parsed_flows:
            mat[s_i, t_i] += v
    else:
        raise ValueError("chord_circos 需要提供 matrix+labels 或 flows 参数")

    total_mat = float(np.sum(mat))
    if total_mat <= 0:
        raise ValueError("chord_circos 流量矩阵总和必须大于 0")

    is_symmetric = bool(np.allclose(mat, mat.T, atol=1e-9))

    # 收集弦边列表：(src, dst, val)
    chords: list[tuple[int, int, float]] = []
    if is_symmetric:
        for i in range(n_nodes):
            for j in range(i, n_nodes):
                if mat[i, j] > 0:
                    chords.append((i, j, float(mat[i, j])))
        node_totals = np.sum(mat, axis=1).astype(float)
    else:
        for i in range(n_nodes):
            for j in range(n_nodes):
                if mat[i, j] > 0:
                    chords.append((i, j, float(mat[i, j])))
        node_totals = (np.sum(mat, axis=1) + np.sum(mat, axis=0)).astype(float)

    # 节点容量：保证所有出现在标签中的节点至少有微小可见扇区
    cap_totals = np.where(node_totals > 0, node_totals, total_mat * 0.01)
    cap_sum = float(np.sum(cap_totals))

    gap_deg = float(panel.get("gap_deg", 4.5))
    max_total_gap = 120.0
    if gap_deg * n_nodes > max_total_gap:
        gap_deg = max_total_gap / n_nodes
    avail_deg = 360.0 - gap_deg * n_nodes

    # 分配节点配色（若指定 groups，同组共享色板主色）
    node_colors: list[str] = []
    if isinstance(groups_in, list) and len(groups_in) == n_nodes:
        uniq_groups: list[str] = []
        for g in groups_in:
            gs = str(g)
            if gs not in uniq_groups:
                uniq_groups.append(gs)
        g_color_map = {g: colors[idx % len(colors)] for idx, g in enumerate(uniq_groups)}
        node_colors = [g_color_map[str(g)] for g in groups_in]
    else:
        node_colors = [colors[i % len(colors)] for i in range(n_nodes)]

    # 从 90° 逆时针分配外圈扇区角度
    start_deg = float(panel.get("start_angle", 90.0))
    sector_spans: list[tuple[float, float]] = []
    cur_deg = start_deg
    for i in range(n_nodes):
        span = avail_deg * (float(cap_totals[i]) / cap_sum)
        sector_spans.append((cur_deg, cur_deg + span))
        cur_deg += span + gap_deg

    ax.axis("off")
    ax.set_aspect("equal")
    ax.set_xlim(-1.58, 1.58)
    ax.set_ylim(-1.32, 1.32)

    r_outer = 0.98
    r_inner = 0.88
    r_chord = 0.868
    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")

    # 绘制外圈扇区 + 易读外圈标签（节点 <= 14 采用水平排布，彻底消除 -90° 贴底与歪头阅读）
    show_totals = bool(panel.get("show_totals", True))
    for i in range(n_nodes):
        t0, t1 = sector_spans[i]
        col = node_colors[i]
        wedge = Wedge(
            (0.0, 0.0),
            r_outer,
            t0,
            t1,
            width=(r_outer - r_inner),
            facecolor=col,
            edgecolor="#FFFFFF",
            linewidth=0.9,
            zorder=4,
        )
        ax.add_patch(wedge)

        mid_deg = 0.5 * (t0 + t1)
        mid_norm = mid_deg % 360.0
        mid_rad = math.radians(mid_deg)
        cos_t = math.cos(mid_rad)
        sin_t = math.sin(mid_rad)
        lx = 1.07 * cos_t
        ly = 1.07 * sin_t
        lbl_txt = _sanitize(labels[i])
        if show_totals:
            lbl_txt = f"{lbl_txt} ({_format_compact_num(float(node_totals[i]))})"
        if n_nodes <= 14:
            rot = 0.0
            if cos_t >= 0.25:
                ha, va = "left", "center"
            elif cos_t <= -0.25:
                ha, va = "right", "center"
            elif sin_t > 0.0:
                ha, va = "center", "bottom"
            else:
                ha, va = "center", "top"
            ax.text(
                lx,
                ly,
                lbl_txt,
                rotation=rot,
                ha=ha,
                va=va,
                fontsize=8.2,
                fontweight="bold",
                color=ink,
                zorder=5,
            )
        else:
            if 90.0 < mid_norm < 270.0:
                rot = mid_norm - 180.0
                ha = "right"
            else:
                rot = mid_norm
                ha = "left"
            ax.text(
                lx,
                ly,
                lbl_txt,
                rotation=rot,
                rotation_mode="anchor",
                ha=ha,
                va="center",
                fontsize=8.0,
                fontweight="bold",
                color=ink,
                zorder=5,
            )

    # 为每个扇区按相对角序分配子弧段，避免弦带互相拧死
    node_incident: list[list[tuple[int, int, float, int]]] = [[] for _ in range(n_nodes)]
    for c_idx, (s_i, t_i, val) in enumerate(chords):
        node_incident[s_i].append((c_idx, t_i, val, 0))  # 0 = source side
        if s_i != t_i:
            node_incident[t_i].append((c_idx, s_i, val, 1))  # 1 = target side

    sub_arcs: dict[tuple[int, int], tuple[float, float]] = {}
    for i in range(n_nodes):
        t0, t1 = sector_spans[i]
        span = t1 - t0
        inc = node_incident[i]
        if not inc:
            continue
        # 按对端节点在逆时针方向上的相对位置倒序排列，并按 side 破平局，
        # 确保任意一对双向弦 (i->j) 与 (j->i) 在两端呈镜像嵌套排列，彻底消除 X 交叉！
        inc.sort(key=lambda item: (((item[1] - i) % n_nodes), item[3]), reverse=True)
        tot_inc = sum(item[2] for item in inc)
        cur = t0
        for c_idx, _other, val, side in inc:
            d_ang = span * (val / tot_inc) if tot_inc > 0 else 0.0
            sub_arcs[(c_idx, side)] = (cur, cur + d_ang)
            cur += d_ang

    def _arc_points(a0_deg: float, a1_deg: float, radius: float, steps: int = 16) -> list[tuple[float, float]]:
        angles = np.linspace(math.radians(a0_deg), math.radians(a1_deg), max(2, steps))
        return [(radius * float(math.cos(a)), radius * float(math.sin(a))) for a in angles]

    # 按流量从小到大绘制，使主流量弦带位于上层更清晰
    chord_order = sorted(range(len(chords)), key=lambda idx: chords[idx][2])
    for c_idx in chord_order:
        s_i, t_i, val = chords[c_idx]
        a0, a1 = sub_arcs[(c_idx, 0)]
        if s_i == t_i:
            # 自环：在扇区内分前后两半弧，经原点控制点弯曲回连
            mid_a = 0.5 * (a0 + a1)
            b0, b1 = mid_a, a1
            a1 = mid_a
        else:
            b0, b1 = sub_arcs[(c_idx, 1)]

        src_pts = _arc_points(a0, a1, r_chord, steps=max(4, int(abs(a1 - a0) / 2.0) + 2))
        dst_pts = _arc_points(b0, b1, r_chord, steps=max(4, int(abs(b1 - b0) / 2.0) + 2))

        # 按每条边自身角距独立计算径向控制点收缩比例：短弦贴近外缘无尖角，长弦优雅饱满无沙漏腰
        def _edge_ctrl_scale(ang_u_deg: float, ang_v_deg: float) -> float:
            du = abs((math.radians(ang_u_deg - ang_v_deg) + math.pi) % (2.0 * math.pi) - math.pi)
            return max(0.30, 0.84 - 0.54 * (du / math.pi))

        cs_1 = _edge_ctrl_scale(a1, b0)
        cs_2 = _edge_ctrl_scale(b1, a0)

        p_s0 = src_pts[0]
        p_s1 = src_pts[-1]
        p_t0 = dst_pts[0]
        p_t1 = dst_pts[-1]
        c1 = (cs_1 * p_s1[0], cs_1 * p_s1[1])
        c2 = (cs_1 * p_t0[0], cs_1 * p_t0[1])
        c3 = (cs_2 * p_t1[0], cs_2 * p_t1[1])
        c4 = (cs_2 * p_s0[0], cs_2 * p_s0[1])

        verts: list[tuple[float, float]] = []
        codes: list[int] = []
        # (a) 源弧逆时针 s0 -> s1
        verts.append(p_s0)
        codes.append(MplPath.MOVETO)
        for pt in src_pts[1:]:
            verts.append(pt)
            codes.append(MplPath.LINETO)
        # (b) 三次贝塞尔曲线 s1 -> t0
        verts.extend([c1, c2, p_t0])
        codes.extend([MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4])
        # (c) 目标弧逆时针 t0 -> t1
        for pt in dst_pts[1:]:
            verts.append(pt)
            codes.append(MplPath.LINETO)
        # (d) 三次贝塞尔曲线 t1 -> s0
        verts.extend([c3, c4, p_s0])
        codes.extend([MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4])
        verts.append(p_s0)
        codes.append(MplPath.CLOSEPOLY)

        patch = PathPatch(
            MplPath(verts, codes),
            facecolor=node_colors[s_i],
            edgecolor="#FFFFFF",
            linewidth=0.45,
            alpha=0.52,
            zorder=2,
        )
        ax.add_patch(patch)

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "chord_circos",
            "n_nodes": n_nodes,
            "n_chords": len(chords),
            "symmetric": is_symmetric,
            "total_flow": float(sum(v for _, _, v in chords)),
            "node_totals": {labels[i]: float(node_totals[i]) for i in range(n_nodes)},
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _chr_sort_key(chr_label: str) -> tuple[int, int, str]:
    clean = re.sub(r"^chr", "", str(chr_label).strip(), flags=re.IGNORECASE).upper()
    if clean.isdigit():
        return (0, int(clean), clean)
    special = {"X": 23, "Y": 24, "XY": 25, "M": 26, "MT": 26}
    if clean in special:
        return (1, special[clean], clean)
    return (2, 0, clean)


def _draw_manhattan_qq(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 GWAS / 多组学曼哈顿图 + 右上角内嵌 λ_GC QQ 子图（单 ax 兼容）。"""
    raw_points = panel.get("points")
    records: list[tuple[str, float, float, str]] = []
    if raw_points is not None:
        if not isinstance(raw_points, list) or len(raw_points) == 0:
            raise ValueError("manhattan_qq 的 points 不能为空")
        for pt in raw_points:
            if not isinstance(pt, dict):
                continue
            ch = str(pt.get("chr", pt.get("chromosome", ""))).strip()
            try:
                pos = float(pt.get("pos", pt.get("position", 0.0)))
                pv = float(pt.get("p", pt.get("pvalue", 1.0)))
            except (TypeError, ValueError):
                continue
            if not ch or not math.isfinite(pos) or not math.isfinite(pv) or pv <= 0.0 or pv > 1.0:
                continue
            lbl = str(pt.get("label", pt.get("gene", pt.get("snp", ""))) or "").strip()
            records.append((ch, pos, pv, lbl))
    else:
        chrs = panel.get("chromosomes") or []
        poss = panel.get("positions") or []
        pvs = panel.get("pvalues") or []
        lbls = panel.get("labels") or [""] * len(pvs)
        if not chrs or not (len(chrs) == len(poss) == len(pvs)):
            raise ValueError("manhattan_qq 需要非空且等长的 chromosomes / positions / pvalues，或 points 列表")
        for idx in range(len(pvs)):
            ch = str(chrs[idx]).strip()
            try:
                pos = float(poss[idx])
                pv = float(pvs[idx])
            except (TypeError, ValueError):
                continue
            if not ch or not math.isfinite(pos) or not math.isfinite(pv) or pv <= 0.0 or pv > 1.0:
                continue
            lbl = str(lbls[idx] or "").strip() if idx < len(lbls) else ""
            records.append((ch, pos, pv, lbl))

    if len(records) < 3:
        raise ValueError("manhattan_qq 至少需要 3 个有效位点（含染色体、位置与 (0, 1] 区间内的 p 值）")

    top_n = max(0, int(panel.get("top_n", 5)))
    gw_thr = float(panel.get("gw_threshold", 5e-8))
    sug_thr = float(panel.get("suggestive_threshold", 1e-5))
    gw_y = -math.log10(max(gw_thr, 1e-300))
    sug_y = -math.log10(max(sug_thr, 1e-300))

    # 按染色体自然序分组并累加物理坐标
    by_chr: dict[str, list[tuple[float, float, str]]] = {}
    for ch, pos, pv, lbl in records:
        by_chr.setdefault(ch, []).append((pos, pv, lbl))
    chr_order = sorted(by_chr.keys(), key=_chr_sort_key)

    chr_spans: list[float] = []
    for ch in chr_order:
        ps = [r[0] for r in by_chr[ch]]
        chr_spans.append(max(ps) - min(ps))
    total_raw_span = max(sum(chr_spans), 1.0)
    chr_gap = max(total_raw_span * 0.018, 1.0)

    cum_x = 0.0
    chr_centers: list[float] = []
    chr_clean_labels: list[str] = []
    all_x: list[float] = []
    all_y: list[float] = []
    all_p: list[float] = []
    all_lbl: list[str] = []
    all_chr_idx: list[int] = []

    for c_idx, ch in enumerate(chr_order):
        pts = sorted(by_chr[ch], key=lambda item: item[0])
        min_pos = pts[0][0]
        max_pos = pts[-1][0]
        span = max(max_pos - min_pos, 1.0)
        xs_chr: list[float] = []
        for pos, pv, lbl in pts:
            xv = cum_x + (pos - min_pos)
            yv = -math.log10(max(pv, 1e-300))
            xs_chr.append(xv)
            all_x.append(xv)
            all_y.append(yv)
            all_p.append(pv)
            all_lbl.append(lbl)
            all_chr_idx.append(c_idx)
        chr_centers.append(0.5 * (xs_chr[0] + xs_chr[-1]))
        chr_clean_labels.append(re.sub(r"^chr", "", ch, flags=re.IGNORECASE))
        cum_x += span + chr_gap

    x_arr = np.asarray(all_x, dtype=float)
    y_arr = np.asarray(all_y, dtype=float)
    p_arr = np.asarray(all_p, dtype=float)
    c_idx_arr = np.asarray(all_chr_idx, dtype=int)

    x_max = float(np.max(x_arr)) if x_arr.size else 1.0
    x_pad = max(x_max * 0.025, 0.5)
    y_peak = max(float(np.max(y_arr)), gw_y)
    y_top = y_peak * 1.18 + 0.5

    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")
    bg = theme.get("bg", "#FFFFFF")
    c_even = colors[0]
    c_odd = colors[1] if len(colors) > 1 else "#64748B"
    c_hit = "#C0392B"

    # 单 ax 物理隔离左右双联子轴：左 Manhattan（67%）+ 右独立 QQ（19%），永不遮挡任意显著峰
    ax.axis("off")
    mht_ax = ax.inset_axes([0.06, 0.14, 0.67, 0.76])
    qq_ax = ax.inset_axes([0.79, 0.18, 0.19, 0.68])

    # 分染色体双色交替散点
    for c_idx in range(len(chr_order)):
        mask = c_idx_arr == c_idx
        mht_ax.scatter(
            x_arr[mask],
            y_arr[mask],
            s=11,
            color=(c_even if c_idx % 2 == 0 else c_odd),
            alpha=0.82,
            edgecolors="none",
            zorder=2,
        )

    # 显著与提示参考线
    mht_ax.axhline(gw_y, color="#C0392B", linestyle="--", linewidth=1.0, alpha=0.85, zorder=3)
    mht_ax.axhline(sug_y, color="#5B7B9A", linestyle=":", linewidth=0.95, alpha=0.82, zorder=3)
    mht_ax.text(
        -x_pad * 0.4,
        gw_y + y_top * 0.015,
        r"$5\times 10^{-8}$",
        fontsize=7.2,
        color="#C0392B",
        ha="left",
        va="bottom",
        zorder=4,
    )
    mht_ax.text(
        -x_pad * 0.4,
        sug_y + y_top * 0.012,
        r"$1\times 10^{-5}$",
        fontsize=7.0,
        color="#5B7B9A",
        ha="left",
        va="bottom",
        zorder=4,
    )

    # 显著位点加亮 + 贪心防重叠标签标注
    gw_mask = p_arr <= gw_thr
    sug_mask = p_arr <= sug_thr
    n_gw = int(np.sum(gw_mask))
    n_sug = int(np.sum(sug_mask))

    if n_gw > 0:
        mht_ax.scatter(
            x_arr[gw_mask],
            y_arr[gw_mask],
            s=26,
            color=c_hit,
            edgecolors="#FFFFFF",
            linewidths=0.6,
            zorder=4,
        )

    sorted_indices = np.argsort(p_arr)
    top_hits_meta: list[dict[str, Any]] = []
    label_candidates: list[int] = []
    for idx in sorted_indices:
        i = int(idx)
        if len(top_hits_meta) < max(top_n, 5):
            top_hits_meta.append({
                "chr": chr_clean_labels[all_chr_idx[i]],
                "p": float(p_arr[i]),
                "neg_log10_p": float(y_arr[i]),
                "label": all_lbl[i],
            })
        if len(label_candidates) < top_n and (p_arr[i] <= sug_thr or len(label_candidates) < top_n):
            if all_lbl[i]:
                label_candidates.append(i)

    # 贪心边界框防重叠偏移（归一化坐标系 [0, 1]×[0, 1]）
    x_lo, x_hi = -x_pad, x_max + x_pad
    x_span = max(x_hi - x_lo, 1e-9)
    placed_boxes: list[tuple[float, float, float, float]] = []

    def _overlaps(box: tuple[float, float, float, float]) -> bool:
        bx0, by0, bx1, by1 = box
        for ox0, oy0, ox1, oy1 in placed_boxes:
            if not (bx1 < ox0 or bx0 > ox1 or by1 < oy0 or by0 > oy1):
                return True
        return False

    offsets_norm = [
        (0.0, 0.06),
        (-0.07, 0.08),
        (0.07, 0.08),
        (0.0, 0.12),
        (-0.12, 0.06),
        (0.12, 0.06),
        (-0.09, 0.14),
        (0.09, 0.14),
        (-0.16, 0.10),
    ]
    for i in label_candidates:
        px, py = float(x_arr[i]), float(y_arr[i])
        nx = (px - x_lo) / x_span
        ny = py / y_top
        txt = _sanitize(all_lbl[i])
        bw = min(0.18, max(0.065, 0.011 * len(txt) + 0.02))
        bh = 0.055
        chosen_nx, chosen_ny = nx, min(0.93, ny + 0.06)
        for dx, dy in offsets_norm:
            cx = min(max(nx + dx, bw * 0.55), 0.96 - bw * 0.55)
            cy = min(max(ny + dy, 0.08), 0.94)
            cand_box = (cx - bw * 0.5, cy - bh * 0.5, cx + bw * 0.5, cy + bh * 0.5)
            if not _overlaps(cand_box):
                chosen_nx, chosen_ny = cx, cy
                placed_boxes.append(cand_box)
                break
        else:
            placed_boxes.append((chosen_nx - bw * 0.5, chosen_ny - bh * 0.5, chosen_nx + bw * 0.5, chosen_ny + bh * 0.5))

        tx = x_lo + chosen_nx * x_span
        ty = chosen_ny * y_top
        is_ascii_gene = bool(txt) and all(ord(ch) < 128 for ch in txt)
        mht_ax.annotate(
            txt,
            xy=(px, py),
            xytext=(tx, ty),
            fontsize=7.5,
            fontweight="bold",
            fontstyle=("italic" if is_ascii_gene else "normal"),
            color=ink,
            ha="center",
            va="center",
            arrowprops={"arrowstyle": "-", "color": muted, "linewidth": 0.65, "shrinkA": 2, "shrinkB": 3},
            zorder=6,
        )

    mht_ax.set_xlim(x_lo, x_hi)
    mht_ax.set_ylim(0.0, y_top)
    mht_ax.set_xticks(chr_centers)
    mht_ax.set_xticklabels(chr_clean_labels, fontsize=7.4)
    mht_ax.set_xlabel(_sanitize(panel.get("xlabel", "Chromosome")), fontsize=9.0, color=ink)
    mht_ax.set_ylabel(_sanitize(panel.get("ylabel", r"$-\log_{10}(p)$")), fontsize=9.0, color=ink)
    mht_ax.spines["top"].set_visible(False)
    mht_ax.spines["right"].set_visible(False)
    mht_ax.grid(axis="y", linestyle="--", linewidth=0.5, alpha=0.35)

    # 右侧独立 QQ 面板 + λ_GC（X/Y 轴各自按实际极值 1.12 倍定界，45° 参考线止于 min(x_hi, y_hi)）
    p_sorted = np.sort(np.clip(p_arr, 1e-300, 1.0))
    n_var = int(p_sorted.size)
    obs_qq = -np.log10(p_sorted)
    exp_qq = -np.log10((np.arange(1, n_var + 1, dtype=float) - 0.5) / n_var)
    chi2_vals = sp_stats.chi2.ppf(1.0 - np.clip(p_arr, 1e-300, 1.0 - 1e-15), df=1)
    lambda_gc = float(np.median(chi2_vals) / 0.4549364)

    exp_max = float(np.max(exp_qq))
    obs_max = float(np.max(obs_qq))
    qq_x_hi = max(exp_max * 1.12, 2.5)
    qq_y_hi = max(obs_max * 1.12, 4.0)
    diag_hi = min(qq_x_hi, qq_y_hi)

    qq_ax.set_facecolor(bg)
    qq_ax.plot([0.0, diag_hi], [0.0, diag_hi], color="#C0392B", linestyle="--", linewidth=0.95, zorder=2)
    qq_ax.scatter(exp_qq, obs_qq, s=8, color=c_even, alpha=0.82, edgecolors="none", zorder=3)
    qq_ax.set_xlim(0.0, qq_x_hi)
    qq_ax.set_ylim(0.0, qq_y_hi)
    qq_ax.set_title("Q-Q Plot", fontsize=8.4, fontweight="bold", loc="left", pad=4, color=ink)
    qq_ax.set_xlabel("Expected", fontsize=7.2, labelpad=2.0, color=ink)
    qq_ax.set_ylabel("Observed", fontsize=7.2, labelpad=2.0, color=ink)
    qq_ax.tick_params(labelsize=6.5, length=2.4, pad=1.8)
    qq_ax.spines["top"].set_visible(False)
    qq_ax.spines["right"].set_visible(False)
    qq_ax.grid(True, linestyle="--", linewidth=0.45, alpha=0.30)
    qq_ax.text(
        0.05,
        0.94,
        f"$\\lambda_{{\\mathrm{{GC}}}} = {lambda_gc:.3f}$",
        transform=qq_ax.transAxes,
        fontsize=7.0,
        fontweight="bold",
        color=ink,
        ha="left",
        va="top",
        bbox={"boxstyle": "round,pad=0.20", "facecolor": bg, "edgecolor": "none", "alpha": 0.88},
    )

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "manhattan_qq",
            "n_variants": n_var,
            "n_chromosomes": len(chr_order),
            "n_gw_significant": n_gw,
            "n_suggestive": n_sug,
            "gw_threshold": gw_thr,
            "suggestive_threshold": sug_thr,
            "lambda_gc": lambda_gc,
            "top_hits": top_hits_meta,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_dca_calibration(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 dcurves 的临床预测模型校准曲线 + 决策曲线分析（DCA）双联图（单 ax 内嵌双子图）。"""
    raw_y = panel.get("y_true")
    raw_models = panel.get("models") or []
    if raw_y is None or not raw_models:
        raise ValueError("dca_calibration 需要非空的 y_true 与 models 列表")

    y_true = np.asarray(raw_y, dtype=float)
    if y_true.ndim != 1 or y_true.size < 10:
        raise ValueError("dca_calibration 的 y_true 至少需要 10 个有效样本")
    if not np.all(np.isin(y_true, [0.0, 1.0])):
        raise ValueError("dca_calibration 的 y_true 必须为 0/1 二分类结局")

    n_samples = int(y_true.size)
    prevalence = float(np.mean(y_true))
    n_bins = max(3, min(20, int(panel.get("n_bins", 10))))
    max_threshold = min(0.95, max(0.15, float(panel.get("max_threshold", 0.80))))

    parsed_models: list[tuple[str, np.ndarray, str]] = []
    for idx, m in enumerate(raw_models[:4]):
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or m.get("label") or f"Model {idx + 1}").strip()
        probs = np.asarray(m.get("y_prob", []), dtype=float)
        if probs.ndim != 1 or probs.size != n_samples or np.any(~np.isfinite(probs)):
            raise ValueError(f"dca_calibration 模型 {name!r} 的 y_prob 长度须与 y_true 一致且无 NaN")
        probs = np.clip(probs, 1e-6, 1.0 - 1e-6)
        col = str(m.get("color") or colors[idx % len(colors)])
        parsed_models.append((name, probs, col))

    if not parsed_models:
        raise ValueError("dca_calibration 至少需要 1 个有效预测模型")

    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")
    bg = theme.get("bg", "#FFFFFF")

    ax.axis("off")
    ax_cal = ax.inset_axes([0.06, 0.14, 0.40, 0.74])
    ax_dca = ax.inset_axes([0.56, 0.14, 0.41, 0.74])

    # 左子图：校准曲线 Calibration Curve
    ax_cal.plot([0.0, 1.0], [0.0, 1.0], color=muted, linestyle="--", linewidth=1.0, label="Ideal", zorder=2)

    pt_grid = np.linspace(0.0, max_threshold, 160)
    nb_all = prevalence - (1.0 - prevalence) * (pt_grid / (1.0 - pt_grid))
    nb_none = np.zeros_like(pt_grid)

    models_stats: list[dict[str, Any]] = []
    dca_curves: list[tuple[str, str, np.ndarray, float]] = []

    for m_idx, (m_name, y_prob, col) in enumerate(parsed_models):
        # 分位数分箱避免空箱
        quantiles = np.linspace(0.0, 1.0, n_bins + 1)
        edges = np.unique(np.quantile(y_prob, quantiles))
        if edges.size < 3:
            edges = np.linspace(0.0, 1.0, n_bins + 1)

        bin_pred: list[float] = []
        bin_obs: list[float] = []
        bin_se: list[float] = []
        bin_cnts: list[int] = []

        for b_i in range(len(edges) - 1):
            lo, hi = float(edges[b_i]), float(edges[b_i + 1])
            if b_i == len(edges) - 2:
                mask = (y_prob >= lo) & (y_prob <= hi)
            else:
                mask = (y_prob >= lo) & (y_prob < hi)
            cnt = int(np.sum(mask))
            if cnt == 0:
                continue
            mp = float(np.mean(y_prob[mask]))
            op = float(np.mean(y_true[mask]))
            se = math.sqrt(max(op * (1.0 - op), 0.0) / cnt)
            bin_pred.append(mp)
            bin_obs.append(op)
            bin_se.append(se)
            bin_cnts.append(cnt)

        brier = float(np.mean((y_prob - y_true) ** 2))
        ece = float(sum((c / n_samples) * abs(o - p) for c, o, p in zip(bin_cnts, bin_obs, bin_pred)))
        # 校准斜率（分箱加权线性斜率）
        if len(bin_pred) >= 2 and float(np.std(bin_pred)) > 1e-8:
            bp_arr = np.asarray(bin_pred, dtype=float)
            bo_arr = np.asarray(bin_obs, dtype=float)
            bw_arr = np.asarray(bin_cnts, dtype=float)
            cal_slope = float(np.polyfit(bp_arr, bo_arr, 1, w=np.sqrt(bw_arr))[0])
        else:
            cal_slope = 1.0

        ax_cal.errorbar(
            bin_pred,
            bin_obs,
            yerr=bin_se,
            fmt="-o",
            color=col,
            linewidth=1.5,
            markersize=4.5,
            capsize=2.2,
            elinewidth=0.9,
            label=f"{_sanitize(m_name)}\n  Brier={brier:.3f} · Slope={cal_slope:.2f} · ECE={ece:.3f}",
            zorder=3 + m_idx,
        )

        # 主模型底轴极低高度地毯线指示预测概率分布（y=0..0.035）
        if m_idx == 0:
            rug_pts = y_prob if y_prob.size <= 250 else np.quantile(y_prob, np.linspace(0.0, 1.0, 250))
            ax_cal.vlines(
                rug_pts,
                0.0,
                0.035,
                color=col,
                alpha=0.34,
                linewidth=0.65,
                zorder=2,
            )

        # 右子图：Vickers & Elkin 净获益公式
        nb_vals = np.empty_like(pt_grid)
        for t_i, pt in enumerate(pt_grid):
            pred_pos = y_prob >= pt
            tp = float(np.sum(pred_pos & (y_true == 1.0)))
            fp = float(np.sum(pred_pos & (y_true == 0.0)))
            nb_vals[t_i] = (tp / n_samples) - (fp / n_samples) * (pt / (1.0 - pt))

        baseline_nb = np.maximum(nb_all, nb_none)
        gain_score = float(np.mean(np.maximum(nb_vals - baseline_nb, 0.0)))
        max_nb = float(np.max(nb_vals))
        dca_curves.append((m_name, col, nb_vals, gain_score))

        models_stats.append({
            "name": m_name,
            "brier_score": brier,
            "ece": ece,
            "calibration_slope": cal_slope,
            "max_net_benefit": max_nb,
            "mean_net_benefit_gain": gain_score,
        })

    ax_cal.set_xlim(0.0, 1.0)
    ax_cal.set_ylim(0.0, 1.02)
    ax_cal.set_xlabel("Mean Predicted Probability", fontsize=8.5, color=ink)
    ax_cal.set_ylabel("Observed Event Rate", fontsize=8.5, color=ink)
    ax_cal.set_title("Calibration Curve", fontsize=9.3, fontweight="bold", loc="left", pad=5, color=ink)
    ax_cal.text(-0.14, 1.06, "a", transform=ax_cal.transAxes, fontsize=10.5, fontweight="bold", color=ink, ha="left", va="bottom")
    ax_cal.text(0.98, 0.055, "Error bars: ±1 SE", transform=ax_cal.transAxes, fontsize=6.8, color=muted, ha="right", va="bottom")
    ax_cal.spines["top"].set_visible(False)
    ax_cal.spines["right"].set_visible(False)
    ax_cal.grid(True, linestyle="--", linewidth=0.45, alpha=0.35)
    ax_cal.tick_params(labelsize=7.5)
    ax_cal.legend(
        loc="upper left",
        fontsize=6.6,
        frameon=True,
        facecolor=bg,
        framealpha=0.92,
        edgecolor="#E5E7EB",
        handlelength=1.4,
        borderpad=0.35,
        labelspacing=0.38,
    )

    # 绘制右子图 DCA
    ax_dca.plot(pt_grid, nb_all, color=muted, linestyle="-.", linewidth=1.1, label="Treat All", zorder=2)
    ax_dca.plot(pt_grid, nb_none, color=ink, linestyle="--", linewidth=1.0, label="Treat None", zorder=2)

    best_idx = max(range(len(dca_curves)), key=lambda idx: dca_curves[idx][3])
    for m_idx, (m_name, col, nb_vals, _gain) in enumerate(dca_curves):
        ax_dca.plot(
            pt_grid,
            nb_vals,
            color=col,
            linewidth=1.65 if m_idx == best_idx else 1.35,
            label=_sanitize(m_name),
            zorder=3 + m_idx,
        )

    best_name, best_col, best_nb, _ = dca_curves[best_idx]
    baseline_nb = np.maximum(nb_all, nb_none)
    ax_dca.fill_between(
        pt_grid,
        baseline_nb,
        best_nb,
        where=(best_nb > baseline_nb),
        color=best_col,
        alpha=0.10,
        interpolate=True,
        zorder=1,
    )

    dca_ymax = max(prevalence * 1.15, 0.10)
    ax_dca.set_xlim(0.0, max_threshold)
    ax_dca.set_ylim(-0.05, dca_ymax)
    ax_dca.set_xlabel("Threshold Probability", fontsize=8.5, color=ink)
    ax_dca.set_ylabel("Net Benefit", fontsize=8.5, color=ink)
    ax_dca.set_title("Decision Curve Analysis (DCA)", fontsize=9.3, fontweight="bold", loc="left", pad=5, color=ink)
    ax_dca.text(-0.14, 1.06, "b", transform=ax_dca.transAxes, fontsize=10.5, fontweight="bold", color=ink, ha="left", va="bottom")
    ax_dca.spines["top"].set_visible(False)
    ax_dca.spines["right"].set_visible(False)
    ax_dca.grid(True, linestyle="--", linewidth=0.45, alpha=0.35)
    ax_dca.tick_params(labelsize=7.5)
    ax_dca.legend(loc="upper right", fontsize=6.9, frameon=True, facecolor=bg, framealpha=0.90, edgecolor="#E5E7EB")

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "dca_calibration",
            "n_samples": n_samples,
            "prevalence": prevalence,
            "n_bins": n_bins,
            "max_threshold": max_threshold,
            "best_model": best_name,
            "models": models_stats,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _build_sequential_academic_cmap(low_hex: str, mid_hex: str, high_hex: str):
    """构建学术低饱和顺序色图（浅暖纸白 — 柔和过渡 — 深青/暖赤陶），杜绝 rainbow/jet。"""
    from matplotlib.colors import LinearSegmentedColormap

    def _to_unit(hx: str, fb: str) -> tuple[float, float, float]:
        r, g, b = palette._parse_hex(hx, fallback=fb)
        return (r / 255.0, g / 255.0, b / 255.0)

    c0 = _to_unit(low_hex, "F5F3EE")
    c1 = _to_unit(mid_hex, "C97B5A")
    c2 = _to_unit(high_hex, "7D241C")
    return LinearSegmentedColormap.from_list("yf_academic_seq", [c0, c1, c2], N=256)


def _draw_dotplot_sc(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """Scanpy/Seurat 级单细胞标志基因气泡点图（单 ax 内置双图例 + 基因通路分组色带与括号）。"""
    from matplotlib.colors import Normalize
    from matplotlib.patches import Rectangle

    cell_types_in = panel.get("cell_types") or panel.get("groups")
    genes_in = panel.get("genes") or panel.get("markers")
    raw_pct = panel.get("pct_expressed")
    raw_expr = panel.get("mean_expression")
    if not cell_types_in or not genes_in or raw_pct is None or raw_expr is None:
        raise ValueError("dotplot_sc 需要提供 cell_types、genes、pct_expressed 与 mean_expression")

    cell_types = [str(c) for c in cell_types_in]
    genes = [str(g) for g in genes_in]
    transpose = bool(panel.get("transpose", False))

    pct_mat = np.asarray(raw_pct, dtype=float)
    expr_mat = np.asarray(raw_expr, dtype=float)
    if pct_mat.ndim != 2 or expr_mat.ndim != 2:
        raise ValueError("dotplot_sc 的 pct_expressed 与 mean_expression 必须为二维矩阵")
    if pct_mat.shape != expr_mat.shape:
        raise ValueError(f"dotplot_sc 矩阵维度不一致：pct={pct_mat.shape}, expr={expr_mat.shape}")

    expected_shape = (len(cell_types), len(genes))
    if pct_mat.shape == (len(genes), len(cell_types)) and len(cell_types) != len(genes) and transpose:
        pct_mat = pct_mat.T
        expr_mat = expr_mat.T
    if pct_mat.shape != expected_shape:
        raise ValueError(
            f"dotplot_sc 矩阵维度 {pct_mat.shape} 与 (cell_types={len(cell_types)}, genes={len(genes)}) 不匹配"
        )
    if np.any(~np.isfinite(pct_mat)) or np.any(~np.isfinite(expr_mat)):
        raise ValueError("dotplot_sc 矩阵元素必须为有限数值")

    # 自动识别 0-1 或 0-100 表达比例并归一化至 [0, 100]
    pct_max_raw = float(np.max(pct_mat))
    if 0.0 <= float(np.min(pct_mat)) and pct_max_raw <= 1.0 + 1e-9:
        pct_mat = pct_mat * 100.0
    pct_mat = np.clip(pct_mat, 0.0, 100.0)

    # 可选按基因 Z-score 标准化
    is_zscore = bool(panel.get("z_score", False))
    if is_zscore:
        mu = np.mean(expr_mat, axis=0, keepdims=True)
        sd = np.std(expr_mat, axis=0, keepdims=True)
        sd = np.where(sd < 1e-9, 1.0, sd)
        expr_mat = (expr_mat - mu) / sd

    # 解析 gene_groups 并按分组重排基因列（保持分组连续）
    raw_gene_groups = panel.get("gene_groups")
    group_spans: list[tuple[str, int, int]] = []
    if raw_gene_groups:
        items: list[tuple[str, list[str]]] = []
        if isinstance(raw_gene_groups, dict):
            items = [(str(k), [str(g) for g in v]) for k, v in raw_gene_groups.items()]
        elif isinstance(raw_gene_groups, list):
            for entry in raw_gene_groups:
                if isinstance(entry, dict) and entry.get("name") and entry.get("genes"):
                    items.append((str(entry["name"]), [str(g) for g in entry["genes"]]))
                elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                    items.append((str(entry[0]), [str(g) for g in entry[1]]))
        gene_to_idx = {g: i for i, g in enumerate(genes)}
        ordered_indices: list[int] = []
        seen: set[int] = set()
        for gname, glist in items:
            span_start = len(ordered_indices)
            for g in glist:
                if g in gene_to_idx and gene_to_idx[g] not in seen:
                    ordered_indices.append(gene_to_idx[g])
                    seen.add(gene_to_idx[g])
            if len(ordered_indices) > span_start:
                group_spans.append((gname, span_start, len(ordered_indices) - 1))
        for i in range(len(genes)):
            if i not in seen:
                ordered_indices.append(i)
        if ordered_indices:
            genes = [genes[i] for i in ordered_indices]
            pct_mat = pct_mat[:, ordered_indices]
            expr_mat = expr_mat[:, ordered_indices]

    if transpose:
        row_labels = genes
        col_labels = cell_types
        disp_pct = pct_mat.T
        disp_expr = expr_mat.T
        active_group_spans: list[tuple[str, int, int]] = []
    else:
        row_labels = cell_types
        col_labels = genes
        disp_pct = pct_mat
        disp_expr = expr_mat
        active_group_spans = group_spans

    n_rows, n_cols = disp_pct.shape
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    grid_col = theme["semantic"].get("border_subtle", "#CBD5E1")
    accent_dark = theme["semantic"].get("accent_dark", colors[0] if colors else "#1F4E79")

    expr_min = float(np.min(disp_expr))
    expr_max = float(np.max(disp_expr))
    if abs(expr_max - expr_min) < 1e-9:
        expr_min -= 0.5
        expr_max += 0.5

    if is_zscore or (expr_min < 0.0 < expr_max):
        vabs = max(abs(expr_min), abs(expr_max))
        vmin = float(panel.get("vmin", -vabs))
        vmax = float(panel.get("vmax", vabs))
        cmap = _build_diverging_cmap("#1F4E79", "#F7F6F2", "#B83B2A")
        cbar_title = _sanitize(panel.get("cbar_label") or ("Z-score" if is_zscore else "Mean Expr"))
    else:
        vmin = float(panel.get("vmin", expr_min))
        vmax = float(panel.get("vmax", expr_max))
        cmap = _build_sequential_academic_cmap("#F5F3EE", "#C97B5A", "#7D241C")
        cbar_title = _sanitize(panel.get("cbar_label") or "Mean Expr")
    norm = Normalize(vmin=vmin, vmax=vmax)

    # 在单 ax 右侧预留独立图例栏，避免 fig.colorbar 破坏 figure_composer 布局
    legend_w = max(2.4, n_cols * 0.36)
    x_right = (n_cols - 0.5) + legend_w
    top_extra = 1.25 if active_group_spans else 0.15

    # 主矩阵轻柔网格与外框
    for r in range(n_rows):
        ax.plot([-0.5, n_cols - 0.5], [r, r], color=grid_col, lw=0.45, alpha=0.55, zorder=1)
    for c in range(n_cols):
        ax.plot([c, c], [-0.5, n_rows - 0.5], color=grid_col, lw=0.45, alpha=0.55, zorder=1)
    ax.add_patch(
        Rectangle(
            (-0.5, -0.5),
            n_cols,
            n_rows,
            fill=False,
            edgecolor=muted,
            linewidth=0.85,
            zorder=2,
        )
    )

    # 按行自上而下绘制气泡（row 0 在最上方）
    max_area = float(panel.get("max_dot_size", max(140.0, min(320.0, 2200.0 / max(n_rows, n_cols)))))
    xs, ys, sizes, fcolors = [], [], [], []
    for r in range(n_rows):
        y_pos = (n_rows - 1) - r
        for c in range(n_cols):
            p_val = float(disp_pct[r, c])
            if p_val <= 0.0:
                continue
            xs.append(float(c))
            ys.append(float(y_pos))
            sizes.append(max(6.0, max_area * (p_val / 100.0)))
            fcolors.append(cmap(norm(float(disp_expr[r, c]))))

    if xs:
        ax.scatter(
            xs,
            ys,
            s=sizes,
            c=fcolors,
            edgecolors="#2B303A",
            linewidths=0.6,
            zorder=4,
        )

    # 顶部基因通路分组色带与括弧标签（按物理子图宽度自适应字号与折行，彻底杜绝复合图缩窄时粘连）
    if active_group_spans:
        fig_w_in = float(ax.figure.get_figwidth()) if getattr(ax, "figure", None) is not None else 8.0
        ax_w_in = float(ax.get_position().width) * fig_w_in
        is_compact = ax_w_in < 5.0
        band_y = n_rows - 0.32
        band_h = 0.20
        bracket_y = band_y + band_h + 0.12
        for gi, (gname, c0, c1) in enumerate(active_group_spans):
            gcol = colors[gi % len(colors)] if colors else accent_dark
            ax.add_patch(
                Rectangle(
                    (c0 - 0.42, band_y),
                    (c1 - c0) + 0.84,
                    band_h,
                    facecolor=gcol,
                    edgecolor="none",
                    alpha=0.85,
                    zorder=3,
                )
            )
            ax.plot(
                [c0 - 0.35, c0 - 0.35, c1 + 0.35, c1 + 0.35],
                [bracket_y - 0.06, bracket_y, bracket_y, bracket_y - 0.06],
                color=ink,
                lw=0.8,
                zorder=4,
            )
            col_span = (c1 - c0) + 1
            raw_lbl = _sanitize(gname)
            disp_lbl = raw_lbl
            if (is_compact or col_span <= 2) and len(raw_lbl) > 7:
                if " / " in raw_lbl:
                    disp_lbl = raw_lbl.replace(" / ", "/\n", 1)
                elif " " in raw_lbl:
                    disp_lbl = raw_lbl.replace(" ", "\n", 1)
            g_fs = 6.2 if is_compact else (7.0 if col_span == 1 and len(raw_lbl) > 4 else 7.6)
            ax.text(
                (c0 + c1) / 2.0,
                bracket_y + 0.09,
                disp_lbl,
                ha="center",
                va="bottom",
                fontsize=g_fs,
                fontweight="bold",
                linespacing=0.95,
                color=ink,
                zorder=5,
            )

    # 右侧独立图例栏：上半部尺寸图例（高区 62%–96%）与下半部色彩条（低区 4%–38%）间留 ≥24% 安全隔离走廊
    fig_w_in = float(ax.figure.get_figwidth()) if getattr(ax, "figure", None) is not None else 8.0
    ax_w_in = float(ax.get_position().width) * fig_w_in
    is_compact_leg = ax_w_in < 5.0
    leg_x0 = (n_cols - 0.5) + max(0.45, legend_w * 0.18)
    y_top_leg = n_rows - 0.52
    y_bot_leg = -0.40
    y_span_leg = max(2.6, y_top_leg - y_bot_leg)

    # 尺寸图例（严格收束在上半 36% 区间，绝不向下侵占 Colorbar 标题）
    sz_title_y = y_top_leg + 0.12
    sz_hi = y_top_leg - 0.14 * y_span_leg * 0.5
    sz_lo = y_bot_leg + y_span_leg * 0.62
    ax.text(
        leg_x0,
        sz_title_y,
        _sanitize(panel.get("size_label") or "% Expressed"),
        ha="left",
        va="bottom",
        fontsize=6.8 if is_compact_leg else 7.5,
        fontweight="bold",
        color=ink,
    )
    pct_levels = [25, 50, 75, 100]
    size_ys = np.linspace(sz_hi, sz_lo, len(pct_levels))
    dot_x = leg_x0 + max(0.32, legend_w * 0.16)
    lbl_x = dot_x + max(0.44, legend_w * 0.25)
    leg_scale = 0.72 if is_compact_leg else 1.0
    for pv, sy in zip(pct_levels, size_ys):
        ax.scatter(
            [dot_x],
            [float(sy)],
            s=[max(5.0, max_area * leg_scale * (pv / 100.0))],
            c=["#8E9AAF"],
            edgecolors="#2B303A",
            linewidths=0.6,
            zorder=5,
        )
        ax.text(lbl_x, float(sy), f"{pv}%", ha="left", va="center", fontsize=6.6 if is_compact_leg else 7.3, color=muted)

    # 独立色彩条（严格位于下半 34% 区间，标题与上方 100% 气泡间保持充裕空白）
    cb_top = y_bot_leg + y_span_leg * 0.36
    cb_bot = y_bot_leg + 0.04
    cb_h = max(0.70, cb_top - cb_bot)
    cb_w = max(0.28, legend_w * 0.14)
    ax.text(
        leg_x0,
        cb_top + 0.12,
        cbar_title,
        ha="left",
        va="bottom",
        fontsize=6.8 if is_compact_leg else 7.5,
        fontweight="bold",
        color=ink,
    )
    n_steps = 48
    step_h = cb_h / n_steps
    for s_i in range(n_steps):
        frac = (s_i + 0.5) / n_steps
        val = vmin + frac * (vmax - vmin)
        ax.add_patch(
            Rectangle(
                (leg_x0, cb_bot + s_i * step_h),
                cb_w,
                step_h * 1.05,
                facecolor=cmap(norm(val)),
                edgecolor="none",
                zorder=4,
            )
        )
    ax.add_patch(
        Rectangle(
            (leg_x0, cb_bot),
            cb_w,
            cb_h,
            fill=False,
            edgecolor=muted,
            linewidth=0.7,
            zorder=5,
        )
    )
    cb_lbl_x = leg_x0 + cb_w + max(0.16, legend_w * 0.09)
    for frac, val in ((0.0, vmin), (0.5, (vmin + vmax) / 2.0), (1.0, vmax)):
        ty = cb_bot + frac * cb_h
        ax.plot([leg_x0 + cb_w, leg_x0 + cb_w + 0.06], [ty, ty], color=muted, lw=0.65, zorder=5)
        ax.text(
            cb_lbl_x,
            ty,
            f"{val:.1f}".replace("-", "\u2212"),
            ha="left",
            va="center",
            fontsize=7.2,
            color=muted,
        )

    ax.set_xlim(-0.62, x_right)
    ax.set_ylim(-0.62, n_rows - 0.5 + top_extra)
    ax.set_xticks(range(n_cols))
    ax.set_xticklabels(
        [_sanitize(c) for c in col_labels],
        rotation=38 if n_cols >= 5 else 0,
        ha="right" if n_cols >= 5 else "center",
        fontsize=8.2,
        color=ink,
        fontstyle="italic" if not transpose else "normal",
    )
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels([_sanitize(r) for r in reversed(row_labels)], fontsize=8.3, color=ink)
    ax.tick_params(axis="both", which="both", length=0, pad=5)
    for sp in ("top", "right", "bottom", "left"):
        ax.spines[sp].set_visible(False)

    if panel.get("xlabel"):
        ax.set_xlabel(_sanitize(panel["xlabel"]), fontsize=8.8, color=ink, labelpad=5)
    if panel.get("ylabel"):
        ax.set_ylabel(_sanitize(panel["ylabel"]), fontsize=8.8, color=ink, labelpad=5)
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=10)

    return {
        "stats": {
            "kind": "dotplot_sc",
            "n_cell_types": len(cell_types),
            "n_genes": len(genes),
            "max_pct": round(float(np.max(pct_mat)), 4),
            "expr_range": [round(float(np.min(expr_mat)), 4), round(float(np.max(expr_mat)), 4)],
            "transposed": transpose,
            "n_groups": len(active_group_spans),
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _rcs_harrell_basis(x: np.ndarray, knots: np.ndarray) -> np.ndarray:
    """Harrell 限制性立方样条截断三次幂基函数（norm=2），返回形状 (n, k-1)。"""
    x = np.asarray(x, dtype=float)
    t = np.asarray(knots, dtype=float)
    k = len(t)
    if k < 3:
        raise ValueError("RCS 样条至少需要 3 个节点")
    denom = max((t[-1] - t[0]) ** 2, 1e-12)
    tk_diff = max(t[-1] - t[-2], 1e-12)
    cols = [x.copy()]
    u_km1 = np.maximum(x - t[-2], 0.0) ** 3
    u_k = np.maximum(x - t[-1], 0.0) ** 3
    for j in range(k - 2):
        u_j = np.maximum(x - t[j], 0.0) ** 3
        b_j = (
            u_j
            - u_km1 * ((t[-1] - t[j]) / tk_diff)
            + u_k * ((t[-2] - t[j]) / tk_diff)
        ) / denom
        cols.append(b_j)
    return np.column_stack(cols)


def _fit_logistic_irls(X: np.ndarray, y: np.ndarray, max_iter: int = 50, tol: float = 1e-8) -> tuple[np.ndarray, np.ndarray, float]:
    """纯 NumPy Logistic 回归 IRLS（牛顿-拉夫逊），返回 (beta, cov, log_likelihood)。"""
    n, p = X.shape
    beta = np.zeros(p, dtype=float)
    p_bar = float(np.clip(np.mean(y), 1e-4, 1.0 - 1e-4))
    beta[0] = math.log(p_bar / (1.0 - p_bar))
    ridge = np.eye(p, dtype=float) * 1e-8
    ridge[0, 0] = 0.0

    for _ in range(max_iter):
        eta = np.clip(X @ beta, -30.0, 30.0)
        mu = 1.0 / (1.0 + np.exp(-eta))
        w = np.clip(mu * (1.0 - mu), 1e-9, None)
        grad = X.T @ (y - mu)
        hess = (X.T * w) @ X + ridge
        try:
            step = np.linalg.solve(hess, grad)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(hess, grad, rcond=None)[0]
        beta = beta + step
        if float(np.max(np.abs(step))) < tol:
            break

    eta = np.clip(X @ beta, -30.0, 30.0)
    mu = 1.0 / (1.0 + np.exp(-eta))
    w = np.clip(mu * (1.0 - mu), 1e-9, None)
    hess = (X.T * w) @ X + ridge
    cov = np.linalg.pinv(hess)
    ll = float(np.sum(y * np.log(np.clip(mu, 1e-12, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - mu, 1e-12, 1.0))))
    return beta, cov, ll


def _draw_rcs_spline(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """R rms 级限制性立方样条（Restricted Cubic Spline）非线性剂量-反应曲线。"""
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    grid_col = theme["semantic"].get("border_subtle", "#CBD5E1")
    curve_col = colors[0] if colors else theme["semantic"].get("accent_dark", "#1F4E79")
    hist_col = colors[1] if len(colors) > 1 else "#8A9BAE"

    has_prefit = all(panel.get(k) is not None for k in ("x_grid", "estimate", "ci_low", "ci_high"))
    has_raw = panel.get("x") is not None and panel.get("y") is not None
    if not has_prefit and not has_raw:
        raise ValueError("rcs_spline 需要提供原始数据 (x, y) 或预拟合曲线 (x_grid, estimate, ci_low, ci_high)")

    p_overall: float | None = None
    p_nonlinear: float | None = None
    knots_arr: np.ndarray
    x_samples: np.ndarray | None = None

    if has_raw:
        x_arr = np.asarray(panel["x"], dtype=float)
        y_arr = np.asarray(panel["y"], dtype=float)
        mask = np.isfinite(x_arr) & np.isfinite(y_arr)
        x_arr = x_arr[mask]
        y_arr = y_arr[mask]
        if len(x_arr) < 12:
            raise ValueError("rcs_spline 原始拟合至少需要 12 个有效观测样本")
        x_samples = x_arr
        n_samples = int(len(x_arr))

        if panel.get("knots") is not None:
            knots_arr = np.sort(np.asarray(panel["knots"], dtype=float))
        else:
            n_knots = int(panel.get("n_knots", 4))
            n_knots = max(3, min(7, n_knots))
            q_map = {
                3: [0.10, 0.50, 0.90],
                4: [0.05, 0.35, 0.65, 0.95],
                5: [0.05, 0.275, 0.50, 0.725, 0.95],
            }
            qs = q_map.get(n_knots, list(np.linspace(0.05, 0.95, n_knots)))
            knots_arr = np.quantile(x_arr, qs)
            # 防止重尾/离散值导致节点重复
            if len(np.unique(np.round(knots_arr, 9))) < 3:
                knots_arr = np.linspace(float(np.min(x_arr)), float(np.max(x_arr)), n_knots)
        n_knots = int(len(knots_arr))

        ref_x = float(panel.get("ref_x", float(np.median(x_arr))))
        outcome_type = str(panel.get("outcome_type", "auto")).lower().strip()
        uniq_y = np.unique(y_arr)
        is_binary = outcome_type in ("binary", "logistic", "or", "hr") or (
            outcome_type == "auto" and len(uniq_y) == 2 and set(uniq_y.tolist()).issubset({0.0, 1.0})
        )

        B_obs = _rcs_harrell_basis(x_arr, knots_arr)
        X_full = np.column_stack([np.ones(n_samples), B_obs])
        X_lin = np.column_stack([np.ones(n_samples), B_obs[:, 0]])
        X_null = np.ones((n_samples, 1))

        lo_q = float(np.quantile(x_arr, 0.01))
        hi_q = float(np.quantile(x_arr, 0.99))
        if hi_q <= lo_q:
            lo_q, hi_q = float(np.min(x_arr)), float(np.max(x_arr))
        x_grid = np.linspace(lo_q, hi_q, 200)
        B_grid = _rcs_harrell_basis(x_grid, knots_arr)
        B_ref = _rcs_harrell_basis(np.array([ref_x]), knots_arr)[0]
        Delta = B_grid - B_ref[None, :]

        if is_binary:
            beta_full, cov_full, ll_full = _fit_logistic_irls(X_full, y_arr)
            _, _, ll_lin = _fit_logistic_irls(X_lin, y_arr)
            _, _, ll_null = _fit_logistic_irls(X_null, y_arr)

            df_overall = max(1, n_knots - 1)
            df_nonlin = max(1, n_knots - 2)
            lrt_overall = max(0.0, 2.0 * (ll_full - ll_null))
            lrt_nonlin = max(0.0, 2.0 * (ll_full - ll_lin))
            p_overall = float(sp_stats.chi2.sf(lrt_overall, df=df_overall))
            p_nonlinear = float(sp_stats.chi2.sf(lrt_nonlin, df=df_nonlin))

            log_or = Delta @ beta_full[1:]
            cov_b = cov_full[1:, 1:]
            se_log_or = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", Delta, cov_b, Delta), 0.0))
            # 放宽数值防溢出护栏至 ±20，绝不在可视区内部人为硬截断成平顶折线
            estimate = np.exp(np.clip(log_or, -20.0, 20.0))
            ci_low = np.exp(np.clip(log_or - 1.96 * se_log_or, -20.0, 20.0))
            ci_high = np.exp(np.clip(log_or + 1.96 * se_log_or, -20.0, 20.0))
            ref_value = float(panel.get("ref_value", 1.0))
            default_ylabel = "Odds Ratio (95% CI)"
            mode_str = "raw_logistic"
        else:
            beta_full, _, _, _ = np.linalg.lstsq(X_full, y_arr, rcond=None)
            rss_full = float(np.sum((y_arr - X_full @ beta_full) ** 2))
            beta_lin, _, _, _ = np.linalg.lstsq(X_lin, y_arr, rcond=None)
            rss_lin = float(np.sum((y_arr - X_lin @ beta_lin) ** 2))
            rss_null = float(np.sum((y_arr - np.mean(y_arr)) ** 2))

            df_resid = max(1, n_samples - X_full.shape[1])
            sigma2 = rss_full / df_resid
            cov_full = sigma2 * np.linalg.pinv(X_full.T @ X_full)

            df_overall = max(1, n_knots - 1)
            df_nonlin = max(1, n_knots - 2)
            f_overall = max(0.0, ((rss_null - rss_full) / df_overall) / max(sigma2, 1e-12))
            f_nonlin = max(0.0, ((rss_lin - rss_full) / df_nonlin) / max(sigma2, 1e-12))
            p_overall = float(sp_stats.f.sf(f_overall, df_overall, df_resid))
            p_nonlinear = float(sp_stats.f.sf(f_nonlin, df_nonlin, df_resid))

            estimate = Delta @ beta_full[1:]
            cov_b = cov_full[1:, 1:]
            se_est = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", Delta, cov_b, Delta), 0.0))
            t_crit = float(sp_stats.t.ppf(0.975, df=df_resid))
            ci_low = estimate - t_crit * se_est
            ci_high = estimate + t_crit * se_est
            ref_value = float(panel.get("ref_value", 0.0))
            default_ylabel = "Outcome Difference (95% CI)"
            mode_str = "raw_linear"
    else:
        x_grid = np.asarray(panel["x_grid"], dtype=float)
        estimate = np.asarray(panel["estimate"], dtype=float)
        ci_low = np.asarray(panel["ci_low"], dtype=float)
        ci_high = np.asarray(panel["ci_high"], dtype=float)
        if not (len(x_grid) == len(estimate) == len(ci_low) == len(ci_high) and len(x_grid) >= 3):
            raise ValueError("rcs_spline 预拟合输入长度必须一致且至少包含 3 个点")
        order = np.argsort(x_grid)
        x_grid = x_grid[order]
        estimate = estimate[order]
        ci_low = ci_low[order]
        ci_high = ci_high[order]
        if panel.get("x_samples") is not None:
            x_samples = np.asarray(panel["x_samples"], dtype=float)
            x_samples = x_samples[np.isfinite(x_samples)]
        n_samples = int(len(x_samples)) if x_samples is not None else int(panel.get("n_samples", len(x_grid)))
        if panel.get("knots") is not None:
            knots_arr = np.sort(np.asarray(panel["knots"], dtype=float))
        else:
            n_k = max(3, int(panel.get("n_knots", 4)))
            knots_arr = np.quantile(x_samples if (x_samples is not None and len(x_samples) >= n_k) else x_grid, np.linspace(0.05, 0.95, n_k))
        n_knots = int(len(knots_arr))
        ref_x = float(panel["ref_x"]) if panel.get("ref_x") is not None else float(np.median(x_samples if (x_samples is not None and len(x_samples) > 0) else x_grid))
        ref_value = float(panel.get("ref_value", 1.0 if float(np.min(ci_low)) >= 0.0 else 0.0))
        p_overall = float(panel["p_overall"]) if panel.get("p_overall") is not None else None
        p_nonlinear = float(panel["p_nonlinear"]) if panel.get("p_nonlinear") is not None else None
        default_ylabel = "Hazard Ratio (95% CI)" if abs(ref_value - 1.0) < 1e-6 else "Estimate (95% CI)"
        mode_str = "prefit"

    # 判定是否启用顶刊标准对数纵轴（OR/HR 动态跨度较大时避免 OR=1.0 被压扁在 0 轴上，且由坐标轴边界自然裁剪而非值域平顶截断）
    explicit_yscale = str(panel.get("yscale") or "").strip().lower()
    is_ratio_scale = abs(ref_value - 1.0) < 1e-6 and bool(np.all(estimate > 0.0)) and bool(np.all(ci_low > 0.0))
    est_ratio_span = (float(np.max(estimate)) / max(1e-6, float(np.min(estimate)))) if is_ratio_scale else 1.0
    use_log_y = (
        explicit_yscale == "log"
        or (explicit_yscale != "linear" and is_ratio_scale and est_ratio_span >= 5.0)
    )

    if use_log_y:
        ax.set_yscale("log")
        # 基于主曲线 2%–98% 区间及主体 CI 自动定界，极端尾部置信带经坐标轴边界平滑裁剪，绝不产生画布内平顶折角
        est_lo = max(1e-3, float(min(np.min(estimate), ref_value)))
        est_hi = float(max(np.max(estimate), ref_value))
        ci_hi_p90 = float(np.quantile(ci_high, 0.90))
        y_top = max(est_hi * 2.2, min(ci_hi_p90 * 1.35, est_hi * 6.0))
        y_curve_bot = max(0.05, min(est_lo * 0.55, float(np.quantile(ci_low, 0.08)) * 0.85))
        # 在曲线下方按对数几何比例留出 32% 空间给柔和直方图，确保 OR=1.0 舒展居中
        log_span = max(0.6, math.log10(y_top) - math.log10(y_curve_bot))
        y_bottom = 10.0 ** (math.log10(y_curve_bot) - log_span * 0.36)
        hist_cap_y = 10.0 ** (math.log10(y_bottom) + (math.log10(y_top) - math.log10(y_bottom)) * 0.24)
    else:
        y_data_min = float(min(np.min(ci_low), np.min(estimate), ref_value))
        y_data_max = float(max(np.max(ci_high), np.max(estimate), ref_value))
        y_span = max(y_data_max - y_data_min, 0.4)
        y_bottom = y_data_min - y_span * 0.22
        y_top = y_data_max + y_span * 0.16
        hist_cap_y = y_bottom + (y_top - y_bottom) * 0.24

    # 底层柔和样本分布直方图（直接绘于主 ax 底部 24% 区间，绝不破坏单 ax 结构）
    if x_samples is not None and len(x_samples) >= 5:
        n_bins = min(28, max(10, int(round(math.sqrt(len(x_samples))))))
        counts, edges = np.histogram(
            x_samples,
            bins=n_bins,
            range=(float(x_grid[0]), float(x_grid[-1])),
        )
        max_cnt = float(np.max(counts)) if len(counts) else 0.0
        if max_cnt > 0:
            if use_log_y:
                log_bot = math.log10(y_bottom)
                log_cap = math.log10(hist_cap_y)
                bar_tops = np.power(10.0, log_bot + (counts / max_cnt) * (log_cap - log_bot))
                bar_h = np.maximum(0.0, bar_tops - y_bottom)
            else:
                bar_h = (counts / max_cnt) * (hist_cap_y - y_bottom)
            ax.bar(
                edges[:-1],
                bar_h,
                width=np.diff(edges) * 0.92,
                bottom=y_bottom,
                align="edge",
                color=hist_col,
                alpha=0.22,
                edgecolor="none",
                zorder=1,
            )

    # 参考水平线与参考点竖线
    ax.axhline(ref_value, color=muted, linestyle="--", linewidth=0.95, alpha=0.85, zorder=2)
    ax.axvline(ref_x, color=muted, linestyle=":", linewidth=0.9, alpha=0.75, zorder=2)

    # 95% 置信带与主样条曲线（clip_on=True 由轴边界平滑裁剪）
    ax.fill_between(x_grid, ci_low, ci_high, color=curve_col, alpha=0.22, linewidth=0.0, clip_on=True, zorder=3)
    ax.plot(x_grid, estimate, color=curve_col, linewidth=2.2, clip_on=True, zorder=5)
    ax.scatter([ref_x], [ref_value], s=36, color="#FFFFFF", edgecolors=curve_col, linewidths=1.5, zorder=6)

    # 节点微标（贴底轴上方）
    for kv in knots_arr:
        if x_grid[0] <= kv <= x_grid[-1]:
            tick_top = (
                10.0 ** (math.log10(y_bottom) + (math.log10(y_top) - math.log10(y_bottom)) * 0.032)
                if use_log_y
                else y_bottom + (y_top - y_bottom) * 0.03
            )
            ax.plot([kv, kv], [y_bottom, tick_top], color=ink, lw=0.85, alpha=0.55, zorder=4)

    # 自动选择顶部最空旷象限（左/中/右比较，避免压到左右两翼高耸的 U 型 CI 带）
    def _fmt_rcs_p(label_tex: str, pv: float | None) -> str:
        if pv is None or not math.isfinite(pv):
            return f"${label_tex} = \\mathrm{{N/A}}$"
        if pv < 0.001:
            return f"${label_tex} < 0.001$"
        if pv < 0.01:
            return f"${label_tex} = {pv:.4f}$"
        return f"${label_tex} = {pv:.3f}$"

    stat_lines = [
        _fmt_rcs_p(r"P_{\mathrm{overall}}", p_overall),
        _fmt_rcs_p(r"P_{\mathrm{nonlinear}}", p_nonlinear),
        f"$k = {n_knots}$ knots (ref = {ref_x:.2f})",
    ]
    n_g = len(x_grid)
    q1, q2 = max(1, n_g // 3), max(2, (2 * n_g) // 3)
    left_peak = float(np.max(ci_high[:q1]))
    mid_peak = float(np.max(ci_high[q1:q2]))
    right_peak = float(np.max(ci_high[q2:]))
    if mid_peak <= left_peak and mid_peak <= right_peak:
        tx_pos, tx_ha = 0.50, "center"
    elif left_peak <= right_peak:
        tx_pos, tx_ha = 0.04, "left"
    else:
        tx_pos, tx_ha = 0.96, "right"
    ax.text(
        tx_pos,
        0.95,
        "\n".join(stat_lines),
        transform=ax.transAxes,
        ha=tx_ha,
        va="top",
        fontsize=7.9,
        color=ink,
        bbox={
            "boxstyle": "round,pad=0.36",
            "facecolor": "#FFFFFF",
            "edgecolor": grid_col,
            "alpha": 0.92,
            "linewidth": 0.8,
        },
        zorder=7,
    )

    ax.set_xlim(float(x_grid[0]), float(x_grid[-1]))
    ax.set_ylim(y_bottom, y_top)
    if use_log_y:
        from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator

        cand_ticks = [0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
        vis_ticks = [t for t in cand_ticks if y_bottom * 1.02 <= t <= y_top * 0.99]
        if len(vis_ticks) >= 3:
            ax.yaxis.set_major_locator(FixedLocator(vis_ticks))
            ax.yaxis.set_major_formatter(FixedFormatter([f"{t:g}" for t in vis_ticks]))
            ax.yaxis.set_minor_locator(NullLocator())
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(muted)
    ax.spines["bottom"].set_color(muted)
    ax.grid(axis="y", color=grid_col, linestyle=":", linewidth=0.55, alpha=0.65)
    ax.tick_params(colors=ink, labelsize=8.3)
    ax.set_xlabel(_sanitize(panel.get("xlabel") or "Exposure"), fontsize=9.0, color=ink)
    ax.set_ylabel(_sanitize(panel.get("ylabel") or default_ylabel), fontsize=9.0, color=ink)
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=8)

    return {
        "stats": {
            "kind": "rcs_spline",
            "n_samples": n_samples,
            "n_knots": n_knots,
            "knots": [round(float(k), 4) for k in knots_arr],
            "ref_x": round(float(ref_x), 4),
            "ref_value": round(float(ref_value), 4),
            "p_overall": round(float(p_overall), 6) if (p_overall is not None and math.isfinite(p_overall)) else None,
            "p_nonlinear": round(float(p_nonlinear), 6) if (p_nonlinear is not None and math.isfinite(p_nonlinear)) else None,
            "mode": mode_str,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_nomogram(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """R rms::nomogram 级临床预测模型列线图（严格 0–100 Points 等比例对齐 + Total Points + 风险/生存概率映射轴）。"""
    predictors_in = panel.get("predictors")
    if not isinstance(predictors_in, list) or len(predictors_in) == 0:
        raise ValueError("nomogram 需要提供非空的 predictors 列表")

    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    accent_dark = colors[0] if colors else theme["semantic"].get("accent_dark", "#1F4E79")
    accent_warm = colors[1] if len(colors) > 1 else "#B85D3B"

    parsed: list[dict[str, Any]] = []
    for idx, p in enumerate(predictors_in):
        if not isinstance(p, dict):
            raise ValueError(f"nomogram predictors[{idx}] 必须为字典")
        name = str(p.get("name") or f"Var {idx + 1}")
        coef = float(p.get("coef", 0.0))
        if p.get("levels") is not None:
            raw_lvls = p["levels"]
            lvls: list[tuple[str, float]] = []
            if isinstance(raw_lvls, dict):
                lvls = [(str(k), float(v)) for k, v in raw_lvls.items()]
            elif isinstance(raw_lvls, list):
                for item in raw_lvls:
                    if isinstance(item, dict):
                        lvls.append((str(item.get("label", item.get("name", ""))), float(item.get("value", 0.0))))
                    elif isinstance(item, (list, tuple)) and len(item) >= 2:
                        lvls.append((str(item[0]), float(item[1])))
            if len(lvls) < 2:
                raise ValueError(f"nomogram 分类变量 {name!r} 至少需要 2 个 levels")
            lps = [coef * v for _, v in lvls]
            lp_min, lp_max = min(lps), max(lps)
            parsed.append({
                "name": name,
                "kind": "categorical",
                "coef": coef,
                "levels": lvls,
                "lp_min": lp_min,
                "lp_max": lp_max,
                "span": lp_max - lp_min,
            })
        elif p.get("range") is not None:
            rng = p["range"]
            if not isinstance(rng, (list, tuple)) or len(rng) != 2:
                raise ValueError(f"nomogram 连续变量 {name!r} 的 range 必须为 [min, max]")
            vmin, vmax = float(rng[0]), float(rng[1])
            if vmin == vmax:
                raise ValueError(f"nomogram 连续变量 {name!r} 的 range 不可相等")
            if p.get("ticks") is not None:
                ticks = [float(t) for t in p["ticks"]]
            elif p.get("step") is not None and float(p["step"]) > 0:
                step = float(p["step"])
                n_t = int(math.floor((vmax - vmin) / step + 1e-9)) + 1
                ticks = [vmin + i * step for i in range(min(n_t, 25))]
            else:
                ticks = list(np.linspace(vmin, vmax, 6))
            lp_a, lp_b = coef * vmin, coef * vmax
            lp_min, lp_max = min(lp_a, lp_b), max(lp_a, lp_b)
            parsed.append({
                "name": name,
                "kind": "continuous",
                "coef": coef,
                "vmin": vmin,
                "vmax": vmax,
                "ticks": ticks,
                "lp_min": lp_min,
                "lp_max": lp_max,
                "span": lp_max - lp_min,
            })
        else:
            raise ValueError(f"nomogram 变量 {name!r} 需要提供 range 或 levels")

    max_span = max(item["span"] for item in parsed)
    if max_span <= 1e-12:
        raise ValueError("nomogram 所有预测变量的线性贡献跨度均为 0，无法映射 Points")

    points_per_unit = 100.0 / max_span
    intercept = float(panel.get("intercept", 0.0))
    lp_base = intercept + sum(item["lp_min"] for item in parsed)
    max_total_points = sum(item["span"] * points_per_unit for item in parsed)
    # 向上取整至 10 或 20 的整数倍作为 Total Points 满刻度
    step_tot = 20.0 if max_total_points > 160.0 else 10.0
    total_axis_max = max(100.0, math.ceil(max_total_points / step_tot) * step_tot)

    # 解析 outcome_scales
    raw_scales = panel.get("outcome_scales")
    model_kind = str(panel.get("kind", "logistic")).lower().strip()
    scales: list[dict[str, Any]] = []
    if isinstance(raw_scales, list) and raw_scales:
        for sc in raw_scales:
            if isinstance(sc, dict):
                scales.append(dict(sc))
    else:
        b_surv = panel.get("baseline_surv")
        if model_kind == "cox":
            if isinstance(b_surv, dict) and b_surv:
                for lbl, s0 in b_surv.items():
                    scales.append({"label": str(lbl), "kind": "cox", "baseline_surv": float(s0)})
            elif isinstance(b_surv, (int, float)):
                scales.append({"label": "Predicted Survival", "kind": "cox", "baseline_surv": float(b_surv)})
            else:
                scales.extend([
                    {"label": "1-Year Survival", "kind": "cox", "baseline_surv": 0.90},
                    {"label": "3-Year Survival", "kind": "cox", "baseline_surv": 0.78},
                    {"label": "5-Year Survival", "kind": "cox", "baseline_surv": 0.65},
                ])
        else:
            scales.append({"label": "Predicted Risk", "kind": "logistic"})

    # 组装自上而下的行顺序：Points -> predictors -> Total Points -> outcome_scales
    all_row_labels = ["Points"] + [p["name"] for p in parsed] + ["Total Points"] + [str(s.get("label", "Risk")) for s in scales]
    n_rows = len(all_row_labels)
    y_coords = [float(n_rows - 1 - i) for i in range(n_rows)]

    # 左侧留足边距，绝不裁切变量名
    max_lbl_len = max(len(lbl) for lbl in all_row_labels)
    left_margin = max(26.0, min(52.0, max_lbl_len * 2.0 + 7.0))

    def _draw_axis_ticks(
        y: float,
        ticks_xy: list[tuple[float, str]],
        line_col: str,
        x_start: float,
        x_end: float,
        *,
        stagger_min_dx: float = 5.2,
        tick_up: bool = True,
    ) -> None:
        ax.plot([x_start, x_end], [y, y], color=line_col, lw=1.15, zorder=3)
        ordered = sorted(ticks_xy, key=lambda kv: kv[0])
        last_x_above = -1e9
        last_x_below = -1e9
        for tx, tlbl in ordered:
            # 决定标签放上方还是错位到下方，防止相邻刻度文字重叠
            if tx - last_x_above >= stagger_min_dx:
                direction = 1.0 if tick_up else -1.0
                last_x_above = tx
                va = "bottom" if direction > 0 else "top"
            elif tx - last_x_below >= stagger_min_dx:
                direction = -1.0 if tick_up else 1.0
                last_x_below = tx
                va = "bottom" if direction > 0 else "top"
            else:
                continue
            ax.plot([tx, tx], [y, y + direction * 0.13], color=line_col, lw=0.85, zorder=3)
            ax.text(
                tx,
                y + direction * 0.17,
                _sanitize(tlbl),
                ha="center",
                va=va,
                fontsize=7.3,
                color=ink,
                zorder=4,
            )

    # 1. 顶栏 0–100 Points 标尺
    y_pts = y_coords[0]
    ax.text(-3.2, y_pts, "Points", ha="right", va="center", fontsize=8.8, fontweight="bold", color=accent_dark)
    pts_ticks = [(float(v), str(v)) for v in range(0, 101, 10)]
    _draw_axis_ticks(y_pts, pts_ticks, accent_dark, 0.0, 100.0, stagger_min_dx=4.0, tick_up=True)
    for minor_v in range(5, 100, 10):
        ax.plot([minor_v, minor_v], [y_pts, y_pts + 0.07], color=accent_dark, lw=0.6, alpha=0.7, zorder=3)

    # 2. 各预测变量轴（等比例对齐到 0–100）
    for idx, item in enumerate(parsed):
        y_row = y_coords[1 + idx]
        ax.text(-3.2, y_row, _sanitize(item["name"]), ha="right", va="center", fontsize=8.4, color=ink)
        span_pts = item["span"] * points_per_unit
        if item["kind"] == "continuous":
            t_pairs: list[tuple[float, str]] = []
            for tv in item["ticks"]:
                pt = (item["coef"] * tv - item["lp_min"]) * points_per_unit
                if -0.1 <= pt <= span_pts + 0.1:
                    lbl = f"{tv:g}".replace("-", "\u2212")
                    t_pairs.append((float(np.clip(pt, 0.0, 100.0)), lbl))
            _draw_axis_ticks(y_row, t_pairs, ink, 0.0, span_pts, stagger_min_dx=5.5, tick_up=True)
        else:
            t_pairs = []
            for lv_name, lv_val in item["levels"]:
                pt = (item["coef"] * lv_val - item["lp_min"]) * points_per_unit
                t_pairs.append((float(np.clip(pt, 0.0, 100.0)), lv_name))
            _draw_axis_ticks(y_row, t_pairs, ink, 0.0, span_pts, stagger_min_dx=7.5, tick_up=True)

    # 3. Total Points 标尺（映射至 [0, 100] 水平坐标）
    y_tot = y_coords[1 + len(parsed)]
    ax.text(-3.2, y_tot, "Total Points", ha="right", va="center", fontsize=8.8, fontweight="bold", color=accent_dark)
    n_tot_ticks = min(11, max(5, int(round(total_axis_max / step_tot)) + 1))
    tot_vals = np.linspace(0.0, total_axis_max, n_tot_ticks)
    tot_pairs = [(float(tv / total_axis_max * 100.0), f"{tv:.0f}") for tv in tot_vals]
    _draw_axis_ticks(y_tot, tot_pairs, accent_dark, 0.0, 100.0, stagger_min_dx=5.0, tick_up=True)

    # 4. 结局概率/生存率映射轴
    outcome_scale_summaries: list[dict[str, Any]] = []
    default_probs = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
    for s_idx, sc in enumerate(scales):
        y_sc = y_coords[2 + len(parsed) + s_idx]
        sc_lbl = str(sc.get("label") or f"Outcome {s_idx + 1}")
        sc_kind = str(sc.get("kind") or model_kind or "logistic").lower().strip()
        ax.text(-3.2, y_sc, _sanitize(sc_lbl), ha="right", va="center", fontsize=8.5, fontweight="bold", color=accent_warm)

        sc_ticks: list[tuple[float, str]] = []
        if sc_kind == "cox":
            s0 = float(np.clip(float(sc.get("baseline_surv", 0.80)), 1e-4, 1.0 - 1e-4))
            probs = [float(p) for p in (sc.get("probs") or default_probs)]
            for pr in probs:
                if not (0.0 < pr < 1.0):
                    continue
                ratio = math.log(pr) / math.log(s0)
                if ratio <= 0.0:
                    continue
                lp_val = math.log(ratio)
                tot_pt = (lp_val - lp_base) * points_per_unit
                if 0.0 <= tot_pt <= total_axis_max:
                    x_pos = (tot_pt / total_axis_max) * 100.0
                    sc_ticks.append((x_pos, f"{pr:g}"))
        elif sc_kind == "linear":
            for tv in np.linspace(0.0, total_axis_max, 6):
                lp_val = lp_base + tv / points_per_unit
                x_pos = (tv / total_axis_max) * 100.0
                sc_ticks.append((x_pos, f"{lp_val:.2f}".replace("-", "\u2212")))
        else:  # logistic
            probs = [float(p) for p in (sc.get("probs") or default_probs)]
            for pr in probs:
                if not (0.0 < pr < 1.0):
                    continue
                lp_val = math.log(pr / (1.0 - pr))
                tot_pt = (lp_val - lp_base) * points_per_unit
                if 0.0 <= tot_pt <= total_axis_max:
                    x_pos = (tot_pt / total_axis_max) * 100.0
                    sc_ticks.append((x_pos, f"{pr:g}"))

        # 若理论概率刻度全落在区间外，则按等分点直接标出预测概率值
        if len(sc_ticks) < 2:
            for frac in np.linspace(0.05, 0.95, 5):
                tot_pt = frac * total_axis_max
                lp_val = lp_base + tot_pt / points_per_unit
                if sc_kind == "cox":
                    s0 = float(np.clip(float(sc.get("baseline_surv", 0.80)), 1e-4, 1.0 - 1e-4))
                    pr_est = s0 ** math.exp(float(np.clip(lp_val, -10.0, 10.0)))
                    sc_ticks.append((frac * 100.0, f"{pr_est:.2f}"))
                else:
                    pr_est = 1.0 / (1.0 + math.exp(-float(np.clip(lp_val, -20.0, 20.0))))
                    sc_ticks.append((frac * 100.0, f"{pr_est:.2f}"))

        xs_sc = [t[0] for t in sc_ticks]
        _draw_axis_ticks(y_sc, sc_ticks, accent_warm, min(xs_sc), max(xs_sc), stagger_min_dx=5.8, tick_up=False)
        outcome_scale_summaries.append({
            "label": sc_lbl,
            "kind": sc_kind,
            "n_ticks": len(sc_ticks),
        })

    ax.set_xlim(-left_margin, 106.0)
    ax.set_ylim(-0.85, n_rows - 0.15)
    ax.axis("off")
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=8)

    return {
        "stats": {
            "kind": "nomogram",
            "n_predictors": len(parsed),
            "max_total_points": round(float(max_total_points), 2),
            "total_axis_max": round(float(total_axis_max), 2),
            "points_per_unit": round(float(points_per_unit), 4),
            "outcome_scales": outcome_scale_summaries,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _resolve_colors_and_theme(
    pal: Any = None,
    theme: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """统一解析独立调用时的调色板参数（支持 list[str]、theme 字典、色板名称或 None）。"""
    resolved_theme = theme
    if resolved_theme is None:
        if isinstance(pal, dict) and "semantic" in pal and "ink" in pal:
            resolved_theme = pal
        elif isinstance(pal, str) and pal.strip():
            resolved_theme = palette.resolve_theme(palette_name=pal.strip())
        else:
            resolved_theme = palette.resolve_theme(palette_name="academic-paper")
    assert resolved_theme is not None

    if isinstance(pal, (list, tuple)) and pal:
        colors = [str(c) for c in pal]
    elif isinstance(pal, dict) and pal.get("series"):
        colors = [str(c) for c in pal["series"]]
    else:
        colors = list(
            resolved_theme.get("series")
            or resolved_theme.get("categorical")
            or ["#2B5B84", "#C0563E", "#3B7A57", "#8B5E83", "#C28B2E", "#4A7C9B", "#6D597A"]
        )
    return colors, resolved_theme


def _default_oncoprint_cohort() -> tuple[list[str], list[str], list[list[str]], dict[str, Any]]:
    """构建贴近真实 TCGA 队列的确定性 OncoPrint 队列数据（8 基因 × 24 样本）。"""
    genes = ["TP53", "KRAS", "PIK3CA", "EGFR", "BRCA1", "APC", "PTEN", "RB1"]
    samples = [f"TCGA-{i:02d}" for i in range(1, 25)]
    n_s = len(samples)
    mat: list[list[str]] = [["" for _ in range(n_s)] for _ in range(len(genes))]

    # 精心排布以体现真实肿瘤互斥/共现特征与同格多突变叠加
    assignments: dict[int, dict[int, str]] = {
        0: {0: "Missense", 1: "Missense;Amplification", 2: "Nonsense", 3: "Frameshift", 4: "Missense", 5: "Missense", 6: "Splice", 7: "Nonsense", 8: "Missense;Deletion", 9: "Missense", 10: "Frameshift", 11: "Missense", 12: "Missense", 14: "Nonsense", 17: "Missense"},
        1: {0: "Missense", 2: "Missense;Amplification", 4: "Missense", 6: "Missense", 11: "Inframe", 13: "Missense", 14: "Missense", 15: "Missense", 16: "Missense;Amplification", 18: "Missense", 20: "Missense"},
        2: {1: "Missense", 3: "Amplification", 5: "Missense;Amplification", 7: "Missense", 12: "Amplification", 15: "Missense", 19: "Missense", 21: "Missense", 22: "Amplification"},
        3: {0: "Amplification", 5: "Missense", 8: "Amplification", 9: "Missense;Amplification", 13: "Inframe", 17: "Amplification", 20: "Missense", 23: "Missense"},
        4: {2: "Frameshift", 4: "Nonsense", 10: "Deletion", 12: "Frameshift", 16: "Nonsense", 19: "Splice", 22: "Deletion"},
        5: {1: "Nonsense", 3: "Frameshift", 6: "Nonsense", 11: "Deletion", 18: "Frameshift", 21: "Nonsense"},
        6: {7: "Deletion", 8: "Frameshift", 14: "Deletion", 15: "Missense;Deletion", 23: "Deletion"},
        7: {9: "Deletion", 10: "Nonsense", 13: "Deletion", 17: "Splice"},
    }
    for gi, row_map in assignments.items():
        for si, alt in row_map.items():
            mat[gi][si] = alt

    subtypes = [
        "Basal", "Basal", "Basal", "HER2", "Basal", "LumB",
        "LumB", "HER2", "Basal", "HER2", "LumB", "LumA",
        "LumB", "LumA", "Basal", "LumB", "HER2", "LumA",
        "LumA", "LumB", "LumA", "LumA", "HER2", "LumA",
    ]
    return genes, samples, mat, {"name": "Subtype", "values": subtypes}


def _parse_alteration_cell(cell: Any) -> list[str]:
    """将单个 OncoPrint 单元格解析为去重保序的突变类型列表。"""
    if cell is None:
        return []
    raw_items: list[str] = []
    if isinstance(cell, (list, tuple, set)):
        for it in cell:
            raw_items.extend(_parse_alteration_cell(it))
    else:
        s = str(cell).strip()
        if not s or s.lower() in ("none", "wt", "wildtype", "nan", "0", "-"):
            return []
        for tok in re.split(r"[;,|/]+", s):
            t = tok.strip()
            if t and t.lower() not in ("none", "wt", "wildtype"):
                raw_items.append(t)
    seen: set[str] = set()
    out: list[str] = []
    for item in raw_items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def draw_oncoprint(
    ax,
    spec: dict[str, Any],
    pal: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制癌症基因组 OncoPrint 突变瀑布图（对标 ComplexHeatmap::oncoPrint / maftools，单 ax 四区联动）。"""
    from matplotlib.patches import Patch, Rectangle

    colors, resolved_theme = _resolve_colors_and_theme(pal, theme)
    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border = resolved_theme["semantic"]["border_subtle"]

    raw_genes = spec.get("genes")
    raw_samples = spec.get("samples")
    raw_alts = spec.get("alterations")
    clin_track = spec.get("clinical_track")

    if raw_alts is None:
        genes, samples, raw_alts_mat, default_clin = _default_oncoprint_cohort()
        if clin_track is None:
            clin_track = default_clin
        matrix_parsed: list[list[list[str]]] = [
            [_parse_alteration_cell(c) for c in row] for row in raw_alts_mat
        ]
    else:
        if isinstance(raw_alts, dict):
            genes = [str(g) for g in (raw_genes or list(raw_alts.keys()))]
            if raw_samples:
                samples = [str(s) for s in raw_samples]
            else:
                first_val = next(iter(raw_alts.values()), [])
                if isinstance(first_val, dict):
                    samples = [str(s) for s in first_val.keys()]
                else:
                    samples = [f"S{i + 1:02d}" for i in range(len(first_val))]
            matrix_parsed = []
            for g in genes:
                row_src = raw_alts.get(g, [])
                if isinstance(row_src, dict):
                    matrix_parsed.append([_parse_alteration_cell(row_src.get(s, "")) for s in samples])
                else:
                    row_list = list(row_src)
                    matrix_parsed.append([
                        _parse_alteration_cell(row_list[j] if j < len(row_list) else "")
                        for j in range(len(samples))
                    ])
        else:
            rows_list = list(raw_alts)
            n_g = len(rows_list)
            n_s = max((len(r) for r in rows_list), default=0)
            genes = [str(g) for g in (raw_genes or [f"Gene{i + 1}" for i in range(n_g)])]
            samples = [str(s) for s in (raw_samples or [f"S{j + 1:02d}" for j in range(n_s)])]
            matrix_parsed = [
                [_parse_alteration_cell(rows_list[i][j] if j < len(rows_list[i]) else "") for j in range(len(samples))]
                for i in range(len(genes))
            ]

    n_genes = len(genes)
    n_samples = len(samples)
    if n_genes == 0 or n_samples == 0:
        raise ValueError("oncoprint 需要至少 1 个基因和 1 个样本")

    # 1. 计算每个基因突变率并按降序重排基因行
    gene_counts = [sum(1 for cell in row if cell) for row in matrix_parsed]
    gene_freqs = [100.0 * cnt / max(n_samples, 1) for cnt in gene_counts]
    gene_order = sorted(range(n_genes), key=lambda i: (-gene_freqs[i], i))
    sorted_genes = [genes[i] for i in gene_order]
    sorted_freqs = [gene_freqs[i] for i in gene_order]
    sorted_matrix = [matrix_parsed[i] for i in gene_order]

    # 突变类型标准优先级与高 ΔE 顶刊学术配色（点突变与 CNV 强色相分离，绝不撞色）
    base_alt_colors: dict[str, str] = {
        "Missense": "#2A8C62",
        "Nonsense": "#D63333",
        "Frameshift": "#1F4E8C",
        "Splice": "#D98A1C",
        "Amplification": "#9B2C8E",
        "Deletion": "#43A6DB",
        "Inframe": "#1B8A99",
    }
    cnv_types = {"Amplification", "Deletion", "AMP", "HOMDEL", "CNA", "Gain", "Loss"}
    alt_priority = ["Missense", "Nonsense", "Frameshift", "Splice", "Inframe", "Amplification", "Deletion"]

    present_alts: list[str] = []
    seen_alt_set: set[str] = set()
    multi_hit_cells = 0
    for row in sorted_matrix:
        for cell in row:
            if len(cell) > 1:
                multi_hit_cells += 1
            for a in cell:
                if a not in seen_alt_set:
                    seen_alt_set.add(a)
                    present_alts.append(a)
    present_alts.sort(key=lambda a: (alt_priority.index(a) if a in alt_priority else 99, a))

    alt_color_map: dict[str, str] = {}
    extra_idx = 0
    for a in present_alts:
        if a in base_alt_colors:
            alt_color_map[a] = base_alt_colors[a]
        else:
            alt_color_map[a] = colors[extra_idx % len(colors)]
            extra_idx += 1

    # 2. 经典 OncoPrint 互斥阶梯算法（按排序后基因行高位优先排序样本列）
    def _sample_sort_key(j: int) -> tuple[Any, ...]:
        bits: list[int] = []
        total_hits = 0
        for i in range(n_genes):
            cell = sorted_matrix[i][j]
            if cell:
                total_hits += len(cell)
                bits.append(1)
                top_rank = min(alt_priority.index(a) if a in alt_priority else 50 for a in cell)
                bits.append(100 - top_rank)
            else:
                bits.append(0)
                bits.append(0)
        return tuple(bits) + (total_hits, -j)

    sample_order = sorted(range(n_samples), key=_sample_sort_key, reverse=True)
    sorted_samples = [samples[j] for j in sample_order]
    final_matrix = [[row[j] for j in sample_order] for row in sorted_matrix]

    # 处理可选临床亚型色带
    clin_name = ""
    clin_vals: list[str] = []
    if isinstance(clin_track, dict) and clin_track.get("values"):
        clin_name = str(clin_track.get("name") or "Subtype")
        raw_cv = [str(v) for v in clin_track["values"]]
        if len(raw_cv) == n_samples:
            clin_vals = [raw_cv[j] for j in sample_order]
    elif isinstance(clin_track, list) and len(clin_track) == n_samples:
        clin_name = "Subtype"
        clin_vals = [str(clin_track[j]) for j in sample_order]
    has_clin = bool(clin_vals)

    is_cjk = _has_cjk(spec.get("title", "")) or any(_has_cjk(g) for g in sorted_genes)

    # 关闭外层 ax，使用 4 个严格对齐的 inset_axes 构建四区联动排版
    ax.axis("off")
    x0 = 0.16
    w_mat = 0.62
    x_right = x0 + w_mat + 0.018
    w_right = 0.185

    y_legend_top = 0.105
    if has_clin:
        y_clin = y_legend_top + 0.025
        h_clin = 0.052
        y_mat = y_clin + h_clin + 0.016
        h_mat = 0.525
    else:
        y_clin = 0.0
        h_clin = 0.0
        y_mat = y_legend_top + 0.028
        h_mat = 0.595
    y_top = y_mat + h_mat + 0.022
    h_top = 0.165

    ax_top = ax.inset_axes([x0, y_top, w_mat, h_top])
    ax_mat = ax.inset_axes([x0, y_mat, w_mat, h_mat])
    ax_right = ax.inset_axes([x_right, y_mat, w_right, h_mat])
    ax_clin = ax.inset_axes([x0, y_clin, w_mat, h_clin]) if has_clin else None

    # --- 区域 1：顶部样本突变负荷（TMB）堆叠柱状图 ---
    ax_top.set_facecolor(bg)
    x_pos = np.arange(n_samples, dtype=float)
    bottoms = np.zeros(n_samples, dtype=float)
    for alt in present_alts:
        heights = np.array([sum(1 for i in range(n_genes) if alt in final_matrix[i][j]) for j in range(n_samples)], dtype=float)
        if np.any(heights > 0):
            ax_top.bar(
                x_pos,
                heights,
                bottom=bottoms,
                width=0.80,
                color=alt_color_map[alt],
                edgecolor="none",
                zorder=3,
            )
            bottoms += heights
    max_tmb = max(float(np.max(bottoms)), 1.0)
    ax_top.set_xlim(-0.5, n_samples - 0.5)
    ax_top.set_ylim(0, max_tmb * 1.18)
    ax_top.set_xticks([])
    ax_top.yaxis.set_major_locator(plt_max_n_locator(3, integer=True))
    ax_top.tick_params(axis="y", labelsize=7.0, colors=sec, length=2.2, width=0.6)
    ax_top.set_ylabel(_sanitize("突变负荷" if is_cjk else "TMB"), fontsize=7.5, color=sec, labelpad=3)
    for sp_name in ("top", "right", "bottom"):
        ax_top.spines[sp_name].set_visible(False)
    ax_top.spines["left"].set_color(border)
    ax_top.spines["left"].set_linewidth(0.7)

    # --- 区域 2：中部 OncoPrint 主矩阵（浅灰底格 + 全格色块 + 同格多突变内嵌条） ---
    ax_mat.set_facecolor(bg)
    cell_w = 0.84
    cell_h = 0.80
    bg_cell_color = "#ECEFF4"
    for i in range(n_genes):
        for j in range(n_samples):
            ax_mat.add_patch(
                Rectangle(
                    (j - cell_w / 2.0, i - cell_h / 2.0),
                    cell_w,
                    cell_h,
                    facecolor=bg_cell_color,
                    edgecolor="none",
                    zorder=1,
                )
            )
            cell = final_matrix[i][j]
            if not cell:
                continue
            if len(cell) == 1:
                a0 = cell[0]
                is_cnv = a0 in cnv_types
                h_draw = cell_h if is_cnv else cell_h * 0.82
                ax_mat.add_patch(
                    Rectangle(
                        (j - cell_w / 2.0, i - h_draw / 2.0),
                        cell_w,
                        h_draw,
                        facecolor=alt_color_map[a0],
                        edgecolor="none",
                        zorder=2,
                    )
                )
            else:
                # 多突变策略：CNV 作为全高底层，点突变作为清晰居中细条（或均分上下半格）
                cnvs = [a for a in cell if a in cnv_types]
                pts = [a for a in cell if a not in cnv_types]
                if cnvs and pts:
                    # 底层 CNV 全高
                    ax_mat.add_patch(
                        Rectangle(
                            (j - cell_w / 2.0, i - cell_h / 2.0),
                            cell_w,
                            cell_h,
                            facecolor=alt_color_map[cnvs[0]],
                            edgecolor="none",
                            zorder=2,
                        )
                    )
                    # 内层点突变居中高对比细条
                    inner_h = cell_h * 0.36
                    n_pts = len(pts)
                    step_h = inner_h / max(n_pts, 1)
                    y_start = i - inner_h / 2.0
                    for k, pa in enumerate(pts):
                        ax_mat.add_patch(
                            Rectangle(
                                (j - cell_w * 0.48, y_start + k * step_h),
                                cell_w * 0.96,
                                step_h,
                                facecolor=alt_color_map[pa],
                                edgecolor=bg,
                                linewidth=0.35,
                                zorder=3 + k,
                            )
                        )
                else:
                    # 同类多突变：清晰上下分段色块，互不盖死
                    n_sub = len(cell)
                    sub_h = cell_h / n_sub
                    y_start = i - cell_h / 2.0
                    for k, a in enumerate(cell):
                        ax_mat.add_patch(
                            Rectangle(
                                (j - cell_w / 2.0, y_start + k * sub_h),
                                cell_w,
                                sub_h,
                                facecolor=alt_color_map[a],
                                edgecolor=bg,
                                linewidth=0.3,
                                zorder=2 + k,
                            )
                        )

    ax_mat.set_xlim(-0.5, n_samples - 0.5)
    ax_mat.set_ylim(n_genes - 0.5, -0.5)
    ax_mat.set_yticks(np.arange(n_genes))
    ax_mat.set_yticklabels([_sanitize(g) for g in sorted_genes], fontsize=8.0, fontweight="bold", fontstyle="italic", color=ink)
    ax_mat.set_xticks([])
    ax_mat.tick_params(axis="y", length=0, pad=4)
    for sp in ax_mat.spines.values():
        sp.set_visible(False)

    # --- 区域 3：右侧基因突变频率水平条形图 ---
    ax_right.set_facecolor(bg)
    y_pos = np.arange(n_genes, dtype=float)
    bar_color = colors[0] if colors else "#2B5B84"
    ax_right.barh(y_pos, sorted_freqs, height=0.66, color=bar_color, alpha=0.82, edgecolor="none", zorder=2)
    max_freq = max(max(sorted_freqs), 10.0)
    ax_right.set_xlim(0.0, max_freq * 1.48)
    ax_right.set_ylim(n_genes - 0.5, -0.5)
    ax_right.set_yticks([])
    ax_right.set_xticks([])
    for i, fq in enumerate(sorted_freqs):
        ax_right.text(
            fq + max_freq * 0.04,
            i,
            f"{fq:.1f}%",
            va="center",
            ha="left",
            fontsize=7.2,
            color=ink,
            fontweight="medium",
        )
    ax_right.set_xlabel(_sanitize("突变率" if is_cjk else "Freq (%)"), fontsize=7.2, color=sec, labelpad=2)
    for sp_name in ("top", "right", "bottom"):
        ax_right.spines[sp_name].set_visible(False)
    ax_right.spines["left"].set_color(border)
    ax_right.spines["left"].set_linewidth(0.6)

    # --- 区域 4：底部可选临床亚型色带 ---
    clin_palette_map: dict[str, str] = {}
    if ax_clin is not None:
        ax_clin.set_facecolor(bg)
        uniq_clin: list[str] = []
        for v in clin_vals:
            if v not in uniq_clin:
                uniq_clin.append(v)
        clin_swatch = ["#4E79A7", "#F28E2B", "#E15759", "#76B7B2", "#59A14F", "#EDC948", "#B07AA1"]
        for idx_c, cv in enumerate(uniq_clin):
            clin_palette_map[cv] = clin_swatch[idx_c % len(clin_swatch)]
        for j, cv in enumerate(clin_vals):
            ax_clin.add_patch(
                Rectangle(
                    (j - cell_w / 2.0, -0.40),
                    cell_w,
                    0.80,
                    facecolor=clin_palette_map[cv],
                    edgecolor="none",
                    zorder=2,
                )
            )
        ax_clin.set_xlim(-0.5, n_samples - 0.5)
        ax_clin.set_ylim(-0.5, 0.5)
        ax_clin.set_yticks([0.0])
        ax_clin.set_yticklabels([_sanitize(clin_name)], fontsize=7.5, fontweight="bold", color=sec)
        ax_clin.set_xticks([])
        ax_clin.tick_params(axis="y", length=0, pad=4)
        for sp in ax_clin.spines.values():
            sp.set_visible(False)

    # --- 底部双行语义分组图例（上行突变类型 / 下行临床亚型，彻底避免混排） ---
    alt_handles = [Patch(facecolor="none", edgecolor="none", label=_sanitize("突变类型:" if is_cjk else "Alterations:"))] + [
        Patch(facecolor=alt_color_map[a], edgecolor="none", label=_sanitize(a))
        for a in present_alts
    ]
    if has_clin and clin_palette_map:
        leg_alt = ax.legend(
            handles=alt_handles,
            loc="lower center",
            bbox_to_anchor=(0.49, 0.048),
            ncol=len(alt_handles),
            frameon=False,
            fontsize=6.7,
            handlelength=1.0,
            handleheight=0.72,
            columnspacing=0.85,
            handletextpad=0.35,
        )
        ax.add_artist(leg_alt)
        clin_handles = [Patch(facecolor="none", edgecolor="none", label=_sanitize(f"{clin_name}:"))] + [
            Patch(facecolor=hx, edgecolor="none", label=_sanitize(str(cv)))
            for cv, hx in clin_palette_map.items()
        ]
        ax.legend(
            handles=clin_handles,
            loc="lower center",
            bbox_to_anchor=(0.49, -0.004),
            ncol=len(clin_handles),
            frameon=False,
            fontsize=6.7,
            handlelength=1.0,
            handleheight=0.72,
            columnspacing=0.95,
            handletextpad=0.35,
        )
    else:
        ax.legend(
            handles=alt_handles,
            loc="lower center",
            bbox_to_anchor=(0.49, 0.015),
            ncol=len(alt_handles),
            frameon=False,
            fontsize=6.8,
            handlelength=1.0,
            handleheight=0.75,
            columnspacing=0.9,
            handletextpad=0.35,
        )

    title_str = str(spec.get("title") or "")
    if title_str:
        ax.text(
            0.50,
            0.985,
            _sanitize(title_str),
            transform=ax.transAxes,
            ha="center",
            va="top",
            fontsize=10.2,
            fontweight="bold",
            color=ink,
        )

    return {
        "stats": {
            "kind": "oncoprint",
            "n_genes": n_genes,
            "n_samples": n_samples,
            "sorted_genes": sorted_genes,
            "sorted_samples": sorted_samples,
            "gene_frequencies": {g: round(f, 2) for g, f in zip(sorted_genes, sorted_freqs)},
            "alteration_types": present_alts,
            "multi_hit_cells": multi_hit_cells,
            "has_clinical_track": has_clin,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def plt_max_n_locator(nbins: int, *, integer: bool = False):
    """按需返回 matplotlib MaxNLocator，避免顶层重导入。"""
    from matplotlib.ticker import MaxNLocator
    return MaxNLocator(nbins=nbins, integer=integer)


def _compute_gsea_running_es(
    scores: np.ndarray,
    hits: list[int],
    *,
    weight_p: float = 1.0,
    n_perm: int = 200,
    seed: int = 20261229,
) -> dict[str, Any]:
    """按 Subramanian 2005 加权随机游走公式计算 Running ES、ES、NES 与置换检验 p 值。"""
    n_genes = int(scores.size)
    valid_hits = sorted({int(h) for h in hits if 0 <= int(h) < n_genes})
    n_h = len(valid_hits)
    if n_h == 0 or n_h >= n_genes:
        return {
            "running_es": np.zeros(n_genes, dtype=float),
            "es": 0.0,
            "nes": 0.0,
            "p_value": 1.0,
            "peak_rank": 0,
            "hits": valid_hits,
        }

    is_hit = np.zeros(n_genes, dtype=bool)
    is_hit[valid_hits] = True
    weights = np.abs(scores) ** weight_p
    hit_weights = np.where(is_hit, weights, 0.0)
    n_r = float(np.sum(hit_weights))
    if n_r <= 1e-12:
        hit_inc = np.where(is_hit, 1.0 / n_h, 0.0)
    else:
        hit_inc = hit_weights / n_r
    miss_dec = np.where(is_hit, 0.0, 1.0 / float(n_genes - n_h))
    running = np.cumsum(hit_inc - miss_dec)

    peak_idx = int(np.argmax(np.abs(running)))
    es = float(running[peak_idx])

    # 向量化确定性置换检验估计 NES 与名义 p 值
    rng = np.random.default_rng(seed + n_h * 31 + (valid_hits[0] if valid_hits else 0))
    null_es = np.empty(n_perm, dtype=float)
    w_abs = weights
    miss_step = 1.0 / float(n_genes - n_h)
    for k in range(n_perm):
        perm_hits = rng.choice(n_genes, size=n_h, replace=False)
        mask = np.zeros(n_genes, dtype=bool)
        mask[perm_hits] = True
        hw = np.where(mask, w_abs, 0.0)
        nr_k = float(np.sum(hw))
        inc_k = (hw / nr_k) if nr_k > 1e-12 else np.where(mask, 1.0 / n_h, 0.0)
        steps = inc_k - np.where(mask, 0.0, miss_step)
        cs = np.cumsum(steps)
        null_es[k] = float(cs[int(np.argmax(np.abs(cs)))])

    if es >= 0.0:
        same_sign = null_es[null_es >= 0.0]
        mean_null = float(np.mean(same_sign)) if same_sign.size > 0 else 0.25
        nes = es / max(mean_null, 1e-6)
        p_val = float((np.sum(null_es >= es) + 1.0) / (n_perm + 1.0))
    else:
        same_sign = null_es[null_es <= 0.0]
        mean_null = float(np.mean(np.abs(same_sign))) if same_sign.size > 0 else 0.25
        nes = es / max(mean_null, 1e-6)
        p_val = float((np.sum(null_es <= es) + 1.0) / (n_perm + 1.0))

    return {
        "running_es": running,
        "es": es,
        "nes": float(nes),
        "p_value": float(np.clip(p_val, 1e-4, 1.0)),
        "peak_rank": peak_idx,
        "hits": valid_hits,
    }


def _default_gsea_data() -> tuple[np.ndarray, list[dict[str, Any]]]:
    """内置 3 条经典肿瘤信号通路 GSEA 确定性演示数据（N=400）。"""
    n_genes = 400
    x = np.linspace(0.0, 1.0, n_genes)
    scores = 3.2 * np.exp(-3.6 * x) - 2.9 * np.exp(-3.6 * (1.0 - x)) + 0.35 * np.cos(np.pi * x)
    scores = np.sort(scores)[::-1]
    pathways = [
        {
            "name": "HALLMARK_E2F_TARGETS",
            "hits": [3, 6, 9, 12, 16, 19, 24, 28, 33, 39, 44, 52, 61, 74, 88, 105, 132, 168, 215, 290],
        },
        {
            "name": "HALLMARK_MYC_TARGETS_V1",
            "hits": [5, 11, 18, 25, 31, 41, 49, 58, 67, 79, 92, 110, 128, 155, 190, 245, 310, 355],
        },
        {
            "name": "HALLMARK_INTERFERON_ALPHA",
            "hits": [65, 145, 210, 255, 285, 305, 320, 332, 341, 349, 356, 362, 368, 374, 379, 384, 389, 394],
        },
    ]
    return scores, pathways


def draw_gsea_enrichment(
    ax,
    spec: dict[str, Any],
    pal: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制 GSEA 基因集富集分析三层联动图（Running ES + 基因命中 Barcode + 排秩指标面积图，单 ax 内嵌）。"""
    colors, resolved_theme = _resolve_colors_and_theme(pal, theme)
    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border = resolved_theme["semantic"]["border_subtle"]

    raw_pathways = spec.get("pathways")
    raw_scores = spec.get("scores")

    if not raw_pathways:
        scores, raw_pathways = _default_gsea_data()
    else:
        raw_pathways = list(raw_pathways)[:4]
        if raw_scores is not None:
            scores = np.asarray(raw_scores, dtype=float)
        else:
            # 尝试从第一条通路读取 scores 或按 running_es/hits 推断长度
            first_pw = raw_pathways[0]
            if first_pw.get("scores") is not None:
                scores = np.asarray(first_pw["scores"], dtype=float)
            elif first_pw.get("running_es") is not None:
                n_est = len(first_pw["running_es"])
                scores = np.linspace(2.5, -2.5, n_est)
            else:
                max_hit = max((max(pw.get("hits") or [100]) for pw in raw_pathways), default=200)
                n_est = max(int(spec.get("n_genes") or (max_hit + 40)), 50)
                scores = np.linspace(2.5, -2.5, n_est)

    n_genes = int(scores.size)
    if n_genes < 10:
        raise ValueError("gsea_enrichment 需要至少 10 个排秩基因")

    # 计算或读取每条通路的 Running ES、ES、NES 与 p 值
    pw_results: list[dict[str, Any]] = []
    raw_pvals: list[float] = []
    for idx_pw, pw in enumerate(raw_pathways):
        name = str(pw.get("name") or f"Pathway {idx_pw + 1}")
        pw_scores = np.asarray(pw["scores"], dtype=float) if pw.get("scores") is not None else scores
        hits = [int(h) for h in (pw.get("hits") or []) if 0 <= int(h) < n_genes]
        if pw.get("running_es") is not None:
            res_curve = np.asarray(pw["running_es"], dtype=float)
            peak_idx = int(np.argmax(np.abs(res_curve))) if res_curve.size > 0 else 0
            es = float(pw["es"]) if pw.get("es") is not None else float(res_curve[peak_idx])
            nes = float(pw["nes"]) if pw.get("nes") is not None else float(es * 2.4)
            p_val = float(pw["p_value"]) if pw.get("p_value") is not None else 0.01
        else:
            calc = _compute_gsea_running_es(pw_scores, hits, weight_p=float(spec.get("weight_p", 1.0)), seed=20261229 + idx_pw * 17)
            res_curve = calc["running_es"]
            es = calc["es"]
            nes = calc["nes"]
            p_val = calc["p_value"]
            peak_idx = calc["peak_rank"]
            hits = calc["hits"]
        raw_pvals.append(p_val)
        pw_results.append({
            "name": name,
            "running_es": res_curve,
            "es": es,
            "nes": nes,
            "p_value": p_val,
            "fdr_q": float(pw["fdr_q"]) if pw.get("fdr_q") is not None else (float(pw["fdr"]) if pw.get("fdr") is not None else None),
            "peak_rank": peak_idx,
            "hits": hits,
            "color": colors[idx_pw % len(colors)],
        })

    # 若未显式提供 FDR q，按 BH 校正计算
    adj_fdrs = stats_engine.adjust_pvalues(raw_pvals, method="fdr_bh")
    for idx_pw, pr in enumerate(pw_results):
        if pr["fdr_q"] is None:
            pr["fdr_q"] = float(adj_fdrs[idx_pw])

    is_cjk = _has_cjk(spec.get("title", "")) or any(_has_cjk(pr["name"]) for pr in pw_results)

    # 关闭外层 ax，构建三层严格共享 X 轴的 inset_axes（自适应半栏宽度，左缘预留充足呼吸空间）
    from matplotlib.lines import Line2D

    ax.axis("off")
    fig_panel_w = float(ax.figure.get_figwidth() * ax.get_position().width)
    is_compact_panel = fig_panel_w < 5.2
    x_left = 0.175 if is_compact_panel else 0.135
    width = 0.795 if is_compact_panel else 0.835
    ax_es = ax.inset_axes([x_left, 0.475, width, 0.425])
    ax_hit = ax.inset_axes([x_left, 0.295, width, 0.150])
    ax_rk = ax.inset_axes([x_left, 0.088, width, 0.178])

    ranks = np.arange(n_genes, dtype=float)

    # --- 上层：Running Enrichment Score 多通路曲线 ---
    ax_es.set_facecolor(bg)
    ax_es.axhline(0.0, color=sec, linestyle="--", linewidth=0.75, alpha=0.65, zorder=1)

    all_y_vals: list[float] = [0.0]
    for idx_pw, pr in enumerate(pw_results):
        y_arr = pr["running_es"]
        all_y_vals.extend([float(np.min(y_arr)), float(np.max(y_arr))])
        ax_es.plot(ranks, y_arr, color=pr["color"], linewidth=1.85, label=_sanitize(pr["name"]), zorder=3 + idx_pw)
        ax_es.scatter([pr["peak_rank"]], [pr["es"]], color=pr["color"], s=20, edgecolor=bg, linewidth=0.6, zorder=8)

    # 主通路峰顶垂直指示虚线
    primary = max(pw_results, key=lambda d: abs(d["es"]))
    ax_es.axvline(primary["peak_rank"], color=primary["color"], linestyle=":", linewidth=1.0, alpha=0.75, zorder=2)

    y_min = min(all_y_vals)
    y_max = max(all_y_vals)
    y_span = max(y_max - y_min, 0.4)
    ax_es.set_xlim(0, n_genes - 1)
    # 底部额外预留图例安全走廊，防止半栏压缩下统计图例压曲线或贴底边
    ax_es.set_ylim(y_min - (0.34 if is_compact_panel else 0.24) * y_span, y_max + 0.18 * y_span)
    ax_es.set_xticks([])
    ax_es.set_ylabel(_sanitize("富集得分 (ES)" if is_cjk else "Enrichment Score"), fontsize=7.6 if is_compact_panel else 8.0, color=ink, labelpad=5)
    ax_es.tick_params(axis="y", labelsize=6.8 if is_compact_panel else 7.2, colors=sec, length=2.4, width=0.6)
    for sp_name in ("top", "right"):
        ax_es.spines[sp_name].set_visible(False)
    for sp_name in ("left", "bottom"):
        ax_es.spines[sp_name].set_color(border)
        ax_es.spines[sp_name].set_linewidth(0.7)

    # 带彩色曲线色标的完整通路图例 + NES/FDR 统计（智能剥离公共重复前缀 HALLMARK_，严禁暴力截断 ...）
    all_hallmark = len(pw_results) >= 2 and all(str(pr["name"]).startswith("HALLMARK_") for pr in pw_results)
    leg_handles: list[Any] = []
    for pr in pw_results:
        disp_nm = str(pr["name"])[len("HALLMARK_"):] if all_hallmark else str(pr["name"])
        disp_nm = disp_nm.replace("_", " ") if is_compact_panel and len(disp_nm) > 18 else disp_nm
        q_str = "<0.001" if pr["fdr_q"] < 0.001 else f"{pr['fdr_q']:.3f}"
        lbl = f"{_sanitize(disp_nm)} (NES={_fmt_signed(pr['nes'], 2)}, q={q_str})"
        leg_handles.append(Line2D([0], [0], color=pr["color"], linewidth=2.0, label=lbl))

    ax_es.legend(
        handles=leg_handles,
        loc="lower left",
        bbox_to_anchor=(0.012, 0.025),
        frameon=True,
        facecolor=bg,
        edgecolor=border,
        framealpha=0.95,
        fontsize=5.8 if is_compact_panel else 6.6,
        handlelength=1.4,
        handletextpad=0.5,
        borderpad=0.38,
        labelspacing=0.32,
    ).set_zorder(12)

    # --- 中层：各通路独立行轨基因命中 Barcode 带 ---
    ax_hit.set_facecolor(bg)
    n_pw = len(pw_results)
    for idx_pw, pr in enumerate(pw_results):
        y_lo = n_pw - 1 - idx_pw + 0.12
        y_hi = n_pw - 1 - idx_pw + 0.88
        if pr["hits"]:
            ax_hit.vlines(pr["hits"], y_lo, y_hi, color=pr["color"], linewidth=0.95, alpha=0.88, zorder=3)
        if idx_pw < n_pw - 1:
            ax_hit.axhline(n_pw - 1 - idx_pw, color=border, linewidth=0.45, alpha=0.7)
    ax_hit.set_xlim(0, n_genes - 1)
    ax_hit.set_ylim(0.0, float(n_pw))
    ax_hit.set_xticks([])
    ax_hit.set_yticks([])
    ax_hit.set_ylabel(_sanitize("命中基因" if is_cjk else "Hits"), fontsize=7.2 if is_compact_panel else 7.5, color=sec, labelpad=6)
    for sp in ax_hit.spines.values():
        sp.set_color(border)
        sp.set_linewidth(0.6)

    # --- 下层：Ranked List Metric 灰色面积峰分布图 + 零交叉点标注 ---
    ax_rk.set_facecolor(bg)
    ax_rk.fill_between(ranks, 0.0, scores, color="#9AA5B4", alpha=0.55, zorder=2)
    ax_rk.plot(ranks, scores, color="#5C6B7A", linewidth=0.8, zorder=3)
    ax_rk.axhline(0.0, color=sec, linewidth=0.65, alpha=0.7, zorder=1)

    # 寻找零交叉点并横向偏移避开虚线，叠加高不透明白底遮罩
    zero_cross = int(np.argmin(np.abs(scores)))
    for k in range(n_genes - 1):
        if (scores[k] >= 0 and scores[k + 1] <= 0) or (scores[k] <= 0 and scores[k + 1] >= 0):
            zero_cross = k
            break
    ax_rk.axvline(zero_cross, color=sec, linestyle="--", linewidth=0.75, alpha=0.8, zorder=4)
    zc_lbl = f"零点 {zero_cross}" if is_cjk else f"Zero: {zero_cross}"
    zc_frac = zero_cross / max(n_genes - 1, 1)
    if zc_frac <= 0.65:
        zc_x, zc_ha = min(0.84, zc_frac + 0.025), "left"
    else:
        zc_x, zc_ha = max(0.16, zc_frac - 0.025), "right"
    ax_rk.text(
        zc_x,
        0.88,
        _sanitize(zc_lbl),
        transform=ax_rk.transAxes,
        ha=zc_ha,
        va="top",
        fontsize=6.3 if is_compact_panel else 6.6,
        color=sec,
        bbox={"boxstyle": "round,pad=0.16", "fc": bg, "ec": "none", "alpha": 0.94},
        zorder=8,
    )
    # 排秩曲线自左上斜降至右下：正相关置于左下空白，负相关置于右上空白，100% 绝不压线
    ax_rk.text(0.015, 0.09, _sanitize("正相关" if is_cjk else "Positively correlated"), transform=ax_rk.transAxes, ha="left", va="bottom", fontsize=6.2 if is_compact_panel else 6.5, fontweight="bold", color="#B83B2A", zorder=7)
    ax_rk.text(0.985, 0.90, _sanitize("负相关" if is_cjk else "Negatively correlated"), transform=ax_rk.transAxes, ha="right", va="top", fontsize=6.2 if is_compact_panel else 6.5, fontweight="bold", color="#2B5B84", zorder=7)

    ax_rk.set_xlim(0, n_genes - 1)
    s_min, s_max = float(np.min(scores)), float(np.max(scores))
    s_span = max(s_max - s_min, 1.0)
    ax_rk.set_ylim(s_min - 0.18 * s_span, s_max + 0.18 * s_span)
    ax_rk.yaxis.set_major_locator(plt_max_n_locator(3, integer=True))
    ax_rk.set_xlabel(_sanitize(spec.get("xlabel") or ("基因排秩位置" if is_cjk else "Rank in Ordered Dataset")), fontsize=7.6 if is_compact_panel else 8.0, color=ink, labelpad=3)
    ax_rk.set_ylabel(_sanitize(spec.get("metric_label") or ("排秩指标" if is_cjk else "Metric")), fontsize=7.2 if is_compact_panel else 7.5, color=sec, labelpad=6)
    ax_rk.tick_params(axis="both", labelsize=6.6 if is_compact_panel else 7.0, colors=sec, length=2.2, width=0.6)
    for sp_name in ("top", "right"):
        ax_rk.spines[sp_name].set_visible(False)
    for sp_name in ("left", "bottom"):
        ax_rk.spines[sp_name].set_color(border)
        ax_rk.spines[sp_name].set_linewidth(0.7)

    title_str = str(spec.get("title") or "")
    if title_str:
        ax.text(
            0.52,
            0.975,
            _sanitize(title_str),
            transform=ax.transAxes,
            ha="center",
            va="top",
            fontsize=10.2,
            fontweight="bold",
            color=ink,
        )

    return {
        "stats": {
            "kind": "gsea_enrichment",
            "n_genes": n_genes,
            "n_pathways": n_pw,
            "zero_cross_rank": zero_cross,
            "pathways": [
                {
                    "name": pr["name"],
                    "es": round(float(pr["es"]), 4),
                    "nes": round(float(pr["nes"]), 4),
                    "p_value": round(float(pr["p_value"]), 4),
                    "fdr_q": round(float(pr["fdr_q"]), 4),
                    "peak_rank": int(pr["peak_rank"]),
                    "n_hits": len(pr["hits"]),
                }
                for pr in pw_results
            ],
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def draw_raincloud(
    ax,
    spec: dict[str, Any],
    pal: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制 Raincloud 云雨图（半小提琴核密度 KDE + 精致窄箱线图 + 确定性抖动散点 + 自动显著性统计括号）。"""
    from matplotlib.patches import Rectangle

    colors, resolved_theme = _resolve_colors_and_theme(pal, theme)
    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    border = resolved_theme["semantic"]["border_subtle"]

    # 解析输入分组数据（支持 data: dict、groups=[{label, values}] 兼容 figure_chart --csv，或 groups + values）
    groups: list[str] = []
    arrays: list[np.ndarray] = []
    if isinstance(spec.get("data"), dict) and spec["data"]:
        for k, vals in spec["data"].items():
            arr = stats_engine._clean_finite(vals)
            if arr.size > 0:
                groups.append(str(k))
                arrays.append(arr)
    elif isinstance(spec.get("groups"), list) and spec["groups"] and isinstance(spec["groups"][0], dict):
        for idx_g, g_obj in enumerate(spec["groups"]):
            if not isinstance(g_obj, dict):
                continue
            vals = g_obj.get("values")
            if vals is None:
                continue
            arr = stats_engine._clean_finite(vals)
            if arr.size > 0:
                lbl = g_obj.get("label") or g_obj.get("name") or f"Group {idx_g + 1}"
                groups.append(str(lbl))
                arrays.append(arr)
    elif spec.get("groups") and spec.get("values"):
        for k, vals in zip(spec["groups"], spec["values"]):
            arr = stats_engine._clean_finite(vals)
            if arr.size > 0:
                groups.append(str(k))
                arrays.append(arr)
    else:
        rng_demo = np.random.default_rng(20261229)
        groups = ["Control", "Low Dose", "High Dose"]
        arrays = [
            rng_demo.normal(12.0, 2.2, size=32),
            rng_demo.normal(15.2, 2.4, size=32),
            rng_demo.normal(18.8, 2.1, size=32),
        ]

    n_groups = len(groups)
    if n_groups == 0:
        raise ValueError("raincloud 需要至少 1 组有效数值数据")

    orientation = str(spec.get("orientation") or "vertical").strip().lower()
    if orientation not in ("vertical", "horizontal"):
        orientation = "vertical"
    is_horiz = orientation == "horizontal"
    show_stats = bool(spec.get("show_stats", True))
    show_mean = bool(spec.get("show_mean", True))

    ax.set_facecolor(bg)
    ax.set_axisbelow(True)

    global_min = min(float(np.min(a)) for a in arrays)
    global_max = max(float(np.max(a)) for a in arrays)
    val_span = max(global_max - global_min, 1e-6)

    group_summaries: list[dict[str, Any]] = []
    for i, (g_name, arr) in enumerate(zip(groups, arrays)):
        col = colors[i % len(colors)]
        q1, med, q3 = np.percentile(arr, [25.0, 50.0, 75.0])
        iqr = max(float(q3 - q1), 1e-6)
        mean_v = float(np.mean(arr))
        sd_v = float(np.std(arr, ddof=1)) if arr.size > 1 else 0.0
        lo_whisker = float(np.min(arr[arr >= q1 - 1.5 * iqr])) if np.any(arr >= q1 - 1.5 * iqr) else float(np.min(arr))
        hi_whisker = float(np.max(arr[arr <= q3 + 1.5 * iqr])) if np.any(arr <= q3 + 1.5 * iqr) else float(np.max(arr))

        group_summaries.append({
            "group": g_name,
            "n": int(arr.size),
            "mean": round(mean_v, 4),
            "sd": round(sd_v, 4),
            "median": round(float(med), 4),
            "q1": round(float(q1), 4),
            "q3": round(float(q3), 4),
        })

        # 1) 云（Cloud）：基于 scipy.stats.gaussian_kde 的平滑半小提琴轮廓（严格裁切在观测值合理延展范围内）
        pad = 0.15 * max(iqr, sd_v, val_span * 0.05)
        grid_lo = float(np.min(arr)) - pad
        grid_hi = float(np.max(arr)) + pad
        grid = np.linspace(grid_lo, grid_hi, 160)
        if arr.size >= 2 and float(np.std(arr)) > 1e-9:
            try:
                kde = sp_stats.gaussian_kde(arr)
                dens = kde(grid)
            except Exception:
                dens = np.exp(-0.5 * ((grid - mean_v) / max(sd_v, 1e-3)) ** 2)
        else:
            dens = np.exp(-0.5 * ((grid - mean_v) / max(val_span * 0.05, 1e-3)) ** 2)
        dens_max = float(np.max(dens))
        dens_norm = (dens / dens_max * 0.34) if dens_max > 0 else np.zeros_like(dens)

        base_cloud = i + 0.065
        if not is_horiz:
            ax.fill_betweenx(grid, base_cloud, base_cloud + dens_norm, color=col, alpha=0.34, edgecolor="none", zorder=2)
            ax.plot(base_cloud + dens_norm, grid, color=col, linewidth=1.25, zorder=3)
            ax.plot([base_cloud, base_cloud], [grid_lo, grid_hi], color=col, linewidth=0.75, alpha=0.6, zorder=3)
        else:
            ax.fill_between(grid, base_cloud, base_cloud + dens_norm, color=col, alpha=0.34, edgecolor="none", zorder=2)
            ax.plot(grid, base_cloud + dens_norm, color=col, linewidth=1.25, zorder=3)
            ax.plot([grid_lo, grid_hi], [base_cloud, base_cloud], color=col, linewidth=0.75, alpha=0.6, zorder=3)

        # 2) 伞/盒（Box）：紧贴中线的精致窄箱线图 + 均值菱形
        box_w = 0.09
        if not is_horiz:
            ax.plot([i, i], [lo_whisker, q1], color=ink, linewidth=1.0, zorder=4)
            ax.plot([i, i], [q3, hi_whisker], color=ink, linewidth=1.0, zorder=4)
            ax.plot([i - 0.028, i + 0.028], [lo_whisker, lo_whisker], color=ink, linewidth=0.9, zorder=4)
            ax.plot([i - 0.028, i + 0.028], [hi_whisker, hi_whisker], color=ink, linewidth=0.9, zorder=4)
            ax.add_patch(
                Rectangle(
                    (i - box_w / 2.0, q1),
                    box_w,
                    max(q3 - q1, 1e-6),
                    facecolor=bg,
                    edgecolor=ink,
                    linewidth=1.05,
                    zorder=5,
                )
            )
            ax.plot([i - box_w / 2.0, i + box_w / 2.0], [med, med], color=col, linewidth=1.9, zorder=6)
            if show_mean:
                ax.scatter([i], [mean_v], marker="D", s=22, facecolor=bg, edgecolor=ink, linewidth=0.95, zorder=7)
        else:
            ax.plot([lo_whisker, q1], [i, i], color=ink, linewidth=1.0, zorder=4)
            ax.plot([q3, hi_whisker], [i, i], color=ink, linewidth=1.0, zorder=4)
            ax.plot([lo_whisker, lo_whisker], [i - 0.028, i + 0.028], color=ink, linewidth=0.9, zorder=4)
            ax.plot([hi_whisker, hi_whisker], [i - 0.028, i + 0.028], color=ink, linewidth=0.9, zorder=4)
            ax.add_patch(
                Rectangle(
                    (q1, i - box_w / 2.0),
                    max(q3 - q1, 1e-6),
                    box_w,
                    facecolor=bg,
                    edgecolor=ink,
                    linewidth=1.05,
                    zorder=5,
                )
            )
            ax.plot([med, med], [i - box_w / 2.0, i + box_w / 2.0], color=col, linewidth=1.9, zorder=6)
            if show_mean:
                ax.scatter([mean_v], [i], marker="D", s=22, facecolor=bg, edgecolor=ink, linewidth=0.95, zorder=7)

        # 3) 雨（Rain）：确定性种子均匀抖动散点（位于中线另一侧，绝不遮挡半小提琴与箱线图）
        rng_j = np.random.default_rng(20261229 + i * 97)
        jitter = rng_j.uniform(i - 0.34, i - 0.105, size=arr.size)
        if not is_horiz:
            ax.scatter(jitter, arr, s=16, color=col, alpha=0.66, edgecolors=bg, linewidths=0.35, zorder=4)
        else:
            ax.scatter(arr, jitter, s=16, color=col, alpha=0.66, edgecolors=bg, linewidths=0.35, zorder=4)

    # 4) 自动显著性统计桥接与防重叠显著性括号
    omnibus_p: float | None = None
    omnibus_obj: dict[str, Any] | None = None
    method_used: str | None = None
    raw_pairs: list[dict[str, Any]] = []
    pairwise_out: list[dict[str, Any]] = []
    brackets_out: list[dict[str, Any]] = []
    n_tiers = 0

    if show_stats and n_groups >= 2:
        grp_dict = {g: arr.tolist() for g, arr in zip(groups, arrays)}
        stat_method = str(spec.get("stat_method") or "auto").strip().lower()
        try:
            cmp_res = stats_engine.compare_multiple_groups(grp_dict, method=stat_method, correction="holm")
            method_used = cmp_res.get("method_used")
            if isinstance(cmp_res.get("omnibus"), dict):
                omnibus_obj = cmp_res["omnibus"]
                if omnibus_obj.get("p_value") is not None:
                    omnibus_p = float(omnibus_obj["p_value"])
            raw_pairs = list(cmp_res.get("comparisons") or [])
        except Exception:
            raw_pairs = []

        # 按跨度从小到大排布，最多绘制 4 个代表性显著性括号避免过度拥挤
        parsed_pairs: list[tuple[int, int, float, str]] = []
        for pw in raw_pairs:
            g1, g2 = str(pw.get("group_a") or ""), str(pw.get("group_b") or "")
            if g1 in groups and g2 in groups:
                i1, i2 = groups.index(g1), groups.index(g2)
                if i1 > i2:
                    i1, i2 = i2, i1
                pv = float(pw.get("p_adj") if pw.get("p_adj") is not None else pw.get("p_raw", 1.0))
                stars = stats_engine.p_to_stars(pv, four_star=False)
                parsed_pairs.append((i1, i2, pv, stars))
                pairwise_out.append({
                    "group_a": groups[i1],
                    "group_b": groups[i2],
                    "p_value": round(pv, 5),
                    "stars": stars,
                })

        # 若对数超过 6 组，优先展示显著对，否则展示最多 6 对；4 组全两两（6 对）完整保留
        if len(parsed_pairs) > 6:
            sig_only = [p for p in parsed_pairs if p[2] < 0.05]
            chosen = (sig_only[:6] if sig_only else parsed_pairs[:6])
        else:
            chosen = parsed_pairs
        chosen.sort(key=lambda t: (t[1] - t[0], t[0]))

        # 区间贪心分层：同层 X 区间不重叠（留 0.15 间隔）可复用同一高度，既紧凑又严格零碰撞
        tier_intervals: list[list[tuple[int, int]]] = []
        placed: list[tuple[int, int, int, float, str]] = []
        for i1, i2, pv, stars in chosen:
            t_idx = 0
            while True:
                if t_idx >= len(tier_intervals):
                    tier_intervals.append([])
                conflict = any(not (i2 < a or i1 > b) for a, b in tier_intervals[t_idx])
                if not conflict:
                    tier_intervals[t_idx].append((i1, i2))
                    placed.append((t_idx, i1, i2, pv, stars))
                    break
                t_idx += 1

        base_top = global_max + 0.09 * val_span
        tier_step = 0.125 * val_span
        tip_len = 0.028 * val_span
        label_pad = 0.045 * val_span
        n_tiers = len(tier_intervals)

        for tier_idx, i1, i2, pv, stars in placed:
            lvl = base_top + tier_idx * tier_step
            y_base = lvl - tip_len
            y_top = lvl + label_pad
            if not is_horiz:
                ax.plot(
                    [i1, i1, i2, i2],
                    [y_base, lvl, lvl, y_base],
                    color=ink,
                    linewidth=0.85,
                    zorder=8,
                )
                ax.text(
                    0.5 * (i1 + i2),
                    lvl + 0.012 * val_span,
                    stars,
                    ha="center",
                    va="bottom",
                    fontsize=8.2 if stars != "ns" else 7.2,
                    fontweight="bold" if stars != "ns" else "normal",
                    color=ink if stars != "ns" else sec,
                    zorder=9,
                )
            else:
                ax.plot(
                    [y_base, lvl, lvl, y_base],
                    [i1, i1, i2, i2],
                    color=ink,
                    linewidth=0.85,
                    zorder=8,
                )
                ax.text(
                    lvl + 0.018 * val_span,
                    0.5 * (i1 + i2),
                    stars,
                    ha="left",
                    va="center",
                    fontsize=8.2 if stars != "ns" else 7.2,
                    fontweight="bold" if stars != "ns" else "normal",
                    color=ink if stars != "ns" else sec,
                    zorder=9,
                )
            brackets_out.append({
                "group_a": groups[i1],
                "group_b": groups[i2],
                "x1": float(i1),
                "x2": float(i2),
                "y_base": float(y_base),
                "y_top": float(y_top),
                "tier": int(tier_idx),
                "p_value": round(pv, 5),
                "label": stars,
            })

    # 坐标轴范围与充足 headroom
    if brackets_out:
        hi_lim = max(br["y_top"] for br in brackets_out) + 0.08 * val_span
    else:
        hi_lim = global_max + 0.12 * val_span
    lo_lim = global_min - 0.10 * val_span

    if not is_horiz:
        ax.set_xlim(-0.55, n_groups - 0.45)
        ax.set_ylim(lo_lim, hi_lim)
        ax.set_xticks(np.arange(n_groups))
        ax.set_xticklabels([_sanitize(g) for g in groups], fontsize=8.4, color=ink)
        ax.yaxis.grid(True, linestyle="--", linewidth=0.45, color=border, alpha=0.65)
        if spec.get("xlabel"):
            ax.set_xlabel(_sanitize(spec["xlabel"]), fontsize=8.6, color=ink, labelpad=4)
        if spec.get("ylabel"):
            ax.set_ylabel(_sanitize(spec["ylabel"]), fontsize=8.6, color=ink, labelpad=4)
    else:
        ax.set_ylim(-0.55, n_groups - 0.45)
        ax.set_xlim(lo_lim, hi_lim)
        ax.set_yticks(np.arange(n_groups))
        ax.set_yticklabels([_sanitize(g) for g in groups], fontsize=8.4, color=ink)
        ax.xaxis.grid(True, linestyle="--", linewidth=0.45, color=border, alpha=0.65)
        if spec.get("xlabel"):
            ax.set_xlabel(_sanitize(spec["xlabel"]), fontsize=8.6, color=ink, labelpad=4)
        if spec.get("ylabel"):
            ax.set_ylabel(_sanitize(spec["ylabel"]), fontsize=8.6, color=ink, labelpad=4)

    ax.tick_params(axis="both", labelsize=7.8, colors=sec, length=2.8, width=0.65)
    for sp_name in ("top", "right"):
        ax.spines[sp_name].set_visible(False)
    for sp_name in ("left", "bottom"):
        ax.spines[sp_name].set_color(border)
        ax.spines[sp_name].set_linewidth(0.8)

    title_str = str(spec.get("title") or "")
    if title_str:
        ax.set_title(_sanitize(title_str), fontsize=10.2, fontweight="bold", color=ink, pad=8)
    if omnibus_p is not None and n_groups >= 3:
        ax.text(
            0.99,
            0.02,
            f"Omnibus {_format_p_mathtext(omnibus_p)}",
            transform=ax.transAxes,
            ha="right",
            va="bottom",
            fontsize=7.2,
            color=sec,
            bbox={"boxstyle": "round,pad=0.18", "fc": bg, "ec": border, "lw": 0.5, "alpha": 0.88},
        )

    return {
        "stats": {
            "kind": "raincloud",
            "orientation": orientation,
            "n_groups": n_groups,
            "group_summaries": group_summaries,
            "method_used": method_used,
            "omnibus": omnibus_obj,
            "omnibus_p": round(omnibus_p, 6) if omnibus_p is not None else None,
            "comparisons": raw_pairs,
            "pairwise": pairwise_out,
        },
        "brackets": brackets_out,
        "diagram_nodes": None,
    }


def draw_clinical_omics_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """顶刊 17 类临床、生信与系统综述科研图统一路由入口（含 oncoprint / gsea_enrichment / raincloud）。"""
    kind = str(panel.get("type", "")).lower().strip()
    if kind == "kaplan_meier":
        return _draw_kaplan_meier(ax, panel, colors, theme)
    if kind == "clustermap":
        return _draw_clustermap(ax, panel, colors, theme)
    if kind == "pca_ellipse":
        return _draw_pca_ellipse(ax, panel, colors, theme)
    if kind == "bland_altman":
        return _draw_bland_altman(ax, panel, colors, theme)
    if kind == "sankey":
        return _draw_sankey(ax, panel, colors, theme)
    if kind == "upset":
        return _draw_upset(ax, panel, colors, theme)
    if kind == "prisma_flow":
        return _draw_prisma_flow(ax, panel, colors, theme)
    if kind == "forest_meta":
        return _draw_forest_meta(ax, panel, colors, theme)
    if kind == "chord_circos":
        return _draw_chord_circos(ax, panel, colors, theme)
    if kind == "manhattan_qq":
        return _draw_manhattan_qq(ax, panel, colors, theme)
    if kind == "dca_calibration":
        return _draw_dca_calibration(ax, panel, colors, theme)
    if kind == "dotplot_sc":
        return _draw_dotplot_sc(ax, panel, colors, theme)
    if kind == "rcs_spline":
        return _draw_rcs_spline(ax, panel, colors, theme)
    if kind == "nomogram":
        return _draw_nomogram(ax, panel, colors, theme)
    if kind == "oncoprint":
        return draw_oncoprint(ax, panel, colors, theme)
    if kind == "gsea_enrichment":
        return draw_gsea_enrichment(ax, panel, colors, theme)
    if kind == "raincloud":
        return draw_raincloud(ax, panel, colors, theme)
    raise ValueError(f"不支持的临床/生信科研图类型：{kind}")
