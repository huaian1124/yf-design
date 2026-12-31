"""yf-design v4.1.0 单文件离线交互式海报可视化调参工作台（零外部 CDN、零 Tailwind、双模式 OKLCH 令牌）。"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import palette
import poster_factory

SIZE_PRESETS: tuple[dict[str, Any], ...] = (
    {"id": "1080x1350", "label": "竖版海报 1080×1350", "w": 1080, "h": 1350},
    {"id": "1200x1600", "label": "学术海报 1200×1600", "w": 1200, "h": 1600},
    {"id": "1280x640", "label": "GitHub 横幅 1280×640", "w": 1280, "h": 640},
    {"id": "900x383", "label": "公众号封面 900×383", "w": 900, "h": 383},
    {"id": "1242x1660", "label": "小红书 1242×1660", "w": 1242, "h": 1660},
    {"id": "1920x1080", "label": "宽屏横版 1920×1080", "w": 1920, "h": 1080},
)

PALETTE_LABELS: dict[str, str] = {
    "warm-editorial": "暖纸编辑",
    "botanical-night": "深林夜色",
    "ink-studio": "墨韵工坊",
    "celadon-craft": "青瓷手作",
    "cobalt-press": "钴蓝出版",
    "burgundy-folio": "绛红典册",
    "obsidian-brass": "曜石黄铜",
    "academic-paper": "学术论文",
    "editorial-slate": "板岩编排",
    "finance-ink": "金融墨绿",
}

FONT_LABELS: dict[str, str] = {
    "editorial-tech": "衬线大标 × 无衬线正文",
    "poster-bold": "海报粗黑 × 精密数字",
    "literary": "人文出版衬线体",
    "academic": "学术无衬线 × 等宽指标",
}


def _safe_json(data: Any) -> str:
    """将对象安全序列化为可内联至 <script> 的 JSON 字符串，防止标签闭合注入。"""
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("</", "<\\/")
        .replace("<!--", "<\\!--")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _ensure_contrast(fg_hex: str, bg_hex: str, *, dark_bg: bool, min_ratio: float = 4.65) -> str:
    """沿 OKLCH 亮度轴校正前景色，确保满足 WCAG 对比度且零 Tailwind 原值。"""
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


def _ensure_contrast_all(
    fg_hex: str,
    bg_hexes: tuple[str, ...],
    *,
    dark_bg: bool,
    min_ratio: float = 4.85,
) -> str:
    """沿 OKLCH 亮度轴校正前景色，确保对全部候选背景均满足对比度且零 Tailwind 原值。"""
    bgs = [palette._parse_hex(b) for b in bg_hexes]
    cand = palette.nudge_away_from_tailwind(fg_hex)
    if min(palette.contrast_ratio(palette._parse_hex(cand), bg) for bg in bgs) >= min_ratio:
        return cand
    L, C, h = palette.hex_to_oklch(cand)
    step = 0.03 if dark_bg else -0.03
    for _ in range(34):
        L = max(0.04, min(0.97, L + step))
        trial = palette.nudge_away_from_tailwind(palette.oklch_to_hex(L, C, h))
        if min(palette.contrast_ratio(palette._parse_hex(trial), bg) for bg in bgs) >= min_ratio:
            return trial
        if (dark_bg and L >= 0.96) or (not dark_bg and L <= 0.05):
            C *= 0.6
    return "#F6F4EF" if dark_bg else "#171614"


def _build_mode_vars(mode_pal: dict[str, Any], *, is_dark: bool) -> dict[str, str]:
    surf1 = palette.nudge_away_from_tailwind(mode_pal["surfaces"]["surface_1"])
    surf2 = palette.nudge_away_from_tailwind(mode_pal["surfaces"]["surface_2"])
    surf3 = palette.nudge_away_from_tailwind(mode_pal["surfaces"]["surface_3"])
    sem = mode_pal["semantic"]
    all_surfs = (surf1, surf2, surf3)

    fg = _ensure_contrast_all(sem["text_primary"], all_surfs, dark_bg=is_dark, min_ratio=7.0)
    fg_sec = _ensure_contrast_all(sem["text_secondary"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    fg_muted = _ensure_contrast_all(sem["text_muted"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_fg = _ensure_contrast_all(sem["accent_fg"], all_surfs, dark_bg=is_dark, min_ratio=4.85)
    accent_btn_bg = palette.nudge_away_from_tailwind(
        mode_pal["accent_scale"]["700"] if not is_dark else mode_pal["accent_scale"]["400"]
    )
    accent_btn_fg = _ensure_contrast(
        "#FAF8F5" if not is_dark else "#141210",
        accent_btn_bg,
        dark_bg=not is_dark,
        min_ratio=4.8,
    )
    border_subtle = palette.nudge_away_from_tailwind(sem["border_subtle"])
    border_strong = palette.nudge_away_from_tailwind(sem["border_strong"])
    focus_ring = _ensure_contrast(sem["focus_ring"], surf1, dark_bg=is_dark, min_ratio=3.5)

    pass_bg = palette.nudge_away_from_tailwind(palette.oklch_to_hex(0.24 if is_dark else 0.94, 0.035, 152.0))
    pass_fg = _ensure_contrast(sem["success"], pass_bg, dark_bg=is_dark, min_ratio=4.8)
    warn_bg = palette.nudge_away_from_tailwind(palette.oklch_to_hex(0.26 if is_dark else 0.94, 0.045, 76.0))
    warn_fg = _ensure_contrast(sem["warning"], warn_bg, dark_bg=is_dark, min_ratio=4.8)

    return {
        "--bg": surf1,
        "--surface": surf2,
        "--surface-alt": surf3,
        "--fg": fg,
        "--fg-sec": fg_sec,
        "--fg-muted": fg_muted,
        "--accent": accent_fg,
        "--accent-btn-bg": accent_btn_bg,
        "--accent-btn-fg": accent_btn_fg,
        "--border": border_subtle,
        "--border-strong": border_strong,
        "--dot-border": "rgba(255, 255, 255, 0.18)" if is_dark else border_strong,
        "--canvas-border": "rgba(255, 255, 255, 0.18)" if is_dark else border_subtle,
        "--focus-ring": focus_ring,
        "--pass-bg": pass_bg,
        "--pass-fg": pass_fg,
        "--warn-bg": warn_bg,
        "--warn-fg": warn_fg,
        "--shadow": mode_pal["shadow_soft"],
    }


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _normalize_initial_meta(raw_meta: Any) -> list[str]:
    if not raw_meta:
        return [
            "时间：05.18 周日 14:00–17:30",
            "地点：西岸美术馆 · 三号报告厅",
            "席位：限额 180 席 · 实名核验",
        ]
    lines: list[str] = []
    for idx, item in enumerate(raw_meta, start=1):
        if isinstance(item, dict):
            lbl = str(item.get("label") or f"信息 {idx}").strip()
            val = str(item.get("value") or "").strip()
            if val:
                lines.append(f"{lbl}：{val}")
        else:
            txt = str(item or "").strip()
            if txt:
                lines.append(txt)
    return lines or [
        "时间：05.18 周日 14:00–17:30",
        "地点：西岸美术馆 · 三号报告厅",
        "席位：限额 180 席 · 实名核验",
    ]


def build_poster_studio(
    out_path: Path,
    *,
    initial_spec: dict[str, Any] | None = None,
    initial_template: str = "event-poster",
    initial_palette: str | None = None,
    initial_theme: dict[str, Any] | None = None,
    reference_image: Path | None = None,
    title: str = "yf-design 海报可视化调参工作台",
) -> dict[str, Any]:
    """生成零外部 CDN、单文件离线交互式海报调参工作台 HTML（支持 5 模板、画幅切换、前端抽色与回灌导出）。"""
    spec = dict(initial_spec or {})
    tpl_key = str(initial_template or spec.get("template") or "event-poster").strip().lower()
    if tpl_key not in poster_factory.TEMPLATES:
        raise ValueError(f"未知海报模板 {tpl_key!r}，可选：{', '.join(poster_factory.TEMPLATES)}")
    tpl_meta = poster_factory.TEMPLATES[tpl_key]

    resolved_theme: dict[str, Any]
    active_palette: str | None = None
    palette_source = ""
    if initial_theme is not None:
        resolved_theme = dict(initial_theme)
        active_palette = resolved_theme.get("palette_name") or (
            initial_palette if initial_palette in palette.ALL_PALETTES else None
        )
        palette_source = str(
            resolved_theme.get("palette_source")
            or (Path(reference_image).name if reference_image else (active_palette or "custom"))
        )
    elif reference_image is not None:
        resolved_theme, _, raw_dna = poster_factory.resolve_poster_theme(
            font_style=spec.get("font_style") or tpl_meta["default_font"],
            reference_image=reference_image,
        )
        palette_source = str((raw_dna or {}).get("palette_source") or Path(reference_image).name)
    else:
        pal_key = str(initial_palette or spec.get("palette") or tpl_meta["default_palette"]).strip().lower()
        if pal_key not in palette.ALL_PALETTES:
            raise ValueError(f"未知策展色板 {pal_key!r}，可选：{', '.join(palette.ALL_PALETTES)}")
        resolved_theme, _, _ = poster_factory.resolve_poster_theme(
            palette_name=pal_key,
            font_style=spec.get("font_style") or tpl_meta["default_font"],
        )
        active_palette = pal_key
        palette_source = pal_key

    font_style = str(
        spec.get("font_style") or resolved_theme.get("font_style") or tpl_meta["default_font"]
    ).strip().lower()
    if font_style not in palette.FONT_PRESETS:
        font_style = tpl_meta["default_font"]

    workbench_tokens = palette.build_semantic_tokens(resolved_theme.get("accent") or "#B84A27")
    light_vars = _build_mode_vars(workbench_tokens["light"], is_dark=False)
    dark_vars = _build_mode_vars(workbench_tokens["dark"], is_dark=True)

    palettes_payload: dict[str, dict[str, str]] = {}
    for pname, pval in palette.ALL_PALETTES.items():
        palettes_payload[pname] = {
            "name": pname,
            "label": PALETTE_LABELS.get(pname, pname),
            "polarity": pval["polarity"],
            "bg": pval["bg"],
            "ink": pval["ink"],
            "accent": pval["accent"],
        }

    templates_payload: dict[str, dict[str, Any]] = {}
    for tname, tval in poster_factory.TEMPLATES.items():
        templates_payload[tname] = {
            "id": tname,
            "label": tval["label"],
            "default_size": tval["default_size"],
            "default_palette": tval["default_palette"],
            "default_font": tval["default_font"],
            "academic": bool(tval["academic"]),
        }

    init_spec_clean = {
        "eyebrow": str(spec.get("eyebrow") or "春季建筑与平面设计沙龙").strip(),
        "title": str(spec.get("title") or "秩序与留白\n当代出版设计展").strip(),
        "subtitle": str(
            spec.get("subtitle") or "聚焦字体排印、纸张触感与信息层级重构，邀请六位一线装帧设计师现场对谈。"
        ).strip(),
        "meta_lines": _normalize_initial_meta(spec.get("meta")),
        "cta": str(spec.get("cta") or "现场凭预约码入场 · 免费开放").strip(),
        "brand": str(spec.get("brand") or "").strip(),
        "qr_url": str(spec.get("qr_url") or "").strip(),
        "authors": str(spec.get("authors") or "林清、周明远、沈知行").strip(),
        "affiliation": str(spec.get("affiliation") or "信息科学与工程学院 · 智能感知实验室").strip(),
        "deadline": str(spec.get("deadline") or "投递截止：2026.10.31").strip(),
    }

    init_theme_clean = {
        "title": str(spec.get("title") or title).splitlines()[0].strip() or "custom-theme",
        "font_style": font_style,
        "polarity": str(resolved_theme.get("polarity") or "light").strip().lower(),
        "bg": str(resolved_theme["bg"]).upper(),
        "ink": str(resolved_theme["ink"]).upper(),
        "accent": str(resolved_theme["accent"]).upper(),
        "palette_source": palette_source,
    }

    bootstrap = {
        "templates": templates_payload,
        "palettes": palettes_payload,
        "fonts": palette.FONT_PRESETS,
        "font_labels": FONT_LABELS,
        "sizes": list(SIZE_PRESETS),
        "banned_tw": sorted(palette.TAILWIND_BANNED_HEXES),
        "initial": {
            "template": tpl_key,
            "size": tpl_meta["default_size"],
            "palette": active_palette,
            "theme": init_theme_clean,
            "spec": init_spec_clean,
            "raw_spec": spec,
        },
    }

    esc_title = html.escape(title)
    template_options_html = "\n".join(
        f'          <option value="{html.escape(k)}"{" selected" if k == tpl_key else ""}>{html.escape(v["label"])} ({html.escape(k)})</option>'
        for k, v in poster_factory.TEMPLATES.items()
    )
    size_options_html = "\n".join(
        f'          <option value="{html.escape(s["id"])}"{" selected" if s["id"] == tpl_meta["default_size"] else ""}>{html.escape(s["label"])}</option>'
        for s in SIZE_PRESETS
    )
    font_options_html = "\n".join(
        f'          <option value="{html.escape(k)}"{" selected" if k == font_style else ""}>{html.escape(FONT_LABELS.get(k, k))}</option>'
        for k in palette.FONT_PRESETS
    )
    palette_buttons_html = "\n".join(
        f'          <button type="button" class="swatch-btn" data-palette="{html.escape(pname)}" '
        f'aria-pressed="{"true" if pname == active_palette else "false"}" '
        f'aria-label="应用色板 {html.escape(PALETTE_LABELS.get(pname, pname))}">'
        f'<span class="swatch-dots" aria-hidden="true">'
        f'<span class="dot" style="background:{html.escape(pval["bg"])}"></span>'
        f'<span class="dot" style="background:{html.escape(pval["accent"])}"></span>'
        f'<span class="dot" style="background:{html.escape(pval["ink"])}"></span>'
        f"</span>"
        f'<span class="swatch-name">{html.escape(PALETTE_LABELS.get(pname, pname))}</span>'
        f"</button>"
        for pname, pval in palette.ALL_PALETTES.items()
    )

    js_bootstrap = _safe_json(bootstrap)

    html_doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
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
  line-height: 1.5;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.5;
  overflow-x: clip;
}}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }}
}}
.studio-shell {{
  width: 100%;
  max-width: 1440px;
  margin: 0 auto;
  padding: 16px clamp(12px, 2vw, 24px) 32px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding-bottom: 14px;
  margin-bottom: 18px;
  border-bottom: 1px solid var(--border);
}}
.brand-col {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 2px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: var(--accent);
}}
h1 {{
  margin: 0;
  font-size: clamp(1.25rem, 2.2vw, 1.65rem);
  line-height: 1.25;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.top-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 40px;
  min-width: 40px;
  padding: 8px 14px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  font-weight: 600;
  line-height: 1.2;
  cursor: pointer;
  max-width: 100%;
  overflow-wrap: anywhere;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.btn:hover {{
  background-color: var(--surface-alt);
  border-color: var(--accent);
}}
.btn[aria-pressed="true"], .btn-primary {{
  background-color: var(--accent-btn-bg);
  border-color: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
}}
.btn-primary:hover {{
  filter: brightness(1.06);
}}
.workspace {{
  display: grid;
  grid-template-columns: minmax(min(320px, 100%), 420px) minmax(0, 1fr);
  gap: 20px;
  align-items: start;
}}
@media (max-width: 960px) {{
  .workspace {{
    grid-template-columns: minmax(0, 1fr);
  }}
}}
.panel {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  box-shadow: var(--shadow);
  min-width: 0;
}}
.controls-col {{
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}}
.ctrl-section {{
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 12px;
  background-color: var(--surface);
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}}
.ctrl-section h2 {{
  margin: 0;
  font-size: 1rem;
  line-height: 1.3;
  color: var(--fg);
}}
.field {{
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}}
.field label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.field input[type="text"],
.field input[type="url"],
.field select,
.field textarea {{
  width: 100%;
  min-height: 38px;
  padding: 8px 10px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--bg);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
  line-height: 1.4;
}}
.field textarea {{
  min-height: 68px;
  resize: vertical;
}}
#inp-meta {{
  min-height: 104px;
}}
.field-row {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(110px, 100%), 1fr));
  gap: 8px;
  min-width: 0;
}}
.color-chip {{
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--bg);
  min-height: 44px;
}}
.color-chip input[type="color"] {{
  width: 36px;
  height: 32px;
  min-width: 32px;
  min-height: 32px;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  background: transparent;
  cursor: pointer;
  flex-shrink: 0;
}}
.color-hex {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.range-row {{
  display: flex;
  flex-direction: column;
  gap: 4px;
}}
.range-head {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
input[type="range"] {{
  width: 100%;
  min-height: 32px;
  height: 32px;
  accent-color: var(--accent);
  cursor: pointer;
}}
.dropzone {{
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-height: 76px;
  padding: 12px;
  border-radius: 10px;
  border: 2px dashed var(--border-strong);
  background-color: var(--surface-alt);
  text-align: center;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}}
.dropzone.is-dragover {{
  border-color: var(--accent);
}}
.dropzone-input {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  min-width: 44px;
  min-height: 44px;
  opacity: 0;
  cursor: pointer;
}}
.dropzone-title {{
  font-size: 0.9375rem;
  font-weight: 700;
  color: var(--fg);
}}
.dropzone-sub {{
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.swatch-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(132px, 100%), 1fr));
  gap: 8px;
}}
.swatch-btn {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  min-width: 44px;
  padding: 6px 10px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--bg);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
  text-align: left;
  max-width: 100%;
}}
.swatch-btn[aria-pressed="true"] {{
  border: 2px solid var(--accent);
  background-color: var(--surface-alt);
}}
.swatch-dots {{
  display: inline-flex;
  gap: 3px;
  flex-shrink: 0;
}}
.dot {{
  width: 12px;
  height: 12px;
  border-radius: 999px;
  border: 1px solid var(--dot-border);
  display: inline-block;
}}
.swatch-name {{
  overflow-wrap: anywhere;
}}
.contrast-bar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 8px 10px;
  border-radius: 8px;
  background-color: var(--pass-bg);
  color: var(--pass-fg);
  font-size: 0.875rem;
  font-weight: 700;
}}
.contrast-bar.is-warn {{
  background-color: var(--warn-bg);
  color: var(--warn-fg);
}}
.stage-col {{
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}}
@media (min-width: 1024px) {{
  .stage-col {{
    position: sticky;
    top: 16px;
    align-self: start;
  }}
  .stage-viewport {{
    min-height: 600px;
    height: calc(100vh - 180px);
    max-height: 760px;
  }}
}}
.stage-header {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
}}
.stage-meta {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
  font-family: var(--font-mono);
}}
.stage-viewport {{
  position: relative;
  width: 100%;
  min-height: 520px;
  max-height: 760px;
  padding: 16px;
  border-radius: 12px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}}
.stage-canvas-wrap {{
  position: relative;
  border-radius: 8px;
  border: 1px solid var(--canvas-border);
  box-shadow: var(--shadow);
  overflow: hidden;
  transition: filter 160ms ease;
}}
@media (max-width: 640px) {{
  .field-row {{
    grid-template-columns: minmax(0, 1fr);
  }}
  .swatch-grid {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 6px;
  }}
  .swatch-btn {{
    padding: 6px 8px;
    gap: 6px;
    font-size: 0.8125rem;
  }}
  .stage-viewport {{
    min-height: 300px;
    height: auto;
    max-height: none;
    padding: 14px;
  }}
}}
.stage-canvas-wrap.is-grayscale {{
  filter: grayscale(1);
}}
#poster-preview {{
  display: block;
  border: 0;
  transform-origin: top left;
  background: transparent;
}}
.export-actions {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.cli-box {{
  margin: 0;
  padding: 10px 12px;
  border-radius: 8px;
  border: 1px solid var(--border-strong);
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.875rem;
  line-height: 1.5;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.status-note {{
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
  min-height: 1.3em;
}}
</style>
</head>
<body>
<div class="studio-shell">
  <header class="topbar">
    <div class="brand-col">
      <p class="eyebrow">YF-DESIGN STUDIO</p>
      <h1>{esc_title}</h1>
    </div>
    <div class="top-actions">
      <button type="button" class="btn" id="btn-grayscale" aria-pressed="false">灰度审阅</button>
      <button type="button" class="btn" id="btn-theme-toggle" aria-pressed="false">深色工作台</button>
    </div>
  </header>

  <main class="workspace">
    <section class="controls-col" aria-label="海报调参控制栏">
      <div class="ctrl-section">
        <h2>模板与画幅</h2>
        <div class="field">
          <label for="sel-template">海报模板</label>
          <select id="sel-template" aria-label="选择海报模板">
{template_options_html}
          </select>
        </div>
        <div class="field-row">
          <div class="field">
            <label for="sel-size">画幅预设</label>
            <select id="sel-size" aria-label="选择画幅预设">
{size_options_html}
            </select>
          </div>
          <div class="field">
            <label for="sel-font">字体预设</label>
            <select id="sel-font" aria-label="选择字体预设">
{font_options_html}
            </select>
          </div>
        </div>
      </div>

      <div class="ctrl-section">
        <h2>参考图一键抽色套色</h2>
        <div class="dropzone" id="ref-dropzone">
          <input type="file" id="ref-image-input" class="dropzone-input" accept="image/*" aria-label="上传参考图提取配色">
          <span class="dropzone-title">选择或拖入参考图（本地离线解析）</span>
          <span class="dropzone-sub" id="ref-status">当前来源：{html.escape(palette_source)}</span>
        </div>
        <div class="contrast-bar" id="contrast-badge" role="status" aria-live="polite">
          <span>WCAG 正文对比度</span>
          <span id="contrast-value">计算中</span>
        </div>
      </div>

      <div class="ctrl-section">
        <h2>内置策展色板（10 套）</h2>
        <div class="swatch-grid" id="palette-grid">
{palette_buttons_html}
        </div>
      </div>

      <div class="ctrl-section">
        <h2>色彩与排版微调</h2>
        <div class="field-row">
          <div class="field">
            <label for="color-bg">背景色</label>
            <div class="color-chip">
              <input type="color" id="color-bg" value="{html.escape(init_theme_clean['bg'])}" aria-label="海报背景色">
              <span class="color-hex" id="hex-bg">{html.escape(init_theme_clean['bg'])}</span>
            </div>
          </div>
          <div class="field">
            <label for="color-ink">主文字色</label>
            <div class="color-chip">
              <input type="color" id="color-ink" value="{html.escape(init_theme_clean['ink'])}" aria-label="海报主文字色">
              <span class="color-hex" id="hex-ink">{html.escape(init_theme_clean['ink'])}</span>
            </div>
          </div>
          <div class="field">
            <label for="color-accent">强调色</label>
            <div class="color-chip">
              <input type="color" id="color-accent" value="{html.escape(init_theme_clean['accent'])}" aria-label="海报强调色">
              <span class="color-hex" id="hex-accent">{html.escape(init_theme_clean['accent'])}</span>
            </div>
          </div>
        </div>
        <div class="field">
          <label for="sel-polarity">主题极性</label>
          <select id="sel-polarity" aria-label="选择主题极性">
            <option value="light"{" selected" if init_theme_clean["polarity"] == "light" else ""}>浅色纸面（light）</option>
            <option value="dark"{" selected" if init_theme_clean["polarity"] == "dark" else ""}>深色舞台（dark）</option>
          </select>
        </div>
        <div class="range-row">
          <div class="range-head">
            <label for="range-title-scale">主标题字号缩放</label>
            <span id="val-title-scale">1.00×</span>
          </div>
          <input type="range" id="range-title-scale" min="0.75" max="1.35" step="0.05" value="1.00" aria-label="主标题字号缩放">
        </div>
        <div class="range-row">
          <div class="range-head">
            <label for="range-pad-scale">画布内边距比例</label>
            <span id="val-pad-scale">1.00×</span>
          </div>
          <input type="range" id="range-pad-scale" min="0.70" max="1.40" step="0.05" value="1.00" aria-label="画布内边距比例">
        </div>
      </div>

      <div class="ctrl-section">
        <h2>文案内容编辑</h2>
        <div class="field">
          <label for="inp-eyebrow">眉标</label>
          <input type="text" id="inp-eyebrow" value="{html.escape(init_spec_clean['eyebrow'], quote=True)}">
        </div>
        <div class="field">
          <label for="inp-title">主标题（支持换行）</label>
          <textarea id="inp-title">{html.escape(init_spec_clean['title'])}</textarea>
        </div>
        <div class="field">
          <label for="inp-subtitle">副标题</label>
          <textarea id="inp-subtitle">{html.escape(init_spec_clean['subtitle'])}</textarea>
        </div>
        <div class="field">
          <label for="inp-meta">元信息（每行一项：标签：内容）</label>
          <textarea id="inp-meta" rows="4">{html.escape(chr(10).join(init_spec_clean['meta_lines']))}</textarea>
        </div>
        <div class="field">
          <label for="inp-cta">底部行动提示</label>
          <input type="text" id="inp-cta" value="{html.escape(init_spec_clean['cta'], quote=True)}">
        </div>
        <div class="field">
          <label for="inp-brand">品牌名称</label>
          <input type="text" id="inp-brand" value="{html.escape(init_spec_clean['brand'], quote=True)}">
        </div>
        <div class="field">
          <label for="inp-qr">QR 链接</label>
          <input type="url" id="inp-qr" value="{html.escape(init_spec_clean['qr_url'], quote=True)}">
        </div>
      </div>
    </section>

    <section class="stage-col" aria-label="海报实时预览与导出">
      <div class="panel">
        <div class="stage-header">
          <span class="stage-meta" id="stage-info">event-poster · 1080×1350</span>
          <span class="stage-meta" id="stage-scale-info">100%</span>
        </div>
        <div class="stage-viewport" id="stage-viewport">
          <div class="stage-canvas-wrap" id="stage-canvas-wrap">
            <iframe id="poster-preview" title="海报实时预览" width="1080" height="1350" style="aspect-ratio:4/5;" sandbox="allow-same-origin"></iframe>
          </div>
        </div>
      </div>

      <div class="panel">
        <h2 style="margin:0 0 10px;font-size:1rem;">回灌闭环导出</h2>
        <div class="export-actions">
          <button type="button" class="btn btn-primary" id="btn-dl-spec">下载 poster_spec.json</button>
          <button type="button" class="btn btn-primary" id="btn-dl-theme">下载 theme.json</button>
          <button type="button" class="btn" id="btn-copy-cli">复制出图命令</button>
        </div>
        <pre class="cli-box" id="cli-command" style="margin-top:10px;"></pre>
        <p class="status-note" id="export-status" role="status" aria-live="polite"></p>
      </div>
    </section>
  </main>
</div>

<script>
(function () {{
  "use strict";
  const BOOT = {js_bootstrap};
  const BANNED_SET = new Set(BOOT.banned_tw || []);

  const state = {{
    template: BOOT.initial.template,
    size: BOOT.initial.size,
    palette: BOOT.initial.palette,
    theme: Object.assign({{}}, BOOT.initial.theme),
    spec: Object.assign({{}}, BOOT.initial.spec),
    typography: {{ titleScale: 1.0, padScale: 1.0 }},
    workbenchTheme: "auto",
    grayscale: false,
    contrastRatio: 0,
  }};

  const $ = (id) => document.getElementById(id);

  function escHtml(s) {{
    return String(s == null ? "" : s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }}

  function parseHex(raw) {{
    let s = String(raw || "").trim().replace(/^#/, "");
    if (s.length === 3) s = s[0] + s[0] + s[1] + s[1] + s[2] + s[2];
    if (!/^[0-9a-fA-F]{{6}}$/.test(s)) return [184, 74, 39];
    return [parseInt(s.slice(0, 2), 16), parseInt(s.slice(2, 4), 16), parseInt(s.slice(4, 6), 16)];
  }}

  function rgbToHex(r, g, b) {{
    const clamp = (v) => Math.max(0, Math.min(255, Math.round(v)));
    return "#" + [clamp(r), clamp(g), clamp(b)].map((c) => c.toString(16).padStart(2, "0")).join("").toUpperCase();
  }}

  function srgbToLin(v) {{
    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
  }}

  function linToSrgb(v) {{
    const c = Math.max(0, Math.min(1, v));
    return c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055;
  }}

  function relLum(rgb) {{
    const r = srgbToLin(rgb[0] / 255);
    const g = srgbToLin(rgb[1] / 255);
    const b = srgbToLin(rgb[2] / 255);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }}

  function contrastRatioHex(h1, h2) {{
    const l1 = relLum(parseHex(h1));
    const l2 = relLum(parseHex(h2));
    const hi = Math.max(l1, l2);
    const lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }}

  function hexToOklch(hex) {{
    const rgb = parseHex(hex);
    const lr = srgbToLin(rgb[0] / 255);
    const lg = srgbToLin(rgb[1] / 255);
    const lb = srgbToLin(rgb[2] / 255);
    const l_ = Math.cbrt(0.4122214708 * lr + 0.5363325363 * lg + 0.0514459929 * lb);
    const m_ = Math.cbrt(0.2119034982 * lr + 0.6806995451 * lg + 0.1073969566 * lb);
    const s_ = Math.cbrt(0.0883024619 * lr + 0.2817188376 * lg + 0.6299787005 * lb);
    const L = 0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_;
    const a = 1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_;
    const b_ = 0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_;
    const C = Math.hypot(a, b_);
    const h = ((Math.atan2(b_, a) * 180) / Math.PI + 360) % 360;
    return [L, C, h];
  }}

  function oklchToLinRgb(L, C, hDeg) {{
    const hr = (hDeg * Math.PI) / 180;
    const a = C * Math.cos(hr);
    const b = C * Math.sin(hr);
    const l_ = L + 0.3963377774 * a + 0.2158037573 * b;
    const m_ = L - 0.1055613458 * a - 0.0638541728 * b;
    const s_ = L - 0.0894841775 * a - 1.2914855480 * b;
    const l3 = l_ * l_ * l_;
    const m3 = m_ * m_ * m_;
    const s3 = s_ * s_ * s_;
    return [
      +4.0767416621 * l3 - 3.3077115913 * m3 + 0.2309699292 * s3,
      -1.2684380046 * l3 + 2.6097574011 * m3 - 0.3413193965 * s3,
      -0.0041960863 * l3 - 0.7034186147 * m3 + 1.7076147010 * s3,
    ];
  }}

  function oklchToHex(L, C, hDeg) {{
    const cL = Math.max(0, Math.min(1, L));
    let cC = Math.max(0, C);
    const inGamut = (cv) => {{
      const g = oklchToLinRgb(cL, cv, hDeg);
      return g[0] >= -1e-4 && g[0] <= 1.0001 && g[1] >= -1e-4 && g[1] <= 1.0001 && g[2] >= -1e-4 && g[2] <= 1.0001;
    }};
    if (!inGamut(cC)) {{
      let lo = 0;
      let hi = cC;
      for (let i = 0; i < 16; i++) {{
        const mid = (lo + hi) * 0.5;
        if (inGamut(mid)) lo = mid;
        else hi = mid;
      }}
      cC = lo;
    }}
    const g = oklchToLinRgb(cL, cC, hDeg);
    return rgbToHex(linToSrgb(g[0]) * 255, linToSrgb(g[1]) * 255, linToSrgb(g[2]) * 255);
  }}

  function nudgeAwayFromTailwind(hex) {{
    const clean = String(hex || "").trim().replace(/^#/, "").toUpperCase();
    if (!BANNED_SET.has(clean)) return "#" + clean;
    const [L, C, h] = hexToOklch(clean);
    const shifts = [[0.014, 4], [-0.014, -4], [0.022, 8], [-0.022, -8]];
    for (const [dL, dh] of shifts) {{
      const cand = oklchToHex(Math.max(0.06, Math.min(0.96, L + dL)), C, (h + dh + 360) % 360);
      if (!BANNED_SET.has(cand.slice(1))) return cand;
    }}
    return oklchToHex(Math.max(0.08, Math.min(0.94, L + 0.03)), Math.max(0.01, C * 0.92), (h + 11) % 360);
  }}

  function ensureContrastHex(fgHex, bgHex, isDark, minRatio) {{
    let cand = nudgeAwayFromTailwind(fgHex);
    if (contrastRatioHex(cand, bgHex) >= minRatio) return cand;
    let [L, C, h] = hexToOklch(cand);
    const step = isDark ? 0.03 : -0.03;
    for (let i = 0; i < 32; i++) {{
      L = Math.max(0.04, Math.min(0.97, L + step));
      const trial = nudgeAwayFromTailwind(oklchToHex(L, C, h));
      if (contrastRatioHex(trial, bgHex) >= minRatio) return trial;
      if ((isDark && L >= 0.96) || (!isDark && L <= 0.05)) C *= 0.6;
    }}
    return isDark ? "#F6F4EF" : "#171614";
  }}

  function pickAccentButtonColors(accentHex, minRatio) {{
    const cand = nudgeAwayFromTailwind(accentHex);
    const darkFg = "#141210";
    const lightFg = "#FAF8F4";
    const crDark = contrastRatioHex(darkFg, cand);
    const crLight = contrastRatioHex(lightFg, cand);
    let [L, C, h] = hexToOklch(cand);
    if (crLight >= minRatio) return {{ bg: cand, fg: lightFg }};
    const targetFg = (crLight >= 3.2 && L <= 0.68) ? lightFg : (crDark >= crLight ? darkFg : lightFg);
    if (contrastRatioHex(targetFg, cand) >= minRatio) return {{ bg: cand, fg: targetFg }};
    const step = targetFg === lightFg ? -0.02 : 0.02;
    for (let i = 0; i < 28; i++) {{
      L = Math.max(0.08, Math.min(0.92, L + step));
      const trial = nudgeAwayFromTailwind(oklchToHex(L, C, h));
      if (contrastRatioHex(targetFg, trial) >= minRatio) return {{ bg: trial, fg: targetFg }};
    }}
    return {{ bg: cand, fg: crDark >= crLight ? darkFg : lightFg }};
  }}

  function derivePosterTokens(th) {{
    const isDark = th.polarity === "dark";
    const [bL, bC, bh] = hexToOklch(th.bg);
    const [, , ah] = hexToOklch(th.accent);
    const nh = bC >= 0.008 ? bh : ah;
    const surf2 = isDark
      ? nudgeAwayFromTailwind(oklchToHex(Math.min(0.32, bL + 0.06), Math.min(0.02, bC + 0.004), nh))
      : "#FDFBF7";
    const textSec = ensureContrastHex(
      oklchToHex(isDark ? 0.82 : 0.34, 0.011, nh),
      th.bg,
      isDark,
      4.6
    );
    const borderSubtle = nudgeAwayFromTailwind(oklchToHex(isDark ? 0.30 : 0.87, 0.011, nh));
    const shadowTint = oklchToHex(0.14, 0.028, nh);
    const sr = parseHex(shadowTint);
    const ctaCols = pickAccentButtonColors(th.accent, 4.6);
    const fonts = BOOT.fonts[th.font_style] || BOOT.fonts["editorial-tech"];
    return {{
      bg: th.bg,
      ink: th.ink,
      accent: th.accent,
      ctaBg: ctaCols.bg,
      ctaFg: ctaCols.fg,
      surface2: surf2,
      textSecondary: textSec,
      borderSubtle: borderSubtle,
      shadowSoft: `0 12px 32px rgba(${{sr[0]}},${{sr[1]}},${{sr[2]}},${{isDark ? 0.32 : 0.14}})`,
      fonts: fonts,
      polarity: th.polarity,
    }};
  }}

  function parseMetaLines(lines) {{
    const out = [];
    (lines || []).forEach((line, idx) => {{
      const txt = String(line || "").trim();
      if (!txt) return;
      let lbl = "要点 " + (idx + 1);
      let val = txt;
      if (txt.includes("：")) {{
        const parts = txt.split("：");
        lbl = parts[0].trim() || lbl;
        val = parts.slice(1).join("：").trim();
      }} else if (txt.includes(":")) {{
        const parts = txt.split(":");
        lbl = parts[0].trim() || lbl;
        val = parts.slice(1).join(":").trim();
      }}
      if (val) out.push({{ label: lbl, value: val }});
    }});
    if (!out.length) {{
      return [
        {{ label: "时间", value: "05.18 周日 14:00–17:30" }},
        {{ label: "地点", value: "西岸美术馆 · 三号报告厅" }},
        {{ label: "席位", value: "限额 180 席 · 实名核验" }},
      ];
    }}
    return out.slice(0, 3);
  }}

  function getSizeObj() {{
    return BOOT.sizes.find((s) => s.id === state.size) || BOOT.sizes[0];
  }}

  function buildPreviewQrSvg() {{
    const mods = [
      [10,2],[12,2],[14,2],[10,4],[13,4],[11,6],[13,6],[10,8],[12,8],[14,8],
      [2,10],[4,10],[7,10],[10,10],[12,10],[15,10],[18,10],[21,10],
      [3,12],[6,12],[9,12],[11,12],[14,12],[17,12],[20,12],[22,12],
      [2,14],[5,14],[8,14],[11,14],[13,14],[16,14],[19,14],[22,14],
      [10,16],[12,16],[15,16],[18,16],[21,16],
      [11,18],[14,18],[16,18],[19,18],[22,18],
      [10,20],[13,20],[15,20],[18,20],[20,20],
      [11,22],[14,22],[17,22],[20,22],[22,22]
    ];
    const rects = mods.map(([x, y]) => `<rect x="${{x}}" y="${{y}}" width="1.2" height="1.2"/>`).join("");
    const eye = (x, y) =>
      `<rect x="${{x}}" y="${{y}}" width="7" height="7" fill="#141414"/>` +
      `<rect x="${{x + 1}}" y="${{y + 1}}" width="5" height="5" fill="#FAF9F6"/>` +
      `<rect x="${{x + 2}}" y="${{y + 2}}" width="3" height="3" fill="#141414"/>`;
    return (
      `<svg class="qr-svg" viewBox="0 0 25 25" width="76" height="76" aria-hidden="true" shape-rendering="crispEdges">` +
      `<rect width="25" height="25" fill="#FAF9F6"/>` +
      eye(2, 2) + eye(16, 2) + eye(2, 16) +
      `<g fill="#141414">${{rects}}</g>` +
      `</svg>`
    );
  }}

  function extractBrandInitial(brand) {{
    const s = String(brand || "").trim();
    if (!s) return "B";
    const cjk = s.match(/[\u4e00-\u9fff]/);
    if (cjk) return cjk[0];
    return s[0].toUpperCase();
  }}

  function buildPosterSrcdoc() {{
    const sz = getSizeObj();
    const tk = derivePosterTokens(state.theme);
    const sp = state.spec;
    const tScale = state.typography.titleScale;
    const pScale = state.typography.padScale;
    const meta = parseMetaLines(sp.meta_lines);
    const titleHtml = String(sp.title || "主标题").split(/\\r?\\n/).filter((l) => l.trim()).map(escHtml).join("<br>");
    const brandHtml = sp.brand
      ? `<div class="brand-badge"><span class="brand-dot" aria-hidden="true">${{escHtml(extractBrandInitial(sp.brand))}}</span><span>${{escHtml(sp.brand)}}</span></div>`
      : "";
    const qrCapText = String(sp.cta || "").trim() || "扫码前往";
    const qrHtml = sp.qr_url
      ? `<div class="qr-box">${{buildPreviewQrSvg()}}<span class="qr-cap">${{escHtml(qrCapText)}}</span></div>`
      : "";

    let extraCss = "";
    let bodyHtml = "";

    if (state.template === "event-poster") {{
      extraCss = `
        [data-yf-poster]{{display:flex;flex-direction:column;justify-content:space-between;padding:calc(min(6cqw,5cqh) * ${{pScale}});gap:min(3cqw,2.4cqh);}}
        .ev-top{{display:flex;align-items:center;justify-content:space-between;gap:2.5cqw;}}
        .ev-hero{{display:flex;flex-direction:column;gap:min(2.6cqw,2.1cqh);}}
        .ev-title{{font-family:var(--font-display);font-size:calc(min(9.8cqw,7.6cqh) * ${{tScale}});line-height:1.13;font-weight:700;}}
        .ev-sub{{font-size:min(2.9cqw,2.3cqh);line-height:1.55;color:var(--text-secondary);max-width:92%;}}
        .ev-panel{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:20px;padding:14px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:min(2cqw,1.6cqh);}}
        .meta-card{{background:var(--bg);border:1px solid var(--border-subtle);border-top:4px solid var(--accent);border-radius:8px;padding:min(2.4cqw,2cqh);display:flex;flex-direction:column;gap:0.5em;}}
        .meta-lbl{{font-size:min(2cqw,1.7cqh);color:var(--text-secondary);font-weight:600;}}
        .meta-val{{font-size:min(2.5cqw,2.1cqh);color:var(--ink);font-weight:700;font-family:var(--font-num);}}
        .ev-foot{{display:flex;align-items:flex-end;justify-content:space-between;gap:3cqw;padding-top:min(2.2cqw,1.8cqh);border-top:2px solid var(--border-subtle);}}
      `;
      const cards = meta.map((m) => `<div class="meta-card"><span class="meta-lbl">${{escHtml(m.label)}}</span><strong class="meta-val">${{escHtml(m.value)}}</strong></div>`).join("");
      bodyHtml = `
        <header class="ev-top"><span class="eyebrow-pill">${{escHtml(sp.eyebrow)}}</span>${{brandHtml}}</header>
        <section class="ev-hero"><h1 class="ev-title">${{titleHtml}}</h1><div class="accent-bar" style="width:15cqw"></div><p class="ev-sub">${{escHtml(sp.subtitle)}}</p></section>
        <section class="ev-panel">${{cards}}</section>
        <footer class="ev-foot"><span class="cta-pill">${{escHtml(sp.cta)}}</span>${{qrHtml}}</footer>
      `;
    }} else if (state.template === "academic-poster") {{
      extraCss = `
        [data-yf-poster]{{display:flex;flex-direction:column;justify-content:space-between;padding:calc(min(4.2cqw,3.4cqh) * ${{pScale}});gap:min(2.2cqw,1.8cqh);}}
        .ac-head{{background:var(--ink);color:var(--bg);border-radius:18px;border-left:10px solid var(--accent);padding:min(3.2cqw,2.5cqh) min(3.8cqw,3cqh);display:flex;flex-direction:column;gap:1cqh;}}
        .ac-conf{{font-size:min(2cqw,1.6cqh);letter-spacing:0.12em;font-weight:600;}}
        .ac-title{{font-family:var(--font-display);font-size:calc(min(4.3cqw,3.3cqh) * ${{tScale}});line-height:1.24;font-weight:700;}}
        .ac-auth{{font-size:min(2cqw,1.6cqh);opacity:0.92;}}
        .ac-metrics{{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:min(1.8cqw,1.4cqh);}}
        .ac-m{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:10px;padding:min(2cqw,1.6cqh);display:flex;flex-direction:column;gap:0.35em;}}
        .ac-mv{{font-size:min(4.2cqw,3.2cqh);font-weight:700;font-family:var(--font-num);}}
        .ac-ml{{font-size:min(1.8cqw,1.4cqh);color:var(--text-secondary);font-weight:600;}}
        .ac-grid{{flex:1 1 auto;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:min(2cqw,1.6cqh);}}
        .ac-card{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-top:4px solid var(--accent);border-radius:10px;padding:min(2.4cqw,1.9cqh);display:flex;flex-direction:column;gap:0.7em;}}
        .ac-wide{{grid-column:1 / -1;}}
        .ac-card h2{{font-size:min(2.5cqw,2cqh);}}
        .ac-card p{{font-size:min(2cqw,1.55cqh);line-height:1.55;color:var(--text-secondary);}}
        .ac-foot{{display:flex;align-items:center;justify-content:space-between;padding-top:min(1.6cqw,1.3cqh);border-top:2px solid var(--border-subtle);font-size:min(1.9cqw,1.5cqh);font-weight:600;}}
      `;
      bodyHtml = `
        <header class="ac-head"><span class="ac-conf">${{escHtml(sp.eyebrow)}}</span><h1 class="ac-title">${{titleHtml}}</h1><p class="ac-auth">${{escHtml(sp.authors)}} · ${{escHtml(sp.affiliation)}}</p></header>
        <section class="ac-metrics">
          <div class="ac-m"><strong class="ac-mv">96.4%</strong><span class="ac-ml">强噪声识别准确率</span></div>
          <div class="ac-m"><strong class="ac-mv">-14.2 dB</strong><span class="ac-ml">最低可用信噪比</span></div>
          <div class="ac-m"><strong class="ac-mv">3.8 ms</strong><span class="ac-ml">单帧边缘推理耗时</span></div>
        </section>
        <section class="ac-grid">
          <article class="ac-card"><h2>01 研究背景</h2><p>${{escHtml(sp.subtitle)}}</p></article>
          <article class="ac-card"><h2>02 核心方法与公式</h2><p>构建双分支小波分解与跨尺度门控注意力融合结构，自适应抑制瞬态干扰。</p></article>
          <article class="ac-card ac-wide"><h2>03 实验结果与结论摘要</h2><p>在多组公开工业与自采实测数据集上较基线提升 6.8 个百分点，连续运行稳定可靠。</p></article>
        </section>
        <footer class="ac-foot"><span>${{escHtml(sp.cta)}}</span>${{qrHtml}}</footer>
      `;
    }} else if (state.template === "product-launch") {{
      extraCss = `
        [data-yf-poster]{{display:flex;flex-direction:column;justify-content:space-between;padding:calc(min(5.8cqw,4.8cqh) * ${{pScale}});gap:min(2.6cqw,2.2cqh);}}
        .pl-top{{display:flex;align-items:center;justify-content:space-between;gap:2cqw;}}
        .pl-hero{{display:flex;flex-direction:column;gap:min(2.2cqw,1.8cqh);}}
        .pl-title{{font-family:var(--font-display);font-size:calc(min(9.2cqw,7.2cqh) * ${{tScale}});line-height:1.13;font-weight:700;}}
        .pl-sub{{font-size:min(2.75cqw,2.2cqh);line-height:1.55;color:var(--text-secondary);max-width:92%;}}
        .pl-metrics{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:18px;padding:14px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:min(1.8cqw,1.5cqh);}}
        .pl-m{{background:var(--bg);border:1px solid var(--border-subtle);border-top:4px solid var(--accent);border-radius:8px;padding:min(2.4cqw,2cqh);display:flex;flex-direction:column;gap:0.45em;}}
        .pl-num{{font-size:min(5.2cqw,4.2cqh);font-weight:700;font-family:var(--font-num);}}
        .pl-lbl{{font-size:min(2cqw,1.6cqh);color:var(--text-secondary);font-weight:600;}}
        .pl-feats{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-left:5px solid var(--accent);border-radius:10px;padding:min(2.5cqw,2cqh) min(3cqw,2.5cqh);}}
        .pl-feats ul{{padding-left:1.1em;display:flex;flex-direction:column;gap:0.65em;font-size:min(2.3cqw,1.85cqh);}}
        .pl-foot{{display:flex;align-items:center;justify-content:space-between;gap:2.5cqw;}}
      `;
      bodyHtml = `
        <header class="pl-top"><span class="eyebrow-pill">${{escHtml(sp.eyebrow)}}</span>${{brandHtml}}</header>
        <section class="pl-hero"><h1 class="pl-title">${{titleHtml}}</h1><div class="accent-bar" style="width:16cqw"></div><p class="pl-sub">${{escHtml(sp.subtitle)}}</p></section>
        <section class="pl-metrics">
          <div class="pl-m"><strong class="pl-num">0.3 dB</strong><span class="pl-lbl">全频段频响波动</span></div>
          <div class="pl-m"><strong class="pl-num">124 dB</strong><span class="pl-lbl">动态范围信噪比</span></div>
          <div class="pl-m"><strong class="pl-num">1.2 ms</strong><span class="pl-lbl">超低延迟总线</span></div>
        </section>
        <section class="pl-feats"><ul>${{meta.map((m) => `<li>${{escHtml(m.label)}}：${{escHtml(m.value)}}</li>`).join("")}}</ul></section>
        <footer class="pl-foot"><span class="cta-pill">${{escHtml(sp.cta)}}</span>${{qrHtml}}</footer>
      `;
    }} else if (state.template === "social-cover") {{
      extraCss = `
        .sc-top,.sc-main,.sc-side{{position:absolute;}}
        .sc-top{{top:6cqh;left:6.5cqw;right:6.5cqw;display:flex;align-items:center;justify-content:space-between;}}
        .sc-main{{top:18cqh;left:6.5cqw;right:6.5cqw;display:flex;flex-direction:column;gap:min(2.4cqw,2.2cqh);}}
        .sc-title{{font-family:var(--font-display);font-size:calc(min(8.6cqw,7.4cqh) * ${{tScale}});line-height:1.15;font-weight:700;}}
        .sc-sub{{font-size:min(3cqw,2.6cqh);line-height:1.5;color:var(--text-secondary);}}
        .sc-side{{bottom:6cqh;left:6.5cqw;right:6.5cqw;background:var(--surface-2);border:1.5px solid var(--border-subtle);border-top:4px solid var(--accent);border-radius:16px;padding:14px;display:flex;flex-direction:column;justify-content:space-between;gap:min(2.2cqw,2cqh);}}
        .sc-box{{background:var(--bg);border:1px solid var(--border-subtle);border-radius:8px;padding:min(2.4cqw,2.2cqh);display:flex;flex-direction:column;gap:0.35em;}}
        .sc-mv{{font-size:min(5.6cqw,4.8cqh);font-weight:700;font-family:var(--font-num);}}
        .sc-ml{{font-size:min(2.1cqw,1.9cqh);color:var(--text-secondary);font-weight:600;}}
        @container (min-aspect-ratio: 3 / 2) {{
          .sc-top{{top:8cqh;left:5.5cqw;width:57cqw;right:auto;}}
          .sc-main{{top:24cqh;left:5.5cqw;width:57cqw;right:auto;gap:2.8cqh;}}
          .sc-side{{top:8cqh;bottom:8cqh;right:5.5cqw;left:auto;width:29cqw;}}
          .sc-title{{font-size:calc(min(4.8cqw,10.5cqh) * ${{tScale}});}}
          .sc-sub{{font-size:min(2.05cqw,4.6cqh);}}
          .sc-mv{{font-size:min(3.8cqw,9.2cqh);}}
          .sc-ml{{font-size:min(1.65cqw,3.9cqh);}}
        }}
      `;
      bodyHtml = `
        <header class="sc-top"><span class="eyebrow-pill">${{escHtml(sp.eyebrow)}}</span>${{brandHtml}}</header>
        <section class="sc-main"><h1 class="sc-title">${{titleHtml}}</h1><div class="accent-bar" style="width:14cqw"></div><p class="sc-sub">${{escHtml(sp.subtitle)}}</p></section>
        <aside class="sc-side"><div class="sc-box"><strong class="sc-mv">${{escHtml(meta[0] ? meta[0].value : "7 大平台")}}</strong><span class="sc-ml">${{escHtml(meta[0] ? meta[0].label : "响应式覆盖")}}</span></div><span class="cta-pill">${{escHtml(sp.cta)}}</span></aside>
      `;
    }} else {{
      extraCss = `
        [data-yf-poster]{{display:flex;flex-direction:column;justify-content:space-between;padding:calc(min(5.4cqw,4.5cqh) * ${{pScale}});gap:min(2.3cqw,1.9cqh);}}
        .rc-hero{{display:flex;flex-direction:column;align-items:flex-start;gap:min(2cqw,1.6cqh);}}
        .rc-title{{font-family:var(--font-display);font-size:calc(min(8.6cqw,6.8cqh) * ${{tScale}});line-height:1.14;font-weight:700;}}
        .rc-sub{{font-size:min(2.55cqw,2.05cqh);line-height:1.5;color:var(--text-secondary);}}
        .rc-roles{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:16px;padding:14px;display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:min(2cqw,1.6cqh);}}
        .rc-role{{background:var(--bg);border:1px solid var(--border-subtle);border-top:4px solid var(--accent);border-radius:8px;padding:min(2.2cqw,1.8cqh);display:flex;flex-direction:column;gap:0.5em;}}
        .rc-role strong{{font-size:min(2.5cqw,2cqh);}}
        .rc-role p{{font-size:min(2cqw,1.6cqh);color:var(--text-secondary);}}
        .rc-foot{{background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:16px;padding:min(2.4cqw,2cqh) min(3cqw,2.5cqh);display:flex;align-items:center;justify-content:space-between;gap:2.5cqw;}}
      `;
      bodyHtml = `
        <header class="rc-hero"><span class="eyebrow-pill">${{escHtml(sp.eyebrow)}}</span><h1 class="rc-title">${{titleHtml}}</h1><div class="accent-bar" style="width:15cqw"></div><p class="rc-sub">${{escHtml(sp.subtitle)}}</p></header>
        <section class="rc-roles">
          <div class="rc-role"><strong>视觉与版式设计</strong><p>负责海报模板、色彩系统与出版排版规范设计。</p></div>
          <div class="rc-role"><strong>Python 工具链工程</strong><p>参与渲染引擎、自动化审计与文档管线研发。</p></div>
        </section>
        <footer class="rc-foot"><div style="display:flex;flex-direction:column;gap:0.8em;align-items:flex-start"><span class="cta-pill">${{escHtml(sp.deadline)}}</span><span style="font-weight:700;font-size:min(2.2cqw,1.8cqh)">${{escHtml(sp.cta)}}</span></div>${{qrHtml}}</footer>
      `;
    }}

    return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><style>
      :root{{color-scheme:${{tk.polarity}};--bg:${{tk.bg}};--ink:${{tk.ink}};--accent:${{tk.accent}};--cta-bg:${{tk.ctaBg}};--cta-fg:${{tk.ctaFg}};--surface-2:${{tk.surface2}};--text-secondary:${{tk.textSecondary}};--border-subtle:${{tk.borderSubtle}};--shadow-soft:${{tk.shadowSoft}};--font-display:${{tk.fonts.display}};--font-sans:${{tk.fonts.sans}};--font-num:${{tk.fonts.num}};--yf-width:${{sz.w}}px;--yf-height:${{sz.h}}px;}}
      *{{box-sizing:border-box;}}body{{margin:0;background:var(--bg);}}h1,h2,h3,p,ul{{margin:0;}}
      [data-yf-poster]{{position:relative;width:var(--yf-width);height:var(--yf-height);overflow:hidden;container-type:size;background:var(--bg);color:var(--ink);font-family:var(--font-sans);}}
      .eyebrow-pill{{display:inline-block;background:var(--ink);color:var(--bg);border-radius:999px;font-weight:700;letter-spacing:0.14em;font-size:min(2.2cqw,1.9cqh);padding:0.5em 1.15em;white-space:nowrap;}}
      .accent-bar{{height:5px;border-radius:999px;background:var(--accent);}}
      .cta-pill{{display:inline-block;background:var(--cta-bg);color:var(--cta-fg);border-radius:8px;font-weight:700;letter-spacing:0.06em;font-size:min(2.35cqw,1.95cqh);padding:0.65em 1.3em;}}
      .brand-badge{{display:inline-flex;align-items:center;gap:0.48em;padding:0.38em 0.85em 0.38em 0.45em;border-radius:999px;background:var(--surface-2);border:1px solid var(--border-subtle);font-weight:700;font-size:min(2cqw,1.7cqh);color:var(--ink);white-space:nowrap;}}
      .brand-dot{{display:inline-flex;align-items:center;justify-content:center;width:1.65em;height:1.65em;border-radius:999px;background:var(--cta-bg);color:var(--cta-fg);font-size:0.86em;font-weight:700;line-height:1;flex-shrink:0;}}
      .qr-box{{display:inline-flex;flex-direction:column;align-items:center;gap:5px;background:var(--surface-2);border:1.5px solid var(--border-subtle);border-radius:8px;padding:8px 10px;flex-shrink:0;}}
      .qr-svg{{display:block;width:76px;height:76px;background:#FAF9F6;border:2px solid #FAF9F6;border-radius:4px;}}
      .qr-cap{{font-size:min(1.65cqw,1.38cqh);font-weight:600;color:var(--ink);text-align:center;line-height:1.2;white-space:nowrap;}}
      ${{extraCss}}
    </style></head><body><main data-yf-poster data-template="${{escHtml(state.template)}}">${{bodyHtml}}</main></body></html>`;
  }}

  function fitPreviewFrame() {{
    const sz = getSizeObj();
    const vp = $("stage-viewport");
    const wrap = $("stage-canvas-wrap");
    const iframe = $("poster-preview");
    const isNarrow = window.innerWidth <= 640;
    const pad = isNarrow ? 28 : 32;
    const availW = Math.max(180, vp.clientWidth - pad);
    const availH = isNarrow
      ? Math.max(260, Math.min(460, Math.round(availW * (sz.h / sz.w))))
      : Math.max(260, Math.min(728, vp.clientHeight - pad));
    const scale = Math.min(availW / sz.w, availH / sz.h, 1);
    const visW = Math.max(120, Math.round(sz.w * scale));
    const visH = Math.max(120, Math.round(sz.h * scale));
    wrap.style.width = visW + "px";
    wrap.style.height = visH + "px";
    iframe.style.width = sz.w + "px";
    iframe.style.height = sz.h + "px";
    iframe.style.transform = `scale(${{scale.toFixed(4)}})`;
    $("stage-info").textContent = `${{state.template}} · ${{sz.w}}×${{sz.h}}`;
    $("stage-scale-info").textContent = `${{Math.round(scale * 100)}}%`;
  }}

  function buildExportSpec() {{
    const meta = parseMetaLines(state.spec.meta_lines);
    const out = Object.assign({{}}, BOOT.initial.raw_spec || {{}}, {{
      template: state.template,
      eyebrow: state.spec.eyebrow,
      title: state.spec.title,
      subtitle: state.spec.subtitle,
      meta: meta,
      cta: state.spec.cta,
      font_style: state.theme.font_style,
    }});
    if (state.spec.brand) out.brand = state.spec.brand;
    else delete out.brand;
    if (state.spec.qr_url) out.qr_url = state.spec.qr_url;
    else delete out.qr_url;
    if (state.palette) out.palette = state.palette;
    else delete out.palette;
    if (state.template === "academic-poster") {{
      if (state.spec.authors) out.authors = state.spec.authors;
      if (state.spec.affiliation) out.affiliation = state.spec.affiliation;
    }}
    if (state.template === "recruit-poster" && state.spec.deadline) {{
      out.deadline = state.spec.deadline;
    }}
    return out;
  }}

  function buildExportTheme() {{
    return {{
      title: (String(state.spec.title || "").split(/\\r?\\n/)[0] || "custom-theme").trim(),
      font_style: state.theme.font_style,
      polarity: state.theme.polarity,
      bg: state.theme.bg,
      ink: state.theme.ink,
      accent: state.theme.accent,
      palette_source: state.theme.palette_source || "studio",
    }};
  }}

  function syncUiAndRender() {{
    const cr = contrastRatioHex(state.theme.ink, state.theme.bg);
    state.contrastRatio = Number(cr.toFixed(2));
    const grade = cr >= 7.0 ? "AAA" : (cr >= 4.5 ? "AA" : "需提高");
    $("contrast-value").textContent = `${{cr.toFixed(1)}}:1 (${{grade}})`;
    $("contrast-badge").classList.toggle("is-warn", cr < 4.5);

    $("sel-template").value = state.template;
    $("sel-size").value = state.size;
    $("sel-font").value = state.theme.font_style;
    $("sel-polarity").value = state.theme.polarity;
    $("color-bg").value = state.theme.bg;
    $("color-ink").value = state.theme.ink;
    $("color-accent").value = state.theme.accent;
    $("hex-bg").textContent = state.theme.bg;
    $("hex-ink").textContent = state.theme.ink;
    $("hex-accent").textContent = state.theme.accent;
    $("val-title-scale").textContent = state.typography.titleScale.toFixed(2) + "×";
    $("val-pad-scale").textContent = state.typography.padScale.toFixed(2) + "×";
    $("ref-status").textContent = "当前来源：" + (state.theme.palette_source || "自定义");

    document.querySelectorAll(".swatch-btn").forEach((btn) => {{
      btn.setAttribute("aria-pressed", btn.dataset.palette === state.palette ? "true" : "false");
    }});

    const tplInfo = BOOT.templates[state.template] || {{}};
    const sizeArg = (state.size && state.size !== tplInfo.default_size) ? ` --size ${{state.size}}` : "";
    $("cli-command").textContent =
      `python scripts/yf_design.py factory build --template ${{state.template}}${{sizeArg}} --spec poster_spec.json --theme theme.json --out-dir ./poster_out`;

    const iframe = $("poster-preview");
    iframe.srcdoc = buildPosterSrcdoc();
    fitPreviewFrame();
  }}

  function extractColorsFromImageElement(img, fileName) {{
    const maxDim = 96;
    const scale = Math.min(1, maxDim / Math.max(img.naturalWidth || 1, img.naturalHeight || 1));
    const w = Math.max(1, Math.round((img.naturalWidth || 1) * scale));
    const h = Math.max(1, Math.round((img.naturalHeight || 1) * scale));
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d", {{ willReadFrequently: true }});
    ctx.drawImage(img, 0, 0, w, h);
    const data = ctx.getImageData(0, 0, w, h).data;

    const buckets = new Map();
    let totalPx = 0;
    for (let i = 0; i < data.length; i += 4) {{
      if (data[i + 3] < 128) continue;
      const r = data[i];
      const g = data[i + 1];
      const b = data[i + 2];
      const key = ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3);
      let entry = buckets.get(key);
      if (!entry) {{
        entry = {{ cnt: 0, r: 0, g: 0, b: 0 }};
        buckets.set(key, entry);
      }}
      entry.cnt += 1;
      entry.r += r;
      entry.g += g;
      entry.b += b;
      totalPx += 1;
    }}
    totalPx = totalPx || 1;
    const clusters = Array.from(buckets.values())
      .sort((a, b) => b.cnt - a.cnt)
      .slice(0, 12)
      .map((e) => {{
        const hx = rgbToHex(e.r / e.cnt, e.g / e.cnt, e.b / e.cnt);
        const [L, C, hu] = hexToOklch(hx);
        return {{ cnt: e.cnt, hex: hx, L, C, h: hu }};
      }});
    if (!clusters.length) return;

    const bgPool = clusters.filter((c) => c.C <= 0.12);
    const bgDom = (bgPool.length ? bgPool : clusters)[0];
    const isDark = bgDom.L < 0.52;
    const tunedBg = isDark
      ? oklchToHex(Math.max(0.14, Math.min(0.25, bgDom.L)), Math.min(0.032, bgDom.C), bgDom.h)
      : oklchToHex(Math.max(0.93, Math.min(0.97, bgDom.L)), Math.min(0.020, bgDom.C), bgDom.h);
    const bgHex = nudgeAwayFromTailwind(tunedBg);

    const accentPool = clusters.filter((c) => c.C >= 0.055);
    let tunedAccent = isDark ? "#D46B43" : "#B84A27";
    if (accentPool.length) {{
      accentPool.sort((a, b) => {{
        const sa = a.C * (0.4 + 0.6 * Math.min(1, (a.cnt / totalPx) * 6));
        const sb = b.C * (0.4 + 0.6 * Math.min(1, (b.cnt / totalPx) * 6));
        return sb - sa;
      }});
      const ac = accentPool[0];
      const targetL = isDark ? Math.max(0.58, Math.min(0.76, ac.L)) : Math.max(0.42, Math.min(0.58, ac.L));
      tunedAccent = oklchToHex(targetL, Math.max(0.085, Math.min(0.21, ac.C)), ac.h);
    }}
    const accentHex = nudgeAwayFromTailwind(tunedAccent);
    const rawInk = isDark ? oklchToHex(0.96, 0.008, bgDom.h) : oklchToHex(0.16, 0.010, bgDom.h);
    const inkHex = ensureContrastHex(rawInk, bgHex, isDark, 4.65);

    state.palette = null;
    state.theme.polarity = isDark ? "dark" : "light";
    state.theme.bg = bgHex;
    state.theme.ink = inkHex;
    state.theme.accent = accentHex;
    state.theme.palette_source = fileName || "reference-image";
    syncUiAndRender();
    $("export-status").textContent = `已从参考图提取配色（${{state.theme.polarity}} 模式，对比度 ${{state.contrastRatio}}:1）。`;
  }}

  function handleImageFile(file) {{
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {{
      const img = new Image();
      img.onload = () => extractColorsFromImageElement(img, file.name);
      img.src = String(reader.result || "");
    }};
    reader.readAsDataURL(file);
  }}

  function downloadJson(filename, obj) {{
    const blob = new Blob([JSON.stringify(obj, null, 2) + "\\n"], {{ type: "application/json;charset=utf-8" }});
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 500);
    $("export-status").textContent = `已触发下载 ${{filename}}。`;
  }}

  function setTemplate(tpl) {{
    if (!BOOT.templates[tpl]) return false;
    state.template = tpl;
    state.size = BOOT.templates[tpl].default_size;
    syncUiAndRender();
    return true;
  }}

  function setPalette(name) {{
    const p = BOOT.palettes[name];
    if (!p) return false;
    state.palette = name;
    state.theme.polarity = p.polarity;
    state.theme.bg = p.bg.toUpperCase();
    state.theme.ink = p.ink.toUpperCase();
    state.theme.accent = p.accent.toUpperCase();
    state.theme.palette_source = name;
    syncUiAndRender();
    return true;
  }}

  $("sel-template").addEventListener("change", (e) => setTemplate(e.target.value));
  $("sel-size").addEventListener("change", (e) => {{ state.size = e.target.value; syncUiAndRender(); }});
  $("sel-font").addEventListener("change", (e) => {{ state.theme.font_style = e.target.value; syncUiAndRender(); }});
  $("sel-polarity").addEventListener("change", (e) => {{
    state.palette = null;
    state.theme.polarity = e.target.value;
    syncUiAndRender();
  }});

  $("palette-grid").addEventListener("click", (e) => {{
    const btn = e.target.closest(".swatch-btn");
    if (btn && btn.dataset.palette) setPalette(btn.dataset.palette);
  }});

  $("color-bg").addEventListener("input", (e) => {{
    state.palette = null;
    state.theme.bg = e.target.value.toUpperCase();
    state.theme.palette_source = "custom";
    syncUiAndRender();
  }});
  $("color-ink").addEventListener("input", (e) => {{
    state.palette = null;
    state.theme.ink = e.target.value.toUpperCase();
    state.theme.palette_source = "custom";
    syncUiAndRender();
  }});
  $("color-accent").addEventListener("input", (e) => {{
    state.palette = null;
    state.theme.accent = e.target.value.toUpperCase();
    state.theme.palette_source = "custom";
    syncUiAndRender();
  }});

  $("range-title-scale").addEventListener("input", (e) => {{
    state.typography.titleScale = parseFloat(e.target.value) || 1.0;
    syncUiAndRender();
  }});
  $("range-pad-scale").addEventListener("input", (e) => {{
    state.typography.padScale = parseFloat(e.target.value) || 1.0;
    syncUiAndRender();
  }});

  $("inp-eyebrow").addEventListener("input", (e) => {{ state.spec.eyebrow = e.target.value; syncUiAndRender(); }});
  $("inp-title").addEventListener("input", (e) => {{ state.spec.title = e.target.value; syncUiAndRender(); }});
  $("inp-subtitle").addEventListener("input", (e) => {{ state.spec.subtitle = e.target.value; syncUiAndRender(); }});
  $("inp-meta").addEventListener("input", (e) => {{
    state.spec.meta_lines = e.target.value.split(/\\r?\\n/);
    syncUiAndRender();
  }});
  $("inp-cta").addEventListener("input", (e) => {{ state.spec.cta = e.target.value; syncUiAndRender(); }});
  $("inp-brand").addEventListener("input", (e) => {{ state.spec.brand = e.target.value; syncUiAndRender(); }});
  $("inp-qr").addEventListener("input", (e) => {{ state.spec.qr_url = e.target.value; syncUiAndRender(); }});

  $("ref-image-input").addEventListener("change", (e) => {{
    const f = e.target.files && e.target.files[0];
    if (f) handleImageFile(f);
  }});
  const dz = $("ref-dropzone");
  dz.addEventListener("dragover", (e) => {{ e.preventDefault(); dz.classList.add("is-dragover"); }});
  dz.addEventListener("dragleave", () => dz.classList.remove("is-dragover"));
  dz.addEventListener("drop", (e) => {{
    e.preventDefault();
    dz.classList.remove("is-dragover");
    const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
    if (f) handleImageFile(f);
  }});

  $("btn-grayscale").addEventListener("click", () => {{
    state.grayscale = !state.grayscale;
    $("btn-grayscale").setAttribute("aria-pressed", state.grayscale ? "true" : "false");
    $("stage-canvas-wrap").classList.toggle("is-grayscale", state.grayscale);
  }});

  function detectEffectiveWorkbenchTheme() {{
    const explicit = document.documentElement.getAttribute("data-theme");
    if (explicit === "dark" || explicit === "light") return explicit;
    return (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) ? "dark" : "light";
  }}

  function applyWorkbenchTheme(mode) {{
    const resolved = mode === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", resolved);
    state.workbenchTheme = resolved;
    const btn = $("btn-theme-toggle");
    if (btn) {{
      btn.setAttribute("aria-pressed", resolved === "dark" ? "true" : "false");
      btn.textContent = resolved === "dark" ? "浅色工作台" : "深色工作台";
    }}
  }}

  $("btn-theme-toggle").addEventListener("click", () => {{
    const cur = detectEffectiveWorkbenchTheme();
    applyWorkbenchTheme(cur === "dark" ? "light" : "dark");
  }});

  $("btn-dl-spec").addEventListener("click", () => downloadJson("poster_spec.json", buildExportSpec()));
  $("btn-dl-theme").addEventListener("click", () => downloadJson("theme.json", buildExportTheme()));
  $("btn-copy-cli").addEventListener("click", () => {{
    const cmd = $("cli-command").textContent;
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(cmd).then(() => {{
        $("export-status").textContent = "已复制出图命令到剪贴板。";
      }}).catch(() => {{
        $("export-status").textContent = "请手动选择上方命令复制。";
      }});
    }} else {{
      $("export-status").textContent = "请手动选择上方命令复制。";
    }}
  }});

  window.addEventListener("resize", fitPreviewFrame);

  window.__YF_STUDIO__ = {{
    getState: () => JSON.parse(JSON.stringify(state)),
    exportSpec: () => buildExportSpec(),
    exportTheme: () => buildExportTheme(),
    setTemplate: (tpl) => setTemplate(tpl),
    setPalette: (name) => setPalette(name),
  }};

  applyWorkbenchTheme(detectEffectiveWorkbenchTheme());
  syncUiAndRender();
}})();
</script>
</body>
</html>
"""

    out = Path(out_path).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_doc, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out),
        "template": tpl_key,
        "palette": active_palette or "custom",
        "font_style": font_style,
        "theme": init_theme_clean,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 单文件离线交互式海报可视化调参工作台生成器")
    parser.add_argument("--out", type=Path, required=True, help="输出单文件 HTML 路径")
    parser.add_argument("--template", default="event-poster", choices=sorted(poster_factory.TEMPLATES.keys()), help="初始海报模板")
    parser.add_argument("--palette", choices=sorted(palette.ALL_PALETTES.keys()), help="初始内置策展色板")
    parser.add_argument("--spec", type=Path, help="可选初始 poster_spec.json 路径")
    parser.add_argument("--theme", type=Path, help="可选外部 theme.json 路径")
    parser.add_argument("--reference-image", type=Path, help="可选参考图路径（自动提取初始配色）")
    parser.add_argument("--title", default="yf-design 海报可视化调参工作台", help="工作台标题")
    args = parser.parse_args(argv)

    spec: dict[str, Any] = {}
    if args.spec is not None:
        spec = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        if not isinstance(spec, dict):
            raise ValueError("--spec JSON 须为对象。")

    init_theme = None
    if args.theme is not None:
        init_theme, _, _ = poster_factory.resolve_poster_theme(
            font_style=spec.get("font_style"),
            theme_path=args.theme,
        )

    res = build_poster_studio(
        args.out,
        initial_spec=spec,
        initial_template=args.template,
        initial_palette=args.palette,
        initial_theme=init_theme,
        reference_image=args.reference_image,
        title=args.title,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
