"""yf-design v5.28.0 模块三验收测试：企业多媒介品牌合规巡检 + 徽标 6 维极限可读性压力测试卡 + Argos 级视觉回归遮罩与指纹静默。"""
from __future__ import annotations

import ast
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import docx
import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf  # noqa: E402
import brand_guide  # noqa: E402
import palette  # noqa: E402
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


def _make_base_image(size: tuple[int, int] = (400, 300), bg: tuple[int, int, int] = (242, 239, 234)) -> Image.Image:
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    # 稳定的主体排版条与居中卡片
    draw.rectangle([24, 24, 220, 56], fill=(42, 74, 68))
    draw.rectangle([24, 80, 376, 170], fill=(255, 255, 255), outline=(180, 175, 168), width=2)
    return img


class V5280ComplianceStressTestVdiffMaskTests(unittest.TestCase):
    def test_01_brand_compliance_detects_leaks_and_scores(self) -> None:
        """1. 构造含 Tailwind 默认蓝 #3B82F6、野色、SVG <script>、TODO 占位符、禁用字体及低分 PNG 的目录，验证准确扣分与定位。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-comp-dirty-") as td:
            root = Path(td)
            src = root / "dirty_deliverables"
            src.mkdir()

            (src / "landing.html").write_text(
                "<!DOCTYPE html><html lang='zh-CN'><head><style>"
                "body{color:#3B82F6;background:#FF00AA;font-family:'Comic Sans MS',sans-serif;}"
                "</style></head><body><h1>TODO 待补充正式标题</h1></body></html>",
                encoding="utf-8",
            )
            (src / "unsafe_logo.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120" onload="alert(1)">'
                '<script>console.log("xss")</script>'
                '<circle cx="60" cy="60" r="40" fill="#10B981"/></svg>',
                encoding="utf-8",
            )
            # 非图标低分辨率位图（120×120 < 300px）
            Image.new("RGB", (120, 120), (50, 90, 80)).save(src / "hero_banner.png", format="PNG")

            out_dir = root / "report_out"
            res = brand_guide.audit_brand_compliance(
                src,
                palette_name="celadon-craft",
                brand_name="青瓷工坊",
                out_dir=out_dir,
            )
            self.assertTrue(res["ok"])
            self.assertFalse(res["passed"])
            self.assertLess(res["score"], 70)
            self.assertIn(res["grade"], ("C", "D"))
            self.assertGreaterEqual(res["p0_count"], 3)
            self.assertGreaterEqual(res["p1_count"], 2)

            rules_found = {f["rule"] for f in res["findings"]}
            self.assertIn("tailwind-hex-leak", rules_found)
            self.assertIn("wild-color-delta-e", rules_found)
            self.assertIn("svg-security-risk", rules_found)
            self.assertIn("placeholder-leak", rules_found)
            self.assertIn("low-resolution-image", rules_found)
            self.assertIn("banned-default-font", rules_found)

            # 含表格明细的报告也必须通过 320px 零溢出与浅/深双模式审计
            html_path = Path(res["report_html"])
            self.assertTrue(html_path.is_file())
            self.assertTrue(Path(res["report_json"]).is_file())
            static_res = ui_audit.audit_paths([html_path])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])
            ren_res = ui_audit.audit_rendered_html(html_path, check_dark=True)
            self.assertTrue(ren_res["ok"], ren_res)
            self.assertEqual(ren_res["error_count"], 0, ren_res["findings"])
            self.assertEqual(ren_res["warning_count"], 0, ren_res["findings"])

    def test_02_brand_compliance_clean_dir_and_html_ui_audit(self) -> None:
        """2. 干净合规目录（含 HTML/SVG/高清 PNG/PDF/DOCX）验证得高分 >=90 等级 A，且 HTML 报告双模式 0E/0W + 320px 零溢出。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-comp-clean-") as td:
            root = Path(td)
            src = root / "clean_deliverables"
            src.mkdir()

            theme = palette.resolve_theme(palette_name="celadon-craft")
            accent = theme["accent"]

            (src / "page.html").write_text(
                f"<!DOCTYPE html><html lang='zh-CN'><head><style>"
                f":root{{--brand:{accent};--ink:#1C1B19;--bg:#F7F5F0;}}"
                f"body{{color:var(--ink);background:var(--bg);font-family:'Noto Sans SC',sans-serif;}}"
                f".accent{{color:{accent};}}"
                f"</style></head><body><h1>青瓷工坊正式交付页</h1></body></html>",
                encoding="utf-8",
            )
            (src / "mark.svg").write_text(
                f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
                f'<circle cx="60" cy="60" r="44" fill="{accent}"/></svg>',
                encoding="utf-8",
            )
            # 合规高清位图（640×480）+ 小尺寸 favicon（应被豁免）
            r_ac, g_ac, b_ac = palette.parse_hex(accent)
            Image.new("RGB", (640, 480), (r_ac, g_ac, b_ac)).save(src / "kv_poster.png", format="PNG")
            Image.new("RGB", (32, 32), (r_ac, g_ac, b_ac)).save(src / "favicon.png", format="PNG")

            # 合规 PDF
            fitz = import_pymupdf()
            pdf_doc = fitz.open()
            pg = pdf_doc.new_page()
            pg.insert_text((72, 72), "Celadon Craft Official Brand Specification 2026")
            pdf_doc.save(str(src / "brand_spec.pdf"))
            pdf_doc.close()

            # 合规 DOCX
            d = docx.Document()
            d.add_paragraph("青瓷工坊正式商务信函文档")
            d.save(str(src / "letterhead.docx"))

            out_dir = root / "clean_report"
            res = brand_guide.audit_brand_compliance(
                src,
                palette_name="celadon-craft",
                brand_name="青瓷工坊",
                allowed_fonts=["Noto Sans SC"],
                out_dir=out_dir,
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["passed"])
            self.assertGreaterEqual(res["score"], 90)
            self.assertEqual(res["grade"], "A")
            self.assertEqual(res["p0_count"], 0)
            self.assertEqual(res["p1_count"], 0)
            self.assertEqual(res["media_counts"]["pdf"], 1)
            self.assertEqual(res["media_counts"]["docx"], 1)

            html_path = Path(res["report_html"])
            static_res = ui_audit.audit_paths([html_path])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])
            ren_res = ui_audit.audit_rendered_html(html_path, check_dark=True)
            self.assertTrue(ren_res["ok"], ren_res)
            self.assertEqual(ren_res["error_count"], 0, ren_res["findings"])
            self.assertEqual(ren_res["warning_count"], 0, ren_res["findings"])

    def test_03_brand_stress_test_six_dimensions_and_2400x1350(self) -> None:
        """3. 运行 build_brand_stress_test，验证 2400×1350 非空白展板、6 维量化报告与 Figma/Penpot 交换包。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-stress-") as td:
            out_dir = Path(td) / "stress_out"
            res = brand_guide.build_brand_stress_test(
                "青瓷工坊",
                out_dir,
                style="golden-spiral",
                palette_name="celadon-craft",
                subtitle="CELADON CRAFT STUDIO",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["image_size"], [2400, 1350])

            png_path = Path(res["stress_test_png"])
            self.assertTrue(png_path.is_file())
            with Image.open(png_path) as im:
                self.assertEqual(im.size, (2400, 1350))
                arr = np.asarray(im.convert("RGB"), dtype=np.float32)
                self.assertGreater(float(np.std(arr)), 10.0, "展板图像不应为空白或单色")

            rep = json.loads(Path(res["report_json"]).read_text(encoding="utf-8"))
            self.assertEqual(len(rep["dimensions"]), 6)
            dim_keys = {d["key"] for d in rep["dimensions"]}
            self.assertEqual(
                dim_keys,
                {
                    "micro_size",
                    "monochrome_stamp",
                    "surface_polarity",
                    "cvd_simulation",
                    "grayscale_print",
                    "distance_blur",
                },
            )
            for d in rep["dimensions"]:
                self.assertIn(d["status"], ("PASS", "WARN"))
                self.assertGreaterEqual(d["score"], 0)
                self.assertLessEqual(d["score"], 100)

            tokens_pkg = json.loads(Path(res["figma_penpot_tokens"]).read_text(encoding="utf-8"))
            self.assertIn("$themes", tokens_pkg)
            self.assertEqual({t["id"] for t in tokens_pkg["$themes"]}, {"light", "dark"})
            self.assertIn("global", tokens_pkg)
            self.assertIn("light", tokens_pkg)
            self.assertIn("dark", tokens_pkg)
            self.assertGreaterEqual(len(tokens_pkg["global"]["color"]["brand"]), 10)

    def test_04_brand_guide_ast_isolation_strict(self) -> None:
        """4. AST 强校验 brand_guide.py 依然严守零导入 poster 与 thesis_audit。"""
        src_path = SCRIPTS / "brand_guide.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        forbidden = {"poster", "thesis_audit"}
        found_imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    found_imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                found_imports.add(node.module.split(".")[0])
        self.assertEqual(found_imports & forbidden, set(), f"检测到禁止导入：{found_imports & forbidden}")

    def test_05_visual_diff_ignore_regions_pixel_and_percent(self) -> None:
        """5. 右上角动态时间戳差异：无遮罩检出失败；传百分比与像素遮罩均通过且热力图绘制蓝色防盲区框。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-vdiff-mask-") as td:
            root = Path(td)
            before_p = root / "before.png"
            after_p = root / "after.png"
            hm_p = root / "heatmap.png"

            img_b = _make_base_image()
            img_a = img_b.copy()
            # 仅右上角（x=290..390, y=8..48）发生动态时间戳变化
            ImageDraw.Draw(img_a).rectangle([290, 8, 390, 48], fill=(210, 45, 60))
            img_b.save(before_p)
            img_a.save(after_p)

            res_raw = visual_diff.compare_images(before_p, after_p, max_diff_ratio=0.005)
            self.assertFalse(res_raw["passed"])
            self.assertFalse(res_raw["ok"])
            self.assertGreater(res_raw["diff_ratio"], 0.0)

            # 百分比坐标遮罩
            res_pct = visual_diff.compare_images(
                before_p,
                after_p,
                out_heatmap=hm_p,
                max_diff_ratio=0.005,
                ignore_regions=["0.70,0.0,0.30,0.18"],
            )
            self.assertTrue(res_pct["passed"])
            self.assertEqual(res_pct["diff_ratio"], 0.0)
            self.assertEqual(res_pct["ssim"], 1.0)
            self.assertEqual(len(res_pct["ignore_regions"]), 1)

            # 验证热力图右上角区域存在蓝色忽略框（B 通道显著高于 R 通道）
            with Image.open(hm_p) as hm_im:
                hm_arr = np.asarray(hm_im.convert("RGB"), dtype=np.int16)
            roi = hm_arr[0:54, 280:400]
            blue_pixels = int(np.count_nonzero((roi[..., 2] - roi[..., 0]) > 30))
            self.assertGreater(blue_pixels, 200, "热力图应在忽略区域绘制醒目蓝色斜线/边框与 IGNORED 标签")

            # 像素绝对坐标遮罩同样生效
            res_px = visual_diff.compare_images(
                before_p,
                after_p,
                max_diff_ratio=0.005,
                ignore_regions=["280,0,120,54"],
            )
            self.assertTrue(res_px["passed"])
            self.assertEqual(res_px["diff_ratio"], 0.0)

    def test_06_visual_diff_ignore_regions_still_catches_unmasked_bug(self) -> None:
        """6. 遮罩右上角动态区域时，左下角引入的真实回归仍被准确拦截，绝不制造全局盲区。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-vdiff-bug-") as td:
            root = Path(td)
            before_p = root / "before.png"
            after_p = root / "after.png"

            img_b = _make_base_image()
            img_a = img_b.copy()
            draw_a = ImageDraw.Draw(img_a)
            draw_a.rectangle([290, 8, 390, 48], fill=(210, 45, 60))  # 右上角动态区域
            draw_a.rectangle([20, 200, 120, 280], fill=(18, 90, 220))  # 左下角真实回归
            img_b.save(before_p)
            img_a.save(after_p)

            res = visual_diff.compare_images(
                before_p,
                after_p,
                max_diff_ratio=0.005,
                ignore_regions=["0.70,0.0,0.30,0.18"],
            )
            self.assertFalse(res["passed"])
            self.assertGreater(res["diff_pixels"], 4000)
            self.assertEqual(len(res["active_fingerprints"]), 1)

    def test_07_visual_diff_argos_fingerprints_silence_and_detect_new(self) -> None:
        """7. Argos 级连通域指纹精准静默：已知抖动指纹被静默通过，新增另一位置差异立即产生新指纹并拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-vdiff-fp-") as td:
            root = Path(td)
            before_p = root / "before.png"
            after1_p = root / "after1.png"
            after2_p = root / "after2.png"

            img_b = _make_base_image()
            img_a1 = img_b.copy()
            ImageDraw.Draw(img_a1).rectangle([290, 20, 360, 70], fill=(220, 50, 70))

            img_a2 = img_a1.copy()
            ImageDraw.Draw(img_a2).rectangle([30, 200, 110, 270], fill=(20, 110, 210))

            img_b.save(before_p)
            img_a1.save(after1_p)
            img_a2.save(after2_p)

            # 第一轮采集已知差异指纹 fp1
            r1 = visual_diff.compare_images(before_p, after1_p, max_diff_ratio=0.005)
            self.assertFalse(r1["passed"])
            self.assertEqual(len(r1["active_fingerprints"]), 1)
            fp1 = r1["active_fingerprints"][0]

            # 传入 fp1 精准静默已知抖动
            r2 = visual_diff.compare_images(
                before_p,
                after1_p,
                max_diff_ratio=0.005,
                ignore_fingerprints=[fp1],
            )
            self.assertTrue(r2["passed"])
            self.assertTrue(r2["silenced_by_fingerprint"])
            self.assertEqual(r2["silenced_count"], 1)
            self.assertEqual(r2["active_fingerprints"], [])

            # 引入新回归后产生新指纹，立刻拦截失败
            r3 = visual_diff.compare_images(
                before_p,
                after2_p,
                max_diff_ratio=0.005,
                ignore_fingerprints=[fp1],
            )
            self.assertFalse(r3["passed"])
            self.assertFalse(r3["silenced_by_fingerprint"])
            self.assertEqual(r3["silenced_count"], 1)
            self.assertEqual(len(r3["active_fingerprints"]), 1)
            self.assertNotEqual(r3["active_fingerprints"][0], fp1)

    def test_08_visual_diff_suite_ignore_file_glob(self) -> None:
        """8. suite 结合 ignore_file 按 glob 分别配置忽略区域与指纹，验证批量回归通过并输出 JSON 与 HTML 报告。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-vdiff-suite-") as td:
            root = Path(td)
            base_d = root / "baseline"
            curr_d = root / "current"
            out_d = root / "suite_out"
            base_d.mkdir()
            curr_d.mkdir()

            # 页面 1：dashboard.png（右上角时间戳差异，走 glob 区域遮罩）
            d_b = _make_base_image()
            d_c = d_b.copy()
            ImageDraw.Draw(d_c).rectangle([290, 6, 392, 46], fill=(200, 60, 40))
            d_b.save(base_d / "dashboard.png")
            d_c.save(curr_d / "dashboard.png")

            # 页面 2：modal.png（中部徽章已知抖动，走 glob 指纹静默）
            m_b = _make_base_image()
            m_c = m_b.copy()
            ImageDraw.Draw(m_c).rectangle([160, 100, 230, 145], fill=(50, 140, 220))
            m_b.save(base_d / "modal.png")
            m_c.save(curr_d / "modal.png")

            probe = visual_diff.compare_images(base_d / "modal.png", curr_d / "modal.png", max_diff_ratio=0.005)
            fp_modal = probe["active_fingerprints"][0]

            ignore_cfg = root / "ignore_rules.json"
            ignore_cfg.write_text(
                json.dumps(
                    {
                        "dashboard*.png": {"regions": ["0.70,0.0,0.30,0.18"]},
                        "modal*.png": {"fingerprints": [fp_modal]},
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            res = visual_diff.compare_directories(
                base_d,
                curr_d,
                out_d,
                max_diff_ratio=0.005,
                ignore_file=ignore_cfg,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["summary"]["total"], 2)
            self.assertEqual(res["summary"]["passed"], 2)
            self.assertEqual(res["summary"]["failed"], 0)
            self.assertTrue(Path(res["report_json"]).is_file())
            self.assertTrue(Path(res["report_html"]).is_file())

    def test_09_cli_brand_guide_compliance_and_stress_test(self) -> None:
        """9. 端到端验证 brand_guide.main(['compliance', ...]) 与 brand_guide.main(['stress-test', ...])。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-cli-bg-") as td:
            root = Path(td)
            sample_dir = root / "sample"
            sample_dir.mkdir()
            (sample_dir / "clean.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
                '<rect width="100" height="100" fill="#F7F5F0"/></svg>',
                encoding="utf-8",
            )

            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                rc1 = brand_guide.main([
                    "compliance",
                    str(sample_dir),
                    "--palette", "celadon-craft",
                    "--brand", "青瓷工坊",
                    "--out-dir", str(root / "comp_out"),
                    "--json",
                ])
            self.assertEqual(rc1, 0)
            p1 = json.loads(buf1.getvalue())
            self.assertEqual(p1["grade"], "A")
            self.assertTrue(Path(p1["report_html"]).is_file())

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = brand_guide.main([
                    "stress-test",
                    "--brand", "青瓷工坊",
                    "--out-dir", str(root / "stress_out"),
                    "--style", "hexagon",
                    "--palette", "celadon-craft",
                    "--json",
                ])
            self.assertEqual(rc2, 0)
            p2 = json.loads(buf2.getvalue())
            self.assertEqual(p2["image_size"], [2400, 1350])
            self.assertTrue(Path(p2["figma_penpot_tokens"]).is_file())

    def test_10_cli_visual_diff_mask_and_fingerprint_end_to_end(self) -> None:
        """10. 端到端验证 visual_diff.main(['compare', ..., '--ignore-regions', ..., '--ignore-fingerprints', ..., '--json'])。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5280-cli-vd-") as td:
            root = Path(td)
            b_p = root / "b.png"
            a_p = root / "a.png"
            hm_p = root / "hm.png"

            img_b = _make_base_image()
            img_a = img_b.copy()
            draw = ImageDraw.Draw(img_a)
            draw.rectangle([290, 8, 390, 48], fill=(210, 45, 60))  # 区域遮罩目标
            draw.rectangle([30, 200, 100, 260], fill=(35, 130, 215))  # 指纹静默目标
            img_b.save(b_p)
            img_a.save(a_p)

            # 先屏蔽右上角，采集左下角指纹
            probe = visual_diff.compare_images(
                b_p,
                a_p,
                max_diff_ratio=0.005,
                ignore_regions=["0.70,0.0,0.30,0.18"],
            )
            self.assertFalse(probe["passed"])
            fp_left = probe["active_fingerprints"][0]

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = visual_diff.main([
                    "compare",
                    str(b_p),
                    str(a_p),
                    "--out-heatmap", str(hm_p),
                    "--max-diff-ratio", "0.005",
                    "--ignore-regions", "0.70,0.0,0.30,0.18",
                    "--ignore-fingerprints", fp_left,
                    "--fail-on-diff",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["passed"])
            self.assertTrue(payload["silenced_by_fingerprint"])
            self.assertEqual(payload["silenced_count"], 1)
            self.assertTrue(hm_p.is_file())


if __name__ == "__main__":
    unittest.main()
