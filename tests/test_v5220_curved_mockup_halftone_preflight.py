"""yf-design v5.22.0 验收测试：曲面/褶皱物理样机、CMYK/Risograph 挂网半调与商业印刷 PDF 6 项工业 Preflight 体检。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf
import mockup_engine
import poster
import ui_audit


def _make_stripe_artwork(path: Path, size: tuple[int, int] = (720, 720)) -> Path:
    """生成带高对比度居中水平黑带的测试画稿，便于验证柱面垂直下弯与褶皱位移。"""
    w, h = size
    im = Image.new("RGB", (w, h), (246, 242, 234))
    draw = ImageDraw.Draw(im)
    # 顶部暖色块
    draw.rectangle([40, 40, w - 40, int(h * 0.28)], fill=(184, 74, 39))
    # 居中锐利水平黑带（用于检测圆柱面 arc_drop * cos(theta) 弯曲）
    band_y0 = int(h * 0.46)
    band_y1 = int(h * 0.54)
    draw.rectangle([0, band_y0, w, band_y1], fill=(18, 22, 24))
    # 底部青绿色块与圆形徽记
    draw.rectangle([80, int(h * 0.68), w - 80, int(h * 0.88)], fill=(27, 77, 92))
    draw.ellipse([w // 2 - 70, int(h * 0.71), w // 2 + 70, int(h * 0.85)], fill=(246, 242, 234))
    im.save(path, format="PNG")
    return path


def _make_test_pdf(
    pdf_path: Path,
    *,
    width_mm: float = 100.0,
    height_mm: float = 140.0,
    bleed_mm: float = 3.0,
    img_px: tuple[int, int] = (1260, 1730),
    fill_rgb: tuple[int, int, int] = (232, 220, 200),
) -> Path:
    """用 PyMuPDF 构造可控物理尺寸、出血盒、图像分辨率与墨量的单页印刷测试 PDF。"""
    pymupdf = import_pymupdf()
    mm_to_pt = 72.0 / 25.4
    media_w = (width_mm + 2.0 * bleed_mm) * mm_to_pt
    media_h = (height_mm + 2.0 * bleed_mm) * mm_to_pt
    bleed_pt = bleed_mm * mm_to_pt

    im = Image.new("RGB", img_px, fill_rgb)
    draw = ImageDraw.Draw(im)
    accent = (42, 92, 82) if sum(fill_rgb) > 120 else (0, 0, 0)
    draw.rectangle(
        [img_px[0] // 6, img_px[1] // 6, img_px[0] * 5 // 6, img_px[1] * 5 // 6],
        fill=accent,
    )
    img_path = pdf_path.with_suffix(".src.png")
    im.save(img_path, format="PNG")

    doc = pymupdf.open()
    try:
        page = doc.new_page(width=media_w, height=media_h)
        if bleed_mm > 0:
            trim_rect = pymupdf.Rect(bleed_pt, bleed_pt, media_w - bleed_pt, media_h - bleed_pt)
            page.set_trimbox(trim_rect)
            page.set_bleedbox(pymupdf.Rect(0, 0, media_w, media_h))
        page.insert_image(pymupdf.Rect(0, 0, media_w, media_h), filename=str(img_path))
        doc.save(str(pdf_path))
    finally:
        doc.close()
    return pdf_path


class V5220CurvedMockupHalftonePreflightTests(unittest.TestCase):
    def test_01_bottle_cylinder_curved_geometry_and_pixels(self) -> None:
        """测试 1：bottle-cylinder 圆柱贴标 1600x1200 输出、cylindrical 类型与真实下弯几何校验。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_stripe_artwork(root / "label.png")
            out_png = root / "bottle.png"
            res = mockup_engine.render_mockup(art, "bottle-cylinder", out_png, palette_name="warm-editorial")
            self.assertTrue(res["ok"])
            self.assertEqual(res["scene"], "bottle-cylinder")
            self.assertEqual(res["size"], [1600, 1200])
            self.assertEqual(res["mapping_type"], "cylindrical")
            self.assertEqual(len(res["quad"]), 4)
            self.assertTrue(out_png.is_file())

            arr = np.asarray(Image.open(out_png).convert("RGB"), dtype=np.float32)
            self.assertGreater(float(arr.std()), 18.0)

            # 检测居中水平黑带在柱面中心 (x=800) 的 y 质心应明显低于左右边缘 (x=665 / x=935)，证明 arc_drop * cos(theta) 生效
            gray = arr.mean(axis=2)
            y_slice = slice(650, 770)
            def _band_cy(x_col: int) -> float:
                col = gray[y_slice, x_col]
                idx = np.where(col <= float(col.min()) + 28.0)[0]
                return 650.0 + float(idx.mean())
            y_center = _band_cy(800)
            y_left = _band_cy(665)
            y_right = _band_cy(935)
            self.assertGreater(y_center - y_left, 5.0, f"柱面中心黑带未明显下弯：center={y_center:.1f}, left={y_left:.1f}")
            self.assertGreater(y_center - y_right, 5.0, f"柱面中心黑带未明显下弯：center={y_center:.1f}, right={y_right:.1f}")

    def test_02_apparel_hoodie_displacement_and_multiply_fabric(self) -> None:
        """测试 2：apparel-hoodie 褶皱置换样机 1600x1200 输出、displacement 类型与 Multiply 无白块贴纸感。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # 纯白底 + 居中色块画稿，用于检验 Multiply 正片叠底是否透出棉布肌理与褶皱暗谷
            art_path = root / "white_bg_art.png"
            im = Image.new("RGB", (600, 600), (255, 255, 255))
            draw = ImageDraw.Draw(im)
            draw.rectangle([140, 240, 460, 360], fill=(24, 34, 29))
            im.save(art_path, format="PNG")

            out_png = root / "hoodie.png"
            res = mockup_engine.render_mockup(art_path, "apparel-hoodie", out_png, palette_name="warm-editorial")
            self.assertTrue(res["ok"])
            self.assertEqual(res["scene"], "apparel-hoodie")
            self.assertEqual(res["size"], [1600, 1200])
            self.assertEqual(res["mapping_type"], "displacement")
            self.assertTrue(out_png.is_file())

            arr = np.asarray(Image.open(out_png).convert("RGB"), dtype=np.float32)
            # 印花顶部留白区 (y=420..480, x=680..920) 经过 Multiply 后绝不能出现 255 死白贴纸块
            white_zone = arr[420:480, 680:920]
            self.assertLess(float(white_zone.mean()), 240.0, "胸前留白区过亮，疑似未执行 Multiply 融合")
            self.assertGreater(float(white_zone.std()), 2.0, "胸前留白区缺乏褶皱与棉布肌理起伏")

    def test_03_mockup_scenes_seven_complete_and_cli(self) -> None:
        """测试 3：MOCKUP_SCENES 扩至 7 套且 CLI list / render 完整透传 bottle-cylinder 与 apparel-hoodie。"""
        self.assertEqual(len(mockup_engine.MOCKUP_SCENES), 7)
        self.assertIn("bottle-cylinder", mockup_engine.MOCKUP_SCENES)
        self.assertIn("apparel-hoodie", mockup_engine.MOCKUP_SCENES)

        cli = [sys.executable, str(SCRIPTS / "mockup_engine.py")]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_stripe_artwork(root / "cli_art.png")

            p_list = subprocess.run([*cli, "list", "--json"], capture_output=True, text=True, encoding="utf-8", check=False)
            self.assertEqual(p_list.returncode, 0, p_list.stderr)
            d_list = json.loads(p_list.stdout)
            self.assertEqual(len(d_list["mockup_scenes"]), 7)
            self.assertIn("bottle-cylinder", d_list["mockup_scenes"])
            self.assertIn("apparel-hoodie", d_list["mockup_scenes"])

            for sc, exp_map in (("bottle-cylinder", "cylindrical"), ("apparel-hoodie", "displacement")):
                out_p = root / f"{sc}.png"
                p_ren = subprocess.run(
                    [*cli, "render", str(art), "--scene", sc, "--out", str(out_p), "--json"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                )
                self.assertEqual(p_ren.returncode, 0, p_ren.stderr)
                payload = json.loads(p_ren.stdout)
                self.assertTrue(payload["ok"])
                self.assertEqual(payload["scene"], sc)
                self.assertEqual(payload["mapping_type"], exp_map)
                self.assertTrue(out_p.is_file())

    def test_04_halftone_cmyk_rosette_angles_and_zoom_inset(self) -> None:
        """测试 4：halftone cmyk-rosette 经典挂网角 15/75/0/45、诚实声明与 400% zoom_inset 放大镜差异。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_stripe_artwork(root / "src.png", size=(420, 420))
            out_plain = root / "rosette_plain.png"
            out_zoom = root / "rosette_zoom.png"

            res1 = poster.render_halftone_effect(art, out_plain, mode="cmyk-rosette", lpi=10.0, zoom_inset=False)
            res2 = poster.render_halftone_effect(art, out_zoom, mode="cmyk-rosette", lpi=10.0, zoom_inset=True)

            self.assertTrue(res1["ok"] and res2["ok"])
            self.assertEqual(res2["angles"], {"C": 15.0, "M": 75.0, "Y": 0.0, "K": 45.0})
            self.assertTrue(res2["zoom_inset"])
            self.assertIn("RIP", res2["note"])
            self.assertTrue(out_plain.is_file() and out_zoom.is_file())

            a1 = np.asarray(Image.open(out_plain).convert("RGB"), dtype=np.float32)
            a2 = np.asarray(Image.open(out_zoom).convert("RGB"), dtype=np.float32)
            # 右下角区域应因叠加 400% 放大镜插图产生显著像素差异
            diff_br = float(np.abs(a1[240:, 240:] - a2[240:, 240:]).mean())
            self.assertGreater(diff_br, 8.0)

    def test_05_halftone_risograph_two_and_three_inks_and_cli(self) -> None:
        """测试 5：halftone risograph 2/3 专色错位套印与 poster.py halftone CLI 端到端。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            art = _make_stripe_artwork(root / "src.png", size=(360, 360))
            out_zero = root / "riso_0.png"
            out_mis = root / "riso_mis.png"
            out_3 = root / "riso_3.png"

            r0 = poster.render_halftone_effect(art, out_zero, mode="risograph", misregister_px=0.0)
            r1 = poster.render_halftone_effect(art, out_mis, mode="risograph", misregister_px=4.0)
            r3 = poster.render_halftone_effect(
                art,
                out_3,
                mode="risograph",
                ink_colors=["#1B4D5C", "#D64933", "#C89B2B"],
                misregister_px=2.5,
            )

            self.assertEqual(r0["ink_colors"], ["#1B4D5C", "#D64933"])
            self.assertEqual(len(r3["ink_colors"]), 3)
            self.assertEqual(r3["angles"], {"ink_1": 15.0, "ink_2": 75.0, "ink_3": 45.0})

            a0 = np.asarray(Image.open(out_zero).convert("RGB"), dtype=np.float32)
            a1 = np.asarray(Image.open(out_mis).convert("RGB"), dtype=np.float32)
            self.assertGreater(float(np.abs(a0 - a1).mean()), 1.5, "错位套印未产生可见像素偏移")

            cli_out = root / "riso_cli.png"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "poster.py"),
                    "halftone",
                    str(art),
                    "--out",
                    str(cli_out),
                    "--mode",
                    "risograph",
                    "--ink-colors",
                    "#1B4D5C,#D64933",
                    "--misregister-px",
                    "2.5",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            d_cli = json.loads(proc.stdout)
            self.assertTrue(d_cli["ok"])
            self.assertEqual(d_cli["mode"], "risograph")
            self.assertTrue(cli_out.is_file())

    def test_06_preflight_pdf_healthy_high_res_pass(self) -> None:
        """测试 6：高分辨率（≥300 DPI）、3mm 标准出血与安全墨量的健康印刷 PDF 体检返回 PASS。"""
        with tempfile.TemporaryDirectory() as td:
            pdf_path = _make_test_pdf(
                Path(td) / "healthy.pdf",
                width_mm=100.0,
                height_mm=140.0,
                bleed_mm=3.0,
                img_px=(1300, 1780),
                fill_rgb=(236, 228, 214),
            )
            res = poster.preflight_print_pdf(pdf_path, min_dpi=300.0, expected_bleed_mm=3.0, max_tac_pct=300.0)
            self.assertTrue(res["ok"])
            self.assertEqual(res["summary"]["status"], "PASS", res["issues"])
            self.assertEqual(len(res["summary"]["cards"]), 6)
            self.assertEqual(res["issues"], [])
            self.assertGreaterEqual(res["images"]["min_effective_dpi"], 300.0)

    def test_07_preflight_pdf_low_72dpi_triggers_error(self) -> None:
        """测试 7：72 DPI 低清位图嵌入 PDF 触发 images 类别 error 阻断并返回 FAIL。"""
        with tempfile.TemporaryDirectory() as td:
            pdf_path = _make_test_pdf(
                Path(td) / "low_dpi.pdf",
                width_mm=200.0,
                height_mm=280.0,
                bleed_mm=3.0,
                img_px=(580, 810),  # ~72 DPI on 206x286mm
                fill_rgb=(236, 228, 214),
            )
            res = poster.preflight_print_pdf(pdf_path, min_dpi=300.0, expected_bleed_mm=3.0, check_tac=False)
            self.assertEqual(res["summary"]["status"], "FAIL")
            img_errors = [i for i in res["issues"] if i["category"] == "images" and i["severity"] == "error"]
            self.assertGreaterEqual(len(img_errors), 1)
            self.assertLess(res["images"]["min_effective_dpi"], 150.0)

    def test_08_preflight_pdf_high_tac_triggers_error(self) -> None:
        """测试 8：大面积纯黑超墨 PDF 触发 tac 类别 error 拦截。"""
        with tempfile.TemporaryDirectory() as td:
            pdf_path = _make_test_pdf(
                Path(td) / "heavy_ink.pdf",
                width_mm=100.0,
                height_mm=140.0,
                bleed_mm=3.0,
                img_px=(1300, 1780),
                fill_rgb=(0, 0, 0),
            )
            res = poster.preflight_print_pdf(pdf_path, max_tac_pct=280.0, check_tac=True)
            self.assertEqual(res["summary"]["status"], "FAIL")
            tac_errors = [i for i in res["issues"] if i["category"] == "tac" and i["severity"] == "error"]
            self.assertGreaterEqual(len(tac_errors), 1)
            self.assertIn(1, res["tac"]["over_limit_pages"])

    def test_09_preflight_html_report_passes_ui_audit_zero_errors(self) -> None:
        """测试 9：离线 HTML 印前体检单含 6 项 KPI 卡片与缩略预览，且自身通过 ui_audit.audit_file 0 Error。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pdf_path = _make_test_pdf(
                root / "audit_src.pdf",
                width_mm=100.0,
                height_mm=140.0,
                bleed_mm=3.0,
                img_px=(1300, 1780),
            )
            out_html = root / "preflight_report.html"
            out_json = root / "preflight_report.json"
            res = poster.preflight_print_pdf(pdf_path, out_html=out_html, out_json=out_json)
            self.assertTrue(out_html.is_file())
            self.assertTrue(out_json.is_file())
            self.assertEqual(res["out_html"], str(out_html.resolve()))

            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("商业印刷 PDF 印前体检单", html_text)
            self.assertIn("data:image/png;base64,", html_text)

            findings = ui_audit.audit_file(out_html)
            errors = [f for f in findings if f.get("severity") == "error"]
            self.assertEqual(errors, [], f"HTML 体检单未通过 ui_audit 0 Error：{errors}")

    def test_10_poster_preflight_pdf_cli_end_to_end(self) -> None:
        """测试 10：poster.py preflight-pdf CLI 端到端导出 HTML/JSON 并输出规范 JSON。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            pdf_path = _make_test_pdf(root / "cli_print.pdf", bleed_mm=3.0, img_px=(1300, 1780))
            out_html = root / "cli_preflight.html"
            out_json = root / "cli_preflight.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "poster.py"),
                    "preflight-pdf",
                    str(pdf_path),
                    "--out-html",
                    str(out_html),
                    "--out-json",
                    str(out_json),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["summary"]["status"], "PASS")
            self.assertTrue(out_html.is_file())
            self.assertTrue(out_json.is_file())


if __name__ == "__main__":
    unittest.main()
