"""Sugiyama 分层 DAG 自动布局矢量科研架构图引擎（纯标准库 + networkx + numpy + matplotlib，零 graphviz 外部依赖）。"""
from __future__ import annotations

import math
from typing import Any

class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None: import importlib; self._mod = importlib.import_module(self._name)
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
nx = _LazyModule("networkx")
np = _LazyModule("numpy")

# 节点圆角视觉外扩边距（与 FancyBboxPatch pad 保持一致，用于严格 AABB 零重叠校验）
NODE_VISUAL_PAD = 0.05


def _visual_text_width(text: str) -> float:
    """估算单行文本的视觉宽度（CJK 及全角字符计 1.08，ASCII 计 0.62，为节点预留充足呼吸白边）。"""
    total = 0.0
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0x3000 <= code <= 0x303F
            or 0xFF00 <= code <= 0xFFEF
            or code > 0x2E80
        ):
            total += 1.08
        else:
            total += 0.62
    return total


def _hex_luminance(hex_color: str) -> float:
    """估算十六进制颜色的感知亮度（0..1），用于自动选择高对比度文字色。"""
    s = str(hex_color or "").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        return 0.5
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
    except ValueError:
        return 0.5
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _normalize_groups(
    nodes: list[dict[str, Any]],
    raw_groups: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], dict[str, str]]:
    """统一合并显式 groups 定义与节点上的 group 字段，返回 (标准化分组列表, node_id->group_id 映射)。"""
    valid_ids = {str(n["id"]) for n in nodes}
    group_order: list[str] = []
    group_map: dict[str, dict[str, Any]] = {}
    node_to_group: dict[str, str] = {}

    if raw_groups:
        for g in raw_groups:
            gid = str(g.get("id") or g.get("label") or "").strip()
            if not gid:
                continue
            if gid not in group_map:
                group_order.append(gid)
                group_map[gid] = {
                    "id": gid,
                    "label": str(g.get("label") or gid),
                    "nodes": [],
                    "color": g.get("color"),
                }
            for raw_nid in g.get("nodes") or []:
                nid = str(raw_nid)
                if nid in valid_ids and nid not in group_map[gid]["nodes"]:
                    group_map[gid]["nodes"].append(nid)
                    node_to_group.setdefault(nid, gid)

    for n in nodes:
        nid = str(n["id"])
        raw_g = n.get("group")
        if raw_g is None or str(raw_g).strip() == "":
            continue
        gid = str(raw_g).strip()
        if gid not in group_map:
            group_order.append(gid)
            group_map[gid] = {
                "id": gid,
                "label": gid,
                "nodes": [],
                "color": None,
            }
        if nid not in group_map[gid]["nodes"]:
            group_map[gid]["nodes"].append(nid)
        node_to_group.setdefault(nid, gid)

    normalized = [group_map[gid] for gid in group_order if group_map[gid]["nodes"]]
    return normalized, node_to_group


def _aabb_overlap_area(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    """计算两个轴对齐包围盒 (x0, y0, x1, y1) 的交集面积。"""
    ix = min(a[2], b[2]) - max(a[0], b[0])
    iy = min(a[3], b[3]) - max(a[1], b[1])
    if ix <= 0.0 or iy <= 0.0:
        return 0.0
    return ix * iy


def _count_node_overlaps(positions: dict[str, dict[str, Any]], pad: float = NODE_VISUAL_PAD) -> int:
    """统计所有节点含圆角边距后的 AABB 两两重叠对数。"""
    ids = list(positions.keys())
    boxes = [
        (
            positions[nid]["x"] - pad,
            positions[nid]["y"] - pad,
            positions[nid]["x"] + positions[nid]["w"] + pad,
            positions[nid]["y"] + positions[nid]["h"] + pad,
        )
        for nid in ids
    ]
    count = 0
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            if _aabb_overlap_area(boxes[i], boxes[j]) > 1e-9:
                count += 1
    return count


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


def _quad_bezier_point(
    p1: tuple[float, float],
    ctrl: tuple[float, float],
    p2: tuple[float, float],
    t: float,
) -> tuple[float, float]:
    """计算二次贝塞尔曲线在参数 t 处的坐标。"""
    u = 1.0 - t
    x = u * u * p1[0] + 2.0 * u * t * ctrl[0] + t * t * p2[0]
    y = u * u * p1[1] + 2.0 * u * t * ctrl[1] + t * t * p2[1]
    return (x, y)


def _quad_bezier_tangent(
    p1: tuple[float, float],
    ctrl: tuple[float, float],
    p2: tuple[float, float],
    t: float,
) -> tuple[float, float]:
    """计算二次贝塞尔曲线在参数 t 处的切向量。"""
    u = 1.0 - t
    dx = 2.0 * u * (ctrl[0] - p1[0]) + 2.0 * t * (p2[0] - ctrl[0])
    dy = 2.0 * u * (ctrl[1] - p1[1]) + 2.0 * t * (p2[1] - ctrl[1])
    return (dx, dy)


def _bezier_obstacle_hits(
    p1: tuple[float, float],
    ctrl: tuple[float, float],
    p2: tuple[float, float],
    obstacles: list[tuple[float, float, float, float]],
    samples: int = 24,
) -> int:
    """采样检测二次贝塞尔曲线穿过的障碍物数量。"""
    if not obstacles:
        return 0
    pts = [_quad_bezier_point(p1, ctrl, p2, i / samples) for i in range(samples + 1)]
    hits = 0
    for box in obstacles:
        for i in range(samples):
            if _segment_intersects_aabb(pts[i], pts[i + 1], box):
                hits += 1
                break
    return hits


def _bezier_in_canvas(
    p1: tuple[float, float],
    ctrl: tuple[float, float],
    p2: tuple[float, float],
    canvas_w: float,
    canvas_h: float,
    pad: float = 0.12,
    samples: int = 20,
) -> bool:
    """校验二次贝塞尔曲线整体位于画布安全范围内。"""
    for i in range(samples + 1):
        x, y = _quad_bezier_point(p1, ctrl, p2, i / samples)
        if x < pad or x > canvas_w - pad or y < pad or y > canvas_h - pad:
            return False
    return True


def _polyline_collides_nodes(
    pts: list[tuple[float, float]],
    obstacle_boxes: list[tuple[float, float, float, float]],
    pad: float = 0.14,
    samples_per_seg: int = 40,
) -> int:
    """沿折线每段密集采样（至少 40 点），检测落入非端节点禁区 [x-pad, x+w+pad]×[y-pad, y+h+pad] 的障碍节点总数。"""
    if len(pts) < 2 or not obstacle_boxes:
        return 0
    n_samples = max(40, int(samples_per_seg))
    sampled: list[tuple[float, float]] = []
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        for s in range(n_samples + 1):
            t = s / n_samples
            sampled.append((x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))

    hits = 0
    for box in obstacle_boxes:
        bx0 = box[0] - pad
        by0 = box[1] - pad
        bx1 = box[2] + pad
        by1 = box[3] + pad
        collided = False
        for px, py in sampled:
            if bx0 <= px <= bx1 and by0 <= py <= by1:
                collided = True
                break
        if not collided:
            exp_box = (bx0, by0, bx1, by1)
            for i in range(len(pts) - 1):
                if _segment_intersects_aabb(pts[i], pts[i + 1], exp_box):
                    collided = True
                    break
        if collided:
            hits += 1
    return hits


def _clean_polyline(pts: list[tuple[float, float]], eps: float = 1e-4) -> list[tuple[float, float]]:
    """去除连续重合点与冗余共线中间点，输出规整折线控制点。"""
    if not pts:
        return []
    dedup: list[tuple[float, float]] = [pts[0]]
    for pt in pts[1:]:
        if math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > eps:
            dedup.append(pt)
    if len(dedup) <= 2:
        return dedup

    cleaned: list[tuple[float, float]] = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        p_prev = cleaned[-1]
        p_curr = dedup[i]
        p_next = dedup[i + 1]
        v1x, v1y = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        v2x, v2y = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        l1 = math.hypot(v1x, v1y)
        l2 = math.hypot(v2x, v2y)
        if l1 < eps or l2 < eps:
            continue
        cross = abs((v1x * v2y - v1y * v2x) / (l1 * l2))
        dot = (v1x * v2x + v1y * v2y) / (l1 * l2)
        if cross < 1e-3 and dot > 0.0:
            continue
        cleaned.append(p_curr)
    cleaned.append(dedup[-1])
    return cleaned


def _polyline_length(pts: list[tuple[float, float]]) -> float:
    """计算折线总弧长。"""
    return sum(
        math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        for i in range(len(pts) - 1)
    )


def _polyline_midpoint_and_tangent(
    pts: list[tuple[float, float]],
    dir_norm: str = "LR",
) -> tuple[tuple[float, float], tuple[float, float]]:
    """计算路径真实几何中点与单位切向量；多段走廊优先取最长水平段（TB 取最长竖直段）中点，否则取全弧长 50% 处。"""
    if len(pts) < 2:
        p0 = pts[0] if pts else (0.0, 0.0)
        return p0, (1.0, 0.0)

    if len(pts) >= 3:
        best_seg_idx = -1
        best_seg_len = -1.0
        for i in range(len(pts) - 1):
            dx = pts[i + 1][0] - pts[i][0]
            dy = pts[i + 1][1] - pts[i][1]
            seg_l = math.hypot(dx, dy)
            is_primary = (abs(dy) < 1e-3) if dir_norm == "LR" else (abs(dx) < 1e-3)
            if is_primary and seg_l > best_seg_len:
                best_seg_len = seg_l
                best_seg_idx = i
        if best_seg_idx >= 0 and best_seg_len >= 0.45:
            a, b = pts[best_seg_idx], pts[best_seg_idx + 1]
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            dx, dy = b[0] - a[0], b[1] - a[1]
            ln = max(math.hypot(dx, dy), 1e-6)
            return mid, (dx / ln, dy / ln)

    total = _polyline_length(pts)
    if total < 1e-6:
        return pts[0], (1.0, 0.0)
    half = total * 0.5
    acc = 0.0
    for i in range(len(pts) - 1):
        a, b = pts[i], pts[i + 1]
        seg_l = math.hypot(b[0] - a[0], b[1] - a[1])
        if acc + seg_l >= half and seg_l > 1e-6:
            frac = (half - acc) / seg_l
            mid = (a[0] + (b[0] - a[0]) * frac, a[1] + (b[1] - a[1]) * frac)
            return mid, ((b[0] - a[0]) / seg_l, (b[1] - a[1]) / seg_l)
        acc += seg_l
    a, b = pts[-2], pts[-1]
    seg_l = max(math.hypot(b[0] - a[0], b[1] - a[1]), 1e-6)
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0), ((b[0] - a[0]) / seg_l, (b[1] - a[1]) / seg_l)


def _compute_group_min_gap(groups_bbox: list[dict[str, Any]]) -> float | None:
    """计算相邻分组盒之间的最小净距（分离轴净空，若任意两盒重叠则返回 0.0；不足 2 个分组返回 None）。"""
    if len(groups_bbox) < 2:
        return None
    min_gap = float("inf")
    for i in range(len(groups_bbox)):
        a = groups_bbox[i]
        ax0, ay0, ax1, ay1 = a["x"], a["y"], a["x"] + a["w"], a["y"] + a["h"]
        for j in range(i + 1, len(groups_bbox)):
            b = groups_bbox[j]
            bx0, by0, bx1, by1 = b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]
            gx = max(bx0 - ax1, ax0 - bx1, 0.0)
            gy = max(by0 - ay1, ay0 - by1, 0.0)
            gap = 0.0 if (gx == 0.0 and gy == 0.0) else math.hypot(gx, gy)
            if gap < min_gap:
                min_gap = gap
    return round(min_gap, 4) if min_gap < float("inf") else None


def _build_rounded_orthogonal_path(
    waypoints: list[tuple[float, float]],
    radius: float = 0.20,
    trim_end: float = 0.06,
) -> tuple[list[tuple[float, float]], list[int], tuple[float, float], tuple[float, float]]:
    """将正交折线转换为拐角二次贝塞尔圆角路径（r <= 相邻段长 40%），返回 (verts, codes, arrow_start, arrow_end)。"""
    from matplotlib.path import Path as MplPath

    pts = _clean_polyline(waypoints)
    if len(pts) < 2:
        p0 = pts[0] if pts else (0.0, 0.0)
        return [p0, p0], [MplPath.MOVETO, MplPath.LINETO], p0, p0

    last_a, last_b = pts[-2], pts[-1]
    last_dx, last_dy = last_b[0] - last_a[0], last_b[1] - last_a[1]
    last_len = max(math.hypot(last_dx, last_dy), 1e-6)
    ux_last, uy_last = last_dx / last_len, last_dy / last_len

    eff_trim = min(trim_end, last_len * 0.35)
    body_end = (last_b[0] - ux_last * eff_trim, last_b[1] - uy_last * eff_trim)
    arrow_back = min(0.18, last_len * 0.48)
    arrow_start = (last_b[0] - ux_last * arrow_back, last_b[1] - uy_last * arrow_back)

    if len(pts) == 2:
        return (
            [pts[0], body_end],
            [MplPath.MOVETO, MplPath.LINETO],
            arrow_start,
            last_b,
        )

    verts: list[tuple[float, float]] = [pts[0]]
    codes: list[int] = [MplPath.MOVETO]

    for i in range(1, len(pts) - 1):
        p_prev = pts[i - 1]
        p_curr = pts[i]
        p_next = pts[i + 1]
        in_dx, in_dy = p_curr[0] - p_prev[0], p_curr[1] - p_prev[1]
        out_dx, out_dy = p_next[0] - p_curr[0], p_next[1] - p_curr[1]
        d_in = math.hypot(in_dx, in_dy)
        d_out = math.hypot(out_dx, out_dy)
        if d_in < 1e-5 or d_out < 1e-5:
            continue
        r = min(radius, 0.40 * d_in, 0.40 * d_out)
        if r < 1e-4:
            verts.append(p_curr)
            codes.append(MplPath.LINETO)
            continue
        c_start = (p_curr[0] - (in_dx / d_in) * r, p_curr[1] - (in_dy / d_in) * r)
        c_end = (p_curr[0] + (out_dx / d_out) * r, p_curr[1] + (out_dy / d_out) * r)
        verts.append(c_start)
        codes.append(MplPath.LINETO)
        verts.append(p_curr)
        codes.append(MplPath.CURVE3)
        verts.append(c_end)
        codes.append(MplPath.CURVE3)

    verts.append(body_end)
    codes.append(MplPath.LINETO)
    return verts, codes, arrow_start, last_b


def _estimate_node_raw_size(node: dict[str, Any]) -> tuple[float, float]:
    """按文本视觉宽度与行数估算节点基础尺寸 (w, h)，适当收紧宽度占比以留足层间通道。"""
    nid = str(node["id"])
    label = str(node.get("label", nid))
    subtitle = str(node.get("subtitle") or "").strip()
    label_lines = label.splitlines() or [label]
    sub_lines = subtitle.splitlines() if subtitle else []

    max_label_w = max((_visual_text_width(line) for line in label_lines), default=3.0)
    max_sub_w = max((_visual_text_width(line) * 0.78 for line in sub_lines), default=0.0)
    max_w_units = max(max_label_w, max_sub_w, 3.0)

    raw_w = max(1.24, min(2.42, 0.128 * max_w_units + 0.56))
    raw_h = 0.35 * len(label_lines) + (0.25 * len(sub_lines) + 0.10 if sub_lines else 0.0) + 0.30
    raw_h = max(0.68, min(1.48, raw_h))

    shape = str(node.get("shape", "round")).strip().lower()
    if shape == "diamond":
        raw_w *= 1.15
        raw_h *= 1.16
    return raw_w, raw_h


def _place_edge_label_anchored(
    waypoints: list[tuple[float, float]],
    ctrl: tuple[float, float] | None,
    label: str,
    node_boxes: list[tuple[float, float, float, float]],
    other_obstacles: list[tuple[float, float, float, float]],
    dir_norm: str = "LR",
    other_edge_polylines: list[list[tuple[float, float]]] | None = None,
) -> tuple[float, float, tuple[float, float, float, float]]:
    """在真实路径几何中点小半径（<=0.55）内紧凑择优放置边标签，杜绝错位、压框、压线与节点遮挡。"""
    tw = max(0.42, _visual_text_width(label) * 0.112 + 0.16)
    th = 0.24

    if ctrl is not None and len(waypoints) == 2:
        p1, p2 = waypoints[0], waypoints[1]
        mid_pt = _quad_bezier_point(p1, ctrl, p2, 0.5)
        tx, ty = _quad_bezier_tangent(p1, ctrl, p2, 0.5)
        t_len = max(math.hypot(tx, ty), 1e-6)
        ux, uy = tx / t_len, ty / t_len
    else:
        mid_pt, (ux, uy) = _polyline_midpoint_and_tangent(waypoints, dir_norm=dir_norm)

    # 统一正交法向（水平段优先指向上方 +y，竖直段优先指向右侧 +x）
    if abs(ux) >= abs(uy):
        if ux < 0:
            ux, uy = -ux, -uy
        nx_v, ny_v = -uy, ux
        if ny_v < 0:
            nx_v, ny_v = -nx_v, -ny_v
    else:
        if uy < 0:
            ux, uy = -ux, -uy
        nx_v, ny_v = uy, -ux
        if nx_v < 0:
            nx_v, ny_v = -nx_v, -ny_v

    mx, my = mid_pt
    is_corridor_edge = len(waypoints) >= 4
    is_horiz_direct = (
        len(waypoints) == 2
        and ctrl is None
        and abs(waypoints[1][1] - waypoints[0][1]) < 0.35
    )

    # 主候选集（7 个紧凑位置，全部满足距 mid_pt 半径 <= 0.55）
    if is_corridor_edge:
        # 多段正交走廊边：首选紧坐所属水平线段正中心（白底干净断线，100% 明确边归属并远离相邻平行走廊）
        primary_specs: list[tuple[float, float, float]] = [
            (0.0, 0.0, 0.00),
            (0.0, -0.22, 0.03),
            (0.0, 0.22, 0.05),
            (0.32, 0.0, 0.07),
            (-0.32, 0.0, 0.07),
            (0.32, -0.22, 0.10),
            (-0.32, -0.22, 0.10),
        ]
    elif is_horiz_direct:
        # 水平直连边（如 矢量图件 / 出版成稿）：统一首选正上方空白区，彻底远离下方折角且不压左右节点边框
        primary_specs = [
            (0.0, 0.26, 0.00),
            (0.0, 0.34, 0.04),
            (0.0, -0.26, 0.08),
            (0.18, 0.28, 0.10),
            (-0.18, 0.28, 0.10),
            (0.0, -0.34, 0.12),
            (0.0, 0.42, 0.14),
        ]
    else:
        primary_specs = [
            (0.0, 0.22, 0.00),
            (0.0, -0.22, 0.03),
            (0.0, 0.0, 0.06),
            (0.28, 0.22, 0.08),
            (-0.28, 0.22, 0.08),
            (0.28, -0.22, 0.10),
            (-0.28, -0.22, 0.10),
        ]

    # 极密扇入/扇出兜底微调（依然严格控制在半径 <= 0.55 内）
    fallback_specs: list[tuple[float, float, float]] = [
        (0.0, 0.36, 0.16),
        (0.0, -0.36, 0.18),
        (0.38, 0.30, 0.20),
        (-0.38, 0.30, 0.20),
        (0.38, -0.30, 0.22),
        (-0.38, -0.30, 0.22),
        (0.0, 0.48, 0.26),
        (0.0, -0.48, 0.28),
    ]

    other_edges = other_edge_polylines or []

    def _eval_candidates(
        specs: list[tuple[float, float, float]],
    ) -> tuple[float, float, float, tuple[float, float, float, float], int]:
        best_sc = -1e18
        best_x, best_y = mx, my + 0.24
        best_bx = (best_x - tw / 2.0, best_y - th / 2.0, best_x + tw / 2.0, best_y + th / 2.0)
        best_ov = 999
        for t_shift, n_shift, pref_pen in specs:
            if math.hypot(t_shift, n_shift) > 0.55 + 1e-6:
                continue
            cx = mx + ux * t_shift + nx_v * n_shift
            cy = my + uy * t_shift + ny_v * n_shift
            box = (cx - tw / 2.0, cy - th / 2.0, cx + tw / 2.0, cy + th / 2.0)
            exp_box = (box[0] - 0.09, box[1] - 0.09, box[2] + 0.09, box[3] + 0.09)

            node_ov = 0
            node_area = 0.0
            other_ov = 0
            other_area = 0.0
            edge_hits = 0
            min_clear = 1e9

            for nb in node_boxes:
                area = _aabb_overlap_area(box, nb)
                if area > 1e-9:
                    node_ov += 1
                    node_area += area
                    min_clear = 0.0
                else:
                    gx = max(nb[0] - box[2], box[0] - nb[2], 0.0)
                    gy = max(nb[1] - box[3], box[1] - nb[3], 0.0)
                    min_clear = min(min_clear, math.hypot(gx, gy))

            for ob in other_obstacles:
                area = _aabb_overlap_area(box, ob)
                if area > 1e-9:
                    other_ov += 1
                    other_area += area
                    min_clear = 0.0
                else:
                    gx = max(ob[0] - box[2], box[0] - ob[2], 0.0)
                    gy = max(ob[1] - box[3], box[1] - ob[3], 0.0)
                    min_clear = min(min_clear, math.hypot(gx, gy))

            # 检测是否压到或贴紧其他边的线段/折角（杜绝 样式树 压红虚线、矢量图件 贴紧折角）
            for o_pts in other_edges:
                hit_this = False
                for seg_i in range(len(o_pts) - 1):
                    if _segment_intersects_aabb(o_pts[seg_i], o_pts[seg_i + 1], exp_box):
                        hit_this = True
                        break
                if hit_this:
                    edge_hits += 1
                    min_clear = 0.0

            total_ov = node_ov + other_ov + edge_hits
            if node_ov > 0:
                score = -100.0 * node_ov - 200.0 * node_area - 60.0 * edge_hits - 12.0 * other_ov - pref_pen
            elif edge_hits > 0:
                score = -60.0 * edge_hits - 15.0 * other_ov - pref_pen
            elif other_ov > 0:
                score = -15.0 * other_ov - 35.0 * other_area - pref_pen
            else:
                score = min(min_clear, 0.65) * 2.4 - pref_pen * 2.2

            if score > best_sc:
                best_sc = score
                best_x, best_y = cx, cy
                best_bx = box
                best_ov = total_ov
        return best_sc, best_x, best_y, best_bx, best_ov

    sc1, cx1, cy1, bx1, ov1 = _eval_candidates(primary_specs)
    if ov1 == 0:
        return cx1, cy1, bx1
    sc2, cx2, cy2, bx2, _ = _eval_candidates(fallback_specs)
    if sc2 > sc1:
        return cx2, cy2, bx2
    return cx1, cy1, bx1


def compute_layered_layout(
    nodes: list[dict[str, Any]],
    edges: list[dict[str, Any]],
    *,
    direction: str = "LR",
    groups: list[dict[str, Any]] | None = None,
    canvas: tuple[float, float] = (10.0, 6.0),
) -> dict[str, Any]:
    """执行 Sugiyama 分层 DAG 自动布局：破环、最长路径分层、重心交叉最小化、宽松通道与分组净距、多端口排序、圆角正交避障走廊与强锚定边标签。"""
    dir_norm = str(direction or "LR").strip().upper()
    if dir_norm not in ("LR", "TB"):
        dir_norm = "LR"

    canvas_w = max(2.0, float(canvas[0]))
    canvas_h = max(2.0, float(canvas[1]))

    if not nodes:
        return {
            "positions": {},
            "groups": [],
            "routed_edges": [],
            "node_overlap_count": 0,
            "edge_node_collisions": 0,
            "label_node_collisions": 0,
            "group_min_gap": None,
            "direction": dir_norm,
            "canvas": [canvas_w, canvas_h],
        }

    node_ids: list[str] = []
    node_map: dict[str, dict[str, Any]] = {}
    for n in nodes:
        nid = str(n["id"])
        if nid not in node_map:
            node_ids.append(nid)
            node_map[nid] = n

    norm_groups, node_to_group = _normalize_groups(nodes, groups)

    # 1. 破环与反馈边识别（显式 feedback=True / 自环 / DFS 回边）
    edge_records: list[dict[str, Any]] = []
    candidate_adj: dict[str, list[tuple[int, str]]] = {nid: [] for nid in node_ids}
    in_deg_raw: dict[str, int] = {nid: 0 for nid in node_ids}

    for idx, e in enumerate(edges or []):
        u = str(e.get("from", ""))
        v = str(e.get("to", ""))
        if u not in node_map or v not in node_map:
            continue
        is_fb = bool(e.get("feedback", False)) or (u == v)
        rec = {
            "idx": idx,
            "from": u,
            "to": v,
            "label": str(e.get("label") or "").strip(),
            "style": str(e.get("style") or ("dashed" if is_fb else "solid")).strip().lower(),
            "feedback": is_fb,
            "color": e.get("color"),
            "same_layer": False,
        }
        edge_records.append(rec)
        if not is_fb:
            candidate_adj[u].append((len(edge_records) - 1, v))
            in_deg_raw[v] += 1

    # DFS 三色标记检测回边，优先从入度为 0 的源节点出发
    visit_state: dict[str, int] = {nid: 0 for nid in node_ids}
    start_order = [nid for nid in node_ids if in_deg_raw[nid] == 0] + [
        nid for nid in node_ids if in_deg_raw[nid] > 0
    ]

    def _dfs_break(u: str) -> None:
        visit_state[u] = 1
        for rec_i, v in candidate_adj[u]:
            if visit_state[v] == 1:
                edge_records[rec_i]["feedback"] = True
                if not edges[edge_records[rec_i]["idx"]].get("style"):
                    edge_records[rec_i]["style"] = "dashed"
            elif visit_state[v] == 0:
                _dfs_break(v)
        visit_state[u] = 2

    for nid in start_order:
        if visit_state[nid] == 0:
            _dfs_break(nid)

    dag = nx.DiGraph()
    for nid in node_ids:
        dag.add_node(nid)
    for rec in edge_records:
        if not rec["feedback"]:
            dag.add_edge(rec["from"], rec["to"])

    while not nx.is_directed_acyclic_graph(dag):
        cycle = nx.find_cycle(dag)
        cu, cv = cycle[-1][0], cycle[-1][1]
        dag.remove_edge(cu, cv)
        for rec in edge_records:
            if rec["from"] == cu and rec["to"] == cv and not rec["feedback"]:
                rec["feedback"] = True
                rec["style"] = "dashed"
                break

    # 2. 最长路径分层（Longest-path layering），尊重显式 layer/rank 锚定
    anchored: dict[str, int] = {}
    for nid in node_ids:
        n = node_map[nid]
        raw_layer = n.get("layer") if n.get("layer") is not None else n.get("rank")
        if raw_layer is not None:
            anchored[nid] = int(raw_layer)

    topo = list(nx.topological_sort(dag))
    layer_of: dict[str, int] = {}
    for nid in topo:
        if nid in anchored:
            layer_of[nid] = anchored[nid]
        else:
            preds = list(dag.predecessors(nid))
            layer_of[nid] = max((layer_of[p] + 1 for p in preds), default=0)

    changed = True
    guard = 0
    while changed and guard < len(node_ids) + 2:
        changed = False
        guard += 1
        for rec in edge_records:
            if rec["feedback"]:
                continue
            u, v = rec["from"], rec["to"]
            if layer_of[u] == layer_of[v]:
                if v not in anchored:
                    layer_of[v] = layer_of[u] + 1
                    changed = True
                else:
                    rec["same_layer"] = True
            elif layer_of[u] > layer_of[v]:
                rec["feedback"] = True
                if not edges[rec["idx"]].get("style"):
                    rec["style"] = "dashed"

    unique_layers = sorted(set(layer_of.values()))
    layer_remap = {val: i for i, val in enumerate(unique_layers)}
    for nid in node_ids:
        layer_of[nid] = layer_remap[layer_of[nid]]
    num_layers = len(unique_layers)

    layers: list[list[str]] = [[] for _ in range(num_layers)]
    for nid in node_ids:
        layers[layer_of[nid]].append(nid)

    # 3. Barycenter 重心交叉最小化（4 轮往返，融合同组聚拢偏置）
    has_groups = bool(norm_groups)
    node_input_idx = {nid: i for i, nid in enumerate(node_ids)}

    def _reorder_layer(layer_idx: int, neighbor_dir: int) -> None:
        curr = layers[layer_idx]
        if len(curr) <= 1:
            return
        pos_in_all: dict[str, float] = {}
        for l_nodes in layers:
            denom = max(1, len(l_nodes) - 1)
            for pos_i, nid in enumerate(l_nodes):
                pos_in_all[nid] = (pos_i / denom) if len(l_nodes) > 1 else 0.5

        raw_bc: dict[str, float] = {}
        for cur_pos, nid in enumerate(curr):
            if neighbor_dir < 0:
                nbrs = [p for p in dag.predecessors(nid) if layer_of[p] < layer_idx]
            else:
                nbrs = [s for s in dag.successors(nid) if layer_of[s] > layer_idx]
            if nbrs:
                weights = [2.0 if abs(layer_of[nb] - layer_idx) == 1 else 1.0 for nb in nbrs]
                raw_bc[nid] = sum(pos_in_all[nb] * w for nb, w in zip(nbrs, weights)) / sum(weights)
            else:
                raw_bc[nid] = (cur_pos / max(1, len(curr) - 1)) if len(curr) > 1 else 0.5

        if has_groups:
            group_scores: dict[str, list[float]] = {}
            for nid in curr:
                gid = node_to_group.get(nid)
                if gid is not None:
                    group_scores.setdefault(gid, []).append(raw_bc[nid])
            group_mean = {gid: float(np.mean(vals)) for gid, vals in group_scores.items()}

            def _sort_key(nid: str) -> tuple[float, float, int]:
                gid = node_to_group.get(nid)
                if gid is not None:
                    return (group_mean[gid], raw_bc[nid], node_input_idx[nid])
                return (raw_bc[nid], raw_bc[nid], node_input_idx[nid])

            layers[layer_idx] = sorted(curr, key=_sort_key)
        else:
            layers[layer_idx] = sorted(curr, key=lambda nid: (raw_bc[nid], node_input_idx[nid]))

    for _round in range(2):
        for k in range(1, num_layers):
            _reorder_layer(k, -1)
        for k in range(num_layers - 2, -1, -1):
            _reorder_layer(k, +1)

    # 4. 空间分配：宽松层间通道（42–48%）+ 跨分组额外净距 + 垂直节点区占 52–62% 居中舒展
    raw_sizes: dict[str, tuple[float, float]] = {nid: _estimate_node_raw_size(node_map[nid]) for nid in node_ids}
    has_feedback = any(rec["feedback"] for rec in edge_records)
    has_long_edge = any(
        (not rec["feedback"]) and abs(layer_of[rec["to"]] - layer_of[rec["from"]]) >= 2
        for rec in edge_records
    )

    # 计算相邻两层是否跨越不同分组（用于追加 group_gap_extra >= 0.48）
    layer_group_sets: list[set[str]] = [
        {node_to_group[nid] for nid in l_nodes if nid in node_to_group}
        for l_nodes in layers
    ]
    cross_group_boundary: list[bool] = []
    for k in range(max(0, num_layers - 1)):
        ga, gb = layer_group_sets[k], layer_group_sets[k + 1]
        is_cross = bool(ga and gb and not (ga & gb))
        cross_group_boundary.append(is_cross)

    gpad_x = 0.18
    gpad_bottom = 0.16
    gpad_top = 0.38
    min_gap = NODE_VISUAL_PAD * 2.0 + 0.18
    group_gap_extra = 0.52  # 严格 >= 0.48，联动 gpad_x 保证相邻分组盒净距 >= 0.42

    work_w = canvas_w
    work_h = canvas_h
    positions: dict[str, dict[str, Any]] = {}

    if dir_norm == "LR":
        col_widths = [max(raw_sizes[nid][0] for nid in l_nodes) for l_nodes in layers]
        base_gap_x = 1.18  # 严格 >= 1.15
        col_gaps = [
            base_gap_x + (group_gap_extra if cross_group_boundary[k] else 0.0)
            for k in range(max(0, num_layers - 1))
        ]

        # 确保层间通道占比达到 ~42–48%（节点占比 ~52–58%）
        if num_layers > 1:
            sum_nodes_w = sum(col_widths)
            sum_gaps_w = sum(col_gaps)
            if sum_gaps_w / max(sum_nodes_w + sum_gaps_w, 1e-6) < 0.42:
                target_gaps = sum_nodes_w * (0.44 / 0.56)
                add_each = (target_gaps - sum_gaps_w) / (num_layers - 1)
                col_gaps = [g + max(0.0, add_each) for g in col_gaps]

        margin_x = 0.46 if has_groups else 0.38
        req_total_w = sum(col_widths) + sum(col_gaps)
        if req_total_w + 2.0 * margin_x > work_w:
            work_w = req_total_w + 2.0 * margin_x
            # 维持原始画布宽高比，避免圆角与菱形拉伸失真
            work_h = max(work_h, work_w * (canvas_h / canvas_w))
        elif num_layers > 1:
            # 若画布有富余宽度，温和舒展通道（保持通道占比不超过 ~48%）
            avail_w = work_w - 2.0 * margin_x
            slack = avail_w - req_total_w
            max_gaps = sum(col_widths) * (0.48 / 0.52)
            can_add = max(0.0, min(slack * 0.72, max_gaps - sum(col_gaps)))
            if can_add > 0.0:
                add_each = can_add / (num_layers - 1)
                col_gaps = [g + add_each for g in col_gaps]
                req_total_w = sum(col_widths) + sum(col_gaps)

        start_x = (work_w - req_total_w) / 2.0

        # 垂直方向：节点区居中占总高 ~52–62%，顶部与底部留出外绕走廊带
        top_band = 0.96 if (has_long_edge or has_feedback or has_groups) else 0.52
        bot_band = 1.12 if has_feedback else (0.76 if has_long_edge else 0.52)
        base_gap_y = 0.46
        v_group_extra = 0.36 if has_groups else 0.0

        max_col_h_req = 0.0
        for l_nodes in layers:
            h_sum = sum(raw_sizes[nid][1] for nid in l_nodes)
            gaps_sum = 0.0
            for idx_i in range(len(l_nodes) - 1):
                ga = node_to_group.get(l_nodes[idx_i])
                gb = node_to_group.get(l_nodes[idx_i + 1])
                gaps_sum += base_gap_y + (v_group_extra if ga != gb else 0.0)
            max_col_h_req = max(max_col_h_req, h_sum + gaps_sum)

        # 节点内容区目标高度约占总高 56–60%
        needed_h = max_col_h_req + top_band + bot_band + (gpad_top + gpad_bottom if has_groups else 0.0)
        if needed_h > work_h:
            work_h = needed_h
        avail_h = max(1.2, work_h - top_band - bot_band)
        scale_y = min(1.0, avail_h / max(max_col_h_req, 1e-6))

        cur_x = start_x
        for k, l_nodes in enumerate(layers):
            col_w = col_widths[k]
            node_hs = [raw_sizes[nid][1] * scale_y for nid in l_nodes]
            gap_list = []
            for idx_i in range(len(l_nodes) - 1):
                ga = node_to_group.get(l_nodes[idx_i])
                gb = node_to_group.get(l_nodes[idx_i + 1])
                g_val = (base_gap_y + (v_group_extra if ga != gb else 0.0)) * scale_y
                gap_list.append(max(min_gap, g_val))

            # 若本列节点较少（如 2 个），适当舒展列内竖直间距使视觉更均衡
            col_h_total = sum(node_hs) + sum(gap_list)
            if len(l_nodes) == 2 and col_h_total < avail_h * 0.72:
                boost = min(0.32, (avail_h * 0.72 - col_h_total))
                gap_list[0] += boost
                col_h_total += boost

            top_y = work_h - top_band - (avail_h - col_h_total) / 2.0
            cur_y_top = top_y
            for i_n, nid in enumerate(l_nodes):
                nw = min(col_w, raw_sizes[nid][0])
                nh = node_hs[i_n]
                nx_pos = cur_x + (col_w - nw) / 2.0
                ny_pos = cur_y_top - nh
                positions[nid] = {
                    "x": nx_pos,
                    "y": ny_pos,
                    "w": nw,
                    "h": nh,
                    "cx": nx_pos + nw / 2.0,
                    "cy": ny_pos + nh / 2.0,
                    "layer": k,
                }
                cur_y_top = ny_pos - (gap_list[i_n] if i_n < len(gap_list) else 0.0)
            if k < len(col_gaps):
                cur_x += col_w + col_gaps[k]
    else:
        # TB 对称处理：层级从上到下，层间竖直净距宽松，跨分组额外增距
        row_heights = [max(raw_sizes[nid][1] for nid in l_nodes) for l_nodes in layers]
        base_gap_y = 0.96
        row_gaps = [
            base_gap_y + (group_gap_extra if cross_group_boundary[k] else 0.0)
            for k in range(max(0, num_layers - 1))
        ]
        margin_y = 0.56 if has_groups else 0.42
        req_total_h = sum(row_heights) + sum(row_gaps)
        if req_total_h + 2.0 * margin_y > work_h:
            work_h = req_total_h + 2.0 * margin_y
            work_w = max(work_w, work_h * (canvas_w / canvas_h))

        left_band = 0.72 if (has_long_edge or has_groups) else 0.46
        right_band = 1.10 if has_feedback else (0.72 if has_long_edge else 0.46)
        base_gap_x = 0.62
        h_group_extra = 0.48 if has_groups else 0.0

        max_row_w_req = 0.0
        for l_nodes in layers:
            w_sum = sum(raw_sizes[nid][0] for nid in l_nodes)
            gaps_sum = 0.0
            for idx_i in range(len(l_nodes) - 1):
                ga = node_to_group.get(l_nodes[idx_i])
                gb = node_to_group.get(l_nodes[idx_i + 1])
                gaps_sum += base_gap_x + (h_group_extra if ga != gb else 0.0)
            max_row_w_req = max(max_row_w_req, w_sum + gaps_sum)

        needed_w = max_row_w_req + left_band + right_band + (2.0 * gpad_x if has_groups else 0.0)
        if needed_w > work_w:
            work_w = needed_w
        avail_w = max(1.2, work_w - left_band - right_band)
        scale_x = min(1.0, avail_w / max(max_row_w_req, 1e-6))

        start_y_top = work_h - margin_y - max(0.0, (work_h - 2.0 * margin_y - req_total_h) / 2.0)
        cur_y_top = start_y_top
        for k, l_nodes in enumerate(layers):
            row_h = row_heights[k]
            node_ws = [raw_sizes[nid][0] * scale_x for nid in l_nodes]
            gap_list = []
            for idx_i in range(len(l_nodes) - 1):
                ga = node_to_group.get(l_nodes[idx_i])
                gb = node_to_group.get(l_nodes[idx_i + 1])
                g_val = (base_gap_x + (h_group_extra if ga != gb else 0.0)) * scale_x
                gap_list.append(max(min_gap, g_val))

            row_w_total = sum(node_ws) + sum(gap_list)
            cur_x = left_band + (avail_w - row_w_total) / 2.0
            for i_n, nid in enumerate(l_nodes):
                nw = node_ws[i_n]
                nh = min(row_h, raw_sizes[nid][1])
                ny_pos = cur_y_top - row_h + (row_h - nh) / 2.0
                positions[nid] = {
                    "x": cur_x,
                    "y": ny_pos,
                    "w": nw,
                    "h": nh,
                    "cx": cur_x + nw / 2.0,
                    "cy": ny_pos + nh / 2.0,
                    "layer": k,
                }
                cur_x += nw + (gap_list[i_n] if i_n < len(gap_list) else 0.0)
            if k < len(row_gaps):
                cur_y_top -= row_h + row_gaps[k]

    # 5. 分组容器包围盒（groups_bbox）
    groups_bbox: list[dict[str, Any]] = []
    for g in norm_groups:
        g_nodes = [nid for nid in g["nodes"] if nid in positions]
        if not g_nodes:
            continue
        min_x = min(positions[nid]["x"] - NODE_VISUAL_PAD for nid in g_nodes) - gpad_x
        min_y = min(positions[nid]["y"] - NODE_VISUAL_PAD for nid in g_nodes) - gpad_bottom
        max_x = max(positions[nid]["x"] + positions[nid]["w"] + NODE_VISUAL_PAD for nid in g_nodes) + gpad_x
        max_y = max(positions[nid]["y"] + positions[nid]["h"] + NODE_VISUAL_PAD for nid in g_nodes) + gpad_top
        groups_bbox.append({
            "id": g["id"],
            "label": g["label"],
            "x": min_x,
            "y": min_y,
            "w": max_x - min_x,
            "h": max_y - min_y,
            "color": g.get("color"),
            "nodes": g_nodes,
        })

    # 预计算每层/全图边界及节点原始矩形（用于零穿模走廊规划与 40 点硬校验）
    node_raw_boxes: dict[str, tuple[float, float, float, float]] = {
        nid: (p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
        for nid, p in positions.items()
    }
    global_min_y = min(
        [p["y"] - NODE_VISUAL_PAD for p in positions.values()]
        + [gb["y"] for gb in groups_bbox]
    )
    global_max_y = max(
        [p["y"] + p["h"] + NODE_VISUAL_PAD for p in positions.values()]
        + [gb["y"] + gb["h"] for gb in groups_bbox]
    )
    global_min_x = min(
        [p["x"] - NODE_VISUAL_PAD for p in positions.values()]
        + [gb["x"] for gb in groups_bbox]
    )
    global_max_x = max(
        [p["x"] + p["w"] + NODE_VISUAL_PAD for p in positions.values()]
        + [gb["x"] + gb["w"] for gb in groups_bbox]
    )

    col_left_x = [
        min(positions[nid]["x"] - NODE_VISUAL_PAD for nid in l_nodes)
        for l_nodes in layers
    ]
    col_right_x = [
        max(positions[nid]["x"] + positions[nid]["w"] + NODE_VISUAL_PAD for nid in l_nodes)
        for l_nodes in layers
    ]
    row_bottom_y = [
        min(positions[nid]["y"] - NODE_VISUAL_PAD for nid in l_nodes)
        for l_nodes in layers
    ]
    row_top_y = [
        max(positions[nid]["y"] + positions[nid]["h"] + NODE_VISUAL_PAD for nid in l_nodes)
        for l_nodes in layers
    ]

    # 6. 预规划路由通道与端口侧向（为多端口按路由高度排序提供准确通道坐标）
    edge_plan: list[dict[str, Any]] = []
    used_h_lanes: list[tuple[float, float, float]] = []  # (x0, x1, y_lane)
    used_v_lanes: list[tuple[float, float, float]] = []  # (y0, y1, x_lane)
    fb_bot_idx = 0
    fb_top_idx = 0
    fb_right_idx = 0
    fb_left_idx = 0
    gap_slot_counter: dict[tuple[str, int], int] = {}

    def _alloc_gap_x_right(layer_idx: int) -> float:
        """在 layer_idx 右侧干净层间竖直空隙分配一条不重叠的竖直通道 x 坐标。"""
        slot = gap_slot_counter.get(("R", layer_idx), 0)
        gap_slot_counter[("R", layer_idx)] = slot + 1
        if layer_idx + 1 < num_layers:
            left_b = col_right_x[layer_idx]
            right_b = col_left_x[layer_idx + 1]
            span = right_b - left_b
            if span >= 0.44:
                frac = min(0.68, 0.28 + slot * 0.14)
                return max(left_b + 0.18, min(right_b - 0.18, left_b + span * frac))
            return (left_b + right_b) / 2.0
        return col_right_x[layer_idx] + 0.32 + slot * 0.16

    def _alloc_gap_x_left(layer_idx: int) -> float:
        """在 layer_idx 左侧干净层间竖直空隙分配一条不重叠的竖直通道 x 坐标。"""
        slot = gap_slot_counter.get(("L", layer_idx), 0)
        gap_slot_counter[("L", layer_idx)] = slot + 1
        if layer_idx - 1 >= 0:
            left_b = col_right_x[layer_idx - 1]
            right_b = col_left_x[layer_idx]
            span = right_b - left_b
            if span >= 0.44:
                frac = min(0.68, 0.28 + slot * 0.14)
                return max(left_b + 0.18, min(right_b - 0.18, right_b - span * frac))
            return (left_b + right_b) / 2.0
        return col_left_x[layer_idx] - 0.32 - slot * 0.16

    def _alloc_gap_y_below(layer_idx: int) -> float:
        """在 TB 模式下 layer_idx 下方干净层间水平空隙分配一条水平通道 y 坐标。"""
        slot = gap_slot_counter.get(("B", layer_idx), 0)
        gap_slot_counter[("B", layer_idx)] = slot + 1
        if layer_idx + 1 < num_layers:
            top_b = row_bottom_y[layer_idx]
            bot_b = row_top_y[layer_idx + 1]
            span = top_b - bot_b
            if span >= 0.40:
                frac = min(0.68, 0.28 + slot * 0.14)
                return min(top_b - 0.16, max(bot_b + 0.16, top_b - span * frac))
            return (top_b + bot_b) / 2.0
        return row_bottom_y[layer_idx] - 0.32 - slot * 0.16

    def _alloc_gap_y_above(layer_idx: int) -> float:
        """在 TB 模式下 layer_idx 上方干净层间水平空隙分配一条水平通道 y 坐标。"""
        slot = gap_slot_counter.get(("T", layer_idx), 0)
        gap_slot_counter[("T", layer_idx)] = slot + 1
        if layer_idx - 1 >= 0:
            top_b = row_bottom_y[layer_idx - 1]
            bot_b = row_top_y[layer_idx]
            span = top_b - bot_b
            if span >= 0.40:
                frac = min(0.68, 0.28 + slot * 0.14)
                return max(bot_b + 0.16, min(top_b - 0.16, bot_b + span * frac))
            return (top_b + bot_b) / 2.0
        return row_top_y[layer_idx] + 0.32 + slot * 0.16

    def _select_cross_layer_lane_lr(
        u: str,
        v: str,
        p1_est: tuple[float, float],
        p2_est: tuple[float, float],
        x_out: float,
        x_in: float,
        obstacles: list[tuple[float, float, float, float]],
    ) -> float:
        """为 LR 跨层长边枚举中间层水平空隙与顶/底外走廊，择优返回 0 碰撞、最短且与已有走廊错开的 y_lane。"""
        lu, lv = positions[u]["layer"], positions[v]["layer"]
        lo_l, hi_l = min(lu, lv), max(lu, lv)
        inter_intervals: list[tuple[float, float]] = []
        for nid, p in positions.items():
            if nid in (u, v):
                continue
            if lo_l < p["layer"] < hi_l:
                inter_intervals.append((p["y"] - 0.16, p["y"] + p["h"] + 0.16))
        inter_intervals.sort()
        merged: list[list[float]] = []
        for a, b in inter_intervals:
            if not merged or a > merged[-1][1]:
                merged.append([a, b])
            else:
                merged[-1][1] = max(merged[-1][1], b)

        cand_lanes: list[float] = []
        for i in range(len(merged) - 1):
            gap_lo, gap_hi = merged[i][1], merged[i + 1][0]
            if gap_hi - gap_lo >= 0.12:
                cand_lanes.append((gap_lo + gap_hi) / 2.0)
                if gap_hi - gap_lo >= 0.46:
                    cand_lanes.append(gap_lo + (gap_hi - gap_lo) * 0.30)
                    cand_lanes.append(gap_lo + (gap_hi - gap_lo) * 0.70)

        for k_out in range(5):
            cand_lanes.append(global_max_y + 0.45 + k_out * 0.36)
            cand_lanes.append(global_min_y - 0.45 - k_out * 0.36)

        x_lo, x_hi = min(x_out, x_in), max(x_out, x_in)
        best_cost = (9999, 1e18)
        best_lane = cand_lanes[0]
        for y_l in cand_lanes:
            pts = _clean_polyline([
                p1_est,
                (x_out, p1_est[1]),
                (x_out, y_l),
                (x_in, y_l),
                (x_in, p2_est[1]),
                p2_est,
            ])
            hits = _polyline_collides_nodes(pts, obstacles, pad=0.14)
            crowd = 0.0
            for ux0, ux1, uy in used_h_lanes:
                if min(x_hi, ux1) - max(x_lo, ux0) > -0.10:
                    dist_y = abs(y_l - uy)
                    if dist_y < 0.28:
                        crowd += (0.28 - dist_y) * 18.0
            length = _polyline_length(pts)
            cost = (hits, length + crowd)
            if cost < best_cost:
                best_cost = cost
                best_lane = y_l
        used_h_lanes.append((x_lo, x_hi, best_lane))
        return best_lane

    def _select_cross_layer_lane_tb(
        u: str,
        v: str,
        p1_est: tuple[float, float],
        p2_est: tuple[float, float],
        y_out: float,
        y_in: float,
        obstacles: list[tuple[float, float, float, float]],
    ) -> float:
        """为 TB 跨层长边枚举中间层竖直空隙与左/右外走廊，择优返回 0 碰撞且最短的 x_lane。"""
        lu, lv = positions[u]["layer"], positions[v]["layer"]
        lo_l, hi_l = min(lu, lv), max(lu, lv)
        inter_intervals: list[tuple[float, float]] = []
        for nid, p in positions.items():
            if nid in (u, v):
                continue
            if lo_l < p["layer"] < hi_l:
                inter_intervals.append((p["x"] - 0.16, p["x"] + p["w"] + 0.16))
        inter_intervals.sort()
        merged: list[list[float]] = []
        for a, b in inter_intervals:
            if not merged or a > merged[-1][1]:
                merged.append([a, b])
            else:
                merged[-1][1] = max(merged[-1][1], b)

        cand_lanes: list[float] = []
        for i in range(len(merged) - 1):
            gap_lo, gap_hi = merged[i][1], merged[i + 1][0]
            if gap_hi - gap_lo >= 0.12:
                cand_lanes.append((gap_lo + gap_hi) / 2.0)

        for k_out in range(5):
            cand_lanes.append(global_max_x + 0.45 + k_out * 0.36)
            cand_lanes.append(global_min_x - 0.45 - k_out * 0.36)

        y_lo, y_hi = min(y_out, y_in), max(y_out, y_in)
        best_cost = (9999, 1e18)
        best_lane = cand_lanes[0]
        for x_l in cand_lanes:
            pts = _clean_polyline([
                p1_est,
                (p1_est[0], y_out),
                (x_l, y_out),
                (x_l, y_in),
                (p2_est[0], y_in),
                p2_est,
            ])
            hits = _polyline_collides_nodes(pts, obstacles, pad=0.14)
            crowd = 0.0
            for uy0, uy1, ux in used_v_lanes:
                if min(y_hi, uy1) - max(y_lo, uy0) > -0.10:
                    dist_x = abs(x_l - ux)
                    if dist_x < 0.28:
                        crowd += (0.28 - dist_x) * 18.0
            length = _polyline_length(pts)
            cost = (hits, length + crowd)
            if cost < best_cost:
                best_cost = cost
                best_lane = x_l
        used_v_lanes.append((y_lo, y_hi, best_lane))
        return best_lane

    port_buckets: dict[tuple[str, str], list[tuple[int, bool, float]]] = {}

    for rec_i, rec in enumerate(edge_records):
        u, v = rec["from"], rec["to"]
        pu, pv = positions[u], positions[v]
        lu, lv = pu["layer"], pv["layer"]
        obstacles = [box for nid, box in node_raw_boxes.items() if nid not in (u, v)]

        plan: dict[str, Any] = {
            "kind": "straight",
            "s_side": "right" if dir_norm == "LR" else "bottom",
            "d_side": "left" if dir_norm == "LR" else "top",
            "lane": None,
            "x_out": None,
            "x_in": None,
            "y_out": None,
            "y_in": None,
            "corridor_side": None,
        }

        if rec["feedback"]:
            plan["kind"] = "feedback"
            if dir_norm == "LR":
                # 反馈外走廊与跨层走廊保持 >= 0.54 垂直净空，彻底杜绝双顶部走廊与标签互相挤压
                y_bot_cand = global_min_y - 0.78 - fb_bot_idx * 0.48
                y_top_cand = global_max_y + 0.96 + fb_top_idx * 0.48
                # 计算分组标题徽标禁区，防止顶部垂直入/出边竖直穿刺分组标题框
                g_title_obs: list[tuple[float, float, float, float]] = []
                for gb in groups_bbox:
                    g_lbl_t = str(gb.get("label") or gb["id"]).strip()
                    if g_lbl_t:
                        tlx = gb["x"] + 0.14
                        tly = gb["y"] + gb["h"] - 0.09
                        tlw = max(0.65, _visual_text_width(g_lbl_t) * 0.12 + 0.28)
                        g_title_obs.append((tlx - 0.10, tly - 0.30, tlx + tlw + 0.12, tly + 0.08))
                top_obstacles = obstacles + g_title_obs
                u_bot_blk = _polyline_collides_nodes(
                    [(pu["cx"], pu["y"] - NODE_VISUAL_PAD), (pu["cx"], y_bot_cand)],
                    obstacles,
                    pad=0.14,
                )
                v_bot_blk = _polyline_collides_nodes(
                    [(pv["cx"], y_bot_cand), (pv["cx"], pv["y"] - NODE_VISUAL_PAD)],
                    obstacles,
                    pad=0.14,
                )
                # 顶部允许将接入点微右移至节点顶边右 78% 避开左上角分组标题，若仍受阻则判为有遮挡
                u_top_x = pu["cx"]
                if _polyline_collides_nodes([(u_top_x, pu["y"] + pu["h"] + NODE_VISUAL_PAD), (u_top_x, y_top_cand)], g_title_obs, pad=0.04) > 0:
                    u_top_x = pu["x"] + pu["w"] * 0.84
                v_top_x = pv["cx"]
                if _polyline_collides_nodes([(v_top_x, y_top_cand), (v_top_x, pv["y"] + pv["h"] + NODE_VISUAL_PAD)], g_title_obs, pad=0.04) > 0:
                    v_top_x = pv["x"] + pv["w"] * 0.84
                u_top_blk = _polyline_collides_nodes(
                    [(u_top_x, pu["y"] + pu["h"] + NODE_VISUAL_PAD), (u_top_x, y_top_cand)],
                    top_obstacles,
                    pad=0.10,
                )
                v_top_blk = _polyline_collides_nodes(
                    [(v_top_x, y_top_cand), (v_top_x, pv["y"] + pv["h"] + NODE_VISUAL_PAD)],
                    top_obstacles,
                    pad=0.10,
                )
                if (u_top_blk + v_top_blk) < (u_bot_blk + v_bot_blk):
                    y_corr = y_top_cand
                    fb_top_idx += 1
                    plan["corridor_side"] = "top"
                    plan["lane"] = y_corr
                    if u_top_blk == 0:
                        plan["s_side"] = "top"
                        plan["u_top_x_override"] = u_top_x
                    else:
                        plan["s_side"] = "right"
                        plan["x_out"] = _alloc_gap_x_right(lu)
                    if v_top_blk == 0:
                        plan["d_side"] = "top"
                        plan["v_top_x_override"] = v_top_x
                    else:
                        plan["d_side"] = "left"
                        plan["x_in"] = _alloc_gap_x_left(lv)
                else:
                    y_corr = y_bot_cand
                    fb_bot_idx += 1
                    plan["corridor_side"] = "bottom"
                    plan["lane"] = y_corr
                    if u_bot_blk == 0:
                        plan["s_side"] = "bottom"
                    else:
                        plan["s_side"] = "right"
                        plan["x_out"] = _alloc_gap_x_right(lu)
                    if v_bot_blk == 0:
                        plan["d_side"] = "bottom"
                    else:
                        plan["d_side"] = "left"
                        plan["x_in"] = _alloc_gap_x_left(lv)
                used_h_lanes.append((min(pu["x"], pv["x"]), max(pu["x"] + pu["w"], pv["x"] + pv["w"]), float(plan["lane"])))
                sort_u = plan["lane"] if plan["s_side"] in ("left", "right") else pv["cx"]
                sort_v = plan["lane"] if plan["d_side"] in ("left", "right") else pu["cx"]
            else:
                x_r_cand = global_max_x + 0.62 + fb_right_idx * 0.42
                x_l_cand = global_min_x - 0.68 - fb_left_idx * 0.42
                u_r_blk = _polyline_collides_nodes(
                    [(pu["x"] + pu["w"] + NODE_VISUAL_PAD, pu["cy"]), (x_r_cand, pu["cy"])],
                    obstacles,
                    pad=0.14,
                )
                v_r_blk = _polyline_collides_nodes(
                    [(x_r_cand, pv["cy"]), (pv["x"] + pv["w"] + NODE_VISUAL_PAD, pv["cy"])],
                    obstacles,
                    pad=0.14,
                )
                u_l_blk = _polyline_collides_nodes(
                    [(pu["x"] - NODE_VISUAL_PAD, pu["cy"]), (x_l_cand, pu["cy"])],
                    obstacles,
                    pad=0.14,
                )
                v_l_blk = _polyline_collides_nodes(
                    [(x_l_cand, pv["cy"]), (pv["x"] - NODE_VISUAL_PAD, pv["cy"])],
                    obstacles,
                    pad=0.14,
                )
                if (u_l_blk + v_l_blk) < (u_r_blk + v_r_blk):
                    x_corr = x_l_cand
                    fb_left_idx += 1
                    plan["corridor_side"] = "left"
                    plan["lane"] = x_corr
                    if u_l_blk == 0:
                        plan["s_side"] = "left"
                    else:
                        plan["s_side"] = "bottom"
                        plan["y_out"] = _alloc_gap_y_below(lu)
                    if v_l_blk == 0:
                        plan["d_side"] = "left"
                    else:
                        plan["d_side"] = "top"
                        plan["y_in"] = _alloc_gap_y_above(lv)
                else:
                    x_corr = x_r_cand
                    fb_right_idx += 1
                    plan["corridor_side"] = "right"
                    plan["lane"] = x_corr
                    if u_r_blk == 0:
                        plan["s_side"] = "right"
                    else:
                        plan["s_side"] = "bottom"
                        plan["y_out"] = _alloc_gap_y_below(lu)
                    if v_r_blk == 0:
                        plan["d_side"] = "right"
                    else:
                        plan["d_side"] = "top"
                        plan["y_in"] = _alloc_gap_y_above(lv)
                sort_u = plan["lane"] if plan["s_side"] in ("top", "bottom") else pv["cy"]
                sort_v = plan["lane"] if plan["d_side"] in ("top", "bottom") else pu["cy"]
        elif rec["same_layer"]:
            if dir_norm == "LR":
                plan["s_side"], plan["d_side"] = ("bottom", "top") if pv["cy"] < pu["cy"] else ("top", "bottom")
                sort_u, sort_v = pv["cx"], pu["cx"]
            else:
                plan["s_side"], plan["d_side"] = ("right", "left") if pv["cx"] > pu["cx"] else ("left", "right")
                sort_u, sort_v = pv["cy"], pu["cy"]
        else:
            layer_span = abs(lv - lu)
            if dir_norm == "LR":
                plan["s_side"], plan["d_side"] = "right", "left"
                p1_est = (pu["x"] + pu["w"] + NODE_VISUAL_PAD, pu["cy"])
                p2_est = (pv["x"] - NODE_VISUAL_PAD, pv["cy"])
                straight_hits = _polyline_collides_nodes([p1_est, p2_est], obstacles, pad=0.14)
                if layer_span >= 2 and straight_hits > 0:
                    plan["kind"] = "corridor"
                    plan["x_out"] = _alloc_gap_x_right(lu)
                    plan["x_in"] = _alloc_gap_x_left(lv)
                    plan["lane"] = _select_cross_layer_lane_lr(
                        u, v, p1_est, p2_est, plan["x_out"], plan["x_in"], obstacles
                    )
                    sort_u = plan["lane"]
                    sort_v = plan["lane"]
                else:
                    sort_u, sort_v = pv["cy"], pu["cy"]
            else:
                plan["s_side"], plan["d_side"] = "bottom", "top"
                p1_est = (pu["cx"], pu["y"] - NODE_VISUAL_PAD)
                p2_est = (pv["cx"], pv["y"] + pv["h"] + NODE_VISUAL_PAD)
                straight_hits = _polyline_collides_nodes([p1_est, p2_est], obstacles, pad=0.14)
                if layer_span >= 2 and straight_hits > 0:
                    plan["kind"] = "corridor"
                    plan["y_out"] = _alloc_gap_y_below(lu)
                    plan["y_in"] = _alloc_gap_y_above(lv)
                    plan["lane"] = _select_cross_layer_lane_tb(
                        u, v, p1_est, p2_est, plan["y_out"], plan["y_in"], obstacles
                    )
                    sort_u = plan["lane"]
                    sort_v = plan["lane"]
                else:
                    sort_u, sort_v = pv["cx"], pu["cx"]

        edge_plan.append(plan)
        port_buckets.setdefault((u, plan["s_side"]), []).append((rec_i, True, float(sort_u)))
        port_buckets.setdefault((v, plan["d_side"]), []).append((rec_i, False, float(sort_v)))

    # 严格等分排序锚定：2 条占 0.30/0.70，3 条及以上均匀分布于 [0.22, 0.78]
    p1_map: dict[int, tuple[float, float]] = {}
    p2_map: dict[int, tuple[float, float]] = {}
    for (nid, side), entries in port_buckets.items():
        entries.sort(key=lambda item: (item[2], item[0]))
        p = positions[nid]
        m = len(entries)
        for rank_i, (rec_i, is_src, _) in enumerate(entries):
            if m == 1:
                frac = 0.50
            elif m == 2:
                frac = 0.30 if rank_i == 0 else 0.70
            else:
                frac = 0.22 + 0.56 * rank_i / (m - 1)
            if side == "right":
                pt = (p["x"] + p["w"] + NODE_VISUAL_PAD, p["y"] + p["h"] * frac)
            elif side == "left":
                pt = (p["x"] - NODE_VISUAL_PAD, p["y"] + p["h"] * frac)
            elif side == "top":
                plan_rec = edge_plan[rec_i]
                ov_key = "u_top_x_override" if is_src else "v_top_x_override"
                if m == 1 and plan_rec.get(ov_key) is not None:
                    px_top = float(plan_rec[ov_key])
                else:
                    px_top = p["x"] + p["w"] * frac
                pt = (px_top, p["y"] + p["h"] + NODE_VISUAL_PAD)
            else:
                pt = (p["x"] + p["w"] * frac, p["y"] - NODE_VISUAL_PAD)
            if is_src:
                p1_map[rec_i] = pt
            else:
                p2_map[rec_i] = pt

    # 7. 根据精确多端口锚点生成最终正交走廊 waypoints，并对每条边执行 40 点 0 穿模硬校验
    routed_edges: list[dict[str, Any]] = []
    for rec_i, rec in enumerate(edge_records):
        u, v = rec["from"], rec["to"]
        p1 = p1_map[rec_i]
        p2 = p2_map[rec_i]
        plan = edge_plan[rec_i]
        obstacles = [box for nid, box in node_raw_boxes.items() if nid not in (u, v)]

        if plan["kind"] == "feedback":
            if dir_norm == "LR":
                y_corr = float(plan["lane"])
                pts: list[tuple[float, float]] = [p1]
                if plan["x_out"] is not None:
                    x_out = float(plan["x_out"])
                    pts.append((x_out, p1[1]))
                    pts.append((x_out, y_corr))
                else:
                    pts.append((p1[0], y_corr))
                if plan["x_in"] is not None:
                    x_in = float(plan["x_in"])
                    pts.append((x_in, y_corr))
                    pts.append((x_in, p2[1]))
                else:
                    pts.append((p2[0], y_corr))
                pts.append(p2)
                waypoints = _clean_polyline(pts)
            else:
                x_corr = float(plan["lane"])
                pts = [p1]
                if plan["y_out"] is not None:
                    y_out = float(plan["y_out"])
                    pts.append((p1[0], y_out))
                    pts.append((x_corr, y_out))
                else:
                    pts.append((x_corr, p1[1]))
                if plan["y_in"] is not None:
                    y_in = float(plan["y_in"])
                    pts.append((x_corr, y_in))
                    pts.append((p2[0], y_in))
                else:
                    pts.append((x_corr, p2[1]))
                pts.append(p2)
                waypoints = _clean_polyline(pts)
        elif plan["kind"] == "corridor":
            if dir_norm == "LR":
                x_out = float(plan["x_out"])
                x_in = float(plan["x_in"])
                y_lane = float(plan["lane"])
                waypoints = _clean_polyline([
                    p1,
                    (x_out, p1[1]),
                    (x_out, y_lane),
                    (x_in, y_lane),
                    (x_in, p2[1]),
                    p2,
                ])
            else:
                y_out = float(plan["y_out"])
                y_in = float(plan["y_in"])
                x_lane = float(plan["lane"])
                waypoints = _clean_polyline([
                    p1,
                    (p1[0], y_out),
                    (x_lane, y_out),
                    (x_lane, y_in),
                    (p2[0], y_in),
                    p2,
                ])
        else:
            waypoints = _clean_polyline([p1, p2])
            # 兜底校验：若精确锚点偏移后直连发生碰撞，自动升级为 0 碰撞正交走廊
            if _polyline_collides_nodes(waypoints, obstacles, pad=0.14) > 0:
                lu, lv = positions[u]["layer"], positions[v]["layer"]
                if dir_norm == "LR":
                    x_out = _alloc_gap_x_right(lu)
                    x_in = _alloc_gap_x_left(lv)
                    y_lane = _select_cross_layer_lane_lr(u, v, p1, p2, x_out, x_in, obstacles)
                    waypoints = _clean_polyline([
                        p1, (x_out, p1[1]), (x_out, y_lane), (x_in, y_lane), (x_in, p2[1]), p2
                    ])
                else:
                    y_out = _alloc_gap_y_below(lu)
                    y_in = _alloc_gap_y_above(lv)
                    x_lane = _select_cross_layer_lane_tb(u, v, p1, p2, y_out, y_in, obstacles)
                    waypoints = _clean_polyline([
                        p1, (p1[0], y_out), (x_lane, y_out), (x_lane, y_in), (p2[0], y_in), p2
                    ])

        routed_edges.append({
            "from": u,
            "to": v,
            "p1": [p1[0], p1[1]],
            "p2": [p2[0], p2[1]],
            "ctrl": None,
            "waypoints": [[pt[0], pt[1]] for pt in waypoints],
            "style": rec["style"],
            "feedback": rec["feedback"],
            "label": rec["label"],
            "color": rec["color"],
            "label_pos": None,
            "label_box": None,
        })

    # 8. 边标签强锚定与全局避障消解（节点 + pad 0.10、分组标题 + pad 0.08、已放置标签 + pad 0.08）
    node_label_obstacles: list[tuple[float, float, float, float]] = [
        (
            p["x"] - 0.10,
            p["y"] - 0.10,
            p["x"] + p["w"] + 0.10,
            p["y"] + p["h"] + 0.10,
        )
        for p in positions.values()
    ]
    other_label_obstacles: list[tuple[float, float, float, float]] = []
    for gb in groups_bbox:
        g_label = str(gb.get("label") or gb["id"]).strip()
        if g_label:
            lx = gb["x"] + 0.14
            ly = gb["y"] + gb["h"] - 0.09
            lbl_w = max(0.65, _visual_text_width(g_label) * 0.12 + 0.24)
            other_label_obstacles.append((lx - 0.08, ly - 0.28 - 0.08, lx + lbl_w + 0.08, ly + 0.08))

    all_edge_polylines: list[list[tuple[float, float]]] = [
        [(float(pt[0]), float(pt[1])) for pt in e["waypoints"]]
        for e in routed_edges
    ]

    for ei, e in enumerate(routed_edges):
        lbl = str(e.get("label") or "").strip()
        if not lbl:
            continue
        wpts = all_edge_polylines[ei]
        other_polylines = [pl for oj, pl in enumerate(all_edge_polylines) if oj != ei]
        lx, ly, lbox = _place_edge_label_anchored(
            wpts,
            None,
            lbl,
            node_label_obstacles,
            other_label_obstacles,
            dir_norm=dir_norm,
            other_edge_polylines=other_polylines,
        )
        e["label_pos"] = [lx, ly]
        e["label_box"] = [lbox[0], lbox[1], lbox[2], lbox[3]]
        other_label_obstacles.append((lbox[0] - 0.08, lbox[1] - 0.08, lbox[2] + 0.08, lbox[3] + 0.08))

    # 9. 将所有走廊与标签纳入最终画布视口边界（留足 margin = 0.35），绝不被裁切
    view_margin = 0.35
    xs_all: list[float] = []
    ys_all: list[float] = []
    for p in positions.values():
        xs_all.extend([p["x"] - NODE_VISUAL_PAD, p["x"] + p["w"] + NODE_VISUAL_PAD])
        ys_all.extend([p["y"] - NODE_VISUAL_PAD, p["y"] + p["h"] + NODE_VISUAL_PAD])
    for gb in groups_bbox:
        xs_all.extend([gb["x"], gb["x"] + gb["w"]])
        ys_all.extend([gb["y"], gb["y"] + gb["h"]])
    for e in routed_edges:
        for pt in e["waypoints"]:
            xs_all.append(pt[0])
            ys_all.append(pt[1])
        if e["label_box"] is not None:
            lb = e["label_box"]
            xs_all.extend([lb[0], lb[2]])
            ys_all.extend([lb[1], lb[3]])

    bbox_x0, bbox_x1 = min(xs_all), max(xs_all)
    bbox_y0, bbox_y1 = min(ys_all), max(ys_all)
    span_x = bbox_x1 - bbox_x0
    span_y = bbox_y1 - bbox_y0

    final_w = max(work_w, span_x + 2.0 * view_margin)
    final_h = max(span_y + 2.0 * view_margin, min(work_h, span_y + 2.0 * view_margin + 0.60))
    # 防止最终画布过于扁平或细长，温和贴合目标纵横比
    min_h_ratio = final_w * (canvas_h / canvas_w) * 0.72
    if final_h < min_h_ratio:
        final_h = min_h_ratio

    dx_shift = (final_w - span_x) / 2.0 - bbox_x0
    dy_shift = (final_h - span_y) / 2.0 - bbox_y0

    for p in positions.values():
        p["x"] += dx_shift
        p["y"] += dy_shift
        p["cx"] = p["x"] + p["w"] / 2.0
        p["cy"] = p["y"] + p["h"] / 2.0

    for gb in groups_bbox:
        gb["x"] += dx_shift
        gb["y"] += dy_shift

    for e in routed_edges:
        e["p1"] = [round(e["p1"][0] + dx_shift, 4), round(e["p1"][1] + dy_shift, 4)]
        e["p2"] = [round(e["p2"][0] + dx_shift, 4), round(e["p2"][1] + dy_shift, 4)]
        e["waypoints"] = [
            [round(pt[0] + dx_shift, 4), round(pt[1] + dy_shift, 4)]
            for pt in e["waypoints"]
        ]
        if e["label_pos"] is not None:
            e["label_pos"] = [
                round(e["label_pos"][0] + dx_shift, 4),
                round(e["label_pos"][1] + dy_shift, 4),
            ]
        if e["label_box"] is not None:
            lb = e["label_box"]
            e["label_box"] = [
                round(lb[0] + dx_shift, 4),
                round(lb[1] + dy_shift, 4),
                round(lb[2] + dx_shift, 4),
                round(lb[3] + dy_shift, 4),
            ]

    # 10. 几何零穿模终验度量
    overlap_count = _count_node_overlaps(positions, pad=NODE_VISUAL_PAD)

    final_node_raw: dict[str, tuple[float, float, float, float]] = {
        nid: (p["x"], p["y"], p["x"] + p["w"], p["y"] + p["h"])
        for nid, p in positions.items()
    }
    edge_node_collisions = 0
    for e in routed_edges:
        obs = [box for nid, box in final_node_raw.items() if nid not in (e["from"], e["to"])]
        wpts = [(float(pt[0]), float(pt[1])) for pt in e["waypoints"]]
        edge_node_collisions += _polyline_collides_nodes(wpts, obs, pad=0.14)

    final_node_vis: list[tuple[float, float, float, float]] = [
        (
            p["x"] - NODE_VISUAL_PAD,
            p["y"] - NODE_VISUAL_PAD,
            p["x"] + p["w"] + NODE_VISUAL_PAD,
            p["y"] + p["h"] + NODE_VISUAL_PAD,
        )
        for p in positions.values()
    ]
    label_node_collisions = 0
    for e in routed_edges:
        lb = e.get("label_box")
        if not lb:
            continue
        lbox_t = (float(lb[0]), float(lb[1]), float(lb[2]), float(lb[3]))
        for nb in final_node_vis:
            if _aabb_overlap_area(lbox_t, nb) > 1e-9:
                label_node_collisions += 1

    group_min_gap = _compute_group_min_gap(groups_bbox)

    return {
        "positions": {
            nid: {
                "x": round(p["x"], 4),
                "y": round(p["y"], 4),
                "w": round(p["w"], 4),
                "h": round(p["h"], 4),
                "cx": round(p["cx"], 4),
                "cy": round(p["cy"], 4),
                "layer": int(p["layer"]),
            }
            for nid, p in positions.items()
        },
        "groups": [
            {
                "id": gb["id"],
                "label": gb["label"],
                "x": round(gb["x"], 4),
                "y": round(gb["y"], 4),
                "w": round(gb["w"], 4),
                "h": round(gb["h"], 4),
                "color": gb["color"],
                "nodes": gb["nodes"],
            }
            for gb in groups_bbox
        ],
        "routed_edges": routed_edges,
        "node_overlap_count": overlap_count,
        "edge_node_collisions": edge_node_collisions,
        "label_node_collisions": label_node_collisions,
        "group_min_gap": group_min_gap,
        "direction": dir_norm,
        "canvas": [round(final_w, 4), round(final_h, 4)],
    }


def _place_edge_label_collision_free(
    p1: tuple[float, float],
    p2: tuple[float, float],
    ctrl: tuple[float, float] | None,
    label: str,
    occupied: list[tuple[float, float, float, float]],
    canvas_w: float,
    canvas_h: float,
) -> tuple[float, float, tuple[float, float, float, float]]:
    """兼容旧接口的边标签碰撞消解包装函数，委托给强锚定 _place_edge_label_anchored。"""
    return _place_edge_label_anchored([p1, p2], ctrl, label, occupied, [], dir_norm="LR")


def draw_layered_diagram(
    ax: Any,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """按出版级视觉层次渲染分层 DAG 架构图（分组容器 -> 圆角正交走廊与定向箭尖 -> 阴影与自适应节点 -> 强锚定零碰撞边标签）。"""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, PathPatch, Polygon
    from matplotlib.path import Path as MplPath

    raw_canvas = panel.get("canvas")
    if isinstance(raw_canvas, (list, tuple)) and len(raw_canvas) == 2:
        canvas = (float(raw_canvas[0]), float(raw_canvas[1]))
    else:
        canvas = (10.0, 6.0)

    layout = compute_layered_layout(
        panel.get("nodes", []),
        panel.get("edges", []),
        direction=str(panel.get("direction", "LR")),
        groups=panel.get("groups"),
        canvas=canvas,
    )

    canvas_w, canvas_h = float(layout["canvas"][0]), float(layout["canvas"][1])
    ax.set_xlim(0.0, canvas_w)
    ax.set_ylim(0.0, canvas_h)
    ax.axis("off")

    positions = layout["positions"]
    groups = layout["groups"]
    routed_edges = layout["routed_edges"]
    node_map = {str(n["id"]): n for n in panel.get("nodes", [])}

    # 1. 绘制分组容器（底层半透明圆角虚线框 + 左上角精致徽章标题）
    for gi, gb in enumerate(groups):
        g_color = gb.get("color") or colors[gi % len(colors)]
        gx, gy, gw, gh = gb["x"], gb["y"], gb["w"], gb["h"]
        bg_box = FancyBboxPatch(
            (gx, gy),
            gw,
            gh,
            boxstyle="round,pad=0.0,rounding_size=0.16",
            linewidth=0,
            edgecolor="none",
            facecolor=g_color,
            alpha=0.075,
            zorder=1.0,
        )
        ax.add_patch(bg_box)
        border_box = FancyBboxPatch(
            (gx, gy),
            gw,
            gh,
            boxstyle="round,pad=0.0,rounding_size=0.16",
            linewidth=1.1,
            linestyle="--",
            edgecolor=g_color,
            facecolor="none",
            alpha=0.62,
            zorder=1.2,
        )
        ax.add_patch(border_box)

        g_label = str(gb.get("label") or gb["id"]).strip()
        if g_label:
            lx = gx + 0.14
            ly = gy + gh - 0.09
            ax.text(
                lx,
                ly,
                g_label,
                ha="left",
                va="top",
                fontsize=8.6,
                fontweight="bold",
                color=g_color,
                bbox={
                    "boxstyle": "round,pad=0.18,rounding_size=0.12",
                    "facecolor": theme["bg"],
                    "edgecolor": g_color,
                    "linewidth": 0.75,
                    "alpha": 0.94,
                },
                zorder=1.8,
            )

    # 2. 绘制边路径（圆角正交折线 PathPatch + 末端精准定向 FancyArrowPatch 箭尖）
    sec_color = theme["semantic"]["text_secondary"]
    fb_default_color = colors[1 % len(colors)]
    for e in routed_edges:
        wpts = [(float(pt[0]), float(pt[1])) for pt in (e.get("waypoints") or [e["p1"], e["p2"]])]
        is_fb = bool(e.get("feedback", False))
        ls = "--" if (e.get("style") == "dashed" or is_fb) else "-"
        ec = e.get("color") or (fb_default_color if is_fb else sec_color)
        lw = 1.25 if is_fb else 1.35
        al = 0.90 if is_fb else 0.96

        verts, codes, arr_start, arr_end = _build_rounded_orthogonal_path(wpts, radius=0.20, trim_end=0.06)
        path_obj = MplPath(verts, codes)
        line_patch = PathPatch(
            path_obj,
            facecolor="none",
            edgecolor=ec,
            linewidth=lw,
            linestyle=ls,
            capstyle="round",
            joinstyle="round",
            alpha=al,
            zorder=2.2,
        )
        ax.add_patch(line_patch)

        arrow_head = FancyArrowPatch(
            arr_start,
            arr_end,
            arrowstyle="-|>,head_width=3.6,head_length=5.6",
            linewidth=0.0,
            facecolor=ec,
            edgecolor=ec,
            alpha=al,
            zorder=2.4,
        )
        ax.add_patch(arrow_head)

    # 3. 绘制节点（轻盈 0.07 底影 + 多形状外框 + 自适应主副标题）
    width_scale = 10.5 / max(canvas_w, 1.0)
    height_scale = 6.0 / max(canvas_h, 1.0)
    node_ids_ordered = list(positions.keys())
    for i, nid in enumerate(node_ids_ordered):
        node = node_map.get(nid, {"id": nid})
        p = positions[nid]
        x, y, w, h, cx, cy = p["x"], p["y"], p["w"], p["h"], p["cx"], p["cy"]
        is_accent = bool(node.get("accent", False))
        fill = node.get("color") or (colors[i % len(colors)] if is_accent else theme["surfaces"]["surface_2"])
        edge_c = node.get("border") or colors[i % len(colors)]
        txt_c = "#FFFFFF" if (is_accent or _hex_luminance(str(fill)) < 0.45) else theme["ink"]
        sub_c = "#E8EDF2" if txt_c == "#FFFFFF" else theme["semantic"]["text_secondary"]
        shape = str(node.get("shape", "round")).strip().lower()

        if shape == "diamond":
            sh_pts = [
                (cx + 0.05, y + h + NODE_VISUAL_PAD - 0.06),
                (x + w + NODE_VISUAL_PAD + 0.05, cy - 0.06),
                (cx + 0.05, y - NODE_VISUAL_PAD - 0.06),
                (x - NODE_VISUAL_PAD + 0.05, cy - 0.06),
            ]
            bx_pts = [
                (cx, y + h + NODE_VISUAL_PAD),
                (x + w + NODE_VISUAL_PAD, cy),
                (cx, y - NODE_VISUAL_PAD),
                (x - NODE_VISUAL_PAD, cy),
            ]
            shadow_patch = Polygon(
                sh_pts, closed=True, linewidth=0, edgecolor="none",
                facecolor=theme["ink"], alpha=0.07, zorder=2.6,
            )
            box_patch = Polygon(
                bx_pts, closed=True, linewidth=1.35, edgecolor=edge_c,
                facecolor=fill, zorder=3.0,
            )
        else:
            if shape == "rect":
                bstyle = f"square,pad={NODE_VISUAL_PAD}"
            elif shape == "pill":
                rad = min(w, h) * 0.46
                bstyle = f"round,pad={NODE_VISUAL_PAD},rounding_size={rad:.3f}"
            else:
                bstyle = f"round,pad={NODE_VISUAL_PAD},rounding_size=0.14"

            shadow_patch = FancyBboxPatch(
                (x + 0.05, y - 0.06),
                w,
                h,
                boxstyle=bstyle,
                linewidth=0,
                edgecolor="none",
                facecolor=theme["ink"],
                alpha=0.07,
                zorder=2.6,
            )
            box_patch = FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle=bstyle,
                linewidth=1.35,
                edgecolor=edge_c,
                facecolor=fill,
                zorder=3.0,
            )
        ax.add_patch(shadow_patch)
        ax.add_patch(box_patch)

        label_text = str(node.get("label", nid))
        subtitle_text = str(node.get("subtitle") or "").strip()
        max_lbl_units = max((_visual_text_width(ln) for ln in (label_text.splitlines() or [label_text])), default=2.0)
        usable_w = w * width_scale * (0.72 if shape == "diamond" else 0.85)
        fit_fs_w = (usable_w / max(max_lbl_units, 1.0)) * 62.0
        fit_fs_h = h * height_scale * (11.2 if subtitle_text else 14.5)
        main_fs = max(6.4, min(9.2, fit_fs_w, fit_fs_h))

        if subtitle_text:
            max_sub_units = max((_visual_text_width(ln) for ln in subtitle_text.splitlines()), default=2.0)
            sub_fs = max(5.4, min(main_fs - 1.1, (usable_w / max(max_sub_units, 1.0)) * 60.0))
            ax.text(
                cx,
                cy + h * 0.14,
                label_text,
                ha="center",
                va="center",
                fontsize=main_fs,
                fontweight="bold",
                color=txt_c,
                zorder=4.0,
            )
            ax.text(
                cx,
                cy - h * 0.22,
                subtitle_text,
                ha="center",
                va="center",
                fontsize=sub_fs,
                fontweight="normal",
                color=sub_c,
                zorder=4.0,
            )
        else:
            ax.text(
                cx,
                cy,
                label_text,
                ha="center",
                va="center",
                fontsize=main_fs,
                fontweight="bold",
                color=txt_c,
                zorder=4.0,
            )

    # 4. 绘制强锚定边标签（微弱半透明白底紧贴文字，展板嵌入保持 >= 8.0pt 高对比度）
    lbl_fs = max(8.0, min(8.8, 8.4 * min(1.0, width_scale * 1.08)))
    lbl_default_c = theme.get("neutral_scale", {}).get("800") or theme["ink"]
    for e in routed_edges:
        lbl = str(e.get("label") or "").strip()
        lpos = e.get("label_pos")
        if not lbl or not lpos:
            continue
        lx, ly = float(lpos[0]), float(lpos[1])
        is_fb = bool(e.get("feedback", False))
        lbl_c = e.get("color") or (fb_default_color if is_fb else lbl_default_c)
        ax.text(
            lx,
            ly,
            lbl,
            ha="center",
            va="center",
            fontsize=lbl_fs,
            color=lbl_c,
            bbox={
                "boxstyle": "round,pad=0.12,rounding_size=0.08",
                "facecolor": theme["bg"],
                "edgecolor": "none",
                "alpha": 0.88,
            },
            zorder=5.0,
        )

    return {
        "positions": positions,
        "groups": groups,
        "node_overlap_count": layout["node_overlap_count"],
        "edge_node_collisions": layout["edge_node_collisions"],
        "label_node_collisions": layout["label_node_collisions"],
        "group_min_gap": layout["group_min_gap"],
        "edge_count": len(routed_edges),
        "direction": layout["direction"],
        "canvas": layout["canvas"],
    }
