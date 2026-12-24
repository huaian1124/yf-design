# yf-design v3.3.0

统一视觉设计与学术文档出版 Agent Skill —— 将 **`yf-image v2.1.0`**、**`yf-aesthetic v1.4.0`**、品牌设计体系（Logo / CIP / SVG Icon / Banner）与完整 **学术论文排版 / Markdown 单源多端编译 / DOCX（原生 OMML 公式 + 模板 + 修订 + LibreOffice 视觉审计）/ XLSX（跨表公式 + 条件格式 + 打印视觉审计）/ 出版级 PDF / LaTeX 5 套模板真编译与日志诊断 / 高阶科研配图与矢量架构图** 整合于同一套零 Tailwind OKLCH 审美内核之下。

## 核心能力矩阵

| 能力域 | 核心脚本 | 主要交付物与门禁 |
| --- | --- | --- |
| **共享审美内核** | `scripts/palette.py`、`extract_palette.py`、`aesthetic_audit.py` | 7 套策展 + 3 套学术零 Tailwind OKLCH 色板、50–900 十阶色阶、深浅语义令牌、WCAG 不舍入对比度、参考图抽色、灰度对照图 |
| **UI 静态 + 渲染态双层审计** | `scripts/ui_audit.py` + `references/ui-aesthetic.md` | 完整保留 `yf-aesthetic v1.4.0` 16 条门禁；`--render` 实测 1440px/320px 重排、200% 字体缩放、合成背景 WCAG 对比度、24×24 触控区、Tab 焦点与灰度图 |
| **海报 / 2K 图 / 分层 PSD** | `scripts/poster.py`、`psd_export.py`、`image_to_psd.py` | 完整同步 `yf-image v2.1.0` 离线改字 HTML 保色保字体、`--scale 2` 真 2K PNG/PSD、`--strict-aesthetic`、位图抠图与 16 位蒙版 |
| **品牌 / Logo / CIP / 生图** | `scripts/brand_kit.py`、`image_gen.py` | BM25 检索、品牌简报、离线 HTML 画廊、反 AI 味提示词包与 Gemini API 直出 |
| **科研配图与矢量架构图** | `scripts/figure_chart.py` | 300/600 DPI PNG + 矢量 SVG/PDF：折线（误差棒/置信区间带/双 Y 轴）、柱状、箱线、小提琴、散点、热力图、统计显著性支架（`*`/`**`/`***`）与矢量方法流程图 |
| **Markdown 单源多端 + DOCX** | `scripts/paper_ingest.py`、`docx_builder.py` | 一份 Markdown 同步编排 DOCX + LaTeX + PDF；原生 Word 可编辑 `<m:oMath>` 公式、双字体 XML 绑定、三线表、模板套用、`w:del/w:ins` 原生修订与 LibreOffice 视觉审计 |
| **XLSX 动态表格与三线表** | `scripts/table_builder.py` | 原生/跨 Sheet 公式、OKLCH 条件格式色阶、数据验证下拉、原生图表、LibreOffice 渲染 `###`/公式报错核查 + 同源导出 LaTeX `booktabs`/MD/HTML |
| **出版级 PDF** | `scripts/pdf_builder.py` | 单/双栏 HTML/CSS Paged Media → Playwright 印刷 PDF、PyMuPDF 合并/拆分/逐页转图/空白页核查 + 灰度层次审计 |
| **LaTeX 5 套模板与日志门禁** | `scripts/latex_builder.py` | `cn-article` / `cn-thesis`（封面+双摘要+目录）/ `ieee` / `acm` / `arxiv`；静态 Linter + Tectonic/XeLaTeX 真编译（自动透传系统代理）+ `.log` 溢出/未定义引用诊断 + HTML-PDF 兜底 |
| **一键验收发布流水线** | `tools/release.py` | 上下文体积门禁（`SKILL.md <= 60` 行）→ 全量测试 → 打包 `yf-design.zip` + `SHA256SUMS` → 同步多端 → 自动推送 GitHub Release |

## 测试与一键发布

```powershell
# 运行全量自动化与真编译/渲染验收套件
.yf-design-runtime\Scripts\python.exe -X utf8 tests\run_all.py

# 一键验收、打包、同步本机多端并发布 GitHub Release
.yf-design-runtime\Scripts\python.exe -X utf8 tools\release.py --version 3.3.0 --sync --publish
```
