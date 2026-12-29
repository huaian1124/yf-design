# yf-design v5.28.0

统一视觉设计与学术文档出版旗舰 Agent Skill —— 通过零重依赖公共底座 **`scripts/_common.py`** + 共享 OKLCH / **单种子动态主题（`--seed`）** / WCAG 2.1 / **APCA-W3 (`Lc`)** / **Brettel-Viénot 色觉缺陷（CVD）仿真** 双模式令牌内核 **`scripts/palette.py`** + 统一薄总入口 **`scripts/yf_design.py <子命令>`**（39 项子命令 + **存量 AI 味网页/多文件项目目录一键无损改版引擎 `ui-fix`/`fix-dir` + Style Dictionary 级多端令牌（含 Utopia `clamp()` 流体排印与间距令牌）、React/TSX + Vue 3 SFC + 零框架原生 Shadow DOM Web Components 无障碍组件库、内置实时色觉仿真切换器的离线交互式 Design System 文档站 `docs`、MJML 级跨客户端安全响应式邮件引擎 `email`、20 条 Axe-core 级 UI 无障碍门禁与 Project Wallace 级 CSS 设计系统健康度审计 `ui-audit --css-health`** + **FT/Economist/McKinsey/Editorial 18 类零 CDN 商业 SVG 图谱 `editorial-chart` + 可二次拖拽编辑 `.drawio` 与 2.5D 神经网络架构图 `arch-diagram` + 一页纸高管多图数据简报 `storyboard` + 原生 LaTeX `PGFPlots` 真编译纯矢量出图 `pgfplots` + 科研 25 类顶刊配图（含 PRISMA 2020 系统综述流程图、DerSimonian-Laird Meta 分析森林图与 UpSet 交集图）+ 国际顶刊 LaTeX 14 模板（含 Springer Nature/Elsevier/NeurIPS）、文内引用↔参考文献双向交叉核对 `cross-check` 与 Distill.pub 级离线交互式学术网页论文 `web-paper` + 原始 CSV/Excel 智能一键成图与存量 Word/Excel `<c:chart>` 丑图高清替换 `from-data`** + **PyMatting 前景去色溢与物理阴影实景合成、内容感知智能裁切 `smart_crop` 与 5 预设商业调色 `grade_studio_photo`（`cutout`） + 5 套零 Blender 3D 透视棚拍样机/1:1 毫米包装刀版图/纯标准库 EAN-13 & Code 128B 条形码（`mockup`） + 真 Photoshop `lsct` 图层组 PSD / 3mm 印刷出血裁切 / CMYK 总墨量 TAC 印前体检（`--check-tac`）+ 商品实拍直出（`product-flow`）与 6 渠道商业传播一键套件（`campaign`）** + **12 套结构化品牌徽标（含 8 套黄金比例徽标）/全端图标包 `icon-pack`/ISO EC-Q/H 中心嵌标矢量 QR 码/商务 VI 物料包 `collateral`/8 页原生可编辑 16:9 品牌与数据提案 `.pptx`（`deck`）/离线一站式企业品牌门户站（`portal`）** + **抗锯齿 CIE Lab ΔE76 + SSIM 感知像素比对与目录级黄金基线视觉回归测试套件 `visual-diff suite`** + 声明式 **`yf-project.json/yaml` 11 阶段全栈交付编排器与企业级交付前门禁 `bundle`/`preflight`（支持 `--baseline-dir`）** + **三视图交互审阅看板 v3 `review`（滑块/差异热力图/并排）** + 16 项全景环境自检 **`doctor`** + 一键全链路旗舰演练 **`showcase`**），将四大模块全面整合于同一套零 Tailwind OKLCH 审美内核之下。

## v5.28.0 统一总入口 `yf_design.py`（39 项子命令）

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
| **表格与图表** | `table` / `figure` / `stats` / `compose` / `editorial-chart` / `from-data` / `storyboard` / `pgfplots` / `arch-diagram` | `table_builder.py` / `figure_chart.py` / `stats_engine.py` / `figure_composer.py` / `viz_editorial.py` / `data_to_chart.py` / `viz_storyboard.py` / `figure_pgfplots.py` / `arch_diagram.py` |
| **海报与抠图** | `poster` / `factory` / `studio` / `cards` / `cutout` / `mockup` | `poster.py` / `poster_factory.py` / `poster_studio.py` / `social_cards.py` / `image_to_psd.py` / `mockup_engine.py` |
| **品牌与生图** | `brand` / `brand-guide` / `qr` / `image-gen` | `brand_kit.py` / `brand_guide.py` / `qr_svg.py` / `image_gen.py` |
| **审美与审阅** | `palette` / `extract-palette` / `audit-image` / `visual-diff` / `ui-audit` / `ui-kit` / `ui-fix` / `review` | `palette.py` / `extract_palette.py` / `aesthetic_audit.py` / `visual_diff.py` / `ui_audit.py` / `ui_kit.py` / `ui_refiner.py` / `review_board.py` |
| **工具与演练** | `bundle` / `doctor` / `showcase` | `project_bundle.py` / `setup_runtime.py` / 内置端到端全链路演练 |

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 设计系统 / 令牌漂移治理 / Storybook-lite 演练场 / WCAG 2.2 焦点门禁** | `scripts/palette.py`、`ui_kit.py`、`ui_refiner.py`、`ui_audit.py` + `references/ui-aesthetic.md` | **跨目录设计令牌漂移与 W3C DTCG 破坏性变更审计（`ui_audit.py token-drift`：覆盖率核算、排除 `:root` 定义、CIE Lab ΔE 最近合法令牌替换建议、Tailwind 泄漏拦截与双模式 HTML 报告）**；**Storybook-lite 离线交互式组件演练场（`ui_kit.py playground`：6 核心组件 × Props 调节 × 320/768/1280 视口 × 浅/深/高对比/RTL × 实时 React/Vue/HTML 源码与 WCAG/APCA 对比度仪表盘，自带 R01–R23 0E/0W）**；真浏览器 WCAG 2.2 键盘焦点与强制高对比度审计（`--focus-audit` R21–R23）；Style Dictionary 级六端令牌编译器（`compile-tokens`）；Radix/shadcn 级企业 6 状态交互矩阵（`states`）；单种子色 OKLCH 动态主题（`--seed`）+ Utopia 流体令牌 + 离线文档站（CVD 实时仿真）+ MJML 安全邮件（`email`）+ CSS 健康度审计 + `ui-fix`/`fix-dir` 批改 |
| **商业平面 / VDP 批量印前 / Lab 光影融合 / 无缝底纹 / 7 套曲面 3D 样机 / 半调与 PDF 体检** | `scripts/mockup_engine.py`、`poster_factory.py`、`social_cards.py`、`poster_studio.py`、`academic_poster.py`、`poster.py`、`psd_export.py`、`image_to_psd.py` | **CSV/JSON 数据合并批量印前引擎（`poster_factory.py vdp-merge`：会议工牌/A4 防伪证书/SKU Code 128B 吊牌/A5 贵宾邀请函，自动嵌入唯一 QR/条码并输出 A4 N-up 带裁切十字线打印大版）**；**Reinhard 2001 CIE Lab 色彩迁移与边缘环境光包裹实景融合（`image_to_psd.py harmonize`：定量降色温差 + 左右对比图 + 多图层 PSD）**；**4 套数学周期无缝平铺矢量品牌底纹（`mockup_engine.py pattern`：`guilloche`/`bauhaus-tile`/`terrazzo-organic`/`celadon-wave`）**；7 套零 Blender 3D 棚拍样机（含 `bottle-cylinder` / `apparel-hoodie`）；CMYK 玫瑰斑半调与 Risograph 孔版（`halftone`）；PyMuPDF 6 项工业印刷 PDF 体检（`preflight-pdf`）；零 `rembg` 重依赖原生 `onnxruntime` 深度抠图（BiRefNet/ISNet/U2Netp）+ PyMatting 去色溢 + 分层矢量化（`vectorize`）；5 套 1:1 毫米 FEFCO 刀版与纯标准库条码；N-up 拼版 + 2×2 四色分版；5 模板工厂 + 6 渠道套件（`campaign`）+ 顶会 A0/A1 学术展板与 Graphical Abstract |
| **品牌合规巡检 / 6 维压力测试 / 智能视觉回归遮罩与指纹 / SVG 图标工程 / 企业品牌门户** | `scripts/brand_kit.py`、`brand_guide.py`、`visual_diff.py`、`project_bundle.py`、`review_board.py`、`qr_svg.py`、`image_gen.py` | **多媒介企业品牌合规巡检（`brand_guide.py compliance`：HTML/CSS/SVG/PNG/PDF/DOCX 扫描 Tailwind/野色 ΔE 偏离、字体安全、分辨率与占位符 → 0–100 评分卡与双模式报告）**；**品牌徽标 6 维极限可读性压力测试卡（`brand_guide.py stress-test`：16px 极小缩印/1-bit 二值传真/多底色反白/3 类 CVD 色盲/灰度打印/远距模糊 → `2400×1350` 展板 + Figma/Penpot Tokens Studio 交换包）**；**Argos 级视觉回归动态忽略区域遮罩（`--ignore-regions` / `--ignore-file`，热力图显式标蓝色斜线 `IGNORED` 框防盲区）与连通域变更指纹精准静默（`--ignore-fingerprints`）**；SVG 图标工程化编译器 `icon-pipeline`；品牌 6 大商业触点展示墙 `touchpoints`；跨版本历史趋势治理 `visual-diff history` + 原子基线审批 `approve`；12 套结构化徽标 + EC-Q/H 嵌标 QR + 动态微标 `motion` + 离线企业品牌门户站 `portal` + VI 规范书 + `collateral` + 8 页 `.pptx` + 一键发行打包 `package` + `suite`/`pdf-diff` + 图钉批注审阅看板 v4 + 11 阶段门禁 `preflight` |
| **商业 18 类 SVG 商图 / `.drawio`&2.5D 架构图 / 简报 / PGFPlots / 换图** | `scripts/viz_editorial.py`、`arch_diagram.py`、`viz_storyboard.py`、`figure_pgfplots.py`、`data_to_chart.py` | **FT / The Economist / McKinsey / Editorial 4 风格 × 18 类零 CDN 商业 SVG 图谱**（新增 `sparkline_table` 富视觉评分卡表、中国 34 省/全球 `hex_tile_map` 等面积六边形地图、Squarified `treemap`、核密度 `ridgeline` 山脊图）；**可二次拖拽编辑 `.drawio` 系统图 + `PlotNeuralNet` 2.5D 神经网络张量图（含 Tectonic TikZ 真编译）**；**A4 / 16:9 一页纸简报**；**纯矢量 LaTeX `PGFPlots`**；**原始 `.csv`/`.xlsx` 一键成图 & Word/Excel 丑图无损替换** |
| **科研统计检验、临床基线 Table 1、顶刊 33 类配图与复合组图器** | `scripts/stats_engine.py`、`figure_chart.py`、`figure_advanced.py`、`figure_clinical_omics.py`、`diagram_layout.py`、`figure_composer.py` | **顶刊全科配图扩至 33 类（17 类高阶临床组学新增癌症基因组瀑布图 `oncoprint`、GSEA 双层富集曲线+Barcode `gsea_enrichment`、升级版自动统计显著性桥接云雨图 `raincloud`，以及单细胞 `dotplot_sc` / 限制性立方样条 `rcs_spline` / 临床列线图 `nomogram`，全单 `ax` 兼容组图器）**；临床基线 Table 1（`stats_engine.py table1` 四端三线表直出）；Circos 弦图/GWAS 曼哈顿+QQ/DCA 校准双联/PRISMA 2020/Meta 森林图/UpSet/生存曲线/聚类热图/桑基图；11 套顶刊栏宽复合组图器 |
| **国内 6 校学位论文 + GB/T 7714 + 形式审查、双盲脱敏与自动修复** | `scripts/paper_ingest.py`、`docx_builder.py`、`gbt7714.py`、`thesis_presets.py`、`thesis_audit.py`、`thesis_fixer.py` | GB/T 7714-2015 双体制 + 7 套学位论文预设 + 长表跨页两级重复表头；DOCX/PDF 12 条形式审查门禁；**双盲投稿防泄密审计与无损脱敏（`thesis_audit.py blind-audit` / `anonymize`：扫描与清空 DOCX/PDF/TEX 元数据、致谢、基金号、邮箱、GitHub 与自定义敏感词）**；存量 `.docx` 一键无损修复与对比报告 HTML |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、两级分组表头 `header_groups`、OKLCH 条件格式、数据验证、原生图表、LibreOffice 渲染核查 + `.xlsx` 反向抽取导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF 与 Distill 交互式网页论文** | `scripts/pdf_builder.py` | 单/双栏与学位论文 HTML/CSS Paged Media → Playwright 印刷 PDF（GB/T 7714 双体制 + 按章编号 + 离线公式 + 学术框 + 代码块）、**Distill.pub 级零 CDN 双模式交互式学术网页论文（`web-paper`：三栏目录/正文/Margin Sidenotes 边注 + 引用悬浮卡 + 图表灯箱 + 一键 BibTeX 复制）**、PyMuPDF 合并/拆分/逐页转图/中文水印 + 灰度审计 |
| **LaTeX 18 模板（含答辩 `academic-beamer` / `rebuttal` / 国自然 / 简历）与文献互转去重** | `scripts/latex_builder.py`、`gbt7714.py`、`thesis_presets.py` | `cn-article` / `cn-thesis` / 6 校预设 / `ieee` / `acm` / `arxiv` / `springer-nature` / `elsevier` / `neurips` / `nsfc-proposal` / `academic-cv` / `rebuttal` / **`academic-beamer`（Metropolis 风格 16:9 宽屏学术答辩/顶会幻灯片，离线 Tectonic 真编译且同步兼容 `pdf_builder.py`）**；**`gbt7714.py convert / dedupe`（BibTeX ↔ RIS ↔ CSL-JSON 互转与两级智能去重）** + `cross-check` 双向核对；离线 Tectonic 真编译 + `--visual-audit` |
| **环境自检与技能卫生门禁** | `scripts/setup_runtime.py`、`tools/release.py` | `--doctor --json` 零副作用环境自检；`release.py --hygiene-only` 技能卫生硬门禁（`SKILL.md <= 50` 行、每篇参考手册 `<= 90` 行、Token 估算、相对链接与脚本引用一致性）→ 全量测试 → 打包同步发布 |

## 测试与一键发布

```powershell
# 只读核查运行环境与能力就绪度
.yf-design-runtime\Scripts\python.exe -X utf8 yf-design\scripts\setup_runtime.py . --doctor --json

# 运行全量自动化与真编译/渲染验收套件
.yf-design-runtime\Scripts\python.exe -X utf8 tests\run_all.py

# 执行技能卫生与上下文预算硬门禁（SKILL.md <= 50 行、断链与缺失脚本检测）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --hygiene-only

# 一键验收、打包、同步本机多端并发布 GitHub Release（默认自动清理旧验证目录与旧 GitHub Releases，仅留最近 2 版，始终保留全部 Git Tags）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 5.28.0 --sync --publish

# 单独执行旧版清理（加 --dry-run 可先预览，--keep-releases N 自定义保留版数）
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --prune-only --prune-remote --keep-releases 2
```
