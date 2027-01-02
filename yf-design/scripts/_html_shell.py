"""yf-design v5.54.0 Pillar 4: Shared HTML/TeX utilities for offline academic & audit reports.

Pure Python standard library (MIT license), zero heavy top-level imports.
"""
from __future__ import annotations

import html as _html
import re
from typing import Any

LATEX_ESCAPE_MAP: dict[str, str] = {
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
LATEX_ESCAPE_RE = re.compile("|".join(re.escape(k) for k in LATEX_ESCAPE_MAP))
INLINE_MATH_SPLIT_RE = re.compile(r"(\$[^$\n]+\$)")
BARE_TEX_MACRO_RE = re.compile(
    r"(\\[A-Za-z]+(?:\{[^{}]*\})?|[A-Za-z]_[A-Za-z0-9]+|[A-Za-z]_\{[^{}]+\})"
)
_PATH_SPLIT_RE = re.compile(r"[\\/]+")


def escape_tex(text: Any) -> str:
    """Escape prose for LaTeX in a single regex pass without double-escaping."""
    s = str(text if text is not None else "")
    return LATEX_ESCAPE_RE.sub(lambda m: LATEX_ESCAPE_MAP[m.group(0)], s)


def escape_tex_preserving_math(text: Any) -> str:
    """Escape prose for LaTeX while preserving $...$ inline math and bare math tokens."""
    s = str(text if text is not None else "").strip()
    parts = INLINE_MATH_SPLIT_RE.split(s)
    out: list[str] = []
    for idx, part in enumerate(parts):
        if not part:
            continue
        if idx % 2 == 1:
            out.append(part)
        else:
            pos = 0
            for m in BARE_TEX_MACRO_RE.finditer(part):
                if m.start() > pos:
                    out.append(escape_tex(part[pos : m.start()]))
                out.append(f"${m.group(0)}$")
                pos = m.end()
            if pos < len(part):
                out.append(escape_tex(part[pos:]))
    return "".join(out)


def clean_source_display(raw_source: Any) -> str:
    """Strip Windows/POSIX directory prefixes down to a clean display filename."""
    s = str(raw_source if raw_source is not None else "").strip()
    if not s:
        return "input"
    if "\\" in s or "/" in s:
        parts = [p for p in _PATH_SPLIT_RE.split(s) if p]
        if parts:
            return parts[-1]
    return s


def render_metric_cards_html(
    cards: list[dict[str, Any]],
    *,
    aria_label: str = "Summary metrics",
) -> str:
    """Render an accessible tabular-nums KPI card grid."""
    items: list[str] = []
    for card in cards:
        label = _html.escape(str(card.get("label", "")))
        value = _html.escape(str(card.get("value", "")))
        sub_raw = card.get("sub", card.get("subtitle", ""))
        sub_html = (
            f'<div class="kpi-sub">{_html.escape(str(sub_raw))}</div>'
            if sub_raw is not None and str(sub_raw) != ""
            else ""
        )
        items.append(
            '<div class="kpi-card">'
            f'<div class="kpi-label">{label}</div>'
            f'<div class="kpi-value">{value}</div>'
            f"{sub_html}"
            "</div>"
        )
    return (
        f'<section class="kpi-grid" aria-label="{_html.escape(aria_label)}">'
        f"{''.join(items)}"
        "</section>"
    )


def render_report_header_html(
    title: str,
    subtitle: str,
    *,
    badge: str = "",
    include_theme_toggle: bool = True,
) -> str:
    """Render a reusable accessible report header with optional badge and theme toggle."""
    toggle_html = (
        '<button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">Dark mode</button>'
        if include_theme_toggle
        else ""
    )
    badge_html = f"<div>{badge}</div>" if badge else ""
    actions_html = (
        f'<div class="report-header-actions">{badge_html}{toggle_html}</div>'
        if (badge_html or toggle_html)
        else ""
    )
    return (
        '<section class="report-header">'
        '<div class="report-title-wrap">'
        f'<h1 class="report-title">{_html.escape(str(title))}</h1>'
        f'<p class="report-meta">{_html.escape(str(subtitle))}</p>'
        "</div>"
        f"{actions_html}"
        "</section>"
    )


SHARED_REPORT_CSS: str = """
.report-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  padding: 28px 0 20px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}
.report-title-wrap { min-width: 0; flex: 1 1 260px; }
.report-header-actions { display: flex; align-items: center; gap: 10px; }
.report-title { font-size: var(--text-fluid-2xl); margin: 4px 0 8px; color: var(--fg); line-height: 1.25; }
.report-meta { margin: 0; color: var(--fg-muted); font-size: 0.875rem; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
  margin-bottom: 28px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px;
  min-width: 0;
}
.kpi-label { font-size: 0.8125rem; font-weight: 600; color: var(--fg-sec); margin-bottom: 6px; }
.kpi-value {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 1.375rem;
  font-weight: 700;
  color: var(--fg);
  line-height: 1.2;
}
.kpi-sub { font-size: 0.8125rem; color: var(--fg-muted); margin-top: 4px; }
.section-block { margin-bottom: 28px; }
.section-heading { font-size: var(--text-fluid-xl); margin: 0 0 12px; color: var(--fg); }
.empty-state {
  background: var(--pass-bg);
  color: var(--pass-fg);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  font-weight: 600;
}
td, th { color: var(--fg); }
.mono-cell { font-family: var(--font-mono); font-size: 0.8125rem; }
.num-cell { font-variant-numeric: tabular-nums; text-align: right; white-space: nowrap; }
.cell-nowrap { white-space: nowrap; }
"""
