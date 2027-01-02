"""科研统计自动检验引擎（正态性/方差齐性诊断、参数与非参数假设检验、多重比较校正与 Markdown/JSON 报告）。"""
from __future__ import annotations

import argparse
import csv
import itertools
import json
import math
import re
import sys
import warnings as py_warnings
from pathlib import Path
from typing import Any

class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None: import importlib; self._mod = importlib.import_module(self._name)
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
np = _LazyModule("numpy")
stats = _LazyModule("scipy.stats")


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


def _trapezoid(y: np.ndarray, x: np.ndarray) -> float:
    """梯形数值积分，兼容 NumPy 2.x 的 np.trapezoid 与旧版 np.trapz。"""
    trapz_fn = getattr(np, "trapezoid", None)
    if trapz_fn is not None:
        return float(trapz_fn(y, x))
    return float(np.trapz(y, x))


def _roc_pr_core(y_bin: np.ndarray, scores: np.ndarray) -> dict[str, Any]:
    """在已校验的二分类标签与有限预测分数上精确计算 ROC/PR 曲线与积分指标（正确处理并列分数 tie）。"""
    order = np.argsort(-scores, kind="mergesort")
    y_sorted = y_bin[order]
    s_sorted = scores[order]

    pos = int(np.sum(y_sorted == 1))
    neg = int(y_sorted.size - pos)

    distinct_idxs = np.where(np.diff(s_sorted) != 0.0)[0]
    thresh_idxs = np.r_[distinct_idxs, y_sorted.size - 1]

    tps = np.cumsum(y_sorted)[thresh_idxs].astype(float)
    fps = (thresh_idxs + 1).astype(float) - tps
    thresh_vals = s_sorted[thresh_idxs]

    fpr = np.r_[0.0, fps / float(neg)]
    tpr = np.r_[0.0, tps / float(pos)]
    roc_thresholds = np.r_[float(s_sorted[0]) + 1.0, thresh_vals]
    auc = _trapezoid(tpr, fpr)

    j_vals = tpr - fpr
    best_j_idx = int(np.argmax(j_vals))
    best_youden = {
        "fpr": float(fpr[best_j_idx]),
        "tpr": float(tpr[best_j_idx]),
        "threshold": float(roc_thresholds[best_j_idx]),
        "youden_j": float(j_vals[best_j_idx]),
    }

    prec_raw = tps / (tps + fps)
    rec_raw = tps / float(pos)
    recall = np.r_[0.0, rec_raw]
    precision = np.r_[1.0, prec_raw]
    ap = float(np.sum(np.diff(recall) * precision[1:]))

    denom = prec_raw + rec_raw
    f1_vals = np.where(denom > 0.0, 2.0 * prec_raw * rec_raw / denom, 0.0)
    best_f1_idx = int(np.argmax(f1_vals))
    best_f1 = {
        "recall": float(rec_raw[best_f1_idx]),
        "precision": float(prec_raw[best_f1_idx]),
        "threshold": float(thresh_vals[best_f1_idx]),
        "f1": float(f1_vals[best_f1_idx]),
    }

    return {
        "fpr": fpr,
        "tpr": tpr,
        "roc_thresholds": roc_thresholds,
        "auc": float(auc),
        "best_youden": best_youden,
        "recall": recall,
        "precision": precision,
        "pr_thresholds": thresh_vals,
        "ap": float(ap),
        "best_f1": best_f1,
    }


def compute_roc_pr(
    y_true: Any,
    y_score: Any,
    *,
    n_bootstrap: int = 400,
    ci: float = 0.95,
    seed: int = 42,
    n_grid: int = 101,
) -> dict[str, Any]:
    """纯 NumPy 计算二分类 ROC/PR 曲线、AUC/AP、最优阈值与确定性分层 Bootstrap 置信区间。"""
    if y_true is None or y_score is None:
        raise ValueError("y_true 与 y_score 均不能为空")
    seq_y = list(y_true)
    seq_s = list(y_score)
    if len(seq_y) != len(seq_s):
        raise ValueError(f"y_true 与 y_score 长度不一致（{len(seq_y)} vs {len(seq_s)}）")
    if not (0.0 < float(ci) < 1.0):
        raise ValueError(f"ci 须位于 (0, 1) 之间，实际为 {ci}")
    if int(n_grid) < 2:
        raise ValueError(f"n_grid 须 >= 2，实际为 {n_grid}")

    clean_y: list[int] = []
    clean_s: list[float] = []
    for vy, vs in zip(seq_y, seq_s):
        if vy is None or vs is None:
            continue
        try:
            fy = float(vy)
            fs = float(vs)
        except (TypeError, ValueError):
            continue
        if not (math.isfinite(fy) and math.isfinite(fs)):
            continue
        if fy not in (0.0, 1.0):
            raise ValueError(f"y_true 仅支持二分类 0/1 标签，发现非法值：{vy}")
        clean_y.append(int(fy))
        clean_s.append(fs)

    y_arr = np.asarray(clean_y, dtype=int)
    s_arr = np.asarray(clean_s, dtype=float)
    n = int(y_arr.size)
    pos = int(np.sum(y_arr == 1))
    neg = int(n - pos)
    if pos < 1 or neg < 1:
        raise ValueError(f"ROC/PR 计算要求正负样本各至少 1 例（当前 pos={pos}, neg={neg}）")

    core = _roc_pr_core(y_arr, s_arr)
    prevalence = float(pos / n)

    auc_ci: list[float] | None = None
    ap_ci: list[float] | None = None
    roc_band: dict[str, list[float]] | None = None
    pr_band: dict[str, list[float]] | None = None
    used_bootstrap = 0

    n_boot = int(n_bootstrap)
    if n_boot > 0 and pos >= 2 and neg >= 2:
        used_bootstrap = n_boot
        rng = np.random.default_rng(int(seed))
        pos_scores = s_arr[y_arr == 1]
        neg_scores = s_arr[y_arr == 0]
        grid = np.linspace(0.0, 1.0, int(n_grid))
        boot_y = np.r_[np.ones(pos, dtype=int), np.zeros(neg, dtype=int)]
        boot_aucs = np.empty(n_boot, dtype=float)
        boot_aps = np.empty(n_boot, dtype=float)
        boot_tprs = np.empty((n_boot, grid.size), dtype=float)
        boot_precs = np.empty((n_boot, grid.size), dtype=float)

        for b in range(n_boot):
            p_idx = rng.integers(0, pos, size=pos)
            n_idx = rng.integers(0, neg, size=neg)
            b_scores = np.r_[pos_scores[p_idx], neg_scores[n_idx]]
            b_core = _roc_pr_core(boot_y, b_scores)
            boot_aucs[b] = b_core["auc"]
            boot_aps[b] = b_core["ap"]
            boot_tprs[b] = np.interp(grid, b_core["fpr"], b_core["tpr"])
            boot_precs[b] = np.interp(grid, b_core["recall"], b_core["precision"])

        alpha = 1.0 - float(ci)
        q_lo = 100.0 * (alpha / 2.0)
        q_hi = 100.0 * (1.0 - alpha / 2.0)
        auc_ci = [float(np.percentile(boot_aucs, q_lo)), float(np.percentile(boot_aucs, q_hi))]
        ap_ci = [float(np.percentile(boot_aps, q_lo)), float(np.percentile(boot_aps, q_hi))]
        roc_band = {
            "x": grid.tolist(),
            "y_mean": np.mean(boot_tprs, axis=0).tolist(),
            "y_low": np.percentile(boot_tprs, q_lo, axis=0).tolist(),
            "y_high": np.percentile(boot_tprs, q_hi, axis=0).tolist(),
        }
        pr_band = {
            "x": grid.tolist(),
            "y_mean": np.mean(boot_precs, axis=0).tolist(),
            "y_low": np.percentile(boot_precs, q_lo, axis=0).tolist(),
            "y_high": np.percentile(boot_precs, q_hi, axis=0).tolist(),
        }

    return {
        "n": n,
        "n_pos": pos,
        "n_neg": neg,
        "prevalence": prevalence,
        "fpr": core["fpr"].tolist(),
        "tpr": core["tpr"].tolist(),
        "roc_thresholds": core["roc_thresholds"].tolist(),
        "auc": core["auc"],
        "auc_ci": auc_ci,
        "best_youden": core["best_youden"],
        "recall": core["recall"].tolist(),
        "precision": core["precision"].tolist(),
        "pr_thresholds": core["pr_thresholds"].tolist(),
        "ap": core["ap"],
        "ap_ci": ap_ci,
        "best_f1": core["best_f1"],
        "roc_band": roc_band,
        "pr_band": pr_band,
        "ci": float(ci),
        "n_bootstrap": used_bootstrap,
    }


def compute_confusion_metrics(
    matrix_or_y_true: Any,
    y_pred: Any = None,
    *,
    labels: list[str] | None = None,
) -> dict[str, Any]:
    """计算多分类混淆矩阵与 Accuracy、Macro/Weighted F1、Cohen's κ 及逐类指标（除零安全）。"""
    if y_pred is None:
        raw_mat = np.asarray(matrix_or_y_true, dtype=float)
        if raw_mat.ndim != 2 or raw_mat.shape[0] == 0 or raw_mat.shape[0] != raw_mat.shape[1]:
            raise ValueError("混淆矩阵须为非空二维方阵")
        if not np.all(np.isfinite(raw_mat)) or np.any(raw_mat < 0):
            raise ValueError("混淆矩阵元素须为有限非负整数")
        if not np.all(np.abs(raw_mat - np.round(raw_mat)) < 1e-9):
            raise ValueError("混淆矩阵元素须为非负整数")
        mat = np.round(raw_mat).astype(int)
        k = int(mat.shape[0])
        if labels is None:
            resolved_labels = [str(i) for i in range(k)]
        else:
            if len(labels) != k:
                raise ValueError(f"labels 长度（{len(labels)}）须与混淆矩阵阶数（{k}）一致")
            resolved_labels = [str(lb) for lb in labels]
    else:
        yt_list = list(matrix_or_y_true)
        yp_list = list(y_pred)
        if len(yt_list) != len(yp_list) or len(yt_list) == 0:
            raise ValueError("y_true 与 y_pred 须非空且长度一致")
        if labels is None:
            seen: list[Any] = []
            for v in yt_list + yp_list:
                if v not in seen:
                    seen.append(v)
            try:
                ordered = sorted(seen)
            except TypeError:
                ordered = seen
            resolved_labels = [str(v) for v in ordered]
            label_to_idx = {str(v): i for i, v in enumerate(ordered)}
        else:
            if len(labels) == 0:
                raise ValueError("labels 不能为空")
            resolved_labels = [str(lb) for lb in labels]
            label_to_idx = {lb: i for i, lb in enumerate(resolved_labels)}
        k = len(resolved_labels)
        mat = np.zeros((k, k), dtype=int)
        for vt, vp in zip(yt_list, yp_list):
            st, sp = str(vt), str(vp)
            if st not in label_to_idx or sp not in label_to_idx:
                raise ValueError(f"样本标签 ({vt!r}, {vp!r}) 不在指定 labels 集合中")
            mat[label_to_idx[st], label_to_idx[sp]] += 1

    total = int(np.sum(mat))
    support = np.sum(mat, axis=1)
    predicted = np.sum(mat, axis=0)
    tp = np.diag(mat)

    norm_mat = np.zeros_like(mat, dtype=float)
    for i in range(k):
        if support[i] > 0:
            norm_mat[i, :] = mat[i, :] / float(support[i])

    accuracy = float(np.sum(tp) / total) if total > 0 else 0.0
    per_class: list[dict[str, Any]] = []
    for i in range(k):
        sup_i = int(support[i])
        pred_i = int(predicted[i])
        tp_i = int(tp[i])
        prec_i = float(tp_i / pred_i) if pred_i > 0 else 0.0
        rec_i = float(tp_i / sup_i) if sup_i > 0 else 0.0
        f1_i = float(2.0 * prec_i * rec_i / (prec_i + rec_i)) if (prec_i + rec_i) > 0.0 else 0.0
        per_class.append({
            "label": resolved_labels[i],
            "support": sup_i,
            "predicted": pred_i,
            "precision": prec_i,
            "recall": rec_i,
            "f1": f1_i,
        })

    macro_precision = float(np.mean([c["precision"] for c in per_class])) if per_class else 0.0
    macro_recall = float(np.mean([c["recall"] for c in per_class])) if per_class else 0.0
    macro_f1 = float(np.mean([c["f1"] for c in per_class])) if per_class else 0.0
    weighted_f1 = (
        float(sum(c["f1"] * c["support"] for c in per_class) / total)
        if total > 0
        else 0.0
    )

    if total > 0:
        pe = float(np.sum(support.astype(float) * predicted.astype(float)) / float(total * total))
        if abs(1.0 - pe) < 1e-12:
            cohen_kappa = 1.0 if abs(1.0 - accuracy) < 1e-12 else 0.0
        else:
            cohen_kappa = float((accuracy - pe) / (1.0 - pe))
    else:
        cohen_kappa = 0.0

    return {
        "matrix": [[int(v) for v in row] for row in mat.tolist()],
        "normalized": [[float(v) for v in row] for row in norm_mat.tolist()],
        "labels": resolved_labels,
        "total": total,
        "accuracy": accuracy,
        "macro_precision": macro_precision,
        "macro_recall": macro_recall,
        "macro_f1": macro_f1,
        "weighted_f1": weighted_f1,
        "cohen_kappa": cohen_kappa,
        "per_class": per_class,
    }


def compare_paired_groups(
    before: Any,
    after: Any,
    *,
    method: str = "auto",
    ci: float = 0.95,
    names: tuple[str, str] = ("Before", "After"),
) -> dict[str, Any]:
    """配对样本前后对比检验（Shapiro-Wilk 差值正态性诊断 + 自动/显式配对 t 或 Wilcoxon + 效应量与均值差 CI）。"""
    if not (0.0 < float(ci) < 1.0):
        raise ValueError(f"ci 须位于 (0, 1) 之间，实际为 {ci}")
    arr_before, arr_after = _clean_paired(before, after)
    n = int(arr_before.size)
    if n < 2:
        raise ValueError(f"配对检验至少需要 2 对有效样本（当前 n={n}）")

    diffs = arr_after - arr_before
    mean_diff = float(np.mean(diffs))
    median_diff = float(np.median(diffs))
    sd_diff = float(np.std(diffs, ddof=1))
    sem_diff = sd_diff / math.sqrt(n)
    t_crit = float(stats.t.ppf(0.5 + float(ci) / 2.0, df=n - 1))
    ci_low = float(mean_diff - t_crit * sem_diff)
    ci_high = float(mean_diff + t_crit * sem_diff)

    normality_p: float | None = None
    if n >= 3 and sd_diff > 0.0:
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            sw = stats.shapiro(diffs)
        if math.isfinite(float(sw.pvalue)):
            normality_p = float(sw.pvalue)

    meth = str(method or "auto").lower().strip()
    if meth == "auto":
        chosen = "paired_ttest" if (n >= 3 and normality_p is not None and normality_p >= 0.05) else "wilcoxon"
    elif meth in ("paired_ttest", "paired_t"):
        chosen = "paired_ttest"
    elif meth == "wilcoxon":
        chosen = "wilcoxon"
    else:
        raise ValueError(f"不支持的配对检验方法：{method}（可选 auto / paired_ttest / wilcoxon）")

    if chosen == "paired_ttest":
        with py_warnings.catch_warnings():
            py_warnings.simplefilter("ignore")
            res = stats.ttest_rel(arr_after, arr_before)
        stat_v = float(res.statistic)
        pval = float(res.pvalue)
        if not math.isfinite(stat_v) or not math.isfinite(pval):
            if abs(mean_diff) == 0.0:
                stat_v, pval = 0.0, 1.0
            else:
                stat_v = float("inf") if mean_diff > 0.0 else float("-inf")
                pval = 0.0
        pval = min(1.0, max(0.0, pval))
        effect_size = float(mean_diff / sd_diff) if sd_diff > 0.0 else 0.0
        effect_name = "cohens_dz"
    else:
        nz = diffs[diffs != 0.0]
        if nz.size == 0:
            stat_v, pval, effect_size = 0.0, 1.0, 0.0
        else:
            with py_warnings.catch_warnings():
                py_warnings.simplefilter("ignore")
                res = stats.wilcoxon(arr_after, arr_before, alternative="two-sided")
            stat_v = float(res.statistic)
            pval = float(res.pvalue)
            if not math.isfinite(pval):
                pval = 1.0
            pval = min(1.0, max(0.0, pval))
            ranks = stats.rankdata(np.abs(nz))
            w_pos = float(np.sum(ranks[nz > 0.0]))
            w_neg = float(np.sum(ranks[nz < 0.0]))
            denom = w_pos + w_neg
            effect_size = float((w_pos - w_neg) / denom) if denom > 0.0 else 0.0
        effect_name = "rank_biserial_r"

    name_a = str(names[0]) if len(names) >= 1 else "Before"
    name_b = str(names[1]) if len(names) >= 2 else "After"
    stars = p_to_stars(pval)
    label = format_p_label(pval, label_format="stars+p")

    return {
        "method_used": chosen,
        "n_pairs": n,
        "names": [name_a, name_b],
        "before_summary": summarize_group(arr_before, name=name_a),
        "after_summary": summarize_group(arr_after, name=name_b),
        "mean_diff": mean_diff,
        "median_diff": median_diff,
        "sd_diff": sd_diff,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "statistic": stat_v,
        "p_value": pval,
        "stars": stars,
        "label": label,
        "effect_size": effect_size,
        "effect_name": effect_name,
        "normality_p": normality_p,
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


def _nice_survival_ticks(max_time: float, *, target_count: int = 6) -> list[float]:
    """为生存分析时间轴生成从 0 起步的 5–6 个均匀可读刻度。"""
    t_max = max(float(max_time), 1e-6)
    raw_step = t_max / max(target_count - 1, 1)
    mag = 10.0 ** math.floor(math.log10(raw_step))
    norm = raw_step / mag
    if norm <= 1.0:
        step = 1.0 * mag
    elif norm <= 2.0:
        step = 2.0 * mag
    elif norm <= 2.5:
        step = 2.5 * mag
    elif norm <= 5.0:
        step = 5.0 * mag
    else:
        step = 10.0 * mag

    ticks: list[float] = [0.0]
    cur = step
    while cur < t_max - 1e-9 and len(ticks) < 7:
        ticks.append(round(cur, 6))
        cur += step
    if len(ticks) < 6:
        ticks.append(round(cur, 6))
    return ticks


def _clean_survival_arrays(times: Any, events: Any) -> tuple[np.ndarray, np.ndarray]:
    """校验并清洗生存分析的随访时间与结局事件数组。"""
    if times is None or events is None:
        raise ValueError("times 与 events 不能为空")
    t_seq = list(times)
    e_seq = list(events)
    if len(t_seq) != len(e_seq) or len(t_seq) == 0:
        raise ValueError(f"times 与 events 须长度一致且非空（当前 {len(t_seq)} 与 {len(e_seq)}）")
    t_out: list[float] = []
    e_out: list[int] = []
    for idx, (tv, ev) in enumerate(zip(t_seq, e_seq)):
        if tv is None or ev is None:
            raise ValueError(f"第 {idx} 条生存记录包含 None 值")
        try:
            tf = float(tv)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"第 {idx} 条随访时间不是有效数值：{tv}") from exc
        if not math.isfinite(tf) or tf < 0.0:
            raise ValueError(f"第 {idx} 条随访时间须为非负有限数值：{tv}")
        if isinstance(ev, (bool, np.bool_)):
            ei = 1 if bool(ev) else 0
        else:
            try:
                ef = float(ev)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"第 {idx} 条结局指示不是有效 0/1 数值：{ev}") from exc
            if not math.isfinite(ef) or ef not in (0.0, 1.0):
                raise ValueError(f"第 {idx} 条结局指示须为 0/1 或布尔值：{ev}")
            ei = int(ef)
        t_out.append(tf)
        e_out.append(ei)
    return np.asarray(t_out, dtype=float), np.asarray(e_out, dtype=int)


def compute_kaplan_meier(
    times: Any,
    events: Any,
    *,
    ci: float = 0.95,
    at_risk_times: list[float] | None = None,
) -> dict[str, Any]:
    """纯 NumPy/SciPy 计算 Kaplan-Meier 乘积极限生存曲线、Greenwood 方差、log-log 95% 置信带与在险人数。"""
    if not (0.0 < float(ci) < 1.0):
        raise ValueError(f"ci 须位于 (0, 1) 区间内，当前为 {ci}")
    t_arr, e_arr = _clean_survival_arrays(times, events)
    n_total = int(t_arr.size)
    n_events = int(np.sum(e_arr == 1))
    n_censored = n_total - n_events
    max_time = float(np.max(t_arr))

    z = float(stats.norm.ppf(0.5 + float(ci) / 2.0))
    unique_event_times = np.unique(t_arr[e_arr == 1])

    timeline: list[float] = [0.0]
    survival: list[float] = [1.0]
    se_list: list[float] = [0.0]
    ci_low: list[float] = [1.0]
    ci_high: list[float] = [1.0]

    s_cur = 1.0
    gw_sum = 0.0

    for tj in unique_event_times:
        tj_f = float(tj)
        n_at_risk = int(np.sum(t_arr >= tj_f - 1e-12))
        d_j = int(np.sum((np.abs(t_arr - tj_f) <= 1e-12) & (e_arr == 1)))
        if n_at_risk <= 0 or d_j <= 0:
            continue
        s_cur = max(0.0, min(1.0, s_cur * (1.0 - d_j / n_at_risk)))
        if n_at_risk > d_j:
            gw_sum += d_j / (n_at_risk * (n_at_risk - d_j))
        se_val = float(s_cur * math.sqrt(gw_sum)) if (s_cur > 0.0 and gw_sum > 0.0) else 0.0

        if 0.0 < s_cur < 1.0 and gw_sum > 0.0:
            log_s = math.log(s_cur)
            se_ll = math.sqrt(gw_sum) / abs(log_s)
            lo_val = s_cur ** math.exp(z * se_ll)
            hi_val = s_cur ** math.exp(-z * se_ll)
        elif s_cur >= 1.0:
            lo_val, hi_val = 1.0, 1.0
        else:
            lo_val, hi_val = 0.0, 0.0

        lo_val = float(min(s_cur, max(0.0, lo_val)))
        hi_val = float(max(s_cur, min(1.0, hi_val)))

        timeline.append(tj_f)
        survival.append(float(s_cur))
        se_list.append(se_val)
        ci_low.append(lo_val)
        ci_high.append(hi_val)

    if max_time > timeline[-1] + 1e-12:
        timeline.append(max_time)
        survival.append(survival[-1])
        se_list.append(se_list[-1])
        ci_low.append(ci_low[-1])
        ci_high.append(ci_high[-1])

    def _first_crossing_half(vals: list[float]) -> float | None:
        for tv, sv in zip(timeline, vals):
            if sv <= 0.5 + 1e-12:
                return float(tv)
        return None

    median_survival = _first_crossing_half(survival)
    med_ci_lo = _first_crossing_half(ci_low)
    med_ci_hi = _first_crossing_half(ci_high)

    tl_arr = np.asarray(timeline, dtype=float)
    sv_arr = np.asarray(survival, dtype=float)
    cens_times = np.sort(t_arr[e_arr == 0])
    cens_surv: list[float] = []
    for tc in cens_times:
        idx_pos = int(np.searchsorted(tl_arr, tc, side="right")) - 1
        idx_pos = max(0, min(idx_pos, sv_arr.size - 1))
        cens_surv.append(float(sv_arr[idx_pos]))

    if at_risk_times is None:
        rt_list = _nice_survival_ticks(max_time, target_count=6)
    else:
        rt_list = [float(rt) for rt in at_risk_times]
    at_risk = [int(np.sum(t_arr >= rt - 1e-12)) for rt in rt_list]

    return {
        "timeline": timeline,
        "survival": survival,
        "se": se_list,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "ci_level": float(ci),
        "median_survival": median_survival,
        "median_ci": [med_ci_lo, med_ci_hi],
        "censored_times": [float(v) for v in cens_times.tolist()],
        "censored_survival": cens_surv,
        "n_total": n_total,
        "n_events": n_events,
        "n_censored": n_censored,
        "at_risk_times": rt_list,
        "at_risk": at_risk,
    }


def compute_logrank_test(groups: list[dict[str, Any]] | dict[str, Any]) -> dict[str, Any]:
    """多组 Mantel-Haenszel Log-Rank 生存曲线差异检验（支持 2 组或 K >= 2 组）。"""
    parsed: list[tuple[str, np.ndarray, np.ndarray]] = []
    if isinstance(groups, dict):
        for g_name, g_val in groups.items():
            if not isinstance(g_val, dict):
                raise ValueError(f"分组 {g_name} 须为包含 times 与 events 的字典")
            t_arr, e_arr = _clean_survival_arrays(g_val.get("times"), g_val.get("events"))
            parsed.append((str(g_name), t_arr, e_arr))
    elif isinstance(groups, list):
        for i, item in enumerate(groups):
            if not isinstance(item, dict):
                raise ValueError(f"groups[{i}] 须为包含 times 与 events 的字典")
            g_name = str(item.get("label") or item.get("name") or f"Group {i + 1}")
            t_arr, e_arr = _clean_survival_arrays(item.get("times"), item.get("events"))
            parsed.append((g_name, t_arr, e_arr))
    else:
        raise ValueError("groups 须为 list[dict] 或 dict[str, dict]")

    k_groups = len(parsed)
    if k_groups < 2:
        raise ValueError("Log-Rank 检验至少需要 2 个分组")

    all_event_times = np.unique(
        np.concatenate([t_arr[e_arr == 1] for _, t_arr, e_arr in parsed if np.any(e_arr == 1)])
    ) if any(np.any(e_arr == 1) for _, _, e_arr in parsed) else np.asarray([], dtype=float)

    obs = np.zeros(k_groups, dtype=float)
    exp = np.zeros(k_groups, dtype=float)
    cov = np.zeros((k_groups, k_groups), dtype=float)

    for tm in all_event_times:
        tm_f = float(tm)
        n_k = np.array([float(np.sum(t_arr >= tm_f - 1e-12)) for _, t_arr, _ in parsed], dtype=float)
        d_k = np.array(
            [float(np.sum((np.abs(t_arr - tm_f) <= 1e-12) & (e_arr == 1))) for _, t_arr, e_arr in parsed],
            dtype=float,
        )
        n_m = float(np.sum(n_k))
        d_m = float(np.sum(d_k))
        if n_m <= 0.0 or d_m <= 0.0:
            continue
        obs += d_k
        exp += n_k * (d_m / n_m)
        if n_m > 1.0:
            factor = (d_m * (n_m - d_m)) / (n_m * n_m * (n_m - 1.0))
            cov -= np.outer(n_k, n_k) * factor
            np.fill_diagonal(cov, np.diag(cov) + n_k * n_m * factor)

    diff = obs - exp
    if np.allclose(cov, 0.0, atol=1e-15):
        chi2_stat = 0.0
    else:
        cov_pinv = np.linalg.pinv(cov)
        chi2_stat = float(max(0.0, float(diff @ cov_pinv @ diff)))

    df = k_groups - 1
    p_value = float(min(1.0, max(0.0, float(stats.chi2.sf(chi2_stat, df)))))
    stars = p_to_stars(p_value)
    label = f"Log-rank χ² = {chi2_stat:.2f}, {_format_p_core(p_value)}"

    group_summaries: list[dict[str, Any]] = []
    for idx, (g_name, t_arr, e_arr) in enumerate(parsed):
        km_res = compute_kaplan_meier(t_arr, e_arr)
        group_summaries.append({
            "name": g_name,
            "n_total": int(t_arr.size),
            "n_events": int(np.sum(e_arr == 1)),
            "observed": float(obs[idx]),
            "expected": float(exp[idx]),
            "median_survival": km_res["median_survival"],
        })

    out: dict[str, Any] = {
        "method": "log-rank",
        "chi2": chi2_stat,
        "df": df,
        "p_value": p_value,
        "stars": stars,
        "label": label,
        "group_summaries": group_summaries,
    }
    if k_groups == 2:
        if exp[0] > 0.0 and exp[1] > 0.0 and obs[0] > 0.0:
            out["hr"] = float((obs[1] / exp[1]) / (obs[0] / exp[0]))
        else:
            out["hr"] = None
    return out


def compute_bland_altman(
    method_a: Any,
    method_b: Any,
    *,
    ci: float = 0.95,
    percent_diff: bool = False,
) -> dict[str, Any]:
    """计算 Bland-Altman 一致性分析（Bias、±1.96 SD 一致性界限 LoA、95% CI、达标率与比例偏倚回归）。"""
    if not (0.0 < float(ci) < 1.0):
        raise ValueError(f"ci 须位于 (0, 1) 区间内，当前为 {ci}")
    arr_a, arr_b = _clean_paired(method_a, method_b)
    n = int(arr_a.size)
    if n < 3:
        raise ValueError(f"Bland-Altman 分析至少需要 3 对有效配对样本（当前 n={n}）")

    means = (arr_a + arr_b) / 2.0
    if percent_diff:
        if np.any(np.abs(means) < 1e-12):
            raise ValueError("percent_diff=True 模式要求所有配对均值非零")
        diffs = (arr_a - arr_b) / means * 100.0
    else:
        diffs = arr_a - arr_b

    bias = float(np.mean(diffs))
    sd_diff = float(np.std(diffs, ddof=1))
    z = float(stats.norm.ppf(0.5 + float(ci) / 2.0))
    loa_upper = float(bias + z * sd_diff)
    loa_lower = float(bias - z * sd_diff)

    t_crit = float(stats.t.ppf(0.5 + float(ci) / 2.0, df=n - 1))
    se_bias = sd_diff / math.sqrt(n)
    se_loa = sd_diff * math.sqrt(3.0 / n)
    bias_ci = [float(bias - t_crit * se_bias), float(bias + t_crit * se_bias)]
    loa_upper_ci = [float(loa_upper - t_crit * se_loa), float(loa_upper + t_crit * se_loa)]
    loa_lower_ci = [float(loa_lower - t_crit * se_loa), float(loa_lower + t_crit * se_loa)]

    within_mask = (diffs >= loa_lower) & (diffs <= loa_upper)
    within_loa_count = int(np.sum(within_mask))
    within_loa_pct = float(within_loa_count / n * 100.0)
    outlier_indices = [int(i) for i in np.where(~within_mask)[0].tolist()]

    if float(np.std(means)) > 1e-12 and float(np.std(diffs)) > 1e-12:
        reg = stats.linregress(means, diffs)
        prop_bias_slope = float(reg.slope)
        prop_bias_intercept = float(reg.intercept)
        prop_bias_r = float(reg.rvalue)
        prop_bias_p = float(min(1.0, max(0.0, float(reg.pvalue))))
    else:
        prop_bias_slope = 0.0
        prop_bias_intercept = bias
        prop_bias_r = 0.0
        prop_bias_p = 1.0

    return {
        "n": n,
        "percent_diff": bool(percent_diff),
        "ci_level": float(ci),
        "z_score": z,
        "means": [float(v) for v in means.tolist()],
        "diffs": [float(v) for v in diffs.tolist()],
        "bias": bias,
        "sd_diff": sd_diff,
        "loa_upper": loa_upper,
        "loa_lower": loa_lower,
        "bias_ci": bias_ci,
        "loa_upper_ci": loa_upper_ci,
        "loa_lower_ci": loa_lower_ci,
        "within_loa_count": within_loa_count,
        "within_loa_pct": within_loa_pct,
        "outlier_indices": outlier_indices,
        "prop_bias_slope": prop_bias_slope,
        "prop_bias_intercept": prop_bias_intercept,
        "prop_bias_r": prop_bias_r,
        "prop_bias_p": prop_bias_p,
    }


def compute_pca_ellipse(
    points_or_matrix: Any,
    groups: Any,
    *,
    ci: float = 0.95,
    standardize: bool = True,
    feature_names: list[str] | None = None,
    run_pca: bool | None = None,
) -> dict[str, Any]:
    """纯 NumPy SVD 主成分降维与各分组卡方 95% 置信椭圆计算（兼容高维矩阵与预降维 2D 坐标）。"""
    if not (0.0 < float(ci) < 1.0):
        raise ValueError(f"ci 须位于 (0, 1) 区间内，当前为 {ci}")
    mat = np.asarray(points_or_matrix, dtype=float)
    if mat.ndim != 2 or mat.shape[0] < 3 or mat.shape[1] < 2:
        raise ValueError(f"points_or_matrix 须为二维矩阵且至少含 3 个样本与 2 个特征，当前形状 {mat.shape}")
    grp_seq = list(groups) if groups is not None else []
    if len(grp_seq) != mat.shape[0]:
        raise ValueError(f"groups 长度 ({len(grp_seq)}) 须与样本行数 ({mat.shape[0]}) 一致")

    finite_mask = np.all(np.isfinite(mat), axis=1)
    mat = mat[finite_mask]
    grp_clean = [str(g) for g, ok in zip(grp_seq, finite_mask.tolist()) if ok]
    if mat.shape[0] < 3:
        raise ValueError("过滤非有限值后有效样本不足 3 个")

    n_samples, n_features = mat.shape
    do_pca = (n_features > 2) if run_pca is None else bool(run_pca)

    if do_pca:
        x_work = mat - np.mean(mat, axis=0, keepdims=True)
        if standardize:
            col_std = np.std(x_work, axis=0, ddof=0)
            col_std = np.where(col_std > 1e-12, col_std, 1.0)
            x_work = x_work / col_std
        u_mat, s_vals, vt_mat = np.linalg.svd(x_work, full_matrices=False)
        # 确定性符号约定：使每条主成分载荷绝对值最大分量为正
        for comp_idx in range(min(2, vt_mat.shape[0])):
            max_j = int(np.argmax(np.abs(vt_mat[comp_idx])))
            if vt_mat[comp_idx, max_j] < 0.0:
                vt_mat[comp_idx] *= -1.0
                u_mat[:, comp_idx] *= -1.0
        coords = u_mat[:, :2] * s_vals[:2]
        total_var = float(np.sum(s_vals ** 2))
        if total_var > 0.0:
            evr = [float((s_vals[0] ** 2) / total_var), float((s_vals[1] ** 2) / total_var)]
        else:
            evr = [0.0, 0.0]
        cum_var = float(evr[0] + evr[1])
        f_names = (
            [str(fn) for fn in feature_names]
            if feature_names and len(feature_names) == n_features
            else [f"F{j + 1}" for j in range(n_features)]
        )
        loadings: list[dict[str, Any]] | None = []
        for j in range(n_features):
            l1 = float(vt_mat[0, j])
            l2 = float(vt_mat[1, j])
            loadings.append({
                "feature": f_names[j],
                "pc1": l1,
                "pc2": l2,
                "norm": float(math.hypot(l1, l2)),
            })
    else:
        coords = mat[:, :2].copy()
        evr = None
        cum_var = None
        loadings = None

    group_order: list[str] = []
    for g in grp_clean:
        if g not in group_order:
            group_order.append(g)

    scale = math.sqrt(float(stats.chi2.ppf(float(ci), df=2)))
    ellipses: list[dict[str, Any]] = []
    for g in group_order:
        idx_g = [i for i, val in enumerate(grp_clean) if val == g]
        pts = coords[idx_g]
        ng = int(pts.shape[0])
        if ng < 3:
            continue
        cx = float(np.mean(pts[:, 0]))
        cy = float(np.mean(pts[:, 1]))
        cov = np.cov(pts, rowvar=False)
        eigvals, eigvecs = np.linalg.eigh(cov)
        order = np.argsort(eigvals)[::-1]
        lam1 = max(float(eigvals[order[0]]), 1e-12)
        lam2 = max(float(eigvals[order[1]]), 1e-12)
        major_r = float(scale * math.sqrt(lam1))
        minor_r = float(scale * math.sqrt(lam2))
        v1 = eigvecs[:, order[0]]
        angle_deg = float(math.degrees(math.atan2(float(v1[1]), float(v1[0]))))
        ellipses.append({
            "group": g,
            "n": ng,
            "center": [cx, cy],
            "width": float(2.0 * major_r),
            "height": float(2.0 * minor_r),
            "angle_deg": angle_deg,
            "major_radius": major_r,
            "minor_radius": minor_r,
        })

    return {
        "n": int(n_samples),
        "n_features": int(n_features),
        "run_pca": bool(do_pca),
        "ci_level": float(ci),
        "coords": [[float(r[0]), float(r[1])] for r in coords.tolist()],
        "groups": grp_clean,
        "group_order": group_order,
        "explained_variance_ratio": evr,
        "cumulative_var_2d": cum_var,
        "loadings": loadings,
        "ellipses": ellipses,
    }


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


_TABLE1_MISSING_TOKENS = frozenset({"", "na", "n/a", "nan", "null", "none", ".", "-"})


def _t1_is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, bool):
        return False
    if isinstance(val, (int, float)):
        return not math.isfinite(float(val))
    s = str(val).strip().lower()
    return s in _TABLE1_MISSING_TOKENS


def _t1_try_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fv = float(val)
        return fv if math.isfinite(fv) else None
    s = str(val).strip()
    if not s or s.lower() in _TABLE1_MISSING_TOKENS or s.lower() in ("true", "false"):
        return None
    try:
        fv = float(s)
    except ValueError:
        return None
    return fv if math.isfinite(fv) else None


def _t1_format_p(p: float | None, p_decimals: int = 3) -> str:
    if p is None or not math.isfinite(float(p)):
        return "N/A"
    pv = float(p)
    if pv < 0.001:
        return "<0.001"
    return f"{pv:.{p_decimals}f}"


def _t1_escape_latex(text: str) -> str:
    s = str(text)
    s = s.replace("\\", r"\textbackslash{}")
    s = s.replace("&", r"\&")
    s = s.replace("%", r"\%")
    s = s.replace("$", r"\$")
    s = s.replace("#", r"\#")
    s = s.replace("_", r"\_")
    s = s.replace("{", r"\{")
    s = s.replace("}", r"\}")
    s = s.replace("~", r"\textasciitilde{}")
    s = s.replace("^", r"\textasciicircum{}")
    s = s.replace("±", r"$\pm$")
    s = s.replace("<", r"$<$")
    s = s.replace(">", r"$>$")
    return s


def compute_smd_continuous(a: Any, b: Any) -> float | None:
    """计算两组连续变量标准化均数差 (|mean_a - mean_b|) / sqrt((var_a + var_b) / 2)。

    兼容 0 方差边界（分母为 0 时返回 0.0）；任一组无有效数值时返回 None。
    """
    vals_a = [v for v in (_t1_try_float(x) for x in a) if v is not None]
    vals_b = [v for v in (_t1_try_float(x) for x in b) if v is not None]
    if not vals_a or not vals_b:
        return None
    arr_a = np.asarray(vals_a, dtype=float)
    arr_b = np.asarray(vals_b, dtype=float)
    m1, m2 = float(np.mean(arr_a)), float(np.mean(arr_b))
    v1 = float(np.var(arr_a, ddof=1)) if arr_a.size >= 2 else 0.0
    v2 = float(np.var(arr_b, ddof=1)) if arr_b.size >= 2 else 0.0
    denom = math.sqrt((v1 + v2) / 2.0)
    if denom <= 1e-12:
        return 0.0
    return abs(m1 - m2) / denom


def compute_smd_categorical(counts_a: Any, counts_b: Any) -> float | None:
    """计算两组分类变量（二分类或多分类）标准化均数差 SMD。

    - 二分类：|p1 - p2| / sqrt((p1*(1-p1) + p2*(1-p2)) / 2)；
    - 多分类：各水平最大绝对二元 SMD，数值稳健且零方差/零分母返回 0.0。
    """
    if isinstance(counts_a, dict) and isinstance(counts_b, dict):
        keys = sorted(set(counts_a.keys()) | set(counts_b.keys()))
        vec_a = [float(counts_a.get(k, 0.0)) for k in keys]
        vec_b = [float(counts_b.get(k, 0.0)) for k in keys]
    else:
        vec_a = [float(x) for x in counts_a]
        vec_b = [float(x) for x in counts_b]
    if len(vec_a) != len(vec_b) or len(vec_a) < 2:
        return None
    tot_a = sum(vec_a)
    tot_b = sum(vec_b)
    if tot_a <= 0.0 or tot_b <= 0.0:
        return None
    level_indices = [0] if len(vec_a) == 2 else list(range(len(vec_a)))
    max_smd = 0.0
    for k in level_indices:
        p1 = vec_a[k] / tot_a
        p2 = vec_b[k] / tot_b
        denom = math.sqrt(max(0.0, (p1 * (1.0 - p1) + p2 * (1.0 - p2)) / 2.0))
        d = (abs(p1 - p2) / denom) if denom > 1e-12 else 0.0
        if d > max_smd:
            max_smd = d
    return max_smd


def _t1_continuous_smd(group_arrays: list[np.ndarray]) -> float | None:
    valid = [arr for arr in group_arrays if arr.size >= 1]
    if len(valid) < 2:
        return None
    max_smd: float | None = None
    for a, b in itertools.combinations(valid, 2):
        m1, m2 = float(np.mean(a)), float(np.mean(b))
        s1 = float(np.std(a, ddof=1)) if a.size >= 2 else 0.0
        s2 = float(np.std(b, ddof=1)) if b.size >= 2 else 0.0
        denom = math.sqrt((s1 * s1 + s2 * s2) / 2.0)
        if denom > 1e-12:
            d = abs(m1 - m2) / denom
        elif abs(m1 - m2) <= 1e-12:
            d = 0.0
        else:
            continue
        if max_smd is None or d > max_smd:
            max_smd = d
    return max_smd


def _t1_categorical_smd(counts_matrix: np.ndarray) -> float | None:
    """计算分类变量（二分类或多分类）两两配对最大 SMD。"""
    # counts_matrix shape: (n_levels, n_groups)
    n_levels, n_groups = counts_matrix.shape
    if n_levels < 2 or n_groups < 2:
        return None
    col_totals = counts_matrix.sum(axis=0).astype(float)
    valid_cols = [idx for idx in range(n_groups) if col_totals[idx] > 0]
    if len(valid_cols) < 2:
        return None
    max_smd: float | None = None
    level_indices = [0] if n_levels == 2 else list(range(n_levels))
    for i, j in itertools.combinations(valid_cols, 2):
        pair_max = 0.0
        for k in level_indices:
            p1 = float(counts_matrix[k, i]) / col_totals[i]
            p2 = float(counts_matrix[k, j]) / col_totals[j]
            denom = math.sqrt((p1 * (1.0 - p1) + p2 * (1.0 - p2)) / 2.0)
            if denom > 1e-12:
                d = abs(p1 - p2) / denom
            elif abs(p1 - p2) <= 1e-12:
                d = 0.0
            else:
                d = 0.0
            if d > pair_max:
                pair_max = d
        if max_smd is None or pair_max > max_smd:
            max_smd = pair_max
    return max_smd


def _write_table1_docx(
    docx_path: Path,
    *,
    title: str,
    headers: list[str],
    display_rows: list[dict[str, Any]],
    footnote: str,
) -> None:
    from docx import Document
    from docx.enum.table import WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Cm, Pt, RGBColor

    def _set_cell_borders(cell, *, top=None, bottom=None) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcBorders"))):
            tc_pr.remove(existing)
        tc_borders = OxmlElement("w:tcBorders")
        for edge, cfg in (("top", top), ("bottom", bottom), ("left", None), ("right", None)):
            el = OxmlElement(f"w:{edge}")
            if cfg is None:
                el.set(qn("w:val"), "nil")
            else:
                el.set(qn("w:val"), "single")
                el.set(qn("w:sz"), str(cfg["sz"]))
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), cfg["color"])
            tc_borders.append(el)
        tc_pr.append(tc_borders)

    def _set_cell_width_dxa(cell, width_cm: float) -> None:
        cell.width = Cm(width_cm)
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcW"))):
            tc_pr.remove(existing)
        tc_w = OxmlElement("w:tcW")
        tc_w.set(qn("w:w"), str(int(round(width_cm * 566.929))))
        tc_w.set(qn("w:type"), "dxa")
        tc_pr.append(tc_w)

    def _set_run_font(run, *, size_pt: float, bold: bool = False, italic: bool = False, color_hex: str = "1F2937") -> None:
        run.font.name = "Calibri"
        run.font.size = Pt(size_pt)
        run.bold = bold
        run.italic = italic
        run.font.color.rgb = RGBColor.from_string(color_hex)
        r_pr = run._r.get_or_add_rPr()
        r_fonts = r_pr.find(qn("w:rFonts"))
        if r_fonts is None:
            r_fonts = OxmlElement("w:rFonts")
            r_pr.insert(0, r_fonts)
        r_fonts.set(qn("w:ascii"), "Calibri")
        r_fonts.set(qn("w:hAnsi"), "Calibri")
        r_fonts.set(qn("w:eastAsia"), "Microsoft YaHei")

    doc = Document()
    # A4 宽版心：左右 1.25cm、上下 1.8cm，可用宽度 18.5cm
    for sec in doc.sections:
        sec.page_width = Cm(21.0)
        sec.page_height = Cm(29.7)
        sec.left_margin = Cm(1.25)
        sec.right_margin = Cm(1.25)
        sec.top_margin = Cm(1.8)
        sec.bottom_margin = Cm(1.8)
    avail_cm = 18.5

    title_p = doc.add_paragraph()
    title_p.paragraph_format.space_before = Pt(0)
    title_p.paragraph_format.space_after = Pt(5)
    title_r = title_p.add_run(title)
    _set_run_font(title_r, size_pt=11.0, bold=True, color_hex="111827")

    n_cols = len(headers)
    n_rows = 1 + len(display_rows)
    table = doc.add_table(rows=n_rows, cols=n_cols)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False

    # 按列语义分配固定列宽，总和严格等于页面可用宽度 18.5cm
    base_weights: list[float] = []
    for c_idx, h_text in enumerate(headers):
        h_low = str(h_text).strip().lower()
        if c_idx == 0:
            base_weights.append(4.90)
        elif h_low == "missing":
            base_weights.append(1.25)
        elif h_low == "overall":
            base_weights.append(2.45)
        elif h_low == "p-value":
            base_weights.append(1.30)
        elif h_low == "smd":
            base_weights.append(1.15)
        elif h_low == "test":
            base_weights.append(2.45)
        else:
            base_weights.append(2.50)
    w_sum = sum(base_weights) or 1.0
    col_widths_cm = [avail_cm * (w / w_sum) for w in base_weights]

    # 清除整表默认网格边框，设 fixed 布局、整表宽与紧凑单元格内边距
    tbl_pr = table._tbl.tblPr
    for tag in ("w:tblBorders", "w:tblLayout", "w:tblW", "w:tblCellMar"):
        for existing in list(tbl_pr.findall(qn(tag))):
            tbl_pr.remove(existing)

    tbl_w = OxmlElement("w:tblW")
    tbl_w.set(qn("w:w"), str(int(round(avail_cm * 566.929))))
    tbl_w.set(qn("w:type"), "dxa")
    tbl_pr.append(tbl_w)

    tbl_layout = OxmlElement("w:tblLayout")
    tbl_layout.set(qn("w:type"), "fixed")
    tbl_pr.append(tbl_layout)

    tbl_cell_mar = OxmlElement("w:tblCellMar")
    for side, dxa_val in (("top", "40"), ("bottom", "40"), ("left", "55"), ("right", "55")):
        m_el = OxmlElement(f"w:{side}")
        m_el.set(qn("w:w"), dxa_val)
        m_el.set(qn("w:type"), "dxa")
        tbl_cell_mar.append(m_el)
    tbl_pr.append(tbl_cell_mar)

    tbl_borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        tbl_borders.append(el)
    tbl_pr.append(tbl_borders)

    # 同步 w:tblGrid 列宽确保 Word / LibreOffice 严格按固定列宽渲染
    tbl_grid = table._tbl.tblGrid
    if tbl_grid is not None:
        for existing_gc in list(tbl_grid.findall(qn("w:gridCol"))):
            tbl_grid.remove(existing_gc)
        for w_cm in col_widths_cm:
            gc = OxmlElement("w:gridCol")
            gc.set(qn("w:w"), str(int(round(w_cm * 566.929))))
            tbl_grid.append(gc)
    for c_idx, w_cm in enumerate(col_widths_cm):
        table.columns[c_idx].width = Cm(w_cm)

    top_rule = {"sz": 12, "color": "111827"}     # 1.5pt
    mid_rule = {"sz": 6, "color": "374151"}      # 0.75pt
    bot_rule = {"sz": 12, "color": "111827"}     # 1.5pt

    # 表头行
    hdr_cells = table.rows[0].cells
    for c_idx, h_text in enumerate(headers):
        cell = hdr_cells[c_idx]
        _set_cell_width_dxa(cell, col_widths_cm[c_idx])
        cell.text = ""
        p = cell.paragraphs[0]
        h_low = str(h_text).strip().lower()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT if (c_idx == 0 or h_low == "test") else WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        run = p.add_run(str(h_text))
        _set_run_font(run, size_pt=8.5, bold=True, color_hex="111827")
        _set_cell_borders(cell, top=top_rule, bottom=mid_rule)

    # 数据行
    for r_idx, row_item in enumerate(display_rows):
        cells = table.rows[r_idx + 1].cells
        is_last = r_idx == (len(display_rows) - 1)
        is_sub = bool(row_item.get("is_subrow"))
        row_vals = row_item["cells"]
        for c_idx, val in enumerate(row_vals):
            cell = cells[c_idx]
            _set_cell_width_dxa(cell, col_widths_cm[c_idx])
            cell.text = ""
            p = cell.paragraphs[0]
            h_low = str(headers[c_idx]).strip().lower() if c_idx < len(headers) else ""
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT if (c_idx == 0 or h_low == "test") else WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(1.5)
            p.paragraph_format.space_after = Pt(1.5)
            p.paragraph_format.first_line_indent = Pt(0)
            txt = str(val)
            if c_idx == 0 and is_sub:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT
                p.paragraph_format.left_indent = Pt(12)
                txt = txt.lstrip()
            run = p.add_run(txt)
            _set_run_font(
                run,
                size_pt=8.5,
                bold=(c_idx == 0 and not is_sub and row_item.get("kind") != "n"),
                color_hex="1F2937",
            )
            _set_cell_borders(cell, top=None, bottom=bot_rule if is_last else None)

    note_p = doc.add_paragraph()
    note_p.paragraph_format.space_before = Pt(5)
    note_p.paragraph_format.space_after = Pt(0)
    note_r = note_p.add_run(footnote)
    _set_run_font(note_r, size_pt=8.0, italic=True, color_hex="4B5563")

    docx_path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(docx_path))


def _write_table1_xlsx(
    xlsx_path: Path,
    *,
    title: str,
    headers: list[str],
    display_rows: list[dict[str, Any]],
    footnote: str,
) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Table 1"
    ws.views.sheetView[0].showGridLines = False

    n_cols = len(headers)
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n_cols)
    title_cell = ws.cell(row=1, column=1, value=title)
    title_cell.font = Font(name="Arial", size=12, bold=True, color="111827")
    title_cell.alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 24

    top_side = Side(style="medium", color="1E3A5F")
    mid_side = Side(style="thin", color="334155")
    bot_side = Side(style="medium", color="1E3A5F")
    hdr_fill = PatternFill(start_color="EDF2F7", end_color="EDF2F7", fill_type="solid")
    hdr_border = Border(top=top_side, bottom=mid_side)
    bot_border = Border(bottom=bot_side)

    header_row_idx = 3
    ws.row_dimensions[header_row_idx].height = 22
    for c_idx, h_text in enumerate(headers, start=1):
        cell = ws.cell(row=header_row_idx, column=c_idx, value=str(h_text))
        cell.font = Font(name="Arial", size=10, bold=True, color="0F172A")
        cell.fill = hdr_fill
        cell.border = hdr_border
        cell.alignment = Alignment(horizontal="left" if c_idx == 1 else "center", vertical="center")

    start_data_row = header_row_idx + 1
    for r_offset, row_item in enumerate(display_rows):
        r_idx = start_data_row + r_offset
        is_last = r_offset == (len(display_rows) - 1)
        is_sub = bool(row_item.get("is_subrow"))
        ws.row_dimensions[r_idx].height = 19
        for c_idx, val in enumerate(row_item["cells"], start=1):
            txt = str(val)
            if c_idx == 1 and is_sub:
                txt = txt.lstrip()
            cell = ws.cell(row=r_idx, column=c_idx, value=txt)
            cell.font = Font(
                name="Arial",
                size=10,
                bold=(c_idx == 1 and not is_sub and row_item.get("kind") != "n"),
                color="1F2937",
            )
            if c_idx == 1:
                cell.alignment = Alignment(horizontal="left", vertical="center", indent=2 if is_sub else 0)
            else:
                cell.alignment = Alignment(horizontal="center", vertical="center")
            if is_last:
                cell.border = bot_border

    note_row_idx = start_data_row + len(display_rows) + 1
    ws.merge_cells(start_row=note_row_idx, start_column=1, end_row=note_row_idx, end_column=n_cols)
    note_cell = ws.cell(row=note_row_idx, column=1, value=footnote)
    note_cell.font = Font(name="Arial", size=9, italic=True, color="4B5563")
    note_cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
    ws.row_dimensions[note_row_idx].height = 28

    # 自动列宽
    for c_idx in range(1, n_cols + 1):
        max_len = len(str(headers[c_idx - 1]))
        for row_item in display_rows:
            s = str(row_item["cells"][c_idx - 1])
            vis_len = sum(2 if ord(ch) > 127 else 1 for ch in s)
            if vis_len > max_len:
                max_len = vis_len
        ws.column_dimensions[get_column_letter(c_idx)].width = min(44, max(11, max_len + 4))

    xlsx_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(xlsx_path))


def build_table1(
    csv_or_rows: Path | str | list[dict[str, Any]],
    group_col: str,
    *,
    continuous_cols: list[str] | None = None,
    categorical_cols: list[str] | None = None,
    nonnormal_cols: str | list[str] | set[str] = "auto",
    smd: bool = True,
    rct_mode: bool = False,
    include_smd: bool = False,
    smd_threshold: float = 0.10,
    show_missing: bool = True,
    decimals: int = 1,
    p_decimals: int = 3,
    title: str = "Baseline Characteristics (Table 1)",
    out_dir: Path | str | None = None,
) -> dict[str, Any]:
    """构建临床/社科基线特征表（Table 1，对标 tableone），支持 Shapiro-Wilk 自动偏态分流、SMD 与四端三线表直出。"""
    if isinstance(csv_or_rows, (str, Path)):
        p = Path(csv_or_rows)
        if not p.is_file():
            raise ValueError(f"找不到输入 CSV 文件：{p}")
        with p.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            fieldnames = list(reader.fieldnames or [])
            rows = list(reader)
    elif isinstance(csv_or_rows, list):
        rows = [r for r in csv_or_rows if isinstance(r, dict)]
        fieldnames = []
        seen_cols: set[str] = set()
        for r in rows:
            for k in r.keys():
                if k not in seen_cols:
                    seen_cols.add(k)
                    fieldnames.append(k)
    else:
        raise ValueError("csv_or_rows 必须为 CSV 路径或 list[dict] 行记录")

    if not rows:
        raise ValueError("输入数据为空，无法生成 Table 1")
    if group_col not in fieldnames:
        raise ValueError(f"分组列 {group_col!r} 不存在于数据列中：{fieldnames}")

    # 过滤有效分组记录并保留分组出现顺序
    valid_rows: list[dict[str, Any]] = []
    group_names: list[str] = []
    seen_groups: set[str] = set()
    for r in rows:
        gv = r.get(group_col)
        if _t1_is_missing(gv):
            continue
        gs = str(gv).strip()
        if gs not in seen_groups:
            seen_groups.add(gs)
            group_names.append(gs)
        valid_rows.append(r)

    if len(group_names) < 2:
        raise ValueError(f"有效分组数必须 >= 2，当前分组列 {group_col!r} 仅检测到 {len(group_names)} 组")

    overall_n = len(valid_rows)
    grouped_rows: dict[str, list[dict[str, Any]]] = {g: [] for g in group_names}
    for r in valid_rows:
        grouped_rows[str(r.get(group_col)).strip()].append(r)

    # 自动变量分型
    if continuous_cols is None and categorical_cols is None:
        cont_list: list[str] = []
        cat_list: list[str] = []
        for col in fieldnames:
            if col == group_col:
                continue
            non_missing = [r.get(col) for r in valid_rows if not _t1_is_missing(r.get(col))]
            if not non_missing:
                continue
            parsed_nums = [_t1_try_float(v) for v in non_missing]
            if all(v is not None for v in parsed_nums):
                num_vals = [float(v) for v in parsed_nums if v is not None]
                unique_nums = set(num_vals)
                has_float = any(abs(v - round(v)) > 1e-9 for v in num_vals)
                if len(unique_nums) > 5 or has_float:
                    cont_list.append(col)
                else:
                    cat_list.append(col)
            else:
                str_vals = [str(v).strip() for v in non_missing]
                if len(str_vals) >= 10 and (len(set(str_vals)) / len(str_vals)) > 0.80:
                    continue
                cat_list.append(col)
    else:
        cont_list = list(continuous_cols or [])
        cat_list = list(categorical_cols or [])
        for col in cont_list + cat_list:
            if col not in fieldnames:
                raise ValueError(f"指定变量列 {col!r} 不存在于数据列中")

    # 保持原始列序
    ordered_vars: list[tuple[str, str]] = []
    cont_set = set(cont_list)
    cat_set = set(cat_list)
    for col in fieldnames:
        if col in cont_set:
            ordered_vars.append((col, "continuous"))
        elif col in cat_set:
            ordered_vars.append((col, "categorical"))

    # 解析 nonnormal_cols
    nonnormal_mode = "explicit"
    explicit_nonnormal: set[str] = set()
    if isinstance(nonnormal_cols, str):
        nm = nonnormal_cols.strip().lower()
        if nm == "auto":
            nonnormal_mode = "auto"
        elif nm in ("none", ""):
            nonnormal_mode = "none"
        else:
            explicit_nonnormal = {c.strip() for c in nonnormal_cols.split(",") if c.strip()}
    else:
        explicit_nonnormal = {str(c).strip() for c in nonnormal_cols}

    effective_smd = bool(rct_mode or include_smd or smd)
    show_p_and_test = not bool(rct_mode)
    headers: list[str] = ["Characteristic"]
    if show_missing:
        headers.append("Missing")
    headers.append("Overall")
    headers.extend(group_names)
    if show_p_and_test:
        headers.append("p-value")
    if effective_smd:
        headers.append("SMD")
    if show_p_and_test:
        headers.append("Test")

    def _make_cells(
        label: str,
        missing_str: str,
        overall_str: str,
        group_strs: list[str],
        p_str: str,
        smd_str: str,
        test_str: str,
    ) -> list[str]:
        cells = [label]
        if show_missing:
            cells.append(missing_str)
        cells.append(overall_str)
        cells.extend(group_strs)
        if show_p_and_test:
            cells.append(p_str)
        if effective_smd:
            cells.append(smd_str)
        if show_p_and_test:
            cells.append(test_str)
        return cells

    display_rows: list[dict[str, Any]] = []
    variables_meta: dict[str, dict[str, Any]] = {}
    imbalanced_vars: list[str] = []
    smd_imbalanced_vars: list[str] = []

    # 首行：样本量 n
    n_group_strs = [str(len(grouped_rows[g])) for g in group_names]
    display_rows.append({
        "variable": "n",
        "level": None,
        "is_subrow": False,
        "kind": "n",
        "nonnormal": False,
        "missing": 0,
        "overall": str(overall_n),
        "groups": {g: str(len(grouped_rows[g])) for g in group_names},
        "p_value": None,
        "p_formatted": "",
        "test": "",
        "smd": None,
        "smd_formatted": "",
        "cells": _make_cells("n", "", str(overall_n), n_group_strs, "", "", ""),
    })

    for col, vkind in ordered_vars:
        if vkind == "continuous":
            all_vals = [v for v in (_t1_try_float(r.get(col)) for r in valid_rows) if v is not None]
            missing_cnt = overall_n - len(all_vals)
            all_arr = np.asarray(all_vals, dtype=float)
            grp_arrs = [
                np.asarray(
                    [v for v in (_t1_try_float(r.get(col)) for r in grouped_rows[g]) if v is not None],
                    dtype=float,
                )
                for g in group_names
            ]

            # Shapiro-Wilk 正态性检测
            is_nonnormal = False
            shapiro_ps: dict[str, float] = {}
            if nonnormal_mode == "auto":
                for g_name, g_arr in zip(group_names, grp_arrs):
                    if 3 <= g_arr.size <= 5000 and float(np.ptp(g_arr)) > 0.0:
                        with py_warnings.catch_warnings():
                            py_warnings.simplefilter("ignore")
                            _, sp = stats.shapiro(g_arr)
                        sp_f = float(sp)
                        shapiro_ps[g_name] = sp_f
                        if math.isfinite(sp_f) and sp_f < 0.05:
                            is_nonnormal = True
            elif nonnormal_mode == "explicit":
                is_nonnormal = col in explicit_nonnormal

            def _fmt_cont(arr: np.ndarray) -> str:
                if arr.size == 0:
                    return "N/A"
                if is_nonnormal:
                    q1, med, q3 = np.percentile(arr, [25, 50, 75])
                    return f"{med:.{decimals}f} [{q1:.{decimals}f}, {q3:.{decimals}f}]"
                mean_v = float(np.mean(arr))
                sd_v = float(np.std(arr, ddof=1)) if arr.size >= 2 else 0.0
                return f"{mean_v:.{decimals}f} ± {sd_v:.{decimals}f}"

            overall_str = _fmt_cont(all_arr)
            grp_strs = [_fmt_cont(arr) for arr in grp_arrs]

            valid_grp_arrs = [arr for arr in grp_arrs if arr.size >= 2]
            p_val: float | None = None
            if is_nonnormal:
                if len(group_names) == 2:
                    test_name = "Mann-Whitney U"
                    if grp_arrs[0].size >= 1 and grp_arrs[1].size >= 1:
                        _, pv = stats.mannwhitneyu(grp_arrs[0], grp_arrs[1], alternative="two-sided")
                        p_val = float(pv) if math.isfinite(float(pv)) else None
                else:
                    test_name = "Kruskal-Wallis H"
                    non_empty = [arr for arr in grp_arrs if arr.size >= 1]
                    if len(non_empty) >= 2 and len({float(v) for arr in non_empty for v in arr}) > 1:
                        _, pv = stats.kruskal(*non_empty)
                        p_val = float(pv) if math.isfinite(float(pv)) else None
            else:
                if len(group_names) == 2:
                    test_name = "Welch t-test"
                    if len(valid_grp_arrs) == 2:
                        with py_warnings.catch_warnings():
                            py_warnings.simplefilter("ignore")
                            _, pv = stats.ttest_ind(grp_arrs[0], grp_arrs[1], equal_var=False)
                        p_val = float(pv) if math.isfinite(float(pv)) else None
                else:
                    test_name = "One-way ANOVA"
                    if len(valid_grp_arrs) >= 2:
                        with py_warnings.catch_warnings():
                            py_warnings.simplefilter("ignore")
                            _, pv = stats.f_oneway(*valid_grp_arrs)
                        p_val = float(pv) if math.isfinite(float(pv)) else None

            smd_val = _t1_continuous_smd(grp_arrs) if effective_smd else None
            _c_imb = smd_val is not None and math.isfinite(smd_val) and abs(smd_val) >= float(smd_threshold)
            if _c_imb:
                smd_imbalanced_vars.append(col)
            smd_str = (f"{smd_val:.3f} *" if (rct_mode and abs(smd_val) >= float(smd_threshold)) else f"{smd_val:.3f}") if (smd_val is not None and math.isfinite(smd_val)) else ("N/A" if effective_smd else "")
            if smd_val is not None and math.isfinite(smd_val) and smd_val > 0.10:
                imbalanced_vars.append(col)

            p_str = _t1_format_p(p_val, p_decimals=p_decimals)
            var_label = f"{col}, median [Q1, Q3]" if is_nonnormal else f"{col}, mean ± SD"

            row_obj = {
                "variable": col,
                "level": None,
                "is_subrow": False,
                "kind": "continuous",
                "nonnormal": is_nonnormal,
                "missing": missing_cnt,
                "overall": overall_str,
                "groups": {g: s for g, s in zip(group_names, grp_strs)},
                "p_value": p_val,
                "p_formatted": p_str,
                "test": test_name,
                "smd": smd_val,
                "smd_formatted": smd_str,
                "shapiro_p": shapiro_ps,
                "cells": _make_cells(var_label, str(missing_cnt), overall_str, grp_strs, p_str, smd_str, test_name),
            }
            display_rows.append(row_obj)
            variables_meta[col] = row_obj
        else:
            # 分类变量
            all_cat = [str(r.get(col)).strip() for r in valid_rows if not _t1_is_missing(r.get(col))]
            missing_cnt = overall_n - len(all_cat)
            levels = sorted(set(all_cat))
            grp_cats = [
                [str(r.get(col)).strip() for r in grouped_rows[g] if not _t1_is_missing(r.get(col))]
                for g in group_names
            ]
            counts = np.zeros((len(levels), len(group_names)), dtype=int)
            for l_idx, lvl in enumerate(levels):
                for g_idx, g_vals in enumerate(grp_cats):
                    counts[l_idx, g_idx] = sum(1 for v in g_vals if v == lvl)

            # 过滤全零行/列后做卡方或 Fisher 精确检验
            nonzero_rows = counts.sum(axis=1) > 0
            nonzero_cols = counts.sum(axis=0) > 0
            sub_tbl = counts[np.ix_(nonzero_rows, nonzero_cols)]
            p_val = None
            test_name = "Chi-square"
            if sub_tbl.shape[0] >= 2 and sub_tbl.shape[1] >= 2:
                _, chi2_p, _, expected = stats.chi2_contingency(sub_tbl)
                if sub_tbl.shape == (2, 2) and bool(np.any(expected < 5.0)):
                    test_name = "Fisher's exact"
                    _, fp = stats.fisher_exact(sub_tbl)
                    p_val = float(fp) if math.isfinite(float(fp)) else None
                else:
                    test_name = "Chi-square"
                    p_val = float(chi2_p) if math.isfinite(float(chi2_p)) else None

            smd_val = _t1_categorical_smd(counts) if effective_smd else None
            _k_imb = smd_val is not None and math.isfinite(smd_val) and abs(smd_val) >= float(smd_threshold)
            if _k_imb:
                smd_imbalanced_vars.append(col)
            smd_str = (f"{smd_val:.3f} *" if (rct_mode and abs(smd_val) >= float(smd_threshold)) else f"{smd_val:.3f}") if (smd_val is not None and math.isfinite(smd_val)) else ("N/A" if effective_smd else "")
            if smd_val is not None and math.isfinite(smd_val) and smd_val > 0.10:
                imbalanced_vars.append(col)

            p_str = _t1_format_p(p_val, p_decimals=p_decimals)
            var_label = f"{col}, n (%)"

            hdr_row_obj = {
                "variable": col,
                "level": None,
                "is_subrow": False,
                "kind": "categorical",
                "nonnormal": False,
                "missing": missing_cnt,
                "overall": "",
                "groups": {g: "" for g in group_names},
                "p_value": p_val,
                "p_formatted": p_str,
                "test": test_name,
                "smd": smd_val,
                "smd_formatted": smd_str,
                "levels": {},
                "cells": _make_cells(var_label, str(missing_cnt), "", [""] * len(group_names), p_str, smd_str, test_name),
            }
            display_rows.append(hdr_row_obj)

            overall_valid_n = len(all_cat)
            for l_idx, lvl in enumerate(levels):
                ov_cnt = int(counts[l_idx, :].sum())
                ov_pct = (100.0 * ov_cnt / overall_valid_n) if overall_valid_n > 0 else 0.0
                ov_str = f"{ov_cnt} ({ov_pct:.{decimals}f}%)"
                g_strs: list[str] = []
                g_map: dict[str, str] = {}
                for g_idx, g_name in enumerate(group_names):
                    gn_valid = len(grp_cats[g_idx])
                    cnt = int(counts[l_idx, g_idx])
                    pct = (100.0 * cnt / gn_valid) if gn_valid > 0 else 0.0
                    s_val = f"{cnt} ({pct:.{decimals}f}%)"
                    g_strs.append(s_val)
                    g_map[g_name] = s_val
                hdr_row_obj["levels"][lvl] = {"overall": ov_str, "groups": g_map}
                display_rows.append({
                    "variable": col,
                    "level": lvl,
                    "is_subrow": True,
                    "kind": "categorical_level",
                    "nonnormal": False,
                    "missing": None,
                    "overall": ov_str,
                    "groups": g_map,
                    "p_value": None,
                    "p_formatted": "",
                    "test": "",
                    "smd": None,
                    "smd_formatted": "",
                    "cells": _make_cells(f"  {lvl}", "", ov_str, g_strs, "", "", ""),
                })

            variables_meta[col] = hdr_row_obj

    # 底部统计注释
    note_parts = [
        "Continuous variables are presented as Mean ± SD (Welch t-test / One-way ANOVA) or Median [Q1, Q3] (Mann-Whitney U / Kruskal-Wallis H, selected via Shapiro-Wilk normality check).",
        "Categorical variables are presented as n (%) and compared using Pearson Chi-square or Fisher's exact test (when 2×2 expected count < 5).",
    ]
    if effective_smd:
        if imbalanced_vars:
            note_parts.append(
                f"SMD > 0.10 indicates potential baseline imbalance (observed in: {', '.join(imbalanced_vars)})."
            )
        else:
            note_parts.append("All baseline variables showed SMD <= 0.10 (balanced across groups).")
    footnote = " ".join(note_parts) if not rct_mode else f"Continuous variables are presented as Mean ± SD or Median [Q1, Q3] (selected via Shapiro-Wilk normality check). Categorical variables are presented as n (%). * |SMD| >= {float(smd_threshold):.2f} indicates potential baseline imbalance; baseline P values omitted per NEJM/JAMA CONSORT RCT guidelines."

    # 1. Markdown 三线表
    col_widths = [len(h) for h in headers]
    for r_item in display_rows:
        for idx, c_val in enumerate(r_item["cells"]):
            col_widths[idx] = max(col_widths[idx], len(str(c_val)))

    def _md_row(cells: list[str]) -> str:
        padded = [
            str(c).ljust(col_widths[i]) if i == 0 else str(c).rjust(col_widths[i])
            for i, c in enumerate(cells)
        ]
        return "| " + " | ".join(padded) + " |"

    sep_cells = [
        "-" * max(3, col_widths[i]) if i == 0 else ("-" * max(2, col_widths[i] - 1) + ":")
        for i in range(len(headers))
    ]
    md_lines = [
        f"### {title}",
        "",
        _md_row(headers),
        "| " + " | ".join(sep_cells) + " |",
    ]
    for r_item in display_rows:
        md_lines.append(_md_row(r_item["cells"]))
    md_lines.extend(["", f"*{footnote}*", ""])
    markdown_str = "\n".join(md_lines)

    # 2. LaTeX booktabs 三线表
    tex_caption_raw = re.sub(r"^Table\s+\d+[.:]\s*", "", str(title).strip(), flags=re.IGNORECASE).strip() or str(title).strip()
    col_aligns = ["l"] + ["l" if str(h).strip().lower() == "test" else "c" for h in headers[1:]]
    col_spec = "@{}" + "".join(col_aligns) + "@{}"
    use_resizebox = len(headers) >= 10
    tex_lines = [
        r"% Requires: \usepackage{booktabs,graphicx}",
        r"\begin{table}[htbp]",
        r"\centering",
        f"\\caption{{{_t1_escape_latex(tex_caption_raw)}}}",
        r"{\footnotesize\setlength{\tabcolsep}{4.5pt}%",
    ]
    if use_resizebox:
        tex_lines.append(r"\resizebox{\linewidth}{!}{%")
    tex_lines.extend([
        f"\\begin{{tabular}}{{{col_spec}}}",
        r"\toprule",
        " & ".join(_t1_escape_latex(h) for h in headers) + r" \\",
        r"\midrule",
    ])
    for r_item in display_rows:
        tex_cells: list[str] = []
        for idx, c_val in enumerate(r_item["cells"]):
            if idx == 0 and r_item.get("is_subrow"):
                tex_cells.append(r"\quad " + _t1_escape_latex(str(c_val).lstrip()))
            else:
                tex_cells.append(_t1_escape_latex(str(c_val)))
        tex_lines.append(" & ".join(tex_cells) + r" \\")
    tex_note = _t1_escape_latex(footnote).replace("×", r"$\times$")
    tex_lines.extend([
        r"\bottomrule",
        r"\end{tabular}%",
    ])
    if use_resizebox:
        tex_lines.append(r"}")
    tex_lines.extend([
        r"}",
        r"\par\vspace{5pt}",
        r"\begin{minipage}{\linewidth}",
        f"{{\\footnotesize \\textit{{Note:}} {tex_note}}}",
        r"\end{minipage}",
        r"\end{table}",
        "",
    ])
    latex_str = "\n".join(tex_lines)

    # 3. HTML booktabs 三线表
    import html as _html

    html_lines = [
        "<table class=\"table1-booktabs\" style=\"border-collapse:collapse;width:100%;font-family:Arial,sans-serif;font-size:12px;\">",
        f"  <caption style=\"caption-side:top;text-align:left;font-weight:bold;padding:4px 0;\">{_html.escape(str(title))}</caption>",
        "  <thead>",
        "    <tr style=\"border-top:2px solid #111827;border-bottom:1px solid #374151;\">",
    ]
    for idx, h_text in enumerate(headers):
        align = "left" if (idx == 0 or str(h_text).strip().lower() == "test") else "center"
        html_lines.append(f"      <th style=\"text-align:{align};padding:5px 8px;\">{_html.escape(str(h_text))}</th>")
    html_lines.extend(["    </tr>", "  </thead>", "  <tbody>"])
    for r_idx, r_item in enumerate(display_rows):
        is_last = r_idx == (len(display_rows) - 1)
        is_sub = bool(r_item.get("is_subrow"))
        row_style = " style=\"border-bottom:2px solid #111827;\"" if is_last else ""
        html_lines.append(f"    <tr{row_style}>")
        for c_idx, c_val in enumerate(r_item["cells"]):
            h_low = str(headers[c_idx]).strip().lower() if c_idx < len(headers) else ""
            align = "left" if (c_idx == 0 or h_low == "test") else "center"
            pad_l = "20px" if (c_idx == 0 and is_sub) else "8px"
            txt = str(c_val).lstrip() if (c_idx == 0 and is_sub) else str(c_val)
            html_lines.append(
                f"      <td style=\"text-align:{align};padding:3px 8px 3px {pad_l};\">{_html.escape(txt)}</td>"
            )
        html_lines.append("    </tr>")
    html_lines.extend([
        "  </tbody>",
        "  <tfoot>",
        f"    <tr><td colspan=\"{len(headers)}\" style=\"padding:6px 0;font-size:11px;font-style:italic;color:#4B5563;\">{_html.escape(footnote)}</td></tr>",
        "  </tfoot>",
        "</table>",
        "",
    ])
    html_str = "\n".join(html_lines)

    files_out: dict[str, str] = {}
    if out_dir is not None:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        md_file = out_path / "table1.md"
        tex_file = out_path / "table1.tex"
        html_file = out_path / "table1.html"
        docx_file = out_path / "table1.docx"
        xlsx_file = out_path / "table1.xlsx"
        md_file.write_text(markdown_str, encoding="utf-8")
        tex_file.write_text(latex_str, encoding="utf-8")
        html_file.write_text(html_str, encoding="utf-8")
        _write_table1_docx(docx_file, title=title, headers=headers, display_rows=display_rows, footnote=footnote)
        _write_table1_xlsx(xlsx_file, title=title, headers=headers, display_rows=display_rows, footnote=footnote)
        files_out = {
            "markdown": str(md_file),
            "latex": str(tex_file),
            "html": str(html_file),
            "docx": str(docx_file),
            "xlsx": str(xlsx_file),
        }

    return {
        "ok": True,
        "title": title,
        "group_col": group_col,
        "overall_n": overall_n,
        "groups": [{"name": g, "n": len(grouped_rows[g])} for g in group_names],
        "columns": headers,
        "rows": display_rows,
        "variables": variables_meta,
        "imbalanced_vars": imbalanced_vars,
        "rct_mode": bool(rct_mode),
        "include_smd": bool(effective_smd),
        "smd_imbalanced_vars": smd_imbalanced_vars,
        "footnote": footnote,
        "markdown": markdown_str,
        "latex": latex_str,
        "html": html_str,
        "files": files_out,
    }


def _main_table1(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="yf-design 临床/社科基线特征表 (Table 1) 四端导出 CLI")
    parser.add_argument("csv", type=Path, help="输入 CSV 数据路径")
    parser.add_argument("--group-col", required=True, type=str, help="分组列名")
    parser.add_argument("--continuous", default=None, type=str, help="逗号分隔连续变量列名")
    parser.add_argument("--categorical", default=None, type=str, help="逗号分隔分类变量列名")
    parser.add_argument("--nonnormal", default="auto", type=str, help="偏态变量：auto | none | 逗号分隔列名")
    parser.add_argument("--no-smd", action="store_true", help="不输出 SMD 列")
    parser.add_argument("--smd", action="store_true", help="强制输出 SMD 列")
    parser.add_argument("--rct-mode", action="store_true", help="NEJM/JAMA RCT 模式：隐藏基线 P 值与检验列，仅显示 SMD")
    parser.add_argument("--smd-threshold", default=0.10, type=float, help="SMD 不均衡阈值（默认 0.10）")
    parser.add_argument("--no-missing", action="store_true", help="不输出缺失计数列")
    parser.add_argument("--decimals", default=1, type=int, help="数值小数位数（默认 1）")
    parser.add_argument("--p-decimals", default=3, type=int, help="p 值小数位数（默认 3）")
    parser.add_argument("--title", default="Baseline Characteristics (Table 1)", type=str, help="表题")
    parser.add_argument("--out-dir", default=None, type=Path, help="四端导出目录（生成 table1.md/.tex/.docx/.xlsx）")
    parser.add_argument("--json", action="store_true", dest="as_json", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    cont_cols = [c.strip() for c in args.continuous.split(",") if c.strip()] if args.continuous else None
    cat_cols = [c.strip() for c in args.categorical.split(",") if c.strip()] if args.categorical else None
    nonnormal: str | list[str]
    if args.nonnormal.strip().lower() in ("auto", "none"):
        nonnormal = args.nonnormal.strip().lower()
    else:
        nonnormal = [c.strip() for c in args.nonnormal.split(",") if c.strip()]

    res = build_table1(
        args.csv,
        group_col=args.group_col,
        continuous_cols=cont_cols,
        categorical_cols=cat_cols,
        nonnormal_cols=nonnormal,
        smd=not args.no_smd,
        rct_mode=args.rct_mode,
        include_smd=args.smd,
        smd_threshold=args.smd_threshold,
        show_missing=not args.no_missing,
        decimals=args.decimals,
        p_decimals=args.p_decimals,
        title=args.title,
        out_dir=args.out_dir,
    )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["markdown"])
    return 0


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "table1":
        return _main_table1(raw_argv[1:])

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
