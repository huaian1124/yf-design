# 品牌视觉、12 套徽标与全端图标、商务 VI 物料包、11 阶段全栈编排与滑块审阅看板（v5.7.0）

融合原 `design` 的 Logo（55+ 风格）/ CIP（50+ 交付物）/ SVG Icon（15+ 风格）/ Banner 知识库与 `yf-design` 的零 Tailwind OKLCH 色彩引擎。

## 工作流

1. **品牌检索、12 套结构化徽标与全端图标包（`scripts/brand_kit.py`）**：
   - 先用 `brief`/`search` 匹配行业风格与 OKLCH 十阶品牌色板；`generate-svg` 支持 12 套矢量徽标（含 8 套工作室级结构化徽标 `golden-spiral`/`interlock-knot`/`bauhaus-grid`/`architect-arch`/`prism-fold`/`seal-stamp`/`orbital-ring`/`hexagon` 及 4 套基础几何标），共享 `render_mark_primitives` 原语保证全彩与深/浅单色版一致。
   - `icon-pack` 一键产出 `icon.svg`、真多尺寸 Windows `favicon.ico`（16–256px）、`apple-touch-icon.png`（180×180 不透明）、PWA `icon-192.png` / `icon-512.png` / `icon-512-maskable.png`（≥20% 安全区）与 `manifest.webmanifest`。
2. **五变体 Logo 套件、出版级 VI 规范书与商务 VI 物料包（`scripts/brand_guide.py` / `yf_design.py brand-guide`）**：
   - `suite` 零外网基于 OKLCH 对比度锁死生成 **6 份可编辑矢量 SVG**（横版主标、竖版堆叠、1:1 纯图标、单色深墨版、纯白反白版、`x` 安全边距网格规范图）、`tokens.css` 与无损透明 RGBA PNG（`@2x` 横/竖标、`512×512` Icon、`64×64` Favicon、`1200×630` OG 卡片）。
   - `guidelines` 产出**离线双模式交互 VI 规范书 HTML**（过 `ui_audit --render` 0E/0W）与 **A4 分页打印 PDF**（含 HEX/RGB/OKLCH/CMYK 四色色卡、WCAG 对比度矩阵、4 误用禁区与 6 大商业样机）。
   - `collateral` 单命令产出全套商用 VI 交付物：**90×54mm 双面印刷名片**（300 DPI 正反 PNG + 3mm 出血/裁切线/套准标/OKLCH 色标条 2 页印刷 PDF）、**A4 企业信纸**（可编辑 `.docx` + 精准单页 `.pdf`）、**零 CDN 双模式邮件签名**（`email_signature.html`，过 `ui_audit` 0E/0W）、**1280×640 GitHub/社媒头图**及可选全端图标包。
3. **零依赖 ISO/IEC 18004 矢量 QR Code SVG（Version 1–10）**：用 `brand_kit.py generate-qr`（底层 `scripts/qr_svg.py`）纯标准库生成 Version 1–10、EC `L`/`M`（V10-L 最高 271B、V10-M 最高 213B）、单 `<path>` 且带 `quiet_zone >= 4` 静区的矢量二维码，默认校验 WCAG 对比度。
4. **11 阶段全栈编排器（`scripts/project_bundle.py`）与滑块对比审阅看板 v2（`scripts/review_board.py`）**：
   - `project_bundle.py` 支持声明式 `yf-project.json/yaml` 串联全部四大模块 **11 个阶段**（`figures` → `editorial_charts` → `paper` → `audit` → `poster` → `graphical_abstract` → `cards` → `ui_kit` → `brand` → `brand_collateral` → `review`，新增 `init --mode flagship`），并在收尾自动执行**跨资产 OKLCH 品牌 DNA 一致性审计**（`audits/brand_dna_audit.json`，拦截 Tailwind 禁止色泄漏）。
   - `review_board.py` v2 递归归档交付物并生成零 CDN 浅/深双模式 `review.html`，新增**交互式前后对比滑块**（`--compare "标题|前图|后图|前标签|后标签"`，支持拖动、键盘 `range` 与 `0%/50%/100%` 快捷切换）、**6 大语义领域筛选胶囊**（品牌物料/图表/海报与卡片/UI/文档/审计）、灰度预览与 `<dialog>` 灯箱，双模式过 `ui_audit --render` 0E/0W。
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

# 11 阶段全栈编排（初始化 flagship 工程 / 校验 / 运行含跨资产 DNA 审计）
python -X utf8 "<技能目录>/scripts/project_bundle.py" init ./flagship-proj --mode flagship --brand-name "青瓷工坊"
python -X utf8 "<技能目录>/scripts/project_bundle.py" run ./flagship-proj --json

# 零外部依赖 ISO V1–V10 QR 码与交互式滑块审阅看板 v2
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-qr "https://github.com/huaian1124/yf-design" --palette warm-editorial --ec M --out qr.svg
python -X utf8 "<技能目录>/scripts/review_board.py" ./project-dist --out ./project-dist/review.html --compare "名片正反面|./before.png|./after.png|改版前|改版后" --palette warm-editorial --json
```
