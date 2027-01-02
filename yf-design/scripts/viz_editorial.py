"""yf-design 商业与数据新闻级零 CDN SVG + Chromium 图表引擎（薄门面 + CLI）。

核心实现已拆分至同目录内部子包 `_viz_editorial/`：
- `tokens.py`: 配色令牌、文本排印、防碰撞求解与页眉页脚原语
- `charts_core.py`: 10 类基础编辑图型渲染器
- `charts_advanced.py`: 8 类高级图型渲染器、Hex Tile 地图与布局辅助
- `interactive.py`: 零 CDN 交互 HTML（动效、系列聚焦与离线工具栏）与导出画布
"""
from __future__ import annotations

import argparse
from html import escape
import importlib
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from typing import Any



SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, open_browser, read_json
# prepare_runtime_spec 由 PEP 562 __getattr__ 与函数内按需懒导入提供
from palette import ALL_PALETTES, check_wcag_contrast

EDITORIAL_CHART_TYPES: tuple[str, ...] = (
    "story_line",
    "bar_ranked",
    "waterfall",
    "lollipop",
    "dumbbell_delta",
    "bump",
    "slope_story",
    "kpi_sparkgrid",
    "small_multiples",
    "marimekko",
    "fan_forecast",
    "bullet_target",
    "cohort_heatmap",
    "stacked_bar_100",
    "sparkline_table",
    "hex_tile_map",
    "treemap",
    "ridgeline",
)
_EDITORIAL_STYLE_IDS: tuple[str, ...] = ("ft", "economist", "mckinsey", "editorial")

_LAZY_EXPORTS: tuple[str, ...] = (

    "EDITORIAL_STYLES",
    "_CHART_META",
    "_CHINA_ALIAS_MAP",
    "_CHINA_HEX_TILES",
    "_WORLD_ALIAS_MAP",
    "_WORLD_HEX_TILES",
    "_best_ink_on_bg",
    "_build_export_canvas_html",
    "_build_interactive_html",
    "_default_plot_height",
    "_draw_bar_ranked",
    "_draw_bullet_target",
    "_draw_bump",
    "_draw_cohort_heatmap",
    "_draw_dumbbell_delta",
    "_draw_fan_forecast",
    "_draw_hex_tile_map",
    "_draw_kpi_sparkgrid",
    "_draw_lollipop",
    "_draw_marimekko",
    "_draw_ridgeline",
    "_draw_slope_story",
    "_draw_small_multiples",
    "_draw_sparkline_table",
    "_draw_stacked_bar_100",
    "_draw_story_line",
    "_draw_treemap",
    "_draw_waterfall",
    "_estimate_text_width",
    "_finalize_footer",
    "_fmt_num",
    "_infer_decimals",
    "_interpolate_oklch",
    "_nice_ticks",
    "_normalize_china_region",
    "_normalize_world_region",
    "_render_header_and_footer",
    "_render_subtitle_svg",
    "_render_wrapped_legend",
    "_squarify_layout",
    "_truncate_text_to_width",
    "_wrap_text",
    "resolve_editorial_tokens",
    "solve_label_collisions",
)


def render_editorial_svg(
    spec: dict[str, Any],
    *,
    style: str | None = None,
    palette_name: str | None = None,
    theme_mode: str = "light",
    width: int = 920,
    height: int | None = None,
) -> dict[str, Any]:
    """渲染独立纯净出版级矢量 SVG 图表并返回完整元信息字典。"""
    from _viz_editorial import (
        _default_plot_height,
        _draw_bar_ranked,
        _draw_bullet_target,
        _draw_bump,
        _draw_cohort_heatmap,
        _draw_dumbbell_delta,
        _draw_fan_forecast,
        _draw_hex_tile_map,
        _draw_kpi_sparkgrid,
        _draw_lollipop,
        _draw_marimekko,
        _draw_ridgeline,
        _draw_slope_story,
        _draw_small_multiples,
        _draw_sparkline_table,
        _draw_stacked_bar_100,
        _draw_story_line,
        _draw_treemap,
        _draw_waterfall,
        _finalize_footer,
        _render_header_and_footer,
        resolve_editorial_tokens,
    )
    if not isinstance(spec, dict):
        raise ValueError("spec 须为字典对象。")
    chart_type = str(spec.get("type") or spec.get("chart_type") or "").strip().lower()
    if chart_type not in EDITORIAL_CHART_TYPES:
        raise ValueError(f"未知图表类型 {chart_type!r}，可选：{', '.join(EDITORIAL_CHART_TYPES)}")

    chosen_style = str(style or spec.get("style") or "ft").strip().lower()
    chosen_palette = palette_name or spec.get("palette")
    chosen_mode = str(theme_mode or spec.get("theme_mode") or "light").strip().lower()
    tokens = resolve_editorial_tokens(style=chosen_style, palette_name=chosen_palette, theme_mode=chosen_mode)

    w = max(560, int(width))
    pad_x = 34.0
    header_svg, plot_top, footer_tpl, footer_h = _render_header_and_footer(spec, tokens, w, pad_x)
    plot_h = float(_default_plot_height(chart_type, spec))
    if height is not None:
        h = max(int(plot_top + footer_h + 180), int(height))
        plot_h = h - plot_top - footer_h
    else:
        h = int(math.ceil(plot_top + plot_h + footer_h))

    draw_map = {
        "story_line": _draw_story_line,
        "bar_ranked": _draw_bar_ranked,
        "waterfall": _draw_waterfall,
        "lollipop": _draw_lollipop,
        "dumbbell_delta": _draw_dumbbell_delta,
        "bump": _draw_bump,
        "slope_story": _draw_slope_story,
        "kpi_sparkgrid": _draw_kpi_sparkgrid,
        "small_multiples": _draw_small_multiples,
        "marimekko": _draw_marimekko,
        "fan_forecast": _draw_fan_forecast,
        "bullet_target": _draw_bullet_target,
        "cohort_heatmap": _draw_cohort_heatmap,
        "stacked_bar_100": _draw_stacked_bar_100,
        "sparkline_table": _draw_sparkline_table,
        "hex_tile_map": _draw_hex_tile_map,
        "treemap": _draw_treemap,
        "ridgeline": _draw_ridgeline,
    }
    defs_svg, body_svg = draw_map[chart_type](spec, tokens, w, plot_top, plot_h, pad_x)
    footer_svg = _finalize_footer(footer_tpl, tokens, w, h, pad_x, footer_h)

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
        f'role="img" aria-label="{escape(str(spec.get("title") or chart_type))}">\n'
        f"<defs>\n"
        f"<style>text{{font-variant-numeric:tabular-nums;}}.ed-mark{{cursor:pointer;}}</style>\n"
        f"{defs_svg}\n"
        f"</defs>\n"
        f'<rect x="0" y="0" width="{w}" height="{h}" fill="{tokens["bg"]}" />\n'
        f"{header_svg}\n"
        f"{body_svg}\n"
        f"{footer_svg}\n"
        f"</svg>\n"
    )

    contrast_body = check_wcag_contrast(tokens["ink"], tokens["bg"])
    return {
        "svg": svg_text,
        "width": w,
        "height": h,
        "style": tokens["style"],
        "chart_type": chart_type,
        "meta": {
            "palette_name": tokens["palette_name"],
            "theme_mode": tokens["theme_mode"],
            "bg": tokens["bg"],
            "ink": tokens["ink"],
            "accent": tokens["accent"],
            "contrast_ratio": contrast_body["ratio"],
        },
    }


def _artifact_path(out_base: Path, ext: str) -> Path:
    base = Path(out_base)
    if base.suffix.lower() in {".svg", ".png", ".pdf", ".html"}:
        return base.with_suffix(ext)
    return base.parent / f"{base.name}{ext}"


def render_editorial_chart(
    spec: dict[str, Any],
    out_base: Path,
    *,
    style: str | None = None,
    palette_name: str | None = None,
    theme_mode: str = "light",
    width: int = 920,
    height: int | None = None,
    formats: tuple[str, ...] = ("svg", "png", "pdf", "html"),
    scale: int = 3,
    animate: bool = True,
) -> dict[str, Any]:
    """一键导出出版级图表四件套（SVG / 300 DPI 超清 PNG / 等比矢量 PDF / 零 CDN 交互 HTML）。"""
    from _spec_schema import prepare_runtime_spec
    from _viz_editorial import (
        _build_export_canvas_html,
        _build_interactive_html,
        resolve_editorial_tokens,
    )
    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("editorial-chart", spec)
    chosen_style = str(style or spec.get("style") or "ft").strip().lower()
    chosen_palette = palette_name or spec.get("palette")
    chosen_mode = str(theme_mode or spec.get("theme_mode") or "light").strip().lower()
    tokens = resolve_editorial_tokens(style=chosen_style, palette_name=chosen_palette, theme_mode=chosen_mode)

    rendered = render_editorial_svg(
        spec,
        style=chosen_style,
        palette_name=chosen_palette,
        theme_mode=chosen_mode,
        width=width,
        height=height,
    )
    out_base = Path(out_base)
    out_base.parent.mkdir(parents=True, exist_ok=True)
    fmt_set = tuple(dict.fromkeys(str(f).strip().lower() for f in formats if str(f).strip()))
    outputs: dict[str, str] = {}

    if "svg" in fmt_set:
        svg_path = _artifact_path(out_base, ".svg")
        svg_path.write_text(rendered["svg"], encoding="utf-8")
        outputs["svg"] = str(svg_path)

    if "html" in fmt_set:
        html_path = _artifact_path(out_base, ".html")
        html_doc = _build_interactive_html(
            rendered,
            tokens,
            str(spec.get("title") or rendered["chart_type"]),
            animate=animate,
        )
        html_path.write_text(html_doc, encoding="utf-8")
        outputs["html"] = str(html_path)

    if "png" in fmt_set or "pdf" in fmt_set:
        w = int(rendered["width"])
        h = int(rendered["height"])
        dpr = max(1, int(scale))
        export_html = _build_export_canvas_html(rendered["svg"], w, h, tokens["bg"])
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

    return {
        "ok": True,
        "chart_type": rendered["chart_type"],
        "style": rendered["style"],
        "width": rendered["width"],
        "height": rendered["height"],
        "scale": int(scale),
        "outputs": outputs,
        "meta": rendered["meta"],
        **({"spec_aliases": _spec_aliases} if _spec_aliases else {}),
        **({"spec_warnings": _spec_warnings} if _spec_warnings else {}),
    }


CHART_TYPES: tuple[str, ...] = EDITORIAL_CHART_TYPES
build_editorial_chart = render_editorial_chart


def list_catalog() -> dict[str, Any]:
    """返回所有受支持的商业图型、视觉风格与 OKLCH 策展色板目录。"""
    from _viz_editorial import _CHART_META, EDITORIAL_STYLES
    return {
        "chart_types": [{"id": ct, "desc": _CHART_META[ct]} for ct in EDITORIAL_CHART_TYPES],
        "styles": [
            {"id": sid, "label": info["label"], "desc": info["desc"]}
            for sid, info in EDITORIAL_STYLES.items()
        ],
        "palettes": sorted(ALL_PALETTES.keys()),
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="viz_editorial.py",
        description="yf-design 商业与数据新闻级零 CDN SVG + Chromium 图表引擎（FT / Economist / McKinsey / Editorial）",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="列出全部 18 类图型、4 套视觉风格与 10 套 OKLCH 色板")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出目录")

    p_render = sub.add_parser("render", help="按 JSON 规范渲染出版级图表并导出四件套")
    p_render.add_argument("spec", type=Path, help="图表数据与配置 JSON 文件路径")
    p_render.add_argument("--out", required=True, type=Path, help="输出基础路径（不含后缀或自动替换后缀）")
    p_render.add_argument("--style", choices=_EDITORIAL_STYLE_IDS, default=None, help="视觉风格")
    p_render.add_argument("--palette", default=None, help="editorial 风格的 OKLCH 策展色板名")
    p_render.add_argument("--theme-mode", choices=("light", "dark"), default="light", help="浅/深模式")
    p_render.add_argument("--formats", default="svg,png,pdf,html", help="导出格式（逗号分隔：svg,png,pdf,html）")
    p_render.add_argument("--width", type=int, default=920, help="画布逻辑宽度（px）")
    p_render.add_argument("--height", type=int, default=None, help="可选画布逻辑高度（px）")
    p_render.add_argument("--scale", type=int, default=3, help="PNG 渲染倍频（默认 3x）")
    p_render.add_argument("--no-animate", action="store_true", help="禁用交互 HTML 的入场动效")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出渲染结果")

    args = parser.parse_args(argv)
    if args.command == "list":
        cat = list_catalog()
        if args.json:
            print(json.dumps(cat, ensure_ascii=False, indent=2))
        else:
            print("图型列表：")
            for item in cat["chart_types"]:
                print(f"  - {item['id']:<16} {item['desc']}")
            print("视觉风格：")
            for item in cat["styles"]:
                print(f"  - {item['id']:<12} {item['label']} — {item['desc']}")
        return 0

    spec_obj = read_json(args.spec)
    fmts = tuple(f.strip().lower() for f in str(args.formats).split(",") if f.strip())
    res = render_editorial_chart(
        spec_obj,
        args.out,
        style=args.style,
        palette_name=args.palette,
        theme_mode=args.theme_mode,
        width=args.width,
        height=args.height,
        formats=fmts,
        scale=args.scale,
        animate=not args.no_animate,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"已生成 {res['style']} / {res['chart_type']} ({res['width']}x{res['height']}):")
        for k, v in res["outputs"].items():
            print(f"  [{k.upper()}] {v}")
    return 0


def __getattr__(name: str) -> Any:
    if name == "prepare_runtime_spec":
        mod = importlib.import_module("_spec_schema")
        val = getattr(mod, name)
        globals()[name] = val
        return val
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod = importlib.import_module("_viz_editorial")
    val = getattr(mod, name)
    globals()[name] = val
    return val


if __name__ == "__main__":
    raise SystemExit(main())
