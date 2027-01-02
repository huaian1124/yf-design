"""yf-design v4.5.0 学术会议展板（A0/A1/NeurIPS/CVPR/ICLR）与顶刊图形摘要（Elsevier/Cell/Nature/ACS）出版级渲染引擎。

零新增外部依赖，全面复用仓库内 OKLCH 色板、离线公式排版、ISO 矢量二维码、科研统计图表与无头 Chromium 精确物理尺寸渲染。
"""
from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, import_pymupdf, open_browser
import palette as palette_mod

_LAZY_EXPORTS: tuple[str, ...] = (
    "prepare_runtime_spec",
    "aesthetic_audit",
    "figure_chart",
    "gbt7714",
    "paper_ingest",
    "pdf_builder",
    "qr_svg",
)


def __getattr__(name: str) -> Any:
    """PEP 562 lazy re-export for heavy sibling modules and runtime spec helper."""
    if name == "prepare_runtime_spec":
        from _spec_schema import prepare_runtime_spec as _val
    elif name in _LAZY_EXPORTS:
        import importlib
        _val = importlib.import_module(name)
    else:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    globals()[name] = _val
    return _val

# 6 套顶会精确物理毫米尺寸预设
CONFERENCE_PRESETS: dict[str, dict[str, Any]] = {
    "a0-landscape": {
        "width_mm": 1189.0,
        "height_mm": 841.0,
        "columns": 3,
        "desc": "ISO A0 横版三栏学术展板（1189 × 841 mm）",
    },
    "a0-portrait": {
        "width_mm": 841.0,
        "height_mm": 1189.0,
        "columns": 2,
        "desc": "ISO A0 竖版双栏学术展板（841 × 1189 mm）",
    },
    "a1-landscape": {
        "width_mm": 841.0,
        "height_mm": 594.0,
        "columns": 3,
        "desc": "ISO A1 横版三栏学术展板（841 × 594 mm）",
    },
    "neurips": {
        "width_mm": 1219.2,
        "height_mm": 914.4,
        "columns": 3,
        "desc": "NeurIPS / ICML 标准横版展板（48 × 36 in / 1219 × 914 mm）",
    },
    "cvpr": {
        "width_mm": 1219.2,
        "height_mm": 914.4,
        "columns": 3,
        "desc": "CVPR 标准横版三栏视觉展板（48 × 36 in）",
    },
    "iclr": {
        "width_mm": 1189.0,
        "height_mm": 841.0,
        "columns": 3,
        "desc": "ICLR 现代极简三栏展板（1189 × 841 mm）",
    },
}

# 4 套顶刊图形摘要硬性像素规范（全部以 300 DPI 写入 PNG 元数据并同比例导出 1 页矢量 PDF）
GA_PRESETS: dict[str, dict[str, Any]] = {
    "elsevier": {
        "width_px": 1328,
        "height_px": 531,
        "dpi": 300,
        "layout": "horizontal",
        "desc": "Elsevier 标准图形摘要（1328 × 531 px，5:2，300 DPI）",
    },
    "cell": {
        "width_px": 1200,
        "height_px": 1200,
        "dpi": 300,
        "layout": "square",
        "desc": "Cell Press 标准方形图形摘要（1200 × 1200 px，1:1，300 DPI）",
    },
    "nature": {
        "width_px": 1920,
        "height_px": 1080,
        "dpi": 300,
        "layout": "horizontal",
        "desc": "Nature / Science 宽屏图形摘要（1920 × 1080 px，16:9，300 DPI）",
    },
    "acs": {
        "width_px": 1650,
        "height_px": 825,
        "dpi": 300,
        "layout": "horizontal",
        "desc": "ACS TOC Graphic 图形摘要（1650 × 825 px，2:1，300 DPI）",
    },
}

_INLINE_RICH_RE = re.compile(
    r"(?P<code_tok>`[^`\n]+`)"
    r"|(?P<math_tok>\$(?!\s)([^$\n]+?)(?<!\s)\$)"
    r"|(?P<bold_tok>\*\*[^*\n]+?\*\*)"
    r"|(?P<italic_tok>(?<!\*)\*[^*\n]+?\*(?!\*))"
)

_IMAGE_MIMES: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".svg": "image/svg+xml",
}


def _render_rich_text(text: str) -> str:
    """将正文/要点中的行内公式 $...$、加粗、斜体与行内代码离线转为安全 HTML。"""
    raw = str(text or "")
    out: list[str] = []
    pos = 0
    for m in _INLINE_RICH_RE.finditer(raw):
        if m.start() > pos:
            out.append(html.escape(raw[pos : m.start()]))
        if m.group("code_tok"):
            code_txt = m.group("code_tok")[1:-1]
            out.append(f'<code class="inline-code">{html.escape(code_txt)}</code>')
        elif m.group("math_tok"):
            import pdf_builder

            expr = m.group("math_tok")[1:-1]
            math_html = pdf_builder._render_math_tokens(html.escape(expr))
            out.append(f'<span class="math-inline">{math_html}</span>')
        elif m.group("bold_tok"):
            inner = m.group("bold_tok")[2:-2]
            out.append(f"<strong>{html.escape(inner)}</strong>")
        elif m.group("italic_tok"):
            inner = m.group("italic_tok")[1:-1]
            out.append(f"<em>{html.escape(inner)}</em>")
        pos = m.end()
    if pos < len(raw):
        out.append(html.escape(raw[pos:]))
    return "".join(out)


def _render_display_math(expr: str) -> str:
    """调用 pdf_builder 离线公式引擎渲染块级 LaTeX 数学表达式（自动剥离 \\label{...}）。"""
    import pdf_builder

    cleaned = str(expr or "").strip()
    if cleaned.startswith("$$") and cleaned.endswith("$$") and len(cleaned) >= 4:
        cleaned = cleaned[2:-2].strip()
    elif cleaned.startswith("$") and cleaned.endswith("$") and len(cleaned) >= 2:
        cleaned = cleaned[1:-1].strip()
    cleaned = re.sub(r"\\label\{[^}]+\}", "", cleaned).strip()
    return pdf_builder._render_math_tokens(html.escape(cleaned))


def _encode_image_data_uri(path: Path) -> str:
    """将本地图片编码为离线 Base64 Data URI，保障单文件 HTML 零外链。"""
    import base64

    mime = _IMAGE_MIMES.get(path.suffix.lower(), "image/png")
    b64 = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{mime};base64,{b64}"


def _resolve_banner_bg(theme: dict[str, Any]) -> tuple[str, str]:
    """确保横幅顶栏深底白字 WCAG 对比度严格 >= 7:1（零 Tailwind 色值）。"""
    candidates = [
        theme["accent_scale"].get("800", theme["accent"]),
        theme["accent_scale"].get("900", theme["accent"]),
        theme["accent"],
        theme["neutral_scale"].get("900", "#1A1C20"),
    ]
    white = "#FFFFFF"
    for bg in candidates:
        if palette_mod.contrast_ratio(palette_mod._parse_hex(white), palette_mod._parse_hex(bg)) >= 7.0:
            return bg, white
    # 若色板偏亮，按主色色相压低 OKLCH 亮度至稳定满足 >= 7:1
    _, c, h = palette_mod.hex_to_oklch(theme["accent"])
    for lum in (0.34, 0.28, 0.22):
        bg = palette_mod.nudge_away_from_tailwind(palette_mod.oklch_to_hex(lum, min(c, 0.11), h))
        if palette_mod.contrast_ratio(palette_mod._parse_hex(white), palette_mod._parse_hex(bg)) >= 7.0:
            return bg, white
    return "#162A3E", white


def _render_qr_inline_svg(url: str, *, palette_name: str, fg_hex: str) -> str:
    """复用 qr_svg 生成高对比白底安全静区矢量 QR 码并内联为 SVG 字符串。"""
    import tempfile
    import qr_svg

    with tempfile.TemporaryDirectory(prefix="yf-ap-qr-") as td:
        tmp_svg = Path(td) / "qr.svg"
        qr_svg.generate_qr_svg(
            url,
            tmp_svg,
            fg=fg_hex,
            bg="#FFFFFF",
            palette_name=palette_name,
            ec_level="M",
            quiet_zone=4,
            module_px=6,
        )
        raw = tmp_svg.read_text(encoding="utf-8")
    raw = re.sub(r"^<\?xml[^>]*\?>\s*", "", raw.strip())
    return raw


def _render_inline_chart(
    chart_spec: dict[str, Any],
    *,
    palette_name: str,
    tmp_dir: Path,
    idx: int,
) -> str:
    """现场调用 figure_chart 以 300 DPI 渲染内联科研图表并返回 Base64 Data URI。"""
    import figure_chart

    out_base = tmp_dir / f"inline_chart_{idx:02d}"
    res = figure_chart.render_figure(
        chart_spec,
        out_base,
        formats=("png",),
        dpi=300,
        palette_name=palette_name,
    )
    png_path = Path(res["outputs"]["png"])
    return _encode_image_data_uri(png_path)


def _math_and_base_css() -> str:
    """返回与 pdf_builder 一致的离线公式排版与三线表基础样式。"""
    return """
.math-inline { font-style: italic; font-family: 'Cambria Math', 'STIX Two Math', 'Times New Roman', serif; padding-right: 0.06em; white-space: nowrap; }
.math-inline sub, .math-inline sup { line-height: 0; font-size: 0.72em; }
.math-rm { font-style: normal; }
.m-num { font-style: normal; }
.math-delim { display: inline-flex; align-items: center; font-style: normal; font-size: 1.55em; line-height: 1; vertical-align: middle; margin: 0 0.03em; }
.math-bf { font-style: normal; font-weight: 700; }
.math-cal { font-style: italic; font-family: 'Cambria Math', 'STIX Two Math', 'Segoe UI Symbol', 'Times New Roman', serif; }
.math-frac { display: inline-flex; flex-direction: column; align-items: stretch; vertical-align: middle; margin: 0 0.16em; font-size: 0.88em; line-height: 1.12; text-align: center; }
.math-frac .math-num { border-bottom: 1.2px solid currentColor; padding: 0 0.24em 0.08em; width: 100%; }
.math-frac .math-den { padding: 0.08em 0.24em 0; width: 100%; }
.math-op { display: inline-flex; flex-direction: column; align-items: center; vertical-align: middle; line-height: 1.0; margin: 0 0.14em; font-style: normal; }
.math-op-sym { font-size: 1.32em; line-height: 1.05; font-style: normal; }
.math-op-upper, .math-op-lower { font-size: 0.65em; line-height: 1.08; }
.math-sqrt { display: inline-flex; align-items: baseline; }
.math-sqrt::before { content: "\\221A"; font-style: normal; margin-right: 0.05em; }
.math-sqrt .math-radicand { border-top: 1.1px solid currentColor; padding: 0.04em 0.16em 0; }
.inline-code { font-family: 'Consolas', 'Courier New', monospace; font-size: 0.88em; background: rgba(26, 28, 32, 0.07); padding: 0.06em 0.28em; border-radius: 4px; }
"""


def _truncate_text(text: str, max_chars: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(s) <= max_chars:
        return s
    cut = s[: max_chars - 1].rstrip(" ,;，；、。")
    return cut + "…"


_SUPERSCRIPT_TRANS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_MD_REF_TOKEN_RE = re.compile(
    r"(?P<cite>\[@[A-Za-z0-9_:\-.;\s@]+\])"
    r"|@(?P<xref>(?:fig|tab|eq|thm|lem|alg|note):[A-Za-z0-9_:\-]+)"
    r"|\[\^(?P<fn>[^\]]+)\]"
)
_REF_PREFIX_RE = re.compile(r"^\s*(?:\[\d+\]|\d+[.)、])\s*")


def _strip_ref_number_prefix(ref_text: str) -> str:
    """剥离参考文献条目开头自带的 [1] 或 1. 编号前缀，杜绝 <ol> 双重编号。"""
    return _REF_PREFIX_RE.sub("", str(ref_text or "").strip()).strip()


def _assign_columns_monotonic(cards: list[dict[str, Any]], ncols: int) -> list[list[dict[str, Any]]]:
    """按列优先单调顺序并依据视觉高度权重做动态规划均衡切分，绝不出现跨栏倒置。"""
    cols: list[list[dict[str, Any]]] = [[] for _ in range(max(0, ncols))]
    n = len(cards)
    if n == 0 or ncols <= 0:
        return cols
    if ncols == 1:
        cols[0] = list(cards)
        return cols
    if n <= ncols:
        for i, card in enumerate(cards):
            cols[i].append(card)
        return cols

    weights = [_estimate_section_weight(c) for c in cards]
    prefix = [0.0] * (n + 1)
    for i, w in enumerate(weights):
        prefix[i + 1] = prefix[i] + w

    # dp[k][i] = (max_col_w, min_col_w, split_idx) 表示前 i 张卡片划分为 k 个非空连续栏的最优解
    inf = float("inf")
    dp: list[list[tuple[float, float, int]]] = [
        [(inf, 0.0, 0) for _ in range(n + 1)]
        for _ in range(ncols + 1)
    ]
    for i in range(1, n + 1):
        w = prefix[i]
        dp[1][i] = (w, w, 0)

    for k in range(2, ncols + 1):
        for i in range(k, n + 1):
            best_score = (inf, inf)
            best_state = (inf, 0.0, k - 1)
            for j in range(k - 1, i):
                prev_max, prev_min, _ = dp[k - 1][j]
                seg_w = prefix[i] - prefix[j]
                cand_max = max(prev_max, seg_w)
                cand_min = min(prev_min, seg_w)
                score = (cand_max, cand_max - cand_min)
                if score < best_score:
                    best_score = score
                    best_state = (cand_max, cand_min, j)
            dp[k][i] = best_state

    dp_max, dp_min, _ = dp[ncols][n]
    if dp_max / max(dp_min, 1.0) > 1.75:
        # 遇到“短-巨长-短”等导致连续切分严重失衡（>1.75x）的版式时，退化为 Z 序最矮栏贪心均衡，消除半栏巨白
        greedy_cols: list[list[dict[str, Any]]] = [[] for _ in range(ncols)]
        greedy_w = [0.0] * ncols
        for card, w in zip(cards, weights):
            target_c = min(range(ncols), key=lambda idx: (greedy_w[idx], idx))
            greedy_cols[target_c].append(card)
            greedy_w[target_c] += w
        if max(greedy_w) < dp_max - 1e-6:
            return greedy_cols

    bounds: list[tuple[int, int]] = []
    cur_i = n
    for k in range(ncols, 0, -1):
        _, _, split_j = dp[k][cur_i]
        bounds.append((split_j, cur_i))
        cur_i = split_j
    bounds.reverse()

    for c_idx, (st, ed) in enumerate(bounds):
        cols[c_idx] = list(cards[st:ed])
    return cols


def _estimate_section_weight(sec: dict[str, Any]) -> float:
    """估算单张展板卡片的垂直视觉高度权重，用于自适应排版密度缩放。"""
    w = 2.0
    w += sum(max(1.0, len(str(p)) / 95.0) for p in sec.get("paragraphs", []))
    w += len(sec.get("bullets", [])) * 0.85
    w += len(sec.get("equations", [])) * 1.8
    w += sum(2.8 + len(t.get("rows", [])) * 0.65 for t in sec.get("tables", []))
    w += len(sec.get("figures", [])) * 7.5
    w += sum(1.6 + min(8, len(str(cb.get("code") or "").splitlines())) * 0.35 for cb in sec.get("code_blocks", []) if isinstance(cb, dict))
    if sec.get("metrics"):
        w += 1.6
    if sec.get("takeaway"):
        w += 1.2
    return w


def spec_from_markdown(
    md_path: Path,
    *,
    venue: str = "",
    preset: str = "neurips",
) -> dict[str, Any]:
    """从单源论文 Markdown 端到端解析文献引用、交叉引用、脚注、代码块与 .chart.json 图表并提炼展板规格。"""
    import gbt7714
    import paper_ingest
    import pdf_builder

    preset_key = preset.strip().lower()
    if preset_key not in CONFERENCE_PRESETS:
        raise ValueError(f"未知展板预设 {preset!r}，可选：{', '.join(CONFERENCE_PRESETS)}")

    src_path = Path(md_path).resolve()
    md_text = src_path.read_text(encoding="utf-8-sig")
    raw_meta, _ = paper_ingest._parse_frontmatter(md_text)
    parsed = paper_ingest.parse_markdown_paper(md_text)
    base_dir = src_path.parent
    ncols = int(CONFERENCE_PRESETS[preset_key]["columns"])

    # 1. 解析外部 .bib 文献库并按正文首次出现顺序建立引文编号映射与 GB/T 7714 参考文献列表
    bib_by_key: dict[str, dict[str, Any]] = {}
    parsed_bib_entries: list[dict[str, Any]] = []
    bib_cfg = parsed.get("bibliography")
    if bib_cfg:
        bib_list = [bib_cfg] if isinstance(bib_cfg, str) else [str(x) for x in bib_cfg if x]
        bib_chunks: list[str] = []
        for raw_bp in bib_list:
            bp = Path(raw_bp)
            if not bp.is_absolute():
                bp = (base_dir / bp).resolve()
            if bp.is_file():
                bib_chunks.append(bp.read_text(encoding="utf-8-sig").strip())
        if bib_chunks:
            combined_bib = "\n\n".join(c for c in bib_chunks if c)
            parsed_bib_entries = gbt7714.parse_bibtex_entries(combined_bib)
            bib_by_key = {str(e["key"]): e for e in parsed_bib_entries if e.get("key")}

    cited_order: list[str] = []
    seen_cite_keys: set[str] = set()

    def _scan_cites_in_text(txt: Any) -> None:
        if not txt:
            return
        for m in paper_ingest._CITE_TOKEN_RE.finditer(str(txt)):
            for k in paper_ingest._extract_cite_keys_from_match(m.group(1)):
                if k not in seen_cite_keys:
                    seen_cite_keys.add(k)
                    cited_order.append(k)

    def _scan_cites_in_sec(sec_obj: dict[str, Any]) -> None:
        for p in sec_obj.get("paragraphs", []):
            _scan_cites_in_text(p)
        for b in sec_obj.get("bullets", []):
            _scan_cites_in_text(b)
        for ob in sec_obj.get("ordered_bullets", []):
            _scan_cites_in_text(ob)
        for co in sec_obj.get("callouts", []):
            if isinstance(co, dict):
                _scan_cites_in_text(co.get("title"))
                _scan_cites_in_text(co.get("body"))
        for fig in sec_obj.get("figures", []):
            if isinstance(fig, dict):
                _scan_cites_in_text(fig.get("caption"))
                for sf in fig.get("subfigures", []):
                    if isinstance(sf, dict):
                        _scan_cites_in_text(sf.get("caption"))
        for tbl in sec_obj.get("tables", []):
            if isinstance(tbl, dict):
                _scan_cites_in_text(tbl.get("caption"))
                _scan_cites_in_text(tbl.get("note"))
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _scan_cites_in_sec(sub)

    _scan_cites_in_text(parsed.get("abstract"))
    _scan_cites_in_text(parsed.get("abstract_en"))
    for sec in parsed.get("sections", []):
        if isinstance(sec, dict):
            _scan_cites_in_sec(sec)
    for fn_v in (parsed.get("footnotes") or {}).values():
        _scan_cites_in_text(fn_v)

    ordered_bib_entries: list[dict[str, Any]] = []
    cite_map: dict[str, int] = {}
    if cited_order and bib_by_key:
        for k in cited_order:
            if k in bib_by_key:
                ordered_bib_entries.append(bib_by_key[k])
                cite_map[k] = len(ordered_bib_entries)
    elif parsed_bib_entries:
        for e in parsed_bib_entries:
            ordered_bib_entries.append(e)
            if e.get("key"):
                cite_map[str(e["key"])] = len(ordered_bib_entries)
    elif cited_order:
        for k in cited_order:
            cite_map[k] = len(cite_map) + 1

    # 2. 按文档自然顺序建立交叉引用映射（@fig:/@tab:/@eq:/@thm:/@lem:/@alg:/@note:）
    xref_map: dict[str, str] = {}
    eq_num_by_label: dict[str, str] = {}
    counters_xref = {"fig": 0, "tab": 0, "eq": 0, "thm": 0, "lem": 0, "alg": 0, "note": 0}
    callout_prefix_map = {"theorem": "thm", "lemma": "lem", "algorithm": "alg", "note": "note"}
    callout_cn_map = {"thm": "定理", "lem": "引理", "alg": "算法", "note": "说明"}

    def _index_sec_xrefs(sec_obj: dict[str, Any]) -> None:
        for fig in sec_obj.get("figures", []):
            if isinstance(fig, dict):
                counters_xref["fig"] += 1
                f_no = counters_xref["fig"]
                lbl = str(fig.get("label") or "").strip()
                if lbl:
                    xref_map[lbl] = f"图 {f_no}"
                for sf_idx, sf in enumerate(fig.get("subfigures", [])):
                    if isinstance(sf, dict) and sf.get("label"):
                        sub_ch = chr(ord("a") + sf_idx)
                        xref_map[str(sf["label"]).strip()] = f"图 {f_no}({sub_ch})"
        for tbl in sec_obj.get("tables", []):
            if isinstance(tbl, dict):
                counters_xref["tab"] += 1
                lbl = str(tbl.get("label") or "").strip()
                if lbl:
                    xref_map[lbl] = f"表 {counters_xref['tab']}"
        for eq in sec_obj.get("equations", []):
            counters_xref["eq"] += 1
            eq_no = str(counters_xref["eq"])
            if isinstance(eq, dict):
                lbl = str(eq.get("label") or "").strip()
                if not lbl:
                    m_lbl = re.search(r"\\label\{([^}]+)\}", str(eq.get("latex") or eq.get("expr") or ""))
                    if m_lbl:
                        lbl = m_lbl.group(1).strip()
                if lbl:
                    xref_map[lbl] = f"式 ({eq_no})"
                    eq_num_by_label[lbl] = eq_no
        for co in sec_obj.get("callouts", []):
            if isinstance(co, dict):
                kind = str(co.get("kind") or co.get("type") or "note").strip().lower()
                pk = callout_prefix_map.get(kind, "note")
                counters_xref[pk] += 1
                lbl = str(co.get("label") or "").strip()
                if lbl:
                    xref_map[lbl] = f"{callout_cn_map[pk]} {counters_xref[pk]}"
        for sub in sec_obj.get("subsections", []):
            if isinstance(sub, dict):
                _index_sec_xrefs(sub)

    for sec in parsed.get("sections", []):
        if isinstance(sec, dict):
            _index_sec_xrefs(sec)

    # 3. 行内引文 / 交叉引用 / 脚注展开器（彻底消灭裸露 [@key]、@fig:、@tab:、@eq:、[^1]）
    raw_footnotes: dict[str, str] = {
        str(k).strip(): str(v).strip()
        for k, v in (parsed.get("footnotes") or {}).items()
        if str(k).strip() and str(v).strip()
    }
    fn_order: list[str] = []

    def _expand_md_text(text: Any) -> str:
        s = str(text or "")
        if not s:
            return ""
        out_parts: list[str] = []
        pos = 0
        for m in _MD_REF_TOKEN_RE.finditer(s):
            if m.start() > pos:
                out_parts.append(s[pos : m.start()])
            if m.group("cite"):
                inner = m.group("cite")[1:-1]
                keys = [p.strip().lstrip("@").strip() for p in inner.split(";") if p.strip().lstrip("@").strip()]
                indices = [cite_map[k] for k in keys if k in cite_map]
                if len(indices) >= 2:
                    out_parts.append(gbt7714.compress_numeric_citations(indices))
                elif len(indices) == 1:
                    out_parts.append(f"[{indices[0]}]")
                elif keys:
                    out_parts.append("[" + ", ".join(keys) + "]")
            elif m.group("xref"):
                lbl = m.group("xref")
                disp = xref_map.get(lbl)
                if disp is None:
                    # 兜底按前缀生成规范中文编号，杜绝残留裸露 @fig:/@tab:/@eq:
                    if lbl.startswith("fig:"):
                        disp = "图 1"
                    elif lbl.startswith("tab:"):
                        disp = "表 1"
                    elif lbl.startswith("eq:"):
                        disp = "式 (1)"
                    else:
                        disp = lbl.split(":", 1)[-1]
                disp = pdf_builder._dedup_xref_display(lbl, disp, "".join(out_parts))
                out_parts.append(disp)
            elif m.group("fn"):
                fid = m.group("fn").strip()
                if fid not in fn_order:
                    fn_order.append(fid)
                fn_num = str(fn_order.index(fid) + 1)
                out_parts.append(fn_num.translate(_SUPERSCRIPT_TRANS))
            pos = m.end()
        if pos < len(s):
            out_parts.append(s[pos:])
        return "".join(out_parts)

    cards: list[dict[str, Any]] = []
    idx_counter = 1

    # 摘要转为首栏研究动机卡片
    abstract_txt = _expand_md_text(parsed.get("abstract") or parsed.get("abstract_en") or "").strip()
    if abstract_txt:
        abs_card: dict[str, Any] = {
            "num": f"{idx_counter:02d}",
            "title": "研究动机与核心摘要",
            "paragraphs": [_truncate_text(abstract_txt, 260)],
        }
        kw = parsed.get("keywords") or parsed.get("keywords_en") or []
        if kw:
            abs_card["takeaway"] = "关键词：" + " · ".join(str(k) for k in kw[:5])
        cards.append(abs_card)
        idx_counter += 1

    poster_fig_counter = 0

    def _format_fig_caption(cap_text: str, fig_no: int) -> str:
        c = str(cap_text or "").strip()
        if c and not re.match(r"^(?:图|Fig\.?)\s*\d", c, re.IGNORECASE):
            has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in c)
            return f"图 {fig_no}. {c}" if has_cjk else f"Fig. {fig_no}. {c}"
        return c

    def _resolve_single_figure(fig_item: dict[str, Any], fallback_cap: str = "") -> dict[str, Any] | None:
        nonlocal poster_fig_counter
        cap = _expand_md_text(fig_item.get("caption") or fallback_cap).strip()
        if isinstance(fig_item.get("chart_spec"), dict):
            poster_fig_counter += 1
            return {"chart_spec": dict(fig_item["chart_spec"]), "caption": _format_fig_caption(cap, poster_fig_counter)}
        raw_p = str(fig_item.get("path") or "").strip()
        if not raw_p:
            return None
        fp = Path(raw_p)
        resolved = fp if fp.is_absolute() else (base_dir / fp).resolve()
        if not resolved.is_file():
            return None
        poster_fig_counter += 1
        # 自动解析 .chart.json 为内联 chart_spec，现场 300 DPI 高清渲染嵌入
        if resolved.name.lower().endswith(".chart.json"):
            chart_spec = json.loads(resolved.read_text(encoding="utf-8-sig"))
            return {"chart_spec": chart_spec, "caption": _format_fig_caption(cap, poster_fig_counter)}
        return {"path": str(resolved), "caption": _format_fig_caption(cap, poster_fig_counter)}

    def _collect_figures(raw_figs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        out_figs: list[dict[str, Any]] = []
        for fig in raw_figs:
            if not isinstance(fig, dict):
                continue
            item = _resolve_single_figure(fig)
            if item is not None:
                out_figs.append(item)
            elif fig.get("subfigures"):
                for sf in fig["subfigures"][:1]:
                    if isinstance(sf, dict):
                        sf_item = _resolve_single_figure(sf, fallback_cap=str(fig.get("caption") or ""))
                        if sf_item is not None:
                            out_figs.append(sf_item)
        return out_figs

    def _collect_equations(raw_eqs: list[Any]) -> list[dict[str, Any]]:
        out_eqs: list[dict[str, Any]] = []
        for eq in raw_eqs:
            if isinstance(eq, dict):
                raw_tex = str(eq.get("latex") or eq.get("expr") or "")
                lbl = str(eq.get("label") or "").strip()
                if not lbl:
                    m_lbl = re.search(r"\\label\{([^}]+)\}", raw_tex)
                    if m_lbl:
                        lbl = m_lbl.group(1).strip()
                clean_tex = re.sub(r"\\label\{[^}]+\}", "", raw_tex).strip()
                eq_num = str(eq.get("number") or eq_num_by_label.get(lbl) or "").strip()
                if clean_tex:
                    out_eqs.append({"latex": clean_tex, "number": eq_num})
            else:
                clean_tex = re.sub(r"\\label\{[^}]+\}", "", str(eq)).strip()
                if clean_tex:
                    out_eqs.append({"latex": clean_tex, "number": ""})
        return out_eqs

    def _collect_code_blocks(raw_codes: list[Any]) -> list[dict[str, Any]]:
        out_codes: list[dict[str, Any]] = []
        for cb in raw_codes:
            if isinstance(cb, dict):
                code_txt = str(cb.get("code") or cb.get("content") or "").strip("\n")
                if code_txt.strip():
                    out_codes.append({
                        "lang": str(cb.get("lang") or cb.get("language") or "").strip(),
                        "code": code_txt,
                        "caption": _expand_md_text(cb.get("caption") or "").strip(),
                    })
            elif isinstance(cb, str) and cb.strip():
                out_codes.append({"lang": "", "code": cb.strip("\n"), "caption": ""})
        return out_codes

    def _collect_table(tbl: dict[str, Any]) -> dict[str, Any]:
        return {
            "caption": _expand_md_text(tbl.get("caption") or "").strip(),
            "header_groups": tbl.get("header_groups"),
            "headers": [_expand_md_text(h) for h in (tbl.get("headers") or [])],
            "rows": [[_expand_md_text(c) for c in row] for row in list(tbl.get("rows", []))[:6]],
            "note": _expand_md_text(tbl.get("note") or "").strip(),
        }

    for sec in parsed.get("sections", []):
        if not isinstance(sec, dict):
            continue
        heading = re.sub(r"^\d+(?:\.\d+)*\s*", "", str(sec.get("heading") or "研究内容")).strip()

        paras: list[str] = []
        para_idx_map: dict[int, int] = {}
        for orig_i, p in enumerate(sec.get("paragraphs", [])[:2]):
            if str(p).strip():
                para_idx_map[orig_i] = len(paras)
                paras.append(_truncate_text(_expand_md_text(p), 240))

        bullets: list[str] = []
        bullet_idx_map: dict[int, int] = {}
        for orig_i, b in enumerate(sec.get("bullets", [])[:4]):
            if str(b).strip():
                bullet_idx_map[orig_i] = len(bullets)
                bullets.append(_truncate_text(_expand_md_text(b), 140))

        equations: list[dict[str, Any]] = []
        eq_idx_map: dict[int, int] = {}
        for orig_i, eq in enumerate(sec.get("equations", [])[:2]):
            collected = _collect_equations([eq])
            if collected:
                eq_idx_map[orig_i] = len(equations)
                equations.extend(collected)

        code_blocks: list[dict[str, Any]] = []
        code_idx_map: dict[int, int] = {}
        for orig_i, cb in enumerate(sec.get("code_blocks", [])[:1]):
            collected = _collect_code_blocks([cb])
            if collected:
                code_idx_map[orig_i] = len(code_blocks)
                code_blocks.extend(collected)

        tables: list[dict[str, Any]] = []
        tbl_idx_map: dict[int, int] = {}
        for orig_i, tbl in enumerate(sec.get("tables", [])[:1]):
            if isinstance(tbl, dict) and tbl.get("headers"):
                tbl_idx_map[orig_i] = len(tables)
                tables.append(_collect_table(tbl))

        figures: list[dict[str, Any]] = []
        fig_idx_map: dict[int, int] = {}
        for orig_i, fig in enumerate(sec.get("figures", [])):
            if len(figures) >= 1:
                break
            collected = _collect_figures([fig])
            if collected:
                fig_idx_map[orig_i] = len(figures)
                figures.append(collected[0])

        content_blocks: list[dict[str, Any]] = []
        raw_blocks = sec.get("blocks")
        if isinstance(raw_blocks, list) and raw_blocks:
            for blk in raw_blocks:
                if not isinstance(blk, dict):
                    continue
                btype = str(blk.get("type") or "").strip().lower()
                if btype == "paragraph":
                    oi = blk.get("index")
                    if oi in para_idx_map:
                        content_blocks.append({"type": "paragraph", "index": para_idx_map[oi]})
                elif btype == "bullets":
                    st = int(blk.get("start", 0))
                    ed = int(blk.get("end", 0))
                    mapped = [bullet_idx_map[j] for j in range(st, ed) if j in bullet_idx_map]
                    if mapped:
                        content_blocks.append({"type": "bullets", "indices": mapped})
                elif btype == "equation":
                    oi = blk.get("index")
                    if oi in eq_idx_map:
                        content_blocks.append({"type": "equation", "index": eq_idx_map[oi]})
                elif btype == "code":
                    oi = blk.get("index")
                    if oi in code_idx_map:
                        content_blocks.append({"type": "code", "index": code_idx_map[oi]})
                elif btype == "table":
                    oi = blk.get("index")
                    if oi in tbl_idx_map:
                        content_blocks.append({"type": "table", "index": tbl_idx_map[oi]})
                elif btype == "figure":
                    oi = blk.get("index")
                    if oi in fig_idx_map:
                        content_blocks.append({"type": "figure", "index": fig_idx_map[oi]})

        # 吸收子节精华，避免信息丢失且控制密度
        for sub in sec.get("subsections", [])[:3]:
            if not isinstance(sub, dict):
                continue
            sub_h = re.sub(r"^\d+(?:\.\d+)*\s*", "", str(sub.get("heading") or "")).strip()
            sub_paras = [_expand_md_text(p).strip() for p in sub.get("paragraphs", []) if str(p).strip()]
            if sub_h and sub_paras and len(bullets) < 4:
                bullets.append(f"**{sub_h}**：{_truncate_text(sub_paras[0], 115)}")
            if not equations and sub.get("equations"):
                equations.extend(_collect_equations(sub["equations"][:1]))
            if not code_blocks and sub.get("code_blocks"):
                code_blocks.extend(_collect_code_blocks(sub["code_blocks"][:1]))
            if not tables and sub.get("tables"):
                t0 = sub["tables"][0]
                if isinstance(t0, dict) and t0.get("headers"):
                    tables.append(_collect_table(t0))
            if not figures and sub.get("figures"):
                figures.extend(_collect_figures(sub["figures"])[:1])

        if not (paras or bullets or equations or tables or figures or code_blocks):
            continue

        card: dict[str, Any] = {
            "num": f"{idx_counter:02d}",
            "title": heading or f"Section {idx_counter}",
        }
        if paras:
            card["paragraphs"] = paras
        if bullets:
            card["bullets"] = bullets
        if equations:
            card["equations"] = equations
        if code_blocks:
            card["code_blocks"] = code_blocks
        if tables:
            card["tables"] = tables
        if figures:
            card["figures"] = figures
        if content_blocks:
            card["content_blocks"] = content_blocks
        cards.append(card)
        idx_counter += 1

    # 按列优先单调递增顺序分配到各栏（彻底杜绝 01/02/04/03 跨栏倒置）
    monotone_cols = _assign_columns_monotonic(cards, ncols)
    for col_idx, col_list in enumerate(monotone_cols):
        for c in col_list:
            c["col"] = col_idx

    # 4. 生成去重、无冗余前缀的 GB/T 7714 参考文献列表与展板底栏脚注/二维码
    raw_refs_src: list[Any] = ordered_bib_entries if ordered_bib_entries else list(parsed.get("references") or [])
    refs: list[str] = []
    seen_ref_norm: set[str] = set()
    for r in raw_refs_src[:6]:
        formatted = _strip_ref_number_prefix(pdf_builder._format_reference_item(r, style="numeric"))
        formatted = _truncate_text(formatted, 180)
        norm_key = formatted.lower()
        if formatted and norm_key not in seen_ref_norm:
            seen_ref_norm.add(norm_key)
            refs.append(formatted)

    collected_footnotes: list[str] = []
    for idx_fn, fid in enumerate(fn_order, start=1):
        fn_body = raw_footnotes.get(fid)
        if fn_body:
            sup_no = str(idx_fn).translate(_SUPERSCRIPT_TRANS)
            collected_footnotes.append(f"{sup_no} {_expand_md_text(fn_body)}")

    authors_list = list(parsed.get("authors") or [])
    affil_str = str(parsed.get("affiliation") or "").strip()
    contact_bits = [b for b in (" · ".join(str(a) for a in authors_list), affil_str) if b]

    qr_codes: list[dict[str, str]] = []
    for key_name, default_lbl in (("url", "Paper"), ("paper_url", "Paper"), ("repo", "Code"), ("github", "GitHub"), ("code_url", "Code")):
        val = str(raw_meta.get(key_name) or "").strip()
        if val and val.startswith(("http://", "https://")) and len(qr_codes) < 2:
            if not any(q["url"] == val for q in qr_codes):
                qr_codes.append({"url": val, "label": default_lbl})

    spec_out: dict[str, Any] = {
        "preset": preset_key,
        "palette": str(parsed.get("palette") or "academic-paper"),
        "venue": venue or f"{preset_key.upper()} Academic Poster",
        "title": str(parsed.get("title") or "未命名学术展板"),
        "subtitle": str(parsed.get("subtitle") or parsed.get("title_en") or ""),
        "authors": authors_list,
        "affiliation": affil_str,
        "header_style": "banner",
        "sections": cards,
        "references": refs,
        "footnotes": collected_footnotes,
        "contact": "  |  ".join(contact_bits),
    }
    if qr_codes:
        spec_out["qr_codes"] = qr_codes
    return spec_out


def _render_table_html(tbl: dict[str, Any], *, table_idx: int | None = None) -> str:
    """渲染出版级学术三线表（支持自动表题编号、两级分组表头、等宽数字、最优行高亮与表注）。"""
    caption = str(tbl.get("caption") or "").strip()
    if caption and table_idx is not None and not re.match(r"^(?:表|Table)\s*\d", caption, re.IGNORECASE):
        has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in caption)
        caption = f"表 {table_idx}. {caption}" if has_cjk else f"Table {table_idx}. {caption}"
    header_groups = tbl.get("header_groups") or []
    headers = tbl.get("headers") or []
    rows = tbl.get("rows") or []
    highlight_rows_raw = tbl.get("highlight_rows")
    highlight_row = tbl.get("highlight_row")
    hl_row_set: set[int] = set()
    if highlight_rows_raw is not None:
        hl_row_set = {int(x) for x in highlight_rows_raw}
    elif highlight_row is not None:
        hl_row_set = {int(highlight_row)}
    else:
        for r_idx, row in enumerate(rows):
            if not row:
                continue
            first_raw = str(row[0]).strip()
            is_wrapped_bold = bool(re.fullmatch(r"\*\*.+\*\*", first_raw))
            first_clean = first_raw.replace("**", "").strip()
            has_ours_kw = any(kw in first_clean for kw in ("Ours", "ours", "本文", "单源引擎"))
            if is_wrapped_bold or has_ours_kw:
                hl_row_set.add(r_idx)
    note = str(tbl.get("note") or "").strip()

    parts: list[str] = ['<div class="poster-table-wrap">']
    if caption:
        parts.append(f'<div class="poster-table-cap">{_render_rich_text(caption)}</div>')
    parts.append('<table class="poster-table"><thead>')
    if header_groups:
        parts.append('<tr class="grp-row">')
        for grp in header_groups:
            if isinstance(grp, dict):
                lbl = str(grp.get("label") or "")
                span = max(1, int(grp.get("span", 1)))
                cls = "grp-cell has-grp" if lbl else "grp-cell"
                parts.append(f'<th colspan="{span}" class="{cls}">{_render_rich_text(lbl)}</th>')
        parts.append("</tr>")
    if headers:
        parts.append("<tr>")
        for idx, h in enumerate(headers):
            align_cls = "num-col" if idx > 0 else "txt-col"
            parts.append(f'<th class="{align_cls}">{_render_rich_text(str(h))}</th>')
        parts.append("</tr>")
    parts.append("</thead><tbody>")
    for r_idx, row in enumerate(rows):
        is_hl = r_idx in hl_row_set
        tr_cls = ' class="hl-row row-highlight"' if is_hl else ""
        parts.append(f"<tr{tr_cls}>")
        for c_idx, cell in enumerate(row):
            align_cls = "num-col" if c_idx > 0 else "txt-col"
            parts.append(f'<td class="{align_cls}">{_render_rich_text(str(cell))}</td>')
        parts.append("</tr>")
    parts.append("</tbody></table>")
    if note:
        parts.append(f'<div class="poster-table-note">{_render_rich_text(note)}</div>')
    parts.append("</div>")
    return "".join(parts)


def _render_figure_html(
    fig: dict[str, Any],
    *,
    palette_name: str,
    tmp_dir: Path,
    counter: list[int],
    css_class: str = "poster-figure",
    fig_idx: int | None = None,
) -> str:
    """渲染单张科研插图（支持外部图片路径 Base64 内嵌或内联 chart_spec 现场 300 DPI 出图）。"""
    data_uri = ""
    if isinstance(fig.get("chart_spec"), dict):
        counter[0] += 1
        data_uri = _render_inline_chart(fig["chart_spec"], palette_name=palette_name, tmp_dir=tmp_dir, idx=counter[0])
    elif fig.get("path"):
        fp = Path(str(fig["path"]))
        if fp.is_file():
            data_uri = _encode_image_data_uri(fp)
    if not data_uri:
        return ""
    caption = str(fig.get("caption") or "").strip()
    if caption and fig_idx is not None and not re.match(r"^(?:图|Fig\.?)\s*\d", caption, re.IGNORECASE):
        has_cjk = any("\u4e00" <= ch <= "\u9fff" for ch in caption)
        caption = f"图 {fig_idx}. {caption}" if has_cjk else f"Fig. {fig_idx}. {caption}"
    cap_html = f'<figcaption class="fig-cap">{_render_rich_text(caption)}</figcaption>' if caption else ""
    return f'<figure class="{css_class}"><img src="{data_uri}" alt="{html.escape(caption)}" />{cap_html}</figure>'


def _build_poster_html(
    spec: dict[str, Any],
    *,
    preset_key: str,
    width_mm: float,
    height_mm: float,
    columns: int,
    design_w: int,
    design_h: int,
    theme: dict[str, Any],
    palette_name: str,
    tmp_dir: Path,
    density_scale: float = 1.0,
) -> tuple[str, dict[str, int]]:
    """生成离线自包含的顶会学术展板 HTML 字符串与内容元素计数。"""
    s = density_scale
    is_portrait = height_mm > width_mm
    header_style = str(spec.get("header_style") or "banner").strip().lower()
    if header_style not in ("banner", "editorial"):
        header_style = "banner"

    banner_bg, banner_fg = _resolve_banner_bg(theme)
    accent = theme["accent"]
    accent_dark = theme["accent_scale"].get("700", accent)
    accent_soft = theme["accent_scale"].get("50", "#F3F6FA")
    accent_border = theme["accent_scale"].get("200", theme["semantic"]["border_strong"])
    ink = theme["ink"]
    text_sec = theme["semantic"]["text_secondary"]
    text_muted = theme["semantic"]["text_muted"]
    border_subtle = theme["semantic"]["border_subtle"]
    surface_bg = theme["neutral_scale"].get("100", "#F4F5F7")
    card_bg = "#FFFFFF"
    fonts = theme.get("fonts") or palette_mod.FONT_PRESETS["academic"]

    # 分栏分配：若全部卡片显式指定了 col 则尊重，否则按列优先单调顺序均衡分配
    raw_sections = [sec for sec in (spec.get("sections") or []) if isinstance(sec, dict)]
    if raw_sections and all(isinstance(sec.get("col"), int) and 0 <= int(sec["col"]) < columns for sec in raw_sections):
        cols_cards: list[list[dict[str, Any]]] = [[] for _ in range(columns)]
        for sec in raw_sections:
            cols_cards[int(sec["col"])].append(sec)
    else:
        cols_cards = _assign_columns_monotonic(raw_sections, columns)

    # 内容密度自适应缩放系数：内容精简的 3-4 卡展板自动放大字号与图表，避免巨幅惨白空洞
    max_col_w = max((sum(_estimate_section_weight(sec) for sec in col) for col in cols_cards), default=10.0)
    if max_col_w <= 11.0:
        content_scale = 1.46
    elif max_col_w <= 16.0:
        content_scale = 1.36
    elif max_col_w <= 22.0:
        content_scale = 1.22
    elif max_col_w <= 28.0:
        content_scale = 1.08
    else:
        content_scale = 1.0
    s = density_scale * content_scale

    counts = {
        "card_count": len(raw_sections),
        "qr_count": 0,
        "figure_count": 0,
        "equation_count": 0,
        "table_count": 0,
    }
    chart_counter = [0]

    # 渲染多栏卡片
    cols_html_parts: list[str] = []
    for col_idx, sec_list in enumerate(cols_cards):
        card_parts: list[str] = []
        for sec in sec_list:
            num = str(sec.get("num") or "").strip()
            title = str(sec.get("title") or "").strip()
            num_badge = f'<span class="card-num">{html.escape(num)}</span>' if num else ""
            inner: list[str] = [
                f'<div class="card-head">{num_badge}<h2 class="card-title">{_render_rich_text(title)}</h2></div>',
                '<div class="card-body">',
            ]

            # KPI 指标条
            metrics = sec.get("metrics") or []
            if metrics:
                inner.append('<div class="kpi-row">')
                for met in metrics:
                    if isinstance(met, dict):
                        val = str(met.get("value") or "")
                        lbl = str(met.get("label") or "")
                        delta = str(met.get("delta") or "")
                        delta_html = f'<span class="kpi-delta">{html.escape(delta)}</span>' if delta else ""
                        inner.append(
                            f'<div class="kpi-item"><div class="kpi-val">{html.escape(val)}{delta_html}</div>'
                            f'<div class="kpi-lbl">{html.escape(lbl)}</div></div>'
                        )
                inner.append("</div>")

            sec_paras = list(sec.get("paragraphs") or [])
            sec_bullets = list(sec.get("bullets") or [])
            sec_eqs = list(sec.get("equations") or [])
            sec_codes = list(sec.get("code_blocks") or [])
            sec_tbls = list(sec.get("tables") or [])
            sec_figs = list(sec.get("figures") or [])

            def _emit_paragraph(p_val: Any) -> None:
                if str(p_val).strip():
                    inner.append(f'<p class="card-p">{_render_rich_text(str(p_val))}</p>')

            def _emit_bullets(b_list: list[Any]) -> None:
                clean_b = [str(b) for b in b_list if str(b).strip()]
                if clean_b:
                    inner.append('<ul class="card-list">')
                    for b in clean_b:
                        inner.append(f"<li>{_render_rich_text(b)}</li>")
                    inner.append("</ul>")

            def _emit_equation(eq_val: Any) -> None:
                if isinstance(eq_val, dict):
                    expr = str(eq_val.get("latex") or eq_val.get("expr") or "")
                    eq_num = str(eq_val.get("number") or "")
                else:
                    expr = str(eq_val)
                    eq_num = ""
                if expr.strip():
                    counts["equation_count"] += 1
                    num_span = f'<span class="eq-num">({html.escape(eq_num)})</span>' if eq_num else ""
                    inner.append(
                        f'<div class="eq-box"><div class="eq-expr">{_render_display_math(expr)}</div>{num_span}</div>'
                    )

            def _emit_code(cb_val: Any) -> None:
                if isinstance(cb_val, dict):
                    code_txt = str(cb_val.get("code") or cb_val.get("content") or "").strip("\n")
                    lang_lbl = str(cb_val.get("lang") or cb_val.get("language") or "CODE").strip().upper()
                else:
                    code_txt = str(cb_val or "").strip("\n")
                    lang_lbl = "CODE"
                if code_txt.strip():
                    inner.append(
                        f'<div class="poster-code-wrap">'
                        f'<div class="poster-code-head">{html.escape(lang_lbl)}</div>'
                        f'<pre class="poster-code-pre"><code>{html.escape(code_txt)}</code></pre>'
                        f"</div>"
                    )

            def _emit_table(tbl_val: Any) -> None:
                if isinstance(tbl_val, dict) and (tbl_val.get("headers") or tbl_val.get("rows")):
                    counts["table_count"] += 1
                    inner.append(_render_table_html(tbl_val, table_idx=counts["table_count"]))

            def _emit_figure(fig_val: Any) -> None:
                if isinstance(fig_val, dict):
                    fig_html = _render_figure_html(
                        fig_val,
                        palette_name=palette_name,
                        tmp_dir=tmp_dir,
                        counter=chart_counter,
                        css_class="poster-figure",
                        fig_idx=counts["figure_count"] + 1,
                    )
                    if fig_html:
                        counts["figure_count"] += 1
                        inner.append(fig_html)

            c_blocks = sec.get("content_blocks")
            if isinstance(c_blocks, list) and c_blocks:
                used_p: set[int] = set()
                used_b: set[int] = set()
                used_eq: set[int] = set()
                used_cb: set[int] = set()
                used_tbl: set[int] = set()
                used_fig: set[int] = set()

                for blk in c_blocks:
                    if not isinstance(blk, dict):
                        continue
                    btype = str(blk.get("type") or "").strip().lower()
                    if btype == "paragraph":
                        bi = blk.get("index")
                        if isinstance(bi, int) and 0 <= bi < len(sec_paras) and bi not in used_p:
                            used_p.add(bi)
                            _emit_paragraph(sec_paras[bi])
                    elif btype == "bullets":
                        b_indices = [
                            bi for bi in (blk.get("indices") or [])
                            if isinstance(bi, int) and 0 <= bi < len(sec_bullets) and bi not in used_b
                        ]
                        if b_indices:
                            used_b.update(b_indices)
                            _emit_bullets([sec_bullets[bi] for bi in b_indices])
                    elif btype == "equation":
                        bi = blk.get("index")
                        if isinstance(bi, int) and 0 <= bi < len(sec_eqs) and bi not in used_eq:
                            used_eq.add(bi)
                            _emit_equation(sec_eqs[bi])
                    elif btype == "code":
                        bi = blk.get("index")
                        if isinstance(bi, int) and 0 <= bi < len(sec_codes) and bi not in used_cb:
                            used_cb.add(bi)
                            _emit_code(sec_codes[bi])
                    elif btype == "table":
                        bi = blk.get("index")
                        if isinstance(bi, int) and 0 <= bi < len(sec_tbls) and bi not in used_tbl:
                            used_tbl.add(bi)
                            _emit_table(sec_tbls[bi])
                    elif btype == "figure":
                        bi = blk.get("index")
                        if isinstance(bi, int) and 0 <= bi < len(sec_figs) and bi not in used_fig:
                            used_fig.add(bi)
                            _emit_figure(sec_figs[bi])

                # 兜底输出未收录在 content_blocks 中的剩余元素（例如从子节吸收的要点/图表）
                for idx_p, p in enumerate(sec_paras):
                    if idx_p not in used_p:
                        _emit_paragraph(p)
                rem_bullets = [sec_bullets[idx_b] for idx_b in range(len(sec_bullets)) if idx_b not in used_b]
                if rem_bullets:
                    _emit_bullets(rem_bullets)
                for idx_eq, eq in enumerate(sec_eqs):
                    if idx_eq not in used_eq:
                        _emit_equation(eq)
                for idx_cb, cb in enumerate(sec_codes):
                    if idx_cb not in used_cb:
                        _emit_code(cb)
                for idx_tbl, tbl in enumerate(sec_tbls):
                    if idx_tbl not in used_tbl:
                        _emit_table(tbl)
                for idx_fig, fig in enumerate(sec_figs):
                    if idx_fig not in used_fig:
                        _emit_figure(fig)
            else:
                for p in sec_paras:
                    _emit_paragraph(p)
                _emit_bullets(sec_bullets)
                for eq in sec_eqs:
                    _emit_equation(eq)
                for cb in sec_codes:
                    _emit_code(cb)
                for tbl in sec_tbls:
                    _emit_table(tbl)
                for fig in sec_figs:
                    _emit_figure(fig)

            # 核心结论条
            takeaway = str(sec.get("takeaway") or "").strip()
            if takeaway:
                inner.append(f'<div class="takeaway-box">{_render_rich_text(takeaway)}</div>')

            inner.append("</div>")
            card_parts.append(f'<section class="poster-card">{"".join(inner)}</section>')
        cols_html_parts.append(f'<div class="poster-col" data-col="{col_idx}">{"".join(card_parts)}</div>')

    # 顶栏
    venue = str(spec.get("venue") or "").strip()
    title_txt = str(spec.get("title") or "Academic Conference Poster").strip()
    subtitle_txt = str(spec.get("subtitle") or "").strip()
    authors_raw = spec.get("authors") or []
    authors_txt = "  ·  ".join(str(a) for a in authors_raw) if isinstance(authors_raw, list) else str(authors_raw)
    affiliation_txt = str(spec.get("affiliation") or "").strip()
    badge_txt = str(spec.get("badge") or spec.get("institution_badge") or "").strip()
    logo_svg = str(spec.get("logo_svg") or "").strip()

    venue_html = f'<div class="venue-pill">{html.escape(venue)}</div>' if venue else ""
    subtitle_html = f'<div class="poster-subtitle">{_render_rich_text(subtitle_txt)}</div>' if subtitle_txt else ""
    authors_html = f'<div class="poster-authors">{html.escape(authors_txt)}</div>' if authors_txt else ""
    affil_html = f'<div class="poster-affil">{html.escape(affiliation_txt)}</div>' if affiliation_txt else ""

    right_brand_html = ""
    if logo_svg.startswith("<svg"):
        right_brand_html = f'<div class="header-brand">{logo_svg}</div>'
    elif badge_txt:
        right_brand_html = f'<div class="header-brand"><div class="brand-badge">{html.escape(badge_txt)}</div></div>'

    # 底栏：精简参考文献（剥离自带 [1]/1. 前缀杜绝双重编号）+ 脚注 + 联系方式 + 1-2 枚矢量 QR 码
    refs = [
        _strip_ref_number_prefix(r)
        for r in (spec.get("references") or [])
        if _strip_ref_number_prefix(r)
    ]
    footnotes_list = [str(f).strip() for f in (spec.get("footnotes") or []) if str(f).strip()]
    contact_txt = str(spec.get("contact") or "").strip()
    funding_txt = str(spec.get("funding") or "").strip()
    qr_items = [q for q in (spec.get("qr_codes") or []) if isinstance(q, dict) and str(q.get("url") or "").strip()][:2]

    refs_html = ""
    if refs:
        li_refs = "".join(f"<li>{_render_rich_text(r)}</li>" for r in refs[:6])
        refs_html = f'<div class="footer-refs"><div class="footer-label">References</div><ol>{li_refs}</ol></div>'

    footnotes_html = ""
    if footnotes_list:
        fn_items = "".join(f'<div class="footer-fn-item">{_render_rich_text(fn)}</div>' for fn in footnotes_list[:4])
        footnotes_html = f'<div class="footer-footnotes">{fn_items}</div>'

    meta_bits = [b for b in (contact_txt, funding_txt) if b]
    meta_html = (
        f'<div class="footer-meta">{" &nbsp;|&nbsp; ".join(html.escape(b) for b in meta_bits)}</div>'
        if meta_bits
        else ""
    )

    qr_html_parts: list[str] = []
    for q in qr_items:
        url = str(q["url"]).strip()
        lbl = str(q.get("label") or "Project").strip()
        svg_str = _render_qr_inline_svg(url, palette_name=palette_name, fg_hex=ink)
        counts["qr_count"] += 1
        qr_html_parts.append(
            f'<div class="qr-card"><div class="qr-frame">{svg_str}</div>'
            f'<div class="qr-label">{html.escape(lbl)}</div></div>'
        )
    qr_strip_html = f'<div class="footer-qrs">{"".join(qr_html_parts)}</div>' if qr_html_parts else ""

    # 比例缩放尺寸（随 content_scale 自动放大精简展板字号与图表，保持远距可读与饱满版面）
    hdr_s = min(1.18, max(0.85, s))
    pad_x = round(46 * hdr_s)
    pad_y = round(34 * hdr_s)
    gap_col = round((30 if not is_portrait else 34) * hdr_s)
    gap_card = round((24 if not is_portrait else 28) * hdr_s)
    title_fs = round((50 if not is_portrait else 48) * hdr_s)
    sub_fs = round(23 * hdr_s)
    author_fs = round(22 * hdr_s)
    affil_fs = round(18 * hdr_s)
    card_title_fs = round(26 * s)
    body_fs = round(21.0 * s, 1)
    kpi_val_fs = round(36 * s)
    table_fs = round(18.5 * s, 1)
    eq_fs = round(23 * s)
    fig_max_h = round((440 if not is_portrait else 560) * s)
    qr_size = round(106 * hdr_s)

    header_css = (
        f"""
.poster-header {{
  background: {banner_bg};
  color: {banner_fg};
  padding: {round(34 * s)}px {pad_x}px {round(30 * s)}px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 28px;
  border-bottom: 6px solid {accent};
}}
.venue-pill {{
  display: inline-block;
  padding: 5px 14px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.16);
  border: 1px solid rgba(255, 255, 255, 0.34);
  color: {banner_fg};
  font-size: {round(16 * s)}px;
  font-weight: 700;
  letter-spacing: 0.05em;
  margin-bottom: {round(10 * s)}px;
}}
.poster-subtitle {{ color: rgba(255, 255, 255, 0.88); font-size: {sub_fs}px; margin-top: 6px; }}
.poster-authors {{ color: {banner_fg}; font-size: {author_fs}px; font-weight: 600; margin-top: {round(12 * s)}px; }}
.poster-affil {{ color: rgba(255, 255, 255, 0.82); font-size: {affil_fs}px; margin-top: 4px; }}
.brand-badge {{
  padding: 12px 20px;
  border-radius: 10px;
  border: 1.5px solid rgba(255, 255, 255, 0.38);
  background: rgba(255, 255, 255, 0.10);
  color: {banner_fg};
  font-size: {round(18 * s)}px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-align: center;
  white-space: nowrap;
}}
"""
        if header_style == "banner"
        else f"""
.poster-header {{
  background: {card_bg};
  color: {ink};
  padding: {round(32 * s)}px {pad_x}px {round(26 * s)}px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 28px;
  border-top: 10px solid {accent};
  border-bottom: 2px solid {border_subtle};
}}
.header-main {{
  border-left: 6px solid {accent};
  padding-left: 22px;
}}
.venue-pill {{
  display: inline-block;
  padding: 4px 13px;
  border-radius: 999px;
  background: {accent_soft};
  border: 1px solid {accent_border};
  color: {accent_dark};
  font-size: {round(16 * s)}px;
  font-weight: 700;
  letter-spacing: 0.05em;
  margin-bottom: {round(8 * s)}px;
}}
.poster-subtitle {{ color: {text_sec}; font-size: {sub_fs}px; margin-top: 6px; }}
.poster-authors {{ color: {ink}; font-size: {author_fs}px; font-weight: 600; margin-top: {round(10 * s)}px; }}
.poster-affil {{ color: {text_muted}; font-size: {affil_fs}px; margin-top: 4px; }}
.brand-badge {{
  padding: 12px 20px;
  border-radius: 10px;
  border: 1.5px solid {accent_border};
  background: {accent_soft};
  color: {accent_dark};
  font-size: {round(18 * s)}px;
  font-weight: 700;
  white-space: nowrap;
}}
"""
    )

    css = f"""
@page {{
  size: {width_mm:.2f}mm {height_mm:.2f}mm;
  margin: 0;
}}
:root {{
  --accent: {accent};
  --surface: {card_bg};
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  width: {design_w}px;
  height: {design_h}px;
  overflow: hidden;
  background: {surface_bg};
  color: {ink};
  font-family: {fonts['sans']};
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
.poster-canvas {{
  width: {design_w}px;
  height: {design_h}px;
  display: flex;
  flex-direction: column;
  background: {surface_bg};
  overflow: hidden;
}}
{header_css}
.header-main {{ flex: 1; min-width: 0; }}
.poster-title {{
  margin: 0;
  font-family: {fonts['display']};
  font-size: {title_fs}px;
  line-height: 1.16;
  font-weight: 800;
  letter-spacing: -0.015em;
}}
.header-brand svg {{ max-height: {round(88 * s)}px; max-width: {round(220 * s)}px; display: block; }}

.poster-body {{
  flex: 1;
  min-height: 0;
  padding: {pad_y}px {pad_x}px {round(24 * s)}px;
  display: grid;
  grid-template-columns: repeat({columns}, minmax(0, 1fr));
  gap: {gap_col}px;
}}
.poster-col {{
  min-height: 0;
  display: flex;
  flex-direction: column;
  gap: {gap_card}px;
}}
.poster-card {{
  flex: 0 1 auto;
  min-height: 0;
  background: {card_bg};
  border: 1.5px solid {border_subtle};
  border-top: 5px solid {accent};
  border-radius: 12px;
  padding: {round(22 * s)}px {round(26 * s)}px;
  display: flex;
  flex-direction: column;
  gap: {round(13 * s)}px;
  box-shadow: 0 4px 16px rgba(20, 24, 30, 0.05);
}}
.card-head {{
  display: flex;
  align-items: center;
  gap: 12px;
  padding-bottom: {round(8 * s)}px;
  border-bottom: 1.5px solid {border_subtle};
}}
.card-num {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: {round(38 * s)}px;
  height: {round(34 * s)}px;
  padding: 0 8px;
  border-radius: 7px;
  background: {accent};
  color: #FFFFFF;
  font-family: {fonts['num']};
  font-size: {round(18 * s)}px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}}
.card-title {{
  margin: 0;
  font-family: {fonts['display']};
  font-size: {card_title_fs}px;
  line-height: 1.22;
  font-weight: 800;
  color: {ink};
}}
.card-body {{
  display: flex;
  flex-direction: column;
  gap: {round(11 * s)}px;
  flex: 1;
}}
.card-p {{
  margin: 0;
  font-size: {body_fs}px;
  line-height: 1.48;
  color: {ink};
}}
.card-list {{
  margin: 0;
  padding-left: 22px;
  display: flex;
  flex-direction: column;
  gap: {round(7 * s)}px;
  font-size: {body_fs}px;
  line-height: 1.44;
  color: {ink};
}}
.card-list li::marker {{ color: {accent}; font-weight: 700; }}

.kpi-row {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: {round(12 * s)}px;
}}
.kpi-item {{
  background: {accent_soft};
  border: 1px solid {accent_border};
  border-radius: 9px;
  padding: {round(10 * s)}px {round(14 * s)}px;
  text-align: center;
}}
.kpi-val {{
  font-family: {fonts['num']};
  font-size: {kpi_val_fs}px;
  font-weight: 800;
  color: {accent_dark};
  line-height: 1.12;
  font-variant-numeric: tabular-nums;
}}
.kpi-delta {{
  font-size: {round(15 * s)}px;
  font-weight: 700;
  margin-left: 6px;
  color: {theme['semantic']['success']};
}}
.kpi-lbl {{
  margin-top: 4px;
  font-size: {round(14.5 * s, 1)}px;
  color: {text_sec};
  font-weight: 600;
}}

.eq-box {{
  background: {accent_soft};
  border-left: 5px solid {accent};
  border-radius: 0 10px 10px 0;
  padding: {round(13 * s)}px {round(18 * s)}px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.poster-code-wrap {{
  border: 1px solid {border_subtle};
  border-left: 4px solid {accent};
  border-radius: 0 8px 8px 0;
  background: {surface_bg};
  overflow: hidden;
}}
.poster-code-head {{
  font-family: 'Consolas', 'Courier New', monospace;
  font-size: {round(13 * s, 1)}px;
  font-weight: 700;
  letter-spacing: 0.06em;
  color: {text_sec};
  padding: {round(5 * s)}px {round(12 * s)}px;
  border-bottom: 1px solid {border_subtle};
  background: rgba(26, 28, 32, 0.04);
}}
.poster-code-pre {{
  margin: 0;
  padding: {round(10 * s)}px {round(14 * s)}px;
  font-family: 'Consolas', 'Courier New', monospace;
  font-size: {round(15.5 * s, 1)}px;
  line-height: 1.48;
  color: {ink};
  white-space: pre-wrap;
  word-break: break-word;
}}
.eq-expr {{
  flex: 1;
  text-align: center;
  font-size: {eq_fs}px;
  font-style: italic;
  font-family: 'Cambria Math', 'STIX Two Math', 'Times New Roman', serif;
  color: {ink};
  line-height: 1.35;
}}
.eq-num {{
  font-family: {fonts['num']};
  font-size: {round(15 * s)}px;
  color: {text_muted};
  font-variant-numeric: tabular-nums;
}}

.poster-table-wrap {{
  display: flex;
  flex-direction: column;
  gap: 0;
}}
.poster-table-cap {{
  font-size: {round(16.5 * s, 1)}px;
  font-weight: 700;
  color: {ink};
  margin-bottom: 10px;
}}
.poster-table {{
  width: 100%;
  border-collapse: collapse;
  font-size: {table_fs}px;
  font-variant-numeric: tabular-nums;
  border-top: 2.2px solid {ink};
  border-bottom: 2.2px solid {ink};
}}
.poster-table th, .poster-table td {{
  padding: {round(7 * s)}px {round(9 * s)}px;
  line-height: 1.28;
}}
.poster-table thead tr:last-child th {{
  border-bottom: 1.3px solid {ink};
  font-weight: 700;
  color: {ink};
}}
.poster-table th.grp-cell.has-grp {{
  border-bottom: 1px solid {border_subtle};
  text-align: center;
  font-weight: 700;
  color: {accent_dark};
}}
.poster-table .txt-col {{ text-align: left; }}
.poster-table .num-col {{ text-align: right; font-family: {fonts['num']}; }}
.poster-table tbody tr.hl-row,
.poster-table tbody tr.row-highlight {{
  background: color-mix(in srgb, var(--accent) 9%, var(--surface));
  font-weight: 700;
  color: {accent_dark};
}}
.poster-table tbody tr.row-highlight td:first-child {{
  border-left: 3.5px solid var(--accent);
}}
.poster-table-note {{
  font-size: {round(13.5 * s, 1)}px;
  color: {text_muted};
  line-height: 1.35;
}}

.poster-figure {{
  margin: 0;
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
}}
.poster-figure img {{
  width: 100%;
  max-width: 100%;
  max-height: {fig_max_h}px;
  height: auto;
  object-fit: contain;
  border-radius: 6px;
  border: 1px solid {border_subtle};
  background: #FFFFFF;
}}
.fig-cap {{
  font-size: {round(15 * s, 1)}px;
  color: {text_sec};
  text-align: center;
  line-height: 1.35;
}}

.takeaway-box {{
  margin-top: {round(16 * s)}px;
  background: {accent_soft};
  border: 1px solid {accent_border};
  border-left: 5px solid {accent};
  border-radius: 0 10px 10px 0;
  padding: {round(11 * s)}px {round(16 * s)}px;
  font-size: {round(17.5 * s, 1)}px;
  font-weight: 600;
  color: {accent_dark};
  line-height: 1.42;
}}

.poster-footer {{
  background: {card_bg};
  border-top: 2px solid {border_subtle};
  padding: {round(16 * s)}px {pad_x}px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 28px;
}}
.footer-left {{
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.footer-label {{
  font-size: {round(14 * s)}px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: {accent_dark};
  margin-bottom: 3px;
}}
.footer-refs ol {{
  margin: 0;
  padding-left: 20px;
  columns: {2 if not is_portrait and len(refs) >= 4 else 1};
  column-gap: 28px;
  font-size: {round(13.5 * s, 1)}px;
  line-height: 1.38;
  color: {text_sec};
}}
.footer-meta {{
  font-size: {round(14 * hdr_s)}px;
  color: {text_muted};
  font-weight: 500;
}}
.footer-footnotes {{
  display: flex;
  flex-direction: column;
  gap: 3px;
  font-size: {round(13.5 * hdr_s, 1)}px;
  color: {text_sec};
  line-height: 1.36;
}}
.footer-qrs {{
  display: flex;
  align-items: center;
  gap: 18px;
  flex-shrink: 0;
}}
.qr-card {{
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 5px;
}}
.qr-frame {{
  width: {qr_size}px;
  height: {qr_size}px;
  padding: 5px;
  background: #FFFFFF;
  border: 1.5px solid {border_subtle};
  border-radius: 8px;
  display: flex;
  align-items: center;
  justify-content: center;
}}
.qr-frame svg {{
  width: 100%;
  height: 100%;
  display: block;
}}
.qr-label {{
  font-size: {round(13.5 * s, 1)}px;
  font-weight: 700;
  color: {ink};
  white-space: nowrap;
}}
{_math_and_base_css()}
"""

    doc_html = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8" />\n'
        f"<title>{html.escape(title_txt)}</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        f'<div class="poster-canvas" data-preset="{html.escape(preset_key)}">\n'
        '  <header class="poster-header">\n'
        '    <div class="header-main">\n'
        f"      {venue_html}\n"
        f'      <h1 class="poster-title">{_render_rich_text(title_txt)}</h1>\n'
        f"      {subtitle_html}\n"
        f"      {authors_html}\n"
        f"      {affil_html}\n"
        "    </div>\n"
        f"    {right_brand_html}\n"
        "  </header>\n"
        f'  <main class="poster-body">{"".join(cols_html_parts)}</main>\n'
        '  <footer class="poster-footer">\n'
        f'    <div class="footer-left">{refs_html}{footnotes_html}{meta_html}</div>\n'
        f"    {qr_strip_html}\n"
        "  </footer>\n"
        "</div>\n"
        "</body>\n"
        "</html>\n"
    )
    return doc_html, counts


_POSTER_AUDIT_JS = """() => {
  const canvas = document.querySelector('.poster-canvas');
  const bodyEl = document.querySelector('.poster-body');
  const footerEl = document.querySelector('.poster-footer');
  const cRect = canvas.getBoundingClientRect();
  const bRect = bodyEl ? bodyEl.getBoundingClientRect() : cRect;
  const fRect = footerEl ? footerEl.getBoundingClientRect() : null;

  let overflowX = canvas.scrollWidth > canvas.clientWidth + 2;
  let overflowY = canvas.scrollHeight > canvas.clientHeight + 4;
  if (bodyEl && bodyEl.scrollHeight > bodyEl.clientHeight + 4) overflowY = true;

  let clippedCards = 0;
  let overlappingCards = 0;
  for (const col of document.querySelectorAll('.poster-col')) {
    if (col.scrollHeight > col.clientHeight + 4) overflowY = true;
    const cards = Array.from(col.querySelectorAll('.poster-card'));
    let prevBottom = -1e9;
    for (const card of cards) {
      const r = card.getBoundingClientRect();
      const cardClipped = (card.scrollHeight > card.clientHeight + 3)
        || (r.bottom > bRect.bottom + 3)
        || (fRect && r.bottom > fRect.top + 3);
      if (cardClipped) clippedCards += 1;
      if (r.top < prevBottom - 2) overlappingCards += 1;
      prevBottom = Math.max(prevBottom, r.bottom);
    }
  }
  return {
    canvas_overflow_x: overflowX,
    canvas_overflow_y: overflowY,
    clipped_cards: clippedCards,
    overlapping_cards: overlappingCards,
  };
}"""


def build_conference_poster(
    spec: dict[str, Any],
    out_base: Path,
    *,
    preset: str | None = None,
    palette_name: str | None = None,
    formats: tuple[str, ...] = ("pdf", "png", "html"),
    preview_width: int = 2400,
    visual_audit: bool = False,
) -> dict[str, Any]:
    """构建顶会 A0/A1 学术会议展板，输出精确物理尺寸单页 PDF、高分辨率 PNG 与自包含 HTML。"""
    import tempfile
    from _spec_schema import prepare_runtime_spec

    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("conference-poster", spec)
    pymupdf = import_pymupdf()

    preset_key = (preset or spec.get("preset") or "neurips").strip().lower()
    if preset_key not in CONFERENCE_PRESETS:
        raise ValueError(f"未知展板预设 {preset_key!r}，可选：{', '.join(CONFERENCE_PRESETS)}")
    p_cfg = CONFERENCE_PRESETS[preset_key]

    width_mm = float(spec.get("width_mm") or p_cfg["width_mm"])
    height_mm = float(spec.get("height_mm") or p_cfg["height_mm"])
    columns = max(1, int(spec.get("columns") or p_cfg["columns"]))

    pal_name = (palette_name or spec.get("palette") or "academic-paper").strip().lower()
    theme = palette_mod.resolve_theme(palette_name=pal_name, font_style="academic")
    assert theme is not None

    # 固定 CSS 逻辑设计画布（确保 PDF 缩放因子落在 Chromium [0.1, 2.0] 合法区间）
    page_px_w = width_mm / 25.4 * 96.0
    page_px_h = height_mm / 25.4 * 96.0
    base_design_w = 2400 if width_mm >= height_mm else 2000
    design_w = max(base_design_w, math.ceil(page_px_w / 1.95))
    design_h = max(1, round(design_w * height_mm / width_mm))

    out_base = Path(out_base).resolve()
    out_base.parent.mkdir(parents=True, exist_ok=True)
    req_formats = tuple(dict.fromkeys(f.strip().lower() for f in formats if f.strip()))

    outputs: dict[str, str] = {}
    pdf_size_mm: list[float] = []
    layout_audit: dict[str, Any] = {}
    audit_res: dict[str, Any] | None = None

    with tempfile.TemporaryDirectory(prefix="yf-ap-charts-") as td:
        tmp_dir = Path(td)
        html_str, counts = _build_poster_html(
            spec,
            preset_key=preset_key,
            width_mm=width_mm,
            height_mm=height_mm,
            columns=columns,
            design_w=design_w,
            design_h=design_h,
            theme=theme,
            palette_name=pal_name,
            tmp_dir=tmp_dir,
            density_scale=1.0,
        )

        with open_browser() as browser:
            dpr = max(0.5, min(2.0, float(preview_width) / float(design_w)))
            context = browser.new_context(
                viewport={"width": design_w, "height": design_h},
                device_scale_factor=dpr,
            )
            page = context.new_page()
            page.set_content(html_str, wait_until="load")
            page.evaluate("() => document.fonts ? document.fonts.ready : true")
            dom_audit = page.evaluate(_POSTER_AUDIT_JS)

            # 若发生垂直溢出或卡片裁切，自动触发自适应紧缩重试，确保放大后绝对 0 溢出
            for retry_scale in (0.92, 0.84, 0.76, 0.68, 0.60):
                if not (
                    dom_audit["canvas_overflow_y"]
                    or dom_audit["clipped_cards"] > 0
                    or dom_audit["overlapping_cards"] > 0
                ):
                    break
                html_str, counts = _build_poster_html(
                    spec,
                    preset_key=preset_key,
                    width_mm=width_mm,
                    height_mm=height_mm,
                    columns=columns,
                    design_w=design_w,
                    design_h=design_h,
                    theme=theme,
                    palette_name=pal_name,
                    tmp_dir=tmp_dir,
                    density_scale=retry_scale,
                )
                page.set_content(html_str, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                dom_audit = page.evaluate(_POSTER_AUDIT_JS)

            layout_audit = {
                "canvas_overflow_x": bool(dom_audit["canvas_overflow_x"]),
                "canvas_overflow_y": bool(dom_audit["canvas_overflow_y"]),
                "clipped_cards": int(dom_audit["clipped_cards"]),
                "overlapping_cards": int(dom_audit["overlapping_cards"]),
                **counts,
            }

            if "html" in req_formats:
                html_path = out_base.with_suffix(".html")
                html_path.write_text(html_str, encoding="utf-8")
                outputs["html"] = str(html_path)

            png_path_for_audit: Path | None = None
            if "png" in req_formats or visual_audit:
                png_path = out_base.with_suffix(".png")
                page.locator(".poster-canvas").screenshot(path=str(png_path), type="png")
                if "png" in req_formats:
                    outputs["png"] = str(png_path)
                png_path_for_audit = png_path

            if "pdf" in req_formats:
                pdf_path = out_base.with_suffix(".pdf")
                pdf_scale = min(page_px_w / float(design_w), page_px_h / float(design_h)) * 0.999
                pdf_scale = max(0.1, min(2.0, pdf_scale))
                page.pdf(
                    path=str(pdf_path),
                    width=f"{width_mm:.2f}mm",
                    height=f"{height_mm:.2f}mm",
                    scale=pdf_scale,
                    print_background=True,
                    prefer_css_page_size=True,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                )
                outputs["pdf"] = str(pdf_path)
                doc = pymupdf.open(str(pdf_path))
                try:
                    p0 = doc[0]
                    pdf_size_mm = [
                        round(float(p0.rect.width) / 72.0 * 25.4, 2),
                        round(float(p0.rect.height) / 72.0 * 25.4, 2),
                    ]
                    layout_audit["pdf_pages"] = len(doc)
                finally:
                    doc.close()

            context.close()

    if visual_audit and png_path_for_audit is not None and png_path_for_audit.is_file():
        import aesthetic_audit

        audit_sheet = out_base.parent / f"{out_base.name}_audit.png"
        audit_res = aesthetic_audit.audit_targets([png_path_for_audit], out_sheet=audit_sheet)

    result: dict[str, Any] = {
        "ok": True,
        "mode": "conference-poster",
        "preset": preset_key,
        "width_mm": width_mm,
        "height_mm": height_mm,
        "columns": columns,
        "outputs": outputs,
        "layout_audit": layout_audit,
        "pdf_size_mm": pdf_size_mm,
        **({"spec_aliases": _spec_aliases} if _spec_aliases else {}),
        **({"spec_warnings": _spec_warnings} if _spec_warnings else {}),
    }
    if audit_res is not None:
        result["aesthetic_audit"] = audit_res
    return result


def _flow_arrow_svg(direction: str, color: str, label: str = "") -> str:
    """生成精致的水平或垂直矢量流向箭头 SVG（带可选流向短标签）。"""
    lbl_html = f'<div class="arrow-lbl">{html.escape(label)}</div>' if label else ""
    if direction == "down":
        svg = (
            f'<svg width="32" height="28" viewBox="0 0 32 28" fill="none" xmlns="http://www.w3.org/2000/svg">'
            f'<line x1="16" y1="2" x2="16" y2="21" stroke="{color}" stroke-width="3" stroke-linecap="round"/>'
            f'<path d="M9 15L16 23L23 15" stroke="{color}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>'
            f"</svg>"
        )
        return f'<div class="ga-arrow-down">{svg}{lbl_html}</div>'
    svg = (
        f'<svg width="34" height="26" viewBox="0 0 34 26" fill="none" xmlns="http://www.w3.org/2000/svg">'
        f'<line x1="2" y1="13" x2="27" y2="13" stroke="{color}" stroke-width="2.8" stroke-linecap="round"/>'
        f'<path d="M20 6L29 13L20 20" stroke="{color}" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round"/>'
        f"</svg>"
    )
    return f'<div class="ga-arrow-right">{lbl_html}{svg}</div>'


def _resolve_ga_pathway_svg(spec: dict[str, Any], *, palette_name: str) -> str:
    """解析 Graphical Abstract 的内联 pathway_svg 或 pathway_spec（懒加载 pathway_diagram）。"""
    raw_svg = spec.get("pathway_svg")
    svg_text = ""
    if raw_svg is not None and str(raw_svg).strip():
        cand = str(raw_svg).strip()
        if cand.lstrip().startswith("<?xml") or "<svg" in cand[:512].lower():
            svg_text = cand
        else:
            svg_path = Path(cand).expanduser()
            if not svg_path.is_file():
                raise FileNotFoundError(f"pathway_svg 文件不存在: {svg_path}")
            svg_text = svg_path.read_text(encoding="utf-8")
    elif spec.get("pathway_spec") is not None:
        pathway_spec = spec["pathway_spec"]
        if not isinstance(pathway_spec, dict):
            raise ValueError("pathway_spec 必须为字典对象。")
        import pathway_diagram  # noqa: PLC0415

        try:
            svg_text = pathway_diagram.render_pathway_svg(
                pathway_spec,
                palette_name=pathway_spec.get("palette") or palette_name,
            )
        except TypeError:
            svg_text = pathway_diagram.render_pathway_svg(pathway_spec)
    else:
        return ""

    svg_text = re.sub(r"^\s*<\?xml[^?]*\?>\s*", "", str(svg_text).strip(), flags=re.IGNORECASE)
    if "<svg" not in svg_text.lower():
        raise ValueError("pathway SVG 内容缺少有效的 <svg> 根节点。")
    return svg_text


def _build_ga_html(
    spec: dict[str, Any],
    *,
    preset_key: str,
    width_px: int,
    height_px: int,
    dpi: int,
    layout: str,
    theme: dict[str, Any],
    palette_name: str,
    tmp_dir: Path,
    density_scale: float = 1.0,
) -> tuple[str, dict[str, int]]:
    """生成离线自包含的顶刊图形摘要 HTML 字符串与内容统计。"""
    s = density_scale
    w_mm = width_px / float(dpi) * 25.4
    h_mm = height_px / float(dpi) * 25.4

    accent = theme["accent"]
    accent_dark = theme["accent_scale"].get("700", accent)
    accent_soft = theme["accent_scale"].get("50", "#F3F6FA")
    accent_border = theme["accent_scale"].get("200", theme["semantic"]["border_strong"])
    ink = theme["ink"]
    text_sec = theme["semantic"]["text_secondary"]
    border_subtle = theme["semantic"]["border_subtle"]
    bg_canvas = theme["neutral_scale"].get("50", "#FAF9F6")
    fonts = theme.get("fonts") or palette_mod.FONT_PRESETS["academic"]

    is_compact = height_px <= 600
    is_square = layout == "square"
    show_header = spec.get("show_header")
    title_txt = str(spec.get("title") or "").strip()
    subtitle_txt = str(spec.get("subtitle") or "").strip()
    if show_header is None:
        show_header = bool(title_txt)

    stages = [st for st in (spec.get("stages") or []) if isinstance(st, dict)]
    counts = {
        "stage_count": len(stages),
        "figure_count": 0,
        "equation_count": 0,
    }
    chart_counter = [0]

    def _render_stage_card(st: dict[str, Any]) -> str:
        is_hl = bool(st.get("highlight"))
        cls = "ga-stage is-highlight" if is_hl else "ga-stage"
        tag = str(st.get("tag") or "").strip()
        st_title = str(st.get("title") or "").strip()
        parts: list[str] = []
        if tag:
            parts.append(f'<div class="stage-tag">{html.escape(tag)}</div>')
        if st_title:
            parts.append(f'<h2 class="stage-title">{_render_rich_text(st_title)}</h2>')

        for p in st.get("paragraphs") or []:
            if str(p).strip():
                parts.append(f'<p class="stage-p">{_render_rich_text(str(p))}</p>')

        bullets = [str(b) for b in (st.get("bullets") or []) if str(b).strip()]
        if bullets:
            parts.append('<ul class="stage-list">')
            for b in bullets:
                parts.append(f"<li>{_render_rich_text(b)}</li>")
            parts.append("</ul>")

        eq = st.get("equation")
        if eq and str(eq).strip():
            counts["equation_count"] += 1
            parts.append(f'<div class="ga-eq">{_render_display_math(str(eq))}</div>')

        # 支持 stage.chart_spec 或 stage.figure（路径字符串或字典）
        fig_obj: dict[str, Any] | None = None
        if isinstance(st.get("chart_spec"), dict):
            fig_obj = {"chart_spec": st["chart_spec"], "caption": str(st.get("figure_caption") or "")}
        elif isinstance(st.get("figure"), dict):
            fig_obj = st["figure"]
        elif isinstance(st.get("figure"), str) and st["figure"].strip():
            fig_obj = {"path": st["figure"].strip()}
        if fig_obj is not None:
            fig_html = _render_figure_html(
                fig_obj,
                palette_name=palette_name,
                tmp_dir=tmp_dir,
                counter=chart_counter,
                css_class="ga-figure",
            )
            if fig_html:
                counts["figure_count"] += 1
                parts.append(fig_html)

        metrics = st.get("metrics") or []
        if metrics:
            parts.append('<div class="ga-metrics">')
            for met in metrics:
                if isinstance(met, dict):
                    val = str(met.get("value") or "")
                    lbl = str(met.get("label") or "")
                    parts.append(
                        f'<div class="ga-metric"><span class="ga-m-val">{html.escape(val)}</span>'
                        f'<span class="ga-m-lbl">{html.escape(lbl)}</span></div>'
                    )
            parts.append("</div>")

        return f'<section class="{cls}">{"".join(parts)}</section>'

    # 组织舞台流（横幅左→右，或方形上→下双层）
    if is_square and len(stages) >= 2:
        split_idx = 1 if len(stages) == 2 else 2
        top_stages = stages[:split_idx]
        bot_stages = stages[split_idx:]
        top_parts: list[str] = []
        for idx, st in enumerate(top_stages):
            top_parts.append(_render_stage_card(st))
            if idx < len(top_stages) - 1:
                top_parts.append(_flow_arrow_svg("right", accent, str(st.get("arrow_label") or "")))
        bot_parts: list[str] = []
        for idx, st in enumerate(bot_stages):
            bot_parts.append(_render_stage_card(st))
            if idx < len(bot_stages) - 1:
                bot_parts.append(_flow_arrow_svg("right", accent, str(st.get("arrow_label") or "")))
        mid_label = str(top_stages[-1].get("arrow_label") or spec.get("flow_label") or "")
        body_inner = (
            f'<div class="ga-tier ga-tier-top">{"".join(top_parts)}</div>'
            f'{_flow_arrow_svg("down", accent, mid_label)}'
            f'<div class="ga-tier ga-tier-bottom">{"".join(bot_parts)}</div>'
        )
        body_cls = "ga-body ga-body-square"
    else:
        row_parts: list[str] = []
        for idx, st in enumerate(stages):
            row_parts.append(_render_stage_card(st))
            if idx < len(stages) - 1:
                row_parts.append(_flow_arrow_svg("right", accent, str(st.get("arrow_label") or "")))
        body_inner = "".join(row_parts)
        body_cls = "ga-body ga-body-horiz"

    # 出版洁净模式：绝不自动注入 Graphical Abstract / 300 DPI 技术水印；subtitle 为空时不渲染
    if re.search(r"Graphical\s+Abstract|@\s*\d+\s*DPI|\d+\s*[×x]\s*\d+\s*px", subtitle_txt, re.IGNORECASE):
        subtitle_txt = ""
    header_html = ""
    pathway_svg = _resolve_ga_pathway_svg(spec, palette_name=palette_name)
    if pathway_svg:
        counts["pathway_count"] = 1
        pw_cap = str(spec.get("pathway_caption") or "").strip()
        pw_cap_html = f'<div class="fig-cap">{_render_rich_text(pw_cap)}</div>' if pw_cap else ""
        pathway_frame = f'<div class="ga-pathway-frame">{pathway_svg}{pw_cap_html}</div>'
        if not stages:
            body_inner = pathway_frame
            body_cls = "ga-body ga-body-pathway"
        else:
            body_inner = f'{pathway_frame}<div class="{body_cls} ga-stages-strip">{body_inner}</div>'
            body_cls = "ga-body ga-body-with-pathway"

    if show_header and title_txt:
        sub_span = f'<span class="ga-sub">{_render_rich_text(subtitle_txt)}</span>' if subtitle_txt else ""
        header_html = (
            '<header class="ga-header">'
            f'<h1 class="ga-title">{_render_rich_text(title_txt)}</h1>{sub_span}'
            "</header>"
        )

    takeaway_txt = str(spec.get("takeaway") or "").strip()
    takeaway_html = f'<footer class="ga-takeaway">{_render_rich_text(takeaway_txt)}</footer>' if takeaway_txt else ""

    # 按画布尺度自适应字号与留白（充实视觉焦点，消除上下大面积白洞）
    scale_ref = min(width_px / 1328.0, height_px / 531.0) if not is_square else (width_px / 1200.0)
    k = max(0.85, min(1.35, scale_ref)) * s
    pad = round((18 if is_compact else 26) * k)
    title_fs = round((23 if is_compact else 31) * k)
    sub_fs = round((13.5 if is_compact else 17) * k, 1)
    st_title_fs = round((19 if is_compact else 24) * k)
    body_fs = round((15.0 if is_compact else 18.5) * k, 1)
    tag_fs = round((12.0 if is_compact else 14.0) * k, 1)
    m_val_fs = round((22 if is_compact else 28) * k)
    fig_max_h = round((185 if is_compact else (430 if is_square else 360)) * k)

    css = f"""
@page {{
  size: {w_mm:.3f}mm {h_mm:.3f}mm;
  margin: 0;
}}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  width: {width_px}px;
  height: {height_px}px;
  overflow: hidden;
  background: {bg_canvas};
  color: {ink};
  font-family: {fonts['sans']};
  -webkit-print-color-adjust: exact;
  print-color-adjust: exact;
}}
.ga-canvas {{
  width: {width_px}px;
  height: {height_px}px;
  padding: {pad}px {round(pad * 1.15)}px;
  display: flex;
  flex-direction: column;
  gap: {round((12 if is_compact else 18) * k)}px;
  background: {bg_canvas};
  border-top: {round(5 * k)}px solid {accent};
  overflow: hidden;
}}
.ga-header {{
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: {round((8 if is_compact else 12) * k)}px;
  border-bottom: 1.5px solid {border_subtle};
  flex-shrink: 0;
}}
.ga-title {{
  margin: 0;
  font-family: {fonts['display']};
  font-size: {title_fs}px;
  font-weight: 800;
  line-height: 1.18;
  color: {ink};
}}
.ga-sub {{
  font-size: {sub_fs}px;
  color: {text_sec};
  font-weight: 600;
  white-space: nowrap;
}}
.ga-body {{
  flex: 1;
  min-height: 0;
  display: flex;
}}
.ga-body-horiz {{
  flex-direction: row;
  align-items: stretch;
  gap: {round(10 * k)}px;
}}
.ga-body-pathway {{
  flex-direction: column;
  align-items: center;
  justify-content: center;
}}
.ga-body-with-pathway {{
  flex-direction: column;
  gap: {round((10 if is_compact else 14) * k)}px;
}}
.ga-stages-strip {{
  flex: 0 1 auto;
}}
.ga-pathway-frame {{
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
  width: 100%;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  background: #FFFFFF;
  border: 1.5px solid {border_subtle};
  border-radius: 10px;
  padding: {round((10 if is_compact else 14) * k)}px;
  overflow: hidden;
}}
.ga-pathway-frame svg {{
  width: 100%;
  height: 100%;
  max-width: 100%;
  max-height: 100%;
  display: block;
}}
.ga-body-square {{
  display: grid;
  grid-template-rows: auto auto 1fr;
  gap: {round(12 * k)}px;
}}
.ga-tier {{
  min-height: 0;
  display: flex;
  flex-direction: row;
  align-items: stretch;
  gap: {round(12 * k)}px;
}}
.ga-tier-top {{
  align-items: stretch;
}}
.ga-tier-bottom {{
  height: 100%;
}}
.ga-stage {{
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
  background: #FFFFFF;
  border: 1.5px solid {border_subtle};
  border-radius: 10px;
  padding: {round((15 if is_compact else 20) * k)}px {round((17 if is_compact else 22) * k)}px;
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: {round((10 if is_compact else 13) * k)}px;
  overflow: hidden;
}}
.ga-tier-top .ga-stage {{
  justify-content: flex-start;
}}
.ga-stage.is-highlight {{
  background: {accent_soft};
  border-color: {accent};
  border-width: 2px;
}}
.stage-tag {{
  align-self: flex-start;
  padding: 2px 10px;
  border-radius: 999px;
  background: {accent};
  color: #FFFFFF;
  font-size: {tag_fs}px;
  font-weight: 700;
  letter-spacing: 0.04em;
}}
.stage-title {{
  margin: 0;
  font-family: {fonts['display']};
  font-size: {st_title_fs}px;
  font-weight: 800;
  line-height: 1.2;
  color: {ink};
}}
.stage-p {{
  margin: 0;
  font-size: {body_fs}px;
  line-height: 1.4;
  color: {ink};
}}
.stage-list {{
  margin: 0;
  padding-left: 18px;
  display: flex;
  flex-direction: column;
  gap: {round(4 * k)}px;
  font-size: {body_fs}px;
  line-height: 1.38;
  color: {ink};
}}
.stage-list li::marker {{ color: {accent}; }}
.ga-eq {{
  background: {accent_soft};
  border-left: 4px solid {accent};
  border-radius: 0 7px 7px 0;
  padding: {round(8 * k)}px {round(12 * k)}px;
  text-align: center;
  font-size: {round((17 if is_compact else 21) * k)}px;
  font-style: italic;
  font-family: 'Cambria Math', 'STIX Two Math', 'Times New Roman', serif;
}}
.ga-figure {{
  margin: 0;
  width: 100%;
  flex: 1 1 auto;
  min-height: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
}}
.ga-figure img {{
  width: 100%;
  max-width: 100%;
  max-height: {fig_max_h}px;
  height: auto;
  object-fit: contain;
  border-radius: 6px;
  border: 1px solid {border_subtle};
  background: #FFFFFF;
}}
.fig-cap {{
  font-size: {round(11.5 * k, 1)}px;
  color: {text_sec};
  text-align: center;
}}
.ga-metrics {{
  margin-top: {round(6 * k)}px;
  display: flex;
  flex-wrap: wrap;
  gap: {round(8 * k)}px;
}}
.ga-metric {{
  flex: 1 1 auto;
  background: #FFFFFF;
  border: 1px solid {accent_border};
  border-radius: 7px;
  padding: {round(6 * k)}px {round(10 * k)}px;
  display: flex;
  flex-direction: column;
  align-items: center;
}}
.ga-m-val {{
  font-family: {fonts['num']};
  font-size: {m_val_fs}px;
  font-weight: 800;
  color: {accent_dark};
  line-height: 1.1;
  font-variant-numeric: tabular-nums;
}}
.ga-m-lbl {{
  font-size: {round(11.5 * k, 1)}px;
  color: {text_sec};
  margin-top: 2px;
  font-weight: 600;
}}
.ga-arrow-right {{
  flex-shrink: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 3px;
}}
.ga-arrow-down {{
  flex-shrink: 0;
  display: flex;
  flex-direction: row;
  align-items: center;
  justify-content: center;
  gap: 8px;
}}
.arrow-lbl {{
  font-size: {round(12 * k, 1)}px;
  font-weight: 700;
  color: {accent_dark};
  white-space: nowrap;
}}
.ga-takeaway {{
  flex-shrink: 0;
  background: {accent_soft};
  border: 1px solid {accent_border};
  border-left: 4px solid {accent};
  border-radius: 0 7px 7px 0;
  padding: {round((7 if is_compact else 10) * k)}px {round(14 * k)}px;
  font-size: {round((14.0 if is_compact else 17.0) * k, 1)}px;
  font-weight: 700;
  color: {accent_dark};
  line-height: 1.32;
}}
{_math_and_base_css()}
"""

    doc_html = (
        "<!DOCTYPE html>\n"
        '<html lang="zh-CN">\n'
        "<head>\n"
        '<meta charset="utf-8" />\n'
        f"<title>{html.escape(title_txt or 'Visual Summary')}</title>\n"
        f"<style>{css}</style>\n"
        "</head>\n"
        "<body>\n"
        f'<div class="ga-canvas" data-preset="{html.escape(preset_key)}">\n'
        f"  {header_html}\n"
        f'  <main class="{body_cls}">{body_inner}</main>\n'
        f"  {takeaway_html}\n"
        "</div>\n"
        "</body>\n"
        "</html>\n"
    )
    return doc_html, counts


_GA_AUDIT_JS = """() => {
  const canvas = document.querySelector('.ga-canvas');
  const overflowX = canvas.scrollWidth > canvas.clientWidth + 2;
  let overflowY = canvas.scrollHeight > canvas.clientHeight + 3;
  let clippedStages = 0;
  for (const st of document.querySelectorAll('.ga-stage')) {
    if (st.scrollHeight > st.clientHeight + 3 || st.scrollWidth > st.clientWidth + 2) {
      clippedStages += 1;
      overflowY = true;
    }
  }
  return {
    canvas_overflow_x: overflowX,
    canvas_overflow_y: overflowY,
    clipped_stages: clippedStages,
  };
}"""


def build_graphical_abstract(
    spec: dict[str, Any],
    out_base: Path,
    *,
    preset: str | None = None,
    palette_name: str | None = None,
    formats: tuple[str, ...] = ("png", "pdf", "html"),
    visual_audit: bool = False,
) -> dict[str, Any]:
    """构建顶刊图形摘要（Elsevier/Cell/Nature/ACS 精准像素 300 DPI PNG + 1 页矢量 PDF）。"""
    import tempfile
    from _spec_schema import prepare_runtime_spec

    spec, _spec_aliases, _spec_warnings = prepare_runtime_spec("graphical-abstract", spec)
    from PIL import Image

    preset_key = (preset or spec.get("preset") or "elsevier").strip().lower()
    if preset_key not in GA_PRESETS:
        raise ValueError(f"未知图形摘要预设 {preset_key!r}，可选：{', '.join(GA_PRESETS)}")
    p_cfg = GA_PRESETS[preset_key]

    width_px = int(spec.get("width_px") or p_cfg["width_px"])
    height_px = int(spec.get("height_px") or p_cfg["height_px"])
    dpi = int(spec.get("dpi") or p_cfg["dpi"])
    layout = str(spec.get("layout") or p_cfg["layout"]).strip().lower()
    if layout not in ("horizontal", "square"):
        layout = "square" if abs(width_px - height_px) <= 100 else "horizontal"

    pal_name = (palette_name or spec.get("palette") or "academic-paper").strip().lower()
    theme = palette_mod.resolve_theme(palette_name=pal_name, font_style="academic")
    assert theme is not None

    out_base = Path(out_base).resolve()
    out_base.parent.mkdir(parents=True, exist_ok=True)
    req_formats = tuple(dict.fromkeys(f.strip().lower() for f in formats if f.strip()))

    outputs: dict[str, str] = {}
    png_size_px: list[int] = []
    png_dpi: list[float] = []
    layout_audit: dict[str, Any] = {}
    audit_res: dict[str, Any] | None = None

    with tempfile.TemporaryDirectory(prefix="yf-ga-charts-") as td:
        tmp_dir = Path(td)
        html_str, counts = _build_ga_html(
            spec,
            preset_key=preset_key,
            width_px=width_px,
            height_px=height_px,
            dpi=dpi,
            layout=layout,
            theme=theme,
            palette_name=pal_name,
            tmp_dir=tmp_dir,
            density_scale=1.0,
        )

        with open_browser() as browser:
            context = browser.new_context(
                viewport={"width": width_px, "height": height_px},
                device_scale_factor=1,
            )
            page = context.new_page()
            page.set_content(html_str, wait_until="load")
            page.evaluate("() => document.fonts ? document.fonts.ready : true")
            dom_audit = page.evaluate(_GA_AUDIT_JS)

            for retry_scale in (0.92, 0.84, 0.76, 0.68):
                if not (dom_audit["canvas_overflow_y"] or dom_audit["clipped_stages"] > 0):
                    break
                html_str, counts = _build_ga_html(
                    spec,
                    preset_key=preset_key,
                    width_px=width_px,
                    height_px=height_px,
                    dpi=dpi,
                    layout=layout,
                    theme=theme,
                    palette_name=pal_name,
                    tmp_dir=tmp_dir,
                    density_scale=retry_scale,
                )
                page.set_content(html_str, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                dom_audit = page.evaluate(_GA_AUDIT_JS)

            layout_audit = {
                "canvas_overflow_x": bool(dom_audit["canvas_overflow_x"]),
                "canvas_overflow_y": bool(dom_audit["canvas_overflow_y"]),
                "clipped_stages": int(dom_audit["clipped_stages"]),
                **counts,
            }

            if "html" in req_formats:
                html_path = out_base.with_suffix(".html")
                html_path.write_text(html_str, encoding="utf-8")
                outputs["html"] = str(html_path)

            png_path_for_audit: Path | None = None
            if "png" in req_formats or visual_audit:
                png_path = out_base.with_suffix(".png")
                page.screenshot(path=str(png_path), type="png", full_page=False)
                # 严格校验像素尺寸并写入 300 DPI 元数据
                with Image.open(png_path) as im:
                    rgb_im = im.convert("RGB")
                    if rgb_im.size != (width_px, height_px):
                        rgb_im = rgb_im.resize((width_px, height_px), Image.Resampling.LANCZOS)
                    rgb_im.save(png_path, format="PNG", dpi=(dpi, dpi), optimize=True)
                with Image.open(png_path) as check_im:
                    png_size_px = [int(check_im.width), int(check_im.height)]
                    raw_dpi = check_im.info.get("dpi") or (dpi, dpi)
                    png_dpi = [round(float(raw_dpi[0]), 2), round(float(raw_dpi[1]), 2)]
                if "png" in req_formats:
                    outputs["png"] = str(png_path)
                png_path_for_audit = png_path

            if "pdf" in req_formats:
                pdf_path = out_base.with_suffix(".pdf")
                w_mm = width_px / float(dpi) * 25.4
                h_mm = height_px / float(dpi) * 25.4
                pdf_scale = max(0.1, min(2.0, (96.0 / float(dpi)) * 0.999))
                page.pdf(
                    path=str(pdf_path),
                    width=f"{w_mm:.3f}mm",
                    height=f"{h_mm:.3f}mm",
                    scale=pdf_scale,
                    print_background=True,
                    prefer_css_page_size=True,
                    margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
                )
                outputs["pdf"] = str(pdf_path)
                layout_audit["pdf_pages"] = count_pdf_pages(pdf_path)

            context.close()

    if visual_audit and png_path_for_audit is not None and png_path_for_audit.is_file():
        import aesthetic_audit

        audit_sheet = out_base.parent / f"{out_base.name}_audit.png"
        audit_res = aesthetic_audit.audit_targets([png_path_for_audit], out_sheet=audit_sheet)

    result: dict[str, Any] = {
        "ok": True,
        "mode": "graphical-abstract",
        "preset": preset_key,
        "width_px": width_px,
        "height_px": height_px,
        "dpi": dpi,
        "outputs": outputs,
        "layout_audit": layout_audit,
        "png_size_px": png_size_px,
        "png_dpi": png_dpi,
        **({"spec_aliases": _spec_aliases} if _spec_aliases else {}),
        **({"spec_warnings": _spec_warnings} if _spec_warnings else {}),
    }
    if audit_res is not None:
        result["aesthetic_audit"] = audit_res
    return result


def _format_presets_table() -> str:
    """格式化输出全部会议展板与图形摘要预设目录。"""
    lines = ["[学术会议展板预设 CONFERENCE_PRESETS]"]
    for key, cfg in CONFERENCE_PRESETS.items():
        lines.append(
            f"  {key:<14} {cfg['width_mm']:.1f} × {cfg['height_mm']:.1f} mm ({cfg['columns']} 栏) — {cfg['desc']}"
        )
    lines.append("")
    lines.append("[顶刊图形摘要预设 GA_PRESETS]")
    for key, cfg in GA_PRESETS.items():
        lines.append(
            f"  {key:<14} {cfg['width_px']} × {cfg['height_px']} px @ {cfg['dpi']} DPI ({cfg['layout']}) — {cfg['desc']}"
        )
    return "\n".join(lines)


def _parse_formats_arg(raw: str) -> tuple[str, ...]:
    items = tuple(dict.fromkeys(tok.strip().lower() for tok in raw.split(",") if tok.strip()))
    valid = {"pdf", "png", "html"}
    invalid = [it for it in items if it not in valid]
    if invalid or not items:
        raise argparse.ArgumentTypeError("格式仅支持 pdf,png,html（逗号分隔）")
    return items


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()

    raw_args = list(sys.argv[1:] if argv is None else argv)
    if "--list-presets" in raw_args:
        print(_format_presets_table())
        return 0

    parser = argparse.ArgumentParser(
        prog="academic_poster.py",
        description="yf-design v4.5.0 学术会议展板与顶刊图形摘要出版级渲染引擎",
    )
    parser.add_argument("--list-presets", action="store_true", help="打印全部会议展板与图形摘要预设")
    subparsers = parser.add_subparsers(dest="subcmd")

    p_poster = subparsers.add_parser("poster", help="构建顶会 A0/A1 学术会议展板")
    p_poster.add_argument("spec", nargs="?", type=Path, default=None, help="展板 JSON 规格文件路径")
    p_poster.add_argument("--from-md", type=Path, default=None, help="直接从单源论文 Markdown 自动提炼展板结构")
    p_poster.add_argument("--venue", default="", help="搭配 --from-md 使用的大会名称徽标")
    p_poster.add_argument("--out", type=Path, required=True, help="输出文件基础路径（不含扩展名）")
    p_poster.add_argument("--preset", default=None, choices=tuple(CONFERENCE_PRESETS.keys()), help="会议展板尺寸预设")
    p_poster.add_argument("--palette", default=None, help="OKLCH 色板名（默认 academic-paper）")
    p_poster.add_argument("--formats", type=_parse_formats_arg, default=("pdf", "png", "html"), help="导出格式（pdf,png,html）")
    p_poster.add_argument("--preview-width", type=int, default=2400, help="PNG 预览像素宽度（默认 2400）")
    p_poster.add_argument("--visual-audit", action="store_true", help="开启灰度明度层次视觉审计")
    p_poster.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    p_ga = subparsers.add_parser("ga", help="构建顶刊精准像素图形摘要")
    p_ga.add_argument("spec", type=Path, help="图形摘要 JSON 规格文件路径")
    p_ga.add_argument("--out", type=Path, required=True, help="输出文件基础路径（不含扩展名）")
    p_ga.add_argument("--preset", default=None, choices=tuple(GA_PRESETS.keys()), help="期刊图形摘要预设")
    p_ga.add_argument("--palette", default=None, help="OKLCH 色板名（默认 academic-paper）")
    p_ga.add_argument("--formats", type=_parse_formats_arg, default=("png", "pdf", "html"), help="导出格式（png,pdf,html）")
    p_ga.add_argument("--visual-audit", action="store_true", help="开启灰度明度层次视觉审计")
    p_ga.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结果")

    args = parser.parse_args(raw_args)
    if args.list_presets:
        print(_format_presets_table())
        return 0
    if not args.subcmd:
        parser.print_help()
        return 0

    if args.subcmd == "poster":
        if args.from_md is not None:
            spec_obj = spec_from_markdown(args.from_md, venue=args.venue, preset=args.preset or "neurips")
        elif args.spec is not None:
            spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        else:
            p_poster.error("请提供展板 spec.json 路径或使用 --from-md paper.md")
            return 2

        res = build_conference_poster(
            spec_obj,
            args.out,
            preset=args.preset,
            palette_name=args.palette,
            formats=args.formats,
            preview_width=args.preview_width,
            visual_audit=args.visual_audit,
        )
    else:
        spec_obj = json.loads(args.spec.read_text(encoding="utf-8-sig"))
        res = build_graphical_abstract(
            spec_obj,
            args.out,
            preset=args.preset,
            palette_name=args.palette,
            formats=args.formats,
            visual_audit=args.visual_audit,
        )

    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[academic_poster:{res['mode']}] OK | preset={res['preset']} | outputs={res['outputs']}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
