"""yf-design v4.6.0 旗舰收官验收测试：零 API 五变体矢量 Logo 套件、品牌 VI 规范书与全栈 showcase。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from PIL import Image
import pymupdf

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_guide
import ui_audit
import yf_design


class V460BrandGuidelinesTests(unittest.TestCase):
    def test_hex_to_cmyk_accuracy(self) -> None:
        self.assertEqual(brand_guide.hex_to_cmyk("#FF0000"), (0, 100, 100, 0))
        self.assertEqual(brand_guide.hex_to_cmyk("#0000FF"), (100, 100, 0, 0))
        self.assertEqual(brand_guide.hex_to_cmyk("#000000"), (0, 0, 0, 100))
        self.assertEqual(brand_guide.hex_to_cmyk("#FFFFFF"), (0, 0, 0, 0))
        # warm-editorial 暖赤陶色 #B84A27 -> (0, 60, 79, 28)
        self.assertEqual(brand_guide.hex_to_cmyk("#B84A27"), (0, 60, 79, 28))

    def test_generate_logo_suite_svgs_transparent_pngs_and_og_card(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v460-suite-") as td:
            out_dir = Path(td) / "suite"
            res = brand_guide.generate_logo_suite(
                "清禾 Lab",
                out_dir,
                style="hexagon",
                palette_name="warm-editorial",
                subtitle="Editorial Design System",
                tagline="以清晰秩序构筑当代出版视觉识别",
                export_png=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(res["svgs"]), 6)
            for key in ("horizontal", "stacked", "icon", "mono_dark", "mono_light", "clearspace_grid"):
                svg_path = Path(res["svgs"][key])
                self.assertTrue(svg_path.is_file(), f"缺少 SVG: {key}")
                text = svg_path.read_text(encoding="utf-8")
                self.assertIn("<svg", text)
                self.assertIn("viewBox=", text)

            tokens_css = Path(res["tokens_css"])
            self.assertTrue(tokens_css.is_file() and "--brand-accent:" in tokens_css.read_text(encoding="utf-8"))

            # 校验 512x512 透明 RGBA 图标
            icon_512 = Path(res["pngs"]["icon_512"])
            self.assertTrue(icon_512.is_file())
            with Image.open(icon_512) as im:
                self.assertEqual(im.size, (512, 512))
                self.assertEqual(im.mode, "RGBA")
                alpha_min, _ = im.getchannel("A").getextrema()
                self.assertEqual(alpha_min, 0, "logo-icon-512.png 应包含透明像素 alpha == 0")

            # 校验 64x64 Favicon
            fav_64 = Path(res["pngs"]["favicon_64"])
            self.assertTrue(fav_64.is_file())
            with Image.open(fav_64) as im:
                self.assertEqual(im.size, (64, 64))

            # 校验 1200x630 Open Graph 卡片
            og_card = Path(res["pngs"]["og_card"])
            self.assertTrue(og_card.is_file())
            with Image.open(og_card) as im:
                self.assertEqual(im.size, (1200, 630))

    def test_build_brand_guidelines_html_and_multipage_pdf(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v460-guide-") as td:
            out_dir = Path(td) / "vi"
            res = brand_guide.build_brand_guidelines(
                "清禾出版实验室",
                out_dir,
                query="modern editorial publishing and academic design studio",
                tagline="让秩序与清晰贯穿每一次视觉交付",
                style="circle-badge",
                palette_name="celadon-craft",
                subtitle="Qinghe Publishing Studio",
                website="https://example.org/qinghe",
                contact="studio@example.org",
                export_pdf=True,
                export_png=True,
            )
            self.assertTrue(res["ok"], res)
            html_path = Path(res["html"])
            pdf_path = Path(res["pdf"])
            self.assertTrue(html_path.is_file() and html_path.stat().st_size > 10_000)
            self.assertTrue(pdf_path.is_file() and pdf_path.stat().st_size > 10_000)

            html_text = html_path.read_text(encoding="utf-8")
            for token in (
                "CMYK",
                "OKLCH",
                "WCAG",
                "禁止非等比拉伸",
                "禁止低对比度相近底色叠放",
                "禁止随意套用廉价刺眼渐变",
                "禁止文字或元素侵入 1x 安全净空",
                "双面商务名片",
                "员工 / 访客工牌",
                "官方 A4 信笺抬头",
                "16:9 汇报 PPT 封面",
                "2:1 社媒 / GitHub 开源头图",
                "App 图标与 Favicon 尺寸族",
            ):
                self.assertIn(token, html_text, f"VI HTML 缺少关键内容：{token}")

            doc = pymupdf.open(str(pdf_path))
            try:
                self.assertGreaterEqual(len(doc), 2, f"品牌 VI PDF 应至少 2 页，实际 {len(doc)} 页")
                full_text = "\n".join(page.get_text("text") for page in doc)
                self.assertIn("清禾出版实验室", full_text)
            finally:
                doc.close()

    def test_brand_guidelines_html_passes_ui_audit_render_dual_mode(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v460-audit-") as td:
            out_dir = Path(td) / "vi_audit"
            res = brand_guide.build_brand_guidelines(
                "墨研设计研究所",
                out_dir,
                query="editorial design system and visual publishing",
                style="monogram",
                palette_name="warm-editorial",
                subtitle="Moyan Research Studio",
                export_pdf=False,
                export_png=False,
            )
            self.assertTrue(res["ok"], res)
            html_path = Path(res["html"])

            static_res = ui_audit.audit_paths([html_path])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(html_path, out_dir=Path(td) / "shots", check_dark=True)
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])

    def test_brand_kit_and_yf_design_cli_passthrough(self) -> None:
        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (4, 6, 0))
        self.assertGreaterEqual(len(yf_design.ROUTES), 27)
        self.assertEqual(yf_design.ROUTES.get("brand-guide"), "brand_guide.py")

        with tempfile.TemporaryDirectory(prefix="yf-v460-cli-") as td:
            suite_dir = Path(td) / "cli_suite"
            proc_suite = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "brand_kit.py"),
                    "suite",
                    "--brand",
                    "星屿工坊",
                    "--out-dir",
                    str(suite_dir),
                    "--style",
                    "diamond",
                    "--no-png",
                    "--json",
                ],
                capture_output=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(proc_suite.returncode, 0, f"STDOUT:\n{proc_suite.stdout}\nSTDERR:\n{proc_suite.stderr}")
            suite_data = json.loads(proc_suite.stdout)
            self.assertTrue(suite_data["ok"])
            self.assertEqual(len(suite_data["svgs"]), 6)

            guide_dir = Path(td) / "cli_guide"
            proc_guide = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "yf_design.py"),
                    "brand-guide",
                    "guidelines",
                    "--brand",
                    "星屿工坊",
                    "--out-dir",
                    str(guide_dir),
                    "--no-pdf",
                    "--no-png",
                    "--json",
                ],
                capture_output=True,
                encoding="utf-8",
                timeout=30,
            )
            self.assertEqual(proc_guide.returncode, 0, f"STDOUT:\n{proc_guide.stdout}\nSTDERR:\n{proc_guide.stderr}")
            guide_data = json.loads(proc_guide.stdout)
            self.assertTrue(guide_data["ok"])
            self.assertTrue(Path(guide_data["html"]).is_file())

    def test_flagship_showcase_includes_v450_ga_and_v460_brand_guide(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v460-showcase-") as td:
            res = yf_design.run_showcase(Path(td) / "flagship", skip_latex_compile=True)
            self.assertTrue(res["ok"], res)
            artifacts = res["artifacts"]

            # 校验 v4.5.0 图形摘要与 v4.6.0 品牌 VI 新增键
            for key in (
                "graphical_abstract_png",
                "graphical_abstract_pdf",
                "brand_guidelines_html",
                "brand_guidelines_pdf",
            ):
                self.assertIn(key, artifacts, f"artifacts 缺少新增键 {key}")
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"缺失或空产物 {key}: {p}")

            self.assertIn("brand_logo_suite", artifacts)
            self.assertEqual(len(artifacts["brand_logo_suite"]["svgs"]), 6)

            # 校验既有全部 v4.0–v4.2 历史键 100% 保留
            for legacy_key in (
                "docx",
                "pdf",
                "latex_tex",
                "xlsx",
                "booktabs_tex",
                "brand_svg",
                "qr_svg",
                "poster_html",
                "poster_png",
                "composite_png",
                "composite_pdf",
                "poster_studio_html",
                "paper_audit_html",
                "paper_audit_json",
            ):
                self.assertIn(legacy_key, artifacts, f"artifacts 缺少历史键 {legacy_key}")
                self.assertTrue(Path(artifacts[legacy_key]).is_file())

            # 确认 review.html 已收录新增产物
            review_text = Path(res["review_html"]).read_text(encoding="utf-8")
            self.assertIn("brand-guidelines.html", review_text)
            self.assertIn("graphical_abstract_elsevier.png", review_text)

    def test_long_brand_name_dynamic_horizontal_viewbox(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v460-long-") as td:
            res = brand_guide.generate_logo_suite(
                "清禾数字视觉与学术出版协同创新研究院",
                Path(td) / "long_cn",
                style="minimal-grid",
                palette_name="cobalt-press",
                export_png=False,
            )
            horiz_svg = Path(res["svgs"]["horizontal"]).read_text(encoding="utf-8")
            m = re.search(r'viewBox="0 0 (\d+) 120"', horiz_svg)
            self.assertIsNotNone(m, horiz_svg[:240])
            assert m is not None
            width = int(m.group(1))
            self.assertGreater(width, 420, f"16+ 字符长品牌名横标宽度应大于 420，实际 {width}")

    def test_v460_visual_regression_guards(self) -> None:
        # 1. 校验 17 字标语均衡断行（彻底消灭 15+2 寡行）
        lines = brand_guide._split_balanced_tagline("让科研出版与视觉秩序以同一套美学内核呼吸")
        self.assertEqual(lines, ("让科研出版与视觉秩序", "以同一套美学内核呼吸"))

        with tempfile.TemporaryDirectory(prefix="yf-v460-reg-") as td:
            out_dir = Path(td) / "vi_reg"
            res = brand_guide.build_brand_guidelines(
                "青瓷智造",
                out_dir,
                query="celadon craft visual identity system",
                tagline="让科研出版与视觉秩序以同一套美学内核呼吸",
                style="hexagon",
                palette_name="celadon-craft",
                subtitle="CELADON LAB",
                website="https://github.com/huaian1124/yf-design",
                contact="studio@celadon.lab",
                export_pdf=False,
                export_png=True,
            )
            self.assertTrue(res["ok"], res)

            # 2. 校验 logo-horizontal@2x.png 非透明像素左右留白均衡（右边距占比 < 20%）
            horiz_png = Path(res["logo_suite"]["pngs"]["horizontal_2x"])
            self.assertTrue(horiz_png.is_file())
            with Image.open(horiz_png) as im:
                rgba = im.convert("RGBA")
                bbox = rgba.getchannel("A").getbbox()
                self.assertIsNotNone(bbox)
                assert bbox is not None
                left_px, _, right_px, _ = bbox
                right_margin_ratio = (rgba.width - right_px) / float(rgba.width)
                self.assertLess(
                    right_margin_ratio,
                    0.20,
                    f"横版主标右侧留白过大：{right_margin_ratio:.3f} (width={rgba.width}, bbox={bbox})",
                )
                self.assertGreaterEqual(left_px, 4, f"横版主标左侧紧贴裁切：bbox={bbox}")

            # 3. 校验 brand-guidelines.html 关键防回归结构与双模式 0 Error / 0 Warning
            html_path = Path(res["html"])
            html_text = html_path.read_text(encoding="utf-8")
            print_idx = html_text.find("@media print")
            self.assertNotEqual(print_idx, -1)
            print_css = html_text[print_idx : print_idx + 1200]
            self.assertIn(".scale-cell", print_css)
            self.assertIn(".scale-strip", print_css)
            self.assertIn(".scale-block", print_css)
            self.assertIn("break-inside: avoid", print_css)
            self.assertIn("<clipPath", html_text)
            self.assertIn("github.com/huaian1124/yf-design", html_text)
            self.assertNotIn("github.com/huaian112<", html_text)
            self.assertNotIn('github.com/huaian112"', html_text)
            self.assertIn('data-label="无障碍判定"', html_text)
            self.assertNotIn('data-label="WCAG 判定"', html_text)

            static_res = ui_audit.audit_paths([html_path])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(html_path, out_dir=Path(td) / "shots", check_dark=True)
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])


if __name__ == "__main__":
    unittest.main()
