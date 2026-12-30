"""学术/出版级 PDF 7 维深度预检引擎与浅/深双模式离线 HTML 体检报告。

仅依赖 Python 标准库、PyMuPDF（通过 `_common.import_pymupdf()` 懒加载）
以及仓库既有 `_ui_kit._core` 双模式 OKLCH 主题基础设施。
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import html
import math
from pathlib import Path
from typing import Any

from _common import import_pymupdf
from _diagnostics import normalize_finding, write_sarif_log

_PT_TO_MM = 25.4 / 72.0

_BASE14_FONTS: frozenset[str] = frozenset(
    {
        "courier",
        "courier-bold",
        "courier-oblique",
        "courier-boldoblique",
        "helvetica",
        "helvetica-bold",
        "helvetica-oblique",
        "helvetica-boldoblique",
        "times-roman",
        "times-bold",
        "times-italic",
        "times-bolditalic",
        "symbol",
        "zapfdingbats",
    }
)

_DIMENSION_DEFS: tuple[tuple[str, str, str], ...] = (
    ("PDF001", "文件结构完整性", "error"),
    ("PDF002", "纯白/近空白页检出", "error"),
    ("PDF003", "位图有效分辨率 (DPI)", "error"),
    ("PDF004", "字体嵌入完整度", "warning"),
    ("PDF005", "文本层可提取性", "warning"),
    ("PDF006", "页面物理尺寸一致性", "warning"),
    ("PDF007", "出版元数据与页边距安全区", "warning"),
)


def _round_half_mm(pt_val: float) -> float:
    return round(float(pt_val) * _PT_TO_MM * 2.0) / 2.0


def _normalize_font_name(raw_name: str) -> str:
    name = str(raw_name or "").strip()
    if "+" in name and len(name.split("+", 1)[0]) == 6 and name.split("+", 1)[0].isalpha():
        return name.split("+", 1)[1]
    return name


def _is_base14_font(raw_name: str) -> bool:
    return _normalize_font_name(raw_name).lower() in _BASE14_FONTS


def _format_pages_brief(pages: list[int], limit: int = 8) -> str:
    ordered = sorted(set(pages))
    if not ordered:
        return "-"
    if len(ordered) <= limit:
        return "、".join(str(p) for p in ordered)
    head = "、".join(str(p) for p in ordered[:limit])
    return f"{head} 等共 {len(ordered)} 页"


def _compute_grade(score: int, error_count: int) -> str:
    if error_count > 0 or score < 60:
        return "F"
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    return "C"


def _build_dimensions_summary(
    findings: list[dict[str, Any]],
    *,
    incomplete: bool,
    page_count: int,
    blank_pages: list[int],
    min_effective_dpi: float | None,
    min_dpi_threshold: float,
    font_count: int,
    embedded_font_ratio_pct: float,
    total_text_chars: int,
    primary_page_size_mm: str | None,
    min_margin_mm: float | None,
    margin_mm_threshold: float,
) -> list[dict[str, Any]]:
    by_code: dict[str, list[dict[str, Any]]] = {code: [] for code, _, _ in _DIMENSION_DEFS}
    for item in findings:
        code = str(item.get("code", ""))
        if code in by_code:
            by_code[code].append(item)

    summaries: list[dict[str, Any]] = []
    for code, name, default_sev in _DIMENSION_DEFS:
        hits = by_code[code]
        if incomplete and code != "PDF001":
            status = "skip"
            summary = "因文件无法解析已跳过"
        elif hits:
            status = "fail" if any(h.get("severity") == "error" for h in hits) else "warn"
            summary = hits[0]["title"] if len(hits) == 1 else f"检出 {len(hits)} 项问题"
        else:
            status = "pass"
            if code == "PDF001":
                summary = f"结构正常，共 {page_count} 页"
            elif code == "PDF002":
                summary = "未检出空白页"
            elif code == "PDF003":
                if min_effective_dpi is None:
                    summary = "未含内嵌位图"
                else:
                    summary = f"最低实测 {min_effective_dpi:.1f} DPI（阈值 ≥ {min_dpi_threshold:g}）"
            elif code == "PDF004":
                summary = (
                    f"共 {font_count} 个字体，嵌入/安全率 {embedded_font_ratio_pct:.1f}%"
                    if font_count > 0
                    else "无外挂字体对象"
                )
            elif code == "PDF005":
                summary = f"文本层正常（总计 {total_text_chars} 字符）"
            elif code == "PDF006":
                summary = f"全部页面尺寸一致（{primary_page_size_mm or '-'}）"
            else:
                margin_txt = f"{min_margin_mm:.1f} mm" if min_margin_mm is not None else "无文本块"
                summary = f"元数据齐全，最小边距 {margin_txt}（阈值 ≥ {margin_mm_threshold:g} mm）"
        summaries.append(
            {
                "code": code,
                "name": name,
                "severity": default_sev,
                "status": status,
                "issue_count": len(hits),
                "summary": summary,
            }
        )
    return summaries


def _render_report_html(result: dict[str, Any]) -> str:
    """生成严格遵循 _ui_kit._core 双模式 OKLCH 令牌体系的离线 HTML 体检报告。"""
    from _ui_kit._core import _THEME_TOGGLE_JS, _resolve_dual_theme, _shared_base_css

    bundle = _resolve_dual_theme(palette_name="warm-editorial")
    base_css = _shared_base_css(bundle)

    page_css = """
.report-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  padding: 28px 0 20px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}
.report-title-wrap { min-width: 0; flex: 1 1 240px; }
.report-title {
  font-size: var(--text-fluid-3xl);
  margin: 4px 0 8px;
  line-height: 1.15;
}
.report-meta {
  font-size: 0.9375rem;
  color: var(--fg-sec);
  margin: 0;
  overflow-wrap: anywhere;
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 12px;
  margin-bottom: 28px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  min-width: 0;
  box-shadow: var(--elevation-sm);
}
.kpi-label {
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
  margin-bottom: 6px;
}
.kpi-value {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 1.375rem;
  font-weight: 700;
  color: var(--fg);
  line-height: 1.2;
}
.kpi-sub {
  font-size: 0.8125rem;
  color: var(--fg-muted);
  margin-top: 4px;
}
.section-block {
  margin-bottom: 32px;
}
.section-heading {
  font-size: var(--text-fluid-xl);
  margin: 0 0 12px;
  color: var(--fg);
}
.finding-list {
  display: grid;
  gap: 12px;
}
.finding-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px;
  min-width: 0;
}
.finding-card.is-error { border-left: 4px solid var(--fail-fg); }
.finding-card.is-warning { border-left: 4px solid var(--warn-fg); }
.finding-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 8px;
}
.finding-title {
  font-weight: 700;
  color: var(--fg);
  font-size: 1rem;
}
.finding-detail {
  margin: 0 0 6px;
  color: var(--fg-sec);
  font-size: 0.9375rem;
}
.finding-fix {
  margin: 0;
  color: var(--fg-muted);
  font-size: 0.875rem;
}
.empty-state {
  background: var(--pass-bg);
  color: var(--pass-fg);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  font-weight: 600;
}
.status-pill-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
"""

    pdf_name = Path(str(result["pdf_path"])).name
    esc_pdf_name = html.escape(pdf_name)
    esc_pdf_path = html.escape(str(result["pdf_path"]))
    now_str = html.escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    metrics = result.get("metrics", {})
    score = int(result.get("score", 0))
    grade = html.escape(str(result.get("grade", "F")))
    error_count = int(result.get("error_count", 0))
    warning_count = int(result.get("warning_count", 0))
    page_count = int(result.get("page_count", 0))
    font_ratio = float(metrics.get("embedded_font_ratio_pct", 100.0))
    min_dpi_val = metrics.get("min_effective_dpi")
    min_dpi_display = f"{float(min_dpi_val):.1f}" if min_dpi_val is not None else "无位图"
    min_dpi_sub = f"阈值 ≥ {float(metrics.get('min_dpi_threshold', 150.0)):g}"

    if result.get("ok"):
        verdict_badge = '<span class="badge badge-pass">预检通过</span>'
    else:
        verdict_badge = '<span class="badge badge-fail">存在阻断错误</span>'

    if grade == "A":
        grade_badge = '<span class="badge badge-pass">A 级</span>'
    elif grade == "B":
        grade_badge = '<span class="badge badge-info">B 级</span>'
    elif grade == "C":
        grade_badge = '<span class="badge badge-warn">C 级</span>'
    else:
        grade_badge = '<span class="badge badge-fail">F 级</span>'

    dim_rows: list[str] = []
    for dim in metrics.get("dimensions", []):
        st = dim.get("status", "pass")
        if st == "pass":
            st_html = '<span class="badge badge-pass">通过</span>'
        elif st == "warn":
            st_html = '<span class="badge badge-warn">告警</span>'
        elif st == "fail":
            st_html = '<span class="badge badge-fail">错误</span>'
        else:
            st_html = '<span class="badge badge-neutral">跳过</span>'
        dim_rows.append(
            "<tr>"
            f'<td class="cell-nowrap"><code>{html.escape(str(dim["code"]))}</code></td>'
            f"<td>{html.escape(str(dim['name']))}</td>"
            f'<td class="cell-nowrap">{st_html}</td>'
            f'<td class="num-cell">{int(dim.get("issue_count", 0))}</td>'
            f'<td class="cell-desc">{html.escape(str(dim.get("summary", "")))}</td>'
            "</tr>"
        )

    page_rows: list[str] = []
    for pg in result.get("pages", []):
        p_dpi = pg.get("min_effective_dpi")
        p_dpi_txt = f"{float(p_dpi):.1f}" if p_dpi is not None else "-"
        p_margin = pg.get("min_margin_mm")
        p_margin_txt = f"{float(p_margin):.1f}" if p_margin is not None else "-"
        is_blank = bool(pg.get("is_blank"))
        blank_badge = (
            '<span class="badge badge-fail">空白</span>'
            if is_blank
            else '<span class="badge badge-pass">正常</span>'
        )
        page_rows.append(
            "<tr>"
            f'<td class="num-cell">{int(pg["page"])}</td>'
            f'<td class="cell-nowrap">{html.escape(str(pg["size_mm"]))}</td>'
            f'<td class="num-cell">{int(pg["text_chars"])}</td>'
            f'<td class="num-cell">{int(pg["image_count"])}</td>'
            f'<td class="num-cell">{int(pg["drawing_count"])}</td>'
            f'<td class="num-cell">{html.escape(p_dpi_txt)}</td>'
            f'<td class="num-cell">{html.escape(p_margin_txt)}</td>'
            f'<td class="cell-nowrap">{blank_badge}</td>'
            "</tr>"
        )

    if not page_rows:
        page_rows.append(
            '<tr><td colspan="8" class="cell-desc">未能读取页面明细（文件损坏或总页数为 0）。</td></tr>'
        )

    finding_cards: list[str] = []
    for f in result.get("findings", []):
        sev = str(f.get("severity", "warning"))
        is_err = sev == "error"
        sev_badge = (
            '<span class="badge badge-fail">ERROR</span>'
            if is_err
            else '<span class="badge badge-warn">WARNING</span>'
        )
        cls = "finding-card is-error" if is_err else "finding-card is-warning"
        finding_cards.append(
            f'<article class="{cls}">'
            '<div class="finding-head">'
            f"{sev_badge}"
            f'<span class="badge badge-neutral">{html.escape(str(f.get("code", "")))}</span>'
            f'<span class="finding-title">{html.escape(str(f.get("title", "")))}</span>'
            "</div>"
            f'<p class="finding-detail">{html.escape(str(f.get("detail", "")))}</p>'
            f'<p class="finding-fix">修复建议：{html.escape(str(f.get("fix", "")))}</p>'
            "</article>"
        )

    findings_html = (
        '<div class="finding-list">' + "\n".join(finding_cards) + "</div>"
        if finding_cards
        else '<div class="empty-state">全部 7 维出版质量检查均通过，未检出阻断错误或改进告警。</div>'
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>PDF 出版级预检报告 — {esc_pdf_name}</title>
  <style>
{base_css}
{page_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand-link" href="#top">
        <span class="brand-mark" aria-hidden="true">刊</span>
        <span>PDF 出版级预检报告</span>
      </a>
      <button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">切换深色</button>
    </div>
  </header>

  <main id="top" class="container">
    <section class="report-header">
      <div class="report-title-wrap">
        <span class="eyebrow">7 维出版质量深度体检</span>
        <h1 class="report-title">{esc_pdf_name}</h1>
        <p class="report-meta">文件路径：{esc_pdf_path} · 检测时间：{now_str}</p>
      </div>
      <div class="status-pill-row">
        {verdict_badge}
        {grade_badge}
      </div>
    </section>

    <section class="kpi-grid" aria-label="核心指标概览">
      <div class="kpi-card">
        <div class="kpi-label">总页数</div>
        <div class="kpi-value">{page_count}</div>
        <div class="kpi-sub">主尺寸 {html.escape(str(metrics.get("primary_page_size_mm") or "-"))}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">综合评分</div>
        <div class="kpi-value">{score} / {grade}</div>
        <div class="kpi-sub">100 分起扣</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">阻断错误</div>
        <div class="kpi-value">{error_count}</div>
        <div class="kpi-sub">每条扣 18 分</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">改进告警</div>
        <div class="kpi-value">{warning_count}</div>
        <div class="kpi-sub">每条扣 5 分</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">字体嵌入率</div>
        <div class="kpi-value">{font_ratio:.1f}%</div>
        <div class="kpi-sub">共 {int(metrics.get("font_count", 0))} 个字体</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">最低位图 DPI</div>
        <div class="kpi-value">{html.escape(min_dpi_display)}</div>
        <div class="kpi-sub">{html.escape(min_dpi_sub)}</div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="dim-heading">
      <h2 id="dim-heading" class="section-heading">7 维检查汇总</h2>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>编号</th>
              <th>检查维度</th>
              <th>状态</th>
              <th class="num-cell">问题数</th>
              <th>检测摘要</th>
            </tr>
          </thead>
          <tbody>
            {"".join(dim_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="section-block" aria-labelledby="page-heading">
      <h2 id="page-heading" class="section-heading">逐页体检明细</h2>
      <div class="table-wrap">
        <table class="table-wide">
          <thead>
            <tr>
              <th class="num-cell">页码</th>
              <th>物理尺寸 (mm)</th>
              <th class="num-cell">字符数</th>
              <th class="num-cell">位图数</th>
              <th class="num-cell">矢量绘图</th>
              <th class="num-cell">最低 DPI</th>
              <th class="num-cell">最小边距 (mm)</th>
              <th>状态</th>
            </tr>
          </thead>
          <tbody>
            {"".join(page_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="section-block" aria-labelledby="findings-heading">
      <h2 id="findings-heading" class="section-heading">问题列表与修复建议</h2>
      {findings_html}
    </section>
  </main>

  <footer class="site-footer">
    <div class="container">
      由 yf-design 出版级 PDF 预检引擎生成 · 离线单文件报告，支持浅/深双模式切换与无障碍阅读。
    </div>
  </footer>

  <script>
{_THEME_TOGGLE_JS}
  </script>
</body>
</html>
"""


def audit_publication_pdf(
    pdf_path: Path | str,
    *,
    min_dpi: float = 150.0,
    margin_mm: float = 8.0,
    report_html: Path | str | None = None,
    sarif_out: Path | str | None = None,
    strict: bool = False,
) -> dict[str, Any]:
    """对 PDF 执行 7 维出版质量实测预检，可选导出浅/深双模式离线 HTML 体检报告。"""
    target = Path(pdf_path)
    min_dpi_val = float(min_dpi)
    margin_mm_val = float(margin_mm)
    findings: list[dict[str, Any]] = []
    pages_summary: list[dict[str, Any]] = []

    def _finalize(
        *,
        incomplete: bool,
        page_count: int,
        primary_size_mm: str | None,
        font_count: int,
        embedded_font_ratio_pct: float,
        image_count: int,
        min_effective_dpi: float | None,
        blank_pages: list[int],
        unembedded_fonts: list[dict[str, Any]],
        metadata: dict[str, str],
        total_text_chars: int,
        min_margin_mm: float | None,
    ) -> dict[str, Any]:
        error_count = sum(1 for item in findings if item.get("severity") == "error")
        warning_count = sum(1 for item in findings if item.get("severity") == "warning")
        score = max(0, 100 - 18 * error_count - 5 * warning_count)
        grade = _compute_grade(score, error_count)
        ok = (not incomplete) and (error_count == 0)

        dimensions = _build_dimensions_summary(
            findings,
            incomplete=incomplete,
            page_count=page_count,
            blank_pages=blank_pages,
            min_effective_dpi=min_effective_dpi,
            min_dpi_threshold=min_dpi_val,
            font_count=font_count,
            embedded_font_ratio_pct=embedded_font_ratio_pct,
            total_text_chars=total_text_chars,
            primary_page_size_mm=primary_size_mm,
            min_margin_mm=min_margin_mm,
            margin_mm_threshold=margin_mm_val,
        )

        result: dict[str, Any] = {
            "ok": ok,
            "incomplete": incomplete,
            "pdf_path": str(target),
            "page_count": page_count,
            "score": score,
            "grade": grade,
            "error_count": error_count,
            "warning_count": warning_count,
            "metrics": {
                "primary_page_size_mm": primary_size_mm,
                "font_count": font_count,
                "embedded_font_ratio_pct": embedded_font_ratio_pct,
                "image_count": image_count,
                "min_effective_dpi": min_effective_dpi,
                "blank_pages": blank_pages,
                "unembedded_fonts": unembedded_fonts,
                "metadata": metadata,
                "total_text_chars": total_text_chars,
                "min_margin_mm": min_margin_mm,
                "min_dpi_threshold": min_dpi_val,
                "margin_mm_threshold": margin_mm_val,
                "dimensions": dimensions,
            },
            "pages": pages_summary,
            "findings": findings,
            "report_html": None,
            "sarif_out": None,
        }

        if sarif_out is not None:
            norm_findings = [
                normalize_finding(
                    item,
                    source="yf-design.pub_audit",
                    default_file=str(target),
                )
                for item in findings
            ]
            saved_sarif = write_sarif_log(
                sarif_out,
                norm_findings,
                tool_name="yf-design-pub-audit",
            )
            result["sarif_out"] = str(saved_sarif)
        if report_html is not None:
            out_html = Path(report_html)
            out_html.parent.mkdir(parents=True, exist_ok=True)
            out_html.write_text(_render_report_html(result), encoding="utf-8")
            result["report_html"] = str(out_html)
        return result

    # 维度 1：文件结构完整性（PDF001）
    if not target.is_file():
        findings.append(
            {
                "code": "PDF001",
                "dimension": "文件结构完整性",
                "severity": "error",
                "title": "PDF 文件不存在或不可访问",
                "detail": f"未找到目标文件：{target}",
                "fix": "请检查输入文件路径是否正确并确保文件已生成。",
                "pages": [],
            }
        )
        return _finalize(
            incomplete=True,
            page_count=0,
            primary_size_mm=None,
            font_count=0,
            embedded_font_ratio_pct=0.0,
            image_count=0,
            min_effective_dpi=None,
            blank_pages=[],
            unembedded_fonts=[],
            metadata={},
            total_text_chars=0,
            min_margin_mm=None,
        )

    pymupdf = import_pymupdf()
    try:
        doc = pymupdf.open(str(target))
    except Exception as exc:
        findings.append(
            {
                "code": "PDF001",
                "dimension": "文件结构完整性",
                "severity": "error",
                "title": "PDF 文件无法打开或已损坏",
                "detail": f"PyMuPDF 打开失败：{exc}",
                "fix": "请重新导出 PDF 并确认文件未被截断或加密损坏。",
                "pages": [],
            }
        )
        return _finalize(
            incomplete=True,
            page_count=0,
            primary_size_mm=None,
            font_count=0,
            embedded_font_ratio_pct=0.0,
            image_count=0,
            min_effective_dpi=None,
            blank_pages=[],
            unembedded_fonts=[],
            metadata={},
            total_text_chars=0,
            min_margin_mm=None,
        )

    try:
        page_count = int(doc.page_count)
        if page_count <= 0:
            findings.append(
                {
                    "code": "PDF001",
                    "dimension": "文件结构完整性",
                    "severity": "error",
                    "title": "PDF 总页数为 0",
                    "detail": "文件可打开但没有任何页面。",
                    "fix": "请检查排版渲染源内容并重新导出有效页面。",
                    "pages": [],
                }
            )
            return _finalize(
                incomplete=True,
                page_count=0,
                primary_size_mm=None,
                font_count=0,
                embedded_font_ratio_pct=0.0,
                image_count=0,
                min_effective_dpi=None,
                blank_pages=[],
                unembedded_fonts=[],
                metadata={},
                total_text_chars=0,
                min_margin_mm=None,
            )

        raw_meta = doc.metadata or {}
        metadata = {
            "title": str(raw_meta.get("title") or "").strip(),
            "author": str(raw_meta.get("author") or "").strip(),
            "subject": str(raw_meta.get("subject") or "").strip(),
            "creator": str(raw_meta.get("creator") or "").strip(),
            "producer": str(raw_meta.get("producer") or "").strip(),
        }

        blank_pages: list[int] = []
        total_images = 0
        min_effective_dpi: float | None = None
        total_text_chars = 0
        doc_min_margin_mm: float | None = None

        font_records: dict[str, dict[str, Any]] = {}
        page_sizes_raw: list[tuple[int, float, float, tuple[float, float]]] = []
        scanned_candidates: list[tuple[int, int, int]] = []
        margin_violations: list[tuple[int, float, str]] = []

        for idx in range(page_count):
            page_no = idx + 1
            page = doc[idx]
            rect = page.rect
            page_w_pt = float(rect.width)
            page_h_pt = float(rect.height)
            w_mm = _round_half_mm(page_w_pt)
            h_mm = _round_half_mm(page_h_pt)
            canon_size = (min(w_mm, h_mm), max(w_mm, h_mm))
            page_sizes_raw.append((page_no, w_mm, h_mm, canon_size))

            # 维度 2：空白页检测
            text_str = page.get_text("text").strip()
            text_chars = len(text_str)
            total_text_chars += text_chars
            images_full = page.get_images(full=True)
            img_count_page = len(images_full)
            drawings_count = len(page.get_drawings())
            is_blank = text_chars == 0 and img_count_page == 0 and drawings_count == 0
            if is_blank:
                blank_pages.append(page_no)

            # 维度 3：位图 Effective DPI
            page_min_dpi: float | None = None
            try:
                img_infos = page.get_image_info(xrefs=True)
            except Exception:
                img_infos = []
            for info in img_infos:
                w_px = int(info.get("width") or 0)
                h_px = int(info.get("height") or 0)
                bbox = info.get("bbox")
                if not bbox or len(bbox) != 4:
                    continue
                bbox_w_pt = abs(float(bbox[2]) - float(bbox[0]))
                bbox_h_pt = abs(float(bbox[3]) - float(bbox[1]))
                if w_px <= 0 or h_px <= 0 or bbox_w_pt <= 0.0 or bbox_h_pt <= 0.0:
                    continue
                w_in = bbox_w_pt / 72.0
                h_in = bbox_h_pt / 72.0
                eff_dpi = min(w_px / w_in, h_px / h_in)
                total_images += 1
                if page_min_dpi is None or eff_dpi < page_min_dpi:
                    page_min_dpi = eff_dpi
                if min_effective_dpi is None or eff_dpi < min_effective_dpi:
                    min_effective_dpi = eff_dpi
                if eff_dpi < min_dpi_val:
                    findings.append(
                        {
                            "code": "PDF003",
                            "dimension": "位图有效分辨率 (DPI)",
                            "severity": "error",
                            "title": f"第 {page_no} 页存在低分辨率位图（{eff_dpi:.1f} DPI）",
                            "detail": (
                                f"像素尺寸 {w_px}×{h_px} px，渲染尺寸 {w_in:.2f}×{h_in:.2f} in，"
                                f"实测有效分辨率 {eff_dpi:.1f} DPI，低于阈值 {min_dpi_val:g} DPI。"
                            ),
                            "fix": "请替换为更高分辨率源图或改用 SVG/矢量图形后重新导出。",
                            "pages": [page_no],
                            "xref": int(info.get("xref") or 0),
                            "bbox": [round(float(v), 2) for v in bbox],
                            "width_px": w_px,
                            "height_px": h_px,
                            "effective_dpi": round(eff_dpi, 1),
                            "recommended_min_px": [
                                int(math.ceil(w_in * min_dpi_val)),
                                int(math.ceil(h_in * min_dpi_val)),
                            ],
                        }
                    )

            # 维度 4：字体嵌入（PyMuPDF 未嵌入字体时 ext 返回 "" 或 "n/a"，严禁把 "n/a" 误判为已嵌入）
            for fnt in page.get_fonts(full=True):
                xref = int(fnt[0]) if len(fnt) > 0 and fnt[0] is not None else 0
                ext = str(fnt[1] or "").strip() if len(fnt) > 1 else ""
                ext_low = ext.lower()
                is_embedded_font = ext_low not in ("", "n/a")
                basefont = str(fnt[3] or "").strip() if len(fnt) > 3 else ""
                fname = str(fnt[4] or "").strip() if len(fnt) > 4 else ""
                key = basefont or fname or f"xref:{xref}"
                rec = font_records.setdefault(
                    key,
                    {
                        "name": key,
                        "ext": ext if is_embedded_font else "",
                        "xref": xref,
                        "embedded": False,
                        "is_base14": _is_base14_font(basefont or fname),
                        "pages": set(),
                    },
                )
                rec["pages"].add(page_no)
                if is_embedded_font:
                    rec["ext"] = ext
                    rec["embedded"] = True

            # 维度 5：扫描件/无文本层候选
            if img_count_page > 0 and text_chars < 10:
                scanned_candidates.append((page_no, img_count_page, text_chars))

            # 维度 7：页边距安全区检查
            page_min_margin_mm: float | None = None
            worst_edge = ""
            try:
                blocks = page.get_text("blocks")
            except Exception:
                blocks = []
            for blk in blocks:
                if len(blk) < 7 or int(blk[6]) != 0:
                    continue
                if not str(blk[4] or "").strip():
                    continue
                x0, y0, x1, y1 = float(blk[0]), float(blk[1]), float(blk[2]), float(blk[3])
                edges = (
                    ("左", x0 * _PT_TO_MM),
                    ("上", y0 * _PT_TO_MM),
                    ("右", (page_w_pt - x1) * _PT_TO_MM),
                    ("下", (page_h_pt - y1) * _PT_TO_MM),
                )
                edge_name, d_mm = min(edges, key=lambda pair: pair[1])
                if page_min_margin_mm is None or d_mm < page_min_margin_mm:
                    page_min_margin_mm = d_mm
                    worst_edge = edge_name
            if page_min_margin_mm is not None:
                if doc_min_margin_mm is None or page_min_margin_mm < doc_min_margin_mm:
                    doc_min_margin_mm = page_min_margin_mm
                if page_min_margin_mm < margin_mm_val:
                    margin_violations.append((page_no, page_min_margin_mm, worst_edge))

            pages_summary.append(
                {
                    "page": page_no,
                    "size_mm": f"{w_mm:g}×{h_mm:g}",
                    "text_chars": text_chars,
                    "image_count": img_count_page,
                    "drawing_count": drawings_count,
                    "min_effective_dpi": round(page_min_dpi, 1) if page_min_dpi is not None else None,
                    "min_margin_mm": round(page_min_margin_mm, 1) if page_min_margin_mm is not None else None,
                    "is_blank": is_blank,
                }
            )

        # 汇总维度 2：空白页
        if blank_pages:
            findings.append(
                {
                    "code": "PDF002",
                    "dimension": "纯白/近空白页检出",
                    "severity": "error",
                    "title": f"检出 {len(blank_pages)} 个纯空白页",
                    "detail": f"以下页面无文字、无位图、无矢量绘图：第 {_format_pages_brief(blank_pages)} 页。",
                    "fix": "请检查分节符、强制分页或溢出样式，移除多余空白页。",
                    "pages": list(blank_pages),
                }
            )

        # 汇总维度 4：字体嵌入
        font_count = len(font_records)
        unembedded_fonts: list[dict[str, Any]] = []
        embedded_safe_count = 0
        for rec in font_records.values():
            if rec["embedded"] or rec["is_base14"]:
                embedded_safe_count += 1
            else:
                unembedded_fonts.append(
                    {
                        "name": rec["name"],
                        "pages": sorted(rec["pages"]),
                    }
                )
        embedded_font_ratio_pct = (
            100.0 if font_count == 0 else round(embedded_safe_count / font_count * 100.0, 1)
        )
        if unembedded_fonts:
            names_preview = "、".join(
                f"{item['name']}（第 {_format_pages_brief(item['pages'], limit=4)} 页）"
                for item in unembedded_fonts[:6]
            )
            affected_pages = sorted({p for item in unembedded_fonts for p in item["pages"]})
            findings.append(
                {
                    "code": "PDF004",
                    "dimension": "字体嵌入完整度",
                    "severity": "warning",
                    "title": f"检出 {len(unembedded_fonts)} 个未嵌入非标准字体",
                    "detail": f"跨设备印刷/打开可能发生字体替换：{names_preview}。",
                    "fix": "导出 PDF 时开启“嵌入全部字体”（PDF/A 或印刷标准预设）。",
                    "pages": affected_pages,
                }
            )

        # 汇总维度 5：文本层可提取性
        flagged_scanned: list[int] = []
        for page_no, _img_n, txt_n in scanned_candidates:
            # 跳过多页文档中有正文支撑的单张纯封面插图页
            if page_no == 1 and page_count > 1 and total_text_chars >= 20:
                continue
            flagged_scanned.append(page_no)
        if flagged_scanned:
            findings.append(
                {
                    "code": "PDF005",
                    "dimension": "文本层可提取性",
                    "severity": "warning",
                    "title": f"第 {_format_pages_brief(flagged_scanned)} 页疑似扫描件或缺少文本层",
                    "detail": (
                        f"这些页面包含位图但可提取文本不足 10 字符（整份文档总字符数 {total_text_chars}），"
                        "会影响全文检索与无障碍朗读。"
                    ),
                    "fix": "请对扫描件执行 OCR 识别生成可检索文本层，或改由原生排版引擎导出。",
                    "pages": flagged_scanned,
                }
            )

        # 汇总维度 6：页面物理尺寸一致性
        canon_counter = Counter(item[3] for item in page_sizes_raw)
        primary_canon, _ = canon_counter.most_common(1)[0]
        primary_size_mm = f"{primary_canon[0]:g}×{primary_canon[1]:g} mm"
        odd_pages: list[tuple[int, float, float]] = []
        for page_no, w_mm, h_mm, canon in page_sizes_raw:
            if abs(canon[0] - primary_canon[0]) > 2.0 or abs(canon[1] - primary_canon[1]) > 2.0:
                odd_pages.append((page_no, w_mm, h_mm))
        if odd_pages:
            odd_desc = "、".join(f"第 {p} 页 ({w:g}×{h:g} mm)" for p, w, h in odd_pages[:6])
            findings.append(
                {
                    "code": "PDF006",
                    "dimension": "页面物理尺寸一致性",
                    "severity": "warning",
                    "title": f"检出 {len(odd_pages)} 个异形尺寸页面",
                    "detail": f"主尺寸为 {primary_size_mm}，但以下页面差异超过 2.0 mm：{odd_desc}。",
                    "fix": "统一各节页面纸张规格（允许 90° 横竖翻转，但不建议混排不同开本）。",
                    "pages": [p for p, _, _ in odd_pages],
                }
            )

        # 汇总维度 7：元数据与页边距安全区
        missing_meta = [k for k in ("title", "author") if not metadata.get(k)]
        if missing_meta:
            findings.append(
                {
                    "code": "PDF007",
                    "dimension": "出版元数据与页边距安全区",
                    "severity": "warning",
                    "title": f"出版元数据缺失：{', '.join(missing_meta)}",
                    "detail": "doc.metadata 中缺少 title 或 author 字段，影响档案检索与出版编目。",
                    "fix": "导出时补齐文档标题（title）与作者（author）元数据。",
                    "pages": [],
                }
            )
        if margin_violations:
            v_pages = [p for p, _, _ in margin_violations]
            worst_p, worst_d, worst_e = min(margin_violations, key=lambda x: x[1])
            findings.append(
                {
                    "code": "PDF007",
                    "dimension": "出版元数据与页边距安全区",
                    "severity": "warning",
                    "title": f"检出 {len(margin_violations)} 页文本块低于安全边距（最小 {worst_d:.1f} mm）",
                    "detail": (
                        f"第 {_format_pages_brief(v_pages)} 页存在距离物理裁切边不足 {margin_mm_val:g} mm 的文本块"
                        f"（最窄处：第 {worst_p} 页{worst_e}边 {worst_d:.1f} mm；若为页眉/页脚可忽略）。"
                    ),
                    "fix": f"将正文内容区边距调整至 ≥ {margin_mm_val:g} mm，避免装订裁切溢边。",
                    "pages": v_pages,
                }
            )

        return _finalize(
            incomplete=False,
            page_count=page_count,
            primary_size_mm=primary_size_mm,
            font_count=font_count,
            embedded_font_ratio_pct=embedded_font_ratio_pct,
            image_count=total_images,
            min_effective_dpi=round(min_effective_dpi, 1) if min_effective_dpi is not None else None,
            blank_pages=blank_pages,
            unembedded_fonts=unembedded_fonts,
            metadata=metadata,
            total_text_chars=total_text_chars,
            min_margin_mm=round(doc_min_margin_mm, 1) if doc_min_margin_mm is not None else None,
        )
    finally:
        doc.close()
