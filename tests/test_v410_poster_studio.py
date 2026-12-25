"""yf-design v4.1.0 M3 验收单测：参考图一键套色/外部主题透传 + 离线可视化调参器全链路闭环 + ui_audit 门禁。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette
import poster
import poster_factory
import poster_studio
import review_board
import ui_audit


def _make_reference_image(path: Path) -> Path:
    """构造高辨识度本地参考图（深靛蓝底 + 暖琥珀色块），确保离线稳定抽色。"""
    img = Image.new("RGB", (320, 240), (20, 30, 59))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 200, 140], fill=(226, 154, 43))
    draw.rectangle([210, 150, 290, 210], fill=(240, 232, 215))
    img.save(path, format="PNG")
    return path


class V410PosterStudioTests(unittest.TestCase):
    def test_reference_image_build_package_with_studio_and_formats(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref_img = _make_reference_image(root / "ref_indigo_amber.png")
            out_dir = root / "pkg_out"
            spec = {
                "template": "event-poster",
                "eyebrow": "冬季排印与色彩工坊",
                "title": "深蓝与琥珀\n海报视觉实验室",
                "subtitle": "从参考图一键提取感知色板，贯穿 HTML、PNG、PDF 与分层 PSD 全链路。",
                "cta": "现场预约体验",
                "qr_url": "https://github.com/huaian1124/yf-design",
            }
            res = poster_factory.build_poster_package(
                spec,
                out_dir,
                formats=("html", "png", "pdf", "psd"),
                reference_image=ref_img,
                with_studio=True,
                strict_aesthetic=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertIn("extracted_theme", res)
            self.assertIn("studio_html", res)

            extracted_path = Path(res["extracted_theme"])
            self.assertTrue(extracted_path.is_file())
            extracted = json.loads(extracted_path.read_text(encoding="utf-8"))
            for key in ("title", "font_style", "polarity", "bg", "ink", "accent", "palette_source"):
                self.assertIn(key, extracted)
            self.assertEqual(extracted["polarity"], "dark")

            cr = palette.contrast_ratio(
                palette._parse_hex(extracted["ink"]),
                palette._parse_hex(extracted["bg"]),
            )
            self.assertGreaterEqual(cr, 4.65, f"contrast too low: {cr}")
            self.assertEqual(
                palette.detect_tailwind_hexes([extracted["bg"], extracted["ink"], extracted["accent"]]),
                [],
            )

            outputs = [Path(p) for p in res["outputs"]]
            exts = {p.suffix.lower() for p in outputs}
            self.assertTrue({".html", ".png", ".pdf", ".psd"}.issubset(exts), exts)
            for p in outputs:
                self.assertTrue(p.is_file() and p.stat().st_size > 100, f"invalid artifact: {p}")

            html_files = [p for p in outputs if p.suffix.lower() == ".html"]
            self.assertTrue(html_files)
            rendered_html = html_files[0].read_text(encoding="utf-8")
            self.assertIn(extracted["bg"].upper(), rendered_html.upper())
            self.assertIn(extracted["ink"].upper(), rendered_html.upper())
            self.assertIn(extracted["accent"].upper(), rendered_html.upper())

            studio_path = Path(res["studio_html"])
            self.assertTrue(studio_path.is_file() and studio_path.stat().st_size > 2000)
            studio_text = studio_path.read_text(encoding="utf-8")
            self.assertNotRegex(studio_text, re.compile(r"<(?:script|link)\b[^>]+https?://", re.I))

    def test_external_theme_and_invalid_palette_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            custom_theme = {
                "title": "forest-copper",
                "font_style": "editorial-tech",
                "polarity": "light",
                "bg": "#F5F2EB",
                "ink": "#1C211E",
                "accent": "#9A4824",
                "palette_source": "custom.json",
            }
            theme_file = root / "custom_theme.json"
            theme_file.write_text(json.dumps(custom_theme, ensure_ascii=False, indent=2), encoding="utf-8")

            out_html = root / "themed.html"
            gen = poster_factory.generate_poster_html(
                {"template": "social-cover", "title": "外部主题透传测试"},
                out_html,
                theme_path=theme_file,
            )
            self.assertTrue(gen["ok"])
            self.assertEqual(gen["theme_colors"]["bg"].upper(), "#F5F2EB")
            self.assertEqual(gen["theme_colors"]["accent"].upper(), "#9A4824")
            self.assertIn("#9A4824", out_html.read_text(encoding="utf-8").upper())

            with self.assertRaises(ValueError):
                poster_factory.generate_poster_html(
                    {"template": "event-poster", "palette": "nonexistent-palette"},
                    root / "bad.html",
                )

            # CLI studio subcommand
            cli_studio = root / "cli_studio.html"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "poster_factory.py"),
                    "studio",
                    "--template",
                    "product-launch",
                    "--theme",
                    str(theme_file),
                    "--out",
                    str(cli_studio),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(cli_studio.is_file())

    def test_playwright_studio_e2e_and_roundtrip_build(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref_img = _make_reference_image(root / "ref_upload.png")
            studio_html = root / "poster_studio.html"
            poster_studio.build_poster_studio(
                studio_html,
                initial_template="event-poster",
                initial_palette="warm-editorial",
            )

            page_errors: list[str] = []
            console_errors: list[str] = []
            with poster.open_browser() as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True)
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "console",
                    lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
                )
                page.goto(studio_html.resolve().as_uri(), wait_until="load")

                # 1. Switch templates and verify iframe srcdoc updates
                page.select_option("#sel-template", "product-launch")
                src1 = page.locator("#poster-preview").get_attribute("srcdoc") or ""
                self.assertIn('data-template="product-launch"', src1)

                page.select_option("#sel-template", "social-cover")
                src2 = page.locator("#poster-preview").get_attribute("srcdoc") or ""
                self.assertIn('data-template="social-cover"', src2)

                # 2. Edit title and switch curated palette
                page.fill("#inp-title", "实时联动主标题\n第二行")
                page.click('.swatch-btn[data-palette="cobalt-press"]')
                st = page.evaluate("window.__YF_STUDIO__.getState()")
                self.assertEqual(st["template"], "social-cover")
                self.assertEqual(st["palette"], "cobalt-press")
                self.assertEqual(st["spec"]["title"], "实时联动主标题\n第二行")
                self.assertEqual(st["theme"]["accent"], "#234B8E")

                # 3. Upload reference image to trigger frontend Canvas color extraction
                before_bg = st["theme"]["bg"]
                page.set_input_files("#ref-image-input", str(ref_img))
                page.wait_for_function(
                    "(prevBg) => window.__YF_STUDIO__.getState().theme.palette_source === 'ref_upload.png' && window.__YF_STUDIO__.getState().theme.bg !== prevBg",
                    arg=before_bg,
                    timeout=5000,
                )
                st_ref = page.evaluate("window.__YF_STUDIO__.getState()")
                self.assertEqual(st_ref["theme"]["palette_source"], "ref_upload.png")
                self.assertGreaterEqual(st_ref["contrastRatio"], 4.5, st_ref)

                # 4. Export spec & theme and round-trip into poster_factory.build_poster_package
                exported_spec = page.evaluate("window.__YF_STUDIO__.exportSpec()")
                exported_theme = page.evaluate("window.__YF_STUDIO__.exportTheme()")
                page.close()

            self.assertEqual(page_errors, [], page_errors)
            self.assertEqual(console_errors, [], console_errors)

            for k in ("title", "font_style", "polarity", "bg", "ink", "accent", "palette_source"):
                self.assertIn(k, exported_theme)

            rt_theme_path = root / "rt_theme.json"
            rt_theme_path.write_text(json.dumps(exported_theme, ensure_ascii=False, indent=2), encoding="utf-8")
            rt_out = root / "roundtrip_out"
            rt_res = poster_factory.build_poster_package(
                exported_spec,
                rt_out,
                theme_path=rt_theme_path,
                formats=("png",),
                strict_aesthetic=True,
            )
            self.assertTrue(rt_res["ok"], rt_res)
            pngs = [Path(p) for p in rt_res["outputs"] if p.endswith(".png")]
            self.assertTrue(pngs and pngs[0].stat().st_size > 1000, pngs)

    def test_studio_passes_ui_audit_static_and_dual_mode_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            studio_html = root / "audit_studio.html"
            poster_studio.build_poster_studio(
                studio_html,
                initial_template="event-poster",
                initial_palette="warm-editorial",
            )
            static_res = ui_audit.audit_paths([studio_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(
                studio_html,
                out_dir=root / "ui_audit_shots",
                check_dark=True,
            )
            self.assertTrue(render_res["ok"], render_res["findings"])
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])

    def test_regression_default_generate_and_cli_list(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_html = Path(td) / "default_event.html"
            res = poster_factory.generate_poster_html({"template": "event-poster"}, out_html)
            self.assertTrue(res["ok"])
            self.assertEqual(res["palette"], "warm-editorial")
            self.assertTrue(out_html.is_file())

        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS / "poster_factory.py"), "list"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(len(data["templates"]), 5)
        self.assertIn("wechat", data["platforms"])

    def test_v410_cross_review_theme_no_reextract_and_studio_size_cli(self) -> None:
        """回归验证：显式 theme_path 不重复触发 spec['reference_image'] 抽色；调参器透传扩展字段且非默认画幅输出 --size。"""
        from unittest import mock

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref_img = _make_reference_image(root / "ref_src.png")
            custom_theme = {
                "title": "pinned-theme",
                "font_style": "editorial-tech",
                "polarity": "light",
                "bg": "#F5F2EB",
                "ink": "#1C211E",
                "accent": "#9A4824",
                "palette_source": "pinned.json",
            }
            theme_file = root / "pinned_theme.json"
            theme_file.write_text(json.dumps(custom_theme, ensure_ascii=False, indent=2), encoding="utf-8")

            # 1. 传入 theme_path 时，即使 spec 带 reference_image 也不调用 extract_visual_dna
            spec_with_ref = {
                "template": "event-poster",
                "title": "防重复抽色测试",
                "reference_image": str(ref_img),
            }
            with mock.patch.object(
                poster_factory.extract_palette,
                "extract_visual_dna",
                wraps=poster_factory.extract_palette.extract_visual_dna,
            ) as spy_dna:
                gen = poster_factory.generate_poster_html(
                    spec_with_ref,
                    root / "pinned.html",
                    theme_path=theme_file,
                )
                self.assertTrue(gen["ok"])
                self.assertEqual(spy_dna.call_count, 0)
                self.assertEqual(gen["theme_colors"]["accent"].upper(), "#9A4824")

                # build_poster_package 仅凭 spec["reference_image"] 时也只抽色一次（generate_poster_html 复用 extracted_theme）
                pkg = poster_factory.build_poster_package(
                    spec_with_ref,
                    root / "pkg_single_extract",
                    formats=("html",),
                    strict_aesthetic=False,
                )
                self.assertTrue(pkg["ok"])
                self.assertEqual(spy_dna.call_count, 1)

            # 2. poster_studio 透传 initial_spec 扩展字段，且切换非默认画幅时 CLI 命令含 --size
            init_spec = {
                "template": "academic-poster",
                "title": "扩展字段透传测试",
                "authors": "张三、李四",
                "affiliation": "清华大学计算机系",
                "deadline": "2026.12.31",
                "sections": [{"heading": "方法", "body": "透传测试段落"}],
            }
            studio_html = root / "studio_ext.html"
            poster_studio.build_poster_studio(
                studio_html,
                initial_spec=init_spec,
                initial_template="academic-poster",
            )
            with poster.open_browser() as browser:
                page = browser.new_page(viewport={"width": 1440, "height": 900}, offline=True)
                page.goto(studio_html.resolve().as_uri(), wait_until="load")

                # 默认画幅（academic-poster 默认 1200x1600）不附带 --size
                cli_default = page.locator("#cli-command").text_content() or ""
                self.assertNotIn("--size", cli_default)

                # 切换为非默认画幅 1920x1080 -> CLI 命令附带 --size 1920x1080
                page.select_option("#sel-size", "1920x1080")
                cli_custom = page.locator("#cli-command").text_content() or ""
                self.assertIn("--size 1920x1080", cli_custom)

                exported_spec = page.evaluate("window.__YF_STUDIO__.exportSpec()")
                self.assertEqual(exported_spec.get("authors"), "张三、李四")
                self.assertEqual(exported_spec.get("affiliation"), "清华大学计算机系")
                self.assertEqual(exported_spec.get("deadline"), "2026.12.31")
                self.assertEqual(exported_spec.get("sections"), [{"heading": "方法", "body": "透传测试段落"}])
                page.close()

    def test_v411_studio_dark_qr_cta_and_theme_toggle(self) -> None:
        """v4.1.1 回归：深色主题下预览 QR 永久高对比（不依赖 var(--ink)）、CTA 真实绑定、暗黑初始化按钮状态与首次点击切换。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            studio_html = root / "dark_studio.html"
            poster_studio.build_poster_studio(
                studio_html,
                initial_template="event-poster",
                initial_palette="botanical-night",
                initial_spec={
                    "title": "暗夜视觉实验室",
                    "cta": "扫码报名参会",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                },
            )
            with poster.open_browser() as browser:
                page = browser.new_page(
                    viewport={"width": 1440, "height": 900},
                    offline=True,
                    color_scheme="dark",
                )
                page.goto(studio_html.resolve().as_uri(), wait_until="load")

                # 1. 暗黑偏好加载时，data-theme 与切换按钮状态同步，首次点击立刻切为浅色
                self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
                btn = page.locator("#btn-theme-toggle")
                self.assertEqual(btn.get_attribute("aria-pressed"), "true")
                self.assertEqual((btn.text_content() or "").strip(), "浅色工作台")

                btn.click()
                self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light")
                self.assertEqual(btn.get_attribute("aria-pressed"), "false")
                self.assertEqual((btn.text_content() or "").strip(), "深色工作台")

                # 2. 预览 iframe 中 QR 使用固定高对比深色码元（#141414 on #FAF9F6），不依赖 var(--ink)，且绑定真实 CTA
                srcdoc = page.locator("#poster-preview").get_attribute("srcdoc") or ""
                self.assertIn('class="qr-svg"', srcdoc)
                self.assertIn('fill="#141414"', srcdoc)
                self.assertIn('fill="#FAF9F6"', srcdoc)
                self.assertNotIn("repeating-conic-gradient(var(--ink)", srcdoc)
                self.assertIn('<span class="qr-cap">扫码报名参会</span>', srcdoc)

                # 清空 CTA 时回退 "扫码前往"
                page.fill("#inp-cta", "")
                srcdoc_empty = page.locator("#poster-preview").get_attribute("srcdoc") or ""
                self.assertIn('<span class="qr-cap">扫码前往</span>', srcdoc_empty)
                page.close()

            # 3. 静态与浅/深双模式渲染审计均 0 Error / 0 Warning
            static_res = ui_audit.audit_paths([studio_html])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(
                studio_html,
                out_dir=root / "dark_studio_audit",
                check_dark=True,
            )
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])

    def test_v411_review_board_psd_contrast_aux_folding_and_zero_audit_issues(self) -> None:
        """v4.1.1 回归：review_board 含 PSD 占位卡、20 张逐页图与 *_ui_audit 目录时移除 lazy、折叠过程图、跳过自审计图且双模式 0 Error / 0 Warning。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            proj = root / "big_project"
            (proj / "visuals").mkdir(parents=True)
            (proj / "docs").mkdir(parents=True)
            (proj / "audits").mkdir(parents=True)
            (proj / "preview_docx_pages").mkdir(parents=True)
            (proj / "review_ui_audit").mkdir(parents=True)

            # 核心产物 + PSD 源文件占位
            Image.new("RGB", (400, 500), (184, 74, 39)).save(proj / "visuals" / "poster_main.png")
            Image.new("RGB", (600, 320), (35, 75, 142)).save(proj / "visuals" / "overview-aesthetic.png")
            (proj / "visuals" / "poster_source.psd").write_bytes(b"8BPS\x00\x01dummy-psd-content")
            (proj / "docs" / "deliverable.docx").write_bytes(b"PK\x03\x04dummy-docx")
            (proj / "docs" / "deliverable.pdf").write_bytes(b"%PDF-1.7\n%dummy\n")
            (proj / "audits" / "ui_pass.json").write_text(
                json.dumps({"ok": True, "error_count": 0, "warning_count": 0, "issues": []}, ensure_ascii=False),
                encoding="utf-8",
            )

            # 20 张逐页过程图（应归入默认折叠的 <details class="aux-drawer">）
            for idx in range(1, 21):
                Image.new("RGB", (240, 340), (242, 238, 230)).save(
                    proj / "preview_docx_pages" / f"page-{idx:02d}.png"
                )

            # *_ui_audit 自审计截屏（应自动跳过，绝不套娃收录）
            Image.new("RGB", (320, 480), (20, 20, 24)).save(proj / "review_ui_audit" / "desktop-1440.png")

            review_html = proj / "review.html"
            meta = review_board.build_review_board(
                proj,
                review_html,
                title="v4.1.1 大项目交付审阅看板回归",
                palette_name="warm-editorial",
            )
            self.assertTrue(meta["ok"])
            self.assertEqual(meta["counts"]["aux_visuals"], 20)
            self.assertEqual(meta["counts"]["core_visuals"], 3)

            html_text = review_html.read_text(encoding="utf-8")
            self.assertNotIn('loading="lazy"', html_text)
            self.assertNotIn("review_ui_audit", html_text)
            self.assertIn('<details class="aux-drawer">', html_text)
            self.assertNotIn('<details class="aux-drawer" open', html_text)
            self.assertIn("源文件（非浏览器直览格式）", html_text)

            # 暗黑模式初始化按钮状态与首次点击切换
            with poster.open_browser() as browser:
                page = browser.new_page(
                    viewport={"width": 1440, "height": 900},
                    offline=True,
                    color_scheme="dark",
                )
                page.goto(review_html.resolve().as_uri(), wait_until="load")
                self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "dark")
                tbtn = page.locator("#btn-theme")
                self.assertEqual(tbtn.get_attribute("aria-pressed"), "true")
                self.assertEqual((tbtn.text_content() or "").strip(), "切换为浅色")
                tbtn.click()
                self.assertEqual(page.evaluate("document.documentElement.getAttribute('data-theme')"), "light")
                self.assertEqual(tbtn.get_attribute("aria-pressed"), "false")
                self.assertEqual((tbtn.text_content() or "").strip(), "切换为深色")
                page.close()

            # 静态与浅/深双模式渲染审计严格 0 Error / 0 Warning
            static_res = ui_audit.audit_paths([review_html])
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            render_res = ui_audit.audit_rendered_html(
                review_html,
                out_dir=root / "rb_audit_shots",
                check_dark=True,
            )
            self.assertEqual(render_res["error_count"], 0, render_res["findings"])
            self.assertEqual(render_res["warning_count"], 0, render_res["findings"])
            self.assertTrue(render_res["metrics"].get("dark_mode_responded"), render_res["metrics"])


if __name__ == "__main__":
    unittest.main()
