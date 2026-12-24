# AI 生图、主视觉提示词与 300/600 DPI 科研数据配图规范（v3.4.0）

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、架构图或需精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字。
- **双路径执行**：`image_gen.py --brief-only` 输出带色板锚点与安全区要求的结构化提示词包交工作台生图工具；配置 `GEMINI_API_KEY` 后传 `--out` 可直接通过 Gemini API 生成 PNG 主视觉 / Logo / CIP 或纯矢量 `<svg>` 图标。

## 二、出版级科研配图与矢量架构图（`scripts/figure_chart.py`）

严禁用 AI 生图模型画含真实数据的统计图，统一用 `figure_chart.py` 精确绘制并同步输出 **300/600 DPI PNG + 矢量 SVG/PDF**：
- **统计图型**：`line`（误差棒 + `ci_low`/`ci_high` 置信区间阴影带 + `y2_series` 双 Y 轴）、`bar`（分组柱状 + 误差棒 + 顶标）、**`stacked_bar`**（多序列堆叠柱状 + `normalize: true` 100% 归一化 + 分段/顶标数值）、`box`（箱线图）、`violin`（小提琴分布图）、**`scatter`**（`regression: true` 自动绘制线性回归虚线与 `y = ax + b (R² = 0.xxx)` 标注并保护除零/常数值）、**`radar`**（极坐标雷达图，12 点钟顺时针排布，可与直角图在同一多面板图中混排）、`heatmap`（自适应高对比数值热力图）。
- **科研增强**：支持 `significance` 统计显著性支架（`*`/`**`/`***`/`ns`）、多面板 `panels` 自动编号 `(a)(b)(c)`、零 Tailwind 色盲友好序列与中文字体自动绑定。
- **矢量架构/流程图（`type: "diagram"`）**：原生圆角节点与有向箭头绘制科研方法框图，直接导出无损 SVG/PDF 嵌入 LaTeX 或 300 DPI PNG 嵌入 DOCX。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写" --brief-only
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
```
