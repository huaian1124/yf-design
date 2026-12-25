# 学术论文、高校学位论文排版、形式审查与自动修复规范（v4.4.0）

## 核心排版与出版纪律

- **脚手架初始化、存量文档反向导入与 Markdown 单源多端编排**：新项目用 `scripts/paper_ingest.py init <dir> --template cn-article` 生成可编译工程；存量旧稿用 `paper_ingest.py import-docx <legacy.docx> --out manuscript.md` 或 `import-pdf <legacy.pdf> --out manuscript.md` 反向抽取正文、表格、公式与内嵌图片资产（严格保持原始块顺序），再经 `paper_ingest.py compile` 同源翻新输出 `.docx` + `.tex/.bib/.pdf` + 出版 `.pdf`。
- **统一交叉引用、脚注、高频学术块与表底注脚**：支持 `@eq:id`/`@fig:id`/`@tab:id`/`@thm:id`/`@lem:id`/`@alg:id`/`@note:id`（行内代码免替换）三端自动编号；`[^1]` 脚注三端对齐；支持有序列表、`:::theorem` / `:::lemma` / `:::algorithm` / `:::note` 围栏学术框、`:::subfigures` 子图、`header_groups` 两级分组表头与表格底部 `note` 注脚（`<!-- note: ... -->`）。
- **行内 + 独立原生 OMML 公式与富文本**：`docx_builder.py` 支持段落/列表行内 `$...$` 公式、`` `code` ``、`**粗体**`、`*斜体*` 与货币金额 `$5 - $10` 误判防护；独立公式优先经 Pandoc（带 LRU 深拷贝缓存）转为原生 `<m:oMath>`，置于无边框两列表实现「居中公式 + 右对齐 `(1)` 编号」。
- **双栏连续分节与国内高校学位论文预设（`scripts/thesis_presets.py`）**：`columns: 2` 首节单栏摘要 + `CONTINUOUS` 连续双栏正文；内置 **7 套学位论文预设**（`cn-thesis` 通用国标、`cn-thesis-tsinghua`、`cn-thesis-pku`、`cn-thesis-zju`、`cn-thesis-fudan`、`cn-thesis-sjtu`、`cn-thesis-ustc`），支持 `thesis_meta`（校名/学位/院系/专业/学号/导师/分类号/UDC）、下划线封面表、独创性声明、罗马前置节 + TOC + 阿拉伯正文节、章前分页、**按章编号（`图 1-1`/`表 2.1`/`(3-1)` 并同步更新交叉引用）**与致谢；兼容 Pandoc `$$ {#eq:id}` 与 `Table: 标题 {#tab:id}` 语法。
- **GB/T 7714-2015 精细参考文献引擎（`scripts/gbt7714.py`）**：三端（DOCX/PDF/LaTeX）共享，支持 `gbt7714-numerical`（顺序编码制，行内自动压缩 `[1-3, 5]` + 可选上标）与 `gbt7714-author-year`（著者-出版年制，中英排序 + 同年 `2024a/2024b` 消歧）；覆盖 12+ 文献类型标识（`[J]`/`[M]`/`[C]`/`[D]`/`[R]`/`[S]`/`[P]`/`[N]`/`[EB/OL]`/`[J/OL]`/`[DB/OL]`/`[CP/OL]`）、超 3 位作者截断 `等`/`et al.` 与缺失字段审计。
- **中英双字体显式绑定**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码。
- **长表跨页加固与孤寡行防护**：DOCX 单/两级分组表头统一写入 `<w:tblHeader/>` 跨页自动重复、全部数据行加 `<w:cantSplit/>` 防单行劈裂、标题 `keep_with_next` + 正文 `widow_control`；PDF 表格区使用 `figure.tbl-block` + `thead { display: table-header-group; }` 允许长表流式跨页续表头。
- **论文形式审查与存量 Word 一键无损修复闭环（`scripts/thesis_audit.py` / `scripts/thesis_fixer.py`）**：`paper-audit` 扫描 `.docx`/`.pdf` 执行 12 条学术与高校门禁（页边距、空白页、东亚字体绑定、占位/源码/双写前缀、断号/孤立引用、插图有效印刷 DPI 与 GB/T 7714 双向核对）；`paper-fix` 对存量 `.docx` 在新副本上自动校准 A4/高校页边距、绑定 `w:eastAsia` 双字体、补齐两级表头 `<w:tblHeader/>`/`<w:cantSplit/>` 与标题 `keep_with_next`、清理双写前缀与尾空段、对低 DPI/占位/断号精准写入 Word 原生 `w:comment` 批注，并复审生成过 `ui_audit --render` 零缺陷的双模式前后对比报告 HTML。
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
# 4. GB/T 7714-2015 参考文献审计与 DOCX/PDF 学位论文形式审查报告
python -X utf8 "<技能目录>/scripts/gbt7714.py" format --bib refs.bib --style numeric --format text
python -X utf8 "<技能目录>/scripts/gbt7714.py" lint --bib refs.bib --strict
python -X utf8 "<技能目录>/scripts/thesis_audit.py" dist/paper.docx --preset cn-thesis-tsinghua --report-html dist/paper_audit.html --strict
python -X utf8 "<技能目录>/scripts/thesis_fixer.py" legacy.docx --out dist/legacy_fixed.docx --preset cn-thesis-fudan --html dist/fix_compare.html
```
