"""yf-design v5.49.0 — Josef Müller-Brockmann Swiss International Typographic Grid generator & auditor (MIT)."""
from __future__ import annotations

from html import escape
from pathlib import Path
from typing import Any

from _common import open_browser
from palette import build_base_css_tokens, resolve_theme


def _nearest_distance(value: float, targets: list[float]) -> float:
    if not targets:
        return 0.0
    return min(abs(value - t) for t in targets)


def _zone_box(
    *,
    zone_id: str,
    col_starts: list[float],
    col_ends: list[float],
    margin_px: float,
    baseline_px: float,
    col_idx_start: int,
    col_idx_end: int,
    row_idx_start: int,
    row_idx_end: int,
) -> dict[str, Any]:
    """Compute an exact pixel box and CSS grid placement for a column/baseline zone."""
    x = round(col_starts[col_idx_start], 4)
    w = round(col_ends[col_idx_end] - col_starts[col_idx_start], 4)
    y = round(margin_px + row_idx_start * baseline_px, 4)
    h = round((row_idx_end - row_idx_start) * baseline_px, 4)
    return {
        "id": zone_id,
        "x": x,
        "y": y,
        "w": w,
        "h": h,
        "col_idx_start": col_idx_start,
        "col_idx_end": col_idx_end,
        "col_start": col_idx_start + 1,
        "col_end": col_idx_end + 2,
        "row_idx_start": row_idx_start,
        "row_idx_end": row_idx_end,
        "row_start": row_idx_start + 1,
        "row_end": row_idx_end + 1,
        "col_span": col_idx_end - col_idx_start + 1,
        "row_span": row_idx_end - row_idx_start,
    }


def compute_swiss_grid_spec(
    width: int = 1080,
    height: int = 1350,
    *,
    columns: int = 12,
    margin_px: int = 60,
    gutter_px: int = 16,
    baseline_px: int = 12,
) -> dict[str, Any]:
    """Compute exact Swiss typographic grid column x-tracks, baseline y-tracks, and asymmetric focal zones."""
    w = int(width)
    h = int(height)
    cols = int(columns)
    margin = float(margin_px)
    gutter = float(gutter_px)
    baseline = float(baseline_px)

    if w <= 0 or h <= 0:
        raise ValueError(f"Canvas dimensions must be positive: {w}x{h}")
    if cols < 1:
        raise ValueError(f"columns must be >= 1, got {cols}")
    if margin < 0:
        raise ValueError(f"margin_px must be >= 0, got {margin}")
    if gutter < 0:
        raise ValueError(f"gutter_px must be >= 0, got {gutter}")
    if baseline < 1:
        raise ValueError(f"baseline_px must be >= 1, got {baseline}")

    inner_width = w - 2.0 * margin
    inner_height = h - 2.0 * margin
    if inner_width <= 0 or inner_height <= 0:
        raise ValueError("margin_px leaves no printable interior area")

    col_width = (inner_width - (cols - 1) * gutter) / cols
    if col_width <= 0:
        raise ValueError("gutter_px and columns leave non-positive col_width")

    col_starts = [round(margin + i * (col_width + gutter), 4) for i in range(cols)]
    col_ends = [round(s + col_width, 4) for s in col_starts]

    row_count = max(1, int(inner_height // baseline))
    baseline_tracks = [round(margin + r * baseline, 4) for r in range(row_count + 1)]

    # Asymmetric Josef Müller-Brockmann focal zones (proportional to columns & rows)
    def _c(frac: float) -> int:
        return max(0, min(cols - 1, round(frac * (cols - 1))))

    split_right_start = max(1, min(cols - 1, int(round(cols * 0.66)))) if cols >= 3 else 0
    split_left_end = max(0, split_right_start - 1) if cols >= 3 else cols - 1
    meta_start = max(0, min(cols - 1, int(round(cols * 0.58)))) if cols >= 3 else 0

    def _r(frac: float) -> int:
        return max(0, min(row_count, int(round(frac * row_count))))

    r_kicker_end = max(2, min(row_count, _r(0.04)))
    r_hero_start = min(row_count - 1, r_kicker_end + 1)
    r_hero_end = max(r_hero_start + 1, min(row_count, _r(0.28)))
    r_motif_start = min(row_count - 1, r_hero_end + 2)
    r_motif_end = max(r_motif_start + 1, min(row_count, _r(0.72)))
    r_body_start = min(row_count - 1, r_motif_end + 2)
    r_body_end = max(r_body_start + 1, min(row_count, _r(0.90)))
    r_footer_start = min(row_count - 1, max(r_body_end + 1, row_count - 4))
    r_footer_end = row_count

    focal_zones: dict[str, dict[str, Any]] = {
        "kicker": _zone_box(
            zone_id="kicker",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=0,
            col_idx_end=split_left_end,
            row_idx_start=0,
            row_idx_end=r_kicker_end,
        ),
        "edition": _zone_box(
            zone_id="edition",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=split_right_start,
            col_idx_end=cols - 1,
            row_idx_start=0,
            row_idx_end=r_kicker_end,
        ),
        "hero_title": _zone_box(
            zone_id="hero_title",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=0,
            col_idx_end=_c(0.88) if cols >= 4 else cols - 1,
            row_idx_start=r_hero_start,
            row_idx_end=r_hero_end,
        ),
        "geometric_motif": _zone_box(
            zone_id="geometric_motif",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=0,
            col_idx_end=split_left_end,
            row_idx_start=r_motif_start,
            row_idx_end=r_motif_end,
        ),
        "subtitle": _zone_box(
            zone_id="subtitle",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=split_right_start,
            col_idx_end=cols - 1,
            row_idx_start=r_motif_start,
            row_idx_end=min(r_motif_end, max(r_motif_start + 1, (r_motif_start + r_motif_end) // 2)),
        ),
        "body_primary": _zone_box(
            zone_id="body_primary",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=0,
            col_idx_end=max(0, meta_start - 1) if cols >= 4 else cols - 1,
            row_idx_start=r_body_start,
            row_idx_end=r_body_end,
        ),
        "meta_column": _zone_box(
            zone_id="meta_column",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=meta_start,
            col_idx_end=cols - 1,
            row_idx_start=r_body_start,
            row_idx_end=r_body_end,
        ),
        "footer_bar": _zone_box(
            zone_id="footer_bar",
            col_starts=col_starts,
            col_ends=col_ends,
            margin_px=margin,
            baseline_px=baseline,
            col_idx_start=0,
            col_idx_end=cols - 1,
            row_idx_start=r_footer_start,
            row_idx_end=r_footer_end,
        ),
    }

    return {
        "width": w,
        "height": h,
        "columns": cols,
        "margin_px": margin,
        "gutter_px": gutter,
        "baseline_px": baseline,
        "inner_width": round(inner_width, 4),
        "inner_height": round(inner_height, 4),
        "col_width": round(col_width, 4),
        "col_starts": col_starts,
        "col_ends": col_ends,
        "row_count": row_count,
        "baseline_tracks": baseline_tracks,
        "focal_zones": focal_zones,
    }


def _swiss_motif_svg(accent: str, ink: str, bg: str) -> str:
    """Zero-CDN geometric motif inspired by Zurich Tonhalle constructivist posters."""
    return (
        '<svg class="swiss-motif" viewBox="0 0 600 480" width="100%" height="100%" '
        'preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
        f'<rect x="0" y="0" width="600" height="480" fill="{escape(bg)}"/>'
        f'<circle cx="240" cy="240" r="200" fill="{escape(accent)}"/>'
        f'<circle cx="240" cy="240" r="142" fill="{escape(bg)}"/>'
        f'<circle cx="240" cy="240" r="92" fill="{escape(ink)}"/>'
        f'<rect x="240" y="40" width="320" height="40" fill="{escape(ink)}"/>'
        f'<rect x="340" y="108" width="220" height="24" fill="{escape(accent)}"/>'
        f'<rect x="240" y="216" width="320" height="48" fill="{escape(bg)}"/>'
        f'<rect x="240" y="228" width="320" height="24" fill="{escape(ink)}"/>'
        f'<rect x="392" y="300" width="168" height="140" fill="{escape(ink)}"/>'
        f'<circle cx="476" cy="370" r="44" fill="{escape(accent)}"/>'
        "</svg>"
    )


def _grid_overlay_html(spec: dict[str, Any]) -> str:
    """Build translucent red column tracks and cyan baseline rules for visual proofing."""
    cols = int(spec["columns"])
    margin = float(spec["margin_px"])
    gutter = float(spec["gutter_px"])
    baseline = float(spec["baseline_px"])
    height = float(spec["height"])
    col_divs = "".join(f'<div class="swiss-ov-col" data-col="{i + 1}"></div>' for i in range(cols))
    return (
        f'<div class="swiss-grid-overlay" data-swiss-overlay="true" aria-hidden="true" '
        f'style="padding:{margin:g}px;grid-template-columns:repeat({cols},1fr);column-gap:{gutter:g}px;'
        f'background-image:repeating-linear-gradient(to bottom,rgba(0,180,216,0.28) 0,'
        f'rgba(0,180,216,0.28) 1px,transparent 1px,transparent {baseline:g}px);'
        f'background-origin:content-box;background-clip:content-box;height:{height:g}px;">'
        f"{col_divs}</div>"
    )


def build_swiss_grid_poster(
    spec: dict[str, Any],
    out_html: Path | str,
    *,
    palette_name: str = "warm-editorial",
    show_grid_overlay: bool = False,
    title: str = "Internationale Typografie",
    subtitle: str = "Mathematische Ordnung, klare Hierarchie und asymmetrisches Gleichgewicht.",
    kicker: str = "ZÜRICH · KUNSTHALLE",
    edition: str = "NO. 012 / 2026",
    body: str = "Strict modular division across columns and baseline units yields visual tension without ornament.",
    meta: str = "12-Column Swiss Grid · Zero-CDN HTML · OKLCH Palette",
) -> dict[str, Any]:
    """Generate a museum-grade zero-CDN Swiss International Style HTML poster aligned to `spec`."""
    theme = resolve_theme(palette_name=palette_name, font_style="academic")
    if theme is None:
        raise ValueError(f"Unable to resolve palette {palette_name!r}")

    width = int(spec["width"])
    height = int(spec["height"])
    cols = int(spec["columns"])
    margin = float(spec["margin_px"])
    gutter = float(spec["gutter_px"])
    baseline = float(spec["baseline_px"])
    row_count = int(spec["row_count"])
    zones: dict[str, dict[str, Any]] = spec["focal_zones"]

    bg = str(theme["bg"])
    ink = str(theme["ink"])
    accent = str(theme["accent"])
    base_tokens_css = build_base_css_tokens(theme)

    # Compute typography scaled proportionally to baseline_px for crisp rhythm
    h1_size = max(44, int(round(baseline * 6.0)))
    h1_lh = max(h1_size, int(round(h1_size / baseline)) * int(round(baseline)))
    sub_size = max(18, int(round(baseline * 2.0)))
    sub_lh = int(round(baseline * 2.5))
    body_size = max(14, int(round(baseline * 1.5)))
    body_lh = int(round(baseline * 2.0))
    kicker_size = max(11, int(round(baseline * 1.0)))

    def _cell_style(z: dict[str, Any]) -> str:
        return (
            f"grid-column:{z['col_start']} / {z['col_end']};"
            f"grid-row:{z['row_start']} / {z['row_end']};"
        )

    overlay_markup = _grid_overlay_html(spec) if show_grid_overlay else ""
    motif_svg = _swiss_motif_svg(accent, ink, bg)

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width={width},initial-scale=1"/>
<title>{escape(title)} — Swiss Grid Poster</title>
<style>
{base_tokens_css}
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{
  width:{width}px;
  height:{height}px;
  background:{escape(bg)};
  color:{escape(ink)};
  font-family:var(--font-sans);
  overflow:hidden;
}}
.swiss-poster{{
  position:relative;
  width:{width}px;
  height:{height}px;
  background:{escape(bg)};
  color:{escape(ink)};
  display:grid;
  padding:{margin:g}px;
  grid-template-columns:repeat({cols},1fr);
  column-gap:{gutter:g}px;
  grid-template-rows:repeat({row_count},{baseline:g}px);
  row-gap:0;
  overflow:hidden;
}}
.swiss-cell{{
  min-width:0;
  min-height:0;
  overflow:hidden;
  display:flex;
  flex-direction:column;
  justify-content:flex-start;
}}
.swiss-kicker{{
  font-family:var(--font-num);
  font-size:{kicker_size}px;
  line-height:{int(round(baseline * 2))}px;
  font-weight:700;
  letter-spacing:0.14em;
  text-transform:uppercase;
  border-top:3px solid {escape(ink)};
  padding-top:{max(2, int(round(baseline * 0.5)))}px;
}}
.swiss-edition{{
  font-family:var(--font-num);
  font-size:{kicker_size}px;
  line-height:{int(round(baseline * 2))}px;
  font-weight:700;
  letter-spacing:0.1em;
  text-align:right;
  color:{escape(accent)};
  border-top:3px solid {escape(accent)};
  padding-top:{max(2, int(round(baseline * 0.5)))}px;
}}
.swiss-title{{
  font-family:var(--font-display);
  font-size:{h1_size}px;
  line-height:{h1_lh}px;
  font-weight:800;
  letter-spacing:-0.035em;
  color:{escape(ink)};
}}
.swiss-motif-wrap{{
  border-top:2px solid {escape(ink)};
  border-bottom:2px solid {escape(ink)};
  justify-content:center;
  align-items:center;
}}
.swiss-motif{{
  display:block;
  width:100%;
  height:100%;
}}
.swiss-subtitle{{
  font-family:var(--font-sans);
  font-size:{sub_size}px;
  line-height:{sub_lh}px;
  font-weight:600;
  letter-spacing:-0.01em;
  border-top:4px solid {escape(accent)};
  padding-top:{int(round(baseline))}px;
}}
.swiss-body{{
  font-family:var(--font-sans);
  font-size:{body_size}px;
  line-height:{body_lh}px;
  font-weight:400;
  color:{escape(ink)};
  border-top:1px solid {escape(ink)};
  padding-top:{int(round(baseline))}px;
}}
.swiss-meta{{
  font-family:var(--font-num);
  font-size:{kicker_size}px;
  line-height:{int(round(baseline * 1.5))}px;
  font-weight:600;
  letter-spacing:0.06em;
  text-transform:uppercase;
  color:{escape(ink)};
  border-top:1px solid {escape(ink)};
  padding-top:{int(round(baseline))}px;
}}
.swiss-footer{{
  flex-direction:row;
  justify-content:space-between;
  align-items:flex-end;
  border-top:2px solid {escape(ink)};
  font-family:var(--font-num);
  font-size:{kicker_size}px;
  line-height:{int(round(baseline * 2))}px;
  letter-spacing:0.08em;
  text-transform:uppercase;
}}
.swiss-grid-overlay{{
  position:absolute;
  inset:0;
  pointer-events:none;
  display:grid;
  z-index:99;
}}
.swiss-ov-col{{
  height:100%;
  background:rgba(220,38,38,0.09);
  border-left:1px solid rgba(220,38,38,0.45);
  border-right:1px solid rgba(220,38,38,0.45);
}}
</style>
</head>
<body>
<main class="swiss-poster" data-yf-poster data-swiss-grid="{cols}x{int(baseline)}" data-palette="{escape(palette_name)}">
  <div class="swiss-cell swiss-kicker" data-swiss-cell="kicker" data-yf-edit="kicker" style="{_cell_style(zones['kicker'])}">{escape(kicker)}</div>
  <div class="swiss-cell swiss-edition" data-swiss-cell="edition" data-yf-edit="edition" style="{_cell_style(zones['edition'])}">{escape(edition)}</div>
  <h1 class="swiss-cell swiss-title" data-swiss-cell="hero_title" data-yf-edit="title" style="{_cell_style(zones['hero_title'])}">{escape(title)}</h1>
  <div class="swiss-cell swiss-motif-wrap" data-swiss-cell="geometric_motif" style="{_cell_style(zones['geometric_motif'])}">{motif_svg}</div>
  <p class="swiss-cell swiss-subtitle" data-swiss-cell="subtitle" data-yf-edit="subtitle" style="{_cell_style(zones['subtitle'])}">{escape(subtitle)}</p>
  <p class="swiss-cell swiss-body" data-swiss-cell="body_primary" data-yf-edit="body" style="{_cell_style(zones['body_primary'])}">{escape(body)}</p>
  <div class="swiss-cell swiss-meta" data-swiss-cell="meta_column" data-yf-edit="meta" style="{_cell_style(zones['meta_column'])}">{escape(meta)}</div>
  <footer class="swiss-cell swiss-footer" data-swiss-cell="footer_bar" style="{_cell_style(zones['footer_bar'])}">
    <span data-yf-edit="footer_left">{cols} COL · {int(baseline)}PX BASELINE</span>
    <span data-yf-edit="footer_right">{width} × {height} PX</span>
  </footer>
  {overlay_markup}
</main>
</body>
</html>
"""
    target = Path(out_html)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html, encoding="utf-8")

    cells = [
        {
            "id": z["id"],
            "x": z["x"],
            "y": z["y"],
            "w": z["w"],
            "h": z["h"],
            "col_span": z["col_span"],
            "row_span": z["row_span"],
        }
        for z in zones.values()
    ]
    return {
        "out_html": str(target),
        "width": width,
        "height": height,
        "columns": cols,
        "baseline_px": baseline,
        "palette_name": palette_name,
        "show_grid_overlay": bool(show_grid_overlay),
        "cell_count": len(cells),
        "cells": cells,
    }


def audit_swiss_grid_alignment(
    elements: list[dict[str, Any]],
    grid_spec: dict[str, Any],
    *,
    tolerance_px: float = 2.0,
) -> dict[str, Any]:
    """Mathematically audit element boxes `{id, x, y, w, h}` against column tracks and baseline multiples."""
    tol = float(tolerance_px)
    col_starts = [float(v) for v in grid_spec["col_starts"]]
    col_ends = [float(v) for v in grid_spec["col_ends"]]
    margin = float(grid_spec["margin_px"])
    baseline = float(grid_spec["baseline_px"])

    def _baseline_dist(y_val: float) -> float:
        offset = y_val - margin
        nearest = round(offset / baseline) * baseline
        return round(abs(offset - nearest), 4)

    total = len(elements)
    col_snapped_count = 0
    baseline_snapped_count = 0
    fully_snapped_count = 0
    misaligned: list[dict[str, Any]] = []

    for idx, el in enumerate(elements):
        eid = str(el.get("id") or f"el_{idx}")
        x = float(el["x"])
        y = float(el["y"])
        w = float(el.get("w", el.get("width", 0.0)))
        h = float(el.get("h", el.get("height", 0.0)))

        dx_left = round(_nearest_distance(x, col_starts), 4)
        dx_right = round(_nearest_distance(x + w, col_ends), 4)
        dy_top = _baseline_dist(y)
        dy_bottom = _baseline_dist(y + h)

        col_ok = dx_left <= tol and dx_right <= tol
        base_ok = dy_top <= tol and dy_bottom <= tol

        if col_ok:
            col_snapped_count += 1
        if base_ok:
            baseline_snapped_count += 1
        if col_ok and base_ok:
            fully_snapped_count += 1
        else:
            issues: list[str] = []
            if dx_left > tol:
                issues.append(f"left edge off column start by {dx_left:.2f}px")
            if dx_right > tol:
                issues.append(f"right edge off column end by {dx_right:.2f}px")
            if dy_top > tol:
                issues.append(f"top edge off baseline by {dy_top:.2f}px")
            if dy_bottom > tol:
                issues.append(f"bottom edge off baseline by {dy_bottom:.2f}px")
            misaligned.append(
                {
                    "id": eid,
                    "col_snapped": col_ok,
                    "baseline_snapped": base_ok,
                    "dx_left": dx_left,
                    "dx_right": dx_right,
                    "dy_top": dy_top,
                    "dy_bottom": dy_bottom,
                    "issues": issues,
                }
            )

    if total == 0:
        col_snap_rate = 1.0
        baseline_snap_rate = 1.0
    else:
        col_snap_rate = round(col_snapped_count / total, 4)
        baseline_snap_rate = round(baseline_snapped_count / total, 4)

    alignment_score = round(100.0 * (0.5 * col_snap_rate + 0.5 * baseline_snap_rate), 2)
    return {
        "total": total,
        "col_snapped_count": col_snapped_count,
        "baseline_snapped_count": baseline_snapped_count,
        "fully_snapped_count": fully_snapped_count,
        "col_snap_rate": col_snap_rate,
        "baseline_snap_rate": baseline_snap_rate,
        "alignment_score": alignment_score,
        "tolerance_px": tol,
        "passed": len(misaligned) == 0,
        "misaligned": misaligned,
    }


def audit_swiss_poster_dom(
    html_path: Path | str,
    grid_spec: dict[str, Any],
    *,
    out_png: Path | str | None = None,
    tolerance_px: float = 3.0,
) -> dict[str, Any]:
    """Render HTML poster in headless Chromium, measure `[data-swiss-cell]` boxes, and optionally export PNG."""
    src = Path(html_path).resolve()
    if not src.is_file():
        raise FileNotFoundError(f"Swiss poster HTML not found: {src}")

    width = int(grid_spec["width"])
    height = int(grid_spec["height"])
    png_path_str: str | None = None

    with open_browser() as browser:
        context = browser.new_context(viewport={"width": width, "height": height}, device_scale_factor=1)
        page = context.new_page()
        page.goto(src.as_uri(), wait_until="load")
        page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
        elements: list[dict[str, Any]] = page.evaluate(
            """() => {
                const root = document.querySelector('[data-yf-poster]');
                const rr = root ? root.getBoundingClientRect() : { left: 0, top: 0 };
                return Array.from(document.querySelectorAll('[data-swiss-cell]')).map((el, i) => {
                    const r = el.getBoundingClientRect();
                    return {
                        id: el.getAttribute('data-swiss-cell') || `cell_${i}`,
                        x: Math.round((r.left - rr.left) * 1000) / 1000,
                        y: Math.round((r.top - rr.top) * 1000) / 1000,
                        w: Math.round(r.width * 1000) / 1000,
                        h: Math.round(r.height * 1000) / 1000,
                    };
                });
            }"""
        )
        if out_png is not None:
            png_target = Path(out_png)
            png_target.parent.mkdir(parents=True, exist_ok=True)
            poster_loc = page.locator("[data-yf-poster]").first
            if poster_loc.count() > 0:
                poster_loc.screenshot(path=str(png_target))
            else:
                page.screenshot(path=str(png_target), full_page=False)
            png_path_str = str(png_target)
        context.close()

    audit = audit_swiss_grid_alignment(elements, grid_spec, tolerance_px=tolerance_px)
    audit["html_path"] = str(src)
    audit["out_png"] = png_path_str
    audit["element_count"] = len(elements)
    audit["elements"] = elements
    return audit
