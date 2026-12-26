"""yf-design v5.7.0 M1 验收测试：12 套品牌徽标（含 8 套工作室级徽标）、全端图标包与商务 VI 物料包。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import docx
from PIL import Image
import pymupdf

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_guide  # noqa: E402
import brand_kit  # noqa: E402
import ui_audit  # noqa: E402


def _collect_imported_modules(py_path: Path) -> set[str]:
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


class V570BrandCollateralTests(unittest.TestCase):
    def test_01_all_12_styles_and_8_studio_emblems_svg_and_mono_modes(self) -> None:
        """1. 验证 8 套工作室级徽标与全部 12 套风格均支持 icon_only / 横版 SVG 与深浅单色模式。"""
        self.assertEqual(len(brand_kit.STUDIO_EMBLEM_STYLES), 8)
        self.assertEqual(len(brand_kit.SVG_STYLES), 12)
        for st in brand_kit.STUDIO_EMBLEM_STYLES:
            self.assertIn(st, brand_kit.SVG_STYLES)

        with tempfile.TemporaryDirectory(prefix="yf-v570-styles-") as td:
            root = Path(td)
            for st in brand_kit.SVG_STYLES:
                icon_svg = root / f"{st}_icon.svg"
                horiz_svg = root / f"{st}_horiz.svg"

                res_icon = brand_kit.generate_brand_svg(
                    "青瓷工坊",
                    icon_svg,
                    style=st,
                    palette_name="celadon-craft",
                    icon_only=True,
                )
                self.assertTrue(res_icon["ok"], st)
                self.assertEqual(res_icon["is_studio_emblem"], st in brand_kit.STUDIO_EMBLEM_STYLES)
                txt_icon = icon_svg.read_text(encoding="utf-8")
                self.assertIn("<svg", txt_icon)
                self.assertIn('viewBox="0 0 120 120"', txt_icon)

                res_horiz = brand_kit.generate_brand_svg(
                    "Qingci Studio",
                    horiz_svg,
                    style=st,
                    palette_name="warm-editorial",
                    icon_only=False,
                    subtitle="Design System",
                )
                self.assertTrue(res_horiz["ok"], st)
                txt_horiz = horiz_svg.read_text(encoding="utf-8")
                self.assertIn("<svg", txt_horiz)
                self.assertIn('viewBox="0 0 420 120"', txt_horiz)

                # 验证 brand_guide._build_mark_inner 在全彩 / dark / light 单色模式下均正常输出
                for mode in (None, "dark", "light"):
                    prim = brand_guide._build_mark_inner(
                        st,
                        "青",
                        badge_fill="#1F5E51",
                        badge_ring="#DCEBE6",
                        on_accent="#FAF8F4",
                        accent="#1F5E51",
                        accent_dark="#133D34",
                        accent_soft="#DCEBE6",
                        border="#B8C7C1",
                        ink="#18221D",
                        mono_fg="#133D34",
                        mono_mode=mode,
                    )
                    self.assertTrue(prim.strip(), f"{st} mode={mode} 返回空原语")
                    self.assertIn("<", prim)

    def test_02_export_icon_pack_all_targets_and_multiframe_ico(self) -> None:
        """2. 验证 export_icon_pack 生成 SVG、透明 512/192/32、不透明 maskable/apple、多尺寸 ICO 与合法 webmanifest。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-icons-") as td:
            out_dir = Path(td) / "icons"
            res = brand_kit.export_icon_pack(
                "清禾数字工坊",
                out_dir,
                style="golden-spiral",
                palette_name="warm-editorial",
                short_name="清禾工坊",
            )
            self.assertTrue(res["ok"], res)
            files = res["files"]
            for key in (
                "icon_svg",
                "icon_512",
                "icon_512_maskable",
                "icon_192",
                "apple_touch_icon",
                "favicon_32",
                "favicon_ico",
                "manifest",
            ):
                p = Path(files[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"缺少产物 {key}: {p}")

            self.assertIn("<svg", Path(files["icon_svg"]).read_text(encoding="utf-8"))

            with Image.open(files["icon_512"]) as im:
                self.assertEqual(im.size, (512, 512))
                self.assertEqual(im.mode, "RGBA")
                self.assertEqual(im.getchannel("A").getextrema()[0], 0)

            with Image.open(files["icon_512_maskable"]) as im:
                self.assertEqual(im.size, (512, 512))
                self.assertEqual(im.mode, "RGB")

            with Image.open(files["apple_touch_icon"]) as im:
                self.assertEqual(im.size, (180, 180))
                self.assertEqual(im.mode, "RGB")

            with Image.open(files["icon_192"]) as im:
                self.assertEqual(im.size, (192, 192))
                self.assertEqual(im.mode, "RGBA")

            with Image.open(files["favicon_32"]) as im:
                self.assertEqual(im.size, (32, 32))
                self.assertEqual(im.mode, "RGBA")

            with Image.open(files["favicon_ico"]) as ico:
                sizes = set(ico.info.get("sizes") or [ico.size])
                self.assertGreaterEqual(len(sizes), 4, f"ICO 应含多尺寸帧，实际：{sizes}")
                self.assertIn((16, 16), sizes)
                self.assertIn((32, 32), sizes)

            manifest = json.loads(Path(files["manifest"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["name"], "清禾数字工坊")
            self.assertEqual(manifest["short_name"], "清禾工坊")
            self.assertEqual(manifest["display"], "standalone")
            purposes = {entry.get("purpose") for entry in manifest["icons"]}
            self.assertIn("maskable", purposes)

    def test_03_build_brand_collateral_e2e_cards_prepress_letterhead_banner(self) -> None:
        """3. 端到端验证商务 VI 物料包：双面名片、3mm 出血印前包、A4 信纸 DOCX/PDF、2:1 社媒头图与 manifest。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-col-") as td:
            out_dir = Path(td) / "collateral"
            res = brand_guide.build_brand_collateral(
                "砚青出版设计",
                out_dir,
                style="interlock-knot",
                palette_name="celadon-craft",
                subtitle="Yanqing Editorial Studio",
                tagline="以精密几何与出版秩序重塑品牌识别",
                person_name="林知行",
                person_title="设计总监 · Design Director",
                phone="+86 21 6800 2026",
                email="studio@example.org",
                website="https://example.org/yanqing",
                address="上海市徐汇区淮海中路 1024 号 12F",
                bleed_mm=3.0,
                crop_marks=True,
                include_icons=True,
                export_docx=True,
                export_pdf=True,
            )
            self.assertTrue(res["ok"], res)

            bc = res["business_card"]
            with Image.open(bc["front_png"]) as im:
                self.assertEqual(im.size, (1063, 638))
            with Image.open(bc["back_png"]) as im:
                self.assertEqual(im.size, (1063, 638))

            # 3mm 出血 (35px) + 6mm 裁切白边 (71px) -> 每边扩 106px -> 1275×850
            expected_prepress_w = 1063 + 2 * (bc["bleed_px"] + bc["slug_px"])
            expected_prepress_h = 638 + 2 * (bc["bleed_px"] + bc["slug_px"])
            self.assertGreater(expected_prepress_w, 1063)
            self.assertGreater(expected_prepress_h, 638)
            for key in ("front_prepress_png", "back_prepress_png"):
                with Image.open(bc[key]) as im:
                    self.assertEqual(im.size, (expected_prepress_w, expected_prepress_h))

            # 印前 PDF 精准 2 页且物理尺寸包含出血与裁切白边（> 90×54mm）
            with pymupdf.open(bc["prepress_pdf"]) as pdf_doc:
                self.assertEqual(len(pdf_doc), 2)
                rect = pdf_doc[0].rect
                self.assertGreater(rect.width, 90.0 * 72.0 / 25.4 + 10.0)
                self.assertGreater(rect.height, 54.0 * 72.0 / 25.4 + 10.0)

            # A4 信纸 DOCX 含品牌名与页眉嵌入 Logo 图
            lh = res["letterhead"]
            docx_path = Path(lh["docx"])
            self.assertTrue(docx_path.is_file())
            d = docx.Document(str(docx_path))
            all_text = "\n".join(p.text for p in d.paragraphs)
            self.assertIn("砚青出版设计", all_text)
            header_xml = d.sections[0].header._element.xml
            self.assertIn("blip", header_xml, "letterhead.docx 页眉应包含嵌入品牌 Logo 图片")

            # A4 信纸 PDF 精准 1 页 A4
            pdf_path = Path(lh["pdf"])
            self.assertTrue(pdf_path.is_file())
            with pymupdf.open(str(pdf_path)) as lh_pdf:
                self.assertEqual(len(lh_pdf), 1, f"letterhead.pdf 应严格为 1 页，实际 {len(lh_pdf)} 页")
                self.assertAlmostEqual(lh_pdf[0].rect.width, 595.28, delta=4.0)
                self.assertAlmostEqual(lh_pdf[0].rect.height, 841.89, delta=4.0)

            # 2:1 社媒头图精准 1280×640
            banner_path = Path(res["social_banner"]["png"])
            with Image.open(banner_path) as im:
                self.assertEqual(im.size, (1280, 640))

            # 图标包与 manifest 落盘可读
            self.assertIsNotNone(res["icon_pack"])
            self.assertTrue(Path(res["icon_pack"]["files"]["favicon_ico"]).is_file())
            manifest_path = Path(res["manifest"])
            self.assertTrue(manifest_path.is_file())
            manifest_disk = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest_disk["brand"], "砚青出版设计")

    def test_04_email_signature_passes_ui_audit_static_and_rendered_dark_mode(self) -> None:
        """4. 验证 email_signature.html 通过静态 ui_audit 与真浏览器双模式渲染审计（0 Error / 0 Warning）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-sig-") as td:
            out_dir = Path(td) / "sig_col"
            res = brand_guide.build_brand_collateral(
                "清禾设计研究所",
                out_dir,
                style="architect-arch",
                palette_name="warm-editorial",
                include_icons=False,
                export_docx=False,
                export_pdf=False,
            )
            sig_path = Path(res["email_signature"]["html"])
            self.assertTrue(sig_path.is_file())

            static_res = ui_audit.audit_paths([sig_path])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(sig_path, out_dir=Path(td) / "shots", check_dark=True)
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])

    def test_05_brand_guide_ast_decoupled_from_poster_and_thesis_audit(self) -> None:
        """5. AST 校验 brand_guide.py 绝对不导入 poster 与 thesis_audit（含函数内延迟导入）。"""
        imports = _collect_imported_modules(SCRIPTS / "brand_guide.py")
        self.assertNotIn("poster", imports, "brand_guide.py 严禁导入 poster")
        self.assertNotIn("thesis_audit", imports, "brand_guide.py 严禁导入 thesis_audit")

    def test_06_brand_kit_icon_pack_cli_returns_json(self) -> None:
        """6. 验证 brand_kit.py icon-pack CLI 子命令正常执行并返回合法 JSON。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-cli-icon-") as td:
            out_dir = Path(td) / "cli_icons"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "brand_kit.py"),
                    "icon-pack",
                    "--brand",
                    "星轨实验室",
                    "--out-dir",
                    str(out_dir),
                    "--style",
                    "orbital-ring",
                    "--palette",
                    "cobalt-press",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["style"], "orbital-ring")
            self.assertTrue(Path(data["files"]["favicon_ico"]).is_file())

    def test_07_brand_guide_collateral_cli_returns_json(self) -> None:
        """7. 验证 brand_guide.py collateral CLI 子命令正常执行并返回合法 JSON。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-cli-col-") as td:
            out_dir = Path(td) / "cli_col"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "brand_guide.py"),
                    "collateral",
                    "--brand",
                    "素印工坊",
                    "--out-dir",
                    str(out_dir),
                    "--style",
                    "seal-stamp",
                    "--palette",
                    "warm-editorial",
                    "--no-icons",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=90,
            )
            self.assertEqual(proc.returncode, 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["style"], "seal-stamp")
            self.assertTrue(Path(data["business_card"]["prepress_pdf"]).is_file())
            self.assertTrue(Path(data["email_signature"]["html"]).is_file())

    def test_08_new_studio_styles_work_with_generate_logo_suite(self) -> None:
        """8. 验证新增工作室徽标风格（golden-spiral / seal-stamp / prism-fold / bauhaus-grid）在 generate_logo_suite 中均生成 6 份合法 SVG。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-suite-") as td:
            for st in ("golden-spiral", "seal-stamp", "prism-fold", "bauhaus-grid"):
                inset = brand_guide._mark_left_inset(st)
                self.assertGreaterEqual(inset, 10)
                self.assertLessEqual(inset, 16)
                res = brand_guide.generate_logo_suite(
                    "山海造物",
                    Path(td) / st,
                    style=st,
                    palette_name="celadon-craft",
                    subtitle="Shanhai Craft",
                    export_png=False,
                )
                self.assertTrue(res["ok"], st)
                self.assertEqual(len(res["svgs"]), 6)
                for k, p in res["svgs"].items():
                    text = Path(p).read_text(encoding="utf-8")
                    self.assertIn("<svg", text, f"{st}/{k} 缺少 <svg")
                    self.assertIn("viewBox=", text, f"{st}/{k} 缺少 viewBox")


if __name__ == "__main__":
    unittest.main()
