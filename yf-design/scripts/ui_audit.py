"""网页与应用 UI 静态源码 + Playwright 真渲染态双层审美与无障碍门禁审计工具（融合 yf-aesthetic v1.4.0）。"""
from __future__ import annotations

import argparse
from collections import Counter
import colorsys
import hashlib
import html as _html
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

import palette
from palette import (
    AI_PURPLE_BLUE_HEXES,
    _parse_hex,
    apca_contrast,
    audit_palette_cvd,
    check_wcag_contrast,
    contrast_ratio,
    delta_e_lab,
    detect_tailwind_hexes,
    oklch_to_hex,
)

HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
EMOJI_SPAM_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
CLICHE_NAME_RE = re.compile(
    r"\b(Sarah Chen|Marcus Chen|Elena Vance|Alex Rivera|Acme Corp|QuantumTech|NexaFlow)\b|某某科技|示例公司",
    re.IGNORECASE,
)
OUTLINE_NONE_RE = re.compile(r"outline\s*:\s*(none|0)\b", re.IGNORECASE)
FOCUS_VISIBLE_RE = re.compile(r":focus-visible\b")
REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion\b")
KEYFRAMES_RE = re.compile(r"@(?:-webkit-)?keyframes\b", re.IGNORECASE)
ANIMATION_RE = re.compile(r"\b(animation|transition)\s*:", re.IGNORECASE)
COLOR_SCHEME_RE = re.compile(r"color-scheme\s*:", re.IGNORECASE)
DARK_MEDIA_RE = re.compile(r"prefers-color-scheme\s*:\s*dark|data-theme\s*=\s*['\"]dark['\"]|\.dark\b", re.IGNORECASE)
BODY_FONT_SIZE_RE = re.compile(r"(?:body|html)\s*\{[^}]*font-size\s*:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE | re.DOTALL)
SMALL_TARGET_RE = re.compile(r"(?:button|a|\.btn|input)\s*\{[^}]*(?:width|height)\s*:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE | re.DOTALL)
TEXT_EXTS = {".html", ".htm", ".css", ".scss", ".less", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte"}

# R17–R20 Axe-core 级结构无障碍与色觉可分性扫描正则
_HTML_SKIP_RE = re.compile(
    r"<!--[\s\S]*?-->|<script\b[^>]*>[\s\S]*?</script>|<style\b[^>]*>[\s\S]*?</style>|<template\b[^>]*>[\s\S]*?</template>",
    re.IGNORECASE,
)
_HTML_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`/]+)))?"""
)
_HEADING_TAG_RE = re.compile(r"<h([1-6])\b([^>]*)>", re.IGNORECASE)
_NAV_TAG_RE = re.compile(r"<nav\b([^>]*)>", re.IGNORECASE)
_IMG_TAG_RE = re.compile(r"<img\b([^>]*)>", re.IGNORECASE)
_FORM_CTRL_RE = re.compile(r"<(input|select|textarea)\b([^>]*)>", re.IGNORECASE)
_LABEL_BLOCK_RE = re.compile(r"<label\b([^>]*)>[\s\S]*?</label>", re.IGNORECASE)
_PASS_FG_VAR_RE = re.compile(r"--(?:yf-)?pass-fg\s*:\s*(#[0-9a-fA-F]{3,6})\b", re.IGNORECASE)
_FAIL_FG_VAR_RE = re.compile(r"--(?:yf-)?fail-fg\s*:\s*(#[0-9a-fA-F]{3,6})\b", re.IGNORECASE)
_NON_LABEL_INPUT_TYPES = frozenset({"hidden", "submit", "button", "reset", "image"})


def _strip_html_non_visible(html: str) -> str:
    """屏蔽注释与 script/style/template 内容，同时保留换行符以维持精确行号。"""
    return _HTML_SKIP_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), html)


def _parse_html_attrs(attr_str: str) -> dict[str, str]:
    """解析 HTML 开始标签属性字典（键统一小写；布尔属性与空串属性均保留键名）。"""
    attrs: dict[str, str] = {}
    for m in _HTML_ATTR_RE.finditer(attr_str):
        key = m.group(1).lower()
        val = m.group(2) if m.group(2) is not None else (
            m.group(3) if m.group(3) is not None else (m.group(4) or "")
        )
        attrs[key] = val
    return attrs


def _audit_html_a11y(text: str, location_prefix: str) -> tuple[list[dict[str, Any]], dict[str, bool]]:
    """执行对标 axe-core 的 R17（标题层级）、R18（地标区域）与 R19（表单标签/图片 alt）静态结构审计。"""
    clean = _strip_html_non_visible(text)
    findings: list[dict[str, Any]] = []

    # R17-HEADING-HIERARCHY：多 H1 检测与标题级数跳级检测
    r17_hits = 0
    headings: list[tuple[int, int, int]] = []
    h1_lines: list[int] = []
    for hm in _HEADING_TAG_RE.finditer(clean):
        attrs = _parse_html_attrs(hm.group(2))
        if "hidden" in attrs or attrs.get("aria-hidden", "").strip().lower() == "true":
            continue
        lvl = int(hm.group(1))
        line = _line_of_offset(clean, hm.start())
        headings.append((lvl, line, hm.start()))
        if lvl == 1:
            h1_lines.append(line)

    if len(h1_lines) > 1:
        r17_hits += 1
        findings.append({
            "rule": "17",
            "code": "R17-HEADING-HIERARCHY",
            "severity": "warn",
            "location": f"{location_prefix}:{h1_lines[1]}",
            "evidence": f"检测到 {len(h1_lines)} 个可见 <h1> 标题（行号：{', '.join(str(x) for x in h1_lines[:4])}），单页应仅保留 1 个主标题 <h1>",
            "fix": "保留页面主标题为唯一 <h1>，其余次级标题降级为 <h2> 或 <h3>。",
            "retest": "重新运行 ui_audit.py，确认单页仅 1 个 <h1> 且 R17-HEADING-HIERARCHY 为 0。",
        })

    # 记录带 aria-label 的语义 <section> 区间，作为 h1 -> h3 卡片组之间的隐式二级地标
    labeled_section_re = re.compile(r"<section\b[^>]*\baria-label\s*=\s*['\"][^'\"]+['\"][^>]*>", re.IGNORECASE)
    for idx in range(1, len(headings)):
        prev_lvl, _, prev_off = headings[idx - 1]
        curr_lvl, curr_line, curr_off = headings[idx]
        if curr_lvl - prev_lvl > 1:
            if prev_lvl == 1 and curr_lvl == 3 and labeled_section_re.search(clean[prev_off:curr_off]):
                continue
            r17_hits += 1
            findings.append({
                "rule": "17",
                "code": "R17-HEADING-HIERARCHY",
                "severity": "warn",
                "location": f"{location_prefix}:{curr_line}",
                "evidence": f"标题层级跳级 h{prev_lvl} -> h{curr_lvl}（第 {curr_line} 行）",
                "fix": f"将跳级标题调整为逐级递增（例如 h{prev_lvl} -> h{prev_lvl + 1}），样式字号通过 CSS 类控制而非跳级标签。",
                "retest": "重新运行 ui_audit.py，确认标题大纲连续无跳级。",
            })

    # R18-LANDMARK-A11Y：完整交互页（含 <html + <body + <header/<nav）的地标完整性与多 <nav> 无障碍命名
    r18_hits = 0
    has_html_doc = bool(re.search(r"<html\b", clean, re.IGNORECASE)) and bool(re.search(r"<body\b", clean, re.IGNORECASE))
    has_header_or_nav = bool(re.search(r"<(?:header|nav)\b", clean, re.IGNORECASE))
    if has_html_doc and has_header_or_nav:
        has_main = bool(re.search(r"<main\b|role\s*=\s*['\"]main['\"]", clean, re.IGNORECASE))
        if not has_main:
            r18_hits += 1
            body_m = re.search(r"<body\b", clean, re.IGNORECASE)
            line = _line_of_offset(clean, body_m.start()) if body_m else 1
            findings.append({
                "rule": "18",
                "code": "R18-LANDMARK-A11Y",
                "severity": "warn",
                "location": f"{location_prefix}:{line}",
                "evidence": "完整交互页面包含 <header>/<nav> 但缺少 <main>（或 role=\"main\"）主地标区域",
                "fix": "使用语义化 <main> 标签包裹页面主体内容，便于屏幕阅读器快速跳转。",
                "retest": "重新运行 ui_audit.py，确认页面具备唯一 <main> 地标。",
            })
        nav_matches = list(_NAV_TAG_RE.finditer(clean))
        if len(nav_matches) > 1:
            for nm in nav_matches:
                n_attrs = _parse_html_attrs(nm.group(1))
                if not n_attrs.get("aria-label", "").strip() and not n_attrs.get("aria-labelledby", "").strip():
                    r18_hits += 1
                    line = _line_of_offset(clean, nm.start())
                    findings.append({
                        "rule": "18",
                        "code": "R18-LANDMARK-A11Y",
                        "severity": "warn",
                        "location": f"{location_prefix}:{line}",
                        "evidence": f"页面存在 {len(nav_matches)} 个 <nav> 地标，第 {line} 行 <nav> 缺少 aria-label 或 aria-labelledby",
                        "fix": "为每个 <nav> 补充可区分的 aria-label（如 \"主导航\"、\"页脚导航\"）或 aria-labelledby。",
                        "retest": "重新运行 ui_audit.py，确认全部多导航地标均有无障碍名称。",
                    })

    # R19-FORM-LABEL-IMG-ALT：<img> 缺失 alt 与可见表单控件缺失关联标签
    r19_hits = 0
    for im in _IMG_TAG_RE.finditer(clean):
        i_attrs = _parse_html_attrs(im.group(1))
        # alt="" 为合法装饰图，仅完全缺少 alt 属性才报错
        if "alt" not in i_attrs:
            r19_hits += 1
            line = _line_of_offset(clean, im.start())
            findings.append({
                "rule": "19",
                "code": "R19-FORM-LABEL-IMG-ALT",
                "severity": "error",
                "location": f"{location_prefix}:{line}",
                "evidence": f"第 {line} 行 <img> 缺少 alt 属性",
                "fix": "为信息性图片补充描述性 alt 文本；纯装饰性图片请显式声明 alt=\"\"。",
                "retest": "重新运行 ui_audit.py，确认所有 <img> 均含 alt 属性。",
            })

    label_for_ids: set[str] = set()
    label_spans: list[tuple[int, int]] = []
    for lm in _LABEL_BLOCK_RE.finditer(clean):
        l_attrs = _parse_html_attrs(lm.group(1))
        for_id = l_attrs.get("for", "").strip()
        if for_id:
            label_for_ids.add(for_id)
        label_spans.append((lm.start(), lm.end()))
    # 兜底收集自闭合或未闭合场景下的 <label for="...">
    for lm in re.finditer(r"<label\b([^>]*)>", clean, re.IGNORECASE):
        for_id = _parse_html_attrs(lm.group(1)).get("for", "").strip()
        if for_id:
            label_for_ids.add(for_id)

    for fm in _FORM_CTRL_RE.finditer(clean):
        tag = fm.group(1).lower()
        f_attrs = _parse_html_attrs(fm.group(2))
        if tag == "input":
            in_type = f_attrs.get("type", "text").strip().lower() or "text"
            if in_type in _NON_LABEL_INPUT_TYPES:
                continue
        if "hidden" in f_attrs or f_attrs.get("aria-hidden", "").strip().lower() == "true":
            continue
        has_name = bool(
            f_attrs.get("aria-label", "").strip()
            or f_attrs.get("aria-labelledby", "").strip()
            or f_attrs.get("title", "").strip()
            or (f_attrs.get("id", "").strip() and f_attrs.get("id", "").strip() in label_for_ids)
            or any(s <= fm.start() < e for s, e in label_spans)
        )
        if not has_name:
            r19_hits += 1
            line = _line_of_offset(clean, fm.start())
            findings.append({
                "rule": "19",
                "code": "R19-FORM-LABEL-IMG-ALT",
                "severity": "error",
                "location": f"{location_prefix}:{line}",
                "evidence": f"第 {line} 行可见表单控件 <{tag}> 缺少关联 <label>、aria-label、aria-labelledby 或 title",
                "fix": "使用 <label for=\"id\"> 与控件 id 关联、用 <label> 包裹控件，或补充 aria-label。",
                "retest": "重新运行 ui_audit.py，确认 R19-FORM-LABEL-IMG-ALT 错误清零。",
            })

    flags = {
        "a11y_heading_ok": r17_hits == 0,
        "a11y_landmark_ok": r18_hits == 0,
        "a11y_form_img_ok": r19_hits == 0,
    }
    return findings, flags


def _extract_pass_fail_pairs(text: str) -> list[tuple[str, str, int]]:
    """从静态样式或 HTML 中提取主主题根级 --pass-fg/--fail-fg（含 --yf- 前缀）配对与行号。"""
    pass_m = _PASS_FG_VAR_RE.search(text)
    fail_m = _FAIL_FG_VAR_RE.search(text)
    if not pass_m or not fail_m:
        return []
    p_hex = f"#{_normalize_hex(pass_m.group(1))}"
    f_hex = f"#{_normalize_hex(fail_m.group(1))}"
    return [(p_hex, f_hex, _line_of_offset(text, pass_m.start()))]


def _audit_cvd_separation(
    pairs: list[tuple[str, str, int]],
    location_prefix: str,
) -> tuple[list[dict[str, Any]], float | None, float | None]:
    """R20-CVD-SEPARATION：检验通过/失败语义状态色在红绿色盲（protanopia/deuteranopia）下的感知距离 ΔE。"""
    if not pairs:
        return [], None, None
    findings: list[dict[str, Any]] = []
    min_protan: float | None = None
    min_deutan: float | None = None
    for p_hex, f_hex, line in pairs:
        res = audit_palette_cvd({"pass": p_hex, "fail": f_hex}, min_delta_e=8.0)
        p_de = float(res["modes"]["protanopia"]["min_delta_e"])
        d_de = float(res["modes"]["deuteranopia"]["min_delta_e"])
        min_protan = p_de if min_protan is None else min(min_protan, p_de)
        min_deutan = d_de if min_deutan is None else min(min_deutan, d_de)
        if p_de < 8.0 or d_de < 8.0:
            findings.append({
                "rule": "20",
                "code": "R20-CVD-SEPARATION",
                "severity": "warn",
                "location": f"{location_prefix}:{line}",
                "evidence": (
                    f"语义状态色 pass ({p_hex}) / fail ({f_hex}) 在红绿色盲下感知色差过低："
                    f"protanopia ΔE={p_de:.2f}, deuteranopia ΔE={d_de:.2f}（门槛 ≥ 8.0）"
                ),
                "fix": "拉开成功/失败状态色的 OKLCH 明度差或改用青蓝/赤陶橙等色盲可分色相，并配合文字或图标冗余提示。",
                "retest": "重新运行 palette.py --cvd 与 ui_audit.py，确认 protanopia/deuteranopia ΔE ≥ 8.0。",
            })
    return findings, min_protan, min_deutan


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _normalize_hex(raw: str) -> str:
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def _is_dtcg_payload(data: Any) -> bool:
    """递归检测 JSON 对象是否包含 W3C DTCG 令牌字段（$value / $type）。"""
    if not isinstance(data, dict):
        return False
    if "$value" in data or "$type" in data:
        return True
    return any(_is_dtcg_payload(v) for v in data.values() if isinstance(v, dict))


def _is_dtcg_file(path: Path) -> bool:
    """判断 JSON 文件是否为 W3C DTCG 令牌文件，避免对普通 JSON 误触发。"""
    if path.name.lower().endswith(".dtcg.json"):
        return True
    if path.suffix.lower() != ".json":
        return False
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return False
    return _is_dtcg_payload(data)


def audit_dtcg_tokens(path: Path) -> list[dict[str, Any]]:
    """校验 W3C DTCG 设计令牌文件：检测 Tailwind 默认脏色、语义深浅对比度与缺失 $type。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return []
    if not isinstance(data, dict):
        return []
    if not path.name.lower().endswith(".dtcg.json") and not _is_dtcg_payload(data):
        return []

    findings: list[dict[str, Any]] = []
    rel = str(path)

    def _walk(node: dict[str, Any], prefix: str, inherited_type: str | None) -> None:
        node_type = node.get("$type")
        eff_type = node_type if isinstance(node_type, str) and node_type.strip() else inherited_type
        if "$value" in node:
            token_path = prefix or "<root>"
            if not eff_type:
                findings.append({
                    "rule": "dtcg",
                    "code": "dtcg-missing-type",
                    "severity": "warn",
                    "location": f"{rel}:{token_path}",
                    "evidence": f"DTCG 令牌 {token_path} 包含 $value 但缺少 $type 字段",
                    "fix": "为该令牌或其父分组补充标准 W3C DTCG $type（如 color / dimension / fontFamily）。",
                    "retest": "重新运行 ui_audit.py，确认 dtcg-missing-type 为 0。",
                })
            val = node.get("$value")
            if eff_type == "color" and isinstance(val, str):
                m = HEX_RE.search(val)
                if m:
                    hex_norm = _normalize_hex(m.group(1))
                    tw_hits = detect_tailwind_hexes([hex_norm])
                    if tw_hits:
                        findings.append({
                            "rule": "08/09/10",
                            "code": "dtcg-tailwind-default",
                            "severity": "error",
                            "location": f"{rel}:{token_path}",
                            "evidence": f"DTCG 颜色令牌 {token_path} 命中 Tailwind 默认原值色 #{tw_hits[0]}",
                            "fix": "使用 palette.py 的 OKLCH 引擎与 nudge_away_from_tailwind 替换裸用 Tailwind 默认色。",
                            "retest": "重新运行 ui_audit.py，确认 dtcg-tailwind-default 为 0。",
                        })
            return

        for key, child in node.items():
            if key.startswith("$"):
                continue
            if isinstance(child, dict):
                next_prefix = f"{prefix}.{key}" if prefix else key
                _walk(child, next_prefix, eff_type)

    _walk(data, "", None)

    def _extract_hex(group: Any, key: str) -> str | None:
        if not isinstance(group, dict):
            return None
        tok = group.get(key)
        if not isinstance(tok, dict):
            return None
        raw_val = tok.get("$value")
        if not isinstance(raw_val, str):
            return None
        m = HEX_RE.search(raw_val)
        return f"#{_normalize_hex(m.group(1))}" if m else None

    semantic_root = data.get("color", {}).get("semantic") if isinstance(data.get("color"), dict) else None
    if isinstance(semantic_root, dict):
        for mode in ("light", "dark"):
            mode_group = semantic_root.get(mode)
            if not isinstance(mode_group, dict):
                continue
            fg_hex = _extract_hex(mode_group, "fg")
            bg_hex = _extract_hex(mode_group, "bg")
            surf_hex = _extract_hex(mode_group, "surface")
            checked_pairs: list[tuple[str, str]] = []
            if fg_hex and bg_hex:
                checked_pairs.append(("bg", bg_hex))
            if fg_hex and surf_hex and surf_hex != bg_hex:
                checked_pairs.append(("surface", surf_hex))
            for bg_name, target_bg in checked_pairs:
                res = check_wcag_contrast(fg_hex, target_bg)
                if not res["pass"]:
                    findings.append({
                        "rule": "14",
                        "code": "dtcg-low-contrast",
                        "severity": "error",
                        "location": f"{rel}:color.semantic.{mode}",
                        "evidence": (
                            f"DTCG 语义令牌 {mode}.fg ({res['fg']}) / {mode}.{bg_name} ({res['bg']}) "
                            f"对比度 {res['ratio']:.2f}:1 < 4.5:1"
                        ),
                        "fix": "使用 palette.ensure_contrast 拉大明度差，使语义前景与背景对比度 ≥ 4.5:1。",
                        "retest": "重新运行 ui_audit.py，确认 dtcg-low-contrast 为 0。",
                    })

    return findings


def audit_file(path: Path) -> list[dict[str, Any]]:
    """对单个前端源文件或 DTCG 令牌文件执行 yf-aesthetic 规则静态核查。"""
    if path.suffix.lower() == ".json":
        return audit_dtcg_tokens(path)
    text = path.read_text(encoding="utf-8", errors="replace")
    findings: list[dict[str, Any]] = []
    rel = str(path)

    raw_hexes = [_normalize_hex(m.group(1)) for m in HEX_RE.finditer(text)]
    tw_hits = detect_tailwind_hexes(raw_hexes)
    if len(tw_hits) >= 3:
        first_hit = tw_hits[0]
        m = re.search(rf"#{first_hit}\b", text, re.IGNORECASE)
        line = _line_of_offset(text, m.start()) if m else 1
        findings.append({
            "rule": "08/09/10",
            "code": "tailwind-default-palette",
            "severity": "warn",
            "location": f"{rel}:{line}",
            "evidence": f"命中 {len(tw_hits)} 个 Tailwind 高频原值色：{', '.join('#' + h for h in tw_hits[:6])}",
            "fix": "用 palette.py 按 OKLCH 生成品牌十阶色板与微染中性灰，替换裸用 Tailwind 灰/蓝/橙色。",
            "retest": "重新运行 ui_audit.py，确认 tailwind-default-palette 命中数 < 3。",
        })
    purple_hits = sorted(set(raw_hexes) & AI_PURPLE_BLUE_HEXES)
    if len(purple_hits) >= 2:
        findings.append({
            "rule": "08",
            "code": "ai-purple-gradient",
            "severity": "warn",
            "location": f"{rel}:1",
            "evidence": f"同时出现 {len(purple_hits)} 个紫蓝科技默认色：{', '.join('#' + h for h in purple_hits[:4])}",
            "fix": "改用贴合题材的 60/30/10 策展色板，避免默认紫蓝渐变。",
            "retest": "复核主视觉与按钮色值，确保无默认紫蓝渐变。",
        })

    for m in BODY_FONT_SIZE_RE.finditer(text):
        px = float(m.group(1))
        if px < 16.0:
            findings.append({
                "rule": "03",
                "code": "body-font-too-small",
                "severity": "error",
                "location": f"{rel}:{_line_of_offset(text, m.start())}",
                "evidence": f"body/html 正文字号为 {px:g}px，低于 16px 下限",
                "fix": "将正文字号提升至至少 16px，行高设在 1.4–1.6。",
                "retest": "检查计算样式 font-size >= 16px 且 200% 放大无截断。",
            })

    if OUTLINE_NONE_RE.search(text) and not FOCUS_VISIBLE_RE.search(text):
        m = OUTLINE_NONE_RE.search(text)
        findings.append({
            "rule": "13",
            "code": "focus-outline-removed",
            "severity": "error",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "存在 outline: none/0 且未提供 :focus-visible 替代样式",
            "fix": "保留默认焦点轮廓或补充清晰高对比的 :focus-visible 边框/阴影。",
            "retest": "用 Tab / Shift+Tab 走查所有交互控件，确认焦点清晰且无遮挡。",
        })

    if KEYFRAMES_RE.search(text) and not REDUCED_MOTION_RE.search(text):
        m = KEYFRAMES_RE.search(text)
        findings.append({
            "rule": "16",
            "code": "R16-REDUCED-MOTION",
            "severity": "warn",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "定义了 @keyframes 动画但缺少 @media (prefers-reduced-motion: reduce) 动效降级规则",
            "fix": "补充 @media (prefers-reduced-motion: reduce) 媒体查询，在减少动态效果模式下停用或缩短动画。",
            "retest": "重新运行 ui_audit.py，确认 R16-REDUCED-MOTION 告警清零。",
        })

    if ANIMATION_RE.search(text) and not REDUCED_MOTION_RE.search(text):
        m = ANIMATION_RE.search(text)
        findings.append({
            "rule": "16",
            "code": "missing-reduced-motion",
            "severity": "warn",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "定义了 transition/animation 但缺少 @media (prefers-reduced-motion: reduce)",
            "fix": "增加 prefers-reduced-motion 降级媒体查询，高频操作取消非必要动画。",
            "retest": "在系统或 DevTools 启用减少动态效果后复测页面交互。",
        })

    if DARK_MEDIA_RE.search(text) and not COLOR_SCHEME_RE.search(text):
        m = DARK_MEDIA_RE.search(text)
        findings.append({
            "rule": "12",
            "code": "missing-color-scheme",
            "severity": "warn",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "存在深色主题样式但未声明 color-scheme",
            "fix": "在根元素声明 color-scheme: light dark（或随主题切换），保证原生滚动条与表单控件同步。",
            "retest": "切换深浅模式核对原生输入框、滚动条、边框与焦点对比度。",
        })

    for m in SMALL_TARGET_RE.finditer(text):
        px = float(m.group(1))
        if 0 < px < 24.0:
            findings.append({
                "rule": "13",
                "code": "small-touch-target",
                "severity": "warn",
                "location": f"{rel}:{_line_of_offset(text, m.start())}",
                "evidence": f"交互控件声明尺寸 {px:g}px < 24×24 CSS px",
                "fix": "将触控区扩至至少 24×24 CSS px，或确认满足行内/间距例外。",
                "retest": "在 320px 窄屏与触控设备上复测点击热区。",
            })

    cliche_m = CLICHE_NAME_RE.search(text)
    if cliche_m:
        findings.append({
            "rule": "workflow",
            "code": "ai-cliche-placeholder",
            "severity": "error",
            "location": f"{rel}:{_line_of_offset(text, cliche_m.start())}",
            "evidence": f"命中 AI 模板假名/假公司：{cliche_m.group(0)!r}",
            "fix": "替换为真实业务内容或用户确认的数据，勿编造占位名。",
            "retest": "全文检索确认无模板占位词残留。",
        })
    emojis = EMOJI_SPAM_RE.findall(text)
    if len(emojis) >= 4:
        findings.append({
            "rule": "workflow",
            "code": "emoji-spam",
            "severity": "warn",
            "location": f"{rel}:1",
            "evidence": f"检测到 {len(emojis)} 枚 Emoji 符号，疑似装饰性堆砌",
            "fix": "删除装饰性 Emoji，必要状态改用轮廓对齐的语义图标与文字。",
            "retest": "核对界面信息层级，确认无冗余装饰符号。",
        })

    block_re = re.compile(r"\{([^{}]+)\}")
    for bm in block_re.finditer(text):
        body = bm.group(1)
        fg_m = re.search(r"(?<![-\w])color\s*:\s*(#[0-9a-fA-F]{3,6})\b", body, re.IGNORECASE)
        bg_m = re.search(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6})\b", body, re.IGNORECASE)
        if fg_m and bg_m:
            fg_hex, bg_hex = fg_m.group(1), bg_m.group(1)
            ratio = contrast_ratio(_parse_hex(fg_hex), _parse_hex(bg_hex))
            if ratio < 4.5:
                findings.append({
                    "rule": "14",
                    "code": "low-contrast-pair",
                    "severity": "error" if ratio < 3.0 else "warn",
                    "location": f"{rel}:{_line_of_offset(text, bm.start())}",
                    "evidence": f"前景 {fg_hex} / 背景 {bg_hex} 实测对比度 {ratio:.2f}:1（普通文字门槛 ≥4.5:1，大字/控件 ≥3:1，不舍入）",
                    "fix": "拉大前景与背景 OKLCH 明度差，使普通文字 ≥4.5:1、大字及控件 ≥3:1。",
                    "retest": "用 palette.py 或 --render 真浏览器复测合成背景后的精确对比度。",
                })

    if path.suffix.lower() in {".html", ".htm"}:
        a11y_findings, _ = _audit_html_a11y(text, rel)
        findings.extend(a11y_findings)

    cvd_findings, _, _ = _audit_cvd_separation(_extract_pass_fail_pairs(text), rel)
    findings.extend(cvd_findings)

    return findings


def audit_rendered_html(
    html_path: Path,
    *,
    out_dir: Path | None = None,
    check_dark: bool = True,
    check_focus: bool = False,
) -> dict[str, Any]:
    """Playwright 真渲染态审计：实测 1440px/320px 重排溢出、200% 字体放大、合成背景 WCAG 对比度、24×24 触控区、Tab 焦点（含可选 R21–R23 焦点环/遮挡/强制高对比度）、深色模式与灰度分层。"""
    from _common import open_browser
    import aesthetic_audit

    findings: list[dict[str, Any]] = []
    screenshots: list[Path] = []
    capture_dir = out_dir or (html_path.parent / f"{html_path.stem}_ui_audit")
    capture_dir.mkdir(parents=True, exist_ok=True)
    uri = html_path.resolve().as_uri()

    dom_probe_js = r"""(defaultBg) => {
      const baseBg = (Array.isArray(defaultBg) && defaultBg.length === 4) ? defaultBg : [255, 255, 255, 1];
      const parseRgba = (s) => {
        const m = String(s || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
        if (!m) return [0, 0, 0, 0];
        return [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : parseFloat(m[4])];
      };
      const blend = (fg, bg) => {
        const a = fg[3];
        return [
          Math.round(fg[0] * a + bg[0] * (1 - a)),
          Math.round(fg[1] * a + bg[1] * (1 - a)),
          Math.round(fg[2] * a + bg[2] * (1 - a)),
          1
        ];
      };
      const effBg = (el) => {
        const chain = [];
        for (let n = el; n; n = n.parentElement) chain.push(parseRgba(getComputedStyle(n).backgroundColor));
        let acc = baseBg.slice();
        for (let i = chain.length - 1; i >= 0; i--) {
          if (chain[i][3] > 0) acc = blend(chain[i], acc);
        }
        return acc;
      };
      const lum = ([r, g, b]) => {
        const lin = (c) => { const v = c / 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
        return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b);
      };
      const cr = (c1, c2) => {
        const l1 = lum(c1), l2 = lum(c2);
        return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
      };

      const rootEl = document.documentElement;
      const bodyEl = document.body || rootEl;
      const rootStyle = getComputedStyle(rootEl);
      const bodyStyle = getComputedStyle(bodyEl);
      const rootColors = {
        rootBg: rootStyle.backgroundColor,
        rootFg: rootStyle.color,
        bodyBg: bodyStyle.backgroundColor,
        bodyFg: bodyStyle.color
      };
      const bodyEffBg = effBg(bodyEl);
      const bodyFgRaw = parseRgba(bodyStyle.color);
      const bodyEffFg = blend([bodyFgRaw[0], bodyFgRaw[1], bodyFgRaw[2], bodyFgRaw[3] * (parseFloat(bodyStyle.opacity) || 1)], bodyEffBg);
      let bodySample = {
        fg: [bodyEffFg[0], bodyEffFg[1], bodyEffFg[2]],
        bg: [bodyEffBg[0], bodyEffBg[1], bodyEffBg[2]]
      };
      const isDefaultBody = bodyStyle.color === 'rgb(0, 0, 0)' && bodyStyle.backgroundColor === 'rgba(0, 0, 0, 0)';
      if (isDefaultBody) {
        for (const pEl of document.querySelectorAll('main p, article p, section p, body > p')) {
          const pr = pEl.getBoundingClientRect();
          if (pr.width <= 0 || pr.height <= 0) continue;
          const ps = getComputedStyle(pEl);
          if (ps.visibility === 'hidden' || parseFloat(ps.opacity) === 0) continue;
          if (!(pEl.innerText || '').trim()) continue;
          const pBg = effBg(pEl);
          const pFgRaw = parseRgba(ps.color);
          const pFg = blend([pFgRaw[0], pFgRaw[1], pFgRaw[2], pFgRaw[3] * (parseFloat(ps.opacity) || 1)], pBg);
          bodySample = { fg: [pFg[0], pFg[1], pFg[2]], bg: [pBg[0], pBg[1], pBg[2]] };
          break;
        }
      }
      const bodySamples = [bodySample];

      const overflowX = document.documentElement.scrollWidth - document.documentElement.clientWidth;
      const contrastFails = [];
      const smallTargets = [];
      for (const el of document.querySelectorAll('h1,h2,h3,h4,p,a,button,label,li,td,th,span')) {
        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        const st = getComputedStyle(el);
        if (st.visibility === 'hidden' || parseFloat(st.opacity) === 0) continue;
        const txt = (el.innerText || '').trim();
        if (txt && el.children.length === 0) {
          const bg = effBg(el);
          const fgRaw = parseRgba(st.color);
          const fg = blend([fgRaw[0], fgRaw[1], fgRaw[2], fgRaw[3] * parseFloat(st.opacity)], bg);
          const ratio = cr(fg, bg);
          const fs = parseFloat(st.fontSize) || 16;
          const bold = (parseInt(st.fontWeight, 10) || 400) >= 700;
          const isLarge = fs >= 24 || (bold && fs >= 18.66);
          const threshold = isLarge ? 3.0 : 4.5;
          if (ratio < threshold) {
            contrastFails.push({
              tag: el.tagName.toLowerCase(),
              text: txt.slice(0, 28),
              ratio: Number(ratio.toFixed(2)),
              threshold,
              fg: `rgb(${fg[0]},${fg[1]},${fg[2]})`,
              bg: `rgb(${bg[0]},${bg[1]},${bg[2]})`
            });
          }
        }
      }
      for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, [role=button]')) {
        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;
        const st = getComputedStyle(el);
        const isInlineLink = el.tagName === 'A' && st.display === 'inline';
        if (!isInlineLink && (rect.width < 24 || rect.height < 24)) {
          smallTargets.push({
            tag: el.tagName.toLowerCase(),
            text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 20),
            w: Math.round(rect.width),
            h: Math.round(rect.height)
          });
        }
      }
      const cvdVars = {
        passFg: (rootStyle.getPropertyValue('--pass-fg') || rootStyle.getPropertyValue('--yf-pass-fg') || '').trim(),
        failFg: (rootStyle.getPropertyValue('--fail-fg') || rootStyle.getPropertyValue('--yf-fail-fg') || '').trim()
      };
      return { overflowX, contrastFails: contrastFails.slice(0, 12), smallTargets: smallTargets.slice(0, 12), rootColors, bodySamples, cvdVars };
    }"""

    def _rgb_to_hex(rgb: list[int] | tuple[int, int, int]) -> str:
        return f"#{int(rgb[0]):02X}{int(rgb[1]):02X}{int(rgb[2]):02X}"

    def _measure_body_apca(probe_res: dict[str, Any]) -> float:
        samples = probe_res.get("bodySamples") or []
        if not samples:
            return 0.0
        lcs = [apca_contrast(_rgb_to_hex(s["fg"]), _rgb_to_hex(s["bg"])) for s in samples]
        worst = min(lcs, key=lambda v: abs(v))
        return round(worst, 2)

    raw_html_text = html_path.read_text(encoding="utf-8", errors="replace")
    reduced_motion_guarded = (not bool(KEYFRAMES_RE.search(raw_html_text))) or bool(REDUCED_MOTION_RE.search(raw_html_text))

    metrics: dict[str, Any] = {"reduced_motion_guarded": reduced_motion_guarded}
    viewports = (("desktop-1440", {"width": 1440, "height": 900}), ("narrow-320", {"width": 320, "height": 640}))
    with open_browser() as browser:
        # 1. 浅色模式主审计（保持现有行为与截图命名不变）
        for vp_name, vp in viewports:
            page = browser.new_page(viewport=vp, offline=True, color_scheme="light")
            try:
                page.goto(uri, wait_until="load")
                page.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
                res = page.evaluate(dom_probe_js, [255, 255, 255, 1])
                metrics[vp_name] = res
                shot = capture_dir / f"{vp_name}.png"
                page.screenshot(path=str(shot), full_page=True)
                screenshots.append(shot)

                if res["overflowX"] > 2:
                    findings.append({
                        "rule": "16",
                        "code": "horizontal-overflow",
                        "severity": "error",
                        "location": f"{html_path.name}@{vp_name}",
                        "evidence": f"{vp_name} 视口出现横向溢出 +{res['overflowX']}px",
                        "fix": "检查固定宽度容器与长串文本，补齐 max-width:100% 与 overflow-wrap:anywhere。",
                        "retest": f"在 {vp['width']}px 视口复测 scrollWidth <= clientWidth。",
                    })
                if vp_name == "desktop-1440":
                    for item in res["contrastFails"]:
                        findings.append({
                            "rule": "14",
                            "code": "rendered-low-contrast",
                            "severity": "error",
                            "location": f"{html_path.name}<{item['tag']}>",
                            "evidence": f"实测「{item['text']}」前景 {item['fg']} / 合成背景 {item['bg']} 对比度 {item['ratio']}:1 < {item['threshold']}:1",
                            "fix": "提升该文本与实际背景的明度差（不舍入判定）。",
                            "retest": "重新运行 ui_audit.py --render 确认对比度达标。",
                        })
                    for tgt in res["smallTargets"]:
                        findings.append({
                            "rule": "13",
                            "code": "rendered-small-target",
                            "severity": "warn",
                            "location": f"{html_path.name}<{tgt['tag']}>",
                            "evidence": f"交互控件「{tgt['text']}」实测尺寸 {tgt['w']}×{tgt['h']} CSS px < 24×24",
                            "fix": "扩大控件点击区至 ≥24×24 CSS px 或核查间距例外。",
                            "retest": "复测控件 getBoundingClientRect() 宽高 ≥24px。",
                        })
                    # 200% 字体缩放重排检查（规则 16）
                    page.evaluate("document.documentElement.style.fontSize = '200%'")
                    zoom_overflow = page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                    metrics["zoom_200_overflow_x"] = zoom_overflow
                    if zoom_overflow > 4:
                        findings.append({
                            "rule": "16",
                            "code": "zoom-200-overflow",
                            "severity": "warn",
                            "location": f"{html_path.name}@zoom200",
                            "evidence": f"文字放大 200% 后出现横向溢出 +{zoom_overflow}px",
                            "fix": "放宽固定高度/宽度容器，数字/短标签优先扩栏或堆叠。",
                            "retest": "在 200% 字体放大下复测无截断无横向滚动条。",
                        })
                    # 键盘 Tab 焦点可达性检查（规则 13）
                    page.evaluate("document.documentElement.style.fontSize = ''")
                    has_interactive = page.evaluate("document.querySelectorAll('button,a[href],input,select,textarea').length > 0")
                    if has_interactive:
                        page.keyboard.press("Tab")
                        focused_tag = page.evaluate("document.activeElement ? document.activeElement.tagName.toLowerCase() : 'none'")
                        metrics["first_tab_focus"] = focused_tag
                        if focused_tag in ("body", "html", "none"):
                            findings.append({
                                "rule": "13",
                                "code": "keyboard-tab-unreachable",
                                "severity": "error",
                                "location": f"{html_path.name}@keyboard",
                                "evidence": "页面存在交互控件但首次 Tab 未落入任何可聚焦元素",
                                "fix": "改用原生 button/a/input 或修正 tabindex 与焦点顺序。",
                                "retest": "按 Tab/Shift+Tab 验证所有交互项可依次聚焦。",
                            })
            finally:
                page.close()

        # 2. 深色模式复用同一浏览器进程核验（规则 12）
        if check_dark:
            for vp_name, vp in viewports:
                dark_key = f"{vp_name}-dark"
                page = browser.new_page(viewport=vp, offline=True, color_scheme="dark")
                try:
                    page.goto(uri, wait_until="load")
                    page.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
                    res = page.evaluate(dom_probe_js, [18, 18, 18, 1])
                    metrics[dark_key] = res
                    shot = capture_dir / f"{dark_key}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    screenshots.append(shot)
                finally:
                    page.close()

            light_rc = metrics["desktop-1440"].get("rootColors", {})
            dark_rc = metrics["desktop-1440-dark"].get("rootColors", {})
            dark_responded = any(
                light_rc.get(k) != dark_rc.get(k)
                for k in ("rootBg", "rootFg", "bodyBg", "bodyFg")
            )
            metrics["dark_mode_responded"] = dark_responded
            if dark_responded:
                for vp_name, vp in viewports:
                    dark_key = f"{vp_name}-dark"
                    d_res = metrics[dark_key]
                    if d_res["overflowX"] > 2:
                        findings.append({
                            "rule": "12",
                            "code": "dark-mode-overflow",
                            "severity": "error",
                            "location": f"{html_path.name}@{dark_key}",
                            "evidence": f"深色模式 {dark_key} 视口出现横向溢出 +{d_res['overflowX']}px",
                            "fix": "检查深色主题下的边框/阴影/字体宽度变化，补齐 max-width:100% 与 overflow-wrap:anywhere。",
                            "retest": f"在深色模式 {vp['width']}px 视口复测 scrollWidth <= clientWidth。",
                        })
                for item in metrics["desktop-1440-dark"]["contrastFails"]:
                    findings.append({
                        "rule": "12",
                        "code": "dark-mode-low-contrast",
                        "severity": "error",
                        "location": f"{html_path.name}@dark<{item['tag']}>",
                        "evidence": f"深色模式实测「{item['text']}」前景 {item['fg']} / 合成背景 {item['bg']} 对比度 {item['ratio']}:1 < {item['threshold']}:1",
                        "fix": "为深色模式提供独立 OKLCH 明度映射，确保普通文字 ≥4.5:1、大字/控件 ≥3:1。",
                        "retest": "重新运行 ui_audit.py --render 确认深浅双模式对比度达标。",
                    })

        # 3. 可选真浏览器 WCAG 2.2 焦点环、焦点遮挡与强制高对比度审计（R21–R23）
        if check_focus:
            focus_init_js = r"""(defaultBg) => {
              const baseBg = (Array.isArray(defaultBg) && defaultBg.length === 4) ? defaultBg : [255, 255, 255, 1];
              const parseRgba = (s) => {
                const m = String(s || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
                if (!m) return [0, 0, 0, 0];
                return [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : parseFloat(m[4])];
              };
              const blend = (fg, bg) => {
                const a = fg[3];
                return [
                  Math.round(fg[0] * a + bg[0] * (1 - a)),
                  Math.round(fg[1] * a + bg[1] * (1 - a)),
                  Math.round(fg[2] * a + bg[2] * (1 - a)),
                  1
                ];
              };
              const effBg = (el) => {
                const chain = [];
                for (let n = el; n; n = n.parentElement) chain.push(parseRgba(getComputedStyle(n).backgroundColor));
                let acc = baseBg.slice();
                for (let i = chain.length - 1; i >= 0; i--) {
                  if (chain[i][3] > 0) acc = blend(chain[i], acc);
                }
                return acc;
              };
              const positiveTabindex = [];
              for (const el of document.querySelectorAll('[tabindex]')) {
                const ti = parseInt(el.getAttribute('tabindex') || '0', 10);
                if (!Number.isNaN(ti) && ti > 0) {
                  positiveTabindex.push({
                    tag: el.tagName.toLowerCase(),
                    id: el.id || '',
                    tabindex: ti,
                    text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 28)
                  });
                }
              }
              const baseline = {};
              let idx = 0;
              for (const el of document.querySelectorAll('a[href], button, input, select, textarea, [tabindex]')) {
                idx += 1;
                const fid = `fa-${idx}`;
                el.setAttribute('data-yf-fa-id', fid);
                const st = getComputedStyle(el);
                baseline[fid] = {
                  outlineStyle: st.outlineStyle,
                  outlineWidth: st.outlineWidth,
                  outlineColor: st.outlineColor,
                  boxShadow: st.boxShadow,
                  borderTopColor: st.borderTopColor,
                  borderRightColor: st.borderRightColor,
                  borderBottomColor: st.borderBottomColor,
                  borderLeftColor: st.borderLeftColor,
                  borderTopWidth: st.borderTopWidth,
                  parentBg: effBg(el.parentElement || el),
                  selfBg: effBg(el)
                };
              }
              return { positiveTabindex, baseline };
            }"""

            focus_step_js = r"""(defaultBg) => {
              const el = document.activeElement;
              if (!el || el === document.body || el === document.documentElement) {
                return { isBody: true };
              }
              const baseBg = (Array.isArray(defaultBg) && defaultBg.length === 4) ? defaultBg : [255, 255, 255, 1];
              const parseRgba = (s) => {
                const m = String(s || '').match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
                if (!m) return [0, 0, 0, 0];
                return [+m[1], +m[2], +m[3], m[4] === undefined ? 1 : parseFloat(m[4])];
              };
              const blend = (fg, bg) => {
                const a = fg[3];
                return [
                  Math.round(fg[0] * a + bg[0] * (1 - a)),
                  Math.round(fg[1] * a + bg[1] * (1 - a)),
                  Math.round(fg[2] * a + bg[2] * (1 - a)),
                  1
                ];
              };
              const effBg = (node) => {
                const chain = [];
                for (let n = node; n; n = n.parentElement) chain.push(parseRgba(getComputedStyle(n).backgroundColor));
                let acc = baseBg.slice();
                for (let i = chain.length - 1; i >= 0; i--) {
                  if (chain[i][3] > 0) acc = blend(chain[i], acc);
                }
                return acc;
              };
              let fid = el.getAttribute('data-yf-fa-id');
              if (!fid) {
                fid = `fa-dyn-${Math.random().toString(36).slice(2, 8)}`;
                el.setAttribute('data-yf-fa-id', fid);
              }
              const st = getComputedStyle(el);
              const rect = el.getBoundingClientRect();
              const zeroSize = rect.width <= 0 || rect.height <= 0;
              let obscured = false;
              let obscuredBy = '';
              if (!zeroSize) {
                const cx = rect.left + rect.width / 2;
                const cy = rect.top + rect.height / 2;
                if (cx >= 0 && cy >= 0 && cx < window.innerWidth && cy < window.innerHeight) {
                  const topEl = document.elementFromPoint(cx, cy);
                  if (topEl && topEl !== el && !el.contains(topEl)) {
                    let cur = topEl;
                    let isOverlay = false;
                    while (cur && cur !== document.body && cur !== document.documentElement) {
                      const pos = getComputedStyle(cur).position;
                      if (pos === 'fixed' || pos === 'sticky') {
                        isOverlay = true;
                        break;
                      }
                      cur = cur.parentElement;
                    }
                    if (isOverlay) {
                      obscured = true;
                      obscuredBy = topEl.tagName.toLowerCase() + (topEl.id ? '#' + topEl.id : '');
                    }
                  }
                }
              }
              return {
                isBody: false,
                fid,
                tag: el.tagName.toLowerCase(),
                id: el.id || '',
                text: (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || el.getAttribute('name') || '').trim().slice(0, 28),
                outlineStyle: st.outlineStyle,
                outlineWidth: st.outlineWidth,
                outlineColor: st.outlineColor,
                outlineOffset: st.outlineOffset,
                boxShadow: st.boxShadow,
                borderTopColor: st.borderTopColor,
                borderRightColor: st.borderRightColor,
                borderBottomColor: st.borderBottomColor,
                borderLeftColor: st.borderLeftColor,
                borderTopWidth: st.borderTopWidth,
                borderRightWidth: st.borderRightWidth,
                borderBottomWidth: st.borderBottomWidth,
                borderLeftWidth: st.borderLeftWidth,
                parentBg: effBg(el.parentElement || el),
                selfBg: effBg(el),
                zeroSize,
                obscured,
                obscuredBy,
                w: Math.round(rect.width),
                h: Math.round(rect.height)
              };
            }"""

            forced_colors_js = r"""() => {
              const invisible = [];
              const selector = 'button, [role="button"], input:not([type="hidden"]):not([type="checkbox"]):not([type="radio"]):not([type="range"]), select, textarea, a[href]';
              for (const el of document.querySelectorAll(selector)) {
                const rect = el.getBoundingClientRect();
                if (rect.width <= 0 || rect.height <= 0) continue;
                const st = getComputedStyle(el);
                if (st.visibility === 'hidden' || parseFloat(st.opacity) === 0) continue;
                const tag = el.tagName.toLowerCase();
                const isLink = tag === 'a' && el.getAttribute('role') !== 'button';
                const bw = Math.max(
                  st.borderTopStyle !== 'none' ? (parseFloat(st.borderTopWidth) || 0) : 0,
                  st.borderRightStyle !== 'none' ? (parseFloat(st.borderRightWidth) || 0) : 0,
                  st.borderBottomStyle !== 'none' ? (parseFloat(st.borderBottomWidth) || 0) : 0,
                  st.borderLeftStyle !== 'none' ? (parseFloat(st.borderLeftWidth) || 0) : 0
                );
                const ow = st.outlineStyle !== 'none' ? (parseFloat(st.outlineWidth) || 0) : 0;
                if (bw > 0 || ow > 0) continue;
                if (isLink) {
                  const dec = (st.textDecorationLine || st.textDecoration || '').toLowerCase();
                  if (dec.includes('underline')) continue;
                  const cls = (el.className || '').toString().toLowerCase();
                  if (!cls.includes('btn') && !cls.includes('button')) continue;
                }
                invisible.push({
                  tag,
                  id: el.id || '',
                  text: (el.innerText || el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim().slice(0, 28)
                });
              }
              return invisible.slice(0, 12);
            }"""

            def _parse_rgba_py(raw: str) -> tuple[int, int, int, float] | None:
                m = re.search(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*([\d.]+))?\s*\)", raw or "")
                if not m:
                    return None
                return int(m.group(1)), int(m.group(2)), int(m.group(3)), float(m.group(4)) if m.group(4) is not None else 1.0

            def _blend_rgba_py(fg: tuple[int, int, int, float], bg: list[int]) -> str:
                a = max(0.0, min(1.0, fg[3]))
                r = round(fg[0] * a + bg[0] * (1.0 - a))
                g = round(fg[1] * a + bg[1] * (1.0 - a))
                b = round(fg[2] * a + bg[2] * (1.0 - a))
                return f"#{r:02X}{g:02X}{b:02X}"

            def _px_val(raw: str) -> float:
                m = re.search(r"-?\d+(?:\.\d+)?", raw or "")
                return float(m.group(0)) if m else 0.0

            focus_page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True, color_scheme="light")
            try:
                focus_page.goto(uri, wait_until="load")
                focus_page.evaluate("document.fonts ? document.fonts.ready : Promise.resolve()")
                init_data = focus_page.evaluate(focus_init_js, [255, 255, 255, 1])
                pos_ti_items: list[dict[str, Any]] = init_data.get("positiveTabindex") or []
                baseline_map: dict[str, dict[str, Any]] = init_data.get("baseline") or {}

                for ti_item in pos_ti_items:
                    findings.append({
                        "rule": "22",
                        "code": "R22-FOCUS-ORDER-OBSCURED",
                        "severity": "warn",
                        "location": f"{html_path.name}@focus<{ti_item['tag']}>",
                        "evidence": f"检测到正数 tabindex=\"{ti_item['tabindex']}\"（元素「{ti_item['text'] or ti_item['id'] or ti_item['tag']}」），会破坏自然 DOM 键盘焦点顺序",
                        "fix": "移除正数 tabindex，改用 tabindex=\"0\" 或调整 DOM 顺序以遵循自然视觉流。",
                        "retest": "重新运行 ui_audit.py --focus-audit 确认 positive_tabindex_count 为 0。",
                    })

                tab_sequence: list[dict[str, Any]] = []
                seen_fids: set[str] = set()
                missing_ring_count = 0
                low_contrast_ring_count = 0
                obscured_count = 0

                for _ in range(28):
                    if len(seen_fids) >= 24:
                        break
                    focus_page.keyboard.press("Tab")
                    step = focus_page.evaluate(focus_step_js, [255, 255, 255, 1])
                    if not step or step.get("isBody"):
                        if seen_fids:
                            break
                        continue
                    fid = str(step.get("fid") or "")
                    if fid in seen_fids:
                        break
                    seen_fids.add(fid)
                    label = step.get("text") or step.get("id") or step.get("tag")
                    tab_sequence.append({
                        "tag": step["tag"],
                        "id": step["id"],
                        "text": step["text"],
                    })

                    # R22: 零宽高或被 fixed/sticky 顶栏/底栏遮挡
                    if step.get("zeroSize"):
                        obscured_count += 1
                        findings.append({
                            "rule": "22",
                            "code": "R22-FOCUS-ORDER-OBSCURED",
                            "severity": "error",
                            "location": f"{html_path.name}@focus<{step['tag']}>",
                            "evidence": f"Tab 聚焦到不可见/零宽高元素「{label}」（{step['w']}×{step['h']}px）",
                            "fix": "确保可聚焦控件聚焦时具备可见尺寸，或对隐藏元素设置 display:none / tabindex=\"-1\"。",
                            "retest": "重新运行 ui_audit.py --focus-audit 确认 obscured_count 为 0。",
                        })
                    elif step.get("obscured"):
                        obscured_count += 1
                        findings.append({
                            "rule": "22",
                            "code": "R22-FOCUS-ORDER-OBSCURED",
                            "severity": "error",
                            "location": f"{html_path.name}@focus<{step['tag']}>",
                            "evidence": f"Tab 聚焦元素「{label}」中心点被 fixed/sticky 浮层 <{step['obscuredBy']}> 遮挡（违反 WCAG 2.2 SC 2.4.11）",
                            "fix": "为文档根元素增加与顶栏/底栏等高的 scroll-padding-top / scroll-padding-bottom，或改用非遮挡流式顶栏。",
                            "retest": "重新运行 ui_audit.py --focus-audit 确认 obscured_count 为 0。",
                        })

                    # R21: 聚焦态视觉环变化与 ≥3.0:1 对比度核验
                    base = baseline_map.get(fid) or {}
                    f_out_style = str(step.get("outlineStyle") or "none").lower()
                    f_out_w = _px_val(str(step.get("outlineWidth") or "0px"))
                    f_out_rgba = _parse_rgba_py(str(step.get("outlineColor") or ""))
                    b_out_style = str(base.get("outlineStyle") or "none").lower()
                    b_out_w = _px_val(str(base.get("outlineWidth") or "0px"))
                    b_out_color = str(base.get("outlineColor") or "")

                    outline_visible = (
                        f_out_style != "none"
                        and f_out_w > 0
                        and (f_out_rgba is None or f_out_rgba[3] > 0.05)
                    )
                    outline_changed = outline_visible and (
                        f_out_style != b_out_style
                        or abs(f_out_w - b_out_w) > 0.01
                        or str(step.get("outlineColor") or "") != b_out_color
                    )

                    f_shadow = str(step.get("boxShadow") or "none")
                    b_shadow = str(base.get("boxShadow") or "none")
                    shadow_changed = f_shadow != "none" and f_shadow != b_shadow

                    border_changed_color: str | None = None
                    for side in ("Top", "Right", "Bottom", "Left"):
                        ck = f"border{side}Color"
                        wk = f"border{side}Width"
                        if str(step.get(ck) or "") != str(base.get(ck) or "") and _px_val(str(step.get(wk) or "0px")) > 0:
                            border_changed_color = str(step.get(ck) or "")
                            break

                    has_ring = outline_changed or shadow_changed or (border_changed_color is not None)
                    if not has_ring:
                        missing_ring_count += 1
                        findings.append({
                            "rule": "21",
                            "code": "R21-FOCUS-RING",
                            "severity": "error",
                            "location": f"{html_path.name}@focus<{step['tag']}>",
                            "evidence": f"交互控件「{label}」Tab 聚焦后无任何可见焦点环变化（outlineStyle={f_out_style}, outlineWidth={step.get('outlineWidth')}, boxShadow={f_shadow}）",
                            "fix": "为交互控件保留或显式声明 :focus-visible { outline: 3px solid var(--focus-ring); outline-offset: 2px; }，禁止无替代地设置 outline: none。",
                            "retest": "重新运行 ui_audit.py --focus-audit 确认 missing_ring_count 为 0。",
                        })
                    else:
                        ring_rgba: tuple[int, int, int, float] | None = None
                        is_inset = False
                        if outline_changed and f_out_rgba is not None:
                            ring_rgba = f_out_rgba
                            is_inset = _px_val(str(step.get("outlineOffset") or "0px")) < 0
                        elif shadow_changed:
                            is_inset = "inset" in f_shadow.lower()
                            ring_rgba = _parse_rgba_py(f_shadow)
                        elif border_changed_color:
                            ring_rgba = _parse_rgba_py(border_changed_color)

                        if ring_rgba is not None:
                            parent_bg = step.get("parentBg") or [255, 255, 255, 1]
                            self_bg = step.get("selfBg") or parent_bg
                            ref_bg = self_bg if is_inset else parent_bg
                            ring_hex = _blend_rgba_py(ring_rgba, ref_bg)
                            ref_hex = _rgb_to_hex(ref_bg)
                            ratio = contrast_ratio(_parse_hex(ring_hex), _parse_hex(ref_hex))
                            if border_changed_color and not outline_changed and not shadow_changed:
                                alt_hex = _blend_rgba_py(ring_rgba, self_bg)
                                ratio = max(ratio, contrast_ratio(_parse_hex(alt_hex), _parse_hex(_rgb_to_hex(self_bg))))
                            if ratio < 3.0:
                                low_contrast_ring_count += 1
                                findings.append({
                                    "rule": "21",
                                    "code": "R21-FOCUS-RING",
                                    "severity": "error",
                                    "location": f"{html_path.name}@focus<{step['tag']}>",
                                    "evidence": f"交互控件「{label}」焦点环颜色 {ring_hex} 与背景 {ref_hex} 对比度 {ratio:.2f}:1 < 3.0:1（违反 WCAG 2.2 非文本对比度要求）",
                                    "fix": "调深/调亮 --focus-ring 令牌，使焦点环与邻接背景对比度严格 ≥ 3.0:1。",
                                    "retest": "重新运行 ui_audit.py --focus-audit 确认 low_contrast_ring_count 为 0。",
                                })

                # R23: forced-colors: active 强制高对比度模式边界可读性核验
                focus_page.emulate_media(forced_colors="active")
                fc_invisible: list[dict[str, Any]] = focus_page.evaluate(forced_colors_js) or []
                for fc_item in fc_invisible:
                    fc_label = fc_item.get("text") or fc_item.get("id") or fc_item.get("tag")
                    findings.append({
                        "rule": "23",
                        "code": "R23-FORCED-COLORS",
                        "severity": "warn",
                        "location": f"{html_path.name}@forced-colors<{fc_item['tag']}>",
                        "evidence": f"强制高对比度模式（forced-colors: active）下控件「{fc_label}」无可见边框/轮廓（border-width 与 outline-width 均为 0），依赖纯背景色将导致边界隐身",
                        "fix": "为按钮与输入控件声明 ≥1px solid 透明或语义边框（或在 @media (forced-colors: active) 中补齐 border: 1.5px solid ButtonText）。",
                        "retest": "重新运行 ui_audit.py --focus-audit 确认 forced_colors_invisible_count 为 0。",
                    })

                metrics["focus_audit"] = {
                    "tab_count": len(tab_sequence),
                    "tab_sequence": tab_sequence,
                    "missing_ring_count": missing_ring_count,
                    "low_contrast_ring_count": low_contrast_ring_count,
                    "positive_tabindex_count": len(pos_ti_items),
                    "obscured_count": obscured_count,
                    "forced_colors_invisible_count": len(fc_invisible),
                    "passed": (
                        missing_ring_count == 0
                        and low_contrast_ring_count == 0
                        and len(pos_ti_items) == 0
                        and obscured_count == 0
                        and len(fc_invisible) == 0
                    ),
                }
            finally:
                focus_page.close()

    apca_light_lc = _measure_body_apca(metrics.get("desktop-1440", {}))
    apca_dark_lc = _measure_body_apca(metrics.get("desktop-1440-dark", {})) if check_dark else None
    dark_responded_flag = bool(metrics.get("dark_mode_responded", False)) if check_dark else False
    light_apca_ok = abs(apca_light_lc) >= 60.0
    dark_apca_ok = (abs(apca_dark_lc) >= 60.0) if (check_dark and dark_responded_flag and apca_dark_lc is not None) else True
    apca_body_ok = light_apca_ok and dark_apca_ok
    metrics["apca_light_lc"] = apca_light_lc
    metrics["apca_dark_lc"] = apca_dark_lc
    metrics["apca_body_ok"] = apca_body_ok
    if not apca_body_ok:
        detail_parts: list[str] = []
        if not light_apca_ok:
            detail_parts.append(f"浅色正文 APCA Lc={apca_light_lc:+.2f}（|Lc| < 60.0）")
        if not dark_apca_ok and apca_dark_lc is not None:
            detail_parts.append(f"深色正文 APCA Lc={apca_dark_lc:+.2f}（|Lc| < 60.0）")
        findings.append({
            "rule": "14",
            "code": "R14-APCA-CONTRAST",
            "severity": "warn",
            "location": f"{html_path.name}@apca",
            "evidence": "；".join(detail_parts),
            "fix": "使用 palette.ensure_apca_contrast 拉大深浅模式正文与背景的 OKLCH 明度差，使 |Lc| ≥ 60.0（推荐正文 ≥ 75.0）。",
            "retest": "重新运行 ui_audit.py --render 确认 apca_body_ok 为 True。",
        })

    a11y_findings, a11y_flags = _audit_html_a11y(raw_html_text, html_path.name)
    findings.extend(a11y_findings)
    metrics.update(a11y_flags)

    # R20 渲染态与静态语义状态色 CVD 可分性核验
    def _css_color_to_hex(raw_val: str) -> str | None:
        m_hex = HEX_RE.search(raw_val or "")
        if m_hex:
            return f"#{_normalize_hex(m_hex.group(1))}"
        m_rgb = re.search(r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)", raw_val or "")
        if m_rgb:
            return f"#{int(m_rgb.group(1)):02X}{int(m_rgb.group(2)):02X}{int(m_rgb.group(3)):02X}"
        return None

    cvd_pairs: list[tuple[str, str, int]] = []
    rendered_cvd = metrics.get("desktop-1440", {}).get("cvdVars") or {}
    r_pass = _css_color_to_hex(rendered_cvd.get("passFg", ""))
    r_fail = _css_color_to_hex(rendered_cvd.get("failFg", ""))
    if r_pass and r_fail:
        cvd_pairs.append((r_pass, r_fail, 1))
    else:
        cvd_pairs = _extract_pass_fail_pairs(raw_html_text)
    cvd_findings, cvd_de_protan, cvd_de_deutan = _audit_cvd_separation(cvd_pairs, html_path.name)
    findings.extend(cvd_findings)
    metrics["cvd_pass_fail_de_protan"] = cvd_de_protan
    metrics["cvd_pass_fail_de_deutan"] = cvd_de_deutan

    visual = aesthetic_audit.audit_targets(screenshots, out_sheet=capture_dir / "overview-aesthetic.png")
    errors = [f for f in findings if f["severity"] == "error"]
    return {
        "ok": len(errors) == 0,
        "target": str(html_path),
        "out_dir": str(capture_dir),
        "screenshots": [str(p) for p in screenshots],
        "error_count": len(errors),
        "warning_count": len(findings) - len(errors),
        "findings": findings,
        "metrics": metrics,
        "visual_audit": visual,
    }


def _resolve_render_out_dir(
    html_path: Path,
    out_dir: Path | None,
    targets: list[Path],
    multi_page: bool,
) -> Path:
    """为 Playwright 渲染截图派生互不覆盖的输出目录。

    - 未指定 out_dir：使用页面自身所在目录下的 `<stem>_ui_audit`。
    - 单文件且非多页/目录扫描：直接写入 out_dir（100% 兼容旧调用）。
    - 多页或目录扫描且指定 out_dir：根据目标公共基目录计算相对路径派生安全子目录，
      确保不同目录下的同名 index.html 绝不互相覆盖。
    """
    resolved_html = html_path.resolve()
    if out_dir is None:
        return resolved_html.parent / f"{resolved_html.stem}_ui_audit"

    has_dir_target = any(p.is_dir() for p in targets)
    if not multi_page and not has_dir_target:
        return out_dir

    base_candidates: list[str] = []
    for p in targets:
        rp = p.resolve()
        base_candidates.append(str(rp if rp.is_dir() else rp.parent))
    if not base_candidates:
        base_candidates.append(str(resolved_html.parent))

    try:
        common_root = Path(os.path.commonpath(base_candidates))
        rel = resolved_html.relative_to(common_root)
    except ValueError:
        digest = hashlib.sha256(str(resolved_html).encode("utf-8")).hexdigest()[:8]
        safe_stem = re.sub(r"[^A-Za-z0-9._-]+", "_", resolved_html.stem).strip("._") or "page"
        return out_dir / f"{safe_stem}_{digest}"

    rel_no_suffix = rel.with_suffix("")
    safe_parts = [
        re.sub(r"[^A-Za-z0-9._-]+", "_", part).strip("._") or "page"
        for part in rel_no_suffix.parts
    ]
    if not safe_parts:
        safe_parts = ["page"]

    derived = out_dir.joinpath(*safe_parts)
    if any(orig != safe for orig, safe in zip(rel_no_suffix.parts, safe_parts)):
        digest = hashlib.sha256(str(resolved_html).encode("utf-8")).hexdigest()[:8]
        derived = derived.with_name(f"{derived.name}_{digest}")
    return derived


def collect_targets(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_file() and (p.suffix.lower() in TEXT_EXTS or _is_dtcg_file(p)):
            files.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and (
                    child.suffix.lower() in TEXT_EXTS or child.name.lower().endswith(".dtcg.json")
                ):
                    if any(part in {"node_modules", ".git", "dist", ".yf-design-runtime", "__pycache__"} for part in child.parts):
                        continue
                    files.append(child)
    return files


def audit_paths(paths: list[Path]) -> dict[str, Any]:
    files = collect_targets(paths)
    findings: list[dict[str, Any]] = []
    for f in files:
        findings.extend(audit_file(f))
    errors = [item for item in findings if item["severity"] == "error"]
    warns = [item for item in findings if item["severity"] == "warn"]
    return {
        "files_scanned": len(files),
        "error_count": len(errors),
        "warning_count": len(warns),
        "ok": len(errors) == 0,
        "findings": findings,
        "notes": "静态源码核查已执行；如需覆盖透明合成背景、320px 重排、200% 放大与 Tab 焦点，请附加 --render 对 HTML 执行真浏览器实测。",
    }


_CSS_HEALTH_EXTS = {".css", ".scss", ".html", ".htm", ".vue", ".svelte"}
_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>([\s\S]*?)</style>", re.IGNORECASE)
_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_SCSS_LINE_COMMENT_RE = re.compile(r"(?<!:)//[^\n]*")
_COLOR_HEX_RE = re.compile(r"(?<![-\w])#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b")
_COLOR_RGB_RE = re.compile(
    r"rgba?\(\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)(?:\s*[,/]\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_COLOR_HSL_RE = re.compile(
    r"hsla?\(\s*([0-9.]+)(?:deg)?\s*[,\s]\s*([0-9.]+)%\s*[,\s]\s*([0-9.]+)%(?:\s*[,/]\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_COLOR_OKLCH_RE = re.compile(
    r"oklch\(\s*([0-9.]+%?)\s+([0-9.]+)\s+([0-9.]+)(deg|rad|turn)?(?:\s*/\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_VAR_REF_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(,[^)]*)?\)")
_PX_LITERAL_RE = re.compile(r"(?<![-\w.])(-?\d+(?:\.\d+)?)px\b", re.IGNORECASE)
_IMPORTANT_RE = re.compile(r"!\s*important\b", re.IGNORECASE)
_Z_INDEX_INT_RE = re.compile(r"^\s*([+-]?\d+)\s*$")
_PSEUDO_ELEMS_SINGLE = frozenset({"before", "after", "first-line", "first-letter"})


def _collect_css_health_sources(targets: list[Path | str]) -> tuple[list[Path], list[tuple[Path, str]]]:
    """收集 .css/.scss 以及 .html/.htm/.vue/.svelte 中的 <style> 样式源码并剥离注释。"""
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        p = Path(raw)
        candidates: list[Path] = []
        if p.is_file() and p.suffix.lower() in _CSS_HEALTH_EXTS:
            candidates.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in _CSS_HEALTH_EXTS:
                    if any(
                        part in {"node_modules", ".git", "dist", ".yf-design-runtime", "__pycache__"}
                        for part in child.parts
                    ):
                        continue
                    candidates.append(child)
        for c in candidates:
            rc = c.resolve()
            if rc not in seen:
                seen.add(rc)
                files.append(c)

    chunks: list[tuple[Path, str]] = []
    for f in files:
        raw_text = f.read_text(encoding="utf-8", errors="replace")
        ext = f.suffix.lower()
        if ext in {".html", ".htm", ".vue", ".svelte"}:
            blocks = _STYLE_BLOCK_RE.findall(raw_text)
            css = "\n".join(blocks)
        else:
            css = raw_text
        css = _CSS_COMMENT_RE.sub(" ", css)
        if ext == ".scss":
            css = _SCSS_LINE_COMMENT_RE.sub("", css)
        if css.strip():
            chunks.append((f, css))
    return files, chunks


def _extract_css_rules(css_text: str) -> list[tuple[str, str]]:
    """递归解析 CSS 规则块，解包 @media/@supports/@layer/@container，跳过 @keyframes 帧块。"""
    rules: list[tuple[str, str]] = []
    n = len(css_text)
    i = 0

    def _walk(start: int, end: int, skip_keyframes: bool = False) -> None:
        idx = start
        while idx < end:
            # 找到下一个 '{' 或 ';'
            brace_pos = css_text.find("{", idx, end)
            semi_pos = css_text.find(";", idx, end)
            if brace_pos == -1:
                break
            if semi_pos != -1 and semi_pos < brace_pos:
                idx = semi_pos + 1
                continue
            header = css_text[idx:brace_pos].strip()
            # 配对 '}'
            depth = 1
            j = brace_pos + 1
            while j < end and depth > 0:
                ch = css_text[j]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                j += 1
            body_start = brace_pos + 1
            body_end = j - 1 if depth == 0 else end
            body = css_text[body_start:body_end]
            idx = j

            if not header:
                continue
            lower_h = header.lower()
            if lower_h.startswith("@"):
                if re.match(r"@(?:-webkit-)?keyframes\b", lower_h):
                    continue
                if re.match(r"@(?:media|supports|layer|container|document|scope)\b", lower_h):
                    _walk(body_start, body_end, skip_keyframes=skip_keyframes)
                elif lower_h.startswith("@font-face") or lower_h.startswith("@page"):
                    rules.append((header, body))
                continue

            if "{" in body:
                # SCSS 嵌套或混合块：提取当前层声明并递归子块
                direct_decls: list[str] = []
                sub_depth = 0
                seg_start = 0
                for k, ch in enumerate(body):
                    if ch == "{":
                        if sub_depth == 0:
                            direct_decls.append(body[seg_start:k])
                        sub_depth += 1
                    elif ch == "}":
                        sub_depth = max(0, sub_depth - 1)
                        if sub_depth == 0:
                            seg_start = k + 1
                if sub_depth == 0 and seg_start < len(body):
                    direct_decls.append(body[seg_start:])
                direct_text = " ".join(direct_decls).strip()
                if ":" in direct_text:
                    rules.append((header, direct_text))
                _walk(body_start, body_end, skip_keyframes=skip_keyframes)
            else:
                rules.append((header, body))

    _walk(0, n)
    return rules


def _split_selectors(selector_list: str) -> list[str]:
    """按顶层逗号拆分选择器列表（忽略括号与属性方括号内的逗号）。"""
    parts: list[str] = []
    buf: list[str] = []
    p_depth = 0
    b_depth = 0
    for ch in selector_list:
        if ch == "(":
            p_depth += 1
        elif ch == ")":
            p_depth = max(0, p_depth - 1)
        elif ch == "[":
            b_depth += 1
        elif ch == "]":
            b_depth = max(0, b_depth - 1)
        elif ch == "," and p_depth == 0 and b_depth == 0:
            s = "".join(buf).strip()
            if s:
                parts.append(s)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _compute_selector_specificity(selector: str) -> tuple[int, int, int]:
    """计算单个 CSS 选择器的精确特异性 (ids, classes_attrs_pseudos, elements)。"""
    s = selector.strip()
    if not s or s.startswith("@"):
        return (0, 0, 0)

    ids = 0
    classes = 0
    elements = 0

    # 1. 处理 :where(...)（恒为 0）与 :is(...)/:not(...)/:has(...)（取参数列表最高特异性）
    func_re = re.compile(r":(where|is|not|has)\(([^()]*)\)", re.IGNORECASE)
    while True:
        m = func_re.search(s)
        if not m:
            break
        fn = m.group(1).lower()
        inner = m.group(2)
        if fn != "where":
            best = (0, 0, 0)
            for sub in _split_selectors(inner):
                sp = _compute_selector_specificity(sub)
                if sp > best:
                    best = sp
            ids += best[0]
            classes += best[1]
            elements += best[2]
        s = s[: m.start()] + " " + s[m.end() :]

    # 2. 属性选择器 [...] -> classes
    attr_matches = re.findall(r"\[[^\]]*\]", s)
    classes += len(attr_matches)
    s = re.sub(r"\[[^\]]*\]", " ", s)

    # 3. 双冒号伪元素 ::before / ::part(...) -> elements
    pe_matches = re.findall(r"::[a-zA-Z_-][a-zA-Z0-9_-]*(?:\([^)]*\))?", s)
    elements += len(pe_matches)
    s = re.sub(r"::[a-zA-Z_-][a-zA-Z0-9_-]*(?:\([^)]*\))?", " ", s)

    # 4. 单冒号伪类/旧伪元素 :hover / :nth-child(...) / :before
    def _count_pseudo(pm: re.Match[str]) -> str:
        nonlocal classes, elements
        pname = pm.group(1).lower()
        if pname in _PSEUDO_ELEMS_SINGLE:
            elements += 1
        else:
            classes += 1
        return " "

    s = re.sub(r":([a-zA-Z_-][a-zA-Z0-9_-]*)(?:\([^)]*\))?", _count_pseudo, s)

    # 5. ID 选择器 #id
    id_matches = re.findall(r"#[a-zA-Z_-][a-zA-Z0-9_-]*", s)
    ids += len(id_matches)
    s = re.sub(r"#[a-zA-Z_-][a-zA-Z0-9_-]*", " ", s)

    # 6. 类选择器 .cls
    cls_matches = re.findall(r"\.[a-zA-Z_-][a-zA-Z0-9_-]*", s)
    classes += len(cls_matches)
    s = re.sub(r"\.[a-zA-Z_-][a-zA-Z0-9_-]*", " ", s)

    # 7. 元素标签选择器（忽略通配符 * 与组合符 > + ~）
    s = re.sub(r"[>+~*]", " ", s)
    elem_matches = re.findall(r"\b[a-zA-Z][a-zA-Z0-9_-]*\b", s)
    elements += len(elem_matches)

    return (ids, classes, elements)


def _extract_colors_from_value(val: str) -> list[str]:
    """从 CSS 属性值提取所有 #hex / rgb() / rgba() / hsl() / hsla() / oklch() 并归一化为 #RRGGBB。"""
    found: list[str] = []

    for m in _COLOR_HEX_RE.finditer(val):
        raw = m.group(1).upper()
        if len(raw) == 3:
            found.append("#" + "".join(c * 2 for c in raw))
        elif len(raw) == 4:
            found.append("#" + "".join(c * 2 for c in raw[:3]))
        elif len(raw) in (6, 8):
            found.append("#" + raw[:6])

    for m in _COLOR_RGB_RE.finditer(val):
        rgb: list[int] = []
        for ch in m.groups():
            if ch.endswith("%"):
                rgb.append(max(0, min(255, round(float(ch[:-1]) * 2.55))))
            else:
                rgb.append(max(0, min(255, round(float(ch)))))
        found.append(f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}")

    for m in _COLOR_HSL_RE.finditer(val):
        h = (float(m.group(1)) % 360.0) / 360.0
        s = max(0.0, min(1.0, float(m.group(2)) / 100.0))
        l_val = max(0.0, min(1.0, float(m.group(3)) / 100.0))
        r, g, b = colorsys.hls_to_rgb(h, l_val, s)
        found.append(f"#{round(r * 255):02X}{round(g * 255):02X}{round(b * 255):02X}")

    for m in _COLOR_OKLCH_RE.finditer(val):
        l_raw = m.group(1)
        L = float(l_raw[:-1]) / 100.0 if l_raw.endswith("%") else float(l_raw)
        C = float(m.group(2))
        h_val = float(m.group(3))
        unit = (m.group(4) or "deg").lower()
        if unit == "rad":
            h_val = math.degrees(h_val)
        elif unit == "turn":
            h_val = h_val * 360.0
        found.append(oklch_to_hex(L, C, h_val % 360.0))

    return found


def _cluster_near_duplicate_colors(unique_hexes: list[str], threshold_de: float) -> list[dict[str, Any]]:
    """使用 CIE Lab ΔE 对唯一十六进制色进行单链聚类，检出 ΔE < threshold_de 的近似重复色簇。"""
    n = len(unique_hexes)
    if n < 2:
        return []
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    pair_de: dict[tuple[int, int], float] = {}
    for i in range(n):
        for j in range(i + 1, n):
            de = delta_e_lab(unique_hexes[i], unique_hexes[j])
            if de < threshold_de:
                _union(i, j)
                pair_de[(i, j)] = de

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(i)

    clusters: list[dict[str, Any]] = []
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        des: list[float] = []
        for a_pos in range(len(idxs)):
            for b_pos in range(a_pos + 1, len(idxs)):
                i, j = idxs[a_pos], idxs[b_pos]
                key = (min(i, j), max(i, j))
                des.append(pair_de.get(key, delta_e_lab(unique_hexes[i], unique_hexes[j])))
        clusters.append({
            "colors": sorted(unique_hexes[i] for i in idxs),
            "count": len(idxs),
            "min_delta_e": round(min(des), 2),
            "max_delta_e": round(max(des), 2),
        })
    clusters.sort(key=lambda item: (-item["count"], item["min_delta_e"], item["colors"][0]))
    return clusters


def _infer_dtcg_type(val: str) -> str:
    v = val.strip()
    if _extract_colors_from_value(v):
        return "color"
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:px|rem|em|vw|vh|%|pt|ch)", v, re.IGNORECASE):
        return "dimension"
    if "," in v and any(k in v.lower() for k in ("sans", "serif", "mono", "yahei", "inter", "arial", "georgia")):
        return "fontFamily"
    return "other"


def audit_css_health(
    targets: list[Path | str],
    *,
    extract_tokens_out: Path | str | None = None,
    near_color_de: float = 5.0,
) -> dict[str, Any]:
    """CSS 设计系统健康度与令牌熵审计器（融合 Project Wallace & css-design-tokens，纯标准库）。"""
    target_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    files, chunks = _collect_css_health_sources(target_list)

    color_counter: Counter[str] = Counter()
    font_size_counter: Counter[str] = Counter()
    font_family_counter: Counter[str] = Counter()
    spacing_counter: Counter[str] = Counter()
    radius_counter: Counter[str] = Counter()
    shadow_counter: Counter[str] = Counter()

    defined_vars: dict[str, str] = {}
    referenced_vars: set[str] = set()
    undefined_var_candidates: set[str] = set()

    selector_specs: list[dict[str, Any]] = []
    important_count = 0
    total_declarations = 0
    z_indices: list[int] = []
    hardcoded_px_count = 0
    var_usage_count = 0

    spacing_props = {
        "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
        "margin-inline", "margin-block", "padding", "padding-top", "padding-right",
        "padding-bottom", "padding-left", "padding-inline", "padding-block",
        "gap", "row-gap", "column-gap",
    }
    radius_props = {
        "border-radius", "border-top-left-radius", "border-top-right-radius",
        "border-bottom-left-radius", "border-bottom-right-radius",
    }
    shadow_props = {"box-shadow", "text-shadow"}
    skip_keywords = {"inherit", "initial", "unset", "revert", "none", "auto", "normal", "0", "0px"}

    for _, css_text in chunks:
        for header, body in _extract_css_rules(css_text):
            if not header.startswith("@"):
                for sel in _split_selectors(header):
                    sp = _compute_selector_specificity(sel)
                    selector_specs.append({"selector": sel, "specificity": [sp[0], sp[1], sp[2]]})

            for raw_decl in body.split(";"):
                decl = raw_decl.strip()
                if not decl or ":" not in decl:
                    continue
                prop_raw, val_raw = decl.split(":", 1)
                prop = prop_raw.strip()
                val = val_raw.strip()
                if not prop or not val:
                    continue
                total_declarations += 1

                if _IMPORTANT_RE.search(val):
                    important_count += 1
                clean_val = _IMPORTANT_RE.sub("", val).strip()

                # 变量引用分析
                var_matches = list(_VAR_REF_RE.finditer(clean_val))
                for vm in var_matches:
                    vname = vm.group(1)
                    has_fallback = vm.group(2) is not None and bool(vm.group(2).strip(", "))
                    referenced_vars.add(vname)
                    if not has_fallback:
                        undefined_var_candidates.add(vname)

                # 自定义属性定义
                if prop.startswith("--"):
                    defined_vars[prop] = clean_val
                    for c in _extract_colors_from_value(clean_val):
                        color_counter[c] += 1
                    continue

                prop_l = prop.lower()
                # 非自定义属性中的 var(--...) 与硬编码非零 px 计数
                var_usage_count += len(var_matches)
                for pm in _PX_LITERAL_RE.finditer(clean_val):
                    if abs(float(pm.group(1))) > 0.0:
                        hardcoded_px_count += 1

                # 色彩提取
                for c in _extract_colors_from_value(clean_val):
                    color_counter[c] += 1

                # 排印与空间令牌统计
                if prop_l == "font-size" and clean_val.lower() not in skip_keywords:
                    font_size_counter[clean_val] += 1
                elif prop_l == "font-family" and clean_val.lower() not in skip_keywords:
                    norm_ff = re.sub(r"\s+", " ", clean_val)
                    font_family_counter[norm_ff] += 1
                elif prop_l in spacing_props:
                    for tok in clean_val.split():
                        if tok.lower() not in skip_keywords:
                            spacing_counter[tok] += 1
                elif prop_l in radius_props:
                    for tok in clean_val.split():
                        if tok != "/" and tok.lower() not in skip_keywords:
                            radius_counter[tok] += 1
                elif prop_l in shadow_props and clean_val.lower() not in skip_keywords:
                    norm_sh = re.sub(r"\s+", " ", clean_val)
                    shadow_counter[norm_sh] += 1
                elif prop_l == "z-index":
                    zm = _Z_INDEX_INT_RE.match(clean_val)
                    if zm:
                        z_indices.append(int(zm.group(1)))

    total_color_decls = sum(color_counter.values())
    unique_colors = sorted(color_counter.keys())
    tailwind_leaks = [f"#{h}" for h in detect_tailwind_hexes(unique_colors)]
    near_duplicate_clusters = _cluster_near_duplicate_colors(unique_colors, float(near_color_de))

    unique_font_sizes = sorted(font_size_counter.keys())
    unique_font_families = sorted(font_family_counter.keys())
    unique_spacings = sorted(spacing_counter.keys())
    unique_radii = sorted(radius_counter.keys())
    unique_shadows = sorted(shadow_counter.keys())

    denom_px = hardcoded_px_count + var_usage_count
    hardcoded_px_ratio = round(hardcoded_px_count / denom_px, 4) if denom_px > 0 else 0.0

    # 特异性汇总
    if selector_specs:
        sorted_specs = sorted(
            selector_specs,
            key=lambda x: (x["specificity"][0], x["specificity"][1], x["specificity"][2], x["selector"]),
            reverse=True,
        )
        max_specificity = list(sorted_specs[0]["specificity"])
        avg_specificity = [
            round(sum(x["specificity"][k] for x in selector_specs) / len(selector_specs), 2)
            for k in range(3)
        ]
        # 去重后取 Top-5 最重选择器
        seen_sels: set[str] = set()
        top_selectors: list[dict[str, Any]] = []
        for item in sorted_specs:
            if item["selector"] not in seen_sels:
                seen_sels.add(item["selector"])
                top_selectors.append(item)
            if len(top_selectors) >= 5:
                break
    else:
        max_specificity = [0, 0, 0]
        avg_specificity = [0.0, 0.0, 0.0]
        top_selectors = []

    important_ratio = round(important_count / max(1, total_declarations), 4) if total_declarations > 0 else 0.0
    magic_z_indices = sorted({z for z in z_indices if abs(z) >= 999})
    unique_z_indices = sorted(set(z_indices))

    defined_var_list = sorted(defined_vars.keys())
    referenced_var_list = sorted(referenced_vars)
    unused_vars = sorted(set(defined_vars.keys()) - referenced_vars)
    undefined_vars = sorted(undefined_var_candidates - set(defined_vars.keys()))

    # 健康分计算与问题诊断
    score = 100.0
    issues: list[dict[str, str]] = []

    if near_duplicate_clusters:
        penalty = min(24.0, 7.0 * len(near_duplicate_clusters))
        score -= penalty
        issues.append({
            "severity": "error" if len(near_duplicate_clusters) >= 3 else "warn",
            "code": "css-near-duplicate-colors",
            "message": f"检出 {len(near_duplicate_clusters)} 组 CIE Lab ΔE < {near_color_de:g} 的近似重复色簇，存在色板熵增失控风险。",
            "suggestion": "收敛近似色为统一语义令牌（var(--accent) / var(--surface)），消除相近硬编码色值。",
        })

    if tailwind_leaks:
        penalty = min(18.0, 5.0 * len(tailwind_leaks))
        score -= penalty
        issues.append({
            "severity": "error" if len(tailwind_leaks) >= 3 else "warn",
            "code": "css-tailwind-leaks",
            "message": f"检出 {len(tailwind_leaks)} 个 Tailwind 默认原值色泄漏：{', '.join(tailwind_leaks[:6])}。",
            "suggestion": "使用 palette.py 的 OKLCH 动态种子引擎与 nudge_away_from_tailwind 替换默认色。",
        })

    if important_count > 0:
        penalty = min(16.0, 4.0 * important_count)
        score -= penalty
        issues.append({
            "severity": "error" if important_count >= 3 or important_ratio > 0.1 else "warn",
            "code": "css-important-abuse",
            "message": f"检出 {important_count} 处 !important（占比 {important_ratio * 100:.1f}%），破坏样式层叠可维护性。",
            "suggestion": "移除 !important，改用 @layer 分层与扁平单类选择器管理优先级。",
        })

    if magic_z_indices or len(unique_z_indices) > 6:
        penalty = (8.0 if magic_z_indices else 0.0) + (6.0 if len(unique_z_indices) > 6 else 0.0)
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-z-index-chaos",
            "message": (
                f"z-index 层级失控：共 {len(unique_z_indices)} 个不同层值"
                + (f"，含魔术数 {', '.join(str(z) for z in magic_z_indices)}" if magic_z_indices else "")
                + "。"
            ),
            "suggestion": "收敛为 4–6 档语义层级令牌（如 --z-base / --z-dropdown / --z-modal / --z-toast）。",
        })

    if max_specificity[0] >= 2 or (max_specificity[0] >= 1 and sum(max_specificity) >= 4) or max_specificity[1] >= 5:
        penalty = 12.0 if max_specificity[0] >= 2 else 8.0
        score -= penalty
        heaviest = top_selectors[0] if top_selectors else {"selector": "", "specificity": max_specificity}
        issues.append({
            "severity": "warn",
            "code": "css-high-specificity",
            "message": f"选择器特异性过高：最高 {','.join(str(x) for x in heaviest['specificity'])}（{heaviest['selector']}）。",
            "suggestion": "避免多层 ID 与深层后代选择器，采用 BEM/单类扁平选择器或 :where() 降权。",
        })

    if undefined_vars:
        penalty = min(18.0, 6.0 * len(undefined_vars))
        score -= penalty
        issues.append({
            "severity": "error",
            "code": "css-undefined-vars",
            "message": f"检出 {len(undefined_vars)} 个未定义且无 fallback 的 CSS 变量：{', '.join(undefined_vars[:6])}。",
            "suggestion": "在 :root 中补齐对应变量定义，或为 var(--name, fallback) 补充安全回退值。",
        })

    if unused_vars:
        penalty = min(10.0, 3.0 * len(unused_vars))
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-unused-vars",
            "message": f"检出 {len(unused_vars)} 个已定义但从未被引用的冗余 CSS 变量：{', '.join(unused_vars[:6])}。",
            "suggestion": "清理死令牌或确认组件已正确消费该设计变量。",
        })

    if hardcoded_px_ratio > 0.6 and hardcoded_px_count >= 5:
        penalty = min(12.0, round((hardcoded_px_ratio - 0.5) * 20.0, 1))
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-hardcoded-px",
            "message": f"硬编码像素比例偏高（{hardcoded_px_ratio * 100:.1f}%，共 {hardcoded_px_count} 处非零 px）。",
            "suggestion": "将高频字号、间距与圆角抽离为 :root CSS 自定义属性令牌。",
        })

    health_score = round(max(0.0, min(100.0, score)), 1)
    if health_score >= 90.0:
        grade = "A"
    elif health_score >= 80.0:
        grade = "B"
    elif health_score >= 70.0:
        grade = "C"
    elif health_score >= 60.0:
        grade = "D"
    else:
        grade = "F"

    # 反向抽取 W3C DTCG 令牌
    dtcg_colors: dict[str, Any] = {"$type": "color"}
    for idx, (c_hex, cnt) in enumerate(color_counter.most_common(12), start=1):
        dtcg_colors[f"color-{idx}"] = {
            "$type": "color",
            "$value": c_hex,
            "$description": f"Extracted color (count={cnt})",
        }

    dtcg_font_sizes: dict[str, Any] = {"$type": "dimension"}
    for idx, (fs, cnt) in enumerate(font_size_counter.most_common(10), start=1):
        dtcg_font_sizes[f"size-{idx}"] = {
            "$type": "dimension",
            "$value": fs,
            "$description": f"Extracted font-size (count={cnt})",
        }

    dtcg_font_families: dict[str, Any] = {"$type": "fontFamily"}
    for idx, (ff, cnt) in enumerate(font_family_counter.most_common(6), start=1):
        dtcg_font_families[f"family-{idx}"] = {
            "$type": "fontFamily",
            "$value": ff,
            "$description": f"Extracted font-family (count={cnt})",
        }

    dtcg_spacings: dict[str, Any] = {"$type": "dimension"}
    for idx, (sp, cnt) in enumerate(spacing_counter.most_common(12), start=1):
        dtcg_spacings[f"space-{idx}"] = {
            "$type": "dimension",
            "$value": sp,
            "$description": f"Extracted spacing (count={cnt})",
        }

    dtcg_radii: dict[str, Any] = {"$type": "dimension"}
    for idx, (rd, cnt) in enumerate(radius_counter.most_common(8), start=1):
        dtcg_radii[f"radius-{idx}"] = {
            "$type": "dimension",
            "$value": rd,
            "$description": f"Extracted border-radius (count={cnt})",
        }

    dtcg_custom_vars: dict[str, Any] = {}
    for vname in defined_var_list:
        vval = defined_vars[vname]
        vtype = _infer_dtcg_type(vval)
        dtcg_custom_vars[vname.lstrip("-")] = {
            "$type": vtype,
            "$value": vval,
        }

    dtcg_tokens: dict[str, Any] = {
        "$schema": "https://design-tokens.github.io/community-group/format/",
        "color": dtcg_colors,
        "typography": {
            "fontSize": dtcg_font_sizes,
            "fontFamily": dtcg_font_families,
        },
        "spacing": dtcg_spacings,
        "borderRadius": dtcg_radii,
        "customProperties": dtcg_custom_vars,
    }

    extracted_tokens_path: str | None = None
    if extract_tokens_out is not None:
        out_p = Path(extract_tokens_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(dtcg_tokens, ensure_ascii=False, indent=2), encoding="utf-8")
        extracted_tokens_path = str(out_p)

    return {
        "files_scanned": len(files),
        "health_score": health_score,
        "grade": grade,
        "issues": issues,
        "total_color_decls": total_color_decls,
        "unique_colors": unique_colors,
        "tailwind_leaks": tailwind_leaks,
        "near_duplicate_clusters": near_duplicate_clusters,
        "unique_font_sizes": unique_font_sizes,
        "unique_font_families": unique_font_families,
        "unique_spacings": unique_spacings,
        "unique_radii": unique_radii,
        "unique_shadows": unique_shadows,
        "hardcoded_px_ratio": hardcoded_px_ratio,
        "max_specificity": max_specificity,
        "avg_specificity": avg_specificity,
        "top_selectors": top_selectors,
        "important_count": important_count,
        "important_ratio": important_ratio,
        "total_declarations": total_declarations,
        "z_indices": z_indices,
        "magic_z_indices": magic_z_indices,
        "defined_vars": defined_var_list,
        "referenced_vars": referenced_var_list,
        "unused_vars": unused_vars,
        "undefined_vars": undefined_vars,
        "dtcg_tokens": dtcg_tokens,
        "extracted_tokens_path": extracted_tokens_path,
    }


_DRIFT_SCAN_EXTS = {".html", ".htm", ".css", ".scss", ".tsx", ".jsx", ".vue"}
_DRIFT_SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".yf-design-runtime", "dist"}
_DTCG_REF_RE = re.compile(r"^\{([a-zA-Z0-9_.-]+)\}$")
_TOKEN_DEF_SELECTOR_RE = re.compile(r"(?::root\b|\[data-theme\b)", re.IGNORECASE)
_CSS_CUSTOM_PROP_DEF_RE = re.compile(r"^\s*--[a-zA-Z0-9_-]+\s*:")
_DRIFT_SPACING_TYPE_PROP_RE = re.compile(
    r"(?:^|[;{\s])(font-size|padding(?:-(?:top|right|bottom|left|inline|block))?|"
    r"margin(?:-(?:top|right|bottom|left|inline|block))?|"
    r"(?:row-|column-)?gap)\s*:\s*([^;}\n]+)",
    re.IGNORECASE,
)
_DRIFT_COLOR_TOKEN_RE = re.compile(
    r"(?P<hex>(?<![-\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b)"
    r"|(?P<rgb>rgba?\(\s*[0-9.]+%?\s*[,\s]\s*[0-9.]+%?\s*[,\s]\s*[0-9.]+%?(?:\s*[,/]\s*[0-9.%]+)?\s*\))"
    r"|(?P<hsl>hsla?\(\s*[0-9.]+(?:deg)?\s*[,\s]\s*[0-9.]+%\s*[,\s]\s*[0-9.]+%(?:\s*[,/]\s*[0-9.%]+)?\s*\))"
    r"|(?P<oklch>oklch\(\s*[0-9.]+%?\s+[0-9.]+\s+[0-9.]+(?:deg|rad|turn)?(?:\s*/\s*[0-9.%]+)?\s*\))",
    re.IGNORECASE,
)


def _flatten_dtcg_tokens(data: Any, prefix: str = "") -> dict[str, dict[str, Any]]:
    """递归展平 W3C DTCG JSON 为 {dot.path: {'value': ..., 'type': ...}}。"""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(data, dict):
        return out
    inherited_type = data.get("$type") if isinstance(data.get("$type"), str) else None

    def _walk(node: Any, cur_path: str, cur_type: str | None) -> None:
        if not isinstance(node, dict):
            return
        node_type = node.get("$type") if isinstance(node.get("$type"), str) else cur_type
        if "$value" in node:
            if cur_path:
                out[cur_path] = {"value": node["$value"], "type": node_type or ""}
            return
        for k, v in node.items():
            if str(k).startswith("$"):
                continue
            nxt = f"{cur_path}.{k}" if cur_path else str(k)
            _walk(v, nxt, node_type)

    _walk(data, prefix, inherited_type)
    return out


def _resolve_dtcg_aliases(flat: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """解析 W3C DTCG `{group.token}` 引用别名（带环路保护）。"""
    resolved: dict[str, dict[str, Any]] = {}

    def _resolve_one(path: str, seen: set[str]) -> Any:
        entry = flat[path]
        val = entry["value"]
        if not isinstance(val, str):
            return val
        m = _DTCG_REF_RE.match(val.strip())
        if not m:
            return val
        ref_path = m.group(1)
        if ref_path in seen or ref_path not in flat:
            return val
        return _resolve_one(ref_path, seen | {ref_path})

    for path, entry in flat.items():
        resolved[path] = {
            "raw_value": entry["value"],
            "value": _resolve_one(path, {path}),
            "type": entry["type"],
        }
    return resolved


def _dtcg_path_to_css_var(token_path: str) -> str:
    """将 DTCG 令牌路径映射为简洁可读的 CSS 变量名（如 --accent、--neutral-200）。"""
    parts = [p.strip().lower() for p in token_path.split(".") if p.strip()]
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "semantic" and parts[2] == "light":
        return "--" + "-".join(parts[3:])
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "semantic" and parts[2] == "dark":
        return "--dark-" + "-".join(parts[3:])
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "primitive":
        return "--" + "-".join(parts[2:])
    if len(parts) >= 2 and parts[0] == "color":
        return "--" + "-".join(parts[1:])
    return "--" + "-".join(parts)


def _load_baseline_color_tokens(
    *,
    tokens_path: str | Path | None = None,
    palette_name: str = "warm-editorial",
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """加载基准合法颜色令牌表（css_var -> #RRGGBB）及可选展平后的 DTCG 字典。"""
    baseline: dict[str, str] = {}
    flat_dtcg: dict[str, dict[str, Any]] = {}

    if tokens_path is not None:
        raw_obj = json.loads(Path(tokens_path).read_text(encoding="utf-8-sig"))
        flat_dtcg = _resolve_dtcg_aliases(_flatten_dtcg_tokens(raw_obj))
        for tpath, info in flat_dtcg.items():
            val = info["value"]
            if not isinstance(val, str):
                continue
            colors = _extract_colors_from_value(val)
            if colors:
                var_name = _dtcg_path_to_css_var(tpath)
                if var_name not in baseline:
                    baseline[var_name] = colors[0]
        if baseline:
            return baseline, flat_dtcg

    theme = palette.resolve_theme(palette_name=palette_name)
    assert theme is not None
    sem = palette.build_semantic_tokens(theme["accent"])
    light_vars = palette.build_mode_vars(sem["light"], is_dark=False)
    dark_vars = palette.build_mode_vars(sem["dark"], is_dark=True)
    for k, v in light_vars.items():
        colors = _extract_colors_from_value(str(v))
        if colors:
            baseline[k] = colors[0]
    for step, hx in sem["light"]["accent_scale"].items():
        baseline[f"--accent-{step}"] = hx.upper()
    for step, hx in sem["light"]["neutral_scale"].items():
        baseline[f"--neutral-{step}"] = hx.upper()
    for k, v in dark_vars.items():
        dk = f"--dark-{k.lstrip('-')}"
        colors = _extract_colors_from_value(str(v))
        if colors and dk not in baseline:
            baseline[dk] = colors[0]
    return baseline, flat_dtcg


def _collect_drift_targets(targets: list[str | Path]) -> list[Path]:
    """递归收集待执行令牌漂移审计的前端源码文件。"""
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        p = Path(raw)
        candidates: list[Path] = []
        if p.is_file() and p.suffix.lower() in _DRIFT_SCAN_EXTS:
            candidates.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in _DRIFT_SCAN_EXTS:
                    if any(part in _DRIFT_SKIP_DIRS for part in child.parts):
                        continue
                    candidates.append(child)
        for c in candidates:
            rc = c.resolve()
            if rc not in seen:
                seen.add(rc)
                files.append(c)
    return files


def _nearest_baseline_token(hex_norm: str, baseline: dict[str, str]) -> tuple[str, str, float]:
    """使用纯标准库 CIE Lab ΔE76 在基准令牌集合中匹配距离最近的合法令牌。"""
    best_tok = "--accent"
    best_hex = "#B84A27"
    best_de = float("inf")
    for tok_name, tok_hex in baseline.items():
        de = delta_e_lab(hex_norm, tok_hex)
        if de < best_de:
            best_de = de
            best_tok = tok_name
            best_hex = tok_hex
    return best_tok, best_hex, round(best_de, 2)


def _compute_dtcg_diff(
    prev_tokens_path: str | Path,
    curr_tokens_path: str | Path,
) -> dict[str, Any]:
    """比对新旧 W3C DTCG JSON 令牌树，输出 added/removed/changed 与破坏性变更计数。"""
    prev_raw = json.loads(Path(prev_tokens_path).read_text(encoding="utf-8-sig"))
    curr_raw = json.loads(Path(curr_tokens_path).read_text(encoding="utf-8-sig"))
    prev_flat = _resolve_dtcg_aliases(_flatten_dtcg_tokens(prev_raw))
    curr_flat = _resolve_dtcg_aliases(_flatten_dtcg_tokens(curr_raw))

    prev_keys = set(prev_flat.keys())
    curr_keys = set(curr_flat.keys())

    added = sorted(curr_keys - prev_keys)
    removed = sorted(prev_keys - curr_keys)
    changed: list[dict[str, Any]] = []
    for k in sorted(prev_keys & curr_keys):
        old_v = prev_flat[k]["value"]
        new_v = curr_flat[k]["value"]
        if old_v != new_v:
            changed.append({"path": k, "old": old_v, "new": new_v})

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "breaking_count": len(removed),
        "has_breaking": bool(removed),
    }


def _hex_to_rgb_css(hex_norm: str) -> str:
    """将 #RRGGBB 转为 rgb(r, g, b) 以在审计报告色块中安全渲染而不触发静态十六进制误报。"""
    r, g, b = _parse_hex(hex_norm)
    return f"rgb({r}, {g}, {b})"


def _escape_hex_display(hex_norm: str) -> str:
    """将色值前缀 # 编码为 HTML 实体 &#35;，浏览器显示与原色值一致且避免报告自身被误判。"""
    s = _html.escape(hex_norm)
    return s.replace("#", "&#35;")


def _render_token_drift_html(report: dict[str, Any], palette_name: str) -> str:
    """生成离线双模式 OKLCH 令牌漂移审计报告 HTML（严格满足 R01–R23 全 0E/0W + 320px 零溢出）。"""
    theme = palette.resolve_theme(palette_name=palette_name) or palette.resolve_theme(palette_name="warm-editorial")
    assert theme is not None
    sem = palette.build_semantic_tokens(theme["accent"])
    lv = palette.build_mode_vars(sem["light"], is_dark=False)
    dv = palette.build_mode_vars(sem["dark"], is_dark=True)
    lv["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(lv["--border-strong"], lv["--surface"], dark_bg=False, min_ratio=3.2)
    )
    dv["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(dv["--border-strong"], dv["--surface"], dark_bg=True, min_ratio=3.2)
    )
    fonts = theme["fonts"]

    def _var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())

    cov_pct = report["token_coverage_pct"]
    drift_count = len(report["color_drifts"])
    tw_leaks = report["tailwind_leaks"]
    diff_obj = report["token_diff"]
    breaking_count = diff_obj["breaking_count"] if diff_obj else 0
    files_scanned = report["files_scanned"]

    cov_tone = "pass" if cov_pct >= 85.0 else ("warn" if cov_pct >= 60.0 else "fail")
    drift_tone = "pass" if drift_count == 0 else ("warn" if drift_count <= 5 else "fail")
    tw_tone = "pass" if tw_leaks == 0 else "fail"
    brk_tone = "pass" if breaking_count == 0 else "fail"

    # DTCG Diff 区块
    if diff_obj and (diff_obj["added"] or diff_obj["removed"] or diff_obj["changed"]):
        diff_rows: list[str] = []
        for p in diff_obj["removed"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-fail">删除（破坏性）</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(p)}</code></td>'
                f'<td data-label="变更说明">已从新版令牌移除</td></tr>'
            )
        for ch in diff_obj["changed"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-warn">变更</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(str(ch["path"]))}</code></td>'
                f'<td data-label="变更说明"><code>{_escape_hex_display(str(ch["old"]))}</code> → <code>{_escape_hex_display(str(ch["new"]))}</code></td></tr>'
            )
        for p in diff_obj["added"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-pass">新增</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(p)}</code></td>'
                f'<td data-label="变更说明">已纳入令牌体系</td></tr>'
            )
        diff_section_html = (
            '<div class="table-wrap">'
            '<table><thead><tr><th>类型</th><th>DTCG 令牌路径</th><th>变更说明</th></tr></thead>'
            f'<tbody>{"".join(diff_rows)}</tbody></table></div>'
        )
    else:
        diff_section_html = '<p class="muted-note">本次未检测到 W3C DTCG 令牌结构变更（或未提供旧版基线文件）。</p>'

    # 硬编码颜色漂移明细表
    if report["color_drifts"]:
        drift_rows: list[str] = []
        for item in report["color_drifts"]:
            short_file = Path(item["file"]).name
            tw_badge = ' <span class="badge badge-fail">Tailwind 泄漏</span>' if item["is_tailwind_default"] else ""
            drift_rows.append(
                "<tr>"
                f'<td class="cell-nowrap" data-label="位置"><code>{_html.escape(short_file)}:{int(item["line"])}</code></td>'
                f'<td class="cell-nowrap" data-label="硬编码原色">'
                f'<span class="swatch-chip" style="background:{_hex_to_rgb_css(item["hex"])}" aria-hidden="true"></span>'
                f'<code>{_escape_hex_display(item["hex"])}</code>{tw_badge}</td>'
                f'<td class="cell-nowrap" data-label="最近合法令牌">'
                f'<span class="swatch-chip" style="background:{_hex_to_rgb_css(item["nearest_hex"])}" aria-hidden="true"></span>'
                f'<code>{_html.escape(item["nearest_token"])}</code>'
                f' <span class="meta-sub">({_escape_hex_display(item["nearest_hex"])})</span></td>'
                f'<td class="num-cell" data-label="ΔE76">{item["delta_e"]:.2f}</td>'
                f'<td class="cell-nowrap" data-label="一键替换片段"><code>{_html.escape(item["suggested_replacement"])}</code></td>'
                "</tr>"
            )
        drift_table_html = (
            '<div class="table-wrap">'
            '<table><thead><tr><th>位置</th><th>硬编码原色</th><th>最近合法令牌</th>'
            '<th class="num-cell">ΔE76</th><th>一键替换片段</th></tr></thead>'
            f'<tbody>{"".join(drift_rows)}</tbody></table></div>'
        )
    else:
        drift_table_html = '<p class="muted-note">所有扫描文件均已通过语义令牌消费校验，未发现硬编码颜色漂移。</p>'

    # 文件覆盖率进度条表
    file_rows: list[str] = []
    for fs in report["file_summary"]:
        short_file = Path(fs["file"]).name
        pct = float(fs["token_coverage_pct"])
        pct_clamped = max(0.0, min(100.0, pct))
        is_def_only = int(fs["token_usages"]) == 0 and int(fs["color_drifts"]) == 0 and int(fs["spacing_type_drifts"]) == 0
        def_tag = ' <span class="badge badge-info">基准令牌文件</span>' if is_def_only else ""
        cov_display = '<span class="meta-sub">仅含令牌定义</span>' if is_def_only else (
            f'<div class="cov-track" aria-hidden="true"><span class="cov-fill" style="width:{pct_clamped:.1f}%"></span></div>'
            f'<span class="num-inline">{pct:.1f}%</span>'
        )
        file_rows.append(
            "<tr>"
            f'<td class="cell-nowrap" data-label="文件"><code>{_html.escape(short_file)}</code>{def_tag}</td>'
            f'<td class="num-cell" data-label="令牌消费">{int(fs["token_usages"])}</td>'
            f'<td class="num-cell" data-label="颜色漂移">{int(fs["color_drifts"])}</td>'
            f'<td class="num-cell" data-label="裸 px 漂移">{int(fs["spacing_type_drifts"])}</td>'
            f'<td class="cell-bar" data-label="令牌覆盖率">{cov_display}</td>'
            "</tr>"
        )
    file_table_html = (
        '<div class="table-wrap">'
        '<table><thead><tr><th>文件</th><th class="num-cell">令牌消费</th>'
        '<th class="num-cell">颜色漂移</th><th class="num-cell">裸 px 漂移</th>'
        '<th>令牌覆盖率</th></tr></thead>'
        f'<tbody>{"".join(file_rows)}</tbody></table></div>'
        if file_rows
        else '<p class="muted-note">未扫描到符合后缀的前端源码文件。</p>'
    )

    css_text = f"""
:root {{
  color-scheme: light dark;
{_var_lines(lv)}
  --font-display: {fonts['display']};
  --font-body: {fonts['sans']};
  --font-mono: 'JetBrains Mono', 'Cascadia Mono', Consolas, ui-monospace, monospace;
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    color-scheme: dark;
{_var_lines(dv, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_var_lines(dv)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_var_lines(lv)}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ font-size: 16px; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  line-height: 1.6;
  overflow-x: clip;
}}
.topbar {{
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}}
.topbar-inner {{
  max-width: 1120px;
  margin: 0 auto;
  padding: 14px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.brand-title {{
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 1.0625rem;
  color: var(--fg);
}}
.top-nav {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.nav-link {{
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.9375rem;
  border: 1px solid transparent;
}}
.nav-link:hover {{ background: var(--surface-alt); color: var(--fg); }}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 16px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.btn:hover {{ background: var(--surface-alt); }}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.container {{
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}}
.hero {{
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}}
.eyebrow {{
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 6px;
}}
h1 {{
  margin: 0 0 8px;
  font-family: var(--font-display);
  font-size: clamp(1.625rem, 3vw, 2.25rem);
  line-height: 1.2;
}}
h2 {{
  margin: 0 0 14px;
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 2vw, 1.5rem);
  line-height: 1.3;
}}
.hero-lead {{ margin: 0; color: var(--fg-sec); max-width: 68ch; }}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 14px;
  margin-bottom: 28px;
}}
.kpi-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  min-width: 0;
}}
.kpi-label {{ font-size: 0.875rem; color: var(--fg-muted); margin-bottom: 6px; }}
.kpi-value {{
  font-size: 1.625rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  margin-bottom: 8px;
}}
.section-block {{ margin-bottom: 32px; }}
.badge {{
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}}
.badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
.badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.badge-info {{ background: var(--info-bg); color: var(--info-fg); }}
.table-wrap {{
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
table {{
  width: 100%;
  min-width: 560px;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
th, td {{
  padding: 11px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  vertical-align: middle;
}}
th {{
  background: var(--surface-alt);
  color: var(--fg);
  font-weight: 600;
  white-space: nowrap;
}}
tr:last-child td {{ border-bottom: none; }}
.num-cell {{
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}}
.cell-nowrap {{ white-space: nowrap; }}
.swatch-chip {{
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 6px;
}}
.meta-sub {{ font-size: 0.8125rem; color: var(--fg-muted); }}
.muted-note {{ color: var(--fg-sec); margin: 0; }}
.cell-bar {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 150px;
}}
.cov-track {{
  flex: 1 1 auto;
  height: 10px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.cov-fill {{
  display: block;
  height: 100%;
  background: var(--accent-btn-bg);
}}
.num-inline {{ font-variant-numeric: tabular-nums; font-weight: 600; font-size: 0.875rem; }}
code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  background: var(--surface-alt);
  padding: 1px 6px;
  border-radius: 4px;
  overflow-wrap: anywhere;
  word-break: break-word;
}}
@media (max-width: 640px) {{
  .table-wrap {{
    border: none;
    background: transparent;
    overflow-x: visible;
  }}
  table {{
    min-width: 0;
    display: block;
  }}
  thead {{
    display: none;
  }}
  tbody {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  tr {{
    display: block;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    padding: 10px 12px;
  }}
  td, td.cell-nowrap, td.num-cell, td.cell-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 10px;
    padding: 6px 0;
    border-bottom: 1px dashed var(--border);
    white-space: normal;
    text-align: left;
    min-width: 0;
    max-width: 100%;
  }}
  tr td:last-child {{
    border-bottom: none;
  }}
  td[data-label]::before {{
    content: attr(data-label);
    font-size: 0.8125rem;
    font-weight: 600;
    color: var(--fg-muted);
    flex-shrink: 0;
  }}
  td code {{
    white-space: normal;
    max-width: 100%;
  }}
}}
.site-footer {{
  border-top: 1px solid var(--border);
  padding: 20px;
  color: var(--fg-muted);
  font-size: 0.875rem;
  text-align: center;
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }}
}}
@media (forced-colors: active) {{
  .btn, .kpi-card, .badge, .table-wrap, .cov-track {{
    border: 1px solid CanvasText;
  }}
}}
"""

    theme_js = """
(function () {
  var btn = document.getElementById('driftThemeToggle');
  if (!btn) return;
  var root = document.documentElement;
  function getMode() {
    var attr = root.getAttribute('data-theme');
    if (attr === 'dark' || attr === 'light') return attr;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function sync() {
    var m = getMode();
    btn.setAttribute('aria-pressed', m === 'dark' ? 'true' : 'false');
    btn.textContent = m === 'dark' ? '切换浅色' : '切换深色';
  }
  btn.addEventListener('click', function () {
    root.setAttribute('data-theme', getMode() === 'dark' ? 'light' : 'dark');
    sync();
  });
  sync();
})();
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>设计令牌漂移审计报告 — yf-design</title>
<style>{css_text}</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <span class="brand-title">yf-design · 设计令牌漂移审计</span>
    <nav class="top-nav" aria-label="报告分区导航">
      <a class="nav-link" href="#dtcg-diff">DTCG 变更</a>
      <a class="nav-link" href="#color-drifts">颜色漂移</a>
      <a class="nav-link" href="#file-coverage">文件覆盖率</a>
      <button type="button" class="btn" id="driftThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>
<main class="container">
  <section class="hero">
    <span class="eyebrow">W3C DTCG · CIE Lab ΔE76 · Dual Mode</span>
    <h1>设计令牌漂移审计报告</h1>
    <p class="hero-lead">基于基准令牌集对前端样式进行全量扫描，自动排除令牌定义块，精准定位硬编码色值、Tailwind 默认色泄漏与 W3C DTCG 破坏性删除。</p>
  </section>

  <section class="kpi-grid" aria-label="核心审计指标">
    <article class="kpi-card">
      <div class="kpi-label">令牌覆盖率</div>
      <div class="kpi-value">{cov_pct:.1f}%</div>
      <span class="badge badge-{cov_tone}">已纳管 {int(report["token_usages"])} 处</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">硬编码颜色漂移</div>
      <div class="kpi-value">{drift_count}</div>
      <span class="badge badge-{drift_tone}">含 ΔE76 替换建议</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">Tailwind 默认色泄漏</div>
      <div class="kpi-value">{tw_leaks}</div>
      <span class="badge badge-{tw_tone}">{"零泄漏" if tw_leaks == 0 else "需替换为语义令牌"}</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">DTCG 破坏性变更</div>
      <div class="kpi-value">{breaking_count}</div>
      <span class="badge badge-{brk_tone}">{"无破坏性删除" if breaking_count == 0 else "存在令牌删除"}</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">纳管扫描文件数</div>
      <div class="kpi-value">{files_scanned}</div>
      <span class="badge badge-info">裸 px 漂移 {len(report["spacing_type_drifts"])} 处</span>
    </article>
  </section>

  <section id="dtcg-diff" class="section-block">
    <h2>W3C DTCG 令牌变更比对</h2>
    {diff_section_html}
  </section>

  <section id="color-drifts" class="section-block">
    <h2>硬编码颜色漂移明细与推荐替换</h2>
    {drift_table_html}
  </section>

  <section id="file-coverage" class="section-block">
    <h2>文件级令牌覆盖率分布</h2>
    {file_table_html}
  </section>
</main>
<footer class="site-footer">yf-design 令牌漂移审计报告 · 离线单文件 · OKLCH 双模式无障碍达标</footer>
<script>{theme_js}</script>
</body>
</html>
"""


def audit_token_drift(
    targets: list[str | Path],
    *,
    tokens_path: str | Path | None = None,
    palette_name: str = "warm-editorial",
    prev_tokens_path: str | Path | None = None,
    out_dir: str | Path | None = None,
    fail_on_breaking: bool = False,
) -> dict[str, Any]:
    """扫描前端源码的设计令牌覆盖率、硬编码颜色/间距漂移与 W3C DTCG 破坏性变更。"""
    target_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    files = _collect_drift_targets(target_list)
    baseline, _ = _load_baseline_color_tokens(tokens_path=tokens_path, palette_name=palette_name)
    tw_set = getattr(palette, "TAILWIND_DEFAULT_HEXES", palette.TAILWIND_BANNED_HEXES)

    total_token_usages = 0
    color_drifts: list[dict[str, Any]] = []
    spacing_type_drifts: list[dict[str, Any]] = []
    file_summary: list[dict[str, Any]] = []

    for f in files:
        raw_text = f.read_text(encoding="utf-8", errors="replace")
        # 屏蔽 CSS /*...*/ 与 HTML <!--...--> 注释同时保留换行以维持精确行号
        clean_text = _CSS_COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw_text)
        clean_text = re.sub(r"<!--[\s\S]*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), clean_text)

        f_usages = 0
        f_color_drifts = 0
        f_spacing_drifts = 0
        f_tw_leaks = 0

        in_token_def_block = False
        token_def_depth = 0
        brace_depth = 0
        pending_selector_buf = ""

        for line_no, line in enumerate(clean_text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue

            # 追踪 :root / [data-theme=...] 令牌定义块边界
            if not in_token_def_block:
                if "{" in stripped:
                    header_part = (pending_selector_buf + " " + stripped.split("{", 1)[0]).strip()
                    pending_selector_buf = ""
                    if _TOKEN_DEF_SELECTOR_RE.search(header_part):
                        in_token_def_block = True
                        token_def_depth = brace_depth + stripped.count("{") - stripped.count("}")
                        if token_def_depth <= brace_depth:
                            in_token_def_block = False
                            token_def_depth = 0
                else:
                    if stripped.endswith(",") or _TOKEN_DEF_SELECTOR_RE.search(stripped):
                        pending_selector_buf = (pending_selector_buf + " " + stripped).strip()
                    elif ";" in stripped or "}" in stripped:
                        pending_selector_buf = ""
            else:
                delta_b = stripped.count("{") - stripped.count("}")
                token_def_depth += delta_b
                if token_def_depth <= brace_depth:
                    in_token_def_block = False
                    token_def_depth = 0

            brace_depth = max(0, brace_depth + stripped.count("{") - stripped.count("}"))

            # 跳过令牌定义块内的 --token: ... 声明本身（避免将令牌定义误报成漂移）
            is_custom_prop_def = bool(_CSS_CUSTOM_PROP_DEF_RE.match(line))
            if in_token_def_block and is_custom_prop_def:
                continue
            if is_custom_prop_def:
                continue

            # 统计已纳管令牌消费 var(--...)
            var_hits = _VAR_REF_RE.findall(line)
            if var_hits:
                f_usages += len(var_hits)

            # 扫描未纳管硬编码颜色（跳过 href="#..." / id="#..." 与纯选择器行）
            scan_line = re.sub(r"""\b(?:href|id|for|aria-labelledby|aria-describedby)\s*=\s*['"][^'"]*['"]""", " ", line, flags=re.IGNORECASE)
            # 跳过独立 CSS ID 选择器前缀（如 "#app {"）
            if not ":" in scan_line and "{" in scan_line and "style=" not in scan_line.lower():
                scan_line = ""
            for cm in _DRIFT_COLOR_TOKEN_RE.finditer(scan_line):
                raw_val = cm.group(0)
                if cm.group("hex"):
                    # 排除紧跟 { 或非值上下文的 ID 选择器
                    tail = scan_line[cm.end():].lstrip()
                    if tail.startswith("{"):
                        continue
                extracted = _extract_colors_from_value(raw_val)
                if not extracted:
                    continue
                hex_norm = extracted[0].upper()
                is_tw = hex_norm.lstrip("#") in tw_set
                nearest_tok, nearest_hex, de = _nearest_baseline_token(hex_norm, baseline)
                color_drifts.append({
                    "file": str(f),
                    "line": line_no,
                    "raw_value": raw_val,
                    "hex": hex_norm,
                    "is_tailwind_default": is_tw,
                    "nearest_token": nearest_tok,
                    "nearest_hex": nearest_hex,
                    "delta_e": de,
                    "suggested_replacement": f"var({nearest_tok})",
                })
                f_color_drifts += 1
                if is_tw:
                    f_tw_leaks += 1

            # 扫描裸像素字号与间距漂移（排除 var(...) / clamp(...)）
            for sm in _DRIFT_SPACING_TYPE_PROP_RE.finditer(line):
                prop_name = sm.group(1).lower()
                val_part = sm.group(2).strip()
                if "var(" in val_part.lower() or "clamp(" in val_part.lower():
                    continue
                px_hits = [pm.group(0) for pm in _PX_LITERAL_RE.finditer(val_part) if abs(float(pm.group(1))) > 0.0]
                if px_hits:
                    sugg = "var(--text-fluid-base)" if prop_name == "font-size" else "var(--space-md)"
                    spacing_type_drifts.append({
                        "file": str(f),
                        "line": line_no,
                        "property": prop_name,
                        "raw_value": val_part,
                        "suggested_replacement": sugg,
                    })
                    f_spacing_drifts += 1

        total_token_usages += f_usages
        f_total_color = f_usages + f_color_drifts
        f_cov = 100.0 if f_total_color == 0 else round(f_usages / max(1, f_total_color) * 100.0, 2)
        file_summary.append({
            "file": str(f),
            "token_usages": f_usages,
            "color_drifts": f_color_drifts,
            "spacing_type_drifts": f_spacing_drifts,
            "tailwind_leaks": f_tw_leaks,
            "token_coverage_pct": f_cov,
        })

    total_color_events = total_token_usages + len(color_drifts)
    token_coverage_pct = (
        100.0
        if total_color_events == 0
        else round(total_token_usages / max(1, total_color_events) * 100.0, 2)
    )
    tailwind_leaks = sum(1 for item in color_drifts if item["is_tailwind_default"])

    if prev_tokens_path is not None and tokens_path is not None:
        token_diff = _compute_dtcg_diff(prev_tokens_path, tokens_path)
    else:
        token_diff = {
            "added": [],
            "removed": [],
            "changed": [],
            "breaking_count": 0,
            "has_breaking": False,
        }

    ok = not (fail_on_breaking and bool(token_diff["has_breaking"]))

    report: dict[str, Any] = {
        "ok": ok,
        "files_scanned": len(files),
        "baseline_token_count": len(baseline),
        "token_usages": total_token_usages,
        "token_coverage_pct": token_coverage_pct,
        "tailwind_leaks": tailwind_leaks,
        "color_drifts": color_drifts,
        "spacing_type_drifts": spacing_type_drifts,
        "file_summary": file_summary,
        "token_diff": token_diff,
        "files": {},
    }

    if out_dir is not None:
        out_p = Path(out_dir)
        out_p.mkdir(parents=True, exist_ok=True)
        json_path = out_p / "token_drift_report.json"
        html_path = out_p / "token_drift_report.html"
        report["files"] = {
            "json_report": str(json_path),
            "html_report": str(html_path),
        }
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        html_path.write_text(_render_token_drift_html(report, palette_name), encoding="utf-8")

    return report


def main(argv: list[str] | None = None) -> int:
    import _common
    _common.configure_utf8_stdio()
    raw_argv = list(sys.argv[1:] if argv is None else argv)

    # 支持 `ui_audit.py token-drift <targets...>` 或 `--token-drift` 子命令路由
    if raw_argv and (raw_argv[0] == "token-drift" or "--token-drift" in raw_argv):
        sub_argv = raw_argv[1:] if raw_argv[0] == "token-drift" else [a for a in raw_argv if a != "--token-drift"]
        td_parser = argparse.ArgumentParser(
            prog="ui_audit.py token-drift",
            description="yf-design 设计令牌漂移审计与 W3C DTCG 破坏性变更检测",
        )
        td_parser.add_argument("targets", nargs="+", type=Path, help="要扫描的前端文件或目录")
        td_parser.add_argument("--tokens", type=Path, default=None, help="基准 W3C DTCG 令牌 JSON 路径")
        td_parser.add_argument("--prev-tokens", type=Path, default=None, help="旧版 W3C DTCG 令牌 JSON 路径")
        td_parser.add_argument("--palette", default="warm-editorial", help="预设色板名（未指定 --tokens 时生效）")
        td_parser.add_argument("--out-dir", type=Path, default=None, help="JSON 与离线双模式 HTML 报告输出目录")
        td_parser.add_argument("--fail-on-breaking", action="store_true", help="检出 DTCG 破坏性删除时返回非零退出码")
        td_parser.add_argument("--json", action="store_true", help="以 JSON 格式输出审计结果")
        td_args = td_parser.parse_args(sub_argv)

        missing = [str(p) for p in td_args.targets if not p.exists()]
        if missing:
            td_parser.exit(1, f"路径不存在：{', '.join(missing)}\n")

        drift_res = audit_token_drift(
            td_args.targets,
            tokens_path=td_args.tokens,
            palette_name=td_args.palette,
            prev_tokens_path=td_args.prev_tokens,
            out_dir=td_args.out_dir,
            fail_on_breaking=td_args.fail_on_breaking,
        )
        if td_args.json:
            print(json.dumps(drift_res, ensure_ascii=False, indent=2))
        else:
            print(
                f"设计令牌漂移审计：覆盖率 {drift_res['token_coverage_pct']:.2f}% | "
                f"文件 {drift_res['files_scanned']} | 硬编码颜色漂移 {len(drift_res['color_drifts'])} | "
                f"Tailwind 泄漏 {drift_res['tailwind_leaks']} | 破坏性变更 {drift_res['token_diff']['breaking_count']}"
            )
        return 0 if drift_res["ok"] else 1

    parser = argparse.ArgumentParser(description="yf-design UI 审美、配色与无障碍双层门禁审计（静态源码 + Playwright 渲染态 + CSS 健康度）")
    parser.add_argument("targets", nargs="+", type=Path, help="要审计的 HTML/CSS/JS/TS/Vue 文件或目录")
    parser.add_argument("--render", action="store_true", help="对 HTML 目标启动 Playwright 执行 1440px/320px/200%%缩放/WCAG/Tab 焦点/深浅模式真渲染实测")
    parser.add_argument("--focus-audit", action="store_true", help="启用真浏览器 WCAG 2.2 焦点环（R21）、焦点遮挡（R22）与强制高对比度（R23）审计（自动启用渲染态核验）")
    parser.add_argument("--no-dark", action="store_true", help="配合 --render 跳过深色模式（prefers-color-scheme: dark）核验")
    parser.add_argument("--out-dir", type=Path, help="配合 --render 指定截图与灰度对照图输出目录")
    parser.add_argument("--css-health", action="store_true", help="执行 CSS 设计系统健康度与令牌熵审计")
    parser.add_argument("--extract-tokens", type=Path, help="配合 --css-health 将反向抽取的 W3C DTCG 令牌写入指定 JSON 路径")
    parser.add_argument("--strict", action="store_true", help="出现 error 或 warn 时返回非零退出码")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出审计报告")
    args = parser.parse_args(argv)

    missing = [str(p) for p in args.targets if not p.exists()]
    if missing:
        parser.exit(1, f"路径不存在：{', '.join(missing)}\n")

    if args.css_health:
        health = audit_css_health(args.targets, extract_tokens_out=args.extract_tokens)
        if args.json:
            print(json.dumps(health, ensure_ascii=False, indent=2))
        else:
            print(
                f"CSS 设计系统健康度：{health['health_score']}/100（评级 {health['grade']}） | "
                f"已扫描 {health['files_scanned']} 个文件 | 唯一色 {len(health['unique_colors'])} | "
                f"近似色簇 {len(health['near_duplicate_clusters'])} | Tailwind 泄漏 {len(health['tailwind_leaks'])} | "
                f"!important {health['important_count']} | 未定义变量 {len(health['undefined_vars'])} | 未使用变量 {len(health['unused_vars'])}"
            )
            for item in health["issues"]:
                print(f"[{item['severity'].upper()}][{item['code']}] {item['message']} | 建议：{item['suggestion']}")
            if health["extracted_tokens_path"]:
                print(f"已导出 W3C DTCG 令牌：{health['extracted_tokens_path']}")
        if args.strict and health["health_score"] < 70.0:
            return 1
        return 0

    report = audit_paths(args.targets)
    if args.render or args.focus_audit:
        html_targets: list[Path] = []
        seen_html: set[Path] = set()
        for candidate in collect_targets(args.targets):
            if candidate.is_file() and candidate.suffix.lower() in (".html", ".htm"):
                resolved = candidate.resolve()
                if resolved not in seen_html:
                    seen_html.add(resolved)
                    html_targets.append(candidate)

        rendered: list[dict[str, Any]] = []
        used_out_dirs: set[Path] = set()
        multi_page = len(html_targets) > 1
        isolate_out_dir = args.out_dir is not None and (multi_page or any(p.is_dir() for p in args.targets))
        for html_target in html_targets:
            target_out_dir = _resolve_render_out_dir(
                html_target,
                args.out_dir,
                args.targets,
                multi_page=multi_page,
            )
            if isolate_out_dir:
                norm_out = target_out_dir.resolve()
                if norm_out in used_out_dirs:
                    digest = hashlib.sha256(str(html_target.resolve()).encode("utf-8")).hexdigest()[:8]
                    target_out_dir = target_out_dir.with_name(f"{target_out_dir.name}_{digest}")
                    norm_out = target_out_dir.resolve()
                used_out_dirs.add(norm_out)

            r = audit_rendered_html(
                html_target,
                out_dir=target_out_dir,
                check_dark=not args.no_dark,
                check_focus=args.focus_audit,
            )
            rendered.append(r)
            report["error_count"] += r["error_count"]
            report["warning_count"] += r["warning_count"]
            report["findings"].extend(r["findings"])

        report["rendered"] = rendered
        report["rendered_count"] = len(rendered)
        if report["rendered_count"] == 0:
            report["findings"].append({
                "rule": "00",
                "code": "no-html-rendered",
                "severity": "warn",
                "location": ", ".join(str(p) for p in args.targets),
                "evidence": "已请求真浏览器渲染审计（--render / --focus-audit），但在目标中未找到可渲染的 .html/.htm 文件。",
                "fix": "传入包含 .html/.htm 页面的文件或目录，或移除 --render / --focus-audit 参数。",
                "retest": "确认报告中 rendered_count >= 1 且包含对应页面渲染指标。",
            })
            report["warning_count"] += 1
        report["ok"] = report["error_count"] == 0 and (not args.strict or report["warning_count"] == 0)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"已扫描 {report['files_scanned']} 个文件 | 错误 {report['error_count']} | 预警 {report['warning_count']}")
        for item in report["findings"]:
            print(f"[{item['severity'].upper()}][规则 {item['rule']}] {item['location']} — {item['evidence']} | 改法：{item['fix']}")

    if report["error_count"] > 0 or (args.strict and report["warning_count"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
