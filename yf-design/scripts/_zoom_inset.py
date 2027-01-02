"""CVPR / NeurIPS / Nature Photonics 风格定性对比局部放大框（Zoom-in Inset）网格引擎。

纯 Pillow + Matplotlib + NumPy 实现，零新增第三方依赖：
- layout="bottom-strip": 每列上方全局图 + 下方并排 1–2 个高清 ROI 放大块（CVPR 经典版式）
- layout="corner-inset": 全局图画内嵌放大窗 + 细连接线
- 出图前自动执行 `_figure_audit.audit_figure_layout(fig)` 排版自检并返回审计报告。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

def _np(): import numpy as np; return np
def _pil_image(): from PIL import Image; return Image
def _resample_mode_for(key: str): Image = _pil_image(); return getattr(Image.Resampling, _RESAMPLE_MAP.get(key, "NEAREST"))






_RESAMPLE_MAP = {
    "nearest": "NEAREST",
    "bilinear": "BILINEAR",
    "bicubic": "BICUBIC",
}

_DEFAULT_ROI_COLORS = ("#DC2626", "#2563EB")


def _clamp_box(box: list[float] | tuple[float, ...]) -> tuple[float, float, float, float]:
    """将归一化 ROI [x, y, w, h] 钳制到 [0, 1] 合法范围。"""
    if len(box) != 4:
        raise ValueError(f"ROI box 必须包含 4 个元素 [x, y, w, h]，实得 {box!r}")
    np = _np(); x = float(np.clip(box[0], 0.0, 0.99))
    y = float(np.clip(box[1], 0.0, 0.99))
    w = float(np.clip(box[2], 0.01, 1.0 - x))
    h = float(np.clip(box[3], 0.01, 1.0 - y))
    return (x, y, w, h)


def _normalize_rois(raw_rois: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not raw_rois:
        raise ValueError("spec['rois'] 不能为空，需提供 1–2 个归一化 ROI 区域")
    rois: list[dict[str, Any]] = []
    for idx, roi in enumerate(raw_rois[:2]):
        box = _clamp_box(roi["box"])
        color = str(roi.get("color") or _DEFAULT_ROI_COLORS[idx % len(_DEFAULT_ROI_COLORS)])
        label = str(roi.get("label") or f"Region {chr(65 + idx)}")
        rois.append({
            "box": box,
            "color": color,
            "label": label,
            "linewidth": float(roi.get("linewidth", 0.0)) or None,
        })
    return rois


def _normalize_rows(spec: dict[str, Any]) -> list[list[dict[str, Any]]]:
    if spec.get("rows"):
        raw_rows = spec["rows"]
        rows: list[list[dict[str, Any]]] = []
        for entry in raw_rows:
            if isinstance(entry, dict) and "items" in entry:
                rows.append(list(entry["items"]))
            elif isinstance(entry, list):
                rows.append(list(entry))
            elif isinstance(entry, dict):
                if not rows:
                    rows.append([])
                rows[0].append(entry)
        return [r for r in rows if r]
    items = spec.get("items") or []
    if not items:
        raise ValueError("spec 必须提供非空的 'items' 或 'rows'")
    return [list(items)]


def _crop_roi_patch(
    img: Any,
    box: tuple[float, float, float, float],
    resample_mode: Any,
    target_size: int = 256,
) -> Any:
    """按归一化框裁剪高清 ROI 块，必要时以最近邻等插值放大防止模糊。"""
    np = _np(); w_px, h_px = img.size
    x, y, w, h = box
    x0 = max(0, min(w_px - 1, int(round(x * w_px))))
    y0 = max(0, min(h_px - 1, int(round(y * h_px))))
    x1 = max(x0 + 1, min(w_px, int(round((x + w) * w_px))))
    y1 = max(y0 + 1, min(h_px, int(round((y + h) * h_px))))
    patch = img.crop((x0, y0, x1, y1))
    pw, ph = patch.size
    if max(pw, ph) < target_size:
        scale = float(target_size) / float(max(pw, ph))
        patch = patch.resize(
            (max(1, int(round(pw * scale))), max(1, int(round(ph * scale)))),
            resample=resample_mode,
        )
    return np.asarray(patch)


def _style_border_spines(ax: Any, color: str, linewidth: float) -> None:
    ax.set_xticks([])
    ax.set_yticks([])
    for spine in ax.spines.values():
        spine.set_visible(True)
        spine.set_edgecolor(color)
        spine.set_linewidth(linewidth)


def _choose_inset_bounds(
    box: tuple[float, float, float, float],
    slot_idx: int,
    roi_count: int,
) -> list[float]:
    """根据 ROI 位置选择尽量不遮挡 ROI 主体的内嵌窗归一化坐标 [x, y, w, h]。"""
    x, y, w, h = box
    cx = x + 0.5 * w
    cy = y + 0.5 * h
    size = 0.34 if roi_count == 1 else 0.31
    if roi_count == 1:
        ix = 0.03 if cx > 0.5 else 0.97 - size
        iy = 0.03 if cy < 0.5 else 0.97 - size
        return [ix, iy, size, size]
    if slot_idx == 0:
        return [0.03, 0.03 if cy < 0.65 else 0.97 - size, size, size]
    return [0.97 - size, 0.03 if cy < 0.65 else 0.97 - size, size, size]


def _closest_corner(
    src_box: tuple[float, float, float, float],
    dst_rect: tuple[float, float, float, float],
) -> tuple[tuple[float, float], tuple[float, float]]:
    """选择 ROI 框与内嵌窗之间最近的一对角点以绘制干净连接线。"""
    sx, sy, sw, sh = src_box
    dx, dy, dw, dh = dst_rect
    src_corners = [(sx, sy), (sx + sw, sy), (sx, sy + sh), (sx + sw, sy + sh)]
    dst_corners = [(dx, dy), (dx + dw, dy), (dx, dy + dh), (dx + dw, dy + dh)]
    best = (src_corners[0], dst_corners[0])
    best_d2 = float("inf")
    for sc in src_corners:
        for dc in dst_corners:
            d2 = (sc[0] - dc[0]) ** 2 + (sc[1] - dc[1]) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best = (sc, dc)
    return best


def build_qualitative_zoom_grid(
    spec: dict[str, Any],
    out_base: str | Path,
    *,
    formats: tuple[str, ...] = ("png", "pdf"),
    dpi: int = 300,
) -> dict[str, Any]:
    """生成带局部放大框与排版自检的定性对比网格图（PNG / PDF / SVG）。"""
    np = _np(); Image = _pil_image(); from matplotlib.backends.backend_agg import FigureCanvasAgg; from matplotlib.figure import Figure; from matplotlib.gridspec import GridSpec, GridSpecFromSubplotSpec; from matplotlib.patches import ConnectionPatch, Rectangle; import _figure_audit; layout = str(spec.get("layout") or "bottom-strip").strip().lower()
    if layout not in ("bottom-strip", "corner-inset"):
        raise ValueError(f"不支持的 layout 模式：{layout!r}（可选：'bottom-strip' / 'corner-inset'）")

    rois = _normalize_rois(spec.get("rois"))
    rows = _normalize_rows(spec)
    n_rows = len(rows)
    n_cols = max(len(r) for r in rows)
    total_items = sum(len(r) for r in rows)

    title = str(spec.get("title") or "").strip()
    base_lw = float(spec.get("linewidth", 1.8))
    patch_lw = float(spec.get("patch_linewidth", max(base_lw + 0.4, 2.2)))
    highlight_color = str(spec.get("highlight_color") or "#1D4ED8")
    resample_key = str(spec.get("interpolation") or spec.get("resample") or "nearest").lower()
    resample_mode = _resample_mode_for(resample_key)

    first_img_path = Path(rows[0][0]["path"])
    with Image.open(first_img_path) as sample_im:
        sw, sh = sample_im.size
    aspect = float(sh) / float(max(sw, 1))
    aspect = float(np.clip(aspect, 0.55, 1.35))

    col_w = 2.85
    if layout == "bottom-strip":
        row_h = col_w * aspect + (col_w * 0.52) + 0.58
    else:
        row_h = col_w * aspect + 0.62

    has_metrics = any(bool(item.get("metrics")) for r in rows for item in r)
    if has_metrics:
        row_h += 0.42

    title_pad = 0.58 if title else 0.22
    fig_w = max(5.6, col_w * n_cols + 0.70)
    fig_h = max(3.6, row_h * n_rows + title_pad + 0.35)

    fig = Figure(figsize=(fig_w, fig_h), facecolor="white", dpi=dpi)
    FigureCanvasAgg(fig)

    top_margin = 1.0 - (title_pad / fig_h)
    bottom_margin = 0.055 if not has_metrics else max(0.11, 0.42 / fig_h)
    outer_gs = GridSpec(
        n_rows,
        n_cols,
        figure=fig,
        left=0.035,
        right=0.965,
        top=min(0.90 if title else 0.95, top_margin - 0.025),
        bottom=bottom_margin,
        wspace=0.10,
        hspace=0.26 if n_rows > 1 else 0.10,
    )

    for r_idx, row_items in enumerate(rows):
        for c_idx in range(n_cols):
            if c_idx >= len(row_items):
                continue
            item = row_items[c_idx]
            img_path = Path(item["path"])
            label = str(item.get("label") or f"Method {c_idx + 1}")
            metrics = str(item.get("metrics") or "").strip()
            highlight = bool(item.get("highlight", False))

            with Image.open(img_path) as raw_im:
                im_rgb = raw_im.convert("RGB")
                arr = np.asarray(im_rgb)
                w_px, h_px = im_rgb.size
                patches = [
                    _crop_roi_patch(im_rgb, roi["box"], resample_mode)
                    for roi in rois
                ]

            if layout == "bottom-strip":
                n_rois = len(rois)
                inner_gs = GridSpecFromSubplotSpec(
                    2,
                    n_rois,
                    subplot_spec=outer_gs[r_idx, c_idx],
                    height_ratios=[1.0, 0.50],
                    hspace=0.06,
                    wspace=0.06,
                )
                ax_main = fig.add_subplot(inner_gs[0, :])
            else:
                ax_main = fig.add_subplot(outer_gs[r_idx, c_idx])

            ax_main.imshow(arr, interpolation="nearest")
            ax_main.set_xlim(-0.5, w_px - 0.5)
            ax_main.set_ylim(h_px - 0.5, -0.5)
            _style_border_spines(ax_main, "#CBD5E1", 0.7)

            if r_idx == 0 or n_rows > 1:
                title_color = highlight_color if highlight else "#111827"
                ax_main.set_title(
                    label,
                    fontsize=9.2,
                    fontweight="bold",
                    color=title_color,
                    pad=6.0,
                )

            # 按 ROI 水平中心 cx 排序分配 corner-inset 左右槽位，避免双 ROI 连接线交叉
            roi_cx_order = sorted(
                range(len(rois)),
                key=lambda k: rois[k]["box"][0] + 0.5 * rois[k]["box"][2],
            )
            slot_by_roi = {k: slot for slot, k in enumerate(roi_cx_order)}

            for roi_idx, roi in enumerate(rois):
                x, y, w, h = roi["box"]
                lw = roi["linewidth"] or base_lw
                rect = Rectangle(
                    (x * w_px, y * h_px),
                    w * w_px,
                    h * h_px,
                    linewidth=lw,
                    edgecolor=roi["color"],
                    facecolor="none",
                    zorder=5,
                )
                ax_main.add_patch(rect)

                if layout == "corner-inset":
                    bounds = _choose_inset_bounds(roi["box"], slot_by_roi[roi_idx], len(rois))
                    ax_in = ax_main.inset_axes(bounds)
                    ax_in.imshow(patches[roi_idx], interpolation="nearest")
                    _style_border_spines(ax_in, roi["color"], max(patch_lw * 0.85, 1.6))

                    src_frac = (x, 1.0 - (y + h), w, h)
                    dst_frac = (bounds[0], bounds[1], bounds[2], bounds[3])
                    p_src, p_dst = _closest_corner(src_frac, dst_frac)
                    conn = ConnectionPatch(
                        xyA=p_src,
                        coordsA=ax_main.transAxes,
                        xyB=p_dst,
                        coordsB=ax_main.transAxes,
                        color=roi["color"],
                        linewidth=0.85,
                        alpha=0.88,
                        zorder=6,
                    )
                    ax_main.add_artist(conn)

            if layout == "bottom-strip":
                patch_axes = []
                for roi_idx, roi in enumerate(rois):
                    ax_p = fig.add_subplot(inner_gs[1, roi_idx])
                    ax_p.imshow(patches[roi_idx], interpolation="nearest")
                    _style_border_spines(ax_p, roi["color"], patch_lw)
                    patch_axes.append(ax_p)
                if metrics and patch_axes:
                    x0_f = min(pa.get_position().x0 for pa in patch_axes)
                    x1_f = max(pa.get_position().x1 for pa in patch_axes)
                    y0_f = min(pa.get_position().y0 for pa in patch_axes)
                    fig.text(
                        0.5 * (x0_f + x1_f),
                        max(0.018, y0_f - 0.018),
                        metrics,
                        ha="center",
                        va="top",
                        fontsize=7.2,
                        color="#374151",
                    )
            elif metrics:
                ax_main.set_xlabel(metrics, fontsize=7.2, color="#374151", labelpad=5.0)

    if title:
        fig.suptitle(
            title,
            fontsize=11.0,
            fontweight="bold",
            color="#111827",
            y=0.965,
        )

    layout_audit = _figure_audit.audit_figure_layout(fig, min_font_pt=5.5)

    out_base_path = Path(out_base)
    out_base_path.parent.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, str] = {}
    for fmt in formats:
        fmt_clean = str(fmt).strip().lower().lstrip(".")
        if fmt_clean not in ("png", "pdf", "svg"):
            raise ValueError(f"不支持的输出格式：{fmt!r}（可选：png / pdf / svg）")
        out_file = out_base_path.with_suffix(f".{fmt_clean}")
        save_kwargs: dict[str, Any] = {"facecolor": "white"}
        if fmt_clean == "png":
            save_kwargs["dpi"] = dpi
        fig.savefig(out_file, format=fmt_clean, **save_kwargs)
        outputs[fmt_clean] = str(out_file)

    return {
        "ok": True,
        "outputs": outputs,
        "layout": layout,
        "item_count": total_items,
        "roi_count": len(rois),
        "layout_audit": layout_audit,
    }
