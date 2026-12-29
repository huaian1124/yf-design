"""poster_factory 共享内核：模板规格、主题与对比度、内联 QR/品牌标/商图与基础 HTML 文档壳。"""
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
