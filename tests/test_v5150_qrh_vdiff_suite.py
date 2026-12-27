"""yf-design v5.15.0 模块三 M1 验收测试：ISO EC-Q/H 品牌嵌标二维码 & 目录级视觉回归测试套件。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import cv2
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser  # noqa: E402
import brand_kit  # noqa: E402
import project_bundle  # noqa: E402
import qr_svg  # noqa: E402
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


def _render_matrix_gray(matrix: list[list[bool]], *, quiet_zone: int = 4, scale: int = 8) -> np.ndarray:
    n = len(matrix)
    total = n + 2 * quiet_zone
    grid = np.full((total, total), 255, dtype=np.uint8)
    for r, row in enumerate(matrix):
        for c, cell in enumerate(row):
            if cell:
                grid[r + quiet_zone, c + quiet_zone] = 0
    return np.repeat(np.repeat(grid, scale, axis=0), scale, axis=1)


def _rasterize_svgs_with_playwright(svg_paths: list[Path], out_dir: Path) -> list[Path]:
    """用真实 Chromium 浏览器将矢量 SVG 光栅化为高分辨率 PNG，用于真实 OpenCV 扫码解码验证。"""
    png_paths: list[Path] = []
    with open_browser() as browser:
        ctx = browser.new_context(viewport={"width": 640, "height": 640}, device_scale_factor=2)
        page = ctx.new_page()
        try:
            for idx, svg_p in enumerate(svg_paths):
                raw_svg = svg_p.read_text(encoding="utf-8")
                doc = (
                    "<!DOCTYPE html><html><head><meta charset='utf-8'>"
                    "<style>html,body{margin:0;padding:0;width:640px;height:640px;background:#FFFFFF;"
                    "display:flex;align-items:center;justify-content:center;}"
                    "svg{width:560px;height:560px;display:block;}</style></head>"
                    f"<body>{raw_svg}</body></html>"
                )
                page.set_content(doc, wait_until="load")
                out_png = out_dir / f"qr_raster_{idx:02d}.png"
                page.screenshot(path=str(out_png))
                png_paths.append(out_png)
        finally:
            page.close()
            ctx.close()
    return png_paths


class V5150QrHAndVdiffSuiteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.detector = cv2.QRCodeDetector()

    def test_01_qr_v1_to_v10_ec_q_and_h_real_decode(self) -> None:
        """1. 遍历 Version 1–10 的 Q 与 H 纠错编码（含短/中/长与 UTF-8 数据），OpenCV 真扫码 100% 解码还原。"""
        # 校验全部 40 项 _VERSION_SPECS 总码字数在同版本 L/M/Q/H 下严格一致
        self.assertEqual(len(qr_svg._VERSION_SPECS), 40)
        for v in range(1, 11):
            totals = set()
            for ec in ("L", "M", "Q", "H"):
                td, ec_blk, g1_b, g1_d, g2_b, g2_d = qr_svg._VERSION_SPECS[(v, ec)]
                self.assertEqual(g1_b * g1_d + g2_b * g2_d, td, f"V{v}-{ec} 数据块总和不匹配")
                totals.add(td + ec_blk * (g1_b + g2_b))
            self.assertEqual(len(totals), 1, f"V{v} 四个 EC 等级总码字数不一致：{totals}")

        # 非法纠错等级应抛出 ValueError
        with self.assertRaises(ValueError):
            qr_svg.encode_qr_matrix("hello", ec_level="X")

        # 精确覆盖 V1–V10 × (Q, H) 共 20 组编码与 OpenCV 真解码
        alphabet = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ-_"
        for ec in ("Q", "H"):
            for v in range(1, 11):
                cap = qr_svg._max_byte_capacity(v, ec)
                prev_cap = qr_svg._max_byte_capacity(v - 1, ec) if v > 1 else 0
                target_len = min(cap, max(prev_cap + 1, cap - 1))
                prefix = "清禾:" if target_len >= 10 else ""
                prefix_bytes = len(prefix.encode("utf-8"))
                need = target_len - prefix_bytes
                suffix = "".join(alphabet[(i * 7 + v * 3) % len(alphabet)] for i in range(need))
                payload = prefix + suffix
                matrix, got_v = qr_svg.encode_qr_matrix(payload, ec_level=ec)
                self.assertEqual(got_v, v, f"EC={ec}, len={len(payload.encode('utf-8'))} 期望 V{v} 实际 V{got_v}")
                n = 17 + 4 * v
                self.assertEqual(len(matrix), n)
                qz, scale = 4, 10
                img = _render_matrix_gray(matrix, quiet_zone=qz, scale=scale)
                decoded, pts, _ = self.detector.detectAndDecode(img)
                if pts is None or not decoded:
                    x0, y0 = float(qz * scale), float(qz * scale)
                    x1, y1 = float((qz + n) * scale - 1), float((qz + n) * scale - 1)
                    bbox = np.array([[[x0, y0], [x1, y0], [x1, y1], [x0, y1]]], dtype=np.float32)
                    decoded, _ = self.detector.decode(img, bbox)
                self.assertEqual(decoded, payload, f"V{v}-{ec} 解码内容不一致")

        # min_version 参数校验
        _, forced_v = qr_svg.encode_qr_matrix("HI", "H", min_version=4)
        self.assertEqual(forced_v, 4)

    def test_02_qr_center_brand_logo_styles_and_real_cv2_decode(self) -> None:
        """2. 中心品牌徽标嵌码（4 风格 × 多色板）：自动升档 EC-H、遮挡占比 <= 0.14 且 Playwright+OpenCV 真扫码 100% 精准还原。"""
        cases = [
            ("golden-spiral", "warm-editorial", "清禾工坊", "https://qinghe-studio.cn/v5150/golden"),
            ("seal-stamp", "celadon-craft", "砚青印社", "https://yanqing-press.cn/seal-2026"),
            ("interlock-knot", "cobalt-press", "星轨织造", "https://xinggui-design.cn/knot?ref=ec_h"),
            ("bauhaus-grid", "botanical-night", "包豪斯", "https://bauhaus-lab.cn/grid-night"),
        ]
        with tempfile.TemporaryDirectory(prefix="yf-v5150-qr-logo-") as td:
            root = Path(td)
            svg_paths: list[Path] = []
            urls: list[str] = []
            for idx, (style, pal, brand, url) in enumerate(cases):
                out_svg = root / f"qr_{idx}_{style}.svg"
                res = qr_svg.generate_qr_svg(
                    url,
                    out_svg,
                    palette_name=pal,
                    ec_level="M",
                    logo_style=style,
                    logo_brand=brand,
                    logo_ratio=0.22,
                )
                self.assertTrue(res["ok"], res)
                self.assertEqual(res["ec_level"], "H", f"{style} 应自动升级为 EC-H")
                self.assertGreaterEqual(res["version"], 4, f"{style} 应强制 >= V4")
                self.assertTrue(res["logo_embedded"])
                self.assertEqual(res["logo_style"], style)
                self.assertGreater(res["logo_area_ratio"], 0.0)
                self.assertLessEqual(res["logo_area_ratio"], 0.14)
                self.assertTrue(any("ec_upgraded_for_logo" in w for w in res["warnings"]), res["warnings"])
                svg_text = out_svg.read_text(encoding="utf-8")
                self.assertIn('id="qr-center-logo"', svg_text)
                svg_paths.append(out_svg)
                urls.append(url)

            png_paths = _rasterize_svgs_with_playwright(svg_paths, root)
            for url, png_p in zip(urls, png_paths):
                bgr = cv2.imread(str(png_p))
                self.assertIsNotNone(bgr)
                decoded, pts, _ = self.detector.detectAndDecode(bgr)
                self.assertIsNotNone(pts, f"OpenCV 未能定位嵌标 QR：{png_p.name}")
                self.assertEqual(decoded, url, f"嵌标 QR 解码失真：{png_p.name}")

    def test_03_cli_qr_svg_and_brand_kit_generate_qr_e2e(self) -> None:
        """3. CLI qr_svg.py 与 brand_kit.py generate-qr --ec H --logo-style 端到端验证。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-qr-cli-") as td:
            root = Path(td)
            svg1 = root / "cli_qr_svg.svg"
            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                rc1 = qr_svg.main([
                    "https://qinghe-studio.cn/cli-qr",
                    "--out", str(svg1),
                    "--ec", "H",
                    "--logo-style", "golden-spiral",
                    "--logo-brand", "清禾",
                    "--logo-ratio", "0.22",
                    "--json",
                ])
            self.assertEqual(rc1, 0)
            p1 = json.loads(buf1.getvalue())
            self.assertTrue(p1["ok"])
            self.assertEqual(p1["ec_level"], "H")
            self.assertTrue(p1["logo_embedded"])
            self.assertEqual(p1["logo_style"], "golden-spiral")
            self.assertTrue(svg1.is_file())

            svg2 = root / "cli_brand_qr.svg"
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = brand_kit.main([
                    "generate-qr",
                    "https://qinghe-studio.cn/brand-qr",
                    "--out", str(svg2),
                    "--ec", "H",
                    "--logo-style", "seal-stamp",
                    "--logo-brand", "砚青",
                    "--logo-ratio", "0.20",
                ])
            self.assertEqual(rc2, 0)
            p2 = json.loads(buf2.getvalue())
            self.assertTrue(p2["ok"])
            self.assertEqual(p2["ec_level"], "H")
            self.assertTrue(p2["logo_embedded"])
            self.assertEqual(p2["logo_style"], "seal-stamp")
            self.assertTrue(svg2.is_file())

    def _build_mixed_dirs(self, root: Path) -> tuple[Path, Path]:
        base = root / "baseline"
        curr = root / "current"
        (base / "sub").mkdir(parents=True)
        (curr / "sub").mkdir(parents=True)
        # 隐藏目录与 _tmp 应被自动忽略
        (base / ".hidden").mkdir(parents=True)
        (curr / "_tmp").mkdir(parents=True)
        Image.new("RGB", (120, 90), (20, 20, 20)).save(base / ".hidden" / "skip.png")
        Image.new("RGB", (120, 90), (20, 20, 20)).save(curr / "_tmp" / "skip.png")

        # 2 PASS
        img_p1 = Image.new("RGB", (240, 160), (242, 238, 230))
        img_p1.save(base / "hero_cover.png")
        img_p1.save(curr / "hero_cover.png")

        img_p2 = Image.new("RGB", (240, 160), (31, 94, 81))
        img_p2.save(base / "sub" / "chart_01.png")
        img_p2.save(curr / "sub" / "chart_01.png")

        # 1 FAIL
        arr_f = np.full((180, 260, 3), (240, 236, 228), dtype=np.uint8)
        Image.fromarray(arr_f, mode="RGB").save(base / "sub" / "card_regression_long_filename_v5150.png")
        arr_f2 = arr_f.copy()
        arr_f2[30:150, 40:220] = (184, 74, 39)
        Image.fromarray(arr_f2, mode="RGB").save(curr / "sub" / "card_regression_long_filename_v5150.png")

        # 1 ADDED
        Image.new("RGB", (200, 140), (184, 74, 39)).save(curr / "new_banner.png")

        # 1 MISSING
        Image.new("RGB", (200, 140), (60, 80, 110)).save(base / "removed_poster.png")
        return base, curr

    def test_04_compare_directories_mixed_classification(self) -> None:
        """4. compare_directories 混合目录（2 PASS + 1 FAIL + 1 ADDED + 1 MISSING）精准分类并输出热力图与报告。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-vdiff-mix-") as td:
            root = Path(td)
            base, curr = self._build_mixed_dirs(root)
            out_dir = root / "report_out"

            res = visual_diff.compare_directories(base, curr, out_dir, palette_name="warm-editorial")
            self.assertFalse(res["ok"], res)
            s = res["summary"]
            self.assertEqual(s["total"], 5)
            self.assertEqual(s["passed"], 2)
            self.assertEqual(s["failed"], 1)
            self.assertEqual(s["added"], 1)
            self.assertEqual(s["missing"], 1)
            self.assertLess(s["avg_ssim"], 1.0)
            self.assertEqual(res["updated_files"], [])

            status_map = {it["rel_path"]: it["status"] for it in res["items"]}
            self.assertEqual(status_map["hero_cover.png"], "PASS")
            self.assertEqual(status_map["sub/chart_01.png"], "PASS")
            self.assertEqual(status_map["sub/card_regression_long_filename_v5150.png"], "FAIL")
            self.assertEqual(status_map["new_banner.png"], "ADDED")
            self.assertEqual(status_map["removed_poster.png"], "MISSING")

            # 热力图与 JSON / HTML 报告均落盘有效
            self.assertTrue(Path(res["report_json"]).is_file())
            self.assertTrue(Path(res["report_html"]).is_file())
            for it in res["items"]:
                if it["status"] in ("PASS", "FAIL"):
                    self.assertTrue(Path(it["heatmap_path"]).is_file())

    def test_05_compare_directories_update_baseline_and_rerun(self) -> None:
        """5. update_baseline=True 刷新基线后复跑：FAIL 转为 PASS、ADDED 纳入基线，且不误删 MISSING。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-vdiff-upd-") as td:
            root = Path(td)
            base, curr = self._build_mixed_dirs(root)
            out1 = root / "out1"
            res1 = visual_diff.compare_directories(base, curr, out1, update_baseline=True)
            self.assertIn("sub/card_regression_long_filename_v5150.png", res1["updated_files"])
            self.assertIn("new_banner.png", res1["updated_files"])
            # 不删除 MISSING 文件
            self.assertTrue((base / "removed_poster.png").is_file())
            self.assertTrue((base / "new_banner.png").is_file())

            # 复跑验证 FAIL -> PASS、ADDED -> PASS
            out2 = root / "out2"
            res2 = visual_diff.compare_directories(base, curr, out2)
            s2 = res2["summary"]
            self.assertEqual(s2["passed"], 4)
            self.assertEqual(s2["failed"], 0)
            self.assertEqual(s2["added"], 0)
            self.assertEqual(s2["missing"], 1)

    def test_06_visual_regression_report_html_dual_mode_ui_audit(self) -> None:
        """6. visual_regression_report.html 实跑静态+双模式浏览器 ui_audit：0 Error/0 Warning、APCA OK、R17–R20 全绿、320px 零溢出。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-vdiff-ui-") as td:
            root = Path(td)
            base, curr = self._build_mixed_dirs(root)
            out_dir = root / "report_ui"
            res = visual_diff.compare_directories(base, curr, out_dir, palette_name="warm-editorial")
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
            # 320px 移动端零横向溢出
            mobile_key = next((k for k in metrics if "320" in k and not k.endswith("-dark")), None)
            self.assertIsNotNone(mobile_key, list(metrics.keys()))
            self.assertLessEqual(metrics[mobile_key].get("overflowX", 0), 2, metrics[mobile_key])

    def test_07_visual_diff_suite_cli_exit_codes(self) -> None:
        """7. visual_diff.py suite --fail-on-diff --json 命令行退出码验收（有 diff 返回 1，全 PASS 返回 0）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-suite-cli-") as td:
            root = Path(td)
            base = root / "base"
            curr_bad = root / "curr_bad"
            curr_ok = root / "curr_ok"
            base.mkdir()
            curr_bad.mkdir()
            curr_ok.mkdir()

            Image.new("RGB", (200, 140), (242, 238, 230)).save(base / "a.png")
            Image.new("RGB", (200, 140), (242, 238, 230)).save(curr_ok / "a.png")
            Image.new("RGB", (200, 140), (184, 74, 39)).save(curr_bad / "a.png")

            buf_fail = io.StringIO()
            with contextlib.redirect_stdout(buf_fail):
                rc_fail = visual_diff.main([
                    "suite", str(base), str(curr_bad),
                    "--out-dir", str(root / "out_fail"),
                    "--fail-on-diff", "--json",
                ])
            self.assertEqual(rc_fail, 1)
            data_fail = json.loads(buf_fail.getvalue())
            self.assertFalse(data_fail["ok"])
            self.assertEqual(data_fail["summary"]["failed"], 1)

            buf_ok = io.StringIO()
            with contextlib.redirect_stdout(buf_ok):
                rc_ok = visual_diff.main([
                    "suite", str(base), str(curr_ok),
                    "--out-dir", str(root / "out_ok"),
                    "--fail-on-diff", "--json",
                ])
            self.assertEqual(rc_ok, 0)
            data_ok = json.loads(buf_ok.getvalue())
            self.assertTrue(data_ok["ok"])
            self.assertEqual(data_ok["summary"]["passed"], 1)

    def test_08_project_bundle_preflight_baseline_dir_integration(self) -> None:
        """8. project_bundle.preflight_bundle(..., baseline_dir=...) 与 preflight --baseline-dir --strict 端到端集成验收。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5150-pre-vr-") as td:
            root = Path(td)
            base = root / "baseline"
            dist_ok = root / "dist_ok"
            dist_bad = root / "dist_bad"
            base.mkdir()
            dist_ok.mkdir()
            dist_bad.mkdir()

            Image.new("RGB", (320, 240), (184, 74, 39)).save(base / "hero.png")
            Image.new("RGB", (320, 240), (184, 74, 39)).save(dist_ok / "hero.png")
            Image.new("RGB", (320, 240), (31, 94, 81)).save(dist_bad / "hero.png")

            # 不传 baseline_dir：保持原 5 维门禁零变化
            res_plain = project_bundle.preflight_bundle(dist_ok, palette_name="warm-editorial", write_report=True)
            self.assertTrue(res_plain["ok"])
            self.assertNotIn("visual_regression", res_plain["checks"])

            # 传入 baseline_dir 无回归：PASS & 100 分
            res_ok = project_bundle.preflight_bundle(
                dist_ok, palette_name="warm-editorial", write_report=True, baseline_dir=base
            )
            self.assertTrue(res_ok["ok"], res_ok)
            self.assertEqual(res_ok["score"], 100)
            self.assertIn("visual_regression", res_ok["checks"])
            self.assertTrue(res_ok["checks"]["visual_regression"]["ok"])

            # 传入 baseline_dir 有像素破坏：阻断 FAIL 并扣分
            res_bad = project_bundle.preflight_bundle(
                dist_bad, palette_name="warm-editorial", write_report=True, baseline_dir=base
            )
            self.assertFalse(res_bad["ok"])
            self.assertLess(res_bad["score"], 100)
            self.assertTrue(any("[visual_regression]" in e for e in res_bad["blocking_errors"]), res_bad["blocking_errors"])

            # CLI --baseline-dir --strict 验证
            proc_ok = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "project_bundle.py"),
                    "preflight", str(dist_ok), "--baseline-dir", str(base), "--strict", "--json",
                ],
                capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stderr)

            proc_bad = subprocess.run(
                [
                    sys.executable, "-X", "utf8", str(SCRIPTS / "project_bundle.py"),
                    "preflight", str(dist_bad), "--baseline-dir", str(base), "--strict", "--json",
                ],
                capture_output=True, text=True, encoding="utf-8", timeout=60,
            )
            self.assertEqual(proc_bad.returncode, 1, proc_bad.stdout)
            bad_payload = json.loads(proc_bad.stdout)
            self.assertFalse(bad_payload["ok"])


if __name__ == "__main__":
    unittest.main()
