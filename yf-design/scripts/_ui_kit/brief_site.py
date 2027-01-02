"""ui_kit 品牌简报一键驱动三页联动站与跨页一致性审计模块。"""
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
    _THEME_TOGGLE_JS,
    _resolve_dual_theme,
    _shared_base_css,
)

_BRIEF_CLICHE_PATTERNS: tuple[str, ...] = (
    "拒绝 AI 模板感",
    "设计令牌与 UI 骨架工程指南",
    "以出版级秩序构建可审计的现代界面",
    "以克制与秩序取代模板套话",
)

_BRIEF_SAMPLE_LEAK_TOKENS: tuple[str, ...] = (
    "42 ms",
    "318 ms",
    "1,284",
    "99.6%",
    "¥99",
    "¥299",
    "¥799",
    "按年省 20%",
)

_BRIEF_PAGES: tuple[tuple[str, str], ...] = (
    ("index.html", "首页"),
    ("pricing.html", "方案与定价"),
    ("docs.html", "使用指南"),
)


def _strip_html_tags(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def _parse_brief_markdown(md_text: str, *, fallback_brand: str = "") -> dict[str, Any]:
    """将简洁的 Markdown 品牌简报解析为结构化 dict（零外部依赖）。"""
    data: dict[str, Any] = {}
    landing: dict[str, Any] = {}
    features: list[dict[str, str]] = []
    metrics: list[dict[str, str]] = []
    plans: list[dict[str, Any]] = []
    docs_sections: list[dict[str, Any]] = []

    current_section = ""
    kv_map = {
        "brand": "brand",
        "品牌": "brand",
        "品牌名": "brand",
        "tagline": "tagline",
        "positioning": "positioning",
        "定位": "positioning",
        "副标题": "positioning",
        "audience": "audience",
        "目标用户": "audience",
        "受众": "audience",
        "palette": "palette",
        "色板": "palette",
        "seed": "seed",
        "种子色": "seed",
    }
    landing_kv_map = {
        "cta_label": "cta_label",
        "主按钮": "cta_label",
        "cta_url": "cta_url",
        "主按钮链接": "cta_url",
        "landing_title": "title",
        "首页标题": "title",
        "landing_subtitle": "subtitle",
        "首页副标题": "subtitle",
    }

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m_h1 = re.match(r"^#\s+(.+)$", line)
        if m_h1 and not data.get("brand"):
            data["brand"] = m_h1.group(1).strip()
            continue
        m_h2 = re.match(r"^##\s+(.+)$", line)
        if m_h2:
            current_section = m_h2.group(1).strip().lower()
            continue

        m_kv = re.match(r"^(?:[-*]\s+)?([A-Za-z_\u4e00-\u9fff]+)\s*[:：]\s*(.+)$", line)
        if m_kv and not current_section:
            k_raw = m_kv.group(1).strip().lower()
            v_raw = m_kv.group(2).strip()
            if k_raw in kv_map:
                data[kv_map[k_raw]] = v_raw
                continue
            if k_raw in landing_kv_map:
                landing[landing_kv_map[k_raw]] = v_raw
                continue

        m_bullet = re.match(r"^[-*]\s+(.+)$", line)
        item_text = m_bullet.group(1).strip() if m_bullet else line

        if any(tok in current_section for tok in ("feature", "特性", "能力", "亮点")):
            parts = [p.strip() for p in re.split(r"[:：|]", item_text, maxsplit=1)]
            if len(parts) == 2:
                features.append({"tag": "核心能力", "title": parts[0], "desc": parts[1]})
            else:
                features.append({"tag": "核心能力", "title": item_text, "desc": ""})
        elif any(tok in current_section for tok in ("metric", "指标", "数据")):
            src = ""
            m_src = re.search(r"(?:source|来源)\s*[:：]\s*([^\]）|]+)", item_text, re.IGNORECASE)
            if m_src:
                src = m_src.group(1).strip()
                item_text = re.sub(r"[\[(（|]?\s*(?:source|来源)\s*[:：]\s*[^\]）|]+[\])）]?", "", item_text, flags=re.IGNORECASE).strip(" |—-")
            parts = [p.strip() for p in re.split(r"[:：|]", item_text, maxsplit=1)]
            if len(parts) == 2:
                metrics.append({"value": parts[0], "label": parts[1], "source": src})
            else:
                metrics.append({"value": item_text, "label": item_text, "source": src})
        elif any(tok in current_section for tok in ("plan", "pricing", "方案", "定价")):
            parts = [p.strip() for p in re.split(r"\|", item_text)]
            name = parts[0] if parts else item_text
            price_val: str | None = parts[1] if len(parts) >= 2 and parts[1] else None
            desc = parts[2] if len(parts) >= 3 else ""
            points = [x.strip() for x in parts[3].split(";") if x.strip()] if len(parts) >= 4 else []
            plans.append({"name": name, "price": price_val, "desc": desc, "points": points})
        elif any(tok in current_section for tok in ("doc", "guide", "指南", "文档")):
            parts = [p.strip() for p in re.split(r"[:：]", item_text, maxsplit=1)]
            if len(parts) == 2:
                docs_sections.append({"title": parts[0], "body": parts[1], "items": []})
            else:
                docs_sections.append({"title": f"使用说明 {len(docs_sections) + 1}", "body": item_text, "items": []})

    if fallback_brand and not data.get("brand"):
        data["brand"] = fallback_brand
    if landing:
        data["landing"] = landing
    if features:
        data["features"] = features
    if metrics:
        data["metrics"] = metrics
    if plans:
        data["plans"] = plans
    if docs_sections:
        data["docs_sections"] = docs_sections
    return data


def _load_brief_data(brief: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(brief, dict):
        return json.loads(json.dumps(brief, ensure_ascii=False))
    p = Path(brief)
    if not p.exists():
        raise FileNotFoundError(f"简报文件不存在：{p}")
    if p.suffix.lower() == ".json":
        obj = read_json(p)
        if not isinstance(obj, dict):
            raise ValueError(f"简报 JSON 顶层必须是对象：{p}")
        return obj
    return _parse_brief_markdown(p.read_text(encoding="utf-8"), fallback_brand=p.stem)


def _normalize_brief(brief_data: dict[str, Any], *, production_mode: bool = True) -> dict[str, Any]:
    brand = str(brief_data.get("brand") or "").strip() or "未命名品牌"
    positioning = str(brief_data.get("tagline") or brief_data.get("positioning") or "").strip()
    audience = str(brief_data.get("audience") or "").strip()

    landing_cfg = brief_data.get("landing") if isinstance(brief_data.get("landing"), dict) else {}
    pricing_cfg = brief_data.get("pricing") if isinstance(brief_data.get("pricing"), dict) else {}
    docs_cfg = brief_data.get("docs") if isinstance(brief_data.get("docs"), dict) else {}

    landing_title = str(landing_cfg.get("title") or "").strip() or (
        f"{brand}：{positioning}" if positioning else f"{brand} 产品与服务首页"
    )
    landing_subtitle = str(landing_cfg.get("subtitle") or "").strip() or (
        f"面向{audience}，{positioning}" if (audience and positioning)
        else (f"面向{audience}，提供清晰可落地的 {brand} 核心能力。" if audience
              else (positioning or f"了解 {brand} 的核心能力、适用方案与使用方式。"))
    )

    pricing_title = str(pricing_cfg.get("title") or "").strip() or f"{brand} 方案与定价"
    pricing_subtitle = str(pricing_cfg.get("subtitle") or "").strip() or (
        f"面向{audience}，对比 {brand} 各版本权益与服务范围。" if audience
        else f"对比 {brand} 各版本权益与服务范围，选择适合当前阶段的方案。"
    )

    docs_title = str(docs_cfg.get("title") or "").strip() or f"{brand} 使用指南"
    docs_subtitle = str(docs_cfg.get("subtitle") or "").strip() or (
        f"帮助{audience}快速上手 {brand} 的核心流程与常见问题。" if audience
        else f"从快速开始到日常操作，查阅 {brand} 的完整使用指引。"
    )

    cta_url_raw = str(landing_cfg.get("cta_url") or "pricing.html").strip()
    cta_url = cta_url_raw if (cta_url_raw and not cta_url_raw.startswith("#")) else "pricing.html"
    cta_label = str(landing_cfg.get("cta_label") or ("查看方案与定价" if cta_url == "pricing.html" else "查阅使用指南")).strip()

    raw_features = landing_cfg.get("features") if landing_cfg.get("features") is not None else brief_data.get("features")
    features: list[dict[str, str]] = []
    if isinstance(raw_features, list):
        for f in raw_features:
            if isinstance(f, dict):
                features.append({
                    "tag": str(f.get("tag") or "核心能力").strip(),
                    "title": str(f.get("title") or "").strip() or "核心模块",
                    "desc": str(f.get("desc") or "").strip(),
                })
            elif isinstance(f, str) and f.strip():
                features.append({"tag": "核心能力", "title": f.strip(), "desc": ""})

    raw_metrics = landing_cfg.get("metrics") if landing_cfg.get("metrics") is not None else brief_data.get("metrics")
    verified_metrics: list[dict[str, str]] = []
    render_metrics: list[dict[str, str]] = []
    pending_confirmation: list[dict[str, str]] = []

    if isinstance(raw_metrics, list) and raw_metrics:
        for idx, m in enumerate(raw_metrics):
            if not isinstance(m, dict):
                continue
            val = str(m.get("value") or "").strip()
            lbl = str(m.get("label") or "").strip()
            src = str(m.get("source") or "").strip()
            if src:
                entry = {"value": val, "label": lbl, "source": src}
                verified_metrics.append(entry)
                render_metrics.append(entry)
            else:
                if production_mode:
                    pending_confirmation.append({
                        "field": f"landing.metrics[{idx}]",
                        "reason": f"指标「{lbl or val}」缺少 source 来源字段，正式交付模式下已省略。",
                    })
                else:
                    render_metrics.append({"value": val, "label": lbl, "source": ""})
                    pending_confirmation.append({
                        "field": f"landing.metrics[{idx}]",
                        "reason": f"指标「{lbl or val}」缺少 source 来源字段，建议正式交付前补充。",
                    })
    else:
        if production_mode:
            pending_confirmation.append({
                "field": "landing.metrics",
                "reason": "未提供带 source 来源的业务指标，正式交付模式下已省略指标带。",
            })
        else:
            render_metrics = [
                {"value": "示例 3 步", "label": "核心流程引导", "source": ""},
                {"value": "双模式", "label": "浅色与深色自动适配", "source": ""},
                {"value": "离线可用", "label": "零外部 CDN 依赖", "source": ""},
            ]

    raw_plans = pricing_cfg.get("plans") if pricing_cfg.get("plans") is not None else brief_data.get("plans")
    render_plans: list[dict[str, Any]] = []
    if isinstance(raw_plans, list) and raw_plans:
        for idx, p in enumerate(raw_plans):
            if not isinstance(p, dict):
                continue
            name = str(p.get("name") or f"方案 {idx + 1}").strip()
            desc = str(p.get("desc") or "").strip()
            price_text = ""
            if p.get("price") not in (None, ""):
                price_text = str(p["price"]).strip()
            elif p.get("monthly") not in (None, ""):
                price_text = f"¥{p['monthly']} / 月"
            elif p.get("annual") not in (None, ""):
                price_text = f"¥{p['annual']} / 年"
            if not price_text and production_mode:
                pending_confirmation.append({
                    "field": f"pricing.plans[{idx}]",
                    "reason": f"方案「{name}」未提供真实价格，已显示待确认报价。",
                })
            raw_pts = p.get("points") or []
            pts = [str(x).strip() for x in raw_pts if str(x).strip()] if isinstance(raw_pts, list) else []
            render_plans.append({
                "name": name,
                "desc": desc,
                "price_text": price_text,
                "featured": bool(p.get("featured")),
                "cta_label": str(p.get("cta_label") or p.get("cta") or "查看使用指南").strip(),
                "cta_url": str(p.get("cta_url") or "docs.html").strip() or "docs.html",
                "points": pts,
            })
    else:
        if production_mode:
            pending_confirmation.append({
                "field": "pricing.plans",
                "reason": "未提供真实定价方案，正式交付模式下已展示待配置占位并隐藏虚构价格。",
            })
        else:
            render_plans = [
                {
                    "name": "基础版",
                    "desc": f"适合个人或小团队体验 {brand}",
                    "price_text": "待按报价单配置",
                    "featured": False,
                    "cta_label": "查阅使用指南",
                    "cta_url": "docs.html",
                    "points": ["核心功能可用", "离线文档查阅"],
                },
                {
                    "name": "团队版",
                    "desc": f"适合多成员协作使用 {brand}",
                    "price_text": "待按报价单配置",
                    "featured": True,
                    "cta_label": "查阅使用指南",
                    "cta_url": "docs.html",
                    "points": ["包含基础版全部能力", "支持团队共享流程"],
                },
            ]

    raw_faqs = pricing_cfg.get("faqs") if pricing_cfg.get("faqs") is not None else brief_data.get("faqs")
    faqs: list[tuple[str, str]] = []
    if isinstance(raw_faqs, list):
        for item in raw_faqs:
            if isinstance(item, dict) and item.get("q") and item.get("a"):
                faqs.append((str(item["q"]).strip(), str(item["a"]).strip()))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                faqs.append((str(item[0]).strip(), str(item[1]).strip()))

    raw_docs = docs_cfg.get("sections") if docs_cfg.get("sections") is not None else brief_data.get("docs_sections")
    docs_sections: list[dict[str, Any]] = []
    if isinstance(raw_docs, list):
        for idx, s in enumerate(raw_docs):
            if isinstance(s, dict):
                raw_items = s.get("items") or []
                items = [str(x).strip() for x in raw_items if str(x).strip()] if isinstance(raw_items, list) else []
                docs_sections.append({
                    "title": str(s.get("title") or f"章节 {idx + 1}").strip(),
                    "body": str(s.get("body") or s.get("content") or "").strip(),
                    "items": items,
                    "code": str(s.get("code") or "").strip(),
                })
            elif isinstance(s, str) and s.strip():
                docs_sections.append({"title": f"章节 {idx + 1}", "body": s.strip(), "items": [], "code": ""})

    return {
        "brand": brand,
        "positioning": positioning,
        "audience": audience,
        "palette": brief_data.get("palette"),
        "seed": brief_data.get("seed"),
        "landing": {
            "title": landing_title,
            "subtitle": landing_subtitle,
            "cta_label": cta_label,
            "cta_url": cta_url,
            "features": features,
            "metrics": render_metrics,
        },
        "pricing": {
            "title": pricing_title,
            "subtitle": pricing_subtitle,
            "plans": render_plans,
            "faqs": faqs,
        },
        "docs": {
            "title": docs_title,
            "subtitle": docs_subtitle,
            "sections": docs_sections,
        },
        "verified_metrics": verified_metrics,
        "pending_confirmation": pending_confirmation,
    }


def _brief_site_extra_css() -> str:
    return """
.nav-link.active {
  background: var(--surface-alt);
  color: var(--fg);
  font-weight: 600;
  border: 1px solid var(--border);
}
.brief-hero {
  padding: 44px 0 32px;
  border-bottom: 1px solid var(--border);
}
.brief-hero h1 {
  font-size: clamp(1.75rem, 3.3vw, 2.6rem);
  letter-spacing: -0.02em;
  max-width: 34ch;
  text-wrap: balance;
}
.brief-lead {
  font-size: 1.0625rem;
  max-width: 60ch;
  margin-bottom: 24px;
}
.cta-row { display: flex; flex-wrap: wrap; gap: 12px; }
.brief-section { padding: 36px 0; }
.brief-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 20px;
}
.metric-band {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  padding: 24px 0;
  border-bottom: 1px solid var(--border);
}
.metric-val { font-size: 1.75rem; font-weight: 700; color: var(--fg); }
.metric-lbl { font-size: 0.9375rem; color: var(--fg-sec); margin-top: 4px; }
.metric-src { font-size: 0.875rem; color: var(--fg-muted); margin-top: 2px; }
.plan-card { display: flex; flex-direction: column; }
.plan-card > .badge { align-self: flex-start; width: fit-content; }
.plan-card > .btn { align-self: flex-start; }
.plan-featured { border: 2px solid var(--accent-btn-bg); box-shadow: var(--elevation-md); }
.plan-price { font-size: 1.5rem; font-weight: 700; color: var(--fg); margin: 8px 0 14px; }
.clean-list { margin: 0 0 20px; padding-left: 20px; color: var(--fg-sec); }
.clean-list li { margin-bottom: 8px; }
.doc-section-card { margin-bottom: 18px; }
.code-pre {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  overflow-x: auto;
  font-size: 0.875rem;
  color: var(--fg);
}
.cta-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 24px;
  border-radius: var(--radius-lg);
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
.faq-stack { display: flex; flex-direction: column; gap: 12px; }
.faq-item {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 4px 16px;
}
.faq-summary {
  min-height: 44px;
  display: flex;
  align-items: center;
  font-weight: 600;
  color: var(--fg);
  cursor: pointer;
}
.faq-answer { margin: 4px 0 14px; }
.site-footer-links {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-top: 8px;
}
.site-footer-links a {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  color: var(--fg-sec);
}
@media (max-width: 760px) {
  .brief-hero { padding: 28px 0 24px; }
  .brief-grid { grid-template-columns: 1fr; }
}
"""


def _brief_site_header(brand: str, active_page: str) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "站")
    links = "".join(
        f'<a class="nav-link{" active" if href == active_page else ""}" href="{href}"'
        f'{" aria-current=\"page\"" if href == active_page else ""}>{label}</a>'
        for href, label in _BRIEF_PAGES
    )
    return f"""<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="index.html"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="主导航">
      {links}
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>"""


def _brief_site_footer(brand: str) -> str:
    esc_brand = html.escape(brand)
    links = "".join(f'<a href="{href}">{label}</a>' for href, label in _BRIEF_PAGES)
    return f"""<footer class="site-footer">
  <div class="container">
    <div>{esc_brand} · 离线多页站点交付</div>
    <div class="site-footer-links">{links}</div>
  </div>
</footer>"""


def _render_brief_landing_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["landing"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])
    cta_url = html.escape(cfg["cta_url"])
    cta_label = html.escape(cfg["cta_label"])
    secondary_url = "docs.html" if cfg["cta_url"] != "docs.html" else "pricing.html"
    secondary_label = "查阅使用指南" if secondary_url == "docs.html" else "查看方案与定价"

    metrics_html = ""
    if cfg["metrics"]:
        items = "".join(
            '<div class="card">'
            f'<div class="metric-val num">{html.escape(m["value"])}</div>'
            f'<div class="metric-lbl">{html.escape(m["label"])}</div>'
            + (f'<div class="metric-src">来源：{html.escape(m["source"])}</div>' if m.get("source") else "")
            + "</div>"
            for m in cfg["metrics"]
        )
        metrics_html = f'<section class="metric-band" aria-label="业务指标">{items}</section>'

    if cfg["features"]:
        feat_cards = "".join(
            '<article class="card">'
            f'<span class="eyebrow">{html.escape(f["tag"])}</span>'
            f'<h3>{html.escape(f["title"])}</h3>'
            + (f'<p>{html.escape(f["desc"])}</p>' if f.get("desc") else "")
            + "</article>"
            for f in cfg["features"]
        )
    else:
        feat_cards = (
            '<article class="card">'
            '<h3>核心能力待补充</h3>'
            f'<p>请在品牌简报中补充 {esc_brand} 的核心特性列表（features）。</p>'
            '</article>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "index.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand}</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="{cta_url}">{cta_label}</a>
      <a class="btn" href="{secondary_url}">{secondary_label}</a>
    </div>
  </section>

  {metrics_html}

  <section class="brief-section">
    <h2>核心能力</h2>
    <div class="brief-grid">{feat_cards}</div>
  </section>

  <section class="brief-section">
    <div class="cta-banner">
      <div>
        <h2>下一步</h2>
        <p style="margin:0;">查看 {esc_brand} 的方案对比或快速阅读使用指南。</p>
      </div>
      <div class="cta-row">
        <a class="btn btn-primary" href="pricing.html">查看方案与定价</a>
        <a class="btn" href="docs.html">查阅使用指南</a>
      </div>
    </div>
  </section>
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_brief_pricing_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["pricing"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])

    if cfg["plans"]:
        cards = []
        for p in cfg["plans"]:
            pts = "".join(f"<li>{html.escape(x)}</li>" for x in p["points"])
            price_display = html.escape(p["price_text"]) if p["price_text"] else "待确认报价"
            badge = '<span class="badge badge-accent">推荐方案</span>' if p["featured"] else '<span class="badge badge-neutral">标准方案</span>'
            p_cta_url = p["cta_url"] if (p["cta_url"] and not p["cta_url"].startswith("#")) else "docs.html"
            cards.append(
                f'<article class="card plan-card{" plan-featured" if p["featured"] else ""}">'
                f'{badge}'
                f'<h3 style="margin-top:12px;">{html.escape(p["name"])}</h3>'
                + (f'<p>{html.escape(p["desc"])}</p>' if p["desc"] else "")
                + f'<div class="plan-price num">{price_display}</div>'
                + (f'<ul class="clean-list">{pts}</ul>' if pts else "")
                + f'<a class="btn{" btn-primary" if p["featured"] else ""}" style="margin-top:auto;" href="{html.escape(p_cta_url)}">{html.escape(p["cta_label"])}</a>'
                + "</article>"
            )
        plans_html = f'<div class="brief-grid">{"".join(cards)}</div>'
    else:
        plans_html = (
            '<article class="card">'
            '<h3>待配置真实定价方案</h3>'
            f'<p>当前未提供 {esc_brand} 的正式定价来源（pricing.plans），为避免虚构价格已隐藏模板数字。请补充简报后重新生成。</p>'
            '<a class="btn" href="docs.html">前往使用指南</a>'
            '</article>'
        )

    faq_section = ""
    if cfg["faqs"]:
        faq_items = "".join(
            '<details class="faq-item">'
            f'<summary class="faq-summary">{html.escape(q)}</summary>'
            f'<p class="faq-answer">{html.escape(a)}</p>'
            '</details>'
            for q, a in cfg["faqs"]
        )
        faq_section = f'<section class="brief-section"><h2>常见问题</h2><div class="faq-stack">{faq_items}</div></section>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "pricing.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand} · 方案与定价</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="docs.html">查阅使用指南</a>
      <a class="btn" href="index.html">返回首页</a>
    </div>
  </section>

  <section class="brief-section">
    <h2>方案一览</h2>
    {plans_html}
  </section>

  {faq_section}
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_brief_docs_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["docs"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])

    if cfg["sections"]:
        sec_blocks = []
        for s in cfg["sections"]:
            items_html = (
                '<ul class="clean-list">' + "".join(f"<li>{html.escape(i)}</li>" for i in s["items"]) + "</ul>"
                if s["items"] else ""
            )
            code_html = f'<pre class="code-pre"><code>{html.escape(s["code"])}</code></pre>' if s.get("code") else ""
            sec_blocks.append(
                '<article class="card doc-section-card">'
                f'<h2>{html.escape(s["title"])}</h2>'
                + (f'<p>{html.escape(s["body"])}</p>' if s["body"] else "")
                + items_html
                + code_html
                + "</article>"
            )
        docs_body = "".join(sec_blocks)
    else:
        docs_body = (
            '<article class="card doc-section-card">'
            f'<h2>快速开始使用 {esc_brand}</h2>'
            f'<p>先在首页确认 {esc_brand} 的核心能力定位，再前往方案页核对所需版本。</p>'
            '<ul class="clean-list">'
            '<li>第一步：阅读首页了解核心适用场景</li>'
            '<li>第二步：在方案与定价页确认可用权益</li>'
            '<li>第三步：联系团队补充正式操作文档（docs.sections）</li>'
            '</ul>'
            '</article>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "docs.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand} · 使用指南</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="pricing.html">查看方案与定价</a>
      <a class="btn" href="index.html">返回首页</a>
    </div>
  </section>

  <section class="brief-section">
    {docs_body}
  </section>
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def audit_brief_site_consistency(
    out_dir: str | Path,
    brief_data: dict[str, Any],
    *,
    production_mode: bool = True,
    verified_metrics: list[dict[str, Any]] | None = None,
    pending_confirmation: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """跨页一致性审计纯函数：核验 3 页存在性、独立主标题、品牌覆盖、相对链接闭合与正式模式零样例泄漏。"""
    target_dir = Path(out_dir).resolve()
    brand = str(brief_data.get("brand") or "").strip()
    pages_report: dict[str, Any] = {}
    h1_titles: list[str] = []
    broken_links: list[dict[str, str]] = []
    sample_leaks: list[dict[str, str]] = []
    all_exist = True
    all_have_brand = True
    any_cliche = False

    for fname, _label in _BRIEF_PAGES:
        fpath = target_dir / fname
        if not fpath.exists():
            all_exist = False
            pages_report[fname] = {"exists": False, "title_h1": "", "has_brand": False, "cliche_hits": [], "links_checked": 0}
            continue

        raw_html = fpath.read_text(encoding="utf-8")
        plain_text = _strip_html_tags(raw_html)
        m_h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", raw_html, re.IGNORECASE | re.DOTALL)
        h1_text = _strip_html_tags(m_h1.group(1)) if m_h1 else ""
        if h1_text:
            h1_titles.append(h1_text)

        has_brand = bool(brand) and (brand in plain_text)
        if brand and not has_brand:
            all_have_brand = False

        cliche_hits = [pat for pat in _BRIEF_CLICHE_PATTERNS if pat in plain_text]
        if cliche_hits:
            any_cliche = True

        hrefs = re.findall(r'<a\b[^>]*\bhref=["\']([^"\']*)["\']', raw_html, re.IGNORECASE)
        checked = 0
        for href in hrefs:
            clean = href.strip()
            if clean.startswith(("http://", "https://", "mailto:", "tel:")):
                continue
            checked += 1
            if clean == "#" or clean.startswith("#") or not clean:
                broken_links.append({"page": fname, "href": clean, "reason": "dangling_or_empty_anchor"})
                continue
            rel_only = clean.split("#", 1)[0].split("?", 1)[0]
            resolved = (target_dir / rel_only).resolve()
            if not resolved.exists() or not str(resolved).startswith(str(target_dir)):
                broken_links.append({"page": fname, "href": clean, "reason": "target_missing"})

        if production_mode:
            for tok in _BRIEF_SAMPLE_LEAK_TOKENS:
                if tok in plain_text:
                    sample_leaks.append({"page": fname, "token": tok})

        pages_report[fname] = {
            "exists": True,
            "title_h1": h1_text,
            "has_brand": has_brand,
            "cliche_hits": cliche_hits,
            "links_checked": checked,
        }

    distinct_titles = len(h1_titles) == len(_BRIEF_PAGES) and len(set(h1_titles)) == len(_BRIEF_PAGES)
    consistency_ok = (
        all_exist
        and all_have_brand
        and distinct_titles
        and (not any_cliche)
        and (len(broken_links) == 0)
        and (len(sample_leaks) == 0)
    )

    return {
        "consistency_ok": consistency_ok,
        "brand": brand,
        "production_mode": bool(production_mode),
        "distinct_titles": distinct_titles,
        "pages": pages_report,
        "broken_links": broken_links,
        "sample_leaks": sample_leaks,
        "verified_metrics": list(verified_metrics or []),
        "pending_confirmation": list(pending_confirmation or []),
    }


def build_brief_site(
    brief: str | Path | dict[str, Any],
    out_dir: str | Path,
    *,
    palette_name: str | None = None,
    design_md_path: Path | str | None = None,
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
    production_mode: bool = True,
) -> dict[str, Any]:
    """从品牌简报（JSON/MD/dict）一键生成共享 OKLCH/seed 令牌的三页联动离线站并输出一致性审计报告。"""
    brief_data = _load_brief_data(brief)
    norm = _normalize_brief(brief_data, production_mode=bool(production_mode))

    # 显式传入 --design-md 且未显式传 --seed 时，优先使用 DESIGN.md，不被简报默认 seed 静默覆盖
    if design_md_path is not None and not seed_hex:
        resolved_seed = None
    else:
        resolved_seed = seed_hex or (str(norm["seed"]).strip() if norm.get("seed") else None)
    resolved_palette = palette_name or (str(norm["palette"]).strip() if norm.get("palette") else "warm-editorial")
    bundle = _resolve_dual_theme(
        palette_name=resolved_palette,
        seed_hex=resolved_seed,
        seed_scheme=seed_scheme,
        design_md_path=design_md_path,
    )

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    index_path = target_dir / "index.html"
    pricing_path = target_dir / "pricing.html"
    docs_path = target_dir / "docs.html"
    audit_path = target_dir / "brief_site_audit.json"

    index_path.write_text(_render_brief_landing_html(bundle, norm), encoding="utf-8")
    pricing_path.write_text(_render_brief_pricing_html(bundle, norm), encoding="utf-8")
    docs_path.write_text(_render_brief_docs_html(bundle, norm), encoding="utf-8")

    audit = audit_brief_site_consistency(
        target_dir,
        brief_data,
        production_mode=bool(production_mode),
        verified_metrics=norm["verified_metrics"],
        pending_confirmation=norm["pending_confirmation"],
    )
    write_json(audit_path, audit)

    return {
        "ok": True,
        "consistency_ok": audit["consistency_ok"],
        "brand": norm["brand"],
        "palette": bundle["source"],
        "seed": bundle["seed_hex"],
        "design_md": str(design_md_path) if design_md_path is not None else None,
        "production_mode": bool(production_mode),
        "files": {
            "index_html": str(index_path),
            "pricing_html": str(pricing_path),
            "docs_html": str(docs_path),
            "audit_json": str(audit_path),
        },
        "broken_links": audit["broken_links"],
        "sample_leaks": audit["sample_leaks"],
        "verified_metrics": audit["verified_metrics"],
        "pending_confirmation": audit["pending_confirmation"],
        "audit": audit,
    }
