"""7 套零 Blender 商业 3D 透视棚拍样机引擎。"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from _common import find_system_font
from palette import (
    ALL_PALETTES,
    build_poster_palette,
    hex_to_oklch,
    nudge_away_from_tailwind,
    oklch_to_hex,
    parse_hex,
    resolve_theme,
)

MOCKUP_SCENES: tuple[str, ...] = (
    "poster-frame",
    "laptop-desk",
    "phone-stand",
    "packaging-box",
    "tote-studio",
    "bottle-cylinder",
    "apparel-hoodie",
)


def _resolve_studio_palette(palette_name: str) -> dict[str, Any]:
    """解析主题色板并提炼温润建筑棚拍环境色（严禁 Tailwind 默认色）。"""
    key = (palette_name or "warm-editorial").strip().lower()
    if key in ALL_PALETTES:
        theme = resolve_theme(palette_name=key) or build_poster_palette()
    else:
        theme = resolve_theme(palette_name="warm-editorial") or build_poster_palette()
    return theme


def _hex_to_rgb_f32(hex_color: str) -> tuple[float, float, float]:
    r, g, b = parse_hex(hex_color)
    return float(r), float(g), float(b)


def _load_rgb_image(path: Path | str) -> Any:
    """读取图片为 uint8 RGB numpy 数组。"""
    import numpy as np
    from PIL import Image

    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"找不到输入画稿文件：{p}")
    with Image.open(p) as im:
        return np.asarray(im.convert("RGB"), dtype=np.uint8)


def _cover_crop(artwork_rgb: Any, target_aspect: float) -> Any:
    """按目标四边形纵横比对画稿执行居中 cover 裁切，绝不拉伸压扁。"""
    h, w = artwork_rgb.shape[:2]
    if h <= 0 or w <= 0 or target_aspect <= 0:
        return artwork_rgb
    src_aspect = w / float(h)
    if abs(src_aspect - target_aspect) < 1e-3:
        return artwork_rgb
    if src_aspect > target_aspect:
        new_w = max(2, int(round(h * target_aspect)))
        x0 = max(0, (w - new_w) // 2)
        return artwork_rgb[:, x0 : x0 + new_w]
    new_h = max(2, int(round(w / target_aspect)))
    y0 = max(0, (h - new_h) // 2)
    return artwork_rgb[y0 : y0 + new_h, :]


def _quad_aspect(quad: list[tuple[float, float]]) -> float:
    """估算目标四边形的物理宽高比。"""
    p0, p1, p2, p3 = quad
    w_top = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    w_bot = math.hypot(p2[0] - p3[0], p2[1] - p3[1])
    h_left = math.hypot(p3[0] - p0[0], p3[1] - p0[1])
    h_right = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    return max(0.15, min(8.0, (w_top + w_bot) / max(1.0, h_left + h_right)))


def _draw_aa_polygon(
    canvas_f32: Any,
    points: list[tuple[float, float]],
    color_rgb: tuple[float, float, float],
    *,
    alpha: float = 1.0,
    feather_sigma: float = 0.0,
    lighting: Any | None = None,
) -> None:
    """在浮点画布上以 2x 超采样抗锯齿方式绘制实心多边形。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    pts_hi = np.round(np.asarray(points, dtype=np.float32) * 2.0).astype(np.int32)
    cv2.fillPoly(mask_hi, [pts_hi], 255)
    mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    if feather_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=feather_sigma, sigmaY=feather_sigma)
    mask = np.clip(mask * float(alpha), 0.0, 1.0)

    fill = np.empty_like(canvas_f32)
    fill[..., 0] = color_rgb[0]
    fill[..., 1] = color_rgb[1]
    fill[..., 2] = color_rgb[2]
    if lighting is not None:
        fill = fill * lighting
    m3 = mask[..., None]
    canvas_f32[:] = canvas_f32 * (1.0 - m3) + fill * m3


def _draw_soft_shadow(
    canvas_f32: Any,
    points: list[tuple[float, float]],
    *,
    opacity: float = 0.28,
    blur_sigma: float = 18.0,
    tint_rgb: tuple[float, float, float] = (18.0, 16.0, 14.0),
) -> None:
    """绘制柔和物理投影（乘性+暗部偏色，避免死黑生硬边缘）。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    pts = np.round(np.asarray(points, dtype=np.float32)).astype(np.int32)
    cv2.fillPoly(mask, [pts], 1.0)
    if blur_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=blur_sigma, sigmaY=blur_sigma)
    alpha = np.clip(mask * float(opacity), 0.0, 0.92)[..., None]
    tint = np.asarray(tint_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - alpha) + tint * alpha


def _draw_soft_ellipse_shadow(
    canvas_f32: Any,
    center: tuple[float, float],
    axes: tuple[float, float],
    angle: float = 0.0,
    *,
    opacity: float = 0.30,
    blur_sigma: float = 16.0,
    tint_rgb: tuple[float, float, float] = (18.0, 16.0, 14.0),
) -> None:
    """绘制柔和椭圆落地影。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    cv2.ellipse(
        mask,
        (int(round(center[0])), int(round(center[1]))),
        (max(1, int(round(axes[0]))), max(1, int(round(axes[1])))),
        float(angle),
        0.0,
        360.0,
        1.0,
        -1,
    )
    if blur_sigma > 0:
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=blur_sigma, sigmaY=blur_sigma)
    alpha = np.clip(mask * float(opacity), 0.0, 0.92)[..., None]
    tint = np.asarray(tint_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - alpha) + tint * alpha


def _warp_plane_onto_canvas(
    canvas_rgb: Any,
    artwork_rgb: Any,
    dst_quad: list[tuple[float, float]],
    *,
    lighting_map: Any | None = None,
    specular_strength: float = 0.0,
    multiply_blend: float = 0.0,
    rounded_mask_px: int = 0,
) -> Any:
    """将画稿按 cover 裁切并经 LANCZOS4 透视映射到目标四边形，叠加抗锯齿掩码、物理光照、材质乘性融合与玻璃高光。"""
    import cv2
    import numpy as np

    h, w = canvas_rgb.shape[:2]
    target_aspect = _quad_aspect(dst_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]

    src_pts = np.array(
        [[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]],
        dtype=np.float32,
    )
    dst_pts = np.array(dst_quad, dtype=np.float32)
    matrix = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped = cv2.warpPerspective(
        cropped,
        matrix,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    # 构造平滑抗锯齿多边形掩码（支持圆角透视掩码）
    if rounded_mask_px > 0:
        mw, mh = 600, max(120, int(round(600.0 / target_aspect)))
        r = max(4, min(mw // 4, mh // 4, int(round(rounded_mask_px * (mw / max(240.0, float(aw)))))))
        src_mask = np.zeros((mh, mw), dtype=np.uint8)
        cv2.rectangle(src_mask, (r, 0), (mw - r, mh), 255, -1)
        cv2.rectangle(src_mask, (0, r), (mw, mh - r), 255, -1)
        for cx, cy in ((r, r), (mw - r, r), (mw - r, mh - r), (r, mh - r)):
            cv2.circle(src_mask, (cx, cy), r, 255, -1)
        m_src = np.array([[0.0, 0.0], [mw - 1.0, 0.0], [mw - 1.0, mh - 1.0], [0.0, mh - 1.0]], dtype=np.float32)
        m_mat = cv2.getPerspectiveTransform(m_src, dst_pts)
        mask = cv2.warpPerspective(
            src_mask.astype(np.float32) / 255.0,
            m_mat,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=0.65, sigmaY=0.65)
    else:
        mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
        pts_hi = np.round(dst_pts * 2.0).astype(np.int32)
        cv2.fillPoly(mask_hi, [pts_hi], 255)
        mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
        mask = cv2.GaussianBlur(mask, (0, 0), sigmaX=0.6, sigmaY=0.6)

    # 乘性材质纹理融合（例如棉麻托特包经纬纹理渗入）
    if multiply_blend > 0.0:
        mb = max(0.0, min(1.0, float(multiply_blend)))
        base_norm = np.clip(canvas_rgb.astype(np.float32) / 255.0, 0.0, 1.0)
        # 适度提亮底纹避免过暗，保留布纹与折痕立体感
        fabric_factor = 0.14 + 0.86 * base_norm
        multiplied = warped * fabric_factor
        warped = warped * (1.0 - mb) + multiplied * mb

    # 物理方向光衰减图
    if lighting_map is not None:
        lmap = np.asarray(lighting_map, dtype=np.float32)
        if lmap.ndim == 2:
            lmap = lmap[..., None]
        warped = warped * lmap

    # 斜向柔和玻璃 / 哑光棚拍高光（screen 混合）
    if specular_strength > 0.0:
        xs = dst_pts[:, 0]
        ys = dst_pts[:, 1]
        x0, x1 = float(xs.min()), float(xs.max())
        y0, y1 = float(ys.min()), float(ys.max())
        yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
        u = (xx - x0) / max(1.0, x1 - x0)
        v = (yy - y0) / max(1.0, y1 - y0)
        diag = u * 0.72 + v * 0.48
        band1 = np.exp(-((diag - 0.34) / 0.16) ** 2)
        band2 = 0.45 * np.exp(-((diag - 0.66) / 0.08) ** 2)
        grad = np.clip((1.0 - u * 0.55 - v * 0.45), 0.0, 1.0) * 0.35
        spec = np.clip((band1 + band2 + grad) * float(specular_strength), 0.0, 0.75)[..., None]
        w_norm = np.clip(warped / 255.0, 0.0, 1.0)
        warped = (1.0 - (1.0 - w_norm) * (1.0 - spec)) * 255.0

    m3 = np.clip(mask, 0.0, 1.0)[..., None]
    out = canvas_rgb.astype(np.float32) * (1.0 - m3) + np.clip(warped, 0.0, 255.0) * m3
    return np.clip(out, 0.0, 255.0)


def _studio_backdrop(
    w: int,
    h: int,
    base_hex: str,
    *,
    horizon_ratio: float | None = None,
    warm_shift: float = 0.0,
    grain: float = 2.2,
) -> Any:
    """生成带物理棚拍渐变与细微建筑肌理的无拼接背景画布。"""
    import numpy as np

    L, C, hue = hex_to_oklch(base_hex)
    # 保证棚拍背景温润柔和不过曝不过暗
    wall_L = max(0.84, min(0.93, L if L >= 0.72 else 0.89))
    wall_C = min(0.022, max(0.006, C * 0.35 + warm_shift))
    top_rgb = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(min(0.96, wall_L + 0.03), wall_C, hue)))
    bot_rgb = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.76, wall_L - 0.07), wall_C * 1.15, hue)))

    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    yn = yy / max(1.0, float(h - 1))
    xn = xx / max(1.0, float(w - 1))

    # 棚拍左上方主光径向柔和衰减
    radial = np.exp(-(((xn - 0.28) ** 2) / 0.42 + ((yn - 0.22) ** 2) / 0.55))
    canvas = np.zeros((h, w, 3), dtype=np.float32)
    for c in range(3):
        base = top_rgb[c] * (1.0 - yn * 0.85) + bot_rgb[c] * (yn * 0.85)
        canvas[..., c] = base * (0.92 + 0.10 * radial)

    if horizon_ratio is not None:
        hy = int(round(h * horizon_ratio))
        desk_top = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.74, wall_L - 0.08), wall_C * 1.3, hue)))
        desk_bot = _hex_to_rgb_f32(nudge_away_from_tailwind(oklch_to_hex(max(0.68, wall_L - 0.14), wall_C * 1.35, hue)))
        t = np.clip((yy[hy:, :] - hy) / max(1.0, float(h - hy)), 0.0, 1.0)
        for c in range(3):
            canvas[hy:, :, c] = desk_top[c] * (1.0 - t) + desk_bot[c] * t
        # 墙面与台面交界柔和环境遮蔽线
        seam = np.exp(-((yy - hy) / 5.5) ** 2)[..., None]
        canvas *= 1.0 - 0.08 * seam

    # 确定性极细建筑微粒（零噪点感）
    if grain > 0:
        rng = np.random.default_rng(5130)
        noise = rng.normal(0.0, grain, size=(h, w, 1)).astype(np.float32)
        canvas = np.clip(canvas + noise, 0.0, 255.0)
    return canvas


def _build_auto_side_panel(theme: dict[str, Any], title: str, width: int = 560, height: int = 860) -> Any:
    """为 packaging-box 自动生成协调的商业包装品牌侧面板（纯色高质感面 + 细饰线 + 条码意象）。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    accent = theme.get("accent", "#B84A27")
    L, C, h = hex_to_oklch(accent)
    panel_hex = nudge_away_from_tailwind(oklch_to_hex(max(0.24, min(0.42, L * 0.78)), min(0.11, C * 0.85), h))
    fg_hex = "#F5F1E8"
    line_hex = nudge_away_from_tailwind(oklch_to_hex(0.78, min(0.04, C * 0.45), h))

    im = Image.new("RGB", (width, height), parse_hex(panel_hex))
    draw = ImageDraw.Draw(im)
    fg = parse_hex(fg_hex)
    line_c = parse_hex(line_hex)

    # 精致双层细框线
    draw.rectangle([34, 34, width - 34, height - 34], outline=line_c, width=2)
    draw.rectangle([48, 48, width - 48, height - 48], outline=line_c, width=1)

    # 顶部简约品牌几何徽记
    cx = width // 2
    draw.ellipse([cx - 34, 116, cx + 34, 184], outline=fg, width=3)
    draw.line([cx - 18, 150, cx + 18, 150], fill=fg, width=2)
    draw.line([cx, 132, cx, 168], fill=fg, width=2)

    font_path = find_system_font(cjk=True) or find_system_font(cjk=False)
    try:
        font_lg = ImageFont.truetype(str(font_path), 30) if font_path else ImageFont.load_default()
        font_sm = ImageFont.truetype(str(font_path), 18) if font_path else ImageFont.load_default()
    except Exception:
        font_lg = ImageFont.load_default()
        font_sm = ImageFont.load_default()

    label = (title or "STUDIO EDITION").strip()[:20]
    draw.text((cx, 248), label, fill=fg, font=font_lg, anchor="mm")
    draw.line([110, 294, width - 110, 294], fill=line_c, width=1)
    draw.text((cx, 336), "CRAFTED · ARCHIVAL QUALITY", fill=line_c, font=font_sm, anchor="mm")

    # 底部白色静音区小号条码饰块
    bx0, by0, bx1, by1 = 128, height - 210, width - 128, height - 96
    draw.rectangle([bx0, by0, bx1, by1], fill=(248, 246, 242))
    bar_x = bx0 + 26
    pattern = (2, 1, 3, 1, 2, 2, 1, 1, 3, 2, 1, 2, 1, 3, 1, 2, 2, 1, 2, 1, 3, 1, 2)
    for idx, w_unit in enumerate(pattern):
        bw = w_unit * 4
        if bar_x + bw >= bx1 - 24:
            break
        if idx % 2 == 0:
            draw.rectangle([bar_x, by0 + 18, bar_x + bw, by1 - 28], fill=(24, 24, 26))
        bar_x += bw + 3
    draw.text((cx, by1 - 14), "6 901234 567892", fill=(36, 36, 38), font=font_sm, anchor="mm")

    return np.asarray(im, dtype=np.uint8)


def _blend_aa_line(
    canvas_f32: Any,
    p0: tuple[float, float],
    p1: tuple[float, float],
    color_rgb: tuple[float, float, float],
    *,
    thickness: int = 1,
    alpha: float = 0.14,
) -> None:
    """在浮点画布上绘制柔和半透明抗锯齿细线，避免生硬不透明亮边。"""
    import cv2
    import numpy as np

    h, w = canvas_f32.shape[:2]
    mask = np.zeros((h, w), dtype=np.float32)
    cv2.line(
        mask,
        (int(round(p0[0])), int(round(p0[1]))),
        (int(round(p1[0])), int(round(p1[1]))),
        1.0,
        max(1, int(thickness)),
        cv2.LINE_AA,
    )
    a = np.clip(mask * float(alpha), 0.0, 1.0)[..., None]
    col = np.asarray(color_rgb, dtype=np.float32).reshape(1, 1, 3)
    canvas_f32[:] = canvas_f32 * (1.0 - a) + col * a


def _sample_artwork_border_rgb(artwork_rgb: Any) -> tuple[float, float, float]:
    """采样画稿四周边缘主色中位数，供包装顶盖与手机状态栏严格承接主色调。"""
    import numpy as np

    h, w = artwork_rgb.shape[:2]
    bh = max(2, int(round(h * 0.06)))
    bw = max(2, int(round(w * 0.05)))
    strips = [
        artwork_rgb[:bh, :, :].reshape(-1, 3),
        artwork_rgb[:, :bw, :].reshape(-1, 3),
        artwork_rgb[:, max(0, w - bw) :, :].reshape(-1, 3),
    ]
    border = np.concatenate(strips, axis=0)
    med = np.median(border, axis=0)
    return float(med[0]), float(med[1]), float(med[2])


def _bilinear_quad_pt(quad: list[tuple[float, float]], u: float, v: float) -> tuple[float, float]:
    """在四边形 (tl, tr, br, bl) 内按双线性参数 (u, v) 插值坐标，保证内外透视严格同心。"""
    p0, p1, p2, p3 = quad
    tx = p0[0] * (1.0 - u) + p1[0] * u
    ty = p0[1] * (1.0 - u) + p1[1] * u
    bx = p3[0] * (1.0 - u) + p2[0] * u
    by = p3[1] * (1.0 - u) + p2[1] * u
    return (tx * (1.0 - v) + bx * v, ty * (1.0 - v) + by * v)


def _render_poster_frame(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 1：美术馆柔光暖灰墙面 + 物理透视校准 3/4 胡桃木 45° 斜拼相框 + 内凹白卡装裱。"""
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], warm_shift=0.006, grain=2.4)

    # 柔和美术馆窗影斜光
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    diag = (xx / w) * 0.78 + (yy / h) * 0.55
    sun_beam = np.exp(-((diag - 0.36) / 0.24) ** 2) * 0.065
    shadow_beam = np.exp(-((diag - 0.88) / 0.20) ** 2) * 0.055
    canvas = np.clip(canvas * (1.0 + sun_beam - shadow_beam)[..., None], 0.0, 255.0)

    # 严格校准右前方相机透视：右缘更近更高 (h_right=972 > h_left=916)，右侧胡桃木外侧厚边向墙面收敛
    outer = [(430.0, 142.0), (1160.0, 114.0), (1160.0, 1086.0), (430.0, 1058.0)]
    depth_dx, depth_dy = 28.0, 10.0
    side_right = [
        outer[1],
        (outer[1][0] + depth_dx, outer[1][1] + depth_dy),
        (outer[2][0] + depth_dx, outer[2][1] - depth_dy),
        outer[2],
    ]
    mat_quad = [
        _bilinear_quad_pt(outer, 0.062, 0.048),
        _bilinear_quad_pt(outer, 0.938, 0.048),
        _bilinear_quad_pt(outer, 0.938, 0.952),
        _bilinear_quad_pt(outer, 0.062, 0.952),
    ]
    art_quad = [
        _bilinear_quad_pt(outer, 0.145, 0.118),
        _bilinear_quad_pt(outer, 0.855, 0.118),
        _bilinear_quad_pt(outer, 0.855, 0.882),
        _bilinear_quad_pt(outer, 0.145, 0.882),
    ]

    # 墙面双层柔和投影（右下方柔影 + 贴墙接触影）
    shadow_far = [
        (outer[0][0] + 28.0, outer[0][1] + 34.0),
        (side_right[1][0] + 38.0, side_right[1][1] + 34.0),
        (side_right[2][0] + 42.0, side_right[2][1] + 42.0),
        (outer[3][0] + 30.0, outer[3][1] + 38.0),
    ]
    shadow_near = [
        (outer[0][0] + 10.0, outer[0][1] + 12.0),
        (side_right[1][0] + 14.0, side_right[1][1] + 12.0),
        (side_right[2][0] + 16.0, side_right[2][1] + 16.0),
        (outer[3][0] + 12.0, outer[3][1] + 14.0),
    ]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.20, blur_sigma=34.0)
    _draw_soft_shadow(canvas, shadow_near, opacity=0.28, blur_sigma=11.0)

    # 胡桃木外框与右侧立体厚度面（带细腻顺纹木质明暗）
    walnut_front = (76.0, 53.0, 39.0)
    walnut_side = (48.0, 33.0, 24.0)
    wood_grain_v = 1.0 + 0.035 * np.sin(xx * 0.42 + np.sin(yy * 0.03) * 1.4)
    wood_grain_h = 1.0 + 0.035 * np.sin(yy * 0.42 + np.sin(xx * 0.03) * 1.4)
    wood_light = (0.93 + 0.11 * (xx / w)) * (0.96 + 0.04 * (1.0 - yy / h))
    side_light = (0.92 + 0.08 * (1.0 - yy / h))[..., None]
    _draw_aa_polygon(canvas, side_right, walnut_side, lighting=side_light)
    # 分别绘制上下左右 4 根 45° 斜拼木条，使木纹方向自然垂直/水平交汇
    bar_top = [outer[0], outer[1], mat_quad[1], mat_quad[0]]
    bar_bot = [mat_quad[3], mat_quad[2], outer[2], outer[3]]
    bar_left = [outer[0], mat_quad[0], mat_quad[3], outer[3]]
    bar_right = [mat_quad[1], outer[1], outer[2], mat_quad[2]]
    _draw_aa_polygon(canvas, bar_top, (82.0, 58.0, 43.0), lighting=(wood_light * wood_grain_h)[..., None])
    _draw_aa_polygon(canvas, bar_bot, (68.0, 47.0, 35.0), lighting=(wood_light * wood_grain_h)[..., None])
    _draw_aa_polygon(canvas, bar_left, walnut_front, lighting=(wood_light * wood_grain_v)[..., None])
    _draw_aa_polygon(canvas, bar_right, (80.0, 56.0, 42.0), lighting=(wood_light * wood_grain_v)[..., None])

    # 四角精致 45° 斜拼木纹接缝线与右侧转角微光
    for idx in range(4):
        _blend_aa_line(canvas, outer[idx], mat_quad[idx], (26.0, 17.0, 12.0), thickness=2, alpha=0.55)
        _blend_aa_line(
            canvas,
            (outer[idx][0] + 1.2, outer[idx][1] + 1.2),
            (mat_quad[idx][0] + 1.2, mat_quad[idx][1] + 1.2),
            (132.0, 102.0, 82.0),
            thickness=1,
            alpha=0.22,
        )
    _blend_aa_line(canvas, outer[1], outer[2], (148.0, 118.0, 96.0), thickness=1, alpha=0.24)

    # 内凹白卡纸装裱留白 Matboard
    mat_color = (247.0, 244.0, 238.0)
    mat_light = (0.96 + 0.05 * (xx / w) - 0.03 * (yy / h))[..., None]
    _draw_aa_polygon(canvas, mat_quad, mat_color, lighting=mat_light)
    # 外框内缘投在卡纸上的柔和内凹阴影
    inner_shadow_top = [
        mat_quad[0],
        mat_quad[1],
        (mat_quad[1][0], mat_quad[1][1] + 12.0),
        (mat_quad[0][0], mat_quad[0][1] + 12.0),
    ]
    inner_shadow_right = [
        (mat_quad[1][0] - 12.0, mat_quad[1][1]),
        mat_quad[1],
        mat_quad[2],
        (mat_quad[2][0] - 12.0, mat_quad[2][1]),
    ]
    inner_shadow_left = [
        mat_quad[0],
        (mat_quad[0][0] + 7.0, mat_quad[0][1]),
        (mat_quad[3][0] + 7.0, mat_quad[3][1]),
        mat_quad[3],
    ]
    _draw_soft_shadow(canvas, inner_shadow_top, opacity=0.14, blur_sigma=4.5)
    _draw_soft_shadow(canvas, inner_shadow_right, opacity=0.13, blur_sigma=4.5)
    _draw_soft_shadow(canvas, inner_shadow_left, opacity=0.07, blur_sigma=3.5)

    # 卡纸画窗 45° 内凹斜边暗影与亮边
    bevel_quad = [
        (art_quad[0][0] - 4.0, art_quad[0][1] - 4.0),
        (art_quad[1][0] + 4.0, art_quad[1][1] - 4.0),
        (art_quad[2][0] + 4.0, art_quad[2][1] + 4.0),
        (art_quad[3][0] - 4.0, art_quad[3][1] + 4.0),
    ]
    _draw_aa_polygon(canvas, bevel_quad, (216.0, 211.0, 202.0))
    _blend_aa_line(canvas, bevel_quad[0], bevel_quad[1], (168.0, 162.0, 152.0), thickness=2, alpha=0.55)
    _blend_aa_line(canvas, bevel_quad[1], bevel_quad[2], (176.0, 170.0, 160.0), thickness=2, alpha=0.45)
    _blend_aa_line(canvas, bevel_quad[3], bevel_quad[2], (254.0, 252.0, 248.0), thickness=1, alpha=0.65)

    # 透视映射画作 + 棚拍柔和受光 + 玻璃斜光
    art_light = 0.96 + 0.06 * (xx / w)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        art_quad,
        lighting_map=art_light,
        specular_strength=0.13,
    )
    return canvas, art_quad


def _render_laptop_desk(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 2：极简建筑桌面 + 优雅 3/4 商业视角阳极氧化铝轻薄笔记本（高清错落 QWERTY 键帽 + 金属倒角触控板）。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw

    w, h = 1600, 1100
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.56, warm_shift=0.005, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 优雅 3/4 商业视角（右前方机位，右侧更近，屏幕与底座纵深自然收敛）
    lid_outer = [(376.0, 172.0), (1168.0, 144.0), (1138.0, 678.0), (404.0, 658.0)]
    lid_side_right = [
        lid_outer[1],
        (1179.0, 149.0),
        (1149.0, 678.0),
        lid_outer[2],
    ]
    screen_quad = [
        _bilinear_quad_pt(lid_outer, 0.036, 0.056),
        _bilinear_quad_pt(lid_outer, 0.964, 0.056),
        _bilinear_quad_pt(lid_outer, 0.964, 0.946),
        _bilinear_quad_pt(lid_outer, 0.036, 0.946),
    ]

    deck_top = [(404.0, 658.0), (1138.0, 678.0), (1362.0, 868.0), (220.0, 828.0)]
    deck_front = [(220.0, 828.0), (1362.0, 868.0), (1354.0, 892.0), (228.0, 852.0)]
    deck_side_right = [(1138.0, 678.0), (1149.0, 678.0), (1369.0, 864.0), (1362.0, 868.0)]

    # 桌面双层落地影
    shadow_far = [(194.0, 844.0), (1404.0, 886.0), (1378.0, 944.0), (218.0, 902.0)]
    shadow_contact = [(224.0, 846.0), (1358.0, 886.0), (1350.0, 904.0), (232.0, 864.0)]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.22, blur_sigma=30.0)
    _draw_soft_shadow(canvas, shadow_contact, opacity=0.42, blur_sigma=7.0)

    # 阳极氧化铝金属层次（顶面微径向拉丝反光 + 前缘暗面 + 屏幕外框）
    alu_light = (0.91 + 0.13 * (xx / w) - 0.04 * np.clip((yy - 650.0) / 260.0, 0.0, 1.0))[..., None]
    front_light = (0.86 + 0.16 * (xx / w))[..., None]
    _draw_aa_polygon(canvas, lid_side_right, (144.0, 147.0, 152.0))
    _draw_aa_polygon(canvas, lid_outer, (28.0, 30.0, 34.0))
    _draw_aa_polygon(canvas, deck_side_right, (124.0, 126.0, 132.0))
    _draw_aa_polygon(canvas, deck_top, (176.0, 179.0, 184.0), lighting=alu_light)
    _draw_aa_polygon(canvas, deck_front, (112.0, 115.0, 121.0), lighting=front_light)

    # 屏幕转轴暗槽与前缘开合凹槽细节
    hinge = [
        _bilinear_quad_pt(deck_top, 0.08, 0.0),
        _bilinear_quad_pt(deck_top, 0.92, 0.0),
        _bilinear_quad_pt(deck_top, 0.92, 0.055),
        _bilinear_quad_pt(deck_top, 0.08, 0.055),
    ]
    _draw_aa_polygon(canvas, hinge, (34.0, 36.0, 40.0))
    _blend_aa_line(canvas, deck_top[3], deck_top[2], (234.0, 237.0, 242.0), thickness=2, alpha=0.72)
    notch = [
        _bilinear_quad_pt(deck_front, 0.44, 0.05),
        _bilinear_quad_pt(deck_front, 0.56, 0.05),
        _bilinear_quad_pt(deck_front, 0.55, 0.44),
        _bilinear_quad_pt(deck_front, 0.45, 0.44),
    ]
    _draw_aa_polygon(canvas, notch, (82.0, 85.0, 90.0))

    # 正视高清绘制完整规整的错落 QWERTY 独立圆角键帽网格 + 金属倒角触控板
    kb_w, kb_h = 1200, 420
    kb_im = Image.new("RGB", (kb_w, kb_h), (168, 171, 176))
    kdraw = ImageDraw.Draw(kb_im)

    # 键盘凹槽底座（带微弱暗影倒角）
    well_x0, well_y0, well_x1, well_y1 = 44, 18, kb_w - 44, 248
    kdraw.rounded_rectangle([well_x0 - 2, well_y0 - 2, well_x1 + 2, well_y1 + 2], radius=14, fill=(138, 141, 146))
    kdraw.rounded_rectangle([well_x0, well_y0, well_x1, well_y1], radius=12, fill=(112, 115, 120))

    # 真实错落 QWERTY 6 行键宽权重定义
    row_specs: list[list[float]] = [
        [1.45, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.35],  # Esc + F1-F12 + Power
        [1.0, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.8],    # ` 1-0 - = Backspace
        [1.5, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1.3],    # Tab QWERTY... \
        [1.75, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.05],     # Caps ASDF... Return
        [2.25, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 2.55],        # LShift ZXCV... RShift
        [1.0, 1.0, 1.0, 1.25, 5.2, 1.25, 1.0, 1.0, 1.0, 1.1],  # Bottom + Space + Arrows
    ]
    row_heights = [22, 33, 33, 33, 33, 35]
    gap_x, gap_y = 6.0, 5.5
    inner_x0, inner_x1 = well_x0 + 12.0, well_x1 - 12.0
    cur_y = float(well_y0 + 10.0)

    for r_idx, weights in enumerate(row_specs):
        rh = float(row_heights[r_idx])
        total_w = sum(weights)
        usable_w = (inner_x1 - inner_x0) - gap_x * (len(weights) - 1)
        unit_w = usable_w / total_w
        cur_x = inner_x0
        for c_idx, weight in enumerate(weights):
            kw = weight * unit_w
            x0, x1 = int(round(cur_x)), int(round(cur_x + kw))
            y0, y1 = int(round(cur_y)), int(round(cur_y + rh))
            # 倒 T 方向键（最后一行第 8 列拆分上下半高键）
            if r_idx == 5 and c_idx == 8:
                mid_y = (y0 + y1) // 2
                for sub_y0, sub_y1 in ((y0, mid_y - 2), (mid_y + 2, y1)):
                    kdraw.rounded_rectangle([x0, sub_y0 + 1, x1, sub_y1 + 2], radius=4, fill=(18, 20, 23))
                    kdraw.rounded_rectangle([x0, sub_y0, x1, sub_y1], radius=4, fill=(40, 43, 48))
                    kdraw.rounded_rectangle([x0 + 1, sub_y0 + 1, x1 - 1, sub_y1 - 1], radius=3, outline=(62, 66, 72), width=1)
            else:
                # 键槽凹影 + 深灰圆角键帽 + 顶部微弱受光倒角
                kdraw.rounded_rectangle([x0, y0 + 2, x1, y1 + 3], radius=5, fill=(18, 20, 23))
                kdraw.rounded_rectangle([x0, y0, x1, y1], radius=5, fill=(38, 41, 46))
                kdraw.rounded_rectangle([x0 + 1, y0 + 1, x1 - 1, y1 - 1], radius=4, outline=(60, 64, 70), width=1)
            cur_x += kw + gap_x
        cur_y += rh + gap_y

    # 居中金属倒角玻璃触控板
    tp_x0, tp_y0, tp_x1, tp_y1 = 382, 266, 818, 404
    kdraw.rounded_rectangle([tp_x0 - 2, tp_y0 - 2, tp_x1 + 2, tp_y1 + 2], radius=14, fill=(196, 199, 204))
    kdraw.rounded_rectangle([tp_x0, tp_y0, tp_x1, tp_y1], radius=12, fill=(154, 158, 164), outline=(116, 120, 126), width=2)

    kb_tex = np.asarray(kb_im, dtype=np.uint8)
    kb_quad = [
        _bilinear_quad_pt(deck_top, 0.055, 0.095),
        _bilinear_quad_pt(deck_top, 0.945, 0.095),
        _bilinear_quad_pt(deck_top, 0.945, 0.935),
        _bilinear_quad_pt(deck_top, 0.055, 0.935),
    ]
    canvas = _warp_plane_onto_canvas(canvas, kb_tex, kb_quad, lighting_map=0.97)

    # 顶部微型摄像头与屏幕画稿透视映射
    cam_pt = _bilinear_quad_pt(lid_outer, 0.50, 0.028)
    cv2.circle(canvas, (int(round(cam_pt[0])), int(round(cam_pt[1]))), 4, (58.0, 62.0, 68.0), -1, cv2.LINE_AA)
    screen_light = 0.97 + 0.05 * (xx / w)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        screen_quad,
        lighting_map=screen_light,
        specular_strength=0.12,
    )
    return canvas, screen_quad


def _render_phone_stand(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 3：统一右前方 3D 透视 + 温润石材凹陷卡槽底座 + 高清超采样平滑圆角钛金属智能手机（44px 顶部状态栏安全带）。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    w, h = 1400, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.72, warm_shift=0.008, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 1) 统一右前方相机透视的温润石材底座（右缘更近更高，可见右侧暗面）
    ped_top = [(426.0, 804.0), (1056.0, 838.0), (986.0, 922.0), (346.0, 884.0)]
    ped_front = [(346.0, 884.0), (986.0, 922.0), (986.0, 1036.0), (346.0, 988.0)]
    ped_right = [(986.0, 922.0), (1056.0, 838.0), (1056.0, 944.0), (986.0, 1036.0)]

    _draw_soft_shadow(
        canvas,
        [(334.0, 992.0), (998.0, 1044.0), (1094.0, 956.0), (1076.0, 934.0), (382.0, 962.0)],
        opacity=0.26,
        blur_sigma=24.0,
    )
    _draw_soft_shadow(
        canvas,
        [(348.0, 988.0), (988.0, 1038.0), (1058.0, 946.0), (1048.0, 940.0), (984.0, 1026.0), (354.0, 982.0)],
        opacity=0.38,
        blur_sigma=6.0,
    )

    stone_light = (0.93 + 0.09 * (xx / w))[..., None]
    _draw_aa_polygon(canvas, ped_top, (226.0, 220.0, 210.0), lighting=stone_light)
    _draw_aa_polygon(canvas, ped_front, (206.0, 199.0, 189.0), lighting=stone_light)
    _draw_aa_polygon(canvas, ped_right, (176.0, 169.0, 159.0))
    _blend_aa_line(canvas, ped_front[0], ped_front[1], (244.0, 240.0, 232.0), thickness=1, alpha=0.45)
    _blend_aa_line(canvas, ped_front[1], ped_right[1], (238.0, 233.0, 224.0), thickness=1, alpha=0.35)

    # 底座顶部真实凹陷卡槽（Recessed Slot + 槽内深接触阴影），稳稳托住手机底边
    slot_outer = [
        _bilinear_quad_pt(ped_top, 0.19, 0.44),
        _bilinear_quad_pt(ped_top, 0.84, 0.44),
        _bilinear_quad_pt(ped_top, 0.84, 0.72),
        _bilinear_quad_pt(ped_top, 0.19, 0.72),
    ]
    slot_inner = [
        _bilinear_quad_pt(ped_top, 0.20, 0.49),
        _bilinear_quad_pt(ped_top, 0.83, 0.49),
        _bilinear_quad_pt(ped_top, 0.83, 0.70),
        _bilinear_quad_pt(ped_top, 0.20, 0.70),
    ]
    _draw_aa_polygon(canvas, slot_outer, (176.0, 169.0, 159.0))
    _draw_aa_polygon(canvas, slot_inner, (88.0, 83.0, 77.0))
    _draw_soft_shadow(canvas, slot_inner, opacity=0.45, blur_sigma=4.0)
    _draw_soft_ellipse_shadow(canvas, (692.0, 874.0), (220.0, 22.0), 3.0, opacity=0.30, blur_sigma=12.0)

    # 2) 在正视高清超采样平面 (720×1460) 绘制完整平滑圆角钛金属机身、黑色窄边框、44px 状态栏安全带与内屏画稿
    pw, ph = 720, 1460
    phone_im = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(phone_im)
    # 钛金属外框 (R=92) + 精细中框倒角高光 + 黑色窄屏边框 (R=76)
    pdraw.rounded_rectangle([0, 0, pw - 1, ph - 1], radius=92, fill=(142, 140, 136, 255))
    pdraw.rounded_rectangle([4, 4, pw - 5, ph - 5], radius=88, outline=(190, 187, 181, 255), width=4)
    pdraw.rounded_rectangle([10, 10, pw - 11, ph - 11], radius=82, outline=(96, 94, 90, 255), width=3)
    pdraw.rounded_rectangle([16, 16, pw - 17, ph - 17], radius=76, fill=(18, 20, 24, 255))

    # 内嵌屏幕画布 (R=62)，顶部预留 44px 纯深色/主题协调状态栏安全带
    sx0, sy0, sx1, sy1 = 34, 34, pw - 34, ph - 34
    sw, sh = sx1 - sx0, sy1 - sy0
    status_h = 44

    # 采样画稿顶部边缘色并压暗作为主题协调深色状态栏底色
    top_med = _sample_artwork_border_rgb(artwork_rgb)
    sb_r = int(round(max(12.0, min(32.0, top_med[0] * 0.14))))
    sb_g = int(round(max(14.0, min(34.0, top_med[1] * 0.14))))
    sb_b = int(round(max(16.0, min(38.0, top_med[2] * 0.14))))
    screen_im = Image.new("RGB", (sw, sh), (sb_r, sb_g, sb_b))
    sdraw = ImageDraw.Draw(screen_im)

    # 用户网页/界面截图严格贴在 44px 状态栏正下方，100% 杜绝灵动岛遮挡顶部导航栏
    content_h = sh - status_h
    cropped = _cover_crop(artwork_rgb, sw / float(content_h))
    art_pil = Image.fromarray(cropped, mode="RGB").resize((sw, content_h), Image.Resampling.LANCZOS)
    screen_im.paste(art_pil, (0, status_h))

    # 状态栏微细节：居中灵动岛胶囊 + 左侧时间 + 右侧极简信号/电池
    pill_w, pill_h = 148, 24
    px0 = (sw - pill_w) // 2
    py0 = (status_h - pill_h) // 2
    sdraw.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=12, fill=(6, 7, 9), outline=(42, 46, 54), width=1)
    sdraw.ellipse([px0 + pill_w - 24, py0 + 6, px0 + pill_w - 12, py0 + 18], fill=(22, 32, 48))

    font_path = find_system_font(cjk=False) or find_system_font(cjk=True)
    try:
        sb_font = ImageFont.truetype(str(font_path), 19) if font_path else ImageFont.load_default()
    except Exception:
        sb_font = ImageFont.load_default()
    sdraw.text((76, status_h // 2), "9:41", fill=(238, 240, 244), font=sb_font, anchor="mm")
    # 右侧极简信号条与电池轮廓
    bx = sw - 122
    for idx, bar_h in enumerate((6, 9, 12, 15)):
        sdraw.rectangle([bx + idx * 6, 29 - bar_h, bx + idx * 6 + 3, 29], fill=(234, 236, 240))
    bat_x = sw - 86
    sdraw.rounded_rectangle([bat_x, 16, bat_x + 28, 29], radius=3, outline=(234, 236, 240), width=2)
    sdraw.rectangle([bat_x + 3, 19, bat_x + 23, 26], fill=(234, 236, 240))
    sdraw.rectangle([bat_x + 29, 20, bat_x + 31, 25], fill=(234, 236, 240))

    # 圆角屏幕遮罩 (R=62) 合成至手机正视画布
    scr_mask = Image.new("L", (sw, sh), 0)
    ImageDraw.Draw(scr_mask).rounded_rectangle([0, 0, sw - 1, sh - 1], radius=62, fill=255)
    phone_im.paste(screen_im, (sx0, sy0), scr_mask)

    phone_rgba = np.asarray(phone_im, dtype=np.float32)
    full_screen_mask = np.zeros((ph, pw), dtype=np.float32)
    full_screen_mask[sy0:sy1, sx0:sx1] = np.asarray(scr_mask, dtype=np.float32) / 255.0

    # 3) 统一右前方相机 3D Homography：右侧更近更高 (h_right=772 > h_left=720)，右侧厚度平滑圆角挤出
    body_quad = [(482.0, 148.0), (878.0, 118.0), (878.0, 890.0), (482.0, 868.0)]
    body_back_quad = [(502.0, 156.0), (904.0, 128.0), (904.0, 878.0), (502.0, 860.0)]

    src_pts = np.array([[0.0, 0.0], [pw - 1.0, 0.0], [pw - 1.0, ph - 1.0], [0.0, ph - 1.0]], dtype=np.float32)
    front_dst = np.array(body_quad, dtype=np.float32)
    back_dst = np.array(body_back_quad, dtype=np.float32)
    chassis_alpha = phone_rgba[..., 3] / 255.0

    # 沿透视厚度向量分层平滑挤出哑光钛金属侧边（与圆角外框 100% 贴合无尖角）
    n_steps = 18
    for step in range(n_steps, 0, -1):
        t = step / float(n_steps)
        step_dst = front_dst * (1.0 - t) + back_dst * t
        mat_s = cv2.getPerspectiveTransform(src_pts, step_dst)
        warped_a = cv2.warpPerspective(
            chassis_alpha,
            mat_s,
            (w, h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        # 哑光钛金属侧边柔和柱面金属反光（中段微亮、靠后偏暗）
        metal_tone = 96.0 + 34.0 * math.exp(-((t - 0.38) / 0.28) ** 2) - 18.0 * t
        a3 = np.clip(warped_a, 0.0, 1.0)[..., None]
        col = np.array([metal_tone + 3.0, metal_tone + 1.0, metal_tone - 2.0], dtype=np.float32).reshape(1, 1, 3)
        canvas[:] = canvas * (1.0 - a3) + col * a3

    # 右侧物理电源键与音量键微凸起（随右侧透视贴合）
    def _side_button(v0: float, v1: float, protrude: float = 4.5) -> None:
        top_p = _bilinear_quad_pt([body_quad[1], body_back_quad[1], body_back_quad[2], body_quad[2]], 0.50, v0)
        bot_p = _bilinear_quad_pt([body_quad[1], body_back_quad[1], body_back_quad[2], body_quad[2]], 0.50, v1)
        poly = [
            (top_p[0] - 2.0, top_p[1]),
            (top_p[0] + protrude, top_p[1] + 1.5),
            (bot_p[0] + protrude, bot_p[1] - 1.5),
            (bot_p[0] - 2.0, bot_p[1]),
        ]
        _draw_aa_polygon(canvas, poly, (166.0, 163.0, 158.0))
        _blend_aa_line(canvas, poly[1], poly[2], (224.0, 220.0, 214.0), thickness=1, alpha=0.55)

    _side_button(0.24, 0.34, 4.2)  # 电源键
    _side_button(0.39, 0.45, 3.6)  # 侧边动作/快捷键

    # 同一组精确 3D Homography 透视映射完整圆角机身与内屏
    mat_front = cv2.getPerspectiveTransform(src_pts, front_dst)
    warped_front = cv2.warpPerspective(
        phone_rgba,
        mat_front,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0.0, 0.0, 0.0, 0.0),
    )
    warped_scr_mask = cv2.warpPerspective(
        full_screen_mask,
        mat_front,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.0,
    )
    front_rgb = np.clip(warped_front[..., :3], 0.0, 255.0)
    front_a = np.clip(warped_front[..., 3:4] / 255.0, 0.0, 1.0)
    phone_light = (0.96 + 0.06 * (xx / w))[..., None]
    front_rgb = np.clip(front_rgb * phone_light, 0.0, 255.0)

    # 斜向玻璃高光（严格裁切于圆角内屏区域）
    xs, ys = front_dst[:, 0], front_dst[:, 1]
    u = (xx - float(xs.min())) / max(1.0, float(xs.max() - xs.min()))
    v = (yy - float(ys.min())) / max(1.0, float(ys.max() - ys.min()))
    diag = u * 0.72 + v * 0.46
    spec_raw = np.exp(-((diag - 0.34) / 0.16) ** 2) + 0.42 * np.exp(-((diag - 0.66) / 0.08) ** 2)
    spec = np.clip(spec_raw * 0.14 * warped_scr_mask, 0.0, 0.45)[..., None]
    f_norm = np.clip(front_rgb / 255.0, 0.0, 1.0)
    front_rgb = (1.0 - (1.0 - f_norm) * (1.0 - spec)) * 255.0

    canvas[:] = canvas * (1.0 - front_a) + front_rgb * front_a

    # 底座凹陷卡槽前唇遮挡手机最底端 10px，形成真实插槽嵌合感
    slot_front_lip = [
        _bilinear_quad_pt(ped_top, 0.16, 0.70),
        _bilinear_quad_pt(ped_top, 0.87, 0.70),
        ped_top[2],
        ped_top[3],
    ]
    _draw_aa_polygon(canvas, slot_front_lip, (226.0, 220.0, 210.0), lighting=stone_light)
    _blend_aa_line(canvas, slot_front_lip[0], slot_front_lip[1], (156.0, 149.0, 140.0), thickness=2, alpha=0.45)

    # 精确变换屏幕主区域四角作为返回 quad
    scr_src = np.array(
        [[[sx0, sy0 + status_h], [sx1, sy0 + status_h], [sx1, sy1], [sx0, sy1]]],
        dtype=np.float32,
    )
    scr_dst = cv2.perspectiveTransform(scr_src, mat_front)[0]
    screen_quad = [(float(pt[0]), float(pt[1])) for pt in scr_dst]
    return canvas, screen_quad


def _render_packaging_box(
    artwork_rgb: Any,
    theme: dict[str, Any],
    *,
    side_artwork_rgb: Any | None = None,
    title: str = "",
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 4：棚拍桌面 3D 立体商业包装礼盒（顶盖严格承接主色 + 柔和自然折角微光 + 双层落地影）。"""
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.70, warm_shift=0.008, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 3D 立体礼盒 6 个可见顶点
    p_ftl = (456.0, 286.0)  # 正面左上
    p_ftr = (938.0, 326.0)  # 正面右上
    p_fbr = (938.0, 976.0)  # 正面右下
    p_fbl = (456.0, 912.0)  # 正面左下
    p_rtr = (1182.0, 246.0)  # 右侧右上
    p_rbr = (1182.0, 868.0)  # 右侧右下
    p_ttl = (712.0, 214.0)  # 顶面左上

    front_quad = [p_ftl, p_ftr, p_fbr, p_fbl]
    side_quad = [p_ftr, p_rtr, p_rbr, p_fbr]
    top_quad = [p_ttl, p_rtr, p_ftr, p_ftl]

    # 双层台面落地影（环境大影 + 盒底接触影）
    shadow_ambient = [(466.0, 916.0), (1186.0, 868.0), (1338.0, 962.0), (618.0, 1044.0)]
    shadow_contact = [(452.0, 914.0), (940.0, 980.0), (1188.0, 872.0), (1176.0, 886.0), (940.0, 996.0), (456.0, 926.0)]
    _draw_soft_shadow(canvas, shadow_ambient, opacity=0.22, blur_sigma=32.0)
    _draw_soft_shadow(canvas, shadow_contact, opacity=0.44, blur_sigma=7.0)

    # 顶盖面：严格继承主画稿边缘主色并做柔和棚拍顶部受光提亮 (~1.22x 渐变)，告别灰白发飘盖板感
    base_r, base_g, base_b = _sample_artwork_border_rgb(artwork_rgb)
    # 若边缘主色接近纯白（如高白底画稿），仍保持温和 1.04x；深色/中色主调则以 1.22x 柔和提亮
    lum = 0.2126 * base_r + 0.7152 * base_g + 0.0722 * base_b
    lift = 1.22 if lum < 170.0 else (1.10 if lum < 215.0 else 1.03)
    lid_rgb = (
        min(242.0, base_r * lift),
        min(242.0, base_g * lift),
        min(242.0, base_b * lift),
    )
    top_grad = (1.05 - 0.10 * np.clip((xx - 456.0) / 726.0, 0.0, 1.0) - 0.04 * np.clip((yy - 214.0) / 115.0, 0.0, 1.0))[..., None]
    _draw_aa_polygon(canvas, top_quad, lid_rgb, lighting=top_grad)

    # 正面（受光 100% 带微弱上亮下沉梯度）
    front_light = 0.97 + 0.05 * (1.0 - (yy - 280.0) / 700.0)
    canvas = _warp_plane_onto_canvas(
        canvas,
        artwork_rgb,
        front_quad,
        lighting_map=np.clip(front_light, 0.94, 1.03),
        specular_strength=0.04,
    )

    # 右侧面（阴影受光 78%）：优先使用用户侧面板，否则自动生成协调品牌侧面板
    side_img = side_artwork_rgb if side_artwork_rgb is not None else _build_auto_side_panel(theme, title)
    side_light = 0.78 - 0.04 * np.clip((xx - 938.0) / 260.0, 0.0, 1.0)
    canvas = _warp_plane_onto_canvas(
        canvas,
        side_img,
        side_quad,
        lighting_map=side_light,
        specular_strength=0.02,
    )

    # 克制的半透明微光折角过渡（opacity <= 0.16），彻底移除生硬亮白描边
    edge_tint = (
        min(250.0, lid_rgb[0] + 42.0),
        min(250.0, lid_rgb[1] + 42.0),
        min(250.0, lid_rgb[2] + 42.0),
    )
    _blend_aa_line(canvas, p_ftl, p_ftr, edge_tint, thickness=1, alpha=0.14)
    _blend_aa_line(canvas, p_ftr, p_rtr, edge_tint, thickness=1, alpha=0.12)
    _blend_aa_line(canvas, p_ftr, p_fbr, edge_tint, thickness=1, alpha=0.13)
    return canvas, front_quad


def _render_tote_studio(artwork_rgb: Any, theme: dict[str, Any]) -> tuple[Any, list[tuple[float, float]]]:
    """场景 5：柔和展台背景 + 原色棉麻托特包（经纬斜纹肌理 + 垂坠布褶 + Box-X 提手走线 + 真乘性透墨织物融合与 remap 布褶位移）。"""
    import cv2
    import numpy as np

    w, h = 1500, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.80, warm_shift=0.007, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    # 构造自然柔和的棉麻托特包轮廓（平滑曲线侧边 + 圆润底角折边）
    bag_pts: list[tuple[float, float]] = []
    # 顶口略微自然垂弧
    for i in range(15):
        t = i / 14.0
        bx = 456.0 + 588.0 * t
        by = 424.0 + 4.5 * math.sin(math.pi * t)
        bag_pts.append((bx, by))
    # 右侧自然微鼓收底
    for i in range(1, 15):
        t = i / 14.0
        bx = 1044.0 + 18.0 * math.sin(math.pi * t) - 10.0 * (t ** 2)
        by = 424.0 + 588.0 * t
        bag_pts.append((bx, by))
    # 右下圆润底角折边
    for i in range(1, 9):
        ang = -0.05 + (math.pi * 0.52) * (i / 8.0)
        bag_pts.append((996.0 + 38.0 * math.cos(ang), 1012.0 + 40.0 * math.sin(ang)))
    # 底部微弧
    for i in range(1, 13):
        t = i / 12.0
        bx = 996.0 - 492.0 * t
        by = 1052.0 + 3.0 * math.sin(math.pi * t)
        bag_pts.append((bx, by))
    # 左下圆润底角折边
    for i in range(1, 9):
        ang = math.pi * 0.50 + (math.pi * 0.52) * (i / 8.0)
        bag_pts.append((504.0 + 38.0 * math.cos(ang), 1012.0 + 40.0 * math.sin(ang)))
    # 左侧自然微鼓向上
    for i in range(1, 14):
        t = i / 14.0
        u = 1.0 - t
        bx = 456.0 - 18.0 * math.sin(math.pi * u) + 10.0 * (u ** 2)
        by = 1012.0 - 588.0 * t
        bag_pts.append((bx, by))

    # 展台背景柔和投射影与底部接地影
    shadow_bg = [(p[0] + 24.0, p[1] + 20.0) for p in bag_pts]
    _draw_soft_shadow(canvas, shadow_bg, opacity=0.20, blur_sigma=28.0)
    _draw_soft_ellipse_shadow(canvas, (754.0, 1060.0), (288.0, 24.0), 0.0, opacity=0.34, blur_sigma=14.0)

    # 前后双层立体棉织带提手
    def _draw_handle(cx_offset: float, height_top: float, color: tuple[float, float, float], thickness: int) -> None:
        pts: list[tuple[int, int]] = []
        for idx in range(49):
            t = idx / 48.0
            ang = math.pi * (1.0 - t)
            hx = 750.0 + cx_offset + math.cos(ang) * 144.0
            hy = 438.0 - math.sin(ang) * (438.0 - height_top)
            pts.append((int(round(hx)), int(round(hy))))
        arr = np.array(pts, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(canvas, [arr], False, color, thickness, cv2.LINE_AA)

    _draw_handle(12.0, 136.0, (192.0, 182.0, 165.0), 26)
    _draw_handle(0.0, 122.0, (224.0, 215.0, 198.0), 30)
    _draw_handle(0.0, 122.0, (236.0, 228.0, 212.0), 14)

    # 程序化原色棉麻斜纹肌理（经纬交织 + 轻微棉结 + 柔和垂直垂坠布褶明暗图 fold_shade）
    xn_bag = (xx - 438.0) / 624.0
    yn_bag = (yy - 424.0) / 630.0
    rng = np.random.default_rng(5139)
    slub_x = cv2.GaussianBlur(rng.normal(0.0, 1.0, (1, w)).astype(np.float32), (1, 1), 0)
    slub_y = cv2.GaussianBlur(rng.normal(0.0, 1.0, (h, 1)).astype(np.float32), (1, 1), 0)
    twill = 0.014 * np.sin((xx + yy) * 1.15)
    weave = (
        1.0
        + 0.024 * np.sin(xx * 1.55)
        + 0.020 * np.sin(yy * 1.70)
        + twill
        + 0.008 * slub_x
        + 0.007 * slub_y
    )
    fold_wave = np.sin(xn_bag * math.pi * 3.2 + 0.35) * (0.35 + 0.65 * np.clip(yn_bag, 0.0, 1.0))
    fold_shade = (
        1.0
        - 0.055 * fold_wave
        - 0.048 * np.exp(-((xn_bag - 0.10) / 0.10) ** 2)
        - 0.068 * np.exp(-((xn_bag - 0.91) / 0.11) ** 2)
        + 0.036 * np.exp(-((xn_bag - 0.44) / 0.22) ** 2)
        - 0.055 * np.clip(yn_bag, 0.0, 1.0) ** 2
    )
    fabric_light = np.clip(weave * fold_shade, 0.78, 1.08)[..., None]
    _draw_aa_polygon(canvas, bag_pts, (234.0, 226.0, 211.0), lighting=fabric_light)

    # 袋口折边暗影、双道车缝线与左右提手 Box-X 加固走线片
    _blend_aa_line(canvas, (458.0, 458.0), (1042.0, 458.0), (194.0, 184.0, 168.0), thickness=2, alpha=0.65)
    for sx in range(466, 1036, 15):
        _blend_aa_line(canvas, (float(sx), 453.0), (float(sx + 8), 453.0), (168.0, 158.0, 142.0), thickness=1, alpha=0.80)
        _blend_aa_line(canvas, (float(sx + 3), 462.0), (float(sx + 11), 462.0), (176.0, 166.0, 150.0), thickness=1, alpha=0.65)

    for patch_cx in (606.0, 894.0):
        px0, py0, px1, py1 = patch_cx - 17.0, 428.0, patch_cx + 17.0, 476.0
        patch_poly = [(px0, py0), (px1, py0), (px1, py1), (px0, py1)]
        _draw_aa_polygon(canvas, patch_poly, (226.0, 217.0, 201.0), lighting=fabric_light)
        # Box-X 车缝框与 X 交叉加固线
        ix0, iy0, ix1, iy1 = px0 + 4.0, py0 + 5.0, px1 - 4.0, py1 - 5.0
        stitch_c = (158.0, 148.0, 132.0)
        for a, b in (
            ((ix0, iy0), (ix1, iy0)),
            ((ix1, iy0), (ix1, iy1)),
            ((ix1, iy1), (ix0, iy1)),
            ((ix0, iy1), (ix0, iy0)),
            ((ix0, iy0), (ix1, iy1)),
            ((ix1, iy0), (ix0, iy1)),
        ):
            _blend_aa_line(canvas, a, b, stitch_c, thickness=1, alpha=0.72)

    # 印刷区占比约包身宽度 66%、居中偏上留足包口缝线与包底褶角留白
    art_quad = [(552.0, 536.0), (948.0, 538.0), (942.0, 916.0), (558.0, 914.0)]
    target_aspect = _quad_aspect(art_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]
    src_pts = np.array([[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]], dtype=np.float32)
    dst_pts = np.array(art_quad, dtype=np.float32)
    hmat = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped_art = cv2.warpPerspective(
        cropped,
        hmat,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    # 柔和羽化印刷区掩码
    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(mask_hi, [np.round(dst_pts * 2.0).astype(np.int32)], 255)
    art_mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    art_mask = cv2.GaussianBlur(art_mask, (0, 0), sigmaX=3.5, sigmaY=3.5)

    # 轻微 2–4px cv2.remap 布面波纹位移，使图案随垂直布褶自然起伏
    disp_x = (2.8 * fold_wave).astype(np.float32)
    disp_y = (2.2 * np.cos(xn_bag * math.pi * 2.6 + 0.2) * np.clip(yn_bag, 0.0, 1.0)).astype(np.float32)
    map_x = np.clip(xx + disp_x, 0.0, float(w - 1))
    map_y = np.clip(yy + disp_y, 0.0, float(h - 1))
    warped_art = cv2.remap(warped_art, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    art_mask = cv2.remap(art_mask, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # 真织物乘性融合（Multiply Blend）：浅白底透墨系数接近 1.0，棉麻原色与经纬肌理 100% 穿透无白块贴纸感
    white_ref = max(float(np.percentile(cropped, 97)), 240.0)
    ink_transmittance = np.clip(warped_art / white_ref, 0.0, 1.0)
    printed_fabric = canvas * (0.12 + 0.88 * ink_transmittance)

    m3 = np.clip(art_mask, 0.0, 1.0)[..., None]
    canvas[:] = np.clip(canvas * (1.0 - m3) + printed_fabric * m3, 0.0, 255.0)
    return canvas, art_quad


def _render_bottle_cylinder(
    artwork_rgb: Any,
    theme: dict[str, Any],
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 6：圆柱曲面陶瓷/磨砂玻璃瓶真实贴标（cv2.remap 柱面投影反映射 + Lambertian 漫反射 + 菲涅尔压暗 + 双棚拍柔光箱高光）。"""
    import cv2
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=0.73, warm_shift=0.008, grain=2.0)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    cx = 800.0
    radius = 178.0
    y_cap_top = 152.0
    y_cap_bot = 272.0
    y_neck_bot = 324.0
    y_shoulder_bot = 442.0
    y_base = 1004.0
    r_cap = 66.0
    r_neck = 61.0
    base_ry = 26.0

    # 双层桌面投影（环境大柔影 + 瓶底接触影）
    _draw_soft_ellipse_shadow(canvas, (852.0, y_base + 18.0), (268.0, 44.0), 0.0, opacity=0.20, blur_sigma=32.0)
    _draw_soft_ellipse_shadow(canvas, (cx + 4.0, y_base + 12.0), (radius + 10.0, 28.0), 0.0, opacity=0.46, blur_sigma=8.0)

    # 构建精致圆柱瓶体轮廓（含瓶底透视椭圆弧与圆润瓶肩弧）
    body_pts: list[tuple[float, float]] = []
    # 右侧瓶颈至瓶肩圆润过渡
    for i in range(25):
        t = i / 24.0
        s = 0.5 - 0.5 * math.cos(math.pi * t)
        rx = r_neck + (radius - r_neck) * (s ** 0.82)
        by = y_neck_bot + (y_shoulder_bot - y_neck_bot) * t
        body_pts.append((cx + rx, by))
    # 右侧直壁到瓶底
    body_pts.append((cx + radius, y_base))
    # 瓶底透视椭圆下半弧（右→左）
    for i in range(1, 33):
        ang = math.pi * (i / 32.0)
        bx = cx + radius * math.cos(ang)
        by = y_base + base_ry * math.sin(ang)
        body_pts.append((bx, by))
    # 左侧直壁到瓶肩再回瓶颈
    for i in range(24, -1, -1):
        t = i / 24.0
        s = 0.5 - 0.5 * math.cos(math.pi * t)
        rx = r_neck + (radius - r_neck) * (s ** 0.82)
        by = y_neck_bot + (y_shoulder_bot - y_neck_bot) * t
        body_pts.append((cx - rx, by))

    # 柱面法向与物理光照场（自适应局部半径，瓶肩与瓶身均保持立体感）
    local_r = np.full((h, w), radius, dtype=np.float32)
    in_shoulder = (yy >= y_neck_bot) & (yy < y_shoulder_bot)
    t_sh = np.clip((yy - y_neck_bot) / max(1.0, y_shoulder_bot - y_neck_bot), 0.0, 1.0)
    s_sh = 0.5 - 0.5 * np.cos(np.pi * t_sh)
    local_r = np.where(in_shoulder, r_neck + (radius - r_neck) * (s_sh ** 0.82), local_r)
    local_r = np.where(yy < y_neck_bot, r_neck, local_r)

    nx = np.clip((xx - cx) / np.maximum(local_r, 1.0), -1.0, 1.0)
    nz = np.sqrt(np.maximum(0.0, 1.0 - nx * nx))

    # Lambertian 漫反射（左上方棚拍主光）+ 边缘菲涅尔压暗
    lx, lz = -0.42, 0.9075
    lambert = np.clip(nx * lx + nz * lz, 0.0, 1.0)
    fresnel_dark = 1.0 - 0.25 * ((1.0 - nz) ** 2.1)
    shoulder_lift = np.where(in_shoulder, 0.07 * (1.0 - t_sh), 0.0)
    bottle_diffuse = np.clip((0.50 + 0.56 * lambert + shoulder_lift) * fresnel_dark, 0.30, 1.12)

    # 温润磨砂陶瓷/雾面玻璃瓶体底色（轻微呼应策展主色）
    base_l, base_c, base_h = hex_to_oklch(theme.get("bg", "#F4EFE6"))
    bottle_hex = nudge_away_from_tailwind(oklch_to_hex(min(0.92, max(0.84, base_l)), min(0.018, base_c * 0.65), base_h))
    bottle_rgb = _hex_to_rgb_f32(bottle_hex)
    _draw_aa_polygon(canvas, body_pts, bottle_rgb, lighting=bottle_diffuse[..., None])

    # 瓶颈过渡环（磨砂浅金属/香槟环）
    collar_pts = [
        (cx - r_neck - 4.0, y_cap_bot - 2.0),
        (cx + r_neck + 4.0, y_cap_bot - 2.0),
        (cx + r_neck + 4.0, y_neck_bot + 6.0),
        (cx - r_neck - 4.0, y_neck_bot + 6.0),
    ]
    nx_cap = np.clip((xx - cx) / max(1.0, r_cap), -1.0, 1.0)
    nz_cap = np.sqrt(np.maximum(0.0, 1.0 - nx_cap * nx_cap))
    metal_light = np.clip(
        0.56 + 0.44 * np.clip(nx_cap * lx + nz_cap * lz, 0.0, 1.0) + 0.22 * np.exp(-((nx_cap + 0.44) / 0.14) ** 2),
        0.35,
        1.18,
    )[..., None]
    _draw_aa_polygon(canvas, collar_pts, (192.0, 184.0, 171.0), lighting=metal_light)

    # 磨砂胡桃木/深炭金属圆柱瓶盖（含顶部椭圆透视盖面）
    cap_pts: list[tuple[float, float]] = [
        (cx - r_cap, y_cap_top),
        (cx + r_cap, y_cap_top),
        (cx + r_cap, y_cap_bot),
    ]
    for i in range(1, 17):
        ang = math.pi * (i / 16.0)
        cap_pts.append((cx + r_cap * math.cos(ang), y_cap_bot + 7.5 * math.sin(ang)))
    cap_wood_grain = 1.0 + 0.025 * np.sin(xx * 0.65 + np.sin(yy * 0.04))
    cap_light = np.clip((0.52 + 0.50 * np.clip(nx_cap * lx + nz_cap * lz, 0.0, 1.0)) * cap_wood_grain, 0.32, 1.12)[..., None]
    _draw_aa_polygon(canvas, cap_pts, (62.0, 52.0, 44.0), lighting=cap_light)

    cap_top_pts = [
        (cx + r_cap * math.cos(2.0 * math.pi * i / 36.0), y_cap_top + 11.0 * math.sin(2.0 * math.pi * i / 36.0))
        for i in range(36)
    ]
    _draw_aa_polygon(canvas, cap_top_pts, (86.0, 74.0, 64.0), lighting=1.04)

    # ── 真实圆柱投影反映射贴标（cv2.remap） ──
    y_lbl_top = 488.0
    y_lbl_bot = 928.0
    lbl_h = y_lbl_bot - y_lbl_top
    theta_max = math.radians(76.0)
    arc_drop = 24.0

    # 展开平面标签的物理宽高比 = 弧长 / 标签高
    arc_width = 2.0 * radius * theta_max
    cropped = _cover_crop(artwork_rgb, arc_width / lbl_h)
    ah, aw = cropped.shape[:2]

    # 柱面角 theta = arcsin(clip((x - xc) / R, -1, 1))，边缘产生真实余弦透视压缩
    nx_body = np.clip((xx - cx) / radius, -1.0, 1.0)
    theta = np.arcsin(nx_body)
    cos_t = np.cos(theta)

    # 垂直方向叠加 arc_drop * cos(theta)，使标签横线与文字随柱面自然下弯
    y_curve_top = y_lbl_top + arc_drop * cos_t
    map_x = ((theta / (2.0 * theta_max) + 0.5) * float(aw - 1)).astype(np.float32)
    map_y = (((yy - y_curve_top) / lbl_h) * float(ah - 1)).astype(np.float32)

    warped_label = cv2.remap(
        cropped.astype(np.float32),
        map_x,
        map_y,
        interpolation=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    )

    # 零锯齿解析软掩码（水平柱面角范围 + 垂直弯曲上下缘）
    in_cyl = np.abs(xx - cx) <= radius
    aa_theta = 1.6 / radius
    mask_h = np.clip((theta_max - np.abs(theta)) / aa_theta + 0.5, 0.0, 1.0) * in_cyl.astype(np.float32)
    y_curve_bot = y_lbl_bot + arc_drop * cos_t
    mask_top = np.clip((yy - y_curve_top) / 1.6 + 0.5, 0.0, 1.0)
    mask_bot = np.clip((y_curve_bot - yy) / 1.6 + 0.5, 0.0, 1.0)
    label_mask = np.clip(mask_h * mask_top * mask_bot, 0.0, 1.0)

    # 标签同步承接柱面 Lambertian 漫反射与边缘菲涅尔压暗
    lbl_shade = np.clip((0.58 + 0.48 * lambert) * (1.0 - 0.22 * ((1.0 - nz) ** 2.0)), 0.36, 1.06)[..., None]
    shaded_label = np.clip(warped_label * lbl_shade, 0.0, 255.0)
    m3 = label_mask[..., None]
    canvas[:] = canvas * (1.0 - m3) + shaded_label * m3

    # 瓶身 + 标签共用双条纵贯棚拍柔光箱高光（Screen 混合），彻底消除贴纸割裂感
    body_mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(body_mask_hi, [np.round(np.asarray(body_pts, dtype=np.float32) * 2.0).astype(np.int32)], 255)
    body_mask = cv2.resize(body_mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0

    spec_key = 0.42 * np.exp(-((nx + 0.45) / 0.12) ** 2)
    spec_rim = 0.24 * np.exp(-((nx - 0.67) / 0.085) ** 2)
    # 标签区偏哑光纸质，高光略柔和（0.58x）；裸瓶玻璃/陶瓷区高光更通透
    surface_gloss = 1.0 - 0.42 * label_mask
    spec_band = np.clip((spec_key + spec_rim) * surface_gloss * body_mask, 0.0, 0.65)[..., None]
    c_norm = np.clip(canvas / 255.0, 0.0, 1.0)
    canvas[:] = np.clip((1.0 - (1.0 - c_norm) * (1.0 - spec_band)) * 255.0, 0.0, 255.0)

    r_lbl = radius * math.sin(theta_max)
    label_quad = [
        (cx - r_lbl, y_lbl_top),
        (cx + r_lbl, y_lbl_top),
        (cx + r_lbl, y_lbl_bot + arc_drop),
        (cx - r_lbl, y_lbl_bot + arc_drop),
    ]
    return canvas, label_quad


def _smooth_closed_polygon(pts: list[tuple[float, float]], steps: int = 8) -> list[tuple[float, float]]:
    """使用封闭向心 Catmull-Rom 样条平滑轮廓折线，消除衣物与兜帽的 2D 多边形硬角。"""
    n = len(pts)
    if n < 3 or steps <= 1:
        return pts
    out: list[tuple[float, float]] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]
        for s in range(steps):
            t = s / float(steps)
            t2 = t * t
            t3 = t2 * t
            x = 0.5 * (
                (2.0 * p1[0])
                + (-p0[0] + p2[0]) * t
                + (2.0 * p0[0] - 5.0 * p1[0] + 4.0 * p2[0] - p3[0]) * t2
                + (-p0[0] + 3.0 * p1[0] - 3.0 * p2[0] + p3[0]) * t3
            )
            y = 0.5 * (
                (2.0 * p1[1])
                + (-p0[1] + p2[1]) * t
                + (2.0 * p0[1] - 5.0 * p1[1] + 4.0 * p2[1] - p3[1]) * t2
                + (-p0[1] + 3.0 * p1[1] - 3.0 * p2[1] + p3[1]) * t3
            )
            out.append((x, y))
    return out


def _render_apparel_hoodie(
    artwork_rgb: Any,
    theme: dict[str, Any],
) -> tuple[Any, list[tuple[float, float]]]:
    """场景 7：重磅纯棉连帽卫衣褶皱置换样机（光滑有机轮廓 + 腋下/垂坠物理褶皱高度场 + 显著 cv2.remap 畸变 + Multiply 织物融合）。"""
    import cv2
    import numpy as np

    w, h = 1600, 1200
    canvas = _studio_backdrop(w, h, theme["bg"], horizon_ratio=None, warm_shift=0.009, grain=2.1)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)

    cx = 800.0
    # 构造自然垂坠重磅连帽卫衣控制点并经 Catmull-Rom 曲线平滑，彻底告别折线纸片感
    hoodie_ctrl: list[tuple[float, float]] = [
        (694.0, 214.0), (618.0, 240.0), (506.0, 292.0),
        (426.0, 396.0), (344.0, 566.0), (276.0, 774.0), (256.0, 890.0),
        (356.0, 916.0), (416.0, 764.0), (488.0, 594.0), (536.0, 518.0),
        (524.0, 738.0), (516.0, 964.0), (528.0, 1044.0),
        (660.0, 1056.0), (800.0, 1058.0), (940.0, 1056.0), (1072.0, 1044.0),
        (1084.0, 964.0), (1076.0, 738.0), (1064.0, 518.0),
        (1112.0, 594.0), (1184.0, 764.0), (1244.0, 916.0), (1344.0, 890.0),
        (1324.0, 774.0), (1256.0, 566.0), (1174.0, 396.0), (1094.0, 292.0),
        (982.0, 240.0), (906.0, 214.0),
    ]
    hoodie_pts = _smooth_closed_polygon(hoodie_ctrl, steps=6)

    hood_outer_pts = _smooth_closed_polygon([
        (686.0, 216.0), (664.0, 154.0), (718.0, 104.0), (800.0, 92.0),
        (882.0, 104.0), (936.0, 154.0), (914.0, 216.0),
        (868.0, 292.0), (800.0, 310.0), (732.0, 292.0),
    ], steps=8)
    hood_inner_pts = _smooth_closed_polygon([
        (716.0, 206.0), (730.0, 152.0), (800.0, 136.0), (870.0, 152.0),
        (884.0, 206.0), (850.0, 274.0), (800.0, 290.0), (750.0, 274.0),
    ], steps=8)

    # 双层平铺柔和落地投影
    shadow_far = [(p[0] + 18.0, p[1] + 24.0) for p in hoodie_pts]
    shadow_near = [(p[0] + 6.0, p[1] + 10.0) for p in hoodie_pts]
    _draw_soft_shadow(canvas, shadow_far, opacity=0.22, blur_sigma=28.0)
    _draw_soft_shadow(canvas, shadow_near, opacity=0.32, blur_sigma=10.0)

    # 程序化生成物理垂坠褶皱高度场 H(x, y)：强化躯干大垂褶 + 左右腋下斜向拉力褶 + 袖管折痕
    xn = (xx - 516.0) / 568.0
    yn = (yy - 240.0) / 810.0
    # 躯干主垂坠波浪（非对称频率更像真实布料垂落）
    fold_drape = (
        0.58 * np.sin(xn * math.pi * 3.8 + 0.72 * yn + 0.35)
        + 0.36 * np.sin(xn * math.pi * 6.4 - 0.55 * yn + 1.15)
    ) * (0.48 + 0.52 * np.clip(yn, 0.0, 1.0))
    # 左/右腋下向胸中延伸的斜向自然拉力褶
    ax_l = np.exp(-((xn - 0.14) ** 2 / 0.065 + (yn - 0.38) ** 2 / 0.075))
    ax_r = np.exp(-((xn - 0.86) ** 2 / 0.065 + (yn - 0.38) ** 2 / 0.075))
    fold_diag_l = np.sin((xn * 4.2 - yn * 3.4) * math.pi) * (0.35 + 0.85 * ax_l) * np.exp(-((xn - 0.25) / 0.36) ** 2)
    fold_diag_r = np.sin(((1.0 - xn) * 4.2 - yn * 3.4) * math.pi) * (0.35 + 0.85 * ax_r) * np.exp(-((xn - 0.75) / 0.36) ** 2)
    # 胸中柔和斜向大起伏（让印花清晰随褶皱弯曲）
    chest_wave = 0.48 * np.sin((xn * 2.7 + yn * 1.45) * math.pi + 0.4) * np.exp(-((yn - 0.42) / 0.36) ** 2)
    # 局域自然肘弯单折（仅集中于左右肘弯，消除全袖等距斑马正弦纹）+ 袖筒自然圆润压暗
    elbow_l = np.exp(-(((xx - 372.0) / 86.0) ** 2 + ((yy - 635.0) / 56.0) ** 2))
    elbow_r = np.exp(-(((xx - 1228.0) / 86.0) ** 2 + ((yy - 635.0) / 56.0) ** 2))
    sleeve_fold = (
        0.26 * np.sin((yy - 635.0) * 0.042 + 0.4) * elbow_l
        + 0.26 * np.sin((yy - 640.0) * 0.039 - 0.3) * elbow_r
    ).astype(np.float32)

    height_field = (0.55 * fold_drape + 0.38 * fold_diag_l + 0.38 * fold_diag_r + chest_wave + sleeve_fold).astype(np.float32)
    height_field = cv2.GaussianBlur(height_field, (0, 0), sigmaX=7.0, sigmaY=7.0)
    # 归一化高度场使波峰波谷幅度稳定
    hf_std = max(0.25, float(np.std(height_field[260:1020, 520:1080])))
    height_field = (height_field / hf_std * 0.65).astype(np.float32)

    dh_dy, dh_dx = np.gradient(height_field)

    # 重磅纯棉经纬粗织纹理 + 强烈立体感棚拍侧光（亮脊 + 暗谷 + 躯干圆润体积压暗）
    rng = np.random.default_rng(5220)
    cotton_slub = rng.normal(0.0, 0.014, (h, w)).astype(np.float32)
    weave = 1.0 + 0.020 * np.sin(xx * 1.85) + 0.018 * np.sin(yy * 1.95) + cotton_slub
    torso_round = 0.13 * np.clip(((xn - 0.5) / 0.52) ** 2, 0.0, 1.4)
    collar_ao = 0.15 * np.exp(-(((xx - cx) / 145.0) ** 2 + ((yy - 308.0) / 58.0) ** 2))
    axilla_ao = 0.14 * (ax_l + ax_r)
    fold_shading = np.clip(
        0.96
        - 4.6 * dh_dx
        - 2.4 * dh_dy
        + 0.075 * height_field
        - torso_round
        - collar_ao
        - axilla_ao,
        0.64,
        1.11,
    )
    hoodie_light = np.clip(weave * fold_shading, 0.62, 1.12)[..., None]

    # 重磅燕麦本白棉卫衣底色
    cotton_base = (229.0, 224.0, 215.0)
    _draw_aa_polygon(canvas, hoodie_pts, cotton_base, lighting=hoodie_light)

    # 兜帽落胸柔影 + 立体双层兜帽外廓 + 深凹渐变内衬与后领贴边车线
    _draw_soft_shadow(canvas, [(p[0] + 6.0, p[1] + 18.0) for p in hood_outer_pts], opacity=0.22, blur_sigma=16.0)
    hood_fold = 0.94 + 0.09 * np.sin((xx - cx) * 0.042 + 0.4) - 0.12 * np.clip(((xx - cx) / 135.0) ** 2, 0.0, 1.2)
    hood_light = np.clip(hood_fold * weave, 0.70, 1.09)[..., None]
    _draw_aa_polygon(canvas, hood_outer_pts, (220.0, 214.0, 204.0), lighting=hood_light)

    # 兜帽深凹内腔：顶暗底柔 + 左右侧壁环绕阴影，彻底告别平涂八边形
    in_rx = (xx - cx) / 84.0
    cavity_ao = np.clip(
        0.54
        + 0.28 * np.clip((yy - 140.0) / 150.0, 0.0, 1.0)
        - 0.16 * np.clip(in_rx * in_rx, 0.0, 1.2)
        + 0.05 * np.sin((xx - cx) * 0.08),
        0.38,
        0.84,
    )
    _draw_aa_polygon(canvas, hood_inner_pts, (172.0, 166.0, 157.0), lighting=(cavity_ao * weave)[..., None])
    # 兜帽帽口内侧暗边与后领车线弧（单次 cv2.polylines 极速抗锯齿渲染）
    hood_line_mask = np.zeros((h, w), dtype=np.float32)
    cv2.polylines(
        hood_line_mask,
        [np.round(np.asarray(hood_inner_pts, dtype=np.float32)).astype(np.int32).reshape((-1, 1, 2))],
        True,
        0.45,
        2,
        cv2.LINE_AA,
    )
    collar_stitch = [
        (cx - 56.0 + 112.0 * (k / 24.0), 258.0 + 14.0 * math.sin(math.pi * k / 24.0))
        for k in range(25)
    ]
    for k in range(0, len(collar_stitch) - 1, 2):
        p0 = (int(round(collar_stitch[k][0])), int(round(collar_stitch[k][1])))
        p1 = (int(round(collar_stitch[k + 1][0])), int(round(collar_stitch[k + 1][1])))
        cv2.line(hood_line_mask, p0, p1, 0.55, 1, cv2.LINE_AA)
    hlm = np.clip(hood_line_mask, 0.0, 1.0)[..., None]
    canvas[:] = canvas * (1.0 - hlm) + np.array([115.0, 109.0, 101.0], dtype=np.float32) * hlm

    # 领口金属气眼与带投射阴影的自然微弯棉质抽绳
    for side in (-1.0, 1.0):
        ex = cx + side * 34.0
        ey = 296.0
        cv2.circle(canvas, (int(ex), int(ey)), 5, (132.0, 126.0, 118.0), -1, cv2.LINE_AA)
        cv2.circle(canvas, (int(ex), int(ey)), 2, (82.0, 76.0, 70.0), -1, cv2.LINE_AA)
        cord_pts: list[tuple[int, int]] = []
        cord_sh_pts: list[tuple[int, int]] = []
        for idx in range(29):
            t = idx / 28.0
            px = ex + side * (8.5 * math.sin(t * math.pi * 1.15) + 5.5 * t)
            py = ey + 124.0 * t
            cord_pts.append((int(round(px)), int(round(py))))
            cord_sh_pts.append((int(round(px + 5.0)), int(round(py + 6.0))))
        # 先画抽绳在胸前的柔和阴影层
        sh_layer = np.zeros((h, w), dtype=np.float32)
        cv2.polylines(sh_layer, [np.array(cord_sh_pts, dtype=np.int32).reshape((-1, 1, 2))], False, 1.0, 7, cv2.LINE_AA)
        sh_layer = cv2.GaussianBlur(sh_layer, (0, 0), sigmaX=4.0, sigmaY=4.0) * 0.24
        canvas[:] = canvas * (1.0 - sh_layer[..., None])

        arr_c = np.array(cord_pts, dtype=np.int32).reshape((-1, 1, 2))
        cv2.polylines(canvas, [arr_c], False, (172.0, 166.0, 156.0), 6, cv2.LINE_AA)
        cv2.polylines(canvas, [arr_c], False, (238.0, 234.0, 226.0), 3, cv2.LINE_AA)
        ax, ay = cord_pts[-1]
        cv2.line(canvas, (ax, ay), (ax + int(side * 1), ay + 15), (138.0, 132.0, 124.0), 5, cv2.LINE_AA)
        cv2.line(canvas, (ax - 1, ay + 1), (ax, ay + 14), (206.0, 200.0, 192.0), 1, cv2.LINE_AA)

    # 罗纹下摆与左右罗纹袖口立体竖棱纹理
    rib_pattern = (0.94 + 0.065 * np.sin(xx * 1.05))[..., None]
    hem_pts = [(520.0, 976.0), (1080.0, 976.0), (1072.0, 1044.0), (800.0, 1058.0), (528.0, 1044.0)]
    _draw_aa_polygon(canvas, hem_pts, (220.0, 215.0, 206.0), lighting=hoodie_light * rib_pattern)
    _blend_aa_line(canvas, (522.0, 976.0), (1078.0, 976.0), (148.0, 142.0, 132.0), thickness=2, alpha=0.65)
    _blend_aa_line(canvas, (522.0, 980.0), (1078.0, 980.0), (244.0, 240.0, 232.0), thickness=1, alpha=0.45)

    for cuff_pts in (
        [(266.0, 838.0), (376.0, 864.0), (356.0, 916.0), (256.0, 890.0)],
        [(1224.0, 864.0), (1334.0, 838.0), (1344.0, 890.0), (1244.0, 916.0)],
    ):
        _draw_aa_polygon(canvas, cuff_pts, (220.0, 215.0, 206.0), lighting=hoodie_light * rib_pattern)
        _blend_aa_line(canvas, cuff_pts[0], cuff_pts[1], (148.0, 142.0, 132.0), thickness=2, alpha=0.60)

    # 立体袋鼠兜：柔和外投射影 + 微凸鼓胀光照 + 袋口斜切暗谷 + 双针车线
    pocket_ctrl = [
        (648.0, 772.0), (800.0, 768.0), (952.0, 772.0),
        (1008.0, 886.0), (992.0, 974.0), (800.0, 978.0), (608.0, 974.0), (592.0, 886.0),
    ]
    pocket_pts = _smooth_closed_polygon(pocket_ctrl, steps=5)
    _draw_soft_shadow(canvas, [(p[0] + 3.0, p[1] + 7.0) for p in pocket_pts], opacity=0.20, blur_sigma=9.0)
    pocket_puff = np.clip(1.03 - 0.08 * (((xx - cx) / 210.0) ** 2 + ((yy - 875.0) / 120.0) ** 2), 0.90, 1.05)[..., None]
    _draw_aa_polygon(canvas, pocket_pts, (225.0, 220.0, 211.0), lighting=hoodie_light * pocket_puff)
    # 两侧斜切袋口柔化暗谷阴影（带高斯柔边立体折入感）
    slit_mask = np.zeros((h, w), dtype=np.float32)
    cv2.line(slit_mask, (648, 774), (594, 886), 1.0, 9, cv2.LINE_AA)
    cv2.line(slit_mask, (952, 774), (1006, 886), 1.0, 9, cv2.LINE_AA)
    slit_sh = cv2.GaussianBlur(slit_mask, (0, 0), sigmaX=4.5, sigmaY=4.5) * 0.28
    canvas[:] = canvas * (1.0 - slit_sh[..., None])
    _blend_aa_line(canvas, (648.0, 774.0), (594.0, 886.0), (112.0, 106.0, 98.0), thickness=3, alpha=0.62)
    _blend_aa_line(canvas, (952.0, 774.0), (1006.0, 886.0), (112.0, 106.0, 98.0), thickness=3, alpha=0.62)
    # 袋鼠兜双针暗车缝虚线（单次掩码合成，毫秒级极速）
    pkt_line_mask = np.zeros((h, w), dtype=np.float32)
    for idx in range(0, len(pocket_pts), 2):
        p0 = (int(round(pocket_pts[idx][0])), int(round(pocket_pts[idx][1])))
        p1 = (int(round(pocket_pts[(idx + 1) % len(pocket_pts)][0])), int(round(pocket_pts[(idx + 1) % len(pocket_pts)][1])))
        cv2.line(pkt_line_mask, p0, p1, 0.65, 1, cv2.LINE_AA)
    plm = np.clip(pkt_line_mask, 0.0, 1.0)[..., None]
    canvas[:] = canvas * (1.0 - plm) + np.array([148.0, 142.0, 132.0], dtype=np.float32) * plm

    # ── 胸前印花区显著物理褶皱置换（cv2.remap）+ Multiply 正片叠底 + 亮脊漫反射高光 ──
    chest_quad = [(614.0, 398.0), (986.0, 398.0), (986.0, 738.0), (614.0, 738.0)]
    target_aspect = _quad_aspect(chest_quad)
    cropped = _cover_crop(artwork_rgb, target_aspect)
    ah, aw = cropped.shape[:2]

    src_pts = np.array([[0.0, 0.0], [aw - 1.0, 0.0], [aw - 1.0, ah - 1.0], [0.0, ah - 1.0]], dtype=np.float32)
    dst_pts = np.array(chest_quad, dtype=np.float32)
    hmat = cv2.getPerspectiveTransform(src_pts, dst_pts)

    warped_art = cv2.warpPerspective(
        cropped,
        hmat,
        (w, h),
        flags=cv2.INTER_LANCZOS4,
        borderMode=cv2.BORDER_REPLICATE,
    ).astype(np.float32)

    mask_hi = np.zeros((h * 2, w * 2), dtype=np.uint8)
    cv2.fillPoly(mask_hi, [np.round(dst_pts * 2.0).astype(np.int32)], 255)
    art_mask = cv2.resize(mask_hi, (w, h), interpolation=cv2.INTER_AREA).astype(np.float32) / 255.0
    art_mask = cv2.GaussianBlur(art_mask, (0, 0), sigmaX=2.2, sigmaY=2.2)

    # 利用高度场梯度 + 垂坠低频位移场对胸前印花施加清晰可见的布褶起伏畸变（±14px）
    disp_x = np.clip(dh_dx * 420.0 + height_field * 7.5, -15.0, 15.0).astype(np.float32)
    disp_y = np.clip(dh_dy * 420.0 + height_field * 6.0, -14.0, 14.0).astype(np.float32)
    map_x = np.clip(xx + disp_x, 0.0, float(w - 1))
    map_y = np.clip(yy + disp_y, 0.0, float(h - 1))

    warped_art = cv2.remap(warped_art, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    art_mask = cv2.remap(art_mask, map_x, map_y, interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)

    # Multiply 正片叠底：透出底层棉布经纬肌理与深沉褶皱暗谷，彻底告别白块贴纸感
    white_ref = max(float(np.percentile(cropped, 97)), 240.0)
    ink_transmittance = np.clip(warped_art / white_ref, 0.0, 1.0)
    multiplied = canvas * (0.09 + 0.91 * ink_transmittance)

    # 在褶皱亮脊叠加柔和织物漫反射高光，增强立体起伏
    ridge = np.clip(height_field, 0.0, 1.2)[..., None] * 0.085
    m_norm = np.clip(multiplied / 255.0, 0.0, 1.0)
    printed_hoodie = (1.0 - (1.0 - m_norm) * (1.0 - ridge)) * 255.0

    m3 = np.clip(art_mask, 0.0, 1.0)[..., None]
    canvas[:] = np.clip(canvas * (1.0 - m3) + printed_hoodie * m3, 0.0, 255.0)
    return canvas, chest_quad


def render_mockup(
    artwork_path: Path | str,
    scene: str,
    out_png: Path | str,
    *,
    palette_name: str = "warm-editorial",
    side_artwork_path: Path | str | None = None,
    title: str = "",
    custom_quad: list[tuple[float, float]] | None = None,
    scene_bg: Path | str | None = None,
) -> dict[str, Any]:
    """将平面画稿经透视/曲面/褶皱置换映射与棚拍光照渲染到 7 套内置 3D 样机或自定义底图并导出高清 PNG。"""
    import numpy as np
    from PIL import Image

    artwork_rgb = _load_rgb_image(artwork_path)
    theme = _resolve_studio_palette(palette_name)
    mapping_type = "planar"

    if custom_quad is not None and scene_bg is not None:
        if len(custom_quad) != 4:
            raise ValueError(f"custom_quad 必须包含 4 个顶点坐标，收到 {len(custom_quad)} 个。")
        bg_rgb = _load_rgb_image(scene_bg).astype(np.float32)
        quad = [(float(p[0]), float(p[1])) for p in custom_quad]
        out_f32 = _warp_plane_onto_canvas(
            bg_rgb,
            artwork_rgb,
            quad,
            lighting_map=0.98,
            specular_strength=0.06,
        )
        scene_label = (scene or "custom").strip().lower() or "custom"
    else:
        scene_key = str(scene or "").strip().lower()
        if scene_key not in MOCKUP_SCENES:
            raise ValueError(f"未知样机场景 {scene!r}，可选：{', '.join(MOCKUP_SCENES)}")
        scene_label = scene_key
        if scene_key == "poster-frame":
            out_f32, quad = _render_poster_frame(artwork_rgb, theme)
        elif scene_key == "laptop-desk":
            out_f32, quad = _render_laptop_desk(artwork_rgb, theme)
        elif scene_key == "phone-stand":
            out_f32, quad = _render_phone_stand(artwork_rgb, theme)
        elif scene_key == "packaging-box":
            side_rgb = _load_rgb_image(side_artwork_path) if side_artwork_path is not None else None
            out_f32, quad = _render_packaging_box(artwork_rgb, theme, side_artwork_rgb=side_rgb, title=title)
        elif scene_key == "tote-studio":
            out_f32, quad = _render_tote_studio(artwork_rgb, theme)
            mapping_type = "displacement"
        elif scene_key == "bottle-cylinder":
            out_f32, quad = _render_bottle_cylinder(artwork_rgb, theme)
            mapping_type = "cylindrical"
        else:
            out_f32, quad = _render_apparel_hoodie(artwork_rgb, theme)
            mapping_type = "displacement"

    out_u8 = np.clip(np.round(out_f32), 0, 255).astype(np.uint8)
    target = Path(out_png)
    target.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out_u8, mode="RGB").save(target, format="PNG", optimize=True)
    h, w = out_u8.shape[:2]

    return {
        "ok": True,
        "scene": scene_label,
        "output_png": str(target),
        "size": [int(w), int(h)],
        "quad": [[round(float(x), 2), round(float(y), 2)] for x, y in quad],
        "palette": palette_name,
        "mapping_type": mapping_type,
    }
