"""yf-design v5.52.0 Pillar 3: Offline Interactive Flagship Full-Capability Showcase Portal.

Generates a completely offline, zero-external-dependency interactive HTML showcase
(`flagship_showcase.html`) and companion JSON manifest (`showcase_manifest.json`)
highlighting yf-design's 4 domains, 6 flagship KPIs, inline pure-SVG architecture
diagram, interactive domain filter & live search across 16 flagship capabilities,
and a compact domain comparison table.

MIT licensed, zero new third-party dependencies.
"""
from __future__ import annotations

import html
from pathlib import Path
from typing import Any

from _common import write_json

from ._core import _THEME_TOGGLE_JS, _resolve_dual_theme, _shared_base_css

VERSION = "5.52.0"

FLAGSHIP_KPIS: tuple[dict[str, str], ...] = (
    {"id": "domains", "value": "4 Domains", "label": "Core Architecture Pillars"},
    {"id": "cli_commands", "value": "39 CLI Commands", "label": "Unified Command Surface"},
    {"id": "spec_targets", "value": "16 Spec Targets", "label": "Strict JSON Contracts"},
    {"id": "a11y_gates", "value": "28 A11y Gates", "label": "WCAG 2.2 AA/AAA Audited"},
    {"id": "scientific_charts", "value": "44 Scientific Charts", "label": "Publication Vector Library"},
    {"id": "tests", "value": "1,000+ Tests", "label": "Automated Regression Suite"},
)

DOMAIN_META: tuple[dict[str, Any], ...] = (
    {
        "id": "ui",
        "label": "UI & A11y",
        "short": "UI & A11y",
        "summary": "Multi-brand OKLCH tokens, Tailwind v4 & Figma Variables, shadcn registry, WCAG 2.2 28-gate audits, and 16-target spec contracts.",
        "primary_outputs": "tokens.css, DTCG JSON, registry.json, audit HTML",
        "verification_gate": "WCAG 2.2 (28 Gates) + Spec Schema + AST Audit",
        "cli_surface": "ui-kit, ui-audit, ui-fix, --schema",
        "capability_count": 4,
    },
    {
        "id": "poster",
        "label": "Poster & Prepress",
        "short": "Poster & Prepress",
        "summary": "CVPR saliency & Swiss 12-column poster layout, PDF/X-4 spot/foil/UV prepress export, and pure-Python SVGO vector optimization.",
        "primary_outputs": "Poster HTML/PDF/X-4, SVGO SVG, preflight report",
        "verification_gate": "Bleed/Ink-Limit + Saliency + Vector Cleanliness",
        "cli_surface": "poster, factory, audit-image, mockup",
        "capability_count": 3,
    },
    {
        "id": "brand",
        "label": "Brand & VRT",
        "short": "Brand & VRT",
        "summary": "Pure-Python Lottie v5.7 motion vectors, Playwright DOM visual regression testing, and 5-pillar design system scorecards.",
        "primary_outputs": "Lottie JSON, VRT diff report, DS scorecard HTML",
        "verification_gate": "Playwright DOM-VRT + 5-Pillar Scorecard",
        "cli_surface": "brand-guide, visual-diff, bundle",
        "capability_count": 3,
    },
    {
        "id": "academic",
        "label": "Academic & Charts",
        "short": "Academic & Charts",
        "summary": "MIT BioRender pathways, 44 publication charts (SHAP/Spatial/CrossLayout), statcheck & 4 checklists, math radar, SI S1/OMML, and Cell STAR KRT.",
        "primary_outputs": "SVG/PDF charts, arXiv pack, SI S1, KRT & radar",
        "verification_gate": "statcheck + Math Consistency + Pre-Review Radar",
        "cli_surface": "figure, latex, paper, paper-audit",
        "capability_count": 6,
    },
)

FLAGSHIP_CAPABILITIES: tuple[dict[str, Any], ...] = (
    {
        "id": "tailwind-figma-vars",
        "domain": "ui",
        "domain_label": "UI & A11y",
        "version": "v5.48.0",
        "title": "Tailwind v4 + Figma Variables",
        "command": "ui-kit compile-tokens --targets tailwind-v4,figma",
        "summary": "Compiles W3C DTCG tokens directly into Tailwind v4 @theme inline blocks and bidirectional Figma Variables REST JSON collections.",
        "tags": ["DTCG", "Tailwind v4", "Figma", "OKLCH"],
    },
    {
        "id": "shadcn-wcag-gates",
        "domain": "ui",
        "domain_label": "UI & A11y",
        "version": "v5.48.0",
        "title": "Shadcn Registry + WCAG 2.2 28 Gates",
        "command": "ui-audit --focus-audit ; ui-kit registry",
        "summary": "Emits standards-compliant shadcn/ui registry items with @container queries and enforces all 28 WCAG 2.2 accessibility gates (R01-R28).",
        "tags": ["shadcn", "WCAG 2.2", "28 Gates", "Registry"],
    },
    {
        "id": "multi-brand-matrix",
        "domain": "ui",
        "domain_label": "UI & A11y",
        "version": "v5.50.0",
        "title": "Multi-Brand 3-Tier Matrix",
        "command": "ui-kit multi-brand --brands ...",
        "summary": "Generates 3-tier core, semantic, and [data-brand] oklch() override matrices with per-brand DTCG JSON and unrounded WCAG/APCA contrast matrices.",
        "tags": ["Multi-Brand", "3-Tier", "APCA", "OKLCH"],
    },
    {
        "id": "spec-contracts-ast-audit",
        "domain": "ui",
        "domain_label": "UI & A11y",
        "version": "v5.52.0",
        "title": "16-Target Spec Contracts + AST Arch Audit",
        "command": "yf_design.py --schema list ; doctor --audit-arch",
        "summary": "Validates 16 declarative JSON spec targets with strict schema contracts and enforces clean module boundaries via zero-dependency AST architecture audits.",
        "tags": ["16 Targets", "JSON Schema", "AST", "Contracts"],
    },
    {
        "id": "cvpr-saliency-swiss-grid",
        "domain": "poster",
        "domain_label": "Poster & Prepress",
        "version": "v5.49.0",
        "title": "CVPR Saliency + Swiss 12-Col Grid",
        "command": "audit-image --saliency ; poster swiss-grid",
        "summary": "Evaluates visual focal hierarchy with CVPR 2007 Spectral Residual saliency maps and strict Swiss 12-column baseline alignment audits.",
        "tags": ["CVPR", "Saliency", "Swiss 12-Col", "Poster"],
    },
    {
        "id": "pdfx4-spot-foil-uv",
        "domain": "poster",
        "domain_label": "Poster & Prepress",
        "version": "v5.49.0",
        "title": "PDF/X-4 Spot-Foil-Gold/UV",
        "command": "factory spot-prepress --bleed-mm 3.0",
        "summary": "Exports print-ready PDF/X-4 separations with named Spot-Foil-Gold and Spot-UV overprint layers, bleed/trim boxes, and proof renders.",
        "tags": ["PDF/X-4", "Spot-Foil-Gold", "UV", "Prepress"],
    },
    {
        "id": "pure-python-svgo",
        "domain": "poster",
        "domain_label": "Poster & Prepress",
        "version": "v5.49.0",
        "title": "Pure-Python SVGO",
        "command": "python _svg_opt.py input.svg --out opt.svg",
        "summary": "Minifies and canonicalizes SVG assets in pure Python stdlib—stripping redundant metadata, precision noise, and empty groups without Node.js.",
        "tags": ["SVGO", "Pure Python", "SVG", "Optimization"],
    },
    {
        "id": "pure-python-lottie",
        "domain": "brand",
        "domain_label": "Brand & VRT",
        "version": "v5.50.0",
        "title": "Pure-Python Lottie v5.7",
        "command": "brand-guide lottie --preset orbit",
        "summary": "Synthesizes compact Lottie v5.7.4 vector motion JSON directly in pure Python with reveal/pulse/orbit presets and prefers-reduced-motion fallbacks.",
        "tags": ["Lottie v5.7", "Motion", "Pure Python", "Vector"],
    },
    {
        "id": "playwright-dom-vrt",
        "domain": "brand",
        "domain_label": "Brand & VRT",
        "version": "v5.50.0",
        "title": "Playwright DOM-VRT",
        "command": "visual-diff dom-diff base.html head.html",
        "summary": "Runs headless Chromium element-level DOM bounding-box shift and CIE Delta-E regressions with collision-free callouts and SARIF 2.1.0.",
        "tags": ["Playwright", "DOM-VRT", "Regression", "SARIF"],
    },
    {
        "id": "ds-scorecard-5-pillar",
        "domain": "brand",
        "domain_label": "Brand & VRT",
        "version": "v5.50.0",
        "title": "5-Pillar DS Scorecard",
        "command": "bundle ds-scorecard --out-dir report/",
        "summary": "Evaluates design systems across 5 weighted pillars—Tokens, Accessibility, Visual Consistency, Multi-Brand, and Performance—in an offline radar scorecard.",
        "tags": ["Scorecard", "5 Pillars", "Governance", "KPI"],
    },
    {
        "id": "biorender-mit-pathways",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.47.0",
        "title": "BioRender MIT Pathways",
        "command": "python pathway_diagram.py spec.json --out-dir dist/",
        "summary": "Generates MIT-licensed cellular signaling and mechanism diagrams using 40+ vector bio primitives across SVG, editable .drawio, PNG, and PDF.",
        "tags": ["BioRender", "MIT", "Pathways", "SVG"],
    },
    {
        "id": "shap-spatial-crosslayout-charts",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.46.0",
        "title": "SHAP/Spatial/CrossLayout 44 Charts",
        "command": "figure --type shap_beeswarm --source-data",
        "summary": "Provides 44 publication-grade scientific chart templates spanning SHAP attribution plots, spatial omics maps, and marsilea-style CrossLayout matrices.",
        "tags": ["44 Charts", "SHAP", "Spatial", "CrossLayout"],
    },
    {
        "id": "statcheck-checklists-credit-arxiv",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.45.0",
        "title": "statcheck + 4 Checklists + CRediT + arXiv Pack",
        "command": "paper-audit statcheck ; latex arxiv-pack",
        "summary": "Recomputes reported p-values (statcheck), audits 4 reporting checklists, builds CRediT 14-role statements, and bundles clean arXiv submission archives.",
        "tags": ["statcheck", "CRediT", "Checklists", "arXiv"],
    },
    {
        "id": "math-consistency-prereview-radar",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.51.0",
        "title": "Math Consistency + 5-Axis Pre-Review Radar",
        "command": "paper-audit math-check ; paper-audit pre-review",
        "summary": "Audits undefined/conflicting equation symbols and acronym drift while fusing 5 weighted pillars into a Desk-Reject Risk & Readiness Radar.",
        "tags": ["Math", "Consistency", "Radar", "Pre-Review"],
    },
    {
        "id": "si-s1-omml",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.51.0",
        "title": "SI S1 + OMML",
        "command": "latex supplementary si.json --compile-pdf",
        "summary": "Packages Supplementary Information (S1) in LaTeX PDF and DOCX with native editable Word OMML equations plus main-text cross-reference auditing.",
        "tags": ["SI S1", "OMML", "Equations", "DOCX"],
    },
    {
        "id": "cover-letter-cell-star-krt",
        "domain": "academic",
        "domain_label": "Academic & Charts",
        "version": "v5.51.0",
        "title": "Cover Letter + Cell STAR Methods KRT",
        "command": "paper cover-letter ; paper star-methods",
        "summary": "Generates 7-venue editorial cover letters (MD/LaTeX/DOCX) and grouped Cell STAR Methods Key Resources Tables (MD/LaTeX/DOCX/XLSX) with RRID checks.",
        "tags": ["Cover Letter", "Cell STAR", "KRT", "RRID"],
    },
)


def _render_architecture_svg() -> str:
    """Inline pure-SVG 4-domain architecture diagram with explicit viewBox & zero overlap."""
    return """<svg class="arch-svg" viewBox="0 0 960 320" width="960" height="320" role="img" aria-label="yf-design v5.52.0 4-domain architecture diagram connecting shared core tokens and spec contracts to UI and A11y, Poster and Prepress, Brand and VRT, and Academic and Charts modules.">
  <rect x="4" y="4" width="952" height="312" rx="16" fill="var(--surface)" stroke="var(--border-strong)" stroke-width="1.5"/>

  <text x="480" y="34" text-anchor="middle" fill="var(--fg)" font-family="var(--font-display)" font-size="16" font-weight="700">yf-design v5.52.0 — 4-Domain Offline Architecture</text>
  <text x="480" y="54" text-anchor="middle" fill="var(--fg-muted)" font-family="var(--font-mono)" font-size="12">Zero CDN · MIT License · Shared OKLCH Core · 39 CLI Commands</text>

  <!-- Core foundation bar -->
  <rect x="44" y="76" width="872" height="50" rx="10" fill="var(--accent-soft)" stroke="var(--accent-border)" stroke-width="1.5"/>
  <text x="480" y="99" text-anchor="middle" fill="var(--accent-soft-fg)" font-family="var(--font-display)" font-size="14" font-weight="700">Shared Core: OKLCH Dual-Theme Palette · 16 JSON Spec Contracts · AST Guardrails</text>
  <text x="480" y="116" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">_core.py · palette.py · _spec_schema.py · _common.py</text>

  <!-- Connectors -->
  <line x1="142" y1="126" x2="142" y2="156" stroke="var(--border-strong)" stroke-width="2"/>
  <line x1="367" y1="126" x2="367" y2="156" stroke="var(--border-strong)" stroke-width="2"/>
  <line x1="592" y1="126" x2="592" y2="156" stroke="var(--border-strong)" stroke-width="2"/>
  <line x1="817" y1="126" x2="817" y2="156" stroke="var(--border-strong)" stroke-width="2"/>

  <!-- Domain 1: UI & A11y -->
  <rect x="44" y="156" width="196" height="96" rx="10" fill="var(--surface-alt)" stroke="var(--border-strong)" stroke-width="1.5"/>
  <rect x="44" y="156" width="196" height="28" rx="10" fill="var(--accent-btn-bg)"/>
  <rect x="44" y="174" width="196" height="10" fill="var(--accent-btn-bg)"/>
  <text x="142" y="175" text-anchor="middle" fill="var(--accent-btn-fg)" font-family="var(--font-display)" font-size="13" font-weight="700">1. UI &amp; A11y</text>
  <text x="142" y="203" text-anchor="middle" fill="var(--fg)" font-family="var(--font-body)" font-size="12" font-weight="600">4 Flagship Capabilities</text>
  <text x="142" y="222" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">Tailwind v4 · Figma</text>
  <text x="142" y="238" text-anchor="middle" fill="var(--fg-muted)" font-family="var(--font-mono)" font-size="11">28 WCAG 2.2 Gates</text>

  <!-- Domain 2: Poster & Prepress -->
  <rect x="269" y="156" width="196" height="96" rx="10" fill="var(--surface-alt)" stroke="var(--border-strong)" stroke-width="1.5"/>
  <rect x="269" y="156" width="196" height="28" rx="10" fill="var(--accent-btn-bg)"/>
  <rect x="269" y="174" width="196" height="10" fill="var(--accent-btn-bg)"/>
  <text x="367" y="175" text-anchor="middle" fill="var(--accent-btn-fg)" font-family="var(--font-display)" font-size="13" font-weight="700">2. Poster &amp; Prepress</text>
  <text x="367" y="203" text-anchor="middle" fill="var(--fg)" font-family="var(--font-body)" font-size="12" font-weight="600">3 Flagship Capabilities</text>
  <text x="367" y="222" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">CVPR Swiss 12-Col</text>
  <text x="367" y="238" text-anchor="middle" fill="var(--fg-muted)" font-family="var(--font-mono)" font-size="11">PDF/X-4 · SVGO</text>

  <!-- Domain 3: Brand & VRT -->
  <rect x="494" y="156" width="196" height="96" rx="10" fill="var(--surface-alt)" stroke="var(--border-strong)" stroke-width="1.5"/>
  <rect x="494" y="156" width="196" height="28" rx="10" fill="var(--accent-btn-bg)"/>
  <rect x="494" y="174" width="196" height="10" fill="var(--accent-btn-bg)"/>
  <text x="592" y="175" text-anchor="middle" fill="var(--accent-btn-fg)" font-family="var(--font-display)" font-size="13" font-weight="700">3. Brand &amp; VRT</text>
  <text x="592" y="203" text-anchor="middle" fill="var(--fg)" font-family="var(--font-body)" font-size="12" font-weight="600">3 Flagship Capabilities</text>
  <text x="592" y="222" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">Lottie v5.7 · DOM-VRT</text>
  <text x="592" y="238" text-anchor="middle" fill="var(--fg-muted)" font-family="var(--font-mono)" font-size="11">5-Pillar Scorecard</text>

  <!-- Domain 4: Academic & Charts -->
  <rect x="719" y="156" width="197" height="96" rx="10" fill="var(--surface-alt)" stroke="var(--border-strong)" stroke-width="1.5"/>
  <rect x="719" y="156" width="197" height="28" rx="10" fill="var(--accent-btn-bg)"/>
  <rect x="719" y="174" width="197" height="10" fill="var(--accent-btn-bg)"/>
  <text x="817" y="175" text-anchor="middle" fill="var(--accent-btn-fg)" font-family="var(--font-display)" font-size="13" font-weight="700">4. Academic &amp; Charts</text>
  <text x="817" y="203" text-anchor="middle" fill="var(--fg)" font-family="var(--font-body)" font-size="12" font-weight="600">6 Flagship Capabilities</text>
  <text x="817" y="222" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">44 Charts · BioRender</text>
  <text x="817" y="238" text-anchor="middle" fill="var(--fg-muted)" font-family="var(--font-mono)" font-size="11">statcheck · SI S1 · KRT</text>

  <!-- Output bar -->
  <rect x="44" y="268" width="872" height="32" rx="8" fill="var(--surface-alt)" stroke="var(--border)" stroke-width="1"/>
  <text x="480" y="289" text-anchor="middle" fill="var(--fg-sec)" font-family="var(--font-mono)" font-size="11">Verified Offline Deliverables: flagship_showcase.html · showcase_manifest.json · 1,000+ Unit &amp; Regression Tests</text>
</svg>"""


def _build_portal_css(bundle: dict[str, Any]) -> str:
    return (
        _shared_base_css(bundle)
        + """
body {
  background: var(--bg);
  color: var(--fg);
}
td, th {
  color: var(--fg);
}
.portal-header {
  background: var(--surface);
  border-bottom: 1px solid var(--border);
  padding: 20px 0 24px;
}
.portal-header-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}
.eyebrow {
  display: inline-block;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--accent-soft-fg);
  background: var(--accent-soft);
  border: 1px solid var(--accent-border);
  border-radius: var(--radius-pill);
  padding: 4px 12px;
  margin-bottom: 10px;
}
.portal-title {
  font-size: clamp(1.75rem, 3vw, 2.5rem);
  font-weight: 700;
  letter-spacing: -0.02em;
  margin: 0 0 8px;
}
.portal-lead {
  font-size: 1rem;
  color: var(--fg-sec);
  max-width: 68ch;
  margin: 0;
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-shrink: 0;
}
#themeToggleBtn {
  min-height: 44px;
  min-width: 44px;
  padding: 10px 18px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}
#themeToggleBtn:hover {
  border-color: var(--accent);
}
#themeToggleBtn:focus-visible,
.filter-tab:focus-visible,
#capabilitySearch:focus-visible {
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}
.domain-nav {
  background: var(--bg);
  border-bottom: 1px solid var(--border);
  padding: 12px 0;
}
.domain-nav-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.filter-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.filter-tab {
  min-height: 44px;
  min-width: 44px;
  padding: 8px 16px;
  border-radius: var(--radius-pill);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}
.filter-tab[aria-pressed="true"] {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}
.search-group {
  display: flex;
  align-items: center;
  gap: 8px;
  flex: 1 1 260px;
  max-width: 360px;
}
.search-label {
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg);
  white-space: nowrap;
}
#capabilitySearch {
  width: 100%;
  min-height: 44px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
}
.portal-main {
  padding: 28px 0 40px;
  display: flex;
  flex-direction: column;
  gap: 32px;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 14px;
}
.section-head h2 {
  font-size: 1.5rem;
  margin: 0;
}
.section-meta {
  font-family: var(--font-mono);
  font-size: 0.875rem;
  color: var(--fg-muted);
  font-variant-numeric: tabular-nums;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(175px, 1fr));
  gap: 14px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px 18px;
  box-shadow: var(--elevation-sm);
}
.kpi-value {
  font-family: var(--font-display);
  font-size: 1.375rem;
  font-weight: 700;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
  margin-bottom: 4px;
}
.kpi-label {
  font-size: 0.875rem;
  color: var(--fg-sec);
}
.arch-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  box-shadow: var(--elevation-sm);
}
.arch-svg {
  width: 100%;
  height: auto;
  aspect-ratio: 960 / 320;
  display: block;
}
.cap-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(290px, 1fr));
  gap: 16px;
}
.cap-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 10px;
  box-shadow: var(--elevation-sm);
}
.cap-card[hidden] {
  display: none;
}
.cap-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.domain-badge {
  display: inline-block;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  font-size: 0.8125rem;
  font-weight: 600;
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border: 1px solid var(--accent-border);
}
.version-tag {
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-muted);
  font-variant-numeric: tabular-nums;
}
.cap-card h3 {
  font-size: 1.125rem;
  margin: 0;
  color: var(--fg);
}
.cap-summary {
  font-size: 0.9375rem;
  color: var(--fg-sec);
  margin: 0;
  flex: 1 1 auto;
}
.cap-cmd {
  display: block;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  overflow-x: auto;
}
.tag-row {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.tag-pill {
  font-size: 0.75rem;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--surface-alt);
  color: var(--fg-sec);
  border: 1px solid var(--border);
}
.empty-state {
  background: var(--surface);
  border: 1px dashed var(--border-strong);
  border-radius: var(--radius-lg);
  padding: 24px;
  text-align: center;
  color: var(--fg-sec);
}
.portal-footer {
  border-top: 1px solid var(--border);
  background: var(--surface);
  padding: 18px 0 24px;
  font-size: 0.875rem;
  color: var(--fg-muted);
}
.portal-footer-inner {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 10px;
}
"""
    )


def _build_portal_js() -> str:
    theme_js = (
        _THEME_TOGGLE_JS.replace("'yfThemeToggle'", "'themeToggleBtn'")
        .replace("'切换浅色'", "'Light Mode'")
        .replace("'切换深色'", "'Dark Mode'")
    )
    filter_js = """
(function () {
  var tabs = Array.prototype.slice.call(document.querySelectorAll('button[data-domain]'));
  var cards = Array.prototype.slice.call(document.querySelectorAll('[data-capability-card]'));
  var search = document.getElementById('capabilitySearch');
  var status = document.getElementById('filterStatus');
  var empty = document.getElementById('emptyState');
  var activeDomain = 'all';

  function applyFilter() {
    var query = search ? search.value.trim().toLowerCase() : '';
    var shown = 0;
    cards.forEach(function (card) {
      var cardDomain = card.getAttribute('data-card-domain') || '';
      var haystack = (card.getAttribute('data-search-text') || '').toLowerCase();
      var domainOk = activeDomain === 'all' || cardDomain === activeDomain;
      var queryOk = !query || haystack.indexOf(query) !== -1;
      var visible = domainOk && queryOk;
      card.hidden = !visible;
      if (visible) shown += 1;
    });
    if (status) {
      status.textContent = 'Showing ' + shown + ' of ' + cards.length + ' capabilities';
    }
    if (empty) {
      empty.hidden = shown > 0;
    }
  }

  tabs.forEach(function (tab) {
    tab.addEventListener('click', function () {
      activeDomain = tab.getAttribute('data-domain') || 'all';
      tabs.forEach(function (btn) {
        btn.setAttribute('aria-pressed', btn === tab ? 'true' : 'false');
      });
      applyFilter();
    });
  });

  if (search) {
    search.addEventListener('input', applyFilter);
  }
  applyFilter();
})();
"""
    return theme_js + "\n" + filter_js


def _render_portal_html(bundle: dict[str, Any]) -> str:
    kpi_html = "".join(
        f'<div class="kpi-card">'
        f'<div class="kpi-value">{html.escape(item["value"])}</div>'
        f'<div class="kpi-label">{html.escape(item["label"])}</div>'
        f"</div>"
        for item in FLAGSHIP_KPIS
    )

    tab_buttons = [
        '<button type="button" class="filter-tab" data-domain="all" aria-pressed="true">All</button>'
    ]
    for dom in DOMAIN_META:
        tab_buttons.append(
            f'<button type="button" class="filter-tab" data-domain="{html.escape(dom["id"])}" '
            f'aria-pressed="false">{html.escape(dom["label"])}</button>'
        )

    cards_html: list[str] = []
    for cap in FLAGSHIP_CAPABILITIES:
        search_text = " ".join(
            [cap["title"], cap["domain_label"], cap["version"], cap["command"], cap["summary"], *cap["tags"]]
        )
        tags_html = "".join(
            f'<span class="tag-pill">{html.escape(tag)}</span>' for tag in cap["tags"]
        )
        cards_html.append(
            f'<article class="cap-card" data-capability-card="true" '
            f'data-card-domain="{html.escape(cap["domain"])}" '
            f'data-search-text="{html.escape(search_text)}">'
            f'<div class="cap-card-top">'
            f'<span class="domain-badge">{html.escape(cap["domain_label"])}</span>'
            f'<span class="version-tag">{html.escape(cap["version"])}</span>'
            f"</div>"
            f'<h3>{html.escape(cap["title"])}</h3>'
            f'<p class="cap-summary">{html.escape(cap["summary"])}</p>'
            f'<code class="cap-cmd">{html.escape(cap["command"])}</code>'
            f'<div class="tag-row">{tags_html}</div>'
            f"</article>"
        )

    table_rows = "".join(
        f"<tr>"
        f'<th scope="row">{html.escape(dom["label"])}</th>'
        f'<td class="num-cell">{dom["capability_count"]}</td>'
        f'<td>{html.escape(dom["primary_outputs"])}</td>'
        f'<td>{html.escape(dom["verification_gate"])}</td>'
        f'<td><code>{html.escape(dom["cli_surface"])}</code></td>'
        f"</tr>"
        for dom in DOMAIN_META
    )

    css_text = _build_portal_css(bundle)
    js_text = _build_portal_js()
    esc_source = html.escape(str(bundle.get("source", "academic-paper")))

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>yf-design v{VERSION} — Flagship Full-Capability Showcase</title>
<style>
{css_text}
</style>
</head>
<body>
<header class="portal-header">
  <div class="container portal-header-inner">
    <div>
      <span class="eyebrow">yf-design v{VERSION} · Offline Interactive Portal</span>
      <h1 class="portal-title">Flagship Full-Capability Showcase</h1>
      <p class="portal-lead">End-to-end overview of yf-design&apos;s four engineering domains, dual-theme OKLCH token engine, strict accessibility gates, and 16 verified flagship capabilities (v5.45.0–v{VERSION}).</p>
    </div>
    <div class="header-actions">
      <button type="button" id="themeToggleBtn" aria-pressed="false" aria-label="Toggle light and dark theme">Dark Mode</button>
    </div>
  </div>
</header>

<nav class="domain-nav" aria-label="Domain filter">
  <div class="container domain-nav-inner">
    <div class="filter-tabs" role="group" aria-label="Filter capabilities by domain">
      {"".join(tab_buttons)}
    </div>
    <div class="search-group">
      <label class="search-label" for="capabilitySearch">Search</label>
      <input type="search" id="capabilitySearch" placeholder="Filter by title, tag, or command" autocomplete="off">
    </div>
  </div>
</nav>

<main class="container portal-main">
  <section aria-labelledby="kpiHeading">
    <div class="section-head">
      <h2 id="kpiHeading">Verified Flagship Metrics</h2>
      <span class="section-meta">Palette: {esc_source} · Offline · Zero CDN</span>
    </div>
    <div class="kpi-grid">
      {kpi_html}
    </div>
  </section>

  <section aria-labelledby="archHeading">
    <div class="section-head">
      <h2 id="archHeading">Four-Domain Architecture</h2>
      <span class="section-meta">Pure-SVG Diagram · Explicit Aspect Ratio</span>
    </div>
    <div class="arch-card">
      {_render_architecture_svg()}
    </div>
  </section>

  <section aria-labelledby="catalogHeading">
    <div class="section-head">
      <h2 id="catalogHeading">Flagship Capability Catalog</h2>
      <span class="section-meta" id="filterStatus" aria-live="polite">Showing {len(FLAGSHIP_CAPABILITIES)} of {len(FLAGSHIP_CAPABILITIES)} capabilities</span>
    </div>
    <div class="cap-grid">
      {"".join(cards_html)}
    </div>
    <div class="empty-state" id="emptyState" hidden>
      No capabilities match the current domain filter and search query. Clear the search box or select All.
    </div>
  </section>

  <section aria-labelledby="matrixHeading">
    <div class="section-head">
      <h2 id="matrixHeading">Domain Summary Matrix</h2>
      <span class="section-meta">4 Domains · 16 Flagship Entries</span>
    </div>
    <div class="table-wrap">
      <table class="table-compare">
        <thead>
          <tr>
            <th scope="col">Domain</th>
            <th scope="col" class="num-cell">Entries</th>
            <th scope="col">Primary Outputs</th>
            <th scope="col">Verification Gate</th>
            <th scope="col">CLI Surface</th>
          </tr>
        </thead>
        <tbody>
          {table_rows}
        </tbody>
      </table>
    </div>
  </section>
</main>

<footer class="portal-footer">
  <div class="container portal-footer-inner">
    <span>yf-design v{VERSION} · MIT License · Zero External Dependencies</span>
    <span>Self-contained offline HTML generated from shared OKLCH design tokens</span>
  </div>
</footer>

<script>
{js_text}
</script>
</body>
</html>
"""


def build_full_showcase_portal(
    out_dir: str | Path,
    *,
    palette_name: str = "academic-paper",
) -> dict[str, Any]:
    """Generate flagship_showcase.html and showcase_manifest.json inside out_dir."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    bundle = _resolve_dual_theme(palette_name=palette_name)
    portal_html_path = target_dir / "flagship_showcase.html"
    manifest_path = target_dir / "showcase_manifest.json"

    html_content = _render_portal_html(bundle)
    portal_html_path.write_text(html_content, encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "version": VERSION,
        "palette": str(bundle.get("source", palette_name)),
        "offline": True,
        "zero_external_cdn": True,
        "domain_count": len(DOMAIN_META),
        "capability_count": len(FLAGSHIP_CAPABILITIES),
        "kpis": list(FLAGSHIP_KPIS),
        "domains": [dict(d) for d in DOMAIN_META],
        "capabilities": [dict(c) for c in FLAGSHIP_CAPABILITIES],
        "portal_html": str(portal_html_path),
        "manifest_json": str(manifest_path),
        "files": {
            "flagship_showcase_html": str(portal_html_path),
            "showcase_manifest_json": str(manifest_path),
        },
    }
    write_json(manifest_path, manifest)
    return manifest
