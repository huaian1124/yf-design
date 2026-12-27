"""专业 Excel 工作簿（XLSX 动态/跨Sheet公式、条件格式、数据验证、LibreOffice 打印视觉审计）与学术三线表（MD/LaTeX/HTML）生成工具。"""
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

_TEX_ESC_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "≥": r"$\ge$",
    "≤": r"$\le$",
    "±": r"$\pm$",
    "×": r"$\times$",
    "≠": r"$\neq$",
    "≈": r"$\approx$",
}
_TEX_ESC_RE = re.compile(r"[\\&%$#_{}~^≥≤±×≠≈]")


def _display_width(text: Any) -> float:
    """估算中英文混排单元格显示宽度（中文/全角按 2.0 字符计）。"""
    s = str(text if text is not None else "")
    if s.startswith("="):
        return 12.5
    width = 0.0
    for ch in s:
        width += 2.0 if unicodedata.east_asian_width(ch) in ("W", "F") else 1.05
    return width


def _hex_no_hash(h: str) -> str:
    r, g, b = _parse_hex(h)
    return f"{r:02X}{g:02X}{b:02X}"


def _validate_header_groups(
    header_groups: list[dict[str, Any]] | None,
    num_headers: int,
) -> list[dict[str, Any]] | None:
    """校验两级分组表头的 span 总和与列数一致。"""
    if not header_groups:
        return None
    normalized: list[dict[str, Any]] = []
    total_span = 0
    for idx, grp in enumerate(header_groups):
        if not isinstance(grp, dict) or "span" not in grp:
            raise ValueError(f"header_groups[{idx}] 缺少有效的 span 字段")
        span = int(grp["span"])
        if span < 1:
            raise ValueError(f"header_groups[{idx}] 的 span 必须 >= 1，实得 {span}")
        normalized.append({"label": str(grp.get("label", "")), "span": span})
        total_span += span
    if total_span != num_headers:
        raise ValueError(
            f"header_groups span 总和 ({total_span}) 与表头列数 ({num_headers}) 不匹配"
        )
    return normalized


def build_xlsx(
    spec: dict[str, Any],
    out_path: Path,
    *,
    palette_name: str | None = None,
    visual_audit: bool = False,
) -> dict[str, Any]:
    """根据 JSON 规范构建带真实公式、条件格式、下拉验证、原生图表与可选 LibreOffice 打印视觉审计的 .xlsx 工作簿。"""
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.formatting.rule import ColorScaleRule
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    wb = Workbook()
    wb.remove(wb.active)

    sheets = spec.get("sheets") or [{
        "name": spec.get("sheet_name", "数据汇总"),
        "title": spec.get("title", ""),
        "headers": spec.get("headers", []),
        "header_groups": spec.get("header_groups"),
        "rows": spec.get("rows", []),
        "summary_row": spec.get("summary_row"),
        "number_formats": spec.get("number_formats", {}),
        "color_scale_cols": spec.get("color_scale_cols", []),
        "validations": spec.get("validations", {}),
        "chart": spec.get("chart"),
    }]

    accent_hex = _hex_no_hash(theme["accent"])
    group_fill = PatternFill("solid", fgColor=_hex_no_hash(theme["accent_scale"]["700"]))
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

        header_groups = _validate_header_groups(sh.get("header_groups"), len(headers))
        if header_groups:
            group_row = cur_row
            col_cursor = 1
            for grp in header_groups:
                span = grp["span"]
                end_col = col_cursor + span - 1
                ws.cell(row=group_row, column=col_cursor, value=grp["label"])
                for c_i in range(col_cursor, end_col + 1):
                    gcell = ws.cell(row=group_row, column=c_i)
                    gcell.font = header_font
                    gcell.fill = group_fill
                    gcell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
                    gcell.border = Border(top=border_top, bottom=border_thin)
                if span > 1:
                    ws.merge_cells(
                        start_row=group_row,
                        start_column=col_cursor,
                        end_row=group_row,
                        end_column=end_col,
                    )
                col_cursor = end_col + 1
            ws.row_dimensions[group_row].height = 24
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

        # 汇总行（原生公式 SUM / AVERAGE / STDEV.S 等）
        summary_spec = sh.get("summary_row")
        if summary_spec and data_end >= data_start:
            label = summary_spec.get("label", "合计 / 均值")
            ops = summary_spec.get("columns", {})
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

        # 可选 OKLCH 策展色阶条件格式
        for col_spec in sh.get("color_scale_cols", []):
            col_letter = col_spec if re.fullmatch(r"[A-Z]+", str(col_spec)) else (
                get_column_letter(headers.index(col_spec) + 1) if col_spec in headers else None
            )
            if col_letter and data_end >= data_start:
                rule = ColorScaleRule(
                    start_type="min", start_color=_hex_no_hash(theme["neutral_scale"]["50"]),
                    mid_type="percentile", mid_value=50, mid_color=_hex_no_hash(theme["accent_scale"]["100"]),
                    end_type="max", end_color=_hex_no_hash(theme["accent_scale"]["300"]),
                )
                ws.conditional_formatting.add(f"{col_letter}{data_start}:{col_letter}{data_end}", rule)

        # 可选下拉数据验证
        for col_spec, options in (sh.get("validations") or {}).items():
            col_letter = col_spec if re.fullmatch(r"[A-Z]+", str(col_spec)) else (
                get_column_letter(headers.index(col_spec) + 1) if col_spec in headers else None
            )
            if col_letter and options and data_end >= data_start:
                dv = DataValidation(type="list", formula1='"' + ",".join(str(o) for o in options) + '"', allow_blank=True)
                ws.add_data_validation(dv)
                dv.add(f"{col_letter}{data_start}:{col_letter}{data_end}")

        # 冻结表头与自动列宽（兼顾中文双宽）
        ws.freeze_panes = f"A{header_row + 1}"
        for c_idx in range(1, max(1, len(headers)) + 1):
            col_letter = get_column_letter(c_idx)
            max_w = 9.0
            for r_i in range(header_row, cur_row):
                val = ws.cell(row=r_i, column=c_idx).value
                max_w = max(max_w, _display_width(val))
            ws.column_dimensions[col_letter].width = min(48.0, max_w + 5.0)

        # 打印页面设置（自适应一页宽）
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
    res: dict[str, Any] = {
        "ok": audit["ok"],
        "output": str(out_path),
        "palette": pal_name,
        "sheets": sheet_stats,
        "formula_count": formula_count,
        "audit": audit,
    }
    if visual_audit:
        va = visual_audit_xlsx(out_path)
        res["visual_audit"] = va
        res["ok"] = res["ok"] and va["ok"]
    return res


def visual_audit_xlsx(xlsx_path: Path) -> dict[str, Any]:
    """经 LibreOffice 将 XLSX 渲染为 PDF 与逐页 PNG，核查是否存在 ### 列宽截断或公式求值错误。"""
    import docx_builder
    import pdf_builder
    import pymupdf

    preview_dir = xlsx_path.parent / f"{xlsx_path.stem}_visual_audit"
    pdf_path = docx_builder.convert_office_to_pdf(xlsx_path, preview_dir)
    pdf_info = pdf_builder.inspect_pdf(pdf_path)
    pngs = pdf_builder.pdf_to_images(pdf_path, preview_dir, dpi=140)
    render_issues: list[dict[str, Any]] = []
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            txt = page.get_text("text")
            if "###" in txt:
                render_issues.append({"page": idx, "code": "cell-width-overflow", "detail": f"第 {idx} 页检测到 ### 列宽截断"})
            for tok in FORMULA_ERROR_TOKENS:
                if tok in txt:
                    render_issues.append({"page": idx, "code": "rendered-formula-error", "detail": f"第 {idx} 页公式求值报错 {tok}"})
    return {
        "ok": pdf_info["ok"] and len(render_issues) == 0,
        "pdf": str(pdf_path),
        "pages": pdf_info["pages"],
        "preview_pages": [str(p) for p in pngs],
        "issues": pdf_info["issues"] + render_issues,
    }


def audit_xlsx(path: Path) -> dict[str, Any]:
    """检查生成的 .xlsx 是否存在公式错误标记、空工作表或无效跨 Sheet 引用。"""
    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=False)
    try:
        sheet_names = set(wb.sheetnames)
        issues: list[dict[str, Any]] = []
        formulas = 0
        cross_sheet_refs = 0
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
                            for m in re.finditer(r"(?:'([^']+)'|([A-Za-z0-9_\u4e00-\u9fff]+))!", v):
                                ref_sheet = m.group(1) or m.group(2)
                                cross_sheet_refs += 1
                                if ref_sheet not in sheet_names:
                                    issues.append({
                                        "sheet": ws.title,
                                        "cell": cell.coordinate,
                                        "code": "broken-sheet-ref",
                                        "detail": f"公式引用了不存在的工作表 {ref_sheet!r}",
                                    })
                        for err in FORMULA_ERROR_TOKENS:
                            if err in v:
                                issues.append({
                                    "sheet": ws.title,
                                    "cell": cell.coordinate,
                                    "code": "formula-error",
                                    "detail": f"检测到错误标记 {err}",
                                })
        return {
            "ok": len(issues) == 0,
            "sheets": len(wb.worksheets),
            "formulas": formulas,
            "cross_sheet_refs": cross_sheet_refs,
            "issues": issues,
        }
    finally:
        wb.close()


def export_academic_table(
    headers: list[str],
    rows: list[list[Any]],
    *,
    caption: str = "",
    label: str = "tab:results",
    note: str = "",
    fmt: str = "latex",
    header_groups: list[dict[str, Any]] | None = None,
) -> str:
    """将数据导出为符合出版规范的学术三线表（LaTeX booktabs / Markdown / HTML）。"""
    if not headers:
        raise ValueError("表头 headers 不能为空")
    groups = _validate_header_groups(header_groups, len(headers))
    fmt = fmt.lower()
    if fmt in ("markdown", "md"):
        md_headers = list(headers)
        if groups:
            expanded: list[str] = []
            col_idx = 0
            for grp in groups:
                g_label = grp["label"].strip()
                for _ in range(grp["span"]):
                    h_text = str(headers[col_idx])
                    expanded.append(f"{g_label} / {h_text}" if g_label else h_text)
                    col_idx += 1
            md_headers = expanded
        lines = []
        if caption:
            lines.append(f"**{caption}**\n")
        lines.append("| " + " | ".join(str(h) for h in md_headers) + " |")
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

    if fmt in ("latex", "tex"):
        def esc(s: Any) -> str:
            return _TEX_ESC_RE.sub(lambda m: _TEX_ESC_MAP[m.group(0)], str(s))

        def _vis_cjk_units(text: Any) -> float:
            s_val = str(text or "")
            return sum(1.0 if ord(ch) > 127 else 0.55 for ch in s_val)

        n_cols = len(headers)
        col_max_units: list[float] = []
        col_is_num: list[bool] = []
        for idx in range(n_cols):
            col_vals = [r[idx] for r in rows if idx < len(r)]
            is_num = bool(col_vals) and all(isinstance(v, (int, float)) or re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", str(v).strip()) for v in col_vals)
            col_is_num.append(is_num)
            max_u = max([_vis_cjk_units(headers[idx])] + [_vis_cjk_units(v) for v in col_vals])
            col_max_units.append(max(3.0, max_u))

        use_fixed_p = (sum(col_max_units) > 36.0) or any(u > 16.0 for u in col_max_units)
        if use_fixed_p:
            total_w = 0.92
            min_w = min(0.14, (total_w - 0.04) / max(1, n_cols))
            rem_w = max(0.0, total_w - min_w * n_cols)
            u_sum = sum(col_max_units) or 1.0
            col_spec = [f"p{{{min_w + rem_w * (u / u_sum):.3f}\\linewidth}}" for u in col_max_units]
        else:
            col_spec = ["r" if is_num else "l" for is_num in col_is_num]

        body = [" & ".join(esc(v) for v in r) + r" \\" for r in rows]
        header_lines: list[str] = []
        if groups:
            top_cells: list[str] = []
            cmidrules: list[str] = []
            col_start = 1
            for grp in groups:
                span = grp["span"]
                col_end = col_start + span - 1
                g_label = grp["label"].strip()
                if g_label:
                    top_cells.append(f"\\multicolumn{{{span}}}{{c}}{{\\textbf{{{esc(g_label)}}}}}")
                    cmidrules.append(f"\\cmidrule(lr){{{col_start}-{col_end}}}")
                else:
                    top_cells.append(f"\\multicolumn{{{span}}}{{c}}{{}}")
                col_start = col_end + 1
            header_lines.append("    " + " & ".join(top_cells) + r" \\")
            if cmidrules:
                header_lines.append("    " + " ".join(cmidrules))
        header_lines.append("    " + " & ".join(f"\\textbf{{{esc(h)}}}" for h in headers) + r" \\")
        lines = [
            r"\begin{table}[htbp]",
            r"  \centering",
            f"  \\caption{{{esc(caption or '实验结果对比')}}}",
            f"  \\label{{{label}}}",
        ]
        if use_fixed_p:
            lines.extend([
                r"  \small",
                r"  \renewcommand{\arraystretch}{1.28}",
            ])
        lines.extend([
            f"  \\begin{{tabular}}{{{''.join(col_spec)}}}",
            r"    \toprule",
            *header_lines,
            r"    \midrule",
            *["    " + b for b in body],
            r"    \bottomrule",
            r"  \end{tabular}",
        ])
        if note:
            lines.append(f"  \\par\\smallskip\\footnotesize\\textit{{注：{esc(note)}}}")
        lines.append(r"\end{table}")
        return "\n".join(lines) + "\n"

    if fmt == "html":
        group_tr = ""
        if groups:
            g_ths = "".join(
                f'<th colspan="{grp["span"]}">{html.escape(grp["label"])}</th>'
                for grp in groups
            )
            group_tr = f"<tr>{g_ths}</tr>"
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
            f'<figure class="yf-booktabs"><table>{cap}<thead>{group_tr}<tr>{ths}</tr></thead>'
            f'<tbody>{"".join(trs)}</tbody></table>{nt}</figure>\n'
        )
    raise ValueError(f"不支持的学术表格导出格式：{fmt}")


def _is_empty_cell(val: Any) -> bool:
    return val is None or (isinstance(val, str) and val.strip() == "")


def _load_xlsx_sheet(path: Path, sheet_name: str | None = None) -> dict[str, Any]:
    """从 .xlsx 工作表反向抽取表头、数据与可选标题，对未缓存公式自动回退至原始表达式。"""
    from openpyxl import load_workbook

    wb_val = None
    wb_raw = None
    try:
        wb_val = load_workbook(path, data_only=True)
        wb_raw = load_workbook(path, data_only=False)
        if sheet_name is not None:
            if sheet_name not in wb_val.sheetnames:
                raise ValueError(f"工作表不存在：{sheet_name}（可选：{', '.join(wb_val.sheetnames)}）")
            ws_val = wb_val[sheet_name]
        else:
            ws_val = wb_val.active
        ws_title = ws_val.title
        ws_raw = wb_raw[ws_title]

        max_row = max(ws_val.max_row or 0, ws_raw.max_row or 0)
        max_col = max(ws_val.max_column or 0, ws_raw.max_column or 0)
        formula_fallback_count = 0
        grid: list[list[Any]] = []
        for r in range(1, max_row + 1):
            row_vals: list[Any] = []
            for c in range(1, max_col + 1):
                v_val = ws_val.cell(row=r, column=c).value
                v_raw = ws_raw.cell(row=r, column=c).value
                if v_val is None and v_raw is not None:
                    row_vals.append(v_raw)
                    formula_fallback_count += 1
                else:
                    row_vals.append(v_val)
            grid.append(row_vals)
    finally:
        if wb_val is not None:
            wb_val.close()
        if wb_raw is not None:
            wb_raw.close()

    # 跳过全空前导/尾部行
    while grid and all(_is_empty_cell(v) for v in grid[0]):
        grid.pop(0)
    while grid and all(_is_empty_cell(v) for v in grid[-1]):
        grid.pop()
    if not grid:
        return {
            "name": ws_title,
            "title": "",
            "headers": [],
            "rows": [],
            "formula_fallback_count": formula_fallback_count,
        }

    # 跳过全空前导/尾部列
    num_cols = len(grid[0])
    left = 0
    while left < num_cols and all(_is_empty_cell(r[left]) for r in grid):
        left += 1
    right = num_cols - 1
    while right >= left and all(_is_empty_cell(r[right]) for r in grid):
        right -= 1
    grid = [r[left : right + 1] for r in grid]

    title = ""
    non_empty_0 = [v for v in grid[0] if not _is_empty_cell(v)]
    if len(grid) >= 2:
        non_empty_1 = [v for v in grid[1] if not _is_empty_cell(v)]
        if len(non_empty_0) == 1 and len(non_empty_1) >= 2:
            title = str(non_empty_0[0]).strip()
            header_raw = grid[1]
            data_raw = grid[2:]
        elif (
            len(grid) >= 3
            and len(non_empty_0) == 1
            and len(non_empty_1) == 1
            and len([v for v in grid[2] if not _is_empty_cell(v)]) >= 2
        ):
            title = str(non_empty_0[0]).strip()
            header_raw = grid[2]
            data_raw = grid[3:]
        else:
            header_raw = grid[0]
            data_raw = grid[1:]
    else:
        header_raw = grid[0]
        data_raw = []

    headers = ["" if v is None else str(v).strip() for v in header_raw]
    rows = [["" if v is None else v for v in r] for r in data_raw]
    return {
        "name": ws_title,
        "title": title,
        "headers": headers,
        "rows": rows,
        "formula_fallback_count": formula_fallback_count,
    }


def _load_table_input(path: Path, *, sheet_name: str | None = None) -> dict[str, Any]:
    suffix = path.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        return _load_xlsx_sheet(path, sheet_name=sheet_name)
    if suffix == ".csv":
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
    p_xlsx.add_argument("--visual-audit", action="store_true", help="经 LibreOffice 渲染核查 ### 截断与公式求值报错")

    p_audit = sub.add_parser("audit", help="审计已有 .xlsx 文件的公式错误、跨 Sheet 引用与结构")
    p_audit.add_argument("target", type=Path, help="要审计的 .xlsx 路径")
    p_audit.add_argument("--visual", action="store_true", help="附加 LibreOffice 打印视觉与求值审计")

    for sub_name, sub_help in (
        ("booktabs", "导出学术三线表（latex / markdown / html，支持 JSON / CSV / XLSX）"),
        ("xlsx-to-booktabs", "从 .xlsx 工作表反向抽取并导出学术三线表（booktabs 别名）"),
    ):
        p_tab = sub.add_parser(sub_name, help=sub_help)
        p_tab.add_argument("source", type=Path, help="输入 JSON / CSV / XLSX")
        p_tab.add_argument("--sheet", default=None, help="指定工作表名称（用于 .xlsx 或多表 JSON）")
        p_tab.add_argument("--format", choices=("latex", "markdown", "html"), default="latex")
        p_tab.add_argument("--caption", default="")
        p_tab.add_argument("--label", default="tab:results")
        p_tab.add_argument("--note", default="")
        p_tab.add_argument("--out", type=Path, help="可选输出文件路径")

    args = parser.parse_args(argv)
    if args.cmd == "xlsx":
        spec = _load_table_input(args.source)
        res = build_xlsx(spec, args.out, palette_name=args.palette, visual_audit=args.visual_audit)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "audit":
        res = audit_xlsx(args.target)
        if args.visual:
            va = visual_audit_xlsx(args.target)
            res["visual_audit"] = va
            res["ok"] = res["ok"] and va["ok"]
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd in ("booktabs", "xlsx-to-booktabs"):
        spec = _load_table_input(args.source, sheet_name=args.sheet)
        if "sheets" in spec and spec["sheets"]:
            if args.sheet:
                matched = [s for s in spec["sheets"] if s.get("name") == args.sheet]
                if not matched:
                    raise ValueError(f"工作表不存在：{args.sheet}")
                sheet0 = matched[0]
            else:
                sheet0 = spec["sheets"][0]
        else:
            sheet0 = spec
        out_text = export_academic_table(
            sheet0.get("headers", []),
            sheet0.get("rows", []),
            caption=args.caption or sheet0.get("title", ""),
            label=args.label,
            note=args.note or sheet0.get("note", ""),
            fmt=args.format,
            header_groups=sheet0.get("header_groups"),
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(out_text, encoding="utf-8")
        print(out_text)
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
