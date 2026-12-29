"""基因组学与临床预测模型图（Chord/Circos / GWAS 曼哈顿+QQ / DCA+校准 / 单细胞 DotPlot / RCS / 列线图）。"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy import stats as sp_stats

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import figure_advanced
import palette
import stats_engine
from ._shared import (
    _sanitize,
    _has_cjk,
    _fmt_signed,
    _format_p_mathtext,
    _build_diverging_cmap,
    _format_compact_num,
    _mix_hex,
    _char_display_units,
    _resolve_colors_and_theme,
    plt_max_n_locator,
)

def _draw_chord_circos(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 pyCirclize 的纯 Matplotlib 单 ax 环形弦图（支持 matrix+labels 或 flows 两种输入）。"""
    from matplotlib.patches import PathPatch, Wedge
    from matplotlib.path import Path as MplPath

    raw_matrix = panel.get("matrix")
    raw_flows = panel.get("flows") or panel.get("links")
    labels_in = panel.get("labels")
    groups_in = panel.get("groups")

    if raw_matrix is not None:
        mat = np.asarray(raw_matrix, dtype=float)
        if mat.ndim != 2 or mat.shape[0] != mat.shape[1] or mat.shape[0] < 2:
            raise ValueError("chord_circos 的 matrix 必须为至少 2×2 的方阵")
        if np.any(~np.isfinite(mat)) or np.any(mat < 0):
            raise ValueError("chord_circos 的 matrix 元素必须为非负有限数值")
        n_nodes = int(mat.shape[0])
        if labels_in is not None:
            if len(labels_in) != n_nodes:
                raise ValueError(f"chord_circos 的 labels 长度 ({len(labels_in)}) 与 matrix 维度 ({n_nodes}) 不一致")
            labels = [str(x) for x in labels_in]
        else:
            labels = [f"Node {i + 1}" for i in range(n_nodes)]
    elif raw_flows is not None:
        if not isinstance(raw_flows, list) or len(raw_flows) == 0:
            raise ValueError("chord_circos 需要非空的 flows 列表或 matrix")
        node_order: list[str] = []
        node_idx: dict[str, int] = {}
        parsed_flows: list[tuple[int, int, float]] = []
        for item in raw_flows:
            if not isinstance(item, dict):
                continue
            src = str(item.get("source", "")).strip()
            dst = str(item.get("target", "")).strip()
            try:
                val = float(item.get("value", 0.0))
            except (TypeError, ValueError):
                continue
            if not src or not dst or not math.isfinite(val) or val <= 0:
                continue
            if src not in node_idx:
                node_idx[src] = len(node_order)
                node_order.append(src)
            if dst not in node_idx:
                node_idx[dst] = len(node_order)
                node_order.append(dst)
            parsed_flows.append((node_idx[src], node_idx[dst], val))
        if len(node_order) < 2 or not parsed_flows:
            raise ValueError("chord_circos 的 flows 至少需要 2 个不同节点与正流量边")
        labels = node_order
        n_nodes = len(labels)
        mat = np.zeros((n_nodes, n_nodes), dtype=float)
        for s_i, t_i, v in parsed_flows:
            mat[s_i, t_i] += v
    else:
        raise ValueError("chord_circos 需要提供 matrix+labels 或 flows 参数")

    total_mat = float(np.sum(mat))
    if total_mat <= 0:
        raise ValueError("chord_circos 流量矩阵总和必须大于 0")

    is_symmetric = bool(np.allclose(mat, mat.T, atol=1e-9))

    # 收集弦边列表：(src, dst, val)
    chords: list[tuple[int, int, float]] = []
    if is_symmetric:
        for i in range(n_nodes):
            for j in range(i, n_nodes):
                if mat[i, j] > 0:
                    chords.append((i, j, float(mat[i, j])))
        node_totals = np.sum(mat, axis=1).astype(float)
    else:
        for i in range(n_nodes):
            for j in range(n_nodes):
                if mat[i, j] > 0:
                    chords.append((i, j, float(mat[i, j])))
        node_totals = (np.sum(mat, axis=1) + np.sum(mat, axis=0)).astype(float)

    # 节点容量：保证所有出现在标签中的节点至少有微小可见扇区
    cap_totals = np.where(node_totals > 0, node_totals, total_mat * 0.01)
    cap_sum = float(np.sum(cap_totals))

    gap_deg = float(panel.get("gap_deg", 4.5))
    max_total_gap = 120.0
    if gap_deg * n_nodes > max_total_gap:
        gap_deg = max_total_gap / n_nodes
    avail_deg = 360.0 - gap_deg * n_nodes

    # 分配节点配色（若指定 groups，同组共享色板主色）
    node_colors: list[str] = []
    if isinstance(groups_in, list) and len(groups_in) == n_nodes:
        uniq_groups: list[str] = []
        for g in groups_in:
            gs = str(g)
            if gs not in uniq_groups:
                uniq_groups.append(gs)
        g_color_map = {g: colors[idx % len(colors)] for idx, g in enumerate(uniq_groups)}
        node_colors = [g_color_map[str(g)] for g in groups_in]
    else:
        node_colors = [colors[i % len(colors)] for i in range(n_nodes)]

    # 从 90° 逆时针分配外圈扇区角度
    start_deg = float(panel.get("start_angle", 90.0))
    sector_spans: list[tuple[float, float]] = []
    cur_deg = start_deg
    for i in range(n_nodes):
        span = avail_deg * (float(cap_totals[i]) / cap_sum)
        sector_spans.append((cur_deg, cur_deg + span))
        cur_deg += span + gap_deg

    ax.axis("off")
    ax.set_aspect("equal")
    ax.set_xlim(-1.58, 1.58)
    ax.set_ylim(-1.32, 1.32)

    r_outer = 0.98
    r_inner = 0.88
    r_chord = 0.868
    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")

    # 绘制外圈扇区 + 易读外圈标签（节点 <= 14 采用水平排布，彻底消除 -90° 贴底与歪头阅读）
    show_totals = bool(panel.get("show_totals", True))
    for i in range(n_nodes):
        t0, t1 = sector_spans[i]
        col = node_colors[i]
        wedge = Wedge(
            (0.0, 0.0),
            r_outer,
            t0,
            t1,
            width=(r_outer - r_inner),
            facecolor=col,
            edgecolor="#FFFFFF",
            linewidth=0.9,
            zorder=4,
        )
        ax.add_patch(wedge)

        mid_deg = 0.5 * (t0 + t1)
        mid_norm = mid_deg % 360.0
        mid_rad = math.radians(mid_deg)
        cos_t = math.cos(mid_rad)
        sin_t = math.sin(mid_rad)
        lx = 1.07 * cos_t
        ly = 1.07 * sin_t
        lbl_txt = _sanitize(labels[i])
        if show_totals:
            lbl_txt = f"{lbl_txt} ({_format_compact_num(float(node_totals[i]))})"
        if n_nodes <= 14:
            rot = 0.0
            if cos_t >= 0.25:
                ha, va = "left", "center"
            elif cos_t <= -0.25:
                ha, va = "right", "center"
            elif sin_t > 0.0:
                ha, va = "center", "bottom"
            else:
                ha, va = "center", "top"
            ax.text(
                lx,
                ly,
                lbl_txt,
                rotation=rot,
                ha=ha,
                va=va,
                fontsize=8.2,
                fontweight="bold",
                color=ink,
                zorder=5,
            )
        else:
            if 90.0 < mid_norm < 270.0:
                rot = mid_norm - 180.0
                ha = "right"
            else:
                rot = mid_norm
                ha = "left"
            ax.text(
                lx,
                ly,
                lbl_txt,
                rotation=rot,
                rotation_mode="anchor",
                ha=ha,
                va="center",
                fontsize=8.0,
                fontweight="bold",
                color=ink,
                zorder=5,
            )

    # 为每个扇区按相对角序分配子弧段，避免弦带互相拧死
    node_incident: list[list[tuple[int, int, float, int]]] = [[] for _ in range(n_nodes)]
    for c_idx, (s_i, t_i, val) in enumerate(chords):
        node_incident[s_i].append((c_idx, t_i, val, 0))  # 0 = source side
        if s_i != t_i:
            node_incident[t_i].append((c_idx, s_i, val, 1))  # 1 = target side

    sub_arcs: dict[tuple[int, int], tuple[float, float]] = {}
    for i in range(n_nodes):
        t0, t1 = sector_spans[i]
        span = t1 - t0
        inc = node_incident[i]
        if not inc:
            continue
        # 按对端节点在逆时针方向上的相对位置倒序排列，并按 side 破平局，
        # 确保任意一对双向弦 (i->j) 与 (j->i) 在两端呈镜像嵌套排列，彻底消除 X 交叉！
        inc.sort(key=lambda item: (((item[1] - i) % n_nodes), item[3]), reverse=True)
        tot_inc = sum(item[2] for item in inc)
        cur = t0
        for c_idx, _other, val, side in inc:
            d_ang = span * (val / tot_inc) if tot_inc > 0 else 0.0
            sub_arcs[(c_idx, side)] = (cur, cur + d_ang)
            cur += d_ang

    def _arc_points(a0_deg: float, a1_deg: float, radius: float, steps: int = 16) -> list[tuple[float, float]]:
        angles = np.linspace(math.radians(a0_deg), math.radians(a1_deg), max(2, steps))
        return [(radius * float(math.cos(a)), radius * float(math.sin(a))) for a in angles]

    # 按流量从小到大绘制，使主流量弦带位于上层更清晰
    chord_order = sorted(range(len(chords)), key=lambda idx: chords[idx][2])
    for c_idx in chord_order:
        s_i, t_i, val = chords[c_idx]
        a0, a1 = sub_arcs[(c_idx, 0)]
        if s_i == t_i:
            # 自环：在扇区内分前后两半弧，经原点控制点弯曲回连
            mid_a = 0.5 * (a0 + a1)
            b0, b1 = mid_a, a1
            a1 = mid_a
        else:
            b0, b1 = sub_arcs[(c_idx, 1)]

        src_pts = _arc_points(a0, a1, r_chord, steps=max(4, int(abs(a1 - a0) / 2.0) + 2))
        dst_pts = _arc_points(b0, b1, r_chord, steps=max(4, int(abs(b1 - b0) / 2.0) + 2))

        # 按每条边自身角距独立计算径向控制点收缩比例：短弦贴近外缘无尖角，长弦优雅饱满无沙漏腰
        def _edge_ctrl_scale(ang_u_deg: float, ang_v_deg: float) -> float:
            du = abs((math.radians(ang_u_deg - ang_v_deg) + math.pi) % (2.0 * math.pi) - math.pi)
            return max(0.30, 0.84 - 0.54 * (du / math.pi))

        cs_1 = _edge_ctrl_scale(a1, b0)
        cs_2 = _edge_ctrl_scale(b1, a0)

        p_s0 = src_pts[0]
        p_s1 = src_pts[-1]
        p_t0 = dst_pts[0]
        p_t1 = dst_pts[-1]
        c1 = (cs_1 * p_s1[0], cs_1 * p_s1[1])
        c2 = (cs_1 * p_t0[0], cs_1 * p_t0[1])
        c3 = (cs_2 * p_t1[0], cs_2 * p_t1[1])
        c4 = (cs_2 * p_s0[0], cs_2 * p_s0[1])

        verts: list[tuple[float, float]] = []
        codes: list[int] = []
        # (a) 源弧逆时针 s0 -> s1
        verts.append(p_s0)
        codes.append(MplPath.MOVETO)
        for pt in src_pts[1:]:
            verts.append(pt)
            codes.append(MplPath.LINETO)
        # (b) 三次贝塞尔曲线 s1 -> t0
        verts.extend([c1, c2, p_t0])
        codes.extend([MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4])
        # (c) 目标弧逆时针 t0 -> t1
        for pt in dst_pts[1:]:
            verts.append(pt)
            codes.append(MplPath.LINETO)
        # (d) 三次贝塞尔曲线 t1 -> s0
        verts.extend([c3, c4, p_s0])
        codes.extend([MplPath.CURVE4, MplPath.CURVE4, MplPath.CURVE4])
        verts.append(p_s0)
        codes.append(MplPath.CLOSEPOLY)

        patch = PathPatch(
            MplPath(verts, codes),
            facecolor=node_colors[s_i],
            edgecolor="#FFFFFF",
            linewidth=0.45,
            alpha=0.52,
            zorder=2,
        )
        ax.add_patch(patch)

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "chord_circos",
            "n_nodes": n_nodes,
            "n_chords": len(chords),
            "symmetric": is_symmetric,
            "total_flow": float(sum(v for _, _, v in chords)),
            "node_totals": {labels[i]: float(node_totals[i]) for i in range(n_nodes)},
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _chr_sort_key(chr_label: str) -> tuple[int, int, str]:
    clean = re.sub(r"^chr", "", str(chr_label).strip(), flags=re.IGNORECASE).upper()
    if clean.isdigit():
        return (0, int(clean), clean)
    special = {"X": 23, "Y": 24, "XY": 25, "M": 26, "MT": 26}
    if clean in special:
        return (1, special[clean], clean)
    return (2, 0, clean)


def _draw_manhattan_qq(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 GWAS / 多组学曼哈顿图 + 右上角内嵌 λ_GC QQ 子图（单 ax 兼容）。"""
    raw_points = panel.get("points")
    records: list[tuple[str, float, float, str]] = []
    if raw_points is not None:
        if not isinstance(raw_points, list) or len(raw_points) == 0:
            raise ValueError("manhattan_qq 的 points 不能为空")
        for pt in raw_points:
            if not isinstance(pt, dict):
                continue
            ch = str(pt.get("chr", pt.get("chromosome", ""))).strip()
            try:
                pos = float(pt.get("pos", pt.get("position", 0.0)))
                pv = float(pt.get("p", pt.get("pvalue", 1.0)))
            except (TypeError, ValueError):
                continue
            if not ch or not math.isfinite(pos) or not math.isfinite(pv) or pv <= 0.0 or pv > 1.0:
                continue
            lbl = str(pt.get("label", pt.get("gene", pt.get("snp", ""))) or "").strip()
            records.append((ch, pos, pv, lbl))
    else:
        chrs = panel.get("chromosomes") or []
        poss = panel.get("positions") or []
        pvs = panel.get("pvalues") or []
        lbls = panel.get("labels") or [""] * len(pvs)
        if not chrs or not (len(chrs) == len(poss) == len(pvs)):
            raise ValueError("manhattan_qq 需要非空且等长的 chromosomes / positions / pvalues，或 points 列表")
        for idx in range(len(pvs)):
            ch = str(chrs[idx]).strip()
            try:
                pos = float(poss[idx])
                pv = float(pvs[idx])
            except (TypeError, ValueError):
                continue
            if not ch or not math.isfinite(pos) or not math.isfinite(pv) or pv <= 0.0 or pv > 1.0:
                continue
            lbl = str(lbls[idx] or "").strip() if idx < len(lbls) else ""
            records.append((ch, pos, pv, lbl))

    if len(records) < 3:
        raise ValueError("manhattan_qq 至少需要 3 个有效位点（含染色体、位置与 (0, 1] 区间内的 p 值）")

    top_n = max(0, int(panel.get("top_n", 5)))
    gw_thr = float(panel.get("gw_threshold", 5e-8))
    sug_thr = float(panel.get("suggestive_threshold", 1e-5))
    gw_y = -math.log10(max(gw_thr, 1e-300))
    sug_y = -math.log10(max(sug_thr, 1e-300))

    # 按染色体自然序分组并累加物理坐标
    by_chr: dict[str, list[tuple[float, float, str]]] = {}
    for ch, pos, pv, lbl in records:
        by_chr.setdefault(ch, []).append((pos, pv, lbl))
    chr_order = sorted(by_chr.keys(), key=_chr_sort_key)

    chr_spans: list[float] = []
    for ch in chr_order:
        ps = [r[0] for r in by_chr[ch]]
        chr_spans.append(max(ps) - min(ps))
    total_raw_span = max(sum(chr_spans), 1.0)
    chr_gap = max(total_raw_span * 0.018, 1.0)

    cum_x = 0.0
    chr_centers: list[float] = []
    chr_clean_labels: list[str] = []
    all_x: list[float] = []
    all_y: list[float] = []
    all_p: list[float] = []
    all_lbl: list[str] = []
    all_chr_idx: list[int] = []

    for c_idx, ch in enumerate(chr_order):
        pts = sorted(by_chr[ch], key=lambda item: item[0])
        min_pos = pts[0][0]
        max_pos = pts[-1][0]
        span = max(max_pos - min_pos, 1.0)
        xs_chr: list[float] = []
        for pos, pv, lbl in pts:
            xv = cum_x + (pos - min_pos)
            yv = -math.log10(max(pv, 1e-300))
            xs_chr.append(xv)
            all_x.append(xv)
            all_y.append(yv)
            all_p.append(pv)
            all_lbl.append(lbl)
            all_chr_idx.append(c_idx)
        chr_centers.append(0.5 * (xs_chr[0] + xs_chr[-1]))
        chr_clean_labels.append(re.sub(r"^chr", "", ch, flags=re.IGNORECASE))
        cum_x += span + chr_gap

    x_arr = np.asarray(all_x, dtype=float)
    y_arr = np.asarray(all_y, dtype=float)
    p_arr = np.asarray(all_p, dtype=float)
    c_idx_arr = np.asarray(all_chr_idx, dtype=int)

    x_max = float(np.max(x_arr)) if x_arr.size else 1.0
    x_pad = max(x_max * 0.025, 0.5)
    y_peak = max(float(np.max(y_arr)), gw_y)
    y_top = y_peak * 1.18 + 0.5

    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")
    bg = theme.get("bg", "#FFFFFF")
    c_even = colors[0]
    c_odd = colors[1] if len(colors) > 1 else "#64748B"
    c_hit = "#C0392B"

    # 单 ax 物理隔离左右双联子轴：左 Manhattan（67%）+ 右独立 QQ（19%），永不遮挡任意显著峰
    ax.axis("off")
    mht_ax = ax.inset_axes([0.06, 0.14, 0.67, 0.76])
    qq_ax = ax.inset_axes([0.79, 0.18, 0.19, 0.68])

    # 分染色体双色交替散点
    for c_idx in range(len(chr_order)):
        mask = c_idx_arr == c_idx
        mht_ax.scatter(
            x_arr[mask],
            y_arr[mask],
            s=11,
            color=(c_even if c_idx % 2 == 0 else c_odd),
            alpha=0.82,
            edgecolors="none",
            zorder=2,
        )

    # 显著与提示参考线
    mht_ax.axhline(gw_y, color="#C0392B", linestyle="--", linewidth=1.0, alpha=0.85, zorder=3)
    mht_ax.axhline(sug_y, color="#5B7B9A", linestyle=":", linewidth=0.95, alpha=0.82, zorder=3)
    mht_ax.text(
        -x_pad * 0.4,
        gw_y + y_top * 0.015,
        r"$5\times 10^{-8}$",
        fontsize=7.2,
        color="#C0392B",
        ha="left",
        va="bottom",
        zorder=4,
    )
    mht_ax.text(
        -x_pad * 0.4,
        sug_y + y_top * 0.012,
        r"$1\times 10^{-5}$",
        fontsize=7.0,
        color="#5B7B9A",
        ha="left",
        va="bottom",
        zorder=4,
    )

    # 显著位点加亮 + 贪心防重叠标签标注
    gw_mask = p_arr <= gw_thr
    sug_mask = p_arr <= sug_thr
    n_gw = int(np.sum(gw_mask))
    n_sug = int(np.sum(sug_mask))

    if n_gw > 0:
        mht_ax.scatter(
            x_arr[gw_mask],
            y_arr[gw_mask],
            s=26,
            color=c_hit,
            edgecolors="#FFFFFF",
            linewidths=0.6,
            zorder=4,
        )

    sorted_indices = np.argsort(p_arr)
    top_hits_meta: list[dict[str, Any]] = []
    label_candidates: list[int] = []
    for idx in sorted_indices:
        i = int(idx)
        if len(top_hits_meta) < max(top_n, 5):
            top_hits_meta.append({
                "chr": chr_clean_labels[all_chr_idx[i]],
                "p": float(p_arr[i]),
                "neg_log10_p": float(y_arr[i]),
                "label": all_lbl[i],
            })
        if len(label_candidates) < top_n and (p_arr[i] <= sug_thr or len(label_candidates) < top_n):
            if all_lbl[i]:
                label_candidates.append(i)

    # 贪心边界框防重叠偏移（归一化坐标系 [0, 1]×[0, 1]）
    x_lo, x_hi = -x_pad, x_max + x_pad
    x_span = max(x_hi - x_lo, 1e-9)
    placed_boxes: list[tuple[float, float, float, float]] = []

    def _overlaps(box: tuple[float, float, float, float]) -> bool:
        bx0, by0, bx1, by1 = box
        for ox0, oy0, ox1, oy1 in placed_boxes:
            if not (bx1 < ox0 or bx0 > ox1 or by1 < oy0 or by0 > oy1):
                return True
        return False

    offsets_norm = [
        (0.0, 0.06),
        (-0.07, 0.08),
        (0.07, 0.08),
        (0.0, 0.12),
        (-0.12, 0.06),
        (0.12, 0.06),
        (-0.09, 0.14),
        (0.09, 0.14),
        (-0.16, 0.10),
    ]
    for i in label_candidates:
        px, py = float(x_arr[i]), float(y_arr[i])
        nx = (px - x_lo) / x_span
        ny = py / y_top
        txt = _sanitize(all_lbl[i])
        bw = min(0.18, max(0.065, 0.011 * len(txt) + 0.02))
        bh = 0.055
        chosen_nx, chosen_ny = nx, min(0.93, ny + 0.06)
        for dx, dy in offsets_norm:
            cx = min(max(nx + dx, bw * 0.55), 0.96 - bw * 0.55)
            cy = min(max(ny + dy, 0.08), 0.94)
            cand_box = (cx - bw * 0.5, cy - bh * 0.5, cx + bw * 0.5, cy + bh * 0.5)
            if not _overlaps(cand_box):
                chosen_nx, chosen_ny = cx, cy
                placed_boxes.append(cand_box)
                break
        else:
            placed_boxes.append((chosen_nx - bw * 0.5, chosen_ny - bh * 0.5, chosen_nx + bw * 0.5, chosen_ny + bh * 0.5))

        tx = x_lo + chosen_nx * x_span
        ty = chosen_ny * y_top
        is_ascii_gene = bool(txt) and all(ord(ch) < 128 for ch in txt)
        mht_ax.annotate(
            txt,
            xy=(px, py),
            xytext=(tx, ty),
            fontsize=7.5,
            fontweight="bold",
            fontstyle=("italic" if is_ascii_gene else "normal"),
            color=ink,
            ha="center",
            va="center",
            arrowprops={"arrowstyle": "-", "color": muted, "linewidth": 0.65, "shrinkA": 2, "shrinkB": 3},
            zorder=6,
        )

    mht_ax.set_xlim(x_lo, x_hi)
    mht_ax.set_ylim(0.0, y_top)
    mht_ax.set_xticks(chr_centers)
    mht_ax.set_xticklabels(chr_clean_labels, fontsize=7.4)
    mht_ax.set_xlabel(_sanitize(panel.get("xlabel", "Chromosome")), fontsize=9.0, color=ink)
    mht_ax.set_ylabel(_sanitize(panel.get("ylabel", r"$-\log_{10}(p)$")), fontsize=9.0, color=ink)
    mht_ax.spines["top"].set_visible(False)
    mht_ax.spines["right"].set_visible(False)
    mht_ax.grid(axis="y", linestyle="--", linewidth=0.5, alpha=0.35)

    # 右侧独立 QQ 面板 + λ_GC（X/Y 轴各自按实际极值 1.12 倍定界，45° 参考线止于 min(x_hi, y_hi)）
    p_sorted = np.sort(np.clip(p_arr, 1e-300, 1.0))
    n_var = int(p_sorted.size)
    obs_qq = -np.log10(p_sorted)
    exp_qq = -np.log10((np.arange(1, n_var + 1, dtype=float) - 0.5) / n_var)
    chi2_vals = sp_stats.chi2.ppf(1.0 - np.clip(p_arr, 1e-300, 1.0 - 1e-15), df=1)
    lambda_gc = float(np.median(chi2_vals) / 0.4549364)

    exp_max = float(np.max(exp_qq))
    obs_max = float(np.max(obs_qq))
    qq_x_hi = max(exp_max * 1.12, 2.5)
    qq_y_hi = max(obs_max * 1.12, 4.0)
    diag_hi = min(qq_x_hi, qq_y_hi)

    qq_ax.set_facecolor(bg)
    qq_ax.plot([0.0, diag_hi], [0.0, diag_hi], color="#C0392B", linestyle="--", linewidth=0.95, zorder=2)
    qq_ax.scatter(exp_qq, obs_qq, s=8, color=c_even, alpha=0.82, edgecolors="none", zorder=3)
    qq_ax.set_xlim(0.0, qq_x_hi)
    qq_ax.set_ylim(0.0, qq_y_hi)
    qq_ax.set_title("Q-Q Plot", fontsize=8.4, fontweight="bold", loc="left", pad=4, color=ink)
    qq_ax.set_xlabel("Expected", fontsize=7.2, labelpad=2.0, color=ink)
    qq_ax.set_ylabel("Observed", fontsize=7.2, labelpad=2.0, color=ink)
    qq_ax.tick_params(labelsize=6.5, length=2.4, pad=1.8)
    qq_ax.spines["top"].set_visible(False)
    qq_ax.spines["right"].set_visible(False)
    qq_ax.grid(True, linestyle="--", linewidth=0.45, alpha=0.30)
    qq_ax.text(
        0.05,
        0.94,
        f"$\\lambda_{{\\mathrm{{GC}}}} = {lambda_gc:.3f}$",
        transform=qq_ax.transAxes,
        fontsize=7.0,
        fontweight="bold",
        color=ink,
        ha="left",
        va="top",
        bbox={"boxstyle": "round,pad=0.20", "facecolor": bg, "edgecolor": "none", "alpha": 0.88},
    )

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "manhattan_qq",
            "n_variants": n_var,
            "n_chromosomes": len(chr_order),
            "n_gw_significant": n_gw,
            "n_suggestive": n_sug,
            "gw_threshold": gw_thr,
            "suggestive_threshold": sug_thr,
            "lambda_gc": lambda_gc,
            "top_hits": top_hits_meta,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_dca_calibration(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 dcurves 的临床预测模型校准曲线 + 决策曲线分析（DCA）双联图（单 ax 内嵌双子图）。"""
    raw_y = panel.get("y_true")
    raw_models = panel.get("models") or []
    if raw_y is None or not raw_models:
        raise ValueError("dca_calibration 需要非空的 y_true 与 models 列表")

    y_true = np.asarray(raw_y, dtype=float)
    if y_true.ndim != 1 or y_true.size < 10:
        raise ValueError("dca_calibration 的 y_true 至少需要 10 个有效样本")
    if not np.all(np.isin(y_true, [0.0, 1.0])):
        raise ValueError("dca_calibration 的 y_true 必须为 0/1 二分类结局")

    n_samples = int(y_true.size)
    prevalence = float(np.mean(y_true))
    n_bins = max(3, min(20, int(panel.get("n_bins", 10))))
    max_threshold = min(0.95, max(0.15, float(panel.get("max_threshold", 0.80))))

    parsed_models: list[tuple[str, np.ndarray, str]] = []
    for idx, m in enumerate(raw_models[:4]):
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or m.get("label") or f"Model {idx + 1}").strip()
        probs = np.asarray(m.get("y_prob", []), dtype=float)
        if probs.ndim != 1 or probs.size != n_samples or np.any(~np.isfinite(probs)):
            raise ValueError(f"dca_calibration 模型 {name!r} 的 y_prob 长度须与 y_true 一致且无 NaN")
        probs = np.clip(probs, 1e-6, 1.0 - 1e-6)
        col = str(m.get("color") or colors[idx % len(colors)])
        parsed_models.append((name, probs, col))

    if not parsed_models:
        raise ValueError("dca_calibration 至少需要 1 个有效预测模型")

    ink = theme.get("ink", "#1F2937")
    muted = theme.get("muted", "#6B7280")
    bg = theme.get("bg", "#FFFFFF")

    ax.axis("off")
    ax_cal = ax.inset_axes([0.06, 0.14, 0.40, 0.74])
    ax_dca = ax.inset_axes([0.56, 0.14, 0.41, 0.74])

    # 左子图：校准曲线 Calibration Curve
    ax_cal.plot([0.0, 1.0], [0.0, 1.0], color=muted, linestyle="--", linewidth=1.0, label="Ideal", zorder=2)

    pt_grid = np.linspace(0.0, max_threshold, 160)
    nb_all = prevalence - (1.0 - prevalence) * (pt_grid / (1.0 - pt_grid))
    nb_none = np.zeros_like(pt_grid)

    models_stats: list[dict[str, Any]] = []
    dca_curves: list[tuple[str, str, np.ndarray, float]] = []

    for m_idx, (m_name, y_prob, col) in enumerate(parsed_models):
        # 分位数分箱避免空箱
        quantiles = np.linspace(0.0, 1.0, n_bins + 1)
        edges = np.unique(np.quantile(y_prob, quantiles))
        if edges.size < 3:
            edges = np.linspace(0.0, 1.0, n_bins + 1)

        bin_pred: list[float] = []
        bin_obs: list[float] = []
        bin_se: list[float] = []
        bin_cnts: list[int] = []

        for b_i in range(len(edges) - 1):
            lo, hi = float(edges[b_i]), float(edges[b_i + 1])
            if b_i == len(edges) - 2:
                mask = (y_prob >= lo) & (y_prob <= hi)
            else:
                mask = (y_prob >= lo) & (y_prob < hi)
            cnt = int(np.sum(mask))
            if cnt == 0:
                continue
            mp = float(np.mean(y_prob[mask]))
            op = float(np.mean(y_true[mask]))
            se = math.sqrt(max(op * (1.0 - op), 0.0) / cnt)
            bin_pred.append(mp)
            bin_obs.append(op)
            bin_se.append(se)
            bin_cnts.append(cnt)

        brier = float(np.mean((y_prob - y_true) ** 2))
        ece = float(sum((c / n_samples) * abs(o - p) for c, o, p in zip(bin_cnts, bin_obs, bin_pred)))
        # 校准斜率（分箱加权线性斜率）
        if len(bin_pred) >= 2 and float(np.std(bin_pred)) > 1e-8:
            bp_arr = np.asarray(bin_pred, dtype=float)
            bo_arr = np.asarray(bin_obs, dtype=float)
            bw_arr = np.asarray(bin_cnts, dtype=float)
            cal_slope = float(np.polyfit(bp_arr, bo_arr, 1, w=np.sqrt(bw_arr))[0])
        else:
            cal_slope = 1.0

        ax_cal.errorbar(
            bin_pred,
            bin_obs,
            yerr=bin_se,
            fmt="-o",
            color=col,
            linewidth=1.5,
            markersize=4.5,
            capsize=2.2,
            elinewidth=0.9,
            label=f"{_sanitize(m_name)}\n  Brier={brier:.3f} · Slope={cal_slope:.2f} · ECE={ece:.3f}",
            zorder=3 + m_idx,
        )

        # 主模型底轴极低高度地毯线指示预测概率分布（y=0..0.035）
        if m_idx == 0:
            rug_pts = y_prob if y_prob.size <= 250 else np.quantile(y_prob, np.linspace(0.0, 1.0, 250))
            ax_cal.vlines(
                rug_pts,
                0.0,
                0.035,
                color=col,
                alpha=0.34,
                linewidth=0.65,
                zorder=2,
            )

        # 右子图：Vickers & Elkin 净获益公式
        nb_vals = np.empty_like(pt_grid)
        for t_i, pt in enumerate(pt_grid):
            pred_pos = y_prob >= pt
            tp = float(np.sum(pred_pos & (y_true == 1.0)))
            fp = float(np.sum(pred_pos & (y_true == 0.0)))
            nb_vals[t_i] = (tp / n_samples) - (fp / n_samples) * (pt / (1.0 - pt))

        baseline_nb = np.maximum(nb_all, nb_none)
        gain_score = float(np.mean(np.maximum(nb_vals - baseline_nb, 0.0)))
        max_nb = float(np.max(nb_vals))
        dca_curves.append((m_name, col, nb_vals, gain_score))

        models_stats.append({
            "name": m_name,
            "brier_score": brier,
            "ece": ece,
            "calibration_slope": cal_slope,
            "max_net_benefit": max_nb,
            "mean_net_benefit_gain": gain_score,
        })

    ax_cal.set_xlim(0.0, 1.0)
    ax_cal.set_ylim(0.0, 1.02)
    ax_cal.set_xlabel("Mean Predicted Probability", fontsize=8.5, color=ink)
    ax_cal.set_ylabel("Observed Event Rate", fontsize=8.5, color=ink)
    ax_cal.set_title("Calibration Curve", fontsize=9.3, fontweight="bold", loc="left", pad=5, color=ink)
    ax_cal.text(-0.14, 1.06, "a", transform=ax_cal.transAxes, fontsize=10.5, fontweight="bold", color=ink, ha="left", va="bottom")
    ax_cal.text(0.98, 0.055, "Error bars: ±1 SE", transform=ax_cal.transAxes, fontsize=6.8, color=muted, ha="right", va="bottom")
    ax_cal.spines["top"].set_visible(False)
    ax_cal.spines["right"].set_visible(False)
    ax_cal.grid(True, linestyle="--", linewidth=0.45, alpha=0.35)
    ax_cal.tick_params(labelsize=7.5)
    ax_cal.legend(
        loc="upper left",
        fontsize=6.6,
        frameon=True,
        facecolor=bg,
        framealpha=0.92,
        edgecolor="#E5E7EB",
        handlelength=1.4,
        borderpad=0.35,
        labelspacing=0.38,
    )

    # 绘制右子图 DCA
    ax_dca.plot(pt_grid, nb_all, color=muted, linestyle="-.", linewidth=1.1, label="Treat All", zorder=2)
    ax_dca.plot(pt_grid, nb_none, color=ink, linestyle="--", linewidth=1.0, label="Treat None", zorder=2)

    best_idx = max(range(len(dca_curves)), key=lambda idx: dca_curves[idx][3])
    for m_idx, (m_name, col, nb_vals, _gain) in enumerate(dca_curves):
        ax_dca.plot(
            pt_grid,
            nb_vals,
            color=col,
            linewidth=1.65 if m_idx == best_idx else 1.35,
            label=_sanitize(m_name),
            zorder=3 + m_idx,
        )

    best_name, best_col, best_nb, _ = dca_curves[best_idx]
    baseline_nb = np.maximum(nb_all, nb_none)
    ax_dca.fill_between(
        pt_grid,
        baseline_nb,
        best_nb,
        where=(best_nb > baseline_nb),
        color=best_col,
        alpha=0.10,
        interpolate=True,
        zorder=1,
    )

    dca_ymax = max(prevalence * 1.15, 0.10)
    ax_dca.set_xlim(0.0, max_threshold)
    ax_dca.set_ylim(-0.05, dca_ymax)
    ax_dca.set_xlabel("Threshold Probability", fontsize=8.5, color=ink)
    ax_dca.set_ylabel("Net Benefit", fontsize=8.5, color=ink)
    ax_dca.set_title("Decision Curve Analysis (DCA)", fontsize=9.3, fontweight="bold", loc="left", pad=5, color=ink)
    ax_dca.text(-0.14, 1.06, "b", transform=ax_dca.transAxes, fontsize=10.5, fontweight="bold", color=ink, ha="left", va="bottom")
    ax_dca.spines["top"].set_visible(False)
    ax_dca.spines["right"].set_visible(False)
    ax_dca.grid(True, linestyle="--", linewidth=0.45, alpha=0.35)
    ax_dca.tick_params(labelsize=7.5)
    ax_dca.legend(loc="upper right", fontsize=6.9, frameon=True, facecolor=bg, framealpha=0.90, edgecolor="#E5E7EB")

    title = str(panel.get("title", "")).strip()
    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": {
            "kind": "dca_calibration",
            "n_samples": n_samples,
            "prevalence": prevalence,
            "n_bins": n_bins,
            "max_threshold": max_threshold,
            "best_model": best_name,
            "models": models_stats,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _build_sequential_academic_cmap(low_hex: str, mid_hex: str, high_hex: str):
    """构建学术低饱和顺序色图（浅暖纸白 — 柔和过渡 — 深青/暖赤陶），杜绝 rainbow/jet。"""
    from matplotlib.colors import LinearSegmentedColormap

    def _to_unit(hx: str, fb: str) -> tuple[float, float, float]:
        r, g, b = palette._parse_hex(hx, fallback=fb)
        return (r / 255.0, g / 255.0, b / 255.0)

    c0 = _to_unit(low_hex, "F5F3EE")
    c1 = _to_unit(mid_hex, "C97B5A")
    c2 = _to_unit(high_hex, "7D241C")
    return LinearSegmentedColormap.from_list("yf_academic_seq", [c0, c1, c2], N=256)


def _draw_dotplot_sc(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """Scanpy/Seurat 级单细胞标志基因气泡点图（单 ax 内置双图例 + 基因通路分组色带与括号）。"""
    from matplotlib.colors import Normalize
    from matplotlib.patches import Rectangle

    cell_types_in = panel.get("cell_types") or panel.get("groups")
    genes_in = panel.get("genes") or panel.get("markers")
    raw_pct = panel.get("pct_expressed")
    raw_expr = panel.get("mean_expression")
    if not cell_types_in or not genes_in or raw_pct is None or raw_expr is None:
        raise ValueError("dotplot_sc 需要提供 cell_types、genes、pct_expressed 与 mean_expression")

    cell_types = [str(c) for c in cell_types_in]
    genes = [str(g) for g in genes_in]
    transpose = bool(panel.get("transpose", False))

    pct_mat = np.asarray(raw_pct, dtype=float)
    expr_mat = np.asarray(raw_expr, dtype=float)
    if pct_mat.ndim != 2 or expr_mat.ndim != 2:
        raise ValueError("dotplot_sc 的 pct_expressed 与 mean_expression 必须为二维矩阵")
    if pct_mat.shape != expr_mat.shape:
        raise ValueError(f"dotplot_sc 矩阵维度不一致：pct={pct_mat.shape}, expr={expr_mat.shape}")

    expected_shape = (len(cell_types), len(genes))
    if pct_mat.shape == (len(genes), len(cell_types)) and len(cell_types) != len(genes) and transpose:
        pct_mat = pct_mat.T
        expr_mat = expr_mat.T
    if pct_mat.shape != expected_shape:
        raise ValueError(
            f"dotplot_sc 矩阵维度 {pct_mat.shape} 与 (cell_types={len(cell_types)}, genes={len(genes)}) 不匹配"
        )
    if np.any(~np.isfinite(pct_mat)) or np.any(~np.isfinite(expr_mat)):
        raise ValueError("dotplot_sc 矩阵元素必须为有限数值")

    # 自动识别 0-1 或 0-100 表达比例并归一化至 [0, 100]
    pct_max_raw = float(np.max(pct_mat))
    if 0.0 <= float(np.min(pct_mat)) and pct_max_raw <= 1.0 + 1e-9:
        pct_mat = pct_mat * 100.0
    pct_mat = np.clip(pct_mat, 0.0, 100.0)

    # 可选按基因 Z-score 标准化
    is_zscore = bool(panel.get("z_score", False))
    if is_zscore:
        mu = np.mean(expr_mat, axis=0, keepdims=True)
        sd = np.std(expr_mat, axis=0, keepdims=True)
        sd = np.where(sd < 1e-9, 1.0, sd)
        expr_mat = (expr_mat - mu) / sd

    # 解析 gene_groups 并按分组重排基因列（保持分组连续）
    raw_gene_groups = panel.get("gene_groups")
    group_spans: list[tuple[str, int, int]] = []
    if raw_gene_groups:
        items: list[tuple[str, list[str]]] = []
        if isinstance(raw_gene_groups, dict):
            items = [(str(k), [str(g) for g in v]) for k, v in raw_gene_groups.items()]
        elif isinstance(raw_gene_groups, list):
            for entry in raw_gene_groups:
                if isinstance(entry, dict) and entry.get("name") and entry.get("genes"):
                    items.append((str(entry["name"]), [str(g) for g in entry["genes"]]))
                elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                    items.append((str(entry[0]), [str(g) for g in entry[1]]))
        gene_to_idx = {g: i for i, g in enumerate(genes)}
        ordered_indices: list[int] = []
        seen: set[int] = set()
        for gname, glist in items:
            span_start = len(ordered_indices)
            for g in glist:
                if g in gene_to_idx and gene_to_idx[g] not in seen:
                    ordered_indices.append(gene_to_idx[g])
                    seen.add(gene_to_idx[g])
            if len(ordered_indices) > span_start:
                group_spans.append((gname, span_start, len(ordered_indices) - 1))
        for i in range(len(genes)):
            if i not in seen:
                ordered_indices.append(i)
        if ordered_indices:
            genes = [genes[i] for i in ordered_indices]
            pct_mat = pct_mat[:, ordered_indices]
            expr_mat = expr_mat[:, ordered_indices]

    if transpose:
        row_labels = genes
        col_labels = cell_types
        disp_pct = pct_mat.T
        disp_expr = expr_mat.T
        active_group_spans: list[tuple[str, int, int]] = []
    else:
        row_labels = cell_types
        col_labels = genes
        disp_pct = pct_mat
        disp_expr = expr_mat
        active_group_spans = group_spans

    n_rows, n_cols = disp_pct.shape
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    grid_col = theme["semantic"].get("border_subtle", "#CBD5E1")
    accent_dark = theme["semantic"].get("accent_dark", colors[0] if colors else "#1F4E79")

    expr_min = float(np.min(disp_expr))
    expr_max = float(np.max(disp_expr))
    if abs(expr_max - expr_min) < 1e-9:
        expr_min -= 0.5
        expr_max += 0.5

    if is_zscore or (expr_min < 0.0 < expr_max):
        vabs = max(abs(expr_min), abs(expr_max))
        vmin = float(panel.get("vmin", -vabs))
        vmax = float(panel.get("vmax", vabs))
        cmap = _build_diverging_cmap("#1F4E79", "#F7F6F2", "#B83B2A")
        cbar_title = _sanitize(panel.get("cbar_label") or ("Z-score" if is_zscore else "Mean Expr"))
    else:
        vmin = float(panel.get("vmin", expr_min))
        vmax = float(panel.get("vmax", expr_max))
        cmap = _build_sequential_academic_cmap("#F5F3EE", "#C97B5A", "#7D241C")
        cbar_title = _sanitize(panel.get("cbar_label") or "Mean Expr")
    norm = Normalize(vmin=vmin, vmax=vmax)

    # 在单 ax 右侧预留独立图例栏，避免 fig.colorbar 破坏 figure_composer 布局
    legend_w = max(2.4, n_cols * 0.36)
    x_right = (n_cols - 0.5) + legend_w
    top_extra = 1.25 if active_group_spans else 0.15

    # 主矩阵轻柔网格与外框
    for r in range(n_rows):
        ax.plot([-0.5, n_cols - 0.5], [r, r], color=grid_col, lw=0.45, alpha=0.55, zorder=1)
    for c in range(n_cols):
        ax.plot([c, c], [-0.5, n_rows - 0.5], color=grid_col, lw=0.45, alpha=0.55, zorder=1)
    ax.add_patch(
        Rectangle(
            (-0.5, -0.5),
            n_cols,
            n_rows,
            fill=False,
            edgecolor=muted,
            linewidth=0.85,
            zorder=2,
        )
    )

    # 按行自上而下绘制气泡（row 0 在最上方）
    max_area = float(panel.get("max_dot_size", max(140.0, min(320.0, 2200.0 / max(n_rows, n_cols)))))
    xs, ys, sizes, fcolors = [], [], [], []
    for r in range(n_rows):
        y_pos = (n_rows - 1) - r
        for c in range(n_cols):
            p_val = float(disp_pct[r, c])
            if p_val <= 0.0:
                continue
            xs.append(float(c))
            ys.append(float(y_pos))
            sizes.append(max(6.0, max_area * (p_val / 100.0)))
            fcolors.append(cmap(norm(float(disp_expr[r, c]))))

    if xs:
        ax.scatter(
            xs,
            ys,
            s=sizes,
            c=fcolors,
            edgecolors="#2B303A",
            linewidths=0.6,
            zorder=4,
        )

    # 顶部基因通路分组色带与括弧标签（按物理子图宽度自适应字号与折行，彻底杜绝复合图缩窄时粘连）
    if active_group_spans:
        fig_w_in = float(ax.figure.get_figwidth()) if getattr(ax, "figure", None) is not None else 8.0
        ax_w_in = float(ax.get_position().width) * fig_w_in
        is_compact = ax_w_in < 5.0
        band_y = n_rows - 0.32
        band_h = 0.20
        bracket_y = band_y + band_h + 0.12
        for gi, (gname, c0, c1) in enumerate(active_group_spans):
            gcol = colors[gi % len(colors)] if colors else accent_dark
            ax.add_patch(
                Rectangle(
                    (c0 - 0.42, band_y),
                    (c1 - c0) + 0.84,
                    band_h,
                    facecolor=gcol,
                    edgecolor="none",
                    alpha=0.85,
                    zorder=3,
                )
            )
            ax.plot(
                [c0 - 0.35, c0 - 0.35, c1 + 0.35, c1 + 0.35],
                [bracket_y - 0.06, bracket_y, bracket_y, bracket_y - 0.06],
                color=ink,
                lw=0.8,
                zorder=4,
            )
            col_span = (c1 - c0) + 1
            raw_lbl = _sanitize(gname)
            disp_lbl = raw_lbl
            if (is_compact or col_span <= 2) and len(raw_lbl) > 7:
                if " / " in raw_lbl:
                    disp_lbl = raw_lbl.replace(" / ", "/\n", 1)
                elif " " in raw_lbl:
                    disp_lbl = raw_lbl.replace(" ", "\n", 1)
            g_fs = 6.2 if is_compact else (7.0 if col_span == 1 and len(raw_lbl) > 4 else 7.6)
            ax.text(
                (c0 + c1) / 2.0,
                bracket_y + 0.09,
                disp_lbl,
                ha="center",
                va="bottom",
                fontsize=g_fs,
                fontweight="bold",
                linespacing=0.95,
                color=ink,
                zorder=5,
            )

    # 右侧独立图例栏：上半部尺寸图例（高区 62%–96%）与下半部色彩条（低区 4%–38%）间留 ≥24% 安全隔离走廊
    fig_w_in = float(ax.figure.get_figwidth()) if getattr(ax, "figure", None) is not None else 8.0
    ax_w_in = float(ax.get_position().width) * fig_w_in
    is_compact_leg = ax_w_in < 5.0
    leg_x0 = (n_cols - 0.5) + max(0.45, legend_w * 0.18)
    y_top_leg = n_rows - 0.52
    y_bot_leg = -0.40
    y_span_leg = max(2.6, y_top_leg - y_bot_leg)

    # 尺寸图例（严格收束在上半 36% 区间，绝不向下侵占 Colorbar 标题）
    sz_title_y = y_top_leg + 0.12
    sz_hi = y_top_leg - 0.14 * y_span_leg * 0.5
    sz_lo = y_bot_leg + y_span_leg * 0.62
    ax.text(
        leg_x0,
        sz_title_y,
        _sanitize(panel.get("size_label") or "% Expressed"),
        ha="left",
        va="bottom",
        fontsize=6.8 if is_compact_leg else 7.5,
        fontweight="bold",
        color=ink,
    )
    pct_levels = [25, 50, 75, 100]
    size_ys = np.linspace(sz_hi, sz_lo, len(pct_levels))
    dot_x = leg_x0 + max(0.32, legend_w * 0.16)
    lbl_x = dot_x + max(0.44, legend_w * 0.25)
    leg_scale = 0.72 if is_compact_leg else 1.0
    for pv, sy in zip(pct_levels, size_ys):
        ax.scatter(
            [dot_x],
            [float(sy)],
            s=[max(5.0, max_area * leg_scale * (pv / 100.0))],
            c=["#8E9AAF"],
            edgecolors="#2B303A",
            linewidths=0.6,
            zorder=5,
        )
        ax.text(lbl_x, float(sy), f"{pv}%", ha="left", va="center", fontsize=6.6 if is_compact_leg else 7.3, color=muted)

    # 独立色彩条（严格位于下半 34% 区间，标题与上方 100% 气泡间保持充裕空白）
    cb_top = y_bot_leg + y_span_leg * 0.36
    cb_bot = y_bot_leg + 0.04
    cb_h = max(0.70, cb_top - cb_bot)
    cb_w = max(0.28, legend_w * 0.14)
    ax.text(
        leg_x0,
        cb_top + 0.12,
        cbar_title,
        ha="left",
        va="bottom",
        fontsize=6.8 if is_compact_leg else 7.5,
        fontweight="bold",
        color=ink,
    )
    n_steps = 48
    step_h = cb_h / n_steps
    for s_i in range(n_steps):
        frac = (s_i + 0.5) / n_steps
        val = vmin + frac * (vmax - vmin)
        ax.add_patch(
            Rectangle(
                (leg_x0, cb_bot + s_i * step_h),
                cb_w,
                step_h * 1.05,
                facecolor=cmap(norm(val)),
                edgecolor="none",
                zorder=4,
            )
        )
    ax.add_patch(
        Rectangle(
            (leg_x0, cb_bot),
            cb_w,
            cb_h,
            fill=False,
            edgecolor=muted,
            linewidth=0.7,
            zorder=5,
        )
    )
    cb_lbl_x = leg_x0 + cb_w + max(0.16, legend_w * 0.09)
    for frac, val in ((0.0, vmin), (0.5, (vmin + vmax) / 2.0), (1.0, vmax)):
        ty = cb_bot + frac * cb_h
        ax.plot([leg_x0 + cb_w, leg_x0 + cb_w + 0.06], [ty, ty], color=muted, lw=0.65, zorder=5)
        ax.text(
            cb_lbl_x,
            ty,
            f"{val:.1f}".replace("-", "\u2212"),
            ha="left",
            va="center",
            fontsize=7.2,
            color=muted,
        )

    ax.set_xlim(-0.62, x_right)
    ax.set_ylim(-0.62, n_rows - 0.5 + top_extra)
    ax.set_xticks(range(n_cols))
    ax.set_xticklabels(
        [_sanitize(c) for c in col_labels],
        rotation=38 if n_cols >= 5 else 0,
        ha="right" if n_cols >= 5 else "center",
        fontsize=8.2,
        color=ink,
        fontstyle="italic" if not transpose else "normal",
    )
    ax.set_yticks(range(n_rows))
    ax.set_yticklabels([_sanitize(r) for r in reversed(row_labels)], fontsize=8.3, color=ink)
    ax.tick_params(axis="both", which="both", length=0, pad=5)
    for sp in ("top", "right", "bottom", "left"):
        ax.spines[sp].set_visible(False)

    if panel.get("xlabel"):
        ax.set_xlabel(_sanitize(panel["xlabel"]), fontsize=8.8, color=ink, labelpad=5)
    if panel.get("ylabel"):
        ax.set_ylabel(_sanitize(panel["ylabel"]), fontsize=8.8, color=ink, labelpad=5)
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=10)

    return {
        "stats": {
            "kind": "dotplot_sc",
            "n_cell_types": len(cell_types),
            "n_genes": len(genes),
            "max_pct": round(float(np.max(pct_mat)), 4),
            "expr_range": [round(float(np.min(expr_mat)), 4), round(float(np.max(expr_mat)), 4)],
            "transposed": transpose,
            "n_groups": len(active_group_spans),
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _rcs_harrell_basis(x: np.ndarray, knots: np.ndarray) -> np.ndarray:
    """Harrell 限制性立方样条截断三次幂基函数（norm=2），返回形状 (n, k-1)。"""
    x = np.asarray(x, dtype=float)
    t = np.asarray(knots, dtype=float)
    k = len(t)
    if k < 3:
        raise ValueError("RCS 样条至少需要 3 个节点")
    denom = max((t[-1] - t[0]) ** 2, 1e-12)
    tk_diff = max(t[-1] - t[-2], 1e-12)
    cols = [x.copy()]
    u_km1 = np.maximum(x - t[-2], 0.0) ** 3
    u_k = np.maximum(x - t[-1], 0.0) ** 3
    for j in range(k - 2):
        u_j = np.maximum(x - t[j], 0.0) ** 3
        b_j = (
            u_j
            - u_km1 * ((t[-1] - t[j]) / tk_diff)
            + u_k * ((t[-2] - t[j]) / tk_diff)
        ) / denom
        cols.append(b_j)
    return np.column_stack(cols)


def _fit_logistic_irls(X: np.ndarray, y: np.ndarray, max_iter: int = 50, tol: float = 1e-8) -> tuple[np.ndarray, np.ndarray, float]:
    """纯 NumPy Logistic 回归 IRLS（牛顿-拉夫逊），返回 (beta, cov, log_likelihood)。"""
    n, p = X.shape
    beta = np.zeros(p, dtype=float)
    p_bar = float(np.clip(np.mean(y), 1e-4, 1.0 - 1e-4))
    beta[0] = math.log(p_bar / (1.0 - p_bar))
    ridge = np.eye(p, dtype=float) * 1e-8
    ridge[0, 0] = 0.0

    for _ in range(max_iter):
        eta = np.clip(X @ beta, -30.0, 30.0)
        mu = 1.0 / (1.0 + np.exp(-eta))
        w = np.clip(mu * (1.0 - mu), 1e-9, None)
        grad = X.T @ (y - mu)
        hess = (X.T * w) @ X + ridge
        try:
            step = np.linalg.solve(hess, grad)
        except np.linalg.LinAlgError:
            step = np.linalg.lstsq(hess, grad, rcond=None)[0]
        beta = beta + step
        if float(np.max(np.abs(step))) < tol:
            break

    eta = np.clip(X @ beta, -30.0, 30.0)
    mu = 1.0 / (1.0 + np.exp(-eta))
    w = np.clip(mu * (1.0 - mu), 1e-9, None)
    hess = (X.T * w) @ X + ridge
    cov = np.linalg.pinv(hess)
    ll = float(np.sum(y * np.log(np.clip(mu, 1e-12, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - mu, 1e-12, 1.0))))
    return beta, cov, ll


def _draw_rcs_spline(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """R rms 级限制性立方样条（Restricted Cubic Spline）非线性剂量-反应曲线。"""
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    grid_col = theme["semantic"].get("border_subtle", "#CBD5E1")
    curve_col = colors[0] if colors else theme["semantic"].get("accent_dark", "#1F4E79")
    hist_col = colors[1] if len(colors) > 1 else "#8A9BAE"

    has_prefit = all(panel.get(k) is not None for k in ("x_grid", "estimate", "ci_low", "ci_high"))
    has_raw = panel.get("x") is not None and panel.get("y") is not None
    if not has_prefit and not has_raw:
        raise ValueError("rcs_spline 需要提供原始数据 (x, y) 或预拟合曲线 (x_grid, estimate, ci_low, ci_high)")

    p_overall: float | None = None
    p_nonlinear: float | None = None
    knots_arr: np.ndarray
    x_samples: np.ndarray | None = None

    if has_raw:
        x_arr = np.asarray(panel["x"], dtype=float)
        y_arr = np.asarray(panel["y"], dtype=float)
        mask = np.isfinite(x_arr) & np.isfinite(y_arr)
        x_arr = x_arr[mask]
        y_arr = y_arr[mask]
        if len(x_arr) < 12:
            raise ValueError("rcs_spline 原始拟合至少需要 12 个有效观测样本")
        x_samples = x_arr
        n_samples = int(len(x_arr))

        if panel.get("knots") is not None:
            knots_arr = np.sort(np.asarray(panel["knots"], dtype=float))
        else:
            n_knots = int(panel.get("n_knots", 4))
            n_knots = max(3, min(7, n_knots))
            q_map = {
                3: [0.10, 0.50, 0.90],
                4: [0.05, 0.35, 0.65, 0.95],
                5: [0.05, 0.275, 0.50, 0.725, 0.95],
            }
            qs = q_map.get(n_knots, list(np.linspace(0.05, 0.95, n_knots)))
            knots_arr = np.quantile(x_arr, qs)
            # 防止重尾/离散值导致节点重复
            if len(np.unique(np.round(knots_arr, 9))) < 3:
                knots_arr = np.linspace(float(np.min(x_arr)), float(np.max(x_arr)), n_knots)
        n_knots = int(len(knots_arr))

        ref_x = float(panel.get("ref_x", float(np.median(x_arr))))
        outcome_type = str(panel.get("outcome_type", "auto")).lower().strip()
        uniq_y = np.unique(y_arr)
        is_binary = outcome_type in ("binary", "logistic", "or", "hr") or (
            outcome_type == "auto" and len(uniq_y) == 2 and set(uniq_y.tolist()).issubset({0.0, 1.0})
        )

        B_obs = _rcs_harrell_basis(x_arr, knots_arr)
        X_full = np.column_stack([np.ones(n_samples), B_obs])
        X_lin = np.column_stack([np.ones(n_samples), B_obs[:, 0]])
        X_null = np.ones((n_samples, 1))

        lo_q = float(np.quantile(x_arr, 0.01))
        hi_q = float(np.quantile(x_arr, 0.99))
        if hi_q <= lo_q:
            lo_q, hi_q = float(np.min(x_arr)), float(np.max(x_arr))
        x_grid = np.linspace(lo_q, hi_q, 200)
        B_grid = _rcs_harrell_basis(x_grid, knots_arr)
        B_ref = _rcs_harrell_basis(np.array([ref_x]), knots_arr)[0]
        Delta = B_grid - B_ref[None, :]

        if is_binary:
            beta_full, cov_full, ll_full = _fit_logistic_irls(X_full, y_arr)
            _, _, ll_lin = _fit_logistic_irls(X_lin, y_arr)
            _, _, ll_null = _fit_logistic_irls(X_null, y_arr)

            df_overall = max(1, n_knots - 1)
            df_nonlin = max(1, n_knots - 2)
            lrt_overall = max(0.0, 2.0 * (ll_full - ll_null))
            lrt_nonlin = max(0.0, 2.0 * (ll_full - ll_lin))
            p_overall = float(sp_stats.chi2.sf(lrt_overall, df=df_overall))
            p_nonlinear = float(sp_stats.chi2.sf(lrt_nonlin, df=df_nonlin))

            log_or = Delta @ beta_full[1:]
            cov_b = cov_full[1:, 1:]
            se_log_or = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", Delta, cov_b, Delta), 0.0))
            # 放宽数值防溢出护栏至 ±20，绝不在可视区内部人为硬截断成平顶折线
            estimate = np.exp(np.clip(log_or, -20.0, 20.0))
            ci_low = np.exp(np.clip(log_or - 1.96 * se_log_or, -20.0, 20.0))
            ci_high = np.exp(np.clip(log_or + 1.96 * se_log_or, -20.0, 20.0))
            ref_value = float(panel.get("ref_value", 1.0))
            default_ylabel = "Odds Ratio (95% CI)"
            mode_str = "raw_logistic"
        else:
            beta_full, _, _, _ = np.linalg.lstsq(X_full, y_arr, rcond=None)
            rss_full = float(np.sum((y_arr - X_full @ beta_full) ** 2))
            beta_lin, _, _, _ = np.linalg.lstsq(X_lin, y_arr, rcond=None)
            rss_lin = float(np.sum((y_arr - X_lin @ beta_lin) ** 2))
            rss_null = float(np.sum((y_arr - np.mean(y_arr)) ** 2))

            df_resid = max(1, n_samples - X_full.shape[1])
            sigma2 = rss_full / df_resid
            cov_full = sigma2 * np.linalg.pinv(X_full.T @ X_full)

            df_overall = max(1, n_knots - 1)
            df_nonlin = max(1, n_knots - 2)
            f_overall = max(0.0, ((rss_null - rss_full) / df_overall) / max(sigma2, 1e-12))
            f_nonlin = max(0.0, ((rss_lin - rss_full) / df_nonlin) / max(sigma2, 1e-12))
            p_overall = float(sp_stats.f.sf(f_overall, df_overall, df_resid))
            p_nonlinear = float(sp_stats.f.sf(f_nonlin, df_nonlin, df_resid))

            estimate = Delta @ beta_full[1:]
            cov_b = cov_full[1:, 1:]
            se_est = np.sqrt(np.maximum(np.einsum("ij,jk,ik->i", Delta, cov_b, Delta), 0.0))
            t_crit = float(sp_stats.t.ppf(0.975, df=df_resid))
            ci_low = estimate - t_crit * se_est
            ci_high = estimate + t_crit * se_est
            ref_value = float(panel.get("ref_value", 0.0))
            default_ylabel = "Outcome Difference (95% CI)"
            mode_str = "raw_linear"
    else:
        x_grid = np.asarray(panel["x_grid"], dtype=float)
        estimate = np.asarray(panel["estimate"], dtype=float)
        ci_low = np.asarray(panel["ci_low"], dtype=float)
        ci_high = np.asarray(panel["ci_high"], dtype=float)
        if not (len(x_grid) == len(estimate) == len(ci_low) == len(ci_high) and len(x_grid) >= 3):
            raise ValueError("rcs_spline 预拟合输入长度必须一致且至少包含 3 个点")
        order = np.argsort(x_grid)
        x_grid = x_grid[order]
        estimate = estimate[order]
        ci_low = ci_low[order]
        ci_high = ci_high[order]
        if panel.get("x_samples") is not None:
            x_samples = np.asarray(panel["x_samples"], dtype=float)
            x_samples = x_samples[np.isfinite(x_samples)]
        n_samples = int(len(x_samples)) if x_samples is not None else int(panel.get("n_samples", len(x_grid)))
        if panel.get("knots") is not None:
            knots_arr = np.sort(np.asarray(panel["knots"], dtype=float))
        else:
            n_k = max(3, int(panel.get("n_knots", 4)))
            knots_arr = np.quantile(x_samples if (x_samples is not None and len(x_samples) >= n_k) else x_grid, np.linspace(0.05, 0.95, n_k))
        n_knots = int(len(knots_arr))
        ref_x = float(panel["ref_x"]) if panel.get("ref_x") is not None else float(np.median(x_samples if (x_samples is not None and len(x_samples) > 0) else x_grid))
        ref_value = float(panel.get("ref_value", 1.0 if float(np.min(ci_low)) >= 0.0 else 0.0))
        p_overall = float(panel["p_overall"]) if panel.get("p_overall") is not None else None
        p_nonlinear = float(panel["p_nonlinear"]) if panel.get("p_nonlinear") is not None else None
        default_ylabel = "Hazard Ratio (95% CI)" if abs(ref_value - 1.0) < 1e-6 else "Estimate (95% CI)"
        mode_str = "prefit"

    # 判定是否启用顶刊标准对数纵轴（OR/HR 动态跨度较大时避免 OR=1.0 被压扁在 0 轴上，且由坐标轴边界自然裁剪而非值域平顶截断）
    explicit_yscale = str(panel.get("yscale") or "").strip().lower()
    is_ratio_scale = abs(ref_value - 1.0) < 1e-6 and bool(np.all(estimate > 0.0)) and bool(np.all(ci_low > 0.0))
    est_ratio_span = (float(np.max(estimate)) / max(1e-6, float(np.min(estimate)))) if is_ratio_scale else 1.0
    use_log_y = (
        explicit_yscale == "log"
        or (explicit_yscale != "linear" and is_ratio_scale and est_ratio_span >= 5.0)
    )

    if use_log_y:
        ax.set_yscale("log")
        # 基于主曲线 2%–98% 区间及主体 CI 自动定界，极端尾部置信带经坐标轴边界平滑裁剪，绝不产生画布内平顶折角
        est_lo = max(1e-3, float(min(np.min(estimate), ref_value)))
        est_hi = float(max(np.max(estimate), ref_value))
        ci_hi_p90 = float(np.quantile(ci_high, 0.90))
        y_top = max(est_hi * 2.2, min(ci_hi_p90 * 1.35, est_hi * 6.0))
        y_curve_bot = max(0.05, min(est_lo * 0.55, float(np.quantile(ci_low, 0.08)) * 0.85))
        # 在曲线下方按对数几何比例留出 32% 空间给柔和直方图，确保 OR=1.0 舒展居中
        log_span = max(0.6, math.log10(y_top) - math.log10(y_curve_bot))
        y_bottom = 10.0 ** (math.log10(y_curve_bot) - log_span * 0.36)
        hist_cap_y = 10.0 ** (math.log10(y_bottom) + (math.log10(y_top) - math.log10(y_bottom)) * 0.24)
    else:
        y_data_min = float(min(np.min(ci_low), np.min(estimate), ref_value))
        y_data_max = float(max(np.max(ci_high), np.max(estimate), ref_value))
        y_span = max(y_data_max - y_data_min, 0.4)
        y_bottom = y_data_min - y_span * 0.22
        y_top = y_data_max + y_span * 0.16
        hist_cap_y = y_bottom + (y_top - y_bottom) * 0.24

    # 底层柔和样本分布直方图（直接绘于主 ax 底部 24% 区间，绝不破坏单 ax 结构）
    if x_samples is not None and len(x_samples) >= 5:
        n_bins = min(28, max(10, int(round(math.sqrt(len(x_samples))))))
        counts, edges = np.histogram(
            x_samples,
            bins=n_bins,
            range=(float(x_grid[0]), float(x_grid[-1])),
        )
        max_cnt = float(np.max(counts)) if len(counts) else 0.0
        if max_cnt > 0:
            if use_log_y:
                log_bot = math.log10(y_bottom)
                log_cap = math.log10(hist_cap_y)
                bar_tops = np.power(10.0, log_bot + (counts / max_cnt) * (log_cap - log_bot))
                bar_h = np.maximum(0.0, bar_tops - y_bottom)
            else:
                bar_h = (counts / max_cnt) * (hist_cap_y - y_bottom)
            ax.bar(
                edges[:-1],
                bar_h,
                width=np.diff(edges) * 0.92,
                bottom=y_bottom,
                align="edge",
                color=hist_col,
                alpha=0.22,
                edgecolor="none",
                zorder=1,
            )

    # 参考水平线与参考点竖线
    ax.axhline(ref_value, color=muted, linestyle="--", linewidth=0.95, alpha=0.85, zorder=2)
    ax.axvline(ref_x, color=muted, linestyle=":", linewidth=0.9, alpha=0.75, zorder=2)

    # 95% 置信带与主样条曲线（clip_on=True 由轴边界平滑裁剪）
    ax.fill_between(x_grid, ci_low, ci_high, color=curve_col, alpha=0.22, linewidth=0.0, clip_on=True, zorder=3)
    ax.plot(x_grid, estimate, color=curve_col, linewidth=2.2, clip_on=True, zorder=5)
    ax.scatter([ref_x], [ref_value], s=36, color="#FFFFFF", edgecolors=curve_col, linewidths=1.5, zorder=6)

    # 节点微标（贴底轴上方）
    for kv in knots_arr:
        if x_grid[0] <= kv <= x_grid[-1]:
            tick_top = (
                10.0 ** (math.log10(y_bottom) + (math.log10(y_top) - math.log10(y_bottom)) * 0.032)
                if use_log_y
                else y_bottom + (y_top - y_bottom) * 0.03
            )
            ax.plot([kv, kv], [y_bottom, tick_top], color=ink, lw=0.85, alpha=0.55, zorder=4)

    # 自动选择顶部最空旷象限（左/中/右比较，避免压到左右两翼高耸的 U 型 CI 带）
    def _fmt_rcs_p(label_tex: str, pv: float | None) -> str:
        if pv is None or not math.isfinite(pv):
            return f"${label_tex} = \\mathrm{{N/A}}$"
        if pv < 0.001:
            return f"${label_tex} < 0.001$"
        if pv < 0.01:
            return f"${label_tex} = {pv:.4f}$"
        return f"${label_tex} = {pv:.3f}$"

    stat_lines = [
        _fmt_rcs_p(r"P_{\mathrm{overall}}", p_overall),
        _fmt_rcs_p(r"P_{\mathrm{nonlinear}}", p_nonlinear),
        f"$k = {n_knots}$ knots (ref = {ref_x:.2f})",
    ]
    n_g = len(x_grid)
    q1, q2 = max(1, n_g // 3), max(2, (2 * n_g) // 3)
    left_peak = float(np.max(ci_high[:q1]))
    mid_peak = float(np.max(ci_high[q1:q2]))
    right_peak = float(np.max(ci_high[q2:]))
    if mid_peak <= left_peak and mid_peak <= right_peak:
        tx_pos, tx_ha = 0.50, "center"
    elif left_peak <= right_peak:
        tx_pos, tx_ha = 0.04, "left"
    else:
        tx_pos, tx_ha = 0.96, "right"
    ax.text(
        tx_pos,
        0.95,
        "\n".join(stat_lines),
        transform=ax.transAxes,
        ha=tx_ha,
        va="top",
        fontsize=7.9,
        color=ink,
        bbox={
            "boxstyle": "round,pad=0.36",
            "facecolor": "#FFFFFF",
            "edgecolor": grid_col,
            "alpha": 0.92,
            "linewidth": 0.8,
        },
        zorder=7,
    )

    ax.set_xlim(float(x_grid[0]), float(x_grid[-1]))
    ax.set_ylim(y_bottom, y_top)
    if use_log_y:
        from matplotlib.ticker import FixedFormatter, FixedLocator, NullLocator

        cand_ticks = [0.1, 0.25, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000]
        vis_ticks = [t for t in cand_ticks if y_bottom * 1.02 <= t <= y_top * 0.99]
        if len(vis_ticks) >= 3:
            ax.yaxis.set_major_locator(FixedLocator(vis_ticks))
            ax.yaxis.set_major_formatter(FixedFormatter([f"{t:g}" for t in vis_ticks]))
            ax.yaxis.set_minor_locator(NullLocator())
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(muted)
    ax.spines["bottom"].set_color(muted)
    ax.grid(axis="y", color=grid_col, linestyle=":", linewidth=0.55, alpha=0.65)
    ax.tick_params(colors=ink, labelsize=8.3)
    ax.set_xlabel(_sanitize(panel.get("xlabel") or "Exposure"), fontsize=9.0, color=ink)
    ax.set_ylabel(_sanitize(panel.get("ylabel") or default_ylabel), fontsize=9.0, color=ink)
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=8)

    return {
        "stats": {
            "kind": "rcs_spline",
            "n_samples": n_samples,
            "n_knots": n_knots,
            "knots": [round(float(k), 4) for k in knots_arr],
            "ref_x": round(float(ref_x), 4),
            "ref_value": round(float(ref_value), 4),
            "p_overall": round(float(p_overall), 6) if (p_overall is not None and math.isfinite(p_overall)) else None,
            "p_nonlinear": round(float(p_nonlinear), 6) if (p_nonlinear is not None and math.isfinite(p_nonlinear)) else None,
            "mode": mode_str,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_nomogram(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """R rms::nomogram 级临床预测模型列线图（严格 0–100 Points 等比例对齐 + Total Points + 风险/生存概率映射轴）。"""
    predictors_in = panel.get("predictors")
    if not isinstance(predictors_in, list) or len(predictors_in) == 0:
        raise ValueError("nomogram 需要提供非空的 predictors 列表")

    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    accent_dark = colors[0] if colors else theme["semantic"].get("accent_dark", "#1F4E79")
    accent_warm = colors[1] if len(colors) > 1 else "#B85D3B"

    parsed: list[dict[str, Any]] = []
    for idx, p in enumerate(predictors_in):
        if not isinstance(p, dict):
            raise ValueError(f"nomogram predictors[{idx}] 必须为字典")
        name = str(p.get("name") or f"Var {idx + 1}")
        coef = float(p.get("coef", 0.0))
        if p.get("levels") is not None:
            raw_lvls = p["levels"]
            lvls: list[tuple[str, float]] = []
            if isinstance(raw_lvls, dict):
                lvls = [(str(k), float(v)) for k, v in raw_lvls.items()]
            elif isinstance(raw_lvls, list):
                for item in raw_lvls:
                    if isinstance(item, dict):
                        lvls.append((str(item.get("label", item.get("name", ""))), float(item.get("value", 0.0))))
                    elif isinstance(item, (list, tuple)) and len(item) >= 2:
                        lvls.append((str(item[0]), float(item[1])))
            if len(lvls) < 2:
                raise ValueError(f"nomogram 分类变量 {name!r} 至少需要 2 个 levels")
            lps = [coef * v for _, v in lvls]
            lp_min, lp_max = min(lps), max(lps)
            parsed.append({
                "name": name,
                "kind": "categorical",
                "coef": coef,
                "levels": lvls,
                "lp_min": lp_min,
                "lp_max": lp_max,
                "span": lp_max - lp_min,
            })
        elif p.get("range") is not None:
            rng = p["range"]
            if not isinstance(rng, (list, tuple)) or len(rng) != 2:
                raise ValueError(f"nomogram 连续变量 {name!r} 的 range 必须为 [min, max]")
            vmin, vmax = float(rng[0]), float(rng[1])
            if vmin == vmax:
                raise ValueError(f"nomogram 连续变量 {name!r} 的 range 不可相等")
            if p.get("ticks") is not None:
                ticks = [float(t) for t in p["ticks"]]
            elif p.get("step") is not None and float(p["step"]) > 0:
                step = float(p["step"])
                n_t = int(math.floor((vmax - vmin) / step + 1e-9)) + 1
                ticks = [vmin + i * step for i in range(min(n_t, 25))]
            else:
                ticks = list(np.linspace(vmin, vmax, 6))
            lp_a, lp_b = coef * vmin, coef * vmax
            lp_min, lp_max = min(lp_a, lp_b), max(lp_a, lp_b)
            parsed.append({
                "name": name,
                "kind": "continuous",
                "coef": coef,
                "vmin": vmin,
                "vmax": vmax,
                "ticks": ticks,
                "lp_min": lp_min,
                "lp_max": lp_max,
                "span": lp_max - lp_min,
            })
        else:
            raise ValueError(f"nomogram 变量 {name!r} 需要提供 range 或 levels")

    max_span = max(item["span"] for item in parsed)
    if max_span <= 1e-12:
        raise ValueError("nomogram 所有预测变量的线性贡献跨度均为 0，无法映射 Points")

    points_per_unit = 100.0 / max_span
    intercept = float(panel.get("intercept", 0.0))
    lp_base = intercept + sum(item["lp_min"] for item in parsed)
    max_total_points = sum(item["span"] * points_per_unit for item in parsed)
    # 向上取整至 10 或 20 的整数倍作为 Total Points 满刻度
    step_tot = 20.0 if max_total_points > 160.0 else 10.0
    total_axis_max = max(100.0, math.ceil(max_total_points / step_tot) * step_tot)

    # 解析 outcome_scales
    raw_scales = panel.get("outcome_scales")
    model_kind = str(panel.get("kind", "logistic")).lower().strip()
    scales: list[dict[str, Any]] = []
    if isinstance(raw_scales, list) and raw_scales:
        for sc in raw_scales:
            if isinstance(sc, dict):
                scales.append(dict(sc))
    else:
        b_surv = panel.get("baseline_surv")
        if model_kind == "cox":
            if isinstance(b_surv, dict) and b_surv:
                for lbl, s0 in b_surv.items():
                    scales.append({"label": str(lbl), "kind": "cox", "baseline_surv": float(s0)})
            elif isinstance(b_surv, (int, float)):
                scales.append({"label": "Predicted Survival", "kind": "cox", "baseline_surv": float(b_surv)})
            else:
                scales.extend([
                    {"label": "1-Year Survival", "kind": "cox", "baseline_surv": 0.90},
                    {"label": "3-Year Survival", "kind": "cox", "baseline_surv": 0.78},
                    {"label": "5-Year Survival", "kind": "cox", "baseline_surv": 0.65},
                ])
        else:
            scales.append({"label": "Predicted Risk", "kind": "logistic"})

    # 组装自上而下的行顺序：Points -> predictors -> Total Points -> outcome_scales
    all_row_labels = ["Points"] + [p["name"] for p in parsed] + ["Total Points"] + [str(s.get("label", "Risk")) for s in scales]
    n_rows = len(all_row_labels)
    y_coords = [float(n_rows - 1 - i) for i in range(n_rows)]

    # 左侧留足边距，绝不裁切变量名
    max_lbl_len = max(len(lbl) for lbl in all_row_labels)
    left_margin = max(26.0, min(52.0, max_lbl_len * 2.0 + 7.0))

    def _draw_axis_ticks(
        y: float,
        ticks_xy: list[tuple[float, str]],
        line_col: str,
        x_start: float,
        x_end: float,
        *,
        stagger_min_dx: float = 5.2,
        tick_up: bool = True,
    ) -> None:
        ax.plot([x_start, x_end], [y, y], color=line_col, lw=1.15, zorder=3)
        ordered = sorted(ticks_xy, key=lambda kv: kv[0])
        last_x_above = -1e9
        last_x_below = -1e9
        for tx, tlbl in ordered:
            # 决定标签放上方还是错位到下方，防止相邻刻度文字重叠
            if tx - last_x_above >= stagger_min_dx:
                direction = 1.0 if tick_up else -1.0
                last_x_above = tx
                va = "bottom" if direction > 0 else "top"
            elif tx - last_x_below >= stagger_min_dx:
                direction = -1.0 if tick_up else 1.0
                last_x_below = tx
                va = "bottom" if direction > 0 else "top"
            else:
                continue
            ax.plot([tx, tx], [y, y + direction * 0.13], color=line_col, lw=0.85, zorder=3)
            ax.text(
                tx,
                y + direction * 0.17,
                _sanitize(tlbl),
                ha="center",
                va=va,
                fontsize=7.3,
                color=ink,
                zorder=4,
            )

    # 1. 顶栏 0–100 Points 标尺
    y_pts = y_coords[0]
    ax.text(-3.2, y_pts, "Points", ha="right", va="center", fontsize=8.8, fontweight="bold", color=accent_dark)
    pts_ticks = [(float(v), str(v)) for v in range(0, 101, 10)]
    _draw_axis_ticks(y_pts, pts_ticks, accent_dark, 0.0, 100.0, stagger_min_dx=4.0, tick_up=True)
    for minor_v in range(5, 100, 10):
        ax.plot([minor_v, minor_v], [y_pts, y_pts + 0.07], color=accent_dark, lw=0.6, alpha=0.7, zorder=3)

    # 2. 各预测变量轴（等比例对齐到 0–100）
    for idx, item in enumerate(parsed):
        y_row = y_coords[1 + idx]
        ax.text(-3.2, y_row, _sanitize(item["name"]), ha="right", va="center", fontsize=8.4, color=ink)
        span_pts = item["span"] * points_per_unit
        if item["kind"] == "continuous":
            t_pairs: list[tuple[float, str]] = []
            for tv in item["ticks"]:
                pt = (item["coef"] * tv - item["lp_min"]) * points_per_unit
                if -0.1 <= pt <= span_pts + 0.1:
                    lbl = f"{tv:g}".replace("-", "\u2212")
                    t_pairs.append((float(np.clip(pt, 0.0, 100.0)), lbl))
            _draw_axis_ticks(y_row, t_pairs, ink, 0.0, span_pts, stagger_min_dx=5.5, tick_up=True)
        else:
            t_pairs = []
            for lv_name, lv_val in item["levels"]:
                pt = (item["coef"] * lv_val - item["lp_min"]) * points_per_unit
                t_pairs.append((float(np.clip(pt, 0.0, 100.0)), lv_name))
            _draw_axis_ticks(y_row, t_pairs, ink, 0.0, span_pts, stagger_min_dx=7.5, tick_up=True)

    # 3. Total Points 标尺（映射至 [0, 100] 水平坐标）
    y_tot = y_coords[1 + len(parsed)]
    ax.text(-3.2, y_tot, "Total Points", ha="right", va="center", fontsize=8.8, fontweight="bold", color=accent_dark)
    n_tot_ticks = min(11, max(5, int(round(total_axis_max / step_tot)) + 1))
    tot_vals = np.linspace(0.0, total_axis_max, n_tot_ticks)
    tot_pairs = [(float(tv / total_axis_max * 100.0), f"{tv:.0f}") for tv in tot_vals]
    _draw_axis_ticks(y_tot, tot_pairs, accent_dark, 0.0, 100.0, stagger_min_dx=5.0, tick_up=True)

    # 4. 结局概率/生存率映射轴
    outcome_scale_summaries: list[dict[str, Any]] = []
    default_probs = [0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95]
    for s_idx, sc in enumerate(scales):
        y_sc = y_coords[2 + len(parsed) + s_idx]
        sc_lbl = str(sc.get("label") or f"Outcome {s_idx + 1}")
        sc_kind = str(sc.get("kind") or model_kind or "logistic").lower().strip()
        ax.text(-3.2, y_sc, _sanitize(sc_lbl), ha="right", va="center", fontsize=8.5, fontweight="bold", color=accent_warm)

        sc_ticks: list[tuple[float, str]] = []
        if sc_kind == "cox":
            s0 = float(np.clip(float(sc.get("baseline_surv", 0.80)), 1e-4, 1.0 - 1e-4))
            probs = [float(p) for p in (sc.get("probs") or default_probs)]
            for pr in probs:
                if not (0.0 < pr < 1.0):
                    continue
                ratio = math.log(pr) / math.log(s0)
                if ratio <= 0.0:
                    continue
                lp_val = math.log(ratio)
                tot_pt = (lp_val - lp_base) * points_per_unit
                if 0.0 <= tot_pt <= total_axis_max:
                    x_pos = (tot_pt / total_axis_max) * 100.0
                    sc_ticks.append((x_pos, f"{pr:g}"))
        elif sc_kind == "linear":
            for tv in np.linspace(0.0, total_axis_max, 6):
                lp_val = lp_base + tv / points_per_unit
                x_pos = (tv / total_axis_max) * 100.0
                sc_ticks.append((x_pos, f"{lp_val:.2f}".replace("-", "\u2212")))
        else:  # logistic
            probs = [float(p) for p in (sc.get("probs") or default_probs)]
            for pr in probs:
                if not (0.0 < pr < 1.0):
                    continue
                lp_val = math.log(pr / (1.0 - pr))
                tot_pt = (lp_val - lp_base) * points_per_unit
                if 0.0 <= tot_pt <= total_axis_max:
                    x_pos = (tot_pt / total_axis_max) * 100.0
                    sc_ticks.append((x_pos, f"{pr:g}"))

        # 若理论概率刻度全落在区间外，则按等分点直接标出预测概率值
        if len(sc_ticks) < 2:
            for frac in np.linspace(0.05, 0.95, 5):
                tot_pt = frac * total_axis_max
                lp_val = lp_base + tot_pt / points_per_unit
                if sc_kind == "cox":
                    s0 = float(np.clip(float(sc.get("baseline_surv", 0.80)), 1e-4, 1.0 - 1e-4))
                    pr_est = s0 ** math.exp(float(np.clip(lp_val, -10.0, 10.0)))
                    sc_ticks.append((frac * 100.0, f"{pr_est:.2f}"))
                else:
                    pr_est = 1.0 / (1.0 + math.exp(-float(np.clip(lp_val, -20.0, 20.0))))
                    sc_ticks.append((frac * 100.0, f"{pr_est:.2f}"))

        xs_sc = [t[0] for t in sc_ticks]
        _draw_axis_ticks(y_sc, sc_ticks, accent_warm, min(xs_sc), max(xs_sc), stagger_min_dx=5.8, tick_up=False)
        outcome_scale_summaries.append({
            "label": sc_lbl,
            "kind": sc_kind,
            "n_ticks": len(sc_ticks),
        })

    ax.set_xlim(-left_margin, 106.0)
    ax.set_ylim(-0.85, n_rows - 0.15)
    ax.axis("off")
    if panel.get("title"):
        ax.set_title(_sanitize(panel["title"]), fontsize=10.5, fontweight="bold", color=ink, pad=8)

    return {
        "stats": {
            "kind": "nomogram",
            "n_predictors": len(parsed),
            "max_total_points": round(float(max_total_points), 2),
            "total_axis_max": round(float(total_axis_max), 2),
            "points_per_unit": round(float(points_per_unit), 4),
            "outcome_scales": outcome_scale_summaries,
        },
        "brackets": [],
        "diagram_nodes": None,
    }
