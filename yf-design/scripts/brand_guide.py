"""yf-design v4.6.0 零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 视觉识别规范书引擎。

零新增第三方依赖：
- 矢量徽标与色板：复用 `brand_kit.py` 五大几何原语与 `palette.py` OKLCH 对比度算法；
- 矢量二维码：复用 `qr_svg.py` ISO/IEC 18004 纯标准库编码器；
- 双模式安全令牌：复用 `palette.build_mode_vars` 保障浅/深双模式 WCAG ≥4.85:1；
- 透明 PNG / Favicon / OG 卡片光栅化与分页 A4 PDF 导出：复用 `_common.open_browser()` Playwright Chromium + `PIL` + `_common.count_pdf_pages`。
"""
from __future__ import annotations

import argparse
import importlib
from datetime import datetime
import hashlib
import html
import io
import json
import math
from pathlib import Path
import re
# shutil lazily imported in build_brand_release_package / PEP 562 __getattr__
import sys
from typing import Any
# zipfile lazily imported in build_brand_release_package / PEP 562 __getattr__

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, import_pymupdf, open_browser
# brand_kit lazily imported inside functions / PEP 562 __getattr__
from palette import (
    ALL_PALETTES,
    CVD_MODES,
    TAILWIND_BANNED_HEXES,
    _CVD_DEUTAN_MAT,
    _CVD_PROTAN_MAT,
    _CVD_TRITAN_NORMAL,
    _CVD_TRITAN_PLANE1,
    _CVD_TRITAN_PLANE2,
    _parse_hex,
    apca_contrast,
    audit_palette_cvd,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
    check_apca_contrast,
    check_wcag_contrast,
    contrast_ratio,
    delta_e_lab,
    detect_tailwind_hexes,
    ensure_contrast,
    ensure_contrast_all,
    format_hex,
    generate_tonal_scale,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
    simulate_cvd,
)
# qr_svg lazily imported inside functions / PEP 562 __getattr__



_SVG_STYLES: tuple[str, ...] = (
    "hexagon", "monogram", "circle-badge", "minimal-grid", "diamond",
    "golden-spiral", "interlock-knot", "bauhaus-grid", "architect-arch",
    "prism-fold", "seal-stamp", "orbital-ring",
)
MOTION_PRESETS: tuple[str, ...] = ("reveal", "pulse", "orbit")
LOTTIE_PRESETS: tuple[str, ...] = ("reveal", "pulse", "orbit")

_CORE_LAZY_EXPORTS: tuple[str, ...] = (
    "_FONT_STACK_SANS",
    "_FONT_STACK_SERIF",
    "_FONT_STACK_MONO",
    "hex_to_cmyk",
    "_norm_hex",
    "_format_color_record",
    "_estimate_text_width",
    "_build_mark_inner",
    "_strip_xml_decl",
    "_build_tokens_css",
    "_visual_char_units",
    "_split_balanced_tagline",
    "_mark_left_inset",
    "_compute_horiz_metrics",
    "_build_clearspace_svg",
    "_build_og_card_html",
    "generate_logo_suite",
    "_css_var_lines",
    "_extract_svg_inner_and_viewbox",
    "_build_bad_grad_mark",
    "_build_dont_svgs",
    "_split_card_url",
    "_build_commercial_mockups",
)
_PORTAL_LAZY_EXPORTS: tuple[str, ...] = (
    "_collect_portal_gallery",
    "_format_file_size",
    "_render_brand_portal_html",
    "build_brand_portal",
)
_DELIVERY_LAZY_EXPORTS: tuple[str, ...] = (

    "_ease_out_cubic",
    "_build_brand_motion_svg",
    "_alpha_scale_layer",
    "build_brand_motion",
    "_sha256_file",
    "_render_touchpoints_html",
    "build_brand_touchpoints",
)
_LOTTIE_LAZY_EXPORTS: tuple[str, ...] = (

    "build_brand_lottie",
)
_GOVERNANCE_LAZY_EXPORTS: tuple[str, ...] = (
    "_COMPLIANCE_SKIP_DIRS",
    "_COMPLIANCE_SKIP_FILES",
    "_COMPLIANCE_BANNED_FONTS",
    "_COMPLIANCE_GENERIC_FONTS",
    "_HEX_TOKEN_RE",
    "_ROOT_BLOCK_RE",
    "_SVG_SCRIPT_RE",
    "_SVG_EVENT_ATTR_RE",
    "_PLACEHOLDER_RE",
    "_FONT_FAMILY_RE",
    "_expand_hex6",
    "_is_neutral_gray",
    "_collect_brand_reference_hexes",
    "_nearest_brand_delta_e",
    "_render_brand_compliance_html",
    "audit_brand_compliance",
    "_simulate_cvd_rgba_image",
    "_build_figma_penpot_tokens",
    "build_brand_stress_test",
)


def build_brand_guidelines(
    brand: str,
    out_dir: Path,
    *,
    query: str = "",
    tagline: str = "",
    style: str = "hexagon",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    website: str = "https://example.org",
    contact: str = "hello@example.org",
    export_pdf: bool = True,
    export_png: bool = True,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """生成完整品牌五变体 Logo 套件、离线双模式交互 VI 规范书 HTML 与出版级 A4 分页 PDF。"""
    import brand_kit
    import qr_svg
    from _brand_guide._core import (
        _FONT_STACK_MONO,
        _FONT_STACK_SANS,
        _FONT_STACK_SERIF,
        _build_clearspace_svg,
        _build_commercial_mockups,
        _build_dont_svgs,
        _build_mark_inner,
        _compute_horiz_metrics,
        _css_var_lines,
        _format_color_record,
        _strip_xml_decl,
        generate_logo_suite,
    )
    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = subtitle.strip() or "Visual Identity & Design System"
    clean_tagline = tagline.strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_query = query.strip() or f"{clean_brand} 现代出版级视觉识别系统"

    # 1. 生成 6 份矢量 SVG + tokens.css + 透明 PNG/OG 卡片
    suite_res = generate_logo_suite(
        clean_brand,
        out_root,
        style=style,
        palette_name=palette_name,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=export_png,
        tagline=clean_tagline,
    )

    # 2. 生成品牌主页矢量 QR 码
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_pal = tokens["light"]
    dark_pal = tokens["dark"]
    light_vars = build_mode_vars(light_pal, is_dark=False)
    dark_vars = build_mode_vars(dark_pal, is_dark=True)

    qr_path = out_root / "svg" / "brand-qr.svg"
    qr_res = qr_svg.generate_qr_svg(
        website,
        qr_path,
        fg=light_vars["--fg"],
        bg="#FAF9F6",
        palette_name=palette_name,
        ec_level="M",
    )
    qr_svg_text = qr_path.read_text(encoding="utf-8")

    # 3. 检索行业与调性关键词（零外部依赖 BM25）
    industry_hits = brand_kit.search_domain("logo-industry", clean_query, limit=1)
    style_hits = brand_kit.search_domain("logo-style", clean_query, limit=2)
    tone_tags = [f"几何原语：{style}", f"策展色板：{palette_name}", "WCAG 无障碍校准", "零外链矢量系统"]
    if style_hits and style_hits[0].get("Mood/Tone"):
        first_mood = str(style_hits[0]["Mood/Tone"]).split(",")[0].strip()
        if first_mood:
            tone_tags.append(first_mood)
    industry_note = ""
    if industry_hits:
        rec_styles = industry_hits[0].get("Recommended Styles", "")
        if rec_styles:
            industry_note = f"行业视觉参照：{industry_hits[0].get('Industry', '')}（推荐方向：{rec_styles}）"

    # 4. 构建核心色板与 50–900 十阶色阶 + WCAG 对比度实测矩阵
    accent_hex = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    paper_bg = light_vars["--bg"]
    ink_hex = light_vars["--fg"]

    core_colors = [
        _format_color_record("主品牌色", "Primary Accent · 主标识与视觉焦点", accent_hex),
        _format_color_record("深强调色", "Accent 700 · 主按钮与高对比强调", accent_dark),
        _format_color_record("浅强调底", "Accent 100 · 轻染徽章与辅助底面", accent_soft),
        _format_color_record("纸面底色", "Paper Surface · 出版正文与留白基底", paper_bg),
        _format_color_record("深墨主色", "Primary Ink · 核心标题与正文文字", ink_hex),
    ]

    scale_steps = ["50", "100", "200", "300", "400", "500", "600", "700", "800", "900"]
    accent_scale_items = [
        {"step": st, "hex": nudge_away_from_tailwind(resolved_theme["accent_scale"][st])}
        for st in scale_steps
        if st in resolved_theme["accent_scale"]
    ]

    contrast_pairs_raw = [
        ("深墨正文 / 纸面底色", ink_hex, paper_bg),
        ("深强调色 / 纸面底色", accent_dark, paper_bg),
        ("主品牌色 / 纸面底色", accent_hex, paper_bg),
        ("亮米白字 / 深强调色", "#FAF8F4", accent_dark),
        ("深强调色 / 浅强调底", accent_dark, accent_soft),
        ("纸面底色 / 深墨主色", paper_bg, ink_hex),
        ("浅强调底 / 纸面底色（反面示例）", accent_soft, paper_bg),
    ]
    contrast_matrix: list[dict[str, Any]] = []
    for label, fg_c, bg_c in contrast_pairs_raw:
        chk = check_wcag_contrast(fg_c, bg_c)
        ratio = float(chk["ratio"])
        if ratio >= 7.0:
            grade, cls = "AAA 级通过", "pass"
        elif ratio >= 4.5:
            grade, cls = "AA 级通过", "pass"
        elif ratio >= 3.0:
            grade, cls = "仅限大字 AA", "warn"
        else:
            grade, cls = "不推荐", "fail"
        contrast_matrix.append(
            {
                "label": label,
                "fg": chk["fg"],
                "bg": chk["bg"],
                "ratio": ratio,
                "ratio_text": f"{ratio:.2f}:1",
                "grade": grade,
                "badge_cls": cls,
            }
        )

    # 5. 读取生成的 SVG 源码用于内联展示，并构造双模式自适应内联安全净空图
    svg_horiz = _strip_xml_decl(Path(suite_res["svgs"]["horizontal"]).read_text(encoding="utf-8"))
    svg_stack = _strip_xml_decl(Path(suite_res["svgs"]["stacked"]).read_text(encoding="utf-8"))
    svg_icon = _strip_xml_decl(Path(suite_res["svgs"]["icon"]).read_text(encoding="utf-8"))
    svg_mdark = _strip_xml_decl(Path(suite_res["svgs"]["mono_dark"]).read_text(encoding="utf-8"))
    svg_mlight = _strip_xml_decl(Path(suite_res["svgs"]["mono_light"]).read_text(encoding="utf-8"))

    # 提取原语用于误用禁区、内联安全净空图与 6 大样机
    style_key = style.strip().lower()
    raw_mono = brand_kit._extract_monogram(clean_brand)
    badge_fill, on_accent = brand_kit._pick_badge_colors(accent_hex, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent_hex,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=light_vars["--border-strong"],
        ink=ink_hex,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    inline_wordmark = (
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="var(--fg)" letter-spacing="0.02em">{html.escape(clean_brand)}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="var(--fg-sec)" letter-spacing="0.06em">{html.escape(clean_sub)}</text>'
        f"</g>"
    )
    svg_cs_raw, _, _ = _build_clearspace_svg(
        esc_brand=html.escape(clean_brand),
        mark_color=mark_color,
        wordmark_svg=inline_wordmark,
        metrics=horiz_metrics,
        guide_accent=light_vars["--accent"],
        guide_muted=light_vars["--fg-sec"],
        guide_bg=light_vars["--surface"],
        guide_border=light_vars["--border"],
        accent_soft=accent_soft,
        inline_themed=True,
    )
    svg_cs = _strip_xml_decl(svg_cs_raw)

    dont_items = _build_dont_svgs(clean_brand, style_key, mark_color, accent_hex, accent_soft)
    mockup_items = _build_commercial_mockups(
        clean_brand,
        clean_sub,
        clean_tagline,
        website,
        contact,
        mark_color,
        mark_light,
        qr_svg_text,
        resolved_theme,
        light_vars,
        dark_vars,
    )

    # 6. 拼装 5 大章节 HTML 片段
    esc_brand = html.escape(clean_brand, quote=True)
    esc_sub = html.escape(clean_sub, quote=True)
    esc_tag = html.escape(clean_tagline, quote=True)
    esc_query = html.escape(clean_query, quote=True)
    esc_web = html.escape(website, quote=True)
    esc_contact = html.escape(contact, quote=True)
    esc_industry = html.escape(industry_note, quote=True)
    generated_date = datetime.now().strftime("%Y-%m-%d")

    pills_html = "".join(f'<span class="tone-pill">{html.escape(t)}</span>' for t in tone_tags)

    dont_cards_html = "".join(
        f'<article class="dont-card">'
        f'<div class="dont-preview">{item["svg"]}</div>'
        f'<div class="dont-head"><span class="badge badge-fail">禁止</span><h3>{html.escape(item["title"])}</h3></div>'
        f'<p class="card-desc">{html.escape(item["desc"])}</p>'
        f"</article>"
        for item in dont_items
    )

    swatch_cards_html = "".join(
        f'<article class="swatch-card">'
        f'<div class="swatch-bar" style="background:{c["hex"]}" aria-hidden="true"></div>'
        f'<div class="swatch-body">'
        f'<h3>{html.escape(c["name"])}</h3>'
        f'<p class="swatch-role">{html.escape(c["role"])}</p>'
        f'<dl class="swatch-specs">'
        f'<div><dt>HEX</dt><dd class="swatch-val">{c["hex"]}</dd></div>'
        f'<div><dt>RGB</dt><dd class="swatch-val">{c["rgb"]}</dd></div>'
        f'<div><dt>OKLCH</dt><dd class="swatch-val">{c["oklch"]}</dd></div>'
        f'<div><dt>CMYK</dt><dd class="swatch-val">{c["cmyk"]}</dd></div>'
        f"</dl></div></article>"
        for c in core_colors
    )

    scale_strip_html = "".join(
        f'<div class="scale-cell">'
        f'<div class="scale-chip" style="background:{it["hex"]}" aria-hidden="true"></div>'
        f'<span class="scale-step">{it["step"]}</span>'
        f'<span class="scale-hex">{it["hex"]}</span>'
        f"</div>"
        for it in accent_scale_items
    )

    wcag_rows_html = "".join(
        f"<tr>"
        f'<td data-label="配色组合">{html.escape(row["label"])}</td>'
        f'<td data-label="前景色"><span class="mini-dot" style="background:{row["fg"]}" aria-hidden="true"></span><code>{row["fg"]}</code></td>'
        f'<td data-label="背景色"><span class="mini-dot" style="background:{row["bg"]}" aria-hidden="true"></span><code>{row["bg"]}</code></td>'
        f'<td data-label="实测对比度"><strong>{row["ratio_text"]}</strong></td>'
        f'<td data-label="无障碍判定"><span class="badge badge-{row["badge_cls"]}">{html.escape(row["grade"])}</span></td>'
        f"</tr>"
        for row in contrast_matrix
    )

    type_levels = [
        ("Display", "36px / 1.18 / 700", "type-display", f"{clean_brand} 视觉秩序与清晰表达"),
        ("H1 主标题", "26px / 1.25 / 700", "type-h1", "第一章 标志系统与几何构造准则"),
        ("H2 节标题", "20px / 1.32 / 700", "type-h2", "OKLCH 感知均匀色板与无障碍对比度"),
        ("Body 正文", "16px / 1.60 / 400", "type-body", "正文采用无衬线中英混排字体栈，在屏幕与印刷介质均保持清晰易读的字怀与行距。"),
        ("Caption 注释", "13px / 1.50 / 500", "type-caption", "图注、色卡参数说明与页眉注记 · 对比度严格 ≥4.85:1"),
        ("Mono 代码/色值", "14px / 1.50 / 500", "type-mono", f"{accent_hex} · CMYK {core_colors[0]['cmyk']} · 0123456789"),
    ]
    type_rows_html = "".join(
        f'<div class="type-row">'
        f'<div class="type-meta"><span class="type-name">{html.escape(lbl)}</span><span class="type-spec">{html.escape(spec_s)}</span></div>'
        f'<div class="type-sample {cls}">{html.escape(sample)}</div>'
        f"</div>"
        for lbl, spec_s, cls, sample in type_levels
    )

    mockup_cards_html = "".join(
        f'<article class="mockup-card">'
        f'<div class="mockup-stage">{m["svg"]}</div>'
        f'<div class="mockup-body"><h3>{html.escape(m["title"])}</h3><p class="card-desc">{html.escape(m["desc"])}</p></div>'
        f"</article>"
        for m in mockup_items
    )

    print_header_text = clean_brand.replace('"', "'") + " · 品牌视觉识别规范手册 (VI)"
    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 品牌视觉识别规范书 (VI Guidelines)</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --brand-accent-raw: {accent_hex};
  --brand-accent-700: {accent_dark};
  --brand-accent-100: {accent_soft};
  --preview-light-bg: #FAF8F4;
  --preview-dark-bg: #151311;
  --font-display: {_FONT_STACK_SERIF};
  --font-sans: {_FONT_STACK_SANS};
  --font-mono: {_FONT_STACK_MONO};
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1180px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 64px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding-bottom: 18px;
  border-bottom: 1px solid var(--border);
}}
.top-meta {{
  min-width: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--accent);
  letter-spacing: 0.04em;
  overflow-wrap: anywhere;
}}
.top-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}}
.theme-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
  transition: background-color 0.16s ease, border-color 0.16s ease;
}}
.theme-btn:hover {{
  background-color: var(--surface-alt);
}}
.theme-btn:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}}
.hero {{
  margin-top: 24px;
  padding: clamp(20px, 3.5vw, 40px);
  border-radius: 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  box-shadow: var(--shadow);
}}
.hero-logo-wrap {{
  max-width: 560px;
  margin-bottom: 20px;
}}
.hero-logo-wrap svg {{
  width: 100%;
  max-width: 520px;
  height: auto;
  display: block;
}}
.hero-logo-dark {{
  display: none;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .hero-logo-light {{
    display: none;
  }}
  :root:not([data-theme="light"]) .hero-logo-dark {{
    display: block;
  }}
}}
:root[data-theme="dark"] .hero-logo-light {{
  display: none;
}}
:root[data-theme="dark"] .hero-logo-dark {{
  display: block;
}}
.hero h1 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 3vw, 2.2rem);
  line-height: 1.24;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.hero-tagline {{
  margin: 0 0 12px;
  font-size: 1.0625rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.hero-brief {{
  margin: 0 0 16px;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.pill-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.tone-pill {{
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg);
}}
.vi-section {{
  margin-top: 40px;
}}
.sec-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 10px 14px;
  margin-bottom: 18px;
  padding-bottom: 10px;
  border-bottom: 2px solid var(--border);
}}
.sec-num {{
  font-family: var(--font-mono);
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--accent);
}}
.sec-head h2 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 2.2vw, 1.6rem);
  line-height: 1.25;
  color: var(--fg);
}}
.sec-lead {{
  margin: 0 0 18px;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.logo-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
}}
.card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
}}
.card h3 {{
  margin: 12px 0 4px;
  font-size: 1rem;
  line-height: 1.35;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.card-desc {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.logo-stage {{
  min-height: 136px;
  padding: 16px;
  border-radius: 10px;
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.logo-stage-light {{
  background-color: var(--preview-light-bg);
}}
.logo-stage-dark {{
  background-color: var(--preview-dark-bg);
}}
.logo-stage svg {{
  max-width: 100%;
  max-height: 112px;
  width: auto;
  height: auto;
  display: block;
}}
.clearspace-box {{
  margin-top: 18px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 18px;
}}
.clearspace-box h3 {{
  margin: 0 0 12px;
  font-size: 1.0625rem;
  color: var(--fg);
}}
.clearspace-box svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.clearspace-note {{
  margin: 12px 0 0;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  line-height: 1.5;
  color: var(--fg-sec);
  text-align: center;
}}
.sub-heading {{
  margin: 26px 0 14px;
  font-size: 1.125rem;
  color: var(--fg);
}}
.dont-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 240px), 1fr));
  gap: 16px;
}}
.dont-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px;
}}
.dont-preview {{
  border-radius: 10px;
  overflow: hidden;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
}}
.dont-preview svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.dont-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: 12px 0 6px;
}}
.dont-head h3 {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.badge {{
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 700;
  white-space: nowrap;
}}
.badge-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.badge-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.swatch-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(225px, 1fr));
  gap: 14px;
}}
.swatch-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.swatch-bar {{
  height: 76px;
  border-bottom: 1px solid var(--border);
}}
.swatch-body {{
  padding: 14px;
}}
.swatch-body h3 {{
  margin: 0 0 4px;
  font-size: 1rem;
  color: var(--fg);
}}
.swatch-role {{
  margin: 0 0 10px;
  font-size: 0.8125rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.swatch-specs {{
  margin: 0;
  display: grid;
  gap: 4px;
}}
.swatch-specs div {{
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: 8px;
  font-size: 0.8125rem;
}}
.swatch-specs dt {{
  font-weight: 700;
  color: var(--fg-sec);
  flex-shrink: 0;
}}
.swatch-specs dd, .swatch-val {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.78rem;
  color: var(--fg);
  text-align: right;
  white-space: nowrap;
}}
.scale-block {{
  margin-top: 4px;
}}
.scale-strip {{
  margin-top: 16px;
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 92px), 1fr));
  gap: 8px;
}}
.scale-cell {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.scale-chip {{
  height: 36px;
  border-radius: 6px;
  border: 1px solid var(--border);
}}
.scale-step {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--fg);
}}
.scale-hex {{
  font-family: var(--font-mono);
  font-size: 0.75rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.table-wrap {{
  margin-top: 16px;
  width: 100%;
  overflow-x: auto;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
}}
.wcag-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
.wcag-table th, .wcag-table td {{
  padding: 12px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}}
.wcag-table th {{
  background-color: var(--surface-alt);
  color: var(--fg);
  font-weight: 700;
  white-space: nowrap;
}}
.wcag-table tbody tr:last-child td {{
  border-bottom: none;
}}
.wcag-table code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  color: var(--fg);
}}
.mini-dot {{
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 6px;
}}
.font-stacks {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 14px;
  margin-bottom: 18px;
}}
.font-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}}
.font-card h3 {{
  margin: 0 0 6px;
  font-size: 0.9375rem;
  color: var(--accent);
}}
.font-card p {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.type-scale {{
  display: grid;
  gap: 10px;
}}
.type-row {{
  display: grid;
  grid-template-columns: minmax(150px, 220px) minmax(0, 1fr);
  gap: 12px 20px;
  align-items: baseline;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
}}
.type-meta {{
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 2px;
}}
.type-name {{
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--accent);
}}
.type-spec {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.type-sample {{
  min-width: 0;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.type-display {{
  font-family: var(--font-display);
  font-size: clamp(1.5rem, 3vw, 2.25rem);
  line-height: 1.18;
  font-weight: 700;
}}
.type-h1 {{
  font-family: var(--font-display);
  font-size: 1.625rem;
  line-height: 1.25;
  font-weight: 700;
}}
.type-h2 {{
  font-size: 1.25rem;
  line-height: 1.32;
  font-weight: 700;
}}
.type-body {{
  font-size: 1rem;
  line-height: 1.6;
}}
.type-caption {{
  font-size: 13px;
  line-height: 1.5;
  font-weight: 500;
  color: var(--fg-sec);
}}
.type-mono {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  line-height: 1.5;
  font-weight: 500;
}}
.mockup-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 300px), 1fr));
  gap: 16px;
}}
.mockup-card {{
  min-width: 0;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: hidden;
}}
.mockup-stage {{
  padding: 10px;
  background-color: var(--surface-alt);
  border-bottom: 1px solid var(--border);
}}
.mockup-stage svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.mockup-body {{
  padding: 14px 16px;
}}
.mockup-body h3 {{
  margin: 0 0 6px;
  font-size: 1rem;
  color: var(--fg);
}}
.vi-footer {{
  margin-top: 44px;
  padding-top: 18px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px 16px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
@media (max-width: 680px) {{
  .type-row {{
    grid-template-columns: 1fr;
  }}
  .wcag-table thead {{
    display: none;
  }}
  .wcag-table, .wcag-table tbody, .wcag-table tr, .wcag-table td {{
    display: block;
    width: 100%;
  }}
  .wcag-table tr {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
  }}
  .wcag-table td {{
    border: none;
    padding: 4px 0;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 10px;
  }}
  .wcag-table td::before {{
    content: attr(data-label);
    font-weight: 700;
    color: var(--fg-sec);
    flex-shrink: 0;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
@page {{
  size: A4;
  margin: 15mm 15mm 17mm 15mm;
  @top-center {{
    content: "{print_header_text}";
    font-size: 8.5pt;
    color: #5C564F;
  }}
  @bottom-center {{
    content: counter(page) " / " counter(pages);
    font-family: Georgia, 'Noto Serif SC', serif;
    font-size: 9pt;
    color: #5C564F;
  }}
}}
@media print {{
  :root, :root[data-theme="dark"], :root[data-theme="light"] {{
    color-scheme: light !important;
{_css_var_lines(light_vars, "    ")}
  }}
  .no-print, .theme-btn {{
    display: none !important;
  }}
  .hero-logo-light {{
    display: block !important;
  }}
  .hero-logo-dark {{
    display: none !important;
  }}
  .shell {{
    max-width: none;
    padding: 0;
  }}
  .hero, .card, .swatch-card, .dont-card, .mockup-card, .clearspace-box, .type-row, .table-wrap, .scale-block, .scale-strip, .scale-cell {{
    box-shadow: none !important;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .sec-head, .sub-heading, h2, h3 {{
    break-after: avoid;
    page-break-after: avoid;
  }}
  .swatch-grid {{
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 10px;
  }}
  .swatch-body {{
    padding: 10px 11px;
  }}
  .swatch-specs div {{
    gap: 6px;
  }}
  .swatch-specs dd, .swatch-val {{
    font-size: 0.69rem;
    letter-spacing: -0.01em;
    white-space: nowrap;
  }}
  .vi-section.print-break {{
    break-before: page;
    page-break-before: always;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="top-meta">BRAND VISUAL IDENTITY GUIDELINES · {esc_brand} · {generated_date}</div>
    <div class="top-actions no-print">
      <button type="button" id="theme-toggle" class="theme-btn" aria-label="切换深色或浅色预览模式">切换深浅模式</button>
    </div>
  </header>

  <section class="hero" aria-label="品牌规范书封面">
    <div class="hero-logo-wrap">
      <div class="hero-logo-light">{svg_horiz}</div>
      <div class="hero-logo-dark">{svg_mlight}</div>
    </div>
    <h1>{esc_brand} 品牌视觉识别规范书</h1>
    <p class="hero-tagline">{esc_tag}</p>
    <p class="hero-brief">定位简报：{esc_query}{(' · ' + esc_industry) if esc_industry else ''}</p>
    <div class="pill-row">{pills_html}</div>
  </section>

  <main>
    <section class="vi-section" id="sec-logo">
      <div class="sec-head">
        <span class="sec-num">01</span>
        <h2>标志系统（Logo System）</h2>
      </div>
      <p class="sec-lead">主标志包含横版锁形、竖版堆叠、1:1 纯图形徽标及单色深墨/反白五大标准变体，全部基于 OKLCH 感知色板与可编辑纯矢量几何原语构建。</p>
      <div class="logo-grid">
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_horiz}</div>
          <h3>横版主标（Horizontal Lockup）</h3>
          <p class="card-desc">首选标准应用形态，适用于官网导航、信笺抬头、汇报封面与横向展板。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_stack}</div>
          <h3>竖版堆叠标（Stacked Lockup）</h3>
          <p class="card-desc">适用于工牌、竖版海报、包装正面与居中对称版面。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_icon}</div>
          <h3>纯图形徽标（Icon Mark 1:1）</h3>
          <p class="card-desc">适用于 App 图标、Favicon、社交头像与极小尺寸印记。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-light">{svg_mdark}</div>
          <h3>单色深墨版（Mono Dark · #141210）</h3>
          <p class="card-desc">专供黑白打印、传真、盖章与极简浅底单色印刷工艺。</p>
        </article>
        <article class="card">
          <div class="logo-stage logo-stage-dark">{svg_mlight}</div>
          <h3>单色反白版（Mono Light · #FAF8F4）</h3>
          <p class="card-desc">专供深色模式界面、深底摄影图叠加、丝印与烫银工艺。</p>
        </article>
      </div>

      <div class="clearspace-box">
        <h3>制图网格与安全净空规范（Clearspace &amp; Minimum Size）</h3>
        {svg_cs}
        <p class="clearspace-note">安全净空：四周 ≥ 1x（x = 徽标半高） · 最小应用尺寸：数字端高度 ≥ 24px / 印刷端高度 ≥ 12mm</p>
      </div>

      <h3 class="sub-heading">标志视觉误用禁区（Don'ts）</h3>
      <div class="dont-grid">{dont_cards_html}</div>
    </section>

    <section class="vi-section print-break" id="sec-color">
      <div class="sec-head">
        <span class="sec-num">02</span>
        <h2>色彩系统与无障碍对比度矩阵</h2>
      </div>
      <p class="sec-lead">基于 OKLCH 感知均匀色彩空间构建核心品牌色、50–900 十阶色阶与四色印刷 CMYK 对照表，全部文本与界面组合均经 WCAG 2.1 不舍入实测。</p>
      <div class="swatch-grid">{swatch_cards_html}</div>
      <div class="scale-block">
        <h3 class="sub-heading">主品牌色 50–900 十阶色阶（OKLCH Ramp）</h3>
        <div class="scale-strip">{scale_strip_html}</div>
      </div>
      <h3 class="sub-heading">WCAG 2.1 对比度实测矩阵</h3>
      <div class="table-wrap">
        <table class="wcag-table">
          <thead>
            <tr>
              <th>配色组合</th>
              <th>前景色</th>
              <th>背景色</th>
              <th>实测对比度</th>
              <th>无障碍判定</th>
            </tr>
          </thead>
          <tbody>{wcag_rows_html}</tbody>
        </table>
      </div>
    </section>

    <section class="vi-section" id="sec-type">
      <div class="sec-head">
        <span class="sec-num">03</span>
        <h2>字体与排版层级（Typography Scale）</h2>
      </div>
      <p class="sec-lead">离线系统字体栈确保零远程字体依赖下依旧保持出版级阅读节奏，六级字号覆盖展示大标、正文阅读与精密参数标注。</p>
      <div class="font-stacks">
        <div class="font-card"><h3>展示衬线栈（Display / Serif）</h3><p>{html.escape(_FONT_STACK_SERIF)}</p></div>
        <div class="font-card"><h3>界面无衬线栈（UI / Sans）</h3><p>{html.escape(_FONT_STACK_SANS)}</p></div>
        <div class="font-card"><h3>等宽参数栈（Code / Mono）</h3><p>{html.escape(_FONT_STACK_MONO)}</p></div>
      </div>
      <div class="type-scale">{type_rows_html}</div>
    </section>

    <section class="vi-section print-break" id="sec-mockups">
      <div class="sec-head">
        <span class="sec-num">04</span>
        <h2>商业应用样机预览（6 大零 API 矢量场景）</h2>
      </div>
      <p class="sec-lead">以下六组高频商业与数字触点样机均由真实品牌矢量徽标、色板令牌与可扫描 ISO 二维码直接渲染生成。</p>
      <div class="mockup-grid">{mockup_cards_html}</div>
    </section>
  </main>

  <footer class="vi-footer">
    <span>{esc_brand} · {esc_sub}</span>
    <span>主页：{esc_web} · 联络：{esc_contact}</span>
  </footer>
</div>
<script>
(function() {{
  const root = document.documentElement;
  const btn = document.getElementById('theme-toggle');
  if (!btn) return;
  const syncLabel = () => {{
    const cur = root.getAttribute('data-theme');
    const isDark = cur === 'dark' || (!cur && window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches);
    btn.textContent = isDark ? '切换浅色模式' : '切换深色模式';
  }};
  syncLabel();
  btn.addEventListener('click', () => {{
    const cur = root.getAttribute('data-theme');
    const sysDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    const next = cur ? (cur === 'dark' ? 'light' : 'dark') : (sysDark ? 'light' : 'dark');
    root.setAttribute('data-theme', next);
    syncLabel();
  }});
}})();
</script>
</body>
</html>
"""

    html_path = out_root / "brand-guidelines.html"
    html_path.write_text(html_doc, encoding="utf-8")

    pdf_path_str: str | None = None
    pdf_pages = 0
    if export_pdf:
        pdf_path = out_root / "brand-guidelines.pdf"
        with open_browser() as browser:
            page = browser.new_page(viewport={"width": 1240, "height": 1754}, offline=True, color_scheme="light")
            try:
                page.goto(html_path.resolve().as_uri(), wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(pdf_path),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                page.close()
        pdf_pages = count_pdf_pages(pdf_path)
        pdf_path_str = str(pdf_path)

    return {
        "ok": bool(suite_res.get("ok") and (not export_pdf or (pdf_path_str and pdf_pages >= 2))),
        "brand": clean_brand,
        "style": style.strip().lower(),
        "palette": palette_name,
        "out_dir": str(out_root),
        "html": str(html_path),
        "pdf": pdf_path_str,
        "pdf_pages": pdf_pages,
        "qr_svg": str(qr_path),
        "qr_info": qr_res,
        "logo_suite": suite_res,
        "colors": core_colors,
        "contrast_matrix": contrast_matrix,
    }


def _build_card_prepress(
    front_png: Path,
    back_png: Path,
    out_dir: Path,
    *,
    bleed_mm: float = 3.0,
    crop_marks: bool = True,
    swatches: list[str] | None = None,
) -> dict[str, Any]:
    """自包含商务名片 300 DPI 印前出血延展 + 裁切线/套准标 + 2 页物理尺寸 PDF 导出（纯 Pillow + NumPy + PyMuPDF，绝不依赖 poster）。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from _common import find_system_font

    dpi = 300.0
    trim_w_mm, trim_h_mm = 90.0, 54.0
    eff_bleed_mm = max(0.0, float(bleed_mm))
    bleed_px = int(round(eff_bleed_mm * dpi / 25.4))
    slug_mm = 6.0 if crop_marks else 0.0
    slug_px = int(round(slug_mm * dpi / 25.4))

    font_path = find_system_font(cjk=False)
    try:
        slug_font = ImageFont.truetype(str(font_path), 16) if font_path else ImageFont.load_default()
    except Exception:
        slug_font = ImageFont.load_default()

    swatch_hexes = [nudge_away_from_tailwind(c) for c in (swatches or ["#141210", "#B84A27", "#D9A441", "#5E7B73", "#FAF8F4"])][:5]

    front_prepress_path = out_dir / "business_card_front_prepress.png"
    back_prepress_path = out_dir / "business_card_back_prepress.png"
    pdf_prepress_path = out_dir / "business_card_prepress.pdf"

    prepress_size = (0, 0)
    for src_path, dst_path in ((front_png, front_prepress_path), (back_png, back_prepress_path)):
        with Image.open(src_path) as im:
            rgb = im.convert("RGB")
            arr = np.asarray(rgb, dtype=np.uint8)
        trim_h_px, trim_w_px = arr.shape[0], arr.shape[1]
        if bleed_px > 0:
            padded = np.pad(arr, ((bleed_px, bleed_px), (bleed_px, bleed_px), (0, 0)), mode="edge")
        else:
            padded = arr
        bleed_h_px, bleed_w_px = padded.shape[0], padded.shape[1]
        canvas_w = bleed_w_px + 2 * slug_px
        canvas_h = bleed_h_px + 2 * slug_px
        prepress_size = (canvas_w, canvas_h)

        canvas = Image.new("RGB", (canvas_w, canvas_h), (255, 255, 255))
        canvas.paste(Image.fromarray(padded, mode="RGB"), (slug_px, slug_px))

        if crop_marks and slug_px >= 24:
            draw = ImageDraw.Draw(canvas)
            mark_col = (20, 20, 20)
            bx0, by0 = slug_px, slug_px
            bx1, by1 = slug_px + bleed_w_px, slug_px + bleed_h_px
            tx0, ty0 = slug_px + bleed_px, slug_px + bleed_px
            tx1, ty1 = tx0 + trim_w_px, ty0 + trim_h_px

            gap = 8
            mlen = max(18, min(38, slug_px - gap - 8))
            # 8 根裁切线（严格绘制在出血区外侧，指向成品裁切线）
            # 左上
            draw.line([(tx0, by0 - gap - mlen), (tx0, by0 - gap)], fill=mark_col, width=2)
            draw.line([(bx0 - gap - mlen, ty0), (bx0 - gap, ty0)], fill=mark_col, width=2)
            # 右上
            draw.line([(tx1, by0 - gap - mlen), (tx1, by0 - gap)], fill=mark_col, width=2)
            draw.line([(bx1 + gap, ty0), (bx1 + gap + mlen, ty0)], fill=mark_col, width=2)
            # 左下
            draw.line([(tx0, by1 + gap), (tx0, by1 + gap + mlen)], fill=mark_col, width=2)
            draw.line([(bx0 - gap - mlen, ty1), (bx0 - gap, ty1)], fill=mark_col, width=2)
            # 右下
            draw.line([(tx1, by1 + gap), (tx1, by1 + gap + mlen)], fill=mark_col, width=2)
            draw.line([(bx1 + gap, ty1), (bx1 + gap + mlen, ty1)], fill=mark_col, width=2)

            # 4 枚十字套准标（居中置于四边印前白边中点）
            mid_x = (tx0 + tx1) // 2
            mid_y = (ty0 + ty1) // 2
            reg_centers = (
                (mid_x, slug_px // 2),
                (mid_x, canvas_h - slug_px // 2),
                (slug_px // 2, mid_y),
                (canvas_w - slug_px // 2, mid_y),
            )
            r_reg = 9
            arm = 15
            for rcx, rcy in reg_centers:
                draw.ellipse([(rcx - r_reg, rcy - r_reg), (rcx + r_reg, rcy + r_reg)], outline=mark_col, width=2)
                draw.line([(rcx - arm, rcy), (rcx + arm, rcy)], fill=mark_col, width=2)
                draw.line([(rcx, rcy - arm), (rcx, rcy + arm)], fill=mark_col, width=2)

            # 底部左下角安全内缩区：规格标识文字（远离左下裁切线与底部中央套准标）
            slug_label = f"TRIM 90x54mm | BLEED {eff_bleed_mm:g}mm | 300 DPI"
            label_x = tx0 + 28
            label_y = canvas_h - slug_px // 2 - 9
            draw.text((label_x, label_y), slug_label, fill=(45, 45, 45), font=slug_font)

            # 底部右下角安全内缩区：OKLCH 5 色印前色标条（远离右下裁切线与底部中央套准标）
            sw_w, sw_h, sw_gap = 26, 14, 4
            strip_total_w = len(swatch_hexes) * sw_w + max(0, len(swatch_hexes) - 1) * sw_gap
            sx0 = tx1 - 28 - strip_total_w
            sy0 = canvas_h - slug_px // 2 - sw_h // 2
            for idx, hx in enumerate(swatch_hexes):
                rx = sx0 + idx * (sw_w + sw_gap)
                draw.rectangle([(rx, sy0), (rx + sw_w, sy0 + sw_h)], fill=_parse_hex(hx), outline=(70, 70, 70), width=1)

        canvas.save(dst_path, format="PNG", dpi=(300, 300))

    # PyMuPDF 生成 2 页精准物理尺寸印前 PDF（单位 pt = mm × 72 / 25.4）
    total_w_mm = trim_w_mm + 2.0 * eff_bleed_mm + 2.0 * slug_mm
    total_h_mm = trim_h_mm + 2.0 * eff_bleed_mm + 2.0 * slug_mm
    pt_w = total_w_mm * 72.0 / 25.4
    pt_h = total_h_mm * 72.0 / 25.4

    pymupdf = import_pymupdf()
    doc = pymupdf.open()
    try:
        for img_p in (front_prepress_path, back_prepress_path):
            page = doc.new_page(width=pt_w, height=pt_h)
            page.insert_image(pymupdf.Rect(0, 0, pt_w, pt_h), filename=str(img_p))
        doc.save(str(pdf_prepress_path), deflate=True)
    finally:
        doc.close()

    return {
        "front_prepress_png": str(front_prepress_path),
        "back_prepress_png": str(back_prepress_path),
        "prepress_pdf": str(pdf_prepress_path),
        "bleed_mm": eff_bleed_mm,
        "bleed_px": bleed_px,
        "slug_mm": slug_mm,
        "slug_px": slug_px,
        "prepress_px": [prepress_size[0], prepress_size[1]],
        "pdf_page_pt": [round(pt_w, 2), round(pt_h, 2)],
        "pdf_pages": 2,
    }


def _build_letterhead_docx(
    out_docx: Path,
    *,
    brand: str,
    subtitle: str,
    tagline: str,
    person_name: str,
    person_title: str,
    phone: str,
    email: str,
    website: str,
    address: str,
    logo_png: Path,
    accent_hex: str,
    ink_hex: str,
    muted_hex: str,
) -> Path:
    """使用 python-docx 构建标准 A4（210×297mm）企业官方信纸模板，与 PDF 版式 100% 同构。"""
    import docx
    from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    def _rgb(hx: str) -> RGBColor:
        r, g, b = _parse_hex(hx)
        return RGBColor(r, g, b)

    def _set_cell_borders(
        cell: Any,
        *,
        top: tuple[str, str] | None = None,
        bottom: tuple[str, str] | None = None,
        left: tuple[str, str] | None = None,
        right: tuple[str, str] | None = None,
    ) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcBorders"))):
            tc_pr.remove(existing)
        tc_borders = OxmlElement("w:tcBorders")
        for edge, spec in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
            el = OxmlElement(f"w:{edge}")
            if spec is None:
                el.set(qn("w:val"), "none")
            else:
                color_hex, sz = spec
                el.set(qn("w:val"), "single")
                el.set(qn("w:sz"), sz)
                el.set(qn("w:space"), "0")
                el.set(qn("w:color"), color_hex.lstrip("#").upper())
            tc_borders.append(el)
        tc_pr.append(tc_borders)

    def _set_cell_margins(cell: Any, *, top: int = 0, bottom: int = 0, left: int = 0, right: int = 0) -> None:
        tc_pr = cell._tc.get_or_add_tcPr()
        for existing in list(tc_pr.findall(qn("w:tcMar"))):
            tc_pr.remove(existing)
        tc_mar = OxmlElement("w:tcMar")
        for edge, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
            el = OxmlElement(f"w:{edge}")
            el.set(qn("w:w"), str(val))
            el.set(qn("w:type"), "dxa")
            tc_mar.append(el)
        tc_pr.append(tc_mar)

    doc = docx.Document()
    sec = doc.sections[0]
    sec.page_width = Mm(210)
    sec.page_height = Mm(297)
    sec.top_margin = Mm(18)
    sec.bottom_margin = Mm(16)
    sec.left_margin = Mm(22)
    sec.right_margin = Mm(22)

    normal = doc.styles["Normal"]
    normal.font.name = "Microsoft YaHei"
    normal.font.size = Pt(11)
    normal.font.color.rgb = _rgb(ink_hex)

    # 页眉：2 列表格左栏横版 Logo（宽 2.0 in），右栏 3 行右对齐浅灰等宽联系信息；底部双单元格统一 accent 1.5pt 单实线
    header = sec.header
    htbl = header.add_table(rows=1, cols=2, width=Mm(166))
    htbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    if header.paragraphs and not header.paragraphs[0].text.strip():
        empty_hp = header.paragraphs[0]._element
        if empty_hp.getparent() is not None:
            empty_hp.getparent().remove(empty_hp)

    c_left, c_right = htbl.rows[0].cells
    c_left.width = Mm(96)
    c_right.width = Mm(70)
    c_left.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    c_right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    _set_cell_borders(c_left, bottom=(accent_hex, "12"))
    _set_cell_borders(c_right, bottom=(accent_hex, "12"))
    _set_cell_margins(c_left, top=0, bottom=140, left=0, right=60)
    _set_cell_margins(c_right, top=0, bottom=140, left=60, right=0)

    p_logo = c_left.paragraphs[0]
    p_logo.paragraph_format.space_before = Pt(0)
    p_logo.paragraph_format.space_after = Pt(0)
    if logo_png.is_file():
        p_logo.add_run().add_picture(str(logo_png), width=Inches(2.0))
    else:
        r_b = p_logo.add_run(brand)
        r_b.bold = True
        r_b.font.name = "Microsoft YaHei"
        r_b.font.size = Pt(14)
        r_b.font.color.rgb = _rgb(ink_hex)

    web_disp = re.sub(r"^https?://", "", website).rstrip("/") or website
    p_meta = c_right.paragraphs[0]
    p_meta.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    p_meta.paragraph_format.space_before = Pt(0)
    p_meta.paragraph_format.space_after = Pt(0)
    p_meta.paragraph_format.line_spacing = 1.45
    r_info = p_meta.add_run(f"{web_disp}\n{email}\n{phone}")
    r_info.font.name = "Consolas"
    r_info.font.size = Pt(8.5)
    r_info.font.color.rgb = _rgb(muted_hex)

    # 正文区：标准官方公函版式（与 PDF .lh-body 完全同构）
    p_date = doc.add_paragraph()
    p_date.paragraph_format.space_before = Pt(14)
    p_date.paragraph_format.space_after = Pt(12)
    r_date = p_date.add_run(datetime.now().strftime("%Y 年 %m 月 %d 日"))
    r_date.font.size = Pt(10.5)
    r_date.font.color.rgb = _rgb(muted_hex)

    p_title = doc.add_paragraph()
    p_title.paragraph_format.space_before = Pt(0)
    p_title.paragraph_format.space_after = Pt(14)
    r_t = p_title.add_run(f"{brand}官方公函")
    r_t.bold = True
    r_t.font.name = "Microsoft YaHei"
    r_t.font.size = Pt(18)
    r_t.font.color.rgb = _rgb(ink_hex)

    p_sal = doc.add_paragraph()
    p_sal.paragraph_format.space_after = Pt(10)
    r_sal = p_sal.add_run("敬启者：")
    r_sal.bold = True
    r_sal.font.color.rgb = _rgb(ink_hex)

    body_1 = (
        f"感谢贵方长期以来对{brand}的信任与支持。本官方信笺严格遵循品牌视觉识别系统规范，"
        "采用统一 OKLCH 色板秩序与标准 A4 公函版心，适用于对外正式函件、合作备忘与项目交付说明。"
    )
    p_b1 = doc.add_paragraph(body_1)
    p_b1.paragraph_format.line_spacing = 1.65
    p_b1.paragraph_format.space_after = Pt(10)

    safe_tag = tagline.rstrip()
    if safe_tag and safe_tag[-1] not in "。！？.!?":
        safe_tag = f"{safe_tag}。"
    body_2 = (
        f"如需进一步核对项目细节或预约沟通，欢迎通过邮件（{email}）或电话（{phone}）与我们直接联络。"
        f"{safe_tag}"
    )
    p_b2 = doc.add_paragraph(body_2)
    p_b2.paragraph_format.line_spacing = 1.65
    p_b2.paragraph_format.space_after = Pt(22)

    p_sign = doc.add_paragraph()
    p_sign.paragraph_format.space_before = Pt(10)
    p_sign.paragraph_format.space_after = Pt(2)
    r_sn = p_sign.add_run(f"{person_name}\n")
    r_sn.bold = True
    r_sn.font.name = "Microsoft YaHei"
    r_sn.font.size = Pt(13)
    r_sn.font.color.rgb = _rgb(ink_hex)
    r_st = p_sign.add_run(f"{person_title} · {brand}")
    r_st.bold = True
    r_st.font.name = "Microsoft YaHei"
    r_st.font.size = Pt(9.5)
    r_st.font.color.rgb = _rgb(accent_hex)

    # 页脚：2 列无侧边边框表格（仅顶部 w:top sz="6" 灰线），左栏品牌+地址，右栏右对齐网址（与 PDF .lh-foot 双端对齐同构）
    footer = sec.footer
    ftbl = footer.add_table(rows=1, cols=2, width=Mm(166))
    ftbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    if footer.paragraphs and not footer.paragraphs[0].text.strip():
        empty_fp = footer.paragraphs[0]._element
        if empty_fp.getparent() is not None:
            empty_fp.getparent().remove(empty_fp)

    f_left, f_right = ftbl.rows[0].cells
    f_left.width = Mm(116)
    f_right.width = Mm(50)
    f_left.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    f_right.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    footer_rule_hex = "#C4C0B8"
    _set_cell_borders(f_left, top=(footer_rule_hex, "6"))
    _set_cell_borders(f_right, top=(footer_rule_hex, "6"))
    _set_cell_margins(f_left, top=90, bottom=0, left=0, right=40)
    _set_cell_margins(f_right, top=90, bottom=0, left=40, right=0)

    pf_l = f_left.paragraphs[0]
    pf_l.alignment = WD_ALIGN_PARAGRAPH.LEFT
    pf_l.paragraph_format.space_before = Pt(0)
    pf_l.paragraph_format.space_after = Pt(0)
    rfl = pf_l.add_run(f"{brand} · {address}")
    rfl.font.name = "Microsoft YaHei"
    rfl.font.size = Pt(8.5)
    rfl.font.color.rgb = _rgb(muted_hex)

    pf_r = f_right.paragraphs[0]
    pf_r.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    pf_r.paragraph_format.space_before = Pt(0)
    pf_r.paragraph_format.space_after = Pt(0)
    rfr = pf_r.add_run(web_disp)
    rfr.font.name = "Consolas"
    rfr.font.size = Pt(8.5)
    rfr.font.color.rgb = _rgb(muted_hex)

    out_docx.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(out_docx))
    return out_docx


def build_brand_collateral(
    brand: str,
    out_dir: Path,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "设计总监 · Design Director",
    phone: str = "+86 21 6800 2026",
    email: str = "studio@example.org",
    website: str = "https://example.org",
    address: str = "上海市徐汇区淮海中路 1024 号 12F",
    bleed_mm: float = 3.0,
    crop_marks: bool = True,
    include_icons: bool = True,
    export_docx: bool = True,
    export_pdf: bool = True,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """零 API 商务 VI 物料包引擎：双面印刷级名片 + 3mm 出血裁切印前 PDF、A4 信纸 DOCX/PDF、双模式邮件签名、2:1 社媒头图与全端图标包。"""
    import brand_kit
    import qr_svg
    from _brand_guide._core import (
        _FONT_STACK_MONO,
        _FONT_STACK_SANS,
        _FONT_STACK_SERIF,
        _compute_horiz_metrics,
        _css_var_lines,
        _build_mark_inner,
        _strip_xml_decl,
    )
    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity Studio"
    clean_tag = (tagline or "").strip() or f"{clean_brand} · 以清晰秩序构建当代品牌识别"
    clean_person = (person_name or "林知行").strip()
    clean_title = (person_title or "设计总监 · Design Director").strip()
    clean_phone = (phone or "+86 21 6800 2026").strip()
    clean_email = (email or "studio@example.org").strip()
    clean_web = (website or "https://example.org").strip()
    clean_addr = (address or "上海市徐汇区淮海中路 1024 号 12F").strip()

    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub)
    esc_tag = html.escape(clean_tag)
    esc_person = html.escape(clean_person)
    esc_title = html.escape(clean_title)
    esc_phone = html.escape(clean_phone)
    esc_email = html.escape(clean_email)
    esc_web = html.escape(clean_web)
    esc_addr = html.escape(clean_addr)
    web_display = re.sub(r"^https?://", "", clean_web).rstrip("/") or clean_web
    esc_web_disp = html.escape(web_display)
    tel_href = re.sub(r"[^+\d]", "", clean_phone) or "+862168002026"

    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_dark = nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])
    accent_mid = nudge_away_from_tailwind(resolved_theme["accent_scale"]["300"])
    accent_soft = nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])
    border = light_vars["--border-strong"]
    ink_light = light_vars["--fg"]
    muted_light = light_vars["--fg-sec"]

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    raw_mono = brand_kit._extract_monogram(clean_brand)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border,
        ink=ink_light,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    # 生成名片背面矢量 QR 码
    qr_svg_path = out_root / "business_card_qr.svg"
    qr_res = qr_svg.generate_qr_svg(
        clean_web,
        qr_svg_path,
        fg=ink_light,
        bg=light_vars["--surface"],
        palette_name=palette_name,
        ec_level="M",
        quiet_zone=4,
        module_px=6,
    )
    qr_inline = _strip_xml_decl(qr_svg_path.read_text(encoding="utf-8"))

    # 深色正面底色（从品牌主色色相推导深沉低饱和底色并校正 WCAG >= 4.6:1）
    _, c_acc, h_acc = hex_to_oklch(accent)
    card_dark_bg = nudge_away_from_tailwind(oklch_to_hex(0.18, min(0.045, c_acc * 0.45), h_acc))
    card_dark_fg = ensure_contrast("#FAF8F4", card_dark_bg, dark_bg=True, min_ratio=7.0)
    card_dark_sec = ensure_contrast(accent_soft, card_dark_bg, dark_bg=True, min_ratio=4.85)
    card_dark_accent = ensure_contrast(accent_mid, card_dark_bg, dark_bg=True, min_ratio=4.6)

    # 1. 双面商务名片 HTML（90×54mm @ 300 DPI = 1063×638 px）
    # 深底正面采用彩色主徽标（与深底同色系自然融合，避免纯白实体贴纸感），极淡几何装饰严格置于右上安全区内（绝不跨裁切边、绝不压盖网址）
    card_front_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1063px;height:638px;overflow:hidden;background:{card_dark_bg};color:{card_dark_fg};font-family:{_FONT_STACK_SANS};}}
.card{{position:relative;width:1063px;height:638px;padding:68px 78px 64px;display:flex;flex-direction:column;justify-content:space-between;background:{card_dark_bg};overflow:hidden;}}
.top-strip{{position:absolute;top:0;left:0;right:0;height:10px;display:flex;}}
.top-strip span:nth-child(1){{flex:5;background:{accent};}}
.top-strip span:nth-child(2){{flex:3;background:{accent_mid};}}
.top-strip span:nth-child(3){{flex:2;background:{accent_soft};}}
.wm-geo{{position:absolute;right:64px;top:52px;width:196px;height:196px;opacity:0.065;pointer-events:none;}}
.head{{display:flex;align-items:center;gap:28px;position:relative;z-index:2;max-width:740px;}}
.mark-box{{width:104px;height:104px;flex-shrink:0;border-radius:22px;padding:2px;background:rgba(255,255,255,0.06);border:1px solid rgba(255,255,255,0.14);display:flex;align-items:center;justify-content:center;}}
.mark-box svg{{width:98px;height:98px;display:block;}}
.brand-name{{font-family:{_FONT_STACK_SERIF};font-size:48px;font-weight:700;letter-spacing:0.02em;line-height:1.15;color:{card_dark_fg};}}
.brand-sub{{margin-top:8px;font-size:20px;font-weight:500;letter-spacing:0.12em;text-transform:uppercase;color:{card_dark_sec};}}
.foot{{position:relative;z-index:2;border-top:2px solid {card_dark_accent};padding-top:24px;display:flex;align-items:flex-end;justify-content:space-between;gap:24px;}}
.tagline{{font-size:24px;line-height:1.45;font-weight:500;color:{card_dark_fg};max-width:650px;}}
.domain{{font-family:{_FONT_STACK_MONO};font-size:18px;font-weight:600;color:{card_dark_accent};white-space:nowrap;}}
</style></head>
<body>
<div class="card">
  <div class="top-strip"><span></span><span></span><span></span></div>
  <svg class="wm-geo" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <div class="head">
    <div class="mark-box"><svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg></div>
    <div>
      <div class="brand-name">{esc_brand}</div>
      <div class="brand-sub">{esc_sub}</div>
    </div>
  </div>
  <div class="foot">
    <div class="tagline">{esc_tag}</div>
    <div class="domain">{esc_web_disp}</div>
  </div>
</div>
</body></html>"""

    card_back_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1063px;height:638px;overflow:hidden;background:{light_vars['--bg']};color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.card{{position:relative;width:1063px;height:638px;padding:64px 74px;display:flex;align-items:stretch;justify-content:space-between;gap:44px;background:{light_vars['--bg']};}}
.left-rail{{position:absolute;top:0;bottom:0;left:0;width:12px;background:{accent};}}
.info{{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between;padding-left:12px;}}
.person-name{{font-family:{_FONT_STACK_SERIF};font-size:46px;font-weight:700;line-height:1.15;color:{light_vars['--fg']};}}
.person-title{{margin-top:10px;font-size:21px;font-weight:600;color:{light_vars['--accent']};letter-spacing:0.02em;}}
.rule{{height:2px;width:96px;background:{accent};margin:26px 0 24px;}}
.rows{{display:flex;flex-direction:column;gap:14px;}}
.row{{display:flex;align-items:baseline;gap:16px;font-size:20px;line-height:1.4;}}
.lbl{{width:64px;flex-shrink:0;font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:700;letter-spacing:0.08em;color:{light_vars['--fg-sec']};}}
.val{{color:{light_vars['--fg']};font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}}
.val-mono{{font-family:{_FONT_STACK_MONO};font-size:19px;}}
.qr-col{{width:248px;flex-shrink:0;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:14px;border-left:1px solid {light_vars['--border']};padding-left:34px;}}
.qr-frame{{width:204px;height:204px;padding:10px;border-radius:14px;background:{light_vars['--surface']};border:1px solid {light_vars['--border-strong']};display:flex;align-items:center;justify-content:center;}}
.qr-frame svg{{width:184px;height:184px;display:block;}}
.qr-cap{{font-size:16px;font-weight:600;color:{light_vars['--fg-sec']};letter-spacing:0.06em;}}
</style></head>
<body>
<div class="card">
  <div class="left-rail"></div>
  <div class="info">
    <div>
      <div class="person-name">{esc_person}</div>
      <div class="person-title">{esc_title}</div>
      <div class="rule"></div>
    </div>
    <div class="rows">
      <div class="row"><span class="lbl">TEL</span><span class="val val-mono">{esc_phone}</span></div>
      <div class="row"><span class="lbl">MAIL</span><span class="val val-mono">{esc_email}</span></div>
      <div class="row"><span class="lbl">WEB</span><span class="val val-mono">{esc_web_disp}</span></div>
      <div class="row"><span class="lbl">ADDR</span><span class="val">{esc_addr}</span></div>
    </div>
  </div>
  <div class="qr-col">
    <div class="qr-frame">{qr_inline}</div>
    <div class="qr-cap">扫码访问官网</div>
  </div>
</div>
</body></html>"""

    # 2. 紧致横版 Logo SVG（用于信纸 DOCX 与 PDF）
    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    horiz_w, horiz_h = horiz_metrics["vb_w"], horiz_metrics["vb_h"]
    horiz_logo_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}" role="img">'
        f'<g id="brand-mark">{mark_color}</g>'
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="{ink_light}" letter-spacing="0.02em">{esc_brand}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="{muted_light}" letter-spacing="0.06em">{esc_sub}</text>'
        f"</g></svg>"
    )
    horiz_logo_wrap_html = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>html,body{{margin:0;padding:0;width:{horiz_w}px;height:{horiz_h}px;background:transparent;overflow:hidden;}}"
        f"svg{{display:block;width:{horiz_w}px;height:{horiz_h}px;}}</style></head>"
        f"<body>{horiz_logo_svg}</body></html>"
    )

    # 3. A4 官方信纸 HTML（严格单页 210×297mm）
    today_cn = datetime.now().strftime("%Y 年 %m 月 %d 日")
    letterhead_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
@page{{size:A4;margin:0;}}
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:210mm;height:297mm;overflow:hidden;background:#FFFFFF;color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.sheet{{position:relative;width:210mm;height:297mm;padding:18mm 22mm 16mm;display:flex;flex-direction:column;justify-content:space-between;background:#FFFFFF;overflow:hidden;page-break-after:avoid;break-after:avoid;}}
.ribbon{{position:absolute;top:0;left:0;right:0;height:4.5mm;display:flex;}}
.ribbon span:nth-child(1){{flex:5;background:{accent_dark};}}
.ribbon span:nth-child(2){{flex:3;background:{accent};}}
.ribbon span:nth-child(3){{flex:2;background:{accent_mid};}}
.wm{{position:absolute;right:-14mm;bottom:24mm;width:84mm;height:84mm;opacity:0.05;pointer-events:none;}}
.lh-head{{display:flex;align-items:center;justify-content:space-between;gap:12mm;padding-bottom:7mm;border-bottom:1.5pt solid {accent};position:relative;z-index:2;}}
.lh-logo svg{{height:16mm;width:auto;max-width:104mm;display:block;}}
.lh-meta{{text-align:right;font-size:9pt;line-height:1.65;color:{light_vars['--fg-sec']};font-family:{_FONT_STACK_MONO};}}
.lh-body{{flex:1;padding:14mm 0 10mm;position:relative;z-index:2;}}
.lh-date{{font-size:10pt;color:{light_vars['--fg-sec']};margin-bottom:8mm;}}
.lh-title{{font-family:{_FONT_STACK_SERIF};font-size:18pt;font-weight:700;color:{light_vars['--fg']};margin-bottom:8mm;letter-spacing:0.02em;}}
.lh-sal{{font-size:11pt;font-weight:600;margin-bottom:5mm;color:{light_vars['--fg']};}}
.lh-p{{font-size:10.8pt;line-height:1.85;color:{light_vars['--fg']};margin-bottom:5.5mm;text-align:justify;}}
.lh-sign{{margin-top:16mm;}}
.lh-sign-name{{font-family:{_FONT_STACK_SERIF};font-size:13pt;font-weight:700;color:{light_vars['--fg']};}}
.lh-sign-role{{margin-top:2mm;font-size:9.5pt;color:{light_vars['--accent']};font-weight:600;}}
.lh-foot{{position:relative;z-index:2;border-top:0.8pt solid {light_vars['--border-strong']};padding-top:4.5mm;display:flex;justify-content:space-between;align-items:center;font-size:8.5pt;color:{light_vars['--fg-sec']};}}
</style></head>
<body>
<div class="sheet">
  <div class="ribbon"><span></span><span></span><span></span></div>
  <svg class="wm" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <header class="lh-head">
    <div class="lh-logo">{horiz_logo_svg}</div>
    <div class="lh-meta">
      <div>{esc_web_disp}</div>
      <div>{esc_email}</div>
      <div>{esc_phone}</div>
    </div>
  </header>
  <main class="lh-body">
    <div class="lh-date">{today_cn}</div>
    <h1 class="lh-title">{esc_brand}官方公函</h1>
    <p class="lh-sal">敬启者：</p>
    <p class="lh-p">感谢贵方长期以来对{esc_brand}的信任与支持。本官方信笺严格遵循品牌视觉识别系统规范，采用统一 OKLCH 色板秩序与标准 A4 公函版心，适用于对外正式函件、合作备忘与项目交付说明。</p>
    <p class="lh-p">如需进一步核对项目细节或预约沟通，欢迎通过邮件（{esc_email}）或电话（{esc_phone}）与我们直接联络。{esc_tag if (clean_tag and clean_tag[-1] in '。！？.!?') else esc_tag + '。'}</p>
    <div class="lh-sign">
      <div class="lh-sign-name">{esc_person}</div>
      <div class="lh-sign-role">{esc_title} · {esc_brand}</div>
    </div>
  </main>
  <footer class="lh-foot">
    <span>{esc_brand} · {esc_addr}</span>
    <span>{esc_web_disp}</span>
  </footer>
</div>
</body></html>"""

    # 4. GitHub / 社媒 2:1 官方头图 HTML（1280×640 px，四周留白 >= 72px）
    social_banner_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"/>
<style>
*{{box-sizing:border-box;margin:0;padding:0;}}
html,body{{width:1280px;height:640px;overflow:hidden;background:{light_vars['--bg']};color:{light_vars['--fg']};font-family:{_FONT_STACK_SANS};}}
.banner{{position:relative;width:1280px;height:640px;padding:78px 86px;display:flex;align-items:stretch;justify-content:space-between;gap:48px;background:{light_vars['--bg']};overflow:hidden;}}
.top-bar{{position:absolute;top:0;left:0;right:0;height:12px;display:flex;}}
.top-bar span:nth-child(1){{flex:4;background:{accent_dark};}}
.top-bar span:nth-child(2){{flex:3;background:{accent};}}
.top-bar span:nth-child(3){{flex:2;background:{accent_mid};}}
.top-bar span:nth-child(4){{flex:1;background:{accent_soft};}}
.left{{flex:1;min-width:0;display:flex;flex-direction:column;justify-content:space-between;position:relative;z-index:2;}}
.brand-row{{display:flex;align-items:center;gap:26px;}}
.brand-row svg{{width:98px;height:98px;flex-shrink:0;display:block;}}
.b-title{{font-family:{_FONT_STACK_SERIF};font-size:52px;font-weight:700;line-height:1.12;letter-spacing:-0.01em;color:{light_vars['--fg']};}}
.b-sub{{margin-top:8px;font-size:19px;font-weight:600;letter-spacing:0.1em;color:{light_vars['--accent']};text-transform:uppercase;}}
.b-tag{{font-size:28px;line-height:1.45;font-weight:500;color:{light_vars['--fg']};max-width:720px;}}
.pills{{display:flex;flex-wrap:wrap;gap:12px;}}
.pill{{display:inline-flex;align-items:center;gap:8px;padding:8px 16px;border-radius:999px;background:{light_vars['--surface']};border:1px solid {light_vars['--border-strong']};font-family:{_FONT_STACK_MONO};font-size:15px;font-weight:600;color:{light_vars['--fg-sec']};}}
.right{{width:280px;flex-shrink:0;position:relative;display:flex;align-items:center;justify-content:flex-end;gap:24px;z-index:2;}}
.motif-card{{width:214px;height:214px;border-radius:28px;background:{light_vars['--surface']};border:1px solid {light_vars['--border']};display:flex;align-items:center;justify-content:center;padding:28px;}}
.motif-card svg{{width:152px;height:152px;opacity:0.92;display:block;}}
.ruler{{display:flex;flex-direction:column;gap:10px;align-items:center;}}
.sw{{width:26px;height:68px;border-radius:8px;border:1px solid {light_vars['--border-strong']};}}
.bg-motif{{position:absolute;right:118px;bottom:-112px;width:300px;height:300px;opacity:0.045;pointer-events:none;z-index:1;}}
</style></head>
<body>
<div class="banner">
  <div class="top-bar"><span></span><span></span><span></span><span></span></div>
  <svg class="bg-motif" viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">{mark_color}</svg>
  <div class="left">
    <div class="brand-row">
      <svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg>
      <div>
        <div class="b-title">{esc_brand}</div>
        <div class="b-sub">{esc_sub}</div>
      </div>
    </div>
    <div class="b-tag">{esc_tag}</div>
    <div class="pills">
      <span class="pill">{html.escape(palette_name)}</span>
      <span class="pill">{html.escape(style_key)}</span>
      <span class="pill">{esc_web_disp}</span>
    </div>
  </div>
  <div class="right">
    <div class="motif-card"><svg viewBox="0 0 120 120" xmlns="http://www.w3.org/2000/svg">{mark_color}</svg></div>
    <div class="ruler">
      <div class="sw" style="background:{accent_dark}"></div>
      <div class="sw" style="background:{accent}"></div>
      <div class="sw" style="background:{accent_mid}"></div>
      <div class="sw" style="background:{accent_soft}"></div>
    </div>
  </div>
</div>
</body></html>"""

    # 5. 零 CDN 高对比度双模式商务邮件签名 HTML（严格通过 ui_audit 静态+渲染态双模式 0 Error / 0 Warning）
    email_sig_path = out_root / "email_signature.html"
    email_sig_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{esc_person} — {esc_brand} 商务邮件签名</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars, "  ")}
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars, "  ")}
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: clamp(12px, 3vw, 24px);
  background: var(--bg);
  color: var(--fg);
  font-family: {_FONT_STACK_SANS};
  font-size: 16px;
  line-height: 1.5;
}}
.sig-wrap {{
  max-width: 600px;
  margin: 0 auto;
}}
.sig-table {{
  width: 100%;
  border-collapse: separate;
  border-spacing: 0;
  background: var(--surface);
  border: 1px solid var(--border-strong);
  border-left: 4px solid var(--accent);
  border-radius: 10px;
}}
.sig-mark-cell {{
  width: 104px;
  padding: 20px 16px 20px 20px;
  vertical-align: top;
  border-right: 1px solid var(--border);
}}
.sig-mark-cell svg {{
  width: 68px;
  height: 68px;
  display: block;
}}
.sig-body-cell {{
  padding: 18px 20px;
  vertical-align: top;
}}
.sig-name {{
  margin: 0 0 2px;
  font-family: {_FONT_STACK_SERIF};
  font-size: 20px;
  font-weight: 700;
  line-height: 1.25;
  color: var(--fg);
}}
.sig-role {{
  margin: 0 0 10px;
  font-size: 14px;
  font-weight: 600;
  color: var(--accent);
}}
.sig-contacts {{
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-bottom: 6px;
}}
.sig-link {{
  display: inline-flex;
  align-items: center;
  min-height: 28px;
  min-width: 28px;
  padding: 2px 0;
  font-size: 14px;
  font-family: {_FONT_STACK_MONO};
  color: var(--fg);
  text-decoration: underline;
  text-underline-offset: 3px;
  overflow-wrap: anywhere;
}}
.sig-link:focus-visible {{
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
  border-radius: 4px;
}}
.sig-addr {{
  margin: 2px 0 0;
  font-size: 14px;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.sig-tag {{
  margin: 10px 0 0;
  padding-top: 8px;
  border-top: 1px solid var(--border);
  font-size: 13.5px;
  color: var(--fg);
  opacity: 0.88;
  text-wrap: balance;
}}
@media (max-width: 480px) {{
  .sig-table, .sig-table tbody, .sig-table tr, .sig-mark-cell, .sig-body-cell {{
    display: block;
    width: 100%;
  }}
  .sig-mark-cell {{
    border-right: none;
    border-bottom: 1px solid var(--border);
    padding: 16px 16px 12px;
  }}
  .sig-body-cell {{
    padding: 14px 16px 16px;
  }}
}}
</style>
</head>
<body>
<main class="sig-wrap">
  <table class="sig-table" role="presentation" cellpadding="0" cellspacing="0">
    <tbody>
      <tr>
        <td class="sig-mark-cell">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="68" height="68" role="img" aria-label="{esc_brand}">
            <title>{esc_brand}</title>
            {mark_color}
          </svg>
        </td>
        <td class="sig-body-cell">
          <h1 class="sig-name">{esc_person}</h1>
          <p class="sig-role">{esc_title} · {esc_brand}</p>
          <div class="sig-contacts">
            <a class="sig-link" href="tel:{html.escape(tel_href, quote=True)}">{esc_phone}</a>
            <a class="sig-link" href="mailto:{html.escape(clean_email, quote=True)}">{esc_email}</a>
            <a class="sig-link" href="{html.escape(clean_web, quote=True)}">{esc_web_disp}</a>
          </div>
          <p class="sig-addr">{esc_addr}</p>
          <p class="sig-tag">{esc_tag}</p>
        </td>
      </tr>
    </tbody>
  </table>
</main>
</body>
</html>
"""
    email_sig_path.write_text(email_sig_html, encoding="utf-8")

    # 统一在单个 Playwright Chromium 会话中光栅化名片正反面、社媒头图、信纸 Logo PNG 与 A4 信纸矢量 PDF
    card_front_png = out_root / "business_card_front.png"
    card_back_png = out_root / "business_card_back.png"
    social_banner_png = out_root / "social_banner_1280x640.png"
    letterhead_pdf_path = out_root / "letterhead.pdf"
    letterhead_docx_path = out_root / "letterhead.docx"
    temp_logo_png = out_root / "_letterhead_logo.png"

    with open_browser() as browser:
        shot_jobs: list[tuple[Path, str, int, int, int, bool]] = [
            (card_front_png, card_front_html, 1063, 638, 1, False),
            (card_back_png, card_back_html, 1063, 638, 1, False),
            (social_banner_png, social_banner_html, 1280, 640, 1, False),
        ]
        if export_docx:
            shot_jobs.append((temp_logo_png, horiz_logo_wrap_html, horiz_w, horiz_h, 2, True))

        for dest, doc_html, vw, vh, scale, omit_bg in shot_jobs:
            ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=scale)
            page = ctx.new_page()
            try:
                page.set_content(doc_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.screenshot(path=str(dest), omit_background=omit_bg)
            finally:
                page.close()
                ctx.close()

        if export_pdf:
            ctx = browser.new_context(viewport={"width": 794, "height": 1123}, device_scale_factor=1)
            page = ctx.new_page()
            try:
                page.set_content(letterhead_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.emulate_media(media="print")
                page.pdf(
                    path=str(letterhead_pdf_path),
                    format="A4",
                    print_background=True,
                    prefer_css_page_size=True,
                )
            finally:
                page.close()
                ctx.close()

    # 印前 3mm 出血 + 裁切线 + 2 页物理尺寸 PDF
    prepress_info = _build_card_prepress(
        card_front_png,
        card_back_png,
        out_root,
        bleed_mm=bleed_mm,
        crop_marks=crop_marks,
        swatches=[accent_dark, accent, accent_mid, accent_soft, ink_light],
    )

    # A4 官方信纸 DOCX
    docx_out_str: str | None = None
    if export_docx:
        _build_letterhead_docx(
            letterhead_docx_path,
            brand=clean_brand,
            subtitle=clean_sub,
            tagline=clean_tag,
            person_name=clean_person,
            person_title=clean_title,
            phone=clean_phone,
            email=clean_email,
            website=clean_web,
            address=clean_addr,
            logo_png=temp_logo_png,
            accent_hex=accent,
            ink_hex=ink_light,
            muted_hex=muted_light,
        )
        docx_out_str = str(letterhead_docx_path)
        if temp_logo_png.exists():
            try:
                temp_logo_png.unlink()
            except OSError:
                pass

    pdf_out_str: str | None = None
    letterhead_pdf_pages = 0
    if export_pdf and letterhead_pdf_path.is_file():
        pdf_out_str = str(letterhead_pdf_path)
        letterhead_pdf_pages = count_pdf_pages(letterhead_pdf_path)

    # 可选全端图标包
    icon_pack_res: dict[str, Any] | None = None
    if include_icons:
        icon_pack_res = brand_kit.export_icon_pack(
            clean_brand,
            out_root / "icons",
            style=style_key,
            palette_name=palette_name,
            theme=resolved_theme,
        )

    manifest_path = out_root / "collateral_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "out_dir": str(out_root),
        "brand": clean_brand,
        "style": style_key,
        "is_studio_emblem": style_key in brand_kit.STUDIO_EMBLEM_STYLES,
        "palette": palette_name,
        "business_card": {
            "front_png": str(card_front_png),
            "back_png": str(card_back_png),
            "qr_svg": str(qr_svg_path),
            "qr_info": qr_res,
            "trim_mm": [90, 54],
            "trim_px": [1063, 638],
            **prepress_info,
        },
        "letterhead": {
            "docx": docx_out_str,
            "pdf": pdf_out_str,
            "pdf_pages": letterhead_pdf_pages,
        },
        "email_signature": {
            "html": str(email_sig_path),
        },
        "social_banner": {
            "png": str(social_banner_png),
            "size": [1280, 640],
        },
        "icon_pack": icon_pack_res,
        "manifest": str(manifest_path),
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def build_brand_deck(
    brand: str,
    out_pptx: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    charts: list[Path | str] | None = None,
    collateral_dir: Path | str | None = None,
) -> dict[str, Any]:
    """8 页原生可编辑 16:9 品牌与数据提案 PPTX 引擎（复用 OKLCH 令牌、矢量徽标、viz_editorial 商图与商务物料）。"""
    import tempfile

    from PIL import Image
    from pptx import Presentation
    import brand_kit
    import qr_svg
    from _brand_guide._core import (
        _FONT_STACK_MONO,
        _FONT_STACK_SANS,
        _FONT_STACK_SERIF,
        _build_mark_inner,
        _compute_horiz_metrics,
        _format_color_record,
        _strip_xml_decl,
    )
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.util import Inches, Pt

    style_key = style.strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")

    resolved_theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = build_mode_vars(tokens["dark"], is_dark=True)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "BRAND IDENTITY & DATA PROPOSAL"
    clean_tag = (tagline or "").strip() or f"以感知均匀的 OKLCH 色彩秩序与出版级排版，构筑 {clean_brand} 长期品牌资产"
    clean_person = (person_name or "林知行").strip()
    clean_title = (person_title or "品牌总监").strip()
    clean_phone = (phone or "+86 21 6880 1024").strip()
    clean_email = (email or "hello@brand-studio.cn").strip()
    clean_web = (website or "https://brand-studio.cn").strip()
    clean_addr = (address or "上海市徐汇区衡山路 128 号").strip()
    web_disp = re.sub(r"^https?://", "", clean_web).rstrip("/") or clean_web

    accent = nudge_away_from_tailwind(resolved_theme["accent"])
    accent_scale = resolved_theme.get("accent_scale") or {}
    accent_dark = nudge_away_from_tailwind(accent_scale.get("700") or accent)
    accent_mid = nudge_away_from_tailwind(accent_scale.get("300") or accent)
    accent_soft = nudge_away_from_tailwind(accent_scale.get("100") or "#F2EDE4")
    bg_light = light_vars["--bg"]
    surface_light = light_vars["--surface"]
    border_light = light_vars["--border-strong"]
    ink_light = light_vars["--fg"]
    muted_light = light_vars["--fg-sec"]

    bg_dark = dark_vars["--bg"]
    surface_dark = dark_vars["--surface"]
    border_dark = dark_vars["--border-strong"]
    ink_dark = dark_vars["--fg"]
    muted_dark = dark_vars["--fg-sec"]
    accent_dark_mode = dark_vars["--accent"]

    badge_fill, on_accent = brand_kit._pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = brand_kit._pick_badge_colors(accent_soft, min_ratio=4.6)

    raw_mono = brand_kit._extract_monogram(clean_brand)
    mark_kwargs = dict(
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border_light,
        ink=ink_light,
        mono_fg=mono_fg,
    )
    mark_color = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode=None)
    mark_light = _build_mark_inner(style_key, raw_mono, **mark_kwargs, mono_mode="light")

    horiz_metrics = _compute_horiz_metrics(clean_brand, clean_sub, style_key)
    horiz_w, horiz_h = horiz_metrics["vb_w"], horiz_metrics["vb_h"]
    esc_brand = html.escape(clean_brand)
    esc_sub = html.escape(clean_sub)
    horiz_logo_svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {horiz_w} {horiz_h}" width="{horiz_w}" height="{horiz_h}">'
        f'<g id="brand-mark">{mark_color}</g>'
        f'<g id="brand-wordmark">'
        f'<text x="124" y="56.5" font-family="{_FONT_STACK_SANS}" font-size="30" font-weight="700" fill="{ink_light}" letter-spacing="0.02em">{esc_brand}</text>'
        f'<text x="124" y="86.5" font-family="{_FONT_STACK_SANS}" font-size="14" font-weight="500" fill="{muted_light}" letter-spacing="0.06em">{esc_sub}</text>'
        f"</g></svg>"
    )

    def _rgb(hx: str) -> RGBColor:
        r, g, b = _parse_hex(hx)
        return RGBColor(r, g, b)

    def _set_slide_bg(slide: Any, hx: str) -> None:
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = _rgb(hx)

    def _add_rect(
        slide: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        fill_hex: str,
        *,
        line_hex: str | None = None,
        line_pt: float = 0.75,
        rounded: bool = False,
    ) -> Any:
        shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
        shp = slide.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
        shp.fill.solid()
        shp.fill.fore_color.rgb = _rgb(fill_hex)
        if line_hex:
            shp.line.color.rgb = _rgb(line_hex)
            shp.line.width = Pt(line_pt)
        else:
            shp.line.fill.background()
        if rounded and hasattr(shp, "adjustments") and len(shp.adjustments) > 0:
            shp.adjustments[0] = 0.06
        return shp

    def _add_text(
        slide: Any,
        x: float,
        y: float,
        w: float,
        h: float,
        text: str,
        *,
        size: float = 12.0,
        bold: bool = False,
        color: str = ink_light,
        font: str = "Microsoft YaHei",
        align: Any = PP_ALIGN.LEFT,
        valign: Any = MSO_ANCHOR.TOP,
        line_spacing: float = 1.25,
    ) -> Any:
        tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.vertical_anchor = valign
        tf.margin_left = Inches(0.04)
        tf.margin_right = Inches(0.04)
        tf.margin_top = Inches(0.02)
        tf.margin_bottom = Inches(0.02)
        lines = text.split("\n")
        for idx, line in enumerate(lines):
            p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
            p.alignment = align
            p.line_spacing = line_spacing
            p.space_after = Pt(2) if idx < len(lines) - 1 else Pt(0)
            run = p.add_run()
            run.text = line
            run.font.name = font
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = _rgb(color)
        return tb

    def _add_picture_fit(slide: Any, img_path: Path, bx: float, by: float, bw: float, bh: float) -> Any:
        with Image.open(img_path) as im:
            iw, ih = im.size
        if iw <= 0 or ih <= 0:
            return None
        scale = min(bw / iw, bh / ih)
        fw = iw * scale
        fh = ih * scale
        cx = bx + (bw - fw) / 2.0
        cy = by + (bh - fh) / 2.0
        return slide.shapes.add_picture(str(img_path), Inches(cx), Inches(cy), width=Inches(fw), height=Inches(fh))

    def _add_slide_header(slide: Any, num_str: str, title_cn: str, title_en: str, *, dark: bool = False) -> None:
        fg = ink_dark if dark else ink_light
        sec = muted_dark if dark else muted_light
        acc = accent_dark_mode if dark else accent
        bdr = border_dark if dark else border_light
        # 顶部编号徽标 + 中英文双行标题 + 分隔细线
        _add_rect(slide, 0.60, 0.48, 0.54, 0.36, acc, rounded=True)
        pill_fg = "#141210" if contrast_ratio(_parse_hex("#141210"), _parse_hex(acc)) >= 4.5 else "#FAF8F4"
        _add_text(
            slide, 0.60, 0.49, 0.54, 0.34, num_str,
            size=11.5, bold=True, color=pill_fg, font="Consolas",
            align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
        )
        _add_text(
            slide, 1.26, 0.44, 7.6, 0.44, title_cn,
            size=20.0, bold=True, color=fg, font="Microsoft YaHei",
        )
        _add_text(
            slide, 8.95, 0.52, 3.78, 0.32, title_en,
            size=9.5, bold=True, color=sec, font="Consolas", align=PP_ALIGN.RIGHT,
        )
        _add_rect(slide, 0.60, 1.02, 12.133, 0.018, bdr)
        # 页脚轻量标识
        _add_text(
            slide, 0.60, 7.04, 7.0, 0.28, f"{clean_brand}  ·  品牌视觉识别与数据提案",
            size=8.5, color=sec, font="Microsoft YaHei",
        )
        _add_text(
            slide, 9.50, 7.04, 3.233, 0.28, f"{palette_name}  |  {num_str} / 07",
            size=8.5, color=sec, font="Consolas", align=PP_ALIGN.RIGHT,
        )

    embedded_charts: list[str] = []
    embedded_collateral: list[str] = []
    out_path = Path(out_pptx).resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="yf-brand-deck-") as td:
        tmp = Path(td)
        mark_color_png = tmp / "mark_color.png"
        mark_light_png = tmp / "mark_light.png"
        horiz_logo_png = tmp / "horiz_logo.png"
        qr_svg_path = tmp / "brand_qr.svg"
        qr_png_path = tmp / "brand_qr.png"

        qr_svg.generate_qr_svg(
            clean_web,
            qr_svg_path,
            fg=ink_light,
            bg="#FAF8F4",
            palette_name=palette_name,
            ec_level="M",
            quiet_zone=4,
            module_px=8,
        )
        qr_inline = _strip_xml_decl(qr_svg_path.read_text(encoding="utf-8"))

        def _wrap_svg(svg_body: str, w: int, h: int, bg_css: str = "transparent") -> str:
            return (
                "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
                f"<style>html,body{{margin:0;padding:0;width:{w}px;height:{h}px;background:{bg_css};overflow:hidden;}}"
                f"svg{{display:block;width:{w}px;height:{h}px;}}</style></head>"
                f"<body>{svg_body}</body></html>"
            )

        mark_color_html = _wrap_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="360" height="360">{mark_color}</svg>',
            360, 360,
        )
        mark_light_html = _wrap_svg(
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" width="360" height="360">{mark_light}</svg>',
            360, 360,
        )
        horiz_html = _wrap_svg(horiz_logo_svg, horiz_w, horiz_h)
        qr_html = _wrap_svg(qr_inline, 360, 360, bg_css="#FAF8F4")

        with open_browser() as browser:
            jobs = [
                (mark_color_png, mark_color_html, 360, 360, 1, True),
                (mark_light_png, mark_light_html, 360, 360, 1, True),
                (horiz_logo_png, horiz_html, horiz_w, horiz_h, 2, True),
                (qr_png_path, qr_html, 360, 360, 1, False),
            ]
            for dest, doc_html, vw, vh, scale, omit_bg in jobs:
                ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=scale)
                page = ctx.new_page()
                try:
                    page.set_content(doc_html, wait_until="load")
                    page.evaluate("() => document.fonts ? document.fonts.ready : true")
                    page.screenshot(path=str(dest), omit_background=omit_bg)
                finally:
                    page.close()
                    ctx.close()

        # 准备第 6 页图表 PNG：优先使用调用方传入的高清图表，否则自动用 viz_editorial 渲染同源商图
        chart_img_paths: list[Path] = []
        if charts:
            for item in charts:
                cp = Path(item).resolve()
                if cp.is_file() and cp.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    chart_img_paths.append(cp)

        if not chart_img_paths:
            import viz_editorial

            auto_spec: dict[str, Any] = {
                "type": "bar_ranked",
                "title": f"{clean_brand} 品牌视觉升级核心触点表现",
                "subtitle": "统一 OKLCH 令牌体系上线后各渠道识别度与转化净增益（基准 = 100）",
                "source": f"{clean_brand} 品牌资产监测",
                "unit": "",
                "labels": ["官网着陆页", "商务提案与手册", "社媒视觉矩阵", "线下印前物料"],
                "values": [128.5, 121.4, 116.8, 112.0],
                "reference_line": {"value": 100.0, "label": "升级前基准 100"},
            }
            chart_res = viz_editorial.render_editorial_chart(
                auto_spec,
                tmp / "auto_brand_kpi",
                style="editorial",
                palette_name=palette_name,
                theme_mode="light",
                width=920,
                formats=("png",),
                scale=2,
            )
            auto_png = Path(chart_res["outputs"]["png"])
            if auto_png.is_file():
                chart_img_paths.append(auto_png)
                embedded_charts.append("auto:viz_editorial:bar_ranked")
        else:
            embedded_charts.extend(str(p) for p in chart_img_paths[:2])

        # 准备第 7 页商务 VI 物料实景图
        collateral_cards: list[tuple[str, Path]] = []
        if collateral_dir:
            cdir = Path(collateral_dir).resolve()
            if cdir.is_dir():
                for fname, label in (
                    ("business_card_front.png", "双面名片 · 正面（90×54mm）"),
                    ("business_card_back.png", "双面名片 · 背面与矢量 QR"),
                    ("social_banner_1280x640.png", "2:1 社媒官方头图（1280×640）"),
                ):
                    fp = cdir / fname
                    if fp.is_file():
                        collateral_cards.append((label, fp))
                        embedded_collateral.append(fname)
                # 支持 letterhead_a4.pdf 或 letterhead.pdf 首帧渲染
                lh_pdf_cand = cdir / "letterhead_a4.pdf"
                if not lh_pdf_cand.is_file():
                    lh_pdf_cand = cdir / "letterhead.pdf"
                if lh_pdf_cand.is_file():
                    try:
                        pymupdf_mod = import_pymupdf()
                        with pymupdf_mod.open(str(lh_pdf_cand)) as lh_doc:
                            if lh_doc.page_count >= 1:
                                pix = lh_doc[0].get_pixmap(dpi=150, alpha=False)
                                lh_thumb = tmp / "letterhead_thumb.png"
                                pix.save(str(lh_thumb))
                                collateral_cards.append(("A4 企业官方信纸（PDF/DOCX 同构）", lh_thumb))
                                embedded_collateral.append(lh_pdf_cand.name)
                    except Exception:
                        pass

        # 创建 16:9 宽屏原生可编辑 PPTX
        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)
        blank = prs.slide_layouts[6]

        # ------------------------------------------------------------------
        # Slide 1: 品牌封面 Cover
        # ------------------------------------------------------------------
        s1 = prs.slides.add_slide(blank)
        _set_slide_bg(s1, bg_light)
        # 顶部 4 段 OKLCH 色带条
        ribbon_segs = [
            (0.0, 5.333, accent_dark),
            (5.333, 3.600, accent),
            (8.933, 2.600, accent_mid),
            (11.533, 1.800, accent_soft),
        ]
        for rx, rw, rc in ribbon_segs:
            _add_rect(s1, rx, 0.0, rw, 0.14, rc)

        # 左侧精致徽标卡片 + 品牌主标 + 副标 + 标语 + 元数据
        _add_rect(s1, 0.65, 0.72, 1.48, 1.48, surface_light, line_hex=border_light, line_pt=1.0, rounded=True)
        _add_picture_fit(s1, mark_color_png, 0.81, 0.88, 1.16, 1.16)
        _add_text(
            s1, 0.65, 2.48, 8.20, 1.05, clean_brand,
            size=42.0, bold=True, color=ink_light, font="Microsoft YaHei",
        )
        _add_text(
            s1, 0.65, 3.55, 8.20, 0.44, clean_sub.upper(),
            size=14.0, bold=True, color=accent, font="Consolas",
        )
        _add_text(
            s1, 0.65, 4.15, 7.95, 0.95, clean_tag,
            size=16.0, color=muted_light, font="Microsoft YaHei", line_spacing=1.42,
        )
        _add_rect(s1, 0.65, 5.36, 2.10, 0.045, accent)
        today_str = datetime.now().strftime("%Y-%m-%d")
        _add_text(
            s1, 0.65, 5.64, 8.20, 0.85,
            f"品牌视觉识别与数据提案  ·  Brand Identity Proposal\n"
            f"OKLCH 色板：{palette_name}   |   徽标风格：{style_key}   |   版本日期：{today_str}",
            size=10.5, color=muted_light, font="Microsoft YaHei", line_spacing=1.5,
        )

        # 右侧极简几何构图色阶条装饰
        deco_steps = ["900", "700", "500", "300", "100"]
        deco_heights = [5.40, 4.75, 4.10, 3.45, 2.80]
        bar_w = 0.54
        bar_gap = 0.14
        start_x = 9.38
        base_y = 6.42
        for idx, step in enumerate(deco_steps):
            hx = nudge_away_from_tailwind(accent_scale.get(step) or accent)
            bh = deco_heights[idx]
            bx = start_x + idx * (bar_w + bar_gap)
            _add_rect(s1, bx, base_y - bh, bar_w, bh, hx, line_hex=border_light, line_pt=0.5, rounded=True)
            _add_text(
                s1, bx - 0.04, base_y + 0.08, bar_w + 0.08, 0.42,
                f"{step}\n{hx}",
                size=7.5, color=muted_light, font="Consolas", align=PP_ALIGN.CENTER, line_spacing=1.15,
            )

        # ------------------------------------------------------------------
        # Slide 2: 品牌定位与设计原则 Positioning
        # ------------------------------------------------------------------
        s2 = prs.slides.add_slide(blank)
        _set_slide_bg(s2, bg_light)
        _add_slide_header(s2, "01", "品牌定位与设计原则", "BRAND POSITIONING & PRINCIPLES")

        principles = [
            (
                "01 · 品牌内核",
                "Brand Core",
                accent_dark,
                f"• 以「{clean_brand}」为核心识别锚点，建立长期可复用的视觉资产\n"
                "• 保持克制、准确、可信赖的当代出版级表达气质\n"
                "• 兼顾纸媒印前精度与数字端浅/深双模式一致体验",
            ),
            (
                "02 · 视觉秩序",
                "Visual Order",
                accent,
                "• 全链路采用感知均匀 OKLCH 色板与语义设计令牌\n"
                "• 严格执行 8px 空间网格与清晰字阶层级，保障呼吸感\n"
                "• 图表、物料与界面共享同一徽标几何原语与比例规范",
            ),
            (
                "03 · 反 AI 味红线",
                "Anti-Slop Guard",
                accent_mid,
                "• 严禁 Tailwind 默认蓝紫、泛滥彩虹渐变与廉价霓虹发光\n"
                "• 所有正文与强调色须同时满足 WCAG 2.1 与 APCA Lc 门禁\n"
                "• 拒绝占位文本、拉伸畸变图像与无序装饰元素",
            ),
        ]
        card_w = 3.82
        card_gap = 0.336
        for idx, (c_title, c_en, c_acc, c_body) in enumerate(principles):
            cx = 0.60 + idx * (card_w + card_gap)
            _add_rect(s2, cx, 1.38, card_w, 4.18, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s2, cx, 1.38, card_w, 0.10, c_acc)
            _add_text(s2, cx + 0.24, 1.66, card_w - 0.48, 0.40, c_title, size=15.0, bold=True, color=ink_light)
            _add_text(s2, cx + 0.24, 2.06, card_w - 0.48, 0.30, c_en.upper(), size=9.5, bold=True, color=c_acc, font="Consolas")
            _add_rect(s2, cx + 0.24, 2.42, card_w - 0.48, 0.015, border_light)
            _add_text(
                s2, cx + 0.24, 2.60, card_w - 0.48, 2.75, c_body,
                size=11.5, color=ink_light, font="Microsoft YaHei", line_spacing=1.55,
            )

        # 底部定位宣言条
        _add_rect(s2, 0.60, 5.84, 12.133, 0.90, accent_soft, line_hex=border_light, line_pt=0.75, rounded=True)
        _add_rect(s2, 0.60, 5.84, 0.12, 0.90, accent)
        _add_text(
            s2, 0.92, 5.98, 11.55, 0.62,
            f"定位宣言  |  {clean_tag}",
            size=13.5, bold=True, color=ink_light, valign=MSO_ANCHOR.MIDDLE,
        )

        # ------------------------------------------------------------------
        # Slide 3: 标志体系与使用规范 Logo System
        # ------------------------------------------------------------------
        s3 = prs.slides.add_slide(blank)
        _set_slide_bg(s3, bg_light)
        _add_slide_header(s3, "02", "标志体系与使用规范", "LOGO SYSTEM & CLEAR SPACE")

        # 左栏上下双展窗：浅底主标 + 深底反白标
        _add_rect(s3, 0.60, 1.35, 6.45, 2.52, surface_light, line_hex=border_light, line_pt=0.9, rounded=True)
        _add_picture_fit(s3, horiz_logo_png, 1.00, 1.62, 5.65, 1.62)
        _add_text(
            s3, 0.82, 3.42, 6.00, 0.32,
            f"浅底横版主标志  ·  Primary Horizontal Lockup（{style_key}）",
            size=9.5, color=muted_light, font="Microsoft YaHei",
        )

        _add_rect(s3, 0.60, 4.12, 6.45, 2.56, bg_dark, line_hex=border_dark, line_pt=0.9, rounded=True)
        _add_picture_fit(s3, mark_light_png, 1.15, 4.55, 1.42, 1.42)
        _add_text(
            s3, 2.82, 4.72, 3.90, 0.56, clean_brand,
            size=26.0, bold=True, color=ink_dark, font="Microsoft YaHei",
        )
        _add_text(
            s3, 2.82, 5.32, 3.90, 0.36, clean_sub.upper(),
            size=11.0, bold=True, color=accent_dark_mode, font="Consolas",
        )
        _add_text(
            s3, 0.82, 6.24, 6.00, 0.32,
            "深底反白标志  ·  Reversed Monochrome on Dark Surface",
            size=9.5, color=muted_dark, font="Microsoft YaHei",
        )

        # 右栏安全间距规范（1x 保护区）+ 4 条正确/误用禁区守则
        _add_rect(s3, 7.35, 1.35, 5.383, 2.02, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_rect(s3, 7.35, 1.35, 0.10, 2.02, accent)
        _add_text(s3, 7.62, 1.50, 4.90, 0.36, "安全间距规范 · 1x Clear Space", size=13.5, bold=True, color=ink_light)
        _add_text(
            s3, 7.62, 1.94, 4.90, 1.28,
            "• 标志四周必须预留不小于基准单元 1x（徽标高度的 25%）的净空保护区\n"
            "• 最小数字展示尺寸：图标 24×24px，横版主标宽 ≥ 120px\n"
            "• 最小印刷物理宽度：横版主标 ≥ 22mm，纯图形标 ≥ 10mm",
            size=10.5, color=muted_light, line_spacing=1.45,
        )

        _add_rect(s3, 7.35, 3.62, 5.383, 3.06, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_text(s3, 7.62, 3.78, 4.90, 0.36, "正确应用与误用禁区 · Do & Don't", size=13.5, bold=True, color=ink_light)
        rules = [
            ("✓ 推荐", accent, "在纯净浅纸底使用全彩主标，在深沉底色使用纯白反白标"),
            ("✓ 推荐", accent, "按原始纵横比等比缩放，优先调用矢量 SVG 与 2x 透明 PNG"),
            ("✕ 禁止", "#B42318", "严禁非等比拉伸、倾斜旋转、裁切徽标轮廓或压缩保护区"),
            ("✕ 禁止", "#B42318", "严禁擅自替换未授权色板、叠加发光描边或置于杂乱背景上"),
        ]
        for idx, (tag, tag_col, desc) in enumerate(rules):
            ry = 4.24 + idx * 0.58
            _add_rect(s3, 7.62, ry + 0.04, 0.86, 0.34, tag_col, rounded=True)
            _add_text(
                s3, 7.62, ry + 0.05, 0.86, 0.32, tag,
                size=9.5, bold=True, color="#FAF8F4", align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE,
            )
            _add_text(s3, 8.60, ry + 0.02, 3.96, 0.48, desc, size=10.0, color=ink_light, line_spacing=1.25)

        # ------------------------------------------------------------------
        # Slide 4: OKLCH 色彩体系与对比度矩阵 Color System
        # ------------------------------------------------------------------
        s4 = prs.slides.add_slide(blank)
        _set_slide_bg(s4, bg_light)
        _add_slide_header(s4, "03", "OKLCH 色彩体系与对比度矩阵", "OKLCH COLOR SYSTEM & CONTRAST")

        core_swatches = [
            _format_color_record("主强调色", "Primary Accent", accent),
            _format_color_record("深强调色", "Deep Accent", accent_dark),
            _format_color_record("纸面背景", "Paper Canvas", bg_light),
            _format_color_record("正文墨色", "Primary Ink", ink_light),
            _format_color_record("辅助墨灰", "Secondary Muted", muted_light),
        ]
        sw_w = 2.26
        sw_gap = 0.208
        for idx, rec in enumerate(core_swatches):
            sx = 0.60 + idx * (sw_w + sw_gap)
            _add_rect(s4, sx, 1.32, sw_w, 2.86, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s4, sx, 1.32, sw_w, 1.12, rec["hex"], line_hex=border_light, line_pt=0.85)
            _add_text(s4, sx + 0.14, 2.52, sw_w - 0.28, 0.32, rec["name"], size=12.0, bold=True, color=ink_light)
            _add_text(
                s4, sx + 0.14, 2.86, sw_w - 0.28, 1.20,
                f"HEX   {rec['hex']}\n{rec['rgb']}\n{rec['cmyk']}\n{rec['oklch']}",
                size=8.2, color=muted_light, font="Consolas", line_spacing=1.32,
            )

        # 动态标明实际渲染的 OKLCH 色阶数量与起止阶号（杜绝标题与实渲色块错配）
        scale_keys = [k for k in ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950") if k in accent_scale]
        if not scale_keys:
            scale_keys = ["100", "300", "500", "700", "900"]
        scale_title = f"OKLCH 主色 {len(scale_keys)} 阶明度色阶（{scale_keys[0]}–{scale_keys[-1]}）"
        _add_text(s4, 0.60, 4.34, 6.5, 0.30, scale_title, size=11.0, bold=True, color=ink_light)
        step_w = 12.133 / len(scale_keys)
        for idx, sk in enumerate(scale_keys):
            shx = nudge_away_from_tailwind(accent_scale.get(sk) or accent)
            bx = 0.60 + idx * step_w
            _add_rect(s4, bx, 4.66, step_w - 0.04, 0.58, shx, line_hex=border_light, line_pt=0.4)
            _add_text(
                s4, bx, 5.26, step_w - 0.04, 0.30, f"{sk}\n{shx}",
                size=7.0, color=muted_light, font="Consolas", align=PP_ALIGN.CENTER, line_spacing=1.08,
            )

        # 实算 WCAG 2.1 + APCA Lc 双标准通过徽章
        wcag_light = check_wcag_contrast(ink_light, bg_light)
        apca_light = check_apca_contrast(ink_light, bg_light, min_lc=60.0)
        wcag_dark = check_wcag_contrast(ink_dark, bg_dark)
        apca_dark = check_apca_contrast(ink_dark, bg_dark, min_lc=60.0)

        badge_cards = [
            (
                0.60,
                "浅色模式正文双标准核验（Light Mode）",
                f"WCAG 2.1: {wcag_light['ratio']:.2f}:1 ({'AAA' if wcag_light['aaa_pass'] else 'AA'})   |   "
                f"APCA |Lc|: {apca_light['abs_lc']:.1f} ({'PASS' if apca_light['ok'] else 'WARN'})",
                surface_light,
                ink_light,
                accent,
            ),
            (
                6.78,
                "深色模式正文双标准核验（Dark Mode）",
                f"WCAG 2.1: {wcag_dark['ratio']:.2f}:1 ({'AAA' if wcag_dark['aaa_pass'] else 'AA'})   |   "
                f"APCA |Lc|: {apca_dark['abs_lc']:.1f} ({'PASS' if apca_dark['ok'] else 'WARN'})",
                bg_dark,
                ink_dark,
                accent_dark_mode,
            ),
        ]
        for bx, b_title, b_metrics, b_bg, b_fg, b_acc in badge_cards:
            _add_rect(s4, bx, 5.74, 5.95, 1.02, b_bg, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s4, bx, 5.74, 0.10, 1.02, b_acc)
            _add_text(s4, bx + 0.24, 5.84, 5.50, 0.34, b_title, size=11.0, bold=True, color=b_fg)
            _add_text(s4, bx + 0.24, 6.24, 5.50, 0.36, b_metrics, size=10.5, bold=True, color=b_acc, font="Consolas")

        # ------------------------------------------------------------------
        # Slide 5: 排印字阶与空间秩序 Typography & Grid
        # ------------------------------------------------------------------
        s5 = prs.slides.add_slide(blank)
        _set_slide_bg(s5, bg_light)
        _add_slide_header(s5, "04", "排印字阶与空间秩序", "TYPOGRAPHY SCALE & 8PX GRID")

        # 左侧原生可编辑排印字阶规范表
        _add_text(s5, 0.60, 1.24, 7.20, 0.34, "排印字阶规范表（原生可编辑表格）", size=12.5, bold=True, color=ink_light)
        tbl_shape = s5.shapes.add_table(5, 4, Inches(0.60), Inches(1.66), Inches(7.25), Inches(4.85))
        tbl = tbl_shape.table
        col_widths = [Inches(1.65), Inches(1.25), Inches(1.05), Inches(3.30)]
        for ci, cw in enumerate(col_widths):
            tbl.columns[ci].width = cw

        rows_data = [
            ["层级 Role", "字号 Size", "行高", "推荐字体栈 Typeface"],
            ["Display\n展示主标", "42–52 pt", "1.15", "Noto Serif SC / Microsoft YaHei Bold"],
            ["Heading\n章节标题", "20–28 pt", "1.28", "Microsoft YaHei Bold"],
            ["Body\n正文排印", "11–14 pt", "1.55", "Microsoft YaHei Regular / PingFang SC"],
            ["Caption\n注脚与代码", "8.5–10 pt", "1.40", "Consolas / Cascadia Mono"],
        ]
        for r_idx, row_vals in enumerate(rows_data):
            for c_idx, val in enumerate(row_vals):
                cell = tbl.cell(r_idx, c_idx)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                if r_idx == 0:
                    cell.fill.fore_color.rgb = _rgb(accent_dark)
                else:
                    cell.fill.fore_color.rgb = _rgb(surface_light if r_idx % 2 == 1 else bg_light)
                tf = cell.text_frame
                tf.word_wrap = True
                p = tf.paragraphs[0]
                p.alignment = PP_ALIGN.LEFT
                run = p.add_run()
                run.text = val
                run.font.name = "Consolas" if (r_idx > 0 and c_idx in (1, 2)) else "Microsoft YaHei"
                run.font.size = Pt(10.5 if r_idx == 0 else 10.0)
                run.font.bold = (r_idx == 0 or c_idx == 0)
                run.font.color.rgb = _rgb("#FAF8F4" if r_idx == 0 else ink_light)

        # 右侧 8px 间距标尺可视化条形图
        _add_rect(s5, 8.15, 1.32, 4.583, 5.20, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
        _add_text(s5, 8.40, 1.50, 4.10, 0.36, "8px 空间网格与间距标尺", size=13.0, bold=True, color=ink_light)
        _add_text(s5, 8.40, 1.88, 4.10, 0.32, "所有卡片内边距与栏间距严格对齐 8px 倍数", size=9.5, color=muted_light)

        spacings = [
            ("xs", 4, "图标与紧凑标签间距"),
            ("sm", 8, "基础原子网格步进"),
            ("md", 16, "正文段落与控件内距"),
            ("lg", 24, "卡片内边距与栏间隙"),
            ("xl", 32, "模块区块视觉呼吸带"),
            ("2xl", 48, "页面外安全边距与留白"),
        ]
        max_bar_w = 2.45
        for idx, (tok, px, hint) in enumerate(spacings):
            sy = 2.42 + idx * 0.64
            _add_text(s5, 8.40, sy, 0.92, 0.32, f"{tok} {px}px", size=9.5, bold=True, color=ink_light, font="Consolas")
            bw = max(0.22, (px / 48.0) * max_bar_w)
            _add_rect(s5, 9.38, sy + 0.04, bw, 0.24, accent if px >= 16 else accent_mid, rounded=True)
            _add_text(s5, 8.40, sy + 0.30, 4.10, 0.26, hint, size=8.5, color=muted_light)

        # ------------------------------------------------------------------
        # Slide 6: 数据叙事与核心指标 Data Storytelling
        # ------------------------------------------------------------------
        s6 = prs.slides.add_slide(blank)
        _set_slide_bg(s6, bg_light)
        _add_slide_header(s6, "05", "数据叙事与核心指标", "DATA STORYTELLING & KPI")

        # 左侧高清图表展框
        _add_rect(s6, 0.60, 1.35, 7.95, 5.32, surface_light, line_hex=border_light, line_pt=0.9, rounded=True)
        if chart_img_paths:
            _add_picture_fit(s6, chart_img_paths[0], 0.80, 1.52, 7.55, 4.72)
            chart_cap = (
                f"数据源：{chart_img_paths[0].name}（原比例无变形嵌入）"
                if charts else f"自动生成：{clean_brand} 同源 OKLCH 商业趋势图（viz_editorial）"
            )
            _add_text(s6, 0.82, 6.32, 7.50, 0.28, chart_cap, size=8.8, color=muted_light, font="Microsoft YaHei")

        # 右侧 3 张原生可编辑 KPI / 高管洞察卡
        kpi_cards = [
            ("+28.5%", "核心触点品牌识别度提升", "统一 OKLCH 色板与几何徽标显著缩短认知路径", accent_dark),
            ("100%", "WCAG & APCA 双标准达标率", "浅/深双模式自动校验对比度，零 Tailwind 泄漏", accent),
            ("1 源 8 端", "全链路视觉交付复用效率", "同一套设计令牌直出规范书、名片、信纸与提案", accent_mid),
        ]
        for idx, (val, label, note, k_acc) in enumerate(kpi_cards):
            ky = 1.35 + idx * 1.84
            kpi_text_col = ensure_contrast(k_acc, surface_light, dark_bg=False, min_ratio=4.8)
            _add_rect(s6, 8.85, ky, 3.883, 1.64, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
            _add_rect(s6, 8.85, ky, 0.10, 1.64, k_acc)
            _add_text(s6, 9.10, ky + 0.14, 3.45, 0.54, val, size=24.0, bold=True, color=kpi_text_col, font="Consolas")
            _add_text(s6, 9.10, ky + 0.72, 3.45, 0.34, label, size=11.5, bold=True, color=ink_light)
            _add_text(s6, 9.10, ky + 1.08, 3.45, 0.46, note, size=9.2, color=muted_light, line_spacing=1.25)

        # ------------------------------------------------------------------
        # Slide 7: 商务 VI 物料应用实景 Collateral Showcase
        # ------------------------------------------------------------------
        s7 = prs.slides.add_slide(blank)
        _set_slide_bg(s7, bg_light)
        _add_slide_header(s7, "06", "商务 VI 物料应用实景", "BRAND COLLATERAL SHOWCASE")

        if collateral_cards:
            # 按真实宽高比精装排布（最多展示 4 项 2×2 网格）
            shown = collateral_cards[:4]
            grid_w = 5.88
            grid_h = 2.52
            gap_x = 0.373
            gap_y = 0.28
            for idx, (cap, img_p) in enumerate(shown):
                col = idx % 2
                row = idx // 2
                gx = 0.60 + col * (grid_w + gap_x)
                gy = 1.35 + row * (grid_h + gap_y)
                _add_rect(s7, gx, gy, grid_w, grid_h, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
                _add_picture_fit(s7, img_p, gx + 0.18, gy + 0.14, grid_w - 0.36, grid_h - 0.56)
                _add_text(
                    s7, gx + 0.18, gy + grid_h - 0.38, grid_w - 0.36, 0.30,
                    cap, size=9.5, bold=True, color=muted_light, align=PP_ALIGN.CENTER,
                )
        else:
            # 2×2 建筑感标准物料规范卡
            spec_cards = [
                (
                    "01 · 双面商务名片",
                    "90 × 54 mm  |  3mm 印前出血",
                    "• 300 DPI 超清正反面渲染 + 印前裁切线与套准标\n"
                    "• 正面深底全彩主标 + 背面浅底联络信息与 ISO 矢量 QR",
                    accent_dark,
                ),
                (
                    "02 · A4 企业官方信纸",
                    "210 × 297 mm  |  DOCX / PDF 同构",
                    "• 顶部 1.5pt 强调色底边页眉 + 左横标右等宽联络信息\n"
                    "• 页脚双端对齐细线版式，Word 与 PDF 视觉 100% 镜像一致",
                    accent,
                ),
                (
                    "03 · 双模式商务邮件签名",
                    "600px 响应式表格  |  零 CDN",
                    "• 自动适配浅色与深色邮件客户端（prefers-color-scheme）\n"
                    "• 通过 ui_audit 静态与真浏览器双模式 0 Error 验收",
                    accent_mid,
                ),
                (
                    "04 · 2:1 社媒与官网头图",
                    "1280 × 640 px  |  四周安全留白",
                    "• 品牌主徽标、口号标签与 OKLCH 四阶色阶标尺构图\n"
                    "• 同步导出全端图标包（SVG / 512 / Maskable / 多帧 ICO）",
                    accent_dark,
                ),
            ]
            grid_w = 5.88
            grid_h = 2.50
            gap_x = 0.373
            gap_y = 0.30
            for idx, (stitle, smeta, sdesc, sacc) in enumerate(spec_cards):
                col = idx % 2
                row = idx // 2
                gx = 0.60 + col * (grid_w + gap_x)
                gy = 1.38 + row * (grid_h + gap_y)
                _add_rect(s7, gx, gy, grid_w, grid_h, surface_light, line_hex=border_light, line_pt=0.85, rounded=True)
                _add_rect(s7, gx, gy, grid_w, 0.09, sacc)
                _add_text(s7, gx + 0.26, gy + 0.24, grid_w - 0.52, 0.38, stitle, size=14.0, bold=True, color=ink_light)
                _add_text(s7, gx + 0.26, gy + 0.66, grid_w - 0.52, 0.30, smeta, size=9.5, bold=True, color=sacc, font="Consolas")
                _add_text(s7, gx + 0.26, gy + 1.08, grid_w - 0.52, 1.22, sdesc, size=10.8, color=muted_light, line_spacing=1.5)

        # ------------------------------------------------------------------
        # Slide 8: 交付总结与联系我们 Closing
        # ------------------------------------------------------------------
        s8 = prs.slides.add_slide(blank)
        _set_slide_bg(s8, bg_dark)
        _add_rect(s8, 0.0, 0.0, 13.333, 0.10, accent_dark_mode)
        _add_slide_header(s8, "07", "交付总结与联系我们", "DELIVERY SUMMARY & CONTACT", dark=True)

        # 左侧纯白反白徽标 + 标语 + 原生可编辑联络卡
        _add_picture_fit(s8, mark_light_png, 0.65, 1.48, 1.08, 1.08)
        _add_text(s8, 1.94, 1.50, 6.40, 0.62, clean_brand, size=30.0, bold=True, color=ink_dark)
        _add_text(s8, 1.94, 2.16, 6.40, 0.56, clean_tag, size=12.0, color=muted_dark, line_spacing=1.35)

        _add_rect(s8, 0.65, 3.04, 7.75, 3.55, surface_dark, line_hex=border_dark, line_pt=0.9, rounded=True)
        _add_rect(s8, 0.65, 3.04, 0.10, 3.55, accent_dark_mode)
        _add_text(
            s8, 0.98, 3.24, 7.15, 0.44,
            f"{clean_person}   ·   {clean_title}",
            size=16.0, bold=True, color=ink_dark,
        )
        _add_rect(s8, 0.98, 3.78, 6.90, 0.015, border_dark)
        contact_lines = (
            f"TEL    {clean_phone}\n"
            f"MAIL   {clean_email}\n"
            f"WEB    {web_disp}\n"
            f"ADDR   {clean_addr}"
        )
        _add_text(
            s8, 0.98, 3.98, 7.15, 2.35, contact_lines,
            size=11.5, color=ink_dark, font="Consolas", line_spacing=1.75,
        )

        # 右侧浅底圆角框嵌入高清 ISO 矢量 QR 码 PNG
        _add_rect(s8, 8.85, 1.58, 3.85, 4.98, "#FAF8F4", line_hex=border_dark, line_pt=1.0, rounded=True)
        _add_picture_fit(s8, qr_png_path, 9.35, 1.96, 2.85, 2.85)
        _add_text(
            s8, 9.05, 5.02, 3.45, 0.40, "扫码访问品牌官网",
            size=13.0, bold=True, color=ink_light, align=PP_ALIGN.CENTER,
        )
        _add_text(
            s8, 9.05, 5.46, 3.45, 0.42, web_disp,
            size=10.0, bold=True, color=accent, font="Consolas", align=PP_ALIGN.CENTER,
        )
        _add_text(
            s8, 9.05, 5.94, 3.45, 0.38, "ISO/IEC 18004 矢量码",
            size=8.8, color=muted_light, align=PP_ALIGN.CENTER,
        )

        prs.save(str(out_path))

    return {
        "ok": True,
        "pptx": str(out_path),
        "slide_count": 8,
        "brand": clean_brand,
        "style": style_key,
        "palette": palette_name,
        "theme": {
            "accent": accent,
            "accent_dark": accent_dark,
            "bg_light": bg_light,
            "bg_dark": bg_dark,
        },
        "embedded_charts": embedded_charts,
        "embedded_collateral": embedded_collateral,
    }

def build_brand_release_package(
    brand: str,
    out_dir: Path | str,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    subtitle: str = "",
    tagline: str = "",
    person_name: str = "林知行",
    person_title: str = "品牌总监",
    phone: str = "+86 21 6880 1024",
    email: str = "hello@brand-studio.cn",
    website: str = "https://brand-studio.cn",
    address: str = "上海市徐汇区衡山路 128 号",
    include_deck: bool = True,
    include_portal: bool = True,
    include_guidelines_pdf: bool = True,
    include_collateral: bool = True,
    include_motion: bool = True,
    include_touchpoints: bool = False,
    motion_preset: str = "reveal",
    zip_name: str | None = None,
) -> dict[str, Any]:
    """企业级一键品牌发行打包器：统筹 8 大品牌交付目录、自动生成中文 BRAND_README.md 与全文件 SHA256SUMS.txt，并压缩校验发布 ZIP。"""
    import shutil
    import zipfile
    import brand_kit
    import qr_svg
    from _brand_guide._core import _format_color_record, generate_logo_suite
    from _brand_guide.delivery import _sha256_file, build_brand_motion, build_brand_touchpoints
    from _brand_guide.portal import build_brand_portal
    style_key = str(style or "").strip().lower()
    if style_key not in brand_kit.SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(brand_kit.SVG_STYLES)}")
    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in ALL_PALETTES:
        raise ValueError(f"未知策展色板 {palette_name!r}，可选：{', '.join(sorted(ALL_PALETTES.keys()))}")
    preset_key = str(motion_preset or "reveal").strip().lower()
    if preset_key not in MOTION_PRESETS:
        raise ValueError(f"未知动效预设 {motion_preset!r}，可选：{', '.join(MOTION_PRESETS)}")

    resolved_theme = resolve_theme(palette_name=pal_key) or build_poster_palette()
    tokens = build_semantic_tokens(resolved_theme["accent"])
    light_vars = build_mode_vars(tokens["light"], is_dark=False)

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_sub = (subtitle or "").strip() or "Visual Identity & Brand System"
    clean_tagline = (tagline or "").strip() or f"以清晰秩序与感知均匀色彩构筑 {clean_brand} 的长期品牌识别"
    clean_web = (website or "").strip() or "https://brand-studio.cn"
    clean_email = (email or "").strip() or "hello@brand-studio.cn"

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    release_dir = out_root / "brand_release"
    if release_dir.exists():
        shutil.rmtree(release_dir)
    release_dir.mkdir(parents=True, exist_ok=True)

    dir_01 = release_dir / "01_logo_suite"
    dir_02 = release_dir / "02_icon_pack"
    dir_03 = release_dir / "03_qr_branded"
    dir_04 = release_dir / "04_brand_motion"
    dir_05 = release_dir / "05_vi_guidelines"
    dir_06 = release_dir / "06_collateral"
    dir_07 = release_dir / "07_brand_deck"
    dir_08 = release_dir / "08_brand_portal"

    modules_out: dict[str, Any] = {}

    # 01: 品牌五变体 Logo 套件
    modules_out["01_logo_suite"] = generate_logo_suite(
        clean_brand,
        dir_01,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        theme=resolved_theme,
        export_png=True,
        tagline=clean_tagline,
    )

    # 02: 全端应用图标包
    modules_out["02_icon_pack"] = brand_kit.export_icon_pack(
        clean_brand,
        dir_02,
        style=style_key,
        palette_name=pal_key,
        theme=resolved_theme,
    )

    # 03: EC-H 嵌标品牌二维码
    dir_03.mkdir(parents=True, exist_ok=True)
    qr_svg_path = dir_03 / "brand-qr-ec-h.svg"
    modules_out["03_qr_branded"] = qr_svg.generate_qr_svg(
        clean_web,
        qr_svg_path,
        palette_name=pal_key,
        ec_level="H",
        logo_style=style_key,
        logo_brand=clean_brand,
    )

    # 04: 动态品牌微标（可选）
    if include_motion:
        modules_out["04_brand_motion"] = build_brand_motion(
            clean_brand,
            dir_04,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            preset=preset_key,
        )
    else:
        modules_out["04_brand_motion"] = None

    # 05: 出版级品牌 VI 规范书
    modules_out["05_vi_guidelines"] = build_brand_guidelines(
        clean_brand,
        dir_05,
        tagline=clean_tagline,
        style=style_key,
        palette_name=pal_key,
        subtitle=clean_sub,
        website=clean_web,
        contact=clean_email,
        export_pdf=include_guidelines_pdf,
        export_png=True,
        theme=resolved_theme,
    )

    # 06: 商务 VI 物料包（可选）
    if include_collateral:
        modules_out["06_collateral"] = build_brand_collateral(
            clean_brand,
            dir_06,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            include_icons=False,
            export_docx=True,
            export_pdf=True,
            theme=resolved_theme,
        )
    else:
        modules_out["06_collateral"] = None

    # 07: 8 页原生 .pptx 品牌提案（可选）
    deck_path: Path | None = None
    if include_deck:
        dir_07.mkdir(parents=True, exist_ok=True)
        deck_path = dir_07 / "brand-proposal.pptx"
        modules_out["07_brand_deck"] = build_brand_deck(
            clean_brand,
            deck_path,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            collateral_dir=dir_06 if include_collateral else None,
        )
    else:
        modules_out["07_brand_deck"] = None

    # 08: 离线企业品牌门户站（可选）
    if include_portal:
        modules_out["08_brand_portal"] = build_brand_portal(
            clean_brand,
            dir_08,
            style=style_key,
            palette_name=pal_key,
            subtitle=clean_sub,
            tagline=clean_tagline,
            person_name=person_name,
            person_title=person_title,
            phone=phone,
            email=clean_email,
            website=clean_web,
            address=address,
            collateral_dir=dir_06 if include_collateral else None,
            deck_path=deck_path,
            export_assets=True,
        )
    else:
        modules_out["08_brand_portal"] = None

    # 09: 六大商业触点展示墙（可选，默认关闭以保持既有 8 目录契约与速度）
    dir_09 = release_dir / "09_Touchpoints"
    if include_touchpoints:
        modules_out["09_Touchpoints"] = build_brand_touchpoints(
            clean_brand,
            dir_09,
            subtitle=clean_sub,
            style=style_key,
            palette_name=pal_key,
            website=clean_web,
            tagline=clean_tagline,
        )

    # 生成核心色彩规范速查表
    color_records = [
        _format_color_record("品牌主强调色 (Accent)", "主识别 / 关键行动", nudge_away_from_tailwind(resolved_theme["accent"])),
        _format_color_record("强调深阶 (Accent 700)", "悬停 / 深度标题", nudge_away_from_tailwind(resolved_theme["accent_scale"]["700"])),
        _format_color_record("强调浅阶 (Accent 100)", "徽章柔底 / 标签", nudge_away_from_tailwind(resolved_theme["accent_scale"]["100"])),
        _format_color_record("浅色画布底色 (BG)", "页面主背景", nudge_away_from_tailwind(light_vars["--bg"])),
        _format_color_record("卡片承载面 (Surface)", "内容卡片 / 展板", nudge_away_from_tailwind(light_vars["--surface"])),
        _format_color_record("正文主墨色 (Ink)", "标题与正文", nudge_away_from_tailwind(light_vars["--fg"])),
        _format_color_record("次级说明墨色 (Muted)", "注释与元数据", nudge_away_from_tailwind(light_vars["--fg-sec"])),
    ]

    def _count_files(d: Path) -> int:
        if not d.is_dir():
            return 0
        return sum(1 for p in d.rglob("*") if p.is_file())

    dir_specs = [
        ("01_logo_suite", "品牌五变体矢量 Logo 套件（SVG / 透明 PNG / OG 卡片 / tokens.css）", dir_01, True),
        ("02_icon_pack", "全端应用图标包（icon.svg / 512 / maskable / favicon.ico / manifest）", dir_02, True),
        ("03_qr_branded", "EC-H 30% 容错中心嵌标品牌矢量二维码（SVG）", dir_03, True),
        ("04_brand_motion", f"动态品牌微标（SVG 减动效兜底 / 循环 GIF / 无损 APNG / 6 帧审阅带，预设 {preset_key}）", dir_04, include_motion),
        ("05_vi_guidelines", "出版级品牌 VI 视觉识别规范书（离线双模式 HTML" + (" + A4 分页 PDF" if include_guidelines_pdf else "") + "）", dir_05, True),
        ("06_collateral", "商务 VI 物料包（3mm 出血名片 PDF / A4 信纸 DOCX+PDF / 邮件签名 / 社媒头图）", dir_06, include_collateral),
        ("07_brand_deck", "8 页原生可编辑 16:9 品牌与数据提案（.pptx）", dir_07, include_deck),
        ("08_brand_portal", "零 CDN 离线一站式企业品牌门户站（index.html + portal_manifest.json）", dir_08, include_portal),
    ]
    if include_touchpoints:
        dir_specs.append(
            ("09_Touchpoints", "六大真实商业触点高清展示墙（6 单图 + 2400×1500 总览墙 + touchpoints.html）", dir_09, True)
        )

    # 写出 BRAND_README.md
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    readme_lines = [
        f"# {clean_brand} · 企业级品牌视觉资产发行包",
        "",
        f"> 生成时间：{now_str} | 徽标风格：`{style_key}` | OKLCH 色板：`{pal_key}` | 动效预设：`{preset_key}`",
        "",
        f"- **品牌名称**：{clean_brand}",
        f"- **品牌副标题**：{clean_sub}",
        f"- **核心定位口号**：{clean_tagline}",
        f"- **官方网站**：{clean_web}",
        f"- **品牌联络**：{person_name}（{person_title}）· {clean_email} · {phone}",
        "",
        "## 一、核心 OKLCH / HEX / CMYK 色彩规范速查表",
        "",
        "| 色彩角色 | 用途说明 | HEX | RGB | OKLCH | 四色印刷 CMYK |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for rec in color_records:
        readme_lines.append(
            f"| {rec['name']} | {rec['role']} | `{rec['hex']}` | `{rec['rgb']}` | `{rec['oklch']}` | `{rec['cmyk']}` |"
        )

    readme_lines.extend([
        "",
        "## 二、8 大品牌交付目录清单",
        "",
        "| 目录 | 交付内容说明 | 状态 | 文件数 |",
        "| --- | --- | --- | --- |",
    ])
    for d_name, d_desc, d_path, enabled in dir_specs:
        status_str = "已生成" if enabled else "已跳过"
        cnt = _count_files(d_path) if enabled else 0
        readme_lines.append(f"| `{d_name}/` | {d_desc} | {status_str} | {cnt} |")

    readme_lines.extend([
        "",
        "## 三、完整性校验与使用边界声明",
        "",
        "1. **完整性校验**：本发行包根目录附带 `SHA256SUMS.txt`，记录除校验清单自身外全部交付文件的真实 SHA-256 哈希；解压后可执行 `sha256sum -c SHA256SUMS.txt` 或同等工具验证文件未被篡改。",
        "2. **零外链离线可用**：所有 HTML 规范书、品牌门户站、SVG 矢量标志与二维码均为 100% 离线自包含交付物，不依赖外部 CDN 或网络请求。",
        "3. **印刷与屏幕色彩边界**：数字屏幕交付物严格遵循 OKLCH 感知均匀令牌与 WCAG/APCA 对比度约束；CMYK 数值为标准四色印刷换算参考，大批量专色/胶印请以印厂打样为准。",
        "4. **动效无障碍规范**：`04_brand_motion/brand-motion.svg` 内置 `@media (prefers-reduced-motion: reduce)` 规则，在减动效系统环境下自动呈现清晰静态终态徽标。",
        "",
    ])
    readme_path = release_dir / "BRAND_README.md"
    readme_path.write_text("\n".join(readme_lines), encoding="utf-8")

    # 写出 SHA256SUMS.txt（覆盖 brand_release/ 内除自身外全部文件，按相对 POSIX 路径字典序）
    sums_path = release_dir / "SHA256SUMS.txt"
    hashed_files = sorted(
        (p for p in release_dir.rglob("*") if p.is_file() and p.resolve() != sums_path.resolve()),
        key=lambda p: p.relative_to(release_dir).as_posix(),
    )
    sum_lines = [
        f"{_sha256_file(p)}  {p.relative_to(release_dir).as_posix()}"
        for p in hashed_files
    ]
    sums_path.write_text("\n".join(sum_lines) + ("\n" if sum_lines else ""), encoding="utf-8")

    # 打包 ZIP 并校验完整性
    archive_name = (zip_name or "brand-release.zip").strip() or "brand-release.zip"
    if not archive_name.lower().endswith(".zip"):
        archive_name = f"{archive_name}.zip"
    zip_path = out_root / archive_name

    all_release_files = sorted(
        (p for p in release_dir.rglob("*") if p.is_file()),
        key=lambda p: p.relative_to(release_dir).as_posix(),
    )
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fpath in all_release_files:
            zf.write(fpath, arcname=fpath.relative_to(release_dir).as_posix())

    with zipfile.ZipFile(zip_path, mode="r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            raise RuntimeError(f"ZIP 压缩包完整性校验失败，损坏成员：{bad_member}")

    zip_sha256 = _sha256_file(zip_path)
    zip_bytes = zip_path.stat().st_size

    return {
        "ok": True,
        "brand": clean_brand,
        "style": style_key,
        "palette": pal_key,
        "release_dir": str(release_dir),
        "zip": str(zip_path),
        "zip_sha256": zip_sha256,
        "zip_bytes": zip_bytes,
        "readme": str(readme_path),
        "sha256sums": str(sums_path),
        "file_count": len(all_release_files),
        "modules": modules_out,
    }

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="yf-design v4.6.0 零 API 品牌五变体矢量 Logo 套件与出版级品牌 VI 规范书引擎",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_suite = sub.add_parser("suite", help="仅生成 6 份品牌矢量 SVG、tokens.css 与透明 PNG/OG 卡片")
    p_suite.add_argument("--brand", required=True, help="品牌名称（支持中英文与长名称）")
    p_suite.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_suite.add_argument("--style", choices=_SVG_STYLES, default="hexagon", help="几何原语风格")
    p_suite.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_suite.add_argument("--subtitle", default="", help="副标题")
    p_suite.add_argument("--tagline", default="", help="定位口号（用于 OG 社交卡片）")
    p_suite.add_argument("--no-png", action="store_true", help="跳过 Playwright 光栅化 PNG 导出")
    p_suite.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_guide = sub.add_parser("guidelines", help="生成完整五变体 Logo 套件 + 离线双模式 VI 手册 HTML + A4 分页 PDF")
    p_guide.add_argument("--brand", required=True, help="品牌名称（支持中英文与长名称）")
    p_guide.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_guide.add_argument("--query", default="", help="行业与品牌定位简报关键词")
    p_guide.add_argument("--tagline", default="", help="品牌核心口号")
    p_guide.add_argument("--style", choices=_SVG_STYLES, default="hexagon", help="几何原语风格")
    p_guide.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_guide.add_argument("--subtitle", default="", help="副标题")
    p_guide.add_argument("--website", default="https://example.org", help="品牌官网 URL（用于生成矢量 QR 码与样机）")
    p_guide.add_argument("--contact", default="hello@example.org", help="品牌联络邮箱")
    p_guide.add_argument("--no-pdf", action="store_true", help="跳过 A4 分页 PDF 导出")
    p_guide.add_argument("--no-png", action="store_true", help="跳过 PNG/OG 卡片光栅化")
    p_guide.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_col = sub.add_parser("collateral", help="生成商务 VI 物料包（双面名片+3mm出血PDF、A4信纸DOCX/PDF、邮件签名、2:1社媒头图与全端图标包）")
    p_col.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_col.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_col.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_col.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_col.add_argument("--subtitle", default="", help="副标题")
    p_col.add_argument("--tagline", default="", help="品牌口号")
    p_col.add_argument("--person-name", default="林知行", help="名片与签名姓名")
    p_col.add_argument("--person-title", default="设计总监 · Design Director", help="职位头衔")
    p_col.add_argument("--phone", default="+86 21 6800 2026", help="联系电话")
    p_col.add_argument("--email", default="studio@example.org", help="联络邮箱")
    p_col.add_argument("--website", default="https://example.org", help="品牌官网 URL")
    p_col.add_argument("--address", default="上海市徐汇区淮海中路 1024 号 12F", help="办公地址")
    p_col.add_argument("--bleed-mm", type=float, default=3.0, help="名片印刷出血毫米数（默认 3.0）")
    p_col.add_argument("--no-crop-marks", action="store_true", help="不绘制印前裁切线与套准标")
    p_col.add_argument("--no-icons", action="store_true", help="跳过全端图标包导出")
    p_col.add_argument("--no-docx", action="store_true", help="跳过 A4 信纸 DOCX 导出")
    p_col.add_argument("--no-pdf", action="store_true", help="跳过 A4 信纸 PDF 导出")
    p_col.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_deck = sub.add_parser("deck", help="生成 8 页原生可编辑 16:9 品牌与数据提案 PPTX")
    p_deck.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_deck.add_argument("--out", type=Path, required=True, help="输出 .pptx 路径")
    p_deck.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_deck.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_deck.add_argument("--subtitle", default="", help="英文副标题")
    p_deck.add_argument("--tagline", default="", help="品牌口号")
    p_deck.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_deck.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_deck.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_deck.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_deck.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_deck.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_deck.add_argument("--charts", default="", help="可选：逗号分隔的高清图表 PNG 路径（省略则自动生成 viz_editorial 商图）")
    p_deck.add_argument("--collateral-dir", type=Path, default=None, help="可选：商务 VI 物料目录路径")
    p_deck.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_portal = sub.add_parser("portal", help="生成零 CDN 离线一站式企业品牌门户站（Logo 中心 + OKLCH 色彩实验室 + 排印标尺 + EC-H 二维码 + 物料画廊）")
    p_portal.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_portal.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_portal.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_portal.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_portal.add_argument("--subtitle", default="", help="副标题")
    p_portal.add_argument("--tagline", default="", help="品牌口号")
    p_portal.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_portal.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_portal.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_portal.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_portal.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_portal.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_portal.add_argument("--collateral-dir", type=Path, default=None, help="可选：商务 VI 物料目录路径")
    p_portal.add_argument("--mockup-dir", type=Path, default=None, help="可选：3D 棚拍样机目录路径")
    p_portal.add_argument("--deck-path", type=Path, default=None, help="可选：8 页原生 .pptx 品牌提案路径")
    p_portal.add_argument("--no-assets", action="store_true", help="跳过 PNG/OG 卡片光栅化导出")
    p_portal.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_motion = sub.add_parser("motion", help="生成动态品牌微标（纯 CSS 动态矢量 SVG + 循环 GIF + 无损 APNG + 6 帧关键帧审阅带）")
    p_motion.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_motion.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_motion.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_motion.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_motion.add_argument("--subtitle", default="", help="副标题")
    p_motion.add_argument("--size-px", type=int, default=480, help="画布尺寸（128..1024，默认 480）")
    p_motion.add_argument("--fps", type=int, default=24, help="帧率（10..60，默认 24）")
    p_motion.add_argument("--duration-sec", type=float, default=2.0, help="循环时长秒数（0.5..6.0，默认 2.0）")
    p_motion.add_argument("--preset", choices=MOTION_PRESETS, default="reveal", help="动效预设（reveal / pulse / orbit）")
    p_motion.add_argument("--no-gif", action="store_true", help="跳过 GIF 导出")
    p_motion.add_argument("--no-apng", action="store_true", help="跳过 APNG 导出")
    p_motion.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_lottie = sub.add_parser("lottie", help="生成纯 Python Lottie v5.7.4 品牌动效 JSON 与离线预览页")
    p_lottie.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_lottie.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_lottie.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_lottie.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_lottie.add_argument("--preset", choices=LOTTIE_PRESETS, default="reveal", help="动效预设（reveal / pulse / orbit）")
    p_lottie.add_argument("--fps", type=int, default=30, help="帧率（10..60，默认 30）")
    p_lottie.add_argument("--duration-sec", type=float, default=2.4, help="循环时长秒数（0.5..10.0，默认 2.4）")
    p_lottie.add_argument("--size-px", type=int, default=512, help="画布尺寸（128..1024，默认 512）")
    p_lottie.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_pkg = sub.add_parser("package", help="一键打包企业级品牌视觉发行包（8 大交付目录 + BRAND_README.md + SHA256SUMS.txt + ZIP）")
    p_pkg.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_pkg.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_pkg.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_pkg.add_argument("--palette", default="warm-editorial", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_pkg.add_argument("--subtitle", default="", help="副标题")
    p_pkg.add_argument("--tagline", default="", help="品牌口号")
    p_pkg.add_argument("--person-name", default="林知行", help="联系人姓名")
    p_pkg.add_argument("--person-title", default="品牌总监", help="联系人职位")
    p_pkg.add_argument("--phone", default="+86 21 6880 1024", help="联系电话")
    p_pkg.add_argument("--email", default="hello@brand-studio.cn", help="联络邮箱")
    p_pkg.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_pkg.add_argument("--address", default="上海市徐汇区衡山路 128 号", help="办公地址")
    p_pkg.add_argument("--motion-preset", choices=MOTION_PRESETS, default="reveal", help="品牌动效预设")
    p_pkg.add_argument("--zip-name", default=None, help="自定义输出 ZIP 文件名（默认 brand-release.zip）")
    p_pkg.add_argument("--no-deck", action="store_true", help="跳过 8 页原生 .pptx 品牌提案")
    p_pkg.add_argument("--no-portal", action="store_true", help="跳过离线企业品牌门户站")
    p_pkg.add_argument("--no-guidelines-pdf", action="store_true", help="跳过 VI 规范书 A4 PDF 导出")
    p_pkg.add_argument("--no-collateral", action="store_true", help="跳过商务 VI 物料包")
    p_pkg.add_argument("--no-motion", action="store_true", help="跳过动态品牌微标")
    p_pkg.add_argument("--include-touchpoints", action="store_true", help="额外生成 09_Touchpoints/ 六大商业触点展示墙")
    p_pkg.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_tp = sub.add_parser("touchpoints", help="一键渲染品牌六大真实商业触点单图、2400×1500 总览展示墙与客户提案落地页")
    p_tp.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_tp.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_tp.add_argument("--subtitle", default="BRAND IDENTITY SYSTEM", help="副标题")
    p_tp.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_tp.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 策展色板")
    p_tp.add_argument("--website", default="https://brand-studio.cn", help="品牌官网 URL")
    p_tp.add_argument("--tagline", default="", help="品牌口号")
    p_tp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_comp = sub.add_parser("compliance", help="企业多媒介品牌合规巡检（HTML/CSS/SVG/PNG/JPG/PDF/DOCX）")
    p_comp.add_argument("target_dir", nargs="?", type=Path, default=None, help="待巡检交付物目录")
    p_comp.add_argument("--target-dir", dest="target_dir_opt", type=Path, default=None, help="待巡检交付物目录（可选具名参数）")
    p_comp.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 品牌色板")
    p_comp.add_argument("--brand", default="青瓷工坊", help="品牌名称")
    p_comp.add_argument("--allowed-fonts", default="", help="可选：逗号分隔的允许字体白名单")
    p_comp.add_argument("--max-delta-e", type=float, default=18.0, help="非品牌野色 ΔE76 容忍上限（默认 18.0）")
    p_comp.add_argument("--min-image-px", type=int, default=300, help="非图标位图最小边像素要求（默认 300）")
    p_comp.add_argument("--out-dir", type=Path, default=None, help="可选：报告输出目录（生成 JSON 与双模式 HTML）")
    p_comp.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_comp.add_argument("--strict", action="store_true", help="严格模式：当不可交付（无成功文件/有失败/未通过/有 P0）时返回退出码 1")
    p_comp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_st = sub.add_parser("stress-test", help="品牌徽标 6 维极限可读性压力测试卡（2400×1350）与 Figma/Penpot 令牌交换包")
    p_st.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_st.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_st.add_argument("--style", choices=_SVG_STYLES, default="golden-spiral", help="几何原语风格")
    p_st.add_argument("--palette", default="celadon-craft", choices=sorted(ALL_PALETTES.keys()), help="OKLCH 品牌色板")
    p_st.add_argument("--subtitle", default="", help="副标题")
    p_st.add_argument("--logo", type=Path, default=None, help="可选：外部自定义徽标 SVG 或透明 PNG 文件路径")
    p_st.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()

    raw_args = list(sys.argv[1:] if argv is None else argv)
    # 省略子命令时默认路由至 guidelines（保留 -h/--help 顶层帮助）
    if raw_args and raw_args[0] not in (
        "suite", "guidelines", "collateral", "deck", "portal",
        "motion", "lottie", "touchpoints", "package", "compliance", "stress-test", "-h", "--help",
    ):
        raw_args = ["guidelines", *raw_args]

    parser = _build_parser()
    args = parser.parse_args(raw_args)

    if args.cmd == "suite":
        from _brand_guide._core import generate_logo_suite
        res = generate_logo_suite(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            export_png=not args.no_png,
            tagline=args.tagline,
        )
    elif args.cmd == "collateral":
        res = build_brand_collateral(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            bleed_mm=args.bleed_mm,
            crop_marks=not args.no_crop_marks,
            include_icons=not args.no_icons,
            export_docx=not args.no_docx,
            export_pdf=not args.no_pdf,
        )
    elif args.cmd == "deck":
        chart_list = [Path(p.strip()) for p in str(args.charts or "").split(",") if p.strip()] or None
        res = build_brand_deck(
            args.brand,
            args.out,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            charts=chart_list,
            collateral_dir=args.collateral_dir,
        )
    elif args.cmd == "portal":
        from _brand_guide.portal import build_brand_portal
        res = build_brand_portal(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            collateral_dir=args.collateral_dir,
            mockup_dir=args.mockup_dir,
            deck_path=args.deck_path,
            export_assets=not args.no_assets,
        )
    elif args.cmd == "motion":
        from _brand_guide.delivery import build_brand_motion
        res = build_brand_motion(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            size_px=args.size_px,
            fps=args.fps,
            duration_sec=args.duration_sec,
            preset=args.preset,
            export_gif=not args.no_gif,
            export_apng=not args.no_apng,
        )
    elif args.cmd == "lottie":
        from _brand_guide.lottie_motion import build_brand_lottie
        res = build_brand_lottie(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            preset=args.preset,
            fps=args.fps,
            duration_sec=args.duration_sec,
            size_px=args.size_px,
        )
    elif args.cmd == "touchpoints":
        from _brand_guide.delivery import build_brand_touchpoints
        res = build_brand_touchpoints(
            args.brand,
            args.out_dir,
            subtitle=args.subtitle,
            style=args.style,
            palette_name=args.palette,
            website=args.website,
            tagline=args.tagline,
        )
    elif args.cmd == "compliance":
        t_dir = args.target_dir_opt or args.target_dir
        if t_dir is None:
            parser.error("compliance 子命令必须提供 target_dir 或 --target-dir")
        fonts_list = [f.strip() for f in str(args.allowed_fonts or "").split(",") if f.strip()] or None
        from _brand_guide.governance import audit_brand_compliance
        res = audit_brand_compliance(
            t_dir,
            palette_name=args.palette,
            brand_name=args.brand,
            allowed_fonts=fonts_list,
            max_delta_e=args.max_delta_e,
            min_image_px=args.min_image_px,
            out_dir=args.out_dir,
            sarif_out=args.sarif,
        )
    elif args.cmd == "stress-test":
        from _brand_guide.governance import build_brand_stress_test
        res = build_brand_stress_test(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            logo_path=args.logo,
        )
    elif args.cmd == "package":
        res = build_brand_release_package(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            include_deck=not args.no_deck,
            include_portal=not args.no_portal,
            include_guidelines_pdf=not args.no_guidelines_pdf,
            include_collateral=not args.no_collateral,
            include_motion=not args.no_motion,
            include_touchpoints=args.include_touchpoints,
            motion_preset=args.motion_preset,
            zip_name=args.zip_name,
        )
    else:
        res = build_brand_guidelines(
            args.brand,
            args.out_dir,
            query=args.query,
            tagline=args.tagline,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            website=args.website,
            contact=args.contact,
            export_pdf=not args.no_pdf,
            export_png=not args.no_png,
        )

    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        if args.cmd == "suite":
            print(f"已生成品牌五变体 Logo 套件：{res['out_dir']}（6 SVG / {len(res['pngs'])} PNG）")
        elif args.cmd == "collateral":
            print(f"已生成品牌商务 VI 物料包：{res['out_dir']}（manifest：{res['manifest']}）")
        elif args.cmd == "deck":
            print(f"已生成 {res['slide_count']} 页原生品牌提案 PPTX：{res['pptx']}")
        elif args.cmd == "portal":
            print(f"已生成离线企业品牌门户站：{res['index_html']}（manifest：{res['manifest']}）")
        elif args.cmd == "motion":
            print(f"已生成动态品牌微标（{res['preset']} / {res['frame_count']} 帧）：{res['svg']}")
        elif args.cmd == "lottie":
            print(f"已生成 Lottie v{res['lottie_version']} 品牌动效（{res['preset']} / {res['frame_count']} 帧）：{res['lottie_json']}")
        elif args.cmd == "touchpoints":
            print(f"已生成品牌六大商业触点展示墙：{res['wall_png']}（交互页：{res['html']}）")
        elif args.cmd == "compliance":
            verdict = res.get("verdict") or (
                "可交付" if res.get("deliverable") else ("检查不完整" if res.get("incomplete") else "未通过")
            )
            print(
                f"结论：{verdict} | 评分：{res['score']}/100（等级 {res['grade']}） | "
                f"成功={res['succeeded_files']} 失败={res['failed_files']} 跳过={res['skipped_files']} | "
                f"P0={res['p0_count']} P1={res['p1_count']}"
            )
        elif args.cmd == "stress-test":
            print(f"已生成徽标 6 维压力测试卡：{res['stress_test_png']}（综合评分 {res['overall_score']}/100）")
        elif args.cmd == "package":
            print(f"已打包企业级品牌发行包：{res['zip']}（{res['file_count']} 个文件 / {res['zip_bytes']} 字节）")
        else:
            print(f"已生成品牌 VI 规范书：{res['html']}" + (f" | PDF ({res['pdf_pages']} 页)：{res['pdf']}" if res.get("pdf") else ""))
    if args.cmd == "compliance" and args.strict:
        is_strict_ok = (
            bool(res.get("deliverable"))
            and int(res.get("succeeded_files", 0)) > 0
            and int(res.get("failed_files", 0)) == 0
            and bool(res.get("passed"))
            and int(res.get("p0_count", 0)) == 0
        )
        return 0 if is_strict_ok else 1
    return 0 if res.get("ok") else 1


def __getattr__(name: str) -> Any:
    if name in {"brand_kit", "qr_svg", "shutil", "zipfile"}:
        val = importlib.import_module(name)
        globals()[name] = val
        return val
    for mod_name, exports in (
        ("_brand_guide._core", _CORE_LAZY_EXPORTS),
        ("_brand_guide.portal", _PORTAL_LAZY_EXPORTS),
        ("_brand_guide.delivery", _DELIVERY_LAZY_EXPORTS),
        ("_brand_guide.lottie_motion", _LOTTIE_LAZY_EXPORTS),
        ("_brand_guide.governance", _GOVERNANCE_LAZY_EXPORTS),
    ):
        if name in exports:
            mod = importlib.import_module(mod_name)
            val = getattr(mod, name)
            globals()[name] = val
            return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    raise SystemExit(main())
