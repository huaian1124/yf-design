"""出版级科研配图与矢量架构图引擎（Matplotlib + OKLCH 色盲友好色板 + 折线/置信带/双Y轴/柱状/堆叠柱状/箱线/小提琴/散点回归/雷达/热力/显著性标注/矢量流程图）。"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import ALL_PALETTES, colorblind_safe_series, resolve_theme


def _configure_matplotlib(theme: dict[str, Any]):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager

    available = {f.name for f in font_manager.fontManager.ttflist}
    cjk_candidates = [
        "Microsoft YaHei", "SimHei", "SimSun", "Noto Sans CJK SC", "Noto Sans SC",
        "Source Han Sans SC", "PingFang SC", "STHeiti", "WenQuanYi Micro Hei",
    ]
    chosen_cjk = [name for name in cjk_candidates if name in available]
    latin = ["DejaVu Sans", "Arial", "Segoe UI"]
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": chosen_cjk + latin,
        "axes.unicode_minus": False,
        "figure.facecolor": theme["bg"],
        "axes.facecolor": theme["bg"],
        "axes.edgecolor": theme["semantic"]["border_strong"],
        "axes.labelcolor": theme["ink"],
        "text.color": theme["ink"],
        "xtick.color": theme["semantic"]["text_secondary"],
        "ytick.color": theme["semantic"]["text_secondary"],
        "grid.color": theme["semantic"]["border_subtle"],
        "grid.linestyle": "--",
        "grid.linewidth": 0.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.linewidth": 0.9,
        "legend.frameon": False,
        "savefig.facecolor": theme["bg"],
        "savefig.edgecolor": "none",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
    })
    return plt


def _draw_significance_brackets(ax, brackets: list[dict[str, Any]], theme: dict[str, Any]) -> None:
    """绘制科研论文常用的统计显著性标注支架（* / ** / *** / ns）。"""
    ymin, ymax = ax.get_ylim()
    span = (ymax - ymin) or 1.0
    step = span * 0.08
    top_y = ymax
    for idx, br in enumerate(brackets):
        x1 = float(br["x1"])
        x2 = float(br["x2"])
        y = float(br.get("y", ymax + step * (0.3 + idx * 1.1)))
        h = span * 0.025
        ax.plot([x1, x1, x2, x2], [y, y + h, y + h, y], lw=1.0, color=theme["ink"])
        ax.text((x1 + x2) / 2.0, y + h * 1.15, str(br.get("label", "*")),
                ha="center", va="bottom", fontsize=9.5, fontweight="bold", color=theme["ink"])
        top_y = max(top_y, y + h * 2.8)
    if top_y > ymax:
        ax.set_ylim(ymin, top_y + span * 0.06)


def _draw_diagram(ax, panel: dict[str, Any], colors: list[str], theme: dict[str, Any]) -> None:
    """绘制零 AI 味矢量科研架构图 / 流程图（圆角节点 + 带标签有向箭头）。"""
    from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

    nodes = panel.get("nodes", [])
    edges = panel.get("edges", [])
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 6)
    ax.axis("off")

    positions: dict[str, tuple[float, float, float, float]] = {}
    n_nodes = max(1, len(nodes))
    for i, node in enumerate(nodes):
        nid = str(node["id"])
        w = float(node.get("w", 2.1))
        h = float(node.get("h", 1.1))
        default_x = 0.6 + i * (8.8 / max(1, n_nodes))
        x = float(node.get("x", default_x))
        y = float(node.get("y", 2.45))
        positions[nid] = (x, y, w, h)
        fill = node.get("color") or (colors[i % len(colors)] if node.get("accent") else theme["surfaces"]["surface_2"])
        edge_c = node.get("border") or colors[i % len(colors)]
        txt_c = "#FFFFFF" if node.get("accent") else theme["ink"]
        box = FancyBboxPatch(
            (x, y), w, h,
            boxstyle="round,pad=0.06,rounding_size=0.18",
            linewidth=1.5, edgecolor=edge_c, facecolor=fill, zorder=3,
        )
        ax.add_patch(box)
        ax.text(x + w / 2.0, y + h / 2.0, str(node.get("label", nid)),
                ha="center", va="center", fontsize=9.5, fontweight="bold", color=txt_c, zorder=4)

    for edge in edges:
        src = positions.get(str(edge["from"]))
        dst = positions.get(str(edge["to"]))
        if not src or not dst:
            continue
        sx, sy, sw, sh = src
        dx, dy, dw, dh = dst
        if dx >= sx + sw * 0.5:
            p1, p2 = (sx + sw + 0.06, sy + sh / 2.0), (dx - 0.06, dy + dh / 2.0)
        elif sx >= dx + dw * 0.5:
            p1, p2 = (sx - 0.06, sy + sh / 2.0), (dx + dw + 0.06, dy + dh / 2.0)
        elif dy < sy:
            p1, p2 = (sx + sw / 2.0, sy - 0.06), (dx + dw / 2.0, dy + dh + 0.06)
        else:
            p1, p2 = (sx + sw / 2.0, sy + sh + 0.06), (dx + dw / 2.0, dy - 0.06)
        arrow = FancyArrowPatch(
            p1, p2, arrowstyle="-|>,head_width=4,head_length=6",
            linewidth=1.35, color=theme["semantic"]["text_secondary"], zorder=2,
        )
        ax.add_patch(arrow)
        if edge.get("label"):
            mx, my = (p1[0] + p2[0]) / 2.0, (p1[1] + p2[1]) / 2.0 + 0.18
            ax.text(mx, my, str(edge["label"]), ha="center", va="bottom",
                    fontsize=8.5, color=theme["semantic"]["text_secondary"], zorder=5)


def _series_label(item: dict[str, Any], default: str) -> str:
    return str(item.get("label") or item.get("name") or default)


def _draw_panel(ax, panel: dict[str, Any], colors: list[str], theme: dict[str, Any]) -> None:
    import numpy as np

    kind = str(panel.get("type", "line")).lower()
    title = panel.get("title", "")
    xlabel = panel.get("xlabel", "")
    ylabel = panel.get("ylabel", "")
    series = panel.get("series", [])
    markers = ["o", "s", "^", "D", "v", "P", "X"]

    if kind == "diagram":
        _draw_diagram(ax, panel, colors, theme)
        if title:
            ax.set_title(title, fontsize=11.5, fontweight="bold", pad=8, loc="left")
        return

    if kind == "line":
        x = panel.get("x")
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            sx = s.get("x", x if x is not None else list(range(len(s["y"]))))
            sy = s["y"]
            yerr = s.get("yerr")
            label = _series_label(s, f"Series {i + 1}")
            if s.get("ci_low") is not None and s.get("ci_high") is not None:
                ax.fill_between(sx, s["ci_low"], s["ci_high"], color=c, alpha=0.18, linewidth=0)
            if yerr is not None:
                ax.errorbar(sx, sy, yerr=yerr, color=c, marker=markers[i % len(markers)],
                            linewidth=1.8, markersize=5, capsize=3, label=label)
            else:
                ax.plot(sx, sy, color=c, marker=markers[i % len(markers)],
                        linewidth=1.9, markersize=5, label=label)
        ax.grid(True, axis="y", alpha=0.65)
        # 可选双 Y 轴
        y2_series = panel.get("y2_series")
        if y2_series:
            ax2 = ax.twinx()
            ax2.spines["top"].set_visible(False)
            for j, s2 in enumerate(y2_series):
                c2 = colors[(len(series) + j) % len(colors)]
                sx2 = s2.get("x", x if x is not None else list(range(len(s2["y"]))))
                ax2.plot(sx2, s2["y"], color=c2, linestyle="--", marker=markers[(len(series) + j) % len(markers)],
                         linewidth=1.7, markersize=4.5, label=_series_label(s2, f"Y2-{j + 1}"))
            if panel.get("y2label"):
                ax2.set_ylabel(panel["y2label"], fontsize=10, color=colors[len(series) % len(colors)])
            h1, l1 = ax.get_legend_handles_labels()
            h2, l2 = ax2.get_legend_handles_labels()
            ax.legend(h1 + h2, l1 + l2, fontsize=8.5, loc=panel.get("legend_loc", "best"))

    elif kind == "bar":
        categories = panel.get("categories", [])
        n_series = max(1, len(series))
        idx = np.arange(len(categories))
        total_w = 0.72
        bar_w = total_w / n_series
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            offset = (i - (n_series - 1) / 2.0) * bar_w
            vals = s["values"]
            yerr = s.get("yerr")
            bars = ax.bar(idx + offset, vals, width=bar_w * 0.92, color=c, yerr=yerr,
                          capsize=3, edgecolor="none", label=_series_label(s, f"Series {i + 1}"))
            if panel.get("show_values", True):
                for b in bars:
                    h = b.get_height()
                    ax.annotate(f"{h:g}", (b.get_x() + b.get_width() / 2.0, h),
                                xytext=(0, 3), textcoords="offset points",
                                ha="center", va="bottom", fontsize=8.5, color=theme["ink"])
        ax.set_xticks(idx)
        ax.set_xticklabels(categories)
        ax.grid(True, axis="y", alpha=0.55)

    elif kind == "box":
        groups = panel.get("groups") or []
        if not groups:
            raise ValueError("box 图表需要非空的 groups 列表")
        data = [g.get("values") for g in groups]
        if any(not vals for vals in data):
            raise ValueError("box 图表的每个 group 均须包含非空 values")
        labels = [_series_label(g, f"G{i + 1}") for i, g in enumerate(groups)]
        bp = ax.boxplot(data, tick_labels=labels, patch_artist=True, widths=0.52,
                        medianprops={"color": theme["ink"], "linewidth": 1.6},
                        whiskerprops={"color": theme["semantic"]["text_secondary"]},
                        capprops={"color": theme["semantic"]["text_secondary"]})
        for i, patch in enumerate(bp["boxes"]):
            patch.set_facecolor(colors[i % len(colors)])
            patch.set_alpha(0.75)
            patch.set_edgecolor(theme["ink"])
        ax.grid(True, axis="y", alpha=0.55)

    elif kind == "violin":
        groups = panel.get("groups") or []
        if not groups:
            raise ValueError("violin 图表需要非空的 groups 列表")
        data = [g.get("values") for g in groups]
        if any(not vals for vals in data):
            raise ValueError("violin 图表的每个 group 均须包含非空 values")
        labels = [_series_label(g, f"G{i + 1}") for i, g in enumerate(groups)]
        vp = ax.violinplot(data, showmeans=False, showmedians=True, widths=0.62)
        for i, body in enumerate(vp["bodies"]):
            body.set_facecolor(colors[i % len(colors)])
            body.set_edgecolor(theme["ink"])
            body.set_alpha(0.72)
        vp["cmedians"].set_color(theme["ink"])
        vp["cmedians"].set_linewidth(1.6)
        ax.set_xticks(np.arange(1, len(labels) + 1))
        ax.set_xticklabels(labels)
        ax.grid(True, axis="y", alpha=0.55)

    elif kind == "stacked_bar":
        categories = panel.get("categories", [])
        idx = np.arange(len(categories))
        normalize = bool(panel.get("normalize", False))
        vals_mat = np.array([np.asarray(s["values"], dtype=float) for s in series], dtype=float) if series else np.zeros((0, len(categories)))
        if normalize and vals_mat.size:
            totals = np.sum(vals_mat, axis=0)
            safe_totals = np.where(totals == 0.0, 1.0, totals)
            plot_mat = (vals_mat / safe_totals) * 100.0
        else:
            plot_mat = vals_mat
        bottom = np.zeros(len(categories), dtype=float)
        max_col = float(np.max(np.sum(plot_mat, axis=0))) if plot_mat.size else 1.0
        max_col = max_col or 1.0
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            vals = plot_mat[i]
            bars = ax.bar(
                idx, vals, bottom=bottom, width=0.58, color=c,
                edgecolor=theme["bg"], linewidth=0.7,
                label=_series_label(s, f"Series {i + 1}"),
            )
            if panel.get("show_values", True):
                for j, b in enumerate(bars):
                    v = float(vals[j])
                    if abs(v) >= max_col * 0.06:
                        txt = f"{v:.1f}%" if normalize else f"{v:g}"
                        ax.text(
                            b.get_x() + b.get_width() / 2.0,
                            float(bottom[j]) + v / 2.0,
                            txt,
                            ha="center", va="center", fontsize=8.2, fontweight="bold",
                            color="#FFFFFF",
                        )
            bottom = bottom + vals
        if panel.get("show_values", True) and panel.get("show_totals", not normalize) and not normalize and len(categories) > 0:
            for j, tot in enumerate(bottom):
                ax.annotate(
                    f"{float(tot):g}", (idx[j], float(tot)),
                    xytext=(0, 3), textcoords="offset points",
                    ha="center", va="bottom", fontsize=8.5, fontweight="bold", color=theme["ink"],
                )
        ax.set_xticks(idx)
        ax.set_xticklabels(categories)
        if normalize:
            ax.set_ylim(0, 108)
        ax.grid(True, axis="y", alpha=0.55)

    elif kind == "scatter":
        has_reg = False
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            ax.scatter(s["x"], s["y"], color=c, s=36, alpha=0.85,
                       marker=markers[i % len(markers)], label=_series_label(s, f"Series {i + 1}"))
            if panel.get("regression") or s.get("regression"):
                x_arr = np.asarray(s["x"], dtype=float)
                y_arr = np.asarray(s["y"], dtype=float)
                finite = np.isfinite(x_arr) & np.isfinite(y_arr)
                x_arr, y_arr = x_arr[finite], y_arr[finite]
                if len(x_arr) >= 2 and float(np.var(x_arr)) > 0.0:
                    slope, intercept = np.polyfit(x_arr, y_arr, 1)
                    y_pred = slope * x_arr + intercept
                    ss_res = float(np.sum((y_arr - y_pred) ** 2))
                    ss_tot = float(np.sum((y_arr - np.mean(y_arr)) ** 2))
                    if ss_tot > 0.0:
                        r2 = 1.0 - ss_res / ss_tot
                    else:
                        r2 = 1.0 if ss_res <= 1e-12 else 0.0
                    x_line = np.linspace(float(np.min(x_arr)), float(np.max(x_arr)), 100)
                    y_line = slope * x_line + intercept
                    sign = "+" if intercept >= 0 else "-"
                    eq_lbl = f"y = {slope:.2f}x {sign} {abs(intercept):.2f} (R² = {r2:.3f})"
                    ax.plot(x_line, y_line, color=c, linestyle="--", linewidth=1.6, label=eq_lbl)
                    has_reg = True
        ax.grid(True, alpha=0.5)
        if has_reg and len(series) == 1:
            ax.legend(fontsize=8.5, loc=panel.get("legend_loc", "best"))

    elif kind == "radar":
        raw_cats = panel.get("categories") or panel.get("indicators") or []
        cat_labels = [str(it.get("name", "")) if isinstance(it, dict) else str(it) for it in raw_cats]
        n_vars = len(cat_labels)
        if n_vars == 0:
            raise ValueError("radar 图表需要非空的 categories 或 indicators")
        angles = np.linspace(0, 2 * np.pi, n_vars, endpoint=False).tolist()
        angles_closed = angles + [angles[0]]
        ax.set_theta_offset(np.pi / 2)
        ax.set_theta_direction(-1)
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            raw_vals = s.get("values") if s.get("values") is not None else s.get("y", [])
            vals = [float(v) for v in (raw_vals or [])]
            if not vals:
                raise ValueError("radar 图表每个 series 均须包含非空 values")
            if len(vals) != n_vars:
                raise ValueError(f"radar 图表 series[{i}] 的 values 长度（{len(vals)}）须与 categories 数量（{n_vars}）一致")
            vals_closed = vals + [vals[0]]
            ax.plot(
                angles_closed, vals_closed, color=c, linewidth=1.9,
                marker=markers[i % len(markers)], markersize=4.5,
                label=_series_label(s, f"Series {i + 1}"),
            )
            ax.fill(angles_closed, vals_closed, color=c, alpha=0.18)
        ax.set_xticks(angles)
        ax.set_xticklabels(cat_labels, fontsize=9)
        ax.grid(True, alpha=0.55)
        if panel.get("ylim"):
            ax.set_ylim(*panel["ylim"])
        if title:
            ax.set_title(title, fontsize=11.5, fontweight="bold", pad=16, loc="left")
        if len(series) > 1:
            ax.legend(fontsize=8.5, loc=panel.get("legend_loc", "upper right"), bbox_to_anchor=(1.22, 1.12))
        return

    elif kind == "heatmap":
        raw_matrix = panel.get("matrix")
        if raw_matrix is None:
            raise ValueError("heatmap 图表需要非空的 2D matrix")
        try:
            matrix = np.array(raw_matrix, dtype=float)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"heatmap 图表的 matrix 须为规则 2D 数值矩阵：{exc}") from exc
        if matrix.ndim != 2 or matrix.size == 0 or matrix.shape[0] == 0 or matrix.shape[1] == 0:
            raise ValueError("heatmap 图表需要非空的 2D matrix")
        im = ax.imshow(matrix, cmap=panel.get("cmap", "YlGnBu"), aspect="auto")
        rows = panel.get("row_labels", [str(i) for i in range(matrix.shape[0])])
        cols = panel.get("col_labels", [str(j) for j in range(matrix.shape[1])])
        ax.set_xticks(np.arange(len(cols)))
        ax.set_xticklabels(cols, rotation=25, ha="right")
        ax.set_yticks(np.arange(len(rows)))
        ax.set_yticklabels(rows)
        vmax = float(np.nanmax(matrix)) if matrix.size else 1.0
        vmin = float(np.nanmin(matrix)) if matrix.size else 0.0
        mid = (vmax + vmin) / 2.0
        for r in range(matrix.shape[0]):
            for c_idx in range(matrix.shape[1]):
                val = matrix[r, c_idx]
                txt_color = "#FFFFFF" if val > mid else "#1A1C20"
                ax.text(c_idx, r, f"{val:.2f}", ha="center", va="center", fontsize=8.5, color=txt_color)
        ax.figure.colorbar(im, ax=ax, fraction=0.046, pad=0.04)

    else:
        raise ValueError(f"不支持的图表类型：{kind}")

    if panel.get("significance"):
        _draw_significance_brackets(ax, panel["significance"], theme)

    if title:
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=10, labelpad=6)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=10, labelpad=6)
    if kind not in ("heatmap", "box", "violin") and not panel.get("y2_series") and len(series) > 1:
        ax.legend(fontsize=8.8, loc=panel.get("legend_loc", "best"))


def render_figure(
    spec: dict[str, Any],
    out_base: Path,
    *,
    formats: tuple[str, ...] = ("png", "svg"),
    dpi: int = 300,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """根据结构化 JSON 规范渲染单图或多子图科研图表/矢量流程图，导出高分辨率 PNG/SVG/PDF。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None
    plt = _configure_matplotlib(theme)

    panels = spec.get("panels") or [spec]
    n_panels = len(panels)
    raw_ncols = spec.get("ncols")
    ncols = max(1, int(raw_ncols)) if raw_ncols is not None else (2 if n_panels >= 2 else 1)
    nrows = (n_panels + ncols - 1) // ncols
    figsize = spec.get("figsize") or (5.0 * ncols, 3.9 * nrows)
    fig = plt.figure(figsize=figsize)
    colors = colorblind_safe_series(8, accent_hex=theme["accent"])

    try:
        for idx, panel in enumerate(panels):
            is_polar = str(panel.get("type", "line")).lower() == "radar"
            ax = fig.add_subplot(nrows, ncols, idx + 1, polar=is_polar)
            _draw_panel(ax, panel, colors, theme)
            if n_panels > 1:
                tag = panel.get("panel_tag") or f"({chr(ord('a') + idx)})"
                tag_x = -0.16 if is_polar else -0.12
                tag_y = 1.12 if is_polar else 1.07
                ax.text(tag_x, tag_y, tag, transform=ax.transAxes, fontsize=11, fontweight="bold", va="top")

        if spec.get("suptitle"):
            fig.suptitle(spec["suptitle"], fontsize=13, fontweight="bold", y=0.99)
        fig.tight_layout(rect=(0, 0, 1, 0.94 if spec.get("suptitle") else 1.0))

        out_base.parent.mkdir(parents=True, exist_ok=True)
        outputs: dict[str, str] = {}
        for fmt in formats:
            fmt_clean = fmt.strip().lower().lstrip(".")
            target = out_base.with_suffix(f".{fmt_clean}")
            save_kwargs: dict[str, Any] = {"bbox_inches": "tight", "pad_inches": 0.12}
            if fmt_clean in ("png", "jpg", "jpeg", "tiff"):
                save_kwargs["dpi"] = dpi
            fig.savefig(target, **save_kwargs)
            outputs[fmt_clean] = str(target)
    finally:
        plt.close(fig)
    return {
        "ok": True,
        "palette": pal_name,
        "dpi": dpi,
        "panels": n_panels,
        "outputs": outputs,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 出版级科研图表与矢量流程图生成工具（300/600 DPI PNG + 矢量 SVG/PDF）")
    parser.add_argument("spec", type=Path, help="图表数据与配置 JSON 文件路径")
    parser.add_argument("--out", type=Path, required=True, help="输出文件基路径（不含或含扩展名均可）")
    parser.add_argument("--formats", default="png,svg", help="逗号分隔格式：png,svg,pdf")
    parser.add_argument("--dpi", type=int, default=300, help="位图分辨率，默认 300，印刷期刊可用 600")
    parser.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()), help="覆盖色板名")
    args = parser.parse_args(argv)

    spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
    formats = tuple(f.strip() for f in args.formats.split(",") if f.strip())
    result = render_figure(spec, args.out, formats=formats, dpi=args.dpi, palette_name=args.palette)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
