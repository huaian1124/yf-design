from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import html
import importlib.util
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import sys
from typing import Any


import importlib


class _LazyModule:
    """轻量延迟模块代理：仅在首次属性访问时导入重依赖。"""

    def __init__(self, module_name: str) -> None:
        self._module_name = module_name
        self._module: Any = None

    def __getattr__(self, item: str) -> Any:
        if self._module is None:
            self._module = importlib.import_module(self._module_name)
        return getattr(self._module, item)


np = _LazyModule("numpy")
Image = _LazyModule("PIL.Image")
ImageChops = _LazyModule("PIL.ImageChops")
ImageCms = _LazyModule("PIL.ImageCms")
ImageDraw = _LazyModule("PIL.ImageDraw")
ImageOps = _LazyModule("PIL.ImageOps")


def __getattr__(name: str) -> Any:
    if name == "urllib":
        import urllib.request
        globals()["urllib"] = urllib
        return urllib
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")



from _common import configure_utf8_stdio
import palette as palette_mod
def write_artifact(path: Path, content: bytes) -> Path:
    """原子写入二进制产物（自动创建父目录），替代对 poster.write_artifact 的顶层重依赖。"""
    from tempfile import NamedTemporaryFile

    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".yf-image-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(content)
            file.close()
            temp.replace(target)
        finally:
            temp.unlink(missing_ok=True)
    return target
def _require_psd_deps() -> tuple[Any, Any, Any, Any]:
    """按需导入 psd_tools 与 psd_export，缺失时抛出含解释器路径与安装提示的 RuntimeError。"""
    try:
        from psd_tools import PSDImage
        from psd_tools.api.layers import PixelLayer
        from psd_export import add_pixel_layer, encode_psd
    except ImportError as exc:
        raise RuntimeError(
            f"当前 Python 解释器（{sys.executable}）缺少 PSD 导出依赖（psd-tools）。"
            "请运行 `setup_runtime.py --mode psd` 安装后再试。"
        ) from exc
    return PSDImage, PixelLayer, add_pixel_layer, encode_psd

Color = tuple[int, int, int]
Box = tuple[int, int, int, int]
GRAY_16_MODES = {"I", "I;16", "I;16B", "I;16L", "I;16N"}
RESERVED_NAMES = {"原图备份", "背景", "背景（修补）", "其余素材"}
GRABCUT_NOTE = (
    "离线 GrabCut + Guided Filter 适合清晰背景主体；复杂发丝/半透明材质建议缓存原生 ONNX 轻量模型"
    "（image_to_psd.py download-model --model u2netp，约 4.7 MB）或旗舰模型 birefnet-general-lite，也可安装 rembg 或提供 --mask"
)
VALID_ENGINES = ("auto", "onnx", "rembg", "grabcut")
GRADE_PRESETS = ("studio-clean", "editorial-film", "warm-matte", "duotone", "risograph")

DEFAULT_ONNX_MODEL = "birefnet-general-lite"
ONNX_MODEL_PRIORITY = ("birefnet-general-lite", "isnet-general-use", "u2netp")
ONNX_MODELS: dict[str, dict[str, Any]] = {
    "birefnet-general-lite": {
        "filename": "birefnet-general-lite.onnx",
        "aliases": ("birefnet-general-lite.onnx", "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"),
        "url": "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        "input_size": (1024, 1024),
        "mean": (0.485, 0.456, 0.406),
        "std": (0.229, 0.224, 0.225),
        "apply_sigmoid": True,
        "output_index": -1,
        "approx_mb": 213.6,
        "desc": "BiRefNet-general-lite (Swin-Tiny, 1024x1024, 发丝级旗舰精度)",
    },
    "isnet-general-use": {
        "filename": "isnet-general-use.onnx",
        "aliases": ("isnet-general-use.onnx",),
        "url": "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx",
        "input_size": (1024, 1024),
        "mean": (0.5, 0.5, 0.5),
        "std": (1.0, 1.0, 1.0),
        "apply_sigmoid": False,
        "output_index": 0,
        "approx_mb": 170.4,
        "desc": "IS-Net General Use (1024x1024, 通用高精度主体分离)",
    },
    "u2netp": {
        "filename": "u2netp.onnx",
        "aliases": ("u2netp.onnx",),
        "url": "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx",
        "input_size": (320, 320),
        "mean": (0.485, 0.456, 0.406),
        "std": (0.229, 0.224, 0.225),
        "apply_sigmoid": False,
        "output_index": 0,
        "approx_mb": 4.4,
        "desc": "U2-Net-P (320x320, 4.4MB 超轻量极速抠图)",
    },
}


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


def _guided_filter_gray(
    guide: np.ndarray,
    src: np.ndarray,
    radius: int = 5,
    eps: float = 1e-3,
) -> np.ndarray:
    """标准 He et al. 边缘保持导向滤波（纯 OpenCV boxFilter，零 ximgproc 依赖）。"""
    import cv2

    guide_f = np.asarray(guide, dtype=np.float32)
    src_f = np.asarray(src, dtype=np.float32)
    r = max(1, int(radius))
    ksize = (2 * r + 1, 2 * r + 1)
    mean_i = cv2.boxFilter(guide_f, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    mean_p = cv2.boxFilter(src_f, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    mean_ip = cv2.boxFilter(guide_f * src_f, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    cov_ip = mean_ip - mean_i * mean_p
    mean_ii = cv2.boxFilter(guide_f * guide_f, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    var_i = np.maximum(mean_ii - mean_i * mean_i, 0.0)
    a = cov_ip / (var_i + float(eps))
    b = mean_p - a * mean_i
    mean_a = cv2.boxFilter(a, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    mean_b = cv2.boxFilter(b, cv2.CV_32F, ksize, borderType=cv2.BORDER_REFLECT)
    return np.clip(mean_a * guide_f + mean_b, 0.0, 1.0).astype(np.float32)


def grabcut_subject_mask(
    image: Image.Image,
    *,
    fg_rect: tuple[int, int, int, int] | None = None,
    feather_radius: int = 4,
) -> Image.Image:
    """离线本地智能主体抠图：Lab 边框背景显著性初始化 + GrabCut + 碎块清理 + 封闭空洞填充 + 边缘导向滤波软边。"""
    import cv2

    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    h, w = rgb.shape[:2]
    if h < 4 or w < 4:
        raise ValueError("离线 GrabCut 需要至少 4×4 像素的源图。")

    bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)

    by = min(max(2, int(round(h * 0.06))), max(1, h // 4))
    bx = min(max(2, int(round(w * 0.06))), max(1, w // 4))
    border_parts = [
        lab[:by, :].reshape(-1, 3),
        lab[h - by :, :].reshape(-1, 3),
        lab[by : h - by, :bx].reshape(-1, 3),
        lab[by : h - by, w - bx :].reshape(-1, 3),
    ]
    border_pixels = np.concatenate([p for p in border_parts if p.size > 0], axis=0)
    border_lab = np.median(border_pixels, axis=0)
    delta_e = np.linalg.norm(lab - border_lab[None, None, :], axis=-1)
    border_dists = np.linalg.norm(border_pixels - border_lab[None, :], axis=-1)
    border_std = float(np.std(border_dists))
    noise_floor = max(8.0, float(np.percentile(border_dists, 95)) * 1.35)

    gray_u8 = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    canny_edges = cv2.Canny(gray_u8, 60, 150)
    close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    edge_closed = cv2.morphologyEx(canny_edges, cv2.MORPH_CLOSE, close_k, iterations=1)

    gc_mask = np.full((h, w), cv2.GC_PR_BGD, dtype=np.uint8)
    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)

    def _run_rect_fallback() -> np.ndarray:
        rect_mask = np.zeros((h, w), dtype=np.uint8)
        rx0 = max(1, int(round(w * 0.1)))
        ry0 = max(1, int(round(h * 0.1)))
        rw0 = max(1, min(w - rx0 - 1, int(round(w * 0.8))))
        rh0 = max(1, min(h - ry0 - 1, int(round(h * 0.8))))
        cv2.grabCut(
            bgr,
            rect_mask,
            (rx0, ry0, rw0, rh0),
            np.zeros((1, 65), np.float64),
            np.zeros((1, 65), np.float64),
            5,
            cv2.GC_INIT_WITH_RECT,
        )
        return rect_mask

    ob_y = min(max(3, int(round(h * 0.04))), max(1, h // 6))
    ob_x = min(max(3, int(round(w * 0.04))), max(1, w // 6))
    interior = np.zeros((h, w), dtype=bool)
    interior[ob_y : h - ob_y, ob_x : w - ob_x] = True

    if fg_rect is not None:
        rx, ry, rw, rh = (int(v) for v in fg_rect)
        if rw <= 0 or rh <= 0:
            raise ValueError("fg_rect 的宽高须为正整数 (x, y, w, h)。")
        x0 = max(0, min(w - 1, rx))
        y0 = max(0, min(h - 1, ry))
        x1 = max(x0 + 1, min(w, rx + rw))
        y1 = max(y0 + 1, min(h, ry + rh))
        gc_mask[:, :] = cv2.GC_BGD
        roi_dist = delta_e[y0:y1, x0:x1]
        roi_pr_thr = max(noise_floor, float(np.percentile(roi_dist, 45)))
        roi_fg_thr = max(noise_floor + 10.0, float(np.percentile(roi_dist, 78)))
        roi_mask = np.full((y1 - y0, x1 - x0), cv2.GC_PR_BGD, dtype=np.uint8)
        roi_mask[roi_dist >= roi_pr_thr] = cv2.GC_PR_FGD
        sure_fg = (roi_dist >= roi_fg_thr).astype(np.uint8)
        if sure_fg.any():
            sure_fg = cv2.erode(sure_fg, np.ones((3, 3), np.uint8), iterations=1)
            roi_mask[sure_fg > 0] = cv2.GC_FGD
        if not np.any((roi_mask == cv2.GC_FGD) | (roi_mask == cv2.GC_PR_FGD)):
            roi_mask[:, :] = cv2.GC_PR_FGD
        gc_mask[y0:y1, x0:x1] = roi_mask
        has_bg = bool(np.any((gc_mask == cv2.GC_BGD) | (gc_mask == cv2.GC_PR_BGD)))
        if has_bg:
            cv2.grabCut(bgr, gc_mask, None, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_MASK)
        else:
            cv2.grabCut(bgr, gc_mask, (x0, y0, x1 - x0, y1 - y0), bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)
    else:
        gc_mask[:ob_y, :] = cv2.GC_BGD
        gc_mask[h - ob_y :, :] = cv2.GC_BGD
        gc_mask[:, :ob_x] = cv2.GC_BGD
        gc_mask[:, w - ob_x :] = cv2.GC_BGD

        core_y = min(max(ob_y + 2, int(round(h * 0.06))), max(1, h // 4))
        core_x = min(max(ob_x + 2, int(round(w * 0.06))), max(1, w // 4))
        core_region = np.zeros((h, w), dtype=bool)
        core_region[core_y : h - core_y, core_x : w - core_x] = True

        pr_fg_thr = max(18.0, 3.2 * border_std)
        fg_thr = max(30.0, 4.2 * border_std)
        inner_dist = delta_e[interior]
        salient = inner_dist[inner_dist > noise_floor]

        high_salient = interior & (delta_e >= pr_fg_thr)
        if int(high_salient.sum()) < 4 and salient.size >= 4:
            pr_fg_thr = max(noise_floor + 2.0, float(np.percentile(salient, 20)))
            fg_thr = max(noise_floor + 10.0, float(np.percentile(salient, 62)))
            high_salient = interior & (delta_e >= pr_fg_thr)

        if int(high_salient.sum()) >= 4:
            edge_salient = interior & (edge_closed > 0) & (delta_e >= max(12.0, 2.2 * border_std))
            gc_mask[high_salient | edge_salient] = cv2.GC_PR_FGD
            sure_fg = (core_region & (delta_e >= fg_thr)).astype(np.uint8)
            if sure_fg.sum() < 9 and salient.size >= 9:
                fallback_fg_thr = max(noise_floor + 10.0, float(np.percentile(salient, 62)))
                sure_fg = (core_region & (delta_e >= fallback_fg_thr)).astype(np.uint8)
            if sure_fg.sum() >= 9:
                eroded_fg = cv2.erode(sure_fg, np.ones((3, 3), np.uint8), iterations=1)
                if eroded_fg.any():
                    gc_mask[eroded_fg > 0] = cv2.GC_FGD
                else:
                    gc_mask[sure_fg > 0] = cv2.GC_FGD
            if np.any((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD)):
                cv2.grabCut(bgr, gc_mask, None, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_MASK)
            else:
                gc_mask = _run_rect_fallback()
        else:
            gc_mask = _run_rect_fallback()

    fg_bin = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)
    if fg_bin.max() == 0 and fg_rect is None:
        gc_mask = _run_rect_fallback()
        fg_bin = np.where((gc_mask == cv2.GC_FGD) | (gc_mask == cv2.GC_PR_FGD), 255, 0).astype(np.uint8)

    # 轻度开闭形态学清理细碎噪点
    small_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_OPEN, small_kernel, iterations=1)
    fg_bin = cv2.morphologyEx(fg_bin, cv2.MORPH_CLOSE, small_kernel, iterations=1)

    # 底部桌面投射阴影剥离：检测前景下半区（下 45% 高度）内色度与同行边界背景一致、
    # 仅亮度偏低且梯度平缓的灰棕投射阴影像素，剥离出前景以根除瓶底拖影粘连伪影
    ys_fg, _ = np.where(fg_bin > 0)
    if ys_fg.size > 64 and h >= 24 and w >= 24:
        fy0, fy1 = int(ys_fg.min()), int(ys_fg.max())
        fg_h = max(1, fy1 - fy0 + 1)
        lower_start = fy0 + int(round(fg_h * 0.55))
        row_border = np.concatenate([lab[:, :bx, :], lab[:, w - bx :, :]], axis=1)
        row_bg_lab = np.median(row_border, axis=1)  # (h, 3)
        chroma_diff = np.hypot(
            lab[..., 1] - row_bg_lab[:, None, 1],
            lab[..., 2] - row_bg_lab[:, None, 2],
        )
        l_row_bg = row_bg_lab[:, None, 0]
        l_ch_full = lab[..., 0]
        gx_s = cv2.Sobel(gray_u8.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)
        gy_s = cv2.Sobel(gray_u8.astype(np.float32), cv2.CV_32F, 0, 1, ksize=3)
        grad_mag = np.hypot(gx_s, gy_s)
        grad_thr = max(28.0, float(np.percentile(grad_mag[fg_bin > 0], 82)))

        lower_zone = np.zeros((h, w), dtype=bool)
        lower_zone[lower_start : fy1 + 1, :] = True
        cast_shadow = (
            (fg_bin > 0)
            & lower_zone
            & (chroma_diff < 14.5)
            & (l_ch_full < l_row_bg - 5.0)
            & (l_ch_full > l_row_bg * 0.16)
            & (grad_mag < grad_thr)
        )
        if np.any(cast_shadow):
            candidate_bin = fg_bin.copy()
            candidate_bin[cast_shadow] = 0
            # 仅对底缘 18% 接地带执行中等开运算，彻底切断瓶底外侧残留 10-15px 灰褐毛刺，同时完整保留顶部细藤条
            foot_start = fy0 + int(round(fg_h * 0.82))
            foot_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
            foot_opened = cv2.morphologyEx(candidate_bin, cv2.MORPH_OPEN, foot_kernel, iterations=1)
            candidate_bin[foot_start:, :] = foot_opened[foot_start:, :]
            candidate_bin = cv2.morphologyEx(candidate_bin, cv2.MORPH_OPEN, small_kernel, iterations=1)
            if int((candidate_bin > 0).sum()) >= int(ys_fg.size * 0.35):
                fg_bin = candidate_bin

    total_fg = int((fg_bin > 0).sum())
    if total_fg > 0:
        num_labels, labels, stats, _ = cv2.connectedComponentsWithStats(fg_bin, connectivity=8)
        if num_labels > 1:
            areas = stats[1:, cv2.CC_STAT_AREA]
            main_id = int(np.argmax(areas)) + 1
            mx0 = int(stats[main_id, cv2.CC_STAT_LEFT])
            my0 = int(stats[main_id, cv2.CC_STAT_TOP])
            mx1 = mx0 + int(stats[main_id, cv2.CC_STAT_WIDTH])
            my1 = my0 + int(stats[main_id, cv2.CC_STAT_HEIGHT])

            main_mask = np.where(labels == main_id, 255, 0).astype(np.uint8)
            near_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (17, 17))
            near_main = cv2.dilate(main_mask, near_kernel, iterations=1) > 0

            min_area = max(1.0, total_fg * 0.015)
            cleaned = main_mask.copy()
            for label_id in range(1, num_labels):
                if label_id == main_id:
                    continue
                comp = labels == label_id
                area = int(stats[label_id, cv2.CC_STAT_AREA])
                cy1 = int(stats[label_id, cv2.CC_STAT_TOP]) + int(stats[label_id, cv2.CC_STAT_HEIGHT])
                is_adj_salient = (
                    bool(np.any(comp & near_main))
                    and cy1 <= my1
                    and float(delta_e[comp].mean()) >= 22.0
                )
                if area >= min_area or is_adj_salient:
                    cleaned[comp] = 255

            # 兜底召回被 GrabCut 误切但紧邻主体上方/内部（≤8px）且高显著（ΔE >= 22.0）的组件（如暖金色黄铜瓶盖）
            if fg_rect is None:
                extra_salient = ((cleaned == 0) & interior & (delta_e >= 22.0)).astype(np.uint8) * 255
                if extra_salient.max() > 0:
                    e_num, e_labels, e_stats, _ = cv2.connectedComponentsWithStats(extra_salient, connectivity=8)
                    near_cleaned = cv2.dilate(cleaned, near_kernel, iterations=1) > 0
                    for eid in range(1, e_num):
                        e_area = int(e_stats[eid, cv2.CC_STAT_AREA])
                        if e_area < 16:
                            continue
                        ex0 = int(e_stats[eid, cv2.CC_STAT_LEFT])
                        ey0 = int(e_stats[eid, cv2.CC_STAT_TOP])
                        ex1 = ex0 + int(e_stats[eid, cv2.CC_STAT_WIDTH])
                        ey1 = ey0 + int(e_stats[eid, cv2.CC_STAT_HEIGHT])
                        e_comp = e_labels == eid
                        if (
                            ey1 <= my1
                            and ex0 >= mx0 - 16
                            and ex1 <= mx1 + 16
                            and bool(np.any(e_comp & near_cleaned))
                            and float(delta_e[e_comp].mean()) >= 22.0
                        ):
                            cleaned[e_comp] = 255

            if cleaned.max() > 0:
                fg_bin = cleaned

    # 外边界泛洪填充求反（Border Flood-Fill Hole Closing）：
    # 凡未与画布外边界连通的封闭内部空洞（如瓶身浅色纸标、按钮或高光区）全部填实为前景
    inv = np.full((h + 2, w + 2), 255, dtype=np.uint8)
    inv[1:-1, 1:-1] = np.where(fg_bin == 0, 255, 0).astype(np.uint8)
    ff_mask = np.zeros((h + 4, w + 4), dtype=np.uint8)
    cv2.floodFill(inv, ff_mask, (0, 0), 128)
    fg_bin = np.where(inv[1:-1, 1:-1] == 128, 0, 255).astype(np.uint8)

    # 仅在边缘轮廓窄带做边缘保持导向滤波软边羽化，主体核心严格 255、纯背景严格 0
    fr = max(1, int(feather_radius))
    band_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * fr + 1, 2 * fr + 1))
    dilated = cv2.dilate(fg_bin, band_kernel, iterations=1)
    eroded = cv2.erode(fg_bin, band_kernel, iterations=1)
    edge_band = (dilated > 0) & (eroded == 0)

    guide_gray = gray_u8.astype(np.float32) / 255.0
    src_mask = fg_bin.astype(np.float32) / 255.0
    guided = _guided_filter_gray(guide_gray, src_mask, radius=max(2, fr), eps=1e-3)

    alpha_f = np.zeros((h, w), dtype=np.float32)
    alpha_f[eroded > 0] = 1.0
    alpha_f[edge_band] = np.clip(guided[edge_band], 0.0, 1.0)
    # 微弱内缩 0.5px 并压低外缘半透明残渣，消除瓶颈顶边 1–2px 浅灰白边
    shrink_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    alpha_eroded_1px = cv2.erode(alpha_f, shrink_k, iterations=1)
    alpha_shrunk = np.where(alpha_f < 0.99, 0.5 * alpha_f + 0.5 * alpha_eroded_1px, alpha_f)
    alpha_shrunk = np.where((fg_bin == 0) & (alpha_shrunk < 0.35), alpha_shrunk * 0.35, alpha_shrunk)

    alpha = np.clip(np.rint(alpha_shrunk * 255.0), 0, 255).astype(np.uint8)
    # 裁剪极微弱外围 Alpha 残留噪声，同时钳位近不透明边缘
    alpha[alpha <= 4] = 0
    alpha[alpha >= 252] = 255

    mask = Image.fromarray(alpha, mode="L")
    low, high = mask.getextrema()
    if mask.size != image.size or low >= 235 or high < 32:
        raise ValueError("离线 GrabCut 未得到明确主体边界，请用 --fg-rect 框选主体，或使用 --mask / --plan 分层。")
    return mask


def _rembg_available() -> bool:
    if "rembg" in sys.modules:
        return sys.modules["rembg"] is not None
    return importlib.util.find_spec("rembg") is not None


def _onnxruntime_available() -> bool:
    if "onnxruntime" in sys.modules:
        return sys.modules["onnxruntime"] is not None
    try:
        return importlib.util.find_spec("onnxruntime") is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def default_onnx_cache_dir() -> Path:
    env_home = (os.environ.get("U2NET_HOME") or "").strip()
    if env_home:
        return Path(env_home)
    return Path(sys.prefix) / "models"


def onnx_search_dirs(cache_dir: Path | str | None = None) -> list[Path]:
    raw_dirs: list[Path] = []
    if cache_dir is not None and str(cache_dir).strip():
        raw_dirs.append(Path(cache_dir))
    env_home = (os.environ.get("U2NET_HOME") or "").strip()
    if env_home:
        raw_dirs.append(Path(env_home))
    raw_dirs.append(Path(sys.prefix) / "models")
    raw_dirs.append(Path.home() / ".u2net")

    deduped: list[Path] = []
    seen: set[str] = set()
    for d in raw_dirs:
        key = os.path.normcase(os.path.abspath(str(d)))
        if key not in seen:
            seen.add(key)
            deduped.append(d)
    return deduped


def _validate_onnx_model_name(model_name: str) -> dict[str, Any]:
    if model_name not in ONNX_MODELS:
        raise ValueError(f"未知 ONNX 抠图模型：{model_name!r}，可选：{', '.join(ONNX_MODELS)}。")
    return ONNX_MODELS[model_name]


def find_onnx_model(
    model_name: str = DEFAULT_ONNX_MODEL,
    *,
    model_path: Path | str | None = None,
    cache_dir: Path | str | None = None,
) -> Path | None:
    spec = _validate_onnx_model_name(model_name)
    if model_path is not None:
        explicit = Path(model_path)
        if explicit.is_file():
            return explicit
    for base_dir in onnx_search_dirs(cache_dir):
        for alias in spec["aliases"]:
            for cand in (base_dir / alias, base_dir / "models" / model_name / alias):
                try:
                    if cand.is_file() and cand.stat().st_size >= 1024:
                        return cand
                except OSError:
                    continue
    return None


def list_cached_onnx_models(*, cache_dir: Path | str | None = None) -> dict[str, str]:
    found: dict[str, str] = {}
    for name in ONNX_MODEL_PRIORITY:
        hit = find_onnx_model(name, cache_dir=cache_dir)
        if hit is not None:
            found[name] = str(hit)
    return found


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(256 * 1024)
            if not chunk:
                break
            hasher.update(chunk)
    return hasher.hexdigest()


def download_onnx_model(
    model_name: str = DEFAULT_ONNX_MODEL,
    *,
    dest_dir: Path | str | None = None,
    force: bool = False,
    timeout: int = 300,
) -> dict[str, Any]:
    spec = _validate_onnx_model_name(model_name)
    dest = Path(dest_dir) if dest_dir is not None else default_onnx_cache_dir()
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / spec["filename"]

    if not force and target.is_file() and target.stat().st_size >= 1_000_000:
        return {
            "ok": True,
            "model": model_name,
            "path": str(target.resolve()),
            "bytes": target.stat().st_size,
            "sha256": _sha256_file(target),
            "cached": True,
            "url": spec["url"],
        }

    import urllib.request

    part = target.with_suffix(".onnx.part")
    req = urllib.request.Request(
        spec["url"],
        headers={"User-Agent": "yf-design-onnx-downloader"},
    )
    hasher = hashlib.sha256()
    written = 0
    expected_len: int | None = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, part.open("wb") as out_f:
            headers = getattr(resp, "headers", None)
            cl_raw = headers.get("Content-Length") if headers is not None else None
            if cl_raw is not None:
                try:
                    expected_len = int(str(cl_raw).strip())
                except ValueError:
                    expected_len = None
            while True:
                chunk = resp.read(256 * 1024)
                if not chunk:
                    break
                out_f.write(chunk)
                hasher.update(chunk)
                written += len(chunk)

        if expected_len is not None and written != expected_len:
            raise ValueError(
                f"下载 ONNX 模型 {model_name} 不完整：期望 {expected_len} 字节，实际 {written} 字节。"
            )
        if written < 1_000_000:
            raise ValueError(
                f"下载 ONNX 模型 {model_name} 文件过小（{written} 字节 < 1,000,000 字节），已丢弃。"
            )
        part.replace(target)
        return {
            "ok": True,
            "model": model_name,
            "path": str(target.resolve()),
            "bytes": written,
            "sha256": hasher.hexdigest(),
            "cached": False,
            "url": spec["url"],
        }
    finally:
        if part.exists():
            part.unlink(missing_ok=True)


@lru_cache(maxsize=4)
def _load_onnx_session(model_path_str: str):
    import onnxruntime as ort

    opts = ort.SessionOptions()
    opts.intra_op_num_threads = max(1, min(4, os.cpu_count() or 4))
    opts.inter_op_num_threads = 1
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    return ort.InferenceSession(
        model_path_str,
        sess_options=opts,
        providers=["CPUExecutionProvider"],
    )


def onnx_subject_mask(
    image: Image.Image,
    *,
    model_name: str = DEFAULT_ONNX_MODEL,
    model_path: Path | str | None = None,
    auto_download: bool = False,
    cache_dir: Path | str | None = None,
) -> Image.Image:
    spec = _validate_onnx_model_name(model_name)
    if not _onnxruntime_available():
        raise ValueError("原生 ONNX 抠图需要 onnxruntime，请先安装 onnxruntime 或使用 --engine grabcut。")
    resolved = find_onnx_model(model_name, model_path=model_path, cache_dir=cache_dir)
    if resolved is None and auto_download:
        dl = download_onnx_model(model_name, dest_dir=cache_dir)
        resolved = Path(dl["path"])
    if resolved is None:
        raise ValueError(
            f"未找到本地 ONNX 抠图模型 {model_name!r}，请先运行 "
            f"`image_to_psd.py download-model --model {model_name}` 或改用 --engine grabcut。"
        )

    in_w, in_h = spec["input_size"]
    resized = image.convert("RGB").resize((in_w, in_h), Image.Resampling.BILINEAR)
    arr = np.asarray(resized, dtype=np.float32) / 255.0
    mean = np.asarray(spec["mean"], dtype=np.float32).reshape(1, 1, 3)
    std = np.asarray(spec["std"], dtype=np.float32).reshape(1, 1, 3)
    norm = (arr - mean) / std
    tensor = np.ascontiguousarray(np.transpose(norm, (2, 0, 1))[None, ...], dtype=np.float32)

    session = _load_onnx_session(str(resolved.resolve()))
    input_name = session.get_inputs()[0].name
    outputs = session.run(None, {input_name: tensor})
    raw = np.asarray(outputs[spec["output_index"]], dtype=np.float32)
    pred = np.squeeze(raw)
    while pred.ndim > 2:
        pred = pred[0]
    if pred.ndim != 2:
        raise ValueError(f"ONNX 抠图模型输出维度异常：{raw.shape}。")

    if spec["apply_sigmoid"]:
        pred = 1.0 / (1.0 + np.exp(-np.clip(pred, -60.0, 60.0)))
    pmin = float(pred.min())
    pmax = float(pred.max())
    if pmax - pmin > 1e-6:
        pred = (pred - pmin) / (pmax - pmin)
    else:
        pred = np.clip(pred, 0.0, 1.0)

    mask_u8 = np.clip(np.rint(pred * 255.0), 0, 255).astype(np.uint8)
    mask = Image.fromarray(mask_u8, mode="L").resize(image.size, Image.Resampling.LANCZOS)
    low, high = mask.getextrema()
    if mask.size != image.size or low >= 235 or high < 32:
        raise ValueError("原生 ONNX 抠图未得到明确主体边界，请用经过核验的 --mask 或 --plan 分层。")
    return mask


def resolve_auto_engine(
    onnx_model: str | None = None,
    *,
    model_path: Path | str | None = None,
    cache_dir: Path | str | None = None,
) -> tuple[str, str | None]:
    if _rembg_available():
        return ("rembg", None)
    if _onnxruntime_available():
        if onnx_model is not None or model_path is not None:
            target_model = onnx_model or DEFAULT_ONNX_MODEL
            if find_onnx_model(target_model, model_path=model_path, cache_dir=cache_dir) is not None:
                return ("onnx", target_model)
        else:
            for candidate in ONNX_MODEL_PRIORITY:
                if find_onnx_model(candidate, cache_dir=cache_dir) is not None:
                    return ("onnx", candidate)
    return ("grabcut", None)


@lru_cache(maxsize=1)
def model_session(_cache_path):
    from rembg import new_session

    # 模型缓存目录不同的调用使用各自的 ONNX 会话。
    return new_session("birefnet-general-lite", providers=["CPUExecutionProvider"])


def subject_mask(
    image: Image.Image,
    *,
    engine: str = "auto",
    fg_rect: tuple[int, int, int, int] | None = None,
    onnx_model: str | None = None,
    model_path: Path | str | None = None,
    auto_download: bool = False,
) -> Image.Image:
    choice = str(engine or "auto").strip().lower()
    if choice not in VALID_ENGINES:
        raise ValueError(f"未知抠图引擎：{engine!r}，可选：{', '.join(VALID_ENGINES)}。")
    chosen_onnx = onnx_model
    if choice == "auto":
        choice, resolved_model = resolve_auto_engine(onnx_model=onnx_model, model_path=model_path)
        if choice == "onnx" and chosen_onnx is None:
            chosen_onnx = resolved_model
    if choice == "grabcut":
        return grabcut_subject_mask(image, fg_rect=fg_rect)
    if choice == "onnx":
        return onnx_subject_mask(
            image,
            model_name=chosen_onnx or DEFAULT_ONNX_MODEL,
            model_path=model_path,
            auto_download=auto_download,
        )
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


def decontaminate_foreground(
    image: Image.Image,
    alpha: Image.Image,
    *,
    fine_radius: int = 5,
    coarse_radius: int = 17,
) -> Image.Image:
    """基于 PyMatting 抠图方程 I = αF + (1-α)B 的纯 NumPy/OpenCV 多尺度前景去色溢。"""
    import cv2

    orig_rgb_u8 = np.asarray(image.convert("RGB"), dtype=np.uint8)
    alpha_l = alpha.convert("L")
    if alpha_l.size != image.size:
        raise ValueError(f"alpha 尺寸 {alpha_l.size} 与图像尺寸 {image.size} 不一致。")
    alpha_u8 = np.asarray(alpha_l, dtype=np.uint8)

    rgb = orig_rgb_u8.astype(np.float32) / 255.0
    a = alpha_u8.astype(np.float32) / 255.0

    fg_mask = (a >= 0.92).astype(np.float32)
    bg_mask = (a <= 0.08).astype(np.float32)

    fg_global = (
        rgb[fg_mask > 0.5].mean(axis=0, dtype=np.float32)
        if np.any(fg_mask > 0.5)
        else rgb.mean(axis=(0, 1), dtype=np.float32)
    )
    bg_global = (
        rgb[bg_mask > 0.5].mean(axis=0, dtype=np.float32)
        if np.any(bg_mask > 0.5)
        else rgb.mean(axis=(0, 1), dtype=np.float32)
    )

    k_fine = 2 * max(1, int(fine_radius)) + 1
    k_coarse = 2 * max(1, int(coarse_radius)) + 1

    def _extrapolate(mask_f: np.ndarray, fallback: np.ndarray) -> np.ndarray:
        weighted = rgb * mask_f[..., None]
        num_f = cv2.GaussianBlur(weighted, (k_fine, k_fine), 0, borderType=cv2.BORDER_REFLECT)
        den_f = cv2.GaussianBlur(mask_f, (k_fine, k_fine), 0, borderType=cv2.BORDER_REFLECT)
        est_f = num_f / (den_f[..., None] + 1e-6)

        num_c = cv2.GaussianBlur(weighted, (k_coarse, k_coarse), 0, borderType=cv2.BORDER_REFLECT)
        den_c = cv2.GaussianBlur(mask_f, (k_coarse, k_coarse), 0, borderType=cv2.BORDER_REFLECT)
        est_c = num_c / (den_c[..., None] + 1e-6)

        est = np.where(
            den_f[..., None] >= 1e-3,
            est_f,
            np.where(den_c[..., None] >= 1e-3, est_c, fallback[None, None, :]),
        )
        return np.clip(est, 0.0, 1.0)

    fg_est = _extrapolate(fg_mask, fg_global)
    bg_est = _extrapolate(bg_mask, bg_global)

    band = (a > 0.01) & (a < 0.98)
    out_u8 = orig_rgb_u8.copy()
    if np.any(band):
        a3 = a[..., None]
        denom = a3 * a3 + (1.0 - a3) * (1.0 - a3) + 1e-4
        residual = rgb - (a3 * fg_est + (1.0 - a3) * bg_est)
        fg_clean = np.clip(fg_est + a3 * residual / denom, 0.0, 1.0)
        out_u8[band] = np.clip(np.rint(fg_clean[band] * 255.0), 0, 255).astype(np.uint8)

    rgba = Image.fromarray(out_u8, mode="RGB").convert("RGBA")
    rgba.putalpha(alpha_l)
    return rgba


def extract_subject_rgba(
    image: Image.Image,
    *,
    mask: Image.Image | None = None,
    engine: str = "auto",
    fg_rect: tuple[int, int, int, int] | None = None,
    decontaminate: bool = True,
    onnx_model: str | None = None,
    model_path: Path | str | None = None,
    auto_download: bool = False,
) -> Image.Image:
    """提取主体透明 RGBA，默认启用多尺度去色溢。"""
    if mask is None:
        if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
            alpha = image.getchannel("A")
        else:
            alpha = subject_mask(
                image,
                engine=engine,
                fg_rect=fg_rect,
                onnx_model=onnx_model,
                model_path=model_path,
                auto_download=auto_download,
            )
    else:
        alpha = mask.convert("L")
    if decontaminate:
        return decontaminate_foreground(image, alpha)
    out = image.convert("RGBA")
    out.putalpha(alpha)
    return out


def composite_subject_on_scene(
    subject_rgba: Image.Image,
    scene_bg: Image.Image | str,
    *,
    box: tuple[int, int, int, int] | None = None,
    contact_shadow: bool = True,
    ambient_shadow: bool = True,
    light_wrap: float = 0.16,
    shadow_opacity: float = 0.36,
) -> Image.Image:
    """将抠出主体合成至目标场景：近地接触阴影 + 柔和环境投影 + 边缘光回渗。"""
    import cv2

    subj = subject_rgba.convert("RGBA")
    bbox = subj.getchannel("A").getbbox()
    trimmed = subj.crop(bbox) if bbox is not None else subj

    if isinstance(scene_bg, str):
        raw_bg = scene_bg.strip()
        if raw_bg.startswith("#"):
            bg_color = read_color(raw_bg)
            assert bg_color is not None
            if box is not None:
                cw = max(box[2] + 64, subj.width)
                ch = max(box[3] + 64, subj.height)
            else:
                cw = max(subj.width, int(round(trimmed.width / 0.58)))
                ch = max(subj.height, int(round(trimmed.height / 0.66)))
            bg = Image.new("RGBA", (cw, ch), (*bg_color, 255))
        else:
            bg_path = Path(raw_bg)
            if not bg_path.is_file():
                raise ValueError(f"未找到合成背景文件：{scene_bg}")
            bg = load_image(bg_path).convert("RGBA")
    else:
        bg = scene_bg.convert("RGBA")

    if bbox is None:
        return bg.copy()

    bg_w, bg_h = bg.size
    if box is None:
        bw = max(1, int(round(bg_w * 0.58)))
        bh = max(1, int(round(bg_h * 0.66)))
        bx0 = (bg_w - bw) // 2
        by1 = int(round(bg_h * 0.84))
        by0 = max(0, by1 - bh)
        target_box = (bx0, by0, bx0 + bw, by1)
    else:
        target_box = tuple(int(v) for v in box)

    box_w = max(1, target_box[2] - target_box[0])
    box_h = max(1, target_box[3] - target_box[1])
    scale = min(box_w / max(1, trimmed.width), box_h / max(1, trimmed.height))
    new_w = max(1, int(round(trimmed.width * scale)))
    new_h = max(1, int(round(trimmed.height * scale)))
    resized = trimmed.resize((new_w, new_h), Image.Resampling.LANCZOS)

    paste_x = target_box[0] + (box_w - new_w) // 2
    paste_y = target_box[3] - new_h

    # 采样场景底部环境色并压暗作为阴影色，绝不使用死黑 #000000
    bg_rgb = np.asarray(bg.convert("RGB"), dtype=np.float32)
    sample_y0 = max(0, int(round(bg_h * 0.72)))
    bottom_median = np.median(bg_rgb[sample_y0:, :, :].reshape(-1, 3), axis=0)
    shadow_rgb = tuple(int(v) for v in np.clip(bottom_median * 0.24, 14.0, 72.0))

    canvas = bg.copy()
    subj_alpha = np.asarray(resized.getchannel("A"), dtype=np.uint8)
    s_op = float(np.clip(shadow_opacity, 0.0, 1.0))

    # 检测主体底部接地基线 y_base 与底缘有效支撑宽度 base_w（使用 99.5 分位避开个别离群底缘杂点）
    ys, xs = np.nonzero(subj_alpha >= 128)
    if ys.size > 0:
        local_bottom = int(round(float(np.percentile(ys, 99.5))))
        foot_band = (ys >= max(0, local_bottom - max(2, int(round(new_h * 0.06))))) & (ys <= local_bottom)
        foot_xs = xs[foot_band] if np.any(foot_band) else xs
        foot_x0 = paste_x + int(foot_xs.min())
        foot_x1 = paste_x + int(foot_xs.max())
        y_base = float(paste_y + local_bottom)
    else:
        foot_x0 = paste_x + int(round(new_w * 0.15))
        foot_x1 = paste_x + int(round(new_w * 0.85))
        y_base = float(paste_y + new_h - 1)

    base_w = float(max(12, foot_x1 - foot_x0))
    cx = (foot_x0 + foot_x1) / 2.0
    op_scale = float(np.clip(s_op / 0.36, 0.0, 1.5))

    def _draw_elliptical_shadow(
        center_x: float,
        center_y: float,
        width: float,
        height: float,
        blur_px: float,
        opacity: float,
    ) -> Image.Image:
        mask_img = Image.new("L", (bg_w, bg_h), 0)
        draw = ImageDraw.Draw(mask_img)
        rx = max(3.0, width * 0.5)
        ry = max(2.0, height * 0.5)
        draw.ellipse((center_x - rx, center_y - ry, center_x + rx, center_y + ry), fill=255)
        arr = np.asarray(mask_img, dtype=np.float32) / 255.0
        rad = max(1, int(round(blur_px)))
        k = 2 * rad + 1
        blurred = cv2.GaussianBlur(arr, (k, k), 0)
        alpha_u8 = np.clip(np.rint(blurred * min(0.92, opacity * op_scale) * 255.0), 0, 255).astype(np.uint8)
        layer = Image.new("RGBA", (bg_w, bg_h), (*shadow_rgb, 0))
        layer.putalpha(Image.fromarray(alpha_u8, mode="L"))
        return layer

    # 三层真实商业棚拍台面椭圆物理阴影（柔和无缝贴底，消除硬白缝与生硬黑扁条）
    # 1. 外围环境漫射底影（Ambient Floor Falloff）
    if ambient_shadow and s_op > 0.0:
        amb_layer = _draw_elliptical_shadow(
            center_x=cx + 0.04 * base_w,
            center_y=y_base + 0.014 * base_w,
            width=1.34 * base_w,
            height=max(20.0, 0.125 * base_w),
            blur_px=max(10.0, 0.13 * base_w),
            opacity=0.09,
        )
        canvas = Image.alpha_composite(canvas, amb_layer)

        # 2. 中层柔化台面影（Soft Ground Shadow）
        soft_layer = _draw_elliptical_shadow(
            center_x=cx + 0.02 * base_w,
            center_y=y_base + 0.006 * base_w,
            width=1.10 * base_w,
            height=max(14.0, 0.08 * base_w),
            blur_px=max(8.0, 0.075 * base_w),
            opacity=0.16,
        )
        canvas = Image.alpha_composite(canvas, soft_layer)

    # 3. 核心接触影（Contact AO，轻微内缩贴入瓶底下方消除白缝与漂浮感）
    if contact_shadow and s_op > 0.0:
        contact_layer = _draw_elliptical_shadow(
            center_x=cx,
            center_y=y_base - max(2.0, 0.012 * base_w),
            width=0.92 * base_w,
            height=max(10.0, 0.052 * base_w),
            blur_px=max(6.0, 0.045 * base_w),
            opacity=0.28,
        )
        canvas = Image.alpha_composite(canvas, contact_layer)

    # 3. Edge Light-Wrap（边缘环境光回渗；底部 10% 接地缘衰减为 0，杜绝瓶底与接触影之间出现白亮缝）
    placed = resized
    lw = float(max(0.0, light_wrap))
    if lw > 0.0:
        x0 = max(0, paste_x)
        y0 = max(0, paste_y)
        x1 = min(bg_w, paste_x + new_w)
        y1 = min(bg_h, paste_y + new_h)
        if x1 > x0 and y1 > y0:
            sx0, sy0 = x0 - paste_x, y0 - paste_y
            sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
            bg_patch = np.asarray(canvas.crop((x0, y0, x1, y1)).convert("RGB"), dtype=np.float32)
            r_glow = max(3, int(round(min(new_w, new_h) * 0.04)))
            k_glow = 2 * r_glow + 1
            bg_glow = cv2.GaussianBlur(bg_patch, (k_glow, k_glow), 0, borderType=cv2.BORDER_REFLECT)

            subj_arr = np.asarray(resized, dtype=np.float32).copy()
            sub_a = subj_arr[sy0:sy1, sx0:sx1, 3]
            fg_bin = (sub_a >= 128.0).astype(np.uint8) * 255
            k_erode = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
            eroded = cv2.erode(fg_bin, k_erode, iterations=1)
            ring = ((fg_bin > 0) & (eroded == 0)).astype(np.float32)
            ring_soft = cv2.GaussianBlur(ring, (5, 5), 0)
            patch_h = sy1 - sy0
            row_idx = np.arange(sy0, sy1, dtype=np.float32)
            foot_fade_start = max(0.0, float(new_h) * 0.88)
            foot_fade_span = max(1.0, float(new_h) * 0.08)
            vertical_keep = np.clip((foot_fade_start + foot_fade_span - row_idx) / foot_fade_span, 0.0, 1.0)
            ring_soft = ring_soft * vertical_keep[:, None] if patch_h > 0 else ring_soft
            w_wrap = np.clip(ring_soft * lw, 0.0, 0.5)[..., None]
            subj_arr[sy0:sy1, sx0:sx1, :3] = (
                subj_arr[sy0:sy1, sx0:sx1, :3] * (1.0 - w_wrap) + bg_glow * w_wrap
            )
            placed = Image.fromarray(np.clip(np.rint(subj_arr), 0, 255).astype(np.uint8), mode="RGBA")

    fg_layer = Image.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
    fg_layer.paste(placed, (paste_x, paste_y))
    return Image.alpha_composite(canvas, fg_layer)


def _load_harmonize_font(size: int):
    """加载中文字体用于光影融合对比图标题条，缺失时回退默认字体。"""
    from PIL import ImageFont
    from _common import find_system_font

    font_path = find_system_font(cjk=True) or find_system_font(cjk=False)
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size=size)
        except Exception:
            pass
    return ImageFont.load_default()


def harmonize_composite(
    foreground_path: str | Path,
    background_path: str | Path,
    out_path: str | Path,
    *,
    strength: float = 0.55,
    rim_light: float = 0.35,
    scale: float = 0.62,
    anchor_y: float = 0.88,
    add_shadow: bool = True,
    comparison_out: str | Path | None = None,
    psd_out: str | Path | None = None,
) -> dict[str, Any]:
    """Reinhard 2001 CIE Lab 光影色彩融合 + 边缘环境光包裹 + 物理接触阴影合成引擎。"""
    import cv2

    fg_p = Path(foreground_path)
    bg_p = Path(background_path)
    if not fg_p.is_file():
        raise FileNotFoundError(f"找不到前景图文件：{fg_p}")
    if not bg_p.is_file():
        raise FileNotFoundError(f"找不到背景图文件：{bg_p}")

    # 1. 读取前景（带 Alpha 直接保留，否则自动调用本模块抠图逻辑）
    with Image.open(fg_p) as raw_fg:
        raw_fg.load()
        has_real_alpha = False
        if "A" in raw_fg.getbands():
            a_min, a_max = raw_fg.getchannel("A").getextrema()
            has_real_alpha = (a_min < 250) and (a_max > 0)
        if has_real_alpha:
            subj_rgba = raw_fg.convert("RGBA")
        else:
            try:
                subj_rgba = extract_subject_rgba(raw_fg.convert("RGB"), engine="auto", decontaminate=True)
                if subj_rgba.getchannel("A").getbbox() is None:
                    subj_rgba = raw_fg.convert("RGBA")
            except Exception:
                subj_rgba = raw_fg.convert("RGBA")

    with Image.open(bg_p) as raw_bg:
        bg_rgba = raw_bg.convert("RGBA")
    bg_w, bg_h = bg_rgba.size

    bbox = subj_rgba.getchannel("A").getbbox()
    trimmed = subj_rgba.crop(bbox) if bbox is not None else subj_rgba

    s_scale = float(np.clip(scale, 0.1, 0.98))
    max_w = max(1, int(round(bg_w * s_scale)))
    max_h = max(1, int(round(bg_h * s_scale)))
    ratio = min(max_w / max(1, trimmed.width), max_h / max(1, trimmed.height))
    new_w = max(1, int(round(trimmed.width * ratio)))
    new_h = max(1, int(round(trimmed.height * ratio)))
    resized_fg = trimmed.resize((new_w, new_h), Image.Resampling.LANCZOS)

    paste_x = (bg_w - new_w) // 2
    paste_y = int(round(bg_h * float(np.clip(anchor_y, 0.2, 1.0)))) - new_h
    paste_y = max(0, min(max(0, bg_h - new_h), paste_y))

    # 2. 构造未融合的直接贴图基准（用于前后定量对比与双联对比图）
    naive_fg_layer = Image.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
    naive_fg_layer.paste(resized_fg, (paste_x, paste_y))
    naive_composite = Image.alpha_composite(bg_rgba, naive_fg_layer).convert("RGB")

    # 3. 提取核心前景统计区（Alpha >= 200 并形态学腐蚀避免半透明边缘串色）
    fg_arr = np.asarray(resized_fg, dtype=np.float32)
    fg_rgb_01 = np.clip(fg_arr[..., :3] / 255.0, 0.0, 1.0)
    fg_alpha_u8 = np.clip(np.rint(fg_arr[..., 3]), 0, 255).astype(np.uint8)

    core_bin = (fg_alpha_u8 >= 200).astype(np.uint8) * 255
    erode_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    eroded_core = cv2.erode(core_bin, erode_k, iterations=1)
    core_mask = eroded_core > 0 if np.count_nonzero(eroded_core) >= 16 else (core_bin > 0)
    if not np.any(core_mask):
        core_mask = fg_alpha_u8 > 0
    if not np.any(core_mask):
        core_mask = np.ones((new_h, new_w), dtype=bool)

    # 4. 在背景目标放置局部包围盒采样环境光 CIE Lab 统计量
    pad_x = max(8, int(round(new_w * 0.25)))
    pad_y = max(8, int(round(new_h * 0.25)))
    bx0 = max(0, paste_x - pad_x)
    by0 = max(0, paste_y - pad_y)
    bx1 = min(bg_w, paste_x + new_w + pad_x)
    by1 = min(bg_h, paste_y + new_h + pad_y)
    bg_rgb_full = np.asarray(bg_rgba.convert("RGB"), dtype=np.float32)
    bg_roi_01 = np.clip(bg_rgb_full[by0:by1, bx0:bx1] / 255.0, 0.0, 1.0)

    fg_lab = cv2.cvtColor(fg_rgb_01, cv2.COLOR_RGB2LAB)
    bg_roi_lab = cv2.cvtColor(bg_roi_01, cv2.COLOR_RGB2LAB)

    fg_core_lab = fg_lab[core_mask]
    mu_fg_before = np.mean(fg_core_lab, axis=0)
    sigma_fg_before = np.std(fg_core_lab, axis=0)

    bg_flat_lab = bg_roi_lab.reshape(-1, 3)
    mu_bg = np.mean(bg_flat_lab, axis=0)
    sigma_bg = np.std(bg_flat_lab, axis=0)

    # 定量计算融合前主体-背景色温均值距（CIE Lab a/b 色度平面欧氏距离）
    lab_color_gap_before = float(np.linalg.norm(mu_fg_before[1:] - mu_bg[1:]))

    # 5. Reinhard 2001 CIE Lab 感知色彩迁移（含互补色固有釉色保护与受光面渐变加权，防止洗灰）
    s = float(np.clip(strength, 0.0, 1.0))
    harm_lab = fg_lab.copy()
    if s > 0.0:
        # 若前景与背景处于互补对立色温区（如冷蓝入强暖橙），限制色度线性抵消上限以保留主体固有釉色
        fg_ab = mu_fg_before[1:]
        bg_ab = mu_bg[1:]
        dot_ab = float(np.dot(fg_ab, bg_ab))
        fg_chroma = float(np.linalg.norm(fg_ab))
        bg_chroma = float(np.linalg.norm(bg_ab))
        is_opposing = (dot_ab < 0.0) and (fg_chroma > 12.0) and (bg_chroma > 12.0)
        # 亮面/高光多吸收暖环境光，暗部略保留冷调固有色形成高级冷暖层次
        l_norm = np.clip(fg_lab[..., 0] / 100.0, 0.0, 1.0)
        lit_weight = (0.72 + 0.42 * l_norm) if is_opposing else np.ones_like(l_norm)
        chroma_eff = np.clip(s * (0.70 if is_opposing else 1.0) * lit_weight, 0.0, 0.92)
        for ch in (1, 2):
            std_ratio = float(np.clip(sigma_bg[ch] / max(float(sigma_fg_before[ch]), 1e-3), 0.78, 1.35))
            blended_ratio = 1.0 + (s * 0.65) * (std_ratio - 1.0)
            shift_val = chroma_eff * float(mu_bg[ch] - mu_fg_before[ch])
            harm_lab[..., ch] = np.clip(
                (fg_lab[..., ch] - mu_fg_before[ch]) * blended_ratio + mu_fg_before[ch] + shift_val,
                -127.0,
                127.0,
            )
        # L 明度通道保护立体高光反差并温和对齐环境明度
        l_ratio = float(np.clip(sigma_bg[0] / max(float(sigma_fg_before[0]), 1e-3), 0.92, 1.20))
        l_scale = 1.0 + 0.30 * s * (l_ratio - 1.0)
        l_shift = float(np.clip((mu_bg[0] - mu_fg_before[0]) * 0.38 * s, -14.0, 14.0))
        harm_lab[..., 0] = np.clip(
            (fg_lab[..., 0] - mu_fg_before[0]) * l_scale + mu_fg_before[0] + l_shift,
            0.0,
            100.0,
        )

    harm_rgb_01 = np.clip(cv2.cvtColor(harm_lab, cv2.COLOR_LAB2RGB), 0.0, 1.0)
    harm_rgb_255 = harm_rgb_01 * 255.0

    # 6. 边缘环境光包裹（Light Wrap / Rim Light，3–8px 柔化内边缘带）
    rl = float(np.clip(rim_light, 0.0, 1.0))
    if rl > 0.0:
        x0 = max(0, paste_x)
        y0 = max(0, paste_y)
        x1 = min(bg_w, paste_x + new_w)
        y1 = min(bg_h, paste_y + new_h)
        if x1 > x0 and y1 > y0:
            sx0, sy0 = x0 - paste_x, y0 - paste_y
            sx1, sy1 = sx0 + (x1 - x0), sy0 + (y1 - y0)
            bg_patch = bg_rgb_full[y0:y1, x0:x1]
            r_glow = max(3, min(15, int(round(min(new_w, new_h) * 0.035))))
            k_glow = 2 * r_glow + 1
            bg_glow = cv2.GaussianBlur(bg_patch, (k_glow, k_glow), 0, borderType=cv2.BORDER_REFLECT)

            ring_px = max(3, min(8, int(round(min(new_w, new_h) * 0.025))))
            fg_bin = (fg_alpha_u8[sy0:sy1, sx0:sx1] >= 128).astype(np.uint8) * 255
            k_ring = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * ring_px + 1, 2 * ring_px + 1))
            eroded_ring = cv2.erode(fg_bin, k_ring, iterations=1)
            rim_band = ((fg_bin > 0) & (eroded_ring == 0)).astype(np.float32)
            rim_soft = cv2.GaussianBlur(rim_band, (5, 5), 0)

            # 底部接地缘平滑衰减，防止接触影处泛白
            row_idx = np.arange(sy0, sy1, dtype=np.float32)
            fade_start = max(0.0, float(new_h) * 0.88)
            fade_span = max(1.0, float(new_h) * 0.08)
            v_keep = np.clip((fade_start + fade_span - row_idx) / fade_span, 0.0, 1.0)
            rim_soft = rim_soft * v_keep[:, None]
            w_rim = np.clip(rim_soft * rl * 0.55, 0.0, 0.52)[..., None]

            harm_rgb_255[sy0:sy1, sx0:sx1] = (
                harm_rgb_255[sy0:sy1, sx0:sx1] * (1.0 - w_rim) + bg_glow * w_rim
            )

    # 定量复测融合后主体-背景色温均值距
    harm_after_lab = cv2.cvtColor(np.clip(harm_rgb_255 / 255.0, 0.0, 1.0).astype(np.float32), cv2.COLOR_RGB2LAB)
    mu_fg_after = np.mean(harm_after_lab[core_mask], axis=0)
    lab_color_gap_after = float(np.linalg.norm(mu_fg_after[1:] - mu_bg[1:]))
    drop_pct = (
        ((lab_color_gap_before - lab_color_gap_after) / lab_color_gap_before) * 100.0
        if lab_color_gap_before > 1e-6
        else 0.0
    )

    # 拼回精确原始 Alpha 通道
    harm_rgba_arr = np.dstack([np.clip(np.rint(harm_rgb_255), 0, 255).astype(np.uint8), fg_alpha_u8])
    harm_fg_rgba = Image.fromarray(harm_rgba_arr, mode="RGBA")

    # 7. 物理接触影与方向投射阴影
    shadow_layer = Image.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
    canvas = bg_rgba.copy()
    if add_shadow:
        sample_y0 = max(0, int(round(bg_h * 0.72)))
        bottom_median = np.median(bg_rgb_full[sample_y0:, :, :].reshape(-1, 3), axis=0)
        shadow_rgb = tuple(int(v) for v in np.clip(bottom_median * 0.24, 14.0, 72.0))

        ys, xs = np.nonzero(fg_alpha_u8 >= 128)
        if ys.size > 0:
            local_bottom = int(round(float(np.percentile(ys, 99.5))))
            foot_band = (ys >= max(0, local_bottom - max(2, int(round(new_h * 0.06))))) & (ys <= local_bottom)
            foot_xs = xs[foot_band] if np.any(foot_band) else xs
            foot_x0 = paste_x + int(foot_xs.min())
            foot_x1 = paste_x + int(foot_xs.max())
            y_base = float(paste_y + local_bottom)
        else:
            foot_x0 = paste_x + int(round(new_w * 0.15))
            foot_x1 = paste_x + int(round(new_w * 0.85))
            y_base = float(paste_y + new_h - 1)
        base_w = float(max(12, foot_x1 - foot_x0))
        cx = (foot_x0 + foot_x1) * 0.5

        def _make_shadow(center_x: float, center_y: float, w_px: float, h_px: float, blur_px: float, op: float) -> Image.Image:
            m = Image.new("L", (bg_w, bg_h), 0)
            d = ImageDraw.Draw(m)
            rx = max(3.0, w_px * 0.5)
            ry = max(2.0, h_px * 0.5)
            d.ellipse((center_x - rx, center_y - ry, center_x + rx, center_y + ry), fill=255)
            arr_m = np.asarray(m, dtype=np.float32) / 255.0
            rad = max(1, int(round(blur_px)))
            blurred = cv2.GaussianBlur(arr_m, (2 * rad + 1, 2 * rad + 1), 0)
            a_u8 = np.clip(np.rint(blurred * op * 255.0), 0, 255).astype(np.uint8)
            lyr = Image.new("RGBA", (bg_w, bg_h), (*shadow_rgb, 0))
            lyr.putalpha(Image.fromarray(a_u8, mode="L"))
            return lyr

        # 叠加与左前上方主光一致的右后方斜向投射投影 + 底座紧致接触影
        dir_far_sh = _make_shadow(cx + 0.46 * base_w, y_base - 0.02 * base_w, 1.65 * base_w, max(18.0, 0.24 * base_w), max(14.0, 0.16 * base_w), 0.20)
        cast_sh = _make_shadow(cx + 0.24 * base_w, y_base + 0.012 * base_w, 1.38 * base_w, max(14.0, 0.14 * base_w), max(9.0, 0.10 * base_w), 0.26)
        contact_sh = _make_shadow(cx + 0.02 * base_w, y_base - max(1.0, 0.008 * base_w), 0.96 * base_w, max(7.0, 0.055 * base_w), max(4.0, 0.04 * base_w), 0.42)
        shadow_layer = Image.alpha_composite(shadow_layer, dir_far_sh)
        shadow_layer = Image.alpha_composite(shadow_layer, cast_sh)
        shadow_layer = Image.alpha_composite(shadow_layer, contact_sh)
        canvas = Image.alpha_composite(canvas, shadow_layer)

    fg_placed_layer = Image.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
    fg_placed_layer.paste(harm_fg_rgba, (paste_x, paste_y))
    final_rgba = Image.alpha_composite(canvas, fg_placed_layer)
    final_rgb = final_rgba.convert("RGB")
    saved_out = _save_image_artifact(final_rgb, out_path)

    # 8. 可选：左右双联高清对比图（自动测宽降字号，严防右边界文字截断）
    saved_cmp: Path | None = None
    if comparison_out is not None:
        header_h = max(56, min(96, int(round(bg_h * 0.11))))
        gap_px = max(6, int(round(bg_w * 0.012)))
        cmp_w = bg_w * 2 + gap_px
        cmp_h = bg_h + header_h
        cmp_img = Image.new("RGB", (cmp_w, cmp_h), (24, 24, 27))
        cmp_img.paste(naive_composite, (0, header_h))
        cmp_img.paste(final_rgb, (bg_w + gap_px, header_h))
        draw = ImageDraw.Draw(cmp_img)
        left_title = "直接贴图（色温割裂）"
        right_title = (
            f"Reinhard Lab 光影融合（s={s:.2f}, rim={rl:.2f}）· "
            f"Lab ΔE {lab_color_gap_before:.1f} → {lab_color_gap_after:.1f}（-{drop_pct:.0f}%）"
        )
        font_sz = max(14, min(24, int(round(header_h * 0.34))))
        max_panel_text_w = max(200, bg_w - 40)
        font = _load_harmonize_font(font_sz)
        while font_sz > 12 and draw.textlength(right_title, font=font) > max_panel_text_w:
            font_sz -= 1
            font = _load_harmonize_font(font_sz)
        ty = max(8, (header_h - font_sz) // 2)
        draw.text((20, ty), left_title, fill=(236, 234, 228), font=font)
        draw.text((bg_w + gap_px + 20, ty), right_title, fill=(244, 232, 200), font=font)
        saved_cmp = _save_image_artifact(cmp_img, comparison_out)

    # 9. 可选：多图层 PSD（背景 + 物理阴影 + 融合前景）
    saved_psd: Path | None = None
    if psd_out is not None:
        PSDImage, _PixelLayer, add_pixel_layer, encode_psd = _require_psd_deps()
        psd = PSDImage.new(mode="RGB", size=(bg_w, bg_h))
        add_pixel_layer(psd, bg_rgba, "背景", origin=(0, 0), visible=True, trim=False)
        if add_shadow:
            add_pixel_layer(psd, shadow_layer, "物理阴影", origin=(0, 0), visible=True, trim=True)
        add_pixel_layer(psd, harm_fg_rgba, "融合前景", origin=(paste_x, paste_y), visible=True, trim=True)
        psd_bytes = encode_psd(psd, merged_preview=final_rgb)
        psd_dest = Path(psd_out)
        psd_dest.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(psd_dest, psd_bytes)
        saved_psd = psd_dest.resolve()

    return {
        "ok": True,
        "out_path": str(saved_out.resolve()),
        "size": [bg_w, bg_h],
        "strength": round(s, 4),
        "rim_light": round(rl, 4),
        "scale": round(s_scale, 4),
        "anchor_y": round(float(anchor_y), 4),
        "add_shadow": bool(add_shadow),
        "lab_color_gap_before": round(lab_color_gap_before, 4),
        "lab_color_gap_after": round(lab_color_gap_after, 4),
        "lab_gap_reduction_pct": round(drop_pct, 2),
        "comparison_out": str(saved_cmp.resolve()) if saved_cmp is not None else None,
        "psd_out": str(saved_psd) if saved_psd is not None else None,
    }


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

    sel_mask = selection > 0
    sel_area = int(sel_mask.sum())
    if sel_area >= 1600:
        # 对大面积平滑渐变/棚拍背景，用外环带采样拟合二维二次光照曲面，彻底消除 TELEA 中轴过冲白斑与 X 折痕
        k_outer = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (41, 41))
        k_inner = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
        ring_mask = (cv2.dilate(selection, k_outer) > 0) & (cv2.dilate(selection, k_inner) == 0)
        if int(ring_mask.sum()) < 60:
            ring_mask = ~sel_mask
        ring_pixels = rgb[ring_mask].astype(np.float32)
        if ring_pixels.shape[0] >= 60 and float(ring_pixels.std(axis=0).mean()) < 28.0:
            hh, ww = rgb.shape[:2]
            ry, rx = np.nonzero(ring_mask)
            # 对极大环带等步长下采样至 ~4000 点，保持亚毫秒级求解
            step_n = max(1, ry.size // 4000)
            sy = (ry[::step_n].astype(np.float64) - hh * 0.5) / max(hh * 0.5, 1.0)
            sx = (rx[::step_n].astype(np.float64) - ww * 0.5) / max(ww * 0.5, 1.0)
            design = np.column_stack([np.ones_like(sx), sx, sy, sx * sx, sx * sy, sy * sy])
            target = rgb[ry[::step_n], rx[::step_n]].astype(np.float64)
            coeffs, *_ = np.linalg.lstsq(design, target, rcond=None)

            fy, fx = np.nonzero(sel_mask)
            fn_y = (fy.astype(np.float64) - hh * 0.5) / max(hh * 0.5, 1.0)
            fn_x = (fx.astype(np.float64) - ww * 0.5) / max(ww * 0.5, 1.0)
            f_design = np.column_stack([np.ones_like(fn_x), fn_x, fn_y, fn_x * fn_x, fn_x * fn_y, fn_y * fn_y])
            pred = f_design @ coeffs

            lo_bound = np.percentile(ring_pixels, 1, axis=0) - 2.0
            hi_bound = np.percentile(ring_pixels, 99, axis=0) + 2.0
            pred = np.clip(pred, np.maximum(0.0, lo_bound), np.minimum(255.0, hi_bound))

            filled = rgb.astype(np.float32).copy()
            filled[fy, fx] = pred.astype(np.float32)
            # 沿掩码外缘做 4px 平滑羽化过渡，消除任何接缝感
            soft = cv2.GaussianBlur(selection.astype(np.float32) / 255.0, (9, 9), 0)[..., None]
            blended = np.where(sel_mask[..., None], filled, filled * soft + rgb.astype(np.float32) * (1.0 - soft))
            return np.clip(np.rint(blended), 0, 255).astype(np.uint8)[crop]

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
    PSDImage, _PixelLayer, _add_pixel_layer, _encode_psd = _require_psd_deps()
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


def _load_image_input(image_or_path: Image.Image | Path | str) -> Image.Image:
    """统一读取 PIL.Image 或本地图片路径（路径走 load_image 保留 EXIF 定向与 ICC 转换）。"""
    if isinstance(image_or_path, Image.Image):
        return image_or_path.copy()
    if isinstance(image_or_path, (str, Path)):
        return load_image(Path(image_or_path))
    raise TypeError("输入须为 PIL.Image.Image、Path 或图片路径字符串。")


def _save_image_artifact(image: Image.Image, out_path: Path | str) -> Path:
    """按目标后缀原子落盘 PNG/JPG/WEBP 图像并返回规范化路径。"""
    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    suffix = dest.suffix.lower()
    buf = BytesIO()
    if suffix in {".jpg", ".jpeg"}:
        image.convert("RGB").save(buf, format="JPEG", quality=94)
    elif suffix == ".webp":
        image.save(buf, format="WEBP", quality=92)
    else:
        image.save(buf, format="PNG")
    write_artifact(dest, buf.getvalue())
    return dest.resolve()


def _integral_rect_sum(integral: np.ndarray, x0: int, y0: int, x1: int, y1: int) -> float:
    """基于 cv2.integral 积分图以 O(1) 计算半开区间 [x0, x1) × [y0, y1) 像素和。"""
    return float(
        integral[y1, x1] - integral[y0, x1] - integral[y1, x0] + integral[y0, x0]
    )


def smart_crop(
    image_or_path: Image.Image | Path | str,
    target_w: int,
    target_h: int,
    *,
    out_path: Path | str | None = None,
    rule_of_thirds: bool = True,
    skin_boost: bool = True,
    min_scale: float = 0.65,
) -> dict[str, Any]:
    """内容感知显著性智能构图裁切（对标 smartcrop.js，纯 NumPy + OpenCV + Pillow）。"""
    import cv2

    tw = int(target_w)
    th = int(target_h)
    if tw <= 0 or th <= 0:
        raise ValueError("target_w 与 target_h 须为正整数。")
    ms = float(min_scale)
    if not (0.2 <= ms <= 1.0):
        raise ValueError("min_scale 须在 0.2 至 1.0 之间。")

    src = _load_image_input(image_or_path)
    orig_w, orig_h = src.size
    if orig_w < 2 or orig_h < 2:
        raise ValueError("输入图像尺寸过小，无法执行智能裁切。")

    # 将图像按长边 <= 320px 缩放计算综合显著性热力图
    work_scale = min(1.0, 320.0 / float(max(orig_w, orig_h)))
    sw = max(8, int(round(orig_w * work_scale)))
    sh = max(8, int(round(orig_h * work_scale)))
    work_rgb = np.asarray(
        src.convert("RGB").resize((sw, sh), Image.Resampling.BILINEAR),
        dtype=np.uint8,
    )

    # 1. CIE Lab 特征：L 通道边缘密度、色度饱和度、四边背景 ΔE 显著度
    lab = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    l_ch = lab[..., 0]
    a_ch = lab[..., 1] - 128.0
    b_ch = lab[..., 2] - 128.0

    gx = cv2.Sobel(l_ch, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(l_ch, cv2.CV_32F, 0, 1, ksize=3)
    grad = cv2.GaussianBlur(np.hypot(gx, gy), (5, 5), 0)
    grad_p99 = float(np.percentile(grad, 99))
    detail_map = np.clip(grad / max(grad_p99, 1e-5), 0.0, 1.0) if grad_p99 > 1e-4 else np.zeros_like(grad)

    chroma = np.hypot(a_ch, b_ch)

    by = max(2, min(sh // 4, int(round(sh * 0.05))))
    bx = max(2, min(sw // 4, int(round(sw * 0.05))))
    border_parts = [
        lab[:by, :].reshape(-1, 3),
        lab[sh - by :, :].reshape(-1, 3),
        lab[by : sh - by, :bx].reshape(-1, 3),
        lab[by : sh - by, sw - bx :].reshape(-1, 3),
    ]
    border_pixels = np.concatenate([p for p in border_parts if p.size > 0], axis=0)
    border_lab = np.median(border_pixels, axis=0)
    border_chroma = float(np.hypot(border_lab[1] - 128.0, border_lab[2] - 128.0))

    # 逐行左右边缘中位 Lab：使整行贯穿的墙面/桌面交界带自然归零，高亮瓶身、木盖与细暗藤条
    row_border = np.concatenate([lab[:, :bx, :], lab[:, sw - bx :, :]], axis=1)
    row_bg_lab = np.median(row_border, axis=1)
    row_bg_chroma = np.hypot(row_bg_lab[:, 1] - 128.0, row_bg_lab[:, 2] - 128.0)
    eff_bg_chroma = 0.60 * row_bg_chroma[:, None] + 0.40 * border_chroma

    rel_chroma = np.maximum(0.0, chroma - eff_bg_chroma)
    chroma_p99 = float(np.percentile(rel_chroma, 99))
    sat_map = np.clip(rel_chroma / max(chroma_p99, 18.0), 0.0, 1.0) if chroma_p99 > 1e-3 else np.zeros_like(chroma)

    delta_e_row = np.linalg.norm(lab - row_bg_lab[:, None, :], axis=-1)
    delta_e_global = np.linalg.norm(lab - border_lab[None, None, :], axis=-1)
    delta_e = 0.60 * delta_e_row + 0.40 * delta_e_global
    de_p98 = float(np.percentile(delta_e, 98))
    bg_diff_map = np.clip(delta_e / max(de_p98, 15.0), 0.0, 1.0) if de_p98 > 1e-3 else np.zeros_like(delta_e)

    # 综合显著性热力图（背景 ΔE 主导，保证浅/黑/低饱和单色产品在干净桌面上亦不丢失）
    saliency = 0.28 * detail_map + 0.18 * sat_map + 0.54 * bg_diff_map

    # 可选 YCrCb 柔和肤色亲和权重（低权重 0.20，并排除高明度低饱和暖白纸底误触发）
    if skin_boost:
        ycrcb = cv2.cvtColor(work_rgb, cv2.COLOR_RGB2YCrCb).astype(np.float32)
        y_val, cr_val, cb_val = ycrcb[..., 0], ycrcb[..., 1], ycrcb[..., 2]
        skin_gate = (
            np.clip((y_val - 35.0) / 40.0, 0.0, 1.0)
            * np.clip((235.0 - y_val) / 20.0, 0.0, 1.0)
            * np.clip((chroma - 8.0) / 10.0, 0.0, 1.0)
        )
        skin_aff = (
            np.exp(-0.5 * (((cr_val - 153.0) / 14.0) ** 2 + ((cb_val - 102.0) / 14.0) ** 2))
            * skin_gate
        )
        saliency = saliency + 0.20 * skin_aff

    # 扣除均匀底色本底噪声，避免纯色/暖纸背景在面积积分中稀释主体覆盖率
    bg_floor = min(0.15, float(np.percentile(saliency, 25)))
    saliency = np.maximum(0.0, saliency - bg_floor)

    sal_max = float(saliency.max())
    if sal_max > 1e-6:
        saliency = np.clip(saliency / sal_max, 0.0, 1.0).astype(np.float32)
    else:
        saliency = np.ones((sh, sw), dtype=np.float32)

    # 在显著性图上定位主体紧凑前景外接框 subject_bbox（适度闭运算将细暗藤条并入主体框）
    subject_bbox: tuple[int, int, int, int] | None = None
    sal_mask = (saliency > 0.20).astype(np.uint8) * 255
    if sal_mask.max() > 0:
        close_k_sz = max(5, min(15, int(round(min(sw, sh) * 0.05)) | 1))
        close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (close_k_sz, close_k_sz))
        sal_closed = cv2.morphologyEx(sal_mask, cv2.MORPH_CLOSE, close_k, iterations=2)
        n_cc, _, cc_stats, _ = cv2.connectedComponentsWithStats(sal_closed, connectivity=8)
        if n_cc > 1:
            cc_areas = cc_stats[1:, cv2.CC_STAT_AREA]
            max_cc_area = int(cc_areas.max())
            keep_ids = [
                cid + 1
                for cid, area in enumerate(cc_areas)
                if int(area) >= max(8, int(max_cc_area * 0.05))
            ]
            if keep_ids:
                sx0 = min(int(cc_stats[cid, cv2.CC_STAT_LEFT]) for cid in keep_ids)
                sy0 = min(int(cc_stats[cid, cv2.CC_STAT_TOP]) for cid in keep_ids)
                sx1 = max(int(cc_stats[cid, cv2.CC_STAT_LEFT]) + int(cc_stats[cid, cv2.CC_STAT_WIDTH]) for cid in keep_ids)
                sy1 = max(int(cc_stats[cid, cv2.CC_STAT_TOP]) + int(cc_stats[cid, cv2.CC_STAT_HEIGHT]) for cid in keep_ids)
                subject_bbox = (sx0, sy0, sx1, sy1)

    total_sal = float(saliency.sum())
    sal_ii = cv2.integral(saliency)

    target_ar = float(tw) / float(th)
    if float(sw) / float(sh) >= target_ar:
        max_ch = float(sh)
        max_cw = max_ch * target_ar
    else:
        max_cw = float(sw)
        max_ch = max_cw / target_ar

    scales = [s for s in (1.0, 0.90, 0.80, 0.72) if s >= ms - 1e-9]
    if not scales or all(abs(s - ms) > 1e-6 for s in scales):
        scales.append(ms)
    scales = sorted({min(1.0, max(ms, s)) for s in scales}, reverse=True)

    best_score = -1e9
    best_cov = 0.0
    best_box_s = (0, 0, max(2, min(sw, int(round(max_cw)))), max(2, min(sh, int(round(max_ch)))))

    for sc in scales:
        cw = max(2, min(sw, int(round(max_cw * sc))))
        ch = max(2, min(sh, int(round(max_ch * sc))))
        max_x = sw - cw
        max_y = sh - ch
        step_x = max(1, max_x // 24) if max_x > 0 else 1
        step_y = max(1, max_y // 24) if max_y > 0 else 1
        xs = sorted(set(range(0, max_x + 1, step_x)) | {max_x})
        ys = sorted(set(range(0, max_y + 1, step_y)) | {max_y})

        # 最外圈 5% 防截断安全边距与顶部加强留白检测带
        mx = max(1, int(round(cw * 0.05)))
        my = max(1, int(round(ch * 0.05)))
        top_band = max(my, int(round(ch * 0.06)))
        has_inner = (cw > 2 * mx) and (ch > 2 * my)
        cx0_off = int(round(cw * 0.20))
        cy0_off = int(round(ch * 0.20))
        cx1_off = max(cx0_off + 1, int(round(cw * 0.80)))
        cy1_off = max(cy0_off + 1, int(round(ch * 0.80)))

        # 三分线交点局部感知窗口偏移
        tp_rx = max(1, int(round(cw * 0.11)))
        tp_ry = max(1, int(round(ch * 0.11)))
        thirds_offsets = (
            (int(round(cw / 3.0)), int(round(ch / 3.0))),
            (int(round(2.0 * cw / 3.0)), int(round(ch / 3.0))),
            (int(round(cw / 3.0)), int(round(2.0 * ch / 3.0))),
            (int(round(2.0 * cw / 3.0)), int(round(2.0 * ch / 3.0))),
        )

        for y in ys:
            y2 = y + ch
            for x in xs:
                x2 = x + cw
                inside_sum = _integral_rect_sum(sal_ii, x, y, x2, y2)
                cov = inside_sum / max(total_sal, 1e-6)

                if has_inner:
                    inner_sum = _integral_rect_sum(sal_ii, x + mx, y + my, x2 - mx, y2 - my)
                    ring_sum = max(0.0, inside_sum - inner_sum)
                else:
                    ring_sum = 0.0

                top_sum = _integral_rect_sum(sal_ii, x, y, x2, min(y2, y + top_band))
                center_sum = _integral_rect_sum(sal_ii, x + cx0_off, y + cy0_off, x + cx1_off, y + cy1_off)
                center_ratio = center_sum / max(total_sal, 1e-6)

                thirds_bonus = 0.0
                if rule_of_thirds:
                    tp_best = 0.0
                    for tx, ty in thirds_offsets:
                        px0 = max(x, x + tx - tp_rx)
                        py0 = max(y, y + ty - tp_ry)
                        px1 = min(x2, x + tx + tp_rx)
                        py1 = min(y2, y + ty + tp_ry)
                        if px1 > px0 and py1 > py0:
                            val = _integral_rect_sum(sal_ii, px0, py0, px1, py1)
                            if val > tp_best:
                                tp_best = val
                    thirds_bonus = 0.12 * (tp_best / max(total_sal, 1e-6))

                # 边缘防截断惩罚：顶部边缘施加 2.5 倍强惩罚，并对切入 subject_bbox 上/左/右沿明确扣分
                ring_global = ring_sum / max(total_sal, 1e-6)
                ring_local = ring_sum / max(inside_sum, 1e-6)
                top_global = top_sum / max(total_sal, 1e-6)
                top_local = top_sum / max(inside_sum, 1e-6)

                bbox_penalty = 0.0
                if subject_bbox is not None:
                    sx0, sy0, sx1, sy1 = subject_bbox
                    sub_w = max(1.0, float(sx1 - sx0))
                    sub_h = max(1.0, float(sy1 - sy0))
                    if y > sy0:
                        bbox_penalty += 0.45 + 1.40 * ((y - sy0) / sub_h)
                    elif sy0 >= 2:
                        # 优先保留主体顶端 >= 9% 呼吸留白（宁裁底部空桌面，绝不顶边压头/切藤条）
                        headroom = float(sy0 - y) / max(1.0, float(ch))
                        if headroom < 0.09:
                            bbox_penalty += 0.38 * (0.09 - headroom) / 0.09
                    if x > sx0:
                        bbox_penalty += 0.25 + 0.70 * ((x - sx0) / sub_w)
                    if x2 < sx1:
                        bbox_penalty += 0.25 + 0.70 * ((sx1 - x2) / sub_w)
                    if not rule_of_thirds:
                        # 居中画廊模式：强约束主体包围盒水平中心对齐裁切框中轴（|偏移| <= 2%）
                        sub_cx = 0.5 * (sx0 + sx1)
                        crop_cx = x + 0.5 * cw
                        bbox_penalty += 0.65 * (abs(crop_cx - sub_cx) / max(1.0, float(cw)))
                        # 顶部留白不足 8% 时优先选满高度 y=0 保留全部原图顶部呼吸空间
                        if y > 0 and (float(sy0 - y) / max(1.0, float(ch))) < 0.08:
                            bbox_penalty += 0.20 * (float(y) / max(1.0, float(sh)))

                score = (
                    1.00 * cov
                    + 0.25 * center_ratio
                    + thirds_bonus
                    + 0.08 * sc
                    - 0.65 * ring_global
                    - 0.25 * ring_local
                    - 1.625 * top_global
                    - 0.625 * top_local
                    - bbox_penalty
                )
                if score > best_score:
                    best_score = score
                    best_cov = cov
                    best_box_s = (x, y, cw, ch)

    bx_s, by_s, bcw_s, bch_s = best_box_s
    # 映射回全分辨率整数框并保持目标宽高比，严禁越界
    fw = max(1, min(orig_w, int(round(bcw_s / float(sw) * orig_w))))
    fh = max(1, min(orig_h, int(round(bch_s / float(sh) * orig_h))))
    # 按目标宽高比微调单边以消除小图取整带来的宽高比漂移
    if fw / max(fh, 1) > target_ar:
        fw = max(1, min(orig_w, int(round(fh * target_ar))))
    else:
        fh = max(1, min(orig_h, int(round(fw / target_ar))))

    center_x_full = (bx_s + bcw_s * 0.5) / float(sw) * orig_w
    center_y_full = (by_s + bch_s * 0.5) / float(sh) * orig_h
    fx = int(round(center_x_full - fw * 0.5))
    fy = int(round(center_y_full - fh * 0.5))
    fx = max(0, min(orig_w - fw, fx))
    fy = max(0, min(orig_h - fh, fy))

    cropped = src.crop((fx, fy, fx + fw, fy + fh))
    resized = cropped.resize((tw, th), Image.Resampling.LANCZOS)

    saved_path: Path | None = None
    if out_path is not None:
        saved_path = _save_image_artifact(resized, out_path)

    return {
        "ok": True,
        "crop_box": [fx, fy, fw, fh],
        "source_size": [orig_w, orig_h],
        "target_size": [tw, th],
        "score": round(float(best_score), 6),
        "subject_coverage": round(float(min(1.0, max(0.0, best_cov))), 4),
        "image": resized,
        "out_path": str(saved_path) if saved_path is not None else None,
    }


def grade_studio_photo(
    image_or_path: Image.Image | Path | str,
    *,
    preset: str = "studio-clean",
    palette_name: str = "warm-editorial",
    grain: float = 0.0,
    auto_wb: bool = True,
    out_path: Path | str | None = None,
) -> dict[str, Any]:
    """商业级工作室调色引擎（5 套预设 + 稳健白平衡 + 确定性单色微粒 + 保留 Alpha）。"""
    import cv2

    preset_key = str(preset or "").strip().lower()
    if preset_key not in GRADE_PRESETS:
        raise ValueError(f"未知调色预设：{preset!r}，可选：{', '.join(GRADE_PRESETS)}。")

    src = _load_image_input(image_or_path)
    has_alpha = "A" in src.getbands()
    alpha_band = src.getchannel("A").copy() if has_alpha else None

    rgb_in = np.asarray(src.convert("RGB"), dtype=np.float32)
    h, w = rgb_in.shape[:2]

    def _luma_stats(arr_f: np.ndarray) -> tuple[float, float]:
        luma = 0.2126 * arr_f[..., 0] + 0.7152 * arr_f[..., 1] + 0.0722 * arr_f[..., 2]
        return float(luma.mean()), float(luma.std())

    before_mean, before_std = _luma_stats(rgb_in)
    rgb = rgb_in.copy()

    # 1. 稳健白平衡（基于中位亮度区 Gray-World 估计，单通道增益钳位在 [0.82, 1.22]）
    if auto_wb:
        luma_wb = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
        valid = (luma_wb >= 12.0) & (luma_wb <= 243.0)
        sample = rgb[valid] if int(valid.sum()) >= 32 else rgb.reshape(-1, 3)
        ch_means = np.mean(sample, axis=0)
        gray_ref = float(ch_means.mean())
        if gray_ref > 1.0:
            gains = np.clip(gray_ref / np.maximum(ch_means, 1.0), 0.82, 1.22)
            rgb = np.clip(rgb * gains[None, None, :], 0.0, 255.0)

    # 解析调色板主题（严格调用 palette.resolve_theme）
    theme = palette_mod.resolve_theme(palette_name=palette_name)
    assert theme is not None
    bg_rgb = palette_mod.parse_hex(theme["bg"])
    ink_rgb = palette_mod.parse_hex(theme["ink"])
    accent_rgb = palette_mod.parse_hex(theme["accent"])
    # 保证双色版/孔版印始终以较深色为暗部墨色、较浅色为纸面高光
    if palette_mod.relative_luminance(ink_rgb) > palette_mod.relative_luminance(bg_rgb):
        shadow_rgb, paper_rgb = bg_rgb, ink_rgb
    else:
        shadow_rgb, paper_rgb = ink_rgb, bg_rgb

    grain_req = max(0.0, min(1.0, float(grain)))
    if preset_key == "studio-clean":
        eff_grain = grain_req
        rgb_u8 = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
        lab = cv2.cvtColor(rgb_u8, cv2.COLOR_RGB2LAB)
        l_u8, a_u8, b_u8 = cv2.split(lab)
        l_orig = l_u8.astype(np.float32)

        # 真实高调商业棚拍：先自适应分位拉伸（1%→10, 98%→248，混合 0.75）拉开干净层次
        p1, p98 = float(np.percentile(l_orig, 1)), float(np.percentile(l_orig, 98))
        if p98 - p1 > 6.0:
            l_stretched = np.clip((l_orig - p1) / (p98 - p1) * 238.0 + 10.0, 0.0, 255.0)
            l_f = 0.75 * l_stretched + 0.25 * l_orig
        else:
            l_f = l_orig

        # 当原片偏暗（before_luma_mean < 165）时应用柔和提亮 Gamma 至通透高调 168–190
        l_norm = np.clip(l_f / 255.0, 0.0, 1.0)
        mean_l = float(l_norm.mean())
        if before_mean < 165.0 and mean_l < 0.72:
            target_l = float(np.clip(178.0 / 255.0, mean_l + 0.06, 188.0 / 255.0))
            gamma = float(np.clip(np.log(target_l) / np.log(max(0.08, min(0.92, mean_l))), 0.56, 0.92))
            l_lifted = np.power(l_norm, gamma)
        else:
            l_lifted = l_norm

        # 温和局部 CLAHE 增强立体质感
        l_lifted_u8 = np.clip(np.rint(l_lifted * 255.0), 0, 255).astype(np.uint8)
        clahe = cv2.createCLAHE(clipLimit=1.8, tileGridSize=(8, 8))
        l_clahe = clahe.apply(l_lifted_u8).astype(np.float32)
        l_out = np.clip(0.45 * l_clahe + 0.55 * l_lifted_u8.astype(np.float32), 0.0, 255.0)

        # 克制饱和度提纯
        a_out = np.clip((a_u8.astype(np.float32) - 128.0) * 1.07 + 128.0, 0.0, 255.0)
        b_out = np.clip((b_u8.astype(np.float32) - 128.0) * 1.07 + 128.0, 0.0, 255.0)
        lab_out = np.stack([l_out, a_out, b_out], axis=-1).astype(np.uint8)
        rgb = cv2.cvtColor(lab_out, cv2.COLOR_LAB2RGB).astype(np.float32)

        # 清晰度微锐化
        blurred = cv2.GaussianBlur(rgb, (0, 0), 1.1)
        rgb = np.clip(rgb + 0.26 * (rgb - blurred), 0.0, 255.0)

    elif preset_key == "editorial-film":
        # 通透高级杂志胶片风（Kodak Portra / Kinfolk 调性，严禁把偏暗原片压更暗发灰）
        eff_grain = grain_req if grain_req > 0.0 else 0.05
        t = np.clip(rgb / 255.0, 0.0, 1.0)
        luma_in = 0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2]
        p2, p98 = float(np.percentile(luma_in, 2)), float(np.percentile(luma_in, 98))
        if p98 - p2 > 0.05:
            scale_c = np.clip((luma_in - p2) / (p98 - p2), 0.0, 1.0)
            luma_target = 0.42 * scale_c + 0.58 * luma_in
            ratio = np.clip(luma_target / np.maximum(luma_in, 1e-4), 0.55, 1.85)
            t = np.clip(t * ratio[..., None], 0.0, 1.0)

        # 柔和曝光归一至明亮中调（Luma ~152–172）
        cur_mean = float((0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2]).mean())
        if cur_mean < 0.62:
            g_film = float(np.clip(np.log(0.64) / np.log(max(0.10, cur_mean)), 0.58, 0.94))
            t = np.power(np.clip(t, 0.0, 1.0), g_film)

        # 柔顺胶片 S 曲线 + 暖象牙高光 + 极克制冷青阴影微调
        s_t = t * t * (3.0 - 2.0 * t)
        t = 0.030 + 0.950 * (0.70 * t + 0.30 * s_t)
        luma = (0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2])[..., None]
        t = luma + 0.94 * (t - luma)
        hi_tint = np.array([252.0, 244.0, 228.0], dtype=np.float32) / 255.0
        acc_f = np.array(accent_rgb, dtype=np.float32) / 255.0
        hi_mix = 0.84 * hi_tint + 0.16 * acc_f
        sh_tint = np.array([32.0, 48.0, 56.0], dtype=np.float32) / 255.0
        hi_w = np.power(np.clip(luma, 0.0, 1.0), 1.5) * 0.12
        sh_w = np.power(np.clip(1.0 - luma, 0.0, 1.0), 2.0) * 0.07
        t = t * (1.0 - hi_w - sh_w) + hi_mix[None, None, :] * hi_w + sh_tint[None, None, :] * sh_w
        rgb = np.clip(t * 255.0, 0.0, 255.0)

    elif preset_key == "warm-matte":
        # 温润暖纸哑光风：暖米奶油高光 + 温润深咖轻抬黑场，严禁冷灰紫发雾，保持立体反差
        eff_grain = grain_req if grain_req > 0.0 else 0.06
        t = np.clip(rgb / 255.0, 0.0, 1.0)
        luma_in = 0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2]
        p2, p98 = float(np.percentile(luma_in, 2)), float(np.percentile(luma_in, 98))
        if p98 - p2 > 0.05:
            stretched = np.clip((luma_in - p2) / (p98 - p2), 0.0, 1.0)
            luma_target = 0.55 * stretched + 0.45 * luma_in
            ratio = np.clip(luma_target / np.maximum(luma_in, 1e-4), 0.50, 1.95)
            t = np.clip(t * ratio[..., None], 0.0, 1.0)

        cur_mean = float((0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2]).mean())
        if cur_mean < 0.56:
            g_warm = float(np.clip(np.log(0.60) / np.log(max(0.10, cur_mean)), 0.62, 0.94))
            t = np.power(t, g_warm)

        # 轻抬暖深咖黑场（非冷灰雾）+ 暖米奶油高光
        espresso_floor = np.array([28.0, 21.0, 16.0], dtype=np.float32) / 255.0
        t = espresso_floor[None, None, :] + (1.0 - espresso_floor[None, None, :] - 0.025) * np.power(t, 0.95)
        luma = (0.2126 * t[..., 0] + 0.7152 * t[..., 1] + 0.0722 * t[..., 2])[..., None]
        t = luma + 0.90 * (t - luma)
        warm_cream = np.array([252.0, 244.0, 228.0], dtype=np.float32) / 255.0
        hi_w = np.power(np.clip(luma, 0.0, 1.0), 1.3) * 0.18
        t = t * (1.0 - hi_w) + warm_cream[None, None, :] * hi_w
        rgb = np.clip(t * 255.0, 0.0, 255.0)

    elif preset_key == "duotone":
        eff_grain = grain_req
        luma = (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]) / 255.0
        p2, p98 = float(np.percentile(luma, 2)), float(np.percentile(luma, 98))
        if p98 - p2 > 0.03:
            stretched = np.clip((luma - p2) / (p98 - p2), 0.0, 1.0)
            t = 0.82 * stretched + 0.18 * np.clip(luma, 0.0, 1.0)
        else:
            t = np.clip(luma, 0.0, 1.0)
        t3 = t[..., None]
        c_shadow = np.array(shadow_rgb, dtype=np.float32)[None, None, :]
        c_mid = np.array(accent_rgb, dtype=np.float32)[None, None, :]
        c_high = np.array(paper_rgb, dtype=np.float32)[None, None, :]
        # 二次贝塞尔三点平滑映射：深墨影 -> 强调中调 -> 暖纸高光，层次分明通透
        rgb = ((1.0 - t3) ** 2) * c_shadow + 2.0 * t3 * (1.0 - t3) * c_mid + (t3 ** 2) * c_high
        rgb = np.clip(rgb, 0.0, 255.0)

    else:  # risograph
        # 真实 Risograph 孔版印：明亮温润未涂布纸底（L >= 90%）+ 深墨结构版 + 偏移专色中调版正片叠底
        eff_grain = grain_req if grain_req > 0.0 else 0.08
        luma = np.clip(
            (0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]) / 255.0,
            0.0,
            1.0,
        )
        p2, p98 = float(np.percentile(luma, 2)), float(np.percentile(luma, 98))
        if p98 - p2 > 0.03:
            t = np.clip((luma - p2) / (p98 - p2), 0.0, 1.0)
        else:
            t = luma
        # 高调纸面偏置，保证干净背景区域接近纯纸底，暗部与瓶标文字锐利清晰
        t_clean = np.power(t, 0.85)
        d_k = np.power(np.clip((0.72 - t_clean) / 0.72, 0.0, 1.0), 1.35) * 0.92
        d_a = np.power(np.clip(1.0 - np.abs(t_clean - 0.50) / 0.36, 0.0, 1.0), 1.15) * 0.78
        shift_x = 2 if w >= 64 else 1
        shift_y = 1
        d_a_shifted = np.roll(d_a, shift=(shift_y, shift_x), axis=(0, 1))

        paper_base = np.array(paper_rgb, dtype=np.float32) / 255.0
        paper_luma = float(0.2126 * paper_base[0] + 0.7152 * paper_base[1] + 0.0722 * paper_base[2])
        if paper_luma < 0.91:
            warm_uncoated = np.array([0.976, 0.962, 0.935], dtype=np.float32)
            mix_w = float(np.clip((0.92 - paper_luma) / max(0.05, 0.95 - paper_luma), 0.35, 0.85))
            paper_base = paper_base * (1.0 - mix_w) + warm_uncoated * mix_w

        paper_f = paper_base[None, None, :]
        shadow_f = np.array(shadow_rgb, dtype=np.float32)[None, None, :] / 255.0
        accent_f = np.array(accent_rgb, dtype=np.float32)[None, None, :] / 255.0

        # 减色正片叠底混合：paper * (1 - d_k*(1 - ink_rgb)) * (1 - d_a*(1 - accent_rgb))
        out_f = paper_f * (1.0 - d_k[..., None] * (1.0 - shadow_f)) * (1.0 - d_a_shifted[..., None] * (1.0 - accent_f))
        rgb = np.clip(out_f * 255.0, 0.0, 255.0)

    # 确定性纯亮度微颗粒（绝不产生彩色雪花噪点）
    if eff_grain > 0.0:
        rng = np.random.default_rng(42)
        mono_noise = rng.normal(0.0, eff_grain * 26.0, size=(h, w)).astype(np.float32)
        rgb = np.clip(rgb + mono_noise[..., None], 0.0, 255.0)

    # 商业摄影预设柔顺暗部托底（仅柔和抬升极暗 0..26 像素至印前安全黑位 >=20，防止印刷 TAC 溢出 300%）
    if preset_key in ("studio-clean", "editorial-film", "warm-matte"):
        rgb = np.where(rgb < 26.0, 20.0 + rgb * (6.0 / 26.0), rgb)

    after_mean, after_std = _luma_stats(rgb)
    out_u8 = np.clip(np.rint(rgb), 0, 255).astype(np.uint8)
    out_img = Image.fromarray(out_u8, mode="RGB")
    if alpha_band is not None:
        out_img = out_img.convert("RGBA")
        out_img.putalpha(alpha_band)

    saved_path: Path | None = None
    if out_path is not None:
        saved_path = _save_image_artifact(out_img, out_path)

    return {
        "ok": True,
        "preset": preset_key,
        "palette": palette_name,
        "auto_wb": bool(auto_wb),
        "grain": round(float(eff_grain), 4),
        "before_luma_mean": round(before_mean, 3),
        "after_luma_mean": round(after_mean, 3),
        "before_luma_std": round(before_std, 3),
        "after_luma_std": round(after_std, 3),
        "image": out_img,
        "out_path": str(saved_path) if saved_path is not None else None,
    }


def parse_crop_size(raw: str) -> tuple[int, int]:
    """解析 --smart-crop WxH 目标尺寸参数。"""
    match = re.fullmatch(r"\s*([1-9]\d*)[x×]([1-9]\d*)\s*", str(raw), re.IGNORECASE)
    if not match:
        raise argparse.ArgumentTypeError("--smart-crop 须为 WxH 正整数尺寸，例如 600x600 或 1080x1350。")
    return (int(match[1]), int(match[2]))


def parse_fg_rect(raw: str) -> tuple[int, int, int, int]:
    parts = [p.strip() for p in str(raw).split(",")]
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("--fg-rect 须为四个整数 x,y,w,h，例如 40,30,320,420。")
    try:
        x, y, w, h = (int(p) for p in parts)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("--fg-rect 须为四个整数 x,y,w,h。") from exc
    if w <= 0 or h <= 0:
        raise argparse.ArgumentTypeError("--fg-rect 的宽度和高度须为正整数。")
    return (x, y, w, h)


def convert_image(
    source: Path,
    *,
    plan: Path | None = None,
    mask_path: Path | None = None,
    review_dir: Path | None = None,
    editable_masks: bool = False,
    engine: str = "auto",
    fg_rect: tuple[int, int, int, int] | None = None,
    metadata: dict[str, Any] | None = None,
    quiet: bool = False,
    onnx_model: str | None = None,
    model_path: Path | str | None = None,
    auto_download: bool = False,
) -> bytes:
    choice = str(engine or "auto").strip().lower()
    if choice not in VALID_ENGINES:
        raise ValueError(f"未知抠图引擎：{engine!r}，可选：{', '.join(VALID_ENGINES)}。")
    PSDImage, PixelLayer, add_pixel_layer, encode_psd = _require_psd_deps()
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
    actual_engine = "alpha" if transparent else ("plan" if plan else ("mask" if mask_path else choice))
    chosen_onnx_model: str | None = None
    for spec in reversed(specs):
        patch = remainder.crop(spec.box)
        if spec.mask:
            mask = read_mask(spec.mask, original.size, spec.box)
        elif spec.inks:
            mask = keyed_mask(patch, spec.background, spec.inks)
        elif plan or transparent:
            mask = Image.new("L", patch.size, 255)
        else:
            if choice == "auto":
                actual_engine, chosen_onnx_model = resolve_auto_engine(
                    onnx_model=onnx_model, model_path=model_path
                )
            else:
                actual_engine = choice
                if actual_engine == "onnx":
                    chosen_onnx_model = onnx_model or DEFAULT_ONNX_MODEL
            mask = subject_mask(
                original,
                engine=actual_engine,
                fg_rect=fg_rect,
                onnx_model=chosen_onnx_model if actual_engine == "onnx" else onnx_model,
                model_path=model_path,
                auto_download=auto_download,
            )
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
    layer_names = [layer.name for layer in psd]
    output = encode_psd(psd, transparent_preview=original if transparent else None)
    verify_psd(output, original, layer_names, mask_names)
    review_files: list[str] = []
    if review_dir:
        assets = {p.resolve() for spec in specs for p in (spec.mask, spec.background_image) if p}
        if any(path.resolve() in assets for index in range(1, len(specs) + 1)
               for path in preview_paths(review_dir, source.stem, index)):
            raise ValueError("核验图会覆盖蒙版或背景素材，请另选核验目录。")
        review_dir.mkdir(parents=True, exist_ok=True)
        for index, (spec, pixels) in enumerate(reversed(layers), 1):
            if not quiet:
                print(f"{index:02d}  {spec.name}")
            save_preview(review_dir, source.stem, index, pixels)
            for p in preview_paths(review_dir, source.stem, index):
                if p.exists():
                    review_files.append(str(p.resolve()))
    if metadata is not None:
        metadata.update({
            "source": str(source.resolve()),
            "engine": actual_engine,
            "layers": layer_names,
            "size": [original.width, original.height],
            "editable_masks": bool(editable_masks),
            "review_paths": review_files,
        })
        if actual_engine == "onnx":
            metadata["onnx_model"] = chosen_onnx_model or onnx_model or DEFAULT_ONNX_MODEL
        if actual_engine == "grabcut":
            metadata["note"] = GRABCUT_NOTE
    return output


VECTORIZE_NOTE = "分层矢量化面向标志、图标、印章与扁平插画；不替代写实人像摄影矢量化。"


def _fmt_svg_coord(value: float) -> str:
    """格式化 SVG 坐标数值，去除多余小数尾零。"""
    text = f"{float(value):.2f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def _rgb_to_hex(rgb: tuple[int, int, int] | np.ndarray) -> str:
    r, g, b = (int(np.clip(round(float(v)), 0, 255)) for v in rgb[:3])
    return f"#{r:02X}{g:02X}{b:02X}"


def _contour_to_svg_subpath(pts: np.ndarray, smooth: float) -> str:
    """将闭合多边形顶点转为 SVG 子路径：smooth==0 输出折线，smooth>0 严格无过冲单位切线三次贝塞尔。"""
    n = int(len(pts))
    if n < 3:
        return ""
    if smooth <= 0.0 or n < 4:
        segs = [f"M{_fmt_svg_coord(pts[0, 0])} {_fmt_svg_coord(pts[0, 1])}"]
        for i in range(1, n):
            segs.append(f"L{_fmt_svg_coord(pts[i, 0])} {_fmt_svg_coord(pts[i, 1])}")
        segs.append("Z")
        return " ".join(segs)

    # 预计算每条有向边向量与长度
    edge_vecs = [pts[(k + 1) % n] - pts[k] for k in range(n)]
    edge_lens = [float(np.hypot(v[0], v[1])) for v in edge_vecs]

    # 识别硬拐点：转向角 > 52°（内角 < 128°），或长直边紧邻极短边（消除圆角过冲尖刺）
    is_corner = [False] * n
    unit_tangents: list[np.ndarray | None] = [None] * n
    for i in range(n):
        v_in = edge_vecs[(i - 1) % n]
        l_in = edge_lens[(i - 1) % n]
        v_out = edge_vecs[i]
        l_out = edge_lens[i]
        if l_in < 1e-6 or l_out < 1e-6:
            is_corner[i] = True
            continue
        u_in = v_in / l_in
        u_out = v_out / l_out
        cos_turn = float(np.clip(np.dot(u_in, u_out), -1.0, 1.0))
        turn_deg = math.degrees(math.acos(cos_turn))
        l_max = max(l_in, l_out)
        l_min = min(l_in, l_out)
        if turn_deg > 52.0 or (l_max > 2.5 * l_min and l_max >= 16.0):
            is_corner[i] = True
            continue
        t_sum = u_in + u_out
        t_norm = float(np.hypot(t_sum[0], t_sum[1]))
        if t_norm < 1e-6:
            is_corner[i] = True
        else:
            unit_tangents[i] = t_sum / t_norm

    segs = [f"M{_fmt_svg_coord(pts[0, 0])} {_fmt_svg_coord(pts[0, 1])}"]
    for i in range(n):
        j = (i + 1) % n
        p_i = pts[i]
        p_j = pts[j]
        seg_len = edge_lens[i]
        if seg_len < 1e-6:
            continue
        seg_dir = edge_vecs[i] / seg_len
        if is_corner[i] and is_corner[j]:
            segs.append(f"L{_fmt_svg_coord(p_j[0])} {_fmt_svg_coord(p_j[1])}")
            continue

        u_i = seg_dir if (is_corner[i] or unit_tangents[i] is None) else unit_tangents[i]
        u_j = seg_dir if (is_corner[j] or unit_tangents[j] is None) else unit_tangents[j]

        # 长直边段直接输出精准直线，确保直边笔直零波浪
        if seg_len >= 20.0 and float(np.dot(u_i, seg_dir)) >= 0.96 and float(np.dot(u_j, seg_dir)) >= 0.96:
            segs.append(f"L{_fmt_svg_coord(p_j[0])} {_fmt_svg_coord(p_j[1])}")
            continue

        l_in = edge_lens[(i - 1) % n]
        l_next = edge_lens[j]
        h1 = min(float(smooth) * seg_len, 0.30 * seg_len, 0.45 * l_in)
        h2 = min(float(smooth) * seg_len, 0.30 * seg_len, 0.45 * l_next)
        c1 = p_i + u_i * h1
        c2 = p_j - u_j * h2
        segs.append(
            f"C{_fmt_svg_coord(c1[0])} {_fmt_svg_coord(c1[1])} "
            f"{_fmt_svg_coord(c2[0])} {_fmt_svg_coord(c2[1])} "
            f"{_fmt_svg_coord(p_j[0])} {_fmt_svg_coord(p_j[1])}"
        )
    segs.append("Z")
    return " ".join(segs)


def _compute_ssim_numpy(ref_rgb: np.ndarray, test_rgb: np.ndarray) -> float:
    """纯 NumPy + OpenCV 局部窗口结构相似度（SSIM，范围 0..1）。"""
    import cv2

    ref_f = ref_rgb.astype(np.float64)
    tst_f = test_rgb.astype(np.float64)
    y1 = 0.299 * ref_f[..., 0] + 0.587 * ref_f[..., 1] + 0.114 * ref_f[..., 2]
    y2 = 0.299 * tst_f[..., 0] + 0.587 * tst_f[..., 1] + 0.114 * tst_f[..., 2]
    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2

    h, w = y1.shape[:2]
    if min(h, w) < 11:
        mu1 = float(np.mean(y1))
        mu2 = float(np.mean(y2))
        s1 = float(np.var(y1))
        s2 = float(np.var(y2))
        s12 = float(np.mean((y1 - mu1) * (y2 - mu2)))
        num = (2.0 * mu1 * mu2 + c1) * (2.0 * s12 + c2)
        den = (mu1 * mu1 + mu2 * mu2 + c1) * (s1 + s2 + c2)
        return float(np.clip(num / max(den, 1e-12), 0.0, 1.0))

    mu1 = cv2.GaussianBlur(y1, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT)
    mu2 = cv2.GaussianBlur(y2, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT)
    mu1_sq = mu1 * mu1
    mu2_sq = mu2 * mu2
    mu12 = mu1 * mu2
    sigma1_sq = np.maximum(cv2.GaussianBlur(y1 * y1, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT) - mu1_sq, 0.0)
    sigma2_sq = np.maximum(cv2.GaussianBlur(y2 * y2, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT) - mu2_sq, 0.0)
    sigma12 = cv2.GaussianBlur(y1 * y2, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT) - mu12
    ssim_map = ((2.0 * mu12 + c1) * (2.0 * sigma12 + c2)) / (
        (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2) + 1e-12
    )
    return float(np.clip(np.mean(ssim_map), 0.0, 1.0))


def vectorize_image_to_svg(
    src_path: Path | str,
    out_svg: Path | str,
    *,
    colors: int = 6,
    mode: str = "color",
    smooth: float = 0.25,
    simplify_eps: float = 1.5,
    remove_bg: bool = True,
    min_area_ratio: float = 0.0005,
    max_dim: int = 1024,
) -> dict[str, Any]:
    """位图分层矢量化转可编辑 SVG（纯 OpenCV + NumPy + Pillow，零外部二进制）。"""
    import cv2

    mode_norm = str(mode or "").strip().lower()
    if mode_norm not in {"color", "mono"}:
        raise ValueError(f"mode 仅允许 'color' 或 'mono'，收到 {mode!r}。")
    if isinstance(colors, bool) or not isinstance(colors, int) or not (2 <= colors <= 24):
        raise ValueError(f"colors 须为 2..24 之间的整数，收到 {colors!r}。")
    if isinstance(smooth, bool) or not isinstance(smooth, (int, float)) or not math.isfinite(float(smooth)) or not (0.0 <= float(smooth) <= 0.5):
        raise ValueError(f"smooth 须在 0.0..0.5 范围内，收到 {smooth!r}。")
    if isinstance(simplify_eps, bool) or not isinstance(simplify_eps, (int, float)) or not math.isfinite(float(simplify_eps)) or float(simplify_eps) < 0.0:
        raise ValueError(f"simplify_eps 须 >= 0.0，收到 {simplify_eps!r}。")
    if isinstance(min_area_ratio, bool) or not isinstance(min_area_ratio, (int, float)) or not (0.0 <= float(min_area_ratio) < 1.0):
        raise ValueError(f"min_area_ratio 须在 [0.0, 1.0) 范围内，收到 {min_area_ratio!r}。")
    if isinstance(max_dim, bool) or not isinstance(max_dim, int) or max_dim < 16:
        raise ValueError(f"max_dim 须为 >= 16 的整数，收到 {max_dim!r}。")

    src = Path(src_path)
    if not src.is_file():
        raise FileNotFoundError(f"找不到输入图像：{src}")

    with Image.open(src) as opened:
        rgba = ImageOps.exif_transpose(opened).convert("RGBA")

    orig_w, orig_h = rgba.size
    if max(orig_w, orig_h) > max_dim:
        scale = float(max_dim) / float(max(orig_w, orig_h))
        work_w = max(1, int(round(orig_w * scale)))
        work_h = max(1, int(round(orig_h * scale)))
        work_rgba = rgba.resize((work_w, work_h), Image.Resampling.LANCZOS)
    else:
        work_w, work_h = orig_w, orig_h
        work_rgba = rgba

    sx = float(orig_w) / float(work_w)
    sy = float(orig_h) / float(work_h)

    arr = np.asarray(work_rgba, dtype=np.uint8)
    rgb = arr[..., :3]
    alpha = arr[..., 3]
    has_alpha_bg = bool(np.any(alpha < 128))
    fg_mask = (alpha >= 128) if has_alpha_bg else np.ones((work_h, work_w), dtype=bool)
    img_area = float(work_w * work_h)
    min_area_px = max(1.0, float(min_area_ratio) * img_area)

    # 准备 SSIM 对比基准图（带透明通道时按白底预合成）
    if has_alpha_bg:
        a_f = (alpha.astype(np.float32) / 255.0)[..., None]
        ref_rgb = np.clip(np.round(rgb.astype(np.float32) * a_f + 255.0 * (1.0 - a_f)), 0, 255).astype(np.uint8)
        bg_rgb_for_ssim = np.array([255, 255, 255], dtype=np.uint8)
    else:
        ref_rgb = rgb.copy()
        bg_rgb_for_ssim = np.array([255, 255, 255], dtype=np.uint8)

    # 提取各色彩层二值掩码及精确 RGB
    color_masks: list[tuple[tuple[int, int, int], np.ndarray]] = []
    if int(fg_mask.sum()) > 0:
        if mode_norm == "mono":
            gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
            bw = min(2, max(1, work_h // 4), max(1, work_w // 4))
            border_mask = np.zeros((work_h, work_w), dtype=bool)
            border_mask[:bw, :] = True
            border_mask[-bw:, :] = True
            border_mask[:, :bw] = True
            border_mask[:, -bw:] = True
            border_gray = gray[border_mask]
            border_mean = float(border_gray.mean()) if border_gray.size else 255.0
            gray_work = (255 - gray) if border_mean < 128.0 else gray
            _, otsu_bin = cv2.threshold(gray_work, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
            mono_mask = (otsu_bin > 0) & fg_mask
            if not np.any(mono_mask):
                mono_mask = fg_mask.copy()
            fg_rgb_arr = np.round(rgb[mono_mask].mean(axis=0)).astype(np.uint8)
            fg_rgb_tuple = (int(fg_rgb_arr[0]), int(fg_rgb_arr[1]), int(fg_rgb_arr[2]))
            color_masks.append((fg_rgb_tuple, mono_mask.astype(np.uint8) * 255))
            if not has_alpha_bg and np.any(~mono_mask):
                bg_rgb_for_ssim = np.round(rgb[~mono_mask].mean(axis=0)).astype(np.uint8)
        else:
            lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2Lab)
            fg_lab = lab[fg_mask].astype(np.float32)
            fg_rgb_pixels = rgb[fg_mask]
            packed = (
                fg_rgb_pixels[:, 0].astype(np.uint32) << 16
                | fg_rgb_pixels[:, 1].astype(np.uint32) << 8
                | fg_rgb_pixels[:, 2].astype(np.uint32)
            )
            unique_colors = int(np.unique(packed).size)
            k_eff = max(1, min(int(colors), unique_colors, int(fg_lab.shape[0])))

            label_map = np.full((work_h, work_w), -1, dtype=np.int32)
            if k_eff == 1:
                label_map[fg_mask] = 0
                cluster_rgbs: dict[int, tuple[int, int, int]] = {
                    0: tuple(int(v) for v in np.round(fg_rgb_pixels.mean(axis=0)).astype(np.uint8))
                }
            else:
                cv2.setRNGSeed(42)
                criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.2)
                _, labels_fg, centers_lab = cv2.kmeans(
                    fg_lab, k_eff, None, criteria, 3, cv2.KMEANS_PP_CENTERS
                )
                label_map[fg_mask] = labels_fg.ravel()
                cluster_rgbs = {}
                for cid in range(k_eff):
                    cmask = label_map == cid
                    if np.any(cmask):
                        mean_rgb = np.round(rgb[cmask].mean(axis=0)).astype(np.uint8)
                        cluster_rgbs[cid] = (int(mean_rgb[0]), int(mean_rgb[1]), int(mean_rgb[2]))
                    else:
                        c_lab_u8 = np.clip(np.round(centers_lab[cid]), 0, 255).astype(np.uint8).reshape(1, 1, 3)
                        c_rgb = cv2.cvtColor(c_lab_u8, cv2.COLOR_Lab2RGB).reshape(3)
                        cluster_rgbs[cid] = (int(c_rgb[0]), int(c_rgb[1]), int(c_rgb[2]))

            bg_cluster: int | None = None
            non_empty_cids = [cid for cid in range(k_eff) if np.any(label_map == cid)]
            if remove_bg and not has_alpha_bg and len(non_empty_cids) > 1:
                bw = min(2, max(1, work_h // 4), max(1, work_w // 4))
                border_mask = np.zeros((work_h, work_w), dtype=bool)
                border_mask[:bw, :] = True
                border_mask[-bw:, :] = True
                border_mask[:, :bw] = True
                border_mask[:, -bw:] = True
                border_labels = label_map[border_mask]
                border_labels = border_labels[border_labels >= 0]
                if border_labels.size > 0:
                    vals, counts = np.unique(border_labels, return_counts=True)
                    top_idx = int(np.argmax(counts))
                    if float(counts[top_idx]) / float(border_labels.size) >= 0.55:
                        bg_cluster = int(vals[top_idx])
                        bg_rgb_for_ssim = np.array(cluster_rgbs[bg_cluster], dtype=np.uint8)

            for cid in non_empty_cids:
                if bg_cluster is not None and cid == bg_cluster:
                    continue
                cmask_u8 = np.where(label_map == cid, 255, 0).astype(np.uint8)
                color_masks.append((cluster_rgbs[cid], cmask_u8))

    # vtracer 分层堆叠 + 前景陷印叠压（Trapping）+ RETR_CCOMP 外轮廓与内空洞合并（evenodd）
    small_kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    cleaned_layers: list[tuple[tuple[int, int, int], np.ndarray, int]] = []
    for rgb_tuple, raw_mask in color_masks:
        if min(work_h, work_w) >= 24:
            cleaned = cv2.morphologyEx(raw_mask, cv2.MORPH_OPEN, small_kernel, iterations=1)
            cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_CLOSE, small_kernel, iterations=1)
            work_mask = cleaned if np.any(cleaned > 0) else raw_mask
        else:
            work_mask = raw_mask
        mask_bool = work_mask > 0
        area_px = int(np.count_nonzero(mask_bool))
        if area_px > 0:
            cleaned_layers.append((rgb_tuple, mask_bool, area_px))

    # 按前景像素面积从大到小排序（底形在下、细节层在上）
    cleaned_layers.sort(key=lambda item: item[2], reverse=True)

    # 彩色模式前景陷印叠压：下色层仅向其上方相邻色层方向外扩 2px，绝不向背景或镂空孔洞扩张
    trapped_masks: list[tuple[tuple[int, int, int], np.ndarray]] = []
    if mode_norm == "color" and len(cleaned_layers) >= 2:
        for l_idx, (rgb_tuple, layer_bool, _) in enumerate(cleaned_layers):
            if l_idx < len(cleaned_layers) - 1:
                upper_fg = np.zeros((work_h, work_w), dtype=bool)
                for u_idx in range(l_idx + 1, len(cleaned_layers)):
                    upper_fg |= cleaned_layers[u_idx][1]
                dilated_u8 = cv2.dilate(
                    (layer_bool.astype(np.uint8) * 255), small_kernel, iterations=2
                )
                trapped_bool = layer_bool | ((dilated_u8 > 0) & upper_fg)
                trapped_masks.append((rgb_tuple, trapped_bool.astype(np.uint8) * 255))
            else:
                trapped_masks.append((rgb_tuple, layer_bool.astype(np.uint8) * 255))
    else:
        for rgb_tuple, layer_bool, _ in cleaned_layers:
            trapped_masks.append((rgb_tuple, layer_bool.astype(np.uint8) * 255))

    if float(simplify_eps) > 0.0:
        if mode_norm == "mono":
            approx_eps = max(0.8, min(float(simplify_eps), 1.0))
        else:
            approx_eps = max(0.8, float(simplify_eps))
    else:
        approx_eps = 0.0

    layer_records: list[dict[str, Any]] = []
    for rgb_tuple, work_mask in trapped_masks:
        contours, hierarchy = cv2.findContours(work_mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
        if not contours or hierarchy is None:
            continue
        hier = hierarchy[0]
        comps: list[dict[str, Any]] = []
        min_hole_px = max(4.0, min_area_px * 0.25)

        for idx, cnt in enumerate(contours):
            if int(hier[idx][3]) != -1:
                continue  # 子空洞由父外轮廓统一合并
            outer_area = float(cv2.contourArea(cnt))
            if outer_area < min_area_px:
                continue

            outer_approx = (
                cv2.approxPolyDP(cnt, approx_eps, True)
                if approx_eps > 0.0
                else cnt
            )
            outer_pts_work = outer_approx.reshape(-1, 2).astype(np.float64)
            if len(outer_pts_work) < 3:
                continue

            outer_pts_svg = outer_pts_work.copy()
            outer_pts_svg[:, 0] *= sx
            outer_pts_svg[:, 1] *= sy
            subpaths = [_contour_to_svg_subpath(outer_pts_svg, float(smooth))]
            hole_polys_work: list[np.ndarray] = []

            child_idx = int(hier[idx][2])
            while child_idx != -1:
                hole_cnt = contours[child_idx]
                if float(cv2.contourArea(hole_cnt)) >= min_hole_px:
                    hole_approx = (
                        cv2.approxPolyDP(hole_cnt, approx_eps, True)
                        if approx_eps > 0.0
                        else hole_cnt
                    )
                    hole_pts_work = hole_approx.reshape(-1, 2).astype(np.float64)
                    if len(hole_pts_work) >= 3:
                        hole_pts_svg = hole_pts_work.copy()
                        hole_pts_svg[:, 0] *= sx
                        hole_pts_svg[:, 1] *= sy
                        sub_d = _contour_to_svg_subpath(hole_pts_svg, float(smooth))
                        if sub_d:
                            subpaths.append(sub_d)
                            hole_polys_work.append(np.round(hole_pts_work).astype(np.int32))
                child_idx = int(hier[child_idx][0])

            path_d = " ".join(s for s in subpaths if s)
            if not path_d:
                continue
            comps.append(
                {
                    "area": outer_area,
                    "d": path_d,
                    "outer_poly": np.round(outer_pts_work).astype(np.int32),
                    "hole_polys": hole_polys_work,
                }
            )

        if comps:
            comps.sort(key=lambda item: item["area"], reverse=True)
            layer_records.append(
                {
                    "rgb": rgb_tuple,
                    "hex": _rgb_to_hex(rgb_tuple),
                    "max_area": comps[0]["area"],
                    "total_area": sum(c["area"] for c in comps),
                    "comps": comps,
                }
            )

    # 栅格化矢量层到同尺寸画布，执行 SSIM 像素自检
    raster_canvas = np.empty((work_h, work_w, 3), dtype=np.uint8)
    raster_canvas[:, :] = bg_rgb_for_ssim
    for rec in layer_records:
        fill_col = rec["rgb"]
        for comp in rec["comps"]:
            comp_mask = np.zeros((work_h, work_w), dtype=np.uint8)
            cv2.fillPoly(comp_mask, [comp["outer_poly"]], 255)
            for hpoly in comp["hole_polys"]:
                cv2.fillPoly(comp_mask, [hpoly], 0)
            raster_canvas[comp_mask > 0] = fill_col

    ssim_val = _compute_ssim_numpy(ref_rgb, raster_canvas) if layer_records else (1.0 if int(fg_mask.sum()) == 0 else 0.0)

    svg_lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{orig_w}" height="{orig_h}" viewBox="0 0 {orig_w} {orig_h}">'
    ]
    palette_hexes: list[str] = []
    total_paths = 0
    for layer_idx, rec in enumerate(layer_records, start=1):
        hex_col = rec["hex"]
        palette_hexes.append(hex_col)
        svg_lines.append(f'  <g id="layer-color-{layer_idx:02d}" data-color="{html.escape(hex_col)}">')
        for comp in rec["comps"]:
            svg_lines.append(f'    <path d="{comp["d"]}" fill="{html.escape(hex_col)}" fill-rule="evenodd"/>')
            total_paths += 1
        svg_lines.append("  </g>")
    svg_lines.append("</svg>\n")
    svg_text = "\n".join(svg_lines)
    svg_bytes = svg_text.encode("utf-8")

    out_path = Path(out_svg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    write_artifact(out_path, svg_bytes)

    return {
        "ok": True,
        "source": str(src.resolve()),
        "out_svg": str(out_path.resolve()),
        "mode": mode_norm,
        "colors_requested": int(colors),
        "palette_hexes": palette_hexes,
        "layer_count": len(layer_records),
        "path_count": total_paths,
        "size": [int(orig_w), int(orig_h)],
        "ssim": round(float(ssim_val), 4),
        "svg_bytes": len(svg_bytes),
        "note": VECTORIZE_NOTE,
    }


def _main_vectorize(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="image_to_psd.py vectorize",
        description="位图分层矢量化转可编辑 SVG（零外部二进制）。",
    )
    parser.add_argument("source", type=Path, help="输入 PNG/JPG 源图路径")
    parser.add_argument("--out", type=Path, required=True, help="输出 SVG 路径")
    parser.add_argument("--colors", type=int, default=6, help="聚类色彩数量（2..24，默认 6）")
    parser.add_argument("--mode", choices=("color", "mono"), default="color", help="矢量化模式：color 或 mono")
    parser.add_argument("--smooth", type=float, default=0.25, help="保角三次贝塞尔平滑系数（0.0..0.5，0 为折线）")
    parser.add_argument("--simplify-eps", type=float, default=1.5, help="多边形化 Douglas-Peucker 容差（>=0.0）")
    parser.add_argument("--keep-bg", action="store_true", help="保留纯色外框背景层（默认自动去底）")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出元数据")
    args = parser.parse_args(argv)
    if args.as_json:
        configure_utf8_stdio()
    res = vectorize_image_to_svg(
        args.source,
        args.out,
        colors=args.colors,
        mode=args.mode,
        smooth=args.smooth,
        simplify_eps=args.simplify_eps,
        remove_bg=not args.keep_bg,
    )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["out_svg"])


def _main_download_model(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="image_to_psd.py download-model",
        description="下载并原子缓存原生 ONNX 深度学习抠图模型权重。",
    )
    parser.add_argument(
        "--model",
        choices=tuple(ONNX_MODELS.keys()),
        default=DEFAULT_ONNX_MODEL,
        help="要下载的 ONNX 抠图模型（默认 birefnet-general-lite）",
    )
    parser.add_argument("--dest", type=Path, default=None, help="目标模型缓存目录")
    parser.add_argument("--force", action="store_true", help="强制重新下载覆盖已有缓存")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出下载结果")
    args = parser.parse_args(argv)
    if args.as_json:
        configure_utf8_stdio()
    res = download_onnx_model(args.model, dest_dir=args.dest, force=args.force)
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["path"])


def _main_harmonize(argv: list[str]) -> None:
    parser = argparse.ArgumentParser(
        prog="image_to_psd.py harmonize",
        description="Reinhard CIE Lab 光影色彩融合 + 边缘环境光包裹 + 物理阴影合成工具。",
    )
    parser.add_argument("foreground", type=Path, help="前景主体图片路径（RGBA 透明图或 RGB 原图）")
    parser.add_argument("background", type=Path, help="目标背景场景图片路径")
    parser.add_argument("--out", type=Path, required=True, help="融合合成输出图片路径")
    parser.add_argument("--strength", type=float, default=0.55, help="Lab 色彩迁移强度 0.0–1.0（默认 0.55）")
    parser.add_argument("--rim-light", type=float, default=0.35, help="边缘环境光包裹强度 0.0–1.0（默认 0.35）")
    parser.add_argument("--scale", type=float, default=0.62, help="主体占背景画面比例（默认 0.62）")
    parser.add_argument("--anchor-y", type=float, default=0.88, help="主体底部垂直锚点比例（默认 0.88）")
    parser.add_argument("--no-shadow", action="store_true", help="关闭物理接触与投射阴影")
    parser.add_argument("--comparison", type=Path, default=None, help="可选：左右双联对比图输出路径")
    parser.add_argument("--psd", type=Path, default=None, help="可选：多图层 PSD 输出路径")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出融合报告")
    args = parser.parse_args(argv)
    if args.as_json:
        configure_utf8_stdio()
    res = harmonize_composite(
        args.foreground,
        args.background,
        args.out,
        strength=float(args.strength),
        rim_light=float(args.rim_light),
        scale=float(args.scale),
        anchor_y=float(args.anchor_y),
        add_shadow=not args.no_shadow,
        comparison_out=args.comparison,
        psd_out=args.psd,
    )
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(res["out_path"])


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    if raw_argv and raw_argv[0] == "download-model":
        _main_download_model(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "vectorize":
        _main_vectorize(raw_argv[1:])
        return
    if raw_argv and raw_argv[0] == "harmonize":
        _main_harmonize(raw_argv[1:])
        return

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
    parser.add_argument("--engine", choices=VALID_ENGINES, default="auto",
                        help="主体抠图引擎：auto（优先 rembg，其次本地 ONNX，缺失时降级 grabcut）、onnx、rembg 或 grabcut")
    parser.add_argument("--model", choices=tuple(ONNX_MODELS.keys()), default=None,
                        help="原生 ONNX 抠图模型（birefnet-general-lite / isnet-general-use / u2netp）")
    parser.add_argument("--model-path", type=Path, default=None,
                        help="显式指定本地 ONNX 抠图模型文件路径")
    parser.add_argument("--auto-download", action="store_true",
                        help="使用 --engine onnx 且本地缺少权重时自动下载模型")
    parser.add_argument("--fg-rect", type=parse_fg_rect, default=None,
                        help="可选：GrabCut 前景框选区域 x,y,w,h")
    parser.add_argument("--decontaminate", action="store_true",
                        help="对提取主体执行 PyMatting 多尺度前景去色溢")
    parser.add_argument("--composite-bg", type=str, default=None,
                        help="实景合成背景图片路径或 #RRGGBB 色值")
    parser.add_argument("--out-composite", type=Path, default=None,
                        help="带物理接触阴影的实景合成 PNG 输出路径")
    parser.add_argument("--smart-crop", type=parse_crop_size, default=None,
                        help="内容感知显著性智能裁切目标尺寸 WxH（例如 600x600）")
    parser.add_argument("--out-crop", type=Path, default=None,
                        help="智能裁切输出图片路径（PNG/JPG）")
    parser.add_argument("--grade", choices=GRADE_PRESETS, default=None,
                        help="商业级工作室调色预设")
    parser.add_argument("--palette", type=str, default="warm-editorial",
                        help="调色/双色版/孔版印参考策展色板名（默认 warm-editorial）")
    parser.add_argument("--grain", type=float, default=0.0,
                        help="颗粒质感强度 0.0–1.0（0 表示使用预设默认值）")
    parser.add_argument("--no-auto-wb", action="store_true",
                        help="关闭调色前的自动稳健白平衡")
    parser.add_argument("--out-graded", type=Path, default=None,
                        help="工作室调色输出图片路径（PNG/JPG）")
    parser.add_argument("--vectorize-out", type=Path, default=None,
                        help="分层矢量化输出 SVG 路径（单独使用时可不导出 PSD）")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="以 JSON 输出导出路径、实际引擎、图层列表、画布尺寸与核验图路径")
    args = parser.parse_args(raw_argv)
    if args.as_json:
        configure_utf8_stdio()
    batch = len(args.sources) > 1
    if batch and (args.out or args.plan or args.mask or args.out_composite or args.out_crop or args.out_graded or args.vectorize_out):
        parser.error("--out、--plan、--mask、--out-composite、--out-crop、--out-graded 和 --vectorize-out 适用于单个源文件。")
    if bool(args.composite_bg) != bool(args.out_composite):
        parser.error("--composite-bg 与 --out-composite 须同时指定。")
    if args.out_crop and not args.smart_crop:
        parser.error("--out-crop 须配合 --smart-crop WxH 使用。")
    if args.out_graded and not args.grade:
        parser.error("--out-graded 须配合 --grade 使用。")

    has_standalone_ops = bool(args.smart_crop or args.out_crop or args.grade or args.out_graded or args.vectorize_out)
    explicit_psd_ops = bool(
        args.out or args.out_dir or args.composite_bg or args.plan or args.mask
        or args.review_dir or args.editable_masks or args.decontaminate
    )
    run_psd = explicit_psd_ops or not has_standalone_ops

    jobs = [(source, args.out or (args.out_dir or source.parent / "dist") / f"{source.stem}.psd")
            for source in args.sources]
    source_paths = {path.resolve() for path in [*args.sources, args.mask, args.plan] if path}
    if run_psd:
        resolved_outputs = {out.resolve() for _, out in jobs}
        if len(resolved_outputs) != len(jobs) or resolved_outputs & source_paths:
            parser.error("输出文件名重复或与原图、蒙版或方案路径相同。")
        if args.review_dir and batch and len({source.stem.casefold() for source in args.sources}) != len(jobs):
            parser.error("同名源图需要分批导出边缘核验图。")
        if args.review_dir and batch and any(path.resolve() in source_paths for source in args.sources
                                             for path in preview_paths(args.review_dir, source.stem, 1)):
            parser.error("核验图会覆盖批次原图，请另选核验目录。")
    records: list[dict[str, Any]] = []
    for source, output in jobs:
        meta: dict[str, Any] = {"source": str(source.resolve())}
        printed_paths: list[Path] = []
        if run_psd:
            if output.suffix.lower() != ".psd":
                parser.error("输出文件名需要以 .psd 结尾。")
            data = convert_image(
                source,
                plan=args.plan,
                mask_path=args.mask,
                review_dir=args.review_dir,
                editable_masks=args.editable_masks,
                engine=args.engine,
                fg_rect=args.fg_rect,
                metadata=meta,
                quiet=args.as_json,
                onnx_model=args.model,
                model_path=args.model_path,
                auto_download=args.auto_download,
            )
            output.parent.mkdir(parents=True, exist_ok=True)
            write_artifact(output, data)
            meta["psd"] = str(output.resolve())
            printed_paths.append(output.resolve())
            if args.decontaminate:
                meta["decontaminated"] = True
            if args.composite_bg and args.out_composite:
                src_img = load_image(source)
                comp_mask = read_mask(args.mask, src_img.size, (0, 0, src_img.width, src_img.height)) if args.mask else None
                subj_rgba = extract_subject_rgba(
                    src_img,
                    mask=comp_mask,
                    engine=meta.get("engine", args.engine) if meta.get("engine") in VALID_ENGINES else args.engine,
                    fg_rect=args.fg_rect,
                    decontaminate=True,
                    onnx_model=meta.get("onnx_model", args.model),
                    model_path=args.model_path,
                    auto_download=args.auto_download,
                )
                composed = composite_subject_on_scene(subj_rgba, args.composite_bg)
                comp_buf = BytesIO()
                composed.save(comp_buf, format="PNG")
                args.out_composite.parent.mkdir(parents=True, exist_ok=True)
                write_artifact(args.out_composite, comp_buf.getvalue())
                meta["composite_out"] = str(args.out_composite.resolve())
                meta["decontaminated"] = True
                printed_paths.append(args.out_composite.resolve())

        if args.smart_crop:
            tw, th = args.smart_crop
            crop_dest = args.out_crop or (source.parent / "dist" / f"{source.stem}-crop-{tw}x{th}.png")
            crop_res = smart_crop(source, tw, th, out_path=crop_dest)
            crop_report = {k: v for k, v in crop_res.items() if k != "image"}
            meta["smart_crop"] = crop_report
            if crop_report["out_path"]:
                meta["crop_out"] = crop_report["out_path"]
                printed_paths.append(Path(crop_report["out_path"]))

        if args.grade:
            grade_dest = args.out_graded or (source.parent / "dist" / f"{source.stem}-{args.grade}.png")
            grade_res = grade_studio_photo(
                source,
                preset=args.grade,
                palette_name=args.palette,
                grain=args.grain,
                auto_wb=not args.no_auto_wb,
                out_path=grade_dest,
            )
            grade_report = {k: v for k, v in grade_res.items() if k != "image"}
            meta["grade"] = grade_report
            if grade_report["out_path"]:
                meta["graded_out"] = grade_report["out_path"]
                printed_paths.append(Path(grade_report["out_path"]))

        if args.vectorize_out:
            vec_res = vectorize_image_to_svg(source, args.vectorize_out)
            meta["vectorize"] = vec_res
            meta["vectorize_out"] = vec_res["out_svg"]
            printed_paths.append(Path(vec_res["out_svg"]))

        records.append(meta)
        if not args.as_json:
            for p in printed_paths:
                print(p)
    if args.as_json:
        payload: dict[str, Any] = {
            "ok": True,
            "outputs": records,
        }
        if len(records) == 1:
            payload.update(records[0])
        elif any(r.get("engine") == "grabcut" for r in records):
            payload["engine"] = "grabcut"
            payload["note"] = GRABCUT_NOTE
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, ImportError, RuntimeError, ImageCms.PyCMSError) as exc:
        sys.exit(f"yf-image：{exc}")
