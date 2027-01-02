# 初始化与运行环境

纯标准库直跑：`palette.py`、`ui_audit.py`、`brand_kit.py`、`poster.py --formats html`、`latex_builder.py generate/lint`、`table_builder.py booktabs`。

重渲染/PSD/抠图/Office/TeX 按需运行 `setup_runtime.py`（环境建在 `<项目>/.yf-design-runtime`）：

| 模式（`--mode`） | 安装内容 | 适用能力 |
| --- | --- | --- |
| `poster` | `playwright` + Chromium + `psd-tools` | 海报 2K PNG/JPG/PDF/分层 PSD、出版级 PDF 渲染 |
| `office` | `python-docx`、`openpyxl`、`PyMuPDF`、`reportlab`、`matplotlib`、`numpy`、`scipy`、`networkx`、`Pillow` | DOCX、XLSX、PDF、科研图与统计、架构图、抽色审计 |
| `psd` | `psd-tools`、`opencv-python-headless` | 已有蒙版的位图转分层 PSD |
| `cutout` | 上项 + `rembg[cpu]`（或免装 `rembg`，复用 `onnxruntime` + `download-model`） | 自动抠图转 PSD |
| `latex` | 单文件 `tectonic` 二进制（写入 `.yf-design-runtime/bin/`） | 轻量本地 LaTeX 真编译 PDF（无需安装完整 TeX Live） |
| `ai` | `google-genai`、`Pillow` | 通过 `GEMINI_API_KEY` 命令行直出 AI 图像、Logo、CIP 与 SVG 图标 |
| `all` | 上述全部 Python 依赖（不含 `latex` / `ai`） | 全功能离线视觉与文档出版工作流 |

## 命令示例

```powershell
# 按需初始化（可加 --system-site-packages 复用本机依赖）
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode office
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode poster
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --mode latex

# 只读环境与能力就绪自检（可加 --task ui|psd|office）
python -X utf8 "<技能目录>/scripts/setup_runtime.py" . --doctor --json

# 核查海报与浏览器渲染环境
.yf-design-runtime\Scripts\python.exe -X utf8 "<技能目录>/scripts/poster.py" --doctor
```
