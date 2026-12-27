"""yf-design 感知视觉回归比对引擎（零新增依赖：纯 NumPy + OpenCV + Pillow）。

对标 mapbox/pixelmatch 思想，提供：
1. 真实 CIE Lab ΔE76 感知色差（精确还原 L*∈[0,100]、a*/b*∈[-128,127] 标度）；
2. 纯 NumPy 向量化 3×3 邻域抗锯齿边缘识别与忽略（区分平滑抗锯齿边与硬回归差异）；
3. 11×11 高斯窗亮度结构相似度 SSIM（完全相同图像严格等于 1.0）；
4. 高辨识差异热力图 PNG（柔化灰底 + 品红硬差异 + 琥珀抗锯齿提示 + 底部深色指标条与图例）。
"""
from __future__ import annotations

import argparse
from datetime import datetime
import difflib
import html
import json
import os
from pathlib import Path
import re
import shutil
import sys
from typing import Any
from urllib.parse import quote

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

_RASTER_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_SKIP_DIR_NAMES: frozenset[str] = frozenset({"_tmp", "__pycache__", "_visual_diffs"})

# 差异热力图高对比语义色（品红硬差异 / 琥珀抗锯齿 / 浅灰无差异）
_DIFF_MAGENTA_RGB = np.array([232.0, 28.0, 107.0], dtype=np.float32)  # #E81C6B
_AA_AMBER_RGB = np.array([245.0, 176.0, 48.0], dtype=np.float32)  # #F5B030
_PAD_CANVAS_RGB = (244, 242, 238)

# 8 邻域位移表（跳过中心点）
_NEIGHBOR_OFFSETS: tuple[tuple[int, int], ...] = (
    (-1, -1), (-1, 0), (-1, 1),
    (0, -1),           (0, 1),
    (1, -1),  (1, 0),  (1, 1),
)


def _load_rgb_image(path: Path) -> Image.Image:
    """加载图像并统一转为 RGB（透明通道合成至白底，避免隐藏透明像素干扰色差）。"""
    with Image.open(path) as img:
        img.load()
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.getchannel("A"))
            return bg
        return img.convert("RGB")


def _align_images(
    before_img: Image.Image,
    after_img: Image.Image,
    resize_mode: str,
) -> tuple[Image.Image, Image.Image, bool]:
    """尺寸不一致时按 pad 或 resize 模式对齐两张图像。"""
    if before_img.size == after_img.size:
        return before_img, after_img, False

    if resize_mode == "pad":
        max_w = max(before_img.width, after_img.width)
        max_h = max(before_img.height, after_img.height)
        b_canvas = Image.new("RGB", (max_w, max_h), _PAD_CANVAS_RGB)
        a_canvas = Image.new("RGB", (max_w, max_h), _PAD_CANVAS_RGB)
        b_canvas.paste(before_img, (0, 0))
        a_canvas.paste(after_img, (0, 0))
        return b_canvas, a_canvas, True

    # resize 模式：使用高质量 LANCZOS 将 after 对齐至 before 尺寸
    a_resized = after_img.resize(before_img.size, Image.Resampling.LANCZOS)
    return before_img, a_resized, True


def _compute_delta_e76(rgb1: np.ndarray, rgb2: np.ndarray) -> np.ndarray:
    """计算逐像素真实 CIE Lab ΔE76 感知色差。"""
    lab1 = cv2.cvtColor(rgb1, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab2 = cv2.cvtColor(rgb2, cv2.COLOR_RGB2LAB).astype(np.float32)
    # 精确还原 CIE Lab 标度：L* = L * 100 / 255, a* = a - 128, b* = b - 128
    l1 = lab1[..., 0] * (100.0 / 255.0)
    a1 = lab1[..., 1] - 128.0
    b1 = lab1[..., 2] - 128.0
    l2 = lab2[..., 0] * (100.0 / 255.0)
    a2 = lab2[..., 1] - 128.0
    b2 = lab2[..., 2] - 128.0
    dl = l1 - l2
    da = a1 - a2
    db = b1 - b2
    return np.sqrt(dl * dl + da * da + db * db)


def _compute_luminance(rgb: np.ndarray) -> np.ndarray:
    """计算标准 BT.601 亮度通道 Y（float64，范围 0..255）。"""
    arr = rgb.astype(np.float64)
    return 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]


def _compute_windowed_ssim(y1: np.ndarray, y2: np.ndarray) -> float:
    """基于亮度通道 Y 与 11×11 高斯窗（sigma=1.5）计算结构相似度 SSIM。"""
    if np.array_equal(y1, y2):
        return 1.0

    h, w = y1.shape
    if h < 2 or w < 2:
        c1 = (0.01 * 255.0) ** 2
        c2 = (0.03 * 255.0) ** 2
        mu1, mu2 = float(np.mean(y1)), float(np.mean(y2))
        v1, v2 = float(np.var(y1)), float(np.var(y2))
        cov = float(np.mean((y1 - mu1) * (y2 - mu2)))
        val = ((2.0 * mu1 * mu2 + c1) * (2.0 * cov + c2)) / (
            (mu1 * mu1 + mu2 * mu2 + c1) * (v1 + v2 + c2)
        )
        return float(np.clip(val, -1.0, 1.0))

    c1 = (0.01 * 255.0) ** 2
    c2 = (0.03 * 255.0) ** 2
    border = cv2.BORDER_REFLECT

    mu1 = cv2.GaussianBlur(y1, (11, 11), 1.5, borderType=border)
    mu2 = cv2.GaussianBlur(y2, (11, 11), 1.5, borderType=border)
    mu1_sq = mu1 * mu1
    mu2_sq = mu2 * mu2
    mu1_mu2 = mu1 * mu2

    sigma1_sq = np.maximum(0.0, cv2.GaussianBlur(y1 * y1, (11, 11), 1.5, borderType=border) - mu1_sq)
    sigma2_sq = np.maximum(0.0, cv2.GaussianBlur(y2 * y2, (11, 11), 1.5, borderType=border) - mu2_sq)
    sigma12 = cv2.GaussianBlur(y1 * y2, (11, 11), 1.5, borderType=border) - mu1_mu2

    num = (2.0 * mu1_mu2 + c1) * (2.0 * sigma12 + c2)
    den = (mu1_sq + mu2_sq + c1) * (sigma1_sq + sigma2_sq + c2)
    ssim_map = num / den
    return float(np.clip(np.mean(ssim_map), -1.0, 1.0))


def _detect_aa_in_single_image(y_f32: np.ndarray) -> np.ndarray:
    """在单张亮度图上执行纯 NumPy 向量化 3×3 邻域抗锯齿边缘检测（参考 pixelmatch 思想）。

    判定逻辑：
    - 中心像素 8 邻域中同色/近同色像素不超过 2 个（排除纯色块内部）；
    - 8 邻域中同时存在显著更暗与显著更亮像素（处于明暗过渡坡面，非局部极值点）且梯度足够强；
    - 暗侧与亮侧邻域中均存在平滑同色兄弟像素（周边至少 3 个近同色邻居，排除孤立噪点）。
    """
    h, w = y_f32.shape
    if h < 3 or w < 3:
        return np.zeros((h, w), dtype=bool)

    yp = np.pad(y_f32, 1, mode="edge")
    nbrs = np.empty((8, h, w), dtype=np.float32)
    for k, (dy, dx) in enumerate(_NEIGHBOR_OFFSETS):
        nbrs[k] = yp[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w]

    deltas = nbrs - y_f32[None, :, :]
    # 统计近同色邻居数量（差值 <= 1.0 亮度级）
    zeroes = np.sum(np.abs(deltas) <= 1.0, axis=0)
    # 平滑区域兄弟像素掩码：自身 8 邻域中至少有 3 个近同色邻居
    smooth_sibling = zeroes >= 3

    min_delta = np.min(deltas, axis=0)
    max_delta = np.max(deltas, axis=0)

    # 处于高梯度边缘过渡坡面（排除纯色块内部 zeroes > 2 与非过渡极值边）
    on_gradient_ramp = (
        (zeroes <= 2)
        & (min_delta < -1.0)
        & (max_delta > 1.0)
        & ((max_delta - min_delta) >= 8.0)
    )

    # 检查暗侧或亮侧邻域中是否存在平滑同色兄弟像素（对标 pixelmatch：多像素宽抗锯齿过渡坡面任一侧毗邻纯色区即成立）
    sp = np.pad(smooth_sibling, 1, mode="edge")
    sib_nbrs = np.empty((8, h, w), dtype=bool)
    for k, (dy, dx) in enumerate(_NEIGHBOR_OFFSETS):
        sib_nbrs[k] = sp[1 + dy : 1 + dy + h, 1 + dx : 1 + dx + w]

    has_dark_sibling = np.any(sib_nbrs & (deltas < -1.0), axis=0)
    has_light_sibling = np.any(sib_nbrs & (deltas > 1.0), axis=0)

    return on_gradient_ramp & (has_dark_sibling | has_light_sibling)


def _detect_antialiasing_mask(
    y1: np.ndarray,
    y2: np.ndarray,
    cand_mask: np.ndarray,
) -> np.ndarray:
    """在候选色差掩码上识别属于抗锯齿边缘的像素（双向检查 before/after 边缘坡面）。"""
    if not np.any(cand_mask):
        return np.zeros_like(cand_mask, dtype=bool)
    y1_f32 = y1.astype(np.float32)
    y2_f32 = y2.astype(np.float32)
    aa1 = _detect_aa_in_single_image(y1_f32)
    aa2 = _detect_aa_in_single_image(y2_f32)
    return cand_mask & (aa1 | aa2)


def _load_latin_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """加载清晰无衬线英文字体用于热力图底部状态条（纯 ASCII 确保零方块乱码）。"""
    candidates = (
        "segoeui.ttf",
        "arial.ttf",
        "DejaVuSans.ttf",
        "LiberationSans-Regular.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    )
    for name in candidates:
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


def _format_diff_pct_label(diff_pixels: int, diff_pct: float) -> str:
    """格式化差异像素占比文本，妥善处理极小非零占比。"""
    if diff_pixels > 0 and diff_pct < 0.01:
        return "<0.01%"
    return f"{diff_pct:.2f}%"


def _render_heatmap_png(
    after_rgb: np.ndarray,
    delta_e: np.ndarray,
    diff_mask: np.ndarray,
    aa_mask: np.ndarray,
    *,
    out_path: Path,
    ok: bool,
    ssim: float,
    diff_pixels: int,
    diff_pct: float,
    delta_e_p95: float,
    aa_pixels: int,
    delta_e_threshold: float,
    ignore_antialiasing: bool,
) -> Path:
    """生成高辨识差异热力图 PNG（柔化灰底 + 品红硬差异 + 琥珀抗锯齿提示 + 底部深色指标条）。"""
    h, w, _ = after_rgb.shape

    # 1. 柔化去饱和浅灰底图：保留结构清晰可定位，同时让品红与琥珀高亮醒目
    gray = (
        0.299 * after_rgb[..., 0].astype(np.float32)
        + 0.587 * after_rgb[..., 1].astype(np.float32)
        + 0.114 * after_rgb[..., 2].astype(np.float32)
    )
    soft_gray = 255.0 - (255.0 - gray) * 0.36
    canvas = np.stack([soft_gray, soft_gray, soft_gray], axis=-1)

    # 2. 被忽略的抗锯齿像素以柔和琥珀 #F5B030 轻微提示
    if ignore_antialiasing and np.any(aa_mask):
        aa_alpha = 0.62
        canvas[aa_mask] = (
            canvas[aa_mask] * (1.0 - aa_alpha) + _AA_AMBER_RGB * aa_alpha
        )

    # 3. 硬差异像素以高对比品红洋红 #E81C6B 随 ΔE 强度渐变叠加高亮
    if np.any(diff_mask):
        de_vals = delta_e[diff_mask]
        strength = np.clip((de_vals - float(delta_e_threshold)) / 24.0, 0.0, 1.0)
        alpha = (0.55 + 0.45 * strength)[:, None]
        canvas[diff_mask] = (
            canvas[diff_mask] * (1.0 - alpha) + _DIFF_MAGENTA_RGB * alpha
        )

    body_img = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), mode="RGB")

    # 4. 拼接底部深色指标状态条（纯英文/数字，自适应字号防裁切防重叠）
    status_word = "PASS" if ok else "FAIL"
    pct_label = _format_diff_pct_label(diff_pixels, diff_pct)
    line1 = (
        f"DIFF {status_word} | SSIM {ssim:.4f} | "
        f"DIFF {pct_label} ({diff_pixels:,} px) | "
        f"dE P95 {delta_e_p95:.1f} | AA {aa_pixels:,} px"
    )
    thresh_str = f"{delta_e_threshold:g}"
    legend_items = [
        ((184, 189, 198), "SAME"),
        ((245, 176, 48), "AA IGNORED"),
        ((232, 28, 107), f"DIFF >{thresh_str} dE"),
    ]

    pad_x = max(10, min(18, w // 24))
    avail_w = max(120, w - pad_x * 2)
    probe_img = Image.new("RGB", (max(w, 160), 100), (22, 24, 29))
    probe_draw = ImageDraw.Draw(probe_img)

    # 自适应主行字号（不裁切不重叠）
    font_size = max(10, min(15, w // 48))
    font1 = _load_latin_font(font_size)
    while font_size > 8 and probe_draw.textlength(line1, font=font1) > avail_w:
        font_size -= 1
        font1 = _load_latin_font(font_size)

    # 若极窄宽度下仍超出，采用紧凑指标文案保证零裁切
    if probe_draw.textlength(line1, font=font1) > avail_w:
        line1 = f"{status_word} | SSIM {ssim:.4f} | {pct_label} | dE {delta_e_p95:.1f} | AA {aa_pixels}"
        while font_size > 8 and probe_draw.textlength(line1, font=font1) > avail_w:
            font_size -= 1
            font1 = _load_latin_font(font_size)

    legend_size = max(8, font_size - 1)
    font2 = _load_latin_font(legend_size)
    swatch_sz = max(8, legend_size - 1)
    gap_after_swatch = 5
    gap_between_items = 16

    def _measure_legend(fnt: ImageFont.FreeTypeFont | ImageFont.ImageFont, sw: int, gap: int) -> float:
        total = 0.0
        for idx_l, (_, lbl) in enumerate(legend_items):
            if idx_l > 0:
                total += gap
            total += sw + gap_after_swatch + probe_draw.textlength(lbl, font=fnt)
        return total

    while legend_size > 8 and _measure_legend(font2, swatch_sz, gap_between_items) > avail_w:
        legend_size -= 1
        swatch_sz = max(7, legend_size - 1)
        gap_between_items = max(8, gap_between_items - 2)
        font2 = _load_latin_font(legend_size)

    b1 = probe_draw.textbbox((0, 0), line1, font=font1)
    h1 = max(12, b1[3] - b1[1])
    b2 = probe_draw.textbbox((0, 0), "DIFF >2.3 dE", font=font2)
    h2 = max(11, b2[3] - b2[1])
    row_gap = 7
    pad_y = 9
    bar_h = pad_y * 2 + h1 + row_gap + h2 + 2

    out_img = Image.new("RGB", (w, h + bar_h), (22, 24, 29))
    out_img.paste(body_img, (0, 0))
    draw = ImageDraw.Draw(out_img)

    # 状态条顶部分隔线
    draw.line([(0, h), (w, h)], fill=(52, 58, 70), width=1)

    # 第 1 行：状态词高亮（PASS 柔和绿 / FAIL 醒目品红）+ 其余指标纯白
    y1_pos = h + pad_y
    prefix = f"DIFF {status_word}"
    if line1.startswith(prefix):
        status_color = (74, 210, 149) if ok else (255, 92, 148)
        draw.text((pad_x, y1_pos), prefix, fill=status_color, font=font1)
        rest_x = pad_x + draw.textlength(prefix, font=font1)
        draw.text((rest_x, y1_pos), line1[len(prefix):], fill=(242, 244, 248), font=font1)
    else:
        draw.text((pad_x, y1_pos), line1, fill=(242, 244, 248), font=font1)

    # 第 2 行：色标图例（按真实文本宽度排布，零重叠）
    y2_pos = y1_pos + h1 + row_gap
    cursor_x = float(pad_x)
    for color_rgb, lbl in legend_items:
        sw_top = y2_pos + max(0, (h2 - swatch_sz) // 2)
        draw.rectangle(
            [cursor_x, sw_top, cursor_x + swatch_sz, sw_top + swatch_sz],
            fill=color_rgb,
            outline=(90, 96, 110),
        )
        cursor_x += swatch_sz + gap_after_swatch
        draw.text((cursor_x, y2_pos), lbl, fill=(208, 213, 222), font=font2)
        cursor_x += draw.textlength(lbl, font=font2) + gap_between_items

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_img.save(out_path, format="PNG")
    return out_path


def compare_images(
    before_path: Path | str,
    after_path: Path | str,
    *,
    out_heatmap: Path | str | None = None,
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    resize_mode: str = "pad",
) -> dict[str, Any]:
    """执行感知像素级视觉回归比对，返回结构化指标并按需输出差异热力图 PNG。"""
    b_path = Path(before_path)
    a_path = Path(after_path)
    if not b_path.is_file():
        raise FileNotFoundError(f"基准图像不存在：{b_path}")
    if not a_path.is_file():
        raise FileNotFoundError(f"对比图像不存在：{a_path}")
    if resize_mode not in ("pad", "resize"):
        raise ValueError(f"不支持的 resize_mode：{resize_mode!r}，仅允许 'pad' 或 'resize'")
    if delta_e_threshold <= 0:
        raise ValueError(f"delta_e_threshold 必须大于 0，当前为 {delta_e_threshold}")
    if not (0.0 <= max_diff_ratio <= 1.0):
        raise ValueError(f"max_diff_ratio 必须在 [0.0, 1.0] 范围内，当前为 {max_diff_ratio}")

    before_raw = _load_rgb_image(b_path)
    after_raw = _load_rgb_image(a_path)
    before_size = [int(before_raw.width), int(before_raw.height)]
    after_size = [int(after_raw.width), int(after_raw.height)]

    before_aligned, after_aligned, size_mismatch = _align_images(before_raw, after_raw, resize_mode)
    arr1 = np.asarray(before_aligned, dtype=np.uint8)
    arr2 = np.asarray(after_aligned, dtype=np.uint8)

    total_pixels = int(arr1.shape[0] * arr1.shape[1])
    delta_e = _compute_delta_e76(arr1, arr2)
    y1 = _compute_luminance(arr1)
    y2 = _compute_luminance(arr2)
    ssim_val = _compute_windowed_ssim(y1, y2)

    cand_mask = delta_e > float(delta_e_threshold)
    aa_mask = _detect_antialiasing_mask(y1, y2, cand_mask)
    aa_pixels = int(np.count_nonzero(aa_mask))

    if ignore_antialiasing:
        diff_mask = cand_mask & (~aa_mask)
    else:
        diff_mask = cand_mask

    diff_pixels = int(np.count_nonzero(diff_mask))
    diff_ratio = (diff_pixels / total_pixels) if total_pixels > 0 else 0.0
    diff_pct = diff_ratio * 100.0
    ok = bool(diff_ratio <= float(max_diff_ratio))

    delta_e_mean = float(np.mean(delta_e)) if total_pixels > 0 else 0.0
    delta_e_p95 = float(np.percentile(delta_e, 95)) if total_pixels > 0 else 0.0
    delta_e_max = float(np.max(delta_e)) if total_pixels > 0 else 0.0

    heatmap_str: str | None = None
    if out_heatmap is not None:
        hm_path = _render_heatmap_png(
            arr2,
            delta_e,
            diff_mask,
            aa_mask,
            out_path=Path(out_heatmap),
            ok=ok,
            ssim=ssim_val,
            diff_pixels=diff_pixels,
            diff_pct=diff_pct,
            delta_e_p95=delta_e_p95,
            aa_pixels=aa_pixels,
            delta_e_threshold=float(delta_e_threshold),
            ignore_antialiasing=bool(ignore_antialiasing),
        )
        heatmap_str = str(hm_path.resolve())

    return {
        "ok": ok,
        "ssim": round(ssim_val, 4),
        "delta_e_mean": round(delta_e_mean, 4),
        "delta_e_p95": round(delta_e_p95, 4),
        "delta_e_max": round(delta_e_max, 4),
        "diff_pixels": diff_pixels,
        "aa_pixels": aa_pixels,
        "total_pixels": total_pixels,
        "diff_ratio": round(diff_ratio, 6),
        "diff_pct": round(diff_pct, 4),
        "before_size": before_size,
        "after_size": after_size,
        "size_mismatch": size_mismatch,
        "max_diff_ratio": float(max_diff_ratio),
        "delta_e_threshold": float(delta_e_threshold),
        "ignore_antialiasing": bool(ignore_antialiasing),
        "heatmap_path": heatmap_str,
    }


def _scan_raster_tree(root: Path, *, exclude_dir: Path | None = None) -> dict[str, Path]:
    """递归扫描目录内全部位图文件（忽略隐藏目录、_tmp 与输出目录本身），返回 POSIX 相对路径映射。"""
    root_res = root.resolve()
    excl_res = exclude_dir.resolve() if exclude_dir is not None else None
    found: dict[str, Path] = {}
    if not root_res.is_dir():
        return found

    for dirpath, dirnames, filenames in os.walk(root_res):
        cur = Path(dirpath).resolve()
        kept_dirs: list[str] = []
        for d in sorted(dirnames):
            if d.startswith(".") or d in _SKIP_DIR_NAMES:
                continue
            cand = (cur / d).resolve()
            if excl_res is not None and (cand == excl_res or excl_res in cand.parents):
                continue
            kept_dirs.append(d)
        dirnames[:] = kept_dirs

        for fname in sorted(filenames):
            if fname.startswith("."):
                continue
            fpath = cur / fname
            if fpath.suffix.lower() not in _RASTER_EXTS:
                continue
            rel = fpath.relative_to(root_res).as_posix()
            found[rel] = fpath
    return found


def _safe_item_slug(idx: int, rel_path: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", rel_path).strip("._-")
    if not stem:
        stem = "image"
    return f"{idx:03d}_{stem[:48]}"


def _css_var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _render_regression_report_html(
    *,
    title: str,
    baseline_dir: Path,
    current_dir: Path,
    summary: dict[str, Any],
    items: list[dict[str, Any]],
    palette_name: str,
    delta_e_threshold: float,
    max_diff_ratio: float,
) -> str:
    """生成零 CDN、浅/深双模式、全无障碍且通过 ui_audit 零误差门禁的交互式视觉回归测试套件看板。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    # AAA (>=7:1) 且红绿色盲可分（protanopia/deuteranopia ΔE >= 8.0）的语义状态色，零 Tailwind 脏色
    light_vars.update({
        "--pass-bg": "#E3F3F7",
        "--pass-fg": "#0A4A63",
        "--fail-bg": "#FCEAE7",
        "--fail-fg": "#8C1D18",
        "--added-bg": "#EAEBF9",
        "--added-fg": "#262A78",
        "--missing-bg": "#FBF1DF",
        "--missing-fg": "#6E3B07",
    })
    dark_vars.update({
        "--pass-bg": "#0D2C36",
        "--pass-fg": "#A8E6F7",
        "--fail-bg": "#3D1715",
        "--fail-fg": "#FFC2BC",
        "--added-bg": "#1A1E40",
        "--added-fg": "#C5CCFF",
        "--missing-bg": "#38250B",
        "--missing-fg": "#FFD89E",
    })

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_base = html.escape(baseline_dir.name or str(baseline_dir))
    esc_curr = html.escape(current_dir.name or str(current_dir))
    esc_pal = html.escape(palette_name)

    cards_html_parts: list[str] = []
    for idx, it in enumerate(items):
        status = str(it["status"])
        status_cls = f"status-{status.lower()}"
        rel_path = str(it["rel_path"])
        esc_rel = html.escape(rel_path)
        esc_rel_attr = html.escape(rel_path, quote=True)

        if status in ("PASS", "FAIL"):
            ssim_str = f"{float(it['ssim']):.4f}"
            de_p95_str = f"{float(it['delta_e_p95']):.2f}"
            pct_str = _format_diff_pct_label(int(it["diff_pixels"]), float(it["diff_pct"]))
            metrics_html = (
                '<div class="metric-row" aria-label="回归量化指标">'
                f'<span class="metric-pill">SSIM {ssim_str}</span>'
                f'<span class="metric-pill">ΔE P95 {de_p95_str}</span>'
                f'<span class="metric-pill">差异占比 {html.escape(pct_str)}</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(it["baseline_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            c_src = html.escape(quote(str(it["current_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            h_src = html.escape(quote(str(it["heatmap_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            default_view = "diff" if status == "FAIL" else "side"
            sel_side = "true" if default_view == "side" else "false"
            sel_diff = "true" if default_view == "diff" else "false"
            sel_slider = "true" if default_view == "slider" else "false"
            hid_side = "" if default_view == "side" else " hidden"
            hid_diff = "" if default_view == "diff" else " hidden"
            hid_slider = "" if default_view == "slider" else " hidden"
            slider_id = f"vr-slider-{idx}"
            views_html = (
                f'<div class="view-tabs" role="tablist" aria-label="视图切换：{esc_rel_attr}">'
                f'<button type="button" class="view-tab" role="tab" data-view="side" aria-selected="{sel_side}">并排对照</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="diff" aria-selected="{sel_diff}">差异热力图</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="slider" aria-selected="{sel_slider}">滑块对比</button>'
                "</div>"
                f'<div class="view-panel" data-panel="side"{hid_side}>'
                '  <div class="sbs-grid">'
                f'    <figure class="img-box"><figcaption>基线图像 (Baseline)</figcaption><img src="{b_src}" alt="基线图像：{esc_rel_attr}" loading="lazy"></figure>'
                f'    <figure class="img-box"><figcaption>当前图像 (Current)</figcaption><img src="{c_src}" alt="当前图像：{esc_rel_attr}" loading="lazy"></figure>'
                "  </div>"
                "</div>"
                f'<div class="view-panel" data-panel="diff"{hid_diff}>'
                f'  <figure class="img-box"><figcaption>感知差异热力图 (CIE Lab ΔE)</figcaption><img src="{h_src}" alt="差异热力图：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
                f'<div class="view-panel" data-panel="slider"{hid_slider}>'
                '  <div class="slider-stage" style="--pos: 50%;">'
                f'    <img class="slider-base" src="{b_src}" alt="滑块基线图像：{esc_rel_attr}" loading="lazy">'
                f'    <img class="slider-over" src="{c_src}" alt="滑块当前图像：{esc_rel_attr}" loading="lazy">'
                '    <div class="slider-divider" aria-hidden="true"></div>'
                "  </div>"
                '  <div class="slider-ctrl">'
                f'    <label for="{slider_id}">拖动滑块对比基线与当前</label>'
                f'    <input id="{slider_id}" class="slider-input" type="range" min="0" max="100" value="50" aria-label="拖动对比基线与当前图像：{esc_rel_attr}">'
                "  </div>"
                "</div>"
            )
        elif status == "ADDED":
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">仅当前目录新增</span>'
                "</div>"
            )
            c_src = html.escape(quote(str(it["current_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>新增图像（基线目录尚无此文件）</figcaption><img src="{c_src}" alt="新增当前图像：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
            )
        else:
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">当前目录缺失（阻断）</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(it["baseline_asset"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>缺失图像（仅基线目录存在）</figcaption><img src="{b_src}" alt="缺失基线图像：{esc_rel_attr}" loading="lazy"></figure>'
                "</div>"
            )

        cards_html_parts.append(
            f'<article class="vr-card" data-status="{status}">'
            '  <div class="card-head">'
            f'    <h3 class="card-path" title="{esc_rel_attr}">{esc_rel}</h3>'
            f'    <span class="status-badge {status_cls}">{status}</span>'
            "  </div>"
            f"  {metrics_html}"
            f"  {views_html}"
            "</article>"
        )

    cards_block = "\n".join(cards_html_parts) if cards_html_parts else '<p class="empty-note">当前对比目录未发现位图文件。</p>'
    overall_badge = "PASS" if summary["failed"] == 0 and summary["missing"] == 0 else "FAIL"
    overall_cls = "status-pass" if overall_badge == "PASS" else "status-fail"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.5rem, 3vw, 2.125rem);
  line-height: 1.2;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.ctrl-btn, .filter-btn, .view-tab {{
  appearance: none;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  padding: 8px 14px;
  border-radius: 999px;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.ctrl-btn:hover, .filter-btn:hover, .view-tab:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible, .filter-btn:focus-visible, .view-tab:focus-visible, .slider-input:focus-visible {{
  outline: 2px solid var(--accent);
  outline-offset: 2px;
}}
.filter-btn[aria-pressed="true"], .view-tab[aria-selected="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}}
.kpi-label {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.kpi-value {{
  font-size: 1.5rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
  line-height: 1.2;
}}
.kpi-sub {{
  font-size: 0.8125rem;
  font-variant-numeric: tabular-nums;
  color: var(--fg-sec);
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 24px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0 0 16px;
}}
h2 {{
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.vr-grid {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
}}
.vr-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.vr-card[hidden], .view-panel[hidden] {{
  display: none;
}}
.card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 10px;
}}
.card-path {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  font-family: var(--font-mono);
  color: var(--fg);
  overflow-wrap: anywhere;
  min-width: 0;
  flex: 1 1 200px;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.2;
  white-space: nowrap;
  border: 1px solid currentColor;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-added {{
  background-color: var(--added-bg);
  color: var(--added-fg);
}}
.status-missing {{
  background-color: var(--missing-bg);
  color: var(--missing-fg);
}}
.metric-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.metric-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}}
.view-tabs {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.sbs-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}}
.img-box {{
  margin: 0;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}}
.img-box figcaption {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.img-box img {{
  display: block;
  width: auto;
  max-width: 100%;
  max-height: 440px;
  height: auto;
  object-fit: contain;
  margin: 0 auto;
  border-radius: 6px;
}}
.slider-stage {{
  position: relative;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.slider-base {{
  display: block;
  width: 100%;
  max-height: 440px;
  height: auto;
  object-fit: contain;
}}
.slider-over {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  clip-path: inset(0 calc(100% - var(--pos, 50%)) 0 0);
}}
.slider-divider {{
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--pos, 50%);
  width: 2px;
  background-color: var(--accent);
  pointer-events: none;
}}
.slider-ctrl {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}}
.slider-ctrl label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.slider-input {{
  flex: 1 1 160px;
  min-width: 0;
}}
.empty-note {{
  padding: 28px 16px;
  text-align: center;
  border: 1px dashed var(--border-strong);
  border-radius: 12px;
  color: var(--fg-sec);
}}
.report-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
@media (max-width: 760px) {{
  .kpi-strip {{
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }}
}}
@media (max-width: 640px) {{
  .shell {{
    padding: 14px 12px 32px;
  }}
  .sbs-grid {{
    grid-template-columns: 1fr;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN VISUAL REGRESSION SUITE</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">基线：{esc_base} · 当前：{esc_curr} · 色板：{esc_pal} · 阈值 ΔE&gt;{delta_e_threshold:g} / 最大差异 {max_diff_ratio * 100:.2f}% · {generated_at}</p>
    </div>
    <div class="controls" role="group" aria-label="主题与状态控制">
      <span class="status-badge {overall_cls}">套件结果 {overall_badge}</span>
      <button type="button" class="ctrl-btn" id="btn-theme" aria-pressed="false">切换浅/深模式</button>
    </div>
  </header>

  <section class="kpi-strip" aria-label="回归汇总指标">
    <div class="kpi-card">
      <span class="kpi-label">总计图像</span>
      <span class="kpi-value">{summary["total"]}</span>
      <span class="kpi-sub">平均 SSIM {summary["avg_ssim"]:.4f}</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">通过 PASS</span>
      <span class="kpi-value">{summary["passed"]}</span>
      <span class="kpi-sub">通过率 {summary["pass_rate"]:.1f}%</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">失败 FAIL</span>
      <span class="kpi-value">{summary["failed"]}</span>
      <span class="kpi-sub">超阈值像素回归</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">新增 ADDED</span>
      <span class="kpi-value">{summary["added"]}</span>
      <span class="kpi-sub">仅当前目录存在</span>
    </div>
    <div class="kpi-card">
      <span class="kpi-label">缺失 MISSING</span>
      <span class="kpi-value">{summary["missing"]}</span>
      <span class="kpi-sub">阻断项</span>
    </div>
  </section>

  <nav class="filter-bar" aria-label="回归状态筛选">
    <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">全部 ({summary["total"]})</button>
    <button type="button" class="filter-btn" data-filter="FAIL" aria-pressed="false">仅失败 FAIL ({summary["failed"]})</button>
    <button type="button" class="filter-btn" data-filter="PASS" aria-pressed="false">通过 PASS ({summary["passed"]})</button>
    <button type="button" class="filter-btn" data-filter="ADDED" aria-pressed="false">新增 ADDED ({summary["added"]})</button>
    <button type="button" class="filter-btn" data-filter="MISSING" aria-pressed="false">缺失 MISSING ({summary["missing"]})</button>
  </nav>

  <main id="regression-main">
    <div class="section-head">
      <h2>逐项视觉回归明细</h2>
    </div>
    <div class="vr-grid" id="vr-grid">
      {cards_block}
    </div>
  </main>

  <footer class="report-footer">
    由 yf-design visual_diff 目录级回归套件生成 · 全离线零外部依赖 · 平均 SSIM {summary["avg_ssim"]:.4f}
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  if (themeBtn) {{
    themeBtn.addEventListener("click", function () {{
      const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      const cur = root.dataset.theme || (prefersDark ? "dark" : "light");
      const nxt = cur === "dark" ? "light" : "dark";
      root.dataset.theme = nxt;
      themeBtn.setAttribute("aria-pressed", String(nxt === "dark"));
    }});
  }}

  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const cards = Array.from(document.querySelectorAll(".vr-card"));
  filterBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      const target = btn.getAttribute("data-filter") || "all";
      filterBtns.forEach(function (b) {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
      cards.forEach(function (card) {{
        const st = card.getAttribute("data-status") || "";
        card.hidden = target !== "all" && st !== target;
      }});
    }});
  }});

  cards.forEach(function (card) {{
    const tabs = Array.from(card.querySelectorAll(".view-tab"));
    const panels = Array.from(card.querySelectorAll(".view-panel"));
    tabs.forEach(function (tab) {{
      tab.addEventListener("click", function () {{
        const v = tab.getAttribute("data-view");
        tabs.forEach(function (t) {{
          t.setAttribute("aria-selected", String(t === tab));
        }});
        panels.forEach(function (p) {{
          p.hidden = p.getAttribute("data-panel") !== v;
        }});
      }});
    }});
    const slider = card.querySelector(".slider-input");
    const stage = card.querySelector(".slider-stage");
    if (slider && stage) {{
      slider.addEventListener("input", function () {{
        stage.style.setProperty("--pos", slider.value + "%");
      }});
    }}
  }});
}})();
</script>
</body>
</html>
"""


def compare_directories(
    baseline_dir: Path | str,
    current_dir: Path | str,
    out_dir: Path | str,
    *,
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    resize_mode: str = "pad",
    update_baseline: bool = False,
    palette_name: str = "warm-editorial",
    title: str = "视觉回归测试套件报告",
) -> dict[str, Any]:
    """目录级黄金基线视觉回归测试套件：递归配对、分类 PASS/FAIL/ADDED/MISSING、生成热力图与双模式离线看板。"""
    base_root = Path(baseline_dir).resolve()
    curr_root = Path(current_dir).resolve()
    out_root = Path(out_dir).resolve()
    if not base_root.is_dir():
        raise FileNotFoundError(f"基线目录不存在：{base_root}")
    if not curr_root.is_dir():
        raise FileNotFoundError(f"当前目录不存在：{curr_root}")

    heatmaps_dir = out_root / "heatmaps"
    assets_dir = out_root / "assets"
    heatmaps_dir.mkdir(parents=True, exist_ok=True)
    assets_dir.mkdir(parents=True, exist_ok=True)

    base_map = _scan_raster_tree(base_root, exclude_dir=out_root)
    curr_map = _scan_raster_tree(curr_root, exclude_dir=out_root)
    all_keys = sorted(set(base_map.keys()) | set(curr_map.keys()))

    items: list[dict[str, Any]] = []
    updated_files: list[str] = []

    for idx, rel in enumerate(all_keys):
        slug = _safe_item_slug(idx, rel)
        b_path = base_map.get(rel)
        c_path = curr_map.get(rel)

        baseline_asset: str | None = None
        current_asset: str | None = None
        if b_path is not None:
            b_dst = assets_dir / f"{slug}_baseline{b_path.suffix.lower()}"
            shutil.copy2(b_path, b_dst)
            baseline_asset = f"assets/{b_dst.name}"
        if c_path is not None:
            c_dst = assets_dir / f"{slug}_current{c_path.suffix.lower()}"
            shutil.copy2(c_path, c_dst)
            current_asset = f"assets/{c_dst.name}"

        if b_path is not None and c_path is not None:
            hm_path = heatmaps_dir / f"{slug}_diff.png"
            cmp_res = compare_images(
                b_path,
                c_path,
                out_heatmap=hm_path,
                delta_e_threshold=delta_e_threshold,
                max_diff_ratio=max_diff_ratio,
                ignore_antialiasing=ignore_antialiasing,
                resize_mode=resize_mode,
            )
            status = "PASS" if cmp_res["ok"] else "FAIL"
            entry: dict[str, Any] = {
                "rel_path": rel,
                "status": status,
                "ok": bool(cmp_res["ok"]),
                "baseline_path": str(b_path),
                "current_path": str(c_path),
                "baseline_asset": baseline_asset,
                "current_asset": current_asset,
                "heatmap_path": cmp_res["heatmap_path"],
                "heatmap_rel": f"heatmaps/{hm_path.name}",
                "ssim": cmp_res["ssim"],
                "delta_e_mean": cmp_res["delta_e_mean"],
                "delta_e_p95": cmp_res["delta_e_p95"],
                "delta_e_max": cmp_res["delta_e_max"],
                "diff_pixels": cmp_res["diff_pixels"],
                "aa_pixels": cmp_res["aa_pixels"],
                "total_pixels": cmp_res["total_pixels"],
                "diff_ratio": cmp_res["diff_ratio"],
                "diff_pct": cmp_res["diff_pct"],
                "size_mismatch": cmp_res["size_mismatch"],
            }
            items.append(entry)
            if update_baseline and status == "FAIL":
                shutil.copy2(c_path, b_path)
                updated_files.append(rel)
        elif c_path is not None:
            items.append({
                "rel_path": rel,
                "status": "ADDED",
                "ok": True,
                "baseline_path": None,
                "current_path": str(c_path),
                "baseline_asset": None,
                "current_asset": current_asset,
                "heatmap_path": None,
                "heatmap_rel": None,
                "ssim": None,
                "delta_e_mean": None,
                "delta_e_p95": None,
                "delta_e_max": None,
                "diff_pixels": 0,
                "aa_pixels": 0,
                "total_pixels": 0,
                "diff_ratio": 0.0,
                "diff_pct": 0.0,
                "size_mismatch": False,
            })
            if update_baseline:
                dest = base_root / Path(rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(c_path, dest)
                updated_files.append(rel)
        else:
            items.append({
                "rel_path": rel,
                "status": "MISSING",
                "ok": False,
                "baseline_path": str(b_path),
                "current_path": None,
                "baseline_asset": baseline_asset,
                "current_asset": None,
                "heatmap_path": None,
                "heatmap_rel": None,
                "ssim": None,
                "delta_e_mean": None,
                "delta_e_p95": None,
                "delta_e_max": None,
                "diff_pixels": 0,
                "aa_pixels": 0,
                "total_pixels": 0,
                "diff_ratio": 0.0,
                "diff_pct": 0.0,
                "size_mismatch": False,
            })

    # 强制按严重度降序排列：FAIL -> MISSING -> ADDED -> PASS（同类按差异占比降序/路径升序），确保阻断项置顶首屏
    _status_rank = {"FAIL": 0, "MISSING": 1, "ADDED": 2, "PASS": 3}
    items.sort(
        key=lambda it: (
            _status_rank.get(str(it.get("status", "PASS")), 9),
            -float(it.get("diff_ratio") or 0.0),
            str(it.get("rel_path", "")),
        )
    )

    total = len(items)
    passed = sum(1 for it in items if it["status"] == "PASS")
    failed = sum(1 for it in items if it["status"] == "FAIL")
    added = sum(1 for it in items if it["status"] == "ADDED")
    missing = sum(1 for it in items if it["status"] == "MISSING")
    compared_ssims = [float(it["ssim"]) for it in items if it.get("ssim") is not None]
    avg_ssim = round(sum(compared_ssims) / len(compared_ssims), 4) if compared_ssims else 1.0
    pass_rate = round((passed / total) * 100.0, 2) if total > 0 else 100.0
    ok = failed == 0 and missing == 0

    summary: dict[str, Any] = {
        "total": total,
        "passed": passed,
        "failed": failed,
        "added": added,
        "missing": missing,
        "pass_rate": pass_rate,
        "avg_ssim": avg_ssim,
    }

    report_json_path = out_root / "visual_regression_report.json"
    report_html_path = out_root / "visual_regression_report.html"

    html_doc = _render_regression_report_html(
        title=title,
        baseline_dir=base_root,
        current_dir=curr_root,
        summary=summary,
        items=items,
        palette_name=palette_name,
        delta_e_threshold=float(delta_e_threshold),
        max_diff_ratio=float(max_diff_ratio),
    )
    report_html_path.write_text(html_doc, encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": ok,
        "summary": summary,
        "items": items,
        "updated_files": updated_files,
        "report_json": str(report_json_path),
        "report_html": str(report_html_path),
    }
    report_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _extract_normalized_page_lines(page: Any) -> list[str]:
    """从 PyMuPDF 页面抽取规范化非空文本行，用于逐页文本回归比对。"""
    raw = str(page.get_text("text") or "")
    lines: list[str] = []
    for ln in raw.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        cleaned = re.sub(r"\s+", " ", ln).strip()
        if cleaned:
            lines.append(cleaned)
    return lines


def _render_pdf_diff_report_html(
    *,
    title: str,
    baseline_pdf: Path,
    current_pdf: Path,
    summary: dict[str, Any],
    pages: list[dict[str, Any]],
    palette_name: str,
    dpi: int,
    delta_e_threshold: float,
    max_diff_ratio: float,
) -> str:
    """生成零 CDN、浅/深双模式、全无障碍且通过 ui_audit 0E/0W + R17-R20 的多页 PDF 视觉与文本回归报告。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    tokens = palette_mod.build_semantic_tokens(theme["accent"])
    light_vars = dict(palette_mod.build_mode_vars(tokens["light"], is_dark=False))
    dark_vars = dict(palette_mod.build_mode_vars(tokens["dark"], is_dark=True))

    # AAA (>=7:1) 且红绿色盲可分（protanopia/deuteranopia ΔE >= 8.0）的语义状态色，零 Tailwind 裸色
    light_vars.update({
        "--pass-bg": "#E3F3F7",
        "--pass-fg": "#0A4A63",
        "--fail-bg": "#FCEAE7",
        "--fail-fg": "#8C1D18",
        "--added-bg": "#EAEBF9",
        "--added-fg": "#262A78",
        "--missing-bg": "#FBF1DF",
        "--missing-fg": "#6E3B07",
        "--diff-add-bg": "#E5F4EC",
        "--diff-add-fg": "#0D4F2E",
        "--diff-del-bg": "#FCEAE7",
        "--diff-del-fg": "#8C1D18",
    })
    dark_vars.update({
        "--pass-bg": "#0D2C36",
        "--pass-fg": "#A8E6F7",
        "--fail-bg": "#3D1715",
        "--fail-fg": "#FFC2BC",
        "--added-bg": "#1A1E40",
        "--added-fg": "#C5CCFF",
        "--missing-bg": "#38250B",
        "--missing-fg": "#FFD89E",
        "--diff-add-bg": "#112E1F",
        "--diff-add-fg": "#9BE7BE",
        "--diff-del-bg": "#3D1715",
        "--diff-del-fg": "#FFC2BC",
    })

    generated_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    esc_title = html.escape(title)
    esc_base = html.escape(baseline_pdf.name or str(baseline_pdf))
    esc_curr = html.escape(current_pdf.name or str(current_pdf))
    esc_pal = html.escape(palette_name)

    status_cls_map = {
        "IDENTICAL": "status-pass",
        "CHANGED": "status-fail",
        "ADDED_PAGE": "status-added",
        "REMOVED_PAGE": "status-missing",
    }

    cards_html_parts: list[str] = []
    for idx, pg in enumerate(pages):
        status = str(pg["status"])
        status_cls = status_cls_map.get(status, "status-pass")
        pnum = int(pg["page_num"])
        page_label = f"第 {pnum} 页 (Page {pnum:03d})"
        esc_page_label = html.escape(page_label)
        esc_page_attr = html.escape(page_label, quote=True)

        if status in ("IDENTICAL", "CHANGED"):
            ssim_str = f"{float(pg['ssim']):.4f}"
            de_p95_str = f"{float(pg['delta_e_p95']):.2f}"
            pct_str = _format_diff_pct_label(int(pg["diff_pixels"]), float(pg["diff_pct"]))
            txt_flag = "文本有变更" if pg.get("text_changed") else "文本一致"
            metrics_html = (
                '<div class="metric-row" aria-label="单页回归量化指标">'
                f'<span class="metric-pill">SSIM {ssim_str}</span>'
                f'<span class="metric-pill">ΔE P95 {de_p95_str}</span>'
                f'<span class="metric-pill">像素差异 {html.escape(pct_str)}</span>'
                f'<span class="metric-pill">{txt_flag}</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(pg["baseline_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            c_src = html.escape(quote(str(pg["current_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            h_src = html.escape(quote(str(pg["heatmap_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            default_view = "diff" if status == "CHANGED" else "side"
            sel_slider = "true" if default_view == "slider" else "false"
            sel_diff = "true" if default_view == "diff" else "false"
            sel_side = "true" if default_view == "side" else "false"
            hid_slider = "" if default_view == "slider" else " hidden"
            hid_diff = "" if default_view == "diff" else " hidden"
            hid_side = "" if default_view == "side" else " hidden"
            slider_id = f"pdf-slider-{idx}"
            views_html = (
                f'<div class="view-tabs" role="tablist" aria-label="视图切换：{esc_page_attr}">'
                f'<button type="button" class="view-tab" role="tab" data-view="slider" aria-selected="{sel_slider}">滑块对比</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="diff" aria-selected="{sel_diff}">差异热力图</button>'
                f'<button type="button" class="view-tab" role="tab" data-view="side" aria-selected="{sel_side}">并排对照</button>'
                "</div>"
                f'<div class="view-panel" data-panel="slider"{hid_slider}>'
                '  <div class="slider-stage" style="--pos: 50%;">'
                f'    <img class="slider-base" src="{b_src}" alt="滑块基线页：{esc_page_attr}" loading="lazy">'
                f'    <img class="slider-over" src="{c_src}" alt="滑块当前页：{esc_page_attr}" loading="lazy">'
                '    <div class="slider-divider" aria-hidden="true"></div>'
                "  </div>"
                '  <div class="slider-ctrl">'
                f'    <label for="{slider_id}">拖动滑块对比基线与当前</label>'
                f'    <input id="{slider_id}" class="slider-input" type="range" min="0" max="100" value="50" aria-label="拖动对比基线与当前页面：{esc_page_attr}">'
                "  </div>"
                "</div>"
                f'<div class="view-panel" data-panel="diff"{hid_diff}>'
                f'  <figure class="img-box"><figcaption>感知差异热力图 (CIE Lab ΔE)</figcaption><img src="{h_src}" alt="差异热力图：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
                f'<div class="view-panel" data-panel="side"{hid_side}>'
                '  <div class="sbs-grid">'
                f'    <figure class="img-box"><figcaption>基线页 (Baseline)</figcaption><img src="{b_src}" alt="基线页：{esc_page_attr}" loading="lazy"></figure>'
                f'    <figure class="img-box"><figcaption>当前页 (Current)</figcaption><img src="{c_src}" alt="当前页：{esc_page_attr}" loading="lazy"></figure>'
                "  </div>"
                "</div>"
            )
        elif status == "ADDED_PAGE":
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">仅当前 PDF 新增页面</span>'
                "</div>"
            )
            c_src = html.escape(quote(str(pg["current_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>新增页面（基线 PDF 无此页）</figcaption><img src="{c_src}" alt="新增当前页：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
            )
        else:
            metrics_html = (
                '<div class="metric-row" aria-label="状态说明">'
                '<span class="metric-pill">SSIM —</span>'
                '<span class="metric-pill">ΔE P95 —</span>'
                '<span class="metric-pill">当前 PDF 缺失页面</span>'
                "</div>"
            )
            b_src = html.escape(quote(str(pg["baseline_rel"]), safe="/:@!$&'()*+,;=-._~"), quote=True)
            views_html = (
                '<div class="single-preview">'
                f'  <figure class="img-box"><figcaption>缺失页面（仅基线 PDF 存在）</figcaption><img src="{b_src}" alt="缺失基线页：{esc_page_attr}" loading="lazy"></figure>'
                "</div>"
            )

        diff_lines = pg.get("text_diff_lines") or []
        added_cnt = len(pg.get("added_lines") or [])
        removed_cnt = len(pg.get("removed_lines") or [])
        if diff_lines:
            rendered_lines: list[str] = []
            for dln in diff_lines:
                s_ln = str(dln)
                esc_ln = html.escape(s_ln)
                if s_ln.startswith("+") and not s_ln.startswith("+++"):
                    rendered_lines.append(f'<div class="diff-line diff-add">{esc_ln}</div>')
                elif s_ln.startswith("-") and not s_ln.startswith("---"):
                    rendered_lines.append(f'<div class="diff-line diff-del">{esc_ln}</div>')
                else:
                    rendered_lines.append(f'<div class="diff-line diff-ctx">{esc_ln}</div>')
            open_attr = " open" if status != "IDENTICAL" else ""
            text_diff_html = (
                f'<details class="text-diff-box"{open_attr}>'
                f'<summary class="text-diff-summary">文本层差异对比（+{added_cnt} 行 / -{removed_cnt} 行）</summary>'
                f'<div class="text-diff-body" role="region" aria-label="第 {pnum} 页文本层差异">{"".join(rendered_lines)}</div>'
                "</details>"
            )
        else:
            text_diff_html = (
                '<details class="text-diff-box">'
                '<summary class="text-diff-summary">文本层差异对比（文本完全一致）</summary>'
                '<p class="text-diff-empty">本页抽取的文本行与基线完全一致。</p>'
                "</details>"
            )

        cards_html_parts.append(
            f'<article class="vr-card" data-status="{status}" data-page="{pnum}">'
            '  <div class="card-head">'
            f'    <h3 class="card-path" title="{esc_page_attr}">{esc_page_label}</h3>'
            f'    <span class="status-badge {status_cls}">{status}</span>'
            "  </div>"
            f"  {metrics_html}"
            f"  {views_html}"
            f"  {text_diff_html}"
            "</article>"
        )

    cards_block = "\n".join(cards_html_parts)
    overall_ok = (
        int(summary["changed"]) == 0
        and int(summary["added"]) == 0
        and int(summary["removed"]) == 0
    )
    overall_badge = "PASS" if overall_ok else "DIFF"
    overall_cls = "status-pass" if overall_ok else "status-fail"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
:root {{
  color-scheme: light dark;
{_css_var_lines(light_vars)}
  --font-sans: 'Noto Sans SC', 'Source Han Sans SC', 'Segoe UI', 'Microsoft YaHei', sans-serif;
  --font-mono: 'Consolas', 'Cascadia Mono', ui-monospace, monospace;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
{_css_var_lines(dark_vars, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_var_lines(dark_vars)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_var_lines(light_vars)}
}}
*, *::before, *::after {{
  box-sizing: border-box;
}}
html {{
  background-color: var(--bg);
  color: var(--fg);
  font-family: var(--font-sans);
  font-size: 16px;
  line-height: 1.55;
}}
body {{
  margin: 0;
  background-color: var(--bg);
  color: var(--fg);
  font-size: 1rem;
  line-height: 1.55;
  overflow-x: clip;
}}
.shell {{
  width: 100%;
  max-width: 1280px;
  margin: 0 auto;
  padding: 24px clamp(12px, 3vw, 32px) 56px;
}}
.topbar {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 16px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
}}
.brand-block {{
  min-width: 0;
  flex: 1 1 240px;
}}
.eyebrow {{
  margin: 0 0 6px;
  font-size: 0.875rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  color: var(--accent);
}}
h1 {{
  margin: 0 0 8px;
  font-size: clamp(1.45rem, 3vw, 2.05rem);
  line-height: 1.22;
  color: var(--fg);
  overflow-wrap: anywhere;
}}
.subtitle {{
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.controls {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.ctrl-btn, .filter-btn, .view-tab {{
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  border: 1px solid var(--border-strong);
  background-color: var(--surface);
  color: var(--fg);
  font-family: inherit;
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  padding: 10px 14px;
  border-radius: 999px;
  cursor: pointer;
  max-width: 100%;
  overflow-wrap: anywhere;
  transition: background-color 140ms ease, border-color 140ms ease;
}}
.ctrl-btn:hover, .filter-btn:hover, .view-tab:hover {{
  background-color: var(--surface-alt);
}}
.ctrl-btn:focus-visible, .filter-btn:focus-visible, .view-tab:focus-visible, .slider-input:focus-visible, .text-diff-summary:focus-visible {{
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}}
.filter-btn[aria-pressed="true"], .view-tab[aria-selected="true"] {{
  background-color: var(--fg);
  border-color: var(--fg);
  color: var(--bg);
}}
.kpi-strip {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(130px, 100%), 1fr));
  gap: 12px;
  margin: 20px 0;
}}
.kpi-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 4px;
  min-width: 0;
}}
.kpi-label {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
.kpi-value {{
  font-size: 1.4rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  color: var(--fg);
  line-height: 1.2;
}}
.filter-bar {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 16px 0 24px;
}}
.section-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin: 0 0 16px;
}}
h2 {{
  margin: 0;
  font-size: 1.25rem;
  line-height: 1.3;
  color: var(--fg);
}}
.vr-grid {{
  display: grid;
  grid-template-columns: 1fr;
  gap: 18px;
}}
.vr-card {{
  background-color: var(--surface);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 12px;
  min-width: 0;
}}
.vr-card[hidden], .view-panel[hidden] {{
  display: none;
}}
.card-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.card-path {{
  margin: 0;
  font-size: 1rem;
  font-weight: 700;
  font-family: var(--font-mono);
  color: var(--fg);
  overflow-wrap: anywhere;
  min-width: 0;
  flex: 1 1 180px;
}}
.status-badge {{
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: 999px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  line-height: 1.2;
  white-space: nowrap;
  border: 1px solid currentColor;
}}
.status-pass {{
  background-color: var(--pass-bg);
  color: var(--pass-fg);
}}
.status-fail {{
  background-color: var(--fail-bg);
  color: var(--fail-fg);
}}
.status-added {{
  background-color: var(--added-bg);
  color: var(--added-fg);
}}
.status-missing {{
  background-color: var(--missing-bg);
  color: var(--missing-fg);
}}
.metric-row {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.metric-pill {{
  display: inline-flex;
  align-items: center;
  padding: 4px 10px;
  border-radius: 999px;
  background-color: var(--surface-alt);
  border: 1px solid var(--border-strong);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}}
.view-tabs {{
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}}
.sbs-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}}
.img-box {{
  margin: 0;
  background-color: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px;
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}}
.img-box figcaption {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.img-box img {{
  display: block;
  width: auto;
  max-width: 100%;
  max-height: 340px;
  height: auto;
  object-fit: contain;
  margin: 0 auto;
  border-radius: 6px;
}}
.slider-stage {{
  position: relative;
  width: 100%;
  max-width: 100%;
  overflow: hidden;
  border-radius: 10px;
  border: 1px solid var(--border);
  background-color: var(--surface-alt);
}}
.slider-base {{
  display: block;
  width: 100%;
  max-height: 340px;
  height: auto;
  object-fit: contain;
}}
.slider-over {{
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  clip-path: inset(0 calc(100% - var(--pos, 50%)) 0 0);
}}
.slider-divider {{
  position: absolute;
  top: 0;
  bottom: 0;
  left: var(--pos, 50%);
  width: 2px;
  background-color: var(--accent);
  pointer-events: none;
}}
.slider-ctrl {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 8px;
}}
.slider-ctrl label {{
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fg-sec);
}}
.slider-input {{
  flex: 1 1 160px;
  min-width: 0;
  min-height: 44px;
}}
.text-diff-box {{
  border: 1px solid var(--border);
  border-radius: 10px;
  background-color: var(--surface-alt);
  padding: 6px 12px;
}}
.text-diff-summary {{
  display: flex;
  align-items: center;
  min-height: 44px;
  font-size: 0.875rem;
  font-weight: 700;
  color: var(--fg);
  cursor: pointer;
  list-style: disclosure-closed inside;
}}
.text-diff-box[open] .text-diff-summary {{
  list-style: disclosure-open inside;
  margin-bottom: 8px;
}}
.text-diff-body {{
  display: flex;
  flex-direction: column;
  gap: 2px;
  font-family: var(--font-mono);
  font-size: 0.8125rem;
  line-height: 1.45;
  overflow-wrap: anywhere;
  padding-bottom: 6px;
}}
.diff-line {{
  padding: 3px 8px;
  border-radius: 4px;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}}
.diff-add {{
  background-color: var(--diff-add-bg);
  color: var(--diff-add-fg);
}}
.diff-del {{
  background-color: var(--diff-del-bg);
  color: var(--diff-del-fg);
}}
.diff-ctx {{
  color: var(--fg-sec);
}}
.text-diff-empty {{
  margin: 0 0 8px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.report-footer {{
  margin-top: 32px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg-sec);
  overflow-wrap: anywhere;
}}
@media (max-width: 640px) {{
  .shell {{
    padding: 14px 12px 32px;
  }}
  .sbs-grid {{
    grid-template-columns: 1fr;
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
</style>
</head>
<body>
<div class="shell">
  <header class="topbar">
    <div class="brand-block">
      <p class="eyebrow">YF-DESIGN MULTI-PAGE PDF DIFF</p>
      <h1>{esc_title}</h1>
      <p class="subtitle">基线：{esc_base} · 当前：{esc_curr} · {dpi} DPI · 色板：{esc_pal} · 阈值 ΔE&gt;{delta_e_threshold:g} / 最大差异 {max_diff_ratio * 100:.2f}% · <span style="white-space:nowrap;">{generated_at}</span></p>
    </div>
    <div class="controls" role="group" aria-label="主题与状态控制">
      <span class="status-badge {overall_cls}">回归结果 {overall_badge}</span>
      <button type="button" class="ctrl-btn" id="btn-theme" aria-pressed="false">切换为深色</button>
    </div>
  </header>

  <section class="kpi-strip" aria-label="多页 PDF 回归汇总指标">
    <div class="kpi-card"><span class="kpi-label">基线页数</span><span class="kpi-value">{summary["baseline_pages"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">当前页数</span><span class="kpi-value">{summary["current_pages"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">CHANGED</span><span class="kpi-value">{summary["changed"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">ADDED_PAGE</span><span class="kpi-value">{summary["added"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">REMOVED_PAGE</span><span class="kpi-value">{summary["removed"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">IDENTICAL</span><span class="kpi-value">{summary["identical"]}</span></div>
    <div class="kpi-card"><span class="kpi-label">平均 SSIM</span><span class="kpi-value">{summary["avg_ssim"]:.4f}</span></div>
  </section>

  <nav class="filter-bar" aria-label="页面回归状态筛选">
    <button type="button" class="filter-btn" data-filter="all" aria-pressed="true">全部 ({summary["total_pages"]})</button>
    <button type="button" class="filter-btn" data-filter="CHANGED" aria-pressed="false">CHANGED ({summary["changed"]})</button>
    <button type="button" class="filter-btn" data-filter="ADDED_PAGE" aria-pressed="false">ADDED_PAGE ({summary["added"]})</button>
    <button type="button" class="filter-btn" data-filter="REMOVED_PAGE" aria-pressed="false">REMOVED_PAGE ({summary["removed"]})</button>
    <button type="button" class="filter-btn" data-filter="IDENTICAL" aria-pressed="false">IDENTICAL ({summary["identical"]})</button>
  </nav>

  <main id="pdf-diff-main">
    <div class="section-head">
      <h2>逐页视觉与文本回归明细</h2>
    </div>
    <div class="vr-grid" id="vr-grid">
      {cards_block}
    </div>
  </main>

  <footer class="report-footer">
    由 yf-design visual_diff 多页 PDF 回归引擎生成 · 全离线零外部依赖 · 平均 SSIM {summary["avg_ssim"]:.4f}
  </footer>
</div>
<script>
(function () {{
  const root = document.documentElement;
  const themeBtn = document.getElementById("btn-theme");
  const getEffectiveTheme = function () {{
    const explicit = root.getAttribute("data-theme");
    if (explicit === "dark" || explicit === "light") return explicit;
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }};
  const syncThemeBtn = function () {{
    if (!themeBtn) return;
    const isDark = getEffectiveTheme() === "dark";
    themeBtn.setAttribute("aria-pressed", String(isDark));
    themeBtn.textContent = isDark ? "切换为浅色" : "切换为深色";
  }};
  syncThemeBtn();
  if (typeof MutationObserver === "function") {{
    const mo = new MutationObserver(function () {{ syncThemeBtn(); }});
    mo.observe(root, {{ attributes: true, attributeFilter: ["data-theme"] }});
  }}
  if (themeBtn) {{
    themeBtn.addEventListener("click", function () {{
      const nxt = getEffectiveTheme() === "dark" ? "light" : "dark";
      root.setAttribute("data-theme", nxt);
      syncThemeBtn();
    }});
  }}

  const filterBtns = Array.from(document.querySelectorAll(".filter-btn"));
  const cards = Array.from(document.querySelectorAll(".vr-card"));
  filterBtns.forEach(function (btn) {{
    btn.addEventListener("click", function () {{
      const target = btn.getAttribute("data-filter") || "all";
      filterBtns.forEach(function (b) {{
        b.setAttribute("aria-pressed", String(b === btn));
      }});
      cards.forEach(function (card) {{
        const st = card.getAttribute("data-status") || "";
        card.hidden = target !== "all" && st !== target;
      }});
    }});
  }});

  cards.forEach(function (card) {{
    const tabs = Array.from(card.querySelectorAll(".view-tab"));
    const panels = Array.from(card.querySelectorAll(".view-panel"));
    tabs.forEach(function (tab) {{
      tab.addEventListener("click", function () {{
        const v = tab.getAttribute("data-view");
        tabs.forEach(function (t) {{
          t.setAttribute("aria-selected", String(t === tab));
        }});
        panels.forEach(function (p) {{
          p.hidden = p.getAttribute("data-panel") !== v;
        }});
      }});
    }});
    const slider = card.querySelector(".slider-input");
    const stage = card.querySelector(".slider-stage");
    if (slider && stage) {{
      slider.addEventListener("input", function () {{
        stage.style.setProperty("--pos", slider.value + "%");
      }});
    }}
  }});
}})();
</script>
</body>
</html>
"""


def compare_pdfs(
    baseline_pdf: Path | str,
    current_pdf: Path | str,
    out_dir: Path | str,
    *,
    dpi: int = 150,
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    palette_name: str = "warm-editorial",
    title: str = "多页 PDF 视觉与文本回归报告",
) -> dict[str, Any]:
    """多页 PDF 视觉与文本双层回归引擎：逐页栅格化比对 + 文本层 unified_diff + 严重度置顶离线报告。"""
    base_path = Path(baseline_pdf).resolve()
    curr_path = Path(current_pdf).resolve()
    out_root = Path(out_dir).resolve()
    if not base_path.is_file():
        raise FileNotFoundError(f"基线 PDF 不存在：{base_path}")
    if not curr_path.is_file():
        raise FileNotFoundError(f"当前 PDF 不存在：{curr_path}")
    if dpi <= 0:
        raise ValueError(f"dpi 必须大于 0，当前为 {dpi}")

    import _common

    fitz = _common.import_pymupdf()
    base_doc = fitz.open(str(base_path))
    curr_doc = fitz.open(str(curr_path))
    try:
        base_pages = int(len(base_doc))
        curr_pages = int(len(curr_doc))
        if base_pages == 0:
            raise ValueError(f"基线 PDF 页数为 0：{base_path}")
        if curr_pages == 0:
            raise ValueError(f"当前 PDF 页数为 0：{curr_path}")

        pages_dir = out_root / "pages"
        heatmaps_dir = out_root / "heatmaps"
        pages_dir.mkdir(parents=True, exist_ok=True)
        heatmaps_dir.mkdir(parents=True, exist_ok=True)

        scale = float(dpi) / 72.0
        matrix = fitz.Matrix(scale, scale)
        total_pages = max(base_pages, curr_pages)
        pages_result: list[dict[str, Any]] = []

        for pnum in range(1, total_pages + 1):
            b_png: Path | None = None
            c_png: Path | None = None
            b_lines: list[str] = []
            c_lines: list[str] = []

            if pnum <= base_pages:
                b_page = base_doc[pnum - 1]
                b_png = pages_dir / f"base_p{pnum:03d}.png"
                b_page.get_pixmap(matrix=matrix, alpha=False).save(str(b_png))
                b_lines = _extract_normalized_page_lines(b_page)

            if pnum <= curr_pages:
                c_page = curr_doc[pnum - 1]
                c_png = pages_dir / f"curr_p{pnum:03d}.png"
                c_page.get_pixmap(matrix=matrix, alpha=False).save(str(c_png))
                c_lines = _extract_normalized_page_lines(c_page)

            if pnum > base_pages and c_png is not None:
                pages_result.append({
                    "page_num": pnum,
                    "status": "ADDED_PAGE",
                    "ok": False,
                    "baseline_png": None,
                    "current_png": str(c_png),
                    "baseline_rel": None,
                    "current_rel": f"pages/{c_png.name}",
                    "heatmap_path": None,
                    "heatmap_rel": None,
                    "ssim": None,
                    "diff_ratio": 0.0,
                    "diff_pct": 0.0,
                    "delta_e_p95": None,
                    "diff_pixels": 0,
                    "aa_pixels": 0,
                    "total_pixels": 0,
                    "visual_changed": True,
                    "text_changed": bool(c_lines),
                    "added_lines": c_lines[:30],
                    "removed_lines": [],
                    "text_diff_lines": [f"+ {ln}" for ln in c_lines[:30]],
                })
            elif pnum > curr_pages and b_png is not None:
                pages_result.append({
                    "page_num": pnum,
                    "status": "REMOVED_PAGE",
                    "ok": False,
                    "baseline_png": str(b_png),
                    "current_png": None,
                    "baseline_rel": f"pages/{b_png.name}",
                    "current_rel": None,
                    "heatmap_path": None,
                    "heatmap_rel": None,
                    "ssim": None,
                    "diff_ratio": 0.0,
                    "diff_pct": 0.0,
                    "delta_e_p95": None,
                    "diff_pixels": 0,
                    "aa_pixels": 0,
                    "total_pixels": 0,
                    "visual_changed": True,
                    "text_changed": bool(b_lines),
                    "added_lines": [],
                    "removed_lines": b_lines[:30],
                    "text_diff_lines": [f"- {ln}" for ln in b_lines[:30]],
                })
            else:
                assert b_png is not None and c_png is not None
                hm_path = heatmaps_dir / f"page_{pnum:03d}_diff.png"
                img_cmp = compare_images(
                    b_png,
                    c_png,
                    out_heatmap=hm_path,
                    delta_e_threshold=delta_e_threshold,
                    max_diff_ratio=max_diff_ratio,
                    ignore_antialiasing=ignore_antialiasing,
                )
                raw_udiff = list(
                    difflib.unified_diff(
                        b_lines,
                        c_lines,
                        fromfile=f"baseline/page_{pnum:03d}",
                        tofile=f"current/page_{pnum:03d}",
                        lineterm="",
                        n=1,
                    )
                )
                added_lines = [ln[1:] for ln in raw_udiff if ln.startswith("+") and not ln.startswith("+++")]
                removed_lines = [ln[1:] for ln in raw_udiff if ln.startswith("-") and not ln.startswith("---")]
                text_changed = bool(added_lines or removed_lines)
                visual_changed = not bool(img_cmp["ok"])
                status = "CHANGED" if (visual_changed or text_changed) else "IDENTICAL"
                pages_result.append({
                    "page_num": pnum,
                    "status": status,
                    "ok": status == "IDENTICAL",
                    "baseline_png": str(b_png),
                    "current_png": str(c_png),
                    "baseline_rel": f"pages/{b_png.name}",
                    "current_rel": f"pages/{c_png.name}",
                    "heatmap_path": img_cmp["heatmap_path"],
                    "heatmap_rel": f"heatmaps/{hm_path.name}",
                    "ssim": img_cmp["ssim"],
                    "diff_ratio": img_cmp["diff_ratio"],
                    "diff_pct": img_cmp["diff_pct"],
                    "delta_e_p95": img_cmp["delta_e_p95"],
                    "diff_pixels": img_cmp["diff_pixels"],
                    "aa_pixels": img_cmp["aa_pixels"],
                    "total_pixels": img_cmp["total_pixels"],
                    "visual_changed": visual_changed,
                    "text_changed": text_changed,
                    "added_lines": added_lines,
                    "removed_lines": removed_lines,
                    "text_diff_lines": raw_udiff[:30],
                })
    finally:
        base_doc.close()
        curr_doc.close()

    # 严格按严重度排序：CHANGED -> ADDED_PAGE -> REMOVED_PAGE -> IDENTICAL（同级按 page_num 升序）
    _pdf_rank = {"CHANGED": 0, "ADDED_PAGE": 1, "REMOVED_PAGE": 2, "IDENTICAL": 3}
    pages_result.sort(
        key=lambda item: (_pdf_rank.get(str(item["status"]), 9), int(item["page_num"]))
    )

    changed = sum(1 for x in pages_result if x["status"] == "CHANGED")
    added = sum(1 for x in pages_result if x["status"] == "ADDED_PAGE")
    removed = sum(1 for x in pages_result if x["status"] == "REMOVED_PAGE")
    identical = sum(1 for x in pages_result if x["status"] == "IDENTICAL")
    common_ssims = [float(x["ssim"]) for x in pages_result if x.get("ssim") is not None]
    avg_ssim = round(sum(common_ssims) / len(common_ssims), 4) if common_ssims else 1.0
    ok = bool(changed == 0 and added == 0 and removed == 0)

    summary: dict[str, Any] = {
        "baseline_pages": base_pages,
        "current_pages": curr_pages,
        "total_pages": len(pages_result),
        "changed": changed,
        "added": added,
        "removed": removed,
        "identical": identical,
        "avg_ssim": avg_ssim,
    }

    report_json_path = out_root / "pdf_diff_report.json"
    report_html_path = out_root / "pdf_diff_report.html"

    html_doc = _render_pdf_diff_report_html(
        title=title,
        baseline_pdf=base_path,
        current_pdf=curr_path,
        summary=summary,
        pages=pages_result,
        palette_name=palette_name,
        dpi=int(dpi),
        delta_e_threshold=float(delta_e_threshold),
        max_diff_ratio=float(max_diff_ratio),
    )
    report_html_path.write_text(html_doc, encoding="utf-8")

    payload: dict[str, Any] = {
        "ok": ok,
        "baseline_pdf": str(base_path),
        "current_pdf": str(curr_path),
        "summary": summary,
        "pages": pages_result,
        "report_json": str(report_json_path),
        "report_html": str(report_html_path),
    }
    report_json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    """visual_diff 命令行入口。"""
    parser = argparse.ArgumentParser(
        description="yf-design 感知视觉回归比对引擎（CIE Lab ΔE76 + 抗锯齿滤波 + 窗口 SSIM + 差异热力图 + 目录级套件）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cmp = sub.add_parser("compare", help="对比两张图像并计算 SSIM / ΔE / 差异像素占比")
    p_cmp.add_argument("before", type=Path, help="基准图像路径（改版前）")
    p_cmp.add_argument("after", type=Path, help="对比图像路径（改版后）")
    p_cmp.add_argument("--out-heatmap", type=Path, default=None, help="输出高辨识差异热力图 PNG 路径")
    p_cmp.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_cmp.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_cmp.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_cmp.add_argument("--resize-mode", choices=("pad", "resize"), default="pad", help="尺寸不一致时的对齐策略")
    p_cmp.add_argument("--fail-on-diff", action="store_true", help="当差异超出阈值（ok=False）时返回退出码 1")
    p_cmp.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_suite = sub.add_parser("suite", help="目录级黄金基线视觉回归测试套件（生成热力图 + JSON + 交互式双模式 HTML 看板）")
    p_suite.add_argument("baseline_dir", type=Path, help="黄金基线图像目录")
    p_suite.add_argument("current_dir", type=Path, help="当前交付图像目录")
    p_suite.add_argument("--out-dir", type=Path, required=True, help="回归报告输出目录")
    p_suite.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_suite.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_suite.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_suite.add_argument("--resize-mode", choices=("pad", "resize"), default="pad", help="尺寸不一致时的对齐策略")
    p_suite.add_argument("--update-baseline", action="store_true", help="将 FAIL 与 ADDED 图像写回基线目录（不删除 MISSING）")
    p_suite.add_argument("--palette", default="warm-editorial", help="报告看板 OKLCH 预设色板名")
    p_suite.add_argument("--title", default="视觉回归测试套件报告", help="HTML 报告主标题")
    p_suite.add_argument("--fail-on-diff", action="store_true", help="存在 FAIL 或 MISSING（ok=False）时返回退出码 1")
    p_suite.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_pdf = sub.add_parser("pdf-diff", help="多页 PDF 视觉与文本双层回归比对（生成逐页热力图 + JSON + 离线双模式 HTML 报告）")
    p_pdf.add_argument("baseline_pdf", type=Path, help="基线 PDF 路径")
    p_pdf.add_argument("current_pdf", type=Path, help="当前 PDF 路径")
    p_pdf.add_argument("--out-dir", type=Path, required=True, help="PDF 回归报告输出目录")
    p_pdf.add_argument("--dpi", type=int, default=150, help="PDF 栅格化分辨率 DPI（默认 150）")
    p_pdf.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_pdf.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_pdf.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_pdf.add_argument("--palette", default="warm-editorial", help="报告看板 OKLCH 预设色板名")
    p_pdf.add_argument("--title", default="多页 PDF 视觉与文本回归报告", help="HTML 报告主标题")
    p_pdf.add_argument("--fail-on-diff", action="store_true", help="存在任意页面视觉或文本变更（ok=False）时返回退出码 1")
    p_pdf.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    args = parser.parse_args(argv)

    if args.command == "compare":
        res = compare_images(
            args.before,
            args.after,
            out_heatmap=args.out_heatmap,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            resize_mode=args.resize_mode,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            status_zh = "通过" if res["ok"] else "超限"
            pct_str = _format_diff_pct_label(res["diff_pixels"], res["diff_pct"])
            print(
                f"[visual_diff] {status_zh} | SSIM={res['ssim']:.4f} | "
                f"差异={pct_str} ({res['diff_pixels']:,}/{res['total_pixels']:,} px) | "
                f"ΔE均值={res['delta_e_mean']:.2f} / P95={res['delta_e_p95']:.2f} / 最大={res['delta_e_max']:.2f} | "
                f"抗锯齿={res['aa_pixels']:,} px"
            )
            if res["size_mismatch"]:
                print(f"  尺寸不一致（{args.resize_mode} 对齐）：{res['before_size']} vs {res['after_size']}")
            if res["heatmap_path"]:
                print(f"  差异热力图：{res['heatmap_path']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    if args.command == "suite":
        res = compare_directories(
            args.baseline_dir,
            args.current_dir,
            args.out_dir,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            resize_mode=args.resize_mode,
            update_baseline=args.update_baseline,
            palette_name=args.palette,
            title=args.title,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            s = res["summary"]
            status_zh = "PASS" if res["ok"] else "FAIL"
            print(
                f"[visual_diff suite] {status_zh} | 总计={s['total']} | "
                f"PASS={s['passed']} | FAIL={s['failed']} | ADDED={s['added']} | MISSING={s['missing']} | "
                f"平均SSIM={s['avg_ssim']:.4f}"
            )
            print(f"  HTML 报告：{res['report_html']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    if args.command == "pdf-diff":
        res = compare_pdfs(
            args.baseline_pdf,
            args.current_pdf,
            args.out_dir,
            dpi=args.dpi,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            palette_name=args.palette,
            title=args.title,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            s = res["summary"]
            status_zh = "PASS" if res["ok"] else "DIFF"
            print(
                f"[visual_diff pdf-diff] {status_zh} | 基线={s['baseline_pages']}页 / 当前={s['current_pages']}页 | "
                f"CHANGED={s['changed']} | ADDED={s['added']} | REMOVED={s['removed']} | IDENTICAL={s['identical']} | "
                f"平均SSIM={s['avg_ssim']:.4f}"
            )
            print(f"  HTML 报告：{res['report_html']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
