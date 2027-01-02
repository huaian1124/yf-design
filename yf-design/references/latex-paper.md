# LaTeX 论文（25 模板）编译与投稿规范

## 25 套离线 Tectonic 兼容模板（`scripts/latex_builder.py`）

- **中文期刊与 10 校学位论文（`scripts/thesis_presets.py` + `scripts/gbt7714.py`）**：`cn-article`、`cn-thesis`、`cn-thesis-tsinghua`、`cn-thesis-pku`、`cn-thesis-zju`、`cn-thesis-fudan`、`cn-thesis-sjtu`、`cn-thesis-ustc`、`cn-thesis-nju`、`cn-thesis-hit`、`cn-thesis-xjtu`、`cn-thesis-whu`（封面、声明、罗马前置、自动目录与按章编号）。
- **国际顶刊/顶会（默认 `scripts/_intl_bib.py` 英文 CSL：`ieee`/`acl`/`nature`/`acm`）**：`ieee`、`acm`、`arxiv`、`springer-nature`、`elsevier`、`neurips`、`acl`、`cvpr`、`iclr`（双栏表格防溢出、`anonymous: true`、含中文自动注入 `ctex`）。
- **基金、简历、回复信与答辩**：`nsfc-proposal`、`academic-cv`、`rebuttal`（回复信 2.0：`common_responses`、`Table/Figure R1`、`max_pages`）、`academic-beamer`（16:9 答辩幻灯片）。

## 数学公式、质量门禁与投稿打包

- **公式排版基准**：`equations[]` 支持 `env`（`equation`/`align`/`aligned`/`gather`/`cases`）、`lines`、`numbered` 与 `where`/`legend` 变量释义；双栏公式 `\sbox0` 限宽 `0.82\linewidth`；统一 `abovedisplayskip`/`belowdisplayskip` `9pt plus 2pt minus 2pt`。
- **学术块与静态 `lint`**：支持 `code_blocks`（`listings`）、`callouts`、`subfigures`、`@fig:`/`@tab:`/`@eq:`/`[^1]`、`header_groups`；`lint` 检查环境失配、未定义 `\cite`/`\ref`、缺图、占位符、裸货币 `$` 与双栏宽表，`lint`/`build` 支持 `--sarif` 与 `--fallback-pdf`/`--visual-audit`。
- **引文、修订、SI 与 arXiv（v5.57.0）**：`gbt7714.py` 提供 `cross-check`/`convert`（BibTeX↔RIS↔CSL-JSON）/`dedupe`；`latex_builder.py diff` 零 Perl 蓝增红删；`supplementary` 自动 S1 编号（Tectonic PDF + 原生 Word OMML DOCX + 正文交叉引用审计）；`arxiv-pack` 展平 `\input`、防 AI 代理配置泄密（自动排除 `CLAUDE.md`/`AGENTS.md`/`.cursor*` 等）、剥离 `\begin{comment}`/`\iffalse` 与 `--delete-commands todo,note` 并校验 50MB 与 `.bbl`；联动 `paper_ingest.py` `submit-pack`（9 刊门禁 `SUB001–SUB005`）、`cover-letter`（7 刊/会）与 `star-methods`（KRT）。

```powershell
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/tex --template neurips
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/tex/main.tex --spec paper.json --fallback-pdf --sarif dist/build.sarif.json --out dist/main.pdf
python -X utf8 "<技能目录>/scripts/latex_builder.py" supplementary si_spec.json --out-dir dist/si --main-text dist/tex/main.tex --compile-pdf --json
python -X utf8 "<技能目录>/scripts/latex_builder.py" arxiv-pack dist/tex --out-dir dist/arxiv --main-tex main.tex --max-size-mb 50
```
