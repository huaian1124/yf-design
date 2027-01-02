"""yf-design v5.2.0 商业社媒多页视觉卡片与垂直长信息图引擎（零新增依赖、4 画幅 × 4 编辑母版 × 5 页型、PNG/PDF/总览拼图/分层 PSD）。"""
from __future__ import annotations

import argparse
import base64
from html import escape
import json
import math
import mimetypes
from pathlib import Path
import re
import sys
from typing import Any



SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    configure_utf8_stdio,
    find_system_font,
    import_pymupdf,
    open_browser,
    read_json,
    write_json,
)
from extract_palette import extract_visual_dna
from palette import (
    ALL_PALETTES,
    FONT_PRESETS,
    build_poster_palette,
    detect_tailwind_hexes,
    ensure_contrast,
    ensure_contrast_all,
    nudge_away_from_tailwind,
    resolve_theme,
)
from poster import write_artifact
def _require_export_layers() -> Any:
    """按需导入 psd_export.export_layers，缺失时抛出含解释器路径与安装提示的 RuntimeError。"""
    try:
        from psd_export import export_layers
    except ImportError as exc:
        raise RuntimeError(
            f"当前 Python 解释器（{sys.executable}）缺少 PSD 导出依赖（psd-tools）。"
            "请运行 `setup_runtime.py --mode psd` 安装后再试。"
        ) from exc
    return export_layers
import qr_svg

CARD_FORMATS: dict[str, dict[str, Any]] = {
    "xiaohongshu": {
        "width": 1080,
        "height": 1440,
        "auto_height": False,
        "label": "小红书 3:4 竖版卡片 (1080×1440)",
    },
    "instagram": {
        "width": 1080,
        "height": 1350,
        "auto_height": False,
        "label": "Instagram 4:5 竖版卡片 (1080×1350)",
    },
    "square": {
        "width": 1080,
        "height": 1080,
        "auto_height": False,
        "label": "1:1 商业轮播方卡 (1080×1080)",
    },
    "long-infographic": {
        "width": 1080,
        "height": 1800,
        "auto_height": True,
        "label": "公众号/知乎垂直长信息图 (1080×auto)",
    },
}

CARD_STYLES: dict[str, dict[str, str]] = {
    "editorial-magazine": {
        "label": "暖刊社论出版风",
        "desc": "粗细双线页眉、大号衬线标题、右上精致页码、呼吸感卡片留白与纸面层次",
        "default_palette": "warm-editorial",
        "font_style": "editorial-tech",
    },
    "swiss-grid": {
        "label": "瑞士国际主义网格",
        "desc": "顶部强网格标尺、左上几何编号色块、硬朗无衬线对比排版与精准垂直网格线",
        "default_palette": "cobalt-press",
        "font_style": "poster-bold",
    },
    "data-infographic": {
        "label": "数据新闻信息图风",
        "desc": "大号等宽 KPI 数值锚点、自包含精雕矢量 SVG 迷你趋势折线图与横向排名条形图",
        "default_palette": "editorial-slate",
        "font_style": "academic",
    },
    "product-showcase": {
        "label": "克制高质感产品卖点卡",
        "desc": "特性标签胶囊、对比结构、大留白视觉主框与清晰页脚品牌落款",
        "default_palette": "celadon-craft",
        "font_style": "editorial-tech",
    },
}

SHRINK_FACTORS: tuple[float, ...] = (0.92, 0.85, 0.78, 0.70, 0.62, 0.54, 0.46, 0.40, 0.35)

SLIDE_TYPE_LABELS: dict[str, str] = {
    "cover": "封面",
    "points": "要点拆解",
    "data": "数据洞察",
    "chart": "数据图表",
    "compare": "双栏对比",
    "cta": "总结与行动",
}


def _resolve_card_tokens(
    *,
    style: str,
    palette_name: str | None = None,
    theme_path: Path | None = None,
    reference_image: Path | None = None,
) -> dict[str, Any]:
    """解析主题色板并构造零 Tailwind、高对比度 WCAG 安全的卡片色彩与字体令牌。"""
    style_meta = CARD_STYLES[style]
    font_style = style_meta["font_style"]
    source_label = ""
    if reference_image is not None:
        dna = extract_visual_dna(Path(reference_image), font_style=font_style)
        th = dna["theme"]
        pal = build_poster_palette(
            th["accent"],
            th["polarity"],
            bg_hex=th["bg"],
            ink_hex=th["ink"],
        )
        pal["font_style"] = font_style
        pal["fonts"] = FONT_PRESETS[font_style]
        pal["palette_name"] = f"reference:{Path(reference_image).name}"
        source_label = str(Path(reference_image).name)
    elif theme_path is not None:
        tp = Path(theme_path)
        pal = resolve_theme(theme_path=tp, font_style=font_style)
        assert pal is not None
        pal["palette_name"] = f"theme:{tp.name}"
        source_label = str(tp.name)
    else:
        chosen = (palette_name or style_meta["default_palette"]).strip().lower()
        pal = resolve_theme(palette_name=chosen, font_style=font_style)
        assert pal is not None
        source_label = chosen

    is_dark = pal["polarity"] == "dark"
    bg = nudge_away_from_tailwind(pal["surfaces"]["surface_1"])
    surface = nudge_away_from_tailwind(pal["surfaces"]["surface_2"])
    surface_alt = nudge_away_from_tailwind(pal["surfaces"]["surface_3"])
    all_surfs = (bg, surface, surface_alt)
    sem = pal["semantic"]

    ink = ensure_contrast_all(sem["text_primary"], all_surfs, dark_bg=is_dark, min_ratio=7.0)
    ink_sec = ensure_contrast_all(sem["text_secondary"], all_surfs, dark_bg=is_dark, min_ratio=4.8)
    ink_muted = ensure_contrast_all(sem["text_muted"], all_surfs, dark_bg=is_dark, min_ratio=4.5)
    accent = ensure_contrast_all(pal["accent"], all_surfs, dark_bg=is_dark, min_ratio=3.6)
    accent_fg = ensure_contrast_all(sem["accent_fg"], all_surfs, dark_bg=is_dark, min_ratio=4.6)
    accent_soft = nudge_away_from_tailwind(sem["accent_soft"])
    accent_soft_fg = ensure_contrast(accent_fg, accent_soft, dark_bg=is_dark, min_ratio=4.6)
    border = nudge_away_from_tailwind(sem["border_subtle"])
    border_strong = nudge_away_from_tailwind(sem["border_strong"])
    badge_bg = nudge_away_from_tailwind(pal["accent_scale"]["700"] if not is_dark else pal["accent_scale"]["400"])
    badge_fg = ensure_contrast("#FAF8F4" if not is_dark else "#151311", badge_bg, dark_bg=not is_dark, min_ratio=5.2)

    tokens = {
        "polarity": pal["polarity"],
        "palette_source": source_label,
        "bg": bg,
        "surface": surface,
        "surface_alt": surface_alt,
        "ink": ink,
        "ink_sec": ink_sec,
        "ink_muted": ink_muted,
        "accent": accent,
        "accent_fg": accent_fg,
        "accent_soft": accent_soft,
        "accent_soft_fg": accent_soft_fg,
        "border": border,
        "border_strong": border_strong,
        "badge_bg": badge_bg,
        "badge_fg": badge_fg,
        "fonts": pal["fonts"],
        "palette_name": pal.get("palette_name", style_meta["default_palette"]),
    }
    color_values = [
        tokens[k]
        for k in (
            "bg", "surface", "surface_alt", "ink", "ink_sec", "ink_muted",
            "accent", "accent_fg", "accent_soft", "accent_soft_fg",
            "border", "border_strong", "badge_bg", "badge_fg",
        )
    ]
    tokens["tailwind_hits"] = detect_tailwind_hexes(color_values)
    return tokens


def _esc(val: Any) -> str:
    return escape(str(val or ""), quote=True)


def _format_num(val: float, unit: str = "") -> str:
    if abs(val - round(val)) < 1e-6:
        s = f"{int(round(val))}"
    else:
        s = f"{val:.1f}"
    return f"{s}{unit}" if unit else s


def _image_to_data_uri(image_path: Path | str) -> str:
    p = Path(image_path)
    mime, _ = mimetypes.guess_type(str(p))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _namespace_svg_ids(svg_text: str, prefix: str) -> str:
    """为内嵌 SVG 的 id 与 url(#...) 注入唯一前缀，避免多图渐变/裁切 ID 冲突，并施加响应式样式。"""
    clean = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", svg_text).strip()
    ids = sorted(set(re.findall(r'\bid="([^"]+)"', clean)), key=len, reverse=True)
    for old_id in ids:
        new_id = f"{prefix}_{old_id}"
        clean = clean.replace(f'id="{old_id}"', f'id="{new_id}"')
        clean = clean.replace(f"url(#{old_id})", f"url(#{new_id})")
        clean = clean.replace(f'href="#{old_id}"', f'href="#{new_id}"')
        clean = clean.replace(f'xlink:href="#{old_id}"', f'xlink:href="#{new_id}"')

    style_val = "width:100%;height:auto;display:block;border-radius:12px;"

    def _inject_style(match: re.Match) -> str:
        tag = match.group(0)
        if re.search(r'\bstyle="', tag):
            return re.sub(r'\bstyle="([^"]*)"', f'style="{style_val}"', tag, count=1)
        return tag[:-1] + f' style="{style_val}">'

    return re.sub(r"<svg\b[^>]*>", _inject_style, clean, count=1)


def _resolve_editorial_spec_from_data(data_path: Path | str, *, slide: dict[str, Any]) -> dict[str, Any]:
    """从 CSV/TSV/XLSX 自动推断并构造 viz_editorial 商业图表规范（强制 mode='editorial'）。"""
    import data_to_chart

    sheet = slide.get("sheet")
    raw = data_to_chart._load_tabular_raw(data_path, sheet=sheet)
    inspection = data_to_chart.inspect_tabular_data(data_path, sheet=sheet)
    requested_type = str(slide.get("chart_type") or "auto").strip().lower()
    engine, resolved_type, rec = data_to_chart._resolve_engine_and_type(
        inspection,
        mode="editorial",
        chart_type=requested_type,
    )
    if engine != "editorial":
        engine, resolved_type, rec = data_to_chart._resolve_engine_and_type(
            inspection,
            mode="editorial",
            chart_type="auto",
        )
    col_by_name = {c["name"]: c for c in inspection["columns"]}
    num_cols_all = [c["name"] for c in inspection["columns"] if c["role"] == "numeric"]
    eff_x = slide.get("x_col") if slide.get("x_col") is not None else rec.get("x_col")
    raw_y = slide.get("y_cols")
    eff_y = list(raw_y) if raw_y else list(rec.get("y_cols") or num_cols_all[:1])
    eff_extra = dict(rec.get("extra") or {})
    eff_unit = str(slide.get("unit") or "")
    if not eff_unit and eff_y:
        eff_unit = str(col_by_name.get(eff_y[0], {}).get("detected_unit") or "")

    return data_to_chart._build_editorial_spec(
        resolved_type,
        raw["headers"],
        raw["rows"],
        inspection,
        x_col=eff_x,
        y_cols=eff_y,
        extra=eff_extra,
        title=str(slide.get("chart_title") or ""),
        subtitle=str(slide.get("chart_subtitle") or ""),
        source=str(slide.get("source") or ""),
        unit=eff_unit,
    )


def _render_editorial_card_chart(
    slide: dict[str, Any],
    tokens: dict[str, Any],
    *,
    idx: int,
    fmt: str = "xiaohongshu",
    has_kpis: bool = False,
) -> str:
    """调用 viz_editorial.render_editorial_svg 渲染出版级矢量 SVG 商图并注入命名空间。"""
    import viz_editorial

    raw_spec = slide.get("chart_spec")
    data_path = slide.get("data_path")
    if isinstance(raw_spec, dict):
        resolved_spec = dict(raw_spec)
    elif data_path:
        resolved_spec = _resolve_editorial_spec_from_data(data_path, slide=slide)
    else:
        return ""

    chart_style = str(slide.get("chart_style") or "editorial").strip().lower()
    card_polarity = str(tokens.get("polarity") or "light").strip().lower()
    raw_pal = str(tokens.get("palette_name") or "").strip().lower()
    resolved_palette_name = (
        raw_pal
        if raw_pal in ALL_PALETTES
        else ("obsidian-brass" if card_polarity == "dark" else "editorial-slate")
    )
    is_portrait = str(fmt or "").strip().lower() in ("xiaohongshu", "instagram")
    chart_h = (620 if has_kpis else 720) if is_portrait else 560
    rendered = viz_editorial.render_editorial_svg(
        resolved_spec,
        style=chart_style,
        palette_name=resolved_palette_name,
        theme_mode=card_polarity,
        width=880,
        height=chart_h,
    )
    return _namespace_svg_ids(rendered["svg"], f"yfcard{idx}")


def _render_svg_chart(chart: dict[str, Any], tokens: dict[str, Any], *, compact: bool = False) -> str:
    """渲染自包含、精准比例、带清晰标尺刻度的内联矢量 SVG 迷你趋势折线图或横向排名条形图。"""
    kind = str(chart.get("kind", "line")).strip().lower()
    labels = [str(x) for x in (chart.get("labels") or [])]
    raw_vals = chart.get("values") or []
    values = [float(v) for v in raw_vals]
    if not labels or not values or len(labels) != len(values):
        return ""
    unit = str(chart.get("unit") or "")
    highlight_last = bool(chart.get("highlight_last", True))
    title = str(chart.get("title") or "")

    w = 900
    h = 330 if compact else 480
    accent = tokens["accent"]
    accent_soft = tokens["accent_soft"]
    ink = tokens["ink"]
    ink_sec = tokens["ink_sec"]
    ink_muted = tokens["ink_muted"]
    border = tokens["border_strong"]
    surface = tokens["surface"]

    if kind == "bar":
        n = len(values)
        raw_max = max(max(values), 1e-6)
        is_pct_scale = unit.strip() in ("%", "分") and 50.0 <= raw_max <= 100.0
        axis_max = 100.0 if is_pct_scale else raw_max
        top_pad = 50 if title else 22
        bottom_pad = 42
        label_w = 228
        right_pad = 156
        bar_area_w = w - label_w - right_pad
        avail_h = h - top_pad - bottom_pad
        row_h = avail_h / max(1, n)
        bar_h = min(36.0, max(24.0, row_h * 0.54)) if compact else min(42.0, max(32.0, row_h * 0.54))
        lbl_fs = 20 if compact else 23
        val_fs = 21 if compact else 24
        max_idx = max(range(n), key=lambda i: values[i])
        hi_idx = (n - 1) if highlight_last and values[-1] == raw_max else max_idx

        parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
            f'style="width:100%;height:auto;display:block;" role="img" aria-label="{_esc(title or "数据条形图")}">'
        ]
        if title:
            parts.append(
                f'<text x="0" y="28" fill="{ink_sec}" font-size="{20 if compact else 22}" font-weight="700">{_esc(title)}</text>'
            )
        # 轴线与 0 / 50 / 100（或 0 / 半轴 / 满轴）淡灰参考刻度
        tick_vals = (0.0, 50.0, 100.0) if is_pct_scale else (0.0, axis_max * 0.5, axis_max)
        axis_bottom = h - bottom_pad
        for t_idx, tv in enumerate(tick_vals):
            tx = label_w + (tv / axis_max) * bar_area_w
            if t_idx == 0:
                parts.append(
                    f'<line x1="{tx:.1f}" y1="{top_pad}" x2="{tx:.1f}" y2="{axis_bottom}" '
                    f'stroke="{border}" stroke-width="1.8"/>'
                )
            else:
                parts.append(
                    f'<line x1="{tx:.1f}" y1="{top_pad}" x2="{tx:.1f}" y2="{axis_bottom}" '
                    f'stroke="{border}" stroke-width="1.2" stroke-dasharray="4 4" opacity="0.55"/>'
                )
            anchor = "start" if t_idx == 0 else ("middle" if t_idx == 1 else "end")
            parts.append(
                f'<text x="{tx:.1f}" y="{h - 10}" text-anchor="{anchor}" '
                f'fill="{ink_muted}" font-size="{17 if compact else 18}" font-weight="600">'
                f'{_esc(_format_num(tv, unit if is_pct_scale else ""))}</text>'
            )

        for i, (lbl, val) in enumerate(zip(labels, values)):
            cy = top_pad + i * row_h + row_h * 0.5
            by = cy - bar_h * 0.5
            bw = max(8.0, min(bar_area_w, (val / axis_max) * bar_area_w))
            fill = accent if i == hi_idx else ink_sec
            fill_op = "1" if i == hi_idx else "0.58"
            parts.append(
                f'<text x="{label_w - 18}" y="{cy + lbl_fs * 0.35:.1f}" text-anchor="end" '
                f'fill="{ink}" font-size="{lbl_fs}" font-weight="{700 if i == hi_idx else 600}">{_esc(lbl)}</text>'
            )
            parts.append(
                f'<rect x="{label_w}" y="{by:.1f}" width="{bar_area_w:.1f}" height="{bar_h:.1f}" '
                f'rx="5" fill="{accent_soft}" opacity="0.6"/>'
            )
            parts.append(
                f'<rect x="{label_w}" y="{by:.1f}" width="{bw:.1f}" height="{bar_h:.1f}" '
                f'rx="5" fill="{fill}" opacity="{fill_op}"/>'
            )
            val_x = label_w + bw + 14.0
            if is_pct_scale and (val / axis_max) >= 0.88:
                val_x = max(val_x, label_w + bar_area_w + 14.0)
            parts.append(
                f'<text x="{val_x:.1f}" y="{cy + val_fs * 0.35:.1f}" text-anchor="start" '
                f'fill="{accent if i == hi_idx else ink}" font-size="{val_fs}" font-weight="700">'
                f'{_esc(_format_num(val, unit))}</text>'
            )
        parts.append("</svg>")
        return "".join(parts)

    # 默认折线趋势图（line）：补齐 4 条 Y 轴数值刻度标签与水平虚网格线
    pad_l = 92
    pad_r = 56
    pad_t = 64 if title else 44
    pad_b = 58
    plot_w = w - pad_l - pad_r
    plot_h = h - pad_t - pad_b
    vmin = min(values)
    vmax = max(values)
    span = vmax - vmin
    if span < 1e-6:
        step = max(1.0, abs(vmax) * 0.1)
        y_lo = vmin - step
        y_hi = y_lo + 3.0 * step
    else:
        raw_lo = max(0.0, vmin - span * 0.15) if vmin >= 0 else vmin - span * 0.15
        raw_hi = vmax + span * 0.18
        if unit.strip() in ("%", "分") and vmax <= 100.0 and raw_hi > 100.0:
            raw_hi = 100.0
        raw_step = max((raw_hi - raw_lo) / 3.0, 1e-6)
        mag = 10.0 ** math.floor(math.log10(raw_step))
        norm = raw_step / mag
        step = 10.0 * mag
        for cand in (1.0, 2.0, 2.5, 5.0, 10.0):
            if norm <= cand:
                step = cand * mag
                break
        y_lo = math.floor(raw_lo / step) * step
        if vmin >= 0 and y_lo < 0:
            y_lo = 0.0
        y_hi = y_lo + 3.0 * step
        while y_hi < vmax:
            y_hi += step
            y_lo += step
        if unit.strip() in ("%", "分") and vmax <= 100.0 and y_hi > 100.0:
            y_hi = 100.0
            y_lo = max(0.0, y_hi - 3.0 * step)
    y_ticks = [y_lo + idx_t * (y_hi - y_lo) / 3.0 for idx_t in range(4)]

    coords: list[tuple[float, float]] = []
    n = len(values)
    x_inset = 54.0 if (n > 1 and plot_w > 240.0) else 0.0
    usable_w = max(1.0, plot_w - 2.0 * x_inset)
    for i, v in enumerate(values):
        x = (pad_l + x_inset) + (usable_w * i / max(1, n - 1)) if n > 1 else pad_l + plot_w * 0.5
        y = pad_t + plot_h * (1.0 - (v - y_lo) / max(1e-6, y_hi - y_lo))
        coords.append((x, y))

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
        f'style="width:100%;height:auto;display:block;" role="img" aria-label="{_esc(title or "数据趋势图")}">'
    ]
    if title:
        parts.append(
            f'<text x="{pad_l}" y="28" fill="{ink_sec}" font-size="{20 if compact else 22}" font-weight="700">{_esc(title)}</text>'
        )
    # 4 条水平虚网格线 + 左侧 Y 轴刻度标签
    for idx_t, tv in enumerate(y_ticks):
        frac = 1.0 - (idx_t / 3.0)
        gy = pad_t + plot_h * frac
        dash = "" if idx_t == 0 else ' stroke-dasharray="5 5"'
        op = "0.9" if idx_t == 0 else "0.65"
        parts.append(
            f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" '
            f'stroke="{border}" stroke-width="{1.6 if idx_t == 0 else 1.2}"{dash} opacity="{op}"/>'
        )
        parts.append(
            f'<text x="{pad_l - 14}" y="{gy + 6:.1f}" text-anchor="end" '
            f'fill="{ink_muted}" font-size="{17 if compact else 19}" font-weight="600">'
            f'{_esc(_format_num(tv, unit))}</text>'
        )
    # 柔和面积填充
    area_pts = [f"{coords[0][0]:.1f},{pad_t + plot_h:.1f}"]
    area_pts.extend(f"{x:.1f},{y:.1f}" for x, y in coords)
    area_pts.append(f"{coords[-1][0]:.1f},{pad_t + plot_h:.1f}")
    parts.append(f'<polygon points="{" ".join(area_pts)}" fill="{accent}" opacity="0.11"/>')

    # 主折线
    line_pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    parts.append(
        f'<polyline points="{line_pts}" fill="none" stroke="{accent}" '
        f'stroke-width="{4.0 if compact else 4.8}" stroke-linecap="round" stroke-linejoin="round"/>'
    )

    # 数据点 + 直标数值 + X 轴标签
    for i, ((x, y), lbl, val) in enumerate(zip(coords, labels, values)):
        is_hi = highlight_last and i == n - 1
        r_dot = (8.5 if is_hi else 5.5) if compact else (10.0 if is_hi else 6.5)
        if is_hi:
            parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{15 if compact else 18}" fill="{accent}" opacity="0.18"/>')
        parts.append(
            f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r_dot:.1f}" fill="{accent if is_hi else surface}" '
            f'stroke="{accent}" stroke-width="3.5"/>'
        )
        val_y = max(pad_t - 10.0, y - (18.0 if compact else 22.0))
        parts.append(
            f'<text x="{x:.1f}" y="{val_y:.1f}" text-anchor="middle" '
            f'fill="{accent if is_hi else ink}" font-size="{(20 if is_hi else 18) if compact else (24 if is_hi else 20)}" font-weight="700">'
            f'{_esc(_format_num(val, unit))}</text>'
        )
        parts.append(
            f'<text x="{x:.1f}" y="{h - 14}" text-anchor="middle" '
            f'fill="{ink_sec}" font-size="{18 if compact else 21}" font-weight="{700 if is_hi else 600}">{_esc(lbl)}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def _render_cover_visual_svg(style: str, tokens: dict[str, Any]) -> str:
    """为固定画幅封面中下部生成风格自适应抽象出版几何构图 SVG（严格使用当前 OKLCH 色板）。"""
    accent = tokens["accent"]
    accent_soft = tokens["accent_soft"]
    border = tokens["border"]
    border_strong = tokens["border_strong"]
    surface_alt = tokens["surface_alt"]
    ink = tokens["ink"]
    ink_muted = tokens["ink_muted"]
    badge_bg = tokens["badge_bg"]

    if style == "swiss-grid":
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 320" '
            'style="width:100%;height:100%;max-height:22rem;display:block;" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
            f'<line x1="0" y1="80" x2="840" y2="80" stroke="{border}" stroke-width="1.2"/>'
            f'<line x1="0" y1="160" x2="840" y2="160" stroke="{border}" stroke-width="1.2"/>'
            f'<line x1="0" y1="240" x2="840" y2="240" stroke="{border}" stroke-width="1.2"/>'
            f'<line x1="210" y1="0" x2="210" y2="320" stroke="{border}" stroke-width="1.2"/>'
            f'<line x1="420" y1="0" x2="420" y2="320" stroke="{border}" stroke-width="1.2"/>'
            f'<line x1="630" y1="0" x2="630" y2="320" stroke="{border}" stroke-width="1.2"/>'
            f'<rect x="24" y="24" width="162" height="272" fill="{accent}"/>'
            f'<rect x="234" y="24" width="162" height="112" fill="{surface_alt}" stroke="{border_strong}" stroke-width="1.5"/>'
            f'<rect x="234" y="184" width="372" height="112" fill="{accent_soft}"/>'
            f'<circle cx="525" cy="100" r="68" fill="none" stroke="{ink}" stroke-width="3"/>'
            f'<circle cx="525" cy="100" r="24" fill="{badge_bg}"/>'
            f'<line x1="654" y1="24" x2="816" y2="296" stroke="{border_strong}" stroke-width="2"/>'
            f'<rect x="654" y="24" width="162" height="56" fill="{ink}" opacity="0.88"/>'
            f'<rect x="654" y="240" width="162" height="56" fill="none" stroke="{accent}" stroke-width="3"/>'
            "</svg>"
        )

    if style == "data-infographic":
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 320" '
            'style="width:100%;height:100%;max-height:22rem;display:block;" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
            f'<line x1="36" y1="64" x2="804" y2="64" stroke="{border}" stroke-width="1.2" stroke-dasharray="5 5"/>'
            f'<line x1="36" y1="140" x2="804" y2="140" stroke="{border}" stroke-width="1.2" stroke-dasharray="5 5"/>'
            f'<line x1="36" y1="216" x2="804" y2="216" stroke="{border}" stroke-width="1.2" stroke-dasharray="5 5"/>'
            f'<line x1="36" y1="278" x2="804" y2="278" stroke="{border_strong}" stroke-width="1.8"/>'
            f'<path d="M 48 256 C 180 248, 240 176, 376 164 C 504 152, 578 92, 788 58 L 788 278 L 48 278 Z" fill="{accent}" opacity="0.11"/>'
            f'<path d="M 48 256 C 180 248, 240 176, 376 164 C 504 152, 578 92, 788 58" fill="none" stroke="{accent}" stroke-width="4.5" stroke-linecap="round"/>'
            f'<path d="M 48 270 C 210 264, 300 226, 440 210 C 570 196, 650 156, 788 134" fill="none" stroke="{ink_muted}" stroke-width="2.2" stroke-dasharray="7 5"/>'
            f'<circle cx="220" cy="202" r="7" fill="{surface_alt}" stroke="{accent}" stroke-width="3.5"/>'
            f'<circle cx="376" cy="164" r="7" fill="{surface_alt}" stroke="{accent}" stroke-width="3.5"/>'
            f'<circle cx="578" cy="112" r="8" fill="{surface_alt}" stroke="{accent}" stroke-width="3.5"/>'
            f'<circle cx="788" cy="58" r="18" fill="{accent}" opacity="0.18"/>'
            f'<circle cx="788" cy="58" r="9.5" fill="{accent}"/>'
            "</svg>"
        )

    if style == "product-showcase":
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 320" '
            'style="width:100%;height:100%;max-height:22rem;display:block;" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
            f'<rect x="32" y="28" width="236" height="264" rx="18" fill="{surface_alt}" stroke="{border}" stroke-width="1.5"/>'
            f'<rect x="56" y="54" width="188" height="128" rx="12" fill="{accent_soft}"/>'
            f'<circle cx="150" cy="118" r="42" fill="{accent}" opacity="0.88"/>'
            f'<rect x="56" y="204" width="128" height="16" rx="8" fill="{ink}" opacity="0.72"/>'
            f'<rect x="56" y="236" width="168" height="12" rx="6" fill="{border_strong}"/>'
            f'<rect x="302" y="28" width="236" height="264" rx="18" fill="{accent_soft}" stroke="{border_strong}" stroke-width="1.5"/>'
            f'<circle cx="420" cy="158" r="82" fill="none" stroke="{accent}" stroke-width="2.5"/>'
            f'<circle cx="420" cy="158" r="52" fill="{surface_alt}" stroke="{border_strong}" stroke-width="1.5"/>'
            f'<circle cx="420" cy="158" r="18" fill="{badge_bg}"/>'
            f'<rect x="572" y="28" width="236" height="120" rx="18" fill="{surface_alt}" stroke="{border}" stroke-width="1.5"/>'
            f'<rect x="598" y="64" width="184" height="18" rx="9" fill="{accent}" opacity="0.82"/>'
            f'<rect x="598" y="98" width="130" height="14" rx="7" fill="{border_strong}"/>'
            f'<rect x="572" y="172" width="236" height="120" rx="18" fill="{badge_bg}"/>'
            f'<rect x="598" y="212" width="150" height="16" rx="8" fill="{surface_alt}" opacity="0.9"/>'
            f'<rect x="598" y="244" width="96" height="12" rx="6" fill="{surface_alt}" opacity="0.55"/>'
            "</svg>"
        )

    # editorial-magazine 默认出版几何构图：同心圆 + 色阶阶梯卡片 + 黄金比例基线
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 840 320" '
        'style="width:100%;height:100%;max-height:22rem;display:block;" preserveAspectRatio="xMidYMid meet" aria-hidden="true">'
        f'<line x1="24" y1="160" x2="816" y2="160" stroke="{border}" stroke-width="1.4"/>'
        f'<line x1="268" y1="20" x2="268" y2="300" stroke="{border}" stroke-width="1.4"/>'
        f'<circle cx="152" cy="160" r="112" fill="{accent_soft}" opacity="0.7"/>'
        f'<circle cx="152" cy="160" r="76" fill="none" stroke="{accent}" stroke-width="2.5"/>'
        f'<circle cx="152" cy="160" r="34" fill="{accent}"/>'
        f'<rect x="310" y="42" width="142" height="236" rx="10" fill="{surface_alt}" stroke="{border_strong}" stroke-width="1.5"/>'
        f'<rect x="330" y="64" width="102" height="110" rx="6" fill="{accent}" opacity="0.88"/>'
        f'<rect x="330" y="196" width="84" height="12" rx="6" fill="{ink}" opacity="0.65"/>'
        f'<rect x="330" y="222" width="60" height="10" rx="5" fill="{border_strong}"/>'
        f'<rect x="484" y="72" width="142" height="206" rx="10" fill="{accent_soft}" stroke="{border}" stroke-width="1.5"/>'
        f'<rect x="504" y="94" width="102" height="86" rx="6" fill="{badge_bg}" opacity="0.85"/>'
        f'<rect x="504" y="200" width="88" height="12" rx="6" fill="{ink}" opacity="0.55"/>'
        f'<rect x="504" y="224" width="64" height="10" rx="5" fill="{border_strong}"/>'
        f'<rect x="658" y="102" width="142" height="176" rx="10" fill="{surface_alt}" stroke="{border}" stroke-width="1.5"/>'
        f'<circle cx="729" cy="164" r="36" fill="none" stroke="{border_strong}" stroke-width="2.5"/>'
        f'<circle cx="729" cy="164" r="14" fill="{accent}"/>'
        f'<rect x="684" y="222" width="90" height="12" rx="6" fill="{ink_muted}" opacity="0.6"/>'
        "</svg>"
    )


def _render_cover_anchor_svg(style: str, tokens: dict[str, Any]) -> str:
    """为封面页生成克制的几何视觉锚点 SVG（零装饰噪音、纯编辑几何结构）。"""
    accent = tokens["accent"]
    border = tokens["border_strong"]
    accent_soft = tokens["accent_soft"]
    if style == "swiss-grid":
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 220 96" '
            'style="width:13.75rem;height:6rem;display:block;" aria-hidden="true">'
            f'<rect x="0" y="0" width="96" height="96" fill="{accent}"/>'
            f'<rect x="110" y="0" width="44" height="44" fill="{border}"/>'
            f'<rect x="110" y="52" width="110" height="44" fill="{accent_soft}"/>'
            f'<circle cx="192" cy="22" r="18" fill="none" stroke="{accent}" stroke-width="4"/>'
            "</svg>"
        )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 88" '
        'style="width:15rem;height:5.5rem;display:block;" aria-hidden="true">'
        f'<line x1="0" y1="44" x2="240" y2="44" stroke="{border}" stroke-width="1.5"/>'
        f'<circle cx="44" cy="44" r="32" fill="{accent_soft}" stroke="{accent}" stroke-width="2.5"/>'
        f'<circle cx="44" cy="44" r="10" fill="{accent}"/>'
        f'<rect x="112" y="20" width="48" height="48" rx="6" fill="none" stroke="{border}" stroke-width="2"/>'
        f'<rect x="184" y="28" width="56" height="32" rx="16" fill="{accent}" opacity="0.88"/>'
        "</svg>"
    )


def _render_qr_inline(qr_url: str, tokens: dict[str, Any], qr_cache_dir: Path, idx: int) -> str:
    """调用 qr_svg.generate_qr_svg 生成高对比度矢量二维码并内联返回 <svg>。"""
    qr_path = qr_cache_dir / f"qr-{idx:02d}.svg"
    fg_qr = tokens["ink"] if tokens["polarity"] == "light" else tokens["bg"]
    bg_qr = "#FAF8F4"
    qr_svg.generate_qr_svg(
        qr_url,
        qr_path,
        fg=fg_qr,
        bg=bg_qr,
        palette_name=tokens["palette_name"] if tokens["palette_name"] in ALL_PALETTES else "warm-editorial",
        ec_level="M",
        quiet_zone=4,
        module_px=6,
    )
    raw_svg = qr_path.read_text(encoding="utf-8")
    raw_svg = re.sub(r"<\?xml[^>]*\?>\s*", "", raw_svg).strip()
    raw_svg = raw_svg.replace("<svg ", '<svg style="width:100%;height:100%;display:block;" ', 1)
    return raw_svg


def _build_base_css(tokens: dict[str, Any], style: str, width: int, height: int, *, auto_height: bool) -> str:
    fonts = tokens["fonts"]
    height_rule = f"min-height:{height}px;height:auto;" if auto_height else f"height:{height}px;overflow:hidden;"
    display_font = fonts["sans"] if style == "swiss-grid" else fonts["display"]
    title_weight = "800" if style == "swiss-grid" else "700"
    radius_card = "0px" if style == "swiss-grid" else ("16px" if style == "product-showcase" else "10px")
    radius_pill = "2px" if style == "swiss-grid" else "999px"

    return f"""
:root {{
  --card-scale: 1;
  --bg: {tokens['bg']};
  --surface: {tokens['surface']};
  --surface-alt: {tokens['surface_alt']};
  --ink: {tokens['ink']};
  --ink-sec: {tokens['ink_sec']};
  --ink-muted: {tokens['ink_muted']};
  --accent: {tokens['accent']};
  --accent-fg: {tokens['accent_fg']};
  --accent-soft: {tokens['accent_soft']};
  --accent-soft-fg: {tokens['accent_soft_fg']};
  --border: {tokens['border']};
  --border-strong: {tokens['border_strong']};
  --badge-bg: {tokens['badge_bg']};
  --badge-fg: {tokens['badge_fg']};
  --font-display: {display_font};
  --font-sans: {fonts['sans']};
  --font-num: {fonts['num']};
  --radius-card: {radius_card};
  --radius-pill: {radius_pill};
}}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html {{ font-size: calc(16px * var(--card-scale)); }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
  -webkit-font-smoothing: antialiased;
  font-kerning: normal;
}}
[data-yf-poster] {{
  width: {width}px;
  {height_rule}
  background: var(--bg);
  color: var(--ink);
  display: flex;
  flex-direction: column;
  padding: 3.25rem 3.75rem;
  gap: 1.75rem;
  position: relative;
}}
.card-header {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 1rem;
  border-bottom: {"3px solid var(--ink)" if style == "swiss-grid" else "1px solid var(--border-strong)"};
  flex-shrink: 0;
}}
.style-editorial-magazine .card-header {{
  border-top: 3px solid var(--ink);
  border-bottom: 1px solid var(--border-strong);
  padding-top: 0.75rem;
  padding-bottom: 0.75rem;
}}
.header-left {{
  display: flex;
  align-items: center;
  gap: 0.75rem;
}}
.swiss-block {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2.25rem;
  height: 2.25rem;
  background: var(--badge-bg);
  color: var(--badge-fg);
  font-family: var(--font-num);
  font-size: 1rem;
  font-weight: 700;
}}
.series-kicker {{
  font-size: 0.95rem;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--ink-sec);
}}
.page-counter {{
  font-family: var(--font-num);
  font-size: 1rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: var(--accent-fg);
  font-variant-numeric: tabular-nums;
}}
.card-main {{
  flex: 1 0 auto;
  display: flex;
  flex-direction: column;
  gap: 1.5rem;
}}
.eyebrow-tag {{
  display: inline-flex;
  align-items: center;
  align-self: flex-start;
  padding: 0.35rem 0.9rem;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  font-size: 0.95rem;
  font-weight: 700;
  letter-spacing: 0.05em;
}}
.display-title {{
  font-family: var(--font-display);
  font-size: 3.4rem;
  font-weight: {title_weight};
  line-height: 1.18;
  letter-spacing: -0.02em;
  color: var(--ink);
  word-break: break-word;
}}
.slide-title {{
  font-family: var(--font-display);
  font-size: 2.35rem;
  font-weight: {title_weight};
  line-height: 1.24;
  letter-spacing: -0.015em;
  color: var(--ink);
  word-break: break-word;
}}
.subtitle {{
  font-size: 1.22rem;
  line-height: 1.58;
  color: var(--ink-sec);
  max-width: 96%;
}}
.highlights-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 0.75rem;
  margin-top: 0.4rem;
}}
.highlight-chip {{
  padding: 0.5rem 1.05rem;
  border-radius: var(--radius-pill);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--ink);
  font-size: 1rem;
  font-weight: 600;
}}
.cover-hero-box {{
  margin-top: auto;
  padding: 1.5rem 2rem 1.5rem 2.25rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
  position: relative;
  overflow: hidden;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1.5rem;
}}
.cover-hero-box::before,
.takeaway-bar::before {{
  content: "";
  position: absolute;
  left: 0;
  top: 0;
  bottom: 0;
  width: 5px;
  background: var(--accent);
}}
.cover-meta {{
  font-size: 1.15rem;
  line-height: 1.55;
  color: var(--ink-sec);
  font-weight: 500;
}}
.cover-strip-badge {{
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  gap: 0.65rem;
  padding: 0.45rem 1.05rem;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  font-family: var(--font-num);
  font-size: 1.08rem;
  font-weight: 700;
  letter-spacing: 0.04em;
}}
.cover-visual-stage {{
  flex: 1 1 0;
  min-height: 10rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
  padding: 1.25rem 1.75rem;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.cover-visual-stage.has-product-img {{
  background: transparent;
  border: none;
  padding: 0;
  min-height: 18rem;
}}
.cover-visual-stage.has-product-img img {{
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}}
.points-list {{
  display: flex;
  flex-direction: column;
  gap: 1rem;
}}
.point-card {{
  display: flex;
  align-items: flex-start;
  gap: 1.15rem;
  padding: 1.2rem 1.4rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
}}
.style-swiss-grid .point-card {{
  border-left: 4px solid var(--accent);
  border-top: 1px solid var(--border-strong);
  border-right: none;
  border-bottom: none;
}}
.point-idx {{
  flex-shrink: 0;
  width: 2.4rem;
  height: 2.4rem;
  border-radius: {"0px" if style == "swiss-grid" else "8px"};
  background: var(--badge-bg);
  color: var(--badge-fg);
  display: flex;
  align-items: center;
  justify-content: center;
  font-family: var(--font-num);
  font-size: 1.05rem;
  font-weight: 700;
}}
.point-body {{
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 0.4rem;
}}
.point-head {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 0.75rem;
  flex-wrap: wrap;
}}
.point-title {{
  font-size: 1.28rem;
  font-weight: 700;
  color: var(--ink);
  line-height: 1.32;
}}
.point-tag {{
  font-size: 0.85rem;
  font-weight: 700;
  padding: 0.18rem 0.65rem;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
}}
.point-desc {{
  font-size: 1.06rem;
  line-height: 1.55;
  color: var(--ink-sec);
}}
.takeaway-bar {{
  margin-top: auto;
  padding: 1.15rem 1.5rem 1.15rem 1.85rem;
  border-radius: var(--radius-card);
  background: var(--surface-alt);
  position: relative;
  overflow: hidden;
  font-size: 1.08rem;
  font-weight: 600;
  line-height: 1.5;
  color: var(--ink);
}}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 1rem;
}}
.kpi-card {{
  padding: 1.15rem 1.25rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 0.35rem;
}}
.kpi-val {{
  font-family: var(--font-num);
  font-size: 2.35rem;
  font-weight: 800;
  color: var(--accent-fg);
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}}
.kpi-label {{
  font-size: 0.96rem;
  color: var(--ink-sec);
  font-weight: 600;
}}
.kpi-delta {{
  font-family: var(--font-num);
  font-size: 0.88rem;
  font-weight: 700;
  color: var(--ink-muted);
}}
.chart-box {{
  padding: 1.2rem 1.35rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
}}
.compare-grid {{
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 1.5rem;
}}
.compare-col {{
  padding: 1.5rem 1.5rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 1rem;
}}
.compare-col.left-col {{
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-top: 5px solid var(--border-strong);
}}
.compare-col.right-col {{
  background: var(--surface);
  border: 1.5px solid var(--border-strong);
  border-top: 6px solid var(--accent);
}}
.compare-col-title {{
  font-size: 1.35rem;
  font-weight: 700;
  color: var(--ink);
  padding-bottom: 0.75rem;
  border-bottom: 1.5px solid var(--border);
}}
.compare-col.left-col .compare-col-title {{
  color: var(--ink-muted);
}}
.compare-col.right-col .compare-col-title {{
  color: var(--ink);
  font-weight: 800;
  border-bottom-color: var(--border-strong);
}}
.compare-list {{
  list-style: none;
  display: flex;
  flex-direction: column;
}}
.compare-list li {{
  display: flex;
  align-items: flex-start;
  gap: 0.85rem;
  padding: 0.85rem 0;
  border-bottom: 1px solid var(--border);
  font-size: 1.08rem;
  line-height: 1.55;
  color: var(--ink-sec);
}}
.compare-list li:last-child {{
  border-bottom: none;
  padding-bottom: 0;
}}
.compare-item-num {{
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 2rem;
  height: 2rem;
  border-radius: {"0px" if style == "swiss-grid" else "6px"};
  font-family: var(--font-num);
  font-size: 0.92rem;
  font-weight: 700;
  margin-top: 0.12rem;
}}
.compare-col.left-col .compare-item-num {{
  background: var(--border);
  color: var(--ink-sec);
}}
.compare-col.right-col .compare-item-num {{
  background: var(--badge-bg);
  color: var(--badge-fg);
}}
.compare-col.right-col .compare-item-text {{
  color: var(--ink);
  font-weight: 600;
}}
.cta-bullets-box {{
  padding: 1.5rem 1.75rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
}}
.cta-bullets {{
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 1rem;
}}
.cta-bullets li {{
  display: flex;
  align-items: flex-start;
  gap: 0.95rem;
  font-size: 1.15rem;
  line-height: 1.52;
  color: var(--ink);
}}
.cta-bullet-num {{
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 2.25rem;
  height: 2.25rem;
  padding: 0 0.55rem;
  border-radius: var(--radius-pill);
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  font-family: var(--font-num);
  font-size: 0.95rem;
  font-weight: 800;
  margin-top: 0.1rem;
}}
.cta-action-card {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 2rem;
  padding: 1.75rem 2rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1.5px solid var(--border-strong);
}}
.cta-action-left {{
  flex: 1;
  display: flex;
  flex-direction: column;
  gap: 1rem;
  align-items: flex-start;
}}
.cta-action-heading {{
  font-family: var(--font-display);
  font-size: 1.6rem;
  font-weight: 800;
  line-height: 1.32;
  color: var(--ink);
}}
.cta-action-pill {{
  display: inline-flex;
  align-items: center;
  padding: 0.85rem 1.65rem;
  border-radius: var(--radius-pill);
  background: var(--badge-bg);
  color: var(--badge-fg);
  font-size: 1.2rem;
  font-weight: 700;
  letter-spacing: 0.02em;
}}
.qr-card {{
  flex-shrink: 0;
  width: 13rem;
  padding: 0.85rem;
  border-radius: var(--radius-card);
  background: #FAF8F4;
  border: 1px solid var(--border-strong);
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 0.55rem;
}}
.qr-frame {{
  width: 11.25rem;
  height: 11.25rem;
}}
.qr-caption {{
  font-size: 0.92rem;
  font-weight: 700;
  color: #1D1916;
  text-align: center;
}}
.card-footer {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 1rem;
  border-top: 1px solid var(--border);
  font-size: 0.98rem;
  color: var(--ink-muted);
  flex-shrink: 0;
}}
/* 固定画幅卡片（xiaohongshu / instagram / square）黄金排印体量与饱满构图 */
.is-fixed-canvas .series-kicker {{
  font-size: 1.15rem;
}}
.is-fixed-canvas .page-counter {{
  font-size: 1.2rem;
}}
.is-fixed-canvas .card-footer {{
  font-size: 1.12rem;
}}
.is-fixed-canvas .card-main {{
  gap: 1.65rem;
}}
.is-fixed-canvas .eyebrow-tag {{
  font-size: 1.2rem;
  padding: 0.45rem 1.15rem;
}}
.is-fixed-canvas .display-title {{
  font-size: 4.75rem;
  line-height: 1.18;
}}
.is-fixed-canvas .slide-title {{
  font-size: 3.5rem;
  line-height: 1.2;
}}
.is-fixed-canvas.slide-type-data .slide-title,
.is-fixed-canvas.slide-type-compare .slide-title {{
  font-size: 3.375rem;
}}
.is-fixed-canvas.slide-type-cta .slide-title {{
  font-size: 3.75rem;
  line-height: 1.18;
}}
.is-fixed-canvas .subtitle {{
  font-size: 1.75rem;
  line-height: 1.52;
  text-wrap: balance;
}}
.is-fixed-canvas.slide-type-cover .subtitle {{
  font-size: 1.875rem;
}}
.is-fixed-canvas.slide-type-data .subtitle {{
  font-size: 1.625rem;
}}
.is-fixed-canvas .highlight-chip {{
  font-size: 1.375rem;
  padding: 0.6rem 1.25rem;
}}
.is-fixed-canvas .points-list {{
  flex: 1 1 auto;
  justify-content: space-between;
  gap: 1.5rem;
}}
.is-fixed-canvas .point-card {{
  flex: 1 1 auto;
  align-items: center;
  padding: 2.125rem 2.25rem;
  gap: 1.5rem;
}}
.is-fixed-canvas .point-card.point-card-compact {{
  padding: 2.35rem 2.4rem;
  gap: 1.75rem;
}}
.is-fixed-canvas .point-card.point-card-compact .point-title {{
  font-size: 2.45rem;
  line-height: 1.32;
}}
.is-fixed-canvas .point-idx {{
  width: 3.5rem;
  height: 3.5rem;
  font-size: 1.5rem;
}}
.is-fixed-canvas .point-title {{
  font-size: 2.125rem;
  line-height: 1.28;
}}
.is-fixed-canvas .point-tag {{
  font-size: 1.05rem;
  padding: 0.28rem 0.85rem;
}}
.is-fixed-canvas .point-desc {{
  font-size: 1.625rem;
  line-height: 1.58;
}}
.is-fixed-canvas .takeaway-bar {{
  margin-top: 0;
  padding: 1.45rem 1.75rem 1.45rem 2.1rem;
  font-size: 1.5rem;
  line-height: 1.5;
}}
.is-fixed-canvas .kpi-grid {{
  gap: 1.25rem;
}}
.is-fixed-canvas .kpi-card {{
  padding: 1.75rem;
  gap: 0.45rem;
}}
.is-fixed-canvas .kpi-val {{
  font-size: 3.5rem;
}}
.is-fixed-canvas .kpi-label {{
  font-size: 1.25rem;
}}
.is-fixed-canvas .kpi-delta {{
  font-size: 1.05rem;
}}
.is-fixed-canvas .chart-box {{
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: center;
  padding: 1.5rem 1.75rem;
}}
.is-fixed-canvas .chart-box.editorial-chart-box {{
  flex: 0 0 auto;
  padding: 16px;
}}
.is-fixed-canvas .editorial-chart-box svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.is-fixed-canvas.slide-type-data .card-main {{
  justify-content: space-between;
  gap: 1.5rem;
}}
.slide-head {{
  display: flex;
  flex-direction: column;
  gap: 0.75rem;
}}
.is-fixed-canvas.slide-type-compare .card-main {{
  justify-content: flex-start;
  gap: 1.85rem;
}}
.is-fixed-canvas .compare-grid {{
  flex: 1 1 auto;
  gap: 1.625rem;
}}
.is-fixed-canvas .compare-col {{
  padding: 2.15rem 1.95rem;
  gap: 1.25rem;
}}
.is-fixed-canvas .compare-col-title {{
  font-size: 2.05rem;
  padding-bottom: 1rem;
}}
.is-fixed-canvas .compare-list {{
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
}}
.is-fixed-canvas .compare-list li {{
  flex: 1 1 auto;
  align-items: center;
  padding: 0.75rem 0;
  font-size: 1.72rem;
  line-height: 1.56;
  gap: 1.05rem;
}}
.is-fixed-canvas .compare-list li:last-child {{
  border-bottom: none;
  padding-bottom: 0.75rem;
}}
.is-fixed-canvas .compare-item-num {{
  width: 2.5rem;
  height: 2.5rem;
  font-size: 1.1rem;
  margin-top: 0;
}}
.is-fixed-canvas.slide-type-compare .takeaway-bar {{
  padding: 1.75rem 2rem 1.75rem 2.35rem;
  font-size: 1.75rem;
  line-height: 1.52;
}}
.is-fixed-canvas.slide-type-cta .card-main {{
  justify-content: flex-start;
  gap: 1.65rem;
}}
.is-fixed-canvas .cta-bullets-box {{
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  padding: 0;
  background: transparent;
  border: none;
}}
.is-fixed-canvas .cta-bullets {{
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 1.25rem;
}}
.is-fixed-canvas .cta-bullets.cta-bullets-grid {{
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 1.25rem;
  align-items: stretch;
}}
.is-fixed-canvas .cta-bullets li {{
  flex: 1 1 auto;
  align-items: center;
  padding: 1.55rem 1.85rem;
  border-radius: var(--radius-card);
  background: var(--surface);
  border: 1px solid var(--border);
  font-size: 1.72rem;
  line-height: 1.52;
  gap: 1.25rem;
}}
.is-fixed-canvas .cta-bullets.cta-bullets-grid li {{
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  padding: 2rem 1.35rem;
  gap: 1.15rem;
  font-size: 1.78rem;
  font-weight: 700;
  line-height: 1.42;
  border-top: 4px solid var(--accent);
}}
.is-fixed-canvas .cta-bullet-num {{
  min-width: 3rem;
  height: 3rem;
  font-size: 1.25rem;
  margin-top: 0;
}}
.is-fixed-canvas .cta-action-card {{
  padding: 2.1rem 2.35rem;
}}
.is-fixed-canvas .cta-action-heading {{
  font-size: 2rem;
}}
.is-fixed-canvas .cta-action-pill {{
  font-size: 1.35rem;
  padding: 0.95rem 1.85rem;
}}
.is-fixed-canvas .qr-card {{
  width: 15.5rem;
  padding: 0.9rem;
}}
.is-fixed-canvas .qr-frame {{
  width: 13.75rem;
  height: 13.75rem;
}}
.is-fixed-canvas .qr-caption {{
  font-size: 1.05rem;
}}
.long-section {{
  padding-top: 2.25rem;
  border-top: 2px solid var(--border-strong);
  display: flex;
  flex-direction: column;
  gap: 1.35rem;
}}
.long-section:first-child {{
  padding-top: 0;
  border-top: none;
}}
"""


def _render_slide_inner(
    slide: dict[str, Any],
    *,
    style: str,
    tokens: dict[str, Any],
    qr_cache_dir: Path,
    idx: int,
    compact_chart: bool = False,
    is_fixed: bool = True,
    fmt: str = "xiaohongshu",
) -> str:
    stype = str(slide.get("type") or "points").strip().lower()

    if stype == "cover":
        eyebrow = _esc(slide.get("eyebrow") or "专题策展")
        title = _esc(slide.get("title") or "").replace("\n", "<br>")
        subtitle = _esc(slide.get("subtitle") or "")
        highlights = slide.get("highlights") or []
        meta = _esc(slide.get("meta") or "")
        chips = "".join(f'<span class="highlight-chip">{_esc(h)}</span>' for h in highlights[:4])
        strip_raw = str(slide.get("price_tag") or slide.get("badge") or f"P{idx:02d}").strip()
        strip_html = f'<div class="cover-strip-badge">{_esc(strip_raw)}</div>' if strip_raw else ""
        cover_img = slide.get("image") or slide.get("hero_image")
        if cover_img and Path(str(cover_img)).is_file():
            img_uri = _image_to_data_uri(str(cover_img))
            visual_stage = (
                f'<div class="cover-visual-stage has-product-img" data-yf-layer="主视觉商品">'
                f'<img src="{img_uri}" alt="{title}">'
                f"</div>"
            )
        else:
            visual_stage = (
                f'<div class="cover-visual-stage">{_render_cover_visual_svg(style, tokens)}</div>'
                if is_fixed
                else ""
            )
        return (
            f'<div class="eyebrow-tag">{eyebrow}</div>'
            f'<h1 class="display-title">{title}</h1>'
            + (f'<p class="subtitle">{subtitle}</p>' if subtitle else "")
            + (f'<div class="highlights-row">{chips}</div>' if chips else "")
            + visual_stage
            + f'<div class="cover-hero-box"><div class="cover-meta">{meta}</div>{strip_html}</div>'
        )

    if stype == "points":
        title = _esc(slide.get("title") or "")
        subtitle = _esc(slide.get("subtitle") or "")
        items = slide.get("items") or []
        takeaway = _esc(slide.get("takeaway") or "")
        rows: list[str] = []
        for i, item in enumerate(items, 1):
            it_title = _esc(item.get("title") if isinstance(item, dict) else item)
            raw_desc = str(item.get("desc") or "").strip() if isinstance(item, dict) else ""
            it_desc = _esc(raw_desc)
            raw_tag = str(item.get("tag") or "").strip() if isinstance(item, dict) else ""
            is_redundant_tag = bool(
                raw_tag
                and re.fullmatch(rf"(?:亮点|要点|卖点|特性|第)?\s*0?{i}(?:项|点)?", raw_tag)
            )
            it_tag = "" if is_redundant_tag else _esc(raw_tag)
            tag_html = f'<span class="point-tag">{it_tag}</span>' if it_tag else ""
            desc_html = f'<p class="point-desc">{it_desc}</p>' if it_desc else ""
            card_cls = "point-card point-card-compact" if not it_desc else "point-card"
            rows.append(
                f'<div class="{card_cls}">'
                f'<div class="point-idx">{i:02d}</div>'
                f'<div class="point-body"><div class="point-head"><div class="point-title">{it_title}</div>{tag_html}</div>{desc_html}</div>'
                f'</div>'
            )
        return (
            f'<h2 class="slide-title">{title}</h2>'
            + (f'<p class="subtitle">{subtitle}</p>' if subtitle else "")
            + f'<div class="points-list">{"".join(rows)}</div>'
            + (f'<div class="takeaway-bar">{takeaway}</div>' if takeaway else "")
        )

    if stype in ("data", "chart"):
        title = _esc(slide.get("title") or "")
        subtitle = _esc(slide.get("subtitle") or "")
        kpis = slide.get("kpis") or []
        chart = slide.get("chart")
        insight = _esc(slide.get("insight") or slide.get("highlight") or slide.get("takeaway") or "")
        kpi_cards: list[str] = []
        for k in kpis[:3]:
            val = _esc(k.get("value") or "")
            lbl = _esc(k.get("label") or "")
            delta = _esc(k.get("delta") or "")
            kpi_cards.append(
                f'<div class="kpi-card">'
                f'<div class="kpi-val">{val}</div>'
                f'<div class="kpi-label">{lbl}</div>'
                + (f'<div class="kpi-delta">{delta}</div>' if delta else "")
                + "</div>"
            )
        kpi_cols = max(1, min(3, len(kpi_cards)))
        kpi_html = (
            f'<div class="kpi-grid" style="grid-template-columns:repeat({kpi_cols},1fr);">{"".join(kpi_cards)}</div>'
            if kpi_cards
            else ""
        )
        if isinstance(slide.get("chart_spec"), dict) or slide.get("data_path"):
            chart_svg = _render_editorial_card_chart(
                slide,
                tokens,
                idx=idx,
                fmt=fmt,
                has_kpis=bool(kpi_cards),
            )
            chart_html = (
                f'<div class="chart-box editorial-chart-box" data-yf-layer="数据图表">{chart_svg}</div>'
                if chart_svg
                else ""
            )
        else:
            chart_svg = _render_svg_chart(chart, tokens, compact=compact_chart) if isinstance(chart, dict) else ""
            chart_html = f'<div class="chart-box" data-yf-layer="数据图表">{chart_svg}</div>' if chart_svg else ""
        head_html = (
            f'<div class="slide-head"><h2 class="slide-title">{title}</h2>'
            + (f'<p class="subtitle">{subtitle}</p>' if subtitle else "")
            + "</div>"
        )
        return (
            head_html
            + kpi_html
            + chart_html
            + (f'<div class="takeaway-bar">{insight}</div>' if insight else "")
        )

    if stype == "compare":
        title = _esc(slide.get("title") or "")
        subtitle = _esc(slide.get("subtitle") or "")
        left_title = _esc(slide.get("left_title") or "方案 A")
        right_title = _esc(slide.get("right_title") or "方案 B")
        left_items = "".join(
            f'<li><span class="compare-item-num">{i:02d}</span><span class="compare-item-text">{_esc(x)}</span></li>'
            for i, x in enumerate(slide.get("left_items") or [], 1)
        )
        right_items = "".join(
            f'<li><span class="compare-item-num">{i:02d}</span><span class="compare-item-text">{_esc(x)}</span></li>'
            for i, x in enumerate(slide.get("right_items") or [], 1)
        )
        verdict = _esc(slide.get("verdict") or "")
        return (
            f'<h2 class="slide-title">{title}</h2>'
            + (f'<p class="subtitle">{subtitle}</p>' if subtitle else "")
            + '<div class="compare-grid">'
            + f'<div class="compare-col left-col"><div class="compare-col-title">{left_title}</div><ul class="compare-list">{left_items}</ul></div>'
            + f'<div class="compare-col right-col"><div class="compare-col-title">{right_title}</div><ul class="compare-list">{right_items}</ul></div>'
            + "</div>"
            + (f'<div class="takeaway-bar">{verdict}</div>' if verdict else "")
        )

    # cta 封底页
    title = _esc(slide.get("title") or "")
    subtitle = _esc(slide.get("subtitle") or "")
    raw_bullets = [str(b).strip() for b in (slide.get("bullets") or []) if str(b).strip()]
    use_grid_bullets = bool(
        is_fixed
        and 2 <= len(raw_bullets) <= 3
        and (sum(len(b) for b in raw_bullets) / len(raw_bullets)) <= 18.0
    )
    bullets = "".join(
        f'<li><span class="cta-bullet-num">{i:02d}</span><span class="cta-bullet-text">{_esc(b)}</span></li>'
        for i, b in enumerate(raw_bullets, 1)
    )
    bullets_cls = "cta-bullets cta-bullets-grid" if use_grid_bullets else "cta-bullets"
    bullets_style = (
        f' style="grid-template-columns:repeat({len(raw_bullets)},minmax(0,1fr));"'
        if use_grid_bullets
        else ""
    )
    action_text = _esc(slide.get("action_text") or "")
    qr_url = str(slide.get("qr_url") or "").strip()
    qr_html = ""
    if qr_url:
        inline_qr = _render_qr_inline(qr_url, tokens, qr_cache_dir, idx)
        qr_label = _esc(slide.get("qr_label") or "扫码获取完整资料")
        qr_html = f'<div class="qr-card"><div class="qr-frame">{inline_qr}</div><div class="qr-caption">{qr_label}</div></div>'
    action_heading = _esc(slide.get("action_heading") or "立即开始行动")
    action_left = (
        f'<div class="cta-action-left">'
        f'<div class="cta-action-heading">{action_heading}</div>'
        + (f'<div class="cta-action-pill">{action_text}</div>' if action_text else "")
        + "</div>"
    )
    action_card = f'<div class="cta-action-card">{action_left}{qr_html}</div>' if (action_text or qr_html) else ""
    return (
        f'<h2 class="slide-title">{title}</h2>'
        + (f'<p class="subtitle">{subtitle}</p>' if subtitle else "")
        + (f'<div class="cta-bullets-box"><ul class="{bullets_cls}"{bullets_style}>{bullets}</ul></div>' if bullets else "")
        + action_card
    )


def _render_card_html(
    slide: dict[str, Any],
    *,
    index: int,
    total: int,
    series_title: str,
    brand_footer: str,
    style: str,
    fmt: str,
    tokens: dict[str, Any],
    qr_cache_dir: Path,
) -> str:
    fmt_cfg = CARD_FORMATS[fmt]
    w, h = int(fmt_cfg["width"]), int(fmt_cfg["height"])
    compact_chart = fmt == "square"
    stype = str(slide.get("type") or "points").strip().lower()
    stype_cls = "data" if stype == "chart" else stype
    css = _build_base_css(tokens, style, w, h, auto_height=False)
    swiss_badge = f'<span class="swiss-block">{index:02d}</span>' if style == "swiss-grid" else ""
    body_inner = _render_slide_inner(
        slide,
        style=style,
        tokens=tokens,
        qr_cache_dir=qr_cache_dir,
        idx=index,
        compact_chart=compact_chart,
        is_fixed=True,
        fmt=fmt,
    )
    footer_left = _esc(brand_footer or series_title)
    footer_right = _esc(
        series_title if (series_title and series_title != brand_footer) else f"{index:02d} / {total:02d}"
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{_esc(series_title)} - {index:02d}/{total:02d}</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        f'<main data-yf-poster class="style-{_esc(style)} is-fixed-canvas slide-type-{_esc(stype_cls)}">\n'
        f'  <header class="card-header" data-yf-layer="页眉">\n'
        f'    <div class="header-left">{swiss_badge}<span class="series-kicker">{_esc(series_title)}</span></div>\n'
        f'    <div class="page-counter">{index:02d} / {total:02d}</div>\n'
        "  </header>\n"
        f'  <section class="card-main" data-yf-layer="主体内容">\n'
        f"    {body_inner}\n"
        "  </section>\n"
        f'  <footer class="card-footer" data-yf-layer="页脚">\n'
        f"    <span>{footer_left}</span>\n"
        f"    <span>{footer_right}</span>\n"
        "  </footer>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


def _render_long_infographic_html(
    slides: list[dict[str, Any]],
    *,
    series_title: str,
    brand_footer: str,
    style: str,
    tokens: dict[str, Any],
    qr_cache_dir: Path,
) -> str:
    fmt_cfg = CARD_FORMATS["long-infographic"]
    w, min_h = int(fmt_cfg["width"]), int(fmt_cfg["height"])
    css = _build_base_css(tokens, style, w, min_h, auto_height=True)
    swiss_badge = '<span class="swiss-block">01</span>' if style == "swiss-grid" else ""
    sections: list[str] = []
    for idx, slide in enumerate(slides, 1):
        inner = _render_slide_inner(
            slide,
            style=style,
            tokens=tokens,
            qr_cache_dir=qr_cache_dir,
            idx=idx,
            compact_chart=False,
            is_fixed=False,
        )
        sections.append(f'<section class="long-section" data-yf-layer="模块 {idx:02d}">{inner}</section>')
    return (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8">\n'
        f"<title>{_esc(series_title)}</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        f'<main data-yf-poster class="style-{_esc(style)} is-long-canvas">\n'
        f'  <header class="card-header" data-yf-layer="页眉">\n'
        f'    <div class="header-left">{swiss_badge}<span class="series-kicker">{_esc(series_title)}</span></div>\n'
        f'    <div class="page-counter">LONG · {len(slides):02d} SECTIONS</div>\n'
        "  </header>\n"
        f'  {"".join(sections)}\n'
        f'  <footer class="card-footer" data-yf-layer="页脚">\n'
        f'    <span>{_esc(brand_footer or series_title)}</span>\n'
        f'    <span>{_esc(series_title if (series_title and series_title != brand_footer) else f"{len(slides):02d} SECTIONS")}</span>\n'
        "  </footer>\n"
        "</main>\n"
        "</body>\n"
        "</html>\n"
    )


def _assemble_pdf(png_paths: list[Path], out_pdf: Path) -> Path:
    """用 PyMuPDF 将高清卡片 PNG 精准装配为无白边多页 PDF。"""
    from PIL import Image
    pymupdf = import_pymupdf()
    doc = pymupdf.open()
    try:
        for p in png_paths:
            with Image.open(p) as im:
                pw, ph = im.size
            # 96 DPI 像素 -> 72 DPI PDF 点，精准无白边
            page = doc.new_page(width=pw * 0.75, height=ph * 0.75)
            page.insert_image(page.rect, filename=str(p))
        out_pdf.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out_pdf), deflate=True)
    finally:
        doc.close()
    return out_pdf


def _build_overview_grid(
    png_paths: list[Path],
    out_grid: Path,
    tokens: dict[str, Any],
    *,
    page_labels: list[str] | None = None,
) -> Path:
    """将多页套组拼合为带独立外部顶条（零画面遮挡）的 2 列或 4 列高清总览审阅图。"""
    from PIL import Image, ImageDraw, ImageFont
    if not png_paths:
        raise ValueError("没有可用于拼合总览图的 PNG 卡片。")
    if len(png_paths) == 3:
        cols = 3
    elif len(png_paths) <= 4:
        cols = 2
    else:
        cols = 4
    rows = (len(png_paths) + cols - 1) // cols
    thumb_w = 540
    thumbs: list[Image.Image] = []
    for p in png_paths:
        with Image.open(p) as im:
            rgb = im.convert("RGB")
            ratio = thumb_w / max(1, rgb.width)
            th = max(1, int(round(rgb.height * ratio)))
            thumbs.append(rgb.resize((thumb_w, th), Image.Resampling.LANCZOS))

    header_bar_h = 44
    thumb_h = max(im.height for im in thumbs)
    cell_h = header_bar_h + thumb_h
    gap = 36
    pad = 44
    canvas_w = pad * 2 + cols * thumb_w + (cols - 1) * gap
    canvas_h = pad * 2 + rows * cell_h + (rows - 1) * gap
    canvas = Image.new("RGB", (canvas_w, canvas_h), tokens["surface_alt"])
    draw = ImageDraw.Draw(canvas)
    font_path = find_system_font(cjk=True)
    try:
        title_font = ImageFont.truetype(str(font_path), 20) if font_path else ImageFont.load_default()
    except OSError:
        title_font = ImageFont.load_default()

    for idx, im in enumerate(thumbs):
        r, c = divmod(idx, cols)
        x = pad + c * (thumb_w + gap)
        y = pad + r * (cell_h + gap)
        # 独立外部顶条（位于卡片缩略图正上方，绝不遮挡画面内部 1 像素）
        draw.rectangle(
            (x - 1, y, x + im.width, y + header_bar_h),
            fill=tokens["surface"],
            outline=tokens["border_strong"],
            width=1,
        )
        draw.rectangle((x, y + 10, x + 5, y + header_bar_h - 10), fill=tokens["accent"])
        label = (
            page_labels[idx]
            if page_labels and idx < len(page_labels)
            else f"{idx + 1:02d} · 卡片"
        )
        bbox = draw.textbbox((0, 0), label, font=title_font)
        text_h = bbox[3] - bbox[1]
        ty_text = y + max(0, (header_bar_h - text_h) // 2) - bbox[1]
        draw.text((x + 18, ty_text), label, fill=tokens["ink"], font=title_font)

        # 卡片缩略图严密放置在标题条正下方，带 1px 细边框
        ty = y + header_bar_h
        canvas.paste(im, (x, ty))
        draw.rectangle(
            (x - 1, ty - 1, x + im.width, ty + im.height),
            outline=tokens["border_strong"],
            width=1,
        )

    out_grid.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_grid, "PNG")
    return out_grid


def init_cards_spec(
    out_json: Path,
    *,
    style: str = "editorial-magazine",
    fmt: str = "xiaohongshu",
    palette_name: str = "warm-editorial",
    title: str = "商业平面排版与视觉层级指南",
) -> dict[str, Any]:
    """生成一套真实、完整、反 AI 味的 4 页示范卡片 JSON（含 cover/points/data/cta）。"""
    if style not in CARD_STYLES:
        raise ValueError(f"未知卡片风格 {style!r}，可选：{', '.join(CARD_STYLES)}")
    if fmt not in CARD_FORMATS:
        raise ValueError(f"未知卡片画幅 {fmt!r}，可选：{', '.join(CARD_FORMATS)}")
    if palette_name not in ALL_PALETTES:
        raise ValueError(f"未知色板 {palette_name!r}，可选：{', '.join(ALL_PALETTES)}")

    spec: dict[str, Any] = {
        "title": title,
        "format": fmt,
        "style": style,
        "palette": palette_name,
        "brand_footer": "清禾视觉编辑部 · 原创排版研究",
        "slides": [
            {
                "type": "cover",
                "eyebrow": "视觉编辑手册 · 01 期",
                "title": title,
                "subtitle": "从信息密度控制、OKLCH 感知配色到跨平台多页网格连贯性，建立克制耐看的社媒视觉规范。",
                "highlights": ["三层字阶秩序", "OKLCH 对比度守恒", "多页统一网格"],
                "meta": "适用于品牌内容团队、独立出版人与产品增长设计 · 全流程离线可复用",
            },
            {
                "type": "points",
                "title": "高完读率社媒卡片的四个版式支点",
                "subtitle": "在有限竖屏视口中，用留白与结构替代堆砌式装饰，让读者 3 秒建立阅读路径。",
                "items": [
                    {
                        "title": "一页只承载一个核心判断",
                        "tag": "信息密度",
                        "desc": "单页主观点与 3–4 条支撑论据形成明确主次，避免满屏均等字号导致视觉疲劳。",
                    },
                    {
                        "title": "纸面留白占比保持 35% 以上",
                        "tag": "呼吸空间",
                        "desc": "四周统一页边距配合卡片内边距阶梯，使标题、图表与页脚自然分离。",
                    },
                    {
                        "title": "强调色克制用于数据与编号",
                        "tag": "色彩纪律",
                        "desc": "正文字色保持高对比度中性墨色，品牌主色只点亮关键指标与编号锚点。",
                    },
                ],
                "takeaway": "好版式不是塞进更多元素，而是删去一切不服务于理解的视觉噪音。",
            },
            {
                "type": "data",
                "title": "改版前后四周期图文收藏与完读表现",
                "subtitle": "以统一网格与直标矢量数据图替换零散拼图后，连续四周的自然互动追踪。",
                "kpis": [
                    {"value": "68.4%", "label": "四页完读率", "delta": "较改版前 +19.2 pp"},
                    {"value": "4.7%", "label": "平均收藏转化", "delta": "较改版前 +1.8 pp"},
                    {"value": "12 min", "label": "单套制作耗时", "delta": "结构化 JSON 复用"},
                ],
                "chart": {
                    "kind": "line",
                    "title": "四周图文平均收藏率走势 (%)",
                    "labels": ["第 1 周", "第 2 周", "第 3 周", "第 4 周"],
                    "values": [2.9, 3.4, 4.1, 4.7],
                    "unit": "%",
                    "highlight_last": True,
                },
                "insight": "封面聚焦明确承诺 + 第 3 页给出直观数据图，是拉升收藏转化的核心杠杆。",
            },
            {
                "type": "cta",
                "title": "沉淀你的下一套系列视觉卡片",
                "subtitle": "直接修改结构化 JSON 文案，一键同步输出多平台 PNG、合订 PDF 与分层 PSD。",
                "bullets": [
                    "支持小红书 3:4、Instagram 4:5、1:1 方卡与公众号长信息图无缝切换",
                    "支持从标杆参考图自动抽取 OKLCH 色板，避开默认脏色",
                    "自动执行 DOM 溢出检测与字号收敛，保障每页零裁切交付",
                ],
                "action_text": "收藏本套版式清单 · 下次选题直接复用",
                "qr_url": "https://github.com/huaian1124/yf-design",
                "qr_label": "扫码查看规范文档",
            },
        ],
    }
    write_json(Path(out_json), spec)
    return spec


CARD_AUDIT_SELECTOR = "h1,h2,h3,p,li,.card-title,.card-body,.quote-text,.stat-val"


def render_cards_deck(
    spec: dict[str, Any],
    out_dir: Path | str,
    *,
    fmt: str | None = None,
    style: str | None = None,
    palette_name: str | None = None,
    theme_path: Path | str | None = None,
    reference_image: Path | str | None = None,
    scale: int = 1,
    export_pdf: bool = True,
    export_psd: bool = False,
    psd_grouped: bool = False,
    auto_fit: bool = True,
    strict_layout: bool = False,
    sarif_out: Path | str | None = None,
    pixel_contrast: bool = False,
) -> dict[str, Any]:
    """单次 Chromium 会话渲染整套多页社媒卡片或垂直长信息图，支持 DOM 溢出自愈、PDF 合订、总览拼图与分层/分组 PSD。"""
    chosen_fmt = str(fmt or spec.get("format") or "xiaohongshu").strip().lower()
    if chosen_fmt not in CARD_FORMATS:
        raise ValueError(f"未知画幅 {chosen_fmt!r}，可选：{', '.join(CARD_FORMATS)}")
    chosen_style = str(style or spec.get("style") or "editorial-magazine").strip().lower()
    if chosen_style not in CARD_STYLES:
        raise ValueError(f"未知风格 {chosen_style!r}，可选：{', '.join(CARD_STYLES)}")
    slides = spec.get("slides") or []
    if not isinstance(slides, list) or not slides:
        raise ValueError("卡片规格缺少非空 slides 列表。")

    dpr = max(1, min(3, int(scale)))
    out_root = Path(out_dir).resolve()
    html_dir = out_root / "html"
    qr_cache_dir = out_root / "assets"
    psd_dir = out_root / "psd"
    out_root.mkdir(parents=True, exist_ok=True)
    html_dir.mkdir(parents=True, exist_ok=True)

    eff_theme_path = Path(theme_path) if theme_path is not None else (
        Path(str(spec["theme_path"])) if spec.get("theme_path") else None
    )
    eff_ref_image = Path(reference_image) if reference_image is not None else None
    tokens = _resolve_card_tokens(
        style=chosen_style,
        palette_name=palette_name or spec.get("palette"),
        theme_path=eff_theme_path,
        reference_image=eff_ref_image,
    )
    series_title = str(spec.get("title") or "商业视觉卡片")
    brand_footer = str(spec.get("brand_footer") or "视觉编辑部")
    fmt_cfg = CARD_FORMATS[chosen_fmt]
    width = int(fmt_cfg["width"])
    height = int(fmt_cfg["height"])
    auto_height = bool(fmt_cfg["auto_height"])

    dom_check_js = """() => {
        const root = document.querySelector('[data-yf-poster]');
        const sh = Math.ceil(root.scrollHeight);
        const sw = Math.ceil(root.scrollWidth);
        const ch = Math.round(root.clientHeight);
        const cw = Math.round(root.clientWidth);
        return {
            scrollWidth: sw,
            scrollHeight: sh,
            clientWidth: cw,
            clientHeight: ch,
            overflow: sh > ch + 2 || sw > cw + 2,
        };
    }"""

    page_records: list[dict[str, Any]] = []
    png_paths: list[Path] = []
    psd_paths: list[Path] = []
    layout_issues: list[dict[str, Any]] = []
    layout_pages: list[dict[str, Any]] = []
    pixel_contrast_pages: list[dict[str, Any]] = []
    pixel_contrast_issues: list[dict[str, Any]] = []
    from _poster_audit import audit_poster_geometry, auto_fit_poster_dom, export_poster_sarif

    with open_browser() as browser:
        if auto_height:
            html_str = _render_long_infographic_html(
                slides,
                series_title=series_title,
                brand_footer=brand_footer,
                style=chosen_style,
                tokens=tokens,
                qr_cache_dir=qr_cache_dir,
            )
            html_path = html_dir / "infographic-long.html"
            html_path.write_text(html_str, encoding="utf-8")

            page = browser.new_page(viewport={"width": width, "height": height}, offline=True, device_scale_factor=dpr)
            try:
                page.set_content(html_str, wait_until="load")
                page.emulate_media(media="screen")
                page.evaluate("document.fonts.ready")
                measured_h = int(page.evaluate("() => Math.ceil(document.querySelector('[data-yf-poster]').scrollHeight)"))
                final_h = max(height, measured_h)
                page.set_viewport_size({"width": width, "height": final_h})
                poster_loc = page.locator("[data-yf-poster]")
                png_bytes = poster_loc.screenshot(type="png", animations="disabled")
                png_path = out_root / "infographic-long.png"
                write_artifact(png_path, png_bytes)
                png_paths.append(png_path)
                dom_info = {
                    "scrollWidth": width,
                    "scrollHeight": final_h,
                    "clientWidth": width,
                    "clientHeight": final_h,
                    "overflow": False,
                }
                rec: dict[str, Any] = {
                    "index": 1,
                    "type": "long-infographic",
                    "html": str(html_path),
                    "png": str(png_path),
                    "width": width * dpr,
                    "height": final_h * dpr,
                    "scale_applied": 1.0,
                    "overflow_fixed": False,
                    "dom_check": dom_info,
                }
                if export_psd:
                    psd_dir.mkdir(parents=True, exist_ok=True)
                    psd_bytes = _require_export_layers()(page, poster_loc, png_bytes, scale=float(dpr), grouped=psd_grouped)
                    psd_path = psd_dir / "infographic-long.psd"
                    write_artifact(psd_path, psd_bytes)
                    psd_paths.append(psd_path)
                    rec["psd"] = str(psd_path)
                page_records.append(rec)
            finally:
                page.close()
        else:
            page = browser.new_page(viewport={"width": width, "height": height}, offline=True, device_scale_factor=dpr)
            try:
                total = len(slides)
                for idx, slide in enumerate(slides, 1):
                    html_str = _render_card_html(
                        slide,
                        index=idx,
                        total=total,
                        series_title=series_title,
                        brand_footer=brand_footer,
                        style=chosen_style,
                        fmt=chosen_fmt,
                        tokens=tokens,
                        qr_cache_dir=qr_cache_dir,
                    )
                    page.set_content(html_str, wait_until="load")
                    page.emulate_media(media="screen")
                    page.evaluate("document.fonts.ready")
                    dom_info = page.evaluate(dom_check_js)
                    scale_applied = 1.0
                    fit_meta: dict[str, Any] | None = None
                    overflow_fixed = False
                    if auto_fit:
                        pre_audit = audit_poster_geometry(
                            page,
                            root_selector="[data-yf-poster]",
                            field_selector=CARD_AUDIT_SELECTOR,
                        )
                        if pre_audit["error_count"] > 0:
                            fit_meta = auto_fit_poster_dom(
                                page,
                                root_selector="[data-yf-poster]",
                                field_selector=CARD_AUDIT_SELECTOR,
                            )
                            if fit_meta["applied"]:
                                overflow_fixed = True
                        dom_info = page.evaluate(dom_check_js)
                    if auto_fit and dom_info["overflow"]:
                        for factor in SHRINK_FACTORS:
                            page.evaluate(
                                "(f) => document.documentElement.style.setProperty('--card-scale', String(f))",
                                factor,
                            )
                            dom_info = page.evaluate(dom_check_js)
                            scale_applied = factor
                            if not dom_info["overflow"]:
                                overflow_fixed = True
                                break
                        html_str = html_str.replace(
                            "--card-scale: 1;",
                            f"--card-scale: {scale_applied};",
                            1,
                        )
                    html_path = html_dir / f"card-{idx:02d}.html"
                    page_audit = audit_poster_geometry(
                        page,
                        root_selector="[data-yf-poster]",
                        field_selector=CARD_AUDIT_SELECTOR,
                    )
                    for iss in page_audit.get("issues", []):
                        annotated = dict(iss)
                        annotated["file"] = str(html_path)
                        annotated["page"] = idx
                        layout_issues.append(annotated)
                    layout_pages.append({
                        "index": idx,
                        "passed": page_audit["passed"],
                        "error_count": page_audit["error_count"],
                        "warning_count": page_audit["warning_count"],
                        "auto_fit_applied": bool(fit_meta and fit_meta["applied"]),
                    })
                    html_path.write_text(html_str, encoding="utf-8")

                    poster_loc = page.locator("[data-yf-poster]")
                    png_bytes = poster_loc.screenshot(type="png", animations="disabled")
                    png_path = out_root / f"card-{idx:02d}.png"
                    write_artifact(png_path, png_bytes)
                    png_paths.append(png_path)

                    px_res: dict[str, Any] | None = None
                    if pixel_contrast:
                        from _poster_audit import audit_poster_pixel_contrast

                        has_card_canvas = bool(page.evaluate("() => Boolean(document.querySelector('.card-canvas'))"))
                        px_res = audit_poster_pixel_contrast(
                            page,
                            png_path,
                            root_selector=".card-canvas" if has_card_canvas else None,
                        )
                        pixel_contrast_pages.append({"index": idx, **px_res})
                        for px_iss in px_res.get("issues") or []:
                            annotated_px = dict(px_iss)
                            annotated_px["file"] = str(html_path)
                            annotated_px["page"] = idx
                            pixel_contrast_issues.append(annotated_px)
                            layout_issues.append(annotated_px)

                    rec = {
                        "index": idx,
                        "type": str(slide.get("type") or "points"),
                        "html": str(html_path),
                        "png": str(png_path),
                        "width": width * dpr,
                        "height": height * dpr,
                        "scale_applied": scale_applied,
                        "overflow_fixed": overflow_fixed,
                        "dom_check": dom_info,
                        "layout_audit": page_audit,
                    }
                    if px_res is not None:
                        rec["pixel_contrast"] = px_res
                    _yf_noop_placeholder = {
                    }
                    if export_psd:
                        psd_dir.mkdir(parents=True, exist_ok=True)
                        psd_bytes = _require_export_layers()(page, poster_loc, png_bytes, scale=float(dpr), grouped=psd_grouped)
                        psd_path = psd_dir / f"card-{idx:02d}.psd"
                        write_artifact(psd_path, psd_bytes)
                        psd_paths.append(psd_path)
                        rec["psd"] = str(psd_path)
                    page_records.append(rec)
            finally:
                page.close()

    pdf_path: Path | None = None
    if export_pdf:
        pdf_path = _assemble_pdf(png_paths, out_root / "cards-deck.pdf")

    overview_path: Path | None = None
    if len(png_paths) >= 1 and not auto_height:
        grid_labels = [
            f"{rec['index']:02d} · {SLIDE_TYPE_LABELS.get(str(rec.get('type', '')).strip().lower(), str(rec.get('type', '卡片')))}"
            for rec in page_records
        ]
        overview_path = _build_overview_grid(
            png_paths,
            out_root / "overview-grid.png",
            tokens,
            page_labels=grid_labels,
        )

    layout_error_count = sum(1 for item in layout_issues if item.get("severity") == "error")
    layout_warning_count = sum(1 for item in layout_issues if item.get("severity") == "warning")
    layout_audit_summary: dict[str, Any] = {
        "passed": layout_error_count == 0,
        "error_count": layout_error_count,
        "warning_count": layout_warning_count,
        "pages": layout_pages,
        "issues": layout_issues,
    }
    sarif_saved: Path | None = None
    if sarif_out is not None:
        sarif_saved = export_poster_sarif(
            layout_issues,
            out_root / "cards-deck.html",
            sarif_out,
            tool_name="yf-design-cards-audit",
        )
    manifest: dict[str, Any] = {
        "layout_audit": layout_audit_summary,
        "sarif": str(sarif_saved) if sarif_saved else None,
        "ok": True,
        "title": series_title,
        "format": chosen_fmt,
        "style": chosen_style,
        "palette": tokens["palette_source"],
        "polarity": tokens["polarity"],
        "tailwind_hits": tokens["tailwind_hits"],
        "scale": dpr,
        "page_count": len(page_records),
        "pages": page_records,
        "pngs": [str(p) for p in png_paths],
        "pdf": str(pdf_path) if pdf_path else None,
        "overview_grid": str(overview_path) if overview_path else None,
        "psds": [str(p) for p in psd_paths],
    }
    if pixel_contrast:
        manifest["pixel_contrast"] = {
            "enabled": True,
            "passed": all(bool(p.get("passed", True)) for p in pixel_contrast_pages),
            "error_count": sum(int(p.get("error_count", 0)) for p in pixel_contrast_pages),
            "warning_count": sum(int(p.get("warning_count", 0)) for p in pixel_contrast_pages),
            "pages": pixel_contrast_pages,
            "issues": pixel_contrast_issues,
        }
    manifest_path = write_json(out_root / "cards_manifest.json", manifest)
    manifest["manifest"] = str(manifest_path)
    if strict_layout and layout_error_count > 0:
        raise RuntimeError(f"社媒卡片存在 {layout_error_count} 个 error 级几何裁切问题（PST001），strict_layout 已阻断。")
    return manifest


def build_social_cards(
    spec: dict[str, Any],
    out_dir: Path | str,
    *,
    fmt: str | None = None,
    style: str | None = None,
    palette_name: str | None = None,
    theme_path: Path | str | None = None,
    reference_image: Path | str | None = None,
    scale: int = 1,
    pdf: bool = True,
    psd: bool = False,
    psd_grouped: bool = False,
    auto_fit: bool = True,
    strict_layout: bool = False,
    sarif_out: Path | str | None = None,
    pixel_contrast: bool = False,
    export_pdf: bool | None = None,
    export_psd: bool | None = None,
) -> dict[str, Any]:
    """构建商业社媒多页卡片套组（render_cards_deck 便捷入口，支持 psd_grouped 真分组 PSD 透传）。"""
    return render_cards_deck(
        spec,
        out_dir,
        fmt=fmt,
        style=style,
        palette_name=palette_name,
        theme_path=theme_path,
        reference_image=reference_image,
        scale=scale,
        export_pdf=pdf if export_pdf is None else export_pdf,
        export_psd=psd if export_psd is None else export_psd,
        psd_grouped=psd_grouped,
        auto_fit=auto_fit,
        strict_layout=strict_layout,
        sarif_out=sarif_out,
        pixel_contrast=pixel_contrast,
    )


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="yf-design 商业社媒多页视觉卡片与长信息图引擎")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出全部支持的平台画幅与商业编辑艺术母版")
    p_list.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON")

    p_init = sub.add_parser("init", help="生成 4 页示范商业社媒卡片 JSON 规格")
    p_init.add_argument("out_json", type=Path, help="输出 JSON 路径")
    p_init.add_argument("--style", choices=sorted(CARD_STYLES), default="editorial-magazine")
    p_init.add_argument("--format", dest="fmt", choices=sorted(CARD_FORMATS), default="xiaohongshu")
    p_init.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES))
    p_init.add_argument("--title", default="商业平面排版与视觉层级指南")
    p_init.add_argument("--json", dest="as_json", action="store_true")

    p_build = sub.add_parser("build", help="渲染多页社媒卡片或垂直长信息图")
    p_build.add_argument("spec_json", type=Path, help="卡片规格 JSON 文件")
    p_build.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_build.add_argument("--format", dest="fmt", choices=sorted(CARD_FORMATS), default=None)
    p_build.add_argument("--style", choices=sorted(CARD_STYLES), default=None)
    p_build.add_argument("--palette", default=None, choices=sorted(ALL_PALETTES))
    p_build.add_argument("--theme", type=Path, default=None, help="外部 theme.json 主题文件路径")
    p_build.add_argument("--reference-image", type=Path, default=None, help="从标杆参考图自动抽取 OKLCH 配色")
    p_build.add_argument("--scale", type=int, choices=(1, 2), default=1, help="渲染倍率（1 或 2）")
    p_build.add_argument("--no-pdf", action="store_true", help="跳过合订 PDF 生成")
    p_build.add_argument("--psd", action="store_true", help="同步导出每页可编辑分层 PSD")
    p_build.add_argument("--psd-grouped", action="store_true", help="导出真 Photoshop 图层组文件夹（lsct）分组 PSD")
    p_build.add_argument("--no-auto-fit", action="store_true", help="关闭固定画幅卡片的自动缩字防裁切自愈")
    p_build.add_argument("--strict-layout", action="store_true", help="存在 error 级几何裁切（PST001）时以非 0 状态阻断")
    p_build.add_argument("--sarif", type=Path, default=None, help="导出几何排版审计 OASIS SARIF 2.1.0 JSON 文件")
    p_build.add_argument("--pixel-contrast", action="store_true", help="执行每页像素级复杂背景文字对比度审计（PST003/PST004）")
    p_build.add_argument("--json", dest="as_json", action="store_true")

    args = parser.parse_args(argv)

    if args.command == "list":
        payload = {"ok": True, "formats": CARD_FORMATS, "styles": CARD_STYLES}
        if args.as_json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("支持画幅预设：")
            for k, v in CARD_FORMATS.items():
                print(f"  {k:<18} {v['label']}")
            print("\n支持编辑风格母版：")
            for k, v in CARD_STYLES.items():
                print(f"  {k:<18} {v['label']} — {v['desc']}")
        return 0

    if args.command == "init":
        spec = init_cards_spec(
            args.out_json,
            style=args.style,
            fmt=args.fmt,
            palette_name=args.palette,
            title=args.title,
        )
        res = {"ok": True, "output": str(args.out_json.resolve()), "slides": len(spec["slides"])}
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成 4 页示范卡片规格：{res['output']}")
        return 0

    spec_obj = read_json(args.spec_json)
    manifest = render_cards_deck(
        spec_obj,
        args.out_dir,
        fmt=args.fmt,
        style=args.style,
        palette_name=args.palette,
        theme_path=args.theme,
        reference_image=args.reference_image,
        scale=args.scale,
        export_pdf=not args.no_pdf,
        export_psd=args.psd,
        psd_grouped=args.psd_grouped,
        auto_fit=not args.no_auto_fit,
        strict_layout=args.strict_layout,
        sarif_out=args.sarif,
        pixel_contrast=args.pixel_contrast,
    )
    if args.as_json:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        print(f"已渲染 {manifest['page_count']} 页卡片至 {args.out_dir.resolve()}")
        if manifest.get("pdf"):
            print(f"合订 PDF：{manifest['pdf']}")
        if manifest.get("overview_grid"):
            print(f"总览拼图：{manifest['overview_grid']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
