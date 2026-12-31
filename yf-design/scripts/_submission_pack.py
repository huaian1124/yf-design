"""yf-design v5.44.0 统一学术投稿就绪度门禁与打包器（纯标准库编排既有引擎，零新增依赖）。

覆盖 9 大顶刊/顶会（nature, science, cell, nejm, lancet, cvpr, neurips, iclr, acl），
编排 6 个真实维度：
- D1 稿件出版质量/形式审查（audit_publication_pdf / thesis_audit.audit_docx）
- D2 页数与字数上限校验（SUB001）
- D3 双盲投稿脱敏审计（thesis_audit.audit_double_blind，SUB002）
- D4 配图物理规范预检（_figure_audit.preflight_journal_figure，SUB003）
- D5 Source Data / 图形摘要 / 引文交叉核对（gbt7714.cross_check_citations，SUB004 / SUB005）
- D6 洁净投稿包（package/）组装、SHA-256 清单与可选 ZIP 归档

输出：
- submission_readiness.json
- submission_readiness.html（离线浅/深双模式 OKLCH 投稿就绪度证书，兼容 ui_audit 0 错误）
- 可选 SARIF 2.1.0（_diagnostics.write_sarif_log）
"""
from __future__ import annotations

from datetime import datetime
import hashlib
import html
from pathlib import Path
import json
import re
import shutil
import sys
from typing import Any
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import import_pymupdf
import _diagnostics
import _figure_audit
from _pdf_builder import pub_audit
import gbt7714
import thesis_audit

# 9 大顶刊/顶会投稿硬规则表
VENUE_SUBMISSION_RULES: dict[str, dict[str, Any]] = {
    "nature": {
        "label": "Nature",
        "journal_preflight_key": "nature",
        "double_blind": False,
        "max_pages": 5,
        "max_words": 4500,
        "require_source_data": True,
        "require_graphical_abstract": False,
        "require_cover_letter": True,
    },
    "science": {
        "label": "Science",
        "journal_preflight_key": "science",
        "double_blind": False,
        "max_pages": 5,
        "max_words": 4500,
        "require_source_data": True,
        "require_graphical_abstract": False,
        "require_cover_letter": True,
    },
    "cell": {
        "label": "Cell",
        "journal_preflight_key": "cell",
        "double_blind": False,
        "max_pages": 12,
        "max_words": 7000,
        "require_source_data": True,
        "require_graphical_abstract": True,
        "require_cover_letter": True,
    },
    "nejm": {
        "label": "NEJM",
        "journal_preflight_key": "nejm",
        "double_blind": False,
        "max_pages": 10,
        "max_words": 3000,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": True,
    },
    "lancet": {
        "label": "The Lancet",
        "journal_preflight_key": "lancet",
        "double_blind": False,
        "max_pages": 10,
        "max_words": 3500,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": True,
    },
    "cvpr": {
        "label": "CVPR",
        "journal_preflight_key": "cvpr",
        "double_blind": True,
        "max_pages": 8,
        "max_words": None,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": False,
    },
    "neurips": {
        "label": "NeurIPS",
        "journal_preflight_key": "neurips",
        "double_blind": True,
        "max_pages": 9,
        "max_words": None,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": False,
    },
    "iclr": {
        "label": "ICLR",
        "journal_preflight_key": "neurips",
        "double_blind": True,
        "max_pages": 10,
        "max_words": None,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": False,
    },
    "acl": {
        "label": "ACL",
        "journal_preflight_key": "cvpr",
        "double_blind": True,
        "max_pages": 8,
        "max_words": None,
        "require_source_data": False,
        "require_graphical_abstract": False,
        "require_cover_letter": False,
    },
}

_SUPPORTED_FIGURE_EXTS = frozenset({".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"})


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _estimate_word_count_pdf(pdf_path: Path) -> int:
    """估算 PDF 正文英文词数 + 中文字符数（供 max_words 校验）。"""
    try:
        pymupdf = import_pymupdf()
        with pymupdf.open(str(pdf_path)) as doc:
            text = "\n".join(page.get_text("text") or "" for page in doc)
    except Exception:
        return 0
    en_words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text))
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return en_words + cjk_chars


def _estimate_word_count_docx(docx_path: Path) -> int:
    """估算 DOCX 正文词数。"""
    try:
        import docx

        doc = docx.Document(str(docx_path))
        chunks = [p.text or "" for p in doc.paragraphs]
        for tbl in doc.tables:
            for row in tbl.rows:
                chunks.extend(c.text or "" for c in row.cells)
        text = "\n".join(chunks)
    except Exception:
        return 0
    en_words = len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-]*", text))
    cjk_chars = len(re.findall(r"[\u4e00-\u9fff]", text))
    return en_words + cjk_chars


def _add_finding(
    findings: list[dict[str, Any]],
    *,
    code: str,
    severity: str,
    dimension: str,
    file: str,
    title: str,
    detail: str,
    fix: str = "",
) -> None:
    findings.append(
        _diagnostics.normalize_finding(
            {
                "code": code,
                "severity": severity,
                "source": f"yf-design.submission_pack.{dimension}",
                "file": file,
                "title": title,
                "detail": detail,
                "fix": fix,
            },
            source=f"yf-design.submission_pack.{dimension}",
            default_file=file,
        )
    )


def _normalize_venue(venue: str) -> tuple[str, dict[str, Any]]:
    key = str(venue or "").strip().lower()
    if key not in VENUE_SUBMISSION_RULES:
        choices = ", ".join(sorted(VENUE_SUBMISSION_RULES))
        raise ValueError(f"未知投稿目标期刊/会议 {venue!r}，可选：{choices}")
    return key, VENUE_SUBMISSION_RULES[key]


def _copy_into(src: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    target = dst_dir / src.name
    if target.exists():
        stem, suffix = src.stem, src.suffix
        idx = 2
        while (dst_dir / f"{stem}_{idx}{suffix}").exists():
            idx += 1
        target = dst_dir / f"{stem}_{idx}{suffix}"
    shutil.copy2(src, target)
    return target


def _render_certificate_html(result: dict[str, Any]) -> str:
    """渲染严格遵循 _ui_kit._core 双模式 OKLCH 令牌体系的离线投稿就绪度证书。"""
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
.report-title { font-size: var(--text-fluid-2xl); margin: 4px 0 8px; color: var(--fg); line-height: 1.25; }
.report-meta { margin: 0; color: var(--fg-muted); font-size: 0.875rem; }
.status-pill-row { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
  margin-bottom: 28px;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 16px;
  min-width: 0;
}
.kpi-label { font-size: 0.8125rem; font-weight: 600; color: var(--fg-sec); margin-bottom: 6px; }
.kpi-value {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 1.375rem;
  font-weight: 700;
  color: var(--fg);
  line-height: 1.2;
}
.kpi-sub { font-size: 0.8125rem; color: var(--fg-muted); margin-top: 4px; }
.section-block { margin-bottom: 28px; }
.section-heading { font-size: var(--text-fluid-xl); margin: 0 0 12px; color: var(--fg); }
.finding-list { display: grid; gap: 12px; }
.finding-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  min-width: 0;
}
.finding-card.is-error { border-left: 4px solid var(--fail-fg); }
.finding-card.is-warning { border-left: 4px solid var(--warn-fg); }
.finding-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 6px; }
.finding-title { font-weight: 700; color: var(--fg); font-size: 0.95rem; }
.finding-detail { margin: 0 0 4px; color: var(--fg-sec); font-size: 0.9rem; }
.finding-fix { margin: 0; color: var(--fg-muted); font-size: 0.85rem; }
.empty-state {
  background: var(--pass-bg);
  color: var(--pass-fg);
  border-radius: var(--radius-md);
  padding: 16px 18px;
  font-weight: 600;
}
.mono-cell { font-family: var(--font-mono); font-size: 0.8125rem; word-break: break-all; }
"""

    verdict = str(result.get("verdict", "BLOCKED"))
    if verdict == "READY":
        verdict_badge = '<span class="badge badge-pass">READY</span>'
    elif verdict == "NEEDS_REVISION":
        verdict_badge = '<span class="badge badge-warn">NEEDS_REVISION</span>'
    else:
        verdict_badge = '<span class="badge badge-fail">BLOCKED</span>'

    venue_label = html.escape(str(result.get("venue_label", result.get("venue", ""))))
    ms_name = html.escape(Path(str(result.get("manuscript", ""))).name)
    now_str = html.escape(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    err_cnt = int(result.get("error_count", 0))
    warn_cnt = int(result.get("warning_count", 0))
    page_cnt = result.get("page_count")
    word_cnt = result.get("word_count")
    manifest = result.get("manifest") or []

    dim_rows: list[str] = []
    for dim in result.get("dimensions", []):
        st = dim.get("status", "pass")
        if st == "pass":
            st_html = '<span class="badge badge-pass">PASS</span>'
        elif st == "warn":
            st_html = '<span class="badge badge-warn">WARN</span>'
        elif st == "fail":
            st_html = '<span class="badge badge-fail">FAIL</span>'
        else:
            st_html = '<span class="badge badge-neutral">SKIP</span>'
        dim_rows.append(
            "<tr>"
            f'<td class="cell-nowrap"><code>{html.escape(str(dim["code"]))}</code></td>'
            f"<td>{html.escape(str(dim['name']))}</td>"
            f'<td class="cell-nowrap">{st_html}</td>'
            f'<td class="num-cell">{int(dim.get("issue_count", 0))}</td>'
            f'<td class="cell-desc">{html.escape(str(dim.get("summary", "")))}</td>'
            "</tr>"
        )

    manifest_rows: list[str] = []
    for item in manifest:
        manifest_rows.append(
            "<tr>"
            f'<td class="mono-cell">{html.escape(str(item.get("path", "")))}</td>'
            f'<td class="num-cell">{int(item.get("bytes", 0))}</td>'
            f'<td class="mono-cell">{html.escape(str(item.get("sha256", "")))}</td>'
            "</tr>"
        )

    finding_cards: list[str] = []
    for f in result.get("findings", []):
        sev = str(f.get("severity", "info"))
        is_err = sev == "error"
        sev_badge = (
            '<span class="badge badge-fail">ERROR</span>'
            if is_err
            else (
                '<span class="badge badge-warn">WARNING</span>'
                if sev == "warning"
                else '<span class="badge badge-info">INFO</span>'
            )
        )
        cls = "finding-card is-error" if is_err else "finding-card is-warning"
        fix_txt = str(f.get("fix", "") or "").strip()
        fix_html = f'<p class="finding-fix">修复建议：{html.escape(fix_txt)}</p>' if fix_txt else ""
        finding_cards.append(
            f'<article class="{cls}">'
            '<div class="finding-head">'
            f"{sev_badge}"
            f'<span class="badge badge-neutral">{html.escape(str(f.get("code", "")))}</span>'
            f'<span class="finding-title">{html.escape(str(f.get("title") or f.get("message", "")))}</span>'
            "</div>"
            f'<p class="finding-detail">{html.escape(str(f.get("detail") or f.get("message", "")))}</p>'
            f"{fix_html}"
            "</article>"
        )

    findings_html = (
        '<div class="finding-list">' + "\n".join(finding_cards) + "</div>"
        if finding_cards
        else '<div class="empty-state">全部 6 维投稿就绪度检查均通过，可直接提交审稿系统。</div>'
    )

    page_display = str(page_cnt) if page_cnt is not None else "-"
    word_display = str(word_cnt) if word_cnt is not None else "-"
    zip_name = html.escape(Path(str(result["zip_path"])).name) if result.get("zip_path") else "未生成"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>投稿就绪度证书 — {venue_label} / {ms_name}</title>
  <style>
{base_css}
{page_css}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand-link" href="#top">
        <span class="brand-mark" aria-hidden="true">投</span>
        <span>学术投稿就绪度证书</span>
      </a>
      <button id="yfThemeToggle" class="btn" type="button" aria-pressed="false">切换深色</button>
    </div>
  </header>

  <main id="top" class="container">
    <section class="report-header">
      <div class="report-title-wrap">
        <span class="eyebrow">Submission Readiness Gate · {venue_label}</span>
        <h1 class="report-title">{ms_name}</h1>
        <p class="report-meta">目标期刊/会议：{venue_label} · 检测时间：{now_str} · 归档包：{zip_name}</p>
      </div>
      <div class="status-pill-row">
        {verdict_badge}
      </div>
    </section>

    <section class="kpi-grid" aria-label="核心指标概览">
      <div class="kpi-card">
        <div class="kpi-label">阻断错误</div>
        <div class="kpi-value">{err_cnt}</div>
        <div class="kpi-sub">须清零后提交</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">改进告警</div>
        <div class="kpi-value">{warn_cnt}</div>
        <div class="kpi-sub">建议逐项复核</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">页数</div>
        <div class="kpi-value">{html.escape(page_display)}</div>
        <div class="kpi-sub">上限 {html.escape(str(result.get("rules", {}).get("max_pages") or "无"))}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">估算词数</div>
        <div class="kpi-value">{html.escape(word_display)}</div>
        <div class="kpi-sub">上限 {html.escape(str(result.get("rules", {}).get("max_words") or "无"))}</div>
      </div>
      <div class="kpi-card">
        <div class="kpi-label">打包文件数</div>
        <div class="kpi-value">{len(manifest)}</div>
        <div class="kpi-sub">SHA-256 已校验</div>
      </div>
    </section>

    <section class="section-block" aria-labelledby="dim-heading">
      <h2 id="dim-heading" class="section-heading">6 维就绪度汇总</h2>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>维度</th>
              <th>名称</th>
              <th>状态</th>
              <th class="num-cell">问题数</th>
              <th>摘要</th>
            </tr>
          </thead>
          <tbody>
            {"".join(dim_rows)}
          </tbody>
        </table>
      </div>
    </section>

    <section class="section-block" aria-labelledby="findings-heading">
      <h2 id="findings-heading" class="section-heading">问题明细与修复建议</h2>
      {findings_html}
    </section>

    <section class="section-block" aria-labelledby="manifest-heading">
      <h2 id="manifest-heading" class="section-heading">投稿包 SHA-256 清单</h2>
      <div class="table-wrap">
        <table class="table-wide">
          <thead>
            <tr>
              <th>相对路径</th>
              <th class="num-cell">字节数</th>
              <th>SHA-256</th>
            </tr>
          </thead>
          <tbody>
            {"".join(manifest_rows) if manifest_rows else '<tr><td colspan="3">无打包文件</td></tr>'}
          </tbody>
        </table>
      </div>
    </section>
  </main>

  <footer class="site-footer">
    <div class="container">
      由 yf-design v5.44.0 学术投稿就绪度门禁与打包器生成 · 离线单文件报告，支持浅/深双模式切换。
    </div>
  </footer>

  <script>
{_THEME_TOGGLE_JS}
  </script>
</body>
</html>
"""


def build_submission_pack(
    *,
    venue: str,
    manuscript: Path | str,
    out_dir: Path | str,
    figures: list[Path | str] | None = None,
    source_data: Path | str | None = None,
    graphical_abstract: Path | str | None = None,
    bib_path: Path | str | None = None,
    manuscript_tex: Path | str | None = None,
    rebuttal_pdf: Path | str | None = None,
    sensitive_terms: list[str] | None = None,
    strict: bool = False,
    create_zip: bool = True,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """执行 6 维学术投稿就绪度门禁并生成洁净投稿包、SHA-256 清单与双模式 HTML 证书。"""
    vkey, rules = _normalize_venue(venue)
    ms_path = Path(manuscript).resolve()
    if not ms_path.is_file():
        raise FileNotFoundError(f"主稿文件不存在：{ms_path}")

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    ext = ms_path.suffix.lower()

    findings: list[dict[str, Any]] = []
    dimensions: list[dict[str, Any]] = []
    page_count: int | None = None
    word_count: int | None = None

    # D1: 稿件出版质量 / 形式审查
    d1_start = len(findings)
    d1_summary = ""
    if ext == ".pdf":
        d1_res = pub_audit.audit_publication_pdf(ms_path, min_dpi=150.0, margin_mm=8.0)
        page_count = int(d1_res.get("page_count", 0))
        word_count = _estimate_word_count_pdf(ms_path)
        for raw in d1_res.get("findings", []):
            findings.append(
                _diagnostics.normalize_finding(
                    raw,
                    source="yf-design.pub_audit",
                    default_file=str(ms_path),
                )
            )
        d1_summary = f"PDF {page_count} 页 / 评分 {d1_res.get('score', 0)}"
    elif ext == ".docx":
        d1_res = thesis_audit.audit_docx(ms_path)
        page_count = None
        word_count = _estimate_word_count_docx(ms_path)
        for raw in d1_res.get("findings", []):
            sev = _diagnostics.normalize_severity(raw.get("severity"))
            if sev == "info":
                continue
            findings.append(
                _diagnostics.normalize_finding(
                    raw,
                    source="yf-design.thesis_audit",
                    default_file=str(ms_path),
                )
            )
        d1_summary = f"DOCX 形式审查完成（{d1_res.get('error_count', 0)} 错误 / {d1_res.get('warning_count', 0)} 告警）"
    else:
        _add_finding(
            findings,
            code="SUB000-UNSUPPORTED-MANUSCRIPT",
            severity="error",
            dimension="D1",
            file=str(ms_path),
            title="主稿文件格式不受支持",
            detail=f"收到不支持的格式：{ext or '(无扩展名)'}，仅支持 .pdf 或 .docx。",
            fix="请先编译输出 PDF 或 DOCX 主稿。",
        )
        d1_summary = f"不支持的主稿格式 {ext}"

    d1_issues = findings[d1_start:]
    d1_errs = sum(1 for x in d1_issues if x["severity"] == "error")
    d1_warns = sum(1 for x in d1_issues if x["severity"] == "warning")
    dimensions.append({
        "code": "D1",
        "name": "稿件出版质量审计",
        "status": "fail" if d1_errs else ("warn" if d1_warns else "pass"),
        "issue_count": d1_errs + d1_warns,
        "summary": d1_summary,
    })

    # D2: 页数 / 字数上限（SUB001）
    d2_start = len(findings)
    max_pages = rules.get("max_pages")
    max_words = rules.get("max_words")
    if max_pages is not None and page_count is not None and page_count > int(max_pages):
        _add_finding(
            findings,
            code="SUB001-PAGE-LIMIT",
            severity="error",
            dimension="D2",
            file=str(ms_path),
            title=f"页数超出 {rules['label']} 上限",
            detail=f"当前 {page_count} 页，目标上限 {max_pages} 页。",
            fix="请精简正文或将补充材料迁移至 Appendix / Supplementary Information。",
        )
    if max_words is not None and word_count is not None and word_count > int(max_words):
        _add_finding(
            findings,
            code="SUB001-WORD-LIMIT",
            severity="error",
            dimension="D2",
            file=str(ms_path),
            title=f"字数超出 {rules['label']} 上限",
            detail=f"当前估算 {word_count} 词，目标上限 {max_words} 词。",
            fix="请压缩摘要、方法或讨论篇幅以满足期刊字数要求。",
        )
    d2_issues = findings[d2_start:]
    d2_errs = sum(1 for x in d2_issues if x["severity"] == "error")
    dimensions.append({
        "code": "D2",
        "name": "页数与字数上限",
        "status": "fail" if d2_errs else "pass",
        "issue_count": len(d2_issues),
        "summary": (
            f"页数 {page_count if page_count is not None else ('N/A(DOCX未渲染)' if ext == '.docx' else '-')}/{max_pages or '不限'}；"
            f"词数 {word_count if word_count is not None else '-'}/{max_words or '不限'}"
        ),
    })

    # D3: 双盲脱敏审计（SUB002）
    d3_start = len(findings)
    if rules.get("double_blind"):
        targets_to_scan: list[Path] = []
        if ext in (".pdf", ".docx"):
            targets_to_scan.append(ms_path)
        if manuscript_tex is not None:
            tex_p = Path(manuscript_tex).resolve()
            if tex_p.is_file():
                targets_to_scan.append(tex_p)
        for scan_target in targets_to_scan:
            bb = thesis_audit.audit_double_blind(scan_target, sensitive_terms=sensitive_terms)
            for raw in bb.get("findings", []):
                sev = _diagnostics.normalize_severity(raw.get("severity"))
                raw_code = str(raw.get("code") or "BLIND")
                _add_finding(
                    findings,
                    code=f"SUB002-{raw_code}",
                    severity=sev,
                    dimension="D3",
                    file=str(scan_target),
                    title=f"双盲泄密风险：{raw_code}",
                    detail=str(raw.get("evidence") or raw.get("location") or ""),
                    fix=str(raw.get("fix") or "请使用 anonymize 子命令清空作者与机构元数据。"),
                )
        d3_issues = findings[d3_start:]
        d3_errs = sum(1 for x in d3_issues if x["severity"] == "error")
        d3_warns = sum(1 for x in d3_issues if x["severity"] == "warning")
        dimensions.append({
            "code": "D3",
            "name": "双盲投稿脱敏审计",
            "status": "fail" if d3_errs else ("warn" if d3_warns else "pass"),
            "issue_count": d3_errs + d3_warns,
            "summary": f"扫描 {len(targets_to_scan)} 个文件，检出 {d3_errs} 项高危泄密 / {d3_warns} 项告警",
        })
    else:
        dimensions.append({
            "code": "D3",
            "name": "双盲投稿脱敏审计",
            "status": "skip",
            "issue_count": 0,
            "summary": f"{rules['label']} 非双盲审稿，已跳过",
        })

    # D4: 配图物理规范预检（SUB003）
    d4_start = len(findings)
    fig_paths = [Path(p).resolve() for p in (figures or [])]
    jpreflight_key = str(rules["journal_preflight_key"])
    for fp in fig_paths:
        if not fp.is_file():
            _add_finding(
                findings,
                code="SUB003-FIG-MISSING",
                severity="error",
                dimension="D4",
                file=str(fp),
                title="配图文件缺失",
                detail=f"找不到配图文件：{fp}",
                fix="请确认配图路径并重新生成。",
            )
            continue
        if fp.suffix.lower() not in _SUPPORTED_FIGURE_EXTS:
            _add_finding(
                findings,
                code="SUB003-FIG-FORMAT",
                severity="warning",
                dimension="D4",
                file=str(fp),
                title="配图格式未执行物理预检",
                detail=f"{fp.name} 扩展名 {fp.suffix} 不在预检支持列表（PDF/PNG/JPG/TIF）内。",
                fix="建议同时提供 300+ DPI PNG/TIF 或矢量 PDF 版本。",
            )
            continue
        pref = _figure_audit.preflight_journal_figure(fp, journal=jpreflight_key, column="double")
        for raw in pref.get("issues", []):
            sev = _diagnostics.normalize_severity(raw.get("severity"))
            raw_code = str(raw.get("code") or "JRN")
            _add_finding(
                findings,
                code=f"SUB003-{raw_code}",
                severity=sev,
                dimension="D4",
                file=str(fp),
                title=f"配图规范检查：{fp.name}",
                detail=str(raw.get("message") or ""),
                fix=str(raw.get("fix") or f"请按 {rules['label']} 配图物理规范调整尺寸、字号或 DPI。"),
            )
    d4_issues = findings[d4_start:]
    d4_errs = sum(1 for x in d4_issues if x["severity"] == "error")
    d4_warns = sum(1 for x in d4_issues if x["severity"] == "warning")
    dimensions.append({
        "code": "D4",
        "name": "配图物理规范预检",
        "status": "fail" if d4_errs else ("warn" if d4_warns else ("pass" if fig_paths else "skip")),
        "issue_count": d4_errs + d4_warns,
        "summary": f"预检 {len(fig_paths)} 张配图（规范键 {jpreflight_key}）",
    })

    # D5: Source Data、图形摘要与引文交叉核对（SUB004 / SUB005）
    d5_start = len(findings)
    sd_path = Path(source_data).resolve() if source_data is not None else None
    ga_path = Path(graphical_abstract).resolve() if graphical_abstract is not None else None
    bib_p = Path(bib_path).resolve() if bib_path is not None else None
    tex_p = Path(manuscript_tex).resolve() if manuscript_tex is not None else None
    reb_p = Path(rebuttal_pdf).resolve() if rebuttal_pdf is not None else None

    if tex_p is not None and not tex_p.is_file():
        _add_finding(
            findings,
            code="SUB004-INVALID-TEX",
            severity="error",
            dimension="D5",
            file=str(tex_p),
            title="指定的 LaTeX 源码文件不存在",
            detail=f"找不到指定文件：{tex_p}",
            fix="请检查 --tex 路径。",
        )
    if reb_p is not None and not reb_p.is_file():
        _add_finding(
            findings,
            code="SUB004-INVALID-REBUTTAL",
            severity="error",
            dimension="D5",
            file=str(reb_p),
            title="指定的 Rebuttal 文件不存在",
            detail=f"找不到指定文件：{reb_p}",
            fix="请检查 --rebuttal 路径。",
        )
    if not rules.get("require_source_data") and sd_path is not None and not sd_path.is_file():
        _add_finding(
            findings,
            code="SUB004-INVALID-SOURCE-DATA",
            severity="error",
            dimension="D5",
            file=str(sd_path),
            title="Source Data 文件不存在",
            detail=f"找不到指定文件：{sd_path}",
            fix="请检查 --source-data 路径。",
        )
    if not rules.get("require_graphical_abstract") and ga_path is not None and not ga_path.is_file():
        _add_finding(
            findings,
            code="SUB004-INVALID-GRAPHICAL-ABSTRACT",
            severity="error",
            dimension="D5",
            file=str(ga_path),
            title="Graphical Abstract 文件不存在",
            detail=f"找不到指定文件：{ga_path}",
            fix="请检查 --graphical-abstract 路径。",
        )

    if rules.get("require_source_data"):
        if sd_path is None:
            _add_finding(
                findings,
                code="SUB004-MISSING-SOURCE-DATA",
                severity="warning",
                dimension="D5",
                file="",
                title=f"{rules['label']} 建议随稿附带 Source Data (.xlsx)",
                detail="未提供 source_data 文件。",
                fix="请导出各图表底层数值至 .xlsx Source Data 工作簿并传入 --source-data。",
            )
        elif not sd_path.is_file():
            _add_finding(
                findings,
                code="SUB004-INVALID-SOURCE-DATA",
                severity="error",
                dimension="D5",
                file=str(sd_path),
                title="Source Data 文件不存在",
                detail=f"找不到指定文件：{sd_path}",
                fix="请检查 --source-data 路径。",
            )
        elif sd_path.suffix.lower() not in (".xlsx", ".xls", ".csv"):
            _add_finding(
                findings,
                code="SUB004-SOURCE-DATA-EXT",
                severity="warning",
                dimension="D5",
                file=str(sd_path),
                title="Source Data 推荐使用 .xlsx 格式",
                detail=f"当前文件扩展名为 {sd_path.suffix}。",
                fix="多数顶刊要求按图表分 Sheet 交付 .xlsx Source Data。",
            )

    if rules.get("require_graphical_abstract"):
        if ga_path is None:
            _add_finding(
                findings,
                code="SUB004-MISSING-GRAPHICAL-ABSTRACT",
                severity="warning",
                dimension="D5",
                file="",
                title=f"{rules['label']} 要求提供 Graphical Abstract",
                detail="未提供 graphical_abstract 文件。",
                fix="请准备高清图形摘要并传入 --graphical-abstract。",
            )
        elif not ga_path.is_file():
            _add_finding(
                findings,
                code="SUB004-INVALID-GRAPHICAL-ABSTRACT",
                severity="error",
                dimension="D5",
                file=str(ga_path),
                title="Graphical Abstract 文件不存在",
                detail=f"找不到指定文件：{ga_path}",
                fix="请检查 --graphical-abstract 路径。",
            )

    if bib_p is not None:
        if not bib_p.is_file():
            _add_finding(
                findings,
                code="SUB005-BIB-MISSING",
                severity="error",
                dimension="D5",
                file=str(bib_p),
                title="BibTeX 参考文献文件不存在",
                detail=f"找不到文件：{bib_p}",
                fix="请检查 --bib 路径。",
            )
        elif tex_p is not None and tex_p.is_file():
            src_txt = tex_p.read_text(encoding="utf-8", errors="ignore")
            bib_txt = bib_p.read_text(encoding="utf-8", errors="ignore")
            cc = gbt7714.cross_check_citations(src_txt, bib_txt)
            if cc.get("missing_in_bib"):
                _add_finding(
                    findings,
                    code="SUB005-MISSING-CITATION",
                    severity="error",
                    dimension="D5",
                    file=str(bib_p),
                    title="正文存在未在 .bib 中定义的引文键",
                    detail="缺失键：" + ", ".join(cc["missing_in_bib"][:20]),
                    fix="请在 .bib 文件中补全对应条目或修正正文引用键。",
                )
            if cc.get("duplicate_bib_keys"):
                _add_finding(
                    findings,
                    code="SUB005-DUPLICATE-BIB-KEY",
                    severity="error",
                    dimension="D5",
                    file=str(bib_p),
                    title=".bib 文件存在重复引文键",
                    detail="重复键：" + ", ".join(cc["duplicate_bib_keys"][:20]),
                    fix="请运行 gbt7714.py dedupe 合并去重。",
                )
            if cc.get("uncited_in_bib"):
                _add_finding(
                    findings,
                    code="SUB005-UNCITED-BIB-KEY",
                    severity="warning",
                    dimension="D5",
                    file=str(bib_p),
                    title=".bib 文件存在未被正文引用的冗余条目",
                    detail="未引用键：" + ", ".join(cc["uncited_in_bib"][:20]),
                    fix="建议清理冗余文献以保持投稿包整洁。",
                )

    d5_issues = findings[d5_start:]
    d5_errs = sum(1 for x in d5_issues if x["severity"] == "error")
    d5_warns = sum(1 for x in d5_issues if x["severity"] == "warning")
    dimensions.append({
        "code": "D5",
        "name": "支撑材料与引文核对",
        "status": "fail" if d5_errs else ("warn" if d5_warns else "pass"),
        "issue_count": d5_errs + d5_warns,
        "summary": f"Source Data={'有' if (sd_path and sd_path.is_file()) else '无'}；Graphical Abstract={'有' if (ga_path and ga_path.is_file()) else '无'}；Bib={'有' if (bib_p and bib_p.is_file()) else '无'}",
    })

    # D6: 洁净投稿包（package/）+ SHA-256 清单 + 可选 ZIP
    pkg_dir = out_root / "package"
    if pkg_dir.exists():
        shutil.rmtree(pkg_dir)
    for sub_name in ("manuscript", "figures", "source_data", "rebuttal"):
        (pkg_dir / sub_name).mkdir(parents=True, exist_ok=True)

    _copy_into(ms_path, pkg_dir / "manuscript")
    if tex_p is not None and tex_p.is_file():
        _copy_into(tex_p, pkg_dir / "manuscript")
    if bib_p is not None and bib_p.is_file():
        _copy_into(bib_p, pkg_dir / "manuscript")
    for fp in fig_paths:
        if fp.is_file():
            _copy_into(fp, pkg_dir / "figures")
    if ga_path is not None and ga_path.is_file():
        _copy_into(ga_path, pkg_dir / "figures")
    if sd_path is not None and sd_path.is_file():
        _copy_into(sd_path, pkg_dir / "source_data")
    if rebuttal_pdf is not None:
        reb_p = Path(rebuttal_pdf).resolve()
        if reb_p.is_file():
            _copy_into(reb_p, pkg_dir / "rebuttal")

    manifest: list[dict[str, Any]] = []
    for fpath in sorted(p for p in pkg_dir.rglob("*") if p.is_file()):
        rel = fpath.relative_to(pkg_dir).as_posix()
        manifest.append({
            "path": rel,
            "bytes": int(fpath.stat().st_size),
            "sha256": _sha256_file(fpath),
        })

    manifest_path = pkg_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps({"venue": vkey, "files": manifest}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    zip_path: Path | None = None
    if create_zip:
        zip_path = out_root / f"submission_{vkey}.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for fpath in sorted(p for p in pkg_dir.rglob("*") if p.is_file()):
                zf.write(fpath, arcname=fpath.relative_to(pkg_dir).as_posix())

    dimensions.append({
        "code": "D6",
        "name": "洁净投稿包与 SHA-256 清单",
        "status": "pass",
        "issue_count": 0,
        "summary": f"已归档 {len(manifest)} 个文件" + (f" → {zip_path.name}" if zip_path else ""),
    })

    error_count = sum(1 for x in findings if x["severity"] == "error")
    warning_count = sum(1 for x in findings if x["severity"] == "warning")
    if error_count > 0:
        verdict = "BLOCKED"
    elif warning_count > 0:
        verdict = "NEEDS_REVISION"
    else:
        verdict = "READY"

    ok = error_count == 0
    strict_ok = error_count == 0 and warning_count == 0

    result: dict[str, Any] = {
        "ok": ok,
        "strict_ok": strict_ok,
        "strict": bool(strict),
        "verdict": verdict,
        "venue": vkey,
        "venue_label": rules["label"],
        "rules": dict(rules),
        "manuscript": str(ms_path),
        "out_dir": str(out_root),
        "package_dir": str(pkg_dir),
        "manifest_path": str(manifest_path),
        "zip_path": str(zip_path) if zip_path else None,
        "page_count": page_count,
        "word_count": word_count,
        "error_count": error_count,
        "warning_count": warning_count,
        "dimensions": dimensions,
        "findings": findings,
        "manifest": manifest,
        "json_path": str(out_root / "submission_readiness.json"),
        "html_path": str(out_root / "submission_readiness.html"),
        "sarif_path": None,
    }

    if sarif_out is not None:
        saved_sarif = _diagnostics.write_sarif_log(
            sarif_out,
            findings,
            tool_name="yf-design-submission-pack",
            tool_version="5.44.0",
        )
        result["sarif_path"] = str(saved_sarif)

    json_path = out_root / "submission_readiness.json"
    json_path.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    html_path = out_root / "submission_readiness.html"
    html_path.write_text(_render_certificate_html(result), encoding="utf-8")

    return result
