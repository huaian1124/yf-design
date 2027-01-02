"""Google DESIGN.md 规范双向互通、11 规则校验、双版本 diff 与源码/渲染页反推引擎（纯标准库，零新依赖）。

严格遵守 ARCH006：顶层不导入 Playwright / PIL / numpy / matplotlib 等重型依赖；
所有可选/浏览器能力仅在函数体内按需懒导入。
"""
from __future__ import annotations

import colorsys
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _common import read_json
from _diagnostics import write_sarif_log
import palette

# ---------------------------------------------------------------------------
# 常量与规范章节定义
# ---------------------------------------------------------------------------

CANONICAL_SECTIONS: tuple[str, ...] = (
    "Overview",
    "Colors",
    "Typography",
    "Layout",
    "Elevation & Depth",
    "Shapes",
    "Motion & Micro-interaction",
    "Voice & Content Strategy",
    "Components",
    "Do's and Don'ts",
)

SECTION_ALIASES: dict[str, str] = {
    "overview": "Overview",
    "introduction": "Overview",
    "brand & style": "Overview",
    "brand and style": "Overview",
    "visual theme": "Overview",
    "visual theme & atmosphere": "Overview",
    "atmosphere": "Overview",
    "colors": "Colors",
    "color": "Colors",
    "colour": "Colors",
    "colours": "Colors",
    "color palette": "Colors",
    "color palette & roles": "Colors",
    "palette": "Colors",
    "typography": "Typography",
    "typography rules": "Typography",
    "type": "Typography",
    "fonts": "Typography",
    "layout": "Layout",
    "layout & spacing": "Layout",
    "layout and spacing": "Layout",
    "spacing": "Layout",
    "spacing & layout": "Layout",
    "layout principles": "Layout",
    "grid": "Layout",
    "elevation & depth": "Elevation & Depth",
    "elevation and depth": "Elevation & Depth",
    "elevation": "Elevation & Depth",
    "depth": "Elevation & Depth",
    "depth & elevation": "Elevation & Depth",
    "shadows": "Elevation & Depth",
    "shapes": "Shapes",
    "shape": "Shapes",
    "rounded": "Shapes",
    "border radius": "Shapes",
    "radii": "Shapes",
    "geometry": "Shapes",
    "motion & micro-interaction": "Motion & Micro-interaction",
    "motion & micro-interactions": "Motion & Micro-interaction",
    "motion and micro-interaction": "Motion & Micro-interaction",
    "motion": "Motion & Micro-interaction",
    "animation": "Motion & Micro-interaction",
    "animations": "Motion & Micro-interaction",
    "micro-interactions": "Motion & Micro-interaction",
    "voice & content strategy": "Voice & Content Strategy",
    "voice and content strategy": "Voice & Content Strategy",
    "voice & tone": "Voice & Content Strategy",
    "voice": "Voice & Content Strategy",
    "tone": "Voice & Content Strategy",
    "content strategy": "Voice & Content Strategy",
    "components": "Components",
    "component stylings": "Components",
    "ui components": "Components",
    "do's and don'ts": "Do's and Don'ts",
    "dos and donts": "Do's and Don'ts",
    "do's & don'ts": "Do's and Don'ts",
    "dos & donts": "Do's and Don'ts",
    "do and don't": "Do's and Don'ts",
    "guidelines": "Do's and Don'ts",
}

KNOWN_TOP_KEYS: frozenset[str] = frozenset({
    "version",
    "name",
    "description",
    "brand",
    "meta",
    "colors",
    "typography",
    "rounded",
    "spacing",
    "motion",
    "components",
    "elevation",
    "shadows",
    "layout",
    "voice",
    "omitted",
})

TOP_KEY_TYPO_HINTS: dict[str, str] = {
    "colour": "colors",
    "colours": "colors",
    "color": "colors",
    "palette": "colors",
    "fonts": "typography",
    "font": "typography",
    "type": "typography",
    "radius": "rounded",
    "radii": "rounded",
    "border_radius": "rounded",
    "border-radius": "rounded",
    "space": "spacing",
    "spaces": "spacing",
    "component": "components",
    "animation": "motion",
    "animations": "motion",
    "shadow": "elevation",
    "omit": "omitted",
    "omits": "omitted",
    "title": "name",
    "desc": "description",
}

KNOWN_COMPONENT_PROPS: frozenset[str] = frozenset({
    "backgroundColor",
    "textColor",
    "borderColor",
    "borderRadius",
    "borderWidth",
    "border",
    "padding",
    "paddingX",
    "paddingY",
    "paddingTop",
    "paddingRight",
    "paddingBottom",
    "paddingLeft",
    "margin",
    "fontSize",
    "fontWeight",
    "fontFamily",
    "lineHeight",
    "letterSpacing",
    "textTransform",
    "shadow",
    "boxShadow",
    "elevation",
    "opacity",
    "height",
    "width",
    "minHeight",
    "minWidth",
    "maxWidth",
    "gap",
    "outline",
    "ringColor",
    "cursor",
    "transition",
    "duration",
    "easing",
    "hover",
    "active",
    "focus",
    "disabled",
    "selected",
    "error",
    "description",
    "variants",
    "states",
    "iconColor",
    "fill",
    "stroke",
})

TOKEN_DOMAINS: tuple[str, ...] = (
    "colors",
    "typography",
    "rounded",
    "spacing",
    "motion",
    "components",
)

_TOKEN_REF_RE = re.compile(r"\{([a-zA-Z0-9_.\-/]+)\}")
_HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_HEX_ANY_RE = re.compile(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})\b")
_DIM_RE = re.compile(r"^-?\d+(?:\.\d+)?(?:px|rem|em|%|vw|vh|ms|s|pt|ch)$", re.IGNORECASE)
_FENCE_RE = re.compile(r"^(`{3,}|~{3,})\s*([a-zA-Z0-9_-]*)\s*$")
_H2_RE = re.compile(r"^##\s+(.+?)\s*#*\s*$")
_EXT_REF_RE = re.compile(
    r"(?<![a-zA-Z0-9._%+\-/])@([A-Za-z0-9_.\-/]+(?:#[A-Za-z0-9_.\-]+)?)"
)
_CSS_AT_RULES: frozenset[str] = frozenset({
    "media",
    "import",
    "theme",
    "layer",
    "keyframes",
    "supports",
    "container",
    "font-face",
    "page",
    "custom-variant",
    "tailwind",
    "charset",
    "namespace",
    "property",
    "starting-style",
    "scope",
    "apply",
    "screen",
    "config",
    "source",
    "plugin",
    "utility",
    "variant",
    "reference",
    "override",
    "param",
    "returns",
    "deprecated",
    "example",
})

_SOURCE_SCAN_EXTS: frozenset[str] = frozenset({
    ".html", ".htm", ".css", ".scss", ".vue", ".svelte", ".json", ".js", ".ts", ".mjs", ".cjs",
})

_SKIP_DIRS: frozenset[str] = frozenset({
    "node_modules", ".git", "dist", "build", ".yf-design-runtime", "__pycache__", ".venv",
})


# ---------------------------------------------------------------------------
# 内部辅助：章节归一、颜色归一、扁平化、纯文本净化
# ---------------------------------------------------------------------------

def _normalize_heading(heading: str) -> str:
    cleaned = re.sub(r"^\d+[\.\)]\s*", "", heading.strip())
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip().lower().replace("\u2019", "'")


def _canonical_section_name(heading: str) -> str | None:
    norm = _normalize_heading(heading)
    if norm in SECTION_ALIASES:
        return SECTION_ALIASES[norm]
    norm_no_punct = re.sub(r"[^a-z0-9\s&']", "", norm).strip()
    if norm_no_punct in SECTION_ALIASES:
        return SECTION_ALIASES[norm_no_punct]
    return None


def _normalize_hex(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    m = _HEX_RE.fullmatch(s)
    if not m:
        return None
    hx = m.group(1)
    if len(hx) in (3, 4):
        hx = "".join(ch * 2 for ch in hx[:3])
    elif len(hx) == 8:
        hx = hx[:6]
    return f"#{hx.upper()}"


def _flatten_dict(data: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(data, dict):
        for k, v in data.items():
            key = f"{prefix}.{k}" if prefix else str(k)
            if isinstance(v, dict):
                out.update(_flatten_dict(v, key))
            else:
                out[key] = v
    elif prefix:
        out[prefix] = data
    return out


def _sanitize_extracted_text(text: Any, max_len: int = 120) -> str:
    """将提取自 HTML/CSS 的文本净化为安全单行纯数据，防止提示词注入与 YAML/Markdown 结构逃逸。"""
    s = str(text or "")
    # 剥离控制字符与零宽字符
    s = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\ufeff]+", " ", s)
    # 剥离常见 Markdown/YAML 注入前缀与典型提示词注入指令片段
    s = re.sub(r"(?:^|\s)(?:#{1,6}\s+|---+|```+)", " ", s)
    s = re.sub(
        r"(?i)\b(?:ignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions?|disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions?|system\s+prompt|you\s+are\s+now\b[^|—\n]*)",
        "",
        s,
    )
    s = re.sub(r"\s*[—–\-|:]+\s*$", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) > max_len:
        s = s[:max_len].rstrip()
    return s


def _rgb_to_hex_tuple(r: float, g: float, b: float) -> str:
    ri = max(0, min(255, round(r)))
    gi = max(0, min(255, round(g)))
    bi = max(0, min(255, round(b)))
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _composite_alpha_on_bg(
    rgb: tuple[float, float, float],
    alpha: float,
    bg_rgb: tuple[float, float, float] = (255.0, 255.0, 255.0),
) -> str:
    a = max(0.0, min(1.0, alpha))
    r = rgb[0] * a + bg_rgb[0] * (1.0 - a)
    g = rgb[1] * a + bg_rgb[1] * (1.0 - a)
    b = rgb[2] * a + bg_rgb[2] * (1.0 - a)
    return _rgb_to_hex_tuple(r, g, b)


def _oklab_to_linear_srgb(L: float, a: float, b: float) -> tuple[float, float, float]:
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l = l_ * l_ * l_
    m = m_ * m_ * m_
    s = s_ * s_ * s_
    r = +4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s
    g = -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s
    bl = -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s
    return r, g, bl


def _linear_to_srgb_byte(c: float) -> float:
    c = max(0.0, min(1.0, c))
    s = 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055
    return s * 255.0


def _display_p3_to_srgb_bytes(r: float, g: float, b: float) -> tuple[float, float, float]:
    def _to_lin(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    lr, lg, lb = _to_lin(r), _to_lin(g), _to_lin(b)
    # Display-P3 -> linear sRGB 矩阵
    sr = 1.2249401 * lr - 0.2249402 * lg + 0.0 * lb
    sg = -0.0420569 * lr + 1.0420571 * lg + 0.0 * lb
    sb = -0.0196376 * lr - 0.0786361 * lg + 1.0982735 * lb
    return (_linear_to_srgb_byte(sr), _linear_to_srgb_byte(sg), _linear_to_srgb_byte(sb))


def _normalize_css_color(raw: str | None, bg_hex: str = "#FFFFFF") -> str | None:
    """将 #hex / rgb / rgba / hsl / hsla / oklch / oklab / color(display-p3 ...) 归一化为大写 #RRGGBB。"""
    if not raw or not isinstance(raw, str):
        return None
    s = raw.strip().lower()
    if s in ("", "transparent", "none", "inherit", "initial", "unset", "currentcolor"):
        return None

    hx = _normalize_hex(s)
    if hx:
        # 8 位或 4 位含 alpha 合成
        m = _HEX_RE.fullmatch(s)
        if m:
            raw_h = m.group(1)
            if len(raw_h) == 4:
                r = int(raw_h[0] * 2, 16)
                g = int(raw_h[1] * 2, 16)
                b = int(raw_h[2] * 2, 16)
                a = int(raw_h[3] * 2, 16) / 255.0
                if a <= 0.01:
                    return None
                return _composite_alpha_on_bg((r, g, b), a, palette.parse_hex(bg_hex))
            if len(raw_h) == 8:
                r = int(raw_h[0:2], 16)
                g = int(raw_h[2:4], 16)
                b = int(raw_h[4:6], 16)
                a = int(raw_h[6:8], 16) / 255.0
                if a <= 0.01:
                    return None
                return _composite_alpha_on_bg((r, g, b), a, palette.parse_hex(bg_hex))
        return hx

    bg_rgb = palette.parse_hex(bg_hex)

    # rgb / rgba
    m_rgb = re.match(
        r"rgba?\(\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if m_rgb:
        def _ch(v: str) -> float:
            return float(v[:-1]) * 2.55 if v.endswith("%") else float(v)

        r, g, b = _ch(m_rgb.group(1)), _ch(m_rgb.group(2)), _ch(m_rgb.group(3))
        a_raw = m_rgb.group(4)
        a = (float(a_raw[:-1]) / 100.0 if a_raw.endswith("%") else float(a_raw)) if a_raw else 1.0
        if a <= 0.01:
            return None
        return _composite_alpha_on_bg((r, g, b), a, bg_rgb)

    # hsl / hsla
    m_hsl = re.match(
        r"hsla?\(\s*([0-9.]+)(?:deg)?\s*[,\s]\s*([0-9.]+)%\s*[,\s]\s*([0-9.]+)%(?:\s*[,/]\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if m_hsl:
        h = (float(m_hsl.group(1)) % 360.0) / 360.0
        sat = max(0.0, min(1.0, float(m_hsl.group(2)) / 100.0))
        lit = max(0.0, min(1.0, float(m_hsl.group(3)) / 100.0))
        a_raw = m_hsl.group(4)
        a = (float(a_raw[:-1]) / 100.0 if a_raw.endswith("%") else float(a_raw)) if a_raw else 1.0
        if a <= 0.01:
            return None
        rf, gf, bf = colorsys.hls_to_rgb(h, lit, sat)
        return _composite_alpha_on_bg((rf * 255.0, gf * 255.0, bf * 255.0), a, bg_rgb)

    # oklch
    m_oklch = re.match(
        r"oklch\(\s*([0-9.]+%?)\s+([0-9.]+)\s+([0-9.]+)(deg|rad|turn)?(?:\s*/\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if m_oklch:
        l_s = m_oklch.group(1)
        L = float(l_s[:-1]) / 100.0 if l_s.endswith("%") else float(l_s)
        C = float(m_oklch.group(2))
        hv = float(m_oklch.group(3))
        unit = m_oklch.group(4) or "deg"
        if unit == "rad":
            hv = math.degrees(hv)
        elif unit == "turn":
            hv = hv * 360.0
        a_raw = m_oklch.group(5)
        a = (float(a_raw[:-1]) / 100.0 if a_raw.endswith("%") else float(a_raw)) if a_raw else 1.0
        if a <= 0.01:
            return None
        hx_ok = palette.oklch_to_hex(L, C, hv % 360.0)
        if a >= 0.999:
            return hx_ok
        return _composite_alpha_on_bg(palette.parse_hex(hx_ok), a, bg_rgb)

    # oklab
    m_oklab = re.match(
        r"oklab\(\s*([0-9.]+%?)\s+([+-]?[0-9.]+)\s+([+-]?[0-9.]+)(?:\s*/\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if m_oklab:
        l_s = m_oklab.group(1)
        L = float(l_s[:-1]) / 100.0 if l_s.endswith("%") else float(l_s)
        oa = float(m_oklab.group(2))
        ob = float(m_oklab.group(3))
        a_raw = m_oklab.group(4)
        alpha = (float(a_raw[:-1]) / 100.0 if a_raw.endswith("%") else float(a_raw)) if a_raw else 1.0
        if alpha <= 0.01:
            return None
        lr, lg, lb = _oklab_to_linear_srgb(L, oa, ob)
        rgb = (_linear_to_srgb_byte(lr), _linear_to_srgb_byte(lg), _linear_to_srgb_byte(lb))
        return _composite_alpha_on_bg(rgb, alpha, bg_rgb)

    # color(display-p3 r g b / a)
    m_p3 = re.match(
        r"color\(\s*display-p3\s+([+-]?[0-9.]+%?)\s+([+-]?[0-9.]+%?)\s+([+-]?[0-9.]+%?)(?:\s*/\s*([0-9.]+%?))?\s*\)",
        s,
    )
    if m_p3:
        def _u(v: str) -> float:
            return float(v[:-1]) / 100.0 if v.endswith("%") else float(v)

        rgb = _display_p3_to_srgb_bytes(_u(m_p3.group(1)), _u(m_p3.group(2)), _u(m_p3.group(3)))
        a_raw = m_p3.group(4)
        alpha = (float(a_raw[:-1]) / 100.0 if a_raw.endswith("%") else float(a_raw)) if a_raw else 1.0
        if alpha <= 0.01:
            return None
        return _composite_alpha_on_bg(rgb, alpha, bg_rgb)

    return None


def _is_neutral_hex(hx: str) -> bool:
    _, C, _ = palette.hex_to_oklch(hx)
    return C < 0.035


def _value_looks_token_like(val: Any) -> bool:
    if isinstance(val, str):
        v = val.strip()
        if _HEX_RE.fullmatch(v) or _DIM_RE.fullmatch(v):
            return True
        if _HEX_ANY_RE.search(v):
            return True
        return False
    if isinstance(val, dict):
        return any(_value_looks_token_like(sub) for sub in val.values())
    if isinstance(val, list):
        return any(_value_looks_token_like(sub) for sub in val)
    return False


# ---------------------------------------------------------------------------
# 纯 Python 缩进 YAML 解析器（零 PyYAML 依赖）
# ---------------------------------------------------------------------------

def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    i = 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and in_double:
            i += 2
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if i == 0 or line[i - 1].isspace():
                return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _parse_yaml_scalar(raw: str) -> Any:
    s = raw.strip()
    if s == "" or s in ("null", "Null", "NULL", "~"):
        return None
    if s in ("true", "True", "TRUE"):
        return True
    if s in ("false", "False", "FALSE"):
        return False
    if (s.startswith('"') and s.endswith('"') and len(s) >= 2):
        inner = s[1:-1]
        return inner.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
    if (s.startswith("'") and s.endswith("'") and len(s) >= 2):
        return s[1:-1].replace("''", "'")

    # Flow list: [...]
    if s.startswith("[") and s.endswith("]"):
        inner = s[1:-1].strip()
        if not inner:
            return []
        parts = _split_flow_items(inner)
        return [_parse_yaml_scalar(p) for p in parts]

    # Flow dict: {...} —— 注意区分 token 引用 `{colors.primary}`
    if s.startswith("{") and s.endswith("}"):
        inner = s[1:-1].strip()
        if not inner:
            return {}
        if ":" in inner and not _TOKEN_REF_RE.fullmatch(s):
            out: dict[str, Any] = {}
            for item in _split_flow_items(inner):
                if ":" in item:
                    k, v = item.split(":", 1)
                    out[k.strip().strip("'\"")] = _parse_yaml_scalar(v)
            return out
        return s

    if re.fullmatch(r"[+-]?\d+", s):
        try:
            return int(s)
        except ValueError:
            return s
    if re.fullmatch(r"[+-]?\d+\.\d+", s):
        try:
            return float(s)
        except ValueError:
            return s
    return s


def _split_flow_items(text: str) -> list[str]:
    items: list[str] = []
    buf: list[str] = []
    depth = 0
    in_s = False
    in_d = False
    for i, ch in enumerate(text):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s and (i == 0 or text[i - 1] != "\\"):
            in_d = not in_d
        elif not in_s and not in_d:
            if ch in "[{":
                depth += 1
            elif ch in "]}":
                depth = max(0, depth - 1)
            elif ch == "," and depth == 0:
                items.append("".join(buf).strip())
                buf = []
                continue
        buf.append(ch)
    if buf:
        tail = "".join(buf).strip()
        if tail:
            items.append(tail)
    return items


def _split_mapping_kv(text: str) -> tuple[str, str] | None:
    """切分 `key: value`，忽略引号内的冒号。"""
    in_s = False
    in_d = False
    for i, ch in enumerate(text):
        if ch == "'" and not in_d:
            in_s = not in_s
        elif ch == '"' and not in_s and (i == 0 or text[i - 1] != "\\"):
            in_d = not in_d
        elif ch == ":" and not in_s and not in_d:
            if i + 1 == len(text) or text[i + 1].isspace():
                key = text[:i].strip().strip("'\"")
                val = text[i + 1:].strip()
                if key:
                    return key, val
    return None


def _parse_yaml_subset(text: str, *, line_offset: int = 0) -> tuple[dict[str, Any], list[str], dict[str, int]]:
    """纯 Python 缩进 YAML 解析器，返回 (data, duplicate_top_keys, top_key_lines)。"""
    entries: list[tuple[int, int, str]] = []
    for rel_idx, raw_line in enumerate(text.splitlines(), start=1):
        no_comment = _strip_yaml_comment(raw_line.replace("\t", "  "))
        if not no_comment.strip():
            continue
        indent = len(no_comment) - len(no_comment.lstrip(" "))
        entries.append((line_offset + rel_idx, indent, no_comment.strip()))

    if not entries:
        return {}, [], {}

    duplicate_top: list[str] = []
    top_key_lines: dict[str, int] = {}

    def _parse_block(pos: int, min_indent: int, is_top: bool = False) -> tuple[Any, int]:
        if pos >= len(entries):
            return {}, pos
        _, first_indent, first_text = entries[pos]
        if first_text.startswith("- ") or first_text == "-":
            arr: list[Any] = []
            while pos < len(entries):
                ln, ind, txt = entries[pos]
                if ind < min_indent or ind != first_indent:
                    break
                if not (txt.startswith("- ") or txt == "-"):
                    break
                after = txt[1:].strip()
                pos += 1
                if not after:
                    if pos < len(entries) and entries[pos][1] > ind:
                        child, pos = _parse_block(pos, ind + 1, is_top=False)
                        arr.append(child)
                    else:
                        arr.append(None)
                else:
                    kv = _split_mapping_kv(after)
                    if kv is not None:
                        item_dict: dict[str, Any] = {}
                        k, v = kv
                        if v == "":
                            if pos < len(entries) and entries[pos][1] > ind:
                                child, pos = _parse_block(pos, ind + 1, is_top=False)
                                item_dict[k] = child
                            else:
                                item_dict[k] = None
                        else:
                            item_dict[k] = _parse_yaml_scalar(v)
                        # 同缩进后续键归入该 list 项字典
                        while pos < len(entries) and entries[pos][1] > ind:
                            sub_ln, sub_ind, sub_txt = entries[pos]
                            sub_kv = _split_mapping_kv(sub_txt)
                            if sub_kv is None:
                                break
                            pos += 1
                            sk, sv = sub_kv
                            if sv == "":
                                if pos < len(entries) and entries[pos][1] > sub_ind:
                                    sub_child, pos = _parse_block(pos, sub_ind + 1, is_top=False)
                                    item_dict[sk] = sub_child
                                else:
                                    item_dict[sk] = None
                            else:
                                item_dict[sk] = _parse_yaml_scalar(sv)
                        arr.append(item_dict)
                    else:
                        arr.append(_parse_yaml_scalar(after))
            return arr, pos

        mapping: dict[str, Any] = {}
        while pos < len(entries):
            ln, ind, txt = entries[pos]
            if ind < min_indent:
                break
            if ind > first_indent:
                # 异常缩进跳出以防死循环
                break
            if txt.startswith("- "):
                break
            kv = _split_mapping_kv(txt)
            if kv is None:
                pos += 1
                continue
            key, val = kv
            pos += 1
            if is_top:
                if key in top_key_lines:
                    duplicate_top.append(key)
                else:
                    top_key_lines[key] = ln
            if val in ("", "|", ">", "|-", ">-"):
                if val in ("|", ">", "|-", ">-"):
                    block_lines: list[str] = []
                    while pos < len(entries) and entries[pos][1] > ind:
                        block_lines.append(entries[pos][2])
                        pos += 1
                    mapping[key] = "\n".join(block_lines) if val.startswith("|") else " ".join(block_lines)
                elif pos < len(entries) and entries[pos][1] > ind:
                    child, pos = _parse_block(pos, ind + 1, is_top=False)
                    mapping[key] = child
                else:
                    mapping[key] = {}
            else:
                mapping[key] = _parse_yaml_scalar(val)
        return mapping, pos

    parsed, _ = _parse_block(0, entries[0][1], is_top=True)
    if not isinstance(parsed, dict):
        return {}, duplicate_top, top_key_lines
    return parsed, duplicate_top, top_key_lines


# ---------------------------------------------------------------------------
# 1. parse_design_md
# ---------------------------------------------------------------------------

def parse_design_md(text: str) -> dict[str, Any]:
    """解析 Google DESIGN.md 规范（frontmatter YAML + 正文 ## 分节内嵌 ```yaml 代码块）。"""
    raw = text or ""
    lines = raw.splitlines()
    body_start_line = 0
    frontmatter: dict[str, Any] = {}
    duplicate_keys: list[str] = []
    top_key_lines: dict[str, int] = {}

    if lines and lines[0].strip() == "---":
        close_idx = None
        for idx in range(1, len(lines)):
            if lines[idx].strip() == "---":
                close_idx = idx
                break
        if close_idx is not None:
            fm_text = "\n".join(lines[1:close_idx])
            frontmatter, fm_dups, fm_lines = _parse_yaml_subset(fm_text, line_offset=1)
            duplicate_keys.extend(fm_dups)
            top_key_lines.update(fm_lines)
            body_start_line = close_idx + 1

    # 扫描正文分节与 ```yaml 块
    sections: list[dict[str, Any]] = []
    duplicate_sections: list[str] = []
    seen_headings: set[str] = set()
    yaml_blocks: list[dict[str, Any]] = []
    external_refs: list[dict[str, Any]] = []

    current_section: dict[str, Any] | None = None
    in_fence = False
    fence_char = ""
    fence_len = 0
    fence_lang = ""
    fence_start_line = 0
    fence_lines: list[str] = []

    merged_top: dict[str, Any] = dict(frontmatter)

    for idx in range(body_start_line, len(lines)):
        line_num = idx + 1
        line = lines[idx]

        if in_fence:
            stripped = line.strip()
            if (
                stripped
                and set(stripped) == {fence_char}
                and len(stripped) >= fence_len
            ):
                in_fence = False
                if fence_lang in ("yaml", "yml"):
                    block_text = "\n".join(fence_lines)
                    bdata, bdups, blines = _parse_yaml_subset(block_text, line_offset=fence_start_line)
                    yaml_blocks.append({
                        "line": fence_start_line,
                        "section": current_section["heading"] if current_section else None,
                        "data": bdata,
                    })
                    duplicate_keys.extend(bdups)
                    for k, v in bdata.items():
                        if k in merged_top:
                            if isinstance(merged_top[k], dict) and isinstance(v, dict):
                                merged_top[k] = {**merged_top[k], **v}
                            else:
                                if k not in duplicate_keys:
                                    duplicate_keys.append(k)
                                merged_top[k] = v
                        else:
                            merged_top[k] = v
                        if k not in top_key_lines and k in blines:
                            top_key_lines[k] = blines[k]
                fence_lines = []
                fence_lang = ""
            else:
                fence_lines.append(line)
            continue

        fm = _FENCE_RE.match(line.strip())
        if fm:
            in_fence = True
            fence_char = fm.group(1)[0]
            fence_len = len(fm.group(1))
            fence_lang = fm.group(2).lower()
            fence_start_line = line_num
            fence_lines = []
            continue

        hm = _H2_RE.match(line)
        if hm:
            heading = hm.group(1).strip()
            norm_h = _normalize_heading(heading)
            if norm_h in seen_headings:
                duplicate_sections.append(heading)
            seen_headings.add(norm_h)
            current_section = {
                "heading": heading,
                "canonical": _canonical_section_name(heading),
                "line": line_num,
                "body_lines": [],
            }
            sections.append(current_section)
            continue

        if current_section is not None:
            current_section["body_lines"].append(line)

        # 提取外部 @path[#frag] 引用（跳过 CSS at-rule 与邮件地址）
        for em in _EXT_REF_RE.finditer(line):
            full_ref = em.group(1)
            base_part = full_ref.split("#", 1)[0]
            frag = full_ref.split("#", 1)[1] if "#" in full_ref else None
            if base_part.lower() in _CSS_AT_RULES:
                continue
            # 过滤纯域名/邮箱形态（无路径分隔且常见 TLD 无文件扩展）
            if "." not in base_part and "/" not in base_part:
                continue
            external_refs.append({
                "ref": f"@{full_ref}",
                "path": base_part,
                "fragment": frag,
                "line": line_num,
            })

    for sec in sections:
        sec["body"] = "\n".join(sec.pop("body_lines")).strip()

    colors = merged_top.get("colors") if isinstance(merged_top.get("colors"), dict) else {}
    typography = merged_top.get("typography") if isinstance(merged_top.get("typography"), dict) else {}
    rounded = merged_top.get("rounded") if isinstance(merged_top.get("rounded"), dict) else {}
    spacing = merged_top.get("spacing") if isinstance(merged_top.get("spacing"), dict) else {}
    motion = merged_top.get("motion") if isinstance(merged_top.get("motion"), dict) else {}
    components = merged_top.get("components") if isinstance(merged_top.get("components"), dict) else {}
    omitted_raw = merged_top.get("omitted")
    omitted: list[str] = [str(x).strip() for x in omitted_raw] if isinstance(omitted_raw, list) else []
    unknown_keys = [k for k in merged_top.keys() if k not in KNOWN_TOP_KEYS]

    return {
        "version": merged_top.get("version"),
        "name": merged_top.get("name"),
        "description": merged_top.get("description"),
        "frontmatter": frontmatter,
        "colors": colors,
        "typography": typography,
        "rounded": rounded,
        "spacing": spacing,
        "motion": motion,
        "components": components,
        "omitted": omitted,
        "sections": sections,
        "yaml_blocks": yaml_blocks,
        "external_refs": external_refs,
        "duplicate_keys": duplicate_keys,
        "duplicate_sections": duplicate_sections,
        "unknown_keys": unknown_keys,
        "top_key_lines": top_key_lines,
        "raw_top_keys": merged_top,
    }


# ---------------------------------------------------------------------------
# 2. export_design_md
# ---------------------------------------------------------------------------

def _yaml_scalar_dump(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    s = str(val)
    if (
        s == ""
        or any(ch in s for ch in (":", "{", "}", "[", "]", "#", ",", "&", "*", "!", "|", ">", "'", '"', "\n"))
        or s.lower() in ("true", "false", "null", "~")
        or s[0].isspace()
        or s[-1].isspace()
    ):
        escaped = s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ")
        return f'"{escaped}"'
    return s


def _dump_yaml_block(data: dict[str, Any], indent: int = 0) -> list[str]:
    lines: list[str] = []
    pad = "  " * indent
    for k, v in data.items():
        if isinstance(v, dict):
            if not v:
                lines.append(f"{pad}{k}: {{}}")
            else:
                lines.append(f"{pad}{k}:")
                lines.extend(_dump_yaml_block(v, indent + 1))
        elif isinstance(v, list):
            if not v:
                lines.append(f"{pad}{k}: []")
            else:
                lines.append(f"{pad}{k}:")
                for item in v:
                    if isinstance(item, dict):
                        sub = _dump_yaml_block(item, indent + 2)
                        if sub:
                            lines.append(f"{pad}  - {sub[0].lstrip()}")
                            lines.extend(sub[1:])
                    else:
                        lines.append(f"{pad}  - {_yaml_scalar_dump(item)}")
        else:
            lines.append(f"{pad}{k}: {_yaml_scalar_dump(v)}")
    return lines


def _extract_tokens_from_dtcg_dict(raw_doc: dict[str, Any]) -> dict[str, Any]:
    """从 W3C DTCG JSON dict 提取 colors/typography/rounded/spacing/motion 归类字典。"""
    from .dtcg_compiler import _flatten_dtcg_tree, _normalize_hex_str, _stringify_token_value, resolve_dtcg_references

    flat = _flatten_dtcg_tree(raw_doc)
    flat, _, _ = resolve_dtcg_references(flat, strict_cycles=False)

    colors: dict[str, str] = {}
    typography: dict[str, Any] = {}
    rounded: dict[str, str] = {}
    spacing: dict[str, str] = {}
    motion: dict[str, str] = {}

    for tpath, entry in flat.items():
        parts = tpath.split(".")
        if "dark" in parts:
            continue
        val = entry.get("resolved_value", entry.get("raw_value"))
        ttype = str(entry.get("type") or "").lower()
        leaf = parts[-1]
        lower_path = tpath.lower()

        if ttype == "color" or (_normalize_hex_str(val) is not None and "color" in lower_path):
            hx = _normalize_hex_str(val)
            if hx:
                safe_hx = palette.nudge_away_from_tailwind(hx[:7])
                key = leaf.replace("-", "_")
                if key in colors:
                    key = "_".join(p for p in parts if p not in ("color", "colors", "light")).replace("-", "_")
                colors[key or leaf] = safe_hx
        elif ttype in ("fontfamily", "fontsize", "fontweight") or "font" in lower_path or "type" in lower_path:
            if isinstance(val, list):
                typography[leaf.replace("-", "_")] = ", ".join(str(x) for x in val)
            else:
                typography[leaf.replace("-", "_")] = _stringify_token_value(val)
        elif "radius" in lower_path or "rounded" in lower_path:
            rounded[leaf.replace("-", "_")] = _stringify_token_value(val)
        elif "spacing" in lower_path or "space" in lower_path:
            spacing[leaf.replace("-", "_")] = _stringify_token_value(val)
        elif ttype == "duration" or "motion" in lower_path or "duration" in lower_path or "easing" in lower_path:
            motion[leaf.replace("-", "_")] = _stringify_token_value(val)

    # 标准化常用语义色名
    aliases = {
        "bg": "background",
        "fg": "text",
        "ink": "text",
        "accent": "primary",
        "brand": "primary",
        "surface_1": "surface",
    }
    for src_k, dst_k in aliases.items():
        if dst_k not in colors and src_k in colors:
            colors[dst_k] = colors[src_k]

    if "primary" not in colors and colors:
        first_non_neutral = next((hx for hx in colors.values() if not _is_neutral_hex(hx)), None)
        colors["primary"] = first_non_neutral or next(iter(colors.values()))

    return {
        "colors": colors,
        "typography": typography,
        "rounded": rounded,
        "spacing": spacing,
        "motion": motion,
    }


def _tokens_from_palette(palette_name: str | None = None, seed: str | None = None) -> dict[str, Any]:
    from ._core import MONO_FONT_STACK, RADIUS_SCALE, SPACING_SCALE, TYPE_SCALE, _resolve_dual_theme

    pal_name = palette_name or "warm-editorial"
    bundle = _resolve_dual_theme(palette_name=pal_name, seed_hex=seed)
    lv = bundle["light_vars"]
    fonts = bundle["fonts"]

    bg = palette.nudge_away_from_tailwind(lv.get("--bg", "#FAF8F5"))
    surface = palette.nudge_away_from_tailwind(lv.get("--surface", "#FFFFFF"))
    ink = palette.nudge_away_from_tailwind(lv.get("--fg", "#1E1B18"))
    muted = palette.nudge_away_from_tailwind(lv.get("--fg-muted", lv.get("--muted", "#5C5650")))
    border = palette.nudge_away_from_tailwind(lv.get("--border", "#DDD7CE"))
    primary = palette.nudge_away_from_tailwind(lv.get("--accent-btn-bg", lv.get("--accent", "#9A3412")))
    on_primary = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(lv.get("--accent-btn-fg", "#FFFFFF"), primary, dark_bg=True, min_ratio=4.6)
    )
    accent = palette.nudge_away_from_tailwind(lv.get("--accent", primary))
    secondary = palette.nudge_away_from_tailwind(lv.get("--accent-soft", "#F2ECE4"))

    type_map: dict[str, str] = {}
    if isinstance(TYPE_SCALE, dict):
        type_map = {str(k): str(v) for k, v in TYPE_SCALE.items()}
    else:
        for row in TYPE_SCALE:
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                type_map[str(row[0])] = str(row[1])

    radius_map: dict[str, str] = {}
    if isinstance(RADIUS_SCALE, dict):
        radius_map = {str(k): str(v) for k, v in list(RADIUS_SCALE.items())[:5]}
    else:
        for row in list(RADIUS_SCALE)[:5]:
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                radius_map[str(row[0])] = str(row[1])
    if not radius_map:
        radius_map = {"sm": "4px", "md": "8px", "lg": "12px", "full": "9999px"}

    spacing_map: dict[str, str] = {}
    if isinstance(SPACING_SCALE, dict):
        spacing_map = {str(k): str(v) for k, v in list(SPACING_SCALE.items())[:6]}
    else:
        for row in list(SPACING_SCALE)[:6]:
            if isinstance(row, (tuple, list)) and len(row) >= 2:
                spacing_map[str(row[0])] = str(row[1])
    if not spacing_map:
        spacing_map = {"xs": "4px", "sm": "8px", "md": "16px", "lg": "24px", "xl": "32px"}

    return {
        "source_label": bundle.get("source", pal_name),
        "colors": {
            "primary": primary,
            "on_primary": on_primary,
            "accent": accent,
            "secondary": secondary,
            "background": bg,
            "surface": surface,
            "text": ink,
            "muted": muted,
            "border": border,
        },
        "typography": {
            "heading": fonts.get("display", "Georgia, serif"),
            "body": fonts.get("sans", fonts.get("body", "system-ui, sans-serif")),
            "mono": fonts.get("mono", MONO_FONT_STACK),
            "base_size": type_map.get("body", type_map.get("base", "16px")),
            "h1_size": type_map.get("display", type_map.get("h1", "40px")),
            "h2_size": type_map.get("h2", type_map.get("title", "28px")),
            "line_height": "1.6",
        },
        "rounded": radius_map,
        "spacing": spacing_map,
        "motion": {
            "duration_fast": "150ms",
            "duration_base": "240ms",
            "easing": "cubic-bezier(0.22, 1, 0.36, 1)",
        },
    }


def _nudge_nested_colors(node: Any) -> Any:
    if isinstance(node, dict):
        return {k: _nudge_nested_colors(v) for k, v in node.items()}
    hx = _normalize_hex(node)
    return palette.nudge_away_from_tailwind(hx) if hx else node


def _ensure_safe_design_md_model(
    model: dict[str, Any],
    *,
    name: str,
    description: str,
) -> dict[str, Any]:
    colors = _nudge_nested_colors(dict(model.get("colors") or {}))

    if "primary" not in colors:
        colors["primary"] = palette.nudge_away_from_tailwind("#8C3B2B")
    if "background" not in colors:
        colors["background"] = palette.nudge_away_from_tailwind("#FAF7F2")
    if "surface" not in colors:
        colors["surface"] = palette.nudge_away_from_tailwind("#F3EFE8")
    if "text" not in colors:
        colors["text"] = palette.nudge_away_from_tailwind("#201C18")
    if "muted" not in colors:
        colors["muted"] = palette.nudge_away_from_tailwind("#5E574F")
    if "border" not in colors:
        colors["border"] = palette.nudge_away_from_tailwind("#D8D1C7")
    if "on_primary" not in colors:
        prim_rgb = palette.parse_hex(colors["primary"])
        is_dark_prim = palette.relative_luminance(prim_rgb) < 0.35
        base_fg = "#FAF7F2" if is_dark_prim else "#1E1B18"
        colors["on_primary"] = palette.nudge_away_from_tailwind(
            palette.ensure_contrast(base_fg, colors["primary"], dark_bg=is_dark_prim, min_ratio=4.6)
        )
    # 保证 primary 与 on_primary 对比度达标
    if palette.contrast_ratio(palette.parse_hex(colors["on_primary"]), palette.parse_hex(colors["primary"])) < 4.5:
        prim_rgb = palette.parse_hex(colors["primary"])
        is_dark_prim = palette.relative_luminance(prim_rgb) < 0.35
        cand = "#FFFFFF" if is_dark_prim else "#171412"
        colors["on_primary"] = palette.ensure_contrast(cand, colors["primary"], dark_bg=is_dark_prim, min_ratio=4.6)

    typography = dict(model.get("typography") or {})
    typography.setdefault("heading", "Georgia, 'Noto Serif SC', serif")
    typography.setdefault("body", "'Inter', 'Noto Sans SC', system-ui, sans-serif")
    typography.setdefault("base_size", "16px")
    typography.setdefault("line_height", "1.6")

    rounded = dict(model.get("rounded") or {})
    if not rounded:
        rounded = {"sm": "4px", "md": "8px", "lg": "12px", "full": "9999px"}

    spacing = dict(model.get("spacing") or {})
    if not spacing:
        spacing = {"xs": "4px", "sm": "8px", "md": "16px", "lg": "24px", "xl": "32px"}

    motion = dict(model.get("motion") or {})
    if not motion:
        motion = {
            "duration_fast": "150ms",
            "duration_base": "240ms",
            "easing": "cubic-bezier(0.22, 1, 0.36, 1)",
        }

    # 组件定义显式引用 colors/rounded/spacing/typography 以避免 orphaned-tokens
    components: dict[str, Any] = dict(model.get("components") or {})
    if not components:
        r_md = f"{{rounded.{next(iter(rounded))}}}"
        sp_md = f"{{spacing.{next(iter(spacing))}}}"
        components = {
            "button": {
                "backgroundColor": "{colors.primary}",
                "textColor": "{colors.on_primary}",
                "borderRadius": r_md,
                "padding": sp_md,
            },
            "card": {
                "backgroundColor": "{colors.surface}",
                "textColor": "{colors.text}",
                "borderColor": "{colors.border}",
                "borderRadius": r_md,
                "padding": sp_md,
            },
            "page": {
                "backgroundColor": "{colors.background}",
                "textColor": "{colors.text}",
            },
        }
        # 确保额外定义的色板令牌（含嵌套分组叶子路径）均被组件引用，避免导出即产生孤立令牌
        referenced = " ".join(json.dumps(components))
        extra_refs: dict[str, str] = {}
        flat_colors = _flatten_dict(colors)
        for ck in flat_colors.keys():
            ref = f"{{colors.{ck}}}"
            if ref not in referenced:
                extra_refs[ck] = ref
        if extra_refs:
            components["badge"] = {
                "backgroundColor": "{colors.surface}",
                "textColor": "{colors.text}",
                "borderColor": "{colors.border}",
                "description": "Semantic token bindings: " + ", ".join(extra_refs.values()),
            }

    return {
        "version": "1.0.0",
        "name": _sanitize_extracted_text(name, max_len=80) or "Design System",
        "description": _sanitize_extracted_text(description, max_len=200) or "Editorial, accessible design system generated by yf-design.",
        "colors": colors,
        "typography": typography,
        "rounded": rounded,
        "spacing": spacing,
        "motion": motion,
        "components": components,
    }


def export_design_md(
    source: dict[str, Any] | Path | str | None = None,
    *,
    name: str | None = None,
    description: str | None = None,
    palette_name: str | None = None,
    seed: str | None = None,
) -> str:
    """将 W3C DTCG tokens dict/JSON 路径，或 palette/seed 生成的色板导出为合法 DESIGN.md。"""
    model: dict[str, Any]
    inferred_name = name

    if isinstance(source, dict):
        # 兼容直接传入已归类 design_md model 或 W3C DTCG dict
        if "colors" in source and isinstance(source["colors"], dict) and not any(
            isinstance(v, dict) and "$value" in v for v in source["colors"].values()
        ):
            model = dict(source)
            inferred_name = inferred_name or str(source.get("name") or "") or None
        else:
            model = _extract_tokens_from_dtcg_dict(source)
    elif isinstance(source, (Path, str)) and str(source).strip():
        p = Path(source)
        if p.is_file():
            raw_doc = read_json(p)
            if not isinstance(raw_doc, dict):
                raise ValueError("DTCG 令牌文件顶层必须是 JSON 对象。")
            model = _extract_tokens_from_dtcg_dict(raw_doc)
            inferred_name = inferred_name or p.stem
        else:
            # 允许将 source 字符串作为 palette 名回退
            model = _tokens_from_palette(palette_name=palette_name or str(source), seed=seed)
            inferred_name = inferred_name or str(source)
    else:
        model = _tokens_from_palette(palette_name=palette_name, seed=seed)
        inferred_name = inferred_name or (f"Seed {seed}" if seed else (palette_name or "yf-design"))

    doc = _ensure_safe_design_md_model(
        model,
        name=inferred_name or "yf-design System",
        description=description or "Curated anti-AI-slop design system with verified WCAG contrast.",
    )

    fm_lines = ["---"] + _dump_yaml_block(doc) + ["---", ""]
    c = doc["colors"]
    t = doc["typography"]
    sp = doc["spacing"]
    rd = doc["rounded"]
    mo = doc["motion"]

    color_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _flatten_dict(c).items())
    type_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _flatten_dict(t).items())
    space_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _flatten_dict(sp).items())
    radius_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _flatten_dict(rd).items())
    motion_rows = "\n".join(f"| `{k}` | `{v}` |" for k, v in _flatten_dict(mo).items())

    sections_md = [
        f"## Overview\n\n**{doc['name']}** — {doc['description']}\n",
        f"## Colors\n\n| Token | Value |\n| --- | --- |\n{color_rows}\n",
        f"## Typography\n\n| Token | Value |\n| --- | --- |\n{type_rows}\n",
        f"## Layout\n\nUse an explicit spacing rhythm with generous negative space and clear hierarchy.\n\n| Token | Value |\n| --- | --- |\n{space_rows}\n",
        "## Elevation & Depth\n\nPrefer tonal surface stepping and crisp hairline borders (`1px solid {colors.border}`) over heavy blur shadows.\n",
        f"## Shapes\n\nKeep radii consistent and concentric across nested surfaces.\n\n| Token | Value |\n| --- | --- |\n{radius_rows}\n",
        f"## Motion & Micro-interaction\n\nUse restrained, physical easing curves and respect `prefers-reduced-motion: reduce`.\n\n| Token | Value |\n| --- | --- |\n{motion_rows}\n",
        "## Voice & Content Strategy\n\nWrite concise, concrete, domain-accurate copy. Avoid filler adjectives and vague marketing slogans.\n",
        "## Components\n\nCore primitives bind directly to semantic tokens:\n- **Button**: background `{colors.primary}`, text `{colors.on_primary}` (WCAG AA >= 4.5:1 verified).\n- **Card**: background `{colors.surface}`, text `{colors.text}`, border `{colors.border}`.\n- **Page**: background `{colors.background}`, text `{colors.text}`.\n",
        "## Do's and Don'ts\n\n- **Do**: Maintain WCAG AA 4.5:1 contrast for body and button text.\n- **Do**: Reference semantic tokens instead of hard-coded literals.\n- **Don't**: Use default Tailwind slate/blue/orange palettes or purple-blue-pink gradients.\n- **Don't**: Mix unrelated font families or arbitrary spacing values.\n",
    ]

    return "\n".join(fm_lines + sections_md)


# ---------------------------------------------------------------------------
# 3. design_md_to_dtcg
# ---------------------------------------------------------------------------

def _rewrite_ref_to_dtcg(val: Any) -> Any:
    if not isinstance(val, str):
        return val

    def _repl(m: re.Match[str]) -> str:
        path = m.group(1)
        if path.startswith("colors."):
            return "{color." + path[len("colors."):] + "}"
        return m.group(0)

    return _TOKEN_REF_RE.sub(_repl, val)


def _infer_type_for_domain(domain: str, key: str, val: Any) -> str:
    if domain == "colors":
        return "color"
    if domain == "rounded" or domain == "spacing":
        return "dimension"
    if domain == "typography":
        kl = key.lower()
        if "weight" in kl:
            return "fontWeight"
        if "size" in kl:
            return "dimension"
        if "line" in kl:
            return "number"
        return "fontFamily"
    if domain == "motion":
        kl = key.lower()
        if "duration" in kl:
            return "duration"
        if "easing" in kl:
            return "cubicBezier"
        return "other"
    if isinstance(val, str) and _HEX_RE.fullmatch(val.strip()):
        return "color"
    if isinstance(val, str) and _DIM_RE.fullmatch(val.strip()):
        return "dimension"
    return "other"


def _nested_to_dtcg(node: dict[str, Any], domain: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in node.items():
        if isinstance(v, dict):
            out[str(k)] = _nested_to_dtcg(v, domain)
        else:
            out[str(k)] = {
                "$value": _rewrite_ref_to_dtcg(v),
                "$type": _infer_type_for_domain(domain, str(k), v),
            }
    return out


def design_md_to_dtcg(text: str) -> dict[str, Any]:
    """将 DESIGN.md 转为标准 W3C DTCG tokens dict（$value/$type 结构）。"""
    parsed = parse_design_md(text)
    dtcg: dict[str, Any] = {
        "$extensions": {
            "design_md": {
                "name": parsed.get("name") or "Design System",
                "version": str(parsed.get("version") or "1.0.0"),
            }
        }
    }
    if parsed.get("description"):
        dtcg["$description"] = str(parsed["description"])

    domain_map = (
        ("colors", "color"),
        ("typography", "typography"),
        ("rounded", "rounded"),
        ("spacing", "spacing"),
        ("motion", "motion"),
        ("components", "components"),
    )
    for src_domain, dst_domain in domain_map:
        src_val = parsed.get(src_domain)
        if isinstance(src_val, dict) and src_val:
            dtcg[dst_domain] = _nested_to_dtcg(src_val, src_domain)
    return dtcg


# ---------------------------------------------------------------------------
# 4. lint_design_md（完整 11 条规则）
# ---------------------------------------------------------------------------

def _resolve_token_path(ref: str, parsed: dict[str, Any]) -> tuple[bool, Any]:
    raw_top = parsed.get("raw_top_keys") or {}
    parts = ref.split(".")
    cur: Any = raw_top
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return False, None
    return True, cur


def _resolve_ref_to_hex(val: Any, parsed: dict[str, Any], depth: int = 0) -> str | None:
    if depth > 8 or not isinstance(val, str):
        return None
    s = val.strip()
    hx = _normalize_hex(s)
    if hx:
        return hx
    m = _TOKEN_REF_RE.fullmatch(s)
    if m:
        found, target = _resolve_token_path(m.group(1), parsed)
        if found:
            return _resolve_ref_to_hex(target, parsed, depth + 1)
    return None


def _collect_refs_in_obj(obj: Any, prefix: str = "") -> list[tuple[str, str]]:
    """收集对象中所有 `{path.to.token}` 引用，返回 [(location, ref_path), ...]。"""
    refs: list[tuple[str, str]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            loc = f"{prefix}.{k}" if prefix else str(k)
            refs.extend(_collect_refs_in_obj(v, loc))
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            refs.extend(_collect_refs_in_obj(item, f"{prefix}[{i}]"))
    elif isinstance(obj, str):
        for m in _TOKEN_REF_RE.finditer(obj):
            refs.append((prefix, m.group(1)))
    return refs


def _check_contrast_pairs_in_components(
    components: dict[str, Any],
    parsed: dict[str, Any],
    findings: list[dict[str, Any]],
) -> None:
    def _walk(node: dict[str, Any], comp_path: str) -> None:
        if "backgroundColor" in node and "textColor" in node:
            bg_hex = _resolve_ref_to_hex(node["backgroundColor"], parsed)
            fg_hex = _resolve_ref_to_hex(node["textColor"], parsed)
            if bg_hex and fg_hex:
                ratio = palette.contrast_ratio(palette.parse_hex(fg_hex), palette.parse_hex(bg_hex))
                if ratio < 4.5:
                    findings.append({
                        "code": "contrast-ratio",
                        "severity": "warning",
                        "source": "design-md",
                        "message": (
                            f"组件 `{comp_path}` 对比度 {ratio:.2f}:1 低于 WCAG AA 4.5:1 "
                            f"（text={fg_hex}, bg={bg_hex}）。"
                        ),
                        "fix": "调整 textColor 或 backgroundColor 使其未舍入对比度 >= 4.5:1。",
                    })
        for k, v in node.items():
            if isinstance(v, dict):
                _walk(v, f"{comp_path}.{k}" if comp_path else str(k))

    if isinstance(components, dict):
        _walk(components, "")


def lint_design_md(
    text: str,
    *,
    base_dir: Path | str | None = None,
    sarif_out: Path | str | None = None,
    source_file: Path | str | None = None,
) -> dict[str, Any]:
    """执行 Google DESIGN.md 11 条规则校验并可选导出 OASIS SARIF 2.1.0。"""
    parsed = parse_design_md(text)
    findings: list[dict[str, Any]] = []

    colors = parsed["colors"]
    typography = parsed["typography"]
    rounded = parsed["rounded"]
    spacing = parsed["spacing"]
    motion = parsed["motion"]
    components = parsed["components"]
    omitted = parsed["omitted"]
    top_lines = parsed["top_key_lines"]

    # 1. broken-ref (error): 未解析 {token}、未知组件子属性告警、外部 @path 缺失或穿越
    all_token_refs = _collect_refs_in_obj(parsed["raw_top_keys"])
    referenced_color_paths: set[str] = set()
    for loc, ref_path in all_token_refs:
        found, _ = _resolve_token_path(ref_path, parsed)
        if not found:
            findings.append({
                "code": "broken-ref",
                "severity": "error",
                "source": "design-md",
                "message": f"`{loc}` 引用了未定义令牌 `{{{ref_path}}}`。",
                "fix": f"在 frontmatter 中定义 `{ref_path}` 或修正引用路径。",
            })
        elif ref_path.startswith("colors.") and loc.startswith("components"):
            referenced_color_paths.add(ref_path[len("colors."):])

    # 未知组件子属性告警
    if isinstance(components, dict):
        for comp_name, comp_cfg in components.items():
            if not isinstance(comp_cfg, dict):
                continue
            for prop_name, prop_val in comp_cfg.items():
                if not isinstance(prop_val, dict) and prop_name not in KNOWN_COMPONENT_PROPS:
                    findings.append({
                        "code": "broken-ref",
                        "severity": "warning",
                        "source": "design-md",
                        "message": f"组件 `{comp_name}` 包含未知子属性 `{prop_name}`。",
                        "fix": "使用标准组件属性（如 backgroundColor/textColor/borderColor/borderRadius/padding）。",
                    })

    # 外部 @path 引用校验
    base_path = Path(base_dir).resolve() if base_dir is not None else None
    for ext in parsed["external_refs"]:
        rel_p = ext["path"]
        if base_path is not None:
            cand = (base_path / rel_p).resolve()
            try:
                cand.relative_to(base_path)
            except ValueError:
                findings.append({
                    "code": "broken-ref",
                    "severity": "error",
                    "source": "design-md",
                    "line": ext["line"],
                    "message": f"外部引用 `{ext['ref']}` 发生路径穿越，越出 base_dir。",
                    "fix": "改为 base_dir 目录内的相对路径。",
                })
                continue
            if not cand.exists():
                findings.append({
                    "code": "broken-ref",
                    "severity": "error",
                    "source": "design-md",
                    "line": ext["line"],
                    "message": f"外部引用 `{ext['ref']}` 指向的文件不存在：{rel_p}。",
                    "fix": "确认目标文件存在或移除失效的 @path 引用。",
                })

    # 2. missing-primary (warning)
    flat_colors = _flatten_dict(colors) if colors else {}
    if colors:
        has_primary = any(
            k.lower() == "primary" or k.lower().endswith(".primary")
            for k in flat_colors.keys()
        )
        if not has_primary:
            findings.append({
                "code": "missing-primary",
                "severity": "warning",
                "source": "design-md",
                "line": top_lines.get("colors"),
                "message": "已定义 `colors` 但缺少 `primary` 主色令牌。",
                "fix": "在 `colors` 下补充 `primary` 品牌主色。",
            })

    # 3. contrast-ratio (warning)
    _check_contrast_pairs_in_components(components, parsed, findings)

    # 4. orphaned-tokens (warning)
    if flat_colors:
        comp_json = json.dumps(components, ensure_ascii=False)
        orphaned: list[str] = []
        for ck, cv in flat_colors.items():
            hex_v = _normalize_hex(cv)
            if ck in referenced_color_paths:
                continue
            if f"{{colors.{ck}}}" in comp_json:
                continue
            if hex_v and hex_v.lower() in comp_json.lower():
                continue
            orphaned.append(ck)
        if orphaned:
            findings.append({
                "code": "orphaned-tokens",
                "severity": "warning",
                "source": "design-md",
                "line": top_lines.get("colors"),
                "message": f"检出 {len(orphaned)} 个未被任何组件引用的颜色令牌：{', '.join(orphaned[:10])}。",
                "fix": "在 `components` 中引用这些语义色或精简冗余色值。",
            })

    # 5. token-summary (info)
    counts = {
        "colors": len(_flatten_dict(colors)) if colors else 0,
        "typography": len(_flatten_dict(typography)) if typography else 0,
        "rounded": len(_flatten_dict(rounded)) if rounded else 0,
        "spacing": len(_flatten_dict(spacing)) if spacing else 0,
        "motion": len(_flatten_dict(motion)) if motion else 0,
        "components": len(components) if isinstance(components, dict) else 0,
    }
    findings.append({
        "code": "token-summary",
        "severity": "info",
        "source": "design-md",
        "message": (
            f"令牌计数：colors={counts['colors']}, typography={counts['typography']}, "
            f"rounded={counts['rounded']}, spacing={counts['spacing']}, "
            f"motion={counts['motion']}, components={counts['components']}。"
        ),
    })

    # 6. missing-sections (info)
    has_other_tokens = any(counts[k] > 0 for k in ("colors", "typography", "motion", "components"))
    if has_other_tokens:
        missing_layout_toks = [k for k in ("spacing", "rounded") if counts[k] == 0]
        if missing_layout_toks:
            findings.append({
                "code": "missing-sections",
                "severity": "info",
                "source": "design-md",
                "message": f"已定义其他令牌，但缺少 {', '.join(missing_layout_toks)} 分区。",
                "fix": "补充 spacing 与 rounded 尺度令牌以保持视觉几何一致。",
            })

    # 7. missing-typography (warning)
    if colors and not typography:
        findings.append({
            "code": "missing-typography",
            "severity": "warning",
            "source": "design-md",
            "message": "已定义 `colors` 但缺少 `typography` 字体排印令牌。",
            "fix": "补充 `typography`（heading/body/base_size/line_height）。",
        })

    # 8. section-order (warning)
    canonical_order_idx = {name: i for i, name in enumerate(CANONICAL_SECTIONS)}
    last_idx = -1
    last_heading = ""
    for sec in parsed["sections"]:
        canon = sec["canonical"]
        if canon is None:
            continue
        cur_idx = canonical_order_idx[canon]
        if cur_idx < last_idx:
            findings.append({
                "code": "section-order",
                "severity": "warning",
                "source": "design-md",
                "line": sec["line"],
                "message": f"章节 `## {sec['heading']}`（映射 `{canon}`）位于 `{last_heading}` 之后，违反规范顺序。",
                "fix": f"按规范顺序调整章节：{' -> '.join(CANONICAL_SECTIONS)}。",
            })
        else:
            last_idx = cur_idx
            last_heading = sec["heading"]

    for dup_sec in parsed["duplicate_sections"]:
        findings.append({
            "code": "section-order",
            "severity": "warning",
            "source": "design-md",
            "message": f"检出重复的 `## {dup_sec}` 章节标题。",
            "fix": "合并重复章节为单个唯一标题。",
        })

    # 9. unknown-key (warning) & 10. token-like-ignored (warning)
    raw_top = parsed["raw_top_keys"]
    for uk in parsed["unknown_keys"]:
        hint = TOP_KEY_TYPO_HINTS.get(uk.lower())
        fix_msg = f"疑似拼写错误，是否应为 `{hint}`？" if hint else "移除或改为标准顶级键。"
        findings.append({
            "code": "unknown-key",
            "severity": "warning",
            "source": "design-md",
            "line": top_lines.get(uk),
            "message": f"未知顶级 YAML 键 `{uk}`。" + (f"（建议改为 `{hint}`）" if hint else ""),
            "fix": fix_msg,
        })
        if _value_looks_token_like(raw_top.get(uk)):
            findings.append({
                "code": "token-like-ignored",
                "severity": "warning",
                "source": "design-md",
                "line": top_lines.get(uk),
                "message": f"未知顶级键 `{uk}` 包含色值或尺寸等令牌样值，将被忽略。",
                "fix": "将令牌迁入标准分区（colors/spacing/rounded/typography/motion）。",
            })

    for dup_k in parsed["duplicate_keys"]:
        findings.append({
            "code": "unknown-key",
            "severity": "warning",
            "source": "design-md",
            "message": f"检出重复的顶级 YAML 键 `{dup_k}`。",
            "fix": "合并或移除重复键以防静默覆盖。",
        })

    # 11. omitted-rules (info)
    present_canonical = {sec["canonical"] for sec in parsed["sections"] if sec["canonical"]}
    for item in omitted:
        canon = _canonical_section_name(item)
        if canon is None:
            findings.append({
                "code": "omitted-rules",
                "severity": "info",
                "source": "design-md",
                "message": f"`omitted` 列表包含未知章节名 `{item}`。",
                "fix": f"使用规范章节名：{', '.join(CANONICAL_SECTIONS)}。",
            })
        elif canon in present_canonical:
            findings.append({
                "code": "omitted-rules",
                "severity": "info",
                "source": "design-md",
                "message": f"`omitted` 列表包含冗余章节 `{item}`（正文中已存在 `{canon}`）。",
                "fix": "从 `omitted` 列表中移除已编写的章节。",
            })

    errors = sum(1 for f in findings if f["severity"] == "error")
    warnings = sum(1 for f in findings if f["severity"] == "warning")
    infos = sum(1 for f in findings if f["severity"] == "info")

    file_label = str(source_file) if source_file is not None else "DESIGN.md"
    for f in findings:
        f.setdefault("file", file_label)

    sarif_path_str: str | None = None
    if sarif_out is not None:
        sp = write_sarif_log(sarif_out, findings, tool_name="yf-design design-md")
        sarif_path_str = str(sp)

    return {
        "ok": errors == 0,
        "summary": {
            "errors": errors,
            "warnings": warnings,
            "infos": infos,
            "token_counts": counts,
        },
        "findings": findings,
        "design_system": parsed,
        "sarif_out": sarif_path_str,
    }


# ---------------------------------------------------------------------------
# 5. diff_design_md
# ---------------------------------------------------------------------------

def diff_design_md(before_text: str, after_text: str) -> dict[str, Any]:
    """比对两版 DESIGN.md，输出各域 tokens 增删改与 findings 回归判定。"""
    before_lint = lint_design_md(before_text)
    after_lint = lint_design_md(after_text)
    b_ds = before_lint["design_system"]
    a_ds = after_lint["design_system"]

    token_diff: dict[str, dict[str, Any]] = {}
    for domain in TOKEN_DOMAINS:
        b_flat = _flatten_dict(b_ds.get(domain) or {})
        a_flat = _flatten_dict(a_ds.get(domain) or {})
        added = {k: a_flat[k] for k in sorted(a_flat.keys() - b_flat.keys())}
        removed = {k: b_flat[k] for k in sorted(b_flat.keys() - a_flat.keys())}
        modified = {
            k: {"before": b_flat[k], "after": a_flat[k]}
            for k in sorted(a_flat.keys() & b_flat.keys())
            if a_flat[k] != b_flat[k]
        }
        token_diff[domain] = {
            "added": added,
            "removed": removed,
            "modified": modified,
        }

    b_sum = before_lint["summary"]
    a_sum = after_lint["summary"]
    delta = {
        "errors": a_sum["errors"] - b_sum["errors"],
        "warnings": a_sum["warnings"] - b_sum["warnings"],
        "infos": a_sum["infos"] - b_sum["infos"],
    }
    regression = bool(delta["errors"] > 0 or delta["warnings"] > 0)

    return {
        "ok": not regression,
        "tokens": token_diff,
        "findings": {
            "before": {k: b_sum[k] for k in ("errors", "warnings", "infos")},
            "after": {k: a_sum[k] for k in ("errors", "warnings", "infos")},
            "delta": delta,
        },
        "regression": regression,
    }


# ---------------------------------------------------------------------------
# 6. extract_design_md（源码模式 + 渲染页模式）
# ---------------------------------------------------------------------------

_RENDER_PROBE_JS = r"""() => {
  const pick = (sel) => {
    const el = document.querySelector(sel);
    if (!el) return null;
    const cs = getComputedStyle(el);
    return {
      color: cs.color,
      backgroundColor: cs.backgroundColor,
      borderColor: cs.borderColor,
      borderRadius: cs.borderRadius,
      fontFamily: cs.fontFamily,
      fontSize: cs.fontSize,
      fontWeight: cs.fontWeight,
      lineHeight: cs.lineHeight,
      padding: cs.padding,
    };
  };
  const parseRgbNeutral = (str) => {
    const m = (str || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)/i);
    if (!m) return true;
    const r = Number(m[1]), g = Number(m[2]), b = Number(m[3]);
    return (Math.max(r, g, b) - Math.min(r, g, b)) < 24;
  };
  const buttons = Array.from(document.querySelectorAll('button, [role="button"], a.btn, input[type="submit"]'));
  let bestBtn = null;
  let bestScore = -1;
  for (const btn of buttons) {
    const rect = btn.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    const cs = getComputedStyle(btn);
    const inMain = btn.closest('main, article, [role="main"]') ? 1 : 0;
    const nonNeutral = !parseRgbNeutral(cs.backgroundColor) ? 1 : 0;
    const area = rect.width * rect.height;
    const score = inMain * 4 + nonNeutral * 2 + Math.min(area / 10000, 1);
    if (score > bestScore) {
      bestScore = score;
      bestBtn = {
        score,
        color: cs.color,
        backgroundColor: cs.backgroundColor,
        borderColor: cs.borderColor,
        borderRadius: cs.borderRadius,
        padding: cs.padding,
        fontFamily: cs.fontFamily,
        fontSize: cs.fontSize,
      };
    }
  }
  const spacingSet = new Set();
  for (const el of Array.from(document.querySelectorAll('section, main, article, div, header, footer')).slice(0, 60)) {
    const cs = getComputedStyle(el);
    for (const v of [cs.paddingTop, cs.marginBottom, cs.gap]) {
      if (v && v !== '0px' && v !== 'normal') spacingSet.add(v);
    }
  }
  const customProps = {};
  const rootCs = getComputedStyle(document.documentElement);
  for (let i = 0; i < rootCs.length; i++) {
    const p = rootCs[i];
    if (p.startsWith('--') && !p.startsWith('--tw-')) {
      const val = rootCs.getPropertyValue(p).trim();
      if (val) customProps[p] = val;
    }
  }
  return {
    title: document.title || '',
    colorScheme: getComputedStyle(document.documentElement).colorScheme || 'light',
    body: pick('body'),
    h1: pick('h1'),
    h2: pick('h2'),
    link: pick('a'),
    button: bestBtn,
    card: pick('.card, [class*="card"], article'),
    spacingSamples: Array.from(spacingSet).slice(0, 12),
    customProps,
  };
}"""


def _classify_colors_for_model(color_counts: dict[str, int]) -> dict[str, str]:
    if not color_counts:
        return {}
    sorted_hexes = [k for k, _ in sorted(color_counts.items(), key=lambda kv: (-kv[1], kv[0]))]
    light_neutrals: list[str] = []
    dark_neutrals: list[str] = []
    chromatics: list[str] = []
    for hx in sorted_hexes:
        L, C, _ = palette.hex_to_oklch(hx)
        if C < 0.04:
            if L >= 0.72:
                light_neutrals.append(hx)
            elif L <= 0.35:
                dark_neutrals.append(hx)
        else:
            chromatics.append(hx)

    out: dict[str, str] = {}
    if chromatics:
        out["primary"] = chromatics[0]
        if len(chromatics) > 1:
            out["accent"] = chromatics[1]
    if light_neutrals:
        out["background"] = light_neutrals[0]
        if len(light_neutrals) > 1:
            out["surface"] = light_neutrals[1]
    if dark_neutrals:
        out["text"] = dark_neutrals[0]
        if len(dark_neutrals) > 1:
            out["muted"] = dark_neutrals[1]
    # 补充未分类高频色
    for idx, hx in enumerate(sorted_hexes[:8]):
        if hx not in out.values():
            out[f"token_{idx + 1}"] = hx
    return out


def _extract_from_source(target: Path, name: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    from _ui_audit.css_health import (
        _cluster_near_duplicate_colors,
        _collect_css_health_sources,
        _extract_colors_from_value,
        _extract_css_rules,
    )

    files: list[Path] = []
    if target.is_file():
        files = [target]
    elif target.is_dir():
        for child in sorted(target.rglob("*")):
            if child.is_file() and child.suffix.lower() in _SOURCE_SCAN_EXTS:
                if any(part in _SKIP_DIRS for part in child.parts):
                    continue
                files.append(child)
    else:
        raise FileNotFoundError(f"找不到提取目标：{target}")

    css_files, css_chunks = _collect_css_health_sources([target])
    color_counts: dict[str, int] = {}
    font_families: list[str] = []
    font_sizes: list[str] = []
    radii: list[str] = []
    spacings: list[str] = []
    custom_props: dict[str, str] = {}

    spacing_props = {
        "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
        "padding", "padding-top", "padding-right", "padding-bottom", "padding-left",
        "gap", "row-gap", "column-gap",
    }

    for _, css_text in css_chunks:
        for _, body in _extract_css_rules(css_text):
            for raw_decl in body.split(";"):
                decl = raw_decl.strip()
                if ":" not in decl:
                    continue
                prop_raw, val_raw = decl.split(":", 1)
                prop = prop_raw.strip()
                val = re.sub(r"!\s*important\b", "", val_raw, flags=re.IGNORECASE).strip()
                if not prop or not val:
                    continue
                if prop.startswith("--"):
                    # 跳过 Tailwind 工具变量
                    if prop.startswith("--tw-"):
                        continue
                    custom_props[prop] = val
                for c in _extract_colors_from_value(val):
                    color_counts[c] = color_counts.get(c, 0) + 1
                pl = prop.lower()
                if pl == "font-family" and val not in font_families:
                    font_families.append(_sanitize_extracted_text(val, max_len=100))
                elif pl == "font-size" and val not in font_sizes and not val.startswith("var("):
                    font_sizes.append(val)
                elif pl == "border-radius" and val not in radii and not val.startswith("var("):
                    radii.append(val)
                elif pl in spacing_props:
                    for tok in val.split():
                        if _DIM_RE.fullmatch(tok) and tok != "0px" and tok not in spacings:
                            spacings.append(tok)

    # JSON / JS / TS Tailwind 配置补充色彩与字体提取
    for f in files:
        if f.suffix.lower() in {".json", ".js", ".ts", ".mjs", ".cjs"}:
            txt = f.read_text(encoding="utf-8", errors="replace")
            for hm in _HEX_ANY_RE.finditer(txt):
                hx = _normalize_hex(hm.group(0))
                if hx:
                    color_counts[hx] = color_counts.get(hx, 0) + 1

    # 近重复色 CIE Lab ΔE 聚类去重
    unique_colors = sorted(color_counts.keys())
    clusters = _cluster_near_duplicate_colors(unique_colors, 5.0)
    dedup_counts = dict(color_counts)
    for cl in clusters:
        members = cl["colors"]
        rep = max(members, key=lambda hx: dedup_counts.get(hx, 0))
        for m in members:
            if m != rep:
                dedup_counts[rep] = dedup_counts.get(rep, 0) + dedup_counts.pop(m, 0)

    classified = _classify_colors_for_model(dedup_counts)
    typography: dict[str, str] = {}
    if font_families:
        typography["body"] = font_families[0]
        typography["heading"] = font_families[1] if len(font_families) > 1 else font_families[0]
    if font_sizes:
        typography["base_size"] = font_sizes[0]
    rounded = {f"r{i + 1}": r for i, r in enumerate(radii[:5])}
    spacing = {f"s{i + 1}": s for i, s in enumerate(spacings[:6])}

    model = {
        "name": name or target.stem or "Extracted System",
        "description": f"Extracted from source ({len(files)} files scanned, {len(unique_colors)} raw colors deduplicated to {len(dedup_counts)}).",
        "colors": classified,
        "typography": typography,
        "rounded": rounded,
        "spacing": spacing,
    }
    stats = {
        "files_scanned": len(files),
        "css_sources": len(css_files),
        "raw_colors": len(unique_colors),
        "dedup_colors": len(dedup_counts),
        "clusters_merged": len(clusters),
        "custom_props_count": len(custom_props),
    }
    return model, stats


def _extract_from_rendered_html(target: Path, name: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    from _common import open_browser

    with open_browser() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        try:
            page.goto(target.resolve().as_uri(), wait_until="load", timeout=15000)
            try:
                page.wait_for_load_state("networkidle", timeout=3000)
            except Exception:
                pass
            probe = page.evaluate(_RENDER_PROBE_JS)
        finally:
            page.close()

    body = probe.get("body") or {}
    h1 = probe.get("h1") or {}
    btn = probe.get("button") or {}
    card = probe.get("card") or {}
    custom_props = probe.get("customProps") or {}

    bg_hex = _normalize_css_color(body.get("backgroundColor"), "#FFFFFF") or "#FAF7F2"
    text_hex = _normalize_css_color(body.get("color"), bg_hex) or "#201C18"
    surface_hex = _normalize_css_color(card.get("backgroundColor"), bg_hex) or bg_hex
    border_hex = _normalize_css_color(card.get("borderColor"), bg_hex) or "#D8D1C7"
    btn_bg = _normalize_css_color(btn.get("backgroundColor"), bg_hex)
    btn_fg = _normalize_css_color(btn.get("color"), btn_bg or bg_hex)
    link_c = _normalize_css_color((probe.get("link") or {}).get("color"), bg_hex)

    colors: dict[str, str] = {
        "background": bg_hex,
        "surface": surface_hex,
        "text": text_hex,
        "border": border_hex,
    }
    if btn_bg:
        colors["primary"] = btn_bg
    elif link_c:
        colors["primary"] = link_c
    if btn_fg:
        colors["on_primary"] = btn_fg

    typography: dict[str, str] = {}
    if h1.get("fontFamily"):
        typography["heading"] = _sanitize_extracted_text(h1["fontFamily"], max_len=100)
    if body.get("fontFamily"):
        typography["body"] = _sanitize_extracted_text(body["fontFamily"], max_len=100)
    if body.get("fontSize"):
        typography["base_size"] = _sanitize_extracted_text(body["fontSize"], max_len=32)
    if h1.get("fontSize"):
        typography["h1_size"] = _sanitize_extracted_text(h1["fontSize"], max_len=32)
    if body.get("lineHeight"):
        typography["line_height"] = _sanitize_extracted_text(body["lineHeight"], max_len=32)

    rounded: dict[str, str] = {}
    if btn.get("borderRadius"):
        rounded["button"] = _sanitize_extracted_text(btn["borderRadius"], max_len=32)
    if card.get("borderRadius"):
        rounded["card"] = _sanitize_extracted_text(card["borderRadius"], max_len=32)

    spacing_samples = probe.get("spacingSamples") or []
    spacing = {f"s{i + 1}": _sanitize_extracted_text(v, max_len=32) for i, v in enumerate(spacing_samples[:6])}

    safe_title = _sanitize_extracted_text(probe.get("title"), max_len=80)
    model = {
        "name": name or safe_title or target.stem or "Rendered Design System",
        "description": f"Extracted from rendered HTML ({probe.get('colorScheme', 'light')} mode).",
        "colors": colors,
        "typography": typography,
        "rounded": rounded,
        "spacing": spacing,
    }
    stats = {
        "color_scheme": probe.get("colorScheme", "light"),
        "spacing_samples": len(spacing_samples),
        "custom_props_count": len(custom_props),
        "button_score": round(float(btn.get("score", 0.0)), 2) if btn else None,
    }
    return model, stats


def extract_design_md(
    target: Path | str,
    *,
    render: bool = False,
    name: str | None = None,
    out_path: Path | str | None = None,
) -> dict[str, Any]:
    """从源码目录/文件或本地渲染页反推生成规范 DESIGN.md。"""
    tpath = Path(target)
    if not tpath.exists():
        raise FileNotFoundError(f"找不到提取目标：{tpath}")

    fallback_note: str | None = None
    if render and tpath.is_file() and tpath.suffix.lower() in {".html", ".htm"}:
        model, stats = _extract_from_rendered_html(tpath, name=name)
        extracted_from = "rendered_html"
    else:
        if render:
            fallback_note = "目标为目录或非 .html/.htm 文件，已自动回退为静态源码提取模式。"
        model, stats = _extract_from_source(tpath, name=name)
        extracted_from = "source"

    markdown = export_design_md(
        model,
        name=model.get("name"),
        description=model.get("description"),
    )
    lint_res = lint_design_md(markdown)

    out_str: str | None = None
    if out_path is not None:
        op = Path(out_path)
        op.parent.mkdir(parents=True, exist_ok=True)
        op.write_text(markdown, encoding="utf-8")
        out_str = str(op.resolve())

    return {
        "ok": True,
        "extracted_from": extracted_from,
        "markdown": markdown,
        "out_path": out_str,
        "lint": lint_res,
        "summary": {
            "extracted_from": extracted_from,
            **({"render_fallback_note": fallback_note} if fallback_note else {}),
            **stats,
            "lint_errors": lint_res["summary"]["errors"],
            "lint_warnings": lint_res["summary"]["warnings"],
            "lint_infos": lint_res["summary"]["infos"],
        },
    }
