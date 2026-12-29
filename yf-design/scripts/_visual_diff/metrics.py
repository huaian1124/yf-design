"""yf-design 感知视觉回归核心度量、动态遮罩、v2 指纹与差异热力图渲染。"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

_RASTER_EXTS: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".webp"})
_SKIP_DIR_NAMES: frozenset[str] = frozenset({"_tmp", "__pycache__", "_visual_diffs"})

# 差异热力图高对比语义色（品红硬差异 / 琥珀抗锯齿 / 浅灰无差异）
_DIFF_MAGENTA_RGB = np.array([232.0, 28.0, 107.0], dtype=np.float32)  # #E81C6B
_AA_AMBER_RGB = np.array([245.0, 176.0, 48.0], dtype=np.float32)  # #F5B030
_SILENCED_TEAL_RGB = np.array([34.0, 168.0, 154.0], dtype=np.float32)  # #22A89A (v2 指纹静默区)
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


def _parse_ignore_regions(
    ignore_regions: list[str | tuple[float, float, float, float] | dict[str, Any]] | None,
    width: int,
    height: int,
) -> list[dict[str, Any]]:
    """解析忽略区域列表，自动区分像素坐标（存在值 > 1.0）与归一化百分比坐标（全部 <= 1.0）。"""
    if not ignore_regions or width <= 0 or height <= 0:
        return []
    parsed: list[dict[str, Any]] = []
    for item in ignore_regions:
        label = "IGNORED"
        if isinstance(item, str):
            parts = [p.strip() for p in item.split(",") if p.strip()]
            if len(parts) < 4:
                raise ValueError(f"忽略区域字符串格式应为 'x,y,w,h'，当前为：{item!r}")
            vals = [float(parts[0]), float(parts[1]), float(parts[2]), float(parts[3])]
            if len(parts) >= 5 and parts[4]:
                label = parts[4]
        elif isinstance(item, dict):
            vals = [
                float(item["x"]),
                float(item["y"]),
                float(item["w"]),
                float(item["h"]),
            ]
            if item.get("label"):
                label = str(item["label"]).strip()
        elif isinstance(item, (tuple, list)) and len(item) >= 4:
            vals = [float(item[0]), float(item[1]), float(item[2]), float(item[3])]
            if len(item) >= 5 and item[4]:
                label = str(item[4]).strip()
        else:
            raise ValueError(f"不支持的忽略区域格式：{item!r}")

        x_raw, y_raw, w_raw, h_raw = vals
        if all(v <= 1.0 for v in vals):
            x0 = int(round(x_raw * width))
            y0 = int(round(y_raw * height))
            bw = int(round(w_raw * width))
            bh = int(round(h_raw * height))
        else:
            x0 = int(round(x_raw))
            y0 = int(round(y_raw))
            bw = int(round(w_raw))
            bh = int(round(h_raw))

        x0 = max(0, min(width, x0))
        y0 = max(0, min(height, y0))
        x1 = max(x0, min(width, x0 + max(0, bw)))
        y1 = max(y0, min(height, y0 + max(0, bh)))
        if x1 > x0 and y1 > y0:
            parsed.append({
                "x": x0,
                "y": y0,
                "w": x1 - x0,
                "h": y1 - y0,
                "label": label,
            })
    return parsed


def _parse_ignore_fingerprints(
    ignore_fingerprints: set[str] | list[str] | tuple[str, ...] | str | Path | None,
) -> set[str]:
    """解析已知无害变更指纹集合（支持集合/列表/逗号分隔字符串/JSON 白名单文件路径）。"""
    if not ignore_fingerprints:
        return set()
    raw_items: list[str] = []
    if isinstance(ignore_fingerprints, (set, list, tuple)):
        for elem in ignore_fingerprints:
            if elem is None:
                continue
            s = str(elem).strip()
            if not s:
                continue
            p = Path(s)
            if p.suffix.lower() == ".json" and p.is_file():
                raw_items.extend(_parse_ignore_fingerprints(p))
            else:
                raw_items.extend(tok.strip() for tok in s.split(",") if tok.strip())
    elif isinstance(ignore_fingerprints, Path):
        if ignore_fingerprints.is_file():
            data = json.loads(ignore_fingerprints.read_text(encoding="utf-8"))
            if isinstance(data, list):
                raw_items.extend(str(x).strip() for x in data if str(x).strip())
            elif isinstance(data, dict):
                for key in ("fingerprints", "ignore_fingerprints", "allowlist"):
                    vals = data.get(key)
                    if isinstance(vals, list):
                        raw_items.extend(str(x).strip() for x in vals if str(x).strip())
    elif isinstance(ignore_fingerprints, str):
        s = ignore_fingerprints.strip()
        p = Path(s)
        if p.suffix.lower() == ".json" and p.is_file():
            return _parse_ignore_fingerprints(p)
        raw_items.extend(tok.strip() for tok in s.split(",") if tok.strip())
    return {tok.lower() for tok in raw_items if tok}


def _load_ignore_file_rules(ignore_file: str | Path | None) -> dict[str, dict[str, Any]]:
    """加载 suite 级 ignore_file JSON，返回 glob -> {'regions': [...], 'fingerprints': [...]} 映射。"""
    if ignore_file is None:
        return {}
    p = Path(ignore_file)
    if not p.is_file():
        raise FileNotFoundError(f"忽略规则配置文件不存在：{p}")
    raw = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("ignore_file 顶层必须为 JSON 对象（glob 模式到区域/指纹规则映射）")
    rules: dict[str, dict[str, Any]] = {}
    for pat, cfg in raw.items():
        if isinstance(cfg, list):
            rules[str(pat)] = {"regions": list(cfg), "fingerprints": [], "baseline_digest": ""}
        elif isinstance(cfg, dict):
            regs = list(cfg.get("regions") or cfg.get("ignore_regions") or [])
            fps = list(cfg.get("fingerprints") or cfg.get("ignore_fingerprints") or [])
            b_dig = str(cfg.get("baseline_digest") or "").strip().lower()
            rules[str(pat)] = {"regions": regs, "fingerprints": fps, "baseline_digest": b_dig}
    return rules


def _rgb_slice_to_lab(rgb_slice: np.ndarray) -> np.ndarray:
    """将 RGB uint8 图像切片转换为真实标度 CIE Lab（L*∈[0,100]、a*/b*∈[-128,127]）。"""
    lab = cv2.cvtColor(rgb_slice, cv2.COLOR_RGB2LAB).astype(np.float32)
    lab[..., 0] = lab[..., 0] * (100.0 / 255.0)
    lab[..., 1] = lab[..., 1] - 128.0
    lab[..., 2] = lab[..., 2] - 128.0
    return lab


def _compute_diff_fingerprints(
    diff_mask: np.ndarray,
    ignore_fp_set: set[str],
    arr1_eval: np.ndarray | None = None,
    arr2_eval: np.ndarray | None = None,
    *,
    page_key: str = "",
    baseline_digest: str = "",
    min_area: int = 16,
) -> tuple[list[dict[str, Any]], int]:
    """对显著差异掩码做连通域提取，计算 v2 颜色+形状内容指纹并核算被静默像素数。"""
    h, w = diff_mask.shape
    if not np.any(diff_mask) or h <= 0 or w <= 0:
        return [], 0
    num_labels, labels, stats, centroids = cv2.connectedComponentsWithStats(
        diff_mask.astype(np.uint8),
        connectivity=8,
    )
    # v2 fingerprint config: never silence legacy non-v2 geometric fingerprints
    v2_ignore_set = {fp for fp in ignore_fp_set if fp.startswith(("v2:", "v2@"))}
    has_color = (
        arr1_eval is not None
        and arr2_eval is not None
        and arr1_eval.shape[:2] == (h, w)
        and arr2_eval.shape[:2] == (h, w)
    )
    lab_q_step = 8.0

    def _q_lab(val: float) -> int:
        return int(round(val / lab_q_step))

    regions: list[dict[str, Any]] = []
    silenced_pixels = 0
    for lbl in range(1, num_labels):
        bx = int(stats[lbl, cv2.CC_STAT_LEFT])
        by = int(stats[lbl, cv2.CC_STAT_TOP])
        bw = int(stats[lbl, cv2.CC_STAT_WIDTH])
        bh = int(stats[lbl, cv2.CC_STAT_HEIGHT])
        area = int(stats[lbl, cv2.CC_STAT_AREA])
        if area < min_area:
            continue
        cx, cy = float(centroids[lbl][0]), float(centroids[lbl][1])
        area_bucket = int(round(math.log2(max(1, area))))
        fill_ratio = round(area / max(1, bw * bh), 1)
        if has_color:
            comp_mask = labels[by : by + bh, bx : bx + bw] == lbl
            lab1_slice = _rgb_slice_to_lab(arr1_eval[by : by + bh, bx : bx + bw])  # type: ignore[index]
            lab2_slice = _rgb_slice_to_lab(arr2_eval[by : by + bh, bx : bx + bw])  # type: ignore[index]
            m1 = lab1_slice[comp_mask]
            m2 = lab2_slice[comp_mask]
            l1, a1, b1 = float(np.mean(m1[:, 0])), float(np.mean(m1[:, 1])), float(np.mean(m1[:, 2]))
            l2, a2, b2 = float(np.mean(m2[:, 0])), float(np.mean(m2[:, 1])), float(np.mean(m2[:, 2]))
        else:
            l1 = a1 = b1 = 0.0
            l2 = a2 = b2 = 0.0
        dl, da, db = l2 - l1, a2 - a1, b2 - b1
        color_sig = (
            f"{_q_lab(l1)},{_q_lab(a1)},{_q_lab(b1)}->"
            f"{_q_lab(l2)},{_q_lab(a2)},{_q_lab(b2)}:"
            f"{_q_lab(dl)},{_q_lab(da)},{_q_lab(db)}"
        )
        sig = (
            f"v2|{baseline_digest}|"
            f"{round(cx / w, 2)}:{round(cy / h, 2)}:{round(bw / w, 2)}:{round(bh / h, 2)}:{area_bucket}:{fill_ratio}|"
            f"{color_sig}"
        )
        core_hash = hashlib.sha256(sig.encode("utf-8")).hexdigest()[:14]
        fp = f"v2:{core_hash}"
        scoped_fp = f"v2@{page_key}:{core_hash}" if page_key else ""
        ignored_by_fp = (fp in v2_ignore_set) or (bool(scoped_fp) and scoped_fp in v2_ignore_set)
        if ignored_by_fp:
            silenced_pixels += area
        regions.append({
            "fingerprint": fp,
            "scoped_fingerprint": scoped_fp or fp,
            "bbox": [bx, by, bw, bh],
            "area": area,
            "fill_ratio": fill_ratio,
            "lab_before": [round(l1, 2), round(a1, 2), round(b1, 2)],
            "lab_after": [round(l2, 2), round(a2, 2), round(b2, 2)],
            "delta_lab": [round(dl, 2), round(da, 2), round(db, 2)],
            "ignored_by_fingerprint": ignored_by_fp,
        })
    return regions, silenced_pixels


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
    ignore_regions: list[dict[str, Any]] | None = None,
    masked_pixels: int = 0,
    effective_pixels: int | None = None,
    effective_diff_pct: float | None = None,
    no_effective_region: bool = False,
    silenced_regions: list[dict[str, Any]] | None = None,
    silenced_count: int = 0,
) -> Path:
    """生成高辨识差异热力图 PNG（柔化灰底 + 品红硬差异 + 青碧指纹静默 + 琥珀抗锯齿 + 蓝色防盲区忽略框 + 底部深色指标条）。"""
    h, w, _ = after_rgb.shape

    # 1. 柔化去饱和浅灰底图：保留结构清晰可定位，同时让品红、青碧与琥珀高亮醒目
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

    # 2.5 构建已由 v2 指纹静默的像素掩码（与未静默硬差异区分着色，杜绝「全红却显示 PASS」）
    silenced_mask = np.zeros((h, w), dtype=bool)
    if silenced_regions:
        for sreg in silenced_regions:
            bbox = sreg.get("bbox")
            if isinstance(bbox, list) and len(bbox) == 4:
                sx, sy, sw, sh = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
                x0, y0 = max(0, sx), max(0, sy)
                x1, y1 = min(w, sx + sw), min(h, sy + sh)
                if x1 > x0 and y1 > y0:
                    silenced_mask[y0:y1, x0:x1] |= diff_mask[y0:y1, x0:x1]

    active_diff_mask = diff_mask & (~silenced_mask)

    # 3. 活跃硬差异像素以高对比品红洋红 #E81C6B 随 ΔE 强度渐变叠加高亮
    if np.any(active_diff_mask):
        de_vals = delta_e[active_diff_mask]
        strength = np.clip((de_vals - float(delta_e_threshold)) / 24.0, 0.0, 1.0)
        alpha = (0.55 + 0.45 * strength)[:, None]
        canvas[active_diff_mask] = (
            canvas[active_diff_mask] * (1.0 - alpha) + _DIFF_MAGENTA_RGB * alpha
        )

    # 3.2 被 v2 指纹静默的差异像素以青碧色 #22A89A 叠加标注
    if np.any(silenced_mask):
        sil_alpha = 0.68
        canvas[silenced_mask] = (
            canvas[silenced_mask] * (1.0 - sil_alpha) + _SILENCED_TEAL_RGB * sil_alpha
        )

    body_img = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), mode="RGB")

    # 3.3 对 v2 指纹静默连通域叠加青碧边框与 FP SILENCED 标签
    if silenced_regions:
        body_rgba = body_img.convert("RGBA")
        ov_sil = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sil_draw = ImageDraw.Draw(ov_sil)
        sil_font = _load_latin_font(max(9, min(11, w // 44)))
        for sreg in silenced_regions:
            bbox = sreg.get("bbox")
            if not (isinstance(bbox, list) and len(bbox) == 4):
                continue
            sx, sy, sw, sh = int(bbox[0]), int(bbox[1]), int(bbox[2]), int(bbox[3])
            sx2, sy2 = min(w - 1, sx + sw - 1), min(h - 1, sy + sh - 1)
            if sw <= 0 or sh <= 0:
                continue
            sil_draw.rectangle([sx, sy, sx2, sy2], outline=(16, 128, 118, 240), width=2)
            tag = "FP SILENCED"
            tb = sil_draw.textbbox((0, 0), tag, font=sil_font)
            tw_t, th_t = (tb[2] - tb[0]) + 8, (tb[3] - tb[1]) + 4
            ty0 = max(0, sy - th_t - 1) if sy >= th_t + 2 else sy
            tx2 = min(w - 1, sx + tw_t)
            sil_draw.rectangle([sx, ty0, tx2, ty0 + th_t], fill=(16, 128, 118, 235))
            sil_draw.text((sx + 4, ty0 + 1), tag, fill=(255, 255, 255, 255), font=sil_font)
        body_img = Image.alpha_composite(body_rgba, ov_sil).convert("RGB")

    # 3.5 防盲区可视化：在忽略区域叠加半透明蓝色斜线填充框 + 蓝色描边 + 左上角 IGNORED 标签
    if ignore_regions:
        body_rgba = body_img.convert("RGBA")
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ov_draw = ImageDraw.Draw(overlay)
        tag_font = _load_latin_font(max(9, min(12, w // 42)))
        for reg in ignore_regions:
            rx, ry, rw, rh = int(reg["x"]), int(reg["y"]), int(reg["w"]), int(reg["h"])
            rx2, ry2 = rx + rw - 1, ry + rh - 1
            if rw <= 0 or rh <= 0:
                continue
            # 半透明蓝色底填充
            ov_draw.rectangle([rx, ry, rx2, ry2], fill=(32, 128, 240, 56))
            # 45 度蓝色斜线纹理（严格裁剪在区域矩形内）
            step = 10
            for offset in range(-rh, rw + rh, step):
                lx0 = rx + offset
                ly0 = ry
                lx1 = rx + offset - rh
                ly1 = ry + rh
                # Liang-Barsky 风格简单裁剪到 [rx, rx2] x [ry, ry2]
                pts: list[tuple[int, int]] = []
                # 直线方程：x + y = rx + ry + offset
                c_val = rx + ry + offset
                for cx_test in (rx, rx2):
                    cy_test = c_val - cx_test
                    if ry <= cy_test <= ry2:
                        pts.append((cx_test, cy_test))
                for cy_test in (ry, ry2):
                    cx_test = c_val - cy_test
                    if rx <= cx_test <= rx2:
                        pts.append((cx_test, cy_test))
                uniq_pts = list(dict.fromkeys(pts))
                if len(uniq_pts) >= 2:
                    ov_draw.line([uniq_pts[0], uniq_pts[1]], fill=(32, 128, 240, 148), width=1)
            # 醒目蓝色描边
            ov_draw.rectangle([rx, ry, rx2, ry2], outline=(24, 108, 224, 240), width=2)
            # 左上角 IGNORED 标签
            tag_txt = "IGNORED"
            tb = ov_draw.textbbox((0, 0), tag_txt, font=tag_font)
            tw_tag = (tb[2] - tb[0]) + 8
            th_tag = (tb[3] - tb[1]) + 4
            tx2 = min(rx2, rx + tw_tag)
            ty2 = min(ry2, ry + th_tag)
            if tx2 > rx + 4 and ty2 > ry + 4:
                ov_draw.rectangle([rx, ry, tx2, ty2], fill=(24, 108, 224, 235))
                ov_draw.text((rx + 4, ry + 1), tag_txt, fill=(255, 255, 255, 255), font=tag_font)
        body_img = Image.alpha_composite(body_rgba, overlay).convert("RGB")

    # 4. 拼接底部深色指标状态条（纯英文/数字，自适应字号防裁切防重叠）
    status_word = "PASS" if ok else "FAIL"
    pct_label = _format_diff_pct_label(diff_pixels, diff_pct)
    sil_suffix = f" | FP SILENCED {silenced_count}" if silenced_count > 0 else ""
    line1 = (
        f"DIFF {status_word} | SSIM {ssim:.4f} | "
        f"DIFF {pct_label} ({diff_pixels:,} px) | "
        f"dE P95 {delta_e_p95:.1f} | AA {aa_pixels:,} px{sil_suffix}"
    )
    has_partial_mask = (
        not no_effective_region
        and masked_pixels > 0
        and effective_pixels is not None
        and effective_diff_pct is not None
        and (masked_pixels + effective_pixels) > 0
    )
    if no_effective_region:
        line1 = "DIFF FAIL | NO EFFECTIVE REGION (100% MASKED)"
    elif has_partial_mask:
        eff_share_pct = (effective_pixels / (masked_pixels + effective_pixels)) * 100.0  # type: ignore[operator]
        eff_diff_label = _format_diff_pct_label(diff_pixels, effective_diff_pct)  # type: ignore[arg-type]
        line1 = (
            f"DIFF {status_word} | SSIM {ssim:.4f} | "
            f"DIFF {pct_label} (effDiff {eff_diff_label}, eff={eff_share_pct:.1f}%) | "
            f"eff dE P95 {delta_e_p95:.1f} | AA {aa_pixels:,} px{sil_suffix}"
        )
    thresh_str = f"{delta_e_threshold:g}"
    legend_items = [
        ((184, 189, 198), "SAME"),
        ((245, 176, 48), "AA IGNORED"),
        ((232, 28, 107), f"DIFF >{thresh_str} dE"),
    ]
    if silenced_count > 0:
        legend_items.append(((34, 168, 154), "FP SILENCED"))
    if ignore_regions:
        legend_items.append(((32, 128, 240), "IGNORED REGION"))

    pad_x = max(14, min(20, w // 22))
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
        if no_effective_region:
            line1 = "FAIL | 100% MASKED"
        elif has_partial_mask:
            eff_share_pct = (effective_pixels / (masked_pixels + effective_pixels)) * 100.0  # type: ignore[operator]
            eff_diff_label = _format_diff_pct_label(diff_pixels, effective_diff_pct)  # type: ignore[arg-type]
            line1 = f"{status_word} | {pct_label} | effDiff {eff_diff_label} eff={eff_share_pct:.1f}% | dE {delta_e_p95:.1f}"
        else:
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
    h1 = max(13, b1[3] - b1[1])
    b2 = probe_draw.textbbox((0, 0), "DIFF >2.3 dE", font=font2)
    h2 = max(12, b2[3] - b2[1])
    row_gap = 10
    pad_y = 11
    bar_h = pad_y * 2 + h1 + row_gap + h2 + 4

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
    page_key: str = "",
    baseline_digest: str = "",
    delta_e_threshold: float = 2.3,
    max_diff_ratio: float = 0.01,
    ignore_antialiasing: bool = True,
    resize_mode: str = "pad",
    ignore_regions: list[str | tuple[float, float, float, float] | dict[str, Any]] | None = None,
    ignore_fingerprints: set[str] | list[str] | str | Path | None = None,
) -> dict[str, Any]:
    """执行感知像素级视觉回归比对（支持动态忽略区域遮罩与 Argos 级连通域指纹精准静默）。"""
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

    resolved_baseline_digest = (
        baseline_digest.strip().lower()
        if baseline_digest
        else hashlib.sha256(b_path.read_bytes()).hexdigest()[:12]
    )
    before_raw = _load_rgb_image(b_path)
    after_raw = _load_rgb_image(a_path)
    before_size = [int(before_raw.width), int(before_raw.height)]
    after_size = [int(after_raw.width), int(after_raw.height)]

    before_aligned, after_aligned, size_mismatch = _align_images(before_raw, after_raw, resize_mode)
    arr1 = np.asarray(before_aligned, dtype=np.uint8)
    arr2 = np.asarray(after_aligned, dtype=np.uint8)
    h, w, _ = arr1.shape

    parsed_ignore_regions = _parse_ignore_regions(ignore_regions, w, h)
    ignore_fp_set = _parse_ignore_fingerprints(ignore_fingerprints)
    v2_ignore_fps = {fp for fp in ignore_fp_set if fp.startswith(("v2:", "v2@"))}
    legacy_ignore_fps = sorted(fp for fp in ignore_fp_set if not fp.startswith(("v2:", "v2@")))
    legacy_fingerprint_warnings = [
        f"旧版指纹 '{lfp}' 缺少颜色与内容校验，已拒绝静默放行，请人工复核并升级为 v2: 指纹"
        for lfp in legacy_ignore_fps
    ]

    arr1_eval = arr1.copy()
    arr2_eval = arr2.copy()
    ignore_mask = np.zeros((h, w), dtype=bool)
    if parsed_ignore_regions:
        # ignore_mask initialized before branch
        for reg in parsed_ignore_regions:
            rx, ry, rw, rh = int(reg["x"]), int(reg["y"]), int(reg["w"]), int(reg["h"])
            ignore_mask[ry : ry + rh, rx : rx + rw] = True
        arr2_eval[ignore_mask] = arr1_eval[ignore_mask]

    total_pixels = int(h * w)
    masked_pixels = int(np.count_nonzero(ignore_mask))
    masked_ratio = (masked_pixels / total_pixels) if total_pixels > 0 else 0.0
    effective_pixels = max(0, total_pixels - masked_pixels)
    no_effective_region = bool(effective_pixels == 0)
    delta_e = _compute_delta_e76(arr1_eval, arr2_eval)
    y1 = _compute_luminance(arr1_eval)
    y2 = _compute_luminance(arr2_eval)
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
    if effective_pixels > 0:
        effective_diff_ratio: float | None = diff_pixels / effective_pixels
        effective_diff_pct: float | None = effective_diff_ratio * 100.0
    else:
        effective_diff_ratio = None
        effective_diff_pct = None

    # Argos 级连通域变更指纹提取与精准静默判定
    diff_regions, silenced_pixels = _compute_diff_fingerprints(
        diff_mask,
        v2_ignore_fps,
        arr1_eval,
        arr2_eval,
        page_key=page_key,
        baseline_digest=resolved_baseline_digest,
        min_area=16,
    )
    active_fingerprints = [r["fingerprint"] for r in diff_regions if not r["ignored_by_fingerprint"]]
    silenced_fingerprints = [r["fingerprint"] for r in diff_regions if r["ignored_by_fingerprint"]]
    silenced_count = len(silenced_fingerprints)

    unmatched_diff_pixels = max(0, diff_pixels - silenced_pixels)
    unmatched_diff_ratio = (unmatched_diff_pixels / total_pixels) if total_pixels > 0 else 0.0
    status_reason = ""
    if no_effective_region:
        silenced_by_fingerprint = False
        ok = False
        status_reason = "无有效比较区域：忽略遮罩覆盖了 100% 图像像素"
    elif diff_regions and len(active_fingerprints) == 0 and silenced_count > 0 and unmatched_diff_ratio <= float(max_diff_ratio):
        silenced_by_fingerprint = True
        ok = True
    else:
        silenced_by_fingerprint = False
        # 若存在未静默的新指纹且原始差异超限（或未静默部分超限），则判定失败
        ok = bool(diff_ratio <= float(max_diff_ratio))

    delta_e_mean = float(np.mean(delta_e)) if total_pixels > 0 else 0.0
    delta_e_p95 = float(np.percentile(delta_e, 95)) if total_pixels > 0 else 0.0
    delta_e_max = float(np.max(delta_e)) if total_pixels > 0 else 0.0
    if effective_pixels > 0 and masked_pixels > 0:
        eff_de_vals = delta_e[~ignore_mask]
        effective_delta_e_p95: float | None = float(np.percentile(eff_de_vals, 95)) if eff_de_vals.size > 0 else 0.0
    elif effective_pixels > 0:
        effective_delta_e_p95 = delta_e_p95
    else:
        effective_delta_e_p95 = None

    silenced_region_objs = [r for r in diff_regions if r.get("ignored_by_fingerprint")]
    display_de_p95 = effective_delta_e_p95 if (masked_pixels > 0 and effective_delta_e_p95 is not None) else delta_e_p95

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
            delta_e_p95=display_de_p95,
            aa_pixels=aa_pixels,
            delta_e_threshold=float(delta_e_threshold),
            ignore_antialiasing=bool(ignore_antialiasing),
            ignore_regions=parsed_ignore_regions,
            masked_pixels=masked_pixels,
            effective_pixels=effective_pixels,
            effective_diff_pct=effective_diff_pct,
            no_effective_region=no_effective_region,
            silenced_regions=silenced_region_objs,
            silenced_count=silenced_count,
        )
        heatmap_str = str(hm_path.resolve())

    return {
        "ok": ok,
        "passed": ok,
        "ssim": round(ssim_val, 4),
        "delta_e_mean": round(delta_e_mean, 4),
        "delta_e_p95": round(delta_e_p95, 4),
        "effective_delta_e_p95": round(effective_delta_e_p95, 4) if effective_delta_e_p95 is not None else None,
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
        "ignore_regions": parsed_ignore_regions,
        "diff_regions": diff_regions,
        "active_fingerprints": active_fingerprints,
        "silenced_fingerprints": silenced_fingerprints,
        "silenced_count": silenced_count,
        "silenced_by_fingerprint": silenced_by_fingerprint,
        "status_reason": status_reason,
        "no_effective_region": no_effective_region,
        "masked_pixels": masked_pixels,
        "masked_ratio": round(masked_ratio, 6),
        "effective_pixels": effective_pixels,
        "effective_diff_ratio": round(effective_diff_ratio, 6) if effective_diff_ratio is not None else None,
        "effective_diff_pct": round(effective_diff_pct, 4) if effective_diff_pct is not None else None,
        "baseline_digest": resolved_baseline_digest,
        "legacy_fingerprint_warnings": legacy_fingerprint_warnings,
        "heatmap_path": heatmap_str,
    }
