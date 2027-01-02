from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import re
import sys
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
from _common import configure_utf8_stdio, find_system_font, has_cjk, import_pymupdf, open_browser
from palette import (
    AI_PURPLE_BLUE_HEXES,
    CURATED_PALETTES,
    FONT_PRESETS,
    build_base_css_tokens,
    contrast_ratio,
    detect_tailwind_hexes,
    resolve_theme,
)

ASSETS = Path(__file__).resolve().parents[1] / "assets"
IMAGE_TYPES = {
    ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
    ".webp": "image/webp", ".avif": "image/avif", ".svg": "image/svg+xml",
}
FONT_TYPES = {".woff": "font/woff", ".woff2": "font/woff2", ".ttf": "font/ttf", ".otf": "font/otf"}
MEDIA_TYPES = IMAGE_TYPES | FONT_TYPES
BLOCKED_TAGS = {"base", "embed", "form", "frame", "iframe", "link", "object", "script"}
CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]+))\s*\)""", re.I)
GENERATED = re.compile(r"<!-- yf-image:(head|editor) -->.*?<!-- /yf-image:\1 -->", re.S)
FORMAT_NAMES = {"html", "png", "jpg", "pdf", "psd"}
SIZE_ALIASES = {
    "2k-portrait": "1620x2160",
    "2k-square": "2048x2048",
    "2k-landscape": "2560x1440",
    "a4": "210x297mm",
    "a3": "297x420mm",
}
IMPOSE_SHEETS_MM: dict[str, tuple[float, float]] = {
    "A4": (210.0, 297.0),
    "A3": (297.0, 420.0),
    "SRA3": (320.0, 450.0),
}
EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u26FF\u2700-\u27BF]")
CLICHE_NAME_RE = re.compile(
    r"(?i)\b(?:sarah\s+chen|marcus\s+chen|alex\s+rivera|emily\s+zhang|elena\s+rostova|john\s+doe|jane\s+doe|acme\s+corp|techcorp|innovatex)\b|某某科技|示例有限公司"
)
TOOL_LEAK_RE = re.compile(
    r"(?i)\b(?:yf-?image|demo|placeholder|todo|v\d+\.\d+\.\d+)\b|(?:模板|工具|版本|极简)自测|极简样例|待补充|占位文字"
)


@dataclass(frozen=True)
class Size:
    width: int
    height: int
    unit: str

    @property
    def viewport(self) -> dict[str, int]:
        factor = 96 / 25.4 if self.unit == "mm" else 1
        return {"width": max(1, round(self.width * factor)), "height": max(1, round(self.height * factor))}

    @property
    def label(self) -> str:
        return f"{self.width}x{self.height}" + ("mm" if self.unit == "mm" else "")


def parse_size(raw: str) -> Size:
    token = raw.strip().lower()
    token = SIZE_ALIASES.get(token, token)
    match = re.fullmatch(r"([1-9]\d*)[x×]([1-9]\d*)(px|mm)?", token)
    if not match:
        raise argparse.ArgumentTypeError("尺寸示例 1080x1350、210x297mm 或 2k-portrait/2k-square/2k-landscape/a4")
    return Size(int(match[1]), int(match[2]), match[3] or "px")


def parse_scale(raw: str) -> float:
    try:
        value = float(raw)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("倍率须为 1 至 3 之间的数字，如 1、1.5 或 2") from exc
    if not (1.0 <= value <= 3.0):
        raise argparse.ArgumentTypeError("倍率须在 1.0 至 3.0 之间")
    return value


def parse_formats(raw: str) -> tuple[str, ...]:
    values = tuple(dict.fromkeys(item.strip().lower() for item in raw.split(",")))
    if not set(values) <= FORMAT_NAMES:
        raise argparse.ArgumentTypeError("可导出 html、png、jpg、pdf、psd，多个格式用逗号隔开")
    return values


class LocalLayout(HTMLParser):
    def __init__(self, directory: Path):
        super().__init__(convert_charrefs=False)
        self.directory = directory
        self.parts: list[str] = []
        self.cache: dict[Path, str] = {}
        self.poster_count = 0
        self.in_style = False
        self.declared_palette: str | None = None
        self.declared_font: str | None = None
        self.saved_theme: str | None = None

    def embed(self, raw: str) -> str:
        value = raw.strip()
        if value.startswith("#"):
            return value
        if value.startswith("data:"):
            mime, marker, payload = value[5:].partition(";base64,")
            if marker and mime in MEDIA_TYPES.values() and re.fullmatch(r"[A-Za-z0-9+/]+={0,2}", payload):
                return value
            raise ValueError("内嵌素材须为受支持的 Base64 图片或字体。")
        from urllib.parse import unquote, urlsplit

        url = urlsplit(value)
        relative = Path(unquote(url.path))
        if url.scheme or url.netloc or relative.anchor or not value:
            raise ValueError(f"素材须使用项目内文件：{value[:120]}")
        path = (self.directory / relative).resolve()
        if not path.is_relative_to(self.directory) or not path.is_file():
            raise ValueError(f"素材须使用项目内文件：{value[:120]}")
        mime = MEDIA_TYPES.get(path.suffix.lower())
        if mime is None:
            raise ValueError(f"暂不支持该素材格式：{path.name}")
        if path not in self.cache:
            encoded = base64.b64encode(path.read_bytes()).decode("ascii")
            self.cache[path] = f"data:{mime};base64,{encoded}"
        return self.cache[path]

    def css(self, value: str) -> str:
        if re.search(r"@import\b", value, re.I):
            raise ValueError("请内联样式表并移除 CSS @import。")

        def replace_url(match: re.Match) -> str:
            url = next(group for group in match.groups() if group is not None)
            return f'url("{self.embed(url)}")'

        return CSS_URL.sub(replace_url, value)

    def add_tag(self, tag, attrs, closing=""):
        if tag in BLOCKED_TAGS:
            raise ValueError(f"请从源稿移除 <{tag}>，保留静态 HTML 和内联 CSS。")
        if tag == "meta":
            metadata = dict(attrs)
            if metadata.get("name") == "yf-image-theme":
                if self.saved_theme is not None or not metadata.get("content"):
                    raise ValueError("改稿的主题记录重复或缺少内容。")
                self.saved_theme = metadata["content"]
                return
        markup = []
        for key, value in attrs:
            if key in {"srcset", "http-equiv", "srcdoc", "background"} or key.startswith("on"):
                raise ValueError(f"请从源稿移除 {key} 属性。")
            if key in {"href", "xlink:href"} and value and not value.startswith("#"):
                raise ValueError("离线源稿仅支持文档内的片段链接。")
            if key == "data-yf-poster":
                self.poster_count += 1
            if key == "data-yf-palette" and value:
                self.declared_palette = value.strip().lower()
            if key == "data-yf-font" and value:
                self.declared_font = value.strip().lower()
            if value is not None and key == "src":
                value = self.embed(value)
            if value is not None and key == "style":
                value = self.css(value)
            markup.append(f" {key}" if value is None else f' {key}="{escape(value, quote=True)}"')
        self.parts.append(f"<{tag}{''.join(markup)}{closing}>")
        self.in_style = tag == "style"

    def handle_starttag(self, tag, attrs):
        self.add_tag(tag, attrs)

    def handle_startendtag(self, tag, attrs):
        self.add_tag(tag, attrs, " /")

    def handle_endtag(self, tag):
        self.parts.append(f"</{tag}>")
        if tag == "style":
            self.in_style = False

    def handle_data(self, data):
        self.parts.append(self.css(data) if self.in_style else data)

    def handle_entityref(self, name):
        self.parts.append(f"&{name};")

    def handle_charref(self, name):
        self.parts.append(f"&#{name};")

    def handle_comment(self, data):
        self.parts.append(f"<!--{data}-->")

    def handle_decl(self, decl):
        self.parts.append(f"<!{decl}>")


def prepare_html(
    source: Path,
    *,
    palette_name: str | None = None,
    theme_path: Path | None = None,
    font_style: str | None = None,
    destinations: set[Path] | None = None,
) -> tuple[str, str]:
    layout = LocalLayout(source.resolve().parent)
    layout.feed(GENERATED.sub("", source.read_text(encoding="utf-8-sig")))
    layout.close()
    if destinations and destinations.intersection(layout.cache):
        raise ValueError("导出路径不能覆盖源稿引用的素材。")
    content = "".join(layout.parts)
    if layout.poster_count != 1 or not all(tag in content for tag in ("<head>", "</head>", "</body>")):
        raise ValueError("源稿须为完整 HTML 文档，且包含一个 data-yf-poster 画布。")

    theme = resolve_theme(
        palette_name=palette_name, theme_path=theme_path, font_style=font_style,
        saved_theme=layout.saved_theme, default_palette=layout.declared_palette, default_font=layout.declared_font,
    )
    base_css = build_base_css_tokens(theme)
    settings = ""
    if theme and (palette_name or theme_path or font_style or layout.saved_theme):
        # 只保留重建所需的已验证令牌，避免带出原素材路径和主题里的附加字段。
        tokens = {key: theme[key] for key in ("bg", "ink", "accent", "polarity", "font_style")}
        payload = escape(json.dumps(tokens, separators=(",", ":")), quote=True)
        settings = f'<meta name="yf-image-theme" content="{payload}">'

    editor = (ASSETS / "editor.html").read_text(encoding="utf-8").strip()
    script = editor.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    policy = (
        "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; "
        f"script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'"
    )
    head = (
        '<!-- yf-image:head -->'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        "<style>:root{"
    )
    prefix, _, rest = content.partition("<head>")
    suffix = (
        f"body{{margin:0}}[data-yf-poster]{{box-sizing:border-box;width:var(--yf-width);height:var(--yf-height)}}"
        f"{base_css}</style><!-- /yf-image:head -->{settings}" + rest.rsplit("</body>", 1)[0]
        + f"\n<!-- yf-image:editor -->\n{editor}\n<!-- /yf-image:editor -->\n</body></html>\n"
    )
    return prefix + "<head>" + head, suffix


def sized_html(prepared: tuple[str, str], size: Size) -> str:
    before, after = prepared
    return f"{before}--yf-width:{size.width}{size.unit};--yf-height:{size.height}{size.unit}}}{after}"


def build_html(
    source: Path,
    size: Size,
    *,
    palette_name: str | None = None,
    theme_path: Path | None = None,
    font_style: str | None = None,
) -> str:
    return sized_html(
        prepare_html(source, palette_name=palette_name, theme_path=theme_path, font_style=font_style),
        size,
    )


class CanvasError(ValueError):
    def __init__(self, issues: list[dict]):
        self.issues = issues
        super().__init__("画布检查未通过\n" + "\n".join(issue["message"] for issue in issues))


def _audit_poster_aesthetics(
    page,
    poster,
    size: Size,
    *,
    scale: float,
    academic: bool = False,
) -> dict:
    """执行海报反 AI 味硬门禁（Tailwind/紫蓝/Emoji/假名/工具泄露/文字墙/低清拉伸图）与实测像素 WCAG 对比度检验。"""
    from PIL import Image

    dom_meta = page.evaluate("""() => {
        const poster = document.querySelector('[data-yf-poster]');
        const box = poster.getBoundingClientRect();
        const colors = new Set();
        const collectColor = val => {
            if (!val || val === 'transparent' || val === 'rgba(0, 0, 0, 0)') return;
            const m = val.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
            if (!m) return;
            const hex = [1, 2, 3].map(i => Number(m[i]).toString(16).padStart(2, '0')).join('').toUpperCase();
            if (hex !== '000000' && hex !== 'FFFFFF') colors.add(hex);
        };
        for (const el of [poster, ...poster.querySelectorAll('*')]) {
            const st = getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            collectColor(st.color);
            collectColor(st.backgroundColor);
            collectColor(st.borderTopColor);
            const bgImg = st.backgroundImage || '';
            for (const m of bgImg.matchAll(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/g)) {
                const hex = [1, 2, 3].map(i => Number(m[i]).toString(16).padStart(2, '0')).join('').toUpperCase();
                if (hex !== '000000' && hex !== 'FFFFFF') colors.add(hex);
            }
        }
        const fields = [];
        const ctx = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
        for (const el of poster.querySelectorAll('[data-yf-edit]')) {
            const st = getComputedStyle(el);
            const r = el.getBoundingClientRect();
            const txt = (el.innerText || '').trim();
            if (!txt) continue;
            const range = document.createRange();
            range.selectNodeContents(el);
            let opacity = 1;
            for (let node = el; node; node = node.parentElement) opacity *= Number(getComputedStyle(node).opacity);
            ctx.clearRect(0, 0, 1, 1);
            ctx.fillStyle = st.webkitTextFillColor || st.color;
            ctx.fillRect(0, 0, 1, 1);
            fields.push({
                field: el.dataset.yfEdit,
                text: txt,
                opacity,
                color: Array.from(ctx.getImageData(0, 0, 1, 1).data),
                lines: [...range.getClientRects()].filter(b => b.width && b.height)
                    .map(b => [b.x - box.x, b.y - box.y, b.width, b.height]),
                fontSize: parseFloat(st.fontSize) || 16,
                fontWeight: parseInt(st.fontWeight, 10) || 400,
                bbox: [Math.round(r.x - box.x), Math.round(r.y - box.y), Math.round(r.width), Math.round(r.height)],
            });
        }
        const images = [];
        for (const img of poster.querySelectorAll('img')) {
            const r = img.getBoundingClientRect();
            images.push({
                alt: img.alt || '',
                naturalWidth: img.naturalWidth || 0,
                naturalHeight: img.naturalHeight || 0,
                renderWidth: Math.round(r.width),
                renderHeight: Math.round(r.height),
            });
        }
        const allText = (poster.innerText || '').trim();
        return {colors: [...colors], fields, images, allText};
    }""")

    flags: set[str] = set()
    blocking_issues: list[dict] = []
    warnings: list[dict] = []
    all_colors = set(dom_meta["colors"])

    def add_issue(code: str, message: str, *, blocking: bool = False, extra: dict | None = None):
        entry = {
            "code": code, "size": size.label, "message": message,
            "fix_ref": f"references/poster-build.md#{code}", **(extra or {}),
        }
        flags.add(code)
        if blocking:
            blocking_issues.append(entry)
        else:
            warnings.append(entry)

    # 1. Tailwind 默认原值与 AI 紫蓝渐变检测
    tw_hits = detect_tailwind_hexes(all_colors)
    if len(tw_hits) >= 3:
        add_issue(
            "tailwind-default-palette",
            f"命中 {len(tw_hits)} 个 Tailwind 默认原值色（{', '.join(tw_hits[:5])}），建议改用策展色板或 extract_palette.py 抽色。",
            blocking=True,
        )
    pb_hits = sorted(all_colors & AI_PURPLE_BLUE_HEXES)
    if len(pb_hits) >= 2:
        add_issue(
            "ai-purple-gradient",
            f"检测到 AI 紫蓝默认科技配色（{', '.join(pb_hits[:4])}），建议改用克制平面策展色板。",
        )

    # 2. 文案 Anti-Slop：工具/DEMO 残留、AI 假人名、Emoji 刷屏、文字墙
    all_text = dom_meta["allText"]
    m_leak = TOOL_LEAK_RE.search(all_text)
    if m_leak:
        add_issue("tool-or-demo-leak", f"画布中残留工具名/版本号/DEMO 占位痕迹：{m_leak.group(0)}", blocking=True)
    m_cliche = CLICHE_NAME_RE.search(all_text)
    if m_cliche:
        add_issue("ai-cliche-names", f"检测到 AI 模板假名/假公司占位：{m_cliche.group(0)}", blocking=True)
    emojis = EMOJI_RE.findall(all_text)
    if len(emojis) >= 3:
        add_issue("emoji-spam", f"画布出现 {len(emojis)} 枚装饰性 Emoji，正式海报建议改用几何标识或排版符号。")

    max_field_limit = 380 if academic else 160
    max_total_limit = 1800 if academic else 420
    compact_total = len(re.sub(r"\s+", "", all_text))
    overloaded_field = None
    for f in dom_meta["fields"]:
        flen = len(re.sub(r"\s+", "", f["text"]))
        if flen > max_field_limit:
            overloaded_field = (f["field"], flen)
            break
    if overloaded_field or compact_total > max_total_limit:
        detail = f"字段 {overloaded_field[0]} 达 {overloaded_field[1]} 字" if overloaded_field else f"全幅累计 {compact_total} 字"
        add_issue("wall-of-text", f"海报文字密度过高（{detail}），建议精炼层级或学术稿启用 --academic。")

    # 3. 低清图片拉伸预警（忽略 <64px 装饰小图标/单测 1x1 桩图）
    for img in dom_meta["images"]:
        nw = img["naturalWidth"]
        req_w = round(img["renderWidth"] * scale)
        if nw >= 64 and req_w >= 120 and nw < req_w * 0.85:
            add_issue(
                "low-res-image",
                f"素材 {img['alt'] or '图片'} 原宽 {nw}px 小于导出物理宽 {req_w}px，放大易模糊发虚。",
            )

    # 隐去字形后采样文字行内背景，保留元素自己的底色和布局。
    fields = dom_meta["fields"]
    if fields:
        hide = page.add_style_tag(content="[data-yf-edit]{-webkit-text-fill-color:transparent!important;text-shadow:none!important}")
        try:
            background = poster.screenshot(type="png", animations="disabled")
        finally:
            hide.evaluate("style => style.remove()")
        with Image.open(BytesIO(background)) as im:
            rgb = im.convert("RGB")
        pixels = rgb.load()
        for f in fields:
            red, green, blue, alpha = f["color"]
            opacity = alpha / 255 * f["opacity"]
            samples = set()
            for x, y, w, h in f["lines"]:
                for row in (0.25, 0.5, 0.75):
                    sy = max(0, min(rgb.height - 1, int((y + h * row) * scale)))
                    for col in range(12):
                        sx = max(0, min(rgb.width - 1, int((x + w * (col + 0.5) / 12) * scale)))
                        samples.add(pixels[sx, sy])
            if not samples:
                add_issue("hidden-text", f"无法定位文字 {f['field']} 的背景。", blocking=True)
                continue

            def ratio(bg):
                fg = tuple(c * opacity + b * (1 - opacity) for c, b in zip((red, green, blue), bg))
                return contrast_ratio(fg, bg)

            cr = min(map(ratio, samples))
            is_large = f["fontSize"] >= 24 or (f["fontSize"] >= 14 * 96 / 72 and f["fontWeight"] >= 700)
            min_cr = 3.0 if is_large else 4.5
            if cr < min_cr:
                add_issue(
                    "low-contrast-text",
                    f"文字 {f['field']} 最低采样对比度 {cr:.4f}:1，低于 {min_cr}:1，请复核背景和字色。",
                    blocking=True,
                    extra={"field": f["field"], "bbox": f["bbox"], "contrast": cr, "required": min_cr},
                )

    return {
        "ok": len(blocking_issues) == 0,
        "contrast_fields": len(fields),
        "flags": sorted(flags),
        "blocking_issues": blocking_issues,
        "warnings": warnings,
    }


def apply_print_prepress(
    artwork_png: bytes,
    *,
    bleed_mm: float = 3.0,
    dpi: int = 300,
    crop_marks: bool = True,
    swatches: tuple[str, ...] = (),
    label: str = "",
) -> dict[str, Any]:
    """印前处理：3mm 边缘延展出血 + 四角裁切线 + 十字套准标 + OKLCH 色标控制条 + 300DPI PNG/PDF。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    with Image.open(BytesIO(artwork_png)) as opened:
        art = opened.convert("RGB")
    w, h = art.size

    dpi_val = max(72, int(dpi))
    bleed_val = max(0.0, float(bleed_mm))
    bleed_px = max(0, int(round(bleed_val / 25.4 * dpi_val)))
    slug_px = max(36, int(round(10.0 / 25.4 * dpi_val))) if crop_marks else 0

    total_w = w + 2 * (bleed_px + slug_px)
    total_h = h + 2 * (bleed_px + slug_px)

    rgb_arr = np.asarray(art, dtype=np.uint8)
    if bleed_px > 0:
        bled_arr = cv2.copyMakeBorder(
            rgb_arr, bleed_px, bleed_px, bleed_px, bleed_px, cv2.BORDER_REPLICATE
        )
    else:
        bled_arr = rgb_arr
    bled_img = Image.fromarray(bled_arr, mode="RGB")

    canvas = Image.new("RGB", (total_w, total_h), (255, 255, 255))
    canvas.paste(bled_img, (slug_px, slug_px))

    if crop_marks:
        draw = ImageDraw.Draw(canvas)
        reg_ink = (20, 20, 20)
        tx0 = slug_px + bleed_px
        ty0 = slug_px + bleed_px
        tx1 = tx0 + w
        ty1 = ty0 + h
        offset = bleed_px + 6
        mark_len = max(12, slug_px - 16)

        # 四角外侧 8 条精准裁切线（严禁侵入出血区与成品区）
        # 左上
        draw.line((max(2, tx0 - offset - mark_len), ty0, tx0 - offset, ty0), fill=reg_ink, width=2)
        draw.line((tx0, max(2, ty0 - offset - mark_len), tx0, ty0 - offset), fill=reg_ink, width=2)
        # 右上
        draw.line((tx1 + offset, ty0, min(total_w - 3, tx1 + offset + mark_len), ty0), fill=reg_ink, width=2)
        draw.line((tx1, max(2, ty0 - offset - mark_len), tx1, ty0 - offset), fill=reg_ink, width=2)
        # 左下
        draw.line((max(2, tx0 - offset - mark_len), ty1, tx0 - offset, ty1), fill=reg_ink, width=2)
        draw.line((tx0, ty1 + offset, tx0, min(total_h - 3, ty1 + offset + mark_len)), fill=reg_ink, width=2)
        # 右下
        draw.line((tx1 + offset, ty1, min(total_w - 3, tx1 + offset + mark_len), ty1), fill=reg_ink, width=2)
        draw.line((tx1, ty1 + offset, tx1, min(total_h - 3, ty1 + offset + mark_len)), fill=reg_ink, width=2)

        # 四边中点 4 个精细十字套准标（圆环 + 十字线）
        r = max(6, min(14, slug_px // 8))
        arm = int(round(r * 1.6))
        centers = (
            (total_w // 2, slug_px // 2),
            (total_w // 2, total_h - slug_px // 2),
            (slug_px // 2, total_h // 2),
            (total_w - slug_px // 2, total_h // 2),
        )
        for cx, cy in centers:
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=reg_ink, width=2)
            draw.line((cx - arm, cy, cx + arm, cy), fill=reg_ink, width=1)
            draw.line((cx, cy - arm, cx, cy + arm), fill=reg_ink, width=1)

        # 底边左侧印前信息条（精确物理尺寸 mm + px，抑制纯像素尺寸 label 避免矛盾双尺寸）
        trim_w_mm = w * 25.4 / dpi_val
        trim_h_mm = h * 25.4 / dpi_val
        info_text = (
            f"TRIM {trim_w_mm:.1f}x{trim_h_mm:.1f}mm ({w}x{h}px) | "
            f"BLEED {bleed_val:.1f}mm | {dpi_val} DPI"
        )
        clean_label = str(label or "").strip()
        if clean_label and not re.fullmatch(r"\d+\s*[x×]\s*\d+(?:\s*px)?", clean_label, re.IGNORECASE):
            info_text = f"{info_text} | {clean_label}"
        font_size = max(11, min(18, slug_px // 6))
        font_path = find_system_font(cjk=has_cjk(info_text))
        if font_path is not None:
            try:
                font = ImageFont.truetype(str(font_path), font_size)
            except OSError:
                font = ImageFont.load_default()
        else:
            font = ImageFont.load_default()
        info_y = total_h - slug_px + max(10, slug_px // 3)
        draw.text((tx0 + 24, info_y), info_text, fill=(51, 51, 51), font=font)

        # 底边右侧标准印前控墨条（CMYK + 75%/50%/25% 灰梯尺 + 品牌主题色块）
        cmyk_std_swatches = [
            "#00AEEF",
            "#EC008C",
            "#FFF200",
            "#000000",
            "#404040",
            "#808080",
            "#BFBFBF",
        ]
        valid_brand_swatches = [
            s.strip() for s in swatches
            if isinstance(s, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", s.strip())
        ]
        all_swatches = cmyk_std_swatches + valid_brand_swatches
        n_sw = len(all_swatches)
        gap = 3 if w < 600 else 4
        max_bar_w = max(80, int(w * 0.48))
        sw_w = max(8, min(26, slug_px // 4, (max_bar_w - max(0, n_sw - 1) * gap) // max(1, n_sw)))
        sw_h = max(12, min(22, slug_px // 4))
        total_sw_w = n_sw * sw_w + max(0, n_sw - 1) * gap
        start_x = max(tx0 + 24, tx1 - total_sw_w - 24)
        sw_y = total_h - slug_px + max(10, slug_px // 3)
        for idx, hex_color in enumerate(all_swatches):
            rgb = (
                int(hex_color[1:3], 16),
                int(hex_color[3:5], 16),
                int(hex_color[5:7], 16),
            )
            x0 = start_x + idx * (sw_w + gap)
            draw.rectangle((x0, sw_y, x0 + sw_w, sw_y + sw_h), fill=rgb, outline=(136, 136, 136), width=1)

    png_buf = BytesIO()
    canvas.save(png_buf, format="PNG", dpi=(dpi_val, dpi_val))
    png_bytes = png_buf.getvalue()

    pymupdf = import_pymupdf()
    page_w_pt = total_w * 72.0 / dpi_val
    page_h_pt = total_h * 72.0 / dpi_val
    doc = pymupdf.open()
    try:
        pdf_page = doc.new_page(width=page_w_pt, height=page_h_pt)
        pdf_page.insert_image(pymupdf.Rect(0, 0, page_w_pt, page_h_pt), stream=png_bytes)
        pdf_bytes = doc.tobytes(deflate=True)
    finally:
        doc.close()

    return {
        "png": png_bytes,
        "pdf": pdf_bytes,
        "trim_size": [w, h],
        "bleed_px": bleed_px,
        "slug_px": slug_px,
        "total_size": [total_w, total_h],
        "bleed_mm": bleed_val,
        "dpi": dpi_val,
    }


def _load_rgb_image(image_or_path: Path | str | bytes | Any):
    """统一将 Path / str / bytes / PIL.Image 载入为 RGB PIL.Image。"""
    from PIL import Image

    if isinstance(image_or_path, Image.Image):
        return image_or_path.convert("RGB")
    if isinstance(image_or_path, (bytes, bytearray)):
        with Image.open(BytesIO(image_or_path)) as opened:
            return opened.convert("RGB")
    if isinstance(image_or_path, (str, Path)):
        src_path = Path(image_or_path)
        if not src_path.is_file():
            raise FileNotFoundError(f"未找到输入图像：{src_path}")
        with Image.open(src_path) as opened:
            return opened.convert("RGB")
    raise TypeError("image_or_path 须为 Path、str、bytes 或 PIL.Image.Image。")


def _compute_gcr_cmyk(rgb_f32: Any, gcr_strength: float = 0.75) -> tuple[Any, Any, Any, Any, Any]:
    """物理合理的 RGB→CMYK GCR/UCA 数值近似公式，返回 (C, M, Y, K, TAC%)。"""
    import numpy as np

    r, g, b = rgb_f32[..., 0], rgb_f32[..., 1], rgb_f32[..., 2]
    c0 = 1.0 - r
    m0 = 1.0 - g
    y0 = 1.0 - b
    k_base = np.minimum(np.minimum(c0, m0), y0)
    k = np.clip(k_base * 0.95, 0.0, 1.0)
    ucr = 0.25 * float(np.clip(gcr_strength, 0.0, 1.0)) / 0.75
    c = np.clip(c0 - ucr * k, 0.0, 1.0)
    m = np.clip(m0 - ucr * k, 0.0, 1.0)
    y = np.clip(y0 - ucr * k, 0.0, 1.0)
    tac = (c + m + y + k) * 100.0
    return c, m, y, k, tac


def check_print_ink_coverage(
    image_or_path: Path | str | bytes | Any,
    *,
    max_tac_pct: float = 300.0,
    gcr_strength: float = 0.75,
    heatmap_out: Path | str | None = None,
) -> dict[str, Any]:
    """印前 CMYK 总墨量（TAC %）GCR/UCA 数值近似检查与可视化热力检查图导出。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    limit = float(max_tac_pct)
    if limit <= 0.0:
        raise ValueError("max_tac_pct 须为正数。")

    art = _load_rgb_image(image_or_path)
    rgb = np.asarray(art, dtype=np.float32) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    c, m, y, k, tac = _compute_gcr_cmyk(rgb, gcr_strength=gcr_strength)

    max_tac = float(tac.max())
    p99_tac = float(np.percentile(tac, 99))
    mean_tac = float(tac.mean())
    over_mask = tac > limit
    over_pixels = int(over_mask.sum())
    over_ratio = float(over_pixels / max(1, int(tac.size)))
    ok = over_ratio <= 0.005

    channel_max_pct = {
        "C": round(float(c.max() * 100.0), 2),
        "M": round(float(m.max() * 100.0), 2),
        "Y": round(float(y.max() * 100.0), 2),
        "K": round(float(k.max() * 100.0), 2),
    }
    note = (
        "基于 RGB→CMYK GCR 数值近似估算总墨量（TAC），"
        "商业胶印大货前须以印厂目标 ICC（如 FOGRA39 / Japan Color 2001 Coated）及 RIP 打样为准。"
    )

    saved_heatmap: str | None = None
    if heatmap_out is not None:
        h, w = tac.shape
        # 降饱和灰度底图
        gray = (0.299 * r + 0.587 * g + 0.114 * b) * 255.0
        base = np.stack([gray, gray, gray], axis=-1) * 0.78 + 32.0

        # 240%–limit 柔和琥珀预警区
        warn_low = min(240.0, limit)
        warn_mask = (tac >= warn_low) & (~over_mask)
        if np.any(warn_mask):
            amber = np.array([245.0, 176.0, 48.0], dtype=np.float32)
            base[warn_mask] = 0.45 * base[warn_mask] + 0.55 * amber

        # > limit 高辨识品红超墨叠加区
        if np.any(over_mask):
            magenta = np.array([232.0, 28.0, 128.0], dtype=np.float32)
            base[over_mask] = 0.18 * base[over_mask] + 0.82 * magenta

        vis = Image.fromarray(np.clip(np.rint(base), 0, 255).astype(np.uint8), mode="RGB")

        # 底部深色标尺状态条与色标图例（纯英文/数字保证无中文乱码，放大字号确保易扫读且零截断重叠）
        bar_h = max(72, min(110, int(round(h * 0.08)))) if w >= 600 else max(52, min(76, int(round(h * 0.14))))
        canvas = Image.new("RGB", (w, h + bar_h), (22, 24, 28))
        canvas.paste(vis, (0, 0))
        draw = ImageDraw.Draw(canvas)
        draw.line((0, h, w, h), fill=(64, 68, 76), width=1)

        pad_x = max(12, w // 36)
        status_tag = "PASS" if ok else "OVER-LIMIT"
        status_color = (118, 224, 152) if ok else (255, 112, 168)
        over_str = "<0.01%" if (over_pixels > 0 and over_ratio * 100.0 < 0.01) else f"{over_ratio * 100.0:.2f}%"
        summary_line = (
            f"TAC {status_tag} | MAX {max_tac:.1f}% | P99 {p99_tac:.1f}% | "
            f"MEAN {mean_tac:.1f}% | OVER {over_str} (>{limit:.0f}%)"
        )

        font_size = max(18, min(22, int(round(w / 68)))) if w >= 700 else max(11, min(16, int(round(w / 24))))
        font_path = find_system_font(cjk=False)
        def _load_tac_font(sz: int):
            if font_path is not None:
                try:
                    return ImageFont.truetype(str(font_path), sz)
                except OSError:
                    return ImageFont.load_default()
            return ImageFont.load_default()

        font = _load_tac_font(font_size)
        # 若状态行超宽则自适应微调字号，保证零截断
        while font_size > 11 and (draw.textbbox((0, 0), summary_line, font=font)[2] > max(60, w - 2 * pad_x)):
            font_size -= 1
            font = _load_tac_font(font_size)

        line1_y = h + max(8, int(round(bar_h * 0.16)))
        draw.text((pad_x, line1_y), summary_line, fill=status_color, font=font)

        # 色标图例（第 2 行，基于真实文本宽度排版确保零重叠）
        line2_y = h + max(28, int(round(bar_h * 0.56)))
        legends = (
            ((150, 154, 160), f"<{warn_low:.0f}% SAFE"),
            ((245, 176, 48), f"{warn_low:.0f}-{limit:.0f}% WARN"),
            ((232, 28, 128), f">{limit:.0f}% OVER"),
        )
        cur_x = pad_x
        box_s = max(10, font_size - 2)
        for sw_color, sw_label in legends:
            lb = draw.textbbox((0, 0), sw_label, font=font)
            lw = lb[2] - lb[0]
            item_w = box_s + 8 + lw
            if cur_x + item_w > w - pad_x:
                break
            draw.rectangle((cur_x, line2_y + 3, cur_x + box_s, line2_y + 3 + box_s), fill=sw_color, outline=(200, 204, 210))
            draw.text((cur_x + box_s + 8, line2_y), sw_label, fill=(215, 220, 226), font=font)
            cur_x += item_w + max(18, font_size)

        hm_path = Path(heatmap_out)
        hm_path.parent.mkdir(parents=True, exist_ok=True)
        buf = BytesIO()
        canvas.save(buf, format="PNG")
        write_artifact(hm_path, buf.getvalue())
        saved_heatmap = str(hm_path.resolve())

    return {
        "ok": bool(ok),
        "max_tac_pct": round(max_tac, 2),
        "p99_tac_pct": round(p99_tac, 2),
        "mean_tac_pct": round(mean_tac, 2),
        "over_limit_pixels": over_pixels,
        "over_limit_ratio": round(over_ratio, 6),
        "max_tac_limit_pct": round(limit, 2),
        "channel_max_pct": channel_max_pct,
        "heatmap": saved_heatmap,
        "note": note,
    }


def impose_pdf_nup(
    src_pdf: Path | str,
    out_pdf: Path | str,
    *,
    sheet: str = "SRA3",
    bleed_mm: float = 3.0,
    gutter_mm: float = 4.0,
    margin_mm: float = 12.0,
    duplex_back_pdf: Path | str | None = None,
    orientation: str = "auto",
    crop_marks: bool = True,
) -> dict[str, Any]:
    """纯 PyMuPDF N-up 印刷拼版引擎：支持 SRA3/A3/A4 自动最优排布、双面镜像套印、外围裁切线与十字套准靶心。"""
    sheet_key = str(sheet).strip().upper()
    if sheet_key not in IMPOSE_SHEETS_MM:
        raise ValueError(f"不支持的印张规格 {sheet!r}，可选：{', '.join(IMPOSE_SHEETS_MM)}。")

    orient = str(orientation).strip().lower()
    if orient not in ("auto", "portrait", "landscape"):
        raise ValueError(f"不支持的排版方向 {orientation!r}，仅允许 auto | portrait | landscape。")

    bleed_val = float(bleed_mm)
    gutter_val = float(gutter_mm)
    margin_val = float(margin_mm)
    if bleed_val < 0.0:
        raise ValueError("bleed_mm 不能为负数。")
    if gutter_val < 0.0:
        raise ValueError("gutter_mm 不能为负数。")
    if margin_val < 4.0:
        raise ValueError("margin_mm 不能小于 4.0mm（需保留外围裁切线与套准靶心安全区）。")

    src_path = Path(src_pdf)
    if not src_path.is_file():
        raise FileNotFoundError(f"未找到正面源 PDF：{src_path}")

    back_path: Path | None = None
    if duplex_back_pdf is not None:
        back_path = Path(duplex_back_pdf)
        if not back_path.is_file():
            raise FileNotFoundError(f"未找到背面源 PDF：{back_path}")

    pymupdf = import_pymupdf()
    mm_per_pt = 25.4 / 72.0
    pt_per_mm = 72.0 / 25.4

    def _mm2pt(mm_val: float) -> float:
        return mm_val * pt_per_mm

    src_doc = pymupdf.open(str(src_path))
    back_doc = pymupdf.open(str(back_path)) if back_path is not None else None
    out_doc = pymupdf.open()
    try:
        if src_doc.page_count < 1:
            raise ValueError(f"正面源 PDF 不包含任何页面：{src_path}")
        if back_doc is not None and back_doc.page_count < 1:
            raise ValueError(f"背面源 PDF 不包含任何页面：{back_path}")

        src_rect = src_doc[0].rect
        item_w_mm = float(src_rect.width) * mm_per_pt
        item_h_mm = float(src_rect.height) * mm_per_pt
        if item_w_mm <= 0.0 or item_h_mm <= 0.0:
            raise ValueError("源 PDF 第 0 页尺寸无效。")

        footer_reserve_mm = 7.5 if crop_marks else 0.0

        def _fit_grid(sw: float, sh: float) -> tuple[int, int]:
            avail_w = sw - 2.0 * margin_val
            avail_h = sh - 2.0 * margin_val - footer_reserve_mm
            if avail_w + 1e-6 < item_w_mm or avail_h + 1e-6 < item_h_mm:
                return (0, 0)
            c_cnt = int((avail_w + gutter_val + 1e-6) // (item_w_mm + gutter_val))
            r_cnt = int((avail_h + gutter_val + 1e-6) // (item_h_mm + gutter_val))
            return (max(0, c_cnt), max(0, r_cnt))

        base_w, base_h = IMPOSE_SHEETS_MM[sheet_key]
        portrait_dims = (min(base_w, base_h), max(base_w, base_h))
        landscape_dims = (max(base_w, base_h), min(base_w, base_h))

        if orient == "portrait":
            sheet_w, sheet_h = portrait_dims
            cols, rows = _fit_grid(sheet_w, sheet_h)
        elif orient == "landscape":
            sheet_w, sheet_h = landscape_dims
            cols, rows = _fit_grid(sheet_w, sheet_h)
        else:
            p_cols, p_rows = _fit_grid(*portrait_dims)
            l_cols, l_rows = _fit_grid(*landscape_dims)
            p_nup = p_cols * p_rows
            l_nup = l_cols * l_rows
            item_is_landscape = item_w_mm > item_h_mm
            if l_nup > p_nup or (l_nup == p_nup and item_is_landscape):
                sheet_w, sheet_h = landscape_dims
                cols, rows = l_cols, l_rows
            else:
                sheet_w, sheet_h = portrait_dims
                cols, rows = p_cols, p_rows

        if cols <= 0 or rows <= 0:
            raise ValueError(
                f"单件尺寸 {item_w_mm:.1f}x{item_h_mm:.1f}mm 超出 {sheet_key} 印张可用区域"
                f"（margin={margin_val:.1f}mm），请更换更大印张或缩小单件尺寸。"
            )

        has_bleed_trim = (
            bleed_val > 0.0
            and item_w_mm > 4.0 * bleed_val + 10.0
            and item_h_mm > 4.0 * bleed_val + 10.0
        )
        effective_bleed = bleed_val if has_bleed_trim else 0.0
        trim_w = item_w_mm - 2.0 * effective_bleed
        trim_h = item_h_mm - 2.0 * effective_bleed

        grid_w = cols * item_w_mm + max(0, cols - 1) * gutter_val
        grid_h = rows * item_h_mm + max(0, rows - 1) * gutter_val
        origin_x = (sheet_w - grid_w) / 2.0
        origin_y = ((sheet_h - footer_reserve_mm) - grid_h) / 2.0

        mark_rgb = (0x18 / 255.0, 0x18 / 255.0, 0x18 / 255.0)
        mark_len = 4.5
        mark_gap = 1.5
        total_pages = 2 if back_doc is not None else 1

        x_edges = sorted(
            {round(origin_x + c * (item_w_mm + gutter_val) + effective_bleed, 4) for c in range(cols)}
            | {
                round(origin_x + c * (item_w_mm + gutter_val) + item_w_mm - effective_bleed, 4)
                for c in range(cols)
            }
        )
        y_edges = sorted(
            {round(origin_y + r * (item_h_mm + gutter_val) + effective_bleed, 4) for r in range(rows)}
            | {
                round(origin_y + r * (item_h_mm + gutter_val) + item_h_mm - effective_bleed, 4)
                for r in range(rows)
            }
        )

        def _render_sheet_page(page_source_doc, *, mirrored: bool, page_num: int) -> None:
            page = out_doc.new_page(width=_mm2pt(sheet_w), height=_mm2pt(sheet_h))
            src_page_cnt = max(1, int(page_source_doc.page_count))
            for r in range(rows):
                for c in range(cols):
                    idx = r * cols + c
                    col_idx = (cols - 1 - c) if mirrored else c
                    x0 = origin_x + col_idx * (item_w_mm + gutter_val)
                    y0 = origin_y + r * (item_h_mm + gutter_val)
                    rect = pymupdf.Rect(
                        _mm2pt(x0),
                        _mm2pt(y0),
                        _mm2pt(x0 + item_w_mm),
                        _mm2pt(y0 + item_h_mm),
                    )
                    page.show_pdf_page(rect, page_source_doc, idx % src_page_cnt)

            if not crop_marks:
                return

            shape = page.new_shape()
            # 外围裁切线刻度严格位于整张拼版网格出血区之外，对准每个单元的真实成品裁切边
            top_y1 = origin_y - mark_gap
            top_y0 = max(1.0, top_y1 - mark_len)
            bot_y0 = origin_y + grid_h + mark_gap
            bot_y1 = min(sheet_h - 6.8, bot_y0 + mark_len)
            for xe in x_edges:
                if top_y1 > top_y0:
                    shape.draw_line(
                        pymupdf.Point(_mm2pt(xe), _mm2pt(top_y0)),
                        pymupdf.Point(_mm2pt(xe), _mm2pt(top_y1)),
                    )
                if bot_y1 > bot_y0:
                    shape.draw_line(
                        pymupdf.Point(_mm2pt(xe), _mm2pt(bot_y0)),
                        pymupdf.Point(_mm2pt(xe), _mm2pt(bot_y1)),
                    )

            left_x1 = origin_x - mark_gap
            left_x0 = max(1.0, left_x1 - mark_len)
            right_x0 = origin_x + grid_w + mark_gap
            right_x1 = min(sheet_w - 1.0, right_x0 + mark_len)
            for ye in y_edges:
                if left_x1 > left_x0:
                    shape.draw_line(
                        pymupdf.Point(_mm2pt(left_x0), _mm2pt(ye)),
                        pymupdf.Point(_mm2pt(left_x1), _mm2pt(ye)),
                    )
                if right_x1 > right_x0:
                    shape.draw_line(
                        pymupdf.Point(_mm2pt(right_x0), _mm2pt(ye)),
                        pymupdf.Point(_mm2pt(right_x1), _mm2pt(ye)),
                    )

            # 四角标准十字套准靶心（外圆 r=2.4mm + 十字线 ±3.8mm）
            reg_pad = min(max(4.8, margin_val * 0.48), 6.5)
            reg_bot_y = sheet_h - max(reg_pad, 9.2)
            reg_centers = (
                (reg_pad, reg_pad),
                (sheet_w - reg_pad, reg_pad),
                (reg_pad, reg_bot_y),
                (sheet_w - reg_pad, reg_bot_y),
            )
            for cx, cy in reg_centers:
                shape.draw_circle(pymupdf.Point(_mm2pt(cx), _mm2pt(cy)), _mm2pt(2.4))
                shape.draw_line(
                    pymupdf.Point(_mm2pt(cx - 3.8), _mm2pt(cy)),
                    pymupdf.Point(_mm2pt(cx + 3.8), _mm2pt(cy)),
                )
                shape.draw_line(
                    pymupdf.Point(_mm2pt(cx), _mm2pt(cy - 3.8)),
                    pymupdf.Point(_mm2pt(cx), _mm2pt(cy + 3.8)),
                )
            shape.finish(color=mark_rgb, width=0.3)
            shape.commit()

            side_label = "BACK MIRRORED" if mirrored else "FRONT"
            if has_bleed_trim:
                size_info = (
                    f"Item(w/bleed) {item_w_mm:.1f}x{item_h_mm:.1f}mm | "
                    f"Trim {trim_w:.1f}x{trim_h:.1f}mm | "
                    f"Bleed {effective_bleed:.1f}mm"
                )
            else:
                size_info = f"Trim {trim_w:.1f}x{trim_h:.1f}mm | Bleed 0.0mm"
            info_text = (
                f"{sheet_key} {sheet_w:.0f}x{sheet_h:.0f}mm | "
                f"{cols * rows}-up ({cols}x{rows}) | "
                f"{size_info} | Gutter {gutter_val:.1f}mm | "
                f"{side_label} (Page {page_num}/{total_pages})"
            )
            page.insert_text(
                pymupdf.Point(_mm2pt(max(6.0, origin_x)), _mm2pt(sheet_h - 2.8)),
                info_text,
                fontsize=8.5,
                fontname="helv",
                color=mark_rgb,
            )

        _render_sheet_page(src_doc, mirrored=False, page_num=1)
        if back_doc is not None:
            _render_sheet_page(back_doc, mirrored=True, page_num=2)

        out_path = Path(out_pdf)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(out_path, out_doc.tobytes(deflate=True))
    finally:
        out_doc.close()
        src_doc.close()
        if back_doc is not None:
            back_doc.close()

    return {
        "ok": True,
        "source_pdf": str(src_path.resolve()),
        "out_pdf": str(Path(out_pdf).resolve()),
        "sheet": sheet_key,
        "sheet_mm": [round(sheet_w, 2), round(sheet_h, 2)],
        "item_mm": [round(item_w_mm, 2), round(item_h_mm, 2)],
        "trim_mm": [round(trim_w, 2), round(trim_h, 2)],
        "cols": cols,
        "rows": rows,
        "nup": cols * rows,
        "page_count": total_pages,
        "duplex": bool(back_path is not None),
        "bleed_mm": effective_bleed,
        "gutter_mm": gutter_val,
    }


def render_cmyk_separation_proof(
    image_or_path: Path | str | bytes | Any,
    out_png: Path | str,
    *,
    max_tac_pct: float = 300.0,
    gcr_strength: float = 0.75,
) -> dict[str, Any]:
    """渲染高清晰度 CMYK 四色印版分色与 TAC 超墨校样图（GCR 数学近似）。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    limit = float(max_tac_pct)
    if limit <= 0.0:
        raise ValueError("max_tac_pct 须为正数。")

    art = _load_rgb_image(image_or_path)
    rgb = np.asarray(art, dtype=np.float32) / 255.0
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    c, m, y, k, tac = _compute_gcr_cmyk(rgb, gcr_strength=gcr_strength)

    max_tac = float(tac.max())
    over_mask = tac > limit
    over_pixels = int(over_mask.sum())
    over_ratio = float(over_pixels / max(1, int(tac.size)))
    passed = over_ratio <= 0.005

    mean_ink_pct = {
        "C": round(float(c.mean() * 100.0), 2),
        "M": round(float(m.mean() * 100.0), 2),
        "Y": round(float(y.mean() * 100.0), 2),
        "K": round(float(k.mean() * 100.0), 2),
    }
    max_ink_pct = {
        "C": round(float(c.max() * 100.0), 2),
        "M": round(float(m.max() * 100.0), 2),
        "Y": round(float(y.max() * 100.0), 2),
        "K": round(float(k.max() * 100.0), 2),
    }

    # 构建 TAC 超墨区热力叠印图（淡灰底图 + 琥珀预警 + 高亮品红超墨）
    gray = (0.299 * r + 0.587 * g + 0.114 * b) * 255.0
    tac_base = np.stack([gray, gray, gray], axis=-1) * 0.58 + 96.0
    warn_low = min(240.0, limit)
    warn_mask = (tac >= warn_low) & (~over_mask)
    if np.any(warn_mask):
        amber = np.array([245.0, 176.0, 48.0], dtype=np.float32)
        tac_base[warn_mask] = 0.40 * tac_base[warn_mask] + 0.60 * amber
    if np.any(over_mask):
        magenta = np.array([232.0, 28.0, 128.0], dtype=np.float32)
        tac_base[over_mask] = 0.15 * tac_base[over_mask] + 0.85 * magenta
    tac_vis = Image.fromarray(np.clip(np.rint(tac_base), 0, 255).astype(np.uint8), mode="RGB")

    # 独立灰度印版（0% 墨量=纯白 255，100% 墨量=纯黑 0）
    plates = [
        ("C", "青版 Cyan (C)", (0, 147, 208), c),
        ("M", "品红版 Magenta (M)", (204, 0, 107), m),
        ("Y", "黄版 Yellow (Y)", (224, 180, 0), y),
        ("K", "黑版 Black (K)", (26, 26, 26), k),
    ]

    canvas_w, canvas_h = 1800, 1140
    header_h = 84
    footer_h = 48
    pad = 26
    gap = 20
    body_top = header_h + 20
    body_h = canvas_h - body_top - footer_h - 18
    left_w = 520
    right_x = pad + left_w + gap
    right_w = canvas_w - right_x - pad
    cell_w = (right_w - gap) // 2
    cell_h = (body_h - gap) // 2

    canvas = Image.new("RGB", (canvas_w, canvas_h), (244, 245, 247))
    draw = ImageDraw.Draw(canvas)

    cjk_font_path = find_system_font(cjk=True) or find_system_font(cjk=False)

    def _font(sz: int):
        if cjk_font_path is not None:
            try:
                return ImageFont.truetype(str(cjk_font_path), sz)
            except OSError:
                return ImageFont.load_default()
        return ImageFont.load_default()

    f_title = _font(26)
    f_metric = _font(17)
    f_badge = _font(16)
    f_card = _font(17)
    f_small = _font(14)

    # 顶部深色标题栏
    draw.rectangle((0, 0, canvas_w, header_h), fill=(24, 27, 32))
    draw.text((pad, 25), "CMYK 四色印版分色与总墨量校样（GCR 近似）", fill=(248, 249, 251), font=f_title)

    badge_text = "达标 PASS" if passed else "超墨预警 WARN"
    badge_bg = (30, 122, 76) if passed else (201, 36, 91)
    bb = draw.textbbox((0, 0), badge_text, font=f_badge)
    bw = (bb[2] - bb[0]) + 28
    bh = 34
    bx1 = canvas_w - pad
    bx0 = bx1 - bw
    by0 = (header_h - bh) // 2
    draw.rounded_rectangle((bx0, by0, bx1, by0 + bh), radius=6, fill=badge_bg)
    draw.text((bx0 + 14, by0 + 7), badge_text, fill=(255, 255, 255), font=f_badge)

    over_str = "<0.01%" if (over_pixels > 0 and over_ratio * 100.0 < 0.01) else f"{over_ratio * 100.0:.2f}%"
    summary_text = f"Max TAC {max_tac:.1f}% / 限值 {limit:.0f}%  ·  超限像素 {over_str}"
    sb = draw.textbbox((0, 0), summary_text, font=f_metric)
    sw = sb[2] - sb[0]
    draw.text((bx0 - 22 - sw, (header_h - (sb[3] - sb[1])) // 2 - 2), summary_text, fill=(214, 220, 228), font=f_metric)

    def _fit_paste(img_rgb: Image.Image, box: tuple[int, int, int, int]) -> None:
        x0, y0, x1, y1 = box
        bw_in = max(1, x1 - x0)
        bh_in = max(1, y1 - y0)
        scale_f = min(bw_in / max(1, img_rgb.width), bh_in / max(1, img_rgb.height))
        nw = max(1, int(round(img_rgb.width * scale_f)))
        nh = max(1, int(round(img_rgb.height * scale_f)))
        resized = img_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
        px = x0 + (bw_in - nw) // 2
        py = y0 + (bh_in - nh) // 2
        canvas.paste(resized, (px, py))
        draw.rectangle((px - 1, py - 1, px + nw, py + nh), outline=(200, 206, 214), width=1)

    def _draw_card(x0: int, y0: int, w: int, h: int, title: str, right_text: str = "", dot_rgb: tuple[int, int, int] | None = None) -> tuple[int, int, int, int]:
        x1, y1 = x0 + w, y0 + h
        draw.rounded_rectangle((x0, y0, x1, y1), radius=8, fill=(255, 255, 255), outline=(216, 220, 226), width=1)
        head_h = 44
        draw.line((x0 + 1, y0 + head_h, x1 - 1, y0 + head_h), fill=(232, 235, 240), width=1)
        tx = x0 + 16
        if dot_rgb is not None:
            draw.ellipse((tx, y0 + 14, tx + 16, y0 + 30), fill=dot_rgb, outline=(180, 185, 192))
            tx += 24
        draw.text((tx, y0 + 11), title, fill=(32, 36, 42), font=f_card)
        if right_text:
            rb = draw.textbbox((0, 0), right_text, font=f_small)
            rw = rb[2] - rb[0]
            draw.text((x1 - 16 - rw, y0 + 14), right_text, fill=(92, 99, 110), font=f_small)
        return (x0 + 16, y0 + head_h + 14, x1 - 16, y1 - 16)

    # 左侧上：原图预览
    orig_inner = _draw_card(pad, body_top, left_w, cell_h, "原图预览 (Composite RGB)", f"{art.width}×{art.height}px")
    draw.rectangle(orig_inner, fill=(238, 240, 244))
    _fit_paste(art, (orig_inner[0] + 8, orig_inner[1] + 8, orig_inner[2] - 8, orig_inner[3] - 8))

    # 左侧下：TAC 超墨区热力叠印图 + 分档图例
    tac_y0 = body_top + cell_h + gap
    tac_inner = _draw_card(pad, tac_y0, left_w, cell_h, "TAC 超墨热力叠印", f"限值 {limit:.0f}%")
    legend_h = 30
    tac_img_box = (tac_inner[0], tac_inner[1], tac_inner[2], tac_inner[3] - legend_h - 6)
    draw.rectangle(tac_img_box, fill=(238, 240, 244))
    _fit_paste(tac_vis, (tac_img_box[0] + 8, tac_img_box[1] + 8, tac_img_box[2] - 8, tac_img_box[3] - 8))

    leg_y = tac_inner[3] - legend_h + 6
    leg_x = tac_inner[0] + 2
    for sw_col, sw_txt in (
        ((176, 180, 186), f"<{warn_low:.0f}% 安全"),
        ((245, 176, 48), f"{warn_low:.0f}-{limit:.0f}% 预警"),
        ((232, 28, 128), f">{limit:.0f}% 超限"),
    ):
        draw.rectangle((leg_x, leg_y + 3, leg_x + 14, leg_y + 17), fill=sw_col, outline=(160, 165, 172))
        draw.text((leg_x + 20, leg_y), sw_txt, fill=(68, 74, 84), font=f_small)
        lb = draw.textbbox((0, 0), sw_txt, font=f_small)
        leg_x += 20 + (lb[2] - lb[0]) + 18

    # 右侧 2×2：C / M / Y / K 四张独立灰度印版
    for idx, (ch_key, ch_title, dot_col, ch_arr) in enumerate(plates):
        gr = idx // 2
        gc = idx % 2
        cx0 = right_x + gc * (cell_w + gap)
        cy0 = body_top + gr * (cell_h + gap)
        stat_str = f"Mean {mean_ink_pct[ch_key]:.1f}% · Max {max_ink_pct[ch_key]:.1f}%"
        inner = _draw_card(cx0, cy0, cell_w, cell_h, ch_title, stat_str, dot_rgb=dot_col)
        draw.rectangle(inner, fill=(238, 240, 244))
        plate_u8 = np.clip(np.rint((1.0 - ch_arr) * 255.0), 0, 255).astype(np.uint8)
        plate_img = Image.fromarray(plate_u8, mode="L").convert("RGB")
        _fit_paste(plate_img, (inner[0] + 8, inner[1] + 8, inner[2] - 8, inner[3] - 8))

    # 底部页脚诚实声明
    footer_y0 = canvas_h - footer_h
    draw.rectangle((0, footer_y0, canvas_w, canvas_h), fill=(234, 236, 240))
    draw.line((0, footer_y0, canvas_w, footer_y0), fill=(210, 214, 222), width=1)
    footer_note = "注：本图为 GCR 数学近似四色分色校样，正式上机印刷前须以印刷厂 ICC Profile / RIP 挂网分色为准。"
    draw.text((pad, footer_y0 + 15), footer_note, fill=(84, 90, 100), font=f_small)

    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = BytesIO()
    canvas.save(buf, format="PNG")
    write_artifact(out_path, buf.getvalue())

    return {
        "ok": True,
        "out_png": str(out_path.resolve()),
        "size": [canvas_w, canvas_h],
        "mean_ink_pct": mean_ink_pct,
        "max_ink_pct": max_ink_pct,
        "max_tac_pct_limit": float(limit),
        "max_tac_pct_actual": round(max_tac, 2),
        "over_limit_ratio": round(over_ratio, 6),
        "passed": bool(passed),
        "note": "基于 GCR 数学模型的近似四色印版分色校样，正式上机印刷前须以印刷厂 ICC Profile / RIP 分色为准。",
    }


def _parse_hex_rgb01(raw_hex: str) -> tuple[float, float, float]:
    """解析 #RRGGBB 为 [0, 1] 浮点 RGB 元组。"""
    token = str(raw_hex or "").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", token):
        raise ValueError(f"专色必须为 #RRGGBB 格式，收到：{raw_hex!r}")
    return (
        int(token[1:3], 16) / 255.0,
        int(token[3:5], 16) / 255.0,
        int(token[5:7], 16) / 255.0,
    )


def _halftone_dot_layer(
    channel: Any,
    angle_deg: float,
    pitch: float,
    *,
    shift_x: float = 0.0,
    shift_y: float = 0.0,
    grain_jitter: Any | None = None,
) -> Any:
    """纯 NumPy 矢量化旋转坐标抗锯齿圆点挂网函数，返回 [0, 1] 油墨覆盖率。"""
    import numpy as np

    h, w = channel.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    xs = xx - float(shift_x)
    ys = yy - float(shift_y)

    rad = math.radians(float(angle_deg))
    c_a = math.cos(rad)
    s_a = math.sin(rad)
    u = xs * c_a + ys * s_a
    v = -xs * s_a + ys * c_a

    inv_p = 1.0 / max(2.5, float(pitch))
    du = u * inv_p - np.floor(u * inv_p + 0.5)
    dv = v * inv_p - np.floor(v * inv_p + 0.5)
    dist = np.sqrt(du * du + dv * dv)

    # 错位采样对应原通道浓度（模拟印版物理偏移）
    if abs(shift_x) > 1e-3 or abs(shift_y) > 1e-3:
        sx = np.clip(np.rint(xs).astype(np.int32), 0, w - 1)
        sy = np.clip(np.rint(ys).astype(np.int32), 0, h - 1)
        tone = channel[sy, sx]
    else:
        tone = channel

    if grain_jitter is not None:
        tone = np.clip(tone + grain_jitter, 0.0, 1.0)

    r_dot = np.sqrt(np.clip(tone, 0.0, 1.0)) * 0.58
    aa = max(0.06, 1.15 * inv_p)
    return np.clip((r_dot - dist) / aa + 0.5, 0.0, 1.0)


def render_halftone_effect(
    image_or_path: Path | str | bytes | Any,
    out_png: Path | str,
    *,
    mode: str = "cmyk-rosette",
    lpi: float = 10.0,
    ink_colors: list[str] | tuple[str, ...] | None = None,
    misregister_px: float = 2.5,
    paper_grain: float = 0.06,
    zoom_inset: bool = False,
) -> dict[str, Any]:
    """CMYK 经典防龟纹玫瑰斑挂网半调 & Risograph 2–3 专色孔版错位套印数字模拟引擎。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    mode_key = str(mode or "").strip().lower()
    if mode_key not in ("cmyk-rosette", "risograph"):
        raise ValueError(f"未知 halftone 模式 {mode!r}，可选：cmyk-rosette, risograph")
    lpi_val = float(lpi)
    if lpi_val <= 0.0:
        raise ValueError("lpi 须为正数。")
    mis_px = float(misregister_px)
    grain_val = max(0.0, min(0.35, float(paper_grain)))

    art = _load_rgb_image(image_or_path)
    rgb_f32 = np.asarray(art, dtype=np.float32) / 255.0
    h, w = rgb_f32.shape[:2]
    pitch = max(3.5, 96.0 / lpi_val)
    rng = np.random.default_rng(5221)

    if mode_key == "cmyk-rosette":
        angles: dict[str, float] = {"C": 15.0, "M": 75.0, "Y": 0.0, "K": 45.0}
        c, m, y, k, _ = _compute_gcr_cmyk(rgb_f32, gcr_strength=0.75)

        dc = _halftone_dot_layer(c, angles["C"], pitch)
        dm = _halftone_dot_layer(m, angles["M"], pitch)
        dy = _halftone_dot_layer(y, angles["Y"], pitch)
        dk = _halftone_dot_layer(k, angles["K"], pitch)

        # 印前黑字实墨保护（Solid-K Overprint）：防止细笔画深黑文字被粗白隙切碎
        lum = 0.2126 * rgb_f32[..., 0] + 0.7152 * rgb_f32[..., 1] + 0.0722 * rgb_f32[..., 2]
        chroma = rgb_f32.max(axis=2) - rgb_f32.min(axis=2)
        solid_k = np.clip((0.28 - lum) / 0.14, 0.0, 1.0) * np.clip((0.22 - chroma) / 0.12, 0.0, 1.0)
        dk = np.maximum(dk, solid_k)

        # 胶印减色叠印在微暖胶版纸面
        paper = np.array([0.976, 0.969, 0.953], dtype=np.float32).reshape(1, 1, 3)
        c_ink = np.array([0.06, 0.68, 0.88], dtype=np.float32).reshape(1, 1, 3)
        m_ink = np.array([0.88, 0.10, 0.52], dtype=np.float32).reshape(1, 1, 3)
        y_ink = np.array([0.98, 0.88, 0.06], dtype=np.float32).reshape(1, 1, 3)
        k_ink = np.array([0.10, 0.10, 0.11], dtype=np.float32).reshape(1, 1, 3)

        out = paper * (1.0 - dc[..., None] * (1.0 - c_ink))
        out *= 1.0 - dm[..., None] * (1.0 - m_ink)
        out *= 1.0 - dy[..., None] * (1.0 - y_ink)
        out *= 1.0 - dk[..., None] * (1.0 - k_ink)

        if grain_val > 0.0:
            noise = rng.normal(0.0, grain_val * 0.22, size=(h, w, 1)).astype(np.float32)
            out = np.clip(out + noise, 0.0, 1.0)

        ink_colors_used = ["#0FADD9", "#E01A85", "#FAE00F", "#1A1A1C"]
        effective_misregister = 0.0
    else:
        raw_inks = list(ink_colors) if ink_colors is not None else ["#1B4D5C", "#D64933"]
        cleaned_inks = [str(c).strip().upper() for c in raw_inks if str(c).strip()]
        if len(cleaned_inks) not in (2, 3):
            raise ValueError(f"risograph 模式需提供 2 或 3 个 #RRGGBB 专色，收到 {len(cleaned_inks)} 个。")
        ink_rgbs = np.array([_parse_hex_rgb01(hx) for hx in cleaned_inks], dtype=np.float32)
        n_inks = len(cleaned_inks)
        riso_angles_seq = (15.0, 75.0, 45.0)[:n_inks]
        angles = {f"ink_{idx + 1}": ang for idx, ang in enumerate(riso_angles_seq)}

        # 在减色吸收空间 (1 - RGB) 通过最小二乘非负投影分解专色浓度通道
        abs_img = np.clip(1.0 - rgb_f32, 0.0, 1.0).reshape(-1, 3)
        abs_inks = np.clip(1.0 - ink_rgbs, 0.05, 1.0)  # (n_inks, 3)
        gram = abs_inks @ abs_inks.T + np.eye(n_inks, dtype=np.float32) * 1e-3
        weights = np.linalg.solve(gram, abs_inks @ abs_img.T).T  # (H*W, n_inks)
        weights = np.clip(weights, 0.0, 1.0).reshape(h, w, n_inks)

        # 暖米艺术纸底 + 柔和纸张纤维肌理
        paper = np.array([0.966, 0.948, 0.914], dtype=np.float32).reshape(1, 1, 3)
        fiber_h = rng.normal(0.0, grain_val * 0.25, size=(h, 1, 1)).astype(np.float32)
        fiber_v = rng.normal(0.0, grain_val * 0.20, size=(1, w, 1)).astype(np.float32)
        micro_g = rng.normal(0.0, grain_val * 0.32, size=(h, w, 1)).astype(np.float32)
        out = np.clip(paper + fiber_h + fiber_v + micro_g, 0.0, 1.0)

        # 孔版粗颗粒网点 + 真实机械错位偏移套印
        riso_pitch = max(4.2, pitch * 1.12)
        shifts = (
            (-0.35 * mis_px, -0.25 * mis_px),
            (0.70 * mis_px, 0.55 * mis_px),
            (-0.20 * mis_px, 0.85 * mis_px),
        )
        for idx in range(n_inks):
            stencil_jitter = rng.normal(0.0, 0.035 + grain_val * 0.25, size=(h, w)).astype(np.float32)
            sx, sy = shifts[idx]
            dot_cov = _halftone_dot_layer(
                weights[..., idx],
                riso_angles_seq[idx],
                riso_pitch,
                shift_x=sx,
                shift_y=sy,
                grain_jitter=stencil_jitter,
            )
            ink_col = ink_rgbs[idx].reshape(1, 1, 3)
            # 孔版油墨带轻微半透明叠印特性（0.92 遮盖力）
            out = out * (1.0 - (dot_cov[..., None] * 0.92) * (1.0 - ink_col))

        ink_colors_used = cleaned_inks
        effective_misregister = mis_px

    out_u8 = np.clip(np.rint(out * 255.0), 0, 255).astype(np.uint8)
    canvas = Image.fromarray(out_u8, mode="RGB")

    # 可选右下角 400% 局部玫瑰斑/孔版网点高清重算放大镜插图（零马赛克锯齿，原生平滑圆点！）
    if zoom_inset and w >= 120 and h >= 120:
        crop_s = max(24, min(72, min(w, h) // 7))
        cx0 = max(0, (w - crop_s) // 2)
        cy0 = max(0, (h - crop_s) // 2)
        inset_s = min(crop_s * 4, max(80, min(w, h) // 2 - 20))

        pad = max(12, min(28, min(w, h) // 36))
        label_h = 26
        ix1 = w - pad
        iy1 = h - pad
        ix0 = max(pad, ix1 - inset_s)
        iy0 = max(pad + label_h, iy1 - inset_s)
        actual_w = ix1 - ix0
        actual_h = iy1 - iy0

        # 从连续调原图 LANCZOS 放大 4× 后以 4× 网点周期解析重算光滑圆点，彻底消除低分最近邻马赛克
        zoom_scale = actual_w / max(1.0, float(crop_s))
        src_patch = art.crop((cx0, cy0, cx0 + crop_s, cy0 + crop_s)).resize(
            (actual_w, actual_h), Image.Resampling.LANCZOS
        )
        z_rgb = np.asarray(src_patch, dtype=np.float32) / 255.0
        if mode_key == "cmyk-rosette":
            zc, zm, zy, zk, _ = _compute_gcr_cmyk(z_rgb, gcr_strength=0.75)
            z_pitch = pitch * zoom_scale
            zdc = _halftone_dot_layer(zc, angles["C"], z_pitch)
            zdm = _halftone_dot_layer(zm, angles["M"], z_pitch)
            zdy = _halftone_dot_layer(zy, angles["Y"], z_pitch)
            zdk = _halftone_dot_layer(zk, angles["K"], z_pitch)
            z_out = paper * (1.0 - zdc[..., None] * (1.0 - c_ink))
            z_out *= 1.0 - zdm[..., None] * (1.0 - m_ink)
            z_out *= 1.0 - zdy[..., None] * (1.0 - y_ink)
            z_out *= 1.0 - zdk[..., None] * (1.0 - k_ink)
            zoomed = Image.fromarray(np.clip(np.rint(z_out * 255.0), 0, 255).astype(np.uint8), mode="RGB")
        else:
            patch = canvas.crop((cx0, cy0, cx0 + crop_s, cy0 + crop_s))
            zoomed = patch.resize((actual_w, actual_h), Image.Resampling.BICUBIC)

        draw = ImageDraw.Draw(canvas)
        # 在采样区绘制细框标记放大镜来源位置
        draw.rectangle((cx0, cy0, cx0 + crop_s, cy0 + crop_s), outline=(244, 240, 232), width=2)
        draw.rectangle((cx0 - 1, cy0 - 1, cx0 + crop_s + 1, cy0 + crop_s + 1), outline=(26, 28, 30), width=1)
        # 细框外投影 + 深炭外框 + 顶部标签条
        draw.rectangle((ix0 - 4, iy0 - label_h - 4, ix1 + 4, iy1 + 4), fill=(26, 28, 30))
        canvas.paste(zoomed, (ix0, iy0))
        draw.rectangle((ix0, iy0 - label_h, ix1, iy0), fill=(26, 28, 30))
        draw.rectangle((ix0 - 1, iy0 - 1, ix1, iy1), outline=(238, 234, 224), width=1)

        tag_text = "400% ROSETTE ZOOM" if mode_key == "cmyk-rosette" else "400% RISO ZOOM"
        font_p = find_system_font(cjk=False)
        try:
            f_lbl = ImageFont.truetype(str(font_p), 13) if font_p else ImageFont.load_default()
        except OSError:
            f_lbl = ImageFont.load_default()
        draw.text((ix0 + 8, iy0 - label_h + 6), tag_text, fill=(244, 240, 232), font=f_lbl)

    out_path = Path(out_png)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    buf = BytesIO()
    canvas.save(buf, format="PNG")
    write_artifact(out_path, buf.getvalue())

    return {
        "ok": True,
        "mode": mode_key,
        "output_png": str(out_path.resolve()),
        "size": [int(w), int(h)],
        "angles": angles,
        "lpi": lpi_val,
        "ink_colors": ink_colors_used,
        "misregister_px": round(effective_misregister, 2),
        "zoom_inset": bool(zoom_inset),
        "note": "本输出为数字半调/孔版模拟校样，正式上机印刷与挂网角度须以印厂 RIP 挂网分色及实机打样为准。",
    }


def _build_preflight_html_report(result: dict[str, Any], page_thumbs: list[dict[str, Any]]) -> str:
    """生成高审美反 AI 味离线 HTML 印前体检单（OKLCH 暖纸色板、零 Tailwind、零 Emoji、ui_audit 0 Error）。"""
    summary = result["summary"]
    status = summary["status"]
    status_badge_cls = {
        "PASS": "badge-pass",
        "WARN": "badge-warn",
        "FAIL": "badge-fail",
    }.get(status, "badge-warn")

    cards_html_parts: list[str] = []
    for card in summary["cards"]:
        c_cls = {
            "PASS": "card-pass",
            "WARN": "card-warn",
            "FAIL": "card-fail",
            "INFO": "card-info",
        }.get(card["status"], "card-info")
        cards_html_parts.append(
            f"""<article class="kpi-card {c_cls}">
  <div class="kpi-top">
    <span class="kpi-title">{escape(str(card["title"]))}</span>
    <span class="kpi-pill">{escape(str(card["status"]))}</span>
  </div>
  <div class="kpi-metric">{escape(str(card["metric"]))}</div>
  <p class="kpi-detail">{escape(str(card["detail"]))}</p>
</article>"""
        )

    thumbs_html_parts: list[str] = []
    for th in page_thumbs:
        p_st = str(th.get("status") or "PASS").upper()
        p_cls = "badge-pass" if p_st == "PASS" else ("badge-fail" if p_st == "FAIL" else "badge-warn")
        bleed_txt = f" · 出血 {th['bleed_mm']}" if th.get("bleed_mm") else ""
        thumbs_html_parts.append(
            f"""<figure class="page-thumb">
  <img src="data:image/png;base64,{th["b64"]}" alt="第 {th["page"]} 页印前缩略预览">
  <figcaption><span>第 {th["page"]} 页 · {escape(str(th["dim_mm"]))}{escape(bleed_txt)}</span> <span class="sev-tag {p_cls}">{escape(p_st)}</span></figcaption>
</figure>"""
        )

    issues = result["issues"]
    if issues:
        rows: list[str] = []
        for iss in issues:
            sev = str(iss["severity"]).upper()
            sev_cls = "sev-error" if sev == "ERROR" else "sev-warn"
            rows.append(
                f"""<tr>
  <td><span class="sev-tag {sev_cls}">{escape(sev)}</span></td>
  <td>{escape(str(iss["category"]))}</td>
  <td>P{int(iss["page"])}</td>
  <td>{escape(str(iss["message"]))}</td>
  <td>{escape(str(iss["fix"]))}</td>
</tr>"""
            )
        issues_section = f"""<table class="issues-table">
  <thead>
    <tr>
      <th>级别</th>
      <th>检查项</th>
      <th>页码</th>
      <th>诊断说明</th>
      <th>修复建议</th>
    </tr>
  </thead>
  <tbody>
    {"".join(rows)}
  </tbody>
</table>"""
    else:
        issues_section = '<p class="clean-note">未检出阻断性错误或预警项，当前 PDF 满足基础印前几何、分辨率、字体与总墨量核查要求。</p>'

    pdf_name = Path(result["pdf_path"]).name
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>商业印刷 PDF 印前体检单 · {escape(pdf_name)}</title>
<style>
  :root {{
    --paper: #FAF7F2;
    --surface: #F2ECE2;
    --card: #FFFDF9;
    --ink: #1D211E;
    --ink-muted: #4E554F;
    --rule: #DDD4C6;
    --pass-fg: #185145;
    --pass-bg: #E4F2EE;
    --warn-fg: #7D490E;
    --warn-bg: #FBF0DC;
    --fail-fg: #8E1B2B;
    --fail-bg: #FCE8EB;
    --info-fg: #26485A;
    --info-bg: #E6F0F5;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 36px 24px 56px;
    background: var(--paper);
    color: var(--ink);
    font-family: "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei", "PingFang SC", sans-serif;
    font-size: 16px;
    line-height: 1.55;
  }}
  .wrap {{
    max-width: 1120px;
    margin: 0 auto;
  }}
  .masthead {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-end;
    gap: 16px;
    padding-bottom: 20px;
    border-bottom: 2px solid var(--ink);
    margin-bottom: 28px;
  }}
  .eyebrow {{
    font-size: 13px;
    letter-spacing: 0.14em;
    text-transform: uppercase;
    color: var(--ink-muted);
    margin: 0 0 6px;
  }}
  h1 {{
    margin: 0;
    font-family: "Noto Serif SC", "Source Han Serif SC", Georgia, serif;
    font-size: 28px;
    line-height: 1.25;
    font-weight: 700;
  }}
  .meta-line {{
    margin: 8px 0 0;
    color: var(--ink-muted);
    font-size: 15px;
  }}
  .status-badge {{
    display: inline-flex;
    align-items: center;
    padding: 8px 18px;
    border-radius: 6px;
    font-weight: 700;
    font-size: 16px;
    letter-spacing: 0.06em;
  }}
  .badge-pass {{ background: #E4F2EE; color: #185145; }}
  .badge-warn {{ background: #FBF0DC; color: #7D490E; }}
  .badge-fail {{ background: #FCE8EB; color: #8E1B2B; }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 16px;
    margin-bottom: 32px;
  }}
  .kpi-card {{
    background: var(--card);
    border: 1px solid var(--rule);
    border-left: 4px solid var(--rule);
    border-radius: 8px;
    padding: 18px 20px;
  }}
  .card-pass {{ border-left-color: #1F5E51; }}
  .card-warn {{ border-left-color: #A86418; }}
  .card-fail {{ border-left-color: #B3263A; }}
  .card-info {{ border-left-color: #2B5970; }}
  .kpi-top {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
  }}
  .kpi-title {{
    font-weight: 700;
    font-size: 15px;
    color: var(--ink);
  }}
  .kpi-pill {{
    font-size: 12px;
    font-weight: 700;
    padding: 3px 9px;
    border-radius: 4px;
    background: var(--surface);
    color: var(--ink);
  }}
  .kpi-metric {{
    font-size: 22px;
    font-weight: 700;
    margin-bottom: 6px;
    font-variant-numeric: tabular-nums;
  }}
  .kpi-detail {{
    margin: 0;
    font-size: 14px;
    color: var(--ink-muted);
  }}
  h2 {{
    font-family: "Noto Serif SC", "Source Han Serif SC", Georgia, serif;
    font-size: 20px;
    margin: 30px 0 14px;
    padding-bottom: 8px;
    border-bottom: 1px solid var(--rule);
  }}
  .thumb-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(180px, 1fr));
    gap: 16px;
    margin-bottom: 28px;
  }}
  .page-thumb {{
    margin: 0;
    background: var(--card);
    border: 1px solid var(--rule);
    border-radius: 8px;
    padding: 10px;
    text-align: center;
  }}
  .page-thumb img {{
    max-width: 100%;
    height: auto;
    border: 1px solid var(--rule);
    display: block;
    margin: 0 auto 8px;
  }}
  .page-thumb figcaption {{
    font-size: 13px;
    color: var(--ink-muted);
  }}
  .issues-table {{
    width: 100%;
    border-collapse: collapse;
    background: var(--card);
    border: 1px solid var(--rule);
    border-radius: 8px;
    overflow: hidden;
    font-size: 15px;
  }}
  .issues-table th, .issues-table td {{
    text-align: left;
    padding: 12px 14px;
    border-bottom: 1px solid var(--rule);
    vertical-align: top;
  }}
  .issues-table th {{
    background: var(--surface);
    font-weight: 700;
    color: var(--ink);
    white-space: nowrap;
  }}
  .sev-tag {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 12px;
    font-weight: 700;
  }}
  .sev-error {{ background: #FCE8EB; color: #8E1B2B; }}
  .sev-warn {{ background: #FBF0DC; color: #7D490E; }}
  .clean-note {{
    background: #E4F2EE;
    color: #185145;
    padding: 16px 20px;
    border-radius: 8px;
    font-weight: 600;
  }}
  .disclaimer {{
    margin-top: 34px;
    padding: 14px 18px;
    background: var(--surface);
    border-radius: 6px;
    font-size: 14px;
    color: var(--ink-muted);
  }}
  a:focus-visible, button:focus-visible {{
    outline: 2px solid #1F5E51;
    outline-offset: 2px;
  }}
</style>
</head>
<body>
<main class="wrap">
  <header class="masthead">
    <div>
      <p class="eyebrow">PREPRESS INDUSTRIAL PREFLIGHT REPORT</p>
      <h1>商业印刷 PDF 印前体检单</h1>
      <p class="meta-line">文件：{escape(pdf_name)} · 共 {int(result["page_count"])} 页 · 最低分辨率门槛 {result["thresholds"]["min_dpi"]:.0f} DPI · 期望出血 {result["thresholds"]["expected_bleed_mm"]:.1f} mm · TAC 限值 {result["thresholds"]["max_tac_pct"]:.0f}%</p>
    </div>
    <div class="status-badge {status_badge_cls}">结论：{escape(status)}</div>
  </header>

  <section aria-label="六项工业印前核查卡片">
    <div class="kpi-grid">
      {"".join(cards_html_parts)}
    </div>
  </section>

  <section aria-label="问题与修复清单">
    <h2>问题清单与修复建议（Error {int(summary["error_count"])} · Warn {int(summary["warn_count"])}）</h2>
    {issues_section}
  </section>

  <section aria-label="逐页缩略预览">
    <h2>逐页版面缩略预览</h2>
    <div class="thumb-grid">
      {"".join(thumbs_html_parts)}
    </div>
  </section>

  <footer class="disclaimer">
    {escape(str(summary["note"]))}
  </footer>
</main>
</body>
</html>
"""


def preflight_print_pdf(
    pdf_path: Path | str,
    *,
    out_html: Path | str | None = None,
    out_json: Path | str | None = None,
    min_dpi: float = 300.0,
    expected_bleed_mm: float = 3.0,
    max_tac_pct: float = 300.0,
    check_tac: bool = True,
) -> dict[str, Any]:
    """商业印刷 PDF 6 项工业 Preflight 体检引擎（几何出血、图像有效 DPI、字体嵌入、色彩透明、TAC 总墨量与汇总结论）。"""
    from PIL import Image

    src_path = Path(pdf_path)
    if not src_path.is_file():
        raise FileNotFoundError(f"未找到待体检 PDF：{src_path}")
    min_dpi_val = float(min_dpi)
    bleed_exp = float(expected_bleed_mm)
    tac_limit = float(max_tac_pct)
    if min_dpi_val <= 0.0 or tac_limit <= 0.0 or bleed_exp < 0.0:
        raise ValueError("min_dpi / max_tac_pct 须为正数，expected_bleed_mm 不能为负数。")

    pymupdf = import_pymupdf()
    pt_to_mm = 25.4 / 72.0

    issues: list[dict[str, Any]] = []
    geometry_pages: list[dict[str, Any]] = []
    image_entries: list[dict[str, Any]] = []
    font_entries: list[dict[str, Any]] = []
    cs_counts: dict[str, int] = {"RGB": 0, "CMYK": 0, "Gray": 0, "Indexed": 0, "Other": 0}
    smask_count = 0
    transparency_pages: list[int] = []
    page_thumbs: list[dict[str, Any]] = []

    tac_pages_checked: list[dict[str, Any]] = []
    tac_max_overall = 0.0
    tac_means: list[float] = []
    tac_over_pages: list[int] = []

    doc = pymupdf.open(str(src_path))
    try:
        page_count = doc.page_count
        if page_count <= 0:
            raise ValueError("PDF 页面数为 0，无法执行印前体检。")

        # 确定 TAC 抽检页索引（最多抽检 8 页）
        if check_tac:
            if page_count <= 8:
                tac_indices = set(range(page_count))
            else:
                step = max(1, page_count // 8)
                tac_indices = set(range(0, page_count, step)) | {page_count - 1}
        else:
            tac_indices = set()

        seen_fonts: set[tuple[int, str]] = set()

        for p_idx in range(page_count):
            page = doc[p_idx]
            page_no = p_idx + 1

            # 1. 几何与出血检查
            mbox = page.mediabox
            tbox = page.trimbox
            bbox = page.bleedbox
            media_mm = [round(mbox.width * pt_to_mm, 2), round(mbox.height * pt_to_mm, 2)]
            trim_mm = [round(tbox.width * pt_to_mm, 2), round(tbox.height * pt_to_mm, 2)]
            bleed_mm_box = [round(bbox.width * pt_to_mm, 2), round(bbox.height * pt_to_mm, 2)]
            bleed_dw = round((mbox.width - tbox.width) * pt_to_mm / 2.0, 2)
            bleed_dh = round((mbox.height - tbox.height) * pt_to_mm / 2.0, 2)
            geometry_pages.append({
                "page": page_no,
                "mediabox_mm": media_mm,
                "trimbox_mm": trim_mm,
                "bleedbox_mm": bleed_mm_box,
                "bleed_delta_mm": [bleed_dw, bleed_dh],
            })
            if bleed_exp > 0.0 and (bleed_dw < bleed_exp - 0.5 or bleed_dh < bleed_exp - 0.5):
                issues.append({
                    "severity": "warn",
                    "category": "geometry",
                    "page": page_no,
                    "message": (
                        f"MediaBox ({media_mm[0]}×{media_mm[1]}mm) 与 TrimBox ({trim_mm[0]}×{trim_mm[1]}mm) "
                        f"单边出血差为 ({bleed_dw}mm, {bleed_dh}mm)，低于期望 {bleed_exp:.1f}mm。"
                    ),
                    "fix": f"导出印刷 PDF 时设置四周 {bleed_exp:.1f}mm 出血并写入标准 TrimBox/BleedBox。",
                })

            # 2. 嵌入图像有效输出 DPI 与色彩空间检查
            for img_info in page.get_images(full=True):
                xref = int(img_info[0])
                smask = int(img_info[1])
                img_w = int(img_info[2])
                img_h = int(img_info[3])
                cs_raw = str(img_info[5] or "")
                img_name = str(img_info[7] or "")

                cs_upper = cs_raw.upper()
                if not any(tok in cs_upper for tok in ("CMYK", "RGB", "GRAY", "INDEX")):
                    # 回退读取 Image XObject /ColorSpace 与 extract_image 通道数（兼容 DeviceRGB / ICCBased）
                    try:
                        _, cs_val = doc.xref_get_key(xref, "ColorSpace")
                        if cs_val and cs_val != "null":
                            cs_upper = f"{cs_upper} {cs_val}".upper()
                    except Exception:
                        pass
                    if not any(tok in cs_upper for tok in ("CMYK", "RGB", "GRAY", "INDEX")):
                        try:
                            ext_info = doc.extract_image(xref) or {}
                            cs_name_ext = str(ext_info.get("cs-name") or "").upper()
                            cs_num = int(ext_info.get("colorspace") or 0)
                            if cs_name_ext:
                                cs_upper = f"{cs_upper} {cs_name_ext}".upper()
                            elif cs_num == 4:
                                cs_upper = "DEVICECMYK"
                            elif cs_num == 3:
                                cs_upper = "DEVICERGB"
                            elif cs_num == 1:
                                cs_upper = "DEVICEGRAY"
                        except Exception:
                            pass

                if "CMYK" in cs_upper:
                    cs_bucket = "CMYK"
                elif "RGB" in cs_upper:
                    cs_bucket = "RGB"
                elif "GRAY" in cs_upper:
                    cs_bucket = "Gray"
                elif "INDEX" in cs_upper:
                    cs_bucket = "Indexed"
                else:
                    cs_bucket = "Other"
                cs_counts[cs_bucket] += 1

                if smask > 0:
                    smask_count += 1
                    if page_no not in transparency_pages:
                        transparency_pages.append(page_no)

                rects = page.get_image_rects(xref)
                if not rects and img_name:
                    try:
                        rb = page.get_image_bbox(img_name)
                        if rb and rb.width > 0 and rb.height > 0:
                            rects = [rb]
                    except Exception:
                        rects = []

                for r_rect in rects:
                    rw_in = max(1e-4, float(r_rect.width) / 72.0)
                    rh_in = max(1e-4, float(r_rect.height) / 72.0)
                    dpi_x = img_w / rw_in
                    dpi_y = img_h / rh_in
                    eff_dpi = min(dpi_x, dpi_y)
                    image_entries.append({
                        "page": page_no,
                        "xref": xref,
                        "pixel_size": [img_w, img_h],
                        "placed_mm": [round(r_rect.width * pt_to_mm, 2), round(r_rect.height * pt_to_mm, 2)],
                        "effective_dpi": round(eff_dpi, 1),
                        "colorspace": cs_bucket,
                        "has_smask": bool(smask > 0),
                    })
                    if eff_dpi < 150.0:
                        issues.append({
                            "severity": "error",
                            "category": "images",
                            "page": page_no,
                            "message": f"嵌入位图 ({img_w}×{img_h}px) 实际有效输出分辨率仅 {eff_dpi:.1f} DPI（< 150 DPI 阻断红线）。",
                            "fix": f"替换为高分辨率原图并确保实际印刷尺寸下有效分辨率 ≥ {min_dpi_val:.0f} DPI。",
                        })
                    elif eff_dpi < min_dpi_val:
                        issues.append({
                            "severity": "warn",
                            "category": "images",
                            "page": page_no,
                            "message": f"嵌入位图 ({img_w}×{img_h}px) 实际有效输出分辨率为 {eff_dpi:.1f} DPI，低于 {min_dpi_val:.0f} DPI 标准。",
                            "fix": f"建议补充更高分辨率素材以达到 ≥ {min_dpi_val:.0f} DPI。",
                        })

            # 3. 字体嵌入与 Type3 位图字体检查
            for f_info in page.get_fonts(full=True):
                f_xref = int(f_info[0])
                f_ext = str(f_info[1] or "").strip().lower()
                f_type = str(f_info[2] or "").strip()
                f_base = str(f_info[3] or f_info[4] or "Unknown")
                embedded = f_ext not in ("", "n/a")
                is_type3 = f_type.lower() == "type3"
                key = (page_no, f_base)
                if key in seen_fonts:
                    continue
                seen_fonts.add(key)
                font_entries.append({
                    "page": page_no,
                    "xref": f_xref,
                    "basefont": f_base,
                    "type": f_type,
                    "embedded": embedded,
                    "is_type3": is_type3,
                })
                if is_type3:
                    issues.append({
                        "severity": "warn",
                        "category": "fonts",
                        "page": page_no,
                        "message": f"检测到 Type3 位图字体 {f_base!r}，缩放或 RIP 输出时易产生锯齿。",
                        "fix": "替换为 TrueType/OpenType 矢量轮廓字体或将关键标题转曲。",
                    })
                elif not embedded:
                    issues.append({
                        "severity": "warn",
                        "category": "fonts",
                        "page": page_no,
                        "message": f"字体 {f_base!r} 未嵌入 PDF（ext={f_ext or 'n/a'}），异机印刷存在替字风险。",
                        "fix": "导出印刷 PDF/X 时勾选嵌入全部字体子集，或对文字执行转曲。",
                    })

            # 4. 透明度内容流线索检测
            try:
                stream_bytes = page.read_contents()
                if b"/SMask" in stream_bytes or b"/CA " in stream_bytes or b"/ca " in stream_bytes:
                    if page_no not in transparency_pages:
                        transparency_pages.append(page_no)
            except Exception:
                pass

            # 5. TAC 总墨量 150 DPI 抽检
            if p_idx in tac_indices:
                pix = page.get_pixmap(dpi=150, alpha=False)
                pil_page = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
                tac_res = check_print_ink_coverage(pil_page, max_tac_pct=tac_limit)
                tac_max_overall = max(tac_max_overall, float(tac_res["max_tac_pct"]))
                tac_means.append(float(tac_res["mean_tac_pct"]))
                tac_pages_checked.append({
                    "page": page_no,
                    "ok": bool(tac_res["ok"]),
                    "max_tac_pct": tac_res["max_tac_pct"],
                    "mean_tac_pct": tac_res["mean_tac_pct"],
                    "over_limit_ratio": tac_res["over_limit_ratio"],
                })
                if not tac_res["ok"]:
                    tac_over_pages.append(page_no)
                    issues.append({
                        "severity": "error",
                        "category": "tac",
                        "page": page_no,
                        "message": (
                            f"第 {page_no} 页估算最大总墨量（TAC）达 {tac_res['max_tac_pct']:.1f}%，"
                            f"超限像素占比 {tac_res['over_limit_ratio'] * 100.0:.2f}%（上限 {tac_limit:.0f}%）。"
                        ),
                        "fix": "降低四色叠黑/高饱和深色区域墨量，改用单黑 K 或应用 GCR 分色曲线将 TAC 控制在限值内。",
                    })

            # HTML 报告缩略图（最多前 12 页，72 DPI 控制体积）
            if out_html is not None and p_idx < 12:
                tpix = page.get_pixmap(dpi=60, alpha=False)
                t_im = Image.frombytes("RGB", (tpix.width, tpix.height), tpix.samples)
                t_im.thumbnail((240, 320), Image.Resampling.LANCZOS)
                t_buf = BytesIO()
                t_im.save(t_buf, format="PNG")
                p_issues = [item for item in issues if item["page"] == page_no]
                p_status = (
                    "FAIL"
                    if any(item["severity"] == "error" for item in p_issues)
                    else ("WARN" if any(item["severity"] == "warn" for item in p_issues) else "PASS")
                )
                page_thumbs.append({
                    "page": page_no,
                    "dim_mm": f"{trim_mm[0]:.0f}×{trim_mm[1]:.0f}mm",
                    "bleed_mm": f"{bleed_dw:.1f}mm",
                    "status": p_status,
                    "b64": base64.b64encode(t_buf.getvalue()).decode("ascii"),
                })
    finally:
        doc.close()

    # 6. 汇总结论与 6 项检查卡片状态
    error_count = sum(1 for item in issues if item["severity"] == "error")
    warn_count = sum(1 for item in issues if item["severity"] == "warn")
    overall_status = "FAIL" if error_count > 0 else ("WARN" if warn_count > 0 else "PASS")

    def _cat_status(cat: str) -> str:
        cat_issues = [item for item in issues if item["category"] == cat]
        if any(item["severity"] == "error" for item in cat_issues):
            return "FAIL"
        if any(item["severity"] == "warn" for item in cat_issues):
            return "WARN"
        return "PASS"

    min_eff_dpi = min((e["effective_dpi"] for e in image_entries), default=None)
    unembedded_cnt = sum(1 for f in font_entries if not f["embedded"])
    type3_cnt = sum(1 for f in font_entries if f["is_type3"])
    mean_tac_overall = round(sum(tac_means) / len(tac_means), 2) if tac_means else 0.0

    color_tips: list[str] = []
    if cs_counts["RGB"] > 0:
        color_tips.append(f"含 {cs_counts['RGB']} 处 RGB 图像对象，正式胶印前须经目标 CMYK ICC 转换。")
    if smask_count > 0 or transparency_pages:
        color_tips.append(f"检测到 SMask/透明度线索（{smask_count} 处 SMask，涉及 {len(transparency_pages)} 页），建议印前拼合透明或使用 PDF/X-4 流程。")

    cards = [
        {
            "id": "geometry",
            "title": "1. 几何尺寸与出血",
            "status": _cat_status("geometry"),
            "metric": f"{geometry_pages[0]['mediabox_mm'][0]:.1f}×{geometry_pages[0]['mediabox_mm'][1]:.1f} mm",
            "detail": f"共 {page_count} 页 · 首页出血差 {geometry_pages[0]['bleed_delta_mm'][0]:.1f}/{geometry_pages[0]['bleed_delta_mm'][1]:.1f} mm",
        },
        {
            "id": "images",
            "title": "2. 位图有效输出 DPI",
            "status": _cat_status("images"),
            "metric": f"{min_eff_dpi:.1f} DPI" if min_eff_dpi is not None else "纯矢量/无位图",
            "detail": f"共检测 {len(image_entries)} 处图像绘制实例（门槛 {min_dpi_val:.0f} DPI）",
        },
        {
            "id": "fonts",
            "title": "3. 字体嵌入与 Type3",
            "status": _cat_status("fonts"),
            "metric": f"{len(font_entries)} 款字体",
            "detail": f"未嵌入 {unembedded_cnt} 款 · Type3 位图字体 {type3_cnt} 款",
        },
        {
            "id": "color_transparency",
            "title": "4. 色彩空间与透明度",
            "status": "INFO" if color_tips else "PASS",
            "metric": f"RGB {cs_counts['RGB']} / CMYK {cs_counts['CMYK']}",
            "detail": f"Gray {cs_counts['Gray']} · Indexed {cs_counts['Indexed']} · SMask {smask_count}",
        },
        {
            "id": "tac",
            "title": "5. 总墨量 TAC 核查",
            "status": _cat_status("tac") if check_tac else "INFO",
            "metric": f"{tac_max_overall:.1f}%" if check_tac else "已跳过",
            "detail": (
                f"均值 {mean_tac_overall:.1f}% · 超限页数 {len(tac_over_pages)} / 抽检 {len(tac_pages_checked)} 页"
                if check_tac
                else "调用方通过 --no-tac 跳过总墨量抽检"
            ),
        },
        {
            "id": "summary",
            "title": "6. 印前综合结论",
            "status": overall_status,
            "metric": f"{overall_status} ({error_count}E / {warn_count}W)",
            "detail": "Error 项须修复后再上机；Warn 项建议发印前与印厂确认。",
        },
    ]

    note = (
        "本印前体检基于 PDF 结构解析与 RGB→CMYK GCR 数值近似估算，"
        "用于发印前快速排雷，不替代印刷厂正式 ICC Profile 色彩管理、陷印（Trapping）与 RIP 打样审核。"
    )

    result: dict[str, Any] = {
        "ok": True,
        "pdf_path": str(src_path.resolve()),
        "page_count": page_count,
        "thresholds": {
            "min_dpi": min_dpi_val,
            "expected_bleed_mm": bleed_exp,
            "max_tac_pct": tac_limit,
            "check_tac": bool(check_tac),
        },
        "geometry": {"pages": geometry_pages},
        "images": {
            "count": len(image_entries),
            "min_effective_dpi": min_eff_dpi,
            "items": image_entries,
        },
        "fonts": {
            "count": len(font_entries),
            "unembedded_count": unembedded_cnt,
            "type3_count": type3_cnt,
            "items": font_entries,
        },
        "color_transparency": {
            "colorspaces": cs_counts,
            "smask_count": smask_count,
            "transparency_pages": transparency_pages,
            "tips": color_tips,
        },
        "tac": {
            "checked": bool(check_tac),
            "max_tac_pct_actual": round(tac_max_overall, 2),
            "mean_tac_pct": mean_tac_overall,
            "over_limit_pages": tac_over_pages,
            "pages": tac_pages_checked,
        },
        "issues": issues,
        "summary": {
            "status": overall_status,
            "error_count": error_count,
            "warn_count": warn_count,
            "cards": cards,
            "note": note,
        },
        "out_html": None,
        "out_json": None,
    }

    if out_html is not None:
        html_path = Path(out_html)
        html_path.parent.mkdir(parents=True, exist_ok=True)
        html_doc = _build_preflight_html_report(result, page_thumbs)
        write_artifact(html_path, html_doc.encode("utf-8"))
        result["out_html"] = str(html_path.resolve())

    if out_json is not None:
        json_path = Path(out_json)
        json_path.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(json_path, (json.dumps(result, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        result["out_json"] = str(json_path.resolve())

    return result


def render(
    html: str,
    size: Size,
    formats: tuple[str, ...],
    *,
    report: dict | None = None,
    full_psd_capture: bool = False,
    scale: float = 1.0,
    audit_aesthetic: bool = False,
    strict_aesthetic: bool = False,
    academic: bool = False,
    psd_grouped: bool = False,
    bleed_mm: float = 0.0,
    crop_marks: bool = False,
    prepress_swatches: tuple[str, ...] = (),
    check_tac: bool = False,
    max_tac_pct: float = 300.0,
    tac_heatmap_out: Path | None = None,
    separate_cmyk: bool = False,
    cmyk_proof_out: Path | None = None,
    auto_fit: bool = False,
    min_font_px: float = 12.0,
    sarif_out: Path | None = None,
    source_path: Path | str | None = None,
    pixel_contrast: bool = False,
) -> dict[str, bytes]:
    with open_browser() as browser:
        return render_in_browser(
            browser, html, size, formats,
            report=report, full_psd_capture=full_psd_capture, scale=scale,
            audit_aesthetic=audit_aesthetic, strict_aesthetic=strict_aesthetic, academic=academic,
            psd_grouped=psd_grouped, bleed_mm=bleed_mm, crop_marks=crop_marks,
            prepress_swatches=prepress_swatches, check_tac=check_tac,
            max_tac_pct=max_tac_pct, tac_heatmap_out=tac_heatmap_out,
            separate_cmyk=separate_cmyk, cmyk_proof_out=cmyk_proof_out,
            auto_fit=auto_fit, min_font_px=min_font_px,
            sarif_out=sarif_out, source_path=source_path,
            pixel_contrast=pixel_contrast,
        )


def render_in_browser(
    browser,
    html: str,
    size: Size,
    formats: tuple[str, ...],
    *,
    report: dict | None = None,
    full_psd_capture: bool = False,
    scale: float = 1.0,
    audit_aesthetic: bool = False,
    strict_aesthetic: bool = False,
    academic: bool = False,
    psd_grouped: bool = False,
    bleed_mm: float = 0.0,
    crop_marks: bool = False,
    prepress_swatches: tuple[str, ...] = (),
    check_tac: bool = False,
    max_tac_pct: float = 300.0,
    tac_heatmap_out: Path | None = None,
    separate_cmyk: bool = False,
    cmyk_proof_out: Path | None = None,
    auto_fit: bool = False,
    min_font_px: float = 12.0,
    sarif_out: Path | None = None,
    source_path: Path | str | None = None,
    pixel_contrast: bool = False,
) -> dict[str, bytes]:
    dpr = max(1.0, float(scale))
    page = browser.new_page(viewport=size.viewport, offline=True, device_scale_factor=dpr)
    try:
        page.set_content(html, wait_until="load")
        page.emulate_media(media="screen")
        page.evaluate("document.fonts.ready")
        page.add_style_tag(content="#yf-image-editor{display:none!important}")
        from _poster_audit import audit_poster_geometry, auto_fit_poster_dom, export_poster_sarif

        geom_audit: dict | None = None
        if auto_fit:
            fit_res = auto_fit_poster_dom(page, min_font_px=min_font_px)
            geom_audit = fit_res["after"]
            if report is not None:
                report["auto_fit"] = fit_res
                report["geometry_audit"] = geom_audit
            if sarif_out is not None and not pixel_contrast:
                sarif_file = export_poster_sarif(
                    geom_audit,
                    source_path or "poster.html",
                    sarif_out,
                )
                if report is not None:
                    report["sarif_out"] = str(sarif_file)
        elif sarif_out is not None or report is not None or pixel_contrast:
            geom_audit = audit_poster_geometry(page)
            if report is not None:
                report["geometry_audit"] = geom_audit
            if sarif_out is not None and not pixel_contrast:
                sarif_file = export_poster_sarif(
                    geom_audit,
                    source_path or "poster.html",
                    sarif_out,
                )
                if report is not None:
                    report["sarif_out"] = str(sarif_file)
        issues = page.evaluate("""() => {
            const poster = document.querySelector('[data-yf-poster]');
            const box = poster.getBoundingClientRect();
            const issues = [];
            for (const image of poster.querySelectorAll('img')) {
                if (!image.complete || !image.naturalWidth) {
                    issues.push({code:'broken-image', field:image.alt, message:'素材未加载 ' + image.alt});
                }
            }
            for (const field of poster.querySelectorAll('[data-yf-edit]')) {
                const range = document.createRange();
                range.selectNodeContents(field);
                const outside = [...range.getClientRects()].some(rect =>
                    rect.left < box.left - 1 || rect.top < box.top - 1 ||
                    rect.right > box.right + 1 || rect.bottom > box.bottom + 1);
                const style = getComputedStyle(field);
                const clipped =
                    style.overflowY !== 'visible' && field.clientHeight > 0 &&
                    field.scrollHeight > field.clientHeight + 2 ||
                    style.overflowX !== 'visible' && field.clientWidth > 0 &&
                    field.scrollWidth > field.clientWidth + 2;
                const fieldName = field.dataset.yfEdit;
                const location = field.getBoundingClientRect();
                const bbox = [location.x - box.x, location.y - box.y, location.width, location.height].map(Math.round);
                if (outside || clipped) {
                    issues.push({code:'text-outside', field:fieldName, bbox, message:'文字超出可用区域 ' + fieldName});
                }
                if (!field.innerText.trim() || !field.getClientRects().length || style.visibility !== 'visible') {
                    issues.push({code:'hidden-text', field:fieldName, bbox, message:'可编辑字段缺少可见内容 ' + fieldName});
                }
            }
            return issues;
        }""")
        if issues:
            raise CanvasError([{**issue, "size": size.label,
                                "fix_ref": f"references/poster-build.md#{issue['code']}"} for issue in issues])

        poster = page.locator("[data-yf-poster]")
        box = poster.bounding_box()
        logical = size.viewport
        if box is None or abs(box["width"] - logical["width"]) > 1 or abs(box["height"] - logical["height"]) > 1:
            raise CanvasError([{"code": "canvas-size", "size": size.label,
                                "message": "画布实际尺寸与目标尺寸不符，请检查源稿的尺寸样式。",
                                "fix_ref": "references/poster-build.md#canvas-size"}])
        outputs = {}
        if "png" in formats:
            outputs["png"] = poster.screenshot(type="png", animations="disabled")
        if audit_aesthetic or strict_aesthetic:
            aes = _audit_poster_aesthetics(page, poster, size, scale=dpr, academic=academic)
            if report is not None:
                report["aesthetic"] = aes
            if strict_aesthetic and aes["blocking_issues"]:
                raise CanvasError(aes["blocking_issues"])
        if "jpg" in formats:
            outputs["jpg"] = poster.screenshot(type="jpeg", quality=94, animations="disabled")
        if "pdf" in formats:
            page.add_style_tag(content=f"@page{{size:{size.width}{size.unit} {size.height}{size.unit};margin:0}}")
            outputs["pdf"] = page.pdf(print_background=True, prefer_css_page_size=True)
        if "psd" in formats:
            from psd_export import export_layers

            outputs["psd"] = export_layers(page, poster, outputs.get("png"), report=report,
                                           full_capture=full_psd_capture, scale=dpr,
                                           grouped=psd_grouped)
        if bleed_mm > 0 or crop_marks:
            base_png = outputs.get("png") or poster.screenshot(type="png", animations="disabled")
            prepress = apply_print_prepress(
                base_png,
                bleed_mm=bleed_mm,
                dpi=300,
                crop_marks=crop_marks,
                swatches=prepress_swatches,
                label=size.label,
            )
            outputs["prepress_png"] = prepress["png"]
            outputs["prepress_pdf"] = prepress["pdf"]
            if report is not None:
                report["prepress"] = {k: v for k, v in prepress.items() if k not in ("png", "pdf")}
        if check_tac:
            tac_png = outputs.get("png") or poster.screenshot(type="png", animations="disabled")
            tac_result = check_print_ink_coverage(
                tac_png,
                max_tac_pct=max_tac_pct,
                heatmap_out=tac_heatmap_out,
            )
            if report is not None:
                report["tac"] = tac_result
        if separate_cmyk and cmyk_proof_out is not None:
            sep_png = outputs.get("png") or poster.screenshot(type="png", animations="disabled")
            sep_result = render_cmyk_separation_proof(
                sep_png,
                cmyk_proof_out,
                max_tac_pct=max_tac_pct,
            )
            if report is not None:
                report["cmyk_proof"] = sep_result
        if pixel_contrast:
            from tempfile import NamedTemporaryFile
            from _poster_audit import audit_poster_pixel_contrast

            px_png = outputs.get("png") or poster.screenshot(type="png", animations="disabled")
            with NamedTemporaryFile(suffix=".png", prefix=".yf-px-", delete=False) as tf:
                shot_path = Path(tf.name)
                tf.write(px_png)
            try:
                px_result = audit_poster_pixel_contrast(page, shot_path)
            finally:
                shot_path.unlink(missing_ok=True)
            if report is not None:
                report["pixel_contrast"] = px_result
            if sarif_out is not None:
                combined_issues = list((geom_audit or {}).get("issues") or [])
                combined_issues.extend(px_result.get("issues") or [])
                sarif_file = export_poster_sarif(
                    combined_issues,
                    source_path or "poster.html",
                    sarif_out,
                )
                if report is not None:
                    report["sarif_out"] = str(sarif_file)
        return outputs

    finally:
        page.close()


def write_artifact(path: Path, content: bytes) -> None:
    from tempfile import NamedTemporaryFile

    with NamedTemporaryFile(dir=path.parent, prefix=".yf-image-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def _run_impose_cli(sub_argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="poster.py impose",
        description="N-up 印刷拼版引擎：支持 SRA3/A3/A4 自动排布、双面镜像套印与专业裁切线。",
    )
    parser.add_argument("src_pdf", type=Path, help="单件源 PDF（读取第 0 页）")
    parser.add_argument("--out", required=True, type=Path, help="输出拼版 PDF 路径")
    parser.add_argument("--sheet", default="SRA3", help="印张规格：A4 | A3 | SRA3（默认 SRA3）")
    parser.add_argument("--bleed-mm", type=float, default=3.0, help="出血毫米数（默认 3.0）")
    parser.add_argument("--gutter-mm", type=float, default=4.0, help="行列间距毫米数（默认 4.0）")
    parser.add_argument("--margin-mm", type=float, default=12.0, help="印张四周安全边距毫米数（默认 12.0）")
    parser.add_argument("--duplex-back", type=Path, default=None, help="双面印刷背面源 PDF（自动水平镜像套印）")
    parser.add_argument("--orientation", default="auto", choices=("auto", "portrait", "landscape"), help="印张方向")
    parser.add_argument("--no-crop-marks", action="store_true", help="关闭外围裁切线、十字套准靶心与印张信息条")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(sub_argv)
    if args.json:
        configure_utf8_stdio()
    res = impose_pdf_nup(
        args.src_pdf,
        args.out,
        sheet=args.sheet,
        bleed_mm=args.bleed_mm,
        gutter_mm=args.gutter_mm,
        margin_mm=args.margin_mm,
        duplex_back_pdf=args.duplex_back,
        orientation=args.orientation,
        crop_marks=not args.no_crop_marks,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        print(f"{res['out_pdf']} ({res['sheet']} {res['nup']}-up {res['cols']}x{res['rows']}, pages={res['page_count']})")


def _run_separate_cmyk_cli(sub_argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="poster.py separate-cmyk",
        description="CMYK 四色印版分色与 TAC 超墨校样图生成（GCR 近似）。",
    )
    parser.add_argument("image", type=Path, help="输入图像路径（PNG/JPG/WebP）")
    parser.add_argument("--out", required=True, type=Path, help="输出校样 PNG 路径")
    parser.add_argument("--max-tac-pct", type=float, default=300.0, help="总墨量上限百分比（默认 300.0）")
    parser.add_argument("--gcr", type=float, default=0.75, help="GCR 灰成分替代强度 0..1（默认 0.75）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(sub_argv)
    if args.json:
        configure_utf8_stdio()
    res = render_cmyk_separation_proof(
        args.image,
        args.out,
        max_tac_pct=args.max_tac_pct,
        gcr_strength=args.gcr,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        print(f"{res['out_png']} (Max TAC {res['max_tac_pct_actual']:.1f}%, passed={res['passed']})")


def _run_halftone_cli(sub_argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="poster.py halftone",
        description="CMYK 经典挂网半调（Rosette）与 Risograph 孔版专色错位套印渲染引擎。",
    )
    parser.add_argument("source", type=Path, help="输入图像路径（PNG/JPG/WebP）")
    parser.add_argument("--out", required=True, type=Path, help="输出 PNG 路径")
    parser.add_argument("--mode", default="cmyk-rosette", choices=("cmyk-rosette", "risograph"), help="渲染模式")
    parser.add_argument("--lpi", type=float, default=10.0, help="加网线数 LPI（默认 10.0）")
    parser.add_argument("--ink-colors", default=None, help="risograph 专色列表，逗号分隔 2–3 个 #RRGGBB")
    parser.add_argument("--misregister-px", type=float, default=2.5, help="risograph 机械错位像素偏移（默认 2.5）")
    parser.add_argument("--paper-grain", type=float, default=0.06, help="纸张肌理强度 0..0.35（默认 0.06）")
    parser.add_argument("--zoom-inset", action="store_true", help="在右下角叠加 400%% 局部网点放大镜插图")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(sub_argv)
    if args.json:
        configure_utf8_stdio()
    inks = [c.strip() for c in args.ink_colors.split(",") if c.strip()] if args.ink_colors else None
    res = render_halftone_effect(
        args.source,
        args.out,
        mode=args.mode,
        lpi=args.lpi,
        ink_colors=inks,
        misregister_px=args.misregister_px,
        paper_grain=args.paper_grain,
        zoom_inset=args.zoom_inset,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        print(f"{res['output_png']} ({res['mode']}, lpi={res['lpi']})")


def _run_preflight_pdf_cli(sub_argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="poster.py preflight-pdf",
        description="商业印刷 PDF 6 项工业 Preflight 体检引擎（几何出血、有效 DPI、字体、色彩透明、TAC 与 HTML 体检单）。",
    )
    parser.add_argument("pdf", type=Path, help="待体检 PDF 路径")
    parser.add_argument("--out-html", type=Path, default=None, help="可选导出离线 HTML 体检单路径")
    parser.add_argument("--out-json", type=Path, default=None, help="可选导出 JSON 体检报告路径")
    parser.add_argument("--min-dpi", type=float, default=300.0, help="最低有效输出 DPI 门槛（默认 300.0）")
    parser.add_argument("--expected-bleed-mm", type=float, default=3.0, help="期望单边出血毫米数（默认 3.0）")
    parser.add_argument("--max-tac-pct", type=float, default=300.0, help="总墨量 TAC 限值百分比（默认 300.0）")
    parser.add_argument("--no-tac", action="store_true", help="跳过 150 DPI 栅格化 TAC 总墨量抽检")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(sub_argv)
    if args.json:
        configure_utf8_stdio()
    res = preflight_print_pdf(
        args.pdf,
        out_html=args.out_html,
        out_json=args.out_json,
        min_dpi=args.min_dpi,
        expected_bleed_mm=args.expected_bleed_mm,
        max_tac_pct=args.max_tac_pct,
        check_tac=not args.no_tac,
    )
    if args.json:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        s = res["summary"]
        print(f"{res['pdf_path']} -> {s['status']} (errors={s['error_count']}, warns={s['warn_count']})")


def _run_swiss_grid_cli(sub_argv: list[str]) -> None:
    from _swiss_grid import (
        audit_swiss_poster_dom,
        build_swiss_grid_poster,
        compute_swiss_grid_spec,
    )

    parser = argparse.ArgumentParser(
        prog="poster.py swiss-grid",
        description="Josef Müller-Brockmann 瑞士国际主义网格海报生成器与数学对齐审计器。",
    )
    parser.add_argument("--title", required=True, help="海报主标题")
    parser.add_argument("--subtitle", default="", help="海报副标题")
    parser.add_argument("--kicker", default="ZÜRICH · KUNSTHALLE", help="顶部导语标签")
    parser.add_argument("--edition", default="NO. 012 / 2026", help="右上角编号标签")
    parser.add_argument(
        "--body",
        default="Strict modular division across columns and baseline units yields visual tension without ornament.",
        help="正文段落",
    )
    parser.add_argument(
        "--meta",
        default="12-Column Swiss Grid · Zero-CDN HTML · OKLCH Palette",
        help="元信息栏",
    )
    parser.add_argument("--out", required=True, type=Path, help="输出离线 HTML 海报路径")
    parser.add_argument("--png", type=Path, default=None, help="可选导出 PNG 截图路径")
    parser.add_argument("--width", type=int, default=1080, help="画布宽度像素（默认 1080）")
    parser.add_argument("--height", type=int, default=1350, help="画布高度像素（默认 1350）")
    parser.add_argument("--columns", type=int, default=12, help="网格列数（默认 12）")
    parser.add_argument("--margin", type=int, default=60, help="外边距像素（默认 60）")
    parser.add_argument("--gutter", type=int, default=16, help="列间距像素（默认 16）")
    parser.add_argument("--baseline", type=int, default=12, help="基线步长像素（默认 12）")
    parser.add_argument("--palette", default="warm-editorial", help="OKLCH 策展色板名（默认 warm-editorial）")
    parser.add_argument("--show-grid", action="store_true", help="叠加半透明红/青网格参考线")
    parser.add_argument("--audit-alignment", action="store_true", help="使用无头浏览器实测 DOM 单元对齐精度")
    parser.add_argument("--tolerance", type=float, default=3.0, help="DOM 对齐审计容差像素（默认 3.0）")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    args = parser.parse_args(sub_argv)
    if args.json:
        configure_utf8_stdio()
    spec = compute_swiss_grid_spec(
        width=args.width,
        height=args.height,
        columns=args.columns,
        margin_px=args.margin,
        gutter_px=args.gutter,
        baseline_px=args.baseline,
    )
    res = build_swiss_grid_poster(
        spec,
        args.out,
        palette_name=args.palette,
        show_grid_overlay=args.show_grid,
        title=args.title,
        subtitle=args.subtitle,
        kicker=args.kicker,
        edition=args.edition,
        body=args.body,
        meta=args.meta,
    )
    res["grid_spec"] = {
        "width": spec["width"],
        "height": spec["height"],
        "columns": spec["columns"],
        "margin_px": spec["margin_px"],
        "gutter_px": spec["gutter_px"],
        "baseline_px": spec["baseline_px"],
        "col_width": spec["col_width"],
        "row_count": spec["row_count"],
    }
    if args.audit_alignment or args.png is not None:
        audit = audit_swiss_poster_dom(
            args.out,
            spec,
            out_png=args.png,
            tolerance_px=args.tolerance,
        )
        res["audit"] = audit
        if audit.get("out_png"):
            res["out_png"] = audit["out_png"]
    if args.json:
        print(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    else:
        line = f"{res['out_html']} ({spec['columns']}col/{int(spec['baseline_px'])}px, palette={args.palette})"
        if "audit" in res:
            line += f" alignment={res['audit']['alignment_score']:.1f}"
        print(line)


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "impose":
        _run_impose_cli(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "separate-cmyk":
        _run_separate_cmyk_cli(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "halftone":
        _run_halftone_cli(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "swiss-grid":
        _run_swiss_grid_cli(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "preflight-pdf":
        _run_preflight_pdf_cli(raw_argv[1:])
        return

    parser = argparse.ArgumentParser(description="构建离线可编辑海报，导出本地交付文件。")
    parser.add_argument("source", nargs="?", type=Path, help="海报源稿 HTML")
    dimensions = parser.add_mutually_exclusive_group()
    dimensions.add_argument("--size", type=parse_size, default=parse_size("1080x1350"))
    dimensions.add_argument("--sizes", help="用逗号分隔多个尺寸，共用一次 Chromium 启动")
    parser.add_argument("--formats", type=parse_formats, default=("html", "png"))
    parser.add_argument("--scale", type=parse_scale, default=1.0,
                        help="输出物理像素倍率（默认 1，传 2 可将 1080x1350 直接导出 2160x2700 真 2K 超清图与 PSD）")
    parser.add_argument("--palette", choices=sorted(CURATED_PALETTES), help="注入 7 套零 Tailwind 策展色板之一")
    parser.add_argument("--theme", type=Path, help="加载 extract_palette.py 生成的 theme.json")
    parser.add_argument("--font-style", choices=sorted(FONT_PRESETS), help="注入平面海报三轨字体预设")
    parser.add_argument("--audit-aesthetic", action="store_true",
                        help="执行反 AI 味检测（Tailwind/紫蓝/Emoji/假名/文字墙/低清图）与实测像素 WCAG 对比度审计")
    parser.add_argument("--strict-aesthetic", action="store_true",
                        help="开启审美审计并将 Tailwind 原值、工具痕迹、AI 假名与 WCAG 低对比升级为阻断错误")
    parser.add_argument("--academic", action="store_true", help="学术海报模式（放宽文字墙字数上限）")
    parser.add_argument("--out-dir", type=Path)
    parser.add_argument("--json", action="store_true", help="输出简明的产物和检查结果")
    parser.add_argument("--report", type=Path, help="保存完整 JSON 验收报告")
    parser.add_argument("--full-psd-capture", action="store_true", help="以完整画布逐层截图，用于疑难 PSD 对照")
    parser.add_argument("--psd-grouped", action="store_true", help="导出真 Photoshop 图层组文件夹（lsct）分组 PSD")
    parser.add_argument("--bleed-mm", type=float, default=0.0, help="印前出血毫米数（如 3 表示 3mm 出血）")
    parser.add_argument("--crop-marks", action="store_true", help="印前裁切线、十字套准标与色标控制条")
    parser.add_argument("--check-tac", action="store_true", help="印前总墨量（TAC 百分比）近似检查并导出热力检查图")
    parser.add_argument("--separate-cmyk", action="store_true", help="导出 CMYK 四色印版分色与总墨量校样图（GCR 近似）")
    parser.add_argument("--max-tac-pct", type=float, default=300.0, help="印前总墨量上限百分比（默认 300.0）")
    parser.add_argument("--doctor", action="store_true", help="测试当前环境能否实际启动 Chromium")
    parser.add_argument("--auto-fit", action="store_true", help="自动缩字自愈溢出的可编辑文本字段（PST001）")
    parser.add_argument("--min-font-px", type=float, default=12.0, help="auto-fit 缩字自愈的最小字号下限（像素，默认 12.0）")
    parser.add_argument("--sarif", type=Path, default=None, help="导出几何排版审计 OASIS SARIF 2.1.0 JSON 文件")
    parser.add_argument("--pixel-contrast", action="store_true", help="执行像素级复杂背景文字对比度审计（PST003/PST004）")
    args = parser.parse_args(raw_argv)
    if args.json:
        configure_utf8_stdio()
    if args.doctor:
        with open_browser() as browser:
            status = {"ok": True, "python": sys.version.split()[0], "chromium": browser.version}
        if "psd" in args.formats:
            from psd_tools import __version__

            status["psd_tools"] = __version__
        if args.json:
            print(json.dumps(status, ensure_ascii=False, separators=(",", ":")))
        else:
            print(f"Python {status['python']} · Chromium {status['chromium']}")
            if "psd_tools" in status:
                print(f"PSD 导出 psd-tools {status['psd_tools']}")
        return
    if args.source is None:
        parser.error("提供海报源稿 HTML，或运行 --doctor 自检。")
    if args.max_tac_pct <= 0:
        parser.error("--max-tac-pct 须为正数。")

    # 直接对图片执行 --separate-cmyk 快捷通道
    if args.separate_cmyk and args.source.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
        out = (args.out_dir or args.source.resolve().parent / "dist").resolve()
        proof_path = out / f"{args.source.stem}-cmyk-proof.png"
        if proof_path.resolve() == args.source.resolve():
            parser.error("导出路径不能覆盖源图。")
        proof_res = render_cmyk_separation_proof(
            args.source,
            proof_path,
            max_tac_pct=args.max_tac_pct,
        )
        payload = {
            "ok": True,
            "outputs": [str(proof_path)],
            "issues": [],
            "cmyk_proof": proof_res,
        }
        if args.report:
            args.report.parent.mkdir(parents=True, exist_ok=True)
            write_artifact(args.report, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            payload["report"] = str(args.report)
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, separators=(",", ":")))
        else:
            print(proof_path)
        return

    try:
        sizes = list(dict.fromkeys(parse_size(raw) for raw in args.sizes.split(","))) if args.sizes else [args.size]
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))
    if "psd" in args.formats and any(size.unit != "px" for size in sizes):
        parser.error("PSD 画布使用像素尺寸。毫米尺寸可用于单独导出 PDF。")
    if args.bleed_mm < 0:
        parser.error("--bleed-mm 不能为负数。")

    out = (args.out_dir or args.source.resolve().parent / "dist").resolve()
    data = {"ok": True, "outputs": [], "issues": [], "renders": []}
    inputs = {path.resolve() for path in (args.source, args.theme) if path}
    destinations = {(out / f"poster-{size.label}.{kind}").resolve() for size in sizes for kind in args.formats}
    if args.bleed_mm > 0 or args.crop_marks:
        for size in sizes:
            destinations.add((out / f"poster-{size.label}-prepress.png").resolve())
            destinations.add((out / f"poster-{size.label}-prepress.pdf").resolve())
    if args.check_tac:
        for size in sizes:
            destinations.add((out / f"poster-{size.label}-tac-heatmap.png").resolve())
    if args.separate_cmyk:
        for size in sizes:
            destinations.add((out / f"poster-{size.label}-cmyk-proof.png").resolve())
    if inputs & destinations:
        parser.error("导出路径不能覆盖源稿或主题。")
    if args.report and (args.report.resolve() in inputs | destinations or args.report.suffix.lower() in MEDIA_TYPES):
        parser.error("报告必须使用独立的文件路径。")
    current_size = None
    try:
        prepared = prepare_html(
            args.source, palette_name=args.palette, theme_path=args.theme, font_style=args.font_style,
            destinations=destinations,
        )
        prepress_swatches: tuple[str, ...] = ()
        if args.palette and args.palette in CURATED_PALETTES:
            pal = CURATED_PALETTES[args.palette]
            prepress_swatches = tuple(
                v for k in ("bg", "ink", "accent") for v in (pal.get(k),) if isinstance(v, str)
            )
        need_browser = (
            (args.formats != ("html",))
            or args.audit_aesthetic
            or args.strict_aesthetic
            or args.auto_fit
            or (args.sarif is not None)
            or args.pixel_contrast
            or (args.bleed_mm > 0)
            or args.crop_marks
            or args.check_tac
            or args.separate_cmyk
        )
        with (nullcontext() if not need_browser else open_browser()) as browser:
            for size in sizes:
                current_size = size.label
                html = sized_html(prepared, size)
                outputs = {"html": html.encode("utf-8")} if "html" in args.formats else {}
                receipt = {"size": current_size, "scale": args.scale}
                tac_heatmap_path = (out / f"poster-{size.label}-tac-heatmap.png") if args.check_tac else None
                cmyk_proof_path = (out / f"poster-{size.label}-cmyk-proof.png") if args.separate_cmyk else None
                if browser is not None:
                    outputs.update(render_in_browser(
                        browser, html, size, args.formats, report=receipt,
                        full_psd_capture=args.full_psd_capture, scale=args.scale,
                        audit_aesthetic=args.audit_aesthetic, strict_aesthetic=args.strict_aesthetic,
                        academic=args.academic, psd_grouped=args.psd_grouped,
                        bleed_mm=args.bleed_mm, crop_marks=args.crop_marks,
                        prepress_swatches=prepress_swatches,
                        check_tac=args.check_tac, max_tac_pct=args.max_tac_pct,
                        tac_heatmap_out=tac_heatmap_path,
                        separate_cmyk=args.separate_cmyk,
                        cmyk_proof_out=cmyk_proof_path,
                        auto_fit=args.auto_fit,
                        min_font_px=args.min_font_px,
                        sarif_out=args.sarif,
                        source_path=args.source,
                        pixel_contrast=args.pixel_contrast,
                    ))
                data["renders"].append(receipt)
                out.mkdir(parents=True, exist_ok=True)
                for suffix, content in outputs.items():
                    if suffix == "prepress_png":
                        path = out / f"poster-{size.label}-prepress.png"
                    elif suffix == "prepress_pdf":
                        path = out / f"poster-{size.label}-prepress.pdf"
                    else:
                        path = out / f"poster-{size.label}.{suffix}"
                    write_artifact(path, content)
                    data["outputs"].append(str(path))
                    if not args.json:
                        print(path)
                if tac_heatmap_path is not None and tac_heatmap_path.is_file():
                    data["outputs"].append(str(tac_heatmap_path))
                    if not args.json:
                        print(tac_heatmap_path)
                if cmyk_proof_path is not None and cmyk_proof_path.is_file():
                    data["outputs"].append(str(cmyk_proof_path))
                    if not args.json:
                        print(cmyk_proof_path)
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        if not (args.json or args.report):
            raise
        data["ok"] = False
        data["issues"] = error.issues if isinstance(error, CanvasError) else [{
            "code": "export-error", "size": current_size, "message": str(error),
            "fix_ref": "references/poster-build.md#export-error",
        }]
        if not args.json:
            print(f"yf-image：{error}", file=sys.stderr)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(args.report, (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        data["report"] = str(args.report)
    if args.json:
        if len(data["issues"]) > 20:
            data["truncated"] = len(data["issues"]) - 20
            data["issues"] = data["issues"][:20]
        print(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    if not data["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        sys.exit(f"yf-image：{exc}")
