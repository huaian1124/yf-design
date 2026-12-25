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

SVG_STYLES: tuple[str, ...] = ("hexagon", "monogram", "circle-badge", "minimal-grid", "diamond")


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
    """零外部 API 依赖，基于 OKLCH 策展色板生成 5 种精致可编辑几何原语品牌 SVG（支持纯图标、字标横排与透明底）。"""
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
    mono = html.escape(raw_mono)
    mono_first = html.escape(raw_mono[0])
    font_stack = "'Noto Sans SC','Microsoft YaHei','PingFang SC','Segoe UI',system-ui,sans-serif"
    mono_size = 34 if len(raw_mono) == 1 else 28

    if style_key == "hexagon":
        mark = (
            f'<polygon points="60,12 102,36 102,84 60,108 18,84 18,36" fill="{badge_fill}"/>'
            f'<polygon points="60,21 94,40.5 94,79.5 60,99 26,79.5 26,40.5" fill="none" stroke="{badge_ring}" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{font_stack}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )
    elif style_key == "monogram":
        mark = (
            f'<rect x="14" y="14" width="92" height="92" rx="22" fill="{accent_soft}" stroke="{accent}" stroke-width="3"/>'
            f'<line x1="28" y1="92" x2="92" y2="28" stroke="{border}" stroke-width="2"/>'
            f'<circle cx="90" cy="30" r="5" fill="{accent}"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{font_stack}" font-size="{mono_size + 2}" font-weight="700" fill="{mono_fg}">{mono}</text>'
        )
    elif style_key == "circle-badge":
        mark = (
            f'<circle cx="60" cy="60" r="48" fill="{badge_fill}"/>'
            f'<circle cx="60" cy="60" r="39" fill="none" stroke="{badge_ring}" stroke-width="2" stroke-dasharray="4 3"/>'
            f'<line x1="28" y1="60" x2="36" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<line x1="84" y1="60" x2="92" y2="60" stroke="{badge_ring}" stroke-width="2" stroke-linecap="round"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{font_stack}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
        )
    elif style_key == "minimal-grid":
        mark = (
            f'<rect x="16" y="16" width="40" height="40" rx="9" fill="{badge_fill}"/>'
            f'<rect x="64" y="16" width="40" height="40" rx="9" fill="{accent_soft}" stroke="{accent}" stroke-width="2"/>'
            f'<rect x="16" y="64" width="40" height="40" rx="9" fill="{accent_dark}"/>'
            f'<circle cx="84" cy="84" r="20" fill="{ink}"/>'
            f'<text x="36" y="36.5" text-anchor="middle" dominant-baseline="central" font-family="{font_stack}" font-size="24" font-weight="700" fill="{on_accent}">{mono_first}</text>'
        )
    else:  # diamond
        mark = (
            f'<polygon points="60,10 110,60 60,110 10,60" fill="{accent_dark}"/>'
            f'<polygon points="60,20 100,60 60,100 20,60" fill="{badge_fill}" stroke="{badge_ring}" stroke-width="2"/>'
            f'<text x="60" y="62" text-anchor="middle" dominant-baseline="central" font-family="{font_stack}" font-size="{mono_size}" font-weight="700" fill="{on_accent}">{mono}</text>'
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
    p_qr.add_argument("--ec", choices=("L", "M"), default="M", help="纠错等级（L/M，默认 M）")
    p_qr.add_argument("--quiet-zone", type=int, default=4, help="静区模块数（默认 4）")
    p_qr.add_argument("--module-px", type=int, default=8, help="单模块输出像素宽度（默认 8）")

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
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
