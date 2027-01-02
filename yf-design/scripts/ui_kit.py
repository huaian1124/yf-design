"""yf-design v5.1.0 UI 审美与前端设计系统工具箱：W3C DTCG 令牌导出、反 AI 味 UI 骨架与改版前后对比看板（零外部依赖）。"""
from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import importlib
from _common import configure_utf8_stdio, read_json, write_json
import palette

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    # _ui_kit._core
    "UI_TEMPLATES": ("_ui_kit._core", "UI_TEMPLATES"),
    "MONO_FONT_STACK": ("_ui_kit._core", "MONO_FONT_STACK"),
    "_count_dtcg_tokens": ("_ui_kit._core", "_count_dtcg_tokens"),
    "_count_css_vars": ("_ui_kit._core", "_count_css_vars"),
    "SPACING_SCALE": ("_ui_kit._core", "SPACING_SCALE"),
    "TYPE_SCALE": ("_ui_kit._core", "TYPE_SCALE"),
    "FLUID_TYPE_SCALE": ("_ui_kit._core", "FLUID_TYPE_SCALE"),
    "FLUID_SPACE_SCALE": ("_ui_kit._core", "FLUID_SPACE_SCALE"),
    "compute_utopia_clamp": ("_ui_kit._core", "compute_utopia_clamp"),
    "RADIUS_SCALE": ("_ui_kit._core", "RADIUS_SCALE"),
    "_oklch_desc": ("_ui_kit._core", "_oklch_desc"),
    "_extended_accent_scale": ("_ui_kit._core", "_extended_accent_scale"),
    "_resolve_dual_theme": ("_ui_kit._core", "_resolve_dual_theme"),
    "_css_lines": ("_ui_kit._core", "_css_lines"),
    "_build_dtcg_payload": ("_ui_kit._core", "_build_dtcg_payload"),
    "_build_tokens_css": ("_ui_kit._core", "_build_tokens_css"),
    "_build_tailwind_v4_css": ("_ui_kit._core", "_build_tailwind_v4_css"),
    "TOKEN_EXPORT_FORMATS": ("_ui_kit._core", "TOKEN_EXPORT_FORMATS"),
    "_SEMANTIC_TOKEN_SPECS": ("_ui_kit._core", "_SEMANTIC_TOKEN_SPECS"),
    "_normalize_token_formats": ("_ui_kit._core", "_normalize_token_formats"),
    "_build_tokens_scss": ("_ui_kit._core", "_build_tokens_scss"),
    "_build_figma_tokens_payload": ("_ui_kit._core", "_build_figma_tokens_payload"),
    "_to_swift_camel": ("_ui_kit._core", "_to_swift_camel"),
    "_swift_escape": ("_ui_kit._core", "_swift_escape"),
    "_build_swift_tokens": ("_ui_kit._core", "_build_swift_tokens"),
    "_build_android_colors_xml": ("_ui_kit._core", "_build_android_colors_xml"),
    "_shared_base_css": ("_ui_kit._core", "_shared_base_css"),
    "_THEME_TOGGLE_JS": ("_ui_kit._core", "_THEME_TOGGLE_JS"),
    "_render_design_system_html": ("_ui_kit._core", "_render_design_system_html"),
    "export_design_tokens": ("_ui_kit._core", "export_design_tokens"),
    # _ui_kit.frameworks
    "_build_react_components_css": ("_ui_kit.frameworks", "_build_react_components_css"),
    "_react_component_sources": ("_ui_kit.frameworks", "_react_component_sources"),
    "_render_react_kit_preview_html": ("_ui_kit.frameworks", "_render_react_kit_preview_html"),
    "export_react_kit": ("_ui_kit.frameworks", "export_react_kit"),
    "_vue_component_sources": ("_ui_kit.frameworks", "_vue_component_sources"),
    "_render_vue_kit_preview_html": ("_ui_kit.frameworks", "_render_vue_kit_preview_html"),
    "export_vue_kit": ("_ui_kit.frameworks", "export_vue_kit"),
    "WEB_COMPONENT_TAGS": ("_ui_kit.frameworks", "WEB_COMPONENT_TAGS"),
    "_build_web_components_js": ("_ui_kit.frameworks", "_build_web_components_js"),
    "_render_web_components_preview_html": ("_ui_kit.frameworks", "_render_web_components_preview_html"),
    "export_web_components": ("_ui_kit.frameworks", "export_web_components"),
    # _ui_kit.showcase
    "_build_dual_contrast_matrix": ("_ui_kit.showcase", "_build_dual_contrast_matrix"),
    "_render_design_system_docs_html": ("_ui_kit.showcase", "_render_design_system_docs_html"),
    "export_design_system_docs": ("_ui_kit.showcase", "export_design_system_docs"),
    "export_state_matrix": ("_ui_kit.showcase", "export_state_matrix"),
    "PLAYGROUND_COMPONENTS": ("_ui_kit.showcase", "PLAYGROUND_COMPONENTS"),
    "_render_playground_html": ("_ui_kit.showcase", "_render_playground_html"),
    "build_component_playground": ("_ui_kit.showcase", "build_component_playground"),
    # _ui_kit.full_showcase
    "build_full_showcase": ("_ui_kit.full_showcase", "build_full_showcase_portal"),
    "build_full_showcase_portal": ("_ui_kit.full_showcase", "build_full_showcase_portal"),
    # _ui_kit.dtcg_compiler
    "build_responsive_email": ("_ui_kit.dtcg_compiler", "build_responsive_email"),
    "COMPILE_TOKEN_FORMATS": ("_ui_kit.dtcg_compiler", "COMPILE_TOKEN_FORMATS"),
    "_DTCG_ALIAS_RE": ("_ui_kit.dtcg_compiler", "_DTCG_ALIAS_RE"),
    "_HEX_COLOR_RE": ("_ui_kit.dtcg_compiler", "_HEX_COLOR_RE"),
    "_normalize_compile_formats": ("_ui_kit.dtcg_compiler", "_normalize_compile_formats"),
    "_flatten_dtcg_tree": ("_ui_kit.dtcg_compiler", "_flatten_dtcg_tree"),
    "_to_kebab": ("_ui_kit.dtcg_compiler", "_to_kebab"),
    "_to_camel": ("_ui_kit.dtcg_compiler", "_to_camel"),
    "_to_snake_android": ("_ui_kit.dtcg_compiler", "_to_snake_android"),
    "_normalize_hex_str": ("_ui_kit.dtcg_compiler", "_normalize_hex_str"),
    "_stringify_token_value": ("_ui_kit.dtcg_compiler", "_stringify_token_value"),
    "compile_dtcg_tokens": ("_ui_kit.dtcg_compiler", "compile_dtcg_tokens"),
    # _ui_kit.dtcg_resolver
    "RESOLVER_SCHEMA_URL": ("_ui_kit.dtcg_resolver", "RESOLVER_SCHEMA_URL"),
    "resolve_dtcg_resolver": ("_ui_kit.dtcg_resolver", "resolve_dtcg_resolver"),
    "export_multi_brand_resolver": ("_ui_kit.dtcg_resolver", "export_multi_brand_resolver"),
    # _ui_kit.dtcg_contrast
    "SARIF_SCHEMA_URL": ("_ui_kit.dtcg_contrast", "SARIF_SCHEMA_URL"),
    "audit_dtcg_contrast": ("_ui_kit.dtcg_contrast", "audit_dtcg_contrast"),
    # _ui_kit.registry
    "DEFAULT_REGISTRY_COMPONENTS": ("_ui_kit.registry", "DEFAULT_REGISTRY_COMPONENTS"),
    "build_shadcn_registry": ("_ui_kit.registry", "build_shadcn_registry"),
    # _ui_kit.multi_brand
    "build_multi_brand_matrix": ("_ui_kit.multi_brand", "build_multi_brand_matrix"),
    "parse_brands_arg": ("_ui_kit.multi_brand", "parse_brands_arg"),
    # _ui_kit.brief_site
    "_BRIEF_CLICHE_PATTERNS": ("_ui_kit.brief_site", "_BRIEF_CLICHE_PATTERNS"),
    "_BRIEF_SAMPLE_LEAK_TOKENS": ("_ui_kit.brief_site", "_BRIEF_SAMPLE_LEAK_TOKENS"),
    "_BRIEF_PAGES": ("_ui_kit.brief_site", "_BRIEF_PAGES"),
    "_strip_html_tags": ("_ui_kit.brief_site", "_strip_html_tags"),
    "_parse_brief_markdown": ("_ui_kit.brief_site", "_parse_brief_markdown"),
    "_load_brief_data": ("_ui_kit.brief_site", "_load_brief_data"),
    "_normalize_brief": ("_ui_kit.brief_site", "_normalize_brief"),
    "_brief_site_extra_css": ("_ui_kit.brief_site", "_brief_site_extra_css"),
    "_brief_site_header": ("_ui_kit.brief_site", "_brief_site_header"),
    "_brief_site_footer": ("_ui_kit.brief_site", "_brief_site_footer"),
    "_render_brief_landing_html": ("_ui_kit.brief_site", "_render_brief_landing_html"),
    "_render_brief_pricing_html": ("_ui_kit.brief_site", "_render_brief_pricing_html"),
    "_render_brief_docs_html": ("_ui_kit.brief_site", "_render_brief_docs_html"),
    "audit_brief_site_consistency": ("_ui_kit.brief_site", "audit_brief_site_consistency"),
    "build_brief_site": ("_ui_kit.brief_site", "build_brief_site"),
}


def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    val = getattr(importlib.import_module(mod_name), attr_name)
    globals()[name] = val
    return val


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(_LAZY_EXPORTS.keys()))


def _render_landing_html(
    bundle: dict[str, Any],
    title: str,
    subtitle: str,
    brand: str,
    spec: dict[str, Any],
    *,
    production_mode: bool = False,
) -> str:
    from _ui_kit._core import _THEME_TOGGLE_JS, _shared_base_css
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)
    metrics = spec.get("metrics") or [
        {"value": "42 ms", "label": "令牌编译与首屏渲染耗时"},
        {"value": "100%", "label": "浅/深双模式 WCAG AA 达标率"},
        {"value": "0 依赖", "label": "纯离线自包含交付，无外部 CDN"},
    ]
    features = spec.get("features") or [
        {
            "tag": "色彩科学",
            "title": "OKLCH 感知均匀色阶",
            "desc": "从品牌主色自动推导 11 阶主色与微染中性灰，彻底消除刺眼冷灰与廉价紫蓝渐变。",
            "wide": True,
        },
        {
            "tag": "排印体系",
            "title": "出版级字阶与等宽数字",
            "desc": "1.25 大三度比例尺配合 tabular-nums，长文阅读与数据表格同屏呈现亦清晰有序。",
            "wide": False,
        },
        {
            "tag": "双层门禁",
            "title": "源码与真浏览器同步审计",
            "desc": "同时校验 1440px、320px、200% 缩放与深色模式合成背景对比度，交付即过检。",
            "wide": False,
        },
    ]

    if production_mode and not spec.get("metrics"):
        metrics = []
    metrics_html = "".join(
        '<div class="metric-band-item">'
        f'<div class="metric-val num">{html.escape(str(m["value"]))}</div>'
        f'<div class="metric-lbl">{html.escape(str(m["label"]))}</div>'
        "</div>"
        for m in metrics
    )
    metric_band_section = (
        f'  <section class="metric-band" aria-label="核心可信度指标">\n    {metrics_html}\n  </section>'
        if metrics_html
        else ""
    )
    hero_status_line = (
        "设计令牌已就绪 · 待接入真实业务指标"
        if (production_mode and not spec.get("metrics"))
        else "静态审计 0 错 · WCAG 100% · 320px 零溢出"
    )
    bento_html = "".join(
        f'<article class="card bento-card{" bento-wide" if f.get("wide") else ""}">'
        f'<span class="eyebrow">{html.escape(str(f.get("tag", "特性")))}</span>'
        f'<h3>{html.escape(str(f["title"]))}</h3>'
        f'<p>{html.escape(str(f["desc"]))}</p>'
        "</article>"
        for f in features
    )

    extra_css = """
.hero-landing {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 32px;
  align-items: center;
  padding: 48px 0 36px;
}
.hero-landing h1 { font-size: clamp(1.9rem, 3.8vw, 3rem); letter-spacing: -0.02em; }
.hero-lead { font-size: 1.0625rem; max-width: 56ch; margin-bottom: 24px; }
.cta-row { display: flex; flex-wrap: wrap; gap: 12px; }
.preview-panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 20px;
  box-shadow: var(--elevation-md);
}
.metric-band {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 16px;
  padding: 24px 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}
.metric-band-item { padding: 8px 4px; }
.metric-val { font-size: 1.75rem; font-weight: 700; color: var(--fg); }
.metric-lbl { font-size: 0.9375rem; color: var(--fg-muted); }
.section-block { padding: 40px 0; }
.bento-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.bento-wide { grid-column: span 2; }
.workflow-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
}
.workflow-list { margin: 12px 0 0; padding-left: 20px; color: var(--fg-sec); }
.workflow-list li { margin-bottom: 8px; }
.cta-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 28px;
  border-radius: var(--radius-lg);
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
@media (max-width: 860px) {
  .hero-landing { grid-template-columns: 1fr; padding-top: 28px; }
  .bento-grid { grid-template-columns: 1fr; }
  .bento-wide { grid-column: auto; }
}
"""

    from _ui_kit._core import _shared_base_css
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="主导航">
      <a class="nav-link" href="#features">核心架构</a>
      <a class="nav-link" href="#workflow">工作流对比</a>
      <a class="nav-link" href="#start">立即接入</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="hero-landing">
    <div>
      <span class="eyebrow">出版级界面工程</span>
      <h1>{esc_title}</h1>
      <p class="hero-lead">{esc_sub}</p>
      <div class="cta-row">
        <a class="btn btn-primary" href="#start">导出设计令牌</a>
        <a class="btn" href="#features">浏览架构细节</a>
      </div>
    </div>
    <div class="preview-panel" aria-label="系统架构与核心指标预览图">
      <svg viewBox="0 0 420 256" role="img" aria-label="三层设计令牌流向图：原语色板至语义令牌至多端组件">
        <rect x="12" y="10" width="396" height="236" rx="14" fill="var(--surface-alt)" stroke="var(--border)" stroke-width="1.5"/>
        <rect x="28" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--border-strong)" stroke-width="1.5"/>
        <text x="40" y="54" fill="var(--fg)" font-size="13" font-weight="700">OKLCH 原语</text>
        <text x="40" y="76" fill="var(--fg-muted)" font-size="11.5">11 阶微染灰</text>
        <rect x="156" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>
        <text x="168" y="54" fill="var(--fg)" font-size="13" font-weight="700">双模式语义</text>
        <text x="168" y="76" fill="var(--accent)" font-size="11.5">WCAG ≥ 4.65</text>
        <rect x="284" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--border-strong)" stroke-width="1.5"/>
        <text x="296" y="54" fill="var(--fg)" font-size="13" font-weight="700">生产组件</text>
        <text x="296" y="76" fill="var(--fg-muted)" font-size="11.5">CSS / TW v4</text>
        <path d="M136 60 L151 60 M264 60 L279 60" stroke="var(--accent)" stroke-width="2" fill="none"/>
        <polygon points="149,55 156,60 149,65" fill="var(--accent)"/>
        <polygon points="277,55 284,60 277,65" fill="var(--accent)"/>
        <rect x="28" y="114" width="364" height="114" rx="10" fill="var(--surface)" stroke="var(--border)" stroke-width="1.5"/>
        <text x="44" y="140" fill="var(--fg)" font-size="13" font-weight="700">实时门禁健康度</text>
        <rect x="44" y="156" width="332" height="9" rx="4.5" fill="var(--surface-alt)"/>
        <rect x="44" y="156" width="318" height="9" rx="4.5" fill="var(--accent-btn-bg)"/>
        <text x="44" y="188" fill="var(--fg-sec)" font-size="11">{hero_status_line}</text>
        <text x="44" y="210" fill="var(--fg-muted)" font-size="11">离线自包含交付，可直接归档与版本追踪</text>
      </svg>
    </div>
  </section>

{metric_band_section}

  <section id="features" class="section-block">
    <span class="eyebrow">Architecture</span>
    <h2>以克制与秩序取代模板套话</h2>
    <div class="bento-grid">{bento_html}</div>
  </section>

  <section id="workflow" class="section-block">
    <span class="eyebrow">Workflow</span>
    <h2>传统手写样式与令牌驱动工作流对比</h2>
    <div class="workflow-grid">
      <article class="card">
        <span class="badge badge-warn">传统零散手写</span>
        <h3 style="margin-top:12px;">色值分散、深色模式易失控</h3>
        <ul class="workflow-list">
          <li>页面充斥默认蓝灰硬编码，缺乏品牌辨识度</li>
          <li>深色模式依赖简单反色，弱文本对比度频频跌破 3:1</li>
          <li>移动端 320px 与 200% 字体缩放经常出现横向滚动条</li>
        </ul>
      </article>
      <article class="card">
        <span class="badge badge-pass">{esc_brand} 令牌体系</span>
        <h3 style="margin-top:12px;">单源定义、双模式自动校准</h3>
        <ul class="workflow-list">
          <li>一次生成 W3C DTCG、原生 CSS 变量与 Tailwind v4 主题</li>
          <li>浅/深两套语义表面独立映射，实测对比度稳定达标</li>
          <li>全套页面自带 44px 触控热区、焦点环与减弱动效降级</li>
        </ul>
      </article>
    </div>
  </section>

  <section id="start" class="section-block">
    <div class="cta-banner">
      <div>
        <h2 style="margin-bottom:6px;">为下一个产品建立可审计的视觉基线</h2>
        <p style="margin:0;">一条命令即可同步生成令牌文件、活页规范书与响应双模式页面骨架。</p>
      </div>
      <a class="btn btn-primary" href="#top">返回顶部查看预览</a>
    </div>
  </section>
</main>

<footer class="site-footer">
  <div class="container">{esc_brand} · 离线编辑感产品着陆页模板</div>
</footer>
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_dashboard_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    from _ui_kit._core import _THEME_TOGGLE_JS, _shared_base_css
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)

    kpis = spec.get("kpis") or [
        {"label": "本月活跃项目", "value": "1,284", "delta": "+14.2%", "tone": "pass"},
        {"label": "平均首屏耗时", "value": "318 ms", "delta": "-18.6%", "tone": "pass"},
        {"label": "无障碍通过率", "value": "99.6%", "delta": "+2.1%", "tone": "info"},
        {"label": "待复核告警", "value": "3 项", "delta": "-5 项", "tone": "warn"},
    ]
    shares = spec.get("shares") or [
        {"name": "核心文档工作台", "pct": 42},
        {"name": "设计令牌流水线", "pct": 29},
        {"name": "离线审查看板", "pct": 19},
        {"name": "多端导出接口", "pct": 10},
    ]
    records = spec.get("records") or [
        {"id": "REL-2412", "name": "清禾设计令牌 v5.1 发布", "owner": "林致远", "status": "已通过", "tone": "pass", "latency": "294 ms"},
        {"id": "REL-2411", "name": "双模式对比度自动校准", "owner": "周明川", "status": "已通过", "tone": "pass", "latency": "312 ms"},
        {"id": "REL-2410", "name": "移动端窄屏表格重排", "owner": "陈思远", "status": "复核中", "tone": "warn", "latency": "346 ms"},
        {"id": "REL-2409", "name": "离线规范书无障碍巡检", "owner": "沈嘉禾", "status": "已通过", "tone": "pass", "latency": "288 ms"},
    ]

    has_custom_kpis = bool(spec.get("kpis"))
    has_custom_shares = bool(spec.get("shares"))
    has_custom_records = bool(spec.get("records"))
    has_custom_trend = bool(spec.get("trend"))
    if production_mode and not has_custom_kpis:
        kpis = [
            {"label": "核心业务指标", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "性能响应指标", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "质量达标率", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "待处理告警", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
        ]
    if production_mode and not has_custom_shares:
        shares = []
    if production_mode and not has_custom_records:
        records = []
    kpi_val_style = ' style="font-size:1.25rem;"' if (production_mode and not has_custom_kpis) else ""
    kpi_html = "".join(
        '<article class="card kpi-card">'
        f'<div class="kpi-label">{html.escape(str(k["label"]))}</div>'
        f'<div class="kpi-value num"{kpi_val_style}>{html.escape(str(k["value"]))}</div>'
        f'<span class="badge badge-{html.escape(str(k.get("tone", "info")))} num">{html.escape(str(k["delta"]))}</span>'
        "</article>"
        for k in kpis
    )
    share_html = '<p style="margin:0;color:var(--fg-muted);">待配置真实数据：接入模块分布数据源后自动渲染占比条。</p>' if not shares else "".join(
        '<div class="share-item">'
        f'<div class="share-head"><span>{html.escape(str(s["name"]))}</span><strong class="num">{int(s["pct"])}%</strong></div>'
        f'<div class="share-track"><span class="share-fill" style="width:{max(4, min(100, int(s["pct"])))}%"></span></div>'
        "</div>"
        for s in shares
    )
    rec_rows = '<tr><td colspan="5" class="cell-desc" style="color:var(--fg-muted);">待配置真实数据：接入构建与审计流水后自动展示记录。</td></tr>' if not records else "".join(
        "<tr>"
        f'<td class="num cell-nowrap">{html.escape(str(r["id"]))}</td>'
        f'<td class="cell-desc"><strong>{html.escape(str(r["name"]))}</strong></td>'
        f'<td class="cell-nowrap">{html.escape(str(r["owner"]))}</td>'
        f'<td class="cell-nowrap"><span class="badge badge-{html.escape(str(r.get("tone", "pass")))}">{html.escape(str(r["status"]))}</span></td>'
        f'<td class="num-cell num">{html.escape(str(r["latency"]))}</td>'
        "</tr>"
        for r in records
    )

    trend_series = spec.get("trend") or [
        ("W1", 65.4),
        ("W2", 75.8),
        ("W3", 83.2),
        ("W4", 89.5),
        ("W5", 93.4),
        ("W6", 96.8),
    ]
    trend_coords: list[tuple[str, float, float, float]] = []
    for idx, (wk, val) in enumerate(trend_series[:6]):
        x_pt = 68.0 + idx * 96.0
        y_pt = 200.0 - (float(val) - 55.0) / 45.0 * 165.0
        trend_coords.append((str(wk), float(val), x_pt, round(y_pt, 1)))

    line_segs = [f"M {trend_coords[0][2]:.1f} {trend_coords[0][3]:.1f}"]
    for i in range(len(trend_coords) - 1):
        _, _, x0, y0 = trend_coords[i]
        _, _, x1, y1 = trend_coords[i + 1]
        cx0 = x0 + 38.0
        cx1 = x1 - 38.0
        line_segs.append(f"C {cx0:.1f} {y0:.1f}, {cx1:.1f} {y1:.1f}, {x1:.1f} {y1:.1f}")
    trend_line_d = " ".join(line_segs)
    trend_area_d = f"{trend_line_d} L {trend_coords[-1][2]:.1f} 200.0 L {trend_coords[0][2]:.1f} 200.0 Z"

    peak_wk, peak_val, peak_x, peak_y = max(trend_coords, key=lambda item: item[1])
    trend_dots_svg = "".join(
        (
            f'<circle cx="{x_pt:.1f}" cy="{y_pt:.1f}" r="6" fill="var(--accent-btn-bg)"/>'
            if wk == peak_wk
            else f'<circle cx="{x_pt:.1f}" cy="{y_pt:.1f}" r="4.5" fill="var(--surface)" stroke="var(--accent-btn-bg)" stroke-width="2.5"/>'
        )
        for wk, _, x_pt, y_pt in trend_coords
    )
    trend_xlabels_svg = "".join(
        f'<text x="{x_pt:.1f}" y="228" text-anchor="middle" fill="var(--fg-muted)" font-size="13">{html.escape(wk)}</text>'
        for wk, _, x_pt, _ in trend_coords
    )

    extra_css = """
.dash-shell {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  min-height: 100vh;
}
.dash-sidebar {
  background: var(--surface);
  border-right: 1px solid var(--border);
  padding: 20px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.side-nav { display: flex; flex-direction: column; gap: 6px; }
.side-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  color: var(--fg-sec);
  text-decoration: none;
  font-weight: 500;
}
.side-link.active, .side-link:hover { background: var(--surface-alt); color: var(--fg); }
.dash-main { min-width: 0; padding: 20px 24px 40px; }
.dash-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 18px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--border);
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  margin-bottom: 20px;
}
.kpi-label { font-size: 0.875rem; color: var(--fg-muted); }
.kpi-value { font-size: 1.75rem; font-weight: 700; color: var(--fg); margin: 6px 0 10px; }
.chart-row {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 20px;
  margin-bottom: 20px;
}
.chart-scroll {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.chart-scroll svg {
  min-width: 480px;
  width: 100%;
  height: auto;
}
.share-stack { display: flex; flex-direction: column; gap: 14px; margin-top: 12px; }
.share-head { display: flex; justify-content: space-between; gap: 8px; font-size: 0.9375rem; margin-bottom: 6px; }
.share-track { height: 10px; border-radius: var(--radius-pill); background: var(--surface-alt); overflow: hidden; }
.share-fill { display: block; height: 100%; border-radius: var(--radius-pill); background: var(--accent-btn-bg); }
@media (max-width: 960px) {
  .dash-shell { grid-template-columns: 1fr; }
  .dash-sidebar { border-right: none; border-bottom: 1px solid var(--border); padding: 12px 16px; }
  .side-nav { flex-direction: row; flex-wrap: wrap; }
  .chart-row { grid-template-columns: 1fr; }
  .dash-main { padding: 16px; }
}
"""

    from _ui_kit._core import _shared_base_css
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<div class="dash-shell">
  <aside class="dash-sidebar" aria-label="工作台导航">
    <a class="brand-link" href="#overview"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="side-nav" aria-label="侧栏菜单">
      <a class="side-link active" href="#overview">总览指标</a>
      <a class="side-link" href="#trend">趋势分析</a>
      <a class="side-link" href="#records">近期发布</a>
    </nav>
  </aside>

  <main id="overview" class="dash-main">
    <header class="dash-header">
      <div>
        <h1 style="margin-bottom:4px;font-size:clamp(1.35rem,2.4vw,1.875rem);">{esc_title}</h1>
        <p style="margin:0;">{esc_sub}</p>
      </div>
      <div class="nav-group">
        {('<span class="badge badge-neutral">待配置真实数据</span>') if (production_mode and not (has_custom_kpis and has_custom_shares and has_custom_records and has_custom_trend)) else '<span class="badge badge-pass">近 30 日实时基线</span>'}
        <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
      </div>
    </header>

    <section class="kpi-grid" aria-label="关键绩效指标">{kpi_html}</section>

    <section id="trend" class="chart-row">
      <article class="card">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:12px;">
          <h2 style="margin:0;font-size:1.1875rem;">周度交付吞吐与峰值趋势</h2>
          {(f'<span class="badge badge-neutral">待配置真实数据</span>') if (production_mode and not has_custom_trend) else (f'<span class="badge badge-info num">峰值 {peak_val:.1f} 分（{html.escape(peak_wk)}）</span>')}
        </div>
        {('<p style="margin:0;color:var(--fg-muted);">待配置真实数据：提供 <code>trend</code> 周度序列后自动绘制趋势图。</p>') if (production_mode and not has_custom_trend) else (f'''<div class="chart-scroll">
          <svg viewBox="0 0 600 250" role="img" aria-label="近六周界面质量得分平滑面积趋势图">
            <defs>
              <linearGradient id="yfAreaGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="var(--accent-btn-bg)" stop-opacity="0.28"/>
                <stop offset="100%" stop-color="var(--accent-btn-bg)" stop-opacity="0.02"/>
              </linearGradient>
            </defs>
            <line x1="56" y1="35" x2="572" y2="35" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="90" x2="572" y2="90" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="145" x2="572" y2="145" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="200" x2="572" y2="200" stroke="var(--border-strong)"/>
            <text x="48" y="40" text-anchor="end" fill="var(--fg-muted)" font-size="13">100</text>
            <text x="48" y="95" text-anchor="end" fill="var(--fg-muted)" font-size="13">85</text>
            <text x="48" y="150" text-anchor="end" fill="var(--fg-muted)" font-size="13">70</text>
            <text x="48" y="205" text-anchor="end" fill="var(--fg-muted)" font-size="13">55</text>
            <path d="{trend_area_d}" fill="url(#yfAreaGrad)"/>
            <path d="{trend_line_d}" fill="none" stroke="var(--accent-btn-bg)" stroke-width="3"/>
            {trend_dots_svg}
            <rect x="{peak_x - 86:.1f}" y="{max(6.0, peak_y - 38):.1f}" width="88" height="24" rx="12" fill="var(--accent-soft)" stroke="var(--accent-border)" stroke-width="1"/>
            <text x="{peak_x - 42:.1f}" y="{max(22.0, peak_y - 22):.1f}" text-anchor="middle" fill="var(--accent-soft-fg, var(--accent))" font-size="13" font-weight="700">峰值 {peak_val:.1f}</text>
            {trend_xlabels_svg}
          </svg>
        </div>''')}
      </article>

      <article class="card">
        <h2 style="font-size:1.1875rem;">模块资源占比</h2>
        <p style="margin-bottom:8px;">按近 30 日构建与审阅任务次数统计。</p>
        <div class="share-stack">{share_html}</div>
      </article>
    </section>

    <section id="records" class="card">
      <h2 style="font-size:1.1875rem;margin-bottom:14px;">近期构建与审计记录</h2>
      <div class="table-wrap">
        <table class="table-wide">
          <thead>
            <tr>
              <th>编号</th>
              <th>变更事项</th>
              <th>负责人</th>
              <th>门禁状态</th>
              <th class="num-cell">构建耗时</th>
            </tr>
          </thead>
          <tbody>{rec_rows}</tbody>
        </table>
      </div>
    </section>
  </main>
</div>
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_docs_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    from _ui_kit._core import _THEME_TOGGLE_JS, _shared_base_css
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)
    code_sample = str(
        spec.get("code")
        or (
            "python yf_design.py ui-kit tokens --out-dir ./dist/tokens \\\n"
            "  --palette warm-editorial --brand \"清禾设计系统\" --json"
        )
    )

    extra_css = """
.docs-layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr) 200px;
  gap: 28px;
  padding: 28px 0 48px;
  align-items: start;
}
.docs-toc, .docs-outline {
  position: sticky;
  top: 76px;
}
.toc-title { font-size: 0.8125rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--fg-muted); margin-bottom: 10px; }
.toc-group { margin-bottom: 16px; }
.toc-group:last-child { margin-bottom: 0; }
.toc-group-label { font-size: 0.8125rem; font-weight: 600; color: var(--fg-muted); padding: 0 10px 6px; }
.toc-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.toc-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  width: 100%;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.9375rem;
}
.toc-link:hover, .toc-link.active { background: var(--surface-alt); color: var(--fg); font-weight: 600; }
.docs-article { max-width: 68ch; min-width: 0; }
.docs-article h1 { font-size: clamp(1.75rem, 3vw, 2.375rem); }
.docs-article h2 { font-size: 1.5rem; margin-top: 32px; }
.callout {
  padding: 16px 18px;
  border-radius: var(--radius-md);
  border-left: 4px solid var(--accent-btn-bg);
  background: var(--info-bg);
  color: var(--info-fg);
  margin: 20px 0;
}
.code-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  overflow: hidden;
  margin: 20px 0;
}
.code-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  background: var(--surface-alt);
  border-bottom: 1px solid var(--border);
}
.code-pre {
  margin: 0;
  padding: 16px;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  max-width: 100%;
  white-space: pre;
  font-size: 0.875rem;
  line-height: 1.55;
  color: var(--fg);
}
.pager-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 14px;
  margin-top: 32px;
  padding-top: 24px;
  border-top: 1px solid var(--border);
}
@media (max-width: 1040px) {
  .docs-layout { grid-template-columns: 200px minmax(0, 1fr); }
  .docs-outline { display: none; }
}
@media (max-width: 760px) {
  .docs-layout { grid-template-columns: 1fr; }
  .docs-toc { position: static; border-bottom: 1px solid var(--border); padding-bottom: 12px; }
}
"""

    docs_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var copyBtn = document.getElementById('copyCodeBtn');
  var codeEl = document.getElementById('docsCodeBlock');
  var toast = document.getElementById('yfToast');
  if (!copyBtn || !codeEl) return;
  copyBtn.addEventListener('click', function () {
    var txt = codeEl.textContent || '';
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).catch(function () {});
    }
    if (toast) {
      toast.textContent = '已复制命令示例';
      toast.classList.add('show');
      setTimeout(function () { toast.classList.remove('show'); }, 1600);
    }
  });
})();
"""
    )

    from _ui_kit._core import _shared_base_css
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#intro"><span class="brand-mark">{mark}</span><span>{esc_brand} 文档</span></a>
    <div class="nav-group">
      <a class="nav-link" href="#quickstart">快速开始</a>
      <a class="nav-link" href="#params">参数规格</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </div>
  </div>
</header>

<div class="container docs-layout">
  <nav class="docs-toc" aria-label="全站文档导航">
    <div class="toc-title">全站文档导航</div>
    <div class="toc-group">
      <div class="toc-group-label">入门与安装</div>
      <ul class="toc-list">
        <li><a class="toc-link" href="#quickstart">快速开始</a></li>
      </ul>
    </div>
    <div class="toc-group">
      <div class="toc-group-label">核心规范</div>
      <ul class="toc-list">
        <li><a class="toc-link active" href="#intro" aria-current="page">OKLCH 令牌规范</a></li>
        <li><a class="toc-link" href="#params">CLI 参数参考</a></li>
      </ul>
    </div>
    <div class="toc-group">
      <div class="toc-group-label">工程质量</div>
      <ul class="toc-list">
        <li><a class="toc-link" href="#audit">视觉门禁审计</a></li>
      </ul>
    </div>
  </nav>

  <main class="docs-article">
    <section id="intro">
      <span class="eyebrow">API &amp; Engineering Guide</span>
      <h1>{esc_title}</h1>
      <p>{esc_sub}</p>
      <div class="callout">
        <strong>设计原则：</strong>所有输出文件均保持 100% 离线自包含，浅/深双模式通过独立 OKLCH 明度映射锁定对比度，避免直接反色导致的可读性崩塌。
      </div>
    </section>

    <section id="quickstart">
      <h2>快速导出令牌</h2>
      <p>执行以下命令即可一次性产出 W3C DTCG JSON、生产级 CSS 变量表、Tailwind CSS v4 主题配置与离线设计系统规范书。</p>
      <div class="code-card">
        <div class="code-head">
          <span class="badge badge-neutral num">Shell</span>
          <button type="button" class="btn" id="copyCodeBtn">复制命令</button>
        </div>
        <pre class="code-pre"><code id="docsCodeBlock">{html.escape(code_sample)}</code></pre>
      </div>
    </section>

    <section id="params">
      <h2>CLI 参数规格</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>参数名</th><th>类型</th><th>默认值</th><th>说明</th></tr></thead>
          <tbody>
            <tr><td class="cell-nowrap"><code>--out-dir</code></td><td class="cell-nowrap">Path</td><td class="cell-nowrap">必填</td><td class="cell-desc">令牌与规范书输出目录</td></tr>
            <tr><td class="cell-nowrap"><code>--palette</code></td><td class="cell-nowrap">String</td><td class="cell-nowrap">warm-editorial</td><td class="cell-desc">策展预设色板名称</td></tr>
            <tr><td class="cell-nowrap"><code>--accent</code></td><td class="cell-nowrap">Hex</td><td class="cell-nowrap">无</td><td class="cell-desc">自定义品牌主色（自动避开默认蓝灰）</td></tr>
            <tr><td class="cell-nowrap"><code>--reference-image</code></td><td class="cell-nowrap">Path</td><td class="cell-nowrap">无</td><td class="cell-desc">从标杆参考图自动抽取配色方案</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="audit">
      <h2>门禁验收说明</h2>
      <p>生成完成后可衔接 <code>ui-audit --render</code> 对页面执行 1440px、320px、200% 字体缩放、键盘 Tab 焦点以及深色模式合成背景对比度实测。</p>
      <div class="pager-row">
        <a class="btn" href="#intro">上一篇：设计令牌总览</a>
        <a class="btn btn-primary" href="#quickstart">下一篇：改版对比看板</a>
      </div>
    </section>
  </main>

  <aside class="docs-outline" aria-label="页内大纲">
    <div class="toc-title">本页大纲</div>
    <ul class="toc-list">
      <li><a class="toc-link" href="#intro">体系概述</a></li>
      <li><a class="toc-link" href="#quickstart">快速导出令牌</a></li>
      <li><a class="toc-link" href="#params">CLI 参数规格</a></li>
      <li><a class="toc-link" href="#audit">门禁验收说明</a></li>
    </ul>
  </aside>
</div>

<div id="yfToast" class="toast" role="status" aria-live="polite"></div>
<footer class="site-footer">
  <div class="container">{esc_brand} · 技术文档与 API 指南模板</div>
</footer>
<script>{docs_js}</script>
</body>
</html>
"""


def _render_pricing_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    from _ui_kit._core import _THEME_TOGGLE_JS, _shared_base_css
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)

    plans = spec.get("plans") or [
        {
            "name": "基础版",
            "desc": "面向独立设计师与个人开发者",
            "monthly": 99,
            "annual": 79,
            "featured": False,
            "cta": "启用基础版",
            "points": ["完整 OKLCH 色板与 DTCG 令牌导出", "4 套离线双模式页面骨架", "本地静态与真浏览器审计工具"],
        },
        {
            "name": "专业团队版",
            "desc": "面向多产品线研发与设计系统团队",
            "monthly": 299,
            "annual": 239,
            "featured": True,
            "cta": "选择专业团队版",
            "points": ["包含基础版全部能力", "参考图自动抽色与多品牌主题管理", "改版前后双模式视觉对比看板与 CI 门禁"],
        },
        {
            "name": "企业定制版",
            "desc": "面向高合规与私有化部署组织",
            "monthly": 799,
            "annual": 639,
            "featured": False,
            "cta": "联系顾问评估",
            "points": ["私有化离线组件库与规范定制", "多语种无障碍与 AAA 级对比度保障", "专属架构评审与团队培训支持"],
        },
    ]
    faqs = spec.get("faqs") or [
        ("按年计费与按月计费可以随时切换吗？", "支持。在账单周期结束前随时切换，系统将按剩余天数自动折算差额。"),
        ("导出的设计令牌是否支持 Tailwind CSS v4？", "支持。每次导出都会同步生成标准 W3C DTCG JSON、原生 CSS 变量以及 Tailwind v4 @theme 文件。"),
        ("离线环境下能否完整运行所有审美与无障碍审计？", "可以。所有脚本与模板零外部 CDN 依赖，在内网或完全断网环境下均可完成静态与本地浏览器审计。"),
    ]

    has_custom_plans = bool(spec.get("plans"))
    if production_mode and not has_custom_plans:
        plans = [
            {
                "name": "基础版",
                "desc": "面向独立设计师与个人开发者",
                "monthly": None,
                "annual": None,
                "featured": False,
                "cta": "联系确认报价",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
            {
                "name": "专业团队版",
                "desc": "面向多产品线研发与设计系统团队",
                "monthly": None,
                "annual": None,
                "featured": True,
                "cta": "联系确认报价",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
            {
                "name": "企业定制版",
                "desc": "面向高合规与私有化部署组织",
                "monthly": None,
                "annual": None,
                "featured": False,
                "cta": "联系顾问评估",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
        ]
    plan_cards = []
    for p in plans:
        featured = bool(p.get("featured"))
        pts = "".join(f"<li>{html.escape(str(item))}</li>" for item in p["points"])
        plan_cards.append(
            f'<article class="card plan-card{" plan-featured" if featured else ""}">'
            + ('<span class="badge badge-neutral">待配置方案</span>' if (p.get("monthly") is None or p.get("annual") is None) else ('<span class="badge badge-accent">推荐方案</span>' if featured else '<span class="badge badge-neutral">标准方案</span>'))
            + f'<h2 style="margin-top:12px;font-size:1.375rem;">{html.escape(str(p["name"]))}</h2>'
            + f'<p>{html.escape(str(p["desc"]))}</p>'
            + ('<div class="price-line"><span class="price-num" style="font-size:1.375rem;">待配置真实数据</span></div>' if (p.get("monthly") is None or p.get("annual") is None) else (f'<div class="price-line num"><span class="price-num" data-monthly="{int(p["monthly"])}" data-annual="{int(p["annual"])}">¥{int(p["monthly"])}</span>' + '<span class="price-unit"> / 月</span></div>'))
            + ""
            + f'<ul class="plan-list">{pts}</ul>'
            + f'<button type="button" class="btn{" btn-primary" if featured else ""}" style="width:100%;margin-top:auto;">{html.escape(str(p["cta"]))}</button>'
            + "</article>"
        )

    faq_html = "".join(
        '<details class="faq-item">'
        f'<summary class="faq-summary">{html.escape(str(q))}</summary>'
        f'<p class="faq-answer">{html.escape(str(a))}</p>'
        "</details>"
        for q, a in faqs
    )

    extra_css = """
.pricing-hero { text-align: center; padding: 44px 0 28px; }
.pricing-hero h1 { font-size: clamp(1.85rem, 3.6vw, 2.75rem); }
.pricing-hero p { max-width: 58ch; margin: 0 auto 24px; }
.billing-switch {
  display: inline-grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  padding: 4px;
  border-radius: 12px;
  max-width: 100%;
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
.billing-btn {
  min-height: 44px;
  min-width: 44px;
  padding: 10px 14px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--fg-sec);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}
.billing-btn.active {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
}
.plan-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
  margin-bottom: 40px;
}
.plan-card { display: flex; flex-direction: column; }
.plan-card .badge { align-self: flex-start; width: fit-content; }
.plan-featured { border: 2px solid var(--accent-btn-bg); box-shadow: var(--elevation-md); }
.price-line { margin: 12px 0 18px; }
.price-num { font-size: 2.125rem; font-weight: 700; color: var(--fg); }
.price-unit { font-size: 0.9375rem; color: var(--fg-muted); }
.plan-list { margin: 0 0 24px; padding-left: 20px; color: var(--fg-sec); }
.plan-list li { margin-bottom: 8px; }
.faq-stack { display: flex; flex-direction: column; gap: 12px; margin-top: 16px; }
.faq-item {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 4px 16px;
}
.faq-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  font-weight: 600;
  color: var(--fg);
  cursor: pointer;
  list-style: none;
}
.faq-summary::-webkit-details-marker { display: none; }
.faq-summary::after {
  content: "＋";
  flex: 0 0 auto;
  font-size: 1.125rem;
  font-weight: 700;
  color: var(--accent);
}
.faq-item[open] .faq-summary::after {
  content: "−";
}
.faq-answer { margin: 4px 0 14px; }
"""

    pricing_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var monthlyBtn = document.getElementById('billMonthly');
  var annualBtn = document.getElementById('billAnnual');
  var prices = document.querySelectorAll('.price-num');
  var units = document.querySelectorAll('.price-unit');
  function applyMode(mode) {
    var isAnnual = mode === 'annual';
    if (monthlyBtn) {
      monthlyBtn.classList.toggle('active', !isAnnual);
      monthlyBtn.setAttribute('aria-pressed', !isAnnual ? 'true' : 'false');
    }
    if (annualBtn) {
      annualBtn.classList.toggle('active', isAnnual);
      annualBtn.setAttribute('aria-pressed', isAnnual ? 'true' : 'false');
    }
    prices.forEach(function (el) {
      var val = el.getAttribute(isAnnual ? 'data-annual' : 'data-monthly');
      if (val !== null) el.textContent = '¥' + val;
    });
    units.forEach(function (u) {
      u.textContent = isAnnual ? ' / 月（按年计费）' : ' / 月';
    });
  }
  if (monthlyBtn) monthlyBtn.addEventListener('click', function () { applyMode('monthly'); });
  if (annualBtn) annualBtn.addEventListener('click', function () { applyMode('annual'); });
})();
"""
    )

    from _ui_kit._core import _shared_base_css
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#plans"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="定价页导航">
      <a class="nav-link" href="#plans">方案价格</a>
      <a class="nav-link" href="#matrix">功能对比</a>
      <a class="nav-link" href="#faq">常见问题</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main class="container">
  <section class="pricing-hero">
    <span class="eyebrow">Transparent Pricing</span>
    <h1>{esc_title}</h1>
    <p>{esc_sub}</p>
    <div class="billing-switch" role="group" aria-label="计费周期切换">
      <button type="button" class="billing-btn active" id="billMonthly" aria-pressed="true">按月计费</button>
      <button type="button" class="billing-btn" id="billAnnual" aria-pressed="false">{"按年计费" if (production_mode and not has_custom_plans) else "按年省 20%"}</button>
    </div>
  </section>

  <section id="plans" class="plan-grid" aria-label="方案卡片">
    {"".join(plan_cards)}
  </section>

  <section id="matrix" style="margin-bottom:40px;">
    <h2>完整功能对比矩阵</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>能力项</th><th>基础版</th><th>专业团队版</th><th>企业定制版</th></tr>
        </thead>
        <tbody>
          <tr><td class="cell-desc">W3C DTCG / CSS / Tailwind v4 导出</td><td class="cell-nowrap">支持</td><td class="cell-nowrap">支持</td><td class="cell-nowrap">支持</td></tr>
          <tr><td class="cell-desc">浅/深双模式 WCAG 2.1 自动校准</td><td class="cell-nowrap">AA 级</td><td class="cell-nowrap">AA / AAA 级</td><td class="cell-nowrap">AA / AAA 级</td></tr>
          <tr><td class="cell-desc">参考图抽色与多品牌主题管理</td><td class="cell-nowrap">单品牌</td><td class="cell-nowrap">多品牌</td><td class="cell-nowrap">无上限</td></tr>
          <tr><td class="cell-desc">改版前后视觉对比看板</td><td class="cell-nowrap">基础版</td><td class="cell-nowrap">完整版</td><td class="cell-nowrap">完整版 + CI 集成</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section id="faq">
    <h2>常见问题解答</h2>
    <div class="faq-stack">{faq_html}</div>
  </section>
</main>

<footer class="site-footer">
  <div class="container">{esc_brand} · 透明定价与方案对比模板</div>
</footer>
<script>{pricing_js}</script>
</body>
</html>
"""


_DEFAULT_COPY: dict[str, tuple[str, str]] = {
    "landing": (
        "以出版级秩序构建可审计的现代界面",
        "将 OKLCH 感知均匀色板、W3C DTCG 令牌与双模式无障碍门禁融为一体，让每一次前端交付兼具辨识度与工程可靠性。",
    ),
    "dashboard": (
        "设计系统与前端质量观测台",
        "实时追踪令牌覆盖率、渲染对比度与窄屏重排健康状态。",
    ),
    "docs": (
        "设计令牌与 UI 骨架工程指南",
        "通过单源令牌配置生成生产可用的 CSS 变量、Tailwind v4 主题与离线审阅页面。",
    ),
    "pricing": (
        "清晰克制的团队方案与透明定价",
        "按团队规模灵活选择，所有方案均包含完整离线令牌导出与双模式无障碍保障。",
    ),
}


def scaffold_ui_page(
    template: str,
    out_html: Path,
    *,
    title: str = "",
    subtitle: str = "",
    brand: str = "清禾工坊",
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | None = None,
    font_style: str | None = None,
    spec: dict[str, Any] | None = None,
    design_md_path: Path | str | None = None,
    production_mode: bool = False,
) -> dict[str, Any]:
    """生成 4 套反 AI 味离线单文件 HTML 骨架（landing / dashboard / docs / pricing）。"""
    from _ui_kit._core import UI_TEMPLATES, _resolve_dual_theme
    tpl = str(template or "").strip().lower()
    if tpl not in UI_TEMPLATES:
        raise ValueError(f"未知 UI 模板 {template!r}，可选：{', '.join(UI_TEMPLATES)}")

    spec_data = dict(spec or {})
    default_title, default_sub = _DEFAULT_COPY[tpl]
    final_brand = str(spec_data.get("brand") or brand)
    final_title = str(title or spec_data.get("title") or default_title)
    has_title = bool(title or spec_data.get("title"))
    has_sub = bool(subtitle or spec_data.get("subtitle"))
    final_sub = str(subtitle or spec_data.get("subtitle") or default_sub)
    sample_fields: list[str] = []
    pending_confirmation: list[dict[str, str]] = []
    if not has_title:
        sample_fields.append("title")
    if not has_sub:
        sample_fields.append("subtitle")
    if tpl == "landing":
        if not spec_data.get("metrics"):
            sample_fields.append("metrics")
            pending_confirmation.append({
                "field": "metrics",
                "reason": (
                    "未提供真实指标来源；正式交付模式下已省略 .metric-band 指标带，避免自动填入模板样例数字。"
                    if production_mode
                    else "使用了模板样例业绩指标（42 ms / 100% / 0 依赖），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("features"):
            sample_fields.append("features")
    elif tpl == "dashboard":
        if not spec_data.get("kpis"):
            sample_fields.append("kpis")
            pending_confirmation.append({
                "field": "kpis",
                "reason": (
                    "未提供真实 KPI 数据来源；正式交付模式下已使用「待配置真实数据」占位说明。"
                    if production_mode
                    else "使用了模板样例 KPI 数字（1,284 / 318 ms / 99.6% / 3 项），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("shares"):
            sample_fields.append("shares")
            pending_confirmation.append({
                "field": "shares",
                "reason": (
                    "未提供真实模块占比来源；正式交付模式下已隐藏虚构百分比条。"
                    if production_mode
                    else "使用了模板样例模块占比（42% / 29% / 19% / 10%），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("records"):
            sample_fields.append("records")
            pending_confirmation.append({
                "field": "records",
                "reason": (
                    "未提供真实构建与审计记录；正式交付模式下已展示「待配置真实数据」空态行。"
                    if production_mode
                    else "使用了模板样例发布记录，正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("trend"):
            sample_fields.append("trend")
            pending_confirmation.append({
                "field": "trend",
                "reason": (
                    "未提供真实周度趋势序列；正式交付模式下已隐藏样例趋势折线图。"
                    if production_mode
                    else "使用了模板样例六周趋势曲线数据，正式交付前请替换为真实数据。"
                ),
            })
    elif tpl == "docs":
        if not spec_data.get("sections"):
            sample_fields.append("sections")
    elif tpl == "pricing":
        if not spec_data.get("plans"):
            sample_fields.append("plans")
            pending_confirmation.append({
                "field": "plans",
                "reason": (
                    "未提供真实方案与价格来源；正式交付模式下已使用「待配置真实数据」占位说明并隐藏虚构折扣比例。"
                    if production_mode
                    else "使用了模板样例定价方案（¥99 / ¥299 / ¥799 及按年省 20%），正式交付前请替换为真实定价。"
                ),
            })

    _resolve_fn = globals().get("_resolve_dual_theme") or __getattr__("_resolve_dual_theme")
    bundle = _resolve_fn(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=reference_image,
        font_style=font_style,
        design_md_path=design_md_path,
    )

    renderers = {
        "landing": _render_landing_html,
        "dashboard": _render_dashboard_html,
        "docs": _render_docs_html,
        "pricing": _render_pricing_html,
    }
    html_text = renderers[tpl](bundle, final_title, final_sub, final_brand, spec_data, production_mode=bool(production_mode))
    target = Path(out_html)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_text, encoding="utf-8")

    return {
        "ok": True,
        "template": tpl,
        "output": str(target),
        "palette": bundle["source"],
        "brand": final_brand,
        "design_md": str(design_md_path) if design_md_path is not None else None,
        "title": final_title,
        "production_mode": bool(production_mode),
        "is_sample_copy": len(sample_fields) > 0,
        "sample_fields": sample_fields,
        "pending_confirmation": pending_confirmation,
    }


def _rel_src(target: Path, base_dir: Path) -> str:
    rel = os.path.relpath(str(target.resolve()), str(base_dir.resolve()))
    return quote(Path(rel).as_posix(), safe="/:@!$&'()*+,;=-._~")


def _escape_report_text(raw: str) -> str:
    """转义对比看板中的审计证据文本，并将字面十六进制色码与 Emoji 编码为 HTML 实体，避免看板静态自检误报改版前违规内容。"""
    escaped = html.escape(raw)
    escaped = re.sub(r"#([0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)\b", r"&#35;\1", escaped)
    return re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", lambda m: f"&#x{ord(m.group(0)):X};", escaped)


def _render_compare_html(
    bundle: dict[str, Any],
    *,
    title: str,
    before_html: Path,
    after_html: Path,
    out_dir: Path,
    before_static: dict[str, Any],
    after_static: dict[str, Any],
    before_rendered: dict[str, Any],
    after_rendered: dict[str, Any],
) -> str:
    esc_title = html.escape(title)
    b_se, a_se = int(before_static["error_count"]), int(after_static["error_count"])
    b_sw, a_sw = int(before_static["warning_count"]), int(after_static["warning_count"])
    b_re, a_re = int(before_rendered["error_count"]), int(after_rendered["error_count"])
    b_rw, a_rw = int(before_rendered["warning_count"]), int(after_rendered["warning_count"])

    kpi_items = (
        ("静态审计错误", b_se, a_se),
        ("静态审计警告", b_sw, a_sw),
        ("渲染审计错误", b_re, a_re),
        ("渲染审计警告", b_rw, a_rw),
    )
    kpi_cards = []
    for label, bv, av in kpi_items:
        tone = "pass" if av == 0 else ("warn" if av < bv else "fail")
        kpi_cards.append(
            '<article class="card">'
            f'<div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value num">{bv} → {av}</div>'
            f'<span class="badge badge-{tone}">{"已清零" if av == 0 else f"变化 {av - bv:+d}"}</span>'
            "</article>"
        )

    shots_before = out_dir / "shots_before"
    shots_after = out_dir / "shots_after"
    shot_pairs = (
        ("浅色桌面 1440px", "desktop-1440.png", "shot-frame-desktop"),
        ("深色桌面 1440px", "desktop-1440-dark.png", "shot-frame-desktop"),
        ("窄屏移动 320px", "narrow-320.png", "shot-frame-mobile"),
    )
    compare_sections: list[str] = []
    for sec_label, fname, frame_cls in shot_pairs:
        b_img = shots_before / fname
        a_img = shots_after / fname
        b_src = html.escape(_rel_src(b_img, out_dir), quote=True) if b_img.is_file() else ""
        a_src = html.escape(_rel_src(a_img, out_dir), quote=True) if a_img.is_file() else ""
        compare_sections.append(
            '<section class="card compare-block">'
            f'<h3 style="margin-bottom:14px;">{html.escape(sec_label)}</h3>'
            '<div class="pair-grid">'
            '<figure class="shot-card">'
            '<figcaption class="shot-cap"><span>改版前</span><span class="badge badge-fail">Before</span></figcaption>'
            + (
                f'<button type="button" class="shot-btn" data-src="{b_src}" data-label="{html.escape(sec_label)} · 改版前">'
                f'<span class="shot-frame {frame_cls}"><img src="{b_src}" alt="{html.escape(sec_label)} 改版前截图" style="aspect-ratio:16/10;"></span>'
                '<span class="shot-hint">点击灯箱查看全页长图</span></button>'
                if b_src else '<div class="shot-empty">无截图</div>'
            )
            + "</figure>"
            '<figure class="shot-card">'
            '<figcaption class="shot-cap"><span>改版后</span><span class="badge badge-pass">After</span></figcaption>'
            + (
                f'<button type="button" class="shot-btn" data-src="{a_src}" data-label="{html.escape(sec_label)} · 改版后">'
                f'<span class="shot-frame {frame_cls}"><img src="{a_src}" alt="{html.escape(sec_label)} 改版后截图" style="aspect-ratio:16/10;"></span>'
                '<span class="shot-hint">点击灯箱查看全页长图</span></button>'
                if a_src else '<div class="shot-empty">无截图</div>'
            )
            + "</figure>"
            "</div></section>"
        )

    before_all = list(before_static.get("findings", [])) + list(before_rendered.get("findings", []))
    after_all = list(after_static.get("findings", [])) + list(after_rendered.get("findings", []))
    before_total = b_se + b_sw + b_re + b_rw
    after_total = a_se + a_sw + a_re + a_rw
    resolved_total = max(0, before_total - after_total)

    before_groups: dict[tuple[str, str], dict[str, Any]] = {}
    for f in before_all:
        key = (str(f.get("code", "")), str(f.get("rule", "")))
        if key not in before_groups:
            before_groups[key] = {"count": 0, "evidence": str(f.get("evidence", ""))}
        before_groups[key]["count"] += 1

    after_groups: dict[tuple[str, str], dict[str, Any]] = {}
    for f in after_all:
        key = (str(f.get("code", "")), str(f.get("rule", "")))
        if key not in after_groups:
            after_groups[key] = {"count": 0, "evidence": str(f.get("evidence", ""))}
        after_groups[key]["count"] += 1

    rows_html: list[str] = []
    for (code, rule), info in before_groups.items():
        b_cnt = int(info["count"])
        a_cnt = int(after_groups.get((code, rule), {}).get("count", 0))
        resolved = a_cnt == 0
        badge_cls = "badge-pass" if resolved else "badge-fail"
        status_txt = "已修复" if resolved else (f"仍存在 (×{a_cnt})" if a_cnt > 1 else "仍存在")
        code_suffix = f' <span class="badge badge-neutral num">×{b_cnt}</span>' if b_cnt > 1 else ""
        rows_html.append(
            "<tr>"
            f'<td class="num cell-nowrap">{html.escape(rule)}</td>'
            f'<td class="cell-nowrap"><code>{html.escape(code)}</code>{code_suffix}</td>'
            f'<td class="cell-desc">{_escape_report_text(str(info["evidence"]))}</td>'
            f'<td class="cell-nowrap"><span class="badge {badge_cls}">{status_txt}</span></td>'
            "</tr>"
        )
    for (code, rule), info in after_groups.items():
        if (code, rule) in before_groups:
            continue
        a_cnt = int(info["count"])
        code_suffix = f' <span class="badge badge-neutral num">×{a_cnt}</span>' if a_cnt > 1 else ""
        rows_html.append(
            "<tr>"
            f'<td class="num cell-nowrap">{html.escape(rule)}</td>'
            f'<td class="cell-nowrap"><code>{html.escape(code)}</code>{code_suffix}</td>'
            f'<td class="cell-desc">{_escape_report_text(str(info["evidence"]))}</td>'
            '<td class="cell-nowrap"><span class="badge badge-warn">改版后残留</span></td>'
            "</tr>"
        )
    if not rows_html:
        rows_html.append('<tr><td colspan="4">改版前后均未检出违规条目。</td></tr>')

    extra_css = """
.cmp-hero { padding: 28px 0 20px; }
.cmp-hero h1 { font-size: clamp(1.5rem, 3vw, 2.25rem); }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.kpi-label { font-size: 0.875rem; color: var(--fg-muted); }
.kpi-value { font-size: 1.75rem; font-weight: 700; color: var(--fg); margin: 6px 0 10px; }
.compare-stack { display: flex; flex-direction: column; gap: 20px; margin-bottom: 28px; }
.pair-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
}
.shot-card { margin: 0; display: flex; flex-direction: column; gap: 10px; }
.shot-cap { display: flex; justify-content: space-between; align-items: center; font-weight: 600; color: var(--fg); }
.shot-btn {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  min-width: 44px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  color: var(--fg);
  text-align: center;
  cursor: zoom-in;
}
.shot-frame {
  display: block;
  width: 100%;
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg);
}
.shot-frame-desktop {
  aspect-ratio: 16 / 10;
}
.shot-frame-mobile {
  width: min(260px, 100%);
  aspect-ratio: 9 / 16;
  margin: 0 auto;
}
.shot-frame img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: top left;
  display: block;
}
.shot-hint {
  display: block;
  font-size: 0.8125rem;
  color: var(--fg-muted);
}
.shot-empty { padding: 28px; text-align: center; color: var(--fg-muted); border: 1px dashed var(--border-strong); border-radius: var(--radius-md); }
.lightbox-img { width: 100%; height: auto; border-radius: var(--radius-sm); }
.rules-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}
.rules-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  max-width: 100%;
}
.rules-delta {
  font-size: 0.875rem;
  color: var(--fg-sec);
  font-variant-numeric: tabular-nums;
}
"""

    cmp_js = (
        __getattr__("_THEME_TOGGLE_JS")
        + """
(function () {
  var dlg = document.getElementById('cmpLightbox');
  var img = document.getElementById('cmpLightboxImg');
  var cap = document.getElementById('cmpLightboxTitle');
  var closeBtn = document.getElementById('cmpLightboxClose');
  document.querySelectorAll('.shot-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (!dlg || !img || !dlg.showModal) return;
      img.src = btn.getAttribute('data-src') || '';
      img.alt = btn.getAttribute('data-label') || '截图预览';
      if (cap) cap.textContent = btn.getAttribute('data-label') || '截图预览';
      dlg.showModal();
    });
  });
  if (closeBtn && dlg) {
    closeBtn.addEventListener('click', function () { dlg.close(); });
  }
})();
"""
    )

    from _ui_kit._core import _shared_base_css
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">对</span><span>{esc_title}</span></a>
    <div class="nav-group">
      <a class="nav-link" href="#visuals">视觉对比</a>
      <a class="nav-link" href="#rules">门禁核销</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </div>
  </div>
</header>

<main id="top" class="container">
  <section class="cmp-hero">
    <span class="eyebrow">Before / After Dual-Mode Visual Audit</span>
    <h1>{esc_title}</h1>
    <p>改版前目标：<code>{html.escape(before_html.name)}</code> · 改版后目标：<code>{html.escape(after_html.name)}</code></p>
  </section>

  <section class="kpi-grid" aria-label="改版前后核心指标变化">
    {"".join(kpi_cards)}
  </section>

  <section id="visuals" class="compare-stack" aria-label="双模式多视口截图对比">
    {"".join(compare_sections)}
  </section>

  <section id="rules" class="card">
    <div class="rules-head">
      <h2 style="font-size:1.25rem;margin:0;">门禁核销明细表</h2>
      <div class="rules-summary">
        <span class="badge badge-pass">累计核销 {resolved_total} 项</span>
        <span class="rules-delta">改版前 {before_total} 项 → 改版后 {after_total} 项</span>
      </div>
    </div>
    <div class="table-wrap">
      <table class="table-compare">
        <thead><tr><th>规则</th><th>检查项代码</th><th>检出证据</th><th>核销状态</th></tr></thead>
        <tbody>{"".join(rows_html)}</tbody>
      </table>
    </div>
  </section>
</main>

<dialog id="cmpLightbox" class="yf-dialog" aria-labelledby="cmpLightboxTitle">
  <div class="dialog-head">
    <h3 id="cmpLightboxTitle" style="margin:0;">截图放大预览</h3>
    <button type="button" class="btn" id="cmpLightboxClose">关闭</button>
  </div>
  <div class="dialog-body">
    <img id="cmpLightboxImg" class="lightbox-img" src="" alt="">
  </div>
</dialog>

<footer class="site-footer">
  <div class="container">yf-design 离线网页改版前后视觉诊断与对比看板</div>
</footer>
<script>{cmp_js}</script>
</body>
</html>
"""


def build_redesign_compare(
    before_html: Path,
    after_html: Path,
    out_dir: Path,
    *,
    title: str = "网页视觉诊断与改版前后对比报告",
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | None = None,
) -> dict[str, Any]:
    """对改版前后 HTML 执行静态 + 浅/深真渲染审计，生成离线交互式对比看板。"""
    import ui_audit

    before_path = Path(before_html).resolve()
    after_path = Path(after_html).resolve()
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    before_static = ui_audit.audit_paths([before_path])
    after_static = ui_audit.audit_paths([after_path])
    before_rendered = ui_audit.audit_rendered_html(
        before_path,
        out_dir=target_dir / "shots_before",
        check_dark=True,
    )
    after_rendered = ui_audit.audit_rendered_html(
        after_path,
        out_dir=target_dir / "shots_after",
        check_dark=True,
    )

    _resolve_fn = globals().get("_resolve_dual_theme") or __getattr__("_resolve_dual_theme")
    bundle = _resolve_fn(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=reference_image,
    )
    compare_html = target_dir / "ui_compare.html"
    compare_html.write_text(
        _render_compare_html(
            bundle,
            title=title,
            before_html=before_path,
            after_html=after_path,
            out_dir=target_dir,
            before_static=before_static,
            after_static=after_static,
            before_rendered=before_rendered,
            after_rendered=after_rendered,
        ),
        encoding="utf-8",
    )

    summary = {
        "ok": True,
        "title": title,
        "palette": bundle["source"],
        "before": {
            "html": str(before_path),
            "static": before_static,
            "rendered": {
                "ok": before_rendered["ok"],
                "error_count": before_rendered["error_count"],
                "warning_count": before_rendered["warning_count"],
                "findings": before_rendered["findings"],
                "dark_mode_responded": before_rendered["metrics"].get("dark_mode_responded"),
            },
        },
        "after": {
            "html": str(after_path),
            "static": after_static,
            "rendered": {
                "ok": after_rendered["ok"],
                "error_count": after_rendered["error_count"],
                "warning_count": after_rendered["warning_count"],
                "findings": after_rendered["findings"],
                "dark_mode_responded": after_rendered["metrics"].get("dark_mode_responded"),
            },
        },
        "delta": {
            "static_errors": after_static["error_count"] - before_static["error_count"],
            "static_warnings": after_static["warning_count"] - before_static["warning_count"],
            "rendered_errors": after_rendered["error_count"] - before_rendered["error_count"],
            "rendered_warnings": after_rendered["warning_count"] - before_rendered["warning_count"],
        },
        "files": {
            "compare_html": str(compare_html),
            "compare_json": str(target_dir / "ui_compare.json"),
        },
    }
    write_json(target_dir / "ui_compare.json", summary)
    return summary


def main(argv: list[str] | None = None) -> int:
    UI_TEMPLATES = ("landing", "dashboard", "docs", "pricing")
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design UI 审美设计系统工具箱：W3C DTCG 多端令牌、React/Vue 3 无障碍组件套件、离线交互文档站与改版前后对比看板"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_tok = sub.add_parser("tokens", help="导出 W3C DTCG JSON、CSS 变量、Tailwind v4、多端令牌与离线规范书")
    p_tok.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_tok.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_tok.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_tok.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_tok.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_tok.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_tok.add_argument("--font-style", help="字体预设名")
    p_tok.add_argument("--brand", default="清禾设计系统", help="品牌或系统名称")
    p_tok.add_argument("--formats", help="多端令牌格式（逗号分隔：scss,figma,swift,android 或 all）")
    p_tok.add_argument("--react", action="store_true", help="一并导出生产级 React + TypeScript 无障碍组件套件与 preview.html")
    p_tok.add_argument("--vue", action="store_true", help="一并导出生产级 Vue 3 无障碍组件套件与 vue-preview.html")
    p_tok.add_argument("--docs", action="store_true", help="一并导出离线交互式 Design System 文档站（design-system-docs.html）")
    p_tok.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_rk = sub.add_parser("react-kit", help="导出生产级 React + TypeScript 无障碍组件套件与离线预览页")
    p_rk.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_rk.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_rk.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_rk.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_rk.add_argument("--brand", default="YF Design System", help="品牌或系统名称")
    p_rk.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_vk = sub.add_parser("vue-kit", help="导出生产级 Vue 3 <script setup lang='ts'> 无障碍组件套件与离线预览页")
    p_vk.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_vk.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_vk.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_vk.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_vk.add_argument("--brand", default="YF Design System", help="品牌或系统名称")
    p_vk.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_docs = sub.add_parser("docs", help="导出全部多端令牌与离线交互式 Design System 文档站")
    p_docs.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_docs.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_docs.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_docs.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_docs.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_docs.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_docs.add_argument("--font-style", help="字体预设名")
    p_docs.add_argument("--brand", default="清禾设计系统", help="品牌或系统名称")
    p_docs.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_wc = sub.add_parser("web-components", help="导出零框架原生 Web Components（Shadow DOM）组件库与离线演示页")
    p_wc.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_wc.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_wc.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_wc.add_argument("--brand", default="yf-design", help="品牌或系统名称")
    p_wc.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_scf = sub.add_parser("scaffold", help="生成反 AI 味离线双模式 UI 页面骨架")
    p_scf.add_argument("template", choices=UI_TEMPLATES, help="页面骨架模板名")
    p_scf.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")
    p_scf.add_argument("--title", default="", help="页面主标题")
    p_scf.add_argument("--subtitle", default="", help="页面副标题")
    p_scf.add_argument("--brand", default="清禾工坊", help="品牌名称")
    p_scf.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_scf.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_scf.add_argument("--reference-image", type=Path, help="标杆参考图路径")
    p_scf.add_argument("--font-style", help="字体预设名")
    p_scf.add_argument("--design-md", type=Path, default=None, help="可选：DESIGN.md 规范文件路径（直驱双模式主题令牌与字体栈）")
    p_scf.add_argument("--spec", type=Path, help="可选：JSON 内容覆盖文件")
    p_scf.add_argument(
        "--production",
        action="store_true",
        help="正式交付模式：缺失真实来源的样例业绩指标不自动填入模板数字，改为隐藏并列入待确认清单",
    )
    p_scf.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_cmp = sub.add_parser("compare", help="对改版前后 HTML 执行双层审计并生成对比看板")
    p_cmp.add_argument("before", type=Path, help="改版前 HTML 文件路径")
    p_cmp.add_argument("after", type=Path, help="改版后 HTML 文件路径")
    p_cmp.add_argument("--out-dir", type=Path, required=True, help="对比看板输出目录")
    p_cmp.add_argument("--title", default="网页视觉诊断与改版前后对比报告", help="报告标题")
    p_cmp.add_argument("--palette", default="warm-editorial", help="看板色板名")
    p_cmp.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_em = sub.add_parser("email", help="生成 MJML 级跨客户端安全响应式邮件 HTML")
    p_em.add_argument("--spec", type=Path, help="可选：JSON 邮件内容配置")
    p_em.add_argument("--brand", help="品牌名称")
    p_em.add_argument("--title", help="邮件主标题")
    p_em.add_argument("--lead", help="邮件导语")
    p_em.add_argument("--cta-label", help="主按钮文案")
    p_em.add_argument("--cta-url", help="主按钮链接")
    p_em.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_em.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_em.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_em.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")
    p_em.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_ct = sub.add_parser("compile-tokens", help="Style Dictionary 级六端 W3C DTCG 令牌编译器（支持别名解析与环路检测）")
    p_ct.add_argument("input", type=Path, help="输入 W3C DTCG JSON 路径")
    p_ct.add_argument("--out-dir", type=Path, required=True, help="六端编译产物输出目录")
    p_ct.add_argument("--brand", default="Studio", help="品牌名称")
    p_ct.add_argument("--formats", help="输出格式（逗号分隔：css,tailwind,scss,figma,swift,android 或 all）")
    p_ct.add_argument("--audit-contrast", action="store_true", help="编译前执行 DTCG 左移无障碍对比度审计")
    p_ct.add_argument("--fix-contrast", action="store_true", help="审计并启用 OKLCH 色相保持自动修复后编译")
    p_ct.add_argument("--contrast-level", choices=("AA", "AAA"), default="AA", help="无障碍对比度目标等级")
    p_ct.add_argument("--sarif", type=Path, default=None, help="SARIF 2.1.0 CI 报告输出路径")
    p_ct.add_argument("--output-references", action="store_true", help="在 CSS/SCSS 产物中保留语义引用链（var(--...)/$...）")
    p_ct.add_argument("--context", default=None, help="W3C DTCG 2025.10 Resolver 上下文（如 theme=dark,brand=celadon）")
    p_ct.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_at = sub.add_parser("audit-tokens", help="W3C DTCG 令牌左移无障碍门禁、OKLCH 自动修复、SARIF 2.1.0 与对比看板")
    p_at.add_argument("input", type=Path, help="输入 W3C DTCG JSON 路径")
    p_at.add_argument("--out-dir", type=Path, default=None, help="产物输出目录（HTML 看板/SARIF/tokens.fixed.json）")
    p_at.add_argument("--level", choices=("AA", "AAA"), default="AA", help="WCAG 目标等级")
    p_at.add_argument("--min-apca-body", type=float, default=60.0, help="正文 APCA |Lc| 门槛")
    p_at.add_argument("--min-apca-large", type=float, default=45.0, help="大字/状态色 APCA |Lc| 门槛")
    p_at.add_argument("--fix", action="store_true", help="启用 OKLCH 色相保持自动修复并写出 tokens.fixed.json")
    p_at.add_argument("--sarif", type=Path, default=None, help="SARIF 2.1.0 报告输出路径")
    p_at.add_argument("--pairs-json", type=Path, default=None, help="显式追加/覆盖配对 JSON 文件路径")
    p_at.add_argument("--no-html", action="store_true", help="跳过离线 HTML 对比看板生成")
    p_at.add_argument("--strict", action="store_true", help="门禁未通过时返回退出码 1")
    p_at.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_st = sub.add_parser("states", help="导出 Radix/shadcn 级企业 6 状态交互矩阵套件与三端组件源码")
    p_st.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_st.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_st.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_st.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_st.add_argument("--brand", default="Studio", help="品牌名称")
    p_st.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_pg = sub.add_parser("playground", help="生成离线 Storybook-lite 交互式组件演练场（playground.html）")
    p_pg.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_pg.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_pg.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_pg.add_argument("--brand", default="yf-design", help="品牌或系统名称")
    p_pg.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_bs = sub.add_parser("brief-site", help="从品牌简报（JSON/MD）一键生成三页联动离线站点并执行跨页一致性审计")
    p_reg = sub.add_parser("registry", help="导出 Shadcn Registry JSON 与 CSS 容器查询（@container）组件包")
    p_reg.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_reg.add_argument("--palette", default="celadon-craft", help="预设色板名")
    p_reg.add_argument("--seed", default=None, help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_reg.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_reg.add_argument("--brand", default="yf-design", help="品牌或系统名称")
    p_reg.add_argument("--components", default=None, help="逗号分隔的组件子集（默认导出全部 6 个组件）")
    p_reg.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_mb = sub.add_parser("multi-brand", help="生成 3 层多品牌 OKLCH 主题矩阵（core -> semantic -> brand-override）与离线预览")
    p_mb.add_argument("--brands", default=None, help="逗号分隔品牌定义，如 celadon:#1F5E51,amber:#B45309,indigo:#1E3A8A")
    p_mb.add_argument("--spec", type=Path, default=None, help="可选：品牌矩阵 JSON 配置文件路径")
    p_mb.add_argument("--out-dir", type=Path, required=True, help="多品牌主题产物输出目录")
    p_mb.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_bs.add_argument("brief", type=Path, help="品牌简报路径（.json 或 .md）")
    p_bs.add_argument("--out-dir", type=Path, required=True, help="三页站点输出目录")
    p_bs.add_argument("--palette", default=None, help="预设色板名（覆盖简报）")
    p_bs.add_argument("--seed", default=None, help="单种子色 #RRGGBB（覆盖简报，启用动态 OKLCH 主题）")
    p_bs.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_bs.add_argument("--design-md", type=Path, default=None, help="可选：DESIGN.md 规范文件路径（直驱三页站点双模式主题令牌与字体栈）")
    p_bs.add_argument("--allow-sample", action="store_true", help="允许使用示例数据（关闭 production_mode）")
    p_bs.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_dmd = sub.add_parser("design-md", help="Google DESIGN.md 双向互通、11 规则校验、双版本 diff 与源码/渲染页反推")
    p_dmd.add_argument("action", choices=("export", "import", "lint", "diff", "extract"), help="操作类型")
    p_dmd.add_argument("--input", type=Path, default=None, help="输入文件路径或目录")
    p_dmd.add_argument("--after", type=Path, default=None, help="diff 模式下新版 DESIGN.md 文件路径")
    p_dmd.add_argument("--out", type=Path, default=None, help="输出文件路径")
    p_dmd.add_argument("--palette", default="warm-editorial", help="导出预设色板名")
    p_dmd.add_argument("--seed", default=None, help="导出单种子色 #RRGGBB")
    p_dmd.add_argument("--name", default=None, help="设计系统名称")
    p_dmd.add_argument("--render", action="store_true", help="extract 模式启用本地 HTML 渲染页计算样式探测")
    p_dmd.add_argument("--sarif", type=Path, default=None, help="lint 模式 SARIF 2.1.0 报告输出路径")
    p_dmd.add_argument("--strict", action="store_true", help="严格门禁：lint 有警告或 diff 有回归时返回退出码 1")
    p_dmd.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")
    p_dmd.add_argument("--compact", action="store_true", help="精简输出模式")

    args = parser.parse_args(argv)
    if args.cmd == "tokens":
        from _ui_kit._core import _normalize_token_formats, export_design_tokens
        parsed_formats = _normalize_token_formats(args.formats) if args.formats else None
        if args.react and not args.vue and not args.docs and not parsed_formats and not args.seed:
            from _ui_kit.frameworks import export_react_kit
            res = export_react_kit(
                args.out_dir,
                palette_name=args.palette,
                accent_hex=args.accent,
                reference_image=args.reference_image,
                brand_name=args.brand,
            )
            res["files"]["design_system_html"] = str(Path(args.out_dir).resolve() / "design-system.html")
        else:
            res = export_design_tokens(
                args.out_dir,
                palette_name=args.palette,
                accent_hex=args.accent,
                reference_image=args.reference_image,
                font_style=args.font_style,
                brand_name=args.brand,
                formats=parsed_formats,
                seed_hex=args.seed,
                seed_scheme=args.seed_scheme,
            )
            if args.react:
                from _ui_kit.frameworks import export_react_kit
                rk = export_react_kit(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    brand_name=args.brand,
                )
                res["files"].update(rk["files"])
                res["components"] = rk["components"]
            if args.vue:
                from _ui_kit.frameworks import export_vue_kit
                vk = export_vue_kit(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    brand_name=args.brand,
                )
                res["files"].update(vk["files"])
                res["vue_components"] = vk["components"]
            if args.docs:
                from _ui_kit.showcase import export_design_system_docs
                dk = export_design_system_docs(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    font_style=args.font_style,
                    brand_name=args.brand,
                    seed_hex=args.seed,
                    seed_scheme=args.seed_scheme,
                )
                res["files"].update(dk["files"])
    elif args.cmd == "react-kit":
        from _ui_kit.frameworks import export_react_kit
        res = export_react_kit(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            brand_name=args.brand,
        )
    elif args.cmd == "vue-kit":
        from _ui_kit.frameworks import export_vue_kit
        res = export_vue_kit(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            brand_name=args.brand,
        )
    elif args.cmd == "docs":
        from _ui_kit.showcase import export_design_system_docs
        res = export_design_system_docs(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            font_style=args.font_style,
            brand_name=args.brand,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
        )
    elif args.cmd == "web-components":
        from _ui_kit.frameworks import export_web_components
        res = export_web_components(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            brand_name=args.brand,
        )
    elif args.cmd == "scaffold":
        spec_obj = read_json(args.spec) if args.spec else None
        res = scaffold_ui_page(
            args.template,
            args.out,
            title=args.title,
            subtitle=args.subtitle,
            brand=args.brand,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            font_style=args.font_style,
            spec=spec_obj,
            production_mode=bool(args.production),
            design_md_path=args.design_md,
        )
    elif args.cmd == "email":
        spec_obj = read_json(args.spec) if args.spec else {}
        if not isinstance(spec_obj, dict):
            raise ValueError("--spec 必须是 JSON 对象。")
        if args.brand:
            spec_obj["brand"] = args.brand
        if args.title:
            spec_obj["title"] = args.title
        if args.lead:
            spec_obj["lead"] = args.lead
        if args.cta_label:
            spec_obj["cta_label"] = args.cta_label
        if args.cta_url:
            spec_obj["cta_url"] = args.cta_url
        from _ui_kit.dtcg_compiler import build_responsive_email
        res = build_responsive_email(
            spec_obj,
            args.out,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
        )
    elif args.cmd == "compile-tokens":
        from _ui_kit.dtcg_compiler import compile_dtcg_tokens
        res_contexts: dict[str, str] | None = None
        if args.context:
            res_contexts = {}
            for chunk in str(args.context).split(","):
                item = chunk.strip()
                if not item:
                    continue
                if "=" not in item:
                    raise ValueError(f"Invalid --context entry {item!r}; expected 'modifier=value'.")
                ck, cv = item.split("=", 1)
                res_contexts[ck.strip()] = cv.strip()
        res = compile_dtcg_tokens(
            args.input,
            args.out_dir,
            brand_name=args.brand,
            formats=args.formats,
            audit_contrast=bool(args.audit_contrast),
            fix_contrast=bool(args.fix_contrast),
            contrast_level=args.contrast_level,
            output_references=bool(args.output_references),
            sarif_out=args.sarif,
            resolver_contexts=res_contexts,
        )
    elif args.cmd == "audit-tokens":
        from _ui_kit.dtcg_contrast import audit_dtcg_contrast
        res = audit_dtcg_contrast(
            args.input,
            out_dir=args.out_dir,
            level=args.level,
            min_apca_body=args.min_apca_body,
            min_apca_large=args.min_apca_large,
            fix=bool(args.fix),
            sarif_out=args.sarif,
            pairs_json=args.pairs_json,
            report_html=(not args.no_html),
            strict=bool(args.strict),
        )
    elif args.cmd == "states":
        from _ui_kit.showcase import export_state_matrix
        res = export_state_matrix(
            args.out_dir,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
            brand_name=args.brand,
        )
    elif args.cmd == "brief-site":
        from _ui_kit.brief_site import build_brief_site
        res = build_brief_site(
            args.brief,
            args.out_dir,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
            production_mode=(not args.allow_sample),
            design_md_path=args.design_md,
        )
    elif args.cmd == "registry":
        comp_list = (
            [c.strip() for c in str(args.components).split(",") if c.strip()]
            if args.components
            else None
        )
        from _ui_kit.registry import build_shadcn_registry
        res = build_shadcn_registry(
            args.out_dir,
            palette_name=args.palette,
            seed=args.seed,
            seed_scheme=args.seed_scheme,
            brand=args.brand,
            components=comp_list,
        )
    elif args.cmd == "multi-brand":
        from _ui_kit.multi_brand import build_multi_brand_matrix, parse_brands_arg
        if args.spec:
            raw_spec = read_json(args.spec)
            brand_entries = raw_spec.get("brands", raw_spec) if isinstance(raw_spec, dict) else raw_spec
        elif args.brands:
            brand_entries = parse_brands_arg(args.brands)
        else:
            raise ValueError("multi-brand requires either --brands or --spec.")
        res = build_multi_brand_matrix(brand_entries, args.out_dir)
    elif args.cmd == "playground":
        from _ui_kit.showcase import build_component_playground
        res = build_component_playground(
            args.out_dir,
            palette_name=args.palette,
            brand_name=args.brand,
            seed=args.seed,
        )
    elif args.cmd == "design-md":
        from _ui_kit.design_md import (
            design_md_to_dtcg,
            diff_design_md,
            export_design_md,
            extract_design_md,
            lint_design_md,
        )

        exit_code = 0
        if args.action == "export":
            md_text = export_design_md(
                args.input if args.input is not None else None,
                name=args.name,
                palette_name=args.palette,
                seed=args.seed,
            )
            out_str: str | None = None
            if args.out is not None:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                args.out.write_text(md_text, encoding="utf-8")
                out_str = str(args.out.resolve())
            res = {"ok": True, "action": "export", "out": out_str, "bytes": len(md_text.encode("utf-8"))}
            if not args.compact and out_str is None:
                res["markdown"] = md_text
        elif args.action == "import":
            if args.input is None:
                raise ValueError("design-md import 需要通过 --input 指定 DESIGN.md 文件路径。")
            dtcg_doc = design_md_to_dtcg(args.input.read_text(encoding="utf-8"))
            out_str = None
            if args.out is not None:
                args.out.parent.mkdir(parents=True, exist_ok=True)
                write_json(args.out, dtcg_doc)
                out_str = str(args.out.resolve())
            res = {"ok": True, "action": "import", "out": out_str, "domains": sorted(k for k in dtcg_doc if not k.startswith("$"))}
            if not args.compact and out_str is None:
                res["dtcg"] = dtcg_doc
        elif args.action == "lint":
            if args.input is None:
                raise ValueError("design-md lint 需要通过 --input 指定 DESIGN.md 文件路径。")
            lint_res = lint_design_md(
                args.input.read_text(encoding="utf-8"),
                base_dir=args.input.resolve().parent,
                sarif_out=args.sarif,
                source_file=str(args.input),
            )
            res = lint_res
            if args.compact:
                res = {
                    "ok": lint_res["ok"],
                    "summary": lint_res["summary"],
                    "finding_codes": [f["code"] for f in lint_res["findings"]],
                    "sarif_out": lint_res["sarif_out"],
                }
            if lint_res["summary"]["errors"] > 0 or (args.strict and lint_res["summary"]["warnings"] > 0):
                exit_code = 1
        elif args.action == "diff":
            if args.input is None or args.after is None:
                raise ValueError("design-md diff 需要通过 --input 和 --after 指定两版 DESIGN.md 文件路径。")
            res = diff_design_md(
                args.input.read_text(encoding="utf-8"),
                args.after.read_text(encoding="utf-8"),
            )
            if args.strict and res["regression"]:
                exit_code = 1
        else:  # extract
            if args.input is None:
                raise ValueError("design-md extract 需要通过 --input 指定目标文件或目录。")
            ext_res = extract_design_md(
                args.input,
                render=bool(args.render),
                name=args.name,
                out_path=args.out,
            )
            res = ext_res
            if args.compact:
                res = {
                    "ok": ext_res["ok"],
                    "extracted_from": ext_res["extracted_from"],
                    "out_path": ext_res["out_path"],
                    "summary": ext_res["summary"],
                }

        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        elif args.action == "export" and args.out is None and not args.compact:
            print(res.get("markdown", ""))
        else:
            print(f"[OK] ui-kit design-md {args.action} 完成")
        return exit_code
    else:
        res = build_redesign_compare(
            args.before,
            args.after,
            args.out_dir,
            title=args.title,
            palette_name=args.palette,
        )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] ui-kit {args.cmd} 完成")
    if args.cmd == "audit-tokens" and args.strict and not res["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
