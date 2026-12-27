"""yf-design v5.13.0 M1 验收测试：3D 透视样机、纯标准库矢量条形码与物理毫米包装刀版图引擎。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
import mockup_engine


def _make_sample_artwork(path: Path, size: tuple[int, int] = (720, 960)) -> Path:
    """生成高对比度策展测试画稿（带色块、斜线与圆环，便于校验透视映射非纯色）。"""
    w, h = size
    im = Image.new("RGB", (w, h), (242, 236, 224))
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 40, w - 40, h - 40], outline=(31, 94, 81), width=12)
    draw.rectangle([90, 110, w - 90, h // 2], fill=(184, 74, 39))
    draw.ellipse([w // 2 - 140, h // 2 - 140, w // 2 + 140, h // 2 + 140], fill=(24, 34, 29))
    draw.ellipse([w // 2 - 80, h // 2 - 80, w // 2 + 80, h // 2 + 80], fill=(246, 242, 234))
    draw.rectangle([120, int(h * 0.72), w - 120, int(h * 0.84)], fill=(31, 94, 81))
    im.save(path, format="PNG")
    return path


def _collect_imported_modules(py_path: Path) -> set[str]:
    """遍历 AST 收集文件内全部顶层与函数内延迟导入的模块名。"""
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module.split(".")[0])
    return found


class V5130MockupDielineBarcodeTests(unittest.TestCase):
    def test_01_ean13_check_digit_validation_and_svg(self) -> None:
        """测试 1：EAN-13 校验位计算与验证、异常拦截及 95 模块单 <path> SVG 结构。"""
        check = mockup_engine.compute_ean13_check_digit("690123456789")
        self.assertEqual(check, "2")

        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "ean13.svg"
            res = mockup_engine.generate_barcode_svg("690123456789", symbology="ean13", out_svg=out_svg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["symbology"], "ean13")
            self.assertEqual(res["encoded_data"], "6901234567892")
            self.assertEqual(res["check_digit"], "2")
            self.assertEqual(res["modules"], 95)
            self.assertTrue(out_svg.is_file())

            # 合法 13 位输入应直接通过
            res13 = mockup_engine.generate_barcode_svg("6901234567892", symbology="ean13")
            self.assertEqual(res13["encoded_data"], "6901234567892")

            # XML 解析校验：单 <path> 合并条形 + 全部 13 位数字文本
            root = ET.fromstring(res["svg"])
            paths = [el for el in root.iter() if el.tag.endswith("path")]
            texts = [el.text for el in root.iter() if el.tag.endswith("text") and el.text]
            self.assertEqual(len(paths), 1, "EAN-13 应使用单一 <path> 合并绘制全部条形")
            self.assertEqual("".join(texts), "6901234567892")

        # 错误校验位、非数字、错误长度必须抛 ValueError
        for bad in ("6901234567899", "69012345678A", "12345", "69012345678920"):
            with self.assertRaises(ValueError):
                mockup_engine.generate_barcode_svg(bad, symbology="ean13")

    def test_02_code128b_encoding_checksum_and_validation(self) -> None:
        """测试 2：Code 128B 完整 107 表校验、校验和与非法非 ASCII 拦截。"""
        # 验证 107 条宽度编码表完整性（0–105 互异且合 11，106 为 13 模块停止符）
        self.assertEqual(len(mockup_engine._CODE128_PATTERNS), 107)
        self.assertEqual(len(set(mockup_engine._CODE128_PATTERNS[:106])), 106)
        for pat in mockup_engine._CODE128_PATTERNS[:106]:
            self.assertEqual(len(pat), 6)
            self.assertEqual(sum(pat), 11)
        self.assertEqual(mockup_engine._CODE128_PATTERNS[106], (2, 3, 3, 1, 1, 1, 2))

        with tempfile.TemporaryDirectory() as td:
            out_svg = Path(td) / "c128.svg"
            sample = "YF-DESIGN-5130"
            expected_chk = (104 + sum((i + 1) * (ord(c) - 32) for i, c in enumerate(sample))) % 103
            res = mockup_engine.generate_barcode_svg(sample, symbology="code128", out_svg=out_svg)
            self.assertTrue(res["ok"])
            self.assertEqual(res["symbology"], "code128")
            self.assertEqual(res["encoded_data"], sample)
            self.assertEqual(res["check_digit"], str(expected_chk))
            self.assertEqual(res["modules"], 11 * len(sample) + 35)
            self.assertTrue(out_svg.is_file())
            root = ET.fromstring(out_svg.read_text(encoding="utf-8"))
            paths = [el for el in root.iter() if el.tag.endswith("path")]
            self.assertEqual(len(paths), 1)
            self.assertIn(sample, res["svg"])

        for bad in ("", "中文非法", "A" * 49, "BAD\tTAB"):
            with self.assertRaises(ValueError):
                mockup_engine.generate_barcode_svg(bad, symbology="code128")

    def test_03_all_five_studio_mockup_scenes(self) -> None:
        """测试 3：全部 5 套 3D 透视棚拍样机端到端渲染为高清 PNG，尺寸精确且像素分布正常。"""
        expected_sizes = {
            "poster-frame": [1600, 1200],
            "laptop-desk": [1600, 1100],
            "phone-stand": [1400, 1200],
            "packaging-box": [1600, 1200],
            "tote-studio": [1500, 1200],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_sample_artwork(root / "art.png")
            for scene, exp_size in expected_sizes.items():
                out_png = root / f"mockup_{scene}.png"
                res = mockup_engine.render_mockup(art, scene, out_png, palette_name="warm-editorial", title="青瓷工坊")
                self.assertTrue(res["ok"])
                self.assertEqual(res["scene"], scene)
                self.assertEqual(res["size"], exp_size)
                self.assertEqual(len(res["quad"]), 4)
                self.assertTrue(out_png.is_file())
                with Image.open(out_png) as im:
                    self.assertEqual(list(im.size), exp_size)
                    arr = np.asarray(im.convert("RGB"), dtype=np.float32)
                    self.assertGreater(float(arr.std()), 15.0, f"{scene} 画面疑似纯色或对比度过低")
                    self.assertGreater(float(arr.max() - arr.min()), 120.0)

    def test_04_packaging_box_with_custom_side_artwork(self) -> None:
        """测试 4：packaging-box 支持传入自定义右侧面画稿 side_artwork_path 并与自动侧面板产生真实差异。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_sample_artwork(root / "front.png")
            side = _make_sample_artwork(root / "side.png", size=(480, 900))
            out_auto = root / "box_auto.png"
            out_custom = root / "box_custom.png"
            mockup_engine.render_mockup(art, "packaging-box", out_auto, title="青瓷工坊")
            mockup_engine.render_mockup(art, "packaging-box", out_custom, side_artwork_path=side)
            a1 = np.asarray(Image.open(out_auto).convert("RGB"), dtype=np.float32)
            a2 = np.asarray(Image.open(out_custom).convert("RGB"), dtype=np.float32)
            self.assertGreater(float(np.abs(a1 - a2).mean()), 1.0)

    def test_05_custom_quad_and_scene_bg_perspective_warp(self) -> None:
        """测试 5：custom_quad + scene_bg 支持向任意自定义底图执行透视贴图。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_sample_artwork(root / "art.png", size=(600, 400))
            bg_path = root / "custom_bg.png"
            Image.new("RGB", (1000, 700), (230, 226, 218)).save(bg_path, format="PNG")
            out_png = root / "custom_out.png"
            quad = [(180.0, 120.0), (810.0, 160.0), (770.0, 580.0), (210.0, 550.0)]
            res = mockup_engine.render_mockup(
                art,
                "custom-wall",
                out_png,
                custom_quad=quad,
                scene_bg=bg_path,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["size"], [1000, 700])
            self.assertTrue(out_png.is_file())
            arr = np.asarray(Image.open(out_png).convert("RGB"), dtype=np.float32)
            self.assertGreater(float(arr.std()), 15.0)

    def test_06_tuck_box_dieline_svg_and_1to1_mm_pdf(self) -> None:
        """测试 6：tuck-box 刀版图 5 大图层、物理 mm 尺寸、嵌入 EAN-13 与单页 1:1 物理毫米 PDF。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "tuck"
            res = mockup_engine.build_packaging_dieline(
                "tuck-box",
                out_dir,
                brand="青瓷工坊",
                product_name="青釉冷杉香薰礼盒",
                barcode_data="690123456789",
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["dieline_type"], "tuck-box")
            self.assertEqual(res["barcode_ean13"], "6901234567892")
            svg_path = Path(res["svg"])
            pdf_path = Path(res["pdf"])
            self.assertTrue(svg_path.is_file())
            self.assertTrue(pdf_path.is_file())

            svg_text = svg_path.read_text(encoding="utf-8")
            for layer_id in ("layer-bleed", "layer-artwork", "layer-crease", "layer-cut", "layer-dimensions"):
                self.assertIn(f'id="{layer_id}"', svg_text, f"缺少标准刀版图层 {layer_id}")
            self.assertIn("mm\"", svg_text)
            self.assertIn("#E81C6B", svg_text)
            self.assertIn("#0077B6", svg_text)
            self.assertIn("#2D8659", svg_text)
            self.assertIn("6901234567892", svg_text)

            # PyMuPDF 校验单页与 1:1 物理毫米宽高误差 < 1.5mm
            pymupdf = import_pymupdf()
            doc = pymupdf.open(str(pdf_path))
            try:
                self.assertEqual(doc.page_count, 1)
                rect = doc[0].rect
                w_mm = rect.width * 25.4 / 72.0
                h_mm = rect.height * 25.4 / 72.0
                self.assertLess(abs(w_mm - res["sheet_mm"][0]), 1.5)
                self.assertLess(abs(h_mm - res["sheet_mm"][1]), 1.5)
            finally:
                doc.close()

    def test_07_bottle_label_dieline_svg_and_1to1_mm_pdf(self) -> None:
        """测试 7：bottle-label 刀版图 1:1 单页 PDF 物理尺寸精确、含条形码与工程声明。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "label"
            res = mockup_engine.build_packaging_dieline(
                "bottle-label",
                out_dir,
                brand="青瓷工坊",
                product_name="雪松净手露",
                barcode_data="690123456789",
                export_pdf=True,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["dieline_type"], "bottle-label")
            self.assertEqual(res["barcode_ean13"], "6901234567892")
            self.assertIn("包材厂", res["note"])
            svg_text = Path(res["svg"]).read_text(encoding="utf-8")
            for layer_id in ("layer-bleed", "layer-artwork", "layer-crease", "layer-cut", "layer-dimensions"):
                self.assertIn(f'id="{layer_id}"', svg_text)
            self.assertIn("6901234567892", svg_text)

            pymupdf = import_pymupdf()
            doc = pymupdf.open(str(res["pdf"]))
            try:
                self.assertEqual(doc.page_count, 1)
                rect = doc[0].rect
                w_mm = rect.width * 25.4 / 72.0
                h_mm = rect.height * 25.4 / 72.0
                self.assertLess(abs(w_mm - res["sheet_mm"][0]), 1.5)
                self.assertLess(abs(h_mm - res["sheet_mm"][1]), 1.5)
            finally:
                doc.close()

    def test_08_error_handling_invalid_inputs(self) -> None:
        """测试 8：非法场景名、非法刀版类型、缺失原图及非法条码制式均抛出规范异常。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_sample_artwork(root / "art.png")
            with self.assertRaises(ValueError):
                mockup_engine.render_mockup(art, "nonexistent-scene", root / "o.png")
            with self.assertRaises(FileNotFoundError):
                mockup_engine.render_mockup(root / "missing.png", "poster-frame", root / "o.png")
            with self.assertRaises(ValueError):
                mockup_engine.build_packaging_dieline("invalid-box", root / "die", export_pdf=False)
            with self.assertRaises(ValueError):
                mockup_engine.generate_barcode_svg("690123456789", symbology="qr")

    def test_09_cli_end_to_end_subcommands(self) -> None:
        """测试 9：CLI list / barcode --json / render --json / dieline --json 全部端到端 exit 0。"""
        cli = [sys.executable, str(SCRIPTS / "mockup_engine.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_sample_artwork(root / "cli_art.png")

            p_list = subprocess.run([*cli, "list", "--json"], capture_output=True, text=True, encoding="utf-8", check=False)
            self.assertEqual(p_list.returncode, 0, p_list.stderr)
            d_list = json.loads(p_list.stdout)
            self.assertEqual(len(d_list["mockup_scenes"]), 5)
            self.assertEqual(len(d_list["dieline_types"]), 5)
            self.assertEqual(len(d_list["barcode_symbologies"]), 2)

            bc_svg = root / "cli_bc.svg"
            p_bc = subprocess.run(
                [*cli, "barcode", "YF-5130", "--symbology", "code128", "--out", str(bc_svg), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_bc.returncode, 0, p_bc.stderr)
            d_bc = json.loads(p_bc.stdout)
            self.assertTrue(d_bc["ok"])
            self.assertTrue(bc_svg.is_file())

            mock_png = root / "cli_mock.png"
            p_ren = subprocess.run(
                [*cli, "render", str(art), "--scene", "phone-stand", "--out", str(mock_png), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_ren.returncode, 0, p_ren.stderr)
            d_ren = json.loads(p_ren.stdout)
            self.assertTrue(d_ren["ok"])
            self.assertTrue(mock_png.is_file())

            die_dir = root / "cli_die"
            p_die = subprocess.run(
                [*cli, "dieline", "--type", "bottle-label", "--out-dir", str(die_dir), "--no-pdf", "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_die.returncode, 0, p_die.stderr)
            d_die = json.loads(p_die.stdout)
            self.assertTrue(d_die["ok"])
            self.assertTrue(Path(d_die["svg"]).is_file())

    def test_10_brand_guide_ast_contract_and_neighbor_modules_zero_regression(self) -> None:
        """测试 10：确认 brand_guide.py AST 解耦契约与 image_to_psd 等相邻模块零回归。"""
        bg_imports = _collect_imported_modules(SCRIPTS / "brand_guide.py")
        self.assertNotIn("poster", bg_imports, "brand_guide.py 严禁导入 poster")
        self.assertNotIn("thesis_audit", bg_imports, "brand_guide.py 严禁导入 thesis_audit")

        import image_to_psd  # noqa: F401

        self.assertTrue(hasattr(image_to_psd, "main") or hasattr(image_to_psd, "convert_image_to_psd"))
        # 确认 mockup_engine 自身不引入任何禁止或无关耦合
        me_imports = _collect_imported_modules(SCRIPTS / "mockup_engine.py")
        self.assertNotIn("poster", me_imports)
        self.assertNotIn("thesis_audit", me_imports)


if __name__ == "__main__":
    unittest.main()
