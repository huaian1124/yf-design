"""yf-design v5.11.0 M1 验收测试：感知视觉回归比对引擎 visual_diff.py + 审阅看板 v3（三视图切换 + SSIM/ΔE 徽章 + 文件名防折断）。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser  # noqa: E402
import qr_svg  # noqa: E402
import review_board  # noqa: E402
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


class V5110VisualDiffAndReviewV3Tests(unittest.TestCase):
    def test_01_identical_images_strict_pass_and_input_validation(self) -> None:
        """1. 完全相同图像严格返回 ok=True、ssim>=0.9999、diff_pixels==0、delta_e_max==0.0，且参数校验严谨。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-ident-") as td:
            root = Path(td)
            img_a = root / "a.png"
            img_b = root / "b.png"
            arr = np.zeros((160, 240, 3), dtype=np.uint8)
            arr[:, :120] = (244, 240, 232)
            arr[:, 120:] = (184, 74, 39)
            Image.fromarray(arr, mode="RGB").save(img_a)
            Image.fromarray(arr, mode="RGB").save(img_b)

            res = visual_diff.compare_images(img_a, img_b)
            self.assertTrue(res["ok"], res)
            self.assertGreaterEqual(res["ssim"], 0.9999)
            self.assertEqual(res["ssim"], 1.0)
            self.assertEqual(res["diff_pixels"], 0)
            self.assertEqual(res["aa_pixels"], 0)
            self.assertEqual(res["delta_e_max"], 0.0)
            self.assertEqual(res["delta_e_mean"], 0.0)
            self.assertEqual(res["diff_ratio"], 0.0)
            self.assertFalse(res["size_mismatch"])
            self.assertIsNone(res["heatmap_path"])

            # 非法文件与非法参数校验
            with self.assertRaises(FileNotFoundError):
                visual_diff.compare_images(root / "missing.png", img_b)
            with self.assertRaises(ValueError):
                visual_diff.compare_images(img_a, img_b, resize_mode="stretch")
            with self.assertRaises(ValueError):
                visual_diff.compare_images(img_a, img_b, delta_e_threshold=0.0)
            with self.assertRaises(ValueError):
                visual_diff.compare_images(img_a, img_b, max_diff_ratio=1.5)

    def test_02_significant_color_block_diff_and_heatmap_output(self) -> None:
        """2. 显著局部色块差异图像检出 diff_pixels>0、ok=False、ssim<0.99、delta_e_p95>0 并输出有效热力图 PNG。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-block-") as td:
            root = Path(td)
            before_p = root / "before.png"
            after_p = root / "after.png"
            hm_p = root / "diff_heatmap.png"

            base = np.full((240, 360, 3), (242, 239, 233), dtype=np.uint8)
            Image.fromarray(base, mode="RGB").save(before_p)

            changed = base.copy()
            # 植入大片醒目高对比色块（占面积 > 25%）
            changed[40:200, 60:280] = (184, 74, 39)
            Image.fromarray(changed, mode="RGB").save(after_p)

            res = visual_diff.compare_images(before_p, after_p, out_heatmap=hm_p, max_diff_ratio=0.01)
            self.assertFalse(res["ok"], res)
            self.assertGreater(res["diff_pixels"], 30000)
            self.assertLess(res["ssim"], 0.99)
            self.assertGreater(res["delta_e_p95"], 10.0)
            self.assertIsNotNone(res["heatmap_path"])
            self.assertTrue(hm_p.is_file() and hm_p.stat().st_size > 0)

            with Image.open(hm_p) as hm_img:
                self.assertEqual(hm_img.width, 360)
                # 底部拼接深色指标条后高度应严格大于原图高度
                self.assertGreater(hm_img.height, 240)

    def test_03_antialiasing_edge_filter_reduces_false_diffs(self) -> None:
        """3. 抗锯齿斜边微移 1px 时，ignore_antialiasing=True 识别出 aa_pixels>0 且硬差异低于 ignore_antialiasing=False。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-aa-") as td:
            root = Path(td)
            before_p = root / "aa_before.png"
            after_p = root / "aa_after.png"

            # 使用 4× 超采样绘制平滑抗锯齿斜边多边形，再水平微移 1px
            def _make_aa_diagonal(shift_x: int) -> Image.Image:
                scale = 4
                w, h = 240, 240
                hi = Image.new("RGB", (w * scale, h * scale), (245, 243, 238))
                draw = ImageDraw.Draw(hi)
                sx = shift_x * scale
                draw.polygon(
                    [(0, 0), (140 * scale + sx, 0), (60 * scale + sx, h * scale), (0, h * scale)],
                    fill=(28, 36, 48),
                )
                return hi.resize((w, h), Image.Resampling.LANCZOS)

            _make_aa_diagonal(0).save(before_p)
            _make_aa_diagonal(1).save(after_p)

            res_ignore_aa = visual_diff.compare_images(before_p, after_p, ignore_antialiasing=True)
            res_include_aa = visual_diff.compare_images(before_p, after_p, ignore_antialiasing=False)

            self.assertGreater(res_ignore_aa["aa_pixels"], 0, res_ignore_aa)
            self.assertLess(res_ignore_aa["diff_pixels"], res_include_aa["diff_pixels"])

    def test_04_size_mismatch_pad_and_resize_modes(self) -> None:
        """4. 尺寸不一致双模式（pad 与 resize）均返回 size_mismatch=True 并生成有效热力图。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-size-") as td:
            root = Path(td)
            b_p = root / "small.png"
            a_p = root / "large.png"
            hm_pad = root / "hm_pad.png"
            hm_resize = root / "hm_resize.png"

            Image.new("RGB", (200, 140), (236, 232, 224)).save(b_p)
            Image.new("RGB", (280, 180), (236, 232, 224)).save(a_p)

            res_pad = visual_diff.compare_images(b_p, a_p, out_heatmap=hm_pad, resize_mode="pad")
            res_resize = visual_diff.compare_images(b_p, a_p, out_heatmap=hm_resize, resize_mode="resize")

            for res, hm in ((res_pad, hm_pad), (res_resize, hm_resize)):
                self.assertTrue(res["size_mismatch"], res)
                self.assertEqual(res["before_size"], [200, 140])
                self.assertEqual(res["after_size"], [280, 180])
                self.assertTrue(hm.is_file() and hm.stat().st_size > 0)

            self.assertEqual(res_pad["total_pixels"], 280 * 180)
            self.assertEqual(res_resize["total_pixels"], 200 * 140)

    def test_05_cli_compare_json_and_fail_on_diff_exit_code(self) -> None:
        """5. visual_diff.py compare --json CLI 端到端测试与 --fail-on-diff 退出码校验。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-cli-") as td:
            root = Path(td)
            b_p = root / "b.png"
            a_same = root / "a_same.png"
            a_diff = root / "a_diff.png"
            hm_p = root / "cli_hm.png"

            Image.new("RGB", (180, 120), (240, 236, 228)).save(b_p)
            Image.new("RGB", (180, 120), (240, 236, 228)).save(a_same)
            Image.new("RGB", (180, 120), (31, 94, 81)).save(a_diff)

            # 相同图像开启 --fail-on-diff 应返回 0
            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = visual_diff.main(["compare", str(b_p), str(a_same), "--fail-on-diff", "--json"])
            self.assertEqual(rc_ok, 0)
            data_ok = json.loads(buf_ok.getvalue())
            self.assertTrue(data_ok["ok"])
            self.assertEqual(data_ok["ssim"], 1.0)

            # 显著差异开启 --fail-on-diff 应返回 1，并输出热力图
            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = visual_diff.main([
                    "compare",
                    str(b_p),
                    str(a_diff),
                    "--out-heatmap",
                    str(hm_p),
                    "--fail-on-diff",
                    "--json",
                ])
            self.assertEqual(rc_fail, 1)
            data_fail = json.loads(buf_fail.getvalue())
            self.assertFalse(data_fail["ok"])
            self.assertTrue(hm_p.is_file() and hm_p.stat().st_size > 0)

    def _build_v3_demo_board(self, root: Path) -> tuple[Path, dict]:
        (root / "brand").mkdir(parents=True)
        (root / "posters").mkdir(parents=True)
        (root / "ui_kit").mkdir(parents=True)
        (root / "docs").mkdir(parents=True)
        (root / "audits").mkdir(parents=True)

        before_img = root / "ui_kit" / "landing_before.png"
        after_img = root / "ui_kit" / "landing_after.png"
        arr_b = np.full((360, 560, 3), (235, 232, 226), dtype=np.uint8)
        arr_b[40:120, 40:520] = (140, 148, 160)
        arr_a = arr_b.copy()
        arr_a[40:120, 40:520] = (184, 74, 39)
        arr_a[160:300, 60:300] = (31, 94, 81)
        Image.fromarray(arr_b, mode="RGB").save(before_img)
        Image.fromarray(arr_a, mode="RGB").save(after_img)

        # 含中文与下划线长文件名用于验证 P2-C 卡片防折断
        long_poster = root / "posters" / "清禾数字工坊_2026年度发布会_主视觉海报定稿_最终交付版.png"
        Image.new("RGB", (480, 320), (184, 74, 39)).save(long_poster)
        qr_svg.generate_qr_svg("https://example.org/v5110", root / "brand" / "brand_qr.svg", palette_name="warm-editorial")
        (root / "docs" / "final_report_2026_v5110.pdf").write_bytes(b"%PDF-1.7\n%demo\n")
        (root / "audits" / "ui_audit_pass.json").write_text(
            json.dumps({"ok": True, "error_count": 0, "warning_count": 0, "issues": []}, ensure_ascii=False),
            encoding="utf-8",
        )

        review_html = root / "review.html"
        res = review_board.build_review_board(
            root,
            review_html,
            title="yf-design v5.11.0 视觉回归三视图审阅看板",
            palette_name="warm-editorial",
            comparisons=[
                {
                    "title": "首页视觉改版回归对比",
                    "before_img": str(before_img),
                    "after_img": str(after_img),
                    "before_label": "改版前",
                    "after_label": "改版后",
                    "caption": "引入高对比暖陶土主色与双栏信息架构后的视觉回归实测。",
                }
            ],
        )
        return review_html, res

    def test_06_review_board_v3_auto_diff_and_skip_visual_diffs_dir(self) -> None:
        """6. review_board v3 自动生成 _visual_diffs/*.png、渲染三视图按钮与 SSIM/ΔE 徽章，且不混入普通视觉画廊。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-rb-v3-") as td:
            root = Path(td)
            review_html, res = self._build_v3_demo_board(root)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["counts"]["comparisons"], 1)

            diff_dir = root / "_visual_diffs"
            diff_file = diff_dir / "compare_diff_00.png"
            self.assertTrue(diff_file.is_file() and diff_file.stat().st_size > 0)

            html_text = review_html.read_text(encoding="utf-8")
            self.assertIn("滑块对比", html_text)
            self.assertIn("差异热力图", html_text)
            self.assertIn("并排对照", html_text)
            self.assertIn("SSIM ", html_text)
            self.assertIn("ΔE P95 ", html_text)
            self.assertIn("_visual_diffs/compare_diff_00.png", html_text)
            self.assertIn('role="tablist"', html_text)

            # 二次扫描目录时 _visual_diffs 必须被 _should_skip_dir 过滤，不得混入普通视觉卡片区
            res2 = review_board.build_review_board(root, review_html, palette_name="warm-editorial")
            visual_paths = [it["rel_path"] for it in res2["items"]["visuals"]]
            self.assertFalse(any("_visual_diffs" in p for p in visual_paths), visual_paths)

    def test_07_review_board_v3_dual_mode_audit_and_playwright_three_view_switch(self) -> None:
        """7. review_board v3 静态+真浏览器双模式 0 Error/0 Warning 且 apca_body_ok=True，Playwright 实测三视图切换生效。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-pw-v3-") as td:
            review_html, _ = self._build_v3_demo_board(Path(td))

            static_res = ui_audit.audit_paths([review_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            rendered = ui_audit.audit_rendered_html(review_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            self.assertTrue(rendered["metrics"].get("apca_body_ok"), rendered["metrics"])
            self.assertTrue(rendered["metrics"].get("dark_mode_responded"), rendered["metrics"])

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, offline=True)
                try:
                    page.goto(review_html.resolve().as_uri(), wait_until="load")

                    # 默认激活「滑块对比」
                    self.assertEqual(page.get_attribute('.compare-tab[data-view="slider"]', "aria-selected"), "true")
                    self.assertFalse(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"slider\"]').hidden"))
                    self.assertTrue(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"diff\"]').hidden"))
                    self.assertTrue(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"side\"]').hidden"))

                    # 点击切换到「差异热力图」
                    page.click('.compare-tab[data-view="diff"]')
                    self.assertEqual(page.get_attribute('.compare-tab[data-view="diff"]', "aria-selected"), "true")
                    self.assertEqual(page.get_attribute('.compare-tab[data-view="slider"]', "aria-selected"), "false")
                    self.assertFalse(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"diff\"]').hidden"))
                    self.assertTrue(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"slider\"]').hidden"))

                    # 点击切换到「并排对照」
                    page.click('.compare-tab[data-view="side"]')
                    self.assertEqual(page.get_attribute('.compare-tab[data-view="side"]', "aria-selected"), "true")
                    self.assertFalse(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"side\"]').hidden"))
                    self.assertTrue(page.evaluate("() => document.querySelector('.compare-panel[data-panel=\"diff\"]').hidden"))
                finally:
                    page.close()

    def test_08_card_title_clamp_tooltip_and_explicit_diff_img_compat(self) -> None:
        """8. 卡片长文件名具备 2 行截断 + title 悬停提示，且显式传入 diff_img 时兼容保留并附带指标。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5110-p2c-") as td:
            root = Path(td)
            b_img = root / "before.png"
            a_img = root / "after.png"
            custom_diff = root / "custom_diff_map.png"
            Image.new("RGB", (320, 200), (220, 220, 220)).save(b_img)
            Image.new("RGB", (320, 200), (184, 74, 39)).save(a_img)
            Image.new("RGB", (320, 200), (232, 28, 107)).save(custom_diff)

            long_name = "清禾品牌视觉规范_2026_超长中英文混合文件名_final_v3.png"
            Image.new("RGB", (320, 200), (31, 94, 81)).save(root / long_name)

            out_html = root / "review.html"
            res = review_board.build_review_board(
                root,
                out_html,
                comparisons=[
                    {
                        "title": "自定义热力图兼容测试",
                        "before_img": str(b_img),
                        "after_img": str(a_img),
                        "diff_img": str(custom_diff),
                    }
                ],
            )
            self.assertTrue(res["ok"])
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("-webkit-line-clamp: 2", html_text)
            self.assertIn(f'title="{long_name}"', html_text)
            self.assertIn("custom_diff_map.png", html_text)
            self.assertTrue(review_board._should_skip_dir("_visual_diffs"))


if __name__ == "__main__":
    unittest.main()
