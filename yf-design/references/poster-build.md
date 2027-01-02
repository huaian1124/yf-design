# 构建、VDP 印前、7 套 3D 样机、底纹与印前体检

## 核心能力与脚本路由

- **社媒卡片（`scripts/social_cards.py` / `yf_design.py cards`）**：`xiaohongshu`/`instagram`/`square`/`long-infographic` × 4 母版 × 5 页型；默认 `--auto-fit` 防溢框，支持 `chart_spec`/`--reference-image`，出 PNG/PDF/分层 PSD。
- **5 模板海报工厂（`scripts/poster_factory.py`）**：`event-poster`/`academic-poster`/`product-launch`/`social-cover`/`recruit-poster`，支持 `--platforms`、`--psd-grouped`、`--bleed-mm 3 --crop-marks`、`--with-studio`；`product-flow` 实拍直出、`campaign` 6 渠道、`vdp-merge` CSV/JSON 批量印前、`spot-prepress` PDF/X-4 专色烫金/局部 UV 叠印与校样。
- **单页导出与印前工具（`scripts/poster.py`）**：`impose`（SRA3 双面拼版）、`separate-cmyk`（四色分版与 TAC）、`halftone`（半调/Risograph）、`preflight-pdf`（6 项印刷体检）、`swiss-grid`（国际主义 12 栏/基线网格）。尺寸别名：`2k-portrait`（`1620x2160`）、`2k-square`、`2k-landscape`、`a4`、`a3`。
- **离线调参工作台（`scripts/poster_studio.py`）**：零外链 `poster_studio.html`，实时换色/参考图抽色并导出 `poster_spec.json` 回灌。手写源稿参考 [starter.html](../assets/starter.html)（根标 `data-yf-poster`，改字标 `data-yf-edit`）。
- **7 套 3D 样机/底纹/刀版/条码（`scripts/mockup_engine.py`）**：`render`（含 `bottle-cylinder`/`apparel-hoodie`）、`pattern`（4 套无缝底纹）、`dieline`（5 套 FEFCO 刀版）、`barcode`（EAN-13/Code 128B）。
- **参考图抽色、显著性审计与 SVG 压缩**：`scripts/extract_palette.py` 抽 OKLCH 主题；`scripts/aesthetic_audit.py --saliency` 输出显著性热图与焦点层级；`scripts/_svg_opt.py` 纯标准库 SVG 压缩（保留 `url(#id)`/`<defs>`/`aria-*`）。
- **学术展板与图形摘要（`scripts/academic_poster.py`）**：`conference-poster`（`poster`）支持 6 套物理毫米预设（`a0-landscape`/`a0-portrait`/`a1-landscape`/`neurips`/`cvpr`/`iclr`）与 `--from-md`；`graphical-abstract`（`ga`）匹配 `elsevier`/`cell`/`nature`/`acs`，并可嵌 `pathway_diagram.py` + `_bio_primitives.py` 生物信号通路 Spec（`--example pathway`，兼容 `layers`/`elements`/`links`/`interactions`/`from`/`to`）。

## 分层 PSD 与机器验收门禁

- **分层 PSD**：可独立移动元素置于画布直接子级并标 `data-yf-layer="层名"`，支持 `--scale 2` 真 2K 换算；依赖 [psd-tools](https://github.com/psd-tools/psd-tools) 与 [Playwright](https://playwright.dev/python/docs/screenshots)。
- **门禁开关**：`--audit-aesthetic` 开反 AI 味与 WCAG 采样，`--strict-aesthetic` 违规退出码 `1`，`--pixel-contrast` 开离线真像素复杂背景对比度审计（`PST003`/`PST004` + `--sarif`，`poster.py` 与 `social_cards.py` 通用），学术海报加 `--academic`。
- **常见拦截码**：`broken-image`/`low-res-image`（原图宽 <85% 导出宽）、`text-outside`/`hidden-text`/`canvas-size`、`tailwind-default-palette`/`ai-purple-gradient`、`low-contrast-text`（[WCAG](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) 普通 4.5:1 / 大字 3:1 不舍入）、`tool-or-demo-leak`/`ai-cliche-names`/`emoji-spam`/`wall-of-text`、`export-error`。

```powershell
python -X utf8 "<技能目录>/scripts/yf_design.py" factory build --template event-poster --title "秩序与留白" --bleed-mm 3 --crop-marks --strict-aesthetic --out-dir dist
python -X utf8 "<技能目录>/scripts/yf_design.py" poster poster.html --size 2k-portrait --formats html,png,psd --strict-aesthetic --json
python -X utf8 "<技能目录>/scripts/yf_design.py" audit-image dist --saliency --compact
```
