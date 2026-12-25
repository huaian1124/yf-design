"""科研统计自动检验引擎（正态性/方差齐性诊断、参数与非参数假设检验、多重比较校正与 Markdown/JSON 报告）。"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import warnings as py_warnings
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats


def _clean_finite(values: Any) -> np.ndarray:
    """提取有限浮点数值，跳过 None、NaN 与 Inf。"""
    if values is None:
        return np.asarray([], dtype=float)
    cleaned: list[float] = []
    for v in values:
        if v is None:
            continue
        try:
            fv = float(v)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fv):
            cleaned.append(fv)
    return np.asarray(cleaned, dtype=float)


def _clean_paired(a: Any, b: Any) -> tuple[np.ndarray, np.ndarray]:
    """清洗配对样本，要求原始长度一致并同步过滤非有限值。"""
    seq_a = [] if a is None else list(a)
    seq_b = [] if b is None else list(b)
    if len(seq_a) != len(seq_b):
        raise ValueError(f"配对检验要求两组长度一致，实际为 {len(seq_a)} 与 {len(seq_b)}")
    ca: list[float] = []
    cb: list[float] = []
    for va, vb in zip(seq_a, seq_b):
        if va is None or vb is None:
            continue
        try:
            fa, fb = float(va), float(vb)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fa) and math.isfinite(fb):
            ca.append(fa)
            cb.append(fb)
    return np.asarray(ca, dtype=float), np.asarray(cb, dtype=float)


def summarize_group(values: Any, *, name: str = "") -> dict[str, Any]:
    """计算单组描述性统计量（含样本标准差、SEM 与 95% t 置信区间半宽）。"""
    arr = _clean_finite(values)
    n = int(arr.size)
    if n == 0:
        return {
            "name": str(name),
            "n": 0,
            "mean": 0.0,
            "median": 0.0,
            "sd": 0.0,
            "sem": 0.0,
            "ci95": 0.0,
            "iqr": 0.0,
            "q25": 0.0,
            "q75": 0.0,
            "min": 0.0,
            "max": 0.0,
        }
    mean_v = float(np.mean(arr))
    median_v = float(np.median(arr))
    q25 = float(np.percentile(arr, 25))
    q75 = float(np.percentile(arr, 75))
    iqr_v = float(q75 - q25)
    min_v = float(np.min(arr))
    max_v = float(np.max(arr))
    if n < 2:
        sd_v = 0.0
        sem_v = 0.0
        ci95_v = 0.0
    else:
        sd_v = float(np.std(arr, ddof=1))
        sem_v = float(sd_v / math.sqrt(n))
        ci95_v = float(stats.t.ppf(0.975, df=n - 1) * sem_v)
    return {
        "name": str(name),
        "n": n,
        "mean": mean_v,
        "median": median_v,
        "sd": sd_v,
        "sem": sem_v,
        "ci95": ci95_v,
        "iqr": iqr_v,
        "q25": q25,
        "q75": q75,
        "min": min_v,
        "max": max_v,
    }


def p_to_stars(p: float | None, *, four_star: bool = True) -> str:
    """将 p 值映射为科研显著性星号或 ns。"""
    if p is None or not math.isfinite(float(p)):
        return "ns"
    pv = float(p)
    if pv < 0.0001:
        return "****" if four_star else "***"
    if pv < 0.001:
        return "***"
    if pv < 0.01:
        return "**"
    if pv < 0.05:
        return "*"
    return "ns"


def _format_p_core(p: float | None, *, compact: bool = False) -> str:
    """格式化 p 值文本。"""
    if p is None or not math.isfinite(float(p)):
        return "p=nan" if compact else "p = nan"
    pv = float(p)
    if pv < 0.0001:
        return "p<0.0001" if compact else "p < 0.0001"
    if pv < 0.01:
        return f"p={pv:.4f}" if compact else f"p = {pv:.4f}"
    return f"p={pv:.3f}" if compact else f"p = {pv:.3f}"


def format_p_label(
    p: float | None,
    *,
    label_format: str = "stars",
    four_star: bool = True,
) -> str:
    """按指定格式生成显著性标注文本（stars / p / stars+p）。"""
    fmt = str(label_format or "stars").lower().strip()
    if fmt == "stars":
        return p_to_stars(p, four_star=four_star)
    if fmt == "p":
        return _format_p_core(p, compact=False)
    if fmt == "stars+p":
        stars = p_to_stars(p, four_star=four_star)
        return f"{stars} ({_format_p_core(p, compact=True)})"
    raise ValueError(f"不支持的 label_format：{label_format}（可选 stars / p / stars+p）")


def adjust_pvalues(pvals: list[float] | tuple[float, ...], method: str = "holm") -> list[float]:
    """多重比较 p 值校正（holm / bonferroni / fdr_bh / none），输出与输入等长同序且钳制在 [0, 1]。"""
    m = len(pvals)
    if m == 0:
        return []
    meth = str(method or "holm").lower().strip()
    raw = [
        min(1.0, max(0.0, float(p))) if (p is not None and math.isfinite(float(p))) else 1.0
        for p in pvals
    ]

    if meth == "none":
        return raw
    if meth == "bonferroni":
        return [min(1.0, max(0.0, p * m)) for p in raw]
    if meth == "holm":
        order = sorted(range(m), key=lambda i: raw[i])
        adj = [0.0] * m
        running_max = 0.0
        for rank, idx in enumerate(order):
            val = min(1.0, max(0.0, raw[idx] * (m - rank)))
            running_max = max(running_max, val)
            adj[idx] = running_max
        return adj
    if meth == "fdr_bh":
        order = sorted(range(m), key=lambda i: raw[i])
        adj = [0.0] * m
        running_min = 1.0
        for rank in range(m - 1, -1, -1):
            idx = order[rank]
            val = min(1.0, max(0.0, raw[idx] * m / (rank + 1)))
            running_min = min(running_min, val)
            adj[idx] = running_min
        return adj
    raise ValueError(f"不支持的多重比较校正方法：{method}（可选 holm / bonferroni / fdr_bh / none）")


def _pooled_sd(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = int(a.size), int(b.size)
    if na + nb <= 2:
        return 0.0
    va = float(np.var(a, ddof=1)) if na >= 2 else 0.0
    vb = float(np.var(b, ddof=1)) if nb >= 2 else 0.0
    pooled_var = ((na - 1) * va + (nb - 1) * vb) / (na + nb - 2)
    return math.sqrt(max(0.0, pooled_var))


def compare_two_groups(a: Any, b: Any, *, method: str = "welch") -> dict[str, Any]:
    """执行两组假设检验并计算对应效应量。"""
    meth = str(method or "welch").lower().strip()
    warn_list: list[str] = []

    if meth in ("paired_t", "wilcoxon"):
        arr_a, arr_b = _clean_paired(a, b)
    else:
        arr_a = _clean_finite(a)
        arr_b = _clean_finite(b)

    n_a, n_b = int(arr_a.size), int(arr_b.size)

    if meth in ("welch", "ttest"):
        eff_name = "hedges_g" if meth == "welch" else "cohens_d"
        if n_a < 2 or n_b < 2:
            warn_list.append(f"{meth} 检验需要每组至少 2 个有效样本（当前 n_a={n_a}, n_b={n_b}）")
            return {
                "method": meth,
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": 0.0,
                "effect_name": eff_name,
                "n_a": n_a,
                "n_b": n_b,
                "warnings": warn_list,
            }
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            res = stats.ttest_ind(arr_a, arr_b, equal_var=(meth == "ttest"))
        stat_v = float(res.statistic)
        pval = float(res.pvalue)
        mean_diff = float(np.mean(arr_a) - np.mean(arr_b))
        if not math.isfinite(stat_v) or not math.isfinite(pval):
            if abs(mean_diff) == 0.0:
                warn_list.append(f"{meth} 检验遇到零方差且均值相等退化样本，返回 p=1.0")
                stat_v, pval = 0.0, 1.0
            else:
                warn_list.append(f"{meth} 检验遇到零方差但均值不等退化样本（差值={mean_diff:g}），保留 p=0.0")
                stat_v = float("inf") if mean_diff > 0.0 else float("-inf")
                pval = 0.0
        sp = _pooled_sd(arr_a, arr_b)
        d = float((np.mean(arr_a) - np.mean(arr_b)) / sp) if sp > 0.0 else 0.0
        if meth == "welch":
            df_tot = n_a + n_b - 2
            j_corr = 1.0 - 3.0 / (4.0 * df_tot - 1.0) if df_tot >= 2 else 1.0
            eff = float(d * j_corr)
        else:
            eff = d
        return {
            "method": meth,
            "statistic": stat_v,
            "p_value": min(1.0, max(0.0, pval)),
            "effect_size": eff,
            "effect_name": eff_name,
            "n_a": n_a,
            "n_b": n_b,
            "warnings": warn_list,
        }

    if meth == "paired_t":
        if n_a < 2:
            warn_list.append(f"paired_t 检验需要至少 2 对有效样本（当前 n={n_a}）")
            return {
                "method": meth,
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": 0.0,
                "effect_name": "cohens_dz",
                "n_a": n_a,
                "n_b": n_b,
                "warnings": warn_list,
            }
        diff = arr_a - arr_b
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            res = stats.ttest_rel(arr_a, arr_b)
        stat_v = float(res.statistic)
        pval = float(res.pvalue)
        mean_diff = float(np.mean(diff))
        if not math.isfinite(stat_v) or not math.isfinite(pval):
            if abs(mean_diff) == 0.0:
                warn_list.append("paired_t 检验配对差值全为零（零方差），返回 p=1.0")
                stat_v, pval = 0.0, 1.0
            else:
                warn_list.append(f"paired_t 检验配对差值方差为零但均值非零（均值差={mean_diff:g}），保留 p=0.0")
                stat_v = float("inf") if mean_diff > 0.0 else float("-inf")
                pval = 0.0
        sd_diff = float(np.std(diff, ddof=1))
        dz = float(np.mean(diff) / sd_diff) if sd_diff > 0.0 else 0.0
        return {
            "method": meth,
            "statistic": stat_v,
            "p_value": min(1.0, max(0.0, pval)),
            "effect_size": dz,
            "effect_name": "cohens_dz",
            "n_a": n_a,
            "n_b": n_b,
            "warnings": warn_list,
        }

    if meth == "mannwhitney":
        if n_a < 1 or n_b < 1:
            warn_list.append(f"mannwhitney 检验需要非空样本（当前 n_a={n_a}, n_b={n_b}）")
            return {
                "method": meth,
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": 0.0,
                "effect_name": "rank_biserial_r",
                "n_a": n_a,
                "n_b": n_b,
                "warnings": warn_list,
            }
        res = stats.mannwhitneyu(arr_a, arr_b, alternative="two-sided")
        stat_v = float(res.statistic)
        pval = float(res.pvalue)
        r_rb = float((2.0 * stat_v) / (n_a * n_b) - 1.0)
        return {
            "method": meth,
            "statistic": stat_v,
            "p_value": min(1.0, max(0.0, pval)),
            "effect_size": r_rb,
            "effect_name": "rank_biserial_r",
            "n_a": n_a,
            "n_b": n_b,
            "warnings": warn_list,
        }

    if meth == "wilcoxon":
        if n_a < 1:
            warn_list.append("wilcoxon 检验需要至少 1 对有效样本")
            return {
                "method": meth,
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": 0.0,
                "effect_name": "rank_biserial_r",
                "n_a": n_a,
                "n_b": n_b,
                "warnings": warn_list,
            }
        diff = arr_a - arr_b
        nz = diff[diff != 0.0]
        if nz.size == 0:
            warn_list.append("配对差值全为零，Wilcoxon 检验返回 p=1.0")
            return {
                "method": meth,
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": 0.0,
                "effect_name": "rank_biserial_r",
                "n_a": n_a,
                "n_b": n_b,
                "warnings": warn_list,
            }
        if nz.size < n_a:
            warn_list.append(f"Wilcoxon 检验忽略了 {n_a - int(nz.size)} 对零差值")
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            res = stats.wilcoxon(arr_a, arr_b, alternative="two-sided")
        stat_v = float(res.statistic)
        pval = float(res.pvalue)
        if not math.isfinite(pval):
            pval = 1.0
        ranks = stats.rankdata(np.abs(nz))
        w_plus = float(np.sum(ranks[nz > 0.0]))
        w_minus = float(np.sum(ranks[nz < 0.0]))
        denom = w_plus + w_minus
        r_rb = float((w_plus - w_minus) / denom) if denom > 0.0 else 0.0
        return {
            "method": meth,
            "statistic": stat_v,
            "p_value": min(1.0, max(0.0, pval)),
            "effect_size": r_rb,
            "effect_name": "rank_biserial_r",
            "n_a": n_a,
            "n_b": n_b,
            "warnings": warn_list,
        }

    raise ValueError(f"不支持的两组检验方法：{method}（可选 welch / ttest / paired_t / mannwhitney / wilcoxon）")


def _normalize_groups(groups: dict[str, Any] | list[dict[str, Any]]) -> list[tuple[str, np.ndarray, list[Any]]]:
    """统一标准化分组输入为 [(group_name, clean_array, raw_sequence), ...]。"""
    out: list[tuple[str, np.ndarray, list[Any]]] = []
    if isinstance(groups, dict):
        for k, vals in groups.items():
            raw_seq = [] if vals is None else list(vals)
            out.append((str(k), _clean_finite(raw_seq), raw_seq))
    elif isinstance(groups, list):
        for i, item in enumerate(groups):
            if not isinstance(item, dict):
                raise ValueError(f"groups[{i}] 须为包含 values 的字典")
            name = str(item.get("label") or item.get("name") or f"G{i + 1}")
            vals = item.get("values")
            raw_seq = [] if vals is None else list(vals)
            out.append((name, _clean_finite(raw_seq), raw_seq))
    else:
        raise ValueError("groups 须为 dict[str, list] 或 list[dict]")
    if len(out) < 2:
        raise ValueError("多组比较至少需要 2 个分组")
    return out


def _resolve_group_index(ref: Any, group_order: list[str]) -> int:
    if isinstance(ref, int):
        if 0 <= ref < len(group_order):
            return ref
        raise ValueError(f"分组索引越界：{ref}（共 {len(group_order)} 组）")
    sref = str(ref)
    if sref in group_order:
        return group_order.index(sref)
    if sref.isdigit():
        idx = int(sref)
        if 0 <= idx < len(group_order):
            return idx
    raise ValueError(f"未找到分组：{ref}（可用分组：{group_order}）")


def _resolve_pairs(
    group_order: list[str],
    pairs: str | list[Any],
    control: Any = None,
) -> list[tuple[int, int]]:
    n = len(group_order)
    if isinstance(pairs, str):
        p_norm = pairs.lower().strip()
        if p_norm == "all":
            return list(itertools.combinations(range(n), 2))
        if p_norm == "vs_control":
            ctrl_idx = 0 if control is None else _resolve_group_index(control, group_order)
            return [(ctrl_idx, j) for j in range(n) if j != ctrl_idx]
        raise ValueError(f"不支持的 pairs 模式：{pairs}（可选 all / vs_control 或显式配对列表）")
    resolved: list[tuple[int, int]] = []
    for pair in pairs:
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            raise ValueError(f"显式配对项须为二元组：{pair}")
        ia = _resolve_group_index(pair[0], group_order)
        ib = _resolve_group_index(pair[1], group_order)
        if ia == ib:
            continue
        resolved.append((ia, ib))
    return resolved


def _run_omnibus_anova(arrays: list[np.ndarray]) -> dict[str, Any]:
    warn_list: list[str] = []
    if len(arrays) < 2 or any(g.size == 0 for g in arrays):
        warn_list.append("ANOVA 检验需要至少 2 个非空分组，已跳过并返回 p=1.0")
        return {
            "method": "anova",
            "statistic": 0.0,
            "p_value": 1.0,
            "effect_size": 0.0,
            "effect_name": "eta_squared",
            "label": "ANOVA: 样本不足（跳过）",
            "warnings": warn_list,
        }
    all_vals = np.concatenate(arrays)
    grand_mean = float(np.mean(all_vals))
    ss_between = float(sum(g.size * (float(np.mean(g)) - grand_mean) ** 2 for g in arrays))
    ss_total = float(sum(float(np.sum((g - grand_mean) ** 2)) for g in arrays))
    eta_sq = float(ss_between / ss_total) if ss_total > 0.0 else 0.0

    with py_warnings.catch_warnings():
        py_warnings.simplefilter("ignore")
        try:
            res = stats.f_oneway(*arrays)
            raw_stat = float(res.statistic)
            raw_p = float(res.pvalue)
        except ValueError as exc:
            warn_list.append(f"ANOVA 检验异常（{exc}），返回 p=1.0")
            return {
                "method": "anova",
                "statistic": 0.0,
                "p_value": 1.0,
                "effect_size": eta_sq,
                "effect_name": "eta_squared",
                "label": "ANOVA: 样本不足（跳过）",
                "warnings": warn_list,
            }

    if math.isfinite(raw_stat) and math.isfinite(raw_p):
        stat_v = raw_stat
        pval = min(1.0, max(0.0, raw_p))
        label = f"ANOVA: F = {stat_v:.2f}, {format_p_label(pval, label_format='p')}"
    elif ss_between > 0.0 and (math.isinf(raw_stat) or raw_p == 0.0):
        stat_v = float("inf")
        pval = 0.0
        warn_list.append("ANOVA 检验遇到全零方差异均值退化样本，保留 p=0.0")
        label = "ANOVA: F=inf, p < 0.0001 (零方差退化)"
    else:
        stat_v = 0.0
        pval = 1.0
        warn_list.append("ANOVA 检验遇到零方差等均值退化样本，返回 p=1.0")
        label = f"ANOVA: F = 0.00, {format_p_label(pval, label_format='p')}"

    return {
        "method": "anova",
        "statistic": stat_v,
        "p_value": pval,
        "effect_size": eta_sq,
        "effect_name": "eta_squared",
        "label": label,
        "warnings": warn_list,
    }


def _run_omnibus_kruskal(arrays: list[np.ndarray]) -> dict[str, Any]:
    with py_warnings.catch_warnings():
        py_warnings.simplefilter("ignore")
        try:
            res = stats.kruskal(*arrays)
            stat_v = float(res.statistic) if math.isfinite(float(res.statistic)) else 0.0
            pval = float(res.pvalue) if math.isfinite(float(res.pvalue)) else 1.0
        except ValueError:
            stat_v, pval = 0.0, 1.0
    pval = min(1.0, max(0.0, pval))
    n_total = int(sum(g.size for g in arrays))
    eps_sq = float(max(0.0, min(1.0, stat_v / (n_total - 1)))) if n_total > 1 else 0.0
    return {
        "method": "kruskal",
        "statistic": stat_v,
        "p_value": pval,
        "effect_size": eps_sq,
        "effect_name": "epsilon_squared",
        "label": f"Kruskal-Wallis: H = {stat_v:.2f}, {format_p_label(pval, label_format='p')}",
    }


def compare_multiple_groups(
    groups: dict[str, Any] | list[dict[str, Any]],
    *,
    method: str = "auto",
    pairs: str | list[Any] = "all",
    control: Any = None,
    correction: str = "holm",
    label_format: str = "stars",
    four_star: bool = True,
) -> dict[str, Any]:
    """多组统计假设检验（含 Shapiro-Wilk 正态性、Levene 方差齐性诊断、智能择法与多重比较校正）。"""
    norm_groups = _normalize_groups(groups)
    group_order = [name for name, _, _ in norm_groups]
    arrays = [arr for _, arr, _ in norm_groups]
    raw_seqs = [raw for _, _, raw in norm_groups]
    group_summaries = [summarize_group(arr, name=name) for name, arr, _ in norm_groups]
    warn_list: list[str] = []
    notes: list[str] = []

    # 1. 正态性诊断（Shapiro-Wilk）
    shapiro_info: dict[str, dict[str, Any]] = {}
    normal_flags: list[bool] = []
    for name, arr, _ in norm_groups:
        n = int(arr.size)
        if n < 3:
            msg = f"分组 {name} 样本量 n={n} < 3，跳过 Shapiro-Wilk 正态性检验"
            notes.append(msg)
            warn_list.append(msg)
            shapiro_info[name] = {"statistic": None, "p_value": None, "normal": False, "skipped": True}
            normal_flags.append(False)
        elif float(np.ptp(arr)) == 0.0:
            msg = f"分组 {name} 数值全相等（零方差），跳过 Shapiro-Wilk 检验"
            notes.append(msg)
            warn_list.append(msg)
            shapiro_info[name] = {"statistic": None, "p_value": None, "normal": False, "skipped": True}
            normal_flags.append(False)
        else:
            with py_warnings.catch_warnings():
                py_warnings.simplefilter("ignore")
                sw = stats.shapiro(arr)
            sw_stat = float(sw.statistic)
            sw_p = float(sw.pvalue)
            is_norm = bool(math.isfinite(sw_p) and sw_p >= 0.05)
            shapiro_info[name] = {"statistic": sw_stat, "p_value": sw_p, "normal": is_norm, "skipped": False}
            normal_flags.append(is_norm)
    normal_all = bool(normal_flags) and all(normal_flags)

    # 2. 方差齐性诊断（Levene）
    levene_p: float | None = None
    equal_var = False
    valid_for_levene = [arr for arr in arrays if arr.size >= 2]
    all_constant = all(arr.size == 0 or float(np.ptp(arr)) == 0.0 for arr in arrays)
    if len(valid_for_levene) == len(arrays) and not all_constant:
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            try:
                lev = stats.levene(*arrays)
                if math.isfinite(float(lev.pvalue)):
                    levene_p = float(lev.pvalue)
                    equal_var = bool(levene_p >= 0.05)
            except Exception as exc:  # pragma: no cover
                notes.append(f"Levene 方差齐性检验异常：{exc}")
    else:
        msg = "存在样本量 < 2 或全常量分组，跳过 Levene 方差齐性检验"
        notes.append(msg)
        warn_list.append(msg)

    assumptions = {
        "shapiro": shapiro_info,
        "normal_all": normal_all,
        "levene_p": levene_p,
        "equal_var": equal_var,
        "notes": notes,
    }

    # 3. 择法与总体检验
    method_req = str(method or "auto").lower().strip()
    corr_norm = str(correction or "holm").lower().strip()
    n_groups = len(norm_groups)
    omnibus: dict[str, Any] | None = None

    if method_req == "auto":
        if n_groups == 2:
            if normal_all and equal_var:
                pairwise_method = "ttest"
            elif normal_all:
                pairwise_method = "welch"
            else:
                pairwise_method = "mannwhitney"
            method_used = pairwise_method
        else:
            if normal_all:
                omnibus = _run_omnibus_anova(arrays)
                pairwise_method = "ttest" if equal_var else "welch"
                method_used = f"anova+{pairwise_method}"
            else:
                omnibus = _run_omnibus_kruskal(arrays)
                pairwise_method = "mannwhitney"
                method_used = "kruskal+mannwhitney"
    elif method_req == "anova":
        omnibus = _run_omnibus_anova(arrays)
        pairwise_method = "welch"
        method_used = "anova+welch"
    elif method_req == "kruskal":
        omnibus = _run_omnibus_kruskal(arrays)
        pairwise_method = "mannwhitney"
        method_used = "kruskal+mannwhitney"
    elif method_req in ("welch", "ttest", "paired_t", "mannwhitney", "wilcoxon"):
        pairwise_method = method_req
        method_used = method_req
    else:
        raise ValueError(f"不支持的检验方法：{method}")

    if omnibus and omnibus.get("warnings"):
        warn_list.extend(omnibus["warnings"])

    # 4. 事后 / 两两配对检验与多重比较校正
    pair_indices = _resolve_pairs(group_order, pairs, control=control)
    raw_results: list[tuple[int, int, dict[str, Any]]] = []
    for ia, ib in pair_indices:
        if pairwise_method in ("paired_t", "wilcoxon"):
            res = compare_two_groups(raw_seqs[ia], raw_seqs[ib], method=pairwise_method)
        else:
            res = compare_two_groups(arrays[ia], arrays[ib], method=pairwise_method)
        warn_list.extend(res.get("warnings", []))
        raw_results.append((ia, ib, res))

    raw_pvals = [r["p_value"] for _, _, r in raw_results]
    adj_pvals = adjust_pvalues(raw_pvals, method=corr_norm)

    comparisons: list[dict[str, Any]] = []
    for (ia, ib, res), p_adj in zip(raw_results, adj_pvals):
        comparisons.append({
            "group_a": group_order[ia],
            "group_b": group_order[ib],
            "index_a": int(ia),
            "index_b": int(ib),
            "method": res["method"],
            "statistic": float(res["statistic"]),
            "p_raw": float(res["p_value"]),
            "p_adj": float(p_adj),
            "effect_size": float(res["effect_size"]),
            "effect_name": str(res["effect_name"]),
            "stars": p_to_stars(p_adj, four_star=four_star),
            "label": format_p_label(p_adj, label_format=label_format, four_star=four_star),
            "significant": bool(p_adj < 0.05),
        })

    return {
        "ok": True,
        "method_requested": method_req,
        "method_used": method_used,
        "correction": corr_norm,
        "group_order": group_order,
        "groups": group_summaries,
        "assumptions": assumptions,
        "omnibus": omnibus,
        "comparisons": comparisons,
        "warnings": warn_list,
    }


def load_groups_from_csv(
    csv_path: Path | str,
    *,
    group_col: str,
    value_col: str,
) -> list[dict[str, Any]]:
    """从长表 CSV 按分组列和数值列加载分组数据，保持首次出现顺序。"""
    path = Path(csv_path)
    grouped: dict[str, list[float]] = {}
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError(f"CSV 文件为空或缺少表头：{path}")
        if group_col not in reader.fieldnames:
            raise ValueError(f"CSV 缺少分组列 {group_col!r}（实际列：{reader.fieldnames}）")
        if value_col not in reader.fieldnames:
            raise ValueError(f"CSV 缺少数值列 {value_col!r}（实际列：{reader.fieldnames}）")
        for row in reader:
            g_raw = row.get(group_col)
            v_raw = row.get(value_col)
            if g_raw is None or not str(g_raw).strip():
                continue
            g_name = str(g_raw).strip()
            try:
                fv = float(str(v_raw).strip())
            except (TypeError, ValueError):
                continue
            if not math.isfinite(fv):
                continue
            grouped.setdefault(g_name, []).append(fv)
    if not grouped:
        raise ValueError(f"CSV 中未读取到任何有效数值记录：{path}")
    return [{"label": g, "values": vals} for g, vals in grouped.items()]


def format_stats_markdown(result: dict[str, Any]) -> str:
    """将 compare_multiple_groups 返回结果格式化为科研 Markdown 统计报告。"""
    lines: list[str] = []
    lines.append("# 统计假设检验报告")
    lines.append("")
    lines.append(
        f"- **请求方法**：`{result.get('method_requested')}` ｜ **实际采用**：`{result.get('method_used')}` ｜ **多重校正**：`{result.get('correction')}`"
    )
    assump = result.get("assumptions") or {}
    lev_p = assump.get("levene_p")
    lev_str = f"{lev_p:.4f}" if isinstance(lev_p, (int, float)) else "N/A"
    lines.append(
        f"- **前提假设诊断**：全部正态 = `{assump.get('normal_all')}`，Levene p = `{lev_str}`，方差齐性 = `{assump.get('equal_var')}`"
    )
    omni = result.get("omnibus")
    if omni:
        lines.append(
            f"- **总体检验**：{omni.get('label')}（{omni.get('effect_name')} = {omni.get('effect_size', 0.0):.4f}）"
        )
    lines.append("")
    lines.append("## 分组描述性统计")
    lines.append("")
    lines.append("| 分组 | n | Mean ± SD | SEM | 95% CI | Median (IQR) |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: |")
    for g in result.get("groups", []):
        lines.append(
            f"| {g['name']} | {g['n']} | {g['mean']:.4f} ± {g['sd']:.4f} | {g['sem']:.4f} | ±{g['ci95']:.4f} | {g['median']:.4f} ({g['iqr']:.4f}) |"
        )
    lines.append("")
    lines.append("## 两两比较结果")
    lines.append("")
    lines.append("| 对比分组 | 检验方法 | 统计量 | p_raw | p_adj | 效应量 | 标注 |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | :---: |")
    for c in result.get("comparisons", []):
        lines.append(
            f"| {c['group_a']} vs {c['group_b']} | {c['method']} | {c['statistic']:.4f} | {c['p_raw']:.4g} | {c['p_adj']:.4g} | {c['effect_name']}={c['effect_size']:.3f} | {c['label']} |"
        )
    warns = result.get("warnings") or []
    if warns:
        lines.append("")
        lines.append("## 诊断提示")
        lines.append("")
        for w in warns:
            lines.append(f"- {w}")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 科研统计自动检验引擎 CLI")
    parser.add_argument("--csv", type=Path, help="长表 CSV 数据路径")
    parser.add_argument("--group-col", type=str, help="CSV 分组列名")
    parser.add_argument("--value-col", type=str, help="CSV 数值列名")
    parser.add_argument("--json", type=Path, dest="json_path", help="JSON 分组数据路径（dict 或 list[dict] 或含 groups 字段）")
    parser.add_argument("--method", default="auto", help="检验方法：auto/anova/kruskal/welch/ttest/paired_t/mannwhitney/wilcoxon")
    parser.add_argument("--pairs", default="all", help="比较配对：all / vs_control / JSON 列表")
    parser.add_argument("--control", default=None, help="对照组名称或 0-based 索引（用于 pairs=vs_control）")
    parser.add_argument("--correction", default="holm", help="多重比较校正：holm/bonferroni/fdr_bh/none")
    parser.add_argument("--label-format", default="stars", choices=["stars", "p", "stars+p"], help="显著性标签格式")
    parser.add_argument("--format", default="json", choices=["json", "markdown"], dest="out_format", help="输出格式")
    parser.add_argument("--out", type=Path, help="输出文件路径（不指定则输出到 stdout）")
    args = parser.parse_args(argv)

    if args.csv:
        if not args.group_col or not args.value_col:
            parser.error("使用 --csv 时必须同时提供 --group-col 与 --value-col")
        groups_data: Any = load_groups_from_csv(args.csv, group_col=args.group_col, value_col=args.value_col)
    elif args.json_path:
        raw_obj = json.loads(args.json_path.read_text(encoding="utf-8-sig"))
        if isinstance(raw_obj, dict) and ("groups" in raw_obj or "raw_groups" in raw_obj):
            groups_data = raw_obj.get("raw_groups") or raw_obj.get("groups")
        else:
            groups_data = raw_obj
    else:
        parser.error("必须提供 --csv 或 --json 输入")

    pairs_arg: Any = args.pairs
    if isinstance(pairs_arg, str) and pairs_arg.strip().startswith("["):
        pairs_arg = json.loads(pairs_arg)

    result = compare_multiple_groups(
        groups_data,
        method=args.method,
        pairs=pairs_arg,
        control=args.control,
        correction=args.correction,
        label_format=args.label_format,
    )
    rendered = (
        format_stats_markdown(result)
        if args.out_format == "markdown"
        else json.dumps(result, ensure_ascii=False, indent=2)
    )
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered, encoding="utf-8")
    else:
        print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
