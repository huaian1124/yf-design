"""yf-design R24 (heading outline) & R25 (ARIA attributes and landmark semantics) auditor.

Pure Python stdlib implementation using ``html.parser`` and ``difflib`` aligned
with W3C WAI-ARIA 1.2 and WCAG 1.3.1 / 4.1.2 conventions. Zero external deps.
"""
from __future__ import annotations

import difflib
from html.parser import HTMLParser
import re
from typing import Any

# Values strictly limited to true / false
_BOOL_ATTRS: frozenset[str] = frozenset({
    "aria-hidden",
    "aria-disabled",
    "aria-expanded",
    "aria-modal",
    "aria-required",
    "aria-readonly",
    "aria-atomic",
    "aria-busy",
    "aria-multiline",
    "aria-multiselectable",
})

# Values limited to true / false / mixed
_TRISTATE_ATTRS: frozenset[str] = frozenset({
    "aria-checked",
    "aria-pressed",
})

# Token-enumerated attributes and their permitted values
_ENUM_ATTRS: dict[str, frozenset[str]] = {
    "aria-live": frozenset({"off", "polite", "assertive"}),
    "aria-orientation": frozenset({"horizontal", "vertical"}),
    "aria-sort": frozenset({"ascending", "descending", "none", "other"}),
    "aria-current": frozenset({"page", "step", "location", "date", "time", "true", "false"}),
    "aria-haspopup": frozenset({"true", "false", "menu", "listbox", "tree", "grid", "dialog"}),
    "aria-autocomplete": frozenset({"inline", "list", "both", "none"}),
    "aria-invalid": frozenset({"true", "false", "grammar", "spelling"}),
}

# ID reference / ID reference list attributes verified against document ids
_IDREF_ATTRS: frozenset[str] = frozenset({
    "aria-labelledby",
    "aria-describedby",
    "aria-controls",
    "aria-activedescendant",
    "aria-errormessage",
})

# Additional standard WAI-ARIA 1.2 attributes grouped by function
_LABEL_AND_DESC_ATTRS: frozenset[str] = frozenset({
    "aria-label",
    "aria-description",
    "aria-roledescription",
    "aria-braillelabel",
    "aria-brailleroledescription",
    "aria-placeholder",
    "aria-keyshortcuts",
})

_WIDGET_AND_RANGE_ATTRS: frozenset[str] = frozenset({
    "aria-selected",
    "aria-valuemin",
    "aria-valuemax",
    "aria-valuenow",
    "aria-valuetext",
})

_STRUCTURE_AND_REL_ATTRS: frozenset[str] = frozenset({
    "aria-owns",
    "aria-details",
    "aria-flowto",
    "aria-relevant",
    "aria-level",
    "aria-posinset",
    "aria-setsize",
    "aria-colcount",
    "aria-colindex",
    "aria-colindextext",
    "aria-colspan",
    "aria-rowcount",
    "aria-rowindex",
    "aria-rowindextext",
    "aria-rowspan",
})

_LEGACY_COMPAT_ATTRS: frozenset[str] = frozenset({
    "aria-dropeffect",
    "aria-grabbed",
})

VALID_ARIA_ATTRS: frozenset[str] = (
    _BOOL_ATTRS
    | _TRISTATE_ATTRS
    | frozenset(_ENUM_ATTRS.keys())
    | _IDREF_ATTRS
    | _LABEL_AND_DESC_ATTRS
    | _WIDGET_AND_RANGE_ATTRS
    | _STRUCTURE_AND_REL_ATTRS
    | _LEGACY_COMPAT_ATTRS
)

_SKIP_TAGS: frozenset[str] = frozenset({"script", "style", "template"})
_VOID_TAGS: frozenset[str] = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_HEADING_TAGS: frozenset[str] = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_TEMPLATE_EXPR_RE = re.compile(r"(\{\{|\$\{|<%|^\s*\{[^{}]+\}\s*$)")


def _is_template_expr(value: str) -> bool:
    return bool(_TEMPLATE_EXPR_RE.search(value))


def _is_element_hidden(attr_map: dict[str, str]) -> bool:
    return "hidden" in attr_map or attr_map.get("aria-hidden", "").strip().lower() == "true"


def _make_finding(
    *,
    rule: str,
    code: str,
    severity: str,
    location: str,
    evidence: str,
    fix: str,
    retest: str,
) -> dict[str, Any]:
    return {
        "rule": rule,
        "code": code,
        "severity": severity,
        "location": location,
        "evidence": evidence,
        "fix": fix,
        "retest": retest,
    }


class _AriaHeadingParser(HTMLParser):
    """Single-pass HTML parser collecting headings, ARIA attrs, ids, and landmarks."""

    def __init__(self, file_label: str) -> None:
        super().__init__(convert_charrefs=True)
        self.file_label = file_label
        self.findings: list[dict[str, Any]] = []
        self._skip_stack: list[str] = []
        self._hidden_depth: int = 0
        self._hidden_stack: list[tuple[str, bool]] = []

        self._heading_stack: list[dict[str, Any]] = []
        self._headings_seen: list[tuple[int, int]] = []
        self._svg_depth: int = 0
        self._svg_title_depth: int = 0

        self._doc_ids: set[str] = set()
        self._pending_idrefs: list[tuple[str, str, int]] = []
        self._main_landmarks: list[int] = []
        self._nav_landmarks: list[dict[str, Any]] = []

        self._labeled_section_since_h1: bool = False

    def _in_skip(self) -> bool:
        return bool(self._skip_stack)

    def _loc(self, line: int) -> str:
        return f"{self.file_label}:{line}"

    def _check_aria_attrs(self, attr_map: dict[str, str], line: int) -> None:
        for attr_name, raw_val in attr_map.items():
            if not attr_name.startswith("aria-"):
                continue
            val = raw_val.strip()
            if attr_name not in VALID_ARIA_ATTRS:
                suggestion = difflib.get_close_matches(attr_name, sorted(VALID_ARIA_ATTRS), n=1, cutoff=0.6)
                hint = f"（是否想写 {suggestion[0]}？）" if suggestion else ""
                fix_msg = (
                    f"将 {attr_name} 修正为合法属性 {suggestion[0]}。"
                    if suggestion
                    else f"移除非标准属性 {attr_name}，或改用 WAI-ARIA 1.2 正式属性。"
                )
                self.findings.append(_make_finding(
                    rule="25",
                    code="R25-ARIA-INVALID-ATTR",
                    severity="error",
                    location=self._loc(line),
                    evidence=f"发现未知或拼写错误的 ARIA 属性 `{attr_name}`{hint}",
                    fix=fix_msg,
                    retest="重新运行 ui_audit.py，确认 R25-ARIA-INVALID-ATTR 归零。",
                ))
                continue

            if val and _is_template_expr(val):
                continue

            low = val.lower()
            if attr_name in _BOOL_ATTRS:
                if low not in {"true", "false"}:
                    self.findings.append(_make_finding(
                        rule="25",
                        code="R25-ARIA-INVALID-VALUE",
                        severity="error",
                        location=self._loc(line),
                        evidence=f"布尔属性 `{attr_name}` 取值 {raw_val!r} 非法，仅允许 true 或 false",
                        fix=f"将 `{attr_name}` 改为 \"true\" 或 \"false\"。",
                        retest="重新运行 ui_audit.py，确认全部布尔 ARIA 属性取值合法。",
                    ))
            elif attr_name in _TRISTATE_ATTRS:
                if low not in {"true", "false", "mixed"}:
                    self.findings.append(_make_finding(
                        rule="25",
                        code="R25-ARIA-INVALID-VALUE",
                        severity="error",
                        location=self._loc(line),
                        evidence=f"三态属性 `{attr_name}` 取值 {raw_val!r} 非法，仅允许 true、false 或 mixed",
                        fix=f"将 `{attr_name}` 改为 \"true\"、\"false\" 或 \"mixed\"。",
                        retest="重新运行 ui_audit.py，确认三态 ARIA 属性取值合法。",
                    ))
            elif attr_name in _ENUM_ATTRS:
                allowed = _ENUM_ATTRS[attr_name]
                if low not in allowed:
                    allowed_str = " | ".join(sorted(allowed))
                    self.findings.append(_make_finding(
                        rule="25",
                        code="R25-ARIA-INVALID-VALUE",
                        severity="error",
                        location=self._loc(line),
                        evidence=f"枚举属性 `{attr_name}` 取值 {raw_val!r} 非法，合法值：{allowed_str}",
                        fix=f"将 `{attr_name}` 修改为合法枚举值之一（{allowed_str}）。",
                        retest="重新运行 ui_audit.py，确认枚举 ARIA 属性取值符合 WAI-ARIA 1.2。",
                    ))
            elif attr_name in _IDREF_ATTRS and val:
                for ref_id in val.split():
                    if not _is_template_expr(ref_id):
                        self._pending_idrefs.append((attr_name, ref_id, line))

    def _finalize_heading(self, frame: dict[str, Any]) -> None:
        if frame["hidden"]:
            return
        has_name = bool(
            frame["text"].strip()
            or frame["aria_label"].strip()
            or frame["aria_labelledby"].strip()
            or frame["has_alt_img"]
            or frame["has_svg_title"]
        )
        if not has_name:
            tag = frame["tag"]
            line = frame["line"]
            self.findings.append(_make_finding(
                rule="24",
                code="R24-EMPTY-HEADING",
                severity="error",
                location=self._loc(line),
                evidence=f"<{tag}> 标题为空，既无可见文本，也缺少 aria-label/aria-labelledby、带 alt 的 <img> 或带 <title> 的 <svg>",
                fix=f"为 <{tag}> 补充可见标题文字，或为图标型标题添加 aria-label / aria-labelledby。",
                retest="重新运行 ui_audit.py，确认 R24-EMPTY-HEADING 错误归零。",
            ))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        line, _ = self.getpos()

        if t in _SKIP_TAGS:
            self._skip_stack.append(t)
            return
        if self._in_skip():
            return

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            key = k.lower()
            if key not in attr_map:
                attr_map[key] = "" if v is None else v

        el_id = attr_map.get("id", "").strip()
        if el_id:
            self._doc_ids.add(el_id)

        self._check_aria_attrs(attr_map, line)

        is_hidden = _is_element_hidden(attr_map)
        if t not in _VOID_TAGS:
            self._hidden_stack.append((t, is_hidden))
            if is_hidden:
                self._hidden_depth += 1

        in_hidden_subtree = is_hidden or (self._hidden_depth > (1 if (t not in _VOID_TAGS and is_hidden) else 0))

        # SVG title tracking inside headings
        if t == "svg":
            self._svg_depth += 1
        elif t == "title" and self._svg_depth > 0:
            self._svg_title_depth += 1

        # Image with non-empty alt inside heading
        if t == "img" and self._heading_stack:
            if attr_map.get("alt", "").strip():
                self._heading_stack[-1]["has_alt_img"] = True

        # Track labeled <section aria-label="..."> between h1 and h3
        if t == "section" and (attr_map.get("aria-label", "").strip() or attr_map.get("aria-labelledby", "").strip()):
            self._labeled_section_since_h1 = True

        # Headings (R24)
        if t in _HEADING_TAGS:
            lvl = int(t[1])
            frame = {
                "tag": t,
                "level": lvl,
                "line": line,
                "hidden": in_hidden_subtree,
                "text": "",
                "aria_label": attr_map.get("aria-label", ""),
                "aria_labelledby": attr_map.get("aria-labelledby", ""),
                "has_alt_img": False,
                "has_svg_title": False,
            }
            self._heading_stack.append(frame)

            if not in_hidden_subtree:
                if self._headings_seen:
                    prev_lvl, _ = self._headings_seen[-1]
                    if lvl > prev_lvl + 1:
                        if not (prev_lvl == 1 and lvl == 3 and self._labeled_section_since_h1):
                            self.findings.append(_make_finding(
                                rule="24",
                                code="R24-HEADING-ORDER",
                                severity="warn",
                                location=self._loc(line),
                                evidence=f"标题层级跳级：h{prev_lvl} 直接跳转至 h{lvl}",
                                fix=f"保持标题大纲连续，建议改为 h{prev_lvl + 1}（字号可通过 CSS 控制）。",
                                retest="重新运行 ui_audit.py，确认标题大纲无跳级。",
                            ))
                if lvl == 1:
                    self._labeled_section_since_h1 = False
                self._headings_seen.append((lvl, line))

        # Landmarks (R25)
        if not in_hidden_subtree:
            role = attr_map.get("role", "").strip().lower()
            if t == "main" or role == "main":
                self._main_landmarks.append(line)
            if t == "nav" or role == "navigation":
                label = attr_map.get("aria-label", "").strip() or attr_map.get("aria-labelledby", "").strip()
                self._nav_landmarks.append({"line": line, "label": label})

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        self.handle_starttag(tag, attrs)
        if t not in _VOID_TAGS and t not in _SKIP_TAGS:
            self.handle_endtag(tag)
        elif t in _SKIP_TAGS and self._skip_stack and self._skip_stack[-1] == t:
            self._skip_stack.pop()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            if t in self._skip_stack:
                while self._skip_stack:
                    if self._skip_stack.pop() == t:
                        break
            return
        if self._in_skip():
            return

        if t == "title" and self._svg_title_depth > 0:
            self._svg_title_depth -= 1
        elif t == "svg" and self._svg_depth > 0:
            self._svg_depth -= 1

        if t in _HEADING_TAGS and self._heading_stack:
            for idx in range(len(self._heading_stack) - 1, -1, -1):
                if self._heading_stack[idx]["tag"] == t:
                    frame = self._heading_stack.pop(idx)
                    self._finalize_heading(frame)
                    break

        if self._hidden_stack:
            for idx in range(len(self._hidden_stack) - 1, -1, -1):
                if self._hidden_stack[idx][0] == t:
                    _, was_hidden = self._hidden_stack.pop(idx)
                    if was_hidden and self._hidden_depth > 0:
                        self._hidden_depth -= 1
                    break

    def handle_data(self, data: str) -> None:
        if self._in_skip():
            return
        if self._heading_stack:
            if self._svg_title_depth > 0 and data.strip():
                self._heading_stack[-1]["has_svg_title"] = True
            elif self._svg_depth == 0:
                self._heading_stack[-1]["text"] += data

    def finalize(self) -> list[dict[str, Any]]:
        while self._heading_stack:
            self._finalize_heading(self._heading_stack.pop())

        # Validate ID references after full document parse
        for attr_name, ref_id, line in self._pending_idrefs:
            if ref_id not in self._doc_ids:
                self.findings.append(_make_finding(
                    rule="25",
                    code="R25-ARIA-INVALID-VALUE",
                    severity="warn",
                    location=self._loc(line),
                    evidence=f"`{attr_name}` 引用的目标 ID `{ref_id}` 在文档中不存在",
                    fix=f"确保文档中存在 id=\"{ref_id}\" 的元素，或修正 `{attr_name}` 引用。",
                    retest="重新运行 ui_audit.py，确认所有 ARIA ID 引用均可解析。",
                ))

        # Multiple <main> / role="main" landmarks
        if len(self._main_landmarks) >= 2:
            dup_line = self._main_landmarks[1]
            self.findings.append(_make_finding(
                rule="25",
                code="R25-LANDMARK-UNIQUE",
                severity="warn",
                location=self._loc(dup_line),
                evidence=f"页面存在 {len(self._main_landmarks)} 个未隐藏的 <main>（或 role=\"main\"）地标（行号：{', '.join(str(x) for x in self._main_landmarks[:4])}）",
                fix="单页应仅保留一个主内容地标 <main>，其余区域改用 <section> 或 <article>。",
                retest="重新运行 ui_audit.py，确认主地标唯一。",
            ))

        # Multiple <nav> / role="navigation" landmarks must have unique labels
        if len(self._nav_landmarks) >= 2:
            seen_labels: dict[str, int] = {}
            for nav in self._nav_landmarks:
                lbl = nav["label"].strip().lower()
                if not lbl:
                    self.findings.append(_make_finding(
                        rule="25",
                        code="R25-LANDMARK-UNIQUE",
                        severity="warn",
                        location=self._loc(nav["line"]),
                        evidence=f"页面存在 {len(self._nav_landmarks)} 个 <nav> 地标，第 {nav['line']} 行缺少 aria-label 或 aria-labelledby",
                        fix="为每个 <nav> 地标提供唯一的 aria-label 或 aria-labelledby 以便区分。",
                        retest="重新运行 ui_audit.py，确认全部导航地标具备唯一名称。",
                    ))
                elif lbl in seen_labels:
                    self.findings.append(_make_finding(
                        rule="25",
                        code="R25-LANDMARK-UNIQUE",
                        severity="warn",
                        location=self._loc(nav["line"]),
                        evidence=f"多个 <nav> 地标共用了相同标签 {nav['label']!r}（首次出现于第 {seen_labels[lbl]} 行）",
                        fix="为每个 <nav> 地标设置互不重复的 aria-label 或 aria-labelledby。",
                        retest="重新运行 ui_audit.py，确认导航地标名称互不重复。",
                    ))
                else:
                    seen_labels[lbl] = nav["line"]

        return self.findings


def audit_aria_and_headings(html_text: str, file_label: str = "page.html") -> list[dict[str, Any]]:
    """Run R24 (heading outline) and R25 (ARIA & landmark semantics) static checks on HTML."""
    parser = _AriaHeadingParser(file_label=file_label)
    parser.feed(html_text)
    parser.close()
    return parser.finalize()
