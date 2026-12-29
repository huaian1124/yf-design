"""顶刊临床肿瘤疗效评价双王牌图：RECIST 1.1 肿瘤体积变化瀑布图（Waterfall）与治疗随访泳道图（Swimmer）。"""
from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

import numpy as np

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import palette
from ._shared import (
    _has_cjk,
    _resolve_colors_and_theme,
    _sanitize,
    plt_max_n_locator,
)

# RECIST 1.1 响应分层学术色（低饱和、色盲友好、规避 Tailwind 原色）
_RESPONSE_ORDER: tuple[str, ...] = ("CR", "PR", "SD", "PD")
_RESPONSE_COLORS_RAW: dict[str, str] = {
    "CR": "#1B6B5A",  # 深青绿：完全缓解
    "PR": "#2B5B84",  # 深海蓝：部分缓解
    "SD": "#B58A3D",  # 暖琥珀：疾病稳定
    "PD": "#A83B2E",  # 砖赤红：疾病进展
}
_RESPONSE_COLORS: dict[str, str] = {
    k: palette.nudge_away_from_tailwind(v) for k, v in _RESPONSE_COLORS_RAW.items()
}

# 泳道图事件标记规范
_EVENT_ORDER: tuple[str, ...] = ("CR", "PR", "PD", "AE", "stop")
_EVENT_STYLES: dict[str, dict[str, Any]] = {
    "CR": {
        "marker": "*",
        "color": palette.nudge_away_from_tailwind("#C9961E"),
        "size": 108.0,
        "label_zh": "CR 完全缓解",
        "label_en": "CR (Complete Response)",
    },
    "PR": {
        "marker": "D",
        "color": palette.nudge_away_from_tailwind("#1B6B5A"),
        "size": 52.0,
        "label_zh": "PR 部分缓解",
        "label_en": "PR (Partial Response)",
    },
    "PD": {
        "marker": "v",
        "color": palette.nudge_away_from_tailwind("#A83B2E"),
        "size": 62.0,
        "label_zh": "PD 疾病进展",
        "label_en": "PD (Progression)",
    },
    "AE": {
        "marker": "s",
        "color": palette.nudge_away_from_tailwind("#C47A2C"),
        "size": 50.0,
        "label_zh": "AE 不良事件",
        "label_en": "AE (Adverse Event)",
    },
    "stop": {
        "marker": "X",
        "color": palette.nudge_away_from_tailwind("#4E5661"),
        "size": 58.0,
        "label_zh": "停止治疗",
        "label_en": "Treatment Stop",
    },
}


def _infer_recist_response(
    change: float,
    pr_threshold: float = -30.0,
    pd_threshold: float = 20.0,
) -> str:
    """按 RECIST 1.1 标准由靶病灶最大径最佳变化百分比推断响应类别。"""
    if change <= -99.9:
        return "CR"
    if change <= pr_threshold:
        return "PR"
    if change >= pd_threshold:
        return "PD"
    return "SD"


def _normalize_event_type(raw_type: Any) -> str:
    """将事件类型字符串规范化为 CR/PR/PD/AE/stop。"""
    s = str(raw_type or "").strip()
    low = s.lower()
    if low == "cr":
        return "CR"
    if low == "pr":
        return "PR"
    if low == "pd":
        return "PD"
    if low == "ae":
        return "AE"
    if low in ("stop", "discontinued", "end", "off"):
        return "stop"
    return s or "AE"


def _default_waterfall_cohort() -> dict[str, Any]:
    """内置 24 例免疫联合治疗 RECIST 1.1 示例队列（可直接出图）。"""
    return {
        "patient_ids": [f"PT-{i:02d}" for i in range(1, 25)],
        "changes": [
            44.0, 31.5, 23.0, 18.0, 11.5, 6.0,
            2.0, -4.5, -10.0, -16.5, -22.0, -27.5,
            -32.0, -38.5, -45.0, -52.0, -59.5, -66.0,
            -73.0, -81.5, -88.0, -94.0, -100.0, -100.0,
        ],
        "groups": [
            "PD-L1-", "PD-L1-", "PD-L1-", "PD-L1-", "PD-L1+", "PD-L1-",
            "PD-L1-", "PD-L1+", "PD-L1-", "PD-L1+", "PD-L1-", "PD-L1+",
            "PD-L1+", "PD-L1-", "PD-L1+", "PD-L1+", "PD-L1+", "PD-L1+",
            "PD-L1+", "PD-L1+", "PD-L1+", "PD-L1+", "PD-L1+", "PD-L1+",
        ],
        "markers": [
            "", "", "", "", "", "",
            "", "", "", "", "", "",
            "", "", "", "", "", "",
            "", "", "", "", "*", "*",
        ],
    }


def _default_swimmer_cohort() -> list[dict[str, Any]]:
    """内置 16 例肿瘤免疫临床随访示例队列（含 CR/PR/PD/AE/stop 事件与持续缓解）。"""
    return [
        {
            "id": "PT-01", "duration": 22.5, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 2.4, "type": "PR"}, {"time": 7.8, "type": "CR"}],
        },
        {
            "id": "PT-02", "duration": 20.8, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 3.0, "type": "PR"}, {"time": 9.5, "type": "CR"}, {"time": 12.2, "type": "AE"}],
        },
        {
            "id": "PT-03", "duration": 18.6, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 3.2, "type": "PR"}],
        },
        {
            "id": "PT-04", "duration": 16.4, "group": "Cohort B", "ongoing": True,
            "events": [{"time": 2.8, "type": "PR"}, {"time": 6.6, "type": "AE"}],
        },
        {
            "id": "PT-05", "duration": 15.0, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 4.1, "type": "PR"}, {"time": 11.0, "type": "CR"}],
        },
        {
            "id": "PT-06", "duration": 13.8, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 2.6, "type": "PR"}, {"time": 12.4, "type": "PD"}, {"time": 13.8, "type": "stop"}],
        },
        {
            "id": "PT-07", "duration": 12.5, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 3.5, "type": "PR"}, {"time": 8.0, "type": "AE"}],
        },
        {
            "id": "PT-08", "duration": 11.6, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 5.0, "type": "AE"}, {"time": 11.6, "type": "stop"}],
        },
        {
            "id": "PT-09", "duration": 10.4, "group": "Cohort A", "ongoing": True,
            "events": [{"time": 2.9, "type": "PR"}],
        },
        {
            "id": "PT-10", "duration": 9.8, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 8.5, "type": "PD"}, {"time": 9.8, "type": "stop"}],
        },
        {
            "id": "PT-11", "duration": 8.9, "group": "Cohort A", "ongoing": False,
            "events": [{"time": 3.2, "type": "AE"}, {"time": 8.9, "type": "stop"}],
        },
        {
            "id": "PT-12", "duration": 7.6, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 6.4, "type": "PD"}, {"time": 7.6, "type": "stop"}],
        },
        {
            "id": "PT-13", "duration": 6.8, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 5.5, "type": "PD"}, {"time": 6.8, "type": "stop"}],
        },
        {
            "id": "PT-14", "duration": 5.2, "group": "Cohort A", "ongoing": False,
            "events": [{"time": 4.0, "type": "AE"}, {"time": 5.2, "type": "stop"}],
        },
        {
            "id": "PT-15", "duration": 4.1, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 3.1, "type": "PD"}, {"time": 4.1, "type": "stop"}],
        },
        {
            "id": "PT-16", "duration": 3.0, "group": "Cohort B", "ongoing": False,
            "events": [{"time": 2.2, "type": "PD"}, {"time": 3.0, "type": "stop"}],
        },
    ]


def draw_waterfall(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制 RECIST 1.1 肿瘤靶病灶最大径最佳变化瀑布图（仅操作传入的 ax）。"""
    from matplotlib.patches import Patch

    resolved_colors, resolved_theme = _resolve_colors_and_theme(colors, theme)
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    grid_color = resolved_theme["semantic"]["border_subtle"]
    bg = resolved_theme["bg"]

    pr_threshold = float(panel.get("pr_threshold", -30.0))
    pd_threshold = float(panel.get("pd_threshold", 20.0))

    raw_changes = panel.get("changes")
    if raw_changes is None:
        default_data = _default_waterfall_cohort()
        changes_list = [float(v) for v in default_data["changes"]]
        raw_pids = panel.get("patient_ids") or default_data["patient_ids"]
        raw_groups = panel.get("groups") if "groups" in panel else default_data["groups"]
        raw_markers = panel.get("markers") if "markers" in panel else default_data["markers"]
        raw_responses = panel.get("responses")
    else:
        changes_list = [float(v) for v in raw_changes]
        raw_pids = panel.get("patient_ids")
        raw_groups = panel.get("groups")
        raw_markers = panel.get("markers")
        raw_responses = panel.get("responses")

    n = len(changes_list)
    if n == 0:
        raise ValueError("waterfall 需要至少 1 个患者的 changes 数值")

    pids = [str(raw_pids[i]) if (raw_pids and i < len(raw_pids)) else f"P{i + 1:02d}" for i in range(n)]
    has_groups = bool(raw_groups) and any(str(g).strip() for g in raw_groups)
    groups = [str(raw_groups[i]).strip() if (has_groups and i < len(raw_groups)) else "" for i in range(n)]
    markers = [str(raw_markers[i]).strip() if (raw_markers and i < len(raw_markers)) else "" for i in range(n)]

    responses: list[str] = []
    for i in range(n):
        explicit = ""
        if raw_responses and i < len(raw_responses) and raw_responses[i] is not None:
            explicit = str(raw_responses[i]).strip().upper()
        if explicit in _RESPONSE_ORDER:
            responses.append(explicit)
        else:
            responses.append(_infer_recist_response(changes_list[i], pr_threshold, pd_threshold))

    # 按变化百分比降序排列（从最大进展到最深缓解）
    order = sorted(range(n), key=lambda i: (-changes_list[i], i))
    s_changes = np.array([changes_list[i] for i in order], dtype=float)
    s_pids = [pids[i] for i in order]
    s_groups = [groups[i] for i in order]
    s_markers = [markers[i] for i in order]
    s_responses = [responses[i] for i in order]

    # 检测语言环境
    title_raw = panel.get("title")
    cjk_probe = f"{title_raw or ''} {panel.get('xlabel') or ''} {panel.get('ylabel') or ''} {' '.join(s_groups)}"
    is_zh = _has_cjk(cjk_probe)

    # 统计 RECIST 指标
    resp_counts: dict[str, int] = {k: 0 for k in _RESPONSE_ORDER}
    for r in s_responses:
        if r in resp_counts:
            resp_counts[r] += 1
        else:
            resp_counts[r] = 1
    orr_pct = 100.0 * (resp_counts["CR"] + resp_counts["PR"]) / n
    dcr_pct = 100.0 * (resp_counts["CR"] + resp_counts["PR"] + resp_counts["SD"]) / n

    # 分配颜色（若传 groups 则使用 OKLCH 色盲友好序列，否则按 RECIST 分层）
    legend_handles: list[Patch] = []
    if has_groups:
        uniq_groups: list[str] = []
        for g in s_groups:
            if g and g not in uniq_groups:
                uniq_groups.append(g)
        accent_hex = resolved_colors[0] if resolved_colors else None
        oklch_pool = [
            palette.nudge_away_from_tailwind(c)
            for c in palette.colorblind_safe_series(max(len(uniq_groups), 2), accent_hex=accent_hex)
        ]
        group_color_map = {g: oklch_pool[idx % len(oklch_pool)] for idx, g in enumerate(uniq_groups)}
        fallback_col = palette.nudge_away_from_tailwind("#7A8490")
        bar_colors = [group_color_map.get(g, fallback_col) for g in s_groups]
        for g in uniq_groups:
            legend_handles.append(
                Patch(facecolor=group_color_map[g], edgecolor=ink, linewidth=0.4, label=_sanitize(g))
            )
    else:
        bar_colors = [_RESPONSE_COLORS.get(r, _RESPONSE_COLORS["SD"]) for r in s_responses]
        for r in _RESPONSE_ORDER:
            if resp_counts.get(r, 0) > 0:
                legend_handles.append(
                    Patch(
                        facecolor=_RESPONSE_COLORS[r],
                        edgecolor=ink,
                        linewidth=0.4,
                        label=f"{r} (n={resp_counts[r]})",
                    )
                )

    x = np.arange(n, dtype=float)
    bar_width = 0.76 if n <= 20 else 0.72
    ax.bar(
        x,
        s_changes,
        width=bar_width,
        color=bar_colors,
        edgecolor=ink,
        linewidth=0.45,
        zorder=3,
    )

    # 参考线：y=0 基线、PR 阈值与 PD 阈值
    ax.axhline(0.0, color=ink, linewidth=1.0, zorder=4)
    ax.axhline(
        pd_threshold,
        color=_RESPONSE_COLORS["PD"],
        linestyle="--",
        linewidth=1.0,
        alpha=0.85,
        zorder=2,
    )
    ax.axhline(
        pr_threshold,
        color=_RESPONSE_COLORS["PR"],
        linestyle="--",
        linewidth=1.0,
        alpha=0.85,
        zorder=2,
    )

    # x 轴预留右侧标注空间，确保参考线标签不遮挡柱子，且加背景衬底避免虚线穿字
    x_right_pad = max(2.2, n * 0.18)
    ax.set_xlim(-0.7, (n - 1) + 0.65 + x_right_pad)
    label_x = (n - 1) + 0.58
    _thr_bbox = {"boxstyle": "round,pad=0.18", "facecolor": bg, "edgecolor": "none", "alpha": 0.94}
    ax.text(
        label_x,
        pd_threshold,
        _sanitize(f"PD {pd_threshold:+.0f}%"),
        va="center",
        ha="left",
        fontsize=7.4,
        color=_RESPONSE_COLORS["PD"],
        fontweight="bold",
        bbox=_thr_bbox,
        zorder=5,
    )
    ax.text(
        label_x,
        pr_threshold,
        _sanitize(f"PR {pr_threshold:+.0f}%"),
        va="center",
        ha="left",
        fontsize=7.4,
        color=_RESPONSE_COLORS["PR"],
        fontweight="bold",
        bbox=_thr_bbox,
        zorder=5,
    )

    # 计算上下 y 轴范围，保证 markers、阈值标签与右上摘要盒绝不裁切或重叠
    data_min = min(float(np.min(s_changes)), pr_threshold)
    data_max = max(float(np.max(s_changes)), pd_threshold)
    span = max(data_max - data_min, 40.0)
    y_lo = min(-114.0 if data_min <= -95.0 else data_min - span * 0.14, data_min - span * 0.12)
    y_hi = max(data_max + span * 0.32, pd_threshold + 56.0)
    ax.set_ylim(y_lo, y_hi)

    # 叠加可选 marker（如 * 标记病理完全缓解或新病灶）
    marker_offset = span * 0.035
    for idx, mk in enumerate(s_markers):
        if not mk:
            continue
        val = float(s_changes[idx])
        if val >= 0:
            my = val + marker_offset
            va = "bottom"
        else:
            my = val - marker_offset
            va = "top"
        ax.text(
            x[idx],
            my,
            _sanitize(mk),
            ha="center",
            va=va,
            fontsize=9.5,
            fontweight="bold",
            color=ink,
            zorder=6,
        )

    # 半透明圆角统计汇总盒（默认置右上空白象限，与左侧进展柱错开）
    has_star = any("*" in str(m) for m in s_markers)
    stats_lines = [f"n = {n}", f"ORR = {orr_pct:.1f}%", f"DCR = {dcr_pct:.1f}%"]
    if has_star:
        marker_note = str(panel.get("marker_note") or ("* 病理完全缓解 (pCR)" if is_zh else "* Pathologic CR"))
        stats_lines.append(marker_note)
    stats_text = "\n".join(stats_lines)
    ax.text(
        0.975,
        0.955,
        _sanitize(stats_text),
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.0,
        color=ink,
        linespacing=1.45,
        bbox={
            "boxstyle": "round,pad=0.45",
            "facecolor": bg,
            "edgecolor": grid_color,
            "alpha": 0.90,
            "linewidth": 0.9,
        },
        zorder=7,
    )

    # 标题、坐标轴与脊线美化
    default_title = "RECIST 1.1 肿瘤体积最佳变化瀑布图" if is_zh else "RECIST 1.1 Best % Change from Baseline"
    default_xlabel = f"患者编号 (n = {n})" if is_zh else f"Patients (n = {n})"
    default_ylabel = "靶病灶最大径最佳变化 (%)" if is_zh else "Best Change from Baseline (%)"

    ax.set_title(_sanitize(title_raw if title_raw is not None else default_title), fontsize=11, fontweight="bold", color=ink, pad=10)
    ax.set_xlabel(_sanitize(panel.get("xlabel", default_xlabel)), fontsize=9.0, color=ink, labelpad=6)
    ax.set_ylabel(_sanitize(panel.get("ylabel", default_ylabel)), fontsize=9.0, color=ink, labelpad=6)

    if n <= 16:
        ax.set_xticks(x)
        ax.set_xticklabels([_sanitize(p) for p in s_pids], rotation=45, ha="right", fontsize=7.5, color=sec)
    else:
        ax.set_xticks([])
        ax.tick_params(axis="x", length=0)

    ax.yaxis.set_major_locator(plt_max_n_locator(nbins=6))
    ax.tick_params(axis="y", labelsize=8.2, colors=sec)
    ax.yaxis.grid(True, linestyle=":", linewidth=0.65, color=grid_color, alpha=0.85, zorder=0)
    ax.set_axisbelow(True)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(sec)
    ax.spines["left"].set_linewidth(0.85)
    ax.spines["bottom"].set_color(sec)
    ax.spines["bottom"].set_linewidth(0.85)

    if legend_handles:
        ax.legend(
            handles=legend_handles,
            loc="lower left",
            frameon=True,
            facecolor=bg,
            edgecolor=grid_color,
            framealpha=0.90,
            fontsize=7.6,
            borderpad=0.45,
            handlelength=1.2,
            ncol=min(len(legend_handles), 2 if has_groups else 4),
        )

    stats_payload = {
        "kind": "waterfall",
        "type": "waterfall",
        "n_patients": int(n),
        "orr_pct": round(float(orr_pct), 2),
        "dcr_pct": round(float(dcr_pct), 2),
        "response_counts": resp_counts,
        "pr_threshold": float(pr_threshold),
        "pd_threshold": float(pd_threshold),
    }
    return {
        **stats_payload,
        "stats": stats_payload,
        "brackets": [],
        "diagram_nodes": None,
    }


def draw_swimmer(
    ax,
    panel: dict[str, Any],
    colors: list[str] | None = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制临床治疗随访泳道图 Swimmer Plot（仅操作传入的 ax）。"""
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    resolved_colors, resolved_theme = _resolve_colors_and_theme(colors, theme)
    ink = resolved_theme["ink"]
    sec = resolved_theme["semantic"]["text_secondary"]
    grid_color = resolved_theme["semantic"]["border_subtle"]
    bg = resolved_theme["bg"]

    raw_patients = panel.get("patients")
    if raw_patients is None:
        patients_in = _default_swimmer_cohort()
    else:
        patients_in = [dict(p) for p in raw_patients]

    n = len(patients_in)
    if n == 0:
        raise ValueError("swimmer 需要至少 1 个患者记录")

    # 规整患者数据并按 duration 从长到短排列（顶部为最长随访）
    records: list[dict[str, Any]] = []
    for idx, p in enumerate(patients_in):
        dur = float(p.get("duration", 0.0))
        if not math.isfinite(dur) or dur < 0:
            dur = 0.0
        evs_clean: list[dict[str, Any]] = []
        for ev in (p.get("events") or []):
            if not isinstance(ev, dict):
                continue
            et = _normalize_event_type(ev.get("type"))
            t_val = float(ev.get("time", 0.0))
            if math.isfinite(t_val):
                evs_clean.append({"time": max(0.0, t_val), "type": et})
        records.append({
            "id": str(p.get("id", f"PT-{idx + 1:02d}")),
            "duration": dur,
            "group": str(p.get("group", "") or "").strip(),
            "ongoing": bool(p.get("ongoing", False)),
            "events": evs_clean,
        })

    records.sort(key=lambda r: (-r["duration"], r["id"]))

    # 语言检测与默认单位
    title_raw = panel.get("title")
    probe = f"{title_raw or ''} {panel.get('unit') or ''} {panel.get('xlabel') or ''} {' '.join(r['group'] for r in records)}"
    is_zh = _has_cjk(probe)
    unit = str(panel.get("unit") if panel.get("unit") is not None else ("月" if is_zh else "Months"))
    show_median = bool(panel.get("show_median", True))

    durations = np.array([r["duration"] for r in records], dtype=float)
    max_dur = max(float(np.max(durations)), 1.0)
    median_dur = float(np.median(durations))
    ongoing_count = sum(1 for r in records if r["ongoing"])

    # 分组配色（OKLCH 色盲友好序列）
    uniq_groups: list[str] = []
    for r in records:
        if r["group"] and r["group"] not in uniq_groups:
            uniq_groups.append(r["group"])
    if not uniq_groups:
        uniq_groups = ["All"]
        for r in records:
            r["group"] = "All"

    accent_hex = resolved_colors[0] if resolved_colors else None
    oklch_pool = [
        palette.nudge_away_from_tailwind(c)
        for c in palette.colorblind_safe_series(max(len(uniq_groups), 2), accent_hex=accent_hex)
    ]
    group_color_map = {g: oklch_pool[idx % len(oklch_pool)] for idx, g in enumerate(uniq_groups)}

    # 自上而下绘制水平泳道条
    y_positions = np.arange(n - 1, -1, -1, dtype=float)
    bar_height = 0.58 if n <= 20 else 0.52

    event_counts: dict[str, int] = {}
    used_event_types: list[str] = []

    for row_idx, rec in enumerate(records):
        yc = y_positions[row_idx]
        dur = rec["duration"]
        col = group_color_map[rec["group"]]
        ax.barh(
            yc,
            dur,
            height=bar_height,
            color=col,
            alpha=0.82,
            edgecolor=col,
            linewidth=0.8,
            zorder=2,
        )

        # 持续缓解箭头（≥15% x 轴右侧预留确保箭头不裁切）
        if rec["ongoing"]:
            arrow_len = max_dur * 0.055
            ax.annotate(
                "",
                xy=(dur + arrow_len, yc),
                xytext=(dur + max_dur * 0.004, yc),
                arrowprops={
                    "arrowstyle": "-|>,head_width=0.28,head_length=0.45",
                    "color": ink,
                    "linewidth": 1.15,
                    "shrinkA": 0,
                    "shrinkB": 0,
                },
                zorder=5,
            )

        # 叠加事件几何标记（高对比度带白边）
        for ev in rec["events"]:
            et = ev["type"]
            t_val = ev["time"]
            event_counts[et] = event_counts.get(et, 0) + 1
            if et not in used_event_types:
                used_event_types.append(et)
            st = _EVENT_STYLES.get(et, {
                "marker": "o",
                "color": palette.nudge_away_from_tailwind("#5C6672"),
                "size": 48.0,
            })
            ax.scatter(
                [t_val],
                [yc],
                marker=st["marker"],
                s=st["size"],
                color=st["color"],
                edgecolors="#FFFFFF",
                linewidths=0.85,
                zorder=6,
            )

    # 中位治疗时长垂直虚线
    if show_median:
        ax.axvline(
            median_dur,
            color=sec,
            linestyle="--",
            linewidth=1.1,
            alpha=0.9,
            zorder=3,
        )
        med_label = (
            f"中位时长 {median_dur:.1f} {unit}"
            if is_zh
            else f"Median {median_dur:.1f} {unit.lower() if unit.lower() in ('mo', 'wk') else unit}"
        )
        ax.text(
            median_dur,
            n - 0.15,
            _sanitize(med_label),
            ha="center",
            va="bottom",
            fontsize=7.6,
            fontweight="bold",
            color=sec,
            bbox={
                "boxstyle": "round,pad=0.22",
                "facecolor": bg,
                "edgecolor": "none",
                "alpha": 0.85,
            },
            zorder=7,
        )

    # 右侧预留 >= 15% 空白确保 ongoing 箭头不裁切
    x_right = max_dur * 1.18
    ax.set_xlim(0.0, x_right)
    ax.set_ylim(-0.75, n + 0.35 if show_median else n - 0.25)

    # 标题、坐标轴与脊线美化
    default_title = "临床治疗随访泳道图" if is_zh else "Treatment Duration & Response (Swimmer Plot)"
    default_xlabel = f"治疗时长 ({unit})" if is_zh else f"Duration of Treatment ({unit})"
    ax.set_title(_sanitize(title_raw if title_raw is not None else default_title), fontsize=11, fontweight="bold", color=ink, pad=10)
    ax.set_xlabel(_sanitize(panel.get("xlabel", default_xlabel)), fontsize=9.0, color=ink, labelpad=6)
    ax.set_yticks(y_positions)
    ax.set_yticklabels([_sanitize(r["id"]) for r in records], fontsize=8.0, color=ink)
    ax.xaxis.set_major_locator(plt_max_n_locator(nbins=6))
    ax.tick_params(axis="x", labelsize=8.2, colors=sec)
    ax.tick_params(axis="y", length=0, pad=5)
    ax.xaxis.grid(True, linestyle=":", linewidth=0.65, color=grid_color, alpha=0.85, zorder=0)
    ax.set_axisbelow(True)

    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(sec)
    ax.spines["left"].set_linewidth(0.85)
    ax.spines["bottom"].set_color(sec)
    ax.spines["bottom"].set_linewidth(0.85)

    # 分组色块与事件符号图例（置右内侧空白区，避免压盖短泳道下方以外区域）
    group_handles = [
        Patch(facecolor=group_color_map[g], edgecolor=group_color_map[g], alpha=0.85, label=_sanitize(g))
        for g in uniq_groups
        if not (len(uniq_groups) == 1 and g == "All")
    ]
    event_handles: list[Line2D] = []
    ordered_evs = [e for e in _EVENT_ORDER if e in used_event_types] + [
        e for e in used_event_types if e not in _EVENT_ORDER
    ]
    for et in ordered_evs:
        st = _EVENT_STYLES.get(et)
        if st:
            lbl = st["label_zh"] if is_zh else st["label_en"]
            mk, col = st["marker"], st["color"]
        else:
            lbl = et
            mk, col = "o", palette.nudge_away_from_tailwind("#5C6672")
        event_handles.append(
            Line2D(
                [0], [0],
                marker=mk,
                color="none",
                markerfacecolor=col,
                markeredgecolor="#FFFFFF",
                markeredgewidth=0.7,
                markersize=7.2 if mk != "*" else 9.0,
                label=_sanitize(lbl),
            )
        )
    if ongoing_count > 0:
        event_handles.append(
            Line2D(
                [0], [0],
                marker=">",
                color="none",
                markerfacecolor=ink,
                markeredgecolor=ink,
                markersize=6.2,
                label=_sanitize("持续缓解 / 治疗中" if is_zh else "Ongoing"),
            )
        )

    combined_handles = group_handles + event_handles
    if combined_handles:
        ax.legend(
            handles=combined_handles,
            loc="lower right",
            frameon=True,
            facecolor=bg,
            edgecolor=grid_color,
            framealpha=0.92,
            fontsize=7.3,
            borderpad=0.45,
            handletextpad=0.45,
            labelspacing=0.35,
            ncol=1,
        )

    stats_payload = {
        "kind": "swimmer",
        "type": "swimmer",
        "n_patients": int(n),
        "median_duration": round(float(median_dur), 2),
        "ongoing_count": int(ongoing_count),
        "event_counts": event_counts,
    }
    return {
        **stats_payload,
        "stats": stats_payload,
        "brackets": [],
        "diagram_nodes": None,
    }
