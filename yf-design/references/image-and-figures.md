# AI 生图、主视觉提示词与 300/600 DPI 科研数据配图规范

## 一、AI 概念图、海报主视觉、Logo、CIP 与 SVG 图标

- **文图分离原则**：正式海报、论文架构示意或需要精确文字的图件，默认生成**无字纯净主视觉底图**（`no_text: true`），再由 HTML/SVG/LaTeX/DOCX 叠放真实可编辑文字；避免在生图模型里硬烤中文小字导致乱码或笔画粘连。
- **提示词必含要素**：主体形态、构图位置、光线与材质、色板锚点（引用 `palette.py` 的 `--palette` 或 `theme.json`）、画幅比例与标题安全区留白。
- **双路径执行**：
  - **工作台原生生图（零 API Key）**：用 `image_gen.py --brief-only` 输出结构化高保真提示词包，直接交由当前工作台生图工具（如 `image-generator`）生成并落盘到项目 `assets/`。
  - **Gemini API 命令行生成**：已配置 `GEMINI_API_KEY` 且安装 `google-genai` 时，传 `--out <path>` 直接生成 PNG 主视觉 / Logo / CIP 样机或纯矢量 SVG 图标。

## 二、出版级科研数据配图（`scripts/figure_chart.py`）

严禁用 AI 生图模型「画」包含真实实验数据的折线图、柱状图或热力图——所有数据图必须由真实数据经代码精确绘制：
- **零 Tailwind 色盲友好序列**：自动调用 `palette.colorblind_safe_series()`（Okabe-Ito 策展变体），黑白打印灰度仍可区分，折线图同步搭配不同 marker 形状。
- **中文字体自动绑定**：自动探测 `Microsoft YaHei` / `SimHei` / `Noto Sans SC` / `PingFang SC` 并开启 `axes.unicode_minus=False`，杜绝负号与中文方块。
- **矢量与高 DPI 同步输出**：默认同时输出 **300 DPI PNG**（插入 DOCX/HTML/PPT）与 **矢量 SVG/PDF**（插入 LaTeX `\includegraphics` 无损缩放），印刷期刊可设 `--dpi 600`。
- **支持图型**：带误差棒折线图（`line`）、分组柱状图（`bar`）、散点图（`scatter`）、带数值标注热力图（`heatmap`）以及自动带 `(a)(b)(c)` 子图编号的多面板拼图（`panels`）。

## 命令示例

```powershell
# 1. 生成反 AI 味海报主视觉 / Logo 提示词规范（或配置 GEMINI_API_KEY 后直出图片）
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode visual --style editorial --aspect 4:5 --palette botanical-night --prompt "夜间玻璃温室中的白色茶花特写，主体偏右下方，柔和侧逆光" --brief-only

# 2. 由实验数据 JSON 生成 300 DPI PNG + 矢量 SVG/PDF 科研多子图
python -X utf8 "<技能目录>/scripts/figure_chart.py" exp_data.json --out dist/fig1_results --formats png,svg,pdf --dpi 300 --palette academic-paper
```
