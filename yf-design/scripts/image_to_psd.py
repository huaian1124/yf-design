from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image, ImageChops, ImageCms, ImageOps
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

from poster import write_artifact
from psd_export import add_pixel_layer, encode_psd

Color = tuple[int, int, int]
Box = tuple[int, int, int, int]
GRAY_16_MODES = {"I", "I;16", "I;16B", "I;16L", "I;16N"}
RESERVED_NAMES = {"原图备份", "背景", "背景（修补）", "其余素材"}


@dataclass
class LayerSpec:
    name: str
    box: Box
    mask: Path | None = None
    background: Color | None = None
    inks: tuple[Color, ...] = ()
    background_image: Path | None = None


def grayscale8(image: Image.Image) -> Image.Image:
    if image.mode in GRAY_16_MODES:
        samples = np.asarray(image, dtype=np.uint32)
        return Image.fromarray(((samples + 128) // 257).astype(np.uint8))
    return image.convert("L")


def alpha_channel(image: Image.Image) -> Image.Image:
    transparent = image.info.get("transparency")
    if image.mode in GRAY_16_MODES and isinstance(transparent, int):
        # PNG 的透明样本必须在缩放成 8 位之前按原值比较。
        return Image.fromarray(np.where(np.asarray(image) == transparent, 0, 255).astype(np.uint8))
    return image.convert("RGBA").getchannel("A")


def load_image(path: Path) -> Image.Image:
    with Image.open(path) as opened:
        if opened.format not in {"PNG", "JPEG"} or getattr(opened, "is_animated", False):
            raise ValueError("请选择单帧 PNG、JPG 或 JPEG 原图。")
        image = ImageOps.exif_transpose(opened)
        if image.mode in GRAY_16_MODES:
            rgba = grayscale8(image).convert("RGBA")
            if "transparency" in image.info:
                rgba.putalpha(alpha_channel(image))
            return rgba
        rgba = image.convert("RGBA")
        profile = image.info.get("icc_profile")
        if profile and image.mode in {"RGB", "RGBA", "CMYK"}:
            color = image.convert("RGB") if image.mode == "RGBA" else image
            srgb = ImageCms.profileToProfile(color, BytesIO(profile), ImageCms.createProfile("sRGB"), outputMode="RGB")
            srgb.putalpha(rgba.getchannel("A"))
            return srgb
        return rgba


def read_color(value) -> Color | None:
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError("颜色请用 #RRGGBB，例如 #172A24。")
    return (int(value[1:3], 16), int(value[3:5], 16), int(value[5:7], 16))


def plan_asset(value, directory: Path, field: str) -> Path | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or Path(value).anchor:
        raise ValueError(f"方案内的 {field} 使用相对路径。")
    asset = (directory / value).resolve()
    if not asset.is_relative_to(directory):
        raise ValueError(f"方案内的 {field} 须位于分层方案目录内。")
    return asset


def load_plan(path: Path, size: tuple[int, int]) -> list[LayerSpec]:
    width, height = size
    entries = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(entries, list) or not entries:
        raise ValueError("分层方案须为从下到上排列的非空 JSON 数组。")
    names = set(RESERVED_NAMES)
    specs = []
    directory = path.resolve().parent
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() - {"name", "box", "mask", "background", "background_image", "ink"}:
            raise ValueError("分层方案支持 name、box、mask、background、background_image 和 ink 字段。")
        name = entry.get("name")
        if (not isinstance(name, str) or not name.strip() or len(name) > 255
                or not name.isprintable() or "\ufffd" in name or name in names):
            raise ValueError(f"请输入有效且唯一的图层名：{name!r}")
        names.add(name)
        box = entry.get("box", [0, 0, width, height])
        if not isinstance(box, list) or len(box) != 4 or any(type(n) is not int for n in box):
            raise ValueError(f"{name} 的 box 须为 [左, 上, 右, 下] 四个整数。")
        left, top, right, bottom = box
        if not (0 <= left < right <= width and 0 <= top < bottom <= height):
            raise ValueError(f"{name} 的 box 超出原图，或区域为空。")
        mask = plan_asset(entry.get("mask"), directory, "mask")
        background = read_color(entry.get("background"))
        background_image = plan_asset(entry.get("background_image"), directory, "background_image")
        if background is not None and background_image is not None:
            raise ValueError(f"{name} 的 background 与 background_image 只能使用一个。")
        values = entry.get("ink", [])
        if not isinstance(values, list):
            values = [values]
        inks = tuple(read_color(value) for value in values)
        if inks and (background is None or None in inks or background in inks or mask is not None):
            raise ValueError(f"{name} 的 ink 需要与 background 不同，且与 mask 任选其一。")
        if mask is None and "box" not in entry:
            raise ValueError(f"请为 {name} 指定 box 或 mask。")
        specs.append(LayerSpec(name, (left, top, right, bottom), mask, background, inks, background_image))
    return specs


def read_mask(path: Path, full_size: tuple[int, int], box: Box) -> Image.Image:
    with Image.open(path) as opened:
        if opened.format != "PNG":
            raise ValueError("遮罩须为灰度 PNG 或带透明通道的 PNG。")
        if "A" in opened.getbands() or "transparency" in opened.info:
            mask = alpha_channel(opened)
            if mask.getextrema() == (255, 255):
                mask = grayscale8(opened)
        else:
            mask = grayscale8(opened)
    if mask.size == full_size:
        return mask.crop(box)
    if mask.size == (box[2] - box[0], box[3] - box[1]):
        return mask
    raise ValueError(f"遮罩尺寸 {mask.size} 与原图或选定区域不一致，请按原图方向重新生成。")


def keyed_mask(patch: Image.Image, background: Color, inks: tuple[Color, ...]) -> Image.Image:
    paper = np.array(background, dtype=np.float32)
    signal = np.asarray(patch.convert("RGB"), dtype=np.float32) - paper
    best_error = np.full(signal.shape[:2], np.inf, dtype=np.float32)
    coverage = np.zeros(signal.shape[:2], dtype=np.uint8)
    for ink in inks:
        contrast = np.array(ink, dtype=np.float32) - paper
        opacity = np.clip((signal * contrast).sum(axis=-1) / (contrast @ contrast), 0, 1)
        error = ((signal - opacity[..., None] * contrast) ** 2).sum(axis=-1)
        improves = error < best_error
        coverage[improves] = np.rint(opacity[improves] * 255).astype(np.uint8)
        best_error[improves] = error[improves]
    coverage[coverage < 3] = 0
    return Image.fromarray(coverage)


@lru_cache(maxsize=1)
def model_session(_cache_path):
    from rembg import new_session

    # 模型缓存目录不同的调用使用各自的 ONNX 会话。
    return new_session("birefnet-general-lite", providers=["CPUExecutionProvider"])


def subject_mask(image: Image.Image) -> Image.Image:
    try:
        from rembg import remove
    except ImportError as exc:
        raise ValueError('自动主体抠图需要本地模型，先安装 "rembg[cpu]" 或提供 --mask。') from exc
    cache = Path(sys.prefix) / "models"
    if (cache / "models" / "birefnet-general-lite" / "birefnet-general-lite.onnx").is_file():
        os.environ.setdefault("U2NET_HOME", str(cache))
    session = model_session(os.environ.get("U2NET_HOME"))
    mask = remove(image.convert("RGB"), session=session, only_mask=True).convert("L")
    low, high = mask.getextrema()
    if mask.size != image.size or low >= 235 or high < 32:
        raise ValueError("未得到明确主体边界，请用经过核验的 --mask 或 --plan 分层。")
    return mask


def split_alpha(patch: Image.Image, mask: Image.Image) -> tuple[Image.Image, Image.Image]:
    alpha = np.asarray(patch.getchannel("A"), dtype=np.float32)
    front_alpha = np.rint(alpha * np.asarray(mask, dtype=np.float32) / 255)
    # 反解两层透明度叠合，半透明部分的覆盖率不会在交界处变淡。
    remaining_alpha = (alpha - front_alpha) * 255 / np.maximum(255 - front_alpha, 1)
    foreground, background = patch.copy(), patch.copy()
    foreground.putalpha(Image.fromarray(front_alpha.astype(np.uint8)))
    background.putalpha(Image.fromarray(np.rint(remaining_alpha).astype(np.uint8)))
    return foreground, background


def fill_region(remainder: Image.Image, spec: LayerSpec, mask: Image.Image) -> np.ndarray:
    box = spec.box
    if spec.background is not None or spec.background_image is not None:
        rgb = np.array(remainder.crop(box).convert("RGB"))
        selected = np.asarray(mask) != 0
        if spec.background_image is None:
            rgb[selected] = spec.background
        else:
            plate = load_image(spec.background_image)
            if plate.getchannel("A").getextrema()[0] < 255:
                raise ValueError(f"{spec.name} 的背景底图须为不透明图片。")
            if plate.size == remainder.size:
                plate = plate.crop(box)
            if plate.size != mask.size:
                raise ValueError(f"{spec.name} 的背景底图尺寸须与原图或选区一致。")
            rgb[selected] = np.asarray(plate.convert("RGB"))[selected]
        return rgb

    import cv2

    left, top, right, bottom = box
    # 给照片矩形框留下上下文，框内被选中时也能从框外推算背景。
    x, y = max(left - 12, 0), max(top - 12, 0)
    context = (x, y, min(right + 12, remainder.width), min(bottom + 12, remainder.height))
    rgb = np.array(remainder.crop(context).convert("RGB"))
    crop = np.s_[top - y:bottom - y, left - x:right - x]
    selection = np.zeros(rgb.shape[:2], dtype=np.uint8)
    selection[crop] = np.where(np.asarray(mask) >= 8, 255, 0)
    if selection.all():
        raise ValueError("遮罩覆盖整个可见画面，修补背景需要留出画外区域或指定背景色。")
    return cv2.inpaint(rgb, selection, 3, cv2.INPAINT_TELEA)[crop]


def split_rgb(patch: Image.Image, mask: Image.Image, background: np.ndarray) -> Image.Image:
    original = np.asarray(patch.convert("RGB"), dtype=np.float32)
    plate = background.astype(np.float32)
    delta = original - plate
    limits = np.where(delta >= 0, 255 - plate, plate)
    # 保留模型的软边；必要时补足透明度，让前景叠回背景时保留原图颜色。
    minimum = np.ceil((np.abs(delta) / np.maximum(limits, 1)).max(axis=-1) * 255)
    alpha = np.maximum(np.asarray(mask), minimum).clip(0, 255)
    opacity = np.maximum(alpha, 1)[..., None] / 255
    unmixed = np.clip(np.rint(plate + delta / opacity), 0, 255).astype(np.uint8)
    cutout = Image.fromarray(unmixed)
    cutout.putalpha(Image.fromarray(alpha.astype(np.uint8)))
    return cutout


def verify_psd(data: bytes, original: Image.Image, names: list[str], mask_names: set[str]) -> None:
    result = PSDImage.open(BytesIO(data))
    if result.size != original.size or [layer.name for layer in result] != names or result[0].visible:
        raise ValueError("PSD 回读时画布、中文层名或原图备份不符。")
    # psd-tools 可能也为其他 RGBA 图层生成蒙版，这里只核对显式请求的层。
    if not mask_names.issubset(layer.name for layer in result if layer.has_mask()):
        raise ValueError("PSD 回读时可编辑蒙版与分层方案不符。")
    candidates = [result.composite(force=True).convert("RGBA")]
    original_alpha = original.getchannel("A")
    if original_alpha.getextrema()[0] < 255:
        preview = result.topil()
        if preview is None or preview.mode != "RGBA":
            raise ValueError("PSD 合成预览缺少透明通道。")
        candidates.append(preview)
    white = Image.new("RGBA", original.size, "white")
    reference = Image.alpha_composite(white, original).convert("RGB")
    for composed in candidates:
        visual = ImageChops.difference(reference, Image.alpha_composite(white, composed).convert("RGB"))
        alpha = ImageChops.difference(original_alpha, composed.getchannel("A"))
        if max(high for _, high in visual.getextrema()) > 2 or alpha.getextrema()[1] > 2:
            raise ValueError("PSD 回读叠合与原图偏差过大，请检查图层遮罩或重叠区域。")


def preview_paths(directory: Path, name: str, index: int) -> tuple[Path, Path]:
    return (directory / f"{name}-{index:02d}-透明.png", directory / f"{name}-{index:02d}-边缘核验.png")


def save_preview(directory: Path, name: str, index: int, pixels: Image.Image) -> None:
    bounds = pixels.getchannel("A").getbbox()
    if bounds is None:
        return
    crop = pixels.crop(bounds)
    rows, cols = np.ogrid[:crop.height, :crop.width]
    checks = np.where((rows // 16 + cols // 16) % 2, 176, 237).astype(np.uint8)
    underlay = Image.fromarray(checks).convert("RGBA")
    for path, picture in zip(preview_paths(directory, name, index), (crop, Image.alpha_composite(underlay, crop))):
        output = BytesIO()
        picture.save(output, "PNG")
        write_artifact(path, output.getvalue())


def convert_image(source: Path, *, plan: Path | None = None, mask_path: Path | None = None,
                  review_dir: Path | None = None, editable_masks: bool = False) -> bytes:
    if editable_masks and not hasattr(PixelLayer, "create_mask"):
        raise ValueError('可编辑蒙版需要新版 psd-tools，请安装 "psd-tools>=1.27,<2"。')
    original = load_image(source)
    intrinsic = original.getchannel("A")
    if not intrinsic.getbbox():
        raise ValueError("原图没有可见像素。")
    transparent = intrinsic.getextrema()[0] < 255
    full = (0, 0, original.width, original.height)
    specs = load_plan(plan, original.size) if plan else [LayerSpec("主体", full, mask_path)]
    if transparent and any(spec.background_image is not None for spec in specs):
        raise ValueError("background_image 用于不透明原图，透明原图会沿用自身的 Alpha 通道。")
    remainder = original.copy()
    layers = []
    repaired = False
    for spec in reversed(specs):
        patch = remainder.crop(spec.box)
        if spec.mask:
            mask = read_mask(spec.mask, original.size, spec.box)
        elif spec.inks:
            mask = keyed_mask(patch, spec.background, spec.inks)
        elif plan or transparent:
            mask = Image.new("L", patch.size, 255)
        else:
            mask = subject_mask(original)
        if not mask.getbbox():
            raise ValueError(f"{spec.name} 的遮罩没有选中像素。")
        if transparent:
            pixels, remaining = split_alpha(patch, mask)
        else:
            background = fill_region(remainder, spec, mask)
            pixels = split_rgb(patch, mask, background)
            remaining = Image.fromarray(background).convert("RGBA")
            repaired |= spec.background is None and spec.background_image is None
        if not pixels.getchannel("A").getbbox():
            raise ValueError(f"{spec.name} 的遮罩没有选中可见内容。")
        remainder.paste(remaining, spec.box[:2])
        layers.append((spec, pixels))

    psd = PSDImage.new("RGBA" if transparent else "RGB", original.size)
    add_pixel_layer(psd, original, "原图备份", visible=False, trim=False)
    background_name = "其余素材" if transparent else ("背景（修补）" if repaired else "背景")
    add_pixel_layer(psd, remainder, background_name)
    mask_names = set()
    for spec, pixels in reversed(layers):
        # 保留蒙版覆盖的整个选区，使擦除的边缘可以恢复。
        layer = add_pixel_layer(psd, pixels.convert("RGB") if editable_masks else pixels, spec.name, origin=spec.box[:2])
        if editable_masks:
            layer.create_mask(pixels.getchannel("A"))
            mask_names.add(spec.name)
    output = encode_psd(psd, transparent_preview=original if transparent else None)
    verify_psd(output, original, [layer.name for layer in psd], mask_names)
    if review_dir:
        assets = {p.resolve() for spec in specs for p in (spec.mask, spec.background_image) if p}
        if any(path.resolve() in assets for index in range(1, len(specs) + 1)
               for path in preview_paths(review_dir, source.stem, index)):
            raise ValueError("核验图会覆盖蒙版或背景素材，请另选核验目录。")
        review_dir.mkdir(parents=True, exist_ok=True)
        for index, (spec, pixels) in enumerate(reversed(layers), 1):
            print(f"{index:02d}  {spec.name}")
            save_preview(review_dir, source.stem, index, pixels)
    return output


def main() -> None:
    parser = argparse.ArgumentParser(description="从 PNG 或 JPG 提取图层并导出 PSD。")
    parser.add_argument("sources", type=Path, nargs="+")
    destinations = parser.add_mutually_exclusive_group()
    destinations.add_argument("--out", type=Path, help="单文件的 PSD 输出路径")
    destinations.add_argument("--out-dir", type=Path, help="保存批量转换的 PSD")
    masks = parser.add_mutually_exclusive_group()
    masks.add_argument("--mask", type=Path, help="核验过的主体 PNG 遮罩")
    masks.add_argument("--plan", type=Path, help="指定语义图层的 UTF-8 JSON 文件")
    parser.add_argument("--review-dir", type=Path, help="保存每个抠图的透明 PNG 和棋盘底预览")
    parser.add_argument("--editable-masks", action="store_true", help="将前景透明度写为独立的 Photoshop 像素蒙版")
    args = parser.parse_args()
    batch = len(args.sources) > 1
    if batch and (args.out or args.plan or args.mask):
        parser.error("--out、--plan 和 --mask 适用于单个源文件。")
    jobs = [(source, args.out or (args.out_dir or source.parent / "dist") / f"{source.stem}.psd")
            for source in args.sources]
    source_paths = {path.resolve() for path in [*args.sources, args.mask, args.plan] if path}
    resolved_outputs = {out.resolve() for _, out in jobs}
    if len(resolved_outputs) != len(jobs) or resolved_outputs & source_paths:
        parser.error("输出文件名重复或与原图、蒙版或方案路径相同。")
    if args.review_dir and batch and len({source.stem.casefold() for source in args.sources}) != len(jobs):
        parser.error("同名源图需要分批导出边缘核验图。")
    if args.review_dir and batch and any(path.resolve() in source_paths for source in args.sources
                                         for path in preview_paths(args.review_dir, source.stem, 1)):
        parser.error("核验图会覆盖批次原图，请另选核验目录。")
    for source, output in jobs:
        if output.suffix.lower() != ".psd":
            parser.error("输出文件名需要以 .psd 结尾。")
        data = convert_image(source, plan=args.plan, mask_path=args.mask, review_dir=args.review_dir,
                             editable_masks=args.editable_masks)
        output.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(output, data)
        print(output.resolve())


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, RuntimeError, ImageCms.PyCMSError) as exc:
        sys.exit(f"yf-image：{exc}")
