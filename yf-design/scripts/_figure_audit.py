"""yf-design v5.40.0 顶刊科研图像素包围盒级布局自检与自动避让自愈引擎。

纯 Matplotlib + 标准库实现，零新增第三方依赖：
- audit_figure_layout: 检测文本重叠 (FIG001)、画布裁切 (FIG002)、过小字号 (FIG003) 与红绿色盲色板冲突 (FIG004)；
- auto_heal_figure_layout: 针对 X 轴刻度碰撞与边缘裁切自动旋转避让、微调边距与字号并复检；
- export_figure_audit_sarif: 复用 _diagnostics.py 导出标准 OASIS SARIF 2.1.0。
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import re
import _common
import _diagnostics

try:
    import palette as _palette
except Exception:  # pragma: no cover - 可选复用 palette CVD 仿真
    _palette = None

_CRITICAL_OVERLAP_ROLES = frozenset({"xtick", "ytick", "annotation", "legend"})


def _box_intersection_area(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """计算两个轴对齐像素包围盒 (x0, y0, x1, y1) 的交集面积。"""
    ix0 = max(a[0], b[0])
    iy0 = max(a[1], b[1])
    ix1 = min(a[2], b[2])
    iy1 = min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    return (ix1 - ix0) * (iy1 - iy0)


def _polygon_area(poly: list[tuple[float, float]]) -> float:
    """鞋带公式计算简单多边形面积。"""
    n = len(poly)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def _clip_polygon_halfplane(
    subject: list[tuple[float, float]],
    edge_start: tuple[float, float],
    edge_end: tuple[float, float],
) -> list[tuple[float, float]]:
    """Sutherland-Hodgman 单条半平面裁剪（保留左侧逆时针内域）。"""
    if not subject:
        return []
    ex = edge_end[0] - edge_start[0]
    ey = edge_end[1] - edge_start[1]

    def _inside(pt: tuple[float, float]) -> bool:
        return ex * (pt[1] - edge_start[1]) - ey * (pt[0] - edge_start[0]) >= -1e-9

    def _intersect(
        p1: tuple[float, float],
        p2: tuple[float, float],
    ) -> tuple[float, float]:
        dx = p2[0] - p1[0]
        dy = p2[1] - p1[1]
        denom = ex * dy - ey * dx
        if abs(denom) < 1e-12:
            return p2
        t = ((edge_start[0] - p1[0]) * (-ey) - (edge_start[1] - p1[1]) * (-ex)) / denom
        return (p1[0] + t * dx, p1[1] + t * dy)

    out: list[tuple[float, float]] = []
    prev = subject[-1]
    prev_in = _inside(prev)
    for curr in subject:
        curr_in = _inside(curr)
        if curr_in:
            if not prev_in:
                out.append(_intersect(prev, curr))
            out.append(curr)
        elif prev_in:
            out.append(_intersect(prev, curr))
        prev = curr
        prev_in = curr_in
    return out


def _polygon_intersection_area(
    poly_a: list[tuple[float, float]],
    poly_b: list[tuple[float, float]],
) -> float:
    """计算两个逆时针凸四边形的交集面积。"""
    clipped = list(poly_a)
    nb = len(poly_b)
    for i in range(nb):
        clipped = _clip_polygon_halfplane(clipped, poly_b[i], poly_b[(i + 1) % nb])
        if not clipped:
            return 0.0
    return _polygon_area(clipped)


def _oriented_text_polygon(text_obj: Any, renderer: Any, bbox: Any) -> list[tuple[float, float]] | None:
    """为倾斜文本构造近似精确的逆时针旋转像素包围矩形，避免 35°/45° 旋转刻度误报。"""
    rot = float(text_obj.get_rotation() or 0.0) % 180.0
    if rot < 2.0 or rot > 178.0 or abs(rot - 90.0) < 2.0:
        return None
    try:
        raw_text = str(text_obj.get_text() or "")
        w, h, _ = renderer.get_text_width_height_descent(
            raw_text, text_obj.get_fontproperties(), ismath=False
        )
        if w <= 0.5 or h <= 0.5:
            return None
        rad = math.radians(rot)
        ca, sa = math.cos(rad), math.sin(rad)
        cx = 0.5 * (bbox.x0 + bbox.x1)
        cy = 0.5 * (bbox.y0 + bbox.y1)
        hw, hh = 0.5 * w, 0.5 * h
        local_corners = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
        return [
            (cx + lx * ca - ly * sa, cy + lx * sa + ly * ca)
            for lx, ly in local_corners
        ]
    except Exception:
        return None


def _text_overlap_ratio(rec_a: dict[str, Any], rec_b: dict[str, Any]) -> float:
    """计算两条文本记录的像素交集面积 / min(area_a, area_b)。"""
    a = rec_a["bbox"]
    b = rec_b["bbox"]
    if _box_intersection_area(a, b) <= 0.0:
        return 0.0
    poly_a = rec_a.get("poly")
    poly_b = rec_b.get("poly")
    if poly_a is not None or poly_b is not None:
        pa = poly_a or [(a[0], a[1]), (a[2], a[1]), (a[2], a[3]), (a[0], a[3])]
        pb = poly_b or [(b[0], b[1]), (b[2], b[1]), (b[2], b[3]), (b[0], b[3])]
        inter = _polygon_intersection_area(pa, pb)
        area_a = _polygon_area(pa)
        area_b = _polygon_area(pb)
    else:
        inter = _box_intersection_area(a, b)
        area_a = (a[2] - a[0]) * (a[3] - a[1])
        area_b = (b[2] - b[0]) * (b[3] - b[1])
    denom = min(area_a, area_b)
    if denom <= 1e-6:
        return 0.0
    return inter / denom


def _is_text_collectible(t: Any) -> bool:
    if t is None:
        return False
    try:
        if not t.get_visible():
            return False
        alpha = t.get_alpha()
        if alpha is not None and float(alpha) <= 0.0:
            return False
        if not str(t.get_text() or "").strip():
            return False
    except Exception:
        return False
    return True


def _text_only_window_extent(t: Any, renderer: Any) -> Any:
    """获取纯文本的渲染像素包围盒；对 Annotation 跳过 arrow_patch 矩形避免把引线误判为文字重叠。"""
    try:
        from matplotlib.text import Annotation, Text

        if isinstance(t, Annotation):
            return Text.get_window_extent(t, renderer=renderer)
    except Exception:
        pass
    return t.get_window_extent(renderer=renderer)


def _collect_visible_texts(fig: Any, renderer: Any) -> list[dict[str, Any]]:
    """收集图中所有可见且非空的 Text 对象及其像素包围盒与角色信息。"""
    seen_ids: set[int] = set()
    records: list[dict[str, Any]] = []

    def _add(t: Any, role: str, axes_index: int | None) -> None:
        if not _is_text_collectible(t):
            return
        tid = id(t)
        if tid in seen_ids:
            return
        try:
            bbox = _text_only_window_extent(t, renderer)
        except Exception:
            return
        if bbox is None:
            return
        coords = (float(bbox.x0), float(bbox.y0), float(bbox.x1), float(bbox.y1))
        if not all(math.isfinite(v) for v in coords):
            return
        w = coords[2] - coords[0]
        h = coords[3] - coords[1]
        if w <= 0.5 or h <= 0.5:
            return
        seen_ids.add(tid)
        records.append({
            "obj": t,
            "role": role,
            "axes_index": axes_index,
            "text": str(t.get_text()).strip(),
            "bbox": coords,
            "poly": _oriented_text_polygon(t, renderer, bbox),
            "fontsize": float(t.get_fontsize() or 0.0),
        })

    suptitle_obj = getattr(fig, "_suptitle", None)
    for t in getattr(fig, "texts", []):
        role = "title" if t is suptitle_obj else "annotation"
        _add(t, role, None)

    for leg in getattr(fig, "legends", []):
        if leg is not None and leg.get_visible():
            _add(leg.get_title(), "legend", None)
            for t in leg.get_texts():
                _add(t, "legend", None)

    for ax_idx, ax in enumerate(getattr(fig, "axes", [])):
        for attr in ("title", "_left_title", "_right_title"):
            _add(getattr(ax, attr, None), "title", ax_idx)
        if getattr(ax, "xaxis", None) is not None:
            _add(ax.xaxis.label, "label", ax_idx)
        if getattr(ax, "yaxis", None) is not None:
            _add(ax.yaxis.label, "label", ax_idx)
        try:
            for t in ax.get_xticklabels():
                _add(t, "xtick", ax_idx)
        except Exception:
            pass
        try:
            for t in ax.get_yticklabels():
                _add(t, "ytick", ax_idx)
        except Exception:
            pass
        for t in getattr(ax, "texts", []):
            _add(t, "annotation", ax_idx)
        try:
            leg = ax.get_legend()
            if leg is not None and leg.get_visible():
                _add(leg.get_title(), "legend", ax_idx)
                for t in leg.get_texts():
                    _add(t, "legend", ax_idx)
        except Exception:
            pass

    return records


def _check_cvd_palette(palette_colors: list[str] | None) -> list[dict[str, Any]]:
    """检查相邻系列色在红绿色盲 (deuteranopia) 模拟下是否过于接近。"""
    if not palette_colors or len(palette_colors) < 2:
        return []
    issues: list[dict[str, Any]] = []
    for idx in range(len(palette_colors) - 1):
        c1 = str(palette_colors[idx]).strip()
        c2 = str(palette_colors[idx + 1]).strip()
        if not c1 or not c2:
            continue
        if _palette is not None and hasattr(_palette, "simulate_cvd"):
            s1 = _palette.simulate_cvd(c1, "deuteranopia")
            s2 = _palette.simulate_cvd(c2, "deuteranopia")
            if hasattr(_palette, "delta_e_lab"):
                dist = float(_palette.delta_e_lab(s1, s2))
                metric = "ΔE76"
                too_close = dist < 10.0
            else:
                r1, g1, b1 = _palette.parse_hex(s1)
                r2, g2, b2 = _palette.parse_hex(s2)
                dist = math.sqrt((r1 - r2) ** 2 + (g1 - g2) ** 2 + (b1 - b2) ** 2)
                metric = "RGB"
                too_close = dist < 28.0
        else:
            continue
        if too_close:
            detail = f"相邻系列色 {c1} 与 {c2} 在绿色盲模拟下 ({s1}, {s2}) {metric}={dist:.2f} 过近"
            issues.append({
                "code": "FIG004-CVD-PALETTE",
                "severity": "warn",
                "title": "相邻系列色红绿色盲区分度偏低",
                "detail": detail,
                "message": f"[FIG004-CVD-PALETTE] {detail}",
                "fix": "建议改用 Okabe-Ito 色盲友好色板或拉开相邻系列明度差。",
                "color_pair": [c1, c2],
                "simulated_pair": [s1, s2],
                "distance": round(dist, 2),
                "metric": metric,
            })
    return issues


def audit_figure_layout(
    fig: Any,
    *,
    min_font_pt: float = 5.5,
    overlap_ratio_threshold: float = 0.12,
    clip_margin_px: float = 2.0,
    palette_colors: list[str] | None = None,
) -> dict[str, Any]:
    """对 Matplotlib Figure 执行像素包围盒级排版自检。"""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_bbox = fig.bbox
    records = _collect_visible_texts(fig, renderer)

    issues: list[dict[str, Any]] = []
    overlap_pairs = 0
    clipped_count = 0
    tiny_font_count = 0

    n_rec = len(records)
    for i in range(n_rec):
        rec_a = records[i]
        for j in range(i + 1, n_rec):
            rec_b = records[j]
            ratio = _text_overlap_ratio(rec_a, rec_b)
            if ratio >= overlap_ratio_threshold:
                overlap_pairs += 1
                ra, rb = rec_a["role"], rec_b["role"]
                is_critical = (
                    (ra in _CRITICAL_OVERLAP_ROLES and rb in _CRITICAL_OVERLAP_ROLES)
                    or (
                        (ra in _CRITICAL_OVERLAP_ROLES or rb in _CRITICAL_OVERLAP_ROLES)
                        and ratio >= 0.25
                    )
                )
                severity = "error" if is_critical else "warn"
                detail = (
                    f"{ra}({rec_a['text']!r}) 与 {rb}({rec_b['text']!r}) "
                    f"重叠比例 {ratio:.2%}"
                )
                issues.append({
                    "code": "FIG001-TEXT-OVERLAP",
                    "severity": severity,
                    "title": "文本像素包围盒重叠",
                    "detail": detail,
                    "message": f"[FIG001-TEXT-OVERLAP] {detail}",
                    "fix": "尝试旋转刻度标签、增大子图边距或调整注释位置。",
                    "role_pair": [ra, rb],
                    "axes_pair": [rec_a["axes_index"], rec_b["axes_index"]],
                    "overlap_ratio": round(ratio, 4),
                    "texts": [rec_a["text"], rec_b["text"]],
                })

    fx0, fy0, fx1, fy1 = float(fig_bbox.x0), float(fig_bbox.y0), float(fig_bbox.x1), float(fig_bbox.y1)
    for rec in records:
        bx0, by0, bx1, by1 = rec["bbox"]
        overflow = max(fx0 - bx0, fy0 - by0, bx1 - fx1, by1 - fy1, 0.0)
        if overflow > clip_margin_px:
            clipped_count += 1
            severity = "error" if overflow > 10.0 else "warn"
            detail = f"{rec['role']}({rec['text']!r}) 超出画布边界 {overflow:.1f}px"
            issues.append({
                "code": "FIG002-TEXT-CLIPPED",
                "severity": severity,
                "title": "文本超出画布边界被裁切",
                "detail": detail,
                "message": f"[FIG002-TEXT-CLIPPED] {detail}",
                "fix": "增大画布边距（subplots_adjust / tight_layout）或缩短长标签。",
                "role": rec["role"],
                "axes_index": rec["axes_index"],
                "overflow_px": round(overflow, 2),
                "text": rec["text"],
            })

        fs = rec["fontsize"]
        if fs > 0.0 and fs < float(min_font_pt):
            tiny_font_count += 1
            detail = (
                f"{rec['role']}({rec['text']!r}) 字号 {fs:.2f}pt 低于下限 {float(min_font_pt):.2f}pt"
            )
            issues.append({
                "code": "FIG003-TINY-FONT",
                "severity": "warn",
                "title": "文本字号过小",
                "detail": detail,
                "message": f"[FIG003-TINY-FONT] {detail}",
                "fix": f"将字号提升至 >= {float(min_font_pt):.1f}pt 以保证期刊印刷可读性。",
                "role": rec["role"],
                "axes_index": rec["axes_index"],
                "fontsize_pt": round(fs, 2),
                "min_font_pt": float(min_font_pt),
                "text": rec["text"],
            })

    issues.extend(_check_cvd_palette(palette_colors))

    error_count = sum(1 for item in issues if item.get("severity") == "error")
    warning_count = sum(1 for item in issues if item.get("severity") != "error")
    return {
        "ok": error_count == 0,
        "error_count": error_count,
        "warning_count": warning_count,
        "text_count": n_rec,
        "overlap_pairs": overlap_pairs,
        "clipped_count": clipped_count,
        "tiny_font_count": tiny_font_count,
        "issues": issues,
    }


def _affected_xtick_axes(audit: dict[str, Any]) -> set[int]:
    indices: set[int] = set()
    for item in audit.get("issues", []):
        if item.get("code") != "FIG001-TEXT-OVERLAP":
            continue
        roles = item.get("role_pair") or []
        if "xtick" not in roles:
            continue
        for ax_idx in item.get("axes_pair") or []:
            if isinstance(ax_idx, int):
                indices.add(ax_idx)
    return indices


def _apply_safe_layout_adjust(fig: Any, *, bottom_floor: float | None = None, margin_pad: float = 0.0) -> None:
    """安全调整子图边距，避免 tight_layout 警告或反转边界崩溃。"""
    try:
        fig.tight_layout(rect=(0, 0, 1, 0.94 if getattr(fig, "_suptitle", None) else 0.98))
    except Exception:
        pass
    try:
        sp = fig.subplotpars
        left = float(sp.left) + margin_pad
        right = float(sp.right) - margin_pad
        bottom = float(sp.bottom) + margin_pad
        top = float(sp.top) - margin_pad
        if bottom_floor is not None:
            bottom = max(bottom, bottom_floor)
        left = max(0.05, min(0.35, left))
        right = min(0.98, max(left + 0.35, right))
        bottom = max(0.05, min(0.45, bottom))
        top = min(0.97, max(bottom + 0.30, top))
        fig.subplots_adjust(left=left, right=right, bottom=bottom, top=top)
    except Exception:
        pass


_GOLDEN_ANGLE = math.pi * (3.0 - math.sqrt(5.0))


def _has_annotation_overlaps(audit: dict[str, Any]) -> bool:
    """判断审计结果中是否存在 annotation/text 级别的 FIG001 重叠。"""
    for item in audit.get("issues", []):
        if item.get("code") != "FIG001-TEXT-OVERLAP":
            continue
        roles = item.get("role_pair") or []
        if "annotation" in roles:
            return True
    return False


def _collect_data_points_px(ax: Any) -> list[tuple[float, float]]:
    """从 Axes 的 PathCollection (scatter) 与 Line2D 采集数据点像素坐标作为排斥源。"""
    pts: list[tuple[float, float]] = []
    for col in getattr(ax, "collections", []):
        try:
            offsets = col.get_offsets()
            if offsets is None or len(offsets) == 0:
                continue
            trans = col.get_offset_transform()
            if trans is None:
                trans = ax.transData
            px_arr = trans.transform(offsets)
            for row in px_arr:
                x, y = float(row[0]), float(row[1])
                if math.isfinite(x) and math.isfinite(y):
                    pts.append((x, y))
        except Exception:
            continue
    for line in getattr(ax, "lines", []):
        try:
            xy = line.get_xydata()
            if xy is None or len(xy) == 0:
                continue
            px_arr = line.get_transform().transform(xy)
            for row in px_arr:
                x, y = float(row[0]), float(row[1])
                if math.isfinite(x) and math.isfinite(y):
                    pts.append((x, y))
        except Exception:
            continue
    return pts


def _count_padded_overlaps(
    items: list[dict[str, Any]],
    pad_px: float,
) -> int:
    """统计像素包围盒四周扩 pad_px 后的重叠对数。"""
    n = len(items)
    overlaps = 0
    for i in range(n):
        ai = items[i]
        ax0 = ai["cx"] - ai["hw"] - pad_px
        ay0 = ai["cy"] - ai["hh"] - pad_px
        ax1 = ai["cx"] + ai["hw"] + pad_px
        ay1 = ai["cy"] + ai["hh"] + pad_px
        for j in range(i + 1, n):
            aj = items[j]
            bx0 = aj["cx"] - aj["hw"] - pad_px
            by0 = aj["cy"] - aj["hh"] - pad_px
            bx1 = aj["cx"] + aj["hw"] + pad_px
            by1 = aj["cy"] + aj["hh"] + pad_px
            if min(ax1, bx1) > max(ax0, bx0) and min(ay1, by1) > max(ay0, by0):
                overlaps += 1
    return overlaps


_CVD_SAFE_CANDIDATES: tuple[str, ...] = (
    "#0072B2",
    "#E69F00",
    "#009E73",
    "#CC79A7",
    "#56B4E9",
    "#D55E00",
    "#F0E442",
    "#332288",
    "#88CCEE",
    "#44AA99",
    "#117733",
    "#999933",
    "#000000",
)


def _cvd_pair_distance(c1: str, c2: str) -> float | None:
    """计算两色在绿色盲 (deuteranopia) 仿真下的 ΔE76 距离。"""
    if _palette is None or not hasattr(_palette, "simulate_cvd") or not hasattr(_palette, "delta_e_lab"):
        return None
    s1 = _palette.simulate_cvd(c1, "deuteranopia")
    s2 = _palette.simulate_cvd(c2, "deuteranopia")
    return float(_palette.delta_e_lab(s1, s2))


def heal_cvd_palette(
    colors: list[str],
    *,
    min_delta_e: float = 18.0,
) -> dict[str, Any]:
    """对存在红绿色盲冲突的色板执行贪心最小替换自愈，尽量保留非冲突色。"""
    original = [str(c).strip() for c in colors]
    before_issues = _check_cvd_palette(original)
    if (
        not before_issues
        or _palette is None
        or not hasattr(_palette, "simulate_cvd")
        or not hasattr(_palette, "delta_e_lab")
    ):
        return {
            "changed": False,
            "original": original,
            "healed": list(original),
            "mapping": {},
            "before_issues": len(before_issues),
            "after_issues": len(before_issues),
        }

    healed = list(original)
    mapping: dict[str, str] = {}
    n = len(healed)
    threshold = float(min_delta_e)

    def _pick_replacement(idx: int) -> str:
        old_color = healed[idx]
        used_other = {healed[k].upper() for k in range(n) if k != idx}
        neighbor_indices = [k for k in (idx - 1, idx + 1) if 0 <= k < n]
        other_indices = [k for k in range(n) if k != idx]

        best_cand: str | None = None
        best_key: tuple[int, int, float, float] | None = None
        for cand in _CVD_SAFE_CANDIDATES:
            if cand.upper() == old_color.upper():
                continue
            cand_dist_to_old = float(_palette.delta_e_lab(old_color, cand))
            neighbor_dists = [
                _cvd_pair_distance(cand, healed[k]) or 0.0 for k in neighbor_indices
            ]
            other_dists = [
                _cvd_pair_distance(cand, healed[k]) or 0.0 for k in other_indices
            ]
            min_neighbor = min(neighbor_dists) if neighbor_dists else 999.0
            min_other = min(other_dists) if other_dists else 999.0
            is_unused = 1 if cand.upper() not in used_other else 0
            meets_threshold = 1 if min_neighbor >= threshold else 0
            if meets_threshold:
                score_key = (1, is_unused, -cand_dist_to_old, min_other)
            else:
                score_key = (0, is_unused, min_neighbor, min_other)
            if best_key is None or score_key > best_key:
                best_key = score_key
                best_cand = cand
        return best_cand or old_color

    max_rounds = max(8, n * 3)
    for _ in range(max_rounds):
        conflict_idx: int | None = None
        for i in range(n - 1):
            dist = _cvd_pair_distance(healed[i], healed[i + 1])
            if dist is not None and dist < threshold:
                conflict_idx = i + 1
                break
        if conflict_idx is None and not _check_cvd_palette(healed):
            break
        if conflict_idx is None:
            raw_issues = _check_cvd_palette(healed)
            if not raw_issues:
                break
            pair = raw_issues[0].get("color_pair") or []
            if len(pair) == 2 and pair[1] in healed:
                conflict_idx = healed.index(pair[1])
            else:
                break
        old_val = original[conflict_idx]
        new_val = _pick_replacement(conflict_idx)
        if new_val.upper() == healed[conflict_idx].upper():
            break
        healed[conflict_idx] = new_val
        if new_val.upper() != old_val.upper():
            mapping[old_val] = new_val

    after_issues = _check_cvd_palette(healed)
    return {
        "changed": healed != original,
        "original": original,
        "healed": healed,
        "mapping": mapping,
        "before_issues": len(before_issues),
        "after_issues": len(after_issues),
    }


def _is_data_annotation(t: Any) -> bool:
    """判断是否为 xycoords='data'（或元组含 'data'）的 Matplotlib Annotation。"""
    try:
        from matplotlib.text import Annotation
    except Exception:
        return False
    if not isinstance(t, Annotation):
        return False
    xycoords = getattr(t, "xycoords", None)
    if isinstance(xycoords, str):
        return xycoords.strip().lower() == "data"
    if isinstance(xycoords, tuple) and xycoords:
        return any(isinstance(c, str) and c.strip().lower() == "data" for c in xycoords)
    return False


def _get_annotation_textcoords(ann: Any) -> str:
    """读取 Annotation 的 textcoords / anncoords 字符串（小写）。"""
    tc = None
    if hasattr(ann, "get_anncoords"):
        try:
            tc = ann.get_anncoords()
        except Exception:
            tc = None
    if tc is None:
        tc = getattr(ann, "textcoords", None)
    if isinstance(tc, str):
        return tc.strip().lower()
    return ""


def repel_figure_labels(
    fig: Any,
    *,
    max_iter: int = 180,
    force_text: float = 0.58,
    force_points: float = 0.36,
    pull_origin: float = 0.015,
    pad_px: float = 5.0,
    draw_leaders: bool = True,
    leader_min_dist_px: float = 12.0,
) -> dict[str, Any]:
    """物理斥力标注避让与自动细引线引擎（仅作用 ax.transData 可见文本，按 DPI 自适应净空）。"""
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    fig_dpi = float(getattr(fig, "dpi", 100.0) or 100.0)
    dpi_scale = max(1.0, fig_dpi / 100.0)
    eff_pad_px = max(float(pad_px), fig_dpi * 0.048)
    eff_pt_pad_px = max(eff_pad_px * 1.45, fig_dpi * 0.072)
    eff_leader_min_px = max(float(leader_min_dist_px), 8.0 * dpi_scale)

    total_moved = 0
    total_leaders = 0
    max_iterations = 0
    total_before_overlaps = 0
    total_after_overlaps = 0

    for ax in getattr(fig, "axes", []):
        ax_bbox = ax.bbox
        ax_x0, ax_y0, ax_x1, ax_y1 = (
            float(ax_bbox.x0),
            float(ax_bbox.y0),
            float(ax_bbox.x1),
            float(ax_bbox.y1),
        )
        if not all(math.isfinite(v) for v in (ax_x0, ax_y0, ax_x1, ax_y1)):
            continue

        items: list[dict[str, Any]] = []
        for t in getattr(ax, "texts", []):
            if not _is_text_collectible(t):
                continue
            try:
                is_ann = _is_data_annotation(t)
                anncoords = ""
                if is_ann:
                    xy = t.xy
                    ox, oy = float(xy[0]), float(xy[1])
                    anncoords = _get_annotation_textcoords(t)
                    if anncoords not in ("offset points", "offset pixels", "data", ""):
                        continue
                    orig_pos = t.get_position()
                    pos_x, pos_y = float(orig_pos[0]), float(orig_pos[1])
                    if not (math.isfinite(ox) and math.isfinite(oy) and math.isfinite(pos_x) and math.isfinite(pos_y)):
                        continue
                else:
                    trans = t.get_transform()
                    if trans is not ax.transData:
                        continue
                    _pos_check = t.get_position()
                    ox, oy = float(_pos_check[0]), float(_pos_check[1])
                    pos_x, pos_y = ox, oy
                    if not (math.isfinite(ox) and math.isfinite(oy)):
                        continue
                if not is_ann and (t.get_transform() is not ax.transData and t.get_transform() != ax.transData):
                    continue
                bbox = _text_only_window_extent(t, renderer)
                if bbox is None:
                    continue
                bx0, by0, bx1, by1 = (
                    float(bbox.x0),
                    float(bbox.y0),
                    float(bbox.x1),
                    float(bbox.y1),
                )
                if not all(math.isfinite(v) for v in (bx0, by0, bx1, by1)):
                    continue
                w = bx1 - bx0
                h = by1 - by0
                if w <= 0.5 or h <= 0.5:
                    continue
                orig_px = ax.transData.transform((ox, oy))
                opx, opy = float(orig_px[0]), float(orig_px[1])
                cx = 0.5 * (bx0 + bx1)
                cy = 0.5 * (by0 + by1)
            except Exception:
                continue

            items.append({
                "obj": t,
                "is_ann": is_ann,
                "anncoords": anncoords,
                "ox": ox,
                "oy": oy,
                "orig_pos": (pos_x, pos_y),
                "ox": ox,
                "oy": oy,
                "orig_px": (opx, opy),
                "orig_cx": cx,
                "orig_cy": cy,
                "cx": cx,
                "cy": cy,
                "hw": 0.5 * w,
                "hh": 0.5 * h,
                "dx_anchor": cx - opx,
                "dy_anchor": cy - opy,
            })

        n = len(items)
        if n == 0:
            continue

        before_ov = _count_padded_overlaps(items, eff_pad_px)
        total_before_overlaps += before_ov
        if before_ov == 0:
            continue

        data_pts = _collect_data_points_px(ax)
        clamp_margin = max(6.0, 4.0 * dpi_scale)
        iters_used = 0
        inv_trans = ax.transData.inverted()

        for it in range(1, max(1, int(max_iter)) + 1):
            iters_used = it
            disp_x = [0.0] * n
            disp_y = [0.0] * n
            iter_ov = 0
            pt_ov = 0

            for i in range(n):
                ai = items[i]
                ax0 = ai["cx"] - ai["hw"] - eff_pad_px
                ay0 = ai["cy"] - ai["hh"] - eff_pad_px
                ax1 = ai["cx"] + ai["hw"] + eff_pad_px
                ay1 = ai["cy"] + ai["hh"] + eff_pad_px
                for j in range(i + 1, n):
                    aj = items[j]
                    bx0 = aj["cx"] - aj["hw"] - eff_pad_px
                    by0 = aj["cy"] - aj["hh"] - eff_pad_px
                    bx1 = aj["cx"] + aj["hw"] + eff_pad_px
                    by1 = aj["cy"] + aj["hh"] + eff_pad_px
                    ov_x = min(ax1, bx1) - max(ax0, bx0)
                    ov_y = min(ay1, by1) - max(ay0, by0)
                    if ov_x <= 0.0 or ov_y <= 0.0:
                        continue
                    iter_ov += 1
                    vx = aj["cx"] - ai["cx"]
                    vy = aj["cy"] - ai["cy"]
                    dist = math.hypot(vx, vy)
                    if dist < 1e-6:
                        ang = _GOLDEN_ANGLE * (i + 1 + j * 0.61803398875)
                        ux, uy = math.cos(ang), math.sin(ang)
                    else:
                        ux, uy = vx / dist, vy / dist
                    push_mag = max(min(ov_x, ov_y), 3.0 * dpi_scale)
                    fx = ux * (push_mag * force_text + ov_x * 0.32 * force_text)
                    fy = uy * (push_mag * force_text + ov_y * 0.32 * force_text)
                    disp_x[i] -= fx
                    disp_y[i] -= fy
                    disp_x[j] += fx
                    disp_y[j] += fy

            if force_points > 0.0 and data_pts:
                pt_pad = eff_pt_pad_px
                max_pt_step = 18.0 * dpi_scale
                for i in range(n):
                    ai = items[i]
                    px0 = ai["cx"] - ai["hw"] - pt_pad
                    py0 = ai["cy"] - ai["hh"] - pt_pad
                    px1 = ai["cx"] + ai["hw"] + pt_pad
                    py1 = ai["cy"] + ai["hh"] + pt_pad
                    rep_x = 0.0
                    rep_y = 0.0
                    for p_idx, (px, py) in enumerate(data_pts):
                        if px0 < px < px1 and py0 < py < py1:
                            pt_ov += 1
                            vx = ai["cx"] - px
                            vy = ai["cy"] - py
                            dist = math.hypot(vx, vy)
                            if dist < 1e-6:
                                ang = _GOLDEN_ANGLE * (i + 1 + p_idx)
                                ux, uy = math.cos(ang), math.sin(ang)
                            else:
                                ux, uy = vx / dist, vy / dist
                            rep_x += ux * force_points * 10.0 * dpi_scale
                            rep_y += uy * force_points * 10.0 * dpi_scale
                    rep_mag = math.hypot(rep_x, rep_y)
                    if rep_mag > max_pt_step:
                        scale = max_pt_step / rep_mag
                        rep_x *= scale
                        rep_y *= scale
                    disp_x[i] += rep_x
                    disp_y[i] += rep_y

            if iter_ov == 0 and pt_ov == 0:
                break

            for i in range(n):
                ai = items[i]
                if pull_origin > 0.0 and iter_ov > 0:
                    disp_x[i] += (ai["orig_cx"] - ai["cx"]) * pull_origin
                    disp_y[i] += (ai["orig_cy"] - ai["cy"]) * pull_origin
                ncx = ai["cx"] + disp_x[i]
                ncy = ai["cy"] + disp_y[i]
                min_cx = ax_x0 + clamp_margin + ai["hw"]
                max_cx = ax_x1 - clamp_margin - ai["hw"]
                min_cy = ax_y0 + clamp_margin + ai["hh"]
                max_cy = ax_y1 - clamp_margin - ai["hh"]
                if min_cx <= max_cx:
                    ncx = min(max(ncx, min_cx), max_cx)
                else:
                    ncx = 0.5 * (ax_x0 + ax_x1)
                if min_cy <= max_cy:
                    ncy = min(max(ncy, min_cy), max_cy)
                else:
                    ncy = 0.5 * (ax_y0 + ax_y1)
                ai["cx"] = ncx
                ai["cy"] = ncy

        after_ov = _count_padded_overlaps(items, eff_pad_px)
        total_after_overlaps += after_ov
        max_iterations = max(max_iterations, iters_used)

        for ai in items:
            opx, opy = ai["orig_px"]
            t = ai["obj"]
            if ai.get("is_ann"):
                shift_px_x = ai["cx"] - ai["orig_cx"]
                shift_px_y = ai["cy"] - ai["orig_cy"]
                move_dist = math.hypot(shift_px_x, shift_px_y)
                if move_dist < 0.5:
                    continue
                anncoords = ai.get("anncoords", "")
                orig_px_pos_x, orig_px_pos_y = ai["orig_pos"]
                if anncoords == "offset points":
                    pt_per_px = 72.0 / fig_dpi
                    new_x = orig_px_pos_x + shift_px_x * pt_per_px
                    new_y = orig_px_pos_y + shift_px_y * pt_per_px
                elif anncoords == "offset pixels":
                    new_x = orig_px_pos_x + shift_px_x
                    new_y = orig_px_pos_y + shift_px_y
                else:
                    orig_text_px = ax.transData.transform((orig_px_pos_x, orig_px_pos_y))
                    new_data = inv_trans.transform((
                        float(orig_text_px[0]) + shift_px_x,
                        float(orig_text_px[1]) + shift_px_y,
                    ))
                    new_x, new_y = float(new_data[0]), float(new_data[1])
                if not (math.isfinite(new_x) and math.isfinite(new_y)):
                    continue
                t.set_position((new_x, new_y))
                total_moved += 1
                if draw_leaders and move_dist >= eff_leader_min_px and getattr(t, "arrowprops", None) is None:
                    leader_props = {
                        "arrowstyle": "-",
                        "color": "#6B7280",
                        "lw": 0.75,
                        "alpha": 0.82,
                        "shrinkA": 2,
                        "shrinkB": 2,
                    }
                    t.arrowprops = dict(leader_props)
                    if not hasattr(t, "_arrow_relpos"):
                        t._arrow_relpos = (0.5, 0.5)
                    if getattr(t, "arrow_patch", None) is None:
                        from matplotlib.patches import FancyArrowPatch
                        from matplotlib.transforms import IdentityTransform

                        patch = FancyArrowPatch((0.0, 0.0), (0.0, 0.0), **leader_props)
                        patch.set_figure(fig)
                        patch.set_transform(IdentityTransform())
                        patch.set_clip_box(ax.bbox)
                        patch.set_clip_on(True)
                        patch.set_zorder(max(1.0, float(t.get_zorder() or 3.0) - 0.5))
                        t.arrow_patch = patch
                    total_leaders += 1
                continue
            new_anchor_px_x = ai["cx"] - ai["dx_anchor"]
            new_anchor_px_y = ai["cy"] - ai["dy_anchor"]
            move_dist = math.hypot(new_anchor_px_x - opx, new_anchor_px_y - opy)
            if move_dist < 0.5:
                continue
            new_data = inv_trans.transform((new_anchor_px_x, new_anchor_px_y))
            new_x, new_y = float(new_data[0]), float(new_data[1])
            if not (math.isfinite(new_x) and math.isfinite(new_y)):
                continue
            t = ai["obj"]
            t.set_position((new_x, new_y))
            total_moved += 1
            if draw_leaders and move_dist >= eff_leader_min_px:
                bx0 = ai["cx"] - ai["hw"]
                bx1 = ai["cx"] + ai["hw"]
                by0 = ai["cy"] - ai["hh"]
                by1 = ai["cy"] + ai["hh"]
                edge_px_x = min(max(opx, bx0), bx1)
                edge_px_y = min(max(opy, by0), by1)
                edge_data = inv_trans.transform((edge_px_x, edge_px_y))
                ex, ey = float(edge_data[0]), float(edge_data[1])
                if math.isfinite(ex) and math.isfinite(ey):
                    t_z = float(t.get_zorder() or 3.0)
                    ax.annotate(
                        "",
                        xy=(ai["ox"], ai["oy"]),
                        xytext=(ex, ey),
                        arrowprops={
                            "arrowstyle": "-",
                            "color": "#475569",
                            "lw": 0.85,
                            "alpha": 0.82,
                            "shrinkA": 2,
                            "shrinkB": 2,
                        },
                        zorder=max(1.0, t_z - 1.0),
                    )
                    total_leaders += 1

    if total_moved > 0:
        fig.canvas.draw()

    return {
        "moved_count": total_moved,
        "leaders_drawn": total_leaders,
        "iterations": max_iterations,
        "before_overlaps": total_before_overlaps,
        "after_overlaps": total_after_overlaps,
    }


def auto_heal_figure_layout(
    fig: Any,
    initial_audit: dict[str, Any] | None = None,
    *,
    heal_cvd: bool = False,
    **audit_kwargs: Any,
) -> dict[str, Any]:
    """针对 X 轴刻度碰撞与画布裁切自动执行两阶段渐进式自愈并复检。"""
    audit = initial_audit if initial_audit is not None else audit_figure_layout(fig, **audit_kwargs)
    before_overlap_pairs = int(audit.get("overlap_pairs", 0))
    heal_actions: list[str] = []
    repel_stats: dict[str, Any] | None = None
    cvd_heal: dict[str, Any] | None = None

    axes = list(getattr(fig, "axes", []))

    if _has_annotation_overlaps(audit):
        repel_stats = repel_figure_labels(fig)
        if repel_stats.get("moved_count", 0) > 0:
            heal_actions.append(
                f"repel_labels: moved {repel_stats['moved_count']}, leaders {repel_stats['leaders_drawn']}"
            )
            audit = audit_figure_layout(fig, **audit_kwargs)

    xtick_axes = _affected_xtick_axes(audit)
    if xtick_axes:
        for idx in sorted(xtick_axes):
            if 0 <= idx < len(axes):
                ax = axes[idx]
                for lbl in ax.get_xticklabels():
                    lbl.set_rotation(35)
                    lbl.set_ha("right")
                    lbl.set_rotation_mode("anchor")
                heal_actions.append(f"axes[{idx}]: rotate xticks 35deg ha=right anchor")
        _apply_safe_layout_adjust(fig, bottom_floor=0.22)
        audit = audit_figure_layout(fig, **audit_kwargs)

    xtick_axes_2 = _affected_xtick_axes(audit)
    if xtick_axes_2:
        for idx in sorted(xtick_axes_2):
            if 0 <= idx < len(axes):
                ax = axes[idx]
                for lbl in ax.get_xticklabels():
                    lbl.set_rotation(45)
                    lbl.set_ha("right")
                    lbl.set_rotation_mode("anchor")
                    cur_fs = float(lbl.get_fontsize() or 9.0)
                    lbl.set_fontsize(max(6.5, cur_fs - 1.0))
                heal_actions.append(f"axes[{idx}]: rotate xticks 45deg and shrink fontsize >=6.5pt")
        _apply_safe_layout_adjust(fig, bottom_floor=0.28)
        audit = audit_figure_layout(fig, **audit_kwargs)

    if int(audit.get("clipped_count", 0)) > 0:
        _apply_safe_layout_adjust(fig, margin_pad=0.04)
        heal_actions.append("expand figure margins (+0.04) to avoid text clipping")
        audit = audit_figure_layout(fig, **audit_kwargs)

    if heal_cvd and any(item.get("code") == "FIG004-CVD-PALETTE" for item in audit.get("issues", [])):
        pal_colors = audit_kwargs.get("palette_colors")
        if pal_colors:
            cvd_heal = heal_cvd_palette(list(pal_colors))
            if cvd_heal.get("changed"):
                heal_actions.append(f"heal_cvd_palette: replaced {len(cvd_heal['mapping'])} color(s)")
                healed_kwargs = dict(audit_kwargs)
                healed_kwargs["palette_colors"] = cvd_heal["healed"]
                audit = audit_figure_layout(fig, **healed_kwargs)

    result = dict(audit)
    result["auto_healed"] = bool(heal_actions)
    result["heal_actions"] = heal_actions
    result["before_overlap_pairs"] = before_overlap_pairs
    result["after_overlap_pairs"] = int(audit.get("overlap_pairs", 0))
    if repel_stats is not None:
        result["repel_stats"] = repel_stats
    if cvd_heal is not None:
        result["cvd_heal"] = cvd_heal
    return result


# ---------------------------------------------------------------------------
# 7 大顶刊/顶会 2024-2026 投稿物理规范全自动体检器 (journal-preflight)
# ---------------------------------------------------------------------------

JOURNAL_RULES: dict[str, dict[str, Any]] = {
    "nature": {
        "name": "Nature",
        "single_mm": 89.0,
        "onehalf_mm": 120.0,
        "double_mm": 183.0,
        "max_height_mm": 247.0,
        "min_font_pt": 5.0,
        "rec_font_pt": (5.0, 7.0),
        "min_line_pt": 0.25,
        "panel_case": "lower",
        "min_dpi": 300,
    },
    "science": {
        "name": "Science",
        "single_mm": 90.0,
        "onehalf_mm": 120.0,
        "double_mm": 185.0,
        "max_height_mm": 230.0,
        "min_font_pt": 7.0,
        "rec_font_pt": (8.0, 10.0),
        "min_line_pt": 0.30,
        "panel_case": "upper",
        "min_dpi": 300,
    },
    "cell": {
        "name": "Cell",
        "single_mm": 85.0,
        "onehalf_mm": 114.0,
        "double_mm": 174.0,
        "max_height_mm": 230.0,
        "min_font_pt": 6.0,
        "rec_font_pt": (6.0, 8.0),
        "min_line_pt": 0.25,
        "panel_case": "upper",
        "min_dpi": 300,
    },
    "nejm": {
        "name": "NEJM",
        "single_mm": 84.0,
        "double_mm": 175.0,
        "max_height_mm": 230.0,
        "min_font_pt": 6.0,
        "min_line_pt": 0.35,
        "panel_case": "upper",
        "min_dpi": 300,
    },
    "lancet": {
        "name": "The Lancet",
        "single_mm": 85.0,
        "double_mm": 175.0,
        "max_height_mm": 235.0,
        "min_font_pt": 6.0,
        "min_line_pt": 0.30,
        "panel_case": "upper",
        "min_dpi": 300,
    },
    "cvpr": {
        "name": "CVPR",
        "single_mm": 82.5,
        "double_mm": 174.6,
        "max_height_mm": 225.0,
        "min_font_pt": 6.5,
        "min_line_pt": 0.35,
        "panel_case": "lower",
        "min_dpi": 300,
    },
    "neurips": {
        "name": "NeurIPS",
        "single_mm": 139.7,
        "double_mm": 139.7,
        "max_height_mm": 228.6,
        "min_font_pt": 7.0,
        "min_line_pt": 0.35,
        "panel_case": "lower",
        "min_dpi": 300,
    },
}

_PANEL_LABEL_RE = re.compile(r"^\s*[\(\[]?([A-Za-z])[\)\]\.]?\s*$")
_COLUMN_ALIASES: dict[str, str] = {
    "single": "single",
    "1col": "single",
    "1-col": "single",
    "onehalf": "onehalf",
    "1.5": "onehalf",
    "1.5col": "onehalf",
    "1.5-col": "onehalf",
    "one-half": "onehalf",
    "double": "double",
    "2col": "double",
    "2-col": "double",
    "full": "double",
}


def _normalize_journal_spec(journal: str, column: str) -> tuple[str, str, dict[str, Any]]:
    raw_j = str(journal or "").strip().lower()
    raw_c = str(column or "double").strip().lower()
    jkey = raw_j
    col_key = _COLUMN_ALIASES.get(raw_c, raw_c)

    if raw_j in JOURNAL_RULES:
        jkey = raw_j
    else:
        matched = False
        for key in sorted(JOURNAL_RULES, key=len, reverse=True):
            if raw_j.startswith(f"{key}-") or raw_j.startswith(f"{key}_"):
                suffix = raw_j[len(key) + 1 :]
                jkey = key
                if suffix in _COLUMN_ALIASES:
                    col_key = _COLUMN_ALIASES[suffix]
                matched = True
                break
        if not matched:
            raise ValueError(
                f"未知期刊 {journal!r}，可选：{', '.join(sorted(JOURNAL_RULES))}"
            )

    rule = JOURNAL_RULES[jkey]
    if f"{col_key}_mm" not in rule:
        col_key = "double" if "double_mm" in rule else "single"
    return jkey, col_key, rule


def _is_panel_label_candidate(text_obj: Any, fig: Any, ax: Any | None) -> bool:
    """判断文本对象是否位于 transFigure 或 transAxes 的独立角标位置。"""
    if text_obj is getattr(fig, "_suptitle", None):
        return False
    try:
        trans = text_obj.get_transform()
    except Exception:
        return False
    if ax is None:
        return trans is fig.transFigure or trans == fig.transFigure
    return (
        trans is ax.transAxes
        or trans == ax.transAxes
        or trans is fig.transFigure
        or trans == fig.transFigure
    )


def _preflight_matplotlib_figure(
    fig: Any,
    *,
    jkey: str,
    col_key: str,
    rule: dict[str, Any],
    palette_colors: list[str] | None,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    allowed_w_mm = float(rule[f"{col_key}_mm"])
    max_h_mm = float(rule["max_height_mm"])
    min_font_pt = float(rule["min_font_pt"])
    min_line_pt = float(rule["min_line_pt"])
    panel_case = str(rule.get("panel_case") or "").lower()

    width_mm = float(fig.get_figwidth()) * 25.4
    height_mm = float(fig.get_figheight()) * 25.4
    tol_mm = 2.5

    if width_mm > allowed_w_mm + tol_mm:
        detail = (
            f"实测图宽 {width_mm:.1f}mm 超出 {rule['name']} ({col_key}) "
            f"栏宽上限 {allowed_w_mm:.1f}mm (+{tol_mm:.1f}mm 容差)"
        )
        issues.append({
            "code": "JRN001-WIDTH",
            "severity": "error",
            "title": "图件物理宽度超限",
            "detail": detail,
            "message": f"[JRN001-WIDTH] {detail}",
            "fix": f"将图宽调整至 <= {allowed_w_mm:.1f}mm。",
            "measured_mm": round(width_mm, 2),
            "allowed_mm": allowed_w_mm,
        })
    if height_mm > max_h_mm + tol_mm:
        detail = (
            f"实测图高 {height_mm:.1f}mm 超出 {rule['name']} "
            f"版心高度上限 {max_h_mm:.1f}mm (+{tol_mm:.1f}mm 容差)"
        )
        issues.append({
            "code": "JRN001-WIDTH",
            "severity": "error",
            "title": "图件物理高度超限",
            "detail": detail,
            "message": f"[JRN001-WIDTH] {detail}",
            "fix": f"将图高调整至 <= {max_h_mm:.1f}mm。",
            "measured_mm": round(height_mm, 2),
            "allowed_mm": max_h_mm,
        })

    layout_audit = audit_figure_layout(fig, min_font_pt=min_font_pt, palette_colors=None)
    renderer = fig.canvas.get_renderer()
    records = _collect_visible_texts(fig, renderer)

    min_found_font: float | None = None
    for rec in records:
        fs = float(rec["fontsize"] or 0.0)
        if fs <= 0.0:
            continue
        min_found_font = fs if min_found_font is None else min(min_found_font, fs)
        if fs < min_font_pt - 1e-6:
            detail = (
                f"{rec['role']}({rec['text']!r}) 字号 {fs:.2f}pt 低于 "
                f"{rule['name']} 下限 {min_font_pt:.2f}pt"
            )
            issues.append({
                "code": "JRN002-FONT-SIZE",
                "severity": "error",
                "title": "图内字号低于期刊下限",
                "detail": detail,
                "message": f"[JRN002-FONT-SIZE] {detail}",
                "fix": f"将字号提升至 >= {min_font_pt:.1f}pt。",
                "role": rec["role"],
                "fontsize_pt": round(fs, 2),
                "min_font_pt": min_font_pt,
                "text": rec["text"],
            })

    min_found_lw: float | None = None
    axes = list(getattr(fig, "axes", []))
    for ax_idx, ax in enumerate(axes):
        for line in getattr(ax, "lines", []):
            try:
                if not line.get_visible():
                    continue
                ls = line.get_linestyle()
                if ls in ("None", "none", ""):
                    continue
                lw = float(line.get_linewidth() or 0.0)
            except Exception:
                continue
            if lw <= 0.0:
                continue
            min_found_lw = lw if min_found_lw is None else min(min_found_lw, lw)
            if lw < min_line_pt - 1e-6:
                sev = "error" if lw < 0.15 else "warning"
                detail = (
                    f"axes[{ax_idx}] 线条线宽 {lw:.2f}pt 低于 "
                    f"{rule['name']} 最小线宽 {min_line_pt:.2f}pt"
                )
                issues.append({
                    "code": "JRN003-LINE-WIDTH",
                    "severity": sev,
                    "title": "图内线宽过细",
                    "detail": detail,
                    "message": f"[JRN003-LINE-WIDTH] {detail}",
                    "fix": f"将线宽提升至 >= {min_line_pt:.2f}pt 以防印刷断线。",
                    "axes_index": ax_idx,
                    "linewidth_pt": round(lw, 3),
                    "min_line_pt": min_line_pt,
                })
        for patch in getattr(ax, "patches", []):
            try:
                if not patch.get_visible():
                    continue
                ec = patch.get_edgecolor()
                if isinstance(ec, tuple) and len(ec) == 4 and ec[3] <= 0.0:
                    continue
                ls = patch.get_linestyle()
                if ls in ("None", "none", ""):
                    continue
                lw = float(patch.get_linewidth() or 0.0)
            except Exception:
                continue
            if lw <= 0.0:
                continue
            min_found_lw = lw if min_found_lw is None else min(min_found_lw, lw)
            if lw < min_line_pt - 1e-6:
                sev = "error" if lw < 0.15 else "warning"
                detail = (
                    f"axes[{ax_idx}] 图形描边线宽 {lw:.2f}pt 低于 "
                    f"{rule['name']} 最小线宽 {min_line_pt:.2f}pt"
                )
                issues.append({
                    "code": "JRN003-LINE-WIDTH",
                    "severity": sev,
                    "title": "图形描边线宽过细",
                    "detail": detail,
                    "message": f"[JRN003-LINE-WIDTH] {detail}",
                    "fix": f"将描边线宽提升至 >= {min_line_pt:.2f}pt。",
                    "axes_index": ax_idx,
                    "linewidth_pt": round(lw, 3),
                    "min_line_pt": min_line_pt,
                })

    panel_labels_found: list[str] = []
    if panel_case in ("lower", "upper"):
        candidates: list[tuple[Any, Any | None]] = [(t, None) for t in getattr(fig, "texts", [])]
        for ax in axes:
            for t in getattr(ax, "texts", []):
                candidates.append((t, ax))
        for t, ax in candidates:
            if not _is_text_collectible(t):
                continue
            if not _is_panel_label_candidate(t, fig, ax):
                continue
            raw_txt = str(t.get_text() or "").strip()
            m = _PANEL_LABEL_RE.match(raw_txt)
            if not m:
                continue
            ch = m.group(1)
            panel_labels_found.append(raw_txt)
            wrong_case = (panel_case == "lower" and ch.isupper()) or (
                panel_case == "upper" and ch.islower()
            )
            if wrong_case:
                expected = "小写 (a, b, c)" if panel_case == "lower" else "大写 (A, B, C)"
                detail = (
                    f"面板角标 {raw_txt!r} 大小写与 {rule['name']} 规范冲突（要求{expected}）"
                )
                issues.append({
                    "code": "JRN004-PANEL-LABEL-CASE",
                    "severity": "warning",
                    "title": "面板角标大小写不符合期刊规范",
                    "detail": detail,
                    "message": f"[JRN004-PANEL-LABEL-CASE] {detail}",
                    "fix": f"将面板角标统一改为{expected}。",
                    "text": raw_txt,
                    "expected_case": panel_case,
                })

    if palette_colors:
        for raw_cvd in _check_cvd_palette(palette_colors):
            cvd_item = dict(raw_cvd)
            cvd_item["code"] = "JRN007-CVD-SAFETY"
            cvd_item["message"] = str(cvd_item.get("message", "")).replace(
                "FIG004-CVD-PALETTE", "JRN007-CVD-SAFETY"
            )
            issues.append(cvd_item)

    measured = {
        "input_type": "matplotlib_figure",
        "width_mm": round(width_mm, 2),
        "height_mm": round(height_mm, 2),
        "allowed_width_mm": allowed_w_mm,
        "max_height_mm": max_h_mm,
        "text_count": len(records),
        "min_font_pt": round(min_found_font, 2) if min_found_font is not None else None,
        "min_line_pt": round(min_found_lw, 3) if min_found_lw is not None else None,
        "panel_labels": panel_labels_found,
        "layout_error_count": int(layout_audit.get("error_count", 0)),
        "layout_warning_count": int(layout_audit.get("warning_count", 0)),
    }
    return issues, measured, layout_audit


def _preflight_pdf_file(
    path: Path,
    *,
    col_key: str,
    rule: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    pymupdf = _common.import_pymupdf()
    issues: list[dict[str, Any]] = []
    allowed_w_mm = float(rule[f"{col_key}_mm"])
    max_h_mm = float(rule["max_height_mm"])
    min_dpi = int(rule.get("min_dpi", 300))
    tol_mm = 2.5

    doc = pymupdf.open(str(path))
    type3_fonts: list[str] = []
    min_image_dpi: float | None = None
    page_sizes_mm: list[list[float]] = []

    try:
        for p_idx, page in enumerate(doc):
            w_mm = float(page.rect.width) * 25.4 / 72.0
            h_mm = float(page.rect.height) * 25.4 / 72.0
            page_sizes_mm.append([round(w_mm, 2), round(h_mm, 2)])
            if w_mm > allowed_w_mm + tol_mm:
                detail = (
                    f"第 {p_idx + 1} 页宽 {w_mm:.1f}mm 超出 {rule['name']} ({col_key}) "
                    f"上限 {allowed_w_mm:.1f}mm (+{tol_mm:.1f}mm 容差)"
                )
                issues.append({
                    "code": "JRN001-WIDTH",
                    "severity": "error",
                    "title": "PDF 页面宽度超限",
                    "detail": detail,
                    "message": f"[JRN001-WIDTH] {detail}",
                    "fix": f"将页面宽度调整至 <= {allowed_w_mm:.1f}mm。",
                    "file": str(path),
                    "page": p_idx + 1,
                })
            if h_mm > max_h_mm + tol_mm:
                detail = (
                    f"第 {p_idx + 1} 页高 {h_mm:.1f}mm 超出 {rule['name']} "
                    f"上限 {max_h_mm:.1f}mm (+{tol_mm:.1f}mm 容差)"
                )
                issues.append({
                    "code": "JRN001-WIDTH",
                    "severity": "error",
                    "title": "PDF 页面高度超限",
                    "detail": detail,
                    "message": f"[JRN001-WIDTH] {detail}",
                    "fix": f"将页面高度调整至 <= {max_h_mm:.1f}mm。",
                    "file": str(path),
                    "page": p_idx + 1,
                })

            try:
                fonts = page.get_fonts(full=True)
            except Exception:
                fonts = []
            for font in fonts:
                ftype = str(font[2]) if len(font) > 2 else ""
                fname = str(font[3]) if len(font) > 3 else ""
                if "type3" in ftype.lower().replace(" ", ""):
                    type3_fonts.append(fname or ftype)
                    detail = f"第 {p_idx + 1} 页检测到禁用 Type-3 位图字体: {fname or ftype}"
                    issues.append({
                        "code": "JRN005-TYPE3-FONT",
                        "severity": "error",
                        "title": "检测到禁用 Type-3 字体",
                        "detail": detail,
                        "message": f"[JRN005-TYPE3-FONT] {detail}",
                        "fix": "请设置 pdf.fonttype=42 以嵌入可编辑 TrueType 矢量字体。",
                        "file": str(path),
                        "page": p_idx + 1,
                    })

            try:
                img_infos = page.get_image_info(xrefs=True)
            except Exception:
                img_infos = []
            for info in img_infos:
                bbox = info.get("bbox")
                iw = float(info.get("width") or 0)
                ih = float(info.get("height") or 0)
                if not bbox or iw <= 0 or ih <= 0:
                    continue
                bw_in = max(1e-6, (float(bbox[2]) - float(bbox[0])) / 72.0)
                bh_in = max(1e-6, (float(bbox[3]) - float(bbox[1])) / 72.0)
                eff_dpi = min(iw / bw_in, ih / bh_in)
                min_image_dpi = eff_dpi if min_image_dpi is None else min(min_image_dpi, eff_dpi)
                if eff_dpi < min_dpi:
                    detail = (
                        f"第 {p_idx + 1} 页内嵌位图有效 DPI 为 {eff_dpi:.1f}，"
                        f"低于 {rule['name']} 要求 {min_dpi} DPI"
                    )
                    issues.append({
                        "code": "JRN006-DPI",
                        "severity": "warning",
                        "title": "PDF 内嵌位图分辨率偏低",
                        "detail": detail,
                        "message": f"[JRN006-DPI] {detail}",
                        "fix": f"请使用 >= {min_dpi} DPI 的高清位图或矢量图。",
                        "file": str(path),
                        "page": p_idx + 1,
                        "effective_dpi": round(eff_dpi, 1),
                    })
    finally:
        doc.close()

    measured = {
        "input_type": "pdf",
        "path": str(path),
        "pages": len(page_sizes_mm),
        "page_sizes_mm": page_sizes_mm,
        "width_mm": page_sizes_mm[0][0] if page_sizes_mm else None,
        "height_mm": page_sizes_mm[0][1] if page_sizes_mm else None,
        "type3_fonts": type3_fonts,
        "min_image_dpi": round(min_image_dpi, 1) if min_image_dpi is not None else None,
    }
    return issues, measured


def _preflight_raster_file(
    path: Path,
    *,
    rule: dict[str, Any],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    from PIL import Image

    issues: list[dict[str, Any]] = []
    min_dpi = int(rule.get("min_dpi", 300))

    with Image.open(path) as im:
        px_w, px_h = im.size
        dpi_meta = im.info.get("dpi")

    dpi_x: float | None = None
    dpi_y: float | None = None
    if isinstance(dpi_meta, (tuple, list)) and len(dpi_meta) >= 2:
        dpi_x = float(dpi_meta[0])
        dpi_y = float(dpi_meta[1])
    elif isinstance(dpi_meta, (int, float)) and dpi_meta > 0:
        dpi_x = dpi_y = float(dpi_meta)

    if dpi_x is None or dpi_y is None or min(dpi_x, dpi_y) < min_dpi:
        if dpi_x is None or dpi_y is None:
            detail = f"位图 {path.name} 缺失 DPI 元数据，无法确认是否满足 {min_dpi} DPI"
        else:
            detail = (
                f"位图 {path.name} DPI 为 ({dpi_x:.1f}, {dpi_y:.1f})，"
                f"低于 {rule['name']} 要求 {min_dpi} DPI"
            )
        issues.append({
            "code": "JRN006-DPI",
            "severity": "warning",
            "title": "位图分辨率不符合期刊要求",
            "detail": detail,
            "message": f"[JRN006-DPI] {detail}",
            "fix": f"请以 >= {min_dpi} DPI 重新导出位图。",
            "file": str(path),
            "min_dpi": min_dpi,
        })

    measured = {
        "input_type": "raster",
        "path": str(path),
        "pixel_size": [px_w, px_h],
        "dpi": [round(dpi_x, 1), round(dpi_y, 1)] if (dpi_x is not None and dpi_y is not None) else None,
        "width_mm": round(px_w / dpi_x * 25.4, 2) if (dpi_x and dpi_x > 0) else None,
        "height_mm": round(px_h / dpi_y * 25.4, 2) if (dpi_y and dpi_y > 0) else None,
    }
    return issues, measured


def preflight_journal_figure(
    fig_or_path: Any,
    *,
    journal: str = "nature",
    column: str = "double",
    palette_colors: list[str] | None = None,
    sarif_out: str | Path | None = None,
) -> dict[str, Any]:
    """按 7 大顶刊/顶会 2024-2026 投稿物理规范对 Matplotlib 图或 PDF/PNG/JPG 执行全自动体检。"""
    jkey, col_key, rule = _normalize_journal_spec(journal, column)
    artifact_uri = ""
    layout_audit: dict[str, Any] | None = None

    if hasattr(fig_or_path, "get_figwidth") and hasattr(fig_or_path, "canvas"):
        issues, measured, layout_audit = _preflight_matplotlib_figure(
            fig_or_path,
            jkey=jkey,
            col_key=col_key,
            rule=rule,
            palette_colors=palette_colors,
        )
    else:
        path = Path(fig_or_path)
        if not path.is_file():
            raise FileNotFoundError(f"待体检文件不存在: {path}")
        artifact_uri = str(path)
        ext = path.suffix.lower()
        if ext == ".pdf":
            issues, measured = _preflight_pdf_file(path, col_key=col_key, rule=rule)
        elif ext in (".png", ".jpg", ".jpeg", ".tif", ".tiff"):
            issues, measured = _preflight_raster_file(path, rule=rule)
        else:
            raise ValueError(f"不支持的体检文件格式: {ext!r}（仅支持 Matplotlib Figure、.pdf、.png/.jpg/.tif）")
        if palette_colors:
            for raw_cvd in _check_cvd_palette(palette_colors):
                cvd_item = dict(raw_cvd)
                cvd_item["code"] = "JRN007-CVD-SAFETY"
                cvd_item["message"] = str(cvd_item.get("message", "")).replace(
                    "FIG004-CVD-PALETTE", "JRN007-CVD-SAFETY"
                )
                issues.append(cvd_item)

    if sarif_out is not None:
        findings: list[dict[str, Any]] = []
        for raw in issues:
            item = dict(raw)
            item.setdefault("source", "journal_preflight")
            if artifact_uri and not item.get("file"):
                item["file"] = artifact_uri
            findings.append(
                _diagnostics.normalize_finding(
                    item, source="journal_preflight", default_file=artifact_uri
                )
            )
        _diagnostics.write_sarif_log(
            sarif_out,
            findings,
            tool_name="yf-design-journal-preflight",
            tool_version="5.42.0",
        )

    error_count = sum(1 for item in issues if item.get("severity") == "error")
    warning_count = sum(1 for item in issues if item.get("severity") != "error")
    result: dict[str, Any] = {
        "ok": error_count == 0,
        "journal": jkey,
        "column": col_key,
        "rules": rule,
        "measured": measured,
        "error_count": error_count,
        "warning_count": warning_count,
        "issues": issues,
    }
    if layout_audit is not None:
        result["layout_audit"] = layout_audit
    return result


def export_figure_audit_sarif(
    audit: dict[str, Any],
    out_path: Path | str,
    *,
    artifact_uri: str = "",
) -> Path:
    """复用 _diagnostics.py 将布局审计结果导出为合法 OASIS SARIF 2.1.0。"""
    findings: list[dict[str, Any]] = []
    for raw in audit.get("issues", []):
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        item.setdefault("source", "figure_audit")
        if artifact_uri and not item.get("file"):
            item["file"] = artifact_uri
        findings.append(_diagnostics.normalize_finding(item, source="figure_audit", default_file=artifact_uri))
    return _diagnostics.write_sarif_log(
        out_path,
        findings,
        tool_name="yf-design-figure-audit",
        tool_version="5.40.0",
    )
