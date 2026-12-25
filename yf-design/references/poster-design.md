# 视觉和文案（v4.1.0）

## 把信息和主视觉分开

- 用户已有商品照、商标、人物照或批准的图像时，以这些材料为准。把大小、裁切、安全区和遮挡写清，同意重画后才替换必须保留的外观。
- 主信息尽量是一条标题、一组凭据和一个行动入口。活动版突出时间与地点，招募版突出对象与期限，宣传版突出用户确认的卖点和价格。学术版先安排结果图、关键结论、方法和证据出处。
- 风格对比要改变信息的组织方式。例如用大幅照片营造现场感，或用纯色排版强调标题和时间。用户指定版式时围绕该版式做调整。

## 策展配色、字体与反 AI 味纪律

以下偏好用于无明确品牌约束的新稿。已确认的品牌色、人名和版本文案按原样保留，遇到误报用 --audit-aesthetic 记录原因，单独复核可读性。

- **去 Tailwind 与 AI 紫蓝默认风**：禁止直接照搬 Tailwind `slate/gray/orange/indigo` 原值（如 `#0F172A`、`#1E293B`、`#EA580C`）和紫蓝科技渐变（`#6366F1→#A855F7`）。选用 7 套内置零 Tailwind 策展色板之一（`warm-editorial` / `botanical-night` / `ink-studio` / `celadon-craft` / `cobalt-press` / `burgundy-folio` / `obsidian-brass`），或直接用 `scripts/poster_factory.py build --reference-image <参考图> --with-studio` / `scripts/extract_palette.py` 从标杆图自动抽取零 Tailwind 视觉 DNA 并在 `scripts/poster_studio.py` 离线工作台实时微调回灌，由 OKLCH 引擎自动生成微染中性灰与随境染色柔影（`--shadow-soft` / `--shadow-elevated`，淘汰死黑脏影）。
- **出版级三轨排版与同心圆角**：推荐使用 `editorial-tech` / `poster-bold` / `literary` / `academic` 字体预设；引擎自动启用 `font-kerning: normal`、`text-wrap: balance` 与 `.num` 等宽表格数字；嵌套卡片、图窗与二维码外框遵循**同心圆角法则** $R_{\text{inner}} = \max(0, R_{\text{outer}} - \text{padding})$（内置 `.r-concentric-wrap` / `.r-concentric-inner`），消除四角月牙缝。
- **反 AI 味红线**：禁 Emoji 装饰刷屏（`🚀💡🎯🔥✨`）、禁 AI 模板假名/假公司（`Sarah Chen` / `Marcus Chen` / `Acme Corp` / `某某科技`）、禁封面或角标残留工具名/版本号/`DEMO`/`TODO`、禁非学术海报大段文字墙（普通海报单块 `<=160` 字、全幅 `<=420` 字；学术海报加 `--academic`）。

## 生图前交代裁切、留白与分辨率

在提示词中说明主题、主体位置、必要细节、光线、主要色彩、参考图的用途和最终裁切区域。例如活动海报可要求「夜间温室中的单朵白花，居中略偏右，保留花瓣和露珠，深绿背景，无文案、无水印，画面将裁成横向图窗」。为要叠放标题的位置明确要求稳定的底色或低细节区；需要 2K 印刷或 `--scale 2` 输出时，优先准备高分辨率原图避免放大发虚。

用工作台当前可用的生图工具选择或编辑素材。需要改一处时写清改动和要保留的元素。缺少生图工具时优先使用用户素材、许可明确的公开图或可控的几何版式。将已选素材保存在项目内，记录需要署名的来源。

## 排版、灰度分层与交付前核对

海报文案用真实文本。价格、截止日期、报名步骤和正式品牌文字按用户材料逐字核对。二维码用已确认的目标生成，完整保留边缘留白和高对比度，到终稿尺寸再扫码核验。只有实际扫码后才报告扫码通过。

先按目标使用大小看信息顺序，再用 `scripts/aesthetic_audit.py` 输出**全彩 + 黑白灰度对照图**检查黑白明度分层（`P99 - P01 >= 110`）与视觉重心，最后放大检查字形、溢出、裁切、WCAG 文字对比度和图像毛边。学术图表用原始数据重建，图注、样本量与单位能对应到原资料。

竖图、方图和长图可共享主题与素材，版面要按各个裁切区域改。先安排标题和必读信息，再决定主体的可见区域。排版参考 [Poster Maker](https://github.com/dabodamjan/poster-maker) 与 [Any2Poster](https://github.com/Any2Poster/Any2Poster) 的 HTML 排版和浏览器渲染思路。
