"""品牌视觉（Logo / CIP / SVG Icon / Banner）BM25 检索、设计简报与画廊引擎（融合 design 知识库与 OKLCH 色板）。"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
import os
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data" / "brand"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import (
    CURATED_PALETTES,
    _parse_hex,
    build_poster_palette,
    contrast_ratio,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    resolve_theme,
)
from qr_svg import generate_qr_svg

DOMAIN_CONFIG: dict[str, dict[str, Any]] = {
    "logo-style": {"file": "logo/styles.csv", "search": ["Style Name", "Keywords", "Characteristics", "Best For", "Mood/Tone"], "out": ["Style Name", "Category", "Best For", "Mood/Tone", "Prompt Template"]},
    "logo-color": {"file": "logo/colors.csv", "search": ["Palette Name", "Keywords", "Primary Colors", "Psychology", "Best Industries"], "out": ["Palette Name", "Primary Colors", "Psychology", "Best Industries", "Hex Codes"]},
    "logo-industry": {"file": "logo/industries.csv", "search": ["Industry", "Keywords", "Recommended Styles", "Symbol Ideas"], "out": ["Industry", "Recommended Styles", "Recommended Colors", "Symbol Ideas", "Avoid"]},
    "cip-deliverable": {"file": "cip/deliverables.csv", "search": ["Deliverable", "Category", "Keywords", "Use Case", "Description"], "out": ["Deliverable", "Category", "Dimensions", "Print Specs", "Mockup Context", "Prompt Template"]},
    "cip-style": {"file": "cip/styles.csv", "search": ["Style Name", "Keywords", "Characteristics", "Best For", "Material Finish"], "out": ["Style Name", "Characteristics", "Color Palette", "Material Finish", "Prompt Keywords"]},
    "cip-industry": {"file": "cip/industries.csv", "search": ["Industry", "Keywords", "Essential Deliverables", "Recommended Styles"], "out": ["Industry", "Essential Deliverables", "Recommended Styles", "Color Guidance", "Avoid"]},
    "cip-mockup": {"file": "cip/mockup-contexts.csv", "search": ["Context Name", "Environment", "Keywords", "Best For"], "out": ["Context Name", "Environment", "Lighting", "Surface", "Camera Angle", "Prompt Modifiers"]},
    "icon-style": {"file": "icon/styles.csv", "search": ["Style Name", "Keywords", "Characteristics", "Best For"], "out": ["Style Name", "Category", "Stroke Weight", "Best For", "SVG Prompt Rules"]},
}

BANNER_PRESETS: dict[str, dict[str, Any]] = {
    "wechat-cover": {"size": "900x383", "platform": "微信公众号头条封面", "safe_zone": "居中 75%"},
    "xiaohongshu-cover": {"size": "1080x1440", "platform": "小红书 3:4 封面", "safe_zone": "居中 78%，底部留白避开交互栏"},
    "bilibili-cover": {"size": "1920x1080", "platform": "B站/YouTube 16:9 封面", "safe_zone": "主体偏左或居中，右下避开时长标签"},
    "github-social": {"size": "1280x640", "platform": "GitHub Social Preview", "safe_zone": "四周留白 ≥64px"},
    "x-header": {"size": "1500x500", "platform": "X/Twitter Header", "safe_zone": "左下避开头像遮挡"},
    "linkedin-cover": {"size": "1584x396", "platform": "LinkedIn Banner", "safe_zone": "右侧 65% 主信息区"},
    "web-hero": {"size": "1920x1080", "platform": "网站首屏 Hero", "safe_zone": "首屏上半区主标题 + 单一主 CTA"},
}

STUDIO_EMBLEM_STYLES: tuple[str, ...] = (
    "golden-spiral",
    "interlock-knot",
    "bauhaus-grid",
    "architect-arch",
    "prism-fold",
    "seal-stamp",
    "orbital-ring",
    "hexagon",
)

SVG_STYLES: tuple[str, ...] = (
    "hexagon",
    "monogram",
    "circle-badge",
    "minimal-grid",
    "diamond",
    "golden-spiral",
    "interlock-knot",
    "bauhaus-grid",
    "architect-arch",
    "prism-fold",
    "seal-stamp",
    "orbital-ring",
)

_FONT_STACK_SANS = "'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC','Segoe UI',system-ui,sans-serif"


class BM25:
    """轻量零依赖 BM25 检索器。"""

    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus: list[list[str]] = []
        self.doc_lengths: list[int] = []
        self.avgdl = 0.0
        self.idf: dict[str, float] = {}

    @staticmethod
    def tokenize(text: str) -> list[str]:
        cleaned = re.sub(r"[^\w\u4e00-\u9fff]+", " ", str(text or "").lower())
        tokens: list[str] = []
        for piece in cleaned.split():
            if len(piece) > 1:
                tokens.append(piece)
            # 对中文词组同时补充 2-gram，提高中文查询召回
            if re.search(r"[\u4e00-\u9fff]", piece) and len(piece) >= 2:
                tokens.extend(piece[i : i + 2] for i in range(len(piece) - 1))
        return tokens

    def fit(self, documents: list[str]) -> None:
        self.corpus = [self.tokenize(doc) for doc in documents]
        n = len(self.corpus)
        if n == 0:
            return
        self.doc_lengths = [len(doc) for doc in self.corpus]
        self.avgdl = sum(self.doc_lengths) / n
        df: dict[str, int] = defaultdict(int)
        for doc in self.corpus:
            for word in set(doc):
                df[word] += 1
        self.idf = {w: math.log((n - freq + 0.5) / (freq + 0.5) + 1.0) for w, freq in df.items()}

    def score(self, query: str) -> list[tuple[int, float]]:
        q_tokens = self.tokenize(query)
        results: list[tuple[int, float]] = []
        for idx, doc in enumerate(self.corpus):
            if not doc:
                results.append((idx, 0.0))
                continue
            tf: dict[str, int] = defaultdict(int)
            for w in doc:
                tf[w] += 1
            dl = self.doc_lengths[idx]
            s = 0.0
            for w in q_tokens:
                if w in self.idf:
                    f = tf[w]
                    denom = f + self.k1 * (1.0 - self.b + self.b * dl / (self.avgdl or 1.0))
                    s += self.idf[w] * (f * (self.k1 + 1.0) / denom)
            results.append((idx, s))
        return sorted(results, key=lambda item: item[1], reverse=True)


def _load_csv(rel_path: str) -> list[dict[str, str]]:
    full = DATA_DIR / rel_path
    if not full.is_file():
        return []
    with full.open("r", encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def search_domain(domain: str, query: str, limit: int = 3) -> list[dict[str, str]]:
    if domain not in DOMAIN_CONFIG:
        raise ValueError(f"未知检索域 {domain!r}，可选：{', '.join(DOMAIN_CONFIG)}")
    cfg = DOMAIN_CONFIG[domain]
    rows = _load_csv(cfg["file"])
    if not rows:
        return []
    docs = [" ".join(row.get(col, "") for col in cfg["search"]) for row in rows]
    bm = BM25()
    bm.fit(docs)
    ranked = bm.score(query)
    selected = [rows[idx] for idx, score in ranked[:limit] if score > 0]
    if not selected:
        selected = rows[:limit]
    out_cols = [c for c in cfg["out"] if c in selected[0]] or list(selected[0].keys())
    return [{c: row.get(c, "") for c in out_cols} for row in selected]


def build_brand_brief(
    brand: str,
    query: str,
    *,
    palette_name: str = "warm-editorial",
    deliverables: int = 5,
) -> dict[str, Any]:
    """生成融合 OKLCH 策展色板的完整品牌视觉简报（Logo + CIP + Icon + Banner 建议）。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    return {
        "brand": brand,
        "query": query,
        "palette": {
            "name": palette_name,
            "polarity": theme["polarity"],
            "bg": theme["bg"],
            "ink": theme["ink"],
            "accent": theme["accent"],
            "accent_scale": theme["accent_scale"],
            "neutral_scale": theme["neutral_scale"],
        },
        "logo_styles": search_domain("logo-style", query, limit=3),
        "logo_industries": search_domain("logo-industry", query, limit=2),
        "cip_deliverables": search_domain("cip-deliverable", query, limit=deliverables),
        "cip_styles": search_domain("cip-style", query, limit=2),
        "cip_mockups": search_domain("cip-mockup", query, limit=2),
        "icon_styles": search_domain("icon-style", query, limit=2),
        "banner_presets": BANNER_PRESETS,
    }


def render_brand_gallery(
    brand: str,
    image_dir: Path,
    out_html: Path,
    *,
    palette_name: str = "warm-editorial",
) -> Path:
    """将生成的 Logo / CIP / Banner 资产打包为零 Tailwind 的单页 HTML 品牌画廊。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    exts = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
    assets = sorted(p for p in image_dir.iterdir() if p.is_file() and p.suffix.lower() in exts) if image_dir.is_dir() else []
    out_html = Path(out_html)
    out_parent = out_html.resolve().parent
    cards = []
    for asset in assets:
        resolved_asset = asset.resolve()
        try:
            rel_raw = os.path.relpath(str(resolved_asset), str(out_parent))
            rel = quote(Path(rel_raw).as_posix(), safe="/:@!$&'()*+,;=-._~")
        except ValueError:
            rel = resolved_asset.as_uri()
        label = html.escape(asset.stem.replace("-", " ").replace("_", " "))
        cards.append(
            f'<figure class="card"><div class="frame"><img src="{html.escape(rel, quote=True)}" alt="{label}" loading="lazy"/></div>'
            f'<figcaption>{label}</figcaption></figure>'
        )
    swatches = "".join(
        f'<div class="swatch"><span class="chip" style="background:{v}"></span><code>{k}: {v}</code></div>'
        for k, v in [("bg", theme["bg"]), ("ink", theme["ink"]), ("accent", theme["accent"]),
                     ("accent-700", theme["accent_scale"]["700"]), ("neutral-200", theme["neutral_scale"]["200"])]
    )
    doc = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>{html.escape(brand)} — 品牌视觉画廊</title>
<style>
:root{{--bg:{theme['bg']};--surface:{theme['surfaces']['surface_2']};--ink:{theme['ink']};--muted:{theme['semantic']['text_secondary']};--accent:{theme['accent']};--border:{theme['semantic']['border_subtle']};--shadow:{theme['shadow_soft']};}}
*{{box-sizing:border-box;}}
body{{margin:0;padding:40px clamp(20px,4vw,56px);background:var(--bg);color:var(--ink);font-family:'Noto Sans SC','Microsoft YaHei',system-ui,sans-serif;line-height:1.55;color-scheme:{theme['polarity']};}}
header{{max-width:1200px;margin:0 auto 32px;border-bottom:1px solid var(--border);padding-bottom:20px;}}
h1{{margin:0 0 8px;font-size:clamp(28px,3.2vw,42px);line-height:1.15;letter-spacing:-0.02em;}}
.meta{{color:var(--muted);font-size:15px;}}
.swatches{{display:flex;flex-wrap:wrap;gap:12px;margin-top:16px;}}
.swatch{{display:inline-flex;align-items:center;gap:8px;padding:6px 10px;border:1px solid var(--border);border-radius:10px;background:var(--surface);font-size:13px;}}
.chip{{width:18px;height:18px;border-radius:5px;border:1px solid var(--border);}}
.grid{{max-width:1200px;margin:0 auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:20px;}}
.card{{margin:0;background:var(--surface);border:1px solid var(--border);border-radius:18px;padding:12px;box-shadow:var(--shadow);}}
.frame{{aspect-ratio:4/3;border-radius:6px;overflow:hidden;background:var(--bg);display:flex;align-items:center;justify-content:center;}}
.frame img{{max-width:100%;max-height:100%;object-fit:contain;display:block;}}
figcaption{{margin-top:10px;font-size:14px;font-weight:600;color:var(--ink);}}
</style>
</head>
<body>
<header>
  <h1>{html.escape(brand)} 品牌视觉交付画廊</h1>
  <div class="meta">色板：{html.escape(palette_name)} · 共 {len(assets)} 项视觉资产</div>
  <div class="swatches">{swatches}</div>
</header>
<main class="grid">{''.join(cards) or '<p>当前目录尚未放入图片资产。</p>'}</main>
</body>
</html>"""
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(doc, encoding="utf-8")
    return out_html


def _extract_monogram(brand: str) -> str:
    cleaned = brand.strip()
    if not cleaned:
        return "B"
    cjk = re.findall(r"[\u4e00-\u9fff]", cleaned)
    if cjk:
        return cjk[0]
    words = [w for w in re.split(r"[\s_\-]+", cleaned) if w]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    caps = [ch for ch in cleaned if ch.isupper()]
    if len(caps) >= 2:
        return (caps[0] + caps[1]).upper()
    return cleaned[:2].upper() if len(cleaned) >= 2 else cleaned[0].upper()


def _pick_badge_colors(fill_hex: str, min_ratio: float = 4.6) -> tuple[str, str]:
    """为徽章底色自动择优选择亮米白 #FAF8F4 或深墨色 #141210；深暖强调色优先亮米白并沿 OKLCH 微调底色明度以确保对比度 >= min_ratio。"""
    cand_fill = nudge_away_from_tailwind(fill_hex)
    dark_fg = "#141210"
    light_fg = "#FAF8F4"
    cr_dark = contrast_ratio(_parse_hex(dark_fg), _parse_hex(cand_fill))
    cr_light = contrast_ratio(_parse_hex(light_fg), _parse_hex(cand_fill))
    L, C, h = hex_to_oklch(cand_fill)

    if cr_light >= min_ratio:
        return cand_fill, light_fg
    # 深暖/中高饱和强调色（如 #D2613F）在小尺寸徽标上亮米白远比深墨字锐利，优先沿 OKLCH 微调底色明度使米白字达到 >= min_ratio
    if cr_light >= 3.2 and L <= 0.68:
        best_fg = light_fg
    else:
        best_fg = dark_fg if cr_dark >= cr_light else light_fg
        if contrast_ratio(_parse_hex(best_fg), _parse_hex(cand_fill)) >= min_ratio:
            return cand_fill, best_fg

    step = 0.02 if best_fg == dark_fg else -0.02
    for _ in range(28):
        L = max(0.08, min(0.92, L + step))
        trial = nudge_away_from_tailwind(oklch_to_hex(L, C, h))
        if contrast_ratio(_parse_hex(best_fg), _parse_hex(trial)) >= min_ratio:
            return trial, best_fg
    return cand_fill, best_fg


def render_mark_primitives(
    style_key: str,
    raw_mono: str,
    *,
    badge_fill: str,
    badge_ring: str,
    on_accent: str,
    accent: str,
    accent_dark: str,
    accent_soft: str,
    border: str,
    ink: str,
    mono_fg: str,
    mono_mode: str | None = None,
) -> str:
    """在 120×120 坐标空间内构建全部 12 套品牌徽标几何原语（含 8 套工作室级徽标，支持全彩 / 深墨单色 / 反白单色）。"""
    style_norm = style_key.strip().lower()
    if style_norm not in SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style_key!r}，可选：{', '.join(SVG_STYLES)}")
    safe_raw = (raw_mono or "B").strip() or "B"
    mono = html.escape(safe_raw)
    mono_first = html.escape(safe_raw[0])
    mono_size = 34 if len(safe_raw) == 1 else 28
    is_mono = mono_mode in ("dark", "light")
    m_fg = "#141210" if mono_mode == "dark" else "#FAF8F4"
    m_cut = "#FAF8F4" if mono_mode == "dark" else "#141210"

    # ── 原有 5 套经典几何徽标（像素级保持向后兼容） ──
    if style_norm == "hexagon":
        if is_mono:
            return (
                f'<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="{m_fg}"/>'
                f'<polygon points="60,21 94,40.5 94,79.5 60,99 26,79.5 26,40.5" fill="none" stroke="{m_cut}" stroke-opacity="0.72" stroke-width="2"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
            )
        return (
            f'<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="{badge_fill}"/>'
            f'<polygon points="60,21 94,40.5 94,79.5 60,99 26,79.5 26,40.5" fill="none" stroke="{badge_ring}" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )

    if style_norm == "monogram":
        if is_mono:
            return (
                f'<rect x="14" y="14" width="92" height="92" rx="22" fill="none" stroke="{m_fg}" stroke-width="3.5"/>'
                f'<line x1="28" y1="92" x2="92" y2="28" stroke="{m_fg}" stroke-opacity="0.32" stroke-width="2"/>'
                f'<circle cx="90" cy="30" r="5" fill="{m_fg}"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size + 2}" font-weight="700" fill="{m_fg}">{mono}</text>'
            )
        return (
            f'<rect x="14" y="14" width="92" height="92" rx="22" fill="{accent_soft}" stroke="{accent}" stroke-width="3"/>'
            f'<line x1="28" y1="92" x2="92" y2="28" stroke="{border}" stroke-width="2"/>'
            f'<circle cx="90" cy="30" r="5" fill="{accent}"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size + 2}" font-weight="700" fill="{mono_fg}">{mono}</text>'
        )

    if style_norm == "circle-badge":
        if is_mono:
            return (
                f'<circle cx="60" cy="60" r="48" fill="{m_fg}"/>'
                f'<circle cx="60" cy="60" r="39" fill="none" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-dasharray="4 3"/>'
                f'<line x1="28" y1="60" x2="36" y2="60" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-linecap="round"/>'
                f'<line x1="84" y1="60" x2="92" y2="60" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2" stroke-linecap="round"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
            )
        return (
            f'<circle cx="60" cy="60" r="48" fill="{badge_fill}"/>'
            f'<circle cx="60" cy="60" r="39" fill="none" stroke="{badge_ring}" stroke-width="2" stroke-dasharray="4 3"/>'
            f'<line x1="28" y1="60" x2="36" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<line x1="84" y1="60" x2="92" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )

    if style_norm == "minimal-grid":
        if is_mono:
            return (
                f'<rect x="16" y="16" width="40" height="40" rx="9" fill="{m_fg}"/>'
                f'<rect x="64" y="16" width="40" height="40" rx="9" fill="{m_fg}" fill-opacity="0.18" stroke="{m_fg}" stroke-width="2"/>'
                f'<rect x="16" y="64" width="40" height="40" rx="9" fill="{m_fg}" fill-opacity="0.62"/>'
                f'<circle cx="84" cy="84" r="20" fill="{m_fg}" fill-opacity="0.86"/>'
                f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="{m_cut}">{mono_first}</text>'
            )
        return (
            f'<rect x="16" y="16" width="40" height="40" rx="9" fill="{badge_fill}"/>'
            f'<rect x="64" y="16" width="40" height="40" rx="9" fill="{accent_soft}" stroke="{accent}" stroke-width="2"/>'
            f'<rect x="16" y="64" width="40" height="40" rx="9" fill="{accent_dark}"/>'
            f'<circle cx="84" cy="84" r="20" fill="{ink}"/>'
            f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="24" font-weight="700" fill="{on_accent}">{mono_first}</text>'
        )

    if style_norm == "diamond":
        if is_mono:
            return (
                f'<polygon points="60,10 110,60 60,110 10,60" fill="{m_fg}" fill-opacity="0.78"/>'
                f'<polygon points="60,20 100,60 60,100 20,60" fill="{m_fg}" stroke="{m_cut}" stroke-opacity="0.75" stroke-width="2"/>'
                f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
            )
        return (
            f'<polygon points="60,10 110,60 60,110 10,60" fill="{accent_dark}"/>'
            f'<polygon points="60,20 100,60 60,100 20,60" fill="{badge_fill}" stroke="{badge_ring}" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )

    # ── 新增 7 套工作室级结构化徽标（黄金比例 / 交织结 / 包豪斯 / 建筑拱门 / 折纸棱柱 / 东方方印 / 行星双轨） ──
    if style_norm == "golden-spiral":
        c_bg = m_fg if is_mono else badge_fill
        c_line = m_cut if is_mono else on_accent
        c_ring = m_cut if is_mono else badge_ring
        return (
            f'<rect x="12" y="12" width="96" height="96" rx="24" fill="{c_bg}"/>'
            f'<rect x="17" y="17" width="86" height="86" rx="19" fill="none" stroke="{c_ring}" stroke-opacity="0.34" stroke-width="1.5"/>'
            # 黄金分割矩形辅助线（74×46 ≈ φ:1，光学居中于 120×120）
            f'<rect x="23" y="37" width="74" height="46" rx="2" fill="none" stroke="{c_line}" stroke-opacity="0.28" stroke-width="1.2"/>'
            f'<line x1="69" y1="37" x2="69" y2="83" stroke="{c_line}" stroke-opacity="0.28" stroke-width="1.2"/>'
            f'<line x1="69" y1="65" x2="97" y2="65" stroke="{c_line}" stroke-opacity="0.28" stroke-width="1.2"/>'
            f'<line x1="79" y1="65" x2="79" y2="83" stroke="{c_line}" stroke-opacity="0.28" stroke-width="1.2"/>'
            f'<line x1="69" y1="73" x2="79" y2="73" stroke="{c_line}" stroke-opacity="0.28" stroke-width="1.2"/>'
            # 精密斐波那契 1/4 圆弧螺线（r = 46, 28, 18, 10, 6）
            f'<path d="M 23 83 A 46 46 0 0 1 69 37 A 28 28 0 0 1 97 65 A 18 18 0 0 1 79 83 A 10 10 0 0 1 69 73 A 6 6 0 0 1 75 67" '
            f'fill="none" stroke="{c_line}" stroke-width="4.2" stroke-linecap="round"/>'
            f'<circle cx="75.5" cy="71.5" r="4.2" fill="{c_line}"/>'
        )

    if style_norm == "interlock-knot":
        c_primary = m_fg if is_mono else badge_fill
        c_secondary = m_fg if is_mono else accent_dark
        c_ring = m_fg if is_mono else border
        # 严格对称交替编织（over-under-over-under）：环 A(-45°) 与环 B(+45°) 在各自局部坐标 (78,42) 与 (42,78) 精准留出下穿负空间断口，
        # 零底色遮挡描边，在任意透明/浅底/暗底及单色反白下均保持纯粹真实的上下穿插交织
        weave_paths = (
            '<path d="M 34 78 A 18 18 0 0 1 34 42 L 70 42" fill="none" stroke="{col}" stroke-width="9" stroke-linecap="butt"/>'
            '<path d="M 86 42 A 18 18 0 0 1 86 78 L 50 78" fill="none" stroke="{col}" stroke-width="9" stroke-linecap="butt"/>'
        )
        return (
            f'<circle cx="60" cy="60" r="50" fill="none" stroke="{c_ring}" stroke-width="1.6" stroke-opacity="0.28"/>'
            f'<g transform="rotate(-45 60 60)">{weave_paths.format(col=c_primary)}</g>'
            f'<g transform="rotate(45 60 60)">{weave_paths.format(col=c_secondary)}</g>'
            f'<circle cx="60" cy="60" r="4.5" fill="{c_primary}"/>'
        )

    if style_norm == "bauhaus-grid":
        b_mono_size = 22 if len(safe_raw) == 1 else 18
        if is_mono:
            if mono_mode == "light":
                # 暗底反白：提亮所有竖条不透明度至 >=0.58，右上字块改用高对比双层框避免暗底重心右倾
                return (
                    f'<path d="M 16 57 L 16 16 A 41 41 0 0 1 57 57 Z" fill="{m_fg}" fill-opacity="0.92"/>'
                    f'<rect x="63" y="16" width="41" height="41" rx="4" fill="{m_fg}" fill-opacity="0.18" stroke="{m_fg}" stroke-width="2.8"/>'
                    f'<text x="83.5" y="37.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{b_mono_size}" font-weight="700" fill="{m_fg}">{mono}</text>'
                    f'<rect x="16" y="63" width="11" height="41" rx="2" fill="{m_fg}" fill-opacity="0.98"/>'
                    f'<rect x="31" y="63" width="11" height="41" rx="2" fill="{m_fg}" fill-opacity="0.78"/>'
                    f'<rect x="46" y="63" width="11" height="41" rx="2" fill="{m_fg}" fill-opacity="0.58"/>'
                    f'<circle cx="83.5" cy="83.5" r="20.5" fill="none" stroke="{m_fg}" stroke-width="2.8"/>'
                    f'<circle cx="83.5" cy="83.5" r="9.5" fill="{m_fg}"/>'
                )
            return (
                f'<path d="M 16 57 L 16 16 A 41 41 0 0 1 57 57 Z" fill="{m_fg}" fill-opacity="0.82"/>'
                f'<rect x="63" y="16" width="41" height="41" rx="4" fill="{m_fg}"/>'
                f'<text x="83.5" y="37.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{b_mono_size}" font-weight="700" fill="{m_cut}">{mono}</text>'
                f'<rect x="16" y="63" width="11" height="41" rx="2" fill="{m_fg}"/>'
                f'<rect x="31" y="63" width="11" height="41" rx="2" fill="{m_fg}" fill-opacity="0.76"/>'
                f'<rect x="46" y="63" width="11" height="41" rx="2" fill="{m_fg}" fill-opacity="0.54"/>'
                f'<circle cx="83.5" cy="83.5" r="20.5" fill="none" stroke="{m_fg}" stroke-width="2.8"/>'
                f'<circle cx="83.5" cy="83.5" r="9.5" fill="{m_fg}"/>'
            )
        return (
            f'<path d="M 16 57 L 16 16 A 41 41 0 0 1 57 57 Z" fill="{accent_dark}"/>'
            f'<rect x="63" y="16" width="41" height="41" rx="4" fill="{badge_fill}"/>'
            f'<text x="83.5" y="37.5" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{b_mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
            f'<rect x="16" y="63" width="11" height="41" rx="2" fill="{ink}"/>'
            f'<rect x="31" y="63" width="11" height="41" rx="2" fill="{ink}" fill-opacity="0.72"/>'
            f'<rect x="46" y="63" width="11" height="41" rx="2" fill="{accent}"/>'
            f'<circle cx="83.5" cy="83.5" r="20.5" fill="{accent_soft}" stroke="{accent_dark}" stroke-width="2.5"/>'
            f'<circle cx="83.5" cy="83.5" r="9.5" fill="{badge_fill}"/>'
        )

    if style_norm == "architect-arch":
        # 现代双层建筑柱廊拱门（开敞拱腔 + 阶梯柱础底座），三态清晰通透，避免暗底实心剪影
        c_arch = m_fg if is_mono else badge_fill
        c_accent = m_fg if is_mono else accent_dark
        c_fill = m_fg if is_mono else accent_soft
        fill_op = "0.10" if is_mono else "0.55"
        c_text = m_fg if is_mono else accent_dark
        return (
            f'<path d="M 24 92 L 24 52 A 36 36 0 0 1 96 52 L 96 92 Z" fill="{c_fill}" fill-opacity="{fill_op}"/>'
            f'<path d="M 24 92 L 24 52 A 36 36 0 0 1 96 52 L 96 92" fill="none" stroke="{c_arch}" stroke-width="5.2" stroke-linecap="square"/>'
            f'<path d="M 34 92 L 34 53 A 26 26 0 0 1 86 53 L 86 92" fill="none" stroke="{c_accent}" stroke-width="2.2" stroke-opacity="0.82"/>'
            f'<line x1="22" y1="53" x2="35" y2="53" stroke="{c_arch}" stroke-width="2.4"/>'
            f'<line x1="85" y1="53" x2="98" y2="53" stroke="{c_arch}" stroke-width="2.4"/>'
            f'<polygon points="60,11 64.5,16 60,21 55.5,16" fill="{c_accent}"/>'
            f'<rect x="16" y="92" width="88" height="5.5" rx="1.5" fill="{c_arch}"/>'
            f'<rect x="11" y="99.5" width="98" height="6" rx="2" fill="{c_accent}"/>'
            f'<text x="60" y="68" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{mono_size}" font-weight="700" fill="{c_text}">{mono}</text>'
        )

    if style_norm == "prism-fold":
        # 严格统一三态等轴测受光逻辑：顶面最亮 > 左面次亮 > 右面最暗；用负空间等宽切缝自然分面，取消突兀单色外黑框
        p_top = "60,13 99.8,35.8 60,57.8 20.2,35.8"
        p_left = "18.6,38.4 58.2,61.2 58.2,106.8 18.6,84"
        p_right = "101.4,38.4 101.4,84 61.8,106.8 61.8,61.2"
        if is_mono:
            if mono_mode == "light":
                # 暗底反白：高不透明度更亮 → 顶面 0.96（最亮），左面 0.64（中），右面 0.38（最暗）
                return (
                    f'<polygon points="{p_top}" fill="{m_fg}" fill-opacity="0.96"/>'
                    f'<polygon points="{p_left}" fill="{m_fg}" fill-opacity="0.64"/>'
                    f'<polygon points="{p_right}" fill="{m_fg}" fill-opacity="0.38"/>'
                )
            # 浅底深墨：低不透明度更亮 → 顶面 0.24（最亮，附极细轮廓保边），左面 0.58（中），右面 0.94（最暗）
            return (
                f'<polygon points="{p_top}" fill="{m_fg}" fill-opacity="0.24" stroke="{m_fg}" stroke-opacity="0.36" stroke-width="1"/>'
                f'<polygon points="{p_left}" fill="{m_fg}" fill-opacity="0.58"/>'
                f'<polygon points="{p_right}" fill="{m_fg}" fill-opacity="0.94"/>'
            )
        return (
            f'<polygon points="{p_top}" fill="{accent_soft}" stroke="{accent}" stroke-opacity="0.32" stroke-width="1"/>'
            f'<polygon points="{p_left}" fill="{badge_fill}"/>'
            f'<polygon points="{p_right}" fill="{accent_dark}"/>'
        )

    if style_norm == "seal-stamp":
        # 当代东方极简方印：去除碎小杂线，粗细双框 + 四角精微卡榫 + 严格光学居中大字重首字
        c_bg = m_fg if is_mono else badge_fill
        c_fg = m_cut if is_mono else on_accent
        s_mono_size = 44 if len(safe_raw) == 1 else 28
        return (
            f'<rect x="13" y="13" width="94" height="94" rx="11" fill="{c_bg}"/>'
            f'<rect x="21" y="21" width="78" height="78" rx="6" fill="none" stroke="{c_fg}" stroke-width="2.4" stroke-opacity="0.92"/>'
            f'<line x1="21" y1="34" x2="26" y2="34" stroke="{c_fg}" stroke-width="2" stroke-opacity="0.72"/>'
            f'<line x1="94" y1="86" x2="99" y2="86" stroke="{c_fg}" stroke-width="2" stroke-opacity="0.72"/>'
            f'<text x="60" y="61" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{s_mono_size}" font-weight="800" fill="{c_fg}">{mono}</text>'
        )

    # orbital-ring（加粗双轨至 3.6px 并放大核心球体与字号，确保 32px 小尺寸下仍锐利辨识）
    c_core = m_fg if is_mono else badge_fill
    c_orbit1 = m_fg if is_mono else accent_dark
    c_orbit2 = m_fg if is_mono else badge_fill
    c_fg = m_cut if is_mono else on_accent
    c_ring = m_cut if is_mono else badge_ring
    o_mono_size = 26 if len(safe_raw) == 1 else 20
    return (
        f'<ellipse cx="60" cy="60" rx="48" ry="20" fill="none" stroke="{c_orbit1}" stroke-width="3.6" transform="rotate(-32 60 60)"/>'
        f'<ellipse cx="60" cy="60" rx="48" ry="20" fill="none" stroke="{c_orbit2}" stroke-opacity="0.84" stroke-width="3.4" transform="rotate(32 60 60)"/>'
        f'<circle cx="60" cy="60" r="26" fill="{c_core}" stroke="{c_ring}" stroke-width="2.2"/>'
        f'<text x="60" y="61" text-anchor="middle" dominant-baseline="central" font-family="{_FONT_STACK_SANS}" font-size="{o_mono_size}" font-weight="700" fill="{c_fg}">{mono}</text>'
        f'<circle cx="101" cy="34.5" r="5.4" fill="{c_orbit1}"/>'
        f'<circle cx="19" cy="85.5" r="4.8" fill="{c_core}" stroke="{c_ring}" stroke-width="1.8"/>'
    )


def generate_brand_svg(
    brand: str,
    out_svg: Path,
    *,
    style: str = "hexagon",
    palette_name: str = "warm-editorial",
    icon_only: bool = False,
    subtitle: str = "",
    transparent_bg: bool = False,
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """零外部 API 依赖，基于 OKLCH 策展色板生成 12 种精致可编辑几何原语品牌 SVG（含 8 套工作室级结构化徽标）。"""
    style_key = style.strip().lower()
    if style_key not in SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(SVG_STYLES)}")
    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()

    bg = resolved_theme["bg"]
    ink = resolved_theme["ink"]
    muted = resolved_theme["semantic"]["text_secondary"]
    accent = resolved_theme["accent"]
    accent_dark = resolved_theme["accent_scale"]["700"]
    accent_soft = resolved_theme["accent_scale"]["100"]
    border = resolved_theme["semantic"]["border_subtle"]
    badge_fill, on_accent = _pick_badge_colors(accent, min_ratio=4.6)
    badge_ring = accent_dark if on_accent == "#141210" else accent_soft
    mono_fg = accent_dark
    if contrast_ratio(_parse_hex(mono_fg), _parse_hex(accent_soft)) < 4.6:
        _, mono_fg = _pick_badge_colors(accent_soft, min_ratio=4.6)

    esc_brand = html.escape(brand.strip() or "Brand")
    esc_sub = html.escape(subtitle.strip()) if subtitle.strip() else ""
    raw_mono = _extract_monogram(brand)
    font_stack = _FONT_STACK_SANS

    mark = render_mark_primitives(
        style_key,
        raw_mono,
        badge_fill=badge_fill,
        badge_ring=badge_ring,
        on_accent=on_accent,
        accent=accent,
        accent_dark=accent_dark,
        accent_soft=accent_soft,
        border=border,
        ink=ink,
        mono_fg=mono_fg,
        mono_mode=None,
    )

    if icon_only:
        width, height, view_box = 120, 120, "0 0 120 120"
        wordmark = ""
        bg_rect = ""
    else:
        width, height, view_box = 420, 120, "0 0 420 120"
        bg_rect = "" if transparent_bg else f'<rect x="0" y="0" width="420" height="120" rx="16" fill="{bg}"/>'
        if esc_sub:
            wordmark = (
                f'<g id="brand-wordmark">'
                f'<text x="134" y="54" font-family="{font_stack}" font-size="30" font-weight="700" fill="{ink}" letter-spacing="0.02em">{esc_brand}</text>'
                f'<text x="134" y="84" font-family="{font_stack}" font-size="14" font-weight="500" fill="{muted}" letter-spacing="0.06em">{esc_sub}</text>'
                f'</g>'
            )
        else:
            wordmark = (
                f'<g id="brand-wordmark">'
                f'<text x="134" y="62" dominant-baseline="central" font-family="{font_stack}" font-size="32" font-weight="700" fill="{ink}" letter-spacing="0.02em">{esc_brand}</text>'
                f'</g>'
            )

    svg_doc = (
        f'<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view_box}" width="{width}" height="{height}" role="img">\n'
        f'  <title>{esc_brand}</title>\n'
        f'  {bg_rect}\n'
        f'  <g id="brand-mark">{mark}</g>\n'
        f'  {wordmark}\n'
        f'</svg>\n'
    )
    out_svg.parent.mkdir(parents=True, exist_ok=True)
    out_svg.write_text(svg_doc, encoding="utf-8")
    return {
        "ok": True,
        "output": str(out_svg),
        "brand": brand,
        "style": style_key,
        "is_studio_emblem": style_key in STUDIO_EMBLEM_STYLES,
        "palette": palette_name,
        "icon_only": icon_only,
        "viewBox": view_box,
        "colors": {
            "bg": bg,
            "ink": ink,
            "accent": accent,
            "accent_dark": accent_dark,
            "accent_soft": accent_soft,
        },
    }


def export_icon_pack(
    brand: str,
    out_dir: Path,
    *,
    style: str = "golden-spiral",
    palette_name: str = "warm-editorial",
    short_name: str = "",
    theme: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """零 API 导出全端品牌图标包（icon.svg / 512 / maskable / 192 / apple-touch / 32 / 多尺寸 favicon.ico / manifest.webmanifest）。"""
    from PIL import Image
    from _common import open_browser

    style_key = style.strip().lower()
    if style_key not in SVG_STYLES:
        raise ValueError(f"未知品牌 SVG 样式 {style!r}，可选：{', '.join(SVG_STYLES)}")
    resolved_theme = theme or resolve_theme(palette_name=palette_name) or build_poster_palette()

    clean_brand = (brand or "Brand").strip() or "Brand"
    clean_short = (short_name or "").strip() or (clean_brand[:12] if len(clean_brand) > 12 else clean_brand)
    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)

    icon_svg_path = out_root / "icon.svg"
    generate_brand_svg(
        clean_brand,
        icon_svg_path,
        style=style_key,
        palette_name=palette_name,
        icon_only=True,
        transparent_bg=True,
        theme=resolved_theme,
    )
    raw_svg = re.sub(r"^\s*<\?xml[^>]*\?>\s*", "", icon_svg_path.read_text(encoding="utf-8").strip(), count=1)

    bg_hex = nudge_away_from_tailwind(resolved_theme["bg"])
    accent_hex = nudge_away_from_tailwind(resolved_theme["accent"])

    html_transparent = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        "<style>html,body{margin:0;padding:0;width:512px;height:512px;background:transparent;overflow:hidden;}"
        "svg{display:block;width:512px;height:512px;}</style></head>"
        f"<body>{raw_svg}</body></html>"
    )
    # W3C Maskable Icon 规范：图标主体饱满落在直径 80%（410px）安全圆内（SVG 宽 372px，内含主体约 300px）
    html_maskable = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>html,body{{margin:0;padding:0;width:512px;height:512px;background:{bg_hex};"
        "display:flex;align-items:center;justify-content:center;overflow:hidden;}"
        "svg{display:block;width:372px;height:372px;}</style></head>"
        f"<body>{raw_svg}</body></html>"
    )
    # Apple Touch Icon：180×180 不透明实底，徽标饱满居中（SVG 148px，主体约 122px ≈ 68% 宽）
    html_apple = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'/>"
        f"<style>html,body{{margin:0;padding:0;width:180px;height:180px;background:{bg_hex};"
        "display:flex;align-items:center;justify-content:center;overflow:hidden;}"
        "svg{display:block;width:148px;height:148px;}</style></head>"
        f"<body>{raw_svg}</body></html>"
    )

    icon_512_path = out_root / "icon-512.png"
    icon_512_maskable_path = out_root / "icon-512-maskable.png"
    apple_touch_path = out_root / "apple-touch-icon.png"
    icon_192_path = out_root / "icon-192.png"
    favicon_32_path = out_root / "favicon-32.png"
    favicon_ico_path = out_root / "favicon.ico"
    manifest_path = out_root / "manifest.webmanifest"

    with open_browser() as browser:
        jobs = (
            (icon_512_path, html_transparent, 512, 512, True),
            (icon_512_maskable_path, html_maskable, 512, 512, False),
            (apple_touch_path, html_apple, 180, 180, False),
        )
        for dest, doc_html, vw, vh, omit_bg in jobs:
            ctx = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1)
            page = ctx.new_page()
            try:
                page.set_content(doc_html, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.screenshot(path=str(dest), omit_background=omit_bg)
            finally:
                page.close()
                ctx.close()

    # 确保不透明图标严格以 RGB 模式落盘（无透明通道）
    bg_rgb = _parse_hex(bg_hex)
    for opaque_path in (icon_512_maskable_path, apple_touch_path):
        with Image.open(opaque_path) as im:
            if im.mode != "RGB":
                rgba = im.convert("RGBA")
                canvas = Image.new("RGB", rgba.size, bg_rgb)
                canvas.paste(rgba, mask=rgba.getchannel("A"))
                canvas.save(opaque_path, format="PNG")

    # 从 512×512 RGBA 精准缩放生成 192 / 32（小尺寸适度裁去外缘空边提清晰度）与真多尺寸 Windows ICO
    with Image.open(icon_512_path) as src_im:
        src_rgba = src_im.convert("RGBA")
        src_rgba.resize((192, 192), Image.Resampling.LANCZOS).save(icon_192_path, format="PNG")
        tight_rgba = src_rgba.crop((28, 28, 484, 484))
        tight_rgba.resize((32, 32), Image.Resampling.LANCZOS).save(favicon_32_path, format="PNG")
        ico_target_sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        tight_rgba.save(favicon_ico_path, format="ICO", sizes=ico_target_sizes)

    # Pillow 回读校验 favicon.ico 多尺寸帧
    with Image.open(favicon_ico_path) as ico_check:
        ico_sizes = sorted(ico_check.info.get("sizes") or [ico_check.size])

    manifest_data = {
        "name": clean_brand,
        "short_name": clean_short,
        "theme_color": accent_hex,
        "background_color": bg_hex,
        "display": "standalone",
        "icons": [
            {"src": "icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
            {"src": "favicon-32.png", "sizes": "32x32", "type": "image/png", "purpose": "any"},
            {"src": "apple-touch-icon.png", "sizes": "180x180", "type": "image/png", "purpose": "any"},
            {"src": "icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": "icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": "icon-512-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    return {
        "ok": True,
        "brand": clean_brand,
        "short_name": clean_short,
        "style": style_key,
        "is_studio_emblem": style_key in STUDIO_EMBLEM_STYLES,
        "palette": palette_name,
        "out_dir": str(out_root),
        "files": {
            "icon_svg": str(icon_svg_path),
            "icon_512": str(icon_512_path),
            "icon_512_maskable": str(icon_512_maskable_path),
            "icon_192": str(icon_192_path),
            "apple_touch_icon": str(apple_touch_path),
            "favicon_32": str(favicon_32_path),
            "favicon_ico": str(favicon_ico_path),
            "manifest": str(manifest_path),
        },
        "ico_sizes": [[int(w), int(h)] for w, h in ico_sizes],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 品牌视觉（Logo/CIP/Icon/Banner）检索、简报、SVG 生成与画廊工具")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser("search", help="按领域 BM25 检索风格/色板/行业/交付物")
    p_search.add_argument("domain", choices=sorted(DOMAIN_CONFIG.keys()))
    p_search.add_argument("query", help="中英文检索词")
    p_search.add_argument("--limit", type=int, default=3)

    p_brief = sub.add_parser("brief", help="生成品牌完整视觉简报（JSON）")
    p_brief.add_argument("query", help="品牌定位与行业描述")
    p_brief.add_argument("--brand", required=True, help="品牌名称")
    p_brief.add_argument("--palette", default="warm-editorial", choices=sorted(CURATED_PALETTES.keys()))
    p_brief.add_argument("--out", type=Path, help="可选：保存简报 JSON 路径")

    p_gal = sub.add_parser("gallery", help="将图片目录渲染为离线品牌画廊 HTML")
    p_gal.add_argument("--brand", required=True)
    p_gal.add_argument("--images", type=Path, required=True)
    p_gal.add_argument("--out", type=Path, required=True)
    p_gal.add_argument("--palette", default="warm-editorial")

    p_svg = sub.add_parser("generate-svg", help="零外部 API 生成可编辑 OKLCH 几何品牌 SVG")
    p_svg.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_svg.add_argument("--out", type=Path, required=True, help="输出 .svg 文件路径")
    p_svg.add_argument("--style", choices=SVG_STYLES, default="hexagon")
    p_svg.add_argument("--palette", default="warm-editorial")
    p_svg.add_argument("--icon-only", action="store_true", help="仅输出 1:1 图标徽标")
    p_svg.add_argument("--transparent-bg", action="store_true", help="输出透明底 SVG，避免嵌入海报时出现双层套盒")
    p_svg.add_argument("--subtitle", default="", help="可选副标题/标语")

    p_qr = sub.add_parser("generate-qr", help="零外部依赖生成 ISO/IEC 18004 矢量 QR Code SVG")
    p_qr.add_argument("data", help="待编码文本或 URL（UTF-8）")
    p_qr.add_argument("--out", type=Path, required=True, help="输出 .svg 文件路径")
    p_qr.add_argument("--fg", default=None, help="可选前景色 #RRGGBB")
    p_qr.add_argument("--bg", default=None, help="可选背景色 #RRGGBB")
    p_qr.add_argument("--palette", default="warm-editorial", help="OKLCH 预设色板名")
    p_qr.add_argument("--ec", choices=("L", "M", "Q", "H"), default="M", help="纠错等级（L/M/Q/H，默认 M）")
    p_qr.add_argument("--quiet-zone", type=int, default=4, help="静区模块数（默认 4）")
    p_qr.add_argument("--module-px", type=int, default=8, help="单模块输出像素宽度（默认 8）")
    p_qr.add_argument("--logo-style", choices=SVG_STYLES, default=None, help="可选：中心嵌入品牌徽标风格")
    p_qr.add_argument("--logo-brand", default="", help="可选：中心品牌徽标首字/品牌名")
    p_qr.add_argument("--logo-ratio", type=float, default=0.22, help="中心徽标底框边长占 QR 宽比例（0.16–0.26）")

    p_suite = sub.add_parser("suite", help="零 API 生成五变体矢量 Logo 套件（6 SVG + tokens.css + 透明 PNG/OG 卡片）")
    p_suite.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_suite.add_argument("--out-dir", type=Path, required=True, help="套件输出目录")
    p_suite.add_argument("--style", choices=SVG_STYLES, default="hexagon")
    p_suite.add_argument("--palette", default="warm-editorial")
    p_suite.add_argument("--subtitle", default="")
    p_suite.add_argument("--tagline", default="")
    p_suite.add_argument("--no-png", action="store_true", help="跳过 PNG/OG 卡片导出")
    p_suite.add_argument("--json", dest="as_json", action="store_true")

    p_guide = sub.add_parser("guidelines", help="生成出版级品牌 VI 视觉识别规范书（双模式 HTML + A4 分页 PDF + 6 样机）")
    p_guide.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_guide.add_argument("--out-dir", type=Path, required=True, help="规范书输出目录")
    p_guide.add_argument("--query", default="")
    p_guide.add_argument("--tagline", default="")
    p_guide.add_argument("--style", choices=SVG_STYLES, default="hexagon")
    p_guide.add_argument("--palette", default="warm-editorial")
    p_guide.add_argument("--subtitle", default="")
    p_guide.add_argument("--website", default="https://example.org")
    p_guide.add_argument("--contact", default="hello@example.org")
    p_guide.add_argument("--no-pdf", action="store_true")
    p_guide.add_argument("--no-png", action="store_true")
    p_guide.add_argument("--json", dest="as_json", action="store_true")

    p_icons = sub.add_parser("icon-pack", help="零 API 导出全端图标包（SVG + 512/maskable/192/apple/32 + 多尺寸 ICO + webmanifest）")
    p_icons.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_icons.add_argument("--out-dir", type=Path, required=True, help="图标包输出目录")
    p_icons.add_argument("--style", choices=SVG_STYLES, default="golden-spiral")
    p_icons.add_argument("--palette", default="warm-editorial")
    p_icons.add_argument("--short-name", default="", help="PWA 短名称（留空自动截取品牌名）")
    p_icons.add_argument("--json", dest="as_json", action="store_true")

    p_col = sub.add_parser("collateral", help="生成商务 VI 物料包（双面印刷名片+3mm出血PDF、A4信纸DOCX/PDF、邮件签名、2:1社媒头图与全端图标包）")
    p_col.add_argument("--brand", required=True, help="品牌名称（支持中英文）")
    p_col.add_argument("--out-dir", type=Path, required=True, help="物料包输出目录")
    p_col.add_argument("--style", choices=SVG_STYLES, default="golden-spiral")
    p_col.add_argument("--palette", default="warm-editorial")
    p_col.add_argument("--subtitle", default="")
    p_col.add_argument("--tagline", default="")
    p_col.add_argument("--person-name", default="林知行")
    p_col.add_argument("--person-title", default="设计总监 · Design Director")
    p_col.add_argument("--phone", default="+86 21 6800 2026")
    p_col.add_argument("--email", default="studio@example.org")
    p_col.add_argument("--website", default="https://example.org")
    p_col.add_argument("--address", default="上海市徐汇区淮海中路 1024 号 12F")
    p_col.add_argument("--bleed-mm", type=float, default=3.0)
    p_col.add_argument("--no-crop-marks", action="store_true")
    p_col.add_argument("--no-icons", action="store_true")
    p_col.add_argument("--no-docx", action="store_true")
    p_col.add_argument("--no-pdf", action="store_true")
    p_col.add_argument("--json", dest="as_json", action="store_true")

    args = parser.parse_args(argv)
    if args.cmd == "search":
        print(json.dumps(search_domain(args.domain, args.query, limit=args.limit), ensure_ascii=False, indent=2))
    elif args.cmd == "brief":
        brief = build_brand_brief(args.brand, args.query, palette_name=args.palette)
        text = json.dumps(brief, ensure_ascii=False, indent=2)
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(text, encoding="utf-8")
        print(text)
    elif args.cmd == "gallery":
        out = render_brand_gallery(args.brand, args.images, args.out, palette_name=args.palette)
        print(f"已生成品牌画廊：{out}")
    elif args.cmd == "generate-svg":
        res = generate_brand_svg(
            args.brand,
            args.out,
            style=args.style,
            palette_name=args.palette,
            icon_only=args.icon_only,
            subtitle=args.subtitle,
            transparent_bg=args.transparent_bg,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "generate-qr":
        res = generate_qr_svg(
            args.data,
            args.out,
            fg=args.fg,
            bg=args.bg,
            palette_name=args.palette,
            ec_level=args.ec,
            quiet_zone=args.quiet_zone,
            module_px=args.module_px,
            logo_style=args.logo_style,
            logo_brand=args.logo_brand,
            logo_ratio=args.logo_ratio,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
    elif args.cmd == "suite":
        import brand_guide

        res = brand_guide.generate_logo_suite(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            export_png=not args.no_png,
            tagline=args.tagline,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成品牌五变体 Logo 套件：{res['out_dir']}")
    elif args.cmd == "guidelines":
        import brand_guide

        res = brand_guide.build_brand_guidelines(
            args.brand,
            args.out_dir,
            query=args.query,
            tagline=args.tagline,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            website=args.website,
            contact=args.contact,
            export_pdf=not args.no_pdf,
            export_png=not args.no_png,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成品牌 VI 规范书：{res['html']}")
    elif args.cmd == "icon-pack":
        res = export_icon_pack(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            short_name=args.short_name,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成全端图标包：{res['out_dir']}（ICO 尺寸数：{len(res['ico_sizes'])}）")
    elif args.cmd == "collateral":
        import brand_guide

        res = brand_guide.build_brand_collateral(
            args.brand,
            args.out_dir,
            style=args.style,
            palette_name=args.palette,
            subtitle=args.subtitle,
            tagline=args.tagline,
            person_name=args.person_name,
            person_title=args.person_title,
            phone=args.phone,
            email=args.email,
            website=args.website,
            address=args.address,
            bleed_mm=args.bleed_mm,
            crop_marks=not args.no_crop_marks,
            include_icons=not args.no_icons,
            export_docx=not args.no_docx,
            export_pdf=not args.no_pdf,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成品牌商务 VI 物料包：{res['out_dir']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
