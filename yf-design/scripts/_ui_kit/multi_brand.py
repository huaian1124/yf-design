"""yf-design v5.50.0 Pillar 1: 3-Tier Multi-Brand Theme Matrix Generator.

Implements a 3-tier design token architecture:
  1. core: shared spacing, radius, and typography scales.
  2. semantic: shared CSS custom property contract (--bg, --surface, --fg,
     --accent, --border, --focus-ring, --pass-fg, --fail-fg, ...).
  3. brand-override: [data-brand="<id>"] and [data-brand="<id>"][data-theme="dark"]
     selectors expressed in CSS Color Level 4 oklch(L C H) values.

MIT licensed, zero new third-party dependencies.
"""
from __future__ import annotations

import html
from pathlib import Path
import re
from typing import Any

from _common import write_json
import palette

from ._core import (
    MONO_FONT_STACK,
    RADIUS_SCALE,
    SPACING_SCALE,
    TYPE_SCALE,
    _css_lines,
    _oklch_desc,
    _resolve_dual_theme,
)

_BRAND_ID_RE = re.compile(r"[^a-z0-9_-]+")
_HEX_RE = re.compile(r"^#?(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")

SEMANTIC_CONTRACT_VARS: tuple[str, ...] = (
    "--bg",
    "--surface",
    "--surface-alt",
    "--fg",
    "--fg-sec",
    "--fg-muted",
    "--accent",
    "--accent-btn-bg",
    "--accent-btn-fg",
    "--accent-soft",
    "--accent-soft-fg",
    "--border",
    "--border-strong",
    "--focus-ring",
    "--pass-bg",
    "--pass-fg",
    "--warn-bg",
    "--warn-fg",
    "--fail-bg",
    "--fail-fg",
    "--info-bg",
    "--info-fg",
)

CORE_SEMANTIC_REQUIRED: tuple[str, ...] = (
    "--bg",
    "--surface",
    "--fg",
    "--accent",
    "--border",
    "--focus-ring",
    "--pass-fg",
    "--fail-fg",
)

_CONTRAST_PAIR_SPECS: tuple[tuple[str, str, str, str, float], ...] = (
    ("body", "Body / Canvas", "--fg", "--bg", 60.0),
    ("body_surface", "Body / Surface", "--fg", "--surface", 60.0),
    ("button", "Button FG / BG", "--accent-btn-fg", "--accent-btn-bg", 45.0),
    ("muted", "Muted / Canvas", "--fg-muted", "--bg", 45.0),
    ("accent", "Accent / Canvas", "--accent", "--bg", 45.0),
    ("pass", "Pass FG / BG", "--pass-fg", "--pass-bg", 45.0),
    ("fail", "Fail FG / BG", "--fail-fg", "--fail-bg", 45.0),
)


def _hex_to_oklch_css(hex_str: str) -> str:
    """Convert #RRGGBB to CSS Color Level 4 oklch(L C H) notation."""
    lightness, chroma, hue = palette.hex_to_oklch(hex_str)
    return f"oklch({lightness:.4f} {chroma:.4f} {hue:.2f})"


def _sanitize_brand_id(raw_id: str) -> str:
    slug = _BRAND_ID_RE.sub("-", str(raw_id or "").strip().lower()).strip("-_")
    if not slug:
        raise ValueError(f"Invalid brand id: {raw_id!r}")
    return slug


def parse_brands_arg(raw: str) -> list[dict[str, Any]]:
    """Parse CLI --brands string like 'celadon:#1F5E51,amber:#B45309,indigo:celadon-craft'."""
    entries: list[dict[str, Any]] = []
    for chunk in str(raw or "").split(","):
        token = chunk.strip()
        if not token:
            continue
        if ":" not in token:
            raise ValueError(
                f"Invalid --brands entry {token!r}; expected 'id:#RRGGBB' or 'id:palette-name'."
            )
        brand_id, spec_val = token.split(":", 1)
        brand_id = _sanitize_brand_id(brand_id)
        spec_val = spec_val.strip()
        entry: dict[str, Any] = {
            "id": brand_id,
            "name": brand_id.replace("-", " ").replace("_", " ").title(),
        }
        if _HEX_RE.fullmatch(spec_val):
            entry["seed"] = spec_val if spec_val.startswith("#") else f"#{spec_val}"
        else:
            entry["palette"] = spec_val
        entries.append(entry)
    if len(entries) < 2:
        raise ValueError(f"At least 2 brands are required for multi-brand matrix (got {len(entries)}).")
    return entries


def _normalize_brand_entry(raw: dict[str, Any], index: int) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError(f"Brand entry at index {index} must be a dict.")
    raw_id = raw.get("id") or raw.get("slug") or raw.get("name")
    brand_id = _sanitize_brand_id(str(raw_id or ""))
    name = str(raw.get("name") or brand_id.replace("-", " ").replace("_", " ").title()).strip()
    seed = raw.get("seed")
    pal_name = raw.get("palette")
    seed_scheme = str(raw.get("seed_scheme") or "tonal").strip()
    font_style = raw.get("font_style")
    if not seed and not pal_name:
        raise ValueError(f"Brand {brand_id!r} must specify either 'seed' or 'palette'.")
    return {
        "id": brand_id,
        "name": name,
        "seed": str(seed).strip() if seed else None,
        "palette": str(pal_name).strip() if pal_name else None,
        "seed_scheme": seed_scheme,
        "font_style": str(font_style).strip() if font_style else None,
    }


def _resolve_brand_bundle(entry: dict[str, Any]) -> dict[str, Any]:
    """Resolve a single brand entry into dual-mode OKLCH theme tokens."""
    kwargs: dict[str, Any] = {
        "seed_scheme": entry["seed_scheme"],
        "font_style": entry["font_style"],
    }
    if entry["seed"]:
        kwargs["seed_hex"] = entry["seed"]
        if entry["palette"]:
            kwargs["palette_name"] = entry["palette"]
    else:
        kwargs["palette_name"] = entry["palette"]

    bundle = _resolve_dual_theme(**kwargs)
    return {
        "id": entry["id"],
        "name": entry["name"],
        "source": bundle["source"],
        "accent": bundle["accent"],
        "seed_hex": bundle["seed_hex"],
        "seed_scheme": bundle["seed_scheme"],
        "palette": entry["palette"],
        "fonts": bundle["fonts"],
        "light_vars": bundle["light_vars"],
        "dark_vars": bundle["dark_vars"],
        "accent_scale": bundle["accent_scale"],
        "neutral_scale": bundle["neutral_scale"],
    }


def _core_tokens_map(fonts: dict[str, str]) -> dict[str, str]:
    core: dict[str, str] = {
        "--core-font-display": fonts["display"],
        "--core-font-sans": fonts["sans"],
        "--core-font-mono": MONO_FONT_STACK,
    }
    for name, val, _ in SPACING_SCALE:
        core[f"--core-space-{name}"] = val
    for name, val, _ in RADIUS_SCALE:
        core[f"--core-radius-{name}"] = val
    for name, size_px, lh, _ in TYPE_SCALE:
        core[f"--core-text-{name}"] = size_px
        core[f"--core-leading-{name}"] = lh
    return core


def _mode_oklch_map(mode_vars: dict[str, str]) -> dict[str, str]:
    return {key: _hex_to_oklch_css(mode_vars[key]) for key in SEMANTIC_CONTRACT_VARS}


def _build_multi_brand_css(resolved_brands: list[dict[str, Any]]) -> str:
    """Build 3-tier multi-brand-tokens.css: core -> semantic -> brand-override."""
    default_brand = resolved_brands[0]
    core_map = _core_tokens_map(default_brand["fonts"])
    default_light_oklch = _mode_oklch_map(default_brand["light_vars"])
    default_dark_oklch = _mode_oklch_map(default_brand["dark_vars"])

    sections: list[str] = [
        "/* yf-design v5.50.0 3-Tier Multi-Brand Theme Matrix */",
        "/* Tier 1: Core (shared spacing, radius, and typography scales) */",
        ":root {",
        "  color-scheme: light dark;",
        _css_lines(core_map),
        "}",
        "",
        "/* Tier 2: Semantic (shared CSS custom property contract, defaulted to first brand) */",
        ":root {",
        _css_lines(default_light_oklch),
        f"  --shadow: {default_brand['light_vars']['--shadow']};",
        "}",
        "",
        '[data-theme="dark"] {',
        _css_lines(default_dark_oklch),
        f"  --shadow: {default_brand['dark_vars']['--shadow']};",
        "}",
        "",
        "/* Tier 3: Brand Overrides (OKLCH dual-theme selectors per brand) */",
    ]

    for b in resolved_brands:
        bid = b["id"]
        light_oklch = _mode_oklch_map(b["light_vars"])
        dark_oklch = _mode_oklch_map(b["dark_vars"])
        sections.extend([
            f'/* Brand: {b["name"]} ({b["source"]}) */',
            f'[data-brand="{bid}"] {{',
            _css_lines(light_oklch),
            f"  --shadow: {b['light_vars']['--shadow']};",
            "}",
            "",
            f'[data-brand="{bid}"][data-theme="dark"] {{',
            _css_lines(dark_oklch),
            f"  --shadow: {b['dark_vars']['--shadow']};",
            "}",
            "",
        ])

    return "\n".join(sections).rstrip() + "\n"


def _build_brand_dtcg_payload(brand: dict[str, Any]) -> dict[str, Any]:
    """Build 3-tier W3C DTCG JSON payload for a single brand."""
    fonts = brand["fonts"]

    def _semantic_tier(mode_vars: dict[str, str], mode_label: str) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for css_key in SEMANTIC_CONTRACT_VARS:
            tok_name = css_key.lstrip("-")
            hex_val = mode_vars[css_key]
            out[tok_name] = {
                "$type": "color",
                "$value": hex_val,
                "$description": f"{brand['name']} {mode_label} {tok_name} · {_oklch_desc(hex_val)}",
                "$extensions": {
                    "yf-design": {
                        "tier": "semantic",
                        "cssVar": css_key,
                        "oklch": _hex_to_oklch_css(hex_val),
                    }
                },
            }
        return out

    return {
        "$description": f"{brand['name']} — 3-Tier W3C DTCG Multi-Brand Tokens (source: {brand['source']})",
        "core": {
            "spacing": {
                name: {"$type": "dimension", "$value": val, "$description": desc}
                for name, val, desc in SPACING_SCALE
            },
            "radius": {
                name: {"$type": "dimension", "$value": val, "$description": desc}
                for name, val, desc in RADIUS_SCALE
            },
            "typography": {
                "font-display": {"$type": "fontFamily", "$value": fonts["display"]},
                "font-sans": {"$type": "fontFamily", "$value": fonts["sans"]},
                "font-mono": {"$type": "fontFamily", "$value": MONO_FONT_STACK},
                "size": {
                    name: {
                        "$type": "dimension",
                        "$value": size_px,
                        "$description": f"{desc} (line-height {lh})",
                    }
                    for name, size_px, lh, desc in TYPE_SCALE
                },
            },
        },
        "semantic": {
            "light": _semantic_tier(brand["light_vars"], "light"),
            "dark": _semantic_tier(brand["dark_vars"], "dark"),
        },
        "brand": {
            "id": brand["id"],
            "name": brand["name"],
            "source": brand["source"],
            "selector": f'[data-brand="{brand["id"]}"]',
            "darkSelector": f'[data-brand="{brand["id"]}"][data-theme="dark"]',
            "override": {
                "light": {
                    css_key.lstrip("-"): {
                        "$type": "color",
                        "$value": _hex_to_oklch_css(brand["light_vars"][css_key]),
                        "$extensions": {"yf-design": {"hex": brand["light_vars"][css_key]}},
                    }
                    for css_key in CORE_SEMANTIC_REQUIRED
                },
                "dark": {
                    css_key.lstrip("-"): {
                        "$type": "color",
                        "$value": _hex_to_oklch_css(brand["dark_vars"][css_key]),
                        "$extensions": {"yf-design": {"hex": brand["dark_vars"][css_key]}},
                    }
                    for css_key in CORE_SEMANTIC_REQUIRED
                },
            },
        },
    }


def _build_contrast_matrix(resolved_brands: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute unrounded WCAG 2.1 + APCA-W3 Lc contrast matrix for every brand x mode x pair."""
    brand_rows: dict[str, Any] = {}
    all_aa_pass = True

    for b in resolved_brands:
        mode_map: dict[str, Any] = {}
        for mode_name, var_key in (("light", "light_vars"), ("dark", "dark_vars")):
            mode_vars = b[var_key]
            pair_map: dict[str, Any] = {}
            for pair_id, label, fg_key, bg_key, min_lc in _CONTRAST_PAIR_SPECS:
                fg_hex = palette.format_hex(mode_vars[fg_key])
                bg_hex = palette.format_hex(mode_vars[bg_key])
                wcag_ratio = palette.contrast_ratio(
                    palette.parse_hex(fg_hex),
                    palette.parse_hex(bg_hex),
                )
                apca_lc = palette.apca_contrast(fg_hex, bg_hex)
                apca_abs = abs(apca_lc)
                if apca_lc > 0:
                    polarity = "dark-on-light"
                elif apca_lc < 0:
                    polarity = "light-on-dark"
                else:
                    polarity = "equal"
                aa_pass = wcag_ratio >= 4.5
                if not aa_pass:
                    all_aa_pass = False
                pair_map[pair_id] = {
                    "label": label,
                    "fg_var": fg_key,
                    "bg_var": bg_key,
                    "fg": fg_hex,
                    "bg": bg_hex,
                    "wcag_ratio": wcag_ratio,
                    "wcag_aa_pass": aa_pass,
                    "wcag_aaa_pass": wcag_ratio >= 7.0,
                    "apca_lc": apca_lc,
                    "apca_abs_lc": apca_abs,
                    "apca_polarity": polarity,
                    "apca_min_lc": min_lc,
                    "apca_pass_large_45": apca_abs >= 45.0,
                    "apca_pass_body_60": apca_abs >= 60.0,
                }
            mode_map[mode_name] = pair_map
        brand_rows[b["id"]] = {
            "id": b["id"],
            "name": b["name"],
            "source": b["source"],
            "modes": mode_map,
        }

    return {
        "schema": "yf-design/multi-brand-contrast-matrix@1.0",
        "rounding": "unrounded",
        "brand_count": len(resolved_brands),
        "all_wcag_aa_pass": all_aa_pass,
        "brands": brand_rows,
    }


def _render_preview_html(
    resolved_brands: list[dict[str, Any]],
    tokens_css: str,
    contrast_matrix: dict[str, Any],
) -> str:
    """Render zero-CDN interactive offline multi-brand switcher preview."""
    default_id = resolved_brands[0]["id"]
    esc_default_name = html.escape(resolved_brands[0]["name"])

    brand_buttons = "\n".join(
        f'          <button type="button" class="ctrl-btn brand-btn" '
        f'data-select-brand="{html.escape(b["id"])}" '
        f'aria-pressed="{"true" if idx == 0 else "false"}">'
        f'{html.escape(b["name"])}</button>'
        for idx, b in enumerate(resolved_brands)
    )

    swatch_items = "\n".join(
        f'        <div class="swatch-card">'
        f'<span class="swatch-chip" style="background: var({var_name});"></span>'
        f'<span class="swatch-meta"><strong>{html.escape(var_name)}</strong></span>'
        f'</div>'
        for var_name in CORE_SEMANTIC_REQUIRED
    )

    table_rows: list[str] = []
    for b in resolved_brands:
        b_data = contrast_matrix["brands"][b["id"]]
        for mode_name in ("light", "dark"):
            pairs = b_data["modes"][mode_name]
            for pair_id in ("body", "button", "muted"):
                row = pairs[pair_id]
                status_cls = "badge-pass" if row["wcag_aa_pass"] else "badge-fail"
                status_txt = "PASS" if row["wcag_aa_pass"] else "FAIL"
                table_rows.append(
                    "            <tr>"
                    f"<td>{html.escape(b['name'])}</td>"
                    f"<td>{html.escape(mode_name.title())}</td>"
                    f"<td>{html.escape(row['label'])}</td>"
                    f'<td class="num">{row["wcag_ratio"]:.2f}:1</td>'
                    f'<td class="num">{row["apca_lc"]:.1f}</td>'
                    f'<td><span class="status-badge {status_cls}">{status_txt}</span></td>'
                    "</tr>"
                )

    rows_html = "\n".join(table_rows)

    return f"""<!DOCTYPE html>
<html lang="en" data-brand="{html.escape(default_id)}" data-theme="light">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Multi-Brand Theme Matrix Preview</title>
  <style>
{tokens_css}

    *, *::before, *::after {{
      box-sizing: border-box;
    }}

    body {{
      margin: 0;
      font-family: var(--core-font-sans);
      font-size: 16px;
      line-height: 1.55;
      background: var(--bg);
      color: var(--fg);
    }}

    .skip-link {{
      position: absolute;
      left: -9999px;
      top: 8px;
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      padding: 8px 14px;
      border-radius: var(--core-radius-sm);
      text-decoration: none;
      min-height: 36px;
    }}
    .skip-link:focus-visible {{
      left: 16px;
      z-index: 100;
    }}

    :focus-visible {{
      outline: 2px solid var(--focus-ring);
      outline-offset: 2px;
    }}

    .topbar {{
      position: sticky;
      top: 0;
      z-index: 10;
      background: var(--surface);
      border-bottom: 1px solid var(--border);
      padding: var(--core-space-md) var(--core-space-lg);
    }}

    .topbar-inner {{
      max-width: 1120px;
      margin: 0 auto;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: var(--core-space-md);
    }}

    .ctrl-group {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: var(--core-space-sm);
    }}

    .ctrl-btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 36px;
      min-width: 44px;
      padding: 8px 14px;
      border-radius: var(--core-radius-md);
      border: 1px solid var(--border-strong);
      background: var(--bg);
      color: var(--fg);
      font-family: inherit;
      font-size: 14px;
      font-weight: 600;
      cursor: pointer;
      transition: background-color 0.15s ease, color 0.15s ease, border-color 0.15s ease;
    }}

    .ctrl-btn:hover {{
      background: var(--surface-alt);
    }}

    .ctrl-btn[aria-pressed="true"] {{
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border-color: var(--accent-btn-bg);
    }}

    .page-main {{
      max-width: 1120px;
      margin: 0 auto;
      padding: var(--core-space-xl) var(--core-space-lg) var(--core-space-2xl);
      display: flex;
      flex-direction: column;
      gap: var(--core-space-xl);
    }}

    .hero {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--core-radius-lg);
      padding: var(--core-space-xl);
      box-shadow: var(--shadow);
    }}

    .eyebrow {{
      margin: 0 0 var(--core-space-sm);
      font-size: 14px;
      font-weight: 600;
      color: var(--accent);
      letter-spacing: 0.04em;
      text-transform: uppercase;
    }}

    h1 {{
      margin: 0 0 var(--core-space-sm);
      font-family: var(--core-font-display);
      font-size: var(--core-text-3xl);
      line-height: var(--core-leading-3xl);
      color: var(--fg);
    }}

    h2 {{
      margin: 0 0 var(--core-space-md);
      font-family: var(--core-font-display);
      font-size: var(--core-text-2xl);
      line-height: var(--core-leading-2xl);
      color: var(--fg);
    }}

    h3 {{
      margin: 0 0 var(--core-space-sm);
      font-size: var(--core-text-lg);
      line-height: var(--core-leading-lg);
      color: var(--fg);
    }}

    .lead {{
      margin: 0 0 var(--core-space-lg);
      color: var(--fg-sec);
      max-width: 68ch;
    }}

    .action-row {{
      display: flex;
      flex-wrap: wrap;
      gap: var(--core-space-sm);
      align-items: center;
    }}

    .btn-primary {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 40px;
      min-width: 44px;
      padding: 10px 18px;
      border: 1px solid var(--accent-btn-bg);
      border-radius: var(--core-radius-md);
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      font-family: inherit;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
    }}

    .btn-secondary {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-height: 40px;
      min-width: 44px;
      padding: 10px 18px;
      border: 1px solid var(--border-strong);
      border-radius: var(--core-radius-md);
      background: var(--surface-alt);
      color: var(--fg);
      font-family: inherit;
      font-size: 15px;
      font-weight: 600;
      cursor: pointer;
    }}

    .cards-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
      gap: var(--core-space-md);
    }}

    .info-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--core-radius-lg);
      padding: var(--core-space-lg);
    }}

    .muted-note {{
      margin: 0;
      color: var(--fg-muted);
      font-size: 14px;
    }}

    .swatch-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: var(--core-space-sm);
    }}

    .swatch-card {{
      display: flex;
      align-items: center;
      gap: var(--core-space-sm);
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--core-radius-md);
      padding: 10px 12px;
    }}

    .swatch-chip {{
      width: 28px;
      height: 28px;
      border-radius: var(--core-radius-sm);
      border: 1px solid var(--border-strong);
      flex-shrink: 0;
    }}

    .swatch-meta {{
      font-family: var(--core-font-mono);
      font-size: 13px;
      color: var(--fg);
    }}

    .table-wrap {{
      overflow-x: auto;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--core-radius-lg);
    }}

    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
    }}

    th, td {{
      text-align: left;
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      color: var(--fg);
    }}

    th {{
      background: var(--surface-alt);
      color: var(--fg);
      font-weight: 600;
    }}

    tr:last-child td {{
      border-bottom: 0;
    }}

    td.num {{
      font-family: var(--core-font-mono);
      font-variant-numeric: tabular-nums;
    }}

    .status-badge {{
      display: inline-block;
      padding: 4px 10px;
      border-radius: var(--core-radius-pill);
      font-size: 13px;
      font-weight: 700;
    }}

    .badge-pass {{
      background: var(--pass-bg);
      color: var(--pass-fg);
    }}

    .badge-fail {{
      background: var(--fail-bg);
      color: var(--fail-fg);
    }}

    .page-footer {{
      border-top: 1px solid var(--border);
      padding: var(--core-space-lg);
      text-align: center;
      color: var(--fg-muted);
      font-size: 14px;
    }}

    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        transition-duration: 0.01ms !important;
        animation-duration: 0.01ms !important;
      }}
    }}
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">Skip to main content</a>
  <nav class="topbar" aria-label="Brand and theme switcher">
    <div class="topbar-inner">
      <div class="ctrl-group" role="group" aria-label="Select brand theme">
{brand_buttons}
      </div>
      <div class="ctrl-group" role="group" aria-label="Color mode">
        <button type="button" class="ctrl-btn" id="themeToggleBtn" aria-pressed="false">Switch to Dark Mode</button>
      </div>
    </div>
  </nav>

  <main id="main-content" class="page-main">
    <section class="hero" aria-label="Active brand overview">
      <p class="eyebrow">3-Tier OKLCH Multi-Brand Matrix</p>
      <h1 id="activeBrandTitle">{esc_default_name}</h1>
      <p class="lead">Core scales feed a shared semantic token contract, overridden cleanly per brand and polarity with OKLCH values. Switch brands or toggle dark mode above to inspect live contrast parity.</p>
      <div class="action-row">
        <button type="button" class="btn-primary">Primary Action</button>
        <button type="button" class="btn-secondary">Secondary Action</button>
        <span class="status-badge badge-pass">Pass Token</span>
        <span class="status-badge badge-fail">Fail Token</span>
      </div>
    </section>

    <section aria-label="Semantic architecture tiers">
      <h2>3-Tier Token Architecture</h2>
      <div class="cards-grid">
        <article class="info-card">
          <h3>Tier 1: Core</h3>
          <p class="muted-note">Shared spacing, radius, and typography scales declared once on :root across every brand.</p>
        </article>
        <article class="info-card">
          <h3>Tier 2: Semantic</h3>
          <p class="muted-note">Stable contract variables (--bg, --surface, --fg, --accent, --border, --focus-ring, --pass-fg, --fail-fg).</p>
        </article>
        <article class="info-card">
          <h3>Tier 3: Brand Override</h3>
          <p class="muted-note">Per-brand [data-brand] and [data-brand][data-theme="dark"] selectors emitted in OKLCH space.</p>
        </article>
      </div>
    </section>

    <section aria-label="Core semantic contract swatches">
      <h2>Shared Semantic Contract</h2>
      <div class="swatch-grid">
{swatch_items}
      </div>
    </section>

    <section aria-label="Contrast verification matrix">
      <h2>WCAG 2.1 and APCA-W3 Contrast Matrix</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Brand</th>
              <th>Mode</th>
              <th>Pair</th>
              <th>WCAG 2.1</th>
              <th>APCA Lc</th>
              <th>AA Status</th>
            </tr>
          </thead>
          <tbody>
{rows_html}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="page-footer">
    Generated offline by yf-design v5.50.0 multi-brand theme matrix generator.
  </footer>

  <script>
    (function () {{
      var root = document.documentElement;
      var titleEl = document.getElementById("activeBrandTitle");
      var brandBtns = document.querySelectorAll(".brand-btn");
      var themeBtn = document.getElementById("themeToggleBtn");

      brandBtns.forEach(function (btn) {{
        btn.addEventListener("click", function () {{
          var nextBrand = btn.getAttribute("data-select-brand");
          root.setAttribute("data-brand", nextBrand);
          brandBtns.forEach(function (other) {{
            other.setAttribute("aria-pressed", other === btn ? "true" : "false");
          }});
          if (titleEl) {{
            titleEl.textContent = btn.textContent;
          }}
        }});
      }});

      if (themeBtn) {{
        themeBtn.addEventListener("click", function () {{
          var isDark = root.getAttribute("data-theme") === "dark";
          var nextTheme = isDark ? "light" : "dark";
          root.setAttribute("data-theme", nextTheme);
          themeBtn.setAttribute("aria-pressed", nextTheme === "dark" ? "true" : "false");
          themeBtn.textContent = nextTheme === "dark" ? "Switch to Light Mode" : "Switch to Dark Mode";
        }});
      }}
    }})();
  </script>
</body>
</html>
"""


def build_multi_brand_matrix(
    brands: list[dict[str, Any]],
    out_dir: Path | str,
) -> dict[str, Any]:
    """Generate a 3-tier multi-brand theme matrix and offline preview.

    Outputs under out_dir:
      - multi-brand-tokens.css
      - brands/<id>.dtcg.json
      - contrast_matrix.json
      - multi-brand-preview.html
    """
    if not isinstance(brands, list) or len(brands) < 2:
        raise ValueError("build_multi_brand_matrix requires at least 2 brand entries.")

    normalized = [_normalize_brand_entry(b, i) for i, b in enumerate(brands)]
    seen_ids: set[str] = set()
    for entry in normalized:
        if entry["id"] in seen_ids:
            raise ValueError(f"Duplicate brand id: {entry['id']!r}")
        seen_ids.add(entry["id"])

    resolved_brands = [_resolve_brand_bundle(entry) for entry in normalized]

    target_dir = Path(out_dir).resolve()
    brands_dir = target_dir / "brands"
    brands_dir.mkdir(parents=True, exist_ok=True)

    tokens_css = _build_multi_brand_css(resolved_brands)
    css_path = target_dir / "multi-brand-tokens.css"
    css_path.write_text(tokens_css, encoding="utf-8")

    dtcg_files: dict[str, str] = {}
    for b in resolved_brands:
        dtcg_payload = _build_brand_dtcg_payload(b)
        dtcg_path = brands_dir / f"{b['id']}.dtcg.json"
        write_json(dtcg_path, dtcg_payload)
        dtcg_files[b["id"]] = str(dtcg_path)

    contrast_matrix = _build_contrast_matrix(resolved_brands)
    contrast_path = target_dir / "contrast_matrix.json"
    write_json(contrast_path, contrast_matrix)

    preview_html = _render_preview_html(resolved_brands, tokens_css, contrast_matrix)
    preview_path = target_dir / "multi-brand-preview.html"
    preview_path.write_text(preview_html, encoding="utf-8")

    # Export W3C DTCG 2025.10 Resolver Module under tokens_resolver/
    resolver_dir = target_dir / "tokens_resolver"
    resolver_dir.mkdir(parents=True, exist_ok=True)
    default_brand = resolved_brands[0]
    core_payload = {
        "$description": "Shared core design tokens (spacing, radius, typography)",
        "core": {
            "spacing": {
                name: {"$type": "dimension", "$value": val, "$description": desc}
                for name, val, desc in SPACING_SCALE
            },
            "radius": {
                name: {"$type": "dimension", "$value": val, "$description": desc}
                for name, val, desc in RADIUS_SCALE
            },
            "typography": {
                "font-display": {"$type": "fontFamily", "$value": default_brand["fonts"]["display"]},
                "font-sans": {"$type": "fontFamily", "$value": default_brand["fonts"]["sans"]},
                "font-mono": {"$type": "fontFamily", "$value": MONO_FONT_STACK},
                "size": {
                    name: {
                        "$type": "dimension",
                        "$value": size_px,
                        "$description": f"{desc} (line-height {lh})",
                    }
                    for name, size_px, lh, desc in TYPE_SCALE
                },
            },
        },
    }
    write_json(resolver_dir / "core.tokens.json", core_payload)

    brand_token_files: dict[str, dict[str, str]] = {}
    for b in resolved_brands:
        bid = b["id"]
        brand_token_files[bid] = {}
        for mode_name, var_key in (("light", "light_vars"), ("dark", "dark_vars")):
            mode_vars = b[var_key]
            mode_payload = {
                "$description": f"{b['name']} ({mode_name}) semantic tokens",
                "semantic": {
                    css_key.lstrip("-"): {
                        "$type": "color",
                        "$value": mode_vars[css_key],
                        "$description": f"{b['name']} {mode_name} {css_key.lstrip('-')} · {_oklch_desc(mode_vars[css_key])}",
                        "$extensions": {
                            "yf-design": {
                                "tier": "semantic",
                                "brand": bid,
                                "mode": mode_name,
                                "cssVar": css_key,
                                "oklch": _hex_to_oklch_css(mode_vars[css_key]),
                            }
                        },
                    }
                    for css_key in SEMANTIC_CONTRACT_VARS
                },
            }
            fname = f"{bid}.{mode_name}.tokens.json"
            write_json(resolver_dir / fname, mode_payload)
            brand_token_files[bid][mode_name] = fname

    _NEUTRAL_DARK_KEYS = tuple(
        k for k in SEMANTIC_CONTRACT_VARS
        if not k.startswith("--accent") and k != "--focus-ring"
    )
    dark_surface_payload = {
        "$description": "Shared dark surface & status override tokens (preserves active brand accent)",
        "semantic": {
            css_key.lstrip("-"): {
                "$type": "color",
                "$value": default_brand["dark_vars"][css_key],
                "$description": f"dark mode {css_key.lstrip('-')} · {_oklch_desc(default_brand['dark_vars'][css_key])}",
                "$extensions": {
                    "yf-design": {
                        "tier": "semantic",
                        "mode": "dark",
                        "cssVar": css_key,
                        "oklch": _hex_to_oklch_css(default_brand["dark_vars"][css_key]),
                    }
                },
            }
            for css_key in _NEUTRAL_DARK_KEYS
        },
    }
    dark_surface_fname = "theme.dark.tokens.json"
    write_json(resolver_dir / dark_surface_fname, dark_surface_payload)

    from .dtcg_resolver import export_multi_brand_resolver

    resolver_path = export_multi_brand_resolver(
        resolver_dir,
        brand_token_files,
        core_file="core.tokens.json",
        default_brand=default_brand["id"],
        dark_surface_file=dark_surface_fname,
    )

    return {
        "ok": True,
        "brand_count": len(resolved_brands),
        "brands": [b["id"] for b in resolved_brands],
        "all_wcag_aa_pass": contrast_matrix["all_wcag_aa_pass"],
        "resolver_json": str(resolver_path),
        "files": {
            "tokens_css": str(css_path),
            "contrast_matrix_json": str(contrast_path),
            "preview_html": str(preview_path),
            "brand_dtcg_json": dtcg_files,
            "resolver_json": str(resolver_path),
        },
    }
