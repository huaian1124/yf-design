"""yf-design v5.16.0 M2 验收测试：Utopia 流体排印/间距令牌、种子色联动导出与 MJML 级跨客户端响应式邮件引擎。"""
from __future__ import annotations

import json
from pathlib import Path
import re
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
import ui_kit


class V5160FluidAndEmailTests(unittest.TestCase):
    def test_01_compute_utopia_clamp_exact_math_and_validation(self) -> None:
        """测试 1：compute_utopia_clamp(16, 24) 精确数值验证与非法参数拦截。"""
        expr = ui_kit.compute_utopia_clamp(16, 24)
        self.assertEqual(expr, "clamp(1.0000rem, 0.8571rem + 0.7143vw, 1.5000rem)")

        # 解析并验证 320px / 1440px 端点精确线性插值
        m = re.fullmatch(
            r"clamp\(([0-9.]+)rem,\s*([0-9.]+)rem \+ ([0-9.]+)vw,\s*([0-9.]+)rem\)",
            expr,
        )
        self.assertIsNotNone(m, f"格式不符合规范：{expr}")
        assert m is not None
        min_rem, intercept_rem, vw_coeff, max_rem = (float(m.group(i)) for i in range(1, 5))
        self.assertAlmostEqual(min_rem, 1.0, places=4)
        self.assertAlmostEqual(max_rem, 1.5, places=4)
        self.assertAlmostEqual(intercept_rem + (vw_coeff * 320.0 / 100.0) / 16.0, 1.0, places=3)
        self.assertAlmostEqual(intercept_rem + (vw_coeff * 1440.0 / 100.0) / 16.0, 1.5, places=3)

        # 负截距场景应格式化为 `- abs` 避免 `+ -`
        neg_expr = ui_kit.compute_utopia_clamp(10, 60, min_vw=320, max_vw=1440)
        self.assertNotIn("+ -", neg_expr)
        self.assertIn(" - ", neg_expr)

        # 相等上下限（零斜率）合法
        flat_expr = ui_kit.compute_utopia_clamp(16, 16)
        self.assertEqual(flat_expr, "clamp(1.0000rem, 1.0000rem + 0.0000vw, 1.0000rem)")

        # 非法参数必须抛出 ValueError
        for bad_kwargs in (
            {"min_px": 0, "max_px": 24},
            {"min_px": -4, "max_px": 24},
            {"min_px": 24, "max_px": 16},
            {"min_px": 16, "max_px": 24, "min_vw": 0, "max_vw": 1440},
            {"min_px": 16, "max_px": 24, "min_vw": 1440, "max_vw": 1440},
            {"min_px": 16, "max_px": 24, "min_vw": 1440, "max_vw": 320},
            {"min_px": 16, "max_px": 24, "root_px": 0},
        ):
            with self.assertRaises(ValueError, msg=f"应拦截非法参数：{bad_kwargs}"):
                ui_kit.compute_utopia_clamp(**bad_kwargs)

    def test_02_export_design_tokens_includes_fluid_css_and_dtcg_groups(self) -> None:
        """测试 2：export_design_tokens 产出包含全部 --text-fluid-* / --space-fluid-* 与 DTCG fluidTypography/fluidSpacing。"""
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "fluid_tokens"
            res = ui_kit.export_design_tokens(out_dir, palette_name="warm-editorial", brand_name="清禾流体系统")
            self.assertTrue(res["ok"])

            css_text = Path(res["files"]["tokens_css"]).read_text(encoding="utf-8")
            dtcg = json.loads(Path(res["files"]["dtcg_json"]).read_text(encoding="utf-8"))

            self.assertIn("fluidTypography", dtcg)
            self.assertIn("fluidSpacing", dtcg)
            for name, min_px, max_px, _ in ui_kit.FLUID_TYPE_SCALE:
                expected_clamp = ui_kit.compute_utopia_clamp(min_px, max_px)
                self.assertIn(f"--text-fluid-{name}: {expected_clamp};", css_text)
                self.assertIn(name, dtcg["fluidTypography"])
                self.assertEqual(dtcg["fluidTypography"][name]["$type"], "dimension")
                self.assertEqual(dtcg["fluidTypography"][name]["$value"], expected_clamp)

            for name, min_px, max_px, _ in ui_kit.FLUID_SPACE_SCALE:
                expected_clamp = ui_kit.compute_utopia_clamp(min_px, max_px)
                self.assertIn(f"--space-fluid-{name}: {expected_clamp};", css_text)
                self.assertIn(name, dtcg["fluidSpacing"])
                self.assertEqual(dtcg["fluidSpacing"][name]["$type"], "dimension")
                self.assertEqual(dtcg["fluidSpacing"][name]["$value"], expected_clamp)

            rep = ui_audit.audit_paths([out_dir])
            self.assertEqual(rep["error_count"], 0, rep["findings"])
            self.assertEqual(rep["warning_count"], 0, rep["findings"])

    def test_03_seed_hex_tokens_and_docs_zero_tailwind_high_contrast(self) -> None:
        """测试 3：种子色联动导出令牌（#2B5B4E/analogous）与文档站（#7A2E3A），零 Tailwind 且双模式高对比。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tok_dir = root / "seed_tokens"
            tok_res = ui_kit.export_design_tokens(
                tok_dir,
                seed_hex="#2B5B4E",
                seed_scheme="analogous",
                brand_name="松柏设计系统",
            )
            self.assertTrue(tok_res["ok"])
            self.assertIn("seed:#2B5B4E:analogous", tok_res["palette"])
            for fpath in tok_res["files"].values():
                txt = Path(fpath).read_text(encoding="utf-8")
                self.assertEqual(palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(txt)), [])
            for k, chk in tok_res["wcag_checks"].items():
                self.assertGreaterEqual(chk["ratio"], 4.5, f"令牌对比度不足 {k}: {chk}")
            st_tok = ui_audit.audit_paths([tok_dir])
            self.assertEqual(st_tok["error_count"], 0, st_tok["findings"])
            self.assertEqual(st_tok["warning_count"], 0, st_tok["findings"])

            docs_dir = root / "seed_docs"
            docs_res = ui_kit.export_design_system_docs(
                docs_dir,
                seed_hex="#7A2E3A",
                seed_scheme="split-complementary",
                brand_name="绛红设计系统",
            )
            self.assertTrue(docs_res["ok"])
            self.assertIn("seed:#7A2E3A:split-complementary", docs_res["palette"])
            docs_html = Path(docs_res["files"]["design_system_docs_html"])
            self.assertTrue(docs_html.is_file())
            self.assertEqual(
                palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(docs_html.read_text(encoding="utf-8"))),
                [],
            )
            st_docs = ui_audit.audit_paths([docs_dir])
            self.assertEqual(st_docs["error_count"], 0, st_docs["findings"])
            self.assertEqual(st_docs["warning_count"], 0, st_docs["findings"])

    def test_04_build_responsive_email_curated_and_seed_structure(self) -> None:
        """测试 4：build_responsive_email（策展色板与种子色板双路径）产出 MJML 级表格、MSO 护栏与双模式暗黑规则。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_curated = root / "email_curated.html"
            res1 = ui_kit.build_responsive_email(
                {
                    "brand": "清禾设计工坊",
                    "title": "秋季工程通讯：流体排印与双模式色彩",
                    "cta_label": "查看详细报告",
                    "cta_url": "https://qinghe-studio.example/autumn",
                },
                out_curated,
                palette_name="warm-editorial",
            )
            self.assertTrue(res1["ok"])
            self.assertTrue(res1["has_mso_guards"])
            self.assertGreater(res1["inline_style_count"], 15)
            self.assertIsNone(res1["seed_hex"])
            self.assertEqual(res1["sections"], ["header", "hero", "kpis", "features", "quote", "footer"])
            txt1 = out_curated.read_text(encoding="utf-8")
            self.assertIn('role="presentation"', txt1)
            self.assertIn("<!--[if mso]>", txt1)
            self.assertIn("max-width: 600px", txt1)
            self.assertIn("@media only screen and (max-width: 600px)", txt1)
            self.assertIn("@media (prefers-color-scheme: dark)", txt1)
            self.assertIn('html[data-theme="dark"]', txt1)
            self.assertIn("@media (prefers-reduced-motion: reduce)", txt1)
            self.assertEqual(palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(txt1)), [])

            out_seed = root / "email_seed.html"
            res2 = ui_kit.build_responsive_email(
                {"brand": "松柏研究所", "quote": None},
                out_seed,
                seed_hex="#2B5B4E",
                seed_scheme="analogous",
            )
            self.assertTrue(res2["ok"])
            self.assertEqual(res2["seed_hex"], "#2B5B4E")
            self.assertNotIn("quote", res2["sections"])
            txt2 = out_seed.read_text(encoding="utf-8")
            self.assertEqual(palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(txt2)), [])

    def test_05_responsive_email_passes_strict_static_and_dual_mode_render_audit(self) -> None:
        """测试 5：硬核双模式审计门禁（策展色板邮件 0 Error/0 Warning、APCA/深色/R17–R20/320px/200% 全通过）。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_html = root / "newsletter.html"
            res = ui_kit.build_responsive_email({}, out_html, palette_name="celadon-craft")
            self.assertTrue(res["ok"])

            st = ui_audit.audit_paths([out_html])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            ren = ui_audit.audit_rendered_html(out_html, out_dir=root / "audit_email", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])

            m = ren["metrics"]
            self.assertTrue(m.get("apca_body_ok"), m)
            self.assertTrue(m.get("dark_mode_responded"), m)
            self.assertTrue(m.get("a11y_heading_ok"), m)
            self.assertTrue(m.get("a11y_landmark_ok"), m)
            self.assertTrue(m.get("a11y_form_img_ok"), m)
            self.assertEqual(m["desktop-1440"]["overflowX"], 0)
            self.assertEqual(m["narrow-320"]["overflowX"], 0)
            self.assertEqual(m["desktop-1440-dark"]["overflowX"], 0)
            self.assertEqual(m["narrow-320-dark"]["overflowX"], 0)
            self.assertLessEqual(m.get("zoom_200_overflow_x", 0), 0)

            finding_codes = {f["code"] for f in st["findings"] + ren["findings"]}
            for rcode in ("R17-HEADING-HIERARCHY", "R18-LANDMARK-A11Y", "R19-FORM-LABEL-IMG-ALT", "R20-CVD-SEPARATION"):
                self.assertNotIn(rcode, finding_codes)

    def test_06_seed_responsive_email_passes_dual_mode_render_audit(self) -> None:
        """测试 6：动态种子色（#7A2E3A）生成的响应式邮件同样通过静态与双模式真渲染审计零告警。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            out_html = root / "seed_newsletter.html"
            res = ui_kit.build_responsive_email(
                {
                    "brand": "绛红出版实验室",
                    "title": "单种子色动态主题上线通知",
                    "lead": "一套种子色自动驱动网页文档站与跨客户端响应式邮件。",
                },
                out_html,
                seed_hex="#7A2E3A",
                seed_scheme="tonal",
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["seed_hex"], "#7A2E3A")

            st = ui_audit.audit_paths([out_html])
            self.assertEqual(st["error_count"], 0, st["findings"])
            self.assertEqual(st["warning_count"], 0, st["findings"])

            ren = ui_audit.audit_rendered_html(out_html, out_dir=root / "audit_seed_email", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            self.assertTrue(ren["metrics"].get("apca_body_ok"))
            self.assertTrue(ren["metrics"].get("dark_mode_responded"))
            self.assertEqual(ren["metrics"]["narrow-320"]["overflowX"], 0)
            self.assertEqual(ren["metrics"]["narrow-320-dark"]["overflowX"], 0)

    def test_07_cli_email_and_tokens_with_seed_end_to_end(self) -> None:
        """测试 7：CLI `ui_kit.py email --seed ...` 与 `ui_kit.py tokens --seed ...` 端到端命令行验证。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            email_out = root / "cli_email.html"
            em_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "email",
                    "--brand", "松柏工坊",
                    "--title", "春季设计系统更新通讯",
                    "--lead", "全面支持 Utopia 流体排印与单种子动态主题。",
                    "--cta-label", "立即查阅",
                    "--cta-url", "https://songbai.example/spring",
                    "--seed", "#2B5B4E",
                    "--seed-scheme", "analogous",
                    "--out", str(email_out),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(em_proc.returncode, 0, em_proc.stderr)
            em_data = json.loads(em_proc.stdout)
            self.assertTrue(em_data["ok"])
            self.assertEqual(em_data["seed_hex"], "#2B5B4E")
            self.assertTrue(em_data["has_mso_guards"])
            self.assertTrue(email_out.is_file())
            em_text = email_out.read_text(encoding="utf-8")
            self.assertIn("松柏工坊", em_text)
            self.assertIn("春季设计系统更新通讯", em_text)

            tok_dir = root / "cli_tok"
            tok_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "tokens",
                    "--seed", "#2B5B4E",
                    "--seed-scheme", "split-complementary",
                    "--out-dir", str(tok_dir),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(tok_proc.returncode, 0, tok_proc.stderr)
            tok_data = json.loads(tok_proc.stdout)
            self.assertTrue(tok_data["ok"])
            self.assertIn("seed:#2B5B4E:split-complementary", tok_data["palette"])
            css_text = Path(tok_data["files"]["tokens_css"]).read_text(encoding="utf-8")
            self.assertIn("--text-fluid-base:", css_text)
            self.assertIn("--space-fluid-2xl:", css_text)


if __name__ == "__main__":
    unittest.main()
