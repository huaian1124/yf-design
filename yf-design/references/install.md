# 初始化与运行环境（v5.20.0）

纯标准库即可运行：OKLCH 策展色板（`palette.py`）、UI 静态审美审计（`ui_audit.py`）、品牌知识库检索（`brand_kit.py`）、离线 HTML 海报编译（`poster.py --formats html`）、LaTeX 生成与静态校验（`latex_builder.py generate/lint`）与三线表导出（`table_builder.py booktabs`）。

需要渲染高清 PNG/PDF、分层 PSD、自动抠图、DOCX/XLSX/科研配图或本地 TeX 编译时，按需在项目目录运行 `setup_runtime.py`（环境建在 `<项目>/.yf-design-runtime`）：

| 模式（`--mode`） | 安装内容 | 适用能力 |
| --- | --- | --- |
| `poster` | `playwright` + Chromium + `psd-tools` | 海报 2K PNG/JPG/PDF/分层 PSD、出版级 PDF 渲染 |
| `office` | `python-docx`、`openpyxl`、`PyMuPDF`、`reportlab`、`matplotlib`、`numpy`、`scipy`、`networkx`、`Pillow` | 论文 DOCX、XLSX 动态公式表格、PDF 拆合与真罗马页码重印、22 类全科科研图与统计检验、Sugiyama 分层架构图、参考图抽色与灰度审计 |
| `psd` | `psd-tools`、`opencv-python-headless` | 已有蒙版的位图转分层 PSD |
| `cutout` | `psd-tools`、`opencv-python-headless`、`rembg[cpu]` + BiRefNet 模型（也可免装 `rembg`，直接复用 `onnxruntime` + `image_to_psd.py download-model`） | PNG/JPG 自动深度学习抠主体转分层 PSD |
| `latex` | 单文件 `tectonic` 二进制（写入 `.yf-design-runtime/bin/`） | 轻量本地 LaTeX 真编译 PDF（无需安装完整 TeX Live） |
| `ai` | `google-genai`、`Pillow` | 通过 `GEMINI_API_KEY` 命令行直出 AI 图像、Logo、CIP 与 SVG 图标 |
| `all` | 上述全部 Python 依赖（不含 `latex` / `ai`） | 全功能离线视觉与文档出版工作流 |

## 命令示例

```powershell
# 按需初始化项目内运行环境（若本机 Python 已预装依赖，可加 --system-site-packages 极速复用）
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode office
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode poster
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode latex

# 一键只读环境与能力就绪自检（返回版本号、16 项能力矩阵、TECTONIC_CACHE_DIR 缓存态与密钥布尔状态）
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --doctor --json

# 核查海报与浏览器渲染环境
.yf-design-runtime\Scripts\python.exe -X utf8 "<技能目录>/scripts/poster.py" --doctor
```
