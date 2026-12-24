# 构建与导出（v3.7.0）

## 海报 5 模板工厂与准备源稿

除手写源稿外，可直接用 `scripts/poster_factory.py` 一键生成 5 套零 Tailwind 响应式模板（`event-poster`、`academic-poster`、`product-launch`、`social-cover`、`recruit-poster`），自动内联 `brand_kit.py` 几何品牌 SVG 与 `qr_svg.py` 矢量二维码、挂载 `data-yf-layer` / `data-yf-edit`，并支持 `--platforms wechat,xiaohongshu,github` 单次 Chromium 批量渲染多平台社媒封面。手写项目时维护 `poster.html` 和 `assets/`，可从 [starter.html](../assets/starter.html) 起步；把唯一根元素标为 `data-yf-poster`，可选附加 `data-yf-palette` 与 `data-yf-font`，可改字文本标为 `data-yf-edit="字段名"`，引擎自动注入光学排版、三轨字体与同心圆角 Tokens（`--r-outer`/`--r-inner`、`.num`、`.opt-list`）。

离线源稿的 href 和 xlink:href 仅允许页内片段。theme.json 的 bg、ink、accent 使用三位或六位十六进制颜色，polarity 限 light 或 dark。输出、报告、素材与源稿分开存放，已有同名成品会被替换。仅处理已检查的静态源稿，勿把构建脚本当成通用 HTML 清洗工具。

输出 HTML 内嵌本地图片和字体，在桌面浏览器打开后可以点「改文字」并点选字段。点「保存改稿 HTML」会下载独立源稿。把下载的 HTML 用作下一次导出的输入。v2.1.0 起，用命令行选择的配色与字体会随 HTML 保留。重建无需原始主题文件，不写入主题标题、参考图文件名或路径。直接修改模板默认值时，请用未导出的源稿，或明确用参数替换已保存设置。

- 换尺寸时只传 --size。要换字体可单独传 --font-style，颜色不变。传 --palette 可换整套色板，保留原字体。
- 新传入的 --theme 替换已保存的主题。主题内明确的颜色优先于预设颜色，未指定项可沿用模板默认值。--font-style 优先于主题的 font_style。
- 旧 HTML 如果没有保存设置，请重新传入原先的色板、主题与字体。跨机器显示仍取决于可用字体。

## 命令示例

Windows 可以把 `python` 换为虚拟环境的 `Scripts/python.exe`，`<技能目录>` 指当前已加载的 `SKILL.md` 所在位置。

```powershell
# 0. 海报 5 模板工厂与一键多平台社媒封面（复用单次 Chromium 与灰度门禁）
python -X utf8 "<技能目录>/scripts/poster_factory.py" list
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template event-poster --title "秩序与留白" --qr-url "https://example.org" --brand "青瓷工坊" --out-dir dist --strict-aesthetic --audit-grayscale
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template social-cover --platforms wechat,xiaohongshu,github --out-dir dist-social --strict-aesthetic --audit-grayscale

# 1. 环境自检与参考图视觉 DNA 抽色（可选，零 Tailwind 输出 theme.json）
python -X utf8 "<技能目录>/scripts/poster.py" --doctor
python -X utf8 "<技能目录>/scripts/extract_palette.py" "参考图.jpg" --out "theme.json" --compact

# 2. 常规与 2K 超清导出（--scale 2 无损翻倍物理像素，兼容 PNG/JPG/分层 PSD）
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 1080x1350 --scale 2 --formats html,png,psd --strict-aesthetic --json
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 2k-portrait --palette warm-editorial --formats html,png,jpg --audit-aesthetic --json
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size a4 --theme "theme.json" --formats pdf
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --sizes 1080x1350,1080x1080 --formats html,png --audit-aesthetic --json

# 3. 去色黑白灰度分层审计与全彩/灰度并排对照图
python -X utf8 "<技能目录>/scripts/aesthetic_audit.py" "dist" --compact
```

支持尺寸别名：`2k-portrait`（`1620x2160`）、`2k-square`（`2048x2048`）、`2k-landscape`（`2560x1440`）、`a4`（`210x297mm`）、`a3`（`297x420mm`）。PNG、JPG 与 PSD 使用像素尺寸，PDF 可用毫米指定页面。输出到源稿旁的 `dist/`，使用 `--out-dir` 可指定目录。同一份响应式源稿用逗号分隔的 `--sizes` 复用 Chromium 进程，每个尺寸独立验收和写入。

## 分层 PSD

需要独立移动的对象或组放在画布的直接子元素，用 `data-yf-layer="主标题"` 取名。背景可放画布自身，照片、标题、活动信息和标识各自单独放置。导出时从同一个视口逐层捕获并支持 `--scale`（如 `2×` 真 2K 分层 PSD 同步换算局部裁剪坐标与原点），检查重新叠合结果。混合模式、跨层遮罩和叠在其他内容之上的根元素伪元素可能改变层叠效果，遇到叠合差异时把依赖彼此的元素组成同一图层再测。

PSD 中各层为独立像素图层，可分别移动、隐藏和调整透明度。改文字内容从 HTML 操作后再重导 PSD。导出和读取用 [psd-tools](https://github.com/psd-tools/psd-tools)，图片与 PDF 由 [Playwright](https://playwright.dev/python/docs/screenshots) 渲染。

## 机器验收与反 AI 味门禁

导出加 `--json` 会输出产物路径、尺寸、问题定位、审美审计结果和 PSD 图层信息。加 `--audit-aesthetic` 输出反 AI 味与像素级 WCAG 对比度审计；加 `--strict-aesthetic` 将 Tailwind 原值、工具痕迹、AI 假名与 WCAG 低对比度升级为阻断错误（退出码 `1`）；学术海报加 `--academic` 放宽文字墙字数上限。

### broken-image
按字段或替代文字找图片，核对相对路径、格式与图片是否损坏。

### text-outside
用报告的 `bbox` 定位文字。检查画布定位、字体回退、换行和容器裁切。

### hidden-text
核对相应 `data-yf-edit` 的可见文本与所在容器显示状态。

### canvas-size
核对目标宽高和画布节点的 CSS。打印用毫米尺寸，PSD 用像素尺寸。

### tailwind-default-palette
命中至少三种内置的 Tailwind 原值色。复核品牌要求，必要时用 --palette 或主图抽色替换。

### ai-purple-gradient
命中至少两种内置紫蓝色。这只是配色提醒，不能据此断定使用了渐变或生成工具。

### low-contrast-text
检查 data-yf-edit 的纯文本行框，临时隐藏文字后每行采样 12×3 个背景点。按字色、Alpha 与祖先透明度估算前景，取最低比值，按 [WCAG 文字对比度](https://www.w3.org/WAI/WCAG22/Understanding/contrast-minimum.html) 阈值直接比较，普通文字为 4.5:1，大字为 3:1。检查报告的 contrast_fields 数量。无标记文字、图片内文字、渐变字、阴影、混合模式、复杂透明组和采样间隙需另验。报告通过不能证明整图合规。

### tool-or-demo-leak
确认工具名、版本号或 DEMO 是否是正式文案，清理模板残留。

### ai-cliche-names
对照确认过的姓名、公司名，避免误删真实信息。

### emoji-spam
出现三枚以上匹配符号时检查是否影响阅读。

### wall-of-text
精简层级。学术稿可用 --academic 放宽长度限制。

### low-res-image
图片原宽不足导出物理宽度的 85% 时检查清晰度，必要时更换高分辨率原图。

### export-error
先看报告的具体信息。核对输入、输出目录权限、浏览器及 PSD 依赖。叠合差异较大时把依赖彼此的视觉归到同一层。
