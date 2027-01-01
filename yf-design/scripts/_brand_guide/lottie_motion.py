"""yf-design v5.50.0 Pillar 2: Pure-Python Lottie v5.7.4 Brand Logo Motion JSON Generator.

Zero third-party dependencies (stdlib + yf-design brand_kit / palette / _brand_guide._core).
STRICT ARCHITECTURE REDLINE: Never import `poster` or `thesis_audit`.
"""
from __future__ import annotations

import html
import json
import math
from pathlib import Path
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import brand_kit
from palette import (
    ALL_PALETTES,
    _parse_hex,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    contrast_ratio,
    nudge_away_from_tailwind,
    resolve_theme,
)
from ._core import (
    _FONT_STACK_MONO,
    _FONT_STACK_SANS,
    _build_mark_inner,
    _estimate_text_width,
)

LOTTIE_PRESETS: tuple[str, ...] = ("reveal", "pulse", "orbit")
LOTTIE_VERSION = "5.7.4"


def _hex_to_lottie_rgba(hex_color: str, alpha: float = 1.0) -> list[float]:
    """Convert #RRGGBB hex string to normalized Lottie [r, g, b, a] floats."""
    r, g, b = _parse_hex(hex_color)
    return [
        round(r / 255.0, 4),
        round(g / 255.0, 4),
        round(b / 255.0, 4),
        round(max(0.0, min(1.0, float(alpha))), 4),
    ]


def _cubic_ease(
    ox: float = 0.33,
    oy: float = 0.0,
    ix: float = 0.67,
    iy: float = 1.0,
) -> tuple[dict[str, list[float]], dict[str, list[float]]]:
    """Return Lottie cubic-bezier easing handles (out tangent o, in tangent i)."""
    return {"x": [round(ox, 4)], "y": [round(oy, 4)]}, {"x": [round(ix, 4)], "y": [round(iy, 4)]}


def _kf_scalar(
    t: int,
    start_val: float,
    end_val: float | None = None,
    *,
    ox: float = 0.25,
    oy: float = 0.1,
    ix: float = 0.25,
    iy: float = 1.0,
) -> dict[str, Any]:
    """Build a single Lottie scalar keyframe entry."""
    kf: dict[str, Any] = {"t": int(t), "s": [round(float(start_val), 3)]}
    if end_val is not None:
        o, i = _cubic_ease(ox, oy, ix, iy)
        kf["o"] = o
        kf["i"] = i
        kf["e"] = [round(float(end_val), 3)]
    return kf


def _kf_vec(
    t: int,
    start_vec: list[float],
    end_vec: list[float] | None = None,
    *,
    ox: float = 0.25,
    oy: float = 0.1,
    ix: float = 0.25,
    iy: float = 1.0,
) -> dict[str, Any]:
    """Build a single Lottie 2D/3D vector keyframe entry (position/scale)."""
    kf: dict[str, Any] = {"t": int(t), "s": [round(float(v), 3) for v in start_vec]}
    if end_vec is not None:
        o, i = _cubic_ease(ox, oy, ix, iy)
        kf["o"] = o
        kf["i"] = i
        kf["e"] = [round(float(v), 3) for v in end_vec]
    return kf


def _static_prop(val: float | list[float]) -> dict[str, Any]:
    return {"a": 0, "k": val}


def _animated_prop(kfs: list[dict[str, Any]]) -> dict[str, Any]:
    return {"a": 1, "k": kfs}


def _shape_tr(
    pos: list[float] | None = None,
    scale: list[float] | None = None,
    rot: float = 0.0,
    opacity: float = 100.0,
) -> dict[str, Any]:
    """Build a Lottie shape group transform ('tr') item."""
    return {
        "ty": "tr",
        "nm": "Transform",
        "a": _static_prop([0, 0]),
        "p": _static_prop(pos if pos is not None else [0, 0]),
        "s": _static_prop(scale if scale is not None else [100, 100]),
        "r": _static_prop(rot),
        "o": _static_prop(opacity),
        "sk": _static_prop(0),
        "sa": _static_prop(0),
    }


def _shape_ellipse(name: str, cx: float, cy: float, w: float, h: float) -> dict[str, Any]:
    return {
        "ty": "el",
        "nm": name,
        "d": 1,
        "p": _static_prop([round(cx, 2), round(cy, 2)]),
        "s": _static_prop([round(w, 2), round(h, 2)]),
    }


def _shape_rect(name: str, cx: float, cy: float, w: float, h: float, radius: float = 0.0) -> dict[str, Any]:
    return {
        "ty": "rc",
        "nm": name,
        "d": 1,
        "p": _static_prop([round(cx, 2), round(cy, 2)]),
        "s": _static_prop([round(w, 2), round(h, 2)]),
        "r": _static_prop(round(radius, 2)),
    }


def _shape_path(
    name: str,
    vertices: list[list[float]],
    in_tangents: list[list[float]] | None = None,
    out_tangents: list[list[float]] | None = None,
    closed: bool = True,
) -> dict[str, Any]:
    n = len(vertices)
    ins = in_tangents if in_tangents is not None else [[0, 0]] * n
    outs = out_tangents if out_tangents is not None else [[0, 0]] * n
    return {
        "ty": "sh",
        "nm": name,
        "ks": _static_prop(
            {
                "c": bool(closed),
                "v": [[round(float(x), 2), round(float(y), 2)] for x, y in vertices],
                "i": [[round(float(x), 2), round(float(y), 2)] for x, y in ins],
                "o": [[round(float(x), 2), round(float(y), 2)] for x, y in outs],
            }
        ),
    }


def _shape_fill(name: str, hex_color: str, opacity: float = 100.0) -> dict[str, Any]:
    return {
        "ty": "fl",
        "nm": name,
        "c": _static_prop(_hex_to_lottie_rgba(hex_color)),
        "o": _static_prop(round(float(opacity), 2)),
        "r": 1,
    }


def _shape_stroke(name: str, hex_color: str, width: float = 6.0, opacity: float = 100.0) -> dict[str, Any]:
    return {
        "ty": "st",
        "nm": name,
        "c": _static_prop(_hex_to_lottie_rgba(hex_color)),
        "o": _static_prop(round(float(opacity), 2)),
        "w": _static_prop(round(float(width), 2)),
        "lc": 2,
        "lj": 2,
        "ml": 4,
    }


def _shape_group(name: str, items: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "ty": "gr",
        "nm": name,
        "it": [*items, _shape_tr()],
    }


def _emblem_polygon_vertices(style: str, radius: float) -> tuple[list[list[float]], list[list[float]], list[list[float]], bool]:
    """Generate characteristic bezier path vertices/tangents for the given brand emblem style."""
    if style in ("hexagon", "interlock-knot"):
        verts = []
        for k in range(6):
            ang = math.radians(-90 + k * 60)
            verts.append([radius * math.cos(ang), radius * math.sin(ang)])
        zeros = [[0.0, 0.0]] * 6
        return verts, zeros, zeros, True
    if style == "diamond":
        verts = [[0.0, -radius], [radius * 0.88, 0.0], [0.0, radius], [-radius * 0.88, 0.0]]
        zeros = [[0.0, 0.0]] * 4
        return verts, zeros, zeros, True
    if style in ("architect-arch", "seal-stamp"):
        r = radius * 0.78
        verts = [[-r, r], [-r, -r * 0.25], [0.0, -r * 1.05], [r, -r * 0.25], [r, r]]
        ins = [[0, 0], [0, r * 0.2], [-r * 0.55, 0], [0, -r * 0.55], [0, 0]]
        outs = [[0, 0], [0, -r * 0.55], [r * 0.55, 0], [0, r * 0.2], [0, 0]]
        return verts, ins, outs, True
    if style == "prism-fold":
        verts = [[0.0, -radius], [radius * 0.92, radius * 0.65], [0.0, radius * 0.22], [-radius * 0.92, radius * 0.65]]
        zeros = [[0.0, 0.0]] * 4
        return verts, zeros, zeros, True
    if style in ("bauhaus-grid", "minimal-grid"):
        r = radius * 0.72
        verts = [[-r, -r], [r, -r], [r, r * 0.35], [0.0, r * 0.35], [0.0, r], [-r, r]]
        zeros = [[0.0, 0.0]] * 6
        return verts, zeros, zeros, True
    # golden-spiral / circle-badge / monogram / orbital-ring: smooth organic spiral-petal curve
    verts = []
    ins = []
    outs = []
    steps = 12
    for idx in range(steps):
        u = idx / float(steps - 1)
        ang = u * math.pi * 2.15 - math.pi * 0.5
        rad = radius * (0.28 + 0.72 * u)
        x = rad * math.cos(ang)
        y = rad * math.sin(ang)
        tx = -math.sin(ang) * rad * 0.22
        ty = math.cos(ang) * rad * 0.22
        verts.append([x, y])
        ins.append([-tx, -ty])
        outs.append([tx, ty])
    return verts, ins, outs, False


def _build_shape_layer(
    ind: int,
    name: str,
    op_frames: int,
    ks: dict[str, Any],
    shapes: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "ddd": 0,
        "ind": ind,
        "ty": 4,
        "nm": name,
        "sr": 1,
        "ks": ks,
        "ao": 0,
        "shapes": shapes,
        "ip": 0,
        "op": op_frames,
        "st": 0,
        "bm": 0,
    }


def _build_lottie_payload(
    clean_brand: str,
    *,
    style: str,
    palette_name: str,
    preset: str,
    fps: int,
    duration_sec: float,
    size_px: int,
    bg_hex: str,
    surface_hex: str,
    accent: str,
    accent_dark: str,
    accent_soft: str,
    ink_hex: str,
) -> dict[str, Any]:
    op_frames = max(1, int(round(fps * duration_sec)))
    cx = size_px * 0.5
    cy = size_px * 0.5
    ring_d = size_px * 0.58
    outer_card = size_px * 0.78
    emblem_r = size_px * 0.19
    stroke_w = max(3.0, round(size_px * 0.016, 2))
    dot_d = max(10.0, round(size_px * 0.042, 2))

    # Build style-specific bezier path for the central emblem
    verts, ins, outs, closed = _emblem_polygon_vertices(style, emblem_r)
    emblem_shape = _shape_path("EmblemPath", verts, ins, outs, closed=closed)
    emblem_items: list[dict[str, Any]] = [emblem_shape]
    if closed:
        emblem_items.append(_shape_fill("EmblemFill", accent, opacity=100.0))
        emblem_items.append(_shape_stroke("EmblemStroke", accent_dark, width=max(2.0, stroke_w * 0.55)))
    else:
        emblem_items.append(_shape_stroke("EmblemStroke", accent, width=max(4.0, stroke_w * 1.15)))

    # Keyframes per preset
    if preset == "reveal":
        t1 = max(1, int(round(op_frames * 0.25)))
        t2 = max(t1 + 1, int(round(op_frames * 0.55)))
        t3 = max(t2 + 1, int(round(op_frames * 0.72)))
        reduced_frame = t3

        bg_ks = {
            "o": _animated_prop([_kf_scalar(0, 0, 100, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(t1, 100)]),
            "r": _static_prop(0),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [88, 88, 100], [100, 100, 100], ox=0.16, oy=1.0, ix=0.3, iy=1.0), _kf_vec(t2, [100, 100, 100])]),
        }
        ring_ks = {
            "o": _animated_prop([_kf_scalar(0, 0, 100, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(t2, 100)]),
            "r": _animated_prop([_kf_scalar(0, -45, 0, ox=0.2, oy=0.95, ix=0.35, iy=1.0), _kf_scalar(t3, 0)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [64, 64, 100], [103, 103, 100], ox=0.16, oy=1.0, ix=0.3, iy=1.0), _kf_vec(t2, [103, 103, 100], [100, 100, 100], ox=0.33, oy=0.0, ix=0.67, iy=1.0), _kf_vec(t3, [100, 100, 100])]),
        }
        emblem_ks = {
            "o": _animated_prop([_kf_scalar(0, 0, 0), _kf_scalar(t1, 0, 100, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(t3, 100)]),
            "r": _animated_prop([_kf_scalar(t1, -24, 0, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(t3, 0)]),
            "p": _animated_prop([_kf_vec(t1, [cx, cy + size_px * 0.04, 0], [cx, cy, 0], ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_vec(t3, [cx, cy, 0])]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [72, 72, 100], [104, 104, 100], ox=0.16, oy=1.0, ix=0.3, iy=1.0), _kf_vec(t2, [104, 104, 100], [100, 100, 100], ox=0.33, oy=0.0, ix=0.67, iy=1.0), _kf_vec(t3, [100, 100, 100])]),
        }
        orbit_ks = {
            "o": _animated_prop([_kf_scalar(0, 0, 0), _kf_scalar(t1, 0, 100, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(t3, 100)]),
            "r": _animated_prop([_kf_scalar(0, -90, 0, ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_scalar(op_frames, 0)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(t1, [80, 80, 100], [100, 100, 100], ox=0.22, oy=1.0, ix=0.36, iy=1.0), _kf_vec(t3, [100, 100, 100])]),
        }
        markers = [
            {"cm": "intro", "tm": 0, "dr": t1},
            {"cm": "emblem_reveal", "tm": t1, "dr": max(1, t3 - t1)},
            {"cm": "static_hold", "tm": t3, "dr": max(0, op_frames - t3)},
        ]
    elif preset == "pulse":
        t_mid = max(1, int(round(op_frames * 0.5)))
        reduced_frame = 0

        bg_ks = {
            "o": _animated_prop([_kf_scalar(0, 92, 100, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 100, 92, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 92)]),
            "r": _static_prop(0),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [98, 98, 100], [102, 102, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(t_mid, [102, 102, 100], [98, 98, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(op_frames, [98, 98, 100])]),
        }
        ring_ks = {
            "o": _animated_prop([_kf_scalar(0, 72, 100, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 100, 72, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 72)]),
            "r": _static_prop(0),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [96, 96, 100], [108, 108, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(t_mid, [108, 108, 100], [96, 96, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(op_frames, [96, 96, 100])]),
        }
        emblem_ks = {
            "o": _animated_prop([_kf_scalar(0, 96, 100, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 100, 96, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 96)]),
            "r": _static_prop(0),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [97, 97, 100], [105, 105, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(t_mid, [105, 105, 100], [97, 97, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(op_frames, [97, 97, 100])]),
        }
        orbit_ks = {
            "o": _animated_prop([_kf_scalar(0, 68, 100, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 100, 68, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 68)]),
            "r": _animated_prop([_kf_scalar(0, 0, 12, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 12, 0, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 0)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [98, 98, 100], [106, 106, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(t_mid, [106, 106, 100], [98, 98, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(op_frames, [98, 98, 100])]),
        }
        markers = [
            {"cm": "pulse_inhale", "tm": 0, "dr": t_mid},
            {"cm": "pulse_exhale", "tm": t_mid, "dr": max(0, op_frames - t_mid)},
        ]
    else:  # orbit
        t_mid = max(1, int(round(op_frames * 0.5)))
        reduced_frame = 0

        bg_ks = {
            "o": _static_prop(100),
            "r": _static_prop(0),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _static_prop([100, 100, 100]),
        }
        ring_ks = {
            "o": _static_prop(92),
            "r": _animated_prop([_kf_scalar(0, 0, -360, ox=0.0, oy=0.0, ix=1.0, iy=1.0), _kf_scalar(op_frames, -360)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _static_prop([100, 100, 100]),
        }
        emblem_ks = {
            "o": _static_prop(100),
            "r": _animated_prop([_kf_scalar(0, 0, 6, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(t_mid, 6, 0, ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_scalar(op_frames, 0)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _animated_prop([_kf_vec(0, [100, 100, 100], [103, 103, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(t_mid, [103, 103, 100], [100, 100, 100], ox=0.42, oy=0.0, ix=0.58, iy=1.0), _kf_vec(op_frames, [100, 100, 100])]),
        }
        orbit_ks = {
            "o": _static_prop(100),
            "r": _animated_prop([_kf_scalar(0, 0, 360, ox=0.0, oy=0.0, ix=1.0, iy=1.0), _kf_scalar(op_frames, 360)]),
            "p": _static_prop([cx, cy, 0]),
            "a": _static_prop([0, 0, 0]),
            "s": _static_prop([100, 100, 100]),
        }
        markers = [
            {"cm": "orbit_half", "tm": 0, "dr": t_mid},
            {"cm": "orbit_return", "tm": t_mid, "dr": max(0, op_frames - t_mid)},
        ]

    orbit_r = ring_d * 0.56
    layers = [
        _build_shape_layer(
            1,
            "OrbitSatellites",
            op_frames,
            orbit_ks,
            [
                _shape_group(
                    "Satellites",
                    [
                        _shape_ellipse("SatelliteTop", 0, -orbit_r, dot_d, dot_d),
                        _shape_fill("SatTopFill", accent),
                        _shape_ellipse("SatelliteBottom", 0, orbit_r, dot_d * 0.72, dot_d * 0.72),
                        _shape_fill("SatBottomFill", accent_dark),
                    ],
                )
            ],
        ),
        _build_shape_layer(
            2,
            "BrandEmblem",
            op_frames,
            emblem_ks,
            [_shape_group("Emblem", emblem_items)],
        ),
        _build_shape_layer(
            3,
            "OuterRing",
            op_frames,
            ring_ks,
            [
                _shape_group(
                    "Ring",
                    [
                        _shape_ellipse("RingTrack", 0, 0, ring_d, ring_d),
                        _shape_stroke("RingStroke", accent_dark, width=stroke_w, opacity=90.0),
                        _shape_ellipse("InnerHalo", 0, 0, ring_d * 0.78, ring_d * 0.78),
                        _shape_fill("InnerHaloFill", accent_soft, opacity=65.0),
                    ],
                )
            ],
        ),
        _build_shape_layer(
            4,
            "SurfaceCard",
            op_frames,
            bg_ks,
            [
                _shape_group(
                    "Card",
                    [
                        _shape_rect("CardRect", 0, 0, outer_card, outer_card, radius=round(size_px * 0.12, 2)),
                        _shape_fill("CardFill", surface_hex),
                        _shape_stroke("CardBorder", accent_soft, width=max(2.0, round(size_px * 0.008, 2))),
                    ],
                )
            ],
        ),
    ]

    return {
        "v": LOTTIE_VERSION,
        "fr": int(fps),
        "ip": 0,
        "op": int(op_frames),
        "w": int(size_px),
        "h": int(size_px),
        "nm": f"{clean_brand} — {preset}",
        "ddd": 0,
        "assets": [],
        "layers": layers,
        "markers": markers,
        "reduced_motion_frame": int(reduced_frame),
        "meta": {
            "g": "yf-design lottie_motion v5.50.0",
            "brand": clean_brand,
            "style": style,
            "palette": palette_name,
            "preset": preset,
            "reduced_motion_frame": int(reduced_frame),
            "accent": accent,
            "accent_dark": accent_dark,
            "background": bg_hex,
            "ink": ink_hex,
        },
    }


def _build_static_svg(
    clean_brand: str,
    *,
    mark_inner: str,
    size_px: int,
    bg_hex: str,
    surface_hex: str,
    ink_hex: str,
    border_hex: str,
    accent: str,
    accent_soft: str,
) -> str:
    esc_brand = html.escape(clean_brand)
    est_w = _estimate_text_width(clean_brand, 26.0, 0.03)
    title_fs = 26.0 if est_w <= 340.0 else max(16.0, round(26.0 * (340.0 / est_w), 1))
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{size_px}" height="{size_px}" '
        f'viewBox="0 0 480 480" role="img" aria-label="{esc_brand} static brand logo">\n'
        f'  <rect x="0" y="0" width="480" height="480" rx="48" fill="{bg_hex}"/>\n'
        f'  <rect x="44" y="44" width="392" height="392" rx="40" fill="{surface_hex}" stroke="{border_hex}" stroke-width="2"/>\n'
        f'  <circle cx="240" cy="202" r="118" fill="{accent_soft}" fill-opacity="0.45" stroke="{accent}" stroke-width="6"/>\n'
        f'  <g transform="translate(172, 134) scale(1.36)">{mark_inner}</g>\n'
        f'  <text x="240" y="378" text-anchor="middle" fill="{ink_hex}" '
        f'font-family="{_FONT_STACK_SANS}" font-size="{title_fs}" font-weight="700">{esc_brand}</text>\n'
        f'</svg>\n'
    )


def _render_preview_html(
    clean_brand: str,
    lottie_data: dict[str, Any],
    *,
    light_vars: dict[str, str],
    dark_vars: dict[str, str],
    accent: str,
    accent_dark: str,
    size_px: int,
) -> str:
    esc_brand = html.escape(clean_brand)
    esc_preset = html.escape(str(lottie_data["meta"]["preset"]))
    esc_style = html.escape(str(lottie_data["meta"]["style"]))
    esc_pal = html.escape(str(lottie_data["meta"]["palette"]))
    op_frames = int(lottie_data["op"])
    fps = int(lottie_data["fr"])
    rm_frame = int(lottie_data["reduced_motion_frame"])

    l_bg = nudge_away_from_tailwind(light_vars["--bg"])
    l_surface = nudge_away_from_tailwind(light_vars["--surface"])
    l_fg = nudge_away_from_tailwind(light_vars["--fg"])
    l_fg_sec = nudge_away_from_tailwind(light_vars["--fg-sec"])
    l_border = nudge_away_from_tailwind(light_vars["--border-strong"])

    d_bg = nudge_away_from_tailwind(dark_vars["--bg"])
    d_surface = nudge_away_from_tailwind(dark_vars["--surface"])
    d_fg = nudge_away_from_tailwind(dark_vars["--fg"])
    d_fg_sec = nudge_away_from_tailwind(dark_vars["--fg-sec"])
    d_border = nudge_away_from_tailwind(dark_vars["--border-strong"])

    # Safe inline JSON escaping for <script>
    payload_json = json.dumps(lottie_data, ensure_ascii=False).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{esc_brand} — Lottie v{LOTTIE_VERSION} Motion Preview</title>
  <style>
    :root, html[data-theme="light"] {{
      --bg: {l_bg};
      --surface: {l_surface};
      --fg: {l_fg};
      --fg-sec: {l_fg_sec};
      --border: {l_border};
      --accent: {accent};
      --accent-dark: {accent_dark};
      --btn-fg: #FFFFFF;
    }}
    html[data-theme="dark"] {{
      --bg: {d_bg};
      --surface: {d_surface};
      --fg: {d_fg};
      --fg-sec: {d_fg_sec};
      --border: {d_border};
      --accent: {accent};
      --accent-dark: {accent_dark};
      --btn-fg: #FFFFFF;
    }}
    *, *::before, *::after {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 24px 16px 40px;
      background: var(--bg);
      color: var(--fg);
      font-family: {_FONT_STACK_SANS};
      line-height: 1.5;
    }}
    main {{
      max-width: 780px;
      margin: 0 auto;
    }}
    header {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 20px;
    }}
    h1 {{
      margin: 0;
      font-size: 1.4rem;
      font-weight: 700;
      letter-spacing: 0.01em;
    }}
    .meta-sub {{
      margin: 4px 0 0;
      color: var(--fg-sec);
      font-size: 0.9rem;
      font-family: {_FONT_STACK_MONO};
    }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 24px;
    }}
    .stage {{
      display: flex;
      align-items: center;
      justify-content: center;
      background: var(--bg);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
      min-height: 280px;
    }}
    canvas#lottie-canvas {{
      width: min(100%, 420px);
      height: auto;
      display: block;
    }}
    .controls {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 10px;
      margin-top: 18px;
    }}
    button {{
      min-height: 36px;
      min-width: 84px;
      padding: 6px 14px;
      border-radius: 8px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--fg);
      font-family: {_FONT_STACK_SANS};
      font-size: 0.9rem;
      font-weight: 600;
      cursor: pointer;
    }}
    button.primary {{
      background: var(--accent-dark);
      border-color: var(--accent-dark);
      color: var(--btn-fg);
    }}
    button:focus-visible,
    input[type="range"]:focus-visible {{
      outline: 2px solid var(--accent);
      outline-offset: 2px;
    }}
    .scrubber-wrap {{
      flex: 1 1 220px;
      display: flex;
      align-items: center;
      gap: 10px;
    }}
    .scrubber-label {{
      font-size: 0.85rem;
      color: var(--fg-sec);
      white-space: nowrap;
    }}
    input[type="range"] {{
      width: 100%;
      min-height: 24px;
      accent-color: var(--accent-dark);
    }}
    .readout {{
      font-family: {_FONT_STACK_MONO};
      font-size: 0.85rem;
      color: var(--fg-sec);
      min-width: 96px;
      text-align: right;
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation: none !important;
        transition: none !important;
      }}
      .motion-note {{
        font-weight: 600;
      }}
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <div>
        <h1>{esc_brand} — Lottie Motion Preview</h1>
        <p class="meta-sub">v{LOTTIE_VERSION} · preset={esc_preset} · style={esc_style} · palette={esc_pal} · {fps}fps / {op_frames}f</p>
      </div>
      <button id="theme-toggle" type="button" aria-label="切换浅色或深色主题">Dark Mode</button>
    </header>
    <section class="card" aria-label="Lottie 矢量动效播放器">
      <div class="stage">
        <canvas id="lottie-canvas" width="{size_px}" height="{size_px}" role="img" aria-label="{esc_brand} animated brand logo"></canvas>
      </div>
      <div class="controls">
        <button id="play-btn" class="primary" type="button" aria-pressed="false">Play</button>
        <button id="rm-btn" type="button">Static Frame</button>
        <div class="scrubber-wrap">
          <label class="scrubber-label" for="scrub-range">Frame</label>
          <input id="scrub-range" type="range" min="0" max="{op_frames}" value="{rm_frame}" step="1"/>
        </div>
        <span id="frame-readout" class="readout">{rm_frame} / {op_frames}</span>
      </div>
      <p class="meta-sub motion-note">Reduced-motion static frame: {rm_frame} · Offline pure-JS Canvas keyframe player (zero CDN).</p>
    </section>
  </main>
  <script id="lottie-data" type="application/json">{payload_json}</script>
  <script>
    (function () {{
      var dataEl = document.getElementById("lottie-data");
      var spec = JSON.parse(dataEl.textContent);
      var canvas = document.getElementById("lottie-canvas");
      var ctx = canvas.getContext("2d");
      var playBtn = document.getElementById("play-btn");
      var rmBtn = document.getElementById("rm-btn");
      var scrub = document.getElementById("scrub-range");
      var readout = document.getElementById("frame-readout");
      var themeBtn = document.getElementById("theme-toggle");

      var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      var totalFrames = spec.op || 60;
      var fps = spec.fr || 30;
      var rmFrame = typeof spec.reduced_motion_frame === "number" ? spec.reduced_motion_frame : 0;
      var currentFrame = reducedMotion ? rmFrame : 0;
      var playing = !reducedMotion;
      var lastTs = null;

      function cubicBezierY(x, x1, y1, x2, y2) {{
        var u = Math.max(0, Math.min(1, x));
        var lo = 0, hi = 1, t = u;
        for (var k = 0; k < 10; k++) {{
          t = (lo + hi) * 0.5;
          var inv = 1 - t;
          var bx = 3 * inv * inv * t * x1 + 3 * inv * t * t * x2 + t * t * t;
          if (bx < u) lo = t; else hi = t;
        }}
        var inv2 = 1 - t;
        return 3 * inv2 * inv2 * t * y1 + 3 * inv2 * t * t * y2 + t * t * t;
      }}

      function evalProp(prop, frame, fallback) {{
        if (!prop) return fallback;
        if (prop.a === 0 || !Array.isArray(prop.k)) return prop.k;
        var kfs = prop.k;
        if (!kfs.length) return fallback;
        if (frame <= kfs[0].t) return kfs[0].s;
        for (var i = 0; i < kfs.length - 1; i++) {{
          var a = kfs[i], b = kfs[i + 1];
          if (frame >= a.t && frame <= b.t) {{
            var span = Math.max(0.0001, b.t - a.t);
            var u = (frame - a.t) / span;
            var e = u;
            if (a.o && a.i && a.o.x && a.i.x) {{
              e = cubicBezierY(u, a.o.x[0], a.o.y[0], a.i.x[0], a.i.y[0]);
            }}
            var endV = a.e || b.s;
            if (Array.isArray(a.s)) {{
              var out = [];
              for (var j = 0; j < a.s.length; j++) {{
                out.push(a.s[j] + (endV[j] - a.s[j]) * e);
              }}
              return out;
            }}
            return a.s + (endV - a.s) * e;
          }}
        }}
        return kfs[kfs.length - 1].s;
      }}

      function rgbaCss(arr, opPct) {{
        var r = Math.round((arr[0] || 0) * 255);
        var g = Math.round((arr[1] || 0) * 255);
        var b = Math.round((arr[2] || 0) * 255);
        var a = (typeof arr[3] === "number" ? arr[3] : 1) * Math.max(0, Math.min(1, (opPct || 100) / 100));
        return "rgba(" + r + "," + g + "," + b + "," + a.toFixed(3) + ")";
      }}

      function tracePathItem(it) {{
        if (it.ty === "el") {{
          var p = it.p.k || [0, 0];
          var s = it.s.k || [0, 0];
          ctx.beginPath();
          ctx.ellipse(p[0], p[1], s[0] * 0.5, s[1] * 0.5, 0, 0, Math.PI * 2);
        }} else if (it.ty === "rc") {{
          var rp = it.p.k || [0, 0];
          var rs = it.s.k || [0, 0];
          var rad = Math.min(it.r ? it.r.k : 0, rs[0] * 0.5, rs[1] * 0.5);
          var x = rp[0] - rs[0] * 0.5, y = rp[1] - rs[1] * 0.5;
          var w = rs[0], h = rs[1];
          ctx.beginPath();
          ctx.moveTo(x + rad, y);
          ctx.lineTo(x + w - rad, y);
          ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
          ctx.lineTo(x + w, y + h - rad);
          ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
          ctx.lineTo(x + rad, y + h);
          ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
          ctx.lineTo(x, y + rad);
          ctx.quadraticCurveTo(x, y, x + rad, y);
          ctx.closePath();
        }} else if (it.ty === "sh") {{
          var d = it.ks.k;
          var v = d.v || [], ins = d.i || [], outs = d.o || [];
          if (!v.length) return;
          ctx.beginPath();
          ctx.moveTo(v[0][0], v[0][1]);
          for (var i = 1; i < v.length; i++) {{
            var prev = v[i - 1], curr = v[i];
            var cp1x = prev[0] + (outs[i - 1] ? outs[i - 1][0] : 0);
            var cp1y = prev[1] + (outs[i - 1] ? outs[i - 1][1] : 0);
            var cp2x = curr[0] + (ins[i] ? ins[i][0] : 0);
            var cp2y = curr[1] + (ins[i] ? ins[i][1] : 0);
            ctx.bezierCurveTo(cp1x, cp1y, cp2x, cp2y, curr[0], curr[1]);
          }}
          if (d.c) {{
            var last = v[v.length - 1], first = v[0];
            ctx.bezierCurveTo(
              last[0] + (outs[v.length - 1] ? outs[v.length - 1][0] : 0),
              last[1] + (outs[v.length - 1] ? outs[v.length - 1][1] : 0),
              first[0] + (ins[0] ? ins[0][0] : 0),
              first[1] + (ins[0] ? ins[0][1] : 0),
              first[0], first[1]
            );
            ctx.closePath();
          }}
        }}
      }}

      function drawGroup(group) {{
        var items = group.it || [];
        var pendingPath = null;
        for (var i = 0; i < items.length; i++) {{
          var it = items[i];
          if (it.ty === "el" || it.ty === "rc" || it.ty === "sh") {{
            pendingPath = it;
          }} else if (it.ty === "fl" && pendingPath) {{
            tracePathItem(pendingPath);
            ctx.fillStyle = rgbaCss(it.c.k, it.o ? it.o.k : 100);
            ctx.fill();
          }} else if (it.ty === "st" && pendingPath) {{
            tracePathItem(pendingPath);
            ctx.strokeStyle = rgbaCss(it.c.k, it.o ? it.o.k : 100);
            ctx.lineWidth = it.w ? it.w.k : 2;
            ctx.lineCap = "round";
            ctx.lineJoin = "round";
            ctx.stroke();
          }} else if (it.ty === "gr") {{
            drawGroup(it);
          }}
        }}
      }}

      function renderFrame(frame) {{
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        var layers = spec.layers || [];
        for (var i = layers.length - 1; i >= 0; i--) {{
          var layer = layers[i];
          if (layer.ty !== 4) continue;
          var ks = layer.ks || {{}};
          var pos = evalProp(ks.p, frame, [canvas.width * 0.5, canvas.height * 0.5, 0]);
          var scl = evalProp(ks.s, frame, [100, 100, 100]);
          var rot = evalProp(ks.r, frame, 0);
          var opa = evalProp(ks.o, frame, 100);
          var rotVal = Array.isArray(rot) ? rot[0] : rot;
          var opaVal = Array.isArray(opa) ? opa[0] : opa;

          ctx.save();
          ctx.translate(pos[0], pos[1]);
          ctx.rotate((rotVal * Math.PI) / 180);
          ctx.scale(scl[0] / 100, scl[1] / 100);
          ctx.globalAlpha = Math.max(0, Math.min(1, opaVal / 100));
          var shapes = layer.shapes || [];
          for (var s = 0; s < shapes.length; s++) {{
            if (shapes[s].ty === "gr") drawGroup(shapes[s]);
          }}
          ctx.restore();
        }}
        var disp = Math.round(frame);
        scrub.value = String(disp);
        readout.textContent = disp + " / " + totalFrames;
      }}

      function updatePlayLabel() {{
        playBtn.textContent = playing ? "Pause" : "Play";
        playBtn.setAttribute("aria-pressed", playing ? "true" : "false");
      }}

      function tick(ts) {{
        if (!playing) {{ lastTs = null; return; }}
        if (lastTs === null) lastTs = ts;
        var dt = (ts - lastTs) / 1000;
        lastTs = ts;
        currentFrame = (currentFrame + dt * fps) % (totalFrames + 1);
        renderFrame(currentFrame);
        requestAnimationFrame(tick);
      }}

      playBtn.addEventListener("click", function () {{
        playing = !playing;
        updatePlayLabel();
        if (playing) requestAnimationFrame(tick);
      }});
      rmBtn.addEventListener("click", function () {{
        playing = false;
        currentFrame = rmFrame;
        updatePlayLabel();
        renderFrame(currentFrame);
      }});
      scrub.addEventListener("input", function () {{
        playing = false;
        currentFrame = Number(scrub.value) || 0;
        updatePlayLabel();
        renderFrame(currentFrame);
      }});
      themeBtn.addEventListener("click", function () {{
        var root = document.documentElement;
        var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        themeBtn.textContent = next === "dark" ? "Light Mode" : "Dark Mode";
      }});

      updatePlayLabel();
      renderFrame(currentFrame);
      if (playing) requestAnimationFrame(tick);
    }})();
  </script>
</body>
</html>
"""


def build_brand_lottie(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "celadon-craft",
    preset: str = "reveal",
    fps: int = 30,
    duration_sec: float = 2.4,
    size_px: int = 512,
) -> dict[str, Any]:
    """Generate a Lottie v5.7.4 brand logo animation JSON, offline preview HTML, and static SVG."""
    preset_key = str(preset or "").strip().lower()
    if preset_key not in LOTTIE_PRESETS:
        raise ValueError(f"未知动效预设 {preset!r}，可选：{', '.join(LOTTIE_PRESETS)}")

    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")

    try:
        fps_int = int(fps)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"fps 必须为整数：{fps!r}") from exc
    if not (10 <= fps_int <= 60):
        raise ValueError(f"fps 超出范围 10..60：{fps_int}")

    try:
        dur_f = float(duration_sec)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"duration_sec 必须为数值：{duration_sec!r}") from exc
    if not (0.5 <= dur_f <= 10.0):
        raise ValueError(f"duration_sec 超出范围 0.5..10.0：{dur_f}")

    try:
        sz = int(size_px)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"size_px 必须为整数：{size_px!r}") from exc
    if not (128 <= sz <= 1024):
        raise ValueError(f"size_px 超出范围 128..1024：{sz}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    bg_hex = nudge_away_from_tailwind(light_vars["--bg"])
    surface_hex = nudge_away_from_tailwind(light_vars["--surface"])
    ink_hex = nudge_away_from_tailwind(light_vars["--fg"])
    border_hex = nudge_away_from_tailwind(light_vars["--border-strong"])
    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    clean_brand = (brand or "Brand").strip() or "Brand"
    raw_mono = brand_kit._extract_monogram(clean_brand)
    mark_inner = _build_mark_inner(
        style_key,
        raw_mono,
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border_hex,
        ink=ink_hex,
        mono_fg=mono_fg,
        mono_mode=None,
    )

    lottie_data = _build_lottie_payload(
        clean_brand,
        style=style_key,
        palette_name=pal_key,
        preset=preset_key,
        fps=fps_int,
        duration_sec=dur_f,
        size_px=sz,
        bg_hex=bg_hex,
        surface_hex=surface_hex,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        ink_hex=ink_hex,
    )

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    lottie_path = out_root / "brand-logo.lottie.json"
    lottie_path.write_text(json.dumps(lottie_data, ensure_ascii=False, indent=2), encoding="utf-8")

    svg_path = out_root / "brand-logo-static.svg"
    svg_content = _build_static_svg(
        clean_brand,
        mark_inner=mark_inner,
        size_px=sz,
        bg_hex=bg_hex,
        surface_hex=surface_hex,
        ink_hex=ink_hex,
        border_hex=border_hex,
        accent=accent,
        accent_soft=accent_soft,
    )
    svg_path.write_text(svg_content, encoding="utf-8")

    preview_path = out_root / "lottie-preview.html"
    preview_html = _render_preview_html(
        clean_brand,
        lottie_data,
        light_vars=light_vars,
        dark_vars=dark_vars,
        accent=accent,
        accent_dark=accent_dark,
        size_px=sz,
    )
    preview_path.write_text(preview_html, encoding="utf-8")

    return {
        "ok": True,
        "brand": clean_brand,
        "style": style_key,
        "palette": pal_key,
        "preset": preset_key,
        "lottie_version": LOTTIE_VERSION,
        "fps": fps_int,
        "duration_sec": dur_f,
        "frame_count": int(lottie_data["op"]),
        "size_px": sz,
        "reduced_motion_frame": int(lottie_data["reduced_motion_frame"]),
        "layer_count": len(lottie_data["layers"]),
        "out_dir": str(out_root),
        "lottie_json": str(lottie_path),
        "preview_html": str(preview_path),
        "static_svg": str(svg_path),
    }
