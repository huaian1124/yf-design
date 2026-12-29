"""出版级 PDF 7 维缺陷无损自动修复引擎（fix-pub）。

支持 4 项 100% 诚实无损修复：
  a. PDF002 纯空白页剔除（全部空白时保留首页防损坏）；
  b. PDF007 缺失元数据补全（支持显式参数与首页最大字号启发式标题提取）；
  c. PDF006 异形尺寸页归一化（show_pdf_page keep_proportion=True 等比居中嵌入，保留矢量与文本层）；
  d. PDF003 低 DPI 位图原位高清替换（page.replace_image，绝不伪造插值超分）。

修复后复跑 audit_publication_pdf，输出前后对比离线 HTML 报告与 OASIS SARIF 2.1.0。
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import html
from pathlib import Path
from typing import Any

from _common import import_pymupdf
from _diagnostics import normalize_finding, write_sarif_log
from _pdf_builder.pub_audit import _round_half_mm, audit_publication_pdf
from palette import build_semantic_tokens, resolve_theme

_IMAGE_EXTS: tuple[str, ...] = ("png", "jpg", "jpeg", "PNG", "JPG", "JPEG")


def _extract_heuristic_title(page: Any) -> str:
    """从保留后的首页启发式提取字号最大的非空白文本块作为候选标题。"""
    try:
        data = page.get_text("dict")
    except Exception:
        return ""
    candidates: list[tuple[float, int, str]] = []
    for b_idx, blk in enumerate(data.get("blocks") or []):
        if int(blk.get("type", 0)) != 0:
            continue
        max_size = 0.0
        parts: list[str] = []
        for line in blk.get("lines") or []:
            line_parts: list[str] = []
            for span in line.get("spans") or []:
                txt = str(span.get("text") or "").strip()
                if not txt:
                    continue
                sz = float(span.get("size") or 0.0)
                if sz > max_size:
                    max_size = sz
                line_parts.append(txt)
            if line_parts:
                parts.append(" ".join(line_parts))
        merged = " ".join(parts).strip()
        if merged and max_size > 0.0:
            candidates.append((max_size, -b_idx, merged))
    if not candidates:
        return ""
    candidates.sort(reverse=True)
    title = " ".join(candidates[0][2].split())
    return title[:120]


def _resolve_replacement_image(
    page_no: int,
    xref: int,
    image_map: dict[str, str | Path] | None,
    replace_images_dir: Path | None,
) -> Path | None:
    """按 image_map 与 replace_images_dir 规则解析低 DPI 位图的高清替换文件。"""
    if xref <= 0:
        return None
    if image_map:
        norm_map = {str(k).strip(): v for k, v in image_map.items()}
        for key in (f"p{page_no}_xref{xref}", f"xref_{xref}", str(xref)):
            raw_val = norm_map.get(key)
            if raw_val:
                cand = Path(raw_val)
                if cand.is_file():
                    return cand
    if replace_images_dir is not None and replace_images_dir.is_dir():
        stems = (f"p{page_no}_xref{xref}", f"xref_{xref}")
        for stem in stems:
            for ext in _IMAGE_EXTS:
                cand = replace_images_dir / f"{stem}.{ext}"
                if cand.is_file():
                    return cand
    return None


def _is_page_blank(page: Any) -> bool:
    """与 pub_audit 保持一致的纯空白页判定。"""
    text_chars = len(page.get_text("text").strip())
    img_count = len(page.get_images(full=True))
    drawings_count = len(page.get_drawings())
    return text_chars == 0 and img_count == 0 and drawings_count == 0


def _build_manual_items(
    after_audit: dict[str, Any],
    *,
    normalize_size: bool,
    margin_mm: float,
) -> list[dict[str, Any]]:
    """根据修复后复检发现生成诚实的待人工/源稿处理清单（严禁伪造修复）。"""
    items: list[dict[str, Any]] = []
    for f in after_audit.get("findings") or []:
        code = str(f.get("code") or "")
        severity = str(f.get("severity") or "warning")
        pages = list(f.get("pages") or [])
        title = str(f.get("title") or "")
        if code == "PDF003":
            xref = int(f.get("xref") or 0)
            bbox = list(f.get("bbox") or [])
            eff_dpi = f.get("effective_dpi")
            rec_px = list(f.get("recommended_min_px") or [])
            page_no = pages[0] if pages else 0
            rec_txt = f"{rec_px[0]}×{rec_px[1]} px" if len(rec_px) == 2 else "更高分辨率源图"
            items.append(
                {
                    "code": code,
                    "severity": severity,
                    "page": page_no,
                    "pages": pages,
                    "xref": xref,
                    "bbox": bbox,
                    "width_px": int(f.get("width_px") or 0),
                    "height_px": int(f.get("height_px") or 0),
                    "effective_dpi": eff_dpi,
                    "recommended_min_px": rec_px,
                    "title": title,
                    "reason": "未提供匹配的高清替换图，严禁通过插值放大伪造分辨率。",
                    "action": (
                        f"请提供至少 {rec_txt} 的原始高清图，命名为 "
                        f"p{page_no}_xref{xref}.png（或 xref_{xref}.png）后通过 --replace-images 重新运行 fix-pub。"
                    ),
                }
            )
        elif code == "PDF004":
            items.append(
                {
                    "code": code,
                    "severity": severity,
                    "pages": pages,
                    "title": title,
                    "reason": "未嵌入字体无法安全地从缺失字库文件的 PDF 中无损重建。",
                    "action": "请回到源排版软件（Word/LaTeX/InDesign），导出时勾选“嵌入全部字体”或选择 PDF/A 预设。",
                }
            )
        elif code == "PDF005":
            items.append(
                {
                    "code": code,
                    "severity": severity,
                    "pages": pages,
                    "title": title,
                    "reason": "扫描页缺少可检索文本层，本工具不内置猜测式 OCR。",
                    "action": "请对相关页面执行专业 OCR 生成双层 PDF，或改由原生电子稿重新导出。",
                }
            )
        elif code == "PDF006":
            action = (
                "可添加 --normalize-size 参数将异形页等比居中嵌入主尺寸页面。"
                if not normalize_size
                else "请检查源稿纸张尺寸设置并重新导出。"
            )
            items.append(
                {
                    "code": code,
                    "severity": severity,
                    "pages": pages,
                    "title": title,
                    "reason": "存在超出 2.0 mm 容差的异形尺寸页面。",
                    "action": action,
                }
            )
        elif code == "PDF007":
            if "边距" in title:
                items.append(
                    {
                        "code": code,
                        "severity": severity,
                        "pages": pages,
                        "title": title,
                        "reason": "直接裁切或整体缩页会破坏既有版式比例与阅读字号，需源稿修正。",
                        "action": f"请在源稿中将正文安全边距调整至 ≥ {margin_mm:g} mm 后重新导出（若为页眉/页脚可忽略）。",
                    }
                )
            else:
                items.append(
                    {
                        "code": code,
                        "severity": severity,
                        "pages": pages,
                        "title": title,
                        "reason": "未能从源稿自动推断全部缺失元数据字段。",
                        "action": "请通过 --title / --author / --subject 显式指定元数据后重跑 fix-pub。",
                    }
                )
        else:
            items.append(
                {
                    "code": code,
                    "severity": severity,
                    "pages": pages,
                    "title": title,
                    "reason": str(f.get("detail") or ""),
                    "action": str(f.get("fix") or "请在源稿中检查并修正。"),
                }
            )
    return items


def _render_compare_report_html(
    report: dict[str, Any],
    *,
    palette_name: str = "warm-editorial",
) -> str:
    """生成零 CDN、浅/深双模式切换、WCAG >=4.85:1、320px 零溢出的离线前后对比 HTML 报告。"""
    resolved = resolve_theme(palette_name=palette_name) or resolve_theme(palette_name="warm-editorial")
    assert resolved is not None
    accent_hex = str(resolved.get("accent") or "#B84A27")
    tokens = build_semantic_tokens(accent_hex)
    lt = tokens["light"]
    dk = tokens["dark"]

    # 选用中性色阶的高对比度端点，确保浅/深双模式下正文及次级文字对比度均稳达 WCAG >= 4.85:1
    lt_bg = lt["surfaces"]["surface_1"]
    lt_card = lt["surfaces"]["surface_2"]
    lt_surface3 = lt["surfaces"]["surface_3"]
    lt_ink = lt["semantic"]["text_primary"]
    lt_muted = lt["neutral_scale"]["700"]
    lt_border = lt["semantic"]["border_subtle"]
    lt_accent = lt["accent_scale"]["700"]
    lt_accent_soft = lt["semantic"]["accent_soft"]
    lt_pass = lt["semantic"]["success"]
    lt_warn = lt["neutral_scale"]["800"]
    lt_fail = lt["semantic"]["error"]

    dk_bg = dk["surfaces"]["surface_1"]
    dk_card = dk["surfaces"]["surface_2"]
    dk_surface3 = dk["surfaces"]["surface_3"]
    dk_ink = dk["semantic"]["text_primary"]
    dk_muted = dk["neutral_scale"]["300"]
    dk_border = dk["semantic"]["border_subtle"]
    dk_accent = dk["accent_scale"]["300"]
    dk_accent_soft = dk["semantic"]["accent_soft"]
    dk_pass = dk["semantic"]["success"]
    dk_warn = dk["neutral_scale"]["200"]
    dk_fail = dk["semantic"]["error"]

    fonts = resolved.get("fonts") or {}
    font_sans = fonts.get("sans") or "system-ui, -apple-system, 'PingFang SC', 'Microsoft YaHei', sans-serif"
    font_display = fonts.get("display") or font_sans
    font_num = fonts.get("num") or "ui-monospace, SFMono-Regular, Menlo, monospace"

    before = report["before"]
    after = report["after"]
    score_delta = int(report["score_delta"])
    delta_str = f"+{score_delta}" if score_delta > 0 else str(score_delta)
    errors_fixed = int(report["errors_fixed"])
    warnings_fixed = int(report["warnings_fixed"])
    ok_after = bool(after.get("ok"))

    verdict_badge = (
        '<span class="badge badge-pass">修复后预检通过</span>'
        if ok_after
        else '<span class="badge badge-warn">仍有待人工处理项</span>'
    )

    actions_rows: list[str] = []
    for act in report.get("actions_applied") or []:
        actions_rows.append(
            "<tr>"
            f'<td><code>{html.escape(str(act.get("code", "")))}</code></td>'
            f'<td>{html.escape(str(act.get("action", "")))}</td>'
            f'<td>{html.escape(str(act.get("detail", "")))}</td>'
            "</tr>"
        )
    if not actions_rows:
        actions_rows.append('<tr><td colspan="3">本次未触发自动修复动作。</td></tr>')

    manual_rows: list[str] = []
    for item in report.get("manual_items") or []:
        sev = str(item.get("severity") or "warning")
        badge_cls = "badge-fail" if sev == "error" else "badge-warn"
        extra = ""
        if item.get("code") == "PDF003" and item.get("xref"):
            rec = item.get("recommended_min_px") or []
            rec_s = f"{rec[0]}×{rec[1]} px" if len(rec) == 2 else "-"
            extra = (
                f" (p{item.get('page', '-')}/xref {item.get('xref')}, "
                f"{item.get('effective_dpi', '-')} DPI, 需≥{rec_s})"
            )
        manual_rows.append(
            "<tr>"
            f'<td><code>{html.escape(str(item.get("code", "")))}</code></td>'
            f'<td><span class="badge {badge_cls}">{html.escape(sev.upper())}</span></td>'
            f'<td>{html.escape(str(item.get("title", "")) + extra)}</td>'
            f'<td>{html.escape(str(item.get("action", "")))}</td>'
            "</tr>"
        )
    if not manual_rows:
        manual_rows.append('<tr><td colspan="4">无残余待人工处理项，所有 7 维预检均已清零。</td></tr>')

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    src_name = html.escape(Path(str(report["source_pdf"])).name)
    out_name = html.escape(Path(str(report["output_pdf"])).name)

    return f"""<!DOCTYPE html>
<html lang="zh-CN" data-theme="light">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDF 出版质量修复对比报告 — {out_name}</title>
<style>
:root {{
  --bg: {lt_bg};
  --card: {lt_card};
  --surface-3: {lt_surface3};
  --ink: {lt_ink};
  --muted: {lt_muted};
  --border: {lt_border};
  --accent: {lt_accent};
  --accent-soft: {lt_accent_soft};
  --status-pass: {lt_pass};
  --status-warn: {lt_warn};
  --status-fail: {lt_fail};
  --font-sans: {font_sans};
  --font-display: {font_display};
  --font-num: {font_num};
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    --bg: {dk_bg};
    --card: {dk_card};
    --surface-3: {dk_surface3};
    --ink: {dk_ink};
    --muted: {dk_muted};
    --border: {dk_border};
    --accent: {dk_accent};
    --accent-soft: {dk_accent_soft};
    --status-pass: {dk_pass};
    --status-warn: {dk_warn};
    --status-fail: {dk_fail};
  }}
}}
[data-theme="dark"] {{
  --bg: {dk_bg};
  --card: {dk_card};
  --surface-3: {dk_surface3};
  --ink: {dk_ink};
  --muted: {dk_muted};
  --border: {dk_border};
  --accent: {dk_accent};
  --accent-soft: {dk_accent_soft};
  --status-pass: {dk_pass};
  --status-warn: {dk_warn};
  --status-fail: {dk_fail};
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--bg);
  color: var(--ink);
  font-family: var(--font-sans);
  line-height: 1.55;
  overflow-x: hidden;
}}
.wrap {{
  max-width: 1040px;
  margin: 0 auto;
  padding: 20px 16px 40px;
}}
.header {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  padding-bottom: 16px;
  border-bottom: 1px solid var(--border);
}}
.title {{
  margin: 0 0 6px;
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 3vw, 1.75rem);
  line-height: 1.25;
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  color: var(--muted);
  font-size: 0.9rem;
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.theme-btn {{
  background: var(--card);
  color: var(--ink);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 6px 12px;
  font-size: 0.85rem;
  cursor: pointer;
}}
.theme-btn:hover {{
  background: var(--surface-3);
}}
.badge {{
  display: inline-block;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 0.78rem;
  font-weight: 600;
  border: 1px solid var(--border);
  background: var(--surface-3);
  color: var(--ink);
  white-space: nowrap;
}}
.badge-pass {{ border-color: var(--status-pass); color: var(--status-pass); }}
.badge-warn {{ border-color: var(--status-warn); color: var(--status-warn); }}
.badge-fail {{ border-color: var(--status-fail); color: var(--status-fail); }}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
  min-width: 0;
}}
.kpi-label {{
  font-size: 0.8rem;
  color: var(--muted);
  margin-bottom: 4px;
}}
.kpi-val {{
  font-family: var(--font-num);
  font-size: 1.35rem;
  font-weight: 700;
  color: var(--ink);
}}
.kpi-sub {{
  font-size: 0.78rem;
  color: var(--muted);
  margin-top: 2px;
}}
.section {{
  margin-top: 24px;
}}
.section h2 {{
  margin: 0 0 10px;
  font-size: 1.05rem;
  font-family: var(--font-display);
}}
.table-wrap {{
  width: 100%;
  overflow-x: auto;
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 12px;
}}
table {{
  width: 100%;
  border-collapse: collapse;
  font-size: 0.88rem;
}}
th, td {{
  text-align: left;
  padding: 10px 12px;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
  overflow-wrap: anywhere;
}}
tr:last-child td {{ border-bottom: none; }}
th {{
  color: var(--muted);
  font-weight: 600;
  background: var(--surface-3);
  white-space: nowrap;
}}
code {{
  font-family: var(--font-num);
  font-size: 0.82rem;
  padding: 1px 4px;
  border-radius: 4px;
  background: var(--accent-soft);
  color: var(--accent);
}}
.footer {{
  margin-top: 28px;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  font-size: 0.8rem;
  color: var(--muted);
}}
</style>
</head>
<body>
<div class="wrap">
  <header class="header">
    <div>
      <h1 class="title">PDF 出版质量无损修复对比报告</h1>
      <p class="subtitle">源文件：{src_name} → 输出文件：{out_name} · 生成时间：{generated_at}</p>
    </div>
    <div class="controls">
      {verdict_badge}
      <button type="button" class="theme-btn" id="themeToggle" aria-label="切换浅色或深色主题">切换深色</button>
    </div>
  </header>

  <section class="kpi-grid" aria-label="修复前后关键指标">
    <div class="kpi-card">
      <div class="kpi-label">评分变化</div>
      <div class="kpi-val">{int(before["score"])} → {int(after["score"])}</div>
      <div class="kpi-sub">净变化 {delta_str} 分（等级 {html.escape(str(before["grade"]))} → {html.escape(str(after["grade"]))}）</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">阻断错误已修复</div>
      <div class="kpi-val">{errors_fixed}</div>
      <div class="kpi-sub">错误 {int(before["error_count"])} → {int(after["error_count"])}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">告警已修复</div>
      <div class="kpi-val">{warnings_fixed}</div>
      <div class="kpi-sub">告警 {int(before["warning_count"])} → {int(after["warning_count"])}</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">页数变化</div>
      <div class="kpi-val">{int(before["page_count"])} → {int(after["page_count"])}</div>
      <div class="kpi-sub">已执行自动修复 {len(report.get("actions_applied") or [])} 项</div>
    </div>
  </section>

  <section class="section">
    <h2>已执行的无损自动修复动作</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>规则</th><th>动作</th><th>详情</th></tr>
        </thead>
        <tbody>
          {"".join(actions_rows)}
        </tbody>
      </table>
    </div>
  </section>

  <section class="section">
    <h2>待人工 / 源稿处理清单（诚实报告，绝不伪造超分）</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>规则</th><th>级别</th><th>问题描述</th><th>建议修复动作</th></tr>
        </thead>
        <tbody>
          {"".join(manual_rows)}
        </tbody>
      </table>
    </div>
  </section>

  <footer class="footer">
    由 yf-design pub_fixer 生成 · 零 CDN 离线报告 · 色板：{html.escape(palette_name)}
  </footer>
</div>
<script>
(function () {{
  var root = document.documentElement;
  var btn = document.getElementById("themeToggle");
  function apply(theme) {{
    root.setAttribute("data-theme", theme);
    if (btn) btn.textContent = theme === "dark" ? "切换浅色" : "切换深色";
  }}
  var saved = null;
  try {{ saved = localStorage.getItem("yf-pub-fixer-theme"); }} catch (e) {{}}
  if (saved === "dark" || saved === "light") {{
    apply(saved);
  }} else if (window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches) {{
    apply("dark");
  }} else {{
    apply("light");
  }}
  if (btn) {{
    btn.addEventListener("click", function () {{
      var next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
      apply(next);
      try {{ localStorage.setItem("yf-pub-fixer-theme", next); }} catch (e) {{}}
    }});
  }}
}})();
</script>
</body>
</html>
"""


def fix_publication_pdf(
    pdf_path: Path | str,
    out_pdf: Path | str,
    *,
    title: str | None = None,
    author: str | None = None,
    subject: str | None = None,
    keywords: str | None = None,
    creator: str = "yf-design",
    force_meta: bool = False,
    remove_blank_pages: bool = True,
    normalize_size: bool = False,
    replace_images_dir: Path | str | None = None,
    image_map: dict[str, str | Path] | None = None,
    min_dpi: float = 150.0,
    margin_mm: float = 8.0,
    report_html: Path | str | None = None,
    sarif_out: Path | str | None = None,
    palette_name: str = "warm-editorial",
) -> dict[str, Any]:
    """对 PDF 执行 4 项 100% 诚实无损自动修复并输出对比报告与 SARIF。"""
    src = Path(pdf_path).resolve()
    dst = Path(out_pdf).resolve()
    if src == dst:
        raise ValueError(f"严禁覆盖原文件：输入与输出路径解析后相同 ({src})")
    if not src.is_file():
        raise FileNotFoundError(f"未找到待修复 PDF 文件：{src}")

    replace_dir = Path(replace_images_dir) if replace_images_dir is not None else None
    before_audit = audit_publication_pdf(src, min_dpi=min_dpi, margin_mm=margin_mm)

    pymupdf = import_pymupdf()
    doc = pymupdf.open(str(src))
    actions_applied: list[dict[str, Any]] = []
    replaced_xrefs: set[int] = set()
    normalized_doc = None

    try:
        # d. PDF003 低 DPI 位图原位高清替换（基于原始页码匹配，在剔除空白页前执行）
        if image_map or (replace_dir is not None and replace_dir.is_dir()):
            for f in before_audit.get("findings") or []:
                if str(f.get("code") or "") != "PDF003":
                    continue
                xref = int(f.get("xref") or 0)
                pages = list(f.get("pages") or [])
                if xref <= 0 or not pages or xref in replaced_xrefs:
                    continue
                orig_page_no = int(pages[0])
                if orig_page_no < 1 or orig_page_no > doc.page_count:
                    continue
                cand = _resolve_replacement_image(orig_page_no, xref, image_map, replace_dir)
                if cand is None:
                    continue
                try:
                    page = doc[orig_page_no - 1]
                    page.replace_image(xref, filename=str(cand))
                    replaced_xrefs.add(xref)
                    actions_applied.append(
                        {
                            "code": "PDF003",
                            "action": "位图原位高清替换",
                            "detail": f"第 {orig_page_no} 页 xref={xref} 已无损替换为 {cand.name}",
                        }
                    )
                except Exception as exc:
                    actions_applied.append(
                        {
                            "code": "PDF003",
                            "action": "位图替换跳过",
                            "detail": f"第 {orig_page_no} 页 xref={xref} 替换失败：{exc}",
                        }
                    )

        # a. PDF002 纯空白页剔除（若全部空白则保留首页防损坏）
        removed_blank_pages: list[int] = []
        if remove_blank_pages and doc.page_count > 0:
            blank_indices = [i for i in range(doc.page_count) if _is_page_blank(doc[i])]
            if blank_indices:
                kept_first = False
                if len(blank_indices) >= doc.page_count:
                    blank_indices = blank_indices[1:]
                    kept_first = True
                for idx in reversed(blank_indices):
                    doc.delete_page(idx)
                    removed_blank_pages.append(idx + 1)
                removed_blank_pages.sort()
                if removed_blank_pages:
                    note = "（全文均空白，已保留第 1 页防损坏）" if kept_first else ""
                    actions_applied.append(
                        {
                            "code": "PDF002",
                            "action": "纯空白页剔除",
                            "detail": f"已移除 {len(removed_blank_pages)} 个空白页：第 {', '.join(str(p) for p in removed_blank_pages)} 页{note}",
                        }
                    )

        # b. PDF007 缺失元数据补全（优先显式参数；缺省 title 由保留后的首页启发式提取）
        cur_meta = dict(doc.metadata or {})
        inferred_title = ""
        if doc.page_count > 0:
            need_title = force_meta or not str(cur_meta.get("title") or "").strip()
            if need_title and not (title and str(title).strip()):
                inferred_title = _extract_heuristic_title(doc[0])

        meta_updates: dict[str, str] = {}
        desired: dict[str, str | None] = {
            "title": (title.strip() if title and str(title).strip() else inferred_title) or None,
            "author": author.strip() if author and str(author).strip() else None,
            "subject": subject.strip() if subject and str(subject).strip() else None,
            "keywords": keywords.strip() if keywords and str(keywords).strip() else None,
            "creator": creator.strip() if creator and str(creator).strip() else None,
        }
        for key, val in desired.items():
            if not val:
                continue
            existing = str(cur_meta.get(key) or "").strip()
            if force_meta or not existing:
                if existing != val:
                    cur_meta[key] = val
                    meta_updates[key] = val
        if meta_updates:
            doc.set_metadata(cur_meta)
            desc = ", ".join(f"{k}={v[:40]}" for k, v in meta_updates.items())
            actions_applied.append(
                {
                    "code": "PDF007",
                    "action": "出版元数据补全",
                    "detail": f"已写入元数据：{desc}",
                }
            )

        # c. PDF006 异形尺寸页归一化（等比居中嵌入，保留矢量与文本层）
        target_doc = doc
        if normalize_size and doc.page_count > 1:
            size_rows: list[tuple[int, float, float, float, float, tuple[float, float]]] = []
            for idx in range(doc.page_count):
                r = doc[idx].rect
                w_pt, h_pt = float(r.width), float(r.height)
                w_mm, h_mm = _round_half_mm(w_pt), _round_half_mm(h_pt)
                canon = (min(w_mm, h_mm), max(w_mm, h_mm))
                size_rows.append((idx, w_pt, h_pt, w_mm, h_mm, canon))
            canon_counter = Counter(row[5] for row in size_rows)
            primary_canon, _ = canon_counter.most_common(1)[0]
            matching_pts = [(row[1], row[2]) for row in size_rows if row[5] == primary_canon]
            short_pt, long_pt = Counter(
                (min(w, h), max(w, h)) for w, h in matching_pts
            ).most_common(1)[0][0]

            odd_indices = [
                row[0]
                for row in size_rows
                if abs(row[5][0] - primary_canon[0]) > 2.0 or abs(row[5][1] - primary_canon[1]) > 2.0
            ]
            if odd_indices:
                odd_set = set(odd_indices)
                normalized_doc = pymupdf.open()
                normalized_doc.set_metadata(dict(doc.metadata or {}))
                for idx, w_pt, h_pt, _w_mm, _h_mm, _canon in size_rows:
                    if idx in odd_set:
                        is_landscape = w_pt > h_pt
                        dst_w = long_pt if is_landscape else short_pt
                        dst_h = short_pt if is_landscape else long_pt
                        new_page = normalized_doc.new_page(width=dst_w, height=dst_h)
                        new_page.show_pdf_page(
                            pymupdf.Rect(0, 0, dst_w, dst_h),
                            doc,
                            idx,
                            keep_proportion=True,
                        )
                    else:
                        normalized_doc.insert_pdf(doc, from_page=idx, to_page=idx)
                target_doc = normalized_doc
                actions_applied.append(
                    {
                        "code": "PDF006",
                        "action": "异形尺寸页归一化",
                        "detail": (
                            f"已将 {len(odd_indices)} 个异形页等比居中嵌入主尺寸 "
                            f"{primary_canon[0]:g}×{primary_canon[1]:g} mm（保留矢量与文本层）"
                        ),
                    }
                )

        dst.parent.mkdir(parents=True, exist_ok=True)
        target_doc.save(str(dst), deflate=True, garbage=3)
    finally:
        if normalized_doc is not None:
            normalized_doc.close()
        doc.close()

    after_audit = audit_publication_pdf(dst, min_dpi=min_dpi, margin_mm=margin_mm)
    score_delta = int(after_audit["score"]) - int(before_audit["score"])
    errors_fixed = max(0, int(before_audit["error_count"]) - int(after_audit["error_count"]))
    warnings_fixed = max(0, int(before_audit["warning_count"]) - int(after_audit["warning_count"]))
    manual_items = _build_manual_items(
        after_audit,
        normalize_size=normalize_size,
        margin_mm=margin_mm,
    )

    result: dict[str, Any] = {
        "ok": bool(after_audit["ok"]),
        "source_pdf": str(src),
        "output_pdf": str(dst),
        "before": before_audit,
        "after": after_audit,
        "score_delta": score_delta,
        "errors_fixed": errors_fixed,
        "warnings_fixed": warnings_fixed,
        "actions_applied": actions_applied,
        "manual_items": manual_items,
        "report_html": None,
        "sarif_out": None,
    }

    if report_html is not None:
        out_html = Path(report_html)
        out_html.parent.mkdir(parents=True, exist_ok=True)
        out_html.write_text(
            _render_compare_report_html(result, palette_name=palette_name),
            encoding="utf-8",
        )
        result["report_html"] = str(out_html)

    if sarif_out is not None:
        norm_findings = [
            normalize_finding(item, source="yf-design.pub_fixer", default_file=str(dst))
            for item in (after_audit.get("findings") or [])
        ]
        saved_sarif = write_sarif_log(
            sarif_out,
            norm_findings,
            tool_name="yf-design-pub-fixer",
        )
        result["sarif_out"] = str(saved_sarif)

    return result
