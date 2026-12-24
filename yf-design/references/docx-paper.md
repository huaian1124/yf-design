# 学术论文与专业文档 DOCX 排版规范（v3.6.0）

## 核心排版与出版纪律

- **脚手架初始化与 Markdown 单源多端编排**：先用 `scripts/paper_ingest.py init <dir> --template cn-article` 一键生成含 `manuscript.md`、`refs.bib`、`*.chart.json` 的可编译工程，再用 `paper_ingest.py compile` 同源输出 `.docx` + `.tex/.bib/.pdf` + 出版 `.pdf`，避免多稿数据漂移。
- **统一交叉引用、脚注、`.bib` 与 `:::subfigures` 子图**：支持 `@eq:id`/`@fig:id`/`@tab:id`（行内代码免替换）在三端分别渲染为「式 (1)/图 1(a)/表 1」、HTML 锚点链接与 `\eqref`/`\ref`；`[^1]` 脚注在 DOCX 生成上标 `[注1]` 与文末「注释」节、PDF 生成点击锚点注释区、LaTeX 生成 `\footnote{}`；支持 `:::subfigures caption="..." label="fig:..." ncols="2"` 围栏子图与 `header_groups` 两级分组表头（DOCX 自动 `gridSpan` + 重复 `tblHeader`）。
- **行内 + 独立原生 OMML 公式与富文本**：`docx_builder.py` 支持段落/列表行内 `$...$` 公式、`` `code` ``、`**粗体**`、`*斜体*` 与货币金额 `$5 - $10` 误判防护；独立公式优先经 Pandoc（带 LRU 深拷贝缓存）转为原生 `<m:oMath>`，置于无边框两列表实现「居中公式 + 右对齐 `(1)` 编号」。
- **双栏连续分节与学位论文分节**：`columns: 2` 自动保持标题与摘要首节单栏，正文经 `CONTINUOUS` 连续分节切换双栏（栏间距 `420` twips），单图默认收窄至 `3.0` 英寸；`template: cn-thesis` 自动编排封面、中英双摘要、罗马页码前置节 + 自动 TOC 域 + 阿拉伯页码重置正文节；`code_blocks` 渲染为等宽浅底带标头代码框。
- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码。
- **模板套用、反向抽取、原生修订与视觉闭环**：传 `--template-docx` 复用高校/期刊母版；`extract` 反向抽取大纲、段落（含 `<m:t>` 公式文本）与表格 JSON；`revise` 在副本写入原生 `w:del`/`w:ins` 修订；`--visual-audit` 经 LibreOffice → PDF → PyMuPDF → 灰度对照图闭环实测。

## 常用命令

```powershell
# 1. 一键初始化论文脚手架并单源编译 DOCX + LaTeX(+PDF) + 出版 PDF
python -X utf8 "<技能目录>/scripts/paper_ingest.py" init my-paper --template cn-article
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile my-paper/manuscript.md --out-dir dist --targets docx,latex,pdf --visual-audit

# 2. 由 JSON 生成 DOCX（支持 cn-paper / cn-thesis / columns: 2 / --template-docx / --visual-audit）
python -X utf8 "<技能目录>/scripts/docx_builder.py" build paper.json --out dist/paper.docx --palette academic-paper --visual-audit

# 3. 副本原生修订、反向结构抽取与结构/OMML 审计
python -X utf8 "<技能目录>/scripts/docx_builder.py" revise dist/paper.docx --out dist/paper_rev.docx --replace "旧表述=>新表述"
python -X utf8 "<技能目录>/scripts/docx_builder.py" extract dist/paper.docx --out dist/extracted.json
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect dist/paper.docx
```
