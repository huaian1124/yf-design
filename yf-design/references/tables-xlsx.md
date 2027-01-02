# Excel 表格、三线表与原始数据智能成图

## 一、专业 Excel（XLSX）与三线表（`scripts/table_builder.py`）

- **原生公式与审计**：汇总写 `=SUM()`/`=AVERAGE()` 及跨表 `='明细'!B2`；`audit` 查表名与 `#REF!`/`#DIV/0!`/`#VALUE!`/`#NAME?`。
- **分组表头**：`header_groups` 校验 `sum(span) == len(headers)`，XLSX 合并冻结、LaTeX `\multicolumn`+`\cmidrule(lr)`、HTML `<th colspan>`、MD 拼接。
- **样式**：OKLCH 配色、斑马纹、`color_scale_cols` 热力条、`validations` 下拉、中文双宽自适应。
- **视觉审计（`--visual-audit`）**：LibreOffice 求值并渲染查 `###` 截断与公式报错。
- **同源多端**：JSON/CSV/`.xlsx` 导出无竖线 `booktabs`/MD/HTML；支持 `benchmark` 主表与 `Table 1 RCT-SMD`。

## 二、原始 CSV/Excel 智能推断成图与存量 Word 丑图无损替换（`scripts/data_to_chart.py` / `yf_design.py from-data`）

- **零 JSON 成图**：`inspect` 兼容 UTF-8/GB18030 读取 `.csv`/`.tsv`/`.xlsx` 并推荐 Top-3 图型；`render` 路由至 `viz_editorial.py` 或 `figure_chart.py`+`stats_engine.py`。
- **Word 旧图替换（`upgrade-docx`）**：解析 `word/charts/chart*.xml` 并 3x 重绘替换，保留全部正文样式；禁覆原稿，必传新 `--out`。
- **Excel 旧图升级（`upgrade-xlsx`）**：解析 `xl/charts/chart*.xml` 还原 `<c:f>` 真值并 3x 重绘（`--mode sheet|inplace`），保留全部数值与公式，禁覆原稿。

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
