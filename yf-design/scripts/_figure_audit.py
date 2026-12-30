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
            bbox = t.get_window_extent(renderer=renderer)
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
                trans = t.get_transform()
                if trans is not ax.transData and trans != ax.transData:
                    continue
                pos = t.get_position()
                ox, oy = float(pos[0]), float(pos[1])
                if not (math.isfinite(ox) and math.isfinite(oy)):
                    continue
                bbox = t.get_window_extent(renderer=renderer)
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
    **audit_kwargs: Any,
) -> dict[str, Any]:
    """针对 X 轴刻度碰撞与画布裁切自动执行两阶段渐进式自愈并复检。"""
    audit = initial_audit if initial_audit is not None else audit_figure_layout(fig, **audit_kwargs)
    before_overlap_pairs = int(audit.get("overlap_pairs", 0))
    heal_actions: list[str] = []
    repel_stats: dict[str, Any] | None = None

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

    result = dict(audit)
    result["auto_healed"] = bool(heal_actions)
    result["heal_actions"] = heal_actions
    result["before_overlap_pairs"] = before_overlap_pairs
    result["after_overlap_pairs"] = int(audit.get("overlap_pairs", 0))
    if repel_stats is not None:
        result["repel_stats"] = repel_stats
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
