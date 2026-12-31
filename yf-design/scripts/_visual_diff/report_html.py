"""yf-design 视觉回归 HTML 报告与趋势看板 SVG 渲染模块（零 CDN、浅/深双模式）。"""
from __future__ import annotations

from datetime import datetime
import html
from pathlib import Path
import re
from typing import Any
from urllib.parse import quote

from .metrics import _format_diff_pct_label


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _render_regression_report_html(
    *,
    title: str,
    baseline_dir: Path,
    current_dir: Path,
    summary: dict[str, Any],
    items: list[dict[str, Any]],
    palette_name: str,
    delta_e_threshold: float,
    max_diff_ratio: float,
) -> str:
    """生成零 CDN、浅/深双模式、全无障碍且通过 ui_audit 零误差门禁的交互式视觉回归测试套件看板。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    # AAA (>=7:1) 且红绿色盲可分（protanopia/deuteranopia ΔE >= 8.0）的语义状态色，零 Tailwind 脏色
    light_vars.update({
        "--pass-bg": "#E3F3F7",
        "--pass-fg": "#0A4A63",
        "--fail-bg": "#FCEAE7",
        "--fail-fg": "#8C1D18",
        "--added-bg": "#EAEBF9",
        "--added-fg": "#262A78",
        "--missing-bg": "#FBF1DF",
        "--missing-fg": "#6E3B07",
    })
    dark_vars.update({
        "--pass-bg": "#0D2C36",
        "--pass-fg": "#A8E6F7",
        "--fail-bg": "#3D1715",
        "--fail-fg": "#FFC2BC",
        "--added-bg": "#1A1E40",
        "--added-fg": "#C5CCFF",
        "--missing-bg": "#38250B",
        "--missing-fg": "#FFD89E",
    })

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_base = html.escape(baseline_dir.name or str(baseline_dir))
    esc_curr = html.escape(current_dir.name or str(current_dir))
    esc_pal = html.escape(palette_name)

    cards_html_parts: list[str] = []
    for idx, it in enumerate(items):
        status = str(it["status"])
        status_cls = f"status-{status.lower()}"
        rel_path = str(it["rel_path"])
        esc_rel = html.escape(rel_path)
        esc_rel_attr = html.escape(rel_path, quote=True)

        if status in ("PASS", "FAIL"):
            ssim_str = f"{float(it['ssim']):.4f}"
            de_p95_str = f"{float(it['delta_e_p95']):.2f}"
            pct_str = _format_diff_pct_label(int(it["diff_pixels"]), float(it["diff_pct"]))
            metrics_html = (
                '<div class="metric-row" aria-label="回归量化指标">'
                f'<span class="metric-pill">SSIM {ssim_str}</span>'
                f'<span class="metric-pill">ΔE P95 {de_p95_str}</span>'
                f'<span class="metric-pill">差异占比 {html.escape(pct_str)}</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(it["baseline_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            c_src = html.escape(quote(str(it["current_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            h_src = html.escape(quote(str(it["heatmap_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            default_view = "diff" if status == "FAIL" else "side"
            sel_side = "true" if default_view == "side" else "false"
            sel_diff = "true" if default_view == "diff" else "false"
            sel_slider = "true" if default_view == "slider" else "false"
            hid_side = "" if default_view == "side" else " hidden"
            hid_diff = "" if default_view == "diff" else " hidden"
            hid_slider = "" if default_view == "slider" else " hidden"
            slider_id = f"vr-slider-{idx}"
            views_html = (
                f'<div class="view-tabs" role="tablist" aria-label="视图切换：{esc_rel_attr}">'
                f'<button type="button" class="view-tab" role="tab" data-view="side" aria-selected="{sel_side}">并排对照</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="diff" aria-selected="{sel_diff}">差异热力图</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="slider" aria-selected="{sel_slider}">滑块对比</button>'
                "</div>"
                f'<div class="view-panel" data-panel="side"{hid_side}>'
                '  <div class="sbs-grid">'
                f'    <figure class="img-box"><figcaption>基线图像 (Baseline)</figcaption><img src="{b_src}" alt="基线图像：{esc_rel_attr}" loading="lazy"></figure>'
                f'    <figure class="img-box"><figcaption>当前图像 (Current)</figcaption><img src="{c_src}" alt="当前图像：{esc_rel_attr}" loading="lazy"></figure>'
                "  </div>"
                "</div>"
                f'<div class="view-panel" data-panel="diff"{hid_diff}>'
                f'  <figure class="img-box"><figcaption>感知差异热力图 (CIE Lab ΔE)</figcaption><img src="{h_src}" alt="差异热力图：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
                f'<div class="view-panel" data-panel="slider"{hid_slider}>'
                '  <div class="slider-stage" style="--pos: 50%;">'
                f'    <img class="slider-base" src="{b_src}" alt="滑块基线图像：{esc_rel_attr}" loading="lazy">'
                f'    <img class="slider-over" src="{c_src}" alt="滑块当前图像：{esc_rel_attr}" loading="lazy">'
                '    <div class="slider-divider" aria-hidden="true"></div>'
                "  </div>"
                '  <div class="slider-ctrl">'
                f'    <label for="{slider_id}">拖动滑块对比基线与当前</label>'
                f'    <input id="{slider_id}" class="slider-input" type="range" min="0" max="100" value="50" aria-label="拖动对比基线与当前图像：{esc_rel_attr}">'
                "  </div>"
                "</div>"
            )
        elif status == "ADDED":
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">仅当前目录新增</span>'
                "</div>"
            )
            c_src = html.escape(quote(str(it["current_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>新增图像（基线目录尚无此文件）</figcaption><img src="{c_src}" alt="新增当前图像：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
            )
        else:
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">当前目录缺失（阻断）</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(it["baseline_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>缺失图像（仅基线目录存在）</figcaption><img src="{b_src}" alt="缺失基线图像：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
            )

        cards_html_parts.append(
            f'<article class="vr-card" data-status="{status}">'
            '  <div class="card-head">'
            f'    <h3 class="card-path" title="{esc_rel_attr}">{esc_rel}</h3>'
            f'    <span class="status-badge {status_cls}">{status}</span>'
            "  </div>"
            f"  {metrics_html}"
            f"  {views_html}"
            "</article>"
        )

    cards_block = "\n".join(cards_html_parts) if cards_html_parts else '<p class="empty-note">当前对比目录未发现位图文件。</p>'
    overall_badge = "PASS" if summary["failed"] == 0 and summary["missing"] == 0 else "FAIL"
    overall_cls = "status-pass" if overall_badge == "PASS" else "status-fail"

    return f"""<!DOCTYPE html>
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
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.5rem, 3vw, 2.125rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.ctrl-btn, .filter-btn, .view-tab {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.ctrl-btn:hover, .filter-btn:hover, .view-tab:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible, .filter-btn:focus-visible, .view-tab:focus-visible, .slider-input:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.filter-btn[aria-pressed="true"], .view-tab[aria-selected="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}}
.kpi-label {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.kpi-value {{
  font-size: 1.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
  line-height: 1.2;
}}
.kpi-sub {{
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
  color: var(--fg-sec);
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 24px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0 0 16px;
}}
h2 {{
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.vr-grid {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
}}
.vr-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.vr-card[hidden], .view-panel[hidden] {{
  display: none;
}}
.card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}}
.card-path {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  font-family: var(--font-mono);
  color: var(--fg);
  overflow-wrap: anywhere;
  min-width: 0;
  flex: 1 1 200px;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.2;
  white-space: nowrap;
  border: 1px solid currentColor;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-added {{
  background-color: var(--added-bg);
  color: var(--added-fg);
}}
.status-missing {{
  background-color: var(--missing-bg);
  color: var(--missing-fg);
}}
.metric-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.metric-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}}
.view-tabs {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.sbs-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}}
.img-box {{
  margin: 0;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}}
.img-box figcaption {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.img-box img {{
  display: block;
  width: auto;
  max-width: 100%;
  max-height: 440px;
  height: auto;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  margin: 0 auto;
  border-radius: 6px;
}}
img {{
  aspect-ratio: 4 / 3;
}}
.slider-stage {{
  position: relative;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.slider-base {{
  display: block;
  width: 100%;
  max-height: 440px;
  height: auto;
  object-fit: contain;
}}
.slider-over {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  clip-path: inset(0 calc(100% - var(--pos, 50%)) 0 0);
}}
.slider-divider {{
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--pos, 50%);
  width: 2px;
  background-color: var(--accent);
  pointer-events: none;
}}
.slider-ctrl {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}}
.slider-ctrl label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.slider-input {{
  flex: 1 1 160px;
  min-width: 0;
}}
.empty-note {{
  padding: 28px 16px;
  text-align: center;
  border: 1px dashed var(--border-strong);
  border-radius: 12px;
  color: var(--fg-sec);
}}
.report-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
@media (max-width: 760px) {{
  .kpi-strip {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 640px) {{
  .shell {{
    padding: 14px 12px 32px;
  }}
  .sbs-grid {{
    grid-template-columns: 1fr;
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
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN VISUAL REGRESSION SUITE</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">基线：{esc_base} · 当前：{esc_curr} · 色板：{esc_pal} · 阈值 ΔE&gt;{delta_e_threshold:g} / 最大差异 {max_diff_ratio * 100:.2f}% · {generated_at}</p>
    </div>
    <div class="controls" role="group" aria-label="主题与状态控制">
      <span class="status-badge {overall_cls}">套件结果 {overall_badge}</span>
      <button type="button" class="ctrl-btn" id="btn-theme" aria-pressed="false">切换浅/深模式</button>
    </div>
  </header>

  <section class="kpi-strip" aria-label="回归汇总指标">
    <div class="kpi-card">
      <span class="kpi-label">总计图像</span>
      <span class="kpi-value">{summary["total"]}</span>
      <span class="kpi-sub">平均 SSIM {summary["avg_ssim"]:.4f}</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">通过 PASS</span>
      <span class="kpi-value">{summary["passed"]}</span>
      <span class="kpi-sub">通过率 {summary["pass_rate"]:.1f}%</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">失败 FAIL</span>
      <span class="kpi-value">{summary["failed"]}</span>
      <span class="kpi-sub">超阈值像素回归</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">新增 ADDED</span>
      <span class="kpi-value">{summary["added"]}</span>
      <span class="kpi-sub">仅当前目录存在</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">缺失 MISSING</span>
      <span class="kpi-value">{summary["missing"]}</span>
      <span class="kpi-sub">阻断项</span>
    </div>
  </section>

  <nav class="filter-bar" aria-label="回归状态筛选">
    <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">全部 ({summary["total"]})</button>
    <button type="button" class="filter-btn" data-filter="FAIL" aria-pressed="false">仅失败 FAIL ({summary["failed"]})</button>
    <button type="button" class="filter-btn" data-filter="PASS" aria-pressed="false">通过 PASS ({summary["passed"]})</button>
    <button type="button" class="filter-btn" data-filter="ADDED" aria-pressed="false">新增 ADDED ({summary["added"]})</button>
    <button type="button" class="filter-btn" data-filter="MISSING" aria-pressed="false">缺失 MISSING ({summary["missing"]})</button>
  </nav>

  <main id="regression-main">
    <div class="section-head">
      <h2>逐项视觉回归明细</h2>
    </div>
    <div class="vr-grid" id="vr-grid">
      {cards_block}
    </div>
  </main>

  <footer class="report-footer">
    由 yf-design visual_diff 目录级回归套件生成 · 全离线零外部依赖 · 平均 SSIM {summary["avg_ssim"]:.4f}
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  if (themeBtn) {{
    themeBtn.addEventListener("click", function () {{
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const cur = root.dataset.theme || (prefersDark ? "dark" : "light");
      const nxt = cur === "dark" ? "light" : "dark";
      root.dataset.theme = nxt;
      themeBtn.setAttribute("aria-pressed", String(nxt === "dark"));
    }});
  }}

  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const cards = Array.from(document.querySelectorAll(".vr-card"));
  filterBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      const target = btn.getAttribute("data-filter") || "all";
      filterBtns.forEach(function (b) {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
      cards.forEach(function (card) {{
        const st = card.getAttribute("data-status") || "";
        card.hidden = target !== "all" && st !== target;
      }});
    }});
  }});

  cards.forEach(function (card) {{
    const tabs = Array.from(card.querySelectorAll(".view-tab"));
    const panels = Array.from(card.querySelectorAll(".view-panel"));
    tabs.forEach(function (tab) {{
      tab.addEventListener("click", function () {{
        const v = tab.getAttribute("data-view");
        tabs.forEach(function (t) {{
          t.setAttribute("aria-selected", String(t === tab));
        }});
        panels.forEach(function (p) {{
          p.hidden = p.getAttribute("data-panel") !== v;
        }});
      }});
    }});
    const slider = card.querySelector(".slider-input");
    const stage = card.querySelector(".slider-stage");
    if (slider && stage) {{
      slider.addEventListener("input", function () {{
        stage.style.setProperty("--pos", slider.value + "%");
      }});
    }}
  }});
}})();
</script>
</body>
</html>
"""


def _render_pdf_diff_report_html(
    *,
    title: str,
    baseline_pdf: Path,
    current_pdf: Path,
    summary: dict[str, Any],
    pages: list[dict[str, Any]],
    palette_name: str,
    dpi: int,
    delta_e_threshold: float,
    max_diff_ratio: float,
) -> str:
    """生成零 CDN、浅/深双模式、全无障碍且通过 ui_audit 0E/0W + R17-R20 的多页 PDF 视觉与文本回归报告。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    # AAA (>=7:1) 且红绿色盲可分（protanopia/deuteranopia ΔE >= 8.0）的语义状态色，零 Tailwind 裸色
    light_vars.update({
        "--pass-bg": "#E3F3F7",
        "--pass-fg": "#0A4A63",
        "--fail-bg": "#FCEAE7",
        "--fail-fg": "#8C1D18",
        "--added-bg": "#EAEBF9",
        "--added-fg": "#262A78",
        "--missing-bg": "#FBF1DF",
        "--missing-fg": "#6E3B07",
        "--diff-add-bg": "#E5F4EC",
        "--diff-add-fg": "#0D4F2E",
        "--diff-del-bg": "#FCEAE7",
        "--diff-del-fg": "#8C1D18",
    })
    dark_vars.update({
        "--pass-bg": "#0D2C36",
        "--pass-fg": "#A8E6F7",
        "--fail-bg": "#3D1715",
        "--fail-fg": "#FFC2BC",
        "--added-bg": "#1A1E40",
        "--added-fg": "#C5CCFF",
        "--missing-bg": "#38250B",
        "--missing-fg": "#FFD89E",
        "--diff-add-bg": "#112E1F",
        "--diff-add-fg": "#9BE7BE",
        "--diff-del-bg": "#3D1715",
        "--diff-del-fg": "#FFC2BC",
    })

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_base = html.escape(baseline_pdf.name or str(baseline_pdf))
    esc_curr = html.escape(current_pdf.name or str(current_pdf))
    esc_pal = html.escape(palette_name)

    status_cls_map = {
        "IDENTICAL": "status-pass",
        "CHANGED": "status-fail",
        "ADDED_PAGE": "status-added",
        "REMOVED_PAGE": "status-missing",
    }

    cards_html_parts: list[str] = []
    for idx, pg in enumerate(pages):
        status = str(pg["status"])
        status_cls = status_cls_map.get(status, "status-pass")
        pnum = int(pg["page_num"])
        page_label = f"第 {pnum} 页 (Page {pnum:03d})"
        esc_page_label = html.escape(page_label)
        esc_page_attr = html.escape(page_label, quote=True)

        if status in ("IDENTICAL", "CHANGED"):
            ssim_str = f"{float(pg['ssim']):.4f}"
            de_p95_str = f"{float(pg['delta_e_p95']):.2f}"
            pct_str = _format_diff_pct_label(int(pg["diff_pixels"]), float(pg["diff_pct"]))
            txt_flag = "文本有变更" if pg.get("text_changed") else "文本一致"
            metrics_html = (
                '<div class="metric-row" aria-label="单页回归量化指标">'
                f'<span class="metric-pill">SSIM {ssim_str}</span>'
                f'<span class="metric-pill">ΔE P95 {de_p95_str}</span>'
                f'<span class="metric-pill">像素差异 {html.escape(pct_str)}</span>'
                f'<span class="metric-pill">{txt_flag}</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(pg["baseline_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            c_src = html.escape(quote(str(pg["current_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            h_src = html.escape(quote(str(pg["heatmap_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            default_view = "diff" if status == "CHANGED" else "side"
            sel_slider = "true" if default_view == "slider" else "false"
            sel_diff = "true" if default_view == "diff" else "false"
            sel_side = "true" if default_view == "side" else "false"
            hid_slider = "" if default_view == "slider" else " hidden"
            hid_diff = "" if default_view == "diff" else " hidden"
            hid_side = "" if default_view == "side" else " hidden"
            slider_id = f"pdf-slider-{idx}"
            views_html = (
                f'<div class="view-tabs" role="tablist" aria-label="视图切换：{esc_page_attr}">'
                f'<button type="button" class="view-tab" role="tab" data-view="slider" aria-selected="{sel_slider}">滑块对比</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="diff" aria-selected="{sel_diff}">差异热力图</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="side" aria-selected="{sel_side}">并排对照</button>'
                "</div>"
                f'<div class="view-panel" data-panel="slider"{hid_slider}>'
                '  <div class="slider-stage" style="--pos: 50%;">'
                f'    <img class="slider-base" src="{b_src}" alt="滑块基线页：{esc_page_attr}" loading="lazy">'
                f'    <img class="slider-over" src="{c_src}" alt="滑块当前页：{esc_page_attr}" loading="lazy">'
                '    <div class="slider-divider" aria-hidden="true"></div>'
                "  </div>"
                '  <div class="slider-ctrl">'
                f'    <label for="{slider_id}">拖动滑块对比基线与当前</label>'
                f'    <input id="{slider_id}" class="slider-input" type="range" min="0" max="100" value="50" aria-label="拖动对比基线与当前页面：{esc_page_attr}">'
                "  </div>"
                "</div>"
                f'<div class="view-panel" data-panel="diff"{hid_diff}>'
                f'  <figure class="img-box"><figcaption>感知差异热力图 (CIE Lab ΔE)</figcaption><img src="{h_src}" alt="差异热力图：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
                f'<div class="view-panel" data-panel="side"{hid_side}>'
                '  <div class="sbs-grid">'
                f'    <figure class="img-box"><figcaption>基线页 (Baseline)</figcaption><img src="{b_src}" alt="基线页：{esc_page_attr}" loading="lazy"></figure>'
                f'    <figure class="img-box"><figcaption>当前页 (Current)</figcaption><img src="{c_src}" alt="当前页：{esc_page_attr}" loading="lazy"></figure>'
                "  </div>"
                "</div>"
            )
        elif status == "ADDED_PAGE":
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">仅当前 PDF 新增页面</span>'
                "</div>"
            )
            c_src = html.escape(quote(str(pg["current_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>新增页面（基线 PDF 无此页）</figcaption><img src="{c_src}" alt="新增当前页：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
            )
        else:
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">当前 PDF 缺失页面</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(pg["baseline_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>缺失页面（仅基线 PDF 存在）</figcaption><img src="{b_src}" alt="缺失基线页：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
            )

        diff_lines = pg.get("text_diff_lines") or []
        added_cnt = len(pg.get("added_lines") or [])
        removed_cnt = len(pg.get("removed_lines") or [])
        if diff_lines:
            rendered_lines: list[str] = []
            for dln in diff_lines:
                s_ln = str(dln)
                esc_ln = html.escape(s_ln)
                if s_ln.startswith("+") and not s_ln.startswith("+++"):
                    rendered_lines.append(f'<div class="diff-line diff-add">{esc_ln}</div>')
                elif s_ln.startswith("-") and not s_ln.startswith("---"):
                    rendered_lines.append(f'<div class="diff-line diff-del">{esc_ln}</div>')
                else:
                    rendered_lines.append(f'<div class="diff-line diff-ctx">{esc_ln}</div>')
            open_attr = " open" if status != "IDENTICAL" else ""
            text_diff_html = (
                f'<details class="text-diff-box"{open_attr}>'
                f'<summary class="text-diff-summary">文本层差异对比（+{added_cnt} 行 / -{removed_cnt} 行）</summary>'
                f'<div class="text-diff-body" role="region" aria-label="第 {pnum} 页文本层差异">{"".join(rendered_lines)}</div>'
                "</details>"
            )
        else:
            text_diff_html = (
                '<details class="text-diff-box">'
                '<summary class="text-diff-summary">文本层差异对比（文本完全一致）</summary>'
                '<p class="text-diff-empty">本页抽取的文本行与基线完全一致。</p>'
                "</details>"
            )

        cards_html_parts.append(
            f'<article class="vr-card" data-status="{status}" data-page="{pnum}">'
            '  <div class="card-head">'
            f'    <h3 class="card-path" title="{esc_page_attr}">{esc_page_label}</h3>'
            f'    <span class="status-badge {status_cls}">{status}</span>'
            "  </div>"
            f"  {metrics_html}"
            f"  {views_html}"
            f"  {text_diff_html}"
            "</article>"
        )

    cards_block = "\n".join(cards_html_parts)
    overall_ok = (
        int(summary["changed"]) == 0
        and int(summary["added"]) == 0
        and int(summary["removed"]) == 0
    )
    overall_badge = "PASS" if overall_ok else "DIFF"
    overall_cls = "status-pass" if overall_ok else "status-fail"

    return f"""<!DOCTYPE html>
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
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.45rem, 3vw, 2.05rem);
  line-height: 1.22;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.ctrl-btn, .filter-btn, .view-tab {{
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  padding: 10px 14px;
  border-radius: 999px;
  cursor: pointer;
  max-width: 100%;
  overflow-wrap: anywhere;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.ctrl-btn:hover, .filter-btn:hover, .view-tab:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible, .filter-btn:focus-visible, .view-tab:focus-visible, .slider-input:focus-visible, .text-diff-summary:focus-visible {{
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}}
.filter-btn[aria-pressed="true"], .view-tab[aria-selected="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}}
.kpi-label {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.kpi-value {{
  font-size: 1.4rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
  line-height: 1.2;
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 24px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0 0 16px;
}}
h2 {{
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.vr-grid {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
}}
.vr-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.vr-card[hidden], .view-panel[hidden] {{
  display: none;
}}
.card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.card-path {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  font-family: var(--font-mono);
  color: var(--fg);
  overflow-wrap: anywhere;
  min-width: 0;
  flex: 1 1 180px;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.2;
  white-space: nowrap;
  border: 1px solid currentColor;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-added {{
  background-color: var(--added-bg);
  color: var(--added-fg);
}}
.status-missing {{
  background-color: var(--missing-bg);
  color: var(--missing-fg);
}}
.metric-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.metric-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}}
.view-tabs {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.sbs-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}}
.img-box {{
  margin: 0;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}}
.img-box figcaption {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.img-box img {{
  display: block;
  width: auto;
  max-width: 100%;
  max-height: 340px;
  height: auto;
  aspect-ratio: 4 / 3;
  object-fit: contain;
  margin: 0 auto;
  border-radius: 6px;
}}
img {{
  aspect-ratio: 4 / 3;
}}
.slider-stage {{
  position: relative;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.slider-base {{
  display: block;
  width: 100%;
  max-height: 340px;
  height: auto;
  object-fit: contain;
}}
.slider-over {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  clip-path: inset(0 calc(100% - var(--pos, 50%)) 0 0);
}}
.slider-divider {{
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--pos, 50%);
  width: 2px;
  background-color: var(--accent);
  pointer-events: none;
}}
.slider-ctrl {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}}
.slider-ctrl label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.slider-input {{
  flex: 1 1 160px;
  min-width: 0;
  min-height: 44px;
}}
.text-diff-box {{
  border: 1px solid var(--border);
  border-radius: 10px;
  background-color: var(--surface-alt);
  padding: 6px 12px;
}}
.text-diff-summary {{
  display: flex;
  align-items: center;
  min-height: 44px;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--fg);
  cursor: pointer;
  list-style: disclosure-closed inside;
}}
.text-diff-box[open] .text-diff-summary {{
  list-style: disclosure-open inside;
  margin-bottom: 8px;
}}
.text-diff-body {{
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
  padding-bottom: 6px;
}}
.diff-line {{
  padding: 3px 8px;
  border-radius: 4px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.diff-add {{
  background-color: var(--diff-add-bg);
  color: var(--diff-add-fg);
}}
.diff-del {{
  background-color: var(--diff-del-bg);
  color: var(--diff-del-fg);
}}
.diff-ctx {{
  color: var(--fg-sec);
}}
.text-diff-empty {{
  margin: 0 0 8px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.report-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
@media (max-width: 640px) {{
  .shell {{
    padding: 14px 12px 32px;
  }}
  .sbs-grid {{
    grid-template-columns: 1fr;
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
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN MULTI-PAGE PDF DIFF</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">基线：{esc_base} · 当前：{esc_curr} · {dpi} DPI · 色板：{esc_pal} · 阈值 ΔE&gt;{delta_e_threshold:g} / 最大差异 {max_diff_ratio * 100:.2f}% · <span style="white-space:nowrap;">{generated_at}</span></p>
    </div>
    <div class="controls" role="group" aria-label="主题与状态控制">
      <span class="status-badge {overall_cls}">回归结果 {overall_badge}</span>
      <button type="button" class="ctrl-btn" id="btn-theme" aria-pressed="false">切换为深色</button>
    </div>
  </header>

  <section class="kpi-strip" aria-label="多页 PDF 回归汇总指标">
    <div class="kpi-card"><span class="kpi-label">基线页数</span><span class="kpi-value">{summary["baseline_pages"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">当前页数</span><span class="kpi-value">{summary["current_pages"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">CHANGED</span><span class="kpi-value">{summary["changed"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">ADDED_PAGE</span><span class="kpi-value">{summary["added"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">REMOVED_PAGE</span><span class="kpi-value">{summary["removed"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">IDENTICAL</span><span class="kpi-value">{summary["identical"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">平均 SSIM</span><span class="kpi-value">{summary["avg_ssim"]:.4f}</span></div>
  </section>

  <nav class="filter-bar" aria-label="页面回归状态筛选">
    <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">全部 ({summary["total_pages"]})</button>
    <button type="button" class="filter-btn" data-filter="CHANGED" aria-pressed="false">CHANGED ({summary["changed"]})</button>
    <button type="button" class="filter-btn" data-filter="ADDED_PAGE" aria-pressed="false">ADDED_PAGE ({summary["added"]})</button>
    <button type="button" class="filter-btn" data-filter="REMOVED_PAGE" aria-pressed="false">REMOVED_PAGE ({summary["removed"]})</button>
    <button type="button" class="filter-btn" data-filter="IDENTICAL" aria-pressed="false">IDENTICAL ({summary["identical"]})</button>
  </nav>

  <main id="pdf-diff-main">
    <div class="section-head">
      <h2>逐页视觉与文本回归明细</h2>
    </div>
    <div class="vr-grid" id="vr-grid">
      {cards_block}
    </div>
  </main>

  <footer class="report-footer">
    由 yf-design visual_diff 多页 PDF 回归引擎生成 · 全离线零外部依赖 · 平均 SSIM {summary["avg_ssim"]:.4f}
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  const getEffectiveTheme = function () {{
    const explicit = root.getAttribute("data-theme");
    if (explicit === "dark" || explicit === "light") return explicit;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }};
  const syncThemeBtn = function () {{
    if (!themeBtn) return;
    const isDark = getEffectiveTheme() === "dark";
    themeBtn.setAttribute("aria-pressed", String(isDark));
    themeBtn.textContent = isDark ? "切换为浅色" : "切换为深色";
  }};
  syncThemeBtn();
  if (typeof MutationObserver === "function") {{
    const mo = new MutationObserver(function () {{ syncThemeBtn(); }});
    mo.observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
  }}
  if (themeBtn) {{
    themeBtn.addEventListener("click", function () {{
      const nxt = getEffectiveTheme() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", nxt);
      syncThemeBtn();
    }});
  }}

  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const cards = Array.from(document.querySelectorAll(".vr-card"));
  filterBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      const target = btn.getAttribute("data-filter") || "all";
      filterBtns.forEach(function (b) {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
      cards.forEach(function (card) {{
        const st = card.getAttribute("data-status") || "";
        card.hidden = target !== "all" && st !== target;
      }});
    }});
  }});

  cards.forEach(function (card) {{
    const tabs = Array.from(card.querySelectorAll(".view-tab"));
    const panels = Array.from(card.querySelectorAll(".view-panel"));
    tabs.forEach(function (tab) {{
      tab.addEventListener("click", function () {{
        const v = tab.getAttribute("data-view");
        tabs.forEach(function (t) {{
          t.setAttribute("aria-selected", String(t === tab));
        }});
        panels.forEach(function (p) {{
          p.hidden = p.getAttribute("data-panel") !== v;
        }});
      }});
    }});
    const slider = card.querySelector(".slider-input");
    const stage = card.querySelector(".slider-stage");
    if (slider && stage) {{
      slider.addEventListener("input", function () {{
        stage.style.setProperty("--pos", slider.value + "%");
      }});
    }}
  }});
}})();
</script>
</body>
</html>
"""


def _format_run_axis_label(raw_label: str, idx: int) -> str:
    """将归档轮次标识格式化为清晰可读的 X 轴短标签，避免在时间戳数字中间生硬截断。"""
    s = str(raw_label or "").strip()
    if not s:
        return f"R{idx + 1}"
    m = re.match(r"^(run_\d+)(?:_\d{8}T\d{6}Z.*)?$", s, re.IGNORECASE)
    if m:
        return m.group(1)
    if len(s) <= 14:
        return s
    parts = [p for p in re.split(r"[_/\-]+", s) if p]
    if parts and len(parts[0]) <= 12:
        return parts[0]
    return s[:11].rstrip("_- ") + "…"


def _render_trend_svg(runs: list[dict[str, Any]]) -> str:
    """绘制纯矢量双折线 SVG 趋势图（左轴通过率 %，右轴平均 SSIM）。"""
    width, height = 880, 280
    pad_l, pad_r, pad_t, pad_b = 58, 58, 28, 48
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    grid_lines: list[str] = []
    for step in range(5):
        frac = step / 4.0
        y = pad_t + plot_h * (1.0 - frac)
        pct_lbl = f"{int(round(frac * 100))}%"
        ssim_lbl = f"{frac:.2f}"
        grid_lines.append(
            f'<line x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}" stroke="var(--border)" stroke-width="1"/>'
            f'<text x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end" fill="var(--fg-sec)" font-size="11">{pct_lbl}</text>'
            f'<text x="{width - pad_r + 8}" y="{y + 4:.1f}" text-anchor="start" fill="var(--fg-sec)" font-size="11">{ssim_lbl}</text>'
        )

    n = len(runs)
    pass_pts: list[str] = []
    ssim_pts: list[str] = []
    markers: list[str] = []
    x_labels: list[str] = []
    for idx, run in enumerate(runs):
        x = pad_l + (plot_w * 0.5 if n == 1 else plot_w * (idx / (n - 1)))
        pr = max(0.0, min(100.0, float(run["pass_rate_pct"])))
        sm = max(0.0, min(1.0, float(run["mean_ssim"])))
        y_pr = pad_t + plot_h * (1.0 - pr / 100.0)
        y_sm = pad_t + plot_h * (1.0 - sm)
        pass_pts.append(f"{x:.1f},{y_pr:.1f}")
        ssim_pts.append(f"{x:.1f},{y_sm:.1f}")
        # SSIM 用外圈描边空心圆、通过率用内芯实心圆，即使收敛至同一点也清晰可辨
        markers.append(
            f'<circle cx="{x:.1f}" cy="{y_sm:.1f}" r="5.6" fill="var(--surface)" stroke="var(--accent)" stroke-width="2.2"/>'
            f'<circle cx="{x:.1f}" cy="{y_pr:.1f}" r="3.8" fill="var(--pass-fg)" stroke="var(--surface)" stroke-width="1.2"/>'
        )
        lbl = html.escape(_format_run_axis_label(str(run.get("label") or f"R{idx + 1}"), idx))
        x_labels.append(
            f'<text x="{x:.1f}" y="{height - 16}" text-anchor="middle" fill="var(--fg-sec)" font-size="11">{lbl}</text>'
        )

    pass_line = (
        f'<polyline fill="none" stroke="var(--pass-fg)" stroke-width="2.5" points="{" ".join(pass_pts)}"/>'
        if len(pass_pts) >= 2
        else ""
    )
    ssim_line = (
        f'<polyline fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-dasharray="6 4" points="{" ".join(ssim_pts)}"/>'
        if len(ssim_pts) >= 2
        else ""
    )

    return (
        f'<svg class="trend-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="跨版本视觉回归趋势折线图：实线为通过率百分比，虚线为平均 SSIM">'
        f'{"".join(grid_lines)}'
        f'{pass_line}{ssim_line}{"".join(markers)}{"".join(x_labels)}'
        f'<text x="{pad_l}" y="16" fill="var(--pass-fg)" font-size="12" font-weight="700">● 通过率 (%)</text>'
        f'<text x="{width - pad_r}" y="16" text-anchor="end" fill="var(--accent)" font-size="12" font-weight="700">○ 平均 SSIM (虚线)</text>'
        "</svg>"
    )


def _render_regression_history_html(
    *,
    title: str,
    palette_name: str,
    runs: list[dict[str, Any]],
    top_flaky: list[dict[str, Any]],
    delta_ssim: float,
    delta_pass_rate: float,
) -> str:
    """生成零 CDN、浅/深双模式跨版本视觉回归趋势治理看板 HTML（通过 ui_audit 0E/0W + 320px 零溢出）。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    light_vars.update({
        "--pass-bg": "#E3F3F7",
        "--pass-fg": "#0A4A63",
        "--fail-bg": "#FCEAE7",
        "--fail-fg": "#8C1D18",
    })
    dark_vars.update({
        "--pass-bg": "#0D2C36",
        "--pass-fg": "#A8E6F7",
        "--fail-bg": "#3D1715",
        "--fail-fg": "#FFC2BC",
    })

    latest = runs[-1] if runs else {
        "pass_rate_pct": 100.0,
        "mean_ssim": 1.0,
        "mean_delta_e": 0.0,
        "changed_count": 0,
        "total_items": 0,
    }
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_pal = html.escape(palette_name)

    def _fmt_delta(val: float, suffix: str = "", digits: int = 2) -> str:
        sign = "+" if val > 0 else ""
        return f"{sign}{val:.{digits}f}{suffix}"

    trend_svg = _render_trend_svg(runs) if runs else '<p class="empty-note">尚无归档回归轮次数据。</p>'

    flaky_rows: list[str] = []
    for item in top_flaky[:15]:
        last_st = str(item["last_status"])
        st_cls = "badge-pass" if last_st.upper() in {"PASS", "IDENTICAL", "OK"} else "badge-fail"
        flaky_rows.append(
            "<tr>"
            f'<td><code>{html.escape(str(item["asset"]))}</code></td>'
            f'<td>{int(item["changed_runs"])} / {int(item["total_seen"])}</td>'
            f'<td>{float(item["change_rate_pct"]):.1f}%</td>'
            f'<td>{float(item["min_ssim"]):.4f}</td>'
            f'<td>{float(item["max_delta_e"]):.2f}</td>'
            f'<td><span class="badge {st_cls}">{html.escape(last_st)}</span></td>'
            "</tr>"
        )
    flaky_body = (
        "\n".join(flaky_rows)
        if flaky_rows
        else '<tr><td colspan="6">全部资产在历史轮次中均保持稳定，未发现抖动项。</td></tr>'
    )

    run_rows: list[str] = []
    for run in reversed(runs):
        badge_cls = "badge-pass" if run["changed_count"] == 0 else "badge-fail"
        badge_txt = "PASS" if run["changed_count"] == 0 else "DIFF"
        run_rows.append(
            "<tr>"
            f'<td><code>{html.escape(str(run["label"]))}</code></td>'
            f'<td>{html.escape(str(run["kind"]))}</td>'
            f'<td>{int(run["total_items"])}</td>'
            f'<td>{int(run["changed_count"])}</td>'
            f'<td>{float(run["pass_rate_pct"]):.2f}%</td>'
            f'<td>{float(run["mean_ssim"]):.4f}</td>'
            f'<td>{float(run["mean_delta_e"]):.2f}</td>'
            f'<td><span class="badge {badge_cls}">{badge_txt}</span></td>'
            "</tr>"
        )
    runs_body = (
        "\n".join(run_rows)
        if run_rows
        else '<tr><td colspan="8">尚无回归轮次记录。</td></tr>'
    )

    return f"""<!DOCTYPE html>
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
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1240px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.5rem, 3vw, 2.125rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.ctrl-btn {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
}}
.ctrl-btn:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0 24px;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
  min-width: 0;
}}
.kpi-label {{
  display: block;
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.kpi-value {{
  display: block;
  margin-top: 4px;
  font-size: 1.45rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
}}
.kpi-sub {{
  display: block;
  margin-top: 2px;
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
  color: var(--fg-sec);
}}
.panel {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 18px;
  margin-bottom: 20px;
}}
h2 {{
  margin: 0 0 14px;
  font-size: 1.2rem;
  line-height: 1.3;
  color: var(--fg);
}}
.trend-svg {{
  width: 100%;
  height: auto;
  display: block;
}}
.table-wrap {{
  width: 100%;
  overflow-x: auto;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
}}
th, td {{
  text-align: left;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  color: var(--fg);
}}
th {{
  font-size: 0.8125rem;
  font-weight: 700;
  color: var(--fg-sec);
  background-color: var(--surface-alt);
}}
code {{
  font-family: var(--font-mono);
  font-size: 0.8125rem;
}}
.badge {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  border: 1px solid currentColor;
}}
.badge-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.badge-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.empty-note {{
  margin: 0;
  color: var(--fg-sec);
}}
.site-footer {{
  margin-top: 28px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
@media (max-width: 900px) {{
  .kpi-strip {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 480px) {{
  .kpi-strip {{
    grid-template-columns: 1fr;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">VISUAL REGRESSION GOVERNANCE</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">累计纳管 {len(runs)} 轮视觉回归记录 · 色板 {esc_pal} · 生成于 {gen_at}</p>
    </div>
    <button type="button" id="btn-theme" class="ctrl-btn" aria-pressed="false">切换为深色</button>
  </header>

  <main>
    <section class="kpi-strip" aria-label="最新轮次核心指标">
      <div class="kpi-card">
        <span class="kpi-label">历史总轮次</span>
        <span class="kpi-value">{len(runs)}</span>
        <span class="kpi-sub">跨版本聚合</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">最新通过率</span>
        <span class="kpi-value">{float(latest["pass_rate_pct"]):.2f}%</span>
        <span class="kpi-sub">较上轮 {_fmt_delta(delta_pass_rate, "%", 2)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">最新平均 SSIM</span>
        <span class="kpi-value">{float(latest["mean_ssim"]):.4f}</span>
        <span class="kpi-sub">较上轮 {_fmt_delta(delta_ssim, "", 4)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">最新平均 ΔE76</span>
        <span class="kpi-value">{float(latest["mean_delta_e"]):.2f}</span>
        <span class="kpi-sub">CIE Lab 感知色差</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">高频抖动资产</span>
        <span class="kpi-value">{len(top_flaky)}</span>
        <span class="kpi-sub">跨轮触发变更</span>
      </div>
    </section>

    <section class="panel" aria-labelledby="trend-heading">
      <h2 id="trend-heading">SSIM 与通过率跨版本演进趋势</h2>
      {trend_svg}
    </section>

    <section class="panel" aria-labelledby="flaky-heading">
      <h2 id="flaky-heading">高频抖动与变更资产排行 (Top Flaky / Changed Assets)</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">资产路径 / 页码</th>
              <th scope="col">变更轮次</th>
              <th scope="col">抖动率</th>
              <th scope="col">最低 SSIM</th>
              <th scope="col">最高 ΔE</th>
              <th scope="col">最近状态</th>
            </tr>
          </thead>
          <tbody>
            {flaky_body}
          </tbody>
        </table>
      </div>
    </section>

    <section class="panel" aria-labelledby="runs-heading">
      <h2 id="runs-heading">各轮次视觉回归明细</h2>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">轮次标识</th>
              <th scope="col">报告类型</th>
              <th scope="col">资产总数</th>
              <th scope="col">变更项</th>
              <th scope="col">通过率</th>
              <th scope="col">平均 SSIM</th>
              <th scope="col">平均 ΔE</th>
              <th scope="col">结论</th>
            </tr>
          </thead>
          <tbody>
            {runs_body}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="site-footer">
    由 yf-design visual_diff 跨版本视觉回归趋势治理引擎离线生成 · 零外链零 CDN
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const btn = document.getElementById("btn-theme");
  function syncTheme() {{
    const isDark = root.getAttribute("data-theme") === "dark" ||
      (!root.getAttribute("data-theme") && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    btn.textContent = isDark ? "切换为浅色" : "切换为深色";
    btn.setAttribute("aria-pressed", isDark ? "true" : "false");
  }}
  btn.addEventListener("click", function () {{
    const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    syncTheme();
  }});
  if (window.MutationObserver) {{
    new MutationObserver(syncTheme).observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
  }}
  syncTheme();
}})();
</script>
</body>
</html>
"""
