"""CONSORT 2025 随机对照试验（RCT）四阶段流程图渲染与样本量守恒校验引擎。

遵循 CONSORT 2025 Statement（JAMA / BMJ, April 2025）规范：
- 左侧四阶段色条：Enrollment / Allocation / Follow-Up / Analysis；
- Enrollment 阶段：Assessed for eligibility -> Excluded (含分项原因) -> Randomized；
- 2–4 个并行试验臂：Allocated (Received / Did not receive) -> Follow-Up
  （明确分行区分 Discontinued intervention 与 Lost to follow-up for primary outcome）
  -> Analyzed for primary outcome (含 Excluded from analysis 及原因)；
- 全链路样本量守恒自动校验（`validate_consort_counts`）。
"""
from __future__ import annotations

import math
from pathlib import Path
import sys
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from ._shared import (
    _char_display_units,
    _has_cjk,
    _mix_hex,
    _resolve_colors_and_theme,
    _sanitize,
)


def _to_int_or_none(val: Any) -> int | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        fv = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(fv) or abs(fv - round(fv)) > 1e-6:
        return None
    return int(round(fv))


def _parse_reasons(raw: Any) -> list[tuple[str, int]]:
    """将 dict / list[dict] / list[tuple] 统一解析为 [(原因文本, 计数), ...]。"""
    items: list[tuple[str, int]] = []
    if raw is None:
        return items
    if isinstance(raw, dict):
        for k, v in raw.items():
            cnt = _to_int_or_none(v)
            if cnt is not None:
                items.append((str(k).strip(), cnt))
    elif isinstance(raw, (list, tuple)):
        for entry in raw:
            if isinstance(entry, dict):
                lbl = str(
                    entry.get("reason")
                    or entry.get("label")
                    or entry.get("name")
                    or "Other"
                ).strip()
                cnt = _to_int_or_none(entry.get("n", entry.get("count")))
                if cnt is not None:
                    items.append((lbl, cnt))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                cnt = _to_int_or_none(entry[1])
                if cnt is not None:
                    items.append((str(entry[0]).strip(), cnt))
    return items


def _normalize_arms(panel: dict[str, Any]) -> list[dict[str, Any]]:
    raw_arms = panel.get("arms") or []
    arms: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_arms):
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name") or raw.get("label") or f"Arm {idx + 1}").strip()
        not_rec = raw.get("not_received", raw.get("did_not_receive"))
        disc = raw.get("discontinued", raw.get("discontinued_intervention"))
        lost = raw.get("lost_to_followup_primary", raw.get("lost_to_followup"))
        excl_ana = raw.get("excluded_analysis", raw.get("excluded_from_analysis"))
        arms.append({
            "name": name,
            "allocated": _to_int_or_none(raw.get("allocated")),
            "received": _to_int_or_none(raw.get("received")),
            "not_received": _to_int_or_none(not_rec),
            "not_received_reasons": _parse_reasons(
                raw.get("not_received_reasons", raw.get("did_not_receive_reasons"))
            ),
            "discontinued": _to_int_or_none(disc),
            "discontinued_reasons": _parse_reasons(raw.get("discontinued_reasons")),
            "lost_to_followup_primary": _to_int_or_none(lost),
            "analyzed": _to_int_or_none(raw.get("analyzed")),
            "excluded_analysis": _to_int_or_none(excl_ana),
            "excluded_analysis_reasons": _parse_reasons(
                raw.get("excluded_analysis_reasons", raw.get("excluded_from_analysis_reasons"))
            ),
        })
    return arms


def _extract_enrollment(panel: dict[str, Any]) -> tuple[int | None, int | None, list[tuple[str, int]], int | None]:
    assessed = _to_int_or_none(panel.get("assessed", panel.get("assessed_for_eligibility")))
    randomized = _to_int_or_none(panel.get("randomized"))
    raw_excl_reasons = panel.get("excluded_reasons")
    reasons = _parse_reasons(raw_excl_reasons)

    raw_excl_total = panel.get("excluded_total", panel.get("excluded"))
    if isinstance(raw_excl_total, dict):
        excl_total = _to_int_or_none(raw_excl_total.get("total", raw_excl_total.get("n")))
        if not reasons:
            reasons = _parse_reasons(raw_excl_total.get("reasons", raw_excl_total.get("breakdown")))
        if excl_total is None and reasons:
            excl_total = sum(c for _, c in reasons)
    else:
        excl_total = _to_int_or_none(raw_excl_total)

    if excl_total is None and assessed is not None and randomized is not None:
        excl_total = assessed - randomized
    return assessed, excl_total, reasons, randomized


def _make_warning(code: str, stage: str, message: str, severity: str = "error") -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "stage": stage,
        "message": message,
    }


def validate_consort_counts(panel: dict[str, Any]) -> list[dict[str, Any]]:
    """校验 CONSORT 2025 样本量全链路守恒。

    校验规则：
    1. `assessed - excluded_total == randomized`（若提供 `excluded_reasons` 则同时校验分项之和等于 `excluded_total`）；
    2. 各试验臂 `sum(arm.allocated) == randomized`；
    3. 每个试验臂 `received + not_received == allocated`（若均给出）；
    4. 每个试验臂 `analyzed + lost_to_followup_primary + excluded_analysis <= allocated`（超额或负数立即报错）。

    完全守恒时返回空列表 `[]`。
    """
    warnings: list[dict[str, Any]] = []
    assessed, excluded_total, excluded_reasons, randomized = _extract_enrollment(panel)
    arms = _normalize_arms(panel)

    for field_name, val in (
        ("assessed", assessed),
        ("excluded_total", excluded_total),
        ("randomized", randomized),
    ):
        if val is not None and val < 0:
            warnings.append(
                _make_warning(
                    "CONSORT-NEG-COUNT",
                    "enrollment",
                    f"{field_name} cannot be negative (got {val}).",
                )
            )
    for reason_lbl, reason_cnt in excluded_reasons:
        if reason_cnt < 0:
            warnings.append(
                _make_warning(
                    "CONSORT-NEG-COUNT",
                    "enrollment",
                    f"excluded_reasons[{reason_lbl!r}] cannot be negative (got {reason_cnt}).",
                )
            )

    if excluded_reasons and excluded_total is not None:
        reasons_sum = sum(c for _, c in excluded_reasons)
        if reasons_sum != excluded_total:
            warnings.append(
                _make_warning(
                    "CONSORT-EXCLUDED-REASONS-MISMATCH",
                    "enrollment",
                    f"Sum of excluded_reasons ({reasons_sum}) != excluded_total ({excluded_total}).",
                )
            )

    if assessed is not None and excluded_total is not None and randomized is not None:
        if assessed - excluded_total != randomized:
            warnings.append(
                _make_warning(
                    "CONSORT-ENROLLMENT-MISMATCH",
                    "enrollment",
                    f"assessed ({assessed}) - excluded_total ({excluded_total}) = "
                    f"{assessed - excluded_total} != randomized ({randomized}).",
                )
            )

    if arms and randomized is not None:
        allocated_vals = [a["allocated"] for a in arms if a["allocated"] is not None]
        if len(allocated_vals) == len(arms):
            alloc_sum = sum(allocated_vals)
            if alloc_sum != randomized:
                warnings.append(
                    _make_warning(
                        "CONSORT-ALLOCATION-SUM-MISMATCH",
                        "allocation",
                        f"Sum of arm allocated ({alloc_sum}) != randomized ({randomized}).",
                    )
                )

    for arm in arms:
        name = arm["name"]
        for field_name in (
            "allocated",
            "received",
            "not_received",
            "discontinued",
            "lost_to_followup_primary",
            "analyzed",
            "excluded_analysis",
        ):
            v = arm[field_name]
            if v is not None and v < 0:
                warnings.append(
                    _make_warning(
                        "CONSORT-NEG-COUNT",
                        "allocation" if field_name in ("allocated", "received", "not_received") else "analysis",
                        f"Arm '{name}' field {field_name} cannot be negative (got {v}).",
                    )
                )

        allocated = arm["allocated"]
        received = arm["received"]
        not_received = arm["not_received"]
        if allocated is not None and received is not None and not_received is not None:
            if received + not_received != allocated:
                warnings.append(
                    _make_warning(
                        "CONSORT-RECEIVED-MISMATCH",
                        "allocation",
                        f"Arm '{name}': received ({received}) + not_received ({not_received}) = "
                        f"{received + not_received} != allocated ({allocated}).",
                    )
                )

        analyzed = arm["analyzed"]
        lost = arm["lost_to_followup_primary"] or 0
        excl_ana = arm["excluded_analysis"] or 0
        if allocated is not None and analyzed is not None:
            total_accounted = analyzed + lost + excl_ana
            if total_accounted > allocated:
                warnings.append(
                    _make_warning(
                        "CONSORT-ANALYSIS-EXCEEDS-ALLOCATED",
                        "analysis",
                        f"Arm '{name}': analyzed ({analyzed}) + lost_to_followup_primary ({lost}) + "
                        f"excluded_analysis ({excl_ana}) = {total_accounted} > allocated ({allocated}).",
                    )
                )

    return warnings


def _wrap_text(text: str, max_units: float) -> list[str]:
    """中英文混排自适应折行。"""
    max_u = max(12.0, float(max_units))
    out: list[str] = []
    for raw_line in str(text or "").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        words: list[str] = []
        buf = ""
        for ch in line:
            if _char_display_units(ch) > 1.5:
                if buf:
                    words.append(buf)
                    buf = ""
                words.append(ch)
            elif ch == " ":
                if buf:
                    words.append(buf)
                    buf = ""
                words.append(" ")
            else:
                buf += ch
        if buf:
            words.append(buf)

        cur = ""
        cur_u = 0.0
        for tok in words:
            tok_u = sum(_char_display_units(c) for c in tok)
            if tok == " " and not cur:
                continue
            if cur and cur_u + tok_u > max_u:
                out.append(cur.rstrip())
                cur = "" if tok == " " else tok
                cur_u = 0.0 if tok == " " else tok_u
            else:
                cur += tok
                cur_u += tok_u
        if cur.strip():
            out.append(cur.rstrip())
    return out or [""]


def _draw_box(
    ax,
    x0: float,
    y0: float,
    w: float,
    h: float,
    *,
    facecolor: str,
    edgecolor: str,
    linewidth: float = 0.95,
    radius: float = 0.9,
    zorder: int = 3,
) -> None:
    from matplotlib.patches import FancyBboxPatch

    pad = min(radius, w * 0.08, h * 0.12)
    patch = FancyBboxPatch(
        (x0 + pad * 0.25, y0 + pad * 0.25),
        max(0.1, w - pad * 0.5),
        max(0.1, h - pad * 0.5),
        boxstyle=f"round,pad={pad * 0.25:.3f},rounding_size={pad:.3f}",
        facecolor=facecolor,
        edgecolor=edgecolor,
        linewidth=linewidth,
        zorder=zorder,
    )
    ax.add_patch(patch)


def _draw_arrow(
    ax,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    color: str = "#334155",
    linewidth: float = 1.0,
    zorder: int = 2,
) -> None:
    ax.annotate(
        "",
        xy=(x1, y1),
        xytext=(x0, y0),
        arrowprops=dict(
            arrowstyle="-|>,head_length=0.45,head_width=0.26",
            color=color,
            lw=linewidth,
            shrinkA=0.0,
            shrinkB=0.0,
        ),
        zorder=zorder,
    )


def _fmt_n(val: int | None) -> str:
    return "n = ?" if val is None else f"n = {val:,}"


def draw_consort_flow_panel(
    ax,
    panel: dict[str, Any],
    style: Any = None,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """绘制 CONSORT 2025 随机对照试验四阶段流程图（Enrollment / Allocation / Follow-Up / Analysis）。"""
    resolved_style = (
        {"colors": style, "theme": theme}
        if theme is not None and not isinstance(style, dict)
        else style
    )
    colors, theme_dict = _resolve_colors_and_theme(resolved_style)
    primary = colors[0] if colors else "#1F4E79"
    accent = colors[1] if len(colors) > 1 else "#B85C38"
    ink = str(theme_dict.get("ink") or "#1E293B")
    muted = "#475569"
    line_col = "#475569"

    stage_fill = _mix_hex(primary, "#FFFFFF", 0.84)
    stage_edge = _mix_hex(primary, "#FFFFFF", 0.45)
    card_bg = "#FFFFFF"
    enroll_bg = _mix_hex(primary, "#FFFFFF", 0.94)
    excl_bg = _mix_hex(accent, "#FFFFFF", 0.93)
    excl_edge = _mix_hex(accent, "#FFFFFF", 0.40)
    analysis_bg = _mix_hex(primary, "#FFFFFF", 0.91)

    assessed, excluded_total, excluded_reasons, randomized = _extract_enrollment(panel)
    arms = _normalize_arms(panel)
    count_warnings = validate_consort_counts(panel)

    use_zh = _has_cjk(panel.get("title", "")) or any(_has_cjk(a["name"]) for a in arms)
    title_text = str(panel.get("title") or "").strip()

    ax.set_xlim(0.0, 100.0)
    ax.set_ylim(0.0, 100.0)
    ax.axis("off")

    n_arms = len(arms)
    fs_base = 7.4 if n_arms <= 2 else (6.7 if n_arms == 3 else 6.1)
    fs_title = 7.8 if n_arms <= 2 else (7.0 if n_arms == 3 else 6.3)
    fs_stage = 7.2

    top_y = 97.5
    if title_text:
        ax.text(
            52.0,
            98.2,
            _sanitize(title_text),
            ha="center",
            va="top",
            fontsize=max(8.5, fs_title + 1.2),
            fontweight="bold",
            color=ink,
            zorder=5,
        )
        top_y = 93.2

    scale = (top_y - 2.0) / 95.5

    def _sy(y_val: float) -> float:
        return 2.0 + y_val * scale

    enroll_y0, enroll_y1 = _sy(67.5), _sy(94.5)
    alloc_y0, alloc_y1 = _sy(43.5), _sy(62.5)
    fu_y0, fu_y1 = _sy(22.0), _sy(39.0)
    ana_y0, ana_y1 = _sy(1.5), _sy(17.5)

    stage_labels = [
        ("入组\nEnrollment" if use_zh else "Enrollment", enroll_y0, enroll_y1),
        ("分配\nAllocation" if use_zh else "Allocation", alloc_y0, alloc_y1),
        ("随访\nFollow-Up" if use_zh else "Follow-Up", fu_y0, fu_y1),
        ("分析\nAnalysis" if use_zh else "Analysis", ana_y0, ana_y1),
    ]
    for st_lbl, sy0, sy1 in stage_labels:
        _draw_box(
            ax,
            1.2,
            sy0,
            5.6,
            sy1 - sy0,
            facecolor=stage_fill,
            edgecolor=stage_edge,
            linewidth=0.85,
            radius=0.8,
        )
        ax.text(
            4.0,
            0.5 * (sy0 + sy1),
            _sanitize(st_lbl),
            ha="center",
            va="center",
            rotation=90,
            fontsize=fs_stage,
            fontweight="bold",
            color=primary,
            zorder=5,
        )

    ass_x0, ass_w = 21.0, 34.0
    ass_cx = ass_x0 + ass_w * 0.5
    ass_y0, ass_y1 = _sy(85.0), _sy(94.0)
    _draw_box(ax, ass_x0, ass_y0, ass_w, ass_y1 - ass_y0, facecolor=enroll_bg, edgecolor=primary, linewidth=1.0)
    ass_lines = [
        "评估合格性" if use_zh else "Assessed for eligibility",
        f"({_fmt_n(assessed)})",
    ]
    ax.text(
        ass_cx,
        0.5 * (ass_y0 + ass_y1),
        _sanitize("\n".join(ass_lines)),
        ha="center",
        va="center",
        fontsize=fs_title,
        fontweight="bold",
        color=ink,
        linespacing=1.28,
        zorder=5,
    )

    rand_y0, rand_y1 = _sy(68.0), _sy(76.5)
    _draw_box(ax, ass_x0, rand_y0, ass_w, rand_y1 - rand_y0, facecolor=enroll_bg, edgecolor=primary, linewidth=1.0)
    rand_lines = [
        "随机分组" if use_zh else "Randomized",
        f"({_fmt_n(randomized)})",
    ]
    ax.text(
        ass_cx,
        0.5 * (rand_y0 + rand_y1),
        _sanitize("\n".join(rand_lines)),
        ha="center",
        va="center",
        fontsize=fs_title,
        fontweight="bold",
        color=ink,
        linespacing=1.28,
        zorder=5,
    )

    _draw_arrow(ax, ass_cx, ass_y0, ass_cx, rand_y1, color=line_col, linewidth=1.05)

    excl_x0, excl_w = 62.5, 35.8
    excl_y0, excl_y1 = _sy(73.5), _sy(91.5)
    branch_y = 0.5 * (ass_y0 + rand_y1)
    _draw_arrow(ax, ass_cx, branch_y, excl_x0, branch_y, color=accent, linewidth=1.0)
    _draw_box(ax, excl_x0, excl_y0, excl_w, excl_y1 - excl_y0, facecolor=excl_bg, edgecolor=excl_edge, linewidth=0.95)

    excl_header = f"{'排除' if use_zh else 'Excluded'} ({_fmt_n(excluded_total)})"
    excl_body_lines: list[str] = [excl_header]
    max_excl_units = max(24.0, excl_w * 0.92)
    for r_lbl, r_cnt in excluded_reasons:
        wrapped = _wrap_text(f"• {r_lbl} (n = {r_cnt:,})", max_excl_units)
        excl_body_lines.extend(wrapped)
    excl_fs = fs_base if len(excl_body_lines) <= 5 else max(5.8, fs_base - 0.7)
    ax.text(
        excl_x0 + 1.5,
        excl_y1 - 1.2,
        _sanitize("\n".join(excl_body_lines)),
        ha="left",
        va="top",
        fontsize=excl_fs,
        color=ink,
        linespacing=1.28,
        zorder=5,
    )

    if n_arms > 0:
        avail_x0, avail_x1 = 9.0, 98.3
        avail_w = avail_x1 - avail_x0
        gap = 2.6 if n_arms <= 2 else (2.0 if n_arms == 3 else 1.5)
        arm_w = (avail_w - gap * (n_arms - 1)) / n_arms
        arm_centers = [avail_x0 + i * (arm_w + gap) + arm_w * 0.5 for i in range(n_arms)]

        rail_y = _sy(65.0)
        ax.plot([ass_cx, ass_cx], [rand_y0, rail_y], color=line_col, lw=1.0, zorder=2)
        if n_arms > 1:
            ax.plot([arm_centers[0], arm_centers[-1]], [rail_y, rail_y], color=line_col, lw=1.0, zorder=2)
        else:
            ax.plot([ass_cx, arm_centers[0]], [rail_y, rail_y], color=line_col, lw=1.0, zorder=2)

        max_arm_units = max(16.0, arm_w * (0.94 if n_arms <= 2 else 0.88))

        for i, arm in enumerate(arms):
            ax0 = avail_x0 + i * (arm_w + gap)
            acx = arm_centers[i]
            arm_color = colors[i % len(colors)] if colors else primary
            arm_edge = _mix_hex(arm_color, "#334155", 0.25)

            _draw_arrow(ax, acx, rail_y, acx, alloc_y1, color=line_col, linewidth=1.0)

            _draw_box(ax, ax0, alloc_y0, arm_w, alloc_y1 - alloc_y0, facecolor=card_bg, edgecolor=arm_edge, linewidth=0.95)
            alloc_hdr = (
                f"分配至 {arm['name']} ({_fmt_n(arm['allocated'])})"
                if use_zh
                else f"Allocated to {arm['name']} ({_fmt_n(arm['allocated'])})"
            )
            alloc_lines = _wrap_text(alloc_hdr, max_arm_units)
            if arm["received"] is not None:
                rec_lbl = "接受干预" if use_zh else "Received allocated intervention"
                alloc_lines.extend(_wrap_text(f"• {rec_lbl} (n = {arm['received']:,})", max_arm_units))
            if arm["not_received"] is not None:
                nrec_lbl = "未接受干预" if use_zh else "Did not receive intervention"
                alloc_lines.extend(_wrap_text(f"• {nrec_lbl} (n = {arm['not_received']:,})", max_arm_units))
            for r_lbl, r_cnt in arm["not_received_reasons"][:3]:
                alloc_lines.extend(_wrap_text(f"  - {r_lbl} (n = {r_cnt:,})", max_arm_units))
            alloc_fs = fs_base if len(alloc_lines) <= 5 else max(5.6, fs_base - 0.8)
            ax.text(
                ax0 + 1.1,
                alloc_y1 - 1.1,
                _sanitize("\n".join(alloc_lines)),
                ha="left",
                va="top",
                fontsize=alloc_fs,
                color=ink,
                linespacing=1.26,
                zorder=5,
            )

            _draw_arrow(ax, acx, alloc_y0, acx, fu_y1, color=line_col, linewidth=1.0)

            _draw_box(ax, ax0, fu_y0, arm_w, fu_y1 - fu_y0, facecolor=card_bg, edgecolor=arm_edge, linewidth=0.95)
            disc_val = arm["discontinued"] if arm["discontinued"] is not None else 0
            lost_val = arm["lost_to_followup_primary"] if arm["lost_to_followup_primary"] is not None else 0
            disc_title = (
                f"中止干预 (n = {disc_val:,})"
                if use_zh
                else f"Discontinued intervention (n = {disc_val:,})"
            )
            fu_top_lines = _wrap_text(disc_title, max_arm_units)
            for r_lbl, r_cnt in arm["discontinued_reasons"][:2]:
                fu_top_lines.extend(_wrap_text(f"• {r_lbl} (n = {r_cnt:,})", max_arm_units))

            lost_title = (
                f"主要结局失访 (n = {lost_val:,})"
                if use_zh
                else f"Lost to follow-up for primary outcome (n = {lost_val:,})"
            )
            fu_bot_lines = _wrap_text(lost_title, max_arm_units)

            mid_divider_y = fu_y0 + (fu_y1 - fu_y0) * 0.44
            ax.text(
                ax0 + 1.1,
                fu_y1 - 0.9,
                _sanitize("\n".join(fu_top_lines)),
                ha="left",
                va="top",
                fontsize=max(5.6, fs_base - 0.3),
                color=ink,
                linespacing=1.22,
                zorder=5,
            )
            ax.plot(
                [ax0 + 1.0, ax0 + arm_w - 1.0],
                [mid_divider_y, mid_divider_y],
                color=_mix_hex(arm_edge, "#FFFFFF", 0.55),
                lw=0.65,
                ls="--",
                zorder=4,
            )
            ax.text(
                ax0 + 1.1,
                mid_divider_y - 0.8,
                _sanitize("\n".join(fu_bot_lines)),
                ha="left",
                va="top",
                fontsize=max(5.6, fs_base - 0.3),
                color=muted,
                linespacing=1.22,
                zorder=5,
            )

            _draw_arrow(ax, acx, fu_y0, acx, ana_y1, color=line_col, linewidth=1.0)

            _draw_box(ax, ax0, ana_y0, arm_w, ana_y1 - ana_y0, facecolor=analysis_bg, edgecolor=arm_edge, linewidth=1.0)
            ana_hdr = (
                f"纳入主要结局分析 ({_fmt_n(arm['analyzed'])})"
                if use_zh
                else f"Analyzed for primary outcome ({_fmt_n(arm['analyzed'])})"
            )
            ana_lines = _wrap_text(ana_hdr, max_arm_units)
            if arm["excluded_analysis"] is not None:
                ea_lbl = "分析排除" if use_zh else "Excluded from analysis"
                ana_lines.extend(_wrap_text(f"• {ea_lbl} (n = {arm['excluded_analysis']:,})", max_arm_units))
            for r_lbl, r_cnt in arm["excluded_analysis_reasons"][:2]:
                ana_lines.extend(_wrap_text(f"  - {r_lbl} (n = {r_cnt:,})", max_arm_units))
            ana_fs = fs_base if len(ana_lines) <= 4 else max(5.6, fs_base - 0.6)
            ax.text(
                ax0 + 1.1,
                ana_y1 - 1.0,
                _sanitize("\n".join(ana_lines)),
                ha="left",
                va="top",
                fontsize=ana_fs,
                color=ink,
                linespacing=1.24,
                zorder=5,
            )

    return {
        "type": "consort_flow",
        "assessed": assessed,
        "excluded_total": excluded_total,
        "randomized": randomized,
        "arms_count": n_arms,
        "count_warnings": count_warnings,
    }
