# AI 生图、商业 18 类商图、`.drawio`/2.5D 架构图、原生 PGFPlots、临床 Table 1 与科研 44 类配图规范（v5.46.0）

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、架构图或需精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字。
- **双路径执行**：`image_gen.py --brief-only` 输出带色板锚点与安全区要求的结构化提示词包交工作台生图工具；配置 `GEMINI_API_KEY` 后传 `--out` 可直接通过 Gemini API 生成 PNG 主视觉 / Logo / CIP 或纯矢量 `<svg>` 图标。

## 二、商业 18 类零 CDN SVG 图表、一页纸数据简报、`.drawio`/2.5D 架构图与纯矢量 PGFPlots（`viz_editorial.py` / `viz_storyboard.py` / `arch_diagram.py` / `figure_pgfplots.py`）

针对汇报、咨询报告、经营复盘与顶刊 LaTeX 论文，彻底取代 WPS/Excel 丑陋默认图表：
- **4 套顶级出版视觉风格**：`ft`（*Financial Times* 暖鲑鱼纸底 `#FFF1E5` + 顶墨块 + 酒红主色）、`economist`（*The Economist* 顶红通栏 `#E3120B` + 深海蓝编辑底）、`mckinsey`（*McKinsey / BCG* 纯白高数据墨水比 + 深藏青焦点色）、`editorial`（复用 `palette.py` 10 套 OKLCH 色板与浅/深双模式切换，对比度 ≥ 4.65:1）。
- **18 类精雕矢量商图（`editorial-chart`）**：`story_line`、`bar_ranked`、`waterfall`、`lollipop`、`dumbbell_delta`、`bump`、`slope_story`、`kpi_sparkgrid`、`small_multiples`、`marimekko`、`fan_forecast`、`bullet_target`、`cohort_heatmap`、`stacked_bar_100`，以及新增 **`sparkline_table`（*Datawrapper* 富视觉迷你图评分卡表，支持行内折线/比例横条/正负发散条/热力格）、`hex_tile_map`（中国 34 省与全球 24 经济体等面积六边形瓦片地图）、`treemap`（Squarified 黄金纵横比矩形树图）与 `ridgeline`（分组核密度山脊图）**；内置 PAVA 标签防碰撞、统一小数位与四件套导出（`.svg` / 3x `.png` / 单页 `.pdf` / 过 `ui_audit` 交互式 `.html`）。
- **可二次拖拽编辑 `.drawio` 系统图与 2.5D 神经网络图（`arch_diagram.py` / `yf_design.py arch-diagram`）**：对标 `Scientific-Figure-Design` 与 `PlotNeuralNet`：`mode="system"` 自动分层防碰撞、泳道容器与回边外廊正交走线，同步导出**标准 `.drawio`（mxGraph XML，diagrams.net 可直接拖拽修改）**+ `.svg`/300 DPI `.png`/单页 `.pdf`；`mode="neural"` 绘制等轴测 2.5D 张量堆叠棱柱与高架 Skip 拱桥，同步产出 `.svg`/`.png`/`.pdf`/`.drawio` 与**本地 Tectonic 可编译原生 TikZ `.tex`**。
- **一页纸高管数据简报（`viz_storyboard.py` / `yf_design.py storyboard`）**：支持 `a4-portrait`（300 DPI 打印）与 `widescreen-16x9`（4K 汇报），将 KPI 横条 + 2–4 张矢量图（支持内联 `chart_spec` 或直传 `.csv`/`.xlsx` 自动推断）+ 行动结论卡编排为一页出版级简报，同步导出 HTML（`ui_audit` 0E/0W）/ PNG / 单页 PDF。
- **纯矢量 LaTeX `PGFPlots` 科研出图（`figure_pgfplots.py` / `yf_design.py pgfplots`）**：支持 `line`（含置信带/误差棒）、`bar`（误差棒 + 中文 `xeCJK`）、`scatter`（OLS 回归 + $R^2$）与 `groupplot` 多子图，零额外生僻宏包，输出独立 `.tex` + 可 `\input{}` 嵌入稿件的 `_snippet.tex`，调本地 `Tectonic` 真编译为与论文正文字体完全一致的纯矢量 PDF + 300 DPI PNG（亦支持直传 `.csv`/`.xlsx`）。

## 三、出版级科研配图与矢量架构图（`scripts/figure_chart.py` / `figure_advanced.py` / `figure_clinical_omics.py` / `diagram_layout.py`）

严禁用 AI 生图模型画含真实数据的统计图，统一用 `figure_chart.py` 精确绘制并同步输出 **300/600 DPI PNG + 矢量 SVG/PDF**（可编辑 `fonttype=42`）：
- **常规统计图（Nature / SciencePlots / Economist 基线）**：`line`（双层白边光晕、`smooth: true` PCHIP、`ci_low`/`ci_high` 置信带、`direct_labels: true`、`hlines`、`y2_series`）、`bar`、`stacked_bar`、`box`、`violin`、**`raincloud`**、`scatter`（线性回归+$R^2$）、`radar`、`heatmap`。
- **顶刊 6 类专业统计图（`scripts/figure_advanced.py`，零 `sklearn`/`adjustText` 依赖）**：`roc` / `pr`（分层 Bootstrap 95% 置信带 + AUC/AP±CI + 五角星最优点）、`confusion_matrix`（双行标注、WCAG 自动反色、边际汇总）、`forest`（OR/HR/SMD 三栏对齐森林图 + 亚组与合并菱形）、`volcano`（双阈值三色分区 + 全显著散点硬排斥防重叠标签）、`paired`（`slope` 斜率图 / `dumbbell` 哑铃图 + 自动配对检验）。
- **临床、生信与循证综述 28 类高阶专业图（`scripts/figure_clinical_omics.py`，零 `lifelines`/`pandas`/`metafor`/`pyCirclize` 依赖，全部单 `ax` 内嵌兼容复合图）**：`kaplan_meier`、`clustermap`、`pca_ellipse`、`bland_altman`、`sankey`、`upset`、`prisma_flow`、`forest_meta`、`chord_circos`、`manhattan_qq`、`dca_calibration`、`dotplot_sc`、`rcs_spline`、`nomogram`、`oncoprint`、`gsea_enrichment`、`raincloud`、`waterfall`、`swimmer`、`superplot`、`estimation_plot`、`consort_flow`、`pareto_frontier`、`scaling_law`，以及新增 **`shap_beeswarm`（SHAP 蜂群归因图）、`shap_waterfall`（SHAP 单样本瀑布解释图）、`spatial_tissue`（空间转录组/组织点云图）与 `cross_layout`（跨模态对照排版图）**。
- **科研统计引擎与临床基线 Table 1（`scripts/stats_engine.py`）**：覆盖 Welch/Student/Paired t、Mann-Whitney/Wilcoxon、ANOVA/Kruskal + Holm/Bonferroni/FDR-BH + `auto` 诊断、ROC/PR Bootstrap、混淆矩阵、Kaplan-Meier/Log-Rank、Bland-Altman 与 PCA 置信椭圆；新增 **`table1`（`build_table1`，对标 `tableone`）**，自动分型连续/分类变量、Shapiro-Wilk 正态分流（Mean±SD vs Median[IQR]）、卡方/Fisher 精确检验与 SMD 标准化均数差，一步输出出版级三线表至 **Markdown / LaTeX `booktabs` / Word `.docx` / `.xlsx`**。
- **矢量架构/流程图（`type: "diagram"` + `scripts/diagram_layout.py`）**：支持 `layout: "layered"`（`direction: "LR"|"TB"`）无坐标 Sugiyama 分层 DAG 自动布局、4 轮重心去交叉、`groups` 分组泳道容器、多端口分散附着、跨层/反馈回路圆角正交走廊（0 穿模校验）与防压线边标签。
- **生物信号通路与细胞机制矢量图（`scripts/pathway_diagram.py` + `scripts/_bio_primitives.py`）**：声明式 `pathway` Spec（`yf_design.py --schema pathway` / `--example pathway`，自动归一 `layers→compartments`、`elements→nodes`、`links`/`interactions→edges`、`from`/`to→source`/`target`），内置配体/受体/激酶/转录因子/复合体等生物图元，支持细胞区室分层排版并可直嵌 `graphical-abstract` 与 `figure_composer.py` 复合图面板。
- **期刊复合图组图器与 Zoom-in 局部放大网格（`scripts/figure_composer.py` / `yf_design.py compose`）**：内置 11 套顶刊物理毫米栏宽预设（Nature/Science/Cell/IEEE/`cn-thesis`），支持光栅/PDF/SVG 与全部 **44 类内联 `chart_spec`**（含多轨注解分块 `clustermap`、**`pareto_frontier` 帕累托前沿**、**`scaling_law` 双对数幂律缩放**、**SHAP 归因与空间组织图**、**SuperPlots**、**DABEST 估计图**、**CONSORT 2025 流程图**、**Source Data 导出**与 **Zoom-in Inset**）跨行跨列拼图、外置防遮挡顶对齐角标、自动反色物理比例尺、有效印刷 DPI 预检、`--zoom-grid <spec.json>` 定性对比局部放大网格，以及 `--stats-table-md` / `--stats-table-tex` 一键导出统计三线表附表。
- **渲染后几何布局自检、7 大顶刊投稿体检与色盲自愈**：`figure` 与 `compose` 支持 `FIG001–FIG004` 几何布局自检、科研全谱系点标注物理斥力避让与自动细引线、色盲安全配色自愈（CVD ΔE 校正），以及 **7 大顶刊/顶会 `journal-preflight`**（Nature / Science / Cell / NEJM / Lancet / CVPR / NeurIPS 2024–2026 硬规范：`JRN001–JRN007`，校验栏宽高度、最小字号、最小线宽、面板角标大小写、PDF Type-3 禁字、DPI 与色盲安全）；CLI 提供 `--journal-preflight <journal>`、`--strict-layout` 与 `--sarif <path>`（OASIS SARIF 2.1.0）。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/viz_editorial.py" render chart_spec.json --out dist/ft_trend --style ft --formats svg,png,pdf,html --json
python -X utf8 "<技能目录>/scripts/arch_diagram.py" render arch_spec.json --out dist/fig_arch --formats svg,png,pdf,drawio,tex --compile-tex --json
python -X utf8 "<技能目录>/scripts/viz_storyboard.py" render brief_spec.json --out dist/exec_brief --layout a4-portrait --style economist --json
python -X utf8 "<技能目录>/scripts/figure_pgfplots.py" render exp_data.csv --out dist/fig_vec --palette academic-paper --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" render sales.xlsx --out dist/auto_chart --style economist --json
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写" --brief-only
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
python -X utf8 "<技能目录>/scripts/figure_chart.py" --csv trial.csv --group-col group --value-col score --chart-type raincloud --stats-method auto --out dist/fig2_stats --stats-out dist/fig2_stats.json
python -X utf8 "<技能目录>/scripts/figure_composer.py" --spec composite.json --out dist/fig_nature_panel --dpi 300 --journal-preflight nature --sarif dist/preflight.sarif --stats-table-md dist/fig_stats.md --stats-table-tex dist/fig_stats.tex
python -X utf8 "<技能目录>/scripts/figure_composer.py" --zoom-grid zoom_spec.json --out dist/fig_zoom_grid
python -X utf8 "<技能目录>/scripts/stats_engine.py" --csv trial.csv --group-col group --value-col score --method auto --format markdown
python -X utf8 "<技能目录>/scripts/stats_engine.py" table1 cohort.csv --group-col arm --out-dir dist/table1 --json
python -X utf8 "<技能目录>/scripts/paper_ingest.py" submit-pack dist/manuscript.pdf --venue nature --figure dist/fig_nature_panel.pdf --source-data dist/source_data.xlsx --out-dir dist/submit --sarif dist/submit/readiness.sarif.json
```

> 顶刊 44 类图谱与投稿打包门禁（v5.46.0）：`figure_clinical_omics.py` 扩展至 28 类高阶图（44 类总计），新增 `shap_beeswarm`、`shap_waterfall`、`spatial_tissue` 与 `cross_layout` 并全量接入 `--source-data` `.xlsx` 导出；`submit-pack` 自动校验 9 大顶刊配图（`SUB003`）、Source Data 与 Graphical Abstract（`SUB004`）并签发离线双模式 HTML 证书与 ZIP。
> 通路契约与文档同步（v5.47.0）：`_spec_schema.py` 新增 `pathway` 契约与别名归一，配合 `pathway_diagram.py` / `_bio_primitives.py` 服务 GA 与复合图通路嵌入。
