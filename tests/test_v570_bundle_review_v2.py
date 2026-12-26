"""yf-design v5.7.0 M2 验收测试：11 阶段全栈编排器 + 跨资产 OKLCH 品牌 DNA 审计 + 交互式滑块审阅看板 v2。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from _common import open_browser  # noqa: E402
import project_bundle  # noqa: E402
import qr_svg  # noqa: E402
import review_board  # noqa: E402
import ui_audit  # noqa: E402


class V570BundleAndReviewV2Tests(unittest.TestCase):
    def test_01_stage_order_11_stages_and_all_aliases(self) -> None:
        """1. STAGE_ORDER 精确为 11 阶段，且全部别名可通过 _normalize_only_filter 解析。"""
        expected_order = (
            "figures",
            "editorial_charts",
            "paper",
            "audit",
            "poster",
            "graphical_abstract",
            "cards",
            "ui_kit",
            "brand",
            "brand_collateral",
            "review",
        )
        self.assertEqual(project_bundle.STAGE_ORDER, expected_order)
        self.assertEqual(len(project_bundle.STAGE_ORDER), 11)

        alias_expectations = {
            "figures": "figures",
            "figure": "figures",
            "editorial_charts": "editorial_charts",
            "editorial-charts": "editorial_charts",
            "editorial": "editorial_charts",
            "charts": "editorial_charts",
            "storyboard": "editorial_charts",
            "paper": "paper",
            "audit": "audit",
            "poster": "poster",
            "graphical_abstract": "graphical_abstract",
            "graphical-abstract": "graphical_abstract",
            "ga": "graphical_abstract",
            "cards": "cards",
            "social-cards": "cards",
            "social_cards": "cards",
            "ui_kit": "ui_kit",
            "ui-kit": "ui_kit",
            "ui": "ui_kit",
            "brand": "brand",
            "brand_collateral": "brand_collateral",
            "brand-collateral": "brand_collateral",
            "collateral": "brand_collateral",
            "review": "review",
        }
        for alias, canonical in alias_expectations.items():
            resolved = project_bundle._normalize_only_filter([alias])
            self.assertEqual(resolved, {canonical}, f"别名 {alias!r} 解析错误：{resolved}")

        with self.assertRaises(ValueError):
            project_bundle._normalize_only_filter(["unknown_stage_xyz"])

    def test_02_init_flagship_scaffold_and_validate(self) -> None:
        """2. init_bundle_project(mode='flagship') 脚手架生成与 validate_bundle_config 校验通过。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-flagship-init-") as td:
            proj_dir = Path(td) / "flagship_demo"
            res = project_bundle.init_bundle_project(
                proj_dir,
                mode="flagship",
                title="清禾全栈品牌与视觉交付旗舰工程",
                author="林知行",
                palette="warm-editorial",
                brand_name="清禾数字工坊",
                as_yaml=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["mode"], "flagship")
            self.assertEqual(Path(res["config_path"]).name, "yf-project.yaml")
            for fp in res["files"]:
                self.assertTrue(Path(fp).is_file(), f"脚手架文件缺失：{fp}")

            val = project_bundle.validate_bundle_config(proj_dir)
            self.assertTrue(val["ok"], val)
            self.assertEqual(
                val["stages"],
                ["editorial_charts", "cards", "ui_kit", "brand", "brand_collateral", "review"],
            )

    def test_03_e2e_run_bundle_new_stages_and_brand_dna_audit(self) -> None:
        """3. 端到端运行 run_bundle（editorial_charts + cards + ui_kit + brand_collateral + review）与品牌 DNA 审计。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-e2e-") as td:
            proj_dir = Path(td) / "flagship_e2e"
            init_res = project_bundle.init_bundle_project(
                proj_dir,
                mode="flagship",
                title="清禾全栈视觉系统",
                author="林知行",
                palette="warm-editorial",
                brand_name="清禾工坊",
                as_yaml=False,
            )
            self.assertTrue(init_res["ok"], init_res)

            out_dir = proj_dir / "dist"
            manifest = project_bundle.run_bundle(
                proj_dir,
                out_dir=out_dir,
                only={"editorial_charts", "cards", "ui_kit", "brand_collateral", "review"},
            )
            self.assertTrue(manifest["ok"], manifest)

            step_status = {s["name"]: s["status"] for s in manifest["steps"]}
            for ran in ("editorial_charts", "cards", "ui_kit", "brand_collateral", "review"):
                self.assertEqual(step_status[ran], "ok", manifest["steps"])

            artifacts = manifest["artifacts"]
            for key in (
                "editorial_chart_kpi_growth_svg",
                "editorial_chart_kpi_growth_png",
                "editorial_chart_kpi_growth_html",
                "cards_pdf",
                "cards_overview_grid",
                "ui_kit_tokens_css",
                "ui_kit_design_system_html",
                "ui_kit_scaffold_landing",
                "brand_collateral_card_front_png",
                "brand_collateral_letterhead_docx",
                "brand_collateral_email_signature",
                "brand_dna_audit_json",
                "review_html",
            ):
                self.assertIn(key, artifacts, f"缺少产物键 {key}: {list(artifacts.keys())}")
                p = Path(artifacts[key])
                self.assertTrue(p.is_file() and p.stat().st_size > 0, f"产物缺失或为空 {key}: {p}")

            # 校验 audits/brand_dna_audit.json 与 bundle_manifest.json["brand_dna_audit"]
            dna_file = out_dir / "audits" / "brand_dna_audit.json"
            self.assertTrue(dna_file.is_file())
            dna_disk = json.loads(dna_file.read_text(encoding="utf-8"))
            dna_manifest = manifest["brand_dna_audit"]
            self.assertTrue(dna_disk["ok"], dna_disk)
            self.assertTrue(dna_manifest["ok"], dna_manifest)
            self.assertEqual(dna_disk["tailwind_leaks"], [])
            self.assertEqual(dna_manifest["tailwind_leaks"], [])
            self.assertGreater(dna_disk["scanned_files"], 0)
            self.assertGreaterEqual(dna_disk["consistency_score"], 50)

            # 校验 review.html 自动捕获了 brand_dna_audit.json 并渲染了领域筛选胶囊
            review_text = Path(artifacts["review_html"]).read_text(encoding="utf-8")
            self.assertIn("brand_dna_audit.json", review_text)
            self.assertIn("domain-bar", review_text)

    def test_04_brand_dna_audit_negative_tailwind_leak(self) -> None:
        """4. audit_bundle_brand_dna 负向拦截测试：植入含 #3B82F6 Tailwind 禁止色后精准报错。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-dna-neg-") as td:
            out_dir = Path(td)
            (out_dir / "clean.css").write_text(
                ":root { --yf-accent: #B84A27; background: #F7F4EE; color: #1C1917; }\n",
                encoding="utf-8",
            )
            (out_dir / "leaked_page.html").write_text(
                "<!doctype html><html><head><style>.btn{background:#3B82F6;color:#fff;}</style></head><body>Hi</body></html>",
                encoding="utf-8",
            )
            # before* 文件应被跳过不参与报错
            (out_dir / "before_legacy.html").write_text(
                "<!doctype html><html><head><style>body{color:#64748B;}</style></head><body>Old</body></html>",
                encoding="utf-8",
            )

            audit = project_bundle.audit_bundle_brand_dna(out_dir, palette_name="warm-editorial")
            self.assertFalse(audit["ok"], audit)
            self.assertGreaterEqual(audit["error_count"], 1, audit)
            self.assertEqual(audit["scanned_files"], 2, audit)
            leaked_files = [item["file"] for item in audit["tailwind_leaks"]]
            self.assertIn("leaked_page.html", leaked_files)
            self.assertNotIn("before_legacy.html", leaked_files)
            self.assertIn("#3B82F6", audit["tailwind_leaks"][0]["hexes"])

    def _build_demo_board_with_slider_and_domains(self, root: Path) -> tuple[Path, dict]:
        (root / "brand").mkdir(parents=True)
        (root / "editorial_charts").mkdir(parents=True)
        (root / "posters").mkdir(parents=True)
        (root / "ui_kit").mkdir(parents=True)
        (root / "docs").mkdir(parents=True)
        (root / "audits").mkdir(parents=True)

        before_img = root / "ui_kit" / "landing_before.png"
        after_img = root / "ui_kit" / "landing_after.png"
        Image.new("RGB", (640, 400), (140, 148, 160)).save(before_img)
        Image.new("RGB", (640, 400), (184, 74, 39)).save(after_img)

        Image.new("RGB", (480, 320), (31, 94, 81)).save(root / "editorial_charts" / "growth_chart.png")
        Image.new("RGB", (480, 640), (184, 74, 39)).save(root / "posters" / "launch_poster.png")
        qr_svg.generate_qr_svg("https://example.org/brand", root / "brand" / "brand_qr.svg", palette_name="warm-editorial")
        (root / "docs" / "handbook.pdf").write_bytes(b"%PDF-1.7\n%demo\n")
        (root / "ui_kit" / "scaffold_landing.html").write_text(
            "<!doctype html><html><body><h1>Landing</h1></body></html>",
            encoding="utf-8",
        )
        (root / "audits" / "brand_dna_audit.json").write_text(
            json.dumps({"ok": True, "error_count": 0, "warning_count": 0, "issues": []}, ensure_ascii=False),
            encoding="utf-8",
        )

        review_html = root / "review.html"
        res = review_board.build_review_board(
            root,
            review_html,
            title="v5.7.0 交互式对比审阅看板",
            palette_name="warm-editorial",
            comparisons=[
                {
                    "title": "首页视觉改版对比",
                    "before_img": str(before_img),
                    "after_img": str(after_img),
                    "before_label": "改版前",
                    "after_label": "改版后",
                    "caption": "引入 OKLCH 暖编辑色板与大三度字阶后对比度与视觉层次显著提升。",
                }
            ],
        )
        return review_html, res

    def test_05_review_board_v2_slider_and_domains_zero_error_zero_warning(self) -> None:
        """5. 带前后对比滑块与领域筛选胶囊的 review.html 通过 ui_audit 静态+真浏览器 0 Error / 0 Warning。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-board-audit-") as td:
            review_html, res = self._build_demo_board_with_slider_and_domains(Path(td))
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["counts"]["comparisons"], 1)

            html_text = review_html.read_text(encoding="utf-8")
            self.assertIn('data-section="comparisons"', html_text)
            self.assertIn('class="ba-stage"', html_text)
            self.assertIn('class="ba-range"', html_text)
            self.assertIn('class="domain-bar"', html_text)
            self.assertIn('data-domain="brand"', html_text)
            self.assertIn('data-domain="charts"', html_text)

            static_res = ui_audit.audit_paths([review_html])
            self.assertTrue(static_res["ok"], static_res)
            self.assertEqual(static_res["error_count"], 0, static_res)
            self.assertEqual(static_res["warning_count"], 0, static_res)

            rendered = ui_audit.audit_rendered_html(review_html, check_dark=True)
            self.assertTrue(rendered["ok"], rendered)
            self.assertEqual(rendered["error_count"], 0, rendered["findings"])
            self.assertEqual(rendered["warning_count"], 0, rendered["findings"])
            self.assertTrue(rendered["metrics"].get("dark_mode_responded"), rendered["metrics"])

    def test_06_playwright_real_browser_slider_and_domain_pill_interaction(self) -> None:
        """6. Playwright 真浏览器交互测试：拖动滑块实时更新 --pos 为 75%，点击领域胶囊精准筛选卡片。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-pw-inter-") as td:
            review_html, _ = self._build_demo_board_with_slider_and_domains(Path(td))
            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 1280, "height": 900}, offline=True)
                try:
                    page.goto(review_html.resolve().as_uri(), wait_until="load")

                    # 1. 修改 .ba-range 滑块值为 75 并派发 input 事件，断言 --pos 变为 "75%"
                    page.evaluate("""() => {
                        const r = document.querySelector('.ba-range');
                        r.value = '75';
                        r.dispatchEvent(new Event('input', { bubbles: true }));
                    }""")
                    pos_val = page.evaluate(
                        "() => document.querySelector('.ba-stage').style.getPropertyValue('--pos').trim()"
                    )
                    readout_val = page.evaluate(
                        "() => document.querySelector('.ba-readout').textContent.trim()"
                    )
                    self.assertEqual(pos_val, "75%")
                    self.assertEqual(readout_val, "75%")

                    # 2. 点击 brand 领域胶囊，断言 aria-pressed="true" 且非 brand 卡片全部被隐藏
                    page.click('.domain-pill[data-domain="brand"]')
                    brand_pressed = page.get_attribute('.domain-pill[data-domain="brand"]', "aria-pressed")
                    all_pressed = page.get_attribute('.domain-pill[data-domain="all"]', "aria-pressed")
                    self.assertEqual(brand_pressed, "true")
                    self.assertEqual(all_pressed, "false")

                    visibility_check = page.evaluate("""() => {
                        const cards = Array.from(document.querySelectorAll('.card[data-domain]'));
                        const brandVisible = cards.filter(c => c.dataset.domain === 'brand' && !c.hidden).length;
                        const otherVisible = cards.filter(c => c.dataset.domain !== 'brand' && !c.hidden).length;
                        return { brandVisible, otherVisible };
                    }""")
                    self.assertGreaterEqual(visibility_check["brandVisible"], 1)
                    self.assertEqual(visibility_check["otherVisible"], 0)
                finally:
                    page.close()

    def test_07_review_board_cli_compare_json(self) -> None:
        """7. review_board.py --compare ... --json CLI 正常输出含 counts['comparisons'] == 1。"""
        with tempfile.TemporaryDirectory(prefix="yf-v570-cli-cmp-") as td:
            root = Path(td)
            (root / "img").mkdir()
            b_img = root / "img" / "before.png"
            a_img = root / "img" / "after.png"
            Image.new("RGB", (320, 200), (150, 150, 150)).save(b_img)
            Image.new("RGB", (320, 200), (184, 74, 39)).save(a_img)
            out_html = root / "review.html"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = review_board.main([
                    str(root),
                    "--out",
                    str(out_html),
                    "--compare",
                    f"登录页重设计|{b_img}|{a_img}|旧版|新版",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            meta = json.loads(buf.getvalue())
            self.assertTrue(meta["ok"], meta)
            self.assertEqual(meta["counts"]["comparisons"], 1)
            html_text = out_html.read_text(encoding="utf-8")
            self.assertIn("登录页重设计", html_text)
            self.assertIn("旧版", html_text)
            self.assertIn("新版", html_text)

    def test_08_classify_asset_domain_coverage(self) -> None:
        """8. _classify_asset_domain 覆盖 6 大语义领域分类准确性。"""
        self.assertEqual(review_board._classify_asset_domain("brand_collateral/business_card_front.png", "visuals"), "brand")
        self.assertEqual(review_board._classify_asset_domain("brand/logo_primary.svg", "visuals"), "brand")
        self.assertEqual(review_board._classify_asset_domain("editorial_charts/kpi_growth.svg", "visuals"), "charts")
        self.assertEqual(review_board._classify_asset_domain("figures/exp_bar.png", "visuals"), "charts")
        self.assertEqual(review_board._classify_asset_domain("cards/slide_01.png", "visuals"), "posters")
        self.assertEqual(review_board._classify_asset_domain("poster/conference_poster.png", "visuals"), "posters")
        self.assertEqual(review_board._classify_asset_domain("ui_kit/preview.html", "pages"), "ui")
        self.assertEqual(review_board._classify_asset_domain("pages/home.html", "pages"), "ui")
        self.assertEqual(review_board._classify_asset_domain("paper/thesis.pdf", "documents"), "docs")
        self.assertEqual(review_board._classify_asset_domain("audits/brand_dna_audit.json", "reports"), "audits")


if __name__ == "__main__":
    unittest.main()
