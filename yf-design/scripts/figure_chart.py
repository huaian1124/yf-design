"""出版级科研配图与矢量架构图引擎（Matplotlib + OKLCH 色盲友好色板 + 折线/置信带/双Y轴/柱状/箱线/小提琴/热力/显著性标注/矢量流程图）。"""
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
            label = s.get("label", f"Series {i + 1}")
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
                         linewidth=1.7, markersize=4.5, label=s2.get("label", f"Y2-{j + 1}"))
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
                          capsize=3, edgecolor="none", label=s.get("label", f"Group {i + 1}"))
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
        groups = panel.get("groups", [])
        data = [g["values"] for g in groups]
        labels = [g.get("label", f"G{i+1}") for i, g in enumerate(groups)]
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
        groups = panel.get("groups", [])
        data = [g["values"] for g in groups]
        labels = [g.get("label", f"G{i+1}") for i, g in enumerate(groups)]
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

    elif kind == "scatter":
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            ax.scatter(s["x"], s["y"], color=c, s=36, alpha=0.85,
                       marker=markers[i % len(markers)], label=s.get("label", f"Group {i + 1}"))
        ax.grid(True, alpha=0.5)

    elif kind == "heatmap":
        matrix = np.array(panel["matrix"], dtype=float)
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
    ncols = int(spec.get("ncols") or (2 if n_panels >= 2 else 1))
    nrows = (n_panels + ncols - 1) // ncols
    figsize = spec.get("figsize") or (5.0 * ncols, 3.9 * nrows)
    fig, axes = plt.subplots(nrows, ncols, figsize=figsize, squeeze=False)
    colors = colorblind_safe_series(8, accent_hex=theme["accent"])

    for idx, panel in enumerate(panels):
        r, c = divmod(idx, ncols)
        ax = axes[r][c]
        _draw_panel(ax, panel, colors, theme)
        if n_panels > 1:
            tag = panel.get("panel_tag") or f"({chr(ord('a') + idx)})"
            ax.text(-0.12, 1.07, tag, transform=ax.transAxes, fontsize=11, fontweight="bold", va="top")
    for idx in range(n_panels, nrows * ncols):
        r, c = divmod(idx, ncols)
        axes[r][c].axis("off")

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
