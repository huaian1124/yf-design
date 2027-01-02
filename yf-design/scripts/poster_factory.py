"""yf-design v3.7.0 高审美零 Tailwind 响应式海报与多平台社媒封面工厂。"""
from __future__ import annotations

import argparse
import base64
from contextlib import nullcontext
import html
import json
import importlib
from pathlib import Path
import re
import sys
# tempfile imported lazily on demand
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

# Heavy stdlib/sibling imports are loaded lazily via PEP 562 __getattr__ and in-function imports.
_TEMPLATE_KEYS: tuple[str, ...] = ("academic-poster", "event-poster", "product-launch", "recruit-poster", "social-cover")
_SVG_STYLES: tuple[str, ...] = ("hexagon", "monogram", "circle-badge", "minimal-grid", "diamond", "golden-spiral", "interlock-knot", "bauhaus-grid", "architect-arch", "prism-fold", "seal-stamp", "orbital-ring")
VDP_TEMPLATES: tuple[str, ...] = ("conference-badge", "certificate", "sku-price-tag", "vip-invite")
import palette
# poster imported lazily on demand
# qr_svg imported lazily on demand


_CORE_LAZY_EXPORTS: tuple[str, ...] = (
    "PLATFORM_ALIASES",
    "TEMPLATES",
    "VDP_TEMPLATES",
    "_XML_DECL_RE",
    "_strip_xml_decl",
    "_set_svg_dimensions",
    "_ensure_contrast",
    "resolve_poster_theme",
    "_build_inline_qr_svg",
    "_pick_accent_button_colors",
    "_build_inline_brand_svg",
    "_esc",
    "_image_to_data_uri",
    "_namespace_chart_svg",
    "_render_embedded_editorial_chart",
    "_collect_prepress_swatches",
    "_normalize_meta",
    "_normalize_metric_item",
    "_normalize_metrics",
    "_base_document",
    "_build_studio_backdrop",
    "_adapt_cta_without_qr",
    "_split_highlight_item",
)
_CAMPAIGN_LAZY_EXPORTS: tuple[str, ...] = (
    "_clip_campaign_text",
    "_resolve_campaign_colors",
    "_campaign_color_vars_css",
    "_render_campaign_wechat_header",
    "_render_campaign_video_cover",
    "_render_campaign_social_square",
    "_render_campaign_mobile_story",
    "_load_overview_font",
    "_build_campaign_overview",
    "run_campaign_pipeline",
)
_SPOT_LAZY_EXPORTS: tuple[str, ...] = (
    "SPOT_PRESETS",
    "build_spot_overprint_pdf",
    "inspect_spot_channels",
    "load_spot_regions_json",
)
_VDP_LAZY_EXPORTS: tuple[str, ...] = (
    "_VDP_SPECS",
    "_default_vdp_records",
    "_load_vdp_records",
    "_vdp_pick",
    "_build_vdp_qr_svg",
    "_vdp_common_css",
    "_render_vdp_card_html",
    "_draw_crop_marks_on_page",
    "_export_vdp_pdfs",
    "build_vdp_batch",
)


def _render_event_poster(
    spec: dict[str, Any],
    palette_name: str | None,
    font_style: str,
    *,
    theme: dict[str, Any] | None = None,
) -> str:
    eyebrow = str(spec.get("eyebrow") or spec.get("kicker") or spec.get("brand") or "").strip()
    from _poster_factory._core import _base_document, _build_inline_brand_svg, _build_inline_qr_svg, _esc, _normalize_meta, _render_embedded_editorial_chart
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
    from _poster_factory._core import _base_document, _build_inline_qr_svg, _esc, _normalize_metrics, _render_embedded_editorial_chart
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
    from _poster_factory._core import _base_document, _build_inline_brand_svg, _build_inline_qr_svg, _esc, _image_to_data_uri, _normalize_metrics, _render_embedded_editorial_chart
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
    from _poster_factory._core import _base_document, _build_inline_brand_svg, _build_inline_qr_svg, _esc, _normalize_meta, _normalize_metric_item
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
    from _poster_factory._core import _base_document, _build_inline_qr_svg, _esc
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
    from _poster_factory._core import TEMPLATES, resolve_poster_theme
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
    from _poster_factory._core import PLATFORM_ALIASES, TEMPLATES
    import poster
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
    from _poster_factory._core import TEMPLATES, _collect_prepress_swatches, resolve_poster_theme
    from _spec_schema import prepare_runtime_spec
    import aesthetic_audit
    import poster
    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("poster", spec)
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
    if _spec_aliases:
        result["spec_aliases"] = _spec_aliases
    if _spec_warnings:
        result["spec_warnings"] = _spec_warnings
    return result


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
    from _poster_factory._core import _build_studio_backdrop, _split_highlight_item, resolve_poster_theme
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
    parser.add_argument("--template", choices=list(_TEMPLATE_KEYS), help="内置模板名")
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
    parser.add_argument("--brand-style", choices=_SVG_STYLES, help="品牌几何 SVG 风格")


def main(argv: list[str] | None = None) -> int:
    import poster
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

    p_spot = sub.add_parser(
        "spot-prepress",
        help="工业级 PDF/X-4 专色烫金/局部 UV 叠印印前通道生成器（Separation + Overprint + TrimBox/BleedBox + 打样对照图）",
    )
    p_spot.add_argument("src", type=Path, help="底稿路径（PDF 或 PNG/JPG）")
    p_spot.add_argument("--spec", type=Path, required=True, help="专色区域 JSON 规格文件路径")
    p_spot.add_argument("--out", type=Path, required=True, help="输出 PDF/X-4 专色印前 PDF 路径")
    p_spot.add_argument("--proof", type=Path, default=None, help="可选左右双栏印前打样对照图 PNG 路径")
    p_spot.add_argument("--bleed-mm", type=float, default=3.0, help="印前出血毫米数（默认 3.0）")
    p_spot.add_argument("--pdfx-intent", default="FOGRA39", help="PDF/X-4 OutputIntent 印刷标准（默认 FOGRA39）")
    p_spot.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出交付摘要")

    args = parser.parse_args(argv)
    if args.cmd == "list":
        from _poster_factory._core import PLATFORM_ALIASES, TEMPLATES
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
        from _poster_factory.campaign import run_campaign_pipeline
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
            from _poster_factory._core import resolve_poster_theme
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
        from _poster_factory.vdp import build_vdp_batch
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
    if args.cmd == "spot-prepress":
        from _poster_factory.spot_prepress import build_spot_overprint_pdf, load_spot_regions_json
        regions = load_spot_regions_json(args.spec)
        res = build_spot_overprint_pdf(
            args.src,
            regions,
            args.out,
            bleed_mm=float(args.bleed_mm),
            proof_png=args.proof,
            pdfx_intent=str(args.pdfx_intent),
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已完成 PDF/X-4 专色叠印印前 PDF：{res['out_pdf']}")
            print(f"  专色通道：{', '.join(res['channels'])}")
            if res.get("proof_png"):
                print(f"  打样对照图：{res['proof_png']}")
        return 0 if res["ok"] else 1
    return 1


def __getattr__(name: str) -> Any:
    if name in {"mimetypes", "tempfile", "aesthetic_audit", "brand_kit", "extract_palette", "poster", "qr_svg"}:
        return importlib.import_module(name)
    if name == "prepare_runtime_spec":
        return getattr(importlib.import_module("_spec_schema"), name)
    if name in _CORE_LAZY_EXPORTS:
        return getattr(importlib.import_module("_poster_factory._core"), name)
    if name in _CAMPAIGN_LAZY_EXPORTS:
        return getattr(importlib.import_module("_poster_factory.campaign"), name)
    if name in _SPOT_LAZY_EXPORTS:
        return getattr(importlib.import_module("_poster_factory.spot_prepress"), name)
    if name in _VDP_LAZY_EXPORTS:
        return getattr(importlib.import_module("_poster_factory.vdp"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


if __name__ == "__main__":
    raise SystemExit(main())
