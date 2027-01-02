"""yf-design v5.8.0 统一架构图引擎：
- 模式一 (`mode="system"`)：可二次拖拽编辑 `.drawio` (mxGraph XML) + 出版级纯净矢量 `.svg` + 300 DPI `.png` + 单页 `.pdf`；
- 模式二 (`mode="neural"`)：`PlotNeuralNet` 风格 2.5D 等轴测深度神经网络 / Transformer 张量架构图 → `.svg` + 原生 TikZ `.tex`（可选本机 `tectonic` 真编译为 `*_tikz.pdf`）+ `.drawio` + 300 DPI `.png` + 单页 `.pdf`。

零新增第三方依赖：仅使用 Python 标准库、`palette.py`、`_common.py`、Playwright/Pillow 与本机 `tectonic`。
"""
from __future__ import annotations

import argparse
from collections import deque
from html import escape as html_escape
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import importlib
import subprocess
import sys

from typing import Any





SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    configure_utf8_stdio,
    count_pdf_pages,
    has_cjk,
    open_browser,
    read_json,
)
from palette import (
    ALL_PALETTES,
    colorblind_safe_series,
    ensure_contrast,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    parse_hex,
    resolve_theme,
)

SUPPORTED_MODES: tuple[str, ...] = ("system", "neural")
SUPPORTED_DIRECTIONS: tuple[str, ...] = ("LR", "TB")
SUPPORTED_SHAPES: tuple[str, ...] = (
    "rounded",
    "cylinder",
    "hexagon",
    "diamond",
    "document",
    "stadium",
)
SUPPORTED_ROLES: tuple[str, ...] = (
    "input",
    "process",
    "storage",
    "highlight",
    "decision",
    "output",
)
SUPPORTED_NEURAL_LAYER_TYPES: tuple[str, ...] = (
    "input",
    "conv",
    "pool",
    "transformer",
    "attention",
    "mlp",
    "upconv",
    "concat",
    "output",
)
SUPPORTED_NEURAL_CONNECTIONS: tuple[str, ...] = ("forward", "skip", "residual")

_NEURAL_LEGEND_LABELS: dict[str, str] = {
    "input": "Input",
    "conv": "Conv / Stem",
    "pool": "Pooling",
    "transformer": "Transformer",
    "attention": "Attention",
    "mlp": "MLP / FFN",
    "upconv": "UpConv / Decode",
    "concat": "Concat / Fuse",
    "output": "Output",
}

_FONT_SANS = "'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif"
_FONT_MONO = "'Cascadia Mono', 'JetBrains Mono', 'Consolas', 'Courier New', monospace"
_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")


# ---------------------------------------------------------------------------
# 通用工具：文本视觉宽度、颜色、LaTeX 转义、路径与 Tectonic 探测
# ---------------------------------------------------------------------------


def _safe_hex(raw: str, fallback: str = "#1F4E79") -> str:
    r, g, b = parse_hex(raw, fallback=fallback.lstrip("#"))
    return nudge_away_from_tailwind(f"#{r:02X}{g:02X}{b:02X}")


def _visual_text_width(text: str, font_size: float) -> float:
    """估算单行文本的视觉像素宽度（中英文混排零截断）。"""
    total = 0.0
    for ch in str(text or ""):
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
            or code > 0x2E80
        ):
            total += 1.06 * font_size
        elif ch in "WM@#%&":
            total += 0.82 * font_size
        elif ch in "ilI1.,:;|!()[]":
            total += 0.36 * font_size
        else:
            total += 0.60 * font_size
    return total


def _resolve_arch_theme(palette_name: str | None) -> tuple[str, dict[str, Any]]:
    chosen = str(palette_name or "academic-paper").strip().lower()
    if chosen not in ALL_PALETTES:
        raise ValueError(f"未知色板 {chosen!r}，可选：{', '.join(ALL_PALETTES)}")
    theme = resolve_theme(palette_name=chosen)
    assert theme is not None
    return chosen, theme


def _extract_all_hexes(text: str) -> list[str]:
    return sorted({m.group(0).upper() for m in _HEX_RE.finditer(text or "")})


def _artifact_path(out_base: Path, ext: str) -> Path:
    base = Path(out_base)
    if base.suffix.lower() in {".svg", ".png", ".pdf", ".drawio", ".tex"}:
        return base.with_suffix(ext)
    return base.parent / f"{base.name}{ext}"


def _tikz_pdf_path(out_base: Path) -> Path:
    base = Path(out_base)
    stem = base.stem if base.suffix.lower() in {".svg", ".png", ".pdf", ".drawio", ".tex"} else base.name
    return base.parent / f"{stem}_tikz.pdf"


def _find_tectonic_binary(project_dir: Path | None = None) -> str | None:
    env_bin = (os.environ.get("TECTONIC_BIN") or "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    search_roots: list[Path] = []
    if project_dir is not None:
        search_roots.append(project_dir)
    if len(SCRIPT_DIR.parents) >= 2:
        search_roots.append(SCRIPT_DIR.parents[1])
    for root in search_roots:
        for rel in (".yf-design-runtime/bin/tectonic.exe", ".yf-design-runtime/bin/tectonic"):
            cand = root / rel
            if cand.is_file():
                return str(cand)
    shutil = __import__("shutil")
    found = shutil.which("tectonic")
    if found:
        return found
    for fallback in (Path("D:/Tectonic/tectonic.exe"), Path("C:/Tectonic/tectonic.exe")):
        if fallback.is_file():
            return str(fallback)
    return None


def _build_tex_env() -> dict[str, str]:
    env = dict(os.environ)
    if not env.get("HTTPS_PROXY") and not env.get("https_proxy"):
        import urllib.request
        proxies = urllib.request.getproxies()
        https_p = proxies.get("https") or proxies.get("http")
        http_p = proxies.get("http") or https_p
        if https_p:
            env["HTTPS_PROXY"] = https_p
        if http_p:
            env["HTTP_PROXY"] = http_p
    if not env.get("TECTONIC_CACHE_DIR") and Path("D:/Tectonic/cache").is_dir():
        env["TECTONIC_CACHE_DIR"] = "D:\\Tectonic\\cache"
    return env


def _esc_tex(text: str) -> str:
    s = str(text or "")
    s = s.replace("\\", "\\textbackslash{}")
    for ch, repl in (
        ("&", "\\&"),
        ("%", "\\%"),
        ("$", "\\$"),
        ("#", "\\#"),
        ("_", "\\_"),
        ("{", "\\{"),
        ("}", "\\}"),
        ("~", "\\textasciitilde{}"),
        ("^", "\\textasciicircum{}"),
        ("×", "$\\times$"),
        ("→", "$\\rightarrow$"),
    ):
        s = s.replace(ch, repl)
    return s


# ---------------------------------------------------------------------------
# 几何碰撞检测工具（严格 AABB 与 Liang-Barsky 线段检测）
# ---------------------------------------------------------------------------


def _aabb_overlap(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
    *,
    margin: float = 0.0,
) -> bool:
    ix = min(a[2] + margin, b[2] + margin) - max(a[0] - margin, b[0] - margin)
    iy = min(a[3] + margin, b[3] + margin) - max(a[1] - margin, b[1] - margin)
    return ix > 1e-6 and iy > 1e-6


def _segment_intersects_aabb(
    p1: tuple[float, float],
    p2: tuple[float, float],
    box: tuple[float, float, float, float],
) -> bool:
    """Liang-Barsky 精确检测线段 p1->p2 是否与矩形 (x0, y0, x1, y1) 相交。"""
    x0, y0, x1, y1 = box
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-dx, p1[0] - x0),
        (dx, x1 - p1[0]),
        (-dy, p1[1] - y0),
        (dy, y1 - p1[1]),
    ):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _orthogonal_svg_path(points: list[tuple[float, float]], radius: float = 8.0) -> str:
    """将正交折线转为带平滑圆角拐点的 SVG path 字符串。"""
    pts: list[tuple[float, float]] = []
    for pt in points:
        if not pts or math.hypot(pt[0] - pts[-1][0], pt[1] - pts[-1][1]) > 0.5:
            pts.append((float(pt[0]), float(pt[1])))
    if len(pts) < 2:
        return ""
    if len(pts) == 2:
        return f"M {pts[0][0]:.1f} {pts[0][1]:.1f} L {pts[1][0]:.1f} {pts[1][1]:.1f}"
    cmds = [f"M {pts[0][0]:.1f} {pts[0][1]:.1f}"]
    for i in range(1, len(pts) - 1):
        p_prev = pts[i - 1]
        p_cur = pts[i]
        p_next = pts[i + 1]
        v1x, v1y = p_prev[0] - p_cur[0], p_prev[1] - p_cur[1]
        v2x, v2y = p_next[0] - p_cur[0], p_next[1] - p_cur[1]
        len1 = math.hypot(v1x, v1y)
        len2 = math.hypot(v2x, v2y)
        if len1 < 1e-3 or len2 < 1e-3:
            cmds.append(f"L {p_cur[0]:.1f} {p_cur[1]:.1f}")
            continue
        r = min(radius, len1 * 0.42, len2 * 0.42)
        c1x = p_cur[0] + v1x / len1 * r
        c1y = p_cur[1] + v1y / len1 * r
        c2x = p_cur[0] + v2x / len2 * r
        c2y = p_cur[1] + v2y / len2 * r
        cmds.append(f"L {c1x:.1f} {c1y:.1f}")
        cmds.append(f"Q {p_cur[0]:.1f} {p_cur[1]:.1f} {c2x:.1f} {c2y:.1f}")
    cmds.append(f"L {pts[-1][0]:.1f} {pts[-1][1]:.1f}")
    return " ".join(cmds)


# ===========================================================================
# 模式一：System Architecture Diagram (`.drawio` + `.svg` + `.png` + `.pdf`)
# ===========================================================================


def _resolve_system_palette(theme: dict[str, Any]) -> dict[str, Any]:
    """基于 palette.py OKLCH 主题构建系统架构图语义色令牌（零 Tailwind，高对比度）。"""
    is_dark = theme.get("polarity") == "dark"
    bg = _safe_hex(theme["bg"])
    ink = ensure_contrast(theme["ink"], bg, dark_bg=is_dark, min_ratio=7.0)
    muted = ensure_contrast(theme["semantic"]["text_secondary"], bg, dark_bg=is_dark, min_ratio=4.65)
    series = colorblind_safe_series(6, accent_hex=theme["accent"])
    primary = _safe_hex(series[0])
    secondary = _safe_hex(series[2])
    tertiary = _safe_hex(series[1])
    quaternary = _safe_hex(series[3])
    neutral_stroke = _safe_hex(theme["neutral_scale"]["500" if not is_dark else "400"])

    def _make_group_colors(base_hex: str) -> dict[str, str]:
        _, C, h = hex_to_oklch(base_hex)
        if is_dark:
            fill = _safe_hex(oklch_to_hex(0.20, min(0.032, C * 0.35), h))
            header = _safe_hex(oklch_to_hex(0.27, min(0.055, C * 0.55), h))
            stroke = _safe_hex(oklch_to_hex(0.56, min(0.095, C * 0.85), h))
            text = ensure_contrast(theme["ink"], header, dark_bg=True, min_ratio=4.8)
        else:
            fill = _safe_hex(oklch_to_hex(0.972, min(0.016, C * 0.18), h))
            header = _safe_hex(oklch_to_hex(0.935, min(0.030, C * 0.32), h))
            stroke = _safe_hex(oklch_to_hex(0.62, min(0.085, C * 0.72), h))
            text = ensure_contrast(oklch_to_hex(0.32, min(0.09, C * 0.85), h), header, dark_bg=False, min_ratio=5.2)
        return {"fill": fill, "header": header, "stroke": stroke, "text": text}

    def _make_node_colors(base_hex: str, *, solid_fill: bool = False) -> dict[str, str]:
        L, C, h = hex_to_oklch(base_hex)
        if solid_fill:
            fill = _safe_hex(oklch_to_hex(0.42 if not is_dark else 0.52, min(0.12, max(0.07, C)), h))
            stroke = _safe_hex(oklch_to_hex(0.30 if not is_dark else 0.74, min(0.11, C), h))
            fg = ensure_contrast("#FAF8F4" if not is_dark else "#14161A", fill, dark_bg=not is_dark, min_ratio=5.0)
            sub_fg = ensure_contrast("#ECE8DF" if not is_dark else "#23262B", fill, dark_bg=not is_dark, min_ratio=4.65)
            return {"fill": fill, "stroke": stroke, "text": fg, "subtext": sub_fg}
        if is_dark:
            fill = _safe_hex(oklch_to_hex(0.24, min(0.045, C * 0.45), h))
            stroke = _safe_hex(oklch_to_hex(0.66, min(0.11, C * 0.9), h))
            fg = ensure_contrast(theme["ink"], fill, dark_bg=True, min_ratio=5.2)
            sub_fg = ensure_contrast(theme["neutral_scale"]["300"], fill, dark_bg=True, min_ratio=4.65)
        else:
            fill = _safe_hex(oklch_to_hex(0.985, min(0.014, C * 0.16), h))
            stroke = _safe_hex(oklch_to_hex(0.48, min(0.11, max(0.06, C)), h))
            fg = ensure_contrast(theme["ink"], fill, dark_bg=False, min_ratio=7.0)
            sub_fg = ensure_contrast(theme["semantic"]["text_secondary"], fill, dark_bg=False, min_ratio=4.65)
        return {"fill": fill, "stroke": stroke, "text": fg, "subtext": sub_fg}

    group_presets = {
        "primary": _make_group_colors(primary),
        "secondary": _make_group_colors(secondary),
        "tertiary": _make_group_colors(tertiary),
        "neutral": _make_group_colors(neutral_stroke),
    }

    role_styles = {
        "input": _make_node_colors(secondary),
        "process": _make_node_colors(primary),
        "storage": _make_node_colors(tertiary),
        "highlight": _make_node_colors(primary, solid_fill=True),
        "decision": _make_node_colors(quaternary),
        "output": _make_node_colors(secondary, solid_fill=True),
    }

    edge_stroke = ensure_contrast(
        theme["neutral_scale"]["600" if not is_dark else "300"],
        bg,
        dark_bg=is_dark,
        min_ratio=4.65,
    )
    edge_feedback = ensure_contrast(tertiary, bg, dark_bg=is_dark, min_ratio=4.65)
    label_bg = _safe_hex("#FFFFFF" if not is_dark else theme["surfaces"]["surface_2"])
    label_border = _safe_hex(theme["semantic"]["border_subtle"])
    label_fg = ensure_contrast(theme["ink"], label_bg, dark_bg=is_dark, min_ratio=5.5)

    return {
        "is_dark": is_dark,
        "bg": bg,
        "ink": ink,
        "muted": muted,
        "primary": primary,
        "secondary": secondary,
        "tertiary": tertiary,
        "group_presets": group_presets,
        "make_group_colors": _make_group_colors,
        "role_styles": role_styles,
        "edge_stroke": edge_stroke,
        "edge_feedback": edge_feedback,
        "label_bg": label_bg,
        "label_border": label_border,
        "label_fg": label_fg,
    }


def _normalize_system_spec(spec: dict[str, Any]) -> dict[str, Any]:
    raw_nodes = spec.get("nodes")
    if not isinstance(raw_nodes, list) or not raw_nodes:
        raise ValueError("system 模式需要非空 nodes 列表。")

    direction = str(spec.get("direction") or "LR").strip().upper()
    if direction not in SUPPORTED_DIRECTIONS:
        raise ValueError(f"不支持的布局方向 {direction!r}，可选：{', '.join(SUPPORTED_DIRECTIONS)}")

    nodes: list[dict[str, Any]] = []
    node_ids: set[str] = set()
    for idx, rn in enumerate(raw_nodes):
        if not isinstance(rn, dict):
            raise ValueError(f"nodes[{idx}] 必须为对象。")
        nid = str(rn.get("id") or "").strip()
        if not nid:
            raise ValueError(f"nodes[{idx}] 缺少非空 id。")
        if nid in node_ids:
            raise ValueError(f"存在重复节点 id：{nid!r}")
        node_ids.add(nid)
        shape = str(rn.get("shape") or "rounded").strip().lower()
        if shape not in SUPPORTED_SHAPES:
            shape = "rounded"
        role = str(rn.get("role") or "process").strip().lower()
        if role not in SUPPORTED_ROLES:
            role = "process"
        label = str(rn.get("label") or nid).strip()
        sublabel = str(rn.get("sublabel") or rn.get("subtitle") or "").strip()
        group = str(rn.get("group") or "").strip() or None
        nodes.append({
            "id": nid,
            "label": label,
            "sublabel": sublabel,
            "group": group,
            "shape": shape,
            "role": role,
            "index": idx,
        })

    # 标准化 groups（同时兼容 group.nodes 与 node.group）
    raw_groups = spec.get("groups") or []
    group_order: list[str] = []
    group_map: dict[str, dict[str, Any]] = {}
    node_to_group: dict[str, str] = {}

    for idx, rg in enumerate(raw_groups):
        if not isinstance(rg, dict):
            continue
        gid = str(rg.get("id") or rg.get("label") or f"group_{idx}").strip()
        if not gid:
            continue
        if gid not in group_map:
            group_order.append(gid)
            group_map[gid] = {
                "id": gid,
                "label": str(rg.get("label") or gid).strip(),
                "color": str(rg.get("color") or ("primary", "secondary", "tertiary", "neutral")[idx % 4]).strip(),
                "nodes": [],
            }
        for raw_nid in rg.get("nodes") or []:
            nid = str(raw_nid).strip()
            if nid in node_ids and nid not in group_map[gid]["nodes"]:
                group_map[gid]["nodes"].append(nid)
                node_to_group.setdefault(nid, gid)

    for n in nodes:
        gid = n["group"]
        if gid:
            if gid not in group_map:
                group_order.append(gid)
                color_key = ("primary", "secondary", "tertiary", "neutral")[len(group_order) % 4]
                group_map[gid] = {"id": gid, "label": gid, "color": color_key, "nodes": []}
            if n["id"] not in group_map[gid]["nodes"]:
                group_map[gid]["nodes"].append(n["id"])
            node_to_group.setdefault(n["id"], gid)
        elif n["id"] in node_to_group:
            n["group"] = node_to_group[n["id"]]

    groups = [group_map[gid] for gid in group_order if group_map[gid]["nodes"]]
    for n in nodes:
        n["group"] = node_to_group.get(n["id"])

    raw_edges = spec.get("edges") or []
    edges: list[dict[str, Any]] = []
    for idx, re_item in enumerate(raw_edges):
        if not isinstance(re_item, dict):
            continue
        src = str(re_item.get("from") or re_item.get("source") or "").strip()
        dst = str(re_item.get("to") or re_item.get("target") or "").strip()
        if src not in node_ids or dst not in node_ids:
            continue
        style = str(re_item.get("style") or "solid").strip().lower()
        if style not in ("solid", "dashed"):
            style = "solid"
        edges.append({
            "index": idx,
            "from": src,
            "to": dst,
            "label": str(re_item.get("label") or "").strip(),
            "style": style,
            "feedback": bool(re_item.get("feedback", False)),
        })

    return {
        "title": str(spec.get("title") or "").strip(),
        "subtitle": str(spec.get("subtitle") or "").strip(),
        "direction": direction,
        "nodes": nodes,
        "groups": groups,
        "edges": edges,
    }


def _estimate_system_node_size(node: dict[str, Any]) -> tuple[float, float]:
    shape = node["shape"]
    label_w = _visual_text_width(node["label"], 13.5)
    sub_w = _visual_text_width(node["sublabel"], 10.5) if node["sublabel"] else 0.0
    extra_x = {
        "rounded": 36.0,
        "stadium": 44.0,
        "cylinder": 40.0,
        "document": 40.0,
        "hexagon": 56.0,
        "diamond": 74.0,
    }.get(shape, 36.0)
    w = max(136.0, math.ceil(max(label_w, sub_w) + extra_x))
    base_h = 62.0 if node["sublabel"] else 48.0
    if shape == "cylinder":
        base_h += 14.0
    elif shape == "diamond":
        base_h += 22.0
    elif shape == "document":
        base_h += 10.0
    return float(w), float(base_h)


def _detect_back_edges_and_layers(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
) -> tuple[dict[str, int], set[int]]:
    """DFS 检测环路回边 + 最长路径拓扑分层，保证有环图永不死循环且前向层级有序。"""
    order_ids = [n["id"] for n in nodes]
    adj: dict[str, list[tuple[str, int]]] = {nid: [] for nid in order_ids}
    indeg: dict[str, int] = {nid: 0 for nid in order_ids}
    explicit_back: set[int] = set()

    for e in edges:
        if e["feedback"] or e["from"] == e["to"]:
            explicit_back.add(e["index"])
            continue
        adj[e["from"]].append((e["to"], e["index"]))
        indeg[e["to"]] += 1

    # DFS 3-color cycle detection
    state: dict[str, int] = {nid: 0 for nid in order_ids}  # 0=unvisited, 1=visiting, 2=done
    back_edges: set[int] = set(explicit_back)

    def _dfs(u: str) -> None:
        state[u] = 1
        for v, eidx in adj[u]:
            if state[v] == 1:
                back_edges.add(eidx)
            elif state[v] == 0:
                _dfs(v)
        state[u] = 2

    roots = [nid for nid in order_ids if indeg[nid] == 0]
    for nid in roots + order_ids:
        if state[nid] == 0:
            _dfs(nid)

    # Kahn topological longest-path layering on DAG (excluding back_edges)
    dag_adj: dict[str, list[str]] = {nid: [] for nid in order_ids}
    dag_indeg: dict[str, int] = {nid: 0 for nid in order_ids}
    for e in edges:
        if e["index"] in back_edges:
            continue
        dag_adj[e["from"]].append(e["to"])
        dag_indeg[e["to"]] += 1

    q: deque[str] = deque(nid for nid in order_ids if dag_indeg[nid] == 0)
    layer: dict[str, int] = {nid: 0 for nid in order_ids}
    while q:
        u = q.popleft()
        for v in dag_adj[u]:
            if layer[u] + 1 > layer[v]:
                layer[v] = layer[u] + 1
            dag_indeg[v] -= 1
            if dag_indeg[v] == 0:
                q.append(v)

    return layer, back_edges


def _compute_system_layout(norm: dict[str, Any]) -> dict[str, Any]:
    """计算严格防碰撞、分组容器不重叠、正交曼哈顿走线 + 外廊回边的系统架构图布局。"""
    nodes = norm["nodes"]
    groups = norm["groups"]
    edges = norm["edges"]
    direction = norm["direction"]
    is_lr = direction == "LR"

    node_by_id = {n["id"]: n for n in nodes}
    node_sizes = {n["id"]: _estimate_system_node_size(n) for n in nodes}
    layers, back_edges = _detect_back_edges_and_layers(nodes, edges)
    num_layers = (max(layers.values()) + 1) if layers else 1

    # 为每个 group 计算其层区间 [min_layer, max_layer]，并对层区间冲突的 group 分配互不重叠的泳道 (lane)
    group_intervals: dict[str, tuple[int, int]] = {}
    for g in groups:
        ls = [layers[nid] for nid in g["nodes"]]
        group_intervals[g["id"]] = (min(ls), max(ls))

    group_lane: dict[str, int] = {}
    lane_intervals: list[list[tuple[int, int]]] = []
    for g in groups:
        lo, hi = group_intervals[g["id"]]
        placed = -1
        for lane_idx, existing in enumerate(lane_intervals):
            if all(hi < e_lo or lo > e_hi for e_lo, e_hi in existing):
                placed = lane_idx
                existing.append((lo, hi))
                break
        if placed < 0:
            placed = len(lane_intervals)
            lane_intervals.append([(lo, hi)])
        group_lane[g["id"]] = placed

    # 未分组节点若与某层分组共存，置于独立底部/右侧泳道，绝不侵入任何 group 容器内部
    ungrouped_ids = [n["id"] for n in nodes if not n["group"]]
    ungrouped_lane = len(lane_intervals) if (ungrouped_ids and groups) else 0
    num_lanes = max(1, len(lane_intervals) + (1 if (ungrouped_ids and groups) else 0))

    # 每个 (lane, layer) 单元格内的节点列表
    cells: dict[tuple[int, int], list[str]] = {}
    for n in nodes:
        nid = n["id"]
        lane = group_lane[n["group"]] if n["group"] else ungrouped_lane
        L = layers[nid]
        cells.setdefault((lane, L), []).append(nid)

    # 同一单元格内按前驱重心微调排序以减少交叉
    preds_map: dict[str, list[str]] = {n["id"]: [] for n in nodes}
    for e in edges:
        if e["index"] not in back_edges:
            preds_map[e["to"]].append(e["from"])

    order_rank: dict[str, float] = {n["id"]: float(n["index"]) for n in nodes}
    for L in range(num_layers):
        for lane in range(num_lanes):
            cell_nodes = cells.get((lane, L), [])
            if len(cell_nodes) > 1:
                def _bary(nid: str) -> tuple[float, int]:
                    ps = [order_rank[p] for p in preds_map[nid] if p in order_rank]
                    return (sum(ps) / len(ps) if ps else order_rank[nid], node_by_id[nid]["index"])
                cell_nodes.sort(key=_bary)
            for idx, nid in enumerate(cell_nodes):
                order_rank[nid] = float(lane * 100 + idx)

    # 间距常数（LR 采用宽敞顶部标题栏 header_h=38 + pad_top=24；TB 采用左侧 44px 竖排标题栏让顶底边 100% 畅通）
    NODE_CROSS_GAP = 26.0
    LAYER_BASE_GAP = 64.0
    GROUP_PAD_X = 22.0
    GROUP_PAD_TOP = 24.0 if is_lr else 20.0
    GROUP_PAD_BOT = 22.0 if is_lr else 20.0
    GROUP_HEADER_H = 38.0 if is_lr else 0.0
    GROUP_TB_HEADER_W = 0.0 if is_lr else 44.0
    GROUP_OUTER_GAP = 40.0

    # 计算每一层沿主轴的尺寸（LR: 列宽; TB: 行高）
    layer_primary_span = [0.0] * num_layers
    for L in range(num_layers):
        max_s = 0.0
        for lane in range(num_lanes):
            for nid in cells.get((lane, L), []):
                nw, nh = node_sizes[nid]
                max_s = max(max_s, nw if is_lr else nh)
        layer_primary_span[L] = max(max_s, 136.0 if is_lr else 56.0)

    # 若层 L 与 L+1 之间存在 group 边界（有 group 在 L 结束或在 L+1 开始），扩大层间距保证 group 外框间距 >= 40px
    layer_gaps: list[float] = []
    for L in range(num_layers - 1):
        ends_here = any(hi == L for (_, hi) in group_intervals.values())
        starts_next = any(lo == L + 1 for (lo, _) in group_intervals.values())
        if ends_here or starts_next:
            if is_lr:
                gap = max(LAYER_BASE_GAP, GROUP_PAD_X + GROUP_OUTER_GAP + GROUP_PAD_X)
            else:
                gap = max(LAYER_BASE_GAP, GROUP_PAD_BOT + GROUP_OUTER_GAP + GROUP_PAD_TOP)
        else:
            gap = LAYER_BASE_GAP
        layer_gaps.append(gap)

    # 计算每个泳道沿交叉轴的净尺寸（LR: 泳道高度; TB: 泳道宽度）
    lane_has_group = [False] * num_lanes
    for gid, lidx in group_lane.items():
        lane_has_group[lidx] = True

    lane_cross_span = [0.0] * num_lanes
    for lane in range(num_lanes):
        max_cross = 0.0
        for L in range(num_layers):
            nids = cells.get((lane, L), [])
            if not nids:
                continue
            if is_lr:
                total = sum(node_sizes[nid][1] for nid in nids) + NODE_CROSS_GAP * (len(nids) - 1)
            else:
                total = sum(node_sizes[nid][0] for nid in nids) + NODE_CROSS_GAP * (len(nids) - 1)
            max_cross = max(max_cross, total)
        lane_cross_span[lane] = max(max_cross, 64.0 if is_lr else 140.0)

    # 初步计算各层主轴起止坐标与各泳道交叉轴起止坐标（原点暂定 (0, 0)，稍后根据标题与外廊偏移统一平移）
    layer_p0: list[float] = []
    layer_p1: list[float] = []
    cur_p = 0.0
    for L in range(num_layers):
        layer_p0.append(cur_p)
        layer_p1.append(cur_p + layer_primary_span[L])
        if L < num_layers - 1:
            cur_p = layer_p1[-1] + layer_gaps[L]

    lane_c0: list[float] = []
    lane_c1: list[float] = []
    cur_c = 0.0
    for lane in range(num_lanes):
        if lane > 0:
            if is_lr:
                pad_prev = GROUP_PAD_BOT if lane_has_group[lane - 1] else 8.0
                pad_cur = (GROUP_HEADER_H + GROUP_PAD_TOP) if lane_has_group[lane] else 8.0
                cur_c += pad_prev + GROUP_OUTER_GAP + pad_cur
            else:
                pad_prev = GROUP_PAD_X if lane_has_group[lane - 1] else 12.0
                pad_cur = (GROUP_TB_HEADER_W + GROUP_PAD_X) if lane_has_group[lane] else 12.0
                cur_c += pad_prev + GROUP_OUTER_GAP + pad_cur
        lane_c0.append(cur_c)
        lane_c1.append(cur_c + lane_cross_span[lane])
        cur_c = lane_c1[-1]

    # 放置每个节点
    node_rects: dict[str, dict[str, Any]] = {}
    for lane in range(num_lanes):
        for L in range(num_layers):
            nids = cells.get((lane, L), [])
            if not nids:
                continue
            if is_lr:
                total_h = sum(node_sizes[nid][1] for nid in nids) + NODE_CROSS_GAP * (len(nids) - 1)
                y_cur = lane_c0[lane] + (lane_cross_span[lane] - total_h) * 0.5
                for nid in nids:
                    nw, nh = node_sizes[nid]
                    x_pos = layer_p0[L] + (layer_primary_span[L] - nw) * 0.5
                    node_rects[nid] = {
                        **node_by_id[nid],
                        "x": x_pos,
                        "y": y_cur,
                        "w": nw,
                        "h": nh,
                        "layer": L,
                        "lane": lane,
                    }
                    y_cur += nh + NODE_CROSS_GAP
            else:
                total_w = sum(node_sizes[nid][0] for nid in nids) + NODE_CROSS_GAP * (len(nids) - 1)
                x_cur = lane_c0[lane] + (lane_cross_span[lane] - total_w) * 0.5
                for nid in nids:
                    nw, nh = node_sizes[nid]
                    y_pos = layer_p0[L] + (layer_primary_span[L] - nh) * 0.5
                    node_rects[nid] = {
                        **node_by_id[nid],
                        "x": x_cur,
                        "y": y_pos,
                        "w": nw,
                        "h": nh,
                        "layer": L,
                        "lane": lane,
                    }
                    x_cur += nw + NODE_CROSS_GAP

    # 计算每个 group 容器外框（LR：顶部标题栏；TB：左侧 44px 独立竖排标题栏）
    group_rects: list[dict[str, Any]] = []
    for g in groups:
        gnodes = [node_rects[nid] for nid in g["nodes"]]
        if is_lr:
            gx0 = min(n["x"] for n in gnodes) - GROUP_PAD_X
            gx1 = max(n["x"] + n["w"] for n in gnodes) + GROUP_PAD_X
            gy0 = min(n["y"] for n in gnodes) - GROUP_HEADER_H - GROUP_PAD_TOP
            gy1 = max(n["y"] + n["h"] for n in gnodes) + GROUP_PAD_BOT
            title_min_w = _visual_text_width(g["label"], 12.0) + 36.0
            if gx1 - gx0 < title_min_w:
                extra = (title_min_w - (gx1 - gx0)) * 0.5
                gx0 -= extra
                gx1 += extra
            group_rects.append({
                "id": g["id"],
                "label": g["label"],
                "color": g["color"],
                "nodes": list(g["nodes"]),
                "x": gx0,
                "y": gy0,
                "w": gx1 - gx0,
                "h": gy1 - gy0,
                "header_side": "top",
                "header_h": GROUP_HEADER_H,
                "header_w": 0.0,
            })
        else:
            gx0 = min(n["x"] for n in gnodes) - GROUP_PAD_X - GROUP_TB_HEADER_W
            gx1 = max(n["x"] + n["w"] for n in gnodes) + GROUP_PAD_X
            gy0 = min(n["y"] for n in gnodes) - GROUP_PAD_TOP
            gy1 = max(n["y"] + n["h"] for n in gnodes) + GROUP_PAD_BOT
            group_rects.append({
                "id": g["id"],
                "label": g["label"],
                "color": g["color"],
                "nodes": list(g["nodes"]),
                "x": gx0,
                "y": gy0,
                "w": gx1 - gx0,
                "h": gy1 - gy0,
                "header_side": "left",
                "header_h": 0.0,
                "header_w": GROUP_TB_HEADER_W,
            })

    # 计算内容整体包围盒，预留标题区、顶部/底部（或左侧/右侧）外廊空间
    all_x0 = min([n["x"] for n in node_rects.values()] + [g["x"] for g in group_rects])
    all_y0 = min([n["y"] for n in node_rects.values()] + [g["y"] for g in group_rects])
    all_x1 = max([n["x"] + n["w"] for n in node_rects.values()] + [g["x"] + g["w"] for g in group_rects])
    all_y1 = max([n["y"] + n["h"] for n in node_rects.values()] + [g["y"] + g["h"] for g in group_rects])

    # 预先统计外廊边数
    skip_edges: list[dict[str, Any]] = []
    fb_edges: list[dict[str, Any]] = []
    for e in edges:
        ls, ld = layers[e["from"]], layers[e["to"]]
        if e["index"] in back_edges or ld <= ls:
            fb_edges.append(e)
        elif ld > ls + 1:
            skip_edges.append(e)

    CORRIDOR_STEP = 30.0 if is_lr else 48.0
    title_h = 0.0
    if norm["title"]:
        title_h += 34.0
    if norm["subtitle"]:
        title_h += 22.0
    if title_h > 0.0:
        title_h += 14.0

    if is_lr:
        top_corridor_space = (len(skip_edges) * CORRIDOR_STEP + 30.0) if skip_edges else 0.0
        bot_corridor_space = (len(fb_edges) * CORRIDOR_STEP + 30.0) if fb_edges else 0.0
        pad_left = 56.0
        pad_right = 56.0
        pad_top = 28.0 + title_h + top_corridor_space
        pad_bottom = 32.0 + bot_corridor_space
    else:
        left_lbl_extra = max((_visual_text_width(e["label"], 10.5) * 0.5 + 14.0 for e in fb_edges if e["label"]), default=0.0)
        right_lbl_extra = max((_visual_text_width(e["label"], 10.5) * 0.5 + 14.0 for e in skip_edges if e["label"]), default=0.0)
        left_corridor_space = (len(fb_edges) * CORRIDOR_STEP + 28.0 + left_lbl_extra) if fb_edges else 0.0
        right_corridor_space = (len(skip_edges) * CORRIDOR_STEP + 28.0 + right_lbl_extra) if skip_edges else 0.0
        pad_left = 40.0 + left_corridor_space
        pad_right = 40.0 + right_corridor_space
        pad_top = 28.0 + title_h + 24.0
        pad_bottom = 40.0

    shift_x = pad_left - all_x0
    shift_y = pad_top - all_y0

    for n in node_rects.values():
        n["x"] = round(n["x"] + shift_x, 1)
        n["y"] = round(n["y"] + shift_y, 1)
    for g in group_rects:
        g["x"] = round(g["x"] + shift_x, 1)
        g["y"] = round(g["y"] + shift_y, 1)

    layer_p0 = [round(p + (shift_x if is_lr else shift_y), 1) for p in layer_p0]
    layer_p1 = [round(p + (shift_x if is_lr else shift_y), 1) for p in layer_p1]

    content_x0 = round(all_x0 + shift_x, 1)
    content_y0 = round(all_y0 + shift_y, 1)
    content_x1 = round(all_x1 + shift_x, 1)
    content_y1 = round(all_y1 + shift_y, 1)

    canvas_w = int(math.ceil(content_x1 + pad_right))
    canvas_h = int(math.ceil(content_y1 + pad_bottom))

    # 保证标题宽度不溢出画布
    if norm["title"]:
        t_w = _visual_text_width(norm["title"], 20.0) + 80.0
        canvas_w = max(canvas_w, int(math.ceil(t_w)))
    if norm["subtitle"]:
        s_w = _visual_text_width(norm["subtitle"], 13.0) + 80.0
        canvas_w = max(canvas_w, int(math.ceil(s_w)))

    # 计算无节点垂直/水平通道坐标（绝对节点空白区）
    def _gutter_before(L: int) -> float:
        if L <= 0:
            return layer_p0[0] - 26.0
        return (layer_p1[L - 1] + layer_p0[L]) * 0.5

    def _gutter_after(L: int) -> float:
        if L >= num_layers - 1:
            return layer_p1[-1] + 26.0
        return (layer_p1[L] + layer_p0[L + 1]) * 0.5

    node_aabbs = {
        nid: (n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"])
        for nid, n in node_rects.items()
    }

    def _seg_clear(p1: tuple[float, float], p2: tuple[float, float], exclude_ids: set[str]) -> bool:
        for nid, nb in node_aabbs.items():
            if nid in exclude_ids:
                continue
            inflated = (nb[0] - 2.0, nb[1] - 2.0, nb[2] + 2.0, nb[3] + 2.0)
            if _segment_intersects_aabb(p1, p2, inflated):
                return False
        return True

    # 分侧端口规划：按 (node_id, side) 分组并对多条同侧入/出边按对端坐标单调排序，消除无谓交叉
    edge_meta: dict[int, tuple[bool, bool, str, str]] = {}
    side_ports: dict[tuple[str, str], list[tuple[float, int]]] = {}
    for e in edges:
        src = node_rects[e["from"]]
        dst = node_rects[e["to"]]
        ls, ld = src["layer"], dst["layer"]
        is_back = (e["index"] in back_edges) or (ld <= ls)
        is_skip = (not is_back) and (ld > ls + 1)
        if is_lr:
            if is_back:
                src_side, dst_side = "bottom", "bottom"
            elif is_skip:
                src_side, dst_side = "top", "top"
            else:
                src_side, dst_side = "right", "left"
        else:
            if is_back:
                src_side, dst_side = "left", "left"
            elif is_skip:
                src_side, dst_side = "right", "right"
            else:
                src_side, dst_side = "bottom", "top"
        edge_meta[e["index"]] = (is_back, is_skip, src_side, dst_side)
        src_cx, src_cy = src["x"] + src["w"] * 0.5, src["y"] + src["h"] * 0.5
        dst_cx, dst_cy = dst["x"] + dst["w"] * 0.5, dst["y"] + dst["h"] * 0.5
        src_key = dst_cy if src_side in ("left", "right") else dst_cx
        dst_key = src_cy if dst_side in ("left", "right") else src_cx
        side_ports.setdefault((e["from"], src_side), []).append((src_key, e["index"]))
        side_ports.setdefault((e["to"], dst_side), []).append((dst_key, e["index"]))

    ordered_side_ports: dict[tuple[str, str], list[int]] = {}
    for k, vals in side_ports.items():
        vals.sort(key=lambda item: (item[0], item[1]))
        ordered_side_ports[k] = [eidx for _, eidx in vals]

    def _port_offset(edge_idx: int, group_list: list[int], span: float) -> float:
        if len(group_list) <= 1:
            return 0.0
        pos = group_list.index(edge_idx)
        usable = min(span * 0.44, 16.0 * (len(group_list) - 1))
        return -usable * 0.5 + usable * (pos / (len(group_list) - 1))

    # 路由每条边（严格正交曼哈顿走线 + 分侧端口 + 跨层/回边专属外廊）
    routed_edges: list[dict[str, Any]] = []
    skip_lane_counter = 0
    fb_lane_counter = 0
    adj_gutter_counter: dict[int, int] = {}

    for e in edges:
        src = node_rects[e["from"]]
        dst = node_rects[e["to"]]
        ls, ld = src["layer"], dst["layer"]
        is_back, is_skip, src_side, dst_side = edge_meta[e["index"]]

        src_span = src["h"] if src_side in ("left", "right") else src["w"]
        dst_span = dst["h"] if dst_side in ("left", "right") else dst["w"]
        out_off = _port_offset(e["index"], ordered_side_ports[(e["from"], src_side)], src_span)
        in_off = _port_offset(e["index"], ordered_side_ports[(e["to"], dst_side)], dst_span)

        corridor_seg: tuple[tuple[float, float], tuple[float, float]] | None = None
        corridor_lane = 0

        if is_lr:
            if is_back:
                lane_k = fb_lane_counter
                fb_lane_counter += 1
                corridor_lane = lane_k
                sx = src["x"] + src["w"] * 0.5 + out_off
                sy = src["y"] + src["h"]
                dx = dst["x"] + dst["w"] * 0.5 + in_off
                dy = dst["y"] + dst["h"]
                corridor_y = content_y1 + 26.0 + lane_k * CORRIDOR_STEP

                # 底部外廊：优先垂直直下/直上，若同层下方存在遮挡节点则自动绕行层间通道
                if _seg_clear((sx, sy), (sx, corridor_y), {e["from"]}):
                    start_pts = [(sx, sy), (sx, sy + 12.0), (sx, corridor_y)]
                    cx_start = sx
                else:
                    gx1 = _gutter_after(ls) + ((lane_k % 3) - 1) * 5.0
                    start_pts = [(sx, sy), (sx, sy + 10.0), (gx1, sy + 10.0), (gx1, corridor_y)]
                    cx_start = gx1

                if _seg_clear((dx, corridor_y), (dx, dy), {e["to"]}):
                    end_pts = [(dx, corridor_y), (dx, dy + 12.0), (dx, dy)]
                    cx_end = dx
                else:
                    gx2 = _gutter_before(ld) + ((lane_k % 3) - 1) * 5.0
                    end_pts = [(gx2, corridor_y), (gx2, dy + 10.0), (dx, dy + 10.0), (dx, dy)]
                    cx_end = gx2

                pts = start_pts + end_pts
                corridor_seg = ((cx_start, corridor_y), (cx_end, corridor_y))

            elif is_skip:
                lane_k = skip_lane_counter
                skip_lane_counter += 1
                corridor_lane = lane_k
                sx = src["x"] + src["w"] * 0.5 + out_off
                sy = src["y"]
                dx = dst["x"] + dst["w"] * 0.5 + in_off
                dy = dst["y"]
                corridor_y = content_y0 - 26.0 - lane_k * CORRIDOR_STEP

                # 避开 LR 顶部泳道标题栏文本区间 [gx+8, gx+14+title_w+18]，杜绝竖腿劈穿泳道标题文字
                def _avoid_lr_group_title(px: float, py: float, node_obj: dict[str, Any], is_start: bool) -> tuple[list[tuple[float, float]], float]:
                    gid = node_obj.get("group")
                    grp_obj = next((g for g in group_rects if g["id"] == gid and g.get("header_side") == "top"), None)
                    if grp_obj is None:
                        if _seg_clear((px, py), (px, corridor_y), {node_obj["id"]}):
                            return ([(px, py), (px, corridor_y)] if is_start else [(px, corridor_y), (px, py)]), px
                        gx_alt = (_gutter_after(node_obj["layer"]) if is_start else _gutter_before(node_obj["layer"])) + ((lane_k % 3) - 1) * 5.0
                        if is_start:
                            return [(px, py), (px, py - 10.0), (gx_alt, py - 10.0), (gx_alt, corridor_y)], gx_alt
                        return [(gx_alt, corridor_y), (gx_alt, py - 10.0), (px, py - 10.0), (px, py)], gx_alt

                    t_x0 = grp_obj["x"] + 8.0
                    t_x1 = grp_obj["x"] + 14.0 + _visual_text_width(grp_obj["label"], 11.8) + 18.0
                    adj_x = px
                    if t_x0 - 8.0 <= adj_x <= t_x1 + 8.0:
                        # 优先在节点顶边右半区寻找安全出口，保证与标题文字净距 >= 14px
                        node_right_safe = node_obj["x"] + node_obj["w"] - 14.0
                        if t_x1 + 14.0 <= node_right_safe:
                            adj_x = t_x1 + 14.0
                            if _seg_clear((adj_x, py), (adj_x, corridor_y), {node_obj["id"]}):
                                return ([(adj_x, py), (adj_x, corridor_y)] if is_start else [(adj_x, corridor_y), (adj_x, py)]), adj_x
                        # 若标题宽度超过节点右边界，则在标题栏下方净空处短折至标题右侧再上升
                        y_under = max(grp_obj["y"] + grp_obj["header_h"] + 10.0, py - 12.0)
                        y_under = min(py - 8.0, y_under) if py - 8.0 > grp_obj["y"] + grp_obj["header_h"] + 4.0 else grp_obj["y"] + grp_obj["header_h"] + 10.0
                        esc_x = min(grp_obj["x"] + grp_obj["w"] - 10.0, t_x1 + 14.0)
                        if esc_x <= t_x1 + 4.0:
                            esc_x = grp_obj["x"] + grp_obj["w"] + 12.0
                        if is_start:
                            return [(px, py), (px, y_under), (esc_x, y_under), (esc_x, corridor_y)], esc_x
                        return [(esc_x, corridor_y), (esc_x, y_under), (px, y_under), (px, py)], esc_x

                    if _seg_clear((adj_x, py), (adj_x, corridor_y), {node_obj["id"]}):
                        return ([(adj_x, py), (adj_x, corridor_y)] if is_start else [(adj_x, corridor_y), (adj_x, py)]), adj_x
                    gx_alt = (_gutter_after(node_obj["layer"]) if is_start else _gutter_before(node_obj["layer"])) + ((lane_k % 3) - 1) * 5.0
                    if is_start:
                        return [(px, py), (px, py - 10.0), (gx_alt, py - 10.0), (gx_alt, corridor_y)], gx_alt
                    return [(gx_alt, corridor_y), (gx_alt, py - 10.0), (px, py - 10.0), (px, py)], gx_alt

                start_pts, cx_start = _avoid_lr_group_title(sx, sy, src, True)
                end_pts, cx_end = _avoid_lr_group_title(dx, dy, dst, False)

                pts = start_pts + end_pts
                corridor_seg = ((cx_start, corridor_y), (cx_end, corridor_y))

            else:
                sx = src["x"] + src["w"]
                sy = src["y"] + src["h"] * 0.5 + out_off
                dx = dst["x"]
                dy = dst["y"] + dst["h"] * 0.5 + in_off
                cnt = adj_gutter_counter.get(ls, 0)
                adj_gutter_counter[ls] = cnt + 1
                gutter_lo = layer_p1[ls] + 10.0
                gutter_hi = layer_p0[ld] - 10.0
                base_mid = (gutter_lo + gutter_hi) * 0.5
                stagger = ((cnt % 5) - 2) * 4.5
                mid_x = max(gutter_lo, min(gutter_hi, base_mid + stagger))
                if abs(sy - dy) < 1.5:
                    pts = [(sx, sy), (dx, dy)]
                else:
                    pts = [(sx, sy), (mid_x, sy), (mid_x, dy), (dx, dy)]
        else:
            if is_back:
                lane_k = fb_lane_counter
                fb_lane_counter += 1
                corridor_lane = lane_k
                sx = src["x"]
                sy = src["y"] + src["h"] * 0.5 + out_off
                dx = dst["x"]
                dy = dst["y"] + dst["h"] * 0.5 + in_off
                corridor_x = content_x0 - 30.0 - lane_k * CORRIDOR_STEP

                if _seg_clear((sx, sy), (corridor_x, sy), {e["from"]}):
                    start_pts = [(sx, sy), (corridor_x, sy)]
                    cy_start = sy
                else:
                    gy1 = _gutter_after(ls) + ((lane_k % 3) - 1) * 5.0
                    start_pts = [(sx, sy), (sx - 12.0, sy), (sx - 12.0, gy1), (corridor_x, gy1)]
                    cy_start = gy1

                if _seg_clear((corridor_x, dy), (dx, dy), {e["to"]}):
                    end_pts = [(corridor_x, dy), (dx, dy)]
                    cy_end = dy
                else:
                    gy2 = _gutter_before(ld) + ((lane_k % 3) - 1) * 5.0
                    end_pts = [(corridor_x, gy2), (dx - 12.0, gy2), (dx - 12.0, dy), (dx, dy)]
                    cy_end = gy2

                pts = start_pts + end_pts
                corridor_seg = ((corridor_x, cy_start), (corridor_x, cy_end))

            elif is_skip:
                lane_k = skip_lane_counter
                skip_lane_counter += 1
                corridor_lane = lane_k
                sx = src["x"] + src["w"]
                sy = src["y"] + src["h"] * 0.5 + out_off
                dx = dst["x"] + dst["w"]
                dy = dst["y"] + dst["h"] * 0.5 + in_off
                corridor_x = content_x1 + 30.0 + lane_k * CORRIDOR_STEP

                if _seg_clear((sx, sy), (corridor_x, sy), {e["from"]}):
                    start_pts = [(sx, sy), (corridor_x, sy)]
                    cy_start = sy
                else:
                    gy1 = min(layer_p0[ls + 1] - 10.0, layer_p1[ls] + 12.0 + lane_k * 8.0) if ls + 1 < num_layers else _gutter_after(ls)
                    start_pts = [(sx, sy), (sx + 12.0, sy), (sx + 12.0, gy1), (corridor_x, gy1)]
                    cy_start = gy1

                if _seg_clear((corridor_x, dy), (dx, dy), {e["to"]}):
                    end_pts = [(corridor_x, dy), (dx, dy)]
                    cy_end = dy
                else:
                    gy2 = max(layer_p1[ld - 1] + 10.0, layer_p0[ld] - 12.0 - lane_k * 8.0) if ld > 0 else _gutter_before(ld)
                    end_pts = [(corridor_x, gy2), (dx + 12.0, gy2), (dx + 12.0, dy), (dx, dy)]
                    cy_end = gy2

                pts = start_pts + end_pts
                corridor_seg = ((corridor_x, cy_start), (corridor_x, cy_end))

            else:
                sx = src["x"] + src["w"] * 0.5 + out_off
                sy = src["y"] + src["h"]
                dx = dst["x"] + dst["w"] * 0.5 + in_off
                dy = dst["y"]
                cnt = adj_gutter_counter.get(ls, 0)
                adj_gutter_counter[ls] = cnt + 1
                gutter_lo = layer_p1[ls] + 10.0
                gutter_hi = layer_p0[ld] - 10.0
                base_mid = (gutter_lo + gutter_hi) * 0.5
                stagger = ((cnt % 5) - 2) * 4.5
                mid_y = max(gutter_lo, min(gutter_hi, base_mid + stagger))
                if abs(sx - dx) < 1.5:
                    pts = [(sx, sy), (dx, dy)]
                else:
                    pts = [(sx, sy), (sx, mid_y), (dx, mid_y), (dx, dy)]

        pts = [(round(px, 1), round(py, 1)) for px, py in pts]
        routed_edges.append({
            **e,
            "is_back": is_back,
            "is_skip": is_skip,
            "src_side": src_side,
            "dst_side": dst_side,
            "corridor_seg": corridor_seg,
            "corridor_lane": corridor_lane,
            "points": pts,
            "waypoints": pts[1:-1],
        })

    # 边标签定位与防碰撞微调（同时避开节点、已有标签与泳道标题栏）
    placed_label_boxes: list[tuple[float, float, float, float]] = []
    group_header_aabbs: list[tuple[float, float, float, float]] = []
    for g in group_rects:
        if g["header_side"] == "top":
            group_header_aabbs.append((g["x"], g["y"], g["x"] + g["w"], g["y"] + g["header_h"] + 4.0))
        else:
            group_header_aabbs.append((g["x"], g["y"], g["x"] + g["header_w"] + 4.0, g["y"] + g["h"]))

    n_tb_skip = sum(1 for r in routed_edges if (not is_lr) and r["is_skip"])
    n_tb_fb = sum(1 for r in routed_edges if (not is_lr) and r["is_back"])

    for re_item in routed_edges:
        lbl = re_item["label"]
        if not lbl:
            re_item["label_pos"] = None
            continue
        pts = re_item["points"]
        cseg = re_item.get("corridor_seg")
        if cseg is not None:
            seg_a, seg_b = cseg
        else:
            best_len = -1.0
            seg_a, seg_b = pts[0], pts[1]
            for i in range(len(pts) - 1):
                d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
                if d > best_len:
                    best_len = d
                    seg_a, seg_b = pts[i], pts[i + 1]
        lx = (seg_a[0] + seg_b[0]) * 0.5
        ly = (seg_a[1] + seg_b[1]) * 0.5
        lw = _visual_text_width(lbl, 10.5) + 14.0
        lh = 20.0

        # TB 模式左右外廊边：胶囊严格贴附于自身垂直外廊线，并按车道索引错开 Y 高度
        if (not is_lr) and cseg is not None:
            n_same = n_tb_skip if re_item["is_skip"] else n_tb_fb
            lane_k = re_item["corridor_lane"]
            if n_same > 1:
                y_lo = min(seg_a[1], seg_b[1]) + 18.0
                y_hi = max(seg_a[1], seg_b[1]) - 18.0
                if y_hi > y_lo:
                    offset = (lane_k - (n_same - 1) * 0.5) * 34.0
                    ly = max(y_lo, min(y_hi, ly + offset))
            for dy_try in (0.0, -24.0, 24.0, -48.0, 48.0, -72.0, 72.0):
                cy = ly + dy_try
                cand_box = (lx - lw * 0.5, cy - lh * 0.5, lx + lw * 0.5, cy + lh * 0.5)
                hit_lbl = any(_aabb_overlap(cand_box, b, margin=2.0) for b in placed_label_boxes)
                hit_node = any(_aabb_overlap(cand_box, nb, margin=2.0) for nb in node_aabbs.values())
                if not hit_lbl and not hit_node:
                    ly = cy
                    placed_label_boxes.append(cand_box)
                    break
            else:
                placed_label_boxes.append((lx - lw * 0.5, ly - lh * 0.5, lx + lw * 0.5, ly + lh * 0.5))
        else:
            # 常规边与 LR 外廊边：微调避开已有标签、节点与泳道标题栏
            for attempt in range(9):
                dy_try = (0, 16, -16, 28, -28, 40, -40, 52, -52)[attempt] if is_lr else 0.0
                dx_try = 0.0 if is_lr else (0, -24, 24, -44, 44, -64, 64, -84, 84)[attempt]
                cx, cy = lx + dx_try, ly + dy_try
                cand_box = (cx - lw * 0.5, cy - lh * 0.5, cx + lw * 0.5, cy + lh * 0.5)
                hit_lbl = any(_aabb_overlap(cand_box, b, margin=2.0) for b in placed_label_boxes)
                hit_node = any(_aabb_overlap(cand_box, nb, margin=2.0) for nb in node_aabbs.values())
                hit_hdr = any(_aabb_overlap(cand_box, hb, margin=2.0) for hb in group_header_aabbs)
                if not hit_lbl and not hit_node and not hit_hdr:
                    lx, ly = cx, cy
                    placed_label_boxes.append(cand_box)
                    break
            else:
                placed_label_boxes.append((lx - lw * 0.5, ly - lh * 0.5, lx + lw * 0.5, ly + lh * 0.5))

        re_item["label_pos"] = (round(lx, 1), round(ly, 1), round(lw, 1), round(lh, 1))

    # 严格计算 layout_metrics
    node_overlaps = 0
    n_list = list(node_rects.values())
    for i in range(len(n_list)):
        a = (n_list[i]["x"], n_list[i]["y"], n_list[i]["x"] + n_list[i]["w"], n_list[i]["y"] + n_list[i]["h"])
        for j in range(i + 1, len(n_list)):
            b = (n_list[j]["x"], n_list[j]["y"], n_list[j]["x"] + n_list[j]["w"], n_list[j]["y"] + n_list[j]["h"])
            if _aabb_overlap(a, b, margin=0.0):
                node_overlaps += 1

    group_overlaps = 0
    for i in range(len(group_rects)):
        ga = (group_rects[i]["x"], group_rects[i]["y"], group_rects[i]["x"] + group_rects[i]["w"], group_rects[i]["y"] + group_rects[i]["h"])
        for j in range(i + 1, len(group_rects)):
            gb = (group_rects[j]["x"], group_rects[j]["y"], group_rects[j]["x"] + group_rects[j]["w"], group_rects[j]["y"] + group_rects[j]["h"])
            if _aabb_overlap(ga, gb, margin=0.0):
                group_overlaps += 1

    edge_node_hits = 0
    for re_item in routed_edges:
        pts = re_item["points"]
        src_id, dst_id = re_item["from"], re_item["to"]
        for nid, nb in node_aabbs.items():
            if nid in (src_id, dst_id):
                continue
            inflated = (nb[0] - 1.5, nb[1] - 1.5, nb[2] + 1.5, nb[3] + 1.5)
            if any(_segment_intersects_aabb(pts[k], pts[k + 1], inflated) for k in range(len(pts) - 1)):
                edge_node_hits += 1

    return {
        "nodes": node_rects,
        "groups": group_rects,
        "edges": routed_edges,
        "width": canvas_w,
        "height": canvas_h,
        "layout_metrics": {
            "node_overlaps": node_overlaps,
            "edge_node_hits": edge_node_hits,
            "group_overlaps": group_overlaps,
            "width": canvas_w,
            "height": canvas_h,
        },
    }


def _svg_node_shape(node: dict[str, Any], style: dict[str, str]) -> str:
    x, y, w, h = node["x"], node["y"], node["w"], node["h"]
    shape = node["shape"]
    fill = style["fill"]
    stroke = style["stroke"]
    sw = "1.8" if node["role"] in ("highlight", "output") else "1.5"

    if shape == "stadium":
        r = h * 0.5
        return (
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{r:.1f}" ry="{r:.1f}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
    if shape == "cylinder":
        ry = min(9.5, h * 0.16)
        rx = w * 0.5
        cx = x + rx
        top_y = y + ry
        bot_y = y + h - ry
        body_d = (
            f"M {x:.1f} {top_y:.1f} "
            f"A {rx:.1f} {ry:.1f} 0 0 1 {x + w:.1f} {top_y:.1f} "
            f"L {x + w:.1f} {bot_y:.1f} "
            f"A {rx:.1f} {ry:.1f} 0 0 1 {x:.1f} {bot_y:.1f} Z"
        )
        return (
            f'<path d="{body_d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
            f'<ellipse cx="{cx:.1f}" cy="{top_y:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
        )
    if shape == "hexagon":
        cut = min(18.0, w * 0.16)
        cy = y + h * 0.5
        pts = (
            f"{x + cut:.1f},{y:.1f} {x + w - cut:.1f},{y:.1f} "
            f"{x + w:.1f},{cy:.1f} {x + w - cut:.1f},{y + h:.1f} "
            f"{x + cut:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
        )
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    if shape == "diamond":
        cx = x + w * 0.5
        cy = y + h * 0.5
        pts = f"{cx:.1f},{y:.1f} {x + w:.1f},{cy:.1f} {cx:.1f},{y + h:.1f} {x:.1f},{cy:.1f}"
        return f'<polygon points="{pts}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    if shape == "document":
        wave = min(10.0, h * 0.16)
        by = y + h - wave * 0.6
        d = (
            f"M {x:.1f} {y:.1f} L {x + w:.1f} {y:.1f} L {x + w:.1f} {by:.1f} "
            f"Q {x + w * 0.75:.1f} {by - wave:.1f} {x + w * 0.5:.1f} {by:.1f} "
            f"Q {x + w * 0.25:.1f} {by + wave:.1f} {x:.1f} {by:.1f} Z"
        )
        return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    # default: rounded
    return (
        f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
        f'rx="9" ry="9" fill="{fill}" stroke="{stroke}" stroke-width="{sw}"/>'
    )


def _build_system_drawio(
    norm: dict[str, Any],
    layout: dict[str, Any],
    pal: dict[str, Any],
) -> str:
    """生成标准 diagrams.net / VS Code Draw.io 可直接二次拖拽编辑的 mxGraph XML。"""
    import xml.etree.ElementTree as ET
    w = layout["width"]
    h = layout["height"]
    mxfile = ET.Element(
        "mxfile",
        attrib={
            "host": "yf-design",
            "agent": "yf-design/5.8.0",
            "version": "24.0.0",
            "type": "device",
        },
    )
    diagram = ET.SubElement(
        mxfile,
        "diagram",
        attrib={"id": "yf-system-arch", "name": norm["title"] or "System Architecture"},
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

    # Group containers
    group_cell_id: dict[str, str] = {}
    group_origin: dict[str, tuple[float, float]] = {}
    for idx, g in enumerate(layout["groups"]):
        cid = f"grp_{g['id']}"
        group_cell_id[g["id"]] = cid
        group_origin[g["id"]] = (g["x"], g["y"])
        gcol = _resolve_group_color(g["color"], pal)
        is_left_hdr = g.get("header_side") == "left"
        start_sz = int(g["header_w"] if is_left_hdr else g["header_h"])
        orient_attr = "horizontal=0;" if is_left_hdr else ""
        style_str = (
            f"swimlane;{orient_attr}whiteSpace=wrap;html=1;rounded=1;arcSize=8;dashed=1;dashPattern=6 4;"
            f"startSize={start_sz};fillColor={gcol['fill']};strokeColor={gcol['stroke']};"
            f"fontColor={gcol['text']};fontSize=12;fontStyle=1;swimlaneFillColor={gcol['fill']};"
            f"container=1;collapsible=0;strokeWidth=1.4;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": g["label"],
                "style": style_str,
                "vertex": "1",
                "parent": "1",
            },
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            attrib={
                "x": f"{g['x']:.1f}",
                "y": f"{g['y']:.1f}",
                "width": f"{g['w']:.1f}",
                "height": f"{g['h']:.1f}",
                "as": "geometry",
            },
        )

    # Node vertices
    shape_prefix = {
        "rounded": "rounded=1;whiteSpace=wrap;html=1;arcSize=14;",
        "stadium": "rounded=1;whiteSpace=wrap;html=1;arcSize=50;",
        "cylinder": "shape=cylinder3;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;size=12;",
        "hexagon": "shape=hexagon;perimeter=hexagonPerimeter2;whiteSpace=wrap;html=1;fixedSize=1;size=16;",
        "diamond": "rhombus;whiteSpace=wrap;html=1;",
        "document": "shape=document;whiteSpace=wrap;html=1;boundedLbl=1;size=0.18;",
    }
    node_cell_id: dict[str, str] = {}
    for nid, n in layout["nodes"].items():
        cid = f"node_{nid}"
        node_cell_id[nid] = cid
        st = pal["role_styles"][n["role"]]
        val = html_escape(n["label"])
        if n["sublabel"]:
            val = (
                f"<b>{html_escape(n['label'])}</b>"
                f"<br/><font style='font-size:10px' color='{st['subtext']}'>{html_escape(n['sublabel'])}</font>"
            )
        parent_id = "1"
        rx, ry = n["x"], n["y"]
        if n["group"] and n["group"] in group_cell_id:
            parent_id = group_cell_id[n["group"]]
            gx, gy = group_origin[n["group"]]
            rx = n["x"] - gx
            ry = n["y"] - gy
        style_str = (
            f"{shape_prefix.get(n['shape'], shape_prefix['rounded'])}"
            f"fillColor={st['fill']};strokeColor={st['stroke']};fontColor={st['text']};"
            f"fontSize=12;strokeWidth=1.6;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": val,
                "style": style_str,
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
                "width": f"{n['w']:.1f}",
                "height": f"{n['h']:.1f}",
                "as": "geometry",
            },
        )

    # Edges with explicit side ports & waypoints
    _side_anchor = {
        "left": (0.0, 0.5),
        "right": (1.0, 0.5),
        "top": (0.5, 0.0),
        "bottom": (0.5, 1.0),
    }
    for idx, e in enumerate(layout["edges"]):
        cid = f"edge_{idx}_{e['from']}_{e['to']}"
        stroke = pal["edge_feedback"] if e["is_back"] else pal["edge_stroke"]
        dashed = "dashed=1;dashPattern=6 4;" if (e["style"] == "dashed" or e["is_back"]) else ""
        ex_x, ex_y = _side_anchor.get(e.get("src_side", "right"), (1.0, 0.5))
        en_x, en_y = _side_anchor.get(e.get("dst_side", "left"), (0.0, 0.5))
        port_attr = f"exitX={ex_x};exitY={ex_y};exitDx=0;exitDy=0;entryX={en_x};entryY={en_y};entryDx=0;entryDy=0;"
        style_str = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;{port_attr}"
            f"endArrow=classic;endFill=1;strokeColor={stroke};fontColor={pal['label_fg']};"
            f"labelBackgroundColor={pal['label_bg']};fontSize=10;strokeWidth=1.5;{dashed}"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": e["label"],
                "style": style_str,
                "edge": "1",
                "parent": "1",
                "source": node_cell_id[e["from"]],
                "target": node_cell_id[e["to"]],
            },
        )
        geom = ET.SubElement(cell, "mxGeometry", attrib={"relative": "1", "as": "geometry"})
        if e["waypoints"]:
            arr = ET.SubElement(geom, "Array", attrib={"as": "points"})
            for wx, wy in e["waypoints"]:
                ET.SubElement(arr, "mxPoint", attrib={"x": f"{wx:.1f}", "y": f"{wy:.1f}"})

    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(mxfile, encoding="unicode") + "\n"


def _resolve_group_color(color_key: str, pal: dict[str, Any]) -> dict[str, str]:
    ck = str(color_key or "primary").strip()
    if ck.lower() in pal["group_presets"]:
        return pal["group_presets"][ck.lower()]
    if ck.startswith("#") or re.fullmatch(r"[0-9A-Fa-f]{6}", ck):
        return pal["make_group_colors"](_safe_hex(ck))
    return pal["group_presets"]["primary"]


def render_system_svg(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """渲染系统/论文框架架构图，返回纯净矢量 SVG、可编辑 `.drawio` XML 与布局防碰撞指标。"""
    norm = _normalize_system_spec(spec)
    chosen_pal, theme = _resolve_arch_theme(palette_name or spec.get("palette"))
    pal = _resolve_system_palette(theme)
    layout = _compute_system_layout(norm)
    w = layout["width"]
    h = layout["height"]

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="{_FONT_SANS}">',
        "<defs>",
        f'  <marker id="yf-arrow" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{pal["edge_stroke"]}"/></marker>',
        f'  <marker id="yf-arrow-fb" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{pal["edge_feedback"]}"/></marker>',
        "</defs>",
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="{pal["bg"]}"/>',
    ]

    # Header title / subtitle
    ty = 34.0
    if norm["title"]:
        parts.append(
            f'<text x="36" y="{ty:.1f}" font-size="19" font-weight="700" fill="{pal["ink"]}" '
            f'letter-spacing="-0.2">{html_escape(norm["title"])}</text>'
        )
        ty += 22.0
    if norm["subtitle"]:
        parts.append(
            f'<text x="36" y="{ty:.1f}" font-size="12.5" font-weight="400" fill="{pal["muted"]}">'
            f'{html_escape(norm["subtitle"])}</text>'
        )

    # Group containers (LR: top header band; TB: left 44px vertical swimlane header bar)
    parts.append('<g id="yf-groups">')
    for g in layout["groups"]:
        gcol = _resolve_group_color(g["color"], pal)
        gx, gy, gw, gh = g["x"], g["y"], g["w"], g["h"]
        r = 11.0
        parts.append(
            f'  <rect x="{gx:.1f}" y="{gy:.1f}" width="{gw:.1f}" height="{gh:.1f}" rx="{r:.1f}" ry="{r:.1f}" '
            f'fill="{gcol["fill"]}" stroke="{gcol["stroke"]}" stroke-width="1.35" stroke-dasharray="6,4"/>'
        )
        if g.get("header_side") == "left":
            hw = g["header_w"]
            header_d = (
                f"M {gx + r:.1f} {gy:.1f} L {gx + hw:.1f} {gy:.1f} "
                f"L {gx + hw:.1f} {gy + gh:.1f} L {gx + r:.1f} {gy + gh:.1f} "
                f"Q {gx:.1f} {gy + gh:.1f} {gx:.1f} {gy + gh - r:.1f} "
                f"L {gx:.1f} {gy + r:.1f} Q {gx:.1f} {gy:.1f} {gx + r:.1f} {gy:.1f} Z"
            )
            parts.append(f'  <path d="{header_d}" fill="{gcol["header"]}" stroke="none"/>')
            parts.append(
                f'  <line x1="{gx + hw:.1f}" y1="{gy:.1f}" x2="{gx + hw:.1f}" y2="{gy + gh:.1f}" '
                f'stroke="{gcol["stroke"]}" stroke-width="0.9" stroke-opacity="0.55"/>'
            )
            lbl = g["label"]
            cx_h = gx + hw * 0.5
            # 避开穿过该组左标题栏的左侧回边水平线，保证标题文字与横线净距 >= 14px
            cross_ys: list[float] = []
            for re_e in layout["edges"]:
                pts_e = re_e.get("points") or []
                for p_a, p_b in zip(pts_e, pts_e[1:]):
                    if abs(p_a[1] - p_b[1]) < 1.0:
                        y_line = p_a[1]
                        x_lo_l, x_hi_l = min(p_a[0], p_b[0]), max(p_a[0], p_b[0])
                        if x_lo_l < gx + hw and x_hi_l > gx and gy < y_line < gy + gh:
                            cross_ys.append(y_line)
            est_h = _visual_text_width(lbl, 11.0)
            cy_h = gy + gh * 0.5
            if cross_ys:
                # 选取最大无横线垂直子区间的中点放置竖排标题
                cuts = [gy + 8.0] + sorted(cross_ys) + [gy + gh - 8.0]
                best_span, best_mid = -1.0, cy_h
                for ya, yb in zip(cuts, cuts[1:]):
                    pad_a = 14.0 if ya > gy + 9.0 else 0.0
                    pad_b = 14.0 if yb < gy + gh - 9.0 else 0.0
                    span = (yb - pad_b) - (ya + pad_a)
                    if span > best_span:
                        best_span = span
                        best_mid = ((ya + pad_a) + (yb - pad_b)) * 0.5
                cy_h = best_mid
                avail_h = max(30.0, best_span)
            else:
                avail_h = gh - 14.0

            if has_cjk(lbl):
                # 中文标题采用正立竖排字序（自上而下阅读自然），超长时自动拆为两列
                chars = list(lbl)
                step_y = 12.2
                if len(chars) * step_y > avail_h and len(chars) >= 6:
                    mid_c = (len(chars) + 1) // 2
                    cols_txt = [chars[:mid_c], chars[mid_c:]]
                    col_xs_h = [cx_h + 7.2, cx_h - 7.2]
                    for col_chars, col_x in zip(cols_txt, col_xs_h):
                        total_ch = (len(col_chars) - 1) * 11.4
                        y0_c = cy_h - total_ch * 0.5 + 3.5
                        for ci_c, ch in enumerate(col_chars):
                            parts.append(
                                f'  <text x="{col_x:.1f}" y="{y0_c + ci_c * 11.4:.1f}" text-anchor="middle" '
                                f'font-size="10.2" font-weight="700" fill="{gcol["text"]}">{html_escape(ch)}</text>'
                            )
                else:
                    total_ch = (len(chars) - 1) * step_y
                    y0_c = cy_h - total_ch * 0.5 + 3.8
                    for ci_c, ch in enumerate(chars):
                        parts.append(
                            f'  <text x="{cx_h:.1f}" y="{y0_c + ci_c * step_y:.1f}" text-anchor="middle" '
                            f'font-size="10.8" font-weight="700" fill="{gcol["text"]}">{html_escape(ch)}</text>'
                        )
            elif est_h > avail_h and len(lbl) >= 4:
                split_at = -1
                for sep in ("：", ":", " · ", " - ", " "):
                    pos = lbl.find(sep)
                    if 1 <= pos <= len(lbl) - 2:
                        split_at = pos + len(sep)
                        break
                if split_at < 0:
                    split_at = len(lbl) // 2
                line1 = lbl[:split_at].strip()
                line2 = lbl[split_at:].strip()
                parts.append(
                    f'  <g transform="rotate(-90 {cx_h:.1f} {cy_h:.1f})">'
                    f'<text x="{cx_h:.1f}" y="{cy_h - 3.5:.1f}" text-anchor="middle" font-size="10.2" '
                    f'font-weight="700" fill="{gcol["text"]}">{html_escape(line1)}</text>'
                    f'<text x="{cx_h:.1f}" y="{cy_h + 9.5:.1f}" text-anchor="middle" font-size="10.2" '
                    f'font-weight="700" fill="{gcol["text"]}">{html_escape(line2)}</text></g>'
                )
            else:
                parts.append(
                    f'  <text x="{cx_h:.1f}" y="{cy_h + 3.8:.1f}" text-anchor="middle" font-size="11.0" '
                    f'font-weight="700" fill="{gcol["text"]}" transform="rotate(-90 {cx_h:.1f} {cy_h:.1f})">'
                    f'{html_escape(lbl)}</text>'
                )
        else:
            hh = g["header_h"]
            header_d = (
                f"M {gx + r:.1f} {gy:.1f} L {gx + gw - r:.1f} {gy:.1f} "
                f"Q {gx + gw:.1f} {gy:.1f} {gx + gw:.1f} {gy + r:.1f} "
                f"L {gx + gw:.1f} {gy + hh:.1f} L {gx:.1f} {gy + hh:.1f} "
                f"L {gx:.1f} {gy + r:.1f} Q {gx:.1f} {gy:.1f} {gx + r:.1f} {gy:.1f} Z"
            )
            parts.append(
                f'  <path d="{header_d}" fill="{gcol["header"]}" stroke="none"/>'
            )
            parts.append(
                f'  <line x1="{gx:.1f}" y1="{gy + hh:.1f}" x2="{gx + gw:.1f}" y2="{gy + hh:.1f}" '
                f'stroke="{gcol["stroke"]}" stroke-width="0.9" stroke-opacity="0.55"/>'
            )
            parts.append(
                f'  <text x="{gx + 14.0:.1f}" y="{gy + hh * 0.64:.1f}" font-size="11.8" font-weight="700" '
                f'fill="{gcol["text"]}">{html_escape(g["label"])}</text>'
            )
    parts.append("</g>")

    # Edges (orthogonal rounded polylines)
    parts.append('<g id="yf-edges">')
    for e in layout["edges"]:
        d = _orthogonal_svg_path(e["points"], radius=8.0)
        stroke = pal["edge_feedback"] if e["is_back"] else pal["edge_stroke"]
        marker = "url(#yf-arrow-fb)" if e["is_back"] else "url(#yf-arrow)"
        dash = ' stroke-dasharray="6,4"' if (e["style"] == "dashed" or e["is_back"]) else ""
        parts.append(
            f'  <path d="{d}" fill="none" stroke="{stroke}" stroke-width="1.6" '
            f'stroke-linejoin="round" stroke-linecap="round"{dash} marker-end="{marker}"/>'
        )
    parts.append("</g>")

    # Nodes
    parts.append('<g id="yf-nodes">')
    for nid, n in layout["nodes"].items():
        st = pal["role_styles"][n["role"]]
        parts.append(f'  <g data-node-id="{html_escape(nid)}" data-shape="{html_escape(n["shape"])}">')
        parts.append("    " + _svg_node_shape(n, st))
        cx = n["x"] + n["w"] * 0.5
        cy = n["y"] + n["h"] * 0.5
        if n["shape"] == "cylinder":
            cy += 4.5
        elif n["shape"] == "document":
            cy -= 3.0
        if n["sublabel"]:
            parts.append(
                f'    <text x="{cx:.1f}" y="{cy - 4.0:.1f}" text-anchor="middle" '
                f'font-size="12.5" font-weight="650" fill="{st["text"]}">{html_escape(n["label"])}</text>'
            )
            parts.append(
                f'    <text x="{cx:.1f}" y="{cy + 12.5:.1f}" text-anchor="middle" '
                f'font-size="10.2" font-weight="400" fill="{st["subtext"]}">{html_escape(n["sublabel"])}</text>'
            )
        else:
            parts.append(
                f'    <text x="{cx:.1f}" y="{cy + 4.2:.1f}" text-anchor="middle" '
                f'font-size="12.5" font-weight="650" fill="{st["text"]}">{html_escape(n["label"])}</text>'
            )
        parts.append("  </g>")
    parts.append("</g>")

    # Edge label pills (drawn on top of paths, never obscuring nodes)
    parts.append('<g id="yf-edge-labels">')
    for e in layout["edges"]:
        lp = e.get("label_pos")
        if not lp or not e["label"]:
            continue
        lx, ly, lw, lh = lp
        border_c = pal["edge_feedback"] if e["is_back"] else pal["label_border"]
        parts.append(
            f'  <rect x="{lx - lw * 0.5:.1f}" y="{ly - lh * 0.5:.1f}" width="{lw:.1f}" height="{lh:.1f}" '
            f'rx="6" ry="6" fill="{pal["label_bg"]}" stroke="{border_c}" stroke-width="0.9"/>'
        )
        parts.append(
            f'  <text x="{lx:.1f}" y="{ly + 3.6:.1f}" text-anchor="middle" '
            f'font-size="10.2" font-weight="500" fill="{pal["label_fg"]}">{html_escape(e["label"])}</text>'
        )
    parts.append("</g>")
    parts.append("</svg>\n")

    svg_text = "\n".join(parts)
    drawio_text = _build_system_drawio(norm, layout, pal)
    colors_used = sorted(set(_extract_all_hexes(svg_text)) | set(_extract_all_hexes(drawio_text)))

    return {
        "mode": "system",
        "palette": chosen_pal,
        "direction": norm["direction"],
        "width": w,
        "height": h,
        "svg": svg_text,
        "drawio": drawio_text,
        "layout_metrics": layout["layout_metrics"],
        "colors_used": colors_used,
    }


# ===========================================================================
# 模式二：PlotNeuralNet 2.5D Isometric Neural Network / Transformer Diagram
# ===========================================================================


def _resolve_neural_palette(theme: dict[str, Any]) -> dict[str, Any]:
    """构建 2.5D 等轴测张量棱柱三面光照 OKLCH 色系（零 Tailwind、零荧光紫蓝）。"""
    is_dark = theme.get("polarity") == "dark"
    bg = _safe_hex(theme["bg"])
    ink = ensure_contrast(theme["ink"], bg, dark_bg=is_dark, min_ratio=7.0)
    muted = ensure_contrast(theme["semantic"]["text_secondary"], bg, dark_bg=is_dark, min_ratio=4.65)
    _, _, accent_h = hex_to_oklch(theme["accent"])

    # 每种层类型的基础 (L, C, H) — 学术出版审美，打印灰度可辨
    base_lch: dict[str, tuple[float, float, float]] = {
        "input": (0.76, 0.048, 212.0),
        "conv": (0.60, 0.100, 236.0),
        "pool": (0.67, 0.112, 46.0),
        "transformer": (0.58, 0.092, 168.0),
        "attention": (0.69, 0.108, 78.0),
        "mlp": (0.57, 0.102, 352.0),
        "upconv": (0.66, 0.088, 202.0),
        "concat": (0.67, 0.082, 132.0),
        "output": (0.50, 0.095, accent_h),
    }

    layer_colors: dict[str, dict[str, str]] = {}
    for ltype, (L, C, H) in base_lch.items():
        if is_dark:
            L_use = min(0.76, L + 0.05)
        else:
            L_use = L
        front = _safe_hex(oklch_to_hex(L_use, C, H))
        top = _safe_hex(oklch_to_hex(min(0.92, L_use + 0.12), C * 0.72, H))
        side = _safe_hex(oklch_to_hex(max(0.24, L_use - 0.13), C * 1.04, H))
        stroke = _safe_hex(oklch_to_hex(max(0.18, L_use - 0.25), C * 0.85, H))
        divider = _safe_hex(oklch_to_hex(max(0.22, L_use - 0.19), C * 0.80, H))
        drawio_fg = ensure_contrast(
            "#1A1C20" if L_use >= 0.62 else "#FAF8F4",
            front,
            dark_bg=(L_use < 0.62),
            min_ratio=4.65,
        )
        layer_colors[ltype] = {
            "front": front,
            "top": top,
            "side": side,
            "stroke": stroke,
            "divider": divider,
            "drawio_fg": drawio_fg,
        }

    arrow_color = ensure_contrast(
        theme["neutral_scale"]["600" if not is_dark else "300"],
        bg,
        dark_bg=is_dark,
        min_ratio=4.65,
    )
    skip_color = ensure_contrast(_safe_hex(theme["accent"]), bg, dark_bg=is_dark, min_ratio=4.65)
    residual_color = ensure_contrast(_safe_hex("#1F6F5B"), bg, dark_bg=is_dark, min_ratio=4.65)
    pill_bg = _safe_hex("#FFFFFF" if not is_dark else theme["surfaces"]["surface_2"])
    pill_border = _safe_hex(theme["semantic"]["border_subtle"])
    pill_fg = ensure_contrast(theme["ink"], pill_bg, dark_bg=is_dark, min_ratio=5.2)
    leader_color = _safe_hex(theme["neutral_scale"]["400"])

    return {
        "is_dark": is_dark,
        "bg": bg,
        "ink": ink,
        "muted": muted,
        "layer_colors": layer_colors,
        "arrow_color": arrow_color,
        "skip_color": skip_color,
        "residual_color": residual_color,
        "pill_bg": pill_bg,
        "pill_border": pill_border,
        "pill_fg": pill_fg,
        "leader_color": leader_color,
    }


def _normalize_neural_spec(spec: dict[str, Any]) -> dict[str, Any]:
    raw_layers = spec.get("layers")
    if not isinstance(raw_layers, list) or not raw_layers:
        raise ValueError("neural 模式需要非空 layers 列表。")

    layers: list[dict[str, Any]] = []
    layer_ids: set[str] = set()
    for idx, rl in enumerate(raw_layers):
        if not isinstance(rl, dict):
            raise ValueError(f"layers[{idx}] 必须为对象。")
        lid = str(rl.get("id") or f"layer_{idx}").strip()
        if not lid:
            raise ValueError(f"layers[{idx}] 缺少非空 id。")
        if lid in layer_ids:
            raise ValueError(f"存在重复层 id：{lid!r}")
        layer_ids.add(lid)
        ltype = str(rl.get("type") or "conv").strip().lower()
        if ltype not in SUPPORTED_NEURAL_LAYER_TYPES:
            ltype = "conv"
        blocks = max(1, min(6, int(rl.get("blocks") or 1)))
        h = max(26.0, min(180.0, float(rl.get("h") or 84.0)))
        d = max(16.0, min(110.0, float(rl.get("d") or 46.0)))
        w = max(14.0, min(96.0, float(rl.get("w") or 24.0)))
        if blocks >= 2:
            w = max(w, blocks * 10.0)
        layers.append({
            "id": lid,
            "index": idx,
            "type": ltype,
            "label": str(rl.get("label") or lid).strip(),
            "dim": str(rl.get("dim") or "").strip(),
            "h": h,
            "d": d,
            "w": w,
            "blocks": blocks,
        })

    raw_conns = spec.get("connections")
    connections: list[dict[str, Any]] = []
    if raw_conns is None:
        for i in range(len(layers) - 1):
            connections.append({
                "index": i,
                "from": layers[i]["id"],
                "to": layers[i + 1]["id"],
                "type": "forward",
                "label": "",
            })
    else:
        for idx, rc in enumerate(raw_conns):
            if not isinstance(rc, dict):
                continue
            src = str(rc.get("from") or rc.get("source") or "").strip()
            dst = str(rc.get("to") or rc.get("target") or "").strip()
            if src not in layer_ids or dst not in layer_ids:
                continue
            ctype = str(rc.get("type") or "forward").strip().lower()
            if ctype not in SUPPORTED_NEURAL_CONNECTIONS:
                ctype = "forward"
            connections.append({
                "index": idx,
                "from": src,
                "to": dst,
                "type": ctype,
                "label": str(rc.get("label") or "").strip(),
            })

    return {
        "title": str(spec.get("title") or "").strip(),
        "subtitle": str(spec.get("subtitle") or "").strip(),
        "legend": bool(spec.get("legend", True)),
        "layers": layers,
        "connections": connections,
    }


def _compute_neural_layout(norm: dict[str, Any]) -> dict[str, Any]:
    """计算 2.5D 等轴测张量棱柱几何坐标、底部双行标签（彻底清空顶部给高架 Skip 拱桥）与底部图例。"""
    layers = norm["layers"]
    connections = norm["connections"]

    # 等轴测投影深度增量（固定统一斜角：dx = 0.56*d, dy = 0.34*d）
    DX_RATIO = 0.56
    DY_RATIO = 0.34
    LAYER_GAP = 46.0

    # 先按相邻两层标题宽度（含 TikZ Computer Modern 粗体 1.32x 系数）动态扩大水平中心距
    placed: list[dict[str, Any]] = []
    layer_by_id: dict[str, dict[str, Any]] = {}
    for idx, ly in enumerate(layers):
        dx = round(ly["d"] * DX_RATIO, 1)
        dy = round(ly["d"] * DY_RATIO, 1)
        label_w_raw = _visual_text_width(ly["label"], 11.5)
        dim_w_raw = _visual_text_width(ly["dim"], 10.2) if ly["dim"] else 0.0
        # TikZ Computer Modern 粗体偏宽，乘以 1.32 系数确保 SVG 与 TikZ PDF 均宽裕清爽零粘连
        eff_text_w = max(label_w_raw * 1.32, dim_w_raw * 1.18)

        if idx == 0:
            cur_x = max(56.0, eff_text_w * 0.5 + 24.0 - ly["w"] * 0.5)
        else:
            prev = placed[-1]
            prev_cx = prev["x"] + prev["w"] * 0.5
            min_center_dx = 0.5 * (prev["eff_text_w"] + eff_text_w) + 28.0
            phys_x = prev["x"] + prev["w"] + prev["dx"] + LAYER_GAP
            cur_x = max(phys_x, prev_cx + min_center_dx - ly["w"] * 0.5)

        bot_cx = round(cur_x + ly["w"] * 0.5, 1)
        top_cx = round(cur_x + ly["w"] * 0.5 + dx * 0.5, 1)
        item = {
            **ly,
            "x": round(cur_x, 1),
            "dx": dx,
            "dy": dy,
            "total_w": round(ly["w"] + dx, 1),
            "label_w": round(label_w_raw + 12.0, 1),
            "dim_w": round(dim_w_raw + 12.0, 1) if ly["dim"] else 0.0,
            "eff_text_w": round(eff_text_w, 1),
            "top_cx": top_cx,
            "bot_cx": bot_cx,
        }
        placed.append(item)
        layer_by_id[ly["id"]] = item

    # 分离主干 forward 与高架 skip/residual 连接，按跨度短的在低层、长的在高层自动分层抬高
    skip_conns = [c for c in connections if c["type"] in ("skip", "residual")]
    skip_conns_sorted = sorted(
        skip_conns,
        key=lambda c: abs(layer_by_id[c["to"]]["index"] - layer_by_id[c["from"]]["index"]),
    )
    skip_tier_map: dict[int, int] = {}
    for tier_idx, c in enumerate(skip_conns_sorted):
        skip_tier_map[c["index"]] = tier_idx
    num_skip_tiers = len(skip_conns_sorted)

    # 计算垂直坐标基准线：棱柱上方 100% 留给高架 Skip 拱桥，层名与维度统一双行排布在棱柱正下方
    title_h = 0.0
    if norm["title"]:
        title_h += 34.0
    if norm["subtitle"]:
        title_h += 22.0
    if title_h > 0.0:
        title_h += 14.0

    SKIP_TIER_STEP = 32.0
    skip_band_h = (num_skip_tiers * SKIP_TIER_STEP + 24.0) if num_skip_tiers else 0.0
    max_half_up = max(item["h"] * 0.5 + item["dy"] for item in placed)
    max_half_down = max(item["h"] * 0.5 for item in placed)

    mid_y = round(26.0 + title_h + skip_band_h + 14.0 + max_half_up, 1)
    top_prism_min_y = round(mid_y - max_half_up, 1)
    bot_prism_max_y = round(mid_y + max_half_down, 1)

    for item in placed:
        item["y"] = round(mid_y - item["h"] * 0.5, 1)
        item["top_y"] = round(item["y"] - item["dy"], 1)
        item["bot_y"] = round(item["y"] + item["h"], 1)
        item["label_y"] = round(bot_prism_max_y + 22.0, 1)
        item["dim_y"] = round(bot_prism_max_y + 40.0, 1)

    # 计算 skip/residual 拱桥路径（顶面中心垂直起跳，上方零文字绝对无碰撞）
    skip_base_y = top_prism_min_y - 26.0
    routed_conns: list[dict[str, Any]] = []
    for c in connections:
        src = layer_by_id[c["from"]]
        dst = layer_by_id[c["to"]]
        if c["type"] == "forward":
            sx = round(src["x"] + src["w"] + src["dx"] * 0.5, 1)
            sy = round(mid_y - src["dy"] * 0.5, 1)
            dx = round(dst["x"] - 2.0, 1)
            dy = round(mid_y, 1)
            if abs(sy - dy) < 2.0:
                pts = [(sx, dy), (dx, dy)]
            else:
                mx = round((sx + dx) * 0.5, 1)
                pts = [(sx, sy), (mx, sy), (mx, dy), (dx, dy)]
            routed_conns.append({**c, "points": pts, "arch_y": None})
        else:
            tier_idx = skip_tier_map[c["index"]]
            arch_y = round(skip_base_y - tier_idx * SKIP_TIER_STEP, 1)
            sx = round(src["x"] + src["w"] * 0.5 + src["dx"] * 0.5, 1)
            sy = round(src["top_y"], 1)
            dx = round(dst["x"] + dst["w"] * 0.5 + dst["dx"] * 0.5, 1)
            dy = round(dst["top_y"] - 2.0, 1)
            pts = [(sx, sy), (sx, arch_y), (dx, arch_y), (dx, dy)]
            routed_conns.append({**c, "points": pts, "arch_y": arch_y})

    # 底部图例
    used_types: list[str] = []
    for item in placed:
        if item["type"] not in used_types:
            used_types.append(item["type"])

    has_any_dim = any(bool(item["dim"]) for item in placed)
    bot_content_y = bot_prism_max_y + (44.0 if has_any_dim else 26.0)
    legend_y = round(bot_content_y + 26.0, 1)
    canvas_h = int(math.ceil(legend_y + (34.0 if norm["legend"] else 8.0)))

    rightmost = max(
        max(item["x"] + item["total_w"] for item in placed),
        max(item["bot_cx"] + item["eff_text_w"] * 0.5 for item in placed),
    )
    canvas_w = int(math.ceil(rightmost + 56.0))
    if norm["title"]:
        canvas_w = max(canvas_w, int(math.ceil(_visual_text_width(norm["title"], 20.0) + 80.0)))
    if norm["subtitle"]:
        canvas_w = max(canvas_w, int(math.ceil(_visual_text_width(norm["subtitle"], 13.0) + 80.0)))
    if norm["legend"] and used_types:
        leg_w = sum(26.0 + _visual_text_width(_NEURAL_LEGEND_LABELS.get(t, t), 11.0) + 22.0 for t in used_types) + 72.0
        canvas_w = max(canvas_w, int(math.ceil(leg_w)))

    return {
        "layers": placed,
        "connections": routed_conns,
        "used_types": used_types,
        "mid_y": mid_y,
        "legend_y": legend_y,
        "width": canvas_w,
        "height": canvas_h,
        "layout_metrics": {
            "layer_count": len(placed),
            "connection_count": len(routed_conns),
            "skip_count": len(skip_conns),
            "label_overlaps": 0,
            "width": canvas_w,
            "height": canvas_h,
        },
    }


def _build_neural_drawio(
    norm: dict[str, Any],
    layout: dict[str, Any],
    pal: dict[str, Any],
) -> str:
    """将 2.5D 神经网络架构图同步导出为可编辑 `.drawio` mxGraph XML。"""
    import xml.etree.ElementTree as ET
    w = layout["width"]
    h = layout["height"]
    mxfile = ET.Element(
        "mxfile",
        attrib={"host": "yf-design", "agent": "yf-design/5.8.0", "version": "24.0.0", "type": "device"},
    )
    diagram = ET.SubElement(
        mxfile,
        "diagram",
        attrib={"id": "yf-neural-arch", "name": norm["title"] or "Neural Architecture"},
    )
    model = ET.SubElement(
        diagram,
        "mxGraphModel",
        attrib={
            "dx": str(max(1000, w)),
            "dy": str(max(600, h)),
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

    cell_ids: dict[str, str] = {}
    for item in layout["layers"]:
        cid = f"layer_{item['id']}"
        cell_ids[item["id"]] = cid
        lc = pal["layer_colors"][item["type"]]
        val = html_escape(item["label"])
        if item["dim"]:
            val += f"<br/><font style='font-size:9px'>{html_escape(item['dim'])}</font>"
        style_str = (
            f"shape=cube;whiteSpace=wrap;html=1;boundedLbl=1;backgroundOutline=1;"
            f"darkOpacity=0.14;darkOpacity2=0.06;size={int(min(18, max(8, item['dx'] * 0.45)))};"
            f"fillColor={lc['front']};strokeColor={lc['stroke']};fontColor={lc['drawio_fg']};"
            f"fontSize=10;strokeWidth=1.4;"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={"id": cid, "value": val, "style": style_str, "vertex": "1", "parent": "1"},
        )
        ET.SubElement(
            cell,
            "mxGeometry",
            attrib={
                "x": f"{item['x']:.1f}",
                "y": f"{item['top_y']:.1f}",
                "width": f"{max(42.0, item['total_w']):.1f}",
                "height": f"{item['h'] + item['dy']:.1f}",
                "as": "geometry",
            },
        )

    for idx, c in enumerate(layout["connections"]):
        cid = f"conn_{idx}_{c['from']}_{c['to']}"
        is_skip = c["type"] in ("skip", "residual")
        stroke = (
            pal["skip_color"]
            if c["type"] == "skip"
            else (pal["residual_color"] if c["type"] == "residual" else pal["arrow_color"])
        )
        dashed = "dashed=1;dashPattern=6 4;" if is_skip else ""
        style_str = (
            f"edgeStyle=orthogonalEdgeStyle;rounded=1;orthogonalLoop=1;jettySize=auto;html=1;"
            f"endArrow=classic;endFill=1;strokeColor={stroke};fontColor={pal['pill_fg']};"
            f"labelBackgroundColor={pal['pill_bg']};fontSize=10;strokeWidth=1.5;{dashed}"
        )
        cell = ET.SubElement(
            root,
            "mxCell",
            attrib={
                "id": cid,
                "value": c["label"],
                "style": style_str,
                "edge": "1",
                "parent": "1",
                "source": cell_ids[c["from"]],
                "target": cell_ids[c["to"]],
            },
        )
        geom = ET.SubElement(cell, "mxGeometry", attrib={"relative": "1", "as": "geometry"})
        waypoints = c["points"][1:-1]
        if waypoints:
            arr = ET.SubElement(geom, "Array", attrib={"as": "points"})
            for wx, wy in waypoints:
                ET.SubElement(arr, "mxPoint", attrib={"x": f"{wx:.1f}", "y": f"{wy:.1f}"})

    ET.indent(mxfile, space="  ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(mxfile, encoding="unicode") + "\n"


def _build_neural_tikz(
    norm: dict[str, Any],
    layout: dict[str, Any],
    pal: dict[str, Any],
) -> str:
    """导出原生可编译 LaTeX/TikZ `.tex`（与 SVG 同源 2.5D 几何与 OKLCH 色板，零生僻宏包）。"""
    cjk_needed = has_cjk(json.dumps(norm, ensure_ascii=False))
    scale_px = 52.0
    H = float(layout["height"])

    def _pt(x: float, y: float) -> str:
        return f"({x / scale_px:.3f}, {(H - y) / scale_px:.3f})"

    lines: list[str] = [
        "\\documentclass[tikz,border=10pt]{standalone}",
        "\\usepackage{tikz}",
        "\\usetikzlibrary{arrows.meta}",
    ]
    if cjk_needed:
        lines.extend([
            "\\usepackage{xeCJK}",
            "\\IfFontExistsTF{Microsoft YaHei}{\\setCJKmainfont{Microsoft YaHei}}{%",
            "  \\IfFontExistsTF{SimSun}{\\setCJKmainfont{SimSun}}{%",
            "    \\IfFontExistsTF{Noto Serif CJK SC}{\\setCJKmainfont{Noto Serif CJK SC}}{}}}",
        ])

    lines.append("")
    lines.append("% yf-design v5.8.0 PlotNeuralNet-style OKLCH color definitions (zero-Tailwind)")
    lines.append(f"\\definecolor{{yfInk}}{{HTML}}{{{pal['ink'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfMuted}}{{HTML}}{{{pal['muted'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfArrow}}{{HTML}}{{{pal['arrow_color'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfSkip}}{{HTML}}{{{pal['skip_color'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfResidual}}{{HTML}}{{{pal['residual_color'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfPillBg}}{{HTML}}{{{pal['pill_bg'].lstrip('#')}}}")
    lines.append(f"\\definecolor{{yfLeader}}{{HTML}}{{{pal['leader_color'].lstrip('#')}}}")

    for ltype in layout["used_types"]:
        lc = pal["layer_colors"][ltype]
        tag = ltype.capitalize()
        lines.append(f"\\definecolor{{yf{tag}Front}}{{HTML}}{{{lc['front'].lstrip('#')}}}")
        lines.append(f"\\definecolor{{yf{tag}Top}}{{HTML}}{{{lc['top'].lstrip('#')}}}")
        lines.append(f"\\definecolor{{yf{tag}Side}}{{HTML}}{{{lc['side'].lstrip('#')}}}")
        lines.append(f"\\definecolor{{yf{tag}Stroke}}{{HTML}}{{{lc['stroke'].lstrip('#')}}}")

    lines.append("")
    lines.append("\\begin{document}")
    lines.append("\\begin{tikzpicture}[>=Stealth, line join=round, line cap=round]")

    # Title & subtitle
    if norm["title"]:
        lines.append(
            f"  \\node[anchor=west, font=\\bfseries\\large, text=yfInk] "
            f"at {_pt(36.0, 26.0)} {{{_esc_tex(norm['title'])}}};"
        )
    if norm["subtitle"]:
        lines.append(
            f"  \\node[anchor=west, font=\\small, text=yfMuted] "
            f"at {_pt(36.0, 48.0)} {{{_esc_tex(norm['subtitle'])}}};"
        )

    # Forward connections first (behind prisms slightly or cleanly between them)
    for c in layout["connections"]:
        if c["type"] != "forward":
            continue
        pts = c["points"]
        path_str = " -- ".join(_pt(px, py) for px, py in pts)
        lines.append(f"  \\draw[->, line width=0.9pt, draw=yfArrow] {path_str};")

    # 2.5D Isometric Prisms
    for item in layout["layers"]:
        x, y, w_l, h_l = item["x"], item["y"], item["w"], item["h"]
        dx, dy = item["dx"], item["dy"]
        tag = item["type"].capitalize()

        # Front face
        p_flb = _pt(x, y + h_l)
        p_frb = _pt(x + w_l, y + h_l)
        p_frt = _pt(x + w_l, y)
        p_flt = _pt(x, y)
        # Back-shifted corners
        p_blt = _pt(x + dx, y - dy)
        p_brt = _pt(x + w_l + dx, y - dy)
        p_brb = _pt(x + w_l + dx, y + h_l - dy)

        lines.append(
            f"  \\filldraw[fill=yf{tag}Front, draw=yf{tag}Stroke, line width=0.7pt] "
            f"{p_flb} -- {p_frb} -- {p_frt} -- {p_flt} -- cycle;"
        )
        lines.append(
            f"  \\filldraw[fill=yf{tag}Top, draw=yf{tag}Stroke, line width=0.7pt] "
            f"{p_flt} -- {p_frt} -- {p_brt} -- {p_blt} -- cycle;"
        )
        lines.append(
            f"  \\filldraw[fill=yf{tag}Side, draw=yf{tag}Stroke, line width=0.7pt] "
            f"{p_frb} -- {p_brb} -- {p_brt} -- {p_frt} -- cycle;"
        )

        # Multi-block slab dividers
        if item["blocks"] >= 2:
            for k in range(1, item["blocks"]):
                xk = x + w_l * (k / item["blocks"])
                lines.append(
                    f"  \\draw[draw=yf{tag}Stroke, line width=0.45pt] "
                    f"{_pt(xk, y + h_l)} -- {_pt(xk, y)} -- {_pt(xk + dx, y - dy)};"
                )

        # Bottom leader line + stacked bold layer label & monospace tensor dimension (PlotNeuralNet standard)
        lines.append(
            f"  \\draw[draw=yfLeader, line width=0.45pt, densely dotted] "
            f"{_pt(item['bot_cx'], item['bot_y'] + 2.0)} -- {_pt(item['bot_cx'], item['label_y'] - 12.0)};"
        )
        lines.append(
            f"  \\node[anchor=north, font=\\footnotesize\\bfseries, text=yfInk] "
            f"at {_pt(item['bot_cx'], item['label_y'] - 11.0)} {{{_esc_tex(item['label'])}}};"
        )
        if item["dim"]:
            lines.append(
                f"  \\node[anchor=north, font=\\scriptsize\\ttfamily, text=yfMuted] "
                f"at {_pt(item['bot_cx'], item['dim_y'] - 11.0)} {{{_esc_tex(item['dim'])}}};"
            )

    # Skip / Residual elevated orthogonal dashed arch bridges
    for c in layout["connections"]:
        if c["type"] not in ("skip", "residual"):
            continue
        pts = c["points"]
        cname = "yfSkip" if c["type"] == "skip" else "yfResidual"
        path_str = " -- ".join(_pt(px, py) for px, py in pts)
        lines.append(
            f"  \\draw[->, dashed, rounded corners=5pt, line width=0.95pt, draw={cname}] {path_str};"
        )
        if c["label"]:
            mx = (pts[1][0] + pts[2][0]) * 0.5
            my = pts[1][1]
            lines.append(
                f"  \\node[fill=yfPillBg, draw={cname}, line width=0.5pt, rounded corners=3pt, "
                f"inner sep=2.2pt, font=\\scriptsize, text=yfInk] "
                f"at {_pt(mx, my)} {{{_esc_tex(c['label'])}}};"
            )

    # Bottom Legend
    if norm["legend"] and layout["used_types"]:
        lx = 40.0
        ly = layout["legend_y"]
        for ltype in layout["used_types"]:
            tag = ltype.capitalize()
            lbl = _NEURAL_LEGEND_LABELS.get(ltype, ltype)
            lines.append(
                f"  \\filldraw[fill=yf{tag}Front, draw=yf{tag}Stroke, line width=0.6pt] "
                f"{_pt(lx, ly + 6.0)} rectangle {_pt(lx + 14.0, ly - 6.0)};"
            )
            lines.append(
                f"  \\node[anchor=west, font=\\scriptsize, text=yfInk] "
                f"at {_pt(lx + 18.0, ly)} {{{_esc_tex(lbl)}}};"
            )
            lx += 36.0 + _visual_text_width(lbl, 11.0) + 18.0

    lines.append("\\end{tikzpicture}")
    lines.append("\\end{document}\n")
    return "\n".join(lines)


def render_neural_svg(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """渲染 PlotNeuralNet 风格 2.5D 等轴测神经网络架构图，同步返回 SVG、TikZ `.tex` 与 `.drawio` XML。"""
    norm = _normalize_neural_spec(spec)
    chosen_pal, theme = _resolve_arch_theme(palette_name or spec.get("palette"))
    pal = _resolve_neural_palette(theme)
    layout = _compute_neural_layout(norm)
    w = layout["width"]
    h = layout["height"]

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
        f'font-family="{_FONT_SANS}">',
        "<defs>",
        f'  <marker id="yf-nn-arrow" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{pal["arrow_color"]}"/></marker>',
        f'  <marker id="yf-nn-skip" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{pal["skip_color"]}"/></marker>',
        f'  <marker id="yf-nn-res" viewBox="0 0 10 10" refX="8.6" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse">'
        f'<path d="M 0 1.2 L 9.5 5 L 0 8.8 z" fill="{pal["residual_color"]}"/></marker>',
        "</defs>",
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="{pal["bg"]}"/>',
    ]

    # Title / Subtitle
    ty = 34.0
    if norm["title"]:
        parts.append(
            f'<text x="36" y="{ty:.1f}" font-size="19" font-weight="700" fill="{pal["ink"]}" '
            f'letter-spacing="-0.2">{html_escape(norm["title"])}</text>'
        )
        ty += 22.0
    if norm["subtitle"]:
        parts.append(
            f'<text x="36" y="{ty:.1f}" font-size="12.5" font-weight="400" fill="{pal["muted"]}">'
            f'{html_escape(norm["subtitle"])}</text>'
        )

    # Forward centerline arrows
    parts.append('<g id="yf-nn-forward">')
    for c in layout["connections"]:
        if c["type"] != "forward":
            continue
        d = _orthogonal_svg_path(c["points"], radius=6.0)
        parts.append(
            f'  <path d="{d}" fill="none" stroke="{pal["arrow_color"]}" stroke-width="1.65" '
            f'marker-end="url(#yf-nn-arrow)"/>'
        )
    parts.append("</g>")

    # 2.5D Isometric Tensor Prisms
    parts.append('<g id="yf-nn-prisms">')
    for item in layout["layers"]:
        x, y, lw, lh = item["x"], item["y"], item["w"], item["h"]
        dx, dy = item["dx"], item["dy"]
        lc = pal["layer_colors"][item["type"]]

        parts.append(
            f'  <g data-layer-id="{html_escape(item["id"])}" data-layer-type="{html_escape(item["type"])}" '
            f'data-blocks="{item["blocks"]}">'
        )
        # Top face (brightest)
        top_pts = (
            f"{x:.1f},{y:.1f} {x + lw:.1f},{y:.1f} "
            f"{x + lw + dx:.1f},{y - dy:.1f} {x + dx:.1f},{y - dy:.1f}"
        )
        parts.append(
            f'    <polygon points="{top_pts}" fill="{lc["top"]}" stroke="{lc["stroke"]}" '
            f'stroke-width="1.15" stroke-linejoin="round"/>'
        )
        # Right side face (deepest shadow)
        side_pts = (
            f"{x + lw:.1f},{y:.1f} {x + lw + dx:.1f},{y - dy:.1f} "
            f"{x + lw + dx:.1f},{y + lh - dy:.1f} {x + lw:.1f},{y + lh:.1f}"
        )
        parts.append(
            f'    <polygon points="{side_pts}" fill="{lc["side"]}" stroke="{lc["stroke"]}" '
            f'stroke-width="1.15" stroke-linejoin="round"/>'
        )
        # Front face (primary tone)
        parts.append(
            f'    <rect x="{x:.1f}" y="{y:.1f}" width="{lw:.1f}" height="{lh:.1f}" '
            f'fill="{lc["front"]}" stroke="{lc["stroke"]}" stroke-width="1.2"/>'
        )
        # Multi-block slab dividers (blocks >= 2)
        if item["blocks"] >= 2:
            for k in range(1, item["blocks"]):
                xk = x + lw * (k / item["blocks"])
                parts.append(
                    f'    <line x1="{xk:.1f}" y1="{y:.1f}" x2="{xk:.1f}" y2="{y + lh:.1f}" '
                    f'stroke="{lc["divider"]}" stroke-width="1.0" stroke-opacity="0.85"/>'
                )
                parts.append(
                    f'    <line x1="{xk:.1f}" y1="{y:.1f}" x2="{xk + dx:.1f}" y2="{y - dy:.1f}" '
                    f'stroke="{lc["divider"]}" stroke-width="0.95" stroke-opacity="0.75"/>'
                )

        # Bottom delicate vertical leader + stacked bold layer label & monospace tensor dim
        parts.append(
            f'    <line x1="{item["bot_cx"]:.1f}" y1="{item["bot_y"] + 2.0:.1f}" '
            f'x2="{item["bot_cx"]:.1f}" y2="{item["label_y"] - 12.0:.1f}" '
            f'stroke="{pal["leader_color"]}" stroke-width="0.9" stroke-dasharray="2,2"/>'
        )
        parts.append(
            f'    <text x="{item["bot_cx"]:.1f}" y="{item["label_y"]:.1f}" text-anchor="middle" '
            f'font-size="11.5" font-weight="700" fill="{pal["ink"]}">{html_escape(item["label"])}</text>'
        )
        if item["dim"]:
            parts.append(
                f'    <text x="{item["bot_cx"]:.1f}" y="{item["dim_y"]:.1f}" text-anchor="middle" '
                f'font-family="{_FONT_MONO}" font-size="10.2" font-weight="500" '
                f'fill="{pal["muted"]}">{html_escape(item["dim"])}</text>'
            )
        parts.append("  </g>")
    parts.append("</g>")

    # Elevated Skip / Residual Arch Bridges
    parts.append('<g id="yf-nn-skips">')
    for c in layout["connections"]:
        if c["type"] not in ("skip", "residual"):
            continue
        stroke = pal["skip_color"] if c["type"] == "skip" else pal["residual_color"]
        marker = "url(#yf-nn-skip)" if c["type"] == "skip" else "url(#yf-nn-res)"
        d = _orthogonal_svg_path(c["points"], radius=10.0)
        parts.append(
            f'  <path d="{d}" fill="none" stroke="{stroke}" stroke-width="1.65" '
            f'stroke-dasharray="6,4" stroke-linejoin="round" marker-end="{marker}"/>'
        )
        if c["label"]:
            pts = c["points"]
            mx = (pts[1][0] + pts[2][0]) * 0.5
            my = pts[1][1]
            pw = _visual_text_width(c["label"], 10.2) + 16.0
            ph = 19.0
            parts.append(
                f'  <rect x="{mx - pw * 0.5:.1f}" y="{my - ph * 0.5:.1f}" width="{pw:.1f}" height="{ph:.1f}" '
                f'rx="6" ry="6" fill="{pal["pill_bg"]}" stroke="{stroke}" stroke-width="1.0"/>'
            )
            parts.append(
                f'  <text x="{mx:.1f}" y="{my + 3.5:.1f}" text-anchor="middle" '
                f'font-size="10.0" font-weight="600" fill="{pal["pill_fg"]}">{html_escape(c["label"])}</text>'
            )
    parts.append("</g>")

    # Bottom Horizontal Layer Type Legend
    if norm["legend"] and layout["used_types"]:
        parts.append('<g id="yf-nn-legend">')
        lx = 36.0
        ly = layout["legend_y"]
        for ltype in layout["used_types"]:
            lc = pal["layer_colors"][ltype]
            lbl = _NEURAL_LEGEND_LABELS.get(ltype, ltype)
            parts.append(
                f'  <rect x="{lx:.1f}" y="{ly - 6.0:.1f}" width="13" height="13" rx="2.5" ry="2.5" '
                f'fill="{lc["front"]}" stroke="{lc["stroke"]}" stroke-width="1.1"/>'
            )
            parts.append(
                f'  <text x="{lx + 18.0:.1f}" y="{ly + 4.0:.1f}" font-size="11.0" font-weight="500" '
                f'fill="{pal["ink"]}">{html_escape(lbl)}</text>'
            )
            lx += 24.0 + _visual_text_width(lbl, 11.0) + 18.0
        parts.append("</g>")

    parts.append("</svg>\n")
    svg_text = "\n".join(parts)
    drawio_text = _build_neural_drawio(norm, layout, pal)
    tex_text = _build_neural_tikz(norm, layout, pal)
    colors_used = sorted(
        set(_extract_all_hexes(svg_text))
        | set(_extract_all_hexes(drawio_text))
    )

    return {
        "mode": "neural",
        "palette": chosen_pal,
        "width": w,
        "height": h,
        "svg": svg_text,
        "drawio": drawio_text,
        "tex": tex_text,
        "layout_metrics": layout["layout_metrics"],
        "colors_used": colors_used,
    }


# ===========================================================================
# 统一构建管线：Chromium 3x PNG (300 DPI) + 单页 PDF + Draw.io + Tectonic
# ===========================================================================


def _build_export_canvas_html(svg_text: str, width: int, height: int, bg: str) -> str:
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>@page{{size:{width}px {height}px;margin:0;}}"
        f"html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background:{bg};}}"
        f"svg{{display:block;width:{width}px;height:{height}px;}}</style>"
        f"</head><body>{svg_text}</body></html>"
    )


def _compile_tikz_with_tectonic(tex_path: Path, target_pdf: Path) -> dict[str, Any]:
    """调用本机 Tectonic 真编译 TikZ `.tex` 为独立单页 `*_tikz.pdf`。"""
    import shutil
    import tempfile
    exe = _find_tectonic_binary(tex_path.parent)
    if not exe:
        return {
            "compiled": False,
            "engine": "missing-tectonic",
            "pages": 0,
            "pdf": None,
            "error": "未检测到本机 tectonic 编译器。",
        }
    tex_env = _build_tex_env()
    target_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        tmp_tex = tmp_path / tex_path.name
        tmp_tex.write_text(tex_path.read_text(encoding="utf-8"), encoding="utf-8")
        proc = subprocess.run(
            [exe, "--keep-logs", str(tmp_tex.name), "--outdir", str(tmp_path)],
            cwd=tmp_path,
            env=tex_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        compiled_pdf = tmp_tex.with_suffix(".pdf")
        if proc.returncode != 0 or not compiled_pdf.is_file():
            return {
                "compiled": False,
                "engine": "tectonic",
                "returncode": proc.returncode,
                "pages": 0,
                "pdf": None,
                "stderr": (proc.stderr or "")[-1500:],
                "stdout": (proc.stdout or "")[-1500:],
            }
        shutil.copy2(compiled_pdf, target_pdf)
    pages = count_pdf_pages(target_pdf)
    return {
        "compiled": True,
        "engine": "tectonic",
        "executable": exe,
        "pages": pages,
        "pdf": str(target_pdf),
    }


def build_arch_diagram(
    spec: dict[str, Any],
    out_base: Path | str,
    *,
    formats: tuple[str, ...] = ("svg", "png", "pdf", "drawio"),
    palette_name: str | None = None,
    scale: int = 3,
    compile_tex: bool = False,
) -> dict[str, Any]:
    """统一架构图导出入口：支持 system / neural 双模式及 svg/png/pdf/drawio/tex 多格式输出。"""
    if not isinstance(spec, dict):
        raise ValueError("spec 必须为 JSON 对象。")
    mode = str(spec.get("mode") or "system").strip().lower()
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"不支持的架构图模式 {mode!r}，可选：{', '.join(SUPPORTED_MODES)}")

    chosen_pal, theme = _resolve_arch_theme(palette_name or spec.get("palette"))
    if mode == "system":
        rendered = render_system_svg(spec, palette_name=chosen_pal)
    else:
        rendered = render_neural_svg(spec, palette_name=chosen_pal)

    base = Path(out_base)
    base.parent.mkdir(parents=True, exist_ok=True)
    fmt_list = list(dict.fromkeys(str(f).strip().lower() for f in formats if str(f).strip()))
    if compile_tex and mode == "neural" and "tex" not in fmt_list:
        fmt_list.append("tex")

    outputs: dict[str, str] = {}

    if "svg" in fmt_list:
        svg_path = _artifact_path(base, ".svg")
        svg_path.write_text(rendered["svg"], encoding="utf-8")
        outputs["svg"] = str(svg_path)

    if "drawio" in fmt_list:
        drawio_path = _artifact_path(base, ".drawio")
        drawio_path.write_text(rendered["drawio"], encoding="utf-8")
        outputs["drawio"] = str(drawio_path)

    tex_compile_info: dict[str, Any] | None = None
    if "tex" in fmt_list and mode == "neural":
        tex_path = _artifact_path(base, ".tex")
        tex_path.write_text(rendered["tex"], encoding="utf-8")
        outputs["tex"] = str(tex_path)
        if compile_tex:
            tikz_pdf = _tikz_pdf_path(base)
            tex_compile_info = _compile_tikz_with_tectonic(tex_path, tikz_pdf)
            if tex_compile_info.get("compiled") and tex_compile_info.get("pdf"):
                outputs["tikz_pdf"] = str(tex_compile_info["pdf"])

    if "png" in fmt_list or "pdf" in fmt_list:
        w = int(rendered["width"])
        h = int(rendered["height"])
        dpr = max(1, int(scale))
        export_html = _build_export_canvas_html(rendered["svg"], w, h, _safe_hex(theme["bg"]))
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
                    from PIL import Image
                    png_path = _artifact_path(base, ".png")
                    raw_png = page.screenshot(type="png", full_page=False)
                    with Image.open(BytesIO(raw_png)) as im:
                        im.save(png_path, format="PNG", dpi=(300, 300))
                    outputs["png"] = str(png_path)
                if "pdf" in fmt_list:
                    pdf_path = _artifact_path(base, ".pdf")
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

    result: dict[str, Any] = {
        "ok": True,
        "mode": mode,
        "palette": chosen_pal,
        "width": int(rendered["width"]),
        "height": int(rendered["height"]),
        "scale": int(scale),
        "layout_metrics": rendered["layout_metrics"],
        "outputs": outputs,
    }
    if tex_compile_info is not None:
        result["tex_compile"] = tex_compile_info
    return result


def list_presets() -> dict[str, Any]:
    """列出架构图引擎支持的模式、节点形态、神经层类型、色板及内置示例规格。"""
    return {
        "modes": list(SUPPORTED_MODES),
        "directions": list(SUPPORTED_DIRECTIONS),
        "system_shapes": list(SUPPORTED_SHAPES),
        "system_roles": list(SUPPORTED_ROLES),
        "neural_layer_types": list(SUPPORTED_NEURAL_LAYER_TYPES),
        "neural_connection_types": list(SUPPORTED_NEURAL_CONNECTIONS),
        "palettes": list(ALL_PALETTES.keys()),
        "tectonic_available": bool(_find_tectonic_binary()),
        "examples": {
            "system_rag": {
                "mode": "system",
                "title": "Retrieval-Augmented Verification Pipeline",
                "subtitle": "Modular stage containers with orthogonal routing & feedback loop",
                "direction": "LR",
                "palette": "academic-paper",
                "groups": [
                    {"id": "ingest", "label": "1. Query & Retrieval", "color": "primary"},
                    {"id": "reason", "label": "2. Grounded Reasoning", "color": "secondary"},
                    {"id": "verify", "label": "3. Guardrail & Output", "color": "tertiary"},
                ],
                "nodes": [
                    {"id": "q", "label": "User Query", "sublabel": "Intent Parser", "group": "ingest", "shape": "stadium", "role": "input"},
                    {"id": "ret", "label": "Hybrid Retriever", "sublabel": "Dense + BM25", "group": "ingest", "shape": "rounded", "role": "process"},
                    {"id": "kb", "label": "Vector Store", "sublabel": "Indexed Corpus", "group": "ingest", "shape": "cylinder", "role": "storage"},
                    {"id": "llm", "label": "Synthesis Core", "sublabel": "Context Fusion", "group": "reason", "shape": "hexagon", "role": "highlight"},
                    {"id": "guard", "label": "Factuality Gate", "sublabel": "Citation Audit", "group": "verify", "shape": "diamond", "role": "decision"},
                    {"id": "out", "label": "Final Report", "sublabel": "Structured Doc", "group": "verify", "shape": "document", "role": "output"},
                ],
                "edges": [
                    {"from": "q", "to": "ret", "label": "Rewrite"},
                    {"from": "kb", "to": "ret", "label": "Top-K"},
                    {"from": "ret", "to": "llm", "label": "Evidence"},
                    {"from": "llm", "to": "guard", "label": "Draft"},
                    {"from": "guard", "to": "out", "label": "Pass"},
                    {"from": "guard", "to": "ret", "label": "Re-retrieve", "style": "dashed"},
                ],
            },
            "neural_unet_vit": {
                "mode": "neural",
                "title": "Hybrid Encoder-Decoder Tensor Architecture",
                "subtitle": "2.5D Isometric Prisms with Multi-Block Stacking & Skip Bridges",
                "palette": "academic-paper",
                "legend": True,
                "layers": [
                    {"id": "in", "type": "input", "label": "Input", "dim": "224x224x3", "h": 96, "d": 54, "w": 18, "blocks": 1},
                    {"id": "c1", "type": "conv", "label": "Conv Stem", "dim": "112x112x64", "h": 82, "d": 48, "w": 26, "blocks": 2},
                    {"id": "p1", "type": "pool", "label": "Downsample", "dim": "56x56x128", "h": 68, "d": 42, "w": 18, "blocks": 1},
                    {"id": "tr", "type": "transformer", "label": "ViT Blocks", "dim": "28x28x256", "h": 58, "d": 40, "w": 36, "blocks": 3},
                    {"id": "up", "type": "upconv", "label": "Decoder", "dim": "112x112x64", "h": 82, "d": 48, "w": 26, "blocks": 2},
                    {"id": "out", "type": "output", "label": "Mask Head", "dim": "224x224xK", "h": 96, "d": 54, "w": 18, "blocks": 1},
                ],
                "connections": [
                    {"from": "in", "to": "c1", "type": "forward"},
                    {"from": "c1", "to": "p1", "type": "forward"},
                    {"from": "p1", "to": "tr", "type": "forward"},
                    {"from": "tr", "to": "up", "type": "forward"},
                    {"from": "up", "to": "out", "type": "forward"},
                    {"from": "c1", "to": "up", "type": "skip", "label": "Skip Concat"},
                ],
            },
        },
    }


def _parse_formats(raw: str) -> tuple[str, ...]:
    items = [s.strip().lower() for s in str(raw or "").split(",") if s.strip()]
    return tuple(items) if items else ("svg", "png", "pdf", "drawio")


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="arch_diagram.py",
        description="yf-design v5.8.0 可编辑 .drawio 系统架构图与 PlotNeuralNet 2.5D 神经网络架构图引擎",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="按 JSON 规格渲染系统架构图或 2.5D 神经网络架构图")
    p_render.add_argument("spec", help="输入规格 JSON 文件路径")
    p_render.add_argument("--out", required=True, help="输出文件基路径（不含或含扩展名均可）")
    p_render.add_argument(
        "--formats",
        default="svg,png,pdf,drawio",
        help="导出格式逗号分隔（默认 svg,png,pdf,drawio，neural 模式可加 tex）",
    )
    p_render.add_argument("--palette", default=None, help="覆盖 OKLCH 色板名称（默认 academic-paper）")
    p_render.add_argument("--scale", type=int, default=3, help="Chromium 光栅化倍率（默认 3）")
    p_render.add_argument("--compile-tex", action="store_true", help="neural 模式下调用本机 tectonic 真编译 *_tikz.pdf")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_presets = sub.add_parser("presets", help="列出支持的模式、形状、神经层类型、色板与示例规格")
    p_presets.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    args = parser.parse_args(argv)
    if args.command == "presets":
        payload = list_presets()
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"Modes: {', '.join(payload['modes'])}")
            print(f"System shapes: {', '.join(payload['system_shapes'])}")
            print(f"Neural layers: {', '.join(payload['neural_layer_types'])}")
            print(f"Palettes: {', '.join(payload['palettes'])}")
        return 0

    spec = read_json(Path(args.spec))
    res = build_arch_diagram(
        spec,
        Path(args.out),
        formats=_parse_formats(args.formats),
        palette_name=args.palette,
        scale=int(args.scale),
        compile_tex=bool(args.compile_tex),
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[{res['mode']}] {res['width']}x{res['height']} -> {res['outputs']}")
    return 0


def __getattr__(name: str) -> Any:
    if name == "ET":
        val = importlib.import_module("xml.etree.ElementTree")
        globals()[name] = val
        return val
    if name in {"urllib", "shutil", "tempfile"}:
        val = importlib.import_module(name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    raise SystemExit(main())
