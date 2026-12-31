"""yf-design v5.30.0 P1/P2 工程健壮性、样稿分离、外部自定义徽标压测与帮助文案防漂移守卫测试。"""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
TOOLS = REPO / "tools"
for p in (SCRIPTS, TOOLS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import brand_guide  # noqa: E402
import figure_advanced  # noqa: E402
import figure_clinical_omics  # noqa: E402
import latex_builder  # noqa: E402
import mockup_engine  # noqa: E402
import release as release_tool  # noqa: E402
import setup_runtime  # noqa: E402
import ui_audit  # noqa: E402
import ui_kit  # noqa: E402
import yf_design  # noqa: E402


class V5300P1P2RobustnessTests(unittest.TestCase):
    def test_01_skill_description_within_1024_and_hygiene_gate_enforced(self) -> None:
        """1. P1-4: SKILL.md description 严格 <=1024 字符且 tools/release.py 卫生门禁纳入 description_ok 校验。"""
        hyg = release_tool.audit_skill_hygiene()
        self.assertTrue(hyg["ok"])
        self.assertTrue(hyg["description_ok"])
        self.assertGreater(hyg["description_chars"], 40)
        self.assertLessEqual(hyg["description_chars"], 1024)
        self.assertEqual(hyg["description_char_limit"], 1024)
        # 校验超过 1024 字符的描述会被解析器识别长度超限
        over = "---\nname: test\ndescription: " + ("a" * 1025) + "\n---\n"
        self.assertEqual(len(release_tool.read_skill_description(over)), 1025)

    def test_02_all_39_cli_help_work_without_psd_tools(self) -> None:
        """2. P1-5: 模拟屏蔽 psd_tools 环境，验证 factory/cards/cutout 及全部 39 个一级子命令 --help 全部退出 0。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-nopsd-") as td:
            blocker_dir = Path(td)
            # 注入阻断 psd_tools 导入的轻量 sitecustomize / 假模块
            (blocker_dir / "psd_tools.py").write_text(
                "raise ModuleNotFoundError(\"No module named 'psd_tools' (simulated)\")\n",
                encoding="utf-8",
            )
            env = dict(os.environ)
            prev_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = str(blocker_dir) + (os.pathsep + prev_pp if prev_pp else "")
            cli = SCRIPTS / "yf_design.py"

            all_cmds = [cmd for _, items in yf_design.COMMAND_GROUPS for cmd, _, _ in items]
            self.assertEqual(len(all_cmds), 39)
            # 重点验证曾崩溃的 3 个命令 + 全量 39 命令 --help
            for cmd in all_cmds:
                proc = subprocess.run(
                    [sys.executable, "-X", "utf8", str(cli), cmd, "--help"],
                    env=env,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=20,
                )
                self.assertEqual(
                    proc.returncode,
                    0,
                    f"子命令 {cmd!r} 在无 psd_tools 环境 --help 失败：rc={proc.returncode}\nstderr={proc.stderr}",
                )

    def test_03_doctor_task_mode_checks_specific_capabilities(self) -> None:
        """3. P1-5: setup_runtime.run_doctor(task=...) 支持按任务检查依赖并输出 task_ready / missing_for_task / install_hint。"""
        rep_ui = setup_runtime.run_doctor(REPO, task="ui")
        self.assertEqual(rep_ui["task"], "ui")
        self.assertTrue(rep_ui["task_ready"])
        self.assertEqual(rep_ui["missing_for_task"], [])

        rep_psd = setup_runtime.run_doctor(REPO, task="psd")
        self.assertEqual(rep_psd["task"], "psd")
        self.assertTrue(rep_psd["task_ready"])

        # CLI --doctor --task ui --json 退出码 0
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = setup_runtime.main([str(REPO), "--doctor", "--task", "ui", "--json"])
        self.assertEqual(rc, 0)
        parsed = json.loads(buf.getvalue())
        self.assertEqual(parsed["task"], "ui")
        self.assertTrue(parsed["task_ready"])

    def test_04_uikit_production_mode_strips_fake_metrics_and_tracks_sample_fields(self) -> None:
        """4. P1-6: ui_kit scaffold --production 隐藏 42 ms / 100% 样例数字，显式输出 sample_fields 与 pending_confirmation。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-uikit-prod-") as td:
            root = Path(td)
            sample_html = root / "landing_sample.html"
            prod_html = root / "landing_prod.html"

            r_sample = ui_kit.scaffold_ui_page("landing", sample_html, brand="青瓷工坊", palette_name="celadon-craft")
            r_prod = ui_kit.scaffold_ui_page(
                "landing",
                prod_html,
                brand="青瓷工坊",
                palette_name="celadon-craft",
                production_mode=True,
            )

            self.assertFalse(r_sample["production_mode"])
            self.assertTrue(r_sample["is_sample_copy"])
            self.assertIn("metrics", r_sample["sample_fields"])
            self.assertIn("42 ms", sample_html.read_text(encoding="utf-8"))

            self.assertTrue(r_prod["production_mode"])
            self.assertGreaterEqual(len(r_prod["pending_confirmation"]), 1)
            prod_text = prod_html.read_text(encoding="utf-8")
            self.assertNotIn("42 ms", prod_text)
            self.assertNotIn("WCAG 100%", prod_text)
            self.assertNotIn('class="metric-band"', prod_text)

            # 正式模式输出仍严格过 ui_audit 浅/深/320px 0E/0W
            static_rep = ui_audit.audit_paths([prod_html])
            render_rep = ui_audit.audit_rendered_html(prod_html, out_dir=root / "shots", check_dark=True)
            self.assertEqual(static_rep["error_count"], 0)
            self.assertEqual(render_rep["error_count"], 0)
            self.assertEqual(render_rep["warning_count"], 0)

    def test_05_uikit_dashboard_and_pricing_production_mode_no_fake_trend_or_price(self) -> None:
        """5. P1-6: dashboard 与 pricing 在 production_mode=True 下绝不虚构周度峰值 96.8 或假价格，且直调渲染函数生效。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-uikit-dp-") as td:
            root = Path(td)
            dash_html = root / "dash_prod.html"
            price_html = root / "pricing_prod.html"

            r_dash = ui_kit.scaffold_ui_page("dashboard", dash_html, brand="青瓷工坊", production_mode=True)
            r_price = ui_kit.scaffold_ui_page("pricing", price_html, brand="青瓷工坊", production_mode=True)

            dash_txt = dash_html.read_text(encoding="utf-8")
            price_txt = price_html.read_text(encoding="utf-8")
            self.assertNotIn("96.8", dash_txt)
            self.assertIn("待配置真实数据", dash_txt)
            self.assertNotIn("TODO", dash_txt)
            self.assertNotIn("DEMO", dash_txt)
            self.assertNotIn("按年省 20%", price_txt)
            self.assertGreaterEqual(len(r_dash["pending_confirmation"]), 1)
            self.assertGreaterEqual(len(r_price["pending_confirmation"]), 1)

            # 直接调用 _render_dashboard_html(..., production_mode=True) 同样不得输出假峰值 96.8
            bundle = ui_kit._resolve_dual_theme(palette_name="celadon-craft")
            direct_html = ui_kit._render_dashboard_html(bundle, "运营台", "副标题", "青瓷工坊", {}, production_mode=True)
            self.assertNotIn("96.8", direct_html)
            self.assertIn("待配置真实数据", direct_html)

    def test_06_stress_test_builtin_has_1to1_actual_size_and_accurate_blur_label(self) -> None:
        """6. P1-6: 内置徽标压力测试卡含 1:1 真实像素尺寸对照、标注改为「高斯模糊轮廓模拟」且记录 logo_source=builtin。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-stress-bi-") as td:
            res = brand_guide.build_brand_stress_test("青瓷工坊", td, style="golden-spiral", palette_name="celadon-craft")
            self.assertEqual(res["logo_source"], "builtin")
            self.assertIsNone(res["logo_input_path"])
            with Image.open(res["stress_test_png"]) as im:
                self.assertEqual(im.size, (2400, 1350))
            dim6 = next(d for d in res["dimensions"] if d["key"] == "distance_blur")
            self.assertIn("高斯模糊轮廓模拟", dim6["title"])
            self.assertNotIn("10m", dim6["title"])

    def test_07_stress_test_custom_external_svg_logo(self) -> None:
        """7. P1-6: stress-test --logo 支持直接检测用户提供的外部 SVG 徽标并记录来源路径。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-stress-svg-") as td:
            root = Path(td)
            svg_logo = root / "custom_mark.svg"
            svg_logo.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
                '<circle cx="60" cy="60" r="46" fill="none" stroke="#1E4D40" stroke-width="10"/>'
                '<path d="M36 62 L54 78 L86 42" fill="none" stroke="#B85D3B" stroke-width="10" stroke-linecap="round" stroke-linejoin="round"/>'
                '</svg>',
                encoding="utf-8",
            )
            out_dir = root / "out"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = brand_guide.main(["stress-test", "--brand", "外部徽标", "--logo", str(svg_logo), "--out-dir", str(out_dir), "--json"])
            self.assertEqual(rc, 0)
            res = json.loads(buf.getvalue())
            self.assertEqual(res["logo_source"], "custom")
            self.assertEqual(Path(res["logo_input_path"]).name, "custom_mark.svg")
            self.assertTrue(Path(res["stress_test_png"]).is_file())
            dim3 = next(d for d in res["dimensions"] if d["key"] == "surface_polarity")
            self.assertEqual(dim3["status"], "PASS")

    def test_08_stress_test_custom_opaque_white_bg_png_otsu_inversion(self) -> None:
        """8. P1-6: 外部不透明白底 PNG 徽标经内容包围盒 Otsu 分离后反白镂空有效（不退化成实心白块）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-stress-png-") as td:
            root = Path(td)
            png_logo = root / "opaque_logo.png"
            im = Image.new("RGB", (320, 320), (255, 255, 255))
            dr = ImageDraw.Draw(im)
            dr.ellipse([48, 48, 272, 272], outline=(28, 76, 66), width=28)
            dr.rectangle([136, 92, 184, 228], fill=(28, 76, 66))
            im.save(png_logo, format="PNG")

            res = brand_guide.build_brand_stress_test("白底徽标", root / "out", logo_path=png_logo)
            self.assertEqual(res["logo_source"], "custom")
            self.assertEqual(Path(res["logo_input_path"]).name, "opaque_logo.png")
            dim3 = next(d for d in res["dimensions"] if d["key"] == "surface_polarity")
            self.assertEqual(dim3["status"], "PASS")
            # 确认反白透明镂空不会变成满框 76.5% 实心块
            self.assertGreaterEqual(dim3["score"], 70)

    def test_09_yf_design_help_counts_stay_in_sync_with_registries(self) -> None:
        """9. P2-7: 帮助文案自动一致性守卫，确保 yf_design.py --help 标注的模板数/样机数/图表数/UI 规则数与底层注册表一致。"""
        help_text = yf_design.format_help()
        latex_cnt = len(latex_builder.TEMPLATES)
        mockup_cnt = len(mockup_engine.MOCKUP_SCENES)
        # 10 类基础图 + 进阶图 + 临床组学图（去重）
        adv_omics_cnt = len(figure_advanced.ADVANCED_PANEL_TYPES | figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)
        chart_cnt = 10 + adv_omics_cnt

        self.assertIn(f"LaTeX {latex_cnt} 模板", help_text)
        self.assertIn(f"{mockup_cnt} 套 3D", help_text)
        self.assertIn(f"顶刊 {chart_cnt} 类", help_text)
        self.assertIn("28 条门禁", help_text)
        self.assertIn("--focus-audit", help_text)
        self.assertIn("--task", help_text)

    def test_10_uikit_cli_scaffold_production_flag_end_to_end(self) -> None:
        """10. P1-6: 端到端验证 ui_kit.py scaffold landing --production --json CLI 参数。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5300-cli-scaf-") as td:
            out_html = Path(td) / "index.html"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_kit.main([
                    "scaffold", "landing",
                    "--out", str(out_html),
                    "--brand", "青瓷工坊",
                    "--palette", "celadon-craft",
                    "--production",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            res = json.loads(buf.getvalue())
            self.assertTrue(res["production_mode"])
            self.assertTrue(out_html.is_file())
            self.assertNotIn("42 ms", out_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
