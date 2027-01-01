"""yf-design v5.51.0 Pillar 1: Mathematical Symbol & Acronym Consistency Auditor.

Scans .tex, .md, .docx, and .pdf manuscripts for:
- Mathematical symbol consistency:
  - ``MATH001-UNDEFINED-SYMBOL`` (warning): symbol used >=2 times without prose definition
  - ``MATH002-CONFLICTING-SYMBOL`` (error): same symbol defined with conflicting meanings
- Acronym consistency:
  - ``MATH003-ACRONYM-UNDEFINED`` (warning): acronym used >=2 times without expansion
  - ``MATH004-ACRONYM-DRIFT`` (warning): acronym expanded differently or used before first expansion

Emits structured JSON, zero-CDN dual-mode accessible HTML (passing ``ui_audit.audit_paths``
with 0 errors), and OASIS SARIF 2.1.0 via ``_diagnostics.write_sarif_log``.
MIT license, zero new third-party dependencies.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import html as _html
import json
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, import_pymupdf
import _diagnostics

SUPPORTED_EXTENSIONS = frozenset({".tex", ".md", ".docx", ".pdf"})

_GREEK_COMMANDS = (
    "varepsilon", "vartheta", "varpi", "varrho", "varsigma", "varphi",
    "epsilon", "Upsilon", "Lambda", "Sigma", "Gamma", "Delta", "Theta",
    "Omega", "alpha", "beta", "gamma", "delta", "zeta", "theta", "iota",
    "kappa", "lambda", "sigma", "omega", "eta", "mu", "nu", "xi", "pi",
    "rho", "tau", "phi", "chi", "psi", "Xi", "Pi", "Phi", "Psi",
)
_GREEK_SET = frozenset(f"\\{g}" for g in _GREEK_COMMANDS)

_EXCLUDED_OPERATORS = frozenset({
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "log", "ln", "lg", "exp", "lim", "limsup", "liminf",
    "sup", "inf", "max", "min", "arg", "argmax", "argmin",
    "sum", "prod", "coprod", "int", "iint", "iiint", "oint",
    "frac", "dfrac", "tfrac", "sqrt", "left", "right",
    "big", "Big", "bigg", "Bigg", "cdot", "cdots", "ldots",
    "dots", "vdots", "ddots", "times", "div", "pm", "mp",
    "leq", "geq", "le", "ge", "neq", "ne", "approx", "equiv",
    "sim", "simeq", "propto", "in", "notin", "subset", "subseteq",
    "supset", "supseteq", "cup", "cap", "setminus", "emptyset",
    "infty", "nabla", "partial", "forall", "exists", "neg",
    "land", "lor", "implies", "iff", "to", "mapsto",
    "rightarrow", "leftarrow", "Rightarrow", "Leftarrow",
    "Leftrightarrow", "quad", "qquad", "hspace", "vspace",
    "text", "textrm", "textbf", "textit", "mathrm", "mathbf",
    "mathcal", "mathbb", "mathfrak", "operatorname", "hat", "bar",
    "tilde", "vec", "dot", "ddot", "overline", "underline",
    "begin", "end", "label", "ref", "eqref", "cite", "det",
    "tr", "diag", "rank", "dim", "ker", "mod", "bmod", "pmod",
    "Pr", "mathbbm", "boldsymbol", "bm", "binom",
})

_EXCLUDED_VARS = frozenset({"i", "j", "n", "k", "d", "e", "dx", "dy", "dz", "dt"})

_EXCLUDED_ACRONYMS = frozenset({
    "DNA", "RNA", "PDF", "CSV", "JSON", "HTML", "CSS", "URL", "API", "USA",
    "RGB", "CMYK", "OKLCH", "DPI", "ID", "SD", "SE", "CI", "OR", "HR", "RR",
    "AUC", "ROC", "IQR", "ANOVA", "IEEE", "ACM", "CVPR", "ICLR", "ACL",
    "II", "III", "IV", "VI", "VII", "VIII", "IX", "XI", "XII",
})

_DEF_STOPWORDS = frozenset({
    "a", "an", "the", "of", "for", "in", "on", "at", "to", "by", "with",
    "from", "as", "is", "are", "be", "denotes", "represents", "means",
    "parameter", "coefficient", "scalar", "constant", "term", "value",
    "variable", "factor", "which", "that", "and", "or", "this", "it",
})

_MD_FENCE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
_MD_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_URL_RE = re.compile(r"https?://\S+")
_TEX_COMMENT_RE = re.compile(r"(?<!\\)%[^\n]*")
_TEX_ENV_IGNORE_RE = re.compile(r"\\(?:cite|citep|citet|ref|eqref|label|begin|end)\*?\{[^}]*\}")

_DISPLAY_MATH_RE = re.compile(
    r"\$\$(?P<dd>.+?)\$\$"
    r"|\\\[(?P<br>.+?)\\\]"
    r"|\\begin\{(?P<env>equation|align|gather|multline)\*?\}(?P<ev>.+?)\\end\{(?P=env)\*?\}",
    re.DOTALL,
)
_INLINE_MATH_RE = re.compile(
    r"(?<!\\)(?<!\$)\$(?!\$)(?P<dl>[^$\n]+?)(?<!\\)\$(?!\$)"
    r"|\\\((?P<pr>.+?)\\\)",
)

_MATH_WRAP_STRIP_RE = re.compile(
    r"\\(?:mathbb|text|textrm|textbf|textit|mathrm|operatorname|mathbf)\s*\{[^}]*\}"
)
_MATH_SUP_NUM_RE = re.compile(r"\^(?:\{\s*[-+]?\d+\s*\}|[-+]?\d+)")

_SYMBOL_TOKEN_RE = re.compile(
    r"(?P<greek>\\(?:" + "|".join(_GREEK_COMMANDS) + r"))(?![A-Za-z])"
    r"(?P<gsub>_(?:\{[^}]+\}|[A-Za-z0-9]+))?"
    r"(?P<gsup>\^(?:\{[^}]+\}|[A-Za-z0-9*+]+))?"
    r"|(?<![\\A-Za-z])(?P<var>[A-Za-z]{1,2})"
    r"(?P<vsub>_(?:\{[^}]+\}|[A-Za-z0-9]+))?"
    r"(?P<vsup>\^(?:\{[^}]+\}|[A-Za-z0-9*+]+))?(?![A-Za-z])"
)

_DEF_EN_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?i)\b(?:where|here)\s+"
        r"(?P<clause>(?:[^.;\n]|\n(?!\n)|\$[^$\n]+\$)+)"
    ),
    re.compile(
        r"(?i)\blet\s+(?P<sym>\$[^$\n]+\$|\\\([^)\n]+\\\))\s+(?:be|denote|represent)\s+"
        r"(?P<def>[^,.;\n]+)"
    ),
    re.compile(
        r"(?i)(?P<sym>\$[^$\n]+\$|\\\([^)\n]+\\\))\s+"
        r"(?:is\s+defined\s+as|denotes?|represents?|stands?\s+for)\s+"
        r"(?P<def>[^,.;\n]+)"
    ),
)
_DEF_CLAUSE_PAIR_RE = re.compile(
    r"(?i)(?P<sym>\$[^$\n]+\$|\\\([^)\n]+\\\))\s+"
    r"(?:denotes?|is|are|represents?|stands?\s+for|gives?|controls?|balances?|measures?|specifies?|is\s+defined\s+as)\s+"
    r"(?P<def>[^,.;\n]+)"
)
_DEF_ZH_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:其中|设)\s*(?P<clause>(?:[^。；\n]|\$[^$\n]+\$)+)"
    ),
    re.compile(
        r"(?P<sym>\$[^$\n]+\$|\\\([^)\n]+\\\))\s*(?:表示|为|是|定义为|代表)\s*(?P<def>[^，,。；;\n]+)"
    ),
)
_DEF_ZH_PAIR_RE = re.compile(
    r"(?P<sym>\$[^$\n]+\$|\\\([^)\n]+\\\))\s*(?:表示|为|是|定义为|代表)\s*(?P<def>[^，,。；;\n]+)"
)

_ACRONYM_RE = re.compile(r"\b([A-Z]{2,6})\b")
_ACRONYM_EXP_RE = re.compile(
    r"(?P<prefix>[A-Za-z][A-Za-z0-9\-/]*(?:\s+[A-Za-z][A-Za-z0-9\-/]*){1,9})\s*\(\s*(?P<acr>[A-Z]{2,6})\s*\)"
)
_CONNECTOR_WORDS = frozenset({"of", "and", "for", "in", "the", "to", "on", "by", "with", "a", "an", "via", "or"})


def _preserve_lines(match: re.Match[str]) -> str:
    """Replace matched text with spaces while preserving newline count."""
    return "\n" * match.group(0).count("\n")


def _line_of_offset(text: str, offset: int) -> int:
    """Return 1-based line number for a character offset in text."""
    return text.count("\n", 0, offset) + 1


def extract_text_from_file(path: Path) -> str:
    """Extract plain text from .tex, .md, .docx, or .pdf files."""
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


def _preprocess_text(text: str, ext: str) -> str:
    """Mask comments and code blocks while preserving line numbers."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    if ext == ".md":
        cleaned = _MD_FENCE_RE.sub(_preserve_lines, cleaned)
        cleaned = _MD_INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), cleaned)
    if ext == ".tex":
        cleaned = _TEX_COMMENT_RE.sub(lambda m: " " * len(m.group(0)), cleaned)
    return cleaned


def _normalize_symbol(raw_sym: str) -> str:
    """Canonicalize a math symbol token by stripping delimiters and numeric powers."""
    s = raw_sym.strip()
    if s.startswith("$") and s.endswith("$"):
        s = s[1:-1].strip()
    elif s.startswith(r"\(") and s.endswith(r"\)"):
        s = s[2:-2].strip()
    s = _MATH_SUP_NUM_RE.sub("", s)
    s = re.sub(r"\s+", "", s)
    s = re.sub(r"_\{([A-Za-z0-9])\}", r"_\1", s)
    s = re.sub(r"\^\{([A-Za-z0-9*+])\}", r"^\1", s)
    return s


def _symbol_base(sym: str) -> str:
    """Return the base symbol without subscript/superscript (e.g., '\\theta_t' -> '\\theta')."""
    if sym.startswith("\\"):
        m = re.match(r"(\\[A-Za-z]+)", sym)
        return m.group(1) if m else sym
    m = re.match(r"([A-Za-z]+)", sym)
    return m.group(1) if m else sym


def _is_excluded_symbol(sym: str) -> bool:
    """Return True if a candidate symbol should be excluded from auditing."""
    if not sym:
        return True
    base = _symbol_base(sym)
    if base in _EXCLUDED_VARS or sym in _EXCLUDED_VARS:
        return True
    if base.startswith("\\"):
        cmd = base[1:]
        if cmd in _EXCLUDED_OPERATORS and base not in _GREEK_SET:
            return True
    if not sym.startswith("\\") and len(base) == 2:
        return True
    return False


def _extract_math_spans(text: str) -> tuple[list[tuple[int, int, str]], str]:
    """Extract display and inline math spans and return (spans, text_without_math)."""
    spans: list[tuple[int, int, str]] = []
    occupied: list[tuple[int, int]] = []

    def _overlaps(start: int, end: int) -> bool:
        return any(not (end <= s or start >= e) for s, e in occupied)

    for m in _DISPLAY_MATH_RE.finditer(text):
        start, end = m.span()
        inner = m.group("dd") or m.group("br") or m.group("ev") or ""
        spans.append((start, end, inner))
        occupied.append((start, end))

    for m in _INLINE_MATH_RE.finditer(text):
        start, end = m.span()
        if _overlaps(start, end):
            continue
        inner = m.group("dl") or m.group("pr") or ""
        spans.append((start, end, inner))
        occupied.append((start, end))

    spans.sort(key=lambda item: item[0])

    chars = list(text)
    for start, end, _ in spans:
        for idx in range(start, end):
            if chars[idx] != "\n":
                chars[idx] = " "
    return spans, "".join(chars)


def _extract_symbols_from_expr(expr: str) -> list[str]:
    """Extract normalized math symbol tokens from a single math expression."""
    cleaned = _MATH_WRAP_STRIP_RE.sub(" ", expr)
    tokens: list[str] = []
    for m in _SYMBOL_TOKEN_RE.finditer(cleaned):
        greek = m.group("greek")
        if greek:
            sub = m.group("gsub") or ""
            sup = m.group("gsup") or ""
            cand = _normalize_symbol(f"{greek}{sub}{sup}")
            if not _is_excluded_symbol(cand):
                tokens.append(cand)
            continue

        var = m.group("var")
        if not var:
            continue
        sub = m.group("vsub") or ""
        sup = m.group("vsup") or ""
        cand = _normalize_symbol(f"{var}{sub}{sup}")
        if not _is_excluded_symbol(cand):
            tokens.append(cand)
    return tokens


def _clean_definition(raw_def: str) -> str:
    """Normalize a prose definition string for conflict comparison."""
    text = raw_def.strip()
    text = re.sub(r"\s+(?:and|while|with|where)\s+.*$", "", text, flags=re.IGNORECASE)
    text = re.sub(r"[\s.,;:。；，]+$", "", text)
    text = re.sub(r"\s+", " ", text).strip().lower()
    return text


def _meaning_tokens(defn: str) -> set[str]:
    """Extract content tokens from a normalized definition string."""
    words = re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]+", defn.lower())
    return {w for w in words if w not in _DEF_STOPWORDS and len(w) > 0}


def _definitions_conflict(def_a: str, def_b: str) -> bool:
    """Return True when two definitions of the same symbol appear semantically conflicting."""
    na = _clean_definition(def_a)
    nb = _clean_definition(def_b)
    if not na or not nb or na == nb:
        return False
    if na in nb or nb in na:
        return False
    ta = _meaning_tokens(na)
    tb = _meaning_tokens(nb)
    if not ta or not tb:
        return na != nb
    overlap = len(ta & tb)
    union = len(ta | tb)
    jaccard = overlap / union if union else 0.0
    return jaccard < 0.5


def _extract_definitions(text: str) -> list[dict[str, Any]]:
    """Extract prose definitions for math symbols with line numbers."""
    defs: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, str, str]] = set()

    def _add(offset: int, raw_sym: str, raw_def: str) -> None:
        sym = _normalize_symbol(raw_sym)
        if _is_excluded_symbol(sym):
            return
        meaning = _clean_definition(raw_def)
        if not meaning or len(meaning) < 2:
            return
        line = _line_of_offset(text, offset)
        key = (line, sym, meaning)
        if key in seen_keys:
            return
        seen_keys.add(key)
        defs.append({"symbol": sym, "definition": meaning, "line": line, "offset": offset})

    for m in _DEF_EN_PATTERNS[0].finditer(text):
        clause = m.group("clause")
        clause_start = m.start("clause")
        for pm in _DEF_CLAUSE_PAIR_RE.finditer(clause):
            _add(clause_start + pm.start("sym"), pm.group("sym"), pm.group("def"))

    for pat in _DEF_EN_PATTERNS[1:]:
        for m in pat.finditer(text):
            _add(m.start("sym"), m.group("sym"), m.group("def"))

    for m in _DEF_ZH_PATTERNS[0].finditer(text):
        clause = m.group("clause")
        clause_start = m.start("clause")
        for pm in _DEF_ZH_PAIR_RE.finditer(clause):
            _add(clause_start + pm.start("sym"), pm.group("sym"), pm.group("def"))

    for m in _DEF_ZH_PATTERNS[1].finditer(text):
        _add(m.start("sym"), m.group("sym"), m.group("def"))

    defs.sort(key=lambda d: d["offset"])
    return defs


def _align_expansion(prefix: str, acronym: str) -> str:
    """Extract the most plausible full expansion immediately before ``(ACRONYM)``."""
    words = prefix.split()
    acr_u = acronym.upper()
    max_window = min(len(words), len(acr_u) + 4)
    for start_idx in range(len(words) - max_window, len(words)):
        if start_idx < 0:
            continue
        window = words[start_idx:]
        if window[0].lower() in _CONNECTOR_WORDS:
            continue
        initials = "".join(
            part[0].upper()
            for w in window
            if w.lower() not in _CONNECTOR_WORDS
            for part in re.split(r"[-/]", w)
            if part
        )
        if initials == acr_u:
            return " ".join(window)

        initials_no_hyph = "".join(
            w[0].upper() for w in window if w.lower() not in _CONNECTOR_WORDS and w
        )
        if initials_no_hyph == acr_u:
            return " ".join(window)

    tail = words[-len(acr_u):] if len(words) >= len(acr_u) else words
    return " ".join(tail)


def _normalize_expansion(exp: str) -> str:
    """Normalize an acronym expansion for drift comparison."""
    cleaned = re.sub(r"[-/]+", " ", exp.lower())
    cleaned = re.sub(r"[^a-z0-9\s]", "", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _audit_acronyms(
    prose_text: str,
    source_label: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Audit acronym definitions, undefined repeated uses, and expansion drift."""
    cleaned = _URL_RE.sub(lambda m: " " * len(m.group(0)), prose_text)
    cleaned = _TEX_ENV_IGNORE_RE.sub(lambda m: " " * len(m.group(0)), cleaned)

    expansions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    expansion_spans: list[tuple[int, int]] = []
    for m in _ACRONYM_EXP_RE.finditer(cleaned):
        acr = m.group("acr")
        if acr in _EXCLUDED_ACRONYMS:
            continue
        exp = _align_expansion(m.group("prefix"), acr)
        expansions[acr].append({
            "expansion": exp,
            "normalized": _normalize_expansion(exp),
            "line": _line_of_offset(cleaned, m.start("acr")),
            "offset": m.start("acr"),
        })
        expansion_spans.append((m.start("acr"), m.end("acr")))

    occurrences: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for m in _ACRONYM_RE.finditer(cleaned):
        acr = m.group(1)
        if acr in _EXCLUDED_ACRONYMS:
            continue
        start, end = m.span(1)
        is_exp_site = any(s <= start and end <= e for s, e in expansion_spans)
        occurrences[acr].append({
            "line": _line_of_offset(cleaned, start),
            "offset": start,
            "is_expansion_site": is_exp_site,
        })

    summary: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    for acr in sorted(occurrences.keys()):
        occ = occurrences[acr]
        exps = expansions.get(acr, [])
        first_use = occ[0]
        first_exp = exps[0] if exps else None
        unique_exps: list[str] = []
        seen_norm: set[str] = set()
        for item in exps:
            norm = item["normalized"]
            if norm not in seen_norm:
                seen_norm.add(norm)
                unique_exps.append(item["expansion"])

        summary.append({
            "acronym": acr,
            "count": len(occ),
            "first_line": first_use["line"],
            "defined": bool(exps),
            "expansions": unique_exps,
        })

        if not exps and len(occ) >= 2:
            findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "MATH003-ACRONYM-UNDEFINED",
                        "severity": "warning",
                        "file": source_label,
                        "line": first_use["line"],
                        "title": f"Undefined acronym '{acr}'",
                        "detail": (
                            f"Acronym '{acr}' appears {len(occ)} times without a "
                            f"'Full Expansion ({acr})' definition."
                        ),
                        "fix": f"Define '{acr}' on first use as 'Full Expansion ({acr})'.",
                    },
                    source="math-check",
                    default_file=source_label,
                )
            )
            continue

        if len(unique_exps) >= 2:
            second_exp = next(
                (item for item in exps if item["normalized"] != exps[0]["normalized"]),
                exps[1],
            )
            findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "MATH004-ACRONYM-DRIFT",
                        "severity": "warning",
                        "file": source_label,
                        "line": second_exp["line"],
                        "title": f"Acronym '{acr}' expanded inconsistently",
                        "detail": (
                            f"Acronym '{acr}' has conflicting expansions: "
                            + "; ".join(f"'{e}'" for e in unique_exps)
                            + "."
                        ),
                        "fix": f"Standardize all expansions of '{acr}' to a single phrasing.",
                    },
                    source="math-check",
                    default_file=source_label,
                )
            )

        if first_exp is not None and not first_use["is_expansion_site"] and first_use["offset"] < first_exp["offset"]:
            findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "MATH004-ACRONYM-DRIFT",
                        "severity": "warning",
                        "file": source_label,
                        "line": first_use["line"],
                        "title": f"Acronym '{acr}' used before first expansion",
                        "detail": (
                            f"Acronym '{acr}' is used on line {first_use['line']} before its "
                            f"first expansion '{first_exp['expansion']} ({acr})' on line {first_exp['line']}."
                        ),
                        "fix": f"Move the definition '{first_exp['expansion']} ({acr})' to line {first_use['line']}.",
                    },
                    source="math-check",
                    default_file=source_label,
                )
            )

    return summary, findings


def _render_html_report(report: dict[str, Any]) -> str:
    """Render a zero-CDN dual-mode accessible HTML report passing ui_audit with 0 errors."""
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

    raw_src = str(report.get("source", "input"))
    src_name = _html.escape(Path(raw_src).name if ("\\" in raw_src or "/" in raw_src) else raw_src)
    now_str = _html.escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    ok = bool(report.get("ok", True))
    status_badge = (
        '<span class="badge badge-pass">PASS</span>'
        if ok
        else '<span class="badge badge-fail">FAIL</span>'
    )

    findings = report.get("findings") or []
    if findings:
        f_rows = []
        for f in findings:
            sev = f.get("severity", "info")
            sev_badge = (
                '<span class="badge badge-fail">ERROR</span>'
                if sev == "error"
                else '<span class="badge badge-warn">WARNING</span>'
            )
            f_rows.append(
                "<tr>"
                f'<td class="cell-nowrap">{sev_badge}</td>'
                f'<td class="mono-cell">{_html.escape(str(f.get("code", "")))}</td>'
                f'<td class="num-cell">{int(f.get("line") or 0)}</td>'
                f'<td>{_html.escape(str(f.get("message", "")))}</td>'
                "</tr>"
            )
        findings_html = (
            '<div class="table-wrap"><table class="table-compact">'
            "<thead><tr><th>Severity</th><th>Code</th><th>Line</th><th>Detail</th></tr></thead>"
            f"<tbody>{''.join(f_rows)}</tbody></table></div>"
        )
    else:
        findings_html = '<div class="empty-state">All extracted math symbols and acronyms are consistent.</div>'

    sym_rows = []
    for s in report.get("symbols") or []:
        defs_str = "; ".join(s.get("definitions") or []) or "—"
        badge = (
            '<span class="badge badge-pass">Defined</span>'
            if s.get("defined")
            else '<span class="badge badge-warn">Undefined</span>'
        )
        sym_rows.append(
            "<tr>"
            f'<td class="mono-cell">{_html.escape(str(s.get("symbol", "")))}</td>'
            f'<td class="num-cell">{int(s.get("count", 0))}</td>'
            f'<td class="num-cell">{int(s.get("first_line", 0))}</td>'
            f'<td>{_html.escape(defs_str)}</td>'
            f'<td class="cell-nowrap">{badge}</td>'
            "</tr>"
        )
    sym_table_body = "\n".join(sym_rows) or '<tr><td colspan="5">No math symbols extracted.</td></tr>'

    acr_rows = []
    for a in report.get("acronyms") or []:
        exps_str = "; ".join(a.get("expansions") or []) or "—"
        badge = (
            '<span class="badge badge-pass">Defined</span>'
            if a.get("defined")
            else '<span class="badge badge-warn">Undefined</span>'
        )
        acr_rows.append(
            "<tr>"
            f'<td class="mono-cell">{_html.escape(str(a.get("acronym", "")))}</td>'
            f'<td class="num-cell">{int(a.get("count", 0))}</td>'
            f'<td class="num-cell">{int(a.get("first_line", 0))}</td>'
            f'<td>{_html.escape(exps_str)}</td>'
            f'<td class="cell-nowrap">{badge}</td>'
            "</tr>"
        )
    acr_table_body = "\n".join(acr_rows) or '<tr><td colspan="5">No acronyms extracted.</td></tr>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Math Symbol &amp; Acronym Consistency — {src_name}</title>
  <style>
{base_css}
{page_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand-link" href="#top">
        <span class="brand-mark" aria-hidden="true">M</span>
        <span>yf-design math-check</span>
      </a>
      <button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">Dark mode</button>
    </div>
  </header>

  <main id="top" class="container">
    <section class="report-header">
      <div class="report-title-wrap">
        <span class="eyebrow">Math Symbol &amp; Acronym Consistency Audit</span>
        <h1 class="report-title">{src_name}</h1>
        <p class="report-meta">Generated {now_str}</p>
      </div>
      <div>{status_badge}</div>
    </section>

    <section class="kpi-grid" aria-label="Summary metrics">
      <div class="kpi-card">
        <div class="kpi-label">Math Symbols</div>
        <div class="kpi-value">{int(report.get("symbol_count", 0))}</div>
        <div class="kpi-sub">Tracked unique symbols</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">Acronyms</div>
        <div class="kpi-value">{int(report.get("acronym_count", 0))}</div>
        <div class="kpi-sub">Tracked unique acronyms</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">MATH001 Undefined</div>
        <div class="kpi-value">{int(report.get("undefined_symbol_count", 0))}</div>
        <div class="kpi-sub">Symbols used &gt;=2 times</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">MATH002 Conflicts</div>
        <div class="kpi-value">{int(report.get("conflicting_symbol_count", 0))}</div>
        <div class="kpi-sub">Conflicting definitions</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">MATH003/004 Acronyms</div>
        <div class="kpi-value">{int(report.get("undefined_acronym_count", 0)) + int(report.get("drifted_acronym_count", 0))}</div>
        <div class="kpi-sub">Undefined or drifted</div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="findings-heading">
      <h2 id="findings-heading" class="section-heading">Audit Findings</h2>
      {findings_html}
    </section>

    <section class="section-block" aria-labelledby="symbols-heading">
      <h2 id="symbols-heading" class="section-heading">Extracted Math Symbols</h2>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>Symbol</th>
              <th>Count</th>
              <th>First Line</th>
              <th>Definitions</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {sym_table_body}
          </tbody>
        </table>
      </div>
    </section>

    <section class="section-block" aria-labelledby="acronyms-heading">
      <h2 id="acronyms-heading" class="section-heading">Extracted Acronyms</h2>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>Acronym</th>
              <th>Count</th>
              <th>First Line</th>
              <th>Expansions</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody>
            {acr_table_body}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="container" style="padding: 20px 0 36px; color: var(--fg-muted); font-size: 0.8125rem;">
    Generated by yf-design v5.51.0 math-check auditor (MIT).
  </footer>

  <script>
{_THEME_TOGGLE_JS}
  </script>
</body>
</html>
"""


def audit_math_and_acronyms(
    source_path: Path | str,
    *,
    out_html: Path | str | None = None,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """Audit mathematical symbol and acronym consistency for a manuscript file."""
    target = Path(source_path)
    ext = target.suffix.lower()
    raw_text = extract_text_from_file(target)
    source_label = str(target)

    text = _preprocess_text(raw_text, ext)
    math_spans, prose_text = _extract_math_spans(text)

    sym_occurrences: dict[str, list[int]] = defaultdict(list)
    for start, _end, expr in math_spans:
        line = _line_of_offset(text, start)
        for sym in _extract_symbols_from_expr(expr):
            sym_occurrences[sym].append(line)

    defs = _extract_definitions(text)
    sym_defs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for d in defs:
        sym_defs[d["symbol"]].append(d)

    all_symbols = sorted(set(sym_occurrences.keys()) | set(sym_defs.keys()))
    symbols_summary: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    undefined_symbol_count = 0
    conflicting_symbol_count = 0

    for sym in all_symbols:
        occ_lines = sym_occurrences.get(sym, [])
        d_list = sym_defs.get(sym, [])
        base = _symbol_base(sym)
        base_defined = base in sym_defs and base != sym
        is_defined = bool(d_list) or base_defined
        first_line = min(occ_lines) if occ_lines else (d_list[0]["line"] if d_list else 0)
        unique_defs: list[str] = []
        for d in d_list:
            if d["definition"] not in unique_defs:
                unique_defs.append(d["definition"])

        symbols_summary.append({
            "symbol": sym,
            "count": len(occ_lines),
            "first_line": first_line,
            "defined": is_defined,
            "definitions": unique_defs,
        })

        if len(unique_defs) >= 2:
            first_def = unique_defs[0]
            conflict = next((df for df in unique_defs[1:] if _definitions_conflict(first_def, df)), None)
            if conflict is not None:
                conflict_line = next(
                    (d["line"] for d in d_list if d["definition"] == conflict),
                    d_list[1]["line"],
                )
                conflicting_symbol_count += 1
                findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "MATH002-CONFLICTING-SYMBOL",
                            "severity": "error",
                            "file": source_label,
                            "line": conflict_line,
                            "title": f"Conflicting definition for symbol '{sym}'",
                            "detail": (
                                f"Symbol '{sym}' is defined as '{first_def}' and later as '{conflict}'."
                            ),
                            "fix": f"Assign a distinct symbol for one of the meanings of '{sym}'.",
                        },
                        source="math-check",
                        default_file=source_label,
                    )
                )

        if not is_defined and len(occ_lines) >= 2:
            undefined_symbol_count += 1
            findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "MATH001-UNDEFINED-SYMBOL",
                        "severity": "warning",
                        "file": source_label,
                        "line": first_line,
                        "title": f"Undefined math symbol '{sym}'",
                        "detail": (
                            f"Symbol '{sym}' appears {len(occ_lines)} times without a prose definition."
                        ),
                        "fix": f"Define '{sym}' in prose (e.g., 'where ${sym}$ denotes ...').",
                    },
                    source="math-check",
                    default_file=source_label,
                )
            )

    acronyms_summary, acr_findings = _audit_acronyms(prose_text, source_label)
    findings.extend(acr_findings)

    undefined_acronym_count = sum(1 for f in acr_findings if f["code"] == "MATH003-ACRONYM-UNDEFINED")
    drifted_acronym_count = sum(1 for f in acr_findings if f["code"] == "MATH004-ACRONYM-DRIFT")
    error_count = sum(1 for f in findings if f["severity"] == "error")
    warning_count = sum(1 for f in findings if f["severity"] == "warning")

    report: dict[str, Any] = {
        "ok": error_count == 0,
        "source": source_label,
        "symbol_count": len(symbols_summary),
        "acronym_count": len(acronyms_summary),
        "undefined_symbol_count": undefined_symbol_count,
        "conflicting_symbol_count": conflicting_symbol_count,
        "undefined_acronym_count": undefined_acronym_count,
        "drifted_acronym_count": drifted_acronym_count,
        "error_count": error_count,
        "warning_count": warning_count,
        "symbols": symbols_summary,
        "acronyms": acronyms_summary,
        "findings": findings,
        "html_out": None,
        "sarif_out": None,
    }

    if out_html is not None:
        html_path = Path(out_html).resolve()
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_path.write_text(_render_html_report(report), encoding="utf-8")
        report["html_out"] = str(html_path)

    if sarif_out is not None:
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            findings,
            tool_name="yf-design-math-check",
            tool_version="5.51.0",
        )
        report["sarif_out"] = str(saved_sarif)

    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="thesis_audit.py math-check",
        description="Audit mathematical symbol and acronym consistency (.tex, .md, .docx, .pdf).",
    )
    parser.add_argument("file", type=Path, help="Input manuscript file (.tex, .md, .docx, .pdf)")
    parser.add_argument("--html", type=Path, default=None, help="Output offline HTML report path")
    parser.add_argument("--sarif", type=Path, default=None, help="Output OASIS SARIF 2.1.0 JSON path")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Print JSON output")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero on warnings as well as errors")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = _build_parser().parse_args(argv)
    report = audit_math_and_acronyms(
        args.file,
        out_html=args.html,
        sarif_out=args.sarif,
    )
    if args.as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(
            f"[math-check] {report['source']} | symbols={report['symbol_count']} "
            f"acronyms={report['acronym_count']} | errors={report['error_count']} "
            f"warnings={report['warning_count']} | {'PASS' if report['ok'] else 'FAIL'}"
        )
    if args.strict and (report["error_count"] > 0 or report["warning_count"] > 0):
        return 1
    return 1 if report["error_count"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
