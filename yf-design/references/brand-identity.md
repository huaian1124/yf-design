# 品牌视觉、五变体 Logo 套件、出版级 VI 规范书、ISO QR 码与离线审阅看板（v4.6.0）

融合原 `design` 的 Logo（55+ 风格）/ CIP（50+ 交付物）/ SVG Icon（15+ 风格）/ Banner 知识库与 `yf-design` 的零 Tailwind OKLCH 色彩引擎。

## 工作流

1. **品牌检索与设计简报**：先用 `scripts/brand_kit.py brief` 或 `search` 匹配行业、风格与关键交付物，同时生成零 Tailwind 的十阶品牌色板与微染中性灰。
2. **零 API 五变体矢量 Logo 套件与出版级 VI 规范书（`scripts/brand_guide.py` / `yf_design.py brand-guide`）**：
   - `suite` 零外网基于 OKLCH 对比度锁死生成 **6 份可编辑矢量 SVG**（动态宽横版主标、竖版堆叠、1:1 纯图标、单色深墨版、纯白反白版、`x` 单位安全边距网格规范图）、`tokens.css` 与 Playwright 无损光栅化透明 RGBA PNG（`@2x` 横/竖标、`512×512` Icon、`64×64` Favicon、`1200×630` OG 社交卡片）；单个矢量仍可用 `brand_kit.py generate-svg`。
   - `guidelines` 同步产出**离线双模式交互 VI 规范书 HTML**（过 `ui_audit --render` 0 Error/0 Warning）与 **A4 分页打印 PDF**，涵盖 5 变体展示、4 项可视化误用禁区、HEX/RGB/OKLCH/CMYK 四色色卡、WCAG 对比度实测矩阵、6 级字阶及 6 大零 API 商业样机（名片/工牌/信笺/PPT/社媒/App 图标族）。
3. **零依赖 ISO/IEC 18004 矢量 QR Code SVG（Version 1–10）**：用 `brand_kit.py generate-qr`（底层 `scripts/qr_svg.py`）纯标准库生成 Version 1–10、EC `L`/`M`（V10-L 最高 271 字节、V10-M 最高 213 字节，内置 Group 1+2 混合块交错、V10 16-bit 字符计数与 18-bit BCH Version Information）、紧凑单 `<path>` 且带 `quiet_zone >= 4` 静区的矢量二维码；默认绑定 OKLCH 色板并校验 WCAG 对比度，深色极性色板自动切换浅底深码或输出 `inverted_warning`。
4. **AI Logo、CIP 样机与离线交互式交付审阅看板**：AI 生成 Logo 始终要求纯白底（`#FFFFFF`）、居中留白 20%、无样机透视；多产物项目交付前用 `scripts/review_board.py` 递归归档文档/视觉/页面/审计 JSON（自动抽 `PASS`/`WARN`/`FAIL` 徽章），生成零外部 CDN、浅/深双模式、全彩/灰度一键切换与 `<dialog>` 灯箱的单文件离线 `review.html`（亦可用 `brand_kit.py gallery` 生成轻量品牌画廊）。
5. **SVG 图标与多平台 Banner**：图标固定 `viewBox="0 0 24 24"`、统一 2px 描边；Banner 先定画幅与安全区（核心信息居于中心 70–80%，单主 CTA），可直接用 `scripts/poster_factory.py build --template social-cover --platforms wechat,xiaohongshu,github`（同源复用 `BANNER_PRESETS` 并支持内联几何品牌 SVG 与 QR 码）或 `scripts/poster.py --sizes ... --scale 2 --strict-aesthetic` 批量输出 2K PNG/PSD。

## 常用命令

```powershell
# 检索风格与生成品牌完整视觉简报
python -X utf8 "<技能目录>/scripts/brand_kit.py" search logo-style "minimalist tech"
python -X utf8 "<技能目录>/scripts/brand_kit.py" brief "生物科技实验室 品牌识别" --brand "BioPulse" --palette celadon-craft --out brand-brief.json

# 零外部 API 生成五变体 Logo 套件（SVG + 透明 PNG + OG 卡片）与出版级品牌 VI 规范书（HTML + 分页 PDF）
python -X utf8 "<技能目录>/scripts/brand_guide.py" suite --brand "青瓷智造" --subtitle "CELADON LAB" --style hexagon --palette celadon-craft --out-dir dist/brand-suite
python -X utf8 "<技能目录>/scripts/brand_guide.py" guidelines --brand "青瓷智造" --subtitle "CELADON LAB" --tagline "让科研与设计以同一套秩序呼吸" --palette celadon-craft --out-dir dist/brand-vi

# 零外部 API 生成单枚可编辑 OKLCH 几何品牌 SVG（横排字标 / 纯图标）
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-svg --brand "青瓷工坊" --subtitle "东方极简设计" --style hexagon --palette celadon-craft --out brand-logo.svg
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-svg --brand "青瓷工坊" --style diamond --palette celadon-craft --icon-only --out brand-icon.svg

# 零外部依赖生成 ISO V1–V10 矢量 QR Code SVG（支持超长 URL/UTF-8 中文与 OKLCH 对比度保护）
python -X utf8 "<技能目录>/scripts/brand_kit.py" generate-qr "https://github.com/huaian1124/yf-design" --palette warm-editorial --ec M --out qr.svg

# 一键扫描项目目录生成单文件离线双模式交付审阅看板（含分类筛选、灰度预览与灯箱）
python -X utf8 "<技能目录>/scripts/review_board.py" ./project-dist --out ./project-dist/review.html --title "品牌与出版交付审阅" --palette warm-editorial --json

# 生成提示词规范（或配置 GEMINI_API_KEY 直出）与打包品牌画廊
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode logo --brand "BioPulse" --style minimalist --prompt "叶脉与脉冲几何融合徽标" --palette celadon-craft --brief-only
python -X utf8 "<技能目录>/scripts/brand_kit.py" gallery --brand "BioPulse" --images ./brand-assets --out ./brand-gallery.html --palette celadon-craft
```
