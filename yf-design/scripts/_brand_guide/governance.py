"""brand_guide 多媒介品牌合规巡检与徽标 6 维极限压测模块（严禁导入 poster/thesis_audit）。"""
from __future__ import annotations

from datetime import datetime
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re
import shutil
import sys
from typing import Any
import zipfile

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, import_pymupdf, open_browser
from _diagnostics import normalize_finding, write_sarif_log
import brand_kit
from palette import (
    ALL_PALETTES,
    CVD_MODES,
    TAILWIND_BANNED_HEXES,
    _CVD_DEUTAN_MAT,
    _CVD_PROTAN_MAT,
    _CVD_TRITAN_NORMAL,
    _CVD_TRITAN_PLANE1,
    _CVD_TRITAN_PLANE2,
    _parse_hex,
    apca_contrast,
    audit_palette_cvd,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    check_apca_contrast,
    check_wcag_contrast,
    contrast_ratio,
    delta_e_lab,
    detect_tailwind_hexes,
    ensure_contrast,
    ensure_contrast_all,
    format_hex,
    generate_tonal_scale,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
    simulate_cvd,
)
import qr_svg
from ._core import (
    _FONT_STACK_MONO,
    _FONT_STACK_SANS,
    _FONT_STACK_SERIF,
    _css_var_lines,
    _norm_hex,
    _strip_xml_decl,
)

_COMPLIANCE_SKIP_DIRS: frozenset[str] = frozenset({
    "node_modules",
    ".git",
    "__pycache__",
    ".venv",
    ".yf-design-runtime",
    "_tmp",
    "audits",
    "_visual_diffs",
})
_COMPLIANCE_SKIP_FILES: frozenset[str] = frozenset({
    "delivery_signoff.html",
    "brand_compliance_report.html",
})
_COMPLIANCE_BANNED_FONTS: tuple[str, ...] = ("comic sans ms", "comic sans", "papyrus")
_COMPLIANCE_GENERIC_FONTS: frozenset[str] = frozenset({
    "sans-serif",
    "serif",
    "monospace",
    "system-ui",
    "ui-sans-serif",
    "ui-serif",
    "ui-monospace",
    "cursive",
    "fantasy",
    "emoji",
    "math",
    "fangsong",
    "inherit",
    "initial",
    "unset",
})
_HEX_TOKEN_RE = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_ROOT_BLOCK_RE = re.compile(r":root[^{]*\{[^}]*\}", re.IGNORECASE | re.DOTALL)
_SVG_SCRIPT_RE = re.compile(r"<\s*script\b|javascript\s*:", re.IGNORECASE)
_SVG_EVENT_ATTR_RE = re.compile(
    r"\bon(?:load|click|error|mouseover|mouseout|mousedown|mouseup|mouseenter|mouseleave|"
    r"focus|blur|keydown|keyup|keypress|submit|change|input|animationstart|transitionend)\s*=",
    re.IGNORECASE,
)
_PLACEHOLDER_RE = re.compile(
    r"(?<![A-Za-z0-9_])(?:TODO|FIXME|DEMO)(?![A-Za-z0-9_])|lorem\s+ipsum|example\.org",
    re.IGNORECASE,
)
_FONT_FAMILY_RE = re.compile(r"font-family\s*(?::\s*([^;}\n<]+)|=\s*[\"']([^\"']+)[\"'])", re.IGNORECASE)


def _expand_hex6(raw: str) -> str:
    """将 #RGB 或 #RRGGBB 规范为大写 #RRGGBB。"""
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    return f"#{s}"


def _is_neutral_gray(hex_val: str, *, tol: int = 10) -> bool:
    """判断颜色是否为白/黑/纯中性灰（RGB 极差不超过 tol）。"""
    r, g, b = _parse_hex(hex_val)
    return (max(r, g, b) - min(r, g, b)) <= tol


def _collect_brand_reference_hexes(theme: dict[str, Any]) -> list[str]:
    """收集品牌十阶色阶及浅/深双模式语义色作为合法品牌参考色库。"""
    refs: set[str] = set()
    accent = _norm_hex(theme["accent"])
    refs.add(accent)
    for key in ("bg", "ink"):
        if theme.get(key):
            refs.add(_norm_hex(str(theme[key])))
    for hx in (theme.get("accent_scale") or {}).values():
        refs.add(_norm_hex(str(hx)))
    for hx in generate_tonal_scale(accent).values():
        refs.add(_norm_hex(str(hx)))
    tokens = build_semantic_tokens(accent)
    for mode_key in ("light", "dark"):
        mode_pal = tokens.get(mode_key) or {}
        for group_key in ("surfaces", "semantic"):
            for val in (mode_pal.get(group_key) or {}).values():
                if isinstance(val, str) and val.strip().startswith("#"):
                    refs.add(_norm_hex(val))
        for val in build_mode_vars(mode_pal, is_dark=(mode_key == "dark")).values():
            if isinstance(val, str) and val.strip().startswith("#"):
                refs.add(_norm_hex(val))
    return sorted(refs)


def _nearest_brand_delta_e(hex_val: str, brand_refs: list[str]) -> tuple[float, str]:
    """计算目标色到品牌参考色库的最小 CIE Lab ΔE76 距离与最近参考色。"""
    best_de = 999.0
    best_ref = brand_refs[0] if brand_refs else "#000000"
    for ref in brand_refs:
        de = delta_e_lab(hex_val, ref)
        if de < best_de:
            best_de = de
            best_ref = ref
    return round(best_de, 2), best_ref


def _render_brand_compliance_html(report: dict[str, Any], *, palette_name: str) -> str:
    """生成零 CDN、浅/深双模式企业多媒介品牌合规巡检报告 HTML（过 ui_audit 0E/0W + 320px 零溢出）。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = dict(build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(build_mode_vars(tokens["dark"], is_dark=True))

    esc_brand = html.escape(str(report.get("brand_name") or "Brand"))
    esc_pal = html.escape(str(report.get("palette") or palette_name))
    esc_target = html.escape(str(report.get("target_dir") or ""))
    score = int(report.get("score", 0))
    grade = html.escape(str(report.get("grade", "D")))
    p0_cnt = int(report.get("p0_count", 0))
    p1_cnt = int(report.get("p1_count", 0))
    info_cnt = int(report.get("info_count", 0))
    scanned_total = int(report.get("scanned_files", 0))
    succ_cnt = int(report.get("succeeded_files", scanned_total))
    fail_cnt = int(report.get("failed_files", 0))
    skip_cnt = int(report.get("skipped_files", 0))
    incomplete = bool(report.get("incomplete", False))
    deliverable = bool(report.get("deliverable", bool(report.get("passed", False)) and not incomplete))
    verdict = str(
        report.get("verdict")
        or ("可交付" if deliverable else ("检查不完整" if incomplete else "未通过"))
    )
    esc_verdict = html.escape(verdict)
    verdict_badge_cls = (
        "badge-pass" if deliverable else ("badge-warn" if incomplete else "badge-fail")
    )
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 环形评分 SVG 弧长与语义色（r=44, C≈276.46）
    circ = 2.0 * math.pi * 44.0
    dash_filled = 0.0 if grade == "N/A" else max(0.0, min(circ, circ * (score / 100.0)))
    ring_stroke_var = (
        "var(--accent)" if deliverable else ("var(--warn-fg)" if incomplete else "var(--fail-fg)")
    )
    grade_badge_cls = (
        "badge-pass" if (deliverable and grade == "A")
        else ("badge-warn" if incomplete else ("badge-fail" if not deliverable else ("badge-info" if grade == "B" else "badge-warn")))
    )

    dim_cards: list[str] = []
    for dim in report.get("dimensions") or []:
        d_label = html.escape(str(dim["label"]))
        d_score = int(dim["score"])
        d_status = str(dim["status"])
        d_cls = (
            "badge-pass" if d_status == "PASS"
            else ("badge-warn" if d_status in ("WARN", "INCOMPLETE") else "badge-fail")
        )
        bar_bg_var = (
            "var(--accent)" if d_status == "PASS"
            else ("var(--warn-fg)" if d_status in ("WARN", "INCOMPLETE") else "var(--fail-fg)")
        )
        d_meta = f"P0: {dim['p0_count']} · P1: {dim['p1_count']} · INFO: {dim['info_count']}"
        dim_cards.append(
            '<article class="dim-card">'
            f'  <div class="dim-top"><h3>{d_label}</h3><span class="badge {d_cls}">{d_score}/100 · {html.escape(d_status)}</span></div>'
            f'  <div class="bar-track" role="progressbar" aria-valuenow="{d_score}" aria-valuemin="0" aria-valuemax="100" aria-label="{d_label}合规分">'
            f'    <div class="bar-fill" style="width:{d_score}%;background-color:{bar_bg_var};"></div>'
            '  </div>'
            f'  <p class="dim-meta">{html.escape(d_meta)}</p>'
            '</article>'
        )

    findings = report.get("findings") or []
    media_labels = {
        "web_vector": "HTML/CSS/SVG",
        "raster": "PNG/JPG 位图",
        "pdf": "PDF 文档",
        "docx": "DOCX 文档",
    }
    if findings:
        rows_html: list[str] = []
        for idx, fd in enumerate(findings, start=1):
            sev = str(fd.get("severity", "INFO"))
            sev_cls = "badge-fail" if sev == "P0" else ("badge-warn" if sev == "P1" else "badge-info")
            m_lbl = html.escape(media_labels.get(str(fd.get("media", "")), str(fd.get("media", ""))))
            f_path = html.escape(str(fd.get("file", "")))
            f_rule = html.escape(str(fd.get("rule", "")))
            f_msg = html.escape(str(fd.get("message", "")))
            f_fix = html.escape(str(fd.get("suggestion", "")))
            rows_html.append(
                "<tr>"
                f'  <td data-label="级别"><span class="badge {sev_cls}">{html.escape(sev)}</span></td>'
                f'  <td data-label="媒介">{m_lbl}</td>'
                f'  <td data-label="文件"><code>{f_path}</code></td>'
                f'  <td data-label="规则"><code>{f_rule}</code></td>'
                f'  <td data-label="违规明细">{f_msg}</td>'
                f'  <td data-label="修复建议">{f_fix}</td>'
                "</tr>"
            )
        findings_section = (
            '<div class="table-wrap">'
            '<table class="findings-table">'
            '  <thead><tr><th>级别</th><th>媒介</th><th>文件</th><th>规则</th><th>违规明细</th><th>修复建议</th></tr></thead>'
            f'  <tbody>{"".join(rows_html)}</tbody>'
            '</table>'
            '</div>'
        )
    else:
        findings_section = (
            '<div class="empty-ok">'
            '  <span class="badge badge-pass">0 违规 · 全部通过</span>'
            '  <p>本次多媒介品牌合规巡检未发现 Tailwind 默认色泄漏、野色偏移、SVG 安全风险、低分辨率位图或占位符残留。</p>'
            '</div>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} · 企业多媒介品牌合规巡检报告</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: {_FONT_STACK_SANS};
  --font-serif: {_FONT_STACK_SERIF};
  --font-mono: {_FONT_STACK_MONO};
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
  max-width: 1200px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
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
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.05em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.4rem, 3vw, 2.15rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.ctrl-btn {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
}}
.ctrl-btn:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.hero-grid {{
  display: grid;
  grid-template-columns: minmax(0, 260px) minmax(0, 1fr);
  gap: 20px;
  margin-top: 24px;
}}
.verdict-banner {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px 16px;
  margin-top: 20px;
  padding: 14px 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
}}
.verdict-meta {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}}
.score-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  text-align: center;
}}
.ring-wrap {{
  position: relative;
  width: 112px;
  height: 112px;
  display: grid;
  place-items: center;
}}
.ring-svg {{
  width: 112px;
  height: 112px;
  transform: rotate(-90deg);
}}
.ring-bg {{
  fill: none;
  stroke: var(--border);
  stroke-width: 10;
}}
.ring-fg {{
  fill: none;
  stroke: {ring_stroke_var};
  stroke-width: 10;
  stroke-linecap: round;
}}
.ring-val {{
  position: absolute;
  font-size: 1.65rem;
  font-weight: 800;
  color: var(--fg);
}}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-content: stretch;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 6px;
}}
.kpi-label {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.kpi-num {{
  margin: 0;
  font-size: 1.65rem;
  font-weight: 800;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
}}
section {{
  margin-top: 28px;
}}
h2 {{
  margin: 0 0 14px;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.dim-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 14px;
}}
.dim-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.dim-top {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}}
.dim-top h3 {{
  margin: 0;
  font-size: 1rem;
  color: var(--fg);
}}
.bar-track {{
  width: 100%;
  height: 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.bar-fill {{
  height: 100%;
  background-color: var(--accent);
  border-radius: 999px;
}}
.dim-meta {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.badge {{
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 700;
  padding: 2px 10px;
  border-radius: 999px;
  white-space: nowrap;
}}
.badge-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.badge-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.badge-info {{
  background-color: var(--info-bg);
  color: var(--info-fg);
}}
.table-wrap {{
  width: 100%;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.findings-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.findings-table th,
.findings-table td {{
  text-align: left;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
  overflow-wrap: anywhere;
}}
.findings-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
  font-size: 0.875rem;
}}
.findings-table tbody tr:last-child td {{
  border-bottom: none;
}}
@media (min-width: 641px) {{
  .findings-table th:nth-child(1),
  .findings-table td:nth-child(1) {{
    width: 74px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(2),
  .findings-table td:nth-child(2) {{
    min-width: 126px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(3),
  .findings-table td:nth-child(3) {{
    min-width: 184px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(4),
  .findings-table td:nth-child(4) {{
    min-width: 168px;
    white-space: nowrap;
  }}
  .findings-table th:nth-child(6),
  .findings-table td:nth-child(6) {{
    min-width: 196px;
    word-break: keep-all;
    overflow-wrap: break-word;
  }}
  .findings-table td:nth-child(3) code,
  .findings-table td:nth-child(4) code {{
    white-space: nowrap;
    word-break: normal;
    overflow-wrap: normal;
  }}
}}
code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  background-color: var(--surface-alt);
  color: var(--fg);
  padding: 2px 6px;
  border-radius: 6px;
  overflow-wrap: anywhere;
  word-break: break-word;
}}
.empty-ok {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 20px;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
}}
.empty-ok p {{
  margin: 0;
  color: var(--fg-sec);
}}
.foot {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
}}
@media (max-width: 760px) {{
  .hero-grid {{
    grid-template-columns: minmax(0, 1fr);
  }}
  .kpi-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 640px) {{
  .table-wrap {{
    background-color: transparent;
    border: none;
  }}
  .findings-table,
  .findings-table thead,
  .findings-table tbody,
  .findings-table th,
  .findings-table td,
  .findings-table tr {{
    display: block;
    width: 100%;
  }}
  .findings-table thead {{
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
  }}
  .findings-table tbody tr {{
    background-color: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 12px;
    margin-bottom: 12px;
  }}
  .findings-table tbody td {{
    border-bottom: 1px solid var(--border);
    padding: 8px 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }}
  .findings-table tbody td:last-child {{
    border-bottom: none;
  }}
  .findings-table tbody td::before {{
    content: attr(data-label);
    font-size: 0.8125rem;
    font-weight: 700;
    color: var(--fg-sec);
  }}
}}
</style>
</head>
<body>
<main class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">BRAND COMPLIANCE AUDIT · OKLCH {esc_pal}</p>
      <h1>{esc_brand} · 企业多媒介品牌合规巡检报告</h1>
      <p class="subtitle">巡检目录：<code>{esc_target}</code></p>
    </div>
    <button type="button" class="ctrl-btn" id="themeToggle" aria-label="切换浅色或深色主题">切换深/浅模式</button>
  </header>

  <section class="verdict-banner" aria-label="巡检结论与文件统计">
    <span class="badge {verdict_badge_cls}">结论：{esc_verdict}</span>
    <p class="verdict-meta">评分：{score}/100（评级 {grade}） · 成功 {succ_cnt} · 失败 {fail_cnt} · 跳过 {skip_cnt}</p>
  </section>

  <section class="hero-grid" aria-label="合规总评与关键指标">
    <div class="score-card">
      <div class="ring-wrap">
        <svg class="ring-svg" viewBox="0 0 112 112" aria-hidden="true">
          <circle class="ring-bg" cx="56" cy="56" r="44"></circle>
          <circle class="ring-fg" cx="56" cy="56" r="44" stroke-dasharray="{dash_filled:.2f} {circ:.2f}"></circle>
        </svg>
        <span class="ring-val">{score}</span>
      </div>
      <span class="badge {grade_badge_cls}">综合评级 {grade}</span>
    </div>
    <div class="kpi-grid">
      <div class="kpi-card"><p class="kpi-label">成功检查</p><p class="kpi-num">{succ_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">失败不可读</p><p class="kpi-num">{fail_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">已跳过文件</p><p class="kpi-num">{skip_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">P0 阻断级违规</p><p class="kpi-num">{p0_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">P1 偏离级违规</p><p class="kpi-num">{p1_cnt}</p></div>
      <div class="kpi-card"><p class="kpi-label">INFO 提示项</p><p class="kpi-num">{info_cnt}</p></div>
    </div>
  </section>

  <section aria-label="四维合规进度">
    <h2>四维合规评分</h2>
    <div class="dim-grid">
      {"".join(dim_cards)}
    </div>
  </section>

  <section aria-label="多媒介违规明细">
    <h2>多媒介巡检明细（共 {len(findings)} 项）</h2>
    {findings_section}
  </section>

  <footer class="foot">
    <span>yf-design Brand Compliance Inspector</span>
    <span>生成时间：{gen_at}</span>
  </footer>
</main>
<script>
(function(){{
  var btn = document.getElementById("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", function(){{
    var cur = document.documentElement.getAttribute("data-theme");
    var isDark = cur ? cur === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.setAttribute("data-theme", isDark ? "light" : "dark");
  }});
}})();
</script>
</body>
</html>
"""


def audit_brand_compliance(
    target_dir: str | Path,
    *,
    palette_name: str = "celadon-craft",
    brand_name: str = "青瓷工坊",
    allowed_fonts: list[str] | None = None,
    max_delta_e: float = 18.0,
    min_image_px: int = 300,
    out_dir: str | Path | None = None,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """企业多媒介品牌合规巡检：递归扫描 HTML/CSS/SVG/PNG/JPG/PDF/DOCX 并输出加权评分与离线双模式报告。"""
    from PIL import Image

    root = Path(target_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"巡检目标目录不存在：{root}")

    pal_key = palette_name if palette_name in ALL_PALETTES else "celadon-craft"
    theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    brand_refs = _collect_brand_reference_hexes(theme)
    allowed_norm = [str(f).strip().lower() for f in (allowed_fonts or []) if str(f).strip()]

    findings: list[dict[str, Any]] = []
    media_counts: dict[str, int] = {"web_vector": 0, "raster": 0, "pdf": 0, "docx": 0}
    scanned_files: list[str] = []
    succeeded_file_paths: list[str] = []
    failed_file_paths: list[str] = []
    skipped_file_paths: list[str] = []

    def _add_finding(
        *,
        severity: str,
        dimension: str,
        media: str,
        rel_file: str,
        rule: str,
        message: str,
        suggestion: str,
        deduction: int,
        detail: dict[str, Any] | None = None,
    ) -> None:
        if rule in ("unreadable-web-vector", "corrupted-raster", "unreadable-pdf", "unreadable-docx"):
            if rel_file not in failed_file_paths:
                failed_file_paths.append(rel_file)
        findings.append({
            "severity": severity,
            "dimension": dimension,
            "media": media,
            "file": rel_file,
            "rule": rule,
            "message": message,
            "suggestion": suggestion,
            "deduction": int(deduction),
            "detail": detail or {},
        })

    # 递归收集目标文件（跳过第三方依赖/版本控制/缓存目录）
    all_files: list[Path] = []
    for p in sorted(root.rglob("*")):
        if not p.is_file():
            continue
        rel_parts = p.relative_to(root).parts
        if (
            any(part in _COMPLIANCE_SKIP_DIRS or part.lower().endswith("_ui_audit") for part in rel_parts[:-1])
            or p.name.lower() in _COMPLIANCE_SKIP_FILES
        ):
            skipped_file_paths.append(p.relative_to(root).as_posix())
            continue
        all_files.append(p)

    for fp in all_files:
        ext = fp.suffix.lower()
        rel = fp.relative_to(root).as_posix()

        # 1) HTML / CSS / SVG
        if ext in (".html", ".htm", ".css", ".svg"):
            media_counts["web_vector"] += 1
            scanned_files.append(rel)
            try:
                try:
                    text = fp.read_text(encoding="utf-8", errors="ignore")
                except OSError as exc:
                    _add_finding(
                        severity="P1",
                        dimension="media_integrity",
                        media="web_vector",
                        rel_file=rel,
                        rule="unreadable-web-vector",
                        message=f"文件无法读取：{exc}",
                        suggestion="检查文件权限或重新导出有效的 HTML/CSS/SVG 文件",
                        deduction=5,
                    )
                    continue
            except OSError:
                continue

            # 1a. Tailwind 默认色泄漏（P0）
            all_hexes = [_expand_hex6(m.group(0)) for m in _HEX_TOKEN_RE.finditer(text)]
            tw_hits = detect_tailwind_hexes(all_hexes)
            for tw_hex in tw_hits:
                _add_finding(
                    severity="P0",
                    dimension="color",
                    media="web_vector",
                    rel_file=rel,
                    rule="tailwind-hex-leak",
                    message=f"检测到 Tailwind 默认色原值 #{tw_hex}",
                    suggestion="改用品牌 OKLCH 色板变量或经 nudge_away_from_tailwind 偏移后的品牌色值",
                    deduction=12,
                    detail={"hex": f"#{tw_hex}"},
                )

            # 1b. 硬编码非品牌野色（排除 :root 令牌块、纯中性灰与已报 Tailwind 色）
            stripped_text = _ROOT_BLOCK_RE.sub("", text)
            tw_set = {f"#{h}" for h in tw_hits}
            seen_wild: set[str] = set()
            for m in _HEX_TOKEN_RE.finditer(stripped_text):
                hx = _expand_hex6(m.group(0))
                if hx in seen_wild or hx in tw_set or _is_neutral_gray(hx):
                    continue
                min_de, nearest_ref = _nearest_brand_delta_e(hx, brand_refs)
                if min_de > float(max_delta_e):
                    seen_wild.add(hx)
                    _add_finding(
                        severity="P1",
                        dimension="color",
                        media="web_vector",
                        rel_file=rel,
                        rule="wild-color-delta-e",
                        message=f"硬编码非品牌野色 {hx}，距最近品牌色 {nearest_ref} 色差 ΔE={min_de:.2f}（上限 {max_delta_e:g}）",
                        suggestion=f"替换为品牌色板语义令牌（最接近 {nearest_ref}）",
                        deduction=5,
                        detail={"hex": hx, "nearest_brand_hex": nearest_ref, "delta_e": min_de},
                    )

            # 1c. SVG 危险标签 / 事件属性（P0）
            svg_chunks = [text] if ext == ".svg" else re.findall(r"<svg\b[^>]*>.*?</svg>", text, re.IGNORECASE | re.DOTALL)
            for chunk in svg_chunks:
                if _SVG_SCRIPT_RE.search(chunk) or _SVG_EVENT_ATTR_RE.search(chunk):
                    _add_finding(
                        severity="P0",
                        dimension="typography_security",
                        media="web_vector",
                        rel_file=rel,
                        rule="svg-security-risk",
                        message="SVG 资产包含危险 <script>、javascript: 或内联 on* 事件属性",
                        suggestion="彻底剥离 SVG 内的脚本标签与事件处理器属性后再交付",
                        deduction=15,
                    )
                    break

            # 1d. 占位符泄漏（P0）
            ph_match = _PLACEHOLDER_RE.search(text)
            if ph_match:
                _add_finding(
                    severity="P0",
                    dimension="placeholders",
                    media="web_vector",
                    rel_file=rel,
                    rule="placeholder-leak",
                    message=f"发现未清理占位符文本：{ph_match.group(0)!r}",
                    suggestion="替换为正式品牌文案与真实域名后再发布",
                    deduction=10,
                    detail={"token": ph_match.group(0)},
                )

            # 1e. 字体规范检查（P1）
            reported_fonts: set[str] = set()
            for fm in _FONT_FAMILY_RE.finditer(text):
                raw_stack = (fm.group(1) or fm.group(2) or "").strip()
                if "var(" in raw_stack.lower():
                    continue
                fams = [
                    part.strip().strip("'\"").strip()
                    for part in raw_stack.split(",")
                    if part.strip()
                ]
                for fam in fams:
                    fl = fam.lower()
                    if fl in _COMPLIANCE_BANNED_FONTS and fl not in reported_fonts:
                        reported_fonts.add(fl)
                        _add_finding(
                            severity="P1",
                            dimension="typography_security",
                            media="web_vector",
                            rel_file=rel,
                            rule="banned-default-font",
                            message=f"检测到低质禁止字体：{fam}",
                            suggestion="改用品牌规范指定的无衬线/衬线字体栈",
                            deduction=5,
                            detail={"font": fam},
                        )
                if allowed_norm:
                    non_generic = [f for f in fams if f.lower() not in _COMPLIANCE_GENERIC_FONTS]
                    if non_generic:
                        matched = any(
                            any(al in f.lower() or f.lower() in al for al in allowed_norm)
                            for f in non_generic
                        )
                        key_sig = ",".join(f.lower() for f in non_generic)
                        if not matched and key_sig not in reported_fonts:
                            reported_fonts.add(key_sig)
                            _add_finding(
                                severity="P1",
                                dimension="typography_security",
                                media="web_vector",
                                rel_file=rel,
                                rule="disallowed-font",
                                message=f"字体族 {non_generic[0]!r} 不在允许字体白名单内",
                                suggestion=f"统一切换至品牌允许字体：{', '.join(allowed_fonts or [])}",
                                deduction=5,
                                detail={"declared": non_generic},
                            )

        # 2) PNG / JPG
        elif ext in (".png", ".jpg", ".jpeg"):
            media_counts["raster"] += 1
            scanned_files.append(rel)
            try:
                with Image.open(fp) as im:
                    w, h = im.size
                    name_low = fp.name.lower()
                    parent_low = fp.parent.name.lower()
                    is_icon = (
                        any(k in name_low for k in ("favicon", "icon", "apple-touch", "mstile", "mask-icon"))
                        or parent_low in ("icons", "favicons")
                    )
                    if not is_icon and min(w, h) < int(min_image_px):
                        _add_finding(
                            severity="P1",
                            dimension="media_integrity",
                            media="raster",
                            rel_file=rel,
                            rule="low-resolution-image",
                            message=f"非图标位图分辨率过低：{w}×{h}px（最小边要求 ≥ {min_image_px}px）",
                            suggestion=f"重新导出最小边不低于 {min_image_px}px 的高清品牌位图",
                            deduction=5,
                            detail={"width": w, "height": h, "min_image_px": int(min_image_px)},
                        )
                    # 主色量化品牌色偏移提示（仅 INFO，不误伤摄影素材）
                    thumb = im.convert("RGB").resize((48, 48), Image.Resampling.BILINEAR)
                    q_img = thumb.quantize(colors=4, method=Image.Quantize.MEDIANCUT)
                    pal_raw = q_img.getpalette() or []
                    counts = sorted(q_img.getcolors() or [], reverse=True)
                    for _, c_idx in counts[:3]:
                        base = int(c_idx) * 3
                        if base + 2 < len(pal_raw):
                            dom_hex = f"#{pal_raw[base]:02X}{pal_raw[base + 1]:02X}{pal_raw[base + 2]:02X}"
                            if _is_neutral_gray(dom_hex, tol=16):
                                continue
                            min_de, nearest_ref = _nearest_brand_delta_e(dom_hex, brand_refs)
                            if min_de > float(max_delta_e) * 1.5:
                                _add_finding(
                                    severity="INFO",
                                    dimension="color",
                                    media="raster",
                                    rel_file=rel,
                                    rule="raster-dominant-color-drift",
                                    message=f"位图主色 {dom_hex} 距品牌色板 {nearest_ref} 偏移 ΔE={min_de:.2f}",
                                    suggestion="如为品牌主视觉图，建议按品牌色板统一调色",
                                    deduction=0,
                                    detail={"dominant_hex": dom_hex, "nearest_brand_hex": nearest_ref, "delta_e": min_de},
                                )
                            break
            except Exception:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="raster",
                    rel_file=rel,
                    rule="corrupted-raster",
                    message="位图文件损坏或无法正常解码",
                    suggestion="重新导出有效 PNG/JPG 文件",
                    deduction=5,
                )

        # 3) PDF
        elif ext == ".pdf":
            media_counts["pdf"] += 1
            scanned_files.append(rel)
            try:
                fitz = import_pymupdf()
                with fitz.open(fp) as doc:
                    page_cnt = len(doc)
                    if page_cnt <= 0:
                        _add_finding(
                            severity="P1",
                            dimension="media_integrity",
                            media="pdf",
                            rel_file=rel,
                            rule="empty-pdf",
                            message="PDF 文档页数为 0",
                            suggestion="检查导出流程并重新生成有效 PDF",
                            deduction=5,
                        )
                    else:
                        full_text = "\n".join(page.get_text("text") or "" for page in doc)
                        ph_m = _PLACEHOLDER_RE.search(full_text)
                        if ph_m:
                            _add_finding(
                                severity="P0",
                                dimension="placeholders",
                                media="pdf",
                                rel_file=rel,
                                rule="pdf-placeholder-leak",
                                message=f"PDF 文档残留占位符文本：{ph_m.group(0)!r}",
                                suggestion="清除 PDF 源文件占位符后重新导出",
                                deduction=10,
                                detail={"token": ph_m.group(0), "pages": page_cnt},
                            )
            except Exception as exc:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="pdf",
                    rel_file=rel,
                    rule="unreadable-pdf",
                    message=f"PDF 无法解析：{exc}",
                    suggestion="确认 PDF 文件未损坏",
                    deduction=5,
                )

        # 4) DOCX
        elif ext == ".docx":
            media_counts["docx"] += 1
            scanned_files.append(rel)
            try:
                import docx as _docx

                d = _docx.Document(str(fp))
                chunks: list[str] = [p.text for p in d.paragraphs if p.text]
                for tbl in d.tables:
                    for row in tbl.rows:
                        for cell in row.cells:
                            if cell.text:
                                chunks.append(cell.text)
                for sec in d.sections:
                    for hf in (
                        sec.header,
                        sec.footer,
                        sec.first_page_header,
                        sec.first_page_footer,
                        sec.even_page_header,
                        sec.even_page_footer,
                    ):
                        if hf is not None:
                            for _t in [p.text for p in getattr(hf, "paragraphs", ()) if p.text] + [
                                cell.text
                                for tbl in getattr(hf, "tables", ())
                                for row in tbl.rows
                                for cell in row.cells
                                if cell.text
                            ]:
                                if _t.strip() and _t.strip() not in chunks:
                                    chunks.append(_t.strip())
                joined = "\n".join(chunks)
                ph_m = _PLACEHOLDER_RE.search(joined)
                if ph_m:
                    _add_finding(
                        severity="P0",
                        dimension="placeholders",
                        media="docx",
                        rel_file=rel,
                        rule="docx-placeholder-leak",
                        message=f"DOCX 正文或页眉页脚残留占位符：{ph_m.group(0)!r}",
                        suggestion="替换 DOCX 占位符文本并重新保存",
                        deduction=10,
                        detail={"token": ph_m.group(0)},
                    )
            except Exception as exc:
                _add_finding(
                    severity="P1",
                    dimension="media_integrity",
                    media="docx",
                    rel_file=rel,
                    rule="unreadable-docx",
                    message=f"DOCX 无法解析：{exc}",
                    suggestion="确认 Word 文档结构完整",
                    deduction=5,
                )

    # 汇总扣分、评级与四维分项得分
    # 汇总完成态 / 合格态 / 分数（彻底区分三者）
    scanned_set = set(scanned_files)
    failed_set = set(failed_file_paths)
    succeeded_file_paths = [p for p in scanned_files if p not in failed_set]
    skipped_file_paths = sorted(
        set(skipped_file_paths)
        | {p.relative_to(root).as_posix() for p in all_files if p.relative_to(root).as_posix() not in scanned_set}
    )
    succeeded_files = len(succeeded_file_paths)
    failed_files = len(failed_file_paths)
    skipped_files = len(skipped_file_paths)
    if len(scanned_files) == 0 or succeeded_files == 0:
        _add_finding(
            severity="P0",
            dimension="media_integrity",
            media="web_vector",
            rel_file=".",
            rule="no-checkable-files",
            message="未找到可成功检查的品牌交付文件",
            suggestion="确认目标目录包含可读的 HTML/CSS/SVG/PNG/JPG/PDF/DOCX 交付物",
            deduction=100,
        )
    incomplete = (succeeded_files == 0) or (failed_files > 0)
    total_deduction = sum(int(f["deduction"]) for f in findings)
    if succeeded_files == 0:
        score = 0
        grade = "N/A"
    else:
        score = max(0, min(100, 100 - total_deduction))
    grade = grade if succeeded_files == 0 else ("A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D")))
    p0_count = sum(1 for f in findings if f["severity"] == "P0")
    p1_count = sum(1 for f in findings if f["severity"] == "P1")
    info_count = sum(1 for f in findings if f["severity"] == "INFO")
    passed = bool(succeeded_files > 0 and score >= 75 and p0_count == 0)
    deliverable = bool(passed and not incomplete)
    verdict = "可交付" if deliverable else ("检查不完整" if incomplete else "未通过")

    dim_defs = (
        ("color", "色彩合规"),
        ("typography_security", "字体与安全"),
        ("media_integrity", "多媒介完整度"),
        ("placeholders", "占位符清零"),
    )
    dimensions: list[dict[str, Any]] = []
    for d_key, d_label in dim_defs:
        d_items = [f for f in findings if f["dimension"] == d_key]
        d_ded = sum(int(f["deduction"]) for f in d_items)
        d_score = max(0, min(100, 100 - d_ded))
        d_p0 = sum(1 for f in d_items if f["severity"] == "P0")
        d_p1 = sum(1 for f in d_items if f["severity"] == "P1")
        d_info = sum(1 for f in d_items if f["severity"] == "INFO")
        if d_key == "media_integrity" and incomplete:
            d_status = "INCOMPLETE"
        else:
            d_status = "PASS" if (d_p0 == 0 and d_score >= 85) else ("WARN" if d_score >= 60 else "FAIL")
        dimensions.append({
            "key": d_key,
            "label": d_label,
            "score": d_score,
            "p0_count": d_p0,
            "p1_count": d_p1,
            "info_count": d_info,
            "status": d_status,
        })

    result: dict[str, Any] = {
        "ok": True,
        "passed": passed,
        "incomplete": incomplete,
        "deliverable": deliverable,
        "verdict": verdict,
        "succeeded_files": succeeded_files,
        "succeeded_file_paths": succeeded_file_paths,
        "failed_files": failed_files,
        "failed_file_paths": failed_file_paths,
        "skipped_files": skipped_files,
        "skipped_file_paths": skipped_file_paths,
        "brand_name": brand_name,
        "palette": pal_key,
        "target_dir": str(root),
        "scanned_files": len(scanned_files),
        "media_counts": media_counts,
        "score": score,
        "grade": grade,
        "p0_count": p0_count,
        "p1_count": p1_count,
        "info_count": info_count,
        "dimensions": dimensions,
        "findings": findings,
        "report_json": None,
        "report_html": None,
        "sarif_out": None,
    }

    if sarif_out is not None:
        norm_findings = [
            normalize_finding(
                {
                    "code": item.get("rule") or "BRAND_COMPLIANCE",
                    "severity": item.get("severity"),
                    "source": "yf-design.brand_compliance",
                    "file": item.get("file") or str(root),
                    "title": item.get("message") or "",
                    "detail": item.get("message") or "",
                    "fix": item.get("suggestion") or "",
                    "message": item.get("message") or "",
                },
                source="yf-design.brand_compliance",
                default_file=str(root),
            )
            for item in findings
        ]
        saved_sarif = write_sarif_log(
            sarif_out,
            norm_findings,
            tool_name="yf-design-brand-compliance",
        )
        result["sarif_out"] = str(saved_sarif)
    if out_dir is not None:
        out_root = Path(out_dir).resolve()
        out_root.mkdir(parents=True, exist_ok=True)
        json_path = out_root / "brand_compliance_report.json"
        html_path = out_root / "brand_compliance_report.html"
        result["report_json"] = str(json_path)
        result["report_html"] = str(html_path)
        html_doc = _render_brand_compliance_html(result, palette_name=pal_key)
        html_path.write_text(html_doc, encoding="utf-8")
        json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return result


def _simulate_cvd_rgba_image(rgba_arr: Any, mode: str) -> Any:
    """使用与 palette.simulate_cvd 完全一致的 Brettel/Viénot 线性 sRGB 矩阵对 RGBA 图像做向量化色觉仿真。"""
    import numpy as np

    rgb = rgba_arr[..., :3].astype(np.float32) / 255.0
    alpha = rgba_arr[..., 3:4]
    # sRGB -> Linear
    lin = np.where(rgb <= 0.04045, rgb / 12.92, np.power((rgb + 0.055) / 1.055, 2.4))
    lr, lg, lb = lin[..., 0], lin[..., 1], lin[..., 2]

    if mode == "protanopia":
        m = np.array(_CVD_PROTAN_MAT, dtype=np.float32)
        sim = np.einsum("ij,...j->...i", m, lin)
    elif mode == "deuteranopia":
        m = np.array(_CVD_DEUTAN_MAT, dtype=np.float32)
        sim = np.einsum("ij,...j->...i", m, lin)
    elif mode == "tritanopia":
        dot = _CVD_TRITAN_NORMAL[0] * lr + _CVD_TRITAN_NORMAL[1] * lg + _CVD_TRITAN_NORMAL[2] * lb
        m1 = np.array(_CVD_TRITAN_PLANE1, dtype=np.float32)
        m2 = np.array(_CVD_TRITAN_PLANE2, dtype=np.float32)
        sim1 = np.einsum("ij,...j->...i", m1, lin)
        sim2 = np.einsum("ij,...j->...i", m2, lin)
        sim = np.where(dot[..., None] >= 0.0, sim1, sim2)
    else:
        y = 0.2126 * lr + 0.7152 * lg + 0.0722 * lb
        sim = np.stack([y, y, y], axis=-1)

    sim = np.clip(sim, 0.0, 1.0)
    srgb = np.where(sim <= 0.0031308, 12.92 * sim, 1.055 * np.power(sim, 1.0 / 2.4) - 0.055)
    out_rgb = np.clip(np.round(srgb * 255.0), 0, 255).astype(np.uint8)
    return np.concatenate([out_rgb, alpha], axis=-1)


def _build_figma_penpot_tokens(
    brand: str,
    palette_name: str,
    theme: dict[str, Any],
) -> dict[str, Any]:
    """生成兼容 Figma Tokens Studio 与 Penpot 标准的 W3C 设计令牌交换包。"""
    accent = _norm_hex(theme["accent"])
    scale = generate_tonal_scale(accent)
    sem_tokens = build_semantic_tokens(accent)
    light_vars = build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(sem_tokens["dark"], is_dark=True)

    def _tok(val: str, ttype: str, desc: str = "") -> dict[str, Any]:
        obj: dict[str, Any] = {"$value": val, "$type": ttype, "value": val, "type": ttype}
        if desc:
            obj["$description"] = desc
        return obj

    scale_tokens = {
        step: _tok(_norm_hex(hx), "color", f"{brand} brand tonal scale {step}")
        for step, hx in scale.items()
    }

    def _mode_semantic(v: dict[str, str], mode_label: str) -> dict[str, Any]:
        return {
            "color": {
                "surface": {
                    "primary": _tok(v["--bg"], "color", f"{mode_label} canvas background"),
                    "secondary": _tok(v["--surface"], "color", f"{mode_label} elevated surface"),
                    "tertiary": _tok(v["--surface-alt"], "color", f"{mode_label} subtle surface"),
                },
                "text": {
                    "primary": _tok(v["--fg"], "color", f"{mode_label} primary ink"),
                    "secondary": _tok(v["--fg-sec"], "color", f"{mode_label} secondary ink"),
                    "muted": _tok(v["--fg-muted"], "color", f"{mode_label} muted ink"),
                },
                "accent": {
                    "default": _tok(v["--accent"], "color", f"{mode_label} brand accent"),
                    "buttonBg": _tok(v["--accent-btn-bg"], "color", f"{mode_label} button background"),
                    "buttonFg": _tok(v["--accent-btn-fg"], "color", f"{mode_label} button foreground"),
                },
                "border": {
                    "subtle": _tok(v["--border"], "color", f"{mode_label} subtle border"),
                    "strong": _tok(v["--border-strong"], "color", f"{mode_label} strong border"),
                },
                "status": {
                    "passFg": _tok(v["--pass-fg"], "color", f"{mode_label} pass foreground"),
                    "warnFg": _tok(v["--warn-fg"], "color", f"{mode_label} warning foreground"),
                    "failFg": _tok(v["--fail-fg"], "color", f"{mode_label} fail foreground"),
                },
            }
        }

    return {
        "$schema": "https://design-tokens.org/schema/tokens.json",
        "$metadata": {
            "brand": brand,
            "palette": palette_name,
            "generator": "yf-design brand_guide stress-test",
            "tokenSetOrder": ["global", "light", "dark"],
        },
        "$themes": [
            {
                "id": "light",
                "name": f"{brand} Light",
                "selectedTokenSets": {"global": "enabled", "light": "enabled", "dark": "disabled"},
            },
            {
                "id": "dark",
                "name": f"{brand} Dark",
                "selectedTokenSets": {"global": "enabled", "light": "disabled", "dark": "enabled"},
            },
        ],
        "global": {
            "color": {
                "brand": scale_tokens,
            },
            "fontFamilies": {
                "sans": _tok(_FONT_STACK_SANS, "fontFamilies"),
                "serif": _tok(_FONT_STACK_SERIF, "fontFamilies"),
                "mono": _tok(_FONT_STACK_MONO, "fontFamilies"),
            },
            "fontSizes": {
                "xs": _tok("12px", "fontSizes"),
                "sm": _tok("14px", "fontSizes"),
                "md": _tok("16px", "fontSizes"),
                "lg": _tok("20px", "fontSizes"),
                "xl": _tok("28px", "fontSizes"),
                "2xl": _tok("40px", "fontSizes"),
            },
            "borderRadius": {
                "sm": _tok("6px", "borderRadius"),
                "md": _tok("12px", "borderRadius"),
                "lg": _tok("18px", "borderRadius"),
                "full": _tok("999px", "borderRadius"),
            },
            "spacing": {
                "1": _tok("4px", "spacing"),
                "2": _tok("8px", "spacing"),
                "3": _tok("12px", "spacing"),
                "4": _tok("16px", "spacing"),
                "6": _tok("24px", "spacing"),
                "8": _tok("32px", "spacing"),
            },
        },
        "light": _mode_semantic(light_vars, "Light"),
        "dark": _mode_semantic(dark_vars, "Dark"),
    }


def build_brand_stress_test(
    brand: str,
    out_dir: str | Path,
    *,
    style: str = "golden-spiral",
    palette_name: str = "celadon-craft",
    subtitle: str = "",
    logo_path: str | Path | None = None,
) -> dict[str, Any]:
    """品牌徽标 6 维极限可读性压力测试卡（2400×1350）+ 量化报告 + Figma/Penpot Tokens Studio 交换包。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from _common import find_system_font

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    work_dir = out_root / "_stress_work"
    work_dir.mkdir(parents=True, exist_ok=True)

    clean_brand = brand.strip() or "Brand"
    clean_sub = subtitle.strip() or "LOGO LEGIBILITY STRESS TEST"
    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = palette_name if palette_name in ALL_PALETTES else "celadon-craft"
    theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])

    custom_logo_path: Path | None = None
    custom_logo_ext = ""
    if logo_path is not None and str(logo_path).strip():
        custom_logo_path = Path(logo_path).expanduser().resolve()
        if not custom_logo_path.is_file():
            raise FileNotFoundError(f"外部徽标文件不存在：{custom_logo_path}")
        custom_logo_ext = custom_logo_path.suffix.lower()
        if custom_logo_ext not in (".svg", ".png"):
            raise ValueError(f"外部徽标仅支持 .svg 或 .png 文件，当前：{custom_logo_path.name}")
    logo_source = "custom" if custom_logo_path is not None else "builtin"
    logo_input_path = str(custom_logo_path) if custom_logo_path is not None else None

    bg_light = nudge_away_from_tailwind(tokens["light"]["surfaces"]["surface_1"])
    surf_light = nudge_away_from_tailwind(tokens["light"]["surfaces"]["surface_2"])
    fg_light = ensure_contrast(tokens["light"]["semantic"]["text_primary"], surf_light, dark_bg=False, min_ratio=7.0)
    fg_sec = ensure_contrast(tokens["light"]["semantic"]["text_secondary"], surf_light, dark_bg=False, min_ratio=4.8)
    accent = _norm_hex(theme["accent"])
    accent_dark = _norm_hex(theme["accent_scale"]["700"])
    accent_soft = _norm_hex(theme["accent_scale"]["100"])
    bg_dark = nudge_away_from_tailwind(tokens["dark"]["surfaces"]["surface_1"])

    def _build_custom_inverted_logo(src_rgba: Image.Image) -> Image.Image:
        """为外部自定义徽标生成平滑抗锯齿透明镂空纯白反白版（#F7F5F0）。
        在非透明内容包围盒（bbox）上判定是否为实底图并采样边缘背景亮度，避免 448→512 透明边距误导 Otsu。
        """
        arr = np.asarray(src_rgba.convert("RGBA"), dtype=np.uint8)
        alpha = arr[..., 3]
        ys, xs = np.where(alpha > 16)
        out_a = np.zeros_like(alpha)
        if ys.size > 0 and xs.size > 0:
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            sub_arr = arr[y0:y1, x0:x1]
            sub_alpha = alpha[y0:y1, x0:x1]
            content_opaque_ratio = float(np.mean(sub_alpha > 200))
            if content_opaque_ratio >= 0.92:
                # 实底 PNG 或带全铺背景 SVG：在内容包围盒内用 Otsu + 边缘背景亮度精确分离前景轮廓
                rgb = sub_arr[..., :3]
                gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
                border = np.concatenate([gray[0, :], gray[-1, :], gray[:, 0], gray[:, -1]])
                light_bg = float(np.median(border)) >= 128.0
                if light_bg:
                    thr, bin_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
                    soft = np.clip((float(thr) + 28.0 - gray.astype(np.float32)) / 56.0, 0.0, 1.0)
                    inv_alpha = np.where(bin_mask > 0, np.maximum(soft * 255.0, 200.0), soft * 180.0)
                    inv_alpha = np.where(gray >= 246, 0.0, inv_alpha)
                else:
                    thr, bin_mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
                    soft = np.clip((gray.astype(np.float32) - (float(thr) - 28.0)) / 56.0, 0.0, 1.0)
                    inv_alpha = np.where(bin_mask > 0, np.maximum(soft * 255.0, 200.0), soft * 180.0)
                    inv_alpha = np.where(gray <= 10, 0.0, inv_alpha)
                # 同时保留原始平滑透明边缘
                sub_out = np.clip(np.round(inv_alpha * (sub_alpha.astype(np.float32) / 255.0)), 0, 255).astype(np.uint8)
                out_a[y0:y1, x0:x1] = sub_out
            else:
                out_a = alpha.copy()
        inv_arr = np.zeros_like(arr)
        inv_arr[..., 0] = 247
        inv_arr[..., 1] = 245
        inv_arr[..., 2] = 240
        inv_arr[..., 3] = out_a
        return Image.fromarray(inv_arr, mode="RGBA")

    def _fit_png_to_512(src_path: Path, dst_path: Path, box_size: int = 448) -> None:
        with Image.open(src_path) as raw:
            im = raw.convert("RGBA")
        w, h = im.size
        if w <= 0 or h <= 0:
            raise ValueError(f"外部 PNG 徽标尺寸无效：{src_path.name} ({w}×{h})")
        scale = min(box_size / w, box_size / h)
        nw = max(1, int(round(w * scale)))
        nh = max(1, int(round(h * scale)))
        resized = im.resize((nw, nh), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
        canvas.alpha_composite(resized, ((512 - nw) // 2, (512 - nh) // 2))
        canvas.save(dst_path, format="PNG")

    def _load_cjk_font(size: int) -> Any:
        for cjk_flag in (True, False):
            fp = find_system_font(cjk=cjk_flag)
            if fp:
                try:
                    return ImageFont.truetype(str(fp), size)
                except Exception:
                    pass
        for cand in (
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\msyhbd.ttc",
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        ):
            if Path(cand).is_file():
                try:
                    return ImageFont.truetype(cand, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    # 1. 获取主徽标 SVG/PNG 并准备 512×512 透明主徽标与反白徽标
    icon_svg_text = ""
    dark_mark_svg = ""
    logo_png_path = work_dir / "logo_512.png"
    logo_inv_path = work_dir / "logo_512_inv.png"
    inv_fg_hex = "#F7F5F0"

    if custom_logo_path is not None:
        if custom_logo_ext == ".svg":
            icon_svg_text = _strip_xml_decl(custom_logo_path.read_text(encoding="utf-8"))
        else:
            _fit_png_to_512(custom_logo_path, logo_png_path)
    else:
        icon_svg_path = work_dir / "logo_icon.svg"
        brand_kit.generate_brand_svg(
            clean_brand,
            icon_svg_path,
            style=style_key,
            palette_name=pal_key,
            icon_only=True,
            transparent_bg=True,
            theme=theme,
        )
        icon_svg_text = _strip_xml_decl(icon_svg_path.read_text(encoding="utf-8"))
        # 使用 brand_kit 原生暗底反白原语（mono_mode="light" 保留三阶受光与几何分面，避免立体徽标缺面或糊块）
        mono_char = brand_kit._extract_monogram(clean_brand)
        inv_primitives = brand_kit.render_mark_primitives(
            style_key,
            mono_char,
            badge_fill="none",
            badge_ring=inv_fg_hex,
            on_accent=inv_fg_hex,
            accent=inv_fg_hex,
            accent_dark=inv_fg_hex,
            accent_soft=inv_fg_hex,
            border=inv_fg_hex,
            ink=inv_fg_hex,
            mono_fg=inv_fg_hex,
            mono_mode="light",
        )
        dark_mark_svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="120" height="120">'
            f"{inv_primitives}</svg>"
        )

    with open_browser() as browser:
        ctx = browser.new_context(viewport={"width": 512, "height": 512}, device_scale_factor=1)
        page = ctx.new_page()
        try:
            def _render_svg_512(svg_markup: str, dst: Path) -> None:
                doc = (
                    "<!DOCTYPE html><html><head><meta charset='utf-8'><style>"
                    "*{margin:0;padding:0;box-sizing:border-box;}"
                    "html,body{width:512px;height:512px;background:transparent;display:grid;place-items:center;overflow:hidden;}"
                    "svg{width:448px;height:448px;display:block;}"
                    "</style></head><body>" + svg_markup + "</body></html>"
                )
                page.set_viewport_size({"width": 512, "height": 512})
                page.set_content(doc, wait_until="load")
                page.screenshot(path=str(dst), omit_background=True)

            if custom_logo_path is not None:
                if custom_logo_ext == ".svg":
                    _render_svg_512(icon_svg_text, logo_png_path)
                logo_rgba = Image.open(logo_png_path).convert("RGBA")
                logo_inv_rgba = _build_custom_inverted_logo(logo_rgba)
                logo_inv_rgba.save(logo_inv_path, format="PNG")
            else:
                _render_svg_512(icon_svg_text, logo_png_path)
                _render_svg_512(dark_mark_svg, logo_inv_path)
                logo_rgba = Image.open(logo_png_path).convert("RGBA")
                logo_inv_rgba = Image.open(logo_inv_path).convert("RGBA")
            rgba_arr = np.asarray(logo_rgba, dtype=np.uint8)
            alpha_mask = rgba_arr[..., 3] > 64

            # 合成到纯白底供灰度/二值/模糊测试
            white_bg = Image.new("RGBA", (512, 512), (255, 255, 255, 255))
            comp_white = Image.alpha_composite(white_bg, logo_rgba).convert("RGB")
            white_arr = np.asarray(comp_white, dtype=np.uint8)

            # ---- 维度 1：极小缩印测试（Micro-Size: 16 / 24 / 32 / 64 px，含 1:1 原尺寸对照）----
            micro_sizes = (16, 24, 32, 64)
            micro_canvas = Image.new("RGB", (680, 316), _parse_hex(bg_light))
            micro_draw = ImageDraw.Draw(micro_canvas)
            label_font = _load_cjk_font(14)
            cap_font = _load_cjk_font(12)
            micro_draw.text((23, 8), "放大预览 · Magnified (128px NEAREST)", fill=_parse_hex(fg_sec), font=label_font)
            micro_draw.text((23, 182), "1:1 原尺寸 · Actual Pixel Size (16 / 24 / 32 / 64px)", fill=_parse_hex(fg_sec), font=label_font)
            micro_draw.line([(23, 173), (657, 173)], fill=_parse_hex(accent_soft), width=1)
            x_cur = 23
            slot_w = 148
            fg_cov_16 = 0.0
            sharp_16 = 0.0
            for sz in micro_sizes:
                small = logo_rgba.resize((sz, sz), Image.Resampling.LANCZOS)
                if sz == 16:
                    a16 = np.asarray(small, dtype=np.uint8)[..., 3]
                    fg_cov_16 = float(np.mean(a16 > 64) * 100.0)
                    # 有效像素锐利度：非半透明边界像素占比（alpha >= 180 或 <= 25）
                    sharp_16 = float(np.mean((a16 >= 180) | (a16 <= 25)) * 100.0)
                up = small.resize((128, 128), Image.Resampling.NEAREST)
                tile = Image.new("RGBA", (128, 128), (*_parse_hex(surf_light), 255))
                tile = Image.alpha_composite(tile, up).convert("RGB")
                micro_canvas.paste(tile, (x_cur + (slot_w - 128) // 2, 34))

                # 1:1 原像素真实物理尺寸样张
                actual_tile = Image.new("RGBA", (sz, sz), (*_parse_hex(surf_light), 255))
                actual_tile = Image.alpha_composite(actual_tile, small).convert("RGB")
                ax = x_cur + (slot_w - sz) // 2
                ay = 212 + (64 - sz) // 2
                micro_canvas.paste(actual_tile, (ax, ay))
                micro_draw.rectangle([ax - 1, ay - 1, ax + sz, ay + sz], outline=_parse_hex(accent_soft), width=1)

                lbl = f"{sz}×{sz}px"
                bbox = micro_draw.textbbox((0, 0), lbl, font=cap_font)
                tw = bbox[2] - bbox[0]
                micro_draw.text((x_cur + (slot_w - tw) // 2, 286), lbl, fill=_parse_hex(fg_light), font=cap_font)
                x_cur += slot_w + 14
            micro_img_path = work_dir / "dim1_micro.png"
            micro_canvas.save(micro_img_path, format="PNG")
            dim1_score = int(round(min(100.0, max(30.0, sharp_16 * 0.65 + min(fg_cov_16, 60.0) * 0.75))))
            dim1_status = "PASS" if dim1_score >= 68 and fg_cov_16 >= 12.0 else "WARN"

            # ---- 维度 2：单色二值化传真/公章测试（1-bit Otsu）----
            gray_u8 = cv2.cvtColor(white_arr, cv2.COLOR_RGB2GRAY)
            _, otsu_bin = cv2.threshold(gray_u8, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            orig_cc_n, _, orig_stats, _ = cv2.connectedComponentsWithStats((rgba_arr[..., 3] > 128).astype(np.uint8), connectivity=8)
            orig_valid_cc = max(1, sum(1 for i in range(1, orig_cc_n) if orig_stats[i, cv2.CC_STAT_AREA] >= 16))
            bin_cc_n, _, bin_stats, _ = cv2.connectedComponentsWithStats((otsu_bin > 0).astype(np.uint8), connectivity=8)
            bin_valid_cc = sum(1 for i in range(1, bin_cc_n) if bin_stats[i, cv2.CC_STAT_AREA] >= 16)
            cc_retention = round(min(100.0, (min(orig_valid_cc, bin_valid_cc) / orig_valid_cc) * 100.0), 1)
            stamp_rgb = np.where(otsu_bin[..., None] > 0, np.array([18, 18, 20], dtype=np.uint8), np.array([255, 255, 255], dtype=np.uint8))
            stamp_img_path = work_dir / "dim2_stamp.png"
            Image.fromarray(stamp_rgb, mode="RGB").resize((240, 240), Image.Resampling.NEAREST).save(stamp_img_path, format="PNG")
            dim2_score = int(round(min(100.0, max(20.0, cc_retention))))
            dim2_status = "PASS" if cc_retention >= 70.0 and bin_valid_cc >= 1 else "WARN"

            # ---- 维度 3：多底色反白与对比度测试（Surface Polarity + WCAG/APCA）----
            # 提取徽标主前景色：若为外部实底徽标（经 Otsu 去背景），优先以去背景后的真实前景掩码提取主色，避免被白底像素稀释
            inv_arr = np.asarray(logo_inv_rgba, dtype=np.uint8)
            inv_fg_mask = inv_arr[..., 3] > 64
            fg_sample_mask = (inv_fg_mask & alpha_mask) if (custom_logo_path is not None and np.any(inv_fg_mask & alpha_mask)) else alpha_mask
            fg_pixels = rgba_arr[fg_sample_mask][:, :3] if np.any(fg_sample_mask) else np.array([_parse_hex(accent)], dtype=np.uint8)
            med_rgb = tuple(int(round(c)) for c in np.median(fg_pixels, axis=0))
            logo_fg_hex = f"#{med_rgb[0]:02X}{med_rgb[1]:02X}{med_rgb[2]:02X}"
            inv_fg_hex = "#F7F5F0"

            surf_specs = [
                ("浅色品牌底", bg_light, logo_fg_hex, logo_rgba),
                ("深色墨底", bg_dark, inv_fg_hex, logo_inv_rgba),
                ("品牌主色底", accent, inv_fg_hex, logo_inv_rgba),
            ]
            pol_canvas = Image.new("RGB", (660, 220), _parse_hex(surf_light))
            surf_metrics: list[dict[str, Any]] = []
            for idx_s, (s_name, s_bg, s_fg, s_logo) in enumerate(surf_specs):
                wcag_r = round(contrast_ratio(_parse_hex(s_fg), _parse_hex(s_bg)), 2)
                apca_lc = round(abs(apca_contrast(s_fg, s_bg)), 1)
                surf_metrics.append({
                    "surface": s_name,
                    "bg_hex": s_bg,
                    "fg_hex": s_fg,
                    "wcag_ratio": wcag_r,
                    "apca_lc": apca_lc,
                })
                panel = Image.new("RGBA", (200, 200), (*_parse_hex(s_bg), 255))
                thumb_l = s_logo.resize((136, 136), Image.Resampling.LANCZOS)
                panel.alpha_composite(thumb_l, (32, 32))
                pol_canvas.paste(panel.convert("RGB"), (15 + idx_s * 215, 10))
            pol_img_path = work_dir / "dim3_polarity.png"
            pol_canvas.save(pol_img_path, format="PNG")
            # 同时校验反白徽标的有效透明镂空率（排除退化成实心白块的假通过）
            inv_opaque_ratio = float(np.mean(inv_arr[..., 3] > 64))
            inv_shape_ok = 0.04 <= inv_opaque_ratio <= 0.86
            min_wcag = min(m["wcag_ratio"] for m in surf_metrics)
            min_apca = min(m["apca_lc"] for m in surf_metrics)
            dim3_score = int(round(min(100.0, max(35.0, min_wcag * 12.0 + min_apca * 0.4)))) if inv_shape_ok else 35
            dim3_status = "PASS" if (min_wcag >= 3.0 and inv_shape_ok) else "WARN"

            # ---- 维度 4：色觉缺陷 CVD 辨识测试（Protanopia / Deuteranopia / Tritanopia）----
            cvd_modes = (
                ("protanopia", "红盲 Protan"),
                ("deuteranopia", "绿盲 Deutan"),
                ("tritanopia", "蓝黄盲 Tritan"),
            )
            cvd_canvas = Image.new("RGB", (660, 220), _parse_hex(surf_light))
            cvd_draw = ImageDraw.Draw(cvd_canvas)
            cvd_lbl_font = _load_cjk_font(15)
            cvd_deltas: dict[str, float] = {}
            cvd_eval_hex = logo_fg_hex if custom_logo_path is not None else accent
            for idx_c, (cmode, clabel) in enumerate(cvd_modes):
                sim_rgba = _simulate_cvd_rgba_image(rgba_arr, cmode)
                sim_im = Image.fromarray(sim_rgba, mode="RGBA")
                tile = Image.new("RGBA", (200, 178), (*_parse_hex(bg_light), 255))
                tile.alpha_composite(sim_im.resize((136, 136), Image.Resampling.LANCZOS), (32, 21))
                tx = 15 + idx_c * 215
                cvd_canvas.paste(tile.convert("RGB"), (tx, 8))
                cvd_draw.text((tx + 50, 192), clabel, fill=_parse_hex(fg_light), font=cvd_lbl_font)
                sim_hex = simulate_cvd(cvd_eval_hex, cmode)
                cvd_deltas[cmode] = round(delta_e_lab(sim_hex, bg_light), 2)
            cvd_img_path = work_dir / "dim4_cvd.png"
            cvd_canvas.save(cvd_img_path, format="PNG")
            min_cvd_de = min(cvd_deltas.values())
            dim4_score = int(round(min(100.0, max(35.0, min_cvd_de * 2.2))))
            dim4_status = "PASS" if min_cvd_de >= 22.0 else "WARN"

            # ---- 维度 5：灰度激光打印测试（300 DPI Grayscale Print）----
            gray_f = (
                0.2126 * white_arr[..., 0].astype(np.float32)
                + 0.7152 * white_arr[..., 1].astype(np.float32)
                + 0.0722 * white_arr[..., 2].astype(np.float32)
            )
            p95 = float(np.percentile(gray_f, 95))
            p05 = float(np.percentile(gray_f, 5))
            gray_span = round(p95 - p05, 1)
            gray_u8_print = np.clip(np.round(gray_f), 0, 255).astype(np.uint8)
            gray_img_path = work_dir / "dim5_grayscale.png"
            Image.fromarray(gray_u8_print, mode="L").convert("RGB").resize((240, 240), Image.Resampling.LANCZOS).save(gray_img_path, format="PNG")
            dim5_score = int(round(min(100.0, max(25.0, (gray_span / 210.0) * 100.0))))
            dim5_status = "PASS" if gray_span >= 90.0 else "WARN"

            # ---- 维度 6：远距高斯模糊识别测试（σ=2.8px）----
            blurred_arr = cv2.GaussianBlur(white_arr, (0, 0), sigmaX=2.8, sigmaY=2.8)
            sharp_gray = cv2.cvtColor(white_arr, cv2.COLOR_RGB2GRAY).astype(np.float32)
            blur_gray = cv2.cvtColor(blurred_arr, cv2.COLOR_RGB2GRAY).astype(np.float32)
            # 轮廓能量保留率：相对背景 255 的结构中心能量 L2 保留比
            sharp_inv = np.maximum(0.0, 255.0 - sharp_gray)
            blur_inv = np.maximum(0.0, 255.0 - blur_gray)
            sharp_energy = float(np.linalg.norm(sharp_inv)) + 1e-6
            blur_energy = float(np.linalg.norm(blur_inv))
            energy_retention_pct = round(min(100.0, (blur_energy / sharp_energy) * 100.0), 1)
            blur_img_path = work_dir / "dim6_blur.png"
            Image.fromarray(blurred_arr, mode="RGB").resize((240, 240), Image.Resampling.LANCZOS).save(blur_img_path, format="PNG")
            dim6_score = int(round(min(100.0, max(30.0, energy_retention_pct))))
            dim6_status = "PASS" if energy_retention_pct >= 65.0 else "WARN"

            dimensions_report: list[dict[str, Any]] = [
                {
                    "id": "01",
                    "key": "micro_size",
                    "title": "极小缩印测试（16 / 24 / 32 / 64px）",
                    "kpi_label": f"16px 覆盖 {fg_cov_16:.1f}% · 锐利度 {sharp_16:.1f}%",
                    "score": dim1_score,
                    "status": dim1_status,
                    "metrics": {
                        "sizes_px": list(micro_sizes),
                        "fg_coverage_16px_pct": round(fg_cov_16, 2),
                        "sharpness_16px_pct": round(sharp_16, 2),
                    },
                    "preview": micro_img_path,
                },
                {
                    "id": "02",
                    "key": "monochrome_stamp",
                    "title": "单色二值化传真 / 公章（Otsu 1-bit）",
                    "kpi_label": f"连通域保持率 {cc_retention:.1f}%（{bin_valid_cc}/{orig_valid_cc}）",
                    "score": dim2_score,
                    "status": dim2_status,
                    "metrics": {
                        "orig_components": int(orig_valid_cc),
                        "binary_components": int(bin_valid_cc),
                        "component_retention_pct": cc_retention,
                    },
                    "preview": stamp_img_path,
                },
                {
                    "id": "03",
                    "key": "surface_polarity",
                    "title": "多底色反白与对比度（WCAG / APCA）",
                    "kpi_label": f"最低 WCAG {min_wcag:.2f}:1 · APCA Lc {min_apca:.1f}",
                    "score": dim3_score,
                    "status": dim3_status,
                    "metrics": {
                        "min_wcag_ratio": min_wcag,
                        "min_apca_lc": min_apca,
                        "surfaces": surf_metrics,
                    },
                    "preview": pol_img_path,
                },
                {
                    "id": "04",
                    "key": "cvd_simulation",
                    "title": "色觉缺陷 CVD 辨识（红盲 / 绿盲 / 蓝黄盲）",
                    "kpi_label": f"最低对底色差 ΔE {min_cvd_de:.1f}",
                    "score": dim4_score,
                    "status": dim4_status,
                    "metrics": {
                        "min_bg_delta_e": min_cvd_de,
                        "modes_bg_delta_e": cvd_deltas,
                    },
                    "preview": cvd_img_path,
                },
                {
                    "id": "05",
                    "key": "grayscale_print",
                    "title": "灰度激光打印（300 DPI 明度分离）",
                    "kpi_label": f"灰度动态跨度 p95-p05 = {gray_span:.1f}",
                    "score": dim5_score,
                    "status": dim5_status,
                    "metrics": {
                        "p95": round(p95, 2),
                        "p05": round(p05, 2),
                        "dynamic_span": gray_span,
                    },
                    "preview": gray_img_path,
                },
                {
                    "id": "06",
                    "key": "distance_blur",
                    "title": "高斯模糊轮廓模拟（σ=2.8px，非实地视距实测）",
                    "kpi_label": f"轮廓能量保留率 {energy_retention_pct:.1f}%",
                    "score": dim6_score,
                    "status": dim6_status,
                    "metrics": {
                        "sigma_px": 2.8,
                        "energy_retention_pct": energy_retention_pct,
                    },
                    "preview": blur_img_path,
                },
            ]

            overall_score = int(round(sum(d["score"] for d in dimensions_report) / len(dimensions_report)))
            overall_status = "PASS" if all(d["status"] == "PASS" for d in dimensions_report) else (
                "PASS" if overall_score >= 75 else "WARN"
            )

            # 2. 渲染精确 2400×1350 六维压力测试展板 PNG（严格 min-height:0 与 repeat(2, minmax(0, 1fr)) 防裁切）
            pass_bg = build_mode_vars(tokens["light"], is_dark=False)["--pass-bg"]
            pass_fg = build_mode_vars(tokens["light"], is_dark=False)["--pass-fg"]
            warn_bg = build_mode_vars(tokens["light"], is_dark=False)["--warn-bg"]
            warn_fg = build_mode_vars(tokens["light"], is_dark=False)["--warn-fg"]

            cards_markup: list[str] = []
            for d in dimensions_report:
                uri = Path(d["preview"]).resolve().as_uri()
                st_bg = pass_bg if d["status"] == "PASS" else warn_bg
                st_fg = pass_fg if d["status"] == "PASS" else warn_fg
                cards_markup.append(
                    '<div class="s-card">'
                    '  <div class="s-top">'
                    f'    <span class="s-id">{d["id"]}</span>'
                    f'    <span class="s-title">{html.escape(d["title"])}</span>'
                    f'    <span class="s-badge" style="background:{st_bg};color:{st_fg};">{d["status"]} · {d["score"]}</span>'
                    '  </div>'
                    f'  <div class="s-vis"><img src="{html.escape(uri, quote=True)}" alt="{html.escape(d["title"])}"></div>'
                    f'  <div class="s-kpi">{html.escape(d["kpi_label"])}</div>'
                    '</div>'
                )

            header_logo_html = (
                f'<img src="{html.escape(logo_png_path.resolve().as_uri(), quote=True)}" alt="{html.escape(clean_brand)}" '
                'style="width:64px;height:64px;object-fit:contain;display:block;flex-shrink:0;">'
                if custom_logo_path is not None
                else icon_svg_text
            )
            header_source_meta = (
                f"输入徽标: {custom_logo_path.name}"
                if custom_logo_path is not None
                else f"STYLE: {style_key.upper()}"
            )
            board_html = f"""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
*{{box-sizing:border-box;margin:0;padding:0;}}
body{{width:2400px;height:1350px;overflow:hidden;background:{bg_light};color:{fg_light};font-family:{_FONT_STACK_SANS};padding:36px 52px 32px;display:flex;flex-direction:column;justify-content:space-between;}}
.b-head{{flex-shrink:0;display:flex;justify-content:space-between;align-items:center;padding-bottom:18px;border-bottom:2px solid {accent_soft};}}
.b-brand{{display:flex;align-items:center;gap:20px;}}
.b-brand svg{{width:64px;height:64px;display:block;flex-shrink:0;}}
.b-brand h1{{font-family:{_FONT_STACK_SERIF};font-size:40px;line-height:1.12;color:{fg_light};}}
.b-brand p{{font-size:16px;letter-spacing:0.12em;color:{accent};font-weight:700;margin-top:6px;}}
.b-meta{{display:flex;align-items:center;gap:14px;}}
.b-pill{{font-size:18px;font-weight:800;padding:8px 18px;border-radius:999px;background:{accent};color:#FFFFFF;}}
.b-grid{{flex:1;min-height:0;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));grid-template-rows:repeat(2,minmax(0,1fr));gap:22px;padding:22px 0 18px;}}
.s-card{{min-height:0;background:{surf_light};border:1px solid {accent_soft};border-radius:18px;overflow:hidden;display:flex;flex-direction:column;box-shadow:0 8px 24px rgba(0,0,0,0.05);}}
.s-top{{flex-shrink:0;padding:14px 18px 12px;display:flex;align-items:center;gap:10px;border-bottom:1px solid {accent_soft};}}
.s-id{{font-family:{_FONT_STACK_MONO};font-size:13px;font-weight:800;padding:3px 9px;border-radius:999px;background:{accent};color:#FFFFFF;flex-shrink:0;}}
.s-title{{font-size:18px;font-weight:700;color:{fg_light};flex:1;min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.s-badge{{font-family:{_FONT_STACK_MONO};font-size:13px;font-weight:800;padding:4px 10px;border-radius:999px;flex-shrink:0;}}
.s-vis{{flex:1;min-height:0;overflow:hidden;display:flex;align-items:center;justify-content:center;padding:14px 18px;background:{bg_light};}}
.s-vis img{{max-width:100%;max-height:100%;object-fit:contain;display:block;border-radius:10px;}}
.s-kpi{{flex-shrink:0;padding:11px 18px;font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:600;color:{fg_sec};border-top:1px solid {accent_soft};background:{surf_light};white-space:nowrap;overflow:hidden;text-overflow:ellipsis;}}
.b-foot{{flex-shrink:0;display:flex;justify-content:space-between;font-size:15px;color:{fg_sec};padding-top:12px;border-top:1px solid {accent_soft};}}
</style></head><body>
<div class="b-head">
  <div class="b-brand">{header_logo_html}<div><h1>{html.escape(clean_brand)} · 徽标 6 维极限可读性压力测试卡</h1><p>{html.escape(clean_sub)} · {html.escape(header_source_meta)} · OKLCH: {html.escape(pal_key)}</p></div></div>
  <div class="b-meta"><span class="b-pill">综合评分 {overall_score}/100 · {overall_status}</span></div>
</div>
<div class="b-grid">{"".join(cards_markup)}</div>
<div class="b-foot"><span>6-Dimension Extreme Legibility Stress Test (Micro / 1-bit / Polarity / CVD / Grayscale / Blur σ=2.8px)</span><span>yf-design Brand Stress Test Board (2400×1350)</span></div>
</body></html>"""

            board_html_path = work_dir / "stress_board.html"
            board_html_path.write_text(board_html, encoding="utf-8")
            stress_png_path = out_root / "brand_stress_test.png"
            page.set_viewport_size({"width": 2400, "height": 1350})
            page.goto(board_html_path.resolve().as_uri(), wait_until="load")
            page.screenshot(path=str(stress_png_path))
        finally:
            page.close()
            ctx.close()

    with Image.open(stress_png_path) as bim:
        bw, bh = bim.size

    # 3. 写出 Figma/Penpot Tokens Studio 交换包
    tokens_payload = _build_figma_penpot_tokens(clean_brand, pal_key, theme)
    tokens_path = out_root / "figma_penpot_tokens.json"
    tokens_path.write_text(json.dumps(tokens_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 清理中间目录，仅保留正式产物
    shutil.rmtree(work_dir, ignore_errors=True)

    dims_clean = [
        {k: v for k, v in d.items() if k != "preview"}
        for d in dimensions_report
    ]
    report_path = out_root / "stress_test_report.json"
    result: dict[str, Any] = {
        "ok": True,
        "brand": clean_brand,
        "subtitle": clean_sub,
        "style": style_key,
        "palette": pal_key,
        "logo_source": logo_source,
        "logo_input_path": logo_input_path,
        "overall_score": overall_score,
        "overall_status": overall_status,
        "dimensions": dims_clean,
        "stress_test_png": str(stress_png_path),
        "image_size": [int(bw), int(bh)],
        "report_json": str(report_path),
        "figma_penpot_tokens": str(tokens_path),
    }
    report_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result
