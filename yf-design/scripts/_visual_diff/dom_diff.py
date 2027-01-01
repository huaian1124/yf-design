"""yf-design v5.50.0 Pillar 3: Playwright 元素级 DOM 视觉回归比对引擎（零新增第三方依赖）。

复用：
- `_common.open_browser()` 无头 Chromium（灰度抗锯齿，严禁裸启）
- `_visual_diff.metrics._compute_delta_e76` / `_load_rgb_image` / `_load_latin_font`
- `_diagnostics.normalize_finding` / `write_sarif_log` 导出 OASIS SARIF 2.1.0
- `palette` 生成零 CDN 浅/深双模式语义化 HTML 报告（通过 ui_audit 零误差门禁）
"""
from __future__ import annotations

from datetime import datetime
import html
import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np
from PIL import Image, ImageDraw

from _common import open_browser
from _diagnostics import normalize_finding, write_sarif_log

from .metrics import _compute_delta_e76, _load_latin_font, _load_rgb_image

DEFAULT_DOM_SELECTORS: tuple[str, ...] = (
    "header",
    "nav",
    "main",
    "section",
    "h1",
    "h2",
    "button",
    "a.btn",
    "footer",
    "[data-testid]",
    "[id]",
)

_STATUS_COLOR_RGB: dict[str, tuple[int, int, int]] = {
    "unchanged": (34, 168, 154),
    "layout-shift": (217, 119, 6),
    "style-changed": (232, 28, 107),
    "layout+style": (185, 28, 28),
    "added": (55, 48, 163),
    "removed": (194, 65, 12),
}

_STATUS_SARIF: dict[str, tuple[str, str]] = {
    "layout-shift": ("dom-diff-layout-shift", "warning"),
    "style-changed": ("dom-diff-style-changed", "error"),
    "layout+style": ("dom-diff-layout-and-style", "error"),
    "added": ("dom-diff-element-added", "warning"),
    "removed": ("dom-diff-element-removed", "error"),
}

_EXTRACT_ELEMENTS_JS = """(selectorCsv) => {
  const nodes = Array.from(document.querySelectorAll(selectorCsv));
  const tagCounts = Object.create(null);
  const seenKeys = Object.create(null);
  const results = [];
  for (const el of nodes) {
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden' || parseFloat(style.opacity || '1') === 0) {
      continue;
    }
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0.5 || rect.height <= 0.5) {
      continue;
    }
    const tag = (el.tagName || 'div').toLowerCase();
    const testId = el.getAttribute('data-testid');
    const elId = el.id;
    let baseKey;
    let selector;
    if (testId) {
      baseKey = `testid:${testId}`;
      selector = `[data-testid="${testId}"]`;
    } else if (elId) {
      baseKey = `id:${elId}`;
      selector = `#${elId}`;
    } else {
      const idx = tagCounts[tag] || 0;
      tagCounts[tag] = idx + 1;
      baseKey = `${tag}[${idx}]`;
      selector = `${tag}:nth-of-type(${idx + 1})`;
    }
    const dup = seenKeys[baseKey] || 0;
    seenKeys[baseKey] = dup + 1;
    const key = dup === 0 ? baseKey : `${baseKey}#${dup}`;
    const text = (el.textContent || '').replace(/\\s+/g, ' ').trim().slice(0, 60);
    results.push({
      key,
      tag,
      selector,
      text,
      bbox: {
        x: Math.round((rect.left + window.scrollX) * 100) / 100,
        y: Math.round((rect.top + window.scrollY) * 100) / 100,
        w: Math.round(rect.width * 100) / 100,
        h: Math.round(rect.height * 100) / 100,
      },
    });
  }
  return results;
}"""


def _normalize_selector_list(selectors: list[str] | tuple[str, ...] | str | None) -> list[str]:
    if selectors is None:
        return list(DEFAULT_DOM_SELECTORS)
    if isinstance(selectors, str):
        parts = [s.strip() for s in selectors.split(",") if s.strip()]
        return parts or list(DEFAULT_DOM_SELECTORS)
    parts = [str(s).strip() for s in selectors if str(s).strip()]
    return parts or list(DEFAULT_DOM_SELECTORS)


def _crop_rgb_bbox(arr: np.ndarray, bbox: dict[str, float]) -> np.ndarray:
    h, w = arr.shape[:2]
    x0 = max(0, min(w - 1, int(round(bbox["x"]))))
    y0 = max(0, min(h - 1, int(round(bbox["y"]))))
    x1 = max(x0 + 1, min(w, int(round(bbox["x"] + bbox["w"]))))
    y1 = max(y0 + 1, min(h, int(round(bbox["y"] + bbox["h"]))))
    return arr[y0:y1, x0:x1]


def _capture_page_snapshot(
    browser: Any,
    html_path: Path,
    shot_path: Path,
    selector_csv: str,
    viewport: tuple[int, int],
) -> list[dict[str, Any]]:
    vw, vh = int(viewport[0]), int(viewport[1])
    context = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1)
    try:
        page = context.new_page()
        page.goto(html_path.resolve().as_uri(), wait_until="load")
        elements = page.evaluate(_EXTRACT_ELEMENTS_JS, selector_csv)
        page.screenshot(path=str(shot_path), full_page=True)
        return list(elements or [])
    finally:
        context.close()


def _format_callout(item: dict[str, Any]) -> str:
    st = str(item["status"])
    tag = str(item.get("tag") or "el")
    if st == "added":
        return f"ADDED {tag}"
    if st == "removed":
        return f"REMOVED {tag}"
    if st == "layout-shift":
        return f"SHIFT dx={item['dx']:+.1f} dy={item['dy']:+.1f}"
    if st == "style-changed":
        return f"STYLE dE={item['mean_de']:.1f}"
    if st == "layout+style":
        return f"L+S {item['max_geom_delta_px']:.1f}px dE={item['mean_de']:.1f}"
    return tag


def _draw_callout(
    draw: ImageDraw.ImageDraw,
    x: int,
    y: int,
    label: str,
    color: tuple[int, int, int],
    font: Any,
    max_x: int,
    *,
    min_x: int = 2,
    min_y: int = 2,
    max_y: int = 100000,
    box_bottom_y: int | None = None,
    box_right_x: int | None = None,
    placed: list[tuple[int, int, int, int]] | None = None,
) -> None:
    tb = draw.textbbox((0, 0), label, font=font)
    tw = max(1, tb[2] - tb[0])
    th = max(1, tb[3] - tb[1])
    pad_x, pad_y = 6, 3
    bw = tw + pad_x * 2
    bh = th + pad_y * 2

    def _clamp(cx: int, cy: int) -> tuple[int, int]:
        rx = max(min_x, min(cx, max_x - bw - 2))
        ry = max(min_y, min(cy, max_y - bh - 2))
        return rx, ry

    candidates: list[tuple[int, int]] = [
        (x, y - bh - 3),
    ]
    if box_bottom_y is not None:
        candidates.append((x, box_bottom_y + 3))
    if box_right_x is not None:
        candidates.append((box_right_x - bw, y - bh - 3))
        if box_bottom_y is not None:
            candidates.append((box_right_x - bw, box_bottom_y + 3))
    for step in range(1, 7):
        candidates.append((x, y - bh - 3 - step * (bh + 4)))
        if box_bottom_y is not None:
            candidates.append((x, box_bottom_y + 3 + step * (bh + 4)))

    bx0, by0 = _clamp(candidates[0][0], candidates[0][1])
    if placed is not None:
        for cx, cy in candidates:
            tx, ty = _clamp(cx, cy)
            overlap = any(
                not (tx + bw + 4 <= px0 or tx >= px1 + 4 or ty + bh + 4 <= py0 or ty >= py1 + 4)
                for (px0, py0, px1, py1) in placed
            )
            if not overlap:
                bx0, by0 = tx, ty
                break
        placed.append((bx0, by0, bx0 + bw, by0 + bh))

    bx1 = bx0 + bw
    by1 = by0 + bh
    draw.rectangle([bx0, by0, bx1, by1], fill=color)
    draw.text((bx0 + pad_x, by0 + pad_y - tb[1]), label, fill=(255, 255, 255), font=font)


def _render_annotated_png(
    base_img: Image.Image,
    curr_img: Image.Image,
    elements: list[dict[str, Any]],
    out_path: Path,
) -> Path:
    header_h = 44
    gap = 24
    canvas_w = base_img.width + gap + curr_img.width
    canvas_h = header_h + max(base_img.height, curr_img.height)
    canvas = Image.new("RGB", (canvas_w, canvas_h), (244, 242, 238))
    canvas.paste(base_img, (0, header_h))
    right_x = base_img.width + gap
    canvas.paste(curr_img, (right_x, header_h))

    draw = ImageDraw.Draw(canvas)
    title_font = _load_latin_font(16)
    label_font = _load_latin_font(12)

    draw.rectangle([0, 0, canvas_w, header_h], fill=(28, 30, 36))
    draw.text((16, 12), "BASELINE DOM", fill=(242, 240, 236), font=title_font)
    draw.text((right_x + 16, 12), "CURRENT DOM (ANNOTATED)", fill=(242, 240, 236), font=title_font)

    placed_left: list[tuple[int, int, int, int]] = []
    placed_right: list[tuple[int, int, int, int]] = []

    for el in elements:
        st = str(el["status"])
        if st == "unchanged":
            continue
        color = _STATUS_COLOR_RGB.get(st, (232, 28, 107))
        callout = _format_callout(el)
        b_box = el.get("baseline_bbox")
        c_box = el.get("current_bbox")
        if b_box is not None:
            bx0 = int(round(b_box["x"]))
            by0 = header_h + int(round(b_box["y"]))
            bx1 = int(round(b_box["x"] + b_box["w"]))
            by1 = header_h + int(round(b_box["y"] + b_box["h"]))
            draw.rectangle([bx0, by0, bx1, by1], outline=color, width=3)
            if st == "removed":
                _draw_callout(
                    draw,
                    bx0,
                    by0,
                    callout,
                    color,
                    label_font,
                    base_img.width,
                    min_x=4,
                    min_y=header_h + 4,
                    max_y=canvas_h - 4,
                    box_bottom_y=by1,
                    box_right_x=bx1,
                    placed=placed_left,
                )
        if c_box is not None:
            cx0 = right_x + int(round(c_box["x"]))
            cy0 = header_h + int(round(c_box["y"]))
            cx1 = right_x + int(round(c_box["x"] + c_box["w"]))
            cy1 = header_h + int(round(c_box["y"] + c_box["h"]))
            draw.rectangle([cx0, cy0, cx1, cy1], outline=color, width=3)
            _draw_callout(
                draw,
                cx0,
                cy0,
                callout,
                color,
                label_font,
                canvas_w,
                min_x=right_x + 4,
                min_y=header_h + 4,
                max_y=canvas_h - 4,
                box_bottom_y=cy1,
                box_right_x=cx1,
                placed=placed_right,
            )

    canvas.save(out_path, format="PNG")
    return out_path


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _render_dom_diff_html(
    *,
    baseline_html: Path,
    current_html: Path,
    summary: dict[str, Any],
    elements: list[dict[str, Any]],
    annotated_rel: str,
    shift_tol_px: float,
    max_de: float,
    viewport: tuple[int, int],
) -> str:
    """生成零 CDN、浅/深双模式且通过 ui_audit 零误差门禁的 DOM 元素回归报告 HTML。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name="warm-editorial") or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    light_vars.update({
        "--st-ok-bg": "#E3F3F7",
        "--st-ok-fg": "#0A4A63",
        "--st-shift-bg": "#FBF1DF",
        "--st-shift-fg": "#6E3B07",
        "--st-style-bg": "#FCEAE7",
        "--st-style-fg": "#8C1D18",
        "--st-add-bg": "#EAEBF9",
        "--st-add-fg": "#262A78",
    })
    dark_vars.update({
        "--st-ok-bg": "#0D2C36",
        "--st-ok-fg": "#A8E6F7",
        "--st-shift-bg": "#38250B",
        "--st-shift-fg": "#FFD89E",
        "--st-style-bg": "#3D1715",
        "--st-style-fg": "#FFC2BC",
        "--st-add-bg": "#1A1E40",
        "--st-add-fg": "#C5CCFF",
    })

    badge_cls_map = {
        "unchanged": "st-ok",
        "layout-shift": "st-shift",
        "style-changed": "st-style",
        "layout+style": "st-style",
        "added": "st-add",
        "removed": "st-shift",
    }

    rows: list[str] = []
    for el in elements:
        st = str(el["status"])
        cls = badge_cls_map.get(st, "st-style")
        rows.append(
            f'<tr data-status="{html.escape(st, quote=True)}">'
            f'<td class="mono">{html.escape(str(el["key"]))}</td>'
            f'<td><span class="badge {cls}">{html.escape(st)}</span></td>'
            f'<td class="num">{el["dx"]:+.2f}, {el["dy"]:+.2f}, {el["dw"]:+.2f}, {el["dh"]:+.2f}</td>'
            f'<td class="num">{el["max_geom_delta_px"]:.2f} px</td>'
            f'<td class="num">{el["mean_de"]:.2f}</td>'
            f'<td class="num">{el["pixel_diff_ratio"] * 100:.2f}%</td>'
            f'<td>{html.escape(str(el.get("text") or "—"))}</td>'
            "</tr>"
        )
    rows_html = "\n".join(rows) if rows else '<tr><td colspan="7">未匹配到任何语义 DOM 元素。</td></tr>'

    overall_ok = bool(summary["changed"] == 0 and summary["added"] == 0 and summary["removed"] == 0)
    overall_label = "PASS" if overall_ok else "DIFF"
    overall_cls = "st-ok" if overall_ok else "st-style"
    img_src = html.escape(quote(annotated_rel, safe="/:@!$&'()*+,;=-._~"), quote=True)
    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DOM 元素级视觉回归报告</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', sans-serif;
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
*, *::before, *::after {{ box-sizing: border-box; }}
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
  overflow-x: clip;
}}
.shell {{
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 48px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border);
}}
h1 {{
  margin: 0 0 6px;
  font-size: clamp(1.5rem, 3vw, 2rem);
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
.btn {{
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
.btn:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.btn[aria-pressed="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px 16px;
}}
.kpi-label {{
  display: block;
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.kpi-val {{
  font-size: 1.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}}
.shot-box {{
  margin: 16px 0 24px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
}}
.shot-box figcaption {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
  margin-bottom: 10px;
}}
img {{
  display: block;
  max-width: 100%;
  width: 100%;
  height: auto;
  aspect-ratio: 16 / 10;
  object-fit: contain;
  border-radius: 6px;
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-bottom: 14px;
}}
.table-wrap {{
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: 12px;
  background-color: var(--surface);
}}
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.875rem;
}}
th, td {{
  padding: 10px 12px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  overflow-wrap: anywhere;
}}
th {{
  background-color: var(--surface-alt);
  font-weight: 700;
  white-space: nowrap;
}}
.mono {{ font-family: var(--font-mono); font-size: 0.8125rem; }}
.num {{ font-family: var(--font-mono); font-variant-numeric: tabular-nums; white-space: nowrap; }}
.badge {{
  display: inline-block;
  padding: 3px 10px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.75rem;
  font-weight: 700;
  border: 1px solid currentColor;
  white-space: nowrap;
}}
.st-ok {{ background-color: var(--st-ok-bg); color: var(--st-ok-fg); }}
.st-shift {{ background-color: var(--st-shift-bg); color: var(--st-shift-fg); }}
.st-style {{ background-color: var(--st-style-bg); color: var(--st-style-fg); }}
.st-add {{ background-color: var(--st-add-bg); color: var(--st-add-fg); }}
footer {{
  margin-top: 28px;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
@media (max-width: 720px) {{
  .kpi-strip {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition: none !important; animation: none !important; }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div>
      <h1>DOM 元素级视觉回归报告</h1>
      <p class="subtitle">基线：{html.escape(baseline_html.name)} · 当前：{html.escape(current_html.name)} · 视口 {viewport[0]}×{viewport[1]} · 阈值 shift&gt;{shift_tol_px:g}px / ΔE&gt;{max_de:g} · {generated_at}</p>
    </div>
    <div class="controls">
      <span class="badge {overall_cls}">结果 {overall_label}</span>
      <button type="button" class="btn" id="btn-theme" aria-pressed="false">切换浅/深模式</button>
    </div>
  </header>
  <section class="kpi-strip" aria-label="汇总指标">
    <div class="kpi-card"><span class="kpi-label">元素总数</span><span class="kpi-val">{summary["total"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">未变更</span><span class="kpi-val">{summary["unchanged"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">偏移/样式变更</span><span class="kpi-val">{summary["changed"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">新增 / 移除</span><span class="kpi-val">{summary["added"]} / {summary["removed"]}</span></div>
  </section>
  <main>
    <figure class="shot-box">
      <figcaption>并排 DOM 标注对比图（琥珀=偏移 · 品红=色差 · 靛蓝=新增 · 橙红=移除）</figcaption>
      <img src="{img_src}" alt="DOM 元素级并排标注对比图" loading="lazy">
    </figure>
    <nav class="filter-bar" aria-label="状态筛选">
      <button type="button" class="btn filter-btn" data-filter="all" aria-pressed="true">全部</button>
      <button type="button" class="btn filter-btn" data-filter="layout-shift" aria-pressed="false">仅偏移</button>
      <button type="button" class="btn filter-btn" data-filter="style-changed" aria-pressed="false">仅样式</button>
      <button type="button" class="btn filter-btn" data-filter="layout+style" aria-pressed="false">偏移+样式</button>
      <button type="button" class="btn filter-btn" data-filter="added" aria-pressed="false">新增</button>
      <button type="button" class="btn filter-btn" data-filter="removed" aria-pressed="false">移除</button>
    </nav>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>元素标识</th>
            <th>状态</th>
            <th>dx, dy, dw, dh (px)</th>
            <th>最大几何偏移</th>
            <th>平均 ΔE</th>
            <th>差异像素比</th>
            <th>文本预览</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>
    </div>
  </main>
  <footer>由 yf-design visual_diff dom-diff 生成 · 零 CDN 全离线报告</footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  if (themeBtn) {{
    themeBtn.addEventListener("click", function () {{
      const cur = root.dataset.theme || (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
      const nxt = cur === "dark" ? "light" : "dark";
      root.dataset.theme = nxt;
      themeBtn.setAttribute("aria-pressed", String(nxt === "dark"));
    }});
  }}
  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const rows = Array.from(document.querySelectorAll("tbody tr[data-status]"));
  filterBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      const target = btn.getAttribute("data-filter") || "all";
      filterBtns.forEach(function (b) {{ b.setAttribute("aria-pressed", String(b === btn)); }});
      rows.forEach(function (tr) {{
        tr.hidden = target !== "all" && tr.getAttribute("data-status") !== target;
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""


def _export_dom_diff_sarif(elements: list[dict[str, Any]], current_html: str, sarif_out: Path | str) -> str:
    findings: list[dict[str, Any]] = []
    for el in elements:
        st = str(el["status"])
        if st == "unchanged":
            continue
        code, severity = _STATUS_SARIF.get(st, ("dom-diff-changed", "error"))
        findings.append(
            normalize_finding(
                {
                    "code": code,
                    "severity": severity,
                    "detail": (
                        f"元素 {el['key']} ({el.get('selector', '')}) 状态={st}, "
                        f"max_geom_delta={el['max_geom_delta_px']:.2f}px, "
                        f"mean_de={el['mean_de']:.2f}, pixel_diff_ratio={el['pixel_diff_ratio']:.4f}"
                    ),
                    "fix": "请检查 dom_diff_annotated.png 确认元素几何偏移或样式色差是否为预期改动。",
                },
                source="yf-design.visual_diff.dom_diff",
                default_file=current_html,
            )
        )
    return str(write_sarif_log(sarif_out, findings, tool_name="yf-design-dom-diff"))


def compare_dom_pages(
    baseline_html: Path | str,
    current_html: Path | str,
    out_dir: Path | str,
    *,
    selectors: list[str] | tuple[str, ...] | str | None = None,
    viewport: tuple[int, int] = (1280, 800),
    shift_tol_px: float = 2.0,
    max_de: float = 3.0,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """使用 Playwright 渲染两份 HTML 页面并执行元素级 DOM 几何偏移与 CIE Lab 色差回归比对。"""
    base_path = Path(baseline_html).resolve()
    curr_path = Path(current_html).resolve()
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    selector_list = _normalize_selector_list(selectors)
    selector_csv = ", ".join(selector_list)

    base_shot = out_root / "dom_baseline.png"
    curr_shot = out_root / "dom_current.png"

    with open_browser() as browser:
        base_els = _capture_page_snapshot(browser, base_path, base_shot, selector_csv, viewport)
        curr_els = _capture_page_snapshot(browser, curr_path, curr_shot, selector_csv, viewport)

    base_img = _load_rgb_image(base_shot)
    curr_img = _load_rgb_image(curr_shot)
    base_arr = np.asarray(base_img, dtype=np.uint8)
    curr_arr = np.asarray(curr_img, dtype=np.uint8)

    base_map = {str(e["key"]): e for e in base_els}
    curr_map = {str(e["key"]): e for e in curr_els}

    ordered_keys = list(base_map.keys()) + [k for k in curr_map.keys() if k not in base_map]
    elements: list[dict[str, Any]] = []
    counts = {
        "unchanged": 0,
        "layout-shift": 0,
        "style-changed": 0,
        "layout+style": 0,
        "added": 0,
        "removed": 0,
    }

    for key in ordered_keys:
        b = base_map.get(key)
        c = curr_map.get(key)
        if b is not None and c is not None:
            bb, cb = b["bbox"], c["bbox"]
            dx = round(float(cb["x"] - bb["x"]), 2)
            dy = round(float(cb["y"] - bb["y"]), 2)
            dw = round(float(cb["w"] - bb["w"]), 2)
            dh = round(float(cb["h"] - bb["h"]), 2)
            max_geom = round(max(abs(dx), abs(dy), abs(dw), abs(dh)), 2)

            b_crop = _crop_rgb_bbox(base_arr, bb)
            c_crop = _crop_rgb_bbox(curr_arr, cb)
            if c_crop.shape[:2] != b_crop.shape[:2]:
                c_crop = cv2.resize(c_crop, (b_crop.shape[1], b_crop.shape[0]), interpolation=cv2.INTER_AREA)
            de_map = _compute_delta_e76(b_crop, c_crop)
            mean_de = round(float(np.mean(de_map)), 4)
            diff_px = int(np.count_nonzero(de_map > max_de))
            pixel_diff_ratio = round(diff_px / max(1, int(de_map.size)), 6)

            shifted = max_geom > shift_tol_px
            styled = mean_de > max_de
            if shifted and styled:
                status = "layout+style"
            elif shifted:
                status = "layout-shift"
            elif styled:
                status = "style-changed"
            else:
                status = "unchanged"

            counts[status] += 1
            elements.append({
                "key": key,
                "tag": c["tag"],
                "selector": c["selector"],
                "text": c.get("text", ""),
                "status": status,
                "baseline_bbox": bb,
                "current_bbox": cb,
                "dx": dx,
                "dy": dy,
                "dw": dw,
                "dh": dh,
                "max_geom_delta_px": max_geom,
                "mean_de": mean_de,
                "pixel_diff_ratio": pixel_diff_ratio,
            })
        elif c is not None:
            counts["added"] += 1
            elements.append({
                "key": key,
                "tag": c["tag"],
                "selector": c["selector"],
                "text": c.get("text", ""),
                "status": "added",
                "baseline_bbox": None,
                "current_bbox": c["bbox"],
                "dx": 0.0,
                "dy": 0.0,
                "dw": 0.0,
                "dh": 0.0,
                "max_geom_delta_px": 0.0,
                "mean_de": 0.0,
                "pixel_diff_ratio": 1.0,
            })
        elif b is not None:
            counts["removed"] += 1
            elements.append({
                "key": key,
                "tag": b["tag"],
                "selector": b["selector"],
                "text": b.get("text", ""),
                "status": "removed",
                "baseline_bbox": b["bbox"],
                "current_bbox": None,
                "dx": 0.0,
                "dy": 0.0,
                "dw": 0.0,
                "dh": 0.0,
                "max_geom_delta_px": 0.0,
                "mean_de": 0.0,
                "pixel_diff_ratio": 1.0,
            })

    summary = {
        "total": len(elements),
        "unchanged": counts["unchanged"],
        "layout_shift": counts["layout-shift"],
        "style_changed": counts["style-changed"],
        "layout_and_style": counts["layout+style"],
        "changed": counts["layout-shift"] + counts["style-changed"] + counts["layout+style"],
        "added": counts["added"],
        "removed": counts["removed"],
    }
    ok = bool(summary["changed"] == 0 and summary["added"] == 0 and summary["removed"] == 0)

    annotated_path = _render_annotated_png(base_img, curr_img, elements, out_root / "dom_diff_annotated.png")
    html_path = out_root / "dom_diff_report.html"
    html_path.write_text(
        _render_dom_diff_html(
            baseline_html=base_path,
            current_html=curr_path,
            summary=summary,
            elements=elements,
            annotated_rel=annotated_path.name,
            shift_tol_px=shift_tol_px,
            max_de=max_de,
            viewport=viewport,
        ),
        encoding="utf-8",
    )

    result: dict[str, Any] = {
        "ok": ok,
        "baseline_html": str(base_path),
        "current_html": str(curr_path),
        "viewport": list(viewport),
        "selectors": selector_list,
        "shift_tol_px": float(shift_tol_px),
        "max_de": float(max_de),
        "summary": summary,
        "elements": elements,
        "annotated_png": str(annotated_path),
        "report_html": str(html_path),
    }

    if sarif_out is not None:
        result["sarif_out"] = _export_dom_diff_sarif(elements, str(curr_path), sarif_out)

    json_path = out_root / "dom_diff_report.json"
    result["report_json"] = str(json_path)
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def register_dom_diff_subparser(sub: Any) -> Any:
    """在 visual_diff CLI 上注册 dom-diff 子命令。"""
    p_dom = sub.add_parser("dom-diff", help="Playwright 元素级 DOM 视觉回归比对（几何偏移 + CIE Lab ΔE + 标注图 + HTML/SARIF）")
    p_dom.add_argument("baseline_html", type=Path, help="基线 HTML 页面路径")
    p_dom.add_argument("current_html", type=Path, help="当前 HTML 页面路径")
    p_dom.add_argument("--out-dir", type=Path, required=True, help="DOM 回归报告输出目录")
    p_dom.add_argument("--selectors", default=None, help="可选：逗号分隔的 CSS 选择器列表")
    p_dom.add_argument("--shift-tol-px", type=float, default=2.0, help="允许的最大几何偏移像素阈值（默认 2.0）")
    p_dom.add_argument("--max-de", type=float, default=3.0, help="允许的最大裁剪区域平均 CIE Lab ΔE（默认 3.0）")
    p_dom.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_dom.add_argument("--fail-on-diff", action="store_true", help="存在偏移/样式变更/新增/移除（ok=False）时返回退出码 1")
    p_dom.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")
    return p_dom


def run_dom_diff_cli(args: Any) -> int:
    """执行 visual_diff dom-diff CLI 分发。"""
    sel_list = [s.strip() for s in str(args.selectors).split(",") if s.strip()] if args.selectors else None
    res = compare_dom_pages(
        args.baseline_html,
        args.current_html,
        args.out_dir,
        selectors=sel_list,
        shift_tol_px=args.shift_tol_px,
        max_de=args.max_de,
        sarif_out=args.sarif,
    )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        s = res["summary"]
        status_zh = "PASS" if res["ok"] else "DIFF"
        print(
            f"[visual_diff dom-diff] {status_zh} | 总计={s['total']} | 未变={s['unchanged']} | "
            f"偏移={s['layout_shift']} | 样式={s['style_changed']} | 偏移+样式={s['layout_and_style']} | "
            f"新增={s['added']} | 移除={s['removed']}"
        )
        print(f"  标注图：{res['annotated_png']}")
        print(f"  HTML 报告：{res['report_html']}")
    return 1 if (args.fail_on_diff and not res["ok"]) else 0
