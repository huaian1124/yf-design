# 品牌视觉、一站式品牌门户、EC-Q/H 嵌标二维码、目录级视觉回归与企业交付门禁（v5.15.0）

融合原 `design` 的 Logo（55+ 风格）/ CIP（50+ 交付物）/ SVG Icon（15+ 风格）/ Banner 知识库与 `yf-design` 的零 Tailwind OKLCH 色彩引擎。

## 工作流

1. **品牌检索、12 套结构化徽标与全端图标包（`scripts/brand_kit.py`）**：
   - 先用 `brief`/`search` 匹配行业风格与 OKLCH 十阶品牌色板；`generate-svg` 支持 12 套矢量徽标（含 8 套工作室级结构化徽标 `golden-spiral`/`interlock-knot`/`bauhaus-grid`/`architect-arch`/`prism-fold`/`seal-stamp`/`orbital-ring`/`hexagon` 及 4 套基础几何标），共享 `render_mark_primitives` 原语保证全彩与深/浅单色版一致。
   - `icon-pack` 一键产出 `icon.svg`、真多尺寸 Windows `favicon.ico`（16–256px）、`apple-touch-icon.png`（180×180 不透明）、PWA `icon-192.png` / `icon-512.png` / `icon-512-maskable.png`（≥20% 安全区）与 `manifest.webmanifest`。
2. **五变体 Logo 套件、出版级 VI 规范书与商务 VI 物料包（`scripts/brand_guide.py` / `yf_design.py brand-guide`）**：
   - `suite` 零外网基于 OKLCH 对比度锁死生成 **6 份可编辑矢量 SVG**（横版主标、竖版堆叠、1:1 纯图标、单色深墨版、纯白反白版、`x` 安全边距网格规范图）、`tokens.css` 与无损透明 RGBA PNG（`@2x` 横/竖标、`512×512` Icon、`64×64` Favicon、`1200×630` OG 卡片）。
   - `guidelines` 产出**离线双模式交互 VI 规范书 HTML**（过 `ui_audit --render` 0E/0W）与 **A4 分页打印 PDF**（含 HEX/RGB/OKLCH/CMYK 四色色卡、WCAG 对比度矩阵、4 误用禁区与 6 大商业样机）。
   - `collateral` 单命令产出全套商用 VI 交付物：**90×54mm 双面印刷名片**（300 DPI 正反 PNG + 3mm 出血/裁切线/套准标/OKLCH 色标条 2 页印刷 PDF）、**A4 企业信纸**（可编辑 `.docx` 与精准单页 `.pdf` 100% 版式同构：页眉表底强调线、无重复右栏品牌名、双端对齐页脚）、**零 CDN 双模式邮件签名**（`email_signature.html`，过 `ui_audit` 0E/0W）、**1280×640 GitHub/社媒头图**及可选全端图标包。
   - `deck`（**品牌 VI 与数据提案专用 `.pptx`**，与通用幻灯片工具正交）：基于 `python-pptx` 一键生成 **8 页原生可编辑 16:9 宽屏品牌提案演示文稿**（封面 / 定位原则 / 标志规范 / OKLCH 色彩与 WCAG+APCA 矩阵 / 排印字阶表与 8px 标尺 / 内置 `viz_editorial` 商业数据叙事 / `collateral` 实景物料展呈 / 深色联络页 + 矢量 QR 码）。
   - `portal`（**离线一站式企业品牌门户站 `build_brand_portal`**，对标 Frontify，严守 AST 解耦不引入 `poster`/`thesis_audit`）：单命令生成独立便携的 `index.html` + `assets/` + `portal_manifest.json`，整合 6 变体 Logo 底色试装器与 SVG/PNG 一键下载/复制、OKLCH 四色制一键复制与实时 Brettel-Viénot CVD 仿真、实时排印文案试排器与 8px 标尺、EC-H 30% 中心嵌标品牌二维码、真实商务物料/3D 样机灯箱画廊与 8 页 `.pptx` 提案中心，浅/深/320px 严格过 `ui_audit --render` 0E/0W + APCA + R17–R20。
3. **零依赖 ISO/IEC 18004 矢量 QR Code SVG（Version 1–10、EC `L`/`M`/`Q`/`H` 与中心品牌嵌标）**：用 `brand_kit.py generate-qr`（底层 `scripts/qr_svg.py`）纯标准库生成 Version 1–10 全部 4 级纠错（`L` 7% / `M` 15% / `Q` 25% / `H` 30%）矢量二维码；传 `--logo-style <12风格>` 自动升档 `EC=H` 与 `min_version=4`、在整数网格干净挖空中心 `<=14%` 安全区并嵌入品牌矢量徽标，经 OpenCV `QRCodeDetector` 真扫码 100% 验证。
4. **感知像素比对与目录级视觉回归套件（`scripts/visual_diff.py`）、审阅看板 v3（`scripts/review_board.py`）与 11 阶段编排+企业门禁（`scripts/project_bundle.py`）**：
   - `visual_diff.py`（`yf_design.py visual-diff`）提供单对图像 `compare`（CIE Lab ΔE76 + 3×3 抗锯齿过滤 + 11×11 SSIM + 热力图）与**目录级黄金基线回归套件 `suite`（`compare_directories`，对标 BackstopJS / Lost Pixel）**：递归配对 `baseline/` vs `current/`、分类 `PASS`/`FAIL`/`ADDED`/`MISSING`、生成全量热力图与零 CDN 双模式交互式回归看板 `visual_regression_report.html`（过 `ui_audit --render` 0E/0W + R17–R20）、支持 `--update-baseline` 刷新基线与 `--fail-on-diff` CI 门禁。
   - `review_board.py` v3 自动为 `--compare` 位图对比项生成差异热力图与 SSIM/ΔE P95 徽章，提供 WAI-ARIA **滑块对比 / 差异热力图 / 并排对照** 三视图切换器、6 大语义领域筛选、长文件名防折断与灯箱预览，浅/深双模式过 `ui_audit --render` 0E/0W + APCA 达标。
   - `project_bundle.py` 串联四大模块 **11 个阶段**并在收尾自动执行企业级 **5 维交付前门禁 `preflight_bundle`**（Brand DNA 与 Tailwind 拦截、`example.org`/`TODO` 占位符泄漏拦截、UI 静态+APCA `Lc` 核验、PyMuPDF 全 PDF 页数完整性、位图分辨率下限），并支持 `preflight --baseline-dir <dir> --strict` 接入第 6 维视觉回归门禁。
5. **AI Logo 与多平台 Banner**：AI 生图要求纯白底（`#FFFFFF`）、居中留白 20%、无样机透视；多平台 Banner 可用 `poster_factory.py build --template social-cover --platforms wechat,xiaohongshu,github` 或 `brand_guide.py collateral`。

## 常用命令

```powershell
# 12 套结构化徽标与全端图标包（.ico + Apple Touch + PWA + webmanifest）
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-svg --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --out brand-logo.svg
python -X utf8 "<技能目录>/scripts/brand_kit.py" icon-pack --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --out-dir dist/icons --json

# 零 API 五变体 Logo 套件、VI 规范书与全套商务 VI 物料包（名片 3mm 出血 PDF / A4 信纸 / 邮件签名 / 头图）
python -X utf8 "<技能目录>/scripts/brand_guide.py" suite --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style seal-stamp --palette celadon-craft --out-dir dist/brand-suite
python -X utf8 "<技能目录>/scripts/brand_guide.py" guidelines --brand "青瓷工坊" --subtitle "CELADON STUDIO" --palette celadon-craft --out-dir dist/brand-vi
python -X utf8 "<技能目录>/scripts/brand_guide.py" collateral --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --person-name "林知行" --out-dir dist/collateral --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" deck --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --collateral-dir dist/collateral --out dist/brand_proposal.pptx --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" portal --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --collateral-dir dist/collateral --deck-path dist/brand_proposal.pptx --out-dir dist/brand-portal --json

# 11 阶段全栈编排与企业级交付前门禁（含可选 --baseline-dir 视觉回归）
python -X utf8 "<技能目录>/scripts/project_bundle.py" init ./flagship-proj --mode flagship --brand-name "青瓷工坊"
python -X utf8 "<技能目录>/scripts/project_bundle.py" run ./flagship-proj --json
python -X utf8 "<技能目录>/scripts/project_bundle.py" preflight ./flagship-proj/dist --palette celadon-craft --baseline-dir ./golden-baseline --strict --json

# 目录级视觉回归套件（visual-diff suite）、EC-H 嵌标品牌 QR 与三视图审阅看板 v3
python -X utf8 "<技能目录>/scripts/visual_diff.py" suite ./baseline-shots ./current-shots --out-dir dist/vdiff-report --fail-on-diff --json
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-qr "https://github.com/huaian1124/yf-design" --palette celadon-craft --ec H --logo-style golden-spiral --logo-brand "青瓷工坊" --out qr_branded.svg
python -X utf8 "<技能目录>/scripts/review_board.py" ./project-dist --out ./project-dist/review.html --compare "改版前后对比|./before.png|./after.png|改版前|改版后" --palette warm-editorial --json
```
