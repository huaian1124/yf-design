# yf-design v5.58.0

统一视觉设计与学术文档出版旗舰 Agent Skill —— 通过零重依赖公共底座 **`scripts/_common.py`**、**16 端零猜错运行时契约层 `scripts/_spec_schema.py`**、**全仓 AST 架构与冷启动守护 `scripts/_perf_audit.py`**、**全仓 OASIS SARIF 2.1.0 统一诊断契约 `scripts/_diagnostics.py`**、共享 OKLCH / **单种子动态主题（`--seed`）** / **Radix 12 阶语义色阶（`--radix12`）** / **Leonardo 对比度反解（`solve_oklch_contrast`）** / WCAG 2.1 / **APCA-W3 (`Lc`)** / **Brettel-Viénot 色觉缺陷（CVD）仿真** 内核 **`scripts/palette.py`** 与统一薄总入口 **`scripts/yf_design.py <子命令>`**（39 项子命令 + 16 端 `--schema`/`--example`/`--validate` + `showcase --full` 离线全景门户 + `doctor --audit-arch` 架构巡检 + 10 套高内聚模块化子包），将 UI 设计系统、商业海报/印前/样机/ONNX 抠图、品牌视觉与治理、学术出版、**开源 BioRender 级科学机理与信号通路矢量引擎（40+ MIT 图元）**及 44 类顶刊科研/18 类商业可视化全面整合于同一套零 Tailwind OKLCH 审美内核之下。

## v5.58.0 统一总入口 `yf_design.py`（39 项子命令 · W3C DTCG 2025.10 Format+Color+Resolver 三件套 · `CITATION.cff` v1.2.0 · 37-CLI 全舰队 `<500ms/<5MB` 物理极限 · 29 类永久压力测试）

```powershell
# 查看分组子命令目录（毫秒级启动，透明透传各脚本 -h/--help 与参数）
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py --help

# 契约自省：查看 16 端 JSON 规格 Schema、最小可运行样例与严格预检
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py --schema list
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py --example supplementary

# 一键全景交互门户（覆盖四大领域 16 项旗舰能力，0 CDN，双模式通过 ui-audit 零误差）
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py showcase .\demo-portal --full --json

# 只读环境与架构 AST/冷启动自检（自动注入 --doctor）
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\yf_design.py doctor --audit-arch --json
```

| 分组 | 子命令（`yf_design.py <cmd>`） | 对应底层脚本（仍可独立直调） |
| --- | --- | --- |
| **学术出版** | `paper` / `docx` / `pdf` / `latex` / `bib` / `paper-audit` / `paper-fix` / `conference-poster` / `graphical-abstract` | `paper_ingest.py` / `docx_builder.py` / `pdf_builder.py` / `latex_builder.py` / `gbt7714.py` / `thesis_audit.py` / `thesis_fixer.py` / `academic_poster.py` |
| **表格与图表** | `table` / `figure` / `stats` / `compose` / `editorial-chart` / `from-data` / `storyboard` / `pgfplots` / `arch-diagram` | `table_builder.py` / `figure_chart.py` / `stats_engine.py` / `figure_composer.py` / `viz_editorial.py` / `data_to_chart.py` / `viz_storyboard.py` / `figure_pgfplots.py` / `arch_diagram.py` |
| **海报与抠图** | `poster` / `factory` / `studio` / `cards` / `cutout` / `mockup` | `poster.py` / `poster_factory.py` / `poster_studio.py` / `social_cards.py` / `image_to_psd.py` / `mockup_engine.py` |
| **品牌与生图** | `brand` / `brand-guide` / `qr` / `image-gen` | `brand_kit.py` / `brand_guide.py` / `qr_svg.py` / `image_gen.py` |
| **审美与审阅** | `palette` / `extract-palette` / `audit-image` / `visual-diff` / `ui-audit` / `ui-kit` / `ui-fix` / `review` | `palette.py` / `extract_palette.py` / `aesthetic_audit.py` / `visual_diff.py` / `ui_audit.py` / `ui_kit.py` / `ui_refiner.py` / `review_board.py` |
| **工具与演练** | `bundle` / `doctor` / `showcase` | `project_bundle.py` / `setup_runtime.py` / 内置端到端全链路演练 |

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美与色阶内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、**Radix 12 阶双极性语义色阶（`--radix12`）**、**Leonardo 对比度反解（`solve_oklch_contrast`）**、WCAG 2.1 + APCA-W3 (`Lc`)、Brettel-Viénot CVD 仿真、参考图抽色与灰度分层审计 |
| **UI 设计系统 / 28 条门禁（R01–R28） / Tailwind v4+Shadcn Registry / `ui-fix` 全闭环** | `scripts/ui_kit.py`、`ui_refiner.py`、`ui_audit.py` + `_ui_kit/*`、`_ui_audit/*` | **28 条 UI 双层门禁**（R01–R20 + `--focus-audit` R21–R23 + R24–R25 标题/WAI-ARIA 1.2 + **v5.48.0 WCAG 2.2 `R26` 最小触控目标≥24px / `R27` 焦点外观≥2px&3:1 / `R28` CLS 尺寸与 `font-display` 审计** + `--sarif`）；**`ui-fix`/`fix-dir` 全面闭合 R01–R28 自动自愈**；**Tailwind CSS v4 `@theme inline` + OKLCH 与 Figma Variables REST JSON 双向无损编译** + **Shadcn Registry JSON + `@container` 容器查询组件导出（`ui_kit.py registry`）**；左移对比度修复 `audit-tokens`、令牌漂移 `token-drift`、React/Vue 3/Shadow DOM、6 状态矩阵、演练场、品牌简报站、文档站与邮件 |
| **商业海报 / 视觉显著性热图 / 瑞士网格 / PDF/X-4 专色烫金 / SVG 优化 / 3D 样机 / ONNX 抠图** | `scripts/_poster_audit.py`、`_saliency_audit.py`、`_swiss_grid.py`、`_svg_opt.py`、`poster.py`、`social_cards.py`、`poster_factory.py`、`poster_studio.py`、`academic_poster.py`、`mockup_engine.py`、`image_to_psd.py` | **v5.49.0 新增 CVPR 2007 Spectral Residual 视觉显著性热图（`aesthetic_audit.py --saliency`）、瑞士国际主义 12 栏/基线网格与对齐审计（`poster.py swiss-grid`）、PDF/X-4 `Spot-Foil-Gold`/`Spot-UV` 专色叠印与双联校样（`poster_factory.py spot-prepress`）及纯 Python SVGO 级零依赖 SVG 压缩（`_svg_opt.py`）**；共享 Playwright 几何防爆框 `--auto-fit`；VDP `vdp-merge` + 3mm 出血 + N-up + CMYK 分色/半调 + 印前体检 + 真分组 PSD；7 套 3D 曲面样机 + 4 套底纹 + 5 套刀版与条码；原生 ONNX 抠图（BiRefNet/ISNet/U2Netp）+ 光影融合 + 矢量化转 16 位蒙版 PSD；顶会 A0/A1 学术展板与 Graphical Abstract |
| **品牌治理 / 多品牌矩阵 / Lottie 动效 / DOM 绑定视觉回归 / 治理记分卡 / 交付签发证明** | `scripts/brand_kit.py`、`brand_guide.py`、`visual_diff.py`、`project_bundle.py`、`review_board.py`、`qr_svg.py` + `_brand_guide/*`、`_visual_diff/*`、`_project_bundle/*` | **v5.50.0 新增三层多品牌主题矩阵（`ui_kit.py multi-brand`：`[data-brand]` × 浅/深 + WCAG/APCA 矩阵）、纯 Python Lottie v5.7.4 品牌动效（`brand_guide.py lottie`：`reveal`/`pulse`/`orbit` + 减动效兜底）、Playwright 元素级 DOM 绑定视觉回归（`visual_diff.py dom-diff` + SARIF）与 5 维设计系统治理记分卡（`project_bundle.py ds-scorecard` 雷达看板 + SARIF）**；多媒介合规巡检 `compliance`、徽标 6 维压测 `stress-test`、像素/目录/多页 PDF 视觉回归、12 套结构化徽标 + 24 枚 SVG 图标工程 + EC-H QR + VI/物料/8 页 `.pptx`/触点墙/门户站/发行打包、审阅看板 v4 与 11 阶段 `project_bundle` 签发证明 |
| **商业 18 类 SVG 商图 / `.drawio`&2.5D 架构图 / 开源 BioRender 机理矢量引擎 / 简报 / PGFPlots** | `scripts/viz_editorial.py`、`arch_diagram.py`、`pathway_diagram.py`、`_bio_primitives.py`、`viz_storyboard.py`、`figure_pgfplots.py`、`data_to_chart.py` + `_viz_editorial/*` | FT / The Economist / McKinsey / Editorial 4 风格 × 18 类零 CDN 商业 SVG 图谱；可拖拽 `.drawio` 系统图 + `PlotNeuralNet` 2.5D 神经网络张量图；**开源 BioRender 级科学机理与信号通路引擎 `pathway_diagram.py` + 40+ MIT 纯矢量生物/医学/实验图元 `_bio_primitives.py`（磷脂双分子层/核膜分区、P/Ub 修饰徽章、激活/抑制 T-bar 箭头，四端导出 SVG/`.drawio`/PNG/PDF 并无缝嵌入 Graphical Abstract 与 `figure_composer` 组图）**；一页纸简报与 `PGFPlots` |
| **顶刊 44 类科研与临床组学配图 / SHAP 可解释性 / 空间组学 / `marsilea` 跨轨矩阵 / 7 大顶刊预检** | `scripts/_figure_audit.py`、`_zoom_inset.py`、`stats_engine.py`、`figure_chart.py`、`figure_advanced.py`、`figure_clinical_omics.py`、`figure_composer.py` + `_clinical_omics/*` | **44 类顶刊全科与临床组学配图**（新增 **临床 AI `shap_beeswarm` 蜂群图、`shap_waterfall` 单患者瀑布图、Visium/CosMx `spatial_tissue` 空间切片与 ROI 放大窗、`marsilea` 风格四向 `cross_layout` 矩阵**，以及多轨分块 `clustermap`、`pareto_frontier`、`scaling_law`、`superplot`、`estimation_plot`、`consort_flow` 及 `--source-data` `.xlsx` 直出）；**`stats_engine.py table1 --rct-mode/--smd`**；**CVPR `--zoom-grid`**；**7 大顶刊 `--journal-preflight`**、物理斥力避让与 `heal_cvd_palette` 色盲自愈 + `--sarif` |
| **学术三端互通 + 审稿预演雷达 + 公式审计 + 补充材料 SI + STAR Methods / Cover Letter + 投稿打包** | `scripts/paper_ingest.py`、`_math_consistency.py`、`_prereview_radar.py`、`_supplementary_builder.py`、`_submission_extras.py`、`_statcheck.py`、`_reporting_checklists.py`、`_credit_roles.py`、`_submission_pack.py`、`docx_builder.py`、`thesis_audit.py`、`thesis_fixer.py` | **v5.51.0 新增数学公式符号/缩写一致性审计（`thesis_audit.py math-check`）、5 维 Desk-Reject 风险与审稿预演雷达（`thesis_audit.py pre-review` + SARIF）、补充材料 SI `S1` 编号与主文交叉引用核对（`latex_builder.py supplementary`）及 7 大顶刊 Cover Letter + Cell STAR Methods Key Resources Table（`paper_ingest.py cover-letter`/`star-methods`）**；三端无损反向导入、零 Perl 修订比对、`statcheck`、4 大报告清单、CRediT 14 角色、9 大顶刊投稿打包、10 校预设、中文微排版、双盲脱敏与裸 LaTeX→OMML 自愈 |
| **XLSX 动态表格、三线表与顶会 Best Paper 实验主表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、两级分组表头 `header_groups`、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + `.xlsx` 反向抽取导出 LaTeX `booktabs`/MD/HTML；**NeurIPS/CVPR/ICLR/ACL Best Paper 实验主表引擎 `table_builder.py benchmark`（自动最优粗体、次优下划线、`Ours` 浅底高亮、`Δ` 相对基线增益与 `↑/↓` 五端同源直出）** |
| **出版级 PDF 7 维预检自愈与 Distill 网页论文** | `scripts/pdf_builder.py` + `_pdf_builder/*` | 单/双栏与学位论文 HTML/CSS Paged Media PDF（内置 MathML Core 矢量公式、自动写入出版元数据与 `heti` 中文避头尾 CSS）；**7 维出版质量预检与无损自愈（`audit-pub`/`fix-pub`：去空白页/元数据补全/异形页等比归一化/低 DPI 高清原位替换 + `--sarif`）**；Distill.pub 离线交互式网页论文 `web-paper`；PyMuPDF 合并/拆分/转图/中文水印与灰度审计 |
| **LaTeX 25 模板、Rebuttal 2.0、arXiv 洁净打包与 4 套原生英文文献引擎** | `scripts/latex_builder.py`、`_revision_diff.py`、`_intl_bib.py`、`gbt7714.py`、`thesis_presets.py` | **25 套离线真编译 LaTeX 模板**（含 10 校预设、ACL/CVPR/ICLR/IEEE/ACM/arXiv/Springer/Elsevier/NeurIPS、`nsfc-proposal`/`academic-cv`/`academic-beamer` 与 **Rebuttal 2.0**）；**零 Perl `latex_builder.py diff` 与 `arxiv-pack` 洁净打包（展平 `\input`、剥离隐私注释、裁剪冗余与 50 MB / `.bbl` 门禁直出 `.tar.gz`）**；4 套原生英文文献引擎 `_intl_bib.py` + GB/T 7714 核对去重；`lint/build --sarif` 与 Tectonic 真编译 |
| **环境自检与技能卫生门禁** | `scripts/setup_runtime.py`、`tools/release.py` | `--doctor --json` 零副作用环境自检；`release.py --hygiene-only` 技能卫生硬门禁（`SKILL.md <= 50` 行、`description <= 1024` 字符、全部手册 `<= 90` 行、`SKILL.md`/`_common.py`/`README.md` 三处版本一致、0 断链、0 缺失脚本）→ 全量回归（**`892 / 892 PASS`，0 skipped**）→ 打包同步发布 |

## 测试与一键发布

```powershell
# 只读核查运行环境与能力就绪度
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\setup_runtime.py . --doctor --json

# 运行全量自动化与真编译/渲染验收套件（当前 892 / 892 PASS，0 skipped）
.yf-design-runtime\Scripts\python.exe -X utf8 tests\run_all.py

# 执行技能卫生与上下文预算硬门禁（SKILL.md <= 50 行、版本一致性、断链与缺失脚本检测）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --hygiene-only

# 一键验收、打包、同步本机多端并发布 GitHub Release（默认自动清理旧验证目录与旧 GitHub Releases，仅留最近 2 版，始终保留全部 Git Tags）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 5.51.0 --sync --publish

# 单独执行旧版清理（加 --dry-run 可先预览，--keep-releases N 自定义保留版数）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --prune-only --prune-remote --keep-releases 2
```
