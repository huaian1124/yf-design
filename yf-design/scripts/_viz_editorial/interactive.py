"""yf-design 商业图表零 CDN 交互 HTML 与导出画布构建器（含入场动效、系列聚焦与离线工具栏）。"""
from __future__ import annotations

from html import escape
from typing import Any

from palette import ensure_contrast


def _build_interactive_html(
    rendered: dict[str, Any],
    tokens: dict[str, Any],
    title: str,
    *,
    animate: bool = True,
) -> str:
    """构建零 CDN、通过 ui_audit 0 Error / 0 Warning 的原生 JS 交互 HTML。

    支持：
    - 可选轻量分段交错入场动效（animate=True，严格遵守 prefers-reduced-motion: reduce）。
    - data-tip 悬停/键盘焦点浮层。
    - 点击或键盘 Enter/Space 聚焦系列或数据项（优先匹配 data-series，缺失时高亮单个 mark），再次点击或 Escape 清除。
    - 内置离线高对比度工具栏（重置聚焦、下载 SVG、复制摘要）。
    """
    scheme = "dark" if tokens["is_dark"] else "light"
    page_bg = tokens["bg"]
    surface_bg = tokens["surface"]
    fg = ensure_contrast(tokens["ink"], page_bg, dark_bg=tokens["is_dark"], min_ratio=7.0)
    fg_sec = ensure_contrast(tokens["ink_sec"], page_bg, dark_bg=tokens["is_dark"], min_ratio=4.65)
    btn_fg = ensure_contrast(tokens["ink"], surface_bg, dark_bg=tokens["is_dark"], min_ratio=7.0)
    btn_border = ensure_contrast(tokens["axis"], page_bg, dark_bg=tokens["is_dark"], min_ratio=3.0)
    focus_col = ensure_contrast(tokens["accent"], page_bg, dark_bg=tokens["is_dark"], min_ratio=4.5)
    tip_bg = tokens["tooltip_bg"]
    tip_fg = ensure_contrast(tokens["tooltip_fg"], tip_bg, dark_bg=(not tokens["is_dark"]), min_ratio=7.0)
    w = int(rendered["width"])
    safe_title = escape(title or "Editorial Chart")
    frame_cls = "chart-frame ed-animate" if animate else "chart-frame"

    anim_css = ""
    if animate:
        anim_css = """
.ed-animate svg .ed-mark {
  opacity: 0;
  transform-box: fill-box;
  transform-origin: center;
  animation: ed-mark-in 0.42s cubic-bezier(0.22, 1, 0.36, 1) forwards;
  animation-delay: var(--ed-delay, 0ms);
}
.ed-animate svg path[fill="none"] {
  animation: ed-fade-in 0.55s ease-out forwards;
}
@keyframes ed-mark-in {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
@keyframes ed-fade-in {
  from { opacity: 0; }
  to { opacity: 1; }
}
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{safe_title}</title>
<style>
:root {{
  color-scheme: {scheme};
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  font-size: 16px;
  line-height: 1.5;
  background-color: {page_bg};
  color: {fg};
  font-family: {tokens["font_sans"]};
}}
.stage {{
  max-width: {w + 48}px;
  margin: 0 auto;
  padding: 20px 24px 28px;
}}
.ed-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}}
.ed-toolbar-actions {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.ed-btn {{
  appearance: none;
  border: 1px solid {btn_border};
  background-color: {surface_bg};
  color: {btn_fg};
  font-family: {tokens["font_sans"]};
  font-size: 13px;
  font-weight: 600;
  line-height: 1.2;
  padding: 7px 12px;
  border-radius: 6px;
  cursor: pointer;
  transition: border-color 0.14s ease, transform 0.12s ease;
}}
.ed-btn:hover {{
  border-color: {focus_col};
}}
.ed-btn:focus-visible {{
  outline: 2px solid {focus_col};
  outline-offset: 2px;
}}
.ed-status {{
  margin: 0;
  font-size: 13px;
  color: {fg_sec};
  min-height: 1.4em;
}}
.chart-frame {{
  width: 100%;
  overflow-x: auto;
}}
.chart-frame svg {{
  display: block;
  width: 100%;
  max-width: {w}px;
  height: auto;
  margin: 0 auto;
}}
.ed-mark {{
  cursor: pointer;
  transition: opacity 0.16s ease, stroke-width 0.14s ease;
}}
.ed-mark:focus:not(:focus-visible) {{
  outline: none;
}}
.ed-mark:focus-visible {{
  outline: 2px solid {focus_col};
  outline-offset: 2px;
}}
svg.has-focus .ed-mark.ed-dimmed,
svg.has-focus .ed-series-line.ed-dimmed,
svg.has-focus [data-series].ed-dimmed {{
  opacity: 0.36 !important;
}}
svg.has-focus .ed-mark.ed-selected {{
  opacity: 1 !important;
}}
svg.has-focus .ed-series-line.ed-selected {{
  opacity: 1 !important;
  stroke-width: 3.6;
}}
svg.has-focus circle.ed-mark.ed-selected,
svg.has-focus rect.ed-mark.ed-selected {{
  stroke: {focus_col};
  stroke-width: 2.4;
}}
#ed-tip {{
  position: fixed;
  z-index: 20;
  pointer-events: none;
  opacity: 0;
  padding: 8px 12px;
  border-radius: 6px;
  background-color: {tip_bg};
  color: {tip_fg};
  font-size: 13px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  box-shadow: 0 8px 24px rgba(0, 0, 0, 0.22);
  max-width: 320px;
  transition: opacity 0.12s ease;
}}
#ed-tip.visible {{
  opacity: 1;
}}
{anim_css}
@media (prefers-reduced-motion: reduce) {{
  .ed-animate svg .ed-mark,
  .ed-animate svg path[fill="none"] {{
    animation: none !important;
    opacity: 1 !important;
    transform: none !important;
  }}
  .ed-mark,
  .ed-btn,
  #ed-tip {{
    transition: none !important;
  }}
}}
</style>
</head>
<body>
<main class="stage">
  <div class="ed-toolbar" role="toolbar" aria-label="图表交互工具栏">
    <div class="ed-toolbar-actions">
      <button type="button" class="ed-btn" id="ed-reset-btn">重置聚焦</button>
      <button type="button" class="ed-btn" id="ed-download-btn">下载 SVG</button>
      <button type="button" class="ed-btn" id="ed-copy-btn">复制摘要</button>
    </div>
    <p class="ed-status" id="ed-status" role="status" aria-live="polite"></p>
  </div>
  <div class="{frame_cls}">
    {rendered["svg"]}
  </div>
</main>
<div id="ed-tip" role="status" aria-live="polite"></div>
<script>
(() => {{
  const stage = document.querySelector(".stage");
  const svg = stage ? stage.querySelector("svg") : null;
  const tip = document.getElementById("ed-tip");
  const statusEl = document.getElementById("ed-status");
  const resetBtn = document.getElementById("ed-reset-btn");
  const downloadBtn = document.getElementById("ed-download-btn");
  const copyBtn = document.getElementById("ed-copy-btn");
  if (!svg || !tip) return;

  const setStatus = (msg) => {{
    if (statusEl) statusEl.textContent = msg || "";
  }};

  // 为标记分配轻量分段交错延迟（仅影响 CSS 入场动画）
  const marks = Array.from(svg.querySelectorAll(".ed-mark"));
  const seriesItems = Array.from(svg.querySelectorAll(".ed-mark, [data-series]"));
  marks.forEach((el, idx) => {{
    const delayMs = Math.min(480, idx * 28);
    el.style.setProperty("--ed-delay", delayMs + "ms");
  }});

  let activeSeries = null;
  let activeMark = null;

  const clearFocus = (announce = false) => {{
    activeSeries = null;
    activeMark = null;
    svg.classList.remove("has-focus");
    seriesItems.forEach((m) => {{
      m.classList.remove("ed-dimmed", "ed-selected");
    }});
    if (announce) setStatus("已重置聚焦");
  }};

  const applyFocus = (el) => {{
    if (!el) return;
    const series = el.getAttribute("data-series");
    if (series) {{
      if (activeSeries === series) {{
        clearFocus(true);
        return;
      }}
      activeSeries = series;
      activeMark = null;
      svg.classList.add("has-focus");
      seriesItems.forEach((m) => {{
        const matched = m.getAttribute("data-series") === series;
        m.classList.toggle("ed-selected", matched);
        m.classList.toggle("ed-dimmed", !matched);
      }});
      setStatus("已聚焦系列：" + series);
      return;
    }}
    if (activeMark === el) {{
      clearFocus(true);
      return;
    }}
    activeSeries = null;
    activeMark = el;
    svg.classList.add("has-focus");
    seriesItems.forEach((m) => {{
      const matched = m === el;
      m.classList.toggle("ed-selected", matched);
      m.classList.toggle("ed-dimmed", !matched);
    }});
    const label = el.getAttribute("data-tip") || "所选数据项";
    setStatus("已聚焦：" + label);
  }};

  const show = (el, x, y) => {{
    const text = el.getAttribute("data-tip");
    if (!text) return;
    tip.textContent = text;
    tip.classList.add("visible");
    const rect = tip.getBoundingClientRect();
    const left = Math.min(window.innerWidth - rect.width - 12, Math.max(12, x + 14));
    const top = Math.min(window.innerHeight - rect.height - 12, Math.max(12, y - rect.height - 12));
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }};
  const hide = () => tip.classList.remove("visible");

  document.addEventListener("pointermove", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      show(target, e.clientX, e.clientY);
    }} else {{
      hide();
    }}
  }});
  document.addEventListener("focusin", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-tip]") : null;
    if (target) {{
      const r = target.getBoundingClientRect();
      show(target, r.left + r.width / 2, r.top);
    }}
  }});
  document.addEventListener("focusout", hide);

  svg.addEventListener("click", (e) => {{
    const target = e.target && e.target.closest ? e.target.closest("[data-series], .ed-mark") : null;
    if (target) {{
      applyFocus(target);
    }}
  }});
  document.addEventListener("keydown", (e) => {{
    if (e.key === "Escape") {{
      hide();
      if (activeSeries !== null || activeMark !== null) {{
        clearFocus(true);
      }}
      return;
    }}
    if (e.key === "Enter" || e.key === " ") {{
      const target = e.target && e.target.closest ? e.target.closest("svg [data-series], svg .ed-mark") : null;
      if (target) {{
        e.preventDefault();
        applyFocus(target);
      }}
    }}
  }});

  if (resetBtn) {{
    resetBtn.addEventListener("click", () => clearFocus(true));
  }}
  if (downloadBtn) {{
    downloadBtn.addEventListener("click", () => {{
      const serializer = new XMLSerializer();
      const source = serializer.serializeToString(svg);
      const blob = new Blob([source], {{ type: "image/svg+xml;charset=utf-8" }});
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const rawName = (document.title || "editorial-chart").trim().replace(/[\\/:*?"<>|]+/g, "_");
      link.href = url;
      link.download = (rawName || "editorial-chart") + ".svg";
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
      setStatus("已触发 SVG 下载");
    }});
  }}
  if (copyBtn) {{
    copyBtn.addEventListener("click", async () => {{
      const chartLabel = svg.getAttribute("aria-label") || document.title || "Editorial Chart";
      const tips = marks
        .map((m) => (m.getAttribute("data-tip") || "").trim())
        .filter(Boolean)
        .slice(0, 8);
      const summary = [chartLabel].concat(tips).join("\\n");
      try {{
        if (navigator.clipboard && navigator.clipboard.writeText) {{
          await navigator.clipboard.writeText(summary);
          setStatus("已复制图表摘要");
          return;
        }}
      }} catch (_err) {{}}
      try {{
        const area = document.createElement("textarea");
        area.value = summary;
        area.setAttribute("readonly", "");
        area.style.position = "fixed";
        area.style.opacity = "0";
        document.body.appendChild(area);
        area.select();
        document.execCommand("copy");
        document.body.removeChild(area);
        setStatus("已复制图表摘要");
      }} catch (_err) {{
        setStatus("当前环境无法写入剪贴板");
      }}
    }});
  }}
}})();
</script>
</body>
</html>
"""


def _build_export_canvas_html(svg_text: str, width: int, height: int, bg: str) -> str:
    """构建无边距离屏导出画布 HTML，用于 Chromium 300 DPI PNG 与矢量 PDF 渲染。"""
    return (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>@page{{size:{width}px {height}px;margin:0;}}"
        f"html,body{{margin:0;padding:0;width:{width}px;height:{height}px;overflow:hidden;background:{bg};}}"
        f"svg{{display:block;width:{width}px;height:{height}px;}}</style>"
        f"</head><body>{svg_text}</body></html>"
    )
