"""yf-design v5.4.0 一页纸出版级高管多图数据简报编排器（A4 竖版打印 / 16:9 宽屏汇报大屏）。"""
from __future__ import annotations

import argparse
from html import escape
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
from typing import Any



SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import (
    configure_utf8_stdio,
    open_browser,
    read_json,
)
from _spec_schema import prepare_runtime_spec

from palette import (
    check_wcag_contrast,
    ensure_contrast,
    nudge_away_from_tailwind,
)
import viz_editorial

STORYBOARD_LAYOUTS: dict[str, dict[str, Any]] = {
    "a4-portrait": {
        "label": "A4 竖版高管简报（300 DPI 打印）",
        "width": 840,
        "height": 1188,
        "default_cols": 2,
        "desc": "840×1188 逻辑画布，3x 导出 2520×3564 打印级 PNG 与等比 A4 单页 PDF",
    },
    "widescreen-16x9": {
        "label": "16:9 宽屏高管汇报大屏（4K）",
        "width": 1280,
        "height": 720,
        "default_cols": 2,
        "desc": "1280×720 逻辑画布，3x 导出 3840×2160 4K 汇报 PNG 与 16:9 单页 PDF",
    },
}


def list_layouts() -> dict[str, Any]:
    """返回受支持的一页纸简报画布比例、风格与商业图型清单。"""
    return {
        "layouts": [
            {
                "id": lid,
                "label": info["label"],
                "width": info["width"],
                "height": info["height"],
                "default_cols": info["default_cols"],
                "desc": info["desc"],
            }
            for lid, info in STORYBOARD_LAYOUTS.items()
        ],
        "styles": [
            {"id": sid, "label": info["label"], "desc": info["desc"]}
            for sid, info in viz_editorial.EDITORIAL_STYLES.items()
        ],
        "chart_types": list(viz_editorial.EDITORIAL_CHART_TYPES),
    }


def _namespace_svg_ids(svg_text: str, prefix: str) -> str:
    """为内嵌 SVG 的 id 与 url(#id) 添加面板前缀，防止多图共页时渐变 ID 冲突。"""
    ids = re.findall(r'\bid="([^"]+)"', svg_text)
    if not ids:
        return svg_text
    out = svg_text
    for orig_id in dict.fromkeys(ids):
        new_id = f"{prefix}{orig_id}"
        out = out.replace(f'id="{orig_id}"', f'id="{new_id}"')
        out = out.replace(f"url(#{orig_id})", f"url(#{new_id})")
    return out


def _resolve_panel_chart_spec(
    panel: dict[str, Any],
    *,
    base_dir: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """解析单个面板来源：支持内联 chart_spec 或外部 CSV/TSV/XLSX data_path 智能推断。"""
    if isinstance(panel.get("chart_spec"), dict):
        cs = dict(panel["chart_spec"])
        for key in ("title", "subtitle", "source", "unit"):
            if panel.get(key) and not cs.get(key):
                cs[key] = panel[key]
        return cs, "inline"

    raw_dp = panel.get("data_path")
    if raw_dp:
        import data_to_chart
        dp = Path(str(raw_dp))
        if not dp.is_absolute() and base_dir is not None and (base_dir / dp).is_file():
            dp = base_dir / dp
        sheet = panel.get("sheet")
        raw = data_to_chart._load_tabular_raw(dp, sheet=sheet)
        inspection = data_to_chart.inspect_tabular_data(dp, sheet=sheet)
        req_type = str(panel.get("chart_type") or "auto").strip().lower()
        _, resolved_type, rec = data_to_chart._resolve_engine_and_type(
            inspection,
            mode="editorial",
            chart_type=req_type,
        )
        col_by_name = {c["name"]: c for c in inspection["columns"]}
        num_cols_all = [c["name"] for c in inspection["columns"] if c["role"] == "numeric"]
        eff_x = panel.get("x_col") if panel.get("x_col") is not None else rec.get("x_col")
        eff_y = list(panel["y_cols"]) if panel.get("y_cols") else list(rec.get("y_cols") or num_cols_all[:1])
        eff_extra = dict(rec.get("extra") or {})
        eff_unit = str(panel.get("unit") or "")
        if not eff_unit and eff_y:
            eff_unit = str(col_by_name.get(eff_y[0], {}).get("detected_unit") or "")
        built = data_to_chart._build_editorial_spec(
            resolved_type,
            raw["headers"],
            raw["rows"],
            inspection,
            x_col=eff_x,
            y_cols=eff_y,
            extra=eff_extra,
            title=str(panel.get("title") or ""),
            subtitle=str(panel.get("subtitle") or ""),
            source=str(panel.get("source") or ""),
            unit=eff_unit,
        )
        return built, f"data:{dp.name}"

    raise ValueError("每个 storyboard panel 须提供 chart_spec 或 data_path。")


def _compute_grid_rows(panels: list[dict[str, Any]], grid_cols: int) -> int:
    rows = 0
    col_cursor = 0
    for p in panels:
        span = max(1, min(grid_cols, int(p.get("span") or 1)))
        if col_cursor == 0:
            rows += 1
            col_cursor = span
        elif col_cursor + span <= grid_cols:
            col_cursor += span
        else:
            rows += 1
            col_cursor = span
        if col_cursor >= grid_cols:
            col_cursor = 0
    return max(1, rows)


def _artifact_path(out_base: Path, ext: str) -> Path:
    base = Path(out_base)
    if base.suffix.lower() in {".html", ".png", ".pdf"}:
        return base.with_suffix(ext)
    return base.parent / f"{base.name}{ext}"


def _build_storyboard_page_parts(
    spec: dict[str, Any],
    tokens: dict[str, Any],
    *,
    layout_id: str,
    base_dir: Path | None = None,
) -> tuple[str, str, dict[str, Any]]:
    """生成简报核心 HTML 片段、共享 CSS 以及渲染面板元信息。"""
    lay = STORYBOARD_LAYOUTS[layout_id]
    W = int(lay["width"])
    H = int(lay["height"])
    is_wide = layout_id == "widescreen-16x9"

    panels_raw = spec.get("panels") or []
    if not isinstance(panels_raw, list) or not panels_raw:
        raise ValueError("storyboard 规范须包含至少 1 项 panels。")

    grid_cols = max(1, min(3, int(spec.get("grid_cols") or lay["default_cols"])))
    n_rows = _compute_grid_rows(panels_raw, grid_cols)

    kpis = [k for k in (spec.get("kpis") or []) if isinstance(k, dict)][:4]
    takeaways_raw = spec.get("takeaways") or []
    takeaways: list[dict[str, str]] = []
    for item in takeaways_raw[:3]:
        if isinstance(item, dict):
            takeaways.append({
                "title": str(item.get("title") or "").strip(),
                "body": str(item.get("body") or "").strip(),
            })
        elif str(item).strip():
            takeaways.append({"title": "", "body": str(item).strip()})

    # 精确垂直预算分配，确保多图区与 KPI/结论区严丝合缝贴合一页物理画布
    pad_x = 28 if not is_wide else 32
    pad_y = 22 if not is_wide else 18
    gap = 12 if not is_wide else 12
    masthead_h = 84 if not is_wide else 68
    kpi_h = (66 if not is_wide else 56) if kpis else 0
    takeaway_h = (88 if not is_wide else 66) if takeaways else 0
    footer_h = 22
    section_count = 2 + (1 if kpis else 0) + (1 if takeaways else 0)
    avail_panels_h = max(
        220,
        H - 2 * pad_y - masthead_h - kpi_h - takeaway_h - footer_h - gap * section_count,
    )
    row_h = max(140.0, (avail_panels_h - gap * max(0, n_rows - 1)) / float(n_rows))
    inner_w = W - 2 * pad_x
    col_w = (inner_w - gap * max(0, grid_cols - 1)) / float(grid_cols)

    # 预解析全部面板规范，确保同行并排卡片的眉题节奏统一、绘图区顶边齐平
    resolved_panels: list[tuple[int, dict[str, Any], dict[str, Any], str]] = []
    for idx, panel in enumerate(panels_raw):
        if not isinstance(panel, dict):
            continue
        chart_spec, origin = _resolve_panel_chart_spec(panel, base_dir=base_dir)
        resolved_panels.append((idx, panel, dict(chart_spec), origin))

    any_kicker = any(str(cs.get("kicker") or "").strip() for _, _, cs, _ in resolved_panels)
    for _, _, cs, origin in resolved_panels:
        if any_kicker and not str(cs.get("kicker") or "").strip():
            cs["kicker"] = "自动数据洞察" if origin.startswith("data:") else "核心指标分析"

    # 渲染每个面板的自适应 SVG
    panel_cards_html: list[str] = []
    panel_meta: list[dict[str, Any]] = []
    for idx, panel, chart_spec, origin in resolved_panels:
        span = max(1, min(grid_cols, int(panel.get("span") or 1)))
        slot_w = col_w * span + gap * (span - 1)
        slot_h = row_h
        # 半栏窄卡采用 480px 紧凑逻辑画布，避免等比缩小时印刷字号偏小
        min_svg_w = 480 if span == 1 and not is_wide else 540
        svg_w = max(min_svg_w, int(round(slot_w)))
        svg_h = max(260, int(round(svg_w * (slot_h / max(160.0, slot_w)))))

        rendered = viz_editorial.render_editorial_svg(
            chart_spec,
            style=tokens["style"],
            palette_name=tokens["palette_name"] if tokens["style"] == "editorial" else None,
            theme_mode=tokens["theme_mode"],
            width=svg_w,
            height=svg_h,
        )
        ns_svg = _namespace_svg_ids(rendered["svg"], f"sb{idx}_")
        # 注入 preserveAspectRatio 以便在固定网格槽位中优雅居中填充
        ns_svg = ns_svg.replace(
            "<svg ",
            '<svg preserveAspectRatio="xMidYMid meet" ',
            1,
        )
        span_cls = f" sb-span-{span}" if span > 1 else ""
        panel_cards_html.append(
            f'<section class="sb-panel{span_cls}" aria-label="{escape(str(chart_spec.get("title") or f"图表 {idx + 1}"))}">'
            f"{ns_svg}"
            f"</section>"
        )
        panel_meta.append({
            "index": idx,
            "chart_type": rendered["chart_type"],
            "origin": origin,
            "span": span,
            "svg_width": rendered["width"],
            "svg_height": rendered["height"],
        })

    # 安全配色与对比度校准（零 Tailwind 默认原值色，全部满足 WCAG AA）
    bg = nudge_away_from_tailwind(tokens["bg"])
    surface = nudge_away_from_tailwind(tokens["surface"])
    ink = ensure_contrast(tokens["ink"], bg, dark_bg=tokens["is_dark"], min_ratio=7.0)
    ink_surf = ensure_contrast(tokens["ink"], surface, dark_bg=tokens["is_dark"], min_ratio=7.0)
    ink_sec = ensure_contrast(tokens["ink_sec"], bg, dark_bg=tokens["is_dark"], min_ratio=4.8)
    ink_sec_surf = ensure_contrast(tokens["ink_sec"], surface, dark_bg=tokens["is_dark"], min_ratio=4.8)
    ink_muted = ensure_contrast(tokens["ink_muted"], bg, dark_bg=tokens["is_dark"], min_ratio=4.65)
    accent_bg = ensure_contrast(tokens["accent"], bg, dark_bg=tokens["is_dark"], min_ratio=4.65)
    accent_surf = ensure_contrast(tokens["accent"], surface, dark_bg=tokens["is_dark"], min_ratio=4.65)
    grid_col = nudge_away_from_tailwind(tokens["grid"])
    top_bar = nudge_away_from_tailwind(tokens["top_bar"])
    badge_pos_bg = nudge_away_from_tailwind(tokens["badge_pos_bg"])
    badge_pos_fg = ensure_contrast(tokens["badge_pos_fg"], badge_pos_bg, dark_bg=tokens["is_dark"], min_ratio=4.65)
    badge_neg_bg = nudge_away_from_tailwind(tokens["badge_neg_bg"])
    badge_neg_fg = ensure_contrast(tokens["badge_neg_fg"], badge_neg_bg, dark_bg=tokens["is_dark"], min_ratio=4.65)

    # 顶标装饰条
    st = tokens["style"]
    if st == "economist":
        mast_bar = (
            '<div class="sb-econ-rule"></div>'
            '<div class="sb-econ-flag"></div>'
        )
    elif st == "ft":
        mast_bar = '<div class="sb-ft-bar"></div>'
    elif st == "mckinsey":
        mast_bar = '<div class="sb-mck-rule"></div>'
    else:
        mast_bar = '<div class="sb-ed-bar"></div>'

    kicker = str(spec.get("kicker") or "EXECUTIVE DATA BRIEF").strip()
    title = str(spec.get("title") or "高管数据洞察简报").strip()
    subtitle = str(spec.get("subtitle") or "").strip()
    date_str = str(spec.get("date") or spec.get("issue") or "").strip()

    masthead_html = (
        f'<header class="sb-masthead">'
        f"{mast_bar}"
        f'<div class="sb-mast-top">'
        f'<span class="sb-kicker">{escape(kicker.upper())}</span>'
        + (f'<span class="sb-date">{escape(date_str)}</span>' if date_str else "")
        + f"</div>"
        f'<h1 class="sb-title">{escape(title)}</h1>'
        + (f'<p class="sb-subtitle">{escape(subtitle)}</p>' if subtitle else "")
        + f"</header>"
    )

    # KPI 指标速览横条
    kpi_html = ""
    if kpis:
        kpi_cards: list[str] = []
        for k in kpis:
            klbl = str(k.get("label") or k.get("title") or "")
            kval = str(k.get("value") or "")
            kdelta = str(k.get("delta") or "").strip()
            pos = bool(k.get("positive", not kdelta.startswith(("-", "\u2212"))))
            badge_cls = "sb-badge-pos" if pos else "sb-badge-neg"
            badge_el = f'<span class="sb-badge {badge_cls}">{escape(kdelta)}</span>' if kdelta else ""
            kpi_cards.append(
                f'<div class="sb-kpi-card">'
                f'<div class="sb-kpi-label">{escape(klbl)}</div>'
                f'<div class="sb-kpi-row">'
                f'<span class="sb-kpi-val">{escape(kval)}</span>'
                f"{badge_el}"
                f"</div>"
                f"</div>"
            )
        kpi_html = f'<section class="sb-kpi-strip" style="grid-template-columns:repeat({len(kpis)},minmax(0,1fr));">{"".join(kpi_cards)}</section>'

    # 底部核心洞察与行动建议
    takeaway_html = ""
    if takeaways:
        t_cards: list[str] = []
        for ti, t in enumerate(takeaways, start=1):
            t_title = t["title"] or f"关键结论 {ti}"
            t_cards.append(
                f'<div class="sb-takeaway-card">'
                f'<div class="sb-takeaway-head"><span class="sb-takeaway-idx">0{ti}</span>'
                f'<span class="sb-takeaway-title">{escape(t_title)}</span></div>'
                + (f'<p class="sb-takeaway-copy">{escape(t["body"])}</p>' if t["body"] else "")
                + f"</div>"
            )
        takeaway_html = (
            f'<section class="sb-takeaways" style="grid-template-columns:repeat({len(takeaways)},minmax(0,1fr));">'
            f'{"".join(t_cards)}'
            f"</section>"
        )

    # 统一出处底栏
    source = str(spec.get("source") or "").strip()
    note = str(spec.get("note") or "").strip()
    foot_parts: list[str] = []
    if note:
        foot_parts.append(note if re.match(r"^(?:Note\s*:|注\s*[:：])", note, re.IGNORECASE) else f"注：{note}")
    if source:
        clean_src = re.sub(r"^(?:数据)?来源\s*[:：]\s*", "", source).strip()
        foot_parts.append(f"来源：{clean_src}" if clean_src else source)
    footer_text = "  |  ".join(foot_parts) if foot_parts else "yf-design Editorial Data Storyboard"
    footer_html = f'<footer class="sb-footer"><span>{escape(footer_text)}</span></footer>'

    panels_grid_html = (
        f'<section class="sb-panels" style="grid-template-columns:repeat({grid_cols},minmax(0,1fr));'
        f'grid-template-rows:repeat({n_rows},minmax(0,1fr));">'
        f'{"".join(panel_cards_html)}'
        f"</section>"
    )

    inner_html = (
        f'<article class="sb-page">'
        f"{masthead_html}"
        f"{kpi_html}"
        f"{panels_grid_html}"
        f"{takeaway_html}"
        f"{footer_html}"
        f"</article>"
    )

    shared_css = f"""
:root {{
  color-scheme: {"dark" if tokens["is_dark"] else "light"};
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  font-size: 16px;
  line-height: 1.5;
  background-color: {bg};
  color: {ink};
  font-family: {tokens["font_sans"]};
  -webkit-font-smoothing: antialiased;
}}
.sb-page {{
  width: 100%;
  max-width: {W}px;
  height: {H}px;
  background-color: {bg};
  color: {ink};
  padding: {pad_y}px {pad_x}px;
  display: flex;
  flex-direction: column;
  gap: {gap}px;
  overflow: hidden;
  position: relative;
}}
.sb-masthead {{
  flex: 0 0 auto;
  display: flex;
  flex-direction: column;
  gap: 3px;
}}
.sb-econ-rule {{
  width: 100%;
  height: 2.5px;
  background-color: {top_bar};
  margin-bottom: 2px;
}}
.sb-econ-flag {{
  width: 44px;
  height: 10px;
  background-color: {top_bar};
  margin-bottom: 4px;
}}
.sb-ft-bar {{
  width: 64px;
  height: 4px;
  background-color: {top_bar};
  margin-bottom: 4px;
}}
.sb-mck-rule {{
  width: 100%;
  height: 2px;
  background-color: {top_bar};
  margin-bottom: 4px;
}}
.sb-ed-bar {{
  width: 48px;
  height: 4px;
  border-radius: 2px;
  background-color: {top_bar};
  margin-bottom: 4px;
}}
.sb-mast-top {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 12px;
}}
.sb-kicker {{
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: {accent_bg};
}}
.sb-date {{
  font-size: 11px;
  font-weight: 600;
  color: {ink_muted};
  font-variant-numeric: tabular-nums;
}}
.sb-title {{
  margin: 0;
  font-family: {tokens["font_title"]};
  font-size: {21 if not is_wide else 20}px;
  line-height: 1.24;
  font-weight: 700;
  color: {ink};
}}
.sb-subtitle {{
  margin: 0;
  font-size: 13px;
  line-height: 1.38;
  color: {ink_sec};
}}
.sb-kpi-strip {{
  flex: 0 0 auto;
  display: grid;
  gap: {gap}px;
}}
.sb-kpi-card {{
  background-color: {surface};
  color: {ink_surf};
  border: 1px solid {grid_col};
  border-radius: 7px;
  padding: {8 if is_wide else 10}px 12px;
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 0;
}}
.sb-kpi-label {{
  font-size: 11px;
  font-weight: 600;
  color: {ink_sec_surf};
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}}
.sb-kpi-row {{
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}}
.sb-kpi-val {{
  font-family: {tokens["font_num"]};
  font-size: {19 if is_wide else 21}px;
  font-weight: 700;
  line-height: 1.15;
  color: {ink_surf};
  font-variant-numeric: tabular-nums;
}}
.sb-badge {{
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-family: {tokens["font_num"]};
  font-size: 11px;
  font-weight: 700;
  line-height: 1.3;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}}
.sb-badge-pos {{
  background-color: {badge_pos_bg};
  color: {badge_pos_fg};
}}
.sb-badge-neg {{
  background-color: {badge_neg_bg};
  color: {badge_neg_fg};
}}
.sb-panels {{
  flex: 1 1 0;
  min-height: 0;
  display: grid;
  gap: {gap}px;
}}
.sb-panel {{
  background-color: {surface};
  border: 1px solid {grid_col};
  border-radius: 8px;
  padding: 6px;
  min-width: 0;
  min-height: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.sb-panel.sb-span-2 {{
  grid-column: span 2;
}}
.sb-panel.sb-span-3 {{
  grid-column: span 3;
}}
.sb-panel svg {{
  display: block;
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 100%;
}}
.sb-takeaways {{
  flex: 0 0 auto;
  display: grid;
  gap: {gap}px;
}}
.sb-takeaway-card {{
  background-color: {surface};
  color: {ink_surf};
  border: 1px solid {grid_col};
  border-left: 3px solid {top_bar};
  border-radius: 6px;
  padding: {7 if is_wide else 9}px 11px;
  min-width: 0;
}}
.sb-takeaway-head {{
  display: flex;
  align-items: baseline;
  gap: 6px;
  margin-bottom: 2px;
}}
.sb-takeaway-idx {{
  font-family: {tokens["font_num"]};
  font-size: 11px;
  font-weight: 700;
  color: {accent_surf};
}}
.sb-takeaway-title {{
  font-size: 12.5px;
  font-weight: 700;
  color: {ink_surf};
}}
.sb-takeaway-copy {{
  margin: 0;
  font-size: 11.5px;
  line-height: 1.4;
  color: {ink_sec_surf};
}}
.sb-footer {{
  flex: 0 0 auto;
  border-top: 1px solid {grid_col};
  padding-top: 5px;
  font-size: 11px;
  line-height: 1.3;
  color: {ink_muted};
  display: flex;
  justify-content: space-between;
}}
.ed-mark:focus-visible {{
  outline: 2px solid {accent_bg};
  outline-offset: 2px;
}}
"""
    return inner_html, shared_css, {
        "width": W,
        "height": H,
        "grid_cols": grid_cols,
        "grid_rows": n_rows,
        "panels": panel_meta,
        "kpi_count": len(kpis),
        "takeaway_count": len(takeaways),
    }


def _build_interactive_storyboard_html(
    inner_html: str,
    shared_css: str,
    tokens: dict[str, Any],
    title: str,
    width: int,
) -> str:
    tip_bg = nudge_away_from_tailwind(tokens["tooltip_bg"])
    tip_fg = ensure_contrast(tokens["tooltip_fg"], tip_bg, dark_bg=not tokens["is_dark"], min_ratio=7.0)
    safe_title = escape(title or "Executive Data Storyboard")
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{safe_title}</title>
<style>
{shared_css}
.sb-stage {{
  width: 100%;
  max-width: {width + 32}px;
  margin: 0 auto;
  padding: 16px;
}}
#ed-tip {{
  position: fixed;
  z-index: 20;
  pointer-events: none;
  opacity: 0;
  padding: 8px 12px;
  border-radius: 6px;
  background-color: {tip_bg};
  color: {tip_fg};
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  max-width: 320px;
  transition: opacity 0.12s ease;
}}
#ed-tip.visible {{
  opacity: 1;
}}
@media (prefers-reduced-motion: reduce) {{
  #ed-tip {{
    transition: none;
  }}
}}
</style>
</head>
<body>
<main class="sb-stage">
  {inner_html}
</main>
<div id="ed-tip" role="status" aria-live="polite"></div>
<script>
(() => {{
  const tip = document.getElementById("ed-tip");
  if (!tip) return;
  const show = (el, x, y) => {{
    const text = el.getAttribute("data-tip");
    if (!text) return;
    tip.textContent = text;
    tip.classList.add("visible");
    const rect = tip.getBoundingClientRect();
    const left = Math.min(window.innerWidth - rect.width - 12, Math.max(12, x + 14));
    const top = Math.min(window.innerHeight - rect.height - 12, Math.max(12, y - rect.height - 12));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }};
  const hide = () => tip.classList.remove("visible");
  document.addEventListener("pointermove", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      show(target, e.clientX, e.clientY);
    }} else {{
      hide();
    }}
  }});
  document.addEventListener("focusin", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      const r = target.getBoundingClientRect();
      show(target, r.left + r.width / 2, r.top);
    }}
  }});
  document.addEventListener("focusout", hide);
}})();
</script>
</body>
</html>
"""


def _build_export_storyboard_html(
    inner_html: str,
    shared_css: str,
    width: int,
    height: int,
    bg: str,
) -> str:
    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8' />"
        f"<style>{shared_css}"
        f"@page{{size:{width}px {height}px;margin:0;}}"
        f"html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background-color:{bg};}}"
        f".sb-page{{width:{width}px;max-width:{width}px;height:{height}px;margin:0;}}"
        f"</style></head><body>{inner_html}</body></html>"
    )


def render_storyboard(
    spec: dict[str, Any],
    out_base: Path,
    *,
    layout: str = "a4-portrait",
    style: str | None = None,
    palette_name: str | None = None,
    theme_mode: str = "light",
    formats: tuple[str, ...] = ("html", "png", "pdf"),
    scale: int = 3,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """渲染一页纸高管多图数据简报（支持交互 HTML、300 DPI / 4K PNG 与等比单页 PDF）。"""
    if not isinstance(spec, dict):
        raise ValueError("spec 须为字典对象。")
    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("storyboard", spec)
    lay_key = str(layout or spec.get("layout") or "a4-portrait").strip().lower()
    if lay_key not in STORYBOARD_LAYOUTS:
        raise ValueError(f"未知画布比例 {lay_key!r}，可选：{', '.join(STORYBOARD_LAYOUTS)}")

    chosen_style = str(style or spec.get("style") or "economist").strip().lower()
    chosen_palette = palette_name or spec.get("palette")
    chosen_mode = str(theme_mode or spec.get("theme_mode") or "light").strip().lower()
    tokens = viz_editorial.resolve_editorial_tokens(
        style=chosen_style,
        palette_name=chosen_palette,
        theme_mode=chosen_mode,
    )

    inner_html, shared_css, layout_meta = _build_storyboard_page_parts(
        spec,
        tokens,
        layout_id=lay_key,
        base_dir=base_dir,
    )
    w = int(layout_meta["width"])
    h = int(layout_meta["height"])

    out_base = Path(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    fmt_set = tuple(dict.fromkeys(str(f).strip().lower() for f in formats if str(f).strip()))
    outputs: dict[str, str] = {}

    if "html" in fmt_set:
        html_path = _artifact_path(out_base, ".html")
        html_doc = _build_interactive_storyboard_html(
            inner_html,
            shared_css,
            tokens,
            str(spec.get("title") or "Executive Data Storyboard"),
            w,
        )
        html_path.write_text(html_doc, encoding="utf-8")
        outputs["html"] = str(html_path)

    if "png" in fmt_set or "pdf" in fmt_set:
        dpr = max(1, int(scale))
        export_html = _build_export_storyboard_html(inner_html, shared_css, w, h, tokens["bg"])
        with open_browser() as browser:
            page = browser.new_page(
                viewport={"width": w, "height": h},
                offline=True,
                device_scale_factor=dpr,
            )
            try:
                page.set_content(export_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : Promise.resolve()")
                if "png" in fmt_set:
                    from PIL import Image
                    png_path = _artifact_path(out_base, ".png")
                    raw_png = page.screenshot(type="png", full_page=False)
                    with Image.open(BytesIO(raw_png)) as im:
                        im.save(png_path, format="PNG", dpi=(300, 300))
                    outputs["png"] = str(png_path)
                if "pdf" in fmt_set:
                    pdf_path = _artifact_path(out_base, ".pdf")
                    page.pdf(
                        path=str(pdf_path),
                        width=f"{w}px",
                        height=f"{h}px",
                        print_background=True,
                        margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                    )
                    outputs["pdf"] = str(pdf_path)
            finally:
                page.close()

    contrast_body = check_wcag_contrast(tokens["ink"], tokens["bg"])
    return {
        "ok": True,
        "layout": lay_key,
        "style": tokens["style"],
        "width": w,
        "height": h,
        "scale": int(scale),
        "outputs": outputs,
        **({"spec_aliases": _spec_aliases} if _spec_aliases else {}),
        **({"spec_warnings": _spec_warnings} if _spec_warnings else {}),
        "meta": {
            "palette_name": tokens["palette_name"],
            "theme_mode": tokens["theme_mode"],
            "contrast_ratio": contrast_body["ratio"],
            **layout_meta,
        },
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="viz_storyboard.py",
        description="yf-design 一页纸高管多图数据简报编排器（A4 竖版打印 / 16:9 宽屏汇报大屏）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出全部画布比例、风格与商业图型清单")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出目录")

    p_render = sub.add_parser("render", help="按 JSON 规范渲染一页纸高管多图数据简报")
    p_render.add_argument("spec", type=Path, help="简报规范 JSON 文件路径")
    p_render.add_argument("--out", required=True, type=Path, help="输出基础路径（自动补全后缀）")
    p_render.add_argument("--layout", choices=tuple(STORYBOARD_LAYOUTS.keys()), default="a4-portrait", help="画布比例")
    p_render.add_argument("--style", choices=tuple(viz_editorial.EDITORIAL_STYLES.keys()), default=None, help="视觉风格")
    p_render.add_argument("--palette", default=None, help="editorial 风格的 OKLCH 策展色板名")
    p_render.add_argument("--theme-mode", choices=("light", "dark"), default="light", help="浅/深模式")
    p_render.add_argument("--formats", default="html,png,pdf", help="导出格式（逗号分隔：html,png,pdf）")
    p_render.add_argument("--scale", type=int, default=3, help="PNG 渲染倍频（默认 3x）")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出渲染结果")

    args = parser.parse_args(argv)
    if args.command == "list":
        cat = list_layouts()
        if args.json:
            print(json.dumps(cat, ensure_ascii=False, indent=2))
        else:
            print("可用画布比例：")
            for item in cat["layouts"]:
                print(f"  - {item['id']:<18} {item['width']}x{item['height']}  {item['label']}")
            print("视觉风格：")
            for item in cat["styles"]:
                print(f"  - {item['id']:<12} {item['label']}")
        return 0

    spec_path = Path(args.spec).resolve()
    spec_obj = read_json(spec_path)
    fmts = tuple(f.strip().lower() for f in str(args.formats).split(",") if f.strip())
    res = render_storyboard(
        spec_obj,
        args.out,
        layout=args.layout,
        style=args.style,
        palette_name=args.palette,
        theme_mode=args.theme_mode,
        formats=fmts,
        scale=args.scale,
        base_dir=spec_path.parent,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已生成一页纸简报 {res['layout']} / {res['style']} ({res['width']}x{res['height']}):")
        for k, v in res["outputs"].items():
            print(f"  [{k.upper()}] {v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
