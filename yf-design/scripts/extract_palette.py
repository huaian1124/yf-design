"""从参考海报/产品主视觉/封面图提取视觉 DNA 调色板并生成零 Tailwind 的 theme.json。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any



sys.path.insert(0, str(Path(__file__).resolve().parent))
from palette import (
    FONT_PRESETS,
    _parse_hex,
    build_poster_palette,
    contrast_ratio,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
)


def extract_visual_dna(
    image_path: Path,
    *,
    title: str | None = None,
    font_style: str = "editorial-tech",
) -> dict[str, Any]:
    """量化采样参考图，提取主导背景极性、定制底色、品牌主色与完整 OKLCH 令牌。"""
    from PIL import Image
    if font_style not in FONT_PRESETS:
        raise ValueError(f"未知字体预设 {font_style!r}，可选：{', '.join(FONT_PRESETS)}")
    with Image.open(image_path) as raw:
        rgb = raw.convert("RGB")
        rgb.thumbnail((160, 160), Image.Resampling.BILINEAR)
        quant = rgb.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
        pal_raw = quant.getpalette() or []
        hist = quant.histogram()

    clusters: list[tuple[int, str, float, float, float]] = []
    total_px = sum(hist[:12]) or 1
    for idx in range(12):
        cnt = hist[idx]
        if cnt <= 0:
            continue
        r, g, b = pal_raw[idx * 3 : idx * 3 + 3]
        hx = f"#{r:02X}{g:02X}{b:02X}"
        L, C, h = hex_to_oklch(hx)
        clusters.append((cnt, hx, L, C, h))
    clusters.sort(key=lambda item: -item[0])
    if not clusters:
        raise ValueError(f"无法从参考图提取颜色：{image_path}")

    bg_candidates = [c for c in clusters if c[3] <= 0.10] or clusters
    _, _, bg_L, bg_C, bg_h = bg_candidates[0]
    polarity = "dark" if bg_L < 0.52 else "light"
    if polarity == "dark":
        tuned_bg = oklch_to_hex(max(0.14, min(0.25, bg_L)), min(0.032, bg_C), bg_h)
    else:
        tuned_bg = oklch_to_hex(max(0.93, min(0.97, bg_L)), min(0.020, bg_C), bg_h)
    bg_hex = nudge_away_from_tailwind(tuned_bg)

    accent_pool = [c for c in clusters if c[3] >= 0.055]
    if accent_pool:
        accent_pool.sort(key=lambda c: -(c[3] * (0.4 + 0.6 * min(1.0, (c[0] / total_px) * 6.0))))
        _, _, aL, aC, ah = accent_pool[0]
        target_L = max(0.58, min(0.76, aL)) if polarity == "dark" else max(0.42, min(0.58, aL))
        tuned_accent = oklch_to_hex(target_L, max(0.085, min(0.21, aC)), ah)
    else:
        tuned_accent = "#D46B43" if polarity == "dark" else "#B84A27"
    accent_hex = nudge_away_from_tailwind(tuned_accent)
    if polarity == "dark" and contrast_ratio(_parse_hex(accent_hex), _parse_hex(bg_hex)) < 3.6:
        ac_L, ac_C, ac_h = hex_to_oklch(accent_hex)
        for _ in range(18):
            ac_L = min(0.88, ac_L + 0.025)
            cand = nudge_away_from_tailwind(oklch_to_hex(ac_L, ac_C, ac_h))
            accent_hex = cand
            if contrast_ratio(_parse_hex(cand), _parse_hex(bg_hex)) >= 3.6:
                break

    extracted_ink: str | None = None
    if polarity == "dark":
        light_clusters = [c for c in clusters if c[2] >= 0.78]
        if light_clusters:
            light_clusters.sort(key=lambda c: -(c[0] * (1.0 if c[3] <= 0.08 else 0.45)))
            _, _, hl_L, hl_C, hl_h = light_clusters[0]
            ink_L = max(0.93, min(0.965, hl_L))
            ink_C = min(0.024, max(0.006, hl_C))
            cand_ink = nudge_away_from_tailwind(oklch_to_hex(ink_L, ink_C, hl_h))
            while contrast_ratio(_parse_hex(cand_ink), _parse_hex(bg_hex)) < 7.0 and ink_L < 0.975:
                ink_L = min(0.975, ink_L + 0.015)
                cand_ink = nudge_away_from_tailwind(oklch_to_hex(ink_L, ink_C, hl_h))
            extracted_ink = cand_ink

    pal = build_poster_palette(accent_hex, polarity, bg_hex=bg_hex, ink_hex=extracted_ink)
    ink_hex = nudge_away_from_tailwind(pal["semantic"]["text_primary"])
    theme = {
        "title": title or image_path.stem,
        "font_style": font_style,
        "polarity": polarity,
        "bg": bg_hex,
        "ink": ink_hex,
        "accent": accent_hex,
        "palette_source": image_path.name,
    }
    return {
        "ok": True,
        "source": str(image_path),
        "polarity": polarity,
        "theme": theme,
        "shadow_tint": pal["shadow_tint"],
        "surfaces": pal["surfaces"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="参考海报/产品主视觉路径（PNG/JPG/WEBP）")
    parser.add_argument("--out", type=Path, help="可选：写入 theme.json 供 poster.py --theme 直接读取")
    parser.add_argument("--title", help="可选：写入 theme.json 的标题")
    parser.add_argument("--font-style", default="editorial-tech", choices=sorted(FONT_PRESETS),
                        help="字体预设（默认 editorial-tech）")
    parser.add_argument("--compact", action="store_true", help="输出单行紧凑 JSON 节省上下文 Token")
    args = parser.parse_args(argv)

    if args.out and args.out.resolve() == args.image.resolve():
        parser.error("主题文件不能覆盖参考图。")
    result = extract_visual_dna(args.image, title=args.title, font_style=args.font_style)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result["theme"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["written"] = str(args.out)
    if args.compact:
        slim = {
            "ok": True, "polarity": result["polarity"], "bg": result["theme"]["bg"],
            "ink": result["theme"]["ink"], "accent": result["theme"]["accent"],
            "shadow_tint": result["shadow_tint"],
        }
        if args.out:
            slim["written"] = str(args.out)
        print(json.dumps(slim, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
