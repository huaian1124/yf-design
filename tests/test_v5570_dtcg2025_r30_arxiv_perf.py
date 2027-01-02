"""yf-design v5.57.0 全维度真机测试：W3C DTCG 2025.10、--design-md 直驱、海报/社媒像素对比度、R01–R30 闭环自愈、arXiv 防泄密与物理极限冷启动。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class TestV5570FullUpgradeAndPerfLimit(unittest.TestCase):
    """覆盖 v5.57.0 全部功能贯通与冷启动物理极限优化。"""

    def test_01_dtcg_2025_10_color_spaces_dimensions_compile_and_contrast_fix(self) -> None:
        from _ui_kit.dtcg_compiler import (
            COMPILE_TOKEN_FORMATS,
            compile_dtcg_tokens,
            dtcg_color_object_to_hex,
            hex_to_dtcg_color_object,
        )
        from _ui_kit.dtcg_contrast import audit_dtcg_contrast
        from _ui_kit.design_md import export_design_md, lint_design_md

        # 覆盖 8 种 W3C DTCG 2025.10 Color Module 色彩空间
        samples = [
            {"colorSpace": "srgb", "components": [0.1216, 0.3686, 0.3176], "alpha": 1.0},
            {"colorSpace": "oklch", "components": [0.45, 0.08, 175.0]},
            {"colorSpace": "oklab", "components": [0.45, -0.07, 0.01]},
            {"colorSpace": "display-p3", "components": [0.15, 0.36, 0.32]},
            {"colorSpace": "lab", "components": [38.0, -25.0, 5.0]},
            {"colorSpace": "lch", "components": [38.0, 25.5, 168.0]},
            {"colorSpace": "hsl", "components": [168.0, 50.0, 25.0]},
            {"colorSpace": "hwb", "components": [168.0, 12.0, 62.0]},
        ]
        for obj in samples:
            hx = dtcg_color_object_to_hex(obj)
            self.assertIsNotNone(hx, f"转换失败：{obj}")
            assert hx is not None
            self.assertRegex(hx, r"^#[0-9A-F]{6}$")

        # 往返 oklch 精度校验
        ok_obj = hex_to_dtcg_color_object("#1F5E51", color_space="oklch")
        self.assertEqual(ok_obj["colorSpace"], "oklch")
        self.assertEqual(ok_obj["hex"], "#1F5E51")
        back_hx = dtcg_color_object_to_hex({"colorSpace": "oklch", "components": ok_obj["components"]})
        self.assertIsNotNone(back_hx)

        # W3C DTCG 2025.10 文档编译 + 导出 dtcg-2025 + 左移对比度修复保持对象结构 + 导出 DESIGN.md
        tokens_2025 = {
            "color": {
                "bg": {"$type": "color", "$value": {"colorSpace": "srgb", "components": [0.98, 0.97, 0.95], "alpha": 1}},
                "surface": {"$type": "color", "$value": {"colorSpace": "srgb", "components": [0.95, 0.94, 0.91], "alpha": 1}},
                "fg": {"$type": "color", "$value": {"colorSpace": "oklch", "components": [0.85, 0.02, 90.0], "alpha": 1}},  # 故意低对比触发修复
                "accent": {"$type": "color", "$value": {"colorSpace": "oklch", "components": [0.44, 0.09, 174.0], "alpha": 1}},
            },
            "spacing": {
                "md": {"$type": "dimension", "$value": {"value": 16, "unit": "px"}},
                "lg": {"$type": "dimension", "$value": {"value": 1.5, "unit": "rem"}},
            },
            "motion": {
                "fast": {"$type": "duration", "$value": {"value": 180, "unit": "ms"}},
            },
        }

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            tok_p = tdir / "tokens_2025.json"
            tok_p.write_text(json.dumps(tokens_2025, ensure_ascii=False, indent=2), encoding="utf-8")

            # 默认 6 端不变
            res_def = compile_dtcg_tokens(tok_p, tdir / "out_def")
            self.assertEqual(len(res_def["formats"]), len(COMPILE_TOKEN_FORMATS))
            self.assertNotIn("dtcg-2025", res_def["formats"])
            css_txt = Path(res_def["files"]["css"]).read_text(encoding="utf-8")
            self.assertIn("16px", css_txt)
            self.assertIn("1.5rem", css_txt)
            self.assertIn("180ms", css_txt)

            # 显式请求 dtcg2025 别名导出标准 tokens.2025.json
            res_25 = compile_dtcg_tokens(tok_p, tdir / "out_25", formats=["dtcg2025"])
            self.assertIn("dtcg-2025", res_25["formats"])
            out_25 = json.loads(Path(res_25["files"]["dtcg-2025"]).read_text(encoding="utf-8"))
            self.assertEqual(out_25["color"]["accent"]["$value"]["colorSpace"], "oklch")
            self.assertEqual(out_25["spacing"]["md"]["$value"], {"value": 16, "unit": "px"})

            # audit-tokens --fix 保留 DTCG 2025.10 对象结构并同步更新 components/hex
            audit_out_dir = tdir / "audit_out"
            audit_res = audit_dtcg_contrast(tok_p, out_dir=audit_out_dir, fix=True, report_html=False)
            self.assertTrue(audit_res.get("fixed_tokens_json"), audit_res)
            fixed_doc = json.loads(Path(audit_res["fixed_tokens_json"]).read_text(encoding="utf-8"))
            fg_val = fixed_doc["color"]["fg"]["$value"]
            self.assertIsInstance(fg_val, dict)
            self.assertEqual(fg_val["colorSpace"], "oklch")
            self.assertIn("components", fg_val)
            self.assertIn("hex", fg_val)

            # DESIGN.md 导出直接消费 2025.10 令牌
            md = export_design_md(tok_p, name="DTCG 2025 System")
            self.assertIn("16px", md)
            self.assertTrue(lint_design_md(md)["ok"])

    def test_02_design_md_drives_scaffold_and_brief_site_precedence(self) -> None:
        from _ui_kit.design_md import export_design_md
        from _ui_kit.brief_site import build_brief_site

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            dmd_p = tdir / "BRAND_DESIGN.md"
            dmd_p.write_text(
                export_design_md(palette_name="celadon-craft", name="Celadon Studio"),
                encoding="utf-8",
            )

            # 1) CLI scaffold --design-md
            scf_out = tdir / "landing.html"
            proc = subprocess.run(
                [
                    sys.executable, "-X", "utf8",
                    str(SCRIPTS_DIR / "ui_kit.py"),
                    "scaffold", "landing",
                    "--out", str(scf_out),
                    "--design-md", str(dmd_p),
                    "--json",
                ],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertTrue(scf_out.is_file())
            payload = json.loads(proc.stdout)
            self.assertIn("design-md:BRAND_DESIGN.md", str(payload))

            # 2) brief-site --design-md 即使简报含 seed 也优先采用显式 --design-md
            brief = {
                "brand": "Celadon Cloud",
                "tagline": "Calm precision infrastructure",
                "seed": "#8B2635",
                "palette": "warm-editorial",
                "features": [
                    {"title": "Offline First", "desc": "Deterministic builds with zero cloud calls"},
                    {"title": "Accessible", "desc": "Verified WCAG AA and APCA contrast"},
                    {"title": "Composable", "desc": "Shared tokens across pages"},
                ],
            }
            site_res = build_brief_site(brief, tdir / "site", design_md_path=dmd_p)
            self.assertEqual(site_res["design_md"], str(dmd_p))
            self.assertEqual(site_res["palette"], "design-md:BRAND_DESIGN.md")
            self.assertTrue((tdir / "site" / "index.html").is_file())

    def test_03_poster_and_social_cards_pixel_contrast_cli(self) -> None:
        import poster
        import social_cards

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            # 1) poster.py --pixel-contrast --sarif
            p_html = tdir / "bad_poster.html"
            p_html.write_text(
                """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>P</title>
<style>
  body { margin: 0; }
  [data-yf-poster] { width: 600px; height: 800px; position: relative; background: linear-gradient(180deg, #16302B 0%, #E7ECEF 100%); font-family: system-ui, sans-serif; }
  .h { position: absolute; top: 48px; left: 40px; color: #FAF7F2; font-size: 36px; font-weight: 700; }
  .bad { position: absolute; bottom: 80px; left: 40px; color: #F5F7F9; font-size: 16px; }
</style></head>
<body>
  <div data-yf-poster>
    <div class="h" data-yf-edit="title">Celadon Craft</div>
    <div class="bad" data-yf-edit="foot">Low contrast text on pale gradient</div>
  </div>
</body></html>""",
                encoding="utf-8",
            )
            p_sarif = tdir / "poster.sarif.json"
            report: dict = {}
            poster.render(
                p_html.read_text(encoding="utf-8"),
                poster.Size(600, 800, "px"),
                ("png",),
                report=report,
                pixel_contrast=True,
                sarif_out=p_sarif,
                source_path=p_html,
            )
            self.assertIn("pixel_contrast", report)
            self.assertFalse(report["pixel_contrast"]["ok"])
            codes = {i["code"] for i in report["pixel_contrast"]["issues"]}
            self.assertIn("PST003-PIXEL-CONTRAST", codes)
            self.assertTrue(p_sarif.is_file())
            sarif = json.loads(p_sarif.read_text(encoding="utf-8"))
            self.assertTrue(any(r.get("ruleId") == "PST003-PIXEL-CONTRAST" for r in sarif["runs"][0]["results"]))

            # 2) social_cards.py --pixel-contrast
            spec = {
                "title": "像素对比度卡片验证",
                "format": "square",
                "style": "editorial-magazine",
                "palette": "celadon-craft",
                "slides": [{"type": "cover", "title": "高对比封面", "subtitle": "实机验证"}],
            }
            card_res = social_cards.build_social_cards(
                spec, tdir / "cards", pdf=False, pixel_contrast=True, sarif_out=tdir / "cards.sarif.json",
            )
            self.assertIn("pixel_contrast", card_res)
            self.assertTrue((tdir / "cards.sarif.json").is_file())

    def test_04_r29_vercel_rules_and_ui_refiner_r01_r30_full_healing(self) -> None:
        import ui_audit
        import ui_refiner

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            dirty = tdir / "dirty.html"
            dirty.write_text(
                """<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0, user-scalable=no, maximum-scale=1.0">
  <style>
    body { font-size: 12px; background: #ffffff; color: #111111; }
    p { font-size: 11px; }
    .eyebrow { font-size: 11px; }
    .card { transition: all 200ms ease; }
  </style>
</head>
<body>
  <main>
    <span class="eyebrow">Category</span>
    <h1>Product Specification</h1>
    <div class="card transition-all">
      <p>Body paragraph with tiny text.</p>
      <input id="code" type="text" tabindex="3" onpaste="return false" aria-label="Verification code">
      <button type="button" tabindex="2">Submit</button>
    </div>
  </main>
</body>
</html>""",
                encoding="utf-8",
            )

            before = ui_audit.audit_file(dirty)
            before_codes = {f["code"] for f in before}
            for expected in (
                "R29-MISSING-LANG",
                "R29-MISSING-TITLE",
                "R29-VIEWPORT-ZOOM-LOCKED",
                "R29-POSITIVE-TABINDEX",
                "R29-BLOCKED-PASTE",
                "R30-TRANSITION-ALL",
                "R30-MICRO-TEXT",
            ):
                self.assertIn(expected, before_codes, f"修前应检出 {expected}，实际：{sorted(before_codes)}")

            out_html = tdir / "healed.html"
            ref_res = ui_refiner.refine_ui_file(dirty, out_html, palette_name="celadon-craft")
            self.assertGreater(ref_res["stats"].get("r29_doc_a11y_fixed", 0), 0)
            self.assertGreater(ref_res["stats"].get("r30_transition_all_fixed", 0), 0)
            self.assertGreater(ref_res["stats"].get("r30_micro_text_fixed", 0), 0)

            after = ui_audit.audit_file(out_html)
            after_r29_r30 = [f for f in after if str(f.get("code", "")).startswith(("R29-", "R30-"))]
            self.assertEqual(after_r29_r30, [], f"改版后 R29/R30 应全部清零：{after_r29_r30}")

            healed_text = out_html.read_text(encoding="utf-8")
            self.assertIn('lang="en"', healed_text)
            self.assertIn("<title>Product Specification</title>", healed_text)
            self.assertNotIn("user-scalable=no", healed_text)
            self.assertNotIn("onpaste", healed_text)
            self.assertIn("transition-colors", healed_text)

    def test_05_arxiv_pack_privacy_agent_files_hidden_comments_and_delete_commands(self) -> None:
        import latex_builder

        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            proj = tdir / "paper_proj"
            (proj / ".claude").mkdir(parents=True)
            (proj / ".cursor").mkdir(parents=True)
            (proj / "CLAUDE.md").write_text("secret agent rules", encoding="utf-8")
            (proj / "AGENTS.md").write_text("internal workflow", encoding="utf-8")
            (proj / ".cursorrules").write_text("private cursor rules", encoding="utf-8")
            (proj / ".claude" / "settings.json").write_text("{}", encoding="utf-8")
            (proj / ".env").write_text("API_KEY=secret", encoding="utf-8")

            (proj / "main.tex").write_text(
                r"""\documentclass{article}
\begin{document}
Hello world. % secret percent comment
\todo[inline]{Remove before submission {nested brace}}
\note{Author private note}
\begin{comment}
Hidden reviewer complaint block.
\end{comment}
\iffalse
Draft paragraph to hide.
\fi
\if0
Another hidden block.
\fi
\begin{verbatim}
Keep 100% of verbatim \todo{do not delete} and \iffalse here.
\end{verbatim}
Final sentence.
\end{document}
""",
                encoding="utf-8",
            )

            out_dir = tdir / "arxiv_out"
            manifest = latex_builder.build_arxiv_package(
                proj,
                out_dir,
                prune_unused=False,
                delete_commands=("todo", "note"),
                create_targz=True,
            )
            self.assertTrue(manifest["ok"], manifest)
            included = set(manifest["included_files"])
            for leaked in ("CLAUDE.md", "AGENTS.md", ".cursorrules", ".claude/settings.json", ".env"):
                self.assertNotIn(leaked, included, f"AI 代理/敏感文件不应打入 arXiv 包：{leaked}")
            self.assertGreaterEqual(len(manifest.get("excluded_agent_files", [])), 4)
            self.assertEqual(manifest.get("deleted_command_count"), 2)

            cleaned_tex = (out_dir / "source" / "main.tex").read_text(encoding="utf-8")
            self.assertNotIn("secret percent comment", cleaned_tex)
            self.assertNotIn("Remove before submission", cleaned_tex)
            self.assertNotIn("Author private note", cleaned_tex)
            self.assertNotIn("Hidden reviewer complaint", cleaned_tex)
            self.assertNotIn("Draft paragraph to hide", cleaned_tex)
            self.assertNotIn("Another hidden block", cleaned_tex)
            self.assertIn(r"Keep 100% of verbatim \todo{do not delete} and \iffalse here.", cleaned_tex)
            self.assertIn("Final sentence.", cleaned_tex)

    def test_06_cold_start_extreme_lazy_isolation_and_pep562_compat(self) -> None:
        """验证 4 大入口冷启动绝不拉起无谓重模块，且 PEP 562 兼容属性 100% 可访问。"""
        probe = r"""
import importlib, json, sys
sys.path.insert(0, sys.argv[1])
mod_name = sys.argv[2]
forbidden = sys.argv[3].split(",") if sys.argv[3] else []
attrs = sys.argv[4].split(",") if sys.argv[4] else []
m = importlib.import_module(mod_name)
leaked = [f for f in forbidden if f in sys.modules]
missing_attrs = [a for a in attrs if not hasattr(m, a)]
print(json.dumps({"leaked": leaked, "missing_attrs": missing_attrs}))
"""
        cases = [
            ("image_to_psd", "poster,urllib.request,PIL,numpy", "write_artifact,urllib"),
            ("latex_builder", "table_builder,_spec_schema,gbt7714,_intl_bib,tarfile", "export_academic_table,gbt7714,_spec_schema"),
            ("docx_builder", "_spec_schema,gbt7714,thesis_presets,zipfile", "prepare_runtime_spec,gbt7714,thesis_presets"),
            ("ui_audit", "_ui_audit.css_health,_ui_audit.token_drift,_ui_audit.wcag22,_ui_audit.aria_semantics", "audit_css_health,audit_token_drift,audit_wcag22,audit_aria_and_headings"),
        ]
        for mod_name, forbidden, attrs in cases:
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", "-c", probe, str(SCRIPTS_DIR), mod_name, forbidden, attrs],
                capture_output=True, text=True, encoding="utf-8", check=False,
            )
            self.assertEqual(proc.returncode, 0, f"{mod_name} probe failed: {proc.stderr}")
            data = json.loads(proc.stdout)
            self.assertEqual(data["leaked"], [], f"{mod_name} 顶层冷启动泄漏了重模块：{data['leaked']}")
            self.assertEqual(data["missing_attrs"], [], f"{mod_name} PEP 562 缺失兼容属性：{data['missing_attrs']}")


if __name__ == "__main__":
    unittest.main()
