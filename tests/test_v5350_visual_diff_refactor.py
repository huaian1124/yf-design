"""yf-design v5.35.0 visual_diff 子包化重构与防退化验收测试。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import visual_diff


class VisualDiffRefactorTests(unittest.TestCase):
    """验证 visual_diff.py 瘦身、子包完整性、核心符号重导出与 v2 安全门禁语义。"""

    def test_01_facade_line_budget_and_subpackage_layout(self) -> None:
        facade_path = SCRIPTS_DIR / "visual_diff.py"
        lines = facade_path.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(
            len(lines),
            350,
            f"visual_diff.py 超出 350 行预算：当前 {len(lines)} 行",
        )

        subpkg_dir = SCRIPTS_DIR / "_visual_diff"
        for fname in ("__init__.py", "metrics.py", "report_html.py", "workflows.py"):
            self.assertTrue((subpkg_dir / fname).is_file(), f"缺少子包模块：{subpkg_dir / fname}")

    def test_02_core_symbols_and_constants_reexported(self) -> None:
        expected_symbols = (
            "SCRIPT_DIR",
            "_RASTER_EXTS",
            "_SKIP_DIR_NAMES",
            "_DIFF_MAGENTA_RGB",
            "_AA_AMBER_RGB",
            "_SILENCED_TEAL_RGB",
            "_PAD_CANVAS_RGB",
            "_NEIGHBOR_OFFSETS",
            "_load_rgb_image",
            "_align_images",
            "_compute_delta_e76",
            "_compute_luminance",
            "_compute_windowed_ssim",
            "_detect_aa_in_single_image",
            "_detect_antialiasing_mask",
            "_load_latin_font",
            "_format_diff_pct_label",
            "_parse_ignore_regions",
            "_parse_ignore_fingerprints",
            "_load_ignore_file_rules",
            "_rgb_slice_to_lab",
            "_compute_diff_fingerprints",
            "_render_heatmap_png",
            "compare_images",
            "_css_var_lines",
            "_render_regression_report_html",
            "_render_pdf_diff_report_html",
            "_format_run_axis_label",
            "_render_trend_svg",
            "_render_regression_history_html",
            "_scan_raster_tree",
            "_safe_item_slug",
            "compare_directories",
            "_extract_normalized_page_lines",
            "compare_pdfs",
            "build_regression_history",
            "approve_visual_baseline",
            "main",
        )
        for name in expected_symbols:
            self.assertTrue(hasattr(visual_diff, name), f"visual_diff 缺少重导出符号：{name}")

    def test_03_cli_help_exits_zero_without_psd_tools(self) -> None:
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "visual_diff.py"), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("compare", proc.stdout)
        self.assertIn("suite", proc.stdout)
        self.assertIn("pdf-diff", proc.stdout)
        self.assertIn("history", proc.stdout)
        self.assertIn("approve", proc.stdout)

    def test_04_compare_images_and_v2_color_fingerprint_blocks_recolor(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5350-vd-fp-") as td:
            root = Path(td)
            base_im = Image.new("RGB", (200, 200), (245, 243, 239))
            red_im = base_im.copy()
            ImageDraw.Draw(red_im).rectangle([40, 40, 120, 120], fill=(210, 40, 40))
            blue_im = base_im.copy()
            ImageDraw.Draw(blue_im).rectangle([40, 40, 120, 120], fill=(30, 80, 210))

            p_base = root / "base.png"
            p_red = root / "red.png"
            p_blue = root / "blue.png"
            base_im.save(p_base)
            red_im.save(p_red)
            blue_im.save(p_blue)

            r_red = visual_diff.compare_images(p_base, p_red)
            r_blue = visual_diff.compare_images(p_base, p_blue)
            self.assertFalse(r_red["passed"])
            self.assertFalse(r_blue["passed"])
            fp_red = r_red["active_fingerprints"][0]
            fp_blue = r_blue["active_fingerprints"][0]
            self.assertTrue(fp_red.startswith("v2:"))
            self.assertNotEqual(fp_red, fp_blue)

            # 同色复现红块可通过，但红块指纹严禁静默同位换色蓝块
            r_red_silenced = visual_diff.compare_images(
                p_base,
                p_red,
                ignore_fingerprints=[fp_red],
                out_heatmap=root / "hm_silenced.png",
            )
            self.assertTrue(r_red_silenced["passed"])
            self.assertTrue(r_red_silenced["silenced_by_fingerprint"])
            self.assertTrue((root / "hm_silenced.png").is_file())

            r_blue_blocked = visual_diff.compare_images(
                p_base,
                p_blue,
                ignore_fingerprints=[fp_red],
            )
            self.assertFalse(r_blue_blocked["passed"])
            self.assertEqual(r_blue_blocked["active_fingerprints"], [fp_blue])

    def test_05_full_mask_no_effective_region_blocked(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5350-vd-mask-") as td:
            root = Path(td)
            p_base = root / "base.png"
            p_chg = root / "chg.png"
            Image.new("RGB", (160, 120), (240, 240, 240)).save(p_base)
            Image.new("RGB", (160, 120), (20, 20, 20)).save(p_chg)

            res = visual_diff.compare_images(
                p_base,
                p_chg,
                ignore_regions=["0,0,160,120"],
                out_heatmap=root / "hm_full_mask.png",
            )
            self.assertFalse(res["ok"])
            self.assertFalse(res["passed"])
            self.assertTrue(res["no_effective_region"])
            self.assertEqual(res["effective_pixels"], 0)
            self.assertTrue((root / "hm_full_mask.png").is_file())

    def test_06_compare_directories_regression(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5350-vd-dir-") as td:
            root = Path(td)
            base_dir = root / "baseline"
            curr_dir = root / "current"
            out_dir = root / "report"
            base_dir.mkdir()
            curr_dir.mkdir()

            same_arr = np.full((80, 80, 3), 230, dtype=np.uint8)
            Image.fromarray(same_arr, mode="RGB").save(base_dir / "same.png")
            Image.fromarray(same_arr, mode="RGB").save(curr_dir / "same.png")

            changed_arr = same_arr.copy()
            changed_arr[10:60, 10:60] = (20, 120, 200)
            Image.fromarray(same_arr, mode="RGB").save(base_dir / "changed.png")
            Image.fromarray(changed_arr, mode="RGB").save(curr_dir / "changed.png")

            Image.fromarray(same_arr, mode="RGB").save(curr_dir / "added.png")

            res = visual_diff.compare_directories(base_dir, curr_dir, out_dir)
            self.assertFalse(res["ok"])
            self.assertEqual(res["summary"]["passed"], 1)
            self.assertEqual(res["summary"]["failed"], 1)
            self.assertEqual(res["summary"]["added"], 1)
            self.assertEqual(res["summary"]["missing"], 0)
            self.assertTrue(Path(res["report_html"]).is_file())
            self.assertTrue(Path(res["report_json"]).is_file())


if __name__ == "__main__":
    unittest.main()
