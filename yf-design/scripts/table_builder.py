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


_METRIC_NUM_RE = re.compile(
    r"^\s*([-+]?\d{1,3}(?:,\d{3})*(?:\.\d+)?|[-+]?\d+(?:\.\d+)?)\s*"
    r"(?:(?:±|\+/-|\\pm|\$\\pm\$)\s*[-+]?\d+(?:\.\d+)?)?\s*(%?)\s*$"
)


def _parse_metric_value(val: Any) -> tuple[float | None, bool, int]:
    """解析指标值（支持纯数值、百分比、mean ± std / +/- std），返回 (主数值, 是否百分比, 小数位数)。"""
    if isinstance(val, bool) or val is None:
        return (None, False, 1)
    if isinstance(val, (int, float)):
        s = str(val)
        dec = len(s.split(".")[1]) if "." in s else 0
        return (float(val), False, max(1, min(dec, 4)) if isinstance(val, float) else 0)
    text = str(val).strip()
    if not text or text in ("-", "—", "N/A", "n/a", "NA"):
        return (None, False, 1)
    m = _METRIC_NUM_RE.match(text)
    if not m:
        return (None, False, 1)
    num_str = m.group(1).replace(",", "")
    is_pct = m.group(2) == "%"
    dec = len(num_str.split(".")[1]) if "." in num_str else 0
    return (float(num_str), is_pct, dec)


def _build_benchmark_group_runs(columns: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """将 columns 中的可选 group 字段合并为连续分组 span 列表。"""
    if not any(str(c.get("group") or "").strip() for c in columns):
        return None
    groups: list[dict[str, Any]] = []
    for col in columns:
        g_label = str(col.get("group") or "").strip()
        if groups and groups[-1]["label"] == g_label:
            groups[-1]["span"] += 1
        else:
            groups.append({"label": g_label, "span": 1})
    return groups


def _format_benchmark_header(col: dict[str, Any]) -> str:
    label = str(col.get("label") or col.get("key") or "")
    unit = str(col.get("unit") or "").strip()
    if unit and f"({unit})" not in label:
        label = f"{label} ({unit})"
    direction = str(col.get("direction") or "none").lower()
    if direction == "higher" and "↑" not in label:
        label = f"{label} ↑"
    elif direction == "lower" and "↓" not in label:
        label = f"{label} ↓"
    return label


def _esc_tex_benchmark(s: Any) -> str:
    return _TEX_ESC_RE.sub(lambda m: _TEX_ESC_MAP[m.group(0)], str(s))


def build_benchmark_table(
    spec: dict[str, Any],
    out_dir: str | Path,
    *,
    formats: tuple[str, ...] = ("latex", "md", "html", "xlsx", "docx"),
) -> dict[str, Any]:
    """生成符合 NeurIPS / CVPR / ICLR / ACL 顶会规范的五端实验主表（LaTeX / MD / HTML / XLSX / DOCX）。"""
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)

    caption = str(spec.get("caption") or spec.get("title") or "Main Experimental Results").strip()
    label = str(spec.get("label") or "tab:main_results").strip()
    note = str(spec.get("note") or "").strip()
    columns: list[dict[str, Any]] = list(spec.get("columns") or [])
    rows: list[dict[str, Any]] = list(spec.get("rows") or [])
    if not columns:
        raise ValueError("benchmark spec 缺少非空 'columns'")
    if not rows:
        raise ValueError("benchmark spec 缺少非空 'rows'")

    first_key = str(columns[0].get("key") or "method")
    baseline_name = str(spec.get("baseline_row") or "").strip()
    ours_name = str(spec.get("ours_row") or "").strip()

    def _row_method(r: dict[str, Any]) -> str:
        return str(r.get("method") if "method" in r else r.get(first_key, ""))

    baseline_idx: int | None = None
    ours_idx: int | None = None
    for idx, r in enumerate(rows):
        m_name = _row_method(r).strip()
        if bool(r.get("is_baseline")) or (baseline_name and m_name == baseline_name):
            baseline_idx = idx
        if bool(r.get("is_ours")) or (ours_name and m_name == ours_name):
            ours_idx = idx

    rankings: dict[str, dict[str, Any]] = {}
    rank_matrix: dict[str, dict[int, int]] = {}
    deltas: dict[str, dict[str, Any]] = {}

    for col in columns:
        key = str(col["key"])
        direction = str(col.get("direction") or "none").lower()
        parsed_col = [_parse_metric_value(r.get(key)) for r in rows]
        if direction not in ("higher", "lower"):
            continue

        valid_vals = [v for v, _, _ in parsed_col if v is not None]
        if not valid_vals:
            continue
        unique_sorted = sorted(set(valid_vals), reverse=(direction == "higher"))
        best_val = unique_sorted[0]
        second_val = unique_sorted[1] if len(unique_sorted) >= 2 else None

        col_ranks: dict[int, int] = {}
        best_methods: list[str] = []
        second_methods: list[str] = []
        for r_idx, (num_v, _, _) in enumerate(parsed_col):
            if num_v is None:
                continue
            if num_v == best_val:
                col_ranks[r_idx] = 1
                best_methods.append(_row_method(rows[r_idx]))
            elif second_val is not None and num_v == second_val:
                col_ranks[r_idx] = 2
                second_methods.append(_row_method(rows[r_idx]))
        rank_matrix[key] = col_ranks
        rankings[key] = {
            "direction": direction,
            "best": best_methods,
            "second": second_methods,
            "best_value": best_val,
            "second_value": second_val,
        }

        if baseline_idx is not None and ours_idx is not None:
            b_val, _, b_dec = parsed_col[baseline_idx]
            o_val, _, o_dec = parsed_col[ours_idx]
            if b_val is not None and o_val is not None:
                diff = o_val - b_val
                dec = int(col["decimals"]) if "decimals" in col else max(1, min(max(b_dec, o_dec), 3))
                if abs(diff) < 1e-12:
                    improved = None
                    badge = f"(0.{'0' * dec})"
                else:
                    improved = (diff > 0) if direction == "higher" else (diff < 0)
                    badge = f"({diff:+.{dec}f})"
                deltas[key] = {
                    "baseline": b_val,
                    "ours": o_val,
                    "diff": round(diff, 6),
                    "formatted": badge,
                    "improved": improved,
                    "direction": direction,
                }

    groups = _build_benchmark_group_runs(columns)
    display_headers = [_format_benchmark_header(c) for c in columns]
    norm_formats = [str(f).strip().lower() for f in formats]
    outputs: dict[str, str] = {}

    def _raw_cell(r_idx: int, col: dict[str, Any]) -> str:
        key = str(col["key"])
        val = rows[r_idx].get(key, "")
        if val is None or val == "":
            return "-"
        return str(val)

    # 1. LaTeX booktabs 三线表
    if "latex" in norm_formats or "tex" in norm_formats:
        tex_path = out_path / "benchmark_table.tex"
        col_align = ["l"] + [
            "c" if str(c.get("direction") or "none").lower() in ("higher", "lower") else "r"
            for c in columns[1:]
        ]
        tex_lines = [
            r"% Requires \usepackage{booktabs,colortbl,xcolor}",
            r"\begin{table}[htbp]",
            r"  \centering",
            f"  \\caption{{{_esc_tex_benchmark(caption)}}}",
            f"  \\label{{{label}}}",
            f"  \\begin{{tabular}}{{{''.join(col_align)}}}",
            r"    \toprule",
        ]
        if groups:
            g_cells: list[str] = []
            cmidrules: list[str] = []
            c_start = 1
            for grp in groups:
                span = grp["span"]
                c_end = c_start + span - 1
                g_label = grp["label"]
                if g_label:
                    g_cells.append(f"\\multicolumn{{{span}}}{{c}}{{\\textbf{{{_esc_tex_benchmark(g_label)}}}}}")
                    cmidrules.append(f"\\cmidrule(lr){{{c_start}-{c_end}}}")
                else:
                    g_cells.append(f"\\multicolumn{{{span}}}{{c}}{{}}")
                c_start = c_end + 1
            tex_lines.append("    " + " & ".join(g_cells) + r" \\")
            if cmidrules:
                tex_lines.append("    " + " ".join(cmidrules))
        hdr_tex = [
            f"\\textbf{{{_esc_tex_benchmark(h).replace('↑', r'$\uparrow$').replace('↓', r'$\downarrow$')}}}"
            for h in display_headers
        ]
        tex_lines.append("    " + " & ".join(hdr_tex) + r" \\")
        tex_lines.append(r"    \midrule")

        for r_idx in range(len(rows)):
            is_ours_row = (ours_idx is not None and r_idx == ours_idx)
            row_cells: list[str] = []
            for col in columns:
                key = str(col["key"])
                raw = _esc_tex_benchmark(_raw_cell(r_idx, col))
                rank = rank_matrix.get(key, {}).get(r_idx)
                if rank == 1:
                    cell_tex = f"\\textbf{{{raw}}}"
                elif rank == 2:
                    cell_tex = f"\\underline{{{raw}}}"
                else:
                    cell_tex = raw
                if is_ours_row and key in deltas:
                    d_info = deltas[key]
                    if d_info["improved"] is True:
                        color_hex = "15803D"
                    elif d_info["improved"] is False:
                        color_hex = "B91C1C"
                    else:
                        color_hex = "64748B"
                    cell_tex += f" \\textcolor[HTML]{{{color_hex}}}{{\\scriptsize {d_info['formatted']}}}"
                row_cells.append(cell_tex)
            prefix = r"\rowcolor{gray!10} " if is_ours_row else ""
            tex_lines.append("    " + prefix + " & ".join(row_cells) + r" \\")

        tex_lines.extend([
            r"    \bottomrule",
            r"  \end{tabular}",
        ])
        if note:
            tex_lines.append(f"  \\par\\smallskip\\footnotesize\\textit{{{_esc_tex_benchmark(note)}}}")
        tex_lines.append(r"\end{table}")
        tex_path.write_text("\n".join(tex_lines) + "\n", encoding="utf-8")
        outputs["latex"] = str(tex_path)

    # 2. Markdown
    if "md" in norm_formats or "markdown" in norm_formats:
        md_path = out_path / "benchmark_table.md"
        md_headers = list(display_headers)
        if groups:
            expanded: list[str] = []
            c_idx = 0
            for grp in groups:
                g_label = grp["label"]
                for _ in range(grp["span"]):
                    expanded.append(f"{g_label} / {md_headers[c_idx]}" if g_label else md_headers[c_idx])
                    c_idx += 1
            md_headers = expanded
        md_lines: list[str] = []
        if caption:
            md_lines.append(f"**{caption}**\n")
        md_lines.append("| " + " | ".join(md_headers) + " |")
        md_lines.append("| " + " | ".join([":---"] + ["---:" for _ in columns[1:]]) + " |")
        for r_idx in range(len(rows)):
            is_ours_row = (ours_idx is not None and r_idx == ours_idx)
            cells: list[str] = []
            for col in columns:
                key = str(col["key"])
                raw = _raw_cell(r_idx, col)
                rank = rank_matrix.get(key, {}).get(r_idx)
                if rank == 1:
                    cell_md = f"**{raw}**"
                elif rank == 2:
                    cell_md = f"<u>{raw}</u>"
                else:
                    cell_md = raw
                if is_ours_row and key in deltas:
                    cell_md += f" {deltas[key]['formatted']}"
                cells.append(cell_md)
            md_lines.append("| " + " | ".join(cells) + " |")
        if note:
            md_lines.append(f"\n*{note}*")
        md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
        outputs["md"] = str(md_path)

    # 3. HTML booktabs 三线表
    if "html" in norm_formats:
        html_path = out_path / "benchmark_table.html"
        group_tr = ""
        if groups:
            g_ths: list[str] = []
            for grp in groups:
                cls = ' class="grp"' if grp["label"] else ""
                g_ths.append(f'<th colspan="{grp["span"]}"{cls}>{html.escape(grp["label"])}</th>')
            group_tr = f"<tr>{''.join(g_ths)}</tr>"
        hdr_tr = "".join(f"<th>{html.escape(h)}</th>" for h in display_headers)
        body_trs: list[str] = []
        for r_idx in range(len(rows)):
            is_ours_row = (ours_idx is not None and r_idx == ours_idx)
            tds: list[str] = []
            for c_idx, col in enumerate(columns):
                key = str(col["key"])
                raw_esc = html.escape(_raw_cell(r_idx, col))
                rank = rank_matrix.get(key, {}).get(r_idx)
                if rank == 1:
                    inner = f"<strong>{raw_esc}</strong>"
                elif rank == 2:
                    inner = f"<u>{raw_esc}</u>"
                else:
                    inner = raw_esc
                if is_ours_row and key in deltas:
                    d_info = deltas[key]
                    if d_info["improved"] is True:
                        d_color = "#15803D"
                    elif d_info["improved"] is False:
                        d_color = "#B91C1C"
                    else:
                        d_color = "#64748B"
                    inner += f' <span class="delta" style="color:{d_color};font-size:0.8em;font-weight:600;">{html.escape(d_info["formatted"])}</span>'
                align_cls = ' class="method"' if c_idx == 0 else ' class="num"'
                tds.append(f"<td{align_cls}>{inner}</td>")
            tr_cls = ' class="ours" style="background-color:#F8F4EC;"' if is_ours_row else ""
            body_trs.append(f"<tr{tr_cls}>{''.join(tds)}</tr>")

        note_html = f'<p class="table-note">{html.escape(note)}</p>' if note else ""
        doc_html = (
            "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{html.escape(caption)}</title>"
            "<style>"
            "body{font-family:Inter,system-ui,sans-serif;margin:24px;color:#111827;}"
            "figure.yf-booktabs{margin:0;display:inline-block;}"
            "table{border-collapse:collapse;border-top:2px solid #111827;border-bottom:2px solid #111827;font-size:14px;}"
            "caption{caption-side:top;text-align:left;font-weight:600;margin-bottom:8px;}"
            "th,td{padding:6px 12px;border:none;}"
            "thead tr:last-child th{border-bottom:1px solid #111827;}"
            "th.grp{border-bottom:1px solid #6B7280;}"
            "td.method{text-align:left;}td.num{text-align:right;font-variant-numeric:tabular-nums;}"
            ".table-note{font-size:12px;color:#4B5563;margin-top:8px;}"
            "</style></head><body>"
            f'<figure class="yf-booktabs"><table><caption>{html.escape(caption)}</caption>'
            f"<thead>{group_tr}<tr>{hdr_tr}</tr></thead>"
            f"<tbody>{''.join(body_trs)}</tbody></table>{note_html}</figure>"
            "</body></html>\n"
        )
        html_path.write_text(doc_html, encoding="utf-8")
        outputs["html"] = str(html_path)

    # 4. XLSX 原生 Bold / Underline / 浅底高亮
    if "xlsx" in norm_formats:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
        from openpyxl.utils import get_column_letter

        xlsx_path = out_path / "benchmark_table.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.title = "Benchmark"
        ws.views.sheetView[0].showGridLines = False

        thick_side = Side(style="medium", color="111827")
        thin_side = Side(style="thin", color="111827")
        grp_side = Side(style="thin", color="6B7280")
        ours_fill = PatternFill("solid", fgColor="F8F4EC")

        cur_r = 1
        if caption:
            ws.cell(row=cur_r, column=1, value=caption).font = Font(name="Calibri", size=12, bold=True, color="111827")
            if len(columns) > 1:
                ws.merge_cells(start_row=cur_r, start_column=1, end_row=cur_r, end_column=len(columns))
            ws.row_dimensions[cur_r].height = 24
            cur_r += 1

        if groups:
            c_cursor = 1
            for grp in groups:
                span = grp["span"]
                c_end = c_cursor + span - 1
                ws.cell(row=cur_r, column=c_cursor, value=grp["label"])
                for ci in range(c_cursor, c_end + 1):
                    gc = ws.cell(row=cur_r, column=ci)
                    gc.font = Font(name="Calibri", size=10.5, bold=True, color="111827")
                    gc.alignment = Alignment(horizontal="center", vertical="center")
                    gc.border = Border(top=thick_side, bottom=grp_side if grp["label"] else None)
                if span > 1:
                    ws.merge_cells(start_row=cur_r, start_column=c_cursor, end_row=cur_r, end_column=c_end)
                c_cursor = c_end + 1
            ws.row_dimensions[cur_r].height = 20
            cur_r += 1

        for c_idx, h_text in enumerate(display_headers, start=1):
            hc = ws.cell(row=cur_r, column=c_idx, value=h_text)
            hc.font = Font(name="Calibri", size=10.5, bold=True, color="111827")
            hc.alignment = Alignment(horizontal="left" if c_idx == 1 else "center", vertical="center")
            hc.border = Border(top=thick_side if not groups else None, bottom=thin_side)
        ws.row_dimensions[cur_r].height = 22
        cur_r += 1

        for r_idx in range(len(rows)):
            is_ours_row = (ours_idx is not None and r_idx == ours_idx)
            is_last_row = (r_idx == len(rows) - 1)
            for c_idx, col in enumerate(columns, start=1):
                key = str(col["key"])
                raw = _raw_cell(r_idx, col)
                rank = rank_matrix.get(key, {}).get(r_idx)
                text_val = raw
                if is_ours_row and key in deltas:
                    text_val = f"{raw} {deltas[key]['formatted']}"
                cell = ws.cell(row=cur_r, column=c_idx, value=text_val)
                cell.font = Font(
                    name="Calibri",
                    size=10,
                    bold=(rank == 1),
                    underline=("single" if rank == 2 else None),
                    color="111827",
                )
                cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "right", vertical="center")
                if is_ours_row:
                    cell.fill = ours_fill
                if is_last_row:
                    cell.border = Border(bottom=thick_side)
            ws.row_dimensions[cur_r].height = 20
            cur_r += 1

        if note:
            nc = ws.cell(row=cur_r, column=1, value=note)
            nc.font = Font(name="Calibri", size=9, italic=True, color="4B5563")
            if len(columns) > 1:
                ws.merge_cells(start_row=cur_r, start_column=1, end_row=cur_r, end_column=len(columns))

        for c_idx in range(1, len(columns) + 1):
            col_letter = get_column_letter(c_idx)
            max_w = max(
                (_display_width(ws.cell(row=rr, column=c_idx).value) for rr in range(1, cur_r)),
                default=10.0,
            )
            ws.column_dimensions[col_letter].width = min(44.0, max(10.0, max_w + 4.0))

        wb.save(xlsx_path)
        outputs["xlsx"] = str(xlsx_path)

    # 5. DOCX booktabs 三线表（原生 Bold / Underline + w:shd 浅暖底）
    if "docx" in norm_formats:
        from docx import Document
        from docx.enum.table import WD_TABLE_ALIGNMENT
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt, RGBColor

        def _tc_borders(cell, *, top=None, bottom=None) -> None:
            tcPr = cell._tc.get_or_add_tcPr()
            tcBorders = tcPr.find(qn("w:tcBorders"))
            if tcBorders is None:
                tcBorders = OxmlElement("w:tcBorders")
                tcPr.append(tcBorders)
            for edge, spec_b in (("top", top), ("bottom", bottom), ("left", None), ("right", None)):
                el = tcBorders.find(qn(f"w:{edge}"))
                if el is None:
                    el = OxmlElement(f"w:{edge}")
                    tcBorders.append(el)
                if spec_b is None:
                    el.set(qn("w:val"), "nil")
                else:
                    el.set(qn("w:val"), "single")
                    el.set(qn("w:sz"), str(spec_b))
                    el.set(qn("w:space"), "0")
                    el.set(qn("w:color"), "111827")

        def _tc_shading(cell, fill_hex: str) -> None:
            tcPr = cell._tc.get_or_add_tcPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:color"), "auto")
            shd.set(qn("w:fill"), fill_hex)
            tcPr.append(shd)

        docx_path = out_path / "benchmark_table.docx"
        doc = Document()
        if caption:
            p_cap = doc.add_paragraph()
            r_cap = p_cap.add_run(caption)
            r_cap.bold = True
            r_cap.font.size = Pt(11)

        n_hdr_rows = 2 if groups else 1
        tbl = doc.add_table(rows=n_hdr_rows + len(rows), cols=len(columns))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER

        hdr_row_idx = 0
        if groups:
            c_cursor = 0
            for grp in groups:
                span = grp["span"]
                c_end = c_cursor + span - 1
                base_cell = tbl.cell(0, c_cursor)
                if span > 1:
                    base_cell = base_cell.merge(tbl.cell(0, c_end))
                p = base_cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                run = p.add_run(grp["label"])
                run.bold = True
                run.font.size = Pt(9.5)
                _tc_borders(base_cell, top=12, bottom=4 if grp["label"] else None)
                c_cursor = c_end + 1
            hdr_row_idx = 1

        for c_idx, h_text in enumerate(display_headers):
            cell = tbl.cell(hdr_row_idx, c_idx)
            p = cell.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(h_text)
            run.bold = True
            run.font.size = Pt(9.5)
            _tc_borders(cell, top=None if groups else 12, bottom=6)

        for r_idx in range(len(rows)):
            is_ours_row = (ours_idx is not None and r_idx == ours_idx)
            is_last_row = (r_idx == len(rows) - 1)
            for c_idx, col in enumerate(columns):
                key = str(col["key"])
                raw = _raw_cell(r_idx, col)
                rank = rank_matrix.get(key, {}).get(r_idx)
                cell = tbl.cell(n_hdr_rows + r_idx, c_idx)
                p = cell.paragraphs[0]
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT if c_idx == 0 else WD_ALIGN_PARAGRAPH.RIGHT
                run = p.add_run(raw)
                run.font.size = Pt(9.5)
                if rank == 1:
                    run.bold = True
                elif rank == 2:
                    run.underline = True
                if is_ours_row and key in deltas:
                    d_info = deltas[key]
                    r_d = p.add_run(f" {d_info['formatted']}")
                    r_d.font.size = Pt(8)
                    r_d.bold = True
                    if d_info["improved"] is True:
                        r_d.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
                    elif d_info["improved"] is False:
                        r_d.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
                    else:
                        r_d.font.color.rgb = RGBColor(0x64, 0x74, 0x8B)
                if is_ours_row:
                    _tc_shading(cell, "F8F4EC")
                _tc_borders(cell, top=None, bottom=12 if is_last_row else None)

        if note:
            p_n = doc.add_paragraph()
            r_n = p_n.add_run(note)
            r_n.italic = True
            r_n.font.size = Pt(8.5)
            r_n.font.color.rgb = RGBColor(0x4B, 0x55, 0x63)

        doc.save(docx_path)
        outputs["docx"] = str(docx_path)

    return {
        "ok": True,
        "outputs": outputs,
        "rankings": rankings,
        "deltas": deltas,
    }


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

    p_bench = sub.add_parser("benchmark", help="生成 NeurIPS/CVPR/ICLR 顶会实验主表（LaTeX/MD/HTML/XLSX/DOCX）")
    p_bench.add_argument("source", type=Path, help="输入 benchmark JSON 规范文件")
    p_bench.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_bench.add_argument("--formats", default="latex,md,html,xlsx,docx", help="逗号分隔输出格式")
    p_bench.add_argument("--json", action="store_true", help="输出结构化 JSON 结果")

    args = parser.parse_args(argv)
    if args.cmd == "benchmark":
        spec = json.loads(args.source.read_text(encoding="utf-8-sig"))
        fmts = tuple(f.strip() for f in str(args.formats).split(",") if f.strip())
        res = build_benchmark_table(spec, args.out_dir, formats=fmts)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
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
