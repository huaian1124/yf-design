"""yf-design v5.12.0 M1 验收测试：Brettel/Viénot 色觉缺陷仿真引擎 + Axe-core 级 R17–R20 无障碍门禁。"""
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

import brand_guide
import palette
import ui_audit
import ui_kit


class V5120CvdAndA11yTests(unittest.TestCase):
    def test_01_simulate_cvd_neutral_identity_and_validation(self) -> None:
        """测试 1：中性色在 4 种 CVD 模式下近恒等（ΔE < 1.5），severity=0 严格恒等，非法 mode 抛 ValueError。"""
        for neutral in ("#000000", "#FFFFFF", "#808080"):
            for mode in palette.CVD_MODES:
                sim = palette.simulate_cvd(neutral, mode)
                de = palette.delta_e_lab(neutral, sim)
                self.assertLess(de, 1.5, f"{neutral} 在 {mode} 下偏色过大：{sim} (ΔE={de})")

        for mode in palette.CVD_MODES:
            self.assertEqual(palette.simulate_cvd("#B84A27", mode, severity=0.0), "#B84A27")

        with self.assertRaises(ValueError):
            palette.simulate_cvd("#1F5E51", "invalid-mode")

    def test_02_simulate_cvd_physiological_separation(self) -> None:
        """测试 2：红绿在红绿色盲下显著坍缩、蓝盲保持红绿高区分且压低蓝绿/黄蓝、全色盲严格灰度。"""
        red, green = "#CC2222", "#229944"
        de_normal = palette.delta_e_lab(red, green)
        self.assertGreater(de_normal, 50.0)

        de_protan = palette.delta_e_lab(
            palette.simulate_cvd(red, "protanopia"),
            palette.simulate_cvd(green, "protanopia"),
        )
        de_deutan = palette.delta_e_lab(
            palette.simulate_cvd(red, "deuteranopia"),
            palette.simulate_cvd(green, "deuteranopia"),
        )
        de_tritan_rg = palette.delta_e_lab(
            palette.simulate_cvd(red, "tritanopia"),
            palette.simulate_cvd(green, "tritanopia"),
        )
        self.assertLess(de_protan, de_normal * 0.45)
        self.assertLess(de_deutan, de_normal * 0.45)
        self.assertGreater(de_tritan_rg, 60.0)

        # 蓝色盲使黄蓝/蓝绿色差显著收敛
        yellow, blue = "#EAB308", "#3B82F6"
        de_yb_norm = palette.delta_e_lab(yellow, blue)
        de_yb_tritan = palette.delta_e_lab(
            palette.simulate_cvd(yellow, "tritanopia"),
            palette.simulate_cvd(blue, "tritanopia"),
        )
        self.assertLess(de_yb_tritan, de_yb_norm * 0.65)

        # 全色盲输出严格 R==G==B 灰度
        for sample in ("#CC2222", "#229944", "#1F4E79", "#EAB308"):
            gray = palette.simulate_cvd(sample, "achromatopsia")
            r, g, b = palette.parse_hex(gray)
            self.assertEqual((r, g), (g, b), f"全色盲输出非灰度：{sample} -> {gray}")

    def test_03_audit_palette_cvd_curated_and_confusable_clash(self) -> None:
        """测试 3：策展色板审计输出完整结构（含 svg_filter_matrices），红绿撞色字典检出 confusable_pairs 与 ok=False。"""
        for name in ("warm-editorial", "celadon-craft", "academic-paper"):
            res = palette.audit_palette_cvd(name)
            self.assertEqual(res["source"], f"palette:{name}")
            self.assertIn("colors", res)
            for role in ("pass", "warn", "fail", "info", "accent"):
                self.assertIn(role, res["colors"])
            self.assertIn("modes", res)
            self.assertIn("svg_filter_matrices", res)
            for mode in palette.CVD_MODES:
                self.assertIn(mode, res["modes"])
                self.assertIn(mode, res["svg_filter_matrices"])
                self.assertEqual(len(res["svg_filter_matrices"][mode]), 20)
                m_info = res["modes"][mode]
                for key in ("simulated", "min_delta_e", "min_pair", "confusable_pairs", "ok"):
                    self.assertIn(key, m_info)

        # 故意构造红绿色盲下高度混淆的状态色对
        clash = palette.audit_palette_cvd({"pass": "#4E8A3E", "fail": "#9A6B2F"}, min_delta_e=10.0)
        self.assertFalse(clash["ok"])
        self.assertTrue(
            len(clash["modes"]["protanopia"]["confusable_pairs"]) > 0
            or len(clash["modes"]["deuteranopia"]["confusable_pairs"]) > 0
        )

    def test_04_palette_cli_cvd_json(self) -> None:
        """测试 4：palette.py --palette celadon-craft --cvd CLI 返回合法 JSON。"""
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "palette.py"), "--palette", "celadon-craft", "--cvd"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["source"], "palette:celadon-craft")
        self.assertIn("modes", data)
        self.assertIn("svg_filter_matrices", data)
        for mode in palette.CVD_MODES:
            self.assertIn(mode, data["modes"])

    def test_05_ui_audit_r17_heading_hierarchy(self) -> None:
        """测试 5：ui_audit.audit_file 精准拦截 R17-HEADING-HIERARCHY（h1 -> h3 跳级与多 h1）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "bad_heading.html"
            bad.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>跳级测试</title></head>
<body>
  <main>
    <h1>主标题</h1>
    <h3>跳级小标题</h3>
    <h1>第二个主标题</h1>
  </main>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_bad = ui_audit.audit_file(bad)
            r17 = [item for item in f_bad if item["code"] == "R17-HEADING-HIERARCHY"]
            self.assertGreaterEqual(len(r17), 2, f_bad)
            self.assertTrue(any("h1 -> h3" in item["evidence"] for item in r17), r17)
            self.assertTrue(any("<h1>" in item["evidence"] for item in r17), r17)

            good = root / "good_heading.html"
            good.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>合规标题</title></head>
<body>
  <main>
    <h1>主标题</h1>
    <h2>一级章节</h2>
    <h3>二级小节</h3>
    <h2>另一章节</h2>
  </main>
  <template><h1>模板内不计入</h1><h4>模板内不计入</h4></template>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_good = ui_audit.audit_file(good)
            self.assertFalse(any(item["code"] == "R17-HEADING-HIERARCHY" for item in f_good), f_good)

    def test_06_ui_audit_r18_landmark_a11y(self) -> None:
        """测试 6：ui_audit.audit_file 精准拦截 R18-LANDMARK-A11Y（缺 <main> 与双 <nav> 缺 aria-label）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "bad_landmark.html"
            bad.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>缺地标</title></head>
<body>
  <header>
    <nav><a href="#a">首页</a></nav>
    <nav aria-label="辅助导航"><a href="#b">帮助</a></nav>
  </header>
  <section><h1>正文</h1></section>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_bad = ui_audit.audit_file(bad)
            r18 = [item for item in f_bad if item["code"] == "R18-LANDMARK-A11Y"]
            self.assertEqual(len(r18), 2, r18)

            good = root / "good_landmark.html"
            good.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>合规地标</title></head>
<body>
  <header>
    <nav aria-label="主导航"><a href="#a">首页</a></nav>
    <nav aria-label="工具导航"><a href="#b">帮助</a></nav>
  </header>
  <main><h1>正文</h1></main>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_good = ui_audit.audit_file(good)
            self.assertFalse(any(item["code"] == "R18-LANDMARK-A11Y" for item in f_good), f_good)

    def test_07_ui_audit_r19_form_label_and_img_alt(self) -> None:
        """测试 7：ui_audit.audit_file 精准拦截 R19-FORM-LABEL-IMG-ALT，合法装饰图与标签关联零误报。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "bad_form_img.html"
            bad.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>表单与图片缺无障碍属性</title></head>
<body>
  <main>
    <h1>表单页</h1>
    <img src="banner.png">
    <input type="text" name="username">
    <select name="city"><option>上海</option></select>
  </main>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_bad = ui_audit.audit_file(bad)
            r19_bad = [item for item in f_bad if item["code"] == "R19-FORM-LABEL-IMG-ALT"]
            self.assertEqual(len(r19_bad), 3, r19_bad)
            self.assertTrue(all(item["severity"] == "error" for item in r19_bad))

            good = root / "good_form_img.html"
            good.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>合规表单与图片</title></head>
<body>
  <main>
    <h1>合规表单页</h1>
    <img src="deco.png" alt="">
    <img src="chart.png" alt="季度增长折线图">
    <label for="email">邮箱</label>
    <input id="email" type="email">
    <input type="search" aria-label="站内搜索">
    <label>订阅通知 <input type="checkbox"></label>
    <input type="hidden" name="csrf" value="token">
    <input type="submit" value="提交">
  </main>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_good = ui_audit.audit_file(good)
            self.assertFalse(any(item["code"] == "R19-FORM-LABEL-IMG-ALT" for item in f_good), f_good)

    def test_08_ui_audit_r20_cvd_separation_static_and_rendered(self) -> None:
        """测试 8：静态与渲染态审计均拦截红绿色盲 ΔE < 8 的 --pass-fg/--fail-fg，并输出完整 metrics 字段。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clash_html = root / "cvd_clash.html"
            clash_html.write_text(
                """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>色觉撞色测试</title>
  <style>
    :root {
      --bg: #F6F2EA;
      --fg: #1D1916;
      --pass-fg: #4E8A3E;
      --fail-fg: #9A6B2F;
    }
    body { margin: 0; font-size: 16px; background: var(--bg); color: var(--fg); }
    main { padding: 24px; }
  </style>
</head>
<body>
  <main>
    <h1>状态色可分性检查</h1>
    <p>用于校验红绿色盲下成功与失败状态色的感知距离。</p>
  </main>
</body>
</html>
""",
                encoding="utf-8",
            )
            f_static = ui_audit.audit_file(clash_html)
            self.assertTrue(any(item["code"] == "R20-CVD-SEPARATION" for item in f_static), f_static)

            ren = ui_audit.audit_rendered_html(clash_html, out_dir=root / "shots", check_dark=False)
            self.assertTrue(any(item["code"] == "R20-CVD-SEPARATION" for item in ren["findings"]), ren["findings"])
            m = ren["metrics"]
            for key in (
                "cvd_pass_fail_de_protan",
                "cvd_pass_fail_de_deutan",
                "a11y_heading_ok",
                "a11y_landmark_ok",
                "a11y_form_img_ok",
            ):
                self.assertIn(key, m, f"metrics 缺少字段 {key}")
            self.assertTrue(m["a11y_heading_ok"])
            self.assertTrue(m["a11y_landmark_ok"])
            self.assertTrue(m["a11y_form_img_ok"])
            self.assertLess(min(m["cvd_pass_fail_de_protan"], m["cvd_pass_fail_de_deutan"]), 8.0)

    def test_09_clean_generated_pages_zero_regression(self) -> None:
        """测试 9：验证既有生成器（ui_kit / brand_guide 邮件签名）在新规则 R17–R20 下严格 0 Error / 0 Warning。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            kit_res = ui_kit.export_design_tokens(root / "kit", palette_name="celadon-craft")
            ds_html = Path(kit_res["files"]["design_system_html"])
            ds_static = ui_audit.audit_paths([ds_html])
            self.assertEqual(ds_static["error_count"], 0, ds_static["findings"])
            self.assertEqual(ds_static["warning_count"], 0, ds_static["findings"])

            sig_res = brand_guide.build_brand_collateral(
                "清溪工坊",
                root / "sig_col",
                style="architect-arch",
                palette_name="celadon-craft",
                include_icons=False,
                export_docx=False,
                export_pdf=False,
            )
            sig_path = Path(sig_res["email_signature"]["html"])
            sig_static = ui_audit.audit_paths([sig_path])
            self.assertEqual(sig_static["error_count"], 0, sig_static["findings"])
            self.assertEqual(sig_static["warning_count"], 0, sig_static["findings"])


if __name__ == "__main__":
    unittest.main()
