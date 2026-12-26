"""yf-design v5.5.0 存量 AI 味网页/CSS 一键无损自动改版引擎（OKLCH 双模式令牌重构、320px 防溢出与对比看板闭环）。"""
from __future__ import annotations

import argparse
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
import ui_audit
import ui_kit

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
_TABLE_BLOCK_RE = re.compile(r"(<table\b[^>]*>.*?</table>)", re.IGNORECASE | re.DOTALL)
_HEADING_BTN_EMOJI_RE = re.compile(
    r"(<(?:h[1-6]|button)\b[^>]*>)(.*?)(</(?:h[1-6]|button)>)",
    re.IGNORECASE | re.DOTALL,
)
_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Lorem ipsum 占位文本", re.compile(r"\blorem\s+ipsum\b", re.IGNORECASE)),
    ("TODO / FIXME / TBD 待补全标记", re.compile(r"\b(?:TODO|FIXME|TBD)\b")),
    ("DEMO 示例占位标记", re.compile(r"\bDEMO\b")),
    ("AI 模板假名/假公司", ui_audit.CLICHE_NAME_RE),
)


def _norm_hex(raw: str) -> str:
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def _map_hex_to_token(hex6: str, prop: str) -> str | None:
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
            if hex6 in _SEC_HEXES:
                return "var(--yf-fg-sec)"
            if hex6 in _MUTED_HEXES or hex6 in _BORDER_HEXES or hex6 in _LIGHT_BG_HEXES:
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
            if lum <= 0.12:
                return "var(--yf-fg)"
            if lum <= 0.35:
                return "var(--yf-fg-sec)"
            return "var(--yf-fg-muted)"
        elif is_border:
            return "var(--yf-border)"

    return None


def _build_refiner_tokens_css(bundle: dict[str, Any], *, include_html_guards: bool) -> str:
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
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
        "@media (prefers-reduced-motion: reduce) {\n"
        "  *, *::before, *::after {\n"
        "    animation-duration: 0.01ms !important;\n"
        "    transition-duration: 0.01ms !important;\n"
        "    scroll-behavior: auto !important;\n"
        "  }\n"
        "}\n"
    )
    return css


def _transform_declarations(
    decl_text: str,
    *,
    selector: str,
    stats: dict[str, int],
) -> str:
    sel_lower = selector.lower()
    is_root_body = bool(re.search(r"(?:^|[,\s>])(?:body|html)(?:$|[,\s.#:\[])", sel_lower))
    is_interactive = bool(re.search(r"(?:^|[,\s>])(?:button|a|\.btn|input|select)(?:$|[,\s.#:\[])", sel_lower))
    is_table_inner = "table-wrap" in sel_lower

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

        # 3. Replace outline: none / 0
        if prop_l == "outline" and re.fullmatch(r"(?:none|0)(?:\s*!important)?", val, re.IGNORECASE):
            prop = "outline-offset"
            val = "2px"
            stats["focus_restored"] += 1

        # 4. Enforce >= 16px on body/html, >= 14px on interactive controls, and >= 12px elsewhere
        if prop_l == "font-size":
            m_fs = re.fullmatch(r"(\d+(?:\.\d+)?)px", val, re.IGNORECASE)
            if m_fs:
                px = float(m_fs.group(1))
                if is_root_body and px < 16.0:
                    val = "16px"
                    stats["font_sizes_fixed"] += 1
                elif is_interactive and px < 14.0:
                    val = "14px"
                    stats["font_sizes_fixed"] += 1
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
            tok = _map_hex_to_token(h6, prop_l)
            if tok is not None:
                if h6 in _ALL_BANNED_HEXES:
                    stats["tailwind_hexes_replaced"] += 1
                else:
                    stats["neutral_hexes_normalized"] += 1
                return tok
            return m.group(0)

        if "#" in val:
            val = _HEX_TOKEN_RE.sub(_repl_hex, val)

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


def _transform_css(css_text: str, stats: dict[str, int]) -> str:
    """对整段 CSS 按规则块执行确定性反 AI 味与无障碍重构。"""
    def _repl_block(m: re.Match[str]) -> str:
        selector = m.group(1)
        body = m.group(2)
        if "{" in body or "}" in body:
            return m.group(0)
        new_body = _transform_declarations(body, selector=selector, stats=stats)
        return f"{selector}{{{new_body}}}"

    return re.sub(r"([^{}@;]+)\{([^{}]*)\}", _repl_block, css_text)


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
    if len(remaining) >= 4:
        stats["emojis_stripped"] += len(remaining)
        cleaned = ui_audit.EMOJI_SPAM_RE.sub("", cleaned)
    return cleaned


def _detect_manual_review_items(text: str) -> list[str]:
    items: list[str] = []
    for label, pat in _PLACEHOLDER_PATTERNS:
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
    if stats["contrast_pairs_fixed"]:
        changes.append(f"修复 {stats['contrast_pairs_fixed']} 处静态低对比前景/背景组合")
    if is_html and stats["tables_wrapped"]:
        changes.append(f"为 {stats['tables_wrapped']} 个裸 <table> 外包 .yf-table-wrap 防 320px 塌缩与水平溢出")
    if is_html and stats["emojis_stripped"]:
        changes.append(f"剥离 {stats['emojis_stripped']} 枚标题/按钮装饰性 Emoji")
    changes.append("补齐 :focus-visible 焦点环与 prefers-reduced-motion 动效降级规则")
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
    before_static = ui_audit.audit_paths([src])
    manual_review_items = _detect_manual_review_items(raw_text)

    ref_img_path = Path(reference_image) if reference_image is not None else None
    bundle = ui_kit._resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img_path,
    )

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
        "contrast_pairs_fixed": 0,
        "tables_wrapped": 0,
        "emojis_stripped": 0,
    }

    if is_css:
        transformed = _transform_css(raw_text, stats)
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

        # 3. Transform inline style="..." attributes
        text = _INLINE_STYLE_RE.sub(
            lambda m: f'{m.group(1)}{m.group(2)}{_transform_declarations(m.group(3), selector="", stats=stats).strip()}{m.group(2)}',
            text,
        )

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
            check_dark=True,
        )
        after_render = ui_audit.audit_rendered_html(
            out,
            out_dir=out.parent / f"{out.stem}_after_audit",
            check_dark=True,
        )

    changes_applied = _summarize_changes(stats, is_html=is_html)
    ok = after_static["error_count"] == 0 and (after_render is None or after_render["error_count"] == 0)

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
    }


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
    p_fix.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    args = parser.parse_args(argv)
    if args.cmd == "fix":
        res = refine_ui_file(
            args.src,
            args.out,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            compare_dir=args.compare_dir,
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
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
