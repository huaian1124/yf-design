# 学术论文与专业文档 DOCX 排版规范（v3.8.0）

## 核心排版与出版纪律

- **脚手架初始化、存量文档反向导入与 Markdown 单源多端编排**：新项目用 `scripts/paper_ingest.py init <dir> --template cn-article` 生成可编译工程；存量旧稿用 `paper_ingest.py import-docx <legacy.docx> --out manuscript.md` 或 `import-pdf <legacy.pdf> --out manuscript.md` 反向抽取正文、表格、公式与内嵌图片资产（严格保持原始块顺序），再经 `paper_ingest.py compile` 同源翻新输出 `.docx` + `.tex/.bib/.pdf` + 出版 `.pdf`。
- **统一交叉引用、脚注、高频学术块与表底注脚**：支持 `@eq:id`/`@fig:id`/`@tab:id`/`@thm:id`/`@lem:id`/`@alg:id`/`@note:id`（行内代码免替换）三端自动编号；`[^1]` 脚注三端对齐；支持有序列表、`:::theorem` / `:::lemma` / `:::algorithm` / `:::note` 围栏学术框、`:::subfigures` 子图、`header_groups` 两级分组表头与表格底部 `note` 注脚（`<!-- note: ... -->`）。
- **行内 + 独立原生 OMML 公式与富文本**：`docx_builder.py` 支持段落/列表行内 `$...$` 公式、`` `code` ``、`**粗体**`、`*斜体*` 与货币金额 `$5 - $10` 误判防护；独立公式优先经 Pandoc（带 LRU 深拷贝缓存）转为原生 `<m:oMath>`，置于无边框两列表实现「居中公式 + 右对齐 `(1)` 编号」。
- **双栏连续分节与学位论文分节**：`columns: 2` 自动保持标题与摘要首节单栏，正文经 `CONTINUOUS` 连续分节切换双栏（栏间距 `420` twips），单图默认收窄至 `3.0` 英寸；`template: cn-thesis` 自动编排封面、中英双摘要、罗马页码前置节 + 自动 TOC 域 + 阿拉伯页码重置正文节；`code_blocks` 渲染为等宽浅底带标头代码框。
- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码。
- **母版智能探测、跨 Run 原生批注/修订与视觉闭环**：`inspect-template` 自动探测高校/期刊 `.docx` 母版的页面尺寸、页边距与中英文样式映射，传 `--template-docx` 复用母版样式；`comment` 与 `revise` 支持跨多个格式化 Run 精准定位锚点，在副本写入原生 `w:comment` 批注与 `w:del`/`w:ins` 修订（严禁覆盖原稿）；`extract` 反向抽取大纲、段落与表格 JSON；`--visual-audit` 经 LibreOffice → PDF → PyMuPDF → 灰度对照图闭环实测。

## 常用命令

```powershell
# 1. 新建论文脚手架，或将存量 Word/PDF 反向导入为 Markdown 单源后三端翻新编译
python -X utf8 "<技能目录>/scripts/paper_ingest.py" init my-paper --template cn-article
python -X utf8 "<技能目录>/scripts/paper_ingest.py" import-docx legacy.docx --out my-paper/manuscript.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" import-pdf legacy.pdf --out my-paper/from_pdf.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile my-paper/manuscript.md --out-dir dist --targets docx,latex,pdf --visual-audit

# 2. 由 JSON 生成 DOCX（支持 cn-paper / cn-thesis / columns: 2 / --template-docx / --visual-audit）
python -X utf8 "<技能目录>/scripts/docx_builder.py" build paper.json --out dist/paper.docx --palette academic-paper --visual-audit

# 3. 母版样式探测、副本跨 Run 原生审阅批注/修订、反向抽取与结构/OMML 审计
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect-template school_template.docx
python -X utf8 "<技能目录>/scripts/docx_builder.py" comment dist/paper.docx --out dist/paper_cmt.docx --comment "关键结论=>请补充误差置信区间" --author "审稿人"
python -X utf8 "<技能目录>/scripts/docx_builder.py" revise dist/paper.docx --out dist/paper_rev.docx --replace "旧表述=>新表述"
python -X utf8 "<技能目录>/scripts/docx_builder.py" extract dist/paper.docx --out dist/extracted.json
python -X utf8 "<技能目录>/scripts/docx_builder.py" inspect dist/paper.docx
```
