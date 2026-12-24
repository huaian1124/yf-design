# 专业 Excel（XLSX）表格与学术三线表规范

## 核心原则

- **真实公式优先，严禁硬编码计算值**：合计、均值、标准差、同比增长等汇总行必须写入原生 Excel 公式（`=SUM(...)`、`=AVERAGE(...)`、`=STDEV.S(...)`），禁止用 Python 算好死数覆盖。
- **OKLCH 柔和配色与数字排版**：表头使用 `palette.py` 的零 Tailwind 强调色（如 `academic-paper` `#1F4E79` 或 `finance-ink` `#1B4D3E`）配纯白加粗字体；数据区轻斑马纹；所有数值列右对齐并配置标准千分位/小数位/百分比格式（`#,##0.00`、`0.0%`）。
- **中文双宽列宽与打印友好**：列宽按 East Asian Wide 字符双倍估算并加留白余量，彻底避免 `###` 截断；自动冻结表头行、配置 A4 自适应一页宽打印，并支持嵌入原生 Excel 柱状/折线图。
- **同源多端学术三线表**：同一份 JSON 或 CSV 数据可直接导出为 LaTeX `booktabs`（`\toprule`/`\midrule`/`\bottomrule`，无竖线）、Markdown 或 HTML 三线表，消除论文多稿数据不一致。

## 命令示例

```powershell
# 1. 从 JSON 或 CSV 生成带动态汇总公式、原生图表与打印设置的 .xlsx，并自动审计公式错误
python -X utf8 "<技能目录>/scripts/table_builder.py" xlsx data.json --out dist/metrics.xlsx --palette finance-ink

# 2. 审计已有 .xlsx 是否存在 #REF! / #DIV/0! / #VALUE! / #NAME? 等错误
python -X utf8 "<技能目录>/scripts/table_builder.py" audit dist/metrics.xlsx

# 3. 同源导出学术三线表（latex / markdown / html）
python -X utf8 "<技能目录>/scripts/table_builder.py" booktabs data.json --format latex --caption "表 1 消融实验结果" --label "tab:ablation" --out dist/tab1.tex
python -X utf8 "<技能目录>/scripts/table_builder.py" booktabs data.csv --format markdown
```
