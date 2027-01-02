"""出版级科研配图与矢量架构图引擎（Matplotlib + OKLCH 色盲友好色板 + 折线/置信带/双Y轴/柱状/堆叠柱状/箱线/小提琴/云雨图/散点回归/雷达/热力/显著性标注/矢量流程图）。"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES, colorblind_safe_series, resolve_theme
class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None: import importlib; self._mod = importlib.import_module(self._name)
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
_CHOSEN_CJK_FONTS: list[str] | None = None
_figure_audit = _LazyModule("_figure_audit")
_spec_schema = _LazyModule("_spec_schema")
diagram_layout = _LazyModule("diagram_layout")
figure_advanced = _LazyModule("figure_advanced")
figure_clinical_omics = _LazyModule("figure_clinical_omics")
stats_engine = _LazyModule("stats_engine")


_PANEL_PREFIX_RE = re.compile(r"^\s*(?:\([a-zA-Z]\)\s*|[a-zA-Z]\.\s+|[a-z]\s+(?=[^\s]))")


def _strip_panel_prefix(title: str) -> str:
    """剥离多面板子图标题自带的 (a)/a./a 前缀，避免与自动注入的子图角标发生双重编号。"""
    if not title:
        return ""
    return _PANEL_PREFIX_RE.sub("", str(title), count=1).strip()


def _format_bar_value(val: float) -> str:
    """智能格式化柱状图数值：整数去小数，非整数按量级统一保留 1~2 位小数。"""
    v = float(val)
    if not math.isfinite(v):
        return f"{v:g}"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    if abs(v) >= 1.0:
        return f"{v:.1f}"
    return f"{v:.2f}"


def _configure_matplotlib(theme: dict[str, Any]):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    global _CHOSEN_CJK_FONTS
    available = {f.name for f in font_manager.fontManager.ttflist} if _CHOSEN_CJK_FONTS is None else set()
    cjk_candidates = [
        "Microsoft YaHei", "SimHei", "SimSun", "Noto Sans CJK SC", "Noto Sans SC",
        "Source Han Sans SC", "PingFang SC", "STHeiti", "WenQuanYi Micro Hei",
    ]
    if _CHOSEN_CJK_FONTS is None:
        _CHOSEN_CJK_FONTS = [name for name in cjk_candidates if name in available]
    chosen_cjk = _CHOSEN_CJK_FONTS
    latin = ["DejaVu Sans", "Arial", "Segoe UI"]
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": chosen_cjk + latin,
        "axes.unicode_minus": False,
        "figure.facecolor": theme["bg"],
        "axes.facecolor": theme["bg"],
        "axes.edgecolor": theme["semantic"]["text_secondary"],
        "axes.labelcolor": theme["ink"],
        "text.color": theme["ink"],
        "xtick.color": theme["semantic"]["text_secondary"],
        "ytick.color": theme["semantic"]["text_secondary"],
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.size": 3.8,
        "ytick.major.size": 3.8,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "xtick.labelsize": 9.0,
        "ytick.labelsize": 9.0,
        "axes.titlesize": 11.2,
        "axes.labelsize": 9.8,
        "grid.color": theme["semantic"]["border_subtle"],
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "grid.alpha": 0.22,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.85,
        "legend.frameon": False,
        "legend.fontsize": 8.6,
        "savefig.facecolor": theme["bg"],
        "savefig.edgecolor": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
    })
    return plt


def _draw_significance_brackets(
    ax,
    brackets: list[dict[str, Any]],
    ink: str | dict[str, Any],
    y_tops: dict[int, float] | list[float] | None = None,
    y_span_min: float | None = None,
) -> list[dict[str, Any]]:
    """绘制科研论文统计显著性支架，使用区间碰撞堆叠算法防重叠并自适应紧凑层距。"""
    if not brackets:
        return []
    ink_color = ink["ink"] if isinstance(ink, dict) else str(ink)
    y_lo, y_hi = ax.get_ylim()
    data_span = max(y_hi - y_lo, float(y_span_min) if y_span_min is not None else 0.0, 1e-6)

    # 根据待绘括号数自适应紧凑步长，避免 >=4 对括号把 Y 轴畸形拉升，同时确保星号与上层竖脚留足白缝
    compact = len(brackets) >= 4
    if compact:
        gap = data_span * 0.025
        leg_h = data_span * 0.014
        text_offset = data_span * 0.005
        text_clearance = data_span * 0.046
        top_pad = data_span * 0.044
        bracket_fs = 8.2
    else:
        gap = data_span * 0.036
        leg_h = data_span * 0.024
        text_offset = data_span * 0.010
        text_clearance = data_span * 0.056
        top_pad = data_span * 0.06
        bracket_fs = 9.0

    # 维护已占用区间列表：(lo, hi, occupied_top_y)
    occupied: list[tuple[float, float, float]] = []
    if isinstance(y_tops, dict):
        for k, v in y_tops.items():
            occupied.append((float(k), float(k), float(v)))
    elif isinstance(y_tops, (list, tuple)):
        for i, v in enumerate(y_tops):
            occupied.append((float(i), float(i), float(v)))

    # 区分手动指定 y 与自动防重叠堆叠的括号
    manual_items: list[dict[str, Any]] = []
    auto_items: list[dict[str, Any]] = []
    for br in brackets:
        if br.get("y") is not None:
            manual_items.append(br)
        else:
            auto_items.append(br)

    # 自动括号按跨度从短到长、同跨度按左端点从左到右排序
    auto_items.sort(key=lambda b: (abs(float(b["x2"]) - float(b["x1"])), min(float(b["x1"]), float(b["x2"]))))

    drawn: list[dict[str, Any]] = []
    top_used = y_hi

    for br in manual_items:
        x1 = float(br["x1"])
        x2 = float(br["x2"])
        lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
        y_base = float(br["y"])
        y_top = y_base + leg_h
        y_text = y_top + text_offset
        label = str(br.get("label", "*"))
        ax.plot([x1, x1, x2, x2], [y_base, y_top, y_top, y_base], lw=0.95, color=ink_color, clip_on=False)
        ax.text(
            (x1 + x2) / 2.0,
            y_text,
            label,
            ha="center",
            va="bottom",
            fontsize=bracket_fs,
            fontweight="bold",
            color=ink_color,
        )
        occ_top = y_top + text_clearance
        occupied.append((lo, hi, occ_top))
        top_used = max(top_used, occ_top)
        drawn.append({
            "x1": lo,
            "x2": hi,
            "y_base": y_base,
            "y_top": y_top,
            "y_text": y_text,
            "label": label,
        })

    for br in auto_items:
        x1 = float(br["x1"])
        x2 = float(br["x2"])
        lo, hi = (x1, x2) if x1 <= x2 else (x2, x1)
        overlapping_tops = [
            occ_y for occ_lo, occ_hi, occ_y in occupied
            if min(hi, occ_hi) >= max(lo, occ_lo) - 1e-9
        ]
        max_occ = max(overlapping_tops) if overlapping_tops else y_hi
        y_base = max_occ + gap
        y_top = y_base + leg_h
        y_text = y_top + text_offset
        label = str(br.get("label", "*"))
        ax.plot([x1, x1, x2, x2], [y_base, y_top, y_top, y_base], lw=0.95, color=ink_color)
        ax.text(
            (x1 + x2) / 2.0,
            y_text,
            label,
            ha="center",
            va="bottom",
            fontsize=bracket_fs,
            fontweight="bold",
            color=ink_color,
        )
        occ_top = y_top + text_clearance
        occupied.append((lo, hi, occ_top))
        top_used = max(top_used, occ_top)
        drawn.append({
            "x1": lo,
            "x2": hi,
            "y_base": y_base,
            "y_top": y_top,
            "y_text": y_text,
            "label": label,
        })

    if top_used + top_pad > y_hi:
        ax.set_ylim(y_lo, top_used + top_pad)
    return drawn


def _draw_diagram(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, tuple[float, float, float, float]]:
    """绘制出版级矢量科研架构图 / 流程图（支持归一化 [0,1] 与绝对 (0..10, 0..6) 坐标自动适配）。"""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    nodes = panel.get("nodes", [])
    edges = panel.get("edges", [])
    groups = panel.get("groups") or []
    layout_mode = str(panel.get("layout", "")).strip().lower()
    has_explicit_coords = any(("x" in n or "y" in n) for n in nodes)
    use_layered = layout_mode == "layered" or (
        bool(nodes) and not has_explicit_coords and (bool(edges) or bool(groups))
    )
    if use_layered:
        summary = diagram_layout.draw_layered_diagram(ax, panel, colors, theme)
        panel["_diagram_layout_meta"] = summary
        return {
            nid: (float(p["x"]), float(p["y"]), float(p["w"]), float(p["h"]))
            for nid, p in summary["positions"].items()
        }

    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.axis("off")

    # 检测是否为归一化 [0, 1] 坐标系：存在显式坐标且全部节点 x+w <= 1.05 且 y+h <= 1.05
    is_normalized = False
    if has_explicit_coords and nodes:
        is_normalized = all(
            float(n.get("x", 0.0)) >= -0.05
            and float(n.get("y", 0.0)) >= -0.05
            and float(n.get("x", 0.0)) + float(n.get("w", 0.2)) <= 1.05
            and float(n.get("y", 0.0)) + float(n.get("h", 0.2)) <= 1.05
            for n in nodes
        )

    positions: dict[str, tuple[float, float, float, float]] = {}
    n_nodes = max(1, len(nodes))
    for i, node in enumerate(nodes):
        nid = str(node["id"])
        if is_normalized:
            w = float(node.get("w", 0.21)) * 10.0
            h = float(node.get("h", 0.18)) * 6.0
            x = float(node.get("x", 0.06 + i * (0.88 / n_nodes))) * 10.0
            y = float(node.get("y", 0.41)) * 6.0
        else:
            w = float(node.get("w", 2.1))
            h = float(node.get("h", 1.1))
            default_x = 0.6 + i * (8.8 / n_nodes)
            x = float(node.get("x", default_x))
            y = float(node.get("y", 2.45))
        positions[nid] = (x, y, w, h)
        fill = node.get("color") or (colors[i % len(colors)] if node.get("accent") else theme["surfaces"]["surface_2"])
        edge_c = node.get("border") or colors[i % len(colors)]
        txt_c = "#FFFFFF" if node.get("accent") else theme["ink"]
        # 轻盈出版级底影层（无死黑）
        shadow = FancyBboxPatch(
            (x + 0.06, y - 0.07), w, h,
            boxstyle="round,pad=0.06,rounding_size=0.18",
            linewidth=0, edgecolor="none", facecolor=theme["ink"], alpha=0.08, zorder=2.4,
        )
        ax.add_patch(shadow)
        box = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.06,rounding_size=0.18",
            linewidth=1.35, edgecolor=edge_c, facecolor=fill, zorder=3,
        )
        ax.add_patch(box)
        ax.text(
            x + w / 2.0,
            y + h / 2.0,
            str(node.get("label", nid)),
            ha="center",
            va="center",
            fontsize=9.2,
            fontweight="bold",
            color=txt_c,
            zorder=4,
        )

    for edge in edges:
        src = positions.get(str(edge["from"]))
        dst = positions.get(str(edge["to"]))
        if not src or not dst:
            continue
        sx, sy, sw, sh = src
        dx, dy, dw, dh = dst
        is_horiz = False
        horiz_gap = 0.0
        if dx >= sx + sw * 0.5:
            p1, p2 = (sx + sw + 0.06, sy + sh / 2.0), (dx - 0.06, dy + dh / 2.0)
            is_horiz = True
            horiz_gap = dx - (sx + sw)
        elif sx >= dx + dw * 0.5:
            p1, p2 = (sx - 0.06, sy + sh / 2.0), (dx + dw + 0.06, dy + dh / 2.0)
            is_horiz = True
            horiz_gap = sx - (dx + dw)
        elif dy < sy:
            p1, p2 = (sx + sw / 2.0, sy - 0.06), (dx + dw / 2.0, dy + dh + 0.06)
        else:
            p1, p2 = (sx + sw / 2.0, sy + sh + 0.06), (dx + dw / 2.0, dy - 0.06)
        arrow = FancyArrowPatch(
            p1, p2, arrowstyle="-|>,head_width=4,head_length=6",
            linewidth=1.3, color=theme["semantic"]["text_secondary"], zorder=2,
        )
        ax.add_patch(arrow)
        if edge.get("label"):
            vx = p2[0] - p1[0]
            vy = p2[1] - p1[1]
            seg_len = max(math.hypot(vx, vy), 1e-6)
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0
            if abs(vy) < 0.25:
                # 水平或近水平箭头：短箭杆统一置顶避免遮断箭杆与箭尖
                if is_horiz and horiz_gap < 1.35:
                    lx, ly, va_mode = mx, my + 0.24, "bottom"
                else:
                    lx, ly, va_mode = mx, my + 0.20, "bottom"
                ax.text(
                    lx,
                    ly,
                    str(edge["label"]),
                    ha="center",
                    va=va_mode,
                    fontsize=8.2,
                    color=theme["semantic"]["text_secondary"],
                    bbox={"boxstyle": "round,pad=0.10", "fc": theme["bg"], "ec": "none", "alpha": 0.85},
                    zorder=5,
                )
            else:
                # 斜向或垂直箭头：将标签放在箭杆外侧空旷留白区（优先避开全部节点框与箭杆，且不画厚重白底切断边框）
                lbl_s = str(edge["label"])
                tw = max(0.55, len(lbl_s) * 0.24)
                th = 0.28
                nx, ny = -vy / seg_len, vx / seg_len
                base_x = p1[0] + 0.48 * vx
                base_y = p1[1] + 0.48 * vy

                # 构造外侧候选锚点 (x, y, ha, va)，同时考虑左右外侧与法线两侧
                cands: list[tuple[float, float, str, str]] = []
                if vy > 0:
                    # 向上斜：优先放源节点正上方偏左的纯白空地，其次法线左外侧
                    cands.append((min(base_x, dx - 0.18), max(sy + sh + 0.16, base_y + 0.24), "right", "bottom"))
                    cands.append((base_x + nx * 0.36, base_y + ny * 0.36, "right", "bottom"))
                    cands.append((base_x - nx * 0.36, base_y - ny * 0.36, "left", "top"))
                else:
                    # 向下斜：优先放源节点正下方偏左的纯白空地，其次法线左外侧
                    cands.append((min(base_x, dx - 0.18), min(sy - 0.16, base_y - 0.24), "right", "top"))
                    cands.append((base_x - nx * 0.36, base_y - ny * 0.36, "right", "top"))
                    cands.append((base_x + nx * 0.36, base_y + ny * 0.36, "left", "bottom"))

                def _rect_box_clearance(ax_x: float, ax_y: float, ha_m: str, va_m: str) -> float:
                    x0 = ax_x - tw if ha_m == "right" else (ax_x if ha_m == "left" else ax_x - tw / 2.0)
                    x1 = x0 + tw
                    y0 = ax_y if va_m == "bottom" else (ax_y - th if va_m == "top" else ax_y - th / 2.0)
                    y1 = y0 + th
                    if x0 < 0.05 or x1 > 9.95 or y0 < 0.05 or y1 > 5.95:
                        return -10.0
                    min_d = 1e9
                    for bx, by, bw, bh in positions.values():
                        # 含圆角 pad 0.08 的节点外包框
                        px0, py0, px1, py1 = bx - 0.08, by - 0.08, bx + bw + 0.08, by + bh + 0.08
                        gap_x = max(px0 - x1, x0 - px1, 0.0)
                        gap_y = max(py0 - y1, y0 - py1, 0.0)
                        if gap_x == 0.0 and gap_y == 0.0:
                            return -1.0
                        min_d = min(min_d, math.hypot(gap_x, gap_y))
                    # 与终点箭尖保持距离
                    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
                    tip_d = math.hypot(cx - p2[0], cy - p2[1])
                    mid_d = math.hypot(cx - mx, cy - my)
                    return min_d * 2.5 + min(tip_d, 1.0) * 0.5 - mid_d * 0.2

                lx, ly, ha_mode, va_mode = max(cands, key=lambda c: _rect_box_clearance(*c))
                ax.text(
                    lx,
                    ly,
                    lbl_s,
                    ha=ha_mode,
                    va=va_mode,
                    fontsize=8.2,
                    color=theme["semantic"]["text_secondary"],
                    zorder=5,
                )
    return positions


def _series_label(item: dict[str, Any], default: str) -> str:
    return str(item.get("label") or item.get("name") or default)


def _draw_panel(ax, panel: dict[str, Any], colors: list[str], theme: dict[str, Any]) -> dict[str, Any]:
    import matplotlib.patheffects as pe
    import numpy as np

    kind = str(panel.get("type", "line")).lower()
    title = panel.get("title", "")
    xlabel = panel.get("xlabel", "")
    ylabel = panel.get("ylabel", "")
    series = panel.get("series", [])
    markers = ["o", "s", "D", "^", "v", "P", "X"]
    panel_meta: dict[str, Any] = {"stats": None, "brackets": [], "diagram_nodes": None}
    y_tops: dict[int, float] | None = None
    stat_groups_src: list[dict[str, Any]] | None = None
    x_offset = 0
    direct_labels_active = False
    panel_data_vals: list[float] = []

    if kind in figure_advanced.ADVANCED_PANEL_TYPES:
        return figure_advanced.draw_advanced_panel(ax, panel, colors, theme)

    if kind in figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES:
        return figure_clinical_omics.draw_clinical_omics_panel(ax, panel, colors, theme)

    if kind == "diagram":
        panel.pop("_diagram_layout_meta", None)
        positions = _draw_diagram(ax, panel, colors, theme)
        panel_meta["diagram_nodes"] = {
            nid: {"x": p[0], "y": p[1], "w": p[2], "h": p[3], "cx": p[0] + p[2] / 2.0, "cy": p[1] + p[3] / 2.0}
            for nid, p in positions.items()
        }
        if "_diagram_layout_meta" in panel:
            panel_meta["diagram_layout"] = panel.pop("_diagram_layout_meta")
        if title:
            ax.set_title(figure_advanced.sanitize_mpl_text(title), fontsize=11.2, fontweight="bold", pad=8, loc="left")
        return panel_meta

    if kind != "radar":
        ax.set_axisbelow(True)

    if kind == "line":
        x = panel.get("x")
        bg = theme["bg"]
        marker_style = str(panel.get("marker_style", "white_edge")).lower()
        panel_smooth = bool(panel.get("smooth", False))
        panel_area_fill = panel.get("area_fill")
        direct_labels_active = bool(panel.get("direct_labels", False)) and not panel.get("y2_series")
        area_fill_curves: list[tuple[Any, Any, str]] = []
        direct_label_items: list[dict[str, Any]] = []
        x_num_vals: list[float] = []
        y_num_vals: list[float] = []

        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            sx = s.get("x", x if x is not None else list(range(len(s["y"]))))
            sy = s["y"]
            try:
                sx_arr = np.asarray(sx, dtype=float)
                if sx_arr.size > 0 and np.all(np.isfinite(sx_arr)):
                    x_num_vals.extend([float(np.min(sx_arr)), float(np.max(sx_arr))])
            except (TypeError, ValueError):
                pass
            try:
                sy_arr = np.asarray(sy, dtype=float)
                if sy_arr.size > 0 and np.all(np.isfinite(sy_arr)):
                    y_num_vals.extend([float(np.min(sy_arr)), float(np.max(sy_arr))])
            except (TypeError, ValueError):
                pass
            yerr = s.get("yerr")
            label = _series_label(s, f"Series {i + 1}")
            mk = markers[i % len(markers)]
            lw = float(s.get("linewidth", 2.1))
            halo = [pe.Stroke(linewidth=lw + 1.8, foreground=bg, alpha=0.88), pe.Normal()]
            n_pts = len(sx)
            markevery = max(1, n_pts // 12) if n_pts > 25 else None

            if marker_style == "hollow":
                mk_kw = {"markerfacecolor": bg, "markeredgecolor": c, "markeredgewidth": 1.35, "markersize": 5.4}
            else:
                mk_kw = {"markerfacecolor": c, "markeredgecolor": bg, "markeredgewidth": 1.0, "markersize": 5.6}

            if s.get("ci_low") is not None and s.get("ci_high") is not None:
                ax.fill_between(sx, s["ci_low"], s["ci_high"], color=c, alpha=0.16, linewidth=0, zorder=1)

            use_smooth = bool(s.get("smooth", panel_smooth))
            smoothed_xy: tuple[Any, Any] | None = None
            if use_smooth and n_pts >= 4:
                try:
                    x_num = np.asarray(sx, dtype=float)
                    y_num = np.asarray(sy, dtype=float)
                    if np.all(np.isfinite(x_num)) and np.all(np.isfinite(y_num)) and np.all(np.diff(x_num) > 0):
                        from scipy.interpolate import PchipInterpolator
                        pchip = PchipInterpolator(x_num, y_num)
                        x_dense = np.linspace(float(x_num[0]), float(x_num[-1]), max(120, n_pts * 20))
                        y_dense = pchip(x_dense)
                        smoothed_xy = (x_dense, y_dense)
                except (TypeError, ValueError):
                    smoothed_xy = None

            if smoothed_xy is not None:
                x_dense, y_dense = smoothed_xy
                ax.plot(x_dense, y_dense, color=c, linewidth=lw, path_effects=halo, zorder=3)
                if yerr is not None:
                    ax.errorbar(
                        sx, sy, yerr=yerr, fmt=mk, color=c, capsize=3, elinewidth=1.1,
                        label=label, zorder=4, **mk_kw,
                    )
                else:
                    pts_x = sx[::markevery] if markevery else sx
                    pts_y = sy[::markevery] if markevery else sy
                    ax.plot(pts_x, pts_y, linestyle="none", marker=mk, color=c, label=label, zorder=4, **mk_kw)
                curve_x, curve_y = x_dense, y_dense
            elif yerr is not None:
                err_cont = ax.errorbar(
                    sx, sy, yerr=yerr, color=c, marker=mk, linewidth=lw, capsize=3,
                    elinewidth=1.1, label=label, markevery=markevery, zorder=3, **mk_kw,
                )
                if err_cont.lines and err_cont.lines[0] is not None:
                    err_cont.lines[0].set_path_effects(halo)
                curve_x, curve_y = sx, sy
            else:
                ax.plot(
                    sx, sy, color=c, marker=mk, linewidth=lw, label=label,
                    markevery=markevery, path_effects=halo, zorder=3, **mk_kw,
                )
                curve_x, curve_y = sx, sy

            has_ci = s.get("ci_low") is not None and s.get("ci_high") is not None
            want_area = s.get("area_fill")
            if want_area is None:
                want_area = panel_area_fill if panel_area_fill is not None else (len(series) == 1)
            # 单系列允许柔和向下延伸填充；多系列若已有自身置信带则不再叠底色避免覆盖下层曲线及右缘硬切边
            if bool(want_area) and len(sy) >= 2 and (len(series) == 1 or not has_ci):
                area_fill_curves.append((curve_x, curve_y, c))

            if direct_labels_active and len(sy) > 0:
                direct_label_items.append({
                    "y": float(sy[-1]),
                    "label": label,
                    "color": c,
                    "fontsize": 8.6,
                    "fontweight": "bold",
                })

        x_min_data = min(x_num_vals) if x_num_vals else None
        x_max_data = max(x_num_vals) if x_num_vals else None
        y_lo_data = min(y_num_vals) if y_num_vals else None

        if area_fill_curves:
            y_lo_cur, y_hi_cur = ax.get_ylim()
            fill_alpha = 0.06 if len(series) == 1 else 0.045
            for fx, fy, fc in area_fill_curves:
                fy_min = float(np.min(fy)) if len(fy) > 0 else y_lo_cur
                base_y = min(fy_min, y_lo_data) if y_lo_data is not None else min(fy_min, y_lo_cur)
                ax.fill_between(fx, base_y, fy, color=fc, alpha=fill_alpha, linewidth=0, zorder=1)
            ax.set_ylim(y_lo_cur, y_hi_cur)

        # 参考线 (hlines / vlines) 与关键点标注 (annotations)
        for hl in panel.get("hlines") or []:
            hl_cfg = hl if isinstance(hl, dict) else {"y": float(hl)}
            hy = float(hl_cfg["y"])
            hc = hl_cfg.get("color") or theme["semantic"]["text_secondary"]
            hls = hl_cfg.get("linestyle", "--")
            if direct_labels_active and x_min_data is not None and x_max_data is not None:
                ax.plot([x_min_data, x_max_data], [hy, hy], color=hc, linestyle=hls, linewidth=1.0, alpha=0.72, zorder=2)
            else:
                ax.axhline(hy, color=hc, linestyle=hls, linewidth=1.0, alpha=0.72, zorder=2)
            if hl_cfg.get("label"):
                if direct_labels_active:
                    direct_label_items.append({
                        "y": hy,
                        "label": str(hl_cfg["label"]),
                        "color": hc,
                        "fontsize": 8.0,
                        "fontweight": "normal",
                    })
                else:
                    ax.text(
                        0.99, hy, f" {hl_cfg['label']}",
                        transform=ax.get_yaxis_transform(),
                        ha="right", va="bottom", fontsize=8.0, color=hc,
                        bbox={"boxstyle": "round,pad=0.12", "fc": bg, "ec": "none", "alpha": 0.78},
                        zorder=5,
                    )

        for vl in panel.get("vlines") or []:
            vl_cfg = vl if isinstance(vl, dict) else {"x": float(vl)}
            vx = float(vl_cfg["x"])
            vc = vl_cfg.get("color") or theme["semantic"]["text_secondary"]
            vls = vl_cfg.get("linestyle", ":")
            ax.axvline(vx, color=vc, linestyle=vls, linewidth=1.0, alpha=0.72, zorder=2)
            if vl_cfg.get("label"):
                ax.text(
                    vx, 0.98, f" {vl_cfg['label']}",
                    transform=ax.get_xaxis_transform(),
                    ha="left", va="top", fontsize=8.0, color=vc,
                    bbox={"boxstyle": "round,pad=0.12", "fc": bg, "ec": "none", "alpha": 0.78},
                    zorder=5,
                )

        for ann in panel.get("annotations") or []:
            ax.annotate(
                str(ann.get("text", "")),
                xy=(ann["x"], ann["y"]),
                xytext=(float(ann.get("dx", 8)), float(ann.get("dy", 12))),
                textcoords="offset points",
                fontsize=8.2,
                color=ann.get("color") or theme["ink"],
                arrowprops={"arrowstyle": "->", "lw": 0.9, "color": theme["semantic"]["text_secondary"]},
                zorder=6,
            )

        # 末端直接标注（带一维 Y 轴防碰撞推离 + 右侧 xlim 扩展 + 底轴截断防空挂刻度）
        if direct_labels_active and direct_label_items:
            y_lo, y_hi = ax.get_ylim()
            y_span = max(y_hi - y_lo, 1e-6)
            min_sep = y_span * 0.068
            sorted_items = sorted(direct_label_items, key=lambda d: d["y"])
            adj_y = [d["y"] for d in sorted_items]
            for _ in range(16):
                moved = False
                for idx_l in range(1, len(adj_y)):
                    if adj_y[idx_l] - adj_y[idx_l - 1] < min_sep:
                        mid = (adj_y[idx_l] + adj_y[idx_l - 1]) / 2.0
                        adj_y[idx_l - 1] = mid - min_sep / 2.0
                        adj_y[idx_l] = mid + min_sep / 2.0
                        moved = True
                if not moved:
                    break
            new_y_lo = min(y_lo, min(adj_y) - y_span * 0.04)
            new_y_hi = max(y_hi, max(adj_y) + y_span * 0.04)
            if new_y_lo < y_lo or new_y_hi > y_hi:
                ax.set_ylim(new_y_lo, new_y_hi)
            x_lo, x_hi = ax.get_xlim()
            if x_min_data is not None and x_max_data is not None:
                data_x_span = max(x_max_data - x_min_data, 1e-6)
                anchor_x = x_max_data
            else:
                data_x_span = max(x_hi - x_lo, 1e-6)
                anchor_x = x_hi
            max_chars = max(len(d["label"]) for d in sorted_items)
            right_ext = data_x_span * min(0.42, max(0.18, 0.026 * max_chars))
            ax.set_xlim(x_lo, anchor_x + right_ext)
            label_offset = data_x_span * 0.024
            label_x = anchor_x + label_offset
            for item, ly in zip(sorted_items, adj_y):
                ax.text(
                    label_x, ly, item["label"],
                    color=item["color"],
                    fontsize=float(item.get("fontsize", 8.6)),
                    fontweight=str(item.get("fontweight", "bold")),
                    ha="left", va="center", zorder=5,
                )
            if x_min_data is not None and x_max_data is not None:
                ax.spines["bottom"].set_bounds(x_min_data, x_max_data)
                cur_ticks = [
                    float(t) for t in ax.get_xticks()
                    if x_min_data - 1e-9 <= float(t) <= x_max_data + 1e-9
                ]
                if cur_ticks:
                    ax.set_xticks(cur_ticks)

        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)
        # 可选双 Y 轴
        y2_series = panel.get("y2_series")
        if y2_series:
            ax2 = ax.twinx()
            ax2.spines["top"].set_visible(False)
            for j, s2 in enumerate(y2_series):
                c2 = colors[(len(series) + j) % len(colors)]
                sx2 = s2.get("x", x if x is not None else list(range(len(s2["y"]))))
                ax2.plot(sx2, s2["y"], color=c2, linestyle="--", marker=markers[(len(series) + j) % len(markers)],
                         linewidth=1.8, markersize=4.8, markeredgecolor=bg, markeredgewidth=0.9,
                         label=_series_label(s2, f"Y2-{j + 1}"))
            if panel.get("y2label"):
                ax2.set_ylabel(figure_advanced.sanitize_mpl_text(panel["y2label"]), fontsize=9.8, color=colors[len(series) % len(colors)])
            h1, l1 = ax.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax.legend(h1 + h2, l1 + l2, fontsize=8.6, frameon=False, loc=panel.get("legend_loc", "best"))

    elif kind == "bar":
        def _resolve_bar_focus_indices(bar_labels: list[Any]) -> set[int]:
            hl_labels_raw = panel.get("highlight_labels")
            hl_ours = bool(panel.get("highlight_ours", False))
            if not hl_labels_raw and not hl_ours:
                return set()
            hl_set = {str(x).strip() for x in (hl_labels_raw or []) if str(x).strip()}
            ours_tokens = ("ours", "本文", "单源引擎")
            matched: set[int] = set()
            for lbl_i, lbl_v in enumerate(bar_labels):
                lbl_s = str(lbl_v).strip()
                if lbl_s in hl_set:
                    matched.add(lbl_i)
                    continue
                if hl_ours and any(tok in lbl_s.lower() for tok in ours_tokens):
                    matched.add(lbl_i)
            return matched if (0 < len(matched) < len(bar_labels)) else set()

        muted_bar_color = theme.get("neutral_scale", {}).get("300", "#B8C0CC")
        focus_bar_color = colors[0]
        focus_edge_color = theme.get("accent_scale", {}).get("800", theme["ink"])

        raw_groups = panel.get("raw_groups")
        if raw_groups:
            stat_groups_src = raw_groups
            x_offset = 0
            error_bar = str(panel.get("error_bar", "sd")).lower().strip()
            summaries = [
                stats_engine.summarize_group(g.get("values"), name=_series_label(g, f"G{i + 1}"))
                for i, g in enumerate(raw_groups)
            ]
            labels = [s["name"] for s in summaries]
            means = [s["mean"] for s in summaries]
            if error_bar == "none":
                errs = None
            elif error_bar in ("sd", "sem", "ci95"):
                errs = [s[error_bar] for s in summaries]
            else:
                raise ValueError(f"不支持的 error_bar 类型：{error_bar}（可选 sd / sem / ci95 / none）")
            idx = np.arange(len(summaries))
            show_pts = bool(panel.get("show_points", False))
            focus_indices = _resolve_bar_focus_indices(labels)
            if focus_indices:
                bar_colors = [focus_bar_color if i in focus_indices else muted_bar_color for i in range(len(summaries))]
                bar_edges = [focus_edge_color if i in focus_indices else theme["ink"] for i in range(len(summaries))]
            else:
                bar_colors = [colors[i % len(colors)] for i in range(len(summaries))]
                bar_edges = theme["ink"]
            bars = ax.bar(
                idx,
                means,
                width=0.56,
                color=bar_colors,
                alpha=0.78 if show_pts else 0.90,
                yerr=errs,
                capsize=3.8,
                edgecolor=bar_edges,
                linewidth=0.7,
                error_kw={"ecolor": theme["ink"], "elinewidth": 1.05},
                zorder=2,
            )
            bar_tops: dict[int, float] = {}
            rng = np.random.default_rng(42)
            for i, (g, sm) in enumerate(zip(raw_groups, summaries)):
                clean_vals = stats_engine._clean_finite(g.get("values"))
                if clean_vals.size > 0:
                    panel_data_vals.extend(clean_vals.tolist())
                err_val = float(errs[i]) if errs is not None else 0.0
                top_val = sm["mean"] + err_val
                if show_pts and clean_vals.size > 0:
                    top_val = max(top_val, float(np.max(clean_vals)))
                    jitter = rng.uniform(-0.14, 0.14, size=clean_vals.size)
                    ax.scatter(
                        i + jitter,
                        clean_vals,
                        color=theme["ink"],
                        s=20,
                        alpha=0.70,
                        edgecolors=theme["bg"],
                        linewidths=0.45,
                        zorder=4,
                    )
                bar_tops[i] = float(top_val)

            y_lo_bar, y_hi_bar = ax.get_ylim()
            bar_span = max(y_hi_bar - y_lo_bar, 1e-6)
            y_tops = dict(bar_tops)
            if panel.get("show_values", False):
                text_pad = bar_span * 0.026
                label_height_est = bar_span * 0.054
                for i, b in enumerate(bars):
                    h = b.get_height()
                    txt_y = bar_tops[i] + text_pad
                    ax.text(
                        b.get_x() + b.get_width() / 2.0,
                        txt_y,
                        _format_bar_value(h),
                        ha="center",
                        va="bottom",
                        fontsize=8.4,
                        fontweight="bold",
                        color=focus_bar_color if i in focus_indices else theme["ink"],
                        zorder=5,
                    )
                    y_tops[i] = float(txt_y + label_height_est)
                max_lbl_top = max(y_tops.values()) if y_tops else y_hi_bar
                if max_lbl_top + bar_span * 0.03 > y_hi_bar:
                    ax.set_ylim(y_lo_bar, max_lbl_top + bar_span * 0.03)
            ax.set_xticks(idx)
            ax.set_xticklabels(labels)
            ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)
        else:
            categories = panel.get("categories") or panel.get("x") or []
            n_series = max(1, len(series))
            idx = np.arange(len(categories))
            total_w = 0.72
            bar_w = total_w / n_series
            bar_tops = {}
            bar_records: list[tuple[Any, int, float]] = []
            focus_indices = _resolve_bar_focus_indices(categories) if n_series == 1 else set()
            for i, s in enumerate(series):
                c = colors[i % len(colors)]
                offset = (i - (n_series - 1) / 2.0) * bar_w
                vals = s["values"] if "values" in s else s.get("y", [])
                yerr = s.get("yerr")
                if n_series == 1 and focus_indices:
                    bar_c: Any = [focus_bar_color if j in focus_indices else muted_bar_color for j in range(len(vals))]
                    bar_ec: Any = [focus_edge_color if j in focus_indices else "none" for j in range(len(vals))]
                    bar_lw: Any = [0.9 if j in focus_indices else 0.0 for j in range(len(vals))]
                else:
                    bar_c = c
                    bar_ec = "none"
                    bar_lw = 0.0
                bars = ax.bar(
                    idx + offset, vals, width=bar_w * 0.90, color=bar_c, yerr=yerr,
                    capsize=3, edgecolor=bar_ec, linewidth=bar_lw, label=_series_label(s, f"Series {i + 1}"), zorder=2,
                )
                for j, (b, v) in enumerate(zip(bars, vals)):
                    panel_data_vals.append(float(v))
                    e_v = float(yerr[j]) if (yerr is not None and j < len(yerr)) else 0.0
                    top_v = float(v) + e_v
                    bar_tops[j] = max(bar_tops.get(j, float("-inf")), top_v)
                    bar_records.append((b, j, top_v))

            y_lo_bar, y_hi_bar = ax.get_ylim()
            bar_span = max(y_hi_bar - y_lo_bar, 1e-6)
            y_tops = dict(bar_tops)
            if panel.get("show_values", True):
                text_pad = bar_span * 0.024
                label_height_est = bar_span * 0.054
                for b, j, top_v in bar_records:
                    h = b.get_height()
                    txt_y = top_v + text_pad
                    is_focus_bar = j in focus_indices
                    ax.text(
                        b.get_x() + b.get_width() / 2.0,
                        txt_y,
                        _format_bar_value(h),
                        ha="center",
                        va="bottom",
                        fontsize=8.4,
                        fontweight="bold" if is_focus_bar else "normal",
                        color=focus_bar_color if is_focus_bar else theme["ink"],
                        zorder=5,
                    )
                    y_tops[j] = max(y_tops.get(j, float("-inf")), float(txt_y + label_height_est))
                max_lbl_top = max(y_tops.values()) if y_tops else y_hi_bar
                if max_lbl_top + bar_span * 0.03 > y_hi_bar:
                    ax.set_ylim(y_lo_bar, max_lbl_top + bar_span * 0.03)
            ax.set_xticks(idx)
            ax.set_xticklabels(categories)
            ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)

    elif kind == "box":
        groups = panel.get("groups") or []
        if not groups:
            raise ValueError("box 图表需要非空的 groups 列表")
        raw_data = [g.get("values") for g in groups]
        if any(not vals for vals in raw_data):
            raise ValueError("box 图表的每个 group 均须包含非空 values")
        cleaned_arrays = [stats_engine._clean_finite(vals) for vals in raw_data]
        plot_data = [arr.tolist() if arr.size > 0 else [0.0] for arr in cleaned_arrays]
        stat_groups_src = groups
        x_offset = 1
        labels = [_series_label(g, f"G{i + 1}") for i, g in enumerate(groups)]
        show_pts = bool(panel.get("show_points", False))
        bp = ax.boxplot(
            plot_data,
            tick_labels=labels,
            patch_artist=True,
            widths=0.50,
            showfliers=not show_pts,
            medianprops={"color": theme["ink"], "linewidth": 1.8},
            whiskerprops={"color": theme["semantic"]["text_secondary"], "linewidth": 1.05},
            capprops={"color": theme["semantic"]["text_secondary"], "linewidth": 1.05},
            flierprops={"marker": "o", "markersize": 4.2, "markerfacecolor": "none", "markeredgecolor": theme["semantic"]["text_secondary"]},
        )
        for i, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(colors[i % len(colors)])
            patch.set_alpha(0.68)
            patch.set_edgecolor(theme["ink"])
            patch.set_linewidth(1.05)
        y_tops = {}
        rng = np.random.default_rng(42)
        show_means = bool(panel.get("show_means", False))
        for i, clean_vals in enumerate(cleaned_arrays):
            if clean_vals.size > 0:
                panel_data_vals.extend(clean_vals.tolist())
                y_tops[i + 1] = float(np.max(clean_vals))
                if show_pts:
                    jitter = rng.uniform(-0.12, 0.12, size=clean_vals.size)
                    ax.scatter(
                        (i + 1) + jitter,
                        clean_vals,
                        color=theme["ink"],
                        s=20,
                        alpha=0.72,
                        edgecolors=theme["bg"],
                        linewidths=0.5,
                        zorder=4,
                    )
                if show_means:
                    ax.scatter(
                        [i + 1],
                        [float(np.mean(clean_vals))],
                        marker="D",
                        s=28,
                        facecolor=theme["bg"],
                        edgecolor=theme["ink"],
                        linewidths=1.0,
                        zorder=5,
                    )
        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)

    elif kind == "violin":
        groups = panel.get("groups") or []
        if not groups:
            raise ValueError("violin 图表需要非空的 groups 列表")
        raw_data = [g.get("values") for g in groups]
        if any(not vals for vals in raw_data):
            raise ValueError("violin 图表的每个 group 均须包含非空 values")
        cleaned_arrays = [stats_engine._clean_finite(vals) for vals in raw_data]
        plot_data: list[list[float]] = []
        for arr in cleaned_arrays:
            if arr.size == 0:
                plot_data.append([0.0, 1e-6])
            elif arr.size == 1 or float(np.ptp(arr)) == 0.0:
                base_v = float(arr[0])
                eps = max(abs(base_v) * 1e-6, 1e-6)
                plot_data.append([base_v - eps, base_v, base_v + eps])
            else:
                plot_data.append(arr.tolist())
        stat_groups_src = groups
        x_offset = 1
        labels = [_series_label(g, f"G{i + 1}") for i, g in enumerate(groups)]
        vp = ax.violinplot(plot_data, showmeans=False, showmedians=False, showextrema=False, widths=0.62)
        for key in ("cmins", "cmaxes", "cbars", "cmedians", "cmeans"):
            if key in vp and vp[key] is not None:
                vp[key].set_color(theme["ink"])
        y_tops = {}
        for i, body in enumerate(vp["bodies"]):
            c = colors[i % len(colors)]
            body.set_facecolor(c)
            body.set_edgecolor(c)
            body.set_linewidth(1.0)
            body.set_alpha(0.58)
            body.set_zorder(2)
            verts = body.get_paths()[0].vertices if body.get_paths() else None
            if verts is not None and len(verts) > 0:
                y_tops[i + 1] = float(np.max(verts[:, 1]))
        rng = np.random.default_rng(42)
        show_pts = bool(panel.get("show_points", False))
        for i, clean_vals in enumerate(cleaned_arrays):
            pos = i + 1
            if clean_vals.size > 0:
                panel_data_vals.extend(clean_vals.tolist())
                y_tops[pos] = max(y_tops.get(pos, float("-inf")), float(np.max(clean_vals)))
                q1, med, q3 = np.percentile(clean_vals, [25, 50, 75])
                iqr = q3 - q1
                w_lo = float(np.min(clean_vals[clean_vals >= q1 - 1.5 * iqr])) if clean_vals.size > 1 else float(q1)
                w_hi = float(np.max(clean_vals[clean_vals <= q3 + 1.5 * iqr])) if clean_vals.size > 1 else float(q3)
                ax.plot([pos, pos], [w_lo, w_hi], color=theme["ink"], linewidth=1.1, zorder=3)
                ax.plot([pos, pos], [q1, q3], color=theme["ink"], linewidth=4.6, solid_capstyle="round", zorder=4)
                ax.scatter(
                    [pos], [med], marker="o", s=22,
                    facecolor=theme["bg"], edgecolor=theme["ink"], linewidths=0.85, zorder=5,
                )
                if show_pts:
                    jitter = rng.uniform(-0.12, 0.12, size=clean_vals.size)
                    ax.scatter(
                        pos + jitter,
                        clean_vals,
                        color=theme["ink"],
                        s=18,
                        alpha=0.66,
                        edgecolors=theme["bg"],
                        linewidths=0.45,
                        zorder=4,
                    )
        ax.set_xticks(np.arange(1, len(labels) + 1))
        ax.set_xticklabels(labels)
        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)

    elif kind == "raincloud":
        from matplotlib.patches import Rectangle

        groups = panel.get("groups") or []
        if not groups:
            raise ValueError("raincloud 图表需要非空的 groups 列表")
        raw_data = [g.get("values") for g in groups]
        if any(not vals for vals in raw_data):
            raise ValueError("raincloud 图表的每个 group 均须包含非空 values")
        cleaned_arrays = [stats_engine._clean_finite(vals) for vals in raw_data]
        plot_data = []
        for arr in cleaned_arrays:
            if arr.size == 0:
                plot_data.append([0.0, 1e-6])
            elif arr.size == 1 or float(np.ptp(arr)) == 0.0:
                base_v = float(arr[0])
                eps = max(abs(base_v) * 1e-6, 1e-6)
                plot_data.append([base_v - eps, base_v, base_v + eps])
            else:
                plot_data.append(arr.tolist())
        stat_groups_src = groups
        x_offset = 1
        labels = [_series_label(g, f"G{i + 1}") for i, g in enumerate(groups)]
        show_pts = bool(panel.get("show_points", True))
        y_tops = {}
        rng = np.random.default_rng(42)

        for i, (p_data, clean_vals) in enumerate(zip(plot_data, cleaned_arrays)):
            pos = i + 1
            c = colors[i % len(colors)]
            # 1) 右侧半小提琴“云”
            vp = ax.violinplot([p_data], positions=[pos], showmeans=False, showmedians=False, showextrema=False, widths=0.64)
            for body in vp["bodies"]:
                verts = body.get_paths()[0].vertices
                verts[:, 0] = np.maximum(verts[:, 0], pos)
                body.set_facecolor(c)
                body.set_edgecolor(c)
                body.set_linewidth(1.0)
                body.set_alpha(0.55)
                body.set_zorder(2)
                if len(verts) > 0:
                    y_tops[pos] = float(np.max(verts[:, 1]))

            if clean_vals.size > 0:
                panel_data_vals.extend(clean_vals.tolist())
                y_tops[pos] = max(y_tops.get(pos, float("-inf")), float(np.max(clean_vals)))
                # 2) 中央迷你箱线（IQR 框 + 须线 + 中位线 + 均值白菱形）
                q1, med, q3 = np.percentile(clean_vals, [25, 50, 75])
                iqr = q3 - q1
                w_lo = float(np.min(clean_vals[clean_vals >= q1 - 1.5 * iqr])) if clean_vals.size > 1 else float(q1)
                w_hi = float(np.max(clean_vals[clean_vals <= q3 + 1.5 * iqr])) if clean_vals.size > 1 else float(q3)
                ax.plot([pos, pos], [w_lo, w_hi], color=theme["ink"], linewidth=1.0, zorder=3)
                box_w = 0.11
                rect = Rectangle(
                    (pos - box_w / 2.0, q1),
                    box_w,
                    max(q3 - q1, 1e-6),
                    facecolor=theme["bg"],
                    edgecolor=theme["ink"],
                    linewidth=1.05,
                    zorder=4,
                )
                ax.add_patch(rect)
                ax.plot([pos - box_w / 2.0, pos + box_w / 2.0], [med, med], color=theme["ink"], linewidth=1.7, zorder=5)
                ax.scatter(
                    [pos],
                    [float(np.mean(clean_vals))],
                    marker="D",
                    s=24,
                    facecolor=theme["bg"],
                    edgecolor=theme["ink"],
                    linewidths=0.95,
                    zorder=6,
                )
                # 3) 左侧确定性抖动散点“雨”
                if show_pts:
                    jitter = rng.uniform(-0.28, -0.10, size=clean_vals.size)
                    ax.scatter(
                        pos + jitter,
                        clean_vals,
                        color=c,
                        s=20,
                        alpha=0.78,
                        edgecolors=theme["bg"],
                        linewidths=0.5,
                        zorder=4,
                    )

        ax.set_xticks(np.arange(1, len(labels) + 1))
        ax.set_xticklabels(labels)
        ax.set_xlim(0.45, len(labels) + 0.55)
        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)

    elif kind == "stacked_bar":
        categories = panel.get("categories", [])
        idx = np.arange(len(categories))
        normalize = bool(panel.get("normalize", False))
        vals_mat = np.array([np.asarray(s["values"], dtype=float) for s in series], dtype=float) if series else np.zeros((0, len(categories)))
        if normalize and vals_mat.size:
            totals = np.sum(vals_mat, axis=0)
            safe_totals = np.where(totals == 0.0, 1.0, totals)
            plot_mat = (vals_mat / safe_totals) * 100.0
        else:
            plot_mat = vals_mat
        bottom = np.zeros(len(categories), dtype=float)
        max_col = float(np.max(np.sum(plot_mat, axis=0))) if plot_mat.size else 1.0
        max_col = max_col or 1.0
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            vals = plot_mat[i]
            bars = ax.bar(
                idx, vals, bottom=bottom, width=0.56, color=c,
                edgecolor=theme["bg"], linewidth=0.7,
                label=_series_label(s, f"Series {i + 1}"), zorder=2,
            )
            if panel.get("show_values", True):
                for j, b in enumerate(bars):
                    v = float(vals[j])
                    if abs(v) >= max_col * 0.06:
                        txt = f"{v:.1f}%" if normalize else _format_bar_value(v)
                        ax.text(
                            b.get_x() + b.get_width() / 2.0,
                            float(bottom[j]) + v / 2.0,
                            txt,
                            ha="center", va="center", fontsize=8.2, fontweight="bold",
                            color="#FFFFFF",
                        )
            bottom = bottom + vals
        if panel.get("show_values", True) and panel.get("show_totals", not normalize) and not normalize and len(categories) > 0:
            for j, tot in enumerate(bottom):
                ax.annotate(
                    _format_bar_value(float(tot)), (idx[j], float(tot)),
                    xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", fontsize=8.4, fontweight="bold", color=theme["ink"],
                )
        ax.set_xticks(idx)
        ax.set_xticklabels(categories)
        if normalize:
            ax.set_ylim(0, 108)
        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)

    elif kind == "scatter":
        has_reg = False
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            ax.scatter(
                s["x"], s["y"], color=c, s=38, alpha=0.84,
                edgecolors=theme["bg"], linewidths=0.55,
                marker=markers[i % len(markers)], label=_series_label(s, f"Series {i + 1}"), zorder=3,
            )
            pt_labels = s.get("point_labels")
            if pt_labels:
                if isinstance(pt_labels, list) and pt_labels and isinstance(pt_labels[0], dict):
                    for item in pt_labels:
                        txt = str(item.get("text", "")).strip()
                        if not txt or "x" not in item or "y" not in item:
                            continue
                        ax.text(
                            float(item["x"]),
                            float(item["y"]),
                            figure_advanced.sanitize_mpl_text(txt),
                            fontsize=float(item.get("fontsize", 8.0)),
                            color=item.get("color") or theme["ink"],
                            ha=item.get("ha", "left"),
                            va=item.get("va", "bottom"),
                            zorder=5,
                        )
                elif isinstance(pt_labels, list):
                    xs = s.get("x") or []
                    ys = s.get("y") or []
                    for px, py, lbl_txt in zip(xs, ys, pt_labels):
                        txt = str(lbl_txt).strip()
                        if not txt:
                            continue
                        ax.text(
                            float(px),
                            float(py),
                            figure_advanced.sanitize_mpl_text(txt),
                            fontsize=8.0,
                            color=theme["ink"],
                            ha="left",
                            va="bottom",
                            zorder=5,
                        )
            if panel.get("regression") or s.get("regression"):
                x_arr = np.asarray(s["x"], dtype=float)
                y_arr = np.asarray(s["y"], dtype=float)
                finite = np.isfinite(x_arr) & np.isfinite(y_arr)
                x_arr, y_arr = x_arr[finite], y_arr[finite]
                if len(x_arr) >= 2 and float(np.var(x_arr)) > 0.0:
                    slope, intercept = np.polyfit(x_arr, y_arr, 1)
                    y_pred = slope * x_arr + intercept
                    ss_res = float(np.sum((y_arr - y_pred) ** 2))
                    ss_tot = float(np.sum((y_arr - np.mean(y_arr)) ** 2))
                    if ss_tot > 0.0:
                        r2 = 1.0 - ss_res / ss_tot
                    else:
                        r2 = 1.0 if ss_res <= 1e-12 else 0.0
                    x_line = np.linspace(float(np.min(x_arr)), float(np.max(x_arr)), 100)
                    y_line = slope * x_line + intercept
                    sign = "+" if intercept >= 0 else "-"
                    eq_lbl = f"y = {slope:.2f}x {sign} {abs(intercept):.2f} (R² = {r2:.3f})"
                    ax.plot(x_line, y_line, color=c, linestyle="--", linewidth=1.6, label=eq_lbl, zorder=4)
                    has_reg = True
        ax.grid(True, axis="y", linestyle="--", linewidth=0.6, alpha=0.22)
        panel_pt_labels = panel.get("point_labels")
        if panel_pt_labels and isinstance(panel_pt_labels, list):
            if panel_pt_labels and isinstance(panel_pt_labels[0], dict):
                for item in panel_pt_labels:
                    txt = str(item.get("text", "")).strip()
                    if not txt or "x" not in item or "y" not in item:
                        continue
                    ax.text(
                        float(item["x"]),
                        float(item["y"]),
                        figure_advanced.sanitize_mpl_text(txt),
                        fontsize=float(item.get("fontsize", 8.0)),
                        color=item.get("color") or theme["ink"],
                        ha=item.get("ha", "left"),
                        va=item.get("va", "bottom"),
                        zorder=5,
                    )
            elif series and not series[0].get("point_labels"):
                xs = series[0].get("x") or []
                ys = series[0].get("y") or []
                for px, py, lbl_txt in zip(xs, ys, panel_pt_labels):
                    txt = str(lbl_txt).strip()
                    if not txt:
                        continue
                    ax.text(
                        float(px),
                        float(py),
                        figure_advanced.sanitize_mpl_text(txt),
                        fontsize=8.0,
                        color=theme["ink"],
                        ha="left",
                        va="bottom",
                        zorder=5,
                    )
        for ann in panel.get("annotations") or []:
            if not isinstance(ann, dict) or "x" not in ann or "y" not in ann:
                continue
            txt = str(ann.get("text", "")).strip()
            if not txt:
                continue
            ax.text(
                float(ann["x"]),
                float(ann["y"]),
                figure_advanced.sanitize_mpl_text(txt),
                fontsize=float(ann.get("fontsize", 8.2)),
                color=ann.get("color") or theme["ink"],
                ha=ann.get("ha", "left"),
                va=ann.get("va", "bottom"),
                zorder=6,
            )
        if has_reg and len(series) == 1:
            ax.legend(fontsize=8.6, frameon=False, loc=panel.get("legend_loc", "best"))

    elif kind == "radar":
        raw_cats = panel.get("categories") or panel.get("indicators") or []
        cat_labels = [str(it.get("name", "")) if isinstance(it, dict) else str(it) for it in raw_cats]
        n_vars = len(cat_labels)
        if n_vars == 0:
            raise ValueError("radar 图表需要非空的 categories 或 indicators")
        angles = np.linspace(0, 2 * np.pi, n_vars, endpoint=False).tolist()
        angles_closed = angles + [angles[0]]
        ax.set_theta_offset(np.pi / 2)
        ax.set_theta_direction(-1)
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            raw_vals = s.get("values") if s.get("values") is not None else s.get("y", [])
            vals = [float(v) for v in (raw_vals or [])]
            if not vals:
                raise ValueError("radar 图表每个 series 均须包含非空 values")
            if len(vals) != n_vars:
                raise ValueError(f"radar 图表 series[{i}] 的 values 长度（{len(vals)}）须与 categories 数量（{n_vars}）一致")
            vals_closed = vals + [vals[0]]
            ax.plot(
                angles_closed, vals_closed, color=c, linewidth=1.9,
                marker=markers[i % len(markers)], markersize=4.5,
                label=_series_label(s, f"Series {i + 1}"),
            )
            ax.fill(angles_closed, vals_closed, color=c, alpha=0.16)
        ax.set_xticks(angles)
        ax.set_xticklabels(cat_labels, fontsize=9)
        ax.grid(True, linestyle="--", linewidth=0.6, alpha=0.28)
        if panel.get("ylim"):
            ax.set_ylim(*panel["ylim"])
        if title:
            ax.set_title(figure_advanced.sanitize_mpl_text(title), fontsize=11.2, fontweight="bold", pad=16, loc="left")
        if len(series) > 1:
            ax.legend(fontsize=8.6, frameon=False, loc=panel.get("legend_loc", "upper right"), bbox_to_anchor=(1.22, 1.12))
        return panel_meta

    elif kind == "heatmap":
        raw_matrix = panel.get("matrix")
        if raw_matrix is None:
            raise ValueError("heatmap 图表需要非空的 2D matrix")
        try:
            matrix = np.array(raw_matrix, dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"heatmap 图表的 matrix 须为规则 2D 数值矩阵：{exc}") from exc
        if matrix.ndim != 2 or matrix.size == 0 or matrix.shape[0] == 0 or matrix.shape[1] == 0:
            raise ValueError("heatmap 图表需要非空的 2D matrix")
        im = ax.imshow(matrix, cmap=panel.get("cmap", "YlGnBu"), aspect="auto")
        rows = panel.get("row_labels", [str(i) for i in range(matrix.shape[0])])
        cols = panel.get("col_labels", [str(j) for j in range(matrix.shape[1])])
        ax.set_xticks(np.arange(len(cols)))
        ax.set_xticklabels(cols, rotation=25, ha="right")
        ax.set_yticks(np.arange(len(rows)))
        ax.set_yticklabels(rows)
        vmax = float(np.nanmax(matrix)) if matrix.size else 1.0
        vmin = float(np.nanmin(matrix)) if matrix.size else 0.0
        mid = (vmax + vmin) / 2.0
        for r in range(matrix.shape[0]):
            for c_idx in range(matrix.shape[1]):
                val = matrix[r, c_idx]
                txt_color = "#FFFFFF" if val > mid else "#1A1C20"
                ax.text(c_idx, r, f"{val:.2f}", ha="center", va="center", fontsize=8.5, color=txt_color)
        ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    else:
        raise ValueError(f"不支持的图表类型：{kind}")

    # 自动统计检验与显著性括号绘制
    brackets_to_draw: list[dict[str, Any]] = []
    omnibus_label: str | None = None
    if panel.get("stats") and stat_groups_src:
        if isinstance(panel["stats"], dict):
            st_cfg = panel["stats"]
        elif isinstance(panel["stats"], str):
            st_cfg = {"method": panel["stats"]}
        else:
            st_cfg = {}
        stats_res = stats_engine.compare_multiple_groups(
            stat_groups_src,
            method=st_cfg.get("method", "auto"),
            pairs=st_cfg.get("pairs", "all"),
            control=st_cfg.get("control"),
            correction=st_cfg.get("correction", "holm"),
            label_format=st_cfg.get("label_format", "stars"),
            four_star=bool(st_cfg.get("four_star", True)),
        )
        panel_meta["stats"] = stats_res
        hide_ns = bool(st_cfg.get("hide_ns", False))
        for comp in stats_res["comparisons"]:
            if hide_ns and not comp["significant"]:
                continue
            brackets_to_draw.append({
                "x1": comp["index_a"] + x_offset,
                "x2": comp["index_b"] + x_offset,
                "label": comp["label"],
            })
        if bool(st_cfg.get("show_omnibus", True)) and stats_res.get("omnibus"):
            omnibus_label = str(stats_res["omnibus"]["label"])

    if panel.get("significance"):
        brackets_to_draw.extend(panel["significance"])

    if brackets_to_draw:
        drawn = _draw_significance_brackets(ax, brackets_to_draw, theme["ink"], y_tops=y_tops)
        panel_meta["brackets"] = drawn
        if kind in ("bar", "box", "violin", "raincloud") and panel_data_vals:
            data_min = min(panel_data_vals)
            data_max = max(panel_data_vals)
            y_lo_new, y_hi_new = ax.get_ylim()
            if 0.0 <= data_min and data_max <= 102.0 and y_hi_new > 105.0:
                tick_cap = 105.0 if data_max > 100.0 else 100.0
                visible_ticks = [
                    float(t) for t in ax.get_yticks()
                    if y_lo_new - 1e-9 <= float(t) <= tick_cap + 1e-9
                ]
                if visible_ticks:
                    ax.set_yticks(visible_ticks)
                    ax.set_ylim(y_lo_new, y_hi_new)
                    ax.spines["left"].set_bounds(y_lo_new, max(visible_ticks))

    # omnibus 放在标题副行（左对齐于轴外顶部 y=1.012），绝不撞上括号或邻近 (b) 编号
    if omnibus_label:
        ax.text(
            0.0,
            1.012,
            omnibus_label,
            transform=ax.transAxes,
            ha="left",
            va="bottom",
            fontsize=8.2,
            color=theme["semantic"]["text_secondary"],
        )

    if title:
        ax.set_title(figure_advanced.sanitize_mpl_text(title), fontsize=11.2, fontweight="bold", pad=18 if omnibus_label else 10, loc="left")
    if xlabel:
        ax.set_xlabel(figure_advanced.sanitize_mpl_text(xlabel), fontsize=9.8, labelpad=6)
    if ylabel:
        ax.set_ylabel(figure_advanced.sanitize_mpl_text(ylabel), fontsize=9.8, labelpad=6)
    xlim = panel.get("xlim")
    if isinstance(xlim, (list, tuple)) and len(xlim) == 2:
        ax.set_xlim(float(xlim[0]), float(xlim[1]))
    ylim = panel.get("ylim")
    if isinstance(ylim, (list, tuple)) and len(ylim) == 2:
        ax.set_ylim(float(ylim[0]), float(ylim[1]))
    if (
        kind not in ("heatmap", "box", "violin", "raincloud")
        and not panel.get("y2_series")
        and not direct_labels_active
        and len(series) > 1
    ):
        loc = panel.get("legend_loc", "best")
        if loc == "top":
            ax.legend(
                fontsize=8.6,
                frameon=False,
                loc="lower center",
                bbox_to_anchor=(0.5, 1.01),
                ncol=min(len(series), 4),
            )
        else:
            ax.legend(fontsize=8.6, frameon=False, loc=loc)
    return panel_meta


def _sanitize_sheet_name(raw: str, used: set[str]) -> str:
    """将工作表名称清洗为合法且唯一的 Excel 标题（<=31 字符）。"""
    cleaned = re.sub(r"[:\\/?*\[\]]+", "_", str(raw or "Panel")).strip() or "Panel"
    base = cleaned[:31]
    candidate = base
    suffix = 2
    while candidate in used:
        tail = f"_{suffix}"
        candidate = f"{base[:31 - len(tail)]}{tail}"
        suffix += 1
    used.add(candidate)
    return candidate


def _extract_panel_source_rows(panel: dict[str, Any]) -> tuple[list[str], list[list[Any]], str]:
    """从单个面板 spec 中提取 Source Data 明细表格（headers, rows, variables_note）。"""
    kind = str(panel.get("type", "line")).lower().strip()

    if kind == "clustermap" and panel.get("matrix") is not None:
        raw_mat = panel["matrix"]
        n_rows = len(raw_mat)
        n_cols = len(raw_mat[0]) if n_rows > 0 else 0
        row_labels = [str(x) for x in (panel["row_labels"] if panel.get("row_labels") is not None else [f"R{i + 1}" for i in range(n_rows)])]
        col_labels = [str(x) for x in (panel["col_labels"] if panel.get("col_labels") is not None else [f"C{j + 1}" for j in range(n_cols)])]
        headers = ["Row"] + col_labels
        rows = [[row_labels[i] if i < len(row_labels) else f"R{i + 1}"] + list(r) for i, r in enumerate(raw_mat)]
        return headers, rows, f"Raw matrix values ({n_rows} rows x {n_cols} cols)"

    if kind == "pareto_frontier":
        x_lbl = str(panel.get("xlabel") or "X")
        y_lbl = str(panel.get("ylabel") or "Y")
        headers = ["Name", x_lbl, y_lbl, "Size", "Group", "Highlight"]
        rows = []
        raw_pts = panel.get("points")
        if isinstance(raw_pts, list) and raw_pts:
            for idx, pt in enumerate(raw_pts):
                if not isinstance(pt, dict):
                    continue
                rows.append([
                    str(pt.get("name") or pt.get("label") or f"P{idx + 1}"),
                    pt.get("x"),
                    pt.get("y"),
                    pt.get("size", ""),
                    pt.get("group", ""),
                    bool(pt.get("is_ours") or pt.get("highlight")),
                ])
        elif panel.get("x") is not None and panel.get("y") is not None:
            xs = list(panel["x"])
            ys = list(panel["y"])
            raw_names = panel.get("labels") if panel.get("labels") is not None else panel.get("names")
            names = list(raw_names) if raw_names is not None else [f"P{i + 1}" for i in range(len(xs))]
            sizes = list(panel["sizes"]) if panel.get("sizes") is not None else []
            grps = list(panel["groups"]) if panel.get("groups") is not None else []
            raw_ours = panel.get("is_ours") if panel.get("is_ours") is not None else panel.get("highlight")
            ours = list(raw_ours) if raw_ours is not None else []
            for idx, (xv, yv) in enumerate(zip(xs, ys)):
                rows.append([
                    str(names[idx]) if idx < len(names) else f"P{idx + 1}",
                    xv,
                    yv,
                    sizes[idx] if idx < len(sizes) else "",
                    grps[idx] if idx < len(grps) else "",
                    bool(ours[idx]) if idx < len(ours) else False,
                ])
        return headers, rows, f"Pareto optimization points ({x_lbl}, {y_lbl})"

    if kind == "scaling_law":
        x_lbl = str(panel.get("xlabel") or "X")
        y_lbl = str(panel.get("ylabel") or "Y")
        headers = ["Series", x_lbl, y_lbl]
        rows = []
        raw_series = panel.get("series")
        if isinstance(raw_series, list) and raw_series:
            for si, s in enumerate(raw_series):
                if not isinstance(s, dict):
                    continue
                s_name = str(s.get("name") or s.get("label") or f"Series {si + 1}")
                sx = s["x"] if s.get("x") is not None else []
                sy = s["y"] if s.get("y") is not None else []
                for xv, yv in zip(sx, sy):
                    rows.append([s_name, xv, yv])
        elif panel.get("x") is not None and panel.get("y") is not None:
            s_name = str(panel.get("name") or panel.get("label") or "Scaling fit")
            for xv, yv in zip(panel["x"], panel["y"]):
                rows.append([s_name, xv, yv])
        return headers, rows, f"Scaling law observations ({x_lbl}, {y_lbl})"

    if kind == "shap_beeswarm" and panel.get("shap_values") is not None:
        shap_raw = panel["shap_values"]
        n_samples = len(shap_raw)
        n_feats = len(shap_raw[0]) if n_samples > 0 else 0
        feat_raw = panel.get("feature_values")
        if feat_raw is None:
            feat_raw = panel.get("features")
        f_names = (
            [str(x) for x in panel["feature_names"]]
            if panel.get("feature_names") is not None
            else [f"F{j + 1}" for j in range(n_feats)]
        )
        s_ids = (
            [str(x) for x in panel["sample_ids"]]
            if panel.get("sample_ids") is not None
            else [f"S{i + 1}" for i in range(n_samples)]
        )
        headers = ["Sample", "Feature", "SHAP_Value", "Feature_Value"]
        rows = []
        for i in range(n_samples):
            sid = s_ids[i] if i < len(s_ids) else f"S{i + 1}"
            for j in range(n_feats):
                fn = f_names[j] if j < len(f_names) else f"F{j + 1}"
                sv = shap_raw[i][j]
                sv = sv.item() if hasattr(sv, "item") else sv
                fv: Any = ""
                if feat_raw is not None and i < len(feat_raw) and j < len(feat_raw[i]):
                    fv_i = feat_raw[i][j]
                    fv = fv_i.item() if hasattr(fv_i, "item") else fv_i
                rows.append([sid, fn, sv, fv])
        return headers, rows, f"SHAP beeswarm values ({n_samples} samples x {n_feats} features)"

    if kind == "shap_waterfall":
        headers = ["Feature", "SHAP_Value", "Feature_Value", "Base_Value"]
        base_raw = panel.get("base_value")
        base_val = (
            base_raw.item()
            if base_raw is not None and hasattr(base_raw, "item")
            else (base_raw if base_raw is not None else "")
        )
        rows = []
        raw_items = panel.get("items")
        if isinstance(raw_items, list) and raw_items and isinstance(raw_items[0], dict):
            for idx, it in enumerate(raw_items):
                fn = str(it.get("feature") or it.get("name") or f"F{idx + 1}")
                sv = it.get("shap_value") if it.get("shap_value") is not None else it.get("value")
                sv = sv.item() if sv is not None and hasattr(sv, "item") else sv
                fv = it.get("feature_value", "")
                fv = fv.item() if fv != "" and fv is not None and hasattr(fv, "item") else fv
                rows.append([fn, sv, fv, base_val])
            return headers, rows, f"SHAP waterfall contributions (base_value={base_val})"
        sv_raw = panel.get("shap_values")
        if sv_raw is None:
            sv_raw = panel.get("contributions")
        if sv_raw is not None:
            n_f = len(sv_raw)
            f_names = (
                [str(x) for x in panel["feature_names"]]
                if panel.get("feature_names") is not None
                else [f"F{j + 1}" for j in range(n_f)]
            )
            fv_raw = panel.get("feature_values")
            for j in range(n_f):
                fn = f_names[j] if j < len(f_names) else f"F{j + 1}"
                sv = sv_raw[j]
                sv = sv.item() if hasattr(sv, "item") else sv
                fv = ""
                if fv_raw is not None and j < len(fv_raw):
                    fv_j = fv_raw[j]
                    fv = fv_j.item() if hasattr(fv_j, "item") else fv_j
                rows.append([fn, sv, fv, base_val])
            return headers, rows, f"SHAP waterfall contributions ({n_f} features, base_value={base_val})"

    if kind == "spatial_tissue":
        coords = panel.get("coords")
        xs_raw = panel.get("x")
        ys_raw = panel.get("y")
        if coords is not None:
            n_pts = len(coords)
            xs = [c[0] for c in coords]
            ys = [c[1] for c in coords]
        elif xs_raw is not None and ys_raw is not None:
            n_pts = min(len(xs_raw), len(ys_raw))
            xs = xs_raw[:n_pts]
            ys = ys_raw[:n_pts]
        else:
            n_pts = 0
            xs, ys = [], []
        if n_pts > 0:
            vals = panel.get("values")
            if vals is None:
                vals = panel.get("expression")
            lbls = panel.get("labels")
            if lbls is None:
                lbls = panel.get("clusters")
            if lbls is None:
                lbls = panel.get("cell_types")
            sids = panel.get("spot_ids")
            if sids is None:
                sids = panel.get("barcodes")
            headers = ["Spot_ID", "X", "Y", "Value", "Label"]
            rows = []
            for i in range(n_pts):
                sid = str(sids[i]) if sids is not None and i < len(sids) else f"Spot_{i + 1}"
                xv = xs[i].item() if hasattr(xs[i], "item") else xs[i]
                yv = ys[i].item() if hasattr(ys[i], "item") else ys[i]
                vv: Any = ""
                if vals is not None and i < len(vals):
                    vv_i = vals[i]
                    vv = vv_i.item() if hasattr(vv_i, "item") else vv_i
                lv = str(lbls[i]) if lbls is not None and i < len(lbls) else ""
                rows.append([sid, xv, yv, vv, lv])
            return headers, rows, f"Spatial tissue coordinates ({n_pts} spots)"

    if kind == "cross_layout":
        cells = panel.get("cells")
        if isinstance(cells, list) and cells and isinstance(cells[0], dict):
            headers = ["Row", "Col", "Label", "Value"]
            rows = []
            for idx, c in enumerate(cells):
                if not isinstance(c, dict):
                    continue
                v = c.get("value", "")
                v = v.item() if v != "" and v is not None and hasattr(v, "item") else v
                rows.append([
                    c.get("row", idx // 2),
                    c.get("col", idx % 2),
                    str(c.get("label") or c.get("title") or c.get("name") or f"Cell_{idx + 1}"),
                    v,
                ])
            return headers, rows, f"Cross-layout cell entries ({len(rows)} cells)"
        raw_mat = panel.get("matrix")
        if raw_mat is not None:
            n_r = len(raw_mat)
            n_c = len(raw_mat[0]) if n_r > 0 else 0
            r_lbls = (
                [str(x) for x in panel["row_labels"]]
                if panel.get("row_labels") is not None
                else [f"R{i + 1}" for i in range(n_r)]
            )
            c_lbls = (
                [str(x) for x in panel["col_labels"]]
                if panel.get("col_labels") is not None
                else [f"C{j + 1}" for j in range(n_c)]
            )
            headers = ["Row"] + c_lbls
            rows = [
                [r_lbls[i] if i < len(r_lbls) else f"R{i + 1}"]
                + [v.item() if hasattr(v, "item") else v for v in raw_mat[i]]
                for i in range(n_r)
            ]
            return headers, rows, f"Cross-layout matrix ({n_r} rows x {n_c} cols)"
        cats = panel.get("categories")
        if cats is None:
            cats = panel.get("labels")
        vals = panel.get("values")
        if cats is not None and vals is not None:
            n_i = min(len(cats), len(vals))
            headers = ["Label", "Value"]
            rows = [
                [str(cats[i]), vals[i].item() if hasattr(vals[i], "item") else vals[i]]
                for i in range(n_i)
            ]
            return headers, rows, f"Cross-layout summary values ({n_i} entries)"
    groups = panel.get("groups") or panel.get("raw_groups")

    if isinstance(groups, list) and groups and isinstance(groups[0], dict):
        has_replicates = any(isinstance(g, dict) and g.get("replicates") for g in groups)
        has_rep_ids = any(
            isinstance(g, dict) and g.get("values") is not None and g.get("replicate_ids") is not None
            for g in groups
        )
        if kind == "superplot" or has_replicates or has_rep_ids:
            headers = ["Group", "Replicate", "Value"]
            rows: list[list[Any]] = []
            for gi, grp in enumerate(groups):
                if not isinstance(grp, dict):
                    continue
                g_label = str(grp.get("label") or grp.get("name") or f"Group {gi + 1}")
                if grp.get("replicates"):
                    for ri, rep in enumerate(grp["replicates"]):
                        if not isinstance(rep, dict):
                            continue
                        r_label = str(rep.get("label") or rep.get("id") or rep.get("name") or f"Rep {ri + 1}")
                        for val in (rep.get("values") or []):
                            rows.append([g_label, r_label, val])
                elif grp.get("values") is not None and grp.get("replicate_ids") is not None:
                    for val, rid in zip(grp.get("values") or [], grp.get("replicate_ids") or []):
                        rows.append([g_label, str(rid), val])
            return headers, rows, "Long-format raw observations by biological replicate (Group, Replicate, Value)"

        if any(isinstance(g, dict) and g.get("values") is not None for g in groups):
            headers = ["Group", "Observation_Index", "Value"]
            rows = []
            for gi, grp in enumerate(groups):
                if not isinstance(grp, dict):
                    continue
                g_label = str(grp.get("label") or grp.get("name") or f"Group {gi + 1}")
                for oi, val in enumerate(grp.get("values") or [], start=1):
                    rows.append([g_label, oi, val])
            return headers, rows, "Long-format observations by group (Group, Observation_Index, Value)"

    series = panel.get("series")
    if isinstance(series, list) and series:
        x_shared = panel.get("x") or panel.get("categories") or panel.get("labels")
        has_err = any(isinstance(s, dict) and s.get("yerr") is not None for s in series)
        headers = ["Series", "X", "Y"] + (["Error"] if has_err else [])
        rows = []
        for si, s in enumerate(series):
            if not isinstance(s, dict):
                continue
            s_name = str(s.get("name") or s.get("label") or f"Series {si + 1}")
            ys = list(s.get("y") or s.get("values") or [])
            xs = list(s.get("x") if s.get("x") is not None else (x_shared or range(1, len(ys) + 1)))
            errs = list(s.get("yerr") or []) if has_err else []
            for idx, y_val in enumerate(ys):
                x_val = xs[idx] if idx < len(xs) else idx + 1
                row = [s_name, x_val, y_val]
                if has_err:
                    row.append(errs[idx] if idx < len(errs) else "")
                rows.append(row)
        return headers, rows, f"Series data ({', '.join(headers)})"

    if panel.get("x") is not None and panel.get("y") is not None:
        xs = list(panel.get("x") or [])
        ys = list(panel.get("y") or [])
        headers = [
            str(panel.get("xlabel") or "X"),
            str(panel.get("ylabel") or "Y"),
        ]
        rows = [[x, y] for x, y in zip(xs, ys)]
        return headers, rows, f"Paired coordinates ({headers[0]}, {headers[1]})"

    for key in ("studies", "patients", "records", "data"):
        val = panel.get(key)
        if isinstance(val, list) and val and isinstance(val[0], dict):
            cols: list[str] = []
            for item in val:
                if isinstance(item, dict):
                    for k in item.keys():
                        if str(k) not in cols:
                            cols.append(str(k))
            rows = [
                [
                    json.dumps(item.get(c), ensure_ascii=False)
                    if isinstance(item.get(c), (dict, list))
                    else item.get(c)
                    for c in cols
                ]
                for item in val
                if isinstance(item, dict)
            ]
            return cols, rows, f"Structured records from '{key}'"

    return (
        ["Key", "Value"],
        [
            [str(k), json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v]
            for k, v in panel.items()
        ],
        "Panel specification key-value export",
    )


def _autofit_openpyxl_sheet(ws, *, min_width: int = 10, max_width: int = 48) -> None:
    """按单元格内容自适应 openpyxl 列宽并保证网格清晰。"""
    from openpyxl.utils import get_column_letter

    for col_idx in range(1, ws.max_column + 1):
        max_len = min_width
        for row_idx in range(1, ws.max_row + 1):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is None:
                continue
            s = str(val)
            est = sum(1.8 if ord(ch) > 127 else 1.0 for ch in s)
            if est > max_len:
                max_len = est
        ws.column_dimensions[get_column_letter(col_idx)].width = min(
            max_width, max(min_width, int(round(max_len)) + 3)
        )


def export_source_data_xlsx(spec: dict[str, Any], out_xlsx: str | Path) -> dict[str, Any]:
    """按 Nature Portfolio Source Data 官方规范一键同源导出 .xlsx 工作簿。

    包含 README 首页（图题、面板索引、变量说明）及逐面板独立工作表（如 Panel_a / Panel_b）。
    """
    from datetime import datetime, timezone
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    out_path = Path(out_xlsx)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    wb = openpyxl.Workbook()
    ws_readme = wb.active
    ws_readme.title = "README"

    header_fill = PatternFill(start_color="EEF2F6", end_color="EEF2F6", fill_type="solid")
    header_font = Font(bold=True, color="1E242B", size=10)
    title_font = Font(bold=True, color="1E242B", size=13)
    thin_side = Side(border_style="thin", color="CBD5E1")
    header_border = Border(bottom=thin_side)

    panels = spec.get("panels") or [spec]
    fig_title = str(spec.get("suptitle") or spec.get("title") or "Figure Source Data")
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")

    ws_readme.append(["Nature Portfolio Source Data"])
    ws_readme.cell(row=1, column=1).font = title_font
    ws_readme.append(["Figure Title", fig_title])
    ws_readme.append(["Total Panels", len(panels)])
    ws_readme.append(["Generated At", generated_at])
    ws_readme.append(["Notes", "Raw underlying data exported directly from figure specification for reproducibility."])
    ws_readme.append([])

    index_headers = ["Sheet", "Panel Tag", "Type", "Title", "Rows", "Variables / Description"]
    ws_readme.append(index_headers)
    idx_header_row = ws_readme.max_row
    for col_i in range(1, len(index_headers) + 1):
        cell = ws_readme.cell(row=idx_header_row, column=col_i)
        cell.font = header_font
        cell.fill = header_fill
        cell.border = header_border
        cell.alignment = Alignment(vertical="center")

    used_names: set[str] = {"README"}
    sheet_names: list[str] = ["README"]

    for idx, panel in enumerate(panels):
        raw_tag = panel.get("panel_tag")
        tag = str(raw_tag).strip() if raw_tag else chr(ord("a") + idx)
        sheet_name = _sanitize_sheet_name(f"Panel_{tag}", used_names)
        sheet_names.append(sheet_name)

        ws = wb.create_sheet(title=sheet_name)
        headers, rows, var_note = _extract_panel_source_rows(panel)
        ws.append(headers)
        for col_i in range(1, len(headers) + 1):
            c = ws.cell(row=1, column=col_i)
            c.font = header_font
            c.fill = header_fill
            c.border = header_border
            c.alignment = Alignment(vertical="center")
        for r in rows:
            ws.append(r)
        ws.freeze_panes = "A2"
        ws.views.sheetView[0].showGridLines = True
        _autofit_openpyxl_sheet(ws)

        ws_readme.append([
            sheet_name,
            tag,
            str(panel.get("type", "line")),
            str(panel.get("title", "")),
            len(rows),
            var_note,
        ])

    ws_readme.views.sheetView[0].showGridLines = True
    _autofit_openpyxl_sheet(ws_readme, min_width=12, max_width=64)

    wb.save(out_path)
    return {
        "ok": True,
        "path": str(out_path),
        "sheets": sheet_names,
        "panels": len(panels),
    }


def render_figure(
    spec: dict[str, Any],
    out_base: Path,
    *,
    formats: tuple[str, ...] = ("png", "svg"),
    dpi: int = 300,
    palette_name: str | None = None,
    audit_layout: bool = True,
    auto_heal_layout: bool = True,
    strict_layout: bool = False,
    sarif_out: Path | None = None,
    source_data_out: str | Path | None = None,
) -> dict[str, Any]:
    """根据结构化 JSON 规范渲染单图或多子图科研图表/矢量流程图，导出高分辨率 PNG/SVG/PDF。"""
    _prep_fn = getattr(_spec_schema, "prepare_runtime_spec", None)
    spec_aliases: list[dict[str, str]] = []
    spec_warnings: list[str] = []
    if callable(_prep_fn):
        _prep_res = _prep_fn("figure", spec)
        if isinstance(_prep_res, tuple) and len(_prep_res) == 3:
            spec, spec_aliases, spec_warnings = _prep_res
        elif isinstance(_prep_res, dict):
            spec = _prep_res
    else:
        _norm_res = _spec_schema.normalize_and_validate_spec("figure", spec, strict=False)
        _norm_spec = _norm_res.get("normalized") if isinstance(_norm_res, dict) else None
        if isinstance(_norm_spec, dict):
            merged = dict(spec)
            merged.update(_norm_spec)
            spec = merged
            spec_aliases = list(_norm_res.get("aliases_applied") or [])
            spec_warnings = list(_norm_res.get("warnings") or [])
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None
    plt = _configure_matplotlib(theme)

    panels = spec.get("panels") or [spec]
    n_panels = len(panels)
    raw_ncols = spec.get("ncols")
    ncols = max(1, int(raw_ncols)) if raw_ncols is not None else (2 if n_panels >= 2 else 1)
    nrows = (n_panels + ncols - 1) // ncols
    figsize = spec.get("figsize") or (5.2 * ncols, 4.0 * nrows)
    fig = plt.figure(figsize=figsize)
    colors = colorblind_safe_series(8, accent_hex=theme["accent"])

    stats_results: list[dict[str, Any]] = []
    all_brackets: list[dict[str, Any]] = []
    panel_ylims: list[list[float]] = []
    panel_titles: list[str] = []
    diagram_nodes: list[dict[str, Any]] = []
    diagram_layouts: list[dict[str, Any]] = []

    try:
        for idx, panel in enumerate(panels):
            is_polar = str(panel.get("type", "line")).lower() == "radar"
            ax = fig.add_subplot(nrows, ncols, idx + 1, polar=is_polar)
            panel_draw = dict(panel)
            if n_panels > 1 and panel_draw.get("title"):
                panel_draw["title"] = _strip_panel_prefix(str(panel_draw["title"]))
            meta = _draw_panel(ax, panel_draw, colors, theme)
            panel_titles.append(ax.get_title(loc="left") or ax.get_title())
            if meta.get("stats") is not None:
                stats_results.append(meta["stats"])
            if meta.get("brackets"):
                all_brackets.extend(meta["brackets"])
            if meta.get("diagram_nodes") is not None:
                diagram_nodes.append(meta["diagram_nodes"])
            if meta.get("diagram_layout") is not None:
                diagram_layouts.append(meta["diagram_layout"])
            if not is_polar:
                y0, y1 = ax.get_ylim()
                panel_ylims.append([float(y0), float(y1)])
            if n_panels > 1:
                raw_tag = panel.get("panel_tag")
                tag = str(raw_tag) if raw_tag else chr(ord("a") + idx)
                tag_x = -0.14 if is_polar else -0.09
                tag_y = 1.12 if is_polar else 1.08
                ax.text(
                    tag_x,
                    tag_y,
                    tag,
                    transform=ax.transAxes,
                    fontsize=11,
                    fontweight="bold",
                    ha="right" if not is_polar else "left",
                    va="bottom",
                    color=theme["ink"],
                )

        if spec.get("suptitle"):
            fig.suptitle(figure_advanced.sanitize_mpl_text(spec["suptitle"]), fontsize=13, fontweight="bold", y=0.99)
        fig.tight_layout(rect=(0, 0, 1, 0.93 if spec.get("suptitle") else 0.98))

        layout_audit: dict[str, Any] | None = None
        if audit_layout:
            layout_audit = _figure_audit.audit_figure_layout(fig, palette_colors=colors)
            if auto_heal_layout and (
                layout_audit.get("overlap_pairs", 0) > 0
                or layout_audit.get("clipped_count", 0) > 0
            ):
                layout_audit = _figure_audit.auto_heal_figure_layout(
                    fig,
                    initial_audit=layout_audit,
                    palette_colors=colors,
                )

        out_base.parent.mkdir(parents=True, exist_ok=True)
        outputs: dict[str, str] = {}
        for fmt in formats:
            fmt_clean = fmt.strip().lower().lstrip(".")
            target = out_base.with_suffix(f".{fmt_clean}")
            save_kwargs: dict[str, Any] = {"bbox_inches": "tight", "pad_inches": 0.14}
            if fmt_clean in ("png", "jpg", "jpeg", "tiff"):
                save_kwargs["dpi"] = dpi
            fig.savefig(target, **save_kwargs)
            outputs[fmt_clean] = str(target)
    finally:
        plt.close(fig)
    return {
        "ok": (
            False
            if (strict_layout and layout_audit is not None and not layout_audit.get("ok", True))
            else True
        ),
        "palette": pal_name,
        "dpi": dpi,
        "panels": n_panels,
        "outputs": outputs,
        "stats_results": stats_results,
        "brackets": all_brackets,
        "panel_ylims": panel_ylims,
        "panel_titles": panel_titles,
        "diagram_nodes": diagram_nodes,
        "diagram_layouts": diagram_layouts,
        **(
            {"source_data": export_source_data_xlsx(spec, source_data_out)["path"]}
            if source_data_out is not None
            else {}
        ),
        **({"spec_aliases": spec_aliases} if spec_aliases else {}),
        **({"spec_warnings": spec_warnings} if spec_warnings else {}),
        **({"layout_audit": layout_audit} if layout_audit is not None else {}),
        **(
            {
                "sarif": str(
                    _figure_audit.export_figure_audit_sarif(
                        layout_audit,
                        sarif_out,
                        artifact_uri=str(outputs.get("png") or next(iter(outputs.values()), out_base)),
                    )
                )
            }
            if (layout_audit is not None and sarif_out is not None)
            else {}
        ),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 出版级科研图表与矢量流程图生成工具（300/600 DPI PNG + 矢量 SVG/PDF）")
    parser.add_argument("spec", nargs="?", type=Path, help="图表数据与配置 JSON 文件路径")
    parser.add_argument("--out", type=Path, required=True, help="输出文件基路径（不含或含扩展名均可）")
    parser.add_argument("--formats", default="png,svg", help="逗号分隔格式：png,svg,pdf")
    parser.add_argument("--dpi", type=int, default=300, help="位图分辨率，默认 300，印刷期刊可用 600")
    parser.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()), help="覆盖色板名")
    parser.add_argument("--csv", type=Path, help="长表 CSV 数据文件路径（免手写 JSON 自动统计出图）")
    parser.add_argument("--group-col", type=str, help="CSV 分组列名")
    parser.add_argument("--value-col", type=str, help="CSV 数值列名")
    parser.add_argument("--chart-type", default="box", choices=["bar", "box", "violin", "raincloud"], help="CSV 自动出图类型（默认 box）")
    parser.add_argument("--stats-method", default="auto", help="统计检验方法（默认 auto）")
    parser.add_argument("--stats-pairs", default="all", help="统计配对模式（all / vs_control / JSON 列表）")
    parser.add_argument("--stats-correction", default="holm", help="多重比较校正（默认 holm）")
    parser.add_argument("--label-format", default="stars", choices=["stars", "p", "stars+p"], help="显著性标签格式")
    parser.add_argument("--error-bar", default="sd", choices=["sd", "sem", "ci95", "none"], help="柱状图误差棒类型")
    parser.add_argument("--show-points", action="store_true", help="叠加原始散点（确定性抖动）")
    parser.add_argument("--title", default="", help="图表标题")
    parser.add_argument("--xlabel", default="", help="X 轴标签（默认空，不裸贴英文 CSV 列名）")
    parser.add_argument("--ylabel", default="", help="Y 轴标签")
    parser.add_argument("--stats-out", type=Path, help="可选：将统计检验 JSON 结果落盘至指定路径")
    parser.add_argument("--no-audit-layout", action="store_true", help="跳过像素包围盒布局自检")
    parser.add_argument("--no-auto-heal", action="store_true", help="禁用布局碰撞与裁切自动避让自愈")
    parser.add_argument("--strict-layout", action="store_true", help="严格布局门禁：存在 error 级排版问题时返回 ok=false")
    parser.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 布局审计日志路径")
    parser.add_argument("--source-data", type=Path, default=None, help="可选：同步导出 Nature Portfolio Source Data .xlsx 路径")
    args = parser.parse_args(argv)

    if args.csv:
        if not args.group_col or not args.value_col:
            parser.error("使用 --csv 时必须同时指定 --group-col 与 --value-col")
        loaded_groups = stats_engine.load_groups_from_csv(
            args.csv,
            group_col=args.group_col,
            value_col=args.value_col,
        )
        pairs_val: Any = args.stats_pairs
        if isinstance(pairs_val, str) and pairs_val.strip().startswith("["):
            pairs_val = json.loads(pairs_val)
        panel: dict[str, Any] = {
            "type": args.chart_type,
            "title": args.title,
            "xlabel": args.xlabel,
            "ylabel": args.ylabel or args.value_col,
            "show_points": True if args.chart_type == "raincloud" else bool(args.show_points),
            "stats": {
                "method": args.stats_method,
                "pairs": pairs_val,
                "correction": args.stats_correction,
                "label_format": args.label_format,
            },
        }
        if args.chart_type == "bar":
            panel["raw_groups"] = loaded_groups
            panel["error_bar"] = args.error_bar
        else:
            panel["groups"] = loaded_groups
        spec = panel
    elif args.spec:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
    else:
        parser.error("必须提供 spec JSON 文件或 --csv 数据文件")

    formats = tuple(f.strip() for f in args.formats.split(",") if f.strip())
    result = render_figure(
        spec,
        args.out,
        formats=formats,
        dpi=args.dpi,
        palette_name=args.palette,
        audit_layout=not args.no_audit_layout,
        auto_heal_layout=not args.no_auto_heal,
        strict_layout=args.strict_layout,
        sarif_out=args.sarif,
        source_data_out=args.source_data,
    )
    if args.stats_out and result.get("stats_results"):
        args.stats_out.parent.mkdir(parents=True, exist_ok=True)
        payload = result["stats_results"][0] if len(result["stats_results"]) == 1 else result["stats_results"]
        args.stats_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
