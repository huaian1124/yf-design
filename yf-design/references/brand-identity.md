# 品牌视觉、合规巡检、极限压力测试与智能视觉回归治理（v5.30.0）

融合原 `design` 的 Logo（55+ 风格）/ CIP（50+ 交付物）/ SVG Icon（15+ 风格）/ Banner 知识库与 `yf-design` 的零 Tailwind OKLCH 色彩引擎。

## 工作流

1. **品牌检索、12 套结构化徽标与全端图标包（`scripts/brand_kit.py`）**：
   - 先用 `brief`/`search` 匹配行业风格与 OKLCH 十阶品牌色板；`generate-svg` 支持 12 套矢量徽标（含 8 套工作室级结构化徽标 `golden-spiral`/`interlock-knot`/`bauhaus-grid`/`architect-arch`/`prism-fold`/`seal-stamp`/`orbital-ring`/`hexagon` 及 4 套基础几何标），共享 `render_mark_primitives` 原语保证全彩与深/浅单色版一致。
   - `icon-pack` 一键产出 `icon.svg`、真多尺寸 Windows `favicon.ico`（16–256px）、`apple-touch-icon.png`（180×180 不透明）、PWA `icon-192.png` / `icon-512.png` / `icon-512-maskable.png`（≥20% 安全区）与 `manifest.webmanifest`。
   - `icon-pipeline`（**SVG 图标工程化编译器**，对标 SVGO + Lucide/Tabler）：内置 24 枚标准 `24×24` 矢量图标种子库（也支持传入自定义 SVG 目录），纯 Python XML 剥离 `<script>`/`on*` 危险属性与编辑器冗余元数据、归一化 `viewBox`/`currentColor`，产出 `sprite.svg`、`svg/*.svg`、`icons.d.ts`、`Icon.tsx`、`Icon.vue`、`icons_manifest.json` 及过 `ui_audit` 0E/0W + 320px 零溢出的离线双模式图标速查与视觉重量审计站 `icons-catalog.html`。
2. **五变体 Logo 套件、出版级 VI 规范书与商务 VI 物料包（`scripts/brand_guide.py` / `yf_design.py brand-guide`）**：
   - `suite` 零外网基于 OKLCH 对比度锁死生成 **6 份可编辑矢量 SVG**（横版主标、竖版堆叠、1:1 纯图标、单色深墨版、纯白反白版、`x` 安全边距网格规范图）、`tokens.css` 与无损透明 RGBA PNG（`@2x` 横/竖标、`512×512` Icon、`64×64` Favicon、`1200×630` OG 卡片）。
   - `guidelines` 产出**离线双模式交互 VI 规范书 HTML**（过 `ui_audit --render` 0E/0W）与 **A4 分页打印 PDF**（含 HEX/RGB/OKLCH/CMYK 四色色卡、WCAG 对比度矩阵、4 误用禁区与 6 大商业样机）。
   - `collateral` 单命令产出全套商用 VI 交付物：**90×54mm 双面印刷名片**（300 DPI 正反 PNG + 3mm 出血/裁切线/套准标/OKLCH 色标条 2 页印刷 PDF）、**A4 企业信纸**（可编辑 `.docx` 与精准单页 `.pdf` 100% 版式同构：页眉表底强调线、无重复右栏品牌名、双端对齐页脚）、**零 CDN 双模式邮件签名**（`email_signature.html`，过 `ui_audit` 0E/0W）、**1280×640 GitHub/社媒头图**及可选全端图标包。
   - `deck`（**品牌 VI 与数据提案专用 `.pptx`**，与通用幻灯片工具正交）：基于 `python-pptx` 一键生成 **8 页原生可编辑 16:9 宽屏品牌提案演示文稿**（封面 / 定位原则 / 标志规范 / OKLCH 色彩与 WCAG+APCA 矩阵 / 排印字阶表与 8px 标尺 / 内置 `viz_editorial` 商业数据叙事 / `collateral` 实景物料展呈 / 深色联络页 + 矢量 QR 码）。
   - `portal`（**离线一站式企业品牌门户站 `build_brand_portal`**，对标 Frontify，严守 AST 解耦不引入 `poster`/`thesis_audit`）：单命令生成独立便携的 `index.html` + `assets/` + `portal_manifest.json`，整合 6 变体 Logo 底色试装器、OKLCH 四色制与实时 CVD 仿真、排印试排、EC-H 嵌标 QR、真实物料/3D 样机灯箱画廊与 8 页 `.pptx` 提案中心，过 `ui_audit --render` 0E/0W + R17–R20。
   - `motion`、`touchpoints`、`compliance`、`stress-test` & `package`（**动态微标、6 大商业触点展示墙、品牌合规巡检、徽标极限压力测试与一键发行打包器**，全部严守 AST 隔离不引入 `poster`/`thesis_audit`）：`motion` 生成 `reveal`/`pulse`/`orbit` 减动效 SVG、2x 循环 GIF/APNG 与 1×6 关键帧带；`touchpoints` 安全联动 `mockup_engine.py` 输出 6 张商业触点单图、`2400×1500` 总览墙与客户提案页；**`compliance`** 递归巡检多媒介目录（HTML/CSS/SVG/PNG/JPG/PDF/DOCX，含中英文 `TODO`/`FIXME`/`DEMO` 边界与 Word 首页/偶数页页眉页脚）核查 Tailwind/野色 ΔE 偏离、字体安全、分辨率与占位符，严格区分完成态/可交付态/分数（空目录与损坏文件标 `incomplete`/`deliverable=false`，支持 `--strict` 非零拦截），输出加权 **0–100 品牌合规评分卡（A–D/N/A）**与过 `ui_audit` 0E/0W + 320px 卡片堆叠的双模式报告；**`stress-test`** 对内置或外部自定义徽标（`--logo <svg|png>`）执行 6 维极限可读性压力测试（16–64px 放大+1:1 原像素真实尺寸对照、1-bit 二值传真公章、3 基底反白对比度、3 类 CVD 色盲仿真、灰度激光打印、高斯模糊轮廓模拟 σ=2.8px），产出 `2400×1350` 压测展板与 **Figma Tokens Studio / Penpot 交换包** `figma_penpot_tokens.json`；`package` 一键串联 8–9 大品牌交付目录并校验 `.zip`。
3. **零依赖 ISO/IEC 18004 矢量 QR Code SVG（Version 1–10、EC `L`/`M`/`Q`/`H` 与中心品牌嵌标）**：用 `brand_kit.py generate-qr`（底层 `scripts/qr_svg.py`）纯标准库生成 Version 1–10 全部 4 级纠错（`L` 7% / `M` 15% / `Q` 25% / `H` 30%）矢量二维码；传 `--logo-style <12风格>` 自动升档 `EC=H` 与 `min_version=4`、在整数网格干净挖空中心 `<=14%` 安全区并嵌入品牌矢量徽标，经 OpenCV `QRCodeDetector` 真扫码 100% 验证。
4. **感知像素/目录/多页 PDF 视觉回归（`scripts/visual_diff.py`）、图钉批注审阅看板 v4（`scripts/review_board.py`）与 11 阶段编排+门禁（`scripts/project_bundle.py`）**：
   - `visual_diff.py`（`yf_design.py visual-diff`）提供单图 `compare`、目录回归套件 `suite`（均支持 **Argos 级动态忽略区域遮罩 `--ignore-regions` / `--ignore-file`** 并在热力图标注半透明蓝色斜线 `IGNORED` 防盲区框与有效区占比，全图 100% 遮罩强制报错拦截，以及 **v2 颜色+形状+基准摘要连通域指纹精准静默 `--ignore-fingerprints`**，同位置换色必拦截并拒绝旧版无颜色指纹静默放行）、**多页 PDF 视觉+文本双层回归 `pdf-diff`**、**跨版本趋势治理面板 `history`** 与**原子基线审批 `approve`**（拒绝同目录覆写、自动备份至 `.baseline_archive/<UTC>/` 并追加 `baseline_audit_log.json`）。
   - `review_board.py` v4 在三视图对比与 6 领域筛选基础上，升级为**交互式图钉批注审阅看板（对标 `reviewjs/annotate`）**：支持 `--annotations` 预加载、灯箱内点击落针记录精确百分比坐标 `(x_pct, y_pct)` 与 `P0/P1/P2` 严重度、勾选已解决、导入/导出标准 `review_annotations.json` 与一键复制 AI 返工摘要，浅/深/320px 严格过 `ui_audit --render` 0E/0W + R17–R20。
   - `project_bundle.py` 串联四大模块 **11 个阶段**并在收尾自动执行企业级 **5 维交付前门禁 `preflight_bundle`**（Brand DNA 与 Tailwind 拦截、`example.org`/`TODO` 占位符泄漏拦截、UI 静态+APCA `Lc` 核验、PyMuPDF 全 PDF 页数完整性、位图分辨率下限），并支持 `preflight --baseline-dir <dir> --strict` 接入第 6 维视觉回归门禁、`--audit-pdf-pub`（可选 `--pdf-min-dpi` / `--pdf-margin-mm`）接入 **7 维 PDF 出版质量预检**（生成 `audits/pdf_pub/*_audit.html` 并在 `delivery_signoff.html` 渲染独立签发卡片），以及 `--sarif <path>` 经纯标准库 `_diagnostics.py` 导出 **OASIS SARIF 2.1.0** 统一诊断报告。
5. **AI Logo 与多平台 Banner**：AI 生图要求纯白底（`#FFFFFF`）、居中留白 20%、无样机透视；多平台 Banner 可用 `poster_factory.py build --template social-cover --platforms wechat,xiaohongshu,github` 或 `brand_guide.py collateral`。

## 常用命令

```powershell
# 12 套结构化徽标与全端图标包（.ico + Apple Touch + PWA + webmanifest）
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-svg --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --out brand-logo.svg
python -X utf8 "<技能目录>/scripts/brand_kit.py" icon-pack --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --out-dir dist/icons --json
python -X utf8 "<技能目录>/scripts/brand_kit.py" icon-pipeline --brand "青瓷工坊" --palette celadon-craft --out-dir dist/icon-system --json

# 零 API 五变体 Logo 套件、VI 规范书与全套商务 VI 物料包（名片 3mm 出血 PDF / A4 信纸 / 邮件签名 / 头图）
python -X utf8 "<技能目录>/scripts/brand_guide.py" suite --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style seal-stamp --palette celadon-craft --out-dir dist/brand-suite
python -X utf8 "<技能目录>/scripts/brand_guide.py" guidelines --brand "青瓷工坊" --subtitle "CELADON STUDIO" --palette celadon-craft --out-dir dist/brand-vi
python -X utf8 "<技能目录>/scripts/brand_guide.py" collateral --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --person-name "林知行" --out-dir dist/collateral --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" deck --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --collateral-dir dist/collateral --out dist/brand_proposal.pptx --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" portal --brand "青瓷工坊" --subtitle "CELADON STUDIO" --style golden-spiral --palette celadon-craft --collateral-dir dist/collateral --deck-path dist/brand_proposal.pptx --out-dir dist/brand-portal --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" motion --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --preset reveal --out-dir dist/brand-motion --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" touchpoints --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --out-dir dist/brand-touchpoints --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" compliance ./project-dist --palette celadon-craft --brand "青瓷工坊" --out-dir dist/brand-compliance --strict --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" stress-test --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --out-dir dist/brand-stress --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" package --brand "青瓷工坊" --style golden-spiral --palette celadon-craft --include-touchpoints --out-dir dist/brand-release-out --json

# 11 阶段全栈编排与企业级交付前门禁（含可选 --baseline-dir 视觉回归）
python -X utf8 "<技能目录>/scripts/project_bundle.py" init ./flagship-proj --mode flagship --brand-name "青瓷工坊"
python -X utf8 "<技能目录>/scripts/project_bundle.py" run ./flagship-proj --json
python -X utf8 "<技能目录>/scripts/project_bundle.py" preflight ./flagship-proj/dist --palette celadon-craft --render-ui --audit-pdf-pub --baseline-dir ./golden-baseline --sarif ./flagship-proj/dist/preflight.sarif.json --strict --json

# 目录/多页 PDF 视觉回归（suite / pdf-diff）、EC-H 嵌标 QR 与图钉批注审阅看板 v4
python -X utf8 "<技能目录>/scripts/visual_diff.py" suite ./baseline-shots ./current-shots --ignore-file ./ignore_rules.json --out-dir dist/vdiff-report --sarif dist/vdiff-report/vdiff.sarif.json --fail-on-diff --json
python -X utf8 "<技能目录>/scripts/visual_diff.py" pdf-diff ./baseline.pdf ./current.pdf --out-dir dist/pdf-diff --sarif dist/pdf-diff/pdf_diff.sarif.json --fail-on-diff --json
python -X utf8 "<技能目录>/scripts/aesthetic_audit.py" ./posters --out dist/overview-aesthetic.png --sarif dist/aesthetic.sarif.json --compact
# 注：v5.40.0 起 visual-diff（compare/suite/pdf-diff）与 aesthetic-audit 全面接入 --sarif，全仓 9/9 审计器贯通 OASIS SARIF 2.1.0。
python -X utf8 "<技能目录>/scripts/visual_diff.py" history --history-dir ./vdiff-history --out-dir dist/vdiff-dashboard --add-report dist/vdiff-report/diff_report.json --json
python -X utf8 "<技能目录>/scripts/visual_diff.py" approve ./current-shots ./baseline-shots --reviewer "lead" --note "批准视觉升级" --json
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-qr "https://github.com/huaian1124/yf-design" --palette celadon-craft --ec H --logo-style golden-spiral --logo-brand "青瓷工坊" --out qr_branded.svg
python -X utf8 "<技能目录>/scripts/review_board.py" ./project-dist --out ./project-dist/review.html --annotations ./review_annotations.json --compare "改版前后对比|./before.png|./after.png|改版前|改版后" --palette warm-editorial --json
```

## v5.50.0 新增：多品牌引擎、Lottie 微动效、DOM 语义回归与设计系统治理评分卡

- `ui_kit.py multi-brand`：多品牌令牌矩阵与深浅色对等主题编译，统一输出 CSS 变量与交换令牌包。
- `brand_guide.py lottie`：导出零外网、减动效友好的 Lottie JSON 品牌微动效资产。
- `visual_diff.py dom-diff`：面向 HTML/CSS 改版的 DOM 结构与语义样式回归对比。
- `project_bundle.py ds-scorecard`：调用 `_project_bundle/ds_scorecard.py` 按 5 大权重支柱（令牌治理 25%、WCAG 2.2 无障碍 25%、多品牌/深色对等 15%、组件注册表就绪度 20%、SVG 卫生 15%）产出 `ds_scorecard.json`、可选 SARIF 2.1.0 报告与含纯 SVG 5 轴雷达图的零 CDN 双模式 `ds_scorecard.html`。

```powershell
python -X utf8 "<技能目录>/scripts/ui_kit.py" multi-brand --out-dir dist/multi-brand --json
python -X utf8 "<技能目录>/scripts/brand_guide.py" lottie --brand "青瓷工坊" --out-dir dist/brand-lottie --json
python -X utf8 "<技能目录>/scripts/visual_diff.py" dom-diff ./before.html ./after.html --out-dir dist/dom-diff --json
python -X utf8 "<技能目录>/scripts/project_bundle.py" ds-scorecard ./my-ds --out-dir dist/ds-scorecard --brand "青瓷工坊" --sarif dist/ds-scorecard/ds_scorecard.sarif.json --min-score 80 --json
```
