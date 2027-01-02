"""ui_kit 令牌编译、左移无障碍门禁与跨客户端响应式邮件模块。"""
from __future__ import annotations

import html
import json
import math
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
    _resolve_dual_theme,
    compute_utopia_clamp,
)

def build_responsive_email(
    spec: dict[str, Any],
    out_html: Path | str,
    *,
    palette_name: str = "warm-editorial",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """构建 MJML 级跨客户端安全响应式邮件 HTML（600px 主表、MSO 条件注释、内联样式、双模式深色适配与无障碍地标）。"""
    cfg = dict(spec or {})
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    fonts = bundle["fonts"]
    body_font = fonts["sans"]
    display_font = fonts["display"]

    def _safe_hex(val: str) -> str:
        return palette.nudge_away_from_tailwind(val)

    l_bg = _safe_hex(lv["--bg"])
    l_card = _safe_hex(lv["--surface"])
    l_card_alt = _safe_hex(lv["--surface-alt"])
    l_ink = _safe_hex(lv["--fg"])
    l_sec = _safe_hex(lv["--fg-sec"])
    l_muted = _safe_hex(lv["--fg-muted"])
    l_border = _safe_hex(lv["--border"])
    l_border_strong = _safe_hex(lv["--border-strong"])
    l_accent = _safe_hex(lv["--accent"])
    l_accent_soft = _safe_hex(lv["--accent-soft"])
    l_accent_soft_fg = _safe_hex(lv["--accent-soft-fg"])
    l_cta_bg = _safe_hex(lv["--accent-btn-bg"])
    l_cta_fg = _safe_hex(lv["--accent-btn-fg"])
    l_focus = _safe_hex(lv["--focus-ring"])

    d_bg = _safe_hex(dv["--bg"])
    d_card = _safe_hex(dv["--surface"])
    d_card_alt = _safe_hex(dv["--surface-alt"])
    d_ink = _safe_hex(dv["--fg"])
    d_sec = _safe_hex(dv["--fg-sec"])
    d_muted = _safe_hex(dv["--fg-muted"])
    d_border = _safe_hex(dv["--border"])
    d_border_strong = _safe_hex(dv["--border-strong"])
    d_accent = _safe_hex(dv["--accent"])
    d_accent_soft = _safe_hex(dv["--accent-soft"])
    d_accent_soft_fg = _safe_hex(dv["--accent-soft-fg"])
    d_cta_bg = _safe_hex(dv["--accent-btn-bg"])
    d_cta_fg = _safe_hex(dv["--accent-btn-fg"])
    d_focus = _safe_hex(dv["--focus-ring"])

    brand = str(cfg.get("brand") or "清禾设计工坊")
    subtitle = str(cfg.get("subtitle") or "产品设计与工程通讯")
    preheader = str(cfg.get("preheader") or "本期分享流体排印体系、双极性色彩工程与跨客户端响应式邮件实践。")
    issue_badge = str(cfg.get("issue_badge") or "2026 秋季刊 · No.14")
    eyebrow = str(cfg.get("eyebrow") or "设计工程双周刊")
    title = str(cfg.get("title") or "用确定性色彩与流体排印重塑品牌数字触点")
    lead = str(
        cfg.get("lead")
        or "从单一种子色自动推导浅深双极性安全色阶，到无断点 Utopia 流体字阶与跨客户端邮件模板，让每一处触达都保持出版级清晰度与无障碍可读性。"
    )
    cta_label = str(cfg.get("cta_label") or "阅读完整工程手记")
    cta_url = str(cfg.get("cta_url") or "https://qinghe-studio.example/notes/issue-14")

    default_kpis = [
        {"label": "双模式 WCAG 达标", "value": "100%", "delta": "浅/深双极性 >= 4.5:1"},
        {"label": "首屏加载体积", "value": "18 KB", "delta": "零外链纯内联交付"},
        {"label": "流体视口覆盖", "value": "320–1440px", "delta": "平滑线性插值无断点"},
    ]
    kpis = cfg["kpis"] if "kpis" in cfg and cfg["kpis"] is not None else default_kpis

    default_features = [
        {
            "tag": "色彩工程",
            "title": "OKLCH 感知均匀与双模式校准",
            "desc": "以单一种子色自动推导微染中性灰与高对比文本前景，在深色邮件客户端下同样清晰护眼。",
        },
        {
            "tag": "流体排印",
            "title": "Utopia 无断点字阶与空间节奏",
            "desc": "以数学线性插值衔接手机窄屏与桌面宽屏，消除生硬跳变，保持舒适阅读行宽。",
        },
        {
            "tag": "跨端兼容",
            "title": "MJML 级表格骨架与 Outlook 护栏",
            "desc": "采用 presentation 布局表、全内联样式与 MSO 条件注释，主流客户端稳定呈现。",
        },
        {
            "tag": "无障碍门禁",
            "title": "APCA 对比度与触控热区双重验证",
            "desc": "确保正文 APCA 达标、主按钮触控高度不低于 44px，兼顾键盘导航与屏幕阅读器。",
        },
    ]
    features = cfg["features"] if "features" in cfg and cfg["features"] is not None else default_features

    default_quote = {
        "text": "优秀的设计系统不依赖炫技装饰，而是把可读性、对比度与跨端稳定性做成默认底线。",
        "author": "林砚 · 清禾设计系统负责人",
    }
    quote_obj = cfg["quote"] if "quote" in cfg else default_quote

    footer_note = str(
        cfg.get("footer_note")
        or "您收到此邮件是因为订阅了清禾设计工坊工程双周刊。我们每月仅发送两期精选内容。"
    )
    contact_email = str(cfg.get("contact_email") or "editorial@qinghe-studio.example")
    website = str(cfg.get("website") or "https://qinghe-studio.example")
    unsubscribe_url = str(cfg.get("unsubscribe_url") or "https://qinghe-studio.example/unsubscribe")

    esc = html.escape
    sections: list[str] = ["header", "hero"]

    # KPI 3 列网格（移动端 <= 600px 自动堆叠为单列）
    kpi_block_html = ""
    if kpis:
        sections.append("kpis")
        kpi_cells: list[str] = []
        kpi_count = len(kpis)
        cell_pct = f"{100.0 / max(1, kpi_count):.2f}%"
        for idx, item in enumerate(kpis):
            pad_l = "0" if idx == 0 else "6px"
            pad_r = "0" if idx == kpi_count - 1 else "6px"
            kpi_cells.append(
                f'<td class="email-stack" width="{cell_pct}" valign="top" '
                f'style="width:{cell_pct};padding:6px {pad_r} 6px {pad_l};vertical-align:top;box-sizing:border-box;">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border" '
                f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-radius:10px;border-collapse:separate;">'
                f'<tr><td style="padding:16px 14px;overflow-wrap:anywhere;">'
                f'<div class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_sec};margin:0 0 6px 0;">{esc(str(item.get("label", "")))}</div>'
                f'<div class="em-ink" style="font-family:{display_font};font-size:24px;line-height:1.2;font-weight:700;color:{l_ink};margin:0 0 4px 0;">{esc(str(item.get("value", "")))}</div>'
                f'<div class="em-muted" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_muted};margin:0;">{esc(str(item.get("delta", "")))}</div>'
                f'</td></tr></table></td>'
            )
        kpi_block_html = (
            f'<tr><td class="email-pad" style="padding:8px 28px 20px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 12px 0;">核心指标概览</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;">'
            f'<tr>{"".join(kpi_cells)}</tr>'
            f'</table></td></tr>'
        )

    # 特色双栏卡片（桌面 2 列并排，移动端 <= 600px 自动单列堆叠）
    features_block_html = ""
    if features:
        sections.append("features")
        feat_rows: list[str] = []
        for row_start in range(0, len(features), 2):
            pair = features[row_start : row_start + 2]
            row_cells: list[str] = []
            for col_idx, feat in enumerate(pair):
                pad_l = "0" if col_idx == 0 else "7px"
                pad_r = "7px" if (col_idx == 0 and len(pair) == 2) else "0"
                col_w = "50%" if len(pair) == 2 else "100%"
                row_cells.append(
                    f'<td class="email-stack" width="{col_w}" valign="top" '
                    f'style="width:{col_w};padding:7px {pad_r} 7px {pad_l};vertical-align:top;box-sizing:border-box;">'
                    f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border" '
                    f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-radius:10px;border-collapse:separate;">'
                    f'<tr><td style="padding:18px 16px;overflow-wrap:anywhere;">'
                    f'<span class="em-badge" style="display:inline-block;padding:4px 10px;border-radius:999px;background-color:{l_accent_soft};color:{l_accent_soft_fg};font-family:{body_font};font-size:14px;line-height:1.35;font-weight:600;margin:0 0 10px 0;">{esc(str(feat.get("tag", "专题")))}</span>'
                    f'<h3 class="em-ink" style="font-family:{display_font};font-size:18px;line-height:1.35;font-weight:700;color:{l_ink};margin:0 0 8px 0;">{esc(str(feat.get("title", "")))}</h3>'
                    f'<p class="em-sec" style="font-family:{body_font};font-size:16px;line-height:1.6;color:{l_sec};margin:0;">{esc(str(feat.get("desc", "")))}</p>'
                    f'</td></tr></table></td>'
                )
            feat_rows.append(f'<tr>{"".join(row_cells)}</tr>')
        features_block_html = (
            f'<tr><td class="email-pad" style="padding:4px 28px 20px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 10px 0;">本期精选专题</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;">'
            f'{"".join(feat_rows)}'
            f'</table></td></tr>'
        )

    # 可选引用卡
    quote_block_html = ""
    if isinstance(quote_obj, dict) and str(quote_obj.get("text") or "").strip():
        sections.append("quote")
        q_text = esc(str(quote_obj.get("text", "")))
        q_author = esc(str(quote_obj.get("author", "")))
        quote_block_html = (
            f'<tr><td class="email-pad" style="padding:4px 28px 24px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 10px 0;">编者手记</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border-accent" '
            f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-left:4px solid {l_accent};border-radius:0 10px 10px 0;border-collapse:separate;">'
            f'<tr><td style="padding:18px 20px;overflow-wrap:anywhere;">'
            f'<blockquote style="margin:0;padding:0;">'
            f'<p class="em-ink" style="font-family:{display_font};font-size:17px;line-height:1.65;color:{l_ink};margin:0 0 8px 0;">“{q_text}”</p>'
            f'<p class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.5;color:{l_sec};margin:0;">— {q_author}</p>'
            f'</blockquote></td></tr></table></td></tr>'
        )

    sections.append("footer")

    # 双模式深色覆盖规则（同时兼容 @media (prefers-color-scheme: dark) 与 html[data-theme="dark"]）
    dark_rules_body = (
        f"    html, body, .em-bg {{ background-color: {d_bg} !important; color: {d_ink} !important; }}\n"
        f"    .em-card {{ background-color: {d_card} !important; border-color: {d_border} !important; }}\n"
        f"    .em-card-alt {{ background-color: {d_card_alt} !important; border-color: {d_border} !important; }}\n"
        f"    .em-border {{ border-color: {d_border} !important; }}\n"
        f"    .em-border-accent {{ border-color: {d_border} !important; border-left-color: {d_accent} !important; }}\n"
        f"    .em-ink {{ color: {d_ink} !important; }}\n"
        f"    .em-sec {{ color: {d_sec} !important; }}\n"
        f"    .em-muted {{ color: {d_muted} !important; }}\n"
        f"    .em-accent {{ color: {d_accent} !important; }}\n"
        f"    .em-badge {{ background-color: {d_accent_soft} !important; color: {d_accent_soft_fg} !important; }}\n"
        f"    .em-cta-cell {{ background-color: {d_cta_bg} !important; border-color: {d_border_strong} !important; }}\n"
        f"    .em-cta {{ background-color: {d_cta_bg} !important; color: {d_cta_fg} !important; }}\n"
        f"    .em-link {{ color: {d_accent} !important; }}\n"
        f"    a:focus-visible {{ outline: 2px solid {d_focus} !important; outline-offset: 2px !important; }}\n"
    )
    dark_attr_rules = "\n".join(
        f"    html[data-theme=\"dark\"] {line.strip()}"
        for line in dark_rules_body.strip().splitlines()
        if line.strip()
    )
    # 修正 html[data-theme="dark"] html, body 选择器避免嵌套
    dark_attr_rules = dark_attr_rules.replace(
        'html[data-theme="dark"] html, body, .em-bg',
        'html[data-theme="dark"], html[data-theme="dark"] body, html[data-theme="dark"] .em-bg',
    )

    fluid_h1 = compute_utopia_clamp(24.0, 32.0)

    rendered = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="X-UA-Compatible" content="IE=edge">
  <meta name="color-scheme" content="light dark">
  <meta name="supported-color-schemes" content="light dark">
  <title>{esc(brand)} — {esc(title)}</title>
  <style>
    :root {{
      color-scheme: light dark;
      supported-color-schemes: light dark;
    }}
    html, body {{
      margin: 0;
      padding: 0;
      width: 100%;
      font-size: 16px;
      line-height: 1.6;
      background-color: {l_bg};
      color: {l_ink};
      -webkit-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
    }}
    table, td {{
      mso-table-lspace: 0pt;
      mso-table-rspace: 0pt;
      box-sizing: border-box;
    }}
    .email-container {{
      width: 100%;
      max-width: 600px;
      margin: 0 auto;
    }}
    .em-h1 {{
      font-size: {fluid_h1};
    }}
    a:focus-visible {{
      outline: 2px solid {l_focus};
      outline-offset: 2px;
      border-radius: 6px;
    }}
    @media only screen and (max-width: 600px) {{
      .email-container {{
        width: 100% !important;
        max-width: 100% !important;
      }}
      .email-outer {{
        padding: 12px 8px !important;
      }}
      .email-pad {{
        padding-left: 16px !important;
        padding-right: 16px !important;
      }}
      .email-stack {{
        display: block !important;
        width: 100% !important;
        max-width: 100% !important;
        padding-left: 0 !important;
        padding-right: 0 !important;
        box-sizing: border-box !important;
      }}
      .em-cta-table {{
        width: 100% !important;
      }}
      .em-cta {{
        display: block !important;
        width: 100% !important;
        text-align: center !important;
        box-sizing: border-box !important;
      }}
    }}
    @media (prefers-color-scheme: dark) {{
{dark_rules_body}    }}
{dark_attr_rules}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}
  </style>
  <!--[if mso]>
  <style type="text/css">
    body, table, td, p, a, h1, h2, h3 {{ font-family: Arial, 'Microsoft YaHei', sans-serif !important; }}
  </style>
  <![endif]-->
</head>
<body class="em-bg" style="margin:0;padding:0;width:100%;background-color:{l_bg};color:{l_ink};font-family:{body_font};font-size:16px;line-height:1.6;">
  <div style="display:none;max-height:0;max-width:0;overflow:hidden;opacity:0;mso-hide:all;" aria-hidden="true">{esc(preheader)}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-bg" style="width:100%;background-color:{l_bg};border-collapse:collapse;">
    <tr>
      <td align="center" class="email-outer" style="padding:24px 12px;">
        <!--[if mso]>
        <table role="presentation" align="center" width="600" cellpadding="0" cellspacing="0" border="0"><tr><td>
        <![endif]-->
        <div class="email-container" style="width:100%;max-width:600px;margin:0 auto;">
          <header>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;margin:0 0 14px 0;">
              <tr>
                <td class="email-stack" valign="middle" style="padding:4px 0;text-align:left;vertical-align:middle;overflow-wrap:anywhere;">
                  <div class="em-ink" style="font-family:{display_font};font-size:18px;line-height:1.3;font-weight:700;color:{l_ink};">{esc(brand)}</div>
                  <div class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_sec};">{esc(subtitle)}</div>
                </td>
                <td class="email-stack" valign="middle" style="padding:4px 0;text-align:right;vertical-align:middle;">
                  <span class="em-badge" style="display:inline-block;padding:6px 12px;border-radius:999px;background-color:{l_accent_soft};color:{l_accent_soft_fg};font-family:{body_font};font-size:14px;line-height:1.3;font-weight:600;">{esc(issue_badge)}</span>
                </td>
              </tr>
            </table>
          </header>

          <main>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card em-border" style="width:100%;background-color:{l_card};border:1px solid {l_border};border-radius:14px;border-collapse:separate;">
              <tr>
                <td class="email-pad" style="padding:28px 28px 20px 28px;overflow-wrap:anywhere;">
                  <div class="em-accent" style="font-family:{body_font};font-size:14px;line-height:1.4;font-weight:700;letter-spacing:0.04em;color:{l_accent};margin:0 0 10px 0;">{esc(eyebrow)}</div>
                  <h1 class="em-ink em-h1" style="font-family:{display_font};font-size:28px;line-height:1.25;font-weight:700;color:{l_ink};margin:0 0 14px 0;overflow-wrap:anywhere;">{esc(title)}</h1>
                  <p class="em-sec" style="font-family:{body_font};font-size:16px;line-height:1.65;color:{l_sec};margin:0 0 22px 0;overflow-wrap:anywhere;">{esc(lead)}</p>
                  <table role="presentation" cellpadding="0" cellspacing="0" border="0" class="em-cta-table" style="border-collapse:separate;">
                    <tr>
                      <td align="center" class="em-cta-cell" style="border-radius:10px;background-color:{l_cta_bg};border:1px solid {l_border_strong};">
                        <a href="{esc(cta_url)}" class="em-cta" style="display:inline-block;min-height:44px;padding:12px 26px;font-family:{body_font};font-size:16px;line-height:22px;font-weight:700;color:{l_cta_fg};background-color:{l_cta_bg};text-decoration:none;border-radius:10px;box-sizing:border-box;">{esc(cta_label)}</a>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
{kpi_block_html}
{features_block_html}
{quote_block_html}
            </table>
          </main>

          <footer>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;margin:16px 0 0 0;">
              <tr>
                <td class="email-pad" style="padding:12px 16px;text-align:center;overflow-wrap:anywhere;">
                  <p class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.6;color:{l_sec};margin:0 0 10px 0;">{esc(footer_note)}</p>
                  <p style="margin:0;font-family:{body_font};font-size:14px;line-height:1.6;">
                    <a href="mailto:{esc(contact_email)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;overflow-wrap:anywhere;">{esc(contact_email)}</a>
                    <a href="{esc(website)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;overflow-wrap:anywhere;">访问官网</a>
                    <a href="{esc(unsubscribe_url)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;">管理订阅与退订</a>
                  </p>
                </td>
              </tr>
            </table>
          </footer>
        </div>
        <!--[if mso]>
        </td></tr></table>
        <![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>
"""

    out_path = Path(out_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")

    return {
        "ok": True,
        "html": str(out_path),
        "palette": bundle["source"],
        "seed_hex": bundle.get("seed_hex"),
        "sections": sections,
        "bytes": len(rendered.encode("utf-8")),
        "inline_style_count": len(re.findall(r'\bstyle="[^"]+"', rendered)),
        "has_mso_guards": "<!--[if mso]>" in rendered,
    }


COMPILE_TOKEN_FORMATS: tuple[str, ...] = ("css", "tailwind", "scss", "figma", "swift", "android")
COMPILE_TOKEN_ALIASES: dict[str, str] = {"tailwind-v4": "tailwind-v4", "designmd": "design-md", "dtcg2025": "dtcg-2025"}
ALL_SUPPORTED_COMPILE_FORMATS: tuple[str, ...] = (
    "css",
    "tailwind",
    "tailwind-v4",
    "scss",
    "figma",
    "swift",
    "android",
    "design-md",
    "dtcg-2025",
)
_DTCG_ALIAS_RE = re.compile(r"\{([a-zA-Z0-9_.\-/]+)\}")
_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
_DIM_UNIT_RE = re.compile(r"^(-?\d+(?:\.\d+)?)(px|rem|em|%|vw|vh|pt|ch|ex)$", re.IGNORECASE)
_DURATION_UNIT_RE = re.compile(r"^(-?\d+(?:\.\d+)?)(ms|s)$", re.IGNORECASE)
_DTCG_DIM_UNITS: frozenset[str] = frozenset({"px", "rem", "em", "%", "vw", "vh", "pt", "ch", "ex"})
_DTCG_DURATION_UNITS: frozenset[str] = frozenset({"ms", "s"})


def _normalize_compile_formats(formats: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    if formats is None:
        return COMPILE_TOKEN_FORMATS
    raw_items = formats.split(",") if isinstance(formats, str) else list(formats)
    cleaned = [COMPILE_TOKEN_ALIASES.get(str(item).strip().lower(), str(item).strip().lower()) for item in raw_items if str(item).strip()]
    if not cleaned or "all" in cleaned:
        return COMPILE_TOKEN_FORMATS
    invalid = [item for item in cleaned if item not in ALL_SUPPORTED_COMPILE_FORMATS]
    if invalid:
        raise ValueError(
            f"不支持的编译目标格式：{', '.join(invalid)}（可选：all, {', '.join(ALL_SUPPORTED_COMPILE_FORMATS)}）"
        )
    return tuple(fmt for fmt in ALL_SUPPORTED_COMPILE_FORMATS if fmt in cleaned)


def _srgb_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb(c: float) -> float:
    if c <= 0.0:
        return 0.0
    if c >= 1.0:
        return 1.0
    return 12.92 * c if c <= 0.0031308 else 1.055 * (c ** (1.0 / 2.4)) - 0.055


def _rgb_floats_to_hex(r: float, g: float, b: float, a: float = 1.0) -> str:
    ri = max(0, min(255, round(r * 255.0)))
    gi = max(0, min(255, round(g * 255.0)))
    bi = max(0, min(255, round(b * 255.0)))
    ai = max(0, min(255, round(a * 255.0)))
    if ai < 255:
        return f"#{ri:02X}{gi:02X}{bi:02X}{ai:02X}"
    return f"#{ri:02X}{gi:02X}{bi:02X}"


def _oklab_to_linear_srgb(L: float, ok_a: float, ok_b: float) -> tuple[float, float, float]:
    l_c = L + 0.3963377774 * ok_a + 0.2158037573 * ok_b
    m_c = L - 0.1055613458 * ok_a - 0.0638541728 * ok_b
    s_c = L - 0.0894841775 * ok_a - 1.2914855480 * ok_b
    l_lin = l_c * l_c * l_c
    m_lin = m_c * m_c * m_c
    s_lin = s_c * s_c * s_c
    rl = 4.0767416621 * l_lin - 3.3077115913 * m_lin + 0.2309699292 * s_lin
    gl = -1.2684380046 * l_lin + 2.6097574011 * m_lin - 0.3413193965 * s_lin
    bl = -0.0041960863 * l_lin - 0.7034186147 * m_lin + 1.7076147010 * s_lin
    return rl, gl, bl


def _linear_srgb_to_oklab(rl: float, gl: float, bl: float) -> tuple[float, float, float]:
    l_lin = 0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl
    m_lin = 0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl
    s_lin = 0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl
    l_c = math.copysign(abs(l_lin) ** (1.0 / 3.0), l_lin)
    m_c = math.copysign(abs(m_lin) ** (1.0 / 3.0), m_lin)
    s_c = math.copysign(abs(s_lin) ** (1.0 / 3.0), s_lin)
    L = 0.2104542553 * l_c + 0.7936177850 * m_c - 0.0040720468 * s_c
    ok_a = 1.9779984951 * l_c - 2.4285922050 * m_c + 0.4505937099 * s_c
    ok_b = 0.0259040371 * l_c + 0.7827717662 * m_c - 0.8086757660 * s_c
    return L, ok_a, ok_b


def _lab_d50_to_linear_srgb(L: float, a: float, b: float) -> tuple[float, float, float]:
    fy = (L + 16.0) / 116.0
    fx = fy + (a / 500.0)
    fz = fy - (b / 200.0)
    e = 216.0 / 24389.0
    k = 24389.0 / 27.0
    xr = fx ** 3 if fx ** 3 > e else (116.0 * fx - 16.0) / k
    yr = ((L + 16.0) / 116.0) ** 3 if L > k * e else L / k
    zr = fz ** 3 if fz ** 3 > e else (116.0 * fz - 16.0) / k
    x50, y50, z50 = xr * 0.96422, yr * 1.0, zr * 0.82521
    x65 = 0.9555766 * x50 - 0.0230393 * y50 + 0.0631636 * z50
    y65 = -0.0282895 * x50 + 1.0099416 * y50 + 0.0210077 * z50
    z65 = 0.0122982 * x50 - 0.0204830 * y50 + 1.3299098 * z50
    rl = 3.2404542 * x65 - 1.5371385 * y65 - 0.4985314 * z65
    gl = -0.9692660 * x65 + 1.8760108 * y65 + 0.0415560 * z65
    bl = 0.0556434 * x65 - 0.2040259 * y65 + 1.0572252 * z65
    return rl, gl, bl


def _linear_srgb_to_lab_d50(rl: float, gl: float, bl: float) -> tuple[float, float, float]:
    x65 = 0.4124564 * rl + 0.3575761 * gl + 0.1804375 * bl
    y65 = 0.2126729 * rl + 0.7151522 * gl + 0.0721750 * bl
    z65 = 0.0193339 * rl + 0.1191920 * gl + 0.9503041 * bl
    x50 = 1.0478112 * x65 + 0.0228866 * y65 - 0.0501270 * z65
    y50 = 0.0295424 * x65 + 0.9904844 * y65 - 0.0170491 * z65
    z50 = -0.0092345 * x65 + 0.0150436 * y65 + 0.7521316 * z65
    xr, yr, zr = x50 / 0.96422, y50 / 1.0, z50 / 0.82521
    e = 216.0 / 24389.0
    k = 24389.0 / 27.0
    fx = xr ** (1.0 / 3.0) if xr > e else (k * xr + 16.0) / 116.0
    fy = yr ** (1.0 / 3.0) if yr > e else (k * yr + 16.0) / 116.0
    fz = zr ** (1.0 / 3.0) if zr > e else (k * zr + 16.0) / 116.0
    return 116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz)


def _hsl_to_srgb(h: float, s_pct: float, l_pct: float) -> tuple[float, float, float]:
    h = h % 360.0
    s = max(0.0, min(1.0, s_pct / 100.0))
    l = max(0.0, min(1.0, l_pct / 100.0))
    def _f(n: int) -> float:
        k = (n + h / 30.0) % 12.0
        a = s * min(l, 1.0 - l)
        return l - a * max(-1.0, min(k - 3.0, 9.0 - k, 1.0))
    return _f(0), _f(8), _f(4)


def _srgb_to_hsl(r: float, g: float, b: float) -> tuple[float, float, float]:
    mx, mn = max(r, g, b), min(r, g, b)
    d = mx - mn
    l = (mx + mn) * 0.5
    if d < 1e-8:
        return 0.0, 0.0, l * 100.0
    s = d / (2.0 - mx - mn) if l > 0.5 else d / (mx + mn)
    if mx == r:
        h = ((g - b) / d + (6.0 if g < b else 0.0)) * 60.0
    elif mx == g:
        h = ((b - r) / d + 2.0) * 60.0
    else:
        h = ((r - g) / d + 4.0) * 60.0
    return h % 360.0, s * 100.0, l * 100.0


def _hwb_to_srgb(h: float, w_pct: float, b_pct: float) -> tuple[float, float, float]:
    w = max(0.0, w_pct / 100.0)
    b = max(0.0, b_pct / 100.0)
    if w + b >= 1.0:
        gray = w / (w + b)
        return gray, gray, gray
    r, g, bl = _hsl_to_srgb(h, 100.0, 50.0)
    scale = 1.0 - w - b
    return r * scale + w, g * scale + w, bl * scale + w


def _parse_dtcg_component(val: Any) -> float | None:
    if isinstance(val, str) and val.strip().lower() == "none":
        return 0.0
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    return None


def dtcg_color_object_to_hex(obj: dict[str, Any]) -> str | None:
    """将 W3C DTCG 2025.10 Color Module 结构化对象转换为规范 sRGB #RRGGBB 或 #RRGGBBAA 字符串。"""
    if not isinstance(obj, dict):
        return None
    raw_hex = obj.get("hex")
    fallback_hex = _normalize_hex_str(raw_hex) if isinstance(raw_hex, str) else None
    cs_raw = obj.get("colorSpace")
    comps_raw = obj.get("components")
    if not isinstance(cs_raw, str) or not isinstance(comps_raw, (list, tuple)) or len(comps_raw) < 3:
        return fallback_hex

    c0 = _parse_dtcg_component(comps_raw[0])
    c1 = _parse_dtcg_component(comps_raw[1])
    c2 = _parse_dtcg_component(comps_raw[2])
    if c0 is None or c1 is None or c2 is None:
        return fallback_hex

    alpha_raw = obj.get("alpha", 1.0)
    try:
        alpha = float(alpha_raw) if not isinstance(alpha_raw, bool) else 1.0
    except (TypeError, ValueError):
        alpha = 1.0
    alpha = max(0.0, min(1.0, alpha))

    cs = cs_raw.strip().lower()
    if cs == "srgb":
        return _rgb_floats_to_hex(c0, c1, c2, alpha)
    if cs == "oklab":
        rl, gl, bl = _oklab_to_linear_srgb(c0, c1, c2)
        return _rgb_floats_to_hex(_linear_to_srgb(rl), _linear_to_srgb(gl), _linear_to_srgb(bl), alpha)
    if cs == "oklch":
        rad = math.radians(c2)
        rl, gl, bl = _oklab_to_linear_srgb(c0, c1 * math.cos(rad), c1 * math.sin(rad))
        return _rgb_floats_to_hex(_linear_to_srgb(rl), _linear_to_srgb(gl), _linear_to_srgb(bl), alpha)
    if cs == "display-p3":
        pr, pg, pb = _srgb_to_linear(c0), _srgb_to_linear(c1), _srgb_to_linear(c2)
        rl = 1.2249401763 * pr - 0.2249401763 * pg
        gl = -0.0420569547 * pr + 1.0420569547 * pg
        bl = -0.0196375546 * pr - 0.0786360456 * pg + 1.0982736002 * pb
        return _rgb_floats_to_hex(_linear_to_srgb(rl), _linear_to_srgb(gl), _linear_to_srgb(bl), alpha)
    if cs == "lab":
        rl, gl, bl = _lab_d50_to_linear_srgb(c0, c1, c2)
        return _rgb_floats_to_hex(_linear_to_srgb(rl), _linear_to_srgb(gl), _linear_to_srgb(bl), alpha)
    if cs == "lch":
        rad = math.radians(c2)
        rl, gl, bl = _lab_d50_to_linear_srgb(c0, c1 * math.cos(rad), c1 * math.sin(rad))
        return _rgb_floats_to_hex(_linear_to_srgb(rl), _linear_to_srgb(gl), _linear_to_srgb(bl), alpha)
    if cs == "hsl":
        r, g, b = _hsl_to_srgb(c0, c1, c2)
        return _rgb_floats_to_hex(r, g, b, alpha)
    if cs == "hwb":
        r, g, b = _hwb_to_srgb(c0, c1, c2)
        return _rgb_floats_to_hex(r, g, b, alpha)
    return fallback_hex


def hex_to_dtcg_color_object(hex_str: str, *, color_space: str = "oklch") -> dict[str, Any]:
    """将 #RGB/#RRGGBB/#RRGGBBAA 转换为 W3C DTCG 2025.10 Color Module 结构化对象。"""
    hx = _normalize_hex_str(hex_str)
    if not hx:
        raise ValueError(f"非法 HEX 颜色值：{hex_str!r}")
    r = int(hx[1:3], 16) / 255.0
    g = int(hx[3:5], 16) / 255.0
    b = int(hx[5:7], 16) / 255.0
    a = int(hx[7:9], 16) / 255.0 if len(hx) == 9 else 1.0
    alpha_out: int | float = 1 if a >= 0.9999 else round(a, 4)
    hex6 = hx[:7]
    cs = str(color_space or "oklch").strip().lower()

    if cs == "srgb":
        comps = [round(r, 4), round(g, 4), round(b, 4)]
    elif cs == "oklab":
        rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
        L, ok_a, ok_b = _linear_srgb_to_oklab(rl, gl, bl)
        comps = [round(max(0.0, min(1.0, L)), 4), round(ok_a, 4), round(ok_b, 4)]
    elif cs == "oklch":
        rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
        L, ok_a, ok_b = _linear_srgb_to_oklab(rl, gl, bl)
        C = math.hypot(ok_a, ok_b)
        H = (math.degrees(math.atan2(ok_b, ok_a)) + 360.0) % 360.0 if C > 1e-6 else 0.0
        if C < 1e-4:
            C = 0.0
            H = 0.0
        comps = [round(max(0.0, min(1.0, L)), 4), round(C, 4), round(H, 2)]
    elif cs == "display-p3":
        rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
        pl_r = 0.8224619687 * rl + 0.1775380313 * gl
        pl_g = 0.0331941989 * rl + 0.9668058011 * gl
        pl_b = 0.0170826307 * rl + 0.0723974407 * gl + 0.9105199286 * bl
        comps = [round(_linear_to_srgb(pl_r), 4), round(_linear_to_srgb(pl_g), 4), round(_linear_to_srgb(pl_b), 4)]
    elif cs == "lab":
        rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
        L, la, lb = _linear_srgb_to_lab_d50(rl, gl, bl)
        comps = [round(L, 4), round(la, 4), round(lb, 4)]
    elif cs == "lch":
        rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
        L, la, lb = _linear_srgb_to_lab_d50(rl, gl, bl)
        C = math.hypot(la, lb)
        H = (math.degrees(math.atan2(lb, la)) + 360.0) % 360.0 if C > 1e-6 else 0.0
        if C < 1e-4:
            C = 0.0
            H = 0.0
        comps = [round(L, 4), round(C, 4), round(H, 2)]
    elif cs == "hsl":
        H, S, L = _srgb_to_hsl(r, g, b)
        comps = [round(H, 2), round(S, 2), round(L, 2)]
    elif cs == "hwb":
        H, _, _ = _srgb_to_hsl(r, g, b)
        W = min(r, g, b) * 100.0
        B = (1.0 - max(r, g, b)) * 100.0
        comps = [round(H, 2), round(W, 2), round(B, 2)]
    else:
        raise ValueError(f"不支持的 DTCG colorSpace：{color_space!r}")

    return {
        "colorSpace": cs,
        "components": comps,
        "alpha": alpha_out,
        "hex": hex6,
    }


def hex_to_oklch_css(hex_str: str) -> str:
    """将 #RGB/#RRGGBB/#RRGGBBAA 转换为 CSS Color 4 标准 oklch(L% C H [/ A]) 字符串。"""
    hx = _normalize_hex_str(hex_str)
    if not hx:
        raise ValueError(f"非法 HEX 颜色值：{hex_str!r}")
    r = int(hx[1:3], 16) / 255.0
    g = int(hx[3:5], 16) / 255.0
    b = int(hx[5:7], 16) / 255.0
    a = int(hx[7:9], 16) / 255.0 if len(hx) == 9 else 1.0

    rl, gl, bl = _srgb_to_linear(r), _srgb_to_linear(g), _srgb_to_linear(b)
    l_lin = 0.4122214708 * rl + 0.5363325363 * gl + 0.0514459929 * bl
    m_lin = 0.2119034982 * rl + 0.6806995451 * gl + 0.1073969566 * bl
    s_lin = 0.0883024619 * rl + 0.2817188376 * gl + 0.6299787005 * bl

    l_c = math.copysign(abs(l_lin) ** (1.0 / 3.0), l_lin)
    m_c = math.copysign(abs(m_lin) ** (1.0 / 3.0), m_lin)
    s_c = math.copysign(abs(s_lin) ** (1.0 / 3.0), s_lin)

    L = 0.2104542553 * l_c + 0.7936177850 * m_c - 0.0040720468 * s_c
    ok_a = 1.9779984951 * l_c - 2.4285922050 * m_c + 0.4505937099 * s_c
    ok_b = 0.0259040371 * l_c + 0.7827717662 * m_c - 0.8086757660 * s_c

    C = math.hypot(ok_a, ok_b)
    H = (math.degrees(math.atan2(ok_b, ok_a)) + 360.0) % 360.0 if C > 1e-6 else 0.0
    L_pct = max(0.0, min(100.0, L * 100.0))
    if C < 1e-4:
        C = 0.0
        H = 0.0
    if a < 0.9999:
        return f"oklch({L_pct:.2f}% {C:.4f} {H:.2f} / {a:.3f})"
    return f"oklch({L_pct:.2f}% {C:.4f} {H:.2f})"


def _hex_to_rgba_dict(hex_str: str) -> dict[str, float] | None:
    hx = _normalize_hex_str(hex_str)
    if not hx:
        return None
    return {
        "r": round(int(hx[1:3], 16) / 255.0, 6),
        "g": round(int(hx[3:5], 16) / 255.0, 6),
        "b": round(int(hx[5:7], 16) / 255.0, 6),
        "a": round(int(hx[7:9], 16) / 255.0, 6) if len(hx) == 9 else 1.0,
    }


def _rgba_dict_to_hex(rgba: dict[str, Any]) -> str:
    r = max(0, min(255, round(float(rgba.get("r", 0.0)) * 255.0)))
    g = max(0, min(255, round(float(rgba.get("g", 0.0)) * 255.0)))
    b = max(0, min(255, round(float(rgba.get("b", 0.0)) * 255.0)))
    a_raw = float(rgba.get("a", 1.0))
    a = max(0, min(255, round(a_raw * 255.0)))
    if a < 255:
        return f"#{r:02X}{g:02X}{b:02X}{a:02X}"
    return f"#{r:02X}{g:02X}{b:02X}"


def export_figma_variables(
    tokens: dict[str, Any],
    *,
    collection_name: str = "yf-design",
    dark_tokens: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """将 W3C DTCG 令牌导出为 Figma Variables REST 兼容 JSON（含归一化 RGBA、FLOAT/STRING 与 VARIABLE_ALIAS）。"""
    if not isinstance(tokens, dict):
        raise ValueError("tokens 必须是 W3C DTCG 字典对象。")

    flat_light = _flatten_dtcg_tree(tokens)
    flat_dark_explicit = _flatten_dtcg_tree(dark_tokens) if isinstance(dark_tokens, dict) else {}

    # 同时支持单文档中 $extensions.mode.dark 与 light/dark 分组
    ext_dark: dict[str, Any] = {}
    def _collect_ext_dark(node: Any, prefix: tuple[str, ...] = ()) -> None:
        if not isinstance(node, dict):
            return
        if "$value" in node:
            path = ".".join(prefix)
            ext = node.get("$extensions")
            if path and isinstance(ext, dict):
                mode_map = ext.get("mode") or ext.get("modes")
                if isinstance(mode_map, dict) and "dark" in mode_map:
                    ext_dark[path] = mode_map["dark"]
            return
        for k, v in node.items():
            if not str(k).startswith("$"):
                _collect_ext_dark(v, prefix + (str(k),))

    _collect_ext_dark(tokens)
    resolved_light, direct_ref_map, _ = resolve_dtcg_references(flat_light, strict_cycles=False)

    # 检测 light/dark 分组模式
    group_light: dict[str, tuple[str, dict[str, Any]]] = {}
    group_dark: dict[str, tuple[str, dict[str, Any]]] = {}
    base_entries: dict[str, dict[str, Any]] = {}
    for tpath, entry in resolved_light.items():
        parts = tpath.split(".")
        if "dark" in parts:
            sem = ".".join(p for p in parts if p != "dark")
            group_dark[sem] = (tpath, entry)
        elif "light" in parts:
            sem = ".".join(p for p in parts if p != "light")
            group_light[sem] = (tpath, entry)
        else:
            base_entries[tpath] = entry

    has_dark = bool(flat_dark_explicit or ext_dark or (group_light and group_dark))
    modes = (
        [{"modeId": "mode_light", "name": "Light"}, {"modeId": "mode_dark", "name": "Dark"}]
        if has_dark
        else [{"modeId": "mode_default", "name": "Default"}]
    )
    default_mode_id = modes[0]["modeId"]

    # 为每个逻辑路径分配稳定 variable id
    logical_paths: list[str] = []
    if group_light and group_dark:
        for tpath in base_entries:
            logical_paths.append(tpath)
        for sem in group_light:
            if sem not in logical_paths:
                logical_paths.append(sem)
    else:
        logical_paths = list(resolved_light.keys())

    id_by_path: dict[str, str] = {p: f"VariableID:{idx + 1}" for idx, p in enumerate(logical_paths)}

    def _encode_value(raw_val: Any, resolved_val: Any, ttype: str) -> tuple[Any, str, str]:
        # 保留 {a.b.c} 直接别名为 VARIABLE_ALIAS
        if isinstance(raw_val, str):
            m_alias = _DTCG_ALIAS_RE.fullmatch(raw_val.strip())
            if m_alias:
                target_path = m_alias.group(1)
                norm_target = ".".join(p for p in target_path.split(".") if p not in {"light", "dark"})
                tid = id_by_path.get(target_path) or id_by_path.get(norm_target)
                if tid:
                    rtype = "COLOR" if ttype == "color" else ("FLOAT" if ttype in {"dimension", "number"} else "STRING")
                    return {"type": "VARIABLE_ALIAS", "id": tid}, rtype, ""
        val = resolved_val if resolved_val is not None else raw_val
        hx = _normalize_hex_str(val)
        if ttype == "color" or hx:
            rgba = _hex_to_rgba_dict(hx or str(val))
            if rgba is not None:
                return rgba, "COLOR", ""
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val), "FLOAT", ""
        if isinstance(val, str):
            m_dim = _DIM_UNIT_RE.match(val.strip())
            if m_dim:
                return float(m_dim.group(1)), "FLOAT", m_dim.group(2).lower()
        return _stringify_token_value(val), "STRING", ""

    variables: list[dict[str, Any]] = []
    for lpath in logical_paths:
        if group_light and group_dark and lpath in group_light:
            src_path, entry = group_light[lpath]
            dark_entry = group_dark.get(lpath, (None, None))[1]
        else:
            src_path = lpath
            entry = resolved_light[lpath]
            dark_entry = flat_dark_explicit.get(lpath)

        ttype = str(entry.get("type") or "other").lower()
        v_light, rtype, unit = _encode_value(entry.get("raw_value"), entry.get("resolved_value"), ttype)
        values_by_mode: dict[str, Any] = {}
        if has_dark:
            values_by_mode["mode_light"] = v_light
            if lpath in ext_dark:
                v_dark, _, _ = _encode_value(ext_dark[lpath], ext_dark[lpath], ttype)
            elif dark_entry is not None:
                v_dark, _, _ = _encode_value(dark_entry.get("raw_value"), dark_entry.get("resolved_value", dark_entry.get("raw_value")), ttype)
            else:
                v_dark = v_light
            values_by_mode["mode_dark"] = v_dark
        else:
            values_by_mode["mode_default"] = v_light

        var_obj: dict[str, Any] = {
            "id": id_by_path[lpath],
            "name": lpath.replace(".", "/"),
            "resolvedType": rtype,
            "type": rtype,
            "dtcgType": ttype,
            "description": entry.get("description", ""),
            "valuesByMode": values_by_mode,
        }
        if unit:
            var_obj["unit"] = unit
        variables.append(var_obj)

    col_id = f"VariableCollectionId:{_to_kebab(collection_name)}"
    return {
        "schemaVersion": "1.0",
        "brand": collection_name,
        "collections": [
            {
                "id": col_id,
                "name": collection_name,
                "defaultModeId": default_mode_id,
                "modes": modes,
                "variableIds": [v["id"] for v in variables],
                "variables": variables,
            }
        ],
        "variables": variables,
    }


def import_figma_variables(
    figma_payload: dict[str, Any],
    *,
    mode: str | None = None,
) -> dict[str, Any]:
    """将 Figma Variables JSON（兼容 REST 标准与旧版 hex 导出）无损还原为 W3C DTCG JSON。"""
    if not isinstance(figma_payload, dict):
        raise ValueError("figma_payload 必须是 JSON 字典对象。")

    collections = figma_payload.get("collections") or []
    variables = list(figma_payload.get("variables") or [])
    modes: list[dict[str, Any]] = []
    default_mode_id: str | None = None
    if collections and isinstance(collections[0], dict):
        col0 = collections[0]
        modes = list(col0.get("modes") or [])
        default_mode_id = col0.get("defaultModeId")
        if not variables and isinstance(col0.get("variables"), list):
            variables = list(col0["variables"])

    mode_name_to_id: dict[str, str] = {}
    for m in modes:
        mid = str(m.get("modeId") or "")
        mname = str(m.get("name") or mid).strip().lower()
        if mid:
            mode_name_to_id[mname] = mid
            mode_name_to_id[mid.lower()] = mid

    primary_mode_id = default_mode_id
    if mode:
        primary_mode_id = mode_name_to_id.get(mode.strip().lower(), mode)
    elif not primary_mode_id:
        primary_mode_id = mode_name_to_id.get("light") or (modes[0]["modeId"] if modes else None)

    dark_mode_id = mode_name_to_id.get("dark")
    if dark_mode_id == primary_mode_id:
        dark_mode_id = None

    path_by_id: dict[str, str] = {}
    for v in variables:
        vid = str(v.get("id") or "")
        vname = str(v.get("name") or "").strip().replace("/", ".")
        if vid and vname:
            path_by_id[vid] = vname

    def _decode_val(val: Any, rtype: str, unit: str) -> Any:
        if isinstance(val, dict):
            if val.get("type") == "VARIABLE_ALIAS" and val.get("id"):
                ref_path = path_by_id.get(str(val["id"]), str(val["id"]))
                return f"{{{ref_path}}}"
            if {"r", "g", "b"}.issubset(val.keys()):
                return _rgba_dict_to_hex(val)
        if rtype == "FLOAT" and isinstance(val, (int, float)):
            if unit:
                num_s = str(int(val)) if float(val).is_integer() else f"{float(val):g}"
                return f"{num_s}{unit}"
            return float(val) if not float(val).is_integer() else int(val)
        return val

    dtcg_root: dict[str, Any] = {}
    for v in variables:
        vname = str(v.get("name") or "").strip()
        if not vname:
            continue
        segs = [s for s in vname.replace("/", ".").split(".") if s]
        if not segs:
            continue
        rtype = str(v.get("resolvedType") or v.get("type") or "STRING").upper()
        dtcg_type = str(v.get("dtcgType") or "").strip().lower()
        unit = str(v.get("unit") or "").strip()
        if not dtcg_type:
            if rtype == "COLOR":
                dtcg_type = "color"
            elif rtype == "FLOAT":
                dtcg_type = "dimension" if unit else "number"
            else:
                dtcg_type = "string"

        vbm = v.get("valuesByMode") or {}
        if not isinstance(vbm, dict) or not vbm:
            continue
        p_key = primary_mode_id if primary_mode_id in vbm else next(iter(vbm.keys()))
        raw_primary = _decode_val(vbm[p_key], rtype, unit)

        token_node: dict[str, Any] = {"$type": dtcg_type, "$value": raw_primary}
        desc = str(v.get("description") or "").strip()
        if desc:
            token_node["$description"] = desc
        if dark_mode_id and dark_mode_id in vbm:
            raw_dark = _decode_val(vbm[dark_mode_id], rtype, unit)
            if raw_dark != raw_primary:
                token_node["$extensions"] = {"mode": {"dark": raw_dark}}

        cur = dtcg_root
        for seg in segs[:-1]:
            cur = cur.setdefault(seg, {})
        cur[segs[-1]] = token_node

    return dtcg_root


def _flatten_dtcg_tree(
    node: Any,
    prefix: tuple[str, ...] = (),
    inherited_type: str = "",
    out: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    if out is None:
        out = {}
    if not isinstance(node, dict):
        return out
    cur_type = str(node.get("$type") or inherited_type or "").strip()
    if "$value" in node:
        path = ".".join(prefix)
        if path:
            raw_val = node["$value"]
            inferred = cur_type
            if not inferred:
                if isinstance(raw_val, str) and _HEX_COLOR_RE.match(raw_val.strip()):
                    inferred = "color"
                elif isinstance(raw_val, dict) and ("colorSpace" in raw_val or ("components" in raw_val and "hex" in raw_val)):
                    inferred = "color"
                elif isinstance(raw_val, dict) and "value" in raw_val and isinstance(raw_val.get("unit"), str):
                    u_low = raw_val["unit"].strip().lower()
                    if u_low in _DTCG_DURATION_UNITS:
                        inferred = "duration"
                    elif u_low in _DTCG_DIM_UNITS:
                        inferred = "dimension"
                    else:
                        inferred = "other"
                elif isinstance(raw_val, str) and _DIM_UNIT_RE.match(raw_val.strip()):
                    inferred = "dimension"
                elif isinstance(raw_val, str) and _DURATION_UNIT_RE.match(raw_val.strip()):
                    inferred = "duration"

                else:
                    inferred = "other"
            out[path] = {
                "path": path,
                "raw_value": raw_val,
                "type": inferred,
                "description": str(node.get("$description") or "").strip(),
            }
        return out
    for k, v in node.items():
        ks = str(k)
        if ks.startswith("$"):
            continue
        _flatten_dtcg_tree(v, prefix + (ks,), cur_type, out)
    return out


def _to_kebab(path: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", path).strip("-").lower()
    return re.sub(r"-{2,}", "-", s) or "token"


def _to_camel(path: str) -> str:
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", path) if p]
    if not parts:
        return "token"
    head = parts[0].lower()
    tail = "".join(p[:1].upper() + p[1:] for p in parts[1:])
    ident = head + tail
    if ident[0].isdigit():
        ident = "t" + ident
    return ident


def _to_snake_android(path: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_").lower()
    s = re.sub(r"_{2,}", "_", s) or "token"
    if s[0].isdigit():
        s = "t_" + s
    return s


def _format_num_compact(val: int | float) -> str:
    fv = float(val)
    if fv.is_integer():
        return str(int(fv))
    return f"{fv:g}"


def _normalize_hex_str(val: Any) -> str | None:
    if isinstance(val, dict):
        return dtcg_color_object_to_hex(val)
    if not isinstance(val, str):
        return None
    s = val.strip()
    m = _HEX_COLOR_RE.match(s)
    if not m:
        return None
    hx = m.group(1).upper()
    if len(hx) == 3:
        hx = "".join(c * 2 for c in hx)
    return f"#{hx}"


def _stringify_token_value(val: Any) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        return ", ".join(str(x) for x in val)
    if isinstance(val, dict):
        if (
            "value" in val
            and "unit" in val
            and isinstance(val["value"], (int, float))
            and not isinstance(val["value"], bool)
            and isinstance(val["unit"], str)
        ):
            return f"{_format_num_compact(val['value'])}{val['unit']}"
        if "colorSpace" in val or ("components" in val and isinstance(val.get("hex"), str)):
            hx = dtcg_color_object_to_hex(val)
            if hx:
                if len(hx) == 9:
                    r = int(hx[1:3], 16)
                    g = int(hx[3:5], 16)
                    b = int(hx[5:7], 16)
                    a = int(hx[7:9], 16) / 255.0
                    a_str = f"{a:.3f}".rstrip("0").rstrip(".")
                    return f"rgba({r}, {g}, {b}, {a_str})"
                return hx
        if all(k in val for k in ("offsetX", "offsetY", "blur", "color")):
            spread = _stringify_token_value(val.get("spread", "0px"))
            return f"{_stringify_token_value(val['offsetX'])} {_stringify_token_value(val['offsetY'])} {_stringify_token_value(val['blur'])} {spread} {_stringify_token_value(val['color'])}"
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def resolve_dtcg_references(
    flat_tokens: dict[str, dict[str, Any]],
    *,
    strict_cycles: bool = True,
) -> tuple[dict[str, dict[str, Any]], dict[str, str], list[str]]:
    """W3C DTCG `{token.path}` 别名引用解析器：支持多跳、循环引用检测（strict_cycles=True 时抛 ValueError）与悬空引用告警。"""
    resolved_tokens: dict[str, dict[str, Any]] = {k: dict(v) for k, v in flat_tokens.items()}
    direct_ref_map: dict[str, str] = {}
    warnings: list[str] = []
    resolved_cache: dict[str, Any] = {}

    def _resolve_one(path: str, stack: list[str]) -> tuple[Any, bool]:
        if path in resolved_cache:
            return resolved_cache[path], True
        entry = resolved_tokens[path]
        raw_val = entry.get("raw_value")
        if not isinstance(raw_val, str) or "{" not in raw_val:
            resolved_cache[path] = raw_val
            return raw_val, True

        stripped = raw_val.strip()
        exact_m = _DTCG_ALIAS_RE.fullmatch(stripped)
        if exact_m:
            target = exact_m.group(1)
            direct_ref_map[path] = target
            if target not in resolved_tokens:
                msg = f"{path} -> {target} (悬空引用：目标令牌不存在)"
                if msg not in warnings:
                    warnings.append(msg)
                return raw_val, False
            if target in stack:
                cycle = stack[stack.index(target):] + [target]
                if strict_cycles:
                    raise ValueError(f"检测到 W3C DTCG 循环引用: {' -> '.join(cycle)}")
                msg = f"{path} -> {' -> '.join(cycle)} (循环引用)"
                if msg not in warnings:
                    warnings.append(msg)
                return raw_val, False
            val, ok_flag = _resolve_one(target, stack + [target])
            if ok_flag:
                resolved_cache[path] = val
            return val, ok_flag

        ok_all = True

        def _repl(m: re.Match[str]) -> str:
            nonlocal ok_all
            target = m.group(1)
            if target not in resolved_tokens:
                msg = f"{path} -> {target} (悬空引用：目标令牌不存在)"
                if msg not in warnings:
                    warnings.append(msg)
                ok_all = False
                return m.group(0)
            if target in stack:
                cycle = stack[stack.index(target):] + [target]
                if strict_cycles:
                    raise ValueError(f"检测到 W3C DTCG 循环引用: {' -> '.join(cycle)}")
                msg = f"{path} -> {' -> '.join(cycle)} (循环引用)"
                if msg not in warnings:
                    warnings.append(msg)
                ok_all = False
                return m.group(0)
            sub_val, sub_ok = _resolve_one(target, stack + [target])
            if not sub_ok:
                ok_all = False
                return m.group(0)
            return _stringify_token_value(sub_val)

        replaced = _DTCG_ALIAS_RE.sub(_repl, raw_val)
        if ok_all:
            resolved_cache[path] = replaced
        return replaced, ok_all

    for tpath, entry in resolved_tokens.items():
        val, ok_flag = _resolve_one(tpath, [tpath])
        entry["resolved_value"] = val
        entry["resolved_ok"] = ok_flag

    return resolved_tokens, direct_ref_map, warnings


def compile_dtcg_tokens(
    input_path: Path | str,
    out_dir: Path | str,
    *,
    brand_name: str = "Studio",
    formats: tuple[str, ...] | list[str] | str | None = None,
    audit_contrast: bool = False,
    fix_contrast: bool = False,
    contrast_level: str = "AA",
    sarif_out: Path | str | None = None,
    output_references: bool = False,
    strict_cycles: bool = False,
    resolver_contexts: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Style Dictionary 级六端令牌编译器：解析 W3C DTCG JSON（含 {a.b.c} 递归别名、环路/缺失检测）并输出 6 端生产产物。"""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"找不到 DTCG 令牌文件：{in_path}")
    raw_doc = read_json(in_path)
    if not isinstance(raw_doc, dict):
        raise ValueError("DTCG 令牌文件顶层必须是 JSON 对象。")

    resolved_from_resolver = False
    resolved_contexts_out: dict[str, str] | None = None
    if isinstance(raw_doc.get("resolutionOrder"), list) and ("sets" in raw_doc or "modifiers" in raw_doc):
        from .dtcg_resolver import resolve_dtcg_resolver

        resolver_res = resolve_dtcg_resolver(in_path, contexts=resolver_contexts)
        raw_doc = resolver_res["tokens"]
        resolved_from_resolver = True
        resolved_contexts_out = resolver_res["resolved_contexts"]

    selected_formats = _normalize_compile_formats(formats)
    contrast_audit_res: dict[str, Any] | None = None
    if audit_contrast or fix_contrast:
        from .dtcg_contrast import audit_dtcg_contrast as _audit_dtcg_contrast

        contrast_audit_res = _audit_dtcg_contrast(
            in_path,
            out_dir=out_dir,
            level=contrast_level,
            fix=bool(fix_contrast),
            sarif_out=sarif_out,
            report_html=True,
        )
        fixed_tok_path = contrast_audit_res.get("files", {}).get("fixed_tokens")
        if fix_contrast and fixed_tok_path and Path(fixed_tok_path).is_file():
            raw_doc = read_json(Path(fixed_tok_path))
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    flat = _flatten_dtcg_tree(raw_doc)
    flat, direct_ref_map, unresolved_warnings = resolve_dtcg_references(flat, strict_cycles=strict_cycles)
    unresolved_refs: list[dict[str, str]] = []
    cycle_refs: list[dict[str, Any]] = []
    resolved_map: dict[str, Any] = {}
    alias_count = 0
    resolved_count = 0

    def _resolve_token(path: str, stack: list[str]) -> tuple[Any, bool]:
        if path in resolved_map:
            return resolved_map[path], True
        entry = flat[path]
        raw_val = entry["raw_value"]
        if not isinstance(raw_val, str) or "{" not in raw_val:
            resolved_map[path] = raw_val
            return raw_val, True

        stripped = raw_val.strip()
        exact_m = _DTCG_ALIAS_RE.fullmatch(stripped)
        if exact_m:
            target = exact_m.group(1)
            if target not in flat:
                unresolved_refs.append({"token": path, "ref": target})
                return raw_val, False
            if target in stack:
                cycle_refs.append({"token": path, "cycle": stack[stack.index(target):] + [target]})
                return raw_val, False
            val, ok_flag = _resolve_token(target, stack + [target])
            if ok_flag:
                resolved_map[path] = val
            return val, ok_flag

        ok_all = True

        def _repl(m: re.Match[str]) -> str:
            nonlocal ok_all
            target = m.group(1)
            if target not in flat:
                unresolved_refs.append({"token": path, "ref": target})
                ok_all = False
                return m.group(0)
            if target in stack:
                cycle_refs.append({"token": path, "cycle": stack[stack.index(target):] + [target]})
                ok_all = False
                return m.group(0)
            sub_val, sub_ok = _resolve_token(target, stack + [target])
            if not sub_ok:
                ok_all = False
                return m.group(0)
            return _stringify_token_value(sub_val)

        replaced = _DTCG_ALIAS_RE.sub(_repl, raw_val)
        if ok_all:
            resolved_map[path] = replaced
        return replaced, ok_all

    for tpath, entry in flat.items():
        raw_val = entry["raw_value"]
        has_alias = isinstance(raw_val, str) and bool(_DTCG_ALIAS_RE.search(raw_val))
        if has_alias:
            alias_count += 1
        val, ok_flag = _resolve_token(tpath, [tpath])
        entry["resolved_value"] = val
        entry["resolved_ok"] = ok_flag
        if has_alias and ok_flag:
            resolved_count += 1

    # 分类浅/深语义令牌
    base_tokens: list[tuple[str, dict[str, Any]]] = []
    light_tokens: list[tuple[str, str, dict[str, Any]]] = []
    dark_tokens: list[tuple[str, str, dict[str, Any]]] = []
    for tpath, entry in flat.items():
        parts = tpath.split(".")
        if "dark" in parts:
            sem_key = _to_kebab(".".join(p for p in parts if p != "dark"))
            dark_tokens.append((sem_key, tpath, entry))
        elif "light" in parts:
            sem_key = _to_kebab(".".join(p for p in parts if p != "light"))
            light_tokens.append((sem_key, tpath, entry))
        else:
            base_tokens.append((tpath, entry))

    # 对比度自动体检
    contrast_checks: dict[str, Any] = {}
    light_hex_by_leaf: dict[str, str] = {}
    dark_hex_by_leaf: dict[str, str] = {}
    for _, tpath, entry in light_tokens:
        hx = _normalize_hex_str(entry["resolved_value"])
        if hx and len(hx) == 7:
            light_hex_by_leaf[tpath.split(".")[-1].lower()] = hx
    for _, tpath, entry in dark_tokens:
        hx = _normalize_hex_str(entry["resolved_value"])
        if hx and len(hx) == 7:
            dark_hex_by_leaf[tpath.split(".")[-1].lower()] = hx
    if not light_hex_by_leaf:
        for tpath, entry in base_tokens:
            hx = _normalize_hex_str(entry["resolved_value"])
            if hx and len(hx) == 7:
                light_hex_by_leaf[tpath.split(".")[-1].lower()] = hx

    for mode_label, hmap in (("light", light_hex_by_leaf), ("dark", dark_hex_by_leaf)):
        for fg_k, bg_k, tag in (
            ("fg", "bg", "fg_bg"),
            ("text", "bg", "text_bg"),
            ("foreground", "background", "foreground_background"),
            ("accent-btn-fg", "accent-btn-bg", "btn"),
        ):
            if fg_k in hmap and bg_k in hmap:
                wc = palette.check_wcag_contrast(hmap[fg_k], hmap[bg_k])
                wc["apca_lc"] = round(palette.apca_contrast(hmap[fg_k], hmap[bg_k]), 2)
                contrast_checks[f"{mode_label}_{tag}"] = wc

    files_map: dict[str, str] = {}

    def _css_val_for(tpath: str, entry: dict[str, Any]) -> str:
        if output_references and tpath in direct_ref_map:
            target = direct_ref_map[tpath]
            if target in flat:
                return f"var(--{_to_kebab(target)})"
        return _stringify_token_value(entry["resolved_value"])

    # 1. tokens.css
    if "css" in selected_formats:
        css_lines = [
            f"/* Generated by yf-design compile_dtcg_tokens — {brand_name} */",
            ":root {",
        ]
        emitted_root: set[str] = set()

        def _css_val_for(tpath: str, entry: dict[str, Any]) -> str:
            if output_references and tpath in direct_ref_map:
                target = direct_ref_map[tpath]
                if target in flat:
                    return f"var(--{_to_kebab(target)})"
            return _stringify_token_value(entry["resolved_value"])
        for tpath, entry in base_tokens:
            var_name = f"--{_to_kebab(tpath)}"
            if var_name not in emitted_root:
                css_lines.append(f"  {var_name}: {_css_val_for(tpath, entry)};")
                emitted_root.add(var_name)
        for sem_key, tpath, entry in light_tokens:
            val_s = _css_val_for(tpath, entry)
            for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                if var_name not in emitted_root:
                    css_lines.append(f"  {var_name}: {val_s};")
                    emitted_root.add(var_name)
        css_lines.append("}")
        if dark_tokens:
            css_lines.append("")
            css_lines.append("@media (prefers-color-scheme: dark) {")
            css_lines.append("  :root {")
            seen_dark: set[str] = set()
            for sem_key, tpath, entry in dark_tokens:
                val_s = _css_val_for(tpath, entry)
                for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                    if var_name not in seen_dark:
                        css_lines.append(f"    {var_name}: {val_s};")
                        seen_dark.add(var_name)
            css_lines.append("  }")
            css_lines.append("}")
            css_lines.append("")
            css_lines.append('[data-theme="dark"] {')
            seen_dark_attr: set[str] = set()
            for sem_key, tpath, entry in dark_tokens:
                val_s = _css_val_for(tpath, entry)
                for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                    if var_name not in seen_dark_attr:
                        css_lines.append(f"  {var_name}: {val_s};")
                        seen_dark_attr.add(var_name)
            css_lines.append("}")
        css_path = out_root / "tokens.css"
        css_path.write_text("\n".join(css_lines) + "\n", encoding="utf-8")
        files_map["css"] = str(css_path)

    # 2. tailwind-v4.css (@import "tailwindcss" + @custom-variant dark + @theme inline OKLCH, zero circular refs)
    if "tailwind" in selected_formats or "tailwind-v4" in selected_formats:
        def _tw_var_name(tpath: str, entry: dict[str, Any]) -> str:
            kebab = _to_kebab(tpath)
            ttype = entry["type"].lower()
            if ttype == "color" and not kebab.startswith("color-"):
                return f"--color-{kebab}"
            if ttype == "fontfamily" and not kebab.startswith("font-"):
                return f"--font-{kebab}"
            if ("spacing" in kebab or "space" in kebab) and not kebab.startswith("spacing-"):
                return f"--spacing-{kebab}"
            if "radius" in kebab and not kebab.startswith("radius-"):
                return f"--radius-{kebab}"
            if "shadow" in kebab and not kebab.startswith("shadow-"):
                return f"--shadow-{kebab}"
            return f"--{kebab}"

        def _tw_value_for(tpath: str, entry: dict[str, Any], current_var: str) -> str:
            if output_references and tpath in direct_ref_map:
                target = direct_ref_map[tpath]
                if target in flat:
                    ref_var = _tw_var_name(target, flat[target])
                    if ref_var != current_var:
                        return f"var({ref_var})"
            resolved = entry["resolved_value"]
            hx = _normalize_hex_str(resolved)
            if hx:
                return hex_to_oklch_css(hx)
            return _stringify_token_value(resolved)

        tw_lines = [
            f"/* Generated by yf-design compile_dtcg_tokens — Tailwind CSS v4 @theme inline ({brand_name}) */",
            '@import "tailwindcss";',
            '@custom-variant dark (&:where([data-theme="dark"], [data-theme="dark"] *));',
            "",
            "@theme inline {",
        ]
        seen_tw: set[str] = set()
        for tpath, entry in base_tokens:
            tw_var = _tw_var_name(tpath, entry)
            if tw_var not in seen_tw:
                tw_lines.append(f"  {tw_var}: {_tw_value_for(tpath, entry, tw_var)};")
                seen_tw.add(tw_var)
        for sem_key, tpath, entry in light_tokens:
            for cand_path in (sem_key, tpath):
                tw_var = _tw_var_name(cand_path, entry)
                if tw_var not in seen_tw:
                    tw_lines.append(f"  {tw_var}: {_tw_value_for(tpath, entry, tw_var)};")
                    seen_tw.add(tw_var)
        # Emit remaining dark-only tokens if no light counterpart existed
        if not light_tokens:
            for _, tpath, entry in dark_tokens:
                tw_var = _tw_var_name(tpath, entry)
                if tw_var not in seen_tw:
                    tw_lines.append(f"  {tw_var}: {_tw_value_for(tpath, entry, tw_var)};")
                    seen_tw.add(tw_var)
        tw_lines.append("}")

        # Collect dark overrides from dark_tokens OR $extensions.mode.dark
        ext_dark_pairs: list[tuple[str, Any, dict[str, Any]]] = []
        def _walk_ext_dark(node: Any, prefix: tuple[str, ...] = ()) -> None:
            if not isinstance(node, dict):
                return
            if "$value" in node:
                tp = ".".join(prefix)
                ext = node.get("$extensions")
                if tp in flat and isinstance(ext, dict):
                    mm = ext.get("mode") or ext.get("modes")
                    if isinstance(mm, dict) and "dark" in mm:
                        ext_dark_pairs.append((tp, mm["dark"], flat[tp]))
                return
            for k, v in node.items():
                if not str(k).startswith("$"):
                    _walk_ext_dark(v, prefix + (str(k),))
        _walk_ext_dark(raw_doc)

        if dark_tokens or ext_dark_pairs:
            tw_lines.extend(["", '[data-theme="dark"] {'])
            seen_tw_dark: set[str] = set()
            for sem_key, tpath, entry in dark_tokens:
                tw_var = _tw_var_name(sem_key, entry)
                if tw_var not in seen_tw_dark:
                    tw_lines.append(f"  {tw_var}: {_tw_value_for(tpath, entry, tw_var)};")
                    seen_tw_dark.add(tw_var)
            for tp, dval, entry in ext_dark_pairs:
                tw_var = _tw_var_name(tp, entry)
                if tw_var not in seen_tw_dark:
                    hx = _normalize_hex_str(dval)
                    out_v = hex_to_oklch_css(hx) if hx else _stringify_token_value(dval)
                    tw_lines.append(f"  {tw_var}: {out_v};")
                    seen_tw_dark.add(tw_var)
            tw_lines.append("}")

        tw_path = out_root / "tailwind-v4.css"
        tw_path.write_text("\n".join(tw_lines) + "\n", encoding="utf-8")
        if "tailwind" in selected_formats:
            files_map["tailwind"] = str(tw_path)
        if "tailwind-v4" in selected_formats:
            files_map["tailwind-v4"] = str(tw_path)

    # 3. tokens.scss
    if "scss" in selected_formats:
        scss_lines = [f"// Generated by yf-design compile_dtcg_tokens — {brand_name}"]
        seen_scss: set[str] = set()

        def _scss_val_for(tpath: str, entry: dict[str, Any]) -> str:
            if output_references and tpath in direct_ref_map:
                target = direct_ref_map[tpath]
                if target in flat:
                    return f"${_to_kebab(target)}"
            return _stringify_token_value(entry["resolved_value"])
        for tpath, entry in flat.items():
            sname = f"${_to_kebab(tpath)}"
            if sname not in seen_scss:
                scss_lines.append(f"{sname}: {_scss_val_for(tpath, entry)};")
                seen_scss.add(sname)
        if light_tokens:
            scss_lines.extend(["", "$tokens-light: ("])
            for sem_key, tpath, entry in light_tokens:
                scss_lines.append(f"  '{sem_key}': {_scss_val_for(tpath, entry)},")
            scss_lines.append(");")
        if dark_tokens:
            scss_lines.extend(["", "$tokens-dark: ("])
            for sem_key, tpath, entry in dark_tokens:
                scss_lines.append(f"  '{sem_key}': {_scss_val_for(tpath, entry)},")
            scss_lines.append(");")
        scss_path = out_root / "tokens.scss"
        scss_path.write_text("\n".join(scss_lines) + "\n", encoding="utf-8")
        files_map["scss"] = str(scss_path)

    # 4. figma-variables.json (REST-compatible bidirectional Figma Variables payload)
    if "figma" in selected_formats:
        figma_doc = export_figma_variables(raw_doc, collection_name=f"{brand_name} Tokens")
        figma_path = out_root / "figma-variables.json"
        write_json(figma_path, figma_doc)
        files_map["figma"] = str(figma_path)

    # 5. DesignTokens.swift
    if "swift" in selected_formats:
        swift_lines = [
            f"// Generated by yf-design compile_dtcg_tokens — {brand_name}",
            "import SwiftUI",
            "",
            "public enum DesignTokens {",
        ]
        seen_swift: set[str] = set()
        for tpath, entry in flat.items():
            ident = _to_camel(tpath)
            if ident in seen_swift:
                continue
            seen_swift.add(ident)
            val = entry["resolved_value"]
            hx = _normalize_hex_str(val)
            if hx and len(hx) in (7, 9):
                r = int(hx[1:3], 16) / 255.0
                g = int(hx[3:5], 16) / 255.0
                b = int(hx[5:7], 16) / 255.0
                a = int(hx[7:9], 16) / 255.0 if len(hx) == 9 else 1.0
                swift_lines.append(
                    f"    public static let {ident} = Color(red: {r:.4f}, green: {g:.4f}, blue: {b:.4f}, opacity: {a:.4f})"
                )
            elif isinstance(val, str) and re.fullmatch(r"-?\d+(?:\.\d+)?px", val.strip()):
                num = float(val.strip()[:-2])
                swift_lines.append(f"    public static let {ident}: CGFloat = {num:.2f}")
            else:
                escaped = _stringify_token_value(val).replace("\\", "\\\\").replace('"', '\\"')
                swift_lines.append(f'    public static let {ident}: String = "{escaped}"')
        swift_lines.append("}")
        swift_path = out_root / "DesignTokens.swift"
        swift_path.write_text("\n".join(swift_lines) + "\n", encoding="utf-8")
        files_map["swift"] = str(swift_path)

    # 6. colors.xml
    if "android" in selected_formats:
        xml_lines = [
            '<?xml version="1.0" encoding="utf-8"?>',
            f"<!-- Generated by yf-design compile_dtcg_tokens — {brand_name} -->",
            "<resources>",
        ]
        seen_android: set[str] = set()
        for tpath, entry in flat.items():
            hx = _normalize_hex_str(entry["resolved_value"])
            if not hx:
                continue
            aname = _to_snake_android(tpath)
            if aname in seen_android:
                continue
            seen_android.add(aname)
            xml_lines.append(f'    <color name="{aname}">{hx}</color>')
        xml_lines.append("</resources>")
        xml_path = out_root / "colors.xml"
        xml_path.write_text("\n".join(xml_lines) + "\n", encoding="utf-8")
        files_map["android"] = str(xml_path)

    if "design-md" in selected_formats:
        from .design_md import export_design_md as _export_design_md

        md_path = out_root / "DESIGN.md"
        md_path.write_text(_export_design_md(raw_doc, name=brand_name), encoding="utf-8")
        files_map["design-md"] = str(md_path)

    # 8. tokens.2025.json (W3C DTCG 2025.10 First Stable Standard)
    if "dtcg-2025" in selected_formats:
        def _to_2025_tree(node: Any, prefix: tuple[str, ...] = (), inherited_type: str = "") -> Any:
            if not isinstance(node, dict):
                return node
            cur_type = str(node.get("$type") or inherited_type or "").strip()
            if "$value" in node:
                tpath = ".".join(prefix)
                entry = flat.get(tpath)
                val = entry["resolved_value"] if entry is not None else node["$value"]
                eff_type = (entry["type"] if entry is not None else cur_type).lower()
                out_node = dict(node)
                if eff_type == "color" or _normalize_hex_str(val) is not None:
                    hx = _normalize_hex_str(val)
                    if hx:
                        out_node["$type"] = "color"
                        out_node["$value"] = hex_to_dtcg_color_object(hx, color_space="oklch")
                        return out_node
                if eff_type == "dimension" or (isinstance(val, str) and _DIM_UNIT_RE.match(val.strip())):
                    if (
                        isinstance(val, dict)
                        and isinstance(val.get("value"), (int, float))
                        and not isinstance(val.get("value"), bool)
                        and isinstance(val.get("unit"), str)
                    ):
                        num = float(val["value"])
                        out_node["$type"] = "dimension"
                        out_node["$value"] = {"value": int(num) if num.is_integer() else num, "unit": val["unit"]}
                        return out_node
                    if isinstance(val, str):
                        mdim = _DIM_UNIT_RE.match(val.strip())
                        if mdim:
                            num = float(mdim.group(1))
                            out_node["$type"] = "dimension"
                            out_node["$value"] = {"value": int(num) if num.is_integer() else num, "unit": mdim.group(2).lower()}
                            return out_node
                if eff_type == "duration" or (isinstance(val, str) and _DURATION_UNIT_RE.match(val.strip())):
                    if (
                        isinstance(val, dict)
                        and isinstance(val.get("value"), (int, float))
                        and not isinstance(val.get("value"), bool)
                        and isinstance(val.get("unit"), str)
                    ):
                        num = float(val["value"])
                        out_node["$type"] = "duration"
                        out_node["$value"] = {"value": int(num) if num.is_integer() else num, "unit": val["unit"]}
                        return out_node
                    if isinstance(val, str):
                        mdur = _DURATION_UNIT_RE.match(val.strip())
                        if mdur:
                            num = float(mdur.group(1))
                            out_node["$type"] = "duration"
                            out_node["$value"] = {"value": int(num) if num.is_integer() else num, "unit": mdur.group(2).lower()}
                            return out_node
                out_node["$value"] = val
                return out_node
            out_dict: dict[str, Any] = {}
            for k, v in node.items():
                if str(k).startswith("$"):
                    out_dict[k] = v
                else:
                    out_dict[k] = _to_2025_tree(v, prefix + (str(k),), cur_type)
            return out_dict

        d25_doc = _to_2025_tree(raw_doc)
        d25_path = out_root / "tokens.2025.json"
        write_json(d25_path, d25_doc)
        files_map["dtcg-2025"] = str(d25_path)

    manifest_path = out_root / "compile_manifest.json"
    files_map["manifest"] = str(manifest_path)
    manifest: dict[str, Any] = {
        "ok": len(unresolved_refs) == 0 and len(cycle_refs) == 0,
        "brand": brand_name,
        "source": str(in_path),
        "formats": list(selected_formats),
        "token_count": len(flat),
        "alias_count": alias_count,
        "resolved_count": resolved_count,
        "references_resolved": resolved_count,
        "unresolved_references": unresolved_warnings,
        "output_references": bool(output_references),
        "unresolved_refs": unresolved_refs,
        "cycle_refs": cycle_refs,
        "contrast_checks": contrast_checks,
        "files": files_map,
    }
    if contrast_audit_res is not None:
        manifest["contrast_audit"] = contrast_audit_res
    if resolved_from_resolver:
        manifest["resolved_from_resolver"] = True
        manifest["resolver_contexts"] = resolved_contexts_out or {}
    write_json(manifest_path, manifest)
    return manifest
