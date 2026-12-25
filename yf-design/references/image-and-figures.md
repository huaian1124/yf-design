# AI 生图、科研统计检验、顶刊配图与期刊复合组图规范（v4.2.0）

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、架构图或需精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字。
- **双路径执行**：`image_gen.py --brief-only` 输出带色板锚点与安全区要求的结构化提示词包交工作台生图工具；配置 `GEMINI_API_KEY` 后传 `--out` 可直接通过 Gemini API 生成 PNG 主视觉 / Logo / CIP 或纯矢量 `<svg>` 图标。

## 二、出版级科研配图与矢量架构图（`scripts/figure_chart.py`）

严禁用 AI 生图模型画含真实数据的统计图，统一用 `figure_chart.py` 精确绘制并同步输出 **300/600 DPI PNG + 矢量 SVG/PDF**：
- **统计图型（Nature / SciencePlots / Economist 顶刊样式，可编辑矢量 `fonttype=42`）**：`line`（双层白边光晕、`smooth: true` 保单调 PCHIP 平滑、`ci_low`/`ci_high` 置信带、`direct_labels: true` 末端直标 + 底轴截断、`hlines` 参考线、`y2_series` 双 Y 轴）、`bar`、`stacked_bar`、`box`、`violin`、**`raincloud`（半小提琴云 + 迷你箱线 + 抖动散点雨 + 均值菱形）**、`scatter`（线性回归+$R^2$）、`radar`、`heatmap`。
- **科研增强与自动统计显著性标注（`scripts/stats_engine.py`）**：
  - 支持 `bar` 原始样本 `raw_groups` 自动汇总均值与 `sd`/`sem`/`ci95` 误差棒，及 `bar`/`box`/`violin` 叠加确定性抖动散点 `show_points: true`。
  - 面板 `stats` 配置自动执行假设检验（`welch` 默认 / `ttest` / `paired_t` / `mannwhitney` / `wilcoxon` / `anova` / `kruskal` / `auto` Shapiro-Wilk+Levene 透明择法）、多重比较校正（`holm` 默认 / `bonferroni` / `fdr_bh` / `none`）与效应量计算，按区间碰撞高度堆叠算法自动排布防重叠显著性支架（`****`/`***`/`**`/`*`/`ns` 或 `stars+p`）并动态扩展 `ylim`，多组可标注总体 ANOVA/Kruskal p 值。
  - 支持 `--csv <data.csv> --group-col <g> --value-col <v> --chart-type box|violin|bar --stats-method auto --stats-out stats.json` 一步直出图与统计报告；亦支持独立调用 `stats_engine.py` 输出 JSON/Markdown 统计表、多面板 `(a)(b)`、色盲友好序列与中文字体绑定。
- **矢量架构/流程图（`type: "diagram"`）**：自动适配 `[0, 1]` 归一化与 `(0..10, 0..6)` 绝对坐标，圆角轻投影节点 + 防遮断外侧边标签，导出无损 SVG/PDF 嵌入 LaTeX 或 300 DPI PNG 嵌入 DOCX。

- **期刊复合图组图器（`scripts/figure_composer.py` / `yf_design.py compose`）**：内置 11 套顶刊物理毫米栏宽预设（Nature `89/120/183mm`、Science `55/120/175mm`、Cell `85/174mm`、IEEE `88.9/181.9mm`、`cn-thesis 150mm`），支持 PNG/JPG/PDF/SVG/`.chart.json` 跨行跨列拼图、外置防遮挡统一角标（`a`/`A`/`(a)`）、自动反色物理比例尺（`scale_bar`）与嵌入式有效印刷 DPI 预检（`<250 DPI` 预警），精确物理栏宽导出 PNG + Type 42 矢量 PDF。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写" --brief-only
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
python -X utf8 "<技能目录>/scripts/figure_chart.py" --csv trial.csv --group-col group --value-col score --chart-type raincloud --stats-method auto --out dist/fig2_stats --stats-out dist/fig2_stats.json
python -X utf8 "<技能目录>/scripts/figure_composer.py" --images fig1.png fig2.pdf --cols 2 --journal nature-double --out dist/fig_nature_panel --dpi 300
python -X utf8 "<技能目录>/scripts/stats_engine.py" --csv trial.csv --group-col group --value-col score --method auto --format markdown
```
