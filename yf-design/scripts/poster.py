from __future__ import annotations

import argparse
import base64
import hashlib
import json
import re
import sys
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from html import escape
from html.parser import HTMLParser
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any
from urllib.parse import unquote, urlsplit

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

        # 底边左侧印前信息条
        info_text = f"TRIM {w}x{h}px | BLEED {bleed_val:.1f}mm | {dpi_val} DPI"
        if label:
            info_text = f"{info_text} | {label}"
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

        # 底边右侧 OKLCH 品牌色标控制条
        valid_swatches = [
            s.strip() for s in swatches
            if isinstance(s, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", s.strip())
        ]
        if valid_swatches:
            sw_w = max(18, min(32, slug_px // 3))
            sw_h = max(14, min(24, slug_px // 4))
            gap = 4
            total_sw_w = len(valid_swatches) * sw_w + max(0, len(valid_swatches) - 1) * gap
            start_x = max(tx0 + 24, tx1 - total_sw_w - 24)
            sw_y = total_h - slug_px + max(10, slug_px // 3)
            for idx, hex_color in enumerate(valid_swatches):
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
) -> dict[str, bytes]:
    with open_browser() as browser:
        return render_in_browser(
            browser, html, size, formats,
            report=report, full_psd_capture=full_psd_capture, scale=scale,
            audit_aesthetic=audit_aesthetic, strict_aesthetic=strict_aesthetic, academic=academic,
            psd_grouped=psd_grouped, bleed_mm=bleed_mm, crop_marks=crop_marks,
            prepress_swatches=prepress_swatches,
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
) -> dict[str, bytes]:
    dpr = max(1.0, float(scale))
    page = browser.new_page(viewport=size.viewport, offline=True, device_scale_factor=dpr)
    try:
        page.set_content(html, wait_until="load")
        page.emulate_media(media="screen")
        page.evaluate("document.fonts.ready")
        page.add_style_tag(content="#yf-image-editor{display:none!important}")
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
        return outputs

    finally:
        page.close()


def write_artifact(path: Path, content: bytes) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".yf-image-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> None:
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
    parser.add_argument("--doctor", action="store_true", help="测试当前环境能否实际启动 Chromium")
    args = parser.parse_args(argv)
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
            or (args.bleed_mm > 0)
            or args.crop_marks
        )
        with (nullcontext() if not need_browser else open_browser()) as browser:
            for size in sizes:
                current_size = size.label
                html = sized_html(prepared, size)
                outputs = {"html": html.encode("utf-8")} if "html" in args.formats else {}
                receipt = {"size": current_size, "scale": args.scale}
                if browser is not None:
                    outputs.update(render_in_browser(
                        browser, html, size, args.formats, report=receipt,
                        full_psd_capture=args.full_psd_capture, scale=args.scale,
                        audit_aesthetic=args.audit_aesthetic, strict_aesthetic=args.strict_aesthetic,
                        academic=args.academic, psd_grouped=args.psd_grouped,
                        bleed_mm=args.bleed_mm, crop_marks=args.crop_marks,
                        prepress_swatches=prepress_swatches,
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
