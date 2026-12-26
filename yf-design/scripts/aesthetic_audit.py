"""平面海报灰度明度分层审计与全彩/黑白对照拼图生成器（去色看黑白大关系，零新增依赖）。"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps

from _common import find_system_font, has_cjk

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def _load_label_font(size: int = 16, *, cjk: bool = False):
    """跨平台优先加载支持中英文的清晰 TrueType 字体，彻底避免默认位图字体模糊与缺字。"""
    font_path = find_system_font(cjk=cjk)
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            pass
    return ImageFont.load_default()


def _measure_text_width(draw: ImageDraw.ImageDraw, text: str, font: Any) -> float:
    if hasattr(draw, "textlength"):
        return float(draw.textlength(text, font=font))
    box = draw.textbbox((0, 0), text, font=font)
    return float(box[2] - box[0])


def _percentiles_from_hist(hist: list[int], pcts: tuple[float, ...]) -> list[int]:
    total = sum(hist) or 1
    out: list[int] = []
    for p in pcts:
        target = total * (p / 100.0)
        acc = 0
        val = 255
        for idx, cnt in enumerate(hist):
            acc += cnt
            if acc >= target:
                val = idx
                break
        out.append(val)
    return out


def analyze_poster_image(path: Path) -> dict[str, Any]:
    """计算单张海报的灰度动态跨度（P99-P01）、明暗极性与三区色调占比。"""
    with Image.open(path) as raw:
        w, h = raw.size
        gray = ImageOps.grayscale(raw)
        hist = gray.histogram()
    p01, p50, p99 = _percentiles_from_hist(hist, (1.0, 50.0, 99.0))
    total = sum(hist) or 1
    dark_ratio = sum(hist[:72]) / total
    mid_ratio = sum(hist[72:184]) / total
    light_ratio = sum(hist[184:]) / total
    span = p99 - p01
    polarity = "dark" if p50 < 120 else "light"
    return {
        "file": path.name,
        "size": [w, h],
        "polarity": polarity,
        "p01": p01,
        "p50": p50,
        "p99": p99,
        "dynamic_span": span,
        "clear_hierarchy": span >= 110,
        "zones": {
            "dark_pct": round(dark_ratio * 100, 1),
            "mid_pct": round(mid_ratio * 100, 1),
            "light_pct": round(light_ratio * 100, 1),
        },
    }


def render_compare_sheet(
    images: list[Path],
    out_path: Path,
    *,
    thumb_h: int = 540,
    items: list[dict[str, Any]] | None = None,
) -> Path:
    """将每张海报按「左全彩 · 右黑白灰度」并排拼合，双层顶栏彻底消除标题碰撞与右缘裁切。"""
    pad = 24
    label_h = 54
    need_cjk = any(has_cjk(p.name) for p in images)
    title_font = _load_label_font(16, cjk=need_cjk)
    sub_font = _load_label_font(13, cjk=False)
    measure_draw = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    gray_lbl_w = _measure_text_width(measure_draw, "GRAYSCALE", sub_font)

    span_map = {it["file"]: it["dynamic_span"] for it in (items or [])}
    rows: list[tuple[Image.Image, Image.Image, str]] = []
    max_row_w = 0
    max_header_w = 0.0
    for p in images:
        with Image.open(p) as raw:
            rgb = raw.convert("RGB")
            scale = thumb_h / max(1, rgb.height)
            tw = max(120, round(rgb.width * scale))
            color_im = rgb.resize((tw, thumb_h), Image.Resampling.LANCZOS)
            gray_im = ImageOps.grayscale(color_im).convert("RGB")
            span_val = span_map.get(p.name)
            if span_val is not None:
                title_lbl = f"{p.name} ({rgb.width}x{rgb.height})  ·  SPAN {span_val} (P99-P01)"
            else:
                title_lbl = f"{p.name} ({rgb.width}x{rgb.height})  ·  LUMINANCE HIERARCHY"
            rows.append((color_im, gray_im, title_lbl))
            max_row_w = max(max_row_w, tw * 2 + pad)
            title_w = _measure_text_width(measure_draw, title_lbl, title_font)
            sub_end_w = tw + pad + gray_lbl_w
            max_header_w = max(max_header_w, title_w, sub_end_w)

    canvas_w = max(max_row_w, int(math.ceil(max_header_w))) + pad * 2
    canvas_h = pad + len(rows) * (thumb_h + label_h + pad)
    sheet = Image.new("RGB", (canvas_w, canvas_h), (24, 22, 20))
    draw = ImageDraw.Draw(sheet)
    y = pad
    for color_im, gray_im, title_lbl in rows:
        tw = color_im.width
        sheet.paste(color_im, (pad, y + label_h))
        sheet.paste(gray_im, (pad + tw + pad, y + label_h))
        draw.text((pad, y + 4), title_lbl, fill=(244, 239, 230), font=title_font)
        draw.text((pad, y + 29), "COLOR", fill=(210, 203, 191), font=sub_font)
        draw.text((pad + tw + pad, y + 29), "GRAYSCALE", fill=(210, 203, 191), font=sub_font)
        y += thumb_h + label_h + pad
    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path, format="PNG", optimize=True)
    return out_path


def audit_targets(targets: list[Path], *, out_sheet: Path | None = None) -> dict[str, Any]:
    files: list[Path] = []
    for t in targets:
        if t.is_dir():
            files.extend(
                sorted(p for p in t.iterdir()
                       if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES
                       and not p.name.startswith("overview-"))
            )
        elif t.is_file() and t.suffix.lower() in IMAGE_SUFFIXES:
            files.append(t)
    if not files:
        raise ValueError("未找到可审计的 PNG/JPG/WEBP 海报成品。")

    sheet_path = out_sheet or (files[0].parent / "overview-aesthetic.png")
    if sheet_path.resolve() in {p.resolve() for p in files}:
        raise ValueError("对照图不能覆盖原图，请另选路径。")
    items = [analyze_poster_image(p) for p in files]
    warnings: list[str] = []
    for item in items:
        if not item["clear_hierarchy"]:
            warnings.append(
                f"{item['file']} 灰度动态跨度仅 {item['dynamic_span']}（P99={item['p99']}, P01={item['p01']} < 110），画面偏灰易糊成一团。"
            )
    render_compare_sheet(files, sheet_path, items=items)
    min_span = min(it["dynamic_span"] for it in items)
    avg_span = round(sum(it["dynamic_span"] for it in items) / len(items), 1)
    return {
        "ok": len(warnings) == 0,
        "count": len(items),
        "min_span": min_span,
        "avg_span": avg_span,
        "all_clear_hierarchy": all(it["clear_hierarchy"] for it in items),
        "compare_sheet": str(sheet_path),
        "items": items,
        "warnings": warnings,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path, help="待审计的海报文件或输出目录")
    parser.add_argument("--out", type=Path, help="全彩+黑白灰度对照图输出路径")
    parser.add_argument("--compact", action="store_true", help="输出单行紧凑 JSON 摘要")
    args = parser.parse_args(argv)

    try:
        result = audit_targets(args.paths, out_sheet=args.out)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.compact:
        slim = {
            "ok": result["ok"], "count": result["count"],
            "min_span": result["min_span"], "avg_span": result["avg_span"],
            "all_clear_hierarchy": result["all_clear_hierarchy"],
            "compare_sheet": result["compare_sheet"], "warnings": result["warnings"],
        }
        print(json.dumps(slim, ensure_ascii=False))
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
