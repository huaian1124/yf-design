"""yf-design v5.49.0 Pillar 3: 工业级 PDF/X-4 专色烫金/局部 UV 叠印印前通道生成器。

零新增第三方依赖，仅使用项目已安装的 PyMuPDF (`fitz`) 与 Pillow：
- 注入真实 PDF `/Separation /<Channel> /DeviceCMYK` 专色色彩空间（Type 2 Tint Transform）
- 注入 `/ExtGState` 叠印字典 (`/OP true /op true /OPM 1`)
- 输出矢量专色路径（`rect` / `circle` / `frame`），并写入 `TrimBox` / `BleedBox` 与 PDF/X-4 `OutputIntent` (`FOGRA39`)
- 支持 `inspect_spot_channels()` 原始 PDF 对象级核验
- 支持生成左右双栏印前打样对照图（左：原稿 + 半透明专色叠层 + 裁切/出血虚线；右：独立专色版覆盖率与油墨规格）
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
from typing import Any



MM_TO_PT = 72.0 / 25.4
_CIRCLE_KAPPA = 0.5522847498307936

SPOT_PRESETS: dict[str, dict[str, Any]] = {
    "Spot-Foil-Gold": {
        "cmyk": [0.0, 0.22, 0.78, 0.12],
        "hex": "#D4AF37",
        "label": "Metallic Gold Foil",
    },
    "Spot-Foil-Silver": {
        "cmyk": [0.08, 0.04, 0.02, 0.28],
        "hex": "#B8C2CC",
        "label": "Metallic Silver Foil",
    },
    "Spot-UV": {
        "cmyk": [0.65, 0.0, 0.25, 0.0],
        "hex": "#0EA5E9",
        "label": "Gloss Spot UV",
    },
    "Spot-Emboss": {
        "cmyk": [0.0, 0.72, 0.0, 0.0],
        "hex": "#DB2777",
        "label": "Blind Emboss Die",
    },
}

_PDF_NAME_UNSAFE_RE = re.compile(r"[^A-Za-z0-9._\-]+")
_SEP_RE = re.compile(r"/Separation\s*/([^\s/\[\]<>()]+)")
_SEP_C1_RE = re.compile(
    r"/Separation\s*/([^\s/\[\]<>()]+)\s*/DeviceCMYK\s*<<[^>]*?/C1\s*\[\s*([^\]]+)\]",
    re.DOTALL,
)
_OP_TRUE_RE = re.compile(r"/OP\s+true\b")
_OP_LOWER_TRUE_RE = re.compile(r"/op\s+true\b")
_OPM_RE = re.compile(r"/OPM\s+(\d+)\b")
_INTENT_ID_RE = re.compile(r"/OutputConditionIdentifier\s*\(([^)]+)\)")


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    s = str(hex_color or "#D4AF37").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return (212, 175, 55)
    try:
        return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
    except ValueError:
        return (212, 175, 55)


def _sanitize_pdf_name(name: str) -> str:
    cleaned = _PDF_NAME_UNSAFE_RE.sub("-", str(name or "").strip()).strip("-")
    return cleaned or "Spot-Custom"


def _resolve_channel_spec(region: dict[str, Any]) -> dict[str, Any]:
    raw_name = str(
        region.get("channel")
        or region.get("spot")
        or region.get("preset")
        or region.get("name")
        or "Spot-Foil-Gold"
    ).strip()

    # Exact or case-insensitive preset match
    matched_key: str | None = None
    for k in SPOT_PRESETS:
        if k.lower() == raw_name.lower():
            matched_key = k
            break

    if matched_key is not None:
        preset = SPOT_PRESETS[matched_key]
        cmyk = [float(v) for v in region.get("cmyk", preset["cmyk"])]
        hex_col = str(region.get("hex", preset["hex"]))
        label = str(region.get("label", preset["label"]))
        pdf_name = matched_key
    else:
        cmyk_raw = region.get("cmyk")
        if isinstance(cmyk_raw, (list, tuple)) and len(cmyk_raw) == 4:
            cmyk = [max(0.0, min(1.0, float(v))) for v in cmyk_raw]
        else:
            cmyk = [0.0, 0.22, 0.78, 0.12]
        hex_col = str(region.get("hex") or "#D4AF37")
        label = str(region.get("label") or raw_name)
        pdf_name = _sanitize_pdf_name(raw_name)

    tint_raw = region.get("tint", 1.0)
    tint = max(0.0, min(1.0, float(tint_raw)))
    return {
        "name": pdf_name,
        "cmyk": cmyk,
        "hex": hex_col,
        "rgb": _hex_to_rgb(hex_col),
        "label": label,
        "tint": tint,
    }


def _to_pt_value(val: float, axis_size_pt: float, units: str, img_axis_px: float | None = None) -> float:
    u = units.lower()
    if u in ("norm", "normalized", "fraction", "rel"):
        return float(val) * axis_size_pt
    if u == "mm":
        return float(val) * MM_TO_PT
    if u == "px" and img_axis_px and img_axis_px > 0:
        return (float(val) / float(img_axis_px)) * axis_size_pt
    return float(val)


def _infer_units(region: dict[str, Any]) -> str:
    explicit = region.get("units") or region.get("unit")
    if explicit:
        return str(explicit).strip().lower()
    # Heuristic: if all provided numeric geometry coords are within [0, 1], treat as normalized
    keys = ("x", "y", "w", "width", "h", "height", "x0", "y0", "x1", "y1", "cx", "cy", "r", "radius", "rx", "ry")
    vals: list[float] = []
    for k in keys:
        v = region.get(k)
        if isinstance(v, (int, float)):
            vals.append(float(v))
    if isinstance(region.get("rect"), (list, tuple)):
        vals.extend(float(v) for v in region["rect"] if isinstance(v, (int, float)))
    if vals and all(0.0 <= v <= 1.0 for v in vals):
        return "norm"
    return "pt"


def _normalize_region_geometry(
    region: dict[str, Any],
    trim_w_pt: float,
    trim_h_pt: float,
    *,
    bleed_pt: float,
    img_size_px: tuple[int, int] | None = None,
) -> dict[str, Any]:
    """将区域坐标转换为页面顶部为原点、单位 pt 的绝对几何描述（包含 bleed 偏移）。"""
    shape = str(region.get("shape") or region.get("type") or "rect").strip().lower()
    if shape == "ellipse":
        shape = "circle"
    if shape not in ("rect", "circle", "frame"):
        shape = "rect"

    units = _infer_units(region)
    img_w = img_size_px[0] if img_size_px else None
    img_h = img_size_px[1] if img_size_px else None

    if shape == "circle":
        if "cx" in region or "cy" in region:
            cx = _to_pt_value(float(region.get("cx", 0.5 if units == "norm" else trim_w_pt * 0.5)), trim_w_pt, units, img_w)
            cy = _to_pt_value(float(region.get("cy", 0.5 if units == "norm" else trim_h_pt * 0.5)), trim_h_pt, units, img_h)
            r_raw = region.get("r", region.get("radius"))
            rx_raw = region.get("rx", r_raw if r_raw is not None else (0.15 if units == "norm" else min(trim_w_pt, trim_h_pt) * 0.15))
            ry_raw = region.get("ry", r_raw if r_raw is not None else rx_raw)
            if units in ("norm", "normalized", "fraction", "rel") and r_raw is not None and "rx" not in region and "ry" not in region:
                ref = min(trim_w_pt, trim_h_pt)
                rx = float(r_raw) * ref
                ry = float(r_raw) * ref
            else:
                rx = _to_pt_value(float(rx_raw), trim_w_pt, units, img_w)
                ry = _to_pt_value(float(ry_raw), trim_h_pt, units, img_h)
        else:
            x_raw = region.get("x", region.get("x_norm", region.get("x_mm", 0.0)))
            y_raw = region.get("y", region.get("y_norm", region.get("y_mm", 0.0)))
            w_raw = region.get("w", region.get("width", region.get("w_norm", region.get("w_mm", 0.2 if units == "norm" else trim_w_pt * 0.2))))
            h_raw = region.get("h", region.get("height", region.get("h_norm", region.get("h_mm", w_raw))))
            x = _to_pt_value(float(x_raw), trim_w_pt, units, img_w)
            y = _to_pt_value(float(y_raw), trim_h_pt, units, img_h)
            w = _to_pt_value(float(w_raw), trim_w_pt, units, img_w)
            h = _to_pt_value(float(h_raw), trim_h_pt, units, img_h)
            cx = x + w * 0.5
            cy = y + h * 0.5
            rx = w * 0.5
            ry = h * 0.5
        return {
            "shape": "circle",
            "cx": bleed_pt + cx,
            "cy": bleed_pt + cy,
            "rx": max(0.5, rx),
            "ry": max(0.5, ry),
            "stroke_width": max(0.5, float(region.get("stroke_width", region.get("line_width", 2.0)))),
        }

    # rect or frame
    if isinstance(region.get("rect"), (list, tuple)) and len(region["rect"]) == 4:
        rx0, ry0, rx1, ry1 = [float(v) for v in region["rect"]]
        x0 = _to_pt_value(rx0, trim_w_pt, units, img_w)
        y0 = _to_pt_value(ry0, trim_h_pt, units, img_h)
        x1 = _to_pt_value(rx1, trim_w_pt, units, img_w)
        y1 = _to_pt_value(ry1, trim_h_pt, units, img_h)
    elif all(k in region for k in ("x0", "y0", "x1", "y1")):
        x0 = _to_pt_value(float(region["x0"]), trim_w_pt, units, img_w)
        y0 = _to_pt_value(float(region["y0"]), trim_h_pt, units, img_h)
        x1 = _to_pt_value(float(region["x1"]), trim_w_pt, units, img_w)
        y1 = _to_pt_value(float(region["y1"]), trim_h_pt, units, img_h)
    else:
        x_raw = region.get("x", region.get("x_norm", region.get("x_mm", 0.0)))
        y_raw = region.get("y", region.get("y_norm", region.get("y_mm", 0.0)))
        w_raw = region.get("w", region.get("width", region.get("w_norm", region.get("w_mm", 1.0 if units == "norm" else trim_w_pt))))
        h_raw = region.get("h", region.get("height", region.get("h_norm", region.get("h_mm", 1.0 if units == "norm" else trim_h_pt))))
        x0 = _to_pt_value(float(x_raw), trim_w_pt, units, img_w)
        y0 = _to_pt_value(float(y_raw), trim_h_pt, units, img_h)
        w = _to_pt_value(float(w_raw), trim_w_pt, units, img_w)
        h = _to_pt_value(float(h_raw), trim_h_pt, units, img_h)
        x1 = x0 + w
        y1 = y0 + h

    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0

    sw_raw = region.get("stroke_width", region.get("line_width", 3.0))
    if units == "mm":
        sw = max(0.5, float(sw_raw) * MM_TO_PT)
    else:
        sw = max(0.5, float(sw_raw))

    return {
        "shape": shape,
        "x0": bleed_pt + x0,
        "y0": bleed_pt + y0,
        "x1": bleed_pt + x1,
        "y1": bleed_pt + y1,
        "stroke_width": sw,
    }


def _circle_bezier_stream(cx: float, cy_pdf: float, rx: float, ry: float) -> str:
    kx = rx * _CIRCLE_KAPPA
    ky = ry * _CIRCLE_KAPPA
    lines = [
        f"{cx + rx:.3f} {cy_pdf:.3f} m",
        f"{cx + rx:.3f} {cy_pdf + ky:.3f} {cx + kx:.3f} {cy_pdf + ry:.3f} {cx:.3f} {cy_pdf + ry:.3f} c",
        f"{cx - kx:.3f} {cy_pdf + ry:.3f} {cx - rx:.3f} {cy_pdf + ky:.3f} {cx - rx:.3f} {cy_pdf:.3f} c",
        f"{cx - rx:.3f} {cy_pdf - ky:.3f} {cx - kx:.3f} {cy_pdf - ry:.3f} {cx:.3f} {cy_pdf - ry:.3f} c",
        f"{cx + kx:.3f} {cy_pdf - ry:.3f} {cx + rx:.3f} {cy_pdf - ky:.3f} {cx + rx:.3f} {cy_pdf:.3f} c",
        "h",
    ]
    return "\n".join(lines)


def _format_pdf_rect(x0: float, y0: float, x1: float, y1: float) -> str:
    return f"[{x0:.3f} {y0:.3f} {x1:.3f} {y1:.3f}]"


def _ensure_page_resource_dict(doc: Any, page_xref: int) -> dict[str, int]:
    """确保页面拥有独立的 /Resources 字典并返回其中 /ExtGState 与 /ColorSpace 的合并字典文本写入辅助。"""
    res_type, res_val = doc.xref_get_key(page_xref, "Resources")
    if res_type == "xref":
        m = re.match(r"(\d+)\s+\d+\s+R", res_val.strip())
        if m:
            return {"res_xref": int(m.group(1))}
    elif res_type == "dict":
        res_xref = doc.get_new_xref()
        doc.update_object(res_xref, res_val)
        doc.xref_set_key(page_xref, "Resources", f"{res_xref} 0 R")
        return {"res_xref": res_xref}

    res_xref = doc.get_new_xref()
    doc.update_object(res_xref, "<< >>")
    doc.xref_set_key(page_xref, "Resources", f"{res_xref} 0 R")
    return {"res_xref": res_xref}


def _merge_subdict_entries(doc: Any, parent_xref: int, key: str, entries: dict[str, str]) -> None:
    sub_type, sub_val = doc.xref_get_key(parent_xref, key)
    if sub_type == "xref":
        m = re.match(r"(\d+)\s+\d+\s+R", sub_val.strip())
        if m:
            sub_xref = int(m.group(1))
            for ek, ev in entries.items():
                doc.xref_set_key(sub_xref, ek, ev)
            return
    if sub_type == "dict":
        sub_xref = doc.get_new_xref()
        doc.update_object(sub_xref, sub_val)
        for ek, ev in entries.items():
            doc.xref_set_key(sub_xref, ek, ev)
        doc.xref_set_key(parent_xref, key, f"{sub_xref} 0 R")
        return

    body = " ".join(f"/{ek} {ev}" for ek, ev in entries.items())
    sub_xref = doc.get_new_xref()
    doc.update_object(sub_xref, f"<< {body} >>")
    doc.xref_set_key(parent_xref, key, f"{sub_xref} 0 R")


def _append_content_stream(doc: Any, page_xref: int, stream_bytes: bytes) -> int:
    stream_xref = doc.get_new_xref()
    doc.update_object(stream_xref, "<< >>")
    doc.update_stream(stream_xref, stream_bytes)

    c_type, c_val = doc.xref_get_key(page_xref, "Contents")
    if c_type == "array":
        stripped = c_val.strip()
        if stripped.endswith("]"):
            new_arr = f"{stripped[:-1].rstrip()} {stream_xref} 0 R ]"
        else:
            new_arr = f"[ {stream_xref} 0 R ]"
        doc.xref_set_key(page_xref, "Contents", new_arr)
    elif c_type == "xref":
        doc.xref_set_key(page_xref, "Contents", f"[ {c_val.strip()} {stream_xref} 0 R ]")
    else:
        doc.xref_set_key(page_xref, "Contents", f"[ {stream_xref} 0 R ]")
    return stream_xref


def _load_proof_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    from PIL import ImageFont
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        p = Path(path)
        if p.is_file():
            try:
                return ImageFont.truetype(str(p), size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _render_spot_proof_png(
    base_rgb: Image.Image,
    resolved_regions: list[dict[str, Any]],
    media_w_pt: float,
    media_h_pt: float,
    bleed_pt: float,
    out_proof_path: Path,
    *,
    pdfx_intent: str,
    bleed_mm: float,
) -> dict[str, Any]:
    """生成左右双栏印前打样对照图 PNG（RGB）并计算各专色通道覆盖率百分比。"""
    from PIL import Image, ImageDraw
    max_panel_w = 720
    scale = min(1.0, max_panel_w / float(max(1, base_rgb.width)))
    pw = max(320, int(round(base_rgb.width * scale)))
    ph = max(240, int(round(base_rgb.height * scale)))

    px_per_pt_x = pw / float(max(1e-6, media_w_pt))
    px_per_pt_y = ph / float(max(1e-6, media_h_pt))

    base_resized = base_rgb.convert("RGB").resize((pw, ph), Image.Resampling.LANCZOS)

    # Composite translucent spot overlay on Left panel
    left_rgba = base_resized.convert("RGBA")
    overlay = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)

    # Right panel: isolated spot separation plate
    right_bg = Image.new("RGBA", (pw, ph), (248, 250, 252, 255))
    rdraw = ImageDraw.Draw(right_bg)

    channel_masks: dict[str, Image.Image] = {}
    channel_meta: dict[str, dict[str, Any]] = {}

    for reg in resolved_regions:
        ch = reg["channel"]
        cname = ch["name"]
        rgb = ch["rgb"]
        tint = ch["tint"]
        geom = reg["geom"]

        if cname not in channel_masks:
            channel_masks[cname] = Image.new("L", (pw, ph), 0)
            channel_meta[cname] = ch

        mdraw = ImageDraw.Draw(channel_masks[cname])
        alpha_left = int(round(135 * max(0.35, tint)))
        alpha_right = int(round(230 * max(0.35, tint)))
        fill_left = (rgb[0], rgb[1], rgb[2], alpha_left)
        stroke_left = (rgb[0], rgb[1], rgb[2], 235)
        fill_right = (rgb[0], rgb[1], rgb[2], alpha_right)

        shape = geom["shape"]
        if shape == "circle":
            cx = geom["cx"] * px_per_pt_x
            cy = geom["cy"] * px_per_pt_y
            rx = geom["rx"] * px_per_pt_x
            ry = geom["ry"] * px_per_pt_y
            bbox = (cx - rx, cy - ry, cx + rx, cy + ry)
            odraw.ellipse(bbox, fill=fill_left, outline=stroke_left, width=2)
            rdraw.ellipse(bbox, fill=fill_right, outline=(rgb[0], rgb[1], rgb[2], 255), width=2)
            mdraw.ellipse(bbox, fill=255)
        elif shape == "frame":
            x0 = geom["x0"] * px_per_pt_x
            y0 = geom["y0"] * px_per_pt_y
            x1 = geom["x1"] * px_per_pt_x
            y1 = geom["y1"] * px_per_pt_y
            sw = max(2, int(round(geom["stroke_width"] * ((px_per_pt_x + px_per_pt_y) * 0.5))))
            odraw.rectangle((x0, y0, x1, y1), outline=stroke_left, width=sw)
            rdraw.rectangle((x0, y0, x1, y1), outline=(rgb[0], rgb[1], rgb[2], 255), width=sw)
            mdraw.rectangle((x0, y0, x1, y1), outline=255, width=sw)
        else:
            x0 = geom["x0"] * px_per_pt_x
            y0 = geom["y0"] * px_per_pt_y
            x1 = geom["x1"] * px_per_pt_x
            y1 = geom["y1"] * px_per_pt_y
            odraw.rectangle((x0, y0, x1, y1), fill=fill_left, outline=stroke_left, width=2)
            rdraw.rectangle((x0, y0, x1, y1), fill=fill_right, outline=(rgb[0], rgb[1], rgb[2], 255), width=2)
            mdraw.rectangle((x0, y0, x1, y1), fill=255)

    left_comp = Image.alpha_composite(left_rgba, overlay).convert("RGB")
    right_comp = right_bg.convert("RGB")

    # Draw dashed TrimBox & BleedBox marks on both panels
    def _draw_dashed_rect(draw_obj: ImageDraw.ImageDraw, x0: float, y0: float, x1: float, y1: float, color: tuple[int, int, int], dash: int = 8) -> None:
        for sx, sy, ex, ey in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
            dist = math.hypot(ex - sx, ey - sy)
            steps = max(1, int(dist // dash))
            for i in range(0, steps, 2):
                t0 = i / steps
                t1 = min(1.0, (i + 1) / steps)
                draw_obj.line(
                    (sx + (ex - sx) * t0, sy + (ey - sy) * t0, sx + (ex - sx) * t1, sy + (ey - sy) * t1),
                    fill=color,
                    width=2,
                )

    tx0 = bleed_pt * px_per_pt_x
    ty0 = bleed_pt * px_per_pt_y
    tx1 = (media_w_pt - bleed_pt) * px_per_pt_x
    ty1 = (media_h_pt - bleed_pt) * px_per_pt_y

    for im_panel in (left_comp, right_comp):
        d = ImageDraw.Draw(im_panel)
        if bleed_pt > 0:
            _draw_dashed_rect(d, 1, 1, pw - 2, ph - 2, (220, 38, 38), dash=10)
            _draw_dashed_rect(d, tx0, ty0, tx1, ty1, (16, 185, 129), dash=7)
        else:
            _draw_dashed_rect(d, 1, 1, pw - 2, ph - 2, (16, 185, 129), dash=7)

    # Calculate coverage % per channel
    total_px = float(max(1, pw * ph))
    coverage_pct: dict[str, float] = {}
    for cname, mask_im in channel_masks.items():
        hist = mask_im.histogram()
        lit = sum(hist[128:])
        coverage_pct[cname] = round((lit / total_px) * 100.0, 2)

    # Compose final 2-panel sheet with header & footer ink legend
    pad = 24
    gap = 20
    header_h = 56
    legend_rows = max(1, len(coverage_pct))
    footer_h = 28 + legend_rows * 26
    canvas_w = pad * 2 + pw * 2 + gap
    canvas_h = header_h + ph + footer_h + pad

    canvas = Image.new("RGB", (canvas_w, canvas_h), (15, 23, 42))
    cdraw = ImageDraw.Draw(canvas)
    f_title = _load_proof_font(18)
    f_sub = _load_proof_font(13)
    f_small = _load_proof_font(12)

    cdraw.text((pad, 14), f"PDF/X-4 Spot Overprint Proof  |  Intent: {pdfx_intent}  |  Bleed: {bleed_mm:.1f} mm", fill=(248, 250, 252), font=f_title)
    cdraw.text((pad, 36), "LEFT: Artwork + Translucent Spot Overlay (Red=Bleed, Green=Trim)", fill=(148, 163, 184), font=f_small)
    cdraw.text((pad + pw + gap, 36), "RIGHT: Isolated Spot Separation Plate", fill=(148, 163, 184), font=f_small)

    canvas.paste(left_comp, (pad, header_h))
    canvas.paste(right_comp, (pad + pw + gap, header_h))

    ly = header_h + ph + 14
    for cname, cov in coverage_pct.items():
        ch = channel_meta[cname]
        rgb = ch["rgb"]
        cmyk = ch["cmyk"]
        cdraw.rectangle((pad, ly + 2, pad + 16, ly + 18), fill=rgb, outline=(255, 255, 255), width=1)
        cmyk_txt = f"C{int(round(cmyk[0]*100))} M{int(round(cmyk[1]*100))} Y{int(round(cmyk[2]*100))} K{int(round(cmyk[3]*100))}"
        line = f"{cname}  |  Coverage: {cov:.2f}%  |  {cmyk_txt}  |  {ch['hex']}  |  Overprint: /OP true /op true /OPM 1"
        cdraw.text((pad + 26, ly + 2), line, fill=(226, 232, 240), font=f_sub)
        ly += 26

    out_proof_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(str(out_proof_path), format="PNG")
    return coverage_pct


def build_spot_overprint_pdf(
    src_pdf_or_image: str | Path,
    regions: list[dict[str, Any]],
    out_pdf: str | Path,
    *,
    bleed_mm: float = 3.0,
    proof_png: str | Path | None = None,
    pdfx_intent: str = "FOGRA39",
) -> dict[str, Any]:
    """将底图（PDF 或 PNG/JPG）与专色叠印区域合成为标准 PDF/X-4 专色叠印印前 PDF。"""
    from PIL import Image
    from _common import import_pymupdf

    pymupdf = import_pymupdf()
    src_path = Path(src_pdf_or_image)
    if not src_path.is_file():
        raise FileNotFoundError(f"输入底稿不存在：{src_path}")

    out_pdf_path = Path(out_pdf)
    out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    bleed_val_mm = max(0.0, float(bleed_mm))
    bleed_pt = bleed_val_mm * MM_TO_PT

    doc = pymupdf.open()
    img_size_px: tuple[int, int] | None = None
    try:
        is_pdf = src_path.suffix.lower() == ".pdf"
        if is_pdf:
            src_doc = pymupdf.open(str(src_path))
            try:
                if len(src_doc) == 0:
                    raise ValueError(f"输入 PDF 无有效页面：{src_path}")
                src_page = src_doc[0]
                trim_w_pt = float(src_page.rect.width)
                trim_h_pt = float(src_page.rect.height)
                media_w_pt = trim_w_pt + 2.0 * bleed_pt
                media_h_pt = trim_h_pt + 2.0 * bleed_pt
                page = doc.new_page(width=media_w_pt, height=media_h_pt)
                target_rect = pymupdf.Rect(bleed_pt, bleed_pt, bleed_pt + trim_w_pt, bleed_pt + trim_h_pt)
                page.show_pdf_page(target_rect, src_doc, 0)
            finally:
                src_doc.close()
        else:
            with Image.open(src_path) as im:
                rgb_im = im.convert("RGB")
                iw, ih = rgb_im.size
                img_size_px = (iw, ih)
                dpi_info = im.info.get("dpi")
                dpi_x = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2 and dpi_info[0] > 0 else 300.0
                dpi_y = float(dpi_info[1]) if isinstance(dpi_info, (tuple, list)) and len(dpi_info) >= 2 and dpi_info[1] > 0 else dpi_x
                # Ensure sensible physical scale if dpi is unusually low/high
                dpi_x = max(72.0, min(600.0, dpi_x))
                dpi_y = max(72.0, min(600.0, dpi_y))
                trim_w_pt = (iw / dpi_x) * 72.0
                trim_h_pt = (ih / dpi_y) * 72.0
            media_w_pt = trim_w_pt + 2.0 * bleed_pt
            media_h_pt = trim_h_pt + 2.0 * bleed_pt
            page = doc.new_page(width=media_w_pt, height=media_h_pt)
            # Base artwork covers MediaBox/BleedBox cleanly when bleed is applied
            page.insert_image(pymupdf.Rect(0, 0, media_w_pt, media_h_pt), filename=str(src_path))

        # Write TrimBox & BleedBox explicitly into page dictionary
        trim_box = _format_pdf_rect(bleed_pt, bleed_pt, bleed_pt + trim_w_pt, bleed_pt + trim_h_pt)
        bleed_box = _format_pdf_rect(0.0, 0.0, media_w_pt, media_h_pt)
        doc.xref_set_key(page.xref, "TrimBox", trim_box)
        doc.xref_set_key(page.xref, "BleedBox", bleed_box)

        # Build ExtGState with Overprint enabled (/OP true /op true /OPM 1)
        gs_xref = doc.get_new_xref()
        doc.update_object(gs_xref, "<< /Type /ExtGState /OP true /op true /OPM 1 /SA true >>")

        # Resolve regions & unique spot Separation ColorSpaces
        resolved_regions: list[dict[str, Any]] = []
        channel_order: list[str] = []
        channel_cs_map: dict[str, tuple[str, int, dict[str, Any]]] = {}

        for reg in regions:
            if not isinstance(reg, dict):
                continue
            ch = _resolve_channel_spec(reg)
            geom = _normalize_region_geometry(reg, trim_w_pt, trim_h_pt, bleed_pt=bleed_pt, img_size_px=img_size_px)
            resolved_regions.append({"channel": ch, "geom": geom})
            cname = ch["name"]
            if cname not in channel_cs_map:
                cs_res_name = f"YFCS{len(channel_order) + 1}"
                c, m, y, k = ch["cmyk"]
                cs_obj = (
                    f"[ /Separation /{cname} /DeviceCMYK "
                    f"<< /FunctionType 2 /Domain [0 1] /C0 [0 0 0 0] "
                    f"/C1 [{c:.4f} {m:.4f} {y:.4f} {k:.4f}] /N 1 >> ]"
                )
                cs_xref = doc.get_new_xref()
                doc.update_object(cs_xref, cs_obj)
                channel_cs_map[cname] = (cs_res_name, cs_xref, ch)
                channel_order.append(cname)

        # Attach /ExtGState and /ColorSpace to page /Resources
        res_info = _ensure_page_resource_dict(doc, page.xref)
        res_xref = res_info["res_xref"]
        _merge_subdict_entries(doc, res_xref, "ExtGState", {"YFOP": f"{gs_xref} 0 R"})
        if channel_cs_map:
            cs_entries = {res_name: f"{xref} 0 R" for res_name, xref, _ in channel_cs_map.values()}
            _merge_subdict_entries(doc, res_xref, "ColorSpace", cs_entries)

        # Build vector spot-channel content stream
        stream_lines = ["q", "/YFOP gs"]
        for item in resolved_regions:
            ch = item["channel"]
            geom = item["geom"]
            cs_res_name = channel_cs_map[ch["name"]][0]
            tint = ch["tint"]
            shape = geom["shape"]

            if shape == "circle":
                cy_pdf = media_h_pt - geom["cy"]
                stream_lines.append(f"/{cs_res_name} cs {tint:.4f} scn")
                stream_lines.append(_circle_bezier_stream(geom["cx"], cy_pdf, geom["rx"], geom["ry"]))
                stream_lines.append("f")
            elif shape == "frame":
                x = geom["x0"]
                w = max(0.5, geom["x1"] - geom["x0"])
                h = max(0.5, geom["y1"] - geom["y0"])
                y_pdf = media_h_pt - geom["y1"]
                sw = geom["stroke_width"]
                stream_lines.append(f"/{cs_res_name} CS {tint:.4f} SCN")
                stream_lines.append(f"{sw:.3f} w")
                stream_lines.append(f"{x:.3f} {y_pdf:.3f} {w:.3f} {h:.3f} re S")
            else:
                x = geom["x0"]
                w = max(0.5, geom["x1"] - geom["x0"])
                h = max(0.5, geom["y1"] - geom["y0"])
                y_pdf = media_h_pt - geom["y1"]
                stream_lines.append(f"/{cs_res_name} cs {tint:.4f} scn")
                stream_lines.append(f"{x:.3f} {y_pdf:.3f} {w:.3f} {h:.3f} re f")

        stream_lines.append("Q")
        stream_bytes = ("\n".join(stream_lines) + "\n").encode("ascii")
        _append_content_stream(doc, page.xref, stream_bytes)

        # Inject PDF/X-4 OutputIntent into catalog
        intent_name = str(pdfx_intent or "FOGRA39").strip() or "FOGRA39"
        intent_xref = doc.get_new_xref()
        doc.update_object(
            intent_xref,
            (
                "<< /Type /OutputIntent /S /GTS_PDFX "
                f"/OutputConditionIdentifier ({intent_name}) "
                f"/OutputCondition (ISO Coated v2 ({intent_name})) "
                "/RegistryName (http://www.color.org) "
                f"/Info ({intent_name} - Coated {intent_name} PDF/X-4) >>"
            ),
        )
        doc.xref_set_key(doc.pdf_catalog(), "OutputIntents", f"[ {intent_xref} 0 R ]")
        doc.xref_set_key(doc.pdf_catalog(), "Trapped", "/False")

        # Save PDF cleanly
        doc.save(str(out_pdf_path), garbage=1, deflate=True)

        # Optional 2-panel proof PNG
        coverage_pct: dict[str, float] = {}
        proof_out_str: str | None = None
        if proof_png is not None:
            proof_path = Path(proof_png)
            # Render clean base page before spot overlay for proof left panel
            pix = page.get_pixmap(dpi=150, alpha=False)
            base_rgb = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            # Re-render raw base without spot overlay if source is an image for cleaner translucent preview
            if not is_pdf:
                with Image.open(src_path) as raw_im:
                    base_rgb = raw_im.convert("RGB")
            coverage_pct = _render_spot_proof_png(
                base_rgb,
                resolved_regions,
                media_w_pt,
                media_h_pt,
                bleed_pt,
                proof_path,
                pdfx_intent=intent_name,
                bleed_mm=bleed_val_mm,
            )
            proof_out_str = str(proof_path)
    finally:
        doc.close()

    return {
        "ok": True,
        "src": str(src_path),
        "out_pdf": str(out_pdf_path),
        "proof_png": proof_out_str,
        "channels": channel_order,
        "region_count": len(resolved_regions),
        "coverage_pct": coverage_pct,
        "bleed_mm": bleed_val_mm,
        "pdfx_intent": intent_name,
        "trim_box_pt": [round(bleed_pt, 3), round(bleed_pt, 3), round(bleed_pt + trim_w_pt, 3), round(bleed_pt + trim_h_pt, 3)],
        "bleed_box_pt": [0.0, 0.0, round(media_w_pt, 3), round(media_h_pt, 3)],
    }


def inspect_spot_channels(pdf_path: str | Path) -> dict[str, Any]:
    """通过 PyMuPDF 扫描 PDF 原始对象，报告专色通道、叠印标记、TrimBox/BleedBox 与 PDF/X-4 OutputIntent。"""
    from _common import import_pymupdf

    pymupdf = import_pymupdf()
    p = Path(pdf_path)
    if not p.is_file():
        raise FileNotFoundError(f"待检测 PDF 不存在：{p}")

    doc = pymupdf.open(str(p))
    try:
        channels_found: list[str] = []
        channel_seen: set[str] = set()
        sep_details: dict[str, dict[str, Any]] = {}
        op_stroke = False
        op_fill = False
        opm_val: int | None = None
        has_gts_pdfx = False
        pdfx_intent: str | None = None

        for xref in range(1, doc.xref_length()):
            try:
                obj = doc.xref_object(xref, compressed=False)
            except Exception:
                continue
            if not obj:
                continue

            for m in _SEP_RE.finditer(obj):
                cname = m.group(1)
                if cname not in channel_seen:
                    channel_seen.add(cname)
                    channels_found.append(cname)

            for m in _SEP_C1_RE.finditer(obj):
                cname = m.group(1)
                try:
                    c1 = [float(x) for x in m.group(2).split()]
                except ValueError:
                    c1 = []
                sep_details[cname] = {"name": cname, "cmyk_c1": c1}

            if _OP_TRUE_RE.search(obj):
                op_stroke = True
            if _OP_LOWER_TRUE_RE.search(obj):
                op_fill = True
            opm_m = _OPM_RE.search(obj)
            if opm_m:
                opm_val = int(opm_m.group(1))

            if "/GTS_PDFX" in obj:
                has_gts_pdfx = True
            im = _INTENT_ID_RE.search(obj)
            if im and pdfx_intent is None:
                pdfx_intent = im.group(1).strip()

        page_boxes: dict[str, Any] = {
            "mediabox": None,
            "trimbox": None,
            "bleedbox": None,
            "has_trimbox": False,
            "has_bleedbox": False,
        }
        if len(doc) > 0:
            pg = doc[0]
            page_boxes["mediabox"] = [round(float(v), 3) for v in pg.mediabox]
            page_boxes["trimbox"] = [round(float(v), 3) for v in pg.trimbox]
            page_boxes["bleedbox"] = [round(float(v), 3) for v in pg.bleedbox]
            t_type, _ = doc.xref_get_key(pg.xref, "TrimBox")
            b_type, _ = doc.xref_get_key(pg.xref, "BleedBox")
            page_boxes["has_trimbox"] = t_type == "array"
            page_boxes["has_bleedbox"] = b_type == "array"

        return {
            "ok": True,
            "pdf_path": str(p),
            "page_count": len(doc),
            "channels": channels_found,
            "separation_details": [sep_details.get(c, {"name": c, "cmyk_c1": []}) for c in channels_found],
            "overprint": {
                "has_overprint": bool(op_stroke and op_fill),
                "OP": op_stroke,
                "op": op_fill,
                "OPM": opm_val,
            },
            "boxes": page_boxes,
            "has_gts_pdfx": has_gts_pdfx,
            "pdfx_intent": pdfx_intent,
        }
    finally:
        doc.close()


def load_spot_regions_json(spec_path: str | Path) -> list[dict[str, Any]]:
    """读取 JSON 专色区域描述（支持顶层 list 或 {"regions": [...]}）。"""
    raw = json.loads(Path(spec_path).read_text(encoding="utf-8-sig"))
    if isinstance(raw, list):
        return [r for r in raw if isinstance(r, dict)]
    if isinstance(raw, dict) and isinstance(raw.get("regions"), list):
        return [r for r in raw["regions"] if isinstance(r, dict)]
    raise ValueError("regions JSON 须为数组，或包含 'regions' 数组的对象。")


__all__ = [
    "SPOT_PRESETS",
    "build_spot_overprint_pdf",
    "inspect_spot_channels",
    "load_spot_regions_json",
]
