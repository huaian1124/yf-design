"""poster_factory 六渠道商业传播套件流水线（微信头图/视频封面/方图/竖屏海报/总览展板）。"""
from __future__ import annotations

import base64
from contextlib import nullcontext
import html
import json
import mimetypes
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aesthetic_audit
import brand_kit
import extract_palette
import palette
import poster
import qr_svg
from ._core import (
    PLATFORM_ALIASES,
    TEMPLATES,
    VDP_TEMPLATES,
    _XML_DECL_RE,
    _strip_xml_decl,
    _set_svg_dimensions,
    _ensure_contrast,
    resolve_poster_theme,
    _build_inline_qr_svg,
    _pick_accent_button_colors,
    _build_inline_brand_svg,
    _esc,
    _image_to_data_uri,
    _namespace_chart_svg,
    _render_embedded_editorial_chart,
    _collect_prepress_swatches,
    _normalize_meta,
    _normalize_metric_item,
    _normalize_metrics,
    _base_document,
    _build_studio_backdrop,
    _adapt_cta_without_qr,
    _split_highlight_item,
)

def _clip_campaign_text(text: str, max_chars: int) -> str:
    """按渠道画幅优雅截断过长文案，防止窄幅版面触发溢出或文字墙。"""
    cleaned = re.sub(r"\s+", " ", str(text or "").strip())
    if len(cleaned) <= max_chars:
        return cleaned
    return cleaned[: max(1, max_chars - 1)].rstrip("，。、,;； ") + "…"


def _resolve_campaign_colors(theme: dict[str, Any]) -> dict[str, str]:
    """基于统一 OKLCH 主题生成满足 WCAG 对比度且避开 Tailwind 裸色的渠道配色令牌。"""
    is_dark = str(theme.get("polarity") or "light").strip().lower() == "dark"
    bg = palette.nudge_away_from_tailwind(str(theme.get("bg") or ("#171614" if is_dark else "#F5F0E6")))
    raw_surface = str((theme.get("surfaces") or {}).get("surface_2") or bg)
    surface = palette.nudge_away_from_tailwind(raw_surface)
    raw_ink = str(theme.get("ink") or ("#F6F4EF" if is_dark else "#181614"))
    raw_muted = str((theme.get("semantic") or {}).get("text_secondary") or raw_ink)
    raw_accent = str(theme.get("accent") or "#99582A")
    raw_border = str((theme.get("semantic") or {}).get("border_subtle") or raw_accent)

    ink_bg = _ensure_contrast(raw_ink, bg, dark_bg=is_dark, min_ratio=7.0)
    ink_surf = _ensure_contrast(raw_ink, surface, dark_bg=is_dark, min_ratio=6.5)
    muted_bg = _ensure_contrast(raw_muted, bg, dark_bg=is_dark, min_ratio=4.85)
    muted_surf = _ensure_contrast(raw_muted, surface, dark_bg=is_dark, min_ratio=4.85)
    accent_bg = _ensure_contrast(raw_accent, bg, dark_bg=is_dark, min_ratio=4.85)
    accent_surf = _ensure_contrast(raw_accent, surface, dark_bg=is_dark, min_ratio=4.85)
    cta_bg, cta_fg = _pick_accent_button_colors(raw_accent, min_ratio=4.85)
    border = palette.nudge_away_from_tailwind(raw_border)

    return {
        "bg": bg,
        "surface": surface,
        "ink": ink_bg,
        "surface_ink": ink_surf,
        "muted": muted_bg,
        "surface_muted": muted_surf,
        "accent": palette.nudge_away_from_tailwind(raw_accent),
        "accent_ink": accent_bg,
        "surface_accent_ink": accent_surf,
        "cta_bg": cta_bg,
        "cta_fg": cta_fg,
        "pill_bg": ink_bg,
        "pill_fg": bg,
        "border": border,
    }


def _campaign_color_vars_css(colors: dict[str, str]) -> str:
    return (
        "    [data-yf-poster] {\n"
        f"      --camp-bg: {colors['bg']};\n"
        f"      --camp-surface: {colors['surface']};\n"
        f"      --camp-ink: {colors['ink']};\n"
        f"      --camp-surface-ink: {colors['surface_ink']};\n"
        f"      --camp-muted: {colors['muted']};\n"
        f"      --camp-surface-muted: {colors['surface_muted']};\n"
        f"      --camp-accent: {colors['accent']};\n"
        f"      --camp-accent-ink: {colors['accent_ink']};\n"
        f"      --camp-surface-accent-ink: {colors['surface_accent_ink']};\n"
        f"      --camp-cta-bg: {colors['cta_bg']};\n"
        f"      --camp-cta-fg: {colors['cta_fg']};\n"
        f"      --camp-pill-bg: {colors['pill_bg']};\n"
        f"      --camp-pill-fg: {colors['pill_fg']};\n"
        f"      --camp-border: {colors['border']};\n"
        "      background: var(--camp-bg);\n"
        "      color: var(--camp-ink);\n"
        "    }\n"
    )


def _render_campaign_wechat_header(
    *,
    brand: str,
    eyebrow: str,
    title: str,
    subtitle: str,
    price_tag: str,
    cta: str,
    crop_image: Path,
    palette_name: str | None,
    font_style: str,
    theme: dict[str, Any],
) -> str:
    """渠道 3：公众号头图 2.35:1（逻辑 900×383 @ 2x → 1800×766 px），不对称杂志分栏。"""
    colors = _resolve_campaign_colors(theme)
    crop_uri = _image_to_data_uri(crop_image)
    short_title = _clip_campaign_text(title.replace("\n", " "), 20)
    short_sub = _clip_campaign_text(subtitle, 38)
    short_eyebrow = _clip_campaign_text(eyebrow, 16)
    short_cta = _clip_campaign_text(_adapt_cta_without_qr(cta), 16)
    title_px = 36 if len(short_title) <= 10 else (30 if len(short_title) <= 15 else 25)

    price_html = (
        f'<span class="wh-price num" data-yf-edit="价格标">{_esc(_clip_campaign_text(price_tag, 14))}</span>'
        if price_tag
        else ""
    )
    sub_html = f'<p class="wh-sub" data-yf-edit="副标题">{_esc(short_sub)}</p>' if short_sub else ""
    css = _campaign_color_vars_css(colors) + f"""
    [data-yf-poster] {{
      display: grid;
      grid-template-columns: minmax(0, 56fr) minmax(0, 44fr);
      gap: 26px;
      padding: 24px 32px;
      align-items: stretch;
    }}
    .wh-copy {{
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: 18px;
      min-width: 0;
    }}
    .wh-top {{
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }}
    .wh-eyebrow {{
      display: inline-block;
      background: var(--camp-pill-bg);
      color: var(--camp-pill-fg);
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.12em;
      padding: 5px 12px;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .wh-price {{
      display: inline-block;
      background: var(--camp-cta-bg);
      color: var(--camp-cta-fg);
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      padding: 5px 12px;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .wh-mid {{
      display: flex;
      flex-direction: column;
      gap: 10px;
    }}
    .wh-title {{
      font-family: var(--font-display);
      font-size: {title_px}px;
      line-height: 1.18;
      font-weight: 700;
      color: var(--camp-ink);
      letter-spacing: 0.02em;
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .wh-bar {{
      width: 48px;
      height: 4px;
      border-radius: 999px;
      background: var(--camp-accent);
    }}
    .wh-sub {{
      font-size: 14px;
      line-height: 1.55;
      color: var(--camp-muted);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .wh-foot {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding-top: 12px;
      margin-top: 2px;
      border-top: 1.5px solid var(--camp-border);
    }}
    .wh-brand {{
      font-size: 13px;
      font-weight: 700;
      letter-spacing: 0.08em;
      color: var(--camp-ink);
    }}
    .wh-cta {{
      font-size: 13px;
      font-weight: 700;
      color: var(--camp-accent-ink);
      letter-spacing: 0.04em;
    }}
    .wh-media {{
      background: transparent;
      border: none;
      border-radius: 16px;
      padding: 0;
      display: flex;
      align-items: center;
      justify-content: center;
      overflow: hidden;
    }}
    .wh-media img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      object-position: center;
      border-radius: 16px;
      display: block;
    }}
    """
    body = f"""    <section class="wh-copy" data-yf-layer="左栏排印">
      <div class="wh-top">
        <span class="wh-eyebrow" data-yf-edit="眉标">{_esc(short_eyebrow)}</span>
        {price_html}
      </div>
      <div class="wh-mid">
        <h1 class="wh-title" data-yf-edit="主标题">{_esc(short_title)}</h1>
        <div class="wh-bar"></div>
        {sub_html}
      </div>
      <footer class="wh-foot">
        <span class="wh-brand" data-yf-edit="品牌落款">{_esc(_clip_campaign_text(brand, 18))}</span>
        <span class="wh-cta" data-yf-edit="行动提示">{_esc(short_cta)}</span>
      </footer>
    </section>
    <figure class="wh-media" data-yf-layer="右栏主图" style="margin:0;">
      <img src="{crop_uri}" alt="{_esc(short_title)}">
    </figure>"""
    return _base_document(
        page_title=f"{brand} · 公众号头图",
        palette_name=palette_name,
        font_style=font_style,
        aria_label="公众号头图 2.35:1",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_campaign_video_cover(
    *,
    brand: str,
    brand_style: str,
    eyebrow: str,
    title: str,
    subtitle: str,
    highlights: list[str],
    price_tag: str,
    cta: str,
    crop_image: Path,
    palette_name: str | None,
    font_style: str,
    theme: dict[str, Any],
) -> str:
    """渠道 4：B 站 / YouTube 16:9 封面（1920×1080 px），大字冲击力 + 3 行完整编辑卖点 + 竖向友好右摄影窗。"""
    colors = _resolve_campaign_colors(theme)
    crop_uri = _image_to_data_uri(crop_image)
    short_title = _clip_campaign_text(title.replace("\n", " "), 18)
    short_sub = _clip_campaign_text(subtitle, 48)
    short_eyebrow = _clip_campaign_text(eyebrow, 16)
    short_cta = _clip_campaign_text(_adapt_cta_without_qr(cta), 16)
    title_px = 86 if len(short_title) <= 8 else (80 if len(short_title) <= 12 else 72)

    brand_svg = _build_inline_brand_svg(
        brand, palette_name, style=brand_style, width=216, height=58, theme=theme
    )
    hl_items = [str(h).strip() for h in highlights[:3] if str(h).strip()]
    hl_html = "\n".join(
        f'        <div class="vc-bullet" data-yf-edit="亮点{i}">{_esc(item)}</div>'
        for i, item in enumerate(hl_items, start=1)
    )
    price_html = (
        f'<span class="vc-price num" data-yf-edit="价格锚点">{_esc(_clip_campaign_text(price_tag, 16))}</span>'
        if price_tag
        else ""
    )
    sub_html = f'<p class="vc-sub" data-yf-edit="副标题">{_esc(short_sub)}</p>' if short_sub else ""
    css = _campaign_color_vars_css(colors) + f"""
    [data-yf-poster] {{
      display: grid;
      grid-template-columns: minmax(0, 54fr) minmax(0, 46fr);
      gap: 48px;
      padding: 54px 64px;
      align-items: stretch;
    }}
    .vc-left {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      gap: 24px;
      min-width: 0;
    }}
    .vc-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 18px;
    }}
    .vc-eyebrow {{
      display: inline-block;
      background: var(--camp-pill-bg);
      color: var(--camp-pill-fg);
      border-radius: 999px;
      font-size: 21px;
      font-weight: 700;
      letter-spacing: 0.1em;
      padding: 10px 22px;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .vc-hero {{
      display: flex;
      flex-direction: column;
      gap: 18px;
    }}
    .vc-title {{
      font-family: var(--font-display);
      font-size: {title_px}px;
      line-height: 1.12;
      font-weight: 800;
      color: var(--camp-ink);
      letter-spacing: 0.02em;
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .vc-bar {{
      width: 96px;
      height: 6px;
      border-radius: 999px;
      background: var(--camp-accent);
    }}
    .vc-sub {{
      font-size: 26px;
      line-height: 1.48;
      color: var(--camp-muted);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .vc-bullets {{
      display: flex;
      flex-direction: column;
      gap: 14px;
    }}
    .vc-bullet {{
      background: var(--camp-surface);
      color: var(--camp-surface-ink);
      border-left: 5px solid var(--camp-accent);
      border-radius: 0 12px 12px 0;
      padding: 13px 20px;
      font-size: 22px;
      font-weight: 600;
      line-height: 1.42;
      word-break: normal;
      overflow-wrap: break-word;
    }}
    .vc-actions {{
      display: flex;
      align-items: center;
      gap: 20px;
      flex-wrap: wrap;
      padding-top: 20px;
      border-top: 2px solid var(--camp-border);
    }}
    .vc-price {{
      display: inline-block;
      background: var(--camp-cta-bg);
      color: var(--camp-cta-fg);
      border-radius: 14px;
      padding: 14px 28px;
      font-size: 28px;
      font-weight: 800;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .vc-cta {{
      display: inline-block;
      background: var(--camp-pill-bg);
      color: var(--camp-pill-fg);
      border-radius: 14px;
      padding: 15px 28px;
      font-size: 25px;
      font-weight: 700;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .vc-right {{
      background: var(--camp-surface);
      border: 1.5px solid var(--camp-border);
      border-radius: 24px;
      padding: 0;
      overflow: hidden;
      display: flex;
      align-items: center;
      justify-content: center;
      min-height: 0;
    }}
    .vc-right img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      object-position: center;
      display: block;
    }}
    """
    body = f"""    <section class="vc-left" data-yf-layer="左栏信息区">
      <header class="vc-top">
        <div class="brand-safe-box">{brand_svg}</div>
        <span class="vc-eyebrow" data-yf-edit="眉标">{_esc(short_eyebrow)}</span>
      </header>
      <div class="vc-hero">
        <h1 class="vc-title" data-yf-edit="主标题">{_esc(short_title)}</h1>
        <div class="vc-bar"></div>
        {sub_html}
      </div>
      <div class="vc-bullets" data-yf-layer="核心亮点">
{hl_html}
      </div>
      <footer class="vc-actions" data-yf-layer="价格与行动">
        {price_html}
        <span class="vc-cta" data-yf-edit="行动提示">{_esc(short_cta)}</span>
      </footer>
    </section>
    <figure class="vc-right" data-yf-layer="右栏摄影画框" style="margin:0;">
      <img src="{crop_uri}" alt="{_esc(short_title)}">
    </figure>"""
    return _base_document(
        page_title=f"{brand} · 视频封面 16:9",
        palette_name=palette_name,
        font_style=font_style,
        aria_label="B 站 / YouTube 16:9 封面",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_campaign_social_square(
    *,
    brand: str,
    brand_style: str,
    eyebrow: str,
    title: str,
    subtitle: str,
    price_tag: str,
    cta: str,
    crop_image: Path,
    palette_name: str | None,
    font_style: str,
    theme: dict[str, Any],
) -> str:
    """渠道 5：社媒 1:1 方卡（1080×1080 px），左右双栏画廊构图：左竖向摄影窗 + 右干净排印区。"""
    colors = _resolve_campaign_colors(theme)
    crop_uri = _image_to_data_uri(crop_image)
    short_title = _clip_campaign_text(title.replace("\n", " "), 16)
    short_sub = _clip_campaign_text(subtitle, 46)
    short_eyebrow = _clip_campaign_text(eyebrow, 16)
    short_cta = _clip_campaign_text(_adapt_cta_without_qr(cta), 14)
    title_px = 54 if len(short_title) <= 8 else (46 if len(short_title) <= 12 else 40)

    brand_svg = _build_inline_brand_svg(
        brand, palette_name, style=brand_style, width=180, height=48, theme=theme
    )
    price_html = (
        f'<div class="sq-price num" data-yf-edit="价格锚点">{_esc(_clip_campaign_text(price_tag, 14))}</div>'
        if price_tag
        else ""
    )
    sub_html = f'<p class="sq-sub" data-yf-edit="副标题">{_esc(short_sub)}</p>' if short_sub else ""
    css = _campaign_color_vars_css(colors) + f"""
    [data-yf-poster] {{
      display: grid;
      grid-template-columns: 480px minmax(0, 1fr);
      gap: 40px;
      padding: 52px;
      align-items: stretch;
    }}
    .sq-stage {{
      width: 100%;
      height: 100%;
      background: var(--camp-surface);
      border: 1.5px solid var(--camp-border);
      border-radius: 22px;
      overflow: hidden;
    }}
    .sq-stage img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      object-position: center;
      display: block;
    }}
    .sq-right {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 14px 0;
      gap: 24px;
      min-width: 0;
    }}
    .sq-head {{
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 16px;
    }}
    .sq-eyebrow {{
      display: inline-block;
      background: var(--camp-pill-bg);
      color: var(--camp-pill-fg);
      border-radius: 999px;
      font-size: 18px;
      font-weight: 700;
      letter-spacing: 0.1em;
      padding: 8px 18px;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .sq-copy {{
      display: flex;
      flex-direction: column;
      gap: 18px;
      min-width: 0;
    }}
    .sq-title {{
      font-family: var(--font-display);
      font-size: {title_px}px;
      line-height: 1.16;
      font-weight: 800;
      color: var(--camp-ink);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .sq-bar {{
      width: 68px;
      height: 5px;
      border-radius: 999px;
      background: var(--camp-accent);
    }}
    .sq-sub {{
      font-size: 22px;
      line-height: 1.56;
      color: var(--camp-muted);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .sq-bottom {{
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 20px;
      padding-top: 24px;
      border-top: 2px solid var(--camp-border);
    }}
    .sq-price {{
      font-family: var(--font-display);
      font-size: 38px;
      font-weight: 800;
      color: var(--camp-accent-ink);
      line-height: 1.15;
      letter-spacing: 0.02em;
    }}
    .sq-cta {{
      display: inline-block;
      background: var(--camp-cta-bg);
      color: var(--camp-cta-fg);
      border-radius: 14px;
      padding: 15px 30px;
      font-size: 22px;
      font-weight: 700;
      line-height: 1.25;
      white-space: nowrap;
    }}
    """
    body = f"""    <figure class="sq-stage" data-yf-layer="左栏摄影画框" style="margin:0;">
      <img src="{crop_uri}" alt="{_esc(short_title)}">
    </figure>
    <section class="sq-right" data-yf-layer="右栏排印区">
      <header class="sq-head">
        <div class="brand-safe-box">{brand_svg}</div>
        <span class="sq-eyebrow" data-yf-edit="眉标">{_esc(short_eyebrow)}</span>
      </header>
      <div class="sq-copy">
        <h1 class="sq-title" data-yf-edit="主标题">{_esc(short_title)}</h1>
        <div class="sq-bar"></div>
        {sub_html}
      </div>
      <footer class="sq-bottom" data-yf-layer="价格与行动">
        {price_html}
        <span class="sq-cta" data-yf-edit="行动提示">{_esc(short_cta)}</span>
      </footer>
    </section>"""
    return _base_document(
        page_title=f"{brand} · 社媒方卡 1:1",
        palette_name=palette_name,
        font_style=font_style,
        aria_label="社媒 1:1 方卡",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_campaign_mobile_story(
    *,
    brand: str,
    brand_style: str,
    eyebrow: str,
    title: str,
    subtitle: str,
    highlights: list[str],
    price_tag: str,
    cta: str,
    qr_url: str,
    crop_image: Path,
    palette_name: str | None,
    font_style: str,
    theme: dict[str, Any],
) -> str:
    """渠道 6：手机开屏 / Story 9:16（1080×1920 px），左上品牌避让跳过热区 + 860px 主图 + 3 行全宽卖点 + 统一底栏。"""
    colors = _resolve_campaign_colors(theme)
    crop_uri = _image_to_data_uri(crop_image)
    short_title = _clip_campaign_text(title.replace("\n", " "), 18)
    short_sub = _clip_campaign_text(subtitle, 46)
    clean_eyebrow = str(eyebrow or "").strip()
    if brand and clean_eyebrow.startswith(brand):
        clean_eyebrow = clean_eyebrow[len(brand) :].lstrip(" ·-—|:：").strip() or "新品首发"
    short_eyebrow = _clip_campaign_text(clean_eyebrow, 16)
    eff_story_cta = cta if qr_url else _adapt_cta_without_qr(cta)
    short_cta = _clip_campaign_text(eff_story_cta, 16)
    title_px = 68 if len(short_title) <= 10 else (56 if len(short_title) <= 14 else 48)

    brand_svg = _build_inline_brand_svg(
        brand, palette_name, style=brand_style, width=188, height=50, theme=theme
    )
    raw_hls = [str(h).strip() for h in highlights[:3] if str(h).strip()]
    card_rows: list[str] = []
    for i, raw_h in enumerate(raw_hls, start=1):
        parts = _split_highlight_item(raw_h)
        h_title = _esc(parts["title"])
        h_desc = _esc(parts.get("desc", ""))
        desc_el = f'<span class="st-card-desc">{h_desc}</span>' if h_desc else ""
        card_rows.append(
            f'        <div class="st-card">'
            f'<span class="st-num num" data-yf-edit="卖点序号{i}">{i:02d}</span>'
            f'<div class="st-card-body" data-yf-edit="卖点{i}">'
            f'<strong class="st-card-title">{h_title}</strong>'
            f"{desc_el}"
            f"</div>"
            f"</div>"
        )
    hl_cards_html = "\n".join(card_rows)
    qr_html = ""
    if qr_url:
        qr_svg_txt = _build_inline_qr_svg(qr_url, palette_name, px=104, theme=theme)
        qr_html = (
            f'<div class="qr-safe-box st-qr" data-yf-layer="二维码">'
            f'<div class="qr-frame">{qr_svg_txt}</div>'
            f'<span class="st-qr-cap" data-yf-edit="扫码提示">扫码探索</span>'
            f"</div>"
        )
    price_html = (
        f'<span class="st-price num" data-yf-edit="价格锚点">{_esc(_clip_campaign_text(price_tag, 16))}</span>'
        if price_tag
        else ""
    )
    sub_html = f'<p class="st-sub" data-yf-edit="副标题">{_esc(short_sub)}</p>' if short_sub else ""
    css = _campaign_color_vars_css(colors) + f"""
    [data-yf-poster] {{
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: 46px 52px;
      gap: 22px;
    }}
    .st-top {{
      display: flex;
      align-items: center;
      justify-content: flex-start;
      gap: 18px;
      flex-shrink: 0;
    }}
    .st-eyebrow-text {{
      font-size: 20px;
      font-weight: 700;
      letter-spacing: 0.1em;
      color: var(--camp-accent-ink);
      white-space: nowrap;
    }}
    .st-hero {{
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .st-title {{
      font-family: var(--font-display);
      font-size: {title_px}px;
      line-height: 1.13;
      font-weight: 800;
      color: var(--camp-ink);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .st-bar {{
      width: 84px;
      height: 6px;
      border-radius: 999px;
      background: var(--camp-accent);
    }}
    .st-sub {{
      font-size: 24px;
      line-height: 1.46;
      color: var(--camp-muted);
      word-break: keep-all;
      overflow-wrap: break-word;
    }}
    .st-stage {{
      height: 860px;
      flex-shrink: 0;
      background: var(--camp-surface);
      border: 1.5px solid var(--camp-border);
      border-radius: 24px;
      padding: 0;
      overflow: hidden;
    }}
    .st-stage img {{
      width: 100%;
      height: 100%;
      object-fit: cover;
      object-position: center;
      display: block;
    }}
    .st-cards {{
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .st-card {{
      background: var(--camp-surface);
      border: 1.5px solid var(--camp-border);
      border-left: 5px solid var(--camp-accent);
      border-radius: 16px;
      padding: 16px 22px;
      display: flex;
      align-items: center;
      gap: 20px;
    }}
    .st-num {{
      font-family: var(--font-display);
      font-size: 26px;
      font-weight: 800;
      color: var(--camp-surface-accent-ink);
      line-height: 1;
      min-width: 40px;
      flex-shrink: 0;
    }}
    .st-card-body {{
      display: flex;
      flex-direction: column;
      gap: 4px;
      min-width: 0;
    }}
    .st-card-title {{
      font-size: 23px;
      line-height: 1.35;
      font-weight: 700;
      color: var(--camp-surface-ink);
      word-break: normal;
      overflow-wrap: break-word;
    }}
    .st-card-desc {{
      font-size: 19px;
      line-height: 1.4;
      font-weight: 500;
      color: var(--camp-surface-muted);
      word-break: normal;
      overflow-wrap: break-word;
    }}
    .st-foot {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 22px;
      background: var(--camp-surface);
      border: 1.5px solid var(--camp-border);
      border-radius: 20px;
      padding: 20px 26px;
    }}
    .st-cta-group {{
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 12px;
    }}
    .st-price {{
      display: inline-block;
      background: var(--camp-cta-bg);
      color: var(--camp-cta-fg);
      border-radius: 12px;
      padding: 10px 22px;
      font-size: 28px;
      font-weight: 800;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .st-cta {{
      display: inline-block;
      background: var(--camp-pill-bg);
      color: var(--camp-pill-fg);
      border-radius: 12px;
      padding: 13px 26px;
      font-size: 23px;
      font-weight: 700;
      line-height: 1.25;
      white-space: nowrap;
    }}
    .st-qr {{
      background: var(--camp-bg);
      border-color: var(--camp-border);
    }}
    .st-qr-cap {{
      font-size: 16px;
      font-weight: 700;
      color: var(--camp-ink);
    }}
    """
    body = f"""    <header class="st-top" data-yf-layer="顶部标识">
      <div class="brand-safe-box">{brand_svg}</div>
      <span class="st-eyebrow-text" data-yf-edit="眉标">{_esc(short_eyebrow)}</span>
    </header>
    <section class="st-hero" data-yf-layer="开屏主标">
      <h1 class="st-title" data-yf-edit="主标题">{_esc(short_title)}</h1>
      <div class="st-bar"></div>
      {sub_html}
    </section>
    <figure class="st-stage" data-yf-layer="视觉主框" style="margin:0;">
      <img src="{crop_uri}" alt="{_esc(short_title)}">
    </figure>
    <section class="st-cards" data-yf-layer="三卖点卡片">
{hl_cards_html}
    </section>
    <footer class="st-foot" data-yf-layer="底部行动与扫码">
      <div class="st-cta-group">
        {price_html}
        <span class="st-cta" data-yf-edit="行动提示">{_esc(short_cta)}</span>
      </div>
      {qr_html}
    </footer>"""
    return _base_document(
        page_title=f"{brand} · 手机开屏 9:16",
        palette_name=palette_name,
        font_style=font_style,
        aria_label="手机开屏 / Story 9:16",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _load_overview_font(size: int):
    """通过 _common.find_system_font 加载中文字体，保证总览拼图中文锐利零方块乱码。"""
    from PIL import ImageFont
    import _common

    font_path = _common.find_system_font(cjk=True) or _common.find_system_font(cjk=False)
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def _build_campaign_overview(
    channels_ordered: list[dict[str, Any]],
    out_path: Path,
    *,
    brand: str,
    title: str,
    palette_label: str,
    grade_preset: str,
    tac_report: dict[str, Any] | None,
) -> Path:
    """使用 Pillow 合成 2400×1600 高清 3×2 商业传播家族总览拼图。"""
    from PIL import Image, ImageDraw

    W, H = 2400, 1600
    bg_color = (244, 239, 230)      # 柔和暖纸展板底色
    card_bg = (252, 251, 248)
    mat_bg = (234, 228, 217)
    border_col = (214, 206, 192)
    ink_col = (28, 25, 22)
    muted_col = (102, 95, 86)

    board = Image.new("RGB", (W, H), bg_color)
    draw = ImageDraw.Draw(board)

    font_h1 = _load_overview_font(38)
    font_meta = _load_overview_font(22)
    font_badge = _load_overview_font(20)
    font_card_title = _load_overview_font(24)
    font_card_dim = _load_overview_font(19)

    # 顶部总标题栏
    header_h = 168
    draw.rectangle((0, 0, W, header_h), fill=(249, 246, 240))
    draw.line((48, header_h, W - 48, header_h), fill=border_col, width=2)

    title_line = _clip_campaign_text(f"{brand} · {title.replace(chr(10), ' ')}", 42)
    draw.text((56, 36), title_line, fill=ink_col, font=font_h1)
    meta_line = f"6 渠道商业传播家族总览  ·  调色预设：{grade_preset}  ·  色板：{palette_label}"
    draw.text((56, 98), meta_line, fill=muted_col, font=font_meta)

    # 右上角 TAC 状态徽章（保持 PASS 与数值口径完全自洽）
    if tac_report is not None:
        tac_ok = bool(tac_report.get("ok", True))
        tac_max = float(tac_report.get("max_tac_pct", 0.0))
        tac_p99 = float(tac_report.get("p99_tac_pct", tac_max))
        tac_limit = float(tac_report.get("max_tac_limit_pct", 300.0))
        if tac_ok and tac_max > tac_limit:
            tac_label = f"TAC PASS · P99 {tac_p99:.1f}%"
        else:
            tac_label = f"TAC {'PASS' if tac_ok else 'WARN'} · MAX {tac_max:.1f}%"
        badge_fill = (32, 102, 68) if tac_ok else (166, 86, 26)
    else:
        tac_label = "TAC CHECK SKIPPED"
        badge_fill = (94, 98, 104)

    tb = draw.textbbox((0, 0), tac_label, font=font_badge)
    tw_b = tb[2] - tb[0]
    th_b = tb[3] - tb[1]
    bx1 = W - 56
    bx0 = bx1 - tw_b - 44
    by0 = 56
    by1 = by0 + th_b + 26
    draw.rounded_rectangle((bx0, by0, bx1, by1), radius=12, fill=badge_fill)
    draw.text((bx0 + 22, by0 + 11), tac_label, fill=(250, 248, 244), font=font_badge)

    # 3×2 精装卡片网格
    margin_x = 56
    top_y = header_h + 32
    gap_x = 34
    gap_y = 30
    cols, rows = 3, 2
    card_w = (W - 2 * margin_x - (cols - 1) * gap_x) // cols
    card_h = (H - top_y - 44 - (rows - 1) * gap_y) // rows
    card_head_h = 62

    for idx, ch in enumerate(channels_ordered[:6]):
        r = idx // cols
        c = idx % cols
        x0 = margin_x + c * (card_w + gap_x)
        y0 = top_y + r * (card_h + gap_y)
        x1 = x0 + card_w
        y1 = y0 + card_h

        draw.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=card_bg, outline=border_col, width=2)
        draw.line((x0 + 18, y0 + card_head_h, x1 - 18, y0 + card_head_h), fill=border_col, width=1)

        ch_title = f"{idx + 1:02d} · {ch['label']}"
        dim_txt = f"{ch['width']}×{ch['height']} ({ch['aspect']})"
        draw.text((x0 + 22, y0 + 17), ch_title, fill=ink_col, font=font_card_title)
        db = draw.textbbox((0, 0), dim_txt, font=font_card_dim)
        draw.text((x1 - 22 - (db[2] - db[0]), y0 + 21), dim_txt, fill=muted_col, font=font_card_dim)

        # 内嵌展示衬底与真实比例缩略图
        well_x0 = x0 + 20
        well_y0 = y0 + card_head_h + 16
        well_x1 = x1 - 20
        well_y1 = y1 - 20
        draw.rounded_rectangle((well_x0, well_y0, well_x1, well_y1), radius=10, fill=mat_bg)

        img_path = Path(str(ch["path"]))
        if img_path.is_file():
            with Image.open(img_path) as opened:
                im = opened.convert("RGB")
            pad = 16
            max_w = max(16, (well_x1 - well_x0) - 2 * pad)
            max_h = max(16, (well_y1 - well_y0) - 2 * pad)
            ratio = min(max_w / max(1, im.width), max_h / max(1, im.height))
            nw = max(1, int(round(im.width * ratio)))
            nh = max(1, int(round(im.height * ratio)))
            thumb = im.resize((nw, nh), Image.Resampling.LANCZOS)
            px = well_x0 + (well_x1 - well_x0 - nw) // 2
            py = well_y0 + (well_y1 - well_y0 - nh) // 2
            board.paste(thumb, (px, py))
            draw.rectangle((px - 1, py - 1, px + nw, py + nh), outline=(196, 188, 174), width=1)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    board.save(out_path, format="PNG")
    return out_path


def run_campaign_pipeline(
    photo_path: Path | str,
    out_dir: Path | str,
    *,
    spec: dict[str, Any] | None = None,
    brand: str = "",
    title: str = "",
    subtitle: str = "",
    highlights: list[str] | None = None,
    price_tag: str = "",
    cta: str = "立即探索",
    qr_url: str = "",
    palette_name: str | None = None,
    font_style: str = "poster-bold",
    grade_preset: str = "studio-clean",
    grain: float = 0.0,
    bleed_mm: float = 3.0,
    check_tac: bool = True,
    max_tac_pct: float = 300.0,
    scale: float = 2.0,
    cutout_hero: bool = True,
    fg_rect: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """6 渠道商业传播一键套件流水线：调色+统一 OKLCH 视觉 DNA+智能裁切+主海报/小红书/公众号/视频封面/方卡/开屏+总览拼图。"""
    import image_to_psd
    import numpy as np
    from PIL import Image
    from poster_factory import build_poster_package as _build_poster_package
    import social_cards

    src_path = Path(photo_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"输入原图不存在：{src_path}")

    s = dict(spec) if isinstance(spec, dict) else {}
    eff_brand = str(brand or "").strip() or str(s.get("brand") or "").strip()
    eff_title = str(title or "").strip() or str(s.get("title") or "").strip()
    if not eff_brand or not eff_title:
        raise ValueError("brand 与 title 均不能为空。")

    eff_subtitle = str(subtitle or "").strip() or str(s.get("subtitle") or "").strip()
    raw_hl = highlights if (highlights is not None and len(highlights) > 0) else (s.get("highlights") or s.get("features") or [])
    clean_highlights = [str(h).strip() for h in raw_hl if str(h).strip()]
    if not clean_highlights:
        clean_highlights = [
            f"{eff_brand} 原创器物语言，兼顾日常触感与长期耐用度",
            "高对比度光影与材质细节，自然融入现代桌面与生活空间",
            "匠心品控与完整售后保障，开箱即享沉浸体验",
        ]
    if not eff_subtitle:
        eff_subtitle = f"{eff_brand} 年度新作，专为追求质感与实用平衡的日常场景打造。"

    eff_price = str(price_tag or "").strip() or str(s.get("price_tag") or "").strip()
    spec_cta = str(s.get("cta") or "").strip()
    eff_cta = (
        str(cta).strip()
        if (str(cta or "").strip() and (str(cta).strip() != "立即探索" or not spec_cta))
        else (spec_cta or "立即探索")
    )
    eff_qr = str(qr_url or "").strip() or str(s.get("qr_url") or "").strip()
    eff_eyebrow = str(s.get("eyebrow") or "").strip() or f"{eff_brand} · 新品首发"
    eff_brand_style = str(s.get("brand_style") or "diamond").strip()

    eff_palette_raw = palette_name if palette_name else (s.get("palette_name") or s.get("palette") or None)
    eff_palette = str(eff_palette_raw).strip().lower() if eff_palette_raw else None

    spec_font = str(s.get("font_style") or "").strip().lower()
    eff_font_style = (
        str(font_style).strip().lower()
        if (str(font_style or "").strip() and (str(font_style).strip().lower() != "poster-bold" or not spec_font))
        else (spec_font or "poster-bold")
    )

    spec_grade = str(s.get("grade_preset") or "").strip().lower()
    eff_grade_preset = (
        str(grade_preset).strip().lower()
        if (str(grade_preset or "").strip() and (str(grade_preset).strip().lower() != "studio-clean" or not spec_grade))
        else (spec_grade or "studio-clean")
    )
    if eff_grade_preset not in image_to_psd.GRADE_PRESETS:
        raise ValueError(
            f"未知调色预设：{eff_grade_preset!r}，可选：{', '.join(image_to_psd.GRADE_PRESETS)}。"
        )
    eff_grain = float(grain) if float(grain) != 0.0 else float(s.get("grain", 0.0) or 0.0)

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    channels_root = out_root / "channels"
    crops_root = out_root / "crops"
    channels_root.mkdir(parents=True, exist_ok=True)
    crops_root.mkdir(parents=True, exist_ok=True)

    # 步骤 1：商业调色与跨 6 渠道统一 OKLCH 视觉 DNA 锁定
    graded_path = out_root / "00_graded_source.png"
    image_to_psd.grade_studio_photo(
        src_path,
        preset=eff_grade_preset,
        palette_name=eff_palette or "warm-editorial",
        grain=eff_grain,
        auto_wb=True,
        out_path=graded_path,
    )

    extracted_theme_path: Path | None = None
    if eff_palette:
        resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
            palette_name=eff_palette,
            font_style=eff_font_style,
        )
    else:
        extracted_theme_path = out_root / "extracted_theme.json"
        resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
            font_style=eff_font_style,
            reference_image=graded_path,
            extracted_out=extracted_theme_path,
        )
    assert resolved_theme is not None

    hero_studio_path = out_root / "01_hero_studio.png"
    use_cutout = bool(cutout_hero)
    if use_cutout:
        src_img = image_to_psd.load_image(src_path)
        cutout_rgba = image_to_psd.extract_subject_rgba(
            src_img,
            engine="auto",
            decontaminate=True,
            fg_rect=fg_rect,
        )
        alpha_arr = np.asarray(cutout_rgba.getchannel("A"), dtype=np.uint8)
        alpha_ratio = float((alpha_arr > 20).mean())
        bbox = cutout_rgba.getbbox()
        if alpha_ratio < 0.02 or bbox is None or (bbox[2] - bbox[0]) < 16 or (bbox[3] - bbox[1]) < 16:
            image_to_psd.smart_crop(graded_path, 960, 1080, out_path=hero_studio_path)
        else:
            studio_bg = _build_studio_backdrop(resolved_theme, size=(960, 1080))
            hero_scene = image_to_psd.composite_subject_on_scene(
                cutout_rgba,
                studio_bg,
                box=(106, 65, 854, 928),
                contact_shadow=True,
                ambient_shadow=True,
                light_wrap=0.16,
            )
            hero_scene.save(hero_studio_path, format="PNG")
    else:
        image_to_psd.smart_crop(graded_path, 960, 1080, out_path=hero_studio_path)

    # 步骤 2：智能内容感知多比例裁切（4 组，匹配各渠道画框比例，居中画廊框禁用三分线偏移并保留顶部呼吸留白）
    crop_specs = (
        ("wechat_header", 760, 680, True, 0.72),
        ("video_cover", 840, 940, False, 0.86),
        ("social_square", 480, 940, False, 0.88),
        ("mobile_story", 940, 860, False, 0.90),
    )
    smart_crops: dict[str, dict[str, Any]] = {}
    for crop_key, cw, ch, use_thirds, crop_min_scale in crop_specs:
        crop_out = crops_root / f"crop_{crop_key}_{cw}x{ch}.png"
        c_res = image_to_psd.smart_crop(
            graded_path,
            cw,
            ch,
            out_path=crop_out,
            rule_of_thirds=use_thirds,
            min_scale=crop_min_scale,
        )
        smart_crops[crop_key] = {
            "target_size": list(c_res["target_size"]),
            "source_size": list(c_res["source_size"]),
            "crop_box": list(c_res["crop_box"]),
            "subject_coverage": float(c_res["subject_coverage"]),
            "score": float(c_res["score"]),
            "path": str(crop_out),
        }

    eff_cta_no_qr = _adapt_cta_without_qr(eff_cta)
    eff_cta_with_qr = eff_cta if eff_qr else eff_cta_no_qr

    # 步骤 3.1 — 渠道 1：主海报套件（2K + 分组 PSD + 印前出血 + CMYK TAC 检查）
    poster_dir = channels_root / "01_main_poster"
    poster_spec: dict[str, Any] = {
        "template": "product-launch",
        "eyebrow": eff_eyebrow,
        "brand": eff_brand,
        "brand_style": eff_brand_style,
        "title": eff_title,
        "subtitle": eff_subtitle,
        "features": clean_highlights[:4],
        "price_tag": eff_price,
        "cta": eff_cta_with_qr,
        "qr_url": eff_qr,
        "hero_image": str(hero_studio_path),
        "font_style": eff_font_style,
    }
    if eff_palette:
        poster_spec["palette"] = eff_palette

    poster_res = _build_poster_package(
        poster_spec,
        poster_dir,
        sizes="1080x1350",
        formats=("html", "png", "pdf", "psd"),
        scale=float(scale),
        strict_aesthetic=True,
        theme_path=extracted_theme_path,
        psd_grouped=True,
        bleed_mm=float(bleed_mm),
        crop_marks=float(bleed_mm) > 0.0,
    )
    main_poster_png = poster_dir / "poster-1080x1350.png"
    main_poster_psd = poster_dir / "poster-1080x1350.psd"
    main_poster_pdf = poster_dir / "poster-1080x1350.pdf"
    main_poster_prepress_pdf = poster_dir / "poster-1080x1350-prepress.pdf"
    main_poster_prepress_png = poster_dir / "poster-1080x1350-prepress.png"
    with Image.open(main_poster_png) as mp_im:
        mp_w, mp_h = mp_im.size

    tac_report: dict[str, Any] | None = None
    if check_tac:
        tac_raw = poster.check_print_ink_coverage(
            main_poster_png,
            max_tac_pct=float(max_tac_pct),
            heatmap_out=poster_dir / "main_poster_tac_heatmap.png",
        )
        tac_report = dict(tac_raw)
        tac_report["heatmap_path"] = tac_raw.get("heatmap")

    # 步骤 3.2 — 渠道 2：小红书 3:4 轮播套卡（3 页递进叙事 + PDF + 1×3 overview-grid.png）
    xhs_dir = channels_root / "02_xiaohongshu_cards"
    hl_parsed = [_split_highlight_item(item) for item in clean_highlights[:3]]
    hl_short_titles = [p["title"] for p in hl_parsed]
    cards_spec: dict[str, Any] = {
        "title": f"{eff_brand} · {eff_title}",
        "format": "xiaohongshu",
        "style": "product-showcase",
        "brand_footer": f"{eff_brand} · 新品发布",
        "slides": [
            {
                "type": "cover",
                "eyebrow": eff_eyebrow,
                "title": eff_title,
                "subtitle": eff_subtitle,
                "highlights": hl_short_titles,
                "image": str(hero_studio_path),
                "price_tag": eff_price,
                "meta": eff_cta_no_qr,
            },
            {
                "type": "points",
                "title": f"{eff_title} · 三大工艺亮点",
                "subtitle": f"从材质、体验到日常细节，拆解 {eff_brand} 的设计巧思。",
                "items": hl_parsed,
                "takeaway": f"{eff_brand} 严选出品 · {eff_price or eff_cta_no_qr}",
            },
            {
                "type": "cta",
                "title": f"即刻入手 · {eff_title}",
                "subtitle": f"{eff_brand} 首发礼遇现已开启，锁定专属典藏席位。",
                "bullets": hl_short_titles,
                "action_heading": eff_price or f"{eff_brand} 限时首发",
                "action_text": eff_cta_with_qr,
                "qr_url": eff_qr,
                "qr_label": "扫码了解详情",
            },
        ],
    }
    if eff_palette:
        cards_spec["palette"] = eff_palette
    cards_res = social_cards.build_social_cards(
        cards_spec,
        xhs_dir,
        fmt="xiaohongshu",
        style="product-showcase",
        palette_name=eff_palette,
        theme_path=extracted_theme_path,
        scale=1,
        pdf=True,
        psd=False,
    )
    xhs_cover_png = Path(cards_res["pngs"][0])
    with Image.open(xhs_cover_png) as xhs_im:
        xhs_w, xhs_h = xhs_im.size

    # 步骤 3.3 — 渠道 3–6：共用单次 poster.open_browser() 会话批量渲染并过严格审美与对比度门禁
    web_channel_specs = (
        (
            "wechat_header",
            "公众号头图",
            "2.35:1",
            channels_root / "03_wechat_header",
            "wechat_header.html",
            "wechat_header_1800x766.png",
            poster.parse_size("900x383"),
            2.0,
            _render_campaign_wechat_header(
                brand=eff_brand,
                eyebrow=eff_eyebrow,
                title=eff_title,
                subtitle=eff_subtitle,
                price_tag=eff_price,
                cta=eff_cta_no_qr,
                crop_image=Path(smart_crops["wechat_header"]["path"]),
                palette_name=eff_palette,
                font_style=eff_font_style,
                theme=resolved_theme,
            ),
        ),
        (
            "video_cover",
            "B站 / YouTube 封面",
            "16:9",
            channels_root / "04_video_cover",
            "video_cover.html",
            "video_cover_1920x1080.png",
            poster.parse_size("1920x1080"),
            1.0,
            _render_campaign_video_cover(
                brand=eff_brand,
                brand_style=eff_brand_style,
                eyebrow=eff_eyebrow,
                title=eff_title,
                subtitle=eff_subtitle,
                highlights=clean_highlights,
                price_tag=eff_price,
                cta=eff_cta_no_qr,
                crop_image=Path(smart_crops["video_cover"]["path"]),
                palette_name=eff_palette,
                font_style=eff_font_style,
                theme=resolved_theme,
            ),
        ),
        (
            "social_square",
            "社媒 1:1 方卡",
            "1:1",
            channels_root / "05_social_square",
            "social_square.html",
            "social_square_1080x1080.png",
            poster.parse_size("1080x1080"),
            1.0,
            _render_campaign_social_square(
                brand=eff_brand,
                brand_style=eff_brand_style,
                eyebrow=eff_eyebrow,
                title=eff_title,
                subtitle=eff_subtitle,
                price_tag=eff_price,
                cta=eff_cta_no_qr,
                crop_image=Path(smart_crops["social_square"]["path"]),
                palette_name=eff_palette,
                font_style=eff_font_style,
                theme=resolved_theme,
            ),
        ),
        (
            "mobile_story",
            "手机开屏 / Story",
            "9:16",
            channels_root / "06_mobile_story",
            "mobile_story.html",
            "mobile_story_1080x1920.png",
            poster.parse_size("1080x1920"),
            1.0,
            _render_campaign_mobile_story(
                brand=eff_brand,
                brand_style=eff_brand_style,
                eyebrow=eff_eyebrow,
                title=eff_title,
                subtitle=eff_subtitle,
                highlights=clean_highlights,
                price_tag=eff_price,
                cta=eff_cta_with_qr,
                qr_url=eff_qr,
                crop_image=Path(smart_crops["mobile_story"]["path"]),
                palette_name=eff_palette,
                font_style=eff_font_style,
                theme=resolved_theme,
            ),
        ),
    )

    channels: dict[str, dict[str, Any]] = {
        "main_poster": {
            "name": "main_poster",
            "label": "主海报套件",
            "path": str(main_poster_png),
            "width": int(mp_w),
            "height": int(mp_h),
            "aspect": "4:5",
            "ok": bool(poster_res.get("ok")),
            "html": str(poster_dir / "poster-1080x1350.html"),
            "pdf": str(main_poster_pdf) if main_poster_pdf.is_file() else None,
            "psd": str(main_poster_psd) if main_poster_psd.is_file() else None,
            "prepress_pdf": str(main_poster_prepress_pdf) if main_poster_prepress_pdf.is_file() else None,
            "prepress_png": str(main_poster_prepress_png) if main_poster_prepress_png.is_file() else None,
            "tac_heatmap": tac_report.get("heatmap_path") if tac_report else None,
        },
        "xiaohongshu_cards": {
            "name": "xiaohongshu_cards",
            "label": "小红书 3:4 套卡",
            "path": str(xhs_cover_png),
            "width": int(xhs_w),
            "height": int(xhs_h),
            "aspect": "3:4",
            "ok": bool(cards_res.get("ok")),
            "pngs": list(cards_res.get("pngs") or []),
            "pdf": cards_res.get("pdf"),
            "overview_grid": cards_res.get("overview_grid"),
            "manifest": cards_res.get("manifest"),
        },
    }

    all_ok = bool(poster_res.get("ok")) and bool(cards_res.get("ok"))
    with poster.open_browser() as browser:
        for ch_name, ch_label, ch_aspect, ch_dir, html_name, png_name, ch_sz, ch_scale, raw_html in web_channel_specs:
            ch_dir.mkdir(parents=True, exist_ok=True)
            html_path = ch_dir / html_name
            html_path.write_text(raw_html, encoding="utf-8")
            prepared = poster.prepare_html(
                html_path,
                palette_name=None if extracted_theme_path is not None else eff_palette,
                theme_path=extracted_theme_path,
                font_style=eff_font_style,
            )
            html_sized = poster.sized_html(prepared, ch_sz)
            receipt: dict[str, Any] = {"channel": ch_name, "size": ch_sz.label, "scale": float(ch_scale)}
            blobs = poster.render_in_browser(
                browser,
                html_sized,
                ch_sz,
                ("png",),
                report=receipt,
                scale=ch_scale,
                audit_aesthetic=True,
                strict_aesthetic=True,
            )
            png_path = ch_dir / png_name
            poster.write_artifact(png_path, blobs["png"])
            with Image.open(png_path) as out_im:
                out_w, out_h = out_im.size
            ch_ok = bool((receipt.get("aesthetic") or {}).get("ok", True))
            if not ch_ok:
                all_ok = False
            channels[ch_name] = {
                "name": ch_name,
                "label": ch_label,
                "path": str(png_path),
                "width": int(out_w),
                "height": int(out_h),
                "aspect": ch_aspect,
                "ok": ch_ok,
                "html": str(html_path),
                "crop": smart_crops[ch_name],
                "aesthetic": receipt.get("aesthetic"),
            }

    # 步骤 4：总览拼图与清单一键汇总
    palette_label = eff_palette or "extracted"
    ordered_channels = [
        channels["main_poster"],
        channels["xiaohongshu_cards"],
        channels["wechat_header"],
        channels["video_cover"],
        channels["social_square"],
        channels["mobile_story"],
    ]
    overview_path = _build_campaign_overview(
        ordered_channels,
        out_root / "campaign_overview.png",
        brand=eff_brand,
        title=eff_title,
        palette_label=palette_label,
        grade_preset=eff_grade_preset,
        tac_report=tac_report,
    )

    manifest_path = out_root / "campaign_manifest.json"
    result: dict[str, Any] = {
        "ok": all_ok,
        "out_dir": str(out_root),
        "brand": eff_brand,
        "title": eff_title,
        "subtitle": eff_subtitle,
        "palette": palette_label,
        "font_style": eff_font_style,
        "grade_preset": eff_grade_preset,
        "graded_source": str(graded_path),
        "hero_studio": str(hero_studio_path),
        "extracted_theme": str(extracted_theme_path) if extracted_theme_path else None,
        "smart_crops": smart_crops,
        "tac_report": tac_report,
        "channels": channels,
        "overview_png": str(overview_path),
        "manifest": str(manifest_path),
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result
