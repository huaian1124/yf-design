"""yf-design v5.51.0 Pillar 3: Unified Pre-Review 5-Axis Desk-Reject Risk & Readiness Radar Engine.

Fuses five weighted manuscript readiness dimensions (0..100 each) into a single
desk-reject risk assessment (`LOW` >= 80, `MEDIUM` 60..79, `HIGH` < 60):
1. ``statistical_integrity`` (25%): delegates to ``_statcheck``.
2. ``math_and_acronyms`` (20%): lazy-imports ``_math_consistency.audit_math_and_acronyms``
   with a built-in lightweight fallback.
3. ``reporting_checklist`` (20%): delegates to ``_reporting_checklists``.
4. ``effect_size_and_ci_rigor`` (20%): checks reported p-values for nearby effect sizes,
   95% CIs, and sample size declarations (``PRV001-MISSING-EFFECT-OR-CI``,
   ``PRV002-MISSING-SAMPLE-SIZE``).
5. ``manuscript_completeness`` (15%): checks IMRaD structure, data/code availability,
   ethics/COI disclosures, and placeholder leaks (``PRV003-PLACEHOLDER-LEAK``,
   ``PRV004-MISSING-AVAILABILITY``).

Outputs:
- ``prereview_radar.json``
- ``prereview_radar.html`` (zero-CDN dual-mode accessible HTML with pure-SVG 5-axis radar chart)
- Optional OASIS SARIF 2.1.0 log via ``_diagnostics.write_sarif_log``

MIT license. Zero new third-party dependencies.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import html as _html
import importlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, write_json
import _diagnostics
import _reporting_checklists
import _statcheck

VERSION = "5.51.0"
SUPPORTED_EXTENSIONS = frozenset({".md", ".tex", ".docx", ".pdf"})

AXIS_WEIGHTS: dict[str, float] = {
    "statistical_integrity": 0.25,
    "math_and_acronyms": 0.20,
    "reporting_checklist": 0.20,
    "effect_size_and_ci_rigor": 0.20,
    "manuscript_completeness": 0.15,
}

AXIS_LABELS: dict[str, str] = {
    "statistical_integrity": "Statistical Integrity",
    "math_and_acronyms": "Math & Acronyms",
    "reporting_checklist": "Reporting Checklist",
    "effect_size_and_ci_rigor": "Effect Size & CI",
    "manuscript_completeness": "Completeness",
}

_VENUE_PROFILES: dict[str, dict[str, str]] = {
    "nature": {"label": "Nature Portfolio", "recommended_guideline": "tripod-ai"},
    "science": {"label": "Science Family", "recommended_guideline": "strobe"},
    "lancet": {"label": "The Lancet", "recommended_guideline": "consort-2025"},
    "nejm": {"label": "NEJM", "recommended_guideline": "consort-2025"},
    "cell": {"label": "Cell Press", "recommended_guideline": "arrive"},
    "jama": {"label": "JAMA Network", "recommended_guideline": "strobe"},
    "generic": {"label": "Peer-Reviewed Journal", "recommended_guideline": "tripod-ai"},
}

# Common uppercase tokens ignored by the built-in acronym fallback checker.
_COMMON_ACRONYMS = frozenset({
    "AND", "FOR", "NOT", "THE", "WITH", "FROM", "THAT", "THIS", "INTO", "OVER",
    "ALL", "ANY", "ARE", "BUT", "CAN", "HAS", "HAVE", "HOW", "MAY", "NEW",
    "ONE", "OUR", "OUT", "OWN", "PER", "PRE", "SEE", "TWO", "USE", "VIA",
    "WAS", "WHO", "WHY", "YES", "YET", "YOU",
    "DOI", "URL", "URI", "PDF", "HTML", "CSS", "XML", "JSON", "CSV", "TSV",
    "SVG", "PNG", "JPG", "JPEG", "API", "SQL", "HTTP", "HTTPS", "UTF",
    "USA", "USD", "EUR", "GBP", "NHS", "FDA", "EMA", "CDC", "NIH", "NSF",
    "IRB", "IACUC", "DNA", "RNA", "PCR", "COVID", "SARS", "HIV", "AIDS",
    "IMRAD", "TRIPOD", "STROBE", "ARRIVE", "CONSORT", "PRISMA", "SPIRIT",
    "ANOVA", "COI", "TODO", "FIXME", "TBD", "XXX", "IQR", "SEM", "OLS",
    "MAX", "MIN", "AVG", "SUM", "STD", "VAR", "REF", "FIG", "TAB", "EQN",
    "TABLE", "FIGURE", "SECTION", "APPENDIX", "METHODS", "RESULTS",
    "ABSTRACT", "INTRODUCTION", "DISCUSSION", "CONCLUSION", "CONCLUSIONS",
    "REFERENCES", "ACKNOWLEDGMENTS", "ACKNOWLEDGEMENTS", "FUNDING", "ETHICS",
    "TABLE1", "DATA", "CODE", "TRUE", "FALSE", "NONE", "NULL", "LOW",
    "HIGH", "MEDIUM", "PASS", "FAIL", "WARN", "ERROR", "INFO", "NOTE",
})

_P_VALUE_PAT = re.compile(
    r"(?<![A-Za-z0-9_])[pP]\s*(?:<=|>=|\\leq?|\\geq?|[=<>≤≥])\s*(?:0?\.\d+|\d+(?:\.\d+)?[eE][-+]?\d+)"
)
_EFFECT_SIZE_PAT = re.compile(
    r"(?i)(?:"
    r"\bcohen['’]?s?\s*d\b"
    r"|\bhedges['’]?s?\s*g\b"
    r"|\bd\s*=\s*[-+]?\d"
    r"|\bOR\s*[:=]\s*\d"
    r"|\bodds\s+ratio\b"
    r"|\bHR\s*[:=]\s*\d"
    r"|\bhazard\s+ratio\b"
    r"|\bRR\s*[:=]\s*\d"
    r"|\brisk\s+ratio\b"
    r"|\brelative\s+risk\b"
    r"|(?:\\beta|β|\bbeta)\s*[:=]\s*[-+]?\d"
    r"|\bR\^2\b|\bR²\b|\bR\s*\^\s*\{\s*2\s*\}"
    r"|\bAUROC\b|\bAUC\b"
    r"|\beta\^2\b|\bη²\b"
    r"|(?<!\bwithout\s)(?<!\bno\s)\beffect\s+size\s*(?:=|of|:|\()"
    r")"
)
_CI_PAT = re.compile(
    r"(?i)(?:95\s*%\s*(?:ci|cri)|(?:confidence|credible)\s+interval\s*(?:=|of|:|\[|\()|\bci\s*[:=\[])"
)
_SAMPLE_SIZE_PAT = re.compile(
    r"(?i)(?:\b[nN]\s*=\s*\d+|\bsample\s+size\s*(?:=|of|:|\()\s*\d+|\b\d{2,}\s+"
    r"(?:patients|participants|subjects|samples|animals|mice|rats|records|cases|controls|cohort)\b)"
)

_PLACEHOLDER_PAT = re.compile(
    r"(?:\b(?:TODO|FIXME|TBD|XXX)\b|lorem\s+ipsum)",
    re.IGNORECASE,
)
_PLACEHOLDER_CASE_PAT = re.compile(r"(?:\b(?:TODO|FIXME|TBD|XXX)\b|(?i:lorem\s+ipsum))")

_IMRAD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Introduction", re.compile(r"(?i)(?:^|\n)\s*(?:#{1,4}\s*|\\section\*?\{|\d+\.\s*)?(?:introduction|background|引言|背景)\b")),
    ("Methods", re.compile(r"(?i)(?:^|\n)\s*(?:#{1,4}\s*|\\section\*?\{|\d+\.\s*)?(?:methods?|materials?\s+and\s+methods?|methodology|study\s+design|方法|研究方法)\b")),
    ("Results", re.compile(r"(?i)(?:^|\n)\s*(?:#{1,4}\s*|\\section\*?\{|\d+\.\s*)?(?:results?|findings|结果|实验结果)\b")),
    ("Discussion", re.compile(r"(?i)(?:^|\n)\s*(?:#{1,4}\s*|\\section\*?\{|\d+\.\s*)?(?:discussion|conclusions?|讨论|结论)\b")),
)

_DATA_AVAIL_PAT = re.compile(
    r"(?i)(?:\bdata\s+availab|\bdata\s+sharing\b|\bzenodo\b|\bdryad\b|\bfigshare\b|\bgeo\s+accession\b|数据可用性|数据共享)"
)
_CODE_AVAIL_PAT = re.compile(
    r"(?i)(?:\bcode\s+availab|\bsource\s+code\b|\bgithub\.com\b|\bgitlab\.com\b|\bcode\s+repository\b|\brepository\b.*code|代码可用性|开源代码)"
)
_ETHICS_COI_PAT = re.compile(
    r"(?i)(?:\bethics\b|\bethical\s+approval\b|\birb\b|\biacuc\b|\binformed\s+consent\b|"
    r"\bconflict(?:s)?\s+of\s+interest\b|\bcompeting\s+interest(?:s)?\b|\bfunding\b|伦理审批|知情同意|利益冲突|资助)"
)


def _clamp_score(value: float) -> float:
    """Clamp a score to [0.0, 100.0] rounded to 1 decimal place."""
    return round(max(0.0, min(100.0, float(value))), 1)


def _classify_risk(score: float) -> str:
    """Map readiness score (0..100) to desk-reject risk band."""
    if score >= 80.0:
        return "LOW"
    if score >= 60.0:
        return "MEDIUM"
    return "HIGH"


def _make_finding(
    code: str,
    severity: str,
    message: str,
    *,
    file: str,
    line: int | None = None,
    fix: str = "",
    source: str = "prereview-radar",
) -> dict[str, Any]:
    """Create a normalized diagnostic finding compatible with SARIF 2.1.0."""
    raw: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "file": file,
        "message": message,
        "fix": fix,
    }
    if line is not None and line > 0:
        raw["line"] = line
    return _diagnostics.normalize_finding(raw, source=source, default_file=file)


def _audit_statistical_integrity(
    manuscript_path: Path,
    source_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Axis 1 (25%): delegate NHST consistency auditing to ``_statcheck``."""
    stat_report = _statcheck.audit_statistical_reporting(manuscript_path)
    total = int(stat_report.get("total_extracted", 0))
    errors = int(stat_report.get("error_count", 0))
    warnings = int(stat_report.get("warning_count", 0))

    if total == 0:
        score = 85.0
        summary = "No APA/medical NHST test statements detected."
    else:
        score = _clamp_score(100.0 - errors * 35.0 - warnings * 12.0)
        summary = (
            f"{stat_report.get('consistent_count', 0)}/{total} consistent "
            f"({errors} error(s), {warnings} warning(s))."
        )

    findings = [
        _diagnostics.normalize_finding(f, source="statcheck", default_file=source_label)
        for f in (stat_report.get("findings") or [])
    ]
    axis = {
        "name": "statistical_integrity",
        "label": AXIS_LABELS["statistical_integrity"],
        "weight": AXIS_WEIGHTS["statistical_integrity"],
        "score": score,
        "summary": summary,
        "metrics": {
            "total_extracted": total,
            "consistent_count": int(stat_report.get("consistent_count", 0)),
            "error_count": errors,
            "warning_count": warnings,
        },
    }
    return axis, findings


def _fallback_math_and_acronyms(
    text: str,
    source_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Lightweight built-in fallback when ``_math_consistency`` is unavailable."""
    findings: list[dict[str, Any]] = []
    lines = text.splitlines()

    # Check unbalanced inline '$' math delimiters per line (ignore escaped '\$').
    unbalanced_lines = 0
    for idx, line in enumerate(lines, start=1):
        stripped = line.replace(r"\$", "").replace("$$", "")
        if stripped.count("$") % 2 != 0:
            unbalanced_lines += 1
            findings.append(
                _make_finding(
                    "MATH001-UNBALANCED-DELIMITER",
                    "warning",
                    f"Unbalanced inline math delimiter '$' on line {idx}.",
                    file=source_label,
                    line=idx,
                    fix="Ensure every inline '$' delimiter has a matching closing '$'.",
                    source="prereview-math-fallback",
                )
            )

    # Check mismatched LaTeX \begin{env} / \end{env} pairs.
    begins = re.findall(r"\\begin\{([A-Za-z*]+)\}", text)
    ends = re.findall(r"\\end\{([A-Za-z*]+)\}", text)
    env_mismatch = 0
    if len(begins) != len(ends):
        env_mismatch = abs(len(begins) - len(ends))
        findings.append(
            _make_finding(
                "MATH002-ENV-MISMATCH",
                "warning",
                f"Mismatched LaTeX environments: {len(begins)} \\begin vs {len(ends)} \\end.",
                file=source_label,
                fix="Verify every \\begin{...} environment is closed by a matching \\end{...}.",
                source="prereview-math-fallback",
            )
        )

    # Detect potentially undefined uppercase acronyms (3-6 chars).
    seen_acronyms: dict[str, int] = {}
    for idx, line in enumerate(lines, start=1):
        for match in re.finditer(r"\b([A-Z]{3,6})\b", line):
            acr = match.group(1)
            if acr in _COMMON_ACRONYMS:
                continue
            if acr not in seen_acronyms:
                seen_acronyms[acr] = idx

    undefined_acronyms: list[str] = []
    for acr, first_line in sorted(seen_acronyms.items()):
        # Consider defined if introduced as "(ACR)", "ACR (", "ACR:", "ACR =", or "ACR stands for".
        def_pat = re.compile(
            rf"(?:\(\s*{re.escape(acr)}\s*\)|{re.escape(acr)}\s*\(|{re.escape(acr)}\s*[:=]|"
            rf"{re.escape(acr)}\s+(?:stands\s+for|denotes|refers\s+to|represents))"
        )
        if not def_pat.search(text):
            undefined_acronyms.append(acr)
            if len(undefined_acronyms) <= 5:
                findings.append(
                    _make_finding(
                        "ACR001-UNDEFINED-ACRONYM",
                        "info",
                        f"Acronym '{acr}' appears without an obvious first-use definition.",
                        file=source_label,
                        line=first_line,
                        fix=f"Define '{acr}' in parentheses at first mention (e.g., Full Term ({acr})).",
                        source="prereview-math-fallback",
                    )
                )

    penalty = (
        min(60.0, unbalanced_lines * 20.0 + env_mismatch * 20.0)
        + min(40.0, len(undefined_acronyms) * 10.0)
    )
    score = _clamp_score(100.0 - penalty)
    summary = (
        f"Fallback check: {unbalanced_lines} math delimiter issue(s), "
        f"{env_mismatch} env mismatch(es), {len(undefined_acronyms)} undefined acronym(s)."
    )
    axis = {
        "name": "math_and_acronyms",
        "label": AXIS_LABELS["math_and_acronyms"],
        "weight": AXIS_WEIGHTS["math_and_acronyms"],
        "score": score,
        "summary": summary,
        "metrics": {
            "engine": "builtin_fallback",
            "unbalanced_math_lines": unbalanced_lines,
            "env_mismatches": env_mismatch,
            "undefined_acronym_count": len(undefined_acronyms),
            "undefined_acronyms": undefined_acronyms[:10],
        },
    }
    return axis, findings


def _audit_math_and_acronyms(
    manuscript_path: Path,
    text: str,
    source_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Axis 2 (20%): lazy-import ``_math_consistency.audit_math_and_acronyms`` with fallback."""
    try:
        mod = importlib.import_module("_math_consistency")
        fn = getattr(mod, "audit_math_and_acronyms", None)
    except Exception:
        fn = None

    if callable(fn):
        try:
            report = fn(manuscript_path)
            if isinstance(report, dict):
                raw_findings = report.get("findings") or []
                norm_findings = [
                    _diagnostics.normalize_finding(
                        f,
                        source="math-consistency",
                        default_file=source_label,
                    )
                    for f in raw_findings
                ]
                if isinstance(report.get("score"), (int, float)):
                    score = _clamp_score(float(report["score"]))
                else:
                    err_cnt = sum(1 for f in norm_findings if f["severity"] == "error")
                    warn_cnt = sum(1 for f in norm_findings if f["severity"] == "warning")
                    score = _clamp_score(100.0 - err_cnt * 20.0 - warn_cnt * 10.0)
                axis = {
                    "name": "math_and_acronyms",
                    "label": AXIS_LABELS["math_and_acronyms"],
                    "weight": AXIS_WEIGHTS["math_and_acronyms"],
                    "score": score,
                    "summary": str(report.get("summary") or f"{len(norm_findings)} finding(s) via _math_consistency."),
                    "metrics": {
                        "engine": "_math_consistency",
                        "finding_count": len(norm_findings),
                    },
                }
                return axis, norm_findings
        except Exception:
            pass

    return _fallback_math_and_acronyms(text, source_label)


def _audit_reporting_checklist_axis(
    manuscript_path: Path,
    source_label: str,
    guideline: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Axis 3 (20%): delegate reporting guideline coverage to ``_reporting_checklists``."""
    chk_report = _reporting_checklists.audit_reporting_checklist(
        manuscript_path,
        guideline=guideline,
    )
    req_cov = float(chk_report.get("required_coverage_pct", 0.0))
    tot_cov = float(chk_report.get("coverage_pct", 0.0))
    score = _clamp_score(0.7 * req_cov + 0.3 * tot_cov)

    findings: list[dict[str, Any]] = []
    missing_req = [
        item for item in (chk_report.get("items") or [])
        if item.get("required") and not item.get("reported")
    ]
    for item in missing_req:
        findings.append(
            _make_finding(
                f"CHK-{guideline.upper()}-{item.get('id', '0')}",
                "warning",
                f"[{chk_report.get('guideline_title', guideline)}] Missing required item {item.get('id')} ({item.get('section')}): {item.get('item')}",
                file=source_label,
                fix=f"Add reporting details covering {item.get('section')} per {chk_report.get('guideline_title', guideline)}.",
                source="reporting-checklists",
            )
        )

    axis = {
        "name": "reporting_checklist",
        "label": AXIS_LABELS["reporting_checklist"],
        "weight": AXIS_WEIGHTS["reporting_checklist"],
        "score": score,
        "summary": (
            f"{chk_report.get('guideline_title', guideline)}: "
            f"{chk_report.get('required_reported', 0)}/{chk_report.get('required_total', 0)} required "
            f"({req_cov:.1f}%), {chk_report.get('reported_items', 0)}/{chk_report.get('total_items', 0)} total."
        ),
        "metrics": {
            "guideline": chk_report.get("guideline", guideline),
            "guideline_title": chk_report.get("guideline_title", guideline),
            "required_reported": int(chk_report.get("required_reported", 0)),
            "required_total": int(chk_report.get("required_total", 0)),
            "required_coverage_pct": req_cov,
            "coverage_pct": tot_cov,
            "missing_required": int(chk_report.get("missing_required", 0)),
        },
    }
    return axis, findings


def _audit_effect_size_and_ci(
    text: str,
    source_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Axis 4 (20%): check reported p-values for effect sizes, 95% CIs, and sample size."""
    findings: list[dict[str, Any]] = []
    lines = text.splitlines()

    p_matches: list[tuple[int, int, int, str]] = []
    offset = 0
    for idx, line in enumerate(lines, start=1):
        for m in _P_VALUE_PAT.finditer(line):
            p_matches.append((idx, offset + m.start(), offset + m.end(), m.group(0)))
        offset += len(line) + 1

    missing_effect_or_ci = 0
    for line_no, start, end, raw_p in p_matches:
        win_lo = max(0, start - 160)
        win_hi = min(len(text), end + 160)
        window = text[win_lo:win_hi]
        has_effect = bool(_EFFECT_SIZE_PAT.search(window))
        has_ci = bool(_CI_PAT.search(window))
        if not (has_effect and has_ci):
            missing_effect_or_ci += 1
            missing_parts = []
            if not has_effect:
                missing_parts.append("effect size (d/OR/HR/RR/beta/R^2/AUC)")
            if not has_ci:
                missing_parts.append("95% CI")
            findings.append(
                _make_finding(
                    "PRV001-MISSING-EFFECT-OR-CI",
                    "warning",
                    f"Reported '{raw_p}' on line {line_no} lacks nearby {' and '.join(missing_parts)}.",
                    file=source_label,
                    line=line_no,
                    fix="Report an effect size estimate and 95% confidence interval alongside every p-value.",
                )
            )

    has_sample_size = bool(_SAMPLE_SIZE_PAT.search(text))
    if not has_sample_size:
        findings.append(
            _make_finding(
                "PRV002-MISSING-SAMPLE-SIZE",
                "warning",
                "No explicit sample size declaration (e.g., n = ...) detected in manuscript.",
                file=source_label,
                fix="State the exact sample size (n = ...) for each group or analysis cohort.",
            )
        )

    score = 100.0
    if p_matches:
        missing_ratio = missing_effect_or_ci / len(p_matches)
        score -= missing_ratio * 65.0
    if not has_sample_size:
        score -= 35.0
    score = _clamp_score(score)

    if p_matches:
        summary = (
            f"{len(p_matches) - missing_effect_or_ci}/{len(p_matches)} p-values paired with effect size & 95% CI; "
            f"sample size {'present' if has_sample_size else 'missing'}."
        )
    else:
        summary = f"No p-values detected; sample size {'present' if has_sample_size else 'missing'}."

    axis = {
        "name": "effect_size_and_ci_rigor",
        "label": AXIS_LABELS["effect_size_and_ci_rigor"],
        "weight": AXIS_WEIGHTS["effect_size_and_ci_rigor"],
        "score": score,
        "summary": summary,
        "metrics": {
            "p_value_count": len(p_matches),
            "missing_effect_or_ci_count": missing_effect_or_ci,
            "has_sample_size": has_sample_size,
        },
    }
    return axis, findings


def _audit_manuscript_completeness(
    text: str,
    source_label: str,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Axis 5 (15%): check IMRaD structure, data/code availability, ethics/COI, and placeholders."""
    findings: list[dict[str, Any]] = []

    imrad_found: list[str] = []
    imrad_missing: list[str] = []
    for section_name, pat in _IMRAD_PATTERNS:
        if pat.search(text):
            imrad_found.append(section_name)
        else:
            imrad_missing.append(section_name)

    has_data_avail = bool(_DATA_AVAIL_PAT.search(text))
    has_code_avail = bool(_CODE_AVAIL_PAT.search(text))
    has_ethics_coi = bool(_ETHICS_COI_PAT.search(text))

    if not has_data_avail:
        findings.append(
            _make_finding(
                "PRV004-MISSING-AVAILABILITY",
                "warning",
                "Missing Data Availability statement.",
                file=source_label,
                fix="Add a Data Availability section describing repository access or restrictions.",
            )
        )
    if not has_code_avail:
        findings.append(
            _make_finding(
                "PRV004-MISSING-AVAILABILITY",
                "warning",
                "Missing Code Availability statement.",
                file=source_label,
                fix="Add a Code Availability section with repository URL or archived DOI.",
            )
        )
    if not has_ethics_coi:
        findings.append(
            _make_finding(
                "PRV004-MISSING-AVAILABILITY",
                "warning",
                "Missing Ethics approval / Competing Interests / Funding disclosure.",
                file=source_label,
                fix="Add Ethics, Funding, and Competing Interests statements.",
            )
        )

    placeholder_hits: list[dict[str, Any]] = []
    for idx, line in enumerate(text.splitlines(), start=1):
        m = _PLACEHOLDER_CASE_PAT.search(line)
        if m:
            token = m.group(0)
            placeholder_hits.append({"line": idx, "token": token})
            findings.append(
                _make_finding(
                    "PRV003-PLACEHOLDER-LEAK",
                    "error",
                    f"Placeholder marker '{token}' found on line {idx}.",
                    file=source_label,
                    line=idx,
                    fix=f"Replace or remove placeholder '{token}' before submission.",
                )
            )

    score = 100.0
    score -= len(imrad_missing) * 10.0
    if not has_data_avail:
        score -= 15.0
    if not has_code_avail:
        score -= 15.0
    if not has_ethics_coi:
        score -= 15.0
    score -= min(45.0, len(placeholder_hits) * 20.0)
    score = _clamp_score(score)

    summary = (
        f"IMRaD {len(imrad_found)}/4; "
        f"data={'yes' if has_data_avail else 'no'}, "
        f"code={'yes' if has_code_avail else 'no'}, "
        f"ethics/COI={'yes' if has_ethics_coi else 'no'}; "
        f"{len(placeholder_hits)} placeholder leak(s)."
    )
    axis = {
        "name": "manuscript_completeness",
        "label": AXIS_LABELS["manuscript_completeness"],
        "weight": AXIS_WEIGHTS["manuscript_completeness"],
        "score": score,
        "summary": summary,
        "metrics": {
            "imrad_found": imrad_found,
            "imrad_missing": imrad_missing,
            "has_data_availability": has_data_avail,
            "has_code_availability": has_code_avail,
            "has_ethics_coi": has_ethics_coi,
            "placeholder_count": len(placeholder_hits),
        },
    }
    return axis, findings


def _build_action_items(findings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build prioritized action items from normalized findings."""
    priority_map = {"error": ("P0", 0), "warning": ("P1", 1), "info": ("P2", 2)}
    ranked = sorted(
        findings,
        key=lambda f: (priority_map.get(str(f.get("severity", "info")), ("P2", 2))[1], str(f.get("code", ""))),
    )
    items: list[dict[str, Any]] = []
    for f in ranked[:25]:
        sev = str(f.get("severity", "info"))
        prio, _ = priority_map.get(sev, ("P2", 2))
        items.append({
            "priority": prio,
            "severity": sev,
            "code": str(f.get("code", "")),
            "source": str(f.get("source", "")),
            "line": f.get("line"),
            "message": str(f.get("message", "")),
            "fix": str(f.get("fix", "")),
        })
    return items


def _build_radar_svg(axes: list[dict[str, Any]]) -> str:
    """Render a pure-SVG, theme-adaptive 5-axis radar chart with zero external assets."""
    cx, cy = 280.0, 200.0
    radius = 102.0
    n = len(axes)
    if n == 0:
        return ""

    def _pt(angle_idx: int, frac: float) -> tuple[float, float]:
        angle = -math.pi / 2.0 + (2.0 * math.pi * angle_idx) / n
        return cx + radius * frac * math.cos(angle), cy + radius * frac * math.sin(angle)

    grid_polys: list[str] = []
    for ring in (0.2, 0.4, 0.6, 0.8, 1.0):
        pts = " ".join(f"{_pt(i, ring)[0]:.1f},{_pt(i, ring)[1]:.1f}" for i in range(n))
        grid_polys.append(
            f'<polygon points="{pts}" fill="none" stroke="var(--border)" stroke-width="1" />'
        )

    spokes: list[str] = []
    labels: list[str] = []
    data_pts: list[str] = []
    dots: list[str] = []

    for i, ax in enumerate(axes):
        ex, ey = _pt(i, 1.0)
        spokes.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
            f'stroke="var(--border)" stroke-width="1" />'
        )
        score = float(ax.get("score", 0.0))
        frac = max(0.0, min(1.0, score / 100.0))
        dx, dy = _pt(i, frac)
        data_pts.append(f"{dx:.1f},{dy:.1f}")
        dots.append(
            f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="4.5" '
            f'fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5" />'
        )

        lx, ly = _pt(i, 1.32)
        angle = -math.pi / 2.0 + (2.0 * math.pi * i) / n
        cos_a = math.cos(angle)
        sin_a = math.sin(angle)
        if abs(cos_a) < 0.25:
            anchor = "middle"
        elif cos_a > 0:
            anchor = "start"
            lx += 8.0
        else:
            anchor = "end"
            lx -= 8.0
        if sin_a < -0.7:
            ly -= 10.0
        elif sin_a > 0.7:
            ly += 8.0
        lbl = _html.escape(str(ax.get("label", ax.get("name", ""))))
        labels.append(
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="{anchor}" '
            f'fill="var(--fg)" font-size="12" font-weight="600">{lbl}</text>'
            f'<text x="{lx:.1f}" y="{ly + 15.0:.1f}" text-anchor="{anchor}" '
            f'fill="var(--fg-muted)" font-size="11">{score:.1f}/100</text>'
        )

    data_poly = (
        f'<polygon points="{" ".join(data_pts)}" '
        f'fill="var(--accent)" fill-opacity="0.22" stroke="var(--accent)" stroke-width="2.25" />'
    )
    aria_parts = ", ".join(f"{ax['label']}: {ax['score']:.1f}/100" for ax in axes)
    aria_label = _html.escape(f"5-axis pre-review readiness radar chart. {aria_parts}")

    return (
        f'<svg class="radar-svg" role="img" aria-label="{aria_label}" '
        f'viewBox="0 0 560 400" width="560" height="400" xmlns="http://www.w3.org/2000/svg">'
        f"<title>Pre-Review 5-Axis Readiness Radar</title>"
        + "".join(grid_polys)
        + "".join(spokes)
        + data_poly
        + "".join(dots)
        + "".join(labels)
        + "</svg>"
    )


def _render_html_report(report: dict[str, Any]) -> str:
    """Render zero-CDN dual-mode accessible HTML report passing ui_audit with 0 errors."""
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
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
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
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--fg);
  line-height: 1.2;
}
.kpi-sub { font-size: 0.8125rem; color: var(--fg-muted); margin-top: 4px; }
.radar-layout {
  display: grid;
  grid-template-columns: minmax(280px, 1fr) minmax(280px, 1.1fr);
  gap: 20px;
  align-items: start;
  margin-bottom: 28px;
}
@media (max-width: 780px) {
  .radar-layout { grid-template-columns: 1fr; }
}
.radar-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 18px;
  display: flex;
  justify-content: center;
  align-items: center;
  min-width: 0;
}
.radar-svg { width: 100%; max-width: 560px; height: auto; display: block; }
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

    src_name = _html.escape(Path(str(report.get("manuscript", "manuscript"))).name)
    now_str = _html.escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    score = float(report.get("readiness_score", 0.0))
    risk = str(report.get("desk_reject_risk", "HIGH")).upper()
    venue = _html.escape(str(report.get("venue", "nature")))
    guideline = _html.escape(str(report.get("guideline", "tripod-ai")))

    if risk == "LOW":
        risk_badge = '<span class="badge badge-pass">LOW RISK</span>'
    elif risk == "MEDIUM":
        risk_badge = '<span class="badge badge-warn">MEDIUM RISK</span>'
    else:
        risk_badge = '<span class="badge badge-fail">HIGH RISK</span>'

    axes: list[dict[str, Any]] = list(report.get("axes") or [])
    radar_svg = _build_radar_svg(axes)

    axis_rows = []
    for ax in axes:
        pct = int(round(float(ax.get("weight", 0.0)) * 100))
        axis_rows.append(
            "<tr>"
            f"<td>{_html.escape(str(ax.get('label', ax.get('name', ''))))}</td>"
            f'<td class="num-cell">{pct}%</td>'
            f'<td class="num-cell mono-cell">{float(ax.get("score", 0.0)):.1f}</td>'
            f"<td>{_html.escape(str(ax.get('summary', '')))}</td>"
            "</tr>"
        )
    axis_table_html = (
        '<div class="table-wrap"><table class="table-compact">'
        "<thead><tr><th>Dimension</th><th>Weight</th><th>Score</th><th>Summary</th></tr></thead>"
        f"<tbody>{''.join(axis_rows)}</tbody></table></div>"
    )

    actions = report.get("action_items") or []
    if actions:
        action_rows = []
        for item in actions:
            sev = str(item.get("severity", "info"))
            if sev == "error":
                badge = '<span class="badge badge-fail">P0 ERROR</span>'
            elif sev == "warning":
                badge = '<span class="badge badge-warn">P1 WARN</span>'
            else:
                badge = '<span class="badge badge-pass">P2 INFO</span>'
            line_val = item.get("line")
            line_str = str(line_val) if line_val else "—"
            action_rows.append(
                "<tr>"
                f'<td class="cell-nowrap">{badge}</td>'
                f'<td class="mono-cell">{_html.escape(str(item.get("code", "")))}</td>'
                f'<td class="num-cell">{_html.escape(line_str)}</td>'
                f"<td>{_html.escape(str(item.get('message', '')))}</td>"
                f"<td>{_html.escape(str(item.get('fix', '')))}</td>"
                "</tr>"
            )
        actions_html = (
            '<div class="table-wrap"><table class="table-compact">'
            "<thead><tr><th>Priority</th><th>Code</th><th>Line</th><th>Finding</th><th>Recommended Fix</th></tr></thead>"
            f"<tbody>{''.join(action_rows)}</tbody></table></div>"
        )
    else:
        actions_html = '<div class="empty-state">No pre-review risks detected across all 5 axes.</div>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Pre-Review Readiness Radar — {src_name}</title>
  <style>
{base_css}
{page_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand-link" href="#top">
        <span class="brand-mark" aria-hidden="true">R</span>
        <span>yf-design pre-review</span>
      </a>
      <button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">Dark mode</button>
    </div>
  </header>

  <main id="top" class="container">
    <section class="report-header">
      <div class="report-title-wrap">
        <span class="eyebrow">5-Axis Desk-Reject Risk &amp; Readiness Radar</span>
        <h1 class="report-title">{src_name}</h1>
        <p class="report-meta">Venue: {venue} · Guideline: {guideline} · Generated {now_str}</p>
      </div>
      <div>{risk_badge}</div>
    </section>

    <section class="kpi-grid" aria-label="Overall readiness summary">
      <div class="kpi-card">
        <div class="kpi-label">Readiness Score</div>
        <div class="kpi-value">{score:.1f}</div>
        <div class="kpi-sub">Weighted 0–100 scale</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Desk-Reject Risk</div>
        <div class="kpi-value">{_html.escape(risk)}</div>
        <div class="kpi-sub">LOW &ge;80 · HIGH &lt;60</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Error Findings</div>
        <div class="kpi-value">{int(report.get("error_count", 0))}</div>
        <div class="kpi-sub">Blocking issues</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Warning Findings</div>
        <div class="kpi-value">{int(report.get("warning_count", 0))}</div>
        <div class="kpi-sub">Actionable improvements</div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="radar-heading">
      <h2 id="radar-heading" class="section-heading">Five-Axis Readiness Profile</h2>
      <div class="radar-layout">
        <div class="radar-card">
          {radar_svg}
        </div>
        <div>
          {axis_table_html}
        </div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="actions-heading">
      <h2 id="actions-heading" class="section-heading">Prioritized Action Items</h2>
      {actions_html}
    </section>
  </main>

  <footer class="container" style="padding: 20px 0 36px; color: var(--fg-muted); font-size: 0.8125rem;">
    Generated by yf-design v{VERSION} pre-review radar engine (MIT).
  </footer>

  <script>
{_THEME_TOGGLE_JS}
  </script>
</body>
</html>
"""


def run_prereview_audit(
    manuscript_path: Path | str,
    *,
    out_dir: Path | str | None = None,
    guideline: str = "tripod-ai",
    venue: str = "nature",
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """Run the unified 5-axis pre-review desk-reject risk & readiness audit.

    Parameters
    ----------
    manuscript_path:
        Path to a ``.md``, ``.tex``, ``.docx``, or ``.pdf`` manuscript.
    out_dir:
        Optional output directory for ``prereview_radar.json`` and ``prereview_radar.html``.
    guideline:
        Reporting checklist identifier (``tripod-ai``, ``strobe``, ``arrive``, ``consort-2025``).
    venue:
        Target journal venue key (e.g., ``nature``, ``science``, ``lancet``, ``nejm``).
    sarif_out:
        Optional path for OASIS SARIF 2.1.0 output via ``_diagnostics.write_sarif_log``.
    """
    target = Path(manuscript_path).resolve()
    if not target.is_file():
        raise FileNotFoundError(f"Manuscript file not found: {target}")
    if target.suffix.lower() not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported manuscript extension '{target.suffix}'. "
            f"Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    source_label = str(target)
    text = _statcheck.extract_text_from_file(target)

    axis_1, f_1 = _audit_statistical_integrity(target, source_label)
    axis_2, f_2 = _audit_math_and_acronyms(target, text, source_label)
    axis_3, f_3 = _audit_reporting_checklist_axis(target, source_label, guideline)
    axis_4, f_4 = _audit_effect_size_and_ci(text, source_label)
    axis_5, f_5 = _audit_manuscript_completeness(text, source_label)

    axes = [axis_1, axis_2, axis_3, axis_4, axis_5]
    dimension_scores = {ax["name"]: ax["score"] for ax in axes}
    readiness_score = _clamp_score(
        sum(float(ax["score"]) * float(ax["weight"]) for ax in axes)
    )
    desk_reject_risk = _classify_risk(readiness_score)

    all_findings = f_1 + f_2 + f_3 + f_4 + f_5
    error_count = sum(1 for f in all_findings if f.get("severity") == "error")
    warning_count = sum(1 for f in all_findings if f.get("severity") == "warning")
    info_count = sum(1 for f in all_findings if f.get("severity") == "info")

    venue_key = str(venue or "nature").strip().lower()
    venue_info = _VENUE_PROFILES.get(venue_key, _VENUE_PROFILES["generic"])

    report: dict[str, Any] = {
        "version": VERSION,
        "manuscript": source_label,
        "venue": venue_key,
        "venue_label": venue_info["label"],
        "guideline": str(guideline or "tripod-ai").strip().lower(),
        "readiness_score": readiness_score,
        "desk_reject_risk": desk_reject_risk,
        "weights": dict(AXIS_WEIGHTS),
        "dimension_scores": dimension_scores,
        "axes": axes,
        "error_count": error_count,
        "warning_count": warning_count,
        "info_count": info_count,
        "action_items": _build_action_items(all_findings),
        "findings": all_findings,
        "outputs": {},
    }

    if out_dir is not None:
        out_path = Path(out_dir).resolve()
        out_path.mkdir(parents=True, exist_ok=True)
        html_path = out_path / "prereview_radar.html"
        html_path.write_text(_render_html_report(report), encoding="utf-8")
        report["outputs"]["html"] = str(html_path)

        json_path = out_path / "prereview_radar.json"
        write_json(json_path, report)
        report["outputs"]["json"] = str(json_path)

    if sarif_out is not None:
        sarif_path = _diagnostics.write_sarif_log(
            sarif_out,
            all_findings,
            tool_name="yf-design-prereview-radar",
            tool_version=VERSION,
        )
        report["outputs"]["sarif"] = str(sarif_path)

    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Unified 5-axis pre-review desk-reject risk & readiness radar auditor."
    )
    parser.add_argument("manuscript", type=Path, help="Input manuscript (.md, .tex, .docx, .pdf)")
    parser.add_argument("--out-dir", type=Path, default=None, help="Output directory for JSON and HTML reports")
    parser.add_argument(
        "--guideline",
        default="tripod-ai",
        choices=sorted(_reporting_checklists.REPORTING_CHECKLISTS),
        help="Reporting checklist guideline (default: tripod-ai)",
    )
    parser.add_argument("--venue", default="nature", help="Target journal venue (default: nature)")
    parser.add_argument("--sarif", dest="sarif_out", type=Path, default=None, help="Output OASIS SARIF 2.1.0 path")
    parser.add_argument("--min-score", type=float, default=75.0, help="Minimum readiness score to exit 0 (default: 75)")
    parser.add_argument("--json", action="store_true", help="Print full JSON report to stdout")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)

    report = run_prereview_audit(
        args.manuscript,
        out_dir=args.out_dir,
        guideline=args.guideline,
        venue=args.venue,
        sarif_out=args.sarif_out,
    )

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[pre-review] score={report['readiness_score']:.1f}/100 "
            f"risk={report['desk_reject_risk']} "
            f"errors={report['error_count']} warnings={report['warning_count']}"
        )
        for key, val in report["outputs"].items():
            print(f"[pre-review] {key}: {val}")

    return 0 if float(report["readiness_score"]) >= float(args.min_score) else 1


if __name__ == "__main__":
    raise SystemExit(main())
