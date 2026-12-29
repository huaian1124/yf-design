"""yf-design v5.33.0 架构减脂（B1/B2）+ W3C DTCG 左移无障碍门禁与 OKLCH 自动修复（C1）+ C9+武大 10 校全链路（C2）回归测试套件。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import brand_guide  # noqa: E402
import docx_builder  # noqa: E402
import latex_builder  # noqa: E402
import palette  # noqa: E402
import paper_ingest  # noqa: E402
import thesis_audit  # noqa: E402
import thesis_presets  # noqa: E402
import ui_audit  # noqa: E402
import ui_kit  # noqa: E402


class V5330ModularDtcgC9Tests(unittest.TestCase):
    """v5.33.0 架构减脂、DTCG 左移无障碍修复与 C9+武大 10 校全链路验证。"""

    def test_01_b1_b2_modular_line_budgets_and_reexports(self) -> None:
        """1. [B1/B2] ui_kit.py <= 4200 行、brand_guide.py <= 4800 行，且内部子包完整、核心符号 100% 重导出。"""
        ui_lines = len((SCRIPTS_DIR / "ui_kit.py").read_text(encoding="utf-8").splitlines())
        bg_lines = len((SCRIPTS_DIR / "brand_guide.py").read_text(encoding="utf-8").splitlines())
        self.assertLessEqual(ui_lines, 4200, f"ui_kit.py 仍超预算：{ui_lines} 行")
        self.assertLessEqual(bg_lines, 4800, f"brand_guide.py 仍超预算：{bg_lines} 行")

        for sub in ("_core.py", "frameworks.py", "showcase.py", "dtcg_compiler.py", "dtcg_contrast.py", "brief_site.py"):
            self.assertTrue((SCRIPTS_DIR / "_ui_kit" / sub).is_file(), f"缺少 _ui_kit/{sub}")
        for sub in ("_core.py", "portal.py", "delivery.py", "governance.py"):
            self.assertTrue((SCRIPTS_DIR / "_brand_guide" / sub).is_file(), f"缺少 _brand_guide/{sub}")

        for sym in (
            "export_design_tokens",
            "export_react_kit",
            "export_vue_kit",
            "export_web_components",
            "export_design_system_docs",
            "export_state_matrix",
            "build_component_playground",
            "build_responsive_email",
            "compile_dtcg_tokens",
            "audit_dtcg_contrast",
            "SARIF_SCHEMA_URL",
            "build_brief_site",
            "scaffold_ui_page",
        ):
            self.assertTrue(hasattr(ui_kit, sym), f"ui_kit 缺少重导出符号：{sym}")

        for sym in (
            "generate_logo_suite",
            "build_brand_guidelines",
            "build_brand_collateral",
            "build_brand_deck",
            "build_brand_portal",
            "build_brand_motion",
            "build_brand_touchpoints",
            "build_brand_release_package",
            "audit_brand_compliance",
            "build_brand_stress_test",
        ):
            self.assertTrue(hasattr(brand_guide, sym), f"brand_guide 缺少重导出符号：{sym}")

    def test_02_b2_brand_guide_and_all_submodules_ast_isolation(self) -> None:
        """2. [B2] AST 强守卫：brand_guide.py 及 _brand_guide/*.py 全部严禁导入 poster 或 thesis_audit。"""
        targets = [SCRIPTS_DIR / "brand_guide.py", *sorted((SCRIPTS_DIR / "_brand_guide").glob("*.py"))]
        self.assertGreaterEqual(len(targets), 5)
        for py_file in targets:
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            imported: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported.add(alias.name.split(".")[0])
                elif isinstance(node, ast.ImportFrom) and node.module:
                    imported.add(node.module.split(".")[0])
            self.assertNotIn("poster", imported, f"{py_file.name} 违规导入 poster")
            self.assertNotIn("thesis_audit", imported, f"{py_file.name} 违规导入 thesis_audit")

    def test_03_c1_dtcg_contrast_blocks_bad_tokens_and_empty_file(self) -> None:
        """3. [C1 反例] 低对比度 + Tailwind 默认蓝 DTCG 必拦截；无色彩配对的空 DTCG 必报 incomplete=True 与 DTCG005。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            empty_tok = root / "empty.tokens.json"
            empty_tok.write_text(json.dumps({"space": {"sm": {"$value": "8px", "$type": "dimension"}}}), encoding="utf-8")
            empty_res = ui_kit.audit_dtcg_contrast(empty_tok, out_dir=root / "empty_out", strict=True)
            self.assertFalse(empty_res["ok"])
            self.assertTrue(empty_res["incomplete"])
            self.assertEqual(empty_res["checked_pairs"], 0)
            self.assertTrue(any(f["ruleId"] == "DTCG005" for f in empty_res["findings"]))

            bad_tok = root / "bad.tokens.json"
            bad_doc = {
                "color": {
                    "primitive": {
                        "twBlue": {"$value": "#3B82F6", "$type": "color"},
                        "paleText": {"$value": "#B8BCC2", "$type": "color"},
                        "paper": {"$value": "#FAF8F5", "$type": "color"},
                    },
                    "semantic": {
                        "light": {
                            "bg": {"$value": "{color.primitive.paper}", "$type": "color"},
                            "surface": {"$value": "#FFFFFF", "$type": "color"},
                            "fg": {"$value": "{color.primitive.paleText}", "$type": "color"},
                            "accent": {"$value": "{color.primitive.twBlue}", "$type": "color"},
                            "on_accent": {"$value": "#E5EEF9", "$type": "color"},
                            "success": {"$value": "#1F7A4D", "$type": "color"},
                            "danger": {"$value": "#B91C1C", "$type": "color"},
                        }
                    },
                }
            }
            bad_tok.write_text(json.dumps(bad_doc, ensure_ascii=False, indent=2), encoding="utf-8")
            res = ui_kit.audit_dtcg_contrast(bad_tok, out_dir=root / "bad_out", level="AA", fix=False, strict=True)
            self.assertFalse(res["ok"])
            self.assertFalse(res["incomplete"])
            self.assertGreater(res["failed_pairs"], 0)
            self.assertIn("3B82F6", res["tailwind_hits"])
            rule_ids = {f["ruleId"] for f in res["findings"]}
            self.assertIn("DTCG001", rule_ids)
            self.assertIn("DTCG003", rule_ids)

    def test_04_c1_dtcg_oklch_autofix_sarif_and_dual_mode_html_audit(self) -> None:
        """4. [C1 核心闭环] OKLCH 色相保持自动修复后全绿达标、生成合法 SARIF 2.1.0，且 HTML 看板过真浏览器双模式 ui_audit。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad_tok = root / "brand.tokens.json"
            bad_doc = {
                "color": {
                    "semantic": {
                        "light": {
                            "bg": {"$value": "#FAF7F2", "$type": "color"},
                            "surface": {"$value": "#FFFFFF", "$type": "color"},
                            "fg": {"$value": "#9C948A", "$type": "color"},
                            "muted": {"$value": "#B8B0A4", "$type": "color"},
                            "accent": {"$value": "#3B82F6", "$type": "color"},
                            "on_accent": {"$value": "#D9E4F5", "$type": "color"},
                            "success": {"$value": "#1F7A4D", "$type": "color"},
                            "warning": {"$value": "#B45309", "$type": "color"},
                            "danger": {"$value": "#B91C1C", "$type": "color"},
                        },
                        "dark": {
                            "bg": {"$value": "#141312", "$type": "color"},
                            "surface": {"$value": "#1E1C1A", "$type": "color"},
                            "fg": {"$value": "#4B4742", "$type": "color"},
                            "accent": {"$value": "#2A4B7C", "$type": "color"},
                            "on_accent": {"$value": "#3B4A5E", "$type": "color"},
                        },
                    }
                }
            }
            bad_tok.write_text(json.dumps(bad_doc, ensure_ascii=False, indent=2), encoding="utf-8")
            out_dir = root / "audit_out"
            sarif_nested = root / "ci" / "sarif" / "contrast.sarif.json"
            res = ui_kit.audit_dtcg_contrast(
                bad_tok,
                out_dir=out_dir,
                level="AA",
                fix=True,
                sarif_out=sarif_nested,
                report_html=True,
                strict=True,
            )
            self.assertFalse(res["pre_fix_ok"])
            self.assertTrue(res["post_fix_ok"], f"自动修复后仍未全绿：{res}")
            self.assertTrue(res["ok"])
            self.assertEqual(res["post_fix_failed_pairs"], 0)
            self.assertEqual(res["post_fix_tailwind_hits"], [])
            self.assertGreaterEqual(len(res["fixes"]), 3)
            for fx in res["fixes"]:
                self.assertIn("target_path", fx)
                self.assertNotEqual(fx["before_hex"], fx["after_hex"])

            fixed_path = Path(res["fixed_tokens_json"])
            self.assertTrue(fixed_path.is_file())
            recheck = ui_kit.audit_dtcg_contrast(fixed_path, out_dir=root / "recheck", level="AA", fix=False, report_html=False)
            self.assertTrue(recheck["ok"], f"二次复核 tokens.fixed.json 未通过：{recheck['findings']}")
            self.assertEqual(recheck["failed_pairs"], 0)
            self.assertEqual(recheck["tailwind_hits"], [])

            # SARIF 2.1.0 规范校验
            self.assertTrue(sarif_nested.is_file())
            sarif_data = json.loads(sarif_nested.read_text(encoding="utf-8"))
            self.assertEqual(sarif_data["$schema"], ui_kit.SARIF_SCHEMA_URL)
            self.assertEqual(sarif_data["version"], "2.1.0")
            self.assertGreaterEqual(len(sarif_data["runs"]), 1)
            driver = sarif_data["runs"][0]["tool"]["driver"]
            self.assertEqual(driver["name"], "yf-design-dtcg-contrast")
            self.assertGreaterEqual(len(driver["rules"]), 5)
            self.assertGreater(len(sarif_data["runs"][0]["results"]), 0)

            # 离线 HTML 报告通过静态 + 真浏览器浅/深双模式 ui_audit（0 Error + 320px 零溢出）
            html_path = Path(res["report_html"])
            self.assertTrue(html_path.is_file())
            static_audit = ui_audit.audit_paths([html_path])
            self.assertEqual(static_audit["error_count"], 0, f"HTML 看板静态审计失败：{static_audit['findings']}")
            render_audit = ui_audit.audit_rendered_html(html_path, out_dir=root / "shots")
            self.assertEqual(render_audit["error_count"], 0, f"HTML 看板真浏览器双模式审计失败：{render_audit['findings']}")

    def test_05_c1_cli_audit_tokens_and_compile_tokens_integration(self) -> None:
        """5. [C1 CLI] 验证 ui_kit audit-tokens --strict 拦截与 --fix 放行，以及 compile-tokens --fix-contrast 联动编译。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            tok_file = root / "tokens.json"
            tok_file.write_text(
                json.dumps(
                    {
                        "color": {
                            "semantic": {
                                "light": {
                                    "bg": {"$value": "#FFFFFF", "$type": "color"},
                                    "fg": {"$value": "#CCCCCC", "$type": "color"},
                                    "accent": {"$value": "#3B82F6", "$type": "color"},
                                }
                            }
                        }
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
            rc_fail = ui_kit.main(["audit-tokens", str(tok_file), "--strict", "--no-html"])
            self.assertEqual(rc_fail, 1)

            rc_fix = ui_kit.main(
                ["audit-tokens", str(tok_file), "--out-dir", str(root / "fixed_cli"), "--fix", "--strict", "--no-html"]
            )
            self.assertEqual(rc_fix, 0)

            comp_res = ui_kit.compile_dtcg_tokens(
                tok_file,
                root / "compiled",
                brand_name="澄明设计",
                formats="css,figma",
                audit_contrast=True,
                fix_contrast=True,
            )
            self.assertTrue(comp_res["ok"])
            self.assertIn("contrast_audit", comp_res)
            self.assertTrue(comp_res["contrast_audit"]["post_fix_ok"])
            css_text = Path(comp_res["files"]["css"]).read_text(encoding="utf-8")
            self.assertNotIn("#3b82f6", css_text.lower())

    def test_06_c2_all_ten_university_presets_and_22_latex_templates(self) -> None:
        """6. [C2] 验证 C9 全覆盖 + 武汉大学共 10 校预设与 22 套 LaTeX 模板注册完整且字段合法。"""
        expected_new = ("cn-thesis-nju", "cn-thesis-hit", "cn-thesis-xjtu", "cn-thesis-whu")
        self.assertEqual(len(thesis_presets.UNIVERSITY_THESIS_TEMPLATES), 10)
        self.assertEqual(len(thesis_presets.THESIS_TEMPLATE_NAMES), 11)
        self.assertGreaterEqual(len(latex_builder.TEMPLATES), 22)

        base_keys = set(thesis_presets.THESIS_PRESETS["cn-thesis-tsinghua"].keys())
        for tpl in expected_new:
            self.assertIn(tpl, thesis_presets.THESIS_PRESETS)
            self.assertIn(tpl, thesis_presets.UNIVERSITY_THESIS_TEMPLATES)
            self.assertIn(tpl, latex_builder.TEMPLATES)
            preset = thesis_presets.get_thesis_preset(tpl)
            self.assertEqual(set(preset.keys()), base_keys)
            self.assertTrue(preset["bilingual_cover"])
            self.assertTrue(preset["cite_superscript"])
            self.assertTrue(preset["default_declaration"])

        self.assertEqual(thesis_presets.get_thesis_preset("cn-thesis-nju")["university"], "南京大学")
        self.assertEqual(thesis_presets.get_thesis_preset("cn-thesis-hit")["number_sep"], "-")
        self.assertEqual(thesis_presets.get_thesis_preset("cn-thesis-xjtu")["chapter_style"], "arabic")
        self.assertEqual(thesis_presets.get_thesis_preset("cn-thesis-whu")["university"], "武汉大学")

    def test_07_c2_four_new_universities_docx_tectonic_pdf_and_audit(self) -> None:
        """7. [C2 全链路] 南京大学/哈工大/西交大/武大四校脚手架零改生成 DOCX + LaTeX（Tectonic 真编译）并通过 thesis_audit。"""
        engine, _ = latex_builder.detect_tex_engine()
        expected_markers = {
            "cn-thesis-nju": ("南京大学", r"\chinese{section}", r"\arabic{section}.\arabic{figure}", "left=2.5cm,right=2.5cm"),
            "cn-thesis-hit": ("哈尔滨工业大学", r"\chinese{section}", r"\arabic{section}-\arabic{figure}", "left=2.8cm,right=2.5cm"),
            "cn-thesis-xjtu": ("西安交通大学", r"\arabic{section}", r"\arabic{section}-\arabic{figure}", "left=2.5cm,right=2.5cm"),
            "cn-thesis-whu": ("武汉大学", r"\chinese{section}", r"\arabic{section}.\arabic{figure}", "left=2.5cm,right=2.5cm"),
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for tpl, markers in expected_markers.items():
                proj_dir = root / tpl / "proj"
                out_dir = root / tpl / "dist"
                init_res = paper_ingest.init_paper_project(proj_dir, template=tpl)
                self.assertTrue(init_res["ok"], init_res)
                md_path = Path(init_res["manuscript"])

                cmp_res = paper_ingest.compile_markdown_paper(
                    md_path,
                    out_dir,
                    targets=("docx", "latex"),
                    latex_template=tpl,
                    compile_tex=(engine == "tectonic"),
                )
                self.assertTrue(cmp_res["ok"], f"{tpl} 编译失败：{cmp_res}")

                docx_out = Path(cmp_res["outputs"]["docx"]["output"])
                self.assertTrue(docx_out.is_file())
                audit_res = thesis_audit.audit_paper(docx_out, preset=tpl)
                self.assertTrue(audit_res["ok"], audit_res)
                self.assertEqual(audit_res["error_count"], 0, f"{tpl} DOCX 形式审查失败：{audit_res['findings']}")

                gen_res = cmp_res["outputs"]["latex"]["generate"]
                self.assertTrue(gen_res["ok"], gen_res)
                self.assertEqual(gen_res["lint"]["issues"], [], f"{tpl} LaTeX 静态校验失败：{gen_res['lint']}")
                tex_src = Path(gen_res["tex"]).read_text(encoding="utf-8")
                for marker in markers:
                    self.assertIn(marker, tex_src)

                if engine == "tectonic":
                    build_res = cmp_res["outputs"]["latex"]["build"]
                    self.assertIsNotNone(build_res)
                    self.assertTrue(build_res["ok"], f"{tpl} Tectonic 真编译失败：{build_res}")
                    pdf_out = Path(build_res["output"])
                    self.assertTrue(pdf_out.is_file())
                    self.assertGreater(pdf_out.stat().st_size, 5000)


if __name__ == "__main__":
    unittest.main()
