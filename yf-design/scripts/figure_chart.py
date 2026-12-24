"""出版级科研配图与数据图表生成引擎（Matplotlib + OKLCH 色盲友好色板 + 中文字体自动适配 + 300/600 DPI PNG/SVG/PDF）。"""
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


def _draw_panel(ax, panel: dict[str, Any], colors: list[str], theme: dict[str, Any]) -> None:
    import numpy as np

    kind = str(panel.get("type", "line")).lower()
    title = panel.get("title", "")
    xlabel = panel.get("xlabel", "")
    ylabel = panel.get("ylabel", "")
    series = panel.get("series", [])
    markers = ["o", "s", "^", "D", "v", "P", "X"]

    if kind == "line":
        x = panel.get("x")
        for i, s in enumerate(series):
            c = colors[i % len(colors)]
            sx = s.get("x", x if x is not None else list(range(len(s["y"]))))
            sy = s["y"]
            yerr = s.get("yerr")
            label = s.get("label", f"Series {i + 1}")
            if yerr is not None:
                ax.errorbar(sx, sy, yerr=yerr, color=c, marker=markers[i % len(markers)],
                            linewidth=1.8, markersize=5, capsize=3, label=label)
            else:
                ax.plot(sx, sy, color=c, marker=markers[i % len(markers)],
                        linewidth=1.9, markersize=5, label=label)
        ax.grid(True, axis="y", alpha=0.65)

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

    if title:
        ax.set_title(title, fontsize=11.5, fontweight="bold", pad=10, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=10, labelpad=6)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=10, labelpad=6)
    if kind != "heatmap" and len(series) > 1:
        ax.legend(fontsize=8.8, loc=panel.get("legend_loc", "best"))


def render_figure(
    spec: dict[str, Any],
    out_base: Path,
    *,
    formats: tuple[str, ...] = ("png", "svg"),
    dpi: int = 300,
    palette_name: str | None = None,
) -> dict[str, Any]:
    """根据结构化 JSON 规范渲染单图或多子图科研图表，导出高分辨率 PNG/SVG/PDF。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None
    plt = _configure_matplotlib(theme)

    panels = spec.get("panels") or [spec]
    n_panels = len(panels)
    ncols = int(spec.get("ncols") or (2 if n_panels >= 2 else 1))
    nrows = (n_panels + ncols - 1) // ncols
    figsize = spec.get("figsize") or (4.8 * ncols, 3.8 * nrows)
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
    parser = argparse.ArgumentParser(description="yf-design 出版级科研图表生成工具（300/600 DPI PNG + 矢量 SVG/PDF）")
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
