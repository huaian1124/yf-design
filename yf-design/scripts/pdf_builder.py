"""出版级 PDF 排版（HTML/CSS Paged Media → Playwright）与 PDF 拆合/转图/元信息/灰度视觉审计引擎（PyMuPDF）。"""
from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import aesthetic_audit
from palette import ALL_PALETTES, resolve_theme


def _inline_image_data_uri(img_path: Path) -> str:
    mime = mimetypes.guess_type(img_path.name)[0] or "image/png"
    b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def render_paper_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
) -> str:
    """将结构化论文/报告 JSON 渲染为支持单/双栏、学术三线表、公式编号与 @page 页码的出版级 HTML。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    columns = int(spec.get("columns", 1))
    page_size = str(spec.get("page_size", "A4"))
    title = html.escape(spec.get("title", "未命名论文"))
    subtitle = html.escape(spec.get("subtitle", "")) if spec.get("subtitle") else ""
    authors_raw = spec.get("authors", [])
    authors = "，".join(authors_raw) if isinstance(authors_raw, list) else str(authors_raw)
    meta_line = " · ".join(x for x in (spec.get("affiliation"), spec.get("date")) if x)
    running_header = html.escape((spec.get("running_header") or spec.get("title", ""))[:44])
    root_dir = base_dir or Path.cwd()

    fig_idx = 0
    tbl_idx = 0
    eq_idx = 0
    body_parts: list[str] = []

    def _emit_section(sec: dict[str, Any], level: int = 2) -> None:
        nonlocal fig_idx, tbl_idx, eq_idx
        tag = f"h{min(4, level)}"
        if sec.get("heading"):
            body_parts.append(f"<{tag}>{html.escape(sec['heading'])}</{tag}>")
        for p in sec.get("paragraphs", []):
            body_parts.append(f"<p>{html.escape(p)}</p>")
        if sec.get("bullets"):
            items = "".join(f"<li>{html.escape(b)}</li>" for b in sec["bullets"])
            body_parts.append(f"<ul>{items}</ul>")
        for eq in sec.get("equations", []):
            eq_idx += 1
            expr = eq["expr"] if isinstance(eq, dict) else str(eq)
            num = eq.get("number", str(eq_idx)) if isinstance(eq, dict) else str(eq_idx)
            num_str = str(num) if str(num).startswith("(") else f"({num})"
            body_parts.append(
                f'<div class="eq-row"><span class="eq-expr">{html.escape(expr)}</span>'
                f'<span class="eq-num">{html.escape(num_str)}</span></div>'
            )
        for tbl in sec.get("tables", []):
            tbl_idx += 1
            cap = html.escape(tbl.get("caption") or f"表 {tbl_idx}")
            ths = "".join(f"<th>{html.escape(str(h))}</th>" for h in tbl.get("headers", []))
            trs = []
            for r in tbl.get("rows", []):
                tds = "".join(
                    f'<td class="{"num" if isinstance(v, (int, float)) else ""}">{html.escape(str(v))}</td>'
                    for v in r
                )
                trs.append(f"<tr>{tds}</tr>")
            body_parts.append(
                f'<figure class="tbl-block"><figcaption>{cap}</figcaption>'
                f'<table><thead><tr>{ths}</tr></thead><tbody>{"".join(trs)}</tbody></table></figure>'
            )
        for fig in sec.get("figures", []):
            fig_idx += 1
            img_path = Path(fig["path"])
            if not img_path.is_absolute():
                img_path = (root_dir / img_path).resolve()
            if not img_path.is_file():
                raise FileNotFoundError(f"插图文件不存在：{img_path}")
            uri = _inline_image_data_uri(img_path)
            cap = html.escape(fig.get("caption") or f"图 {fig_idx}")
            body_parts.append(
                f'<figure class="fig-block"><img src="{uri}" alt="{cap}"/><figcaption>{cap}</figcaption></figure>'
            )
        for sub in sec.get("subsections", []):
            _emit_section(sub, level + 1)

    for sec in spec.get("sections", []):
        _emit_section(sec, level=2)

    refs = spec.get("references", [])
    if refs:
        ref_items = []
        for idx, r in enumerate(refs, start=1):
            t = str(r).strip()
            pref = "" if t.startswith("[") else f"[{idx}] "
            ref_items.append(f"<li>{html.escape(pref + t)}</li>")
        body_parts.append(f'<section class="refs"><h2>参考文献</h2><ol class="ref-list">{"".join(ref_items)}</ol></section>')

    abstract_html = ""
    if spec.get("abstract") or spec.get("keywords"):
        kw_raw = spec.get("keywords")
        kw_str = "；".join(kw_raw) if isinstance(kw_raw, list) else (kw_raw or "")
        abstract_html = '<section class="abstract">'
        if spec.get("abstract"):
            abstract_html += f'<p><strong>摘要：</strong>{html.escape(spec["abstract"])}</p>'
        if kw_str:
            abstract_html += f'<p class="keywords"><strong>关键词：</strong>{html.escape(kw_str)}</p>'
        abstract_html += "</section>"

    col_css = "column-count: 2; column-gap: 7mm;" if columns == 2 else ""
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<title>{title}</title>
<style>
@page {{
  size: {page_size};
  margin: 22mm 20mm 22mm 20mm;
  @top-right {{ content: "{running_header}"; font-size: 8.5pt; color: {theme['semantic']['text_secondary']}; }}
  @bottom-center {{ content: counter(page) " / " counter(pages); font-size: 8.5pt; color: {theme['semantic']['text_secondary']}; }}
}}
@page :first {{
  @top-right {{ content: none; }}
}}
:root {{
  --bg: {theme['bg']};
  --ink: {theme['ink']};
  --muted: {theme['semantic']['text_secondary']};
  --accent: {theme['accent']};
  --accent-soft: {theme['accent_scale']['50']};
  --border: {theme['semantic']['border_subtle']};
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: 'Noto Serif SC', 'SimSun', 'Songti SC', 'Times New Roman', serif;
  font-size: {'9.5pt' if columns == 2 else '10.5pt'};
  line-height: {'1.48' if columns == 2 else '1.62'};
  font-kerning: normal;
  font-optical-sizing: auto;
  text-rendering: optimizeLegibility;
}}
header.paper-head {{
  text-align: center;
  padding-bottom: 12pt;
  margin-bottom: 14pt;
  border-bottom: 1.5pt solid var(--accent);
}}
header.paper-head h1 {{
  margin: 0 0 6pt;
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 18pt;
  line-height: 1.25;
  text-wrap: balance;
  color: var(--ink);
}}
.subtitle {{ margin: 0 0 6pt; font-size: 11pt; color: var(--muted); }}
.authors {{ margin: 0 0 3pt; font-size: 10.5pt; font-weight: 600; }}
.meta {{ margin: 0; font-size: 9pt; color: var(--muted); }}
.abstract {{
  background: var(--accent-soft);
  border-left: 2.5pt solid var(--accent);
  padding: 9pt 12pt;
  margin: 0 0 14pt;
  font-size: 9.5pt;
  line-height: 1.5;
}}
.abstract p {{ margin: 0 0 4pt; text-indent: 0; }}
.abstract p:last-child {{ margin-bottom: 0; }}
main.paper-body {{ {col_css} }}
h2 {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 12.5pt;
  color: var(--accent);
  margin: 14pt 0 6pt;
  break-after: avoid;
  page-break-after: avoid;
}}
h3 {{
  font-family: 'Noto Sans SC', 'SimHei', 'Microsoft YaHei', sans-serif;
  font-size: 11pt;
  color: var(--ink);
  margin: 10pt 0 4pt;
  break-after: avoid;
}}
p {{
  margin: 0 0 6pt;
  text-indent: 2em;
  text-align: justify;
  orphans: 3;
  widows: 3;
}}
ul {{ margin: 4pt 0 8pt; padding-left: 1.4em; }}
li {{ margin-bottom: 3pt; }}
.eq-row {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin: 8pt 0;
  break-inside: avoid;
}}
.eq-expr {{ flex: 1; text-align: center; font-style: italic; font-family: 'Cambria Math', 'Times New Roman', serif; }}
.eq-num {{ font-variant-numeric: tabular-nums; font-size: 9.5pt; color: var(--muted); min-width: 3em; text-align: right; }}
figure.tbl-block, figure.fig-block {{
  margin: 10pt 0;
  break-inside: avoid;
  page-break-inside: avoid;
}}
figure.tbl-block figcaption, figure.fig-block figcaption {{
  text-align: center;
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-size: 9pt;
  font-weight: 600;
  color: var(--ink);
  margin: 4pt 0;
}}
figure.fig-block img {{
  display: block;
  max-width: 100%;
  height: auto;
  margin: 0 auto;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  border-top: 1.4pt solid var(--accent);
  border-bottom: 1.4pt solid var(--accent);
  font-size: 9pt;
}}
thead th {{
  border-bottom: 0.8pt solid var(--accent);
  padding: 4.5pt 6pt;
  text-align: center;
  font-family: 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
  font-weight: 700;
}}
tbody td {{
  padding: 4pt 6pt;
  text-align: left;
  border: none;
}}
tbody td.num {{
  text-align: right;
  font-variant-numeric: tabular-nums;
}}
.ref-list {{
  list-style: none;
  padding-left: 0;
  margin: 4pt 0 0;
  font-size: 8.8pt;
  line-height: 1.42;
}}
.ref-list li {{
  padding-left: 2.2em;
  text-indent: -2.2em;
  margin-bottom: 3pt;
}}
</style>
</head>
<body>
<header class="paper-head">
  <h1>{title}</h1>
  {f'<p class="subtitle">{subtitle}</p>' if subtitle else ''}
  {f'<p class="authors">{html.escape(authors)}</p>' if authors else ''}
  {f'<p class="meta">{html.escape(meta_line)}</p>' if meta_line else ''}
</header>
{abstract_html}
<main class="paper-body">
{''.join(body_parts)}
</main>
</body>
</html>"""


def html_to_pdf(
    html_text: str,
    out_pdf: Path,
    *,
    page_format: str = "A4",
    landscape: bool = False,
) -> Path:
    """复用 poster.open_browser() 将出版级 HTML 无头渲染为带背景色与 @page 页码的 PDF。"""
    import poster

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with poster.open_browser() as browser:
        page = browser.new_page(offline=True)
        try:
            page.set_content(html_text, wait_until="load")
            page.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
            page.pdf(
                path=str(out_pdf),
                format=page_format,
                landscape=landscape,
                print_background=True,
                prefer_css_page_size=True,
            )
        finally:
            page.close()
    return out_pdf


def pdf_to_images(pdf_path: Path, out_dir: Path, *, dpi: int = 150) -> list[Path]:
    """用 PyMuPDF 将 PDF 每页栅格化为 PNG 以便目视审阅与灰度审计。"""
    import pymupdf

    out_dir.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []
    zoom = dpi / 72.0
    mat = pymupdf.Matrix(zoom, zoom)
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(matrix=mat, alpha=False)
            target = out_dir / f"page-{idx:03d}.png"
            pix.save(str(target))
            saved.append(target)
    return saved


def inspect_pdf(pdf_path: Path) -> dict[str, Any]:
    """检查 PDF 页数、尺寸、字体嵌入、文本可提取性与空白页。"""
    import pymupdf

    issues: list[dict[str, Any]] = []
    pages_info: list[dict[str, Any]] = []
    with pymupdf.open(pdf_path) as doc:
        for idx, page in enumerate(doc, start=1):
            rect = page.rect
            text = page.get_text("text").strip()
            fonts = page.get_fonts()
            if not text and len(page.get_images()) == 0:
                issues.append({"page": idx, "code": "blank-page", "detail": f"第 {idx} 页无文字且无图片"})
            pages_info.append({
                "page": idx,
                "width_pt": round(rect.width, 1),
                "height_pt": round(rect.height, 1),
                "chars": len(text),
                "images": len(page.get_images()),
                "fonts": len(fonts),
            })
        meta = dict(doc.metadata or {})
        page_count = len(doc)
    return {
        "ok": len(issues) == 0 and page_count > 0,
        "pages": page_count,
        "metadata": meta,
        "page_details": pages_info,
        "issues": issues,
    }


def merge_pdfs(inputs: list[Path], out_pdf: Path) -> dict[str, Any]:
    """合并多个 PDF 并返回页数统计。"""
    import pymupdf

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    merged = pymupdf.open()
    try:
        for src in inputs:
            with pymupdf.open(src) as part:
                merged.insert_pdf(part)
        merged.save(str(out_pdf))
        total = len(merged)
    finally:
        merged.close()
    return {"ok": True, "output": str(out_pdf), "inputs": len(inputs), "pages": total}


def split_pdf(src_pdf: Path, out_pdf: Path, *, start_page: int, end_page: int) -> dict[str, Any]:
    """按 1-based 闭区间 [start_page, end_page] 截取 PDF 子文档。"""
    import pymupdf

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open(src_pdf) as src:
        total = len(src)
        s = max(1, start_page)
        e = min(total, end_page)
        if s > e:
            raise ValueError(f"非法页码区间 {start_page}..{end_page}（总页数 {total}）")
        out_doc = pymupdf.open()
        try:
            out_doc.insert_pdf(src, from_page=s - 1, to_page=e - 1)
            out_doc.save(str(out_pdf))
            kept = len(out_doc)
        finally:
            out_doc.close()
    return {"ok": True, "output": str(out_pdf), "pages": kept, "range": [s, e]}


def build_paper_pdf(
    spec: dict[str, Any],
    out_pdf: Path,
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
    audit_visual: bool = False,
) -> dict[str, Any]:
    """一站式由论文 JSON 生成出版级 PDF、保存同源 HTML、执行结构审计并可选生成灰度对照图。"""
    html_text = render_paper_html(spec, palette_name=palette_name, base_dir=base_dir)
    html_path = out_pdf.with_suffix(".html")
    html_path.parent.mkdir(parents=True, exist_ok=True)
    html_path.write_text(html_text, encoding="utf-8")
    html_to_pdf(html_text, out_pdf, page_format=str(spec.get("page_size", "A4")))
    info = inspect_pdf(out_pdf)
    result: dict[str, Any] = {
        "ok": info["ok"],
        "output": str(out_pdf),
        "html": str(html_path),
        "inspect": info,
    }
    if audit_visual:
        preview_dir = out_pdf.parent / f"{out_pdf.stem}_pages"
        pngs = pdf_to_images(out_pdf, preview_dir, dpi=140)
        sheet = preview_dir / "overview-aesthetic.png"
        result["visual_audit"] = aesthetic_audit.audit_targets(pngs, out_sheet=sheet)
        result["preview_pages"] = [str(p) for p in pngs]
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 出版级 PDF 排版与处理审计工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_render = sub.add_parser("render", help="将论文/报告 JSON 或 HTML 渲染为出版级 PDF")
    p_render.add_argument("source", type=Path, help="输入 .json 或 .html")
    p_render.add_argument("--out", type=Path, required=True, help="输出 .pdf 路径")
    p_render.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))
    p_render.add_argument("--audit", action="store_true", help="导出后栅格化并跑灰度层次审计")

    p_ins = sub.add_parser("inspect", help="核查 PDF 页数、尺寸、文本、图片与空白页")
    p_ins.add_argument("target", type=Path)

    p_img = sub.add_parser("to-images", help="将 PDF 每页导出为 PNG 供目视审阅")
    p_img.add_argument("target", type=Path)
    p_img.add_argument("--out-dir", type=Path, required=True)
    p_img.add_argument("--dpi", type=int, default=150)

    p_merge = sub.add_parser("merge", help="合并多个 PDF")
    p_merge.add_argument("inputs", nargs="+", type=Path)
    p_merge.add_argument("--out", type=Path, required=True)

    p_split = sub.add_parser("split", help="按页码区间拆分 PDF")
    p_split.add_argument("source", type=Path)
    p_split.add_argument("--start", type=int, required=True)
    p_split.add_argument("--end", type=int, required=True)
    p_split.add_argument("--out", type=Path, required=True)

    args = parser.parse_args(argv)
    if args.cmd == "render":
        if args.source.suffix.lower() == ".json":
            spec = json.loads(args.source.read_text(encoding="utf-8-sig"))
            res = build_paper_pdf(spec, args.out, palette_name=args.palette, base_dir=args.source.parent, audit_visual=args.audit)
        else:
            html_to_pdf(args.source.read_text(encoding="utf-8-sig"), args.out)
            res = {"ok": True, "output": str(args.out), "inspect": inspect_pdf(args.out)}
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "inspect":
        res = inspect_pdf(args.target)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "to-images":
        imgs = pdf_to_images(args.target, args.out_dir, dpi=args.dpi)
        print(json.dumps({"ok": True, "pages": [str(p) for p in imgs]}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "merge":
        print(json.dumps(merge_pdfs(args.inputs, args.out), ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "split":
        print(json.dumps(split_pdf(args.source, args.out, start_page=args.start, end_page=args.end), ensure_ascii=False, indent=2))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
