"""中文出版微排版底座与学术文档体检/自愈工具（融合 sivan/heti + vinta/pangu + chinese-copywriting-guidelines）。

纯 Python 标准库实现，零新增第三方依赖。
"""
from __future__ import annotations

import re
from typing import Any

# CJK 统一表意文字区间（扩展 A + 基本区 + 兼容区）
_CJK_CLASS = r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]"

# 受保护片段切分正则（按优先级从高到低匹配，绝不误改或误报）
_PROTECTED_RE = re.compile(
    r"(?P<fenced_code>```[\s\S]*?```)"
    r"|(?P<inline_code>``[^`\n]+``|`[^`\n]+`)"
    r"|(?P<display_dollar>\$\$[\s\S]*?\$\$)"
    r"|(?P<display_bracket>\\\[[\s\S]*?\\\])"
    r"|(?P<inline_paren>\\\([\s\S]*?\\\))"
    r"|(?P<inline_dollar>(?<!\\)\$(?!\s)(?:\\.|[^$\\\n])+?(?<!\s)\$)"
    r"|(?P<md_link_target>(?<=\])\([^)\n]+\))"
    r"|(?P<html_comment><!--[\s\S]*?-->)"
    r"|(?P<html_tag></?[A-Za-z][A-Za-z0-9:\-]*(?:\s+[^>\n]*)?>)"
    r"|(?P<url>(?:https?://|mailto:)[^\s<>'\"\u3000\u3400-\u4dbf\u4e00-\u9fff\u3001-\u303f\uff00-\uffef）)]+)"
    r"|(?P<email>[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})"
)

# 盘古之白：CJK 与半角字母/数字/带数字单位之间补单个半角空格（不拆开数字与 % / ° / °C / ‰）
_CJK_TO_ALNUM_RE = re.compile(rf"({_CJK_CLASS})([A-Za-z0-9])")
_ALNUM_TO_CJK_RE = re.compile(rf"([A-Za-z0-9]|(?<=\d)(?:°C|%|°|‰))({_CJK_CLASS})")

# CJK002：中文字符邻接处的半角英文标点（排除小数 3.14、千分位 1,200、比例 4.5:1、英文句内标点）
_HALFWIDTH_PUNCT_MAP: dict[str, str] = {
    ",": "，",
    ";": "；",
    "?": "？",
    "!": "！",
    ":": "：",
    ".": "。",
}
_MIXED_PUNCT_AFTER_CJK_RE = re.compile(
    rf"({_CJK_CLASS})([,;?!:])"
)
_MIXED_DOT_AFTER_CJK_RE = re.compile(
    rf"({_CJK_CLASS})(\.)(?!\.)(?=(?:\s|{_CJK_CLASS}|$|[”’）)》】]))"
)
_MIXED_PUNCT_BEFORE_CJK_RE = re.compile(
    rf"([A-Za-z])([,;?!:])(?={_CJK_CLASS})"
)

# CJK003：全角英文字母与全角数字
_FULLWIDTH_ALNUM_RE = re.compile(r"[\uff10-\uff19\uff21-\uff3a\uff41-\uff5a]+")

# CJK004：非省略号/破折号的异常重复中文标点
_REPEAT_PUNCT_RE = re.compile(r"([，。、；：！？])\1+")

_ISSUE_TITLES: dict[str, tuple[str, str]] = {
    "CJK001-MISSING-SPACE": (
        "中西文或数字粘连（缺少盘古之白）",
        "在汉字与半角英文字母/数字（含带单位数字）之间插入单个半角空格。",
    ),
    "CJK002-MIXED-PUNCT": (
        "中文语境混用半角英文标点",
        "将中文字符邻接处的半角标点替换为对应的全角中文标点。",
    ),
    "CJK003-FULLWIDTH-ALNUM": (
        "残留全角英文字母或全角数字",
        "将全角英文字母与数字转换为标准半角 ASCII 字符。",
    ),
    "CJK004-REPEAT-PUNCT": (
        "异常重复中文标点",
        "合并连续重复的中文标点（保留合法省略号 …… 与破折号 ——）。",
    ),
}


def split_protected_spans(text: str) -> list[tuple[bool, str]]:
    """将文本切分为 (is_protected, segment) 序列，严格保护代码、公式、URL、邮箱、链接目标与 HTML 标签。"""
    if not text:
        return []
    segments: list[tuple[bool, str]] = []
    pos = 0
    for m in _PROTECTED_RE.finditer(text):
        start, end = m.span()
        if start > pos:
            segments.append((False, text[pos:start]))
        segments.append((True, text[start:end]))
        pos = end
    if pos < len(text):
        segments.append((False, text[pos:]))
    return segments


def _snippet_around(text: str, start: int, end: int, radius: int = 12) -> str:
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    return text[lo:hi].replace("\n", " ")


def _fullwidth_to_halfwidth(s: str) -> str:
    out: list[str] = []
    for ch in s:
        code = ord(ch)
        if 0xFF10 <= code <= 0xFF19 or 0xFF21 <= code <= 0xFF3A or 0xFF41 <= code <= 0xFF5A:
            out.append(chr(code - 0xFEE0))
        else:
            out.append(ch)
    return "".join(out)


def _apply_pangu_to_plain(seg: str) -> tuple[str, int]:
    """在不含受保护区域的纯文本片段上执行盘古之白补距。"""
    seg, c1 = _CJK_TO_ALNUM_RE.subn(r"\1 \2", seg)
    seg, c2 = _ALNUM_TO_CJK_RE.subn(r"\1 \2", seg)
    return seg, c1 + c2


def apply_pangu_spacing(text: str) -> str:
    """在受保护区域外的汉字与半角英文字母/数字之间插入单个半角空格。

    绝不在中文全角标点旁加空格，绝不拆开数字与 % / ° / °C / ‰，绝不产生双空格。
    """
    if not text:
        return text
    parts: list[str] = []
    for is_prot, seg in split_protected_spans(text):
        if is_prot:
            parts.append(seg)
        else:
            fixed, _ = _apply_pangu_to_plain(seg)
            parts.append(fixed)
    return "".join(parts)


def audit_cjk_typography(text: str) -> dict[str, Any]:
    """忽略受保护区域，检测 CJK001–CJK004 四类中文微排版规范问题。"""
    counts: dict[str, int] = {
        "CJK001-MISSING-SPACE": 0,
        "CJK002-MIXED-PUNCT": 0,
        "CJK003-FULLWIDTH-ALNUM": 0,
        "CJK004-REPEAT-PUNCT": 0,
    }
    issues: list[dict[str, str]] = []

    def _record(code: str, detail: str, snippet: str) -> None:
        title, fix = _ISSUE_TITLES[code]
        counts[code] += 1
        issues.append(
            {
                "code": code,
                "severity": "warning",
                "title": title,
                "detail": detail,
                "snippet": snippet,
                "fix": fix,
            }
        )

    for is_prot, seg in split_protected_spans(text or ""):
        if is_prot or not seg:
            continue

        # CJK003: 全角字母/数字
        for m in _FULLWIDTH_ALNUM_RE.finditer(seg):
            _record(
                "CJK003-FULLWIDTH-ALNUM",
                f"检测到全角字符「{m.group(0)}」",
                _snippet_around(seg, m.start(), m.end()),
            )

        # CJK002: 中文邻接处混用半角标点
        for m in _MIXED_PUNCT_AFTER_CJK_RE.finditer(seg):
            punct = m.group(2)
            _record(
                "CJK002-MIXED-PUNCT",
                f"中文后误用半角标点「{punct}」",
                _snippet_around(seg, m.start(), m.end()),
            )
        for m in _MIXED_DOT_AFTER_CJK_RE.finditer(seg):
            _record(
                "CJK002-MIXED-PUNCT",
                "中文后误用半角句号「.」",
                _snippet_around(seg, m.start(), m.end()),
            )
        for m in _MIXED_PUNCT_BEFORE_CJK_RE.finditer(seg):
            punct = m.group(2)
            _record(
                "CJK002-MIXED-PUNCT",
                f"中文前误用半角标点「{punct}」",
                _snippet_around(seg, m.start(), m.end()),
            )

        # CJK004: 异常重复中文标点
        for m in _REPEAT_PUNCT_RE.finditer(seg):
            _record(
                "CJK004-REPEAT-PUNCT",
                f"检测到异常重复标点「{m.group(0)}」",
                _snippet_around(seg, m.start(), m.end()),
            )

        # CJK001: 中西文或数字粘连
        for m in _CJK_TO_ALNUM_RE.finditer(seg):
            _record(
                "CJK001-MISSING-SPACE",
                f"缺少空格：「{m.group(0)}」",
                _snippet_around(seg, m.start(), m.end()),
            )
        for m in _ALNUM_TO_CJK_RE.finditer(seg):
            _record(
                "CJK001-MISSING-SPACE",
                f"缺少空格：「{m.group(0)}」",
                _snippet_around(seg, m.start(), m.end()),
            )

    total = len(issues)
    return {
        "ok": total == 0,
        "issue_count": total,
        "counts": counts,
        "issues": issues,
    }


def fix_cjk_typography(text: str) -> tuple[str, dict[str, int]]:
    """按保护区间安全修复 CJK001–CJK004 四类问题，返回 (fixed_text, stats)。"""
    stats = {
        "pangu_spaces_added": 0,
        "mixed_punct_fixed": 0,
        "fullwidth_alnum_fixed": 0,
        "repeat_punct_fixed": 0,
    }
    if not text:
        return text, stats

    parts: list[str] = []
    for is_prot, seg in split_protected_spans(text):
        if is_prot or not seg:
            parts.append(seg)
            continue

        # 1. 全角字母/数字 -> 半角
        def _repl_fw(m: re.Match[str]) -> str:
            stats["fullwidth_alnum_fixed"] += len(m.group(0))
            return _fullwidth_to_halfwidth(m.group(0))

        seg = _FULLWIDTH_ALNUM_RE.sub(_repl_fw, seg)

        # 2. 中文邻接半角标点 -> 全角
        def _repl_punct_after(m: re.Match[str]) -> str:
            stats["mixed_punct_fixed"] += 1
            return m.group(1) + _HALFWIDTH_PUNCT_MAP[m.group(2)]

        seg = _MIXED_PUNCT_AFTER_CJK_RE.sub(_repl_punct_after, seg)

        def _repl_dot_after(m: re.Match[str]) -> str:
            stats["mixed_punct_fixed"] += 1
            return m.group(1) + "。"

        seg = _MIXED_DOT_AFTER_CJK_RE.sub(_repl_dot_after, seg)

        def _repl_punct_before(m: re.Match[str]) -> str:
            stats["mixed_punct_fixed"] += 1
            return m.group(1) + _HALFWIDTH_PUNCT_MAP[m.group(2)]

        seg = _MIXED_PUNCT_BEFORE_CJK_RE.sub(_repl_punct_before, seg)

        # 3. 异常重复中文标点去重
        def _repl_repeat(m: re.Match[str]) -> str:
            stats["repeat_punct_fixed"] += 1
            return m.group(1)

        seg = _REPEAT_PUNCT_RE.sub(_repl_repeat, seg)

        # 4. 盘古之白补距
        seg, added = _apply_pangu_to_plain(seg)
        stats["pangu_spaces_added"] += added

        parts.append(seg)

    return "".join(parts), stats


def build_heti_cjk_css() -> str:
    """返回融合 sivan/heti 精华的中文微排版 CSS 片段（仅作用于正文段落/列表，不干扰代码与公式）。"""
    return """/* CJK micro-typography (inspired by sivan/heti) */
body p,
body li {
  line-break: strict;
  hanging-punctuation: allow-end;
  text-autospace: ideograph-alpha ideograph-numeric;
  font-feature-settings: "chws" 1;
}
pre,
code,
kbd,
samp,
math,
.math,
.katex,
.equation {
  text-autospace: no-autospace;
  hanging-punctuation: none;
  font-feature-settings: normal;
}"""
