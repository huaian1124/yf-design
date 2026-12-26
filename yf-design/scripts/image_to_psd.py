from __future__ import annotations

import argparse
from dataclasses import dataclass
from functools import lru_cache
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageOps
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

from _common import configure_utf8_stdio
from poster import write_artifact
from psd_export import add_pixel_layer, encode_psd

Color = tuple[int, int, int]
Box = tuple[int, int, int, int]
GRAY_16_MODES = {"I", "I;16", "I;16B", "I;16L", "I;16N"}
RESERVED_NAMES = {"原图备份", "背景", "背景（修补）", "其余素材"}
GRABCUT_NOTE = "离线 GrabCut + Guided Filter 适合清晰背景主体，复杂发丝/半透明材质建议安装 rembg 或提供 --mask"
VALID_ENGINES = ("auto", "rembg", "grabcut")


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
) -> Image.Image:
    choice = str(engine or "auto").strip().lower()
    if choice not in VALID_ENGINES:
        raise ValueError(f"未知抠图引擎：{engine!r}，可选：{', '.join(VALID_ENGINES)}。")
    if choice == "grabcut":
        return grabcut_subject_mask(image, fg_rect=fg_rect)
    if choice == "auto" and not _rembg_available():
        return grabcut_subject_mask(image, fg_rect=fg_rect)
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
) -> Image.Image:
    """提取主体透明 RGBA，默认启用多尺度去色溢。"""
    if mask is None:
        if image.mode == "RGBA" and image.getchannel("A").getextrema()[0] < 255:
            alpha = image.getchannel("A")
        else:
            alpha = subject_mask(image, engine=engine, fg_rect=fg_rect)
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

    # 检测主体底部接地基线 y_base 与底缘有效支撑宽度 base_w（底部 6% 高度范围内不透明像素水平跨度）
    ys, xs = np.nonzero(subj_alpha >= 128)
    if ys.size > 0:
        local_bottom = int(ys.max())
        foot_band = ys >= max(0, local_bottom - max(2, int(round(new_h * 0.06))))
        foot_xs = xs[foot_band]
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

    # 三层真实商业棚拍台面椭圆物理阴影（近实远虚、严格水平贴地、纵向总延伸 <= 0.16 * base_w）
    # 1. 外围环境漫射底影（Ambient Floor Falloff）
    if ambient_shadow and s_op > 0.0:
        amb_layer = _draw_elliptical_shadow(
            center_x=cx + 0.06 * base_w,
            center_y=y_base + 0.025 * base_w,
            width=1.36 * base_w,
            height=max(18.0, 0.115 * base_w),
            blur_px=0.11 * base_w,
            opacity=0.10,
        )
        canvas = Image.alpha_composite(canvas, amb_layer)

        # 2. 中层柔化台面影（Soft Ground Shadow）
        soft_layer = _draw_elliptical_shadow(
            center_x=cx + 0.03 * base_w,
            center_y=y_base + 0.015 * base_w,
            width=1.14 * base_w,
            height=max(12.0, 0.075 * base_w),
            blur_px=0.065 * base_w,
            opacity=0.20,
        )
        canvas = Image.alpha_composite(canvas, soft_layer)

    # 3. 核心接触影（Contact AO，紧贴瓶底消除漂浮感）
    if contact_shadow and s_op > 0.0:
        contact_layer = _draw_elliptical_shadow(
            center_x=cx,
            center_y=y_base,
            width=0.94 * base_w,
            height=max(6.0, 0.035 * base_w),
            blur_px=0.022 * base_w,
            opacity=0.42,
        )
        canvas = Image.alpha_composite(canvas, contact_layer)

    # 3. Edge Light-Wrap（边缘环境光回渗）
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
            w_wrap = np.clip(ring_soft * lw, 0.0, 0.5)[..., None]
            subj_arr[sy0:sy1, sx0:sx1, :3] = (
                subj_arr[sy0:sy1, sx0:sx1, :3] * (1.0 - w_wrap) + bg_glow * w_wrap
            )
            placed = Image.fromarray(np.clip(np.rint(subj_arr), 0, 255).astype(np.uint8), mode="RGBA")

    fg_layer = Image.new("RGBA", (bg_w, bg_h), (0, 0, 0, 0))
    fg_layer.paste(placed, (paste_x, paste_y))
    return Image.alpha_composite(canvas, fg_layer)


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
) -> bytes:
    choice = str(engine or "auto").strip().lower()
    if choice not in VALID_ENGINES:
        raise ValueError(f"未知抠图引擎：{engine!r}，可选：{', '.join(VALID_ENGINES)}。")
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
                actual_engine = "rembg" if _rembg_available() else "grabcut"
            else:
                actual_engine = choice
            mask = subject_mask(original, engine=actual_engine, fg_rect=fg_rect)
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
        if actual_engine == "grabcut":
            metadata["note"] = GRABCUT_NOTE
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
    parser.add_argument("--engine", choices=VALID_ENGINES, default="auto",
                        help="主体抠图引擎：auto（优先 rembg，缺失时降级 grabcut）、rembg 或 grabcut")
    parser.add_argument("--fg-rect", type=parse_fg_rect, default=None,
                        help="可选：GrabCut 前景框选区域 x,y,w,h")
    parser.add_argument("--decontaminate", action="store_true",
                        help="对提取主体执行 PyMatting 多尺度前景去色溢")
    parser.add_argument("--composite-bg", type=str, default=None,
                        help="实景合成背景图片路径或 #RRGGBB 色值")
    parser.add_argument("--out-composite", type=Path, default=None,
                        help="带物理接触阴影的实景合成 PNG 输出路径")
    parser.add_argument("--json", dest="as_json", action="store_true",
                        help="以 JSON 输出导出路径、实际引擎、图层列表、画布尺寸与核验图路径")
    args = parser.parse_args()
    if args.as_json:
        configure_utf8_stdio()
    batch = len(args.sources) > 1
    if batch and (args.out or args.plan or args.mask or args.out_composite):
        parser.error("--out、--plan、--mask 和 --out-composite 适用于单个源文件。")
    if bool(args.composite_bg) != bool(args.out_composite):
        parser.error("--composite-bg 与 --out-composite 须同时指定。")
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
    records: list[dict[str, Any]] = []
    for source, output in jobs:
        if output.suffix.lower() != ".psd":
            parser.error("输出文件名需要以 .psd 结尾。")
        meta: dict[str, Any] = {}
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
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        write_artifact(output, data)
        meta["psd"] = str(output.resolve())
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
            )
            composed = composite_subject_on_scene(subj_rgba, args.composite_bg)
            comp_buf = BytesIO()
            composed.save(comp_buf, format="PNG")
            args.out_composite.parent.mkdir(parents=True, exist_ok=True)
            write_artifact(args.out_composite, comp_buf.getvalue())
            meta["composite_out"] = str(args.out_composite.resolve())
            meta["decontaminated"] = True
        records.append(meta)
        if not args.as_json:
            print(output.resolve())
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
