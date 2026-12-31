# 构建、VDP 数据合并印前、7 套 3D 曲面样机、无缝底纹、半调/Riso 与 PDF 印前体检（v5.49.0）

## 商业社媒多页视觉卡片与长信息图（`scripts/social_cards.py` / `yf_design.py cards`）

- **4 画幅 × 4 艺术母版 × 5 页型**：支持 `xiaohongshu`（`1080×1440` 3:4）、`instagram`（`1080×1350` 4:5）、`square`（`1080×1080` 1:1）与 `long-infographic`（`1080×auto` 公众号/知乎垂直长图），覆盖 `editorial-magazine`、`swiss-grid`、`data-infographic`（内嵌矢量 SVG 趋势折线/对比条形图）与 `product-showcase` 4 套编辑级母版，混排 `cover`/`points`/`data`/`compare`/`cta`（含矢量 QR 码）。
- **单次 Chromium 批量直出、商图直嵌与 `--auto-fit` 几何防爆框**：自动监测每页 DOM 溢出并支持 `--auto-fit` 多档自适应收敛字号与间距防爆框；`data`/`chart` 页支持直接传入 `chart_spec`（`viz_editorial.py` 14 类矢量商图）或 `data_path`（`.csv`/`.xlsx` 自动推断），一次性产出高清 PNG、合订多页 PDF、总览拼图 `overview-grid.png`、`cards_manifest.json` 及可选 `--psd --psd-grouped` 真分组 PSD；支持 `--reference-image` 参考图抽色套用。

## 5 模板工厂、商品实拍直出闭环（`product-flow`）、印前出血与离线调参

- **5 模板工厂与商图直嵌（`scripts/poster_factory.py`）**：一键生成 `event-poster`、`academic-poster`、`product-launch`、`social-cover`、`recruit-poster`，内联 `brand_kit.py` 品牌 SVG、`qr_svg.py` 矢量二维码及可选 `viz_editorial` 14 类矢量商图（`chart_spec`/`data_path`），挂载 `data-yf-layer`/`data-yf-edit`，支持 `--platforms` 批量出图、`--psd-grouped` 真 Photoshop 图层组文件夹（`lsct`）与 `--bleed-mm 3 --crop-marks` 印前出血裁切 PDF/PNG（含四角裁切线、十字套准标与 OKLCH 色标条）。
- **商品实拍一键直出闭环（`poster_factory.py product-flow`）**：传入商品实拍原图 → 离线 GrabCut + `PyMatting` 去色溢抠图 → 自动抽色 → 工作室双层物理阴影实景合成 → 一步交付 2K 新品海报 + 真分组 PSD + 3mm 出血印前 PDF + 配套小红书 3:4 轮播卡片套组。
- **6 渠道商业传播套件（`campaign`）、CSV/JSON 数据合并批量印前（`vdp-merge`）、N-up 拼版、CMYK 半调/Riso 与 PDF 体检**：`campaign` 串联 6 渠道交付；**`poster_factory.py vdp-merge`** 将 CSV/JSON 名单批量合成为 4 套出版级卡片（`conference-badge` 会议工牌 / `certificate` A4 横版防伪证书 / `sku-price-tag` Code 128B 吊牌 / `vip-invite` A5 邀请函，每张嵌入唯一 EC-H QR 或条码），并自动生成带裁切十字线的 A4 N-up 打印大版 `vdp_imposed_a4.pdf`；`poster.py` 提供 `impose` 双面镜像拼版、`--separate-cmyk`、`halftone` 经典挂网角玫瑰斑与 Risograph 孔版、`preflight-pdf` 6 项工业送印体检（正式上机仍以印厂 ICC/RIP 为准）。
- **零 Blender 7 套 3D 样机、4 套无缝矢量底纹、5 套 FEFCO 刀版与条码（`scripts/mockup_engine.py` / `yf_design.py mockup`）**：`render` 内置 **7 套** OpenCV 棚拍样机（平面 5 套 + 曲面 `bottle-cylinder` / `apparel-hoodie`）；**`pattern`** 产出 4 套零 Tailwind OKLCH 数学周期对称无缝矢量底纹（`guilloche`/`bauhaus-tile`/`terrazzo-organic`/`celadon-wave`，含 `<pattern>` SVG、单块 `tile.png`、`preview_2x2.png` 与接缝误差自验）；`barcode` 纯标准库生成 EAN-13/Code 128B；`dieline` 参数化产出 5 套 1:1 物理毫米 5 分层刀版 SVG+PDF。
- **参考图一键套色与外部主题**：传 `--reference-image <参考图>` 自动调用 `extract_palette.py` 提取 OKLCH 主题并做 WCAG 对比度校正，落盘 `extracted_theme.json` 并透传全链路（HTML/PNG/JPG/PDF/PSD）；或直接传 `--theme <theme.json>` 套用外部主题。
- **单文件离线调参工作台（`scripts/poster_studio.py`）**：`poster_factory.py studio` 或 `build --with-studio` 生成零外链 `poster_studio.html`，支持 5 模板与 6 画幅实时预览、浏览器端拖入参考图 Canvas OKLCH 即时抽色与 WCAG 读数、10 套策展色板、浅/深模式与灰度审阅，以及一键导出 `poster_spec.json` + `theme.json` 回灌 `poster_factory.py build`。
- **手写源稿与样式持久化**：手写项目可从 [starter.html](../assets/starter.html) 起步，唯一根元素标 `data-yf-poster`，可改字字段标 `data-yf-edit="字段名"`；离线 `href`/`xlink:href` 仅允许页内片段，`theme.json` 含 `bg`/`ink`/`accent`（3/6 位 hex）与 `polarity`（`light`/`dark`）。浏览器点「保存改稿 HTML」可下载独立源稿并保留配色与字体；重建时 `--theme` / `--palette` / `--font-style` 按优先级覆盖保存设置。

## 顶会 A0/A1 学术展板与 Graphical Abstract 引擎（`scripts/academic_poster.py`）

- **顶会学术会议展板（`conference-poster`）**：内置 6 套物理毫米预设（`a0-landscape` `1189×841mm`、`a0-portrait` `841×1189mm`、`a1-landscape`、`neurips`/`cvpr` `1219×914mm`、`iclr`），支持 2–3 栏网格、离线 LaTeX 公式、两级分组三线表、内联 `chart_spec` 300 DPI 科研图、双 ISO 矢量 QR 码与 `--from-md` 单源论文一键转展板；渲染期自动执行 DOM 溢出/裁切自检并在轻微溢出时自适应紧缩重排，精准输出单页物理尺寸矢量 PDF + 高清 PNG。
- **期刊图形摘要（`graphical-abstract`）**：精确匹配 `elsevier`（`1328×531 px`, 5:2）、`cell`（`1200×1200 px`, 1:1）、`nature`（`1920×1080 px`, 16:9）、`acs`（`1650×825 px`, 2:1）投稿硬性像素规格，写入 300 DPI PNG 元数据并同比例导出单页矢量 PDF，支持左→中→右三段叙事流（Cell 方形自动上下双层流）与内联科研图/公式/KPI 徽章。
- **信号通路嵌入（`pathway_diagram.py` + `_bio_primitives.py`）**：`graphical-abstract` 与复合图支持内嵌声明式 `pathway` Spec（`yf_design.py --example pathway`，兼容 `layers`/`elements`/`links`/`interactions`/`from`/`to` 别名归一）直出矢量生物通路图。

## 命令示例

```powershell
# 1. 海报工厂：参考图套色 / 商品实拍一键直出 / 3mm 印前出血 / 真分组 PSD / 多平台社媒封面
python -X utf8 "<技能目录>/scripts/poster_factory.py" list
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template event-poster --title "秩序与留白" --reference-image ref.jpg --psd-grouped --bleed-mm 3 --crop-marks --with-studio --out-dir dist --strict-aesthetic
python -X utf8 "<技能目录>/scripts/poster_factory.py" product-flow product.jpg --out-dir dist/launch --brand "松烟造物" --title "松烟青釉香薰" --bleed-mm 3 --scale 2 --json
python -X utf8 "<技能目录>/scripts/poster_factory.py" campaign product.jpg --out-dir dist/campaign --brand "松烟造物" --title "松烟青釉香薰" --grade-preset editorial-film --bleed-mm 3 --scale 2 --json
python -X utf8 "<技能目录>/scripts/poster_factory.py" vdp-merge --template conference-badge --data attendees.csv --out-dir dist/vdp-badges --palette celadon-craft --json
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 1080x1350 --scale 2 --formats html,png,psd --bleed-mm 3 --crop-marks --check-tac --strict-aesthetic --json
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template social-cover --spec poster_spec.json --theme theme.json --platforms wechat,xiaohongshu,github --out-dir dist-social --strict-aesthetic
python -X utf8 "<技能目录>/scripts/poster_studio.py" --out dist/poster_studio.html --template event-poster --palette warm-editorial

# 2. 环境自检、参考图抽色与 2K 超清 / 分层 PSD / PDF 导出
python -X utf8 "<技能目录>/scripts/poster.py" --doctor
python -X utf8 "<技能目录>/scripts/extract_palette.py" "参考图.jpg" --out "theme.json" --compact
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 1080x1350 --scale 2 --formats html,png,psd --strict-aesthetic --json
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 2k-portrait --theme "theme.json" --formats html,png,jpg,pdf --audit-aesthetic --json
python -X utf8 "<技能目录>/scripts/aesthetic_audit.py" "dist" --compact

# 3. 顶会 A0/A1 学术展板（JSON 或 --from-md 论文直出）与精准像素 Graphical Abstract
python -X utf8 "<技能目录>/scripts/academic_poster.py" poster poster_spec.json --preset neurips --out dist/neurips_poster --visual-audit
python -X utf8 "<技能目录>/scripts/academic_poster.py" poster --from-md manuscript.md --preset a0-portrait --out dist/a0_poster
python -X utf8 "<技能目录>/scripts/academic_poster.py" ga ga_spec.json --preset elsevier --out dist/ga_elsevier --visual-audit

# 4. 商业社媒多页视觉卡片套组（小红书/IG/方卡/公众号长信息图 + PNG/PDF/分层 PSD）与 3D 透视样机/包装刀版图/条形码
python -X utf8 "<技能目录>/scripts/social_cards.py" init deck_spec.json --format xiaohongshu --style editorial-magazine
python -X utf8 "<技能目录>/scripts/social_cards.py" build deck_spec.json --out-dir dist/xhs --palette warm-editorial --psd --json
python -X utf8 "<技能目录>/scripts/mockup_engine.py" render label.png --scene bottle-cylinder --out dist/bottle_mockup.png --json
python -X utf8 "<技能目录>/scripts/mockup_engine.py" render tee.png --scene apparel-hoodie --out dist/hoodie_mockup.png --json
python -X utf8 "<技能目录>/scripts/mockup_engine.py" pattern guilloche --out-dir dist/pattern-guilloche --palette celadon-craft --tile-size 512 --json
python -X utf8 "<技能目录>/scripts/mockup_engine.py" dieline --type mailer-box --brand "青瓷工坊" --out-dir dist/dieline --json
python -X utf8 "<技能目录>/scripts/mockup_engine.py" barcode 690123456789 --symbology ean13 --out dist/ean13.svg --json
python -X utf8 "<技能目录>/scripts/poster.py" impose card_front.pdf --duplex-back card_back.pdf --sheet SRA3 --bleed-mm 3 --gutter-mm 4 --out dist/sra3_impose.pdf --json
python -X utf8 "<技能目录>/scripts/poster.py" separate-cmyk poster.png --out dist/cmyk_proof.png --max-tac-pct 300 --json
python -X utf8 "<技能目录>/scripts/poster.py" halftone poster.png --mode risograph --ink-colors "#1B4D5C,#D64933" --misregister-px 3 --out dist/riso.png --json
python -X utf8 "<技能目录>/scripts/poster.py" preflight-pdf dist/print_ready.pdf --out-html dist/preflight.html --json
```

尺寸别名：`2k-portrait`（`1620x2160`）、`2k-square`（`2048x2048`）、`2k-landscape`（`2560x1440`）、`a4`（`210x297mm`）、`a3`（`297x420mm`）。多尺寸 `--sizes` 复用单次 Chromium 进程；PNG/JPG/PSD 用像素，PDF 可用毫米。

## 分层 PSD

可独立移动元素置于画布直接子级并标 `data-yf-layer="层名"`；导出逐层捕获并支持 `--scale 2` 真 2K 坐标换算与叠合校验。混合模式、跨层遮罩或顶层伪元素有叠合差时归入同层再测。文字修改回到 HTML 重导。依赖 [psd-tools](https://github.com/psd-tools/psd-tools) 与 [Playwright](https://playwright.dev/python/docs/screenshots)。

## 机器验收与反 AI 味门禁

`--json` 输出产物路径、尺寸、问题定位、审美审计与 PSD 图层信息；`--audit-aesthetic` 开启反 AI 味与 WCAG 像素采样；`--strict-aesthetic` 将违规升级为退出码 `1`；学术海报加 `--academic` 放宽字数上限。

- **`broken-image` / `low-res-image`**：核对相对路径与图片完整性；原图宽低于导出物理宽 85% 时换高清图。
- **`text-outside` / `hidden-text` / `canvas-size`**：按 `bbox` 检查裁切、隐藏状态与画布 CSS 宽高。
- **`tailwind-default-palette` / `ai-purple-gradient`**：命中 >=3 个 Tailwind 原值或 >=2 个紫蓝默认色时，用 `--palette`/`--reference-image` 替换。
- **`low-contrast-text`**：隐藏 `data-yf-edit` 纯文本后每行采样 12×3 背景点，按 [WCAG 文字对比度](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html)（普通字 4.5:1、大字 3:1）不舍入判定；无标记/图片/渐变文字需另验。
- **`tool-or-demo-leak` / `ai-cliche-names` / `emoji-spam` / `wall-of-text`**：清理工具/DEMO 残留、核对人名、控制装饰 Emoji（<3）与正文篇幅。
- **`export-error`**：核对输出权限、Chromium 与 PSD 依赖，跨层特效差异过大时合并依赖层。

## v5.49.0 新增：显著性视觉审计、瑞士网格排版、专色印前与零依赖 SVG 压缩

- **`aesthetic_audit.py --saliency`**：生成视觉显著性热图并校验主视觉焦点落点、留白平衡与信息层级。
- **`poster.py swiss-grid`**：内置国际主义瑞士网格海报引擎，支持多栏模数、基线对齐与克制留白排版。
- **`poster_factory.py spot-prepress`**：专色通道分色与印前套准检查，输出 Pantone/专色参考板与出血裁切预检。
- **`scripts/_svg_opt.py`**：纯标准库（MIT 零依赖）SVGO 级压缩器，移除注释、编辑器元数据、空容器与冗余默认属性，安全舍入浮点精度并完整保留 `url(#id)` / `<defs>` 与 `role`/`aria-*`/`<title>` 无障碍属性（`python -X utf8 "<技能目录>/scripts/_svg_opt.py" in.svg --out out.svg --precision 2 --json`）。
