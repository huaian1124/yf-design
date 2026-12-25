# 构建、参考图套色、离线调参与导出（v4.1.0）

## 5 模板工厂、参考图一键套色与离线调参闭环

- **5 模板工厂（`scripts/poster_factory.py`）**：一键生成 `event-poster`、`academic-poster`、`product-launch`、`social-cover`、`recruit-poster`，内联 `brand_kit.py` 品牌 SVG 与 `qr_svg.py` 矢量二维码、挂载 `data-yf-layer`/`data-yf-edit`，支持 `--platforms wechat,xiaohongshu,github` 单次 Chromium 批量出图。
- **参考图一键套色与外部主题**：传 `--reference-image <参考图>` 自动调用 `extract_palette.py` 提取 OKLCH 主题并做 WCAG 对比度校正，落盘 `extracted_theme.json` 并透传全链路（HTML/PNG/JPG/PDF/PSD）；或直接传 `--theme <theme.json>` 套用外部主题。
- **单文件离线调参工作台（`scripts/poster_studio.py`）**：`poster_factory.py studio` 或 `build --with-studio` 生成零外链 `poster_studio.html`，支持 5 模板与 6 画幅实时预览、浏览器端拖入参考图 Canvas OKLCH 即时抽色与 WCAG 读数、10 套策展色板、浅/深模式与灰度审阅，以及一键导出 `poster_spec.json` + `theme.json` 回灌 `poster_factory.py build`。
- **手写源稿与样式持久化**：手写项目可从 [starter.html](../assets/starter.html) 起步，唯一根元素标 `data-yf-poster`，可改字字段标 `data-yf-edit="字段名"`；离线 `href`/`xlink:href` 仅允许页内片段，`theme.json` 含 `bg`/`ink`/`accent`（3/6 位 hex）与 `polarity`（`light`/`dark`）。浏览器点「保存改稿 HTML」可下载独立源稿并保留配色与字体；重建时 `--theme` / `--palette` / `--font-style` 按优先级覆盖保存设置。

## 命令示例

```powershell
# 1. 海报工厂：参考图一键套色 + 同步产出离线调参器 + 多平台社媒封面
python -X utf8 "<技能目录>/scripts/poster_factory.py" list
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template event-poster --title "秩序与留白" --reference-image ref.jpg --with-studio --out-dir dist --strict-aesthetic --audit-grayscale
python -X utf8 "<技能目录>/scripts/poster_factory.py" build --template social-cover --spec poster_spec.json --theme theme.json --platforms wechat,xiaohongshu,github --out-dir dist-social --strict-aesthetic
python -X utf8 "<技能目录>/scripts/poster_studio.py" --out dist/poster_studio.html --template event-poster --palette warm-editorial

# 2. 环境自检、参考图抽色与 2K 超清 / 分层 PSD / PDF 导出
python -X utf8 "<技能目录>/scripts/poster.py" --doctor
python -X utf8 "<技能目录>/scripts/extract_palette.py" "参考图.jpg" --out "theme.json" --compact
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 1080x1350 --scale 2 --formats html,png,psd --strict-aesthetic --json
python -X utf8 "<技能目录>/scripts/poster.py" "poster.html" --size 2k-portrait --theme "theme.json" --formats html,png,jpg,pdf --audit-aesthetic --json
python -X utf8 "<技能目录>/scripts/aesthetic_audit.py" "dist" --compact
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
