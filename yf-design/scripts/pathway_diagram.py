"""BioRender-grade signaling pathway & mechanism canvas engine (MIT, zero new deps).

Renders compartmentalized biological signaling pathways (extracellular space,
wavy phospholipid bilayer membrane, cytoplasm, double-dashed nuclear envelope,
and custom compartments) to strict vector SVG, editable diagrams.net `.drawio`
mxGraph XML, high-DPI PNG, and vector PDF.

Lazy-imports `_bio_primitives` when present and gracefully falls back to
built-in sleek vector shapes when run standalone or in isolation.
"""
from __future__ import annotations

import argparse
from html import escape as html_escape
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from typing import Any
import xml.etree.ElementTree as ET

_SCRIPT_DIR = Path(__file__).resolve().parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from _common import configure_utf8_stdio, open_browser, read_json

__all__ = [
    "SUPPORTED_COMPARTMENTS",
    "SUPPORTED_EDGE_KINDS",
    "PALETTES",
    "render_pathway_svg",
    "render_pathway_drawio",
    "render_pathway_diagram",
    "main",
]

SUPPORTED_COMPARTMENTS: tuple[str, ...] = (
    "extracellular",
    "membrane",
    "cytoplasm",
    "nucleus",
    "custom",
)

SUPPORTED_EDGE_KINDS: tuple[str, ...] = (
    "activate",
    "inhibit",
    "translocate",
    "bind",
    "catalyze",
    "feedback",
)

_CANONICAL_COMP_ORDER: dict[str, int] = {
    "extracellular": 0,
    "membrane": 1,
    "cytoplasm": 2,
    "nucleus": 3,
    "custom": 4,
}

_FONT_SANS = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI', 'Helvetica Neue', Arial, "
    "'PingFang SC', 'Microsoft YaHei', 'Noto Sans CJK SC', sans-serif"
)

_DEFAULT_COMP_LABELS: dict[str, str] = {
    "extracellular": "Extracellular Space",
    "membrane": "Plasma Membrane",
    "cytoplasm": "Cytoplasm",
    "nucleus": "Nucleus",
    "custom": "Compartment",
}

_EDGE_LEGEND_LABELS: dict[str, str] = {
    "activate": "Activate",
    "inhibit": "Inhibit",
    "translocate": "Translocate",
    "bind": "Bind",
    "catalyze": "Catalyze",
    "feedback": "Feedback",
}

PALETTES: dict[str, dict[str, Any]] = {
    "nature": {
        "bg": "#FFFFFF",
        "title": "#0F172A",
        "subtitle": "#475569",
        "text": "#0F172A",
        "subtext": "#475569",
        "label_bg": "#FFFFFF",
        "label_fg": "#1E293B",
        "label_border": "#CBD5E1",
        "legend_bg": "#F8FAFC",
        "legend_border": "#E2E8F0",
        "compartments": {
            "extracellular": {
                "fill": "#F0F7FC",
                "fill2": "#E3EFF8",
                "stroke": "#93C5FD",
                "label_bg": "#DBEAFE",
                "label_fg": "#1E40AF",
            },
            "membrane": {
                "fill": "#FEF7E6",
                "head_fill": "#F59E0B",
                "head_stroke": "#B45309",
                "tail_stroke": "#D97706",
                "stroke": "#D97706",
                "label_bg": "#FEF3C7",
                "label_fg": "#92400E",
            },
            "cytoplasm": {
                "fill": "#FFFBF5",
                "fill2": "#FBF3E4",
                "stroke": "#E2C99A",
                "label_bg": "#FDE68A",
                "label_fg": "#78350F",
            },
            "nucleus": {
                "fill": "#EEF2FF",
                "fill2": "#E0E7FF",
                "stroke": "#6366F1",
                "label_bg": "#C7D2FE",
                "label_fg": "#312E81",
            },
            "custom": {
                "fill": "#F1F5F9",
                "fill2": "#E2E8F0",
                "stroke": "#64748B",
                "label_bg": "#E2E8F0",
                "label_fg": "#334155",
            },
        },
        "node_accents": [
            ("#0284C7", "#E0F2FE"),  # sky
            ("#0D9488", "#CCFBF1"),  # teal
            ("#7C3AED", "#EDE9FE"),  # violet
            ("#D97706", "#FEF3C7"),  # amber
            ("#2563EB", "#DBEAFE"),  # blue
            ("#DB2777", "#FCE7F3"),  # pink
            ("#059669", "#D1FAE5"),  # emerald
            ("#DC2626", "#FEE2E2"),  # red
        ],
        "edges": {
            "activate": "#0F766E",
            "inhibit": "#DC2626",
            "translocate": "#2563EB",
            "bind": "#7C3AED",
            "catalyze": "#0284C7",
            "feedback": "#D97706",
        },
        "badges": {
            "P": ("#F59E0B", "#78350F"),
            "Ub": ("#7C3AED", "#FFFFFF"),
            "Ac": ("#0D9488", "#FFFFFF"),
            "default": ("#475569", "#FFFFFF"),
        },
    },
    "cell": {
        "bg": "#FFFFFF",
        "title": "#111827",
        "subtitle": "#4B5563",
        "text": "#111827",
        "subtext": "#4B5563",
        "label_bg": "#FFFFFF",
        "label_fg": "#1F2937",
        "label_border": "#D1D5DB",
        "legend_bg": "#F9FAFB",
        "legend_border": "#E5E7EB",
        "compartments": {
            "extracellular": {
                "fill": "#ECFDF5",
                "fill2": "#D1FAE5",
                "stroke": "#6EE7B7",
                "label_bg": "#A7F3D0",
                "label_fg": "#065F46",
            },
            "membrane": {
                "fill": "#FFFBEB",
                "head_fill": "#EAB308",
                "head_stroke": "#A16207",
                "tail_stroke": "#CA8A04",
                "stroke": "#CA8A04",
                "label_bg": "#FEF08A",
                "label_fg": "#713F12",
            },
            "cytoplasm": {
                "fill": "#F8FAFC",
                "fill2": "#F1F5F9",
                "stroke": "#CBD5E1",
                "label_bg": "#E2E8F0",
                "label_fg": "#334155",
            },
            "nucleus": {
                "fill": "#FAF5FF",
                "fill2": "#F3E8FF",
                "stroke": "#9333EA",
                "label_bg": "#E9D5FF",
                "label_fg": "#581C87",
            },
            "custom": {
                "fill": "#F3F4F6",
                "fill2": "#E5E7EB",
                "stroke": "#6B7280",
                "label_bg": "#E5E7EB",
                "label_fg": "#374151",
            },
        },
        "node_accents": [
            ("#059669", "#D1FAE5"),
            ("#2563EB", "#DBEAFE"),
            ("#9333EA", "#F3E8FF"),
            ("#EA580C", "#FFEDD5"),
            ("#0891B2", "#CFFAFE"),
            ("#BE185D", "#FCE7F3"),
        ],
        "edges": {
            "activate": "#15803D",
            "inhibit": "#B91C1C",
            "translocate": "#1D4ED8",
            "bind": "#7E22CE",
            "catalyze": "#0E7490",
            "feedback": "#C2410C",
        },
        "badges": {
            "P": ("#F59E0B", "#451A03"),
            "Ub": ("#6D28D9", "#FFFFFF"),
            "Ac": ("#059669", "#FFFFFF"),
            "default": ("#374151", "#FFFFFF"),
        },
    },
    "minimal": {
        "bg": "#FFFFFF",
        "title": "#0F172A",
        "subtitle": "#64748B",
        "text": "#0F172A",
        "subtext": "#64748B",
        "label_bg": "#FFFFFF",
        "label_fg": "#0F172A",
        "label_border": "#CBD5E1",
        "legend_bg": "#F8FAFC",
        "legend_border": "#E2E8F0",
        "compartments": {
            "extracellular": {
                "fill": "#F8FAFC",
                "fill2": "#F1F5F9",
                "stroke": "#CBD5E1",
                "label_bg": "#E2E8F0",
                "label_fg": "#334155",
            },
            "membrane": {
                "fill": "#F1F5F9",
                "head_fill": "#64748B",
                "head_stroke": "#334155",
                "tail_stroke": "#94A3B8",
                "stroke": "#475569",
                "label_bg": "#E2E8F0",
                "label_fg": "#1E293B",
            },
            "cytoplasm": {
                "fill": "#FFFFFF",
                "fill2": "#F8FAFC",
                "stroke": "#CBD5E1",
                "label_bg": "#F1F5F9",
                "label_fg": "#334155",
            },
            "nucleus": {
                "fill": "#F1F5F9",
                "fill2": "#E2E8F0",
                "stroke": "#475569",
                "label_bg": "#CBD5E1",
                "label_fg": "#0F172A",
            },
            "custom": {
                "fill": "#F8FAFC",
                "fill2": "#F1F5F9",
                "stroke": "#94A3B8",
                "label_bg": "#E2E8F0",
                "label_fg": "#334155",
            },
        },
        "node_accents": [
            ("#334155", "#F1F5F9"),
            ("#0F766E", "#F0FDFA"),
            ("#1D4ED8", "#EFF6FF"),
            ("#6D28D9", "#F5F3FF"),
        ],
        "edges": {
            "activate": "#0F172A",
            "inhibit": "#B91C1C",
            "translocate": "#1D4ED8",
            "bind": "#6D28D9",
            "catalyze": "#0F766E",
            "feedback": "#B45309",
        },
        "badges": {
            "P": ("#D97706", "#FFFFFF"),
            "Ub": ("#6D28D9", "#FFFFFF"),
            "Ac": ("#0F766E", "#FFFFFF"),
            "default": ("#334155", "#FFFFFF"),
        },
    },
}


def _safe_id(raw: Any, fallback: str = "item") -> str:
    txt = re.sub(r"[^A-Za-z0-9_-]+", "_", str(raw or "").strip()).strip("_")
    return txt or fallback


def _safe_hex(raw: Any, default: str = "#0284C7") -> str:
    txt = str(raw or "").strip()
    if re.fullmatch(r"#[0-9A-Fa-f]{6}", txt):
        return txt.upper()
    if re.fullmatch(r"#[0-9A-Fa-f]{3}", txt):
        return ("#" + "".join(ch * 2 for ch in txt[1:])).upper()
    if re.fullmatch(r"[0-9A-Fa-f]{6}", txt):
        return ("#" + txt).upper()
    return default


def _lighten_hex(hex_color: str, amount: float = 0.84) -> str:
    h = _safe_hex(hex_color).lstrip("#")
    r = int(h[0:2], 16)
    g = int(h[2:4], 16)
    b = int(h[4:6], 16)
    nr = round(r + (255 - r) * amount)
    ng = round(g + (255 - g) * amount)
    nb = round(b + (255 - b) * amount)
    return f"#{nr:02X}{ng:02X}{nb:02X}"


def _resolve_palette(palette_name: str | None) -> tuple[str, dict[str, Any]]:
    key = str(palette_name or "nature").strip().lower()
    if key in PALETTES:
        return key, PALETTES[key]
    return "nature", PALETTES["nature"]


def _load_bio_primitives() -> Any | None:
    """Lazy-import `_bio_primitives` if available in the runtime environment."""
    try:
        import _bio_primitives  # type: ignore[import-not-found]
        return _bio_primitives
    except Exception:
        return None


def _try_bio_primitive_svg(
    prim_mod: Any | None,
    primitive_name: str | None,
    x: float,
    y: float,
    w: float,
    h: float,
    stroke: str,
    fill: str,
) -> str | None:
    """Attempt to render a node glyph from `_bio_primitives` if present.

    Returns a viewport-scaled `<svg>` fragment (mathematically clipped to w×h)
    or None to fall back to built-in shapes.
    """
    if prim_mod is None or not primitive_name:
        return None
    name = str(primitive_name).strip().lower()
    if not name:
        return None

    # Preferred fast path: get_primitive_inner returns 0..100 normalized inner markup.
    inner_fn = getattr(prim_mod, "get_primitive_inner", None)
    if callable(inner_fn):
        try:
            inner = inner_fn(name, primary=stroke, fill=fill, stroke=stroke)
            if isinstance(inner, str) and "<" in inner and ">" in inner:
                return (
                    f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'viewBox="0 0 100 100" overflow="hidden">{inner.strip()}</svg>'
                )
        except Exception:
            pass

    for fn_name in ("render_primitive_svg", "get_primitive_svg", "render_bio_primitive", "primitive_svg"):
        fn = getattr(prim_mod, fn_name, None)
        if not callable(fn):
            continue
        for kwargs in (
            {"name": name, "x": x, "y": y, "w": w, "h": h, "fill": fill, "stroke": stroke},
            {"x": x, "y": y, "w": w, "h": h, "fill": fill, "stroke": stroke},
            {"fill": fill, "stroke": stroke},
            {},
        ):
            try:
                out = fn(name, **kwargs) if "name" not in kwargs else fn(**kwargs)
            except TypeError:
                continue
            except Exception:
                return None
            if isinstance(out, str) and "<" in out and ">" in out:
                snippet = out.strip()
                if snippet.startswith("<svg"):
                    vb_m = re.search(r'viewBox="([^"]+)"', snippet)
                    vb = vb_m.group(1) if vb_m else "0 0 100 100"
                    inner = re.sub(r"^<svg[^>]*>|</svg>\s*$", "", snippet, flags=re.DOTALL).strip()
                    if inner:
                        return (
                            f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                            f'viewBox="{vb}" overflow="hidden">{inner}</svg>'
                        )
                return (
                    f'<svg x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
                    f'viewBox="0 0 100 100" overflow="hidden">{snippet}</svg>'
                )
    return None


def _normalize_badges(raw_badge: Any) -> list[dict[str, str]]:
    if raw_badge is None or raw_badge == "":
        return []
    items = raw_badge if isinstance(raw_badge, (list, tuple)) else [raw_badge]
    out: list[dict[str, str]] = []
    for item in items:
        if isinstance(item, dict):
            text = str(item.get("text") or item.get("label") or "").strip()
            color = str(item.get("color") or "").strip()
            if text:
                out.append({"text": text, "color": color})
        else:
            text = str(item).strip()
            if text:
                out.append({"text": text, "color": ""})
    return out


def _normalize_spec(spec: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, dict):
        raise ValueError("Pathway spec must be a dictionary.")

    title = str(spec.get("title") or "").strip()
    subtitle = str(spec.get("subtitle") or "").strip()

    raw_nodes = list(spec.get("nodes") or [])
    nodes: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for idx, n in enumerate(raw_nodes):
        if not isinstance(n, dict):
            continue
        nid = _safe_id(n.get("id") or n.get("label"), f"n{idx}")
        while nid in seen_ids:
            nid = f"{nid}_{idx}"
        seen_ids.add(nid)
        comp_id = str(n.get("compartment") or "").strip()
        label = str(n.get("label") or nid).strip()
        sublabel = str(n.get("sublabel") or "").strip()
        primitive = str(n.get("primitive") or "").strip().lower()
        color = str(n.get("color") or "").strip()
        w = float(n["w"]) if n.get("w") is not None else 0.0
        h = float(n["h"]) if n.get("h") is not None else 0.0
        x = float(n["x"]) if n.get("x") is not None else None
        y = float(n["y"]) if n.get("y") is not None else None
        nodes.append(
            {
                "id": nid,
                "label": label,
                "sublabel": sublabel,
                "primitive": primitive,
                "compartment": comp_id,
                "x": x,
                "y": y,
                "w": w,
                "h": h,
                "color": color,
                "badges": _normalize_badges(n.get("badge") or n.get("badges")),
            }
        )

    raw_comps = list(spec.get("compartments") or [])
    compartments: list[dict[str, Any]] = []
    comp_map: dict[str, dict[str, Any]] = {}
    for idx, c in enumerate(raw_comps):
        if isinstance(c, str):
            cid = _safe_id(c, f"comp_{idx}")
            kind = cid.lower() if cid.lower() in SUPPORTED_COMPARTMENTS else "custom"
            comp = {
                "id": cid,
                "kind": kind,
                "label": _DEFAULT_COMP_LABELS.get(kind, c),
                "height": 0.0,
                "color": "",
                "order": idx,
            }
        elif isinstance(c, dict):
            kind_raw = str(c.get("kind") or c.get("style") or c.get("type") or c.get("id") or "custom").strip().lower()
            kind = kind_raw if kind_raw in SUPPORTED_COMPARTMENTS else "custom"
            cid = _safe_id(c.get("id") or kind, f"comp_{idx}")
            label = str(c.get("label") or _DEFAULT_COMP_LABELS.get(kind, cid)).strip()
            comp = {
                "id": cid,
                "kind": kind,
                "label": label,
                "height": float(c["height"]) if c.get("height") is not None else 0.0,
                "color": str(c.get("color") or "").strip(),
                "order": int(c["order"]) if c.get("order") is not None else idx,
            }
        else:
            continue
        if comp["id"] not in comp_map:
            compartments.append(comp)
            comp_map[comp["id"]] = comp

    # Infer missing compartments referenced by nodes (or default single cytoplasm).
    inferred_ids: list[str] = []
    for n in nodes:
        cid = n["compartment"]
        if not cid:
            if "cytoplasm" in comp_map:
                n["compartment"] = "cytoplasm"
            elif compartments:
                n["compartment"] = compartments[0]["id"]
            else:
                n["compartment"] = "cytoplasm"
                cid = "cytoplasm"
        if cid and cid not in comp_map and cid not in inferred_ids:
            inferred_ids.append(cid)

    if not compartments and not inferred_ids and nodes:
        inferred_ids.append("cytoplasm")

    if inferred_ids:
        inferred_ids.sort(key=lambda c: _CANONICAL_COMP_ORDER.get(c.lower(), 4))
        base_ord = len(compartments)
        for offset, raw_cid in enumerate(inferred_ids):
            kind = raw_cid.lower() if raw_cid.lower() in SUPPORTED_COMPARTMENTS else "custom"
            cid = _safe_id(raw_cid, f"comp_{base_ord + offset}")
            comp = {
                "id": cid,
                "kind": kind,
                "label": _DEFAULT_COMP_LABELS.get(kind, raw_cid),
                "height": 0.0,
                "color": "",
                "order": base_ord + offset,
            }
            compartments.append(comp)
            comp_map[cid] = comp
            for n in nodes:
                if n["compartment"] == raw_cid:
                    n["compartment"] = cid

    compartments.sort(key=lambda c: c["order"])

    # Edges
    raw_edges = list(spec.get("edges") or [])
    node_id_set = {n["id"] for n in nodes}
    edges: list[dict[str, Any]] = []
    for idx, e in enumerate(raw_edges):
        if not isinstance(e, dict):
            continue
        src = _safe_id(e.get("source") or e.get("from"), "")
        dst = _safe_id(e.get("target") or e.get("to"), "")
        if not src or not dst or src not in node_id_set or dst not in node_id_set:
            continue
        kind_raw = str(e.get("kind") or e.get("type") or "activate").strip().lower()
        kind = kind_raw if kind_raw in SUPPORTED_EDGE_KINDS else "activate"
        dashed_raw = e.get("dashed")
        if dashed_raw is None:
            dashed = kind in ("translocate", "feedback")
        else:
            dashed = bool(dashed_raw)
        edges.append(
            {
                "id": f"e{idx}_{src}_{dst}",
                "source": src,
                "target": dst,
                "kind": kind,
                "label": str(e.get("label") or "").strip(),
                "dashed": dashed,
                "color": str(e.get("color") or "").strip(),
            }
        )

    return {
        "title": title,
        "subtitle": subtitle,
        "width": float(spec["width"]) if spec.get("width") is not None else 0.0,
        "compartments": compartments,
        "nodes": nodes,
        "edges": edges,
    }


def _default_node_size(node: dict[str, Any]) -> tuple[float, float]:
    prim = node["primitive"]
    label_len = len(node["label"])
    sub_len = len(node["sublabel"])
    text_w = max(label_len * 7.8, sub_len * 6.4) + 34.0

    # Reserve dedicated left icon slot when a _bio_primitives icon is available
    prim_mod = _load_bio_primitives()
    has_ext_icon = bool(prim and prim_mod is not None and prim in set(getattr(prim_mod, "list_primitives", lambda: [])()))
    if has_ext_icon:
        icon_pad = 58.0
        card_w = max(168.0, min(250.0, text_w + icon_pad))
        card_h = 64.0 if node["sublabel"] else 56.0
        return (card_w, card_h)

    if prim in ("ligand", "growth_factor", "molecule"):
        return (max(92.0, min(148.0, text_w)), 40.0)
    if prim in ("receptor", "rtk", "gpcr", "channel", "transporter"):
        return (max(114.0, min(168.0, text_w)), 68.0)
    if prim in ("dna", "gene"):
        return (max(120.0, min(180.0, text_w)), 48.0)
    if prim in ("rna", "mrna"):
        return (max(112.0, min(168.0, text_w)), 44.0)
    base_h = 54.0 if node["sublabel"] else 44.0
    return (max(108.0, min(176.0, text_w)), base_h)


def _compute_layout(norm: dict[str, Any]) -> dict[str, Any]:
    margin_x = 36.0
    header_h = 28.0
    if norm["title"]:
        header_h += 34.0
    if norm["subtitle"]:
        header_h += 22.0
    header_h = max(36.0, header_h)

    legend_h = 48.0
    gap_y = 22.0
    comp_pad_x = 46.0
    comp_pad_top = 40.0
    comp_pad_bottom = 26.0
    node_gap_x = 84.0
    node_gap_y = 36.0

    # Size nodes first
    nodes_by_comp: dict[str, list[dict[str, Any]]] = {c["id"]: [] for c in norm["compartments"]}
    for n in norm["nodes"]:
        dw, dh = _default_node_size(n)
        if n["w"] <= 0:
            n["w"] = dw
        if n["h"] <= 0:
            n["h"] = dh
        nodes_by_comp.setdefault(n["compartment"], []).append(n)

    # Determine required canvas width
    min_canvas_w = 880.0
    max_row_w = 0.0
    for c in norm["compartments"]:
        c_nodes = nodes_by_comp.get(c["id"], [])
        if not c_nodes:
            continue
        auto_nodes = [n for n in c_nodes if n["x"] is None or n["y"] is None]
        if auto_nodes:
            per_row = min(len(auto_nodes), 5)
            row_w = sum(n["w"] for n in auto_nodes[:per_row]) + max(0, per_row - 1) * node_gap_x
            max_row_w = max(max_row_w, row_w + comp_pad_x * 2 + margin_x * 2)
        for n in c_nodes:
            if n["x"] is not None:
                max_row_w = max(max_row_w, n["x"] + n["w"] + margin_x + 30.0)

    canvas_w = norm["width"] if norm["width"] > 0 else max(min_canvas_w, max_row_w)
    comp_w = canvas_w - margin_x * 2

    # Position compartments & nodes
    default_heights = {
        "extracellular": 122.0,
        "membrane": 74.0,
        "cytoplasm": 196.0,
        "nucleus": 154.0,
        "custom": 134.0,
    }

    placed_comps: list[dict[str, Any]] = []
    placed_nodes: dict[str, dict[str, Any]] = {}
    cur_y = header_h

    for idx, c in enumerate(norm["compartments"]):
        kind = c["kind"]
        c_nodes = nodes_by_comp.get(c["id"], [])
        auto_nodes = [n for n in c_nodes if n["x"] is None or n["y"] is None]
        explicit_nodes = [n for n in c_nodes if n["x"] is not None and n["y"] is not None]

        # Break auto nodes into rows fitting comp_w
        avail_w = max(260.0, comp_w - comp_pad_x * 2)
        rows: list[list[dict[str, Any]]] = []
        if auto_nodes:
            cur_row: list[dict[str, Any]] = []
            cur_rw = 0.0
            for n in auto_nodes:
                needed = n["w"] if not cur_row else cur_rw + node_gap_x + n["w"]
                if cur_row and needed > avail_w:
                    rows.append(cur_row)
                    cur_row = [n]
                    cur_rw = n["w"]
                else:
                    cur_row.append(n)
                    cur_rw = needed
            if cur_row:
                rows.append(cur_row)

        # Compute compartment height
        base_h = c["height"] if c["height"] > 0 else default_heights.get(kind, 134.0)
        if kind == "membrane":
            comp_h = max(base_h, 74.0)
            # Small gap tightens membrane against extracellular/cytoplasm
        else:
            if rows:
                content_h = sum(max(n["h"] for n in row) for row in rows) + max(0, len(rows) - 1) * node_gap_y
                min_needed = comp_pad_top + content_h + comp_pad_bottom
                comp_h = max(base_h, min_needed)
            else:
                comp_h = base_h

        # Tighten vertical gap directly adjacent to plasma membrane for visual realism
        if idx > 0:
            prev_kind = placed_comps[-1]["kind"]
            if kind == "membrane" or prev_kind == "membrane":
                cur_y += 2.0
            else:
                cur_y += gap_y

        comp_rect = {
            **c,
            "x": margin_x,
            "y": cur_y,
            "w": comp_w,
            "h": comp_h,
        }
        placed_comps.append(comp_rect)

        # Place auto-layout rows centered horizontally & vertically
        if rows:
            if kind == "membrane":
                row = rows[0]
                total_rw = sum(n["w"] for n in row) + max(0, len(row) - 1) * node_gap_x
                rx = margin_x + (comp_w - total_rw) / 2.0
                for n in row:
                    ny = cur_y + (comp_h - n["h"]) / 2.0
                    placed = {**n, "x": rx, "y": ny}
                    placed_nodes[n["id"]] = placed
                    rx += n["w"] + node_gap_x
                # If extra rows overflow membrane, place right below inside membrane box
                for extra_i, erow in enumerate(rows[1:], start=1):
                    total_rw = sum(n["w"] for n in erow) + max(0, len(erow) - 1) * node_gap_x
                    rx = margin_x + (comp_w - total_rw) / 2.0
                    for n in erow:
                        ny = cur_y + (comp_h - n["h"]) / 2.0 + extra_i * 68.0
                        placed_nodes[n["id"]] = {**n, "x": rx, "y": ny}
                        rx += n["w"] + node_gap_x
            else:
                total_ch = sum(max(n["h"] for n in row) for row in rows) + max(0, len(rows) - 1) * node_gap_y
                ry = cur_y + comp_pad_top + max(0.0, (comp_h - comp_pad_top - comp_pad_bottom - total_ch) / 2.0)
                for row in rows:
                    row_h = max(n["h"] for n in row)
                    total_rw = sum(n["w"] for n in row) + max(0, len(row) - 1) * node_gap_x
                    rx = margin_x + (comp_w - total_rw) / 2.0
                    for n in row:
                        ny = ry + (row_h - n["h"]) / 2.0
                        placed_nodes[n["id"]] = {**n, "x": rx, "y": ny}
                        rx += n["w"] + node_gap_x
                    ry += row_h + node_gap_y

        for n in explicit_nodes:
            placed_nodes[n["id"]] = {**n, "x": float(n["x"]), "y": float(n["y"])}

        cur_y += comp_h

    canvas_h = cur_y + 20.0 + legend_h + 18.0
    return {
        "width": int(math.ceil(canvas_w)),
        "height": int(math.ceil(canvas_h)),
        "legend_y": cur_y + 18.0,
        "legend_h": legend_h,
        "compartments": placed_comps,
        "nodes": placed_nodes,
        "edges": norm["edges"],
    }


def _render_membrane_bilayer(comp: dict[str, Any], pal_c: dict[str, str]) -> list[str]:
    """Render an iconic wavy phospholipid bilayer (polar heads + hydrophobic tails)."""
    x = comp["x"]
    y = comp["y"]
    w = comp["w"]
    h = comp["h"]
    top_y = y + 14.0
    bot_y = y + h - 14.0
    head_r = 6.2
    step = 16.0
    wave_amp = 3.2
    wave_period = 180.0

    parts: list[str] = [
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="8" '
        f'fill="{pal_c["fill"]}" stroke="{pal_c["stroke"]}" stroke-width="1" stroke-opacity="0.45"/>'
    ]

    def _wy(base_y: float, px: float) -> float:
        return base_y + wave_amp * math.sin((px - x) * 2.0 * math.pi / wave_period)

    # Tail strands
    tail_paths: list[str] = []
    px = x + 10.0
    while px <= x + w - 10.0:
        ty = _wy(top_y, px) + head_r * 0.8
        by = _wy(bot_y, px) - head_r * 0.8
        mid_y = (ty + by) * 0.5
        for dx in (-2.4, 2.4):
            cx1 = px + dx + (1.6 if dx < 0 else -1.6)
            tail_paths.append(
                f"M {px + dx:.1f} {ty:.1f} Q {cx1:.1f} {(ty + mid_y) * 0.5:.1f} {px + dx:.1f} {mid_y - 2.0:.1f}"
            )
            tail_paths.append(
                f"M {px + dx:.1f} {by:.1f} Q {cx1:.1f} {(by + mid_y) * 0.5:.1f} {px + dx:.1f} {mid_y + 2.0:.1f}"
            )
        px += step

    if tail_paths:
        parts.append(
            f'<path d="{" ".join(tail_paths)}" fill="none" stroke="{pal_c["tail_stroke"]}" '
            f'stroke-width="1.3" stroke-linecap="round" stroke-opacity="0.65"/>'
        )

    # Polar head circles
    heads: list[str] = []
    px = x + 10.0
    while px <= x + w - 10.0:
        ty = _wy(top_y, px)
        by = _wy(bot_y, px)
        heads.append(
            f'<circle cx="{px:.1f}" cy="{ty:.1f}" r="{head_r:.1f}" '
            f'fill="{pal_c["head_fill"]}" stroke="{pal_c["head_stroke"]}" stroke-width="1"/>'
        )
        heads.append(
            f'<circle cx="{px:.1f}" cy="{by:.1f}" r="{head_r:.1f}" '
            f'fill="{pal_c["head_fill"]}" stroke="{pal_c["head_stroke"]}" stroke-width="1"/>'
        )
        px += step
    parts.extend(heads)

    # Compact label pill on left edge
    label = comp["label"]
    if label:
        pw = max(92.0, len(label) * 6.8 + 18.0)
        py = y + (h - 20.0) * 0.5
        parts.append(
            f'<rect x="{x + 12.0:.1f}" y="{py:.1f}" width="{pw:.1f}" height="20" rx="10" '
            f'fill="{pal_c["label_bg"]}" stroke="{pal_c["stroke"]}" stroke-width="0.9" fill-opacity="0.96"/>'
        )
        parts.append(
            f'<text x="{x + 12.0 + pw * 0.5:.1f}" y="{py + 13.8:.1f}" text-anchor="middle" '
            f'font-size="10.5" font-weight="700" fill="{pal_c["label_fg"]}">{html_escape(label)}</text>'
        )
    return parts


def _render_compartment(comp: dict[str, Any], idx: int, pal: dict[str, Any]) -> list[str]:
    kind = comp["kind"]
    pal_c = pal["compartments"].get(kind, pal["compartments"]["custom"])
    if kind == "membrane":
        return _render_membrane_bilayer(comp, pal_c)

    x, y, w, h = comp["x"], comp["y"], comp["w"], comp["h"]
    grad_id = f"pw-comp-grad-{kind}"
    parts: list[str] = []

    if kind == "nucleus":
        # Double-dashed nuclear envelope
        parts.append(
            f'<rect x="{x + 2.0:.1f}" y="{y + 2.0:.1f}" width="{w - 4.0:.1f}" height="{h - 4.0:.1f}" '
            f'rx="38" fill="url(#{grad_id})" stroke="{pal_c["stroke"]}" stroke-width="2.4" stroke-dasharray="14 6"/>'
        )
        parts.append(
            f'<rect x="{x + 8.5:.1f}" y="{y + 8.5:.1f}" width="{w - 17.0:.1f}" height="{h - 17.0:.1f}" '
            f'rx="32" fill="none" stroke="{pal_c["stroke"]}" stroke-width="1.3" stroke-dasharray="8 6" stroke-opacity="0.72"/>'
        )
        # Small nuclear pore highlights along top edge
        for frac in (0.28, 0.52, 0.76):
            px = x + w * frac
            parts.append(
                f'<rect x="{px - 6.0:.1f}" y="{y + 0.5:.1f}" width="12" height="10" rx="3" '
                f'fill="{pal["bg"]}" stroke="{pal_c["stroke"]}" stroke-width="1"/>'
            )
    else:
        dash = ' stroke-dasharray="6 4"' if kind == "custom" else ""
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" '
            f'fill="url(#{grad_id})" stroke="{pal_c["stroke"]}" stroke-width="1.2"{dash}/>'
        )

    label = comp["label"]
    if label:
        lx = x + (26.0 if kind == "nucleus" else 14.0)
        ly = y + 10.0
        pw = max(84.0, len(label) * 7.2 + 20.0)
        parts.append(
            f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{pw:.1f}" height="21" rx="10.5" '
            f'fill="{pal_c["label_bg"]}" stroke="{pal_c["stroke"]}" stroke-width="0.9"/>'
        )
        parts.append(
            f'<text x="{lx + pw * 0.5:.1f}" y="{ly + 14.2:.1f}" text-anchor="middle" '
            f'font-size="10.5" font-weight="700" letter-spacing="0.3" fill="{pal_c["label_fg"]}">'
            f'{html_escape(label)}</text>'
        )
    return parts


def _render_node(
    node: dict[str, Any],
    idx: int,
    pal: dict[str, Any],
    prim_mod: Any | None,
) -> list[str]:
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    cx = x + w * 0.5
    cy = y + h * 0.5
    accents = pal["node_accents"]
    default_stroke, default_fill = accents[idx % len(accents)]
    if node["color"]:
        stroke = _safe_hex(node["color"], default_stroke)
        fill = _lighten_hex(stroke, 0.85)
    else:
        stroke = default_stroke
        fill = default_fill

    prim = node["primitive"]
    parts: list[str] = ['<g filter="url(#pw-shadow)">']

    # Try lazy _bio_primitives first: place vector icon cleanly in left slot of a white card
    # so text and connecting arrows NEVER overlap the icon!
    icon_s = min(max(32.0, h - 16.0), 46.0)
    icon_x = x + 9.0
    icon_y = y + (h - icon_s) * 0.5
    external_svg = _try_bio_primitive_svg(prim_mod, prim, icon_x, icon_y, icon_s, icon_s, stroke, fill)
    used_card_icon_layout = False
    if external_svg is not None:
        used_card_icon_layout = True
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" '
            f'fill="#FFFFFF" fill-opacity="0.97" stroke="{stroke}" stroke-width="1.8"/>'
        )
        parts.append(
            f'<rect x="{icon_x - 2.0:.1f}" y="{icon_y - 2.0:.1f}" width="{icon_s + 4.0:.1f}" '
            f'height="{icon_s + 4.0:.1f}" rx="8" fill="{fill}" fill-opacity="0.65"/>'
        )
        parts.append(external_svg)
    elif prim in ("receptor", "rtk", "gpcr"):
        # Sleek transmembrane receptor: dual extracellular wings + transmembrane barrel + intracellular body
        wing_w = w * 0.42
        parts.append(
            f'<path d="M {cx - 14:.1f} {y + 18:.1f} Q {cx - wing_w:.1f} {y - 2:.1f} {cx - wing_w * 0.72:.1f} {y + 2:.1f} '
            f'L {cx - 10:.1f} {y + 12:.1f} Z" fill="{stroke}" fill-opacity="0.22" stroke="{stroke}" stroke-width="1.6"/>'
        )
        parts.append(
            f'<path d="M {cx + 14:.1f} {y + 18:.1f} Q {cx + wing_w:.1f} {y - 2:.1f} {cx + wing_w * 0.72:.1f} {y + 2:.1f} '
            f'L {cx + 10:.1f} {y + 12:.1f} Z" fill="{stroke}" fill-opacity="0.22" stroke="{stroke}" stroke-width="1.6"/>'
        )
        parts.append(
            f'<rect x="{x:.1f}" y="{y + 12:.1f}" width="{w:.1f}" height="{h - 12:.1f}" rx="14" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
        parts.append(
            f'<rect x="{x + 6:.1f}" y="{y + 17:.1f}" width="{w - 12:.1f}" height="6" rx="3" '
            f'fill="{stroke}" fill-opacity="0.28"/>'
        )
    elif prim in ("channel", "transporter"):
        # Dual-barrel membrane channel
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="18" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
        parts.append(
            f'<line x1="{cx:.1f}" y1="{y + 4:.1f}" x2="{cx:.1f}" y2="{y + h - 4:.1f}" '
            f'stroke="{stroke}" stroke-width="1.4" stroke-dasharray="4 3" stroke-opacity="0.6"/>'
        )
    elif prim in ("ligand", "growth_factor", "molecule"):
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{h * 0.5:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
    elif prim in ("tf", "transcription_factor"):
        parts.append(
            f'<polygon points="{x + 12:.1f},{y:.1f} {x + w - 12:.1f},{y:.1f} {x + w:.1f},{cy:.1f} '
            f'{x + w - 12:.1f},{y + h:.1f} {x + 12:.1f},{y + h:.1f} {x:.1f},{cy:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="2"/>'
        )
    elif prim in ("dna", "gene"):
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="10" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.8"/>'
        )
        # Subtle mini double-helix ribbon across bottom edge
        hx0 = x + 14.0
        hx1 = x + w - 14.0
        hy = y + h - 7.0
        pts1 = []
        pts2 = []
        for s in range(9):
            t = s / 8.0
            px = hx0 + (hx1 - hx0) * t
            off = 3.0 * math.sin(t * math.pi * 4.0)
            pts1.append(f"{'M' if s == 0 else 'L'} {px:.1f} {hy + off:.1f}")
            pts2.append(f"{'M' if s == 0 else 'L'} {px:.1f} {hy - off:.1f}")
        parts.append(
            f'<path d="{" ".join(pts1)}" fill="none" stroke="{stroke}" stroke-width="1.1" stroke-opacity="0.55"/>'
        )
        parts.append(
            f'<path d="{" ".join(pts2)}" fill="none" stroke="{stroke}" stroke-width="1.1" stroke-opacity="0.35"/>'
        )
    else:
        # Sleek BioRender-style rounded protein/kinase card
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="12" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="1.9"/>'
        )
        # Accent left strip inside rounded card
        parts.append(
            f'<rect x="{x + 5.0:.1f}" y="{y + 8.0:.1f}" width="4" height="{h - 16.0:.1f}" rx="2" '
            f'fill="{stroke}" fill-opacity="0.72"/>'
        )

    parts.append("</g>")

    # Labels (left-aligned right of icon when card-icon layout is active; centered otherwise)
    if used_card_icon_layout:
        tx = icon_x + icon_s + 11.0
        label_y = cy - 4.0 if node["sublabel"] else cy + 4.5
        parts.append(
            f'<text x="{tx:.1f}" y="{label_y:.1f}" text-anchor="start" '
            f'font-size="12.2" font-weight="700" fill="{pal["text"]}">{html_escape(node["label"])}</text>'
        )
        if node["sublabel"]:
            sub_y = label_y + 15.0
            parts.append(
                f'<text x="{tx:.1f}" y="{sub_y:.1f}" text-anchor="start" '
                f'font-size="9.8" font-weight="500" fill="{pal["subtext"]}">{html_escape(node["sublabel"])}</text>'
            )
    else:
        label_y = cy + (1.0 if prim in ("receptor", "rtk", "gpcr") else -5.0 if node["sublabel"] else 4.0)
        if node["sublabel"] and prim in ("receptor", "rtk", "gpcr"):
            label_y = cy - 1.0
        parts.append(
            f'<text x="{cx:.1f}" y="{label_y:.1f}" text-anchor="middle" '
            f'font-size="12.5" font-weight="700" fill="{pal["text"]}">{html_escape(node["label"])}</text>'
        )
        if node["sublabel"]:
            sub_y = label_y + 14.5
            parts.append(
                f'<text x="{cx:.1f}" y="{sub_y:.1f}" text-anchor="middle" '
                f'font-size="10" font-weight="500" fill="{pal["subtext"]}">{html_escape(node["sublabel"])}</text>'
            )

    # Crisp PTM badges (P, Ub, Ac, custom) at top-right
    if node["badges"]:
        bx = x + w - 4.0
        by = y + (10.0 if prim in ("receptor", "rtk", "gpcr") else 2.0)
        for badge in reversed(node["badges"]):
            btext = badge["text"]
            bg_def, fg_def = pal["badges"].get(btext, pal["badges"]["default"])
            b_fill = _safe_hex(badge["color"], bg_def) if badge["color"] else bg_def
            b_fg = "#FFFFFF" if badge["color"] else fg_def
            if len(btext) <= 2:
                br = 10.5 if len(btext) == 1 else 11.5
                parts.append(
                    f'<circle cx="{bx:.1f}" cy="{by:.1f}" r="{br:.1f}" '
                    f'fill="{b_fill}" stroke="#FFFFFF" stroke-width="1.8"/>'
                )
                parts.append(
                    f'<text x="{bx:.1f}" y="{by + 3.6:.1f}" text-anchor="middle" '
                    f'font-size="9.5" font-weight="800" fill="{b_fg}">{html_escape(btext)}</text>'
                )
                bx -= br * 2.0 + 3.0
            else:
                bw = max(28.0, len(btext) * 6.5 + 10.0)
                parts.append(
                    f'<rect x="{bx - bw * 0.5:.1f}" y="{by - 10.0:.1f}" width="{bw:.1f}" height="20" rx="10" '
                    f'fill="{b_fill}" stroke="#FFFFFF" stroke-width="1.8"/>'
                )
                parts.append(
                    f'<text x="{bx:.1f}" y="{by + 3.6:.1f}" text-anchor="middle" '
                    f'font-size="9.2" font-weight="800" fill="{b_fg}">{html_escape(btext)}</text>'
                )
                bx -= bw + 4.0
    return parts


def _rect_port(node: dict[str, Any], side: str) -> tuple[float, float]:
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    if side == "top":
        return (x + w * 0.5, y)
    if side == "bottom":
        return (x + w * 0.5, y + h)
    if side == "left":
        return (x, y + h * 0.5)
    return (x + w, y + h * 0.5)


def _choose_ports(src: dict[str, Any], dst: dict[str, Any]) -> tuple[str, str]:
    scx, scy = src["x"] + src["w"] * 0.5, src["y"] + src["h"] * 0.5
    dcx, dcy = dst["x"] + dst["w"] * 0.5, dst["y"] + dst["h"] * 0.5
    dx = dcx - scx
    dy = dcy - scy
    if abs(dy) >= abs(dx) * 0.55:
        if dy >= 0:
            return ("bottom", "top")
        return ("top", "bottom")
    if dx >= 0:
        return ("right", "left")
    return ("left", "right")


def _render_edge_parts(
    edge: dict[str, Any],
    src: dict[str, Any],
    dst: dict[str, Any],
    pal: dict[str, Any],
    *,
    arc_offset: float = 0.0,
) -> tuple[list[str], list[str]]:
    kind = edge["kind"]
    stroke = _safe_hex(edge["color"], pal["edges"][kind]) if edge["color"] else pal["edges"][kind]

    if kind == "feedback":
        s_side, d_side = "right", "right"
        if src["x"] < dst["x"]:
            s_side, d_side = "left", "left"
    else:
        s_side, d_side = _choose_ports(src, dst)

    x1, y1 = _rect_port(src, s_side)
    x2, y2 = _rect_port(dst, d_side)

    # Compute smooth cubic Bezier control points
    dx = x2 - x1
    dy = y2 - y1
    dist = math.hypot(dx, dy)
    ctrl = max(36.0, min(110.0, dist * 0.42))

    if kind == "feedback":
        side_dir = 1.0 if s_side == "right" else -1.0
        sweep = max(58.0, min(130.0, abs(dy) * 0.36)) * side_dir + arc_offset
        c1x, c1y = x1 + sweep, y1
        c2x, c2y = x2 + sweep, y2
    elif s_side in ("top", "bottom"):
        dir_y = 1.0 if s_side == "bottom" else -1.0
        c1x, c1y = x1 + arc_offset, y1 + dir_y * ctrl
        c2x, c2y = x2 + arc_offset, y2 - dir_y * ctrl
    else:
        dir_x = 1.0 if s_side == "right" else -1.0
        c1x, c1y = x1 + dir_x * ctrl, y1 + arc_offset
        c2x, c2y = x2 - dir_x * ctrl, y2 + arc_offset

    # Shorten endpoint slightly so markers never bury inside node stroke
    dash_attr = ' stroke-dasharray="6 4"' if edge["dashed"] else ""
    marker_end = f' marker-end="url(#pw-marker-{kind})"'
    marker_start = f' marker-start="url(#pw-marker-bind-start)"' if kind == "bind" else ""

    path_d = f"M {x1:.1f} {y1:.1f} C {c1x:.1f} {c1y:.1f}, {c2x:.1f} {c2y:.1f}, {x2:.1f} {y2:.1f}"
    path_parts: list[str] = [
        f'<path d="{path_d}" fill="none" stroke="{stroke}" stroke-width="2.1" '
        f'stroke-linecap="round"{dash_attr}{marker_start}{marker_end}/>'
    ]

    label_parts: list[str] = []
    label = edge["label"]
    if label:
        # Midpoint of cubic Bezier at t = 0.5
        t = 0.5
        mt = 1.0 - t
        mx = mt**3 * x1 + 3 * mt**2 * t * c1x + 3 * mt * t**2 * c2x + t**3 * x2
        my = mt**3 * y1 + 3 * mt**2 * t * c1y + 3 * mt * t**2 * c2y + t**3 * y2
        pw = max(36.0, len(label) * 6.4 + 14.0)
        # For tight horizontal edges, lift pill cleanly above the arrow into whitespace.
        if s_side in ("left", "right") and abs(y2 - y1) < 28.0 and abs(x2 - x1) < pw + 18.0:
            my -= 16.0
        label_parts.append(
            f'<rect x="{mx - pw * 0.5:.1f}" y="{my - 9.5:.1f}" width="{pw:.1f}" height="19" rx="9.5" '
            f'fill="{pal["label_bg"]}" fill-opacity="0.98" stroke="{pal["label_border"]}" stroke-width="0.9"/>'
        )
        label_parts.append(
            f'<text x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle" '
            f'font-size="9.5" font-weight="600" fill="{pal["label_fg"]}">{html_escape(label)}</text>'
        )
    return path_parts, label_parts


def _render_edge(
    edge: dict[str, Any],
    src: dict[str, Any],
    dst: dict[str, Any],
    pal: dict[str, Any],
    *,
    arc_offset: float = 0.0,
) -> list[str]:
    path_parts, label_parts = _render_edge_parts(edge, src, dst, pal, arc_offset=arc_offset)
    return path_parts + label_parts


def _build_defs(pal: dict[str, Any]) -> list[str]:
    parts: list[str] = ["<defs>"]
    # Compartment background gradients
    for kind in ("extracellular", "cytoplasm", "nucleus", "custom"):
        pc = pal["compartments"][kind]
        parts.append(
            f'  <linearGradient id="pw-comp-grad-{kind}" x1="0%" y1="0%" x2="0%" y2="100%">'
            f'<stop offset="0%" stop-color="{pc["fill"]}"/>'
            f'<stop offset="100%" stop-color="{pc["fill2"]}"/>'
            f"</linearGradient>"
        )

    # Subtle node drop shadow
    parts.append(
        '  <filter id="pw-shadow" x="-12%" y="-12%" width="124%" height="132%">'
        '<feDropShadow dx="0" dy="2" stdDeviation="2.5" flood-color="#0F172A" flood-opacity="0.10"/>'
        "</filter>"
    )

    # Edge markers (zero duplicate IDs)
    ec = pal["edges"]
    # Pointed arrows for activate, translocate, feedback
    for mk in ("activate", "translocate", "feedback"):
        parts.append(
            f'  <marker id="pw-marker-{mk}" viewBox="0 0 12 12" refX="10" refY="6" '
            f'markerWidth="7.5" markerHeight="7.5" orient="auto">'
            f'<path d="M 1 1.5 L 11 6 L 1 10.5 L 3.4 6 z" fill="{ec[mk]}"/></marker>'
        )
    # Perpendicular blunt T-bar (-|) for inhibit
    parts.append(
        f'  <marker id="pw-marker-inhibit" viewBox="0 0 10 14" refX="8" refY="7" '
        f'markerWidth="8" markerHeight="10" orient="auto">'
        f'<line x1="8" y1="1.2" x2="8" y2="12.8" stroke="{ec["inhibit"]}" stroke-width="2.8" stroke-linecap="round"/>'
        f"</marker>"
    )
    # Diamond for bind (target + start)
    parts.append(
        f'  <marker id="pw-marker-bind" viewBox="0 0 12 12" refX="9" refY="6" '
        f'markerWidth="7" markerHeight="7" orient="auto">'
        f'<polygon points="6,1.2 10.8,6 6,10.8 1.2,6" fill="{ec["bind"]}"/></marker>'
    )
    parts.append(
        f'  <marker id="pw-marker-bind-start" viewBox="0 0 12 12" refX="3" refY="6" '
        f'markerWidth="7" markerHeight="7" orient="auto">'
        f'<polygon points="6,1.2 10.8,6 6,10.8 1.2,6" fill="{ec["bind"]}"/></marker>'
    )
    # Open circle for catalyze
    parts.append(
        f'  <marker id="pw-marker-catalyze" viewBox="0 0 12 12" refX="9.5" refY="6" '
        f'markerWidth="7.5" markerHeight="7.5" orient="auto">'
        f'<circle cx="6" cy="6" r="4.2" fill="#FFFFFF" stroke="{ec["catalyze"]}" stroke-width="2"/></marker>'
    )
    parts.append("</defs>")
    return parts


def _render_legend(layout: dict[str, Any], pal: dict[str, Any]) -> list[str]:
    used_kinds = []
    for e in layout["edges"]:
        if e["kind"] not in used_kinds:
            used_kinds.append(e["kind"])
    items = used_kinds if used_kinds else list(SUPPORTED_EDGE_KINDS)

    w = layout["width"]
    ly = layout["legend_y"]
    lh = layout["legend_h"]
    lx = 36.0
    lw = w - 72.0

    parts: list[str] = [
        f'<rect x="{lx:.1f}" y="{ly:.1f}" width="{lw:.1f}" height="{lh:.1f}" rx="10" '
        f'fill="{pal["legend_bg"]}" stroke="{pal["legend_border"]}" stroke-width="1"/>'
    ]

    item_w = min(132.0, (lw - 32.0) / max(1, len(items)))
    total_w = item_w * len(items)
    cur_x = lx + (lw - total_w) * 0.5
    mid_y = ly + lh * 0.5

    for kind in items:
        color = pal["edges"][kind]
        dash = ' stroke-dasharray="5 3"' if kind in ("translocate", "feedback") else ""
        parts.append(
            f'<line x1="{cur_x + 6:.1f}" y1="{mid_y:.1f}" x2="{cur_x + 38:.1f}" y2="{mid_y:.1f}" '
            f'stroke="{color}" stroke-width="2.1"{dash} marker-end="url(#pw-marker-{kind})"/>'
        )
        parts.append(
            f'<text x="{cur_x + 48:.1f}" y="{mid_y + 3.8:.1f}" '
            f'font-size="11" font-weight="600" fill="{pal["text"]}">{html_escape(_EDGE_LEGEND_LABELS[kind])}</text>'
        )
        cur_x += item_w
    return parts


def render_pathway_svg(spec: dict[str, Any], *, palette_name: str | None = None) -> str:
    """Render a signaling pathway specification to strictly valid vector SVG."""
    norm = _normalize_spec(spec)
    _, pal = _resolve_palette(palette_name or spec.get("palette"))
    layout = _compute_layout(norm)
    prim_mod = _load_bio_primitives()

    w = layout["width"]
    h = layout["height"]
    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
        f'viewBox="0 0 {w} {h}" font-family="{_FONT_SANS}">',
    ]
    parts.extend(_build_defs(pal))
    parts.append(f'<rect x="0" y="0" width="{w}" height="{h}" fill="{pal["bg"]}"/>')

    # Header title / subtitle
    ty = 34.0
    if norm["title"]:
        parts.append(
            f'<text x="{w * 0.5:.1f}" y="{ty:.1f}" text-anchor="middle" '
            f'font-size="20" font-weight="800" fill="{pal["title"]}">{html_escape(norm["title"])}</text>'
        )
        ty += 22.0
    if norm["subtitle"]:
        parts.append(
            f'<text x="{w * 0.5:.1f}" y="{ty:.1f}" text-anchor="middle" '
            f'font-size="12" font-weight="500" fill="{pal["subtitle"]}">{html_escape(norm["subtitle"])}</text>'
        )

    # Compartments layer
    for idx, comp in enumerate(layout["compartments"]):
        parts.extend(_render_compartment(comp, idx, pal))

    # Edge paths layer (under nodes), edge label pills deferred to top z-order
    pair_counts: dict[tuple[str, str], int] = {}
    edge_label_parts: list[str] = []
    for edge in layout["edges"]:
        key = tuple(sorted((edge["source"], edge["target"])))
        seen = pair_counts.get(key, 0)
        pair_counts[key] = seen + 1
        offset = 0.0 if seen == 0 else (24.0 if seen % 2 == 1 else -24.0) * ((seen + 1) // 2)
        src = layout["nodes"][edge["source"]]
        dst = layout["nodes"][edge["target"]]
        p_parts, l_parts = _render_edge_parts(edge, src, dst, pal, arc_offset=offset)
        parts.extend(p_parts)
        edge_label_parts.extend(l_parts)

    # Nodes layer
    for idx, node in enumerate(layout["nodes"].values()):
        parts.extend(_render_node(node, idx, pal, prim_mod))

    # Edge label pills on top of nodes so pills are never clipped or occluded
    parts.extend(edge_label_parts)

    # Legend layer
    parts.extend(_render_legend(layout, pal))
    parts.append("</svg>\n")

    svg = "\n".join(parts)
    # Validate strict XML well-formedness before returning
    ET.fromstring(svg)
    return svg


def render_pathway_drawio(spec: dict[str, Any], *, palette_name: str | None = None) -> str:
    """Export editable diagrams.net / VS Code Draw.io mxGraph XML."""
    norm = _normalize_spec(spec)
    _, pal = _resolve_palette(palette_name or spec.get("palette"))
    layout = _compute_layout(norm)
    w = layout["width"]
    h = layout["height"]

    mxfile = ET.Element(
        "mxfile",
        attrib={
            "host": "yf-design",
            "agent": "yf-design/5.47.0",
            "version": "24.0.0",
            "type": "device",
        },
    )
    diagram = ET.SubElement(
        mxfile,
        "diagram",
        attrib={"id": "yf-pathway", "name": norm["title"] or "Signaling Pathway"},
    )
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        attrib={
            "dx": str(max(1000, w)),
            "dy": str(max(700, h)),
            "grid": "1",
            "gridSize": "10",
            "guides": "1",
            "tooltips": "1",
            "connect": "1",
            "arrows": "1",
            "fold": "1",
            "page": "1",
            "pageScale": "1",
            "pageWidth": str(w),
            "pageHeight": str(h),
            "background": pal["bg"],
            "math": "0",
            "shadow": "0",
        },
    )
    root = ET.SubElement(model, "root")
    ET.SubElement(root, "mxCell", attrib={"id": "0"})
    ET.SubElement(root, "mxCell", attrib={"id": "1", "parent": "0"})

    # Compartment swimlane containers
    comp_cell_id: dict[str, str] = {}
    comp_origin: dict[str, tuple[float, float]] = {}
    for comp in layout["compartments"]:
        cid = f"comp_{comp['id']}"
        comp_cell_id[comp["id"]] = cid
        comp_origin[comp["id"]] = (comp["x"], comp["y"])
        pc = pal["compartments"].get(comp["kind"], pal["compartments"]["custom"])
        dash = "dashed=1;dashPattern=8 4;" if comp["kind"] in ("nucleus", "custom") else ""
        arc = "arcSize=20;" if comp["kind"] == "nucleus" else "arcSize=6;"
        style = (
            f"swimlane;whiteSpace=wrap;html=1;rounded=1;{arc}{dash}"
            f"startSize=24;fillColor={pc['fill']};strokeColor={pc['stroke']};"
            f"fontColor={pc['label_fg']};fontSize=11;fontStyle=1;"
            f"swimlaneFillColor={pc['fill']};container=1;collapsible=0;strokeWidth=1.5;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": comp["label"],
                "style": style,
                "vertex": "1",
                "parent": "1",
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            attrib={
                "x": f"{comp['x']:.1f}",
                "y": f"{comp['y']:.1f}",
                "width": f"{comp['w']:.1f}",
                "height": f"{comp['h']:.1f}",
                "as": "geometry",
            },
        )

    # Nodes & badges
    node_cell_id: dict[str, str] = {}
    accents = pal["node_accents"]
    for idx, (nid, node) in enumerate(layout["nodes"].items()):
        cid = f"node_{nid}"
        node_cell_id[nid] = cid
        default_stroke, default_fill = accents[idx % len(accents)]
        stroke = _safe_hex(node["color"], default_stroke) if node["color"] else default_stroke
        fill = _lighten_hex(stroke, 0.85) if node["color"] else default_fill

        parent_id = "1"
        rx, ry = node["x"], node["y"]
        comp_id = node["compartment"]
        if comp_id in comp_cell_id:
            parent_id = comp_cell_id[comp_id]
            gx, gy = comp_origin[comp_id]
            rx = node["x"] - gx
            ry = node["y"] - gy

        val = html_escape(node["label"])
        if node["sublabel"]:
            val = (
                f"<b>{html_escape(node['label'])}</b>"
                f"<br/><font style='font-size:10px' color='{pal['subtext']}'>{html_escape(node['sublabel'])}</font>"
            )

        arc = "arcSize=50;" if node["primitive"] in ("ligand", "growth_factor", "molecule") else "arcSize=16;"
        style = (
            f"rounded=1;whiteSpace=wrap;html=1;{arc}"
            f"fillColor={fill};strokeColor={stroke};fontColor={pal['text']};"
            f"fontSize=12;strokeWidth=1.8;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": val,
                "style": style,
                "vertex": "1",
                "parent": parent_id,
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            attrib={
                "x": f"{rx:.1f}",
                "y": f"{ry:.1f}",
                "width": f"{node['w']:.1f}",
                "height": f"{node['h']:.1f}",
                "as": "geometry",
            },
        )

        # PTM badges attached to same parent container
        for b_idx, badge in enumerate(node["badges"]):
            btext = badge["text"]
            bg_def, fg_def = pal["badges"].get(btext, pal["badges"]["default"])
            b_fill = _safe_hex(badge["color"], bg_def) if badge["color"] else bg_def
            b_fg = "#FFFFFF" if badge["color"] else fg_def
            b_cid = f"badge_{nid}_{b_idx}"
            b_style = (
                f"ellipse;whiteSpace=wrap;html=1;fillColor={b_fill};strokeColor=#FFFFFF;"
                f"fontColor={b_fg};fontSize=9;fontStyle=1;strokeWidth=1.5;"
            )
            b_cell = ET.SubElement(
                root,
                "mxCell",
                attrib={
                    "id": b_cid,
                    "value": html_escape(btext),
                    "style": b_style,
                    "vertex": "1",
                    "parent": parent_id,
                },
            )
            ET.SubElement(
                b_cell,
                "mxGeometry",
                attrib={
                    "x": f"{rx + node['w'] - 16.0 - b_idx * 22.0:.1f}",
                    "y": f"{ry - 8.0:.1f}",
                    "width": "22",
                    "height": "22",
                    "as": "geometry",
                },
            )

    # Edges with explicit arrow heads
    _drawio_markers = {
        "activate": "endArrow=classic;endFill=1;",
        "inhibit": "endArrow=dash;endFill=0;endSize=10;",
        "translocate": "endArrow=classic;endFill=1;",
        "bind": "startArrow=diamondThin;startFill=1;endArrow=diamondThin;endFill=1;",
        "catalyze": "endArrow=oval;endFill=0;endSize=8;",
        "feedback": "endArrow=classic;endFill=1;",
    }
    for edge in layout["edges"]:
        kind = edge["kind"]
        stroke = _safe_hex(edge["color"], pal["edges"][kind]) if edge["color"] else pal["edges"][kind]
        dashed = "dashed=1;dashPattern=6 4;" if edge["dashed"] else ""
        style = (
            f"curved=1;rounded=1;html=1;{_drawio_markers.get(kind, _drawio_markers['activate'])}"
            f"strokeColor={stroke};fontColor={pal['label_fg']};"
            f"labelBackgroundColor={pal['label_bg']};fontSize=10;strokeWidth=2;{dashed}"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": f"edge_{edge['id']}",
                "value": edge["label"],
                "style": style,
                "edge": "1",
                "parent": "1",
                "source": node_cell_id[edge["source"]],
                "target": node_cell_id[edge["target"]],
            },
        )
        ET.SubElement(cell, "mxGeometry", attrib={"relative": "1", "as": "geometry"})

    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(mxfile, encoding="unicode") + "\n"


def _build_export_html(svg: str, width: int, height: int, bg: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>"
        f"html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background:{bg};}}"
        "svg{display:block;}"
        "</style></head>"
        f"<body>{svg}</body></html>"
    )


def render_pathway_diagram(
    spec: dict[str, Any],
    out_base: str | Path,
    *,
    formats: tuple[str, ...] = ("svg", "png", "pdf", "drawio"),
    dpi: int = 300,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """Render signaling pathway and export requested formats (svg, png, pdf, drawio)."""
    chosen_pal, pal = _resolve_palette(palette_name or spec.get("palette"))
    norm = _normalize_spec(spec)
    layout = _compute_layout(norm)
    w = int(layout["width"])
    h = int(layout["height"])

    base = Path(out_base)
    base.parent.mkdir(parents=True, exist_ok=True)
    # Normalize formats
    fmt_list = [str(f).strip().lower().lstrip(".") for f in formats if str(f).strip()]
    outputs: dict[str, str] = {}

    svg_content = render_pathway_svg(spec, palette_name=chosen_pal)

    if "svg" in fmt_list:
        svg_path = base.with_suffix(".svg")
        svg_path.write_text(svg_content, encoding="utf-8")
        outputs["svg"] = str(svg_path)

    if "drawio" in fmt_list:
        drawio_content = render_pathway_drawio(spec, palette_name=chosen_pal)
        drawio_path = base.with_suffix(".drawio")
        drawio_path.write_text(drawio_content, encoding="utf-8")
        outputs["drawio"] = str(drawio_path)

    if "png" in fmt_list or "pdf" in fmt_list:
        target_dpi = max(72, int(dpi))
        dpr = max(1.0, min(4.0, float(target_dpi) / 96.0))
        export_html = _build_export_html(svg_content, w, h, pal["bg"])
        with open_browser() as browser:
            page = browser.new_page(
                viewport={"width": w, "height": h},
                offline=True,
                device_scale_factor=dpr,
            )
            try:
                page.set_content(export_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                if "png" in fmt_list:
                    png_path = base.with_suffix(".png")
                    raw_png = page.screenshot(type="png", full_page=False)
                    try:
                        from PIL import Image

                        with Image.open(BytesIO(raw_png)) as im:
                            im.save(png_path, format="PNG", dpi=(target_dpi, target_dpi))
                    except Exception:
                        png_path.write_bytes(raw_png)
                    outputs["png"] = str(png_path)
                if "pdf" in fmt_list:
                    pdf_path = base.with_suffix(".pdf")
                    page.pdf(
                        path=str(pdf_path),
                        width=f"{w}px",
                        height=f"{h}px",
                        print_background=True,
                        margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                    )
                    outputs["pdf"] = str(pdf_path)
            finally:
                page.close()

    return {
        "ok": True,
        "palette": chosen_pal,
        "width": w,
        "height": h,
        "dpi": int(dpi),
        "outputs": outputs,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pathway_diagram.py",
        description="BioRender-grade signaling pathway & mechanism canvas engine.",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    p_render = sub.add_parser("render", help="Render a pathway JSON spec to SVG/PNG/PDF/drawio.")
    p_render.add_argument("spec", help="Path to pathway JSON specification file.")
    p_render.add_argument("--out", required=True, help="Output base path (without extension).")
    p_render.add_argument(
        "--formats",
        default="svg,png,pdf,drawio",
        help="Comma-separated export formats (default: svg,png,pdf,drawio).",
    )
    p_render.add_argument(
        "--palette",
        default=None,
        help="Color palette name (nature, cell, minimal).",
    )
    p_render.add_argument(
        "--dpi",
        type=int,
        default=300,
        help="Raster PNG DPI (default: 300).",
    )
    p_render.add_argument(
        "--json",
        action="store_true",
        help="Print JSON summary to stdout.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = _build_parser()
    args = parser.parse_args(argv)
    if args.command == "render":
        spec = read_json(Path(args.spec))
        fmts = tuple(f.strip() for f in str(args.formats).split(",") if f.strip())
        res = render_pathway_diagram(
            spec,
            args.out,
            formats=fmts,
            dpi=args.dpi,
            palette_name=args.palette,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"Rendered pathway ({res['width']}x{res['height']}, palette={res['palette']}):")
            for k, v in res["outputs"].items():
                print(f"  {k}: {v}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
