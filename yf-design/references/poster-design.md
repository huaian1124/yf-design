# 视觉和文案

## 把信息和主视觉分开

- 已有商品照、商标、人物照或批准图时以其为准；写清大小、裁切、安全区和遮挡，同意重画后才改外观。
- 主信息留一条标题、一组凭据、一个行动入口（活动重时间地点、招募重对象期限、学术重结果图/结论/方法/出处）。
- 多案对比须改变信息组织方式而非仅换色。

## 策展配色、字体与反 AI 味纪律

已确认品牌色/文案按原样保留，误报用 `--audit-aesthetic` 记录。

- **禁 Tailwind 与紫蓝渐变**：禁 `#0F172A`/`#1E293B`/`#EA580C` 及 `#6366F1→#A855F7`。用 7 套内置 OKLCH 色板（`warm-editorial`/`botanical-night`/`ink-studio`/`celadon-craft`/`cobalt-press`/`burgundy-folio`/`obsidian-brass`），或用 `scripts/poster_factory.py build --reference-image <图> --with-studio` / `scripts/extract_palette.py` 抽色并在 `scripts/poster_studio.py` 微调回灌。
- **排版与同心圆角**：选 `editorial-tech`/`poster-bold`/`literary`/`academic`；启用 `font-kerning: normal`、`text-wrap: balance`、`.num` 等宽数字与 $R_{\text{inner}}=\max(0, R_{\text{outer}}-\text{padding})$。
- **反 AI 味红线**：禁 Emoji 刷屏、假名/假公司（`Sarah Chen`/`Acme Corp`）、`DEMO`/`TODO`/工具版本号残留及文字墙（非学术单块 ≤160 字、全幅 ≤420 字；学术加 `--academic`）。

## 生图前交代裁切、留白与分辨率

提示词须写明主题、主体位置、光线、色彩、裁切区与低细节标题区；2K/印刷备高清原图。

素材保存项目内并记录署名来源。

## 排版、灰度分层与交付前核对

价格、日期与文案逐字核对；QR 在终稿尺寸真扫码后才报通过。

用 `scripts/aesthetic_audit.py` 查全彩/灰度分层（`P99-P01 >= 110`）、裁切、WCAG 对比度与毛边；学术图用原始数据重建。

竖/方/长图按各裁切区重排。参考 [Poster Maker](https://github.com/dabodamjan/poster-maker)、[Any2Poster](https://github.com/Any2Poster/Any2Poster)。
