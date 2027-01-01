# LaTeX 论文（25 模板含国内 10 校 C9+武大、国际 3 顶刊 + 3 顶会 ACL/CVPR/ICLR、国自然、简历、回复信与答辩 Beamer）编译规范（v5.37.0）

## 25 套内置零 Tailwind OKLCH 模板（100% 离线兼容 Tectonic）

| 模板名 | 适用场景 | 特性说明 |
| --- | --- | --- |
| `cn-article` | 中文期刊/课程论文 | `ctexart`、A4、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |
| `cn-thesis` | 通用国标学位论文 | 独立封面页、罗马页码中英双摘要、自动目录、`fancyhdr` 页眉、1.5 倍行距 |
| `cn-thesis-tsinghua` | 清华学位论文预设 | `第 1 章` 黑体居中、按章短横编号（`\numberwithin` `1-1`）、封面信息表、独创性声明、致谢与 GB/T 7714 |
| `cn-thesis-pku` | 北大学位论文预设 | `第一章` 汉字章号、按章点分编号（`1.1`）、2.8cm 装订边、高校眉题与 GB/T 7714 |
| `cn-thesis-zju` | 浙大学位论文预设 | `第 1 章`、按章点分编号（`1.1`）、中英双题名封面、独创性声明与 GB/T 7714 |
| `cn-thesis-fudan` | 复旦学位论文预设 | `第一章` 汉字章号、按章点分编号（`1.1`）、左 3.0cm 装订边、双语封面与 GB/T 7714 |
| `cn-thesis-sjtu` | 上交学位论文预设 | `第一章` 汉字章号、按章短横编号（`1-1`）、左右 3.0cm 边距、双语封面与 GB/T 7714 |
| `cn-thesis-ustc` | 中科大学生学位论文预设 | `第 1 章`、按章点分编号（`1.1`）、左右 2.8cm 边距、双语封面与 GB/T 7714 |
| `cn-thesis-nju` | 南大学位论文预设 | `第一章` 汉字章号、按章点分编号（`1.1`）、四边 2.5cm 边距、双语封面与 GB/T 7714 |
| `cn-thesis-hit` | 哈工大学位论文预设 | `第一章` 汉字章号、按章短横编号（`1-1`）、上 3.0/左 2.8cm 装订边、双语封面与 GB/T 7714 |
| `cn-thesis-xjtu` | 西交大学位论文预设 | `第 1 章`、按章短横编号（`1-1`）、上下 2.6/左右 2.5cm 边距、双语封面与 GB/T 7714 |
| `cn-thesis-whu` | 武大学位论文预设 | `第一章` 汉字章号、按章点分编号（`1.1`）、四边 2.5cm 边距、双语封面与 GB/T 7714 |
| `ieee` | IEEE 双栏会议/期刊 | `IEEEtran` 双栏 + 兼容 `subcaption` 保护 + `IEEEtran` 参考文献样式，含中文自动注入 `ctex` |
| `acm` | ACM 风格双栏会议 | Letter 紧凑双栏几何、`booktabs`、含中文自动注入 `ctex` |
| `arxiv` | 英文/中英预印本与技术报告 | `article` 单栏、`geometry`、`booktabs`、`yf-colors.tex` |
| `springer-nature` | Springer Nature 国际期刊 | A4 10.5pt、左对齐刊类微标与主色竖线浅底摘要块、`fancyhdr` 运行页眉、纯离线 Tectonic 一步编译 |
| `elsevier` | Elsevier 国际期刊 | A4 10pt（支持 `columns: 2`）、上下双细线摘要框、`highlights` 亮点清单与刊名底栏、纯离线 Tectonic 一步编译 |
| `neurips` | NeurIPS 国际顶会预印本 | Letter 5.5in×9.0in 经典版心、上粗 4pt/下细 1pt 标题双横线、居中缩进摘要与预印本页脚、纯离线 Tectonic 编译 |
| `acl` | ACL 风格计算语言学顶会 | A4 双栏（25mm 边距、6mm 栏距）、支持 `anonymous: true` 双盲页眉与 `limitations`/`ethics_statement` 无编号专节 |
| `cvpr` | CVPR 风格计算机视觉顶会 | Letter 双栏（1in/1.125in/0.6875in、0.3125in 栏距）、支持 `anonymous: true` 与 `paper_id` 审稿页眉 |
| `iclr` | ICLR 风格机器学习顶会 | Letter 单栏 5.5in 版心、标志性上下双横线标题（2pt/0.8pt）与按 `anonymous` 切换的审稿/发表页眉 |
| `nsfc-proposal` | 国家自然科学基金正文参考版式 | 借鉴 `NSFC-LaTex`：`ctexart`、浅蓝层级标题 `（一）`/`1.`/`(1)`、楷体填写提纲提示、三线表与 GB/T 7714（正式申报前请核对当年官方 Word 模板） |
| `academic-cv` | 单源中英双语学术简历 | 借鉴 `rendercv`/`Awesome-CV`：模块化教育/任职/基金/论文自动加粗本人姓名、联络栏，同步兼容 `pdf_builder.py` 导出 HTML/PDF |
| `rebuttal` | 审稿意见逐条回复信 2.0 | 支持 `common_responses` 跨审稿人共性回复、独立编号嵌入式 `Table R1`/`Figure R1`、`layout: "compact-1page"` 双栏单页与 `max_pages` 超页门禁、`double-blind`/`single-blind` 切换，离线 Tectonic 真编译 |
| `academic-beamer` | 16:9 学术答辩/顶会幻灯片 | 借鉴 Metropolis 极简风格：原生 `beamer` 16:9 宽屏进度条、封面/章节/两栏/公式/三线表/文献帧，自动兼容常规论文 `sections` 分帧，离线 Tectonic 真编译并同步兼容 `pdf_builder.py` |

> 高校模板均由 `scripts/thesis_presets.py` + `scripts/gbt7714.py` 驱动，基于离线缓存完备的 `ctexart`+`\ctexset`+`amsmath`+零宏包依赖 `thebibliography`（同时写出 `references.bib` 备份），无需额外宏包即可通过 Tectonic 纯离线真编译；XeLaTeX 分支自动按需执行 `bibtex` + 多遍编译。
> 国际顶刊/顶会（`springer-nature`/`elsevier`/`neurips`/`acl`/`cvpr`/`iclr`）默认由 `scripts/_intl_bib.py` 按 CSL 风格自动输出纯英文原生参考文献（`ieee` / `acl` / `nature` / `acm`，不含 `[J]`/`[C]//`），可通过 `bib_style` 覆盖或显式设为 `"gbt7714"` 回退国标；章节/公式/表头兼容别名 `title` / `tex` / `columns`。

## 代码块、交叉引用、分组表头与质量闭环

1. **代码块、学术高频块、多子图、交叉引用与表注**：存在 `code_blocks` 时自动加载 `listings` 并定义与 `yf-colors.tex` 一致的 `yfcode` 样式，代码正文原样输出不转义（未识别语言省略 `language=` 防 TeX 报错）；支持 `ordered_bullets` 有序列表、`callouts`（`theorem`/`lemma`/`algorithm`/`note` 五模板全兼容环境与 `@thm:`/`@lem:`/`@alg:`/`@note:` 交叉引用）、`figures[].subfigures` 按需加载 `subcaption` 输出 `(a)(b)` 子图题注与 `\label`、`@fig:`/`@tab:`/`@eq:` → `\ref`/`\eqref`、`[^1]` → `\footnote{}` 及表格 `header_groups`（`\multicolumn` + `\cmidrule(lr)`）与表底 `note` 注脚。
2. **静态 Linter（`lint`）**：自动跳过 `\begin{lstlisting}...\end{lstlisting}` 正文防止代码 `{}`/`%` 误报，拦截花括号失衡、`\begin`/`\end` 错配、`.bib` 未定义 `\cite`、缺失 `\includegraphics`、占位符残留，预警表格竖线 `|` 与未定义 `\ref`/`\eqref`（第 7 项非阻塞），并新增第 8 项**裸货币 `$` 漏转义检测**（排除数学环境、`$$...$$`、`\(...\)`、`\[...\]` 与 `\$`）和第 9 项**双栏模式 ≥5 列 `tabular` 无 `\resizebox`/`tabularx`/`table*` 防护预警**；`lint` 与 `build` 均支持 `--sarif <path>` 导出 OASIS SARIF 2.1.0。
3. **文内引用 ↔ 参考文献双向核对与多格式互转去重（`gbt7714.py cross-check / convert / dedupe`）**：`cross-check` 自动剥离代码块与注释后提取引文键并检出缺失/未被引/重复键；**`convert`** 纯标准库实现 BibTeX ↔ RIS ↔ CSL-JSON 六向无损互转；**`dedupe`** 跨异构文件按 DOI/arXiv 与归一化标题+首作者+年份两级智能去重并自动补全最全字段。
4. **日志诊断 + 视觉审计（`--visual-audit`）**：调用 Tectonic `--keep-logs` / XeLaTeX 真编译后解析 `.log`（`Overfull \hbox`、未定义引用与致命错误）；开启 `--visual-audit` 时自动执行 `inspect_pdf` + 逐页栅格化 + 灰度对照图（白底页沿用 `(dark_pct + mid_pct) > 0.05` 墨色判定）；无 TeX 编译器时 `--fallback-pdf --spec paper.json` 透传视觉审计。

## 数学公式美学与人类易读排印（v5.37.0）

- **多环境与多行对齐**：`equations[]` 除字符串与 `{"expr", "label"}` 外，支持 `env`（`equation` / `align` / `aligned` / `gather` / `cases`）、`lines: list[str]`（自动用 `\\` 拼接，保留显式 `&` 对齐符）及 `numbered: bool`（设为 `false` 时自动切换星号环境 `equation*`/`align*`/`gather*`）。
- **变量释义块（`where` / `legend`）**：支持 `list[str]` 或 `str`，在公式后以 `\par\vspace{0.35\baselineskip}\noindent` 输出「其中，」（中文模板）或 `where `（英文模板）前缀，内部经 `_inline()` 渲染行内 `$...$` 符号；`_spec_schema.py` 自动将别名 `legend` 归一为 `where`。
- **双栏防越界与呼吸留白**：双栏模板（`ieee`/`acm`/`acl`/`cvpr` 或双栏 `elsevier`）的单行 `equation`/`equation*`（不含 `\begin{`）自动包裹 `\sbox0{$\displaystyle ...$}\ifdim\wd0>0.82\linewidth\resizebox{0.82\linewidth}{!}{\usebox0}\else\usebox0\fi`，防止公式溢出栏界或与右侧编号 `(1)` 撞车；`align`/`gather` 等多行环境不套 `\sbox0` 以免破坏对齐。所有论文模板（不含 `academic-beamer`/`academic-cv`）统一在导言区通过 `\AtBeginDocument` 设置 `abovedisplayskip`/`belowdisplayskip` 为 `9pt plus 2pt minus 2pt`，赋予公式清晰呼吸留白。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/tex --template neurips --palette academic-paper
python -X utf8 "<技能目录>/scripts/gbt7714.py" cross-check --text paper.md --bib refs.bib --strict
python -X utf8 "<技能目录>/scripts/gbt7714.py" convert refs.bib --out dist/refs.ris --json
python -X utf8 "<技能目录>/scripts/gbt7714.py" dedupe refs_a.bib refs_b.ris refs_c.json --out dist/merged.bib --json
python -X utf8 "<技能目录>/scripts/latex_builder.py" lint dist/tex/main.tex --sarif dist/tex/lint.sarif.json
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/tex/main.tex --spec paper.json --fallback-pdf --visual-audit --sarif dist/tex/build.sarif.json --out dist/tex/main.pdf
python -X utf8 "<技能目录>/scripts/latex_builder.py" diff old.tex new.tex --out dist/diff/marked.tex --compile-pdf --report-json dist/diff/summary.json --report-md dist/diff/summary.md
python -X utf8 "<技能目录>/scripts/paper_ingest.py" submit-pack dist/tex/main.pdf --venue neurips --tex dist/tex/main.tex --bib refs.bib --out-dir dist/submit --sarif dist/submit/readiness.sarif.json --strict
python -X utf8 "<技能目录>/scripts/latex_builder.py" arxiv-pack dist/tex --out-dir dist/arxiv --main-tex main.tex --max-size-mb 50
python -X utf8 "<技能目录>/scripts/paper_ingest.py" cover-letter cover_spec.json --venue cell --out-dir dist/cover
python -X utf8 "<技能目录>/scripts/paper_ingest.py" star-methods krt_spec.json --out-dir dist/krt
```

> 修订比对、投稿就绪度门禁、arXiv 打包与投稿附件（v5.44.0–v5.51.0）：`latex_builder.py diff` 零 Perl 纯 Python 生成蓝增红删修订稿（保护数学公式与结构命令，支持 Tectonic 直出 PDF）；`submit-pack` 覆盖 9 大顶刊/顶会实测 PDF/DOCX 质量、页数/字数上限（`SUB001`）、双盲脱敏（`SUB002`）、配图规范（`SUB003`）、Source Data/图形摘要（`SUB004`）与引文核对（`SUB005`），输出洁净 `package/` + SHA-256 清单 + ZIP、离线双模式 HTML 证书与 SARIF 2.1.0；`arxiv-pack` 递归展平 `\input`/`\include`、剥离私有注释、裁剪冗余文件并校验 50MB 上限与 `.bbl` 就绪度，输出 `source/`、`arxiv_submission.tar.gz` 与 `arxiv_manifest.json`；**v5.51.0** 新增 `math-check`（公式一致性检查）、`pre-review`（投稿前模拟审稿）、`supplementary`（补充材料打包）、`cover-letter`（7 大顶刊/顶会附信 `.md`/`.tex`/`.docx`）与 `star-methods`（Cell Press STAR Methods KRT `.md`/`.tex`/`.docx`/`.xlsx`，含 RRID/Cat#/DOI 校验警告）。
