# yf-design v3.0.0

统一视觉设计与学术文档出版 Agent Skill —— 将 **`yf-image v2.1.0`**、**`yf-aesthetic v1.4.0`**、品牌设计体系（Logo / CIP / SVG Icon / Banner）与全新 **学术论文排版 / DOCX / XLSX 表格 / 出版级 PDF / LaTeX 双引擎 / 科研配图** 整合于一套共享 OKLCH 审美内核之下。

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图视觉 DNA 抽色、全彩/灰度对照图 |
| **UI 审美与无障碍审查** | `scripts/ui_audit.py` + `references/ui-aesthetic.md` | 完整保留 `yf-aesthetic v1.4.0` 16 条门禁、静态源码 `file:line` 审计与复测闭环 |
| **海报 / 2K 图 / 分层 PSD** | `scripts/poster.py`、`psd_export.py`、`image_to_psd.py` | 完整保留 `yf-image v2.1.0` 可改字离线 HTML（改稿保色保字体）、`--scale 2` 真 2K PNG/JPG/PDF/分层 PSD、`--strict-aesthetic`、位图抠图与 16 位蒙版 |
| **品牌 / Logo / CIP / 图标 / 生图** | `scripts/brand_kit.py`、`image_gen.py` | BM25 风格与交付物检索、品牌简报、离线 HTML 品牌画廊、反 AI 味生图提示词包与 Gemini API 直出 |
| **300/600 DPI 科研配图** | `scripts/figure_chart.py` | Matplotlib + Okabe-Ito 变体色盲友好色板、中文字体自动绑定、单图/多子图 `(a)(b)` 导出 PNG + 矢量 SVG/PDF |
| **论文排版与 DOCX** | `scripts/docx_builder.py` | 中文宋体/黑体 + Times 显式 `w:eastAsia` 绑定、学术三线表、右对齐公式编号、目录与页码域、GB/T 7714 悬挂缩进 + `--inspect` 质量审计 |
| **XLSX 动态公式表格与三线表** | `scripts/table_builder.py` | 原生 Excel 公式汇总（`=SUM`/`=AVERAGE`）、中文双宽列宽、冻结表头、打印一页宽、原生图表、公式错误审计 + 同源导出 LaTeX `booktabs`/Markdown/HTML 三线表 |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏 HTML/CSS Paged Media → Playwright 印刷 PDF、PyMuPDF 合并/拆分/逐页转图/空白页核查 + 灰度层次审计 |
| **LaTeX 论文双引擎** | `scripts/latex_builder.py` | `cn-article` (`ctexart`) / `ieee` / `acm` / `arxiv` 模板生成 + 括号/环境/引用/图路径/三线表静态 Linter + Tectonic/XeLaTeX 真编译（缺失时一键装 Tectonic 或 `--fallback-pdf` 经 HTML/Playwright 输出同色板 PDF） |

## 架构特点

- **薄路由入口防上下文膨胀**：`yf-design/SKILL.md` 仅 30 余行，任务按需读取 `references/*.md`。
- **全自动化验证**：运行 `python -X utf8 tests/run_all.py` 一键覆盖全部继承回归测试与新增文档出版、UI 门禁、品牌与科研配图测试。
