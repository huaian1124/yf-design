# AI 生图、18 类商图、架构/机理图、PGFPlots 与 44 类科研图

## 一、AI 概念图与 18 类出版商图

- **文图分离（`scripts/image_gen.py`）**：海报/架构图默认无字纯净底图（`no_text: true`），`--brief-only` 出结构化提示词，配 `GEMINI_API_KEY` 传 `--out` 直出 PNG/SVG。
- **18 类矢量商图（`scripts/viz_editorial.py`）**：4 套出版风（`ft`/`economist`/`mckinsey`/`editorial` OKLCH ≥4.65:1）× `story_line`/`bar_ranked`/`waterfall`/`lollipop`/`dumbbell_delta`/`bump`/`slope_story`/`kpi_sparkgrid`/`small_multiples`/`marimekko`/`fan_forecast`/`bullet_target`/`cohort_heatmap`/`stacked_bar_100`/`sparkline_table`/`hex_tile_map`/`treemap`/`ridgeline`，出 `.svg`/`.png`/`.pdf`/`.html`。
- **架构图、简报与 PGFPlots**：`scripts/arch_diagram.py`（`mode="system"` `.drawio` / `mode="neural"` 2.5D+TikZ）；`scripts/viz_storyboard.py`（A4/16:9 简报）；`scripts/figure_pgfplots.py`（纯矢量 `.tex`）；`scripts/data_to_chart.py`（CSV/Excel 一键成图）。

## 二、顶刊 44 类科研图与生物机理矢量引擎

严禁用 AI 生图画含真实数据的统计图，统一输出 300/600 DPI PNG + 可编辑矢量 SVG/PDF（`fonttype=42`）：

- **常规与 6 类专业统计图（`scripts/figure_chart.py` / `scripts/figure_advanced.py`）**：`line`/`bar`/`stacked_bar`/`box`/`violin`/`raincloud`/`scatter`/`radar`/`heatmap`；零 `sklearn` 的 `roc`/`pr`（Bootstrap 95% CI）、`confusion_matrix`、`forest`、`volcano`（硬排斥防重叠标签）、`paired`。
- **28 类临床/生信与可解释 AI 图（`scripts/figure_clinical_omics.py`，44 类总计）**：`kaplan_meier`/`clustermap`（多轨分块）/`pca_ellipse`/`bland_altman`/`sankey`/`upset`/`prisma_flow`/`forest_meta`/`chord_circos`/`manhattan_qq`/`dca_calibration`/`dotplot_sc`/`rcs_spline`/`nomogram`/`oncoprint`/`gsea_enrichment`/`raincloud`/`waterfall`/`swimmer`/`superplot`/`estimation_plot`/`consort_flow`/`pareto_frontier`/`scaling_law`/`shap_beeswarm`/`shap_waterfall`/`spatial_tissue`/`cross_layout`（全量接入 `--source-data` `.xlsx` 导出）。
- **统计与基线表（`scripts/stats_engine.py`）**：t/MW/Wilcoxon/ANOVA/Kruskal + FDR-BH/`auto`、`table1 --rct-mode --smd` 四端直出。
- **矢量架构与开源 BioRender 机理引擎（`scripts/diagram_layout.py` / `scripts/pathway_diagram.py` / `scripts/_bio_primitives.py`）**：Sugiyama 分层 DAG；声明式 `pathway` Spec（`yf_design.py --schema pathway` / `--example pathway`，自动归一 `layers→compartments`、`elements→nodes`、`links`/`interactions→edges`、`from`/`to→source`/`target`），40+ MIT 生物图元，出 SVG/`.drawio`/PNG/PDF 并直嵌 `graphical-abstract` 与 `figure_composer.py`。
- **复合组图、局部放大与 7 刊预检（`scripts/figure_composer.py` / `scripts/paper_ingest.py`）**：11 套顶刊栏宽预设拼装 44 类 `chart_spec` + `--zoom-grid` 局部放大；`FIG001–FIG004` 几何自检、CVD 色盲自愈、`--journal-preflight`（7 刊/会 `JRN001–JRN007` + `--sarif`）；`submit-pack` 校验配图（`SUB003`）与 Source Data/GA（`SUB004`）。

```powershell
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1 --formats png,svg,pdf --source-data dist/source_data.xlsx
python -X utf8 "<技能目录>/scripts/figure_composer.py" --spec composite.json --out dist/fig_panel --journal-preflight nature --sarif dist/preflight.sarif
python -X utf8 "<技能目录>/scripts/pathway_diagram.py" pathway.json --out-dir dist/pathway --formats svg,drawio,png,pdf
```
