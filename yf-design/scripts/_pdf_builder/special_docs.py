"""pdf_builder 特化学术文档 HTML 渲染（学术简历 CV / 审稿回复信 Rebuttal / 16:9 答辩 Beamer）。"""
from __future__ import annotations

import base64
import html
import json
import mimetypes
import os
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from _common import find_system_font, import_pymupdf, open_browser
import aesthetic_audit
import gbt7714
from palette import ALL_PALETTES, _parse_hex, build_poster_palette, ensure_apca_contrast, ensure_contrast_all, resolve_theme
from thesis_presets import (
    DEFAULT_DECLARATION_COPYRIGHT,
    DEFAULT_DECLARATION_ORIGINALITY,
    format_chapter_heading,
    format_numbered_label,
    is_thesis_template,
    resolve_thesis_meta,
)
from .math_inline import (
    _LATEX_SYMBOLS,
    _BLACKBOARD_MAP,
    _CALLIGRAPHIC_MAP,
    _UPRIGHT_FUNCS,
    _read_braced_group,
    _render_math_tokens,
    _latex_to_math_html,
    _INLINE_HTML_RE,
    _CALLOUT_CN_NAMES,
    _XREF_PREFIX_CN,
    _XREF_DEDUP_RULES,
    _dedup_xref_display,
    _safe_xref_id,
    _format_reference_item,
    _render_cite_html,
    _is_currency_math,
    _render_inline_html,
    _inline_image_data_uri,
    _PAGE_SIZE_RE,
    _sanitize_page_size,
    _esc_css_string,
    _int_to_roman,
    _resolve_cv_highlight_names_html,
)

def _highlight_author_html(authors_val: Any, highlight_names: list[str]) -> str:
    """将论文作者中的本人中英文姓名自动包裹为 <strong>...</strong>。"""
    if isinstance(authors_val, (list, tuple)):
        raw = ", ".join(str(a).strip() for a in authors_val if str(a).strip())
    else:
        raw = str(authors_val or "").strip()
    if not raw:
        return ""
    if not highlight_names:
        return html.escape(raw)

    patterns: list[str] = []
    for nm in highlight_names:
        esc = re.escape(nm)
        if re.match(r"^[A-Za-z]", nm):
            esc = r"(?<![A-Za-z])" + esc
        if re.search(r"[A-Za-z]$", nm):
            esc = esc + r"(?![A-Za-z])"
        patterns.append(esc)
    rx = re.compile("|".join(patterns))

    out: list[str] = []
    pos = 0
    for m in rx.finditer(raw):
        if m.start() > pos:
            out.append(html.escape(raw[pos : m.start()]))
        out.append(f"<strong>{html.escape(m.group(0))}</strong>")
        pos = m.end()
    if pos < len(raw):
        out.append(html.escape(raw[pos:]))
    return "".join(out)


def build_academic_cv_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> str:
    """将单源学术简历 JSON 渲染为零 CDN、双模式/打印友好的出版级 A4 HTML（与 LaTeX academic-cv 同源）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", json.dumps(spec, ensure_ascii=False)))
    use_bilingual = has_cjk and str(spec.get("lang") or "").strip().lower() != "en"
    custom_titles = spec.get("section_titles") if isinstance(spec.get("section_titles"), dict) else {}

    def _sec_title(key: str, zh: str, en: str) -> str:
        if key in custom_titles and str(custom_titles[key]).strip():
            return html.escape(str(custom_titles[key]))
        return html.escape(f"{zh} · {en}" if use_bilingual else en)

    cv_name = html.escape(str(spec.get("name") or spec.get("title") or "Academic CV"))
    cv_pos = html.escape(str(spec.get("position") or spec.get("subtitle") or ""))
    cv_affil = html.escape(str(spec.get("affiliation") or ""))
    cv_updated = _esc_css_string(str(spec.get("updated") or spec.get("date") or ""))

    contact = spec.get("contact") if isinstance(spec.get("contact"), dict) else {}
    contact_items: list[str] = []
    if contact.get("email"):
        em = str(contact["email"]).strip()
        contact_items.append(f'<span><b>Email:</b> <a href="mailto:{html.escape(em)}">{html.escape(em)}</a></span>')
    if contact.get("orcid"):
        orc = str(contact["orcid"]).strip()
        orc_url = orc if orc.startswith(("http://", "https://")) else f"https://orcid.org/{orc}"
        contact_items.append(f'<span><b>ORCID:</b> <a href="{html.escape(orc_url)}">{html.escape(orc)}</a></span>')
    if contact.get("github"):
        gh = str(contact["github"]).strip()
        gh_url = gh if gh.startswith(("http://", "https://")) else f"https://github.com/{gh.lstrip('@')}"
        contact_items.append(f'<span><b>GitHub:</b> <a href="{html.escape(gh_url)}">{html.escape(gh)}</a></span>')
    if contact.get("scholar"):
        sc = str(contact["scholar"]).strip()
        if sc.startswith(("http://", "https://")):
            contact_items.append(f'<span><b>Scholar:</b> <a href="{html.escape(sc)}">Google Scholar</a></span>')
        else:
            contact_items.append(f"<span><b>Scholar:</b> {html.escape(sc)}</span>")
    if contact.get("website"):
        wb = str(contact["website"]).strip()
        wb_url = wb if wb.startswith(("http://", "https://")) else f"https://{wb}"
        wb_lbl = re.sub(r"^https?://", "", wb).rstrip("/")
        contact_items.append(f'<span><b>Web:</b> <a href="{html.escape(wb_url)}">{html.escape(wb_lbl)}</a></span>')
    if contact.get("phone"):
        contact_items.append(f"<span><b>Tel:</b> {html.escape(str(contact['phone']))}</span>")
    if contact.get("location"):
        contact_items.append(f"<span>{html.escape(str(contact['location']))}</span>")

    blocks: list[str] = []
    hdr_html = [f'<header class="cv-header"><h1>{cv_name}</h1>']
    if cv_pos:
        hdr_html.append(f'<div class="cv-position">{cv_pos}</div>')
    if cv_affil:
        hdr_html.append(f'<div class="cv-affil">{cv_affil}</div>')
    if contact_items:
        hdr_html.append('<div class="cv-contact">' + ' <span class="sep">&middot;</span> '.join(contact_items) + "</div>")
    hdr_html.append("</header>")
    blocks.append("\n".join(hdr_html))

    ri_raw = spec.get("research_interests")
    summary_raw = spec.get("summary") or spec.get("abstract")
    if ri_raw or summary_raw:
        intro_parts: list[str] = ['<section class="cv-intro">']
        if ri_raw:
            ri_txt = " · ".join(html.escape(str(x)) for x in ri_raw) if isinstance(ri_raw, list) else html.escape(str(ri_raw))
            ri_lbl = "研究方向：" if use_bilingual else "Research Interests: "
            intro_parts.append(f'<p class="cv-interests"><strong>{ri_lbl}</strong>{ri_txt}</p>')
        if summary_raw:
            intro_parts.append(f'<p class="cv-summary">{html.escape(str(summary_raw))}</p>')
        intro_parts.append("</section>")
        blocks.append("\n".join(intro_parts))

    edu_list = spec.get("education") or []
    if isinstance(edu_list, list) and edu_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("education", "教育背景", "Education")}</h2>']
        for item in edu_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            inst = html.escape(str(item.get("institution") or item.get("school") or ""))
            deg = html.escape(str(item.get("degree") or ""))
            field = html.escape(str(item.get("field") or item.get("major") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or item.get("year") or ""))
            loc = html.escape(str(item.get("location") or ""))
            left = f"<strong>{inst}</strong>" if inst else ""
            if deg:
                left = f"{left} — {deg}" if left else f"<strong>{deg}</strong>"
            if field:
                left = f"{left}（{field}）" if use_bilingual else f"{left}, {field}"
            right = " | ".join(x for x in (loc, period) if x)
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{right}</span></div>')
            meta_bits: list[str] = []
            if item.get("advisor"):
                meta_bits.append(("导师：" if use_bilingual else "Advisor: ") + html.escape(str(item["advisor"])))
            if item.get("gpa"):
                meta_bits.append("GPA: " + html.escape(str(item["gpa"])))
            if item.get("thesis"):
                meta_bits.append(("学位论文：" if use_bilingual else "Thesis: ") + html.escape(str(item["thesis"])))
            if meta_bits:
                sec_parts.append(f'<div class="cv-meta">{" · ".join(meta_bits)}</div>')
            details = item.get("details") or item.get("highlights") or []
            if isinstance(details, list) and details:
                lis = "".join(f"<li>{html.escape(str(d))}</li>" for d in details if str(d).strip())
                if lis:
                    sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    exp_list = spec.get("experience") or spec.get("appointments") or []
    if isinstance(exp_list, list) and exp_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("experience", "学术任职与研究经历", "Academic Appointments & Experience")}</h2>']
        for item in exp_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            role = html.escape(str(item.get("role") or item.get("title") or item.get("position") or ""))
            org = html.escape(str(item.get("organization") or item.get("institution") or item.get("company") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or ""))
            loc = html.escape(str(item.get("location") or ""))
            left = f"<strong>{role}</strong>" if role else ""
            if org:
                left = f"{left}, {org}" if left else f"<strong>{org}</strong>"
            right = " | ".join(x for x in (loc, period) if x)
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{right}</span></div>')
            if item.get("summary"):
                sec_parts.append(f'<div class="cv-meta">{html.escape(str(item["summary"]))}</div>')
            bullets = item.get("highlights") or item.get("bullets") or []
            if isinstance(bullets, list) and bullets:
                lis = "".join(f"<li>{html.escape(str(b))}</li>" for b in bullets if str(b).strip())
                if lis:
                    sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    grants_list = spec.get("grants") or spec.get("funding") or []
    if isinstance(grants_list, list) and grants_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("grants", "科研基金与项目", "Grants & Funding")}</h2>']
        for item in grants_list:
            if not isinstance(item, dict):
                sec_parts.append(f"<p>{html.escape(str(item))}</p>")
                continue
            gtitle = html.escape(str(item.get("title") or item.get("name") or ""))
            funder = html.escape(str(item.get("funder") or item.get("agency") or item.get("sponsor") or ""))
            role = html.escape(str(item.get("role") or ""))
            amount = html.escape(str(item.get("amount") or item.get("budget") or ""))
            period = html.escape(str(item.get("period") or item.get("dates") or item.get("year") or ""))
            gid = html.escape(str(item.get("grant_id") or item.get("number") or ""))
            left = f"<strong>{gtitle}</strong>" + (f' <span class="cv-meta-inline">({gid})</span>' if gid else "")
            sec_parts.append(f'<div class="cv-entry"><div class="cv-row"><span class="cv-left">{left}</span><span class="cv-right">{period}</span></div>')
            sub_bits = [x for x in (funder, role, amount) if x]
            if sub_bits:
                sec_parts.append(f'<div class="cv-meta">{" · ".join(sub_bits)}</div>')
            sec_parts.append("</div>")
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    pubs_list = spec.get("publications") or []
    if isinstance(pubs_list, list) and pubs_list:
        highlight_names = _resolve_cv_highlight_names_html(spec)
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("publications", "代表性学术论文", "Selected Publications")}</h2>']
        for idx, pub in enumerate(pubs_list, start=1):
            if not isinstance(pub, dict):
                pub_html = _highlight_author_html(pub, highlight_names)
                sec_parts.append(f'<div class="cv-pub"><span class="cv-pub-idx">[{idx}]</span> <span class="cv-pub-body pub-authors">{pub_html}</span></div>')
                continue
            authors_html = _highlight_author_html(pub.get("authors") or "", highlight_names)
            year = html.escape(str(pub.get("year") or ""))
            raw_ptitle = str(pub.get("title") or "")
            ptitle = html.escape(raw_ptitle)
            venue = html.escape(str(pub.get("venue") or pub.get("journal") or pub.get("booktitle") or ""))
            tag = html.escape(str(pub.get("tag") or pub.get("badge") or ""))
            doi_raw = str(pub.get("doi") or "").strip()
            url_raw = str(pub.get("url") or "").strip()
            note = html.escape(str(pub.get("note") or ""))

            parts: list[str] = []
            if authors_html:
                parts.append(f'<span class="pub-authors">{authors_html}</span>' + (f" ({year})." if year else "."))
            elif year:
                parts.append(f"({year}).")
            if ptitle:
                parts.append(f"《{ptitle}》." if re.search(r"[\u4e00-\u9fff]", raw_ptitle) else f"&ldquo;{ptitle}.&rdquo;")
            if venue:
                parts.append(f"<em><strong>{venue}</strong></em>.")
            if tag:
                parts.append(f'<span class="cv-badge">{tag}</span>')
            if doi_raw:
                doi_url = doi_raw if doi_raw.startswith(("http://", "https://")) else f"https://doi.org/{doi_raw}"
                parts.append(f'<a class="cv-doi" href="{html.escape(doi_url)}">DOI: {html.escape(doi_raw)}</a>')
            elif url_raw:
                parts.append(f'<a class="cv-doi" href="{html.escape(url_raw)}">[Link]</a>')
            if note:
                parts.append(f'<span class="cv-meta-inline">({note})</span>')
            sec_parts.append(f'<div class="cv-pub"><span class="cv-pub-idx">[{idx}]</span> <span class="cv-pub-body">{" ".join(parts)}</span></div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    honors_list = spec.get("honors") or spec.get("awards") or []
    if isinstance(honors_list, list) and honors_list:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("honors", "荣誉与奖励", "Honors & Awards")}</h2>']
        for item in honors_list:
            if not isinstance(item, dict):
                sec_parts.append(f'<div class="cv-row"><span>{html.escape(str(item))}</span></div>')
                continue
            htitle = html.escape(str(item.get("title") or item.get("name") or ""))
            issuer = html.escape(str(item.get("issuer") or item.get("organization") or ""))
            year = html.escape(str(item.get("year") or item.get("date") or ""))
            note = html.escape(str(item.get("note") or ""))
            left = f"<strong>{htitle}</strong>" + (f" — {issuer}" if issuer else "") + (f" ({note})" if note else "")
            sec_parts.append(f'<div class="cv-row cv-compact"><span class="cv-left">{left}</span><span class="cv-right">{year}</span></div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    service_list = spec.get("service") or []
    skills_raw = spec.get("skills")
    if (isinstance(service_list, list) and service_list) or skills_raw:
        sec_parts = [f'<section class="cv-sec"><h2>{_sec_title("service_skills", "学术服务与专业技能", "Academic Service & Skills")}</h2>']
        if isinstance(service_list, list):
            for item in service_list:
                if isinstance(item, dict):
                    role = html.escape(str(item.get("role") or ""))
                    venue = html.escape(str(item.get("venue") or item.get("organization") or ""))
                    period = html.escape(str(item.get("period") or item.get("year") or ""))
                    left = f"<strong>{role}</strong>: {venue}" if role and venue else (f"<strong>{role}</strong>" if role else venue)
                    sec_parts.append(f'<div class="cv-row cv-compact"><span class="cv-left">{left}</span><span class="cv-right">{period}</span></div>')
                else:
                    sec_parts.append(f'<div class="cv-compact">{html.escape(str(item))}</div>')
        if isinstance(skills_raw, dict):
            for cat, vals in skills_raw.items():
                val_str = ", ".join(html.escape(str(v)) for v in vals) if isinstance(vals, list) else html.escape(str(vals))
                sec_parts.append(f'<div class="cv-compact"><strong>{html.escape(str(cat))}:</strong> {val_str}</div>')
        elif isinstance(skills_raw, list):
            for item in skills_raw:
                if isinstance(item, dict):
                    cat = html.escape(str(item.get("category") or item.get("name") or ""))
                    vals = item.get("items") or item.get("values") or []
                    val_str = ", ".join(html.escape(str(v)) for v in vals) if isinstance(vals, list) else html.escape(str(vals))
                    sec_parts.append(f'<div class="cv-compact"><strong>{cat}:</strong> {val_str}</div>')
                else:
                    sec_parts.append(f'<div class="cv-compact">{html.escape(str(item))}</div>')
        elif isinstance(skills_raw, str) and skills_raw.strip():
            sec_parts.append(f'<div class="cv-compact">{html.escape(skills_raw)}</div>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    for sec in spec.get("sections", []):
        if not isinstance(sec, dict):
            continue
        sec_parts = ['<section class="cv-sec">']
        if sec.get("heading"):
            sec_parts.append(f'<h2>{html.escape(str(sec["heading"]))}</h2>')
        for p in sec.get("paragraphs", []):
            sec_parts.append(f"<p>{html.escape(str(p))}</p>")
        if sec.get("bullets"):
            lis = "".join(f"<li>{html.escape(str(b))}</li>" for b in sec["bullets"])
            sec_parts.append(f'<ul class="cv-list">{lis}</ul>')
        sec_parts.append("</section>")
        blocks.append("\n".join(sec_parts))

    accent = theme["accent"]
    accent_dark = theme["accent_scale"]["700"]
    accent_soft = theme["accent_scale"]["100"]
    ink = theme["ink"]
    bg = theme["bg"]
    muted = theme["semantic"]["text_secondary"]
    border = theme["semantic"]["border_subtle"]
    foot_l_css = f'content: "{cv_updated}"; font-size: 8.5pt; color: {muted};' if cv_updated else 'content: "";'

    return f"""<!DOCTYPE html>
<html lang="{'zh-CN' if has_cjk else 'en'}">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{cv_name} — Academic CV</title>
<style>
  :root {{
    --cv-bg: {bg};
    --cv-surface: #FFFFFF;
    --cv-ink: {ink};
    --cv-muted: {muted};
    --cv-accent: {accent};
    --cv-accent-dark: {accent_dark};
    --cv-accent-soft: {accent_soft};
    --cv-border: {border};
  }}
  @media (prefers-color-scheme: dark) {{
    :root {{
      --cv-bg: #12151B;
      --cv-surface: #181C24;
      --cv-ink: #E6EAF0;
      --cv-muted: #A3AEC0;
      --cv-accent: {accent};
      --cv-accent-dark: #93C5FD;
      --cv-accent-soft: #1E293B;
      --cv-border: #2C3545;
    }}
    .pub-authors strong {{
      color: #FFFFFF;
    }}
  }}
  @page {{
    size: A4;
    margin: 14mm 16mm 15mm 16mm;
    @bottom-left {{ {foot_l_css} }}
    @bottom-center {{
      content: "Page " counter(page) " / " counter(pages);
      font-size: 8.5pt;
      color: {muted};
    }}
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    background: var(--cv-bg);
    color: var(--cv-ink);
    font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", "Georgia", "Times New Roman", "PingFang SC", "Microsoft YaHei", serif;
    font-size: 9.8pt;
    line-height: 1.45;
  }}
  .cv-page {{
    max-width: 210mm;
    margin: 0 auto;
    padding: 14mm 16mm;
    background: var(--cv-surface);
  }}
  .cv-header {{
    text-align: center;
    padding-bottom: 8pt;
    border-bottom: 1.4pt solid var(--cv-accent);
    margin-bottom: 10pt;
  }}
  .cv-header h1 {{
    margin: 0 0 3pt;
    font-size: 19pt;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: var(--cv-ink);
  }}
  .cv-position {{
    font-size: 10.5pt;
    color: var(--cv-accent-dark);
    font-weight: 600;
  }}
  .cv-affil {{
    font-size: 9.2pt;
    color: var(--cv-muted);
    margin-top: 2pt;
  }}
  .cv-contact {{
    margin-top: 5pt;
    font-size: 8.6pt;
    color: var(--cv-ink);
    line-height: 1.5;
  }}
  .cv-contact a, .cv-doi {{
    color: var(--cv-accent-dark);
    text-decoration: none;
  }}
  .cv-contact .sep {{
    margin: 0 4pt;
    color: var(--cv-muted);
  }}
  .cv-intro {{
    margin-bottom: 8pt;
    font-size: 9.2pt;
  }}
  .cv-interests, .cv-summary {{
    margin: 2pt 0;
  }}
  .cv-sec {{
    margin-top: 9pt;
  }}
  .cv-sec h2 {{
    margin: 0 0 5pt;
    padding-bottom: 2pt;
    font-size: 11.2pt;
    font-weight: 700;
    color: var(--cv-accent-dark);
    border-bottom: 0.8pt solid var(--cv-accent);
    break-after: avoid;
    page-break-after: avoid;
  }}
  .cv-entry {{
    margin-bottom: 5.5pt;
    break-inside: avoid;
  }}
  .cv-row {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 10pt;
  }}
  .cv-right {{
    font-size: 8.8pt;
    color: var(--cv-muted);
    white-space: nowrap;
  }}
  .cv-meta, .cv-meta-inline {{
    font-size: 8.8pt;
    color: var(--cv-muted);
  }}
  .cv-list {{
    margin: 2pt 0 0 15pt;
    padding: 0;
    font-size: 9.1pt;
  }}
  .cv-list li {{
    margin-bottom: 1.5pt;
  }}
  .cv-pub {{
    display: flex;
    gap: 5pt;
    margin-bottom: 4pt;
    font-size: 9.2pt;
    break-inside: avoid;
  }}
  .cv-pub-idx {{
    font-weight: 700;
    color: var(--cv-accent-dark);
    min-width: 18pt;
  }}
  .pub-authors strong {{
    font-family: 'Segoe UI', 'Noto Sans SC', 'Microsoft YaHei', sans-serif;
    font-weight: 800;
    color: #0B1220;
    border-bottom: 1.5px solid var(--cv-accent);
    padding-bottom: 0.5px;
  }}
  .cv-badge {{
    display: inline-block;
    padding: 0.5pt 4pt;
    border-radius: 2pt;
    background: var(--cv-accent-soft);
    color: var(--cv-accent-dark);
    font-size: 8pt;
    font-weight: 700;
    margin: 0 2pt;
  }}
  .cv-compact {{
    font-size: 9.2pt;
    margin-bottom: 2.5pt;
  }}
  @media print {{
    :root {{
      --cv-bg: #FFFFFF;
      --cv-surface: #FFFFFF;
      --cv-ink: {ink};
      --cv-muted: {muted};
      --cv-accent: {accent};
      --cv-accent-dark: {accent_dark};
      --cv-accent-soft: {accent_soft};
      --cv-border: {border};
    }}
    body {{ background: #FFFFFF; }}
    .cv-page {{ max-width: none; padding: 0; margin: 0; }}
    .pub-authors strong {{ color: #0B1220; }}
  }}
</style>
</head>
<body>
<main class="cv-page">
{chr(10).join(blocks)}
</main>
</body>
</html>"""


def build_rebuttal_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
) -> str:
    """将审稿意见逐条回复信 JSON 渲染为零 CDN、双模式/A4 打印友好的出版级 HTML（与 LaTeX rebuttal 同源）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    blind_mode = str(spec.get("blind_mode") or "single-blind").strip().lower()
    is_double_blind = blind_mode in ("double-blind", "double", "anonymous", "blind")

    title = html.escape(str(spec.get("title") or "Point-by-Point Response to Reviewers"))
    ms_id = html.escape(str(spec.get("manuscript_id") or ""))
    journal = html.escape(str(spec.get("journal") or ""))
    date_str = html.escape(str(spec.get("date") or ""))
    authors_raw = spec.get("authors") or spec.get("author") or []
    if is_double_blind:
        authors_str = "Anonymous Authors"
        affil_str = ""
    else:
        authors_str = (
            ", ".join(str(a).strip() for a in authors_raw if str(a).strip())
            if isinstance(authors_raw, list)
            else str(authors_raw or "").strip()
        )
        affil_str = str(spec.get("affiliation") or "").strip()

    meta_items: list[str] = []
    if journal:
        meta_items.append(f"<span><strong>Journal / Venue:</strong> {journal}</span>")
    if ms_id:
        meta_items.append(f"<span><strong>Manuscript ID:</strong> {ms_id}</span>")
    if date_str:
        meta_items.append(f"<span><strong>Date:</strong> {date_str}</span>")
    meta_items.append(
        f'<span class="blind-badge">{"Double-Blind (Anonymized)" if is_double_blind else "Single-Blind"}</span>'
    )

    body_blocks: list[str] = [
        '<header class="reb-header">',
        '<div class="reb-eyebrow">POINT-BY-POINT RESPONSE TO REVIEWERS</div>',
        f"<h1>{title}</h1>",
        f'<div class="reb-meta">{" &middot; ".join(meta_items)}</div>',
    ]
    if authors_str:
        body_blocks.append(f'<div class="reb-authors">{html.escape(authors_str)}</div>')
    if affil_str:
        body_blocks.append(f'<div class="reb-affil">{html.escape(affil_str)}</div>')
    body_blocks.append("</header>")

    cover_raw = spec.get("cover_letter")
    if cover_raw:
        cover_paras = cover_raw if isinstance(cover_raw, list) else [p.strip() for p in str(cover_raw).split("\n\n") if p.strip()]
        cover_html = "".join(f"<p>{html.escape(str(p))}</p>" for p in cover_paras)
        body_blocks.append(f'<section class="reb-sec"><h2>Cover Letter to the Editor</h2>{cover_html}</section>')

    reviewers = spec.get("reviewers") if isinstance(spec.get("reviewers"), list) else []
    index_rows: list[str] = []
    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = str(rev.get("name") or f"Reviewer {r_i}")
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = html.escape(str(pt.get("id") or f"R{r_i}.C{p_i}"))
            loc = html.escape(str(pt.get("location") or "—"))
            st = html.escape(str(pt.get("status") or "Revised"))
            index_rows.append(
                f"<tr><td><strong>{pid}</strong></td><td>{html.escape(r_name)}</td><td>{loc}</td>"
                f'<td><span class="status-pill">{st}</span></td></tr>'
            )

    if index_rows:
        body_blocks.append(
            '<section class="reb-sec"><h2>Summary of Revisions</h2>'
            '<table class="reb-table"><thead><tr>'
            "<th>Point ID</th><th>Reviewer</th><th>Location in Manuscript</th><th>Status</th>"
            f"</tr></thead><tbody>{''.join(index_rows)}</tbody></table></section>"
        )

    for r_i, rev in enumerate(reviewers, start=1):
        if not isinstance(rev, dict):
            continue
        r_name = html.escape(str(rev.get("name") or f"Reviewer {r_i}"))
        sec_parts = [f'<section class="reb-sec"><h2>Response to {r_name}</h2>']
        if rev.get("summary"):
            sec_parts.append(f'<p class="reb-summary">{html.escape(str(rev["summary"]))}</p>')
        for p_i, pt in enumerate(rev.get("points") or [], start=1):
            if not isinstance(pt, dict):
                continue
            pid = html.escape(str(pt.get("id") or f"R{r_i}.C{p_i}"))
            loc = html.escape(str(pt.get("location") or "").strip())
            st = html.escape(str(pt.get("status") or "Revised").strip())
            comment = html.escape(str(pt.get("comment") or ""))
            response = html.escape(str(pt.get("response") or ""))
            revision = html.escape(str(pt.get("revision") or ""))

            loc_html = f'<span class="reb-loc">{loc}</span>' if loc else ""
            sec_parts.append('<article class="reb-point">')
            sec_parts.append(
                '<div class="reb-comment-box">'
                f'<div class="reb-box-head"><span>Comment {pid}</span>'
                f'<div>{loc_html}<span class="status-pill">{st}</span></div></div>'
                f"<p>{comment}</p></div>"
            )
            if response:
                sec_parts.append(
                    f'<div class="reb-response"><strong>Author Response:</strong> {response}</div>'
                )
            if revision:
                rev_lbl = f"Revised Manuscript Excerpt ({loc})" if loc else "Revised Manuscript Excerpt"
                sec_parts.append(
                    '<div class="reb-revision-box">'
                    f'<div class="reb-rev-head">{rev_lbl}</div>'
                    f"<p>{revision}</p></div>"
                )
            sec_parts.append("</article>")
        sec_parts.append("</section>")
        body_blocks.append("\n".join(sec_parts))

    accent = theme["accent"]
    accent_dark = theme["semantic"].get("accent_dark", accent)
    ink = theme.get("ink") or theme["semantic"].get("text_primary", "#1E293B")
    muted = theme["semantic"].get("text_secondary", "#475569")
    border = theme["semantic"].get("border_subtle", "#CBD5E1")
    running_hdr = _esc_css_string(str(spec.get("title") or "Response to Reviewers")[:44])

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
:root {{
  --reb-bg: #ffffff;
  --reb-ink: {ink};
  --reb-muted: {muted};
  --reb-accent: {accent};
  --reb-accent-dark: {accent_dark};
  --reb-border: {border};
  --reb-comment-bar: #4A6B8A;
  --reb-comment-bg: #F3F6FA;
  --reb-revision-bar: #B85D3B;
  --reb-revision-bg: #FBF5F2;
}}
@media (prefers-color-scheme: dark) {{
  :root {{
    --reb-bg: #12151B;
    --reb-ink: #E8ECF2;
    --reb-muted: #A4B0C0;
    --reb-border: #2C3442;
    --reb-comment-bar: #7FA5C8;
    --reb-comment-bg: #1A222E;
    --reb-revision-bar: #D98566;
    --reb-revision-bg: #271D1A;
  }}
}}
@page {{
  size: A4;
  margin: 20mm 20mm 21mm 20mm;
  @top-right {{ content: "{running_hdr}"; font-size: 8pt; color: #64748b; }}
  @bottom-center {{ content: "Page " counter(page); font-size: 8.5pt; color: #64748b; }}
}}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  background: var(--reb-bg);
  color: var(--reb-ink);
  font-family: 'Noto Serif SC', 'Source Han Serif SC', Georgia, 'Times New Roman', serif;
  font-size: 10.2pt;
  line-height: 1.58;
}}
.reb-page {{
  max-width: 820px;
  margin: 0 auto;
  padding: 26px 28px 42px;
}}
.reb-header {{
  text-align: center;
  padding-bottom: 12pt;
  border-bottom: 1.4pt solid var(--reb-accent);
  margin-bottom: 16pt;
}}
.reb-eyebrow {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.4pt;
  font-weight: 700;
  letter-spacing: 0.08em;
  color: var(--reb-accent-dark);
  margin-bottom: 5pt;
}}
.reb-header h1 {{
  margin: 0 0 6pt;
  font-size: 15.5pt;
  line-height: 1.3;
  color: var(--reb-ink);
}}
.reb-meta {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.6pt;
  color: var(--reb-muted);
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 8pt;
  align-items: center;
}}
.reb-authors {{
  margin-top: 6pt;
  font-size: 9.8pt;
  font-weight: 600;
}}
.reb-affil {{
  margin-top: 2pt;
  font-size: 8.8pt;
  color: var(--reb-muted);
}}
.blind-badge, .status-pill {{
  display: inline-block;
  padding: 1.5pt 6pt;
  border-radius: 3pt;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 7.8pt;
  font-weight: 600;
  background: var(--reb-comment-bg);
  color: var(--reb-accent-dark);
  border: 0.6pt solid var(--reb-border);
}}
.reb-sec {{
  margin-top: 14pt;
}}
.reb-sec h2 {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 11.4pt;
  color: var(--reb-accent-dark);
  margin: 0 0 7pt;
  padding-bottom: 3pt;
  border-bottom: 0.8pt solid var(--reb-accent);
  break-after: avoid;
}}
.reb-table {{
  width: 100%;
  border-collapse: collapse;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.8pt;
  margin-bottom: 10pt;
  border-top: 1.2pt solid var(--reb-ink);
  border-bottom: 1.2pt solid var(--reb-ink);
}}
.reb-table th {{
  text-align: left;
  padding: 5pt 6pt;
  border-bottom: 0.7pt solid var(--reb-ink);
  font-weight: 700;
}}
.reb-table td {{
  padding: 4.5pt 6pt;
  vertical-align: top;
}}
.reb-point {{
  margin: 10pt 0 13pt;
  break-inside: avoid;
}}
.reb-comment-box {{
  border-left: 3pt solid var(--reb-comment-bar);
  background: var(--reb-comment-bg);
  padding: 7pt 10pt;
  margin-bottom: 6pt;
}}
.reb-box-head {{
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 8pt;
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-size: 8.6pt;
  font-weight: 700;
  color: var(--reb-comment-bar);
  margin-bottom: 4pt;
}}
.reb-loc {{
  font-weight: 500;
  color: var(--reb-muted);
  margin-right: 6pt;
}}
.reb-comment-box p, .reb-revision-box p {{
  margin: 0;
}}
.reb-response {{
  margin: 5pt 0 6pt;
}}
.reb-revision-box {{
  border-left: 3pt solid var(--reb-revision-bar);
  background: var(--reb-revision-bg);
  padding: 7pt 10pt;
  font-style: italic;
}}
.reb-rev-head {{
  font-family: 'Noto Sans SC', 'Segoe UI', sans-serif;
  font-style: normal;
  font-size: 8.3pt;
  font-weight: 700;
  color: var(--reb-revision-bar);
  margin-bottom: 3pt;
}}
@media print {{
  body {{ background: #ffffff; color: #111827; }}
  .reb-page {{ max-width: none; padding: 0; }}
}}
</style>
</head>
<body>
<main class="reb-page">
{"".join(body_blocks)}
</main>
</body>
</html>"""


def build_beamer_html(
    spec: dict[str, Any],
    *,
    palette_name: str | None = None,
    base_dir: Path | None = None,
) -> str:
    """将学术答辩 Beamer 规范渲染为 16:9 宽屏离线 HTML（@page 254mm × 142.875mm，支持封面/章节/两栏/公式/三线表）。"""
    pal_name = palette_name or spec.get("palette") or "academic-paper"
    theme = resolve_theme(palette_name=pal_name)
    assert theme is not None

    ink = theme["ink"]
    bg = theme["bg"]
    accent = theme["accent"]
    accent_dark = theme["semantic"].get("accent_dark", accent)
    muted = theme["semantic"].get("text_secondary", "#475569")
    border = theme["semantic"].get("border_subtle", "#CBD5E1")
    root_dir = base_dir or Path.cwd()

    def _resolve_img_src(raw_p: Any) -> str:
        s = str(raw_p or "").strip()
        if not s:
            return ""
        cand = Path(s)
        if not cand.is_absolute():
            cand = root_dir / cand
        if cand.is_file():
            return _inline_image_data_uri(cand)
        return html.escape(s)

    def _fmt_inline(text: Any) -> str:
        return _render_inline_html(str(text or ""))

    def _fmt_table_html(tbl: dict[str, Any]) -> str:
        headers = [str(h) for h in (tbl.get("headers") or tbl.get("columns") or [])]
        rows = tbl.get("rows") or []
        if not headers and rows:
            headers = [f"Col {i + 1}" for i in range(len(rows[0]))]
        if not headers:
            return ""
        cap = str(tbl.get("caption") or tbl.get("title") or "").strip()
        parts: list[str] = []
        if cap:
            parts.append(f'<div class="tbl-cap">{_fmt_inline(cap)}</div>')
        parts.append('<table class="academic-tbl"><thead><tr>')
        for h in headers:
            parts.append(f"<th>{_fmt_inline(h)}</th>")
        parts.append("</tr></thead><tbody>")
        for row in rows:
            if isinstance(row, (list, tuple)):
                parts.append("<tr>" + "".join(f"<td>{_fmt_inline(c)}</td>" for c in row[: len(headers)]) + "</tr>")
        parts.append("</tbody></table>")
        note = str(tbl.get("note") or "").strip()
        if note:
            parts.append(f'<div class="tbl-note">{_fmt_inline(note)}</div>')
        return "".join(parts)

    def _fmt_col_html(col: Any) -> str:
        if isinstance(col, str):
            return f"<p>{_fmt_inline(col)}</p>"
        if isinstance(col, list):
            return "<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in col) + "</ul>"
        if not isinstance(col, dict):
            return ""
        parts: list[str] = []
        if col.get("title") or col.get("heading"):
            parts.append(f'<h3>{_fmt_inline(col.get("title") or col.get("heading"))}</h3>')
        for p in col.get("paragraphs") or []:
            parts.append(f"<p>{_fmt_inline(p)}</p>")
        bullets = col.get("bullets") or col.get("items") or []
        if bullets:
            parts.append("<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in bullets) + "</ul>")
        eq = col.get("equation") or col.get("math")
        if eq:
            parts.append(f'<div class="eq-box">{_latex_to_math_html(str(eq).strip().strip("$"))}</div>')
        callout = col.get("callout") or col.get("theorem")
        if callout:
            if isinstance(callout, dict):
                ct = str(callout.get("title") or "Key Insight")
                cb = str(callout.get("body") or callout.get("text") or "")
            else:
                ct, cb = "Key Insight", str(callout)
            parts.append(f'<div class="callout"><div class="callout-title">{html.escape(ct)}</div><div>{_fmt_inline(cb)}</div></div>')
        if isinstance(col.get("table"), dict):
            parts.append(_fmt_table_html(col["table"]))
        fig = col.get("figure") or col.get("image")
        if fig:
            if isinstance(fig, dict):
                src = _resolve_img_src(fig.get("path") or fig.get("src"))
                cap = str(fig.get("caption") or "")
            else:
                src = _resolve_img_src(fig)
                cap = str(col.get("caption") or "")
            if src:
                parts.append(f'<figure class="slide-fig"><img src="{src}" alt="" />' + (f"<figcaption>{_fmt_inline(cap)}</figcaption>" if cap else "") + "</figure>")
        return "".join(parts)

    title_str = str(spec.get("title") or "Academic Presentation")
    subtitle_str = str(spec.get("subtitle") or "")
    authors_raw = spec.get("authors") or spec.get("author") or []
    authors_str = ", ".join(str(a).strip() for a in authors_raw if str(a).strip()) if isinstance(authors_raw, list) else str(authors_raw or "").strip()
    affil_str = str(spec.get("affiliation") or "")
    date_str = str(spec.get("date") or "")
    short_title = title_str if len(title_str) <= 48 else title_str[:45] + "..."

    # 归一化幻灯片列表（支持显式 slides 或由论文结构自动分帧）
    raw_slides = spec.get("slides")
    norm_slides: list[dict[str, Any]] = []
    if isinstance(raw_slides, list) and raw_slides:
        has_title = any(isinstance(s, dict) and str(s.get("type") or "").lower() == "title" for s in raw_slides)
        if not has_title:
            norm_slides.append({
                "type": "title",
                "title": title_str,
                "subtitle": subtitle_str,
                "authors": authors_str,
                "affiliation": affil_str,
                "date": date_str,
                "kicker": str(spec.get("venue") or spec.get("conference") or ""),
            })
        for s in raw_slides:
            if isinstance(s, dict):
                norm_slides.append(s)
    else:
        norm_slides.append({
            "type": "title",
            "title": title_str,
            "subtitle": subtitle_str,
            "authors": authors_str,
            "affiliation": affil_str,
            "date": date_str,
            "kicker": str(spec.get("journal") or spec.get("venue") or "Research Presentation"),
        })
        if spec.get("abstract"):
            norm_slides.append({
                "type": "content",
                "title": "Abstract & Contributions",
                "callout": {"title": "Overview", "body": str(spec["abstract"])},
            })
        for sec in spec.get("sections") or []:
            if isinstance(sec, dict):
                norm_slides.append({
                    "type": "content",
                    "title": str(sec.get("heading") or "Section"),
                    "bullets": list(sec.get("paragraphs") or [])[:4],
                    "equations": list(sec.get("equations") or [])[:2],
                    "table": (sec.get("tables") or [None])[0],
                })
        if spec.get("references"):
            norm_slides.append({"type": "references", "title": "References", "references": spec["references"]})

    total_n = max(len(norm_slides), 1)
    slide_html_blocks: list[str] = []

    for idx_s, sl in enumerate(norm_slides, start=1):
        stype = str(sl.get("type") or "content").strip().lower()
        pct = max(5.0, min(100.0, 100.0 * idx_s / total_n))
        stitle = str(sl.get("title") or sl.get("heading") or "")
        ssub = str(sl.get("subtitle") or "")

        if stype == "title":
            t_val = stitle or title_str
            sub_val = ssub or subtitle_str
            au_raw = sl.get("authors")
            au_val = (", ".join(au_raw) if isinstance(au_raw, list) else str(au_raw)) if au_raw else authors_str
            af_val = str(sl.get("affiliation") or affil_str)
            dt_val = str(sl.get("date") or date_str)
            kicker = str(sl.get("kicker") or sl.get("venue") or "")
            slide_html_blocks.append(
                '<section class="slide slide-cover">'
                + (f'<div class="cover-kicker">{html.escape(kicker)}</div>' if kicker else "")
                + f'<h1 class="cover-title">{_fmt_inline(t_val)}</h1>'
                + (f'<div class="cover-sub">{_fmt_inline(sub_val)}</div>' if sub_val else "")
                + '<div class="cover-rule"></div>'
                + (f'<div class="cover-meta">{html.escape(au_val)}</div>' if au_val else "")
                + (f'<div class="cover-affil">{html.escape(af_val)}</div>' if af_val else "")
                + (f'<div class="cover-date">{html.escape(dt_val)}</div>' if dt_val else "")
                + "</section>"
            )
            continue

        if stype == "section":
            kicker = str(sl.get("number") or sl.get("kicker") or f"SECTION {idx_s:02d}")
            slide_html_blocks.append(
                '<section class="slide slide-section">'
                + f'<div class="sec-kicker">{html.escape(kicker)}</div>'
                + f'<h2 class="sec-title">{_fmt_inline(stitle or f"Section {idx_s}")}</h2>'
                + '<div class="cover-rule"></div>'
                + (f'<div class="sec-sub">{_fmt_inline(ssub)}</div>' if ssub else "")
                + "</section>"
            )
            continue

        body_html_parts: list[str] = []
        if stype == "two-column":
            lw = float(sl.get("left_width", 0.48)) * 100.0
            rw = max(25.0, 96.0 - lw)
            body_html_parts.append(
                f'<div class="two-col" style="grid-template-columns:{lw:.1f}fr {rw:.1f}fr;">'
                f'<div class="col">{_fmt_col_html(sl.get("left"))}</div>'
                f'<div class="col">{_fmt_col_html(sl.get("right"))}</div>'
                "</div>"
            )
        elif stype == "table":
            tbl_obj = sl.get("table") if isinstance(sl.get("table"), dict) else sl
            body_html_parts.append(_fmt_table_html(tbl_obj))
            if sl.get("bullets"):
                body_html_parts.append('<ul class="compact-list">' + "".join(f"<li>{_fmt_inline(b)}</li>" for b in sl["bullets"]) + "</ul>")
        elif stype == "figure":
            fig_obj = sl.get("figure") if isinstance(sl.get("figure"), dict) else sl
            src = _resolve_img_src(fig_obj.get("path") or fig_obj.get("src") or sl.get("image"))
            cap = str(fig_obj.get("caption") or sl.get("caption") or "")
            if src:
                body_html_parts.append(f'<figure class="slide-fig slide-fig-full"><img src="{src}" alt="" />' + (f"<figcaption>{_fmt_inline(cap)}</figcaption>" if cap else "") + "</figure>")
        elif stype == "references":
            refs = sl.get("references") or spec.get("references") or []
            bib_res = gbt7714.format_bibliography(refs, style="numeric")
            body_html_parts.append('<ol class="ref-list">' + "".join(f"<li>{html.escape(str(it.get('text') or it.get('full_text') or ''))}</li>" for it in (bib_res.get("items") or [])[:12]) + "</ol>")
        else:
            for p in sl.get("paragraphs") or []:
                body_html_parts.append(f"<p>{_fmt_inline(p)}</p>")
            bullets = sl.get("bullets") or sl.get("items") or []
            if bullets:
                body_html_parts.append("<ul>" + "".join(f"<li>{_fmt_inline(b)}</li>" for b in bullets) + "</ul>")
            for eq in sl.get("equations") or ([] if not sl.get("equation") else [sl["equation"]]):
                eq_s = str(eq.get("latex") if isinstance(eq, dict) else eq).strip().strip("$")
                if eq_s:
                    body_html_parts.append(f'<div class="eq-box">{_latex_to_math_html(eq_s)}</div>')
            callout = sl.get("callout") or sl.get("theorem")
            if callout:
                if isinstance(callout, dict):
                    ct = str(callout.get("title") or "Key Insight")
                    cb = str(callout.get("body") or callout.get("text") or "")
                else:
                    ct, cb = "Key Insight", str(callout)
                body_html_parts.append(f'<div class="callout"><div class="callout-title">{html.escape(ct)}</div><div>{_fmt_inline(cb)}</div></div>')
            if isinstance(sl.get("table"), dict):
                body_html_parts.append(_fmt_table_html(sl["table"]))

        slide_html_blocks.append(
            '<section class="slide">'
            '<header class="slide-hdr">'
            f'<div class="slide-title">{_fmt_inline(stitle or f"Slide {idx_s}")}</div>'
            + (f'<div class="slide-sub">{_fmt_inline(ssub)}</div>' if ssub else "")
            + f'<div class="progress-track"><div class="progress-fill" style="width:{pct:.1f}%"></div></div>'
            "</header>"
            f'<main class="slide-body">{"".join(body_html_parts)}</main>'
            '<footer class="slide-ftr">'
            f'<span>{html.escape(short_title)}</span>'
            f'<span class="slide-num">{idx_s} / {total_n}</span>'
            "</footer>"
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>{html.escape(title_str)}</title>
<style>
@page {{ size: 254mm 142.875mm; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #FFFFFF; color: {ink}; font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", "Segoe UI", Arial, sans-serif; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
.slide {{ position: relative; width: 254mm; height: 142.875mm; padding: 11mm 15mm 10mm 15mm; display: flex; flex-direction: column; justify-content: space-between; overflow: hidden; page-break-after: always; break-after: page; background: #FFFFFF; }}
.slide:last-child {{ page-break-after: auto; break-after: auto; }}
.slide-cover, .slide-section {{ justify-content: center; padding: 18mm 22mm; background: linear-gradient(135deg, #FFFFFF 0%, {bg} 100%); }}
.cover-kicker, .sec-kicker {{ font-size: 9pt; font-weight: 700; letter-spacing: 0.12em; text-transform: uppercase; color: {accent}; margin-bottom: 6pt; }}
.cover-title {{ font-size: 24pt; font-weight: 700; line-height: 1.22; color: {ink}; margin: 0 0 8pt 0; }}
.cover-sub, .sec-sub {{ font-size: 13pt; color: {muted}; margin: 0 0 12pt 0; }}
.cover-rule {{ width: 58mm; height: 2.2pt; background: {accent}; margin: 10pt 0 14pt 0; }}
.cover-meta {{ font-size: 12pt; font-weight: 600; color: {ink}; margin-bottom: 4pt; }}
.cover-affil, .cover-date {{ font-size: 10pt; color: {muted}; margin-bottom: 3pt; }}
.sec-title {{ font-size: 22pt; font-weight: 700; color: {accent_dark}; margin: 0; }}
.slide-hdr {{ flex: 0 0 auto; margin-bottom: 7mm; }}
.slide-title {{ font-size: 17pt; font-weight: 700; color: {ink}; line-height: 1.2; }}
.slide-sub {{ font-size: 9.5pt; color: {muted}; margin-top: 2pt; }}
.progress-track {{ width: 100%; height: 2.8pt; background: #D7DCE3; margin-top: 6pt; border-radius: 2pt; overflow: hidden; }}
.progress-fill {{ height: 100%; background: {accent}; }}
.slide-body {{ flex: 1 1 auto; font-size: 11pt; line-height: 1.52; overflow: hidden; }}
.slide-body p {{ margin: 0 0 7pt 0; }}
.slide-body ul {{ margin: 4pt 0 8pt 16pt; padding: 0; }}
.slide-body li {{ margin-bottom: 5.5pt; line-break: strict; }}
.slide-body h3 {{ font-size: 11.5pt; color: {accent_dark}; margin: 0 0 6pt 0; }}
.two-col {{ display: grid; gap: 10mm; align-items: start; }}
.callout {{ border-left: 3pt solid {accent}; background: {bg}; padding: 8pt 11pt; margin: 7pt 0; border-radius: 0 4pt 4pt 0; }}
.callout-title {{ font-size: 9.5pt; font-weight: 700; color: {accent_dark}; margin-bottom: 3pt; }}
.eq-box {{ text-align: center; font-family: "Cambria Math", "STIX Two Math", Georgia, "Times New Roman", serif; font-size: 12.5pt; line-height: 1.9; margin: 9pt 0; padding: 9pt 12pt; background: {bg}; border-radius: 4pt; }}
.math-frac {{ display: inline-flex; flex-direction: column; align-items: stretch; vertical-align: middle; margin: 0 0.18em; font-size: 0.88em; line-height: 1.15; text-align: center; }}
.math-frac .math-num {{ border-bottom: 1.1px solid currentColor; padding: 0 0.28em 0.12em; width: 100%; }}
.math-frac .math-den {{ padding: 0.12em 0.28em 0; width: 100%; }}
.math-bigop {{ display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; margin: 0 0.14em; line-height: 1.0; }}
.math-bigop .math-op-sym {{ font-size: 1.38em; line-height: 1.0; }}
.math-bigop .math-op-sub {{ font-size: 0.62em; line-height: 1.1; margin-top: 0.1em; }}
.math-delim {{ font-size: 1.45em; vertical-align: middle; font-weight: 300; margin: 0 0.08em; }}
.math-rm {{ font-style: normal; }}
.eq-box sub, .eq-box sup {{ font-size: 0.72em; line-height: 0; }}
.tbl-cap {{ font-size: 10pt; font-weight: 700; color: {accent_dark}; text-align: center; margin: 4pt 0 8pt 0; }}
.academic-tbl {{ width: auto; min-width: 76%; max-width: 96%; margin: 4pt auto 8pt; border-collapse: collapse; font-size: 10pt; border-top: 1.8pt solid {ink}; border-bottom: 1.8pt solid {ink}; font-variant-numeric: tabular-nums; }}
.academic-tbl th {{ text-align: left; padding: 6.5pt 14pt; border-bottom: 0.9pt solid {ink}; font-weight: 700; color: {ink}; }}
.academic-tbl td {{ padding: 6pt 14pt; color: {ink}; }}
.academic-tbl th:not(:first-child), .academic-tbl td:not(:first-child) {{ text-align: center; }}
.tbl-note {{ font-size: 8.5pt; color: {muted}; text-align: center; margin-top: 4pt; }}
.slide-fig {{ margin: 4pt 0; text-align: center; }}
.slide-fig img {{ max-width: 100%; max-height: 74mm; object-fit: contain; }}
.slide-fig-full img {{ max-height: 86mm; }}
.slide-fig figcaption {{ font-size: 8.5pt; color: {muted}; margin-top: 4pt; }}
.ref-list {{ font-size: 8.5pt; line-height: 1.42; margin: 0 0 0 16pt; padding: 0; }}
.ref-list li {{ margin-bottom: 4pt; }}
.slide-ftr {{ flex: 0 0 auto; display: flex; justify-content: space-between; align-items: center; font-size: 8pt; color: {muted}; border-top: 0.5pt solid {border}; padding-top: 4pt; }}
.slide-num {{ font-weight: 700; color: {accent_dark}; }}
</style>
</head>
<body>
{"".join(slide_html_blocks)}
</body>
</html>"""
