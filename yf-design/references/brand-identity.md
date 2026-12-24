# 品牌视觉、Logo、CIP 样机、SVG 图标与多平台 Banner 规范

融合原 `design` 的 Logo（55+ 风格）/ CIP（50+ 交付物）/ SVG Icon（15+ 风格）/ Banner 知识库与 `yf-design` 的零 Tailwind OKLCH 色彩引擎。

## 工作流

1. **品牌检索与设计简报**：先用 `scripts/brand_kit.py brief` 或 `search` 匹配行业、风格与关键交付物，同时生成零 Tailwind 的十阶品牌色板与微染中性灰。
2. **Logo 设计**：始终要求纯白底（`#FFFFFF`）、居中留白 20%、无样机透视、在 24px 缩略图下依然清晰可辨。
3. **CIP 样机套件**：基于已定稿 Logo 生成名片、信纸、手提袋、包装、工牌、门头等现实材质样机，用 `brand_kit.py gallery` 打包离线 HTML 画廊交付审阅。
4. **SVG 图标**：固定 `viewBox="0 0 24 24"`、统一 2px 光学描边、遵循基线与大写字高对齐，不混入位图。
5. **多平台 Banner / 社媒封面**：先定画幅与安全区（核心信息居于中心 70–80%，单 Banner 最多 1 个主 CTA），再用 `scripts/poster.py --sizes ... --scale 2 --strict-aesthetic` 批量渲染可编辑 HTML 与 2K PNG/PSD。

## 常用命令

```powershell
# 检索 Logo / CIP / Icon 风格与交付物
python -X utf8 "<技能目录>/scripts/brand_kit.py" search logo-style "minimalist tech"
python -X utf8 "<技能目录>/scripts/brand_kit.py" search cip-deliverable "business card packaging"
python -X utf8 "<技能目录>/scripts/brand_kit.py" search icon-style "outlined duotone"

# 生成融合 OKLCH 色板的品牌完整视觉简报
python -X utf8 "<技能目录>/scripts/brand_kit.py" brief "生物科技实验室 品牌识别" --brand "BioPulse" --palette celadon-craft --out brand-brief.json

# 生成提示词规范（交工作台生图工具）或直接调用 Gemini API 生图 / SVG 图标
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode logo --brand "BioPulse" --style minimalist --prompt "叶脉与脉冲几何融合徽标" --palette celadon-craft --brief-only
python -X utf8 "<技能目录>/scripts/image_gen.py" --mode icon --style outlined --prompt "molecular flask" --out flask.svg

# 打包品牌视觉离线交付画廊
python -X utf8 "<技能目录>/scripts/brand_kit.py" gallery --brand "BioPulse" --images ./brand-assets --out ./brand-gallery.html --palette celadon-craft
```
