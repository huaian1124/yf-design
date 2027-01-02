"""yf-design 商业 3D 透视样机、纯标准库矢量条形码、毫米包装刀版图与无缝底纹引擎（薄门面 + CLI）。

核心实现已拆分至同目录内部子包 `_mockup_engine/`：
- `barcode.py`: EAN-13 / Code 128B 编码表与矢量条码 SVG
- `studio_3d.py`: 棚拍背景、透视变换、软阴影与 7 套 3D 样机渲染器
- `dieline.py`: 5 套 FEFCO 1:1 毫米包装刀版图、尺寸标注与 PDF 导出
- `pattern.py`: 4 套数学无缝平铺矢量品牌底纹生成器
"""
from __future__ import annotations

import argparse
import importlib
from typing import Any
import json
from pathlib import Path
import sys

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio

_CLI_BARCODE_SYMBOLOGIES: tuple[str, ...] = ("ean13", "code128")
_CLI_DIELINE_TYPES: tuple[str, ...] = ("tuck-box", "bottle-label", "mailer-box", "pillow-box", "trifold-brochure")
_CLI_MOCKUP_SCENES: tuple[str, ...] = ("poster-frame", "laptop-desk", "phone-stand", "packaging-box", "tote-studio", "bottle-cylinder", "apparel-hoodie")
_CLI_PATTERN_STYLES: tuple[str, ...] = ("guilloche", "bauhaus-tile", "terrazzo-organic", "celadon-wave")

_LAZY_EXPORTS: tuple[str, ...] = (
    "BARCODE_SYMBOLOGIES",
    "DIELINE_TYPES",
    "MOCKUP_SCENES",
    "PATTERN_STYLES",
    "generate_brand_pattern",



    "_CODE128_PATTERNS",
    "_EAN13_G",
    "_EAN13_L",
    "_EAN13_PARITY",
    "_EAN13_R",
    "_FONT_STACK_MONO",
    "_FONT_STACK_SANS",
    "_FONT_STACK_SERIF",
    "_bilinear_quad_pt",
    "_blend_aa_line",
    "_build_auto_side_panel",
    "_build_bauhaus_pattern_inner",
    "_build_bottle_label_svg",
    "_build_celadon_wave_pattern_inner",
    "_build_guilloche_pattern_inner",
    "_build_mailer_box_svg",
    "_build_mark_svg_group",
    "_build_pillow_box_svg",
    "_build_terrazzo_pattern_inner",
    "_build_trifold_brochure_svg",
    "_build_tuck_box_svg",
    "_cover_crop",
    "_dim_h",
    "_dim_v",
    "_draw_aa_polygon",
    "_draw_soft_ellipse_shadow",
    "_draw_soft_shadow",
    "_embed_barcode_in_mm",
    "_encode_code128b_bits",
    "_encode_ean13_bits",
    "_export_dieline_pdf",
    "_fmt_num",
    "_hex_to_rgb_f32",
    "_legend_and_footer",
    "_load_rgb_image",
    "_quad_aspect",
    "_render_apparel_hoodie",
    "_render_bottle_cylinder",
    "_render_laptop_desk",
    "_render_packaging_box",
    "_render_phone_stand",
    "_render_poster_frame",
    "_render_svg_to_png_exact",
    "_render_tote_studio",
    "_resolve_pattern_tokens",
    "_resolve_studio_palette",
    "_sample_artwork_border_rgb",
    "_smooth_closed_polygon",
    "_studio_backdrop",
    "_warp_plane_onto_canvas",
    "build_packaging_dieline",
    "compute_ean13_check_digit",
    "generate_barcode_svg",
    "generate_seamless_pattern",
    "render_mockup",
)

# 兼容别名
# 兼容别名（由 PEP 562 __getattr__ 透明代理至 _mockup_engine.generate_seamless_pattern）


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        prog="mockup_engine.py",
        description="yf-design 商业 3D 透视样机、纯标准库矢量条形码与物理毫米包装刀版图引擎",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出全部内置样机场景、刀版类型与条形码制式")
    p_list.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_render = sub.add_parser("render", help="将平面画稿渲染至 3D 透视棚拍样机")
    p_render.add_argument("artwork", help="输入画稿 PNG/JPG 路径")
    p_render.add_argument("--scene", required=True, help=f"样机场景：{', '.join(_CLI_MOCKUP_SCENES)}")
    p_render.add_argument("--out", required=True, help="输出 PNG 路径")
    p_render.add_argument("--palette", default="warm-editorial", help="棚拍环境色板名")
    p_render.add_argument("--side-artwork", default=None, help="packaging-box 可选右侧面画稿路径")
    p_render.add_argument("--title", default="", help="packaging-box 自动侧面板标题")
    p_render.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_bc = sub.add_parser("barcode", help="生成纯标准库矢量条形码 SVG")
    p_bc.add_argument("data", help="待编码数据（EAN-13 为 12/13 位数字；Code 128B 为 1–48 位可见 ASCII）")
    p_bc.add_argument("--symbology", default="ean13", choices=_CLI_BARCODE_SYMBOLOGIES, help="条形码制式")
    p_bc.add_argument("--out", required=True, help="输出 SVG 路径")
    p_bc.add_argument("--fg", default="#16181A", help="前景色十六进制")
    p_bc.add_argument("--bg", default="#FFFFFF", help="背景色十六进制")
    p_bc.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_die = sub.add_parser("dieline", help="生成 1:1 物理毫米包装刀版图 SVG/PDF")
    p_die.add_argument("--type", dest="dieline_type", required=True, choices=_CLI_DIELINE_TYPES, help="刀版类型")
    p_die.add_argument("--out-dir", required=True, help="输出目录")
    p_die.add_argument("--brand", default="青瓷工坊", help="品牌名称")
    p_die.add_argument("--subtitle", default="CELADON STUDIO", help="品牌英文副标")
    p_die.add_argument("--product-name", default="青釉冷杉香薰礼盒", help="产品名称")
    p_die.add_argument("--net-content", default="150 mL · 5.07 fl. oz.", help="净含量/规格")
    p_die.add_argument("--barcode", default="690123456789", help="EAN-13 条码数据（12 或 13 位）")
    p_die.add_argument("--palette", default="celadon-craft", help="品牌色板名")
    p_die.add_argument("--style", default="golden-spiral", help="徽标样式")
    p_die.add_argument("--width-mm", type=float, default=None, help="宽度（毫米）")
    p_die.add_argument("--depth-mm", type=float, default=None, help="厚度/深度（毫米）")
    p_die.add_argument("--height-mm", type=float, default=None, help="高度（毫米）")
    p_die.add_argument("--bleed-mm", type=float, default=3.0, help="外出血（毫米）")
    p_die.add_argument("--no-pdf", action="store_true", help="仅导出 SVG，不导出 PDF")
    p_die.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    p_pat = sub.add_parser("pattern", help="生成数学无缝平铺矢量品牌底纹（SVG + 单块 PNG + 2×2 验证图）")
    p_pat.add_argument("style", choices=_CLI_PATTERN_STYLES, help=f"无缝底纹样式：{', '.join(_CLI_PATTERN_STYLES)}")
    p_pat.add_argument("--out-dir", required=True, help="输出目录")
    p_pat.add_argument("--palette", default="celadon-craft", help="OKLCH 策展色板名")
    p_pat.add_argument("--tile-size", type=int, default=512, help="单块平铺单元像素尺寸（默认 512）")
    p_pat.add_argument("--density", type=float, default=1.0, help="图案密度系数（0.3–3.0，默认 1.0）")
    p_pat.add_argument("--seed", type=int, default=42, help="确定性随机种子（默认 42）")
    p_pat.add_argument("--dark", action="store_true", help="启用深色模式底纹配色")
    p_pat.add_argument("--json", action="store_true", help="以 JSON 格式输出")

    args = parser.parse_args(argv)

    if args.cmd == "list":
        payload = {
            "ok": True,
            "mockup_scenes": list(_CLI_MOCKUP_SCENES),
            "dieline_types": list(_CLI_DIELINE_TYPES),
            "barcode_symbologies": list(_CLI_BARCODE_SYMBOLOGIES),
            "pattern_styles": list(_CLI_PATTERN_STYLES),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print("Mockup scenes:", ", ".join(_CLI_MOCKUP_SCENES))
            print("Dieline types:", ", ".join(_CLI_DIELINE_TYPES))
            print("Barcode symbologies:", ", ".join(_CLI_BARCODE_SYMBOLOGIES))
            print("Pattern styles:", ", ".join(_CLI_PATTERN_STYLES))
        return 0

    if args.cmd == "barcode":
        from _mockup_engine import generate_barcode_svg
        res = generate_barcode_svg(
            args.data,
            symbology=args.symbology,
            out_svg=args.out,
            fg_hex=args.fg,
            bg_hex=args.bg,
        )
        if args.json:
            out_payload = {k: v for k, v in res.items() if k != "svg"}
            print(json.dumps(out_payload, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] {res['symbology'].upper()} {res['encoded_data']} -> {res['svg_path']}")
        return 0

    if args.cmd == "render":
        from _mockup_engine import render_mockup
        res = render_mockup(
            args.artwork,
            args.scene,
            args.out,
            palette_name=args.palette,
            side_artwork_path=args.side_artwork,
            title=args.title,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] Mockup ({res['scene']}) {res['size'][0]}x{res['size'][1]} -> {res['output_png']}")
        return 0

    if args.cmd == "dieline":
        from _mockup_engine import build_packaging_dieline
        res = build_packaging_dieline(
            args.dieline_type,
            args.out_dir,
            brand=args.brand,
            subtitle=args.subtitle,
            product_name=args.product_name,
            net_content=args.net_content,
            barcode_data=args.barcode,
            palette_name=args.palette,
            style=args.style,
            width_mm=args.width_mm,
            depth_mm=args.depth_mm,
            height_mm=args.height_mm,
            bleed_mm=args.bleed_mm,
            export_pdf=not args.no_pdf,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"[OK] Dieline ({res['dieline_type']}) {res['sheet_mm']}mm -> {res['svg']}")
        return 0

    if args.cmd == "pattern":
        from _mockup_engine import generate_seamless_pattern
        res = generate_seamless_pattern(
            args.style,
            args.out_dir,
            palette_name=args.palette,
            tile_size=args.tile_size,
            density=args.density,
            seed=args.seed,
            dark_mode=bool(args.dark),
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[OK] Pattern ({res['style']}) {res['tile_size']}px seam={res['seam_error_mean']:.3f} -> {res['files']['svg']}"
            )
        return 0

    return 1


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod = importlib.import_module("_mockup_engine")
    target = "generate_seamless_pattern" if name == "generate_brand_pattern" else name
    val = getattr(mod, target)
    globals()[name] = val
    return val


if __name__ == "__main__":
    raise SystemExit(main())
