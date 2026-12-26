"""yf-design v5.1.0 支柱 1（ui_kit.py + ui_audit.py DTCG 校验 + yf_design.py 路由）全量验收测试。"""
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
import ui_kit
import yf_design


class V510UiKitTests(unittest.TestCase):
    def test_export_design_tokens_four_artifacts_and_dtcg_valid(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "tokens"
            res = ui_kit.export_design_tokens(out_dir, palette_name="warm-editorial", brand_name="清禾设计系统")
            self.assertTrue(res["ok"])
            dtcg_path = Path(res["files"]["dtcg_json"])
            css_path = Path(res["files"]["tokens_css"])
            tw_path = Path(res["files"]["tailwind_css"])
            html_path = Path(res["files"]["design_system_html"])
            for p in (dtcg_path, css_path, tw_path, html_path):
                self.assertTrue(p.is_file(), f"缺少产出文件：{p}")

            dtcg = json.loads(dtcg_path.read_text(encoding="utf-8"))
            self.assertIn("color", dtcg)
            self.assertIn("accent", dtcg["color"]["primitive"])
            self.assertIn("950", dtcg["color"]["primitive"]["accent"])
            self.assertIn("neutral", dtcg["color"]["primitive"])
            self.assertIn("light", dtcg["color"]["semantic"])
            self.assertIn("dark", dtcg["color"]["semantic"])
            self.assertEqual(dtcg["color"]["semantic"]["light"]["bg"]["$type"], "color")
            self.assertIn("typography", dtcg)
            self.assertIn("spacing", dtcg)
            self.assertIn("radius", dtcg)
            self.assertIn("elevation", dtcg)

            tw_text = tw_path.read_text(encoding="utf-8")
            css_text = css_path.read_text(encoding="utf-8")
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("@theme {", tw_text)
            self.assertIn("--color-brand-500:", tw_text)
            self.assertIn("--color-pass:", tw_text)
            self.assertIn("--color-warn:", tw_text)
            self.assertIn("--color-fail:", tw_text)
            self.assertEqual(palette.detect_tailwind_hexes(ui_audit.HEX_RE.findall(tw_text)), [])

            # 回归断言：真等宽 --font-mono（禁止 Bahnschrift 冒充）+ Switch 开关 + 表格防塌缩 min-width
            mono_dtcg = dtcg["typography"]["font-mono"]["$value"]
            self.assertIn("monospace", mono_dtcg)
            self.assertNotIn("Bahnschrift", mono_dtcg)
            self.assertIn("monospace", css_text)
            self.assertNotIn("Bahnschrift", css_text)
            self.assertIn("monospace", tw_text)
            self.assertNotIn("Bahnschrift", tw_text)
            self.assertIn('role="switch"', html_text)
            self.assertIn('aria-checked="true"', html_text)
            self.assertIn(".table-wrap table", html_text)
            self.assertIn("min-width: 600px", html_text)

            rep = ui_audit.audit_paths([dtcg_path, css_path, tw_path, html_path])
            self.assertEqual(rep["error_count"], 0, rep["findings"])
            self.assertEqual(rep["warning_count"], 0, rep["findings"])

    def test_export_design_tokens_from_reference_image(self) -> None:
        from PIL import Image, ImageDraw

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            ref_img = root / "ref.png"
            img = Image.new("RGB", (180, 120), (244, 239, 230))
            draw = ImageDraw.Draw(img)
            draw.rectangle((18, 18, 162, 60), fill=(31, 94, 81))
            draw.rectangle((18, 72, 110, 104), fill=(184, 74, 39))
            img.save(ref_img)

            out_dir = root / "ref_tokens"
            res = ui_kit.export_design_tokens(out_dir, reference_image=ref_img, brand_name="青瓷工坊")
            self.assertTrue(res["ok"])
            self.assertIn("reference:ref.png", res["palette"])
            rep = ui_audit.audit_paths([out_dir])
            self.assertEqual(rep["error_count"], 0, rep["findings"])
            self.assertEqual(rep["warning_count"], 0, rep["findings"])

    def test_design_system_html_passes_ui_audit_render_dual_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "ds"
            res = ui_kit.export_design_tokens(out_dir, palette_name="celadon-craft")
            ds_html = Path(res["files"]["design_system_html"])
            ren = ui_audit.audit_rendered_html(ds_html, out_dir=out_dir / "audit", check_dark=True)
            self.assertEqual(ren["error_count"], 0, ren["findings"])
            self.assertEqual(ren["warning_count"], 0, ren["findings"])
            self.assertTrue(ren["metrics"].get("dark_mode_responded"))

    def test_scaffold_landing_and_dashboard_pass_render_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for tpl in ("landing", "dashboard"):
                out_html = root / f"{tpl}.html"
                res = ui_kit.scaffold_ui_page(tpl, out_html, palette_name="warm-editorial")
                self.assertTrue(res["ok"])
                text = out_html.read_text(encoding="utf-8")
                if tpl == "dashboard":
                    self.assertIn("<svg", text)
                    self.assertIn("chart-scroll", text)
                    self.assertIn("46.7", text)
                st = ui_audit.audit_paths([out_html])
                self.assertEqual(st["error_count"], 0, st["findings"])
                self.assertEqual(st["warning_count"], 0, st["findings"])
                ren = ui_audit.audit_rendered_html(out_html, out_dir=root / f"audit_{tpl}", check_dark=True)
                self.assertEqual(ren["error_count"], 0, ren["findings"])
                self.assertEqual(ren["warning_count"], 0, ren["findings"])
                self.assertTrue(ren["metrics"].get("dark_mode_responded"))

    def test_scaffold_docs_and_pricing_pass_render_audit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for tpl in ("docs", "pricing"):
                out_html = root / f"{tpl}.html"
                res = ui_kit.scaffold_ui_page(tpl, out_html, palette_name="cobalt-press")
                self.assertTrue(res["ok"])
                text = out_html.read_text(encoding="utf-8")
                if tpl == "pricing":
                    self.assertIn("billAnnual", text)
                    self.assertIn("<details", text)
                    self.assertIn("badge-accent", text)
                    self.assertIn("按年省 20%", text)
                st = ui_audit.audit_paths([out_html])
                self.assertEqual(st["error_count"], 0, st["findings"])
                self.assertEqual(st["warning_count"], 0, st["findings"])
                ren = ui_audit.audit_rendered_html(out_html, out_dir=root / f"audit_{tpl}", check_dark=True)
                self.assertEqual(ren["error_count"], 0, ren["findings"])
                self.assertEqual(ren["warning_count"], 0, ren["findings"])
                self.assertTrue(ren["metrics"].get("dark_mode_responded"))

    def test_redesign_compare_before_dirty_vs_after_clean(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            before_html = root / "before_dirty.html"
            before_html.write_text(
                """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><style>
                body { font-size: 13px; color: #64748B; background: #F8FAFC; margin: 0; }
                .hero { width: 420px; background: linear-gradient(90deg, #3B82F6, #8B5CF6); color: #94A3B8; }
                button { outline: none; height: 18px; background: #3B82F6; color: #60A5FA; }
                </style></head><body><div class="hero"><h1>旧版页面</h1><button>提交</button></div></body></html>""",
                encoding="utf-8",
            )
            after_html = root / "after_clean.html"
            ui_kit.scaffold_ui_page("landing", after_html, palette_name="warm-editorial")

            cmp_dir = root / "compare_out"
            res = ui_kit.build_redesign_compare(before_html, after_html, cmp_dir)
            self.assertTrue(res["ok"])
            self.assertGreater(
                res["before"]["static"]["error_count"] + res["before"]["rendered"]["error_count"],
                0,
            )
            self.assertEqual(res["after"]["static"]["error_count"], 0)
            self.assertEqual(res["after"]["static"]["warning_count"], 0)
            self.assertEqual(res["after"]["rendered"]["error_count"], 0)
            self.assertEqual(res["after"]["rendered"]["warning_count"], 0)

            cmp_html = Path(res["files"]["compare_html"])
            self.assertTrue(cmp_html.is_file())
            cmp_text = cmp_html.read_text(encoding="utf-8")
            self.assertIn("shot-frame-desktop", cmp_text)
            self.assertIn("shot-frame-mobile", cmp_text)
            self.assertIn("table-compare", cmp_text)
            cmp_audit = ui_audit.audit_paths([cmp_html])
            self.assertEqual(cmp_audit["error_count"], 0, cmp_audit["findings"])
            self.assertEqual(cmp_audit["warning_count"], 0, cmp_audit["findings"])
            cmp_ren = ui_audit.audit_rendered_html(cmp_html, out_dir=cmp_dir / "audit_cmp", check_dark=True)
            self.assertEqual(cmp_ren["error_count"], 0, cmp_ren["findings"])
            self.assertEqual(cmp_ren["warning_count"], 0, cmp_ren["findings"])

    def test_ui_audit_dtcg_detects_dirty_tailwind_and_low_contrast(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bad_dtcg = Path(td) / "bad.dtcg.json"
            bad_dtcg.write_text(
                json.dumps(
                    {
                        "color": {
                            "primitive": {
                                "accent": {
                                    "500": {"$type": "color", "$value": "#3B82F6"},
                                }
                            },
                            "semantic": {
                                "light": {
                                    "bg": {"$type": "color", "$value": "#FFFFFF"},
                                    "fg": {"$type": "color", "$value": "#AAAAAA"},
                                }
                            },
                        },
                        "spacing": {
                            "broken": {"$value": "8px"},
                        },
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            rep = ui_audit.audit_paths([bad_dtcg])
            codes = {f["code"] for f in rep["findings"]}
            self.assertIn("dtcg-tailwind-default", codes)
            self.assertIn("dtcg-low-contrast", codes)
            self.assertIn("dtcg-missing-type", codes)
            self.assertFalse(rep["ok"])

    def test_ui_kit_cli_tokens_and_scaffold_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tok_proc = subprocess.run(
                [sys.executable, str(SCRIPTS / "ui_kit.py"), "tokens", "--out-dir", str(root / "tok"), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(tok_proc.returncode, 0, tok_proc.stderr)
            tok_data = json.loads(tok_proc.stdout)
            self.assertTrue(tok_data["ok"])
            self.assertTrue(Path(tok_data["files"]["dtcg_json"]).is_file())

            scf_proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_kit.py"),
                    "scaffold",
                    "landing",
                    "--out",
                    str(root / "landing.html"),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(scf_proc.returncode, 0, scf_proc.stderr)
            scf_data = json.loads(scf_proc.stdout)
            self.assertTrue(scf_data["ok"])
            self.assertTrue(Path(scf_data["output"]).is_file())

    def test_yf_design_ui_kit_route_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("ui-kit"), "ui_kit.py")
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "yf_design.py"), "ui-kit", "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("tokens", proc.stdout)
        self.assertIn("scaffold", proc.stdout)
        self.assertIn("compare", proc.stdout)

    def test_ui_kit_zero_heavy_imports_at_module_load(self) -> None:
        code = (
            "import sys; "
            f"sys.path.insert(0, {str(SCRIPTS)!r}); "
            "import ui_kit; "
            "heavy = [m for m in ('playwright', 'matplotlib', 'pymupdf', 'fitz', 'docx') if m in sys.modules]; "
            "print(','.join(heavy))"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stdout.strip(), "", f"检测到顶层重依赖：{proc.stdout.strip()}")


if __name__ == "__main__":
    unittest.main()
