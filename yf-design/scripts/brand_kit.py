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
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote
import xml.etree.ElementTree as ET

SCRIPT_DIR = Path(__file__).resolve().parent
DATA_DIR = SCRIPT_DIR.parent / "data" / "brand"
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import (
    CURATED_PALETTES,
    _parse_hex,
    build_mode_vars,
    build_poster_palette,
    build_semantic_tokens,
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


BUILTIN_SYSTEM_ICONS: dict[str, dict[str, Any]] = {
    "home": {
        "category": "navigation",
        "label_zh": "首页",
        "keywords": ["home", "house", "index", "首页", "主页"],
        "body": '<path d="M3 10.5L12 3l9 7.5"/><path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5"/><path d="M9.5 21v-6.5h5V21"/>',
    },
    "search": {
        "category": "navigation",
        "label_zh": "搜索",
        "keywords": ["search", "find", "magnifier", "搜索", "查找"],
        "body": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.8-3.8"/>',
    },
    "arrow-right": {
        "category": "navigation",
        "label_zh": "向右箭头",
        "keywords": ["arrow", "right", "next", "forward", "箭头", "下一步"],
        "body": '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>',
    },
    "chevron-down": {
        "category": "navigation",
        "label_zh": "向下展开",
        "keywords": ["chevron", "down", "expand", "dropdown", "展开", "下拉"],
        "body": '<path d="m6 9 6 6 6-6"/>',
    },
    "plus": {
        "category": "action",
        "label_zh": "新建添加",
        "keywords": ["plus", "add", "create", "new", "添加", "新建"],
        "body": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    },
    "trash": {
        "category": "action",
        "label_zh": "删除",
        "keywords": ["trash", "delete", "remove", "bin", "删除", "回收站"],
        "body": '<path d="M4 7h16"/><path d="M9 7V4.5A1.5 1.5 0 0 1 10.5 3h3A1.5 1.5 0 0 1 15 4.5V7"/><path d="M6.5 7 7.5 19.5A1.5 1.5 0 0 0 9 21h6a1.5 1.5 0 0 0 1.5-1.5L17.5 7"/><path d="M10 11v6"/><path d="M14 11v6"/>',
    },
    "edit": {
        "category": "action",
        "label_zh": "编辑",
        "keywords": ["edit", "pencil", "write", "modify", "编辑", "修改"],
        "body": '<path d="M12 20h9"/><path d="M16.5 3.5a2.12 2.12 0 1 1 3 3L7 19l-4 1 1-4Z"/>',
    },
    "copy": {
        "category": "action",
        "label_zh": "复制",
        "keywords": ["copy", "duplicate", "clipboard", "复制", "拷贝"],
        "body": '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    },
    "check": {
        "category": "status",
        "label_zh": "确认通过",
        "keywords": ["check", "ok", "success", "done", "确认", "通过"],
        "body": '<path d="m4.5 12.5 5 5 10-10"/>',
    },
    "x": {
        "category": "status",
        "label_zh": "关闭取消",
        "keywords": ["x", "close", "cancel", "clear", "关闭", "取消"],
        "body": '<path d="M18 6 6 18"/><path d="m6 6 12 12"/>',
    },
    "alert-triangle": {
        "category": "status",
        "label_zh": "告警提示",
        "keywords": ["alert", "warning", "triangle", "caution", "告警", "警告"],
        "body": '<path d="M10.3 3.9 2.6 17.3A2 2 0 0 0 4.3 20.3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4.5"/><path d="M12 17h.01"/>',
    },
    "info": {
        "category": "status",
        "label_zh": "信息说明",
        "keywords": ["info", "help", "details", "notice", "信息", "说明"],
        "body": '<circle cx="12" cy="12" r="9"/><path d="M12 16v-4"/><path d="M12 8h.01"/>',
    },
    "chart-bar": {
        "category": "data",
        "label_zh": "柱状数据",
        "keywords": ["chart", "bar", "analytics", "metrics", "数据", "统计"],
        "body": '<path d="M4 20h16"/><rect x="6" y="12" width="3" height="8" rx="0.75"/><rect x="10.5" y="7" width="3" height="13" rx="0.75"/><rect x="15" y="4" width="3" height="16" rx="0.75"/>',
    },
    "layers": {
        "category": "data",
        "label_zh": "图层架构",
        "keywords": ["layers", "stack", "architecture", "图层", "层级"],
        "body": '<polygon points="12 3 3 8 12 13 21 8 12 3"/><polyline points="3 12.5 12 17.5 21 12.5"/><polyline points="3 17 12 22 21 17"/>',
    },
    "calendar": {
        "category": "data",
        "label_zh": "日历排期",
        "keywords": ["calendar", "date", "schedule", "event", "日历", "排期"],
        "body": '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M16 3v4"/><path d="M8 3v4"/><path d="M3 10h18"/>',
    },
    "settings": {
        "category": "data",
        "label_zh": "系统设置",
        "keywords": ["settings", "gear", "config", "preferences", "设置", "配置"],
        "body": '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09a1.65 1.65 0 0 0-1-1.51 1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09a1.65 1.65 0 0 0 1.51-1 1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33h.08a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82v.08a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z"/>',
    },
    "eye": {
        "category": "media",
        "label_zh": "预览可见",
        "keywords": ["eye", "view", "preview", "visible", "预览", "查看"],
        "body": '<path d="M2.5 12s3.5-6.5 9.5-6.5S21.5 12 21.5 12s-3.5 6.5-9.5 6.5S2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.75"/>',
    },
    "sparkles": {
        "category": "media",
        "label_zh": "灵感智能",
        "keywords": ["sparkles", "magic", "ai", "highlight", "灵感", "星光"],
        "body": '<path d="m12 3 1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9Z"/><path d="M19 3v3"/><path d="M17.5 4.5h3"/><path d="M5 17v2.5"/><path d="M3.75 18.25h2.5"/>',
    },
    "palette": {
        "category": "media",
        "label_zh": "色彩色板",
        "keywords": ["palette", "color", "theme", "design", "色彩", "色板"],
        "body": '<path d="M12 3a9 9 0 0 0 0 18h1.5a2.5 2.5 0 0 0 0-5H12a2 2 0 0 1-2-2 2 2 0 0 1 2-2h5a4 4 0 0 0 4-4 5 5 0 0 0-9-5Z"/><circle cx="7.5" cy="10.5" r="1"/><circle cx="10.5" cy="7.5" r="1"/><circle cx="15.5" cy="8.5" r="1"/>',
    },
    "share": {
        "category": "media",
        "label_zh": "分享传播",
        "keywords": ["share", "network", "export", "social", "分享", "分发"],
        "body": '<circle cx="18" cy="5.5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="18.5" r="2.5"/><path d="m8.2 10.8 7.6-4.1"/><path d="m8.2 13.2 7.6 4.1"/>',
    },
    "download": {
        "category": "file",
        "label_zh": "下载导出",
        "keywords": ["download", "export", "save", "file", "下载", "导出"],
        "body": '<path d="M12 3v12"/><path d="m7.5 10.5 4.5 4.5 4.5-4.5"/><path d="M4 17.5V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1.5"/>',
    },
    "upload": {
        "category": "file",
        "label_zh": "上传导入",
        "keywords": ["upload", "import", "cloud", "file", "上传", "导入"],
        "body": '<path d="M12 15V3"/><path d="m7.5 7.5 4.5-4.5 4.5 4.5"/><path d="M4 17.5V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-1.5"/>',
    },
    "lock": {
        "category": "file",
        "label_zh": "安全锁定",
        "keywords": ["lock", "security", "private", "auth", "安全", "锁定"],
        "body": '<rect x="4.5" y="11" width="15" height="10" rx="2"/><path d="M8 11V7.5a4 4 0 0 1 8 0V11"/>',
    },
    "user": {
        "category": "file",
        "label_zh": "用户成员",
        "keywords": ["user", "account", "profile", "person", "用户", "成员"],
        "body": '<circle cx="12" cy="8" r="4"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/>',
    },
}

_ICON_CATEGORY_LABELS: dict[str, str] = {
    "navigation": "导航",
    "action": "操作",
    "status": "状态",
    "data": "数据",
    "media": "媒体",
    "file": "文件",
    "custom": "自定义",
}

_DANGEROUS_SVG_TAGS: frozenset[str] = frozenset({"script", "foreignobject", "iframe", "object", "embed"})
_BLOAT_SVG_TAGS: frozenset[str] = frozenset({"metadata", "title", "desc"})


def _svg_local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[-1]
    return tag


def _format_stroke_width(val: float) -> str:
    return f"{val:.2f}".rstrip("0").rstrip(".")


def _sanitize_and_optimize_svg(
    raw_svg: str,
    *,
    name: str,
    target_stroke_width: float = 1.75,
) -> dict[str, Any]:
    """纯 Python XML 规范体检与 SVGO 级安全瘦身：去脚本/事件/冗余元数据，归一化 24×24 viewBox 与 currentColor。"""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    raw_bytes = len(raw_svg.encode("utf-8"))
    cleaned_src = re.sub(r"<!--.*?-->", "", raw_svg, flags=re.DOTALL).strip()
    root = ET.fromstring(cleaned_src)

    warnings: list[str] = []
    if _svg_local_tag(root.tag).lower() != "svg":
        raise ValueError(f"图标 {name!r} 根节点不是 <svg>：{root.tag}")

    raw_vb = re.sub(r"\s+", " ", (root.attrib.get("viewBox") or "").strip())
    grid_compliant = raw_vb == "0 0 24 24"
    if not grid_compliant:
        warnings.append(f"{name}: viewBox={raw_vb or 'missing'} 偏离标准 0 0 24 24，已自动归一化")
    root.attrib["viewBox"] = "0 0 24 24"

    def _clean_attrs(elem: ET.Element) -> None:
        to_remove: list[str] = []
        updates: dict[str, str] = {}
        for k, v in list(elem.attrib.items()):
            local_k = _svg_local_tag(k)
            lk = local_k.lower()
            if lk.startswith("on"):
                to_remove.append(k)
                warnings.append(f"{name}: 移除危险事件属性 {local_k}")
                continue
            if lk in ("href", "xlink:href") and str(v or "").strip().lower().startswith("javascript:"):
                to_remove.append(k)
                warnings.append(f"{name}: 移除危险脚本链接 {local_k}")
                continue
            if "inkscape" in k.lower() or "sodipodi" in k.lower() or lk in ("data-name", "space"):
                to_remove.append(k)
                continue
            if lk == "stroke":
                val = str(v or "").strip()
                if val and val.lower() not in ("none", "currentcolor", "transparent", "inherit"):
                    updates[k] = "currentColor"
            if lk == "stroke-width":
                try:
                    sw_num = float(str(v or "").strip().replace("px", ""))
                    if abs(sw_num - target_stroke_width) > 0.05:
                        warnings.append(
                            f"{name}: stroke-width={sw_num:g} 偏离基准 {target_stroke_width:g}"
                        )
                except ValueError:
                    pass
        for k in to_remove:
            elem.attrib.pop(k, None)
        for k, v in updates.items():
            elem.attrib[k] = v

    def _walk(parent: ET.Element) -> None:
        _clean_attrs(parent)
        if parent.text is not None:
            parent.text = parent.text.strip() or None
        if parent.tail is not None:
            parent.tail = parent.tail.strip() or None
        kept_children: list[ET.Element] = []
        for child in list(parent):
            lt = _svg_local_tag(child.tag).lower()
            if lt in _DANGEROUS_SVG_TAGS:
                warnings.append(f"{name}: 已安全剥离危险节点 <{lt}>")
                continue
            if lt in _BLOAT_SVG_TAGS:
                continue
            _walk(child)
            if lt == "defs" and len(child) == 0:
                continue
            kept_children.append(child)
        parent[:] = kept_children

    _walk(root)

    sw_str = _format_stroke_width(target_stroke_width)
    root.attrib["width"] = "24"
    root.attrib["height"] = "24"
    root.attrib.setdefault("fill", "none")
    root.attrib["stroke"] = "currentColor"
    root.attrib["stroke-width"] = sw_str
    root.attrib.setdefault("stroke-linecap", "round")
    root.attrib.setdefault("stroke-linejoin", "round")
    for attr_drop in ("id", "version", "x", "y", "class"):
        root.attrib.pop(attr_drop, None)

    opt_svg = ET.tostring(root, encoding="unicode", method="xml")
    if 'xmlns="http://www.w3.org/2000/svg"' not in opt_svg:
        opt_svg = opt_svg.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    opt_svg = re.sub(r">\s+<", "><", opt_svg).strip()

    inner_parts: list[str] = []
    for child in root:
        frag = ET.tostring(child, encoding="unicode", method="xml")
        frag = frag.replace(' xmlns="http://www.w3.org/2000/svg"', "")
        frag = re.sub(r">\s+<", "><", frag).strip()
        inner_parts.append(frag)
    inner_markup = "".join(inner_parts)

    opt_bytes = len(opt_svg.encode("utf-8"))
    return {
        "name": name,
        "optimized_svg": opt_svg,
        "inner_markup": inner_markup,
        "grid_compliant": grid_compliant,
        "raw_bytes": raw_bytes,
        "optimized_bytes": opt_bytes,
        "warnings": warnings,
    }


def _render_icons_catalog_html(
    *,
    brand_name: str,
    palette_name: str,
    prefix: str,
    stroke_width: float,
    icons: list[dict[str, Any]],
    grid_compliance_rate: float,
    compression_pct: float,
    audit_warnings: list[str],
) -> str:
    """生成零 CDN、浅/深双模式离线 SVG 图标速查与视觉重量审计站（通过 ui_audit 0E/0W + 320px 零溢出）。"""
    theme = resolve_theme(palette_name=palette_name) or build_poster_palette()
    tokens = build_semantic_tokens(theme["accent"])
    light_vars = dict(build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(build_mode_vars(tokens["dark"], is_dark=True))

    def _var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())

    esc_brand = html.escape(brand_name)
    esc_pal = html.escape(palette_name)
    esc_prefix = html.escape(prefix)
    sw_str = _format_stroke_width(stroke_width)
    gen_at = datetime.now().strftime("%Y-%m-%d %H:%M")

    # 分类统计
    cat_counts: dict[str, int] = defaultdict(int)
    for ic in icons:
        cat_counts[str(ic.get("category") or "custom")] += 1

    cat_buttons = [
        f'<button type="button" class="pill-btn" data-cat="all" aria-pressed="true">全部 ({len(icons)})</button>'
    ]
    for cat_key in ("navigation", "action", "status", "data", "media", "file", "custom"):
        cnt = cat_counts.get(cat_key, 0)
        if cnt > 0:
            label = _ICON_CATEGORY_LABELS.get(cat_key, cat_key)
            cat_buttons.append(
                f'<button type="button" class="pill-btn" data-cat="{html.escape(cat_key, quote=True)}" aria-pressed="false">{html.escape(label)} ({cnt})</button>'
            )

    cards_html: list[str] = []
    for ic in icons:
        name = str(ic["name"])
        symbol_id = str(ic["symbol_id"])
        cat = str(ic.get("category") or "custom")
        label_zh = str(ic.get("label_zh") or name)
        kw_str = " ".join(str(x) for x in (ic.get("keywords") or [name, label_zh, cat])).lower()
        esc_name = html.escape(name)
        esc_name_attr = html.escape(name, quote=True)
        esc_label = html.escape(label_zh)
        esc_kw = html.escape(kw_str, quote=True)
        esc_sym = html.escape(symbol_id, quote=True)
        cat_zh = html.escape(_ICON_CATEGORY_LABELS.get(cat, cat))
        inner = str(ic["inner_markup"])
        opt_b = int(ic["optimized_bytes"])
        cards_html.append(
            f'<article class="icon-card" data-name="{esc_name_attr}" data-cat="{html.escape(cat, quote=True)}" data-kw="{esc_kw}">'
            f'  <div class="icon-stage">'
            f'    <div class="grid-overlay" aria-hidden="true"></div>'
            f'    <svg class="icon-glyph" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{inner}</svg>'
            f'  </div>'
            f'  <div class="icon-meta">'
            f'    <h3 class="icon-name">{esc_name}</h3>'
            f'    <p class="icon-sub">{esc_label} · {cat_zh} · {opt_b} B</p>'
            f'  </div>'
            f'  <button type="button" class="copy-btn" data-copy-name="{esc_name_attr}" data-copy-sym="{esc_sym}" aria-label="复制图标 {esc_name_attr} 调用代码">复制代码</button>'
            f'</article>'
        )

    warnings_html = ""
    if audit_warnings:
        li_items = "".join(f"<li>{html.escape(w)}</li>" for w in audit_warnings[:12])
        warnings_html = (
            '<section class="audit-section" aria-labelledby="audit-heading">'
            '  <h2 id="audit-heading">XML 规范体检提醒</h2>'
            f'  <ul class="audit-list">{li_items}</ul>'
            "</section>"
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} · SVG 图标系统速查与视觉重量审计站</title>
<style>
:root {{
  color-scheme: light dark;
{_var_lines(light_vars)}
  --icon-size: 24px;
  --icon-stroke: {sw_str};
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_var_lines(light_vars)}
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
  font-size: 1.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
}}
.toolbar {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
  margin-bottom: 20px;
}}
.toolbar-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px;
}}
.search-group {{
  display: flex;
  flex-direction: column;
  gap: 4px;
  flex: 1 1 220px;
  min-width: 0;
}}
.search-group label, .ctrl-label {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.search-input {{
  width: 100%;
  min-width: 0;
  padding: 8px 12px;
  border-radius: 10px;
  border: 1px solid var(--border-strong);
  background-color: var(--bg);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.9375rem;
}}
.search-input:focus-visible, .pill-btn:focus-visible, .ctrl-btn:focus-visible, .copy-btn:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.ctrl-group {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}}
.pill-btn, .ctrl-btn, .copy-btn {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.8125rem;
  font-weight: 600;
  line-height: 1.3;
  padding: 6px 12px;
  border-radius: 999px;
  cursor: pointer;
}}
.pill-btn:hover, .ctrl-btn:hover, .copy-btn:hover {{
  background-color: var(--surface-alt);
}}
.pill-btn[aria-pressed="true"], .ctrl-btn[aria-pressed="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.status-bar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  margin-bottom: 14px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
h2 {{
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.icon-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(172px, 1fr));
  gap: 14px;
}}
.icon-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 14px;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 10px;
  min-width: 0;
}}
.icon-card[hidden] {{
  display: none;
}}
.icon-stage {{
  position: relative;
  width: 72px;
  height: 72px;
  border-radius: 10px;
  background-color: var(--bg);
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--fg);
}}
.grid-overlay {{
  position: absolute;
  inset: 0;
  border-radius: 10px;
  pointer-events: none;
  opacity: 0;
  background-image:
    linear-gradient(to right, var(--border-strong) 1px, transparent 1px),
    linear-gradient(to bottom, var(--border-strong) 1px, transparent 1px);
  background-size: 12px 12px;
}}
body.show-grid .grid-overlay {{
  opacity: 0.45;
}}
.icon-glyph {{
  width: var(--icon-size);
  height: var(--icon-size);
  stroke-width: var(--icon-stroke);
  display: block;
  position: relative;
  z-index: 1;
}}
.icon-meta {{
  text-align: center;
  min-width: 0;
  width: 100%;
}}
.icon-name {{
  margin: 0;
  font-family: var(--font-mono);
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.icon-sub {{
  margin: 3px 0 0;
  font-size: 0.8125rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.copy-btn {{
  width: 100%;
  border-radius: 8px;
}}
.audit-section {{
  margin-top: 28px;
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 16px;
}}
.audit-list {{
  margin: 10px 0 0;
  padding-left: 20px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.site-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
@media (max-width: 720px) {{
  .kpi-strip {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 420px) {{
  .kpi-strip {{
    grid-template-columns: 1fr;
  }}
  .icon-grid {{
    grid-template-columns: 1fr;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">{esc_brand} · ICON SYSTEM PIPELINE</p>
      <h1>SVG 图标系统速查与视觉重量审计站</h1>
      <p class="subtitle">严格 24×24 网格基线 · 前缀 <code>{esc_prefix}-</code> · 色板 {esc_pal} · 生成于 {gen_at}</p>
    </div>
    <div class="ctrl-group">
      <button type="button" id="btn-grid" class="ctrl-btn" aria-pressed="false">显示网格线</button>
      <button type="button" id="btn-theme" class="ctrl-btn" aria-pressed="false">切换为深色</button>
    </div>
  </header>

  <main>
    <section class="kpi-strip" aria-label="图标编译关键指标">
      <div class="kpi-card">
        <span class="kpi-label">图标总数</span>
        <span class="kpi-value">{len(icons)}</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">24×24 网格合规率</span>
        <span class="kpi-value">{grid_compliance_rate:.1f}%</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">体积压缩率</span>
        <span class="kpi-value">{compression_pct:.1f}%</span>
      </div>
      <div class="kpi-card">
        <span class="kpi-label">基准描边权重</span>
        <span class="kpi-value">{sw_str}px</span>
      </div>
    </section>

    <section class="toolbar" aria-label="图标检索与视觉权重控制">
      <div class="toolbar-row">
        <div class="search-group">
          <label for="icon-search">实时检索图标名称或中文关键词</label>
          <input id="icon-search" class="search-input" type="search" placeholder="输入关键词，例如 search / 设置 / chart...">
        </div>
        <div class="ctrl-group" role="group" aria-label="预览尺寸切换">
          <span class="ctrl-label">尺寸</span>
          <button type="button" class="pill-btn size-btn" data-size="16" aria-pressed="false">16px</button>
          <button type="button" class="pill-btn size-btn" data-size="24" aria-pressed="true">24px</button>
          <button type="button" class="pill-btn size-btn" data-size="32" aria-pressed="false">32px</button>
          <button type="button" class="pill-btn size-btn" data-size="48" aria-pressed="false">48px</button>
        </div>
        <div class="ctrl-group" role="group" aria-label="描边权重切换">
          <span class="ctrl-label">描边</span>
          <button type="button" class="pill-btn stroke-btn" data-stroke="1.25" aria-pressed="false">1.25px</button>
          <button type="button" class="pill-btn stroke-btn" data-stroke="1.75" aria-pressed="true">1.75px</button>
          <button type="button" class="pill-btn stroke-btn" data-stroke="2.25" aria-pressed="false">2.25px</button>
        </div>
      </div>
      <div class="toolbar-row" role="group" aria-label="图标分类过滤">
        {"".join(cat_buttons)}
      </div>
    </section>

    <div class="status-bar">
      <h2>全量矢量图标目录</h2>
      <p id="live-status" aria-live="polite">当前显示 {len(icons)} / {len(icons)} 枚图标</p>
    </div>

    <section class="icon-grid" id="icon-grid" aria-label="矢量图标列表">
      {"".join(cards_html)}
    </section>

    {warnings_html}
  </main>

  <footer class="site-footer">
    由 yf-design SVG 图标工程化编译器离线生成 · 零外链零 CDN · 同步输出 sprite.svg / Icon.tsx / Icon.vue / icons.d.ts
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  const gridBtn = document.getElementById("btn-grid");
  const searchInput = document.getElementById("icon-search");
  const statusEl = document.getElementById("live-status");
  const cards = Array.from(document.querySelectorAll(".icon-card"));
  const catBtns = Array.from(document.querySelectorAll(".pill-btn[data-cat]"));
  const sizeBtns = Array.from(document.querySelectorAll(".size-btn"));
  const strokeBtns = Array.from(document.querySelectorAll(".stroke-btn"));
  let activeCat = "all";

  function syncThemeLabel() {{
    const isDark = root.getAttribute("data-theme") === "dark" ||
      (!root.getAttribute("data-theme") && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
    themeBtn.textContent = isDark ? "切换为浅色" : "切换为深色";
    themeBtn.setAttribute("aria-pressed", isDark ? "true" : "false");
  }}
  themeBtn.addEventListener("click", function () {{
    const cur = root.getAttribute("data-theme");
    const next = cur === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    syncThemeLabel();
  }});
  if (window.MutationObserver) {{
    new MutationObserver(syncThemeLabel).observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
  }}
  syncThemeLabel();

  gridBtn.addEventListener("click", function () {{
    const on = document.body.classList.toggle("show-grid");
    gridBtn.setAttribute("aria-pressed", on ? "true" : "false");
    gridBtn.textContent = on ? "隐藏网格线" : "显示网格线";
  }});

  function applyFilter() {{
    const q = (searchInput.value || "").trim().toLowerCase();
    let visible = 0;
    cards.forEach(function (card) {{
      const matchCat = activeCat === "all" || card.dataset.cat === activeCat;
      const matchQ = !q || (card.dataset.name || "").includes(q) || (card.dataset.kw || "").includes(q);
      const show = matchCat && matchQ;
      card.hidden = !show;
      if (show) visible += 1;
    }});
    statusEl.textContent = "当前显示 " + visible + " / " + cards.length + " 枚图标";
  }}

  searchInput.addEventListener("input", applyFilter);
  catBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      activeCat = btn.dataset.cat || "all";
      catBtns.forEach(function (b) {{ b.setAttribute("aria-pressed", b === btn ? "true" : "false"); }});
      applyFilter();
    }});
  }});

  sizeBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      root.style.setProperty("--icon-size", btn.dataset.size + "px");
      sizeBtns.forEach(function (b) {{ b.setAttribute("aria-pressed", b === btn ? "true" : "false"); }});
    }});
  }});

  strokeBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      root.style.setProperty("--icon-stroke", btn.dataset.stroke);
      strokeBtns.forEach(function (b) {{ b.setAttribute("aria-pressed", b === btn ? "true" : "false"); }});
    }});
  }});

  document.getElementById("icon-grid").addEventListener("click", function (ev) {{
    const btn = ev.target.closest(".copy-btn");
    if (!btn) return;
    const snippet = '<Icon name="' + btn.dataset.copyName + '" />';
    if (navigator.clipboard && navigator.clipboard.writeText) {{
      navigator.clipboard.writeText(snippet).catch(function () {{}});
    }}
    statusEl.textContent = "已复制调用代码：" + snippet;
  }});
}})();
</script>
</body>
</html>
"""


def build_icon_pipeline(
    out_dir: Path | str,
    *,
    src_dir: Path | str | None = None,
    brand_name: str = "Studio",
    palette_name: str = "warm-editorial",
    stroke_width: float = 1.75,
    prefix: str = "icon",
) -> dict[str, Any]:
    """Lucide / SVGO 级企业 SVG 图标系统编译器：XML 安全清洗瘦身 + Sprite/TS/React/Vue 多端产物 + 双模式审计速查站。"""
    if stroke_width <= 0:
        raise ValueError(f"stroke_width 必须大于 0，收到 {stroke_width}")
    clean_brand = (brand_name or "Studio").strip() or "Studio"
    clean_prefix = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(prefix or "icon")).strip("-") or "icon"
    sw_str = _format_stroke_width(float(stroke_width))

    out_root = Path(out_dir).resolve()
    svg_dir = out_root / "svg"
    svg_dir.mkdir(parents=True, exist_ok=True)

    raw_sources: list[dict[str, Any]] = []
    if src_dir is not None:
        src_root = Path(src_dir).resolve()
        if not src_root.is_dir():
            raise FileNotFoundError(f"图标源目录不存在：{src_root}")
        svg_files = sorted(src_root.glob("*.svg"))
        if not svg_files:
            raise ValueError(f"图标源目录未找到 .svg 文件：{src_root}")
        for fp in svg_files:
            icon_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", fp.stem.strip().lower()).strip("-") or "icon"
            raw_sources.append({
                "name": icon_name,
                "category": "custom",
                "label_zh": icon_name,
                "keywords": [icon_name, "custom"],
                "raw_svg": fp.read_text(encoding="utf-8"),
            })
    else:
        for icon_name, meta in BUILTIN_SYSTEM_ICONS.items():
            raw_svg = (
                f'<?xml version="1.0" encoding="UTF-8"?>\n'
                f'<!-- yf-design builtin icon: {icon_name} ({meta["label_zh"]}) -->\n'
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
                f'fill="none" stroke="currentColor" stroke-width="{sw_str}" '
                f'stroke-linecap="round" stroke-linejoin="round">\n'
                f'  <title>{html.escape(str(meta["label_zh"]))}</title>\n'
                f'  {meta["body"]}\n'
                f'</svg>\n'
            )
            raw_sources.append({
                "name": icon_name,
                "category": meta["category"],
                "label_zh": meta["label_zh"],
                "keywords": list(meta["keywords"]),
                "raw_svg": raw_svg,
            })

    compiled_icons: list[dict[str, Any]] = []
    all_warnings: list[str] = []
    total_raw_bytes = 0
    total_opt_bytes = 0
    compliant_count = 0
    symbol_parts: list[str] = []

    for src in raw_sources:
        res = _sanitize_and_optimize_svg(
            src["raw_svg"],
            name=src["name"],
            target_stroke_width=float(stroke_width),
        )
        icon_name = res["name"]
        symbol_id = f"{clean_prefix}-{icon_name}"
        svg_path = svg_dir / f"{icon_name}.svg"
        svg_path.write_text(res["optimized_svg"] + "\n", encoding="utf-8")

        if res["grid_compliant"]:
            compliant_count += 1
        total_raw_bytes += res["raw_bytes"]
        total_opt_bytes += res["optimized_bytes"]
        all_warnings.extend(res["warnings"])

        symbol_parts.append(
            f'<symbol id="{html.escape(symbol_id, quote=True)}" viewBox="0 0 24 24" '
            f'fill="none" stroke="currentColor" stroke-width="{sw_str}" '
            f'stroke-linecap="round" stroke-linejoin="round">{res["inner_markup"]}</symbol>'
        )
        compiled_icons.append({
            "name": icon_name,
            "symbol_id": symbol_id,
            "category": src["category"],
            "label_zh": src["label_zh"],
            "keywords": src["keywords"],
            "viewBox": "0 0 24 24",
            "grid_compliant": res["grid_compliant"],
            "raw_bytes": res["raw_bytes"],
            "optimized_bytes": res["optimized_bytes"],
            "svg_rel": f"svg/{icon_name}.svg",
            "inner_markup": res["inner_markup"],
        })

    icon_count = len(compiled_icons)
    grid_compliance_rate = round((compliant_count / icon_count) * 100.0, 2) if icon_count else 100.0
    compression_pct = (
        round(max(0.0, (1.0 - (total_opt_bytes / total_raw_bytes)) * 100.0), 2)
        if total_raw_bytes > 0
        else 0.0
    )

    # 1. sprite.svg
    sprite_path = out_root / "sprite.svg"
    sprite_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">'
        + "".join(symbol_parts)
        + "</svg>\n"
    )
    sprite_path.write_text(sprite_svg, encoding="utf-8")

    # 2. icons.d.ts
    dts_path = out_root / "icons.d.ts"
    union_members = " | ".join(f"'{ic['name']}'" for ic in compiled_icons)
    dts_content = (
        f"// Auto-generated by yf-design icon-pipeline for {clean_brand}\n"
        f"export type IconName = {union_members};\n"
        f"export declare const ICON_PREFIX: '{clean_prefix}';\n"
        f"export declare const ICON_NAMES: readonly IconName[];\n"
    )
    dts_path.write_text(dts_content, encoding="utf-8")

    # 3. Icon.tsx
    tsx_path = out_root / "Icon.tsx"
    tsx_content = (
        "import React from 'react';\n"
        "import type { IconName } from './icons';\n\n"
        "export interface IconProps extends Omit<React.SVGProps<SVGSVGElement>, 'name'> {\n"
        "  name: IconName;\n"
        "  size?: number | string;\n"
        "  strokeWidth?: number;\n"
        "  spritePath?: string;\n"
        "  'aria-label'?: string;\n"
        "  'aria-hidden'?: boolean;\n"
        "}\n\n"
        "export const Icon: React.FC<IconProps> = ({\n"
        "  name,\n"
        "  size = 24,\n"
        f"  strokeWidth = {sw_str},\n"
        "  spritePath = './sprite.svg',\n"
        "  'aria-label': ariaLabel,\n"
        "  'aria-hidden': ariaHidden,\n"
        "  ...rest\n"
        "}) => {\n"
        "  const isDecorative = ariaHidden !== undefined ? ariaHidden : !ariaLabel;\n"
        "  return (\n"
        "    <svg\n"
        "      width={size}\n"
        "      height={size}\n"
        "      viewBox=\"0 0 24 24\"\n"
        "      fill=\"none\"\n"
        "      stroke=\"currentColor\"\n"
        "      strokeWidth={strokeWidth}\n"
        "      strokeLinecap=\"round\"\n"
        "      strokeLinejoin=\"round\"\n"
        "      role={ariaLabel ? 'img' : undefined}\n"
        "      aria-label={ariaLabel}\n"
        "      aria-hidden={isDecorative ? true : undefined}\n"
        "      {...rest}\n"
        "    >\n"
        f"      <use href={{`${{spritePath}}#{clean_prefix}-${{name}}`}} />\n"
        "    </svg>\n"
        "  );\n"
        "};\n\n"
        "export default Icon;\n"
    )
    tsx_path.write_text(tsx_content, encoding="utf-8")

    # 4. Icon.vue
    vue_path = out_root / "Icon.vue"
    vue_content = (
        "<script setup lang=\"ts\">\n"
        "import { computed } from 'vue';\n"
        "import type { IconName } from './icons';\n\n"
        "interface Props {\n"
        "  name: IconName;\n"
        "  size?: number | string;\n"
        "  strokeWidth?: number;\n"
        "  spritePath?: string;\n"
        "  ariaLabel?: string;\n"
        "  ariaHidden?: boolean;\n"
        "}\n\n"
        "const props = withDefaults(defineProps<Props>(), {\n"
        "  size: 24,\n"
        f"  strokeWidth: {sw_str},\n"
        "  spritePath: './sprite.svg',\n"
        "});\n\n"
        f"const symbolHref = computed(() => `${{props.spritePath}}#{clean_prefix}-${{props.name}}`);\n"
        "const isDecorative = computed(() => (props.ariaHidden !== undefined ? props.ariaHidden : !props.ariaLabel));\n"
        "</script>\n\n"
        "<template>\n"
        "  <svg\n"
        "    :width=\"props.size\"\n"
        "    :height=\"props.size\"\n"
        "    viewBox=\"0 0 24 24\"\n"
        "    fill=\"none\"\n"
        "    stroke=\"currentColor\"\n"
        "    :stroke-width=\"props.strokeWidth\"\n"
        "    stroke-linecap=\"round\"\n"
        "    stroke-linejoin=\"round\"\n"
        "    :role=\"props.ariaLabel ? 'img' : undefined\"\n"
        "    :aria-label=\"props.ariaLabel\"\n"
        "    :aria-hidden=\"isDecorative ? 'true' : undefined\"\n"
        "  >\n"
        "    <use :href=\"symbolHref\" />\n"
        "  </svg>\n"
        "</template>\n"
    )
    vue_path.write_text(vue_content, encoding="utf-8")

    # 5. icons-catalog.html
    catalog_path = out_root / "icons-catalog.html"
    catalog_html = _render_icons_catalog_html(
        brand_name=clean_brand,
        palette_name=palette_name,
        prefix=clean_prefix,
        stroke_width=float(stroke_width),
        icons=compiled_icons,
        grid_compliance_rate=grid_compliance_rate,
        compression_pct=compression_pct,
        audit_warnings=all_warnings,
    )
    catalog_path.write_text(catalog_html, encoding="utf-8")

    # 6. icons_manifest.json
    manifest_icons = [
        {k: v for k, v in ic.items() if k != "inner_markup"}
        for ic in compiled_icons
    ]
    manifest_path = out_root / "icons_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "brand_name": clean_brand,
        "palette": palette_name,
        "prefix": clean_prefix,
        "stroke_width": float(stroke_width),
        "icon_count": icon_count,
        "grid_compliance_rate": grid_compliance_rate,
        "compression_pct": compression_pct,
        "raw_bytes": total_raw_bytes,
        "optimized_bytes": total_opt_bytes,
        "audit_warnings": all_warnings,
        "out_dir": str(out_root),
        "files": {
            "sprite_svg": str(sprite_path),
            "svg_dir": str(svg_dir),
            "icons_dts": str(dts_path),
            "icon_tsx": str(tsx_path),
            "icon_vue": str(vue_path),
            "manifest_json": str(manifest_path),
            "catalog_html": str(catalog_path),
        },
        "icons": manifest_icons,
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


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

    p_pipe = sub.add_parser("icon-pipeline", help="Lucide/SVGO 级企业 SVG 图标系统编译器（Sprite + TS/React/Vue + 双模式速查审计站）")
    p_pipe.add_argument("--out-dir", type=Path, required=True, help="图标系统输出目录")
    p_pipe.add_argument("--src-dir", type=Path, default=None, help="可选：自定义 SVG 源目录（省略则编译内置 24 枚系统图标）")
    p_pipe.add_argument("--brand", default="Studio", help="品牌或设计系统名称")
    p_pipe.add_argument("--palette", default="warm-editorial", help="OKLCH 预设色板名")
    p_pipe.add_argument("--stroke-width", type=float, default=1.75, help="统一基准描边宽度（默认 1.75）")
    p_pipe.add_argument("--prefix", default="icon", help="Sprite symbol ID 前缀（默认 icon）")
    p_pipe.add_argument("--json", dest="as_json", action="store_true")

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
    elif args.cmd == "icon-pipeline":
        res = build_icon_pipeline(
            args.out_dir,
            src_dir=args.src_dir,
            brand_name=args.brand,
            palette_name=args.palette,
            stroke_width=args.stroke_width,
            prefix=args.prefix,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"已编译 SVG 图标系统：{res['out_dir']}（{res['icon_count']} 枚图标 / "
                f"网格合规 {res['grid_compliance_rate']}% / 压缩 {res['compression_pct']}%）"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
