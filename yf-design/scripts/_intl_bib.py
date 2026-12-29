"""对标 CSL 标准的英文顶刊/顶会原生参考文献格式化引擎（纯标准库，零第三方依赖）。

支持 4 套国际出版级样式：
- ``ieee``：IEEE/CVPR 数字方括号风，作者名缩写，会议 ``in Proc. ...``，期刊 ``vol. / no. / pp.``
- ``acl``：ACL/NeurIPS/ICLR/arXiv 风格，标准英文作者全名，``Year. Title. In Proceedings of ...``
- ``nature``：Nature/Springer/Elsevier 精简风，姓前名缩，``Journal \\textbf{V}, X--Y (Year).``
- ``acm``：ACM 风格，作者全名，``Year. Title. In Venue. X--Y.``

严禁在英文原生样式中输出中国国标 ``[J]`` / ``[C]//`` / ``[M]`` / ``[D]`` 文献类型标识。
"""
from __future__ import annotations

import re
from typing import Any

INTL_BIB_STYLES: tuple[str, ...] = ("ieee", "acl", "nature", "acm")

TEMPLATE_DEFAULT_BIB_STYLE: dict[str, str] = {
    "ieee": "ieee",
    "cvpr": "ieee",
    "acl": "acl",
    "iclr": "acl",
    "neurips": "acl",
    "arxiv": "acl",
    "springer-nature": "nature",
    "elsevier": "nature",
    "acm": "acm",
}

_TEX_ESC_TABLE: dict[str, str] = {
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
}

_CONFERENCE_TYPES = frozenset({"inproceedings", "conference", "proceedings", "incollection"})
_JOURNAL_TYPES = frozenset({"article", "journal"})
_BOOK_TYPES = frozenset({"book", "inbook", "booklet", "manual"})
_PREPRINT_TYPES = frozenset({"preprint", "misc", "techreport"})
_CONFERENCE_VENUE_HINTS = (
    "proceedings",
    "proc.",
    "conference",
    "symposium",
    "workshop",
    "cvpr",
    "iccv",
    "eccv",
    "neurips",
    "nips",
    "icml",
    "iclr",
    "acl",
    "emnlp",
    "naacl",
    "aaai",
    "ijcai",
    "sigir",
    "sigcomm",
    "kdd",
    "www",
    "chi",
)


def _esc_tex_field(text: str) -> str:
    """仅对文献数据字段做 LaTeX 安全转义，保护外部拼装的 \\textit{} / \\textbf{} 指令。"""
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    return "".join(_TEX_ESC_TABLE.get(ch, ch) for ch in s)


def _safe_bib_key(raw_key: str, index: int) -> str:
    """生成离线 Tectonic 安全的 \\bibitem 键值。"""
    cleaned = re.sub(r"[\s{}\\%#$&_^~]+", "_", str(raw_key or "")).strip("_")
    return cleaned or f"ref{index}"


def _normalize_pages(raw_pages: str, *, for_latex: bool = True) -> str:
    """标准化页码范围连接符：LaTeX 下使用 --，纯文本使用 -。"""
    s = re.sub(r"\s+", " ", str(raw_pages or "")).strip()
    if not s:
        return ""
    return re.sub(r"\s*[–—-]+\s*", "--" if for_latex else "-", s)


def _strip_trailing_punct(s: str) -> str:
    """去除字段末尾多余的句点/逗号/分号，便于统一拼接标点。"""
    return str(s or "").strip().rstrip(".,;")


def _split_authors_string(raw: str) -> list[str]:
    """将单字符串作者列表按 ' and ' / ';' / ',' 智能切分。"""
    s = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not s:
        return []
    if re.search(r"\s+and\s+", s, flags=re.IGNORECASE):
        return [p.strip() for p in re.split(r"\s+and\s+", s, flags=re.IGNORECASE) if p.strip()]
    if ";" in s:
        return [p.strip() for p in s.split(";") if p.strip()]
    if "," in s:
        parts = [p.strip() for p in s.split(",") if p.strip()]
        # 仅两段且第二段较短时，视为单个 "Family, Given" 作者
        if len(parts) == 2 and len(parts[1].split()) <= 2:
            return [s]
        # 成对的 "Family, F., Family2, F2." 形式
        if len(parts) >= 4 and len(parts) % 2 == 0:
            looks_paired = all(len(parts[i + 1].split()) <= 2 for i in range(0, len(parts), 2))
            if looks_paired:
                return [f"{parts[i]}, {parts[i + 1]}" for i in range(0, len(parts), 2)]
        return parts
    return [s]


def _parse_author_name(raw_name: str) -> tuple[list[str], str]:
    """解析单个作者姓名为 (given_parts, family)。"""
    s = re.sub(r"\s+", " ", str(raw_name or "")).strip()
    if not s:
        return ([], "")
    if "," in s:
        family, given = [p.strip() for p in s.split(",", 1)]
        return ([g for g in given.split() if g], family)
    parts = s.split()
    if len(parts) == 1:
        return ([], parts[0])
    return (parts[:-1], parts[-1])


def _initial_token(token: str) -> str:
    """将名字词元缩写为首字母加点（支持连字符复合名，如 Xiao-Ming -> X.-M.）。"""
    clean = token.strip().rstrip(".")
    if not clean:
        return ""
    if "-" in clean:
        subs = [p[0].upper() + "." for p in clean.split("-") if p]
        return "-".join(subs)
    return clean[0].upper() + "."


def _format_authors(authors: list[str], style: str, *, for_latex: bool) -> str:
    """按 4 套国际样式格式化作者列表。"""
    cleaned = [a.strip() for a in authors if a and a.strip()]
    if not cleaned:
        return "Anonymous"

    def _fmt_one_initial_first(name: str) -> str:
        given, family = _parse_author_name(name)
        inits = " ".join(_initial_token(g) for g in given if _initial_token(g))
        return f"{inits} {family}".strip() if inits else family

    def _fmt_one_full(name: str) -> str:
        given, family = _parse_author_name(name)
        return f"{' '.join(given)} {family}".strip() if given else family

    def _fmt_one_family_init(name: str) -> str:
        given, family = _parse_author_name(name)
        inits = " ".join(_initial_token(g) for g in given if _initial_token(g))
        return f"{family}, {inits}".strip(", ") if inits else family

    esc = _esc_tex_field if for_latex else (lambda x: x)
    amp = r"\&" if for_latex else "&"

    if style == "ieee":
        names = [esc(_fmt_one_initial_first(a)) for a in cleaned]
        if len(names) > 6:
            return f"{names[0]} et al."
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return f"{names[0]} and {names[1]}"
        return f"{', '.join(names[:-1])}, and {names[-1]}"

    if style == "nature":
        names = [esc(_fmt_one_family_init(a)) for a in cleaned]
        if len(names) > 5:
            return f"{names[0]} et al."
        if len(names) == 1:
            return names[0]
        if len(names) == 2:
            return f"{names[0]} {amp} {names[1]}"
        return f"{', '.join(names[:-1])} {amp} {names[-1]}"

    # acl 与 acm 使用标准英文全名
    names = [esc(_fmt_one_full(a)) for a in cleaned]
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return f"{', '.join(names[:-1])}, and {names[-1]}"


def normalize_intl_entry(raw: Any, index: int = 1) -> dict[str, Any]:
    """将 dict 或 gbt7714.parse_bibtex_entries 记录标准化为统一英文文献结构。"""
    if not isinstance(raw, dict):
        return {
            "key": f"ref{index}",
            "entry_type": "misc",
            "authors": [],
            "title": str(raw or "").strip(),
            "venue": "",
            "year": "",
            "volume": "",
            "number": "",
            "pages": "",
            "publisher": "",
            "doi": "",
            "url": "",
            "kind": "misc",
        }

    raw_authors = raw.get("authors")
    authors: list[str]
    if isinstance(raw_authors, list):
        authors = [str(a).strip() for a in raw_authors if str(a).strip()]
    elif isinstance(raw_authors, str) and raw_authors.strip():
        authors = _split_authors_string(raw_authors)
    else:
        authors = _split_authors_string(str(raw.get("author") or ""))

    entry_type = str(raw.get("entry_type") or raw.get("type") or raw.get("ref_type") or "").strip().lower().lstrip("@")
    journal = str(raw.get("journal") or "").strip()
    booktitle = str(raw.get("booktitle") or "").strip()
    venue = str(raw.get("venue") or "").strip()
    resolved_venue = venue or journal or booktitle
    publisher = str(raw.get("publisher") or "").strip()

    if entry_type in _CONFERENCE_TYPES or (not entry_type and booktitle):
        kind = "conference"
    elif entry_type in _JOURNAL_TYPES or (not entry_type and journal):
        kind = "journal"
    elif entry_type in _BOOK_TYPES or (not entry_type and publisher and not resolved_venue):
        kind = "book"
    elif any(h in resolved_venue.lower() for h in _CONFERENCE_VENUE_HINTS):
        kind = "conference"
    elif resolved_venue:
        kind = "journal"
    elif entry_type in _PREPRINT_TYPES:
        kind = "misc"
    else:
        kind = "misc"

    return {
        "key": str(raw.get("key") or raw.get("id") or f"ref{index}").strip(),
        "entry_type": entry_type or kind,
        "authors": authors,
        "title": _strip_trailing_punct(str(raw.get("title") or "")),
        "venue": _strip_trailing_punct(resolved_venue),
        "year": str(raw.get("year") or "").strip(),
        "volume": str(raw.get("volume") or "").strip(),
        "number": str(raw.get("number") or raw.get("issue") or "").strip(),
        "pages": str(raw.get("pages") or "").strip(),
        "publisher": _strip_trailing_punct(publisher),
        "doi": str(raw.get("doi") or "").strip(),
        "url": str(raw.get("url") or "").strip(),
        "kind": kind,
    }


def resolve_bib_style(template_name: str, spec: dict[str, Any] | None = None) -> str:
    """根据模板名与 spec['bib_style'] 解析最终文献样式（含显式 gbt7714 回退）。"""
    sp = spec or {}
    explicit_fmt = str(sp.get("bib_format") or "").strip().lower()
    raw_style = str(sp.get("bib_style") or "").strip().lower()
    if raw_style == "gbt7714" or explicit_fmt == "gbt7714":
        return "gbt7714"
    if raw_style in INTL_BIB_STYLES:
        return raw_style
    return TEMPLATE_DEFAULT_BIB_STYLE.get(str(template_name or "").strip().lower(), "acl")


def _italic(text: str, *, for_latex: bool) -> str:
    return f"\\textit{{{text}}}" if for_latex else text


def _bold(text: str, *, for_latex: bool) -> str:
    return f"\\textbf{{{text}}}" if for_latex else text


def _format_entry(entry: dict[str, Any], style: str, *, for_latex: bool) -> str:
    """将单条标准化文献格式化为纯正英文出版级文本或 LaTeX。"""
    esc = _esc_tex_field if for_latex else (lambda x: x)
    authors_s = _format_authors(entry["authors"], style, for_latex=for_latex)
    title_s = esc(entry["title"]) if entry["title"] else "Untitled"
    venue_raw = entry["venue"]
    venue_s = esc(venue_raw)
    year_s = esc(entry["year"])
    vol_s = esc(entry["volume"])
    num_s = esc(entry["number"])
    pages_s = _normalize_pages(entry["pages"], for_latex=for_latex)
    pub_s = esc(entry["publisher"])
    doi_s = esc(entry["doi"])
    kind = entry["kind"]

    if style == "ieee":
        parts: list[str] = []
        if kind == "conference" and venue_s:
            proc_prefix = "" if re.match(r"^(?:proc\.|proceedings\b)", venue_raw, flags=re.IGNORECASE) else "Proc. "
            parts.append(f'{authors_s}, "{title_s}," in {_italic(proc_prefix + venue_s, for_latex=for_latex)}')
        elif kind == "journal" and venue_s:
            parts.append(f'{authors_s}, "{title_s}," {_italic(venue_s, for_latex=for_latex)}')
            if vol_s:
                parts.append(f"vol. {vol_s}")
            if num_s:
                parts.append(f"no. {num_s}")
        elif kind == "book":
            parts.append(f"{authors_s}, {_italic(title_s, for_latex=for_latex)}")
            if pub_s:
                parts.append(pub_s)
        else:
            parts.append(f'{authors_s}, "{title_s},"')
            if venue_s:
                parts.append(_italic(venue_s, for_latex=for_latex))
            elif pub_s:
                parts.append(pub_s)
        if pages_s:
            parts.append(f"pp. {pages_s}")
        if year_s:
            parts.append(year_s)
        out = ", ".join(p.rstrip(",") for p in parts if p).rstrip(".,") + "."
        if doi_s:
            out += f" doi: {doi_s}."
        return out

    if style == "nature":
        auth_part = authors_s if authors_s.endswith(".") else f"{authors_s}."
        if kind == "conference" and venue_s:
            tail_parts = [f"In {_italic(venue_s, for_latex=for_latex)}"]
            if pages_s:
                tail_parts.append(pages_s)
            if year_s:
                tail_parts.append(f"({year_s})")
            out = f"{auth_part} {title_s}. {' '.join(tail_parts)}."
        elif kind == "book":
            meta = ", ".join(x for x in (pub_s, year_s) if x)
            out = f"{auth_part} {_italic(title_s, for_latex=for_latex)}" + (f" ({meta})." if meta else ".")
        elif venue_s:
            j_seg = _italic(venue_s, for_latex=for_latex)
            if vol_s:
                j_seg += f" {_bold(vol_s, for_latex=for_latex)}"
            if pages_s:
                j_seg += f", {pages_s}"
            if year_s:
                j_seg += f" ({year_s})"
            out = f"{auth_part} {title_s}. {j_seg}."
        else:
            out = f"{auth_part} {title_s}" + (f" ({year_s})." if year_s else ".")
        if doi_s:
            out += f" doi:{doi_s}."
        return out

    if style == "acm":
        head = f"{authors_s}."
        if year_s:
            head += f" {year_s}."
        if kind == "conference" and venue_s:
            seg = f"In {_italic(venue_s, for_latex=for_latex)}."
            if pages_s:
                seg += f" {pages_s}."
            out = f"{head} {title_s}. {seg}"
        elif kind == "book":
            out = f"{head} {_italic(title_s, for_latex=for_latex)}." + (f" {pub_s}." if pub_s else "")
        elif venue_s:
            seg = _italic(venue_s, for_latex=for_latex)
            if vol_s and num_s:
                seg += f" {vol_s}, {num_s}"
            elif vol_s:
                seg += f" {vol_s}"
            if pages_s:
                seg += f", {pages_s}"
            out = f"{head} {title_s}. {seg}."
        else:
            out = f"{head} {title_s}." + (f" {pub_s}." if pub_s else "")
        if doi_s:
            out += f" doi:{doi_s}."
        return out

    # 默认 acl（ACL/APA 风格）
    head = f"{authors_s}."
    if year_s:
        head += f" {year_s}."
    if kind == "conference" and venue_s:
        has_proc = "proceedings" in venue_raw.lower()
        v_tex = _italic(venue_s if has_proc else f"Proceedings of {venue_s}", for_latex=for_latex)
        seg = f"In {v_tex}"
        if pages_s:
            seg += f", pages {pages_s}"
        out = f"{head} {title_s}. {seg}."
    elif kind == "book":
        out = f"{head} {_italic(title_s, for_latex=for_latex)}." + (f" {pub_s}." if pub_s else "")
    elif venue_s:
        seg = _italic(venue_s, for_latex=for_latex)
        if vol_s and num_s and pages_s:
            seg += f", {vol_s}({num_s}):{pages_s}"
        elif vol_s and pages_s:
            seg += f", {vol_s}:{pages_s}"
        elif vol_s and num_s:
            seg += f", {vol_s}({num_s})"
        elif vol_s:
            seg += f", {vol_s}"
        elif pages_s:
            seg += f", pages {pages_s}"
        out = f"{head} {title_s}. {seg}."
    else:
        out = f"{head} {title_s}." + (f" {pub_s}." if pub_s else "")
    if doi_s:
        out += f" doi:{doi_s}."
    return out


def format_intl_bibliography(entries: list[Any], *, style: str = "acl") -> dict[str, Any]:
    """格式化英文参考文献列表，返回包含纯文本 text 与 LaTeX 文本 latex 的字典。"""
    norm_style = str(style or "acl").strip().lower()
    if norm_style not in INTL_BIB_STYLES:
        norm_style = "acl"
    items: list[dict[str, Any]] = []
    for idx, raw in enumerate(entries, start=1):
        norm = normalize_intl_entry(raw, index=idx)
        items.append(
            {
                "index": idx,
                "key": _safe_bib_key(norm["key"], idx),
                "text": _format_entry(norm, norm_style, for_latex=False),
                "latex": _format_entry(norm, norm_style, for_latex=True),
            }
        )
    return {"style": norm_style, "items": items}


def render_intl_thebibliography(entries: list[Any], *, style: str = "acl") -> str:
    """渲染离线 Tectonic 兼容、双栏防溢出的 \\begin{thebibliography} 块。"""
    formatted = format_intl_bibliography(entries, style=style)
    items = formatted.get("items") or []
    if not items:
        return ""
    lines = [
        "{\\raggedright\\sloppy\\emergencystretch=3em",
        "\\begin{thebibliography}{99}",
    ]
    for it in items:
        lines.append(f"  \\bibitem{{{it['key']}}} {it['latex']}")
    lines.append("\\end{thebibliography}}")
    return "\n".join(lines) + "\n"
