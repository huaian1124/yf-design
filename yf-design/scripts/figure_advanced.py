"""顶刊 6 类专业科研图引擎（ROC / PR / 混淆矩阵 / 森林图 / 火山图 / 配对前后图），零新增外部依赖。"""
from __future__ import annotations

import math
import re
from typing import Any

class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None: import importlib; self._mod = importlib.import_module(self._name)
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
np = _LazyModule("numpy")

import palette
stats_engine = _LazyModule("stats_engine")

ADVANCED_PANEL_TYPES: frozenset[str] = frozenset({
    "roc",
    "pr",
    "confusion_matrix",
    "forest",
    "volcano",
    "paired",
})

_SUBSCRIPT_DIGIT_MAP: dict[str, str] = {
    "\u2080": "0",
    "\u2081": "1",
    "\u2082": "2",
    "\u2083": "3",
    "\u2084": "4",
    "\u2085": "5",
    "\u2086": "6",
    "\u2087": "7",
    "\u2088": "8",
    "\u2089": "9",
}
_SUBSCRIPT_RUN_RE = re.compile(r"[\u2080-\u2089]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def sanitize_mpl_text(text: Any) -> str:
    """将 Windows 中文字体易缺字的 Unicode 下标数字串转为 Matplotlib mathtext，防止缺字豆腐块。"""
    if text is None:
        return ""
    s = str(text)
    if not s or "$" in s:
        return s

    def _repl(match: re.Match[str]) -> str:
        digits = "".join(_SUBSCRIPT_DIGIT_MAP[ch] for ch in match.group(0))
        return f"$_{digits}$" if len(digits) == 1 else f"$_{{{digits}}}$"

    return _SUBSCRIPT_RUN_RE.sub(_repl, s)


def _has_cjk(items: Any) -> bool:
    """检测单个文本或文本集合中是否包含中文字符，用于中英文默认标签自动对齐。"""
    if isinstance(items, str):
        return bool(_CJK_RE.search(items))
    if isinstance(items, (list, tuple, set)):
        return any(_has_cjk(it) for it in items)
    return False


def _nice_log_ticks(lo: float, hi: float, null_value: float = 1.0) -> list[float]:
    """从标准顶刊对数刻度候选中选出覆盖 [lo, hi] 且间距均衡的 4–6 个可读刻度，并强制包含 null_value。"""
    lo_f = max(float(lo), 1e-6)
    hi_f = max(float(hi), lo_f * 1.05)
    null_f = float(null_value)

    primary = [0.05, 0.1, 0.2, 0.25, 0.3, 0.4, 0.5, 0.7, 1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 4.0, 5.0, 8.0, 10.0]
    ticks = [tv for tv in primary if lo_f - 1e-9 <= tv <= hi_f + 1e-9]
    if lo_f - 1e-9 <= null_f <= hi_f + 1e-9 and all(abs(tv - null_f) > 1e-9 for tv in ticks):
        ticks.append(null_f)
        ticks.sort()

    # 若跨度较窄导致主候选不足 4 个，补充干净的辅助小数刻度
    if len(ticks) < 4:
        extended = [0.02, 0.6, 0.8, 0.9, 1.1, 1.2, 1.75, 6.0, 15.0, 20.0]
        for tv in extended:
            if lo_f - 1e-9 <= tv <= hi_f + 1e-9 and all(abs(tv - cur) > 1e-9 for cur in ticks):
                ticks.append(tv)
        ticks.sort()

    if len(ticks) < 3:
        raw_grid = [round(math.exp(v), 2) for v in np.linspace(math.log(lo_f), math.log(hi_f), 4)]
        for tv in raw_grid:
            if tv > 0.0 and all(abs(tv - cur) > 1e-9 for cur in ticks):
                ticks.append(tv)
        if lo_f - 1e-9 <= null_f <= hi_f + 1e-9 and all(abs(tv - null_f) > 1e-9 for tv in ticks):
            ticks.append(null_f)
        ticks.sort()

    # 若候选超过 6 个，在对数空间均匀抽稀至 5 个并强制保留 null_value 与两端
    if len(ticks) > 6:
        log_vals = [math.log(tv) for tv in ticks]
        keep: set[float] = {ticks[0], ticks[-1]}
        if any(abs(tv - null_f) <= 1e-9 for tv in ticks):
            keep.add(min(ticks, key=lambda tv: abs(tv - null_f)))
        target_count = 5
        targets = np.linspace(log_vals[0], log_vals[-1], target_count).tolist()
        for tgt in targets:
            if len(keep) >= 6:
                break
            best_tv = min(ticks, key=lambda tv: abs(math.log(tv) - tgt))
            keep.add(best_tv)
        ticks = sorted(keep)

    return [float(tv) for tv in ticks]


def _format_forest_tick(val: float, log_scale: bool) -> str:
    """将森林图坐标刻度格式化为紧凑人类可读字符串（禁止出现 6 位长浮点）。"""
    fv = float(val)
    if log_scale:
        if abs(fv - round(fv)) < 1e-9 and 0.0 < fv < 10.0:
            return f"{fv:.1f}"
        return f"{fv:g}"
    if abs(fv - round(fv)) < 1e-9:
        return f"{fv:.1f}" if abs(fv) < 10.0 else f"{int(round(fv))}"
    return f"{fv:.2f}" if abs(fv) < 10.0 else f"{fv:g}"


def _best_text_color(bg_rgb: tuple[int, int, int]) -> str:
    """依据背景 RGB 与 #111827/#FFFFFF 的 WCAG 2.1 对比度自动择优文字颜色。"""
    c_dark = palette.contrast_ratio(bg_rgb, (17, 24, 39))
    c_light = palette.contrast_ratio(bg_rgb, (255, 255, 255))
    return "#111827" if c_dark >= c_light else "#FFFFFF"


def _build_monochrome_cmap(base_hex: str, bg_hex: str = "#FFFFFF"):
    """基于主题主色构建从纯白到主色的学术单色阶，避免使用刺眼默认色图。"""
    from matplotlib.colors import LinearSegmentedColormap

    r0, g0, b0 = palette._parse_hex(bg_hex, fallback="FFFFFF")
    r1, g1, b1 = palette._parse_hex(base_hex, fallback="1F4E79")
    c0 = (r0 / 255.0, g0 / 255.0, b0 / 255.0)
    cm = (
        (r0 * 0.52 + r1 * 0.48) / 255.0,
        (g0 * 0.52 + g1 * 0.48) / 255.0,
        (b0 * 0.52 + b1 * 0.48) / 255.0,
    )
    c1 = (r1 / 255.0, g1 / 255.0, b1 / 255.0)
    return LinearSegmentedColormap.from_list("yf_academic_mono", [c0, cm, c1], N=256)


def _format_p_compact(p: float | None) -> str:
    """格式化表格与图注中的紧凑 p 值（统一 3 位小数规范）。"""
    if p is None or not math.isfinite(float(p)):
        return "—"
    pv = float(p)
    if pv < 0.001:
        return "< 0.001"
    return f"{pv:.3f}"


def _draw_roc_pr(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
    kind: str,
) -> dict[str, Any]:
    """绘制出版级 ROC 或 PR 曲线（含 Bootstrap 95% 置信带、随机基准线与最佳阈值点）。"""
    series = panel.get("series") or []
    if not series and panel.get("y_true") is not None and panel.get("y_score") is not None:
        series = [{
            "label": panel.get("label") or "Model",
            "y_true": panel["y_true"],
            "y_score": panel["y_score"],
        }]
    if not series:
        raise ValueError(f"{kind} 图表需要非空的 series 列表或 y_true/y_score 字段")

    show_optimal = bool(panel.get("show_optimal", True))
    annotate_optimal = bool(panel.get("annotate_optimal", False))
    n_boot_default = int(panel.get("n_bootstrap", 400))
    ci_default = float(panel.get("ci", 0.95))
    seed_default = int(panel.get("seed", 42))

    model_stats: list[dict[str, Any]] = []
    prevalences: list[float] = []
    plotted_curves: list[tuple[np.ndarray, np.ndarray, np.ndarray | None, np.ndarray | None, np.ndarray | None]] = []

    for i, item in enumerate(series):
        c = item.get("color") or colors[i % len(colors)]
        lbl_base = str(item.get("label") or item.get("name") or f"Model {i + 1}")
        lw = float(item.get("linewidth", 2.1))

        if item.get("y_true") is not None and item.get("y_score") is not None:
            res = stats_engine.compute_roc_pr(
                item["y_true"],
                item["y_score"],
                n_bootstrap=int(item.get("n_bootstrap", n_boot_default)),
                ci=float(item.get("ci", ci_default)),
                seed=int(item.get("seed", seed_default + i)),
            )
            prevalences.append(res["prevalence"])
            if kind == "roc":
                x_vals = res["fpr"]
                y_vals = res["tpr"]
                band = res["roc_band"]
                metric_val = res["auc"]
                metric_ci = res["auc_ci"]
                opt = res["best_youden"]
            else:
                x_vals = res["recall"]
                y_vals = res["precision"]
                band = res["pr_band"]
                metric_val = res["ap"]
                metric_ci = res["ap_ci"]
                opt = res["best_f1"]
        else:
            if kind == "roc":
                x_raw = item.get("fpr") if item.get("fpr") is not None else item.get("x")
                y_raw = item.get("tpr") if item.get("tpr") is not None else item.get("y")
                metric_val = item.get("auc")
                metric_ci = item.get("auc_ci")
            else:
                x_raw = item.get("recall") if item.get("recall") is not None else item.get("x")
                y_raw = item.get("precision") if item.get("precision") is not None else item.get("y")
                metric_val = item.get("ap")
                metric_ci = item.get("ap_ci")
            if x_raw is None or y_raw is None:
                raise ValueError(f"{kind} 图表 series[{i}] 缺少曲线坐标或 y_true/y_score")
            x_arr = np.asarray(x_raw, dtype=float)
            y_arr = np.asarray(y_raw, dtype=float)
            x_vals = x_arr.tolist()
            y_vals = y_arr.tolist()
            if metric_val is None:
                if kind == "roc":
                    metric_val = stats_engine._trapezoid(y_arr, x_arr)
                else:
                    metric_val = float(np.sum(np.diff(x_arr) * y_arr[1:])) if x_arr.size >= 2 else 0.0
            else:
                metric_val = float(metric_val)
            if item.get("ci_low") is not None and item.get("ci_high") is not None:
                band = {
                    "x": x_vals,
                    "y_low": [float(v) for v in item["ci_low"]],
                    "y_high": [float(v) for v in item["ci_high"]],
                }
            else:
                band = None
            opt = item.get("optimal")
            if opt is None and x_arr.size > 0:
                if kind == "roc":
                    j_idx = int(np.argmax(y_arr - x_arr))
                    opt = {"fpr": float(x_arr[j_idx]), "tpr": float(y_arr[j_idx]), "youden_j": float(y_arr[j_idx] - x_arr[j_idx])}
                else:
                    denom = x_arr + y_arr
                    f1s = np.where(denom > 0.0, 2.0 * x_arr * y_arr / denom, 0.0)
                    f_idx = int(np.argmax(f1s))
                    opt = {"recall": float(x_arr[f_idx]), "precision": float(y_arr[f_idx]), "f1": float(f1s[f_idx])}
            if item.get("prevalence") is not None:
                prevalences.append(float(item["prevalence"]))

        if band is not None:
            ax.fill_between(
                band["x"],
                band["y_low"],
                band["y_high"],
                color=c,
                alpha=0.16,
                edgecolor="none",
                zorder=1,
            )

        bx_arr = np.asarray(band["x"], dtype=float) if band is not None else None
        blo_arr = np.asarray(band["y_low"], dtype=float) if band is not None else None
        bhi_arr = np.asarray(band["y_high"], dtype=float) if band is not None else None
        plotted_curves.append((np.asarray(x_vals, dtype=float), np.asarray(y_vals, dtype=float), bx_arr, blo_arr, bhi_arr))

        lbl_clean = sanitize_mpl_text(lbl_base)
        if metric_ci is not None and len(metric_ci) == 2:
            leg_text = f"{lbl_clean} ({metric_val:.3f}, {metric_ci[0]:.2f}–{metric_ci[1]:.2f})"
        else:
            leg_text = f"{lbl_clean} ({metric_val:.3f})"

        ax.plot(x_vals, y_vals, color=c, linewidth=lw, label=leg_text, zorder=3)

        if show_optimal and isinstance(opt, dict):
            ox = float(opt["fpr"] if kind == "roc" else opt["recall"])
            oy = float(opt["tpr"] if kind == "roc" else opt["precision"])
            ax.scatter(
                [ox],
                [oy],
                s=95,
                marker="*",
                facecolor=c,
                edgecolors=theme["bg"],
                linewidths=0.9,
                zorder=6,
            )
            if annotate_optimal and opt.get("threshold") is not None:
                ax.annotate(
                    f"thr={float(opt['threshold']):.2f}",
                    xy=(ox, oy),
                    xytext=(6, -10 if kind == "roc" else 8),
                    textcoords="offset points",
                    fontsize=7.4,
                    color=c,
                    zorder=6,
                )

        rec_entry: dict[str, Any] = {
            "label": lbl_base,
            "optimal": opt,
        }
        if kind == "roc":
            rec_entry["auc"] = float(metric_val)
            rec_entry["auc_ci"] = metric_ci
        else:
            rec_entry["ap"] = float(metric_val)
            rec_entry["ap_ci"] = metric_ci
        model_stats.append(rec_entry)

    # 随机基准线
    muted = theme["semantic"]["text_muted"]
    if kind == "roc":
        ax.plot([0.0, 1.0], [0.0, 1.0], linestyle="--", linewidth=1.0, color=muted, alpha=0.72, zorder=1)
    else:
        baseline = panel.get("baseline")
        if baseline is None and prevalences:
            baseline = float(np.mean(prevalences))
        if baseline is not None:
            bv = float(baseline)
            ax.axhline(bv, linestyle="--", linewidth=1.0, color=muted, alpha=0.72, zorder=1)

            def _min_clearance_at_x(x_probe: float) -> float:
                """计算指定 x 处基线 y=bv 与所有已绘曲线及置信带的最小垂直距离。"""
                min_d = 1.0
                for cx, cy, bx_a, blo_a, bhi_a in plotted_curves:
                    if cx.size > 0 and cy.size > 0:
                        ord_c = np.argsort(cx)
                        y_interp = float(np.interp(x_probe, cx[ord_c], cy[ord_c]))
                        min_d = min(min_d, abs(bv - y_interp))
                    if bx_a is not None and blo_a is not None and bhi_a is not None and bx_a.size > 0:
                        ord_b = np.argsort(bx_a)
                        lo_i = float(np.interp(x_probe, bx_a[ord_b], blo_a[ord_b]))
                        hi_i = float(np.interp(x_probe, bx_a[ord_b], bhi_a[ord_b]))
                        if lo_i <= bv <= hi_i:
                            min_d = 0.0
                        else:
                            min_d = min(min_d, abs(bv - lo_i), abs(bv - hi_i))
                return min_d

            left_clear = _min_clearance_at_x(0.03)
            right_clear = _min_clearance_at_x(0.97)
            use_left = left_clear > right_clear + 0.02
            if use_left:
                base_x, base_ha = 0.03, "left"
                if bv - 0.04 < 0.32:
                    base_y, base_va = min(0.96, bv + 0.035), "bottom"
                else:
                    base_y, base_va = max(0.05, bv - 0.04), "top"
            else:
                base_x, base_ha = 0.97, "right"
                if bv < 0.12:
                    base_y, base_va = min(0.96, bv + 0.035), "bottom"
                else:
                    base_y, base_va = max(0.05, bv - 0.04), "top"

            ax.text(
                base_x,
                base_y,
                f"Baseline = {bv:.2f}",
                ha=base_ha,
                va=base_va,
                fontsize=7.5,
                color=muted,
                bbox={"boxstyle": "round,pad=0.14", "fc": theme["bg"], "ec": "none", "alpha": 0.85},
                zorder=4,
            )

    ax.set_xlim(-0.02, 1.02)
    ax.set_ylim(-0.02, 1.03)
    ax.set_xticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_yticks([0.0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax.set_aspect("equal", adjustable="box")
    ax.set_axisbelow(True)
    ax.grid(True, linestyle="--", linewidth=0.55, alpha=0.22)

    default_xlabel = "False Positive Rate (1 − Specificity)" if kind == "roc" else "Recall (Sensitivity)"
    default_ylabel = "True Positive Rate (Sensitivity)" if kind == "roc" else "Precision (PPV)"
    ax.set_xlabel(sanitize_mpl_text(panel.get("xlabel") or default_xlabel), fontsize=9.6, labelpad=6)
    ax.set_ylabel(sanitize_mpl_text(panel.get("ylabel") or default_ylabel), fontsize=9.6, labelpad=6)
    if panel.get("title"):
        ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=10, loc="left")

    leg_title = "AUC (95% CI)" if kind == "roc" else "AP (95% CI)"
    default_loc = "lower right" if kind == "roc" else "lower left"
    user_loc = panel.get("legend_loc")
    leg_kwargs: dict[str, Any] = {
        "title": leg_title,
        "fontsize": 7.3,
        "title_fontsize": 7.5,
        "frameon": True,
        "facecolor": theme["bg"],
        "edgecolor": theme["semantic"]["border_subtle"],
        "framealpha": 0.88,
        "loc": user_loc or default_loc,
        "handlelength": 1.4,
        "handletextpad": 0.45,
        "labelspacing": 0.35,
        "borderpad": 0.35,
    }
    if not user_loc:
        leg_kwargs["bbox_to_anchor"] = (0.985, 0.025) if kind == "roc" else (0.025, 0.025)
    leg = ax.legend(**leg_kwargs)
    if leg is not None and leg.get_frame() is not None:
        leg.get_frame().set_linewidth(0.5)

    return {
        "stats": {
            "type": kind,
            "models": model_stats,
            "prevalence": float(np.mean(prevalences)) if prevalences else None,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_confusion_matrix(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制出版级多分类混淆矩阵（单色学术色阶 + WCAG 自动反色双行标注 + 边际 Recall/Precision 汇总格）。"""
    import matplotlib.pyplot as plt
    from matplotlib.patches import Rectangle

    if panel.get("matrix") is not None:
        metrics = stats_engine.compute_confusion_metrics(panel["matrix"], labels=panel.get("labels"))
    elif panel.get("y_true") is not None and panel.get("y_pred") is not None:
        metrics = stats_engine.compute_confusion_metrics(
            panel["y_true"],
            panel["y_pred"],
            labels=panel.get("labels"),
        )
    else:
        raise ValueError("confusion_matrix 需要 matrix 或 y_true + y_pred")

    mat = np.asarray(metrics["matrix"], dtype=int)
    norm_mat = np.asarray(metrics["normalized"], dtype=float)
    labels = metrics["labels"]
    k = len(labels)

    normalize = str(panel.get("normalize", "row")).lower().strip()
    show_marginals = bool(panel.get("show_marginals", True))
    show_metrics = bool(panel.get("show_metrics", True))
    cmap_name = panel.get("cmap")
    cmap = plt.get_cmap(cmap_name) if cmap_name else _build_monochrome_cmap(colors[0], "#FFFFFF")

    max_count = max(1, int(np.max(mat)))
    fs_pct = 9.0 if k <= 5 else (8.0 if k <= 7 else 7.0)
    fs_cnt = 7.4 if k <= 5 else 6.6

    # 主矩阵单元格
    for r in range(k):
        for c_idx in range(k):
            v_norm = float(norm_mat[r, c_idx]) if normalize == "row" else float(mat[r, c_idx] / max_count)
            v_norm = min(1.0, max(0.0, v_norm))
            rgba = cmap(v_norm)
            rgb255 = (
                int(round(rgba[0] * 255)),
                int(round(rgba[1] * 255)),
                int(round(rgba[2] * 255)),
            )
            txt_color = _best_text_color(rgb255)
            rect = Rectangle(
                (c_idx, r),
                1.0,
                1.0,
                facecolor=rgba,
                edgecolor="#FFFFFF",
                linewidth=1.5,
                zorder=2,
            )
            ax.add_patch(rect)
            ax.text(
                c_idx + 0.5,
                r + 0.40,
                f"{norm_mat[r, c_idx] * 100.0:.1f}%",
                ha="center",
                va="center",
                fontsize=fs_pct,
                fontweight="bold",
                color=txt_color,
                zorder=4,
            )
            ax.text(
                c_idx + 0.5,
                r + 0.68,
                f"n={int(mat[r, c_idx])}",
                ha="center",
                va="center",
                fontsize=fs_cnt,
                color=txt_color,
                alpha=0.88,
                zorder=4,
            )

    gap = 0.14
    marg_w = 0.86
    marg_h = 0.78
    if show_marginals:
        marg_bg = theme["surfaces"]["surface_3"]
        acc_bg = theme["accent_scale"]["100"]
        marg_txt = _best_text_color(palette._parse_hex(marg_bg))
        acc_txt = _best_text_color(palette._parse_hex(acc_bg))

        # 右侧 Recall 列
        for r in range(k):
            rec_pct = metrics["per_class"][r]["recall"] * 100.0
            ax.add_patch(
                Rectangle(
                    (k + gap, r),
                    marg_w,
                    1.0,
                    facecolor=marg_bg,
                    edgecolor="#FFFFFF",
                    linewidth=1.5,
                    zorder=2,
                )
            )
            ax.text(
                k + gap + marg_w / 2.0,
                r + 0.5,
                f"{rec_pct:.1f}%",
                ha="center",
                va="center",
                fontsize=fs_pct - 0.5,
                fontweight="bold",
                color=marg_txt,
                zorder=4,
            )

        # 底部 Precision 行
        for c_idx in range(k):
            prec_pct = metrics["per_class"][c_idx]["precision"] * 100.0
            ax.add_patch(
                Rectangle(
                    (c_idx, k + gap),
                    1.0,
                    marg_h,
                    facecolor=marg_bg,
                    edgecolor="#FFFFFF",
                    linewidth=1.5,
                    zorder=2,
                )
            )
            ax.text(
                c_idx + 0.5,
                k + gap + marg_h / 2.0,
                f"{prec_pct:.1f}%",
                ha="center",
                va="center",
                fontsize=fs_pct - 0.5,
                fontweight="bold",
                color=marg_txt,
                zorder=4,
            )

        # 右下角总体 Acc 格
        ax.add_patch(
            Rectangle(
                (k + gap, k + gap),
                marg_w,
                marg_h,
                facecolor=acc_bg,
                edgecolor="#FFFFFF",
                linewidth=1.5,
                zorder=2,
            )
        )
        ax.text(
            k + gap + marg_w / 2.0,
            k + gap + marg_h * 0.38,
            f"{metrics['accuracy'] * 100.0:.1f}%",
            ha="center",
            va="center",
            fontsize=fs_pct - 0.4,
            fontweight="bold",
            color=acc_txt,
            zorder=4,
        )
        ax.text(
            k + gap + marg_w / 2.0,
            k + gap + marg_h * 0.72,
            "Acc",
            ha="center",
            va="center",
            fontsize=fs_cnt - 0.2,
            color=acc_txt,
            alpha=0.86,
            zorder=4,
        )

        ax.set_xlim(-0.04, k + gap + marg_w + 0.04)
        ax.set_ylim(k + gap + marg_h + 0.04, -0.04)
        ax.set_xticks([c_idx + 0.5 for c_idx in range(k)] + [k + gap + marg_w / 2.0])
        ax.set_xticklabels(labels + ["Recall"], fontsize=8.8)
        ax.set_yticks([r + 0.5 for r in range(k)] + [k + gap + marg_h / 2.0])
        ax.set_yticklabels(labels + ["Precision"], fontsize=8.8)
    else:
        ax.set_xlim(-0.04, k + 0.04)
        ax.set_ylim(k + 0.04, -0.04)
        ax.set_xticks([c_idx + 0.5 for c_idx in range(k)])
        ax.set_xticklabels(labels, fontsize=8.8)
        ax.set_yticks([r + 0.5 for r in range(k)])
        ax.set_yticklabels(labels, fontsize=8.8)

    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.tick_params(length=0)
    ax.set_aspect("equal", adjustable="box")

    is_zh_cm = _has_cjk(labels)
    default_cm_xlabel = "预测类别 (Predicted)" if is_zh_cm else "Predicted Label"
    default_cm_ylabel = "真实类别 (True)" if is_zh_cm else "True Label"
    ax.set_xlabel(sanitize_mpl_text(panel.get("xlabel") or default_cm_xlabel), fontsize=9.6, labelpad=6)
    ax.set_ylabel(sanitize_mpl_text(panel.get("ylabel") or default_cm_ylabel), fontsize=9.6, labelpad=6)

    if show_metrics:
        summary_line = (
            f"Acc = {metrics['accuracy'] * 100.0:.1f}%  |  "
            f"Macro-F1 = {metrics['macro_f1']:.3f}  |  "
            f"κ = {metrics['cohen_kappa']:.3f}  (N = {metrics['total']})"
        )
        ax.text(
            0.0,
            1.015,
            summary_line,
            transform=ax.transAxes,
            ha="left",
            va="bottom",
            fontsize=8.2,
            color=theme["semantic"]["text_secondary"],
        )

    if panel.get("title"):
        ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=18 if show_metrics else 10, loc="left")

    return {
        "stats": metrics,
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_forest(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制出版级 Meta 分析 / 回归系数三栏森林图（左侧研究/亚组、中部效应量与菱形汇总、右侧对齐数值表）。"""
    from matplotlib.patches import Polygon, Rectangle

    raw_items = list(panel.get("items") or [])
    if not raw_items:
        raise ValueError("forest 图表需要非空的 items 列表")

    measure = str(panel.get("measure") or "OR")
    default_log = measure.upper() in ("OR", "HR", "RR", "IRR")
    log_scale = bool(panel.get("log_scale", default_log))
    null_value = float(panel.get("null_value", 1.0 if log_scale else 0.0))
    favor_labels = panel.get("favor_labels") or ["Favors Control", "Favors Treatment"]

    # 组织行结构：支持亚组自动分组与底部总合并效应
    summary_spec = panel.get("summary")
    regular_items: list[dict[str, Any]] = []
    inline_summaries: list[dict[str, Any]] = []
    for it in raw_items:
        if it.get("is_summary"):
            inline_summaries.append(dict(it))
        else:
            regular_items.append(dict(it))

    has_subgroups = any(it.get("subgroup") for it in regular_items)
    rows: list[dict[str, Any]] = []
    if has_subgroups:
        sub_order: list[str] = []
        sub_map: dict[str, list[dict[str, Any]]] = {}
        for it in regular_items:
            sg = str(it.get("subgroup") or "Other")
            if sg not in sub_map:
                sub_order.append(sg)
                sub_map[sg] = []
            sub_map[sg].append(it)
        for sg in sub_order:
            rows.append({"row_type": "subgroup", "label": sg})
            for it in sub_map[sg]:
                rows.append({"row_type": "study", **it})
    else:
        for it in regular_items:
            rows.append({"row_type": "study", **it})

    summary_item: dict[str, Any] | None = None
    if summary_spec is not None:
        summary_item = dict(summary_spec)
        summary_item.setdefault("label", "Overall")
        summary_item["is_summary"] = True
        rows.append({"row_type": "summary", **summary_item})
    elif inline_summaries:
        for s_it in inline_summaries:
            rows.append({"row_type": "summary", **s_it})
        summary_item = inline_summaries[-1]

    # 校验并收集效应量范围
    data_rows = [r for r in rows if r["row_type"] in ("study", "summary")]
    if not data_rows:
        raise ValueError("forest 图表至少需要 1 条包含 estimate/ci_low/ci_high 的效应量记录")

    def _to_space(v: float) -> float:
        fv = float(v)
        if log_scale:
            if fv <= 0.0:
                raise ValueError(f"对数刻度森林图要求所有效应量与 CI 为正数，收到：{fv}")
            return math.log(fv)
        return fv

    t_vals = [_to_space(null_value)]
    weights: list[float] = []
    for r in data_rows:
        t_vals.extend([_to_space(r["ci_low"]), _to_space(r["estimate"]), _to_space(r["ci_high"])])
        if r["row_type"] == "study":
            weights.append(float(r.get("weight", 1.0)))

    t_min_raw, t_max_raw = min(t_vals), max(t_vals)
    t_span = max(t_max_raw - t_min_raw, 0.25)
    if log_scale:
        raw_lo = math.exp(t_min_raw)
        raw_hi = math.exp(t_max_raw)
        lo_val = math.exp(t_min_raw - t_span * 0.10)
        hi_val = math.exp(t_max_raw + t_span * 0.10)
        # 当数据整体偏左（hi < 1.35）时自动展宽右侧上限，避免 1.0 无效线挤到最右边角
        if abs(null_value - 1.0) < 1e-9 and raw_hi < 1.35:
            hi_val = max(hi_val, 1.50)
            if raw_lo >= 0.36:
                lo_val = min(lo_val, 0.35)
        t_lo = math.log(lo_val)
        t_hi = math.log(hi_val)
        ticks = _nice_log_ticks(lo_val, hi_val, null_value=null_value)
    else:
        t_lo = t_min_raw - t_span * 0.12
        t_hi = t_max_raw + t_span * 0.12
        ticks = [round(float(v), 2) for v in np.linspace(t_lo + 0.05 * t_span, t_hi - 0.05 * t_span, 5)]

    # 精确三栏水平分区（[0, 1] 归一化坐标系）
    x_label = 0.005
    plot_x0 = 0.34
    plot_x1 = 0.66
    x_ci_col = 0.805
    x_p_col = 0.995

    def _map_x(val: float) -> float:
        tv = _to_space(val)
        return plot_x0 + (tv - t_lo) / (t_hi - t_lo) * (plot_x1 - plot_x0)

    n_rows = len(rows)
    header_y = float(n_rows) + 0.55
    axis_y = -0.55

    ax.set_xlim(0.0, 1.0)
    ax.set_ylim(-1.65, header_y + 0.72)
    for sp in ax.spines.values():
        sp.set_visible(False)
    ax.set_xticks([])
    ax.set_yticks([])

    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]
    border_col = theme["semantic"]["border_strong"]
    zebra_bg = theme["surfaces"]["surface_3"]

    # 三线表顶线与表头下线
    ax.plot([0.0, 1.0], [header_y + 0.42, header_y + 0.42], color=ink, linewidth=1.2, zorder=3)
    ax.plot([0.0, 1.0], [header_y - 0.38, header_y - 0.38], color=ink, linewidth=0.85, zorder=3)

    is_zh_forest = _has_cjk([str(r.get("label", "")) for r in rows] + [str(panel.get("title", ""))])
    hdr_left = "研究 / 亚组" if is_zh_forest else "Study / Subgroup"
    hdr_mid = "效应量森林图" if is_zh_forest else "Effect Size"
    hdr_ci = f"{measure} (95% CI)"
    hdr_p = "P 值" if is_zh_forest else "$P$ value"

    ax.text(x_label, header_y, hdr_left, ha="left", va="center", fontsize=8.8, fontweight="bold", color=ink)
    ax.text((plot_x0 + plot_x1) / 2.0, header_y, hdr_mid, ha="center", va="center", fontsize=8.8, fontweight="bold", color=ink)
    ax.text(x_ci_col, header_y, hdr_ci, ha="center", va="center", fontsize=8.6, fontweight="bold", color=ink)
    ax.text(x_p_col, header_y, hdr_p, ha="right", va="center", fontsize=8.6, fontweight="bold", color=ink)

    # 无效线（Null vertical line）
    x_null = _map_x(null_value)
    ax.plot([x_null, x_null], [axis_y, header_y - 0.38], linestyle="--", linewidth=0.95, color=sec, alpha=0.75, zorder=1)

    w_min = min(weights) if weights else 1.0
    w_max = max(weights) if weights else 1.0
    w_span = max(w_max - w_min, 1e-9)

    for idx_r, r in enumerate(rows):
        y = float(n_rows - 1 - idx_r)
        rtype = r["row_type"]

        if rtype == "subgroup":
            ax.add_patch(
                Rectangle((0.0, y - 0.44), 1.0, 0.88, facecolor=zebra_bg, edgecolor="none", alpha=0.65, zorder=0)
            )
            ax.text(x_label, y, sanitize_mpl_text(r["label"]), ha="left", va="center", fontsize=8.6, fontweight="bold", color=ink, zorder=4)
            continue

        est = float(r["estimate"])
        lo = float(r["ci_low"])
        hi = float(r["ci_high"])
        x_est = _map_x(est)
        x_lo = _map_x(lo)
        x_hi = _map_x(hi)
        ci_text = f"{est:.2f} ({lo:.2f}–{hi:.2f})"
        p_text = _format_p_compact(r.get("p_value"))

        if rtype == "summary":
            ax.plot([0.0, 1.0], [y + 0.48, y + 0.48], color=border_col, linewidth=0.8, zorder=2)
            ax.text(x_label, y, sanitize_mpl_text(r.get("label", "Overall")), ha="left", va="center", fontsize=8.8, fontweight="bold", color=ink, zorder=4)
            diamond_pts = [(x_lo, y), (x_est, y + 0.28), (x_hi, y), (x_est, y - 0.28)]
            ax.add_patch(
                Polygon(
                    diamond_pts,
                    closed=True,
                    facecolor=theme["accent_scale"]["700"],
                    edgecolor=ink,
                    linewidth=0.8,
                    zorder=5,
                )
            )
            ax.text(x_ci_col, y, ci_text, ha="center", va="center", fontsize=8.2, fontweight="bold", color=ink, family="monospace", zorder=4)
            ax.text(x_p_col, y, p_text, ha="right", va="center", fontsize=8.2, fontweight="bold", color=ink, family="monospace", zorder=4)
        else:
            indent = "  " if has_subgroups else ""
            lbl_str = f"{indent}{sanitize_mpl_text(r.get('label', ''))}"
            if r.get("n") is not None:
                lbl_str = f"{lbl_str} (n={int(r['n'])})"
            ax.text(x_label, y, lbl_str, ha="left", va="center", fontsize=8.3, color=ink, zorder=4)
            ax.plot([x_lo, x_hi], [y, y], color=ink, linewidth=1.25, zorder=3)
            # 须线端帽
            ax.plot([x_lo, x_lo], [y - 0.10, y + 0.10], color=ink, linewidth=0.9, zorder=3)
            ax.plot([x_hi, x_hi], [y - 0.10, y + 0.10], color=ink, linewidth=0.9, zorder=3)
            w_val = float(r.get("weight", 1.0))
            w_norm = (w_val - w_min) / w_span if w_max > w_min else 0.5
            sq_size = 24.0 + w_norm * 54.0
            ax.scatter(
                [x_est],
                [y],
                marker="s",
                s=sq_size,
                color=colors[0],
                edgecolor=theme["bg"],
                linewidths=0.65,
                zorder=4,
            )
            ax.text(x_ci_col, y, ci_text, ha="center", va="center", fontsize=8.0, color=ink, family="monospace", zorder=4)
            ax.text(x_p_col, y, p_text, ha="right", va="center", fontsize=8.0, color=sec, family="monospace", zorder=4)

    # 底线与中部效应量刻度轴
    ax.plot([0.0, 1.0], [axis_y, axis_y], color=ink, linewidth=0.95, zorder=3)
    tick_labels: list[str] = []
    for tv in ticks:
        tx = _map_x(tv)
        ax.plot([tx, tx], [axis_y, axis_y - 0.14], color=ink, linewidth=0.85, zorder=3)
        lbl_t = _format_forest_tick(tv, log_scale)
        tick_labels.append(lbl_t)
        ax.text(tx, axis_y - 0.26, lbl_t, ha="center", va="top", fontsize=7.8, color=sec)

    # 底部方向提示严格锚定在中部图形区 [plot_x0, plot_x1] 内，绝不越界
    if len(favor_labels) >= 2:
        ax.text(
            plot_x0,
            axis_y - 0.78,
            f"← {sanitize_mpl_text(favor_labels[0])}",
            ha="left",
            va="top",
            fontsize=7.4,
            color=sec,
        )
        ax.text(
            plot_x1,
            axis_y - 0.78,
            f"{sanitize_mpl_text(favor_labels[1])} →",
            ha="right",
            va="top",
            fontsize=7.4,
            color=sec,
        )

    if panel.get("title"):
        ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=10, loc="left")

    return {
        "stats": {
            "measure": measure,
            "log_scale": log_scale,
            "null_value": null_value,
            "n_items": len(regular_items),
            "summary": summary_item,
            "x_ticks": [float(tv) for tv in ticks],
            "x_tick_labels": tick_labels,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _count_box_overlaps(
    centers: np.ndarray,
    sizes: np.ndarray,
    pad: float = 0.004,
) -> int:
    """统计 AABB 矩形框两两重叠对数。"""
    n = centers.shape[0]
    overlaps = 0
    for i in range(n):
        for j in range(i + 1, n):
            dx = abs(float(centers[i, 0] - centers[j, 0]))
            dy = abs(float(centers[i, 1] - centers[j, 1]))
            need_x = (float(sizes[i, 0] + sizes[j, 0]) * 0.5) + pad
            need_y = (float(sizes[i, 1] + sizes[j, 1]) * 0.5) + pad
            if dx < need_x and dy < need_y:
                overlaps += 1
    return overlaps


def _resolve_label_collisions(
    anchors_norm: np.ndarray,
    sizes_norm: np.ndarray,
    *,
    n_iter: int = 120,
    obstacle_points_norm: np.ndarray | None = None,
) -> tuple[np.ndarray, int, int]:
    """纯 NumPy 迭代斥力标签避碰器（AABB 矩形排斥 + 全显著散点硬排斥 + 轻弹簧锚定 + 画布边界夹紧）。"""
    n = anchors_norm.shape[0]
    if n == 0:
        return anchors_norm.copy(), 0, 0

    pts_obs = obstacle_points_norm if (obstacle_points_norm is not None and obstacle_points_norm.size > 0) else anchors_norm
    n_obs = pts_obs.shape[0]

    pos = anchors_norm.copy()
    # 初始径向退避：沿各自外侧空旷区拉开足够距离，避免紧贴散点簇
    min_r = 0.075
    for i in range(n):
        dir_x = 1.0 if anchors_norm[i, 0] >= 0.5 else -1.0
        dx_init = dir_x * max(0.085, float(sizes_norm[i, 0]) * 0.65 + 0.036)
        dy_init = max(0.032, float(sizes_norm[i, 1]) * 0.45 + 0.014)
        r_init = math.hypot(dx_init, dy_init)
        if r_init < min_r:
            scale = min_r / max(r_init, 1e-9)
            dx_init *= scale
            dy_init *= scale
        pos[i, 0] = anchors_norm[i, 0] + dx_init
        pos[i, 1] = anchors_norm[i, 1] + dy_init

    # 边界夹紧函数（顶部留出 Up/Down 统计徽标空带）
    def _clamp(p: np.ndarray) -> None:
        for i in range(n):
            hx = sizes_norm[i, 0] * 0.5 + 0.014
            hy = sizes_norm[i, 1] * 0.5 + 0.018
            p[i, 0] = min(1.0 - hx, max(hx, float(p[i, 0])))
            p[i, 1] = min(0.89 - hy, max(hy, float(p[i, 1])))

    def _point_hits_box(px: float, py: float, bw: float, bh: float, pad_x: float = 0.024, pad_y: float = 0.028) -> bool:
        need_x = bw * 0.5 + pad_x
        need_y = bh * 0.5 + pad_y
        dx_a = np.abs(px - pts_obs[:, 0])
        dy_a = np.abs(py - pts_obs[:, 1])
        return bool(np.any((dx_a < need_x) & (dy_a < need_y)))

    _clamp(pos)
    initial_overlaps = _count_box_overlaps(pos, sizes_norm)

    # 确定性微小扇形破对称，防止完全同坐标点卡死在角落
    if n > 1:
        order_idx = np.argsort(anchors_norm[:, 1])
        for rank, idx in enumerate(order_idx.tolist()):
            angle = (rank / float(n)) * 2.0 * math.pi
            pos[idx, 0] += 0.010 * math.cos(angle)
            pos[idx, 1] += 0.010 * math.sin(angle)
        _clamp(pos)

    pad = 0.012
    pt_pad_x = 0.025
    pt_pad_y = 0.030
    for step in range(n_iter):
        disp = np.zeros_like(pos)
        box_hit = np.zeros(n, dtype=bool)
        pt_hit = np.zeros(n, dtype=bool)
        # 1. 标签框两两 AABB 排斥
        for i in range(n):
            for j in range(i + 1, n):
                dx = float(pos[i, 0] - pos[j, 0])
                dy = float(pos[i, 1] - pos[j, 1])
                need_x = (float(sizes_norm[i, 0] + sizes_norm[j, 0]) * 0.5) + pad
                need_y = (float(sizes_norm[i, 1] + sizes_norm[j, 1]) * 0.5) + pad
                ox = need_x - abs(dx)
                oy = need_y - abs(dy)
                if ox > 0.0 and oy > 0.0:
                    box_hit[i] = True
                    box_hit[j] = True
                    sx = 1.0 if dx > 1e-9 else (-1.0 if dx < -1e-9 else (1.0 if i % 2 == 0 else -1.0))
                    sy = 1.0 if dy > 1e-9 else (-1.0 if dy < -1e-9 else (1.0 if (i + j) % 2 == 0 else -1.0))
                    if oy <= ox:
                        push_y = oy * 0.62
                        push_x = ox * 0.22
                    else:
                        push_x = ox * 0.62
                        push_y = oy * 0.22
                    disp[i, 0] += sx * push_x
                    disp[j, 0] -= sx * push_x
                    disp[i, 1] += sy * push_y
                    disp[j, 1] -= sy * push_y

        # 2. 显著散点全程强制排斥（杜绝标注框压死自身或邻居散点）
        for i in range(n):
            out_dir = 1.0 if anchors_norm[i, 0] >= 0.5 else -1.0
            need_x = float(sizes_norm[i, 0]) * 0.5 + pt_pad_x
            need_y = float(sizes_norm[i, 1]) * 0.5 + pt_pad_y
            for j in range(n_obs):
                dx = float(pos[i, 0] - pts_obs[j, 0])
                dy = float(pos[i, 1] - pts_obs[j, 1])
                if abs(dx) < need_x and abs(dy) < need_y:
                    pt_hit[i] = True
                    ox = need_x - abs(dx)
                    oy = need_y - abs(dy)
                    # 优先沿该点所属象限的外侧空旷走廊水平推开，其次纵向微避
                    sx = out_dir if abs(dx) < 0.015 else (1.0 if dx > 0.0 else -1.0)
                    sy = 1.0 if dy >= 0.0 else -1.0
                    disp[i, 0] += sx * max(ox * 0.68, 0.016)
                    disp[i, 1] += sy * oy * 0.28

        # 若标签贴近边界且仍在碰撞，施加向画布内部空旷区的辅助推力
        for i in range(n):
            if box_hit[i] or pt_hit[i]:
                hx = sizes_norm[i, 0] * 0.5 + 0.02
                hy = sizes_norm[i, 1] * 0.5 + 0.025
                if pos[i, 0] > 1.0 - hx - 0.015:
                    disp[i, 0] -= 0.024
                elif pos[i, 0] < hx + 0.015:
                    disp[i, 0] += 0.024
                if pos[i, 1] > 0.89 - hy - 0.015:
                    disp[i, 1] -= 0.024
                elif pos[i, 1] < hy + 0.015:
                    disp[i, 1] += 0.024

        # 3. 适度弹性回拉约束（仅在无碰撞且回拉后不会触碰任何显著散点时生效）
        tether_base = 0.014 if step < n_iter * 0.45 else (0.006 if step < n_iter - 30 else 0.0)
        if tether_base > 0.0:
            for i in range(n):
                if not box_hit[i] and not pt_hit[i]:
                    vec = anchors_norm[i] - pos[i]
                    dist = float(np.hypot(vec[0], vec[1]))
                    pull_k = tether_base * (2.2 if dist > 0.22 else 1.0)
                    if dist > min_r:
                        cand_x = float(pos[i, 0] + vec[0] * pull_k)
                        cand_y = float(pos[i, 1] + vec[1] * pull_k)
                        if not _point_hits_box(cand_x, cand_y, float(sizes_norm[i, 0]), float(sizes_norm[i, 1])):
                            disp[i] += vec * pull_k

        # 步长限幅以保稳定收敛
        max_step = 0.068 * (1.0 - 0.30 * (step / max(1, n_iter)))
        disp = np.clip(disp, -max_step, max_step)
        pos = pos + disp
        _clamp(pos)

        if step >= 30 and not np.any(box_hit) and not np.any(pt_hit):
            dists = np.hypot(pos[:, 0] - anchors_norm[:, 0], pos[:, 1] - anchors_norm[:, 1])
            if float(np.max(dists)) <= 0.25:
                break

    final_overlaps = _count_box_overlaps(pos, sizes_norm)
    return pos, initial_overlaps, final_overlaps


def _draw_volcano(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制出版级组学/特征筛选火山图（三色语义分区 + 纯 NumPy 迭代斥力标签避碰）。"""
    points = panel.get("points")
    if points is not None:
        labels_all = [str(p.get("label", "")) for p in points]
        fc_arr = np.asarray([float(p["log2fc"]) for p in points], dtype=float)
        p_arr = np.asarray([float(p["pvalue"]) for p in points], dtype=float)
    elif panel.get("log2fc") is not None and panel.get("pvalues") is not None:
        fc_arr = np.asarray(panel["log2fc"], dtype=float)
        p_arr = np.asarray(panel["pvalues"], dtype=float)
        raw_lbls = panel.get("labels")
        labels_all = [str(v) for v in raw_lbls] if raw_lbls is not None else [f"F{i + 1}" for i in range(fc_arr.size)]
    else:
        raise ValueError("volcano 图表需要 points 或 log2fc + pvalues")

    if fc_arr.size != p_arr.size or fc_arr.size == 0:
        raise ValueError("volcano 图表 log2fc 与 pvalues 须非空且等长")

    finite = np.isfinite(fc_arr) & np.isfinite(p_arr)
    fc_arr = fc_arr[finite]
    p_arr = p_arr[finite]
    labels_all = [lb for lb, ok in zip(labels_all, finite.tolist()) if ok]

    fc_thresh = float(panel.get("fc_thresh", 1.0))
    p_thresh = float(panel.get("p_thresh", 0.05))
    top_n = int(panel.get("top_n", 10))
    highlight_set = {str(x) for x in (panel.get("highlight_labels") or [])}

    y_arr = -np.log10(np.clip(p_arr, 1e-300, 1.0))
    y_thresh = -math.log10(max(p_thresh, 1e-300))

    up_mask = (fc_arr >= fc_thresh) & (p_arr <= p_thresh)
    down_mask = (fc_arr <= -fc_thresh) & (p_arr <= p_thresh)
    ns_mask = ~(up_mask | down_mask)

    up_color = colors[1] if len(colors) > 1 else "#C05621"
    down_color = colors[0] if len(colors) > 0 else "#1F4E79"
    ns_color = "#969C9E"

    ax.scatter(fc_arr[ns_mask], y_arr[ns_mask], color=ns_color, s=15, alpha=0.42, edgecolors="none", zorder=2)
    ax.scatter(
        fc_arr[down_mask],
        y_arr[down_mask],
        color=down_color,
        s=26,
        alpha=0.84,
        edgecolors=theme["bg"],
        linewidths=0.45,
        zorder=3,
    )
    ax.scatter(
        fc_arr[up_mask],
        y_arr[up_mask],
        color=up_color,
        s=26,
        alpha=0.84,
        edgecolors=theme["bg"],
        linewidths=0.45,
        zorder=3,
    )

    muted = theme["semantic"]["text_muted"]
    ax.axhline(y_thresh, linestyle="--", linewidth=0.9, color=muted, alpha=0.72, zorder=1)
    ax.axvline(fc_thresh, linestyle="--", linewidth=0.9, color=muted, alpha=0.72, zorder=1)
    ax.axvline(-fc_thresh, linestyle="--", linewidth=0.9, color=muted, alpha=0.72, zorder=1)

    max_abs_x = max(float(np.max(np.abs(fc_arr))), fc_thresh * 1.4, 1.0)
    x_lim = max_abs_x * 1.18
    y_max = max(float(np.max(y_arr)), y_thresh * 1.35, 1.0)
    y_lim_hi = y_max * 1.22
    ax.set_xlim(-x_lim, x_lim)
    ax.set_ylim(-y_max * 0.03, y_lim_hi)

    # 选出 Top-K 显著点与显式高亮列表
    selected_indices: list[int] = []
    if highlight_set:
        for idx_p, lb in enumerate(labels_all):
            if lb in highlight_set and idx_p not in selected_indices:
                selected_indices.append(idx_p)

    sig_indices = np.where(up_mask | down_mask)[0]
    if sig_indices.size > 0 and top_n > 0:
        priority = y_arr[sig_indices] * (1.0 + 0.15 * np.abs(fc_arr[sig_indices]))
        order_sig = sig_indices[np.argsort(-priority)]
        for idx_p in order_sig.tolist():
            if len(selected_indices) >= max(top_n, len(highlight_set)):
                break
            if idx_p not in selected_indices and labels_all[idx_p]:
                selected_indices.append(idx_p)

    # 在归一化 [0, 1] 空间运行纯 NumPy 迭代斥力避碰
    x_lo_a, x_hi_a = ax.get_xlim()
    y_lo_a, y_hi_a = ax.get_ylim()
    x_span = max(x_hi_a - x_lo_a, 1e-6)
    y_span = max(y_hi_a - y_lo_a, 1e-6)

    labeled_names: list[str] = []
    label_boxes_meta: list[dict[str, Any]] = []
    initial_overlaps = 0
    final_overlaps = 0

    if selected_indices:
        anchors_norm = np.array(
            [[(fc_arr[i] - x_lo_a) / x_span, (y_arr[i] - y_lo_a) / y_span] for i in selected_indices],
            dtype=float,
        )
        sizes_norm = np.array(
            [[max(0.068, 0.0145 * len(labels_all[i]) + 0.022), 0.048] for i in selected_indices],
            dtype=float,
        )
        sig_obs_indices = np.unique(np.concatenate([sig_indices, np.array(selected_indices, dtype=int)]))
        obstacle_points_norm = np.array(
            [[(fc_arr[i] - x_lo_a) / x_span, (y_arr[i] - y_lo_a) / y_span] for i in sig_obs_indices.tolist()],
            dtype=float,
        )
        placed_norm, initial_overlaps, final_overlaps = _resolve_label_collisions(
            anchors_norm,
            sizes_norm,
            n_iter=120,
            obstacle_points_norm=obstacle_points_norm,
        )
        for k_idx, idx_p in enumerate(selected_indices):
            lb = labels_all[idx_p]
            labeled_names.append(lb)
            tx = x_lo_a + float(placed_norm[k_idx, 0]) * x_span
            ty = y_lo_a + float(placed_norm[k_idx, 1]) * y_span
            pt_color = up_color if up_mask[idx_p] else (down_color if down_mask[idx_p] else theme["ink"])
            ax.annotate(
                lb,
                xy=(float(fc_arr[idx_p]), float(y_arr[idx_p])),
                xytext=(tx, ty),
                ha="center",
                va="center",
                fontsize=7.6,
                fontweight="bold",
                color=theme["ink"],
                bbox={
                    "boxstyle": "round,pad=0.16",
                    "facecolor": theme["bg"],
                    "edgecolor": pt_color,
                    "linewidth": 0.65,
                    "alpha": 0.90,
                },
                arrowprops={
                    "arrowstyle": "-",
                    "linewidth": 0.72,
                    "color": theme["semantic"]["text_secondary"],
                    "shrinkA": 2,
                    "shrinkB": 6,
                },
                zorder=6,
            )
            label_boxes_meta.append({
                "label": lb,
                "x_norm": float(placed_norm[k_idx, 0]),
                "y_norm": float(placed_norm[k_idx, 1]),
                "w_norm": float(sizes_norm[k_idx, 0]),
                "h_norm": float(sizes_norm[k_idx, 1]),
            })

    up_count = int(np.sum(up_mask))
    down_count = int(np.sum(down_mask))
    ns_count = int(np.sum(ns_mask))

    # 右上/左上统计徽标
    ax.text(
        0.98,
        0.965,
        f"Up: {up_count}",
        transform=ax.transAxes,
        ha="right",
        va="top",
        fontsize=8.3,
        fontweight="bold",
        color=up_color,
        bbox={"boxstyle": "round,pad=0.22", "fc": theme["bg"], "ec": up_color, "lw": 0.8, "alpha": 0.92},
        zorder=7,
    )
    ax.text(
        0.02,
        0.965,
        f"Down: {down_count}",
        transform=ax.transAxes,
        ha="left",
        va="top",
        fontsize=8.3,
        fontweight="bold",
        color=down_color,
        bbox={"boxstyle": "round,pad=0.22", "fc": theme["bg"], "ec": down_color, "lw": 0.8, "alpha": 0.92},
        zorder=7,
    )

    ax.set_axisbelow(True)
    ax.grid(True, linestyle="--", linewidth=0.55, alpha=0.20)
    ax.set_xlabel(sanitize_mpl_text(panel.get("xlabel") or r"$\log_2(\mathrm{Fold\ Change})$"), fontsize=9.6, labelpad=6)
    ax.set_ylabel(sanitize_mpl_text(panel.get("ylabel") or r"$-\log_{10}(P\ \mathrm{value})$"), fontsize=9.6, labelpad=6)
    if panel.get("title"):
        ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=10, loc="left")

    return {
        "stats": {
            "total": int(fc_arr.size),
            "up_count": up_count,
            "down_count": down_count,
            "ns_count": ns_count,
            "labeled": labeled_names,
            "fc_thresh": fc_thresh,
            "p_thresh": p_thresh,
            "initial_overlaps": int(initial_overlaps),
            "final_overlaps": int(final_overlaps),
            "label_boxes": label_boxes_meta,
        },
        "brackets": [],
        "diagram_nodes": None,
    }


def _draw_paired(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """绘制出版级配对前后对比图（支持 slope 斜率图与 dumbbell 哑铃图 + 自动配对检验）。"""
    before_raw = panel.get("before")
    after_raw = panel.get("after")
    if before_raw is None or after_raw is None:
        raise ValueError("paired 图表需要 before 与 after 两个等长数值序列")

    group_names = panel.get("group_names") or ["Baseline", "Post"]
    if len(group_names) < 2:
        group_names = ["Baseline", "Post"]
    name_a, name_b = str(group_names[0]), str(group_names[1])
    style = str(panel.get("style", "slope")).lower().strip()
    method = str(panel.get("method", "auto")).lower().strip()
    show_stats = bool(panel.get("show_stats", True))

    stats_res = stats_engine.compare_paired_groups(
        before_raw,
        after_raw,
        method=method,
        names=(name_a, name_b),
    )

    # 同步清洗配对样本与 pair_labels
    seq_a = list(before_raw)
    seq_b = list(after_raw)
    raw_pair_labels = panel.get("pair_labels")
    clean_a: list[float] = []
    clean_b: list[float] = []
    clean_lbls: list[str] = []
    for idx_i, (va, vb) in enumerate(zip(seq_a, seq_b)):
        if va is None or vb is None:
            continue
        try:
            fa, fb = float(va), float(vb)
        except (TypeError, ValueError):
            continue
        if math.isfinite(fa) and math.isfinite(fb):
            clean_a.append(fa)
            clean_b.append(fb)
            if raw_pair_labels is not None and idx_i < len(raw_pair_labels):
                clean_lbls.append(str(raw_pair_labels[idx_i]))
            else:
                clean_lbls.append(f"S{idx_i + 1}")

    arr_a = np.asarray(clean_a, dtype=float)
    arr_b = np.asarray(clean_b, dtype=float)
    n_pairs = int(arr_a.size)

    method_display = "Wilcoxon" if stats_res["method_used"] == "wilcoxon" else "Paired t-test"
    eff_sym = r"$d_z$" if stats_res["effect_name"] == "cohens_dz" else r"$r$"
    p_core = stats_engine._format_p_core(stats_res["p_value"], compact=True)
    p_str = "$p$" + p_core[1:] if p_core.startswith("p") else p_core
    stat_banner = f"{stats_res['stars']} ({p_str}, {eff_sym} = {stats_res['effect_size']:.2f}, $n$ = {n_pairs})"

    c_before = colors[0]
    c_after = colors[1] if len(colors) > 1 else "#C05621"
    ink = theme["ink"]
    sec = theme["semantic"]["text_secondary"]

    if style == "slope":
        rng = np.random.default_rng(42)
        jit_a = rng.uniform(-0.032, 0.032, size=n_pairs)
        jit_b = rng.uniform(-0.032, 0.032, size=n_pairs)
        neutral_lines = str(panel.get("line_color", "semantic")).lower() == "neutral"

        for i in range(n_pairs):
            if neutral_lines:
                lc = theme["semantic"]["border_strong"]
            else:
                lc = c_after if arr_b[i] >= arr_a[i] else c_before
            ax.plot(
                [0.0 + jit_a[i], 1.0 + jit_b[i]],
                [arr_a[i], arr_b[i]],
                color=lc,
                linewidth=1.05,
                alpha=0.48,
                zorder=2,
            )

        ax.scatter(
            0.0 + jit_a,
            arr_a,
            color=c_before,
            s=34,
            alpha=0.86,
            edgecolors=theme["bg"],
            linewidths=0.65,
            zorder=4,
        )
        ax.scatter(
            1.0 + jit_b,
            arr_b,
            color=c_after,
            s=34,
            alpha=0.86,
            edgecolors=theme["bg"],
            linewidths=0.65,
            zorder=4,
        )

        # 依据检验方法统一中心趋势与离散度口径：Wilcoxon 用 Median ± IQR，Paired t-test 用 Mean ± 95% CI
        if stats_res["method_used"] == "wilcoxon":
            center_a = float(np.median(arr_a))
            center_b = float(np.median(arr_b))
            q1_a, q3_a = float(np.percentile(arr_a, 25)), float(np.percentile(arr_a, 75))
            q1_b, q3_b = float(np.percentile(arr_b, 25)), float(np.percentile(arr_b, 75))
            yerr_a: Any = [[max(0.0, center_a - q1_a)], [max(0.0, q3_a - center_a)]]
            yerr_b: Any = [[max(0.0, center_b - q1_b)], [max(0.0, q3_b - center_b)]]
            bounds_y = [q1_a, q3_a, q1_b, q3_b]
            trend_note = f"{method_display} · Median (IQR)"
        else:
            sa = stats_res["before_summary"]
            sb = stats_res["after_summary"]
            center_a = float(sa["mean"])
            center_b = float(sb["mean"])
            yerr_a = [float(sa["ci95"])]
            yerr_b = [float(sb["ci95"])]
            bounds_y = [center_a - float(sa["ci95"]), center_a + float(sa["ci95"]), center_b - float(sb["ci95"]), center_b + float(sb["ci95"])]
            trend_note = f"{method_display} · Mean ± 95% CI"

        ax.errorbar(
            [-0.18],
            [center_a],
            yerr=yerr_a,
            fmt="o",
            color=c_before,
            markerfacecolor=c_before,
            markeredgecolor=ink,
            markeredgewidth=0.9,
            markersize=6.2,
            elinewidth=1.7,
            capsize=4,
            zorder=5,
        )
        ax.errorbar(
            [1.18],
            [center_b],
            yerr=yerr_b,
            fmt="o",
            color=c_after,
            markerfacecolor=c_after,
            markeredgecolor=ink,
            markeredgewidth=0.9,
            markersize=6.2,
            elinewidth=1.7,
            capsize=4,
            zorder=5,
        )
        ax.plot([0.0, 1.0], [center_a, center_b], color=ink, linewidth=2.3, zorder=5)

        all_y = np.r_[arr_a, arr_b, bounds_y]
        y_lo_d = float(np.min(all_y))
        y_hi_d = float(np.max(all_y))
        y_span = max(y_hi_d - y_lo_d, 1e-6)

        if show_stats:
            br_y = y_hi_d + y_span * 0.08
            leg_h = y_span * 0.032
            ax.plot([0.0, 0.0, 1.0, 1.0], [br_y, br_y + leg_h, br_y + leg_h, br_y], color=ink, linewidth=1.0, zorder=6)
            ax.text(
                0.5,
                br_y + leg_h + y_span * 0.015,
                stat_banner,
                ha="center",
                va="bottom",
                fontsize=8.4,
                fontweight="bold",
                color=ink,
                zorder=6,
            )
            ax.text(
                0.0,
                1.015,
                trend_note,
                transform=ax.transAxes,
                ha="left",
                va="bottom",
                fontsize=8.2,
                color=sec,
            )
            ax.set_ylim(y_lo_d - y_span * 0.08, br_y + leg_h + y_span * 0.14)
        else:
            ax.set_ylim(y_lo_d - y_span * 0.08, y_hi_d + y_span * 0.10)

        ax.set_xlim(-0.36, 1.36)
        ax.set_xticks([0.0, 1.0])
        ax.set_xticklabels([sanitize_mpl_text(name_a), sanitize_mpl_text(name_b)], fontsize=9.4)
        ax.set_axisbelow(True)
        ax.grid(True, axis="y", linestyle="--", linewidth=0.55, alpha=0.22)
        if panel.get("xlabel"):
            ax.set_xlabel(sanitize_mpl_text(panel["xlabel"]), fontsize=9.6, labelpad=6)
        if panel.get("ylabel"):
            ax.set_ylabel(sanitize_mpl_text(panel["ylabel"]), fontsize=9.6, labelpad=6)
        if panel.get("title"):
            ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=18 if show_stats else 10, loc="left")

    elif style == "dumbbell":
        diffs = arr_b - arr_a
        sort_by_diff = bool(panel.get("sort_by_diff", True))
        order = np.argsort(diffs) if sort_by_diff else np.arange(n_pairs)
        arr_a = arr_a[order]
        arr_b = arr_b[order]
        diffs = diffs[order]
        clean_lbls = [clean_lbls[i] for i in order.tolist()]

        y_pos = np.arange(n_pairs, dtype=float)
        x_min = float(min(np.min(arr_a), np.min(arr_b)))
        x_max = float(max(np.max(arr_a), np.max(arr_b)))
        x_span = max(x_max - x_min, 1e-6)

        for i in range(n_pairs):
            seg_c = c_after if diffs[i] >= 0.0 else c_before
            ax.plot([arr_a[i], arr_b[i]], [y_pos[i], y_pos[i]], color=seg_c, linewidth=2.0, alpha=0.58, zorder=2)
            ax.text(
                max(arr_a[i], arr_b[i]) + x_span * 0.03,
                y_pos[i],
                f"{diffs[i]:+.2f}",
                ha="left",
                va="center",
                fontsize=7.8,
                fontweight="bold",
                color=seg_c,
                zorder=5,
            )

        ax.scatter(
            arr_a,
            y_pos,
            s=48,
            marker="o",
            facecolor=theme["bg"],
            edgecolor=c_before,
            linewidths=1.6,
            label=sanitize_mpl_text(name_a),
            zorder=4,
        )
        ax.scatter(
            arr_b,
            y_pos,
            s=54,
            marker="o",
            facecolor=c_after,
            edgecolor=theme["bg"],
            linewidths=0.8,
            label=sanitize_mpl_text(name_b),
            zorder=5,
        )

        ax.set_yticks(y_pos)
        ax.set_yticklabels([sanitize_mpl_text(lb) for lb in clean_lbls], fontsize=8.6)
        ax.set_xlim(x_min - x_span * 0.08, x_max + x_span * 0.24)
        ax.set_ylim(-0.6, n_pairs - 0.4)
        ax.set_axisbelow(True)
        ax.grid(True, axis="x", linestyle="--", linewidth=0.55, alpha=0.22)
        if panel.get("legend_loc"):
            ax.legend(fontsize=8.4, frameon=False, loc=panel["legend_loc"])
        else:
            # 图例置顶于绘图区外侧上方水平横排，彻底避免压盖右下角差值标签
            ax.legend(
                loc="lower right",
                bbox_to_anchor=(1.0, 1.015),
                ncol=2,
                frameon=False,
                fontsize=8.4,
                handletextpad=0.35,
                columnspacing=1.0,
            )

        if show_stats:
            ax.text(
                0.0,
                1.015,
                f"{method_display}: {stat_banner}",
                transform=ax.transAxes,
                ha="left",
                va="bottom",
                fontsize=8.2,
                color=sec,
            )
        if panel.get("xlabel"):
            ax.set_xlabel(sanitize_mpl_text(panel["xlabel"]), fontsize=9.6, labelpad=6)
        if panel.get("ylabel"):
            ax.set_ylabel(sanitize_mpl_text(panel["ylabel"]), fontsize=9.6, labelpad=6)
        if panel.get("title"):
            ax.set_title(sanitize_mpl_text(panel["title"]), fontsize=11.0, fontweight="bold", pad=22 if show_stats else 18, loc="left")
    else:
        raise ValueError(f"不支持的 paired 图表样式：{style}（可选 slope / dumbbell）")

    return {
        "stats": stats_res,
        "brackets": [],
        "diagram_nodes": None,
    }


def draw_advanced_panel(
    ax,
    panel: dict[str, Any],
    colors: list[str],
    theme: dict[str, Any],
) -> dict[str, Any]:
    """顶刊 6 类专业科研图统一路由入口（roc / pr / confusion_matrix / forest / volcano / paired）。"""
    kind = str(panel.get("type", "")).lower().strip()
    if kind in ("roc", "pr"):
        return _draw_roc_pr(ax, panel, colors, theme, kind)
    if kind == "confusion_matrix":
        return _draw_confusion_matrix(ax, panel, colors, theme)
    if kind == "forest":
        return _draw_forest(ax, panel, colors, theme)
    if kind == "volcano":
        return _draw_volcano(ax, panel, colors, theme)
    if kind == "paired":
        return _draw_paired(ax, panel, colors, theme)
    raise ValueError(f"不支持的高级科研图类型：{kind}")
