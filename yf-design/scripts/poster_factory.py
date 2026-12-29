"""yf-design v3.7.0 高审美零 Tailwind 响应式海报与多平台社媒封面工厂。"""
from __future__ import annotations

import argparse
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

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import aesthetic_audit
import brand_kit
import extract_palette
import palette
import poster
import qr_svg

PLATFORM_ALIASES: dict[str, str] = {
    "wechat": brand_kit.BANNER_PRESETS["wechat-cover"]["size"],
    "xiaohongshu": brand_kit.BANNER_PRESETS["xiaohongshu-cover"]["size"],
    "bilibili": brand_kit.BANNER_PRESETS["bilibili-cover"]["size"],
    "github": brand_kit.BANNER_PRESETS["github-social"]["size"],
    "x": brand_kit.BANNER_PRESETS["x-header"]["size"],
    "linkedin": brand_kit.BANNER_PRESETS["linkedin-cover"]["size"],
    "hero": brand_kit.BANNER_PRESETS["web-hero"]["size"],
}

TEMPLATES: dict[str, dict[str, Any]] = {
    "event-poster": {
        "label": "活动主视觉海报",
        "description": "眉毛标 + 大字报主标 + 副标题 + 时间/地点/凭据卡片 + 同心圆角容器 + 可选内联矢量 QR 码与品牌几何 SVG",
        "default_size": "1080x1350",
        "default_palette": "warm-editorial",
        "default_font": "editorial-tech",
        "academic": False,
    },
    "academic-poster": {
        "label": "学术会议海报",
        "description": "标题栏 + 作者/单位 + 三栏/两栏结构（研究背景、核心方法与公式、实验结果与结论摘要）+ 可选 QR 码",
        "default_size": "1200x1600",
        "default_palette": "cobalt-press",
        "default_font": "academic",
        "academic": True,
    },
    "product-launch": {
        "label": "产品发布海报",
        "description": "主标 + 核心卖点 + 大号等宽 .num 指标卡组 + 行动提示",
        "default_size": "1080x1350",
        "default_palette": "obsidian-brass",
        "default_font": "poster-bold",
        "academic": False,
    },
    "social-cover": {
        "label": "多平台社媒封面",
        "description": "支持超宽横幅、16:9、2:1 与 3:4 竖图的容器查询响应式封面模板",
        "default_size": "1280x640",
        "default_palette": "celadon-craft",
        "default_font": "editorial-tech",
        "academic": False,
    },
    "recruit-poster": {
        "label": "招募招新海报",
        "description": "岗位/角色卡片 + 要求要点 + 截止时间 + 真扫码报名 QR 码",
        "default_size": "1080x1350",
        "default_palette": "burgundy-folio",
        "default_font": "poster-bold",
        "academic": False,
    },
}

VDP_TEMPLATES: tuple[str, ...] = (
    "conference-badge",
    "certificate",
    "sku-price-tag",
    "vip-invite",
)

_XML_DECL_RE = re.compile(r"^\s*<\?xml[^?]*\?>\s*", re.S)


def _strip_xml_decl(svg_text: str) -> str:
    return _XML_DECL_RE.sub("", svg_text).strip()


def _set_svg_dimensions(svg_text: str, width: int, height: int) -> str:
    def _repl(match: re.Match) -> str:
        tag = match.group(0)
        tag = re.sub(r'\s+width="[^"]*"', "", tag)
        tag = re.sub(r'\s+height="[^"]*"', "", tag)
        return tag[:-1] + f' width="{width}" height="{height}">'

    return re.sub(r"<svg\b[^>]*>", _repl, svg_text, count=1)


def _ensure_contrast(fg_hex: str, bg_hex: str, *, dark_bg: bool, min_ratio: float = 4.65) -> str:
    """沿 OKLCH 亮度轴校正前景色，确保相对背景满足 WCAG 对比度且避开 Tailwind 原值。"""
    cand = palette.nudge_away_from_tailwind(fg_hex)
    if palette.contrast_ratio(palette._parse_hex(cand), palette._parse_hex(bg_hex)) >= min_ratio:
        return cand
    L, C, h = palette.hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(32):
        L = max(0.04, min(0.97, L + step))
        trial = palette.nudge_away_from_tailwind(palette.oklch_to_hex(L, C, h))
        if palette.contrast_ratio(palette._parse_hex(trial), palette._parse_hex(bg_hex)) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def resolve_poster_theme(
    palette_name: str | None = None,
    *,
    font_style: str | None = None,
    theme_path: Path | None = None,
    reference_image: Path | None = None,
    extracted_out: Path | None = None,
) -> tuple[dict[str, Any], Path | None, dict[str, Any] | None]:
    """统一解析海报主题：支持参考图一键抽色套色、外部 theme.json 与内置策展色板。"""
    if reference_image is not None:
        ref_path = Path(reference_image)
        if not ref_path.is_file():
            raise FileNotFoundError(f"参考图不存在：{ref_path}")
        dna = extract_palette.extract_visual_dna(
            ref_path,
            font_style=font_style or "editorial-tech",
        )
        theme_obj = dict(dna["theme"])
        polarity = str(theme_obj.get("polarity") or "light").strip().lower()
        is_dark = polarity == "dark"
        bg_hex = palette.nudge_away_from_tailwind(theme_obj["bg"])
        ink_hex = _ensure_contrast(theme_obj["ink"], bg_hex, dark_bg=is_dark, min_ratio=4.65)
        accent_hex = palette.nudge_away_from_tailwind(theme_obj["accent"])
        theme_obj["polarity"] = "dark" if is_dark else "light"
        theme_obj["bg"] = bg_hex
        theme_obj["ink"] = ink_hex
        theme_obj["accent"] = accent_hex
        if font_style:
            theme_obj["font_style"] = font_style

        if extracted_out is not None:
            out_p = Path(extracted_out)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            out_p.write_text(json.dumps(theme_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            resolved = palette.resolve_theme(theme_path=out_p, font_style=font_style)
            assert resolved is not None
            return resolved, out_p, theme_obj

        with tempfile.TemporaryDirectory(prefix="yf-ref-theme-") as td:
            tmp_p = Path(td) / "extracted_theme.json"
            tmp_p.write_text(json.dumps(theme_obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            resolved = palette.resolve_theme(theme_path=tmp_p, font_style=font_style)
        assert resolved is not None
        return resolved, None, theme_obj

    if theme_path is not None:
        tp = Path(theme_path)
        if not tp.is_file():
            raise FileNotFoundError(f"外部主题文件不存在：{tp}")
        resolved = palette.resolve_theme(theme_path=tp, font_style=font_style)
        assert resolved is not None
        return resolved, tp, None

    pal_key = str(palette_name or "").strip().lower()
    if pal_key not in palette.ALL_PALETTES:
        raise ValueError(f"未知策展色板 {pal_key!r}，可选：{', '.join(palette.ALL_PALETTES)}")
    resolved = palette.resolve_theme(palette_name=pal_key, font_style=font_style)
    assert resolved is not None
    return resolved, None, None


def _build_inline_qr_svg(
    qr_url: str,
    palette_name: str | None,
    *,
    px: int = 116,
    theme: dict[str, Any] | None = None,
) -> str:
    with tempfile.TemporaryDirectory(prefix="yf-qr-") as td:
        tmp_svg = Path(td) / "qr.svg"
        if palette_name and palette_name in palette.ALL_PALETTES:
            qr_svg.generate_qr_svg(
                qr_url,
                tmp_svg,
                palette_name=palette_name,
                ec_level="M",
                quiet_zone=4,
                module_px=6,
            )
        elif theme is not None:
            is_dark = str(theme.get("polarity") or "light").lower() == "dark"
            qr_fg = theme["bg"] if is_dark else theme["ink"]
            qr_bg = "#FAF9F6" if is_dark else theme["bg"]
            qr_svg.generate_qr_svg(
                qr_url,
                tmp_svg,
                fg=qr_fg,
                bg=qr_bg,
                palette_name="warm-editorial",
                ec_level="M",
                quiet_zone=4,
                module_px=6,
            )
        else:
            qr_svg.generate_qr_svg(
                qr_url,
                tmp_svg,
                palette_name="warm-editorial",
                ec_level="M",
                quiet_zone=4,
                module_px=6,
            )
        raw = _strip_xml_decl(tmp_svg.read_text(encoding="utf-8"))
    return _set_svg_dimensions(raw, px, px)


def _pick_accent_button_colors(accent_hex: str, min_ratio: float = 4.6) -> tuple[str, str]:
    """为强调色 CTA 按钮自动择优深墨/纯白文字，确保对比度 >= min_ratio 且零 Tailwind 裸色。"""
    cand_bg = palette.nudge_away_from_tailwind(accent_hex)
    dark_fg = "#141210"
    light_fg = "#FAF8F4"
    cr_dark = palette.contrast_ratio(palette._parse_hex(dark_fg), palette._parse_hex(cand_bg))
    cr_light = palette.contrast_ratio(palette._parse_hex(light_fg), palette._parse_hex(cand_bg))
    best_fg = dark_fg if cr_dark >= cr_light else light_fg
    if max(cr_dark, cr_light) >= min_ratio:
        return cand_bg, best_fg

    L, C, h = palette.hex_to_oklch(cand_bg)
    step = 0.02 if best_fg == dark_fg else -0.02
    for _ in range(24):
        L = max(0.08, min(0.92, L + step))
        trial = palette.nudge_away_from_tailwind(palette.oklch_to_hex(L, C, h))
        if palette.contrast_ratio(palette._parse_hex(best_fg), palette._parse_hex(trial)) >= min_ratio:
            return trial, best_fg
    return cand_bg, best_fg


def _build_inline_brand_svg(
    brand_name: str,
    palette_name: str | None,
    *,
    style: str = "hexagon",
    subtitle: str = "",
    icon_only: bool = False,
    width: int = 210,
    height: int = 60,
    theme: dict[str, Any] | None = None,
    transparent_bg: bool = True,
) -> str:
    safe_pal = (
        palette_name
        if palette_name and palette_name in palette.ALL_PALETTES
        else ("obsidian-brass" if theme and theme.get("polarity") == "dark" else "warm-editorial")
    )
    with tempfile.TemporaryDirectory(prefix="yf-brand-") as td:
        tmp_svg = Path(td) / "brand.svg"
        brand_kit.generate_brand_svg(
            brand_name,
            tmp_svg,
            style=style,
            palette_name=safe_pal,
            icon_only=icon_only,
            subtitle=subtitle,
            transparent_bg=transparent_bg,
            theme=theme,
        )
        raw = _strip_xml_decl(tmp_svg.read_text(encoding="utf-8"))
    return _set_svg_dimensions(raw, width, height)


def _esc(value: Any) -> str:
    return html.escape(str(value or "").strip(), quote=True)


def _image_to_data_uri(image_path: Path | str) -> str:
    p = Path(image_path)
    mime, _ = mimetypes.guess_type(str(p))
    if not mime or not mime.startswith("image/"):
        mime = "image/png"
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _namespace_chart_svg(svg_text: str, prefix: str) -> str:
    clean = _strip_xml_decl(svg_text)
    ids = sorted(set(re.findall(r'\bid="([^"]+)"', clean)), key=len, reverse=True)
    for old_id in ids:
        new_id = f"{prefix}_{old_id}"
        clean = clean.replace(f'id="{old_id}"', f'id="{new_id}"')
        clean = clean.replace(f"url(#{old_id})", f"url(#{new_id})")
        clean = clean.replace(f'href="#{old_id}"', f'href="#{new_id}"')
        clean = clean.replace(f'xlink:href="#{old_id}"', f'xlink:href="#{new_id}"')
    style_val = "width:100%;height:auto;max-height:100%;display:block;border-radius:8px;"

    def _inject_style(match: re.Match) -> str:
        tag = match.group(0)
        if re.search(r'\bstyle="', tag):
            return re.sub(r'\bstyle="([^"]*)"', f'style="{style_val}"', tag, count=1)
        return tag[:-1] + f' style="{style_val}">'

    return re.sub(r"<svg\b[^>]*>", _inject_style, clean, count=1)


def _render_embedded_editorial_chart(
    spec: dict[str, Any],
    *,
    palette_name: str | None,
    theme: dict[str, Any] | None,
    width: int = 880,
    height: int = 380,
    ns: str = "yfposter",
) -> str:
    """支持在商业/学术海报中直接内嵌 viz_editorial 矢量商图（chart_spec 或 data_path）。"""
    raw_spec = spec.get("chart_spec")
    data_path = spec.get("data_path")
    if isinstance(raw_spec, dict):
        resolved_spec = dict(raw_spec)
    elif data_path:
        import data_to_chart

        sheet = spec.get("sheet")
        raw = data_to_chart._load_tabular_raw(data_path, sheet=sheet)
        inspection = data_to_chart.inspect_tabular_data(data_path, sheet=sheet)
        requested_type = str(spec.get("chart_type") or "auto").strip().lower()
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
        eff_x = spec.get("x_col") if spec.get("x_col") is not None else rec.get("x_col")
        raw_y = spec.get("y_cols")
        eff_y = list(raw_y) if raw_y else list(rec.get("y_cols") or num_cols_all[:1])
        eff_extra = dict(rec.get("extra") or {})
        eff_unit = str(spec.get("unit") or "")
        if not eff_unit and eff_y:
            eff_unit = str(col_by_name.get(eff_y[0], {}).get("detected_unit") or "")
        resolved_spec = data_to_chart._build_editorial_spec(
            resolved_type,
            raw["headers"],
            raw["rows"],
            inspection,
            x_col=eff_x,
            y_cols=eff_y,
            extra=eff_extra,
            title=str(spec.get("chart_title") or ""),
            subtitle=str(spec.get("chart_subtitle") or ""),
            source=str(spec.get("source") or ""),
            unit=eff_unit,
        )
    else:
        return ""

    import viz_editorial

    chart_style = str(spec.get("chart_style") or "editorial").strip().lower()
    theme_mode = str((theme or {}).get("polarity") or "light").strip().lower()
    pal_arg = (
        palette_name
        if palette_name and palette_name in palette.ALL_PALETTES
        else ("obsidian-brass" if theme_mode == "dark" else "warm-editorial")
    )
    rendered = viz_editorial.render_editorial_svg(
        resolved_spec,
        style=chart_style,
        palette_name=pal_arg,
        theme_mode=theme_mode,
        width=width,
        height=height,
    )
    svg_clean = _namespace_chart_svg(rendered["svg"], ns)
    return f'    <section class="yf-chart-panel" data-yf-layer="数据图表">{svg_clean}</section>'


def _collect_prepress_swatches(resolved_theme: dict[str, Any] | None) -> tuple[str, ...]:
    """提取最多 5 枚主题主色用于印前色标条。"""
    if not isinstance(resolved_theme, dict):
        return ()
    candidates: list[Any] = [
        resolved_theme.get("accent"),
        resolved_theme.get("ink"),
        resolved_theme.get("bg"),
        (resolved_theme.get("surfaces") or {}).get("surface_2"),
        (resolved_theme.get("semantic") or {}).get("accent_fg"),
        (resolved_theme.get("accent_scale") or {}).get("700"),
        (resolved_theme.get("accent_scale") or {}).get("300"),
        (resolved_theme.get("neutral_scale") or {}).get("500"),
    ]
    out: list[str] = []
    seen: set[str] = set()
    for c in candidates:
        if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c.strip()):
            hx = c.strip().upper()
            if hx not in seen:
                seen.add(hx)
                out.append(hx)
            if len(out) >= 5:
                break
    return tuple(out)


def _normalize_meta(raw_meta: Any, defaults: list[dict[str, str]]) -> list[dict[str, str]]:
    if not raw_meta:
        return defaults
    out: list[dict[str, str]] = []
    for idx, item in enumerate(raw_meta, start=1):
        if isinstance(item, dict):
            lbl = str(item.get("label") or f"信息 {idx}").strip()
            val = str(item.get("value") or "").strip()
            if val:
                out.append({"label": lbl, "value": val})
        else:
            txt = str(item or "").strip()
            if not txt:
                continue
            if "：" in txt:
                lbl, val = txt.split("：", 1)
            elif ":" in txt:
                lbl, val = txt.split(":", 1)
            else:
                lbl, val = f"要点 {idx}", txt
            out.append({"label": lbl.strip() or f"要点 {idx}", "value": val.strip()})
    return out or defaults


def _normalize_metric_item(item: Any, default_val: str = "", default_lbl: str = "") -> dict[str, str]:
    if isinstance(item, dict):
        return {
            "value": str(item.get("value") or default_val).strip(),
            "label": str(item.get("label") or default_lbl).strip(),
        }
    txt = str(item or "").strip()
    if not txt:
        return {"value": default_val, "label": default_lbl}
    for sep in ("：", ":", "|", " - ", " — "):
        if sep in txt:
            left, right = txt.split(sep, 1)
            return {"value": left.strip(), "label": right.strip()}
    parts = txt.split(None, 1)
    if len(parts) == 2:
        return {"value": parts[0].strip(), "label": parts[1].strip()}
    return {"value": txt, "label": ""}


def _normalize_metrics(raw_metrics: Any, defaults: list[dict[str, str]]) -> list[dict[str, str]]:
    if not raw_metrics:
        return defaults
    items = [raw_metrics] if isinstance(raw_metrics, (str, dict)) else list(raw_metrics)
    out = [
        _normalize_metric_item(item)
        for item in items
        if isinstance(item, dict) or str(item or "").strip()
    ]
    return out or defaults


def _base_document(
    *,
    page_title: str,
    palette_name: str | None,
    font_style: str,
    aria_label: str,
    extra_css: str,
    body_html: str,
    theme: dict[str, Any] | None = None,
    theme_path: Path | None = None,
    reference_image: Path | None = None,
) -> str:
    if theme is None:
        theme, _, _ = resolve_poster_theme(
            palette_name=palette_name,
            font_style=font_style,
            theme_path=theme_path,
            reference_image=reference_image,
        )
    assert theme is not None
    polarity = theme["polarity"]
    pal_attr = (
        f' data-yf-palette="{_esc(palette_name)}"'
        if palette_name and palette_name in palette.ALL_PALETTES
        else ""
    )
    cta_bg, cta_fg = _pick_accent_button_colors(theme["accent"], min_ratio=4.6)
    fallback_vars = (
        f"    :where(:root) {{ --bg: {theme['bg']}; --ink: {theme['ink']}; --accent: {theme['accent']};"
        f" --cta-bg: {cta_bg}; --cta-fg: {cta_fg}; }}\n"
    )
    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{_esc(page_title)}</title>
  <style>
    :root {{ color-scheme: {polarity}; }}
{fallback_vars}    * {{ box-sizing: border-box; }}
    body {{ margin: 0; background: var(--bg); }}
    [data-yf-poster] {{
      position: relative;
      width: var(--yf-width, 1080px);
      height: var(--yf-height, 1350px);
      overflow: hidden;
      container-type: size;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
    }}
    h1, h2, h3, p, ul {{ margin: 0; }}
    .eyebrow-pill {{
      display: inline-block;
      background: var(--ink);
      color: var(--bg);
      border-radius: 999px;
      font-weight: 700;
      letter-spacing: 0.14em;
      line-height: 1.3;
      white-space: nowrap;
    }}
    .accent-bar {{
      height: 5px;
      border-radius: 999px;
      background: var(--accent);
    }}
    .cta-pill {{
      display: inline-block;
      background: var(--ink);
      color: var(--bg);
      border-radius: var(--r-inner);
      font-weight: 700;
      letter-spacing: 0.06em;
      line-height: 1.35;
    }}
    .qr-safe-box {{
      display: inline-flex;
      flex-direction: column;
      align-items: center;
      gap: 6px;
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: 8px;
      flex-shrink: 0;
    }}
    .qr-frame {{
      background: #FAF9F6;
      border-radius: 6px;
      padding: 4px;
      line-height: 0;
    }}
    .qr-frame svg {{
      display: block;
    }}
    .brand-safe-box {{
      display: inline-flex;
      align-items: center;
      padding: 2px 0;
      background: transparent;
      border: none;
      line-height: 0;
      flex-shrink: 0;
    }}
    .brand-safe-box svg {{
      display: block;
    }}
    .yf-chart-panel {{
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: min(1.6cqw, 1.3cqh);
      overflow: hidden;
      flex-shrink: 1;
      min-height: 0;
    }}
{extra_css}
  </style>
</head>
<body>
  <main data-yf-poster{pal_attr} data-yf-font="{_esc(font_style)}" aria-label="{_esc(aria_label)}">
{body_html}
  </main>
</body>
</html>
"""


def _render_event_poster(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    eyebrow = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("brand") or "").strip()
    title = str(spec.get("title") or "秩序与留白\n当代出版设计展").strip()
    subtitle = str(spec.get("subtitle") or "聚焦字体排印、纸张触感与信息层级重构，邀请六位一线装帧设计师现场对谈。").strip()
    cta = str(spec.get("cta") or "现场凭预约码入场 · 免费开放").strip()
    meta = _normalize_meta(
        spec.get("meta"),
        [
            {"label": "时间", "value": "05.18 周日 14:00–17:30"},
            {"label": "地点", "value": "西岸美术馆 · 三号报告厅"},
            {"label": "席位", "value": "限额 180 席 · 实名核验"},
        ],
    )[:3]
    qr_url = str(spec.get("qr_url") or "").strip()
    qr_label = str(spec.get("qr_label") or "扫码预约席位").strip()
    brand_name = str(spec.get("brand") or "").strip()
    brand_style = str(spec.get("brand_style") or "hexagon").strip()
    brand_sub = str(spec.get("brand_subtitle") or "").strip()

    brand_html = ""
    if brand_name:
        svg = _build_inline_brand_svg(
            brand_name, palette_name, style=brand_style, subtitle=brand_sub, width=196, height=56, theme=theme
        )
        brand_html = f'<div class="brand-safe-box">{svg}</div>'

    qr_html = ""
    if qr_url:
        svg = _build_inline_qr_svg(qr_url, palette_name, px=108, theme=theme)
        qr_html = (
            f'<div class="qr-safe-box">'
            f'<div class="qr-frame">{svg}</div>'
            f'<span class="qr-caption" data-yf-edit="扫码提示">{_esc(qr_label)}</span>'
            f"</div>"
        )

    cards_html = "\n".join(
        f'      <div class="meta-card r-concentric-inner">'
        f'<span class="meta-label" data-yf-edit="信息标签{i}">{_esc(m["label"])}</span>'
        f'<strong class="meta-value num" data-yf-edit="信息内容{i}">{_esc(m["value"])}</strong>'
        f"</div>"
        for i, m in enumerate(meta, start=1)
    )

    chart_html = _render_embedded_editorial_chart(
        spec,
        palette_name=palette_name,
        theme=theme,
        width=880,
        height=380,
        ns="yfev",
    )
    has_chart = bool(chart_html)
    title_html = "<br>".join(_esc(line) for line in title.splitlines() if line.strip())
    chart_css = """
    .ev-hero.ev-has-chart { padding: min(1.0cqw, 0.8cqh) 0; gap: min(1.5cqw, 1.2cqh); }
    .ev-hero.ev-has-chart .ev-title { font-size: min(7.0cqw, 5.4cqh); }
    .ev-hero.ev-has-chart .ev-sub { font-size: min(2.3cqw, 1.85cqh); }
    """ if has_chart else ""
    css = """
    [data-yf-poster] {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: min(6cqw, 5cqh);
      gap: min(3cqw, 2.4cqh);
    }
    .ev-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.5cqw;
    }
    .ev-top .eyebrow-pill {
      font-size: min(2.3cqw, 1.9cqh);
      padding: 0.55em 1.2em;
    }
    .ev-hero {
      display: flex;
      flex-direction: column;
      gap: min(2.6cqw, 2.1cqh);
      padding: min(2.4cqw, 2cqh) 0;
    }
    .ev-title {
      font-family: var(--font-display);
      font-size: min(9.8cqw, 7.6cqh);
      line-height: 1.13;
      letter-spacing: 0.03em;
      font-weight: 700;
      color: var(--ink);
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .ev-hero .accent-bar { width: 15cqw; }
    .ev-sub {
      font-size: min(2.9cqw, 2.3cqh);
      line-height: 1.55;
      color: var(--text-secondary);
      max-width: 92%;
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .ev-panel {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      box-shadow: var(--shadow-soft);
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: min(2cqw, 1.6cqh);
    }
    .meta-card {
      position: relative;
      overflow: hidden;
      background: var(--bg);
      border: 1px solid var(--border-subtle);
      padding: calc(min(2.4cqw, 2cqh) + 4px) min(2.4cqw, 2cqh) min(2.4cqw, 2cqh);
      display: flex;
      flex-direction: column;
      gap: 0.65em;
    }
    .meta-card::before {
      content: "";
      position: absolute;
      inset: 0 0 auto 0;
      height: 4px;
      background: var(--accent);
      pointer-events: none;
    }
    .meta-label {
      font-size: min(2.05cqw, 1.7cqh);
      color: var(--text-secondary);
      letter-spacing: 0.12em;
      font-weight: 600;
    }
    .meta-value {
      font-size: min(2.55cqw, 2.1cqh);
      color: var(--ink);
      line-height: 1.38;
      font-weight: 700;
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .ev-footer {
      display: flex;
      align-items: flex-end;
      justify-content: space-between;
      gap: 3cqw;
      padding-top: min(2.4cqw, 1.8cqh);
      border-top: 2px solid var(--border-subtle);
    }
    .ev-cta-wrap {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 1.2cqh;
    }
    .ev-footer .cta-pill {
      background: var(--cta-bg);
      color: var(--cta-fg);
      font-size: min(2.45cqw, 2cqh);
      padding: 0.7em 1.35em;
    }
    .qr-caption {
      font-size: min(1.8cqw, 1.5cqh);
      color: var(--ink);
      font-weight: 600;
    }
    @container (min-aspect-ratio: 11 / 10) {
      .ev-title { font-size: min(7.2cqw, 9.5cqh); }
      .ev-sub { font-size: min(2.2cqw, 3cqh); }
    }
    """ + chart_css
    hero_cls = "ev-hero ev-has-chart" if has_chart else "ev-hero"
    chart_block = f"\n{chart_html}" if chart_html else ""
    eyebrow_html = f'<span class="eyebrow-pill" data-yf-edit="眉标">{_esc(eyebrow)}</span>' if eyebrow else ""
    top_html = (
        f'    <header class="ev-top" data-yf-layer="顶部标识">\n      {eyebrow_html}\n      {brand_html}\n    </header>\n'
        if (eyebrow_html or brand_html)
        else ""
    )
    body = f"""{top_html}    <section class="{hero_cls}" data-yf-layer="主视觉标题">
      <h1 class="ev-title" data-yf-edit="主标题">{title_html}</h1>
      <div class="accent-bar"></div>
      <p class="ev-sub" data-yf-edit="副标题">{_esc(subtitle)}</p>
    </section>{chart_block}
    <section class="ev-panel r-concentric-wrap" data-yf-layer="凭据信息卡">
{cards_html}
    </section>
    <footer class="ev-footer" data-yf-layer="底部行动与扫码">
      <div class="ev-cta-wrap">
        <span class="cta-pill" data-yf-edit="行动提示">{_esc(cta)}</span>
      </div>
      {qr_html}
    </footer>"""
    return _base_document(
        page_title=title.replace("\n", " "),
        palette_name=palette_name,
        font_style=font_style,
        aria_label="活动主视觉海报",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_academic_poster(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    conference = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("conference") or spec.get("brand") or "").strip()
    title = str(spec.get("title") or "基于多尺度时频注意力网络的非平稳微弱信号重构方法").strip()
    authors = str(spec.get("authors") or "林清、周明远、沈知行").strip()
    affiliation = str(spec.get("affiliation") or "信息科学与工程学院 · 智能感知实验室").strip()
    cta = str(spec.get("cta") or "通信联系：perception-lab@univ.edu.cn · 展板编号 A-14").strip()
    qr_url = str(spec.get("qr_url") or "").strip()
    qr_label = str(spec.get("qr_label") or "扫码获取论文全文").strip()

    default_metrics = [
        {"value": "96.4%", "label": "强噪声识别准确率"},
        {"value": "-14.2 dB", "label": "最低可用信噪比"},
        {"value": "3.8 ms", "label": "单帧边缘推理耗时"},
    ]
    metrics = _normalize_metrics(spec.get("metrics"), default_metrics)
    default_sections = [
        {
            "title": "01 研究背景",
            "body": "复杂电磁与机械振动环境下，微弱目标信号常被宽频非平稳噪声淹没，传统固定窗口滤波难以兼顾时域定位与频域分辨。",
            "points": ["采样频段跨越 20 Hz 至 12 kHz", "现场边缘节点算力受限，需轻量推理"],
        },
        {
            "title": "02 核心方法与公式",
            "body": "构建双分支小波分解与跨尺度门控注意力融合结构，在频带子空间内自适应抑制瞬态干扰。",
            "formula": "Y = W_g * Attn(Q_t, K_f, V_f) + alpha * X_res",
            "points": ["参数量压缩至 1.9M，支持整型量化"],
        },
        {
            "title": "03 实验结果与结论摘要",
            "body": "在三组公开工业振动与自采实测数据集上，本方法较基线卷积网络提升 6.8 个百分点，且在极低信噪比下保持稳定收敛，可直接部署于便携监测终端。",
            "points": ["跨工况泛化方差降低 41%", "连续 72 小时实测零丢帧"],
        },
    ]
    sections = spec.get("sections") or default_sections

    metrics_html = "\n".join(
        f'      <div class="ac-metric">'
        f'<strong class="ac-metric-val num" data-yf-edit="指标值{i}">{_esc(m.get("value", ""))}</strong>'
        f'<span class="ac-metric-lbl" data-yf-edit="指标名{i}">{_esc(m.get("label", ""))}</span>'
        f"</div>"
        for i, m in enumerate(metrics[:3], start=1)
    )

    sec_blocks: list[str] = []
    for i, sec in enumerate(sections[:3], start=1):
        span_cls = " ac-card-wide" if i == 3 else ""
        pts = sec.get("points") or []
        pts_html = ""
        if pts:
            li_html = "".join(
                f'<li data-yf-edit="栏目{i}要点{j}">{_esc(p)}</li>'
                for j, p in enumerate(pts[:3], start=1)
            )
            pts_html = f'<ul class="ac-points opt-list">{li_html}</ul>'
        formula_txt = str(sec.get("formula") or "").strip()
        formula_html = (
            f'<div class="ac-formula num" data-yf-edit="核心公式{i}">{_esc(formula_txt)}</div>'
            if formula_txt
            else ""
        )
        sec_blocks.append(
            f'      <article class="ac-card{span_cls}">'
            f'<h2 class="ac-card-title" data-yf-edit="栏目标题{i}">{_esc(sec.get("title", f"0{i}"))}</h2>'
            f'<p class="ac-card-body" data-yf-edit="栏目正文{i}">{_esc(sec.get("body", ""))}</p>'
            f"{formula_html}{pts_html}"
            f"</article>"
        )

    qr_html = ""
    if qr_url:
        svg = _build_inline_qr_svg(qr_url, palette_name, px=96, theme=theme)
        qr_html = (
            f'<div class="qr-safe-box">'
            f'<div class="qr-frame">{svg}</div>'
            f'<span class="qr-caption" data-yf-edit="扫码提示">{_esc(qr_label)}</span>'
            f"</div>"
        )

    css = """
    [data-yf-poster] {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: min(4.2cqw, 3.4cqh);
      gap: min(2.2cqw, 1.8cqh);
    }
    .ac-header {
      background: var(--ink);
      color: var(--bg);
      border-radius: var(--r-outer);
      border-left: 10px solid var(--accent);
      padding: min(3.4cqw, 2.6cqh) min(4cqw, 3.2cqh);
      display: flex;
      flex-direction: column;
      gap: 1.1cqh;
    }
    .ac-conf {
      font-size: min(2cqw, 1.6cqh);
      letter-spacing: 0.14em;
      font-weight: 600;
      color: var(--bg);
    }
    .ac-title {
      font-family: var(--font-display);
      font-size: min(4.3cqw, 3.3cqh);
      line-height: 1.24;
      font-weight: 700;
      color: var(--bg);
    }
    .ac-authors {
      font-size: min(2.1cqw, 1.65cqh);
      color: var(--bg);
      line-height: 1.45;
    }
    .ac-metrics {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: min(1.8cqw, 1.4cqh);
    }
    .ac-metric {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: min(2.2cqw, 1.7cqh);
      display: flex;
      flex-direction: column;
      gap: 0.4em;
    }
    .ac-metric-val {
      font-size: min(4.4cqw, 3.4cqh);
      font-weight: 700;
      color: var(--ink);
      line-height: 1.1;
    }
    .ac-metric-lbl {
      font-size: min(1.85cqw, 1.45cqh);
      color: var(--text-secondary);
      font-weight: 600;
    }
    .ac-grid {
      flex: 1 1 auto;
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: min(2cqw, 1.6cqh);
      align-content: stretch;
    }
    .ac-card {
      position: relative;
      overflow: hidden;
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: calc(min(2.5cqw, 2cqh) + 4px) min(2.5cqw, 2cqh) min(2.5cqw, 2cqh);
      display: flex;
      flex-direction: column;
      gap: min(1.5cqw, 1.2cqh);
    }
    .ac-card::before {
      content: "";
      position: absolute;
      inset: 0 0 auto 0;
      height: 4px;
      background: var(--accent);
      pointer-events: none;
    }
    .ac-card-wide { grid-column: 1 / -1; }
    .ac-card-title {
      font-size: min(2.6cqw, 2.05cqh);
      font-weight: 700;
      color: var(--ink);
    }
    .ac-card-body {
      font-size: min(2.05cqw, 1.6cqh);
      line-height: 1.55;
      color: var(--ink);
    }
    .ac-formula {
      background: var(--bg);
      border: 1px solid var(--border-subtle);
      border-radius: 6px;
      padding: 0.65em 0.9em;
      font-size: min(1.95cqw, 1.55cqh);
      font-weight: 600;
      color: var(--ink);
    }
    .ac-points {
      font-size: min(1.9cqw, 1.5cqh);
      line-height: 1.5;
      color: var(--text-secondary);
      display: flex;
      flex-direction: column;
      gap: 0.35em;
    }
    .ac-footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.5cqw;
      padding-top: min(1.8cqw, 1.4cqh);
      border-top: 2px solid var(--border-subtle);
    }
    .ac-contact {
      font-size: min(1.95cqw, 1.55cqh);
      color: var(--ink);
      font-weight: 600;
    }
    .qr-caption {
      font-size: min(1.65cqw, 1.35cqh);
      color: var(--ink);
      font-weight: 600;
    }
    @container (min-aspect-ratio: 11 / 10) {
      .ac-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
      .ac-card-wide { grid-column: auto; }
    }
    """
    chart_html = _render_embedded_editorial_chart(
        spec,
        palette_name=palette_name,
        theme=theme,
        width=960,
        height=340,
        ns="yfac",
    )
    chart_block = f"\n{chart_html}" if chart_html else ""
    conf_html = f'      <span class="ac-conf" data-yf-edit="会议名称">{_esc(conference)}</span>\n' if conference else ""
    body = f"""    <header class="ac-header" data-yf-layer="学术标题栏">
{conf_html}      <h1 class="ac-title" data-yf-edit="论文标题">{_esc(title)}</h1>
      <p class="ac-authors" data-yf-edit="作者与单位">{_esc(authors)} · {_esc(affiliation)}</p>
    </header>
    <section class="ac-metrics" data-yf-layer="核心指标条">
{metrics_html}
    </section>{chart_block}
    <section class="ac-grid" data-yf-layer="三栏学术正文">
{chr(10).join(sec_blocks)}
    </section>
    <footer class="ac-footer" data-yf-layer="会议脚注与扫码">
      <span class="ac-contact" data-yf-edit="联系信息">{_esc(cta)}</span>
      {qr_html}
    </footer>"""
    return _base_document(
        page_title=title,
        palette_name=palette_name,
        font_style=font_style,
        aria_label="学术会议海报",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_product_launch(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    eyebrow = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("brand") or "").strip()
    title = str(spec.get("title") or "声场校准仪 S4\n桌面级参考声学").strip()
    subtitle = str(spec.get("subtitle") or "全铝一体切削声腔与双核实时补偿芯片，让书房与录音棚拥有一致的平直频响。").strip()
    cta = str(spec.get("cta") or "首发预约开启 · 享三年原厂质保").strip()
    brand_name = str(spec.get("brand") or "").strip()
    brand_style = str(spec.get("brand_style") or "diamond").strip()
    qr_url = str(spec.get("qr_url") or "").strip()
    qr_label = str(spec.get("qr_label") or "扫码了解规格").strip()
    price_tag = str(spec.get("price_tag") or "").strip()
    hero_image_raw = spec.get("hero_image") or spec.get("product_image")
    has_hero_image = bool(hero_image_raw and Path(str(hero_image_raw)).is_file())

    default_metrics = [
        {"value": "0.3 dB", "label": "全频段频响波动"},
        {"value": "124 dB", "label": "动态范围信噪比"},
        {"value": "1.2 ms", "label": "超低延迟总线"},
    ]
    raw_metrics = spec.get("metrics")
    if has_hero_image and not raw_metrics:
        metrics: list[dict[str, str]] = []
    else:
        metrics = _normalize_metrics(raw_metrics, default_metrics)
    default_features = [
        "双麦克风近场自适应房间驻波消除",
        "支持 USB-C 与平衡卡农双链路直连",
        "静音无风扇热管散热，底噪低于 14 dBA",
    ]
    features = spec.get("features") or default_features

    brand_html = ""
    if brand_name:
        svg = _build_inline_brand_svg(brand_name, palette_name, style=brand_style, width=190, height=54, theme=theme)
        brand_html = f'<div class="brand-safe-box" data-yf-layer="品牌徽标">{svg}</div>'

    qr_html = ""
    if qr_url:
        svg = _build_inline_qr_svg(qr_url, palette_name, px=104, theme=theme)
        qr_html = (
            f'<div class="qr-safe-box" data-yf-layer="二维码">'
            f'<div class="qr-frame">{svg}</div>'
            f'<span class="qr-caption" data-yf-edit="扫码提示">{_esc(qr_label)}</span>'
            f"</div>"
        )

    metrics_html = "\n".join(
        f'      <div class="pl-metric r-concentric-inner">'
        f'<strong class="pl-num num" data-yf-edit="核心指标{i}">{_esc(m.get("value", ""))}</strong>'
        f'<span class="pl-lbl" data-yf-edit="指标说明{i}">{_esc(m.get("label", ""))}</span>'
        f"</div>"
        for i, m in enumerate(metrics[:3], start=1)
    )
    feat_items = [f if isinstance(f, str) else f.get("title", "") for f in features[:4]]
    feat_cols = 3 if len(feat_items) == 3 else (2 if len(feat_items) in (2, 4) else 1)
    feats_html = "\n".join(
        f'      <li class="pl-feat-card" data-yf-edit="卖点{i}">'
        f'<span class="pl-feat-num num">{i:02d}</span>'
        f'<span class="pl-feat-text">{_esc(ft)}</span>'
        f"</li>"
        for i, ft in enumerate(feat_items, start=1)
    )

    chart_html = _render_embedded_editorial_chart(
        spec,
        palette_name=palette_name,
        theme=theme,
        width=880,
        height=360,
        ns="yfpl",
    )
    price_html = (
        f'<div class="pl-price-badge num" data-yf-edit="价格锚点">{_esc(price_tag)}</div>'
        if price_tag
        else ""
    )
    hero_stage_html = ""
    if has_hero_image:
        hero_uri = _image_to_data_uri(str(hero_image_raw))
        hero_stage_html = (
            f'<div class="pl-hero-stage" data-yf-layer="主视觉商品">'
            f'<img src="{hero_uri}" alt="{_esc(title.replace(chr(10), " "))}">'
            f"</div>"
        )

    title_html = "<br>".join(_esc(line) for line in title.splitlines() if line.strip())
    css = """
    [data-yf-poster] {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: min(5.8cqw, 4.8cqh);
      gap: min(2.6cqw, 2.2cqh);
    }
    .pl-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2cqw;
    }
    .pl-top .eyebrow-pill {
      font-size: min(2.25cqw, 1.85cqh);
      padding: 0.55em 1.2em;
    }
    .pl-hero {
      display: flex;
      flex-direction: column;
      gap: min(2.2cqw, 1.8cqh);
    }
    .pl-title {
      font-family: var(--font-display);
      font-size: min(9.2cqw, 7.2cqh);
      line-height: 1.13;
      font-weight: 700;
      color: var(--ink);
    }
    .pl-hero .accent-bar { width: 16cqw; }
    .pl-sub {
      font-size: min(2.75cqw, 2.2cqh);
      line-height: 1.55;
      color: var(--text-secondary);
      max-width: 92%;
    }
    .pl-metrics {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: min(1.8cqw, 1.5cqh);
    }
    .pl-metric {
      position: relative;
      overflow: hidden;
      background: var(--bg);
      border: 1px solid var(--border-subtle);
      padding: calc(min(2.6cqw, 2.1cqh) + 4px) min(2cqw, 1.6cqh) min(2.6cqw, 2.1cqh);
      display: flex;
      flex-direction: column;
      gap: 0.55em;
    }
    .pl-metric::before {
      content: "";
      position: absolute;
      inset: 0 0 auto 0;
      height: 4px;
      background: var(--accent);
      pointer-events: none;
    }
    .pl-num {
      font-size: min(5.8cqw, 4.5cqh);
      font-weight: 700;
      color: var(--ink);
      line-height: 1.08;
    }
    .pl-lbl {
      font-size: min(2cqw, 1.65cqh);
      color: var(--text-secondary);
      font-weight: 600;
    }
    .pl-features {
      background: transparent;
      border: none;
      padding: 0;
    }
    .pl-feat-grid {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: min(1.8cqw, 1.5cqh);
      list-style: none;
      margin: 0;
      padding: 0;
    }
    .pl-feat-card {
      background: var(--surface-2);
      border: 1px solid var(--border-subtle);
      border-top: 4px solid var(--accent);
      border-radius: var(--r-inner);
      padding: min(1.9cqw, 1.5cqh) min(1.75cqw, 1.45cqh);
      display: flex;
      flex-direction: column;
      gap: 0.5em;
    }
    .pl-feat-num {
      font-family: var(--font-display);
      font-size: min(2.9cqw, 2.3cqh);
      font-weight: 800;
      color: var(--accent);
      line-height: 1;
    }
    .pl-feat-text {
      font-size: min(2.1cqw, 1.72cqh);
      line-height: 1.5;
      font-weight: 600;
      color: var(--ink);
      word-break: normal;
      overflow-wrap: break-word;
      line-break: strict;
    }
    .pl-footer {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.2cqw;
      background: var(--surface-2);
      border: 1px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: min(1.8cqw, 1.45cqh) min(2.4cqw, 2.0cqh);
    }
    .pl-footer .cta-pill {
      font-size: min(2.45cqw, 2cqh);
      padding: 0.72em 1.45em;
    }
    .qr-caption {
      font-size: min(1.75cqw, 1.45cqh);
      color: var(--ink);
      font-weight: 600;
    }
    .pl-hero-grid {
      display: grid;
      grid-template-columns: minmax(0, 0.92fr) minmax(0, 1.08fr);
      gap: min(2.4cqw, 2.0cqh);
      align-items: center;
    }
    .pl-hero-grid .pl-title {
      font-size: min(6.6cqw, 5.2cqh);
    }
    .pl-hero-grid .pl-sub {
      font-size: min(2.35cqw, 1.9cqh);
      max-width: 100%;
    }
    .pl-price-badge {
      display: inline-flex;
      align-items: center;
      align-self: flex-start;
      background: var(--cta-bg);
      color: var(--cta-fg);
      border-radius: var(--r-inner);
      padding: 0.45em 1.05em;
      font-size: min(3.2cqw, 2.5cqh);
      font-weight: 800;
      letter-spacing: 0.03em;
    }
    .pl-hero-stage {
      width: 100%;
      aspect-ratio: 8 / 9;
      max-height: 56cqh;
      border-radius: var(--r-inner);
      overflow: hidden;
      border: none;
      background: transparent;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    .pl-hero-stage img {
      width: 100%;
      height: 100%;
      object-fit: contain;
      display: block;
    }
    """
    if has_hero_image:
        hero_section = f"""    <section class="pl-hero-grid">
      <div class="pl-hero" data-yf-layer="产品主标与卖点">
        <h1 class="pl-title" data-yf-edit="主标题">{title_html}</h1>
        <div class="accent-bar"></div>
        <p class="pl-sub" data-yf-edit="副标题">{_esc(subtitle)}</p>
        {price_html}
      </div>
      {hero_stage_html}
    </section>"""
    else:
        hero_section = f"""    <section class="pl-hero" data-yf-layer="产品主标与卖点">
      <h1 class="pl-title" data-yf-edit="主标题">{title_html}</h1>
      <div class="accent-bar"></div>
      <p class="pl-sub" data-yf-edit="副标题">{_esc(subtitle)}</p>
      {price_html}
    </section>"""
    metrics_block = (
        f"""\n    <section class="pl-metrics r-concentric-wrap" data-yf-layer="核心性能指标">\n{metrics_html}\n    </section>"""
        if metrics
        else ""
    )
    chart_block = f"\n{chart_html}" if chart_html else ""
    eyebrow_html = f'<span class="eyebrow-pill" data-yf-edit="眉标">{_esc(eyebrow)}</span>' if eyebrow else ""
    top_html = (
        f'    <header class="pl-top" data-yf-layer="发布眉标">\n      {eyebrow_html}\n      {brand_html}\n    </header>\n'
        if (eyebrow_html or brand_html)
        else ""
    )
    body = f"""{top_html}{hero_section}{metrics_block}{chart_block}
    <section class="pl-features" data-yf-layer="特性要点">
      <ul class="pl-feat-grid" style="grid-template-columns: repeat({feat_cols}, minmax(0, 1fr));">
{feats_html}
      </ul>
    </section>
    <footer class="pl-footer" data-yf-layer="行动提示">
      <span class="cta-pill" data-yf-edit="行动提示">{_esc(cta)}</span>
      {qr_html}
    </footer>"""
    return _base_document(
        page_title=title.replace("\n", " "),
        palette_name=palette_name,
        font_style=font_style,
        aria_label="产品发布海报",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_social_cover(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    eyebrow = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("brand") or "").strip()
    title = str(spec.get("title") or "用感知色板与容器查询\n重塑多端封面体系").strip()
    subtitle = str(spec.get("subtitle") or "一套源稿自适应公众号横幅、小红书竖图与开源项目卡片。").strip()
    cta = str(spec.get("cta") or "阅读完整指南").strip()
    metric_item = _normalize_metric_item(
        spec.get("metric"),
        default_val="7 大平台",
        default_lbl="同源响应式尺寸覆盖",
    )
    metric_val = metric_item["value"] or "7 大平台"
    metric_lbl = metric_item["label"]
    raw_highlights = spec.get("meta") or spec.get("features")
    highlights = _normalize_meta(
        raw_highlights,
        [
            {"label": "色彩", "value": "OKLCH 感知色板"},
            {"label": "版式", "value": "容器查询自适应"},
            {"label": "规格", "value": "多端高清直出"},
        ],
    )[:3]
    brand_name = str(spec.get("brand") or "").strip()
    brand_style = str(spec.get("brand_style") or "minimal-grid").strip()
    brand_sub = str(spec.get("brand_subtitle") or "").strip()
    qr_url = str(spec.get("qr_url") or "").strip()
    qr_label = str(spec.get("qr_label") or "扫码查看").strip()

    brand_html = ""
    if brand_name:
        svg = _build_inline_brand_svg(
            brand_name,
            palette_name,
            style=brand_style,
            subtitle=brand_sub,
            icon_only=False,
            width=168,
            height=48,
            theme=theme,
            transparent_bg=True,
        )
        brand_html = f'<div class="brand-safe-box sc-brand">{svg}</div>'

    qr_html = ""
    if qr_url:
        svg = _build_inline_qr_svg(qr_url, palette_name, px=84, theme=theme)
        qr_html = (
            f'<div class="qr-safe-box sc-qr">'
            f'<div class="qr-frame">{svg}</div>'
            f'<span class="qr-caption" data-yf-edit="扫码提示">{_esc(qr_label)}</span>'
            f"</div>"
        )

    highlights_html = "\n".join(
        f'      <div class="sc-hl-item">'
        f'<span class="sc-hl-label" data-yf-edit="要点标签{i}">{_esc(m["label"])}</span>'
        f'<strong class="sc-hl-val" data-yf-edit="要点内容{i}">{_esc(m["value"])}</strong>'
        f"</div>"
        for i, m in enumerate(highlights, start=1)
    )

    title_html = "<br>".join(_esc(line) for line in title.splitlines() if line.strip())
    css = """
    [data-yf-poster] {
      display: flex;
      flex-direction: column;
      justify-content: flex-start;
      padding: min(6cqw, 4.8cqh);
      gap: min(3.2cqw, 2.5cqh);
    }
    .sc-top {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.4cqw;
      flex-shrink: 0;
    }
    .sc-top .eyebrow-pill {
      font-size: min(2.4cqw, 2.0cqh);
      padding: 0.52em 1.25em;
    }
    .sc-brand svg {
      width: clamp(128px, 17cqw, 176px);
      height: auto;
    }
    .sc-main {
      flex: 1 1 auto;
      display: flex;
      flex-direction: column;
      justify-content: center;
      gap: min(2.8cqw, 2.3cqh);
    }
    .sc-title {
      font-family: var(--font-display);
      font-size: clamp(52px, 7.2cqw, 86px);
      line-height: 1.14;
      font-weight: 700;
      color: var(--ink);
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .sc-main .accent-bar { width: min(16cqw, 16cqh); }
    .sc-sub {
      font-size: min(3.3cqw, 2.6cqh);
      line-height: 1.54;
      color: var(--text-secondary);
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .sc-highlights {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(0, 1fr));
      gap: min(2.2cqw, 1.8cqh);
      flex-shrink: 0;
    }
    .sc-hl-item {
      background: var(--surface-2);
      border: 1px solid var(--border-subtle);
      border-left: 3.5px solid var(--accent);
      border-radius: var(--r-inner);
      padding: min(2.8cqw, 2.2cqh) min(2.5cqw, 2.0cqh);
      display: flex;
      flex-direction: column;
      gap: 0.4em;
    }
    .sc-hl-label {
      font-size: min(2.05cqw, 1.65cqh);
      color: var(--text-secondary);
      letter-spacing: 0.1em;
      font-weight: 600;
    }
    .sc-hl-val {
      font-size: min(2.55cqw, 2.05cqh);
      color: var(--ink);
      line-height: 1.35;
      font-weight: 700;
      text-wrap: pretty;
      word-break: keep-all;
      overflow-wrap: break-word;
    }
    .sc-side {
      position: relative;
      overflow: hidden;
      flex-shrink: 0;
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      box-shadow: var(--shadow-soft);
      padding: calc(min(3.4cqw, 2.8cqh) + 4px) min(3.4cqw, 2.8cqh) min(3.4cqw, 2.8cqh);
      display: flex;
      flex-direction: row;
      align-items: center;
      justify-content: space-between;
      gap: min(3cqw, 2.5cqh);
    }
    .sc-side::before {
      content: "";
      position: absolute;
      left: 20px;
      right: 20px;
      top: 0;
      height: 4px;
      border-radius: 0 0 3px 3px;
      background: var(--accent);
      pointer-events: none;
    }
    .sc-metric-box {
      flex: 1 1 auto;
      background: var(--bg);
      border: 1px solid var(--border-subtle);
      padding: min(3cqw, 2.5cqh) min(3.2cqw, 2.7cqh);
      display: flex;
      flex-direction: column;
      gap: 0.45em;
    }
    .sc-metric-val {
      font-size: min(6.2cqw, 5.0cqh);
      font-weight: 700;
      color: var(--ink);
      line-height: 1.1;
    }
    .sc-metric-lbl {
      font-size: min(2.25cqw, 1.85cqh);
      color: var(--text-secondary);
      font-weight: 600;
    }
    .sc-side-foot {
      display: flex;
      align-items: center;
      gap: min(2.4cqw, 2.0cqh);
      flex-shrink: 0;
    }
    .sc-side .cta-pill {
      background: var(--cta-bg);
      color: var(--cta-fg);
      font-size: min(2.55cqw, 2.05cqh);
      padding: 0.75em 1.4em;
      white-space: nowrap;
    }
    .sc-qr .qr-caption {
      font-size: min(1.7cqw, 1.4cqh);
      color: var(--ink);
      font-weight: 600;
      white-space: nowrap;
    }
    @media (min-aspect-ratio: 6 / 5) {
      [data-yf-poster] {
        display: grid;
        grid-template-columns: minmax(0, 1.58fr) minmax(0, 1fr);
        grid-template-rows: auto 1fr auto;
        grid-template-areas:
          "top side"
          "main side"
          "highlights side";
        align-items: center;
        column-gap: 3.8cqw;
        row-gap: 2.6cqh;
        padding: 6.2cqh 4.8cqw;
      }
      .sc-top { grid-area: top; }
      .sc-main { grid-area: main; gap: 2.4cqh; justify-content: center; }
      .sc-highlights { grid-area: highlights; gap: 1.4cqw; }
      .sc-side {
        grid-area: side;
        align-self: center;
        flex-direction: column;
        align-items: stretch;
        justify-content: center;
        padding: calc(clamp(16px, 3.6cqh, 24px) + 4px) clamp(16px, 2.2cqw, 24px) clamp(16px, 3.6cqh, 24px);
        gap: clamp(12px, 3.0cqh, 18px);
      }
      .sc-top .eyebrow-pill { font-size: min(1.75cqw, 4cqh); padding: 0.42em 1.05em; }
      .sc-brand svg { width: clamp(120px, 15.5cqw, 168px); }
      .sc-title { font-size: min(4.6cqw, 10.2cqh); line-height: 1.13; }
      .sc-main .accent-bar { width: 11cqw; height: 4px; }
      .sc-sub { font-size: min(1.95cqw, 4.3cqh); line-height: 1.42; }
      .sc-hl-item { padding: 1.8cqh 1.2cqw; gap: 0.25em; }
      .sc-hl-label { font-size: min(1.25cqw, 3cqh); }
      .sc-hl-val { font-size: min(1.55cqw, 3.6cqh); }
      .sc-metric-box { padding: clamp(12px, 2.8cqh, 20px) clamp(14px, 1.8cqw, 20px); }
      .sc-metric-val { font-size: min(3.6cqw, 8.6cqh); }
      .sc-metric-lbl { font-size: min(1.5cqw, 3.6cqh); }
      .sc-side-foot { justify-content: space-between; width: 100%; gap: clamp(8px, 1.3cqw, 14px); }
      .sc-side .cta-pill {
        flex: 1 1 auto;
        min-width: 0;
        text-align: center;
        font-size: min(1.65cqw, 3.9cqh);
        padding: 0.56em 0.9em;
      }
      .sc-qr { padding: 6px; gap: 4px; }
      .sc-qr .qr-frame { padding: 4px; }
      .sc-qr .qr-frame svg { width: clamp(58px, 7.4cqw, 82px); height: auto; display: block; }
      .sc-qr .qr-caption { font-size: min(1.3cqw, 3.1cqh); line-height: 1.15; white-space: nowrap; }
    }
    @media (min-aspect-ratio: 21 / 10) {
      [data-yf-poster] {
        padding: 4.8cqh 3.8cqw;
        column-gap: 3.0cqw;
        row-gap: 1.8cqh;
      }
      .sc-top .eyebrow-pill { font-size: min(1.45cqw, 4.2cqh); padding: 0.34em 0.9em; }
      .sc-brand svg { width: clamp(110px, 13.8cqw, 148px); }
      .sc-main { gap: 1.6cqh; }
      .sc-title { font-size: min(3.9cqw, 10.2cqh); line-height: 1.12; }
      .sc-sub { font-size: min(1.65cqw, 4.5cqh); line-height: 1.35; }
      .sc-hl-item { padding: 1.3cqh 1.0cqw; }
      .sc-hl-label { font-size: min(1.12cqw, 3.1cqh); }
      .sc-hl-val { font-size: min(1.35cqw, 3.8cqh); }
      .sc-side {
        padding: calc(clamp(10px, 2.6cqh, 15px) + 4px) clamp(12px, 1.5cqw, 18px) clamp(10px, 2.6cqh, 15px);
        gap: clamp(8px, 2.0cqh, 12px);
      }
      .sc-metric-box { padding: clamp(8px, 2.1cqh, 13px) clamp(10px, 1.4cqw, 16px); }
      .sc-metric-val { font-size: min(3.0cqw, 8.6cqh); }
      .sc-metric-lbl { font-size: min(1.3cqw, 3.8cqh); }
      .sc-side .cta-pill { font-size: min(1.4cqw, 4.0cqh); padding: 0.46em 0.78em; }
      .sc-qr { padding: 5px; gap: 3px; }
      .sc-qr .qr-frame { padding: 3px; }
      .sc-qr .qr-frame svg { width: clamp(46px, 5.8cqw, 60px); height: auto; display: block; }
      .sc-qr .qr-caption { font-size: min(1.15cqw, 3.0cqh); line-height: 1.15; white-space: nowrap; }
    }
    """
    eyebrow_html = f'<span class="eyebrow-pill" data-yf-edit="眉标">{_esc(eyebrow)}</span>' if eyebrow else ""
    top_html = (
        f'    <header class="sc-top" data-yf-layer="封面眉标">\n      {eyebrow_html}\n      {brand_html}\n    </header>\n'
        if (eyebrow_html or brand_html)
        else ""
    )
    body = f"""{top_html}    <section class="sc-main" data-yf-layer="封面主标">
      <h1 class="sc-title" data-yf-edit="主标题">{title_html}</h1>
      <div class="accent-bar"></div>
      <p class="sc-sub" data-yf-edit="副标题">{_esc(subtitle)}</p>
    </section>
    <section class="sc-highlights" data-yf-layer="封面要点">
{highlights_html}
    </section>
    <aside class="sc-side r-concentric-wrap" data-yf-layer="封面信息卡">
      <div class="sc-metric-box r-concentric-inner">
        <strong class="sc-metric-val num" data-yf-edit="核心指标">{_esc(metric_val)}</strong>
        <span class="sc-metric-lbl" data-yf-edit="指标说明">{_esc(metric_lbl)}</span>
      </div>
      <div class="sc-side-foot">
        <span class="cta-pill" data-yf-edit="行动提示">{_esc(cta)}</span>
        {qr_html}
      </div>
    </aside>"""
    return _base_document(
        page_title=title.replace("\n", " "),
        palette_name=palette_name,
        font_style=font_style,
        aria_label="多平台社媒封面",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


def _render_recruit_poster(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    eyebrow = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("brand") or "").strip()
    title = str(spec.get("title") or "与我们共建\n开放视觉工具链").strip()
    subtitle = str(spec.get("subtitle") or "寻找兼具工程落地能力与版式审美判断的同伴，一起打磨真正好用的开源创作工具。").strip()
    deadline = str(spec.get("deadline") or "投递截止：2026.10.31").strip()
    cta = str(spec.get("cta") or "扫码提交作品集与简历").strip()
    qr_url = str(spec.get("qr_url") or "https://github.com/huaian1124/yf-design").strip()
    qr_label = str(spec.get("qr_label") or "扫码报名通道").strip()

    default_roles = [
        {"title": "视觉与版式设计", "tag": "全职 / 实习", "desc": "负责海报模板、色彩系统与出版排版规范设计。"},
        {"title": "Python 工具链工程", "tag": "全职 / 实习", "desc": "参与渲染引擎、自动化审计与文档管线研发。"},
    ]
    roles = spec.get("roles") or default_roles
    default_reqs = [
        "具备独立作品集或可复现开源仓库，注重细节与交付质量",
        "熟悉中文排印规范、矢量图形或现代前端容器布局者优先",
        "认同透明协作与自动化测试文化，乐于打磨基础体验",
    ]
    reqs = spec.get("requirements") or default_reqs

    roles_html = "\n".join(
        f'      <div class="rc-role r-concentric-inner">'
        f'<div class="rc-role-head">'
        f'<strong class="rc-role-title" data-yf-edit="岗位名称{i}">{_esc(r if isinstance(r, str) else r.get("title", ""))}</strong>'
        f'<span class="rc-role-tag" data-yf-edit="岗位类型{i}">{_esc("" if isinstance(r, str) else (r.get("tag") or "开放申请"))}</span>'
        f"</div>"
        f'<p class="rc-role-desc" data-yf-edit="岗位职责{i}">{_esc("" if isinstance(r, str) else r.get("desc", ""))}</p>'
        f"</div>"
        for i, r in enumerate(roles[:4], start=1)
    )
    reqs_html = "\n".join(
        f'      <li data-yf-edit="招募要求{i}">{_esc(req)}</li>'
        for i, req in enumerate(reqs[:4], start=1)
    )

    qr_svg_html = _build_inline_qr_svg(qr_url, palette_name, px=108, theme=theme)
    title_html = "<br>".join(_esc(line) for line in title.splitlines() if line.strip())
    css = """
    [data-yf-poster] {
      display: flex;
      flex-direction: column;
      justify-content: space-between;
      padding: min(5.4cqw, 4.5cqh);
      gap: min(2.3cqw, 1.9cqh);
    }
    .rc-hero {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: min(2cqw, 1.6cqh);
    }
    .rc-hero .eyebrow-pill {
      font-size: min(2.15cqw, 1.8cqh);
      padding: 0.5em 1.2em;
    }
    .rc-title {
      font-family: var(--font-display);
      font-size: min(8.6cqw, 6.8cqh);
      line-height: 1.14;
      font-weight: 700;
      color: var(--ink);
    }
    .rc-hero .accent-bar { width: 15cqw; }
    .rc-sub {
      font-size: min(2.55cqw, 2.05cqh);
      line-height: 1.5;
      color: var(--text-secondary);
    }
    .rc-roles {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: min(2cqw, 1.6cqh);
    }
    .rc-role {
      position: relative;
      overflow: hidden;
      background: var(--bg);
      border: 1px solid var(--border-subtle);
      padding: calc(min(2.4cqw, 1.9cqh) + 4px) min(2.4cqw, 1.9cqh) min(2.4cqw, 1.9cqh);
      display: flex;
      flex-direction: column;
      gap: 0.7em;
    }
    .rc-role::before {
      content: "";
      position: absolute;
      inset: 0 0 auto 0;
      height: 4px;
      background: var(--accent);
      pointer-events: none;
    }
    .rc-role-head {
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 1cqw;
    }
    .rc-role-title {
      font-size: min(2.6cqw, 2.1cqh);
      font-weight: 700;
      color: var(--ink);
    }
    .rc-role-tag {
      font-size: min(1.85cqw, 1.5cqh);
      color: var(--text-secondary);
      font-weight: 600;
      white-space: nowrap;
    }
    .rc-role-desc {
      font-size: min(2.1cqw, 1.7cqh);
      line-height: 1.5;
      color: var(--text-secondary);
    }
    .rc-reqs {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-inner);
      padding: min(2.3cqw, 1.9cqh) min(3cqw, 2.4cqh);
      display: flex;
      flex-direction: column;
      gap: 0.7em;
    }
    .rc-reqs-title {
      font-size: min(2.3cqw, 1.85cqh);
      font-weight: 700;
      color: var(--ink);
    }
    .rc-reqs-list {
      font-size: min(2.1cqw, 1.7cqh);
      line-height: 1.48;
      color: var(--ink);
      display: flex;
      flex-direction: column;
      gap: 0.45em;
    }
    .rc-footer {
      background: var(--surface-2);
      border: 1.5px solid var(--border-subtle);
      border-radius: var(--r-outer);
      padding: min(2.4cqw, 2cqh) min(3cqw, 2.5cqh);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 2.5cqw;
    }
    .rc-footer-info {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 1.1cqh;
    }
    .rc-footer .cta-pill {
      font-size: min(2.3cqw, 1.85cqh);
      padding: 0.6em 1.25em;
    }
    .rc-cta-note {
      font-size: min(2.2cqw, 1.8cqh);
      color: var(--ink);
      font-weight: 600;
    }
    .qr-caption {
      font-size: min(1.75cqw, 1.45cqh);
      color: var(--ink);
      font-weight: 600;
    }
    """
    eyebrow_html = f'      <span class="eyebrow-pill" data-yf-edit="眉标">{_esc(eyebrow)}</span>\n' if eyebrow else ""
    body = f"""    <header class="rc-hero" data-yf-layer="招募主标">
{eyebrow_html}      <h1 class="rc-title" data-yf-edit="主标题">{title_html}</h1>
      <div class="accent-bar"></div>
      <p class="rc-sub" data-yf-edit="副标题">{_esc(subtitle)}</p>
    </header>
    <section class="rc-roles r-concentric-wrap" data-yf-layer="开放岗位">
{roles_html}
    </section>
    <section class="rc-reqs" data-yf-layer="招募要求">
      <h2 class="rc-reqs-title" data-yf-edit="要求标题">我们期待这样的你</h2>
      <ul class="rc-reqs-list opt-list">
{reqs_html}
      </ul>
    </section>
    <footer class="rc-footer" data-yf-layer="报名与截止">
      <div class="rc-footer-info">
        <span class="cta-pill num" data-yf-edit="截止时间">{_esc(deadline)}</span>
        <span class="rc-cta-note" data-yf-edit="行动提示">{_esc(cta)}</span>
      </div>
      <div class="qr-safe-box">
        <div class="qr-frame">{qr_svg_html}</div>
        <span class="qr-caption" data-yf-edit="扫码提示">{_esc(qr_label)}</span>
      </div>
    </footer>"""
    return _base_document(
        page_title=title.replace("\n", " "),
        palette_name=palette_name,
        font_style=font_style,
        aria_label="招募招新海报",
        extra_css=css,
        body_html=body,
        theme=theme,
    )


_TEMPLATE_RENDERERS = {
    "event-poster": _render_event_poster,
    "academic-poster": _render_academic_poster,
    "product-launch": _render_product_launch,
    "social-cover": _render_social_cover,
    "recruit-poster": _render_recruit_poster,
}


def generate_poster_html(
    spec: dict[str, Any],
    out_html: Path,
    *,
    theme_path: Path | None = None,
    reference_image: Path | None = None,
    extracted_out: Path | None = None,
) -> dict[str, Any]:
    """根据模板与结构化规格生成离线零 Tailwind 响应式海报 HTML 源稿（支持外部主题与参考图抽色）。"""
    template_key = str(spec.get("template") or "event-poster").strip().lower()
    if template_key not in TEMPLATES:
        raise ValueError(f"未知海报模板 {template_key!r}，可选：{', '.join(TEMPLATES)}")
    tpl_meta = TEMPLATES[template_key]

    eff_theme_path = theme_path
    if eff_theme_path is None and spec.get("theme_path"):
        eff_theme_path = Path(str(spec["theme_path"]))
    eff_ref = reference_image
    if eff_ref is None and eff_theme_path is None and spec.get("reference_image"):
        eff_ref = Path(str(spec["reference_image"]))

    raw_palette = str(spec.get("palette") or "").strip().lower()
    if eff_ref is None and eff_theme_path is None:
        palette_name: str | None = raw_palette or tpl_meta["default_palette"]
    else:
        palette_name = raw_palette if raw_palette in palette.ALL_PALETTES else None

    explicit_font = str(spec.get("font_style") or "").strip().lower() or None
    if explicit_font and explicit_font not in palette.FONT_PRESETS:
        raise ValueError(f"未知字体预设 {explicit_font!r}，可选：{', '.join(palette.FONT_PRESETS)}")

    resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
        palette_name=palette_name,
        font_style=explicit_font,
        theme_path=eff_theme_path,
        reference_image=eff_ref,
        extracted_out=extracted_out,
    )
    font_style = explicit_font or resolved_theme.get("font_style") or tpl_meta["default_font"]
    if font_style not in palette.FONT_PRESETS:
        raise ValueError(f"未知字体预设 {font_style!r}，可选：{', '.join(palette.FONT_PRESETS)}")

    html_doc = _TEMPLATE_RENDERERS[template_key](
        spec,
        None if (eff_ref is not None or eff_theme_path is not None) else palette_name,
        font_style,
        theme=resolved_theme,
    )
    out_path = Path(out_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_doc, encoding="utf-8")
    result: dict[str, Any] = {
        "ok": True,
        "template": template_key,
        "output": str(out_path),
        "palette": palette_name if (eff_ref is None and eff_theme_path is None) else "custom",
        "font_style": font_style,
        "academic": bool(spec.get("academic", tpl_meta["academic"])),
        "default_size": tpl_meta["default_size"],
        "has_qr": bool(spec.get("qr_url") or template_key == "recruit-poster"),
        "has_brand": bool(spec.get("brand")),
        "theme_colors": {
            "bg": resolved_theme["bg"],
            "ink": resolved_theme["ink"],
            "accent": resolved_theme["accent"],
            "polarity": resolved_theme["polarity"],
        },
    }
    if resolved_theme_path is not None:
        result["theme_path"] = str(resolved_theme_path)
    if eff_ref is not None and extracted_out is not None:
        result["extracted_theme"] = str(extracted_out)
    return result


def _resolve_targets(
    template_key: str,
    sizes: Any = None,
    platforms: Any = None,
) -> list[tuple[str | None, poster.Size]]:
    targets: list[tuple[str | None, poster.Size]] = []
    if platforms:
        plat_list = [p.strip().lower() for p in (platforms.split(",") if isinstance(platforms, str) else platforms) if str(p).strip()]
        for p in plat_list:
            if p not in PLATFORM_ALIASES:
                raise ValueError(f"未知平台简写 {p!r}，可选：{', '.join(PLATFORM_ALIASES)}")
            targets.append((p, poster.parse_size(PLATFORM_ALIASES[p])))
    if sizes:
        size_list = sizes.split(",") if isinstance(sizes, str) else list(sizes)
        for raw in size_list:
            if isinstance(raw, poster.Size):
                targets.append((None, raw))
            else:
                token = str(raw).strip().lower()
                if not token:
                    continue
                if token in PLATFORM_ALIASES:
                    targets.append((token, poster.parse_size(PLATFORM_ALIASES[token])))
                else:
                    targets.append((None, poster.parse_size(token)))
    if not targets:
        targets.append((None, poster.parse_size(TEMPLATES[template_key]["default_size"])))
    return targets


def build_poster_package(
    spec: dict[str, Any],
    out_dir: Path,
    *,
    sizes: Any = None,
    platforms: Any = None,
    formats: tuple[str, ...] | list[str] = ("html", "png"),
    scale: float = 1.0,
    strict_aesthetic: bool = True,
    audit_grayscale: bool = False,
    theme_path: Path | None = None,
    reference_image: Path | None = None,
    with_studio: bool = False,
    psd_grouped: bool = False,
    bleed_mm: float = 0.0,
    crop_marks: bool = False,
) -> dict[str, Any]:
    """生成海报源稿并在单次 Chromium 实例内批量渲染多尺寸/多平台交付物与审美/灰度门禁。"""
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    fmt_tuple = tuple(dict.fromkeys(str(f).strip().lower() for f in formats))
    if not set(fmt_tuple) <= poster.FORMAT_NAMES:
        raise ValueError(f"不支持的输出格式：{fmt_tuple}")

    template_key_pre = str(spec.get("template") or "event-poster").strip().lower()
    if template_key_pre not in TEMPLATES:
        raise ValueError(f"未知海报模板 {template_key_pre!r}，可选：{', '.join(TEMPLATES)}")
    tpl_meta_pre = TEMPLATES[template_key_pre]
    explicit_font = str(spec.get("font_style") or "").strip().lower() or None

    eff_theme_path = theme_path
    if eff_theme_path is None and spec.get("theme_path"):
        eff_theme_path = Path(str(spec["theme_path"]))
    eff_ref = reference_image
    if eff_ref is None and eff_theme_path is None and spec.get("reference_image"):
        eff_ref = Path(str(spec["reference_image"]))

    extracted_theme_path: Path | None = None
    resolved_theme: dict[str, Any] | None = None
    resolved_theme_path: Path | None = None

    if eff_ref is not None:
        extracted_theme_path = out_root / "extracted_theme.json"
        resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
            font_style=explicit_font,
            reference_image=eff_ref,
            extracted_out=extracted_theme_path,
        )
    elif eff_theme_path is not None:
        resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
            font_style=explicit_font,
            theme_path=eff_theme_path,
        )
    else:
        raw_pal = str(spec.get("palette") or tpl_meta_pre["default_palette"]).strip().lower()
        resolved_theme, resolved_theme_path, _ = resolve_poster_theme(
            palette_name=raw_pal,
            font_style=explicit_font or tpl_meta_pre["default_font"],
        )

    source_html = out_root / "poster-source.html"
    gen_meta = generate_poster_html(
        spec,
        source_html,
        theme_path=resolved_theme_path,
    )
    template_key = gen_meta["template"]
    palette_name = gen_meta["palette"]
    font_style = gen_meta["font_style"]
    academic = bool(gen_meta["academic"])
    targets = _resolve_targets(template_key, sizes=sizes, platforms=platforms)

    if "psd" in fmt_tuple and any(sz.unit != "px" for _, sz in targets):
        raise ValueError("PSD 画布须使用像素尺寸。")

    prepared = poster.prepare_html(
        source_html,
        palette_name=None if resolved_theme_path is not None else palette_name,
        theme_path=resolved_theme_path,
        font_style=font_style,
    )
    need_browser = (
        (fmt_tuple != ("html",))
        or strict_aesthetic
        or audit_grayscale
        or (float(bleed_mm) > 0.0)
        or bool(crop_marks)
    )
    render_formats = fmt_tuple
    if audit_grayscale and "png" not in render_formats and "jpg" not in render_formats:
        render_formats = (*render_formats, "png")
    prepress_swatches = _collect_prepress_swatches(resolved_theme)

    outputs_all: list[str] = []
    renders: list[dict[str, Any]] = []
    raster_files: list[Path] = []
    ok = True

    with (poster.open_browser() if need_browser else nullcontext()) as browser:
        for plat, sz in targets:
            html_sized = poster.sized_html(prepared, sz)
            stem = f"poster-{plat}-{sz.label}" if plat else f"poster-{sz.label}"
            receipt: dict[str, Any] = {"platform": plat, "size": sz.label, "scale": float(scale), "outputs": []}
            blobs: dict[str, bytes] = {"html": html_sized.encode("utf-8")} if "html" in render_formats else {}
            if browser is not None:
                blobs.update(
                    poster.render_in_browser(
                        browser,
                        html_sized,
                        sz,
                        render_formats,
                        report=receipt,
                        scale=scale,
                        audit_aesthetic=True,
                        strict_aesthetic=strict_aesthetic,
                        academic=academic,
                        psd_grouped=psd_grouped,
                        bleed_mm=float(bleed_mm),
                        crop_marks=bool(crop_marks),
                        prepress_swatches=prepress_swatches,
                    )
                )
            for suffix, content in blobs.items():
                if suffix == "prepress_png":
                    artifact_path = out_root / f"{stem}-prepress.png"
                elif suffix == "prepress_pdf":
                    artifact_path = out_root / f"{stem}-prepress.pdf"
                else:
                    artifact_path = out_root / f"{stem}.{suffix}"
                poster.write_artifact(artifact_path, content)
                outputs_all.append(str(artifact_path))
                receipt["outputs"].append(str(artifact_path))
                if suffix in {"png", "jpg"}:
                    raster_files.append(artifact_path)
            if receipt.get("aesthetic") and not receipt["aesthetic"].get("ok", True):
                ok = False
            renders.append(receipt)

    grayscale_result: dict[str, Any] | None = None
    if audit_grayscale and raster_files:
        grayscale_result = aesthetic_audit.audit_targets(
            raster_files,
            out_sheet=out_root / "overview-aesthetic.png",
        )
        if not grayscale_result["ok"]:
            ok = False

    studio_html_path: str | None = None
    if with_studio:
        import poster_studio

        studio_out = out_root / "poster_studio.html"
        poster_studio.build_poster_studio(
            studio_out,
            initial_spec=spec,
            initial_template=template_key,
            initial_palette=palette_name if palette_name in palette.ALL_PALETTES else None,
            initial_theme=resolved_theme,
            reference_image=eff_ref,
        )
        studio_html_path = str(studio_out)

    result: dict[str, Any] = {
        "ok": ok,
        "template": template_key,
        "palette": palette_name,
        "font_style": font_style,
        "academic": academic,
        "source_html": str(source_html),
        "out_dir": str(out_root),
        "outputs": outputs_all,
        "renders": renders,
        "grayscale_audit": grayscale_result,
    }
    if extracted_theme_path is not None:
        result["extracted_theme"] = str(extracted_theme_path)
    if studio_html_path is not None:
        result["studio_html"] = studio_html_path
    return result


def _build_studio_backdrop(theme: dict[str, Any], size: tuple[int, int] = (960, 1080)):
    """严格继承海报主背景底色（theme['bg']），四边 100% 无缝衰减过渡，彻底消除矩形贴片边感。"""
    import numpy as np
    from PIL import Image

    w, h = size
    bg_hex = str(
        theme.get("bg")
        or theme.get("surface")
        or (theme.get("surfaces") or {}).get("surface_1")
        or "#F5F0E6"
    )
    surf_hex = str((theme.get("surfaces") or {}).get("surface_2") or bg_hex)
    accent_hex = str(theme.get("accent") or "#99582A")
    is_dark = str(theme.get("polarity") or "light").strip().lower() == "dark"

    bg_rgb = np.array(palette._parse_hex(bg_hex), dtype=np.float32)
    surf_rgb = np.array(palette._parse_hex(surf_hex), dtype=np.float32)
    acc_rgb = np.array(palette._parse_hex(accent_hex), dtype=np.float32)

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    nx = (xx / max(1.0, float(w - 1))) - 0.5
    ny = (yy / max(1.0, float(h - 1))) - 0.46

    # 四边严格归零的平滑椭圆羽化罩：确保外框 4 条边 100% 与海报背景同色
    r2_edge = (nx * 2.05) ** 2 + ((yy / max(1.0, float(h - 1)) - 0.5) * 2.05) ** 2
    border_fade = np.power(np.clip(1.0 - r2_edge, 0.0, 1.0), 1.65)

    dist2 = (nx * 1.45) ** 2 + (ny * 1.35) ** 2
    spot = (np.exp(-dist2 * 5.0) * border_fade)[..., None]

    glow_target = (0.92 * bg_rgb + 0.08 * acc_rgb) if not is_dark else (0.86 * bg_rgb + 0.14 * acc_rgb)
    lift = 5.0 if not is_dark else 8.0
    canvas = bg_rgb[None, None, :] * (1.0 - 0.26 * spot) + (glow_target[None, None, :] + lift) * (0.26 * spot)

    # 底部柔和台面氛围，同样乘以 border_fade 确保左右及底边严格回归 bg_rgb
    horizon_y = h * 0.78
    table_alpha = np.clip((yy - (horizon_y - 28.0)) / 56.0, 0.0, 1.0)
    floor_mix = (table_alpha * border_fade * 0.36)[..., None]
    table_tint = (0.76 * bg_rgb + 0.24 * surf_rgb) * (0.98 if not is_dark else 0.95)
    canvas = canvas * (1.0 - floor_mix) + table_tint[None, None, :] * floor_mix

    rgb_u8 = np.clip(np.rint(canvas), 0, 255).astype(np.uint8)
    return Image.fromarray(rgb_u8, mode="RGB").convert("RGBA")


def _adapt_cta_without_qr(cta: str) -> str:
    """在不含二维码的渠道自动将“扫码”替换为“立即”，杜绝无码喊扫码的逻辑冲突。"""
    text = str(cta or "").strip()
    if not text:
        return "立即探索"
    if "扫码" in text:
        text = text.replace("扫码", "立即")
        text = re.sub(r"(立即){2,}", "立即", text)
    return text


def _split_highlight_item(text: str) -> dict[str, str]:
    """智能拆分卖点标题与补充说明，避免生成任何重复占位套话。"""
    cleaned = str(text or "").strip()
    for sep in ("：", ":", "——", "—", "，", ","):
        if sep in cleaned:
            head, tail = cleaned.split(sep, 1)
            head = head.strip()
            tail = tail.strip()
            if len(head) >= 4 and len(tail) >= 4:
                return {"title": head, "desc": tail}
    return {"title": cleaned}


def run_product_flow(
    product_image: Path | str,
    out_dir: Path | str,
    *,
    brand: str,
    title: str,
    subtitle: str = "",
    highlights: list[str] | None = None,
    price_tag: str = "",
    cta: str = "立即探索",
    qr_url: str = "",
    palette_name: str | None = None,
    font_style: str = "poster-bold",
    include_cards: bool = True,
    card_format: str = "xiaohongshu",
    include_prepress: bool = True,
    bleed_mm: float = 3.0,
    psd_grouped: bool = True,
    scale: float = 2.0,
    fg_rect: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """商品实拍原图一键全套交付：离线去色溢抠图 -> 自动抽色 -> 物理双层阴影实景合成 -> 2K 新品海报+分组 PSD+3mm 印前 -> 3 页社媒卡片。"""
    import image_to_psd

    src_path = Path(product_image)
    if not src_path.is_file():
        raise FileNotFoundError(f"商品原图不存在：{src_path}")
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    # 1. 离线去色溢抠图
    src_img = image_to_psd.load_image(src_path)
    cutout_rgba = image_to_psd.extract_subject_rgba(
        src_img,
        engine="auto",
        decontaminate=True,
        fg_rect=fg_rect,
    )
    cutout_path = out_root / "product_cutout.png"
    cutout_rgba.save(cutout_path, format="PNG")

    # 2. 商品视觉 DNA 自动抽色（或使用显式策展色板）
    extracted_theme_path: Path | None = None
    if palette_name:
        resolved_theme, _, _ = resolve_poster_theme(palette_name=palette_name, font_style=font_style)
    else:
        extracted_theme_path = out_root / "extracted_theme.json"
        resolved_theme, _, _ = resolve_poster_theme(
            font_style=font_style,
            reference_image=src_path,
            extracted_out=extracted_theme_path,
        )

    # 3. 工作室物理三层椭圆阴影实景合成（饱满主体占比）
    studio_bg = _build_studio_backdrop(resolved_theme, size=(960, 1080))
    hero_scene = image_to_psd.composite_subject_on_scene(
        cutout_rgba,
        studio_bg,
        box=(106, 65, 854, 928),
        contact_shadow=True,
        ambient_shadow=True,
        light_wrap=0.16,
    )
    hero_scene_path = out_root / "product_hero_scene.png"
    hero_scene.save(hero_scene_path, format="PNG")

    # 4. 2K 商业新品海报 + 分组 lsct PSD + 3mm 印前出血
    clean_highlights = [str(h).strip() for h in (highlights or []) if str(h).strip()]
    if not clean_highlights:
        clean_highlights = [
            f"{brand} 原创器物语言，兼顾日常触感与长期耐用度",
            "高对比度光影与材质细节，自然融入现代桌面与生活空间",
            "匠心品控与完整售后保障，开箱即享沉浸体验",
        ]
    eff_subtitle = subtitle.strip() or f"{brand} 年度新作，专为追求质感与实用平衡的日常场景打造。"

    poster_spec: dict[str, Any] = {
        "template": "product-launch",
        "eyebrow": f"{brand} · 新品首发",
        "brand": brand,
        "title": title,
        "subtitle": eff_subtitle,
        "features": clean_highlights[:4],
        "price_tag": price_tag,
        "cta": cta,
        "qr_url": qr_url,
        "hero_image": str(hero_scene_path),
        "font_style": font_style,
    }
    if palette_name:
        poster_spec["palette"] = palette_name

    poster_dir = out_root / "poster"
    poster_res = build_poster_package(
        poster_spec,
        poster_dir,
        formats=("html", "png", "pdf", "psd"),
        scale=scale,
        strict_aesthetic=True,
        theme_path=extracted_theme_path,
        psd_grouped=psd_grouped,
        bleed_mm=bleed_mm if include_prepress else 0.0,
        crop_marks=include_prepress,
    )

    # 5. 配套 3 页社媒轮播卡片套组
    cards_res: dict[str, Any] | None = None
    if include_cards:
        import social_cards

        cards_spec: dict[str, Any] = {
            "title": f"{brand} · {title}",
            "format": card_format,
            "style": "product-showcase",
            "brand_footer": f"{brand} · 新品发布",
            "slides": [
                {
                    "type": "cover",
                    "eyebrow": f"{brand} · 新品首发",
                    "title": title,
                    "subtitle": eff_subtitle,
                    "highlights": clean_highlights[:3],
                    "image": str(hero_scene_path),
                    "price_tag": price_tag,
                    "meta": f"{price_tag} · {cta}".strip(" ·") if price_tag else cta,
                },
                {
                    "type": "points",
                    "title": f"{title} 核心卖点拆解",
                    "subtitle": eff_subtitle,
                    "items": [_split_highlight_item(item) for item in clean_highlights[:3]],
                    "takeaway": f"{brand} · {price_tag or cta}",
                },
                {
                    "type": "cta",
                    "title": f"即刻入手 {title}",
                    "subtitle": eff_subtitle,
                    "bullets": clean_highlights[:3],
                    "action_heading": price_tag or f"{brand} 限时首发",
                    "action_text": cta,
                    "qr_url": qr_url,
                    "qr_label": "扫码了解详情",
                },
            ],
        }
        if palette_name:
            cards_spec["palette"] = palette_name
        cards_res = social_cards.build_social_cards(
            cards_spec,
            out_root / "cards",
            fmt=card_format,
            style="product-showcase",
            palette_name=palette_name,
            theme_path=extracted_theme_path,
            scale=1,
            pdf=True,
            psd=False,
        )

    return {
        "ok": bool(poster_res.get("ok")) and (True if cards_res is None else bool(cards_res.get("ok"))),
        "out_dir": str(out_root),
        "brand": brand,
        "title": title,
        "palette": palette_name or "extracted",
        "product_cutout": str(cutout_path),
        "product_hero_scene": str(hero_scene_path),
        "extracted_theme": str(extracted_theme_path) if extracted_theme_path else None,
        "poster": poster_res,
        "cards": cards_res,
    }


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

    poster_res = build_poster_package(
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


# ── VDP 数据合并批量印前引擎（v5.26.0） ───────────────────────────────────────

_VDP_SPECS: dict[str, dict[str, Any]] = {
    "conference-badge": {
        "mm": (85.0, 120.0),
        "px": (850, 1200),
        "a4_mm": (210.0, 297.0),
        "layout": (2, 2),
        "label": "会议胸卡",
    },
    "certificate": {
        "mm": (297.0, 210.0),
        "px": (1684, 1190),
        "a4_mm": (297.0, 210.0),
        "layout": (1, 1),
        "label": "荣誉证书",
    },
    "sku-price-tag": {
        "mm": (70.0, 100.0),
        "px": (700, 1000),
        "a4_mm": (210.0, 297.0),
        "layout": (2, 2),
        "label": "商品价格吊牌",
    },
    "vip-invite": {
        "mm": (148.0, 210.0),
        "px": (992, 1408),
        "a4_mm": (297.0, 210.0),
        "layout": (2, 1),
        "label": "贵宾邀请函",
    },
}


def _default_vdp_records(template: str) -> list[dict[str, Any]]:
    """返回 4 条高质感中文默认样本（严禁占位词）。"""
    if template == "sku-price-tag":
        return [
            {
                "id": "CC-2026-8801",
                "sku": "CC-2026-8801",
                "name": "龙泉影青手冲壶",
                "subtitle": "原矿青瓷 · 380mL · 手工拉坯",
                "price": "¥468",
                "original_price": "¥580",
                "origin": "浙江龙泉",
            },
            {
                "id": "CC-2026-8802",
                "sku": "CC-2026-8802",
                "name": "天青釉品茗杯组",
                "subtitle": "柴窑开片 · 一壶二杯礼盒装",
                "price": "¥328",
                "original_price": "¥398",
                "origin": "浙江龙泉",
            },
            {
                "id": "CC-2026-8803",
                "sku": "CC-2026-8803",
                "name": "松烟墨韵线香座",
                "subtitle": "粗陶窑变 · 精工黄铜插芯",
                "price": "¥188",
                "original_price": "¥240",
                "origin": "江西景德镇",
            },
            {
                "id": "CC-2026-8804",
                "sku": "CC-2026-8804",
                "name": "素白宣纸活页册",
                "subtitle": "120g 无酸竹浆 · 传统手工线装",
                "price": "¥128",
                "original_price": "¥168",
                "origin": "安徽泾县",
            },
        ]
    return [
        {
            "id": "YF-2026-001",
            "name": "林清晏",
            "role": "特邀嘉宾",
            "title": "视觉系统总监",
            "org": "江南数字造物研究院",
            "award": "年度东方视觉设计金奖",
            "citation": "在当代东方出版排印与开源视觉系统建设中作出卓越贡献，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 01排 06座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-001",
        },
        {
            "id": "YF-2026-002",
            "name": "沈知行",
            "role": "核心讲者",
            "title": "开源字体架构师",
            "org": "西湖排印实验室",
            "award": "开源排印工程卓越奖",
            "citation": "在可变中文字体排印引擎与高保真印前管线领域取得突破性成果，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 01排 08座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-002",
        },
        {
            "id": "YF-2026-003",
            "name": "周明徽",
            "role": "核心讲者",
            "title": "首席色彩科学家",
            "org": "青瓷光学色彩工坊",
            "award": "感知色彩体系创新奖",
            "citation": "在 OKLCH 感知色板构建与印刷油墨色彩管理中展现出杰出专业水准，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 02排 02座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-003",
        },
        {
            "id": "YF-2026-004",
            "name": "顾言汐",
            "role": "参会代表",
            "title": "高级品牌设计师",
            "org": "澄观出版工作室",
            "award": "优秀视觉出版实践奖",
            "citation": "在品牌触点系统化与高品质视觉出版物落地中表现优异，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 B区 03排 12座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-004",
        },
    ]


def _load_vdp_records(
    template: str,
    data_path: str | Path | None = None,
    records: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """加载 CSV / JSON 或内存记录列表，未提供时自动回退 4 条高质感中文默认样本。"""
    import csv

    if records is not None:
        cleaned = [dict(r) for r in records if isinstance(r, dict)]
        if cleaned:
            return cleaned
    if data_path is not None:
        dp = Path(data_path)
        if not dp.is_file():
            raise FileNotFoundError(f"找不到 VDP 数据文件：{dp}")
        suffix = dp.suffix.lower()
        if suffix == ".csv":
            with dp.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                rows = [
                    {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
                    for row in reader
                ]
            if not rows:
                raise ValueError(f"CSV 数据文件为空：{dp}")
            return rows
        if suffix == ".json":
            raw = json.loads(dp.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("records"), list):
                rows = [dict(r) for r in raw["records"] if isinstance(r, dict)]
            elif isinstance(raw, list):
                rows = [dict(r) for r in raw if isinstance(r, dict)]
            else:
                raise ValueError("JSON 数据文件须为对象数组或包含 records 数组。")
            if not rows:
                raise ValueError(f"JSON 数据文件未包含任何记录：{dp}")
            return rows
        raise ValueError(f"暂不支持的数据文件格式 {suffix!r}，请使用 .csv 或 .json。")
    return _default_vdp_records(template)


def _vdp_pick(rec: dict[str, Any], *keys: str, default: str = "") -> str:
    for k in keys:
        v = rec.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return default


def _build_vdp_qr_svg(qr_data: str, fg_hex: str, *, px: int = 210) -> str:
    """生成高对比度 EC-H 矢量二维码，确保 OpenCV 与实体扫码枪 100% 稳定识读。"""
    with tempfile.TemporaryDirectory(prefix="yf-vdp-qr-") as td:
        tmp_svg = Path(td) / "vdp_qr.svg"
        qr_svg.generate_qr_svg(
            qr_data,
            tmp_svg,
            fg=fg_hex,
            bg="#FFFFFF",
            palette_name="celadon-craft",
            ec_level="H",
            quiet_zone=4,
            module_px=8,
        )
        raw = _strip_xml_decl(tmp_svg.read_text(encoding="utf-8"))
    return _set_svg_dimensions(raw, px, px)


def _vdp_common_css(theme: dict[str, Any], vw: int, vh: int) -> str:
    bg = palette.nudge_away_from_tailwind(theme["bg"])
    ink = palette.nudge_away_from_tailwind(theme["ink"])
    accent = palette.nudge_away_from_tailwind(theme["accent"])
    accent_dark = palette.nudge_away_from_tailwind(theme["accent_scale"]["700"])
    accent_soft = palette.nudge_away_from_tailwind(theme["accent_scale"]["100"])
    border = palette.nudge_away_from_tailwind(theme["semantic"]["border_subtle"])
    muted = _ensure_contrast(theme["semantic"]["text_muted"], bg, dark_bg=False, min_ratio=4.6)
    return f"""
    :root {{
      --bg: {bg};
      --ink: {ink};
      --accent: {accent};
      --accent-dark: {accent_dark};
      --accent-soft: {accent_soft};
      --border: {border};
      --muted: {muted};
      --font-sans: 'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC',sans-serif;
      --font-serif: 'Noto Serif SC','Source Han Serif SC','Songti SC','SimSun',Georgia,serif;
      --font-mono: 'JetBrains Mono','Consolas','SFMono-Regular',monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: {vw}px;
      height: {vh}px;
      overflow: hidden;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      -webkit-font-smoothing: antialiased;
    }}
    .vdp-root {{
      position: relative;
      width: {vw}px;
      height: {vh}px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }}
    .num {{ font-variant-numeric: tabular-nums; font-family: var(--font-mono); }}
    """


def _render_vdp_card_html(
    template: str,
    rec: dict[str, Any],
    index: int,
    *,
    theme: dict[str, Any],
    brand_name: str,
    event_title: str,
) -> tuple[str, str]:
    """按 4 套出版级模板渲染单张卡片 HTML，返回 (html_str, record_id)。"""
    import mockup_engine

    spec = _VDP_SPECS[template]
    vw, vh = spec["px"]
    rec_id = _vdp_pick(rec, "id", "sku", "code", "badge_id", "cert_no", default=f"YF-{index:03d}")
    name = _vdp_pick(rec, "name", "recipient", "guest", "product_name", default=f"受邀嘉宾 {index:02d}")
    accent_bg, on_accent = _pick_accent_button_colors(theme["accent"], min_ratio=4.6)
    qr_fg = palette.nudge_away_from_tailwind(theme["ink"])
    if float(palette.check_wcag_contrast(qr_fg, "#FFFFFF")["ratio"]) < 7.0:
        qr_fg = "#16181A"
    css_base = _vdp_common_css(theme, vw, vh)

    if template == "conference-badge":
        role = _vdp_pick(rec, "role", "category", "badge_type", default="特邀嘉宾")
        title = _vdp_pick(rec, "title", "position", "job_title", default="视觉系统设计师")
        org = _vdp_pick(rec, "org", "organization", "company", "affiliation", default=brand_name)
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/badge/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=220)
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 42px 54px 48px; justify-content: space-between; border: 2px solid var(--border); }}
          .slot-wrap {{ display: flex; flex-direction: column; align-items: center; gap: 18px; }}
          .lanyard-slot {{ width: 126px; height: 22px; border-radius: 999px; border: 3px solid var(--border); background: #FFFFFF; }}
          .top-meta {{ width: 100%; display: flex; justify-content: space-between; align-items: center; border-top: 2px solid var(--accent); padding-top: 18px; }}
          .brand-en {{ font-size: 16px; letter-spacing: 0.16em; text-transform: uppercase; color: var(--muted); font-weight: 600; }}
          .event-title {{ margin-top: 14px; font-size: 26px; font-weight: 700; line-height: 1.35; color: var(--ink); }}
          .role-pill {{ display: inline-flex; align-items: center; padding: 10px 26px; border-radius: 999px; background: {accent_bg}; color: {on_accent}; font-size: 22px; font-weight: 700; letter-spacing: 0.14em; }}
          .person-block {{ margin: 24px 0; padding: 34px 0; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); }}
          .person-name {{ font-family: var(--font-serif); font-size: 76px; font-weight: 700; letter-spacing: 0.08em; line-height: 1.15; color: var(--ink); }}
          .person-title {{ margin-top: 20px; font-size: 28px; font-weight: 600; color: var(--accent-dark); }}
          .person-org {{ margin-top: 10px; font-size: 24px; color: var(--muted); }}
          .footer-bar {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }}
          .code-col {{ display: flex; flex-direction: column; gap: 10px; }}
          .code-lbl {{ font-size: 15px; letter-spacing: 0.14em; color: var(--muted); text-transform: uppercase; }}
          .code-val {{ font-size: 28px; font-weight: 700; color: var(--ink); }}
          .qr-box {{ padding: 12px; background: #FFFFFF; border: 1.5px solid var(--border); border-radius: 14px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="slot-wrap">
            <div class="lanyard-slot"></div>
            <div class="top-meta">
              <span class="brand-en">{_esc(brand_name)}</span>
              <span class="brand-en">OFFICIAL PASS</span>
            </div>
            <div class="event-title">{_esc(event_title)}</div>
          </div>
          <div>
            <div class="role-pill">{_esc(role)}</div>
            <div class="person-block">
              <div class="person-name">{_esc(name)}</div>
              <div class="person-title">{_esc(title)}</div>
              <div class="person-org">{_esc(org)}</div>
            </div>
          </div>
          <div class="footer-bar">
            <div class="code-col">
              <span class="code-lbl">CREDENTIAL ID · 专属签到码</span>
              <span class="code-val num">{_esc(rec_id)}</span>
            </div>
            <div class="qr-box">{qr_inline}</div>
          </div>
        </div>
        """
    elif template == "certificate":
        award = _vdp_pick(rec, "award", "honor", "title", default="年度视觉设计荣誉证书")
        citation = _vdp_pick(
            rec,
            "citation",
            "description",
            "reason",
            default=f"在「{event_title}」中展现出卓越的专业素养与创新贡献，特颁此证，以资鼓励。",
        )
        org = _vdp_pick(rec, "org", "organization", "company", default="")
        issuer = _vdp_pick(rec, "issuer", "signer", default=f"{brand_name}评审委员会")
        date_str = _vdp_pick(rec, "date", "issue_date", default="2026年10月18日")
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/cert/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=190)
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 48px; }}
          .outer-frame {{ flex: 1; border: 4px solid var(--accent-dark); padding: 14px; display: flex; position: relative; }}
          .inner-frame {{ flex: 1; border: 1.5px solid var(--accent); padding: 54px 86px 46px; display: flex; flex-direction: column; justify-content: space-between; position: relative; background: #FFFDF9; }}
          .corner {{ position: absolute; width: 32px; height: 32px; border-color: var(--accent-dark); border-style: solid; }}
          .c-tl {{ top: 14px; left: 14px; border-width: 4px 0 0 4px; }}
          .c-tr {{ top: 14px; right: 14px; border-width: 4px 4px 0 0; }}
          .c-bl {{ bottom: 14px; left: 14px; border-width: 0 0 4px 4px; }}
          .c-br {{ bottom: 14px; right: 14px; border-width: 0 4px 4px 0; }}
          .cert-head {{ text-align: center; }}
          .cert-kicker {{ font-size: 18px; letter-spacing: 0.28em; color: var(--accent-dark); font-weight: 600; }}
          .cert-title {{ margin-top: 16px; font-family: var(--font-serif); font-size: 56px; font-weight: 700; letter-spacing: 0.22em; color: var(--ink); }}
          .cert-event {{ margin-top: 12px; font-size: 22px; color: var(--muted); }}
          .cert-body {{ text-align: center; padding: 18px 40px; }}
          .cert-lead {{ font-size: 22px; color: var(--muted); letter-spacing: 0.12em; }}
          .cert-name {{ margin: 22px 0 14px; font-family: var(--font-serif); font-size: 74px; font-weight: 700; color: var(--ink); letter-spacing: 0.12em; }}
          .cert-org {{ font-size: 22px; color: var(--accent-dark); margin-bottom: 18px; }}
          .cert-award {{ display: inline-block; padding: 10px 30px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-size: 24px; font-weight: 700; letter-spacing: 0.08em; }}
          .cert-desc {{ margin: 24px auto 0; max-width: 1140px; font-size: 23px; line-height: 1.7; color: var(--ink); text-wrap: balance; }}
          .cert-foot {{ display: flex; align-items: flex-end; justify-content: space-between; border-top: 1px solid var(--border); padding-top: 24px; }}
          .sig-col {{ display: flex; align-items: center; gap: 28px; }}
          .seal {{ width: 112px; height: 112px; border-radius: 50%; border: 3px double var(--accent-dark); display: flex; align-items: center; justify-content: center; text-align: center; font-family: var(--font-serif); font-size: 18px; font-weight: 700; color: var(--accent-dark); line-height: 1.3; padding: 8px; }}
          .sig-meta {{ display: flex; flex-direction: column; gap: 8px; }}
          .sig-issuer {{ font-size: 24px; font-weight: 700; color: var(--ink); }}
          .sig-date {{ font-size: 19px; color: var(--muted); }}
          .qr-wrap {{ display: flex; align-items: center; gap: 18px; }}
          .qr-meta {{ text-align: right; display: flex; flex-direction: column; gap: 6px; }}
          .qr-lbl {{ font-size: 15px; letter-spacing: 0.1em; color: var(--muted); }}
          .qr-id {{ font-size: 22px; font-weight: 700; color: var(--ink); }}
          .qr-box {{ padding: 8px; background: #FFFFFF; border: 1px solid var(--border); border-radius: 10px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="outer-frame">
            <div class="inner-frame">
              <span class="corner c-tl"></span><span class="corner c-tr"></span>
              <span class="corner c-bl"></span><span class="corner c-br"></span>
              <div class="cert-head">
                <div class="cert-kicker">CERTIFICATE OF HONOR · {_esc(brand_name)}</div>
                <div class="cert-title">荣 誉 证 书</div>
                <div class="cert-event">{_esc(event_title)}</div>
              </div>
              <div class="cert-body">
                <div class="cert-lead">兹 授 予</div>
                <div class="cert-name">{_esc(name)}</div>
                {f'<div class="cert-org">{_esc(org)}</div>' if org else ''}
                <div class="cert-award">{_esc(award)}</div>
                <p class="cert-desc">{_esc(citation)}</p>
              </div>
              <div class="cert-foot">
                <div class="sig-col">
                  <div class="seal">{_esc(brand_name)}<br/>官方印鉴</div>
                  <div class="sig-meta">
                    <div class="sig-issuer">{_esc(issuer)}</div>
                    <div class="sig-date">签发日期：{_esc(date_str)}</div>
                  </div>
                </div>
                <div class="qr-wrap">
                  <div class="qr-meta">
                    <span class="qr-lbl">防伪核验编号</span>
                    <span class="qr-id num">{_esc(rec_id)}</span>
                  </div>
                  <div class="qr-box">{qr_inline}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
        """
    elif template == "sku-price-tag":
        sku_code = _vdp_pick(rec, "sku", "id", "code", default=f"SKU-{index:04d}")
        subtitle = _vdp_pick(rec, "subtitle", "material", "spec", default="原矿精工 · 限量发售")
        price = _vdp_pick(rec, "price", "retail_price", default="¥298")
        orig_price = _vdp_pick(rec, "original_price", "msrp", default="")
        origin = _vdp_pick(rec, "origin", "category", default="匠心手作")
        # Code 128B 仅支持可见 ASCII 32–126
        safe_sku = "".join(ch for ch in sku_code if 32 <= ord(ch) <= 126)[:32] or f"SKU-{index:04d}"
        bc_res = mockup_engine.generate_barcode_svg(
            safe_sku,
            symbology="code128",
            fg_hex=qr_fg,
            bg_hex="#FFFFFF",
            module_px=2.6,
            bar_height=82.0,
            show_text=False,
        )
        bc_svg = _strip_xml_decl(bc_res["svg"])
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 38px 46px 42px; justify-content: space-between; border: 2px solid var(--border); }}
          .hole-wrap {{ display: flex; flex-direction: column; align-items: center; gap: 20px; }}
          .eyelet {{ width: 42px; height: 42px; border-radius: 50%; border: 4px solid var(--accent-dark); background: #FFFFFF; box-shadow: inset 0 0 0 4px var(--accent-soft); }}
          .brand-row {{ width: 100%; display: flex; justify-content: space-between; align-items: center; border-bottom: 1.5px solid var(--border); padding-bottom: 16px; }}
          .brand-name {{ font-size: 22px; font-weight: 700; letter-spacing: 0.14em; color: var(--accent-dark); }}
          .origin-pill {{ font-size: 16px; padding: 6px 14px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-weight: 600; }}
          .prod-block {{ padding: 24px 0; }}
          .prod-name {{ font-family: var(--font-serif); font-size: 46px; font-weight: 700; line-height: 1.25; color: var(--ink); }}
          .prod-spec {{ margin-top: 14px; font-size: 22px; line-height: 1.5; color: var(--muted); }}
          .price-panel {{ margin-top: 28px; padding: 24px 28px; border-radius: 16px; background: #FFFFFF; border: 1.5px solid var(--border); display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }}
          .price-now {{ font-size: 62px; font-weight: 800; color: var(--accent-dark); letter-spacing: -0.02em; }}
          .price-orig {{ font-size: 24px; color: var(--muted); text-decoration: line-through; }}
          .bc-panel {{ background: #FFFFFF; border: 1.5px solid var(--border); border-radius: 14px; padding: 18px 20px 14px; text-align: center; }}
          .bc-panel svg {{ width: 100%; max-height: 148px; height: auto; display: block; margin: 0 auto; }}
          .sku-foot {{ margin-top: 10px; font-size: 15px; letter-spacing: 0.14em; color: var(--muted); }}
        </style>
        <div class="vdp-root">
          <div class="hole-wrap">
            <div class="eyelet"></div>
            <div class="brand-row">
              <span class="brand-name">{_esc(brand_name)}</span>
              <span class="origin-pill">{_esc(origin)}</span>
            </div>
          </div>
          <div class="prod-block">
            <div class="prod-name">{_esc(name)}</div>
            <div class="prod-spec">{_esc(subtitle)}</div>
            <div class="price-panel">
              <span class="price-now num">{_esc(price)}</span>
              {f'<span class="price-orig num">{_esc(orig_price)}</span>' if orig_price else ''}
            </div>
          </div>
          <div class="bc-panel">
            {bc_svg}
            <div class="sku-foot num">SKU · {_esc(safe_sku)}</div>
          </div>
        </div>
        """
    else:  # vip-invite
        role = _vdp_pick(rec, "role", "salutation", default="尊贵贵宾")
        org = _vdp_pick(rec, "org", "organization", "company", default="")
        date_str = _vdp_pick(rec, "date", "time", default="2026年10月18日 19:00")
        venue = _vdp_pick(rec, "venue", "location", default="杭州国际博览中心 · 观潮厅")
        seat = _vdp_pick(rec, "seat", "table", default=f"贵宾席 A-{index:02d}")
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/vip/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=210)
        hero_bg = palette.nudge_away_from_tailwind(theme["accent_scale"]["700"])
        hero_ink = "#FAF8F5"
        is_dark_theme = palette.relative_luminance(palette.parse_hex(theme["bg"])) < 0.25
        if is_dark_theme:
            info_bg = "#211E1A"
            info_border = "rgba(218, 188, 128, 0.34)"
            info_row_border = "rgba(218, 188, 128, 0.20)"
            info_k_color = "#C8BDA8"
            info_v_color = "#FAF7F0"
            vip_accent_text = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(theme["accent_scale"]["300"], theme["bg"], dark_bg=True, min_ratio=5.5)
            )
        else:
            info_bg = "#FFFFFF"
            info_border = "var(--border)"
            info_row_border = "var(--border)"
            info_k_color = "var(--muted)"
            info_v_color = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(theme["ink"], "#FFFFFF", dark_bg=False, min_ratio=7.0)
            )
            vip_accent_text = "var(--accent-dark)"
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); border: 2px solid var(--border); }}
          .vip-hero {{ background: {hero_bg}; color: {hero_ink}; padding: 56px 64px 52px; }}
          .vip-kicker {{ font-size: 18px; letter-spacing: 0.28em; opacity: 0.84; text-transform: uppercase; }}
          .vip-title {{ margin-top: 20px; font-family: var(--font-serif); font-size: 46px; font-weight: 700; line-height: 1.3; }}
          .vip-brand {{ margin-top: 18px; font-size: 20px; letter-spacing: 0.16em; opacity: 0.88; }}
          .vip-body {{ flex: 1; padding: 52px 64px 48px; display: flex; flex-direction: column; justify-content: space-between; }}
          .salute {{ font-size: 22px; color: {vip_accent_text}; letter-spacing: 0.14em; font-weight: 600; }}
          .guest-name {{ margin-top: 16px; font-family: var(--font-serif); font-size: 68px; font-weight: 700; color: var(--ink); letter-spacing: 0.08em; }}
          .guest-org {{ margin-top: 12px; font-size: 24px; color: var(--muted); }}
          .info-grid {{ margin: 32px 0; padding: 28px 32px; background: {info_bg}; border: 1.5px solid {info_border}; border-radius: 16px; display: flex; flex-direction: column; gap: 18px; }}
          .info-row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 20px; border-bottom: 1px solid {info_row_border}; padding-bottom: 14px; }}
          .info-row:last-child {{ border-bottom: none; padding-bottom: 0; }}
          .info-k {{ font-size: 18px; letter-spacing: 0.12em; color: {info_k_color}; }}
          .info-v {{ font-size: 23px; font-weight: 700; color: {info_v_color}; text-align: right; }}
          .vip-foot {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }}
          .pass-meta {{ display: flex; flex-direction: column; gap: 10px; }}
          .pass-lbl {{ font-size: 16px; letter-spacing: 0.14em; color: var(--muted); }}
          .pass-id {{ font-size: 28px; font-weight: 700; color: {vip_accent_text}; }}
          .qr-box {{ padding: 10px; background: #FFFFFF; border: 1.5px solid {info_border}; border-radius: 12px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="vip-hero">
            <div class="vip-kicker">VIP INVITATION · 贵宾专属邀约</div>
            <div class="vip-title">{_esc(event_title)}</div>
            <div class="vip-brand">{_esc(brand_name)} 敬邀</div>
          </div>
          <div class="vip-body">
            <div>
              <div class="salute">致尊敬的 {_esc(role)}</div>
              <div class="guest-name">{_esc(name)}</div>
              {f'<div class="guest-org">{_esc(org)}</div>' if org else ''}
              <div class="info-grid">
                <div class="info-row"><span class="info-k">时间 DATE</span><span class="info-v num">{_esc(date_str)}</span></div>
                <div class="info-row"><span class="info-k">地点 VENUE</span><span class="info-v">{_esc(venue)}</span></div>
                <div class="info-row"><span class="info-k">席位 SEAT</span><span class="info-v num">{_esc(seat)}</span></div>
              </div>
            </div>
            <div class="vip-foot">
              <div class="pass-meta">
                <span class="pass-lbl">INVITATION CODE · 专属入场核验</span>
                <span class="pass-id num">{_esc(rec_id)}</span>
              </div>
              <div class="qr-box">{qr_inline}</div>
            </div>
          </div>
        </div>
        """

    full_html = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{_esc(name)} - {_esc(rec_id)}</title></head><body>{body_html}</body></html>"
    )
    return full_html, rec_id


def _draw_crop_marks_on_page(
    page: Any,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    mark_len: float = 10.0,
    offset: float = 3.0,
) -> None:
    """在 PyMuPDF 页面卡片四角绘制清晰印前裁切十字线。"""
    color = (0.18, 0.18, 0.20)
    w = 0.45
    corners = (
        (x0, y0, -1, -1),
        (x1, y0, 1, -1),
        (x0, y1, -1, 1),
        (x1, y1, 1, 1),
    )
    for cx, cy, sx, sy in corners:
        page.draw_line((cx + sx * offset, cy), (cx + sx * (offset + mark_len), cy), color=color, width=w)
        page.draw_line((cx, cy + sy * offset), (cx, cy + sy * (offset + mark_len)), color=color, width=w)


def _export_vdp_pdfs(
    png_paths: list[Path],
    template: str,
    out_root: Path,
    *,
    impose_a4: bool,
    palette_name: str,
) -> tuple[Path, Path | None]:
    """用 PyMuPDF 写出逐张物理毫米 PDF 与 A4 N-up 印刷拼版 PDF（含裁切线与页眉批号）。"""
    from _common import import_pymupdf

    pymupdf = import_pymupdf()
    mm_to_pt = 72.0 / 25.4
    spec = _VDP_SPECS[template]
    card_w_mm, card_h_mm = spec["mm"]
    card_w_pt = card_w_mm * mm_to_pt
    card_h_pt = card_h_mm * mm_to_pt

    # 1. 逐张物理尺寸 PDF
    cards_pdf = out_root / "vdp_cards.pdf"
    doc_cards = pymupdf.open()
    try:
        for p in png_paths:
            pg = doc_cards.new_page(width=card_w_pt, height=card_h_pt)
            pg.insert_image(pymupdf.Rect(0, 0, card_w_pt, card_h_pt), filename=str(p))
        doc_cards.save(str(cards_pdf))
    finally:
        doc_cards.close()

    if not impose_a4:
        return cards_pdf, None

    # 2. A4 N-up 拼版印刷大版 PDF
    imposed_pdf = out_root / "vdp_imposed_a4.pdf"
    a4_w_mm, a4_h_mm = spec["a4_mm"]
    a4_w_pt = a4_w_mm * mm_to_pt
    a4_h_pt = a4_h_mm * mm_to_pt
    cols, rows = spec["layout"]
    per_sheet = cols * rows

    header_h_mm = 10.0
    margin_x_mm = 10.0
    margin_bottom_mm = 10.0
    gap_x_mm = 10.0 if cols > 1 else 0.0
    gap_y_mm = 10.0 if rows > 1 else 0.0

    avail_w_mm = a4_w_mm - 2.0 * margin_x_mm - gap_x_mm * (cols - 1)
    avail_h_mm = a4_h_mm - header_h_mm - margin_bottom_mm - gap_y_mm * (rows - 1)
    fit_scale = min(1.0, avail_w_mm / (cols * card_w_mm), avail_h_mm / (rows * card_h_mm))
    slot_w_mm = card_w_mm * fit_scale
    slot_h_mm = card_h_mm * fit_scale

    total_grid_w = cols * slot_w_mm + (cols - 1) * gap_x_mm
    total_grid_h = rows * slot_h_mm + (rows - 1) * gap_y_mm
    start_x_mm = (a4_w_mm - total_grid_w) * 0.5
    start_y_mm = header_h_mm + (a4_h_mm - header_h_mm - margin_bottom_mm - total_grid_h) * 0.5

    doc_imp = pymupdf.open()
    try:
        total_sheets = max(1, (len(png_paths) + per_sheet - 1) // per_sheet)
        for sheet_idx in range(total_sheets):
            pg = doc_imp.new_page(width=a4_w_pt, height=a4_h_pt)
            header_text = (
                f"VDP IMPOSE A4 | TPL: {template} | PALETTE: {palette_name} | "
                f"SHEET {sheet_idx + 1}/{total_sheets} | {per_sheet}-UP ({len(png_paths)} ITEMS)"
            )
            pg.insert_text(
                (margin_x_mm * mm_to_pt, 6.8 * mm_to_pt),
                header_text,
                fontsize=7.5,
                color=(0.30, 0.30, 0.34),
            )
            batch_slice = png_paths[sheet_idx * per_sheet : (sheet_idx + 1) * per_sheet]
            for local_i, p in enumerate(batch_slice):
                r_i = local_i // cols
                c_i = local_i % cols
                x0_pt = (start_x_mm + c_i * (slot_w_mm + gap_x_mm)) * mm_to_pt
                y0_pt = (start_y_mm + r_i * (slot_h_mm + gap_y_mm)) * mm_to_pt
                x1_pt = x0_pt + slot_w_mm * mm_to_pt
                y1_pt = y0_pt + slot_h_mm * mm_to_pt
                pg.insert_image(pymupdf.Rect(x0_pt, y0_pt, x1_pt, y1_pt), filename=str(p))
                _draw_crop_marks_on_page(pg, x0_pt, y0_pt, x1_pt, y1_pt, mark_len=3.0 * mm_to_pt, offset=1.2 * mm_to_pt)
        doc_imp.save(str(imposed_pdf))
    finally:
        doc_imp.close()

    return cards_pdf, imposed_pdf


def build_vdp_batch(
    out_dir: str | Path,
    *,
    template: str = "conference-badge",
    data_path: str | Path | None = None,
    records: list[dict[str, Any]] | None = None,
    palette_name: str = "celadon-craft",
    brand_name: str = "青瓷工坊",
    event_title: str = "2026 东方视觉与开源设计峰会",
    impose_a4: bool = True,
) -> dict[str, Any]:
    """CSV/JSON 数据合并批量印前引擎：单浏览器上下文批量渲染卡片 PNG、物理毫米 PDF 与 A4 N-up 拼版 PDF。"""
    from _common import open_browser

    tpl_key = str(template or "conference-badge").strip().lower()
    if tpl_key not in VDP_TEMPLATES:
        raise ValueError(f"未知 VDP 模板 {template!r}，可选：{', '.join(VDP_TEMPLATES)}")

    pal_key = str(palette_name or "celadon-craft").strip().lower()
    if pal_key not in palette.ALL_PALETTES:
        pal_key = "celadon-craft"
    theme, _, _ = resolve_poster_theme(palette_name=pal_key)

    loaded_records = _load_vdp_records(tpl_key, data_path=data_path, records=records)
    out_root = Path(out_dir)
    items_dir = out_root / "items"
    items_dir.mkdir(parents=True, exist_ok=True)

    spec = _VDP_SPECS[tpl_key]
    vw, vh = spec["px"]

    rendered_items: list[dict[str, Any]] = []
    png_paths: list[Path] = []

    with open_browser() as browser:
        context = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1, offline=True)
        page = context.new_page()
        try:
            for idx, rec in enumerate(loaded_records, start=1):
                html_str, rec_id = _render_vdp_card_html(
                    tpl_key,
                    rec,
                    idx,
                    theme=theme,
                    brand_name=brand_name,
                    event_title=event_title,
                )
                safe_id = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", rec_id).strip("_") or f"item_{idx:02d}"
                png_path = items_dir / f"{idx:02d}_{safe_id}.png"
                page.set_content(html_str, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.screenshot(
                    path=str(png_path),
                    type="png",
                    clip={"x": 0, "y": 0, "width": vw, "height": vh},
                )
                png_paths.append(png_path)
                rendered_items.append(
                    {
                        "index": idx,
                        "id": rec_id,
                        "png": str(png_path.resolve()),
                        "record": rec,
                    }
                )
        finally:
            page.close()
            context.close()

    cards_pdf, imposed_pdf = _export_vdp_pdfs(
        png_paths,
        tpl_key,
        out_root,
        impose_a4=bool(impose_a4),
        palette_name=pal_key,
    )

    manifest_path = out_root / "vdp_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "template": tpl_key,
        "palette": pal_key,
        "brand_name": brand_name,
        "event_title": event_title,
        "count": len(rendered_items),
        "card_mm": list(spec["mm"]),
        "render_px": [vw, vh],
        "cards_pdf": str(cards_pdf.resolve()),
        "imposed_a4_pdf": str(imposed_pdf.resolve()) if imposed_pdf is not None else None,
        "manifest": str(manifest_path.resolve()),
        "items": rendered_items,
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result


def _spec_from_args(args: argparse.Namespace) -> dict[str, Any]:
    spec: dict[str, Any] = {}
    if getattr(args, "spec", None):
        spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
        if not isinstance(spec, dict):
            raise ValueError("--spec JSON 须为对象。")
    for key in ("template", "title", "subtitle", "eyebrow", "cta", "palette", "font_style", "qr_url", "brand", "brand_style"):
        val = getattr(args, key, None)
        if val:
            spec[key] = val
    if getattr(args, "meta", None):
        spec["meta"] = list(args.meta)
    return spec


def _add_spec_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--template", choices=sorted(TEMPLATES.keys()), help="内置模板名")
    parser.add_argument("--spec", type=Path, help="可选结构化规格 JSON 文件路径")
    parser.add_argument("--title", help="海报主标题")
    parser.add_argument("--subtitle", help="海报副标题")
    parser.add_argument("--eyebrow", help="顶部眉标")
    parser.add_argument("--meta", action="append", help="元信息项（可重复，如 '时间：05.18 14:00'）")
    parser.add_argument("--cta", help="底部行动提示")
    parser.add_argument("--palette", choices=sorted(palette.ALL_PALETTES.keys()), help="OKLCH 策展色板")
    parser.add_argument("--theme", type=Path, help="外部 theme.json 主题文件路径")
    parser.add_argument("--reference-image", type=Path, help="参考图路径，自动提取视觉 DNA 配色并套色")
    parser.add_argument("--font-style", choices=sorted(palette.FONT_PRESETS.keys()), help="三轨字体预设")
    parser.add_argument("--qr-url", help="内联 ISO 矢量 QR 码目标链接")
    parser.add_argument("--brand", help="内联零 API 几何品牌 SVG 名称")
    parser.add_argument("--brand-style", choices=brand_kit.SVG_STYLES, help="品牌几何 SVG 风格")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 高审美海报与多平台社媒封面工厂")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="列出全部内置模板与平台尺寸简写")

    p_gen = sub.add_parser("generate", help="生成离线响应式海报 HTML 源稿")
    _add_spec_arguments(p_gen)
    p_gen.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")

    p_bld = sub.add_parser("build", help="生成海报并批量渲染多尺寸/多平台交付物")
    _add_spec_arguments(p_bld)
    p_bld.add_argument("--out-dir", type=Path, required=True, help="交付输出目录")
    p_bld.add_argument("--size", help="单一目标尺寸（如 1080x1350、2k-portrait）")
    p_bld.add_argument("--sizes", help="逗号分隔多个目标尺寸")
    p_bld.add_argument("--platforms", help="逗号分隔平台简写（如 wechat,xiaohongshu,github）")
    p_bld.add_argument("--formats", type=poster.parse_formats, default=("html", "png"), help="导出格式（逗号分隔）")
    p_bld.add_argument("--scale", type=poster.parse_scale, default=1.0, help="物理像素倍率（1.0–3.0）")
    p_bld.add_argument("--strict-aesthetic", action="store_true", help="开启反 AI 味与 WCAG 严格阻断门禁")
    p_bld.add_argument("--audit-grayscale", action="store_true", help="导出后执行灰度跨度审计并生成对照图")
    p_bld.add_argument("--with-studio", action="store_true", help="同步导出单文件离线可视化调参器 poster_studio.html")
    p_bld.add_argument("--psd-grouped", action="store_true", help="导出真 Photoshop 图层组文件夹（lsct）分组 PSD")
    p_bld.add_argument("--bleed-mm", type=float, default=0.0, help="印前出血毫米数（如 3 表示 3mm 出血）")
    p_bld.add_argument("--crop-marks", action="store_true", help="印前裁切线、十字套准标与色标控制条")

    p_studio = sub.add_parser("studio", help="导出单文件离线交互式海报可视化调参工作台")
    _add_spec_arguments(p_studio)
    p_studio.add_argument("--out", type=Path, required=True, help="输出调参工作台 HTML 路径")
    p_studio.add_argument("--studio-title", default="yf-design 海报可视化调参工作台", help="工作台页面标题")

    p_pf = sub.add_parser("product-flow", help="商品实拍原图一键全套交付（抠图+抽色+物理阴影+2K海报+分组PSD+3mm印前+社媒套卡）")
    p_pf.add_argument("product_image", type=Path, help="商品实拍原图路径")
    p_pf.add_argument("--out-dir", type=Path, required=True, help="全套交付输出目录")
    p_pf.add_argument("--brand", required=True, help="品牌名称")
    p_pf.add_argument("--title", required=True, help="商品海报主标题")
    p_pf.add_argument("--subtitle", default="", help="副标题")
    p_pf.add_argument("--highlights", default="", help="卖点列表，以 | 分隔（如 a|b|c）")
    p_pf.add_argument("--price-tag", default="", help="价格锚点（如 ¥399 首发价）")
    p_pf.add_argument("--cta", default="立即探索", help="行动召唤文案")
    p_pf.add_argument("--qr-url", default="", help="可选内联矢量二维码链接")
    p_pf.add_argument("--palette", choices=sorted(palette.ALL_PALETTES.keys()), default=None, help="可选指定策展色板（默认自动从商品图抽色）")
    p_pf.add_argument("--font-style", choices=sorted(palette.FONT_PRESETS.keys()), default="poster-bold", help="三轨字体预设")
    p_pf.add_argument("--card-format", default="xiaohongshu", help="社媒卡片画幅（默认 xiaohongshu）")
    p_pf.add_argument("--no-cards", action="store_true", help="跳过配套 3 页社媒卡片生成")
    p_pf.add_argument("--no-prepress", action="store_true", help="跳过 3mm 印前出血与裁切线导出")
    p_pf.add_argument("--no-psd-grouped", action="store_true", help="禁用 PSD 图层分组，导出平铺 PSD")
    p_pf.add_argument("--bleed-mm", type=float, default=3.0, help="印前出血毫米数（默认 3.0）")
    p_pf.add_argument("--scale", type=poster.parse_scale, default=2.0, help="海报物理像素倍率（默认 2.0）")
    p_pf.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出交付摘要")

    _GRADE_PRESETS = ("studio-clean", "editorial-film", "warm-matte", "duotone", "risograph")

    p_camp = sub.add_parser(
        "campaign",
        help="6 渠道商业传播一键套件流水线（调色+智能裁切+主海报/小红书/公众号/视频封面/方卡/开屏+总览拼图）",
    )
    p_camp.add_argument("photo_image", type=Path, help="商品/主视觉实拍原图路径")
    p_camp.add_argument("--out-dir", type=Path, required=True, help="6 渠道套件输出目录")
    p_camp.add_argument("--spec", type=Path, default=None, help="可选结构化规格 JSON 文件路径")
    p_camp.add_argument("--brand", default="", help="品牌名称")
    p_camp.add_argument("--title", default="", help="传播主标题")
    p_camp.add_argument("--subtitle", default="", help="副标题")
    p_camp.add_argument("--highlights", default="", help="核心卖点列表，以 | 分隔（如 a|b|c）")
    p_camp.add_argument("--price-tag", default="", help="价格锚点（如 ¥399 首发价）")
    p_camp.add_argument("--cta", default="立即探索", help="行动召唤文案")
    p_camp.add_argument("--qr-url", default="", help="可选内联矢量二维码链接")
    p_camp.add_argument("--palette", choices=sorted(palette.ALL_PALETTES.keys()), default=None, help="可选指定策展色板（默认自动从调色图抽色）")
    p_camp.add_argument("--font-style", choices=sorted(palette.FONT_PRESETS.keys()), default="poster-bold", help="三轨字体预设")
    p_camp.add_argument("--grade-preset", choices=_GRADE_PRESETS, default="studio-clean", help="商业工作室调色预设")
    p_camp.add_argument("--grain", type=float, default=0.0, help="胶片单色微颗粒强度（0.0–1.0）")
    p_camp.add_argument("--bleed-mm", type=float, default=3.0, help="主海报印前出血毫米数（默认 3.0）")
    p_camp.add_argument("--no-tac", action="store_true", help="跳过主海报 CMYK 总墨量（TAC）检查")
    p_camp.add_argument("--max-tac-pct", type=float, default=300.0, help="CMYK 总墨量阈值（默认 300.0%%）")
    p_camp.add_argument("--scale", type=poster.parse_scale, default=2.0, help="主海报物理像素倍率（默认 2.0）")
    p_camp.add_argument("--no-cutout", action="store_true", help="禁用自动抠图，直接使用智能裁切调色图作为主图")
    p_camp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出交付摘要")

    p_vdp = sub.add_parser(
        "vdp-merge",
        help="CSV/JSON 数据合并批量印前引擎（会议胸卡/荣誉证书/价格吊牌/贵宾邀请函 + A4 N-up 拼版 PDF）",
    )
    p_vdp.add_argument("--template", choices=VDP_TEMPLATES, default="conference-badge", help="VDP 出版级模板")
    p_vdp.add_argument("--data", type=Path, default=None, help="可选 CSV 或 JSON 数据源路径")
    p_vdp.add_argument("--out-dir", type=Path, required=True, help="批量交付输出目录")
    p_vdp.add_argument("--palette", choices=sorted(palette.ALL_PALETTES.keys()), default="celadon-craft", help="OKLCH 色板名")
    p_vdp.add_argument("--brand", default="青瓷工坊", help="品牌名称")
    p_vdp.add_argument("--event", default="2026 东方视觉与开源设计峰会", help="活动/主题名称")
    p_vdp.add_argument("--no-impose", action="store_true", help="跳过 A4 N-up 拼版大版 PDF 生成")
    p_vdp.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出交付摘要")

    args = parser.parse_args(argv)
    if args.cmd == "list":
        print(json.dumps({"templates": TEMPLATES, "platforms": PLATFORM_ALIASES}, ensure_ascii=False, indent=2))
        return 0
    if args.cmd == "generate":
        res = generate_poster_html(
            _spec_from_args(args),
            args.out,
            theme_path=args.theme,
            reference_image=args.reference_image,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "build":
        sizes_arg = args.sizes or args.size
        res = build_poster_package(
            _spec_from_args(args),
            args.out_dir,
            sizes=sizes_arg,
            platforms=args.platforms,
            formats=args.formats,
            scale=args.scale,
            strict_aesthetic=bool(args.strict_aesthetic),
            audit_grayscale=bool(args.audit_grayscale),
            theme_path=args.theme,
            reference_image=args.reference_image,
            with_studio=bool(args.with_studio),
            psd_grouped=bool(args.psd_grouped),
            bleed_mm=float(args.bleed_mm),
            crop_marks=bool(args.crop_marks),
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "product-flow":
        hl_list = [x.strip() for x in str(args.highlights or "").split("|") if x.strip()]
        res = run_product_flow(
            args.product_image,
            args.out_dir,
            brand=args.brand,
            title=args.title,
            subtitle=args.subtitle,
            highlights=hl_list or None,
            price_tag=args.price_tag,
            cta=args.cta,
            qr_url=args.qr_url,
            palette_name=args.palette,
            font_style=args.font_style,
            include_cards=not args.no_cards,
            card_format=args.card_format,
            include_prepress=not args.no_prepress,
            bleed_mm=float(args.bleed_mm),
            psd_grouped=not args.no_psd_grouped,
            scale=float(args.scale),
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已完成商品全套交付：{res['out_dir']}")
            print(f"  透明抠图：{res['product_cutout']}")
            print(f"  实景主图：{res['product_hero_scene']}")
            if res.get("extracted_theme"):
                print(f"  自动配色：{res['extracted_theme']}")
        return 0 if res["ok"] else 1
    if args.cmd == "campaign":
        spec_obj: dict[str, Any] | None = None
        if args.spec is not None:
            raw_spec = json.loads(Path(args.spec).read_text(encoding="utf-8-sig"))
            if not isinstance(raw_spec, dict):
                raise ValueError("--spec JSON 须为对象。")
            spec_obj = raw_spec
        hl_list = [x.strip() for x in str(args.highlights or "").split("|") if x.strip()]
        res = run_campaign_pipeline(
            args.photo_image,
            args.out_dir,
            spec=spec_obj,
            brand=args.brand,
            title=args.title,
            subtitle=args.subtitle,
            highlights=hl_list or None,
            price_tag=args.price_tag,
            cta=args.cta,
            qr_url=args.qr_url,
            palette_name=args.palette,
            font_style=args.font_style,
            grade_preset=args.grade_preset,
            grain=float(args.grain),
            bleed_mm=float(args.bleed_mm),
            check_tac=not args.no_tac,
            max_tac_pct=float(args.max_tac_pct),
            scale=float(args.scale),
            cutout_hero=not args.no_cutout,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已完成 6 渠道商业传播套件：{res['out_dir']}")
            print(f"  总览拼图：{res['overview_png']}")
            print(f"  交付清单：{res['manifest']}")
            if res.get("extracted_theme"):
                print(f"  自动配色：{res['extracted_theme']}")
        return 0 if res["ok"] else 1
    if args.cmd == "studio":
        import poster_studio

        spec = _spec_from_args(args)
        tpl = str(spec.get("template") or "event-poster").strip().lower()
        pal = spec.get("palette")
        init_theme = None
        if args.theme is not None:
            init_theme, _, _ = resolve_poster_theme(
                font_style=spec.get("font_style"),
                theme_path=args.theme,
            )
        res = poster_studio.build_poster_studio(
            args.out,
            initial_spec=spec,
            initial_template=tpl,
            initial_palette=pal,
            initial_theme=init_theme,
            reference_image=args.reference_image,
            title=args.studio_title,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0 if res["ok"] else 1
    if args.cmd == "vdp-merge":
        res = build_vdp_batch(
            args.out_dir,
            template=args.template,
            data_path=args.data,
            palette_name=args.palette,
            brand_name=args.brand,
            event_title=args.event,
            impose_a4=not args.no_impose,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已完成 VDP 批量印前（{res['template']}，共 {res['count']} 张）：{res['cards_pdf']}")
            if res.get("imposed_a4_pdf"):
                print(f"  A4 拼版印刷 PDF：{res['imposed_a4_pdf']}")
        return 0 if res["ok"] else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
