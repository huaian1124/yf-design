"""yf-design 学位论文与学术稿件全链路形式审查器（DOCX + PDF 12 条出版规范 + 有效印刷 DPI + 离线双模式报告）。"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import html
import importlib
import io
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import import_pymupdf as _import_pymupdf

_LAZY_MODULES: dict[str, str] = {
    "_cjk_typography": "_cjk_typography",
    "_diagnostics": "_diagnostics",
    "gbt7714": "gbt7714",
    "thesis_presets": "thesis_presets",
    "ET": "xml.etree.ElementTree",
    "zipfile": "zipfile",
}

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "_parse_hex": ("palette", "_parse_hex"),
    "build_poster_palette": ("palette", "build_poster_palette"),
    "build_semantic_tokens": ("palette", "build_semantic_tokens"),
    "contrast_ratio": ("palette", "contrast_ratio"),
    "hex_to_oklch": ("palette", "hex_to_oklch"),
    "nudge_away_from_tailwind": ("palette", "nudge_away_from_tailwind"),
    "oklch_to_hex": ("palette", "oklch_to_hex"),
    "resolve_theme": ("palette", "resolve_theme"),
}


def __getattr__(name: str) -> Any:
    if name in _LAZY_MODULES:
        mod = importlib.import_module(_LAZY_MODULES[name])
        globals()[name] = mod
        return mod
    target = _LAZY_EXPORTS.get(name)
    if target is not None:
        mod_name, attr_name = target
        val = getattr(importlib.import_module(mod_name), attr_name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(_LAZY_MODULES.keys()) | set(_LAZY_EXPORTS.keys()))


RULE_LABELS: dict[str, str] = {
    "R01": "R01 页面尺寸与页边距核查",
    "R02": "R02 空白页与极低内容页检测",
    "R03": "R03 DOCX 中英字体绑定审计",
    "R04": "R04 排版污染与占位符残留",
    "R05": "R05 裸露未解析源码与断链标记",
    "R06": "R06 重复前缀与重复节号",
    "R07": "R07 图/表编号连续性核查",
    "R08": "R08 孤立图表与失效交叉引用核查",
    "R09": "R09 嵌入式插图有效印刷 DPI 精确核查",
    "R10": "R10 学位论文核心结构完整性核查",
    "R11": "R11 GB/T 7714-2015 参考文献格式规范审计",
    "R12": "R12 正文引文与参考文献双向一致性",
}

CJK_RE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
A4_W_MM = 210.0
A4_H_MM = 297.0
EMU_PER_INCH = 914400.0
EMU_PER_MM = 36000.0
EMU_PER_CM = 360000.0
MIN_IMAGE_MM = 12.0

# R04 占位符模式
_PLACEHOLDER_WORD_RE = re.compile(r"\b(?:TODO|FIXME|TBD|DEMO)\b")
_LOREM_RE = re.compile(r"\bLorem\s+ipsum\b", re.IGNORECASE)
_AUTHOR_PLACEHOLDER_RE = re.compile(r"(?:^Author$|作者\s*[:：]\s*Author\b)")

# R05 裸露源码与未解析引用模式
_RAW_MARKUP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (r"\mathcal", re.compile(r"\\mathcal\b")),
    (r"\frac{", re.compile(r"\\frac\{")),
    (r"\begin{", re.compile(r"\\begin\{")),
    (r"\ref{", re.compile(r"\\ref\{")),
    (r"\eqref{", re.compile(r"\\eqref\{")),
    (r"\cite{", re.compile(r"\\cite\{")),
    ("[@key]", re.compile(r"\[@[A-Za-z0-9_:\-]+")),
    ("@fig/@tab/@eq", re.compile(r"(?:^|[\s（(，,。;；])@(?:fig|tab|eq):[A-Za-z0-9_\-]+")),
    ("[?]", re.compile(r"\[\?\]")),
    ("??", re.compile(r"(?<![A-Za-z0-9:/?=&])\?\?(?![A-Za-z0-9?])")),
    ('TITLE="', re.compile(r'TITLE="')),
)

# R06 重复前缀与重复节号模式
_DUP_PREFIX_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("重复图前缀", re.compile(r"图\s*图\s*\d")),
    ("重复表前缀", re.compile(r"表\s*表\s*\d")),
    ("重复式前缀", re.compile(r"式\s*式\s*\(?\d")),
    ("重复定理前缀", re.compile(r"定理\s*定理\s*\d")),
    ("重复算法前缀", re.compile(r"算法\s*算法\s*\d")),
    ("重复注前缀", re.compile(r"注\s*[：:]\s*注\s*[：:]")),
)
_DUP_SEC_ARABIC_RE = re.compile(r"^\s*(\d+(?:\.\d+)+)\s+\1(?:\s|$|[^\d.])")
_DUP_SEC_CHAPTER_RE = re.compile(r"^\s*第\s*(\d+)\s*章\s+\1(?:\s|$|[^\d.\-])")

# R07/R08 图表题注与引用模式
_CAPTION_LINE_RE = re.compile(r"^\s*(图|表)\s*(\d+(?:[-.]\d+)?)(?:\s*[:：]|\s+)(.*)$")
_CAPTION_PROSE_LEAD_RE = re.compile(
    r"^(?:所示|展示|表明|给出|列出|汇总|对比|反映|揭示|说明|总结|显示|描绘|统计|中|的|为|是|可|可见|与|和)"
)
_TOC_LINE_RE = re.compile(r"(?:[.·…]{3,}\s*\d+\s*$|\t\s*\d+\s*$)")
_XREF_RE = re.compile(r"(图|表)\s*(\d+(?:[-.]\d+)?)")

# R11/R12 参考文献与引文模式
_REF_HEADING_RE = re.compile(r"^\s*(?:参\s*考\s*文\s*献|References)\s*$", re.IGNORECASE)
_POST_REF_HEADING_RE = re.compile(
    r"^\s*(?:致\s*谢|Acknowledgements?|附\s*录|Appendix|个人简历|攻读学位期间|作者简介|声明)",
    re.IGNORECASE,
)
_ACK_HEADING_RE = re.compile(r"^\s*(?:致\s*谢|Acknowledgements?)\s*$", re.IGNORECASE)
_REF_ITEM_RE = re.compile(r"^\s*\[(\d+)\]\s*(.+)$")
_GBT_TYPE_RE = re.compile(r"\[(?:J|M|C|D|R|S|P|N|Z|EB|DB|CP)(?:/OL)?\]")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_INVERTED_CORP_RE = re.compile(
    r"\b(?:INSTITUTE|UNIVERSITY|COLLEGE|ACADEMY|COMMITTEE|ASSOCIATION|SOCIETY|"
    r"ORGANIZATION|ORGANISATION|FOUNDATION|COUNCIL|CENTER|CENTRE|CONSORTIUM|"
    r"DEPARTMENT|MINISTRY|BUREAU|CORPORATION|COMPANY|PRESS|LABORATORY|LABS?|OPENAI|GOOGLE|MICROSOFT|IEEE|ACM)\s+[A-Z]{1,3}(?:[.,\s]|$)"
)
_NUMERIC_CITE_RE = re.compile(
    r"\[(\d+(?:\s*[-–—]\s*\d+)?(?:\s*[,，]\s*\d+(?:\s*[-–—]\s*\d+)?)*)\]"
)

# XML 命名空间（DOCX）
_W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_WP_NS = "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
_A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
_R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"


def _add_finding(
    findings: list[dict[str, Any]],
    *,
    rule: str,
    code: str,
    severity: str,
    category: str,
    location: str,
    evidence: str,
    fix: str,
) -> None:
    findings.append(
        {
            "rule": rule,
            "code": code,
            "severity": severity,
            "category": category,
            "location": location,
            "evidence": evidence[:240],
            "fix": fix,
        }
    )


def _normalize_preset(preset: str | None) -> str | None:
    if not preset:
        return None
    s = str(preset).strip().lower()
    return s or None


def _is_code_style_name(style_name: str) -> bool:
    low = (style_name or "").lower()
    return any(tok in low for tok in ("code", "verbatim", "listing", "preformat", "source", "代码"))


def _split_num_label(num_str: str) -> tuple[str, int] | None:
    """将 '1-2' / '1.2' 拆为 ('1', 2)，将 '3' 拆为 ('', 3)。"""
    s = num_str.strip()
    m = re.fullmatch(r"(\d+)[-.](\d+)", s)
    if m:
        return m.group(1), int(m.group(2))
    if s.isdigit():
        return "", int(s)
    return None


def _canonical_num(num_str: str) -> str:
    """将图/表编号规范化（统一连字符，便于交叉引用比对）。"""
    return num_str.strip().replace(".", "-")


def _expand_numeric_citation(expr: str) -> list[int]:
    """展开数值引用表达式，例如 '1-3, 5' -> [1, 2, 3, 5]。"""
    out: list[int] = []
    for part in re.split(r"[,，]", expr):
        token = part.strip()
        if not token:
            continue
        m_range = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", token)
        if m_range:
            a, b = int(m_range.group(1)), int(m_range.group(2))
            if 1 <= a <= b <= 999 and (b - a) <= 50:
                out.extend(range(a, b + 1))
        elif token.isdigit():
            val = int(token)
            if 1 <= val <= 999:
                out.append(val)
    return out


def _detect_thesis_mode(lines: list[dict[str, Any]], preset: str | None) -> bool:
    import thesis_presets
    if thesis_presets.is_thesis_template(preset):
        return True
    sample = "\n".join(item["text"] for item in lines[:80])
    return any(k in sample for k in ("学位论文", "硕士论文", "博士论文", "独创性声明", "学位论文原创性声明"))


def _extract_reference_section(
    lines: list[dict[str, Any]],
) -> tuple[int, int, list[dict[str, Any]]]:
    """定位参考文献区域，返回 (start_idx, end_idx, entries)；自动跳过目录中的同名条目。"""
    candidates: list[int] = []
    for i, item in enumerate(lines):
        txt = item["text"].strip()
        if _REF_HEADING_RE.match(txt) and not _TOC_LINE_RE.search(txt):
            candidates.append(i)
    if not candidates:
        return -1, -1, []

    best: tuple[int, int, list[dict[str, Any]]] = (-1, -1, [])
    for start_idx in candidates:
        end_idx = len(lines)
        for j in range(start_idx + 1, len(lines)):
            txt = lines[j]["text"].strip()
            if _POST_REF_HEADING_RE.match(txt) and not _TOC_LINE_RE.search(txt):
                end_idx = j
                break

        entries: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        for k in range(start_idx + 1, end_idx):
            txt = lines[k]["text"].strip()
            if not txt:
                continue
            # 跳过页眉/纯页码行
            if txt.isdigit() and len(txt) <= 4:
                continue
            m = _REF_ITEM_RE.match(txt)
            if m:
                if current is not None:
                    entries.append(current)
                current = {
                    "num": int(m.group(1)),
                    "text": m.group(2).strip(),
                    "full_text": txt,
                    "location": lines[k]["location"],
                }
            elif current is not None:
                # PDF 跨行续行拼接
                current["text"] = f"{current['text']} {txt}".strip()
                current["full_text"] = f"{current['full_text']} {txt}".strip()
        if current is not None:
            entries.append(current)

        # 优先选择包含文献条目的区域；同等条目数时取文末出现的真实参考文献节（跳过前文目录）
        if best[0] == -1 or len(entries) > len(best[2]) or (len(entries) == len(best[2]) and start_idx > best[0]):
            best = (start_idx, end_idx, entries)
    return best


def _run_text_rules(
    lines: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    *,
    preset: str | None,
    has_toc_field: bool = False,
) -> dict[str, int]:
    """执行跨格式通用文本规则 R04/R05/R06/R07/R08/R10/R11/R12，返回统计计数。"""
    ref_start, ref_end, ref_entries = _extract_reference_section(lines)

    # 跟踪致谢区域以精准捕捉孤立竖线 `|`
    in_ack_section = False

    # R04 / R05 / R06 逐行扫描
    for idx, item in enumerate(lines):
        raw = item["text"]
        txt = raw.strip()
        loc = item["location"]
        is_code = bool(item.get("is_code", False))
        if not txt:
            continue

        if _ACK_HEADING_RE.match(txt) and not _TOC_LINE_RE.search(txt):
            in_ack_section = True
        elif in_ack_section and (
            _REF_HEADING_RE.match(txt)
            or re.match(r"^\s*(?:第\s*(?:\d+|[一二三四五六七八九十]+)\s*章|附\s*录|个人简历)", txt)
        ):
            in_ack_section = False

        # R04: 占位符与排版污染
        m_ph = _PLACEHOLDER_WORD_RE.search(txt)
        if m_ph and not is_code:
            _add_finding(
                findings,
                rule="R04",
                code="placeholder-leak",
                severity="error",
                category="content-hygiene",
                location=loc,
                evidence=txt,
                fix=f"清除未完成占位标记「{m_ph.group(0)}」并补全正式学术表述。",
            )
        elif _LOREM_RE.search(txt):
            _add_finding(
                findings,
                rule="R04",
                code="placeholder-leak",
                severity="error",
                category="content-hygiene",
                location=loc,
                evidence=txt,
                fix="删除拉丁占位文本 Lorem ipsum 并替换为真实正文内容。",
            )
        elif _AUTHOR_PLACEHOLDER_RE.search(txt):
            _add_finding(
                findings,
                rule="R04",
                code="placeholder-leak",
                severity="error",
                category="content-hygiene",
                location=loc,
                evidence=txt,
                fix="将封面/元信息中的英文占位符 Author 替换为真实作者姓名。",
            )
        elif txt == "|" or (in_ack_section and txt.strip() in ("|", "｜")):
            _add_finding(
                findings,
                rule="R04",
                code="placeholder-leak",
                severity="error",
                category="content-hygiene",
                location=loc,
                evidence=f"{'致谢节' if in_ack_section else '正文'}残留孤立竖线：{txt}",
                fix="检查 YAML 多行块标量 `|` 解析或模板字段，补写完整致谢正文。",
            )

        # R05: 裸露未解析源码与断链标记（跳过明确代码块）
        if not is_code:
            for label, pat in _RAW_MARKUP_PATTERNS:
                if pat.search(txt):
                    _add_finding(
                        findings,
                        rule="R05",
                        code="raw-markup-leak",
                        severity="error",
                        category="markup-integrity",
                        location=loc,
                        evidence=f"检测到未解析源码标记 {label}：{txt}",
                        fix="检查公式、交叉引用、文献键或代码块属性解析，确保输出无裸露源码。",
                    )
                    break

        # R06: 重复前缀与重复节号
        if not is_code:
            for desc, pat in _DUP_PREFIX_PATTERNS:
                if pat.search(txt):
                    _add_finding(
                        findings,
                        rule="R06",
                        code="duplicate-prefix",
                        severity="error",
                        category="numbering",
                        location=loc,
                        evidence=f"{desc}：{txt}",
                        fix="去除重复的图/表/式/定理/算法/注前缀，保留单一规范编号。",
                    )
                    break
            if _DUP_SEC_ARABIC_RE.match(txt) or _DUP_SEC_CHAPTER_RE.match(txt):
                _add_finding(
                    findings,
                    rule="R06",
                    code="duplicate-section-number",
                    severity="error",
                    category="numbering",
                    location=loc,
                    evidence=txt,
                    fix="移除标题中重复生成的章节编号，确保编号唯一。",
                )

    # R07: 图/表题注提取与编号连续性核查
    fig_captions: list[dict[str, Any]] = []
    tab_captions: list[dict[str, Any]] = []
    caption_line_indices: set[int] = set()

    for idx, item in enumerate(lines):
        if ref_start != -1 and ref_start <= idx < ref_end:
            continue
        if item.get("is_code"):
            continue
        txt = item["text"].strip()
        if not txt or _TOC_LINE_RE.search(txt):
            continue
        m_cap = _CAPTION_LINE_RE.match(txt)
        if not m_cap:
            continue
        kind, num_raw, tail = m_cap.group(1), m_cap.group(2), m_cap.group(3).strip()
        # 过滤正文叙述句（如“图 1-1 展示了……。”）
        if len(txt) > 95 or _CAPTION_PROSE_LEAD_RE.match(tail):
            continue
        if "。" in tail[:-1]:
            continue
        parsed = _split_num_label(num_raw)
        if parsed is None:
            continue
        chap_key, seq_num = parsed
        rec = {
            "kind": kind,
            "num_raw": num_raw,
            "canon": _canonical_num(num_raw),
            "chap": chap_key,
            "seq": seq_num,
            "location": item["location"],
            "text": txt,
        }
        caption_line_indices.add(idx)
        if kind == "图":
            fig_captions.append(rec)
        else:
            tab_captions.append(rec)

    def _check_caption_sequence(records: list[dict[str, Any]], kind_cn: str, gap_code: str) -> None:
        seen_counts: Counter[str] = Counter()
        first_loc: dict[str, str] = {}
        by_chap: dict[str, list[dict[str, Any]]] = {}
        for r in records:
            c = r["canon"]
            seen_counts[c] += 1
            first_loc.setdefault(c, r["location"])
            by_chap.setdefault(r["chap"], []).append(r)

        for canon_num, cnt in seen_counts.items():
            if cnt > 1:
                _add_finding(
                    findings,
                    rule="R07",
                    code="duplicate-caption-number",
                    severity="error",
                    category="numbering",
                    location=first_loc[canon_num],
                    evidence=f"{kind_cn} {canon_num} 重复出现 {cnt} 次",
                    fix=f"重新编排重复的{kind_cn}编号，确保全文题注编号唯一。",
                )

        for chap, grp in by_chap.items():
            seqs = sorted({r["seq"] for r in grp})
            if not seqs:
                continue
            max_seq = seqs[-1]
            missing = [n for n in range(1, max_seq + 1) if n not in set(seqs)]
            if missing:
                prefix = f"{chap}-" if chap else ""
                miss_labels = ", ".join(f"{kind_cn} {prefix}{n}" for n in missing)
                _add_finding(
                    findings,
                    rule="R07",
                    code=gap_code,
                    severity="error",
                    category="numbering",
                    location=grp[-1]["location"],
                    evidence=f"检测到{kind_cn}编号断号，缺失：{miss_labels}",
                    fix=f"核对并顺延修复{kind_cn}题注编号，消除断号。",
                )

    _check_caption_sequence(fig_captions, "图", "figure-numbering-gap")
    _check_caption_sequence(tab_captions, "表", "table-numbering-gap")

    # R08: 孤立图表与失效交叉引用核查
    fig_cap_set = {r["canon"] for r in fig_captions}
    tab_cap_set = {r["canon"] for r in tab_captions}
    fig_refs: dict[str, str] = {}
    tab_refs: dict[str, str] = {}

    for idx, item in enumerate(lines):
        if idx in caption_line_indices:
            continue
        if ref_start != -1 and ref_start <= idx < ref_end:
            continue
        if item.get("is_code"):
            continue
        txt = item["text"].strip()
        if not txt or _TOC_LINE_RE.search(txt):
            continue
        for m_ref in _XREF_RE.finditer(txt):
            kind, num_raw = m_ref.group(1), m_ref.group(2)
            canon = _canonical_num(num_raw)
            if kind == "图":
                fig_refs.setdefault(canon, item["location"])
            else:
                tab_refs.setdefault(canon, item["location"])

    for canon, loc in fig_refs.items():
        if canon not in fig_cap_set:
            _add_finding(
                findings,
                rule="R08",
                code="dangling-xref",
                severity="error",
                category="cross-reference",
                location=loc,
                evidence=f"正文引用了「图 {canon}」，但全文未找到对应图题注",
                fix="补齐对应图题注或修正正文中的错误图号引用。",
            )
    for canon, loc in tab_refs.items():
        if canon not in tab_cap_set:
            _add_finding(
                findings,
                rule="R08",
                code="dangling-xref",
                severity="error",
                category="cross-reference",
                location=loc,
                evidence=f"正文引用了「表 {canon}」，但全文未找到对应表题注",
                fix="补齐对应表题注或修正正文中的错误表号引用。",
            )
    for r in fig_captions:
        if r["canon"] not in fig_refs:
            _add_finding(
                findings,
                rule="R08",
                code="uncited-figure",
                severity="warn",
                category="cross-reference",
                location=r["location"],
                evidence=f"孤立插图「图 {r['num_raw']}」在正文中从未被引用",
                fix=f"在对应正文段落中补充「如图 {r['num_raw']} 所示」等交叉引用。",
            )
    for r in tab_captions:
        if r["canon"] not in tab_refs:
            _add_finding(
                findings,
                rule="R08",
                code="uncited-table",
                severity="warn",
                category="cross-reference",
                location=r["location"],
                evidence=f"孤立表格「表 {r['num_raw']}」在正文中从未被引用",
                fix=f"在对应正文段落中补充「见表 {r['num_raw']}」等交叉引用。",
            )

    # R10: 学位论文核心结构完整性核查
    if _detect_thesis_mode(lines, preset):
        all_lines_txt = [it["text"].strip() for it in lines if it["text"].strip()]
        joined = "\n".join(all_lines_txt)
        has_cn_abs = bool(re.search(r"(?:^|\n)\s*摘\s*要\s*(?:\n|$|[:：])", joined))
        has_en_abs = bool(re.search(r"(?:^|\n)\s*Abstract\s*(?:\n|$|[:：])", joined, re.IGNORECASE))
        has_toc = has_toc_field or bool(
            re.search(r"(?:^|\n)\s*(?:目\s*录|Contents|Table\s+of\s+Contents)\s*(?:\n|$)", joined, re.IGNORECASE)
        )
        has_chapters = bool(
            re.search(
                r"(?:^|\n)\s*(?:第\s*(?:\d+|[一二三四五六七八九十]+)\s*章|Chapter\s+\d+|1\s+(?:绪论|引言|导论|概述))",
                joined,
                re.IGNORECASE,
            )
        )
        has_refs = ref_start != -1
        has_ack = bool(re.search(r"(?:^|\n)\s*(?:致\s*谢|Acknowledgements?)\s*(?:\n|$)", joined, re.IGNORECASE))

        checks = [
            (has_cn_abs, "中文摘要", "error"),
            (has_chapters, "正文分章结构", "error"),
            (has_refs, "参考文献", "error"),
            (has_en_abs, "英文 Abstract", "warn"),
            (has_toc, "目录", "warn"),
            (has_ack, "致谢", "warn"),
        ]
        for present, sec_name, sev in checks:
            if not present:
                _add_finding(
                    findings,
                    rule="R10",
                    code="missing-thesis-section",
                    severity=sev,
                    category="thesis-structure",
                    location="全文结构",
                    evidence=f"学位论文缺少必需结构模块：{sec_name}",
                    fix=f"补充规范的「{sec_name}」章节以符合高校学位论文体例要求。",
                )

    # R11: GB/T 7714-2015 参考文献格式规范审计
    ref_nums: set[int] = set()
    if ref_entries:
        nums = [e["num"] for e in ref_entries]
        ref_nums = set(nums)
        expected_max = max(nums)
        missing_ref_nums = [n for n in range(1, expected_max + 1) if n not in ref_nums]
        dup_ref_nums = [n for n, c in Counter(nums).items() if c > 1]
        if missing_ref_nums or dup_ref_nums:
            parts: list[str] = []
            if missing_ref_nums:
                parts.append(f"缺失序号 {missing_ref_nums}")
            if dup_ref_nums:
                parts.append(f"重复序号 {dup_ref_nums}")
            _add_finding(
                findings,
                rule="R11",
                code="bib-numbering-gap",
                severity="error",
                category="bibliography",
                location=ref_entries[0]["location"],
                evidence="参考文献顺序编码不连续：" + "；".join(parts),
                fix="按 GB/T 7714-2015 顺序编码制重排参考文献编号 [1]..[N]。",
            )

        for e in ref_entries:
            body = e["text"]
            issues: list[str] = []
            if not _GBT_TYPE_RE.search(body):
                issues.append("缺少 GB/T 7714 文献类型标识（如 [J]/[M]/[C]/[D]/[EB/OL]）")
            if not _YEAR_RE.search(body):
                issues.append("缺少出版年份")
            # 检查疑似英文机构作者被错误倒置（复用 gbt7714 机构识别语义）
            author_seg = body.split(".", 1)[0]
            if _INVERTED_CORP_RE.search(author_seg):
                import gbt7714
                if gbt7714._is_corporate_author(author_seg):
                    issues.append("疑似机构/团体作者被按个人姓名倒置拆分")
            if issues:
                _add_finding(
                    findings,
                    rule="R11",
                    code="bib-format-issue",
                    severity="warn",
                    category="bibliography",
                    location=e["location"],
                    evidence=f"[{e['num']}] " + "；".join(issues) + f"（{body[:90]}）",
                    fix="按 GB/T 7714-2015 补全文献类型标识、出版年份并保护机构作者原序。",
                )

    # R12: 正文引文与参考文献双向一致性
    cited_nums: dict[int, str] = {}
    for idx, item in enumerate(lines):
        if ref_start != -1 and ref_start <= idx < ref_end:
            continue
        if item.get("is_code"):
            continue
        txt = item["text"].strip()
        if not txt or _TOC_LINE_RE.search(txt):
            continue
        for m_cite in _NUMERIC_CITE_RE.finditer(txt):
            expr = m_cite.group(1)
            for n in _expand_numeric_citation(expr):
                cited_nums.setdefault(n, item["location"])

    if ref_nums or cited_nums:
        for n, loc in sorted(cited_nums.items()):
            if n not in ref_nums:
                _add_finding(
                    findings,
                    rule="R12",
                    code="dangling-citation",
                    severity="error",
                    category="bibliography",
                    location=loc,
                    evidence=f"正文引用了 [{n}]，但参考文献列表中无此编号（当前共 {len(ref_nums)} 条）",
                    fix=f"核对引文编号 [{n}]，补充对应参考文献或修正误引编号。",
                )
        for e in ref_entries:
            if e["num"] not in cited_nums:
                _add_finding(
                    findings,
                    rule="R12",
                    code="uncited-reference",
                    severity="warn",
                    category="bibliography",
                    location=e["location"],
                    evidence=f"参考文献 [{e['num']}] 在正文中从未被引用",
                    fix=f"在正文适当位置补充引用 [{e['num']}]，或移除未引用的冗余文献。",
                )

    return {
        "figures_found": len(fig_captions),
        "tables_found": len(tab_captions),
        "references_found": len(ref_entries),
    }


def _finalize_report(
    *,
    target_path: Path,
    file_type: str,
    preset: str | None,
    pages_or_sections: int,
    paragraphs_or_lines: int,
    text_stats: dict[str, int],
    images: list[dict[str, Any]],
    findings: list[dict[str, Any]],
    applicable_rules: tuple[str, ...],
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    error_count = sum(1 for f in findings if f["severity"] == "error")
    warning_count = sum(1 for f in findings if f["severity"] == "warn")
    info_count = sum(1 for f in findings if f["severity"] == "info")

    score = max(0, min(100, 100 - error_count * 15 - warning_count * 4))
    if score >= 90:
        grade = "A"
    elif score >= 75:
        grade = "B"
    elif score >= 60:
        grade = "C"
    else:
        grade = "D"

    failed_rules = {f["rule"] for f in findings if f["severity"] in ("error", "warn")}
    passed_checks = [RULE_LABELS[r] for r in applicable_rules if r not in failed_rules]

    min_dpi = min((img["effective_dpi"] for img in images), default=None)
    sarif_saved: str | None = None
    if sarif_out is not None:
        import _diagnostics
        norm_findings = [
            _diagnostics.normalize_finding(
                item,
                source="yf-design.thesis_audit",
                default_file=str(target_path.resolve()),
            )
            for item in findings
        ]
        sarif_saved = str(
            _diagnostics.write_sarif_log(
                sarif_out,
                norm_findings,
                tool_name="yf-design-thesis-audit",
            )
        )

    return {
        "ok": error_count == 0,
        "target": str(target_path.resolve()),
        "file_type": file_type,
        "preset": preset,
        "score": score,
        "grade": grade,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "omml_equation_count": text_stats.get("omml_equation_count", 0),
        "stats": {
            "pages_or_sections": pages_or_sections,
            "paragraphs_or_lines": paragraphs_or_lines,
            "figures_found": text_stats["figures_found"],
            "tables_found": text_stats["tables_found"],
            "references_found": text_stats["references_found"],
            "images_checked": len(images),
            "min_image_dpi": round(min_dpi, 1) if min_dpi is not None else None,
            "omml_equation_count": text_stats.get("omml_equation_count", 0),
        },
        "images": images,
        "findings": findings,
        "passed_checks": passed_checks,
        "sarif_out": sarif_saved,
    }


def _audit_docx_xml_fonts_and_images(
    docx_path: Path,
    findings: list[dict[str, Any]],
    images: list[dict[str, Any]],
) -> bool:
    """解析 DOCX 底层 XML：执行 R03 中英字体绑定审计、R09 嵌入式插图 DPI 精确计算，并检测 TOC 域。"""
    import xml.etree.ElementTree as ET
    import zipfile
    from PIL import Image

    has_toc_field = False
    with zipfile.ZipFile(docx_path, "r") as zf:
        names = set(zf.namelist())
        if "word/document.xml" not in names:
            return False

        # 1. 解析 styles.xml 获取 docDefaults 与各样式 eastAsia 继承链
        doc_default_ea = ""
        style_ea: dict[str, str] = {}
        style_parent: dict[str, str] = {}
        if "word/styles.xml" in names:
            styles_root = ET.fromstring(zf.read("word/styles.xml"))
            dd = styles_root.find(f"{{{_W_NS}}}docDefaults")
            if dd is not None:
                rf = dd.find(f".//{{{_W_NS}}}rFonts")
                if rf is not None:
                    doc_default_ea = (rf.attrib.get(f"{{{_W_NS}}}eastAsia") or "").strip()
            for st in styles_root.findall(f"{{{_W_NS}}}style"):
                sid = st.attrib.get(f"{{{_W_NS}}}styleId", "")
                if not sid:
                    continue
                rf = st.find(f".//{{{_W_NS}}}rPr/{{{_W_NS}}}rFonts")
                if rf is not None:
                    ea = (rf.attrib.get(f"{{{_W_NS}}}eastAsia") or "").strip()
                    if ea:
                        style_ea[sid] = ea
                bo = st.find(f"{{{_W_NS}}}basedOn")
                if bo is not None:
                    pval = (bo.attrib.get(f"{{{_W_NS}}}val") or "").strip()
                    if pval:
                        style_parent[sid] = pval

        def _style_has_ea(sid: str | None) -> bool:
            cur = sid
            visited: set[str] = set()
            while cur and cur not in visited:
                visited.add(cur)
                if style_ea.get(cur):
                    return True
                cur = style_parent.get(cur)
            return bool(doc_default_ea)

        # 2. 解析 relationships 映射 rId -> media 路径
        rels_map: dict[str, str] = {}
        if "word/_rels/document.xml.rels" in names:
            rels_root = ET.fromstring(zf.read("word/_rels/document.xml.rels"))
            for rel in rels_root.findall(f"{{{_REL_NS}}}Relationship"):
                rid = rel.attrib.get("Id", "")
                target = rel.attrib.get("Target", "")
                if rid and target:
                    rels_map[rid] = target

        # 3. 扫描 word/document.xml
        doc_root = ET.fromstring(zf.read("word/document.xml"))

        # 检测 Word TOC 目录域
        for instr in doc_root.findall(f".//{{{_W_NS}}}instrText"):
            if instr.text and "TOC" in instr.text.upper():
                has_toc_field = True
                break

        # R03: 统计含 CJK 字符的 run 是否具备 eastAsia 绑定
        total_cjk_chars = 0
        unbound_cjk_chars = 0
        for p in doc_root.findall(f".//{{{_W_NS}}}p"):
            p_style_el = p.find(f"{{{_W_NS}}}pPr/{{{_W_NS}}}pStyle")
            p_style_id = p_style_el.attrib.get(f"{{{_W_NS}}}val") if p_style_el is not None else "Normal"
            p_has_ea = _style_has_ea(p_style_id)

            for r in p.findall(f".//{{{_W_NS}}}r"):
                texts = [t.text for t in r.findall(f"{{{_W_NS}}}t") if t.text]
                if not texts:
                    continue
                joined_t = "".join(texts)
                cjk_cnt = len(CJK_RE.findall(joined_t))
                if cjk_cnt == 0:
                    continue
                total_cjk_chars += cjk_cnt
                rpr = r.find(f"{{{_W_NS}}}rPr")
                r_has_ea = False
                if rpr is not None:
                    rf = rpr.find(f"{{{_W_NS}}}rFonts")
                    if rf is not None and (rf.attrib.get(f"{{{_W_NS}}}eastAsia") or "").strip():
                        r_has_ea = True
                    if not r_has_ea:
                        rs = rpr.find(f"{{{_W_NS}}}rStyle")
                        if rs is not None and _style_has_ea(rs.attrib.get(f"{{{_W_NS}}}val")):
                            r_has_ea = True
                if not (r_has_ea or p_has_ea):
                    unbound_cjk_chars += cjk_cnt

        if total_cjk_chars > 0:
            ratio = unbound_cjk_chars / total_cjk_chars
            if ratio > 0.60:
                _add_finding(
                    findings,
                    rule="R03",
                    code="missing-eastasia-font",
                    severity="error",
                    category="typography",
                    location="word/document.xml",
                    evidence=f"未绑定 w:eastAsia 中文字体的中文字符占比 {ratio * 100:.1f}%（{unbound_cjk_chars}/{total_cjk_chars}）",
                    fix="在样式表或 run 级 w:rFonts 中显式设置 w:eastAsia（如 SimSun/SimHei），避免 Word/WPS 中文回退乱码。",
                )
            elif ratio > 0.20:
                _add_finding(
                    findings,
                    rule="R03",
                    code="missing-eastasia-font",
                    severity="warn",
                    category="typography",
                    location="word/document.xml",
                    evidence=f"未绑定 w:eastAsia 中文字体的中文字符占比 {ratio * 100:.1f}%（{unbound_cjk_chars}/{total_cjk_chars}）",
                    fix="补齐正文与标题样式的 w:eastAsia 中文字体绑定。",
                )

        # R09: 嵌入式插图有效印刷 DPI 精确核查
        img_idx = 0
        for p_idx, p in enumerate(doc_root.findall(f".//{{{_W_NS}}}p"), start=1):
            for drawing in p.findall(f".//{{{_W_NS}}}drawing"):
                extent = drawing.find(f".//{{{_WP_NS}}}extent")
                blip = drawing.find(f".//{{{_A_NS}}}blip")
                if extent is None or blip is None:
                    continue
                try:
                    cx = int(extent.attrib.get("cx", "0"))
                    cy = int(extent.attrib.get("cy", "0"))
                except ValueError:
                    continue
                if cx <= 0 or cy <= 0:
                    continue
                rid = blip.attrib.get(f"{{{_R_NS}}}embed", "")
                rel_target = rels_map.get(rid, "")
                if not rel_target:
                    continue
                zip_member = rel_target.lstrip("/")
                if not zip_member.startswith("word/"):
                    zip_member = f"word/{zip_member}"
                if zip_member not in names:
                    continue

                w_in = cx / EMU_PER_INCH
                h_in = cy / EMU_PER_INCH
                w_mm = cx / EMU_PER_MM
                h_mm = cy / EMU_PER_MM
                if w_mm < MIN_IMAGE_MM or h_mm < MIN_IMAGE_MM:
                    continue

                try:
                    with Image.open(io.BytesIO(zf.read(zip_member))) as im:
                        px_w, px_h = im.size
                except Exception:
                    continue
                if px_w <= 0 or px_h <= 0:
                    continue

                img_idx += 1
                eff_dpi = min(px_w / w_in, px_h / h_in)
                status = "error" if eff_dpi < 150.0 else ("warn" if eff_dpi < 250.0 else "pass")
                img_name = Path(zip_member).name
                loc = f"第 {p_idx} 段 ({img_name})"
                images.append(
                    {
                        "name": img_name,
                        "location": loc,
                        "src_px": [int(px_w), int(px_h)],
                        "placed_mm": [round(w_mm, 1), round(h_mm, 1)],
                        "effective_dpi": round(eff_dpi, 1),
                        "status": status,
                    }
                )
                if status in ("error", "warn"):
                    _add_finding(
                        findings,
                        rule="R09",
                        code="low-dpi-image",
                        severity=status,
                        category="image-quality",
                        location=loc,
                        evidence=(
                            f"插图 {img_name} 原始 {px_w}×{px_h}px，版面尺寸 {w_mm:.1f}×{h_mm:.1f}mm，"
                            f"有效印刷分辨率仅 {eff_dpi:.1f} DPI"
                        ),
                        fix="请重新导出 ≥300 DPI 高清插图或缩小版面放置尺寸，确保印刷清晰无锯齿。",
                    )

    return has_toc_field


_RAW_LATEX_MATH_LEAK_RE = re.compile(
    r"(?:\\(?:frac|dfrac|tfrac|sqrt|sum|int|iint|iiint|oint|prod|lim)\s*(?:\{|_|\^|\\)"
    r"|\\begin\{(?:align|aligned|gather|gathered|cases|matrix|pmatrix|bmatrix|equation)\*?\}"
    r"|\$\$[^$]+\$\$)"
)
_MATHTYPE_TOGGLE_TEX_RE = re.compile(r"\\\[.*?\\\]", flags=re.DOTALL)


def audit_docx(docx_path: Path, *, preset: str | None = None, sarif_out: Path | str | None = None) -> dict[str, Any]:
    """对 .docx 学位论文或学术稿件执行全套 12 条出版级形式审查。"""
    import docx

    target = Path(docx_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"DOCX 文件不存在：{target}")

    norm_preset = _normalize_preset(preset)
    doc = docx.Document(str(target))
    findings: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []

    # R01: 页面尺寸与页边距核查
    import thesis_presets
    preset_cfg = thesis_presets.get_thesis_preset(norm_preset) if thesis_presets.is_thesis_template(norm_preset) else None
    for s_idx, sec in enumerate(doc.sections, start=1):
        loc = f"第 {s_idx} 节"
        w_mm = (sec.page_width or 0) / EMU_PER_MM
        h_mm = (sec.page_height or 0) / EMU_PER_MM
        short_mm, long_mm = sorted((w_mm, h_mm))
        if abs(short_mm - A4_W_MM) > 3.0 or abs(long_mm - A4_H_MM) > 3.0:
            _add_finding(
                findings,
                rule="R01",
                code="page-geometry",
                severity="warn",
                category="page-layout",
                location=loc,
                evidence=f"页面尺寸为 {w_mm:.1f}×{h_mm:.1f}mm，偏离标准 A4 (210×297mm, ±3mm)",
                fix="将页面尺寸调整为标准 A4（210×297mm）。",
            )

        margins = {
            "top": (sec.top_margin or 0) / EMU_PER_CM,
            "bottom": (sec.bottom_margin or 0) / EMU_PER_CM,
            "left": (sec.left_margin or 0) / EMU_PER_CM,
            "right": (sec.right_margin or 0) / EMU_PER_CM,
        }
        extreme = [f"{k}={v:.2f}cm" for k, v in margins.items() if v < 1.0]
        if extreme:
            _add_finding(
                findings,
                rule="R01",
                code="page-margins",
                severity="error",
                category="page-layout",
                location=loc,
                evidence=f"页边距过小（<1.0cm）：{', '.join(extreme)}",
                fix="调大过窄页边距，避免装订裁切正文内容。",
            )
        elif preset_cfg is not None:
            exp_m = preset_cfg["margins_cm"]
            diffs = [
                f"{k}={margins[k]:.2f}cm(标准 {exp_m[k]:.2f}cm)"
                for k in ("top", "bottom", "left", "right")
                if abs(margins[k] - float(exp_m[k])) > 0.25
            ]
            if diffs:
                _add_finding(
                    findings,
                    rule="R01",
                    code="page-margins",
                    severity="warn",
                    category="page-layout",
                    location=loc,
                    evidence=f"页边距偏离预设 {norm_preset}（±0.25cm）：{', '.join(diffs)}",
                    fix=f"按 {norm_preset} 规范调整上下左右页边距。",
                )
        else:
            out_range = [f"{k}={v:.2f}cm" for k, v in margins.items() if v < 1.5 or v > 4.0]
            if out_range:
                _add_finding(
                    findings,
                    rule="R01",
                    code="page-margins",
                    severity="warn",
                    category="page-layout",
                    location=loc,
                    evidence=f"页边距超出建议区间 [1.5, 4.0]cm：{', '.join(out_range)}",
                    fix="将页边距调整至 1.5–4.0cm 标准出版区间。",
                )

    # R02: 连续空段落检测（跳过含图片/公式/分页符的段落）
    empty_run_start = -1
    empty_run_len = 0

    def _flush_empty_run(end_idx: int) -> None:
        nonlocal empty_run_start, empty_run_len
        if empty_run_len >= 3:
            _add_finding(
                findings,
                rule="R02",
                code="empty-paragraphs",
                severity="warn",
                category="page-layout",
                location=f"第 {empty_run_start}–{end_idx} 段",
                evidence=f"检测到连续 {empty_run_len} 个空段落",
                fix="删除多余空行，改用段落前后间距或正式分页符控制版面。",
            )
        empty_run_start = -1
        empty_run_len = 0

    lines: list[dict[str, Any]] = []
    for p_idx, p in enumerate(doc.paragraphs, start=1):
        txt = p.text or ""
        p_el = p._p
        has_media_or_break = (
            p_el.find(f".//{{{_W_NS}}}drawing") is not None
            or p_el.find(f".//{{{_W_NS}}}pict") is not None
            or p_el.find(f".//{{{_M_NS}}}oMath") is not None
            or p_el.find(f".//{{{_W_NS}}}br") is not None
        )
        if not txt.strip() and not has_media_or_break:
            if empty_run_len == 0:
                empty_run_start = p_idx
            empty_run_len += 1
        else:
            _flush_empty_run(p_idx - 1)

        style_name = p.style.name if p.style is not None else ""
        if txt.strip():
            lines.append(
                {
                    "text": txt,
                    "location": f"第 {p_idx} 段",
                    "is_code": _is_code_style_name(style_name),
                }
            )
    _flush_empty_run(len(doc.paragraphs))

    # 同时纳入表格文本（封面元信息表、数据表）用于 R04/R05/R06/R10 扫描
    for t_idx, tbl in enumerate(doc.tables, start=1):
        for r_idx, row in enumerate(tbl.rows, start=1):
            row_cells = [c.text.strip() for c in row.cells if c.text and c.text.strip()]
            if row_cells:
                lines.append(
                    {
                        "text": " ".join(row_cells),
                        "location": f"表格 {t_idx} 第 {r_idx} 行",
                        "is_code": False,
                    }
                )

    # R03 + R09 + TOC 域检测
    has_toc_field = _audit_docx_xml_fonts_and_images(target, findings, images)

    # R04/R05/R06/R07/R08/R10/R11/R12
    text_stats = _run_text_rules(lines, findings, preset=norm_preset, has_toc_field=has_toc_field)

    # 公式美观与源码防泄漏检查（MATH_RAW_LATEX_LEAK）及原生 OMML 计数
    omml_equation_count = len(doc.element.body.findall(f".//{{{_M_NS}}}oMath"))
    text_stats["omml_equation_count"] = omml_equation_count
    for entry in lines:
        if entry.get("is_code"):
            continue
        raw_t = entry.get("text") or ""
        # 跳过合法 MathType Toggle TeX 标记 \[ ... \]
        scrubbed = _MATHTYPE_TOGGLE_TEX_RE.sub("", raw_t)
        m_leak = _RAW_LATEX_MATH_LEAK_RE.search(scrubbed)
        if m_leak:
            _add_finding(
                findings,
                rule="R05",
                code="MATH_RAW_LATEX_LEAK",
                severity="error",
                category="math",
                location=str(entry.get("location") or "正文"),
                evidence=f"检测到未渲染的裸露 LaTeX 公式源码：{m_leak.group(0)[:120]}",
                fix="请使用 Pandoc OMML 转换（--math-mode omml）、MathType Toggle TeX（\\[...\\]）或 LaTeX 编译渲染公式。",
            )

    # 中文出版微排版轻量抽检（仅普通正文段落；统一记为 info 以避免干扰既有单测 error/warn 断言）
    cjk_total = 0
    cjk_counts: Counter[str] = Counter()
    cjk_sample_loc = ""
    cjk_sample_snippet = ""
    in_refs_section = False
    for p_idx, p in enumerate(doc.paragraphs, start=1):
        txt = (p.text or "").strip()
        if not txt:
            continue
        if _REF_HEADING_RE.match(txt):
            in_refs_section = True
            continue
        if in_refs_section and _POST_REF_HEADING_RE.match(txt):
            in_refs_section = False
            continue
        if in_refs_section or _REF_ITEM_RE.match(txt) or _TOC_LINE_RE.search(txt):
            continue
        style_name = (p.style.name or "") if p.style is not None else ""
        if _is_code_style_name(style_name):
            continue
        if re.match(r"^(?:Heading|标题)\s*\d", style_name, re.IGNORECASE):
            continue
        if p._p.find(f".//{{{_M_NS}}}oMath") is not None:
            continue
        import _cjk_typography
        res_cjk = _cjk_typography.audit_cjk_typography(txt)
        if res_cjk["issue_count"] > 0:
            cjk_total += int(res_cjk["issue_count"])
            for k, v in res_cjk["counts"].items():
                if v:
                    cjk_counts[k] += int(v)
            if not cjk_sample_loc:
                cjk_sample_loc = f"第 {p_idx} 段"
                cjk_sample_snippet = str(res_cjk["issues"][0].get("snippet") or "")[:80]
    if cjk_total > 0:
        detail_parts = [f"{k}={v}" for k, v in sorted(cjk_counts.items()) if v > 0]
        _add_finding(
            findings,
            rule="R04",
            code="CJK_TYPOGRAPHY_ISSUES",
            severity="info",
            category="typography",
            location=cjk_sample_loc or "正文",
            evidence=(
                f"正文共检测到 {cjk_total} 处中文微排版可优化项（{', '.join(detail_parts)}）"
                + (f"，示例：「{cjk_sample_snippet}」" if cjk_sample_snippet else "")
            ),
            fix="运行 thesis_fixer.py --fix-cjk 一键安全修复中西文间距、混用标点、全角字母数字与重复标点。",
        )

    applicable_rules = ("R01", "R02", "R03", "R04", "R05", "R06", "R07", "R08", "R09", "R10", "R11", "R12")
    return _finalize_report(
        target_path=target,
        file_type="docx",
        sarif_out=sarif_out,
        preset=norm_preset,
        pages_or_sections=len(doc.sections),
        paragraphs_or_lines=len(lines),
        text_stats=text_stats,
        images=images,
        findings=findings,
        applicable_rules=applicable_rules,
    )


def audit_pdf(pdf_path: Path, *, preset: str | None = None, sarif_out: Path | str | None = None) -> dict[str, Any]:
    """对 .pdf 学位论文或学术稿件执行全套出版级形式审查（含纯空白页与真实嵌入式 DPI）。"""
    target = Path(pdf_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"PDF 文件不存在：{target}")

    norm_preset = _normalize_preset(preset)
    findings: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    lines: list[dict[str, Any]] = []

    with _import_pymupdf().open(str(target)) as doc:
        page_count = len(doc)
        page_sizes: list[tuple[float, float]] = []

        for page in doc:
            w_mm = page.rect.width * 25.4 / 72.0
            h_mm = page.rect.height * 25.4 / 72.0
            page_sizes.append((w_mm, h_mm))

        # R01: PDF 页面尺寸一致性核查（豁免同规格横向宽表页）
        if page_sizes:
            size_buckets = Counter((round(w), round(h)) for w, h in page_sizes)
            dom_w, dom_h = size_buckets.most_common(1)[0][0]
            for p_idx, (w_mm, h_mm) in enumerate(page_sizes, start=1):
                same_orient = abs(w_mm - dom_w) <= 3.0 and abs(h_mm - dom_h) <= 3.0
                rotated_landscape = abs(w_mm - dom_h) <= 3.0 and abs(h_mm - dom_w) <= 3.0
                if not same_orient and not rotated_landscape:
                    _add_finding(
                        findings,
                        rule="R01",
                        code="page-geometry",
                        severity="warn",
                        category="page-layout",
                        location=f"第 {p_idx} 页",
                        evidence=f"页面物理尺寸 {w_mm:.1f}×{h_mm:.1f}mm 与主尺寸 {dom_w}×{dom_h}mm 不一致",
                        fix="统一全稿页面物理尺寸，避免混用 A4 与 Letter 或异常裁切尺寸。",
                    )
            if norm_preset:
                import thesis_presets
            if norm_preset and thesis_presets.is_thesis_template(norm_preset):
                short_d, long_d = sorted((float(dom_w), float(dom_h)))
                if abs(short_d - A4_W_MM) > 3.0 or abs(long_d - A4_H_MM) > 3.0:
                    _add_finding(
                        findings,
                        rule="R01",
                        code="page-geometry",
                        severity="warn",
                        category="page-layout",
                        location="全文页面",
                        evidence=f"主页面尺寸 {dom_w}×{dom_h}mm 偏离学位论文标准 A4 (210×297mm)",
                        fix="将文档页面规格统一设置为标准 A4。",
                    )

        # 逐页执行 R02 空白页/低内容页 + R09 插图 DPI + 文本抽取
        for p_idx, page in enumerate(doc, start=1):
            loc = f"第 {p_idx} 页"
            raw_text = page.get_text("text") or ""
            page_lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
            img_infos = page.get_image_info(xrefs=True)
            drawings = page.get_drawings()

            # R02: 纯空白页与极低内容页
            if not page_lines and not img_infos and not drawings:
                _add_finding(
                    findings,
                    rule="R02",
                    code="blank-page",
                    severity="error",
                    category="page-layout",
                    location=loc,
                    evidence="检测到无文字、无插图且无矢量图形的纯空白页",
                    fix="排查多余的 \\clearpage / 分页符或空白节，移除多余空白页。",
                )
            else:
                # 剔除页眉/页脚区域（页面顶部 10% 与底部 10%）后计算正文区字数
                page_h = max(1.0, float(page.rect.height))
                body_chunks: list[str] = []
                for blk in page.get_text("blocks"):
                    if len(blk) >= 5 and isinstance(blk[4], str):
                        y0, y1, btxt = float(blk[1]), float(blk[3]), blk[4].strip()
                        if not btxt:
                            continue
                        if y1 < page_h * 0.10 or y0 > page_h * 0.90:
                            continue
                        body_chunks.append(btxt)
                body_joined = re.sub(r"\s+", "", "".join(body_chunks))
                full_joined = " ".join(page_lines)
                is_exempt = (
                    p_idx == 1
                    or any(
                        kw in full_joined
                        for kw in ("目录", "目 录", "Contents", "致谢", "致 谢", "独创性声明", "学位论文", "Abstract")
                    )
                )
                if len(body_joined) < 12 and not img_infos and len(drawings) < 3 and not is_exempt:
                    _add_finding(
                        findings,
                        rule="R02",
                        code="blank-page",
                        severity="warn",
                        category="page-layout",
                        location=loc,
                        evidence=f"正文区文字极少（仅 {len(body_joined)} 字且无插图）",
                        fix="检查是否存在异常分页孤行或半空尾页，调整段落分页控制。",
                    )

            # R09: 嵌入式插图有效印刷 DPI 精确核查
            for info_idx, info in enumerate(img_infos, start=1):
                px_w = int(info.get("width") or 0)
                px_h = int(info.get("height") or 0)
                bbox = info.get("bbox")
                if px_w <= 0 or px_h <= 0 or not bbox or len(bbox) < 4:
                    continue
                x0, y0, x1, y1 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
                w_pt = abs(x1 - x0)
                h_pt = abs(y1 - y0)
                if w_pt <= 0 or h_pt <= 0:
                    continue
                w_in = w_pt / 72.0
                h_in = h_pt / 72.0
                w_mm = w_in * 25.4
                h_mm = h_in * 25.4
                if w_mm < MIN_IMAGE_MM or h_mm < MIN_IMAGE_MM:
                    continue

                eff_dpi = min(px_w / w_in, px_h / h_in)
                status = "error" if eff_dpi < 150.0 else ("warn" if eff_dpi < 250.0 else "pass")
                xref = info.get("xref")
                img_name = f"p{p_idx}_xref{xref}" if xref else f"p{p_idx}_img{info_idx}"
                images.append(
                    {
                        "name": img_name,
                        "location": loc,
                        "src_px": [px_w, px_h],
                        "placed_mm": [round(w_mm, 1), round(h_mm, 1)],
                        "effective_dpi": round(eff_dpi, 1),
                        "status": status,
                    }
                )
                if status in ("error", "warn"):
                    _add_finding(
                        findings,
                        rule="R09",
                        code="low-dpi-image",
                        severity=status,
                        category="image-quality",
                        location=loc,
                        evidence=(
                            f"插图 {img_name} 原始 {px_w}×{px_h}px，版面尺寸 {w_mm:.1f}×{h_mm:.1f}mm，"
                            f"有效印刷分辨率仅 {eff_dpi:.1f} DPI"
                        ),
                        fix="请替换为 ≥300 DPI 高清插图或矢量 PDF/SVG 图形，避免印刷模糊。",
                    )

            for ln in page_lines:
                lines.append({"text": ln, "location": loc, "is_code": False})

    text_stats = _run_text_rules(lines, findings, preset=norm_preset, has_toc_field=False)
    applicable_rules = ("R01", "R02", "R04", "R05", "R06", "R07", "R08", "R09", "R10", "R11", "R12")
    return _finalize_report(
        target_path=target,
        file_type="pdf",
        sarif_out=sarif_out,
        preset=norm_preset,
        pages_or_sections=page_count,
        paragraphs_or_lines=len(lines),
        text_stats=text_stats,
        images=images,
        findings=findings,
        applicable_rules=applicable_rules,
    )


def audit_paper(target_path: Path, *, preset: str | None = None, sarif_out: Path | str | None = None) -> dict[str, Any]:
    """按文件后缀自动分发 `.docx` 或 `.pdf` 形式审查。"""
    p = Path(target_path)
    ext = p.suffix.lower()
    if ext == ".docx":
        return audit_docx(p, preset=preset, sarif_out=sarif_out)
    if ext == ".pdf":
        return audit_pdf(p, preset=preset, sarif_out=sarif_out)
    raise ValueError(f"不支持的文件格式：{ext}（仅支持 .docx 与 .pdf）")


# ---------------------------------------------------------------------------
# 零 CDN 双模式离线审查报告 HTML（严格对齐 review_board.py 审美与 WCAG 规范）
# ---------------------------------------------------------------------------

def _ensure_contrast_all(
    fg_hex: str,
    bg_hexes: tuple[str, ...],
    *,
    dark_bg: bool,
    min_ratio: float = 4.85,
) -> str:
    """沿 OKLCH 亮度轴微调前景色，确保对所有目标背景均满足 WCAG 对比度且零 Tailwind 原值。"""
    from palette import _parse_hex, contrast_ratio, hex_to_oklch, nudge_away_from_tailwind, oklch_to_hex
    bgs = [_parse_hex(b) for b in bg_hexes]
    cand = nudge_away_from_tailwind(fg_hex)
    if min(contrast_ratio(_parse_hex(cand), bg) for bg in bgs) >= min_ratio:
        return cand
    L, C, h = hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(34):
        L = max(0.04, min(0.97, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if min(contrast_ratio(_parse_hex(trial), bg) for bg in bgs) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def _ensure_contrast(fg_hex: str, bg_hex: str, *, dark_bg: bool, min_ratio: float = 4.85) -> str:
    return _ensure_contrast_all(fg_hex, (bg_hex,), dark_bg=dark_bg, min_ratio=min_ratio)


def _build_mode_vars(mode_pal: dict[str, Any], *, is_dark: bool) -> dict[str, str]:
    from palette import nudge_away_from_tailwind, oklch_to_hex
    surf1 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_1"])
    surf2 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_2"])
    surf3 = nudge_away_from_tailwind(mode_pal["surfaces"]["surface_3"])
    sem = mode_pal["semantic"]
    all_surfs = (surf1, surf2, surf3)

    fg = _ensure_contrast_all(sem["text_primary"], all_surfs, dark_bg=is_dark, min_ratio=7.0)
    fg_sec = _ensure_contrast_all(sem["text_secondary"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    fg_muted = _ensure_contrast_all(sem["text_muted"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_fg = _ensure_contrast_all(sem["accent_fg"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_btn_bg = nudge_away_from_tailwind(
        mode_pal["accent_scale"]["700"] if not is_dark else mode_pal["accent_scale"]["400"]
    )
    accent_btn_fg = _ensure_contrast(
        "#FAF8F5" if not is_dark else "#141210",
        accent_btn_bg,
        dark_bg=not is_dark,
        min_ratio=4.85,
    )
    border_subtle = nudge_away_from_tailwind(sem["border_subtle"])
    border_strong = nudge_away_from_tailwind(sem["border_strong"])
    focus_ring = _ensure_contrast(sem["focus_ring"], surf1, dark_bg=is_dark, min_ratio=3.5)

    pass_bg = nudge_away_from_tailwind(oklch_to_hex(0.24 if is_dark else 0.94, 0.035, 152.0))
    pass_fg = _ensure_contrast(sem["success"], pass_bg, dark_bg=is_dark, min_ratio=4.85)
    warn_bg = nudge_away_from_tailwind(oklch_to_hex(0.26 if is_dark else 0.94, 0.045, 76.0))
    warn_fg = _ensure_contrast(sem["warning"], warn_bg, dark_bg=is_dark, min_ratio=4.85)
    fail_bg = nudge_away_from_tailwind(oklch_to_hex(0.25 if is_dark else 0.94, 0.045, 25.0))
    fail_fg = _ensure_contrast(sem["error"], fail_bg, dark_bg=is_dark, min_ratio=4.85)
    info_bg = nudge_away_from_tailwind(oklch_to_hex(0.25 if is_dark else 0.94, 0.030, 232.0))
    info_fg = _ensure_contrast(sem["accent_fg"], info_bg, dark_bg=is_dark, min_ratio=4.85)

    return {
        "--bg": surf1,
        "--surface": surf2,
        "--surface-alt": surf3,
        "--fg": fg,
        "--fg-sec": fg_sec,
        "--fg-muted": fg_muted,
        "--accent": accent_fg,
        "--accent-btn-bg": accent_btn_bg,
        "--accent-btn-fg": accent_btn_fg,
        "--border": border_subtle,
        "--border-strong": border_strong,
        "--focus-ring": focus_ring,
        "--pass-bg": pass_bg,
        "--pass-fg": pass_fg,
        "--warn-bg": warn_bg,
        "--warn-fg": warn_fg,
        "--fail-bg": fail_bg,
        "--fail-fg": fail_fg,
        "--info-bg": info_bg,
        "--info-fg": info_fg,
        "--shadow": mode_pal["shadow_soft"],
    }


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def render_audit_html(
    report: dict[str, Any],
    out_html: Path,
    *,
    palette_name: str = "warm-editorial",
    title: str | None = None,
) -> dict[str, Any]:
    """生成零外部 CDN、深浅双模式 WCAG ≥4.85:1 对照校色的离线学术形式审查报告 HTML。"""
    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    from palette import build_poster_palette, build_semantic_tokens, resolve_theme
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = _build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = _build_mode_vars(tokens["dark"], is_dark=True)

    target_name = Path(str(report.get("target") or "paper")).name
    page_title = title or f"学位论文形式审查报告 · {target_name}"
    esc_title = html.escape(page_title, quote=True)
    esc_target = html.escape(str(report.get("target") or ""), quote=True)
    esc_preset = html.escape(str(report.get("preset") or "通用学术标准"), quote=True)
    esc_ftype = html.escape(str(report.get("file_type") or "").upper(), quote=True)
    esc_palette = html.escape(palette_name, quote=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    score = int(report.get("score", 0))
    grade = str(report.get("grade", "D"))
    err_cnt = int(report.get("error_count", 0))
    warn_cnt = int(report.get("warning_count", 0))
    stats = report.get("stats") or {}
    min_dpi = stats.get("min_image_dpi")
    min_dpi_label = f"{min_dpi:.1f} DPI" if isinstance(min_dpi, (int, float)) else "无插图"
    refs_found = int(stats.get("references_found", 0))
    findings: list[dict[str, Any]] = list(report.get("findings") or [])
    images: list[dict[str, Any]] = list(report.get("images") or [])
    passed_checks: list[str] = list(report.get("passed_checks") or [])

    score_cls = "status-pass" if err_cnt == 0 and warn_cnt == 0 else ("status-fail" if err_cnt > 0 else "status-warn")
    status_word = "通过 PASS" if err_cnt == 0 else "未通过 FAIL"

    # 渲染问题卡片
    finding_cards: list[str] = []
    for f in findings:
        sev = str(f.get("severity") or "info").lower()
        sev_cls = "fail" if sev == "error" else ("warn" if sev == "warn" else "info")
        sev_lbl = "阻断 ERROR" if sev == "error" else ("预警 WARN" if sev == "warn" else "提示 INFO")
        esc_rule = html.escape(str(f.get("rule") or ""), quote=True)
        esc_code = html.escape(str(f.get("code") or ""), quote=True)
        esc_loc = html.escape(str(f.get("location") or ""), quote=True)
        esc_ev = html.escape(str(f.get("evidence") or ""), quote=True)
        esc_fix = html.escape(str(f.get("fix") or ""), quote=True)
        finding_cards.append(
            f'<article class="finding-card" data-severity="{html.escape(sev, quote=True)}">'
            f'<div class="finding-head">'
            f'<span class="status-badge status-{sev_cls}">{sev_lbl}</span>'
            f'<span class="rule-pill">{esc_rule} · {esc_code}</span>'
            f'<span class="loc-text">{esc_loc}</span>'
            f"</div>"
            f'<p class="finding-evidence">{esc_ev}</p>'
            f'<p class="finding-fix"><strong>修复建议：</strong>{esc_fix}</p>'
            f"</article>"
        )
    if not finding_cards:
        finding_cards.append(
            '<div class="empty-box"><p>未发现形式规范缺陷，全部已启用审查规则均已通过。</p></div>'
        )

    # 渲染插图 DPI 明细表
    img_rows: list[str] = []
    for img in images:
        st = str(img.get("status") or "pass").lower()
        st_cls = "fail" if st == "error" else ("warn" if st == "warn" else "pass")
        st_lbl = "低清 ERROR" if st == "error" else ("偏低 WARN" if st == "warn" else "达标 PASS")
        src_px = img.get("src_px") or [0, 0]
        placed_mm = img.get("placed_mm") or [0.0, 0.0]
        dpi_val = float(img.get("effective_dpi") or 0.0)
        img_rows.append(
            "<tr>"
            f'<td data-label="插图">{html.escape(str(img.get("name") or ""), quote=True)}</td>'
            f'<td data-label="位置">{html.escape(str(img.get("location") or ""), quote=True)}</td>'
            f'<td data-label="原始像素">{int(src_px[0])}×{int(src_px[1])} px</td>'
            f'<td data-label="版面尺寸">{float(placed_mm[0]):.1f}×{float(placed_mm[1]):.1f} mm</td>'
            f'<td data-label="有效 DPI">{dpi_val:.1f} DPI</td>'
            f'<td data-label="判定"><span class="status-badge status-{st_cls}">{st_lbl}</span></td>'
            "</tr>"
        )
    if img_rows:
        images_table_html = (
            '<div class="table-wrap">'
            '<table class="dpi-table">'
            "<thead><tr>"
            "<th>插图</th><th>位置</th><th>原始像素</th><th>版面尺寸</th><th>有效 DPI</th><th>判定</th>"
            "</tr></thead>"
            f"<tbody>{''.join(img_rows)}</tbody>"
            "</table></div>"
        )
    else:
        images_table_html = '<div class="empty-box"><p>文档未检测到大于 12mm 的嵌入式位图插图。</p></div>'

    passed_pills = "".join(
        f'<span class="pass-pill">{html.escape(lbl, quote=True)}</span>' for lbl in passed_checks
    )

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1160px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 28px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 260px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  color: var(--accent);
  overflow-wrap: anywhere;
}}
h1 {{
  margin: 0;
  font-size: clamp(1.35rem, 3vw, 1.9rem);
  line-height: 1.25;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 8px 0 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.top-actions {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.score-badge {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  padding: 10px 16px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  font-weight: 700;
  font-size: 1rem;
}}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 16px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.btn:hover {{
  background-color: var(--surface-alt);
}}
.btn[aria-pressed="true"] {{
  background-color: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.btn:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
  gap: 14px;
  margin-top: 20px;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  min-width: 0;
}}
.kpi-label {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.kpi-value {{
  margin: 6px 0 0;
  font-size: 1.45rem;
  font-weight: 700;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}}
.section {{
  margin-top: 28px;
}}
.sec-head {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  margin-bottom: 14px;
}}
h2 {{
  margin: 0;
  font-size: 1.2rem;
  color: var(--fg);
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.finding-list {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 12px;
}}
.finding-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px 16px;
  min-width: 0;
}}
.finding-card[hidden] {{
  display: none;
}}
.finding-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}}
.status-badge {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 700;
  line-height: 1.35;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-info {{
  background-color: var(--info-bg);
  color: var(--info-fg);
}}
.rule-pill {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 6px;
  background-color: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  overflow-wrap: anywhere;
}}
.loc-text {{
  font-size: 0.875rem;
  color: var(--fg-muted);
  overflow-wrap: anywhere;
}}
.finding-evidence {{
  margin: 6px 0;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.finding-fix {{
  margin: 4px 0 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.empty-box {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 16px;
  color: var(--fg-sec);
}}
.empty-box p {{
  margin: 0;
}}
.table-wrap {{
  width: 100%;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  overflow: hidden;
}}
.dpi-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.dpi-table th,
.dpi-table td {{
  padding: 11px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}}
.dpi-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
}}
.dpi-table tbody tr:last-child td {{
  border-bottom: none;
}}
.pass-wrap {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.pass-pill {{
  display: inline-block;
  padding: 5px 12px;
  border-radius: 999px;
  background-color: var(--pass-bg);
  color: var(--pass-fg);
  font-size: 0.875rem;
  font-weight: 600;
  overflow-wrap: anywhere;
}}
@media (max-width: 640px) {{
  .kpi-grid {{
    grid-template-columns: 1fr;
  }}
  .dpi-table thead {{
    display: none;
  }}
  .dpi-table,
  .dpi-table tbody,
  .dpi-table tr,
  .dpi-table td {{
    display: block;
    width: 100%;
  }}
  .dpi-table tr {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--border-strong);
  }}
  .dpi-table tr:last-child {{
    border-bottom: none;
  }}
  .dpi-table td {{
    border-bottom: none;
    padding: 4px 0;
  }}
  .dpi-table td::before {{
    content: attr(data-label) "：";
    font-weight: 700;
    color: var(--fg-sec);
    margin-right: 6px;
  }}
}}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN · 学术形式审查 · {esc_ftype} · 预设 {esc_preset}</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">文件：{esc_target} · 色板：{esc_palette} · 生成时间：{generated_at}</p>
    </div>
    <div class="top-actions">
      <span class="score-badge {score_cls}">健康分 {score} / 100 · {grade} 级 · {status_word}</span>
      <button type="button" id="btn-theme" class="btn" aria-pressed="false">切换为深色</button>
    </div>
  </header>

  <section class="kpi-grid" aria-label="核心审查指标">
    <div class="kpi-card">
      <p class="kpi-label">阻断错误 (Error)</p>
      <p class="kpi-value">{err_cnt}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">规范预警 (Warn)</p>
      <p class="kpi-value">{warn_cnt}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">插图最低有效 DPI</p>
      <p class="kpi-value">{html.escape(min_dpi_label, quote=True)}</p>
    </div>
    <div class="kpi-card">
      <p class="kpi-label">参考文献条目</p>
      <p class="kpi-value">{refs_found}</p>
    </div>
  </section>

  <section class="section" aria-labelledby="sec-findings">
    <div class="sec-head">
      <h2 id="sec-findings">详细审查问题 ({len(findings)})</h2>
      <div class="filter-bar" role="group" aria-label="按严重级别筛选">
        <button type="button" class="btn filter-btn" data-filter="all" aria-pressed="true">全部 ({len(findings)})</button>
        <button type="button" class="btn filter-btn" data-filter="error" aria-pressed="false">阻断 Error ({err_cnt})</button>
        <button type="button" class="btn filter-btn" data-filter="warn" aria-pressed="false">预警 Warn ({warn_cnt})</button>
      </div>
    </div>
    <div class="finding-list" id="finding-list">
      {"".join(finding_cards)}
    </div>
  </section>

  <section class="section" aria-labelledby="sec-images">
    <div class="sec-head">
      <h2 id="sec-images">嵌入式插图有效印刷 DPI 明细 ({len(images)})</h2>
    </div>
    {images_table_html}
  </section>

  <section class="section" aria-labelledby="sec-passed">
    <div class="sec-head">
      <h2 id="sec-passed">已通过规范核查 ({len(passed_checks)})</h2>
    </div>
    <div class="pass-wrap">
      {passed_pills if passed_pills else '<span class="loc-text">暂无完全零告警的规则项</span>'}
    </div>
  </section>
</main>
<script>
(() => {{
  const rootEl = document.documentElement;
  const themeBtn = document.getElementById('btn-theme');
  const filterBtns = Array.from(document.querySelectorAll('.filter-btn'));
  const cards = Array.from(document.querySelectorAll('.finding-card'));

  const effectiveTheme = () => {{
    const explicit = rootEl.getAttribute('data-theme');
    if (explicit === 'dark' || explicit === 'light') return explicit;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }};

  const applyTheme = (mode) => {{
    const resolved = mode === 'dark' ? 'dark' : 'light';
    rootEl.setAttribute('data-theme', resolved);
    if (themeBtn) {{
      themeBtn.setAttribute('aria-pressed', String(resolved === 'dark'));
      themeBtn.textContent = resolved === 'dark' ? '切换为浅色' : '切换为深色';
    }}
  }};

  applyTheme(effectiveTheme());

  if (themeBtn) {{
    themeBtn.addEventListener('click', () => {{
      const next = effectiveTheme() === 'dark' ? 'light' : 'dark';
      applyTheme(next);
    }});
  }}

  filterBtns.forEach((btn) => {{
    btn.addEventListener('click', () => {{
      const target = btn.dataset.filter || 'all';
      filterBtns.forEach((b) => b.setAttribute('aria-pressed', String(b === btn)));
      cards.forEach((card) => {{
        const sev = card.dataset.severity || 'info';
        card.hidden = target !== 'all' && sev !== target;
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out_path),
        "title": page_title,
        "palette": palette_name,
        "score": score,
        "grade": grade,
    }


def _format_cli_summary(report: dict[str, Any], *, html_out: Path | None = None) -> str:
    st = report["stats"]
    dpi_str = f"{st['min_image_dpi']:.1f} DPI" if st["min_image_dpi"] is not None else "无插图"
    lines = [
        f"[thesis_audit] {report['target']}",
        f"  类型: {report['file_type'].upper()} | 预设: {report['preset'] or '通用'} | 健康分: {report['score']}/100 ({report['grade']} 级) | 结论: {'PASS' if report['ok'] else 'FAIL'}",
        f"  错误: {report['error_count']} | 预警: {report['warning_count']} | 图/表/文献: {st['figures_found']}/{st['tables_found']}/{st['references_found']} | 最低插图 DPI: {dpi_str}",
    ]
    for f in report["findings"]:
        lines.append(f"  - [{f['severity'].upper()}] {f['rule']} ({f['code']}) @ {f['location']}: {f['evidence']}")
    if html_out is not None:
        lines.append(f"  离线审查报告: {html_out.resolve()}")
    return "\n".join(lines)


_BLIND_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_BLIND_REPO_RE = re.compile(
    r"(?:https?://)?(?:www\.)?(?:github\.com|gitee\.com|orcid\.org|scholar\.google\.com)/[^\s,;)\]}>\"']+",
    re.IGNORECASE,
)
_BLIND_GRANT_RE = re.compile(
    r"(?:\bNSFC\b|\bGrant\s*(?:No\.?|#)\s*[A-Za-z0-9\-]+|\bNIH\s+[A-Z0-9\-]+|国家自然科学基金|国家社会科学基金|基金项目\s*[:：]?|项目编号\s*[:：]?\s*[A-Za-z0-9\-]+)",
    re.IGNORECASE,
)
_BLIND_ACK_RE = re.compile(
    r"(?:^\s*(?:\d+(?:\.\d+)*\s*)?(?:acknowledgements?|acknowledgments?)\b|^\s*(?:致\s*谢|鸣\s*谢)\s*$|\\section\*?\{(?:Acknowledgements?|Acknowledgments?|致\\quad\s*谢|致谢)\})",
    re.IGNORECASE,
)
_BLIND_BENIGN_META = frozenset({"", "anonymous", "anonymous authors", "[anonymized]", "anonymized", "none", "n/a"})
_TEX_IDENTITY_CMD_RE = re.compile(r"\\(author|affiliation|institute|thanks|email)\{([^{}]*)\}")


def _parse_terms_arg(raw_terms: list[str] | str | None) -> list[str]:
    if not raw_terms:
        return []
    items = [raw_terms] if isinstance(raw_terms, str) else list(raw_terms)
    out: list[str] = []
    for item in items:
        for part in re.split(r"[,，;；\n]+", str(item)):
            s = part.strip()
            if s and s not in out:
                out.append(s)
    return out


def _scan_text_for_blind_leaks(
    text: str,
    location: str,
    sensitive_terms: list[str],
) -> list[dict[str, Any]]:
    leaks: list[dict[str, Any]] = []
    if not text or not text.strip():
        return leaks

    for m in _BLIND_EMAIL_RE.finditer(text):
        leaks.append({
            "category": "content",
            "code": "BLIND_EMAIL",
            "severity": "error",
            "location": location,
            "evidence": f"检测到电子邮箱：{m.group(0)}",
            "match": m.group(0),
            "fix": "移除或替换为匿名占位符 [ANONYMIZED]。",
        })

    for m in _BLIND_REPO_RE.finditer(text):
        url_hit = m.group(0).rstrip(".,;:!?)】）")
        leaks.append({
            "category": "content",
            "code": "BLIND_REPO_OR_PROFILE",
            "severity": "error",
            "location": location,
            "evidence": f"检测到个人代码仓库/学术主页链接：{url_hit}",
            "match": url_hit,
            "fix": "改用匿名托管链接（如 Anonymous GitHub）或替换为 [ANONYMIZED]。",
        })

    for m in _BLIND_GRANT_RE.finditer(text):
        leaks.append({
            "category": "content",
            "code": "BLIND_FUNDING",
            "severity": "error",
            "location": location,
            "evidence": f"检测到基金资助线索：{m.group(0)}",
            "match": m.group(0),
            "fix": "双盲评审版本请隐去基金名称与项目编号，录用后再补充。",
        })

    if _BLIND_ACK_RE.search(text.strip()):
        cleaned_ack = text.strip()
        excerpt = (cleaned_ack[:77] + "...") if len(cleaned_ack) > 80 else cleaned_ack
        leaks.append({
            "category": "content",
            "code": "BLIND_ACKNOWLEDGEMENTS",
            "severity": "error",
            "location": location,
            "evidence": f"检测到致谢段落标识：{excerpt}",
            "match": excerpt,
            "fix": "双盲稿件须整段移除致谢（Acknowledgements / 致谢），待录用终稿恢复。",
        })

    low_text = text.lower()
    for term in sensitive_terms:
        if term.lower() in low_text:
            leaks.append({
                "category": "content",
                "code": "BLIND_SENSITIVE_TERM",
                "severity": "error",
                "location": location,
                "evidence": f"命中自定义敏感词「{term}」",
                "match": term,
                "fix": f"将稿件中的「{term}」替换为匿名表述或 [ANONYMIZED]。",
            })

    return leaks


def render_blind_audit_html(
    report: dict[str, Any],
    out_html: Path | str,
    *,
    palette_name: str = "warm-editorial",
) -> dict[str, Any]:
    """生成零外部 CDN、深浅双模式 WCAG 对照校色的双盲防泄密审计离线 HTML 报告。"""
    out_path = Path(out_html).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    from palette import build_poster_palette, build_semantic_tokens, resolve_theme
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = _build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = _build_mode_vars(tokens["dark"], is_dark=True)

    target_name = Path(str(report.get("target") or "manuscript")).name
    esc_title = html.escape(f"双盲投稿防泄密审计报告 · {target_name}", quote=True)
    esc_target = html.escape(str(report.get("target") or ""), quote=True)
    esc_ftype = html.escape(str(report.get("file_type") or "").upper(), quote=True)
    esc_note = html.escape(str(report.get("note") or ""), quote=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    risk_cnt = int(report.get("risk_count", 0))
    high_cnt = int(report.get("high_risk_count", 0))
    meta_cnt = len(report.get("metadata_leaks") or [])
    content_cnt = len(report.get("content_leaks") or [])
    status_cls = "status-pass" if report.get("ok") else "status-fail"
    status_word = "匿名合规 PASS" if report.get("ok") else "存在泄密风险 FAIL"

    cards: list[str] = []
    for f in report.get("findings") or []:
        sev = str(f.get("severity") or "warn").lower()
        sev_cls = "fail" if sev == "error" else "warn"
        sev_lbl = "高危 HIGH" if sev == "error" else "预警 WARN"
        cat_lbl = "文档元数据" if f.get("category") == "metadata" else "正文/批注"
        cards.append(
            '<article class="finding-card">'
            '<div class="finding-head">'
            f'<span class="status-badge status-{sev_cls}">{sev_lbl}</span>'
            f'<span class="rule-pill">{html.escape(cat_lbl, quote=True)} · {html.escape(str(f.get("code") or ""), quote=True)}</span>'
            f'<span class="loc-text">{html.escape(str(f.get("location") or ""), quote=True)}</span>'
            "</div>"
            f'<p class="finding-evidence">{html.escape(str(f.get("evidence") or ""), quote=True)}</p>'
            f'<p class="finding-fix"><strong>脱敏建议：</strong>{html.escape(str(f.get("fix") or ""), quote=True)}</p>'
            "</article>"
        )
    if not cards:
        cards.append('<div class="empty-box"><p>未在文本与文档属性元数据中检测到身份泄密线索。</p></div>')

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ background-color: var(--bg); color: var(--fg); font-family: var(--font-sans); font-size: 16px; line-height: 1.55; }}
body {{ margin: 0; background-color: var(--bg); color: var(--fg); overflow-x: clip; }}
.shell {{ width: 100%; max-width: 1080px; margin: 0 auto; padding: 24px clamp(14px, 3vw, 28px) 52px; }}
.topbar {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start; gap: 16px; padding-bottom: 18px; border-bottom: 1px solid var(--border); }}
.eyebrow {{ margin: 0 0 6px; font-size: 0.875rem; font-weight: 600; color: var(--accent); }}
h1 {{ margin: 0; font-size: clamp(1.35rem, 3vw, 1.85rem); line-height: 1.25; color: var(--fg); overflow-wrap: anywhere; }}
.subtitle {{ margin: 8px 0 0; font-size: 0.9375rem; color: var(--fg-sec); overflow-wrap: anywhere; }}
.kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin: 20px 0 24px; }}
.kpi-card {{ background-color: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; }}
.kpi-label {{ font-size: 0.8125rem; color: var(--fg-sec); margin: 0 0 4px; }}
.kpi-val {{ font-size: 1.5rem; font-weight: 700; color: var(--fg); margin: 0; }}
.status-badge {{ display: inline-flex; align-items: center; padding: 3px 10px; border-radius: 999px; font-size: 0.8125rem; font-weight: 600; }}
.status-pass {{ background-color: var(--ok-bg); color: var(--ok-fg); }}
.status-warn {{ background-color: var(--warn-bg); color: var(--warn-fg); }}
.status-fail {{ background-color: var(--err-bg); color: var(--err-fg); }}
.section-title {{ font-size: 1.125rem; font-weight: 700; margin: 24px 0 12px; color: var(--fg); }}
.finding-card {{ background-color: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px; margin-bottom: 12px; }}
.finding-head {{ display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }}
.rule-pill {{ font-size: 0.8125rem; font-weight: 600; color: var(--accent); background-color: var(--surface-alt); padding: 2px 8px; border-radius: 6px; }}
.loc-text {{ font-family: var(--font-mono); font-size: 0.8125rem; color: var(--fg-sec); }}
.finding-evidence {{ margin: 4px 0; color: var(--fg); overflow-wrap: anywhere; }}
.finding-fix {{ margin: 4px 0 0; font-size: 0.9rem; color: var(--fg-sec); }}
.empty-box {{ background-color: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 18px; color: var(--fg-sec); }}
.note-box {{ margin-top: 22px; background-color: var(--surface-alt); border-left: 3px solid var(--accent); padding: 12px 16px; border-radius: 6px; font-size: 0.9rem; color: var(--fg-sec); }}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div>
      <p class="eyebrow">YF-DESIGN DOUBLE-BLIND INTEGRITY AUDIT · {esc_ftype}</p>
      <h1>双盲投稿防泄密审计报告</h1>
      <p class="subtitle">{esc_target} · 生成于 {generated_at}</p>
    </div>
    <div><span class="status-badge {status_cls}">{status_word}</span></div>
  </header>
  <section class="kpi-grid" aria-label="审计摘要">
    <div class="kpi-card"><p class="kpi-label">总风险线索</p><p class="kpi-val">{risk_cnt}</p></div>
    <div class="kpi-card"><p class="kpi-label">高危身份泄密</p><p class="kpi-val">{high_cnt}</p></div>
    <div class="kpi-card"><p class="kpi-label">文档元数据泄密</p><p class="kpi-val">{meta_cnt}</p></div>
    <div class="kpi-card"><p class="kpi-label">正文/页眉/批注泄密</p><p class="kpi-val">{content_cnt}</p></div>
  </section>
  <section aria-label="检出明细">
    <h2 class="section-title">泄密风险检出明细</h2>
    {"".join(cards)}
  </section>
  <aside class="note-box"><strong>审计范围声明：</strong>{esc_note}</aside>
</main>
</body>
</html>
"""
    out_path.write_text(html_doc, encoding="utf-8")
    return {"ok": True, "output": str(out_path)}


def audit_double_blind(
    paper_path: Path | str,
    *,
    sensitive_terms: list[str] | None = None,
    report_html: Path | str | None = None,
    sarif_out: Path | str | None = None,
    palette_name: str = "warm-editorial",
) -> dict[str, Any]:
    """双盲投稿防泄密审计（支持 .docx / .pdf / .tex 文档属性元数据与正文/页眉页脚/批注扫描）。"""
    path = Path(paper_path)
    if not path.is_file():
        raise FileNotFoundError(f"待审计文件不存在：{path}")
    ext = path.suffix.lower().lstrip(".")
    if ext not in ("docx", "pdf", "tex"):
        raise ValueError(f"audit_double_blind 仅支持 .docx / .pdf / .tex，收到：.{ext}")

    terms = _parse_terms_arg(sensitive_terms)
    metadata_leaks: list[dict[str, Any]] = []
    content_leaks: list[dict[str, Any]] = []

    if ext == "docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(str(path))
        cp = doc.core_properties
        for prop_name, sev in (
            ("author", "error"),
            ("last_modified_by", "error"),
            ("comments", "warn"),
            ("keywords", "warn"),
            ("subject", "warn"),
        ):
            val = str(getattr(cp, prop_name, "") or "").strip()
            if val and val.lower() not in _BLIND_BENIGN_META:
                metadata_leaks.append({
                    "category": "metadata",
                    "code": f"META_{prop_name.upper()}",
                    "severity": sev,
                    "location": f"DOCX core_properties.{prop_name}",
                    "evidence": f"文档属性 {prop_name} 含非匿名信息：{val}",
                    "field": prop_name,
                    "value": val,
                    "fix": "使用 anonymize 子命令清空 DOCX 文档属性元数据。",
                })

        for p_idx, para in enumerate(doc.paragraphs, start=1):
            content_leaks.extend(_scan_text_for_blind_leaks(para.text, f"Paragraph {p_idx}", terms))

        for t_idx, tbl in enumerate(doc.tables, start=1):
            for r_idx, row in enumerate(tbl.rows, start=1):
                for c_idx, cell in enumerate(row.cells, start=1):
                    content_leaks.extend(
                        _scan_text_for_blind_leaks(cell.text, f"Table {t_idx} R{r_idx}C{c_idx}", terms)
                    )

        for s_idx, sec in enumerate(doc.sections, start=1):
            for label, hf in (("Header", sec.header), ("Footer", sec.footer)):
                if hf is None:
                    continue
                for p_idx, para in enumerate(hf.paragraphs, start=1):
                    content_leaks.extend(
                        _scan_text_for_blind_leaks(para.text, f"Section {s_idx} {label} P{p_idx}", terms)
                    )

        # 扫描 word/comments.xml 批注作者与文本
        try:
            import xml.etree.ElementTree as ET
            import zipfile
            with zipfile.ZipFile(path, "r") as zf:
                if "word/comments.xml" in zf.namelist():
                    root = ET.fromstring(zf.read("word/comments.xml"))
                    w_ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                    for c_i, c_el in enumerate(root.findall(f".//{w_ns}comment"), start=1):
                        c_author = str(c_el.attrib.get(f"{w_ns}author") or "").strip()
                        if c_author and c_author.lower() not in _BLIND_BENIGN_META:
                            metadata_leaks.append({
                                "category": "metadata",
                                "code": "META_COMMENT_AUTHOR",
                                "severity": "error",
                                "location": f"DOCX Comment {c_i}",
                                "evidence": f"批注作者属性暴露身份：{c_author}",
                                "field": "comment_author",
                                "value": c_author,
                                "fix": "移除审阅批注或清空批注作者信息。",
                            })
                        c_text = "".join(c_el.itertext())
                        content_leaks.extend(_scan_text_for_blind_leaks(c_text, f"Comment {c_i}", terms))
        except Exception:
            pass

    elif ext == "pdf":
        with _import_pymupdf().open(str(path)) as pdf_doc:
            meta = pdf_doc.metadata or {}
            for field, sev in (
                ("author", "error"),
                ("creator", "warn"),
                ("producer", "warn"),
                ("keywords", "warn"),
                ("subject", "warn"),
            ):
                val = str(meta.get(field) or "").strip()
                if val and val.lower() not in _BLIND_BENIGN_META:
                    metadata_leaks.append({
                        "category": "metadata",
                        "code": f"META_{field.upper()}",
                        "severity": sev,
                        "location": f"PDF metadata.{field}",
                        "evidence": f"PDF 元数据 {field} 含非空信息：{val}",
                        "field": field,
                        "value": val,
                        "fix": "使用 anonymize 子命令清空 PDF 文档属性元数据。",
                    })
            for p_idx in range(pdf_doc.page_count):
                txt = pdf_doc[p_idx].get_text("text") or ""
                for line in txt.splitlines():
                    content_leaks.extend(_scan_text_for_blind_leaks(line, f"Page {p_idx + 1}", terms))

    else:  # tex
        raw_lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for l_idx, raw_line in enumerate(raw_lines, start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("%"):
                continue
            code_part = re.sub(r"(?<!\\)%.*$", "", raw_line)
            for m in _TEX_IDENTITY_CMD_RE.finditer(code_part):
                cmd, val = m.group(1), m.group(2).strip()
                if val and val.lower() not in _BLIND_BENIGN_META and "anonymous" not in val.lower():
                    metadata_leaks.append({
                        "category": "metadata",
                        "code": f"TEX_{cmd.upper()}",
                        "severity": "error",
                        "location": f"Line {l_idx}",
                        "evidence": f"LaTeX \\{cmd}{{...}} 暴露作者/机构线索：{val[:80]}",
                        "field": cmd,
                        "value": val,
                        "fix": f"将 \\{cmd}{{...}} 改为 Anonymous Authors 或注释移除。",
                    })
            content_leaks.extend(_scan_text_for_blind_leaks(code_part, f"Line {l_idx}", terms))

    findings = metadata_leaks + content_leaks
    high_risk_count = sum(1 for f in findings if f.get("severity") == "error")
    warning_count = sum(1 for f in findings if f.get("severity") != "error")
    result: dict[str, Any] = {
        "ok": high_risk_count == 0,
        "target": str(path.resolve()),
        "file_type": ext,
        "risk_count": len(findings),
        "high_risk_count": high_risk_count,
        "warning_count": warning_count,
        "metadata_leaks": metadata_leaks,
        "content_leaks": content_leaks,
        "findings": findings,
        "note": "本审计仅覆盖文档正文文本、页眉页脚、批注与文件属性元数据；内嵌截图、图表水印及扫描图片中的身份信息须人工复核。",
        "sarif_out": None,
    }
    if sarif_out is not None:
        import _diagnostics
        norm_findings = [
            _diagnostics.normalize_finding(
                item,
                source="yf-design.thesis_audit.blind_audit",
                default_file=str(path.resolve()),
            )
            for item in findings
        ]
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            norm_findings,
            tool_name="yf-design-thesis-blind-audit",
        )
        result["sarif_out"] = str(saved_sarif)
    if report_html is not None:
        html_res = render_blind_audit_html(result, report_html, palette_name=palette_name)
        result["report_html"] = html_res["output"]
    return result


def _redact_text(text: str, sensitive_terms: list[str], placeholder: str) -> tuple[str, int]:
    """对单段文本执行邮箱、代码仓库、基金号与敏感词的无损占位替换，返回 (新文本, 替换次数)。"""
    count = 0
    out = text
    for pat in (_BLIND_EMAIL_RE, _BLIND_REPO_RE, _BLIND_GRANT_RE):
        out, n = pat.subn(placeholder, out)
        count += n
    for term in sensitive_terms:
        if not term:
            continue
        pat_t = re.compile(re.escape(term), re.IGNORECASE)
        out, n = pat_t.subn(placeholder, out)
        count += n
    return out, count


def _redact_docx_paragraph(para, sensitive_terms: list[str], placeholder: str) -> int:
    """尽量在 run 级别完成替换以保留格式；若匹配跨 run 则回退至合并首 run 替换。"""
    total = 0
    for run in para.runs:
        if run.text:
            new_t, n = _redact_text(run.text, sensitive_terms, placeholder)
            if n > 0:
                run.text = new_t
                total += n
    # 检查是否仍有跨 run 拼接产生的敏感片段
    full_txt = para.text
    if full_txt:
        new_full, n_cross = _redact_text(full_txt, sensitive_terms, placeholder)
        if n_cross > 0 and new_full != full_txt:
            if para.runs:
                para.runs[0].text = new_full
                for r in para.runs[1:]:
                    r.text = ""
            else:
                para.text = new_full
            total += n_cross
    return total


def anonymize_paper(
    paper_path: Path | str,
    out_path: Path | str,
    *,
    sensitive_terms: list[str] | None = None,
    placeholder: str = "[ANONYMIZED]",
    report_json: Path | str | None = None,
) -> dict[str, Any]:
    """双盲投稿无损脱敏（严禁覆盖原稿；支持 .docx / .tex / .pdf 并在产物上复跑 audit_double_blind）。"""
    src = Path(paper_path)
    dst = Path(out_path)
    if not src.is_file():
        raise FileNotFoundError(f"原稿文件不存在：{src}")
    if dst.resolve() == src.resolve():
        raise ValueError("out_path 不能与原稿 paper_path 相同，严禁覆盖原稿")
    ext = src.suffix.lower().lstrip(".")
    if ext not in ("docx", "pdf", "tex"):
        raise ValueError(f"anonymize_paper 仅支持 .docx / .pdf / .tex，收到：.{ext}")

    terms = _parse_terms_arg(sensitive_terms)
    before_report = audit_double_blind(src, sensitive_terms=terms)
    dst.parent.mkdir(parents=True, exist_ok=True)

    metadata_cleared: list[str] = []
    replacements_made = 0
    flagged_acknowledgements: list[str] = []
    manual_source_pages: list[int] = []
    note = "已生成独立匿名副本并复核文本与元数据；内嵌截图、图表水印仍须人工目视确认。"

    if ext == "docx":
        from docx import Document as DocxDocument

        doc = DocxDocument(str(src))
        cp = doc.core_properties
        for prop_name in ("author", "last_modified_by", "comments", "keywords", "subject"):
            if str(getattr(cp, prop_name, "") or "").strip():
                setattr(cp, prop_name, "")
                metadata_cleared.append(prop_name)

        for p_idx, para in enumerate(doc.paragraphs, start=1):
            if _BLIND_ACK_RE.search(para.text.strip()):
                flagged_acknowledgements.append(f"Paragraph {p_idx}: {para.text.strip()[:60]}")
                if para.runs:
                    para.runs[0].text = f"{placeholder} (Acknowledgements removed for double-blind review)"
                    for r in para.runs[1:]:
                        r.text = ""
                else:
                    para.text = f"{placeholder} (Acknowledgements removed for double-blind review)"
                replacements_made += 1
                continue
            replacements_made += _redact_docx_paragraph(para, terms, placeholder)

        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    for para in cell.paragraphs:
                        replacements_made += _redact_docx_paragraph(para, terms, placeholder)

        for sec in doc.sections:
            for hf in (sec.header, sec.footer):
                if hf is None:
                    continue
                for para in hf.paragraphs:
                    replacements_made += _redact_docx_paragraph(para, terms, placeholder)

        doc.save(str(dst))

    elif ext == "tex":
        raw_lines = src.read_text(encoding="utf-8", errors="replace").splitlines()
        new_lines: list[str] = []
        for l_idx, line in enumerate(raw_lines, start=1):
            stripped = line.strip()
            if stripped.startswith("%"):
                new_lines.append(line)
                continue
            if _BLIND_ACK_RE.search(stripped):
                flagged_acknowledgements.append(f"Line {l_idx}: {stripped[:60]}")
                new_lines.append(f"% {placeholder} Acknowledgements removed for double-blind review")
                replacements_made += 1
                continue

            def _repl_cmd(m: re.Match[str]) -> str:
                nonlocal replacements_made
                cmd = m.group(1)
                metadata_cleared.append(cmd)
                replacements_made += 1
                if cmd == "author":
                    return r"\author{Anonymous Authors}"
                return f"% {placeholder} \\{cmd} removed"

            updated = _TEX_IDENTITY_CMD_RE.sub(_repl_cmd, line)
            updated, n_sub = _redact_text(updated, terms, placeholder)
            replacements_made += n_sub
            new_lines.append(updated)

        dst.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    else:  # pdf
        with _import_pymupdf().open(str(src)) as pdf_doc:
            old_meta = pdf_doc.metadata or {}
            for field in ("author", "creator", "producer", "keywords", "subject"):
                if str(old_meta.get(field) or "").strip():
                    metadata_cleared.append(field)
            pdf_doc.set_metadata({
                "title": str(old_meta.get("title") or ""),
                "author": "",
                "subject": "",
                "keywords": "",
                "creator": "",
                "producer": "",
            })
            if hasattr(pdf_doc, "del_xml_metadata"):
                try:
                    pdf_doc.del_xml_metadata()
                except Exception:
                    pass
            pdf_doc.save(str(dst))

        pages_set: set[int] = set()
        for leak in before_report["content_leaks"]:
            m_pg = re.match(r"Page\s+(\d+)", str(leak.get("location") or ""))
            if m_pg:
                pages_set.add(int(m_pg.group(1)))
        manual_source_pages = sorted(pages_set)
        note = (
            "已清空 PDF 文档属性元数据并输出独立副本；为避免破坏性涂黑矢量排版，正文泄密线索请按 "
            "manual_source_pages 清单回到 DOCX/LaTeX 源稿脱敏后重新导出 PDF。"
        )

    after_report = audit_double_blind(dst, sensitive_terms=terms)
    result: dict[str, Any] = {
        "ok": True,
        "file_type": ext,
        "source": str(src.resolve()),
        "output": str(dst.resolve()),
        "before_risks": before_report["risk_count"],
        "after_risks": after_report["risk_count"],
        "before_high_risks": before_report["high_risk_count"],
        "after_high_risks": after_report["high_risk_count"],
        "metadata_cleared": sorted(set(metadata_cleared)),
        "replacements_made": replacements_made,
        "flagged_acknowledgements": flagged_acknowledgements,
        "manual_source_pages": manual_source_pages,
        "before_report": before_report,
        "after_report": after_report,
        "note": note,
    }
    if report_json is not None:
        rj = Path(report_json).resolve()
        rj.parent.mkdir(parents=True, exist_ok=True)
        rj.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        result["report_json"] = str(rj)
    return result


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "statcheck":
        import _statcheck

        return _statcheck.main(raw_argv[1:])

    if raw_argv and raw_argv[0] == "checklist":
        import _reporting_checklists

        return _reporting_checklists.main(raw_argv[1:])

    if raw_argv and raw_argv[0] == "math-check":
        import _math_consistency

        return _math_consistency.main(raw_argv[1:])

    if raw_argv and raw_argv[0] == "pre-review":
        import _prereview_radar

        return _prereview_radar.main(raw_argv[1:])

    if raw_argv and raw_argv[0] == "blind-audit":
        p_ba = argparse.ArgumentParser(
            prog="thesis_audit.py blind-audit",
            description="双盲投稿防泄密审计（DOCX / PDF / TEX）",
        )
        p_ba.add_argument("paper", type=Path, help="待审计的 .docx / .pdf / .tex 文件路径")
        p_ba.add_argument("--terms", action="append", default=[], help="自定义敏感词（逗号分隔，可重复）")
        p_ba.add_argument("--report-html", dest="report_html", type=Path, default=None, help="输出离线 HTML 审计报告")
        p_ba.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
        p_ba.add_argument("--palette", default="warm-editorial", help="HTML 报告 OKLCH 色板名")
        p_ba.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")
        p_ba.add_argument("--strict", action="store_true", help="存在任意风险时返回退出码 1")
        args = p_ba.parse_args(raw_argv[1:])

        terms = _parse_terms_arg(args.terms)
        res = audit_double_blind(
            args.paper,
            sensitive_terms=terms,
            report_html=args.report_html,
            palette_name=args.palette,
            sarif_out=args.sarif,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[blind-audit] {res['target']} | 类型: {res['file_type'].upper()} | "
                f"总风险: {res['risk_count']} (高危 {res['high_risk_count']}) | 结论: {'PASS' if res['ok'] else 'FAIL'}"
            )
            print(
                f"SARIF 报告：{res['sarif_out']}" if res.get("sarif_out") else "",
                end="\n" if res.get("sarif_out") else "",
            )
        if args.strict:
            return 1 if res["risk_count"] > 0 else 0
        return 0 if res["ok"] else 1

    if raw_argv and raw_argv[0] == "anonymize":
        p_an = argparse.ArgumentParser(
            prog="thesis_audit.py anonymize",
            description="双盲投稿无损脱敏（生成独立副本，严禁覆盖原稿）",
        )
        p_an.add_argument("paper", type=Path, help="原稿 .docx / .pdf / .tex 文件路径")
        p_an.add_argument("--out", type=Path, required=True, help="脱敏副本输出路径（不可与原稿相同）")
        p_an.add_argument("--terms", action="append", default=[], help="自定义敏感词（逗号分隔，可重复）")
        p_an.add_argument("--placeholder", default="[ANONYMIZED]", help="匿名占位文本")
        p_an.add_argument("--report-json", dest="report_json", type=Path, default=None, help="输出脱敏前后对比 JSON")
        p_an.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")
        args = p_an.parse_args(raw_argv[1:])

        terms = _parse_terms_arg(args.terms)
        res = anonymize_paper(
            args.paper,
            args.out,
            sensitive_terms=terms,
            placeholder=args.placeholder,
            report_json=args.report_json,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[anonymize] {res['source']} -> {res['output']} | "
                f"风险变化: {res['before_risks']} -> {res['after_risks']} | 替换: {res['replacements_made']}"
            )
        return 0

    parser = argparse.ArgumentParser(description="yf-design 学位论文与学术稿件形式审查器（DOCX + PDF）")
    parser.add_argument("paper", type=Path, help="待审查的 .docx 或 .pdf 文件路径")
    parser.add_argument("--preset", default=None, help="可选：高校学位论文预设（如 cn-thesis-tsinghua）")
    parser.add_argument("--report-html", dest="report_html", type=Path, default=None, help="可选：输出离线双模式 HTML 审查报告")
    parser.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    parser.add_argument("--palette", default="warm-editorial", help="HTML 报告使用的 OKLCH 色板名")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出完整审查结果")
    parser.add_argument("--strict", action="store_true", help="严格模式：存在任意 error 或 warn 时返回退出码 1")
    args = parser.parse_args(raw_argv)

    report = audit_paper(args.paper, preset=args.preset, sarif_out=args.sarif)
    if args.report_html is not None:
        html_res = render_audit_html(report, args.report_html, palette_name=args.palette)
        report["report_html"] = html_res["output"]

    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(_format_cli_summary(report, html_out=args.report_html))
        if report.get("sarif_out"):
            print(f"SARIF 报告：{report['sarif_out']}")

    if args.strict:
        return 1 if (report["error_count"] > 0 or report["warning_count"] > 0) else 0
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
