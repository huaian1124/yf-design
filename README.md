# yf-design v3.5.0

统一视觉设计与学术文档出版 Agent Skill —— 将 **`yf-image v2.1.0`**、**`yf-aesthetic v1.4.0`**、品牌设计体系（Logo / 零 API 几何 SVG / CIP / Banner）与完整 **学术论文排版 / Markdown 单源多端编译（外部 `.bib` 统一引用 + `*.chart.json` 自动图表 + `subfigures` 三端并排）/ DOCX（行内+独立原生 OMML 公式 + `cn-thesis` 多节页码 + 代码块 + 反向抽取 + 模板 + 修订 + LibreOffice 视觉审计）/ XLSX（跨表公式 + 两级分组表头 `header_groups` + 条件格式 + `.xlsx` 反向抽三线表 + 打印视觉审计）/ 出版级 PDF（离线公式 + 代码块 + 抽取 + 中文水印）/ LaTeX 5 模板代码块与子图真编译 + 视觉审计 / UI 浅深双模式真渲染审计 / `--doctor` 零副作用环境自检** 整合于同一套零 Tailwind OKLCH 审美内核之下。

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 静态 + 深浅双模式渲染审计** | `scripts/ui_audit.py` + `references/ui-aesthetic.md` | 完整保留 `yf-aesthetic v1.4.0` 16 条门禁；`--render` 同进程实测浅/深色 1440px/320px 重排、200% 缩放、合成背景 WCAG 对比度（`dark-mode-low-contrast`）、24×24 触控区、Tab 焦点与灰度图 |
| **海报 / 2K 图 / 分层 PSD** | `scripts/poster.py`、`psd_export.py`、`image_to_psd.py` | 完整同步 `yf-image v2.1.0` 离线改字 HTML 保色保字体、`--scale 2` 真 2K PNG/PSD、`--strict-aesthetic`、位图抠图与 16 位蒙版 |
| **品牌 / Logo / 几何 SVG / CIP** | `scripts/brand_kit.py`、`image_gen.py` | BM25 检索、品牌简报、**零 API 5 种 OKLCH 几何品牌 SVG**（横排/`--icon-only`）、离线 HTML 画廊、反 AI 味提示词包与 Gemini API 直出 |
| **科研配图与矢量架构图** | `scripts/figure_chart.py` | 300/600 DPI PNG + 矢量 SVG/PDF：折线（误差棒/置信带/双 Y 轴）、柱状/**堆叠柱状（含 100% 归一化）**、箱线、小提琴、**散点线性回归+$R^2$**、**雷达与直角图混排**、热力图、显著性支架与矢量流程图 |
| **Markdown 单源多端 + DOCX** | `scripts/paper_ingest.py`、`docx_builder.py` | 一份 Markdown（含外部 `.bib` 引用、`*.chart.json` 自动图表、`subfigures` 并排与代码块）同步编排 DOCX + LaTeX + PDF；原生 `<m:oMath>`、双字体绑定、`cn-thesis` 多节页码、`extract` 抽取、`w:del/w:ins` 修订与 LibreOffice 视觉审计 |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、**两级分组表头 `header_groups`**、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + **`.xlsx` 反向抽取（含公式回退）**导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏 HTML/CSS Paged Media → Playwright 印刷 PDF（离线公式 + 代码块）、PyMuPDF 合并/拆分/逐页转图/空白页核查/`extract` 抽取/`stamp` 中文水印 + 灰度层次审计 |
| **LaTeX 5 模板与视觉闭环** | `scripts/latex_builder.py` | `cn-article` / `cn-thesis` / `ieee` / `acm` / `arxiv`；`listings` `yfcode` 代码块、`subfigures` 并排、跳过代码块的静态 Linter、Tectonic/XeLaTeX 真编译 + `.log` 诊断 + `--visual-audit` 灰度审计 |
| **环境初始化与 `--doctor` 自检** | `scripts/setup_runtime.py`、`tools/release.py` | `--doctor --json` 零副作用检查 Python/依赖/外部工具/能力矩阵（绝不泄露密钥）；`release.py` 上下文门禁（`SKILL.md <= 60` 行、每篇参考手册 `<= 90` 行）→ 全量测试 → 打包同步发布 |

## 测试与一键发布

```powershell
# 只读核查运行环境与能力就绪度
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\setup_runtime.py . --doctor --json

# 运行全量自动化与真编译/渲染验收套件
.yf-design-runtime\Scripts\python.exe -X utf8 tests\run_all.py

# 一键验收、打包、同步本机多端并发布 GitHub Release
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 3.5.0 --sync --publish
```
