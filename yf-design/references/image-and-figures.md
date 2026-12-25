# AI 生图、科研统计检验、顶刊配图与期刊复合组图规范（v4.3.0）

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、架构图或需精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字。
- **双路径执行**：`image_gen.py --brief-only` 输出带色板锚点与安全区要求的结构化提示词包交工作台生图工具；配置 `GEMINI_API_KEY` 后传 `--out` 可直接通过 Gemini API 生成 PNG 主视觉 / Logo / CIP 或纯矢量 `<svg>` 图标。

## 二、出版级科研配图与矢量架构图（`scripts/figure_chart.py` / `figure_advanced.py` / `diagram_layout.py`）

严禁用 AI 生图模型画含真实数据的统计图，统一用 `figure_chart.py` 精确绘制并同步输出 **300/600 DPI PNG + 矢量 SVG/PDF**（可编辑 `fonttype=42`）：
- **常规统计图（Nature / SciencePlots / Economist 基线）**：`line`（双层白边光晕、`smooth: true` PCHIP、`ci_low`/`ci_high` 置信带、`direct_labels: true`、`hlines`、`y2_series`）、`bar`、`stacked_bar`、`box`、`violin`、**`raincloud`**、`scatter`（线性回归+$R^2$）、`radar`、`heatmap`。
- **顶刊 6 类专业统计图（`scripts/figure_advanced.py`，零 `sklearn`/`adjustText` 依赖）**：`roc` / `pr`（纯 NumPy 分层 Bootstrap 95% 置信带 + AUC/AP±CI + Youden-J/F1 最优阈值标星）、`confusion_matrix`（百分比+计数双行标注、WCAG 自动反色、边际 Recall/Precision 与 `Acc/Macro-F1/κ`）、`forest`（OR/HR/SMD 对数/线性三栏对齐森林图 + 权重方块 + 亚组与合并菱形）、`volcano`（双阈值三色分区 + 纯 NumPy 迭代斥力 Top-K 防重叠标签）、`paired`（`slope` 斜率图 / `dumbbell` 哑铃图 + 自动配对检验 p 值与效应量）。
- **科研统计引擎（`scripts/stats_engine.py`）**：覆盖 Welch/Student/Paired t、Mann-Whitney/Wilcoxon、ANOVA/Kruskal + Holm/Bonferroni/FDR-BH + `auto` 诊断、ROC/PR Bootstrap、混淆矩阵与配对检验；支持 `--csv` 一步出图与 JSON/Markdown 报告。
- **矢量架构/流程图（`type: "diagram"` + `scripts/diagram_layout.py`）**：支持 `layout: "layered"`（`direction: "LR"|"TB"`）无坐标 Sugiyama 分层 DAG 自动布局、4 轮重心去交叉、`groups` 分组泳道容器、多端口分散附着、跨层/反馈回路避障贝塞尔弧线与边标签避碰；100% 向后兼容手动坐标写法。
- **期刊复合图组图器（`scripts/figure_composer.py` / `yf_design.py compose`）**：内置 11 套顶刊物理毫米栏宽预设（Nature/Science/Cell/IEEE/`cn-thesis`），支持光栅/PDF/SVG 与全部 17 类内联 `chart_spec` 跨行跨列拼图、外置防遮挡顶对齐角标、自动反色物理比例尺、有效印刷 DPI 预检及 `--stats-table-md` / `--stats-table-tex` 一键导出统计附表。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写" --brief-only
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
python -X utf8 "<技能目录>/scripts/figure_chart.py" --csv trial.csv --group-col group --value-col score --chart-type raincloud --stats-method auto --out dist/fig2_stats --stats-out dist/fig2_stats.json
python -X utf8 "<技能目录>/scripts/figure_composer.py" --spec composite.json --out dist/fig_nature_panel --dpi 300 --stats-table-md dist/fig_stats.md --stats-table-tex dist/fig_stats.tex
python -X utf8 "<技能目录>/scripts/stats_engine.py" --csv trial.csv --group-col group --value-col score --method auto --format markdown
```
