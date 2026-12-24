# LaTeX 论文排版、静态校验与双引擎编译规范

## 支持模板与统一样式

| 模板名 | 适用场景 | 底层宏包 |
| --- | --- | --- |
| `cn-article` | 中文期刊/课程/毕业论文 | `ctexart`、`geometry`、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |
| `ieee` | IEEE 双栏会议/期刊 | `IEEEtran`、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |
| `acm` | ACM SIGCONF 双栏会议 | `acmart`、`booktabs`、`yf-colors.tex` |
| `arxiv` | 英文预印本/单栏技术报告 | `article`、`geometry`、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |

所有模板自动生成并 `\input{yf-colors.tex}`，使超链接、章节重点色与配套科研图表、海报、DOCX 保持同一套零 Tailwind OKLCH 色板。

## 静态门禁（Lint）

`latex_builder.py lint` 强制检查：
1. **花括号与环境成对**：拦截未闭合 `{}` 与 `\begin{...}`/`\end{...}` 错配。
2. **参考文献键完整性**：核对所有 `\cite{key}` 是否在同目录 `.bib` 中存在对应条目。
3. **插图路径存在性**：检查 `\includegraphics{...}` 所指文件（含 `.png`/`.pdf`/`.jpg`/`.eps` 隐式扩展名）是否真实存在。
4. **学术三线表规范**：预警 `tabular` 中出现竖线 `|`，强制推荐使用 `booktabs`（`\toprule`/`\midrule`/`\bottomrule`）。
5. **反占位符残留**：拦截 `TODO`/`TBD`/`Lorem ipsum`/`Sarah Chen`/`Acme Corp`。

## 双引擎编译策略

1. **优先真实 TeX 编译**：自动检测项目 `.yf-design-runtime/bin/tectonic` 或系统 PATH 中的 `tectonic`、`xelatex`、`lualatex`、`pdflatex`，存在时直接执行真编译。
2. **按需一键安装轻量 Tectonic**：若本机无 TeX 发行版，可运行 `setup_runtime.py --mode latex` 自动下载轻量单文件 Tectonic 编译器（无需安装数 GB TeX Live）。
3. **同色板 HTML/Playwright 出版 PDF 兜底**：未装 TeX 且需立即交付审阅 PDF 时，传 `--fallback-pdf --spec paper.json`，由 `pdf_builder.py` 使用同一份 JSON 与 OKLCH 色板渲染出版级 PDF，并在报告中明确标注 `"engine": "html-fallback-pdf"`（绝不伪报 TeX 编译成功）。

## 命令示例

```powershell
# 1. 由论文 JSON 生成完整 LaTeX 工程（main.tex + references.bib + yf-colors.tex）并自动 Lint
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/latex --template cn-article --palette academic-paper

# 2. 对已有 .tex 单独跑静态校验
python -X utf8 "<技能目录>/scripts/latex_builder.py" lint dist/latex/main.tex

# 3. 双引擎编译（有 Tectonic/XeLaTeX 真编译；缺失时开启 --fallback-pdf 输出同色板 PDF）
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/latex/main.tex --spec paper.json --fallback-pdf --out dist/latex/main.pdf
```
