"""yf-design v5.9.0 M1 验收测试：WCAG 3.0 APCA 感知对比度引擎 + 动效降级审计 + ui-fix 多文件项目目录批改。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette
import ui_audit
import ui_refiner


KEYFRAMES_UGLY_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>含未降级动画的 AI 味页面</title>
  <style>
    @keyframes pulseGlow {
      0% { transform: translateY(0); }
      100% { transform: translateY(-2px); }
    }
    body { font-size: 13px; color: #64748B; background: #F8FAFC; margin: 0; }
    .hero { width: 980px; background: linear-gradient(135deg, #3B82F6, #8B5CF6); color: #94A3B8; padding: 24px; }
    .badge { animation: pulseGlow 1.5s infinite alternate; background: #1E293B; color: #64748B; }
    button { outline: none; height: 18px; background: #2563EB; color: #60A5FA; }
  </style>
</head>
<body>
  <section class="hero">
    <h1>智能分析工作台</h1>
    <p>实时聚合指标并输出结构化洞察。</p>
    <span class="badge">实时同步中</span>
    <button type="button">立即启动</button>
  </section>
  <table>
    <thead>
      <tr><th>节点</th><th>区域</th><th>吞吐量</th><th>延迟</th><th>状态</th></tr>
    </thead>
    <tbody>
      <tr><td>华东主节点</td><td>上海</td><td>42,100</td><td>6.8ms</td><td>正常</td></tr>
    </tbody>
  </table>
</body>
</html>
"""


class V590ApcaAndDirRefinerTests(unittest.TestCase):
    def test_apca_contrast_benchmarks_and_ensure_guard(self) -> None:
        lc_bow = palette.apca_contrast("#000000", "#FFFFFF")
        lc_wob = palette.apca_contrast("#FFFFFF", "#000000")
        lc_eq = palette.apca_contrast("#336699", "#336699")
        self.assertGreaterEqual(lc_bow, 105.0)
        self.assertLessEqual(lc_bow, 107.0)
        self.assertGreaterEqual(lc_wob, -109.0)
        self.assertLessEqual(lc_wob, -106.5)
        self.assertEqual(lc_eq, 0.0)

        chk = palette.check_apca_contrast("#000000", "#FFFFFF")
        self.assertEqual(chk["polarity"], "dark-on-light")
        self.assertTrue(chk["pass_large_45"])
        self.assertTrue(chk["pass_body_60"])
        self.assertTrue(chk["pass_fluent_75"])
        self.assertTrue(chk["ok"])

        fixed_dark = palette.ensure_apca_contrast("#64748B", "#151311", dark_bg=True, min_lc=60.0, min_wcag=4.5)
        self.assertEqual(palette.detect_tailwind_hexes([fixed_dark]), [])
        self.assertGreaterEqual(abs(palette.apca_contrast(fixed_dark, "#151311")), 60.0)
        self.assertGreaterEqual(
            palette.contrast_ratio(palette.parse_hex(fixed_dark), palette.parse_hex("#151311")),
            4.5,
        )

        fixed_light = palette.ensure_apca_contrast("#94A3B8", "#F6F2EA", dark_bg=False, min_lc=60.0, min_wcag=4.5)
        self.assertEqual(palette.detect_tailwind_hexes([fixed_light]), [])
        self.assertGreaterEqual(abs(palette.apca_contrast(fixed_light, "#F6F2EA")), 60.0)
        self.assertGreaterEqual(
            palette.contrast_ratio(palette.parse_hex(fixed_light), palette.parse_hex("#F6F2EA")),
            4.5,
        )

    def test_palette_cli_contrast_includes_apca(self) -> None:
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "palette.py"), "--contrast", "#1D1916", "#F6F2EA"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertTrue(data["pass"])
        self.assertIn("apca", data)
        apca = data["apca"]
        for key in ("text", "bg", "lc", "abs_lc", "polarity", "min_lc", "pass_large_45", "pass_body_60", "pass_fluent_75", "ok"):
            self.assertIn(key, apca)
        self.assertTrue(apca["ok"])
        self.assertGreater(apca["lc"], 90.0)

    def test_ui_audit_static_r16_reduced_motion_keyframes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "anim_bad.css"
            bad.write_text(
                "@keyframes floatCard { from { opacity: 0.8; } to { opacity: 1; } }\n"
                ".card { color: #1D1916; background: #F6F2EA; }\n",
                encoding="utf-8",
            )
            f_bad = ui_audit.audit_file(bad)
            codes_bad = {item["code"] for item in f_bad}
            self.assertIn("R16-REDUCED-MOTION", codes_bad)

            good = root / "anim_good.css"
            good.write_text(
                "@keyframes floatCard { from { opacity: 0.8; } to { opacity: 1; } }\n"
                ".card { color: #1D1916; background: #F6F2EA; }\n"
                "@media (prefers-reduced-motion: reduce) { * { animation-duration: 0.01ms !important; } }\n",
                encoding="utf-8",
            )
            f_good = ui_audit.audit_file(good)
            codes_good = {item["code"] for item in f_good}
            self.assertNotIn("R16-REDUCED-MOTION", codes_good)

    def test_ui_audit_rendered_apca_metrics_and_low_contrast_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            low_html = root / "low_apca.html"
            low_html.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>低对比暗色正文测试</title>
  <style>
    @keyframes spin { from { opacity: 0.7; } to { opacity: 1; } }
    body { margin: 0; font-size: 16px; background: #141414; color: #787878; }
    main { padding: 24px; }
  </style>
</head>
<body>
  <main>
    <h1>暗色低对比页面</h1>
    <p>这段深色背景上的中灰正文在 APCA 感知对比度下远低于 60。</p>
  </main>
</body>
</html>
""",
                encoding="utf-8",
            )
            ren = ui_audit.audit_rendered_html(low_html, out_dir=root / "audit_out", check_dark=True)
            m = ren["metrics"]
            self.assertIn("apca_light_lc", m)
            self.assertIn("apca_dark_lc", m)
            self.assertIn("apca_body_ok", m)
            self.assertIn("reduced_motion_guarded", m)
            self.assertFalse(m["apca_body_ok"])
            self.assertFalse(m["reduced_motion_guarded"])
            codes = {f["code"] for f in ren["findings"]}
            self.assertIn("R14-APCA-CONTRAST", codes)

    def test_ui_refiner_injects_reduced_motion_and_reports_apca(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src = root / "ugly_anim.html"
            out = root / "fixed_anim.html"
            src.write_text(KEYFRAMES_UGLY_HTML, encoding="utf-8")

            res = ui_refiner.refine_ui_file(src, out, palette_name="warm-editorial", render_audit=True)
            self.assertTrue(
                res["ok"],
                f"after_static={res['after_static']['findings']} after_render={res['after_render']}",
            )
            self.assertEqual(res["after_static"]["error_count"], 0, res["after_static"]["findings"])
            self.assertEqual(res["after_static"]["warning_count"], 0, res["after_static"]["findings"])
            self.assertIsNotNone(res["after_render"])
            self.assertEqual(res["after_render"]["error_count"], 0, res["after_render"]["findings"])
            self.assertEqual(res["after_render"]["warning_count"], 0, res["after_render"]["findings"])
            self.assertTrue(res["after_render"]["metrics"]["reduced_motion_guarded"])
            self.assertTrue(res["after_render"]["metrics"]["apca_body_ok"])
            self.assertIn("apca", res)
            self.assertTrue(res["apca"]["ok"])
            self.assertGreaterEqual(abs(res["apca"]["light_lc"]), 60.0)
            self.assertGreaterEqual(abs(res["apca"]["dark_lc"]), 60.0)
            out_txt = out.read_text(encoding="utf-8")
            self.assertIn("prefers-reduced-motion: reduce", out_txt)
            self.assertIn("animation-iteration-count: 1 !important", out_txt)

    def test_ui_refiner_directory_batch_non_destructive_and_zero_audit_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_dir = root / "src_project"
            out_dir = root / "refined_project"
            (src_dir / "sub").mkdir(parents=True)
            (src_dir / "assets").mkdir(parents=True)

            index_file = src_dir / "index.html"
            pricing_file = src_dir / "sub" / "pricing.html"
            css_file = src_dir / "assets" / "app.css"
            logo_file = src_dir / "assets" / "logo.svg"

            index_file.write_text(KEYFRAMES_UGLY_HTML, encoding="utf-8")
            pricing_file.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>定价方案</title>
  <style>
    body { font-size: 13px; background: #F8FAFC; color: #64748B; }
    .plan { width: 920px; background: linear-gradient(90deg, #4F46E5, #9333EA); color: #94A3B8; padding: 20px; }
    button { outline: none; height: 20px; background: #3B82F6; color: #60A5FA; }
  </style>
</head>
<body>
  <section class="plan">
    <h1>企业版订阅</h1>
    <p>按需扩展并包含离线合规审计。</p>
    <button type="button">选择方案</button>
  </section>
  <table>
    <thead><tr><th>版本</th><th>并发配额</th><th>月费</th><th>支持</th></tr></thead>
    <tbody><tr><td>标准版</td><td>50</td><td>299</td><td>工作日</td></tr></tbody>
  </table>
</body>
</html>
""",
                encoding="utf-8",
            )
            css_file.write_text(
                """@keyframes slideIn { from { opacity: 0.4; } to { opacity: 1; } }
body { font-size: 12px; color: #64748B; background: #F8FAFC; }
.cta { background: linear-gradient(135deg, #3B82F6, #8B5CF6); color: #94A3B8; animation: slideIn 0.4s; }
button { outline: none; height: 18px; background: #2563EB; color: #60A5FA; }
""",
                encoding="utf-8",
            )
            logo_file.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24"></svg>', encoding="utf-8")

            snapshots = {
                p: p.read_bytes()
                for p in (index_file, pricing_file, css_file, logo_file)
            }

            res = ui_refiner.refine_ui_directory(
                src_dir,
                out_dir,
                palette_name="celadon-craft",
                run_render_audit=False,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["summary"]["files_refined"], 3)
            self.assertEqual(res["summary"]["assets_copied"], 1)
            self.assertEqual(res["summary"]["after_static_errors"], 0)
            self.assertEqual(res["summary"]["after_static_warnings"], 0)
            self.assertTrue(res["summary"]["apca_all_ok"])

            # Verify source directory untouched
            for p, before_bytes in snapshots.items():
                self.assertEqual(p.read_bytes(), before_bytes, f"源文件被修改：{p}")

            # Verify output files exist
            for expected in (
                out_dir / "yf-tokens.css",
                out_dir / "index.html",
                out_dir / "sub" / "pricing.html",
                out_dir / "assets" / "app.css",
                out_dir / "assets" / "logo.svg",
                out_dir / "batch_refine_report.html",
                out_dir / "batch_refine_manifest.json",
            ):
                self.assertTrue(expected.is_file(), f"缺少输出文件：{expected}")

            # Verify every refined file passes static audit 0E/0W
            for target in (out_dir / "index.html", out_dir / "sub" / "pricing.html", out_dir / "assets" / "app.css"):
                st = ui_audit.audit_paths([target])
                self.assertEqual(st["error_count"], 0, st["findings"])
                self.assertEqual(st["warning_count"], 0, st["findings"])

            # Verify batch_refine_report.html passes BOTH static and real-browser dual-mode audit 0E/0W
            report_html = out_dir / "batch_refine_report.html"
            rep_static = ui_audit.audit_paths([report_html])
            self.assertEqual(rep_static["error_count"], 0, rep_static["findings"])
            self.assertEqual(rep_static["warning_count"], 0, rep_static["findings"])

            rep_render = ui_audit.audit_rendered_html(
                report_html,
                out_dir=root / "report_audit",
                check_dark=True,
            )
            self.assertEqual(rep_render["error_count"], 0, rep_render["findings"])
            self.assertEqual(rep_render["warning_count"], 0, rep_render["findings"])
            self.assertTrue(rep_render["metrics"]["dark_mode_responded"])
            self.assertTrue(rep_render["metrics"]["apca_body_ok"])

    def test_ui_refiner_directory_rejects_same_or_nested_out_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src_dir = Path(td) / "proj"
            src_dir.mkdir()
            (src_dir / "index.html").write_text(KEYFRAMES_UGLY_HTML, encoding="utf-8")

            with self.assertRaises(ValueError):
                ui_refiner.refine_ui_directory(src_dir, src_dir)
            with self.assertRaises(ValueError):
                ui_refiner.refine_ui_directory(src_dir, src_dir / "nested_out")

    def test_ui_refiner_cli_fix_dir_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_dir = root / "in_site"
            out_dir = root / "out_site"
            src_dir.mkdir()
            (src_dir / "index.html").write_text(KEYFRAMES_UGLY_HTML, encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_refiner.py"),
                    "fix-dir",
                    str(src_dir),
                    "--out-dir",
                    str(out_dir),
                    "--palette",
                    "cobalt-press",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data["ok"])
            self.assertEqual(data["summary"]["files_refined"], 1)
            self.assertEqual(data["summary"]["after_static_errors"], 0)
            self.assertTrue(Path(data["report_html"]).is_file())
            self.assertTrue(Path(data["manifest_json"]).is_file())


if __name__ == "__main__":
    unittest.main()
