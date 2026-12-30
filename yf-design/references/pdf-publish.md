# 出版级 PDF 排版、Distill.pub 交互式网页论文、7 维出版预检/无损自愈与视觉审计规范（v5.38.0）

## 适用场景

- **出版级论文与研究报告 PDF**：由结构化 JSON（或手写 HTML/CSS Paged Media）经 Playwright 无头 Chromium 渲染为精确 A4 / Letter 印刷级 PDF，**导出后自动通过 PyMuPDF 注入规范出版元数据（`title`/`author`/`subject`/`creator="yf-design"`，消除 `PDF007` 元数据缺失警告）**；原生支持单/双栏（`columns: 1 | 2`）、`@page` 页眉页码、孤寡行保护、防跨页撕裂、学术三线表（`header_groups` 两级分组表头与底部 `note` 表注）、有序列表与 `theorem`/`lemma`/`algorithm`/`note` 学术框、交叉引用锚点与文末脚注区、**原生 MathML Core 矢量公式**、代码框渲染与 GB/T 7714 参考文献悬挂缩进。
- **原生 MathML Core 矢量公式与排印（v5.37.0）**：`equations` 项支持 `expr`/`tex`/`latex`、`env`（`align`/`aligned`/`gather`/`cases`）、`lines`（多行自动包裹 `aligned` 或指定环境）、矩阵（`pmatrix`/`bmatrix`）、`numbered`（默认 `true`）及 `where`/`legend` 变量释义列表。展示公式采用对称三列 CSS Grid `.eq-row`（`3.4em minmax(0, 1fr) 3.4em`）确保公式居中且编号不挤压，`where` 释义紧随其后渲染 `.eq-where`（支持行内公式 `$...$`）。零外部 CDN/script/link，无 Pandoc 环境无缝降级回纯 Python 语义化 HTML。
- **正式学位论文真罗马/正文页码重印（`restamp_thesis_page_numbers`）**：针对 Chromium Headless 分节页码偏移顽疾，`build_paper_pdf` 在生成正式学位论文 PDF 后自动通过 PyMuPDF 物理抹除定位标记并以 Times-Roman 衬线体居中重印，确保封面与独创性声明零页码、前置摘要/目录严格从 `I, II, III` 起编、正文第一章严格从 `1, 2, 3` 起编（同源 HTML 预览保持纯净无痕）。
- **PDF 工程处理、反向导入翻新与水印**：基于 `PyMuPDF (pymupdf)` 零额外系统依赖执行合并（`merge`）、按页拆分（`split`）、逐页转 PNG（`to-images`）、结构核查（`inspect`）、**元信息/目录/逐页文本抽取（`extract`）**、**中文/英文水印叠加（`stamp`，支持 `diagonal`/`header`/`footer`，绝不覆盖原文件）**，并可经 `scripts/paper_ingest.py import-pdf`（出版级升级：表格识别、双栏阅读序重排与自动剥离页眉页脚）反向抽取标题层级与内嵌图片为 Markdown 单源重新排版。
- **Distill.pub 级离线交互式学术网页论文（`web-paper` / `build_web_paper`）**：直接接受单源 Markdown（复用 `paper_ingest.py` 解析）或论文 JSON，渲染为零 CDN 双模式（Light/Dark）交互式学术网页——桌面端采用三栏编辑栅格（左侧 sticky 交互目录 + 中栏 68ch 正文与离线公式/三线表/代码框 + 右侧 Margin Sidenotes 边注栏），内置点击/悬浮引用预览卡、原生 `<dialog>` 图表高清灯箱、一键复制 BibTeX 与阅读进度条（遵守 `prefers-reduced-motion`），320px 零横向溢出且严格通过 `ui_audit --render` 0E/0W + APCA + R17–R20 无障碍门禁。
- **学术/出版 PDF 7 维深度预检与一键无损修复闭环（`audit-pub` / `fix-pub`，v5.38.0）**：`audit-pub` 基于 PyMuPDF 实测检查文件完整性（`PDF001`）、纯白空白页（`PDF002`）、内嵌位图有效 DPI（`PDF003`，附带 `xref`/`bbox`/`recommended_min_px`）、非 Base-14 字体嵌入率（`PDF004`，严排 `"n/a"` 假通过）、扫描件无文本层（`PDF005`）、页面物理尺寸一致性（`PDF006`）与出版元数据/页边距安全区（`PDF007`）；**`fix-pub`（严禁覆盖原文件）** 可 100% 诚实无损自动剔除纯空白页、补全缺失元数据（支持首页最大字号启发式标题提取）、可选 `--normalize-size` 等比居中归一化异形页（保留矢量与文本层）、以及按 `--replace-images`/`--image-map` 原位高清替换低 DPI 位图，对不可机修项诚实输出 `manual_items` 清单（严禁伪造超分），并同步生成零 CDN 双模式前后对比 HTML 报告（`--report-html`）与 OASIS SARIF 2.1.0（`--sarif`）。
- **视觉灰度与对比度闭环及中文微排版底座（v5.41.0）**：`render --audit` 自动栅格化为逐页 PNG 并调用 `aesthetic_audit.py` 输出全彩/灰度并排对照图，复核黑白打印层次与视觉重心；集成中文微排版底座（`heti` 避头尾 CSS、`pangu` 盘古之白与 `thesis_fixer --fix-cjk`）。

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
