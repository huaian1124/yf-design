"""Markdown 单源论文解析与三端（DOCX + LaTeX + 出版 PDF）一键编排引擎。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """解析轻量 YAML Frontmatter（无外部 PyYAML 依赖，支持字符串、整数、布尔与列表）。"""
    if not text.startswith("---"):
        return {}, text
    lines = text.splitlines()
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw in lines[1:end_idx]:
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if re.match(r"^\s*-\s+", line) and current_list_key:
            val = re.sub(r"^\s*-\s+", "", line).strip().strip("'\"")
            meta.setdefault(current_list_key, []).append(val)
            continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            val = v.strip()
            current_list_key = None
            if not val:
                meta[key] = []
                current_list_key = key
            elif val.startswith("[") and val.endswith("]"):
                items = [x.strip().strip("'\"") for x in val[1:-1].split(",") if x.strip()]
                meta[key] = items
            elif val.lower() in ("true", "false"):
                meta[key] = val.lower() == "true"
            elif re.fullmatch(r"-?\d+", val):
                meta[key] = int(val)
            else:
                meta[key] = val.strip("'\"")
    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def _parse_md_table(lines: list[str]) -> tuple[list[str], list[list[Any]]]:
    def split_row(row: str) -> list[str]:
        s = row.strip().strip("|")
        return [c.strip() for c in s.split("|")]

    headers = split_row(lines[0])
    rows: list[list[Any]] = []
    for raw in lines[2:]:
        cells = split_row(raw)
        parsed: list[Any] = []
        for c in cells:
            if re.fullmatch(r"[-+]?\d+", c):
                parsed.append(int(c))
            elif re.fullmatch(r"[-+]?\d+\.\d+", c):
                parsed.append(float(c))
            else:
                parsed.append(c)
        rows.append(parsed)
    return headers, rows


def parse_markdown_paper(md_text: str) -> dict[str, Any]:
    """将结构化 Markdown 论文解析为 yf-design 统一论文 JSON 规范。"""
    meta, body = _parse_frontmatter(md_text)
    spec: dict[str, Any] = {
        "title": meta.get("title", "未命名论文"),
        "subtitle": meta.get("subtitle"),
        "authors": meta.get("authors", []),
        "affiliation": meta.get("affiliation"),
        "date": meta.get("date"),
        "template": meta.get("template", "cn-paper"),
        "latex_template": meta.get("latex_template", "cn-article"),
        "palette": meta.get("palette", "academic-paper"),
        "columns": int(meta.get("columns", 1)),
        "abstract": meta.get("abstract"),
        "abstract_en": meta.get("abstract_en"),
        "keywords": meta.get("keywords", []),
        "keywords_en": meta.get("keywords_en", []),
        "sections": [],
        "references": [],
    }
    if meta.get("toc"):
        spec["toc"] = True

    lines = body.splitlines()
    i = 0
    current_sec: dict[str, Any] | None = None
    in_refs = False
    pending_caption: str | None = None
    eq_counter = 0

    def ensure_sec(default_heading: str = "正文") -> dict[str, Any]:
        nonlocal current_sec
        if current_sec is None:
            current_sec = {"heading": default_heading, "paragraphs": []}
            spec["sections"].append(current_sec)
        return current_sec

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # 顶层标题（若 frontmatter 未设 title）
        m_h1 = re.match(r"^#\s+(.+)$", stripped)
        if m_h1 and not meta.get("title") and not spec["sections"]:
            spec["title"] = m_h1.group(1).strip()
            i += 1
            continue

        # 二级/三级标题
        m_h = re.match(r"^(#{2,3})\s+(.+)$", stripped)
        if m_h:
            lvl = len(m_h.group(1))
            heading = m_h.group(2).strip()
            if heading in ("参考文献", "References", "REFERENCES"):
                in_refs = True
                i += 1
                continue
            in_refs = False
            if lvl == 2:
                current_sec = {"heading": heading, "paragraphs": []}
                spec["sections"].append(current_sec)
            else:
                parent = ensure_sec()
                sub = {"heading": heading, "paragraphs": []}
                parent.setdefault("subsections", []).append(sub)
                current_sec = sub
            i += 1
            continue

        # 参考文献条目
        if in_refs:
            ref_item = re.sub(r"^(?:[-*]|\d+\.)\s+", "", stripped)
            spec["references"].append(ref_item)
            i += 1
            continue

        # 表注/图注注释或加粗表题
        m_cap = re.match(r"^<!--\s*caption\s*:\s*(.+?)\s*-->$", stripped, re.IGNORECASE)
        if m_cap:
            pending_caption = m_cap.group(1).strip()
            i += 1
            continue
        if re.match(r"^\*\*(?:表|Table)\s*[\d.\-]+\s*.+\*\*$", stripped):
            pending_caption = stripped.strip("*").strip()
            i += 1
            continue

        # 围栏代码块 ```lang ... ```
        if stripped.startswith("```"):
            lang = stripped[3:].strip()
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            code_obj: dict[str, Any] = {"lang": lang, "code": "\n".join(code_lines)}
            if pending_caption:
                code_obj["caption"] = pending_caption
                pending_caption = None
            ensure_sec().setdefault("code_blocks", []).append(code_obj)
            continue

        # 块级公式 $$ ... $$
        if stripped.startswith("$$"):
            eq_lines: list[str] = []
            if stripped.endswith("$$") and len(stripped) > 4:
                expr = stripped[2:-2].strip()
                i += 1
            else:
                first_rem = stripped[2:].strip()
                if first_rem:
                    eq_lines.append(first_rem)
                i += 1
                while i < len(lines) and not lines[i].strip().endswith("$$"):
                    eq_lines.append(lines[i].rstrip())
                    i += 1
                if i < len(lines):
                    tail = lines[i].strip()[:-2].strip()
                    if tail:
                        eq_lines.append(tail)
                    i += 1
                expr = " ".join(eq_lines).strip()
            eq_counter += 1
            lbl_m = re.search(r"\\label\{([^}]+)\}", expr)
            lbl = lbl_m.group(1) if lbl_m else f"eq:{eq_counter}"
            clean_expr = re.sub(r"\\label\{[^}]+\}", "", expr).strip()
            ensure_sec().setdefault("equations", []).append({"expr": clean_expr, "number": str(eq_counter), "label": lbl})
            continue

        # 图片 ![caption](path)
        m_img = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)$", stripped)
        if m_img:
            cap = m_img.group(1).strip() or pending_caption or ""
            pending_caption = None
            ensure_sec().setdefault("figures", []).append({"path": m_img.group(2).strip(), "caption": cap})
            i += 1
            continue

        # Markdown 管道表格
        if "|" in stripped and i + 1 < len(lines) and re.match(r"^\s*\|?[\s:\-|]+\|[\s:\-|]*$", lines[i + 1]):
            tbl_lines = [lines[i], lines[i + 1]]
            i += 2
            while i < len(lines) and "|" in lines[i].strip() and lines[i].strip():
                tbl_lines.append(lines[i])
                i += 1
            headers, rows = _parse_md_table(tbl_lines)
            ensure_sec().setdefault("tables", []).append({
                "caption": pending_caption or "",
                "headers": headers,
                "rows": rows,
            })
            pending_caption = None
            continue

        # 无序列表项
        if re.match(r"^[-*]\s+", stripped):
            bullets: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                bullets.append(re.sub(r"^\s*[-*]\s+", "", lines[i]).strip())
                i += 1
            ensure_sec().setdefault("bullets", []).extend(bullets)
            continue

        # 普通段落（合并连续文本行）
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if not nxt or nxt.startswith(("#", "$$", "![", "<!--", "- ", "* ", "```")) or ("|" in nxt and i + 1 < len(lines) and "---" in lines[i + 1]):
                break
            para_lines.append(nxt)
            i += 1
        ensure_sec().setdefault("paragraphs", []).append(" ".join(para_lines))

    return {k: v for k, v in spec.items() if v is not None}


def compile_markdown_paper(
    md_path: Path,
    out_dir: Path,
    *,
    targets: tuple[str, ...] = ("docx", "latex", "pdf"),
    latex_template: str | None = None,
    palette_name: str | None = None,
    template_docx: Path | None = None,
    visual_audit: bool = False,
) -> dict[str, Any]:
    """由单份 Markdown 论文一键编排输出 JSON、DOCX、LaTeX(+PDF) 与 HTML-PDF 产物。"""
    import docx_builder
    import latex_builder
    import pdf_builder

    spec = parse_markdown_paper(md_path.read_text(encoding="utf-8-sig"))
    if palette_name:
        spec["palette"] = palette_name
    if latex_template:
        spec["latex_template"] = latex_template

    out_dir.mkdir(parents=True, exist_ok=True)
    spec_path = out_dir / f"{md_path.stem}.paper.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    results: dict[str, Any] = {"ok": True, "source": str(md_path), "spec": str(spec_path), "outputs": {}}
    base_dir = md_path.parent

    if "docx" in targets:
        docx_out = out_dir / f"{md_path.stem}.docx"
        d_res = docx_builder.build_docx(
            spec, docx_out,
            palette_name=spec.get("palette"),
            base_dir=base_dir,
            template_docx=template_docx,
            visual_audit=visual_audit,
        )
        results["outputs"]["docx"] = d_res
        results["ok"] = results["ok"] and d_res["ok"]

    if "pdf" in targets:
        pdf_out = out_dir / f"{md_path.stem}.pdf"
        p_res = pdf_builder.build_paper_pdf(
            spec, pdf_out,
            palette_name=spec.get("palette"),
            base_dir=base_dir,
            audit_visual=visual_audit,
        )
        results["outputs"]["pdf"] = p_res
        results["ok"] = results["ok"] and p_res["ok"]

    if "latex" in targets:
        tex_dir = out_dir / "latex"
        tex_dir.mkdir(parents=True, exist_ok=True)
        # 将 Markdown 中引用的本地图片（含子图）复制到 latex 工程目录以保证 \includegraphics 可独立编译
        def _copy_fig_file(item: dict[str, Any]) -> None:
            raw_path = item.get("path")
            if not raw_path:
                return
            src_fig = Path(raw_path)
            if not src_fig.is_absolute():
                src_fig = (base_dir / src_fig).resolve()
            if src_fig.is_file():
                dst_fig = tex_dir / src_fig.name
                dst_fig.write_bytes(src_fig.read_bytes())
                item["path"] = src_fig.name

        def _copy_sec_figs(sec_obj: dict[str, Any]) -> None:
            for fig in sec_obj.get("figures", []):
                _copy_fig_file(fig)
                for sf in fig.get("subfigures", []):
                    if isinstance(sf, dict):
                        _copy_fig_file(sf)
            for sub in sec_obj.get("subsections", []):
                _copy_sec_figs(sub)

        for sec in spec.get("sections", []):
            _copy_sec_figs(sec)
        gen_res = latex_builder.generate_latex_project(
            spec, tex_dir,
            template=spec.get("latex_template", "cn-article"),
            palette_name=spec.get("palette"),
        )
        build_res = latex_builder.compile_latex(
            Path(gen_res["tex"]),
            spec_path=spec_path,
            fallback_pdf=True,
        )
        results["outputs"]["latex"] = {"generate": gen_res, "build": build_res}
        results["ok"] = results["ok"] and gen_res["ok"] and build_res["ok"]

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design Markdown 单源论文解析与 DOCX/LaTeX/PDF 三端编排工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_parse = sub.add_parser("parse", help="将 Markdown 论文解析为统一 JSON 规范")
    p_parse.add_argument("source", type=Path)
    p_parse.add_argument("--out", type=Path)

    p_cmp = sub.add_parser("compile", help="由单份 Markdown 一键产出 DOCX + LaTeX(+PDF) + 出版 PDF")
    p_cmp.add_argument("source", type=Path)
    p_cmp.add_argument("--out-dir", type=Path, required=True)
    p_cmp.add_argument("--targets", default="docx,latex,pdf", help="逗号分隔：docx,latex,pdf")
    p_cmp.add_argument("--latex-template", choices=("cn-article", "cn-thesis", "ieee", "acm", "arxiv"))
    p_cmp.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))
    p_cmp.add_argument("--template-docx", type=Path, help="可选：复用已有高校/期刊 .docx 样式模板")
    p_cmp.add_argument("--visual-audit", action="store_true", help="对 DOCX(经LibreOffice) 与 PDF 开启视觉灰度审计")

    args = parser.parse_args(argv)
    if args.cmd == "parse":
        spec = parse_markdown_paper(args.source.read_text(encoding="utf-8-sig"))
        text = json.dumps(spec, ensure_ascii=False, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        print(text)
        return 0
    if args.cmd == "compile":
        targets = tuple(t.strip().lower() for t in args.targets.split(",") if t.strip())
        res = compile_markdown_paper(
            args.source, args.out_dir,
            targets=targets,
            latex_template=args.latex_template,
            palette_name=args.palette,
            template_docx=args.template_docx,
            visual_audit=args.visual_audit,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
