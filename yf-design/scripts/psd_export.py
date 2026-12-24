from io import BytesIO
import sys

from PIL import Image, ImageChops
from psd_tools import PSDImage
from psd_tools.constants import Tag


def read_rgba(data: bytes) -> Image.Image:
    with Image.open(BytesIO(data)) as image:
        return image.convert("RGBA")


def add_pixel_layer(psd: PSDImage, pixels: Image.Image, name: str, *,
                    origin: tuple[int, int] = (0, 0), visible: bool = True, trim: bool = True):
    left, top = origin
    if trim and "A" in pixels.getbands():
        bounds = pixels.getchannel("A").getbbox()
        if bounds is None:
            return None
        pixels = pixels.crop(bounds)
        left += bounds[0]
        top += bounds[1]
    # 现代软件读 Unicode 名称，旧软件仍有可读的 ASCII 名称。
    name = name[:255]
    legacy_name = name if name.isascii() and name.isprintable() else f"Layer {len(psd) + 1:02d}"
    layer = psd.create_pixel_layer(pixels, name=legacy_name, left=left, top=top)
    layer.tagged_blocks.set_data(Tag.UNICODE_LAYER_NAME, name)
    layer.visible = visible
    return layer


def encode_psd(psd: PSDImage, *, transparent_preview: Image.Image | None = None,
               merged_preview: Image.Image | None = None) -> bytes:
    output = BytesIO()
    if transparent_preview is None and merged_preview is None:
        psd.save(output)
        return output.getvalue()

    record = psd._record
    if transparent_preview is not None:
        info = record.layer_and_mask_information.layer_info
        # PSD 的负图层计数标记合成预览的 Alpha，RGB 按白底混合后存储。
        info.layer_count = -abs(info.layer_count)
        white = Image.new("RGBA", transparent_preview.size, "white")
        matted = Image.alpha_composite(white, transparent_preview).convert("RGB")
        channels = (*matted.split(), transparent_preview.getchannel("A"))
    else:
        # 海报已合成并和浏览器参考图核对，直接保存已验证的预览像素。
        channels = merged_preview.convert("RGB").split()
    record.image_data.set_data([channel.tobytes() for channel in channels], record.header)
    record.write(output)
    return output.getvalue()


def collect_layers(poster, *, full_capture: bool):
    return poster.evaluate("""(root, fullCapture) => {
        const canvas = root.getBoundingClientRect();
        const hasOverflowEffect = style => style.boxShadow !== 'none' || style.textShadow !== 'none'
            || style.filter !== 'none' || style.backdropFilter !== 'none' || style.outlineStyle !== 'none'
            || style.transform !== 'none' || style.translate !== 'none' || style.rotate !== 'none'
            || style.scale !== 'none' || style.mixBlendMode !== 'normal';
        const wholeCanvas = fullCapture || canvas.x !== 0 || canvas.y !== 0 || window.scrollX || window.scrollY
            || !Number.isInteger(canvas.width) || !Number.isInteger(canvas.height)
            || [root, document.body, document.documentElement].some(el => hasOverflowEffect(getComputedStyle(el)));
        function bounds(layer) {
            if (wholeCanvas || layer.getAnimations({subtree:true}).length) return null;
            let left = Infinity, top = Infinity, right = -Infinity, bottom = -Infinity, pad = 4;
            for (const node of [layer, ...layer.querySelectorAll('*')]) {
                const style = getComputedStyle(node);
                if (node.namespaceURI !== 'http://www.w3.org/1999/xhtml' || hasOverflowEffect(style)
                    || style.display === 'list-item'
                    || ['::before', '::after'].some(pseudo => !['none', 'normal'].includes(getComputedStyle(node, pseudo).content))) {
                    return null;
                }
                if ([...node.childNodes].some(child => child.nodeType === Node.TEXT_NODE && child.textContent.trim())) {
                    if (document.fonts.size) return null;
                    pad = Math.max(pad, Math.ceil(parseFloat(style.fontSize) || 0));
                }
                const box = node.getBoundingClientRect();
                left = Math.min(left, box.left);
                top = Math.min(top, box.top);
                right = Math.max(right, box.right);
                bottom = Math.max(bottom, box.bottom);
            }
            const x = Math.max(0, Math.floor(left - pad));
            const y = Math.max(0, Math.floor(top - pad));
            const width = Math.min(canvas.width, Math.ceil(right + pad)) - x;
            const height = Math.min(canvas.height, Math.ceil(bottom + pad)) - y;
            if (width <= 0 || height <= 0 || width * height >= canvas.width * canvas.height) return null;
            return {x, y, width, height};
        }
        return Array.from(root.children, (layer, index) => ({
            index,
            name: layer.dataset.yfLayer || layer.dataset.yfEdit || '内容 ' + (index + 1),
            z: parseInt(getComputedStyle(layer).zIndex, 10) || 0,
            clip: bounds(layer)
        })).sort((a, b) => a.z - b.z || a.index - b.index);
    }""", full_capture)


def clipped_inner_edge(pixels: Image.Image, origin: tuple[int, int], canvas: tuple[int, int]) -> bool:
    bounds = pixels.getchannel("A").getbbox()
    if bounds is None:
        return False
    left, top, right, bottom = bounds
    ox, oy = origin
    return ((left == 0 and ox > 0) or (top == 0 and oy > 0)
            or (right == pixels.width and ox + pixels.width < canvas[0])
            or (bottom == pixels.height and oy + pixels.height < canvas[1]))


def export_layers(page, poster, flattened: bytes | None, *, report: dict | None = None,
                  full_capture: bool = False, scale: float = 1.0) -> bytes:
    layers = collect_layers(poster, full_capture=full_capture)
    if not layers:
        raise ValueError("分层 PSD 需要把主视觉、文字等元素放在画布的直接子层。")

    dpr = max(1.0, float(scale))
    snapshot = {"type": "png", "animations": "disabled"}
    reference = read_rgba(flattened or poster.screenshot(**snapshot))
    page.add_style_tag(content="""
        [data-yf-solo-hidden], [data-yf-solo-hidden] * { visibility:hidden !important; }
        html[data-yf-solo], html[data-yf-solo] body,
        html[data-yf-solo] [data-yf-poster] {
            background:transparent !important; border-color:transparent !important; box-shadow:none !important;
        }
        html[data-yf-solo] [data-yf-poster]::before, html[data-yf-solo] [data-yf-poster]::after {
            visibility:hidden !important;
        }
    """)
    solo_script = """(root, index) => {
        document.documentElement.toggleAttribute('data-yf-solo', index >= 0);
        Array.from(root.children).forEach((child, i) => child.toggleAttribute('data-yf-solo-hidden', i !== index));
    }"""
    poster.evaluate(solo_script, -1)
    background = read_rgba(poster.screenshot(**snapshot))
    canvas_pixels = reference.width * reference.height
    capture_pixels = 0
    fallback = False

    def capture(use_clips):
        nonlocal capture_pixels
        psd = PSDImage.new(mode="RGB", size=reference.size)
        add_pixel_layer(psd, background.convert("RGB"), "背景")
        composite = background.copy()
        clipped, full = 0, 0
        for layer in layers:
            poster.evaluate(solo_script, layer["index"])
            clip = layer["clip"] if use_clips else None
            origin = (0, 0)
            if clip is not None:
                pixels = read_rgba(page.screenshot(**snapshot, clip=clip, omit_background=True))
                capture_pixels += pixels.width * pixels.height
                exp_w, exp_h = round(clip["width"] * dpr), round(clip["height"] * dpr)
                origin = (round(clip["x"] * dpr), round(clip["y"] * dpr))
                if (abs(pixels.width - exp_w) > 1 or abs(pixels.height - exp_h) > 1
                        or origin[0] + pixels.width > reference.width
                        or origin[1] + pixels.height > reference.height
                        or clipped_inner_edge(pixels, origin, reference.size)):
                    clip = None
            if clip is None:
                pixels = read_rgba(poster.screenshot(**snapshot, omit_background=True))
                capture_pixels += canvas_pixels
                origin = (0, 0)
                full += 1
            else:
                clipped += 1
            if add_pixel_layer(psd, pixels, layer["name"], origin=origin) is not None:
                composite.alpha_composite(pixels, dest=origin)
        diff = ImageChops.difference(reference.convert("RGB"), composite.convert("RGB"))
        red, green, blue = diff.split()
        extreme = ImageChops.lighter(red, ImageChops.lighter(green, blue))
        return psd, composite, clipped, full, extreme.histogram()

    psd, composite, clipped, full, histogram = capture(not full_capture)
    if clipped and (len(psd) < 2 or any(histogram[3:])):
        # 局部截图先过更严格的叠合复核，再使用旧的整画布流程兜底。
        psd, composite, clipped, full, histogram = capture(False)
        fallback = True
    if len(psd) < 2:
        raise ValueError("未捕获可用内容图层，请检查画布子元素是否可见。")
    large_diff = sum(histogram[13:])
    if large_diff > canvas_pixels * 0.003:
        raise ValueError("PSD 图层叠合与预览偏差过大。请将有混合模式或跨层遮罩的内容归到同一层。")
    if report is not None:
        report["psd"] = {
            "layers": [layer.name for layer in psd], "clipped_layers": clipped, "full_layers": full,
            "capture_pixels": capture_pixels, "full_canvas_baseline_pixels": canvas_pixels * len(layers),
            "fallback": fallback, "pixels_over_tolerance": large_diff, "scale": dpr,
            "pixel_size": list(reference.size),
        }
    data = encode_psd(psd, merged_preview=composite)
    reopened = PSDImage.open(BytesIO(data))
    if reopened.size != psd.size or [layer.name for layer in reopened] != [layer.name for layer in psd]:
        raise ValueError("PSD 回读时画布或图层名称不一致。")
    return data
