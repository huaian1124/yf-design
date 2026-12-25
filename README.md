# yf-design v4.0.0

统一视觉设计与学术文档出版 Agent Skill —— 通过零重依赖统一总入口 **`scripts/yf_design.py <子命令>`**（含一键全链路演练 **`showcase`**），将 **`yf-image v2.1.0`**、**`yf-aesthetic v1.4.0`**、**海报 5 模板与多平台社媒封面工厂（`poster_factory.py`）**、品牌设计体系（Logo / 零 API 几何 SVG / **纯标准库 ISO/IEC 18004 Version 1–10 矢量 QR 码** / **单文件离线双模式交付审阅看板 `review_board.py`** / CIP / Banner）与完整 **存量 Word/PDF 反向导入翻新 / Markdown 单源多端编译（有序列表 + `:::theorem`/`:::algorithm`/`:::note` 学术框 + 表底 `note` 注脚）/ DOCX（原生 OMML 公式 + `columns: 2` 双栏连续分节 + `cn-thesis` 多节页码 + 跨 Run 原生 `w:comment` 批注与 `w:del`/`w:ins` 修订 + `inspect-template` 母版样式映射 + 视觉审计）/ XLSX / 出版级 PDF / LaTeX 5 模板真编译 / UI 浅深双模式真渲染审计 / `release.py --hygiene-only` 技能卫生硬门禁** 整合于同一套零 Tailwind OKLCH 审美内核之下。

## v4.0.0 统一总入口 `yf_design.py`

```powershell
# 查看分组子命令目录（毫秒级启动，透明透传各脚本 -h/--help 与参数）
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py --help

# 一键全链路演练：产出 DOCX + PDF + LaTeX + XLSX + 科研图 + 品牌/QR SVG + 海报 PNG + review.html
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py showcase .\demo-out --json

# 只读环境自检（自动注入 --doctor）
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py doctor --json
```

| 分组 | 子命令（`yf_design.py <cmd>`） | 对应底层脚本（仍可独立直调） |
| --- | --- | --- |
| **学术出版** | `paper` / `docx` / `pdf` / `latex` | `paper_ingest.py` / `docx_builder.py` / `pdf_builder.py` / `latex_builder.py` |
| **表格与图表** | `table` / `figure` | `table_builder.py` / `figure_chart.py` |
| **海报与抠图** | `poster` / `factory` / `cutout` | `poster.py` / `poster_factory.py` / `image_to_psd.py` |
| **品牌与生图** | `brand` / `qr` / `image-gen` | `brand_kit.py` / `qr_svg.py` / `image_gen.py` |
| **审美与审阅** | `palette` / `extract-palette` / `audit-image` / `ui-audit` / `review` | `palette.py` / `extract_palette.py` / `aesthetic_audit.py` / `ui_audit.py` / `review_board.py` |
| **工具与演练** | `doctor` / `showcase` | `setup_runtime.py` / 内置端到端全链路演练 |

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 静态 + 深浅双模式渲染审计** | `scripts/ui_audit.py` + `references/ui-aesthetic.md` | 完整保留 `yf-aesthetic v1.4.0` 16 条门禁；`--render` 同进程实测浅/深色 1440px/320px 重排、200% 缩放、合成背景 WCAG 对比度（`dark-mode-low-contrast`）、24×24 触控区、Tab 焦点与灰度图 |
| **海报 5 模板 / 2K 图 / 分层 PSD** | `scripts/poster_factory.py`、`poster.py`、`psd_export.py`、`image_to_psd.py` | 5 套零 Tailwind 响应式模板（活动/学术/发布/多平台社媒封面/招募，支持 `--platforms` 单次 Chromium 批量渲染与内联品牌/QR SVG）、离线改字 HTML、`--scale 2` 真 2K PNG/PSD、`--strict-aesthetic`、位图抠图与 16 位蒙版 |
| **品牌 / 几何 SVG / QR V1–V10 / 审阅看板** | `scripts/brand_kit.py`、`qr_svg.py`、`review_board.py`、`image_gen.py` | BM25 检索、零 API 5 种 OKLCH 几何品牌 SVG、**纯标准库 ISO 矢量 QR Code SVG（Version 1–10、L/M 最高 271B、混合块交错与 18-bit BCH）**、**单文件离线双模式交互审阅看板（分类筛选/灰度预览/灯箱/JSON 审计徽章）** |
| **科研配图与矢量架构图** | `scripts/figure_chart.py` | 300/600 DPI PNG + 矢量 SVG/PDF：折线（误差棒/置信带/双 Y 轴）、柱状/**堆叠柱状（含 100% 归一化）**、箱线、小提琴、**散点线性回归+$R^2$**、**雷达与直角图混排**、热力图、显著性支架与矢量流程图 |
| **反向导入 + Markdown 单源 + DOCX** | `scripts/paper_ingest.py`、`docx_builder.py` | `init` 脚手架 + **`import-docx`/`import-pdf` 存量文档反向导入翻新** + 单源三端对齐（有序列表/`:::theorem`/`:::algorithm`/`:::note`/表底 `note`）；DOCX 原生 `<m:oMath>`、`columns: 2` 双栏、`cn-thesis` 多节页码、**跨 Run `w:comment` 批注与 `w:del/w:ins` 修订**、`inspect-template` 母版映射与视觉审计 |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、**两级分组表头 `header_groups`**、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + **`.xlsx` 反向抽取（含公式回退）**导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏 HTML/CSS Paged Media → Playwright 印刷 PDF（离线公式 + 交叉引用锚点 + 脚注区 + 学术框/有序列表 + `header_groups`/表底 `note` + 代码块）、PyMuPDF 合并/拆分/逐页转图/空白页核查/`extract`/`stamp` 中文水印 + 灰度层次审计 |
| **LaTeX 5 模板与视觉闭环** | `scripts/latex_builder.py` | `cn-article` / `cn-thesis` / `ieee` / `acm` / `arxiv`；`listings` `yfcode` 代码块、**有序列表/定理算法框/表底 `note`**、`subfigures`、`\ref`/`\eqref`/`\footnote`、`header_groups`、静态 Linter、Tectonic/XeLaTeX 真编译 + `--visual-audit` |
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
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 4.0.0 --sync --publish
```
