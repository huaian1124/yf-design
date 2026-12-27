"""yf-design v5.15.0 模块三 M2 验收测试：离线一站式企业品牌门户站（brand_guide.py portal）。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

import cv2
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser  # noqa: E402
import brand_guide  # noqa: E402
import palette  # noqa: E402
import ui_audit  # noqa: E402


def _collect_imported_modules(py_file: Path) -> set[str]:
    tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
    mods: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mods.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    return mods


def _rasterize_svg_for_qr_decode(svg_path: Path, out_png: Path) -> Path:
    raw_svg = svg_path.read_text(encoding="utf-8")
    doc = (
        "<!DOCTYPE html><html><head><meta charset='utf-8'>"
        "<style>html,body{margin:0;padding:0;width:640px;height:640px;background:#FFFFFF;"
        "display:flex;align-items:center;justify-content:center;}"
        "svg{width:560px;height:560px;display:block;}</style></head>"
        f"<body>{raw_svg}</body></html>"
    )
    with open_browser() as browser:
        ctx = browser.new_context(viewport={"width": 640, "height": 640}, device_scale_factor=2)
        page = ctx.new_page()
        try:
            page.set_content(doc, wait_until="load")
            page.screenshot(path=str(out_png))
        finally:
            page.close()
            ctx.close()
    return out_png


class V5150BrandPortalTests(unittest.TestCase):
    def test_01_ast_forbids_poster_and_thesis_audit(self) -> None:
        """测试 1：AST 强制校验 brand_guide.py 绝未导入 poster 或 thesis_audit。"""
        imports = _collect_imported_modules(SCRIPTS / "brand_guide.py")
        self.assertNotIn("poster", imports, "brand_guide.py 严禁导入 poster")
        self.assertNotIn("thesis_audit", imports, "brand_guide.py 严禁导入 thesis_audit")

    def test_02_portal_default_outputs_and_real_cv2_qr_decode(self) -> None:
        """测试 2：默认模式产出完整资产与 EC-H 嵌标二维码，并用 OpenCV 真扫码 100% 解码还原 website。"""
        website = "https://qinghe-studio.cn/portal-v5150"
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-def-") as td:
            out_dir = Path(td) / "portal"
            res = brand_guide.build_brand_portal(
                "清禾工坊",
                out_dir,
                style="golden-spiral",
                palette_name="warm-editorial",
                subtitle="Qinghe Craft Atelier",
                tagline="以温润克制的东方秩序构筑恒久品牌识别",
                website=website,
                export_assets=True,
            )
            self.assertTrue(res["ok"])
            index_html = out_dir / "index.html"
            manifest_path = out_dir / "portal_manifest.json"
            qr_svg_path = out_dir / "assets" / "brand-qr-ech.svg"
            self.assertTrue(index_html.is_file())
            self.assertTrue(manifest_path.is_file())
            self.assertTrue(qr_svg_path.is_file())

            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["brand"], "清禾工坊")
            self.assertEqual(len(manifest["logos"]["svgs"]), 6)
            self.assertGreaterEqual(len(manifest["logos"]["pngs"]), 4)
            self.assertTrue(Path(manifest["logos"]["tokens_css"]).is_file())
            for svg_p in manifest["logos"]["svgs"].values():
                self.assertTrue(Path(svg_p).is_file(), f"缺少 Logo SVG：{svg_p}")
            for png_p in manifest["logos"]["pngs"].values():
                self.assertTrue(Path(png_p).is_file(), f"缺少 Logo PNG：{png_p}")

            self.assertEqual(manifest["qr"]["ec_level"], "H")
            self.assertTrue(manifest["qr"]["logo_embedded"])
            self.assertLessEqual(manifest["qr"]["logo_area_ratio"], 0.14)
            self.assertIn('id="qr-center-logo"', qr_svg_path.read_text(encoding="utf-8"))

            # Playwright 光栅化 + OpenCV 真扫码 100% 解码验证
            qr_png = _rasterize_svg_for_qr_decode(qr_svg_path, Path(td) / "qr_decode.png")
            bgr = cv2.imread(str(qr_png))
            self.assertIsNotNone(bgr)
            detector = cv2.QRCodeDetector()
            decoded, pts, _ = detector.detectAndDecode(bgr)
            self.assertIsNotNone(pts, "OpenCV 未能定位门户 EC-H 嵌标二维码")
            self.assertEqual(decoded, website, f"门户 EC-H 嵌标二维码解码不匹配：{decoded!r}")

    def test_03_portal_with_collateral_mockups_and_deck_zero_broken_links(self) -> None:
        """测试 3：联动真实 collateral_dir、mockup_dir 与 deck_path，验证画廊复制进 assets/gallery 且零断链。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-full-") as td:
            root = Path(td)
            col_dir = root / "collateral"
            col_res = brand_guide.build_brand_collateral(
                "砚青设计",
                col_dir,
                style="seal-stamp",
                palette_name="celadon-craft",
                include_icons=False,
                export_docx=False,
                export_pdf=False,
            )
            self.assertTrue(col_res["ok"])

            mockup_dir = root / "mockups"
            mockup_dir.mkdir(parents=True, exist_ok=True)
            for idx, bg_rgb in enumerate(((238, 234, 224), (36, 56, 52)), start=1):
                im = Image.new("RGB", (640, 420), bg_rgb)
                draw = ImageDraw.Draw(im)
                draw.rectangle((48, 48, 592, 372), outline=(180, 120, 80), width=4)
                im.save(mockup_dir / f"studio_mockup_{idx}.png")

            deck_pptx = root / "yanqing_deck.pptx"
            deck_res = brand_guide.build_brand_deck(
                "砚青设计",
                deck_pptx,
                style="seal-stamp",
                palette_name="celadon-craft",
            )
            self.assertTrue(deck_res["ok"])

            portal_dir = root / "portal"
            res = brand_guide.build_brand_portal(
                "砚青设计",
                portal_dir,
                style="seal-stamp",
                palette_name="celadon-craft",
                collateral_dir=col_dir,
                mockup_dir=mockup_dir,
                deck_path=deck_pptx,
                export_assets=False,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["gallery"]["mode"], "external")
            self.assertGreaterEqual(len(res["gallery"]["images"]), 3)
            self.assertIsNotNone(res["deck"])
            self.assertEqual(res["deck"]["filename"], "yanqing_deck.pptx")
            self.assertTrue((portal_dir / res["deck"]["rel_path"]).is_file())

            # 验证所有画廊资产复制进 assets/gallery 且存在
            gallery_root = portal_dir / "assets" / "gallery"
            self.assertTrue(gallery_root.is_dir())
            for item in res["gallery"]["images"]:
                self.assertTrue(item["rel_path"].startswith("assets/gallery/"))
                self.assertTrue((portal_dir / item["rel_path"]).is_file(), f"缺少画廊文件：{item['rel_path']}")

            # 校验 index.html 中全部相对 src/href 无断链
            html_text = (portal_dir / "index.html").read_text(encoding="utf-8")
            rel_refs = re.findall(r'(?:src|href)="([^"]+)"', html_text)
            checked = 0
            for ref in rel_refs:
                if ref.startswith(("#", "http://", "https://", "mailto:", "tel:", "data:")):
                    continue
                target = portal_dir / ref
                self.assertTrue(target.is_file(), f"门户 HTML 存在断链：{ref}")
                checked += 1
            self.assertGreaterEqual(checked, 10)

    def test_04_portal_dual_mode_a11y_and_cvd_hard_gate(self) -> None:
        """测试 4：静态+Playwright 双模式全量无障碍硬门禁（0 Error / 0 Warning / APCA / R17–R20 / 320px 零溢出）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-audit-") as td:
            out_dir = Path(td) / "portal_audit"
            res = brand_guide.build_brand_portal(
                "青瓷设计工坊",
                out_dir,
                style="celadon-seal" if "celadon-seal" in brand_guide.brand_kit.SVG_STYLES else "seal-stamp",
                palette_name="celadon-craft",
                subtitle="Celadon Visual System",
                export_assets=False,
            )
            index_html = Path(res["index_html"])
            raw_html = index_html.read_text(encoding="utf-8")

            # 零 CDN 外链校验
            for forbidden in ("https://cdn", "http://cdn", "fonts.googleapis.com", "unpkg.com", "jsdelivr.net"):
                self.assertNotIn(forbidden, raw_html)

            # 静态审计 0 Error / 0 Warning
            st = ui_audit.audit_paths([index_html])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            # 真实双模式渲染审计
            ren = ui_audit.audit_rendered_html(index_html, out_dir=Path(td) / "audit_out", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])

            m = ren["metrics"]
            self.assertTrue(m.get("apca_body_ok"), m)
            self.assertTrue(m.get("dark_mode_responded"), m)
            self.assertTrue(m.get("a11y_heading_ok"), m)
            self.assertTrue(m.get("a11y_landmark_ok"), m)
            self.assertTrue(m.get("a11y_form_img_ok"), m)

            # 无 R17–R20 告警
            r_codes = {f.get("code", "") for f in ren["findings"]}
            for bad_code in ("R17-HEADING-HIERARCHY", "R18-LANDMARK-A11Y", "R19-FORM-LABEL-IMG-ALT", "R20-CVD-SEPARATION"):
                self.assertNotIn(bad_code, r_codes)

            # 桌面 1440 / 深色 1440 / 200% 缩放 / 320px 浅深双模式零横向溢出
            self.assertLessEqual(m["desktop-1440"]["overflowX"], 0)
            self.assertLessEqual(m["desktop-1440-dark"]["overflowX"], 0)
            self.assertLessEqual(m["narrow-320"]["overflowX"], 0)
            self.assertLessEqual(m["narrow-320-dark"]["overflowX"], 0)
            self.assertLessEqual(m.get("zoom_200_overflow_x", 0), 0)

    def test_05_portal_playwright_interactive_dom_verification(self) -> None:
        """测试 5：Playwright 真实 DOM 交互验证（主题切换、CVD 滤镜、Logo 底色、文案试排、Toast、Dialog 灯箱与 320px 非吸顶）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-pw-") as td:
            out_dir = Path(td) / "portal_pw"
            res = brand_guide.build_brand_portal(
                "星轨织造",
                out_dir,
                style="interlock-knot",
                palette_name="cobalt-press",
                subtitle="Starloom Identity",
                export_assets=False,
            )
            index_html = Path(res["index_html"])
            console_errors: list[str] = []

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 860}, offline=True, color_scheme="light")
                page.on("pageerror", lambda err: console_errors.append(str(err)))
                page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
                try:
                    page.goto(index_html.resolve().as_uri(), wait_until="load")

                    # 1. 切换浅/深色主题
                    page.click("#portalThemeBtn")
                    self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "dark")
                    page.click("#portalThemeBtn")
                    self.assertEqual(page.evaluate("() => document.documentElement.dataset.theme"), "light")

                    # 2. 切换 #portalCvdSelect 为 deuteranopia，验证 <main> 应用滤镜且 <header> 无滤镜
                    page.select_option("#portalCvdSelect", "deuteranopia")
                    cvd_state = page.evaluate(
                        """() => ({
                            cvd: document.documentElement.dataset.cvd,
                            mainFilter: getComputedStyle(document.querySelector('main')).filter,
                            footerFilter: getComputedStyle(document.querySelector('footer')).filter,
                            headerFilter: getComputedStyle(document.querySelector('header')).filter,
                            topbarPos: getComputedStyle(document.querySelector('header.topbar')).position,
                        })"""
                    )
                    self.assertEqual(cvd_state["cvd"], "deuteranopia")
                    self.assertIn("#yf-cvd-deuteranopia", cvd_state["mainFilter"])
                    self.assertIn("#yf-cvd-deuteranopia", cvd_state["footerFilter"])
                    self.assertEqual(cvd_state["headerFilter"], "none")
                    self.assertEqual(cvd_state["topbarPos"], "sticky")

                    # 3. 切换 Logo 底色试装器为深墨底
                    page.click('.surface-btn[data-surface="ink"]')
                    self.assertEqual(page.evaluate("() => document.getElementById('portalLogoGrid').dataset.surface"), "ink")

                    # 4. 在 #portalSpecimenInput 输入自定义品牌文案验证字阶样本实时更新
                    custom_copy = "星轨织造 · 2026 现代出版秩序"
                    page.fill("#portalSpecimenInput", custom_copy)
                    samples = page.evaluate(
                        "() => Array.from(document.querySelectorAll('.specimen-sample')).map(el => el.textContent)"
                    )
                    self.assertEqual(len(samples), 5)
                    self.assertTrue(all(s == custom_copy for s in samples), samples)

                    # 5. 点击复制按钮触发 aria-live Toast
                    page.click(".copy-svg-btn")
                    page.wait_for_timeout(120)
                    toast_state = page.evaluate(
                        """() => {
                            const t = document.getElementById('portalToast');
                            return { text: t.textContent, visible: t.classList.contains('is-visible'), live: t.getAttribute('aria-live') };
                        }"""
                    )
                    self.assertEqual(toast_state["live"], "polite")
                    self.assertTrue(toast_state["visible"])
                    self.assertIn("已复制", toast_state["text"])

                    # 6. 点击画廊图打开原生 <dialog> 灯箱并按 Escape 关闭
                    page.click(".gallery-trigger")
                    self.assertTrue(page.evaluate("() => document.getElementById('portalLightbox').open"))
                    page.keyboard.press("Escape")
                    self.assertFalse(page.evaluate("() => document.getElementById('portalLightbox').open"))

                    # 7. 验证 320px 极窄手机屏下 .topbar 为 static（绝不粘性遮挡正文）且零横向溢出
                    page.set_viewport_size({"width": 320, "height": 640})
                    mobile_state = page.evaluate(
                        """() => ({
                            topbarPos: getComputedStyle(document.querySelector('header.topbar')).position,
                            overflowX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
                        })"""
                    )
                    self.assertEqual(mobile_state["topbarPos"], "static")
                    self.assertEqual(mobile_state["overflowX"], 0)
                    self.assertEqual(console_errors, [])
                finally:
                    page.close()

    def test_06_cvd_four_color_min_de_consistency_and_dynamic_scale_title(self) -> None:
        """测试 6：校验 4 卡色盲预览 min_de 严格仅基于展示的 4 组语义色计算，且色阶标题动态匹配起止步长。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-cvd-") as td:
            out_dir = Path(td) / "portal_cvd"
            res = brand_guide.build_brand_portal(
                "砚青印社",
                out_dir,
                style="golden-spiral",
                palette_name="warm-editorial",
                export_assets=False,
            )
            ps = res["palette_summary"]
            self.assertEqual(set(ps["cvd_colors"].keys()), {"pass", "warn", "fail", "accent"})
            for mode in palette.CVD_MODES:
                sim = ps["cvd"][mode]["simulated"]
                self.assertEqual(set(sim.keys()), {"pass", "warn", "fail", "accent"})
                vals = list(sim.values())
                expected_min = round(
                    min(palette.delta_e_lab(vals[i], vals[j]) for i in range(len(vals)) for j in range(i + 1, len(vals))),
                    2,
                )
                self.assertAlmostEqual(ps["cvd"][mode]["min_de"], expected_min, places=2)

            steps = list(ps["accent_scale"].keys())
            html_text = Path(res["index_html"]).read_text(encoding="utf-8")
            self.assertIn(f"{steps[0]}–{steps[-1]}（共 {len(steps)} 阶）", html_text)

    def test_07_portal_cli_e2e_and_invalid_args_rejection(self) -> None:
        """测试 7：CLI brand_guide.py portal --json 端到端验收，并拦截未知 style / palette。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-portal-cli-") as td:
            out_dir = Path(td) / "cli_portal"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "brand_guide.py"),
                    "portal",
                    "--brand",
                    "清禾门户",
                    "--out-dir",
                    str(out_dir),
                    "--style",
                    "golden-spiral",
                    "--palette",
                    "warm-editorial",
                    "--no-assets",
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
            self.assertTrue(Path(payload["index_html"]).is_file())
            self.assertTrue(Path(payload["manifest"]).is_file())

            # CLI 拦截未知 style 与 palette
            bad_style = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "brand_guide.py"),
                    "portal",
                    "--brand",
                    "清禾",
                    "--out-dir",
                    str(Path(td) / "bad1"),
                    "--style",
                    "nonexistent-style",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(bad_style.returncode, 0)

            bad_pal = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "brand_guide.py"),
                    "portal",
                    "--brand",
                    "清禾",
                    "--out-dir",
                    str(Path(td) / "bad2"),
                    "--palette",
                    "nonexistent-palette",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertNotEqual(bad_pal.returncode, 0)

            # 函数层同样拦截未知 style / palette
            with self.assertRaises(ValueError):
                brand_guide.build_brand_portal("清禾", Path(td) / "bad3", style="nonexistent-style")
            with self.assertRaises(ValueError):
                brand_guide.build_brand_portal("清禾", Path(td) / "bad4", palette_name="nonexistent-palette")


if __name__ == "__main__":
    unittest.main()
