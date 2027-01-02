# 出版级 PDF、网页论文与 7 维预检自愈

## 适用场景

- **出版级 PDF**：Playwright 渲染 A4/Letter，PyMuPDF 自动注元数据（防 `PDF007`）；支持单/双栏、分组三线表、学术框、交叉引用/脚注、离线 MathML Core 公式、代码框与 GB/T 7714。
- **MathML 公式**：支持 `env`/`lines`/`numbered`/`where`；对称三列 `.eq-row` 居中 + `.eq-where` 释义，无 Pandoc 降级 HTML。
- **学位论文真页码重印**：PyMuPDF 物理抹除标记并重印封面零页码、前置罗马 `I, II, III`、正文 `1, 2, 3`。
- **PDF 工程处理与水印**：PyMuPDF 支持 `merge`/`split`/`to-images`/`inspect`/`extract`/`stamp`（水印不覆原稿），反向导入走 `scripts/paper_ingest.py import-pdf`。
- **Distill 网页论文（`web-paper`）**：Markdown/JSON 生成零 CDN 双模式三栏网页（sticky 目录 + 68ch 正文 + 边注、灯箱、BibTeX 复制、进度条），过 `ui_audit --render` 0E/0W + 320px。
- **7 维出版预检与修复（`audit-pub`/`fix-pub`）**：查完整性(`PDF001`)/空白页(`PDF002`)/DPI(`PDF003`)/字体嵌入(`PDF004`)/无文本层(`PDF005`)/尺寸(`PDF006`)/元数据(`PDF007`)。`fix-pub` 不覆原稿：去空白页、补元数据、`--normalize-size`、`--replace-images`，不可机修项列 `manual_items`，出对比 HTML 与 `--sarif`。
- **灰度审计与中文微排版**：`render --audit` 调 `aesthetic_audit.py` 出全彩/灰度对照图；集成 `heti`/`pangu` 与 `thesis_fixer --fix-cjk`。

## 命令示例

```powershell
# 1. 由论文 JSON 生成出版级 PDF + 同源 HTML + 逐页栅格化与灰度对照图
python -X utf8 "<技能目录>/scripts/pdf_builder.py" render paper.json --out dist/paper.pdf --palette academic-paper --audit

# 2. 单源 Markdown/JSON 一键生成 Distill.pub 级零 CDN 双模式交互式学术网页论文
python -X utf8 "<技能目录>/scripts/pdf_builder.py" web-paper paper.md --out dist/web_paper.html --palette academic-paper

# 3. 7 维出版预检与一键无损自愈（含前后对比 HTML 与 SARIF 2.1.0）、核查、抽取与水印
python -X utf8 "<技能目录>/scripts/pdf_builder.py" audit-pub dist/paper.pdf --min-dpi 150 --report-html dist/pub_audit.html --strict --json
python -X utf8 "<技能目录>/scripts/pdf_builder.py" fix-pub dist/raw.pdf --out dist/fixed.pdf --author "作者名" --normalize-size --replace-images dist/hd_imgs --report-html dist/fix_compare.html --sarif dist/residual.sarif.json --json
python -X utf8 "<技能目录>/scripts/pdf_builder.py" inspect dist/paper.pdf
python -X utf8 "<技能目录>/scripts/pdf_builder.py" extract dist/paper.pdf --start 1 --end 5 --out dist/pdf_text.json
python -X utf8 "<技能目录>/scripts/pdf_builder.py" stamp dist/paper.pdf --out dist/paper_wm.pdf --text "内部评审稿" --mode diagonal

# 3. 逐页转 PNG / 合并 / 拆分
python -X utf8 "<技能目录>/scripts/pdf_builder.py" to-images dist/paper.pdf --out-dir dist/pages --dpi 150
python -X utf8 "<技能目录>/scripts/pdf_builder.py" merge part1.pdf part2.pdf --out dist/merged.pdf
python -X utf8 "<技能目录>/scripts/pdf_builder.py" split dist/merged.pdf --start 1 --end 3 --out dist/extract.pdf
```
