"""ui_kit 展示与企业交互套件：Design System 文档站、6 状态交互矩阵与 Storybook-lite 演练场。"""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _common import configure_utf8_stdio, read_json, write_json
import palette
from ._core import (
    MONO_FONT_STACK,
    RADIUS_SCALE,
    SPACING_SCALE,
    TYPE_SCALE,
    _THEME_TOGGLE_JS,
    _css_lines,
    _resolve_dual_theme,
    _shared_base_css,
    export_design_tokens,
)

def _build_dual_contrast_matrix(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """逐项实算浅/深双模式的 WCAG 2.1 与 APCA Lc 对比度矩阵（绝不编造数字）。"""
    pairs = (
        ("主文字 / 主画布", "--fg", "--bg", 60.0),
        ("主文字 / 一级卡片", "--fg", "--surface", 60.0),
        ("次级正文 / 主画布", "--fg-sec", "--bg", 60.0),
        ("辅助说明 / 主画布", "--fg-muted", "--bg", 45.0),
        ("品牌强调 / 主画布", "--accent", "--bg", 45.0),
        ("主按钮前景 / 底色", "--accent-btn-fg", "--accent-btn-bg", 45.0),
        ("通过徽章 / 底色", "--pass-fg", "--pass-bg", 45.0),
        ("预警徽章 / 底色", "--warn-fg", "--warn-bg", 45.0),
        ("错误徽章 / 底色", "--fail-fg", "--fail-bg", 45.0),
    )
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    rows: list[dict[str, Any]] = []
    for label, fg_k, bg_k, min_lc in pairs:
        l_wcag = palette.check_wcag_contrast(lv[fg_k], lv[bg_k])
        l_apca = palette.check_apca_contrast(lv[fg_k], lv[bg_k], min_lc=min_lc)
        d_wcag = palette.check_wcag_contrast(dv[fg_k], dv[bg_k])
        d_apca = palette.check_apca_contrast(dv[fg_k], dv[bg_k], min_lc=min_lc)
        rows.append({
            "label": label,
            "fg_var": fg_k,
            "bg_var": bg_k,
            "light": {
                "fg": lv[fg_k],
                "bg": lv[bg_k],
                "wcag_ratio": l_wcag["ratio"],
                "wcag_pass": l_wcag["pass"],
                "apca_lc": l_apca["lc"],
                "apca_ok": l_apca["ok"],
            },
            "dark": {
                "fg": dv[fg_k],
                "bg": dv[bg_k],
                "wcag_ratio": d_wcag["ratio"],
                "wcag_pass": d_wcag["pass"],
                "apca_lc": d_apca["lc"],
                "apca_ok": d_apca["ok"],
            },
        })
    return rows


def _render_design_system_docs_html(
    bundle: dict[str, Any],
    brand_name: str,
    code_sources: dict[str, str],
    matrix_rows: list[dict[str, Any]],
    cvd_audit: dict[str, Any] | None = None,
) -> str:
    """渲染高定出版级单文件零 CDN 离线交互式 Design System 文档站（design-system-docs.html）。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    mark = html.escape(brand_name[:1] if brand_name else "清")

    if cvd_audit is None:
        cvd_colors = {
            "pass": palette.format_hex(bundle["light_vars"]["--pass-fg"]),
            "warn": palette.format_hex(bundle["light_vars"]["--warn-fg"]),
            "fail": palette.format_hex(bundle["light_vars"]["--fail-fg"]),
            "info": palette.format_hex(bundle["light_vars"]["--info-fg"]),
            "accent": palette.format_hex(bundle["light_pal"]["accent"]),
        }
        cvd_audit = palette.audit_palette_cvd(cvd_colors)

    # 构造零外链隐藏 SVG Brettel-Viénot 线性 sRGB 色觉缺陷滤镜定义
    svg_matrices = cvd_audit.get("svg_filter_matrices", {})
    cvd_filter_defs: list[str] = []
    for mode in palette.CVD_MODES:
        mat = svg_matrices.get(mode, [])
        values_str = " ".join(f"{float(v):.5f}" for v in mat)
        cvd_filter_defs.append(
            f'<filter id="yf-cvd-{mode}">'
            f'<feColorMatrix type="matrix" color-interpolation-filters="linearRGB" values="{values_str}"/>'
            "</filter>"
        )
    cvd_svg_defs_html = (
        '<svg aria-hidden="true" width="0" height="0" '
        'style="position:absolute;width:0;height:0;overflow:hidden">'
        f'<defs>{"".join(cvd_filter_defs)}</defs></svg>'
    )

    # 构造第 01 节色觉可分性实测对照卡（4 张等宽卡，实算模拟色值与 ΔE 读数）
    cvd_mode_meta = (
        ("protanopia", "红色盲", "Protanopia"),
        ("deuteranopia", "绿色盲", "Deuteranopia"),
        ("tritanopia", "蓝色盲", "Tritanopia"),
        ("achromatopsia", "全色盲", "Achromatopsia"),
    )
    cvd_role_labels = (
        ("pass", "通过"),
        ("warn", "警告"),
        ("fail", "错误"),
        ("accent", "主强调"),
    )
    cvd_cards_list: list[str] = []
    for mode_key, zh_name, en_name in cvd_mode_meta:
        m_info = cvd_audit["modes"][mode_key]
        sim_map = m_info["simulated"]
        displayed_hexes = [
            (role_key, role_zh, sim_map.get(role_key, cvd_audit["colors"].get(role_key, "#000000")))
            for role_key, role_zh in cvd_role_labels
        ]
        rg_de = palette.delta_e_lab(sim_map["pass"], sim_map["fail"])
        # 严格基于卡片展示的 4 组语义状态色计算最小 ΔE，确保展示色值与指标 100% 同源无矛盾
        pair_des = [
            palette.delta_e_lab(displayed_hexes[i][2], displayed_hexes[j][2])
            for i in range(len(displayed_hexes))
            for j in range(i + 1, len(displayed_hexes))
        ]
        min_de = min(pair_des) if pair_des else float(m_info["min_delta_e"])
        if mode_key == "achromatopsia":
            badge_cls, badge_txt = "badge-neutral", "灰度参考"
        elif min_de >= 10.0:
            badge_cls, badge_txt = "badge-pass", "可分 PASS"
        else:
            badge_cls, badge_txt = "badge-warn", "需复核"
        swatches_html = []
        for _, role_zh, sim_hex in displayed_hexes:
            swatches_html.append(
                '<div class="cvd-swatch-item">'
                f'<span class="cvd-swatch-bar" style="background:{html.escape(sim_hex)}" aria-hidden="true"></span>'
                f'<span class="cvd-swatch-role">{role_zh}</span>'
                f'<span class="cvd-swatch-hex num">{html.escape(sim_hex)}</span>'
                "</div>"
            )
        cvd_cards_list.append(
            f'<article class="cvd-card" data-cvd-mode="{mode_key}">'
            '<div class="cvd-card-head">'
            f'<div><strong class="cvd-card-title">{zh_name}</strong>'
            f'<span class="cvd-card-en">{en_name}</span></div>'
            f'<span class="badge {badge_cls}">{badge_txt}</span>'
            "</div>"
            f'<div class="cvd-swatch-list">{"".join(swatches_html)}</div>'
            '<div class="cvd-metrics num">'
            f'<span>红绿 ΔE <strong>{rg_de:.1f}</strong></span>'
            f'<span>最小 ΔE <strong>{min_de:.1f}</strong></span>'
            "</div>"
            "</article>"
        )
    cvd_cards_html = "".join(cvd_cards_list)

    def _swatch_cards(scale: dict[str, str], css_prefix: str) -> str:
        cards: list[str] = []
        for step, hx in scale.items():
            var_name = f"var(--{css_prefix}-{step})"
            cards.append(
                f'<button type="button" class="swatch-btn" data-copy="{html.escape(var_name)}" '
                f'aria-label="复制变量 {html.escape(var_name)} ({html.escape(hx)})">'
                f'<span class="swatch-chip" style="background:{html.escape(hx)}" aria-hidden="true"></span>'
                f'<span class="swatch-meta"><strong class="num">{html.escape(step)}</strong>'
                f'<span class="swatch-hex num">{html.escape(hx)}</span></span>'
                "</button>"
            )
        return "".join(cards)

    matrix_html_rows: list[str] = []
    for row in matrix_rows:
        li = row["light"]
        dk = row["dark"]
        l_status = "PASS" if (li["wcag_pass"] and li["apca_ok"]) else "CHECK"
        d_status = "PASS" if (dk["wcag_pass"] and dk["apca_ok"]) else "CHECK"
        l_cls = "badge-pass" if l_status == "PASS" else "badge-warn"
        d_cls = "badge-pass" if d_status == "PASS" else "badge-warn"
        matrix_html_rows.append(
            "<tr>"
            f'<td class="cell-nowrap"><strong>{html.escape(row["label"])}</strong>'
            f'<div class="meta-sub num">{html.escape(row["fg_var"])} / {html.escape(row["bg_var"])}</div></td>'
            f'<td class="num-cell"><span class="chip-dot" style="background:{li["fg"]}"></span>'
            f'{li["fg"]} / {li["bg"]}</td>'
            '<td class="contrast-metric-cell">'
            f'<div class="contrast-pair-top"><span class="num">WCAG {li["wcag_ratio"]:.2f}:1</span>'
            f'<span class="badge {l_cls}">{l_status}</span></div>'
            f'<div class="contrast-pair-sub num">APCA Lc {li["apca_lc"]:+.1f}</div>'
            "</td>"
            f'<td class="num-cell"><span class="chip-dot" style="background:{dk["fg"]}"></span>'
            f'{dk["fg"]} / {dk["bg"]}</td>'
            '<td class="contrast-metric-cell">'
            f'<div class="contrast-pair-top"><span class="num">WCAG {dk["wcag_ratio"]:.2f}:1</span>'
            f'<span class="badge {d_cls}">{d_status}</span></div>'
            f'<div class="contrast-pair-sub num">APCA Lc {dk["apca_lc"]:+.1f}</div>'
            "</td>"
            "</tr>"
        )

    type_font_map = {
        "4xl": "clamp(1.75rem, 6vw, 3.0625rem)",
        "3xl": "clamp(1.5rem, 5vw, 2.4375rem)",
        "2xl": "clamp(1.35rem, 4vw, 1.9375rem)",
        "xl": "clamp(1.2rem, 3.2vw, 1.5625rem)",
        "lg": "20px",
        "base": "16px",
        "sm": "15px",
        "xs": "14px",
    }
    type_rows = []
    for name, size_px, lh, desc in TYPE_SCALE:
        sample_copy = "出版级标题层级 Display" if name == "4xl" else f"{desc} — 1.25× 清晰字阶"
        sample_fs = type_font_map.get(name, size_px)
        type_rows.append(
            '<div class="type-row">'
            f'<div class="type-meta"><strong class="type-tag num">{html.escape(name)}</strong>'
            f'<span class="meta-sub num">{html.escape(size_px)} / {html.escape(lh)}</span></div>'
            f'<div class="type-sample" style="font-size:{sample_fs};line-height:{lh};">'
            f"{html.escape(sample_copy)}</div>"
            "</div>"
        )

    space_rows = []
    for name, val, desc in SPACING_SCALE:
        space_rows.append(
            '<div class="space-row">'
            f'<div class="space-label num"><strong>--space-{html.escape(name)}</strong> ({html.escape(val)})</div>'
            f'<div class="space-track"><span class="space-bar" style="width:{html.escape(val)}"></span></div>'
            f'<div class="meta-sub">{html.escape(desc)}</div>'
            "</div>"
        )

    radius_cards = "".join(
        '<div class="token-mini-card">'
        f'<div class="radius-preview" style="border-radius:{html.escape(val)}" aria-hidden="true"></div>'
        f'<strong class="num">--radius-{html.escape(name)}</strong>'
        f'<span class="meta-sub num">{html.escape(val)} · {html.escape(desc)}</span>'
        "</div>"
        for name, val, desc in RADIUS_SCALE
    )

    elev_specs = (
        ("sm", "var(--elevation-sm)", "轻量卡片边缘阴影"),
        ("md", "var(--elevation-md)", "悬浮面板与下拉层"),
        ("lg", "var(--elevation-lg)", "原生模态对话框顶层"),
    )
    elev_cards = "".join(
        '<div class="token-mini-card">'
        f'<div class="elev-preview elev-preview--{name}" style="box-shadow:{css_val}" aria-hidden="true"></div>'
        f'<strong class="num">--elevation-{name}</strong>'
        f'<span class="meta-sub">{desc}</span>'
        "</div>"
        for name, css_val, desc in elev_specs
    )

    code_tabs_spec = (
        ("css", "CSS", "tokens.css"),
        ("tailwind", "Tailwind v4", "tokens.tailwind.css"),
        ("scss", "SCSS", "tokens.scss"),
        ("figma", "Figma JSON", "figma-tokens.json"),
        ("swift", "SwiftUI", "DesignTokens.swift"),
        ("android", "Android XML", "colors.xml"),
    )
    code_tab_buttons: list[str] = []
    code_tab_panels: list[str] = []
    first_code_lines = 0
    for idx, (tid, label, fname) in enumerate(code_tabs_spec):
        sel = "true" if idx == 0 else "false"
        tabindex = "0" if idx == 0 else "-1"
        hidden_attr = "" if idx == 0 else " hidden"
        raw_code = code_sources.get(tid, "")
        line_count = len(raw_code.splitlines()) if raw_code else 0
        if idx == 0:
            first_code_lines = line_count
        code_tab_buttons.append(
            f'<button id="code-tab-{tid}" type="button" role="tab" class="doc-tab" '
            f'data-code-tab="{tid}" data-code-file="{html.escape(fname)}" data-code-lines="{line_count}" '
            f'aria-selected="{sel}" aria-controls="code-panel-{tid}" tabindex="{tabindex}">'
            f"{html.escape(label)}</button>"
        )
        code_tab_panels.append(
            f'<div id="code-panel-{tid}" role="tabpanel" aria-labelledby="code-tab-{tid}" '
            f'class="code-panel"{hidden_attr}>'
            f'<pre class="code-pre"><code id="code-src-{tid}">{html.escape(raw_code)}</code></pre>'
            "</div>"
        )

    hc_light_bg = "#FFFFFF"
    hc_light_surface_alt = palette.nudge_away_from_tailwind("#F4F3F0")
    hc_light_fg = "#000000"
    hc_light_muted = palette.nudge_away_from_tailwind("#1A1A1A")
    hc_light_soft = palette.nudge_away_from_tailwind("#F0EFEA")
    hc_light_pass_bg = palette.nudge_away_from_tailwind("#E6F4EA")
    hc_light_pass_fg = palette.nudge_away_from_tailwind("#06401B")
    hc_light_warn_bg = palette.nudge_away_from_tailwind("#FEF3D6")
    hc_light_warn_fg = palette.nudge_away_from_tailwind("#5C3400")
    hc_light_fail_bg = palette.nudge_away_from_tailwind("#FCE8E8")
    hc_light_fail_fg = palette.nudge_away_from_tailwind("#7A0909")
    hc_light_info_bg = palette.nudge_away_from_tailwind("#E6F0FA")
    hc_light_info_fg = palette.nudge_away_from_tailwind("#0A2E5C")

    hc_dark_bg = "#000000"
    hc_dark_surface = palette.nudge_away_from_tailwind("#0D0D0D")
    hc_dark_surface_alt = palette.nudge_away_from_tailwind("#1A1A1A")
    hc_dark_fg = "#FFFFFF"
    hc_dark_muted = palette.nudge_away_from_tailwind("#EBEBEB")
    hc_dark_soft = palette.nudge_away_from_tailwind("#1F1F1F")
    hc_dark_pass_bg = palette.nudge_away_from_tailwind("#082914")
    hc_dark_pass_fg = palette.nudge_away_from_tailwind("#A8F5C0")
    hc_dark_warn_bg = palette.nudge_away_from_tailwind("#2E1C00")
    hc_dark_warn_fg = palette.nudge_away_from_tailwind("#FFE082")
    hc_dark_fail_bg = palette.nudge_away_from_tailwind("#330808")
    hc_dark_fail_fg = palette.nudge_away_from_tailwind("#FFB3B3")
    hc_dark_info_bg = palette.nudge_away_from_tailwind("#081F3D")
    hc_dark_info_fg = palette.nudge_away_from_tailwind("#B3D9FF")

    docs_css = f"""
.container {{
  max-width: 1280px;
  padding: 0 24px;
}}
.topbar-inner {{
  max-width: 1280px;
  padding: 12px 24px;
}}
:root[data-contrast="high"] {{
  --bg: {hc_light_bg};
  --surface: {hc_light_bg};
  --surface-alt: {hc_light_surface_alt};
  --fg: {hc_light_fg};
  --fg-sec: {hc_light_fg};
  --fg-muted: {hc_light_muted};
  --border: {hc_light_fg};
  --border-strong: {hc_light_fg};
  --accent: {hc_light_fg};
  --accent-hover: {hc_light_muted};
  --accent-btn-bg: {hc_light_fg};
  --accent-btn-fg: {hc_light_bg};
  --accent-soft: {hc_light_soft};
  --accent-soft-fg: {hc_light_fg};
  --accent-border: {hc_light_fg};
  --pass-bg: {hc_light_pass_bg};
  --pass-fg: {hc_light_pass_fg};
  --warn-bg: {hc_light_warn_bg};
  --warn-fg: {hc_light_warn_fg};
  --fail-bg: {hc_light_fail_bg};
  --fail-fg: {hc_light_fail_fg};
  --info-bg: {hc_light_info_bg};
  --info-fg: {hc_light_info_fg};
  --focus-ring: {hc_light_fg};
}}
:root[data-theme="dark"][data-contrast="high"] {{
  --bg: {hc_dark_bg};
  --surface: {hc_dark_surface};
  --surface-alt: {hc_dark_surface_alt};
  --fg: {hc_dark_fg};
  --fg-sec: {hc_dark_fg};
  --fg-muted: {hc_dark_muted};
  --border: {hc_dark_fg};
  --border-strong: {hc_dark_fg};
  --accent: {hc_dark_fg};
  --accent-hover: {hc_dark_muted};
  --accent-btn-bg: {hc_dark_fg};
  --accent-btn-fg: {hc_dark_bg};
  --accent-soft: {hc_dark_soft};
  --accent-soft-fg: {hc_dark_fg};
  --accent-border: {hc_dark_fg};
  --pass-bg: {hc_dark_pass_bg};
  --pass-fg: {hc_dark_pass_fg};
  --warn-bg: {hc_dark_warn_bg};
  --warn-fg: {hc_dark_warn_fg};
  --fail-bg: {hc_dark_fail_bg};
  --fail-fg: {hc_dark_fail_fg};
  --info-bg: {hc_dark_info_bg};
  --info-fg: {hc_dark_info_fg};
  --focus-ring: {hc_dark_fg};
}}
:root[data-contrast="high"] .badge,
:root[data-contrast="high"] .doc-tab[aria-selected="true"],
:root[data-contrast="high"] .field-input,
:root[data-contrast="high"] .field-feedback,
:root[data-contrast="high"] .btn,
:root[data-contrast="high"] .cvd-select,
:root[data-contrast="high"] .yf-switch,
:root[data-contrast="high"] .brand-mark {{
  border: 1.5px solid var(--border-strong);
}}
.cvd-select {{
  min-height: 44px;
  min-width: 215px;
  max-width: 100%;
  padding: 8px 12px;
  background: var(--surface);
  color: var(--fg);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  cursor: pointer;
}}
:root[data-contrast="high"] .cvd-select {{
  background: var(--bg);
  color: var(--fg);
}}
.cvd-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
}}
.cvd-card {{
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  min-width: 0;
}}
.cvd-card-head {{
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}}
.cvd-card-title {{
  display: block;
  font-size: 1rem;
  color: var(--fg);
  line-height: 1.3;
}}
.cvd-card-en {{
  display: block;
  font-size: 0.8125rem;
  color: var(--fg-muted);
}}
.cvd-swatch-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}}
.cvd-swatch-item {{
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  min-width: 0;
}}
.cvd-swatch-bar {{
  display: block;
  width: 100%;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
}}
.cvd-swatch-role {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg);
}}
.cvd-swatch-hex {{
  font-size: 0.75rem;
  color: var(--fg-muted);
}}
.cvd-metrics {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.cvd-metrics strong {{
  color: var(--fg);
}}
.hero-docs {{
  padding: 40px 0 28px;
  border-bottom: 1px solid var(--border);
}}
.hero-docs h1 {{ font-size: clamp(1.75rem, 3.2vw, 2.5rem); }}
.ds-section {{ padding: 36px 0; border-bottom: 1px solid var(--border); }}
.ds-section[id] {{ scroll-margin-top: 88px; }}
.ds-section:last-of-type {{ border-bottom: none; }}
.section-head {{ margin-bottom: 20px; }}
.section-head h2 {{ font-size: clamp(1.375rem, 2.2vw, 1.875rem); }}
.table-wrap th,
.table-wrap td,
.table-wrap code {{
  white-space: nowrap;
  overflow-wrap: normal;
  word-break: normal;
}}
.docs-contrast-table th,
.docs-contrast-table td {{
  padding: 10px 12px;
  vertical-align: middle;
}}
.contrast-metric-cell {{
  text-align: right;
  font-variant-numeric: tabular-nums;
}}
.contrast-pair-top {{
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  white-space: nowrap;
}}
.contrast-pair-sub {{
  margin-top: 3px;
  font-size: 0.8125rem;
  color: var(--fg-sec);
  white-space: nowrap;
}}
.swatch-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 96px), 1fr));
  gap: 10px;
  margin-bottom: 24px;
}}
.swatch-btn {{
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: 44px;
  min-width: 44px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--fg);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
  transition: transform 0.15s ease, border-color 0.15s ease;
}}
.swatch-btn:hover {{ transform: translateY(-2px); border-color: var(--border-strong); }}
.swatch-chip {{
  display: block;
  width: 100%;
  height: 48px;
  border-bottom: 1px solid var(--border);
}}
:root[data-theme="dark"] .swatch-chip {{
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .swatch-chip {{
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16);
  }}
}}
.swatch-meta {{
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 6px 8px;
  font-size: 0.8125rem;
}}
.swatch-hex {{ color: var(--fg-muted); font-size: 0.8125rem; }}
.chip-dot {{
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 4px;
}}
.meta-sub {{ font-size: 0.875rem; color: var(--fg-muted); }}
.type-stack {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 28px; }}
.type-row {{
  display: grid;
  grid-template-columns: minmax(140px, 196px) minmax(0, 1fr);
  gap: 16px;
  align-items: baseline;
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.type-meta {{ display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }}
.type-tag {{
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg);
}}
.type-sample {{ font-family: var(--font-display); color: var(--fg); min-width: 0; }}
.space-stack {{ display: flex; flex-direction: column; gap: 10px; margin-bottom: 28px; }}
.space-row {{
  display: grid;
  grid-template-columns: minmax(140px, 190px) minmax(80px, 160px) minmax(0, 1fr);
  gap: 14px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.space-track {{ background: var(--surface-alt); border-radius: var(--radius-sm); padding: 4px; }}
.space-bar {{ display: block; height: 14px; border-radius: 4px; background: var(--accent-btn-bg); max-width: 100%; }}
.token-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
  gap: 14px;
  margin-bottom: 24px;
}}
.token-mini-card {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.radius-preview {{
  width: 56px;
  height: 36px;
  background: var(--accent-soft);
  border: 2px solid var(--accent);
}}
.elev-preview {{
  width: 100%;
  height: 44px;
  border-radius: var(--radius-md);
  background: var(--surface);
  border: 1px solid var(--border);
}}
:root[data-theme="dark"] .elev-preview--sm {{
  background: var(--surface);
  border-top-color: rgba(255, 255, 255, 0.14);
}}
:root[data-theme="dark"] .elev-preview--md {{
  background: var(--surface-alt);
  border-top-color: rgba(255, 255, 255, 0.22);
}}
:root[data-theme="dark"] .elev-preview--lg {{
  background: color-mix(in srgb, var(--surface-alt) 84%, var(--fg) 16%);
  border-top-color: rgba(255, 255, 255, 0.30);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .elev-preview--sm {{
    background: var(--surface);
    border-top-color: rgba(255, 255, 255, 0.14);
  }}
  :root:not([data-theme="light"]) .elev-preview--md {{
    background: var(--surface-alt);
    border-top-color: rgba(255, 255, 255, 0.22);
  }}
  :root:not([data-theme="light"]) .elev-preview--lg {{
    background: color-mix(in srgb, var(--surface-alt) 84%, var(--fg) 16%);
    border-top-color: rgba(255, 255, 255, 0.30);
  }}
}}
.playground-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  margin-bottom: 20px;
}}
.doc-card {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.doc-card-footer {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}}
.btn-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
.btn-sm {{ min-height: 36px; min-width: 36px; padding: 6px 12px; font-size: 0.875rem; }}
.btn-lg {{ min-height: 48px; padding: 12px 22px; font-size: 1rem; }}
.btn-danger {{ background: var(--fail-bg); color: var(--fail-fg); border-color: var(--fail-fg); }}
.field-label {{ display: block; font-size: 0.875rem; font-weight: 600; color: var(--fg); margin-bottom: 4px; }}
.field-input {{
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 1rem;
}}
.field-input[aria-invalid="true"] {{ border-color: var(--fail-fg); }}
.field-feedback {{
  font-size: 0.875rem;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  margin: 0;
}}
.field-feedback.is-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.field-feedback.is-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.switch-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.yf-switch {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  min-width: 44px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}}
.yf-switch-track {{
  position: relative;
  width: 44px;
  height: 24px;
  border-radius: 999px;
  background: var(--border-strong);
  flex: 0 0 auto;
}}
.yf-switch[aria-checked="true"] .yf-switch-track {{ background: var(--accent-btn-bg); }}
.yf-switch-thumb {{
  position: absolute;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--surface);
  transition: transform 0.16s ease;
}}
.yf-switch[aria-checked="true"] .yf-switch-thumb {{
  transform: translateX(20px);
  background: var(--accent-btn-fg);
}}
.doc-tablist {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 8px;
  margin-bottom: 14px;
}}
.doc-tab {{
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 14px;
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  background: transparent;
  color: var(--fg-sec);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.doc-tab:hover {{ background: var(--surface-alt); color: var(--fg); }}
.doc-tab[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg, var(--accent));
  border-color: var(--accent-border);
}}
.doc-tabpanel {{
  padding: 14px 16px;
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--fg);
}}
.code-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}}
.code-panel {{
  position: relative;
}}
.code-panel::after {{
  content: "";
  position: absolute;
  left: 1px;
  right: 12px;
  bottom: 1px;
  height: 26px;
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  background: linear-gradient(to bottom, transparent, var(--surface-alt));
  pointer-events: none;
}}
.code-pre {{
  margin: 0;
  padding: 16px 18px 26px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 13.5px;
  line-height: 22px;
  max-height: 414px;
  overflow: auto;
  scrollbar-gutter: stable;
  max-width: 100%;
  white-space: pre;
}}
.code-pre::-webkit-scrollbar {{
  width: 10px;
  height: 10px;
}}
.code-pre::-webkit-scrollbar-track {{
  background: var(--surface);
  border-radius: 0 var(--radius-md) var(--radius-md) 0;
}}
.code-pre::-webkit-scrollbar-thumb {{
  background: var(--border-strong);
  border-radius: 999px;
  border: 2px solid var(--surface);
}}
dialog.yf-dialog button:focus,
dialog.yf-dialog button:focus-visible,
#closeDocsDialog:focus,
#closeDocsDialog:focus-visible {{
  outline: 3px solid var(--focus-ring, var(--accent));
  outline-offset: 3px;
}}
.status-line {{
  font-size: 0.875rem;
  color: var(--fg-sec);
  min-height: 1.4em;
}}
@media (max-width: 960px) {{
  .cvd-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (max-width: 780px) {{
  .playground-grid {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 520px) {{
  .cvd-grid {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 680px) {{
  .topbar {{ position: static; }}
  .cvd-select {{ width: 100%; min-width: 0; }}
  .ds-section[id] {{ scroll-margin-top: 16px; }}
  .type-row, .space-row {{ grid-template-columns: 1fr; }}
  .table-wrap::before {{
    content: "← 左右滑动查看完整列 →";
    display: block;
    padding: 6px 12px;
    font-size: 0.8125rem;
    font-weight: 600;
    color: var(--fg-sec);
    background: var(--surface-alt);
    border-bottom: 1px solid var(--border);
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
"""

    docs_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var root = document.documentElement;
  var statusEl = document.getElementById('codeCopyStatus');
  var copyBtnTimer = null;
  function announce(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  var hcBtn = document.getElementById('yfContrastToggle');
  if (hcBtn) {
    hcBtn.addEventListener('click', function () {
      var next = root.getAttribute('data-contrast') !== 'high';
      if (next) {
        root.setAttribute('data-contrast', 'high');
      } else {
        root.removeAttribute('data-contrast');
      }
      hcBtn.setAttribute('aria-pressed', next ? 'true' : 'false');
      hcBtn.textContent = next ? '退出高对比' : '高对比';
      announce(next ? '已切换至高对比度模式' : '已恢复标准对比度模式');
    });
  }

  // 实时 Brettel-Viénot 色觉缺陷仿真：仅施加于 <main> 与 <footer class="site-footer">，保护顶栏吸顶与模态框定位
  var cvdSelect = document.getElementById('yfCvdSelect');
  var mainEl = document.querySelector('main');
  var footerEl = document.querySelector('footer.site-footer');
  var cvdLabels = {
    normal: '正常视觉',
    protanopia: '红色盲 Protanopia',
    deuteranopia: '绿色盲 Deuteranopia',
    tritanopia: '蓝色盲 Tritanopia',
    achromatopsia: '全色盲 Achromatopsia'
  };
  if (cvdSelect) {
    function applyCvdMode(mode) {
      var valid = (mode === 'protanopia' || mode === 'deuteranopia' || mode === 'tritanopia' || mode === 'achromatopsia')
        ? mode
        : 'normal';
      root.dataset.cvd = valid;
      var filterVal = valid === 'normal' ? 'none' : 'url(#yf-cvd-' + valid + ')';
      if (mainEl) mainEl.style.filter = filterVal;
      if (footerEl) footerEl.style.filter = filterVal;
      announce('已切换色觉仿真模式：' + (cvdLabels[valid] || valid));
    }
    root.dataset.cvd = cvdSelect.value || 'normal';
    cvdSelect.addEventListener('change', function () {
      applyCvdMode(cvdSelect.value);
    });
  }

  document.querySelectorAll('.swatch-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var val = btn.getAttribute('data-copy') || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).catch(function () {});
      }
      announce('已复制变量 ' + val);
    });
  });

  var valInput = document.getElementById('docsLiveInput');
  var valMsg = document.getElementById('docsLiveFeedback');
  if (valInput && valMsg) {
    function validateInput() {
      var v = (valInput.value || '').trim();
      var ok = /^v\\d+\\.\\d+\\.\\d+$/.test(v);
      valInput.setAttribute('aria-invalid', ok ? 'false' : 'true');
      valMsg.className = 'field-feedback ' + (ok ? 'is-pass' : 'is-fail');
      valMsg.textContent = ok
        ? '校验通过：语义化版本号格式合法。'
        : '格式提示：请填写三段语义化版本号（例如 v5.9.0）。';
    }
    valInput.addEventListener('input', validateInput);
    validateInput();
  }

  var sw = document.getElementById('docsPlaygroundSwitch');
  if (sw) {
    function toggleSw() {
      var next = sw.getAttribute('aria-checked') !== 'true';
      sw.setAttribute('aria-checked', next ? 'true' : 'false');
      var txt = sw.querySelector('.yf-switch-text');
      if (txt) txt.textContent = next ? '已开启' : '已关闭';
      announce(next ? '已开启 APCA 感知对比度门禁' : '已关闭 APCA 感知对比度门禁');
    }
    sw.addEventListener('click', toggleSw);
    sw.addEventListener('keydown', function (ev) {
      if (ev.key === ' ' || ev.key === 'Enter') {
        ev.preventDefault();
        toggleSw();
      }
    });
  }

  function wireTablist(listEl, onSelect) {
    if (!listEl) return;
    var tabs = Array.prototype.slice.call(listEl.querySelectorAll('[role="tab"]'));
    function activate(idx, shouldFocus) {
      tabs.forEach(function (t, i) {
        var sel = i === idx;
        t.setAttribute('aria-selected', sel ? 'true' : 'false');
        t.tabIndex = sel ? 0 : -1;
        var pid = t.getAttribute('aria-controls');
        var panel = pid ? document.getElementById(pid) : null;
        if (panel) panel.hidden = !sel;
      });
      if (shouldFocus && tabs[idx]) tabs[idx].focus();
      if (onSelect && tabs[idx]) onSelect(tabs[idx]);
    }
    tabs.forEach(function (tab, idx) {
      tab.addEventListener('click', function () { activate(idx, false); });
      tab.addEventListener('keydown', function (ev) {
        if (ev.key === 'ArrowRight') { ev.preventDefault(); activate((idx + 1) % tabs.length, true); }
        else if (ev.key === 'ArrowLeft') { ev.preventDefault(); activate((idx - 1 + tabs.length) % tabs.length, true); }
        else if (ev.key === 'Home') { ev.preventDefault(); activate(0, true); }
        else if (ev.key === 'End') { ev.preventDefault(); activate(tabs.length - 1, true); }
      });
    });
  }

  wireTablist(document.getElementById('playgroundTablist'), null);

  var activeCodeTab = 'css';
  var activeFileLabel = document.getElementById('activeTokenFileLabel');
  var activeLineCount = document.getElementById('activeTokenLineCount');
  wireTablist(document.getElementById('codeTablist'), function (tab) {
    activeCodeTab = tab.getAttribute('data-code-tab') || 'css';
    if (activeFileLabel) {
      activeFileLabel.textContent = tab.getAttribute('data-code-file') || '';
    }
    if (activeLineCount) {
      var lines = tab.getAttribute('data-code-lines') || '0';
      activeLineCount.textContent = '共 ' + lines + ' 行 · 可滚动';
    }
  });

  var copyCodeBtn = document.getElementById('copyTokenCode');
  if (copyCodeBtn) {
    copyCodeBtn.addEventListener('click', function () {
      var codeEl = document.getElementById('code-src-' + activeCodeTab);
      var txt = codeEl ? codeEl.textContent || '' : '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).catch(function () {});
      }
      var fileName = activeFileLabel ? activeFileLabel.textContent : activeCodeTab;
      announce('已复制 ' + fileName + ' 完整源码（' + txt.length + ' 字符）');
      copyCodeBtn.textContent = '已复制';
      clearTimeout(copyBtnTimer);
      copyBtnTimer = setTimeout(function () { copyCodeBtn.textContent = '一键复制代码'; }, 1800);
    });
  }

  var openBtn = document.getElementById('openDocsDialog');
  var closeBtn = document.getElementById('closeDocsDialog');
  var dlg = document.getElementById('docsDemoDialog');
  var lastTrigger = null;
  if (openBtn && dlg && typeof dlg.showModal === 'function') {
    openBtn.addEventListener('click', function () {
      lastTrigger = document.activeElement;
      document.querySelectorAll('.toast.show').forEach(function (el) { el.classList.remove('show'); });
      dlg.showModal();
      if (closeBtn && typeof closeBtn.focus === 'function') closeBtn.focus();
    });
  }
  if (closeBtn && dlg) {
    closeBtn.addEventListener('click', function () {
      dlg.close();
      if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
    });
  }
  if (dlg) {
    dlg.addEventListener('cancel', function () {
      setTimeout(function () {
        if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
      }, 0);
    });
  }
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 离线交互式 Design System 文档站</title>
<style>
{_shared_base_css(bundle)}
{docs_css}
</style>
</head>
<body>
{cvd_svg_defs_html}
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="文档站章节导航">
      <a class="nav-link" href="#colors">01 色板与对比度</a>
      <a class="nav-link" href="#scale">02 字阶与标尺</a>
      <a class="nav-link" href="#playground">03 组件演练场</a>
      <a class="nav-link" href="#tokens-code">04 多端令牌源码</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
      <button type="button" class="btn" id="yfContrastToggle" aria-pressed="false">高对比</button>
      <select id="yfCvdSelect" class="btn cvd-select" aria-label="色觉无障碍仿真模式">
        <option value="normal">正常视觉</option>
        <option value="protanopia">红色盲 Protanopia</option>
        <option value="deuteranopia">绿色盲 Deuteranopia</option>
        <option value="tritanopia">蓝色盲 Tritanopia</option>
        <option value="achromatopsia">全色盲 Achromatopsia</option>
      </select>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="hero-docs">
    <span class="eyebrow">Style Dictionary · OKLCH · WCAG 2.1 + APCA Lc</span>
    <h1>{esc_brand} 离线交互式设计系统文档站</h1>
    <p>基于 OKLCH 感知均匀色域构建，来源色板 <strong>{esc_source}</strong>。内置浅色、深色与高对比度三态实时预览、WCAG 2.1 与 WCAG 3.0 APCA 双标准实算矩阵，以及 6 端生产令牌一键复制中心。</p>
  </section>

  <section id="colors" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">01 Color System &amp; Dual Contrast</span>
      <h2>OKLCH 品牌色板与 WCAG 2.1 + APCA 对比度矩阵</h2>
      <p>点击任意色卡即可复制对应 CSS 变量名。下表所有 WCAG 比值与 APCA Lc 感知对比度均由色板引擎实时计算。</p>
    </div>
    <h3>品牌主色阶 (Accent 50–950)</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["accent_scale"], "accent")}</div>
    <h3>品牌微染中性灰 (Neutral 50–950)</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["neutral_scale"], "neutral")}</div>
    <h3>浅/深双模式 WCAG 2.1 + APCA Lc 实算矩阵</h3>
    <div class="table-wrap">
      <table class="table-wide docs-contrast-table">
        <thead>
          <tr>
            <th>语义角色</th>
            <th class="num-cell">浅色前景 / 背景</th>
            <th class="num-cell">浅色 WCAG + APCA</th>
            <th class="num-cell">深色前景 / 背景</th>
            <th class="num-cell">深色 WCAG + APCA</th>
          </tr>
        </thead>
        <tbody>
          {"".join(matrix_html_rows)}
        </tbody>
      </table>
    </div>
    <h3 style="margin-top:24px;">色觉缺陷（Brettel-Viénot CVD）语义色可分性实测</h3>
    <p class="meta-sub" style="margin-bottom:8px;">以下 4 组语义状态色与 CIE L*a*b* 色差 ΔE 均由 Brettel-Viénot 线性锥体模型实时演算，顶栏下拉框可即时切换全页仿真。</p>
    <div class="cvd-grid">{cvd_cards_html}</div>
  </section>

  <section id="scale" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">02 Typography, Spacing, Radius &amp; Elevation</span>
      <h2>1.25× 排印字阶、8px 间距标尺与层级规范</h2>
      <p>大三度比例尺保障信息层次清晰，正文锁定 16px 下限并全量启用等宽数字。</p>
    </div>
    <div class="type-stack">{"".join(type_rows)}</div>
    <h3>8px 间距标尺</h3>
    <div class="space-stack">{"".join(space_rows)}</div>
    <h3>圆角规范</h3>
    <div class="token-grid">{radius_cards}</div>
    <h3>阴影与抬升层次</h3>
    <div class="token-grid">{elev_cards}</div>
  </section>

  <section id="playground" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">03 Interactive Playground</span>
      <h2>交互组件演练场</h2>
      <p>覆盖按钮尺寸梯队、实时表单校验、无障碍开关、键盘漫游选项卡、原生模态框与响应式数据表。</p>
    </div>
    <div class="playground-grid">
      <article class="card doc-card">
        <div>
          <h3>按钮尺寸梯队与状态</h3>
          <p>支持 sm / md / lg 尺寸与主要、次级、幽灵、危险及禁用态。</p>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm">紧凑 sm</button>
          <button type="button" class="btn btn-primary">标准 md</button>
          <button type="button" class="btn btn-primary btn-lg">大号 lg</button>
        </div>
        <div class="btn-row">
          <button type="button" class="btn" id="openDocsDialog">打开模态框</button>
          <button type="button" class="btn btn-ghost">幽灵按钮</button>
          <button type="button" class="btn btn-danger">危险操作</button>
          <button type="button" class="btn" disabled>禁用状态</button>
        </div>
        <div class="doc-card-footer">
          <span class="badge badge-pass">热区 ≥ 36px</span>
          <span class="badge badge-info">原生 &lt;dialog&gt;</span>
        </div>
      </article>

      <article class="card doc-card">
        <div>
          <h3>实时校验表单与无障碍 Switch</h3>
          <p>输入版本号可即时触发 aria-invalid 状态与无障碍提示联动。</p>
        </div>
        <div>
          <label class="field-label" for="docsLiveInput">发布版本号（SemVer）</label>
          <input id="docsLiveInput" class="field-input" type="text" value="v5.9.0" aria-describedby="docsLiveFeedback">
        </div>
        <p id="docsLiveFeedback" class="field-feedback is-pass" role="status">校验通过：语义化版本号格式合法。</p>
        <div class="switch-row">
          <span class="field-label" id="docsSwitchLabel" style="margin-bottom:0;">启用 APCA 感知对比度门禁</span>
          <button type="button" class="yf-switch" id="docsPlaygroundSwitch" role="switch" aria-checked="true" aria-labelledby="docsSwitchLabel">
            <span class="yf-switch-track" aria-hidden="true"><span class="yf-switch-thumb"></span></span>
            <span class="yf-switch-text">已开启</span>
          </button>
        </div>
        <div class="doc-card-footer">
          <span class="badge badge-pass">Space / Enter 切换</span>
          <span class="badge badge-neutral">aria-describedby</span>
        </div>
      </article>
    </div>

    <article class="card" style="margin-bottom:20px;">
      <h3>键盘漫游 Tabs 选项卡</h3>
      <div id="playgroundTablist" class="doc-tablist" role="tablist" aria-label="组件演练分页">
        <button id="pg-tab-1" type="button" role="tab" class="doc-tab" aria-selected="true" aria-controls="pg-panel-1" tabindex="0">色彩规范</button>
        <button id="pg-tab-2" type="button" role="tab" class="doc-tab" aria-selected="false" aria-controls="pg-panel-2" tabindex="-1">动效降级</button>
        <button id="pg-tab-3" type="button" role="tab" class="doc-tab" aria-selected="false" aria-controls="pg-panel-3" tabindex="-1">窄屏适配</button>
      </div>
      <div id="pg-panel-1" role="tabpanel" aria-labelledby="pg-tab-1" class="doc-tabpanel">
        所有语义前景色与背景色均同时满足 WCAG 2.1 与 APCA Lc 感知对比度门禁，并支持一键高对比度覆盖。
      </div>
      <div id="pg-panel-2" role="tabpanel" aria-labelledby="pg-tab-2" class="doc-tabpanel" hidden>
        全站内置 prefers-reduced-motion 媒体查询保护，尊重系统级减弱动效偏好设置。
      </div>
      <div id="pg-panel-3" role="tabpanel" aria-labelledby="pg-tab-3" class="doc-tabpanel" hidden>
        所有网格与数据表格均使用流式容器与横向滚动保护，在 320px 极窄视口下保持零横向溢出。
      </div>
    </article>

    <article class="card">
      <h3>响应式多端交付汇总表</h3>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>目标平台</th>
              <th>输出文件</th>
              <th class="num-cell">标准规范</th>
              <th class="num-cell">状态</th>
            </tr>
          </thead>
          <tbody>
            <tr><td>Web CSS</td><td class="cell-nowrap"><code>tokens.css</code></td><td class="num-cell">CSS Custom Properties</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Tailwind v4</td><td class="cell-nowrap"><code>tokens.tailwind.css</code></td><td class="num-cell">@theme OKLCH</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Sass / SCSS</td><td class="cell-nowrap"><code>tokens.scss</code></td><td class="num-cell">Maps + Mixin</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Figma</td><td class="cell-nowrap"><code>figma-tokens.json</code></td><td class="num-cell">Tokens Studio</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>iOS / macOS</td><td class="cell-nowrap"><code>DesignTokens.swift</code></td><td class="num-cell">SwiftUI Color</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Android</td><td class="cell-nowrap"><code>colors.xml</code></td><td class="num-cell">Android Resources</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
          </tbody>
        </table>
      </div>
    </article>
  </section>

  <section id="tokens-code" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">04 Multi-Platform Token Center</span>
      <h2>多端令牌代码浏览与一键复制中心</h2>
      <p>切换下方选项卡浏览 6 端真实落盘源码，点击右侧按钮一键复制完整内容。</p>
    </div>
    <article class="card">
      <div class="code-toolbar">
        <div id="codeTablist" class="doc-tablist" role="tablist" aria-label="多端令牌代码格式" style="margin-bottom:0;border-bottom:none;padding-bottom:0;">
          {"".join(code_tab_buttons)}
        </div>
        <div class="btn-row">
          <span id="activeTokenFileLabel" class="badge badge-neutral num">tokens.css</span>
          <span id="activeTokenLineCount" class="meta-sub num">共 {first_code_lines} 行 · 可滚动</span>
          <button type="button" class="btn btn-primary" id="copyTokenCode">一键复制代码</button>
        </div>
      </div>
      <div id="codeCopyStatus" class="status-line" role="status" aria-live="polite"></div>
      {"".join(code_tab_panels)}
    </article>
  </section>
</main>

<dialog id="docsDemoDialog" class="yf-dialog" aria-labelledby="docsDemoDialogTitle">
  <div class="dialog-head">
    <h3 id="docsDemoDialogTitle" style="margin:0;">设计系统模态框交互验证</h3>
    <button type="button" class="btn" id="closeDocsDialog">关闭</button>
  </div>
  <div class="dialog-body">
    <p>原生 &lt;dialog&gt; 通过 showModal() 挂载至顶层，支持 Esc 快捷键关闭并将焦点归还至触发按钮。</p>
  </div>
</dialog>

<footer class="site-footer">
  <div class="container">{esc_brand} · 单文件离线交互式 Design System 文档站（零 CDN · WCAG 2.1 + APCA 双标准达标）</div>
</footer>
<script>{docs_js}</script>
</body>
</html>
"""


def export_design_system_docs(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    font_style: str | None = None,
    brand_name: str = "清禾设计系统",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """导出全部多端令牌并渲染单文件离线交互式 Design System 文档站（design-system-docs.html）。"""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    ref_img = Path(reference_image) if reference_image is not None else None

    tokens_res = export_design_tokens(
        target_dir,
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        font_style=font_style,
        brand_name=brand_name,
        formats=("all",),
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        font_style=font_style,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    matrix_rows = _build_dual_contrast_matrix(bundle)
    if accent_hex is None and ref_img is None and seed_hex is None:
        cvd_audit = palette.audit_palette_cvd(palette_name)
    else:
        cvd_audit = palette.audit_palette_cvd(
            {
                "pass": palette.format_hex(bundle["light_vars"]["--pass-fg"]),
                "warn": palette.format_hex(bundle["light_vars"]["--warn-fg"]),
                "fail": palette.format_hex(bundle["light_vars"]["--fail-fg"]),
                "info": palette.format_hex(bundle["light_vars"]["--info-fg"]),
                "accent": palette.format_hex(bundle["light_pal"]["accent"]),
            }
        )
    code_sources = {
        "css": Path(tokens_res["files"]["tokens_css"]).read_text(encoding="utf-8"),
        "tailwind": Path(tokens_res["files"]["tailwind_css"]).read_text(encoding="utf-8"),
        "scss": Path(tokens_res["files"]["tokens_scss"]).read_text(encoding="utf-8"),
        "figma": Path(tokens_res["files"]["figma_tokens_json"]).read_text(encoding="utf-8"),
        "swift": Path(tokens_res["files"]["design_tokens_swift"]).read_text(encoding="utf-8"),
        "android": Path(tokens_res["files"]["android_colors_xml"]).read_text(encoding="utf-8"),
    }
    docs_html_path = target_dir / "design-system-docs.html"
    docs_html_path.write_text(
        _render_design_system_docs_html(bundle, brand_name, code_sources, matrix_rows, cvd_audit=cvd_audit),
        encoding="utf-8",
    )

    files = dict(tokens_res["files"])
    files["design_system_docs_html"] = str(docs_html_path)
    return {
        "ok": True,
        "palette": bundle["source"],
        "brand": brand_name,
        "out_dir": str(target_dir),
        "files": files,
        "wcag_checks": bundle["wcag_checks"],
        "contrast_matrix": matrix_rows,
        "cvd_audit": cvd_audit,
    }

def export_state_matrix(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
    brand_name: str = "Studio",
) -> dict[str, Any]:
    """Radix/shadcn 级企业 6 状态交互矩阵套件：离线双模式交互页 + React/Vue/Web Components 三端源码。"""
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    lv = dict(bundle["light_vars"])
    dv = dict(bundle["dark_vars"])
    fonts = bundle["fonts"]

    # 确保焦点环、禁用态、语义徽章在浅/深双模式下均严格通过 WCAG 2.2 与 APCA 门禁
    for mode_vars, is_dark in ((lv, False), (dv, True)):
        for bg_k in ("--bg", "--surface"):
            mode_vars["--focus-ring"] = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(mode_vars["--focus-ring"], mode_vars[bg_k], dark_bg=is_dark, min_ratio=3.6)
            )
        mode_vars["--fg-muted"] = palette.nudge_away_from_tailwind(
            palette.ensure_contrast(mode_vars["--fg-muted"], mode_vars["--surface-alt"], dark_bg=is_dark, min_ratio=4.8)
        )
        for fg_k, bg_k in (("--pass-fg", "--pass-bg"), ("--warn-fg", "--warn-bg"), ("--fail-fg", "--fail-bg"), ("--info-fg", "--info-bg")):
            mode_vars[fg_k] = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(mode_vars[fg_k], mode_vars[bg_k], dark_bg=is_dark, min_ratio=4.8)
            )

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    safe_brand = html.escape(brand_name)

    def _vars_css_block(vmap: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in vmap.items())

    state_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_brand} — 企业级 6 状态交互矩阵套件</title>
  <style>
    :root {{
      color-scheme: light dark;
      --font-display: {fonts["display"]};
      --font-body: {fonts["sans"]};
      --font-mono: {MONO_FONT_STACK};
{_vars_css_block(lv, "      ")}
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) {{
{_vars_css_block(dv, "        ")}
      }}
    }}
    :root[data-theme="dark"] {{
{_vars_css_block(dv, "      ")}
    }}
    :root[data-theme="light"] {{
{_vars_css_block(lv, "      ")}
    }}

    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ font-size: 16px; scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: var(--font-body);
      font-size: 1rem;
      line-height: 1.55;
      background: var(--bg);
      color: var(--fg);
      overflow-wrap: anywhere;
    }}
    .skip-link {{
      position: fixed;
      left: 16px;
      top: -120px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 120px;
      min-height: 44px;
      padding: 10px 16px;
      z-index: 200;
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border: 2px solid var(--accent-btn-bg);
      border-radius: 8px;
      text-decoration: none;
      font-weight: 600;
    }}
    .skip-link:focus,
    .skip-link:focus-visible {{
      top: 16px;
      outline: 3px solid var(--focus-ring);
      outline-offset: 2px;
    }}

    .site-header {{
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }}
    .header-inner {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 16px 20px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .brand-mark {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-family: var(--font-display);
      font-size: 1.125rem;
      font-weight: 700;
      color: var(--fg);
    }}
    .brand-dot {{
      width: 12px;
      height: 12px;
      border-radius: 3px;
      background: var(--accent);
      display: inline-block;
      flex-shrink: 0;
    }}
    .header-nav {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .nav-link {{
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      padding: 6px 12px;
      border-radius: 8px;
      color: var(--fg);
      text-decoration: underline;
      text-underline-offset: 3px;
      font-size: 0.9375rem;
      font-weight: 500;
    }}
    .nav-link:hover {{ background: var(--surface-alt); }}

    main {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 32px 20px 56px;
      display: flex;
      flex-direction: column;
      gap: 40px;
    }}
    .hero {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-width: 100%;
    }}
    h1 {{
      margin: 0;
      font-family: var(--font-display);
      font-size: clamp(1.625rem, 1.25rem + 1.35vw, 2.25rem);
      line-height: 1.2;
      text-wrap: balance;
      word-break: keep-all;
      color: var(--fg);
    }}
    h2 {{
      margin: 0 0 12px;
      font-family: var(--font-display);
      font-size: clamp(1.25rem, 1.1rem + 0.6vw, 1.625rem);
      line-height: 1.25;
      color: var(--fg);
    }}
    h3 {{
      margin: 0 0 8px;
      font-size: 1.0625rem;
      line-height: 1.35;
      color: var(--fg);
    }}
    .lead {{
      margin: 0;
      max-width: 72ch;
      color: var(--fg-sec);
      font-size: 1rem;
    }}
    .section-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 24px;
    }}
    .section-desc {{
      margin: 0 0 18px;
      color: var(--fg-sec);
      font-size: 0.9375rem;
    }}

    /* 统一焦点环（WCAG 2.2 R21） */
    a:focus-visible,
    button:focus-visible,
    input:focus-visible,
    select:focus-visible,
    textarea:focus-visible,
    [role="switch"]:focus-visible,
    [tabindex]:focus-visible {{
      outline: 3px solid var(--focus-ring);
      outline-offset: 2px;
    }}

    /* 按钮体系（全量具备 ≥1.5px solid 显式边界以兼容 forced-colors: active） */
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      min-height: 40px;
      min-width: 40px;
      padding: 8px 16px;
      border-radius: 8px;
      font-family: var(--font-body);
      font-size: 0.9375rem;
      font-weight: 600;
      line-height: 1.25;
      cursor: pointer;
      transition: background-color 120ms ease, border-color 120ms ease, transform 80ms ease;
    }}
    .btn-primary {{
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border: 1.5px solid var(--accent-btn-bg);
    }}
    .btn-primary:hover,
    .btn-primary.is-hover {{
      filter: brightness(0.92);
      border-color: var(--fg);
    }}
    .btn-primary:active,
    .btn-primary.is-active {{
      transform: translateY(1px);
      border-color: var(--fg);
    }}
    .btn-secondary {{
      background: var(--surface);
      color: var(--fg);
      border: 1.5px solid var(--border-strong);
    }}
    .btn-secondary:hover,
    .btn-secondary.is-hover {{
      background: var(--surface-alt);
      border-color: var(--fg);
    }}
    .btn-secondary:active,
    .btn-secondary.is-active {{
      background: var(--accent-soft);
      color: var(--accent-soft-fg);
      border-color: var(--accent);
    }}
    .btn.is-focus-preview {{
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 5px var(--focus-ring);
    }}
    .btn.is-error {{
      background: var(--fail-bg);
      color: var(--fail-fg);
      border: 1.5px solid var(--fail-fg);
    }}
    .btn.is-disabled,
    .btn:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}

    /* 表单控件 */
    .ctrl-input,
    .ctrl-select {{
      width: 100%;
      min-width: 128px;
      min-height: 40px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
      font-family: var(--font-body);
      font-size: 0.9375rem;
    }}
    .ctrl-input.is-hover,
    .ctrl-select.is-hover {{
      border-color: var(--fg);
      background: var(--surface-alt);
    }}
    .ctrl-input.is-focus-preview,
    .ctrl-select.is-focus-preview {{
      border-color: var(--focus-ring);
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 4px var(--focus-ring);
    }}
    .ctrl-input.is-active,
    .ctrl-select.is-active {{
      border-color: var(--accent);
      background: var(--accent-soft);
      color: var(--accent-soft-fg);
    }}
    .ctrl-input.is-error,
    .ctrl-select.is-error,
    .ctrl-input[aria-invalid="true"] {{
      border-color: var(--fail-fg);
      background: var(--fail-bg);
      color: var(--fail-fg);
    }}
    .ctrl-input:disabled,
    .ctrl-select:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}

    /* 开关控件 */
    .switch-btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      min-height: 36px;
      min-width: 72px;
      padding: 4px 10px;
      border-radius: 999px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface-alt);
      color: var(--fg);
      font-size: 0.875rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .switch-btn[aria-checked="true"] {{
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border-color: var(--accent-btn-bg);
      flex-direction: row-reverse;
    }}
    .switch-btn.is-hover {{ border-color: var(--fg); }}
    .switch-btn.is-focus-preview {{
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 5px var(--focus-ring);
    }}
    .switch-btn.is-error {{
      background: var(--fail-bg);
      color: var(--fail-fg);
      border-color: var(--fail-fg);
    }}
    .switch-btn:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}
    .switch-knob {{
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: currentColor;
      border: 2px solid currentColor;
      display: inline-block;
      flex-shrink: 0;
    }}

    /* 表格横向滚动防 320px / 200% 缩放溢出 */
    .table-scroll {{
      width: 100%;
      max-width: 100%;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      border: 1px solid var(--border);
      border-radius: 10px;
      background:
        linear-gradient(to right, var(--surface) 24%, transparent),
        linear-gradient(to left, var(--surface) 24%, transparent) 100% 0,
        radial-gradient(farthest-side at 0 50%, rgba(24, 28, 32, 0.14), transparent),
        radial-gradient(farthest-side at 100% 50%, rgba(24, 28, 32, 0.14), transparent) 100% 50%;
      background-repeat: no-repeat;
      background-size: 36px 100%, 36px 100%, 12px 100%, 12px 100%;
      background-attachment: local, local, scroll, scroll;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      min-width: 720px;
      background: transparent;
    }}
    table.matrix-table {{
      min-width: 980px;
    }}
    table.matrix-table th:first-child {{
      min-width: 112px;
      white-space: nowrap;
    }}
    th, td {{
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: middle;
      font-size: 0.9375rem;
    }}
    th {{
      background: var(--surface-alt);
      color: var(--fg);
      font-weight: 700;
    }}
    tbody tr:last-child td {{ border-bottom: 0; }}

    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 14px;
    }}
    .field-group {{
      display: flex;
      flex-direction: column;
      gap: 6px;
      min-width: 0;
      flex: 1 1 220px;
    }}
    .field-label {{
      font-size: 0.9375rem;
      font-weight: 600;
      color: var(--fg);
    }}
    .field-help {{
      font-size: 0.875rem;
      color: var(--fg-sec);
      margin: 0;
    }}
    .field-error {{
      font-size: 0.875rem;
      color: var(--fail-fg);
      font-weight: 600;
      margin: 0;
    }}
    .sort-btn {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      min-height: 36px;
      padding: 4px 10px;
      border-radius: 6px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
      font-weight: 700;
      font-size: 0.875rem;
      cursor: pointer;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.875rem;
      font-weight: 600;
      border: 1px solid currentColor;
      white-space: nowrap;
    }}
    .badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
    .badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
    .badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}

    .form-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 16px;
      margin-bottom: 16px;
    }}
    .action-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
    }}
    .toast-region {{
      margin-top: 16px;
      padding: 12px 16px;
      border-radius: 10px;
      border: 1.5px solid var(--info-fg);
      background: var(--info-bg);
      color: var(--info-fg);
      font-size: 0.9375rem;
      font-weight: 600;
    }}
    .toast-region[hidden] {{ display: none; }}

    dialog.yf-dialog {{
      max-width: min(520px, calc(100vw - 32px));
      width: 100%;
      padding: 24px;
      border-radius: 14px;
      border: 2px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
    }}
    dialog.yf-dialog::backdrop {{
      background: rgba(15, 18, 20, 0.56);
    }}
    .dialog-actions {{
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 10px;
      margin-top: 20px;
    }}

    footer {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 20px;
      border-top: 1px solid var(--border);
      color: var(--fg-sec);
      font-size: 0.875rem;
    }}

    @media (forced-colors: active) {{
      .btn, .ctrl-input, .ctrl-select, .switch-btn, .sort-btn, .badge {{
        border: 1.5px solid ButtonText;
      }}
      :focus-visible {{
        outline: 3px solid Highlight;
      }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">跳至主要内容</a>

  <header class="site-header">
    <div class="header-inner">
      <div class="brand-mark">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>{safe_brand}</span>
      </div>
      <nav class="header-nav" aria-label="主导航">
        <a class="nav-link" href="#sec-matrix">6 状态矩阵</a>
        <a class="nav-link" href="#sec-table">数据表格</a>
        <a class="nav-link" href="#sec-form">校验表单与弹窗</a>
        <button type="button" id="theme-toggle" class="btn btn-secondary" aria-pressed="false">切换深浅模式</button>
      </nav>
    </div>
  </header>

  <main id="main-content">
    <section class="hero" aria-label="套件概览">
      <h1>{safe_brand} 企业级 6 状态交互矩阵套件</h1>
      <p class="lead">基于 OKLCH 双模式令牌与 WCAG 2.2 焦点规范构建，覆盖 6 态交互矩阵、可排序筛选数据表、表单校验、实时 Toast 与无障碍模态框。</p>
    </section>

    <section id="sec-matrix" class="section-card">
      <h2>1. 六状态交互矩阵（Default / Hover / Focus-Visible / Active / Error / Disabled）</h2>
      <p class="section-desc">全部控件显式声明 1.5px 边框与高对比度焦点环，在浅色、深色及 Windows 强制高对比度（forced-colors: active）下均保持清晰边界。</p>
      <div class="table-scroll">
        <table class="matrix-table">
          <thead>
            <tr>
              <th scope="col">控件类型</th>
              <th scope="col">Default</th>
              <th scope="col">Hover</th>
              <th scope="col">Focus-Visible</th>
              <th scope="col">Active</th>
              <th scope="col">Error</th>
              <th scope="col">Disabled</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">主按钮</th>
              <td><button type="button" class="btn btn-primary">提交审核</button></td>
              <td><button type="button" class="btn btn-primary is-hover">悬停提交</button></td>
              <td><button type="button" class="btn btn-primary is-focus-preview">焦点提交</button></td>
              <td><button type="button" class="btn btn-primary is-active">按下提交</button></td>
              <td><button type="button" class="btn is-error">重试提交</button></td>
              <td><button type="button" class="btn is-disabled" disabled>已禁用</button></td>
            </tr>
            <tr>
              <th scope="row">次按钮</th>
              <td><button type="button" class="btn btn-secondary">导出清单</button></td>
              <td><button type="button" class="btn btn-secondary is-hover">悬停导出</button></td>
              <td><button type="button" class="btn btn-secondary is-focus-preview">焦点导出</button></td>
              <td><button type="button" class="btn btn-secondary is-active">按下导出</button></td>
              <td><button type="button" class="btn is-error">撤销异常</button></td>
              <td><button type="button" class="btn is-disabled" disabled>不可用</button></td>
            </tr>
            <tr>
              <th scope="row">文本输入框</th>
              <td><input type="text" class="ctrl-input" aria-label="默认文本输入框" value="令牌规范" /></td>
              <td><input type="text" class="ctrl-input is-hover" aria-label="悬停文本输入框" value="悬停态" /></td>
              <td><input type="text" class="ctrl-input is-focus-preview" aria-label="焦点文本输入框" value="聚焦态" /></td>
              <td><input type="text" class="ctrl-input is-active" aria-label="激活文本输入框" value="输入中" /></td>
              <td><input type="text" class="ctrl-input is-error" aria-label="错误文本输入框" aria-invalid="true" value="格式无效" /></td>
              <td><input type="text" class="ctrl-input" aria-label="禁用文本输入框" value="只读锁定" disabled /></td>
            </tr>
            <tr>
              <th scope="row">选择器</th>
              <td>
                <select class="ctrl-select" aria-label="默认选择器">
                  <option>OKLCH 浅色</option>
                  <option>OKLCH 深色</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-hover" aria-label="悬停选择器">
                  <option>悬停选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-focus-preview" aria-label="焦点选择器">
                  <option>聚焦选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-active" aria-label="激活选择器">
                  <option>展开选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-error" aria-label="错误选择器" aria-invalid="true">
                  <option>未匹配项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select" aria-label="禁用选择器" disabled>
                  <option>锁定选项</option>
                </select>
              </td>
            </tr>
            <tr>
              <th scope="row">开关控件</th>
              <td><button type="button" class="switch-btn" role="switch" aria-checked="false" aria-label="默认开关"><span class="switch-knob" aria-hidden="true"></span><span>关闭</span></button></td>
              <td><button type="button" class="switch-btn is-hover" role="switch" aria-checked="true" aria-label="悬停开关"><span class="switch-knob" aria-hidden="true"></span><span>开启</span></button></td>
              <td><button type="button" class="switch-btn is-focus-preview" role="switch" aria-checked="true" aria-label="焦点开关"><span class="switch-knob" aria-hidden="true"></span><span>聚焦</span></button></td>
              <td><button type="button" class="switch-btn is-active" role="switch" aria-checked="true" aria-label="激活开关"><span class="switch-knob" aria-hidden="true"></span><span>切换</span></button></td>
              <td><button type="button" class="switch-btn is-error" role="switch" aria-checked="false" aria-label="错误开关"><span class="switch-knob" aria-hidden="true"></span><span>异常</span></button></td>
              <td><button type="button" class="switch-btn" role="switch" aria-checked="false" aria-label="禁用开关" disabled><span class="switch-knob" aria-hidden="true"></span><span>禁用</span></button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="sec-table" class="section-card">
      <h2>2. 企业级无障碍数据表格（列排序 + 实时筛选 + 双通道状态徽章）</h2>
      <p class="section-desc">支持列标题键盘排序（aria-sort）、关键字即时筛选与图标加文字双通道状态编码，320px 窄屏自动容器内横向滚动。</p>
      <div class="toolbar">
        <div class="field-group">
          <label class="field-label" for="table-filter">按模块、负责人或状态筛选</label>
          <input id="table-filter" type="search" class="ctrl-input" placeholder="输入关键字，例如：林知行、通过、令牌" />
        </div>
        <p id="table-count" class="field-help" role="status" aria-live="polite">当前显示 4 条记录</p>
      </div>
      <div class="table-scroll">
        <table id="enterprise-table">
          <thead>
            <tr>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="0">模块名称 ↕</button></th>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="1">负责人 ↕</button></th>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="2">对比度分值 ↕</button></th>
              <th scope="col">门禁状态</th>
            </tr>
          </thead>
          <tbody id="enterprise-tbody">
            <tr data-score="98">
              <td>DTCG 多端编译器</td>
              <td>林知行</td>
              <td>98</td>
              <td><span class="badge badge-pass"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>通过</span></td>
            </tr>
            <tr data-score="84">
              <td>键盘焦点审计器</td>
              <td>周明远</td>
              <td>84</td>
              <td><span class="badge badge-warn"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 3v6M8 12.2v.6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>待复核</span></td>
            </tr>
            <tr data-score="94">
              <td>高对比度边框套件</td>
              <td>陈嘉禾</td>
              <td>94</td>
              <td><span class="badge badge-pass"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>通过</span></td>
            </tr>
            <tr data-score="62">
              <td>旧版弹层兼容层</td>
              <td>沈清源</td>
              <td>62</td>
              <td><span class="badge badge-fail"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>阻断</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="sec-form" class="section-card">
      <h2>3. 企业级校验表单、实时 Toast 与无障碍 Modal Dialog</h2>
      <p class="section-desc">完整绑定 label、aria-invalid 与 aria-describedby，支持表单校验反馈、role="status" 实时通知以及 ESC 关闭并返还焦点的原生对话框。</p>
      <form id="release-form" novalidate>
        <div class="form-grid">
          <div class="field-group">
            <label class="field-label" for="project-name">发布项目名称 <span aria-hidden="true">*</span></label>
            <input id="project-name" name="projectName" type="text" class="ctrl-input" required aria-invalid="false" aria-describedby="project-name-help project-name-err" placeholder="例如：星屿设计系统 v5.21" />
            <p id="project-name-help" class="field-help">必填，至少 2 个字符，提交时自动校验并播报反馈。</p>
            <p id="project-name-err" class="field-error" hidden>请填写至少 2 个字符的项目名称。</p>
          </div>
          <div class="field-group">
            <label class="field-label" for="owner-email">审阅通知邮箱 <span aria-hidden="true">*</span></label>
            <input id="owner-email" name="ownerEmail" type="email" class="ctrl-input" required aria-invalid="false" aria-describedby="owner-email-help owner-email-err" placeholder="design-ops@studio.example" />
            <p id="owner-email-help" class="field-help">必填，用于接收 WCAG 2.2 焦点与令牌变更通知。</p>
            <p id="owner-email-err" class="field-error" hidden>请输入有效的电子邮箱地址。</p>
          </div>
        </div>
        <div class="action-row">
          <button type="submit" class="btn btn-primary">校验并发布通知</button>
          <button type="button" id="open-dialog-btn" class="btn btn-secondary">打开审阅确认弹窗</button>
        </div>
      </form>
      <div id="live-toast" class="toast-region" role="status" aria-live="polite" hidden></div>
    </section>
  </main>

  <dialog id="review-dialog" class="yf-dialog" aria-labelledby="dialog-title" aria-describedby="dialog-desc">
    <h3 id="dialog-title">确认归档本次状态矩阵快照</h3>
    <p id="dialog-desc" class="field-help">归档后将锁定当前 OKLCH 浅/深令牌映射与 WCAG 2.2 焦点审计结果。按 ESC 或点击取消即可关闭并将焦点返还至触发按钮。</p>
    <div class="dialog-actions">
      <button type="button" id="dialog-cancel-btn" class="btn btn-secondary">取消</button>
      <button type="button" id="dialog-confirm-btn" class="btn btn-primary">确认归档</button>
    </div>
  </dialog>

  <footer>
    <p>{safe_brand} · OKLCH 双模式无障碍状态矩阵（WCAG 2.2 R01–R23 门禁内置）</p>
  </footer>

  <script>
    (function () {{
      const root = document.documentElement;
      const themeBtn = document.getElementById('theme-toggle');
      if (themeBtn) {{
        themeBtn.addEventListener('click', () => {{
          const isDark = root.getAttribute('data-theme') === 'dark';
          root.setAttribute('data-theme', isDark ? 'light' : 'dark');
          themeBtn.setAttribute('aria-pressed', String(!isDark));
        }});
      }}

      document.querySelectorAll('.switch-btn').forEach((sw) => {{
        if (sw.disabled) return;
        sw.addEventListener('click', () => {{
          const next = sw.getAttribute('aria-checked') !== 'true';
          sw.setAttribute('aria-checked', String(next));
          const spans = sw.querySelectorAll('span');
          if (spans.length > 1) spans[1].textContent = next ? '开启' : '关闭';
        }});
      }});

      const filterInput = document.getElementById('table-filter');
      const tbody = document.getElementById('enterprise-tbody');
      const countEl = document.getElementById('table-count');
      const updateCount = () => {{
        if (!tbody || !countEl) return;
        const visible = Array.from(tbody.querySelectorAll('tr')).filter((r) => !r.hidden).length;
        countEl.textContent = `当前显示 ${{visible}} 条记录`;
      }};
      if (filterInput && tbody) {{
        filterInput.addEventListener('input', () => {{
          const q = filterInput.value.trim().toLowerCase();
          Array.from(tbody.querySelectorAll('tr')).forEach((row) => {{
            row.hidden = q.length > 0 && !row.innerText.toLowerCase().includes(q);
          }});
          updateCount();
        }});
      }}

      document.querySelectorAll('.sort-btn').forEach((btn) => {{
        btn.addEventListener('click', () => {{
          const colIdx = parseInt(btn.getAttribute('data-col') || '0', 10);
          const th = btn.closest('th');
          if (!th || !tbody) return;
          const current = th.getAttribute('aria-sort') || 'none';
          const next = current === 'ascending' ? 'descending' : 'ascending';
          document.querySelectorAll('#enterprise-table th[aria-sort]').forEach((h) => h.setAttribute('aria-sort', 'none'));
          th.setAttribute('aria-sort', next);
          const rows = Array.from(tbody.querySelectorAll('tr'));
          rows.sort((a, b) => {{
            const av = (a.children[colIdx]?.innerText || '').trim();
            const bv = (b.children[colIdx]?.innerText || '').trim();
            const an = Number(av);
            const bn = Number(bv);
            const cmp = (!Number.isNaN(an) && !Number.isNaN(bn)) ? (an - bn) : av.localeCompare(bv, 'zh-CN');
            return next === 'ascending' ? cmp : -cmp;
          }});
          rows.forEach((r) => tbody.appendChild(r));
        }});
      }});

      const toast = document.getElementById('live-toast');
      const showToast = (msg) => {{
        if (!toast) return;
        toast.textContent = msg;
        toast.hidden = false;
      }};

      const form = document.getElementById('release-form');
      const nameInput = document.getElementById('project-name');
      const emailInput = document.getElementById('owner-email');
      const nameErr = document.getElementById('project-name-err');
      const emailErr = document.getElementById('owner-email-err');
      if (form && nameInput && emailInput && nameErr && emailErr) {{
        form.addEventListener('submit', (e) => {{
          e.preventDefault();
          const nameOk = nameInput.value.trim().length >= 2;
          const emailOk = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(emailInput.value.trim());
          nameInput.setAttribute('aria-invalid', String(!nameOk));
          nameErr.hidden = nameOk;
          emailInput.setAttribute('aria-invalid', String(!emailOk));
          emailErr.hidden = emailOk;
          if (nameOk && emailOk) {{
            showToast(`已通过校验：项目「${{nameInput.value.trim()}}」发布通知已排入队列。`);
          }} else {{
            showToast('表单存在校验未通过项，请根据提示修正后再提交。');
          }}
        }});
      }}

      const dialog = document.getElementById('review-dialog');
      const openBtn = document.getElementById('open-dialog-btn');
      const cancelBtn = document.getElementById('dialog-cancel-btn');
      const confirmBtn = document.getElementById('dialog-confirm-btn');
      let lastTrigger = null;
      const closeDialog = (confirmed) => {{
        if (!dialog) return;
        if (typeof dialog.close === 'function' && dialog.open) {{
          dialog.close();
        }} else {{
          dialog.removeAttribute('open');
        }}
        if (confirmed) showToast('状态矩阵快照已完成归档确认。');
        if (lastTrigger && typeof lastTrigger.focus === 'function') {{
          lastTrigger.focus();
        }}
      }};
      if (openBtn && dialog) {{
        openBtn.addEventListener('click', () => {{
          lastTrigger = openBtn;
          if (typeof dialog.showModal === 'function') {{
            dialog.showModal();
          }} else {{
            dialog.setAttribute('open', '');
          }}
        }});
        dialog.addEventListener('cancel', (e) => {{
          e.preventDefault();
          closeDialog(false);
        }});
      }}
      if (cancelBtn) cancelBtn.addEventListener('click', () => closeDialog(false));
      if (confirmBtn) confirmBtn.addEventListener('click', () => closeDialog(true));
    }})();
  </script>
</body>
</html>
"""

    tsx_code = f"""// Generated by yf-design export_state_matrix — {brand_name} (React + TypeScript)
import React, {{ useMemo, useRef, useState }} from 'react';

export type ControlVisualState = 'default' | 'hover' | 'focus-visible' | 'active' | 'error' | 'disabled';

export interface EnterpriseButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {{
  variant?: 'primary' | 'secondary';
  visualState?: ControlVisualState;
}}

export const EnterpriseButton: React.FC<EnterpriseButtonProps> = ({{
  variant = 'primary',
  visualState = 'default',
  disabled,
  className = '',
  children,
  ...rest
}}) => {{
  const isDisabled = Boolean(disabled || visualState === 'disabled');
  return (
    <button
      type={{rest.type ?? 'button'}}
      disabled={{isDisabled}}
      data-state={{visualState}}
      className={{`yf-btn yf-btn-${{variant}} ${{className}}`.trim()}}
      style={{{{
        minHeight: 40,
        padding: '8px 16px',
        borderRadius: 8,
        border: '1.5px solid var(--border-strong)',
        background: variant === 'primary' ? 'var(--accent-btn-bg)' : 'var(--surface)',
        color: variant === 'primary' ? 'var(--accent-btn-fg)' : 'var(--fg)',
        cursor: isDisabled ? 'not-allowed' : 'pointer',
      }}}}
      {{...rest}}
    >
      {{children}}
    </button>
  );
}};

export interface DataTableRow {{
  id: string;
  module: string;
  owner: string;
  score: number;
  status: 'pass' | 'warn' | 'fail';
}}

export const EnterpriseDataTable: React.FC<{{ rows: DataTableRow[] }}> = ({{ rows }}) => {{
  const [query, setQuery] = useState('');
  const [sortDir, setSortDir] = useState<'none' | 'ascending' | 'descending'>('none');

  const filtered = useMemo(() => {{
    const q = query.trim().toLowerCase();
    const list = q
      ? rows.filter((r) => `${{r.module}} ${{r.owner}} ${{r.status}}`.toLowerCase().includes(q))
      : rows.slice();
    if (sortDir === 'ascending') list.sort((a, b) => a.score - b.score);
    if (sortDir === 'descending') list.sort((a, b) => b.score - a.score);
    return list;
  }}, [rows, query, sortDir]);

  const toggleSort = () =>
    setSortDir((prev) => (prev === 'ascending' ? 'descending' : 'ascending'));

  return (
    <div>
      <label htmlFor="yf-tsx-filter">筛选记录</label>
      <input
        id="yf-tsx-filter"
        type="search"
        value={{query}}
        onChange={{(e) => setQuery(e.target.value)}}
      />
      <div style={{{{ overflowX: 'auto', width: '100%' }}}}>
        <table>
          <thead>
            <tr>
              <th scope="col">模块名称</th>
              <th scope="col">负责人</th>
              <th scope="col" aria-sort={{sortDir}}>
                <button type="button" onClick={{toggleSort}}>对比度分值</button>
              </th>
              <th scope="col">状态</th>
            </tr>
          </thead>
          <tbody>
            {{filtered.map((row) => (
              <tr key={{row.id}}>
                <td>{{row.module}}</td>
                <td>{{row.owner}}</td>
                <td>{{row.score}}</td>
                <td>{{row.status}}</td>
              </tr>
            ))}}
          </tbody>
        </table>
      </div>
    </div>
  );
}};

export const EnterpriseDialog: React.FC<{{
  title: string;
  description: string;
  triggerLabel?: string;
}}> = ({{ title, description, triggerLabel = '打开审阅弹窗' }}) => {{
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const [toast, setToast] = useState('');

  const closeDialog = (confirmed: boolean) => {{
    dialogRef.current?.close();
    if (confirmed) setToast('已完成归档确认');
    triggerRef.current?.focus();
  }};

  return (
    <div>
      <button ref={{triggerRef}} type="button" onClick={{() => dialogRef.current?.showModal()}}>
        {{triggerLabel}}
      </button>
      <dialog ref={{dialogRef}} aria-label={{title}}>
        <h3>{{title}}</h3>
        <p>{{description}}</p>
        <button type="button" onClick={{() => closeDialog(false)}}>取消</button>
        <button type="button" onClick={{() => closeDialog(true)}}>确认</button>
      </dialog>
      {{toast && <div role="status" aria-live="polite">{{toast}}</div>}}
    </div>
  );
}};
"""

    vue_code = f"""<!-- Generated by yf-design export_state_matrix — {brand_name} (Vue 3 SFC) -->
<script setup lang="ts">
import {{ computed, ref }} from 'vue';

export interface StateRow {{
  id: string;
  module: string;
  owner: string;
  score: number;
  status: 'pass' | 'warn' | 'fail';
}}

const props = defineProps<{{ rows: StateRow[] }}>();
const query = ref('');
const sortDir = ref<'none' | 'ascending' | 'descending'>('none');
const toastMessage = ref('');
const dialogRef = ref<HTMLDialogElement | null>(null);
const triggerRef = ref<HTMLButtonElement | null>(null);

const visibleRows = computed(() => {{
  const q = query.value.trim().toLowerCase();
  const list = q
    ? props.rows.filter((r) => `${{r.module}} ${{r.owner}} ${{r.status}}`.toLowerCase().includes(q))
    : [...props.rows];
  if (sortDir.value === 'ascending') list.sort((a, b) => a.score - b.score);
  if (sortDir.value === 'descending') list.sort((a, b) => b.score - a.score);
  return list;
}});

function toggleSort() {{
  sortDir.value = sortDir.value === 'ascending' ? 'descending' : 'ascending';
}}

function openDialog() {{
  dialogRef.value?.showModal();
}}

function closeDialog(confirmed: boolean) {{
  dialogRef.value?.close();
  if (confirmed) toastMessage.value = '状态矩阵快照已确认归档';
  triggerRef.value?.focus();
}}
</script>

<template>
  <section class="yf-vue-states">
    <label for="yf-vue-filter">筛选记录</label>
    <input id="yf-vue-filter" v-model="query" type="search" class="yf-input" />
    <div class="yf-table-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">模块名称</th>
            <th scope="col">负责人</th>
            <th scope="col" :aria-sort="sortDir">
              <button type="button" class="yf-btn" @click="toggleSort">对比度分值</button>
            </th>
            <th scope="col">状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in visibleRows" :key="row.id">
            <td>{{{{ row.module }}}}</td>
            <td>{{{{ row.owner }}}}</td>
            <td>{{{{ row.score }}}}</td>
            <td>{{{{ row.status }}}}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <button ref="triggerRef" type="button" class="yf-btn" @click="openDialog">打开审阅弹窗</button>
    <dialog ref="dialogRef" aria-label="确认归档">
      <h3>确认归档</h3>
      <button type="button" class="yf-btn" @click="closeDialog(false)">取消</button>
      <button type="button" class="yf-btn" @click="closeDialog(true)">确认</button>
    </dialog>
    <div v-if="toastMessage" role="status" aria-live="polite">{{{{ toastMessage }}}}</div>
  </section>
</template>

<style scoped>
.yf-table-scroll {{ width: 100%; overflow-x: auto; }}
.yf-btn, .yf-input {{
  min-height: 40px;
  border: 1.5px solid var(--border-strong);
  border-radius: 8px;
  padding: 8px 14px;
}}
.yf-btn:focus-visible, .yf-input:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
@media (forced-colors: active) {{
  .yf-btn, .yf-input {{ border: 1.5px solid ButtonText; }}
}}
</style>
"""

    wc_code = f"""// Generated by yf-design export_state_matrix — {brand_name} (Native Web Components Shadow DOM)
class YfStateButton extends HTMLElement {{
  constructor() {{
    super();
    const root = this.attachShadow({{ mode: 'open' }});
    const variant = this.getAttribute('variant') || 'primary';
    const disabled = this.hasAttribute('disabled');
    root.innerHTML = `
      <style>
        button {{
          min-height: 40px;
          padding: 8px 16px;
          border-radius: 8px;
          font-weight: 600;
          border: 1.5px solid var(--border-strong, currentColor);
          background: ${{variant === 'primary' ? 'var(--accent-btn-bg, #1f4e46)' : 'var(--surface, #fff)'}};
          color: ${{variant === 'primary' ? 'var(--accent-btn-fg, #fff)' : 'var(--fg, #141414)'}};
          cursor: ${{disabled ? 'not-allowed' : 'pointer'}};
        }}
        button:focus-visible {{
          outline: 3px solid var(--focus-ring, Highlight);
          outline-offset: 2px;
        }}
        @media (forced-colors: active) {{
          button {{ border: 1.5px solid ButtonText; }}
        }}
      </style>
      <button type="button" ${{disabled ? 'disabled' : ''}}><slot></slot></button>
    `;
  }}
}}

class YfStateDialog extends HTMLElement {{
  constructor() {{
    super();
    this.attachShadow({{ mode: 'open' }});
    this.shadowRoot.innerHTML = `
      <style>
        dialog {{
          border: 2px solid var(--border-strong, currentColor);
          border-radius: 12px;
          padding: 20px;
          background: var(--surface, #fff);
          color: var(--fg, #141414);
        }}
        button {{
          min-height: 36px;
          padding: 6px 14px;
          border: 1.5px solid var(--border-strong, currentColor);
          border-radius: 8px;
        }}
        button:focus-visible {{
          outline: 3px solid var(--focus-ring, Highlight);
          outline-offset: 2px;
        }}
      </style>
      <dialog><slot></slot><button type="button" part="close">关闭</button></dialog>
    `;
    const dlg = this.shadowRoot.querySelector('dialog');
    const closeBtn = this.shadowRoot.querySelector('button');
    if (closeBtn && dlg) {{
      closeBtn.addEventListener('click', () => dlg.close());
    }}
  }}
  open() {{
    const dlg = this.shadowRoot.querySelector('dialog');
    if (dlg && typeof dlg.showModal === 'function') dlg.showModal();
  }}
}}

if (typeof customElements !== 'undefined') {{
  if (!customElements.get('yf-state-button')) customElements.define('yf-state-button', YfStateButton);
  if (!customElements.get('yf-state-dialog')) customElements.define('yf-state-dialog', YfStateDialog);
}}
"""

    html_path = out_root / "state-matrix.html"
    tsx_path = out_root / "EnterpriseStates.tsx"
    vue_path = out_root / "EnterpriseStates.vue"
    wc_path = out_root / "yf-enterprise-states.js"
    manifest_path = out_root / "states_manifest.json"

    html_path.write_text(state_html, encoding="utf-8")
    tsx_path.write_text(tsx_code, encoding="utf-8")
    vue_path.write_text(vue_code, encoding="utf-8")
    wc_path.write_text(wc_code, encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "brand": brand_name,
        "palette": bundle["source"],
        "seed_hex": bundle.get("seed_hex"),
        "seed_scheme": bundle.get("seed_scheme"),
        "states": ["default", "hover", "focus-visible", "active", "error", "disabled"],
        "controls": ["primary-button", "secondary-button", "text-input", "select", "switch"],
        "components": ["DataTable", "ValidationForm", "Toast", "ModalDialog"],
        "wcag_checks": bundle["wcag_checks"],
        "files": {
            "html": str(html_path),
            "react_tsx": str(tsx_path),
            "vue_sfc": str(vue_path),
            "web_components": str(wc_path),
            "manifest": str(manifest_path),
        },
    }
    write_json(manifest_path, manifest)
    return manifest


PLAYGROUND_COMPONENTS: tuple[dict[str, str], ...] = (
    {"id": "button", "name": "按钮 Button", "desc": "主次操作、危险操作与加载态触发器", "default_label": "提交设计评审"},
    {"id": "badge", "name": "状态徽章 Badge", "desc": "语义状态标签与版本标记", "default_label": "WCAG AA 已通过"},
    {"id": "card", "name": "信息卡片 Card", "desc": "结构化内容容器与操作入口", "default_label": "OKLCH 语义令牌卡"},
    {"id": "input", "name": "表单输入框 Input", "desc": "带显式标签与实时提示的文本输入控件", "default_label": "设计系统项目名称"},
    {"id": "alert", "name": "反馈提示条 Alert", "desc": "可访问状态通告与告警横幅", "default_label": "双模式令牌校验完成"},
    {"id": "tabs", "name": "选项卡面板 Tabs", "desc": "WAI-ARIA 键盘可导航多视图切换器", "default_label": "设计规范总览"},
)


def _render_playground_html(bundle: dict[str, Any], brand_name: str) -> str:
    """生成零 CDN、双击即用的 Storybook-lite 离线交互式组件演练场 HTML。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    lv = dict(bundle["light_vars"])
    dv = dict(bundle["dark_vars"])
    fonts = bundle["fonts"]

    # 为 danger 变体计算双模式高对比按钮底色与前景色（避开 Tailwind 默认色）
    lv["--danger-bg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#A62B2B", lv["--surface"], dark_bg=False, min_ratio=4.6)
    )
    lv["--danger-fg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#FAF8F5", lv["--danger-bg"], dark_bg=True, min_ratio=5.2)
    )
    dv["--danger-bg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#D95B5B", dv["--surface"], dark_bg=True, min_ratio=4.6)
    )
    dv["--danger-fg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#161311", dv["--danger-bg"], dark_bg=False, min_ratio=5.2)
    )

    # 强制高对比（High-Contrast）主题令牌
    hc_vars = {
        "--bg": "#FFFFFF",
        "--surface": "#FFFFFF",
        "--surface-alt": "#F2F2F2",
        "--fg": "#0D0D0D",
        "--fg-sec": "#141414",
        "--fg-muted": "#262626",
        "--accent": "#0B3D91",
        "--accent-btn-bg": "#0B3D91",
        "--accent-btn-fg": "#FFFFFF",
        "--accent-soft": "#E8EFFA",
        "--accent-border": "#0B3D91",
        "--accent-soft-fg": "#0B3D91",
        "--border": "#1F1F1F",
        "--border-strong": "#000000",
        "--focus-ring": "#0B3D91",
        "--pass-bg": "#E6F4EA",
        "--pass-fg": "#0D5224",
        "--warn-bg": "#FEF3C7",
        "--warn-fg": "#6B3800",
        "--fail-bg": "#FCE8E6",
        "--fail-fg": "#8C1414",
        "--info-bg": "#E8EFFA",
        "--info-fg": "#0B3D91",
        "--danger-bg": "#8C1414",
        "--danger-fg": "#FFFFFF",
    }

    tree_buttons_html = "".join(
        f'<button type="button" class="pg-tree-btn" data-component="{c["id"]}" '
        f'aria-current="{"true" if idx == 0 else "false"}">'
        f'<span class="pg-tree-name">{html.escape(c["name"])}</span>'
        f'<span class="pg-tree-desc">{html.escape(c["desc"])}</span>'
        "</button>"
        for idx, c in enumerate(PLAYGROUND_COMPONENTS)
    )

    comp_meta_json = json.dumps(PLAYGROUND_COMPONENTS, ensure_ascii=False)
    theme_tokens_json = json.dumps({"light": lv, "dark": dv, "high-contrast": hc_vars}, ensure_ascii=False)

    css_text = f"""
:root {{
  color-scheme: light dark;
{_css_lines(lv)}
  --font-display: {fonts['display']};
  --font-body: {fonts['sans']};
  --font-mono: {MONO_FONT_STACK};
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]):not([data-theme="high-contrast"]) {{
    color-scheme: dark;
{_css_lines(dv, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_lines(dv)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_lines(lv)}
}}
:root[data-theme="high-contrast"] {{
  color-scheme: light;
{_css_lines(hc_vars)}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ font-size: 16px; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  line-height: 1.55;
  overflow-x: clip;
}}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.pg-header {{
  background: var(--surface);
  border-bottom: 1.5px solid var(--border);
}}
.pg-header-inner {{
  max-width: 1360px;
  margin: 0 auto;
  padding: 14px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.pg-brand {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  min-width: 0;
}}
.pg-brand h1 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(1.125rem, 2vw, 1.375rem);
  line-height: 1.25;
}}
.pg-pill {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border: 1px solid var(--accent-border);
  font-size: 0.8125rem;
  font-weight: 600;
}}
.pg-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.pg-btn-group {{
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}}
.pg-tool-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}}
.pg-tool-btn:hover {{ background: var(--surface-alt); }}
.pg-tool-btn[aria-pressed="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.pg-main {{
  max-width: 1360px;
  margin: 0 auto;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}}
.pg-workbench {{
  display: grid;
  grid-template-columns: minmax(210px, 240px) minmax(0, 1fr) minmax(240px, 280px);
  gap: 16px;
  align-items: start;
}}
.pg-panel {{
  background: var(--surface);
  border: 1.5px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  min-width: 0;
}}
.pg-panel h2 {{
  margin: 0 0 12px;
  font-family: var(--font-display);
  font-size: 1.0625rem;
  line-height: 1.3;
}}
.pg-panel h3 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: 0.9375rem;
  line-height: 1.35;
}}
.pg-tree-list {{
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.pg-tree-btn {{
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  text-align: left;
  cursor: pointer;
  font-family: var(--font-body);
}}
.pg-tree-btn:hover {{ background: var(--surface-alt); }}
.pg-tree-btn[aria-current="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent-border);
}}
.pg-tree-name {{ font-weight: 700; font-size: 0.9375rem; }}
.pg-tree-desc {{ font-size: 0.8125rem; color: var(--fg-sec); }}
.pg-tree-btn[aria-current="true"] .pg-tree-desc {{ color: var(--accent-soft-fg); }}
.pg-stage-meta {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.pg-stage-canvas {{
  width: 100%;
  min-height: 260px;
  padding: 20px 14px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border);
  background-color: var(--bg);
  background-image: radial-gradient(var(--border) 1px, transparent 1px);
  background-size: 16px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  overflow-x: auto;
}}
.pg-stage-frame {{
  width: 100%;
  max-width: min(100%, 1280px);
  padding: 20px 16px;
  border-radius: var(--radius-md);
  border: 1.5px dashed var(--border-strong);
  background: var(--surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-width: 0;
}}
.pg-stage-feedback {{
  font-size: 0.875rem;
  color: var(--fg-sec);
  min-height: 22px;
}}
.pg-controls-stack {{
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.pg-field label {{
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  margin-bottom: 5px;
  color: var(--fg);
}}
.pg-select, .pg-text-input {{
  width: 100%;
  min-height: 44px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
}}
.pg-check-row {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  padding: 4px 2px;
}}
.pg-check-row input[type="checkbox"] {{
  width: 24px;
  height: 24px;
  min-width: 24px;
  min-height: 24px;
  accent-color: var(--accent-btn-bg);
}}
.pg-check-row label {{
  margin: 0;
  font-size: 0.9375rem;
  font-weight: 500;
  cursor: pointer;
}}
.pg-inspector {{
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.85fr);
  gap: 16px;
  align-items: start;
}}
.pg-code-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}}
.pg-code-pre {{
  margin: 0;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.9375rem;
  font-weight: 500;
  line-height: 1.55;
  overflow-x: auto;
  max-width: 100%;
  white-space: pre;
}}
.pg-code-pre code {{
  font-family: var(--font-mono);
  font-size: inherit;
  font-weight: 500;
  color: var(--fg);
  background: transparent;
}}
:root[data-theme="high-contrast"] .pg-code-pre {{
  background: #FFFFFF;
  color: #000000;
  border: 2px solid #000000;
}}
:root[data-theme="high-contrast"] .pg-code-pre code {{
  color: #000000;
  font-weight: 600;
}}
.pg-a11y-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 130px), 1fr));
  gap: 10px;
  margin-bottom: 12px;
}}
.pg-metric-box {{
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}}
.pg-metric-lbl {{ font-size: 0.8125rem; color: var(--fg-muted); }}
.pg-metric-val {{
  font-size: 1.375rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  margin-top: 4px;
}}
.pg-badge-status {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 600;
  border: 1px solid transparent;
}}
.pg-badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.pg-badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
.pg-badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.pg-a11y-note {{
  margin: 8px 0 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
/* 预览舞台内 6 大组件统一样式 */
.yfc-r-sharp {{ border-radius: 2px; }}
.yfc-r-rounded {{ border-radius: 10px; }}
.yfc-r-pill {{ border-radius: 999px; }}
.yfc-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-family: var(--font-body);
  font-weight: 600;
  cursor: pointer;
  border: 1.5px solid var(--border-strong);
  min-width: 44px;
  min-height: 44px;
}}
.yfc-btn.yfc-sz-sm {{ padding: 8px 14px; font-size: 0.875rem; }}
.yfc-btn.yfc-sz-md {{ padding: 10px 20px; font-size: 0.9375rem; }}
.yfc-btn.yfc-sz-lg {{ padding: 12px 26px; font-size: 1.0625rem; }}
.yfc-v-primary {{ background: var(--accent-btn-bg); color: var(--accent-btn-fg); border-color: var(--accent-btn-bg); }}
.yfc-v-secondary {{ background: var(--surface-alt); color: var(--fg); border-color: var(--border-strong); }}
.yfc-v-outline {{ background: var(--surface); color: var(--accent); border-color: var(--accent); }}
.yfc-v-ghost {{ background: var(--surface); color: var(--fg); border-color: var(--border-strong); }}
.yfc-v-danger {{ background: var(--danger-bg); color: var(--danger-fg); border-color: var(--danger-bg); }}
.yfc-btn:disabled, .yfc-disabled {{ opacity: 0.72; cursor: not-allowed; }}
.yfc-badge {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  border: 1.5px solid var(--border-strong);
}}
.yfc-badge.yfc-sz-sm {{ padding: 3px 10px; font-size: 0.8125rem; }}
.yfc-badge.yfc-sz-md {{ padding: 5px 14px; font-size: 0.875rem; }}
.yfc-badge.yfc-sz-lg {{ padding: 7px 18px; font-size: 1rem; }}
.yfc-card {{
  width: 100%;
  max-width: 420px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
}}
.yfc-card.yfc-sz-sm {{ padding: 14px; font-size: 0.875rem; }}
.yfc-card.yfc-sz-md {{ padding: 18px; font-size: 0.9375rem; }}
.yfc-card.yfc-sz-lg {{ padding: 24px; font-size: 1rem; }}
.yfc-card-title {{ font-family: var(--font-display); font-weight: 700; font-size: 1.125rem; margin: 0 0 6px; }}
.yfc-card-body {{ margin: 0 0 12px; }}
.yfc-input-wrap {{
  width: 100%;
  max-width: 380px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.yfc-input-label {{ font-weight: 600; font-size: 0.9375rem; color: var(--fg); }}
.yfc-input {{
  width: 100%;
  min-height: 44px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
}}
.yfc-input.yfc-sz-sm {{ padding: 6px 10px; font-size: 0.875rem; }}
.yfc-input.yfc-sz-md {{ padding: 10px 14px; font-size: 0.9375rem; }}
.yfc-input.yfc-sz-lg {{ padding: 12px 16px; font-size: 1.0625rem; }}
.yfc-alert {{
  width: 100%;
  max-width: 480px;
  border: 1.5px solid var(--border-strong);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.yfc-alert.yfc-sz-sm {{ padding: 10px 12px; font-size: 0.875rem; }}
.yfc-alert.yfc-sz-md {{ padding: 14px 16px; font-size: 0.9375rem; }}
.yfc-alert.yfc-sz-lg {{ padding: 18px 20px; font-size: 1rem; }}
.yfc-tabs {{
  width: 100%;
  max-width: 480px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.yfc-tablist {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.yfc-tab-btn {{
  min-height: 44px;
  min-width: 44px;
  padding: 8px 14px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-body);
  font-weight: 600;
  cursor: pointer;
}}
.yfc-tab-btn[aria-selected="true"] {{
  font-weight: 700;
  border-width: 2px;
}}
.yfc-tab-btn.yfc-v-primary[aria-selected="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.yfc-tab-btn.yfc-v-secondary[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent-border);
}}
.yfc-tab-btn.yfc-v-outline[aria-selected="true"] {{
  background: var(--surface);
  color: var(--accent);
  border-color: var(--accent);
  box-shadow: inset 0 -3px 0 var(--accent);
}}
.yfc-tab-btn.yfc-v-ghost[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent);
}}
.yfc-tab-btn.yfc-v-danger[aria-selected="true"] {{
  background: var(--danger-bg);
  color: var(--danger-fg);
  border-color: var(--danger-bg);
}}
.yfc-tab-panel {{
  padding: 14px;
  border: 1.5px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
}}
.pg-footer {{
  border-top: 1px solid var(--border);
  padding: 18px;
  text-align: center;
  color: var(--fg-muted);
  font-size: 0.875rem;
}}
@media (max-width: 1080px) {{
  .pg-workbench {{ grid-template-columns: 1fr; }}
  .pg-inspector {{ grid-template-columns: 1fr; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }}
}}
@media (forced-colors: active) {{
  .pg-tool-btn, .pg-tree-btn, .pg-panel, .pg-select, .pg-text-input,
  .yfc-btn, .yfc-badge, .yfc-card, .yfc-input, .yfc-alert, .yfc-tab-btn, .yfc-tab-panel {{
    border: 1.5px solid CanvasText;
  }}
}}
"""

    js_text = f"""
(function () {{
  var COMPONENTS = {comp_meta_json};
  var THEME_TOKENS = {theme_tokens_json};
  var state = {{
    component: 'button',
    variant: 'primary',
    size: 'md',
    radius: 'rounded',
    disabled: false,
    loading: false,
    label: COMPONENTS[0].default_label,
    viewport: '1280',
    theme: 'light',
    dir: 'ltr',
    framework: 'react',
    activeTab: 0,
    clicks: 0
  }};

  var root = document.documentElement;
  var stageFrame = document.getElementById('pgStageFrame');
  var stageMount = document.getElementById('pgStageMount');
  var stageFeedback = document.getElementById('pgStageFeedback');
  var stageRuler = document.getElementById('pgStageRuler');
  var codeOut = document.getElementById('pgCodeOutput');
  var wcagRatioEl = document.getElementById('pgWcagRatio');
  var apcaLcEl = document.getElementById('pgApcaLc');
  var wcagBadgeEl = document.getElementById('pgWcagBadge');
  var a11yNoteEl = document.getElementById('pgA11yNote');

  var ctrlVariant = document.getElementById('ctrlVariant');
  var ctrlSize = document.getElementById('ctrlSize');
  var ctrlRadius = document.getElementById('ctrlRadius');
  var ctrlDisabled = document.getElementById('ctrlDisabled');
  var ctrlLoading = document.getElementById('ctrlLoading');
  var ctrlLabel = document.getElementById('ctrlLabel');

  function escHtml(s) {{
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }}

  function parseHex(hx) {{
    var s = String(hx || '#1D1916').replace('#', '').trim();
    if (s.length === 3) s = s[0]+s[0]+s[1]+s[1]+s[2]+s[2];
    return [parseInt(s.slice(0,2),16)||0, parseInt(s.slice(2,4),16)||0, parseInt(s.slice(4,6),16)||0];
  }}

  function relLum(rgb) {{
    var c = rgb.map(function (v) {{
      var n = v / 255;
      return n <= 0.03928 ? n / 12.92 : Math.pow((n + 0.055) / 1.055, 2.4);
    }});
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }}

  function wcagContrast(fgHex, bgHex) {{
    var l1 = relLum(parseHex(fgHex));
    var l2 = relLum(parseHex(bgHex));
    var hi = Math.max(l1, l2);
    var lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }}

  function apcaLc(fgHex, bgHex) {{
    function yVal(hx) {{
      var rgb = parseHex(hx);
      return 0.2126729 * Math.pow(rgb[0]/255, 2.4) + 0.7151522 * Math.pow(rgb[1]/255, 2.4) + 0.0721750 * Math.pow(rgb[2]/255, 2.4);
    }}
    var yTxt = yVal(fgHex);
    var yBg = yVal(bgHex);
    if (yBg > yTxt) {{
      var sapc = (Math.pow(yBg, 0.56) - Math.pow(yTxt, 0.57)) * 1.14;
      return Math.round((sapc < 0.1 ? 0 : sapc - 0.027) * 100);
    }}
    var sapcRev = (Math.pow(yBg, 0.65) - Math.pow(yTxt, 0.62)) * 1.14;
    return Math.round((Math.abs(sapcRev) < 0.1 ? 0 : sapcRev + 0.027) * 100);
  }}

  function activeColorPair() {{
    var mode = root.getAttribute('data-theme');
    if (!mode || !THEME_TOKENS[mode]) {{
      mode = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }}
    var tok = THEME_TOKENS[mode] || THEME_TOKENS.light;
    if (state.variant === 'primary') return [tok['--accent-btn-fg'], tok['--accent-btn-bg']];
    if (state.variant === 'danger') return [tok['--danger-fg'], tok['--danger-bg']];
    if (state.variant === 'outline') return [tok['--accent'], tok['--surface']];
    if (state.variant === 'secondary') return [tok['--fg'], tok['--surface-alt']];
    return [tok['--fg'], tok['--surface']];
  }}

  function buildCodeSnippet() {{
    var lbl = state.label || '操作标签';
    var disAttr = state.disabled ? ' disabled' : '';
    var loadAttr = state.loading ? ' loading' : '';
    var dirAttr = state.dir === 'rtl' ? ' dir="rtl"' : '';
    var cls = 'yfc-' + state.component + ' yfc-v-' + state.variant + ' yfc-sz-' + state.size + ' yfc-r-' + state.radius;

    if (state.framework === 'react') {{
      var compName = 'Yf' + state.component.charAt(0).toUpperCase() + state.component.slice(1);
      return '<' + compName + '\\n'
        + '  variant="' + state.variant + '"\\n'
        + '  size="' + state.size + '"\\n'
        + '  radius="' + state.radius + '"\\n'
        + (state.disabled ? '  disabled\\n' : '')
        + (state.loading ? '  loading\\n' : '')
        + (state.dir === 'rtl' ? '  dir="rtl"\\n' : '')
        + '>\\n  ' + lbl + '\\n</' + compName + '>';
    }}
    if (state.framework === 'vue') {{
      var tag = 'Yf' + state.component.charAt(0).toUpperCase() + state.component.slice(1);
      return '<template>\\n  <' + tag
        + ' variant="' + state.variant + '"'
        + ' size="' + state.size + '"'
        + ' radius="' + state.radius + '"'
        + (state.disabled ? ' :disabled="true"' : '')
        + (state.loading ? ' :loading="true"' : '')
        + dirAttr
        + '>\\n    ' + lbl + '\\n  </' + tag + '>\\n</template>';
    }}
    if (state.component === 'input') {{
      return '<label for="field-main">' + escHtml(lbl) + '</label>\\n<input id="field-main" class="' + cls + '" type="text"' + disAttr + dirAttr + ' />';
    }}
    if (state.component === 'alert') {{
      return '<div role="status" class="' + cls + '"' + dirAttr + '>' + escHtml(lbl) + '</div>';
    }}
    if (state.component === 'tabs') {{
      return '<div role="tablist" class="' + cls + '"' + dirAttr + '>\\n  <button role="tab" aria-selected="true">' + escHtml(lbl) + '</button>\\n</div>';
    }}
    return '<button type="button" class="' + cls + '"' + disAttr + loadAttr + dirAttr + '>' + escHtml(lbl) + '</button>';
  }}

  function renderStage() {{
    var lbl = escHtml(state.label || '操作标签');
    var vCls = 'yfc-v-' + state.variant;
    var sCls = 'yfc-sz-' + state.size;
    var rCls = 'yfc-r-' + state.radius;
    var disCls = state.disabled ? ' yfc-disabled' : '';
    var loadTxt = state.loading ? '（处理中…）' : '';
    var disAttr = state.disabled ? ' disabled' : '';
    var busyAttr = state.loading ? ' aria-busy="true"' : '';

    stageFrame.setAttribute('data-viewport', state.viewport);
    stageFrame.style.maxWidth = 'min(100%, ' + state.viewport + 'px)';
    stageFrame.setAttribute('dir', state.dir);

    var vpName = state.viewport === '320' ? '320px 手机' : (state.viewport === '768' ? '768px 平板' : '1280px 桌面');
    stageRuler.textContent = '当前组件：' + state.component + ' · 视口：' + vpName + ' · 方向：' + state.dir.toUpperCase();

    var htmlStr = '';
    if (state.component === 'button') {{
      htmlStr = '<button type="button" id="pgLiveBtn" class="yfc-btn ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + disAttr + busyAttr + '>' + lbl + loadTxt + '</button>';
    }} else if (state.component === 'badge') {{
      htmlStr = '<span id="pgLiveBadge" class="yfc-badge ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>' + lbl + loadTxt + '</span>';
    }} else if (state.component === 'card') {{
      htmlStr = '<article class="yfc-card ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>'
        + '<div class="yfc-card-title">' + lbl + loadTxt + '</div>'
        + '<p class="yfc-card-body">语义令牌自动适配浅色、深色与高对比模式，满足无障碍焦点与边框要求。</p>'
        + '<button type="button" id="pgLiveCardAction" class="yfc-btn yfc-v-secondary yfc-sz-sm ' + rCls + '"' + disAttr + '>查看令牌细节</button>'
        + '</article>';
    }} else if (state.component === 'input') {{
      htmlStr = '<div class="yfc-input-wrap">'
        + '<label class="yfc-input-label" for="pgLiveInput">' + lbl + loadTxt + '</label>'
        + '<input id="pgLiveInput" class="yfc-input ' + sCls + ' ' + rCls + disCls + '" type="text" value="清禾语义令牌系统"' + disAttr + busyAttr + ' />'
        + '</div>';
    }} else if (state.component === 'alert') {{
      htmlStr = '<div id="pgLiveAlert" role="status" class="yfc-alert ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>'
        + '<span>' + lbl + loadTxt + '</span>'
        + '<button type="button" id="pgLiveAlertAck" class="yfc-btn yfc-v-secondary yfc-sz-sm ' + rCls + '"' + disAttr + '>已知悉</button>'
        + '</div>';
    }} else {{
      var tabTitles = [lbl, '色彩与对比度', '键盘导航规范'];
      var tabBtns = tabTitles.map(function (t, i) {{
        var sel = i === state.activeTab;
        var activeV = sel ? vCls : 'yfc-v-secondary';
        return '<button type="button" role="tab" class="yfc-tab-btn ' + activeV + ' ' + rCls + '" data-tab-idx="' + i + '" aria-selected="' + (sel ? 'true' : 'false') + '"' + disAttr + '>' + t + '</button>';
      }}).join('');
      var panelBodies = [
        '当前处于「' + lbl + '」面板' + loadTxt + '，支持左右方向键与鼠标点击切换。',
        '所有前景与背景色均经 WCAG 2.1 与 APCA 实时核算，确保深浅模式一致可读。',
        '焦点指示环保持 3px 实线与 2px 外偏移，并在 forced-colors 模式下维持显式边框。'
      ];
      htmlStr = '<div class="yfc-tabs">'
        + '<div class="yfc-tablist" role="tablist" aria-label="组件演练选项卡">' + tabBtns + '</div>'
        + '<div class="yfc-tab-panel ' + rCls + '" role="tabpanel">' + panelBodies[state.activeTab] + '</div>'
        + '</div>';
    }}

    stageMount.innerHTML = htmlStr;

    var liveBtn = document.getElementById('pgLiveBtn');
    if (liveBtn) {{
      liveBtn.addEventListener('click', function () {{
        state.clicks += 1;
        stageFeedback.textContent = '已触发按钮点击事件（累计 ' + state.clicks + ' 次）';
      }});
    }}
    var cardBtn = document.getElementById('pgLiveCardAction');
    if (cardBtn) {{
      cardBtn.addEventListener('click', function () {{
        stageFeedback.textContent = '已展开信息卡片关联动作。';
      }});
    }}
    var alertBtn = document.getElementById('pgLiveAlertAck');
    if (alertBtn) {{
      alertBtn.addEventListener('click', function () {{
        stageFeedback.textContent = '已确认当前反馈提示条。';
      }});
    }}
    stageMount.querySelectorAll('[data-tab-idx]').forEach(function (tb) {{
      tb.addEventListener('click', function () {{
        state.activeTab = parseInt(tb.getAttribute('data-tab-idx') || '0', 10);
        stageFeedback.textContent = '已切换至第 ' + (state.activeTab + 1) + ' 个选项卡面板。';
        renderAll();
      }});
    }});

    codeOut.textContent = buildCodeSnippet();

    var pair = activeColorPair();
    var ratio = wcagContrast(pair[0], pair[1]);
    var lc = apcaLc(pair[0], pair[1]);
    wcagRatioEl.textContent = ratio.toFixed(2) + ':1';
    apcaLcEl.textContent = 'Lc ' + Math.abs(lc);
    if (ratio >= 7.0) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-pass';
      wcagBadgeEl.textContent = 'WCAG AAA 达标';
    }} else if (ratio >= 4.5) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-pass';
      wcagBadgeEl.textContent = 'WCAG AA 达标';
    }} else if (ratio >= 3.0) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-warn';
      wcagBadgeEl.textContent = '仅大字号 AA';
    }} else {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-fail';
      wcagBadgeEl.textContent = '对比度不足';
    }}
    a11yNoteEl.textContent = '当前色对：前景 ' + pair[0] + ' / 背景 ' + pair[1] + ' · 焦点环：3px solid var(--focus-ring)，外偏移 2px。';
  }}

  function renderAll() {{
    document.querySelectorAll('.pg-tree-btn').forEach(function (b) {{
      b.setAttribute('aria-current', b.getAttribute('data-component') === state.component ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-viewport-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-viewport-btn') === state.viewport ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-theme-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-theme-btn') === state.theme ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-dir-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-dir-btn') === state.dir ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-fw-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-fw-btn') === state.framework ? 'true' : 'false');
    }});
    renderStage();
  }}

  document.querySelectorAll('.pg-tree-btn').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      var cid = btn.getAttribute('data-component');
      state.component = cid;
      state.activeTab = 0;
      var meta = COMPONENTS.find(function (item) {{ return item.id === cid; }});
      if (meta) {{
        state.label = meta.default_label;
        ctrlLabel.value = meta.default_label;
      }}
      stageFeedback.textContent = '已切换组件至 ' + cid + '。';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-viewport-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.viewport = btn.getAttribute('data-viewport-btn') || '1280';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-theme-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.theme = btn.getAttribute('data-theme-btn') || 'light';
      root.setAttribute('data-theme', state.theme);
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-dir-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.dir = btn.getAttribute('data-dir-btn') || 'ltr';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-fw-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.framework = btn.getAttribute('data-fw-btn') || 'react';
      renderAll();
    }});
  }});

  ctrlVariant.addEventListener('change', function () {{ state.variant = ctrlVariant.value; renderAll(); }});
  ctrlSize.addEventListener('change', function () {{ state.size = ctrlSize.value; renderAll(); }});
  ctrlRadius.addEventListener('change', function () {{ state.radius = ctrlRadius.value; renderAll(); }});
  ctrlDisabled.addEventListener('change', function () {{ state.disabled = ctrlDisabled.checked; renderAll(); }});
  ctrlLoading.addEventListener('change', function () {{ state.loading = ctrlLoading.checked; renderAll(); }});
  ctrlLabel.addEventListener('input', function () {{ state.label = ctrlLabel.value; renderAll(); }});

  var copyBtn = document.getElementById('pgCopyCode');
  if (copyBtn) {{
    copyBtn.addEventListener('click', function () {{
      var txt = codeOut.textContent || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(txt).catch(function () {{}});
      }}
      stageFeedback.textContent = '已复制当前 ' + state.framework.toUpperCase() + ' 组件源码。';
    }});
  }}

  renderAll();
}})();
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 离线交互式组件演练场</title>
<style>{css_text}</style>
</head>
<body>
<header class="pg-header">
  <div class="pg-header-inner">
    <div class="pg-brand">
      <h1>{esc_brand} 组件演练场</h1>
      <span class="pg-pill">{esc_source}</span>
    </div>
    <div class="pg-toolbar" role="toolbar" aria-label="视口、主题与书写方向工具栏">
      <div class="pg-btn-group" role="group" aria-label="视口宽度切换">
        <button type="button" class="pg-tool-btn" data-viewport-btn="320" aria-pressed="false">320px</button>
        <button type="button" class="pg-tool-btn" data-viewport-btn="768" aria-pressed="false">768px</button>
        <button type="button" class="pg-tool-btn" data-viewport-btn="1280" aria-pressed="true">1280px</button>
      </div>
      <div class="pg-btn-group" role="group" aria-label="主题模式切换">
        <button type="button" class="pg-tool-btn" data-theme-btn="light" aria-pressed="true">Light</button>
        <button type="button" class="pg-tool-btn" data-theme-btn="dark" aria-pressed="false">Dark</button>
        <button type="button" class="pg-tool-btn" data-theme-btn="high-contrast" aria-pressed="false">高对比</button>
      </div>
      <div class="pg-btn-group" role="group" aria-label="书写方向切换">
        <button type="button" class="pg-tool-btn" data-dir-btn="ltr" aria-pressed="true">LTR</button>
        <button type="button" class="pg-tool-btn" data-dir-btn="rtl" aria-pressed="false">RTL</button>
      </div>
    </div>
  </div>
</header>

<main class="pg-main">
  <section class="pg-workbench" aria-label="组件交互演练工作台">
    <aside class="pg-panel" aria-label="组件目录">
      <h2>组件目录</h2>
      <div class="pg-tree-list">
        {tree_buttons_html}
      </div>
    </aside>

    <section class="pg-panel" aria-label="实时预览舞台">
      <h2>实时预览舞台</h2>
      <div class="pg-stage-meta">
        <span id="pgStageRuler">当前组件：button · 视口：1280px 桌面 · 方向：LTR</span>
      </div>
      <div class="pg-stage-canvas">
        <div id="pgStageFrame" class="pg-stage-frame" data-viewport="1280" dir="ltr">
          <div id="pgStageMount"></div>
        </div>
        <div id="pgStageFeedback" class="pg-stage-feedback" role="status" aria-live="polite">点击或调节右侧属性以实时检验组件状态。</div>
      </div>
    </section>

    <aside class="pg-panel" aria-label="属性调节台">
      <h2>属性调节台</h2>
      <div class="pg-controls-stack">
        <div class="pg-field">
          <label for="ctrlVariant">语义变体 Variant</label>
          <select id="ctrlVariant" class="pg-select">
            <option value="primary" selected>primary（主强调）</option>
            <option value="secondary">secondary（次级中性）</option>
            <option value="outline">outline（描边）</option>
            <option value="ghost">ghost（幽灵）</option>
            <option value="danger">danger（危险警示）</option>
          </select>
        </div>
        <div class="pg-field">
          <label for="ctrlSize">尺寸阶梯 Size</label>
          <select id="ctrlSize" class="pg-select">
            <option value="sm">sm（紧凑）</option>
            <option value="md" selected>md（标准）</option>
            <option value="lg">lg（宽松）</option>
          </select>
        </div>
        <div class="pg-field">
          <label for="ctrlRadius">圆角阶梯 Radius</label>
          <select id="ctrlRadius" class="pg-select">
            <option value="sharp">sharp（锐角）</option>
            <option value="rounded" selected>rounded（圆角）</option>
            <option value="pill">pill（胶囊）</option>
          </select>
        </div>
        <div class="pg-check-row">
          <input type="checkbox" id="ctrlDisabled">
          <label for="ctrlDisabled">禁用态（disabled）</label>
        </div>
        <div class="pg-check-row">
          <input type="checkbox" id="ctrlLoading">
          <label for="ctrlLoading">加载态（loading）</label>
        </div>
        <div class="pg-field">
          <label for="ctrlLabel">组件文案 Label</label>
          <input type="text" id="ctrlLabel" class="pg-text-input" value="提交设计评审">
        </div>
      </div>
    </aside>
  </section>

  <section class="pg-panel" aria-label="多框架源码与无障碍检查器">
    <h2>源码与无障碍检查器</h2>
    <div class="pg-inspector">
      <div>
        <div class="pg-code-head">
          <h3>实时多框架源码</h3>
          <div class="pg-btn-group" role="group" aria-label="源码框架切换">
            <button type="button" class="pg-tool-btn" data-fw-btn="react" aria-pressed="true">React TSX</button>
            <button type="button" class="pg-tool-btn" data-fw-btn="vue" aria-pressed="false">Vue 3 SFC</button>
            <button type="button" class="pg-tool-btn" data-fw-btn="html" aria-pressed="false">原生 HTML</button>
            <button type="button" class="pg-tool-btn" id="pgCopyCode">复制源码</button>
          </div>
        </div>
        <pre class="pg-code-pre"><code id="pgCodeOutput"></code></pre>
      </div>

      <div id="pgA11yPanel">
        <h3>实时无障碍对比度仪表盘</h3>
        <div class="pg-a11y-grid">
          <div class="pg-metric-box">
            <div class="pg-metric-lbl">WCAG 2.1 对比度</div>
            <div class="pg-metric-val" id="pgWcagRatio">7.00:1</div>
          </div>
          <div class="pg-metric-box">
            <div class="pg-metric-lbl">简化 APCA 读数</div>
            <div class="pg-metric-val" id="pgApcaLc">Lc 75</div>
          </div>
        </div>
        <span id="pgWcagBadge" class="pg-badge-status pg-badge-pass">WCAG AA 达标</span>
        <p id="pgA11yNote" class="pg-a11y-note">焦点环保持 3px 实线与 2px 外偏移，满足 WCAG 2.2 可见焦点与强制高对比度要求。</p>
      </div>
    </div>
  </section>
</main>

<footer class="pg-footer">{esc_brand} · Storybook-lite 离线交互式组件演练场（零 CDN · 双模式与强制高对比度达标）</footer>
<script>{js_text}</script>
</body>
</html>
"""


def build_component_playground(
    out_dir: str | Path,
    *,
    palette_name: str = "warm-editorial",
    brand_name: str = "yf-design",
    seed: str | None = None,
) -> dict[str, Any]:
    """构建零 CDN、双击即用的 Storybook-lite 离线交互式组件演练场（playground.html + playground_manifest.json）。"""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed,
    )
    html_path = target_dir / "playground.html"
    manifest_path = target_dir / "playground_manifest.json"

    html_path.write_text(_render_playground_html(bundle, brand_name), encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "brand": brand_name,
        "palette": bundle["source"],
        "seed": bundle["seed_hex"],
        "components": [c["id"] for c in PLAYGROUND_COMPONENTS],
        "viewports": [320, 768, 1280],
        "themes": ["light", "dark", "high-contrast"],
        "directions": ["ltr", "rtl"],
        "frameworks": ["react", "vue", "html"],
        "files": {
            "playground_html": str(html_path),
            "manifest": str(manifest_path),
        },
    }
    write_json(manifest_path, manifest)
    return manifest
