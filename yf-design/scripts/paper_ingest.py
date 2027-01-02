"""Markdown 单源论文解析与三端（DOCX + LaTeX + 出版 PDF）一键编排引擎。"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES
import gbt7714
import thesis_presets

_CITE_TOKEN_RE = re.compile(r"\[@([A-Za-z0-9_:\-.;\s@]+)\]")
_TAIL_LABEL_RE = re.compile(r"\s*\{#([A-Za-z0-9_:\-]+)\}\s*$")
_FOOTNOTE_DEF_RE = re.compile(r"^\[\^([^\]]+)\]:\s*(.+)$")


def _strip_tail_label(text: str) -> tuple[str, str | None]:
    """剥离行尾 `{#label}` 锚点标记并返回 `(clean_text, label)`。"""
    m = _TAIL_LABEL_RE.search(text)
    if not m:
        return text.strip(), None
    return text[: m.start()].strip(), m.group(1)


def _extract_cite_keys_from_match(inner: str) -> list[str]:
    keys: list[str] = []
    for part in inner.split(";"):
        k = part.strip().lstrip("@").strip()
        if k:
            keys.append(k)
    return keys


def _clean_bibtex_value(raw: str) -> str:
    """清理 BibTeX 字段值：折叠多行空白并去除非转义保护花括号。"""
    s = re.sub(r"\s+", " ", raw).strip()
    out: list[str] = []
    i = 0
    n = len(s)
    while i < n:
        ch = s[i]
        if ch == "\\" and i + 1 < n and s[i + 1] in ("{", "}"):
            out.append(s[i + 1])
            i += 2
            continue
        if ch in ("{", "}"):
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out).strip()


def parse_bibtex(text: str) -> list[dict[str, Any]]:
    """纯标准库 BibTeX 解析器：委托 gbt7714.parse_bibtex_entries 解析并保留完整标准字段。"""
    return gbt7714.parse_bibtex_entries(text)


def _parse_yaml_scalar(val: str) -> Any:
    if val.startswith("[") and val.endswith("]"):
        return [x.strip().strip("'\"") for x in val[1:-1].split(",") if x.strip()]
    if val.lower() in ("true", "false"):
        return val.lower() == "true"
    if re.fullmatch(r"-?\d+", val):
        return int(val)
    return val.strip("'\"")


def _collect_yaml_block_scalar(
    fm_lines: list[str],
    start_idx: int,
    parent_indent: int,
    style: str,
) -> tuple[str, int]:
    """收集 YAML 多行块标量（| / |- / > / >-）并按公共最小缩进反缩进拼接。"""
    block_lines: list[str] = []
    idx = start_idx
    while idx < len(fm_lines):
        raw = fm_lines[idx]
        if not raw.strip():
            block_lines.append("")
            idx += 1
            continue
        cur_indent = len(raw) - len(raw.lstrip(" \t"))
        if cur_indent > parent_indent:
            block_lines.append(raw.rstrip())
            idx += 1
        else:
            break

    while block_lines and not block_lines[-1].strip():
        block_lines.pop()

    non_empty_indents = [len(ln) - len(ln.lstrip(" \t")) for ln in block_lines if ln.strip()]
    min_indent = min(non_empty_indents) if non_empty_indents else 0
    dedented = [ln[min_indent:] if ln.strip() else "" for ln in block_lines]

    if style == ">":
        paras: list[str] = []
        cur_para: list[str] = []
        for ln in dedented:
            if not ln.strip():
                if cur_para:
                    paras.append(" ".join(cur_para))
                    cur_para = []
            else:
                cur_para.append(ln.strip())
        if cur_para:
            paras.append(" ".join(cur_para))
        return "\n\n".join(paras), idx

    return "\n".join(dedented), idx


def _parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """解析轻量 YAML Frontmatter（无外部 PyYAML 依赖，支持字符串、多行块标量 |/>、整数、布尔、列表与一层嵌套映射）。"""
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
    current_block_key: str | None = None
    fm_lines = lines[1:end_idx]
    idx = 0
    block_scalar_re = re.compile(r"^([|>])([-+]?)(?:\s+#.*)?$")
    while idx < len(fm_lines):
        raw = fm_lines[idx]
        line = raw.rstrip()
        if not line.strip() or line.lstrip().startswith("#"):
            idx += 1
            continue
        line_indent = len(raw) - len(raw.lstrip(" \t"))
        is_indented = line_indent > 0
        if is_indented and current_block_key:
            if re.match(r"^\s*-\s+", line):
                val = re.sub(r"^\s*-\s+", "", line).strip().strip("'\"")
                if not isinstance(meta.get(current_block_key), list):
                    meta[current_block_key] = []
                meta[current_block_key].append(val)
                idx += 1
                continue
            if ":" in line:
                sk, sv = line.strip().split(":", 1)
                skey = sk.strip()
                sval = sv.strip()
                if not isinstance(meta.get(current_block_key), dict):
                    meta[current_block_key] = {}
                m_blk = block_scalar_re.match(sval)
                if m_blk:
                    scalar_text, next_idx = _collect_yaml_block_scalar(
                        fm_lines, idx + 1, line_indent, m_blk.group(1)
                    )
                    meta[current_block_key][skey] = scalar_text
                    idx = next_idx
                    continue
                meta[current_block_key][skey] = _parse_yaml_scalar(sval) if sval else ""
                idx += 1
                continue
        if ":" in line:
            k, v = line.split(":", 1)
            key = k.strip()
            val = v.strip()
            current_block_key = None
            m_blk = block_scalar_re.match(val)
            if m_blk:
                scalar_text, next_idx = _collect_yaml_block_scalar(
                    fm_lines, idx + 1, line_indent, m_blk.group(1)
                )
                meta[key] = scalar_text
                idx = next_idx
                continue
            if not val:
                meta[key] = []
                current_block_key = key
            else:
                meta[key] = _parse_yaml_scalar(val)
        idx += 1
    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def _parse_md_table(lines: list[str]) -> tuple[list[str], list[list[Any]]]:
    def split_row(row: str) -> list[str]:
        s = row.strip()
        if s.startswith("|"):
            s = s[1:]
        if s.endswith("|") and not s.endswith(r"\|"):
            s = s[:-1]
        return [c.strip().replace(r"\|", "|") for c in re.split(r"(?<!\\)\|", s)]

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
    raw_tpl = meta.get("template")
    raw_latex_tpl = meta.get("latex_template")
    if raw_tpl and not raw_latex_tpl and thesis_presets.is_thesis_template(str(raw_tpl)):
        resolved_tpl = str(raw_tpl)
        resolved_latex_tpl = str(raw_tpl)
    elif raw_latex_tpl and not raw_tpl and thesis_presets.is_thesis_template(str(raw_latex_tpl)):
        resolved_tpl = str(raw_latex_tpl)
        resolved_latex_tpl = str(raw_latex_tpl)
    else:
        resolved_tpl = str(raw_tpl or "cn-paper")
        resolved_latex_tpl = str(raw_latex_tpl or "cn-article")

    raw_authors = meta.get("authors")
    if isinstance(raw_authors, str):
        authors_list = [a.strip() for a in re.split(r"[、，,;；]+", raw_authors) if a.strip()]
    elif isinstance(raw_authors, list):
        authors_list = [str(a).strip() for a in raw_authors if str(a).strip()]
    else:
        authors_list = []

    raw_single_author = meta.get("author")
    if not authors_list and raw_single_author:
        if isinstance(raw_single_author, list):
            authors_list = [str(a).strip() for a in raw_single_author if str(a).strip()]
        else:
            authors_list = [a.strip() for a in re.split(r"[、，,;；]+", str(raw_single_author)) if a.strip()]

    spec: dict[str, Any] = {
        "title": meta.get("title", "未命名论文"),
        "subtitle": meta.get("subtitle"),
        "authors": authors_list,
        "affiliation": meta.get("affiliation"),
        "date": meta.get("date"),
        "template": resolved_tpl,
        "latex_template": resolved_latex_tpl,
        "palette": meta.get("palette", "academic-paper"),
        "columns": int(meta.get("columns", 1)),
        "abstract": meta.get("abstract"),
        "abstract_en": meta.get("abstract_en"),
        "keywords": meta.get("keywords", []),
        "keywords_en": meta.get("keywords_en", []),
        "sections": [],
        "references": [],
        "footnotes": {},
    }
    if raw_single_author:
        spec["author"] = raw_single_author
    if meta.get("toc"):
        spec["toc"] = True
    if meta.get("bibliography"):
        spec["bibliography"] = meta["bibliography"]
    if isinstance(meta.get("thesis_meta"), dict):
        spec["thesis_meta"] = meta["thesis_meta"]
    for extra_key in (
        "university",
        "degree",
        "school",
        "department",
        "major",
        "student_id",
        "advisor",
        "co_advisor",
        "title_en",
        "classification",
        "udc",
        "declaration",
        "acknowledgements",
        "chapter_numbering",
        "bib_style",
        "cite_superscript",
        "running_header",
    ):
        if extra_key in meta and meta[extra_key] is not None and meta[extra_key] != []:
            spec[extra_key] = meta[extra_key]

    lines = body.splitlines()
    i = 0
    current_h2: dict[str, Any] | None = None
    current_sec: dict[str, Any] | None = None
    in_refs = False
    in_special_field: str | None = None
    uses_h1_chapters = False
    pending_caption: str | None = None
    pending_label: str | None = None
    pending_note: str | None = None
    eq_counter = 0

    def ensure_sec(default_heading: str = "正文") -> dict[str, Any]:
        nonlocal current_h2, current_sec
        if current_sec is None:
            current_h2 = {"heading": default_heading, "paragraphs": []}
            spec["sections"].append(current_h2)
            current_sec = current_h2
        return current_sec

    def append_block_item(list_key: str, block_type: str, item: Any) -> None:
        sec_obj = ensure_sec()
        arr = sec_obj.setdefault(list_key, [])
        item_idx = len(arr)
        arr.append(item)
        sec_obj.setdefault("blocks", []).append({"type": block_type, "index": item_idx})

    def extend_block_list(list_key: str, block_type: str, items: list[Any]) -> None:
        if not items:
            return
        sec_obj = ensure_sec()
        arr = sec_obj.setdefault(list_key, [])
        old_len = len(arr)
        arr.extend(items)
        sec_obj.setdefault("blocks", []).append({"type": block_type, "start": old_len, "end": len(arr)})

    while i < len(lines):
        line = lines[i].rstrip()
        stripped = line.strip()
        if not stripped:
            i += 1
            continue

        # 顶层标题（若 frontmatter 未设 title 且尚无章节，则作为论文总标题；否则作为一级章标题）
        m_h1 = re.match(r"^#\s+(.+)$", stripped)
        if m_h1:
            h1_text = m_h1.group(1).strip()
            if not meta.get("title") and not spec["sections"] and in_special_field is None:
                spec["title"] = h1_text
                i += 1
                continue
            in_special_field = None
            if h1_text in ("参考文献", "References", "REFERENCES"):
                in_refs = True
                i += 1
                continue
            if h1_text in ("摘要", "中文摘要"):
                in_refs = False
                in_special_field = "abstract"
                i += 1
                continue
            if h1_text.lower() == "abstract":
                in_refs = False
                in_special_field = "abstract_en"
                i += 1
                continue
            if h1_text in ("致谢", "致 谢", "Acknowledgements", "Acknowledgments"):
                in_refs = False
                in_special_field = "acknowledgements"
                i += 1
                continue
            in_refs = False
            uses_h1_chapters = True
            current_h2 = {"heading": h1_text, "paragraphs": []}
            spec["sections"].append(current_h2)
            current_sec = current_h2
            i += 1
            continue

        # 二级/三级标题
        m_h = re.match(r"^(#{2,3})\s+(.+)$", stripped)
        if m_h:
            lvl = len(m_h.group(1))
            heading = m_h.group(2).strip()
            in_special_field = None
            if heading in ("参考文献", "References", "REFERENCES"):
                in_refs = True
                i += 1
                continue
            if lvl == 2 and heading in ("摘要", "中文摘要") and not spec.get("abstract"):
                in_refs = False
                in_special_field = "abstract"
                i += 1
                continue
            if lvl == 2 and heading.lower() == "abstract" and not spec.get("abstract_en"):
                in_refs = False
                in_special_field = "abstract_en"
                i += 1
                continue
            if lvl == 2 and heading in ("致谢", "致 谢", "Acknowledgements", "Acknowledgments") and not spec.get("acknowledgements"):
                in_refs = False
                in_special_field = "acknowledgements"
                i += 1
                continue
            in_refs = False
            if lvl == 2 and not uses_h1_chapters:
                current_h2 = {"heading": heading, "paragraphs": []}
                spec["sections"].append(current_h2)
                current_sec = current_h2
            else:
                if current_h2 is None:
                    current_h2 = {"heading": "正文", "paragraphs": []}
                    spec["sections"].append(current_h2)
                sub = {"heading": heading, "paragraphs": []}
                current_h2.setdefault("subsections", []).append(sub)
                current_sec = sub
            i += 1
            continue

        # 脚注定义 [^id]: 说明文本（优先于 in_refs 判断，兼容脚注写在参考文献之后）
        m_fn = _FOOTNOTE_DEF_RE.match(stripped)
        if m_fn:
            spec["footnotes"][m_fn.group(1).strip()] = m_fn.group(2).strip()
            i += 1
            continue

        # 参考文献条目
        if in_refs:
            ref_item = re.sub(r"^(?:[-*]|\d+\.)\s+", "", stripped)
            spec["references"].append(ref_item)
            i += 1
            continue

        # Markdown 原生并排子图块 :::subfigures ... :::
        m_fence_sub = re.match(r"^:::subfigures\b(.*)$", stripped, re.IGNORECASE)
        if m_fence_sub:
            attr_str = m_fence_sub.group(1) or ""
            attrs: dict[str, str] = {}
            for am in re.finditer(r'([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))', attr_str):
                val = am.group(2) if am.group(2) is not None else (am.group(3) if am.group(3) is not None else am.group(4))
                attrs[am.group(1).lower()] = val
            sf_cap_raw = attrs.get("caption") or pending_caption or ""
            sf_cap, cap_lbl = _strip_tail_label(sf_cap_raw)
            sf_lbl = attrs.get("label") or cap_lbl or pending_label
            sf_ncols = int(attrs["ncols"]) if attrs.get("ncols") and attrs["ncols"].isdigit() else None
            pending_caption = None
            pending_label = None
            i += 1
            subfigs_fence: list[dict[str, Any]] = []
            while i < len(lines):
                sf_line = lines[i].strip()
                if sf_line == ":::":
                    i += 1
                    break
                if not sf_line:
                    i += 1
                    continue
                m_sf = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?$", sf_line)
                if m_sf:
                    sf_item: dict[str, Any] = {"path": m_sf.group(2).strip(), "caption": m_sf.group(1).strip()}
                    if m_sf.group(3):
                        sf_item["label"] = m_sf.group(3)
                    subfigs_fence.append(sf_item)
                i += 1
            if subfigs_fence:
                fig_obj: dict[str, Any] = {"caption": sf_cap, "subfigures": subfigs_fence}
                if sf_lbl:
                    fig_obj["label"] = sf_lbl
                if sf_ncols is not None:
                    fig_obj["ncols"] = sf_ncols
                append_block_item("figures", "figure", fig_obj)
            continue

        # 围栏学术框 :::theorem / :::lemma / :::algorithm / :::note ... :::
        m_callout = re.match(r"^:::(theorem|lemma|algorithm|note)(?:\s+(.*))?$", stripped, re.IGNORECASE)
        if m_callout:
            c_kind = m_callout.group(1).lower()
            c_attr_str = m_callout.group(2) or ""
            c_attrs: dict[str, str] = {}
            for am in re.finditer(r'([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))', c_attr_str):
                val = am.group(2) if am.group(2) is not None else (am.group(3) if am.group(3) is not None else am.group(4))
                c_attrs[am.group(1).lower()] = val
            c_title_raw = c_attrs.get("title") or pending_caption or ""
            c_title, title_lbl = _strip_tail_label(c_title_raw)
            c_lbl = c_attrs.get("label") or title_lbl or pending_label
            pending_caption = None
            pending_label = None
            i += 1
            c_body_lines: list[str] = []
            while i < len(lines):
                c_line = lines[i].rstrip()
                if c_line.strip() == ":::":
                    i += 1
                    break
                c_body_lines.append(c_line)
                i += 1
            callout_obj: dict[str, Any] = {
                "kind": c_kind,
                "title": c_title,
                "label": c_lbl or "",
                "body": "\n".join(c_body_lines).strip(),
            }
            append_block_item("callouts", "callout", callout_obj)
            continue

        # 表注/图注注释或加粗表题
        m_subfigs = re.match(r"^<!--\s*subfigures(?:\s*:\s*(.*?))?\s*-->$", stripped, re.IGNORECASE)
        if m_subfigs:
            raw_total_cap = (m_subfigs.group(1) or "").strip() or pending_caption or ""
            sf_total_cap, cap_lbl = _strip_tail_label(raw_total_cap)
            sf_lbl = cap_lbl or pending_label
            pending_caption = None
            pending_label = None
            i += 1
            subfigs: list[dict[str, Any]] = []
            while i < len(lines):
                sf_line = lines[i].strip()
                if not sf_line:
                    if subfigs:
                        break
                    i += 1
                    continue
                m_sf = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?$", sf_line)
                if not m_sf:
                    break
                sf_item = {"path": m_sf.group(2).strip(), "caption": m_sf.group(1).strip()}
                if m_sf.group(3):
                    sf_item["label"] = m_sf.group(3)
                subfigs.append(sf_item)
                i += 1
            if subfigs:
                fig_obj = {"caption": sf_total_cap, "subfigures": subfigs}
                if sf_lbl:
                    fig_obj["label"] = sf_lbl
                append_block_item("figures", "figure", fig_obj)
            continue
        m_note_comment = re.match(r"^<!--\s*note\s*:\s*(.+?)\s*-->$", stripped, re.IGNORECASE)
        if m_note_comment:
            pending_note = m_note_comment.group(1).strip()
            i += 1
            continue
        m_lbl_comment = re.match(r"^<!--\s*label\s*:\s*([A-Za-z0-9_:\-]+)\s*-->$", stripped, re.IGNORECASE)
        if m_lbl_comment:
            pending_label = m_lbl_comment.group(1).strip()
            i += 1
            continue
        m_cap = re.match(r"^<!--\s*caption\s*:\s*(.+?)\s*-->$", stripped, re.IGNORECASE)
        if m_cap:
            cap_clean, cap_lbl = _strip_tail_label(m_cap.group(1).strip())
            pending_caption = cap_clean
            if cap_lbl:
                pending_label = cap_lbl
            i += 1
            continue
        m_bold_cap = re.match(r"^\*\*((?:表|Table)\s*[\d.\-]+\s*.+?)\*\*(?:\s*\{#([A-Za-z0-9_:\-]+)\})?$", stripped)
        if m_bold_cap:
            cap_clean, cap_lbl = _strip_tail_label(m_bold_cap.group(1).strip())
            pending_caption = cap_clean
            if m_bold_cap.group(2) or cap_lbl:
                pending_label = m_bold_cap.group(2) or cap_lbl
            i += 1
            continue

        # 围栏代码块 ```lang [title="..." / caption="..." / label="..."] ... ```
        if stripped.startswith("```"):
            fence_info = stripped[3:].strip()
            lang = ""
            fence_attrs: dict[str, str] = {}
            if fence_info:
                m_lang = re.match(r"^([A-Za-z0-9_+#.\-]+)(?:\s+(.*))?$", fence_info)
                if m_lang:
                    lang = m_lang.group(1).strip()
                    attr_rest = (m_lang.group(2) or "").strip()
                else:
                    attr_rest = fence_info
                for am in re.finditer(r'([A-Za-z_][A-Za-z0-9_\-]*)\s*=\s*(?:"([^"]*)"|\'([^\']*)\'|(\S+))', attr_rest):
                    aval = am.group(2) if am.group(2) is not None else (am.group(3) if am.group(3) is not None else am.group(4))
                    fence_attrs[am.group(1).lower()] = aval
                m_fence_lbl = re.search(r"\{#([A-Za-z0-9_:\-]+)\}", attr_rest)
                if m_fence_lbl and "label" not in fence_attrs:
                    fence_attrs["label"] = m_fence_lbl.group(1)
            code_lines: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code_lines.append(lines[i])
                i += 1
            if i < len(lines):
                i += 1
            code_obj: dict[str, Any] = {"lang": lang, "language": lang, "code": "\n".join(code_lines)}
            cap_from_fence = fence_attrs.get("caption") or fence_attrs.get("title") or ""
            if cap_from_fence:
                cap_clean, cap_lbl = _strip_tail_label(cap_from_fence)
                code_obj["caption"] = cap_clean
                if cap_lbl and not fence_attrs.get("label"):
                    fence_attrs["label"] = cap_lbl
                pending_caption = None
            elif pending_caption:
                code_obj["caption"] = pending_caption
                pending_caption = None
            lbl_from_fence = fence_attrs.get("label") or ""
            if lbl_from_fence:
                code_obj["label"] = lbl_from_fence
                pending_label = None
            elif pending_label:
                code_obj["label"] = pending_label
                pending_label = None
            append_block_item("code_blocks", "code", code_obj)
            continue

        # 块级公式 $$ ... $$（支持 Pandoc 结尾标签 $$ {#eq:id}、多行环境识别与 where 参数表）
        if stripped.startswith("$$"):
            eq_lines: list[str] = []
            pandoc_eq_lbl: str | None = None
            m_single = re.match(r"^\$\$(.+?)\$\$\s*(?:\{#([A-Za-z0-9_:\-]+)\})?$", stripped)
            if m_single:
                expr = m_single.group(1).strip()
                pandoc_eq_lbl = m_single.group(2)
                i += 1
            else:
                first_rem = stripped[2:].strip()
                if first_rem:
                    eq_lines.append(first_rem)
                i += 1
                end_re = re.compile(r"^(.*?)\$\$\s*(?:\{#([A-Za-z0-9_:\-]+)\})?$")
                while i < len(lines):
                    m_end = end_re.match(lines[i].strip())
                    if m_end:
                        tail = m_end.group(1).strip()
                        if tail:
                            eq_lines.append(tail)
                        pandoc_eq_lbl = m_end.group(2)
                        i += 1
                        break
                    eq_lines.append(lines[i].rstrip())
                    i += 1
                expr = "\n".join(eq_lines).strip()
            eq_counter += 1
            lbl_m = re.search(r"\\label\{([^}]+)\}", expr)
            lbl = lbl_m.group(1) if lbl_m else (pandoc_eq_lbl or f"eq:{eq_counter}")
            clean_expr = re.sub(r"\\label\{[^}]+\}", "", expr).strip()
            eq_obj: dict[str, Any] = {"expr": clean_expr, "number": str(eq_counter), "label": lbl}
            m_env = re.match(r"^\\begin\{(align|aligned|gather|cases)\*?\}", clean_expr)
            if m_env:
                eq_obj["env"] = m_env.group(1)
            # 解析紧跟公式的 <!-- where: ... | ... --> 或 「其中：/where:」说明
            peek = i
            while peek < len(lines) and not lines[peek].strip():
                peek += 1
            if peek < len(lines):
                p_line = lines[peek].strip()
                m_where_cmt = re.match(r"^<!--\s*where\s*[:：]\s*(.+?)\s*-->$", p_line, flags=re.IGNORECASE)
                if m_where_cmt:
                    raw_w = m_where_cmt.group(1).strip()
                    sep = "|" if "|" in raw_w else ("；" if "；" in raw_w else ";")
                    w_items = [x.strip() for x in raw_w.split(sep) if x.strip()]
                    if w_items:
                        eq_obj["where"] = w_items
                    i = peek + 1
                else:
                    m_where_hdr = re.match(r"^(?:其中|where)\s*[:：]\s*(.*)$", p_line, flags=re.IGNORECASE)
                    if m_where_hdr:
                        tail_w = m_where_hdr.group(1).strip()
                        w_items: list[str] = []
                        cur_j = peek + 1
                        if tail_w:
                            sep = "；" if "；" in tail_w else ";"
                            w_items.extend(x.strip().rstrip("。.") for x in tail_w.split(sep) if x.strip().rstrip("。."))
                        else:
                            while cur_j < len(lines):
                                wl = lines[cur_j].strip()
                                m_wb = re.match(r"^[-*•]\s+(.+)$", wl)
                                if not m_wb:
                                    break
                                w_items.append(m_wb.group(1).strip())
                                cur_j += 1
                        if w_items:
                            eq_obj["where"] = w_items
                            i = cur_j
            append_block_item("equations", "equation", eq_obj)
            continue

        # 同行多张图片 ![cap1](p1) ![cap2](p2) -> 自动归组为 subfigures
        if stripped.startswith("!["):
            inline_imgs = re.findall(r"!\[([^\]]*)\]\(([^)]+)\)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?", stripped)
            if len(inline_imgs) >= 2 and not re.sub(r"!\[[^\]]*\]\([^)]+\)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?", "", stripped).strip():
                cap = pending_caption or ""
                fig_lbl = pending_label
                pending_caption = None
                pending_label = None
                sf_list: list[dict[str, Any]] = []
                for c, p, lbl in inline_imgs:
                    sf_entry: dict[str, Any] = {"path": p.strip(), "caption": c.strip()}
                    if lbl:
                        sf_entry["label"] = lbl
                    sf_list.append(sf_entry)
                fig_obj = {"caption": cap, "subfigures": sf_list}
                if fig_lbl:
                    fig_obj["label"] = fig_lbl
                append_block_item("figures", "figure", fig_obj)
                i += 1
                continue

        # 图片 ![caption](path){#fig:id}
        m_img = re.match(r"^!\[([^\]]*)\]\(([^)]+)\)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?$", stripped)
        if m_img:
            cap = m_img.group(1).strip() or pending_caption or ""
            fig_lbl = m_img.group(3) or pending_label
            pending_caption = None
            pending_label = None
            fig_obj = {"path": m_img.group(2).strip(), "caption": cap}
            if fig_lbl:
                fig_obj["label"] = fig_lbl
            append_block_item("figures", "figure", fig_obj)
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
            tbl_obj: dict[str, Any] = {
                "caption": pending_caption or "",
                "headers": headers,
                "rows": rows,
            }
            if pending_label:
                tbl_obj["label"] = pending_label
            if pending_note:
                tbl_obj["note"] = pending_note
                pending_note = None
            # 支持紧跟表格后的 Table: 标题 {#tab:id} 与 <!-- note: ... --> 表底注脚
            for _ in range(2):
                peek = i
                while peek < len(lines) and not lines[peek].strip():
                    peek += 1
                if peek >= len(lines):
                    break
                peek_line = lines[peek].strip()
                m_tbl_cap = re.match(r"^(?:Table:|表[:：]|:)\s*(.+?)(?:\s*\{#([A-Za-z0-9_:\-]+)\})?$", peek_line)
                if m_tbl_cap and not tbl_obj.get("caption"):
                    tbl_obj["caption"] = m_tbl_cap.group(1).strip()
                    if m_tbl_cap.group(2) and not tbl_obj.get("label"):
                        tbl_obj["label"] = m_tbl_cap.group(2).strip()
                    i = peek + 1
                    continue
                m_after_note = re.match(r"^<!--\s*note\s*:\s*(.+?)\s*-->$", peek_line, re.IGNORECASE)
                if m_after_note:
                    tbl_obj["note"] = m_after_note.group(1).strip()
                    i = peek + 1
                    continue
                break
            append_block_item("tables", "table", tbl_obj)
            pending_caption = None
            pending_label = None
            continue

        # 有序列表项
        if re.match(r"^\d+\.\s+", stripped):
            obullets: list[str] = []
            while i < len(lines) and re.match(r"^\s*\d+\.\s+", lines[i]):
                obullets.append(re.sub(r"^\s*\d+\.\s+", "", lines[i]).strip())
                i += 1
            extend_block_list("ordered_bullets", "ordered_bullets", obullets)
            continue

        # 无序列表项
        if re.match(r"^[-*]\s+", stripped):
            bullets: list[str] = []
            while i < len(lines) and re.match(r"^\s*[-*]\s+", lines[i]):
                bullets.append(re.sub(r"^\s*[-*]\s+", "", lines[i]).strip())
                i += 1
            extend_block_list("bullets", "bullets", bullets)
            continue

        # 普通段落（合并连续文本行）
        para_lines = [stripped]
        i += 1
        while i < len(lines):
            nxt = lines[i].strip()
            if (
                not nxt
                or nxt.startswith(("#", "$$", "![", "<!--", "- ", "* ", "```", "[^", ":::"))
                or bool(re.match(r"^\d+\.\s+", nxt))
                or ("|" in nxt and i + 1 < len(lines) and "---" in lines[i + 1])
            ):
                break
            para_lines.append(nxt)
            i += 1
        para_text = " ".join(para_lines)
        if in_special_field:
            existing_special = str(spec.get(in_special_field) or "").strip()
            spec[in_special_field] = f"{existing_special}\n{para_text}".strip() if existing_special else para_text
        else:
            append_block_item("paragraphs", "paragraph", para_text)

    return {k: v for k, v in spec.items() if v is not None}


def compile_markdown_paper(
    md_path: Path,
    out_dir: Path,
    *,
    targets: tuple[str, ...] = ("docx", "latex", "pdf"),
    latex_template: str | None = None,
    palette_name: str | None = None,
    template_docx: Path | None = None,
    bib_path: Path | None = None,
    compile_tex: bool = True,
    visual_audit: bool = False,
    math_mode: str = "omml",
) -> dict[str, Any]:
    """由单份 Markdown 论文一键编排输出 JSON、DOCX、LaTeX(+PDF) 与 HTML-PDF 产物。"""
    import docx_builder
    import figure_chart
    import latex_builder
    import pdf_builder

    spec = parse_markdown_paper(md_path.read_text(encoding="utf-8-sig"))
    if palette_name:
        spec["palette"] = palette_name
    if latex_template:
        spec["latex_template"] = latex_template
        if thesis_presets.is_thesis_template(latex_template) and not thesis_presets.is_thesis_template(spec.get("template")):
            spec["template"] = latex_template

    out_dir.mkdir(parents=True, exist_ok=True)
    base_dir = md_path.parent
    warnings: list[str] = []

    # 1. 外部 .bib 解析与正文 [@key] / [@k1; @k2] 首次出现顺序索引
    bib_cfg = str(bib_path) if bib_path is not None else spec.get("bibliography")
    if bib_cfg:
        bib_list = [bib_cfg] if isinstance(bib_cfg, str) else [str(x) for x in bib_cfg if x]
        raw_bib_chunks: list[str] = []
        for raw_bp in bib_list:
            bp = Path(raw_bp)
            if not bp.is_absolute():
                bp = (base_dir / bp).resolve()
            if not bp.is_file():
                warnings.append(f"参考文献文件不存在：{raw_bp}")
                continue
            raw_bib_chunks.append(bp.read_text(encoding="utf-8-sig").strip())
        if raw_bib_chunks:
            combined_bib = "\n\n".join(c for c in raw_bib_chunks if c)
            spec["bibtex"] = combined_bib
            parsed_entries = parse_bibtex(combined_bib)
            bib_by_key: dict[str, dict[str, Any]] = {e["key"]: e for e in parsed_entries if e.get("key")}

            cited_order: list[str] = []
            seen_keys: set[str] = set()

            def _scan_text_cites(txt: Any) -> None:
                if not txt:
                    return
                for m in _CITE_TOKEN_RE.finditer(str(txt)):
                    for k in _extract_cite_keys_from_match(m.group(1)):
                        if k not in seen_keys:
                            seen_keys.add(k)
                            cited_order.append(k)

            def _scan_sec_cites(sec_obj: dict[str, Any]) -> None:
                for p in sec_obj.get("paragraphs", []):
                    _scan_text_cites(p)
                for b in sec_obj.get("bullets", []):
                    _scan_text_cites(b)
                for ob in sec_obj.get("ordered_bullets", []):
                    _scan_text_cites(ob)
                for co in sec_obj.get("callouts", []):
                    if isinstance(co, dict):
                        _scan_text_cites(co.get("title"))
                        _scan_text_cites(co.get("body"))
                for fig in sec_obj.get("figures", []):
                    _scan_text_cites(fig.get("caption"))
                    for sf in fig.get("subfigures", []):
                        if isinstance(sf, dict):
                            _scan_text_cites(sf.get("caption"))
                for tbl in sec_obj.get("tables", []):
                    _scan_text_cites(tbl.get("caption"))
                    _scan_text_cites(tbl.get("note"))
                for sub in sec_obj.get("subsections", []):
                    _scan_sec_cites(sub)

            _scan_text_cites(spec.get("abstract"))
            _scan_text_cites(spec.get("abstract_en"))
            for sec in spec.get("sections", []):
                _scan_sec_cites(sec)
            for fn_val in (spec.get("footnotes") or {}).values():
                _scan_text_cites(fn_val)

            ordered_refs: list[dict[str, Any]] = []
            if cited_order:
                for k in cited_order:
                    if k in bib_by_key:
                        ordered_refs.append(bib_by_key[k])
                    else:
                        warnings.append(f"未在 .bib 中找到引用键：{k}")
            else:
                ordered_refs = list(parsed_entries)

            if ordered_refs:
                spec["references"] = ordered_refs

    # 2. 自动图表驱动：递归扫描 *.chart.json 并导出 300 DPI PNG + 矢量 PDF 双端路径
    generated_figures: list[dict[str, str]] = []
    used_chart_stems: dict[str, int] = {}

    def _resolve_chart_item(item: dict[str, Any]) -> None:
        raw_path = str(item.get("path") or "").strip()
        if not raw_path.lower().endswith(".chart.json"):
            return
        chart_path = Path(raw_path)
        if not chart_path.is_absolute():
            chart_path = (base_dir / chart_path).resolve()
        if not chart_path.is_file():
            warnings.append(f"图表配置文件不存在：{raw_path}")
            return
        chart_spec = json.loads(chart_path.read_text(encoding="utf-8-sig"))
        base_stem = chart_path.name[:-len(".chart.json")]
        cnt = used_chart_stems.get(base_stem, 0)
        used_chart_stems[base_stem] = cnt + 1
        stem = base_stem if cnt == 0 else f"{base_stem}_{cnt}"
        render_res = figure_chart.render_figure(
            chart_spec,
            out_dir / "figures" / stem,
            formats=("png", "pdf"),
            dpi=300,
            palette_name=chart_spec.get("palette") or spec.get("palette"),
        )
        png_out = str(Path(render_res["outputs"]["png"]).resolve())
        pdf_out = str(Path(render_res["outputs"]["pdf"]).resolve())
        item["path"] = png_out
        item["latex_path"] = pdf_out
        generated_figures.append({
            "source": str(chart_path),
            "png": png_out,
            "pdf": pdf_out,
        })

    def _resolve_sec_charts(sec_obj: dict[str, Any]) -> None:
        for fig in sec_obj.get("figures", []):
            if isinstance(fig, dict):
                _resolve_chart_item(fig)
                for sf in fig.get("subfigures", []):
                    if isinstance(sf, dict):
                        _resolve_chart_item(sf)
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _resolve_sec_charts(sub)

    for sec in spec.get("sections", []):
        if isinstance(sec, dict):
            _resolve_sec_charts(sec)

    if generated_figures:
        spec["generated_figures"] = generated_figures

    spec_path = out_dir / f"{md_path.stem}.paper.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2), encoding="utf-8")

    results: dict[str, Any] = {
        "ok": True,
        "source": str(md_path),
        "spec": str(spec_path),
        "outputs": {},
        "warnings": warnings,
    }

    if "docx" in targets:
        docx_out = out_dir / f"{md_path.stem}.docx"
        d_res = docx_builder.build_docx(
            spec, docx_out,
            palette_name=spec.get("palette"),
            base_dir=base_dir,
            template_docx=template_docx,
            visual_audit=visual_audit,
            math_mode=math_mode,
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
        latex_spec = copy.deepcopy(spec)
        # 将 Markdown 中引用的本地图片（含子图）复制到 latex 工程目录以保证 \includegraphics 可独立编译（优先矢量 latex_path，同名冲突自动编号不覆盖）
        copied_by_src: dict[str, str] = {}
        used_dst_names: set[str] = set()

        def _copy_fig_file(item: dict[str, Any]) -> None:
            raw_path = item.get("latex_path") or item.get("path")
            if not raw_path:
                return
            src_fig = Path(raw_path)
            if not src_fig.is_absolute():
                src_fig = (base_dir / src_fig).resolve()
            else:
                src_fig = src_fig.resolve()
            if src_fig.is_file():
                src_key = str(src_fig)
                if src_key in copied_by_src:
                    dst_name = copied_by_src[src_key]
                else:
                    stem = src_fig.stem
                    suffix = src_fig.suffix
                    dst_name = src_fig.name
                    idx = 2
                    while dst_name.lower() in used_dst_names:
                        dst_name = f"{stem}_{idx}{suffix}"
                        idx += 1
                    used_dst_names.add(dst_name.lower())
                    copied_by_src[src_key] = dst_name
                    dst_fig = tex_dir / dst_name
                    dst_fig.write_bytes(src_fig.read_bytes())
                if item.get("latex_path"):
                    item["latex_path"] = dst_name
                else:
                    item["path"] = dst_name

        def _copy_sec_figs(sec_obj: dict[str, Any]) -> None:
            for fig in sec_obj.get("figures", []):
                _copy_fig_file(fig)
                for sf in fig.get("subfigures", []):
                    if isinstance(sf, dict):
                        _copy_fig_file(sf)
            for sub in sec_obj.get("subsections", []):
                _copy_sec_figs(sub)

        for sec in latex_spec.get("sections", []):
            _copy_sec_figs(sec)
        gen_res = latex_builder.generate_latex_project(
            latex_spec, tex_dir,
            template=latex_spec.get("latex_template", "cn-article"),
            palette_name=latex_spec.get("palette"),
        )
        if compile_tex:
            build_res = latex_builder.compile_latex(
                Path(gen_res["tex"]),
                spec_path=spec_path,
                fallback_pdf=True,
                visual_audit=visual_audit,
            )
            results["outputs"]["latex"] = {"generate": gen_res, "build": build_res}
            results["ok"] = results["ok"] and gen_res["ok"] and build_res["ok"]
        else:
            results["outputs"]["latex"] = {"generate": gen_res, "build": None}
            results["ok"] = results["ok"] and gen_res["ok"]

    return results


def _yaml_scalar(value: str) -> str:
    """安全格式化 YAML 标量值，避免特殊字符破坏轻量 frontmatter 解析。"""
    clean = re.sub(r"\s+", " ", str(value)).strip()
    if not clean:
        return '""'
    if any(ch in clean for ch in (":", "#", '"', "'", "[", "]")):
        escaped = clean.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return clean


def _build_import_frontmatter(
    title: str,
    *,
    author: str = "",
    abstract: str = "",
    template: str = "cn-paper",
    latex_template: str = "cn-article",
    palette: str = "academic-paper",
) -> str:
    lines = [
        "---",
        f"title: {_yaml_scalar(title)}",
    ]
    if author.strip():
        lines.append("authors:")
        lines.append(f"  - {_yaml_scalar(author)}")
    if abstract.strip():
        lines.append(f"abstract: {_yaml_scalar(abstract)}")
    lines.extend([
        f"template: {template}",
        f"latex_template: {latex_template}",
        f"palette: {palette}",
        "---",
    ])
    return "\n".join(lines)


def import_docx_to_markdown(
    src_docx: Path,
    out_md: Path,
    *,
    assets_dir: Path | None = None,
) -> dict[str, Any]:
    """按文档真实块顺序将存量 .docx 反向导入为带 YAML frontmatter 的规范 Markdown（含公式、表格与图片抽出）。"""
    from docx import Document
    from docx.text.paragraph import Paragraph

    src_docx = Path(src_docx)
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    resolved_assets = Path(assets_dir) if assets_dir is not None else (out_md.parent / "assets")

    w_ns = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    m_ns = "http://schemas.openxmlformats.org/officeDocument/2006/math"
    a_ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
    r_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

    tag_p = f"{{{w_ns}}}p"
    tag_tbl = f"{{{w_ns}}}tbl"
    tag_r = f"{{{w_ns}}}r"
    tag_t = f"{{{w_ns}}}t"
    tag_br = f"{{{w_ns}}}br"
    tag_tab = f"{{{w_ns}}}tab"
    tag_hyperlink = f"{{{w_ns}}}hyperlink"
    tag_omath = f"{{{m_ns}}}oMath"
    tag_omath_para = f"{{{m_ns}}}oMathPara"
    tag_mt = f"{{{m_ns}}}t"
    tag_blip = f"{{{a_ns}}}blip"
    attr_embed = f"{{{r_ns}}}embed"
    tag_tr = f"{{{w_ns}}}tr"
    tag_tc = f"{{{w_ns}}}tc"

    doc = Document(str(src_docx))
    title = (doc.core_properties.title or "").strip()
    author = (doc.core_properties.author or "").strip()
    if author.lower() in ("python-docx", "user", "admin", "administrator"):
        author = ""
    abstract_text = ""
    expect_abstract_body = False
    preamble_title_skipped = False
    preamble_author_skipped = False

    heading_re = re.compile(r"^(?:Heading|标题)\s*([1-3])$", re.IGNORECASE)
    exported_assets: list[str] = []
    rid_map: dict[str, tuple[int, str]] = {}
    fig_counter = 0
    sections_count = 0
    tables_count = 0
    equations_count = 0

    def _export_blip(rid: str) -> tuple[int, str] | None:
        nonlocal fig_counter
        if not rid:
            return None
        if rid in rid_map:
            return rid_map[rid]
        rel_parts = doc.part.related_parts
        if rid not in rel_parts:
            return None
        part = rel_parts[rid]
        ext = Path(str(getattr(part, "partname", ""))).suffix.lower()
        if ext not in (".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg"):
            ct = str(getattr(part, "content_type", "")).lower()
            ext = ".jpg" if "jpeg" in ct else ".png"
        resolved_assets.mkdir(parents=True, exist_ok=True)
        fig_counter += 1
        dst = resolved_assets / f"docx_fig_{fig_counter:03d}{ext}"
        dst.write_bytes(part.blob)
        try:
            rel_str = os.path.relpath(dst, out_md.parent).replace("\\", "/")
        except ValueError:
            rel_str = dst.resolve().as_posix()
        rid_map[rid] = (fig_counter, rel_str)
        exported_assets.append(str(dst))
        return rid_map[rid]

    def _extract_omath_text(node) -> str:
        from _omml_to_latex import omml_to_latex
        return omml_to_latex(node)

    def _extract_mathtype_tex(text: str) -> str | None:
        m = re.fullmatch(r"\\\[\s*(.+?)\s*\\\]", (text or "").strip(), flags=re.DOTALL)
        return m.group(1).strip() if m else None

    def _format_eq_block(eq_txt: str, num_txt: str = "") -> str:
        m_num = re.fullmatch(r"\(?\s*(\d+(?:[\-.]\d+)?)\s*\)?", (num_txt or "").strip())
        if m_num:
            return f"$$\n{eq_txt}\n$$ {{#eq:{m_num.group(1)}}}"
        return f"$$\n{eq_txt}\n$$"

    def _extract_run_text_and_blips(r_el, blips_out: list[str]) -> str:
        chunks: list[str] = []
        for sub in r_el:
            if sub.tag == tag_t and sub.text:
                chunks.append(sub.text)
            elif sub.tag == tag_tab:
                chunks.append("\t")
            elif sub.tag == tag_br:
                chunks.append(" ")
        for blip in r_el.findall(f".//{tag_blip}"):
            rid = blip.get(attr_embed)
            if rid and rid not in blips_out:
                blips_out.append(rid)
        return "".join(chunks)

    def _extract_paragraph_content(p_el) -> tuple[str, list[str], int]:
        parts: list[str] = []
        blips: list[str] = []
        eq_hits = 0
        for child in p_el:
            if child.tag == tag_r:
                parts.append(_extract_run_text_and_blips(child, blips))
            elif child.tag == tag_omath:
                mt_txt = _extract_omath_text(child)
                if mt_txt:
                    parts.append(f"${mt_txt}$")
                    eq_hits += 1
            elif child.tag == tag_omath_para:
                omaths = child.findall(tag_omath)
                if omaths:
                    for om in omaths:
                        mt_txt = _extract_omath_text(om)
                        if mt_txt:
                            parts.append(f"${mt_txt}$")
                            eq_hits += 1
                else:
                    mt_txt = _extract_omath_text(child)
                    if mt_txt:
                        parts.append(f"${mt_txt}$")
                        eq_hits += 1
            elif child.tag == tag_hyperlink:
                for sub_r in child.findall(tag_r):
                    parts.append(_extract_run_text_and_blips(sub_r, blips))
        return "".join(parts).strip(), blips, eq_hits

    blocks: list[tuple[str, str]] = []  # (block_kind, content)
    seen_heading = False
    list_num_idx = 0

    for child in doc.element.body:
        if child.tag == tag_p:
            p_obj = Paragraph(child, doc)
            style_name = (p_obj.style.name if p_obj.style and p_obj.style.name else "").strip()
            p_text, p_blips, eq_hits = _extract_paragraph_content(child)
            equations_count += eq_hits

            for rid in p_blips:
                exp = _export_blip(rid)
                if exp is not None:
                    f_num, rel_p = exp
                    blocks.append(("image", f"![图 {f_num}]({rel_p})"))
                    list_num_idx = 0

            if not p_text:
                continue

            mt_block = _extract_mathtype_tex(p_text) if eq_hits == 0 else None
            if mt_block:
                blocks.append(("equation", _format_eq_block(mt_block)))
                equations_count += 1
                list_num_idx = 0
                continue

            m_h = heading_re.match(style_name)
            if m_h:
                lvl = int(m_h.group(1))
                hashes = "#" * (lvl + 1)
                blocks.append(("heading", f"{hashes} {p_text}"))
                sections_count += 1
                seen_heading = True
                list_num_idx = 0
                continue

            if not seen_heading and not blocks:
                if not title and len(p_text) <= 120:
                    title = p_text
                    preamble_title_skipped = True
                    continue
                if title and not preamble_title_skipped and p_text == title:
                    preamble_title_skipped = True
                    continue
                if expect_abstract_body:
                    abstract_text = f"{abstract_text} {p_text}".strip() if abstract_text else p_text
                    expect_abstract_body = False
                    continue
                m_abs_inline = re.match(r"^(?:摘\s*要|Abstract)\s*[:：]\s*(.+)$", p_text, flags=re.IGNORECASE)
                if m_abs_inline:
                    abstract_text = m_abs_inline.group(1).strip()
                    continue
                if re.fullmatch(r"(?:摘\s*要|Abstract)", p_text, flags=re.IGNORECASE):
                    expect_abstract_body = True
                    continue
                if author and not preamble_author_skipped and p_text == author:
                    preamble_author_skipped = True
                    continue
                if (
                    not author
                    and not preamble_author_skipped
                    and eq_hits == 0
                    and len(p_text) <= 80
                    and not re.search(r"[。！？.!?]$", p_text)
                ):
                    author = p_text
                    preamble_author_skipped = True
                    continue

            low_style = style_name.lower()
            if low_style.startswith("list number") or style_name.startswith("列表编号"):
                list_num_idx += 1
                blocks.append(("olist", f"{list_num_idx}. {p_text}"))
                continue
            if low_style.startswith("list bullet") or style_name.startswith("列表项目符号"):
                list_num_idx = 0
                blocks.append(("ulist", f"- {p_text}"))
                continue

            list_num_idx = 0
            blocks.append(("para", p_text))

        elif child.tag == tag_tbl:
            list_num_idx = 0
            trs = child.findall(tag_tr)
            if not trs:
                continue

            # 识别 2 列旧式公式表与 v5.37.0 对称 3 列居中公式表（含 <m:oMath> 或 MathType \[...\]），还原为块级 $$...$$
            if len(trs) == 1:
                first_tcs = trs[0].findall(tag_tc)
                if len(first_tcs) == 3:
                    left_txt = "".join(t.text for t in first_tcs[0].findall(f".//{tag_t}") if t.text).strip()
                    mid_txt = "".join(t.text for t in first_tcs[1].findall(f".//{tag_t}") if t.text).strip()
                    num_txt = "".join(t.text for t in first_tcs[2].findall(f".//{tag_t}") if t.text).strip()
                    if not left_txt:
                        om_node = first_tcs[1].find(f".//{tag_omath}")
                        if om_node is not None:
                            eq_txt = _extract_omath_text(om_node)
                            if eq_txt:
                                blocks.append(("equation", _format_eq_block(eq_txt, num_txt)))
                                equations_count += 1
                                continue
                        mt_eq = _extract_mathtype_tex(mid_txt)
                        if mt_eq:
                            blocks.append(("equation", _format_eq_block(mt_eq, num_txt)))
                            equations_count += 1
                            continue
                elif len(first_tcs) == 2:
                    num_txt = "".join(t.text for t in first_tcs[1].findall(f".//{tag_t}") if t.text).strip()
                    om_node = first_tcs[0].find(f".//{tag_omath}")
                    if om_node is not None:
                        eq_txt = _extract_omath_text(om_node)
                        if eq_txt:
                            blocks.append(("equation", _format_eq_block(eq_txt, num_txt)))
                            equations_count += 1
                            continue
                    mid_txt = "".join(t.text for t in first_tcs[0].findall(f".//{tag_t}") if t.text).strip()
                    mt_eq = _extract_mathtype_tex(mid_txt)
                    if mt_eq:
                        blocks.append(("equation", _format_eq_block(mt_eq, num_txt)))
                        equations_count += 1
                        continue

            # 抽取普通表格（按行内唯一 <w:tc> 去重防合并单元格重复）
            raw_rows: list[list[str]] = []
            tbl_blips: list[str] = []
            for tr in trs:
                seen_tc_ids: set[int] = set()
                row_vals: list[str] = []
                for tc in tr.findall(tag_tc):
                    if id(tc) in seen_tc_ids:
                        continue
                    seen_tc_ids.add(id(tc))
                    cell_parts: list[str] = []
                    for cp in tc.findall(tag_p):
                        ctext, cblips, ceq = _extract_paragraph_content(cp)
                        equations_count += ceq
                        for rid in cblips:
                            if rid not in tbl_blips:
                                tbl_blips.append(rid)
                        if ctext:
                            cell_parts.append(ctext)
                    cell_str = " ".join(cell_parts).replace("\r", " ").replace("\n", " ").replace("|", r"\|").strip()
                    row_vals.append(cell_str)
                if row_vals:
                    raw_rows.append(row_vals)

            for rid in tbl_blips:
                exp = _export_blip(rid)
                if exp is not None:
                    f_num, rel_p = exp
                    blocks.append(("image", f"![图 {f_num}]({rel_p})"))

            if not raw_rows:
                continue
            # 若整表仅承载图片且文字全空，跳过空 Markdown 表
            if tbl_blips and all(all(not cell for cell in r) for r in raw_rows):
                continue

            max_cols = max(len(r) for r in raw_rows)
            norm_rows = [r + [""] * (max_cols - len(r)) for r in raw_rows]
            header_line = "| " + " | ".join(norm_rows[0]) + " |"
            sep_line = "| " + " | ".join(["---"] * max_cols) + " |"
            data_lines = ["| " + " | ".join(r) + " |" for r in norm_rows[1:]]
            md_tbl = "\n".join([header_line, sep_line, *data_lines])
            blocks.append(("table", md_tbl))
            tables_count += 1

    final_title = title or src_docx.stem
    out_parts: list[str] = [_build_import_frontmatter(final_title, author=author, abstract=abstract_text)]
    idx_b = 0
    while idx_b < len(blocks):
        bkind, bcontent = blocks[idx_b]
        if bkind in ("ulist", "olist"):
            grp = [bcontent]
            idx_b += 1
            while idx_b < len(blocks) and blocks[idx_b][0] == bkind:
                grp.append(blocks[idx_b][1])
                idx_b += 1
            out_parts.append("\n".join(grp))
        else:
            out_parts.append(bcontent)
            idx_b += 1

    out_md.write_text("\n\n".join(out_parts) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "source": str(src_docx),
        "output": str(out_md),
        "assets": exported_assets,
        "sections": sections_count,
        "tables": tables_count,
        "equations": equations_count,
    }


def import_pdf_to_markdown(
    src_pdf: Path,
    out_md: Path,
    *,
    assets_dir: Path | None = None,
) -> dict[str, Any]:
    """用 PyMuPDF 分析字号分布与图片，将存量 PDF 反向导入为带 YAML frontmatter 的规范 Markdown。"""
    import pymupdf

    src_pdf = Path(src_pdf)
    out_md = Path(out_md)
    out_md.parent.mkdir(parents=True, exist_ok=True)
    resolved_assets = Path(assets_dir) if assets_dir is not None else (out_md.parent / "assets")

    def _norm_hf_line(text: str) -> str:
        t = re.sub(r"\d+", "", text)
        t = re.sub(r"\s+", " ", t).strip(" \t\r\n-|/·—")
        return t

    def _clean_cell(val: Any) -> str:
        if val is None:
            return ""
        s = re.sub(r"\s+", " ", str(val)).strip()
        return s.replace("|", "\\|")

    def _join_paragraph_lines(lines: list[str]) -> str:
        if not lines:
            return ""
        acc = lines[0].strip()
        for nxt in lines[1:]:
            nxt_s = nxt.strip()
            if not nxt_s:
                continue
            if re.search(r"[A-Za-z]-$", acc) and re.match(r"^[a-z]", nxt_s):
                acc = acc[:-1] + nxt_s
            else:
                acc = f"{acc} {nxt_s}"
        return acc.strip()

    def _bbox_overlaps_table(
        blk_bbox: tuple[float, float, float, float],
        table_bboxes: list[tuple[float, float, float, float]],
    ) -> bool:
        bx0, by0, bx1, by1 = blk_bbox
        cx = (bx0 + bx1) / 2.0
        cy = (by0 + by1) / 2.0
        b_area = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
        for tx0, ty0, tx1, ty1 in table_bboxes:
            if (tx0 - 2.0) <= cx <= (tx1 + 2.0) and (ty0 - 2.0) <= cy <= (ty1 + 2.0):
                return True
            ix0 = max(bx0, tx0)
            iy0 = max(by0, ty0)
            ix1 = min(bx1, tx1)
            iy1 = min(by1, ty1)
            if ix1 > ix0 and iy1 > iy0 and b_area > 0.0:
                if ((ix1 - ix0) * (iy1 - iy0)) / b_area >= 0.45:
                    return True
        return False

    page_num_re = re.compile(
        r"^(?:\d+|\d+\s*/\s*\d+|第\s*\d+\s*页(?:\s*/\s*共\s*\d+\s*页)?|Page\s+\d+(?:\s+of\s+\d+)?|-\s*\d+\s*-)$",
        re.IGNORECASE,
    )

    with pymupdf.open(src_pdf) as doc:
        page_count = len(doc)
        meta_title = str((doc.metadata or {}).get("title") or "").strip()
        meta_author = str((doc.metadata or {}).get("author") or "").strip()

        # Pass 1: 统计所有非空 span 字号的字符加权中位数作为 body_size
        size_weights: list[tuple[float, int]] = []
        pages_dict: list[dict[str, Any]] = []
        for page in doc:
            pdict = page.get_text("dict")
            pages_dict.append(pdict)
            for blk in pdict.get("blocks", []):
                if blk.get("type") != 0:
                    continue
                for line in blk.get("lines", []):
                    for sp in line.get("spans", []):
                        stxt = str(sp.get("text", "")).strip()
                        if stxt:
                            size_weights.append((round(float(sp.get("size", 10.5)), 2), len(stxt)))

        if size_weights:
            size_weights.sort(key=lambda x: x[0])
            total_w = sum(w for _, w in size_weights)
            acc = 0
            body_size = size_weights[0][0]
            for sz, w in size_weights:
                acc += w
                if acc >= total_w / 2:
                    body_size = sz
                    break
        else:
            body_size = 10.5

        heading_thresh = body_size * 1.18

        # 统计跨页重复页眉/页脚（page_count >= 2 且位于顶部 10% 或底部 10% 区域）
        repeated_hf: set[str] = set()
        if page_count >= 2:
            hf_page_counts: dict[str, int] = {}
            for page, pdict in zip(doc, pages_dict):
                ph = float(page.rect.height) or 842.0
                seen_on_page: set[str] = set()
                for blk in pdict.get("blocks", []):
                    if blk.get("type") != 0:
                        continue
                    for line in blk.get("lines", []):
                        lbbox = line.get("bbox")
                        if not lbbox or len(lbbox) < 4:
                            continue
                        ly0, ly1 = float(lbbox[1]), float(lbbox[3])
                        if ly0 < ph * 0.10 or ly1 > ph * 0.90:
                            spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
                            if not spans:
                                continue
                            l_txt = "".join(str(sp.get("text", "")) for sp in spans).strip()
                            if l_txt and len(l_txt) <= 80:
                                norm_hf = _norm_hf_line(l_txt)
                                if norm_hf:
                                    seen_on_page.add(norm_hf)
                for norm_hf in seen_on_page:
                    hf_page_counts[norm_hf] = hf_page_counts.get(norm_hf, 0) + 1
            min_hf_pages = max(2, math.ceil(page_count * 0.5))
            repeated_hf = {k for k, cnt in hf_page_counts.items() if cnt >= min_hf_pages}

        # 探测首页最大字号短行作为 title
        detected_title = ""
        title_line_key: tuple[int, int, int] | None = None
        if pages_dict:
            best_sz = 0.0
            for b_idx, blk in enumerate(pages_dict[0].get("blocks", [])):
                if blk.get("type") != 0:
                    continue
                for l_idx, line in enumerate(blk.get("lines", [])):
                    spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
                    if not spans:
                        continue
                    l_txt = "".join(str(sp.get("text", "")) for sp in spans).strip()
                    if not l_txt or page_num_re.match(l_txt) or len(l_txt) > 60:
                        continue
                    lbbox = line.get("bbox")
                    if lbbox and len(lbbox) >= 4 and repeated_hf:
                        p0_h = float(doc[0].rect.height) or 842.0
                        ly0, ly1 = float(lbbox[1]), float(lbbox[3])
                        if (ly0 < p0_h * 0.10 or ly1 > p0_h * 0.90) and _norm_hf_line(l_txt) in repeated_hf:
                            continue
                    l_sz = max(float(sp.get("size", 0.0)) for sp in spans)
                    if l_sz >= heading_thresh and l_sz > best_sz:
                        best_sz = l_sz
                        detected_title = l_txt
                        title_line_key = (0, b_idx, l_idx)

        final_title = detected_title or meta_title or src_pdf.stem

        # Pass 2: 逐页抽取标题、正文段落与有效图片
        md_blocks: list[str] = []
        exported_assets: list[str] = []
        seen_xrefs: set[int] = set()
        fig_counter = 0
        tables_count = 0
        stripped_hf_count = 0
        pages_items: list[tuple[float, float, list[dict[str, Any]], list[dict[str, Any]]]] = []
        has_h2 = False

        for p_idx, (page, pdict) in enumerate(zip(doc, pages_dict)):
            page_w = float(page.rect.width) or 595.0
            page_h = float(page.rect.height) or 842.0
            table_bboxes: list[tuple[float, float, float, float]] = []
            text_items: list[dict[str, Any]] = []
            page_items: list[dict[str, Any]] = []
            pages_items.append((page_w, page_h, text_items, page_items))
            try:
                found_tables = page.find_tables()
                raw_tables = list(getattr(found_tables, "tables", None) or [])
            except Exception:
                raw_tables = []
            for tbl in raw_tables:
                try:
                    tbl_rows = list(getattr(tbl, "rows", None) or [])
                    if tbl_rows:
                        raw_rows = [
                            [
                                page.get_text("text", clip=pymupdf.Rect(cb)) if cb is not None else ""
                                for cb in (getattr(r_obj, "cells", None) or [])
                            ]
                            for r_obj in tbl_rows
                        ]
                    else:
                        raw_rows = tbl.extract() or []
                except Exception:
                    continue
                cleaned_rows = [[_clean_cell(c) for c in row] for row in raw_rows if row is not None]
                if not cleaned_rows or all(all(not c for c in row) for row in cleaned_rows):
                    continue
                max_cols = max(len(r) for r in cleaned_rows)
                if max_cols <= 0:
                    continue
                norm_rows = [r + [""] * (max_cols - len(r)) for r in cleaned_rows]
                non_empty_cols = [c for c in range(max_cols) if any(r[c] for r in norm_rows)]
                if not non_empty_cols:
                    continue
                norm_rows = [[r[c] for c in non_empty_cols] for r in norm_rows]
                eff_cols = len(non_empty_cols)
                header_line = "| " + " | ".join(norm_rows[0]) + " |"
                sep_line = "| " + " | ".join(["---"] * eff_cols) + " |"
                data_lines = ["| " + " | ".join(r) + " |" for r in norm_rows[1:]]
                md_tbl = "\n".join([header_line, sep_line, *data_lines])
                tb = getattr(tbl, "bbox", None)
                tb_tuple = (
                    (float(tb[0]), float(tb[1]), float(tb[2]), float(tb[3]))
                    if tb and len(tb) >= 4
                    else (0.0, 0.0, page_w, 0.0)
                )
                table_bboxes.append(tb_tuple)
                page_items.append({"kind": "table", "bbox": tb_tuple, "md": md_tbl})
                tables_count += 1
            for b_idx, blk in enumerate(pdict.get("blocks", [])):
                if blk.get("type") != 0:
                    continue
                bb = blk.get("bbox")
                blk_bbox = (
                    (float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3]))
                    if bb and len(bb) >= 4
                    else (0.0, 0.0, 0.0, 0.0)
                )
                if table_bboxes and _bbox_overlaps_table(blk_bbox, table_bboxes):
                    continue
                raw_segments: list[tuple[str, str, float]] = []
                blk_item = {"kind": "text", "bbox": blk_bbox, "segments": raw_segments}
                text_items.append(blk_item)
                page_items.append(blk_item)
                para_buf: list[str] = []

                def _flush_para() -> None:
                    if para_buf:
                        joined = _join_paragraph_lines(para_buf)
                        if joined:
                            raw_segments.append(("para", joined, body_size))
                        para_buf.clear()

                for l_idx, line in enumerate(blk.get("lines", [])):
                    if title_line_key == (p_idx, b_idx, l_idx):
                        continue
                    spans = [sp for sp in line.get("spans", []) if str(sp.get("text", "")).strip()]
                    if not spans:
                        continue
                    l_txt = "".join(str(sp.get("text", "")) for sp in spans).strip()
                    if not l_txt:
                        continue
                    lbbox = line.get("bbox")
                    if lbbox and len(lbbox) >= 4 and repeated_hf:
                        ly0, ly1 = float(lbbox[1]), float(lbbox[3])
                        if (ly0 < page_h * 0.10 or ly1 > page_h * 0.90) and _norm_hf_line(l_txt) in repeated_hf:
                            stripped_hf_count += 1
                            continue
                    if page_num_re.match(l_txt):
                        continue
                    total_c = sum(len(str(sp.get("text", "")).strip()) for sp in spans)
                    avg_sz = sum(float(sp.get("size", body_size)) * len(str(sp.get("text", "")).strip()) for sp in spans) / max(1, total_c)
                    if avg_sz >= heading_thresh and len(l_txt) <= 60:
                        _flush_para()
                        if not has_h2 or avg_sz >= body_size * 1.18:
                            prefix = "##" if (not has_h2 or avg_sz >= body_size * 1.18) else "###"
                            # 若存在更小一层大字号子标题（已出现过大字号标题且当前明显小于标题字号）
                            if has_h2 and detected_title and avg_sz < body_size * 1.25 and avg_sz < heading_thresh * 1.05:
                                prefix = "###"
                            else:
                                prefix = "##"
                                has_h2 = True
                            raw_segments.append(("heading", l_txt, avg_sz))
                    else:
                        para_buf.append(l_txt)
                _flush_para()

            for img_info in page.get_images(full=True):
                xref = int(img_info[0])
                if xref in seen_xrefs:
                    continue
                seen_xrefs.add(xref)
                img_dict = doc.extract_image(xref)
                if not img_dict:
                    continue
                w = int(img_dict.get("width", 0))
                h = int(img_dict.get("height", 0))
                if w < 40 or h < 40:
                    continue
                ext = str(img_dict.get("ext", "png")).lower() or "png"
                img_bytes = img_dict.get("image")
                if not img_bytes:
                    continue
                resolved_assets.mkdir(parents=True, exist_ok=True)
                fig_counter += 1
                dst = resolved_assets / f"pdf_fig_{fig_counter:03d}.{ext}"
                dst.write_bytes(img_bytes)
                try:
                    rel_str = os.path.relpath(dst, out_md.parent).replace("\\", "/")
                except ValueError:
                    rel_str = dst.resolve().as_posix()
                exported_assets.append(str(dst))
                img_bbox = (0.0, page_h, 0.0, page_h)
                try:
                    rects = page.get_image_rects(xref)
                    if rects:
                        r = rects[0]
                        img_bbox = (float(r.x0), float(r.y0), float(r.x1), float(r.y1))
                except Exception:
                    pass
                page_items.append({"kind": "image", "bbox": img_bbox, "fig_num": fig_counter, "rel_str": rel_str})

    # 按单栏/双栏阅读顺序重排每页元素并输出（顶部通栏 -> 左栏 y0 -> 右栏 y0 -> 底部通栏）
    has_h2 = False
    for page_w, page_h, text_items, page_items in pages_items:
        mid = page_w / 2.0
        max_col_w = page_w * 0.58
        valid_text = [it for it in text_items if it["segments"]]
        left_text = [
            it for it in valid_text
            if (it["bbox"][2] - it["bbox"][0]) <= max_col_w and it["bbox"][2] <= mid + 10.0
        ]
        right_text = [
            it for it in valid_text
            if (it["bbox"][2] - it["bbox"][0]) <= max_col_w and it["bbox"][0] >= mid - 10.0
        ]
        is_two_col = len(left_text) >= 2 and len(right_text) >= 2
        active_items = [it for it in page_items if it["kind"] != "text" or it["segments"]]
        if is_two_col:
            col_start_y = min(
                min(it["bbox"][1] for it in left_text),
                min(it["bbox"][1] for it in right_text),
            )
            top_full: list[dict[str, Any]] = []
            left_col: list[dict[str, Any]] = []
            right_col: list[dict[str, Any]] = []
            bottom_full: list[dict[str, Any]] = []
            for it in active_items:
                x0, y0, x1, y1 = it["bbox"]
                w_it = x1 - x0
                if w_it <= max_col_w and x1 <= mid + 10.0:
                    left_col.append(it)
                elif w_it <= max_col_w and x0 >= mid - 10.0:
                    right_col.append(it)
                elif y1 <= col_start_y + 1.0:
                    top_full.append(it)
                else:
                    bottom_full.append(it)
            top_full.sort(key=lambda it: (it["bbox"][1], it["bbox"][0]))
            left_col.sort(key=lambda it: (it["bbox"][1], it["bbox"][0]))
            right_col.sort(key=lambda it: (it["bbox"][1], it["bbox"][0]))
            bottom_full.sort(key=lambda it: (it["bbox"][1], it["bbox"][0]))
            ordered_items = top_full + left_col + right_col + bottom_full
        else:
            ordered_items = sorted(active_items, key=lambda it: (it["bbox"][1], it["bbox"][0]))

        for it in ordered_items:
            kind = it["kind"]
            if kind == "table":
                md_blocks.append(it["md"])
            elif kind == "text":
                for seg_kind, seg_text, seg_sz in it["segments"]:
                    if seg_kind == "heading":
                        if has_h2 and detected_title and seg_sz < body_size * 1.25 and seg_sz < heading_thresh * 1.05:
                            prefix = "###"
                        else:
                            prefix = "##"
                            has_h2 = True
                        md_blocks.append(f"{prefix} {seg_text}")
                    else:
                        md_blocks.append(seg_text)
            elif kind == "image":
                md_blocks.append(f"![图 {it['fig_num']}]({it['rel_str']})")

    frontmatter = _build_import_frontmatter(final_title, author=meta_author)
    out_text = frontmatter + ("\n\n" + "\n\n".join(md_blocks) if md_blocks else "") + "\n"
    out_md.write_text(out_text, encoding="utf-8")
    return {
        "ok": True,
        "source": str(src_pdf),
        "output": str(out_md),
        "pages": page_count,
        "body_size": round(body_size, 2),
        "tables": tables_count,
        "stripped_headers_footers": stripped_hf_count,
        "assets": exported_assets,
    }


def import_latex_to_markdown(
    tex_path: str | Path,
    out_md: str | Path | None = None,
    *,
    resolve_inputs: bool = True,
    max_depth: int = 5,
) -> dict[str, Any]:
    """将存量 .tex 反向导入为带 YAML frontmatter 的规范 Markdown（委托 `_latex_ingest`）。"""
    from _latex_ingest import import_latex_to_markdown as _import_latex_impl

    return _import_latex_impl(
        tex_path,
        out_md=out_md,
        resolve_inputs=resolve_inputs,
        max_depth=max_depth,
    )


def init_paper_project(out_dir: Path, *, template: str = "cn-article") -> dict[str, Any]:
    """在 out_dir 一键生成开箱即可 compile 的单源 Markdown 论文脚手架（manuscript.md + refs.bib + fig1.chart.json）。"""
    tpl = template.strip().lower()
    valid_init_tpls = ("cn-article", *thesis_presets.THESIS_TEMPLATE_NAMES, "ieee", "arxiv")
    if tpl not in valid_init_tpls:
        raise ValueError(f"未知论文脚手架模板 {template!r}，可选：{', '.join(valid_init_tpls)}")

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    docx_tpl = tpl if thesis_presets.is_thesis_template(tpl) else "cn-paper"
    columns = 2 if tpl == "ieee" else 1
    extra_frontmatter = ""
    chapter_numbering = False
    if thesis_presets.is_thesis_template(tpl):
        preset = thesis_presets.get_thesis_preset(tpl)
        chapter_numbering = bool(preset.get("chapter_numbering", False))
        extra_frontmatter = (
            "toc: true\n"
            "bib_style: gbt7714-numerical\n"
            "abstract_en: This paper demonstrates a single-source Markdown publishing workflow "
            "with unified cross-references, footnotes, vector charts, and booktabs tables.\n"
            "keywords_en:\n"
            "  - Single-Source Publishing\n"
            "  - Cross-Reference\n"
            "  - Automated Typesetting\n"
        )
        if thesis_presets.is_university_thesis_template(tpl):
            extra_frontmatter += (
                "title_en: Research on Automated Multi-Target Academic Typesetting\n"
                "thesis_meta:\n"
                f"  university: {preset['university']}\n"
                f"  degree: {preset['degree']}\n"
                "  school: 信息科学技术学院\n"
                "  major: 计算机科学与技术\n"
                "  student_id: 2026210001\n"
                "  advisor: 王建国 教授\n"
                "declaration: true\n"
                "acknowledgements: 感谢导师在课题研究与论文撰写过程中的悉心指导。\n"
            )

    fig_caption = "训练与验证损失收敛曲线" if chapter_numbering else "图 1 训练与验证损失收敛曲线"
    tab_caption = "不同优化配置下的实验指标对比" if chapter_numbering else "表 1 不同优化配置下的实验指标对比"

    manuscript_text = f"""---
title: 单源学术论文自动化编排与三端一致性研究
authors:
  - 张明远
  - 李思涵
affiliation: 智能出版与信息设计实验室
date: 2026年12月
template: {docx_tpl}
latex_template: {tpl}
palette: academic-paper
columns: {columns}
bibliography: refs.bib
abstract: 本文展示基于单源 Markdown 的学术论文自动化编排脚手架，涵盖外部 BibTeX 文献引用、图表公式交叉引用、脚注、数据驱动矢量图表、三线表与代码块。
keywords:
  - 单源出版
  - 交叉引用
  - 学术排版
{extra_frontmatter}---

## 1 引言

现代学术写作常需同时交付 Word 审稿稿、LaTeX 终稿与出版级 PDF[@vaswani2017]。本脚手架在统一解析阶段自动绑定文献索引[@vaswani2017; @he2016]、交叉引用与脚注[^1]，显著降低多端排版维护成本。

## 2 方法与核心模型

系统的加权目标函数如@eq:loss 所示，其中正则项系数记为 $\\lambda = 0.05$：

$$
\\mathcal{{L}}(\\theta) = \\frac{{1}}{{N}} \\sum_{{i=1}}^{{N}} \\ell(f_\\theta(x_i), y_i) + \\lambda \\|\\theta\\|_2^2 \\label{{eq:loss}}
$$

训练管线的核心调度逻辑可由如下代码片段表示：

```python
def train_step(loss_val: float, lr: float = 0.01) -> float:
    return round(loss_val * (1.0 - lr), 4)
```

## 3 实验结果

如@fig:conv 所示，验证集损失在五个训练周期内稳定收敛；具体指标对比见@tab:metrics。

![{fig_caption}](fig1.chart.json){{#fig:conv}}

<!-- caption: {tab_caption} {{#tab:metrics}} -->
| 配置方案 | 准确率(%) | 宏平均F1(%) | 推理延迟(ms) |
| :--- | ---: | ---: | ---: |
| 基线模型 | 88.4 | 87.9 | 14.2 |
| 本文方案 | 93.6 | 93.1 | 11.8 |

- 相较基线方案，本文方案在@tab:metrics 中实现了 5.2 个百分点的准确率提升。
- 收敛曲线@fig:conv 与目标函数@eq:loss 保持一致的下降趋势。

[^1]: 本脚手架由 `paper_ingest.py init` 自动生成，可直接执行 `compile` 输出三端成品。
"""

    bib_text = """@inproceedings{vaswani2017,
  author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki},
  title = {Attention Is {All} You {Need}},
  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},
  year = {2017}
}

@inproceedings{he2016,
  author = {He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},
  title = {Deep Residual Learning for Image Recognition},
  booktitle = {IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},
  year = {2016}
}
"""

    chart_spec = {
        "type": "line",
        "title": "训练与验证损失收敛曲线",
        "xlabel": "Epoch",
        "ylabel": "Loss",
        "figsize": [6.8, 4.2],
        "series": [
            {"label": "Train", "x": [1, 2, 3, 4, 5], "y": [1.38, 0.89, 0.58, 0.41, 0.29]},
            {"label": "Val", "x": [1, 2, 3, 4, 5], "y": [1.46, 0.97, 0.67, 0.51, 0.42]},
        ],
    }

    manuscript_path = out_dir / "manuscript.md"
    bib_path = out_dir / "refs.bib"
    chart_path = out_dir / "fig1.chart.json"

    manuscript_path.write_text(manuscript_text, encoding="utf-8")
    bib_path.write_text(bib_text, encoding="utf-8")
    chart_path.write_text(json.dumps(chart_spec, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "ok": True,
        "template": tpl,
        "out_dir": str(out_dir),
        "manuscript": str(manuscript_path),
        "bib": str(bib_path),
        "chart": str(chart_path),
        "files": [str(manuscript_path), str(bib_path), str(chart_path)],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design Markdown 单源论文解析与 DOCX/LaTeX/PDF 三端编排工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="一键生成开箱可编译的 Markdown 论文脚手架工程")
    p_init.add_argument("out_dir", type=Path, help="目标工程目录")
    p_init.add_argument(
        "--template",
        default="cn-article",
        choices=("cn-article", *thesis_presets.THESIS_TEMPLATE_NAMES, "ieee", "arxiv"),
    )

    p_parse = sub.add_parser("parse", help="将 Markdown 论文解析为统一 JSON 规范")
    p_parse.add_argument("source", type=Path)
    p_parse.add_argument("--out", type=Path)

    p_cmp = sub.add_parser("compile", help="由单份 Markdown 一键产出 DOCX + LaTeX(+PDF) + 出版 PDF")
    p_cmp.add_argument("source", type=Path)
    p_cmp.add_argument("--out-dir", type=Path, required=True)
    p_cmp.add_argument("--targets", default="docx,latex,pdf", help="逗号分隔：docx,latex,pdf")
    p_cmp.add_argument(
        "--latex-template",
        choices=("cn-article", *thesis_presets.THESIS_TEMPLATE_NAMES, "ieee", "acm", "arxiv"),
    )
    p_cmp.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()))
    p_cmp.add_argument("--template-docx", type=Path, help="可选：复用已有高校/期刊 .docx 样式模板")
    p_cmp.add_argument("--visual-audit", action="store_true", help="对 DOCX(经LibreOffice) 与 PDF 开启视觉灰度审计")
    p_cmp.add_argument("--math-mode", choices=("omml", "mathtype-tex"), default="omml", help="DOCX 公式输出模式：omml 或 mathtype-tex")

    p_imp_docx = sub.add_parser("import-docx", help="将存量 .docx 反向导入为带 YAML frontmatter 的规范 Markdown")
    p_imp_docx.add_argument("source", type=Path, help="源 .docx 路径")
    p_imp_docx.add_argument("--out", type=Path, required=True, help="输出 .md 路径")
    p_imp_docx.add_argument("--assets-dir", type=Path, help="可选：抽出图片存放目录（默认 <out同级>/assets）")

    p_imp_pdf = sub.add_parser("import-pdf", help="将存量 .pdf 反向导入为带 YAML frontmatter 的规范 Markdown")
    p_imp_pdf.add_argument("source", type=Path, help="源 .pdf 路径")
    p_imp_pdf.add_argument("--out", type=Path, required=True, help="输出 .md 路径")
    p_imp_pdf.add_argument("--assets-dir", type=Path, help="可选：抽出图片存放目录（默认 <out同级>/assets）")

    p_imp_tex = sub.add_parser("import-latex", help="将存量 .tex 反向导入为带 YAML frontmatter 的规范 Markdown")
    p_imp_tex.add_argument("input", type=Path, help="源 .tex 路径")
    p_imp_tex.add_argument("-o", "--output", type=Path, default=None, help="可选：输出 .md 路径（默认同目录 <stem>.md）")
    p_imp_tex.add_argument("--no-resolve-inputs", action="store_true", help="禁用 \\input/\\include 递归展平")
    p_imp_tex.add_argument("--json", action="store_true", help="以 JSON 格式输出导入结果")

    p_sub = sub.add_parser("submit-pack", help="统一学术投稿就绪度门禁与洁净投稿包打包（9 大顶刊/顶会）")
    p_sub.add_argument("manuscript", type=Path, help="主稿 .pdf 或 .docx 路径")
    p_sub.add_argument(
        "--venue",
        required=True,
        choices=("nature", "science", "cell", "nejm", "lancet", "cvpr", "neurips", "iclr", "acl"),
        help="目标期刊/会议标识",
    )
    p_sub.add_argument("--out-dir", type=Path, required=True, help="输出目录（含 package/、JSON、HTML 证书与 ZIP）")
    p_sub.add_argument("--figure", action="append", default=[], dest="figures", type=Path, help="可重复：配图文件路径")
    p_sub.add_argument("--source-data", type=Path, default=None, help="可选：Source Data (.xlsx) 文件路径")
    p_sub.add_argument("--graphical-abstract", type=Path, default=None, help="可选：图形摘要文件路径")
    p_sub.add_argument("--bib", type=Path, default=None, dest="bib_path", help="可选：参考文献 .bib 文件路径")
    p_sub.add_argument("--tex", type=Path, default=None, dest="manuscript_tex", help="可选：主稿 .tex 源文件路径")
    p_sub.add_argument("--rebuttal", type=Path, default=None, dest="rebuttal_pdf", help="可选：回复信 PDF 文件路径")
    p_sub.add_argument("--terms", default="", help="可选：逗号分隔双盲敏感词列表")
    p_sub.add_argument("--strict", action="store_true", help="严格模式：存在 warning 时也返回非零退出码")
    p_sub.add_argument("--no-zip", action="store_true", help="仅生成 package/ 目录与清单，不压缩 ZIP")
    p_sub.add_argument("--sarif", type=Path, default=None, dest="sarif_out", help="可选：导出 SARIF 2.1.0 路径")

    p_credit = sub.add_parser("credit", help="生成 ANSI/NISO Z39.104 CRediT 14 角色作者贡献声明与出版级贡献矩阵")
    p_credit.add_argument("spec", type=Path, help="CRediT 作者贡献 JSON 规范文件")
    p_credit.add_argument("--out-dir", type=Path, required=True, help="输出目录（含 MD/LaTeX/DOCX 与 PNG/SVG 矩阵）")
    p_credit.add_argument("--style", choices=("nature", "elsevier"), default="nature", help="声明排版风格")
    p_credit.add_argument("--lang", choices=("en", "zh"), default="en", help="输出语言")
    p_credit.add_argument("--dpi", type=int, default=300, help="矩阵图导出 DPI（默认 300）")

    p_cl = sub.add_parser("cover-letter", help="生成顶刊/顶会投稿附信 Cover Letter（MD/LaTeX/DOCX）")
    p_cl.add_argument("spec", type=Path, help="Cover Letter JSON 规范文件")
    p_cl.add_argument("--out-dir", type=Path, required=True, help="输出目录（含 cover_letter.{md,tex,docx}）")
    p_cl.add_argument(
        "--venue",
        choices=("nature", "science", "cell", "nejm", "lancet", "neurips", "cvpr"),
        default=None,
        help="可选：覆盖规范中的目标期刊/会议",
    )

    p_krt = sub.add_parser("star-methods", help="生成 Cell Press STAR Methods Key Resources Table（MD/LaTeX/DOCX/XLSX）")
    p_krt.add_argument("spec", type=Path, help="STAR Methods KRT JSON 规范文件")
    p_krt.add_argument("--out-dir", type=Path, required=True, help="输出目录（含 key_resources_table.{md,tex,docx,xlsx}）")

    p_cff = sub.add_parser("citation-cff", help="生成/校验 CITATION.cff v1.2.0 与复现清单（REPRODUCIBILITY.md / manifest.sha256）")
    p_cff.add_argument("spec", type=Path, help="CITATION.cff JSON 规范文件（--validate-only 时为存量 CITATION.cff）")
    p_cff.add_argument("--out-dir", type=Path, default=None, help="输出目录（--validate-only 时可选）")
    p_cff.add_argument("--no-repro-readme", action="store_true", help="跳过生成 REPRODUCIBILITY.md")
    p_cff.add_argument("--data-files", default="", help="可选：逗号分隔的数据文件路径，计算 SHA-256 并写出 manifest.sha256")
    p_cff.add_argument("--validate-only", action="store_true", help="直接校验存量 CITATION.cff 文件")

    args = parser.parse_args(argv)
    if args.cmd == "init":
        res = init_paper_project(args.out_dir, template=args.template)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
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
            math_mode=args.math_mode,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "import-docx":
        res = import_docx_to_markdown(args.source, args.out, assets_dir=args.assets_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "import-latex":
        res = import_latex_to_markdown(
            args.input,
            out_md=args.output,
            resolve_inputs=not args.no_resolve_inputs,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.cmd == "import-pdf":
        res = import_pdf_to_markdown(args.source, args.out, assets_dir=args.assets_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "submit-pack":
        import _submission_pack

        terms = [t.strip() for t in str(args.terms or "").split(",") if t.strip()] or None
        res = _submission_pack.build_submission_pack(
            venue=args.venue,
            manuscript=args.manuscript,
            out_dir=args.out_dir,
            figures=args.figures or None,
            source_data=args.source_data,
            graphical_abstract=args.graphical_abstract,
            bib_path=args.bib_path,
            manuscript_tex=args.manuscript_tex,
            rebuttal_pdf=args.rebuttal_pdf,
            sensitive_terms=terms,
            strict=args.strict,
            create_zip=not args.no_zip,
            sarif_out=args.sarif_out,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        ok = res["strict_ok"] if args.strict else res["ok"]
        return 0 if ok else 1
    if args.cmd == "cover-letter":
        import _submission_extras

        spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        if args.venue:
            spec_obj["venue"] = args.venue
        res = _submission_extras.build_cover_letter(spec_obj, args.out_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.cmd == "star-methods":
        import _submission_extras

        spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = _submission_extras.build_star_methods_krt(spec_obj, args.out_dir)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.cmd == "citation-cff":
        import _submission_extras

        if args.validate_only:
            res = _submission_extras.validate_citation_cff(args.spec.read_text(encoding="utf-8-sig"))
            print(json.dumps(res, ensure_ascii=False, indent=2))
            return 0 if res.get("ok") else 1
        if args.out_dir is None:
            parser.error("--out-dir is required unless --validate-only is specified.")
        spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        data_files = [p.strip() for p in str(args.data_files or "").split(",") if p.strip()] or None
        res = _submission_extras.build_citation_cff(
            spec_obj,
            args.out_dir,
            with_repro_readme=not args.no_repro_readme,
            data_files=data_files,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    if args.cmd == "credit":
        import _credit_roles

        spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = _credit_roles.export_credit_bundle(
            spec_obj,
            args.out_dir,
            style=args.style,
            lang=args.lang,
            dpi=args.dpi,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res.get("ok") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
