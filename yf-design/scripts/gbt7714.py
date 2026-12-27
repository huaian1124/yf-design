"""GB/T 7714-2015 国家标准参考文献解析、著录格式化、行内引用渲染与规范审计引擎（纯标准库）。"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path
from typing import Any, Iterable

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")

STANDARD_FIELDS: tuple[str, ...] = (
    "key",
    "entry_type",
    "author",
    "title",
    "journal",
    "booktitle",
    "publisher",
    "address",
    "year",
    "volume",
    "number",
    "pages",
    "doi",
    "url",
    "urldate",
    "school",
    "institution",
    "edition",
    "type",
    "howpublished",
    "eprint",
    "archiveprefix",
    "date",
    "patent_no",
    "standard_no",
    "venue",
    "newspaper",
    "ref_type",
)

_PARTICLES = frozenset({"van", "von", "de", "del", "della", "der", "la", "le", "di", "da", "du", "st", "st."})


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


def parse_bibtex_entries(text: str) -> list[dict[str, Any]]:
    """纯标准库 BibTeX 解析器：支持嵌套花括号、引号值、多行与字符串拼接，并标准化全部 GB/T 7714 字段。"""
    entries: list[dict[str, Any]] = []
    n = len(text)
    i = 0

    def _skip_ws_and_comments(pos: int) -> int:
        while pos < n:
            if text[pos].isspace():
                pos += 1
            elif text[pos] == "%":
                nl = text.find("\n", pos)
                pos = n if nl == -1 else nl + 1
            else:
                break
        return pos

    while i < n:
        at_idx = text.find("@", i)
        if at_idx == -1:
            break
        i = at_idx + 1
        m_type = re.match(r"([A-Za-z]+)", text[i:])
        if not m_type:
            continue
        entry_type = m_type.group(1).lower()
        i += len(entry_type)
        i = _skip_ws_and_comments(i)
        if i >= n or text[i] not in ("{", "("):
            continue
        open_ch = text[i]
        close_ch = "}" if open_ch == "{" else ")"
        i += 1

        if entry_type in ("comment", "preamble", "string"):
            depth = 1
            while i < n and depth > 0:
                if text[i] == "\\" and i + 1 < n:
                    i += 2
                    continue
                if text[i] == open_ch:
                    depth += 1
                elif text[i] == close_ch:
                    depth -= 1
                i += 1
            continue

        i = _skip_ws_and_comments(i)
        key_start = i
        while i < n and text[i] not in (",", close_ch):
            i += 1
        key = text[key_start:i].strip()
        if i >= n or text[i] == close_ch:
            i += 1
            continue
        i += 1

        raw_entry: dict[str, Any] = {"key": key, "entry_type": entry_type, "type": entry_type}

        while i < n:
            i = _skip_ws_and_comments(i)
            if i >= n:
                break
            if text[i] == ",":
                i += 1
                continue
            if text[i] == close_ch:
                i += 1
                break

            m_field = re.match(r"([A-Za-z0-9_\-]+)", text[i:])
            if not m_field:
                i += 1
                continue
            field_name = m_field.group(1).lower()
            i += len(field_name)
            i = _skip_ws_and_comments(i)
            if i >= n or text[i] != "=":
                continue
            i += 1
            i = _skip_ws_and_comments(i)
            if i >= n:
                break

            val_parts: list[str] = []
            while i < n:
                i = _skip_ws_and_comments(i)
                if i >= n:
                    break
                ch = text[i]
                if ch == "{":
                    depth = 1
                    i += 1
                    val_start = i
                    while i < n and depth > 0:
                        if text[i] == "\\" and i + 1 < n and text[i + 1] in ("{", "}"):
                            i += 2
                            continue
                        if text[i] == "{":
                            depth += 1
                        elif text[i] == "}":
                            depth -= 1
                            if depth == 0:
                                break
                        i += 1
                    val_parts.append(_clean_bibtex_value(text[val_start:i]))
                    if i < n and text[i] == "}":
                        i += 1
                elif ch == '"':
                    i += 1
                    val_start = i
                    brace_depth = 0
                    while i < n:
                        if text[i] == "\\" and i + 1 < n:
                            i += 2
                            continue
                        if text[i] == "{":
                            brace_depth += 1
                        elif text[i] == "}" and brace_depth > 0:
                            brace_depth -= 1
                        elif text[i] == '"' and brace_depth == 0:
                            break
                        i += 1
                    val_parts.append(_clean_bibtex_value(text[val_start:i]))
                    if i < n and text[i] == '"':
                        i += 1
                else:
                    val_start = i
                    while i < n and text[i] not in (",", close_ch, "#"):
                        i += 1
                    val_parts.append(text[val_start:i].strip())

                i = _skip_ws_and_comments(i)
                if i < n and text[i] == "#":
                    i += 1
                    continue
                break

            val = "".join(val_parts).strip()
            if field_name == "type":
                raw_entry["doc_type"] = val
            else:
                raw_entry[field_name] = val

        if key:
            entries.append(normalize_entry(raw_entry))
    return entries


def normalize_entry(raw: dict[str, Any] | str, *, fallback_key: str = "") -> dict[str, Any]:
    """将 BibTeX 字典、JSON 文献字典或纯文本条目标准化为统一字段结构。"""
    if isinstance(raw, str):
        clean = re.sub(r"^\[\d+\]\s*", "", raw.strip())
        return {
            "key": fallback_key,
            "entry_type": "misc",
            "type": "misc",
            "raw_text": clean,
        }

    norm: dict[str, Any] = {}
    for k, v in raw.items():
        if v is None:
            continue
        lk = str(k).strip().lower()
        if isinstance(v, list):
            norm[lk] = [str(x).strip() for x in v if str(x).strip()]
        else:
            s = str(v).strip()
            if s:
                norm[lk] = s

    # 字段别名归一化
    if "entry_type" not in norm:
        norm["entry_type"] = str(norm.get("type") or "misc").strip().lower()
    else:
        norm["entry_type"] = str(norm["entry_type"]).strip().lower()
    if "type" not in norm:
        norm["type"] = norm["entry_type"]

    if "author" not in norm and norm.get("authors"):
        norm["author"] = norm["authors"]
    if "address" not in norm and norm.get("location"):
        norm["address"] = norm["location"]
    if "journal" not in norm and norm.get("journaltitle"):
        norm["journal"] = norm["journaltitle"]
    if "urldate" not in norm and norm.get("accessdate"):
        norm["urldate"] = norm["accessdate"]
    if "urldate" not in norm and norm.get("citedate"):
        norm["urldate"] = norm["citedate"]
    if "year" not in norm and norm.get("date"):
        m_yr = re.search(r"(\d{4})", str(norm["date"]))
        if m_yr:
            norm["year"] = m_yr.group(1)
    if "venue" not in norm:
        venue = (
            norm.get("journal")
            or norm.get("newspaper")
            or norm.get("booktitle")
            or norm.get("publisher")
            or norm.get("school")
            or norm.get("institution")
        )
        if venue:
            norm["venue"] = venue
    if "key" not in norm and fallback_key:
        norm["key"] = fallback_key

    return norm


def infer_ref_type(entry: dict[str, Any]) -> str:
    """根据 GB/T 7714-2015 推断文献类型与载体标识（12+ 种），支持显式 ref_type 覆盖。"""
    explicit = str(entry.get("ref_type") or "").strip()
    if explicit:
        tag = explicit.strip("[]").upper()
        return f"[{tag}]"

    etype = str(entry.get("entry_type") or entry.get("type") or "misc").strip().lower()
    has_online = bool(entry.get("url") or entry.get("urldate"))
    howpub = str(entry.get("howpublished") or entry.get("doc_type") or "").lower()
    explicit_online = has_online or ("online" in howpub) or ("ol" in howpub.split("/"))

    if etype in ("article", "j"):
        return "[J/OL]" if explicit_online else "[J]"
    if etype in ("book", "inbook", "monograph", "m"):
        return "[M]"
    if etype in ("inproceedings", "conference", "incollection", "proceedings", "c"):
        return "[C]"
    if etype in ("phdthesis", "mastersthesis", "thesis", "d"):
        return "[D]"
    if etype in ("techreport", "report", "r"):
        return "[R]"
    if etype in ("standard", "std", "s"):
        return "[S]"
    if etype in ("patent", "p"):
        return "[P]"
    if etype in ("newspaper", "news", "n"):
        return "[N]"
    if etype == "dataset":
        return "[DB/OL]"
    if etype == "software":
        return "[CP/OL]"
    if etype in ("online", "electronic", "webpage"):
        return "[EB/OL]"
    if etype == "misc":
        if entry.get("url") or entry.get("eprint") or entry.get("urldate"):
            return "[EB/OL]"
        return "[Z]"
    return "[Z]"


def _split_authors(author_raw: Any) -> list[str]:
    if not author_raw:
        return []
    if isinstance(author_raw, list):
        out: list[str] = []
        for item in author_raw:
            out.extend(_split_authors(item))
        return [a for a in out if a]

    text = str(author_raw).strip()
    if not text:
        return []
    if re.search(r"\s+and\s+", text, re.IGNORECASE):
        parts = [p.strip() for p in re.split(r"\s+and\s+", text, flags=re.IGNORECASE) if p.strip()]
        return parts
    if CJK_RE.search(text):
        parts = [p.strip() for p in re.split(r"[、，,;；]+", text) if p.strip()]
        return parts
    if ";" in text:
        return [p.strip() for p in text.split(";") if p.strip()]
    return [text]


def _is_cjk_entry(entry: dict[str, Any], authors: list[str] | None = None) -> bool:
    if authors:
        if CJK_RE.search(" ".join(authors)):
            return True
    title = str(entry.get("title") or "")
    if CJK_RE.search(title):
        return True
    venue = str(entry.get("journal") or entry.get("booktitle") or entry.get("publisher") or "")
    return bool(CJK_RE.search(venue))


def _parse_en_author(name: str) -> tuple[str, str]:
    """解析单个英文作者姓名，返回 (UPPER_SURNAME, INITIALS_NO_DOTS)。"""
    clean = re.sub(r"\s+", " ", name).strip().rstrip(",")
    if not clean:
        return "", ""
    if "," in clean:
        last_raw, first_raw = clean.split(",", 1)
        last = last_raw.strip().upper()
        first_tokens = [t for t in re.split(r"[\s.\-]+", first_raw.strip()) if t]
    else:
        tokens = clean.split()
        if len(tokens) == 1:
            return tokens[0].upper(), ""
        # 检查常见欧洲姓氏前缀（如 van, de, von）
        last_start = len(tokens) - 1
        while last_start > 1 and tokens[last_start - 1].lower() in _PARTICLES:
            last_start -= 1
        last = " ".join(tokens[last_start:]).upper()
        first_tokens = []
        for tok in tokens[:last_start]:
            first_tokens.extend(t for t in re.split(r"[.\-]+", tok) if t)

    initials = "".join(t[0].upper() for t in first_tokens if t and t[0].isalpha())
    return last, initials


_CORPORATE_WORD_RE = re.compile(
    r"\b(?:labs?|institute|university|college|school|academy|committee|association|society|"
    r"organization|organisation|foundation|council|center|centre|group|team|consortium|"
    r"department|ministry|bureau|corp|corporation|inc|ltd|llc|company|press|"
    r"ieee|acm|iso|w3c|nist|ietf|rfc|openai|google|microsoft|meta|nvidia|apple|"
    r"huawei|tencent|alibaba|baidu)\b",
    re.IGNORECASE,
)


def _is_corporate_author(name: str) -> bool:
    """识别机构/团体作者，禁止按个人姓名做 SURNAME INITIALS 倒置拆分。"""
    s = str(name or "").strip()
    if not s:
        return False
    if "{" in s or "}" in s or "&" in s:
        return True
    clean = re.sub(r"[{}]", "", s).strip()
    if not clean:
        return False
    if _CORPORATE_WORD_RE.search(clean):
        return True
    if re.fullmatch(r"[A-Z][A-Z0-9&\-./]{1,}", clean):
        return True
    return False


def _format_authors_list(authors: list[str], *, is_cjk: bool) -> str:
    if not authors:
        return ""
    if is_cjk:
        cleaned = [re.sub(r"\s+", "", a) if CJK_RE.search(a) else re.sub(r"[{}]", "", a).strip() for a in authors]
        if len(cleaned) > 3:
            return ", ".join(cleaned[:3]) + ", 等"
        return ", ".join(cleaned)

    formatted: list[str] = []
    for a in authors:
        if _is_corporate_author(a):
            clean_corp = re.sub(r"[{}]", "", a).strip()
            if clean_corp:
                formatted.append(clean_corp)
            continue
        last, initials = _parse_en_author(a)
        if last and initials:
            formatted.append(f"{last} {initials}")
        elif last:
            formatted.append(last)
    if len(formatted) > 3:
        return ", ".join(formatted[:3]) + ", et al."
    return ", ".join(formatted)


def _inline_author_label(authors: list[str], *, is_cjk: bool) -> str:
    if not authors:
        return "佚名" if is_cjk else "Anon."
    if is_cjk:
        cleaned = [re.sub(r"\s+", "", a) if CJK_RE.search(a) else re.sub(r"[{}]", "", a).strip() for a in authors]
        if len(cleaned) == 1:
            return cleaned[0]
        if len(cleaned) == 2:
            return f"{cleaned[0]}, {cleaned[1]}"
        return f"{cleaned[0]}等"

    surnames: list[str] = []
    for a in authors:
        if _is_corporate_author(a):
            clean_corp = re.sub(r"[{}]", "", a).strip()
            if clean_corp:
                surnames.append(clean_corp)
            continue
        last, _ = _parse_en_author(a)
        if last:
            parts = last.split()
            titled = " ".join(p.lower() if p.lower() in _PARTICLES else p.capitalize() for p in parts)
            surnames.append(titled)
    if not surnames:
        return "Anon."
    if len(surnames) == 1:
        return surnames[0]
    if len(surnames) == 2:
        return f"{surnames[0]}, {surnames[1]}"
    return f"{surnames[0]} et al."


def _sort_key_author(entry: dict[str, Any]) -> tuple[int, str, str, str]:
    authors = _split_authors(entry.get("author"))
    is_cjk = _is_cjk_entry(entry, authors)
    if authors:
        if is_cjk:
            first_key = re.sub(r"\s+", "", authors[0])
            group = 0
        elif _is_corporate_author(authors[0]):
            first_key = re.sub(r"[{}]", "", authors[0]).strip().lower()
            group = 1
        else:
            last, initials = _parse_en_author(authors[0])
            first_key = f"{last} {initials}".strip().lower()
            group = 1
    else:
        first_key = str(entry.get("title") or "").lower()
        group = 2
    year = str(entry.get("year") or "9999")
    title = str(entry.get("title") or "").lower()
    return (group, first_key, year, title)


def _norm_pages(raw: Any) -> str:
    if not raw:
        return ""
    return re.sub(r"\s*(?:--+|—|–)\s*", "-", str(raw).strip())


def _join_period(base: str, addition: str) -> str:
    b = base.rstrip()
    a = addition.lstrip()
    if not b:
        return a
    if not a:
        return b
    if b.endswith("."):
        return f"{b} {a}"
    return f"{b}. {a}"


def format_reference_gbt7714(
    entry: dict[str, Any] | str,
    *,
    style: str = "numeric",
    year_suffix: str = "",
) -> str:
    """将单条文献按 GB/T 7714-2015 规范格式化为标准著录字符串（不含前端序号）。"""
    norm = normalize_entry(entry)
    if norm.get("raw_text") and not norm.get("title"):
        return str(norm["raw_text"])

    authors = _split_authors(norm.get("author"))
    is_cjk = _is_cjk_entry(norm, authors)
    author_str = _format_authors_list(authors, is_cjk=is_cjk)
    ref_tag = infer_ref_type(norm)
    title = str(norm.get("title") or "").strip().rstrip(".")
    year = str(norm.get("year") or "").strip()
    year_full = f"{year}{year_suffix}" if year else ""
    date_str = str(norm.get("date") or year_full).strip()
    if year_suffix and date_str == year:
        date_str = year_full
    journal = str(norm.get("journal") or "").strip().rstrip(".")
    booktitle = str(norm.get("booktitle") or "").strip().rstrip(".")
    publisher = str(norm.get("publisher") or "").strip().rstrip(".")
    address = str(norm.get("address") or "").strip().rstrip(":")
    school = str(norm.get("school") or norm.get("institution") or "").strip().rstrip(".")
    institution = str(norm.get("institution") or norm.get("publisher") or "").strip().rstrip(".")
    volume = str(norm.get("volume") or "").strip()
    number = str(norm.get("number") or "").strip()
    pages = _norm_pages(norm.get("pages"))
    edition = str(norm.get("edition") or "").strip()
    doi = str(norm.get("doi") or "").strip()
    url = str(norm.get("url") or "").strip()
    urldate = str(norm.get("urldate") or "").strip()
    eprint = str(norm.get("eprint") or "").strip()
    archiveprefix = str(norm.get("archiveprefix") or "").strip()
    patent_no = str(norm.get("patent_no") or norm.get("number") or "").strip()
    standard_no = str(norm.get("standard_no") or norm.get("number") or "").strip()

    is_ay = style.strip().lower() in ("author-year", "gbt7714-author-year")

    # 1. 作者段
    head = ""
    if author_str:
        if is_ay and year_full:
            head = f"{author_str}, {year_full}."
        else:
            head = author_str if author_str.endswith(".") else f"{author_str}."
    elif is_ay and year_full:
        head = f"{year_full}."

    # 2. 题名与文献类型标识段
    title_part = title
    if ref_tag == "[S]" and standard_no:
        title_part = f"{title}: {standard_no}" if title else standard_no
    elif ref_tag == "[P]" and patent_no:
        title_part = f"{title}: {patent_no}" if title else patent_no
    title_block = f"{title_part}{ref_tag}" if title_part else ref_tag

    # 3. 出版项/出处段
    pub_parts: list[str] = []
    if ref_tag in ("[J]", "[J/OL]"):
        j_str = journal or str(norm.get("venue") or "").strip().rstrip(".")
        loc_bits: list[str] = []
        if j_str:
            loc_bits.append(j_str)
        if not is_ay and year_full:
            loc_bits.append(year_full)
        vol_num = ""
        if volume and number:
            vol_num = f"{volume}({number})"
        elif volume:
            vol_num = volume
        elif number:
            vol_num = f"({number})"
        if vol_num:
            loc_bits.append(vol_num)
        tail = ", ".join(loc_bits)
        if pages:
            tail = f"{tail}: {pages}" if tail else pages
        if tail:
            pub_parts.append(f"{tail}.")
        if ref_tag == "[J/OL]":
            if urldate:
                pub_parts.append(f"[{urldate}].")
            if url:
                pub_parts.append(f"{url}.")
    elif ref_tag == "[C]":
        src = booktitle or str(norm.get("venue") or "").strip().rstrip(".")
        if src:
            title_block = f"{title_block}//{src}"
        place_pub = ": ".join(x for x in (address, publisher) if x)
        c_bits: list[str] = []
        if place_pub:
            c_bits.append(place_pub)
        if not is_ay and year_full:
            c_bits.append(year_full)
        c_tail = ", ".join(c_bits)
        if pages:
            c_tail = f"{c_tail}: {pages}" if c_tail else pages
        if c_tail:
            pub_parts.append(f"{c_tail}.")
    elif ref_tag == "[M]":
        if edition:
            ed_str = edition if ("版" in edition or "ed" in edition.lower()) else (f"{edition}版" if is_cjk else f"{edition} ed.")
            pub_parts.append(f"{ed_str.rstrip('.')}.")
        place_pub = ": ".join(x for x in (address, publisher) if x)
        m_bits = [x for x in (place_pub, "" if is_ay else year_full) if x]
        m_tail = ", ".join(m_bits)
        if pages:
            m_tail = f"{m_tail}: {pages}" if m_tail else pages
        if m_tail:
            pub_parts.append(f"{m_tail}.")
    elif ref_tag == "[D]":
        place_sch = ": ".join(x for x in (address, school) if x)
        d_bits = [x for x in (place_sch, "" if is_ay else year_full) if x]
        if d_bits:
            pub_parts.append(", ".join(d_bits) + ".")
    elif ref_tag == "[R]":
        place_inst = ": ".join(x for x in (address, institution) if x)
        r_bits = [x for x in (place_inst, "" if is_ay else year_full) if x]
        if r_bits:
            pub_parts.append(", ".join(r_bits) + ".")
    elif ref_tag == "[S]":
        place_pub = ": ".join(x for x in (address, publisher) if x)
        s_bits = [x for x in (place_pub, "" if is_ay else year_full) if x]
        if s_bits:
            pub_parts.append(", ".join(s_bits) + ".")
    elif ref_tag == "[P]":
        if date_str and not is_ay:
            pub_parts.append(f"{date_str}.")
    elif ref_tag == "[N]":
        news_src = (
            str(norm.get("newspaper") or "").strip().rstrip(".")
            or journal
            or str(norm.get("venue") or "").strip().rstrip(".")
        )
        has_month_day = bool(re.search(r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}", date_str))
        show_date = date_str if (not is_ay or has_month_day) else ""
        n_bits = [x for x in (news_src, show_date) if x]
        n_tail = ", ".join(n_bits)
        page_or_sec = pages or number
        if page_or_sec:
            n_tail = f"{n_tail}({page_or_sec})" if n_tail else f"({page_or_sec})"
        if n_tail:
            pub_parts.append(f"{n_tail}.")
    elif ref_tag in ("[EB/OL]", "[DB/OL]", "[CP/OL]"):
        date_tag = ""
        if date_str and not is_ay:
            date_tag += f"({date_str})"
        if urldate:
            date_tag += f"[{urldate}]"
        if date_tag:
            pub_parts.append(f"{date_tag}.")
        link_str = url
        if not link_str and eprint:
            link_str = f"{archiveprefix}:{eprint}" if archiveprefix else eprint
        if link_str:
            pub_parts.append(f"{link_str}.")
    else:  # [Z]
        src = str(norm.get("venue") or publisher or "").strip().rstrip(".")
        z_bits = [x for x in (src, "" if is_ay else year_full) if x]
        if z_bits:
            pub_parts.append(", ".join(z_bits) + ".")

    if doi and doi not in " ".join(pub_parts):
        pub_parts.append(f"DOI: {doi}.")

    result = _join_period(head, f"{title_block}.")
    for part in pub_parts:
        result = _join_period(result, part)
    return result.strip()


def compress_numeric_citations(indices: Iterable[int]) -> str:
    """按 GB/T 7714-2015 顺序编码制压缩行内引用编号：3 个及以上连续编号必压缩为 a-b（如 [1, 2, 3, 5] -> '[1-3, 5]'）。"""
    uniq = sorted({int(x) for x in indices if int(x) > 0})
    if not uniq:
        return ""
    ranges: list[str] = []
    start = uniq[0]
    prev = uniq[0]
    for cur in uniq[1:]:
        if cur == prev + 1:
            prev = cur
        else:
            if prev - start >= 2:
                ranges.append(f"{start}-{prev}")
            elif prev == start + 1:
                ranges.append(f"{start}, {prev}")
            else:
                ranges.append(str(start))
            start = prev = cur
    if prev - start >= 2:
        ranges.append(f"{start}-{prev}")
    elif prev == start + 1:
        ranges.append(f"{start}, {prev}")
    else:
        ranges.append(str(start))
    return "[" + ", ".join(ranges) + "]"


def format_bibliography(
    entries: list[dict[str, Any] | str],
    *,
    style: str = "numeric",
    cited_order: list[str] | None = None,
) -> dict[str, Any]:
    """按顺序编码制（numeric）或著者-出版年制（author-year）生成排序、消歧后的完整参考文献表与引用索引。"""
    norm_style = "author-year" if "author-year" in style.strip().lower() else "numeric"
    normed = [normalize_entry(e, fallback_key=f"ref{i}") for i, e in enumerate(entries, start=1)]

    if norm_style == "numeric" and cited_order:
        by_key = {e["key"]: e for e in normed if e.get("key")}
        ordered: list[dict[str, Any]] = []
        seen: set[str] = set()
        for k in cited_order:
            if k in by_key and k not in seen:
                ordered.append(by_key[k])
                seen.add(k)
        for e in normed:
            ek = e.get("key", "")
            if ek not in seen:
                ordered.append(e)
                if ek:
                    seen.add(ek)
        normed = ordered
    elif norm_style == "author-year":
        normed = sorted(normed, key=_sort_key_author)

    # 著者-出版年制同年同第一作者自动消歧（2024a / 2024b）
    suffix_map: dict[int, str] = {}
    if norm_style == "author-year":
        groups: dict[tuple[str, str], list[int]] = {}
        for idx, e in enumerate(normed):
            authors = _split_authors(e.get("author"))
            is_cjk = _is_cjk_entry(e, authors)
            first_lbl = _inline_author_label(authors[:1], is_cjk=is_cjk).lower()
            yr = str(e.get("year") or "").strip()
            if yr:
                groups.setdefault((first_lbl, yr), []).append(idx)
        for _, idxs in groups.items():
            if len(idxs) > 1:
                for pos_i, entry_idx in enumerate(idxs):
                    suffix_map[entry_idx] = chr(ord("a") + pos_i)

    items: list[dict[str, Any]] = []
    key_map: dict[str, dict[str, Any]] = {}
    for pos, e in enumerate(normed):
        idx = pos + 1
        yr_suf = suffix_map.get(pos, "")
        text = format_reference_gbt7714(e, style=norm_style, year_suffix=yr_suf)
        authors = _split_authors(e.get("author"))
        is_cjk = _is_cjk_entry(e, authors)
        inline_auth = _inline_author_label(authors, is_cjk=is_cjk)
        yr = str(e.get("year") or "").strip()
        inline_ay = f"{inline_auth}, {yr}{yr_suf}" if yr else inline_auth
        label = f"[{idx}]" if norm_style == "numeric" else ""
        full_text = f"[{idx}] {text}" if (norm_style == "numeric" and not re.match(r"^\[\d+\]", text)) else text
        item = {
            "key": str(e.get("key") or f"ref{idx}"),
            "index": idx,
            "ref_type": infer_ref_type(e),
            "year_suffix": yr_suf,
            "year_disamb": f"{yr}{yr_suf}" if yr else "",
            "label": label,
            "inline_author_year": inline_ay,
            "text": text,
            "formatted": text,
            "full_text": full_text,
            "entry": e,
        }
        items.append(item)
        if item["key"]:
            key_map[item["key"]] = item

    return {
        "style": norm_style,
        "count": len(items),
        "items": items,
        "key_map": key_map,
        "key_to_item": key_map,
        "key_to_index": {k: int(v["index"]) for k, v in key_map.items()},
    }


def format_inline_citation(
    keys: list[str],
    bib: dict[str, Any],
    *,
    style: str | None = None,
    superscript: bool = False,
    output_format: str = "text",
) -> str:
    """按顺序编码制或著者-出版年制格式化行内引用（支持范围压缩、上标标记及 text/html/latex 输出）。"""
    key_map: dict[str, Any] = bib.get("key_map", bib) if isinstance(bib, dict) else {}
    resolved_style = (style or (bib.get("style") if isinstance(bib, dict) else "numeric") or "numeric").strip().lower()
    is_ay = "author-year" in resolved_style

    known_items: list[dict[str, Any]] = []
    unknown_keys: list[str] = []
    for raw_k in keys:
        k = str(raw_k).strip().lstrip("@").strip()
        if not k:
            continue
        if k in key_map:
            known_items.append(key_map[k])
        else:
            unknown_keys.append(k)

    if not known_items:
        return "[" + "; ".join(f"@{u}" for u in unknown_keys) + "]" if unknown_keys else ""

    fmt = output_format.strip().lower()
    if is_ay:
        parts = [str(it["inline_author_year"]) for it in known_items]
        if unknown_keys:
            parts.extend(f"@{u}" for u in unknown_keys)
        rendered = "(" + "; ".join(parts) + ")"
        if fmt == "latex":
            return _esc_tex_simple(rendered)
        if fmt == "html":
            return html.escape(rendered, quote=True)
        return rendered

    compressed = compress_numeric_citations([int(it["index"]) for it in known_items])
    if unknown_keys:
        compressed = compressed[:-1] + ", " + ", ".join(f"@{u}" for u in unknown_keys) + "]"

    if superscript:
        if fmt == "html":
            return f"<sup>{compressed}</sup>"
        if fmt == "latex":
            return f"\\textsuperscript{{{compressed}}}"
        return f"^{{{compressed}}}"
    return compressed


def lint_references(entries: list[dict[str, Any] | str]) -> dict[str, Any]:
    """审计参考文献列表的 GB/T 7714-2015 字段完整性，返回 {ok, total, warning_count, warnings}。"""
    warnings: list[dict[str, Any]] = []
    for idx, raw in enumerate(entries, start=1):
        e = normalize_entry(raw, fallback_key=f"ref{idx}")
        key = str(e.get("key") or f"ref{idx}")
        ref_tag = infer_ref_type(e)

        def _warn(field: str, detail: str) -> None:
            warnings.append({"index": idx, "key": key, "ref_type": ref_tag, "field": field, "detail": detail})

        if e.get("raw_text") and not e.get("title"):
            continue
        if not e.get("author"):
            _warn("author", "缺少主要责任者（author）")
        if not e.get("title"):
            _warn("title", "缺少题名（title）")
        if not e.get("year") and not e.get("date"):
            _warn("year", "缺少出版年或日期（year/date）")

        if ref_tag in ("[J]", "[J/OL]"):
            if not e.get("journal"):
                _warn("journal", f"{ref_tag} 期刊文献缺少期刊名（journal）")
            if not e.get("volume") and not e.get("number"):
                _warn("volume/number", f"{ref_tag} 期刊文献缺少卷号或期号（volume/number）")
            if not e.get("pages"):
                _warn("pages", f"{ref_tag} 期刊文献缺少起止页码（pages）")
        elif ref_tag == "[M]":
            if not e.get("publisher"):
                _warn("publisher", "[M] 专著缺少出版者（publisher）")
            if not e.get("address"):
                _warn("address", "[M] 专著缺少出版地（address）")
        elif ref_tag == "[C]":
            if not e.get("booktitle"):
                _warn("booktitle", "[C] 会议录析出文献缺少会议录题名（booktitle）")
        elif ref_tag == "[D]":
            if not e.get("school") and not e.get("institution"):
                _warn("school", "[D] 学位论文缺少学位授予单位（school/institution）")
        elif ref_tag == "[R]":
            if not e.get("institution") and not e.get("publisher"):
                _warn("institution", "[R] 报告缺少发布机构（institution/publisher）")
        elif ref_tag == "[S]":
            if not e.get("standard_no") and not e.get("number"):
                _warn("standard_no", "[S] 标准缺少标准号（standard_no/number）")
        elif ref_tag == "[P]":
            if not e.get("patent_no") and not e.get("number"):
                _warn("patent_no", "[P] 专利缺少专利号（patent_no/number）")
        elif ref_tag in ("[EB/OL]", "[DB/OL]", "[CP/OL]"):
            if not e.get("url") and not e.get("eprint"):
                _warn("url", f"{ref_tag} 电子资源缺少获取路径（url/eprint）")
            if not e.get("urldate"):
                _warn("urldate", f"{ref_tag} 电子资源缺少引用日期（urldate）")

    return {
        "ok": len(warnings) == 0,
        "total": len(entries),
        "warning_count": len(warnings),
        "warnings": warnings,
    }


def _load_entries_from_args(bib_path: Path | None, json_path: Path | None) -> list[dict[str, Any]]:
    if bib_path is not None:
        return parse_bibtex_entries(bib_path.read_text(encoding="utf-8-sig"))
    if json_path is not None:
        data = json.loads(json_path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get("references"), list):
            return [normalize_entry(x) for x in data["references"]]
        if isinstance(data, list):
            return [normalize_entry(x) for x in data]
        raise ValueError("JSON 输入需为文献列表或包含 references 数组的对象")
    raise ValueError("请指定 --bib 或 --json 输入文件")


def _esc_tex_simple(text: str) -> str:
    rep = {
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
    return re.sub(r"[\\&%$#_{}~^]", lambda m: rep[m.group(0)], text)


def _format_latex_bib_text(text: str) -> str:
    """对参考文献条目执行 LaTeX 转义并注入防孤立标签与防 Overfull 断行点。"""
    s = _esc_tex_simple(text)
    s = re.sub(
        r"(?<=[^\s])(\[(?:J|M|C|D|R|S|P|N|Z|EB|DB|CP)(?:/OL)?\])",
        r"\\nobreak\1",
        s,
    )
    s = s.replace("[C]//", "[C]//\\allowbreak ")

    def _break_url(m: re.Match[str]) -> str:
        u = m.group(0)
        pm = re.match(r"^(https?://)(.*)$", u)
        if not pm:
            return u
        proto, rest = pm.group(1), pm.group(2)
        rest = re.sub(r"([/\-?=])", r"\1\\allowbreak ", rest)
        return proto + rest

    s = re.sub(r"https?://[^\s]+", _break_url, s)

    def _break_code(m: re.Match[str]) -> str:
        tok = m.group(0)
        if tok.startswith("http"):
            return tok
        return re.sub(r"([/\-])", r"\1\\allowbreak ", tok)

    s = re.sub(r"(?<!\[)\b(?:10\.\d{4,9}/[^\s,;]+|[A-Z]{2,}[A-Z0-9/\-]{5,})\b", _break_code, s)
    return s


def format_latex_bibliography(bib_result: dict[str, Any], *, page_break: bool = True) -> str:
    """将 format_bibliography 结果转为零外部宏包依赖的 LaTeX 参考文献块。"""
    items = bib_result.get("items", [])
    if not items:
        return ""
    lead_cmd = "\\clearpage" if page_break else "\\vspace{12pt}"
    if bib_result.get("style") == "author-year":
        lines = [
            lead_cmd,
            "\\phantomsection",
            "\\section*{参考文献}",
            "\\addcontentsline{toc}{section}{参考文献}",
            "{\\raggedright\\sloppy\\emergencystretch=3em",
            "\\begin{list}{}{\\setlength{\\leftmargin}{2em}\\setlength{\\itemindent}{-2em}\\setlength{\\itemsep}{3pt}\\setlength{\\parsep}{0pt}}",
        ]
        for it in items:
            lines.append(f"  \\item {_format_latex_bib_text(it['text'])}")
        lines.append("\\end{list}}")
        return "\n".join(lines) + "\n"

    lines = [
        lead_cmd,
        "\\phantomsection\\addcontentsline{toc}{section}{参考文献}",
        "{\\raggedright\\sloppy\\emergencystretch=3em",
        "\\begin{thebibliography}{99}",
    ]
    for it in items:
        raw_key = str(it.get("key") or f"ref{it['index']}")
        key = re.sub(r"[\s{}\\%#$&_^~]+", "_", raw_key).strip("_") or f"ref{it['index']}"
        lines.append(f"  \\bibitem{{{key}}} {_format_latex_bib_text(it['text'])}")
    lines.append("\\end{thebibliography}}")
    return "\n".join(lines) + "\n"


def _strip_non_prose_for_citations(source_text: str) -> str:
    """剥离 Markdown 围栏代码块、行内反引号、LaTeX lstlisting/verbatim 环境与 LaTeX 注释行，避免引用核对误报。"""
    s = source_text
    # 1. Markdown 围栏代码块（```...``` 与 ~~~...~~~）
    s = re.sub(r"(?m)^[ \t]*`{3,}[^\n]*\n[\s\S]*?^[ \t]*`{3,}[ \t]*$", "", s)
    s = re.sub(r"(?m)^[ \t]*~{3,}[^\n]*\n[\s\S]*?^[ \t]*~{3,}[ \t]*$", "", s)
    # 2. LaTeX lstlisting / verbatim 环境
    s = re.sub(r"\\begin\{(?:lstlisting|verbatim)\*?\}(?:\[[^\]]*\])?[\s\S]*?\\end\{(?:lstlisting|verbatim)\*?\}", "", s)
    # 3. Markdown 行内反引号 `...`
    s = re.sub(r"`[^`\n]+`", "", s)
    # 4. LaTeX 注释：若为 LaTeX 源码则剥离所有非转义 % 至行尾；否则仅剥离以 % 开头的注释行（保留 Markdown 中的 50% 百分比）
    is_latex = bool(re.search(r"\\(?:documentclass|begin\{document\}|section\*?\{|cite[a-zA-Z*]*\{)", s))
    if is_latex:
        s = re.sub(r"(?<!\\)%[^\n]*", "", s)
    else:
        s = re.sub(r"(?m)^[ \t]*%[^\n]*$", "", s)
    return s


_CROSS_CHECK_CITE_RE = re.compile(
    r"(?P<latex_cite>\\(?:cite|citep|citet|textcite|autocite|footcite|parencite|citeauthor|citeyear|fullcite)\*?(?:\[[^\]]*\])*\{([^}]+)\})"
    r"|(?P<cite_colon>\[cite:\s*([^\]]+)\])"
    r"|(?P<pandoc_bracket>\[([^\[\]\n]*@[A-Za-z0-9_:\-.]+[^\[\]\n]*)\])"
)
_PANDOC_KEY_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_:\-]+(?:\.[A-Za-z0-9_:\-]+)*)")


def cross_check_citations(
    source_text: str,
    entries: list[dict[str, Any]] | str,
) -> dict[str, Any]:
    """对 Markdown/LaTeX 正文与参考文献（.bib 文本或条目列表）执行双向交叉核对。"""
    if isinstance(entries, str):
        parsed_entries = parse_bibtex_entries(entries)
    else:
        parsed_entries = [normalize_entry(item) for item in entries]

    bib_keys: list[str] = []
    seen_bib: set[str] = set()
    duplicate_bib_keys: list[str] = []
    seen_dup: set[str] = set()
    for ent in parsed_entries:
        k = str(ent.get("key") or "").strip()
        if not k:
            continue
        if k in seen_bib:
            if k not in seen_dup:
                seen_dup.add(k)
                duplicate_bib_keys.append(k)
        else:
            seen_bib.add(k)
            bib_keys.append(k)

    cleaned = _strip_non_prose_for_citations(source_text)
    cited_keys: list[str] = []
    citation_counts: dict[str, int] = {}

    def _record_key(raw_key: str) -> None:
        k = raw_key.strip().lstrip("@").strip()
        if not k:
            return
        if k not in citation_counts:
            cited_keys.append(k)
            citation_counts[k] = 0
        citation_counts[k] += 1

    for m in _CROSS_CHECK_CITE_RE.finditer(cleaned):
        if m.group("latex_cite"):
            inner = m.group(2) or ""
            for part in inner.split(","):
                _record_key(part)
        elif m.group("cite_colon"):
            inner = m.group(4) or ""
            for part in re.split(r"[,;\s]+", inner):
                _record_key(part)
        elif m.group("pandoc_bracket"):
            inner = m.group(6) or ""
            for km in _PANDOC_KEY_RE.finditer(inner):
                _record_key(km.group(1))

    cited_set = set(cited_keys)
    matched_keys = [k for k in cited_keys if k in seen_bib]
    missing_in_bib = [k for k in cited_keys if k not in seen_bib]
    uncited_in_bib = [k for k in bib_keys if k not in cited_set]

    return {
        "ok": len(missing_in_bib) == 0 and len(duplicate_bib_keys) == 0,
        "strict_ok": len(missing_in_bib) == 0 and len(uncited_in_bib) == 0 and len(duplicate_bib_keys) == 0,
        "cited_keys": cited_keys,
        "bib_keys": bib_keys,
        "matched_keys": matched_keys,
        "missing_in_bib": missing_in_bib,
        "uncited_in_bib": uncited_in_bib,
        "duplicate_bib_keys": duplicate_bib_keys,
        "citation_counts": citation_counts,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="GB/T 7714-2015 参考文献解析、格式化与字段审计工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fmt = sub.add_parser("format", help="格式化 BibTeX/JSON 为 GB/T 7714-2015 参考文献")
    p_fmt.add_argument("--bib", type=Path, help="输入 .bib 文件")
    p_fmt.add_argument("--json", type=Path, help="输入 .json 文件（含 references 或数组）")
    p_fmt.add_argument("--style", choices=("numeric", "author-year"), default="numeric")
    p_fmt.add_argument("--format", dest="out_fmt", choices=("text", "json", "latex"), default="text")
    p_fmt.add_argument("--out", type=Path, help="可选：输出到指定文件")

    p_lint = sub.add_parser("lint", help="审计 BibTeX/JSON 文献字段完整性")
    p_lint.add_argument("--bib", type=Path, help="输入 .bib 文件")
    p_lint.add_argument("--json", type=Path, help="输入 .json 文件")
    p_lint.add_argument("--strict", action="store_true", help="存在缺失字段告警时返回非零退出码")

    p_cc = sub.add_parser("cross-check", help="文内引用与参考文献双向交叉核对")
    p_cc.add_argument("--text", type=Path, required=True, help="Markdown 或 .tex 正文文件")
    p_cc.add_argument("--bib", type=Path, help="输入 .bib 文件")
    p_cc.add_argument("--json", type=Path, help="输入 .json 文件（含 references 或数组）")
    p_cc.add_argument("--strict", action="store_true", help="存在未引用幽灵文献（uncited_in_bib）时也返回非零退出码")

    args = parser.parse_args(argv)
    if args.cmd == "cross-check":
        source_text = args.text.read_text(encoding="utf-8-sig")
        if args.bib is not None:
            bib_source: list[dict[str, Any]] | str = args.bib.read_text(encoding="utf-8-sig")
        elif args.json is not None:
            bib_source = _load_entries_from_args(None, args.json)
        else:
            raise ValueError("请指定 --bib 或 --json 输入文件")
        res = cross_check_citations(source_text, bib_source)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if (not res["ok"]) or (args.strict and not res["strict_ok"]):
            return 1
        return 0

    entries = _load_entries_from_args(args.bib, args.json)

    if args.cmd == "format":
        bib_res = format_bibliography(entries, style=args.style)
        if args.out_fmt == "json":
            output = json.dumps(bib_res, ensure_ascii=False, indent=2)
        elif args.out_fmt == "latex":
            output = format_latex_bibliography(bib_res)
        else:
            output = "\n".join(it["full_text"] for it in bib_res["items"]) + ("\n" if bib_res["items"] else "")
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(output, encoding="utf-8")
        print(output, end="" if output.endswith("\n") else "\n")
        return 0

    if args.cmd == "lint":
        res = lint_references(entries)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if args.strict and not res["ok"]:
            return 1
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
