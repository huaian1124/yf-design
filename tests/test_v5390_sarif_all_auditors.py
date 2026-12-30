"""yf-design v5.39.0 Pillar 2 验收测试：全链路审计器 OASIS SARIF 2.1.0 输出贯通。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf
from _brand_guide.governance import audit_brand_compliance
from _pdf_builder.pub_audit import audit_publication_pdf
import thesis_audit

SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
VALID_LEVELS = {"error", "warning", "note"}


def _assert_valid_sarif(tc: unittest.TestCase, sarif_path: Path, *, min_results: int = 1) -> dict:
    tc.assertTrue(sarif_path.is_file(), f"SARIF file missing: {sarif_path}")
    data = json.loads(sarif_path.read_text(encoding="utf-8"))
    tc.assertEqual(data.get("$schema"), SARIF_SCHEMA)
    tc.assertEqual(data.get("version"), "2.1.0")
    runs = data.get("runs")
    tc.assertIsInstance(runs, list)
    tc.assertGreaterEqual(len(runs), 1)
    run = runs[0]
    tool_driver = run.get("tool", {}).get("driver", {})
    tc.assertTrue(str(tool_driver.get("name") or "").strip())
    tc.assertIsInstance(tool_driver.get("rules"), list)
    results = run.get("results")
    tc.assertIsInstance(results, list)
    tc.assertGreaterEqual(len(results), min_results, f"Expected >= {min_results} results in {sarif_path}")
    for item in results:
        rule_id = item.get("ruleId")
        level = item.get("level")
        msg_text = (item.get("message") or {}).get("text")
        tc.assertIsInstance(rule_id, str)
        tc.assertTrue(rule_id.strip(), f"Empty ruleId in {item}")
        tc.assertIn(level, VALID_LEVELS, f"Invalid level in {item}")
        tc.assertIsInstance(msg_text, str)
        tc.assertTrue(msg_text.strip(), f"Empty message.text in {item}")
    return data


def _make_sample_docx(path: Path) -> None:
    import docx

    doc = docx.Document()
    doc.core_properties.author = "Alice Zhang"
    doc.core_properties.last_modified_by = "Alice Zhang"
    doc.add_heading("测试学位论文", level=1)
    doc.add_paragraph("正文内容包含 TODO 待补充占位符，以及联系邮箱 alice@example.com。")
    doc.save(str(path))


def _make_sample_pdf(path: Path) -> None:
    pymupdf = import_pymupdf()
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 72), "Sample PDF for SARIF export verification.", fontsize=12)
    # Deliberately add a blank page so pub_audit emits PDF002 error finding
    doc.new_page(width=595, height=842)
    doc.save(str(path))
    doc.close()


def _make_sample_brand_dir(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    html_file = root / "index.html"
    html_file.write_text(
        "<!doctype html><html><head><style>"
        "body { color: #3B82F6; font-family: Arial, sans-serif; }"
        "</style></head><body><h1>TODO: Replace headline</h1></body></html>",
        encoding="utf-8",
    )


class V5390SarifAllAuditorsTests(unittest.TestCase):
    """验证 thesis_audit / pub_audit / brand_guide compliance 全面贯通 SARIF 2.1.0。"""

    def test_01_ast_boundary_no_poster_or_thesis_audit_imports(self) -> None:
        forbidden = ("poster", "thesis_audit")
        for rel in (
            "yf-design/scripts/brand_guide.py",
            "yf-design/scripts/_brand_guide/governance.py",
        ):
            src = (ROOT / rel).read_text(encoding="utf-8")
            tree = ast.parse(src, filename=rel)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        for bad in forbidden:
                            self.assertFalse(
                                alias.name == bad or alias.name.startswith(f"{bad}.") or bad in alias.name.split("."),
                                f"{rel} forbidden import: {alias.name}",
                            )
                elif isinstance(node, ast.ImportFrom):
                    mod = str(node.module or "")
                    for bad in forbidden:
                        self.assertFalse(
                            mod == bad or mod.startswith(f"{bad}.") or bad in mod.split("."),
                            f"{rel} forbidden from-import: {mod}",
                        )
                    for alias in node.names:
                        self.assertNotIn(
                            alias.name,
                            forbidden,
                            f"{rel} forbidden imported name: {alias.name}",
                        )

    def test_02_thesis_audit_docx_and_blind_audit_sarif(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5390-thesis-") as td:
            tmp = Path(td)
            docx_path = tmp / "sample.docx"
            _make_sample_docx(docx_path)

            # Backward-compatibility: sarif_out=None
            rep_no_sarif = thesis_audit.audit_docx(docx_path)
            self.assertIsNone(rep_no_sarif.get("sarif_out"))

            # Python API: DOCX audit
            sarif_docx = tmp / "thesis_docx.sarif.json"
            rep_docx = thesis_audit.audit_docx(docx_path, sarif_out=sarif_docx)
            self.assertEqual(rep_docx.get("sarif_out"), str(sarif_docx.resolve()))
            _assert_valid_sarif(self, sarif_docx, min_results=1)

            # CLI: default mode
            sarif_docx_cli = tmp / "thesis_docx_cli.sarif.json"
            proc_docx = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "thesis_audit.py"), str(docx_path), "--sarif", str(sarif_docx_cli), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            payload_docx = json.loads(proc_docx.stdout)
            self.assertEqual(payload_docx.get("sarif_out"), str(sarif_docx_cli.resolve()))
            _assert_valid_sarif(self, sarif_docx_cli, min_results=1)

            # Python API: blind-audit
            sarif_blind = tmp / "blind.sarif.json"
            rep_blind = thesis_audit.audit_double_blind(docx_path, sarif_out=sarif_blind)
            self.assertEqual(rep_blind.get("sarif_out"), str(sarif_blind.resolve()))
            _assert_valid_sarif(self, sarif_blind, min_results=1)

            # CLI: blind-audit
            sarif_blind_cli = tmp / "blind_cli.sarif.json"
            proc_blind = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "thesis_audit.py"), "blind-audit", str(docx_path), "--sarif", str(sarif_blind_cli), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            payload_blind = json.loads(proc_blind.stdout)
            self.assertEqual(payload_blind.get("sarif_out"), str(sarif_blind_cli.resolve()))
            _assert_valid_sarif(self, sarif_blind_cli, min_results=1)

    def test_03_pdf_builder_audit_pub_sarif(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5390-pub-") as td:
            tmp = Path(td)
            pdf_path = tmp / "sample.pdf"
            _make_sample_pdf(pdf_path)

            rep_no_sarif = audit_publication_pdf(pdf_path)
            self.assertIsNone(rep_no_sarif.get("sarif_out"))

            sarif_api = tmp / "pub_audit.sarif.json"
            rep_api = audit_publication_pdf(pdf_path, sarif_out=sarif_api)
            self.assertEqual(rep_api.get("sarif_out"), str(sarif_api.resolve()))
            _assert_valid_sarif(self, sarif_api, min_results=1)

            sarif_cli = tmp / "pub_audit_cli.sarif.json"
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "pdf_builder.py"), "audit-pub", str(pdf_path), "--sarif", str(sarif_cli), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload.get("sarif_out"), str(sarif_cli.resolve()))
            _assert_valid_sarif(self, sarif_cli, min_results=1)

    def test_04_brand_guide_compliance_sarif(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5390-brand-") as td:
            tmp = Path(td)
            brand_dir = tmp / "dist"
            _make_sample_brand_dir(brand_dir)

            rep_no_sarif = audit_brand_compliance(brand_dir)
            self.assertIsNone(rep_no_sarif.get("sarif_out"))

            sarif_api = tmp / "brand_compliance.sarif.json"
            rep_api = audit_brand_compliance(brand_dir, sarif_out=sarif_api)
            self.assertEqual(rep_api.get("sarif_out"), str(sarif_api.resolve()))
            data_api = _assert_valid_sarif(self, sarif_api, min_results=1)
            for res in data_api["runs"][0]["results"]:
                self.assertNotIn("{'hex':", res["message"]["text"])

            sarif_cli = tmp / "brand_compliance_cli.sarif.json"
            proc = subprocess.run(
                [sys.executable, str(SCRIPTS_DIR / "brand_guide.py"), "compliance", str(brand_dir), "--sarif", str(sarif_cli), "--json"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload.get("sarif_out"), str(sarif_cli.resolve()))
            _assert_valid_sarif(self, sarif_cli, min_results=1)


if __name__ == "__main__":
    unittest.main()
