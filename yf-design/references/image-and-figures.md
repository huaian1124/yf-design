# AI 生图、商业 14 类商图、一页纸简报、原生 PGFPlots 与科研 22 类配图规范（v5.4.0）

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、架构图或需精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字。
- **双路径执行**：`image_gen.py --brief-only` 输出带色板锚点与安全区要求的结构化提示词包交工作台生图工具；配置 `GEMINI_API_KEY` 后传 `--out` 可直接通过 Gemini API 生成 PNG 主视觉 / Logo / CIP 或纯矢量 `<svg>` 图标。

## 二、商业 14 类零 CDN SVG 图表、一页纸数据简报与纯矢量 LaTeX PGFPlots（`viz_editorial.py` / `viz_storyboard.py` / `figure_pgfplots.py`）

针对汇报、咨询报告、经营复盘与顶刊 LaTeX 论文，彻底取代 WPS/Excel 丑陋默认图表：
- **4 套顶级出版视觉风格**：`ft`（*Financial Times* 暖鲑鱼纸底 `#FFF1E5` + 顶墨块 + 酒红主色）、`economist`（*The Economist* 顶红通栏 `#E3120B` + 深海蓝编辑底）、`mckinsey`（*McKinsey / BCG* 纯白高数据墨水比 + 深藏青焦点色）、`editorial`（复用 `palette.py` 10 套 OKLCH 色板与浅/深双模式切换，对比度 ≥ 4.65:1）。
- **14 类精雕矢量商图（`editorial-chart`）**：`story_line`（渐变面积 + 事件断点 + 右侧直标廊道）、`bar_ranked`（焦点高亮 + 参考线防穿字内嵌/光晕）、`waterfall`、`lollipop`、`dumbbell_delta`（`%` 默认 `pp` 增量列）、`bump`、`slope_story`、`kpi_sparkgrid`，以及 **`small_multiples`（分面幽灵参照小多图）、`marimekko`（变宽 100% 梅科图）、`fan_forecast`（50%/80%/95% 预测置信扇形图）、`bullet_target`（目标达成子弹图）、`cohort_heatmap`（SaaS 留存三角热力图）、`stacked_bar_100`（100% 归一化堆叠图）**；内置 PAVA 标签防碰撞、统一小数位与四件套导出（`.svg` / 3x `.png` / 单页 `.pdf` / 过 `ui_audit` 交互式 `.html`）。
- **一页纸高管数据简报（`viz_storyboard.py` / `yf_design.py storyboard`）**：支持 `a4-portrait`（300 DPI 打印）与 `widescreen-16x9`（4K 汇报），将 KPI 横条 + 2–4 张矢量图（支持内联 `chart_spec` 或直传 `.csv`/`.xlsx` 自动推断）+ 行动结论卡编排为一页出版级简报，同步导出 HTML（`ui_audit` 0E/0W）/ PNG / 单页 PDF。
- **纯矢量 LaTeX `PGFPlots` 科研出图（`figure_pgfplots.py` / `yf_design.py pgfplots`）**：支持 `line`（含置信带/误差棒）、`bar`（误差棒 + 中文 `xeCJK`）、`scatter`（OLS 回归 + $R^2$）与 `groupplot` 多子图，零额外生僻宏包，输出独立 `.tex` + 可 `\input{}` 嵌入稿件的 `_snippet.tex`，调本地 `Tectonic` 真编译为与论文正文字体完全一致的纯矢量 PDF + 300 DPI PNG（亦支持直传 `.csv`/`.xlsx`）。

## 三、出版级科研配图与矢量架构图（`scripts/figure_chart.py` / `figure_advanced.py` / `figure_clinical_omics.py` / `diagram_layout.py`）

严禁用 AI 生图模型画含真实数据的统计图，统一用 `figure_chart.py` 精确绘制并同步输出 **300/600 DPI PNG + 矢量 SVG/PDF**（可编辑 `fonttype=42`）：
- **常规统计图（Nature / SciencePlots / Economist 基线）**：`line`（双层白边光晕、`smooth: true` PCHIP、`ci_low`/`ci_high` 置信带、`direct_labels: true`、`hlines`、`y2_series`）、`bar`、`stacked_bar`、`box`、`violin`、**`raincloud`**、`scatter`（线性回归+$R^2$）、`radar`、`heatmap`。
- **顶刊 6 类专业统计图（`scripts/figure_advanced.py`，零 `sklearn`/`adjustText` 依赖）**：`roc` / `pr`（分层 Bootstrap 95% 置信带 + AUC/AP±CI + 五角星最优点）、`confusion_matrix`（双行标注、WCAG 自动反色、边际汇总）、`forest`（OR/HR/SMD 三栏对齐森林图 + 亚组与合并菱形）、`volcano`（双阈值三色分区 + 全显著散点硬排斥防重叠标签）、`paired`（`slope` 斜率图 / `dumbbell` 哑铃图 + 自动配对检验）。
- **临床与生信 5 类高阶专业图（`scripts/figure_clinical_omics.py`，零 `lifelines`/`pandas` 依赖，全部单 `ax` 内嵌兼容复合图）**：`kaplan_meier`（NEJM/Lancet 级生存曲线 + Greenwood log-log 95% CI + 底部对齐 Number at Risk 风险人数表 + 多组 Log-Rank 检验）、`clustermap`（SciPy 层次聚类双树状图 + 样本分组注释色条 + 对称发散色图）、`pca_ellipse`（SVD PCA/t-SNE/UMAP 95% $\chi^2$ 置信椭圆 + 可选载荷双标箭头）、`bland_altman`（方法学一致性 95% LoA + CI 阴影带 + 右侧专属标签廊道 + 比例偏倚检验）、`sankey`（多阶学术桑基/冲积流向图 + 三次贝塞尔流带 + 零遮挡标注）。
- **科研统计引擎（`scripts/stats_engine.py`）**：覆盖 Welch/Student/Paired t、Mann-Whitney/Wilcoxon、ANOVA/Kruskal + Holm/Bonferroni/FDR-BH + `auto` 诊断、ROC/PR Bootstrap、混淆矩阵、配对检验、Kaplan-Meier/Log-Rank、Bland-Altman 与 PCA 置信椭圆；支持 `--csv` 一步出图与 JSON/Markdown 报告。
- **矢量架构/流程图（`type: "diagram"` + `scripts/diagram_layout.py`）**：支持 `layout: "layered"`（`direction: "LR"|"TB"`）无坐标 Sugiyama 分层 DAG 自动布局、4 轮重心去交叉、`groups` 分组泳道容器、多端口分散附着、跨层/反馈回路圆角正交走廊（0 穿模校验）与防压线边标签。
- **期刊复合图组图器（`scripts/figure_composer.py` / `yf_design.py compose`）**：内置 11 套顶刊物理毫米栏宽预设（Nature/Science/Cell/IEEE/`cn-thesis`），支持光栅/PDF/SVG 与全部 **22 类内联 `chart_spec`** 跨行跨列拼图、外置防遮挡顶对齐角标、自动反色物理比例尺、有效印刷 DPI 预检及 `--stats-table-md` / `--stats-table-tex` 一键导出统计三线表附表。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/viz_editorial.py" render chart_spec.json --out dist/ft_trend --style ft --formats svg,png,pdf,html --json
python -X utf8 "<技能目录>/scripts/viz_storyboard.py" render brief_spec.json --out dist/exec_brief --layout a4-portrait --style economist --json
python -X utf8 "<技能目录>/scripts/figure_pgfplots.py" render exp_data.csv --out dist/fig_vec --palette academic-paper --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" render sales.xlsx --out dist/auto_chart --style economist --json
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写" --brief-only
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
python -X utf8 "<技能目录>/scripts/figure_chart.py" --csv trial.csv --group-col group --value-col score --chart-type raincloud --stats-method auto --out dist/fig2_stats --stats-out dist/fig2_stats.json
python -X utf8 "<技能目录>/scripts/figure_composer.py" --spec composite.json --out dist/fig_nature_panel --dpi 300 --stats-table-md dist/fig_stats.md --stats-table-tex dist/fig_stats.tex
python -X utf8 "<技能目录>/scripts/stats_engine.py" --csv trial.csv --group-col group --value-col score --method auto --format markdown
```
