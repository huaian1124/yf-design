# LaTeX 论文排版、静态校验、日志诊断与双引擎编译规范（v3.3.0）

## 5 套内置零 Tailwind OKLCH 模板（全兼容 Tectonic）

| 模板名 | 适用场景 | 特性说明 |
| --- | --- | --- |
| `cn-article` | 中文期刊/课程论文 | `ctexart`、A4、`booktabs`、`amsmath`、`hyperref`、`yf-colors.tex` |
| `cn-thesis` | 中文毕业/学位论文 | 独立封面页、罗马页码中英双摘要、自动目录、`fancyhdr` 页眉、1.5 倍行距 |
| `ieee` | IEEE 双栏会议/期刊 | `IEEEtran` 双栏 + `IEEEtran` 参考文献样式，含中文时自动注入 `ctex` |
| `acm` | ACM 风格双栏会议 | Letter 紧凑双栏几何、`booktabs`、含中文时自动注入 `ctex` |
| `arxiv` | 英文/中英预印本与技术报告 | `article` 单栏、`geometry`、`booktabs`、`yf-colors.tex` |

## 静态门禁 + TeX 编译日志诊断

1. **静态 Linter（`lint`）**：拦截花括号失衡、`\begin`/`\end` 错配、`.bib` 未定义 `\cite`、缺失 `\includegraphics` 文件、占位符残留，预警表格竖线 `|`。
2. **日志诊断（`log_diagnostics`）**：调用 Tectonic `--keep-logs` / XeLaTeX 真编译后自动解析 `.log`，结构化汇报 `Overfull \hbox`（溢出 pt 与行号）、未解析引用 `undefined_refs` / `undefined_cites` 与致命错误。
3. **双引擎策略**：自动探测 `TECTONIC_BIN` → `.yf-design-runtime/bin/tectonic` → PATH(`tectonic`/`xelatex`/`lualatex`/`pdflatex`) → `D:\Tectonic\tectonic.exe`，自动透传 Windows 系统代理与 `D:\Tectonic\cache`；无 TeX 编译器时可传 `--fallback-pdf --spec paper.json` 以同色板 HTML/Playwright 输出 PDF 并如实标明引擎名。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/tex --template cn-thesis --palette academic-paper
python -X utf8 "<技能目录>/scripts/latex_builder.py" lint dist/tex/main.tex
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/tex/main.tex --spec paper.json --fallback-pdf --out dist/tex/main.pdf
```
