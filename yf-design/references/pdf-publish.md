# 出版级 PDF 排版、处理与视觉审计规范

## 适用场景

- **出版级论文与研究报告 PDF**：由结构化 JSON（或手写 HTML/CSS Paged Media）经 Playwright 无头 Chromium 渲染为精确 A4 / Letter 印刷级 PDF，原生支持单栏/双栏切换（`columns: 1 | 2`）、`@page` 页眉页码、孤寡行保护（`orphans: 3; widows: 3`）、`break-inside: avoid` 防止图表跨页撕裂、学术三线表、右对齐公式编号与 GB/T 7714 参考文献悬挂缩进。
- **PDF 工程处理**：基于 `PyMuPDF (pymupdf)` 执行零额外系统依赖的合并（`merge`）、按页拆分（`split`）、逐页转 PNG（`to-images`）与结构核查（`inspect`：页数、纸张尺寸、字符数、字体数、空白页拦截）。
- **视觉灰度与对比度闭环**：`render --audit` 会自动把生成的 PDF 栅格化为逐页 PNG 并调用 `aesthetic_audit.py` 输出全彩/灰度并排对照图，复核黑白打印层次与视觉重心。

## 命令示例

```powershell
# 1. 由论文 JSON 生成出版级 PDF + 同源 HTML + 逐页栅格化与灰度对照图
python -X utf8 "<技能目录>/scripts/pdf_builder.py" render paper.json --out dist/paper.pdf --palette academic-paper --audit

# 2. 核查已有 PDF（页数、尺寸、空白页、可提取文本）
python -X utf8 "<技能目录>/scripts/pdf_builder.py" inspect dist/paper.pdf

# 3. 逐页转 PNG / 合并 / 拆分
python -X utf8 "<技能目录>/scripts/pdf_builder.py" to-images dist/paper.pdf --out-dir dist/pages --dpi 150
python -X utf8 "<技能目录>/scripts/pdf_builder.py" merge part1.pdf part2.pdf --out dist/merged.pdf
python -X utf8 "<技能目录>/scripts/pdf_builder.py" split dist/merged.pdf --start 1 --end 3 --out dist/extract.pdf
```
