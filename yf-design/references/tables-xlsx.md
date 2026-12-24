# 专业 Excel（XLSX）表格与学术三线表规范（v3.3.0）

## 核心原则

- **原生公式与跨表引用**：合计、均值、标准差等汇总写入原生 Excel 公式（`=SUM(...)`、`=AVERAGE(...)`），支持多 Sheet 跨表引用（`='明细'!B2`）；`audit` 自动校验引用表名存在性与 `#REF!`/`#DIV/0!`/`#VALUE!`/`#NAME?` 错误。
- **OKLCH 柔和配色、条件格式与数据验证**：零 Tailwind 表头填充、斑马纹、`color_scale_cols` 柔和三色阶热力条、`validations` 下拉选项，中文双宽自动列宽、冻结表头与 A4 自适应一页宽打印。
- **LibreOffice 打印视觉与求值审计（`--visual-audit`）**：经 LibreOffice 真实求值并渲染 PDF/逐页 PNG，自动核查 `###` 列宽截断与公式运行期求值报错。
- **同源多端三线表**：同一份 JSON/CSV 直接导出 LaTeX `booktabs`（无竖线）、Markdown 或 HTML 三线表。

## 常用命令

```powershell
python -X utf8 "<技能目录>/scripts/table_builder.py" xlsx data.json --out dist/metrics.xlsx --palette finance-ink --visual-audit
python -X utf8 "<技能目录>/scripts/table_builder.py" audit dist/metrics.xlsx --visual
python -X utf8 "<技能目录>/scripts/table_builder.py" booktabs data.json --format latex --caption "表 1 消融实验结果" --out dist/tab1.tex
```
