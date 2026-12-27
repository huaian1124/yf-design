"""yf-design v5.19.0 M1 验收测试：多页 PDF 视觉与文本回归引擎 visual_diff.compare_pdfs + 交互式图钉批注审阅看板 v4。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import import_pymupdf, open_browser  # noqa: E402
import qr_svg  # noqa: E402
import review_board  # noqa: E402
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


def _make_sample_pdf(
    pdf_path: Path,
    pages_spec: list[dict[str, object]],
) -> Path:
    """用 PyMuPDF 生成确定性多页测试 PDF（含色块与纯 ASCII/Latin 文本行，确保跨平台字体一致）。"""
    fitz = import_pymupdf()
    doc = fitz.open()
    try:
        for spec in pages_spec:
            page = doc.new_page(width=420, height=300)
            bg = spec.get("bg", (0.96, 0.95, 0.92))
            page.draw_rect(page.rect, color=bg, fill=bg)
            block = spec.get("block")
            if isinstance(block, tuple):
                rect, fill_rgb = block
                page.draw_rect(fitz.Rect(*rect), color=fill_rgb, fill=fill_rgb)
            lines = spec.get("lines") or []
            y = 48.0
            for ln in lines:
                page.insert_text(
                    (36.0, y),
                    str(ln),
                    fontsize=13,
                    fontname="helv",
                    color=(0.12, 0.14, 0.18),
                )
                y += 22.0
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(pdf_path))
    finally:
        doc.close()
    return pdf_path


class V5190PdfDiffAndReviewV4Tests(unittest.TestCase):
    def test_01_compare_pdfs_multipage_severity_sorting_text_diff_and_heatmaps(self) -> None:
        """1. 多页 PDF 回归：验证 CHANGED / ADDED_PAGE / REMOVED_PAGE / IDENTICAL 分类、严重度置顶排序、文本层差异与逐页热力图。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-pdf-mix-") as td:
            root = Path(td)
            page1_same = {
                "lines": ["Chapter 1: Executive Summary", "Quarterly revenue grew by 18.4%."],
                "block": ((36, 120, 220, 220), (0.12, 0.37, 0.32)),
            }
            page2_base = {
                "lines": ["Chapter 2: Design System", "Primary accent: Terracotta #B84A27"],
                "block": ((36, 120, 240, 230), (0.72, 0.29, 0.15)),
            }
            page2_curr = {
                "lines": ["Chapter 2: Design System", "Primary accent: Cobalt #1F4E8C"],
                "block": ((36, 120, 240, 230), (0.12, 0.31, 0.55)),
            }
            page3_extra = {
                "lines": ["Appendix A: Extra Page", "Added in revision v2."],
                "block": ((36, 120, 180, 200), (0.35, 0.25, 0.55)),
            }

            # 场景 A：Current 多 1 页 -> 含 CHANGED + ADDED_PAGE + IDENTICAL
            base_a = _make_sample_pdf(root / "base_a.pdf", [page1_same, page2_base])
            curr_a = _make_sample_pdf(root / "curr_a.pdf", [page1_same, page2_curr, page3_extra])
            out_a = root / "out_a"

            res_a = visual_diff.compare_pdfs(base_a, curr_a, out_a, dpi=120, palette_name="warm-editorial")
            self.assertFalse(res_a["ok"], res_a)
            sa = res_a["summary"]
            self.assertEqual(sa["baseline_pages"], 2)
            self.assertEqual(sa["current_pages"], 3)
            self.assertEqual(sa["total_pages"], 3)
            self.assertEqual(sa["changed"], 1)
            self.assertEqual(sa["added"], 1)
            self.assertEqual(sa["removed"], 0)
            self.assertEqual(sa["identical"], 1)

            # 严格严重度排序：CHANGED -> ADDED_PAGE -> IDENTICAL
            statuses_a = [p["status"] for p in res_a["pages"]]
            self.assertEqual(statuses_a, ["CHANGED", "ADDED_PAGE", "IDENTICAL"])

            changed_pg = res_a["pages"][0]
            self.assertEqual(changed_pg["page_num"], 2)
            self.assertTrue(changed_pg["text_changed"])
            self.assertTrue(any("Cobalt" in ln for ln in changed_pg["added_lines"]), changed_pg["added_lines"])
            self.assertTrue(any("Terracotta" in ln for ln in changed_pg["removed_lines"]), changed_pg["removed_lines"])
            self.assertTrue(Path(changed_pg["heatmap_path"]).is_file())
            self.assertTrue(Path(res_a["report_json"]).is_file())
            self.assertTrue(Path(res_a["report_html"]).is_file())

            # 场景 B：Baseline 多 1 页 -> 含 CHANGED + REMOVED_PAGE + IDENTICAL
            base_b = _make_sample_pdf(root / "base_b.pdf", [page1_same, page2_base, page3_extra])
            curr_b = _make_sample_pdf(root / "curr_b.pdf", [page1_same, page2_curr])
            out_b = root / "out_b"

            res_b = visual_diff.compare_pdfs(base_b, curr_b, out_b, dpi=120)
            self.assertFalse(res_b["ok"])
            self.assertEqual(res_b["summary"]["removed"], 1)
            self.assertEqual([p["status"] for p in res_b["pages"]], ["CHANGED", "REMOVED_PAGE", "IDENTICAL"])

            # 缺失文件校验
            with self.assertRaises(FileNotFoundError):
                visual_diff.compare_pdfs(root / "missing.pdf", curr_a, root / "out_missing")

    def test_02_compare_pdfs_identical_pass(self) -> None:
        """2. 完全相同的多页 PDF 返回 ok=True、全页 IDENTICAL 且 avg_ssim == 1.0。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-pdf-ident-") as td:
            root = Path(td)
            specs = [
                {"lines": ["Page One Title", "Stable body text line."], "block": ((40, 110, 200, 200), (0.15, 0.45, 0.35))},
                {"lines": ["Page Two Title", "Second page stable text."], "block": ((40, 110, 220, 210), (0.65, 0.32, 0.18))},
            ]
            p1 = _make_sample_pdf(root / "v1.pdf", specs)
            p2 = _make_sample_pdf(root / "v2.pdf", specs)

            res = visual_diff.compare_pdfs(p1, p2, root / "out_ident", dpi=120)
            self.assertTrue(res["ok"], res)
            s = res["summary"]
            self.assertEqual(s["baseline_pages"], 2)
            self.assertEqual(s["current_pages"], 2)
            self.assertEqual(s["changed"], 0)
            self.assertEqual(s["added"], 0)
            self.assertEqual(s["removed"], 0)
            self.assertEqual(s["identical"], 2)
            self.assertEqual(s["avg_ssim"], 1.0)
            self.assertEqual([p["status"] for p in res["pages"]], ["IDENTICAL", "IDENTICAL"])

    def test_03_pdf_diff_report_html_dual_mode_ui_audit(self) -> None:
        """3. pdf_diff_report.html 通过静态+双模式真浏览器 ui_audit（0E/0W、APCA OK、R17-R20 全绿、320px 零溢出 + MutationObserver 主题同步）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-pdf-ui-") as td:
            root = Path(td)
            base_pdf = _make_sample_pdf(
                root / "base.pdf",
                [
                    {"lines": ["Cover Page", "Version 1.0"], "block": ((36, 110, 210, 210), (0.14, 0.38, 0.34))},
                    {"lines": ["Metrics Page", "Old KPI: 91.2%"], "block": ((36, 110, 250, 220), (0.72, 0.29, 0.15))},
                ],
            )
            curr_pdf = _make_sample_pdf(
                root / "curr.pdf",
                [
                    {"lines": ["Cover Page", "Version 1.0"], "block": ((36, 110, 210, 210), (0.14, 0.38, 0.34))},
                    {"lines": ["Metrics Page", "New KPI: 98.7%"], "block": ((36, 110, 250, 220), (0.12, 0.31, 0.55))},
                    {"lines": ["Appendix Page", "Newly added page"], "block": ((36, 110, 180, 190), (0.42, 0.24, 0.52))},
                ],
            )
            res = visual_diff.compare_pdfs(base_pdf, curr_pdf, root / "pdf_report", dpi=120, palette_name="warm-editorial")
            report_html = Path(res["report_html"])

            static_res = ui_audit.audit_paths([report_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            rendered = ui_audit.audit_rendered_html(report_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            metrics = rendered["metrics"]
            self.assertTrue(metrics.get("apca_body_ok"), metrics)
            self.assertTrue(metrics.get("dark_mode_responded"), metrics)
            self.assertTrue(metrics.get("a11y_heading_ok"), metrics)
            self.assertTrue(metrics.get("a11y_landmark_ok"), metrics)
            self.assertTrue(metrics.get("a11y_form_img_ok"), metrics)
            mobile_key = next((k for k in metrics if "320" in k and not k.endswith("-dark")), None)
            self.assertIsNotNone(mobile_key, list(metrics.keys()))
            self.assertLessEqual(metrics[mobile_key].get("overflowX", 0), 2, metrics[mobile_key])

            # 校验 MutationObserver 在外部切换 data-theme="dark" 后自动同步按钮标签
            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, offline=True)
                try:
                    page.goto(report_html.resolve().as_uri(), wait_until="load")
                    page.evaluate('() => document.documentElement.setAttribute("data-theme", "dark")')
                    page.wait_for_timeout(50)
                    self.assertEqual(page.text_content("#btn-theme"), "切换为浅色")
                    self.assertEqual(page.get_attribute("#btn-theme", "aria-pressed"), "true")
                finally:
                    page.close()

    def test_04_cli_pdf_diff_fail_on_diff_and_json(self) -> None:
        """4. CLI visual_diff.py pdf-diff --fail-on-diff --json 退出码（有差异返回 1，相同返回 0）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-pdf-cli-") as td:
            root = Path(td)
            base_pdf = _make_sample_pdf(root / "base.pdf", [{"lines": ["Title A", "Body A"]}])
            same_pdf = _make_sample_pdf(root / "same.pdf", [{"lines": ["Title A", "Body A"]}])
            diff_pdf = _make_sample_pdf(
                root / "diff.pdf",
                [{"lines": ["Title A", "Body Modified"], "block": ((40, 120, 260, 220), (0.72, 0.25, 0.15))}],
            )

            buf_diff = io.StringIO()
            with contextlib.redirect_stdout(buf_diff):
                rc_diff = visual_diff.main([
                    "pdf-diff", str(base_pdf), str(diff_pdf),
                    "--out-dir", str(root / "cli_diff"),
                    "--dpi", "110",
                    "--fail-on-diff", "--json",
                ])
            self.assertEqual(rc_diff, 1)
            payload_diff = json.loads(buf_diff.getvalue())
            self.assertFalse(payload_diff["ok"])
            self.assertEqual(payload_diff["summary"]["changed"], 1)

            buf_same = io.StringIO()
            with contextlib.redirect_stdout(buf_same):
                rc_same = visual_diff.main([
                    "pdf-diff", str(base_pdf), str(same_pdf),
                    "--out-dir", str(root / "cli_same"),
                    "--dpi", "110",
                    "--fail-on-diff", "--json",
                ])
            self.assertEqual(rc_same, 0)
            payload_same = json.loads(buf_same.getvalue())
            self.assertTrue(payload_same["ok"])
            self.assertEqual(payload_same["summary"]["identical"], 1)

    def _build_v4_demo_project(self, root: Path) -> tuple[Path, Path]:
        (root / "posters").mkdir(parents=True)
        (root / "brand").mkdir(parents=True)
        (root / "docs").mkdir(parents=True)
        (root / "audits").mkdir(parents=True)

        poster_img = root / "posters" / "hero_poster.png"
        arr = np.full((360, 540, 3), (242, 238, 230), dtype=np.uint8)
        arr[40:160, 40:500] = (184, 74, 39)
        arr[200:310, 40:300] = (31, 94, 81)
        Image.fromarray(arr, mode="RGB").save(poster_img)

        qr_svg.generate_qr_svg("https://example.org/v5190", root / "brand" / "brand_qr.svg", palette_name="warm-editorial")
        (root / "docs" / "summary_v5190.pdf").write_bytes(b"%PDF-1.7\n%demo\n")
        (root / "audits" / "audit_ok.json").write_text(
            json.dumps({"ok": True, "error_count": 0, "warning_count": 0, "issues": []}, ensure_ascii=False),
            encoding="utf-8",
        )

        ann_file = root / "review_annotations.json"
        ann_payload = {
            "schema": "yf-design-review-annotations/v1",
            "board_title": "历史审阅看板",
            "exported_at": "2026-12-27T08:00:00Z",
            "annotations": [
                {
                    "id": "ann-seed-1",
                    "asset": "posters/hero_poster.png",
                    "x_pct": 25.5,
                    "y_pct": 33.25,
                    "severity": "P0",
                    "comment": "主标题字号偏小，需提高对比度并右移 8px。",
                    "resolved": False,
                    "created_at": "2026-12-27T08:00:00Z",
                },
                {
                    "id": "ann-seed-2",
                    "asset": "posters/hero_poster.png",
                    "x_pct": 72.0,
                    "y_pct": 68.5,
                    "severity": "P2",
                    "comment": "右下角留白可略微收紧。",
                    "resolved": True,
                    "created_at": "2026-12-27T08:05:00Z",
                },
            ],
        }
        ann_file.write_text(json.dumps(ann_payload, ensure_ascii=False, indent=2), encoding="utf-8")
        return poster_img, ann_file

    def test_05_review_board_v4_preload_annotations_and_api(self) -> None:
        """5. review_board v4 预加载 review_annotations.json，返回 version=v4/annotations_count 并完整内嵌 window.__yfReviewBoard。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-rb-preload-") as td:
            root = Path(td)
            _, ann_file = self._build_v4_demo_project(root)
            review_html = root / "review.html"

            res = review_board.build_review_board(
                root,
                review_html,
                title="yf-design v5.19.0 图钉批注审阅看板 v4",
                palette_name="warm-editorial",
                annotations_file=ann_file,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["version"], "v4")
            self.assertEqual(res["annotations_count"], 2)
            # 保持既有字段完全兼容
            for key in ("output", "project_dir", "title", "palette", "counts", "items"):
                self.assertIn(key, res)

            html_text = review_html.read_text(encoding="utf-8")
            self.assertIn("window.__yfReviewBoard", html_text)
            self.assertIn("yf-seed-annotations", html_text)
            self.assertIn("主标题字号偏小", html_text)
            self.assertIn("导出 review_annotations.json", html_text)
            self.assertIn("复制 AI 返工摘要", html_text)

    def test_06_review_board_v4_playwright_pin_canvas_and_export_schema(self) -> None:
        """6. Playwright 真浏览器交互：打开灯箱 -> 开启图钉批注 -> 点击画布落针添加 P0 批注 -> 校验 DOM 图钉与 exportJson() 完整 schema。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-rb-pw-") as td:
            root = Path(td)
            _, ann_file = self._build_v4_demo_project(root)
            review_html = root / "review.html"
            review_board.build_review_board(
                root,
                review_html,
                title="Playwright 图钉交互测试看板",
                palette_name="warm-editorial",
                annotations_file=ann_file,
            )

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, offline=True)
                try:
                    page.goto(review_html.resolve().as_uri(), wait_until="load")

                    # 预加载的 2 条批注已在页面清单与卡片徽标中渲染
                    initial_count = page.evaluate("() => window.__yfReviewBoard.getAnnotations().length")
                    self.assertEqual(initial_count, 2)
                    self.assertEqual(page.locator("#ann-list .ann-row").count(), 2)

                    # 打开 hero_poster.png 的灯箱
                    page.click('.visual-trigger[data-rel="posters/hero_poster.png"]')
                    self.assertTrue(page.evaluate("() => document.getElementById('lightbox').open"))
                    self.assertEqual(page.locator("#lightbox-pin-layer .pin-dot").count(), 2)

                    # 开启图钉批注模式
                    page.click("#btn-annotate-mode")
                    self.assertEqual(page.get_attribute("#btn-annotate-mode", "aria-pressed"), "true")

                    # 在预览图画布中点偏左上位置点击落针
                    box = page.locator("#lightbox-img").bounding_box()
                    self.assertIsNotNone(box)
                    assert box is not None
                    page.mouse.click(box["x"] + box["width"] * 0.4, box["y"] + box["height"] * 0.6)

                    # 内联无障碍表单弹出，填写 P0 严重度与修改意见并保存
                    self.assertFalse(page.evaluate("() => document.getElementById('pin-form').hidden"))
                    page.select_option("#pin-severity", "P0")
                    page.fill("#pin-comment", "按钮圆角与卡片边框不对齐，请改为 10px。")
                    page.click("#pin-save-btn")

                    # DOM 图钉与清单即时新增为 3 条
                    self.assertEqual(page.locator("#lightbox-pin-layer .pin-dot").count(), 3)
                    self.assertEqual(page.locator("#ann-list .ann-row").count(), 3)

                    exported = page.evaluate("() => window.__yfReviewBoard.exportJson()")
                    self.assertEqual(exported["schema"], "yf-design-review-annotations/v1")
                    self.assertEqual(exported["board_title"], "Playwright 图钉交互测试看板")
                    self.assertIn("exported_at", exported)
                    self.assertEqual(len(exported["annotations"]), 3)

                    newest = exported["annotations"][-1]
                    self.assertEqual(newest["asset"], "posters/hero_poster.png")
                    self.assertEqual(newest["severity"], "P0")
                    self.assertEqual(newest["comment"], "按钮圆角与卡片边框不对齐，请改为 10px。")
                    self.assertFalse(newest["resolved"])
                    self.assertGreaterEqual(newest["x_pct"], 30.0)
                    self.assertLessEqual(newest["x_pct"], 50.0)
                    self.assertGreaterEqual(newest["y_pct"], 50.0)
                    self.assertLessEqual(newest["y_pct"], 70.0)
                    self.assertIn("created_at", newest)
                finally:
                    page.close()

    def test_07_review_board_v4_with_annotations_dual_mode_ui_audit(self) -> None:
        """7. 含预加载批注的 review.html 通过静态+双模式真浏览器 ui_audit（0E/0W、APCA OK、R17-R20 全绿、320px 零溢出）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5190-rb-ui-") as td:
            root = Path(td)
            _, ann_file = self._build_v4_demo_project(root)
            review_html = root / "review.html"
            review_board.build_review_board(
                root,
                review_html,
                title="yf-design v5.19.0 审阅看板双模式无障碍验收",
                palette_name="warm-editorial",
                annotations_file=ann_file,
            )

            static_res = ui_audit.audit_paths([review_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            rendered = ui_audit.audit_rendered_html(review_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            metrics = rendered["metrics"]
            self.assertTrue(metrics.get("apca_body_ok"), metrics)
            self.assertTrue(metrics.get("dark_mode_responded"), metrics)
            self.assertTrue(metrics.get("a11y_heading_ok"), metrics)
            self.assertTrue(metrics.get("a11y_landmark_ok"), metrics)
            self.assertTrue(metrics.get("a11y_form_img_ok"), metrics)
            mobile_key = next((k for k in metrics if "320" in k and not k.endswith("-dark")), None)
            self.assertIsNotNone(mobile_key, list(metrics.keys()))
            self.assertLessEqual(metrics[mobile_key].get("overflowX", 0), 2, metrics[mobile_key])


class V5190BrandMotionAndPackageTests(unittest.TestCase):
    def test_08_brand_motion_all_presets_svg_gif_apng_and_strip(self) -> None:
        """8. 动态品牌微标：验证 reveal / pulse / orbit 三预设 SVG 合法 XML + @keyframes + prefers-reduced-motion、GIF/APNG 动画帧与 6 帧审阅带。"""
        import xml.etree.ElementTree as ET
        import brand_guide

        self.assertEqual(brand_guide.MOTION_PRESETS, ("reveal", "pulse", "orbit"))

        with tempfile.TemporaryDirectory(prefix="yf-v5190-motion-") as td:
            root = Path(td)
            for preset in brand_guide.MOTION_PRESETS:
                out_dir = root / f"motion_{preset}"
                res = brand_guide.build_brand_motion(
                    "清岚工作室",
                    out_dir,
                    style="golden-spiral",
                    palette_name="warm-editorial",
                    subtitle="STUDIO",
                    size_px=320,
                    fps=16,
                    duration_sec=1.5,
                    preset=preset,
                )
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["preset"], preset)
                self.assertEqual(res["size"], [320, 320])
                self.assertEqual(res["fps"], 16)
                self.assertGreaterEqual(res["frame_count"], 24)

                svg_path = Path(res["svg"])
                self.assertTrue(svg_path.is_file())
                svg_text = svg_path.read_text(encoding="utf-8")
                ET.fromstring(svg_text)
                self.assertIn("@keyframes", svg_text)
                self.assertIn("prefers-reduced-motion", svg_text)

                gif_path = Path(res["gif"])
                apng_path = Path(res["apng"])
                strip_path = Path(res["keyframes_strip"])
                self.assertTrue(gif_path.is_file())
                self.assertTrue(apng_path.is_file())
                self.assertTrue(strip_path.is_file())

                with Image.open(gif_path) as im_gif:
                    self.assertTrue(getattr(im_gif, "is_animated", False))
                    self.assertGreaterEqual(getattr(im_gif, "n_frames", 1), 24)
                    self.assertEqual(im_gif.size, (320, 320))

                with Image.open(apng_path) as im_apng:
                    self.assertTrue(getattr(im_apng, "is_animated", False))
                    self.assertGreaterEqual(getattr(im_apng, "n_frames", 1), 24)
                    self.assertEqual(im_apng.size, (320, 320))

                with Image.open(strip_path) as im_strip:
                    sw, sh = im_strip.size
                    self.assertGreater(sw, sh * 3)
                    arr = np.asarray(im_strip.convert("RGB"), dtype=np.float32)
                    self.assertGreater(float(np.std(arr)), 5.0)

    def test_09_brand_motion_invalid_parameters_raise_value_error(self) -> None:
        """9. 动态品牌微标参数校验：非法 preset/style/size_px/fps/duration_sec 均抛 ValueError。"""
        import brand_guide

        with tempfile.TemporaryDirectory(prefix="yf-v5190-motion-err-") as td:
            out_dir = Path(td) / "bad"
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, preset="bounce")
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, style="nonexistent-mark")
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, size_px=64)
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, size_px=2048)
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, fps=5)
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, duration_sec=0.2)
            with self.assertRaises(ValueError):
                brand_guide.build_brand_motion("Demo", out_dir, duration_sec=9.0)

    def test_10_brand_release_package_full_matrix_sha256_and_zip_integrity(self) -> None:
        """10. 企业级一键品牌发行打包器：端到端全量 8 大交付目录、BRAND_README.md、SHA256SUMS.txt 逐行真实哈希与 ZIP 完整性校验。"""
        import hashlib
        import zipfile
        import brand_guide

        with tempfile.TemporaryDirectory(prefix="yf-v5190-pkg-") as td:
            root = Path(td)
            res = brand_guide.build_brand_release_package(
                "清岚设计",
                root,
                style="golden-spiral",
                palette_name="warm-editorial",
                subtitle="Visual Identity Lab",
                tagline="以几何秩序与感知均匀色彩构筑长期品牌资产",
                motion_preset="pulse",
            )
            self.assertTrue(res["ok"], res)
            release_dir = Path(res["release_dir"])
            zip_path = Path(res["zip"])
            readme_path = Path(res["readme"])
            sums_path = Path(res["sha256sums"])

            self.assertTrue(release_dir.is_dir())
            self.assertTrue(zip_path.is_file())
            self.assertTrue(readme_path.is_file())
            self.assertTrue(sums_path.is_file())
            self.assertGreater(res["zip_bytes"], 10000)
            self.assertGreater(res["file_count"], 20)

            expected_dirs = (
                "01_logo_suite",
                "02_icon_pack",
                "03_qr_branded",
                "04_brand_motion",
                "05_vi_guidelines",
                "06_collateral",
                "07_brand_deck",
                "08_brand_portal",
            )
            for d_name in expected_dirs:
                d_path = release_dir / d_name
                self.assertTrue(d_path.is_dir(), f"缺失交付目录：{d_name}")
                self.assertTrue(any(p.is_file() for p in d_path.rglob("*")), f"交付目录为空：{d_name}")

            readme_text = readme_path.read_text(encoding="utf-8")
            self.assertIn("清岚设计", readme_text)
            self.assertIn("OKLCH", readme_text)
            self.assertIn("CMYK", readme_text)
            self.assertIn("SHA256SUMS.txt", readme_text)

            # 逐行校验 SHA256SUMS.txt 与磁盘真实文件 100% 一致
            sum_lines = [ln for ln in sums_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertGreaterEqual(len(sum_lines), 20)
            for ln in sum_lines:
                digest, rel_posix = ln.split("  ", 1)
                self.assertEqual(len(digest), 64)
                target = release_dir / Path(rel_posix)
                self.assertTrue(target.is_file(), f"清单指向缺失文件：{rel_posix}")
                actual = hashlib.sha256(target.read_bytes()).hexdigest()
                self.assertEqual(digest, actual, f"哈希不匹配：{rel_posix}")

            # 校验 ZIP 可打开、testzip() is None 且包含关键交付物
            self.assertEqual(res["zip_sha256"], hashlib.sha256(zip_path.read_bytes()).hexdigest())
            with zipfile.ZipFile(zip_path, "r") as zf:
                self.assertIsNone(zf.testzip())
                names = set(zf.namelist())
                self.assertIn("BRAND_README.md", names)
                self.assertIn("SHA256SUMS.txt", names)
                self.assertTrue(any(n.endswith(".pptx") for n in names), names)
                self.assertTrue(any(n.endswith("index.html") for n in names), names)
                self.assertTrue(any(n.endswith("brand-motion.svg") for n in names), names)

    def test_11_cli_motion_json_exit_zero(self) -> None:
        """11. CLI brand_guide.py motion --json 端到端退出码 0 并输出合法 JSON。"""
        import brand_guide

        with tempfile.TemporaryDirectory(prefix="yf-v5190-cli-motion-") as td:
            out_dir = Path(td) / "cli_motion"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = brand_guide.main([
                    "motion",
                    "--brand", "清岚设计",
                    "--out-dir", str(out_dir),
                    "--preset", "orbit",
                    "--size-px", "256",
                    "--fps", "16",
                    "--duration-sec", "1.5",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["preset"], "orbit")
            self.assertTrue(Path(payload["svg"]).is_file())
            self.assertTrue(Path(payload["gif"]).is_file())
            self.assertTrue(Path(payload["apng"]).is_file())

    def test_12_cli_package_json_exit_zero(self) -> None:
        """12. CLI brand_guide.py package --json 端到端退出码 0 并产出可校验 ZIP。"""
        import zipfile
        import brand_guide

        with tempfile.TemporaryDirectory(prefix="yf-v5190-cli-pkg-") as td:
            out_dir = Path(td) / "cli_pkg"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = brand_guide.main([
                    "package",
                    "--brand", "清岚设计",
                    "--out-dir", str(out_dir),
                    "--zip-name", "qinglan-brand.zip",
                    "--no-deck",
                    "--no-portal",
                    "--no-guidelines-pdf",
                    "--no-collateral",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            zip_path = Path(payload["zip"])
            self.assertEqual(zip_path.name, "qinglan-brand.zip")
            self.assertTrue(zip_path.is_file())
            with zipfile.ZipFile(zip_path, "r") as zf:
                self.assertIsNone(zf.testzip())
                self.assertIn("BRAND_README.md", zf.namelist())
                self.assertIn("SHA256SUMS.txt", zf.namelist())

    def test_13_brand_guide_ast_decoupling_no_poster_or_thesis_audit(self) -> None:
        """13. AST 解耦红线：brand_guide.py 全文（含局部函数）绝对禁止导入 poster 或 thesis_audit。"""
        import ast

        src = (SCRIPTS / "brand_guide.py").read_text(encoding="utf-8")
        tree = ast.parse(src, filename="brand_guide.py")
        forbidden = {"poster", "thesis_audit"}
        violations: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    if root_mod in forbidden:
                        violations.append(f"L{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    root_mod = node.module.split(".")[0]
                    if root_mod in forbidden:
                        violations.append(f"L{node.lineno}: from {node.module} import ...")
        self.assertEqual(violations, [], f"违反 AST 解耦红线：{violations}")


if __name__ == "__main__":
    unittest.main()
