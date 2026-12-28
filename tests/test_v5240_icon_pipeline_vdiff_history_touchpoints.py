"""yf-design v5.24.0 模块三验收测试：SVG 图标工程化编译器 + 视觉回归历史治理与基线审批 + 品牌六大商业触点展示墙。"""
from __future__ import annotations

import ast
import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser  # noqa: E402
import brand_guide  # noqa: E402
import brand_kit  # noqa: E402
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


def _save_solid_png(path: Path, color: tuple[int, int, int], size: tuple[int, int] = (96, 72)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, color)
    img.save(path, format="PNG")
    return path


class V5240IconPipelineVdiffHistoryTouchpointsTests(unittest.TestCase):
    def test_01_icon_pipeline_builtin_24_outputs(self) -> None:
        """1. brand_kit.build_icon_pipeline 内置 24 枚标准图标全量编译产物与规范指标校验。"""
        self.assertEqual(len(brand_kit.BUILTIN_SYSTEM_ICONS), 24)
        with tempfile.TemporaryDirectory(prefix="yf-v5240-icons-") as td:
            out_dir = Path(td) / "icons_out"
            res = brand_kit.build_icon_pipeline(
                out_dir,
                brand_name="清禾设计",
                palette_name="warm-editorial",
                stroke_width=1.75,
                prefix="qh",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["icon_count"], 24)
            self.assertEqual(res["grid_compliance_rate"], 100.0)
            self.assertGreater(res["compression_pct"], 0.0)
            self.assertEqual(res["audit_warnings"], [])

            sprite = (out_dir / "sprite.svg").read_text(encoding="utf-8")
            self.assertIn('style="display:none"', sprite)
            self.assertIn('id="qh-home"', sprite)
            self.assertIn('id="qh-palette"', sprite)
            self.assertEqual(sprite.count("<symbol "), 24)

            svg_files = list((out_dir / "svg").glob("*.svg"))
            self.assertEqual(len(svg_files), 24)

            dts = (out_dir / "icons.d.ts").read_text(encoding="utf-8")
            self.assertIn("export type IconName =", dts)
            self.assertIn("'alert-triangle'", dts)
            self.assertIn("'sparkles'", dts)

            tsx = (out_dir / "Icon.tsx").read_text(encoding="utf-8")
            self.assertIn("aria-label", tsx)
            self.assertIn("aria-hidden", tsx)
            self.assertIn("strokeWidth", tsx)
            self.assertIn("#qh-${name}", tsx)

            vue = (out_dir / "Icon.vue").read_text(encoding="utf-8")
            self.assertIn('<script setup lang="ts">', vue)
            self.assertIn("defineProps<Props>()", vue)
            self.assertIn("#qh-${props.name}", vue)

            manifest = json.loads((out_dir / "icons_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["icon_count"], 24)
            self.assertEqual(len(manifest["icons"]), 24)
            self.assertTrue((out_dir / "icons-catalog.html").is_file())

    def test_02_icon_pipeline_custom_dir_security_sanitization(self) -> None:
        """2. 自定义 SVG 目录输入：剥离 <script>/on* 危险属性与元数据、归一化 viewBox/currentColor 并记录偏离告警。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-icons-custom-") as td:
            root = Path(td)
            src_dir = root / "raw_svgs"
            src_dir.mkdir()
            (src_dir / "unsafe_badge.svg").write_text(
                '<!-- editor comment -->\n'
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" onload="alert(1)" stroke="#FF0000" stroke-width="3">\n'
                '  <metadata>Adobe Illustrator</metadata>\n'
                '  <title>Unsafe</title>\n'
                '  <desc>Should be removed</desc>\n'
                '  <script>window.pwned = true;</script>\n'
                '  <path d="M4 12h16" stroke="#123456" onclick="evil()"/>\n'
                '</svg>\n',
                encoding="utf-8",
            )
            (src_dir / "clean_dot.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75">'
                '<circle cx="12" cy="12" r="6"/></svg>',
                encoding="utf-8",
            )

            out_dir = root / "compiled"
            res = brand_kit.build_icon_pipeline(out_dir, src_dir=src_dir, prefix="sec")
            self.assertEqual(res["icon_count"], 2)
            self.assertEqual(res["grid_compliance_rate"], 50.0)
            self.assertTrue(len(res["audit_warnings"]) >= 3, res["audit_warnings"])

            cleaned = (out_dir / "svg" / "unsafe_badge.svg").read_text(encoding="utf-8")
            self.assertNotIn("<script", cleaned.lower())
            self.assertNotIn("onclick", cleaned.lower())
            self.assertNotIn("onload", cleaned.lower())
            self.assertNotIn("<metadata", cleaned.lower())
            self.assertNotIn("#FF0000", cleaned)
            self.assertNotIn("#123456", cleaned)
            self.assertIn('viewBox="0 0 24 24"', cleaned)
            self.assertIn('stroke="currentColor"', cleaned)

    def test_03_icon_catalog_html_dual_mode_ui_audit_and_320px(self) -> None:
        """3. icons-catalog.html 通过静态与真浏览器浅/深双模式 ui_audit（0E/0W + 320px 零溢出）及交互过滤校验。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-icons-ui-") as td:
            out_dir = Path(td) / "catalog"
            res = brand_kit.build_icon_pipeline(out_dir, brand_name="素砚系统", palette_name="celadon-craft")
            cat_html = Path(res["files"]["catalog_html"])

            static_res = ui_audit.audit_paths([cat_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            rendered = ui_audit.audit_rendered_html(cat_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            metrics = rendered["metrics"]
            self.assertTrue(metrics.get("apca_body_ok"), metrics)
            self.assertTrue(metrics.get("dark_mode_responded"), metrics)
            mobile_key = next((k for k in metrics if "320" in k and not k.endswith("-dark")), None)
            self.assertIsNotNone(mobile_key, list(metrics.keys()))
            self.assertLessEqual(metrics[mobile_key].get("overflowX", 0), 2, metrics[mobile_key])

            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, offline=True)
                try:
                    page.goto(cat_html.resolve().as_uri(), wait_until="load")
                    page.fill("#icon-search", "palette")
                    visible_cnt = page.evaluate(
                        "() => Array.from(document.querySelectorAll('.icon-card')).filter(c => !c.hidden).length"
                    )
                    self.assertEqual(visible_cnt, 1)
                    page.click(".size-btn[data-size='48']")
                    self.assertEqual(
                        page.evaluate("() => getComputedStyle(document.documentElement).getPropertyValue('--icon-size').trim()"),
                        "48px",
                    )
                finally:
                    page.close()

    def test_04_regression_history_aggregation_and_flaky_ranking(self) -> None:
        """4. visual_diff.build_regression_history 聚合多轮 suite + pdf-diff JSON，计算环比增量、抖动排行与双折线 SVG。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-hist-") as td:
            root = Path(td)
            r1 = root / "src_r1.json"
            r2 = root / "src_r2.json"
            r3 = root / "src_r3_pdf.json"
            r1.write_text(json.dumps({
                "ok": False,
                "summary": {"total": 2, "passed": 1, "failed": 1, "added": 0, "missing": 0, "pass_rate": 50.0, "avg_ssim": 0.88},
                "items": [
                    {"rel_path": "hero.png", "status": "FAIL", "ssim": 0.76, "delta_e_mean": 9.5},
                    {"rel_path": "footer.png", "status": "PASS", "ssim": 1.0, "delta_e_mean": 0.0},
                ],
            }), encoding="utf-8")
            r2.write_text(json.dumps({
                "ok": False,
                "summary": {"total": 2, "passed": 1, "failed": 1, "added": 0, "missing": 0, "pass_rate": 50.0, "avg_ssim": 0.93},
                "items": [
                    {"rel_path": "hero.png", "status": "FAIL", "ssim": 0.86, "delta_e_mean": 4.2},
                    {"rel_path": "footer.png", "status": "PASS", "ssim": 1.0, "delta_e_mean": 0.0},
                ],
            }), encoding="utf-8")
            r3.write_text(json.dumps({
                "ok": True,
                "current_pdf": "spec_v3.pdf",
                "summary": {"baseline_pages": 2, "current_pages": 2, "total_pages": 2, "changed": 0, "added": 0, "removed": 0, "identical": 2, "avg_ssim": 0.995},
                "pages": [
                    {"page_num": 1, "status": "IDENTICAL", "ssim": 0.996, "delta_e_mean": 0.1},
                    {"page_num": 2, "status": "IDENTICAL", "ssim": 0.994, "delta_e_mean": 0.2},
                ],
            }), encoding="utf-8")

            hist_dir = root / "history_store"
            out_dir = root / "history_out"
            res = visual_diff.build_regression_history(
                hist_dir,
                out_dir,
                suite_reports=[r1, r2, r3],
                palette_name="warm-editorial",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["run_count"], 3)
            self.assertEqual(len(res["archived_reports"]), 3)
            self.assertAlmostEqual(res["delta_ssim"], 0.065, places=4)
            self.assertAlmostEqual(res["delta_pass_rate"], 50.0, places=2)
            self.assertTrue(len(res["top_flaky_assets"]) >= 1)
            self.assertEqual(res["top_flaky_assets"][0]["asset"], "hero.png")
            self.assertEqual(res["top_flaky_assets"][0]["changed_runs"], 2)

            dash_html = Path(res["dashboard_html"]).read_text(encoding="utf-8")
            self.assertIn("<svg class=\"trend-svg\"", dash_html)
            self.assertEqual(dash_html.count("<polyline "), 2)
            self.assertTrue(Path(res["manifest_json"]).is_file())

    def test_05_regression_history_dashboard_dual_mode_ui_audit(self) -> None:
        """5. history_dashboard.html 通过静态与真浏览器浅/深双模式 ui_audit（0E/0W + 320px 零溢出）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-hist-ui-") as td:
            root = Path(td)
            hist_dir = root / "hist"
            hist_dir.mkdir()
            for idx, (pr, sm) in enumerate([(50.0, 0.89), (100.0, 0.998)], start=1):
                (hist_dir / f"run_000{idx}.json").write_text(json.dumps({
                    "ok": pr == 100.0,
                    "summary": {"total": 2, "passed": 2 if pr == 100.0 else 1, "failed": 0 if pr == 100.0 else 1, "pass_rate": pr, "avg_ssim": sm},
                    "items": [
                        {"rel_path": "card.png", "status": "PASS" if pr == 100.0 else "FAIL", "ssim": sm, "delta_e_mean": 0.1 if pr == 100.0 else 5.2},
                        {"rel_path": "nav.png", "status": "PASS", "ssim": 1.0, "delta_e_mean": 0.0},
                    ],
                }), encoding="utf-8")
            res = visual_diff.build_regression_history(hist_dir, root / "dash", palette_name="warm-editorial")
            dash_path = Path(res["dashboard_html"])

            static_res = ui_audit.audit_paths([dash_path])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res["findings"])
            self.assertEqual(static_res["warning_count"], 0, static_res["findings"])

            rendered = ui_audit.audit_rendered_html(dash_path, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            metrics = rendered["metrics"]
            self.assertTrue(metrics.get("dark_mode_responded"), metrics)
            mobile_key = next((k for k in metrics if "320" in k and not k.endswith("-dark")), None)
            self.assertIsNotNone(mobile_key)
            self.assertLessEqual(metrics[mobile_key].get("overflowX", 0), 2, metrics[mobile_key])

    def test_06_approve_visual_baseline_safety_archive_and_audit_log(self) -> None:
        """6. visual_diff.approve_visual_baseline 拒绝同目录、自动归档旧基线并追加 baseline_audit_log.json。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-approve-") as td:
            root = Path(td)
            base_dir = root / "baseline"
            curr_dir = root / "current"
            _save_solid_png(base_dir / "a.png", (10, 20, 30))
            _save_solid_png(base_dir / "b.png", (40, 50, 60))
            _save_solid_png(curr_dir / "a.png", (200, 120, 40))
            _save_solid_png(curr_dir / "b.png", (220, 180, 90))
            _save_solid_png(curr_dir / "c.png", (90, 150, 210))

            # 安全检查：拒绝同目录
            with self.assertRaises(ValueError):
                visual_diff.approve_visual_baseline(base_dir, base_dir)

            # 仅晋升指定项 a.png
            res1 = visual_diff.approve_visual_baseline(
                curr_dir,
                base_dir,
                items=["a.png"],
                reviewer="alice",
                note="批准主视觉更新",
            )
            self.assertTrue(res1["ok"])
            self.assertEqual(res1["approved_files"], ["a.png"])
            self.assertEqual(res1["archived_files"], ["a.png"])
            self.assertIsNotNone(res1["archive_dir"])
            self.assertTrue((Path(res1["archive_dir"]) / "a.png").is_file())

            # 确认旧基线已备份原像素，且新基线已更新
            with Image.open(Path(res1["archive_dir"]) / "a.png") as old_im:
                self.assertEqual(old_im.getpixel((0, 0)), (10, 20, 30))
            with Image.open(base_dir / "a.png") as new_im:
                self.assertEqual(new_im.getpixel((0, 0)), (200, 120, 40))

            # 第二次全量晋升，确认日志追加为 2 条
            res2 = visual_diff.approve_visual_baseline(curr_dir, base_dir, reviewer="bob", note="全量晋升")
            self.assertEqual(res2["audit_entries"], 2)
            log_data = json.loads((base_dir / "baseline_audit_log.json").read_text(encoding="utf-8"))
            self.assertEqual(len(log_data), 2)
            self.assertEqual(log_data[0]["reviewer"], "alice")
            self.assertEqual(log_data[1]["reviewer"], "bob")
            self.assertTrue((base_dir / "c.png").is_file())

    def test_07_brand_touchpoints_six_scenes_wall_2400x1500_and_html(self) -> None:
        """7. brand_guide.build_brand_touchpoints 产出 6 商业触点图 + 2400×1500 总览墙 + touchpoints.html 过 ui_audit 0E。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-tp-") as td:
            out_dir = Path(td) / "tp_out"
            res = brand_guide.build_brand_touchpoints(
                "青瓷工坊",
                out_dir,
                subtitle="CELADON CRAFT STUDIO",
                style="golden-spiral",
                palette_name="celadon-craft",
                website="https://celadon-craft.cn",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(len(res["touchpoints"]), 6)
            expected_names = [
                "01_bottle_cylinder.png",
                "02_apparel_hoodie.png",
                "03_laptop_web.png",
                "04_phone_app.png",
                "05_stationery_suite.png",
                "06_motion_qr_card.png",
            ]
            for name in expected_names:
                fp = out_dir / name
                self.assertTrue(fp.is_file(), f"缺少触点图：{name}")
                self.assertGreater(fp.stat().st_size, 5000)

            wall_path = Path(res["wall_png"])
            self.assertTrue(wall_path.is_file())
            self.assertEqual(res["wall_size"], [2400, 1500])
            with Image.open(wall_path) as wim:
                self.assertEqual(wim.size, (2400, 1500))

            tp_html = Path(res["html"])
            self.assertTrue(tp_html.is_file())
            findings = ui_audit.audit_file(tp_html)
            errors = [f for f in findings if f.get("severity") == "error"]
            self.assertEqual(errors, [], findings)
            self.assertTrue(Path(res["manifest"]).is_file())

    def test_08_brand_release_package_include_touchpoints(self) -> None:
        """8. build_brand_release_package(..., include_touchpoints=True) 生成 09_Touchpoints/ 并记入 README 与 SHA256SUMS。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-pkg-") as td:
            res = brand_guide.build_brand_release_package(
                "砚山品牌",
                Path(td) / "pkg_out",
                style="hexagon",
                palette_name="warm-editorial",
                include_deck=False,
                include_portal=False,
                include_guidelines_pdf=False,
                include_collateral=False,
                include_motion=False,
                include_touchpoints=True,
            )
            self.assertTrue(res["ok"])
            release_dir = Path(res["release_dir"])
            self.assertTrue((release_dir / "09_Touchpoints" / "touchpoints_wall.png").is_file())
            self.assertTrue((release_dir / "09_Touchpoints" / "touchpoints.html").is_file())

            readme = Path(res["readme"]).read_text(encoding="utf-8")
            self.assertIn("09_Touchpoints/", readme)
            sums = Path(res["sha256sums"]).read_text(encoding="utf-8")
            self.assertIn("09_Touchpoints/touchpoints_wall.png", sums)

            with zipfile.ZipFile(res["zip"], "r") as zf:
                names = set(zf.namelist())
                self.assertIn("09_Touchpoints/touchpoints_wall.png", names)

    def test_09_brand_guide_ast_isolation(self) -> None:
        """9. AST 强校验 brand_guide.py 依然严守零导入 poster 与 thesis_audit。"""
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

    def test_10_cli_end_to_end_new_subcommands(self) -> None:
        """10. 3 个新 CLI 子命令端到端透传：brand_kit icon-pipeline / visual_diff history+approve / brand_guide touchpoints。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5240-cli-") as td:
            root = Path(td)

            # 1) brand_kit icon-pipeline
            buf1 = io.StringIO()
            with contextlib.redirect_stdout(buf1):
                rc1 = brand_kit.main([
                    "icon-pipeline",
                    "--out-dir", str(root / "cli_icons"),
                    "--brand", "CLI品牌",
                    "--prefix", "cli",
                    "--json",
                ])
            self.assertEqual(rc1, 0)
            p1 = json.loads(buf1.getvalue())
            self.assertEqual(p1["icon_count"], 24)

            # 2) visual_diff approve + history
            base_d = root / "cli_base"
            curr_d = root / "cli_curr"
            _save_solid_png(base_d / "shot.png", (30, 30, 30))
            _save_solid_png(curr_d / "shot.png", (180, 90, 40))

            rep_json = root / "rep.json"
            rep_json.write_text(json.dumps({
                "ok": True,
                "summary": {"total": 1, "passed": 1, "failed": 0, "pass_rate": 100.0, "avg_ssim": 1.0},
                "items": [{"rel_path": "shot.png", "status": "PASS", "ssim": 1.0, "delta_e_mean": 0.0}],
            }), encoding="utf-8")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = visual_diff.main([
                    "history",
                    "--history-dir", str(root / "cli_hist"),
                    "--out-dir", str(root / "cli_hist_out"),
                    "--add-report", str(rep_json),
                    "--json",
                ])
            self.assertEqual(rc2, 0)
            p2 = json.loads(buf2.getvalue())
            self.assertEqual(p2["run_count"], 1)

            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc3 = visual_diff.main([
                    "approve",
                    str(curr_d),
                    str(base_d),
                    "--items", "shot.png",
                    "--reviewer", "cli-lead",
                    "--note", "CLI 审批",
                    "--json",
                ])
            self.assertEqual(rc3, 0)
            p3 = json.loads(buf3.getvalue())
            self.assertEqual(p3["approved_count"], 1)
            self.assertEqual(p3["archived_count"], 1)

            # 3) brand_guide touchpoints
            buf4 = io.StringIO()
            with contextlib.redirect_stdout(buf4):
                rc4 = brand_guide.main([
                    "touchpoints",
                    "--brand", "墨韵工坊",
                    "--out-dir", str(root / "cli_tp"),
                    "--palette", "celadon-craft",
                    "--json",
                ])
            self.assertEqual(rc4, 0)
            p4 = json.loads(buf4.getvalue())
            self.assertEqual(p4["wall_size"], [2400, 1500])
            self.assertEqual(len(p4["touchpoints"]), 6)


if __name__ == "__main__":
    unittest.main()
