# LaTeX 论文（含国内 6 校学位论文）与 GB/T 7714 双引擎编译规范（v4.4.0）

## 11 套内置零 Tailwind OKLCH 模板（100% 离线兼容 Tectonic）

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
| `ieee` | IEEE 双栏会议/期刊 | `IEEEtran` 双栏 + 兼容 `subcaption` 保护 + `IEEEtran` 参考文献样式，含中文自动注入 `ctex` |
| `acm` | ACM 风格双栏会议 | Letter 紧凑双栏几何、`booktabs`、含中文自动注入 `ctex` |
| `arxiv` | 英文/中英预印本与技术报告 | `article` 单栏、`geometry`、`booktabs`、`yf-colors.tex` |

> 高校模板均由 `scripts/thesis_presets.py` + `scripts/gbt7714.py` 驱动，基于离线缓存完备的 `ctexart`+`\ctexset`+`amsmath`+零宏包依赖 `thebibliography`（同时写出 `references.bib` 备份），无需额外宏包即可通过 Tectonic 纯离线真编译；XeLaTeX 分支自动按需执行 `bibtex` + 多遍编译。

## 代码块、交叉引用、分组表头与质量闭环

1. **代码块、学术高频块、多子图、交叉引用与表注**：存在 `code_blocks` 时自动加载 `listings` 并定义与 `yf-colors.tex` 一致的 `yfcode` 样式，代码正文原样输出不转义（未识别语言省略 `language=` 防 TeX 报错）；支持 `ordered_bullets` 有序列表、`callouts`（`theorem`/`lemma`/`algorithm`/`note` 五模板全兼容环境与 `@thm:`/`@lem:`/`@alg:`/`@note:` 交叉引用）、`figures[].subfigures` 按需加载 `subcaption` 输出 `(a)(b)` 子图题注与 `\label`、`@fig:`/`@tab:`/`@eq:` → `\ref`/`\eqref`、`[^1]` → `\footnote{}` 及表格 `header_groups`（`\multicolumn` + `\cmidrule(lr)`）与表底 `note` 注脚。
2. **静态 Linter（`lint`）**：自动跳过 `\begin{lstlisting}...\end{lstlisting}` 正文防止代码 `{}`/`%` 误报，拦截花括号失衡、`\begin`/`\end` 错配、`.bib` 未定义 `\cite`、缺失 `\includegraphics`、占位符残留，并预警表格竖线 `|` 与未定义 `\ref`/`\eqref`（第 7 项非阻塞 `undefined-ref` 预警）。
3. **日志诊断 + 视觉审计（`--visual-audit`）**：调用 Tectonic `--keep-logs` / XeLaTeX 真编译后解析 `.log`（`Overfull \hbox`、未定义引用与致命错误）；开启 `--visual-audit` 时自动执行 `inspect_pdf` + 逐页栅格化 + 灰度对照图（白底页沿用 `(dark_pct + mid_pct) > 0.05` 墨色判定）；无 TeX 编译器时 `--fallback-pdf --spec paper.json` 透传视觉审计。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/latex_builder.py" generate paper.json --out-dir dist/tex --template cn-thesis-tsinghua --palette academic-paper
python -X utf8 "<技能目录>/scripts/latex_builder.py" lint dist/tex/main.tex
python -X utf8 "<技能目录>/scripts/latex_builder.py" build dist/tex/main.tex --spec paper.json --fallback-pdf --visual-audit --out dist/tex/main.pdf
```
