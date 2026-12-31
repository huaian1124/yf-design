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
    "waterfall",
    "swimmer",
    "superplot",
    "estimation_plot",
    "consort_flow",
    "pareto_frontier",
    "scaling_law",
    "shap_beeswarm",
    "shap_waterfall",
    "spatial_tissue",
    "cross_layout",
})


from _clinical_omics._shared import (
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
from _clinical_omics.survival_multiomics import (
    _draw_kaplan_meier,
    _draw_clustermap,
    _draw_pca_ellipse,
    _draw_bland_altman,
    _infer_sankey_stages,
    _draw_sankey,
    _draw_upset,
)
from _clinical_omics.evidence_meta import (
    _PRISMA_COUNT_ATOM_RE,
    _protect_prisma_counts,
    _char_width_pt,
    _estimate_text_width_pt,
    _tokenize_prisma_para,
    _wrap_prisma_by_pt,
    _wrap_prisma_lines,
    _parse_nonneg_int,
    _PRISMA_LABEL_MAP,
    _parse_prisma_bucket,
    _draw_prisma_flow,
    _pool_meta_effects,
    compute_meta_analysis,
    _draw_forest_meta,
)
from _clinical_omics.genomics_clinical import (
    _draw_chord_circos,
    _chr_sort_key,
    _draw_manhattan_qq,
    _draw_dca_calibration,
    _build_sequential_academic_cmap,
    _draw_dotplot_sc,
    _rcs_harrell_basis,
    _fit_logistic_irls,
    _draw_rcs_spline,
    _draw_nomogram,
)
from _clinical_omics.omics_flagship import (
    _default_oncoprint_cohort,
    _parse_alteration_cell,
    draw_oncoprint,
    _compute_gsea_running_es,
    _default_gsea_data,
    draw_gsea_enrichment,
    draw_raincloud,
)


from _clinical_omics.oncology_response import (
    _default_waterfall_cohort,
    _default_swimmer_cohort,
    draw_waterfall,
    draw_swimmer,
)


from _clinical_omics.modern_stats import (
    draw_superplot_panel,
    draw_estimation_plot_panel,
    draw_pareto_frontier_panel,
    draw_scaling_law_panel,
)


def draw_clinical_omics_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """顶刊 28 类临床、生信与系统综述科研图统一路由入口（44 类全谱系）。"""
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
    if kind == "waterfall":
        return draw_waterfall(ax, panel, colors, theme)
    if kind == "swimmer":
        return draw_swimmer(ax, panel, colors, theme)
    if kind == "superplot":
        return draw_superplot_panel(ax, panel, colors, theme)
    if kind == "estimation_plot":
        return draw_estimation_plot_panel(ax, panel, colors, theme)
    if kind == "consort_flow":
        from _clinical_omics.consort_flow import draw_consort_flow_panel
        return draw_consort_flow_panel(ax, panel, colors, theme)
    if kind == "pareto_frontier":
        return draw_pareto_frontier_panel(ax, panel, colors, theme)
    if kind == "scaling_law":
        return draw_scaling_law_panel(ax, panel, colors, theme)
    if kind == "shap_beeswarm":
        from _clinical_omics.explainability import draw_shap_beeswarm_panel
        return draw_shap_beeswarm_panel(ax, panel, colors, theme)
    if kind == "shap_waterfall":
        from _clinical_omics.explainability import draw_shap_waterfall_panel
        return draw_shap_waterfall_panel(ax, panel, colors, theme)
    if kind == "spatial_tissue":
        from _clinical_omics.spatial_omics import draw_spatial_tissue_panel
        return draw_spatial_tissue_panel(ax, panel, colors, theme)
    if kind == "cross_layout":
        from _clinical_omics.cross_layout import draw_cross_layout_panel
        return draw_cross_layout_panel(ax, panel, colors, theme)
    raise ValueError(f"不支持的临床/生信科研图类型：{kind}")
