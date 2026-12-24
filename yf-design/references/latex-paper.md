# LaTeX 论文排版、静态校验、日志诊断与双引擎编译规范（v3.4.0）

## 5 套内置零 Tailwind OKLCH 模板（全兼容 Tectonic）

| 模板名 | 适用场景 | 特性说明 |
| --- | --- | --- |
| `cn-article` | 中文期刊/课程论文 | `ctexart`、A4、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |
| `cn-thesis` | 中文毕业/学位论文 | 独立封面页、罗马页码中英双摘要、自动目录、`fancyhdr` 页眉、1.5 倍行距 |
| `ieee` | IEEE 双栏会议/期刊 | `IEEEtran` 双栏 + 兼容 `subcaption` 保护 + `IEEEtran` 参考文献样式，含中文自动注入 `ctex` |
| `acm` | ACM 风格双栏会议 | Letter 紧凑双栏几何、`booktabs`、含中文自动注入 `ctex` |
| `arxiv` | 英文/中英预印本与技术报告 | `article` 单栏、`geometry`、`booktabs`、`yf-colors.tex` |

## 代码块、多子图与质量闭环

1. **代码块与多子图按需加载**：存在 `code_blocks` 时自动加载 `listings` 并定义与 `yf-colors.tex` 一致的 `yfcode` 样式，代码正文原样输出不转义，常见语言自动映射（未识别语言省略 `language=` 防 TeX 报错）；存在 `figures[].subfigures` 时按需加载 `subcaption` 并排输出 `(a)(b)` 独立子图题注与标签。
2. **静态 Linter（`lint`）**：自动跳过 `\begin{lstlisting}...\end{lstlisting}` 正文防止代码 `{}`/`%` 误报，拦截花括号失衡、`\begin`/`\end` 错配、`.bib` 未定义 `\cite`、缺失 `\includegraphics`、占位符残留，预警表格竖线 `|`。
3. **日志诊断 + 视觉审计（`--visual-audit`）**：调用 Tectonic `--keep-logs` / XeLaTeX 真编译后解析 `.log`（`Overfull \hbox`、未定义引用与致命错误）；开启 `--visual-audit` 时自动执行 `inspect_pdf` + 逐页栅格化 + 灰度对照图（白底页沿用 `(dark_pct + mid_pct) > 0.05` 墨色判定）；无 TeX 编译器时 `--fallback-pdf --spec paper.json` 透传视觉审计。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/tex --template cn-thesis --palette academic-paper
python -X utf8 "<技能目录>/scripts/latex_builder.py" lint dist/tex/main.tex
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/tex/main.tex --spec paper.json --fallback-pdf --visual-audit --out dist/tex/main.pdf
```
