# 学术论文、高校学位论文排版、形式审查、双盲脱敏审计与自动修复规范（v5.42.0）

## 核心排版与出版纪律

- **脚手架初始化、存量文档双向无损反向导入与 Markdown 单源多端编排（v5.38.0）**：新项目用 `scripts/paper_ingest.py init <dir> --template cn-article` 生成可编译工程；存量旧稿用 `import-docx <legacy.docx> --out manuscript.md`、`import-pdf <legacy.pdf> --out manuscript.md` 或 `import-latex <legacy.tex> --out manuscript.md`（出版级升级：支持表格结构还原、双栏版面重排与自动剥离页眉页脚）反向抽取正文、表格、内嵌图片资产与数学公式——内置纯标准库 `_omml_to_latex.py` AST 还原引擎，高保真还原 Word 原生 OMML（分式/上下标/根号/求和积分/括号与 `cases` 分段/矩阵与 2 列对齐 `aligned`/`acc`/`bar`/`func`/`lim`/花体黑板粗体），同时识别 **2 列旧公式表、v5.37.0 对称 3 列居中公式表与 MathType `\[...\]`** 还原为块级 `$$...$$`；`parse_markdown_paper` 保留多行公式换行、自动推断 `env`、支持 `<!-- where: ... | ... -->` 或紧随公式的「其中：/where:」释义列表；`compile` 新增 `--math-mode omml|mathtype-tex` 透传至 DOCX 构建器。
- **统一交叉引用、脚注、高频学术块与表底注脚**：支持 `@eq:id`/`@fig:id`/`@tab:id`/`@thm:id`/`@lem:id`/`@alg:id`/`@note:id`（行内代码免替换）三端自动编号；`[^1]` 脚注三端对齐；支持有序列表、`:::theorem` / `:::lemma` / `:::algorithm` / `:::note` 围栏学术框、`:::subfigures` 子图、`header_groups` 两级分组表头与表格底部 `note` 注脚（`<!-- note: ... -->`）。
- **行内 + 对称三列真居中 OMML 与 MathType 双轨公式（v5.37.0）**：`docx_builder.py` 支持段落/列表行内 `$...$` 公式、`` `code` ``、`**粗体**`、`*斜体*` 与货币金额 `$5 - $10` 误判防护；独立公式采用**对称无边框三列表 `[1272, 6528, 1272]`**（左留白列 = 右编号列，彻底消除两列表偏心硬伤，上下留白 `110 dxa` ≈ 5.5pt），支持 `lines` / `env`（`align`/`aligned`/`gather`/`cases`）多行公式自动规范化为 Pandoc 兼容的 `aligned` / `cases` 并显式绑定 `Cambria Math` 字体。提供 `--math-mode omml`（默认，输出原生 `<m:oMathPara><m:oMath>`，支持 MathType `Convert Equations` 一键无损转对象）与 `--math-mode mathtype-tex`（输出标准 `\[ ... \]` 供 MathType `Alt+\` 一键转换）双轨互操作，支持 `numbered: false` 无编号公式与 `where` / `legend` 行内变量释义段（`thesis_audit.py` 同步拦截裸露 `\frac{`/`\sum_`/`$$...$$` 泄漏 `MATH_RAW_LATEX_LEAK` 并统计 `omml_equation_count`）。
- **双栏连续分节与国内高校学位论文预设（`scripts/thesis_presets.py`）**：`columns: 2` 首节单栏摘要 + `CONTINUOUS` 连续双栏正文；内置 **11 套学位论文预设（1 通用 + 10 校 C9 全覆盖 + 武大）**：`cn-thesis`、`tsinghua`、`pku`、`zju`、`fudan`、`sjtu`、`ustc`、`nju`、`hit`、`xjtu`、`whu`，支持 `thesis_meta`（校名/学位/院系/专业/学号/导师/分类号/UDC）、下划线封面表、独创性声明、罗马前置节 + TOC + 阿拉伯正文节、章前分页、**按章编号（`图 1-1`/`表 2.1`/`(3-1)` 并同步更新交叉引用）**与致谢；兼容 Pandoc `$$ {#eq:id}` 与 `Table: 标题 {#tab:id}` 语法。
- **GB/T 7714-2015 精细参考文献引擎（`scripts/gbt7714.py`）**：三端（DOCX/PDF/LaTeX）共享，支持 `gbt7714-numerical`（顺序编码制，行内自动压缩 `[1-3, 5]` + 可选上标）与 `gbt7714-author-year`（著者-出版年制，中英排序 + 同年 `2024a/2024b` 消歧）；覆盖 12+ 文献类型标识（`[J]`/`[M]`/`[C]`/`[D]`/`[R]`/`[S]`/`[P]`/`[N]`/`[EB/OL]`/`[J/OL]`/`[DB/OL]`/`[CP/OL]`）、超 3 位作者截断 `等`/`et al.` 与缺失字段审计。
- **中英双字体显式绑定与中文微排版底座（v5.41.0）**：所有正文、标题、表格、页眉页脚与参考文献均写入 `w:eastAsia`（宋体/黑体/微软雅黑）与 `w:ascii`（Times New Roman / Segoe UI），杜绝 Word/WPS 中文回退乱码；集成中文微排版底座（`heti` 避头尾 CSS、`pangu` 盘古之白自动间距与 `thesis_fixer --fix-cjk`）。
- **长表跨页加固与孤寡行防护**：DOCX 单/两级分组表头统一写入 `<w:tblHeader/>` 跨页自动重复、全部数据行加 `<w:cantSplit/>` 防单行劈裂、标题 `keep_with_next` + 正文 `widow_control`；PDF 表格区使用 `figure.tbl-block` + `thead { display: table-header-group; }` 允许长表流式跨页续表头。
- **论文形式审查、双盲投稿脱敏审计与存量 Word 一键无损修复闭环（`scripts/thesis_audit.py` / `scripts/thesis_fixer.py`）**：`paper-audit` 扫描 `.docx`/`.pdf` 执行 12 条学术与高校门禁；`blind-audit` 与 `anonymize` 执行双盲泄密审计与副本无损脱敏；`paper-fix` 对存量 `.docx` 在新副本上自动校准版式、**原位自愈裸露 LaTeX 公式源码（`MATH_RAW_LATEX_LEAK` → Word 原生 Cambria Math OMML，保护货币 `$5 - $10` 与合法 MathType `\[...\]`，可用 `--no-fix-math` 关闭，无 Pandoc 时安全回退审阅批注）**，并写入原生 `w:comment` 批注与双模式前后对比报告。
- **母版智能探测、跨 Run 原生批注/修订与视觉闭环**：`inspect-template` 自动探测高校/期刊 `.docx` 母版的页面尺寸、页边距与中英文样式映射，传 `--template-docx` 复用母版样式；`comment` 与 `revise` 支持跨多个格式化 Run 精准定位锚点，在副本写入原生 `w:comment` 批注与 `w:del`/`w:ins` 修订（严禁覆盖原稿）；`extract` 反向抽取大纲、段落与表格 JSON；`--visual-audit` 经 LibreOffice → PDF → PyMuPDF → 灰度对照图闭环实测。

## 常用命令

```powershell
# 1. 新建论文脚手架，或将存量 Word/PDF/LaTeX 反向导入为 Markdown 单源后三端翻新编译
python -X utf8 "<技能目录>/scripts/paper_ingest.py" init my-paper --template cn-article
python -X utf8 "<技能目录>/scripts/paper_ingest.py" import-docx legacy.docx --out my-paper/manuscript.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" import-pdf legacy.pdf --out my-paper/from_pdf.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" import-latex legacy.tex --out my-paper/from_tex.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" compile my-paper/manuscript.md --out-dir dist --targets docx,latex,pdf --math-mode omml --visual-audit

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
python -X utf8 "<技能目录>/scripts/thesis_audit.py" blind-audit dist/paper.docx --terms "作者名,高校名" --report-html dist/blind_report.html --json
python -X utf8 "<技能目录>/scripts/thesis_audit.py" anonymize dist/paper.docx --out dist/paper_blind.docx --terms "作者名,高校名" --json
python -X utf8 "<技能目录>/scripts/thesis_fixer.py" legacy.docx --out dist/legacy_fixed.docx --preset cn-thesis-fudan --fix-cjk --html dist/fix_compare.html
python -X utf8 "<技能目录>/scripts/docx_builder.py" diff old.docx new.docx --out dist/marked_rev.docx --report dist/diff_summary.json
python -X utf8 "<技能目录>/scripts/paper_ingest.py" submit-pack dist/paper.docx --venue nature --source-data dist/source_data.xlsx --out-dir dist/submit --sarif dist/submit/readiness.sarif.json --strict
python -X utf8 "<技能目录>/scripts/thesis_audit.py" statcheck dist/paper.pdf --html dist/statcheck.html --sarif dist/statcheck.sarif.json --strict
python -X utf8 "<技能目录>/scripts/thesis_audit.py" checklist dist/paper.pdf --guideline tripod-ai --md dist/tripod.md --docx dist/tripod.docx
python -X utf8 "<技能目录>/scripts/paper_ingest.py" credit authors_credit.json --out-dir dist/credit --style nature --lang en
python -X utf8 "<技能目录>/scripts/paper_ingest.py" cover-letter cover_spec.json --venue nature --out-dir dist/cover
python -X utf8 "<技能目录>/scripts/paper_ingest.py" star-methods krt_spec.json --out-dir dist/krt
```

> 修订比对、投稿门禁与科研诚信（v5.44.0–v5.51.0）：`docx_builder.py diff` 自动比对新旧 `.docx` 并写入原生 OOXML `<w:ins>`/`<w:del>` 追踪修订（无损保护 OMML 公式）；`submit-pack` 支持 `.docx`/`.pdf` 主稿输出 `READY`/`NEEDS_REVISION`/`BLOCKED` 判定、洁净 `package/` + SHA-256 清单 + ZIP、离线双模式 HTML 证书与 SARIF 2.1.0；`thesis_audit.py statcheck`/`checklist` 与 `paper_ingest.py credit` 覆盖统计 $p$ 值重算校验、4 大报告清单与 CRediT 14 角色贡献矩阵；**v5.51.0** 新增 `math-check`（公式一致性检查）、`pre-review`（投稿前模拟审稿）、`supplementary`（补充材料打包）、`cover-letter`（7 大顶刊/顶会附信 `.md`/`.tex`/`.docx`）与 `star-methods`（Cell Press STAR Methods KRT `.md`/`.tex`/`.docx`/`.xlsx`，含 RRID/Cat#/DOI 校验警告）。
