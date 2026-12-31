"""yf-design v5.47.0 开源科研纯矢量生物图元库（100% MIT 手工 SVG，零外部依赖）。

提供 40 个归一化至 ``0 0 100 100`` viewBox 的 BioRender 级科学矢量图元，
覆盖 ``cellular``（8）、``molecular``（10）、``therapeutics``（8）、
``organs``（6）、``lab``（8）五大类别。所有图元均支持主题色参数化
（``primary`` / ``accent`` / ``fill`` / ``stroke``），不含外部 URL 与
重复 ``<defs>`` ID，可安全嵌入任意 SVG 画布并通过 ``ElementTree`` 校验。

MIT License - Copyright (c) yf-design contributors.
"""
from __future__ import annotations

import html
import math
from pathlib import Path
from typing import Callable

try:
    from palette import ALL_PALETTES
except ImportError:  # pragma: no cover - fallback when loaded outside scripts/
    ALL_PALETTES = {
        "academic-paper": {
            "polarity": "light",
            "bg": "#FFFFFF",
            "ink": "#1A1C20",
            "accent": "#1F4E79",
        },
        "warm-editorial": {
            "polarity": "light",
            "bg": "#F6F2EA",
            "ink": "#1D1916",
            "accent": "#B84A27",
        },
        "celadon-craft": {
            "polarity": "light",
            "bg": "#F3F5F2",
            "ink": "#18221D",
            "accent": "#1F5E51",
        },
    }

DEFAULT_PRIMARY = "#1F4E79"
DEFAULT_ACCENT = "#C05621"
DEFAULT_FILL = "#E8EFF5"
DEFAULT_STROKE = "#1A1C20"

PRIMITIVE_CATEGORIES: tuple[str, ...] = (
    "cellular",
    "molecular",
    "therapeutics",
    "organs",
    "lab",
)

PrimitiveBuilder = Callable[[str, str, str, str], str]


def _esc(val: object) -> str:
    """Escape any value for safe placement in XML/SVG attributes or text."""
    return html.escape(str(val), quote=True)


# ---------------------------------------------------------------------------
# 1. cellular (8)
# ---------------------------------------------------------------------------


def _cell_eukaryote(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<path d="M50 11 C74 10 90 25 89 49 C90 74 73 89 49 88 '
        f'C26 90 10 73 11 50 C10 26 26 11 50 11 Z" '
        f'fill="{f}" stroke="{p}" stroke-width="2.6" stroke-linejoin="round"/>'
        f'<path d="M50 16 C71 15 84 28 84 49 C85 70 70 84 49 83 '
        f'C29 84 16 70 16 50 C16 29 30 16 50 16 Z" '
        f'fill="none" stroke="{p}" stroke-opacity="0.28" stroke-width="1.2"/>'
        # Nucleus + nucleolus
        f'<circle cx="43" cy="48" r="15" fill="{p}" fill-opacity="0.22" '
        f'stroke="{p}" stroke-width="2"/>'
        f'<circle cx="40" cy="46" r="5.2" fill="{p}" fill-opacity="0.78"/>'
        # ER folds
        f'<path d="M29 61 C36 69 51 70 59 62" fill="none" stroke="{a}" '
        f'stroke-width="2.2" stroke-linecap="round"/>'
        f'<path d="M33 67 C40 73 51 74 58 68" fill="none" stroke="{a}" '
        f'stroke-opacity="0.7" stroke-width="1.8" stroke-linecap="round"/>'
        # Mitochondria
        f'<g transform="translate(69,36) rotate(32)">'
        f'<ellipse cx="0" cy="0" rx="8.5" ry="4.5" fill="{a}" fill-opacity="0.26" '
        f'stroke="{a}" stroke-width="1.6"/>'
        f'<path d="M-5 0 L-3 -2 L-1 2 L1 -2 L3 2 L5 0" fill="none" '
        f'stroke="{a}" stroke-width="1.1"/></g>'
        f'<g transform="translate(66,68) rotate(-25)">'
        f'<ellipse cx="0" cy="0" rx="7.5" ry="4" fill="{a}" fill-opacity="0.26" '
        f'stroke="{a}" stroke-width="1.5"/>'
        f'<path d="M-4.5 0 L-2.5 -1.8 L0 1.8 L2.5 -1.8 L4.5 0" fill="none" '
        f'stroke="{a}" stroke-width="1"/></g>'
        # Vesicles
        f'<circle cx="25" cy="31" r="3.4" fill="{p}" fill-opacity="0.35" stroke="{s}" stroke-width="1"/>'
        f'<circle cx="60" cy="24" r="2.6" fill="{a}" fill-opacity="0.55" stroke="{s}" stroke-width="0.9"/>'
    )


def _lipid_bilayer(p: str, a: str, f: str, s: str) -> str:
    parts = [
        f'<rect x="6" y="28" width="88" height="44" rx="4" fill="{f}" fill-opacity="0.55"/>'
    ]
    xs = [12, 21.5, 31, 40.5, 50, 59.5, 69, 78.5, 88]
    for i, x in enumerate(xs):
        head_fill = a if i in (2, 6) else p
        # Top leaflet tails
        parts.append(
            f'<path d="M{x - 1.6:.1f} 34 C{x - 2.6:.1f} 40 {x - 0.8:.1f} 44 {x - 1.6:.1f} 49" '
            f'fill="none" stroke="{s}" stroke-opacity="0.55" stroke-width="1.3" stroke-linecap="round"/>'
            f'<path d="M{x + 1.6:.1f} 34 C{x + 0.6:.1f} 40 {x + 2.4:.1f} 44 {x + 1.6:.1f} 49" '
            f'fill="none" stroke="{s}" stroke-opacity="0.55" stroke-width="1.3" stroke-linecap="round"/>'
        )
        # Bottom leaflet tails
        parts.append(
            f'<path d="M{x - 1.6:.1f} 66 C{x - 2.6:.1f} 60 {x - 0.8:.1f} 56 {x - 1.6:.1f} 51" '
            f'fill="none" stroke="{s}" stroke-opacity="0.55" stroke-width="1.3" stroke-linecap="round"/>'
            f'<path d="M{x + 1.6:.1f} 66 C{x + 0.6:.1f} 60 {x + 2.4:.1f} 56 {x + 1.6:.1f} 51" '
            f'fill="none" stroke="{s}" stroke-opacity="0.55" stroke-width="1.3" stroke-linecap="round"/>'
        )
        # Hydrophilic headgroups
        parts.append(
            f'<circle cx="{x:.1f}" cy="31" r="4.1" fill="{head_fill}" stroke="{s}" stroke-width="1.1"/>'
            f'<circle cx="{x:.1f}" cy="69" r="4.1" fill="{head_fill}" stroke="{s}" stroke-width="1.1"/>'
        )
    return "".join(parts)


def _nucleus(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<circle cx="50" cy="50" r="36" fill="{f}" stroke="{p}" stroke-width="2.4" '
        f'stroke-dasharray="14 3.5"/>'
        f'<circle cx="50" cy="50" r="31.5" fill="{p}" fill-opacity="0.14" '
        f'stroke="{p}" stroke-width="1.6" stroke-dasharray="12 3.2"/>'
        # Chromatin waves
        f'<path d="M27 38 C34 31 41 44 48 36 C55 28 63 39 71 34" fill="none" '
        f'stroke="{p}" stroke-opacity="0.55" stroke-width="1.8" stroke-linecap="round"/>'
        f'<path d="M26 60 C34 67 42 54 50 63 C58 71 67 59 74 64" fill="none" '
        f'stroke="{p}" stroke-opacity="0.55" stroke-width="1.8" stroke-linecap="round"/>'
        f'<path d="M31 50 C39 45 45 55 56 49" fill="none" '
        f'stroke="{s}" stroke-opacity="0.35" stroke-width="1.4" stroke-linecap="round"/>'
        # Nucleolus
        f'<circle cx="57" cy="46" r="10.5" fill="{a}" fill-opacity="0.82" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="54" cy="43" r="3" fill="{f}" fill-opacity="0.45"/>'
    )


def _mitochondrion(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<g transform="translate(50,50) rotate(-22)">'
        f'<rect x="-39" y="-21" width="78" height="42" rx="21" '
        f'fill="{f}" stroke="{a}" stroke-width="3"/>'
        f'<path d="M-31 -4 C-31 -14 -20 -15 -18 -5 L-18 8 C-18 14 -10 14 -10 8 '
        f'L-10 -8 C-10 -14 -2 -14 -2 -8 L-2 9 C-2 15 6 15 6 9 '
        f'L6 -8 C6 -14 14 -14 14 -8 L14 8 C14 14 22 14 22 8 '
        f'L22 -6 C22 -14 31 -13 31 -4 C31 9 25 14 12 14 C-10 14 -31 14 -31 -4 Z" '
        f'fill="{a}" fill-opacity="0.22" stroke="{p}" stroke-width="2" stroke-linejoin="round"/>'
        f'<circle cx="-14" cy="-2" r="2.1" fill="{p}"/>'
        f'<circle cx="2" cy="3" r="2.1" fill="{p}"/>'
        f'<circle cx="18" cy="-1" r="2.1" fill="{a}"/>'
        f'</g>'
    )


def _er_golgi(p: str, a: str, f: str, s: str) -> str:
    return (
        # Stacked curved Golgi cisternae
        f'<path d="M24 27 C38 20 62 20 76 27 C79 29 78 34 74 33 '
        f'C61 28 39 28 26 33 C22 34 21 29 24 27 Z" '
        f'fill="{p}" fill-opacity="0.25" stroke="{p}" stroke-width="2" stroke-linejoin="round"/>'
        f'<path d="M18 40 C36 32 64 32 82 40 C86 42 84 48 80 47 '
        f'C63 40 37 40 20 47 C16 48 14 42 18 40 Z" '
        f'fill="{p}" fill-opacity="0.4" stroke="{p}" stroke-width="2" stroke-linejoin="round"/>'
        f'<path d="M16 55 C35 46 65 46 84 55 C88 57 86 63 81 62 '
        f'C64 54 36 54 19 62 C14 63 12 57 16 55 Z" '
        f'fill="{a}" fill-opacity="0.32" stroke="{a}" stroke-width="2" stroke-linejoin="round"/>'
        f'<path d="M26 69 C40 62 60 62 74 69 C78 71 76 76 72 75 '
        f'C59 70 41 70 28 75 C24 76 22 71 26 69 Z" '
        f'fill="{a}" fill-opacity="0.52" stroke="{a}" stroke-width="2" stroke-linejoin="round"/>'
        # Budding vesicles
        f'<circle cx="15" cy="24" r="4.5" fill="{f}" stroke="{p}" stroke-width="1.8"/>'
        f'<circle cx="84" cy="26" r="3.8" fill="{f}" stroke="{p}" stroke-width="1.6"/>'
        f'<circle cx="17" cy="76" r="5" fill="{a}" fill-opacity="0.35" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="81" cy="79" r="4.4" fill="{p}" fill-opacity="0.35" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="50" cy="84" r="3.6" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
    )


def _vesicle(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<circle cx="50" cy="50" r="33" fill="{f}" stroke="{p}" stroke-width="4.2"/>'
        f'<circle cx="50" cy="50" r="27" fill="{p}" fill-opacity="0.12" '
        f'stroke="{p}" stroke-opacity="0.55" stroke-width="1.6"/>'
        # Cargo molecules inside lumen
        f'<circle cx="40" cy="42" r="6" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="60" cy="45" r="5" fill="{p}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="48" cy="60" r="5.5" fill="{a}" fill-opacity="0.72" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="37" cy="58" r="2.8" fill="{p}" fill-opacity="0.65"/>'
        f'<circle cx="58" cy="61" r="2.5" fill="{p}" fill-opacity="0.55"/>'
        # Sheen arc
        f'<path d="M31 32 A26 26 0 0 1 48 24" fill="none" stroke="#FFFFFF" '
        f'stroke-opacity="0.65" stroke-width="2.4" stroke-linecap="round"/>'
    )


def _lysosome(p: str, a: str, f: str, s: str) -> str:
    pumps = []
    for deg in (0, 60, 120, 180, 240, 300):
        rad = math.radians(deg)
        x1, y1 = 50 + 30 * math.cos(rad), 50 + 30 * math.sin(rad)
        x2, y2 = 50 + 36 * math.cos(rad), 50 + 36 * math.sin(rad)
        pumps.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{p}" stroke-width="2.8" stroke-linecap="round"/>'
        )
    return (
        f'<circle cx="50" cy="50" r="30" fill="{a}" fill-opacity="0.22" '
        f'stroke="{a}" stroke-width="2.8"/>'
        f'<circle cx="50" cy="50" r="24" fill="{f}" stroke="{a}" '
        f'stroke-opacity="0.45" stroke-width="1.2" stroke-dasharray="4 3"/>'
        + "".join(pumps)
        + f'<circle cx="42" cy="40" r="4" fill="{a}"/>'
        f'<circle cx="60" cy="41" r="3.4" fill="{p}"/>'
        f'<circle cx="52" cy="54" r="4.6" fill="{a}" fill-opacity="0.8"/>'
        f'<circle cx="38" cy="57" r="3.2" fill="{p}" fill-opacity="0.78"/>'
        f'<circle cx="63" cy="58" r="3.1" fill="{a}" fill-opacity="0.72"/>'
        f'<circle cx="48" cy="66" r="2.6" fill="{s}" fill-opacity="0.55"/>'
    )


def _t_cell(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<circle cx="50" cy="50" r="31" fill="{f}" stroke="{p}" stroke-width="2.8"/>'
        # Large round-to-kidney lymphocyte nucleus
        f'<path d="M51 28 C64 28 71 38 71 50 C71 63 63 72 50 72 '
        f'C38 72 30 63 30 51 C30 41 37 36 43 38 C48 40 46 31 51 28 Z" '
        f'fill="{p}" fill-opacity="0.52" stroke="{p}" stroke-width="1.8"/>'
        # TCR surface markers
        f'<path d="M50 19 L50 12 M50 12 L45 7 M50 12 L55 7" fill="none" '
        f'stroke="{a}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M77 35 L83 31 M83 31 L84 25 M83 31 L89 33" fill="none" '
        f'stroke="{a}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M23 65 L17 69 M17 69 L16 75 M17 69 L11 67" fill="none" '
        f'stroke="{a}" stroke-width="2.3" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<circle cx="29" cy="40" r="2.4" fill="{a}" fill-opacity="0.7"/>'
    )


# ---------------------------------------------------------------------------
# 2. molecular (10)
# ---------------------------------------------------------------------------


def _dna_helix(p: str, a: str, f: str, s: str) -> str:
    rungs = []
    for i in range(7):
        y = 16 + i * 11.2
        phase = (i - 3) * 0.85
        amp = 21 * math.sin(phase)
        x1, x2 = 50 - amp, 50 + amp
        if abs(amp) > 3.5:
            mid = (x1 + x2) / 2
            rungs.append(
                f'<line x1="{x1:.1f}" y1="{y:.1f}" x2="{mid:.1f}" y2="{y:.1f}" '
                f'stroke="{p if i % 2 == 0 else a}" stroke-width="2.6" stroke-linecap="round"/>'
                f'<line x1="{mid:.1f}" y1="{y:.1f}" x2="{x2:.1f}" y2="{y:.1f}" '
                f'stroke="{a if i % 2 == 0 else p}" stroke-width="2.6" stroke-linecap="round"/>'
            )
    return (
        "".join(rungs)
        + f'<path d="M32 10 C72 22 72 34 50 50 C28 66 28 78 68 90" '
        f'fill="none" stroke="{p}" stroke-width="4" stroke-linecap="round"/>'
        f'<path d="M68 10 C28 22 28 34 50 50 C72 66 72 78 32 90" '
        f'fill="none" stroke="{a}" stroke-width="4" stroke-linecap="round"/>'
    )


def _rna_strand(p: str, a: str, f: str, s: str) -> str:
    ticks = []
    for i, (x, y) in enumerate(
        [(16, 56), (26, 40), (36, 36), (46, 50), (56, 63), (66, 58), (76, 42), (86, 36)]
    ):
        col = p if i % 2 == 0 else a
        dy = -10 if y > 48 else 10
        ticks.append(
            f'<line x1="{x}" y1="{y}" x2="{x}" y2="{y + dy}" '
            f'stroke="{col}" stroke-width="2.8" stroke-linecap="round"/>'
            f'<circle cx="{x}" cy="{y + dy}" r="2.2" fill="{col}"/>'
        )
    return (
        "".join(ticks)
        + f'<path d="M10 62 C20 34 36 28 48 52 C60 76 74 44 90 34" '
        f'fill="none" stroke="{s}" stroke-width="3.6" stroke-linecap="round"/>'
    )


def _mrna(p: str, a: str, f: str, s: str) -> str:
    codons = "".join(
        f'<line x1="{x}" y1="50" x2="{x}" y2="41" stroke="{p if i % 2 == 0 else a}" '
        f'stroke-width="2.4" stroke-linecap="round"/>'
        for i, x in enumerate((26, 33, 40, 47, 54, 61))
    )
    poly_a = "".join(
        f'<circle cx="{x}" cy="50" r="3.4" fill="{a}" stroke="{s}" stroke-width="1"/>'
        for x in (72, 79.5, 87)
    )
    return (
        f'<rect x="21" y="46" width="44" height="8" rx="4" fill="{p}" fill-opacity="0.22" '
        f'stroke="{p}" stroke-width="1.6"/>'
        f'<line x1="14" y1="50" x2="72" y2="50" stroke="{p}" stroke-width="3.2" stroke-linecap="round"/>'
        # 5' cap
        f'<circle cx="14" cy="50" r="7" fill="{a}" stroke="{s}" stroke-width="1.5"/>'
        f'<text x="14" y="53" text-anchor="middle" font-size="7" font-weight="700" fill="#FFFFFF">5&#x2032;</text>'
        + codons
        + poly_a
    )


def _protein_blob(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<path d="M27 26 C38 14 59 14 68 27 C78 24 89 35 84 50 '
        f'C89 65 76 80 62 76 C53 87 34 86 27 72 '
        f'C14 69 12 52 20 42 C16 33 21 25 27 26 Z" '
        f'fill="{p}" fill-opacity="0.25" stroke="{p}" stroke-width="2.8" stroke-linejoin="round"/>'
        # Internal alpha-helix ribbon coil
        f'<path d="M32 54 C38 38 45 64 52 44 C59 26 65 62 72 46" '
        f'fill="none" stroke="{a}" stroke-width="4.2" stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M32 54 C38 38 45 64 52 44 C59 26 65 62 72 46" '
        f'fill="none" stroke="{f}" stroke-opacity="0.45" stroke-width="1.4" stroke-linecap="round"/>'
        f'<circle cx="33" cy="33" r="4" fill="#FFFFFF" fill-opacity="0.5"/>'
    )


def _kinase(p: str, a: str, f: str, s: str) -> str:
    return (
        # N-lobe
        f'<path d="M20 34 C20 19 36 14 52 16 C69 18 78 26 74 37 '
        f'C67 45 55 43 44 45 C32 47 20 44 20 34 Z" '
        f'fill="{p}" fill-opacity="0.3" stroke="{p}" stroke-width="2.5" stroke-linejoin="round"/>'
        # C-lobe
        f'<path d="M22 57 C36 55 49 59 62 54 C76 49 84 61 78 73 '
        f'C71 86 41 88 26 78 C17 72 15 59 22 57 Z" '
        f'fill="{p}" fill-opacity="0.55" stroke="{p}" stroke-width="2.5" stroke-linejoin="round"/>'
        # ATP pocket hinge
        f'<path d="M20 36 C12 43 12 52 21 58" fill="none" stroke="{p}" stroke-width="3" stroke-linecap="round"/>'
        # Activation loop + Phosphate badge
        f'<path d="M58 43 C74 38 82 46 76 54" fill="none" stroke="{a}" stroke-width="2.6" stroke-linecap="round"/>'
        f'<circle cx="77" cy="34" r="9.5" fill="{a}" stroke="{s}" stroke-width="1.4"/>'
        f'<text x="77" y="38" text-anchor="middle" font-size="11" font-weight="700" fill="#FFFFFF">P</text>'
    )


def _receptor_rtk(p: str, a: str, f: str, s: str) -> str:
    return (
        # Membrane band
        f'<rect x="6" y="47" width="88" height="10" rx="3" fill="{f}" stroke="{s}" stroke-opacity="0.4" stroke-width="1.3"/>'
        # Dimer stalks
        f'<rect x="35" y="25" width="7" height="53" rx="3.5" fill="{p}" stroke="{s}" stroke-width="1.3"/>'
        f'<rect x="58" y="25" width="7" height="53" rx="3.5" fill="{p}" stroke="{s}" stroke-width="1.3"/>'
        # Extracellular ligand-binding arms
        f'<ellipse cx="38.5" cy="19" rx="9" ry="7" fill="{p}" fill-opacity="0.28" stroke="{p}" stroke-width="2"/>'
        f'<ellipse cx="61.5" cy="19" rx="9" ry="7" fill="{p}" fill-opacity="0.28" stroke="{p}" stroke-width="2"/>'
        # Bound ligand diamond
        f'<polygon points="50,12 58,20 50,28 42,20" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
        # Intracellular kinase domains
        f'<rect x="29" y="68" width="19" height="16" rx="5" fill="{p}" fill-opacity="0.72" stroke="{s}" stroke-width="1.3"/>'
        f'<rect x="52" y="68" width="19" height="16" rx="5" fill="{p}" fill-opacity="0.72" stroke="{s}" stroke-width="1.3"/>'
        # Phosphorylation dots
        f'<circle cx="26" cy="79" r="5" fill="{a}" stroke="{s}" stroke-width="1"/>'
        f'<circle cx="74" cy="79" r="5" fill="{a}" stroke="{s}" stroke-width="1"/>'
    )


def _gpcr_receptor(p: str, a: str, f: str, s: str) -> str:
    helices_x = [17, 28, 39, 50, 61, 72, 83]
    parts = [
        f'<rect x="6" y="37" width="88" height="26" rx="4" fill="{f}" stroke="{s}" '
        f'stroke-opacity="0.35" stroke-width="1.4"/>'
    ]
    # Alternating loops connecting the 7 helices
    for i in range(6):
        x1, x2 = helices_x[i], helices_x[i + 1]
        if i % 2 == 0:
            parts.append(
                f'<path d="M{x1} 30 C{x1} 19 {x2} 19 {x2} 30" fill="none" '
                f'stroke="{p}" stroke-width="2.4" stroke-linecap="round"/>'
            )
        else:
            parts.append(
                f'<path d="M{x1} 70 C{x1} 81 {x2} 81 {x2} 70" fill="none" '
                f'stroke="{a}" stroke-width="2.4" stroke-linecap="round"/>'
            )
    for i, x in enumerate(helices_x):
        col = a if i == 3 else p
        parts.append(
            f'<rect x="{x - 3.6:.1f}" y="29" width="7.2" height="42" rx="3.6" '
            f'fill="{col}" stroke="{s}" stroke-width="1.2"/>'
        )
    return "".join(parts)


def _ion_channel(p: str, a: str, f: str, s: str) -> str:
    return (
        # Membrane band
        f'<rect x="6" y="38" width="88" height="24" rx="3" fill="{f}" stroke="{s}" '
        f'stroke-opacity="0.35" stroke-width="1.3"/>'
        # Left & right subunits flanking pore
        f'<path d="M22 26 C22 18 40 18 42 29 L42 71 C40 82 22 82 22 74 Z" '
        f'fill="{p}" stroke="{s}" stroke-width="1.6" stroke-linejoin="round"/>'
        f'<path d="M78 26 C78 18 60 18 58 29 L58 71 C60 82 78 82 78 74 Z" '
        f'fill="{p}" stroke="{s}" stroke-width="1.6" stroke-linejoin="round"/>'
        # Pore flow line + ions
        f'<line x1="50" y1="12" x2="50" y2="85" stroke="{a}" stroke-width="1.8" '
        f'stroke-dasharray="3 3"/>'
        f'<polygon points="46,84 54,84 50,91" fill="{a}"/>'
        f'<circle cx="50" cy="18" r="4.5" fill="{a}" stroke="{s}" stroke-width="1"/>'
        f'<circle cx="50" cy="50" r="4.5" fill="{a}" stroke="{s}" stroke-width="1"/>'
        f'<circle cx="50" cy="74" r="3.8" fill="{a}" fill-opacity="0.78" stroke="{s}" stroke-width="1"/>'
    )


def _antibody_y(p: str, a: str, f: str, s: str) -> str:
    return (
        # Heavy chains (Y backbone)
        f'<path d="M44 86 L44 51 L22 24" fill="none" stroke="{p}" stroke-width="7.5" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        f'<path d="M56 86 L56 51 L78 24" fill="none" stroke="{p}" stroke-width="7.5" '
        f'stroke-linecap="round" stroke-linejoin="round"/>'
        # Light chains (outer arms)
        f'<line x1="36" y1="53" x2="15" y2="29" stroke="{p}" stroke-opacity="0.72" '
        f'stroke-width="6.5" stroke-linecap="round"/>'
        f'<line x1="64" y1="53" x2="85" y2="29" stroke="{p}" stroke-opacity="0.72" '
        f'stroke-width="6.5" stroke-linecap="round"/>'
        # Disulfide hinge bridges
        f'<line x1="47.5" y1="55" x2="52.5" y2="55" stroke="{s}" stroke-width="1.8"/>'
        f'<line x1="47.5" y1="60" x2="52.5" y2="60" stroke="{s}" stroke-width="1.8"/>'
        # Antigen-binding variable tips (accent)
        f'<circle cx="18.5" cy="24" r="6.2" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="81.5" cy="24" r="6.2" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
    )


def _enzyme_pac(p: str, a: str, f: str, s: str) -> str:
    return (
        # Pac-Man enzyme body with active site cleft
        f'<path d="M47 50 L73 30 A33 33 0 1 0 73 70 Z" '
        f'fill="{p}" fill-opacity="0.86" stroke="{s}" stroke-width="2" stroke-linejoin="round"/>'
        # Active site subtle highlight
        f'<circle cx="42" cy="31" r="3.4" fill="{f}" fill-opacity="0.85"/>'
        # Complementary substrate wedge entering cleft
        f'<polygon points="62,50 86,34 86,66" fill="{a}" stroke="{s}" stroke-width="1.6" stroke-linejoin="round"/>'
    )


# ---------------------------------------------------------------------------
# 3. therapeutics (8)
# ---------------------------------------------------------------------------


def _nanoparticle(p: str, a: str, f: str, s: str) -> str:
    spikes = []
    for deg in range(0, 360, 30):
        rad = math.radians(deg)
        x1, y1 = 50 + 27 * math.cos(rad), 50 + 27 * math.sin(rad)
        x2, y2 = 50 + 38 * math.cos(rad), 50 + 38 * math.sin(rad)
        spikes.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{p}" stroke-width="1.9" stroke-linecap="round"/>'
            f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="2.6" fill="{a}"/>'
        )
    return (
        "".join(spikes)
        + f'<circle cx="50" cy="50" r="27" fill="{f}" stroke="{p}" stroke-width="2.6"/>'
        f'<circle cx="50" cy="50" r="21" fill="{p}" fill-opacity="0.22" stroke="{p}" stroke-width="1.3"/>'
        # Encapsulated payload
        f'<circle cx="43" cy="44" r="4.2" fill="{a}"/>'
        f'<circle cx="57" cy="43" r="3.8" fill="{p}"/>'
        f'<circle cx="50" cy="56" r="4.4" fill="{a}"/>'
        f'<circle cx="40" cy="57" r="2.6" fill="{p}"/>'
        f'<circle cx="60" cy="56" r="2.8" fill="{p}"/>'
    )


def _liposome(p: str, a: str, f: str, s: str) -> str:
    beads = []
    for deg in range(0, 360, 24):
        rad = math.radians(deg)
        ox, oy = 50 + 35 * math.cos(rad), 50 + 35 * math.sin(rad)
        ix, iy = 50 + 25 * math.cos(rad), 50 + 25 * math.sin(rad)
        beads.append(
            f'<line x1="{ix:.1f}" y1="{iy:.1f}" x2="{ox:.1f}" y2="{oy:.1f}" '
            f'stroke="{s}" stroke-opacity="0.45" stroke-width="1.2"/>'
            f'<circle cx="{ox:.1f}" cy="{oy:.1f}" r="3.3" fill="{p}" stroke="{s}" stroke-width="0.9"/>'
            f'<circle cx="{ix:.1f}" cy="{iy:.1f}" r="2.6" fill="{p}" fill-opacity="0.72" stroke="{s}" stroke-width="0.8"/>'
        )
    return (
        f'<circle cx="50" cy="50" r="30" fill="{f}" stroke="none"/>'
        + "".join(beads)
        + f'<circle cx="45" cy="45" r="4" fill="{a}"/>'
        f'<circle cx="56" cy="53" r="4.2" fill="{a}"/>'
        f'<circle cx="47" cy="59" r="2.8" fill="{p}"/>'
    )


def _small_molecule(p: str, a: str, f: str, s: str) -> str:
    return (
        # Fused aromatic ring
        f'<polygon points="34,34 50,25 66,34 66,52 50,61 34,52" '
        f'fill="{f}" stroke="{s}" stroke-width="2.6" stroke-linejoin="round"/>'
        # Double bonds inside hexagon
        f'<line x1="39" y1="37" x2="50" y2="31" stroke="{p}" stroke-width="1.9"/>'
        f'<line x1="61" y1="37" x2="61" y2="49" stroke="{p}" stroke-width="1.9"/>'
        f'<line x1="39" y1="49" x2="50" y2="55" stroke="{p}" stroke-width="1.9"/>'
        # Substituent branches
        f'<line x1="66" y1="34" x2="81" y2="25" stroke="{s}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<line x1="34" y1="52" x2="18" y2="61" stroke="{s}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<line x1="50" y1="61" x2="50" y2="79" stroke="{s}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<line x1="50" y1="25" x2="50" y2="14" stroke="{s}" stroke-width="2.4" stroke-linecap="round"/>'
        # Heteroatom nodes
        f'<circle cx="81" cy="25" r="6" fill="{a}" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="18" cy="61" r="6" fill="{p}" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="50" cy="79" r="5.6" fill="{a}" stroke="{s}" stroke-width="1.4"/>'
        f'<circle cx="50" cy="14" r="5.2" fill="{p}" stroke="{s}" stroke-width="1.4"/>'
    )


def _crispr_cas9(p: str, a: str, f: str, s: str) -> str:
    return (
        # Cas9 bilobed nuclease body
        f'<path d="M22 36 C24 18 52 14 70 24 C86 33 88 64 70 76 '
        f'C52 86 24 80 20 62 C18 52 30 49 22 36 Z" '
        f'fill="{p}" fill-opacity="0.28" stroke="{p}" stroke-width="2.6" stroke-linejoin="round"/>'
        # Target DNA duplex running horizontally
        f'<line x1="8" y1="50" x2="92" y2="50" stroke="{s}" stroke-width="3" stroke-linecap="round"/>'
        f'<line x1="8" y1="57" x2="92" y2="57" stroke="{p}" stroke-width="3" stroke-linecap="round"/>'
        # sgRNA hairpin guide
        f'<path d="M28 50 L62 50 C68 50 68 33 58 33 C50 33 50 40 58 40 L63 40" '
        f'fill="none" stroke="{a}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/>'
        # Cut notch marks
        f'<line x1="48" y1="44" x2="48" y2="49" stroke="{a}" stroke-width="2.4"/>'
        f'<line x1="48" y1="58" x2="48" y2="63" stroke="{a}" stroke-width="2.4"/>'
    )


def _virus_capsid(p: str, a: str, f: str, s: str) -> str:
    spikes = []
    for deg in range(0, 360, 45):
        rad = math.radians(deg)
        x1, y1 = 50 + 27 * math.cos(rad), 50 + 27 * math.sin(rad)
        x2, y2 = 50 + 39 * math.cos(rad), 50 + 39 * math.sin(rad)
        spikes.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{a}" stroke-width="2.4" stroke-linecap="round"/>'
            f'<circle cx="{x2:.1f}" cy="{y2:.1f}" r="3.4" fill="{a}" stroke="{s}" stroke-width="0.9"/>'
        )
    return (
        "".join(spikes)
        # Icosahedral hexagon capsid
        + f'<polygon points="50,21 75,35.5 75,64.5 50,79 25,64.5 25,35.5" '
        f'fill="{f}" stroke="{p}" stroke-width="2.8" stroke-linejoin="round"/>'
        f'<polygon points="50,21 75,64.5 25,64.5" fill="{p}" fill-opacity="0.16" '
        f'stroke="{p}" stroke-opacity="0.55" stroke-width="1.3"/>'
        f'<line x1="50" y1="21" x2="50" y2="79" stroke="{p}" stroke-opacity="0.35" stroke-width="1.2"/>'
        # Inner nucleic acid coil
        f'<path d="M40 50 C44 40 56 40 58 50 C56 60 44 60 42 52" fill="none" '
        f'stroke="{a}" stroke-width="2.3" stroke-linecap="round"/>'
    )


def _bacterium(p: str, a: str, f: str, s: str) -> str:
    return (
        # Trailing flagellum
        f'<path d="M72 48 C82 36 88 58 94 45" fill="none" stroke="{a}" '
        f'stroke-width="2.6" stroke-linecap="round"/>'
        # Capsule cell body
        f'<rect x="14" y="34" width="58" height="32" rx="16" '
        f'fill="{f}" stroke="{p}" stroke-width="3"/>'
        f'<rect x="19" y="39" width="48" height="22" rx="11" '
        f'fill="{p}" fill-opacity="0.16" stroke="{p}" stroke-opacity="0.45" stroke-width="1.2"/>'
        # Nucleoid DNA loop
        f'<path d="M27 50 C31 43 39 57 44 48 C48 42 54 54 58 49" fill="none" '
        f'stroke="{p}" stroke-width="2.1" stroke-linecap="round"/>'
        # Plasmid ring
        f'<circle cx="60" cy="54" r="3" fill="none" stroke="{a}" stroke-width="1.5"/>'
        # Short pili hairs
        f'<line x1="25" y1="34" x2="22" y2="27" stroke="{s}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<line x1="40" y1="34" x2="40" y2="26" stroke="{s}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<line x1="56" y1="34" x2="59" y2="27" stroke="{s}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<line x1="31" y1="66" x2="29" y2="73" stroke="{s}" stroke-width="1.5" stroke-linecap="round"/>'
        f'<line x1="51" y1="66" x2="53" y2="73" stroke="{s}" stroke-width="1.5" stroke-linecap="round"/>'
    )


def _exosome(p: str, a: str, f: str, s: str) -> str:
    markers = []
    for deg in (25, 115, 205, 295):
        rad = math.radians(deg)
        x, y = 50 + 30 * math.cos(rad), 50 + 30 * math.sin(rad)
        markers.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.2" fill="{a}" stroke="{s}" stroke-width="1.1"/>'
        )
    return (
        f'<circle cx="50" cy="50" r="30" fill="{f}" stroke="{p}" stroke-width="3.2"/>'
        f'<circle cx="50" cy="50" r="24" fill="{p}" fill-opacity="0.14" stroke="{p}" stroke-opacity="0.45" stroke-width="1.2"/>'
        # Inner miRNA hairpin + cargo dots
        f'<path d="M36 52 C40 40 50 40 52 50 C54 58 60 58 64 49" fill="none" '
        f'stroke="{a}" stroke-width="2.4" stroke-linecap="round"/>'
        f'<circle cx="44" cy="60" r="3.4" fill="{p}"/>'
        f'<circle cx="58" cy="40" r="2.8" fill="{p}" fill-opacity="0.72"/>'
        + "".join(markers)
    )


def _car_t_receptor(p: str, a: str, f: str, s: str) -> str:
    return (
        # Membrane bar
        f'<rect x="10" y="49" width="80" height="9" rx="3" fill="{f}" stroke="{s}" '
        f'stroke-opacity="0.4" stroke-width="1.3"/>'
        # Extracellular scFv connected domains
        f'<rect x="33" y="13" width="14" height="19" rx="6" fill="{a}" stroke="{s}" stroke-width="1.4"/>'
        f'<rect x="53" y="13" width="14" height="19" rx="6" fill="{a}" fill-opacity="0.78" stroke="{s}" stroke-width="1.4"/>'
        f'<path d="M40 13 C40 7 60 7 60 13" fill="none" stroke="{s}" stroke-width="1.8" stroke-linecap="round"/>'
        # Hinge & transmembrane stalk
        f'<rect x="46.5" y="32" width="7" height="31" rx="3.5" fill="{p}" stroke="{s}" stroke-width="1.3"/>'
        # Intracellular co-stimulatory + CD3z tail segments
        f'<rect x="41" y="63" width="18" height="11" rx="4" fill="{p}" fill-opacity="0.78" stroke="{s}" stroke-width="1.3"/>'
        f'<rect x="41" y="77" width="18" height="11" rx="4" fill="{a}" fill-opacity="0.88" stroke="{s}" stroke-width="1.3"/>'
    )


# ---------------------------------------------------------------------------
# 4. organs (6)
# ---------------------------------------------------------------------------


def _mouse_model(p: str, a: str, f: str, s: str) -> str:
    return (
        # Curved tail
        f'<path d="M74 61 C85 61 91 52 87 43 C84 36 88 31 92 30" '
        f'fill="none" stroke="{s}" stroke-opacity="0.65" stroke-width="2.4" stroke-linecap="round"/>'
        # Body silhouette
        f'<path d="M16 61 C18 49 28 40 44 38 C60 36 74 44 76 58 '
        f'C77 65 71 68 62 68 L26 68 C19 68 15 65 16 61 Z" '
        f'fill="{f}" stroke="{p}" stroke-width="2.6" stroke-linejoin="round"/>'
        # Rounded ear
        f'<circle cx="31" cy="39" r="7.5" fill="{f}" stroke="{p}" stroke-width="2.3"/>'
        f'<circle cx="31" cy="39" r="3.6" fill="{a}" fill-opacity="0.55"/>'
        # Eye & nose
        f'<circle cx="24" cy="54" r="2.2" fill="{s}"/>'
        f'<circle cx="15" cy="60" r="2.4" fill="{a}"/>'
        # Paws
        f'<line x1="33" y1="68" x2="31" y2="74" stroke="{p}" stroke-width="3" stroke-linecap="round"/>'
        f'<line x1="60" y1="68" x2="62" y2="74" stroke="{p}" stroke-width="3" stroke-linecap="round"/>'
    )


def _brain(p: str, a: str, f: str, s: str) -> str:
    return (
        # Brainstem
        f'<path d="M46 70 L46 84 C46 87 54 87 54 84 L54 70" '
        f'fill="{f}" stroke="{p}" stroke-width="2.3"/>'
        # Cerebellum
        f'<ellipse cx="64" cy="67" rx="13" ry="9" fill="{a}" fill-opacity="0.28" '
        f'stroke="{a}" stroke-width="2.2"/>'
        f'<line x1="56" y1="67" x2="72" y2="67" stroke="{a}" stroke-opacity="0.65" stroke-width="1.3"/>'
        # Cerebrum outline
        f'<path d="M23 58 C14 55 13 40 24 36 C24 23 39 17 50 22 '
        f'C62 17 78 24 79 38 C87 43 85 57 74 60 C64 64 36 65 23 58 Z" '
        f'fill="{f}" stroke="{p}" stroke-width="2.6" stroke-linejoin="round"/>'
        # Gyri folds
        f'<path d="M31 36 C38 30 43 42 51 35 C59 29 66 40 72 35" '
        f'fill="none" stroke="{p}" stroke-width="2" stroke-linecap="round"/>'
        f'<path d="M27 49 C36 44 43 54 54 48 C62 43 68 52 75 48" '
        f'fill="none" stroke="{p}" stroke-opacity="0.72" stroke-width="1.9" stroke-linecap="round"/>'
    )


def _heart(p: str, a: str, f: str, s: str) -> str:
    return (
        # Aorta arch
        f'<path d="M44 35 C44 19 64 18 64 33" fill="none" stroke="{a}" '
        f'stroke-width="7.5" stroke-linecap="round"/>'
        # Vena cava stub
        f'<rect x="31" y="21" width="9" height="19" rx="3" fill="{p}" stroke="{s}" stroke-width="1.2"/>'
        # Heart body
        f'<path d="M50 84 C26 67 19 48 26 35 C31 26 44 26 50 35 '
        f'C56 26 69 26 74 35 C81 48 74 67 50 84 Z" '
        f'fill="{a}" fill-opacity="0.82" stroke="{s}" stroke-width="2.2" stroke-linejoin="round"/>'
        # Subtle coronary vessel curve
        f'<path d="M49 42 C48 53 41 61 38 69" fill="none" stroke="{f}" '
        f'stroke-opacity="0.85" stroke-width="2" stroke-linecap="round"/>'
        f'<path d="M46 53 C53 56 58 62 61 69" fill="none" stroke="{f}" '
        f'stroke-opacity="0.75" stroke-width="1.6" stroke-linecap="round"/>'
    )


def _lung(p: str, a: str, f: str, s: str) -> str:
    return (
        # Trachea + bronchi
        f'<rect x="46" y="14" width="8" height="27" rx="3" fill="{f}" stroke="{p}" stroke-width="2.2"/>'
        f'<line x1="46" y1="21" x2="54" y2="21" stroke="{p}" stroke-width="1.4"/>'
        f'<line x1="46" y1="27" x2="54" y2="27" stroke="{p}" stroke-width="1.4"/>'
        f'<line x1="46" y1="33" x2="54" y2="33" stroke="{p}" stroke-width="1.4"/>'
        # Left lobe
        f'<path d="M44 38 C32 32 16 44 16 64 C16 80 28 84 41 76 C44 74 45 50 44 38 Z" '
        f'fill="{a}" fill-opacity="0.32" stroke="{p}" stroke-width="2.5" stroke-linejoin="round"/>'
        # Right lobe
        f'<path d="M56 38 C68 32 84 44 84 64 C84 80 72 84 59 76 C56 74 55 50 56 38 Z" '
        f'fill="{a}" fill-opacity="0.32" stroke="{p}" stroke-width="2.5" stroke-linejoin="round"/>'
        # Branching airway lines
        f'<path d="M46 41 L32 54 M32 54 L26 65 M32 54 L36 66" fill="none" '
        f'stroke="{p}" stroke-opacity="0.6" stroke-width="1.8" stroke-linecap="round"/>'
        f'<path d="M54 41 L68 54 M68 54 L74 65 M68 54 L64 66" fill="none" '
        f'stroke="{p}" stroke-opacity="0.6" stroke-width="1.8" stroke-linecap="round"/>'
    )


def _liver(p: str, a: str, f: str, s: str) -> str:
    return (
        # Right & left lobes wedge
        f'<path d="M16 56 C15 36 28 24 46 25 C61 25 78 29 85 37 '
        f'C89 41 86 48 77 50 C63 53 56 59 47 68 C37 77 18 73 16 56 Z" '
        f'fill="{a}" fill-opacity="0.72" stroke="{s}" stroke-width="2.2" stroke-linejoin="round"/>'
        # Falciform groove line
        f'<path d="M52 27 C50 40 48 53 46 66" fill="none" stroke="{f}" '
        f'stroke-opacity="0.78" stroke-width="2.2" stroke-linecap="round"/>'
        # Gallbladder oval beneath
        f'<ellipse cx="59" cy="63" rx="8" ry="4.8" transform="rotate(-18 59 63)" '
        f'fill="{p}" fill-opacity="0.72" stroke="{s}" stroke-width="1.4"/>'
    )


def _tumor_mass(p: str, a: str, f: str, s: str) -> str:
    cells = [
        (36, 40, 12, a, 0.72),
        (58, 36, 13, p, 0.45),
        (67, 55, 11, a, 0.8),
        (46, 62, 13, a, 0.62),
        (30, 58, 10, p, 0.5),
        (50, 48, 11, a, 0.9),
    ]
    parts = [
        # Subtle neo-angiogenic capillary halo
        f'<path d="M14 74 C24 66 36 74 44 64" fill="none" stroke="{a}" stroke-opacity="0.55" stroke-width="1.8" stroke-linecap="round"/>',
        f'<path d="M86 30 C76 34 72 44 64 42" fill="none" stroke="{p}" stroke-opacity="0.5" stroke-width="1.8" stroke-linecap="round"/>',
    ]
    for cx, cy, r, col, op in cells:
        parts.append(
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="{col}" fill-opacity="{op}" '
            f'stroke="{s}" stroke-width="1.5"/>'
        )
    # Nuclei dots
    parts.append(
        f'<circle cx="50" cy="48" r="3.4" fill="{f}"/>'
        f'<circle cx="36" cy="40" r="3" fill="{f}"/>'
        f'<circle cx="67" cy="55" r="2.8" fill="{f}"/>'
    )
    return "".join(parts)


# ---------------------------------------------------------------------------
# 5. lab (8)
# ---------------------------------------------------------------------------


def _microtube(p: str, a: str, f: str, s: str) -> str:
    return (
        # Open hinged cap
        f'<path d="M35 20 L16 14 C13 13 11 16 12 19 L14 23 L35 26 Z" '
        f'fill="{p}" fill-opacity="0.3" stroke="{p}" stroke-width="2" stroke-linejoin="round"/>'
        # Tube body + conical bottom
        f'<path d="M36 22 L64 22 L64 56 L50 86 L36 56 Z" '
        f'fill="{f}" stroke="{p}" stroke-width="2.6" stroke-linejoin="round"/>'
        # Liquid fill
        f'<path d="M37.5 52 L62.5 52 L62.5 56 L50 83.5 L37.5 56 Z" '
        f'fill="{a}" fill-opacity="0.65"/>'
        f'<ellipse cx="50" cy="52" rx="12.5" ry="2.4" fill="{a}" fill-opacity="0.9"/>'
        # Rim collar
        f'<rect x="31" y="20" width="38" height="5" rx="2" fill="{p}" stroke="{s}" stroke-width="1.2"/>'
        # Volume tick marks
        f'<line x1="40" y1="34" x2="47" y2="34" stroke="{s}" stroke-opacity="0.6" stroke-width="1.4"/>'
        f'<line x1="40" y1="42" x2="49" y2="42" stroke="{s}" stroke-opacity="0.6" stroke-width="1.4"/>'
    )


def _petri_dish(p: str, a: str, f: str, s: str) -> str:
    return (
        # Lower dish wall
        f'<path d="M12 48 L12 62 A38 16 0 0 0 88 62 L88 48 Z" '
        f'fill="{p}" fill-opacity="0.2" stroke="{p}" stroke-width="2.4"/>'
        # Agar bed ellipse
        f'<ellipse cx="50" cy="48" rx="38" ry="16" fill="{f}" stroke="{p}" stroke-width="2.4"/>'
        f'<ellipse cx="50" cy="48" rx="33" ry="12.5" fill="{a}" fill-opacity="0.16" '
        f'stroke="{a}" stroke-opacity="0.35" stroke-width="1.1"/>'
        # Bacterial colonies
        f'<circle cx="34" cy="46" r="3.4" fill="{a}"/>'
        f'<circle cx="48" cy="42" r="2.6" fill="{p}"/>'
        f'<circle cx="62" cy="47" r="3.8" fill="{a}"/>'
        f'<circle cx="44" cy="53" r="2.9" fill="{p}"/>'
        f'<circle cx="57" cy="54" r="2.2" fill="{a}" fill-opacity="0.8"/>'
        f'<circle cx="70" cy="50" r="2.1" fill="{p}" fill-opacity="0.75"/>'
    )


def _well_plate_96(p: str, a: str, f: str, s: str) -> str:
    parts = [
        f'<rect x="10" y="24" width="80" height="52" rx="6" fill="{f}" stroke="{p}" stroke-width="2.5"/>'
    ]
    for r in range(5):
        for c in range(8):
            cx = 20 + c * 8.6
            cy = 34 + r * 8
            if (r, c) in ((0, 1), (1, 1), (1, 2), (2, 4), (3, 4), (3, 5)):
                wf = a
            elif (r, c) in ((0, 0), (2, 2), (2, 3), (4, 6), (4, 7)):
                wf = p
            else:
                wf = "#FFFFFF"
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="2.9" fill="{wf}" stroke="{s}" stroke-opacity="0.55" stroke-width="0.9"/>'
            )
    return "".join(parts)


def _microfluidic_chip(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<rect x="10" y="24" width="80" height="52" rx="8" fill="{f}" stroke="{p}" stroke-width="2.5"/>'
        # Microchannels
        f'<path d="M22 38 L36 38 L36 50 L22 50 M22 62 L36 62 L36 50 '
        f'L50 50 M50 50 L64 50 L64 38 L78 38 M64 50 L64 62 L78 62" '
        f'fill="none" stroke="{p}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
        # Mixing chamber diamond
        f'<polygon points="50,41 59,50 50,59 41,50" fill="{a}" fill-opacity="0.82" stroke="{s}" stroke-width="1.2"/>'
        # Inlet & outlet ports
        f'<circle cx="22" cy="38" r="4" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="22" cy="62" r="4" fill="{p}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="78" cy="38" r="4" fill="{p}" stroke="{s}" stroke-width="1.2"/>'
        f'<circle cx="78" cy="62" r="4" fill="{a}" stroke="{s}" stroke-width="1.2"/>'
    )


def _syringe(p: str, a: str, f: str, s: str) -> str:
    return (
        f'<g transform="translate(50,50) rotate(-42)">'
        # Needle
        f'<line x1="28" y1="0" x2="48" y2="0" stroke="{s}" stroke-width="2.1" stroke-linecap="round"/>'
        # Barrel
        f'<rect x="-18" y="-9" width="44" height="18" rx="3" fill="{f}" stroke="{p}" stroke-width="2.3"/>'
        # Liquid fill inside barrel
        f'<rect x="-2" y="-7.5" width="26.5" height="15" rx="1.5" fill="{a}" fill-opacity="0.6"/>'
        # Plunger rubber + rod + thumb flange
        f'<rect x="-5" y="-8.5" width="4" height="17" rx="1" fill="{p}"/>'
        f'<line x1="-5" y1="0" x2="-36" y2="0" stroke="{p}" stroke-width="3.2" stroke-linecap="round"/>'
        f'<line x1="-36" y1="-10" x2="-36" y2="10" stroke="{p}" stroke-width="3.6" stroke-linecap="round"/>'
        f'<line x1="-18" y1="-13" x2="-18" y2="13" stroke="{s}" stroke-width="2.4" stroke-linecap="round"/>'
        # Graduation ticks
        f'<line x1="4" y1="-9" x2="4" y2="-3" stroke="{s}" stroke-width="1.2"/>'
        f'<line x1="12" y1="-9" x2="12" y2="-3" stroke="{s}" stroke-width="1.2"/>'
        f'<line x1="20" y1="-9" x2="20" y2="-3" stroke="{s}" stroke-width="1.2"/>'
        f'</g>'
    )


def _microscope(p: str, a: str, f: str, s: str) -> str:
    return (
        # Base
        f'<rect x="20" y="76" width="60" height="10" rx="4" fill="{p}" stroke="{s}" stroke-width="1.4"/>'
        # Curved arm
        f'<path d="M62 76 C75 68 75 40 58 29" fill="none" stroke="{p}" stroke-width="7" stroke-linecap="round"/>'
        # Stage
        f'<rect x="25" y="54" width="38" height="5" rx="2" fill="{s}"/>'
        # Illuminator dot
        f'<circle cx="44" cy="73" r="4" fill="{a}"/>'
        # Tilted body tube & eyepiece
        f'<g transform="translate(46,31) rotate(22)">'
        f'<rect x="-6" y="-22" width="12" height="34" rx="2" fill="{f}" stroke="{p}" stroke-width="2.3"/>'
        f'<rect x="-8" y="-26" width="16" height="6" rx="2" fill="{p}"/>'
        f'<rect x="-4" y="12" width="8" height="9" rx="1.5" fill="{a}" stroke="{s}" stroke-width="1"/>'
        f'</g>'
    )


def _sequencer(p: str, a: str, f: str, s: str) -> str:
    return (
        # Benchtop chassis
        f'<rect x="14" y="18" width="72" height="64" rx="8" fill="{f}" stroke="{p}" stroke-width="2.6"/>'
        # Top status accent strip
        f'<rect x="14" y="18" width="72" height="10" rx="4" fill="{p}"/>'
        f'<circle cx="76" cy="23" r="2.6" fill="{a}"/>'
        # Touchscreen with mini chromatogram wave
        f'<rect x="23" y="36" width="32" height="22" rx="3" fill="{p}" fill-opacity="0.88"/>'
        f'<path d="M26 52 L31 44 L36 51 L41 40 L46 49 L52 46" fill="none" '
        f'stroke="{a}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
        # Cartridge bay door
        f'<rect x="61" y="36" width="16" height="34" rx="3" fill="{p}" fill-opacity="0.2" stroke="{p}" stroke-width="1.6"/>'
        f'<line x1="65" y1="53" x2="73" y2="53" stroke="{a}" stroke-width="2" stroke-linecap="round"/>'
        # Base feet
        f'<rect x="22" y="82" width="12" height="4" rx="1.5" fill="{s}"/>'
        f'<rect x="66" y="82" width="12" height="4" rx="1.5" fill="{s}"/>'
    )


def _chromatography(p: str, a: str, f: str, s: str) -> str:
    return (
        # Glass column
        f'<rect x="24" y="22" width="22" height="54" rx="4" fill="{f}" stroke="{p}" stroke-width="2.4"/>'
        # Packed resin bed
        f'<rect x="26.5" y="32" width="17" height="38" rx="2" fill="{p}" fill-opacity="0.28"/>'
        f'<line x1="26.5" y1="42" x2="43.5" y2="42" stroke="{p}" stroke-opacity="0.45" stroke-width="1.2"/>'
        f'<line x1="26.5" y1="52" x2="43.5" y2="52" stroke="{p}" stroke-opacity="0.45" stroke-width="1.2"/>'
        f'<line x1="26.5" y1="62" x2="43.5" y2="62" stroke="{p}" stroke-opacity="0.45" stroke-width="1.2"/>'
        # Column caps & inlet/outlet tubing
        f'<rect x="22" y="18" width="26" height="6" rx="2" fill="{p}"/>'
        f'<rect x="22" y="74" width="26" height="6" rx="2" fill="{p}"/>'
        f'<line x1="35" y1="10" x2="35" y2="18" stroke="{s}" stroke-width="2.2"/>'
        f'<line x1="35" y1="80" x2="35" y2="88" stroke="{s}" stroke-width="2.2"/>'
        # Chromatogram peak trace beside column
        f'<path d="M54 74 L88 74" stroke="{s}" stroke-width="1.6" stroke-linecap="round"/>'
        f'<path d="M54 74 L59 74 L63 54 L67 74 L73 74 L78 28 L83 74 L88 74" '
        f'fill="none" stroke="{a}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>'
    )


# ---------------------------------------------------------------------------
# Registry & Public API
# ---------------------------------------------------------------------------

_PRIMITIVES: dict[str, tuple[str, str, PrimitiveBuilder]] = {
    # cellular (8)
    "cell_eukaryote": ("cellular", "Eukaryote Cell", _cell_eukaryote),
    "lipid_bilayer": ("cellular", "Lipid Bilayer", _lipid_bilayer),
    "nucleus": ("cellular", "Nucleus", _nucleus),
    "mitochondrion": ("cellular", "Mitochondrion", _mitochondrion),
    "er_golgi": ("cellular", "ER / Golgi", _er_golgi),
    "vesicle": ("cellular", "Vesicle", _vesicle),
    "lysosome": ("cellular", "Lysosome", _lysosome),
    "t_cell": ("cellular", "T Cell", _t_cell),
    # molecular (10)
    "dna_helix": ("molecular", "DNA Helix", _dna_helix),
    "rna_strand": ("molecular", "RNA Strand", _rna_strand),
    "mrna": ("molecular", "mRNA", _mrna),
    "protein_blob": ("molecular", "Protein", _protein_blob),
    "kinase": ("molecular", "Kinase", _kinase),
    "receptor_rtk": ("molecular", "RTK Receptor", _receptor_rtk),
    "gpcr_receptor": ("molecular", "GPCR Receptor", _gpcr_receptor),
    "ion_channel": ("molecular", "Ion Channel", _ion_channel),
    "antibody_y": ("molecular", "Antibody (IgG)", _antibody_y),
    "enzyme_pac": ("molecular", "Enzyme", _enzyme_pac),
    # therapeutics (8)
    "nanoparticle": ("therapeutics", "Nanoparticle", _nanoparticle),
    "liposome": ("therapeutics", "Liposome", _liposome),
    "small_molecule": ("therapeutics", "Small Molecule", _small_molecule),
    "crispr_cas9": ("therapeutics", "CRISPR-Cas9", _crispr_cas9),
    "virus_capsid": ("therapeutics", "Virus Capsid", _virus_capsid),
    "bacterium": ("therapeutics", "Bacterium", _bacterium),
    "exosome": ("therapeutics", "Exosome", _exosome),
    "car_t_receptor": ("therapeutics", "CAR-T Receptor", _car_t_receptor),
    # organs (6)
    "mouse_model": ("organs", "Mouse Model", _mouse_model),
    "brain": ("organs", "Brain", _brain),
    "heart": ("organs", "Heart", _heart),
    "lung": ("organs", "Lung", _lung),
    "liver": ("organs", "Liver", _liver),
    "tumor_mass": ("organs", "Tumor Mass", _tumor_mass),
    # lab (8)
    "microtube": ("lab", "Microtube", _microtube),
    "petri_dish": ("lab", "Petri Dish", _petri_dish),
    "well_plate_96": ("lab", "96-Well Plate", _well_plate_96),
    "microfluidic_chip": ("lab", "Microfluidic Chip", _microfluidic_chip),
    "syringe": ("lab", "Syringe", _syringe),
    "microscope": ("lab", "Microscope", _microscope),
    "sequencer": ("lab", "Sequencer", _sequencer),
    "chromatography": ("lab", "Chromatography", _chromatography),
}


def list_primitives(category: str | None = None) -> list[str]:
    """Return primitive names, optionally filtered by category."""
    if category is None:
        return list(_PRIMITIVES.keys())
    cat = str(category).strip().lower()
    if cat not in PRIMITIVE_CATEGORIES:
        raise ValueError(
            f"Unknown primitive category {category!r}; "
            f"expected one of {', '.join(PRIMITIVE_CATEGORIES)}"
        )
    return [name for name, (c, _label, _fn) in _PRIMITIVES.items() if c == cat]


def get_primitive_inner(
    name: str,
    *,
    primary: str = DEFAULT_PRIMARY,
    accent: str = DEFAULT_ACCENT,
    fill: str = DEFAULT_FILL,
    stroke: str = DEFAULT_STROKE,
) -> str:
    """Return theme-parameterized inner SVG markup (normalized to 0 0 100 100)."""
    key = str(name).strip().lower()
    if key not in _PRIMITIVES:
        raise ValueError(
            f"Unknown primitive {name!r}; available count={len(_PRIMITIVES)}"
        )
    _cat, _label, builder = _PRIMITIVES[key]
    return builder(_esc(primary), _esc(accent), _esc(fill), _esc(stroke))


def get_primitive_svg(
    name: str,
    *,
    x: float = 0,
    y: float = 0,
    w: float = 100,
    h: float = 100,
    primary: str = DEFAULT_PRIMARY,
    accent: str = DEFAULT_ACCENT,
    fill: str = DEFAULT_FILL,
    stroke: str = DEFAULT_STROKE,
    standalone: bool = False,
) -> str:
    """Return an SVG element (or standalone XML SVG document) for a primitive."""
    inner = get_primitive_inner(
        name,
        primary=primary,
        accent=accent,
        fill=fill,
        stroke=stroke,
    )
    if standalone:
        header = '<?xml version="1.0" encoding="UTF-8"?>\n'
        return (
            f'{header}<svg xmlns="http://www.w3.org/2000/svg" '
            f'width="{_esc(w)}" height="{_esc(h)}" viewBox="0 0 100 100">'
            f"{inner}</svg>"
        )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'x="{_esc(x)}" y="{_esc(y)}" width="{_esc(w)}" height="{_esc(h)}" '
        f'viewBox="0 0 100 100">{inner}</svg>'
    )


def render_primitive_catalog_svg(
    out_svg: str | Path,
    *,
    palette_name: str = "academic-paper",
    cols: int = 8,
) -> Path:
    """Render all primitives into a single clean catalog SVG grid."""
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(
            f"Unknown palette {palette_name!r}; "
            f"expected one of {', '.join(sorted(ALL_PALETTES.keys()))}"
        )
    if cols < 1:
        raise ValueError("cols must be >= 1")

    pal = ALL_PALETTES[pal_key]
    bg = _esc(pal["bg"])
    ink = _esc(pal["ink"])
    primary = _esc(pal["accent"])
    accent = _esc(DEFAULT_ACCENT)
    is_dark = pal.get("polarity") == "dark"
    card_fill = "#1F262E" if is_dark else "#F8F9FA"
    card_border = "#394452" if is_dark else "#D8DEE6"
    icon_fill = "#24303C" if is_dark else "#E8EFF5"

    names = list_primitives()
    cell_w = 132
    cell_h = 142
    pad = 28
    header_h = 68
    rows = math.ceil(len(names) / cols)
    total_w = pad * 2 + cols * cell_w
    total_h = header_h + pad + rows * cell_h + pad

    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" '
        f'viewBox="0 0 {total_w} {total_h}">',
        f'<rect x="0" y="0" width="{total_w}" height="{total_h}" fill="{bg}"/>',
        f'<text x="{pad}" y="38" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="22" font-weight="700" fill="{ink}">'
        f'yf-design Bio Primitives Catalog ({len(names)} vector icons)</text>',
        f'<text x="{pad}" y="58" font-family="Segoe UI, Arial, sans-serif" '
        f'font-size="12" fill="{ink}" fill-opacity="0.72">'
        f'Palette: {_esc(pal_key)} | Categories: {_esc(", ".join(PRIMITIVE_CATEGORIES))}</text>',
    ]

    for idx, name in enumerate(names):
        cat, label, _fn = _PRIMITIVES[name]
        r, c = divmod(idx, cols)
        cx = pad + c * cell_w + 6
        cy = header_h + r * cell_h + 6
        cw = cell_w - 12
        ch = cell_h - 12
        inner = get_primitive_inner(
            name,
            primary=pal["accent"],
            accent=DEFAULT_ACCENT,
            fill=icon_fill,
            stroke=pal["ink"],
        )
        parts.append(
            f'<g transform="translate({cx},{cy})">'
            f'<rect x="0" y="0" width="{cw}" height="{ch}" rx="10" '
            f'fill="{card_fill}" stroke="{card_border}" stroke-width="1.2"/>'
            f'<g transform="translate({(cw - 82) / 2:.1f},8) scale(0.82)">{inner}</g>'
            f'<text x="{cw / 2:.1f}" y="{ch - 22}" text-anchor="middle" '
            f'font-family="Segoe UI, Arial, sans-serif" font-size="10.5" '
            f'font-weight="600" fill="{ink}">{_esc(label)}</text>'
            f'<text x="{cw / 2:.1f}" y="{ch - 8}" text-anchor="middle" '
            f'font-family="Consolas, monospace" font-size="8.5" '
            f'fill="{primary}">{_esc(cat)}</text>'
            f'</g>'
        )

    parts.append("</svg>")
    out_path = Path(out_svg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("".join(parts), encoding="utf-8")
    return out_path


__all__ = [
    "PRIMITIVE_CATEGORIES",
    "list_primitives",
    "get_primitive_inner",
    "get_primitive_svg",
    "render_primitive_catalog_svg",
]
