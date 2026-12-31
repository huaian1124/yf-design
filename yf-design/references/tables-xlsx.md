# 专业 Excel（XLSX）表格、三线表与原始数据一键智能成图规范（v5.4.0）

## 一、专业 Excel（XLSX）与三线表（`scripts/table_builder.py`）

- **原生公式与跨表引用**：合计、均值、标准差等汇总写入原生 Excel 公式（`=SUM(...)`、`=AVERAGE(...)`），支持多 Sheet 跨表引用（`='明细'!B2`）；`audit` 自动校验引用表名存在性与 `#REF!`/`#DIV/0!`/`#VALUE!`/`#NAME?` 错误。
- **两级分组表头（`header_groups`）**：支持 `[{"label": "", "span": 1}, {"label": "精度指标", "span": 2}, ...]`（强制校验 `sum(span) == len(headers)`）；XLSX 自动在子表头上方插入合并分组行并冻结子表头下方，LaTeX 输出 `\multicolumn` + `\cmidrule(lr)`，HTML 输出 `<th colspan>`，Markdown 自动拼接 `分组 / 列名`。
- **OKLCH 柔和配色、条件格式与数据验证**：零 Tailwind 表头填充、斑马纹、`color_scale_cols` 柔和三色阶热力条、`validations` 下拉选项，中文双宽自动列宽、冻结表头与 A4 自适应一页宽打印。
- **LibreOffice 打印视觉与求值审计（`--visual-audit`）**：经 LibreOffice 真实求值并渲染 PDF/逐页 PNG，自动核查 `###` 列宽截断与公式运行期求值报错。
- **同源多端、`.xlsx` 反向抽取三线表与实验主表（`benchmark`）**：同一份 JSON/CSV 或已有 `.xlsx` 工作表（双读缓存值 + 未缓存公式回退，自动剥离空行列与标题合并行）直接导出 LaTeX `booktabs`（无竖线）、Markdown 或 HTML 三线表；支持 **`benchmark` 顶刊实验主表**（最优加粗、次优下划线与分组表头对齐）与 **Table 1 RCT-SMD**（基线特征连续/分类分流与标准化均数差 SMD）。

## 二、原始 CSV/Excel 智能推断成图与存量 Word 丑图无损替换（`scripts/data_to_chart.py` / `yf_design.py from-data`）

- **零手写 JSON 一键智能出图**：`inspect` 自动以 `utf-8-sig`/`utf-8`/`gb18030`/`gbk` 安全读取 `.csv`/`.tsv`/`.xlsx`（多 Sheet 支持），识别 `time`/`category`/`group`/`survival_time`+`survival_event`/`waterfall_kind`/`numeric` 列语义与单位（`%`、`亿元` 等），输出 Top-3 图型推荐；`render` 根据数据结构自动路由至商业数据新闻引擎（`viz_editorial.py`：`story_line`/`bar_ranked`/`waterfall`/`dumbbell_delta`/`slope_story`）或顶刊科研引擎（`figure_chart.py` + `stats_engine.py`：`raincloud`/`box` 自动算 p 值标星号、`kaplan_meier` 生存曲线+风险表、`scatter` 回归），零 WPS/Excel 廉价感。
- **存量 Word `.docx` 原生 `<c:chart>` 无损高清替换（`upgrade-docx`）**：自动解析旧文档内嵌 OOXML `word/charts/chart*.xml`（及关联 `word/embeddings/*.xlsx`）或使用 `--data-map 1=a.csv` 外部数据源，以 FT/Economist/McKinsey 商业 SVG 引擎重绘为 3x（300 DPI）无白边高清图原位替换，100% 保留原有标题、正文、表格与样式，严格禁止覆盖原稿（强制指定新 `--out`），可选 `--assets-dir` 同步留存高清 PNG 与可编辑矢量 SVG。
- **存量 Excel `.xlsx` 原生丑图无损升级（`upgrade-xlsx`）**：解析 `.xlsx` 原生 `xl/charts/chart*.xml` 并自动还原 `<c:f>` 单元格公式范围真值，以 FT/Economist/McKinsey 引擎 3x 重绘高清图并输出无损新 `.xlsx`（`--mode sheet` 新建「出版级图表」汇总页或 `--mode inplace` 原位替换，默认剥离旧丑原生图并 100% 保留全部源工作表数值与公式，严禁覆盖原稿）。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/table_builder.py" xlsx data.json --out dist/metrics.xlsx --palette finance-ink --visual-audit
python -X utf8 "<技能目录>/scripts/table_builder.py" audit dist/metrics.xlsx --visual
python -X utf8 "<技能目录>/scripts/table_builder.py" booktabs data.json --format latex --caption "表 1 消融实验结果" --out dist/tab1.tex
python -X utf8 "<技能目录>/scripts/table_builder.py" xlsx-to-booktabs dist/metrics.xlsx --sheet "实验指标汇总" --format latex --out dist/tab1.tex
python -X utf8 "<技能目录>/scripts/table_builder.py" benchmark exp_results.json --format latex --out dist/tab_benchmark.tex
python -X utf8 "<技能目录>/scripts/stats_engine.py" table1 cohort.csv --group-col arm --out-dir dist/table1 --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" inspect sales.xlsx --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" render sales.xlsx --out dist/fig_sales --style ft --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" upgrade-docx old_report.docx --out dist/new_report.docx --style economist --assets-dir dist/charts --json
python -X utf8 "<技能目录>/scripts/data_to_chart.py" upgrade-xlsx old_book.xlsx --out dist/new_book.xlsx --style economist --mode sheet --assets-dir dist/xlsx_charts --json
```
