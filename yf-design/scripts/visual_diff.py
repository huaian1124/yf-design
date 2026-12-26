"""yf-design 感知视觉回归比对引擎（零新增依赖：纯 NumPy + OpenCV + Pillow）。

对标 mapbox/pixelmatch 思想，提供：
1. 真实 CIE Lab ΔE76 感知色差（精确还原 L*∈[0,100]、a*/b*∈[-128,127] 标度）；
2. 纯 NumPy 向量化 3×3 邻域抗锯齿边缘识别与忽略（区分平滑抗锯齿边与硬回归差异）；
3. 11×11 高斯窗亮度结构相似度 SSIM（完全相同图像严格等于 1.0）；
4. 高辨识差异热力图 PNG（柔化灰底 + 品红硬差异 + 琥珀抗锯齿提示 + 底部深色指标条与图例）。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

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


def main(argv: list[str] | None = None) -> int:
    """visual_diff 命令行入口。"""
    parser = argparse.ArgumentParser(
        description="yf-design 感知视觉回归比对引擎（CIE Lab ΔE76 + 抗锯齿滤波 + 窗口 SSIM + 差异热力图）"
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

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
