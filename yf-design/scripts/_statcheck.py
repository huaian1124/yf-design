"""yf-design v5.45.0: Pure-Python `statcheck` Statistical Reporting Consistency Auditor.

Scans .pdf, .docx, .tex, .md, and .txt manuscripts for APA and medical NHST reports
(t, F, chi2/X^2/χ², r, z with degrees of freedom and reported p-values), recomputes
exact p-values via ``scipy.stats``, accounts for rounding intervals, and classifies:
- ``STAT003-IMPOSSIBLE-VALUE`` (error): impossible p, r, df, F, or chi2 values
- ``STAT002-DECISION-ERROR`` (error): inconsistency flipping significance across alpha
- ``STAT001-INCONSISTENT`` (warning): deviates beyond rounding without flipping decision

Emits structured JSON, offline dual-mode accessible HTML (passing ``ui_audit.audit_file``
with 0 errors), and OASIS SARIF 2.1.0 via ``_diagnostics.write_sarif_log``.
Zero new third-party dependencies.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import html as _html
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, import_pymupdf, write_json
import _diagnostics

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".tex", ".md", ".txt"})

# Normalize Unicode dashes/minus signs and LaTeX formatting tokens before regex extraction.
_MINUS_TRANS = str.maketrans({
    "\u2212": "-",  # Unicode minus sign
    "\u2013": "-",  # en dash
    "\u2014": "-",  # em dash
    "\u00a0": " ",  # non-breaking space
    "\u2009": " ",  # thin space
    "\u202f": " ",  # narrow no-break space
})

_OP_NORM = {
    "=": "=",
    "<": "<",
    ">": ">",
    "<=": "<=",
    ">=": ">=",
    "≤": "<=",
    "≥": ">=",
    r"\le": "<=",
    r"\leq": "<=",
    r"\ge": ">=",
    r"\geq": ">=",
}

_NUM_PAT = r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?"
_OP_PAT = r"(?:<=|>=|\\leq?|\\geq?|[=<>≤≥])"
_P_SEP_PAT = r"[\s,;]*?(?:and\s+)?"
_P_PART_PAT = rf"[pP]\s*(?P<p_op>{_OP_PAT})\s*(?P<p_val>{_NUM_PAT})"

# Pre-compiled patterns for APA / medical NHST reports.
_NHST_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "F",
        re.compile(
            rf"(?<![A-Za-z0-9_])F\s*\(\s*(?P<df1>{_NUM_PAT})\s*[,;]\s*(?P<df2>{_NUM_PAT})\s*\)\s*"
            rf"=\s*(?P<stat>{_NUM_PAT}){_P_SEP_PAT}{_P_PART_PAT}",
        ),
    ),
    (
        "t",
        re.compile(
            rf"(?<![A-Za-z0-9_])t\s*\(\s*(?P<df1>{_NUM_PAT})\s*\)\s*"
            rf"=\s*(?P<stat>{_NUM_PAT}){_P_SEP_PAT}{_P_PART_PAT}",
        ),
    ),
    (
        "chi2",
        re.compile(
            rf"(?<![A-Za-z0-9_])(?:\\chi\^2|\\chi\^\{{\s*2\s*\}}|chi2|χ²|X\^2|X²)\s*"
            rf"\(\s*(?P<df1>{_NUM_PAT})(?:\s*[,;]\s*[nN]\s*=\s*(?P<sample_n>\d+))?\s*\)\s*"
            rf"=\s*(?P<stat>{_NUM_PAT}){_P_SEP_PAT}{_P_PART_PAT}",
        ),
    ),
    (
        "r",
        re.compile(
            rf"(?<![A-Za-z0-9_])r\s*\(\s*(?P<df1>{_NUM_PAT})\s*\)\s*"
            rf"=\s*(?P<stat>{_NUM_PAT}){_P_SEP_PAT}{_P_PART_PAT}",
        ),
    ),
    (
        "z",
        re.compile(
            rf"(?<![A-Za-z0-9_])[zZ]\s*=\s*(?P<stat>{_NUM_PAT}){_P_SEP_PAT}{_P_PART_PAT}",
        ),
    ),
)

_LATEX_INLINE_CLEAN_RE = re.compile(r"(?:\\[,;:!]|\\text(?:rm)?\{[^}]*\}|\$)")
_LINE_BREAK_NORMALIZE_RE = re.compile(r"\r\n?|\u2028|\u2029")
_EPS = 1e-12


def _normalize_text(text: str) -> str:
    """Normalize line endings, Unicode minus signs, and inline LaTeX spacing."""
    cleaned = _LINE_BREAK_NORMALIZE_RE.sub("\n", text or "")
    cleaned = cleaned.translate(_MINUS_TRANS)
    cleaned = cleaned.replace("χ^2", "χ²").replace("X^{2}", "X^2")
    cleaned = cleaned.replace("^{2}", "^2")
    # Preserve line counts by removing only inline math delimiters / spacing commands.
    cleaned = _LATEX_INLINE_CLEAN_RE.sub(" ", cleaned)
    return cleaned


def _parse_float(raw: str) -> float:
    """Parse numeric string supporting optional leading zero such as '.04'."""
    token = raw.strip()
    if token.startswith("."):
        token = "0" + token
    elif token.startswith("-."):
        token = "-0" + token[1:]
    elif token.startswith("+."):
        token = "+0" + token[1:]
    return float(token)


def _decimal_places(raw: str) -> int:
    """Count fractional decimal digits in a reported numeric string."""
    token = raw.strip().lstrip("+-")
    if "e" in token or "E" in token:
        base, _, exp_s = token.lower().partition("e")
        exp = int(exp_s)
        frac_len = len(base.partition(".")[2])
        return max(0, frac_len - exp)
    if "." in token:
        return len(token.partition(".")[2])
    return 0


def _line_of_offset(text: str, offset: int) -> int:
    """Return 1-based line number for a character offset in text."""
    return text.count("\n", 0, offset) + 1


def extract_text_from_file(path: Path) -> str:
    """Extract plain text from .pdf, .docx, .tex, .md, or .txt files.

    Raises ``ValueError`` if the file does not exist or has an unsupported suffix.
    """
    target = Path(path)
    if not target.is_file():
        raise ValueError(f"File not found: {target}")
    ext = target.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        supported = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise ValueError(f"Unsupported file extension {ext!r}; supported: {supported}")

    if ext == ".pdf":
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(target))
        try:
            pages = [page.get_text("text") or "" for page in doc]
        finally:
            doc.close()
        return "\n".join(pages)

    if ext == ".docx":
        from docx import Document

        doc = Document(str(target))
        chunks: list[str] = [p.text for p in doc.paragraphs if p.text]
        for table in doc.tables:
            for row in table.rows:
                row_text = " ".join(cell.text.strip() for cell in row.cells if cell.text.strip())
                if row_text:
                    chunks.append(row_text)
        return "\n".join(chunks)

    return target.read_text(encoding="utf-8", errors="replace")


def extract_nhst_results(text: str) -> list[dict[str, Any]]:
    """Extract APA and medical NHST statistical test reports from free text."""
    normalized = _normalize_text(text)
    matches: list[tuple[int, dict[str, Any]]] = []
    seen_spans: list[tuple[int, int]] = []

    for stat_type, pattern in _NHST_PATTERNS:
        for m in pattern.finditer(normalized):
            start, end = m.span()
            if any(not (end <= s or start >= e) for s, e in seen_spans):
                continue
            seen_spans.append((start, end))

            stat_str = m.group("stat").strip()
            p_str = m.group("p_val").strip()
            raw_op = m.group("p_op").strip()
            p_op = _OP_NORM.get(raw_op, raw_op)

            df1_val: float | None = None
            df2_val: float | None = None
            sample_n: int | None = None

            if "df1" in m.groupdict() and m.group("df1") is not None:
                df1_val = _parse_float(m.group("df1"))
            if "df2" in m.groupdict() and m.group("df2") is not None:
                df2_val = _parse_float(m.group("df2"))
            if "sample_n" in m.groupdict() and m.group("sample_n") is not None:
                sample_n = int(m.group("sample_n"))

            matches.append(
                (
                    start,
                    {
                        "stat_type": stat_type,
                        "stat_val": _parse_float(stat_str),
                        "stat_str": stat_str,
                        "stat_decimals": _decimal_places(stat_str),
                        "df1": df1_val,
                        "df2": df2_val,
                        "sample_n": sample_n,
                        "p_op": p_op,
                        "reported_p": _parse_float(p_str),
                        "p_str": p_str,
                        "p_decimals": _decimal_places(p_str),
                        "line": _line_of_offset(normalized, start),
                        "raw": " ".join(m.group(0).split()),
                    },
                )
            )

    matches.sort(key=lambda item: item[0])
    return [item[1] for item in matches]


def recompute_p_value(
    stat_type: str,
    stat_val: float,
    df1: float | None,
    df2: float | None = None,
    *,
    one_tailed: bool = False,
) -> float:
    """Recompute exact p-value using ``scipy.stats``."""
    from scipy import stats

    st = str(stat_type).strip()
    if st == "t":
        if df1 is None or df1 <= 0:
            raise ValueError(f"t-test requires df1 > 0, got {df1!r}")
        p = float(stats.t.sf(abs(stat_val), df1))
        return p if one_tailed else min(1.0, 2.0 * p)

    if st == "F":
        if df1 is None or df1 <= 0 or df2 is None or df2 <= 0:
            raise ValueError(f"F-test requires df1 > 0 and df2 > 0, got df1={df1!r}, df2={df2!r}")
        if stat_val < 0:
            raise ValueError(f"F-test statistic must be >= 0, got {stat_val!r}")
        return float(stats.f.sf(stat_val, df1, df2))

    if st == "chi2":
        if df1 is None or df1 <= 0:
            raise ValueError(f"chi2-test requires df1 > 0, got {df1!r}")
        if stat_val < 0:
            raise ValueError(f"chi2-test statistic must be >= 0, got {stat_val!r}")
        return float(stats.chi2.sf(stat_val, df1))

    if st == "r":
        if df1 is None or df1 <= 0:
            raise ValueError(f"r-test requires df1 > 0, got {df1!r}")
        if abs(stat_val) > 1.0:
            raise ValueError(f"Pearson r must satisfy |r| <= 1, got {stat_val!r}")
        if abs(stat_val) == 1.0:
            return 0.0
        t_equiv = stat_val * math.sqrt(df1 / (1.0 - stat_val * stat_val))
        p = float(stats.t.sf(abs(t_equiv), df1))
        return p if one_tailed else min(1.0, 2.0 * p)

    if st == "z":
        p = float(stats.norm.sf(abs(stat_val)))
        return p if one_tailed else min(1.0, 2.0 * p)

    raise ValueError(f"Unsupported stat_type: {stat_type!r}")


def _check_impossible_reasons(entry: dict[str, Any]) -> list[str]:
    """Identify mathematically impossible values in a reported NHST entry."""
    reasons: list[str] = []
    st = entry["stat_type"]
    stat_val = float(entry["stat_val"])
    df1 = entry["df1"]
    df2 = entry["df2"]
    p_op = entry["p_op"]
    rep_p = float(entry["reported_p"])

    if rep_p < 0.0:
        reasons.append(f"p < 0 ({rep_p})")
    elif rep_p > 1.0:
        reasons.append(f"p > 1 ({rep_p})")
    elif p_op == "=" and rep_p == 0.0:
        reasons.append("p = 0.000 is impossible for continuous test statistics")

    if st == "r" and abs(stat_val) > 1.0:
        reasons.append(f"|r| > 1 ({stat_val})")
    if st == "F" and stat_val < 0.0:
        reasons.append(f"F < 0 ({stat_val})")
    if st == "chi2" and stat_val < 0.0:
        reasons.append(f"chi2 < 0 ({stat_val})")

    if st in ("t", "chi2", "r") and (df1 is None or df1 <= 0.0):
        reasons.append(f"df <= 0 ({df1})")
    if st == "F":
        if df1 is None or df1 <= 0.0:
            reasons.append(f"df1 <= 0 ({df1})")
        if df2 is None or df2 <= 0.0:
            reasons.append(f"df2 <= 0 ({df2})")

    return reasons


def _p_interval_from_rounding(
    stat_type: str,
    stat_val: float,
    stat_decimals: int,
    df1: float | None,
    df2: float | None,
    *,
    one_tailed: bool,
) -> tuple[float, float]:
    """Compute possible exact p-value interval [p_low, p_high] from stat rounding."""
    half = 0.5 * (10.0 ** (-stat_decimals))
    s_lo = stat_val - half
    s_hi = stat_val + half

    if stat_type in ("F", "chi2"):
        s_lo = max(0.0, s_lo)
        s_hi = max(0.0, s_hi)
    elif stat_type == "r":
        s_lo = max(-1.0, s_lo)
        s_hi = min(1.0, s_hi)

    p1 = recompute_p_value(stat_type, s_lo, df1, df2, one_tailed=one_tailed)
    p2 = recompute_p_value(stat_type, s_hi, df1, df2, one_tailed=one_tailed)
    p_low = min(p1, p2)
    p_high = max(p1, p2)

    if stat_type in ("t", "r", "z") and s_lo <= 0.0 <= s_hi:
        p_high = 1.0

    return p_low, p_high


def _is_consistent_with_rounding(
    p_op: str,
    reported_p: float,
    p_decimals: int,
    p_low: float,
    p_high: float,
) -> bool:
    """Return True if the reported p statement is consistent with [p_low, p_high]."""
    half_p = 0.5 * (10.0 ** (-p_decimals))
    if p_op == "=":
        rep_lo = max(0.0, reported_p - half_p)
        rep_hi = min(1.0, reported_p + half_p)
        return not (p_high < rep_lo - _EPS or p_low > rep_hi + _EPS)
    if p_op == "<":
        return p_low < reported_p + _EPS
    if p_op == "<=":
        return p_low <= reported_p + _EPS
    if p_op == ">":
        return p_high > reported_p - _EPS
    if p_op == ">=":
        return p_high >= reported_p - _EPS
    return False


def _reported_is_significant(p_op: str, reported_p: float, alpha: float) -> bool | None:
    """Infer reported significance decision at threshold ``alpha``."""
    if p_op in ("<", "<="):
        return True if reported_p <= alpha + _EPS else None
    if p_op == "=":
        return reported_p < alpha
    if p_op in (">", ">="):
        return False if reported_p >= alpha - _EPS else None
    return None


def _render_html_report(report: dict[str, Any]) -> str:
    """Render an offline dual-mode accessible HTML report passing ui_audit with 0 errors."""
    from _ui_kit._core import _THEME_TOGGLE_JS, _resolve_dual_theme, _shared_base_css

    bundle = _resolve_dual_theme(palette_name="warm-editorial")
    base_css = _shared_base_css(bundle)

    page_css = """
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
.mono-cell { font-family: var(--font-mono); font-size: 0.8125rem; }
"""

    src_name = _html.escape(str(report.get("source", "input")))
    now_str = _html.escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    ok = bool(report.get("ok", True))
    status_badge = (
        '<span class="badge badge-pass">PASS</span>'
        if ok
        else '<span class="badge badge-fail">FAIL</span>'
    )
    alpha_val = report.get("alpha", 0.05)
    tailed = "one-tailed" if report.get("one_tailed") else "two-tailed"

    rows_html: list[str] = []
    for item in report.get("results", []):
        st_cls = item.get("status", "consistent")
        if st_cls == "consistent":
            badge = '<span class="badge badge-pass">Consistent</span>'
        elif st_cls == "inconsistent":
            badge = '<span class="badge badge-warn">STAT001</span>'
        elif st_cls == "decision_error":
            badge = '<span class="badge badge-fail">STAT002</span>'
        else:
            badge = '<span class="badge badge-fail">STAT003</span>'

        comp_p = item.get("recomputed_p")
        comp_str = f"{comp_p:.6f}" if isinstance(comp_p, (int, float)) else "N/A"
        rep_str = f"{item.get('p_op', '=')} {item.get('p_str', '')}"
        rows_html.append(
            "<tr>"
            f'<td class="num-cell">{int(item.get("line", 0))}</td>'
            f'<td class="mono-cell">{_html.escape(str(item.get("raw", "")))}</td>'
            f'<td class="mono-cell">{_html.escape(rep_str)}</td>'
            f'<td class="mono-cell">{_html.escape(comp_str)}</td>'
            f'<td class="cell-nowrap">{badge}</td>'
            "</tr>"
        )

    table_body = (
        "\n".join(rows_html)
        if rows_html
        else '<tr><td colspan="5">No NHST statistical results detected.</td></tr>'
    )

    findings = report.get("findings") or []
    if findings:
        f_items = []
        for f in findings:
            sev = f.get("severity", "info")
            sev_badge = (
                '<span class="badge badge-fail">ERROR</span>'
                if sev == "error"
                else '<span class="badge badge-warn">WARNING</span>'
            )
            f_items.append(
                f"<tr>"
                f'<td class="cell-nowrap">{sev_badge}</td>'
                f'<td class="mono-cell">{_html.escape(str(f.get("code", "")))}</td>'
                f'<td class="num-cell">{int(f.get("line") or 0)}</td>'
                f'<td>{_html.escape(str(f.get("message", "")))}</td>'
                f"</tr>"
            )
        findings_section = (
            '<div class="table-wrap"><table class="table-compact">'
            "<thead><tr><th>Severity</th><th>Code</th><th>Line</th><th>Detail</th></tr></thead>"
            f"<tbody>{''.join(f_items)}</tbody></table></div>"
        )
    else:
        findings_section = '<div class="empty-state">All extracted statistical tests are consistent.</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Statistical Consistency Report — {src_name}</title>
  <style>
{base_css}
{page_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand-link" href="#top">
        <span class="brand-mark" aria-hidden="true">S</span>
        <span>yf-design statcheck</span>
      </a>
      <button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">Dark mode</button>
    </div>
  </header>

  <main id="top" class="container">
    <section class="report-header">
      <div class="report-title-wrap">
        <span class="eyebrow">NHST Reporting Consistency Audit</span>
        <h1 class="report-title">{src_name}</h1>
        <p class="report-meta">alpha = {alpha_val} · {tailed} · Generated {now_str}</p>
      </div>
      <div>{status_badge}</div>
    </section>

    <section class="kpi-grid" aria-label="Summary metrics">
      <div class="kpi-card">
        <div class="kpi-label">Extracted Tests</div>
        <div class="kpi-value">{int(report.get("total_extracted", 0))}</div>
        <div class="kpi-sub">t, F, chi2, r, z</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Consistent</div>
        <div class="kpi-value">{int(report.get("consistent_count", 0))}</div>
        <div class="kpi-sub">Within rounding</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">STAT001 Warnings</div>
        <div class="kpi-value">{int(report.get("inconsistent_count", 0))}</div>
        <div class="kpi-sub">No decision flip</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">STAT002 Errors</div>
        <div class="kpi-value">{int(report.get("decision_error_count", 0))}</div>
        <div class="kpi-sub">Decision flipped</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">STAT003 Errors</div>
        <div class="kpi-value">{int(report.get("impossible_count", 0))}</div>
        <div class="kpi-sub">Impossible values</div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="findings-heading">
      <h2 id="findings-heading" class="section-heading">Audit Findings</h2>
      {findings_section}
    </section>

    <section class="section-block" aria-labelledby="results-heading">
      <h2 id="results-heading" class="section-heading">Extracted Statistical Tests</h2>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>Line</th>
              <th>Reported Text</th>
              <th>Reported p</th>
              <th>Recomputed p</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {table_body}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="container" style="padding: 20px 0 36px; color: var(--fg-muted); font-size: 0.8125rem;">
    Generated by yf-design v5.45.0 statcheck auditor (MIT).
  </footer>

  <script>
{_THEME_TOGGLE_JS}
  </script>
</body>
</html>
"""


def audit_statistical_reporting(
    source: Path | str,
    *,
    alpha: float = 0.05,
    one_tailed: bool = False,
    html_out: Path | str | None = None,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """Audit statistical reporting consistency from a file path or raw text string."""
    if isinstance(source, Path):
        text = extract_text_from_file(source)
        source_label = str(source)
    elif isinstance(source, str) and Path(source).is_file():
        text = extract_text_from_file(Path(source))
        source_label = source
    else:
        text = str(source)
        source_label = "<text>"

    extracted = extract_nhst_results(text)
    results: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    consistent_count = 0
    inconsistent_count = 0
    decision_error_count = 0
    impossible_count = 0

    for entry in extracted:
        record = dict(entry)
        impossible_reasons = _check_impossible_reasons(entry)
        if impossible_reasons:
            reason_str = "; ".join(impossible_reasons)
            record["recomputed_p"] = None
            record["p_low"] = None
            record["p_high"] = None
            record["status"] = "impossible"
            record["consistent"] = False
            impossible_count += 1
            findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "STAT003-IMPOSSIBLE-VALUE",
                        "severity": "error",
                        "file": source_label,
                        "line": entry["line"],
                        "title": "Impossible statistical value reported",
                        "detail": f"{entry['raw']} — {reason_str}",
                        "fix": "Verify degrees of freedom, test statistic sign/bounds, and exact p-value from original output.",
                    },
                    source="statcheck",
                    default_file=source_label,
                )
            )
            results.append(record)
            continue

        comp_p = recompute_p_value(
            entry["stat_type"],
            entry["stat_val"],
            entry["df1"],
            entry["df2"],
            one_tailed=one_tailed,
        )
        p_low, p_high = _p_interval_from_rounding(
            entry["stat_type"],
            entry["stat_val"],
            entry["stat_decimals"],
            entry["df1"],
            entry["df2"],
            one_tailed=one_tailed,
        )
        consistent = _is_consistent_with_rounding(
            entry["p_op"],
            entry["reported_p"],
            entry["p_decimals"],
            p_low,
            p_high,
        )

        record["recomputed_p"] = comp_p
        record["p_low"] = p_low
        record["p_high"] = p_high
        record["consistent"] = consistent

        if consistent:
            record["status"] = "consistent"
            consistent_count += 1
        else:
            rep_sig = _reported_is_significant(entry["p_op"], entry["reported_p"], alpha)
            comp_sig = comp_p < alpha
            if rep_sig is not None and rep_sig != comp_sig:
                record["status"] = "decision_error"
                decision_error_count += 1
                findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "STAT002-DECISION-ERROR",
                            "severity": "error",
                            "file": source_label,
                            "line": entry["line"],
                            "title": "Statistical decision error across alpha threshold",
                            "detail": (
                                f"{entry['raw']} — recomputed p = {comp_p:.6f} "
                                f"(range [{p_low:.6f}, {p_high:.6f}]) flips decision at alpha={alpha}"
                            ),
                            "fix": "Recalculate the test statistic, df, and p-value and update the significance conclusion.",
                        },
                        source="statcheck",
                        default_file=source_label,
                    )
                )
            else:
                record["status"] = "inconsistent"
                inconsistent_count += 1
                findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "STAT001-INCONSISTENT",
                            "severity": "warning",
                            "file": source_label,
                            "line": entry["line"],
                            "title": "Inconsistent reported p-value",
                            "detail": (
                                f"{entry['raw']} — recomputed p = {comp_p:.6f} "
                                f"(range [{p_low:.6f}, {p_high:.6f}]) deviates beyond rounding"
                            ),
                            "fix": "Double-check rounding or transcription of the statistic, degrees of freedom, and p-value.",
                        },
                        source="statcheck",
                        default_file=source_label,
                    )
                )
        results.append(record)

    error_count = decision_error_count + impossible_count
    warning_count = inconsistent_count
    report: dict[str, Any] = {
        "ok": error_count == 0,
        "source": source_label,
        "alpha": alpha,
        "one_tailed": one_tailed,
        "total_extracted": len(results),
        "consistent_count": consistent_count,
        "inconsistent_count": inconsistent_count,
        "decision_error_count": decision_error_count,
        "impossible_count": impossible_count,
        "error_count": error_count,
        "warning_count": warning_count,
        "results": results,
        "findings": findings,
        "html_out": None,
        "sarif_out": None,
    }

    if html_out is not None:
        html_path = Path(html_out).resolve()
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(_render_html_report(report), encoding="utf-8")
        report["html_out"] = str(html_path)

    if sarif_out is not None:
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            findings,
            tool_name="yf-design-statcheck",
            tool_version="5.45.0",
        )
        report["sarif_out"] = str(saved_sarif)

    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit APA/medical NHST statistical reporting consistency.",
    )
    parser.add_argument("file", type=Path, help="Input file (.pdf, .docx, .tex, .md, .txt)")
    parser.add_argument("--alpha", type=float, default=0.05, help="Significance threshold (default: 0.05)")
    parser.add_argument("--one-tailed", action="store_true", help="Recompute one-tailed p-values for t/r/z")
    parser.add_argument("--html", type=Path, default=None, help="Output offline HTML report path")
    parser.add_argument("--sarif", type=Path, default=None, help="Output SARIF 2.1.0 JSON path")
    parser.add_argument("--json", type=Path, default=None, help="Optional output JSON report path")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings as well as errors")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = _build_parser().parse_args(argv)
    report = audit_statistical_reporting(
        args.file,
        alpha=args.alpha,
        one_tailed=args.one_tailed,
        html_out=args.html,
        sarif_out=args.sarif,
    )
    if args.json is not None:
        write_json(args.json, report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.strict and (report["error_count"] > 0 or report["warning_count"] > 0):
        return 1
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
