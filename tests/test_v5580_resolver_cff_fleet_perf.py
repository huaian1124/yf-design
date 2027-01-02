"""v5.58.0 真机回归测试：W3C DTCG 2025.10 Resolver、CITATION.cff v1.2.0 与 37-CLI 舰队 PEP 562 物理极限瘦身。"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _run_py_snippet(code: str) -> dict:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
    )
    if proc.returncode != 0:
        raise AssertionError(f"Subprocess failed ({proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
    return json.loads(proc.stdout.strip().splitlines()[-1])


class TestDtcg2025Resolver(unittest.TestCase):
    """W3C DTCG 2025.10 Resolver Module 完整真机测试。"""

    def test_resolver_sets_modifiers_inline_and_last_wins(self) -> None:
        from _ui_kit.dtcg_resolver import RESOLVER_SCHEMA_URL, resolve_dtcg_resolver

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            (td / "core.json").write_text(
                json.dumps({
                    "color": {
                        "bg": {"$type": "color", "$value": "#FFFFFF"},
                        "accent": {"$type": "color", "$value": "#1F5E51"},
                    },
                    "space": {"md": {"$type": "dimension", "$value": "16px"}},
                }),
                encoding="utf-8",
            )
            (td / "dark.json").write_text(
                json.dumps({
                    "color": {
                        "bg": {"$type": "color", "$value": "#11161A"},
                    }
                }),
                encoding="utf-8",
            )
            resolver_file = td / "tokens.resolver.json"
            resolver_file.write_text(
                json.dumps({
                    "$schema": RESOLVER_SCHEMA_URL,
                    "version": "2025.10",
                    "sets": {
                        "core": {"sources": [{"$ref": "core.json"}]},
                    },
                    "modifiers": {
                        "theme": {
                            "default": "light",
                            "contexts": {
                                "light": [{"color": {"fg": {"$type": "color", "$value": "#1A2026"}}}],
                                "dark": [
                                    {"$ref": "dark.json"},
                                    {"color": {"fg": {"$type": "color", "$value": "#F1F5F8"}}},
                                ],
                            },
                        }
                    },
                    "resolutionOrder": [
                        {"$ref": "#/sets/core"},
                        {"$ref": "#/modifiers/theme"},
                        {
                            "type": "set",
                            "name": "inline-brand",
                            "sources": [{"color": {"accent": {"$type": "color", "$value": "#B45309"}}}],
                        },
                    ],
                }),
                encoding="utf-8",
            )

            res_light = resolve_dtcg_resolver(resolver_file)
            self.assertTrue(res_light["ok"])
            self.assertEqual(res_light["resolved_contexts"], {"theme": "light"})
            self.assertEqual(res_light["tokens"]["color"]["bg"]["$value"], "#FFFFFF")
            self.assertEqual(res_light["tokens"]["color"]["fg"]["$value"], "#1A2026")
            self.assertEqual(res_light["tokens"]["color"]["accent"]["$value"], "#B45309")

            res_dark = resolve_dtcg_resolver(resolver_file, contexts={"theme": "dark"})
            self.assertEqual(res_dark["resolved_contexts"], {"theme": "dark"})
            self.assertEqual(res_dark["tokens"]["color"]["bg"]["$value"], "#11161A")
            self.assertEqual(res_dark["tokens"]["color"]["fg"]["$value"], "#F1F5F8")
            self.assertEqual(res_dark["tokens"]["space"]["md"]["$value"], "16px")

            with self.assertRaisesRegex(ValueError, "Unknown context"):
                resolve_dtcg_resolver(resolver_file, contexts={"theme": "neon-invalid"})

    def test_resolver_blocks_path_traversal(self) -> None:
        from _ui_kit.dtcg_resolver import RESOLVER_SCHEMA_URL, resolve_dtcg_resolver

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            secret = root / "secret.json"
            secret.write_text('{"secret": {"$type": "color", "$value": "#000000"}}', encoding="utf-8")
            sub = root / "tokens"
            sub.mkdir()
            resolver_file = sub / "bad.resolver.json"
            resolver_file.write_text(
                json.dumps({
                    "$schema": RESOLVER_SCHEMA_URL,
                    "sets": {"evil": {"sources": [{"$ref": "../secret.json"}]}},
                    "resolutionOrder": [{"$ref": "#/sets/evil"}],
                }),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Path traversal blocked"):
                resolve_dtcg_resolver(resolver_file)

    def test_multi_brand_resolver_export_and_cli_compile_context(self) -> None:
        from _ui_kit.dtcg_resolver import resolve_dtcg_resolver
        from _ui_kit.multi_brand import build_multi_brand_matrix

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            mb_dir = td / "matrix"
            mb_res = build_multi_brand_matrix(
                [
                    {"id": "celadon", "name": "Celadon", "seed": "#1F5E51"},
                    {"id": "amber", "name": "Amber", "seed": "#B45309"},
                ],
                mb_dir,
            )
            self.assertTrue(mb_res["ok"])
            resolver_path = Path(mb_res["resolver_json"])
            self.assertTrue(resolver_path.is_file())

            # 核心不变量（防 COR-029 回归）：非默认品牌切换 light/dark 必须产生不同背景，且暗色保留品牌强调色
            amber_light = resolve_dtcg_resolver(resolver_path, contexts={"brand": "amber", "theme": "light"})
            amber_dark = resolve_dtcg_resolver(resolver_path, contexts={"brand": "amber", "theme": "dark"})
            celadon_dark = resolve_dtcg_resolver(resolver_path, contexts={"brand": "celadon", "theme": "dark"})
            amber_exact_dark = resolve_dtcg_resolver(resolver_path, contexts={"variant": "amber-dark"})

            self.assertNotEqual(
                amber_light["tokens"]["semantic"]["bg"]["$value"],
                amber_dark["tokens"]["semantic"]["bg"]["$value"],
            )
            self.assertNotEqual(
                amber_dark["tokens"]["semantic"]["accent"]["$value"],
                celadon_dark["tokens"]["semantic"]["accent"]["$value"],
            )
            contrast_doc = json.loads((mb_dir / "contrast_matrix.json").read_text(encoding="utf-8"))
            expected_amber_dark_bg = contrast_doc["brands"]["amber"]["modes"]["dark"]["body"]["bg"]
            self.assertEqual(
                amber_exact_dark["tokens"]["semantic"]["bg"]["$value"].upper(),
                expected_amber_dark_bg.upper(),
            )

            # CLI compile-tokens --context 端到端真机编译
            compile_out = td / "compiled"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "ui_kit.py"),
                    "compile-tokens",
                    str(resolver_path),
                    "--out-dir",
                    str(compile_out),
                    "--formats",
                    "css,dtcg-2025",
                    "--context",
                    "brand=amber,theme=dark",
                    "--json",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertTrue(payload.get("resolved_from_resolver"))
            self.assertEqual(payload.get("resolver_contexts", {}).get("brand"), "amber")
            self.assertEqual(payload.get("resolver_contexts", {}).get("theme"), "dark")
            self.assertTrue((compile_out / "tokens.css").is_file())
            self.assertTrue((compile_out / "tokens.2025.json").is_file())


class TestCitationCffV120(unittest.TestCase):
    """CITATION.cff v1.2.0 生成、ORCID ISO 7064 校验与复现清单真机测试。"""

    def test_validate_citation_cff_orcid_checksum_and_required_fields(self) -> None:
        import _submission_extras

        valid_cff = (
            "cff-version: 1.2.0\n"
            'message: "If you use this software, please cite it as below."\n'
            'title: "Unified Acoustic Inversion Toolkit"\n'
            "version: 1.4.2\n"
            "date-released: 2026-09-15\n"
            "authors:\n"
            '  - family-names: "Carberry"\n'
            '    given-names: "Josiah"\n'
            "    orcid: https://orcid.org/0000-0002-1825-0097\n"
        )
        ok_res = _submission_extras.validate_citation_cff(valid_cff)
        self.assertTrue(ok_res["ok"], msg=ok_res)
        self.assertEqual(ok_res["errors"], [])

        bad_orcid_cff = valid_cff.replace("0000-0002-1825-0097", "0000-0002-1825-0098")
        bad_res = _submission_extras.validate_citation_cff(bad_orcid_cff)
        self.assertFalse(bad_res["ok"])
        self.assertTrue(any("ORCID" in err or "orcid" in err.lower() for err in bad_res["errors"]))

        missing_fields_res = _submission_extras.validate_citation_cff("cff-version: 1.1.0\ntitle: \"Only Title\"\n")
        self.assertFalse(missing_fields_res["ok"])
        self.assertGreaterEqual(len(missing_fields_res["errors"]), 2)

    def test_build_citation_cff_and_cli_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            data_csv = td / "results.csv"
            data_csv.write_text("epoch,loss\n1,0.42\n2,0.18\n", encoding="utf-8")
            expected_sha = hashlib.sha256(data_csv.read_bytes()).hexdigest()

            spec_path = td / "cff_spec.json"
            spec_path.write_text(
                json.dumps({
                    "title": "Sparse Tensor Solver",
                    "message": "Please cite both the software and preferred article.",
                    "version": "2.1.0",
                    "date-released": "2026-10-01",
                    "license": "MIT",
                    "doi": "10.5281/zenodo.1234567",
                    "repository-code": "https://github.com/example/sparse-tensor-solver",
                    "keywords": ["sparse-linear-algebra", "reproducibility"],
                    "authors": [
                        {
                            "family-names": "Lin",
                            "given-names": "Wei",
                            "orcid": "https://orcid.org/0000-0002-1825-0097",
                            "affiliation": "Institute of Computing Technology",
                        }
                    ],
                    "preferred-citation": {
                        "type": "article",
                        "title": "Deterministic Sparse Tensor Inversion",
                        "authors": [{"family-names": "Lin", "given-names": "Wei"}],
                        "journal": "SIAM Journal on Scientific Computing",
                        "year": 2026,
                        "doi": "10.1137/26M123456",
                    },
                }),
                encoding="utf-8",
            )
            out_dir = td / "cff_out"
            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "paper_ingest.py"),
                    "citation-cff",
                    str(spec_path),
                    "--out-dir",
                    str(out_dir),
                    "--data-files",
                    str(data_csv),
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr)
            res = json.loads(proc.stdout)
            self.assertTrue(res["ok"])
            self.assertEqual(res["sha256_count"], 1)

            cff_file = out_dir / "CITATION.cff"
            repro_file = out_dir / "REPRODUCIBILITY.md"
            manifest_file = out_dir / "manifest.sha256"
            self.assertTrue(cff_file.is_file())
            self.assertTrue(repro_file.is_file())
            self.assertTrue(manifest_file.is_file())
            self.assertIn("preferred-citation:", cff_file.read_text(encoding="utf-8"))
            self.assertIn(f"{expected_sha}  results.csv", manifest_file.read_text(encoding="utf-8"))

            val_proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS_DIR / "paper_ingest.py"),
                    "citation-cff",
                    str(cff_file),
                    "--validate-only",
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
            )
            self.assertEqual(val_proc.returncode, 0, msg=val_proc.stderr)
            self.assertTrue(json.loads(val_proc.stdout)["ok"])


class TestFleetLazyPhysicalLimit(unittest.TestCase):
    """验证 12 个本版瘦身 CLI 入口的顶层零重依赖泄漏与 PEP 562 符号向后兼容。"""

    def test_top_level_lazy_isolation_and_compat_exports(self) -> None:
        cases = [
            ("ui_kit", ["_ui_kit.dtcg_compiler", "_ui_kit.frameworks", "_ui_kit.multi_brand"], ["compile_dtcg_tokens", "resolve_dtcg_resolver", "build_multi_brand_matrix"]),
            ("ui_refiner", ["ui_audit", "ui_kit", "_ui_audit.aria_semantics"], ["_REFINER_IDREF_ATTRS", "ui_audit"]),
            ("academic_poster", ["poster", "latex_builder", "gbt7714", "PIL"], ["build_conference_poster", "build_graphical_abstract", "spec_from_markdown"]),
            ("thesis_fixer", ["docx", "fitz", "PIL", "gbt7714"], ["fix_docx", "render_fix_comparison_html"]),
            ("brand_guide", ["poster", "thesis_audit", "brand_kit", "_brand_guide.portal"], ["build_brand_guidelines", "build_brand_collateral", "build_brand_deck"]),
            ("poster_factory", ["poster", "_poster_factory.pipeline"], ["generate_poster_html", "build_poster_package"]),
            ("mockup_engine", ["PIL", "numpy", "_mockup_engine.studio_3d"], ["MOCKUP_SCENES", "generate_brand_pattern", "render_mockup"]),
            ("viz_editorial", ["_viz_editorial.charts_core", "_viz_editorial.interactive"], ["EDITORIAL_CHART_TYPES", "EDITORIAL_STYLES"]),
            ("arch_diagram", ["_arch_diagram.drawio", "_arch_diagram.isometric"], ["build_arch_diagram", "render_system_svg", "render_neural_svg"]),
            ("pdf_builder", ["aesthetic_audit", "gbt7714", "_pdf_builder.pub_audit", "_pdf_builder.math_inline"], ["audit_publication_pdf", "build_web_paper", "_int_to_roman"]),
            ("thesis_audit", ["gbt7714", "thesis_presets", "_cjk_typography", "palette"], ["RULE_LABELS", "resolve_theme"]),
            ("setup_runtime", ["urllib.request", "venv", "zipfile"], ["VERSION", "OFFICE_PACKAGES", "urllib"]),
        ]
        probe = (
            "import json, sys; "
            f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
            "results = {}; "
            f"cases = {cases!r}; "
            "import importlib; "
            "mod_name, forbidden, exports = cases[__IDX__]; "
            "m = importlib.import_module(mod_name); "
            "leaked = [f for f in forbidden if f in sys.modules]; "
            "missing = [e for e in exports if not hasattr(m, e)]; "
            "print(json.dumps({'mod': mod_name, 'leaked': leaked, 'missing': missing}))"
        )
        for idx, (mod_name, _forbidden, _exports) in enumerate(cases):
            res = _run_py_snippet(probe.replace("__IDX__", str(idx)))
            self.assertEqual(res["leaked"], [], msg=f"{mod_name} leaked heavy modules on import: {res['leaked']}")
            self.assertEqual(res["missing"], [], msg=f"{mod_name} missing compat exports: {res['missing']}")


if __name__ == "__main__":
    unittest.main()
