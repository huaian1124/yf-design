# yf-design v5.6.0

统一视觉设计与学术文档出版旗舰 Agent Skill —— 通过零重依赖公共底座 **`scripts/_common.py`** + 共享 OKLCH/WCAG 双模式令牌内核 **`scripts/palette.py`** + 统一薄总入口 **`scripts/yf_design.py <子命令>`**（36 项子命令 + **存量 AI 味网页一键无损改版引擎 `ui-fix` + W3C DTCG/CSS/Tailwind v4 设计令牌、React/TSX 无障碍组件库、4 套反 AI 味 UI 骨架与网页改版对比看板 `ui-kit`** + **FT/Economist/McKinsey/Editorial 14 类零 CDN 商业 SVG 图谱 `editorial-chart` + 一页纸高管多图数据简报 `storyboard` + 原生 LaTeX `PGFPlots` 真编译纯矢量出图 `pgfplots` + 原始 CSV/Excel 智能一键成图与存量 Word/Excel `<c:chart>` 丑图高清替换 `from-data`** + **PyMatting 前景去色溢与物理阴影实景合成 `cutout` + 真 Photoshop `lsct` 图层组 PSD / 3mm 印刷出血裁切 + 商品实拍一键直出海报与商图直嵌社媒卡 `factory`/`cards`** + 声明式 **`yf-project.json/yaml` 一键全栈交付编排器 `bundle`** + 16 项全景环境自检 **`doctor`** + 一键全链路旗舰演练 **`showcase`**），将 **`yf-image v2.1.0`（升级至去色溢物理阴影合成、真分组 PSD、3mm 印刷出血与商品实拍直出闭环）**、**`yf-aesthetic v1.4.0`（升级至生产级 UI 设计系统、React 组件库与存量自动改版闭环）**、**海报 5 模板工厂 + 参考图一键套色 + 离线可视化调参闭环（`poster_factory.py` / `poster_studio.py`）**、**顶会 A0/A1 学术会议展板与 Elsevier/Cell/Nature/ACS 精准尺寸 Graphical Abstract 出版引擎（`academic_poster.py`）**、**零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 视觉识别规范书（`brand_kit.py` / `brand_guide.py` / `qr_svg.py` / `review_board.py` / `project_bundle.py`）**与完整 **国内 6 所高校学位论文模板（国标 / 清华 / 北大 / 浙大 / 复旦 / 上海交大 / 中科大）+ GB/T 7714-2015 双体制参考文献引擎（`gbt7714.py` / `thesis_presets.py`）+ DOCX/PDF 论文形式审查与存量 Word 一键无损自动修复闭环（`thesis_audit.py` / `thesis_fixer.py`）/ PyMuPDF 真罗马与正文页码重印 / 长表跨页续表头加固 / 存量 Word & PDF 反向导入翻新 / DOCX / XLSX / 出版级 PDF / LaTeX 11 模板离线 Tectonic 真编译 / 科研统计检验与顶刊 22 类全科科研配图（含生存曲线 KM+Risk Table、层次聚类热图 Clustermap、PCA 95% 置信椭圆、Bland-Altman 与多阶桑基流向图）+ Sugiyama 自动分层防碰撞架构图 + 期刊复合图统计附表联动（`stats_engine.py` / `figure_chart.py` / `figure_advanced.py` / `figure_clinical_omics.py` / `diagram_layout.py` / `figure_composer.py`）/ UI 浅深双模式真渲染审计与无重叠双层灰度对比拼图 / `release.py --hygiene-only` 版本一致性与技能卫生硬门禁** 整合于同一套零 Tailwind OKLCH 审美内核之下。

## v5.6.0 统一总入口 `yf_design.py`（36 项子命令）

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
| **学术出版** | `paper` / `docx` / `pdf` / `latex` / `bib` / `paper-audit` / `paper-fix` / `conference-poster` / `graphical-abstract` | `paper_ingest.py` / `docx_builder.py` / `pdf_builder.py` / `latex_builder.py` / `gbt7714.py` / `thesis_audit.py` / `thesis_fixer.py` / `academic_poster.py` |
| **表格与图表** | `table` / `figure` / `stats` / `compose` / `editorial-chart` / `from-data` / `storyboard` / `pgfplots` | `table_builder.py` / `figure_chart.py` / `stats_engine.py` / `figure_composer.py` / `viz_editorial.py` / `data_to_chart.py` / `viz_storyboard.py` / `figure_pgfplots.py` |
| **海报与抠图** | `poster` / `factory` / `studio` / `cards` / `cutout` | `poster.py` / `poster_factory.py` / `poster_studio.py` / `social_cards.py` / `image_to_psd.py` |
| **品牌与生图** | `brand` / `brand-guide` / `qr` / `image-gen` | `brand_kit.py` / `brand_guide.py` / `qr_svg.py` / `image_gen.py` |
| **审美与审阅** | `palette` / `extract-palette` / `audit-image` / `ui-audit` / `ui-kit` / `ui-fix` / `review` | `palette.py` / `extract_palette.py` / `aesthetic_audit.py` / `ui_audit.py` / `ui_kit.py` / `ui_refiner.py` / `review_board.py` |
| **工具与演练** | `bundle` / `doctor` / `showcase` | `project_bundle.py` / `setup_runtime.py` / 内置端到端全链路演练 |

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 设计系统 / React 组件库 / 存量自动改版 & 16 条门禁** | `scripts/ui_kit.py`、`ui_refiner.py`、`ui_audit.py` + `references/ui-aesthetic.md` | W3C DTCG/CSS/Tailwind v4 令牌、**8 个 WAI-ARIA APG 无障碍 React/TSX 组件库 + 离线预览页**、4 套反 AI 味 UI 骨架；**`ui-fix` 存量 AI 味网页无损自动改版（OKLCH 令牌替换/320px 表格防塌缩/双模式对比度修复 + `ui_compare.html` 前后对比）**；16 条静态 + 深浅双模式真渲染审计 |
| **商业平面 / 商品直出 / 3mm 印前出血 / 分组 PSD & 学术展板** | `scripts/poster_factory.py`、`social_cards.py`、`poster_studio.py`、`academic_poster.py`、`poster.py`、`psd_export.py`、`image_to_psd.py` | 5 模板工厂 + **商品实拍一键直出闭环（`product-flow`）** + **社媒多页卡片与海报直嵌 14 类矢量商图**；**真 Photoshop `lsct` 分组文件夹 PSD** + **3mm 印刷出血/裁切线/套准标/色标条**；**离线 GrabCut + PyMatting 多尺度去色溢 + 物理双层阴影实景合成**；顶会 A0/A1 学术展板与 300 DPI Graphical Abstract |
| **品牌五变体 Logo / VI 规范书 / QR V1–V10 / 审阅看板** | `scripts/brand_kit.py`、`brand_guide.py`、`qr_svg.py`、`review_board.py`、`image_gen.py` | BM25 检索；**零 API 六份矢量 Logo 套件（横/竖/纯标/深浅反白/`x` 安全网格）+ 透明 RGBA PNG/Favicon/`1200×630` OG 卡片 + 出版级品牌 VI 手册（A4 分页 PDF + 过 `ui_audit` 零缺陷双模式 HTML + HEX/RGB/OKLCH/CMYK/WCAG 矩阵 + 4 误用禁区 + 6 商业样机）**；ISO V1–V10 矢量 QR；单文件离线审阅看板 |
| **商业 14 类 SVG 商图 / 一页纸简报 / PGFPlots / Word & Excel 换图** | `scripts/viz_editorial.py`、`viz_storyboard.py`、`figure_pgfplots.py`、`data_to_chart.py` | **FT / The Economist / McKinsey / Editorial 4 风格 × 14 类零 CDN 商业 SVG 图谱**（含分面小多图、梅科图、预测置信扇形、子弹图、留存三角热力图、100% 堆叠图）；**A4 / 16:9 一页纸高管多图简报（`storyboard`）**；**本地 Tectonic 真编译纯矢量 LaTeX `PGFPlots` 科研出图**；**原始 `.csv`/`.xlsx` 双引擎一键成图 & 存量 Word/Excel `<c:chart>` 丑图无损替换** |
| **科研统计检验、顶刊 22 类配图与复合组图器** | `scripts/stats_engine.py`、`figure_chart.py`、`figure_advanced.py`、`figure_clinical_omics.py`、`diagram_layout.py`、`figure_composer.py` | Welch/t/ANOVA/Kruskal/Paired + ROC/PR Bootstrap + 混淆矩阵 + **Kaplan-Meier/Log-Rank + Bland-Altman + PCA 置信椭圆**；**22 类全科顶刊图（含生存曲线+风险人数表、层次聚类热图、PCA 双标图、Bland-Altman、桑基流向图）**与 Sugiyama 分层架构图；11 套顶刊栏宽复合组图器与 Markdown/LaTeX 统计附表联动 |
| **国内 6 校学位论文 + GB/T 7714 + 形式审查与自动修复** | `scripts/paper_ingest.py`、`docx_builder.py`、`gbt7714.py`、`thesis_presets.py`、`thesis_audit.py`、`thesis_fixer.py` | GB/T 7714-2015 双体制 + 7 套学位论文预设（国标/清华/北大/浙大/复旦/上交/中科大）+ 长表跨页两级重复表头；DOCX/PDF 12 条形式审查门禁；**存量 `.docx` 一键无损修复（页边距/东亚双字体/跨页表头/标题防孤行/双写清理 + 原位 Word 审阅批注）与双模式前后对比审计报告 HTML** |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、两级分组表头 `header_groups`、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + `.xlsx` 反向抽取导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏与学位论文 HTML/CSS Paged Media → Playwright 印刷 PDF（GB/T 7714 双体制 + 按章编号 + 离线公式 + 学术框 + 代码块）、PyMuPDF 合并/拆分/逐页转图/中文水印 + 灰度审计 |
| **LaTeX 11 模板与离线编译闭环** | `scripts/latex_builder.py`、`gbt7714.py`、`thesis_presets.py` | `cn-article` / `cn-thesis` / **清华/北大/浙大/复旦/上交/中科大 6 校预设** / `ieee` / `acm` / `arxiv`；离线 Tectonic 零缺失宏包 `\numberwithin` 按章编号 + GB/T 7714 `thebibliography` + XeLaTeX 多遍编译 + `--visual-audit` |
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
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 5.6.0 --sync --publish
```
