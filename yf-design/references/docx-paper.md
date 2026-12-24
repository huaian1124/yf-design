# 学术论文与专业文档 DOCX 排版规范（v3.4.0）

## 核心排版与出版纪律

- **Markdown 单源多端编排**：推荐用 `scripts/paper_ingest.py compile manuscript.md --out-dir dist --targets docx,latex,pdf --visual-audit`，一份含 YAML frontmatter、`$$...$$` 公式、围栏代码块、管道表格与图片/子图的 Markdown 即可同源生成 `.docx` + `.tex/.bib/.pdf` + 出版 `.pdf`，避免多稿数据漂移。
- **行内 + 独立原生 OMML 公式与富文本**：`docx_builder.py` 支持段落/列表行内 `$...$` 公式、`` `code` ``、`**粗体**`、`*斜体*` 与货币金额 `$5 - $10` 误判防护；独立公式优先经 Pandoc（带 LRU 深拷贝缓存）转为原生 `<m:oMath>`，置于无边框两列表实现「居中公式 + 右对齐 `(1)` 编号」。
- **学位论文分节与代码块**：`template: cn-thesis` 自动编排封面、中英双摘要、罗马页码前置节 + 自动 TOC 域 + 阿拉伯页码重置正文节；`code_blocks` 渲染为等宽浅底带标头代码框。
- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码。
- **模板套用、反向抽取、原生修订与视觉闭环**：传 `--template-docx` 复用高校/期刊母版；`extract` 反向抽取大纲、段落（含 `<m:t>` 公式文本）与表格 JSON；`revise` 在副本写入原生 `w:del`/`w:ins` 修订；`--visual-audit` 经 LibreOffice → PDF → PyMuPDF → 灰度对照图闭环实测。

## 常用命令

```powershell
# 1. Markdown 单源一键产出 DOCX + LaTeX(+PDF) + 出版 PDF（含视觉审计）
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile paper.md --out-dir dist --targets docx,latex,pdf --visual-audit

# 2. 由 JSON 生成 DOCX（支持 cn-paper / cn-thesis / --template-docx / --visual-audit）
python -X utf8 "<技能目录>/scripts/docx_builder.py" build paper.json --out dist/paper.docx --palette academic-paper --visual-audit

# 3. 副本原生修订、反向结构抽取与结构/OMML 审计
python -X utf8 "<技能目录>/scripts/docx_builder.py" revise dist/paper.docx --out dist/paper_rev.docx --replace "旧表述=>新表述"
python -X utf8 "<技能目录>/scripts/docx_builder.py" extract dist/paper.docx --out dist/extracted.json
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect dist/paper.docx
```
