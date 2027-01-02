"""顶刊级科研复合图组图器（Nature / Science / Cell / IEEE / 中文学位论文物理栏宽、异源子图统一排布、零遮挡角标、自动反色比例尺与印刷 DPI 预检）。"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
from pathlib import Path
from typing import Any

try:
    pass
except ImportError:  # pragma: no cover
    pass
class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None:
            import importlib
            try:
                self._mod = importlib.import_module(self._name)
            except ImportError:
                if self._name == "pymupdf": self._mod = importlib.import_module("fitz")
                else: raise
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
np = _LazyModule("numpy")
pymupdf = _LazyModule("pymupdf")
Image = _LazyModule("PIL.Image")
ImageOps = _LazyModule("PIL.ImageOps")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_figure_audit = _LazyModule("_figure_audit")
figure_chart = _LazyModule("figure_chart")
from palette import ALL_PALETTES, resolve_theme

MM_PER_INCH = 25.4
PT_TO_MM = 25.4 / 72.0

RASTER_EXTS: frozenset[str] = frozenset({
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff",
})
VECTOR_EXTS: frozenset[str] = frozenset({".pdf", ".svg"})

VALID_LABEL_STYLES: frozenset[str] = frozenset({
    "lowercase-bold",
    "uppercase-bold",
    "paren-lower",
    "none",
})
VALID_LABEL_POSITIONS: frozenset[str] = frozenset({"outside", "inside"})
VALID_SCALE_BAR_LOCS: frozenset[str] = frozenset({
    "lower right",
    "lower left",
    "upper right",
    "upper left",
})

# 11 套顶级学术期刊与中文学位论文精确物理栏宽预设
JOURNAL_PRESETS: dict[str, dict[str, Any]] = {
    "nature-single": {
        "width_mm": 89.0,
        "max_height_mm": 247.0,
        "label_style": "lowercase-bold",
        "font_pt": 8.0,
        "desc": "Nature 单栏图（89 mm）",
    },
    "nature-1.5": {
        "width_mm": 120.0,
        "max_height_mm": 247.0,
        "label_style": "lowercase-bold",
        "font_pt": 8.0,
        "desc": "Nature 1.5 栏图（120 mm）",
    },
    "nature-double": {
        "width_mm": 183.0,
        "max_height_mm": 247.0,
        "label_style": "lowercase-bold",
        "font_pt": 8.0,
        "desc": "Nature 通栏双栏图（183 mm）",
    },
    "science-single": {
        "width_mm": 55.0,
        "max_height_mm": 230.0,
        "label_style": "uppercase-bold",
        "font_pt": 8.0,
        "desc": "Science 单栏图（55 mm）",
    },
    "science-1.5": {
        "width_mm": 120.0,
        "max_height_mm": 230.0,
        "label_style": "uppercase-bold",
        "font_pt": 8.0,
        "desc": "Science 1.5 栏图（120 mm）",
    },
    "science-double": {
        "width_mm": 175.0,
        "max_height_mm": 230.0,
        "label_style": "uppercase-bold",
        "font_pt": 8.0,
        "desc": "Science 双栏图（175 mm）",
    },
    "cell-single": {
        "width_mm": 85.0,
        "max_height_mm": 230.0,
        "label_style": "uppercase-bold",
        "font_pt": 8.0,
        "desc": "Cell 单栏图（85 mm）",
    },
    "cell-double": {
        "width_mm": 174.0,
        "max_height_mm": 230.0,
        "label_style": "uppercase-bold",
        "font_pt": 8.0,
        "desc": "Cell 双栏图（174 mm）",
    },
    "ieee-single": {
        "width_mm": 88.9,
        "max_height_mm": 235.0,
        "label_style": "paren-lower",
        "font_pt": 8.0,
        "desc": "IEEE 单栏图（3.5 in / 88.9 mm）",
    },
    "ieee-double": {
        "width_mm": 181.9,
        "max_height_mm": 235.0,
        "label_style": "paren-lower",
        "font_pt": 8.0,
        "desc": "IEEE 通栏双栏图（7.16 in / 181.9 mm）",
    },
    "cn-thesis": {
        "width_mm": 150.0,
        "max_height_mm": 225.0,
        "label_style": "paren-lower",
        "font_pt": 9.0,
        "desc": "中文学位论文 A4 净版心（150 mm）",
    },
}


def _index_to_letters(idx: int) -> str:
    """将 0-based 面板序号转为字母序列（0->a, 25->z, 26->aa）。"""
    n = idx
    chars: list[str] = []
    while True:
        chars.append(chr(ord("a") + (n % 26)))
        n = n // 26 - 1
        if n < 0:
            break
    return "".join(reversed(chars))


def _format_panel_label(idx: int, explicit_label: str | None, label_style: str) -> str:
    """按期刊规范生成或格式化面板角标。"""
    if label_style == "none":
        return ""
    if explicit_label is not None and str(explicit_label).strip() != "":
        return str(explicit_label).strip()
    letters = _index_to_letters(idx)
    if label_style == "uppercase-bold":
        return letters.upper()
    if label_style == "paren-lower":
        return f"({letters})"
    return letters


def _resolve_panel_path(raw_path: str, base_dir: Path | None) -> Path:
    """解析面板文件路径，优先相对 base_dir 解析。"""
    p = Path(raw_path)
    if p.is_absolute():
        return p
    if base_dir is not None:
        candidate = (base_dir / p).resolve()
        if candidate.exists():
            return candidate
    return p.resolve()


def _apply_crop(img: Image.Image, crop: Any) -> Image.Image:
    """按归一化比例 [left, top, right, bottom] 裁剪图像。"""
    if not crop:
        return img
    if not isinstance(crop, (list, tuple)) or len(crop) != 4:
        raise ValueError(f"crop 必须为长度 4 的归一化比例列表 [l, t, r, b]，收到: {crop!r}")
    lf, tf, rf, bf = (float(v) for v in crop)
    if not (0.0 <= lf < rf <= 1.0 and 0.0 <= tf < bf <= 1.0):
        raise ValueError(f"crop 比例越界，须满足 0 <= l < r <= 1 且 0 <= t < b <= 1，收到: {crop!r}")
    w, h = img.size
    x0 = max(0, min(w - 1, int(round(lf * w))))
    y0 = max(0, min(h - 1, int(round(tf * h))))
    x1 = max(x0 + 1, min(w, int(round(rf * w))))
    y1 = max(y0 + 1, min(h, int(round(bf * h))))
    return img.crop((x0, y0, x1, y1))


def _load_panel_image(
    panel: dict[str, Any],
    *,
    dpi: int,
    palette_name: str,
    base_dir: Path | None,
    tmp_dir: Path,
    panel_idx: int,
) -> tuple[np.ndarray, int, int, str, str, dict[str, Any] | None]:
    """加载异源子图（光栅图 / PDF·SVG 矢量 / .chart.json 或内联 chart_spec），返回 (rgba_or_rgb_array, w, h, source_str, source_kind, chart_meta)。"""
    raw_path = panel.get("path")
    inline_chart = panel.get("chart_spec")
    inline_pathway = panel.get("pathway_spec")
    is_pathway_type = str(panel.get("type") or "").strip().lower() == "pathway"
    render_dpi = max(int(dpi), 300)

    if inline_pathway is not None or (is_pathway_type and inline_chart is None and not raw_path):
        pw_spec = inline_pathway if inline_pathway is not None else panel
        if not isinstance(pw_spec, dict):
            raise ValueError(f"面板 {panel_idx} 的 pathway_spec 必须为字典对象。")
        import pathway_diagram  # noqa: PLC0415

        pw_out = tmp_dir / f"inline_pathway_{panel_idx}"
        res = pathway_diagram.render_pathway_diagram(
            pw_spec,
            pw_out,
            formats=("svg", "png"),
            dpi=render_dpi,
        )
        outputs = res.get("outputs") if isinstance(res, dict) else None
        png_cand = (outputs or {}).get("png") if isinstance(outputs, dict) else None
        svg_cand = (outputs or {}).get("svg") if isinstance(outputs, dict) else None
        if png_cand and Path(png_cand).is_file():
            with Image.open(png_cand) as im:
                img = im.convert("RGBA") if im.mode in ("RGBA", "LA", "PA") else im.convert("RGB")
                img = _apply_crop(img, panel.get("crop"))
                arr = np.asarray(img)
        elif svg_cand and Path(svg_cand).is_file():
            doc = pymupdf.open(str(svg_cand))
            try:
                page = doc[0]
                pix = page.get_pixmap(dpi=render_dpi, alpha=True)
                img = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
                img = _apply_crop(img, panel.get("crop"))
                arr = np.asarray(img)
            finally:
                doc.close()
        else:
            raise ValueError(
                f"面板 {panel_idx} 的 pathway_diagram.render_pathway_diagram 未返回有效的 png/svg 输出。"
            )
        pw_meta = {
            "chart_type": "pathway",
            "stats_results": res.get("stats_results", []) if isinstance(res, dict) else [],
            "diagram_layouts": res.get("diagram_layouts", []) if isinstance(res, dict) else [],
        }
        return arr, int(arr.shape[1]), int(arr.shape[0]), "inline:pathway_spec", "pathway", pw_meta

    if inline_chart is not None:
        if not isinstance(inline_chart, dict):
            raise ValueError(f"面板 {panel_idx} 的 chart_spec 必须为字典对象。")
        chart_out = tmp_dir / f"inline_chart_{panel_idx}"
        res = figure_chart.render_figure(
            inline_chart,
            chart_out,
            formats=("png",),
            dpi=render_dpi,
            palette_name=inline_chart.get("palette") or palette_name,
        )
        png_path = Path(res["outputs"]["png"])
        with Image.open(png_path) as im:
            img = im.convert("RGBA") if im.mode in ("RGBA", "LA", "PA") else im.convert("RGB")
            img = _apply_crop(img, panel.get("crop"))
            arr = np.asarray(img)
        chart_meta = {
            "chart_type": str(inline_chart.get("type", "multipanel" if "panels" in inline_chart else "line")).lower(),
            "stats_results": res.get("stats_results", []),
            "diagram_layouts": res.get("diagram_layouts", []),
        }
        return arr, int(arr.shape[1]), int(arr.shape[0]), "inline:chart_spec", "chart", chart_meta

    if not raw_path:
        raise ValueError(f"面板 {panel_idx} 缺少 path 或 chart_spec。")

    resolved = _resolve_panel_path(str(raw_path), base_dir)
    if not resolved.is_file():
        raise FileNotFoundError(f"面板 {panel_idx} 源文件不存在: {resolved}")

    name_lower = resolved.name.lower()
    ext = resolved.suffix.lower()

    if name_lower.endswith(".chart.json"):
        chart_spec = json.loads(resolved.read_text(encoding="utf-8-sig"))
        if not isinstance(chart_spec, dict):
            raise ValueError(f"图表配置文件内容须为 JSON 对象: {resolved}")
        chart_out = tmp_dir / f"file_chart_{panel_idx}"
        res = figure_chart.render_figure(
            chart_spec,
            chart_out,
            formats=("png",),
            dpi=render_dpi,
            palette_name=chart_spec.get("palette") or palette_name,
        )
        png_path = Path(res["outputs"]["png"])
        with Image.open(png_path) as im:
            img = im.convert("RGBA") if im.mode in ("RGBA", "LA", "PA") else im.convert("RGB")
            img = _apply_crop(img, panel.get("crop"))
            arr = np.asarray(img)
        chart_meta = {
            "chart_type": str(chart_spec.get("type", "multipanel" if "panels" in chart_spec else "line")).lower(),
            "stats_results": res.get("stats_results", []),
            "diagram_layouts": res.get("diagram_layouts", []),
        }
        return arr, int(arr.shape[1]), int(arr.shape[0]), str(resolved), "chart", chart_meta

    if ext in VECTOR_EXTS:
        page_idx = int(panel.get("page", 0))
        doc = pymupdf.open(str(resolved))
        try:
            if page_idx < 0 or page_idx >= len(doc):
                raise ValueError(f"面板 {panel_idx} 页码越界: page={page_idx}, 总页数={len(doc)}")
            page = doc[page_idx]
            pix = page.get_pixmap(dpi=render_dpi, alpha=True)
            img = Image.frombytes("RGBA", (pix.width, pix.height), pix.samples)
            img = _apply_crop(img, panel.get("crop"))
            arr = np.asarray(img)
        finally:
            doc.close()
        return arr, int(arr.shape[1]), int(arr.shape[0]), str(resolved), "vector", None

    if ext in RASTER_EXTS:
        with Image.open(resolved) as raw_im:
            im = ImageOps.exif_transpose(raw_im)
            has_alpha = im.mode in ("RGBA", "LA", "PA") or ("transparency" in im.info)
            img = im.convert("RGBA" if has_alpha else "RGB")
            img = _apply_crop(img, panel.get("crop"))
            arr = np.asarray(img)
        return arr, int(arr.shape[1]), int(arr.shape[0]), str(resolved), "raster", None

    raise ValueError(f"面板 {panel_idx} 不支持的文件扩展名 {ext!r}: {resolved}")


def _assign_grid_positions(
    panels: list[dict[str, Any]],
    rows_hint: int | None,
    cols_hint: int | None,
) -> tuple[int, int, list[tuple[int, int, int, int]]]:
    """为所有面板解析或自动填充 (row, col, rowspan, colspan)，返回 (rows, cols, placements)。"""
    n = len(panels)
    if n == 0:
        raise ValueError("panels 不能为空。")

    explicit_max_col = 0
    for p in panels:
        if p.get("col") is not None:
            c = int(p["col"])
            cs = max(1, int(p.get("colspan", 1)))
            explicit_max_col = max(explicit_max_col, c + cs)

    if cols_hint is not None and int(cols_hint) > 0:
        cols = max(int(cols_hint), explicit_max_col)
    elif explicit_max_col > 0:
        cols = explicit_max_col
    else:
        cols = 2 if n >= 2 else 1

    occupied: set[tuple[int, int]] = set()
    placements: list[tuple[int, int, int, int] | None] = [None] * n

    # 第一轮：锁定显式指定行列的面板
    for idx, p in enumerate(panels):
        if p.get("row") is not None and p.get("col") is not None:
            r = int(p["row"])
            c = int(p["col"])
            rs = max(1, int(p.get("rowspan", 1)))
            cs = max(1, int(p.get("colspan", 1)))
            if r < 0 or c < 0:
                raise ValueError(f"面板 {idx} 的 row/col 不能为负数: ({r}, {c})")
            if c + cs > cols:
                cols = c + cs
            placements[idx] = (r, c, rs, cs)
            for dr in range(rs):
                for dc in range(cs):
                    occupied.add((r + dr, c + dc))

    # 第二轮：自动按从左到右、从上到下填入未指定位置的面板
    for idx, p in enumerate(panels):
        if placements[idx] is not None:
            continue
        rs = max(1, int(p.get("rowspan", 1)))
        cs = max(1, int(p.get("colspan", 1)))
        if cs > cols:
            cols = cs
        placed = False
        r = 0
        while not placed:
            for c in range(0, cols - cs + 1):
                conflict = any((r + dr, c + dc) in occupied for dr in range(rs) for dc in range(cs))
                if not conflict:
                    placements[idx] = (r, c, rs, cs)
                    for dr in range(rs):
                        for dc in range(cs):
                            occupied.add((r + dr, c + dc))
                    placed = True
                    break
            r += 1

    final_placements = [pl for pl in placements if pl is not None]
    needed_rows = max(r + rs for r, _c, rs, _cs in final_placements)
    if rows_hint is not None and int(rows_hint) > 0:
        rows = max(int(rows_hint), needed_rows)
    else:
        rows = max(needed_rows, math.ceil(n / cols))
    return rows, cols, final_placements


def _normalize_ratios(raw: Any, count: int) -> list[float]:
    """规范化行/列权重列表。"""
    if not raw or not isinstance(raw, (list, tuple)):
        return [1.0] * count
    vals = [max(0.05, float(v)) for v in raw[:count]]
    if len(vals) < count:
        vals.extend([1.0] * (count - len(vals)))
    return vals


def _compute_row_heights_mm(
    *,
    rows: int,
    col_widths_mm: list[float],
    placements: list[tuple[int, int, int, int]],
    src_sizes: list[tuple[int, int]],
    gap_mm: float,
    header_mm: float,
    row_ratios_raw: Any,
    explicit_height_mm: float | None,
    margin_mm: float,
    suptitle_mm: float,
) -> tuple[list[float], float]:
    """根据子图原始纵横比与列宽自动推导各行物理毫米高度，确保零拉伸变形。"""
    total_row_gap = gap_mm * max(0, rows - 1)
    if explicit_height_mm is not None:
        h_mm = float(explicit_height_mm)
        avail_h = h_mm - 2.0 * margin_mm - suptitle_mm - total_row_gap
        if avail_h <= 1.0:
            raise ValueError(f"显式 height_mm={h_mm} 过小，扣除边距与行距后无可用绘图高度。")
        rr = _normalize_ratios(row_ratios_raw, rows)
        rr_sum = sum(rr)
        row_heights = [avail_h * (v / rr_sum) for v in rr]
        return row_heights, h_mm

    # 计算每个面板在其网格宽度下保持原始纵横比所需的最小单元格总高（含 header_mm）
    needed_heights: list[float] = []
    for (r, c, rs, cs), (src_w, src_h) in zip(placements, src_sizes):
        cell_w = sum(col_widths_mm[c : c + cs]) + gap_mm * (cs - 1)
        nat_img_h = cell_w * (float(src_h) / max(1.0, float(src_w)))
        needed_heights.append(nat_img_h + header_mm)

    if row_ratios_raw:
        rr = _normalize_ratios(row_ratios_raw, rows)
        scale = 0.0
        for (r, _c, rs, _cs), need_h in zip(placements, needed_heights):
            span_ratio = sum(rr[r : r + rs])
            span_gap = gap_mm * (rs - 1)
            req_scale = max(10.0, (need_h - span_gap) / max(1e-6, span_ratio))
            scale = max(scale, req_scale)
        row_heights = [scale * v for v in rr]
    else:
        row_heights = [0.0] * rows
        # 先按单行面板确立基准行高
        for (r, _c, rs, _cs), need_h in zip(placements, needed_heights):
            if rs == 1:
                row_heights[r] = max(row_heights[r], need_h)
        # 对尚未由单行面板覆盖的行，按跨行面板均分初始化
        for (r, _c, rs, _cs), need_h in zip(placements, needed_heights):
            if rs > 1:
                per_r = max(12.0, (need_h - gap_mm * (rs - 1)) / rs)
                for dr in range(rs):
                    if row_heights[r + dr] <= 0.0:
                        row_heights[r + dr] = per_r
        # 若跨行面板总高仍超过所跨行高之和，按比例补足差额
        for (r, _c, rs, _cs), need_h in zip(placements, needed_heights):
            if rs > 1:
                cur_span = sum(row_heights[r : r + rs]) + gap_mm * (rs - 1)
                if cur_span < need_h:
                    deficit = need_h - cur_span
                    base_sum = sum(row_heights[r : r + rs])
                    for dr in range(rs):
                        share = (row_heights[r + dr] / base_sum) if base_sum > 0 else (1.0 / rs)
                        row_heights[r + dr] += deficit * share
        # 兜底：避免空行出现 0 高度
        nonzero = [h for h in row_heights if h > 0.0]
        fallback_h = (sum(nonzero) / len(nonzero)) if nonzero else 45.0
        row_heights = [h if h > 0.0 else fallback_h for h in row_heights]

    total_h_mm = 2.0 * margin_mm + suptitle_mm + sum(row_heights) + total_row_gap
    return row_heights, total_h_mm


def _region_luminance(arr: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> float:
    """采样图像局部区域的平均感知亮度（0..1），用于自动反色判定。"""
    h, w = arr.shape[0], arr.shape[1]
    ix0 = max(0, min(w - 1, int(x0)))
    ix1 = max(ix0 + 1, min(w, int(x1)))
    iy0 = max(0, min(h - 1, int(y0)))
    iy1 = max(iy0 + 1, min(h, int(y1)))
    patch = arr[iy0:iy1, ix0:ix1, :3].astype(np.float64) / 255.0
    if patch.size == 0:
        return 1.0
    lum = 0.2126 * patch[..., 0] + 0.7152 * patch[..., 1] + 0.0722 * patch[..., 2]
    return float(np.mean(lum))


def _draw_scale_bar(
    ax: Any,
    arr: np.ndarray,
    cfg: dict[str, Any],
    *,
    font_pt: float,
    panel_label: str,
    warnings: list[dict[str, Any]],
) -> None:
    """在子图图像坐标系内绘制物理比例尺，支持局部亮度采样自动反色与安全宽度钳制。"""
    from matplotlib import patheffects
    from matplotlib.patches import Rectangle

    length = float(cfg.get("length", 0.0))
    if length <= 0.0:
        raise ValueError(f"面板 {panel_label} 的 scale_bar.length 必须大于 0。")
    unit = str(cfg.get("unit", "µm"))
    um_per_px = cfg.get("um_per_px")
    px_per_unit = cfg.get("px_per_unit")
    if um_per_px is not None:
        upp = float(um_per_px)
        if upp <= 0.0:
            raise ValueError(f"面板 {panel_label} 的 scale_bar.um_per_px 必须大于 0。")
        bar_px = length / upp
    elif px_per_unit is not None:
        ppu = float(px_per_unit)
        if ppu <= 0.0:
            raise ValueError(f"面板 {panel_label} 的 scale_bar.px_per_unit 必须大于 0。")
        bar_px = length * ppu
    else:
        raise ValueError(f"面板 {panel_label} 的 scale_bar 必须提供 um_per_px 或 px_per_unit。")

    src_h, src_w = int(arr.shape[0]), int(arr.shape[1])
    max_bar_px = src_w * 0.75
    if bar_px > max_bar_px:
        warnings.append({
            "code": "scale_bar_clamped",
            "severity": "warning",
            "panel": panel_label,
            "requested_px": round(bar_px, 1),
            "clamped_px": round(max_bar_px, 1),
            "message": f"面板 {panel_label} 比例尺像素宽度 ({bar_px:.1f}px) 超过子图宽 75%，已自动钳制为 {max_bar_px:.1f}px。",
        })
        bar_px = max_bar_px

    loc = str(cfg.get("loc", "lower right")).strip().lower()
    if loc not in VALID_SCALE_BAR_LOCS:
        loc = "lower right"

    pad_x = max(8.0, src_w * 0.045)
    pad_y = max(8.0, src_h * 0.045)
    bar_h = max(3.0, src_h * 0.016)
    label_clearance = max(14.0, src_h * 0.065)

    if loc == "lower right":
        x0 = max(pad_x, src_w - pad_x - bar_px)
        y0 = src_h - pad_y - bar_h
    elif loc == "lower left":
        x0 = pad_x
        y0 = src_h - pad_y - bar_h
    elif loc == "upper right":
        x0 = max(pad_x, src_w - pad_x - bar_px)
        y0 = pad_y + label_clearance
    else:  # upper left
        x0 = pad_x
        y0 = pad_y + label_clearance

    raw_color = str(cfg.get("color", "auto")).strip()
    if raw_color.lower() == "auto" or not raw_color:
        lum = _region_luminance(
            arr,
            int(x0 - pad_x * 0.3),
            int(y0 - label_clearance),
            int(x0 + bar_px + pad_x * 0.3),
            int(y0 + bar_h + pad_y * 0.3),
        )
        if lum < 0.5:
            fg_color = "#FFFFFF"
            shadow_color = "#000000"
        else:
            fg_color = "#141414"
            shadow_color = "#FFFFFF"
    else:
        fg_color = raw_color
        shadow_color = "#000000" if raw_color.upper() in ("#FFF", "#FFFFFF", "WHITE") else "#FFFFFF"

    rect = Rectangle(
        (x0, y0),
        bar_px,
        bar_h,
        facecolor=fg_color,
        edgecolor="none",
        zorder=6,
    )
    rect.set_path_effects([
        patheffects.SimplePatchShadow(offset=(0.6, -0.6), shadow_rgbFace=shadow_color, alpha=0.35),
        patheffects.Normal(),
    ])
    ax.add_patch(rect)

    label_text = f"{length:g} {unit}"
    txt = ax.text(
        x0 + bar_px / 2.0,
        y0 - max(2.0, bar_h * 0.6),
        label_text,
        ha="center",
        va="bottom",
        fontsize=max(6.5, font_pt - 0.6),
        fontweight="bold",
        color=fg_color,
        zorder=7,
    )
    txt.set_path_effects([
        patheffects.withStroke(linewidth=1.4, foreground=shadow_color, alpha=0.45),
    ])


def _escape_latex(text: str) -> str:
    """将普通文本安全转义为 LaTeX 表格单元格内容（杜绝裸 Unicode 数学符号与文本模式 </> 乱码）。"""
    s = str(text)
    special_map = {
        "\\": r"\textbackslash{}",
        "&": r"\&",
        "%": r"\%",
        "$": r"\$",
        "#": r"\#",
        "_": r"\_",
        "{": r"\{",
        "}": r"\}",
        "~": r"\textasciitilde{}",
        "^": r"\textasciicircum{}",
    }
    s = re.sub(r"[\\&%$#_{}~^]", lambda m: special_map[m.group(0)], s)

    # 使用占位符保护已进入数学模式的片段，彻底防止嵌套 $$ 或重复转义
    math_tokens: list[str] = []

    def _hold(latex_math: str) -> str:
        idx = len(math_tokens)
        math_tokens.append(latex_math)
        return f"\x00M{idx}\x00"

    # 先转换 P < 0.0001 / p < 0.001 / P > 0.05 等完整统计表达式
    s = re.sub(
        r"\b[Pp]\s*([<>])\s*([0-9]+(?:\.[0-9]+)?)",
        lambda m: _hold(f"$p {m.group(1)} {m.group(2)}$"),
        s,
    )

    unicode_math = [
        ("χ²", r"$\chi^2$"),
        ("χ", r"$\chi$"),
        ("²", r"$^2$"),
        ("κ", r"$\kappa$"),
        ("Δ", r"$\Delta$"),
        ("≥", r"$\ge$"),
        ("≤", r"$\le$"),
        ("±", r"$\pm$"),
        ("×", r"$\times$"),
        ("\u2212", r"$-$"),
    ]
    for sym, repl in unicode_math:
        if sym in s:
            s = s.replace(sym, _hold(repl))

    # 任何剩余文本模式中的 < / > 均转入数学模式，防止 OT1 编码渲染为 ¡ / ¿
    if "<" in s:
        s = s.replace("<", _hold("$<$"))
    if ">" in s:
        s = s.replace(">", _hold("$>$"))

    s = s.replace("–", "--")

    for idx, tok in enumerate(math_tokens):
        s = s.replace(f"\x00M{idx}\x00", tok)
    return s


def _escape_md_cell(text: str) -> str:
    """转义 Markdown 表格单元格中的管道符与换行。"""
    return str(text).replace("|", r"\|").replace("\n", " ")


def _format_p_text(p_val: Any, stars: str = "") -> str:
    """将 p 值与星标格式化为顶刊常用表达。"""
    if p_val is None:
        return stars or "—"
    try:
        pv = float(p_val)
    except (TypeError, ValueError):
        return str(p_val)
    if not math.isfinite(pv):
        return "—"
    if pv < 0.0001:
        base = "P < 0.0001"
    elif pv < 0.001:
        base = "P < 0.001"
    else:
        base = f"P = {pv:.4f}".rstrip("0").rstrip(".")
    return f"{base} ({stars})" if stars and stars != "ns" else base


def export_stats_summary_table(
    panel_results: list[dict[str, Any]],
    *,
    out_md: Path | str | None = None,
    out_tex: Path | str | None = None,
    caption: str = "复合图各面板核心统计指标汇总",
) -> dict[str, Any]:
    """遍历复合图各面板捕获的统计元数据，提炼结构化汇总表并导出 Markdown 与 LaTeX booktabs 三线表。"""
    columns = ["面板", "指标项", "检验/评估方法", "统计量/估值 (95% CI)", "显著性/P值"]
    rows: list[dict[str, str]] = []

    def _add_row(panel_tag: str, metric: str, method: str, estimate_ci: str, p_text: str) -> None:
        rows.append({
            "panel": panel_tag,
            "metric": metric,
            "method": method,
            "estimate_ci": estimate_ci,
            "p_value": p_text,
        })

    for idx, p_res in enumerate(panel_results or []):
        panel_tag = str(p_res.get("label") or f"Panel {idx + 1}").strip()
        raw_stats = p_res.get("stats_results")
        if raw_stats is None and p_res.get("stats") is not None:
            raw_stats = [p_res["stats"]]
        if not raw_stats:
            continue
        stats_list = raw_stats if isinstance(raw_stats, list) else [raw_stats]

        for st in stats_list:
            if not isinstance(st, dict):
                continue

            # 1) ROC / PR 曲线
            if st.get("type") in ("roc", "pr") and isinstance(st.get("models"), list):
                kind = str(st["type"]).lower()
                for m in st["models"]:
                    m_label = str(m.get("label") or "Model")
                    if kind == "roc":
                        val = float(m.get("auc", 0.0))
                        ci = m.get("auc_ci")
                        est_s = (
                            f"AUC = {val:.3f} ({float(ci[0]):.3f}–{float(ci[1]):.3f})"
                            if isinstance(ci, (list, tuple)) and len(ci) == 2
                            else f"AUC = {val:.3f}"
                        )
                        opt = m.get("optimal") or {}
                        p_s = f"Youden J = {float(opt['youden_j']):.3f}" if "youden_j" in opt else "—"
                        _add_row(panel_tag, f"{m_label} (ROC-AUC)", "ROC 曲线 / 分层 Bootstrap", est_s, p_s)
                    else:
                        val = float(m.get("ap", 0.0))
                        ci = m.get("ap_ci")
                        est_s = (
                            f"AP = {val:.3f} ({float(ci[0]):.3f}–{float(ci[1]):.3f})"
                            if isinstance(ci, (list, tuple)) and len(ci) == 2
                            else f"AP = {val:.3f}"
                        )
                        opt = m.get("optimal") or {}
                        p_s = f"Best F1 = {float(opt['f1']):.3f}" if "f1" in opt else "—"
                        _add_row(panel_tag, f"{m_label} (PR-AP)", "PR 曲线 / 分层 Bootstrap", est_s, p_s)
                continue

            # 2) 混淆矩阵
            if "accuracy" in st and "cohen_kappa" in st:
                acc = float(st["accuracy"])
                mf1 = float(st.get("macro_f1", 0.0))
                wf1 = float(st.get("weighted_f1", 0.0))
                kappa = float(st["cohen_kappa"])
                total_n = st.get("total")
                metric_lbl = f"混淆矩阵总体评估 (n={total_n})" if total_n is not None else "混淆矩阵总体评估"
                est_s = f"Acc = {acc:.3f}, Macro-F1 = {mf1:.3f}, Weighted-F1 = {wf1:.3f}, κ = {kappa:.3f}"
                _add_row(panel_tag, metric_lbl, "多分类混淆矩阵评估", est_s, "—")
                continue

            # 3) 森林图
            if "measure" in st and "n_items" in st:
                measure = str(st["measure"])
                n_items = int(st["n_items"])
                summary = st.get("summary")
                if isinstance(summary, dict) and summary.get("estimate") is not None:
                    s_lbl = str(summary.get("label") or "Overall")
                    est = float(summary["estimate"])
                    lo = summary.get("ci_low")
                    hi = summary.get("ci_high")
                    est_s = (
                        f"{measure} = {est:.2f} ({float(lo):.2f}–{float(hi):.2f})"
                        if lo is not None and hi is not None
                        else f"{measure} = {est:.2f}"
                    )
                    p_s = _format_p_text(summary.get("p_value"))
                    _add_row(panel_tag, f"{s_lbl} (k={n_items})", f"Meta 分析 / 森林图 ({measure})", est_s, p_s)
                else:
                    _add_row(panel_tag, f"研究集合 (k={n_items})", f"森林图 ({measure})", f"k = {n_items}", "—")
                continue

            # 4) 火山图
            if "up_count" in st and "down_count" in st:
                up_c = int(st["up_count"])
                dn_c = int(st["down_count"])
                ns_c = int(st.get("ns_count", 0))
                tot_c = int(st.get("total", up_c + dn_c + ns_c))
                fc_th = float(st.get("fc_thresh", 1.0))
                p_th = float(st.get("p_thresh", 0.05))
                _add_row(
                    panel_tag,
                    f"差异表达筛选 (n={tot_c})",
                    f"火山图阈值 (|log2FC| ≥ {fc_th:g}, P < {p_th:g})",
                    f"上调 {up_c}, 下调 {dn_c}, 不显著 {ns_c}",
                    f"P < {p_th:g}",
                )
                continue

            # 5) 配对前后对比检验
            if "n_pairs" in st and "mean_diff" in st:
                names = st.get("names") or ["Before", "After"]
                n_pairs = int(st["n_pairs"])
                md = float(st["mean_diff"])
                ci_l = float(st.get("ci_low", md))
                ci_h = float(st.get("ci_high", md))
                es = float(st.get("effect_size", 0.0))
                es_name = str(st.get("effect_name") or "ES")
                method_used = str(st.get("method_used") or "paired")
                est_s = f"ΔMean = {md:+.3f} ({ci_l:+.3f}–{ci_h:+.3f}); {es_name} = {es:.3f}"
                p_s = _format_p_text(st.get("p_value"), str(st.get("stars") or ""))
                _add_row(panel_tag, f"{names[0]} vs {names[1]} (n={n_pairs})", method_used, est_s, p_s)
                continue

            # 6) 既有 stats_engine 多组检验（omnibus + pairwise 显著项）
            if isinstance(st.get("comparisons"), list) and "method_used" in st:
                omnibus = st.get("omnibus")
                if isinstance(omnibus, dict) and omnibus.get("p_value") is not None:
                    o_method = str(omnibus.get("method") or st.get("method_used"))
                    o_stat = omnibus.get("statistic")
                    est_s = f"stat = {float(o_stat):.3f}" if o_stat is not None else "—"
                    _add_row(panel_tag, "多组总体检验 (Omnibus)", o_method, est_s, _format_p_text(omnibus.get("p_value")))
                comps = st["comparisons"]
                sig_comps = [c for c in comps if c.get("significant")]
                chosen_comps = sig_comps if sig_comps else comps[:3]
                for c in chosen_comps:
                    ga = str(c.get("group_a") or "A")
                    gb = str(c.get("group_b") or "B")
                    es_n = str(c.get("effect_name") or "ES")
                    es_v = float(c.get("effect_size", 0.0))
                    c_method = str(c.get("method") or st.get("method_used"))
                    p_s = _format_p_text(c.get("p_adj", c.get("p_raw")), str(c.get("stars") or ""))
                    _add_row(panel_tag, f"{ga} vs {gb}", c_method, f"{es_n} = {es_v:.3f}", p_s)
                continue

            # 7) Kaplan-Meier 生存分析与 Log-Rank 检验
            if isinstance(st.get("logrank"), dict) and isinstance(st.get("groups"), list):
                lr = st["logrank"]
                chi2_v = float(lr.get("chi2", 0.0))
                df_v = int(lr.get("df", max(1, len(st["groups"]) - 1)))
                med_parts: list[str] = []
                for g in st["groups"]:
                    g_nm = str(g.get("label") or g.get("name") or "Group")
                    med = g.get("median_survival")
                    med_parts.append(f"{g_nm}: {float(med):.1f}" if med is not None else f"{g_nm}: NR")
                est_s = f"χ² = {chi2_v:.2f} (df={df_v}); Median: {', '.join(med_parts)}"
                _add_row(
                    panel_tag,
                    f"生存曲线组间比较 (k={len(st['groups'])})",
                    "Kaplan-Meier / Mantel-Haenszel Log-Rank",
                    est_s,
                    _format_p_text(lr.get("p_value"), str(lr.get("stars") or "")),
                )
                continue

            # 8) Bland-Altman 一致性检验
            if "bias" in st and "loa_upper" in st and "loa_lower" in st:
                bias_v = float(st["bias"])
                lo_v = float(st["loa_lower"])
                hi_v = float(st["loa_upper"])
                n_ba = int(st.get("n", 0))
                pct_in = float(st.get("within_loa_pct", 0.0))
                est_s = f"Bias = {bias_v:+.3f}; 95% LoA [{lo_v:+.3f}, {hi_v:+.3f}]; Within = {pct_in:.1f}%"
                pb_p = st.get("prop_bias_p")
                p_s = f"Prop. bias {_format_p_text(pb_p)}" if pb_p is not None else "—"
                _add_row(panel_tag, f"方法学一致性分析 (n={n_ba})", "Bland-Altman 95% LoA", est_s, p_s)
                continue

            # 9) PCA / 降维置信椭圆
            if isinstance(st.get("ellipses"), list) and "explained_variance_ratio" in st:
                evr = st.get("explained_variance_ratio")
                n_grp = len(st["ellipses"])
                if isinstance(evr, (list, tuple)) and len(evr) >= 2:
                    pc1_p = float(evr[0]) * 100.0
                    pc2_p = float(evr[1]) * 100.0
                    est_s = f"PC1 = {pc1_p:.1f}%, PC2 = {pc2_p:.1f}% (累计 {pc1_p + pc2_p:.1f}%)"
                else:
                    est_s = f"{n_grp} 个分组 95% 置信椭圆"
                _add_row(panel_tag, f"主成分降维分布 (k={n_grp})", "PCA / 95% χ² 置信椭圆", est_s, "—")
                continue

            # 10) 多阶桑基 / 冲积流向图
            if "n_stages" in st and "total_flow" in st:
                n_st = int(st["n_stages"])
                n_fl = int(st.get("n_flows", 0))
                tot_f = float(st["total_flow"])
                _add_row(panel_tag, f"多阶路径流量汇总 ({n_st} 阶)", "Sankey / 冲积流向分析", f"总流量 = {tot_f:g} ({n_fl} 条路径)", "—")

    # 组装 Markdown 表格
    md_lines = [
        f"| {' | '.join(columns)} |",
        "| " + " | ".join(["---"] * len(columns)) + " |",
    ]
    for r in rows:
        vals = [
            _escape_md_cell(r["panel"]),
            _escape_md_cell(r["metric"]),
            _escape_md_cell(r["method"]),
            _escape_md_cell(r["estimate_ci"]),
            _escape_md_cell(r["p_value"]),
        ]
        md_lines.append(f"| {' | '.join(vals)} |")
    md_text = "\n".join(md_lines) + "\n"

    # 组装 LaTeX booktabs + tabularx 三线表（自动折行防止 Overfull \hbox 超宽）
    tex_lines = [
        r"% 依赖宏包：\usepackage{booktabs,tabularx}",
        r"\begin{table}[htbp]",
        r"\centering",
        rf"\caption{{{_escape_latex(caption)}}}",
        r"\begin{tabularx}{\textwidth}{l l l X l}",
        r"\toprule",
        " & ".join(_escape_latex(c) for c in columns) + r" \\",
        r"\midrule",
    ]
    for r in rows:
        vals = [
            _escape_latex(r["panel"]),
            _escape_latex(r["metric"]),
            _escape_latex(r["method"]),
            _escape_latex(r["estimate_ci"]),
            _escape_latex(r["p_value"]),
        ]
        tex_lines.append(" & ".join(vals) + r" \\")
    tex_lines.extend([
        r"\bottomrule",
        r"\end{tabularx}",
        r"\end{table}",
    ])
    tex_text = "\n".join(tex_lines) + "\n"

    outputs: dict[str, str] = {}
    if out_md is not None:
        md_path = Path(out_md)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(md_text, encoding="utf-8")
        outputs["md"] = str(md_path)
    if out_tex is not None:
        tex_path = Path(out_tex)
        tex_path.parent.mkdir(parents=True, exist_ok=True)
        tex_path.write_text(tex_text, encoding="utf-8")
        outputs["tex"] = str(tex_path)

    return {
        "columns": columns,
        "rows": rows,
        "markdown": md_text,
        "latex": tex_text,
        "outputs": outputs,
    }


def compose_figure(
    spec: dict[str, Any],
    out_base: Path,
    *,
    journal: str | None = None,
    width_mm: float | None = None,
    dpi: int | None = None,
    formats: tuple[str, ...] = ("png", "pdf"),
    base_dir: Path | None = None,
    stats_table_md: Path | str | None = None,
    stats_table_tex: Path | str | None = None,
    audit_layout: bool = True,
    strict_layout: bool = False,
    sarif_out: str | Path | None = None,
    journal_preflight: str | None = None,
) -> dict[str, Any]:
    """按顶级期刊物理栏宽规范合成异源多面板科研复合图，导出高分辨率位图与矢量文件并执行印刷 DPI 预检。"""
    if not isinstance(spec, dict):
        raise ValueError("spec 必须为 JSON 字典对象。")

    raw_journal = journal if journal is not None else spec.get("journal")
    if raw_journal is not None:
        journal_key = str(raw_journal).strip().lower()
        if journal_key not in JOURNAL_PRESETS:
            raise ValueError(f"未知期刊预设 {journal_key!r}，可选：{', '.join(JOURNAL_PRESETS)}")
        preset = JOURNAL_PRESETS[journal_key]
    else:
        journal_key = "nature-double" if width_mm is None and spec.get("width_mm") is None else "custom"
        preset = JOURNAL_PRESETS["nature-double"]

    resolved_width_mm = float(
        width_mm if width_mm is not None else (spec.get("width_mm") if spec.get("width_mm") is not None else preset["width_mm"])
    )
    if resolved_width_mm <= 10.0:
        raise ValueError(f"width_mm 必须大于 10 mm，收到: {resolved_width_mm}")

    resolved_dpi = int(dpi if dpi is not None else spec.get("dpi", 300))
    if resolved_dpi < 72:
        raise ValueError(f"dpi 过低: {resolved_dpi}")

    max_height_mm = float(spec.get("max_height_mm", preset["max_height_mm"]))
    font_pt = float(spec.get("font_pt", preset["font_pt"]))
    label_style = str(spec.get("label_style") or preset["label_style"]).strip().lower()
    if label_style not in VALID_LABEL_STYLES:
        raise ValueError(f"未知 label_style {label_style!r}，可选：{', '.join(sorted(VALID_LABEL_STYLES))}")

    label_pos = str(spec.get("label_pos", "outside")).strip().lower()
    if label_pos not in VALID_LABEL_POSITIONS:
        raise ValueError(f"未知 label_pos {label_pos!r}，可选：{', '.join(sorted(VALID_LABEL_POSITIONS))}")

    pal_name = str(spec.get("palette") or "academic-paper").strip().lower()
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    gap_mm = max(0.0, float(spec.get("gap_mm", 4.0)))
    margin_mm = max(0.0, float(spec.get("margin_mm", 3.5)))
    min_dpi = float(spec.get("min_dpi", 250.0))
    suptitle = str(spec.get("suptitle") or "").strip()

    panels = spec.get("panels")
    if not isinstance(panels, list) or not panels:
        raise ValueError("spec['panels'] 必须为非空列表。")

    rows, cols, placements = _assign_grid_positions(
        panels,
        rows_hint=spec.get("rows"),
        cols_hint=spec.get("cols"),
    )

    col_ratios = _normalize_ratios(spec.get("col_ratios"), cols)
    content_w_mm = resolved_width_mm - 2.0 * margin_mm - gap_mm * max(0, cols - 1)
    if content_w_mm <= 5.0:
        raise ValueError(f"可用内容宽度过小 ({content_w_mm:.2f} mm)，请检查 width_mm / margin_mm / gap_mm。")
    col_ratio_sum = sum(col_ratios)
    col_widths_mm = [content_w_mm * (r / col_ratio_sum) for r in col_ratios]
    col_x_mm = [margin_mm + sum(col_widths_mm[:c]) + c * gap_mm for c in range(cols)]

    # 统一加载全部异源子图（在临时目录内完成内联 chart_spec 渲染）
    loaded_panels: list[tuple[np.ndarray, int, int, str, str, dict[str, Any] | None]] = []
    with tempfile.TemporaryDirectory(prefix="yf_composer_") as td:
        tmp_dir = Path(td)
        for idx, p in enumerate(panels):
            loaded_panels.append(
                _load_panel_image(
                    p,
                    dpi=resolved_dpi,
                    palette_name=pal_name,
                    base_dir=base_dir,
                    tmp_dir=tmp_dir,
                    panel_idx=idx,
                )
            )

    src_sizes = [(w, h) for (_arr, w, h, _src, _kind, _meta) in loaded_panels]

    # 判定是否需要单元格外部顶部标题栏（同行角标 Y 坐标绝对一致）
    has_outside_header = label_pos == "outside" and (
        label_style != "none" or any(str(p.get("title") or "").strip() for p in panels)
    )
    header_mm = max(4.2, font_pt * PT_TO_MM * 1.55 + 1.1) if has_outside_header else 0.0
    suptitle_mm = max(6.2, (font_pt + 2.0) * PT_TO_MM * 1.7 + 1.8) if suptitle else 0.0

    explicit_height_mm = spec.get("height_mm")
    row_heights_mm, resolved_height_mm = _compute_row_heights_mm(
        rows=rows,
        col_widths_mm=col_widths_mm,
        placements=placements,
        src_sizes=src_sizes,
        gap_mm=gap_mm,
        header_mm=header_mm,
        row_ratios_raw=spec.get("row_ratios"),
        explicit_height_mm=float(explicit_height_mm) if explicit_height_mm is not None else None,
        margin_mm=margin_mm,
        suptitle_mm=suptitle_mm,
    )

    warnings: list[dict[str, Any]] = []
    if resolved_height_mm > max_height_mm + 0.05:
        warnings.append({
            "code": "height_exceeds_journal_max",
            "severity": "warning",
            "height_mm": round(resolved_height_mm, 2),
            "max_height_mm": round(max_height_mm, 2),
            "message": f"整图物理高度 {resolved_height_mm:.1f} mm 超出期刊建议上限 {max_height_mm:.1f} mm。",
        })

    plt = figure_chart._configure_matplotlib(theme)
    plt.rcParams.update({
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
    })

    fig_w_in = resolved_width_mm / MM_PER_INCH
    fig_h_in = resolved_height_mm / MM_PER_INCH
    fig = plt.figure(figsize=(fig_w_in, fig_h_in), dpi=resolved_dpi, facecolor=theme["bg"])

    panel_reports: list[dict[str, Any]] = []
    label_pt = font_pt + 1.0

    try:
        if suptitle:
            sup_y = 1.0 - (margin_mm + suptitle_mm * 0.45) / resolved_height_mm
            fig.text(
                0.5,
                sup_y,
                suptitle,
                ha="center",
                va="center",
                fontsize=font_pt + 2.0,
                fontweight="bold",
                color=theme["ink"],
            )

        for idx, (panel, (r, c, rs, cs), (arr, src_w, src_h, src_str, src_kind, chart_meta)) in enumerate(
            zip(panels, placements, loaded_panels)
        ):
            cell_x_mm = col_x_mm[c]
            cell_w_mm = sum(col_widths_mm[c : c + cs]) + gap_mm * (cs - 1)
            cell_y_top_mm = margin_mm + suptitle_mm + sum(row_heights_mm[:r]) + r * gap_mm
            cell_h_mm = sum(row_heights_mm[r : r + rs]) + gap_mm * (rs - 1)

            slot_x_mm = cell_x_mm
            slot_w_mm = cell_w_mm
            slot_y_top_mm = cell_y_top_mm + header_mm
            slot_h_mm = max(1.0, cell_h_mm - header_mm)

            img_aspect = float(src_w) / max(1.0, float(src_h))
            slot_aspect = slot_w_mm / max(1e-6, slot_h_mm)
            if img_aspect >= slot_aspect:
                placed_w_mm = slot_w_mm
                placed_h_mm = slot_w_mm / img_aspect
            else:
                placed_h_mm = slot_h_mm
                placed_w_mm = slot_h_mm * img_aspect

            placed_x_mm = slot_x_mm + (slot_w_mm - placed_w_mm) / 2.0
            valign = str(panel.get("valign") or ("top" if label_pos == "outside" else "center")).strip().lower()
            if valign == "top":
                placed_y_top_mm = slot_y_top_mm
            elif valign == "bottom":
                placed_y_top_mm = slot_y_top_mm + (slot_h_mm - placed_h_mm)
            else:
                placed_y_top_mm = slot_y_top_mm + (slot_h_mm - placed_h_mm) / 2.0

            left_norm = placed_x_mm / resolved_width_mm
            bottom_norm = 1.0 - (placed_y_top_mm + placed_h_mm) / resolved_height_mm
            w_norm = placed_w_mm / resolved_width_mm
            h_norm = placed_h_mm / resolved_height_mm

            ax = fig.add_axes([left_norm, bottom_norm, w_norm, h_norm])
            ax.imshow(arr, aspect="equal", interpolation="antialiased")
            ax.set_xlim(0, src_w)
            ax.set_ylim(src_h, 0)
            ax.set_xticks([])
            ax.set_yticks([])

            show_border = bool(panel.get("border", False))
            for spine in ax.spines.values():
                if show_border:
                    spine.set_visible(True)
                    spine.set_linewidth(0.6)
                    spine.set_edgecolor(theme["semantic"]["border_subtle"])
                else:
                    spine.set_visible(False)

            label_text = _format_panel_label(idx, panel.get("label"), label_style)
            title_text = str(panel.get("title") or "").strip()

            if label_pos == "outside":
                # 严格按单元格左上角对齐：同行 Y 坐标一致、同列 X 坐标一致
                header_y_norm = 1.0 - (cell_y_top_mm + header_mm * 0.52) / resolved_height_mm
                if label_text:
                    fig.text(
                        cell_x_mm / resolved_width_mm,
                        header_y_norm,
                        label_text,
                        ha="left",
                        va="center",
                        fontsize=label_pt,
                        fontweight="bold",
                        color=theme["ink"],
                    )
                if title_text:
                    label_offset_mm = (len(label_text) * label_pt * PT_TO_MM * 0.68 + 1.8) if label_text else 0.0
                    fig.text(
                        (cell_x_mm + label_offset_mm) / resolved_width_mm,
                        header_y_norm,
                        title_text,
                        ha="left",
                        va="center",
                        fontsize=font_pt,
                        fontweight="normal",
                        color=theme["semantic"]["text_secondary"],
                    )
            else:
                # inside 模式：根据左上角局部亮度自动反色微圆角胶囊底托
                if label_text:
                    corner_lum = _region_luminance(arr, 0, 0, max(16, int(src_w * 0.18)), max(16, int(src_h * 0.15)))
                    pill_bg = "#FFFFFF" if corner_lum < 0.5 else "#141414"
                    pill_fg = "#141414" if corner_lum < 0.5 else "#FFFFFF"
                    ax.text(
                        0.024,
                        0.968,
                        label_text,
                        transform=ax.transAxes,
                        ha="left",
                        va="top",
                        fontsize=label_pt,
                        fontweight="bold",
                        color=pill_fg,
                        bbox={
                            "boxstyle": "round,pad=0.22,rounding_size=0.18",
                            "facecolor": pill_bg,
                            "edgecolor": "none",
                            "alpha": 0.88,
                        },
                        zorder=8,
                    )

            scale_bar_cfg = panel.get("scale_bar")
            has_scale_bar = isinstance(scale_bar_cfg, dict) and bool(scale_bar_cfg)
            if has_scale_bar:
                _draw_scale_bar(
                    ax,
                    arr,
                    scale_bar_cfg,
                    font_pt=font_pt,
                    panel_label=label_text or f"#{idx + 1}",
                    warnings=warnings,
                )

            placed_w_in = placed_w_mm / MM_PER_INCH
            placed_h_in = placed_h_mm / MM_PER_INCH
            effective_dpi = round(min(src_w / max(1e-6, placed_w_in), src_h / max(1e-6, placed_h_in)), 1)
            low_res = False
            if src_kind == "raster":
                if effective_dpi < 150.0:
                    low_res = True
                    warnings.append({
                        "code": "low_effective_dpi",
                        "severity": "error",
                        "panel": label_text or f"#{idx + 1}",
                        "effective_dpi": effective_dpi,
                        "min_dpi": min_dpi,
                        "message": f"面板 {label_text or f'#{idx + 1}'} 有效印刷分辨率仅 {effective_dpi:.1f} DPI（低于 150 DPI 严重阈值），印刷将明显模糊。",
                    })
                elif effective_dpi < min_dpi:
                    low_res = True
                    warnings.append({
                        "code": "low_effective_dpi",
                        "severity": "warning",
                        "panel": label_text or f"#{idx + 1}",
                        "effective_dpi": effective_dpi,
                        "min_dpi": min_dpi,
                        "message": f"面板 {label_text or f'#{idx + 1}'} 有效印刷分辨率为 {effective_dpi:.1f} DPI（低于建议印刷阈值 {min_dpi:.0f} DPI）。",
                    })

            report_entry: dict[str, Any] = {
                "label": label_text,
                "source": src_str,
                "source_kind": src_kind,
                "row": r,
                "col": c,
                "rowspan": rs,
                "colspan": cs,
                "placed_mm": [round(placed_w_mm, 2), round(placed_h_mm, 2)],
                "src_px": [src_w, src_h],
                "effective_dpi": effective_dpi,
                "low_res": low_res,
                "has_scale_bar": has_scale_bar,
            }
            if chart_meta is not None:
                report_entry["chart_type"] = chart_meta.get("chart_type")
                report_entry["stats_results"] = chart_meta.get("stats_results", [])
                report_entry["diagram_layouts"] = chart_meta.get("diagram_layouts", [])
            panel_reports.append(report_entry)

        out_base = Path(out_base)
        out_base.parent.mkdir(parents=True, exist_ok=True)
        layout_audit: dict[str, Any] | None = None
        preflight_result: dict[str, Any] | None = None
        resolved_preflight = journal_preflight if journal_preflight is not None else spec.get("journal_preflight")
        if audit_layout or strict_layout or sarif_out is not None:
            layout_audit = _figure_audit.audit_figure_layout(fig)
        if resolved_preflight:
            preflight_result = _figure_audit.preflight_journal_figure(
                fig,
                journal=str(resolved_preflight),
            )
        if sarif_out is not None:
            merged_issues: list[dict[str, Any]] = []
            if layout_audit is not None:
                merged_issues.extend(layout_audit.get("issues", []))
            if preflight_result is not None:
                merged_issues.extend(preflight_result.get("issues", []))
            _figure_audit.export_figure_audit_sarif(
                {"issues": merged_issues},
                Path(sarif_out),
                artifact_uri=str(out_base),
            )
        if strict_layout and layout_audit is not None and int(layout_audit.get("error_count", 0)) > 0:
            err_msgs = [
                str(item.get("message") or item.get("detail") or item.get("code"))
                for item in layout_audit.get("issues", [])
                if item.get("severity") == "error"
            ]
            raise ValueError(
                f"复合图布局审计未通过（{len(err_msgs)} 项错误）：" + "; ".join(err_msgs[:5])
            )
        outputs: dict[str, str] = {}
        for fmt in formats:
            fmt_clean = fmt.strip().lower().lstrip(".")
            if not fmt_clean:
                continue
            target = out_base.with_suffix(f".{fmt_clean}")
            # 严禁使用 bbox_inches="tight"，确保导出物理栏宽与像素尺寸严格符合期刊规范
            save_kwargs: dict[str, Any] = {"facecolor": theme["bg"], "edgecolor": "none"}
            if fmt_clean in ("png", "jpg", "jpeg", "tif", "tiff"):
                save_kwargs["dpi"] = resolved_dpi
            fig.savefig(target, **save_kwargs)
            outputs[fmt_clean] = str(target)
    finally:
        plt.close(fig)

    pixel_w = int(round(fig_w_in * resolved_dpi))
    pixel_h = int(round(fig_h_in * resolved_dpi))
    if "png" in outputs and Path(outputs["png"]).is_file():
        with Image.open(outputs["png"]) as out_im:
            pixel_w, pixel_h = out_im.size

    resolved_md = stats_table_md if stats_table_md is not None else spec.get("stats_table_md")
    resolved_tex = stats_table_tex if stats_table_tex is not None else spec.get("stats_table_tex")
    stats_export = export_stats_summary_table(
        panel_reports,
        out_md=resolved_md,
        out_tex=resolved_tex,
        caption=suptitle or "复合图各面板核心统计指标汇总",
    )

    return {
        "ok": True,
        "journal": journal_key,
        "width_mm": round(resolved_width_mm, 2),
        "height_mm": round(resolved_height_mm, 2),
        "dpi": resolved_dpi,
        "pixel_size": [pixel_w, pixel_h],
        "outputs": outputs,
        "panels": panel_reports,
        "warnings": warnings,
        "layout_audit": layout_audit,
        "journal_preflight": preflight_result,
        "stats_summary": stats_export["rows"],
        "stats_tables": stats_export["outputs"],
    }


def _format_journals_table() -> str:
    """格式化全部期刊物理栏宽预设为终端易读表格。"""
    headers = ("Preset", "Width (mm)", "Max H (mm)", "Label Style", "Font (pt)", "Description")
    rows = [
        (
            name,
            f"{cfg['width_mm']:.1f}",
            f"{cfg['max_height_mm']:.1f}",
            str(cfg["label_style"]),
            f"{cfg['font_pt']:.1f}",
            str(cfg["desc"]),
        )
        for name, cfg in JOURNAL_PRESETS.items()
    ]
    widths = [max(len(headers[i]), *(len(r[i]) for r in rows)) for i in range(len(headers))]
    lines = [
        "  ".join(headers[i].ljust(widths[i]) for i in range(len(headers))),
        "  ".join("-" * widths[i] for i in range(len(headers))),
    ]
    for row in rows:
        lines.append("  ".join(row[i].ljust(widths[i]) for i in range(len(headers))))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
    parser = argparse.ArgumentParser(
        description="yf-design 顶刊级科研复合图组图器（Nature / Science / Cell / IEEE / 中文学位论文物理栏宽精确排布）"
    )
    parser.add_argument("spec", nargs="?", type=Path, help="复合图配置 JSON 文件路径")
    parser.add_argument("--images", nargs="+", type=Path, help="快捷拼图模式：依次传入多张子图路径（PNG/JPG/PDF/SVG/.chart.json）")
    parser.add_argument("--cols", type=int, help="快捷拼图列数（默认自动推导）")
    parser.add_argument("--rows", type=int, help="可选：显式网格行数")
    parser.add_argument("--journal", choices=sorted(JOURNAL_PRESETS.keys()), help="期刊物理栏宽预设名")
    parser.add_argument("--width-mm", type=float, help="覆盖物理总宽度（毫米）")
    parser.add_argument("--height-mm", type=float, help="可选：覆盖物理总高度（毫米）")
    parser.add_argument("--dpi", type=int, help="输出位图分辨率（默认 300）")
    parser.add_argument("--labels", choices=sorted(VALID_LABEL_STYLES), help="覆盖角标样式：lowercase-bold / uppercase-bold / paren-lower / none")
    parser.add_argument("--label-pos", choices=sorted(VALID_LABEL_POSITIONS), help="覆盖角标位置：outside / inside")
    parser.add_argument("--palette", choices=sorted(ALL_PALETTES.keys()), help="覆盖色板名")
    parser.add_argument("--gap-mm", type=float, help="面板间距（毫米，默认 4.0）")
    parser.add_argument("--margin-mm", type=float, help="页边距（毫米，默认 3.5）")
    parser.add_argument("--suptitle", type=str, help="可选整图总标题")
    parser.add_argument("--out", type=Path, help="输出文件基路径（不含或含扩展名均可）")
    parser.add_argument("--formats", default="png,pdf", help="逗号分隔输出格式：png,pdf,svg")
    parser.add_argument("--stats-table-md", type=Path, help="可选：导出复合图统计汇总 Markdown 附表路径")
    parser.add_argument("--stats-table-tex", type=Path, help="可选：导出复合图统计汇总 LaTeX 三线表路径")
    parser.add_argument("--no-audit-layout", action="store_true", help="跳过出图前的多子图布局像素级审计")
    parser.add_argument("--strict-layout", action="store_true", help="严格布局模式：存在 error 级布局问题时返回非零退出码")
    parser.add_argument("--sarif", type=Path, help="可选：将布局审计结果导出为 OASIS SARIF 2.1.0 文件")
    parser.add_argument("--journal-preflight", type=str, help="可选：按 7 大顶刊规范体检（nature/science/cell/nejm/lancet/cvpr/neurips）")
    parser.add_argument("--zoom-grid", type=Path, help="快捷入口：按 JSON 配置生成定性对比 Zoom-in 局部放大网格图")
    parser.add_argument("--list-journals", action="store_true", help="列出全部内置期刊物理栏宽预设")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    args = parser.parse_args(argv)

    if args.list_journals:
        if args.json:
            print(json.dumps(JOURNAL_PRESETS, ensure_ascii=False, indent=2))
        else:
            print(_format_journals_table())
        return 0

    if not args.out: parser.error("必须指定 --out 输出路径（或使用 --list-journals 查看预设）。")

    if args.zoom_grid is not None:
        from _zoom_inset import build_qualitative_zoom_grid

        zoom_spec_path = args.zoom_grid.resolve()
        zoom_spec = json.loads(zoom_spec_path.read_text(encoding="utf-8-sig"))
        zoom_result = build_qualitative_zoom_grid(zoom_spec, args.out, base_dir=zoom_spec_path.parent)
        print(json.dumps(zoom_result, ensure_ascii=False, indent=2))
        return 0


    if args.spec and args.images:
        parser.error("配置文件 spec 与 --images 快捷模式不可同时使用。")

    base_dir: Path | None = None
    if args.spec:
        spec_path = args.spec.resolve()
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
        base_dir = spec_path.parent
    elif args.images:
        spec = {
            "panels": [{"path": str(p)} for p in args.images],
        }
        base_dir = Path.cwd()
    else:
        parser.error("必须提供 spec JSON 文件或 --images 子图列表。")

    if args.cols is not None:
        spec["cols"] = args.cols
    if args.rows is not None:
        spec["rows"] = args.rows
    if args.height_mm is not None:
        spec["height_mm"] = args.height_mm
    if args.labels is not None:
        spec["label_style"] = args.labels
    if args.label_pos is not None:
        spec["label_pos"] = args.label_pos
    if args.palette is not None:
        spec["palette"] = args.palette
    if args.gap_mm is not None:
        spec["gap_mm"] = args.gap_mm
    if args.margin_mm is not None:
        spec["margin_mm"] = args.margin_mm
    if args.suptitle is not None:
        spec["suptitle"] = args.suptitle

    formats = tuple(f.strip() for f in args.formats.split(",") if f.strip())
    result = compose_figure(
        spec,
        args.out,
        journal=args.journal,
        width_mm=args.width_mm,
        dpi=args.dpi,
        formats=formats,
        base_dir=base_dir,
        stats_table_md=args.stats_table_md,
        stats_table_tex=args.stats_table_tex,
        audit_layout=not args.no_audit_layout,
        strict_layout=args.strict_layout,
        sarif_out=args.sarif,
        journal_preflight=args.journal_preflight,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
