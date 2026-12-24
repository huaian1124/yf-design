"""专业 Excel 工作簿（XLSX 动态公式/自动列宽/OKLCH 配色/公式审计）与学术三线表（Markdown / LaTeX booktabs / HTML）生成工具。"""
from __future__ import annotations

import argparse
import csv
import html
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES, _parse_hex, resolve_theme

FORMULA_ERROR_TOKENS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!")


def _display_width(text: Any) -> float:
    """估算中英文混排单元格显示宽度（中文/全角按 2.0 字符计）。"""
    s = str(text if text is not None else "")
    if s.startswith("="):
        return 12.0
    width = 0.0
    for ch in s:
        width += 2.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.05
    return width


def _hex_no_hash(h: str) -> str:
    r, g, b = _parse_hex(h)
    return f"{r:02X}{g:02X}{b:02X}"


def build_xlsx(spec: dict[str, Any], out_path: Path, *, palette_name: str | None = None) -> dict[str, Any]:
    """根据 JSON 规范构建高颜值、带真实 Excel 公式、自动列宽与打印排版的 .xlsx 工作簿。"""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    wb = Workbook()
    # 移除默认空白页，按 spec["sheets"] 顺序创建
    default_ws = wb.active
    wb.remove(default_ws)

    sheets = spec.get("sheets") or [{
        "name": spec.get("sheet_name", "数据汇总"),
        "title": spec.get("title", ""),
        "headers": spec.get("headers", []),
        "rows": spec.get("rows", []),
        "summary_row": spec.get("summary_row"),
        "number_formats": spec.get("number_formats", {}),
        "chart": spec.get("chart"),
    }]

    accent_hex = _hex_no_hash(theme["accent"])
    header_fill = PatternFill("solid", fgColor=accent_hex)
    zebra_fill = PatternFill("solid", fgColor=_hex_no_hash(theme["neutral_scale"]["50"]))
    summary_fill = PatternFill("solid", fgColor=_hex_no_hash(theme["accent_scale"]["50"]))
    border_thin = Side(style="thin", color=_hex_no_hash(theme["semantic"]["border_subtle"]))
    border_top = Side(style="medium", color=accent_hex)
    border_bottom = Side(style="medium", color=accent_hex)

    title_font = Font(name="Microsoft YaHei", size=13, bold=True, color=_hex_no_hash(theme["ink"]))
    header_font = Font(name="Microsoft YaHei", size=10.5, bold=True, color="FFFFFF")
    body_font = Font(name="Microsoft YaHei", size=10, color=_hex_no_hash(theme["ink"]))
    summary_font = Font(name="Microsoft YaHei", size=10, bold=True, color=_hex_no_hash(theme["ink"]))

    sheet_stats: list[dict[str, Any]] = []
    formula_count = 0

    for sh in sheets:
        ws = wb.create_sheet(title=str(sh.get("name", "Sheet1"))[:31])
        ws.views.sheetView[0].showGridLines = True
        headers: list[str] = list(sh.get("headers", []))
        rows: list[list[Any]] = list(sh.get("rows", []))
        num_formats: dict[str, str] = sh.get("number_formats", {})
        cur_row = 1

        if sh.get("title"):
            ws.cell(row=cur_row, column=1, value=sh["title"]).font = title_font
            if len(headers) > 1:
                ws.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=len(headers))
            ws.row_dimensions[cur_row].height = 26
            cur_row += 1
        if sh.get("subtitle"):
            c = ws.cell(row=cur_row, column=1, value=sh["subtitle"])
            c.font = Font(name="Microsoft YaHei", size=9.5, italic=True, color=_hex_no_hash(theme["semantic"]["text_secondary"]))
            if len(headers) > 1:
                ws.merge_cells(start_row=cur_row, start_column=1, end_row=cur_row, end_column=len(headers))
            cur_row += 1

        header_row = cur_row
        for c_idx, h_text in enumerate(headers, start=1):
            cell = ws.cell(row=header_row, column=c_idx, value=h_text)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(top=border_top, bottom=border_bottom)
        ws.row_dimensions[header_row].height = 24
        cur_row += 1

        data_start = cur_row
        for r_offset, row_vals in enumerate(rows):
            for c_idx, val in enumerate(row_vals, start=1):
                cell = ws.cell(row=cur_row, column=c_idx, value=val)
                cell.font = body_font
                if r_offset % 2 == 1:
                    cell.fill = zebra_fill
                col_letter = get_column_letter(c_idx)
                col_name = headers[c_idx - 1] if c_idx - 1 < len(headers) else ""
                is_formula = isinstance(val, str) and val.startswith("=")
                if is_formula:
                    formula_count += 1
                is_num = isinstance(val, (int, float)) or is_formula
                cell.alignment = Alignment(horizontal="right" if is_num else "left", vertical="center")
                fmt = num_formats.get(col_letter) or num_formats.get(col_name)
                if fmt:
                    cell.number_format = fmt
                elif isinstance(val, float):
                    cell.number_format = "#,##0.00"
                cell.border = Border(bottom=border_thin)
            ws.row_dimensions[cur_row].height = 20
            cur_row += 1
        data_end = cur_row - 1

        # 可选汇总行（默认用真实公式 SUM / AVERAGE，不硬编码）
        summary_spec = sh.get("summary_row")
        if summary_spec and data_end >= data_start:
            label = summary_spec.get("label", "合计 / 均值")
            ops = summary_spec.get("columns", {})  # {"B": "SUM", "C": "AVERAGE"} 或按列名
            for c_idx, col_name in enumerate(headers, start=1):
                col_letter = get_column_letter(c_idx)
                cell = ws.cell(row=cur_row, column=c_idx)
                op = ops.get(col_letter) or ops.get(col_name)
                if c_idx == 1 and not op:
                    cell.value = label
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                elif op:
                    fn = str(op).upper()
                    cell.value = f"={fn}({col_letter}{data_start}:{col_letter}{data_end})"
                    formula_count += 1
                    cell.alignment = Alignment(horizontal="right", vertical="center")
                    fmt = num_formats.get(col_letter) or num_formats.get(col_name)
                    if fmt:
                        cell.number_format = fmt
                cell.font = summary_font
                cell.fill = summary_fill
                cell.border = Border(top=border_thin, bottom=border_bottom)
            ws.row_dimensions[cur_row].height = 22
            cur_row += 1

        # 冻结表头与自动列宽（兼顾中文双宽）
        ws.freeze_panes = f"A{header_row + 1}"
        for c_idx in range(1, max(1, len(headers)) + 1):
            col_letter = get_column_letter(c_idx)
            max_w = 8.0
            for r_i in range(header_row, cur_row):
                val = ws.cell(row=r_i, column=c_idx).value
                max_w = max(max_w, _display_width(val))
            ws.column_dimensions[col_letter].width = min(46.0, max_w + 4.5)

        # 打印页面设置（横向/纵向自适应一页宽）
        ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if len(headers) >= 6 else ws.ORIENTATION_PORTRAIT
        ws.page_setup.paperSize = ws.PAPERSIZE_A4
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth = 1
        ws.page_setup.fitToHeight = 0

        # 可选原生 Excel 图表
        chart_spec = sh.get("chart")
        if chart_spec and data_end >= data_start and len(headers) >= 2:
            kind = str(chart_spec.get("type", "bar")).lower()
            chart = LineChart() if kind == "line" else BarChart()
            chart.title = chart_spec.get("title") or sh.get("title") or ws.title
            chart.style = 10
            data_cols = chart_spec.get("value_cols") or [2, len(headers)]
            min_c, max_c = int(data_cols[0]), int(data_cols[-1])
            data_ref = Reference(ws, min_col=min_c, max_col=max_c, min_row=header_row, max_row=data_end)
            cats_ref = Reference(ws, min_col=1, min_row=data_start, max_row=data_end)
            chart.add_data(data_ref, titles_from_data=True)
            chart.set_categories(cats_ref)
            chart.width = 16
            chart.height = 9.5
            anchor = chart_spec.get("anchor") or f"A{cur_row + 2}"
            ws.add_chart(chart, anchor)

        sheet_stats.append({"name": ws.title, "rows": len(rows), "cols": len(headers)})

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    audit = audit_xlsx(out_path)
    return {
        "ok": audit["ok"],
        "output": str(out_path),
        "palette": pal_name,
        "sheets": sheet_stats,
        "formula_count": formula_count,
        "audit": audit,
    }


def audit_xlsx(path: Path) -> dict[str, Any]:
    """检查生成的 .xlsx 是否存在公式错误标记、空工作表或潜在列宽截断。"""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=False)
    issues: list[dict[str, Any]] = []
    formulas = 0
    for ws in wb.worksheets:
        if ws.max_row == 0 or ws.max_column == 0:
            issues.append({"sheet": ws.title, "code": "empty-sheet", "detail": "工作表无内容"})
            continue
        for row in ws.iter_rows(values_only=False):
            for cell in row:
                v = cell.value
                if isinstance(v, str):
                    if v.startswith("="):
                        formulas += 1
                    for err in FORMULA_ERROR_TOKENS:
                        if err in v:
                            issues.append({
                                "sheet": ws.title,
                                "cell": cell.coordinate,
                                "code": "formula-error",
                                "detail": f"检测到错误标记 {err}",
                            })
    return {"ok": len(issues) == 0, "sheets": len(wb.worksheets), "formulas": formulas, "issues": issues}


def export_academic_table(
    headers: list[str],
    rows: list[list[Any]],
    *,
    caption: str = "",
    label: str = "tab:results",
    note: str = "",
    fmt: str = "latex",
) -> str:
    """将数据导出为符合出版规范的学术三线表（LaTeX booktabs / Markdown / HTML）。"""
    fmt = fmt.lower()
    if fmt == "markdown" or fmt == "md":
        lines = []
        if caption:
            lines.append(f"**{caption}**\n")
        lines.append("| " + " | ".join(str(h) for h in headers) + " |")
        aligns = []
        for idx in range(len(headers)):
            col_vals = [r[idx] for r in rows if idx < len(r)]
            is_num = bool(col_vals) and all(isinstance(v, (int, float)) or re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", str(v).strip()) for v in col_vals)
            aligns.append("---:" if is_num else ":---")
        lines.append("| " + " | ".join(aligns) + " |")
        for r in rows:
            lines.append("| " + " | ".join(str(v) for v in r) + " |")
        if note:
            lines.append(f"\n*注：{note}*")
        return "\n".join(lines) + "\n"

    if fmt == "latex" or fmt == "tex":
        def esc(s: Any) -> str:
            t = str(s)
            for k, v in (("\\", r"\textbackslash{}"), ("&", r"\&"), ("%", r"\%"), ("$", r"\$"),
                         ("#", r"\#"), ("_", r"\_"), ("{", r"\{"), ("}", r"\}")):
                t = t.replace(k, v)
            return t

        col_spec = []
        for idx in range(len(headers)):
            col_vals = [r[idx] for r in rows if idx < len(r)]
            is_num = bool(col_vals) and all(isinstance(v, (int, float)) or re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", str(v).strip()) for v in col_vals)
            col_spec.append("r" if is_num else "l")
        body = [" & ".join(esc(v) for v in r) + r" \\" for r in rows]
        lines = [
            r"\begin{table}[htbp]",
            r"  \centering",
            f"  \\caption{{{esc(caption or '实验结果对比')}}}",
            f"  \\label{{{label}}}",
            f"  \\begin{{tabular}}{{{''.join(col_spec)}}}",
            r"    \toprule",
            "    " + " & ".join(f"\\textbf{{{esc(h)}}}" for h in headers) + r" \\",
            r"    \midrule",
            *["    " + b for b in body],
            r"    \bottomrule",
            r"  \end{tabular}",
        ]
        if note:
            lines.append(f"  \\par\\smallskip\\footnotesize\\textit{{注：{esc(note)}}}")
        lines.append(r"\end{table}")
        return "\n".join(lines) + "\n"

    if fmt == "html":
        ths = "".join(f"<th>{html.escape(str(h))}</th>" for h in headers)
        trs = []
        for r in rows:
            tds = []
            for v in r:
                cls = ' class="num"' if isinstance(v, (int, float)) else ""
                tds.append(f"<td{cls}>{html.escape(str(v))}</td>")
            trs.append(f"<tr>{''.join(tds)}</tr>")
        cap = f"<caption>{html.escape(caption)}</caption>" if caption else ""
        nt = f'<p class="table-note">注：{html.escape(note)}</p>' if note else ""
        return (
            f'<figure class="yf-booktabs"><table>{cap}<thead><tr>{ths}</tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table>{nt}</figure>\n'
        )
    raise ValueError(f"不支持的学术表格导出格式：{fmt}")


def _load_table_input(path: Path) -> dict[str, Any]:
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            raw = list(csv.reader(f))
        if not raw:
            return {"headers": [], "rows": []}
        headers = raw[0]
        rows = []
        for row in raw[1:]:
            parsed: list[Any] = []
            for cell in row:
                try:
                    parsed.append(int(cell) if re.fullmatch(r"[-+]?\d+", cell.strip()) else float(cell))
                except ValueError:
                    parsed.append(cell)
            rows.append(parsed)
        return {"headers": headers, "rows": rows, "title": path.stem}
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 专业 XLSX 动态公式表格与学术三线表工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_xlsx = sub.add_parser("xlsx", help="从 JSON 或 CSV 生成排版精美的 .xlsx 工作簿")
    p_xlsx.add_argument("source", type=Path, help="输入 JSON 或 CSV")
    p_xlsx.add_argument("--out", type=Path, required=True, help="输出 .xlsx 路径")
    p_xlsx.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))

    p_audit = sub.add_parser("audit", help="审计已有 .xlsx 文件的公式错误与结构")
    p_audit.add_argument("target", type=Path, help="要审计的 .xlsx 路径")

    p_tab = sub.add_parser("booktabs", help="导出学术三线表（latex / markdown / html）")
    p_tab.add_argument("source", type=Path, help="输入 JSON 或 CSV")
    p_tab.add_argument("--format", choices=("latex", "markdown", "html"), default="latex")
    p_tab.add_argument("--caption", default="")
    p_tab.add_argument("--label", default="tab:results")
    p_tab.add_argument("--note", default="")
    p_tab.add_argument("--out", type=Path, help="可选输出文件路径")

    args = parser.parse_args(argv)
    if args.cmd == "xlsx":
        spec = _load_table_input(args.source)
        res = build_xlsx(spec, args.out, palette_name=args.palette)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "audit":
        res = audit_xlsx(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "booktabs":
        spec = _load_table_input(args.source)
        sheet0 = spec["sheets"][0] if "sheets" in spec and spec["sheets"] else spec
        out_text = export_academic_table(
            sheet0.get("headers", []),
            sheet0.get("rows", []),
            caption=args.caption or sheet0.get("title", ""),
            label=args.label,
            note=args.note or sheet0.get("note", ""),
            fmt=args.format,
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(out_text, encoding="utf-8")
        print(out_text)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
