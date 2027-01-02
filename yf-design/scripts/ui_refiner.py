"""yf-design v5.5.0 存量 AI 味网页/CSS 一键无损自动改版引擎（OKLCH 双模式令牌重构、320px 防溢出与对比看板闭环）。"""
from __future__ import annotations

import argparse
import html
from html.parser import HTMLParser
import importlib
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio
import palette


_LAZY_MODULES: dict[str, str] = {
    "ui_audit": "ui_audit",
    "ui_kit": "ui_kit",
    "_aria_sem": "_ui_audit.aria_semantics",
    "_diagnostics": "_diagnostics",
    "shutil": "shutil",
}


def __getattr__(name: str) -> Any:
    if name == "_REFINER_IDREF_ATTRS":
        val = _get_refiner_idref_attrs()
        globals()[name] = val
        return val
    mod_name = _LAZY_MODULES.get(name)
    if mod_name is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod = importlib.import_module(mod_name)
    globals()[name] = mod
    return mod


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(_LAZY_MODULES.keys()) | {"_REFINER_IDREF_ATTRS"})

MONO_REPLACEMENT = 'ui-monospace, "Cascadia Mono", Consolas, monospace'

_EXTRA_TAILWIND_HEXES: frozenset[str] = frozenset({
    "EF4444", "DC2626", "F87171", "B91C1C",
    "10B981", "059669", "22C55E", "16A34A",
    "F59E0B", "D97706", "EAB308", "CA8A04",
    "06B6D4", "0891B2", "EC4899", "DB2777",
})
_ALL_BANNED_HEXES: frozenset[str] = palette.TAILWIND_BANNED_HEXES | _EXTRA_TAILWIND_HEXES

_PAGE_BG_HEXES: frozenset[str] = frozenset({"F8FAFC", "F9FAFB"})
_SUB_SURFACE_HEXES: frozenset[str] = frozenset({"F1F5F9", "F3F4F6"})
_LIGHT_BG_HEXES: frozenset[str] = _PAGE_BG_HEXES | _SUB_SURFACE_HEXES
_BORDER_HEXES: frozenset[str] = frozenset({"E2E8F0", "E5E7EB", "CBD5E1", "D1D5DB"})
_MUTED_HEXES: frozenset[str] = frozenset({"94A3B8", "9CA3AF", "64748B", "6B7280"})
_SEC_HEXES: frozenset[str] = frozenset({"475569", "4B5563", "334155", "374151"})
_INK_HEXES: frozenset[str] = frozenset({"1E293B", "1F2937", "0F172A", "111827"})
_WARN_HEXES: frozenset[str] = frozenset({"EA580C", "FB923C", "F97316", "C2410C", "F59E0B", "D97706", "EAB308", "CA8A04"})
_FAIL_HEXES: frozenset[str] = frozenset({"EF4444", "DC2626", "F87171", "B91C1C"})
_PASS_HEXES: frozenset[str] = frozenset({"10B981", "059669", "22C55E", "16A34A"})
_ACCENT_HEXES: frozenset[str] = palette.AI_PURPLE_BLUE_HEXES | frozenset({"06B6D4", "0891B2", "EC4899", "DB2777"})

_HEX_TOKEN_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_GRADIENT_DECL_RE = re.compile(
    r"(background(?:-image)?)\s*:\s*((?:linear|radial|conic)-gradient\([^;{}]+\))",
    re.IGNORECASE,
)
_PSEUDO_MONO_RE = re.compile(r"['\"]?Bahnschrift['\"]?", re.IGNORECASE)
_EXTERNAL_CDN_LINK_RE = re.compile(
    r"<link\b[^>]*\bhref\s*=\s*['\"]https?://[^'\"]+['\"][^>]*/?>",
    re.IGNORECASE,
)
_EXTERNAL_CDN_SCRIPT_RE = re.compile(
    r"<script\b[^>]*\bsrc\s*=\s*['\"]https?://[^'\"]+['\"][^>]*>\s*</script>",
    re.IGNORECASE,
)
_STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style>)", re.IGNORECASE | re.DOTALL)
_INLINE_STYLE_RE = re.compile(r"""(\bstyle\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)
_TAG_WITH_INLINE_STYLE_RE = re.compile(
    r"""(<([a-zA-Z][\w-]*)\b[^>]*?\bstyle\s*=\s*)(["'])(.*?)\3""",
    re.IGNORECASE | re.DOTALL,
)
_SCRIPT_STYLE_OR_OPEN_TAG_RE = re.compile(
    r"(<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>)|(<[a-zA-Z][^>]*>)",
    re.IGNORECASE | re.DOTALL,
)
_POSITIVE_TABINDEX_RE = re.compile(
    r"""(\btabindex\s*=\s*)(["']?)(\+?0*[1-9]\d*)\2(?=[\s/>])""",
    re.IGNORECASE,
)
_TABLE_BLOCK_RE = re.compile(r"(<table\b[^>]*>.*?</table>)", re.IGNORECASE | re.DOTALL)
_HEADING_BTN_EMOJI_RE = re.compile(
    r"(<(?:h[1-6]|button)\b[^>]*>)(.*?)(</(?:h[1-6]|button)>)",
    re.IGNORECASE | re.DOTALL,
)
_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Lorem ipsum 占位文本", re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE)),
    ("TODO / FIXME / TBD 待补全标记", re.compile(r"\b(?:TODO|FIXME|TBD)\b")),
    ("DEMO 示例占位标记", re.compile(r"\bDEMO\b")),
)


def _get_placeholder_patterns() -> tuple[tuple[str, re.Pattern[str]], ...]:
    import ui_audit as _ua

    return _PLACEHOLDER_PATTERNS + (("AI 模板假名/假公司", _ua.CLICHE_NAME_RE),)


def _norm_hex(raw: str) -> str:
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def _map_hex_to_token(hex6: str, prop: str, *, is_heading: bool = False) -> str | None:
    p = prop.strip().lower()
    is_bg = p in {"background", "background-color"}
    is_border = "border" in p or "outline" in p
    is_color = p == "color"

    if hex6 in _ALL_BANNED_HEXES:
        if is_bg:
            if hex6 in _PAGE_BG_HEXES:
                return "var(--yf-bg)"
            if hex6 in _SUB_SURFACE_HEXES:
                return "var(--yf-surface-alt)"
            if hex6 in _BORDER_HEXES or hex6 in _MUTED_HEXES or hex6 in _SEC_HEXES or hex6 in _INK_HEXES:
                return "var(--yf-surface-alt)"
            if hex6 in _ACCENT_HEXES:
                return "var(--yf-accent-btn-bg)"
            if hex6 in _WARN_HEXES:
                return "var(--yf-warn-bg)"
            if hex6 in _FAIL_HEXES:
                return "var(--yf-fail-bg)"
            if hex6 in _PASS_HEXES:
                return "var(--yf-pass-bg)"
            return "var(--yf-surface-alt)"
        if is_border:
            if hex6 in _ACCENT_HEXES:
                return "var(--yf-accent-border)"
            return "var(--yf-border)"
        if is_color:
            if hex6 in _INK_HEXES:
                return "var(--yf-fg)"
            if is_heading and (hex6 in _MUTED_HEXES or hex6 in _BORDER_HEXES or hex6 in _LIGHT_BG_HEXES):
                return "var(--yf-fg)"
            if hex6 in _SEC_HEXES or hex6 in _BORDER_HEXES or hex6 in _LIGHT_BG_HEXES:
                return "var(--yf-fg-sec)"
            if hex6 in _MUTED_HEXES:
                return "var(--yf-fg-muted)"
            if hex6 in _ACCENT_HEXES:
                return "var(--yf-accent)"
            if hex6 in _WARN_HEXES:
                return "var(--yf-warn-fg)"
            if hex6 in _FAIL_HEXES:
                return "var(--yf-fail-fg)"
            if hex6 in _PASS_HEXES:
                return "var(--yf-pass-fg)"
            return "var(--yf-fg)"
        # Fallback for shorthand or other properties
        if hex6 in _LIGHT_BG_HEXES:
            return "var(--yf-bg)"
        if hex6 in _BORDER_HEXES:
            return "var(--yf-border)"
        if hex6 in _MUTED_HEXES:
            return "var(--yf-fg-muted)"
        if hex6 in _SEC_HEXES:
            return "var(--yf-fg-sec)"
        if hex6 in _INK_HEXES:
            return "var(--yf-fg)"
        if hex6 in _ACCENT_HEXES:
            return "var(--yf-accent)"
        if hex6 in _WARN_HEXES:
            return "var(--yf-warn-fg)"
        if hex6 in _FAIL_HEXES:
            return "var(--yf-fail-fg)"
        return "var(--yf-accent)"

    # Neutral generic hexes for dark-mode safety
    r, g, b = palette.parse_hex(hex6)
    is_neutral = max(r, g, b) - min(r, g, b) <= 14
    if is_neutral:
        lum = palette.relative_luminance((r, g, b))
        if is_bg:
            if lum >= 0.85:
                return "var(--yf-surface)"
            if lum >= 0.65:
                return "var(--yf-surface-alt)"
            if lum <= 0.15:
                return "var(--yf-surface-alt)"
        elif is_color:
            if is_heading:
                return "var(--yf-fg)"
            if lum <= 0.12:
                return "var(--yf-fg)"
            if lum <= 0.35 or lum >= 0.65:
                return "var(--yf-fg-sec)"
            return "var(--yf-fg-muted)"
        elif is_border:
            return "var(--yf-border)"

    return None


_SKIP_DIR_NAMES: frozenset[str] = frozenset({
    ".git",
    "node_modules",
    "__pycache__",
    ".yf-design-runtime",
})


def _ensure_focus_ring_contrast(
    ring_hex: str,
    bg_hex: str,
    surface_hex: str,
    fallback_fg: str,
    *,
    dark_bg: bool,
    min_wcag: float = 3.0,
) -> str:
    """确保焦点环颜色与页面背景及主表面的 WCAG 2.1 对比度均严格 >= 3.0:1（WCAG 2.2 R21）。"""
    cand = palette.format_hex(ring_hex)
    bg_rgb = palette.parse_hex(bg_hex)
    surf_rgb = palette.parse_hex(surface_hex)

    def _ok(hex_val: str) -> bool:
        rgb = palette.parse_hex(hex_val)
        return (
            palette.contrast_ratio(rgb, bg_rgb) >= min_wcag
            and palette.contrast_ratio(rgb, surf_rgb) >= min_wcag
        )

    if _ok(cand):
        return cand
    fb = palette.format_hex(fallback_fg)
    if _ok(fb):
        return fb
    adjusted = palette.ensure_apca_contrast(cand, bg_hex, dark_bg=dark_bg, min_lc=45.0, min_wcag=3.5)
    if _ok(adjusted):
        return adjusted
    return "#F8F8F8" if dark_bg else "#121212"


def _ensure_apca_bundle_vars(bundle: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """对浅/深双模式核心文字与按钮文字施加 APCA-W3 感知对比度护栏（正文 |Lc|>=75，辅文/按钮 |Lc|>=60）。"""
    lv = dict(bundle["light_vars"])
    dv = dict(bundle["dark_vars"])

    lv["--fg"] = palette.ensure_apca_contrast(lv["--fg"], lv["--bg"], dark_bg=False, min_lc=75.0, min_wcag=7.0)
    lv["--fg-sec"] = palette.ensure_apca_contrast(lv["--fg-sec"], lv["--bg"], dark_bg=False, min_lc=60.0, min_wcag=4.85)
    lv["--fg-muted"] = palette.ensure_apca_contrast(lv["--fg-muted"], lv["--bg"], dark_bg=False, min_lc=60.0, min_wcag=4.85)
    lv["--focus-ring"] = _ensure_focus_ring_contrast(
        lv.get("--focus-ring") or lv["--accent"], lv["--bg"], lv["--surface"], lv["--fg"], dark_bg=False
    )
    lv["--accent-btn-fg"] = palette.ensure_apca_contrast(
        lv["--accent-btn-fg"], lv["--accent-btn-bg"], dark_bg=True, min_lc=60.0, min_wcag=4.85
    )

    dv["--fg"] = palette.ensure_apca_contrast(dv["--fg"], dv["--bg"], dark_bg=True, min_lc=75.0, min_wcag=7.0)
    dv["--fg-sec"] = palette.ensure_apca_contrast(dv["--fg-sec"], dv["--bg"], dark_bg=True, min_lc=60.0, min_wcag=4.85)
    dv["--fg-muted"] = palette.ensure_apca_contrast(dv["--fg-muted"], dv["--bg"], dark_bg=True, min_lc=60.0, min_wcag=4.85)
    dv["--focus-ring"] = _ensure_focus_ring_contrast(
        dv.get("--focus-ring") or dv["--accent"], dv["--bg"], dv["--surface"], dv["--fg"], dark_bg=True
    )
    dv["--accent-btn-fg"] = palette.ensure_apca_contrast(
        dv["--accent-btn-fg"], dv["--accent-btn-bg"], dark_bg=False, min_lc=60.0, min_wcag=4.85
    )
    return lv, dv


def _build_refiner_tokens_css(bundle: dict[str, Any], *, include_html_guards: bool) -> str:
    lv, dv = _ensure_apca_bundle_vars(bundle)
    fonts = bundle["fonts"]

    def _yf_vars(v: dict[str, str], indent: str = "  ") -> str:
        pairs = (
            ("--yf-bg", v["--bg"]),
            ("--yf-surface", v["--surface"]),
            ("--yf-surface-alt", v["--surface-alt"]),
            ("--yf-fg", v["--fg"]),
            ("--yf-fg-sec", v["--fg-sec"]),
            ("--yf-fg-muted", v["--fg-muted"]),
            ("--yf-accent", v["--accent"]),
            ("--yf-accent-btn-bg", v["--accent-btn-bg"]),
            ("--yf-accent-btn-fg", v["--accent-btn-fg"]),
            ("--yf-accent-soft", v["--accent-soft"]),
            ("--yf-accent-soft-fg", v["--accent-soft-fg"]),
            ("--yf-accent-border", v["--accent-border"]),
            ("--yf-border", v["--border"]),
            ("--yf-border-strong", v["--border-strong"]),
            ("--yf-focus-ring", v["--focus-ring"]),
            ("--yf-pass-bg", v["--pass-bg"]),
            ("--yf-pass-fg", v["--pass-fg"]),
            ("--yf-warn-bg", v["--warn-bg"]),
            ("--yf-warn-fg", v["--warn-fg"]),
            ("--yf-fail-bg", v["--fail-bg"]),
            ("--yf-fail-fg", v["--fail-fg"]),
        )
        return "\n".join(f"{indent}{k}: {val};" for k, val in pairs)

    css = (
        "/* yf-refiner OKLCH dual-mode semantic tokens & WCAG 2.2 accessibility guards */\n"
        ":root {\n"
        "  color-scheme: light dark;\n"
        f"{_yf_vars(lv)}\n"
        f"  --yf-font-display: {fonts['display']};\n"
        f"  --yf-font-body: {fonts['sans']};\n"
        f"  --yf-font-mono: {MONO_REPLACEMENT};\n"
        "}\n\n"
        "@media (prefers-color-scheme: dark) {\n"
        "  :root:not([data-theme=\"light\"]) {\n"
        "    color-scheme: dark;\n"
        f"{_yf_vars(dv, indent='    ')}\n"
        "  }\n"
        "}\n\n"
        ":root[data-theme=\"dark\"] {\n"
        "  color-scheme: dark;\n"
        f"{_yf_vars(dv)}\n"
        "}\n\n"
        ":root[data-theme=\"light\"] {\n"
        "  color-scheme: light;\n"
        f"{_yf_vars(lv)}\n"
        "}\n\n"
    )

    css += "button, [role=\"button\"], input[type=\"button\"], input[type=\"submit\"], input[type=\"reset\"], select { min-width: 24px; min-height: 24px; }\n\n"

    if include_html_guards:
        css += (
            "*, *::before, *::after { box-sizing: border-box; }\n"
            "html, body { max-width: 100%; overflow-x: clip; }\n"
            "body {\n"
            "  margin: 0;\n"
            "  background: var(--yf-bg);\n"
            "  color: var(--yf-fg);\n"
            "  font-family: var(--yf-font-body);\n"
            "  font-size: 16px;\n"
            "  line-height: 1.55;\n"
            "  overflow-wrap: anywhere;\n"
            "}\n"
            "img, svg, video { max-width: 100%; height: auto; }\n"
            "h1, h2, h3, h4, h5, h6 {\n"
            "  font-family: var(--yf-font-display);\n"
            "  color: var(--yf-fg);\n"
            "  line-height: 1.25;\n"
            "  text-wrap: balance;\n"
            "}\n"
            "p, li, dd, dt { color: var(--yf-fg-sec); }\n"
            "a { color: var(--yf-accent); text-decoration: underline; text-underline-offset: 3px; }\n"
            "button, button[class], a.btn, .btn, [class*=\"btn-\"], input, select, textarea {\n"
            "  min-height: 36px;\n"
            "  min-width: 36px;\n"
            "  font-family: inherit;\n"
            "}\n"
            "button, button[class], a.btn, .btn, [class*=\"btn-\"] {\n"
            "  background: var(--yf-accent-btn-bg);\n"
            "  color: var(--yf-accent-btn-fg);\n"
            "  border: 1px solid var(--yf-accent-btn-bg);\n"
            "  border-radius: 10px;\n"
            "  padding: 8px 16px;\n"
            "  font-size: max(0.875rem, 14px);\n"
            "  font-weight: 600;\n"
            "  line-height: 1.35;\n"
            "  cursor: pointer;\n"
            "  text-decoration: none;\n"
            "}\n"
            "input, select, textarea {\n"
            "  background: var(--yf-surface);\n"
            "  color: var(--yf-fg);\n"
            "  border: 1px solid var(--yf-border-strong);\n"
            "  border-radius: 8px;\n"
            "  padding: 8px 12px;\n"
            "  max-width: 100%;\n"
            "}\n"
            ".yf-table-wrap {\n"
            "  margin-top: 12px;\n"
            "  width: 100%;\n"
            "  max-width: 100%;\n"
            "  overflow-x: auto;\n"
            "  -webkit-overflow-scrolling: touch;\n"
            "  border: 1px solid var(--yf-border);\n"
            "  border-radius: 10px;\n"
            "  background: var(--yf-surface);\n"
            "}\n"
            ".yf-table-wrap table {\n"
            "  margin: 0;\n"
            "  min-width: 620px;\n"
            "  width: 100%;\n"
            "  border-collapse: collapse;\n"
            "  font-variant-numeric: tabular-nums;\n"
            "}\n"
            ".yf-table-wrap th, .yf-table-wrap td {\n"
            "  padding: 10px 14px;\n"
            "  text-align: left;\n"
            "  border-bottom: 1px solid var(--yf-border);\n"
            "  color: var(--yf-fg);\n"
            "  font-variant-numeric: tabular-nums;\n"
            "  word-break: keep-all;\n"
            "}\n"
            ".yf-table-wrap th {\n"
            "  background: var(--yf-surface-alt);\n"
            "  font-weight: 600;\n"
            "  white-space: nowrap;\n"
            "}\n"
            ".yf-table-wrap tbody tr:last-child td {\n"
            "  border-bottom: none;\n"
            "}\n"
            "code, pre, kbd, samp, .num, .metric, .kpi-value {\n"
            "  font-family: var(--yf-font-mono);\n"
            "  font-variant-numeric: tabular-nums;\n"
            "}\n"
            ".num, .metric, .kpi-value {\n"
            "  white-space: nowrap;\n"
            "  overflow-wrap: normal;\n"
            "}\n"
            "@media (max-width: 640px) {\n"
            "  .card-grid, [class*=\"grid\"] {\n"
            "    grid-template-columns: 1fr !important;\n"
            "  }\n"
            "  .hero, .main {\n"
            "    padding-left: 16px;\n"
            "    padding-right: 16px;\n"
            "  }\n"
            "}\n"
        )

    css += (
        ":focus-visible {\n"
        "  outline: 2px solid var(--yf-focus-ring);\n"
        "  outline-offset: 2px;\n"
        "}\n"
        "html {\n"
        "  scroll-padding-top: max(var(--yf-sticky-offset, 96px), 96px);\n"
        "  scroll-padding-bottom: 64px;\n"
        "}\n"
        "a, button, input, select, textarea, summary, [tabindex] {\n"
        "  outline-color: var(--yf-focus-ring);\n"
        "  scroll-margin-top: max(var(--yf-sticky-offset, 96px), 96px);\n"
        "  scroll-margin-bottom: 64px;\n"
        "}\n"
        ":where(a, button, input, select, textarea, summary, [tabindex]):focus-visible {\n"
        "  outline: 2px solid var(--yf-focus-ring) !important;\n"
        "  outline-offset: 2px !important;\n"
        "}\n"
        "@media (forced-colors: active) {\n"
        "  button, [role=\"button\"], a.btn, a[class*=\"btn\"], input, select, textarea, summary, [tabindex] {\n"
        "    border: 1.5px solid ButtonText !important;\n"
        "  }\n"
        "  :where(a, button, input, select, textarea, summary, [tabindex]):focus-visible {\n"
        "    outline: 3px solid Highlight !important;\n"
        "    outline-offset: 2px !important;\n"
        "  }\n"
        "}\n"
        "@media (prefers-reduced-motion: reduce) {\n"
        "  *, *::before, *::after {\n"
        "    animation-duration: 0.01ms !important;\n"
        "    animation-iteration-count: 1 !important;\n"
        "    transition-duration: 0.01ms !important;\n"
        "    scroll-behavior: auto !important;\n"
        "  }\n"
        "}\n"
    )
    return css


def _find_low_opacity_keyframes(css_text: str) -> set[str]:
    """扫描 @keyframes 块，识别会令元素透明度跌破 0.9 的装饰性闪烁动画名称。"""
    low_names: set[str] = set()
    for m in re.finditer(r"@(?:-webkit-)?keyframes\s+([a-zA-Z0-9_-]+)\s*\{", css_text, re.IGNORECASE):
        name = m.group(1).lower()
        idx = m.end()
        depth = 1
        while idx < len(css_text) and depth > 0:
            ch = css_text[idx]
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
            idx += 1
        block = css_text[m.end():idx - 1]
        for op_m in re.finditer(r"\bopacity\s*:\s*([0-9]*\.?[0-9]+)", block, re.IGNORECASE):
            try:
                if float(op_m.group(1)) < 0.9:
                    low_names.add(name)
                    break
            except ValueError:
                continue
    return low_names


def _transform_declarations(
    decl_text: str,
    *,
    selector: str,
    stats: dict[str, int],
    low_opacity_keyframes: set[str] | None = None,
    in_print_media: bool = False,
) -> str:
    sel_lower = selector.lower()
    is_root_body = bool(re.search(r"(?:^|[,\s>])(?:body|html)(?:$|[,\s.#:\[])", sel_lower))
    is_interactive = bool(re.search(r"(?:^|[,\s>])(?:button|a|\.btn|input|select)(?:$|[,\s.#:\[])", sel_lower))
    is_heading = bool(re.search(
        r"(?:^|[,\s>+~])(?:h[1-4]|(?:\.|#)(?:hero|banner|title|heading|headline)[\w-]*)(?:$|[,\s.#:\[])",
        sel_lower,
    ))
    is_spinner = bool(re.search(r"(?:spinner|loader|loading-icon|spin-icon)", sel_lower))
    is_table_inner = "table-wrap" in sel_lower
    is_top_bar = bool(re.search(r"(?:^|[,\s>+~])(?:header|nav)(?:$|[,\s.#:\[])", sel_lower)) and not bool(
        re.search(r"(?:dialog|modal|drawer|toast|tooltip|overlay|backdrop|popover|lightbox|menu-panel)", sel_lower)
    )
    has_fixed_pos = bool(re.search(r"\bposition\s*:\s*fixed\b", decl_text, re.IGNORECASE))
    has_top_zero = bool(re.search(r"(?<![-\w])top\s*:\s*0(?:px|rem|em|%)?(?:\s*!important)?(?:\s*;|\s*$)", decl_text, re.IGNORECASE))
    downgrade_fixed_topbar = is_top_bar and has_fixed_pos and has_top_zero
    has_box_shadow = False
    for _p in decl_text.split(";"):
        if ":" in _p:
            _k, _v = _p.split(":", 1)
            if _k.strip().lower() == "box-shadow" and not re.fullmatch(
                r"(?:none|0(?:px)?)(?:\s*!important)?", _v.strip(), re.IGNORECASE
            ):
                has_box_shadow = True
                break
    seen_z_index = False
    low_kf = low_opacity_keyframes or set()

    # Split declarations by semicolon cleanly
    raw_parts = decl_text.split(";")
    out_parts: list[str] = []
    bg_kind: str | None = None  # "accent" | "surface" | "warn" | "fail" | "pass"
    seen_color_idx: int | None = None

    for part in raw_parts:
        stripped = part.strip()
        if not stripped:
            continue
        if ":" not in stripped:
            out_parts.append(part)
            continue
        prop_raw, val_raw = stripped.split(":", 1)
        prop = prop_raw.strip()
        prop_l = prop.lower()
        val = val_raw.strip()

        # 1. Remove cheap AI purple-blue / Tailwind gradients
        if prop_l in {"background", "background-image"} and re.search(r"(?:linear|radial|conic)-gradient\(", val, re.IGNORECASE):
            grad_hexes = [_norm_hex(m.group(1)) for m in _HEX_TOKEN_RE.finditer(val)]
            has_banned = any(h in _ALL_BANNED_HEXES for h in grad_hexes)
            if has_banned or re.search(r"purple|indigo|violet|blue", val, re.IGNORECASE):
                prop = "background"
                val = "var(--yf-surface-alt)"
                bg_kind = "surface"
                stats["gradients_replaced"] += 1

        # 2. Replace pseudo-monospace font Bahnschrift
        if "font" in prop_l and _PSEUDO_MONO_RE.search(val):
            val = _PSEUDO_MONO_RE.sub(MONO_REPLACEMENT, val)
            stats["pseudo_mono_fixed"] += 1

        # 2.5 Replace transition: all / transition-property: all (R30)
        if prop_l == "transition" and re.match(r"^all\b", val, re.IGNORECASE):
            rest = re.sub(r"^all\b", "", val, count=1, flags=re.IGNORECASE).strip()
            val = ", ".join(f"{p} {rest}".strip() for p in ("transform", "opacity", "background-color", "border-color", "color"))
            stats["r30_transition_all_fixed"] = stats.get("r30_transition_all_fixed", 0) + 1
        elif prop_l == "transition-property" and re.fullmatch(r"all(?:\s*!important)?", val, re.IGNORECASE):
            val = "transform, opacity, background-color, border-color, color"
            stats["r30_transition_all_fixed"] = stats.get("r30_transition_all_fixed", 0) + 1

        # 3. Replace outline: none / 0 / outline-style: none + R22 fixed topbar downgrade
        if downgrade_fixed_topbar and prop_l == "position" and re.fullmatch(r"fixed(?:\s*!important)?", val, re.IGNORECASE):
            prop = "position"
            val = "sticky"
            stats["sticky_focus_guard_added"] = stats.get("sticky_focus_guard_added", 0) + 1
        if prop_l == "z-index":
            seen_z_index = True
        is_focus_sel = ":focus" in sel_lower
        if prop_l == "outline-style" and re.fullmatch(r"none(?:\s*!important)?", val, re.IGNORECASE):
            if has_box_shadow:
                out_parts.append(f" {prop}: {val}")
                continue
            if is_focus_sel:
                out_parts.append(" outline: 2px solid var(--yf-focus-ring); outline-offset: 2px")
                stats["focus_restored"] += 1
                stats["r27_focus_appearance_fixed"] = stats.get("r27_focus_appearance_fixed", 0) + 1
                continue
            prop = "outline-offset"
            val = "2px"
            stats["focus_restored"] += 1
        elif prop_l == "outline" and re.fullmatch(r"(?:none|0(?:px)?)(?:\s*!important)?", val, re.IGNORECASE):
            if has_box_shadow:
                out_parts.append(f" {prop}: {val}")
                continue
            if is_focus_sel:
                out_parts.append(" outline: 2px solid var(--yf-focus-ring); outline-offset: 2px")
                stats["focus_restored"] += 1
                stats["r27_focus_appearance_fixed"] = stats.get("r27_focus_appearance_fixed", 0) + 1
                continue
            prop = "outline-offset"
            val = "2px"
            stats["focus_restored"] += 1
        elif prop_l == "outline" and re.search(r"(?<![.\d])(?:0\.\d+|1(?:\.\d+)?)px\b", val, re.IGNORECASE):
            val = re.sub(r"(?<![.\d])(?:0\.\d+|1(?:\.\d+)?)px\b", "2px", val, count=1, flags=re.IGNORECASE)
            stats["r27_focus_appearance_fixed"] = stats.get("r27_focus_appearance_fixed", 0) + 1
        elif prop_l == "outline-width" and re.fullmatch(r"(?:0\.\d+|1(?:\.\d+)?)px(?:\s*!important)?", val, re.IGNORECASE):
            val = re.sub(r"(?:0\.\d+|1(?:\.\d+)?)px\b", "2px", val, count=1, flags=re.IGNORECASE)
            stats["r27_focus_appearance_fixed"] = stats.get("r27_focus_appearance_fixed", 0) + 1

        # 3b. Neutralize decorative infinite / low-opacity flicker animations on non-spinner containers
        if not is_spinner and prop_l in {"animation", "animation-name"}:
            val_l = val.lower()
            has_infinite = bool(re.search(r"\binfinite\b", val_l))
            has_low_kf = any(re.search(rf"\b{re.escape(kf)}\b", val_l) for kf in low_kf)
            has_flicker_name = bool(re.search(r"\b(?:pulse|glow|blink|flash|flicker)[a-z0-9_-]*\b", val_l))
            if has_infinite or has_low_kf or has_flicker_name:
                prop = "animation"
                val = "none"
                stats["flicker_animations_neutralized"] = stats.get("flicker_animations_neutralized", 0) + 1

        # 4. Enforce >= 16px on body/html, >= 14px on interactive controls, >= 14px on R30 body micro-text, and >= 12px elsewhere
        if prop_l == "font-size":
            m_fs = re.fullmatch(r"(\d+(?:\.\d+)?)px", val, re.IGNORECASE)
            if m_fs:
                px = float(m_fs.group(1))
                is_r30_body_sel = (not in_print_media) and _is_r30_body_micro_selector(selector)
                if is_root_body and px < 16.0:
                    if 0.0 < px < 13.0 and is_r30_body_sel:
                        stats["r30_micro_text_fixed"] = stats.get("r30_micro_text_fixed", 0) + 1
                    val = "16px"
                    stats["font_sizes_fixed"] += 1
                elif is_interactive and px < 14.0:
                    val = "14px"
                    stats["font_sizes_fixed"] += 1
                elif is_r30_body_sel and 0.0 < px < 13.0:
                    val = "14px"
                    stats["font_sizes_fixed"] += 1
                    stats["r30_micro_text_fixed"] = stats.get("r30_micro_text_fixed", 0) + 1
                elif not is_root_body and px < 12.0:
                    val = "14px"
                    stats["font_sizes_fixed"] += 1

        # 4b. Convert fixed multi-column grids to responsive auto-fit so 320px cards never crush into 1-char columns
        if prop_l == "grid-template-columns":
            if re.fullmatch(r"repeat\(\s*(?:[2-9]|\d{2,})\s*,\s*1fr\s*\)", val, re.IGNORECASE):
                val = "repeat(auto-fit, minmax(min(100%, 220px), 1fr))"
                stats["fixed_widths_fixed"] += 1

        # 5. Enforce >= 36px touch targets on interactive selectors
        if is_interactive and prop_l in {"width", "height"}:
            m_sz = re.fullmatch(r"(\d+(?:\.\d+)?)px", val, re.IGNORECASE)
            if m_sz and 0 < float(m_sz.group(1)) < 24.0:
                prop = f"min-{prop_l}"
                val = "36px"
                stats["touch_targets_fixed"] += 1

        # 6. Prevent 320px horizontal overflow from hardcoded fixed wide widths
        if not is_table_inner and prop_l in {"width", "min-width"}:
            m_w = re.fullmatch(r"(\d+(?:\.\d+)?)px", val, re.IGNORECASE)
            if m_w and float(m_w.group(1)) > 300.0:
                px_str = m_w.group(1)
                if prop_l == "width":
                    val = f"min(100%, {px_str}px); max-width: 100%"
                else:
                    val = "0; max-width: 100%"
                stats["fixed_widths_fixed"] += 1

        # 7. Map Tailwind banned & generic neutral hexes to OKLCH tokens
        def _repl_hex(m: re.Match[str]) -> str:
            h6 = _norm_hex(m.group(1))
            tok = _map_hex_to_token(h6, prop_l, is_heading=is_heading)
            if tok is not None:
                if h6 in _ALL_BANNED_HEXES:
                    stats["tailwind_hexes_replaced"] += 1
                else:
                    stats["neutral_hexes_normalized"] += 1
                return tok
            return m.group(0)

        if "#" in val:
            val = _HEX_TOKEN_RE.sub(_repl_hex, val)

        # Map Tailwind/neutral rgb()/rgba() backgrounds to OKLCH tokens for dark-mode & R21 focus-ring contrast safety
        if prop_l in {"background", "background-color"}:
            m_rgb = re.fullmatch(
                r"rgba?\(\s*(\d{1,3})\s*,\s*(\d{1,3})\s*,\s*(\d{1,3})(?:\s*,\s*([0-9.]+))?\s*\)",
                val,
                re.IGNORECASE,
            )
            if m_rgb:
                rr, gg, bb = (min(255, int(m_rgb.group(i))) for i in (1, 2, 3))
                aa = float(m_rgb.group(4)) if m_rgb.group(4) is not None else 1.0
                if aa >= 0.05:
                    rgb_hex = f"{rr:02X}{gg:02X}{bb:02X}"
                    tok = _map_hex_to_token(rgb_hex, prop_l, is_heading=is_heading)
                    if tok is not None:
                        val = tok
                        if rgb_hex in _ALL_BANNED_HEXES:
                            stats["tailwind_hexes_replaced"] += 1
                        else:
                            stats["neutral_hexes_normalized"] += 1

        # Named white/black keywords on color/background for dark-mode safety
        if prop_l in {"background", "background-color"} and val.lower() in {"white", "snow", "whitesmoke", "ivory"}:
            val = "var(--yf-surface)"
            stats["neutral_hexes_normalized"] += 1
        elif prop_l in {"background", "background-color"} and val.lower() in {"black"}:
            val = "var(--yf-surface-alt)"
            stats["neutral_hexes_normalized"] += 1
        elif prop_l == "color" and val.lower() in {"white", "black", "gray", "grey", "silver"}:
            val = "var(--yf-fg)"
            stats["neutral_hexes_normalized"] += 1

        # Track semantic background kind in this block to keep paired color high-contrast
        if prop_l in {"background", "background-color"}:
            if "var(--yf-accent-btn-bg)" in val:
                bg_kind = "accent"
            elif "var(--yf-warn-bg)" in val:
                bg_kind = "warn"
            elif "var(--yf-fail-bg)" in val:
                bg_kind = "fail"
            elif "var(--yf-pass-bg)" in val:
                bg_kind = "pass"
            elif "var(--yf-surface" in val or "var(--yf-bg)" in val:
                bg_kind = "surface"

        if prop_l == "color":
            seen_color_idx = len(out_parts)

        out_parts.append(f" {prop}: {val}")

    # Harmonize paired foreground color with rewritten semantic background
    if bg_kind == "accent":
        if seen_color_idx is not None:
            out_parts[seen_color_idx] = " color: var(--yf-accent-btn-fg)"
        else:
            out_parts.append(" color: var(--yf-accent-btn-fg)")
    elif bg_kind == "warn":
        if seen_color_idx is not None:
            out_parts[seen_color_idx] = " color: var(--yf-warn-fg)"
    elif bg_kind == "fail":
        if seen_color_idx is not None:
            out_parts[seen_color_idx] = " color: var(--yf-fail-fg)"
    elif bg_kind == "pass":
        if seen_color_idx is not None:
            out_parts[seen_color_idx] = " color: var(--yf-pass-fg)"
    elif bg_kind == "surface" and seen_color_idx is not None:
        cur_col = out_parts[seen_color_idx].lower()
        if "var(--yf-fg-muted)" in cur_col or "var(--yf-accent-btn-fg)" in cur_col:
            out_parts[seen_color_idx] = " color: var(--yf-fg)"
    elif is_heading and seen_color_idx is not None:
        cur_col = out_parts[seen_color_idx].lower()
        if "var(--yf-fg-muted)" in cur_col:
            out_parts[seen_color_idx] = " color: var(--yf-fg)"

    if downgrade_fixed_topbar and not seen_z_index:
        out_parts.append(" z-index: 40")
    joined = ";".join(out_parts)
    if joined and not joined.endswith(";"):
        joined += ";"

    # Final safety guard against any remaining static low-contrast hex-hex pair in the block
    fg_m = re.search(r"(?<![-\w])color\s*:\s*(#[0-9a-fA-F]{3,6})\b", joined, re.IGNORECASE)
    bg_m = re.search(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6})\b", joined, re.IGNORECASE)
    if fg_m and bg_m:
        ratio = palette.contrast_ratio(palette.parse_hex(fg_m.group(1)), palette.parse_hex(bg_m.group(1)))
        if ratio < 4.5:
            joined = re.sub(
                r"(?<![-\w])color\s*:\s*#[0-9a-fA-F]{3,6}\b",
                "color: var(--yf-fg)",
                joined,
                flags=re.IGNORECASE,
            )
            joined = re.sub(
                r"background(?:-color)?\s*:\s*#[0-9a-fA-F]{3,6}\b",
                "background: var(--yf-surface)",
                joined,
                flags=re.IGNORECASE,
            )
            stats["contrast_pairs_fixed"] += 1

    return joined


_R30_BODY_MICRO_SEL_RE = re.compile(
    r"^(?:body|p|li|td|th|main|article|\.body|\.lead)(?::(?!:)[A-Za-z-]+(?:\([^)]*\))?)?$",
    re.IGNORECASE,
)
_R30_MICRO_EXCLUDE_RE = re.compile(
    r"(?:sub|sup|badge|tag|pill|chip|eyebrow|kicker|caption|footnote|kbd|code|small|meta|tooltip|micro|mini|axis|tick|legend|watermark)",
    re.IGNORECASE,
)
_R30_MEDIA_PRINT_START_RE = re.compile(r"@media\s+[^{]*\bprint\b[^{]*\{", re.IGNORECASE)
_R30_TRANSITION_ALL_CLASS_ATTR_RE = re.compile(r"""(\bclass\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)
_R29_BLOCKED_PASTE_ATTR_RE = re.compile(
    r"""\s+\bonpaste\s*=\s*(?:"[^"]*(?:return\s+false|preventDefault\s*\()[^"]*"|'[^']*(?:return\s+false|preventDefault\s*\()[^']*'|[^\s>]*(?:return\s+false|preventDefault\s*\()[^\s>]*)""",
    re.IGNORECASE,
)
_R29_HTML_OPEN_RE = re.compile(r"<html\b([^>]*)>", re.IGNORECASE)
_R29_LANG_ATTR_RE = re.compile(r"""\blang\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""", re.IGNORECASE)
_R29_HEAD_OPEN_RE = re.compile(r"<head\b[^>]*>", re.IGNORECASE)
_R29_TITLE_RE = re.compile(r"<title\b[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_R29_H1_RE = re.compile(r"<h1\b[^>]*>(.*?)</h1>", re.IGNORECASE | re.DOTALL)
_R29_META_VIEWPORT_RE = re.compile(r"""<meta\b[^>]*\bname\s*=\s*["']?viewport["']?[^>]*>""", re.IGNORECASE)
_R29_CONTENT_ATTR_RE = re.compile(r"""(\bcontent\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)
_R29_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _is_r30_body_micro_selector(selector: str) -> bool:
    for raw_sel in selector.split(","):
        sel = raw_sel.strip()
        if not sel or _R30_MICRO_EXCLUDE_RE.search(sel):
            continue
        last_part = re.split(r"[\s>+~]+", sel)[-1].strip()
        if _R30_BODY_MICRO_SEL_RE.match(last_part):
            return True
    return False


def _print_media_ranges(css_text: str) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    n = len(css_text)
    for m in _R30_MEDIA_PRINT_START_RE.finditer(css_text):
        depth = 1
        i = m.end()
        while i < n and depth > 0:
            if css_text[i] == "{":
                depth += 1
            elif css_text[i] == "}":
                depth -= 1
            i += 1
        ranges.append((m.start(), i))
    return ranges


def _transform_css(css_text: str, stats: dict[str, int]) -> str:
    """对整段 CSS 按规则块执行确定性反 AI 味与无障碍重构。"""
    low_opacity_kf = _find_low_opacity_keyframes(css_text)
    print_ranges = _print_media_ranges(css_text)

    def _in_print(pos: int) -> bool:
        return any(s <= pos < e for s, e in print_ranges)

    def _repl_block(m: re.Match[str]) -> str:
        selector = m.group(1)
        body = m.group(2)
        if "{" in body or "}" in body:
            return m.group(0)
        new_body = _transform_declarations(
            body,
            selector=selector,
            stats=stats,
            low_opacity_keyframes=low_opacity_kf,
            in_print_media=_in_print(m.start()),
        )
        return f"{selector}{{{new_body}}}"

    return re.sub(r"([^{}@;]+)\{([^{}]*)\}", _repl_block, css_text)


_R26_INTERACTIVE_TAG_RE = re.compile(r"^<\s*(button|input|select|textarea|a)\b", re.IGNORECASE)
_R26_ROLE_BUTTON_RE = re.compile(r"""\brole\s*=\s*(["'])\s*button\s*\1""", re.IGNORECASE)
_R26_INPUT_HIDDEN_RE = re.compile(r"""\btype\s*=\s*(["'])\s*hidden\s*\1""", re.IGNORECASE)
_R26_INLINE_STYLE_RE = re.compile(r"""(\bstyle\s*=\s*)(["'])(.*?)\2""", re.IGNORECASE | re.DOTALL)
_R26_DIM_LT24_RE = re.compile(r"(?<![-\w])(width|height)\s*:\s*(\d+(?:\.\d+)?)px\b", re.IGNORECASE)
_R28_MEDIA_TAG_RE = re.compile(r"^<\s*(img|video|iframe)\b", re.IGNORECASE)
_R28_ATTR_WIDTH_RE = re.compile(r"""(?<![-\w])width\s*=\s*(?:"[^"]+"|'[^']+'|[^\s>]+)""", re.IGNORECASE)
_R28_ATTR_HEIGHT_RE = re.compile(r"""(?<![-\w])height\s*=\s*(?:"[^"]+"|'[^']+'|[^\s>]+)""", re.IGNORECASE)
_R28_ASPECT_RATIO_RE = re.compile(r"\baspect-ratio\s*:", re.IGNORECASE)
_R28_FONT_FACE_RE = re.compile(r"(@font-face\s*\{)([^{}]*)(\})", re.IGNORECASE)
_R28_FONT_DISPLAY_RE = re.compile(r"\bfont-display\s*:", re.IGNORECASE)


def _fix_r26_target_size(html_text: str, stats: dict[str, int]) -> str:
    """R26: 将交互控件内联样式中显式小于 24px 的 width/height 钳制为 24px。"""
    def _repl_tag(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            return m.group(1)
        open_tag = m.group(2)
        m_tag = _R26_INTERACTIVE_TAG_RE.match(open_tag)
        is_interactive_tag = bool(m_tag) and not (
            m_tag.group(1).lower() == "input" and _R26_INPUT_HIDDEN_RE.search(open_tag)
        )
        if not (is_interactive_tag or _R26_ROLE_BUTTON_RE.search(open_tag)):
            return open_tag

        def _repl_style(sm: re.Match[str]) -> str:
            prefix, quote, style_val = sm.group(1), sm.group(2), sm.group(3)

            def _clamp_dim(dm: re.Match[str]) -> str:
                prop, px_s = dm.group(1), dm.group(2)
                if 0 < float(px_s) < 24.0:
                    stats["r26_target_size_fixed"] = stats.get("r26_target_size_fixed", 0) + 1
                    return f"{prop}: 24px"
                return dm.group(0)

            return f"{prefix}{quote}{_R26_DIM_LT24_RE.sub(_clamp_dim, style_val)}{quote}"

        return _R26_INLINE_STYLE_RE.sub(_repl_style, open_tag)

    return _SCRIPT_STYLE_OR_OPEN_TAG_RE.sub(_repl_tag, html_text)


def _fix_r28_cls_risk(text: str, stats: dict[str, int], *, is_css: bool = False) -> str:
    """R28: 为缺失 width+height 且无 aspect-ratio 的媒体标签补充 aspect-ratio:16/9，为缺失 font-display 的 @font-face 注入 font-display: swap;。"""
    def _patch_font_face_css(css_str: str) -> str:
        def _repl_ff(fm: re.Match[str]) -> str:
            body = fm.group(2)
            if _R28_FONT_DISPLAY_RE.search(body):
                return fm.group(0)
            stats["r28_cls_risk_fixed"] = stats.get("r28_cls_risk_fixed", 0) + 1
            stripped = body.rstrip()
            if stripped and not stripped.endswith(";"):
                body = f"{stripped}; font-display: swap; "
            elif stripped:
                body = f"{stripped} font-display: swap; "
            else:
                body = " font-display: swap; "
            return f"{fm.group(1)}{body}{fm.group(3)}"

        return _R28_FONT_FACE_RE.sub(_repl_ff, css_str)

    if is_css:
        return _patch_font_face_css(text)

    def _repl_html(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            block = m.group(1)
            if block.lower().startswith("<style"):
                return _patch_font_face_css(block)
            return block
        open_tag = m.group(2)
        if not _R28_MEDIA_TAG_RE.match(open_tag):
            return open_tag
        has_wh = bool(_R28_ATTR_WIDTH_RE.search(open_tag) and _R28_ATTR_HEIGHT_RE.search(open_tag))
        sm = _R26_INLINE_STYLE_RE.search(open_tag)
        has_ar = bool(sm and _R28_ASPECT_RATIO_RE.search(sm.group(3)))
        if has_wh or has_ar:
            return open_tag
        stats["r28_cls_risk_fixed"] = stats.get("r28_cls_risk_fixed", 0) + 1
        if sm:
            prefix, quote, style_val = sm.group(1), sm.group(2), sm.group(3).strip()
            sep = " " if (style_val and style_val.endswith(";")) else ("; " if style_val else "")
            new_style = f"{prefix}{quote}{style_val}{sep}aspect-ratio:16/9;{quote}"
            return open_tag[:sm.start()] + new_style + open_tag[sm.end():]
        if open_tag.endswith("/>"):
            return open_tag[:-2].rstrip() + ' style="aspect-ratio:16/9;" />'
        return open_tag[:-1].rstrip() + ' style="aspect-ratio:16/9;">'

    return _SCRIPT_STYLE_OR_OPEN_TAG_RE.sub(_repl_html, text)


def _fix_r29_doc_a11y(html_text: str, stats: dict[str, int]) -> str:
    """R29: 完整 HTML 文档基础无障碍自愈（lang / title / viewport 缩放锁 / 阻断性 onpaste）。"""
    # Always strip blocking onpaste handlers even in snippets
    def _strip_onpaste_tag(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            return m.group(1)
        open_tag = m.group(2)
        new_tag, n_removed = _R29_BLOCKED_PASTE_ATTR_RE.subn("", open_tag)
        if n_removed:
            stats["r29_doc_a11y_fixed"] = stats.get("r29_doc_a11y_fixed", 0) + n_removed
        return new_tag

    text = _SCRIPT_STYLE_OR_OPEN_TAG_RE.sub(_strip_onpaste_tag, html_text)

    # Full-document checks apply ONLY when <html> exists (never pollute partial fragments)
    if not _R29_HTML_OPEN_RE.search(text):
        return text

    # 1. Ensure non-empty lang attribute on <html>
    def _fix_html_lang(m: re.Match[str]) -> str:
        attrs = m.group(1)
        m_lang = _R29_LANG_ATTR_RE.search(attrs)
        if m_lang:
            existing = next((g for g in m_lang.groups() if g is not None), "").strip()
            if existing:
                return m.group(0)
            lang_val = "zh-CN" if _R29_CJK_RE.search(text) else "en"
            stats["r29_doc_a11y_fixed"] = stats.get("r29_doc_a11y_fixed", 0) + 1
            return f'<html{attrs[:m_lang.start()]}lang="{lang_val}"{attrs[m_lang.end():]}>'
        lang_val = "zh-CN" if _R29_CJK_RE.search(text) else "en"
        stats["r29_doc_a11y_fixed"] = stats.get("r29_doc_a11y_fixed", 0) + 1
        return f'<html lang="{lang_val}"{attrs}>'

    text = _R29_HTML_OPEN_RE.sub(_fix_html_lang, text, count=1)

    # 2. Ensure non-empty <title> inside <head> when <head> exists
    if _R29_HEAD_OPEN_RE.search(text):
        m_title = _R29_TITLE_RE.search(text)
        has_nonempty_title = bool(m_title and re.sub(r"\s+", " ", m_title.group(1)).strip())
        if not has_nonempty_title:
            m_h1 = _R29_H1_RE.search(text)
            h1_text = ""
            if m_h1:
                h1_text = re.sub(r"<[^>]+>", "", m_h1.group(1))
                h1_text = re.sub(r"\s+", " ", h1_text).strip()
            title_val = h1_text or "页面文档"
            if m_title:
                text = text[:m_title.start()] + f"<title>{title_val}</title>" + text[m_title.end():]
            else:
                text = _R29_HEAD_OPEN_RE.sub(
                    lambda hm: f"{hm.group(0)}\n<title>{title_val}</title>",
                    text,
                    count=1,
                )
            stats["r29_doc_a11y_fixed"] = stats.get("r29_doc_a11y_fixed", 0) + 1

    # 3. Strip user-scalable=no/0 and maximum-scale < 2.0 from <meta name="viewport">
    def _fix_viewport_meta(m: re.Match[str]) -> str:
        tag = m.group(0)
        cm = _R29_CONTENT_ATTR_RE.search(tag)
        if not cm:
            return tag
        prefix, quote, content = cm.group(1), cm.group(2), cm.group(3)
        parts = [p.strip() for p in content.split(",") if p.strip()]
        kept: list[str] = []
        changed = False
        for part in parts:
            low = part.lower().replace(" ", "")
            if low in {"user-scalable=no", "user-scalable=0"}:
                changed = True
                continue
            m_ms = re.fullmatch(r"maximum-scale=([0-9]*\.?[0-9]+)", low)
            if m_ms and float(m_ms.group(1)) < 2.0:
                changed = True
                continue
            kept.append(part)
        if not changed:
            return tag
        new_content = ", ".join(kept) if kept else "width=device-width, initial-scale=1"
        stats["r29_doc_a11y_fixed"] = stats.get("r29_doc_a11y_fixed", 0) + 1
        return tag[:cm.start()] + f"{prefix}{quote}{new_content}{quote}" + tag[cm.end():]

    text = _R29_META_VIEWPORT_RE.sub(_fix_viewport_meta, text)
    return text


def _fix_r30_transition_all_classes(html_text: str, stats: dict[str, int]) -> str:
    """R30: 将 HTML class 属性中独立的 transition-all 类名替换为 transition-colors。"""
    def _repl_tag(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            return m.group(1)
        open_tag = m.group(2)

        def _repl_class(cm: re.Match[str]) -> str:
            prefix, quote, cls_val = cm.group(1), cm.group(2), cm.group(3)
            tokens = cls_val.split()
            if "transition-all" not in tokens:
                return cm.group(0)
            new_tokens = []
            replaced = 0
            for tok in tokens:
                if tok == "transition-all":
                    new_tokens.append("transition-colors")
                    replaced += 1
                else:
                    new_tokens.append(tok)
            stats["r30_transition_all_fixed"] = stats.get("r30_transition_all_fixed", 0) + replaced
            return f"{prefix}{quote}{' '.join(new_tokens)}{quote}"

        return _R30_TRANSITION_ALL_CLASS_ATTR_RE.sub(_repl_class, open_tag)

    return _SCRIPT_STYLE_OR_OPEN_TAG_RE.sub(_repl_tag, html_text)


def _fix_positive_tabindex(html_text: str, stats: dict[str, int]) -> str:
    """R22: 将破坏自然 DOM 焦点顺序的正数 tabindex 安全重写为 tabindex=\"0\"（绝不触碰 0 或 -1）。"""
    def _repl_tag(m: re.Match[str]) -> str:
        if m.group(1) is not None:
            return m.group(1)
        open_tag = m.group(2)

        def _repl_attr(am: re.Match[str]) -> str:
            stats["positive_tabindex_fixed"] = stats.get("positive_tabindex_fixed", 0) + 1
            return f'{am.group(1)}"0"'

        return _POSITIVE_TABINDEX_RE.sub(_repl_attr, open_tag)

    return _SCRIPT_STYLE_OR_OPEN_TAG_RE.sub(_repl_tag, html_text)


def _get_refiner_idref_attrs() -> frozenset[str]:
    from _ui_audit import aria_semantics as _aria_sem

    return _aria_sem._IDREF_ATTRS | frozenset({"aria-owns"})
_INTERACTIVE_TAGS: frozenset[str] = frozenset({"button", "a", "input", "select", "textarea"})
_INTERACTIVE_ROLES: frozenset[str] = frozenset({
    "button", "link", "tab", "menuitem", "checkbox", "radio", "switch", "combobox",
})
_BOOL_TRUE_TOKENS: frozenset[str] = frozenset({"yes", "1", "on", "y", "t", "enabled", "checked"})
_BOOL_FALSE_TOKENS: frozenset[str] = frozenset({"no", "0", "off", "n", "f", "disabled", "unchecked", ""})
_TRISTATE_MIXED_TOKENS: frozenset[str] = frozenset({"indeterminate", "partial", "both", "half"})
_ARIA_LIVE_ASSERTIVE: frozenset[str] = frozenset({"high", "loud", "urgent", "error", "alert", "immediate", "critical"})
_ARIA_LIVE_OFF: frozenset[str] = frozenset({"none", "silent", "quiet", "mute", "false", "0"})
_ARIA_CURRENT_PAGE: frozenset[str] = frozenset({"yes", "1", "on", "active", "selected", "current"})
_ARIA_CURRENT_FALSE: frozenset[str] = frozenset({"no", "0", "off", "inactive", "none"})


def _levenshtein(a: str, b: str) -> int:
    """Pure-stdlib Levenshtein edit distance for WAI-ARIA 1.2 attribute correction."""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def _closest_valid_aria_attr(attr_name: str, max_dist: int = 2) -> str | None:
    """Return the unique closest valid WAI-ARIA 1.2 attribute within edit distance <= max_dist."""
    from _ui_audit import aria_semantics as _aria_sem
    best_dist = max_dist + 1
    best_cands: list[str] = []
    for cand in sorted(_aria_sem.VALID_ARIA_ATTRS):
        if abs(len(cand) - len(attr_name)) > max_dist:
            continue
        d = _levenshtein(attr_name, cand)
        if d < best_dist:
            best_dist = d
            best_cands = [cand]
        elif d == best_dist:
            best_cands.append(cand)
    if best_dist <= max_dist and len(best_cands) == 1:
        return best_cands[0]
    return None


def _normalize_aria_value(attr_name: str, raw_val: str, *, tag: str) -> str | None:
    """Normalize invalid boolean/tristate/enum ARIA values. Returns new value or None if already valid."""
    from _ui_audit import aria_semantics as _aria_sem
    val = raw_val.strip()
    if val and _aria_sem._is_template_expr(val):
        return None
    low = val.lower()
    if attr_name in _aria_sem._BOOL_ATTRS:
        if low in {"true", "false"}:
            return None
        if low in _BOOL_TRUE_TOKENS:
            return "true"
        return "false"
    if attr_name in _aria_sem._TRISTATE_ATTRS:
        if low in {"true", "false", "mixed"}:
            return None
        if low in _TRISTATE_MIXED_TOKENS:
            return "mixed"
        if low in _BOOL_TRUE_TOKENS or low == "pressed":
            return "true"
        return "false"
    if attr_name in _aria_sem._ENUM_ATTRS:
        allowed = _aria_sem._ENUM_ATTRS[attr_name]
        if low in allowed:
            return None
        if attr_name == "aria-live":
            if low in _ARIA_LIVE_ASSERTIVE:
                return "assertive"
            if low in _ARIA_LIVE_OFF:
                return "off"
            return "polite"
        if attr_name == "aria-current":
            if low in _ARIA_CURRENT_FALSE:
                return "false"
            if low in _ARIA_CURRENT_PAGE:
                return "page" if tag == "a" else "true"
            return "true"
        if attr_name == "aria-orientation":
            if low in {"col", "column", "v", "vert", "portrait", "y"}:
                return "vertical"
            return "horizontal"
        if attr_name == "aria-sort":
            if low in {"asc", "up"}:
                return "ascending"
            if low in {"desc", "down"}:
                return "descending"
            if low in _ARIA_CURRENT_FALSE or low == "":
                return "none"
            return "other"
        if attr_name == "aria-haspopup":
            if low in _BOOL_FALSE_TOKENS or low == "none":
                return "false"
            if low in {"popup", "modal"}:
                return "dialog"
            if low in {"dropdown", "select"}:
                return "listbox"
            return "true"
        if attr_name == "aria-autocomplete":
            if low in {"suggest", "dropdown"}:
                return "list"
            return "none"
        if attr_name == "aria-invalid":
            if low in _BOOL_FALSE_TOKENS or low in {"ok", "valid"}:
                return "false"
            return "true"
    return None


def _build_line_starts(text: str) -> list[int]:
    starts = [0]
    for m in re.finditer(r"\n", text):
        starts.append(m.end())
    return starts


def _render_open_tag(tag_name: str, attrs: list[tuple[str, str | None]], *, self_closing: bool = False) -> str:
    parts = [f"<{tag_name}"]
    for k, v in attrs:
        if v is None:
            parts.append(f" {k}")
        else:
            escaped = html.escape(v, quote=True)
            parts.append(f' {k}="{escaped}"')
    parts.append(" />" if self_closing else ">")
    return "".join(parts)


class _R24R25ScanParser(HTMLParser):
    """Single-pass HTML span collector for R24 heading outline & R25 ARIA/landmark repair."""

    def __init__(self, html_text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.html_text = html_text
        self._line_starts = _build_line_starts(html_text)
        self._skip_stack: list[str] = []
        self._hidden_depth: int = 0
        self._hidden_stack: list[tuple[str, bool]] = []
        self._svg_depth: int = 0
        self._svg_title_depth: int = 0

        self.doc_ids: set[str] = set()
        self.open_tags: list[dict[str, Any]] = []
        self.headings: list[dict[str, Any]] = []
        self._heading_stack: list[dict[str, Any]] = []
        self.main_landmarks: list[dict[str, Any]] = []
        self._main_stack: list[dict[str, Any]] = []
        self.nav_landmarks: list[dict[str, Any]] = []

    def _offset(self) -> int:
        line, col = self.getpos()
        if 1 <= line <= len(self._line_starts):
            return self._line_starts[line - 1] + col
        return len(self.html_text)

    def _end_of_endtag(self, start: int) -> int:
        idx = self.html_text.find(">", start)
        return idx + 1 if idx != -1 else start

    def _in_skip(self) -> bool:
        return bool(self._skip_stack)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]], *, _self_closing: bool = False) -> None:
        from _ui_audit import aria_semantics as _aria_sem
        t = tag.lower()
        if t in _aria_sem._SKIP_TAGS:
            self._skip_stack.append(t)
            return
        if self._in_skip():
            return

        start = self._offset()
        raw = self.get_starttag_text() or ""
        end = start + len(raw)

        attr_map: dict[str, str] = {}
        for k, v in attrs:
            kl = k.lower()
            if kl not in attr_map:
                attr_map[kl] = "" if v is None else v

        el_id = attr_map.get("id", "").strip()
        if el_id:
            self.doc_ids.add(el_id)

        is_hidden = _aria_sem._is_element_hidden(attr_map)
        if t not in _aria_sem._VOID_TAGS and not _self_closing:
            self._hidden_stack.append((t, is_hidden))
            if is_hidden:
                self._hidden_depth += 1
        in_hidden_subtree = is_hidden or (
            self._hidden_depth > (1 if (t not in _aria_sem._VOID_TAGS and not _self_closing and is_hidden) else 0)
        )

        rec: dict[str, Any] = {
            "tag": t,
            "raw_tag": tag,
            "attrs": list(attrs),
            "attr_map": attr_map,
            "start": start,
            "end": end,
            "self_closing": _self_closing,
            "hidden": in_hidden_subtree,
        }
        self.open_tags.append(rec)

        if t == "svg":
            self._svg_depth += 1
        elif t == "title" and self._svg_depth > 0:
            self._svg_title_depth += 1

        if t == "img" and self._heading_stack:
            if attr_map.get("alt", "").strip():
                self._heading_stack[-1]["has_alt_img"] = True
        if self._heading_stack and t != self._heading_stack[-1]["tag"]:
            if t in {"svg", "i", "span", "img", "em"}:
                self._heading_stack[-1]["has_icon_child"] = True

        if t in _aria_sem._HEADING_TAGS:
            h_frame: dict[str, Any] = {
                "rec": rec,
                "tag": t,
                "level": int(t[1]),
                "hidden": in_hidden_subtree,
                "text": "",
                "aria_label": attr_map.get("aria-label", ""),
                "aria_labelledby": attr_map.get("aria-labelledby", ""),
                "has_alt_img": False,
                "has_svg_title": False,
                "has_icon_child": False,
                "close_start": None,
                "close_end": None,
            }
            self._heading_stack.append(h_frame)
            self.headings.append(h_frame)
        elif t == "section" and (attr_map.get("aria-label", "").strip() or attr_map.get("aria-labelledby", "").strip()):
            rec["is_labeled_section"] = True

        if not in_hidden_subtree:
            role = attr_map.get("role", "").strip().lower()
            if t == "main" or role == "main":
                m_frame: dict[str, Any] = {
                    "rec": rec,
                    "tag": t,
                    "role": role,
                    "close_start": None,
                    "close_end": None,
                }
                self.main_landmarks.append(m_frame)
                if t == "main" and not _self_closing:
                    self._main_stack.append(m_frame)
            if t == "nav" or role == "navigation":
                self.nav_landmarks.append(rec)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        from _ui_audit import aria_semantics as _aria_sem
        t = tag.lower()
        self.handle_starttag(tag, attrs, _self_closing=True)
        if t in _aria_sem._SKIP_TAGS and self._skip_stack and self._skip_stack[-1] == t:
            self._skip_stack.pop()
        elif t in _aria_sem._HEADING_TAGS and self._heading_stack:
            self._heading_stack.pop()

    def handle_endtag(self, tag: str) -> None:
        from _ui_audit import aria_semantics as _aria_sem
        t = tag.lower()
        if t in _aria_sem._SKIP_TAGS:
            if t in self._skip_stack:
                while self._skip_stack:
                    if self._skip_stack.pop() == t:
                        break
            return
        if self._in_skip():
            return

        start = self._offset()
        end = self._end_of_endtag(start)

        if t == "title" and self._svg_title_depth > 0:
            self._svg_title_depth -= 1
        elif t == "svg" and self._svg_depth > 0:
            self._svg_depth -= 1

        if t in _aria_sem._HEADING_TAGS and self._heading_stack:
            for idx in range(len(self._heading_stack) - 1, -1, -1):
                if self._heading_stack[idx]["tag"] == t:
                    frame = self._heading_stack.pop(idx)
                    frame["close_start"] = start
                    frame["close_end"] = end
                    break

        if t == "main" and self._main_stack:
            m_frame = self._main_stack.pop()
            m_frame["close_start"] = start
            m_frame["close_end"] = end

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


def _fix_r24_r25_semantics(html_text: str, stats: dict[str, int]) -> str:
    """R24 & R25: 自动自愈 ARIA 属性拼写、值域、悬空 IDREF、空标题、标题跳级与地标唯一性。"""
    from _ui_audit import aria_semantics as _aria_sem
    _refiner_idref_attrs = _get_refiner_idref_attrs()
    parser = _R24R25ScanParser(html_text)
    parser.feed(html_text)
    parser.close()

    doc_ids = parser.doc_ids
    tag_overrides: dict[int, dict[str, Any]] = {}
    removed_spans: list[tuple[int, int]] = []
    raw_replacements: list[tuple[int, int, str]] = []

    def _ensure_override(rec: dict[str, Any]) -> dict[str, Any]:
        key = rec["start"]
        if key not in tag_overrides:
            tag_overrides[key] = {
                "tag": rec["tag"],
                "attrs": list(rec["attrs"]),
                "self_closing": rec["self_closing"],
                "dirty": False,
                "end": rec["end"],
            }
        return tag_overrides[key]

    def _set_attr(ov: dict[str, Any], name: str, val: str) -> None:
        for i, (k, _) in enumerate(ov["attrs"]):
            if k.lower() == name.lower():
                ov["attrs"][i] = (k, val)
                ov["dirty"] = True
                return
        ov["attrs"].append((name, val))
        ov["dirty"] = True

    def _get_attr(ov: dict[str, Any], name: str) -> str | None:
        nl = name.lower()
        for k, v in ov["attrs"]:
            if k.lower() == nl:
                return "" if v is None else v
        return None

    # 1. R25: Fix invalid aria-* attribute names, values, and dangling IDREFs
    for rec in parser.open_tags:
        attrs = rec["attrs"]
        tag = rec["tag"]
        existing_lower = {k.lower() for k, _ in attrs}
        new_attrs: list[tuple[str, str | None]] = []
        seen_names: set[str] = set()
        dirty = False
        dropped_labelledby = False

        for orig_k, orig_v in attrs:
            kl = orig_k.lower()
            if not kl.startswith("aria-"):
                new_attrs.append((orig_k, orig_v))
                seen_names.add(kl)
                continue

            val = "" if orig_v is None else orig_v
            if val.strip() and _aria_sem._is_template_expr(val):
                new_attrs.append((orig_k, orig_v))
                seen_names.add(kl)
                continue

            target_k = kl
            out_k = orig_k
            if kl not in _aria_sem.VALID_ARIA_ATTRS:
                suggestion = _closest_valid_aria_attr(kl, max_dist=2)
                stats["aria_attrs_fixed"] = stats.get("aria_attrs_fixed", 0) + 1
                dirty = True
                if suggestion is None:
                    continue
                if suggestion in existing_lower or suggestion in seen_names:
                    continue
                target_k = suggestion
                out_k = suggestion

            if target_k in _refiner_idref_attrs and val.strip():
                tokens = val.split()
                kept = [
                    tok for tok in tokens
                    if _aria_sem._is_template_expr(tok) or tok in doc_ids
                ]
                if len(kept) != len(tokens):
                    stats["aria_idrefs_cleaned"] = stats.get("aria_idrefs_cleaned", 0) + 1
                    dirty = True
                    if not kept:
                        if target_k == "aria-labelledby":
                            dropped_labelledby = True
                        continue
                    orig_v = " ".join(kept)
            else:
                norm_val = _normalize_aria_value(target_k, val, tag=tag)
                if norm_val is not None:
                    stats["aria_values_fixed"] = stats.get("aria_values_fixed", 0) + 1
                    dirty = True
                    orig_v = norm_val

            if target_k not in seen_names:
                new_attrs.append((out_k, orig_v))
                seen_names.add(target_k)

        if dropped_labelledby and "aria-label" not in seen_names:
            role_l = rec["attr_map"].get("role", "").strip().lower()
            if tag in _INTERACTIVE_TAGS or role_l in _INTERACTIVE_ROLES:
                fb_label = (
                    rec["attr_map"].get("title", "").strip()
                    or rec["attr_map"].get("placeholder", "").strip()
                    or "交互控件"
                )
                new_attrs.append(("aria-label", fb_label))
                seen_names.add("aria-label")
                dirty = True

        if dirty:
            ov = _ensure_override(rec)
            ov["attrs"] = new_attrs
            ov["dirty"] = True

    # 2. R24: Empty headings cleanup & heading outline normalization
    removed_heading_starts: set[int] = set()
    for hf in parser.headings:
        if hf["hidden"]:
            continue
        rec = hf["rec"]
        has_name = bool(
            hf["text"].strip()
            or hf["aria_label"].strip()
            or hf["aria_labelledby"].strip()
            or hf["has_alt_img"]
            or hf["has_svg_title"]
        )
        if not has_name:
            if hf["has_icon_child"]:
                ov = _ensure_override(rec)
                _set_attr(ov, "aria-label", "章节标题")
                stats["empty_headings_fixed"] = stats.get("empty_headings_fixed", 0) + 1
            elif hf["close_end"] is not None:
                removed_spans.append((rec["start"], hf["close_end"]))
                removed_heading_starts.add(rec["start"])
                stats["empty_headings_fixed"] = stats.get("empty_headings_fixed", 0) + 1
            elif rec["self_closing"]:
                removed_spans.append((rec["start"], rec["end"]))
                removed_heading_starts.add(rec["start"])
                stats["empty_headings_fixed"] = stats.get("empty_headings_fixed", 0) + 1

    labeled_section_starts = sorted(
        rec["start"] for rec in parser.open_tags if rec.get("is_labeled_section")
    )
    last_level: int | None = None
    last_h1_start: int = -1
    for hf in parser.headings:
        rec = hf["rec"]
        if hf["hidden"] or rec["start"] in removed_heading_starts:
            continue
        lvl = hf["level"]
        eff_lvl = lvl
        if last_level is not None and lvl > last_level + 1:
            has_labeled_sec = any(last_h1_start < s < rec["start"] for s in labeled_section_starts)
            if not (last_level == 1 and lvl == 3 and has_labeled_sec):
                eff_lvl = last_level + 1
                new_tag = f"h{eff_lvl}"
                ov = _ensure_override(rec)
                ov["tag"] = new_tag
                ov["dirty"] = True
                if hf["close_start"] is not None and hf["close_end"] is not None:
                    raw_replacements.append((hf["close_start"], hf["close_end"], f"</{new_tag}>"))
                stats["headings_normalized"] = stats.get("headings_normalized", 0) + 1
        if eff_lvl == 1:
            last_h1_start = rec["start"]
        last_level = eff_lvl

    # 3. R25: Landmark uniqueness — duplicate <main> / role="main"
    if len(parser.main_landmarks) >= 2:
        for idx, mf in enumerate(parser.main_landmarks[1:], start=2):
            rec = mf["rec"]
            ov = _ensure_override(rec)
            if mf["tag"] == "main":
                ov["tag"] = "section"
                if mf["close_start"] is not None and mf["close_end"] is not None:
                    raw_replacements.append((mf["close_start"], mf["close_end"], "</section>"))
            cur_role = _get_attr(ov, "role")
            if cur_role is None or cur_role.strip().lower() == "main":
                _set_attr(ov, "role", "region")
            if not (_get_attr(ov, "aria-label") or "").strip() and not (_get_attr(ov, "aria-labelledby") or "").strip():
                _set_attr(ov, "aria-label", f"次要内容区 {idx}")
            ov["dirty"] = True
            stats["landmarks_disambiguated"] = stats.get("landmarks_disambiguated", 0) + 1

    # 4. R25: Landmark uniqueness — multiple <nav> / role="navigation"
    if len(parser.nav_landmarks) >= 2:
        used_nav_labels: set[str] = set()
        unnamed_counter = 0
        for rec in parser.nav_landmarks:
            ov = _ensure_override(rec)
            cur_aria_label = (_get_attr(ov, "aria-label") or "").strip()
            cur_labelledby = (_get_attr(ov, "aria-labelledby") or "").strip()
            cur_key = (cur_aria_label or cur_labelledby).lower()
            if not cur_key:
                unnamed_counter += 1
                cand = "主导航" if unnamed_counter == 1 and "主导航" not in used_nav_labels else f"辅助导航 {unnamed_counter}"
                bump = unnamed_counter
                while cand.lower() in used_nav_labels:
                    bump += 1
                    cand = f"辅助导航 {bump}"
                _set_attr(ov, "aria-label", cand)
                used_nav_labels.add(cand.lower())
                stats["landmarks_disambiguated"] = stats.get("landmarks_disambiguated", 0) + 1
            elif cur_key in used_nav_labels:
                base = cur_aria_label or "导航"
                bump = 2
                cand = f"{base} {bump}"
                while cand.lower() in used_nav_labels:
                    bump += 1
                    cand = f"{base} {bump}"
                _set_attr(ov, "aria-label", cand)
                used_nav_labels.add(cand.lower())
                stats["landmarks_disambiguated"] = stats.get("landmarks_disambiguated", 0) + 1
            else:
                used_nav_labels.add(cur_key)

    def _inside_removed(s: int, e: int) -> bool:
        return any(rs <= s and e <= re_ for rs, re_ in removed_spans)

    edits_by_start: dict[int, tuple[int, int, str]] = {}
    for start_pos, ov in tag_overrides.items():
        if not ov["dirty"]:
            continue
        end_pos = ov["end"]
        if _inside_removed(start_pos, end_pos):
            continue
        edits_by_start[start_pos] = (
            start_pos,
            end_pos,
            _render_open_tag(ov["tag"], ov["attrs"], self_closing=ov["self_closing"]),
        )
    for rs, re_, rep in raw_replacements:
        if _inside_removed(rs, re_):
            continue
        edits_by_start[rs] = (rs, re_, rep)
    for rs, re_ in removed_spans:
        edits_by_start[rs] = (rs, re_, "")

    if not edits_by_start:
        return html_text

    out_parts: list[str] = []
    cursor = 0
    for s, e, rep in sorted(edits_by_start.values(), key=lambda x: x[0]):
        if s < cursor:
            continue
        out_parts.append(html_text[cursor:s])
        out_parts.append(rep)
        cursor = e
    out_parts.append(html_text[cursor:])
    return "".join(out_parts)


def _wrap_unwrapped_tables(html_text: str, stats: dict[str, int]) -> str:
    """将未被 .table-wrap / .yf-table-wrap 包裹的 <table> 自动外包滚动防塌缩容器。"""
    result_parts: list[str] = []
    last_end = 0
    for m in _TABLE_BLOCK_RE.finditer(html_text):
        prefix = html_text[max(0, m.start() - 180):m.start()]
        already_wrapped = bool(re.search(r"class\s*=\s*['\"][^'\"]*\b(?:yf-)?table-wrap\b", prefix, re.IGNORECASE))
        result_parts.append(html_text[last_end:m.start()])
        if already_wrapped:
            result_parts.append(m.group(1))
        else:
            result_parts.append(f'<div class="yf-table-wrap" role="region" tabindex="0">{m.group(1)}</div>')
            stats["tables_wrapped"] += 1
        last_end = m.end()
    result_parts.append(html_text[last_end:])
    return "".join(result_parts)


def _strip_decorative_emojis(html_text: str, stats: dict[str, int]) -> str:
    """剥离标题与按钮中的装饰性 Emoji；若正文仍残留 >= 4 枚堆砌 Emoji 一并清理。"""
    import ui_audit
    def _clean_tag(m: re.Match[str]) -> str:
        inner = m.group(2)
        found = ui_audit.EMOJI_SPAM_RE.findall(inner)
        if found:
            stats["emojis_stripped"] += len(found)
            inner = ui_audit.EMOJI_SPAM_RE.sub("", inner)
            inner = re.sub(r"\s{2,}", " ", inner).strip()
        return f"{m.group(1)}{inner}{m.group(3)}"

    cleaned = _HEADING_BTN_EMOJI_RE.sub(_clean_tag, html_text)
    remaining = ui_audit.EMOJI_SPAM_RE.findall(cleaned)
    if len(remaining) >= 4 or (stats["emojis_stripped"] > 0 and len(remaining) >= 1):
        stats["emojis_stripped"] += len(remaining)
        cleaned = ui_audit.EMOJI_SPAM_RE.sub("", cleaned)
    return cleaned


def _detect_manual_review_items(text: str) -> list[str]:
    items: list[str] = []
    for label, pat in _get_placeholder_patterns():
        hits = pat.findall(text)
        if hits:
            sample = hits[0] if isinstance(hits[0], str) else str(hits[0])
            items.append(f"检测到 {len(hits)} 处{label}（如 {sample!r}），请人工替换为真实业务文案。")
    return items


def _summarize_changes(stats: dict[str, int], *, is_html: bool) -> list[str]:
    changes: list[str] = []
    changes.append("注入 OKLCH 浅/深双模式语义令牌（color-scheme: light dark、WCAG ≥ 4.5:1 对比度保障）")
    if stats["tailwind_hexes_replaced"]:
        changes.append(f"清洗 {stats['tailwind_hexes_replaced']} 处 Tailwind 默认原值色为语义 CSS 变量")
    if stats["gradients_replaced"]:
        changes.append(f"替换 {stats['gradients_replaced']} 处紫蓝/默认渐变背景为干净语义表面层次")
    if stats["neutral_hexes_normalized"]:
        changes.append(f"将 {stats['neutral_hexes_normalized']} 处硬编码中性色升级为双模式自适应变量")
    if stats["pseudo_mono_fixed"]:
        changes.append(f"修正 {stats['pseudo_mono_fixed']} 处伪等宽字体（Bahnschrift）为真等宽字体栈并启用 tabular-nums")
    if stats["cdn_removed"]:
        changes.append(f"移除 {stats['cdn_removed']} 处外部不可靠 CDN 引用")
    if stats["font_sizes_fixed"]:
        changes.append(f"提升 {stats['font_sizes_fixed']} 处过小字号至可读下限（正文 ≥ 16px）")
    if stats["touch_targets_fixed"]:
        changes.append(f"扩充 {stats['touch_targets_fixed']} 处过小触控控件至 ≥ 36px")
    if stats["fixed_widths_fixed"]:
        changes.append(f"将 {stats['fixed_widths_fixed']} 处硬编码超宽固定宽度改写为 320px 安全响应式宽度")
    if stats["focus_restored"]:
        changes.append(f"恢复 {stats['focus_restored']} 处被移除的键盘焦点轮廓并注入高对比 :focus-visible")
    if stats.get("positive_tabindex_fixed"):
        changes.append(f"修正 {stats['positive_tabindex_fixed']} 处正数 tabindex 为 tabindex=\"0\" 恢复自然 DOM 焦点顺序（R22）")
    if stats.get("sticky_focus_guard_added"):
        changes.append(f"降级 {stats['sticky_focus_guard_added']} 处 fixed 顶栏为 sticky 并注入 scroll-padding 防遮挡（R22）")
    if stats["contrast_pairs_fixed"]:
        changes.append(f"修复 {stats['contrast_pairs_fixed']} 处静态低对比前景/背景组合")
    if stats.get("flicker_animations_neutralized"):
        changes.append(f"中和低对比循环闪烁动效（{stats['flicker_animations_neutralized']} 处）")
    if is_html and stats["tables_wrapped"]:
        changes.append(f"为 {stats['tables_wrapped']} 个裸 <table> 外包 .yf-table-wrap 防 320px 塌缩与水平溢出")
    if is_html and stats["emojis_stripped"]:
        changes.append(f"剥离 {stats['emojis_stripped']} 枚标题/按钮装饰性 Emoji")
    if is_html and stats.get("aria_attrs_fixed"):
        changes.append(f"纠偏/清理 {stats['aria_attrs_fixed']} 处拼写错误或非标准 ARIA 属性（R25）")
    if is_html and stats.get("aria_values_fixed"):
        changes.append(f"规范化 {stats['aria_values_fixed']} 处非法 ARIA 布尔/三态/枚举值（R25）")
    if is_html and stats.get("aria_idrefs_cleaned"):
        changes.append(f"清理 {stats['aria_idrefs_cleaned']} 处悬空 ARIA ID 引用（R25）")
    if is_html and stats.get("empty_headings_fixed"):
        changes.append(f"修复/移除 {stats['empty_headings_fixed']} 处空标题标签（R24）")
    if is_html and stats.get("headings_normalized"):
        changes.append(f"平滑归一化 {stats['headings_normalized']} 处跳级标题层级（R24）")
    if is_html and stats.get("landmarks_disambiguated"):
        changes.append(f"消歧 {stats['landmarks_disambiguated']} 处重复/未命名 <main>/<nav> 地标（R25）")
    if stats.get("r26_target_size_fixed"):
        changes.append(f"钳制 {stats['r26_target_size_fixed']} 处小于 24px 的交互控件内联尺寸至 ≥ 24px（R26）")
    if stats.get("r27_focus_appearance_fixed"):
        changes.append(f"修复 {stats['r27_focus_appearance_fixed']} 处破坏性焦点轮廓/细焦点环至 2px（R27）")
    if stats.get("r28_cls_risk_fixed"):
        changes.append(f"修复 {stats['r28_cls_risk_fixed']} 处 CLS 风险媒体尺寸或 @font-face 缺失 font-display（R28）")
    if stats.get("r29_doc_a11y_fixed"):
        changes.append(f"修复 {stats['r29_doc_a11y_fixed']} 处文档基础无障碍问题（lang/title/viewport 缩放锁/阻断 onpaste，R29）")
    if stats.get("r30_transition_all_fixed"):
        changes.append(f"替换 {stats['r30_transition_all_fixed']} 处 transition-all 全属性过渡为显式属性（R30）")
    if stats.get("r30_micro_text_fixed"):
        changes.append(f"提升 {stats['r30_micro_text_fixed']} 处常规正文选择器过小字号至 ≥14px/16px（R30）")
    changes.append("补齐 :focus-visible 焦点环（>=3.0:1）、forced-colors: active 边界护栏（R23）与 prefers-reduced-motion 动效降级规则")
    return changes


def refine_ui_file(
    src_path: Path | str,
    out_path: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    compare_dir: Path | str | None = None,
    render_audit: bool = False,
    title: str = "网页自动改版诊断与前后对比报告",
    sarif_out: Path | str | None = None,
    font_style: str | None = None,
) -> dict[str, Any]:
    """对存量 AI 味 HTML 或 CSS 文件执行非破坏性自动改版与静态/渲染双层复检。"""
    src = Path(src_path).resolve()
    out = Path(out_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"源 UI 文件不存在：{src}")
    if src == out:
        raise ValueError("输出路径不能与源 UI 文件相同，请指定新的 --out 路径以保护原稿。")

    suffix = src.suffix.lower()
    is_html = suffix in {".html", ".htm"}
    is_css = suffix == ".css"
    if not (is_html or is_css):
        raise ValueError(f"暂仅支持 .html/.htm/.css 文件改版，当前输入：{src.name}")

    raw_text = src.read_text(encoding="utf-8", errors="replace")
    import ui_audit
    import ui_kit
    before_static = ui_audit.audit_paths([src])
    manual_review_items = _detect_manual_review_items(raw_text)

    ref_img_path = Path(reference_image) if reference_image is not None else None
    bundle = ui_kit._resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img_path,
        font_style=font_style,
    )
    lv, dv = _ensure_apca_bundle_vars(bundle)

    stats: dict[str, int] = {
        "tailwind_hexes_replaced": 0,
        "gradients_replaced": 0,
        "neutral_hexes_normalized": 0,
        "pseudo_mono_fixed": 0,
        "cdn_removed": 0,
        "font_sizes_fixed": 0,
        "touch_targets_fixed": 0,
        "fixed_widths_fixed": 0,
        "focus_restored": 0,
        "positive_tabindex_fixed": 0,
        "sticky_focus_guard_added": 0,
        "contrast_pairs_fixed": 0,
        "flicker_animations_neutralized": 0,
        "tables_wrapped": 0,
        "emojis_stripped": 0,
        "aria_attrs_fixed": 0,
        "aria_values_fixed": 0,
        "aria_idrefs_cleaned": 0,
        "headings_normalized": 0,
        "empty_headings_fixed": 0,
        "landmarks_disambiguated": 0,
        "r26_target_size_fixed": 0,
        "r27_focus_appearance_fixed": 0,
        "r28_cls_risk_fixed": 0,
        "r29_doc_a11y_fixed": 0,
        "r30_transition_all_fixed": 0,
        "r30_micro_text_fixed": 0,
    }

    if is_css:
        transformed = _transform_css(raw_text, stats)
        transformed = _fix_r28_cls_risk(transformed, stats, is_css=True)
        token_header = _build_refiner_tokens_css(bundle, include_html_guards=False)
        refined_text = token_header + "\n" + transformed.lstrip()
    else:
        text = raw_text
        # 1. Strip unreliable external CDN stylesheets & scripts
        text, n_link = _EXTERNAL_CDN_LINK_RE.subn("", text)
        text, n_script = _EXTERNAL_CDN_SCRIPT_RE.subn("", text)
        stats["cdn_removed"] += n_link + n_script

        # 2. Transform all <style> blocks
        text = _STYLE_BLOCK_RE.sub(
            lambda m: f"{m.group(1)}{_transform_css(m.group(2), stats)}{m.group(3)}",
            text,
        )

        # 2b. R26: Clamp explicit inline <24px width/height on interactive controls to 24px
        text = _fix_r26_target_size(text, stats)

        # 3. Transform inline style="..." attributes
        text = _TAG_WITH_INLINE_STYLE_RE.sub(
            lambda m: f'{m.group(1)}{m.group(3)}{_transform_declarations(m.group(4), selector=m.group(2), stats=stats).strip()}{m.group(3)}',
            text,
        )

        # 3b. R22: Rewrite positive tabindex (>0) to tabindex="0"
        text = _fix_positive_tabindex(text, stats)
        # 3b2. R29: Document a11y basics (lang/title/viewport zoom lock/blocking onpaste)
        text = _fix_r29_doc_a11y(text, stats)
        # 3b3. R30: Replace standalone transition-all class tokens with transition-colors
        text = _fix_r30_transition_all_classes(text, stats)
        # 3c. R24 & R25: Auto-heal ARIA attrs/values/IDREFs, heading outline & landmark uniqueness
        text = _fix_r24_r25_semantics(text, stats)
        # 3d. R28: Auto-heal CLS risk media dimensions & @font-face font-display
        text = _fix_r28_cls_risk(text, stats, is_css=False)
        # 4. Wrap unwrapped <table> elements
        text = _wrap_unwrapped_tables(text, stats)

        # 5. Strip decorative emojis in headings/buttons
        text = _strip_decorative_emojis(text, stats)

        # 6. Inject high-priority <style id="yf-refiner-tokens"> and responsive viewport
        token_style = f'<style id="yf-refiner-tokens">\n{_build_refiner_tokens_css(bundle, include_html_guards=True)}</style>'
        has_viewport = bool(re.search(r'<meta\b[^>]*name\s*=\s*["\']viewport["\']', text, re.IGNORECASE))
        viewport_tag = "" if has_viewport else '<meta name="viewport" content="width=device-width, initial-scale=1">\n'

        if re.search(r"</head>", text, re.IGNORECASE):
            text = re.sub(r"</head>", lambda _: f"{viewport_tag}{token_style}\n</head>", text, count=1, flags=re.IGNORECASE)
        elif re.search(r"<body\b", text, re.IGNORECASE):
            text = re.sub(
                r"<body\b",
                lambda m: f"<head><meta charset=\"utf-8\">\n{viewport_tag}{token_style}\n</head>\n{m.group(0)}",
                text,
                count=1,
                flags=re.IGNORECASE,
            )
        else:
            text = (
                "<!DOCTYPE html>\n<html lang=\"zh-CN\">\n<head>\n"
                f"<meta charset=\"utf-8\">\n{viewport_tag}{token_style}\n"
                f"</head>\n<body>\n{text}\n</body>\n</html>\n"
            )
        refined_text = text

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(refined_text, encoding="utf-8")

    after_static = ui_audit.audit_paths([out])
    before_render: dict[str, Any] | None = None
    after_render: dict[str, Any] | None = None
    compare_res: dict[str, Any] | None = None

    if is_html and compare_dir is not None:
        compare_res = ui_kit.build_redesign_compare(
            src,
            out,
            Path(compare_dir),
            title=title,
            palette_name=palette_name,
            accent_hex=accent_hex,
            reference_image=ref_img_path,
        )
        before_render = compare_res["before"]["rendered"]
        after_render = compare_res["after"]["rendered"]
    elif is_html and render_audit:
        before_render = ui_audit.audit_rendered_html(
            src,
            out_dir=out.parent / f"{out.stem}_before_audit",
            check_focus=True,
            check_dark=True,
        )
        after_render = ui_audit.audit_rendered_html(
            out,
            out_dir=out.parent / f"{out.stem}_after_audit",
            check_focus=True,
            check_dark=True,
        )

    changes_applied = _summarize_changes(stats, is_html=is_html)
    ok = after_static["error_count"] == 0 and (after_render is None or after_render["error_count"] == 0)

    light_lc = round(palette.apca_contrast(lv["--fg"], lv["--bg"]), 2)
    dark_lc = round(palette.apca_contrast(dv["--fg"], dv["--bg"]), 2)
    if after_render is not None:
        ren_m = after_render.get("metrics") or {}
        if ren_m.get("apca_light_lc") is not None:
            light_lc = float(ren_m["apca_light_lc"])
        if ren_m.get("apca_dark_lc") is not None:
            dark_lc = float(ren_m["apca_dark_lc"])
    before_fa = (before_render.get("metrics") or {}).get("focus_audit") if before_render else None
    after_fa = (after_render.get("metrics") or {}).get("focus_audit") if after_render else None
    focus_audit_summary: dict[str, Any] = {
        "before": before_fa,
        "after": after_fa,
        "passed": bool(after_fa.get("passed")) if isinstance(after_fa, dict) else None,
    }
    sarif_path: Path | None = None
    if sarif_out is not None:
        residual_findings: list[dict[str, Any]] = list(after_static.get("findings") or [])
        if after_render is not None:
            residual_findings.extend(after_render.get("findings") or [])
        import _diagnostics
        sarif_path = _diagnostics.write_sarif_log(
            sarif_out,
            residual_findings,
            tool_name="yf-design/ui_refiner",
        )
    apca_info = {
        "light_lc": light_lc,
        "dark_lc": dark_lc,
        "ok": abs(light_lc) >= 60.0 and abs(dark_lc) >= 60.0,
    }

    return {
        "ok": ok,
        "src": str(src),
        "out": str(out),
        "palette": bundle["source"],
        "before_static": before_static,
        "after_static": after_static,
        "before_render": before_render,
        "after_render": after_render,
        "changes_applied": changes_applied,
        "manual_review_items": manual_review_items,
        "compare": compare_res,
        "apca": apca_info,
        "focus_audit": focus_audit_summary,
        "sarif": str(sarif_path) if sarif_path is not None else None,
        "stats": dict(stats),
    }


def _render_batch_refine_report_html(
    *,
    title: str,
    bundle: dict[str, Any],
    summary: dict[str, Any],
    file_results: list[dict[str, Any]],
    copied_assets: list[str],
    run_render_audit: bool,
) -> str:
    """生成零 CDN、浅/深双模式、320px 零溢出且严格通过 ui_audit 0E/0W 的多页面改版汇总报告。"""
    tokens_css = _build_refiner_tokens_css(bundle, include_html_guards=True)
    esc_title = html.escape(title)
    esc_palette = html.escape(str(bundle["source"]))

    rows_html: list[str] = []
    for item in file_results:
        rel_esc = html.escape(item["rel_path"])
        kind_esc = html.escape(item["kind"].upper())
        st_before = f"{item['before_static_errors']}E / {item['before_static_warnings']}W"
        st_after = f"{item['after_static_errors']}E / {item['after_static_warnings']}W"
        if run_render_audit and item["kind"] == "html":
            ren_cell = (
                f"{item['before_render_errors']}E/{item['before_render_warnings']}W"
                f" → {item['after_render_errors']}E/{item['after_render_warnings']}W"
            )
        else:
            ren_cell = "-"
        apca = item["apca"]
        apca_cell = f"{apca['light_lc']:+.1f} / {apca['dark_lc']:+.1f}"
        if run_render_audit and item["kind"] == "html" and item.get("after_focus_passed") is not None:
            b_fa_lbl = "通过" if item.get("before_focus_passed") else "未过"
            a_fa_lbl = "通过" if item.get("after_focus_passed") else "未过"
            fa_cell = f"{b_fa_lbl} → {a_fa_lbl}"
        else:
            fa_cell = "-"
        status_cls = "badge-pass" if item["ok"] and apca["ok"] else "badge-fail"
        status_txt = "通过" if item["ok"] and apca["ok"] else "待核查"
        rows_html.append(
            "<tr>"
            f'<td data-label="相对路径"><code>{rel_esc}</code></td>'
            f'<td data-label="类型">{kind_esc}</td>'
            f'<td data-label="改版前静态" class="num">{st_before}</td>'
            f'<td data-label="改版后静态" class="num">{st_after}</td>'
            f'<td data-label="渲染审计" class="num">{ren_cell}</td>'
            f'<td data-label="R21-R23 焦点" class="num">{fa_cell}</td>'
            f'<td data-label="清 Tailwind 色" class="num num-right">{item["tailwind_hexes_replaced"]}</td>'
            f'<td data-label="APCA Lc（浅 / 深）" class="num">{apca_cell}</td>'
            f'<td data-label="状态"><span class="badge {status_cls}">{status_txt}</span></td>'
            "</tr>"
        )

    rows_joined = "\n          ".join(rows_html) if rows_html else (
        "<tr><td colspan=\"9\">源目录中未发现可改版的 .html / .htm / .css 文件。</td></tr>"
    )

    manual_items: list[str] = []
    for item in file_results:
        for note in item.get("manual_review_items") or []:
            manual_items.append(f"<li><code>{html.escape(item['rel_path'])}</code>：{html.escape(note)}</li>")
    manual_section = ""
    if manual_items:
        manual_section = (
            "<section class=\"panel\" aria-labelledby=\"manual-heading\">\n"
            "      <h2 id=\"manual-heading\">待人工确认占位内容</h2>\n"
            "      <ul class=\"note-list\">\n"
            f"        {''.join(manual_items)}\n"
            "      </ul>\n"
            "    </section>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc_title}</title>
  <style id="yf-refiner-tokens">
{tokens_css}
  </style>
  <style>
    .report-shell {{
      max-width: 1260px;
      margin: 0 auto;
      padding: 28px 20px 56px;
    }}
    .report-header {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      padding-bottom: 20px;
      border-bottom: 1px solid var(--yf-border);
    }}
    .report-header h1 {{
      margin: 0 0 8px;
      font-size: clamp(1.5rem, 2.5vw, 2.1rem);
    }}
    .report-sub {{
      margin: 0;
      color: var(--yf-fg-sec);
      font-size: 0.95rem;
    }}
    .kpi-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
      gap: 14px;
      margin: 24px 0;
    }}
    .kpi-card {{
      background: var(--yf-surface);
      border: 1px solid var(--yf-border);
      border-radius: 12px;
      padding: 16px 18px;
    }}
    .kpi-label {{
      margin: 0 0 6px;
      font-size: 0.875rem;
      color: var(--yf-fg-sec);
    }}
    .kpi-value {{
      margin: 0;
      font-size: 1.5rem;
      font-weight: 700;
      color: var(--yf-fg);
    }}
    .panel {{
      background: var(--yf-surface);
      border: 1px solid var(--yf-border);
      border-radius: 12px;
      padding: 20px;
      margin-top: 20px;
    }}
    .panel h2 {{
      margin: 0 0 12px;
      font-size: 1.2rem;
    }}
    .badge {{
      display: inline-block;
      padding: 2px 10px;
      border-radius: 999px;
      font-size: 0.85rem;
      font-weight: 600;
      border: 1px solid transparent;
    }}
    .badge-pass {{
      background: var(--yf-pass-bg);
      color: var(--yf-pass-fg);
      border-color: rgba(22, 128, 60, 0.25);
    }}
    .badge-warn {{
      background: var(--yf-warn-bg);
      color: var(--yf-warn-fg);
      border-color: rgba(180, 96, 12, 0.28);
    }}
    .badge-fail {{
      background: var(--yf-fail-bg);
      color: var(--yf-fail-fg);
      border-color: rgba(185, 28, 28, 0.28);
    }}
    :root[data-theme="dark"] .badge-pass {{
      border-color: rgba(94, 188, 123, 0.45);
    }}
    :root[data-theme="dark"] .badge-warn {{
      border-color: rgba(235, 179, 82, 0.45);
    }}
    :root[data-theme="dark"] .badge-fail {{
      border-color: rgba(235, 112, 112, 0.45);
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) .badge-pass {{
        border-color: rgba(94, 188, 123, 0.45);
      }}
      :root:not([data-theme="light"]) .badge-warn {{
        border-color: rgba(235, 179, 82, 0.45);
      }}
      :root:not([data-theme="light"]) .badge-fail {{
        border-color: rgba(235, 112, 112, 0.45);
      }}
    }}
    .yf-table-wrap th,
    .yf-table-wrap td,
    .yf-table-wrap code {{
      white-space: nowrap;
      overflow-wrap: normal;
      word-break: normal;
      font-variant-numeric: tabular-nums;
      padding: 8px 9px;
      font-size: 0.85rem;
    }}
    .yf-table-wrap th.num-right,
    .yf-table-wrap td.num-right {{
      text-align: right;
    }}
    .note-list {{
      margin: 0;
      padding-left: 1.25rem;
      display: grid;
      gap: 8px;
    }}
    @media (max-width: 640px) {{
      .report-shell {{
        padding: 20px 14px 44px;
      }}
      .panel {{
        padding: 16px 14px;
      }}
      .yf-table-wrap {{
        border: none;
        background: transparent;
        overflow-x: visible;
      }}
      .yf-table-wrap table {{
        min-width: 0;
        width: 100%;
        display: block;
      }}
      .yf-table-wrap thead {{
        position: absolute;
        width: 1px;
        height: 1px;
        padding: 0;
        margin: -1px;
        overflow: hidden;
        clip: rect(0, 0, 0, 0);
        white-space: nowrap;
        border: 0;
      }}
      .yf-table-wrap tbody {{
        display: grid;
        grid-template-columns: minmax(0, 1fr);
        width: 100%;
        gap: 12px;
      }}
      .yf-table-wrap tbody tr {{
        display: block;
        min-width: 0;
        max-width: 100%;
        overflow: hidden;
        background: var(--yf-surface-alt);
        border: 1px solid var(--yf-border);
        border-radius: 10px;
        padding: 10px 12px;
      }}
      .yf-table-wrap tbody td {{
        display: flex;
        flex-wrap: wrap;
        align-items: baseline;
        justify-content: space-between;
        gap: 4px 10px;
        padding: 6px 0;
        border-bottom: 1px solid var(--yf-border);
        text-align: right;
        min-width: 0;
        max-width: 100%;
        white-space: normal;
        overflow-wrap: normal;
        word-break: normal;
      }}
      .yf-table-wrap tbody td:last-child {{
        border-bottom: none;
        padding-bottom: 2px;
      }}
      .yf-table-wrap tbody td::before {{
        content: attr(data-label);
        font-size: 0.8125rem;
        font-weight: 600;
        color: var(--yf-fg-sec);
        text-align: left;
        flex: 0 1 auto;
        white-space: normal;
      }}
      .yf-table-wrap tbody td code {{
        max-width: 100%;
        white-space: normal;
        overflow-wrap: break-word;
        word-break: break-word;
        text-align: right;
      }}
      .yf-table-wrap tbody td[colspan] {{
        display: block;
        text-align: left;
        white-space: normal;
      }}
      .yf-table-wrap tbody td[colspan]::before {{
        content: none;
      }}
    }}
  </style>
</head>
<body>
  <main class="report-shell">
    <header class="report-header">
      <div>
        <h1>{esc_title}</h1>
        <p class="report-sub">统一 OKLCH 令牌来源：{esc_palette} · 共享样式表：<code>yf-tokens.css</code> · 复制静态资源：{len(copied_assets)} 项</p>
      </div>
      <button type="button" id="theme-toggle" aria-label="切换深浅显示模式">切换深浅模式</button>
    </header>

    <section class="kpi-grid" aria-label="核心改版汇总指标">
      <article class="kpi-card">
        <p class="kpi-label">已改版文件数</p>
        <p class="kpi-value">{summary['files_refined']}</p>
      </article>
      <article class="kpi-card">
        <p class="kpi-label">静态错误（前 → 后）</p>
        <p class="kpi-value">{summary['before_static_errors']} → {summary['after_static_errors']}</p>
      </article>
      <article class="kpi-card">
        <p class="kpi-label">静态预警（前 → 后）</p>
        <p class="kpi-value">{summary['before_static_warnings']} → {summary['after_static_warnings']}</p>
      </article>
      <article class="kpi-card">
        <p class="kpi-label">清除 Tailwind 脏色数</p>
        <p class="kpi-value">{summary['tailwind_hexes_replaced']}</p>
      </article>
    </section>

    <section class="panel" aria-labelledby="detail-heading">
      <h2 id="detail-heading">逐文件改版与 APCA 感知对比度明细</h2>
      <div class="yf-table-wrap" role="region" tabindex="0" aria-label="逐文件改版明细表">
        <table>
          <thead>
            <tr>
              <th>相对路径</th>
              <th>类型</th>
              <th>改版前静态</th>
              <th>改版后静态</th>
              <th>渲染审计</th>
              <th>R21-R23 焦点</th>
              <th class="num-right">清 Tailwind 色</th>
              <th>APCA Lc（浅 / 深）</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
          {rows_joined}
          </tbody>
        </table>
      </div>
    </section>

    {manual_section}
  </main>
  <script>
    (function () {{
      var btn = document.getElementById('theme-toggle');
      if (!btn) return;
      btn.addEventListener('click', function () {{
        var root = document.documentElement;
        var cur = root.getAttribute('data-theme');
        if (!cur) {{
          var prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
          root.setAttribute('data-theme', prefersDark ? 'light' : 'dark');
        }} else {{
          root.setAttribute('data-theme', cur === 'dark' ? 'light' : 'dark');
        }}
      }});
    }})();
  </script>
</body>
</html>
"""


def refine_ui_directory(
    src_dir: Path | str,
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    font_style: str | None = None,
    run_render_audit: bool = False,
    title: str = "多页面项目 AI 味自动改版汇总报告",
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """对整个前端目录执行非破坏性批量改版，输出共享 OKLCH 令牌、改版页面与零 CDN 汇总报告。"""
    src_root = Path(src_dir).resolve()
    out_root = Path(out_dir).resolve()
    if not src_root.is_dir():
        raise FileNotFoundError(f"源项目目录不存在：{src_root}")
    if out_root == src_root or src_root in out_root.parents:
        raise ValueError("输出目录不能与源目录相同或位于源目录内部，请指定独立的 --out-dir 以保护原项目。")

    out_root.mkdir(parents=True, exist_ok=True)
    import shutil
    import ui_kit
    ref_img_path = Path(reference_image) if reference_image is not None else None
    bundle = ui_kit._resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img_path,
        font_style=font_style,
    )

    tokens_css_path = out_root / "yf-tokens.css"
    tokens_css_path.write_text(
        _build_refiner_tokens_css(bundle, include_html_guards=False),
        encoding="utf-8",
    )

    file_results: list[dict[str, Any]] = []
    copied_assets: list[str] = []
    residual_sarif_findings: list[dict[str, Any]] = []

    for child in sorted(src_root.rglob("*")):
        if not child.is_file():
            continue
        rel = child.relative_to(src_root)
        if any(part in _SKIP_DIR_NAMES for part in rel.parts):
            continue
        dst = out_root / rel
        suffix = child.suffix.lower()
        if suffix in {".html", ".htm", ".css"}:
            res = refine_ui_file(
                child,
                dst,
                palette_name=palette_name,
                accent_hex=accent_hex,
                reference_image=ref_img_path,
                render_audit=run_render_audit,
                font_style=font_style,
            )
            b_ren = res["before_render"]
            a_ren = res["after_render"]
            if sarif_out is not None:
                residual_sarif_findings.extend(res["after_static"].get("findings") or [])
                if a_ren is not None:
                    residual_sarif_findings.extend(a_ren.get("findings") or [])
            fa_info = res.get("focus_audit") or {}
            b_fa = fa_info.get("before")
            a_fa = fa_info.get("after")
            file_results.append({
                "rel_path": rel.as_posix(),
                "src": res["src"],
                "out": res["out"],
                "kind": "css" if suffix == ".css" else "html",
                "ok": bool(res["ok"]),
                "before_static_errors": int(res["before_static"]["error_count"]),
                "before_static_warnings": int(res["before_static"]["warning_count"]),
                "after_static_errors": int(res["after_static"]["error_count"]),
                "after_static_warnings": int(res["after_static"]["warning_count"]),
                "before_render_errors": int(b_ren["error_count"]) if b_ren is not None else None,
                "before_render_warnings": int(b_ren["warning_count"]) if b_ren is not None else None,
                "after_render_errors": int(a_ren["error_count"]) if a_ren is not None else None,
                "after_render_warnings": int(a_ren["warning_count"]) if a_ren is not None else None,
                "before_focus_passed": bool(b_fa["passed"]) if isinstance(b_fa, dict) and "passed" in b_fa else None,
                "after_focus_passed": bool(a_fa["passed"]) if isinstance(a_fa, dict) and "passed" in a_fa else None,
                "focus_audit": fa_info,
                "tailwind_hexes_replaced": int(res["stats"]["tailwind_hexes_replaced"]),
                "apca": res["apca"],
                "changes_applied": res["changes_applied"],
                "manual_review_items": res["manual_review_items"],
            })
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(child, dst)
            copied_assets.append(rel.as_posix())

    summary = {
        "files_refined": len(file_results),
        "assets_copied": len(copied_assets),
        "before_static_errors": sum(item["before_static_errors"] for item in file_results),
        "after_static_errors": sum(item["after_static_errors"] for item in file_results),
        "before_static_warnings": sum(item["before_static_warnings"] for item in file_results),
        "after_static_warnings": sum(item["after_static_warnings"] for item in file_results),
        "tailwind_hexes_replaced": sum(item["tailwind_hexes_replaced"] for item in file_results),
        "apca_all_ok": all(item["apca"]["ok"] for item in file_results),
    }

    report_html_path = out_root / "batch_refine_report.html"
    report_html_path.write_text(
        _render_batch_refine_report_html(
            title=title,
            bundle=bundle,
            summary=summary,
            file_results=file_results,
            copied_assets=copied_assets,
            run_render_audit=run_render_audit,
        ),
        encoding="utf-8",
    )

    sarif_path: Path | None = None
    if sarif_out is not None:
        import _diagnostics
        sarif_path = _diagnostics.write_sarif_log(
            sarif_out,
            residual_sarif_findings,
            tool_name="yf-design/ui_refiner",
        )
    all_ok = all(item["ok"] for item in file_results) and summary["apca_all_ok"]
    manifest: dict[str, Any] = {
        "ok": all_ok,
        "src_dir": str(src_root),
        "out_dir": str(out_root),
        "palette": bundle["source"],
        "tokens_css": str(tokens_css_path),
        "report_html": str(report_html_path),
        "manifest_json": str(out_root / "batch_refine_manifest.json"),
        "sarif": str(sarif_path) if sarif_path is not None else None,
        "summary": summary,
        "files": file_results,
        "copied_assets": copied_assets,
    }
    manifest_json_path = out_root / "batch_refine_manifest.json"
    manifest_json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design 存量 AI 味网页/CSS 一键无损自动改版引擎（OKLCH 双模式令牌重构与前后对比看板）"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_fix = sub.add_parser("fix", help="对指定 HTML 或 CSS 文件执行非破坏性自动改版与审计闭环")
    p_fix.add_argument("src", type=Path, help="源 HTML 或 CSS 文件路径（只读不覆盖）")
    p_fix.add_argument("--out", type=Path, required=True, help="改版后输出文件路径（严禁与源文件相同）")
    p_fix.add_argument("--palette", default="warm-editorial", help="预设策展色板名（默认 warm-editorial）")
    p_fix.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_fix.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_fix.add_argument("--compare-dir", type=Path, help="可选：输出 1440px/320px 浅/深前后对比看板目录")
    p_fix.add_argument("--render-audit", action="store_true", help="对改版前后 HTML 执行 Playwright 浅/深真渲染复检")
    p_fix.add_argument("--title", default="网页自动改版诊断与前后对比报告", help="对比看板报告标题")
    p_fix.add_argument("--sarif", type=Path, help="可选：将修复后残留审计 findings 导出为 OASIS SARIF 2.1.0 文件")
    p_fix.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_dir = sub.add_parser("fix-dir", help="对整个前端项目目录执行非破坏性批量自动改版与汇总报告生成")
    p_dir.add_argument("src_dir", type=Path, help="源项目目录路径（只读不覆盖）")
    p_dir.add_argument("--out-dir", type=Path, required=True, help="改版输出目录（严禁与源目录相同或位于其内部）")
    p_dir.add_argument("--palette", default="warm-editorial", help="预设策展色板名（默认 warm-editorial）")
    p_dir.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_dir.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_dir.add_argument("--font-style", help="字体预设名（如 editorial-tech / poster-bold / literary / academic）")
    p_dir.add_argument("--render-audit", action="store_true", help="对每个改版前后 HTML 执行 Playwright 浅/深真渲染复检")
    p_dir.add_argument("--title", default="多页面项目 AI 味自动改版汇总报告", help="汇总报告标题")
    p_dir.add_argument("--sarif", type=Path, help="可选：将批改后残留审计 findings 导出为 OASIS SARIF 2.1.0 文件")
    p_dir.add_argument("--json", action="store_true", help="以 JSON 格式输出汇总清单")

    args = parser.parse_args(argv)
    if args.cmd == "fix":
        res = refine_ui_file(
            args.src,
            args.out,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            compare_dir=args.compare_dir,
            sarif_out=args.sarif,
            render_audit=args.render_audit,
            title=args.title,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            b_err = res["before_static"]["error_count"]
            a_err = res["after_static"]["error_count"]
            print(f"[OK] ui-fix 完成：{res['out']} | 静态错误 {b_err} -> {a_err} | 改版项 {len(res['changes_applied'])} 项")
            if res["manual_review_items"]:
                print(f"[INFO] 待人工确认占位文案：{len(res['manual_review_items'])} 项")
        return 0 if res["ok"] else 1
    if args.cmd == "fix-dir":
        res = refine_ui_directory(
            args.src_dir,
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            font_style=args.font_style,
            run_render_audit=args.render_audit,
            sarif_out=args.sarif,
            title=args.title,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            s = res["summary"]
            print(
                f"[OK] ui-fix fix-dir 完成：{res['out_dir']} | 文件 {s['files_refined']} 个 | "
                f"静态错误 {s['before_static_errors']} -> {s['after_static_errors']} | 汇总报告：{res['report_html']}"
            )
        return 0 if res["ok"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
