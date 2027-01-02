# 品牌视觉、合规巡检、压测与视觉回归治理

融合 Logo（55+ 风格）/ CIP / SVG Icon / Banner 知识库与零 Tailwind OKLCH 色彩引擎（详细参数运行 `yf_design.py <cmd> --help --brief`）。

## 核心工作流与脚本

1. **徽标、图标与 QR（`scripts/brand_kit.py` / `scripts/qr_svg.py`）**：
   - `brief`/`search` 匹配风格与 OKLCH 色板；`generate-svg` 内置 12 套结构化徽标（`golden-spiral`/`seal-stamp`/`bauhaus-grid` 等）。
   - `icon-pack` 出 `favicon.ico`/Apple Touch/PWA/`manifest.webmanifest`；`icon-pipeline` 出 `sprite.svg`、`Icon.tsx`/`Icon.vue` 与速查站。
   - `generate-qr` 支持 ISO V1–V10、EC `L`/`M`/`Q`/`H`，传 `--logo-style` 自动升 `EC=H` 挖空嵌标。
2. **VI 规范、物料、动效、合规与压测（`scripts/brand_guide.py`）**：
   - `suite`（6 份矢量 SVG + `tokens.css`）、`guidelines`（离线双模式 VI 规范书 + A4 PDF）、`collateral`（90×54mm 3mm 出血名片/A4 信纸/签名/头图）、`deck`（8 页 16:9 品牌提案 `.pptx`）、`portal`（离线门户站，过 `ui_audit --render`）。
   - `motion`（减动效 SVG/GIF/APNG）、`brand_guide.py lottie`（纯 Python Lottie v5.7.4 品牌微动效 JSON）、`touchpoints`（联动 `mockup_engine.py` 6 触点墙）、`compliance`（多媒介合规评分卡，`--strict` 拦截）、`stress-test`（6 维极限压测 + Figma/Penpot 令牌包）、`package`（一键发行 `.zip`）。
3. **多品牌矩阵、视觉回归、审阅与全栈门禁**：
   - `scripts/ui_kit.py multi-brand`：3 层多品牌令牌矩阵（`[data-brand]` × 浅/深 OKLCH + WCAG/APCA 对比度矩阵）。
   - `scripts/visual_diff.py`：`compare`/`suite`（`--ignore-regions`/`--ignore-fingerprints` `v2:` 指纹）、`pdf-diff`（多页 PDF 视觉文本回归）、`visual_diff.py dom-diff`（Playwright DOM 结构与 ΔE 语义回归）、`history`、`approve`（均支持 `--sarif`）。
   - `scripts/aesthetic_audit.py`：灰度层级、显著性热图与 `--sarif`；全仓审计器统一输出 OASIS SARIF 2.1.0。
   - `scripts/review_board.py`：离线图钉批注审阅看板 v4（`--annotations` / `P0/P1/P2` / `--compare`）。
   - `scripts/project_bundle.py`：11 阶段全栈编排、`preflight` 交付签发证明（`--render-ui`/`--audit-pdf-pub`/`--baseline-dir`/`--sarif`）与 `project_bundle.py ds-scorecard` 5 维设计系统治理评分卡（雷达看板 + `--sarif` + `--min-score`）。

```powershell
python -X utf8 "<技能目录>/scripts/brand_guide.py" compliance ./dist --palette celadon-craft --brand "青瓷工坊" --out-dir dist/compliance --strict --json
python -X utf8 "<技能目录>/scripts/visual_diff.py" dom-diff before.html after.html --out-dir dist/dom-diff --sarif dist/dom-diff/vdiff.sarif.json --json
python -X utf8 "<技能目录>/scripts/project_bundle.py" ds-scorecard ./my-ds --out-dir dist/scorecard --sarif dist/scorecard/ds.sarif.json --min-score 80 --json
```
