"""计算视觉显著性热力图与焦点层级审计器（Hou & Zhang, CVPR 2007 Spectral Residual，MIT，零新增依赖）。"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

_CV2_SENTINEL = object()
_CV2_MOD: Any = _CV2_SENTINEL
_INFERNO_STOPS_CACHE: Any = None


from _common import find_system_font, has_cjk

def _get_cv2() -> Any:
    global _CV2_MOD
    if _CV2_MOD is _CV2_SENTINEL:
        try:
            import cv2 as _cv2  # type: ignore[import-not-found]
            _CV2_MOD = _cv2
        except ImportError:
            _CV2_MOD = None
    return _CV2_MOD

def _get_inferno_stops() -> Any:
    global _INFERNO_STOPS_CACHE
    if _INFERNO_STOPS_CACHE is None:
        import numpy as np
        _INFERNO_STOPS_CACHE = np.array(_INFERNO_STOPS_RAW, dtype=np.float32)
    return _INFERNO_STOPS_CACHE


# 10-stop Inferno-inspired colormap anchors (RGB in 0..255) for pure-numpy fallback.
_INFERNO_STOPS_RAW: tuple[tuple[int, int, int], ...] = (
    (0, 0, 4), (27, 12, 65), (74, 12, 107), (120, 28, 109), (165, 44, 96),
    (207, 68, 70), (237, 105, 37), (251, 155, 6), (247, 209, 61), (252, 255, 164),
)


def _load_label_font(size: int = 13, *, cjk: bool = False):
    from PIL import ImageFont
    font_path = find_system_font(cjk=cjk)
    if font_path is not None:
        try:
            return ImageFont.truetype(str(font_path), size)
        except OSError:
            pass
    return ImageFont.load_default()


def _box_filter_3x3_numpy(arr: np.ndarray) -> np.ndarray:
    """Pure-numpy 3x3 box average with edge replication padding."""
    import numpy as np
    padded = np.pad(arr, 1, mode="edge")
    return (
        padded[:-2, :-2]
        + padded[:-2, 1:-1]
        + padded[:-2, 2:]
        + padded[1:-1, :-2]
        + padded[1:-1, 1:-1]
        + padded[1:-1, 2:]
        + padded[2:, :-2]
        + padded[2:, 1:-1]
        + padded[2:, 2:]
    ) / 9.0


def _gaussian_blur_numpy(arr: np.ndarray, *, sigma: float = 2.5, ksize: int = 9) -> np.ndarray:
    """Separable 2D Gaussian blur implemented with pure numpy."""
    import numpy as np
    half = ksize // 2
    xs = np.arange(-half, half + 1, dtype=np.float64)
    kernel = np.exp(-(xs * xs) / (2.0 * sigma * sigma))
    kernel /= kernel.sum()

    pad_h = np.pad(arr, ((0, 0), (half, half)), mode="edge")
    tmp = np.zeros_like(arr, dtype=np.float64)
    for idx, w in enumerate(kernel):
        tmp += w * pad_h[:, idx : idx + arr.shape[1]]

    pad_v = np.pad(tmp, ((half, half), (0, 0)), mode="edge")
    out = np.zeros_like(arr, dtype=np.float64)
    for idx, w in enumerate(kernel):
        out += w * pad_v[idx : idx + arr.shape[0], :]
    return out


def _apply_inferno_colormap(norm_map: np.ndarray) -> np.ndarray:
    """Map a [0, 1] float32 saliency map to an RGB uint8 Inferno heatmap."""
    import numpy as np
    cv2 = _get_cv2()
    clipped = np.clip(norm_map, 0.0, 1.0)
    if cv2 is not None:
        gray_u8 = (clipped * 255.0).round().astype(np.uint8)
        bgr = cv2.applyColorMap(gray_u8, cv2.COLORMAP_INFERNO)
        return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)

    # Pure-numpy piecewise linear interpolation across _INFERNO_STOPS.
    inferno_stops = _get_inferno_stops()
    n_seg = len(inferno_stops) - 1
    scaled = clipped * n_seg
    idx0 = np.clip(np.floor(scaled).astype(np.int32), 0, n_seg - 1)
    idx1 = np.clip(idx0 + 1, 0, n_seg)
    frac = (scaled - idx0)[..., None]
    rgb = inferno_stops[idx0] * (1.0 - frac) + inferno_stops[idx1] * frac
    return np.clip(rgb.round(), 0, 255).astype(np.uint8)


def _resize_saliency(arr: np.ndarray, width: int, height: int) -> np.ndarray:
    if arr.shape == (height, width):
        return arr
    import numpy as np
    from PIL import Image
    cv2 = _get_cv2()
    if cv2 is not None:
        return cv2.resize(arr, (width, height), interpolation=cv2.INTER_LINEAR)
    pil_im = Image.fromarray(arr.astype(np.float32), mode="F")
    resized = pil_im.resize((width, height), Image.Resampling.BILINEAR)
    return np.asarray(resized, dtype=np.float32)


def compute_saliency_map(
    image_path: Path | str,
    *,
    work_size: int = 128,
) -> tuple[np.ndarray, dict[str, Any]]:
    """计算单张图像的 Hou & Zhang (CVPR 2007) 频谱残差显著性热力图（归一化至 [0, 1]）。"""
    path = Path(image_path)
    import numpy as np
    from PIL import Image, ImageOps
    cv2 = _get_cv2()
    if work_size < 16:
        raise ValueError("work_size 必须 >= 16。")

    with Image.open(path) as raw:
        orig_w, orig_h = raw.size
        gray = ImageOps.grayscale(raw)
        small = gray.resize((work_size, work_size), Image.Resampling.BILINEAR)
        arr = np.asarray(small, dtype=np.float64)

    # 1. 2D FFT -> log-amplitude & phase
    fft = np.fft.fft2(arr)
    log_amp = np.log(np.abs(fft) + 1e-8)
    phase = np.angle(fft)

    # 2. Local average log-amplitude (3x3 box filter) & spectral residual
    if cv2 is not None:
        avg_log_amp = cv2.blur(log_amp, (3, 3))
        backend = "cv2"
    else:
        avg_log_amp = _box_filter_3x3_numpy(log_amp)
        backend = "numpy_pil"

    spectral_residual = log_amp - avg_log_amp

    # 3. Inverse FFT squared -> spatial saliency map
    reconstructed = np.fft.ifft2(np.exp(spectral_residual + 1j * phase))
    saliency_small = np.abs(reconstructed) ** 2

    # 4. Gaussian smoothing
    if cv2 is not None:
        saliency_small = cv2.GaussianBlur(saliency_small, (9, 9), 2.5)
    else:
        saliency_small = _gaussian_blur_numpy(saliency_small, sigma=2.5, ksize=9)

    # 5. Upsample back to original resolution and normalize to [0, 1]
    saliency = _resize_saliency(saliency_small, orig_w, orig_h).astype(np.float64)
    s_min = float(saliency.min())
    s_max = float(saliency.max())
    if s_max - s_min > 1e-12:
        norm_map = ((saliency - s_min) / (s_max - s_min)).astype(np.float32)
    else:
        norm_map = np.zeros((orig_h, orig_w), dtype=np.float32)

    meta: dict[str, Any] = {
        "file": path.name,
        "size": [orig_w, orig_h],
        "work_size": work_size,
        "backend": backend,
        "min_raw": round(s_min, 6),
        "max_raw": round(s_max, 6),
        "mean": round(float(norm_map.mean()), 4),
    }
    return norm_map, meta


def _extract_top_focal_points(
    saliency: np.ndarray,
    *,
    top_k: int = 3,
    min_intensity: float = 0.05,
) -> list[dict[str, Any]]:
    """使用非极大值抑制（NMS）提取前 top_k 个显著焦点中心。"""
    h, w = saliency.shape
    import numpy as np
    if float(saliency.max()) <= 1e-6:
        return []

    work = saliency.copy()
    ry = max(4, h // 8)
    rx = max(4, w // 8)
    yy, xx = np.ogrid[:h, :w]
    points: list[dict[str, Any]] = []

    for rank in range(1, top_k + 1):
        flat_idx = int(np.argmax(work))
        py, px = divmod(flat_idx, w)
        val = float(work[py, px])
        if rank > 1 and val < min_intensity:
            break
        points.append(
            {
                "rank": rank,
                "x_norm": round(px / max(1, w - 1), 4),
                "y_norm": round(py / max(1, h - 1), 4),
                "x_px": int(px),
                "y_px": int(py),
                "intensity": round(val, 4),
            }
        )
        # Elliptical NMS suppression around selected peak.
        mask = ((yy - py) / max(1, ry)) ** 2 + ((xx - px) / max(1, rx)) ** 2 <= 1.0
        work[mask] = -1.0
    return points


def _render_saliency_overlay(
    image_path: Path,
    saliency: np.ndarray,
    out_path: Path,
    *,
    alpha: float,
    focal_points: list[dict[str, Any]],
    hierarchy_score: float,
    above_fold_ratio: float,
    focal_concentration: float,
    verdict: str,
) -> Path:
    """渲染叠加显著性热力图、编号焦点准星 (#1/#2/#3) 与底部图例栏的 PNG。"""
    import numpy as np
    from PIL import Image, ImageDraw
    blend_alpha = max(0.0, min(1.0, float(alpha)))
    with Image.open(image_path) as raw:
        base_rgb = np.asarray(raw.convert("RGB"), dtype=np.float32)

    heatmap_rgb = _apply_inferno_colormap(saliency).astype(np.float32)
    blended = np.clip(
        base_rgb * (1.0 - blend_alpha) + heatmap_rgb * blend_alpha, 0, 255
    ).astype(np.uint8)
    overlay = Image.fromarray(blended, mode="RGB")

    h, w = saliency.shape
    legend_h = 56 if h <= 640 else max(72, min(116, round(h * 0.08)))
    canvas_w = max(w, 420)
    canvas = Image.new("RGB", (canvas_w, h + legend_h), (20, 18, 22))
    x_offset = (canvas_w - w) // 2
    canvas.paste(overlay, (x_offset, 0))
    draw = ImageDraw.Draw(canvas)

    need_cjk = has_cjk(image_path.name)
    badge_font = _load_label_font(max(16, min(32, round(min(w, h) * 0.028))), cjk=False)
    legend_font = _load_label_font(max(14, min(26, round(canvas_w * 0.022))), cjk=need_cjk)
    small_font = _load_label_font(max(12, min(22, round(canvas_w * 0.017))), cjk=False)

    reticle_colors = [
        (255, 232, 102),  # #1 bright gold
        (102, 230, 255),  # #2 cyan
        (255, 168, 214),  # #3 soft rose
    ]
    base_radius = max(12, min(34, round(min(w, h) * 0.032)))
    placed_boxes: list[tuple[int, int, int, int]] = []

    for pt in focal_points:
        rank = int(pt["rank"])
        cx = x_offset + int(pt["x_px"])
        cy = int(pt["y_px"])
        r = max(10, base_radius - (rank - 1) * 3)
        color = reticle_colors[(rank - 1) % len(reticle_colors)]

        # Dark outer halo for crisp legibility on any background.
        draw.ellipse((cx - r - 3, cy - r - 3, cx + r + 3, cy + r + 3), outline=(12, 10, 16), width=5)
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=color, width=3)

        tick = max(5, r // 2)
        draw.line((cx - r - tick, cy, cx - r + 2, cy), fill=color, width=2)
        draw.line((cx + r - 2, cy, cx + r + tick, cy), fill=color, width=2)
        draw.line((cx, cy - r - tick, cx, cy - r + 2), fill=color, width=2)
        draw.line((cx, cy + r - 2, cx, cy + r + tick), fill=color, width=2)

        label = f"#{rank}"
        bbox = draw.textbbox((0, 0), label, font=badge_font)
        tw = bbox[2] - bbox[0]
        th = bbox[3] - bbox[1]
        pad_x, pad_y = 10, 6
        bw, bh = tw + pad_x * 2, th + pad_y * 2
        offset_d = r + max(18, round(min(w, h) * 0.03))
        candidates = [
            (cx + offset_d, cy - offset_d - bh // 2),
            (cx - offset_d - bw, cy - offset_d - bh // 2),
            (cx + offset_d, cy + offset_d - bh // 2),
            (cx - offset_d - bw, cy + offset_d - bh // 2),
            (cx - bw // 2, cy - offset_d - bh),
            (cx - bw // 2, cy + offset_d),
        ]
        bx, by = candidates[0]
        for cand_x, cand_y in candidates:
            tx = min(max(x_offset + 8, cand_x), x_offset + w - bw - 8)
            ty = min(max(8, cand_y), h - bh - 8)
            overlap = any(
                not (tx + bw + 6 < px0 or tx > px1 + 6 or ty + bh + 6 < py0 or ty > py1 + 6)
                for (px0, py0, px1, py1) in placed_boxes
            )
            if not overlap:
                bx, by = tx, ty
                break
        else:
            bx = min(max(x_offset + 8, candidates[0][0]), x_offset + w - bw - 8)
            by = min(max(8, candidates[0][1]), h - bh - 8)
        placed_boxes.append((bx, by, bx + bw, by + bh))

        # Crisp leader line from reticle perimeter toward solid badge pill
        px_mid = bx + bw // 2
        py_mid = by + bh // 2
        dx_l, dy_l = px_mid - cx, py_mid - cy
        dist_l = max(1.0, math.hypot(dx_l, dy_l))
        lx0 = int(round(cx + (dx_l / dist_l) * (r + 2)))
        ly0 = int(round(cy + (dy_l / dist_l) * (r + 2)))
        draw.line((lx0, ly0, px_mid, py_mid), fill=(12, 10, 16), width=5)
        draw.line((lx0, ly0, px_mid, py_mid), fill=color, width=2)

        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=6, fill=(15, 23, 42), outline=color, width=2)
        draw.text((bx + pad_x, by + pad_y - bbox[1]), label, fill=(255, 255, 255), font=badge_font)

    # Bottom legend bar
    ly = h
    draw.line((0, ly, canvas_w, ly), fill=(72, 66, 82), width=2)
    summary = (
        f"{image_path.name}  ·  {verdict.upper()}  ·  "
        f"SCORE {hierarchy_score:.1f}/100  ·  "
        f"FOLD {above_fold_ratio * 100:.0f}%  ·  "
        f"CONC {focal_concentration * 100:.0f}%"
    )
    draw.text((18, ly + max(10, legend_h // 8)), summary, fill=(248, 250, 252), font=legend_font)

    # Inferno gradient legend
    bar_w = min(280, max(120, canvas_w // 4))
    bar_h = max(10, legend_h // 7)
    bar_x = 18
    bar_y = ly + int(legend_h * 0.58)
    grad = np.linspace(0.0, 1.0, bar_w, dtype=np.float32)[None, :]
    grad_rgb = _apply_inferno_colormap(np.repeat(grad, bar_h, axis=0))
    canvas.paste(Image.fromarray(grad_rgb, mode="RGB"), (bar_x, bar_y))
    draw.rectangle((bar_x, bar_y, bar_x + bar_w, bar_y + bar_h), outline=(120, 114, 132), width=1)
    draw.text((bar_x + bar_w + 12, bar_y - max(2, bar_h // 4)), "LOW -> HIGH SALIENCY", fill=(215, 222, 232), font=small_font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, format="PNG", optimize=True)
    return out_path


def audit_visual_saliency(
    image_path: Path | str,
    *,
    out_heatmap: Path | str | None = None,
    alpha: float = 0.45,
) -> dict[str, Any]:
    """执行视觉显著性与焦点层级审计，返回焦点分布指标、评分、结论及可选热力图路径。"""
    path = Path(image_path)
    import numpy as np
    saliency, meta = compute_saliency_map(path)
    h, w = saliency.shape
    total_energy = float(saliency.sum())

    if total_energy <= 1e-12:
        above_fold_ratio = 0.5
        cx_norm, cy_norm = 0.5, 0.5
        focal_concentration = 0.0
        hierarchy_score = 0.0
        focal_points: list[dict[str, Any]] = []
        verdict = "scattered"
    else:
        mid_y = max(1, h // 2)
        above_fold_ratio = float(saliency[:mid_y, :].sum() / total_energy)

        # Center of mass weighted by saliency intensity.
        y_coords = np.arange(h, dtype=np.float64)[:, None]
        x_coords = np.arange(w, dtype=np.float64)[None, :]
        cy_px = float((saliency * y_coords).sum() / total_energy)
        cx_px = float((saliency * x_coords).sum() / total_energy)
        cx_norm = cx_px / max(1, w - 1)
        cy_norm = cy_px / max(1, h - 1)

        # Energy share in top-20% most salient pixels.
        flat = saliency.ravel()
        k = max(1, int(math.ceil(flat.size * 0.20)))
        top_vals = np.partition(flat, flat.size - k)[flat.size - k :]
        focal_concentration = float(top_vals.sum() / total_energy)

        # Composite hierarchy score (0..100): rewards concentrated focal mass and low background noise.
        s_mean = float(flat.mean())
        s_max = float(flat.max())
        conc_norm = max(0.0, min(1.0, (focal_concentration - 0.20) / 0.65))
        peak_dominance = max(0.0, min(1.0, 1.0 - (s_mean / max(s_max, 1e-6)) * 2.0))
        hierarchy_score = round((0.65 * conc_norm + 0.35 * peak_dominance) * 100.0, 1)

        focal_points = _extract_top_focal_points(saliency, top_k=3)
        if hierarchy_score >= 65.0:
            verdict = "clear-focal"
        elif hierarchy_score >= 40.0:
            verdict = "balanced"
        else:
            verdict = "scattered"

    result: dict[str, Any] = {
        "file": path.name,
        "size": [w, h],
        "backend": meta["backend"],
        "top_focal_points": focal_points,
        "above_fold_ratio": round(above_fold_ratio, 4),
        "center_of_mass": {
            "x_norm": round(cx_norm, 4),
            "y_norm": round(cy_norm, 4),
            "x_px": int(round(cx_norm * max(1, w - 1))),
            "y_px": int(round(cy_norm * max(1, h - 1))),
        },
        "focal_concentration": round(focal_concentration, 4),
        "hierarchy_score": hierarchy_score,
        "verdict": verdict,
    }

    if out_heatmap is not None:
        hm_path = Path(out_heatmap)
        if hm_path.resolve() == path.resolve():
            raise ValueError("显著性热力图不能覆盖原图，请另选路径。")
        saved = _render_saliency_overlay(
            path,
            saliency,
            hm_path,
            alpha=alpha,
            focal_points=focal_points,
            hierarchy_score=hierarchy_score,
            above_fold_ratio=above_fold_ratio,
            focal_concentration=focal_concentration,
            verdict=verdict,
        )
        result["heatmap_path"] = str(saved)

    return result
