"""yf-design 离线像素级复杂背景文字对比度审计引擎。

吸收 Nano Banana Parallax check-contrast 核心数学（零新增第三方依赖）：
- 严格遵守 ARCH006：PIL / numpy / playwright 仅在函数体内懒导入，禁止顶层 import；
- extract_rendered_text_boxes: 从 Playwright `page` 提取可见文本元素的精确视口边界与计算样式；
- audit_pixel_contrast: 在渲染截图上剥离前景笔画像素，计算背景 WCAG 2.1 相对亮度与 5 项核心指标；
- audit_page_pixel_contrast: 串联截图、边界提取与像素级对比度审计。
"""
from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

_HEX_COLOR_RE = re.compile(r"^#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_RGB_COLOR_RE = re.compile(
    r"rgba?\(\s*(\d+(?:\.\d+)?)\s*[,\s]\s*(\d+(?:\.\d+)?)\s*[,\s]\s*(\d+(?:\.\d+)?)",
    re.IGNORECASE,
)

_EXTRACT_TEXT_BOXES_JS = r"""(opts) => {
    const rootSelector = opts.rootSelector || null;
    const maxBoxes = Math.max(1, Number(opts.maxBoxes || 120));
    const fullPage = Boolean(opts.fullPage);
    const root = rootSelector ? document.querySelector(rootSelector) : document.body;
    if (!root) return [];

    const scrollX = fullPage ? (window.scrollX || document.documentElement.scrollLeft || 0) : 0;
    const scrollY = fullPage ? (window.scrollY || document.documentElement.scrollTop || 0) : 0;
    const vw = fullPage
        ? Math.max(window.innerWidth || 0, document.documentElement.scrollWidth || 0)
        : (window.innerWidth || document.documentElement.clientWidth || 0);
    const vh = fullPage
        ? Math.max(window.innerHeight || 0, document.documentElement.scrollHeight || 0)
        : (window.innerHeight || document.documentElement.clientHeight || 0);
    const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG', 'PATH', 'DEFS']);

    const toHex2 = (v) => {
        const n = Math.max(0, Math.min(255, Math.round(Number(v) || 0)));
        return n.toString(16).padStart(2, '0');
    };

    const parseColorHex = (raw) => {
        if (!raw || typeof raw !== 'string') return '#000000';
        const s = raw.trim();
        if (s.startsWith('#')) {
            const h = s.slice(1);
            if (h.length === 3) {
                return '#' + h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
            }
            if (h.length >= 6) {
                return '#' + h.slice(0, 6).toLowerCase();
            }
        }
        const m = s.match(/rgba?\(\s*([\d.]+)\s*[,\s]\s*([\d.]+)\s*[,\s]\s*([\d.]+)/i);
        if (m) {
            return '#' + toHex2(m[1]) + toHex2(m[2]) + toHex2(m[3]);
        }
        return '#000000';
    };

    const parseFontWeight = (raw) => {
        if (!raw) return 400;
        const s = String(raw).trim().toLowerCase();
        if (s === 'normal') return 400;
        if (s === 'bold' || s === 'bolder') return 700;
        if (s === 'lighter') return 300;
        const n = parseInt(s, 10);
        return Number.isFinite(n) && n > 0 ? n : 400;
    };

    const isVisibleElement = (el) => {
        let cur = el;
        while (cur && cur.nodeType === 1) {
            if (SKIP_TAGS.has(cur.tagName)) return false;
            const st = getComputedStyle(cur);
            if (st.display === 'none' || st.visibility === 'hidden' || st.visibility === 'collapse') {
                return false;
            }
            const op = parseFloat(st.opacity ?? '1');
            if (Number.isFinite(op) && op <= 0.01) return false;
            cur = cur.parentElement;
        }
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
    };

    const buildSelector = (el) => {
        if (el.id) return '#' + el.id;
        if (el.dataset && el.dataset.yfEdit) return `[data-yf-edit="${el.dataset.yfEdit}"]`;
        if (el.dataset && el.dataset.yfLayer) return `[data-yf-layer="${el.dataset.yfLayer}"]`;
        const tag = (el.tagName || 'el').toLowerCase();
        const cls = (typeof el.className === 'string'
            ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.')
            : '');
        return cls ? `${tag}.${cls}` : tag;
    };

    const getLabel = (el, idx) => {
        if (el.dataset && (el.dataset.yfEdit || el.dataset.yfLayer)) {
            return el.dataset.yfEdit || el.dataset.yfLayer;
        }
        if (el.id) return '#' + el.id;
        const sel = buildSelector(el);
        return `${sel}#${idx}`;
    };

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const byEl = new Map();
    let node;
    while ((node = walker.nextNode())) {
        const text = (node.nodeValue || '').replace(/\s+/g, ' ').trim();
        if (!text) continue;
        const el = node.parentElement;
        if (!el || SKIP_TAGS.has(el.tagName)) continue;
        if (!isVisibleElement(el)) continue;

        const range = document.createRange();
        range.selectNodeContents(node);
        const rect = range.getBoundingClientRect();
        if (!rect || rect.width <= 1 || rect.height <= 1) continue;

        const rLeft = rect.left + scrollX;
        const rTop = rect.top + scrollY;
        const rRight = rect.right + scrollX;
        const rBottom = rect.bottom + scrollY;

        const existing = byEl.get(el);
        if (!existing) {
            byEl.set(el, {
                texts: [text],
                x0: rLeft,
                y0: rTop,
                x1: rRight,
                y1: rBottom,
            });
        } else {
            existing.texts.push(text);
            existing.x0 = Math.min(existing.x0, rLeft);
            existing.y0 = Math.min(existing.y0, rTop);
            existing.x1 = Math.max(existing.x1, rRight);
            existing.y1 = Math.max(existing.y1, rBottom);
        }
    }

    const results = [];
    let idx = 0;
    for (const [el, info] of byEl.entries()) {
        if (results.length >= maxBoxes) break;
        const x0 = vw > 0 ? Math.max(0, info.x0) : info.x0;
        const y0 = vh > 0 ? Math.max(0, info.y0) : info.y0;
        const x1 = vw > 0 ? Math.min(vw, info.x1) : info.x1;
        const y1 = vh > 0 ? Math.min(vh, info.y1) : info.y1;
        if (x1 - x0 <= 1 || y1 - y0 <= 1) continue;

        const st = getComputedStyle(el);
        const fontSize = parseFloat(st.fontSize || '16');
        const fullText = info.texts.join(' ').trim();
        results.push({
            label: getLabel(el, idx),
            text: fullText.slice(0, 120),
            color: parseColorHex(st.color || '#000000'),
            font_size_px: Number.isFinite(fontSize) ? Math.round(fontSize * 100) / 100 : 16.0,
            font_weight: parseFontWeight(st.fontWeight),
            x0: Math.round(x0 * 100) / 100,
            y0: Math.round(y0 * 100) / 100,
            x1: Math.round(x1 * 100) / 100,
            y1: Math.round(y1 * 100) / 100,
            selector: buildSelector(el),
        });
        idx += 1;
    }
    return results;
}"""


def _parse_color_to_rgb(raw: str) -> tuple[int, int, int]:
    """将 #rrggbb / #rgb / rgb() / rgba() 解析为 (r, g, b) 整数元组。"""
    text = (raw or "").strip()
    m_hex = _HEX_COLOR_RE.match(text)
    if m_hex:
        h = m_hex.group(1)
        if len(h) == 3:
            h = "".join(ch * 2 for ch in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))
    m_rgb = _RGB_COLOR_RE.match(text)
    if m_rgb:
        return (
            max(0, min(255, int(round(float(m_rgb.group(1)))))),
            max(0, min(255, int(round(float(m_rgb.group(2)))))),
            max(0, min(255, int(round(float(m_rgb.group(3)))))),
        )
    return (0, 0, 0)


def _rgb_to_hex(rgb: tuple[int, int, int]) -> str:
    return f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"


def _srgb_channel_to_linear(val: float) -> float:
    c = max(0.0, min(1.0, val / 255.0))
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _relative_luminance_rgb(rgb: tuple[int, int, int]) -> float:
    r = _srgb_channel_to_linear(float(rgb[0]))
    g = _srgb_channel_to_linear(float(rgb[1]))
    b = _srgb_channel_to_linear(float(rgb[2]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _wcag_required_ratio(
    font_size_px: float,
    font_weight: int,
    min_ratio_override: float | None = None,
) -> float:
    if min_ratio_override is not None:
        return float(min_ratio_override)
    is_large = font_size_px >= 24.0 or (font_size_px >= 18.66 and font_weight >= 700)
    return 3.0 if is_large else 4.5


def extract_rendered_text_boxes(
    page: Any,
    *,
    root_selector: str | None = None,
    max_boxes: int = 120,
    full_page: bool = False,
) -> list[dict[str, Any]]:
    """从 Playwright 页面提取可见文本元素的精确边界与前景色样式。"""
    raw = page.evaluate(
        _EXTRACT_TEXT_BOXES_JS,
        {
            "rootSelector": root_selector,
            "maxBoxes": max(1, int(max_boxes)),
            "fullPage": bool(full_page),
        },
    )
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        rgb = _parse_color_to_rgb(str(item.get("color", "#000000")))
        out.append(
            {
                "label": str(item.get("label", "")),
                "text": str(item.get("text", "")),
                "color": _rgb_to_hex(rgb),
                "font_size_px": float(item.get("font_size_px", 16.0)),
                "font_weight": int(item.get("font_weight", 400)),
                "x0": float(item.get("x0", 0.0)),
                "y0": float(item.get("y0", 0.0)),
                "x1": float(item.get("x1", 0.0)),
                "y1": float(item.get("y1", 0.0)),
                "selector": str(item.get("selector", "")),
            }
        )
    return out


def audit_pixel_contrast(
    image_path: Path | str,
    text_boxes: list[dict[str, Any]],
    *,
    max_luma_std: float = 0.20,
    worst_factor: float = 0.85,
    allow_busy_bg: bool = False,
    min_ratio_override: float | None = None,
    viewport_size: tuple[int, int] | None = None,
    code_prefix: str = "R14",
) -> dict[str, Any]:
    """基于真实渲染截图执行离线像素级复杂背景文字对比度审计。"""
    from PIL import Image
    import numpy as np

    img_path = Path(image_path)
    with Image.open(img_path) as im:
        rgb_arr = np.asarray(im.convert("RGB"), dtype=np.float32)

    img_h, img_w = rgb_arr.shape[:2]
    scale_x = 1.0
    scale_y = 1.0
    if viewport_size is not None and len(viewport_size) == 2:
        vw, vh = float(viewport_size[0]), float(viewport_size[1])
        if vw > 0 and vh > 0:
            scale_x = img_w / vw
            # 当截图为 full_page=True 整页图时，img_h 远大于 vh * DPR，须采用各向同性 DPR 避免 Y 轴错位
            expected_vp_h = vh * scale_x
            if img_h > expected_vp_h + 4.0:
                scale_y = scale_x
            else:
                scale_y = img_h / vh

    def _pixels_to_luma(pixels: Any) -> Any:
        c = np.clip(pixels / 255.0, 0.0, 1.0)
        lin = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
        return 0.2126 * lin[..., 0] + 0.7152 * lin[..., 1] + 0.0722 * lin[..., 2]

    def _contrast_from_luma(luma_arr: Any, fg_luma: float) -> Any:
        hi = np.maximum(luma_arr, fg_luma)
        lo = np.minimum(luma_arr, fg_luma)
        return (hi + 0.05) / (lo + 0.05)

    def _fg_bg_mask(pixels: Any, fg_vec: Any) -> Any:
        diff = pixels - fg_vec
        dist = np.sqrt(np.sum(diff * diff, axis=-1))
        return dist > 45.0

    def _dilate_mask_1px(mask_2d: Any) -> Any:
        """纯 numpy 3×3 8-邻域 1px 膨胀，干净吃掉文字笔画边缘的 ClearType / 灰度抗锯齿过渡像素。"""
        h, w = mask_2d.shape
        if h < 3 or w < 3:
            return mask_2d
        padded = np.pad(mask_2d, ((1, 1), (1, 1)), mode="constant", constant_values=False)
        out = mask_2d.copy()
        for dy in range(3):
            for dx in range(3):
                out |= padded[dy : dy + h, dx : dx + w]
        return out

    def _extract_bg_pixels(region_2d: Any, fg_vec: Any) -> Any:
        """从 2D 图像块提取纯背景像素：
        - 若近前景像素占比 > 45%，说明背景本身含大片同色低对比区，保留全区防止漏报；
        - 否则对笔画核心掩码做 1px 膨胀以一并剥离汉字/英文抗锯齿灰边，避免纯色底误报 BUSY-BG。
        """
        if region_2d.size == 0:
            return np.empty((0, 3), dtype=np.float32)
        if region_2d.ndim == 2:
            flat = region_2d
            bg_mask = _fg_bg_mask(flat, fg_vec)
            if 1.0 - float(np.mean(bg_mask)) > 0.45:
                return flat
            kept = flat[bg_mask]
            return kept if kept.shape[0] >= 4 else flat

        # 2D (H, W, 3) 路径：先判原始核心前景占比，再做 1px 抗锯齿膨胀剔除
        diff = region_2d - fg_vec
        dist = np.sqrt(np.sum(diff * diff, axis=-1))
        fg_core = dist <= 55.0
        fg_like_ratio = float(np.mean(fg_core))
        if fg_like_ratio > 0.45:
            return region_2d.reshape(-1, 3)
        # 膨胀 1px 吃掉笔画边缘抗锯齿灰像素
        fg_dilated = _dilate_mask_1px(fg_core)
        bg_2d = ~fg_dilated
        kept = region_2d[bg_2d]
        if kept.shape[0] >= 8:
            return kept
        # 若细密小字膨胀后剩余过少，退回未膨胀的纯净背景掩码
        kept_raw = region_2d[~fg_core]
        return kept_raw if kept_raw.shape[0] >= 4 else region_2d.reshape(-1, 3)

    pad_base = max(2, int(round(2.5 * max(scale_x, scale_y))))
    ring_outer_pad = max(4, int(round(6.0 * max(scale_x, scale_y))))
    ring_inner_pad = max(2, int(round(3.0 * max(scale_x, scale_y))))

    items: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    failed_count = 0
    busy_bg_count = 0

    for box in text_boxes:
        if not isinstance(box, dict):
            continue
        label = str(box.get("label", ""))
        selector = str(box.get("selector", ""))
        text = str(box.get("text", ""))
        fg_rgb = _parse_color_to_rgb(str(box.get("color", "#000000")))
        fg_hex = _rgb_to_hex(fg_rgb)
        fg_vec = np.asarray(fg_rgb, dtype=np.float32)
        fg_luma = _relative_luminance_rgb(fg_rgb)
        font_size_px = float(box.get("font_size_px", 16.0))
        font_weight = int(box.get("font_weight", 400))

        bx0 = int(round(float(box.get("x0", 0.0)) * scale_x))
        by0 = int(round(float(box.get("y0", 0.0)) * scale_y))
        bx1 = int(round(float(box.get("x1", 0.0)) * scale_x))
        by1 = int(round(float(box.get("y1", 0.0)) * scale_y))

        bx0_c = max(0, min(img_w - 1, bx0))
        by0_c = max(0, min(img_h - 1, by0))
        bx1_c = max(bx0_c + 1, min(img_w, bx1))
        by1_c = max(by0_c + 1, min(img_h, by1))

        # 采样外扩 2-3px 的文字区域，并结合外扩环带（无文字笔画）防止同色/分裂背景漏报
        sx0 = max(0, bx0_c - pad_base)
        sy0 = max(0, by0_c - pad_base)
        sx1 = min(img_w, bx1_c + pad_base)
        sy1 = min(img_h, by1_c + pad_base)
        patch = rgb_arr[sy0:sy1, sx0:sx1]

        ox0 = max(0, bx0_c - ring_outer_pad)
        oy0 = max(0, by0_c - ring_outer_pad)
        ox1 = min(img_w, bx1_c + ring_outer_pad)
        oy1 = min(img_h, by1_c + ring_outer_pad)
        ix0 = max(0, bx0_c - ring_inner_pad)
        iy0 = max(0, by0_c - ring_inner_pad)
        ix1 = min(img_w, bx1_c + ring_inner_pad)
        iy1 = min(img_h, by1_c + ring_inner_pad)
        outer_patch = rgb_arr[oy0:oy1, ox0:ox1]
        ring_mask = np.ones(outer_patch.shape[:2], dtype=bool)
        ring_mask[iy0 - oy0 : iy1 - oy0, ix0 - ox0 : ix1 - ox0] = False
        ring_pixels = outer_patch[ring_mask]

        # 检查外扩纯背景环带是否已存在近前景色像素（说明背景中真有同色区）
        ring_has_fg_like = bool(
            ring_pixels.shape[0] > 0 and float(np.mean(~_fg_bg_mask(ring_pixels, fg_vec))) >= 0.10
        )
        if ring_has_fg_like:
            inner_bg = patch.reshape(-1, 3)
            bg_pixels = np.concatenate([inner_bg, ring_pixels], axis=0)
        else:
            inner_bg = _extract_bg_pixels(patch, fg_vec)
            # 当外扩纯背景环带与内区剔除抗锯齿像素并用时，若仍有少量极细笔画尖端导致离群暗点，
            # 以内区 10%..90% 截尾 + 纯背景环带计算稳健 bg_std，避免纯色底清晰汉字误报 BUSY-BG
            if inner_bg.shape[0] < 16 and ring_pixels.shape[0] > 0:
                bg_pixels = ring_pixels
            elif ring_pixels.shape[0] >= 16:
                bg_pixels = np.concatenate([inner_bg, ring_pixels], axis=0)
            else:
                bg_pixels = inner_bg

        if bg_pixels.shape[0] == 0:
            continue

        bg_luma = _pixels_to_luma(bg_pixels)
        ratios = _contrast_from_luma(bg_luma, fg_luma)

        median_ratio = float(np.percentile(ratios, 50))
        worst_p15_ratio = float(np.percentile(ratios, 15))
        if ring_has_fg_like:
            bg_std = float(np.std(bg_luma))
        else:
            # 截掉 5% 双尾极端抗锯齿残留尖角后再测标准差（纯色底回归 ~0.00，复杂纹理/渐变/地平线仍完整暴露）
            lo_q, hi_q = np.percentile(bg_luma, [5, 95])
            trimmed = bg_luma[(bg_luma >= lo_q) & (bg_luma <= hi_q)]
            bg_std = float(np.std(trimmed)) if trimmed.size >= 8 else float(np.std(bg_luma))

        # 3x2 空间子格最差中位数对比度
        cell_medians: list[float] = []
        pw, ph = patch.shape[1], patch.shape[0]
        for row_i in range(2):
            ry0 = int(round(ph * row_i / 2))
            ry1 = int(round(ph * (row_i + 1) / 2))
            for col_i in range(3):
                cx0 = int(round(pw * col_i / 3))
                cx1 = int(round(pw * (col_i + 1) / 3))
                if ry1 <= ry0 or cx1 <= cx0:
                    continue
                cell_patch = patch[ry0:ry1, cx0:cx1]
                cell_bg = cell_patch.reshape(-1, 3) if ring_has_fg_like else _extract_bg_pixels(cell_patch, fg_vec)
                if cell_bg.shape[0] < 4:
                    continue
                cell_ratios = _contrast_from_luma(_pixels_to_luma(cell_bg), fg_luma)
                cell_medians.append(float(np.median(cell_ratios)))
        worst_cell_ratio = min(cell_medians) if cell_medians else median_ratio

        # 底部 30% 末行区域背景中位数对比度
        ll_y0 = int(round(by0_c + 0.70 * (by1_c - by0_c)))
        ll_y0 = max(0, min(img_h - 1, ll_y0))
        ll_patch = rgb_arr[ll_y0 : min(img_h, by1_c + pad_base), sx0:sx1]
        ll_bg = (
            (ll_patch.reshape(-1, 3) if ring_has_fg_like else _extract_bg_pixels(ll_patch, fg_vec))
            if ll_patch.size > 0
            else np.empty((0, 3), dtype=np.float32)
        )
        if ll_bg.shape[0] >= 4:
            last_line_ratio = float(np.median(_contrast_from_luma(_pixels_to_luma(ll_bg), fg_luma)))
        else:
            last_line_ratio = median_ratio

        req_ratio = _wcag_required_ratio(font_size_px, font_weight, min_ratio_override)
        worst_req = req_ratio * float(worst_factor)

        contrast_reasons: list[str] = []
        if median_ratio < req_ratio:
            contrast_reasons.append(f"median_ratio {median_ratio:.2f} < {req_ratio:.2f}")
        if worst_p15_ratio < worst_req:
            contrast_reasons.append(f"worst_p15_ratio {worst_p15_ratio:.2f} < {worst_req:.2f}")
        if worst_cell_ratio < worst_req:
            contrast_reasons.append(f"worst_cell_ratio {worst_cell_ratio:.2f} < {worst_req:.2f}")
        if last_line_ratio < worst_req:
            contrast_reasons.append(f"last_line_ratio {last_line_ratio:.2f} < {worst_req:.2f}")

        is_busy_bg = (not allow_busy_bg) and (bg_std > float(max_luma_std))
        reasons = list(contrast_reasons)
        if is_busy_bg:
            reasons.append(f"bg_std {bg_std:.3f} > {float(max_luma_std):.3f}")

        passed = len(contrast_reasons) == 0
        if not passed:
            failed_count += 1
            sev = "error" if median_ratio < req_ratio else "warn"
            issues.append(
                {
                    "code": f"{code_prefix}-PIXEL-CONTRAST",
                    "severity": sev,
                    "field": label,
                    "label": label,
                    "selector": selector,
                    "text": text,
                    "bbox": [
                        int(round(float(box.get("x0", 0.0)))),
                        int(round(float(box.get("y0", 0.0)))),
                        int(round(float(box.get("x1", 0.0)) - float(box.get("x0", 0.0)))),
                        int(round(float(box.get("y1", 0.0)) - float(box.get("y0", 0.0)))),
                    ],
                    "message": f'文本 "{label}" 像素对比度不足：' + "；".join(contrast_reasons),
                    "suggestion": "增强文字下方局部蒙版/暗角、提高底色不透明度或调整文字颜色以达到 WCAG 对比度要求。",
                }
            )

        if is_busy_bg:
            busy_bg_count += 1
            issues.append(
                {
                    "code": f"{code_prefix}-BUSY-BG",
                    "severity": "warn",
                    "field": label,
                    "label": label,
                    "selector": selector,
                    "text": text,
                    "bbox": [
                        int(round(float(box.get("x0", 0.0)))),
                        int(round(float(box.get("y0", 0.0)))),
                        int(round(float(box.get("x1", 0.0)) - float(box.get("x0", 0.0)))),
                        int(round(float(box.get("y1", 0.0)) - float(box.get("y0", 0.0)))),
                    ],
                    "message": f'文本 "{label}" 背景亮度波动过大（bg_std={bg_std:.3f} > {float(max_luma_std):.3f}）',
                    "suggestion": "为文本容器添加柔和底衬、渐变遮罩或高斯模糊背景层以降低视觉噪声。",
                }
            )

        items.append(
            {
                "label": label,
                "selector": selector,
                "text": text,
                "fg_hex": fg_hex,
                "font_size_px": round(font_size_px, 2),
                "font_weight": font_weight,
                "required_ratio": round(req_ratio, 4),
                "median_ratio": round(median_ratio, 4),
                "worst_p15_ratio": round(worst_p15_ratio, 4),
                "worst_cell_ratio": round(worst_cell_ratio, 4),
                "last_line_ratio": round(last_line_ratio, 4),
                "bg_std": round(bg_std, 4),
                "passed": passed,
                "reasons": reasons,
            }
        )

    return {
        "ok": failed_count == 0,
        "checked_count": len(items),
        "failed_count": failed_count,
        "busy_bg_count": busy_bg_count,
        "items": items,
        "issues": issues,
    }


def audit_page_pixel_contrast(
    page: Any,
    screenshot_path: Path | str,
    *,
    root_selector: str | None = None,
    max_luma_std: float = 0.20,
    worst_factor: float = 0.85,
    allow_busy_bg: bool = False,
    min_ratio_override: float | None = None,
    code_prefix: str = "R14",
) -> dict[str, Any]:
    """对 Playwright 页面执行截图（若不存在）、文本边界提取与像素级对比度审计。"""
    shot_path = Path(screenshot_path)
    if not shot_path.exists():
        shot_path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot_path))

    vp_raw = getattr(page, "viewport_size", None)
    viewport_size: tuple[int, int] | None = None
    if isinstance(vp_raw, dict):
        vw = vp_raw.get("width")
        vh = vp_raw.get("height")
        if vw and vh:
            viewport_size = (int(vw), int(vh))

    is_full_page = False
    if viewport_size is not None and shot_path.exists():
        from PIL import Image
        with Image.open(shot_path) as im:
            iw, ih = im.size
        dpr_est = iw / float(viewport_size[0]) if viewport_size[0] > 0 else 1.0
        if ih > viewport_size[1] * dpr_est + 4.0:
            is_full_page = True

    text_boxes = extract_rendered_text_boxes(page, root_selector=root_selector, full_page=is_full_page)
    result = audit_pixel_contrast(
        shot_path,
        text_boxes,
        max_luma_std=max_luma_std,
        worst_factor=worst_factor,
        allow_busy_bg=allow_busy_bg,
        min_ratio_override=min_ratio_override,
        viewport_size=viewport_size,
        code_prefix=code_prefix,
    )
    result["screenshot_path"] = str(shot_path)
    return result


def audit_page_pixel_contrast_as_ui_findings(
    page: Any,
    screenshot_path: Path | str,
    *,
    location_label: str,
    code_prefix: str = "R14",
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """执行页面像素对比度审计，并规范转换为 ui_audit 标准 finding 列表。"""
    pc = audit_page_pixel_contrast(page, screenshot_path, code_prefix=code_prefix)
    ui_findings: list[dict[str, Any]] = []
    for issue in pc.get("issues", []):
        ui_findings.append({
            "rule": "14",
            "code": issue.get("code") or f"{code_prefix}-PIXEL-CONTRAST",
            "severity": issue.get("severity") or "warn",
            "location": issue.get("location") or location_label,
            "evidence": issue.get("evidence") or issue.get("message") or "",
            "fix": issue.get("fix") or issue.get("suggestion") or "提高前景与实测背景像素对比度，或增加半透明底板/遮罩。",
            "retest": issue.get("retest") or "重新运行 ui_audit.py --render --pixel-contrast 确认问题归零。",
        })
    return pc, ui_findings
