# yf-design v3.7.0

统一视觉设计与学术文档出版 Agent Skill —— 将 **`yf-image v2.1.0`**、**`yf-aesthetic v1.4.0`**、**海报 5 模板与多平台社媒封面工厂（`poster_factory.py`）**、品牌设计体系（Logo / 零 API 几何 SVG / **纯标准库 ISO/IEC 18004 矢量 QR 码** / CIP / Banner）与完整 **学术论文排版 / Markdown 单源多端编译 / DOCX（原生 OMML 公式 + `columns: 2` 双栏连续分节 + `cn-thesis` 多节页码 + 原生 `w:comment` 审阅批注 + `inspect-template` 母版样式智能探测与映射 + `w:del`/`w:ins` 修订 + 视觉审计）/ XLSX / 出版级 PDF / LaTeX 5 模板真编译 / UI 浅深双模式真渲染审计 / `release.py --hygiene-only` 技能卫生硬门禁** 整合于同一套零 Tailwind OKLCH 审美内核之下。

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 静态 + 深浅双模式渲染审计** | `scripts/ui_audit.py` + `references/ui-aesthetic.md` | 完整保留 `yf-aesthetic v1.4.0` 16 条门禁；`--render` 同进程实测浅/深色 1440px/320px 重排、200% 缩放、合成背景 WCAG 对比度（`dark-mode-low-contrast`）、24×24 触控区、Tab 焦点与灰度图 |
| **海报 5 模板 / 2K 图 / 分层 PSD** | `scripts/poster_factory.py`、`poster.py`、`psd_export.py`、`image_to_psd.py` | 5 套零 Tailwind 响应式模板（活动/学术/发布/多平台社媒封面/招募，支持 `--platforms` 单次 Chromium 批量渲染与内联品牌/QR SVG）、离线改字 HTML、`--scale 2` 真 2K PNG/PSD、`--strict-aesthetic`、位图抠图与 16 位蒙版 |
| **品牌 / Logo / 几何 SVG / QR 码** | `scripts/brand_kit.py`、`qr_svg.py`、`image_gen.py` | BM25 检索、品牌简报、零 API 5 种 OKLCH 几何品牌 SVG、**纯标准库 ISO 矢量 QR Code SVG（Version 1–6、L/M、多块交错与深色对比度保护）**、离线 HTML 画廊与 Gemini API 直出 |
| **科研配图与矢量架构图** | `scripts/figure_chart.py` | 300/600 DPI PNG + 矢量 SVG/PDF：折线（误差棒/置信带/双 Y 轴）、柱状/**堆叠柱状（含 100% 归一化）**、箱线、小提琴、**散点线性回归+$R^2$**、**雷达与直角图混排**、热力图、显著性支架与矢量流程图 |
| **Markdown 单源多端 + DOCX** | `scripts/paper_ingest.py`、`docx_builder.py` | `init` 脚手架 + 单源 Markdown 同步编排三端；DOCX 原生 `<m:oMath>`、**`columns: 2` 双栏连续分节**、`cn-thesis` 多节页码、**`comment` 原生 `w:comment` 审阅批注**、**`inspect-template` 母版样式智能探测与映射**、`extract`、`w:del/w:ins` 修订与视觉审计 |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、**两级分组表头 `header_groups`**、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + **`.xlsx` 反向抽取（含公式回退）**导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏 HTML/CSS Paged Media → Playwright 印刷 PDF（离线公式 + 交叉引用锚点 + 脚注区 + `header_groups` + 代码块）、PyMuPDF 合并/拆分/逐页转图/空白页核查/`extract` 抽取/`stamp` 中文水印 + 灰度层次审计 |
| **LaTeX 5 模板与视觉闭环** | `scripts/latex_builder.py` | `cn-article` / `cn-thesis` / `ieee` / `acm` / `arxiv`；`listings` `yfcode` 代码块、`subfigures`、`\ref`/`\eqref`/`\footnote`、`header_groups`（`\multicolumn`+`\cmidrule`）、静态 Linter（含 `undefined-ref` 预警）、Tectonic/XeLaTeX 真编译 + `--visual-audit` |
| **环境自检与技能卫生门禁** | `scripts/setup_runtime.py`、`tools/release.py` | `--doctor --json` 零副作用环境自检；`release.py --hygiene-only` 技能卫生硬门禁（`SKILL.md <= 50` 行、每篇参考手册 `<= 90` 行、Token 估算、相对链接与脚本引用一致性）→ 全量测试 → 打包同步发布 |

## 测试与一键发布

```powershell
# 只读核查运行环境与能力就绪度
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\setup_runtime.py . --doctor --json

# 运行全量自动化与真编译/渲染验收套件
.yf-design-runtime\Scripts\python.exe -X utf8 tests\run_all.py

# 执行技能卫生与上下文预算硬门禁（SKILL.md <= 50 行、断链与缺失脚本检测）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --hygiene-only

# 一键验收、打包、同步本机多端并发布 GitHub Release
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 3.7.0 --sync --publish
```
