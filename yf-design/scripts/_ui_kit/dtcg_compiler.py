"""ui_kit 令牌编译、左移无障碍门禁与跨客户端响应式邮件模块。"""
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
_DTCG_ALIAS_RE = re.compile(r"\{([a-zA-Z0-9_.\-/]+)\}")
_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _normalize_compile_formats(formats: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    if formats is None:
        return COMPILE_TOKEN_FORMATS
    raw_items = formats.split(",") if isinstance(formats, str) else list(formats)
    cleaned = [str(item).strip().lower() for item in raw_items if str(item).strip()]
    if not cleaned or "all" in cleaned:
        return COMPILE_TOKEN_FORMATS
    invalid = [item for item in cleaned if item not in COMPILE_TOKEN_FORMATS]
    if invalid:
        raise ValueError(
            f"不支持的编译目标格式：{', '.join(invalid)}（可选：all, {', '.join(COMPILE_TOKEN_FORMATS)}）"
        )
    return tuple(fmt for fmt in COMPILE_TOKEN_FORMATS if fmt in cleaned)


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
                elif isinstance(raw_val, str) and re.match(r"^-?\d+(?:\.\d+)?(?:px|rem|em|%|vw|vh)$", raw_val.strip()):
                    inferred = "dimension"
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


def _normalize_hex_str(val: Any) -> str | None:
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
        if all(k in val for k in ("offsetX", "offsetY", "blur", "color")):
            spread = val.get("spread", "0px")
            return f"{val['offsetX']} {val['offsetY']} {val['blur']} {spread} {val['color']}"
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
) -> dict[str, Any]:
    """Style Dictionary 级六端令牌编译器：解析 W3C DTCG JSON（含 {a.b.c} 递归别名、环路/缺失检测）并输出 6 端生产产物。"""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"找不到 DTCG 令牌文件：{in_path}")
    raw_doc = read_json(in_path)
    if not isinstance(raw_doc, dict):
        raise ValueError("DTCG 令牌文件顶层必须是 JSON 对象。")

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

    # 2. tailwind-v4.css
    if "tailwind" in selected_formats:
        tw_lines = [
            f"/* Generated by yf-design compile_dtcg_tokens — Tailwind v4 @theme ({brand_name}) */",
            "@theme {",
        ]
        seen_tw: set[str] = set()
        for tpath, entry in flat.items():
            val_s = _css_val_for(tpath, entry)
            kebab = _to_kebab(tpath)
            ttype = entry["type"].lower()
            if ttype == "color" and not kebab.startswith("color-"):
                tw_var = f"--color-{kebab}"
            elif ttype == "fontfamily" and not kebab.startswith("font-"):
                tw_var = f"--font-{kebab}"
            elif ("spacing" in kebab or "space" in kebab) and not kebab.startswith("spacing-"):
                tw_var = f"--spacing-{kebab}"
            elif "radius" in kebab and not kebab.startswith("radius-"):
                tw_var = f"--radius-{kebab}"
            else:
                tw_var = f"--{kebab}"
            if tw_var not in seen_tw:
                tw_lines.append(f"  {tw_var}: {_stringify_token_value(entry['resolved_value'])};")
                seen_tw.add(tw_var)
        tw_lines.append("}")
        tw_path = out_root / "tailwind-v4.css"
        tw_path.write_text("\n".join(tw_lines) + "\n", encoding="utf-8")
        files_map["tailwind"] = str(tw_path)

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

    # 4. figma-variables.json
    if "figma" in selected_formats:
        has_modes = bool(light_tokens and dark_tokens)
        modes = (
            [{"modeId": "light", "name": "Light"}, {"modeId": "dark", "name": "Dark"}]
            if has_modes
            else [{"modeId": "default", "name": "Default"}]
        )
        figma_vars: list[dict[str, Any]] = []
        if has_modes:
            dark_by_sem = {sem_key: entry for sem_key, _, entry in dark_tokens}
            for sem_key, tpath, entry in light_tokens:
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                d_entry = dark_by_sem.get(sem_key)
                figma_vars.append({
                    "name": sem_key.replace("-", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {
                        "light": entry["resolved_value"],
                        "dark": d_entry["resolved_value"] if d_entry else entry["resolved_value"],
                    },
                })
            for tpath, entry in base_tokens:
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                figma_vars.append({
                    "name": tpath.replace(".", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {
                        "light": entry["resolved_value"],
                        "dark": entry["resolved_value"],
                    },
                })
        else:
            for tpath, entry in flat.items():
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                figma_vars.append({
                    "name": tpath.replace(".", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {"default": entry["resolved_value"]},
                })
        figma_doc = {
            "brand": brand_name,
            "collections": [
                {
                    "name": f"{brand_name} Tokens",
                    "modes": modes,
                    "variables": figma_vars,
                }
            ],
        }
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
    write_json(manifest_path, manifest)
    return manifest
