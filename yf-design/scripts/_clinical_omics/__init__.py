"""yf-design figure_clinical_omics 内部高内聚子包。"""
from .modern_stats import (
    draw_estimation_plot_panel,
    draw_pareto_frontier_panel,
    draw_scaling_law_panel,
    draw_superplot_panel,
)

__all__ = [
    "draw_superplot_panel",
    "draw_estimation_plot_panel",
    "draw_pareto_frontier_panel",
    "draw_scaling_law_panel",
]
