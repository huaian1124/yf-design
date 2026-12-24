# 学术论文与专业文档 DOCX 排版规范（v3.3.0）

## 核心排版与出版纪律

- **Markdown 单源多端编排**：推荐用 `scripts/paper_ingest.py compile manuscript.md --out-dir dist --targets docx,latex,pdf --visual-audit`，一份含 YAML frontmatter、`$$...$$` 公式、管道表格与图片的 Markdown 即可同源生成 `.docx` + `.tex/.bib/.pdf` + 出版 `.pdf`，避免多稿数据漂移。
- **原生可编辑 OMML 公式**：`docx_builder.py` 优先经 Pandoc 将 LaTeX 数学式转为原生 `<m:oMath>`（缺失 Pandoc 时回退纯 Python OMML），置于无边框两列表实现「居中可双击编辑公式 + 右对齐 `(1)` 编号」。
- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码。
- **模板套用与原生修订模式**：传 `--template-docx <模板.docx>` 可复用高校/期刊母版的页边距、页眉页脚与样式；修改已有文档用 `docx_builder.py revise` 在新副本上写入原生 `w:del`/`w:ins` 修订标记，绝不覆盖原稿。
- **结构 + LibreOffice 视觉闭环**：`--visual-audit` 经隔离 Profile 调用 LibreOffice 转 PDF → PyMuPDF 逐页 PNG → `aesthetic_audit.py` 灰度对照图，实测跨页断行与视觉层级。

## 常用命令

```powershell
# 1. Markdown 单源一键产出 DOCX + LaTeX(+PDF) + 出版 PDF（含视觉审计）
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile paper.md --out-dir dist --targets docx,latex,pdf --visual-audit

# 2. 由 JSON 生成 DOCX（支持 --template-docx 与 --visual-audit）
python -X utf8 "<技能目录>/scripts/docx_builder.py" build paper.json --out dist/paper.docx --palette academic-paper --visual-audit

# 3. 副本原生修订改稿与结构/OMML 审计
python -X utf8 "<技能目录>/scripts/docx_builder.py" revise dist/paper.docx --out dist/paper_rev.docx --replace "旧表述=>新表述"
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect dist/paper.docx
```
