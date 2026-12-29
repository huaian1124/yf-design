"""循证医学与系统综述图（PRISMA 2020 流程图 + Meta 分析引擎与森林图）。"""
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

_PRISMA_COUNT_ATOM_RE = re.compile(
    r"\(\s*n\s*(?:=|<=|>=|<|>|≤|≥)\s*[0-9,]+(?:\.[0-9]+)?\s*\)[：:]?",
    re.IGNORECASE,
)


def _protect_prisma_counts(text: str) -> str:
    """将 (n = 204): 等括号计数单元锁定为不可劈裂的原子词元（以 \\u00A0 替代内部空格）。"""
    return _PRISMA_COUNT_ATOM_RE.sub(lambda m: m.group(0).replace(" ", "\u00A0"), str(text or ""))


def _char_width_pt(ch: str, fs: float) -> float:
    """按真实渲染字号估算单字符物理宽度（pt）：CJK 1.02*fs，英文平均 0.55*fs。"""
    if _char_display_units(ch) > 1.5:
        return 1.02 * fs
    if ch in (" ", "\u00A0"):
        return 0.30 * fs
    if ch in ".,:;!|'ilIjft()[]":
        return 0.36 * fs
    if ch in "MWQO@#%&":
        return 0.72 * fs
    return 0.55 * fs


def _estimate_text_width_pt(text: str, fs: float) -> float:
    """估算单行文本的物理宽度（pt）。"""
    return sum(_char_width_pt(c, fs) for c in str(text or ""))


def _tokenize_prisma_para(para: str) -> list[str]:
    """按英文词块（含原子计数单元）与单个 CJK 字符切分 token。"""
    protected = _protect_prisma_counts(para)
    tokens: list[str] = []
    buf = ""
    for ch in protected:
        if _char_display_units(ch) > 1.5:
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(ch)
        elif ch == " ":
            if buf:
                tokens.append(buf)
                buf = ""
            tokens.append(" ")
        else:
            buf += ch
    if buf:
        tokens.append(buf)
    return tokens


def _wrap_prisma_by_pt(text: str, inner_w_pt: float, fs: float) -> list[str]:
    """按真实盒内物理宽度（pt）执行贪心折行，并原子保护 (n = xxx) 不被劈裂。"""
    max_pt = max(24.0, float(inner_w_pt))
    out: list[str] = []
    for raw_para in str(text or "").split("\n"):
        lead_indent = "  " if raw_para.startswith("  ") else ""
        para = raw_para.strip()
        if not para:
            continue
        tokens = _tokenize_prisma_para(para)
        cur = lead_indent
        cur_pt = _estimate_text_width_pt(cur, fs)
        for tok in tokens:
            tok_pt = _estimate_text_width_pt(tok, fs)
            if tok == " " and (not cur or cur == lead_indent):
                continue
            if cur and cur != lead_indent and cur_pt + tok_pt > max_pt:
                out.append(cur.rstrip())
                if tok == " ":
                    cur = lead_indent
                    cur_pt = _estimate_text_width_pt(cur, fs)
                else:
                    cur = lead_indent + tok
                    cur_pt = _estimate_text_width_pt(cur, fs)
            else:
                cur += tok
                cur_pt += tok_pt
        if cur.strip():
            out.append(cur.rstrip())
    return out or [""]


def _wrap_prisma_lines(text: str, max_units: float) -> list[str]:
    """中英文混排自适应换行，避免英文单词与 (n = xxx) 原子单元被劈裂且杜绝长句压框。"""
    max_u = max(10.0, float(max_units))
    out: list[str] = []
    for raw_para in str(text or "").split("\n"):
        para = raw_para.strip()
        if not para:
            continue
        tokens = _tokenize_prisma_para(para)

        cur = ""
        cur_u = 0.0
        for tok in tokens:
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


def _parse_nonneg_int(val: Any, field_name: str) -> int:
    """解析非负整数，非法或负值抛出 ValueError。"""
    if isinstance(val, bool) or val is None:
        raise ValueError(f"prisma_flow 字段 {field_name} 需要非负整数")
    try:
        fv = float(val)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"prisma_flow 字段 {field_name} 不是有效数值：{val!r}") from exc
    if not math.isfinite(fv) or fv < 0 or abs(fv - round(fv)) > 1e-6:
        raise ValueError(f"prisma_flow 字段 {field_name} 必须为非负整数：{val!r}")
    return int(round(fv))


_PRISMA_LABEL_MAP: dict[str, tuple[str, str]] = {
    "databases": ("Databases", "数据库检索"),
    "registers": ("Registers", "临床试验注册平台"),
    "duplicates": ("Duplicate records removed", "剔除重复文献"),
    "automation": ("Marked as ineligible by automation tools", "自动化工具标记不合格"),
    "other": ("Removed for other reasons", "其他原因剔除"),
    "websites": ("Websites", "相关网站"),
    "organisations": ("Organisations", "研究机构与组织"),
    "organizations": ("Organisations", "研究机构与组织"),
    "citation_searching": ("Citation searching", "引文追踪检索"),
    "citations": ("Citation searching", "引文追踪检索"),
}


def _parse_prisma_bucket(
    raw: Any,
    *,
    field_name: str,
    use_zh: bool,
    default_label: str,
) -> tuple[int, list[tuple[str, int]]]:
    """解析 PRISMA 多明细字段（dict / list[dict] / int），返回 (总计, [(标签, 数量), ...])。"""
    if raw is None:
        return 0, []
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        n = _parse_nonneg_int(raw, field_name)
        return n, [(default_label, n)]
    items: list[tuple[str, int]] = []
    if isinstance(raw, dict):
        for k, v in raw.items():
            if v is None:
                continue
            key_l = str(k).strip().lower()
            if isinstance(v, (list, tuple)):
                sub_tot = 0
                for sub in v:
                    if isinstance(sub, dict):
                        lbl = str(sub.get("label") or sub.get("name") or sub.get("reason") or k)
                        cnt = _parse_nonneg_int(sub.get("n", sub.get("count", 0)), f"{field_name}.{lbl}")
                        items.append((lbl, cnt))
                        sub_tot += cnt
                    elif isinstance(sub, (list, tuple)) and len(sub) == 2:
                        lbl = str(sub[0])
                        cnt = _parse_nonneg_int(sub[1], f"{field_name}.{lbl}")
                        items.append((lbl, cnt))
                        sub_tot += cnt
                continue
            cnt = _parse_nonneg_int(v, f"{field_name}.{k}")
            if key_l in _PRISMA_LABEL_MAP:
                lbl = _PRISMA_LABEL_MAP[key_l][1 if use_zh else 0]
            else:
                lbl = str(k).replace("_", " ").strip()
            items.append((lbl, cnt))
    elif isinstance(raw, (list, tuple)):
        for idx, entry in enumerate(raw):
            if isinstance(entry, dict):
                lbl = str(
                    entry.get("reason")
                    or entry.get("label")
                    or entry.get("name")
                    or f"{default_label} {idx + 1}"
                )
                cnt = _parse_nonneg_int(entry.get("n", entry.get("count", 0)), f"{field_name}[{idx}]")
                items.append((lbl, cnt))
            elif isinstance(entry, (list, tuple)) and len(entry) == 2:
                lbl = str(entry[0])
                cnt = _parse_nonneg_int(entry[1], f"{field_name}[{idx}]")
                items.append((lbl, cnt))
            else:
                raise ValueError(f"prisma_flow 字段 {field_name}[{idx}] 格式不受支持")
    else:
        raise ValueError(f"prisma_flow 字段 {field_name} 格式不受支持：{type(raw).__name__}")
    total = sum(cnt for _, cnt in items)
    return total, items


def _draw_prisma_flow(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制对标 BMJ 2021 / PRISMA2020 规范的系统综述四阶段流程图（支持单轨/双轨与自动算术核验，单 ax 内嵌）。"""
    from matplotlib.patches import FancyBboxPatch

    title = str(panel.get("title", ""))
    db_raw = panel.get("databases")
    if db_raw is None:
        # 兼容顶层扁平传入
        flat_keys = ("identified", "screened", "sought", "assessed", "included_studies", "included")
        if any(panel.get(k) is not None for k in flat_keys):
            db_raw = panel
    if not isinstance(db_raw, dict) or not db_raw:
        raise ValueError("prisma_flow 需要非空的 databases 字典（或顶层 PRISMA 计数参数）")

    other_raw = panel.get("other_methods")
    has_other = isinstance(other_raw, dict) and bool(other_raw)

    # 语言检测（支持自动中英文或显式 language="zh"/"en"）
    lang_opt = str(panel.get("language", "auto")).lower().strip()
    probe_text = " ".join([
        title,
        str(panel.get("main_track_title", "")),
        str(panel.get("other_track_title", "")),
        str(db_raw.get("excluded_reasons", "")),
        str(other_raw.get("excluded_reasons", "") if has_other else ""),
    ])
    use_zh = (lang_opt == "zh") or (lang_opt == "auto" and _has_cjk(probe_text))

    # 解析主轨（Databases and Registers）数据
    id_total, id_items = _parse_prisma_bucket(
        db_raw.get("identified"),
        field_name="databases.identified",
        use_zh=use_zh,
        default_label="数据库检索" if use_zh else "Databases",
    )
    if not id_items and db_raw.get("screened") is None:
        raise ValueError("prisma_flow 缺少 databases.identified 文献检索数量")

    rem_total, rem_items = _parse_prisma_bucket(
        db_raw.get("removed_before_screening", db_raw.get("removed_before")),
        field_name="databases.removed_before_screening",
        use_zh=use_zh,
        default_label="筛选前剔除" if use_zh else "Removed before screening",
    )
    screened = (
        _parse_nonneg_int(db_raw["screened"], "databases.screened")
        if db_raw.get("screened") is not None
        else max(0, id_total - rem_total)
    )
    excl_screen = _parse_nonneg_int(
        db_raw.get("excluded_screening", db_raw.get("excluded", 0)),
        "databases.excluded_screening",
    )
    sought = (
        _parse_nonneg_int(db_raw["sought"], "databases.sought")
        if db_raw.get("sought") is not None
        else max(0, screened - excl_screen)
    )
    not_ret = _parse_nonneg_int(db_raw.get("not_retrieved", 0), "databases.not_retrieved")
    assessed = (
        _parse_nonneg_int(db_raw["assessed"], "databases.assessed")
        if db_raw.get("assessed") is not None
        else max(0, sought - not_ret)
    )
    excl_elig_total, excl_elig_items = _parse_prisma_bucket(
        db_raw.get("excluded_reasons", db_raw.get("reports_excluded")),
        field_name="databases.excluded_reasons",
        use_zh=use_zh,
        default_label="不符合纳入标准" if use_zh else "Excluded",
    )

    # 解析副轨（Other methods）数据
    o_id_total = 0
    o_id_items: list[tuple[str, int]] = []
    o_sought = 0
    o_not_ret = 0
    o_assessed = 0
    o_excl_total = 0
    o_excl_items: list[tuple[str, int]] = []
    o_incl_explicit: int | None = None
    if has_other:
        assert isinstance(other_raw, dict)
        o_id_total, o_id_items = _parse_prisma_bucket(
            other_raw.get("identified"),
            field_name="other_methods.identified",
            use_zh=use_zh,
            default_label="其他途径检索" if use_zh else "Other sources",
        )
        o_sought = (
            _parse_nonneg_int(other_raw["sought"], "other_methods.sought")
            if other_raw.get("sought") is not None
            else o_id_total
        )
        o_not_ret = _parse_nonneg_int(other_raw.get("not_retrieved", 0), "other_methods.not_retrieved")
        o_assessed = (
            _parse_nonneg_int(other_raw["assessed"], "other_methods.assessed")
            if other_raw.get("assessed") is not None
            else max(0, o_sought - o_not_ret)
        )
        o_excl_total, o_excl_items = _parse_prisma_bucket(
            other_raw.get("excluded_reasons", other_raw.get("reports_excluded")),
            field_name="other_methods.excluded_reasons",
            use_zh=use_zh,
            default_label="不符合纳入标准" if use_zh else "Excluded",
        )
        if other_raw.get("included_studies", other_raw.get("included")) is not None:
            o_incl_explicit = _parse_nonneg_int(
                other_raw.get("included_studies", other_raw.get("included")),
                "other_methods.included_studies",
            )

    # 解析最终纳入（Included）
    inc_block = panel.get("included") if isinstance(panel.get("included"), dict) else {}
    raw_inc_studies = (
        inc_block.get("studies")
        if inc_block.get("studies") is not None
        else db_raw.get("included_studies", panel.get("included_studies"))
    )
    if raw_inc_studies is None and isinstance(panel.get("included"), (int, float)):
        raw_inc_studies = panel.get("included")
    main_remaining = assessed - excl_elig_total
    other_remaining = (o_assessed - o_excl_total) if has_other else 0
    if raw_inc_studies is not None:
        included_studies = _parse_nonneg_int(raw_inc_studies, "included.studies")
    else:
        included_studies = max(0, main_remaining + other_remaining)

    raw_inc_reports = (
        inc_block.get("reports")
        if inc_block.get("reports") is not None
        else db_raw.get("included_reports", panel.get("included_reports"))
    )
    included_reports = (
        _parse_nonneg_int(raw_inc_reports, "included.reports")
        if raw_inc_reports is not None
        else None
    )

    # 算术一致性自动核验（arithmetic_check）
    checks: list[dict[str, Any]] = []
    mismatches: list[dict[str, Any]] = []

    def _add_check(step: str, expected: int, actual: int, formula: str) -> None:
        ok = (expected == actual)
        rec = {
            "step": step,
            "formula": formula,
            "expected": int(expected),
            "actual": int(actual),
            "ok": ok,
        }
        checks.append(rec)
        if not ok:
            mismatches.append({
                "step": step,
                "expected": int(expected),
                "actual": int(actual),
                "diff": int(actual - expected),
                "message": f"{step}: expected {expected} ({formula}), got {actual}",
            })

    _add_check(
        "main_identified_to_screened",
        id_total - rem_total,
        screened,
        f"{id_total} - {rem_total}",
    )
    _add_check(
        "main_screened_to_sought",
        screened - excl_screen,
        sought,
        f"{screened} - {excl_screen}",
    )
    _add_check(
        "main_sought_to_assessed",
        sought - not_ret,
        assessed,
        f"{sought} - {not_ret}",
    )
    if has_other:
        _add_check(
            "other_identified_to_sought",
            o_id_total,
            o_sought,
            f"{o_id_total}",
        )
        _add_check(
            "other_sought_to_assessed",
            o_sought - o_not_ret,
            o_assessed,
            f"{o_sought} - {o_not_ret}",
        )
        if o_incl_explicit is not None:
            _add_check(
                "other_assessed_to_included",
                o_assessed - o_excl_total,
                o_incl_explicit,
                f"{o_assessed} - {o_excl_total}",
            )
        _add_check(
            "total_assessed_to_included",
            main_remaining + other_remaining,
            included_studies,
            f"({assessed} - {excl_elig_total}) + ({o_assessed} - {o_excl_total})",
        )
    else:
        _add_check(
            "main_assessed_to_included",
            main_remaining,
            included_studies,
            f"{assessed} - {excl_elig_total}",
        )

    arith_ok = len(mismatches) == 0

    # 组织各节点文本内容
    def _fmt_bucket_card(header: str, items: list[tuple[str, int]], empty_zero: str | None = None) -> list[str]:
        lines = [header]
        if items:
            for lbl, cnt in items:
                lines.append(f"  {lbl} (n = {cnt:,})")
        elif empty_zero is not None:
            lines.append(f"  {empty_zero} (n = 0)")
        return lines

    main_id_hdr = (
        f"检索获得文献记录 (n = {id_total:,})："
        if use_zh
        else f"Records identified from (n = {id_total:,}):"
    )
    main_id_raw = _fmt_bucket_card(main_id_hdr, id_items)

    main_rem_hdr = (
        f"筛选前剔除记录 (n = {rem_total:,})："
        if use_zh
        else f"Records removed before screening (n = {rem_total:,}):"
    )
    main_rem_raw = _fmt_bucket_card(
        main_rem_hdr,
        rem_items,
        empty_zero="无" if use_zh else "None",
    )

    main_scr_raw = [
        f"初筛文献记录\n(n = {screened:,})" if use_zh else f"Records screened\n(n = {screened:,})"
    ]
    main_ex_scr_raw = [
        f"初筛排除文献\n(n = {excl_screen:,})" if use_zh else f"Records excluded\n(n = {excl_screen:,})"
    ]
    main_sgt_raw = [
        f"拟获取全文报告\n(n = {sought:,})" if use_zh else f"Reports sought for retrieval\n(n = {sought:,})"
    ]
    main_nr_raw = [
        f"未能获取全文报告\n(n = {not_ret:,})" if use_zh else f"Reports not retrieved\n(n = {not_ret:,})"
    ]
    main_ass_raw = [
        f"全文资格评估报告\n(n = {assessed:,})" if use_zh else f"Reports assessed for eligibility\n(n = {assessed:,})"
    ]
    main_ex_el_hdr = (
        f"全文排除报告 (n = {excl_elig_total:,})："
        if use_zh
        else f"Reports excluded (n = {excl_elig_total:,}):"
    )
    main_ex_el_raw = _fmt_bucket_card(
        main_ex_el_hdr,
        excl_elig_items,
        empty_zero="无" if use_zh else "None",
    )

    inc_lines = [
        f"最终纳入系统综述研究 (n = {included_studies:,})"
        if use_zh
        else f"Studies included in review (n = {included_studies:,})"
    ]
    if included_reports is not None:
        inc_lines.append(
            f"纳入研究对应报告数 (n = {included_reports:,})"
            if use_zh
            else f"Reports of included studies (n = {included_reports:,})"
        )

    other_id_raw: list[str] = []
    other_sgt_raw: list[str] = []
    other_nr_raw: list[str] = []
    other_ass_raw: list[str] = []
    other_ex_el_raw: list[str] = []
    if has_other:
        other_id_hdr = (
            f"其他途径检索记录 (n = {o_id_total:,})："
            if use_zh
            else f"Records identified from (n = {o_id_total:,}):"
        )
        other_id_raw = _fmt_bucket_card(other_id_hdr, o_id_items)
        other_sgt_raw = [
            f"拟获取全文报告\n(n = {o_sought:,})"
            if use_zh
            else f"Reports sought for retrieval\n(n = {o_sought:,})"
        ]
        other_nr_raw = [
            f"未能获取全文报告\n(n = {o_not_ret:,})"
            if use_zh
            else f"Reports not retrieved\n(n = {o_not_ret:,})"
        ]
        other_ass_raw = [
            f"全文资格评估报告\n(n = {o_assessed:,})"
            if use_zh
            else f"Reports assessed for eligibility\n(n = {o_assessed:,})"
        ]
        other_ex_hdr = (
            f"全文排除报告 (n = {o_excl_total:,})："
            if use_zh
            else f"Reports excluded (n = {o_excl_total:,}):"
        )
        other_ex_el_raw = _fmt_bucket_card(
            other_ex_hdr,
            o_excl_items,
            empty_zero="无" if use_zh else "None",
        )

    # 画布与色板令牌（严格满足 WCAG >= 4.5:1）
    ax.axis("off")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)
    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    ax.set_facecolor(bg)

    c_pri = colors[0] if colors else "#1F4E79"
    c_sec = colors[2] if len(colors) > 2 else "#1F6F5B"
    c_ter = colors[1] if len(colors) > 1 else "#C05621"
    card_bg = "#FFFFFF" if theme.get("polarity", "light") == "light" else _mix_hex(bg, "#FFFFFF", 0.08)
    card_edge = palette.nudge_away_from_tailwind("#B7C1CE")
    arrow_col = palette.ensure_contrast(sec, bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=4.6)

    banner_main_bg = _mix_hex(c_pri, "#FFFFFF", 0.84)
    banner_other_bg = _mix_hex(c_sec, "#FFFFFF", 0.84)
    stage_bgs = [
        _mix_hex(c_pri, "#FFFFFF", 0.83),  # Identification
        _mix_hex(c_sec, "#FFFFFF", 0.84),  # Screening
        _mix_hex(c_ter, "#FFFFFF", 0.84),  # Included
    ]
    stage_accents = [c_pri, c_sec, c_ter]
    banner_main_fg = palette.ensure_contrast(ink, banner_main_bg, dark_bg=False, min_ratio=5.2)
    banner_other_fg = palette.ensure_contrast(ink, banner_other_bg, dark_bg=False, min_ratio=5.2)
    stage_fgs = [
        palette.ensure_contrast(ink, sbg, dark_bg=False, min_ratio=5.2)
        for sbg in stage_bgs
    ]
    card_fg = palette.ensure_contrast(ink, card_bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=5.5)

    # 真实物理尺寸（英寸），用于按盒内可用物理宽度（pt）精准折行
    fig_obj = ax.figure
    ax_pos = ax.get_position()
    ax_w_in = float(fig_obj.get_size_inches()[0] * ax_pos.width) if fig_obj is not None else (11.0 if has_other else 8.6)
    ax_h_in = float(fig_obj.get_size_inches()[1] * ax_pos.height) if fig_obj is not None else 7.2
    ax_w_pt = max(160.0, ax_w_in * 72.0)
    ax_h_pt = max(160.0, ax_h_in * 72.0)

    # 横向列坐标（自动切换单轨 2 列 / 双轨 4 列）
    rail_x, rail_w = 0.012, 0.044
    if not has_other:
        c1_x, c1_w = 0.074, 0.422
        c2_x, c2_w = 0.542, 0.446
        banner_main = (c1_x, (c2_x + c2_w) - c1_x)
        banner_other = None
    else:
        c1_x, c1_w = 0.068, 0.215
        c2_x, c2_w = 0.305, 0.235
        c3_x, c3_w = 0.568, 0.195
        c4_x, c4_w = 0.785, 0.203
        banner_main = (c1_x, (c2_x + c2_w) - c1_x)
        banner_other = (c3_x, (c4_x + c4_w) - c3_x)

    pad_pt = 4.5 if ax_w_in >= 6.0 else 3.2

    def _box_inner_w_pt(box_w_norm: float, *, centered: bool = False) -> float:
        stripe_w = min(0.006, box_w_norm * 0.03)
        extra_left = 0.0 if centered else (stripe_w + 0.010) * ax_w_pt
        return max(28.0, box_w_norm * ax_w_pt - 2.0 * pad_pt - extra_left)

    def _wrap_block_pt(raw_list: list[str], box_w_norm: float, fs: float, *, centered: bool = False) -> list[str]:
        inner_w = _box_inner_w_pt(box_w_norm, centered=centered)
        wrapped: list[str] = []
        for ln in raw_list:
            wrapped.extend(_wrap_prisma_by_pt(ln, inner_w, fs))
        return wrapped

    y_banner_bot = 0.928
    y_banner_h = 0.052
    y_top_avail = 0.908
    y_bot_avail = 0.044 if panel.get("show_audit_badge") else 0.022
    gap_y = 0.026
    usable_h = (y_top_avail - y_bot_avail) - gap_y * 4

    # 两轮收敛：先以物理宽初估字号折行，再依据最紧凑行高微调字号并重折，确保满宽排布且零穿框
    init_fs = min(8.2 if not has_other else 7.2, max(5.2, ax_w_in * (0.95 if not has_other else 0.68)))
    base_fs = init_fs
    band_hs: list[float] = []
    band_lines: list[int] = []
    for _pass in range(2):
        w_main_id = _wrap_block_pt(main_id_raw, c1_w, base_fs)
        w_main_rem = _wrap_block_pt(main_rem_raw, c2_w, base_fs)
        w_main_scr = _wrap_block_pt(main_scr_raw, c1_w, base_fs, centered=True)
        w_main_ex_scr = _wrap_block_pt(main_ex_scr_raw, c2_w, base_fs, centered=True)
        w_main_sgt = _wrap_block_pt(main_sgt_raw, c1_w, base_fs, centered=True)
        w_main_nr = _wrap_block_pt(main_nr_raw, c2_w, base_fs, centered=True)
        w_main_ass = _wrap_block_pt(main_ass_raw, c1_w, base_fs, centered=True)
        w_main_ex_el = _wrap_block_pt(main_ex_el_raw, c2_w, base_fs)
        w_inc = _wrap_block_pt(inc_lines, c1_w, base_fs, centered=True)

        w_other_id = _wrap_block_pt(other_id_raw, c3_w, base_fs) if has_other else []
        w_other_sgt = _wrap_block_pt(other_sgt_raw, c3_w, base_fs, centered=True) if has_other else []
        w_other_nr = _wrap_block_pt(other_nr_raw, c4_w, base_fs, centered=True) if has_other else []
        w_other_ass = _wrap_block_pt(other_ass_raw, c3_w, base_fs, centered=True) if has_other else []
        w_other_ex_el = _wrap_block_pt(other_ex_el_raw, c4_w, base_fs) if has_other else []

        band_lines = [
            max(len(w_main_id), len(w_main_rem), len(w_other_id), 2),
            max(len(w_main_scr), len(w_main_ex_scr), 2),
            max(len(w_main_sgt), len(w_main_nr), len(w_other_sgt), len(w_other_nr), 2),
            max(len(w_main_ass), len(w_main_ex_el), len(w_other_ass), len(w_other_ex_el), 2),
            max(len(w_inc), 2),
        ]
        weights = [ln + 1.15 for ln in band_lines]
        w_sum = sum(weights)
        band_hs = [usable_h * (w / w_sum) for w in weights]

        # 检查每个水平带的实际物理可用行高（pt）
        max_fit_fs = init_fs
        for bh, ln_cnt in zip(band_hs, band_lines):
            avail_h_pt = max(14.0, bh * ax_h_pt - 6.0)
            fit_fs = avail_h_pt / max(1.0, ln_cnt * 1.28)
            if fit_fs < max_fit_fs:
                max_fit_fs = fit_fs
        new_fs = max(4.6, min(init_fs, max_fit_fs))
        if abs(new_fs - base_fs) < 0.15:
            base_fs = new_fs
            break
        base_fs = new_fs

    band_ys: list[tuple[float, float]] = []  # (y_bottom, height)
    cur_y = y_top_avail
    for bh in band_hs:
        cur_y -= bh
        band_ys.append((cur_y, bh))
        cur_y -= gap_y

    hdr_fs = min(8.6, base_fs + 0.5)

    # 1. 顶部阶段横幅（含物理宽度安全缩放，防止紧凑面板下标题穿框）
    def _fit_single_line_fs(txt_s: str, box_w_norm: float, box_h_norm: float, target_fs: float) -> float:
        avail_w = max(20.0, box_w_norm * ax_w_pt - 8.0)
        avail_h = max(10.0, box_h_norm * ax_h_pt - 4.0)
        est_w = max(1.0, _estimate_text_width_pt(txt_s, target_fs) * 1.06)
        fs_out = target_fs
        if est_w > avail_w:
            fs_out = min(fs_out, target_fs * (avail_w / est_w))
        if fs_out * 1.25 > avail_h:
            fs_out = min(fs_out, avail_h / 1.25)
        return max(4.4, fs_out)

    main_banner_title = str(
        panel.get("main_track_title")
        or ("通过数据库与注册平台检索文献" if use_zh else "Identification of studies via databases and registers")
    )
    ax.add_patch(
        FancyBboxPatch(
            (banner_main[0], y_banner_bot),
            banner_main[1],
            y_banner_h,
            boxstyle="round,pad=0.0,rounding_size=0.010",
            facecolor=banner_main_bg,
            edgecolor=c_pri,
            linewidth=0.85,
            zorder=2,
        )
    )
    main_banner_fs = _fit_single_line_fs(main_banner_title, banner_main[1], y_banner_h, hdr_fs)
    ax.text(
        banner_main[0] + banner_main[1] / 2.0,
        y_banner_bot + y_banner_h / 2.0,
        _sanitize(main_banner_title),
        ha="center",
        va="center",
        fontsize=main_banner_fs,
        fontweight="bold",
        color=banner_main_fg,
        zorder=3,
    )

    if has_other and banner_other is not None:
        other_banner_title = str(
            panel.get("other_track_title")
            or ("通过其他途径检索文献" if use_zh else "Identification of studies via other methods")
        )
        ax.add_patch(
            FancyBboxPatch(
                (banner_other[0], y_banner_bot),
                banner_other[1],
                y_banner_h,
                boxstyle="round,pad=0.0,rounding_size=0.010",
                facecolor=banner_other_bg,
                edgecolor=c_sec,
                linewidth=0.85,
                zorder=2,
            )
        )
        other_banner_fs = _fit_single_line_fs(other_banner_title, banner_other[1], y_banner_h, hdr_fs * 0.94)
        ax.text(
            banner_other[0] + banner_other[1] / 2.0,
            y_banner_bot + y_banner_h / 2.0,
            _sanitize(other_banner_title),
            ha="center",
            va="center",
            fontsize=other_banner_fs,
            fontweight="bold",
            color=banner_other_fg,
            zorder=3,
        )

    # 2. 左侧三阶段竖向色带标签栏（Identification / Screening / Included）
    custom_stages = panel.get("stage_labels")
    if isinstance(custom_stages, (list, tuple)) and len(custom_stages) >= 3:
        stage_names = [str(custom_stages[0]), str(custom_stages[1]), str(custom_stages[2])]
    elif use_zh:
        stage_names = ["检索识别", "文献筛选", "最终纳入"]
    else:
        stage_names = ["Identification", "Screening", "Included"]

    stage_spans = [
        (band_ys[0][0], band_ys[0][1]),
        (band_ys[3][0], (band_ys[1][0] + band_ys[1][1]) - band_ys[3][0]),
        (band_ys[4][0], band_ys[4][1]),
    ]
    for si, ((sy, sh), sname) in enumerate(zip(stage_spans, stage_names)):
        ax.add_patch(
            FancyBboxPatch(
                (rail_x, sy),
                rail_w,
                sh,
                boxstyle="round,pad=0.0,rounding_size=0.009",
                facecolor=stage_bgs[si],
                edgecolor=stage_accents[si],
                linewidth=0.85,
                zorder=2,
            )
        )
        # 旋转 90° 后文本长度沿 sh 方向，宽度沿 rail_w 方向，严格按物理尺寸防溢出
        avail_len_pt = max(16.0, sh * ax_h_pt - 6.0)
        avail_thick_pt = max(8.0, rail_w * ax_w_pt - 4.0)
        est_len_pt = max(1.0, _estimate_text_width_pt(sname, 8.0) * 1.08)
        rail_fs = min(8.0, 8.0 * (avail_len_pt / est_len_pt), avail_thick_pt * 0.72)
        rail_fs = max(4.4, rail_fs)
        ax.text(
            rail_x + rail_w / 2.0,
            sy + sh / 2.0,
            _sanitize(sname),
            ha="center",
            va="center",
            rotation=90,
            fontsize=rail_fs,
            fontweight="bold",
            color=stage_fgs[si],
            zorder=3,
        )

    # 3. 节点圆角卡片绘制辅助函数（含双重物理宽高安全兜底，100% 零穿框）
    def _draw_card(
        x: float,
        y: float,
        w: float,
        h: float,
        lines: list[str],
        accent_hex: str,
        *,
        center_text: bool = False,
    ) -> dict[str, float]:
        ax.add_patch(
            FancyBboxPatch(
                (x, y),
                w,
                h,
                boxstyle="round,pad=0.0,rounding_size=0.010",
                facecolor=card_bg,
                edgecolor=card_edge,
                linewidth=0.85,
                zorder=2,
            )
        )
        # 左缘细色条点缀
        stripe_w = min(0.006, w * 0.03)
        ax.add_patch(
            FancyBboxPatch(
                (x, y + 0.003),
                stripe_w,
                max(0.004, h - 0.006),
                boxstyle="round,pad=0.0,rounding_size=0.003",
                facecolor=accent_hex,
                edgecolor="none",
                zorder=3,
            )
        )
        # 双重安全兜底：核验最长行估算宽度与总行高是否严格落于盒内
        card_fs = base_fs
        inner_w_pt = _box_inner_w_pt(w, centered=center_text)
        inner_h_pt = max(12.0, h * ax_h_pt - 5.0)
        max_ln_pt = max((_estimate_text_width_pt(ln, card_fs) for ln in lines), default=1.0)
        tot_h_pt = max(1.0, len(lines) * card_fs * 1.24)
        scale = 1.0
        if max_ln_pt > inner_w_pt * 0.96:
            scale = min(scale, (inner_w_pt * 0.96) / max_ln_pt)
        if tot_h_pt > inner_h_pt * 0.96:
            scale = min(scale, (inner_h_pt * 0.96) / tot_h_pt)
        if scale < 1.0:
            card_fs = max(4.2, card_fs * scale)

        txt = _sanitize("\n".join(lines))
        tx = x + w / 2.0 if center_text else x + stripe_w + (0.008 if ax_w_in < 6.0 else 0.010)
        ha = "center" if center_text else "left"
        ax.text(
            tx,
            y + h / 2.0,
            txt,
            ha=ha,
            va="center",
            fontsize=card_fs,
            linespacing=1.22,
            color=card_fg,
            zorder=4,
        )
        return {
            "x": x,
            "y": y,
            "w": w,
            "h": h,
            "cx": x + w / 2.0,
            "cy": y + h / 2.0,
            "left": x,
            "right": x + w,
            "top": y + h,
            "bottom": y,
        }

    # 绘制主轨卡片
    b_main_id = _draw_card(c1_x, band_ys[0][0], c1_w, band_ys[0][1], w_main_id, c_pri)
    b_main_rem = _draw_card(c2_x, band_ys[0][0], c2_w, band_ys[0][1], w_main_rem, c_pri)
    b_main_scr = _draw_card(c1_x, band_ys[1][0], c1_w, band_ys[1][1], w_main_scr, c_sec, center_text=True)
    b_main_ex_scr = _draw_card(c2_x, band_ys[1][0], c2_w, band_ys[1][1], w_main_ex_scr, c_sec, center_text=True)
    b_main_sgt = _draw_card(c1_x, band_ys[2][0], c1_w, band_ys[2][1], w_main_sgt, c_sec, center_text=True)
    b_main_nr = _draw_card(c2_x, band_ys[2][0], c2_w, band_ys[2][1], w_main_nr, c_sec, center_text=True)
    b_main_ass = _draw_card(c1_x, band_ys[3][0], c1_w, band_ys[3][1], w_main_ass, c_sec, center_text=True)
    b_main_ex_el = _draw_card(c2_x, band_ys[3][0], c2_w, band_ys[3][1], w_main_ex_el, c_sec)
    b_inc = _draw_card(c1_x, band_ys[4][0], c1_w, band_ys[4][1], w_inc, c_ter, center_text=True)

    # 4. 纯正交箭头连接器（端点精准落于盒体边缘中点）
    def _arrow(x0: float, y0: float, x1: float, y1: float) -> None:
        ax.annotate(
            "",
            xy=(x1, y1),
            xytext=(x0, y0),
            arrowprops={
                "arrowstyle": "-|>,head_length=0.45,head_width=0.22",
                "color": arrow_col,
                "lw": 1.05,
                "shrinkA": 0.0,
                "shrinkB": 0.0,
            },
            zorder=5,
        )

    # 主轨箭头
    _arrow(b_main_id["right"], b_main_id["cy"], b_main_rem["left"], b_main_rem["cy"])
    _arrow(b_main_id["cx"], b_main_id["bottom"], b_main_scr["cx"], b_main_scr["top"])
    _arrow(b_main_scr["right"], b_main_scr["cy"], b_main_ex_scr["left"], b_main_ex_scr["cy"])
    _arrow(b_main_scr["cx"], b_main_scr["bottom"], b_main_sgt["cx"], b_main_sgt["top"])
    _arrow(b_main_sgt["right"], b_main_sgt["cy"], b_main_nr["left"], b_main_nr["cy"])
    _arrow(b_main_sgt["cx"], b_main_sgt["bottom"], b_main_ass["cx"], b_main_ass["top"])
    _arrow(b_main_ass["right"], b_main_ass["cy"], b_main_ex_el["left"], b_main_ex_el["cy"])
    _arrow(b_main_ass["cx"], b_main_ass["bottom"], b_inc["cx"], b_inc["top"])

    # 双轨：绘制右侧 other_methods 路径并正交折线汇入 Included
    if has_other:
        b_o_id = _draw_card(c3_x, band_ys[0][0], c3_w, band_ys[0][1], w_other_id, c_pri)
        b_o_sgt = _draw_card(c3_x, band_ys[2][0], c3_w, band_ys[2][1], w_other_sgt, c_sec, center_text=True)
        b_o_nr = _draw_card(c4_x, band_ys[2][0], c4_w, band_ys[2][1], w_other_nr, c_sec, center_text=True)
        b_o_ass = _draw_card(c3_x, band_ys[3][0], c3_w, band_ys[3][1], w_other_ass, c_sec, center_text=True)
        b_o_ex = _draw_card(c4_x, band_ys[3][0], c4_w, band_ys[3][1], w_other_ex_el, c_sec)

        _arrow(b_o_id["cx"], b_o_id["bottom"], b_o_sgt["cx"], b_o_sgt["top"])
        _arrow(b_o_sgt["right"], b_o_sgt["cy"], b_o_nr["left"], b_o_nr["cy"])
        _arrow(b_o_sgt["cx"], b_o_sgt["bottom"], b_o_ass["cx"], b_o_ass["top"])
        _arrow(b_o_ass["right"], b_o_ass["cy"], b_o_ex["left"], b_o_ex["cy"])

        # L 型正交折线：从 b_o_ass 底边中点向下至 b_inc 中心高度，再水平向左接入 b_inc 右边缘中点
        elbow_x = b_o_ass["cx"]
        elbow_y = b_inc["cy"]
        ax.plot(
            [elbow_x, elbow_x],
            [b_o_ass["bottom"], elbow_y],
            color=arrow_col,
            linewidth=1.05,
            solid_capstyle="butt",
            zorder=5,
        )
        _arrow(elbow_x, elbow_y, b_inc["right"], elbow_y)

    # 可选极简算术核验角标
    if bool(panel.get("show_audit_badge", False)):
        badge_accent = "#1F6F5B" if arith_ok else "#B83B2A"
        badge_bg = _mix_hex(badge_accent, "#FFFFFF", 0.86)
        badge_fg = palette.ensure_contrast(badge_accent, badge_bg, dark_bg=False, min_ratio=4.8)
        badge_txt = (
            ("PRISMA 算术核验通过" if use_zh else "PRISMA Arithmetic Check: OK")
            if arith_ok
            else (
                f"算术核验异常 ({len(mismatches)} 项)"
                if use_zh
                else f"Arithmetic Mismatch ({len(mismatches)})"
            )
        )
        ax.text(
            0.985,
            0.012,
            _sanitize(badge_txt),
            ha="right",
            va="bottom",
            fontsize=6.5,
            fontweight="bold",
            color=badge_fg,
            bbox={
                "boxstyle": "round,pad=0.25",
                "facecolor": badge_bg,
                "edgecolor": badge_accent,
                "linewidth": 0.7,
            },
            zorder=6,
        )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    counts_payload: dict[str, Any] = {
        "identified": id_total,
        "removed_before": rem_total,
        "screened": screened,
        "excluded_screening": excl_screen,
        "sought": sought,
        "not_retrieved": not_ret,
        "assessed": assessed,
        "excluded_eligibility": excl_elig_total,
        "included_studies": included_studies,
        "included_reports": included_reports,
    }
    if has_other:
        counts_payload["other_methods"] = {
            "identified": o_id_total,
            "sought": o_sought,
            "not_retrieved": o_not_ret,
            "assessed": o_assessed,
            "excluded_eligibility": o_excl_total,
            "included_studies": o_incl_explicit if o_incl_explicit is not None else other_remaining,
        }

    return {
        "stats": {
            "kind": "prisma_flow",
            "tracks": 2 if has_other else 1,
            "counts": counts_payload,
            "arithmetic_check": {
                "ok": arith_ok,
                "checks": checks,
                "mismatches": mismatches,
            },
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _pool_meta_effects(
    yi: np.ndarray,
    vi: np.ndarray,
    *,
    is_ratio: bool,
    z_crit: float,
    ci_level: float,
) -> dict[str, Any]:
    """对分析尺度下的效应量数组 yi 与方差数组 vi 执行逆方差固定效应与 DerSimonian-Laird 随机效应合并。"""
    from scipy import stats as sp_stats

    k = int(yi.size)
    if k < 1:
        raise ValueError("Meta 分析至少需要 1 项研究")

    # 1. Fixed-Effect (Inverse-Variance)
    w_fe = 1.0 / vi
    sum_w_fe = float(np.sum(w_fe))
    theta_fe = float(np.sum(w_fe * yi) / sum_w_fe)
    se_fe = float(math.sqrt(1.0 / sum_w_fe))
    z_fe = theta_fe / se_fe if se_fe > 0 else 0.0
    p_fe = float(2.0 * sp_stats.norm.sf(abs(z_fe)))
    fe_lo_raw = theta_fe - z_crit * se_fe
    fe_hi_raw = theta_fe + z_crit * se_fe
    w_fe_pct = (w_fe / sum_w_fe) * 100.0

    # 2. Heterogeneity (Cochran's Q, df, p_Q, Higgins I², DerSimonian-Laird τ²)
    df = k - 1
    q_val = float(np.sum(w_fe * ((yi - theta_fe) ** 2))) if df > 0 else 0.0
    p_q = float(sp_stats.chi2.sf(q_val, df)) if df > 0 else 1.0
    i2 = float(max(0.0, (q_val - df) / q_val) * 100.0) if (df > 0 and q_val > 0.0) else 0.0
    c_denom = sum_w_fe - float(np.sum(w_fe ** 2) / sum_w_fe)
    tau2 = float(max(0.0, (q_val - df) / c_denom)) if (df > 0 and c_denom > 0.0) else 0.0
    tau = float(math.sqrt(tau2))

    # 3. Random-Effects (DerSimonian-Laird)
    w_re = 1.0 / (vi + tau2)
    sum_w_re = float(np.sum(w_re))
    theta_re = float(np.sum(w_re * yi) / sum_w_re)
    se_re = float(math.sqrt(1.0 / sum_w_re))
    z_re = theta_re / se_re if se_re > 0 else 0.0
    p_re = float(2.0 * sp_stats.norm.sf(abs(z_re)))
    re_lo_raw = theta_re - z_crit * se_re
    re_hi_raw = theta_re + z_crit * se_re
    w_re_pct = (w_re / sum_w_re) * 100.0

    # 4. 95% Prediction Interval (k >= 3)
    pi_payload: dict[str, Any] | None = None
    if k >= 3:
        t_crit = float(sp_stats.t.ppf(1.0 - (1.0 - ci_level) / 2.0, df=k - 2))
        pi_half = t_crit * math.sqrt(tau2 + se_re ** 2)
        pi_lo_raw = theta_re - pi_half
        pi_hi_raw = theta_re + pi_half
        pi_payload = {
            "low": float(math.exp(pi_lo_raw)) if is_ratio else float(pi_lo_raw),
            "high": float(math.exp(pi_hi_raw)) if is_ratio else float(pi_hi_raw),
            "df": int(k - 2),
        }

    def _to_display(val: float) -> float:
        return float(math.exp(val)) if is_ratio else float(val)

    return {
        "k": k,
        "fixed": {
            "effect": _to_display(theta_fe),
            "ci_low": _to_display(fe_lo_raw),
            "ci_high": _to_display(fe_hi_raw),
            "yi": theta_fe,
            "se": se_fe,
            "z": float(z_fe),
            "p_value": p_fe,
            "sum_w": sum_w_fe,
        },
        "random": {
            "effect": _to_display(theta_re),
            "ci_low": _to_display(re_lo_raw),
            "ci_high": _to_display(re_hi_raw),
            "yi": theta_re,
            "se": se_re,
            "z": float(z_re),
            "p_value": p_re,
            "sum_w": sum_w_re,
            "prediction_interval": pi_payload,
        },
        "heterogeneity": {
            "Q": q_val,
            "df": int(df),
            "p_Q": p_q,
            "I2": i2,
            "tau2": tau2,
            "tau": tau,
        },
        "weights_fixed_pct": [float(x) for x in w_fe_pct],
        "weights_random_pct": [float(x) for x in w_re_pct],
    }


def compute_meta_analysis(
    studies: list[dict[str, Any]],
    *,
    effect_measure: str = "OR",
    model: str = "random",
    ci: float = 0.95,
) -> dict[str, Any]:
    """纯 NumPy + SciPy 出版级 Meta 分析计算引擎（支持 OR/RR/HR/MD/SMD、2×2 计数 + Haldane-Anscombe 校正、IV 固定效应、DL 随机效应、预测区间与亚组检验）。"""
    from scipy import stats as sp_stats

    if not isinstance(studies, list) or len(studies) == 0:
        raise ValueError("forest_meta 需要非空的 studies 列表")

    measure = str(effect_measure or "OR").upper().strip()
    if measure not in ("OR", "RR", "HR", "MD", "SMD"):
        raise ValueError(f"不支持的效应量类型 effect_measure={effect_measure!r}（仅支持 OR/RR/HR/MD/SMD）")

    model_norm = str(model or "random").lower().strip()
    if model_norm not in ("random", "fixed", "both"):
        raise ValueError(f"不支持的模型类型 model={model!r}（仅支持 random/fixed/both）")

    ci_level = float(ci)
    if not (0.5 <= ci_level < 1.0):
        raise ValueError(f"置信水平 ci 必须在 [0.5, 1.0) 内：{ci}")

    is_ratio = measure in ("OR", "RR", "HR")
    null_value = 1.0 if is_ratio else 0.0
    z_crit = float(sp_stats.norm.ppf(1.0 - (1.0 - ci_level) / 2.0))

    parsed_studies: list[dict[str, Any]] = []
    yi_list: list[float] = []
    vi_list: list[float] = []

    for idx, raw in enumerate(studies):
        if not isinstance(raw, dict):
            raise ValueError(f"studies[{idx}] 必须为字典")
        name = str(raw.get("study") or raw.get("label") or raw.get("name") or f"Study {idx + 1}")
        subgroup = raw.get("subgroup")
        subgroup_str = str(subgroup).strip() if subgroup is not None and str(subgroup).strip() else None

        ev_t = raw.get("events_t", raw.get("et"))
        tot_t = raw.get("total_t", raw.get("nt"))
        ev_c = raw.get("events_c", raw.get("ec"))
        tot_c = raw.get("total_c", raw.get("nc"))
        has_counts = all(v is not None for v in (ev_t, tot_t, ev_c, tot_c))
        continuity_corrected = False

        if has_counts:
            if measure not in ("OR", "RR"):
                raise ValueError(f"2×2 原始计数仅支持 OR / RR，当前 effect_measure={measure}")
            a_i = float(ev_t)
            nt_i = float(tot_t)
            c_i = float(ev_c)
            nc_i = float(tot_c)
            if nt_i <= 0 or nc_i <= 0 or a_i < 0 or c_i < 0 or a_i > nt_i or c_i > nc_i:
                raise ValueError(f"研究 {name!r} 的 2×2 计数无效")
            b_i = nt_i - a_i
            d_i = nc_i - c_i
            if a_i == 0.0 or b_i == 0.0 or c_i == 0.0 or d_i == 0.0:
                a_i += 0.5
                b_i += 0.5
                c_i += 0.5
                d_i += 0.5
                continuity_corrected = True
            if measure == "OR":
                yi = math.log((a_i * d_i) / (b_i * c_i))
                vi = (1.0 / a_i) + (1.0 / b_i) + (1.0 / c_i) + (1.0 / d_i)
            else:  # RR (Katz log-RR)
                nt_adj = a_i + b_i
                nc_adj = c_i + d_i
                yi = math.log((a_i / nt_adj) / (c_i / nc_adj))
                vi = (1.0 / a_i) - (1.0 / nt_adj) + (1.0 / c_i) - (1.0 / nc_adj)
            se = math.sqrt(vi)
            eff_disp = math.exp(yi)
            lo_disp = math.exp(yi - z_crit * se)
            hi_disp = math.exp(yi + z_crit * se)
        else:
            raw_eff = None
            for k_alias in ("effect", "estimate", "es", measure.lower(), measure):
                if raw.get(k_alias) is not None:
                    raw_eff = raw.get(k_alias)
                    break
            if raw_eff is None:
                raise ValueError(f"研究 {name!r} 缺少 effect 或 2×2 计数数据")
            eff_val = float(raw_eff)
            if not math.isfinite(eff_val):
                raise ValueError(f"研究 {name!r} 的 effect 不是有限数值")
            if is_ratio:
                if eff_val <= 0.0:
                    raise ValueError(f"比值型效应量 {measure} 必须 > 0，研究 {name!r} 为 {eff_val}")
                yi = math.log(eff_val)
            else:
                yi = eff_val

            raw_se = raw.get("se", raw.get("sei"))
            raw_vi = raw.get("vi", raw.get("variance"))
            raw_lo = raw.get("ci_low", raw.get("lower"))
            raw_hi = raw.get("ci_high", raw.get("upper"))

            if raw_se is not None:
                se = float(raw_se)
                if not math.isfinite(se) or se <= 0.0:
                    raise ValueError(f"研究 {name!r} 的 se 必须 > 0")
                vi = se ** 2
                lo_disp = math.exp(yi - z_crit * se) if is_ratio else (yi - z_crit * se)
                hi_disp = math.exp(yi + z_crit * se) if is_ratio else (yi + z_crit * se)
            elif raw_vi is not None:
                vi = float(raw_vi)
                if not math.isfinite(vi) or vi <= 0.0:
                    raise ValueError(f"研究 {name!r} 的方差 vi 必须 > 0")
                se = math.sqrt(vi)
                lo_disp = math.exp(yi - z_crit * se) if is_ratio else (yi - z_crit * se)
                hi_disp = math.exp(yi + z_crit * se) if is_ratio else (yi + z_crit * se)
            elif raw_lo is not None and raw_hi is not None:
                lo_disp = float(raw_lo)
                hi_disp = float(raw_hi)
                if not (math.isfinite(lo_disp) and math.isfinite(hi_disp)):
                    raise ValueError(f"研究 {name!r} 的置信区间包含非有限值")
                if is_ratio:
                    if lo_disp <= 0.0 or hi_disp <= lo_disp:
                        raise ValueError(f"研究 {name!r} 的比值型置信区间无效：[{lo_disp}, {hi_disp}]")
                    se = (math.log(hi_disp) - math.log(lo_disp)) / (2.0 * z_crit)
                else:
                    if hi_disp <= lo_disp:
                        raise ValueError(f"研究 {name!r} 的置信区间无效：[{lo_disp}, {hi_disp}]")
                    se = (hi_disp - lo_disp) / (2.0 * z_crit)
                vi = se ** 2
            else:
                raise ValueError(f"研究 {name!r} 必须提供 se、vi 或 (ci_low, ci_high)")
            eff_disp = eff_val

        yi_list.append(yi)
        vi_list.append(vi)
        parsed_studies.append({
            "study": name,
            "subgroup": subgroup_str,
            "yi": float(yi),
            "vi": float(vi),
            "se": float(se),
            "effect": float(eff_disp),
            "ci_low": float(lo_disp),
            "ci_high": float(hi_disp),
            "events_t": int(round(float(ev_t))) if has_counts else None,
            "total_t": int(round(float(tot_t))) if has_counts else None,
            "events_c": int(round(float(ev_c))) if has_counts else None,
            "total_c": int(round(float(tot_c))) if has_counts else None,
            "continuity_corrected": continuity_corrected,
        })

    yi_arr = np.asarray(yi_list, dtype=float)
    vi_arr = np.asarray(vi_list, dtype=float)
    pooled = _pool_meta_effects(yi_arr, vi_arr, is_ratio=is_ratio, z_crit=z_crit, ci_level=ci_level)

    for idx, st in enumerate(parsed_studies):
        st["weight_fixed_pct"] = pooled["weights_fixed_pct"][idx]
        st["weight_random_pct"] = pooled["weights_random_pct"][idx]
        st["weight_pct"] = (
            st["weight_fixed_pct"] if model_norm == "fixed" else st["weight_random_pct"]
        )

    # 亚组分析与组间异质性检验（Q_between）
    subgroups_out: list[dict[str, Any]] = []
    subgroup_diff: dict[str, Any] | None = None
    has_subgroups = any(st["subgroup"] is not None for st in parsed_studies)
    if has_subgroups:
        order: list[str] = []
        grouped_idx: dict[str, list[int]] = {}
        for idx, st in enumerate(parsed_studies):
            sg = st["subgroup"] or "Other"
            if sg not in grouped_idx:
                order.append(sg)
                grouped_idx[sg] = []
            grouped_idx[sg].append(idx)

        sum_q_within_fe = 0.0
        sg_re_thetas: list[float] = []
        sg_re_weights: list[float] = []

        for sg in order:
            idxs = grouped_idx[sg]
            sg_pool = _pool_meta_effects(
                yi_arr[idxs],
                vi_arr[idxs],
                is_ratio=is_ratio,
                z_crit=z_crit,
                ci_level=ci_level,
            )
            sum_q_within_fe += sg_pool["heterogeneity"]["Q"]
            se_sg_re = sg_pool["random"]["se"]
            sg_re_thetas.append(sg_pool["random"]["yi"])
            sg_re_weights.append(1.0 / (se_sg_re ** 2) if se_sg_re > 0 else 0.0)
            subgroups_out.append({
                "name": sg,
                "k": sg_pool["k"],
                "indices": idxs,
                "fixed": {k: v for k, v in sg_pool["fixed"].items() if k != "sum_w"},
                "random": {k: v for k, v in sg_pool["random"].items() if k != "sum_w"},
                "heterogeneity": sg_pool["heterogeneity"],
                "weight_fixed_pct": float(sum(parsed_studies[i]["weight_fixed_pct"] for i in idxs)),
                "weight_random_pct": float(sum(parsed_studies[i]["weight_random_pct"] for i in idxs)),
            })

        if len(order) >= 2:
            df_b = len(order) - 1
            q_b_fe = max(0.0, pooled["heterogeneity"]["Q"] - sum_q_within_fe)
            p_b_fe = float(sp_stats.chi2.sf(q_b_fe, df_b))

            w_b_arr = np.asarray(sg_re_weights, dtype=float)
            th_b_arr = np.asarray(sg_re_thetas, dtype=float)
            w_b_sum = float(np.sum(w_b_arr))
            if w_b_sum > 0:
                th_b_bar = float(np.sum(w_b_arr * th_b_arr) / w_b_sum)
                q_b_re = float(np.sum(w_b_arr * ((th_b_arr - th_b_bar) ** 2)))
            else:
                q_b_re = 0.0
            p_b_re = float(sp_stats.chi2.sf(q_b_re, df_b))

            use_fe_diff = (model_norm == "fixed")
            subgroup_diff = {
                "Q_between": float(q_b_fe if use_fe_diff else q_b_re),
                "df": int(df_b),
                "p_between": float(p_b_fe if use_fe_diff else p_b_re),
                "fixed": {"Q_between": float(q_b_fe), "df": int(df_b), "p_between": p_b_fe},
                "random": {"Q_between": float(q_b_re), "df": int(df_b), "p_between": p_b_re},
            }

    fixed_clean = {k: v for k, v in pooled["fixed"].items() if k != "sum_w"}
    random_clean = {k: v for k, v in pooled["random"].items() if k != "sum_w"}

    return {
        "kind": "forest_meta",
        "effect_measure": measure,
        "scale": "log" if is_ratio else "linear",
        "null_value": null_value,
        "model": model_norm,
        "ci_level": ci_level,
        "k": pooled["k"],
        "studies": parsed_studies,
        "fixed": fixed_clean,
        "random": random_clean,
        "overall": fixed_clean if model_norm == "fixed" else random_clean,
        "heterogeneity": pooled["heterogeneity"],
        "subgroups": subgroups_out,
        "subgroup_differences": subgroup_diff,
    }


def _draw_forest_meta(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制 NEJM / Lancet 出版级 Meta 分析森林图（单 ax 内嵌分栏三线表 + 权重方块 + 置信须 + 菱形合并效应 + 异质性脚注）。"""
    from matplotlib.patches import Polygon
    from matplotlib.ticker import FixedFormatter, FixedLocator

    studies_in = panel.get("studies")
    effect_measure = str(panel.get("effect_measure", "OR")).upper().strip()
    model = str(panel.get("model", "random")).lower().strip()
    ci_level = float(panel.get("ci", 0.95))
    title = str(panel.get("title", ""))
    show_pi = bool(panel.get("show_prediction_interval", False))

    meta = compute_meta_analysis(
        studies_in,
        effect_measure=effect_measure,
        model=model,
        ci=ci_level,
    )
    is_ratio = meta["scale"] == "log"
    null_val = meta["null_value"]
    parsed = meta["studies"]
    subgroups = meta["subgroups"]
    het = meta["heterogeneity"]
    has_counts = any(st["events_t"] is not None for st in parsed)

    # 计算当前面板物理宽高（英寸），自动区分单图宽版与 figure_composer 紧凑半宽面板
    fig_obj = ax.figure
    ax_pos = ax.get_position()
    ax_w_in = float(fig_obj.get_size_inches()[0] * ax_pos.width) if fig_obj is not None else 9.6
    ax_h_in = float(fig_obj.get_size_inches()[1] * ax_pos.height) if fig_obj is not None else 6.0
    ax_w_pt = max(180.0, ax_w_in * 72.0)
    ax_h_pt = max(150.0, ax_h_in * 72.0)
    compact = ax_w_in < 6.5

    # 构建表格行结构
    rows: list[dict[str, Any]] = []
    if subgroups:
        for sg in subgroups:
            rows.append({"kind": "subgroup_header", "label": sg["name"]})
            for idx in sg["indices"]:
                rows.append({"kind": "study", "data": parsed[idx]})
            sg_est = sg["fixed"] if model == "fixed" else sg["random"]
            sg_wt = sg["weight_fixed_pct"] if model == "fixed" else sg["weight_random_pct"]
            sg_het = sg["heterogeneity"]
            sg_lbl = (
                f"Subtotal ({sg['name']}; I²={sg_het['I2']:.0f}%)"
                if compact
                else f"Subtotal ({sg['name']}; I² = {sg_het['I2']:.1f}%)"
            )
            rows.append({
                "kind": "subgroup_summary",
                "label": sg_lbl,
                "effect": sg_est["effect"],
                "ci_low": sg_est["ci_low"],
                "ci_high": sg_est["ci_high"],
                "weight_pct": sg_wt,
            })
    else:
        for st in parsed:
            rows.append({"kind": "study", "data": st})

    if model == "both":
        rows.append({
            "kind": "overall_fixed",
            "label": "Overall (FE)" if compact else "Fixed-Effect (IV)",
            "effect": meta["fixed"]["effect"],
            "ci_low": meta["fixed"]["ci_low"],
            "ci_high": meta["fixed"]["ci_high"],
            "weight_pct": 100.0,
        })
        rows.append({
            "kind": "overall_random",
            "label": "Overall (RE, DL)" if compact else "Random-Effects (DL)",
            "effect": meta["random"]["effect"],
            "ci_low": meta["random"]["ci_low"],
            "ci_high": meta["random"]["ci_high"],
            "weight_pct": 100.0,
            "pi": meta["random"]["prediction_interval"] if show_pi else None,
        })
    elif model == "fixed":
        rows.append({
            "kind": "overall_fixed",
            "label": "Overall (FE)" if compact else "Overall (Fixed-Effect, IV)",
            "effect": meta["fixed"]["effect"],
            "ci_low": meta["fixed"]["ci_low"],
            "ci_high": meta["fixed"]["ci_high"],
            "weight_pct": 100.0,
        })
    else:
        rows.append({
            "kind": "overall_random",
            "label": "Overall (RE, DL)" if compact else "Overall (Random-Effects, DL)",
            "effect": meta["random"]["effect"],
            "ci_low": meta["random"]["ci_low"],
            "ci_high": meta["random"]["ci_high"],
            "weight_pct": 100.0,
            "pi": meta["random"]["prediction_interval"] if show_pi else None,
        })

    n_rows = len(rows)
    ax.axis("off")
    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(0.0, 1.0)

    bg = theme["bg"]
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    ax.set_facecolor(bg)

    c_pri = colors[0] if colors else "#1F4E79"
    c_acc = colors[1] if len(colors) > 1 else "#C05621"
    c_sub = colors[2] if len(colors) > 2 else "#1F6F5B"
    zebra_bg = palette.nudge_away_from_tailwind("#F4F5F7")
    rule_col = palette.ensure_contrast(sec, bg, dark_bg=(theme.get("polarity") == "dark"), min_ratio=3.2)

    def _fmt_eff(val: float) -> str:
        if is_ratio:
            return f"{val:.2f}"
        return f"{val:.2f}".replace("-", "\u2212")

    # 自适应字号（紧凑面板平滑缩放 6.2-7.4pt，宽图 8.0-9.0pt）
    if compact:
        w_ratio = max(0.0, min(1.0, (ax_w_in - 3.5) / (6.5 - 3.5)))
        fs_row = min(6.2 + 1.2 * w_ratio, max(5.9, 10.6 - n_rows * 0.22))
        fs_hdr = min(7.4, fs_row + 0.2)
    else:
        fs_row = max(7.2, min(9.0, 12.2 - n_rows * 0.24))
        fs_hdr = min(9.2, fs_row + 0.35)

    # 先构建底部异质性脚注，以便根据真实行数精准分配三层垂直留白（刻度 / Favours / 脚注）
    has_sg_diff = meta["subgroup_differences"] is not None
    ov = meta["overall"]
    p_q_str = _format_p_mathtext(het["p_Q"])
    p_ov_str = _format_p_mathtext(ov["p_value"])
    z_ov_str = f"{ov['z']:.2f}".replace("-", "\u2212")
    ci_pct_lbl = int(round(ci_level * 100))
    pi_obj = meta["random"]["prediction_interval"] if (show_pi and model in ("random", "both")) else None
    pi_note = (
        f"{ci_pct_lbl}% PI: [{_fmt_eff(pi_obj['low'])}, {_fmt_eff(pi_obj['high'])}]"
        if pi_obj is not None
        else ""
    )

    if compact:
        line1 = (
            f"Heterogeneity: $Q$ = {het['Q']:.2f}, $df$ = {het['df']}, {p_q_str}, "
            f"$I^2$ = {het['I2']:.1f}%"
        )
        line2 = f"Overall effect: $Z$ = {z_ov_str}, {p_ov_str}" + (f"  |  {pi_note}" if pi_note else "")
        foot_lines = [line1, line2]
    else:
        line1 = (
            f"Heterogeneity: $Q$ = {het['Q']:.2f}, $df$ = {het['df']}, {p_q_str}, "
            f"$I^2$ = {het['I2']:.1f}%, $\\tau^2$ = {het['tau2']:.4f}  |  "
            f"Overall effect: $Z$ = {z_ov_str}, {p_ov_str}"
        )
        foot_lines = [line1]
        if pi_note:
            foot_lines.append(f"Random-effects prediction interval (dashed line): {pi_note}")

    if has_sg_diff and meta["subgroup_differences"] is not None:
        sd = meta["subgroup_differences"]
        p_b_str = _format_p_mathtext(sd["p_between"])
        sg_prefix = "Subgroup diff.: " if compact else "Test for subgroup differences: "
        foot_lines.append(
            f"{sg_prefix}$Q_{{\\mathrm{{between}}}}$ = {sd['Q_between']:.2f}, "
            f"$df$ = {sd['df']}, {p_b_str}"
        )

    # 脚注字号限宽保护，确保绝不向右伸出面板 [0, 1] 边界
    foot_fs = max(5.5, fs_row - 0.55)
    max_foot_plain = max(
        len(re.sub(r"\$|\\mathrm\{|\}|\\tau|\^2|_\{[^}]*\}", "", ln))
        for ln in foot_lines
    )
    est_foot_w_pt = max_foot_plain * 0.50 * foot_fs
    avail_foot_pt = ax_w_pt * 0.96
    if est_foot_w_pt > avail_foot_pt:
        foot_fs = max(4.8, foot_fs * (avail_foot_pt / est_foot_w_pt))

    # 垂直布局：三层（刻度数字 / 双向 Favours / 异质性脚注）按真实物理高度严格错开零碰撞
    line_h_norm = (foot_fs * 1.32) / ax_h_pt
    y_foot = 0.010
    foot_top = y_foot + len(foot_lines) * line_h_norm
    y_fav = foot_top + max(0.038 if compact else 0.032, 1.55 * line_h_norm)
    y_tbl_bot = y_fav + max(0.076 if compact else 0.068, 2.85 * line_h_norm)
    y_tbl_bot = min(0.32, y_tbl_bot)
    y_tbl_top = 0.965
    y_tbl_h = max(0.45, y_tbl_top - y_tbl_bot)

    # 列宽分配（单 ax 内 0..1 归一化坐标，严格分界零侵入）
    if has_counts:
        if compact:
            x_study = 0.005
            study_max_w = 0.200
            x_ev_t = 0.265
            x_ev_c = 0.345
            fp_x0, fp_w = 0.365, 0.255
            x_ci_r = 0.875
            x_wt_r = 0.996
            wt_hdr_lbl = "Wt(%)"
        else:
            x_study = 0.015
            study_max_w = 0.215
            x_ev_t = 0.275
            x_ev_c = 0.365
            fp_x0, fp_w = 0.400, 0.305
            x_ci_r = 0.892
            x_wt_r = 0.985
            wt_hdr_lbl = "Weight"
    else:
        if compact:
            x_study = 0.005
            study_max_w = 0.245
            x_ev_t = 0.0
            x_ev_c = 0.0
            fp_x0, fp_w = 0.270, 0.340  # [0.27, 0.61]
            x_ci_r = 0.870              # 右对齐至 0.87，与 0.61 留足净空
            x_wt_r = 0.998              # 右对齐至 1.00，与 0.87 留足 0.13 宽距
            wt_hdr_lbl = "Wt(%)"
        else:
            x_study = 0.015
            study_max_w = 0.275
            x_ev_t = 0.0
            x_ev_c = 0.0
            fp_x0, fp_w = 0.300, 0.385
            x_ci_r = 0.885
            x_wt_r = 0.985
            wt_hdr_lbl = "Weight"

    span_label_max_w = max(study_max_w, fp_x0 - x_study - 0.012)

    def _clip_study_label(txt_s: str, fs: float, *, bold: bool = False, max_w: float | None = None) -> str:
        s_clean = _sanitize(txt_s)
        lim_w = study_max_w if max_w is None else max_w
        max_pt = max(24.0, lim_w * ax_w_pt)
        mul = 1.06 if bold else 1.0
        if _estimate_text_width_pt(s_clean, fs) * mul <= max_pt:
            return s_clean
        ell = "…"
        ell_pt = _estimate_text_width_pt(ell, fs) * mul
        acc = ""
        acc_pt = 0.0
        for ch in s_clean:
            cw = _char_width_pt(ch, fs) * mul
            if acc_pt + cw + ell_pt > max_pt:
                break
            acc += ch
            acc_pt += cw
        return (acc.rstrip(" ,;-") + ell) if acc else s_clean[:6]

    ax_tbl = ax.inset_axes([0.0, y_tbl_bot, 1.0, y_tbl_h])
    ax_tbl.set_facecolor(bg)
    ax_tbl.axis("off")
    ax_tbl.set_xlim(0.0, 1.0)
    # y=-1.35 为表头行，y=0..n_rows-1 为数据/汇总行
    y_lim_top = -1.85
    y_lim_bot = n_rows - 0.15
    ax_tbl.set_ylim(y_lim_bot, y_lim_top)

    ax_fp = ax.inset_axes([fp_x0, y_tbl_bot, fp_w, y_tbl_h])
    ax_fp.set_facecolor("none")
    ax_fp.set_ylim(y_lim_bot, y_lim_top)
    for sp_name in ("top", "left", "right"):
        ax_fp.spines[sp_name].set_visible(False)
    ax_fp.spines["bottom"].set_color(ink)
    ax_fp.spines["bottom"].set_linewidth(0.85)
    ax_fp.set_yticks([])

    # 计算森林图 x 轴范围与整齐刻度
    all_pts: list[float] = [null_val]
    for r in rows:
        if r["kind"] == "study":
            all_pts.extend([r["data"]["effect"], r["data"]["ci_low"], r["data"]["ci_high"]])
        elif r["kind"] in ("subgroup_summary", "overall_fixed", "overall_random"):
            all_pts.extend([r["effect"], r["ci_low"], r["ci_high"]])
            if r.get("pi"):
                all_pts.extend([r["pi"]["low"], r["pi"]["high"]])

    if is_ratio:
        ax_fp.set_xscale("log")
        # 若用户显式指定 xlim，尊重用户设置；否则按分位数防极端 CI 撑爆轴宽
        if panel.get("xlim") and len(panel["xlim"]) == 2:
            x_min, x_max = float(panel["xlim"][0]), float(panel["xlim"][1])
        else:
            pos_pts = [p for p in all_pts if p > 0 and math.isfinite(p)]
            raw_lo = min(pos_pts)
            raw_hi = max(pos_pts)
            # 限制单侧极端倍数，防止某研究超宽 CI 把主体压扁
            x_min = max(raw_lo * 0.85, 0.05)
            x_max = min(raw_hi * 1.18, 20.0)
            x_min = min(x_min, 0.5)
            x_max = max(x_max, 2.0)
        ax_fp.set_xlim(x_min, x_max)
        # 优先对称倍频刻度并保证相邻对数刻度间隔 >= 0.22 log10 单位（杜绝 0.20 与 0.25 拥挤）
        pref_ticks = [0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 10.0, 20.0]
        raw_ticks = [t for t in pref_ticks if x_min * 0.99 <= t <= x_max * 1.01]
        if 1.0 not in raw_ticks and x_min < 1.0 < x_max:
            raw_ticks.append(1.0)
            raw_ticks.sort()
        ticks: list[float] = []
        min_log_gap = 0.28 if compact else 0.22
        for t in raw_ticks:
            if not ticks:
                ticks.append(t)
            elif abs(math.log10(t) - math.log10(ticks[-1])) >= min_log_gap:
                ticks.append(t)
            elif abs(t - 1.0) < 1e-9:
                ticks[-1] = 1.0
        if len(ticks) > (5 if compact else 6):
            slim = [t for t in (0.1, 0.25, 0.5, 1.0, 2.0, 4.0, 10.0) if x_min <= t <= x_max]
            ticks = slim if len(slim) >= 3 else ticks[::2]
        need_2dec = any((t < 1.0 and abs(round(t, 1) - t) > 1e-6) for t in ticks)

        def _fmt_log_tick(tv: float) -> str:
            if tv < 1.0:
                return f"{tv:.2f}" if need_2dec else f"{tv:.1f}"
            if tv < 10.0:
                return f"{tv:.1f}"
            return f"{int(round(tv))}"

        ax_fp.xaxis.set_major_locator(FixedLocator(ticks))
        ax_fp.xaxis.set_major_formatter(FixedFormatter([_fmt_log_tick(t) for t in ticks]))
        ax_fp.minorticks_off()
    else:
        if panel.get("xlim") and len(panel["xlim"]) == 2:
            x_min, x_max = float(panel["xlim"][0]), float(panel["xlim"][1])
        else:
            raw_lo = min(all_pts)
            raw_hi = max(all_pts)
            span = max(0.5, raw_hi - raw_lo)
            x_min = raw_lo - span * 0.12
            x_max = raw_hi + span * 0.12
        ax_fp.set_xlim(x_min, x_max)
        ax_fp.locator_params(axis="x", nbins=4 if compact else 5)

    ax_fp.tick_params(axis="x", labelsize=max(5.8, fs_row - 0.35), colors=ink, length=3.0, pad=2.5)

    # 三线表顶部粗线与表头下细线
    y_header_bottom = -0.62
    ax_tbl.plot([0.004, 0.996], [-1.75, -1.75], color=ink, linewidth=1.35, zorder=3)
    ax_tbl.plot([0.004, 0.996], [y_header_bottom, y_header_bottom], color=ink, linewidth=0.75, zorder=3)

    # 表头文字
    ax_tbl.text(x_study, -1.18, _sanitize(panel.get("study_header") or "Study"), ha="left", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    if has_counts:
        ax_tbl.text(x_ev_t, -1.18, _sanitize(panel.get("treatment_header") or "Treat\n(e/N)"), ha="right", va="center", fontsize=fs_hdr * 0.90, fontweight="bold", color=ink)
        ax_tbl.text(x_ev_c, -1.18, _sanitize(panel.get("control_header") or "Ctrl\n(e/N)"), ha="right", va="center", fontsize=fs_hdr * 0.90, fontweight="bold", color=ink)
    ax_tbl.text(fp_x0 + fp_w / 2.0, -1.18, _sanitize(f"{effect_measure} ({ci_pct_lbl}% CI)"), ha="center", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    ax_tbl.text(x_ci_r, -1.18, _sanitize(f"{effect_measure} [{ci_pct_lbl}% CI]"), ha="right", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)
    ax_tbl.text(x_wt_r, -1.18, wt_hdr_lbl, ha="right", va="center", fontsize=fs_hdr, fontweight="bold", color=ink)

    # 零效应竖直虚线与总体合并效应参考线：严格截断于表头底横线正下方，绝不穿透表头文字
    y_ref_top = y_header_bottom + 0.04  # 注意 y 轴反向，+0.04 位于表头底横线正下方
    ax_fp.plot([null_val, null_val], [y_ref_top, y_lim_bot], color=rule_col, linestyle="--", linewidth=0.95, zorder=1, clip_on=True)
    overall_ref = meta["overall"]["effect"]
    if x_min < overall_ref < x_max:
        ax_fp.plot([overall_ref, overall_ref], [y_ref_top, y_lim_bot], color=c_acc, linestyle=":", linewidth=0.85, alpha=0.82, zorder=1, clip_on=True)

    # 绘制每一行
    study_row_counter = 0
    first_overall_y: float | None = None
    for row_idx, r in enumerate(rows):
        rk = r["kind"]
        if rk == "study":
            st = r["data"]
            if study_row_counter % 2 == 1:
                ax_tbl.axhspan(row_idx - 0.48, row_idx + 0.48, xmin=0.004, xmax=0.996, color=zebra_bg, alpha=0.62, zorder=0)
            study_row_counter += 1

            indent = "  " if subgroups else ""
            study_lbl = _clip_study_label(f"{indent}{st['study']}", fs_row)
            ax_tbl.text(x_study, row_idx, study_lbl, ha="left", va="center", fontsize=fs_row, color=ink, zorder=2)
            if has_counts:
                t_str = f"{st['events_t']}/{st['total_t']}" if st["events_t"] is not None else "—"
                c_str = f"{st['events_c']}/{st['total_c']}" if st["events_c"] is not None else "—"
                ax_tbl.text(x_ev_t, row_idx, t_str, ha="right", va="center", fontsize=fs_row * 0.92, color=sec, zorder=2)
                ax_tbl.text(x_ev_c, row_idx, c_str, ha="right", va="center", fontsize=fs_row * 0.92, color=sec, zorder=2)
            ci_txt = f"{_fmt_eff(st['effect'])} [{_fmt_eff(st['ci_low'])}, {_fmt_eff(st['ci_high'])}]"
            ax_tbl.text(x_ci_r, row_idx, ci_txt, ha="right", va="center", fontsize=fs_row, color=ink, zorder=2)
            ax_tbl.text(x_wt_r, row_idx, f"{st['weight_pct']:.1f}%", ha="right", va="center", fontsize=fs_row, color=sec, zorder=2)

            # 森林图误差须（严格裁剪在 [x_min, x_max] 内，超界时绘制外指小箭头）
            lo_v, hi_v, est_v = st["ci_low"], st["ci_high"], st["effect"]
            lo_clamped = max(lo_v, x_min)
            hi_clamped = min(hi_v, x_max)
            ax_fp.plot([lo_clamped, hi_clamped], [row_idx, row_idx], color=c_pri, linewidth=1.20 if compact else 1.25, solid_capstyle="round", zorder=3, clip_on=True)
            if lo_v < x_min:
                ax_fp.annotate(
                    "",
                    xy=(x_min, row_idx),
                    xytext=(lo_clamped * (1.12 if is_ratio else 1.0) + (0.0 if is_ratio else (x_max - x_min) * 0.04), row_idx),
                    arrowprops={"arrowstyle": "-|>,head_length=0.35,head_width=0.18", "color": c_pri, "lw": 1.1},
                    zorder=4,
                    annotation_clip=True,
                )
            if hi_v > x_max:
                ax_fp.annotate(
                    "",
                    xy=(x_max, row_idx),
                    xytext=(hi_clamped / (1.12 if is_ratio else 1.0) - (0.0 if is_ratio else (x_max - x_min) * 0.04), row_idx),
                    arrowprops={"arrowstyle": "-|>,head_length=0.35,head_width=0.18", "color": c_pri, "lw": 1.1},
                    zorder=4,
                    annotation_clip=True,
                )
            # 权重比例缩放实心方块（面积与权重成正比）
            if x_min <= est_v <= x_max:
                sq_area = max(12.0, min(85.0 if compact else 115.0, 12.0 + st["weight_pct"] * (1.8 if compact else 2.4)))
                ax_fp.scatter([est_v], [row_idx], marker="s", s=sq_area, color=c_pri, edgecolors="#FFFFFF", linewidths=0.45, zorder=4, clip_on=True)

        elif rk == "subgroup_header":
            sg_hdr_lbl = _clip_study_label(r["label"], fs_row, bold=True, max_w=span_label_max_w)
            ax_tbl.text(x_study, row_idx, sg_hdr_lbl, ha="left", va="center", fontsize=fs_row, fontweight="bold", color=c_pri, zorder=2)

        elif rk in ("subgroup_summary", "overall_fixed", "overall_random"):
            is_overall = rk in ("overall_fixed", "overall_random")
            if is_overall and first_overall_y is None:
                first_overall_y = row_idx - 0.52
                ax_tbl.plot([0.004, 0.996], [first_overall_y, first_overall_y], color=rule_col, linewidth=0.75, zorder=3)

            d_col = c_sub if rk == "subgroup_summary" else (c_pri if rk == "overall_fixed" else c_acc)
            sum_lbl = _clip_study_label(r["label"], fs_row, bold=True, max_w=span_label_max_w)
            ax_tbl.text(
                x_study,
                row_idx,
                sum_lbl,
                ha="left",
                va="center",
                fontsize=fs_row,
                fontweight="bold",
                color=d_col if is_overall else ink,
                zorder=2,
            )
            ci_txt = f"{_fmt_eff(r['effect'])} [{_fmt_eff(r['ci_low'])}, {_fmt_eff(r['ci_high'])}]"
            ax_tbl.text(x_ci_r, row_idx, ci_txt, ha="right", va="center", fontsize=fs_row, fontweight="bold", color=ink, zorder=2)
            ax_tbl.text(x_wt_r, row_idx, f"{r['weight_pct']:.1f}%", ha="right", va="center", fontsize=fs_row, fontweight="bold", color=ink, zorder=2)

            # 经典高质感合并菱形 Diamond
            lo_d = max(r["ci_low"], x_min)
            hi_d = min(r["ci_high"], x_max)
            est_d = min(max(r["effect"], x_min), x_max)
            dh = 0.28 if is_overall else 0.23
            diamond = Polygon(
                [(lo_d, row_idx), (est_d, row_idx - dh), (hi_d, row_idx), (est_d, row_idx + dh)],
                closed=True,
                facecolor=d_col,
                edgecolor=ink,
                linewidth=0.65,
                alpha=0.92,
                zorder=5,
                clip_on=True,
            )
            ax_fp.add_patch(diamond)

            # 可选 95% 预测区间水平须
            if r.get("pi"):
                pi_lo = max(r["pi"]["low"], x_min)
                pi_hi = min(r["pi"]["high"], x_max)
                ax_fp.plot([pi_lo, pi_hi], [row_idx + dh + 0.10, row_idx + dh + 0.10], color=d_col, linewidth=1.1, linestyle="--", alpha=0.85, zorder=4, clip_on=True)

    # 三线表底部粗线（仅覆盖非森林图区，避免与 ax_fp 底轴重复）
    ax_tbl.plot([0.004, fp_x0 - 0.006], [n_rows - 0.35, n_rows - 0.35], color=ink, linewidth=1.1, zorder=3)
    ax_tbl.plot([fp_x0 + fp_w + 0.006, 0.996], [n_rows - 0.35, n_rows - 0.35], color=ink, linewidth=1.1, zorder=3)

    # 森林图 x 轴下方双向提示语（严格对齐零效应线两侧，与刻度及异质性脚注零碰撞）
    if is_ratio:
        null_frac = (math.log(null_val) - math.log(x_min)) / max(1e-9, math.log(x_max) - math.log(x_min))
    else:
        null_frac = (null_val - x_min) / max(1e-9, x_max - x_min)
    null_frac = min(0.80, max(0.20, null_frac))
    null_ax_x = fp_x0 + fp_w * null_frac

    fav_left = str(panel.get("favours_left") or "Favours Treatment")
    fav_right = str(panel.get("favours_right") or "Favours Control")
    fav_fs = max(5.6, fs_row - 0.35)
    ax.text(null_ax_x - 0.012, y_fav, _sanitize(f"← {fav_left}"), ha="right", va="center", fontsize=fav_fs, fontweight="bold", color=c_pri)
    ax.text(null_ax_x + 0.012, y_fav, _sanitize(f"{fav_right} →"), ha="left", va="center", fontsize=fav_fs, fontweight="bold", color=sec)

    # 底部异质性与总效应统计脚注栏（已按面板宽度折行并限宽）
    ax.text(
        0.006 if compact else 0.015,
        y_foot,
        "\n".join(foot_lines),
        ha="left",
        va="bottom",
        fontsize=foot_fs,
        linespacing=1.28,
        color=sec,
    )

    if title:
        ax.set_title(_sanitize(title), fontsize=11.0, fontweight="bold", pad=8, loc="left")

    return {
        "stats": meta,
        "brackets": [],
        "diagram_nodes": None,
    }
