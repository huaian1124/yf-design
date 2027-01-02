"""yf-design R26 (target size), R27 (focus appearance) & R28 (CLS risk) auditor.

Pure Python stdlib static HTML/CSS auditing plus Playwright DOM probe helper.
Aligned with WCAG 2.2 SC 2.5.8 (Target Size Minimum), SC 2.4.11/2.4.13 (Focus
Appearance), and Core Web Vitals CLS guidance. Zero external dependencies.
"""
from __future__ import annotations

from html.parser import HTMLParser
import re
from typing import Any

_SKIP_TAGS: frozenset[str] = frozenset({"script", "style", "template"})
_VOID_TAGS: frozenset[str] = frozenset({
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
})
_PROSE_CONTAINERS: frozenset[str] = frozenset({"p", "li", "td"})
_BTN_INPUT_TYPES: frozenset[str] = frozenset({"button", "submit", "reset", "checkbox", "radio"})
_CLS_MEDIA_TAGS: frozenset[str] = frozenset({"img", "video", "iframe"})
_VALID_FONT_DISPLAY: frozenset[str] = frozenset({"swap", "optional", "fallback"})

_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>([\s\S]*?)</style>", re.IGNORECASE)
_FONT_FACE_RE = re.compile(r"@font-face\s*\{([^{}]*)\}", re.IGNORECASE)
_DECL_SPLIT_RE = re.compile(r";")
_PX_DIM_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*px(?:\s*!important)?\s*$", re.IGNORECASE)
_LENGTH_PX_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*px\b", re.IGNORECASE)
_CLASS_TOKEN_RE = re.compile(r"\.([A-Za-z0-9_-]+)")
_ID_TOKEN_RE = re.compile(r"#([A-Za-z0-9_-]+)")

# Target-size CSS selector matcher for R26 (last compound selector only, ignoring :: pseudo-elements)
_NON_INLINE_CTRL_SEL_RE = re.compile(
    r"(?:^|[\s>+~])(?:"
    r"button\b"
    r"|input\s*\[\s*type\s*=\s*['\"]?(?:button|submit|reset|checkbox|radio)['\"]?\s*\]"
    r"|\[\s*role\s*=\s*['\"]?button['\"]?\s*\]"
    r"|a\.(?:btn|button)\b"
    r"|\.(?:btn|button)\b"
    r")(?:[.#][A-Za-z0-9_-]+|\[[^\]]+\]|:(?!:)[A-Za-z-]+(?:\([^)]*\))?)*\s*$",
    re.IGNORECASE,
)


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, max(0, offset)) + 1


def _strip_css_comments(css: str) -> str:
    return _CSS_COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), css)


def _parse_declarations(body: str) -> dict[str, str]:
    decls: dict[str, str] = {}
    for raw in _DECL_SPLIT_RE.split(body):
        if ":" not in raw:
            continue
        k, v = raw.split(":", 1)
        prop = k.strip().lower()
        val = v.strip()
        if prop:
            decls[prop] = val
    return decls


def _parse_px(val: str) -> float | None:
    m = _PX_DIM_RE.match(val or "")
    return float(m.group(1)) if m else None


def _split_top_level_commas(text: str) -> list[str]:
    parts: list[str] = []
    depth = 0
    start = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")" and depth > 0:
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return parts


_SHADOW_LEN_TOKEN_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:(-?\d+(?:\.\d+)?)\s*px\b|(0(?:\.0+)?)(?![A-Za-z0-9_.-]))",
    re.IGNORECASE,
)


def _box_shadow_has_ring(value: str, min_px: float = 2.0) -> bool:
    """Return True if a CSS box-shadow declaration provides a >= min_px focus ring."""
    low = (value or "").strip().lower()
    if not low or low == "none":
        return False
    for layer in _split_top_level_commas(low):
        if "none" in layer:
            continue
        # Strip functional colors like rgba(...) / oklch(...) before extracting length tokens
        stripped = re.sub(r"[a-z-]+\([^()]*\)", " ", layer)
        lengths: list[float] = []
        for m in _SHADOW_LEN_TOKEN_RE.finditer(stripped):
            num_s = m.group(1) if m.group(1) is not None else m.group(2)
            lengths.append(abs(float(num_s)))
        if len(lengths) >= 4 and lengths[3] >= min_px:
            return True
        if len(lengths) == 3 and lengths[2] >= min_px:
            return True
        if len(lengths) >= 2 and max(lengths[0], lengths[1]) >= min_px:
            return True
    return False


def _outline_width_px(decls: dict[str, str]) -> tuple[str | None, float | None]:
    """Inspect outline / outline-style / outline-width declarations.

    Returns (status, width_px) where status is one of:
    - 'removed': explicitly stripped (outline: none/0, outline-style: none, outline-width: 0)
    - 'thin': positive outline width strictly < 2px
    - 'ok': positive outline width >= 2px
    - None: no explicit outline width/removal rule
    """
    outline_val = decls.get("outline")
    outline_style = (decls.get("outline-style") or "").lower().replace("!important", "").strip()
    outline_width = decls.get("outline-width")

    stripped = False
    width_px: float | None = None

    if outline_val is not None:
        cleaned = outline_val.lower().replace("!important", "").strip()
        if cleaned in {"none", "0", "0px"} or re.match(r"^0(?:\.0+)?(?:px)?(?:\s|$)", cleaned) or re.search(r"\bnone\b", cleaned):
            stripped = True
            width_px = 0.0
        else:
            m_len = _LENGTH_PX_RE.search(cleaned)
            if m_len:
                width_px = abs(float(m_len.group(1)))

    if outline_style == "none":
        stripped = True
        width_px = 0.0

    if outline_width is not None:
        w = _parse_px(outline_width)
        if w is not None:
            width_px = w
            if w == 0.0:
                stripped = True
            else:
                stripped = False

    if stripped and (width_px is None or width_px == 0.0):
        return ("removed", 0.0)
    if width_px is not None:
        if 0.0 < width_px < 2.0:
            return ("thin", width_px)
        if width_px >= 2.0:
            return ("ok", width_px)
    return (None, None)


def _iter_css_blocks(css: str) -> list[tuple[str, str, int]]:
    """Extract (selector, body, start_offset) for leaf CSS rule blocks."""
    cleaned = _strip_css_comments(css)
    results: list[tuple[str, str, int]] = []
    # Skip nested blocks properly by scanning braces
    stack: list[tuple[str, int]] = []
    buf_start = 0
    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == ";" and not stack:
            buf_start = i + 1
        elif ch == "{":
            header = cleaned[buf_start:i].strip()
            stack.append((header, i))
            buf_start = i + 1
        elif ch == "}":
            if stack:
                header, open_pos = stack.pop()
                body = cleaned[open_pos + 1:i]
                if "{" not in body and header and not header.startswith("@"):
                    # Estimate selector offset
                    sel_off = max(0, open_pos - len(header))
                    results.append((header, body, sel_off))
            buf_start = i + 1
        i += 1
    return results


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


def _collect_aspect_ratio_selectors(css_chunks: list[tuple[str, int]]) -> tuple[set[str], set[str], set[str]]:
    """Collect tag names, class names, and IDs that declare CSS aspect-ratio or explicit fixed height+width."""
    tags: set[str] = set()
    classes: set[str] = set()
    ids: set[str] = set()
    for css, _ in css_chunks:
        for selector, body, _ in _iter_css_blocks(css):
            decls = _parse_declarations(body)
            ar = (decls.get("aspect-ratio") or "").strip().lower()
            has_ar = bool(ar and ar != "auto")
            h_val = (decls.get("height") or "").strip().lower()
            w_val = (decls.get("width") or "").strip().lower()
            has_fixed_box = bool(
                h_val and h_val not in {"auto", "fit-content", "max-content", "min-content", "initial", "inherit"}
                and (w_val or "px" in h_val or "rem" in h_val or "vh" in h_val)
            )
            if not (has_ar or has_fixed_box):
                continue
            for part in selector.split(","):
                p = part.strip()
                if not p:
                    continue
                for cm in _CLASS_TOKEN_RE.finditer(p):
                    classes.add(cm.group(1))
                for im in _ID_TOKEN_RE.finditer(p):
                    ids.add(im.group(1))
                # Unqualified bare tag selector only (e.g. `img`, `video`, `iframe`)
                if re.fullmatch(r"(?:img|video|iframe)", p, re.IGNORECASE):
                    tags.add(p.lower())
    return tags, classes, ids


def _audit_css_chunks(css_chunks: list[tuple[str, int]], file_label: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    for css, base_line in css_chunks:
        cleaned = _strip_css_comments(css)

        # R28: @font-face missing font-display: swap|optional|fallback
        for fm in _FONT_FACE_RE.finditer(cleaned):
            decls = _parse_declarations(fm.group(1))
            fd = (decls.get("font-display") or "").lower().replace("!important", "").strip()
            line = base_line + _line_of_offset(cleaned, fm.start()) - 1
            if fd not in _VALID_FONT_DISPLAY:
                family = decls.get("font-family", "unknown").strip().strip("\"'")
                findings.append(_make_finding(
                    rule="28",
                    code="R28-CLS-RISK",
                    severity="warning",
                    location=f"{file_label}:{line}",
                    evidence=f"@font-face ({family}) 缺少 font-display: swap|optional|fallback（当前：{fd or '未声明'}），可能导致 FOIT/CLS",
                    fix="在 @font-face 中添加 font-display: swap;（或 optional / fallback）。",
                    retest="重新运行 ui_audit.py，确认 @font-face font-display 警告归零。",
                ))

        for selector_raw, body, sel_off in _iter_css_blocks(css):
            decls = _parse_declarations(body)
            line = base_line + _line_of_offset(cleaned, sel_off) - 1
            selectors = [s.strip() for s in selector_raw.split(",") if s.strip()]

            # R26: Target size < 24px on non-inline interactive controls
            w_px = _parse_px(decls.get("width", ""))
            h_px = _parse_px(decls.get("height", ""))
            min_w = _parse_px(decls.get("min-width", ""))
            min_h = _parse_px(decls.get("min-height", ""))
            small_w = w_px is not None and 0 < w_px < 24.0 and (min_w is None or min_w < 24.0)
            small_h = h_px is not None and 0 < h_px < 24.0 and (min_h is None or min_h < 24.0)
            if small_w or small_h:
                for sel in selectors:
                    sel_low = sel.lower()
                    # Skip pseudo-elements (e.g. button::before) and inline link rules inside prose
                    if "::" in sel_low:
                        continue
                    if _NON_INLINE_CTRL_SEL_RE.search(sel):
                        dim_msg = ", ".join(
                            part for part in (
                                f"width={w_px:g}px" if small_w else "",
                                f"height={h_px:g}px" if small_h else "",
                            ) if part
                        )
                        findings.append(_make_finding(
                            rule="26",
                            code="R26-TARGET-SIZE",
                            severity="error",
                            location=f"{file_label}:{line}",
                            evidence=f"交互控件选择器 `{sel}` 声明尺寸 {dim_msg} < 24px（违反 WCAG 2.2 SC 2.5.8）",
                            fix="将控件 width/height 或 min-width/min-height 调整至至少 24×24 CSS px。",
                            retest="重新运行 ui_audit.py，确认 R26-TARGET-SIZE 错误归零。",
                        ))
                        break

            # R27: Focus appearance on :focus / :focus-visible
            focus_sels = [
                s for s in selectors
                if re.search(r":focus(?:-visible)?\b", s, re.IGNORECASE)
                and ":focus:not(:focus-visible)" not in s.lower().replace(" ", "")
            ]
            if focus_sels:
                status, ow = _outline_width_px(decls)
                has_shadow_ring = _box_shadow_has_ring(decls.get("box-shadow", ""), min_px=2.0)
                if status == "removed" and not has_shadow_ring:
                    findings.append(_make_finding(
                        rule="27",
                        code="R27-FOCUS-APPEARANCE",
                        severity="error",
                        location=f"{file_label}:{line}",
                        evidence=f"焦点规则 `{focus_sels[0]}` 移除了 outline（outline: none/0）且无 ≥2px box-shadow 替代环（违反 WCAG 2.2 SC 2.4.11/2.4.13）",
                        fix="保留至少 2px 的高对比度 outline 或补充 ≥2px spread 的 box-shadow 焦点环。",
                        retest="重新运行 ui_audit.py，确认 R27-FOCUS-APPEARANCE 错误归零。",
                    ))
                elif status == "thin" and ow is not None and not has_shadow_ring:
                    findings.append(_make_finding(
                        rule="27",
                        code="R27-FOCUS-APPEARANCE",
                        severity="warning",
                        location=f"{file_label}:{line}",
                        evidence=f"焦点规则 `{focus_sels[0]}` 轮廓宽度 {ow:g}px < 2px 且无 ≥2px box-shadow 替代（建议满足 WCAG 2.2 SC 2.4.13）",
                        fix="将 :focus-visible 的 outline-width 提升至 ≥2px（推荐 2px–3px）。",
                        retest="重新运行 ui_audit.py，确认焦点环宽度 ≥2px。",
                    ))

    return findings


def _has_valid_dim_attr(val: str | None) -> bool:
    if val is None:
        return False
    s = val.strip()
    if not s:
        return False
    # Accept plain numeric or px strings (positive)
    m = re.match(r"^(\d+(?:\.\d+)?)(?:px)?$", s, re.IGNORECASE)
    if m:
        return float(m.group(1)) > 0
    return False


class _Wcag22HtmlParser(HTMLParser):
    """Single-pass HTML parser checking R26 inline target size and R28 CLS media dimensions."""

    def __init__(
        self,
        file_label: str,
        ar_tags: set[str],
        ar_classes: set[str],
        ar_ids: set[str],
    ) -> None:
        super().__init__(convert_charrefs=True)
        self.file_label = file_label
        self.ar_tags = ar_tags
        self.ar_classes = ar_classes
        self.ar_ids = ar_ids
        self.findings: list[dict[str, Any]] = []
        self._skip_stack: list[str] = []
        self._hidden_stack: list[tuple[str, bool]] = []
        self._hidden_depth: int = 0
        self._prose_depth: int = 0

    def _loc(self, line: int) -> str:
        return f"{self.file_label}:{line}"

    def _is_hidden(self, attr_map: dict[str, str]) -> bool:
        return "hidden" in attr_map or attr_map.get("aria-hidden", "").strip().lower() == "true"

    def _is_in_hidden(self, is_self_hidden: bool, tag: str) -> bool:
        if is_self_hidden:
            return True
        return self._hidden_depth > (1 if tag not in _VOID_TAGS and is_self_hidden else 0)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        line, _ = self.getpos()

        if t in _SKIP_TAGS:
            self._skip_stack.append(t)
            return
        if self._skip_stack:
            return

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            key = k.lower()
            if key not in attr_map:
                attr_map[key] = "" if v is None else v

        is_self_hidden = self._is_hidden(attr_map)
        if t not in _VOID_TAGS:
            self._hidden_stack.append((t, is_self_hidden))
            if is_self_hidden:
                self._hidden_depth += 1
        in_hidden = self._is_in_hidden(is_self_hidden, t)

        if t in _PROSE_CONTAINERS:
            self._prose_depth += 1

        if in_hidden:
            return

        classes = set((attr_map.get("class") or "").split())
        role = (attr_map.get("role") or "").strip().lower()
        style_decls = _parse_declarations(attr_map.get("style") or "")

        # R26: Non-inline interactive controls with explicit inline style width/height < 24px
        is_target_ctrl = False
        if t == "button" or role == "button":
            is_target_ctrl = True
        elif t == "input" and (attr_map.get("type") or "").strip().lower() in _BTN_INPUT_TYPES:
            is_target_ctrl = True
        elif t == "a" and (("btn" in classes or "button" in classes) and self._prose_depth == 0):
            is_target_ctrl = True

        if is_target_ctrl and style_decls:
            w_px = _parse_px(style_decls.get("width", ""))
            h_px = _parse_px(style_decls.get("height", ""))
            min_w = _parse_px(style_decls.get("min-width", ""))
            min_h = _parse_px(style_decls.get("min-height", ""))
            small_w = w_px is not None and 0 < w_px < 24.0 and (min_w is None or min_w < 24.0)
            small_h = h_px is not None and 0 < h_px < 24.0 and (min_h is None or min_h < 24.0)
            if small_w or small_h:
                dim_msg = ", ".join(
                    part for part in (
                        f"width={w_px:g}px" if small_w else "",
                        f"height={h_px:g}px" if small_h else "",
                    ) if part
                )
                self.findings.append(_make_finding(
                    rule="26",
                    code="R26-TARGET-SIZE",
                    severity="error",
                    location=self._loc(line),
                    evidence=f"交互控件 <{t}> 行内样式尺寸 {dim_msg} < 24px（违反 WCAG 2.2 SC 2.5.8）",
                    fix="将控件点击区域扩展至至少 24×24 CSS px。",
                    retest="重新运行 ui_audit.py，确认 R26-TARGET-SIZE 错误归零。",
                ))

        # R28: <img>, <video>, <iframe> missing BOTH width+height attrs AND aspect-ratio
        # Exempt empty placeholder src (e.g., modal lightbox) and synchronous inline data: URIs (0 network CLS).
        if t in _CLS_MEDIA_TAGS:
            src_val = (attr_map.get("src") or "").strip()
            if t == "img" and (not src_val or src_val.lower().startswith("data:")):
                return
            if t == "iframe" and (not src_val and not (attr_map.get("srcdoc") or "").strip()):
                return
            has_wh = _has_valid_dim_attr(attr_map.get("width")) and _has_valid_dim_attr(attr_map.get("height"))
            inline_ar = (style_decls.get("aspect-ratio") or "").strip().lower()
            inline_h = (style_decls.get("height") or "").strip().lower()
            has_inline_box = bool(
                inline_h and inline_h not in {"auto", "fit-content", "max-content", "min-content", "initial", "inherit"}
            )
            has_css_ar = bool(
                (inline_ar and inline_ar != "auto")
                or has_inline_box
                or (t in self.ar_tags)
                or (classes & self.ar_classes)
                or ((attr_map.get("id") or "").strip() in self.ar_ids)
            )
            if not has_wh and not has_css_ar:
                self.findings.append(_make_finding(
                    rule="28",
                    code="R28-CLS-RISK",
                    severity="error",
                    location=self._loc(line),
                    evidence=f"<{t}> 缺少 width+height 属性及 aspect-ratio 声明，存在布局偏移（CLS）风险",
                    fix=f"为 <{t}> 补充显式 width 与 height 属性，或声明 CSS aspect-ratio。",
                    retest="重新运行 ui_audit.py，确认 R28-CLS-RISK 错误归零。",
                ))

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
        if self._skip_stack:
            return
        if t in _PROSE_CONTAINERS and self._prose_depth > 0:
            self._prose_depth -= 1
        if self._hidden_stack:
            for idx in range(len(self._hidden_stack) - 1, -1, -1):
                if self._hidden_stack[idx][0] == t:
                    _, was_hidden = self._hidden_stack.pop(idx)
                    if was_hidden and self._hidden_depth > 0:
                        self._hidden_depth -= 1
                    break


def audit_wcag22(text: str, file_label: str, *, is_html: bool | None = None) -> list[dict[str, Any]]:
    """Run static R26, R27, and R28 WCAG 2.2 / Core Web Vitals checks on HTML or CSS source."""
    if is_html is None:
        low_label = file_label.lower()
        is_html = low_label.endswith((".html", ".htm")) or bool(re.search(r"<html\b|<!doctype\b", text, re.IGNORECASE))

    if not is_html:
        return _audit_css_chunks([(text, 1)], file_label)

    css_chunks: list[tuple[str, int]] = []
    for sm in _STYLE_BLOCK_RE.finditer(text):
        start_line = _line_of_offset(text, sm.start(1))
        css_chunks.append((sm.group(1), start_line))

    findings = _audit_css_chunks(css_chunks, file_label)
    ar_tags, ar_classes, ar_ids = _collect_aspect_ratio_selectors(css_chunks)

    parser = _Wcag22HtmlParser(file_label, ar_tags, ar_classes, ar_ids)
    parser.feed(text)
    parser.close()
    findings.extend(parser.findings)
    return findings


# R29 (document a11y basics) & R30 (modern CSS transition / micro-text hygiene)
_TRANSITION_ALL_CSS_RE = re.compile(r"\btransition(?:-property)?\s*:\s*all\b", re.IGNORECASE)
_VIEWPORT_SCALABLE_LOCK_RE = re.compile(r"(?:^|[,;\s])user-scalable\s*=\s*(?:no|0)(?=$|[,;\s])", re.IGNORECASE)
_VIEWPORT_MAX_SCALE_RE = re.compile(r"(?:^|[,;\s])maximum-scale\s*=\s*(\d+(?:\.\d+)?)(?=$|[,;\s])", re.IGNORECASE)
_MEDIA_PRINT_START_RE = re.compile(r"@media\b[^{]*\bprint\b[^{]*\{", re.IGNORECASE)
_BODY_MICRO_SEL_RE = re.compile(
    r"^(?:body|p|li|td|th|main|article|\.body|\.lead)(?::(?!:)[A-Za-z-]+(?:\([^)]*\))?)?$",
    re.IGNORECASE,
)
_MICRO_EXCLUDE_RE = re.compile(
    r"(?:sub|sup|badge|tag|pill|chip|eyebrow|kicker|caption|footnote|kbd|code|small|meta|tooltip|micro|mini|axis|tick|legend|watermark)",
    re.IGNORECASE,
)


def _strip_print_media_blocks(css: str) -> str:
    """Replace @media print { ... } contents with spaces while keeping newlines for line numbers."""
    chars = list(css)
    for m in _MEDIA_PRINT_START_RE.finditer(css):
        depth = 1
        i = m.end()
        n = len(css)
        while i < n and depth > 0:
            if css[i] == "{":
                depth += 1
            elif css[i] == "}":
                depth -= 1
            if chars[i] != "\n":
                chars[i] = " "
            i += 1
    return "".join(chars)


class _DocAndTransitionHtmlParser(HTMLParser):
    """Single-pass HTML parser for R29 document-level a11y and R30 transition-all class token."""

    def __init__(self, file_label: str) -> None:
        super().__init__(convert_charrefs=True)
        self.file_label = file_label
        self.findings: list[dict[str, Any]] = []
        self._skip_stack: list[str] = []
        self.has_html = False
        self.html_line = 1
        self.html_has_lang = False
        self.has_head = False
        self.head_line = 1
        self._in_head = False
        self._in_title = False
        self._title_parts: list[str] = []
        self.has_nonempty_title = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        line, _ = self.getpos()
        if t in _SKIP_TAGS:
            self._skip_stack.append(t)
            return
        if self._skip_stack:
            return

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            key = k.lower()
            if key not in attr_map:
                attr_map[key] = "" if v is None else v

        if t == "html" and not self.has_html:
            self.has_html = True
            self.html_line = line
            self.html_has_lang = bool(attr_map.get("lang", "").strip())
        elif t == "head" and not self.has_head:
            self.has_head = True
            self.head_line = line
            self._in_head = True
        elif t == "title" and self._in_head:
            self._in_title = True
            self._title_parts = []
        elif t == "meta" and self.has_html:
            if attr_map.get("name", "").strip().lower() == "viewport":
                content = attr_map.get("content", "")
                if _VIEWPORT_SCALABLE_LOCK_RE.search(content):
                    self.findings.append(_make_finding(
                        rule="29",
                        code="R29-VIEWPORT-ZOOM-LOCKED",
                        severity="error",
                        location=f"{self.file_label}:{line}",
                        evidence="<meta name=\"viewport\"> 含 user-scalable=no/0，阻断低视力双指缩放（违反 WCAG 1.4.4）",
                        fix="移除 user-scalable=no/0，保留用户缩放能力（推荐：width=device-width, initial-scale=1）。",
                        retest="重新运行 ui_audit.py，确认 R29-VIEWPORT-ZOOM-LOCKED 错误归零。",
                    ))
                else:
                    m_ms = _VIEWPORT_MAX_SCALE_RE.search(content)
                    if m_ms and float(m_ms.group(1)) < 2.0:
                        self.findings.append(_make_finding(
                            rule="29",
                            code="R29-VIEWPORT-ZOOM-LOCKED",
                            severity="error",
                            location=f"{self.file_label}:{line}",
                            evidence=f"<meta name=\"viewport\"> 设置 maximum-scale={m_ms.group(1)} < 2.0，阻断低视力缩放（违反 WCAG 1.4.4）",
                            fix="移除 maximum-scale 限制或确保其值 ≥ 2.0。",
                            retest="重新运行 ui_audit.py，确认 R29-VIEWPORT-ZOOM-LOCKED 错误归零。",
                        ))

        # R29: positive tabindex (> 0) and blocking onpaste handlers
        is_hidden_el = (
            (t == "input" and attr_map.get("type", "").strip().lower() == "hidden")
            or ("hidden" in attr_map)
            or (attr_map.get("aria-hidden", "").strip().lower() == "true")
        )
        if not is_hidden_el and "tabindex" in attr_map:
            raw_ti = attr_map["tabindex"].strip()
            if re.fullmatch(r"\+?\d+", raw_ti) and int(raw_ti) > 0:
                self.findings.append(_make_finding(
                    rule="29",
                    code="R29-POSITIVE-TABINDEX",
                    severity="warn",
                    location=f"{self.file_label}:{line}",
                    evidence=f"<{t}> 使用了正整数 tabindex=\"{raw_ti}\"，破坏 WCAG 2.4.3 键盘自然焦点顺序",
                    fix="将正整数 tabindex 改为 tabindex=\"0\" 或移除，依赖 DOM 自然顺序控制焦点。",
                    retest="重新运行 ui_audit.py，确认 R29-POSITIVE-TABINDEX 警告归零。",
                ))
        if "onpaste" in attr_map and re.search(r"\b(?:return\s+false|preventDefault\s*\()", attr_map["onpaste"], re.IGNORECASE):
            self.findings.append(_make_finding(
                rule="29",
                code="R29-BLOCKED-PASTE",
                severity="warn",
                location=f"{self.file_label}:{line}",
                evidence=f"<{t}> 的 onpaste 属性显式拦截粘贴操作，阻碍用户输入验证码或密码",
                fix="移除阻断粘贴的 onpaste 事件处理器（勿使用 return false / preventDefault()）。",
                retest="重新运行 ui_audit.py，确认 R29-BLOCKED-PASTE 警告归零。",
            ))

        cls_tokens = (attr_map.get("class") or "").split()
        if "transition-all" in cls_tokens:
            self.findings.append(_make_finding(
                rule="30",
                code="R30-TRANSITION-ALL",
                severity="warn",
                location=f"{self.file_label}:{line}",
                evidence=f"<{t}> 使用了 transition-all 类名，可能触发全属性重绘与布局抖动",
                fix="改用显式过渡属性（如 transition-transform / transition-opacity / transition-colors）。",
                retest="重新运行 ui_audit.py，确认 R30-TRANSITION-ALL 警告归零。",
            ))

    def handle_data(self, data: str) -> None:
        if self._in_title and not self._skip_stack:
            self._title_parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            if t in self._skip_stack:
                while self._skip_stack:
                    if self._skip_stack.pop() == t:
                        break
            return
        if self._skip_stack:
            return
        if t == "title" and self._in_title:
            self._in_title = False
            if "".join(self._title_parts).strip():
                self.has_nonempty_title = True
        elif t == "head":
            self._in_head = False


def audit_doc_and_modern_css(text: str, file_label: str, *, is_html: bool | None = None) -> list[dict[str, Any]]:
    """Run static R29 (document a11y basics) and R30 (modern CSS transition & micro-text hygiene) checks."""
    if is_html is None:
        low_label = file_label.lower()
        is_html = low_label.endswith((".html", ".htm")) or bool(re.search(r"<html\b|<!doctype\b", text, re.IGNORECASE))

    findings: list[dict[str, Any]] = []
    css_chunks: list[tuple[str, int]] = []

    if is_html:
        parser = _DocAndTransitionHtmlParser(file_label)
        parser.feed(text)
        parser.close()

        # R29 applies ONLY to full HTML documents containing an <html> tag
        if parser.has_html:
            if not parser.html_has_lang:
                findings.append(_make_finding(
                    rule="29",
                    code="R29-MISSING-LANG",
                    severity="warn",
                    location=f"{file_label}:{parser.html_line}",
                    evidence="完整 HTML 文档的 <html> 标签缺少非空 lang 属性",
                    fix="为 <html> 添加准确的语言属性（如 <html lang=\"zh-CN\"> 或 <html lang=\"en\">）。",
                    retest="重新运行 ui_audit.py，确认 R29-MISSING-LANG 警告归零。",
                ))
            if parser.has_head and not parser.has_nonempty_title:
                findings.append(_make_finding(
                    rule="29",
                    code="R29-MISSING-TITLE",
                    severity="warn",
                    location=f"{file_label}:{parser.head_line}",
                    evidence="完整 HTML 文档包含 <head> 但缺少非空 <title>…</title>",
                    fix="在 <head> 中添加描述页面主题的非空 <title> 标签。",
                    retest="重新运行 ui_audit.py，确认 R29-MISSING-TITLE 警告归零。",
                ))
            findings.extend(
                f for f in parser.findings
                if f["rule"] == "29" and f["code"] not in {"R29-POSITIVE-TABINDEX", "R29-BLOCKED-PASTE"}
            )

        # Always collect transition-all class warnings in HTML
        findings.extend(
            f for f in parser.findings
            if f["code"] in {"R29-POSITIVE-TABINDEX", "R29-BLOCKED-PASTE"} or f["rule"] == "30"
        )

        for sm in _STYLE_BLOCK_RE.finditer(text):
            css_chunks.append((sm.group(1), _line_of_offset(text, sm.start(1))))
    else:
        css_chunks.append((text, 1))

    # R30 CSS checks
    for css, base_line in css_chunks:
        cleaned = _strip_css_comments(css)
        for m in _TRANSITION_ALL_CSS_RE.finditer(cleaned):
            line = base_line + _line_of_offset(cleaned, m.start()) - 1
            findings.append(_make_finding(
                rule="30",
                code="R30-TRANSITION-ALL",
                severity="warn",
                location=f"{file_label}:{line}",
                evidence=f"检测到 `{m.group(0).strip()}` 全属性过渡，可能引起不必要的重绘与布局抖动",
                fix="显式指定需要过渡的属性（如 transition: transform 0.2s, opacity 0.2s;）。",
                retest="重新运行 ui_audit.py，确认 R30-TRANSITION-ALL 警告归零。",
            ))

        no_print = _strip_print_media_blocks(cleaned)
        for selector_raw, body, sel_off in _iter_css_blocks(no_print):
            decls = _parse_declarations(body)
            fs_px = _parse_px(decls.get("font-size", ""))
            if fs_px is None or not (0.0 < fs_px < 13.0):
                continue
            for raw_sel in selector_raw.split(","):
                sel = raw_sel.strip()
                if not sel or _MICRO_EXCLUDE_RE.search(sel):
                    continue
                last_part = re.split(r"[\s>+~]+", sel)[-1].strip()
                if _BODY_MICRO_SEL_RE.match(last_part):
                    line = base_line + _line_of_offset(no_print, sel_off) - 1
                    findings.append(_make_finding(
                        rule="30",
                        code="R30-MICRO-TEXT",
                        severity="warn",
                        location=f"{file_label}:{line}",
                        evidence=f"正文/常规文本选择器 `{sel}` 声明了过小字号 {fs_px:g}px（< 13px）",
                        fix="将正文字号提升至至少 13px（常规正文推荐 ≥14px–16px）。",
                        retest="重新运行 ui_audit.py，确认 R30-MICRO-TEXT 警告归零。",
                    ))
                    break

    return findings


# Playwright DOM probe helper JS for rendered R26/R27/R28 checks
WCAG22_DOM_PROBE_JS = r"""(defaultBg) => {
  const smallTargets = [];
  const clsMedia = [];
  const isHidden = (el) => {
    for (let n = el; n; n = n.parentElement) {
      if (n.hasAttribute && (n.hasAttribute('hidden') || n.getAttribute('aria-hidden') === 'true')) return true;
      const st = getComputedStyle(n);
      if (st.display === 'none' || st.visibility === 'hidden') return true;
    }
    return false;
  };
  const inProse = (el) => {
    for (let n = el.parentElement; n; n = n.parentElement) {
      const tag = n.tagName.toLowerCase();
      if (tag === 'p' || tag === 'li' || tag === 'td') return true;
    }
    return false;
  };
  for (const el of document.querySelectorAll('button, input[type=button], input[type=submit], input[type=reset], input[type=checkbox], input[type=radio], [role=button], a.btn, a.button')) {
    if (isHidden(el)) continue;
    if (el.tagName.toLowerCase() === 'a' && inProse(el)) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    if (rect.width < 24 || rect.height < 24) {
      smallTargets.push({
        tag: el.tagName.toLowerCase(),
        text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 24),
        w: Math.round(rect.width),
        h: Math.round(rect.height),
      });
    }
  }
  for (const el of document.querySelectorAll('img, video, iframe')) {
    if (isHidden(el)) continue;
    const tagL = el.tagName.toLowerCase();
    const srcVal = (el.getAttribute('src') || '').trim();
    if (tagL === 'img' && (!srcVal || srcVal.toLowerCase().startsWith('data:'))) continue;
    const hasW = el.hasAttribute('width') && parseFloat(el.getAttribute('width') || '0') > 0;
    const hasH = el.hasAttribute('height') && parseFloat(el.getAttribute('height') || '0') > 0;
    const cs = getComputedStyle(el);
    const ar = (cs.aspectRatio || '').trim().toLowerCase();
    const hasAr = ar && ar !== 'auto';
    if (!(hasW && hasH) && !hasAr) {
      clsMedia.push({
        tag: tagL,
        src: srcVal.slice(0, 48),
      });
    }
  }
  return {
    smallTargets: smallTargets.slice(0, 12),
    clsMedia: clsMedia.slice(0, 12),
  };
}"""


def evaluate_wcag22_dom_probe(
    probe: dict[str, Any] | None,
    html_label: str,
    *,
    focus_steps: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Convert Playwright WCAG22 DOM probe output (and optional focus steps) into findings."""
    findings: list[dict[str, Any]] = []
    data = probe or {}
    for tgt in data.get("smallTargets") or []:
        label = tgt.get("text") or tgt.get("tag") or "control"
        findings.append(_make_finding(
            rule="26",
            code="R26-TARGET-SIZE",
            severity="error",
            location=f"{html_label}<{tgt.get('tag', 'control')}>",
            evidence=f"交互控件「{label}」渲染尺寸 {tgt.get('w')}×{tgt.get('h')} CSS px < 24×24（违反 WCAG 2.2 SC 2.5.8）",
            fix="扩大控件点击区至至少 24×24 CSS px。",
            retest="重新运行 ui_audit.py --render 确认 R26-TARGET-SIZE 错误归零。",
        ))
    for media in data.get("clsMedia") or []:
        tag = media.get("tag", "img")
        findings.append(_make_finding(
            rule="28",
            code="R28-CLS-RISK",
            severity="error",
            location=f"{html_label}<{tag}>",
            evidence=f"<{tag}> 缺少 width+height 属性及计算样式 aspect-ratio，存在 CLS 风险",
            fix=f"为 <{tag}> 补充显式 width/height 属性或 CSS aspect-ratio。",
            retest="重新运行 ui_audit.py --render 确认 R28-CLS-RISK 错误归零。",
        ))
    for step in focus_steps or []:
        out_style = str(step.get("outlineStyle") or "none").lower()
        out_w_match = _LENGTH_PX_RE.search(str(step.get("outlineWidth") or "0px"))
        out_w = abs(float(out_w_match.group(1))) if out_w_match else 0.0
        has_shadow = _box_shadow_has_ring(str(step.get("boxShadow") or "none"), min_px=2.0)
        label = step.get("text") or step.get("id") or step.get("tag") or "control"
        if (out_style == "none" or out_w == 0.0) and not has_shadow:
            findings.append(_make_finding(
                rule="27",
                code="R27-FOCUS-APPEARANCE",
                severity="error",
                location=f"{html_label}@focus<{step.get('tag', 'control')}>",
                evidence=f"聚焦控件「{label}」DOM 轮廓缺失且无 ≥2px box-shadow 环（违反 WCAG 2.2 SC 2.4.11/2.4.13）",
                fix="为交互控件提供 ≥2px 高对比度 :focus-visible outline 或 box-shadow 焦点环。",
                retest="重新运行 ui_audit.py --focus-audit 确认 R27-FOCUS-APPEARANCE 错误归零。",
            ))
        elif 0.0 < out_w < 2.0 and not has_shadow:
            findings.append(_make_finding(
                rule="27",
                code="R27-FOCUS-APPEARANCE",
                severity="warning",
                location=f"{html_label}@focus<{step.get('tag', 'control')}>",
                evidence=f"聚焦控件「{label}」DOM 轮廓宽度 {out_w:g}px < 2px 且无 ≥2px box-shadow 替代",
                fix="将 :focus-visible outline-width 提升至 ≥2px。",
                retest="重新运行 ui_audit.py --focus-audit 确认焦点环宽度 ≥2px。",
            ))
    return findings
