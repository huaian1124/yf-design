"""Unit tests for yf-design v5.44.0 unified academic submission readiness gate & packager."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
import zipfile

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _submission_pack
import paper_ingest
import ui_audit


def _make_pdf(
    path: Path,
    *,
    pages: int = 1,
    author: str = "",
    body_text: str = "Sample manuscript content for submission readiness testing.",
) -> Path:
    import pymupdf

    doc = pymupdf.open()
    for idx in range(pages):
        page = doc.new_page(width=595, height=842)
        text = f"Page {idx + 1}. {body_text}"
        page.insert_text((72, 100), text, fontsize=11, fontname="helv")
    if author:
        doc.set_metadata({"author": author, "title": "Test Manuscript"})
    else:
        doc.set_metadata({"title": "Anonymous Test Manuscript"})
    doc.save(str(path))
    doc.close()
    return path


def _make_png(path: Path, *, width: int = 2160, height: int = 1200, dpi: int = 300) -> Path:
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 40, width - 40, height - 40), outline=(20, 40, 80), width=4)
    draw.line((100, height - 100, width - 100, 100), fill=(30, 100, 160), width=6)
    img.save(str(path), format="PNG", dpi=(dpi, dpi))
    return path


class TestSubmissionPackV5440(unittest.TestCase):
    def test_nine_venues_registered(self) -> None:
        expected = {"nature", "science", "cell", "nejm", "lancet", "cvpr", "neurips", "iclr", "acl"}
        self.assertEqual(set(_submission_pack.VENUE_SUBMISSION_RULES.keys()), expected)
        for v, rules in _submission_pack.VENUE_SUBMISSION_RULES.items():
            for field in (
                "label",
                "journal_preflight_key",
                "double_blind",
                "max_pages",
                "max_words",
                "require_source_data",
                "require_graphical_abstract",
                "require_cover_letter",
            ):
                self.assertIn(field, rules, f"Venue {v} missing field {field}")

    def test_nature_clean_pass_zip_sha256_sarif_ui_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _make_pdf(root / "manuscript.pdf", pages=2)
            fig_path = _make_png(root / "fig1.png", width=2160, height=1200, dpi=300)
            sd_path = root / "source_data.xlsx"
            sd_path.write_bytes(b"PK\x03\x04dummy-xlsx-content")
            sarif_path = root / "out" / "readiness.sarif.json"

            res = _submission_pack.build_submission_pack(
                venue="nature",
                manuscript=pdf_path,
                out_dir=root / "out",
                figures=[fig_path],
                source_data=sd_path,
                sarif_out=sarif_path,
                create_zip=True,
            )

            self.assertTrue(res["ok"], f"Expected ok=True, got findings={res['findings']}")
            self.assertEqual(res["error_count"], 0)
            self.assertIn(res["verdict"], ("READY", "NEEDS_REVISION"))

            # Verify JSON & HTML & SARIF artifacts exist
            json_path = Path(res["json_path"])
            html_path = Path(res["html_path"])
            zip_path = Path(res["zip_path"])
            manifest_path = Path(res["manifest_path"])
            self.assertTrue(json_path.is_file())
            self.assertTrue(html_path.is_file())
            self.assertTrue(zip_path.is_file())
            self.assertTrue(manifest_path.is_file())
            self.assertTrue(sarif_path.is_file())

            # Verify SHA-256 manifest matches on-disk files
            manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(manifest_data["files"]), 3)
            pkg_dir = Path(res["package_dir"])
            for entry in manifest_data["files"]:
                fpath = pkg_dir / entry["path"]
                self.assertTrue(fpath.is_file())
                actual_sha = hashlib.sha256(fpath.read_bytes()).hexdigest()
                self.assertEqual(actual_sha, entry["sha256"])

            # Verify ZIP contains manifest.json and manuscript
            with zipfile.ZipFile(zip_path, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("manifest.json", names)
                self.assertIn("manuscript/manuscript.pdf", names)
                self.assertIn("figures/fig1.png", names)
                self.assertIn("source_data/source_data.xlsx", names)

            # Verify SARIF 2.1.0 structure
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            self.assertIn("runs", sarif)

            # Verify HTML certificate passes ui_audit with 0 errors
            ui_issues = ui_audit.audit_file(html_path)
            ui_errors = [x for x in ui_issues if str(x.get("severity", "")).lower() == "error"]
            self.assertEqual(ui_errors, [], f"ui_audit reported errors: {ui_errors}")

    def test_neurips_blocked_overpage_and_leak_and_cli_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _make_pdf(
                root / "leaky.pdf",
                pages=10,
                author="Alice Researcher",
                body_text="We thank Prof. Bob at Acme University for funding.",
            )
            out_dir = root / "out_neurips"
            res = _submission_pack.build_submission_pack(
                venue="neurips",
                manuscript=pdf_path,
                out_dir=out_dir,
                sensitive_terms=["Alice Researcher", "Acme University"],
                create_zip=True,
            )

            self.assertFalse(res["ok"])
            self.assertEqual(res["verdict"], "BLOCKED")
            codes = {f["code"] for f in res["findings"]}
            self.assertTrue(any(c.startswith("SUB001") for c in codes), f"Missing SUB001 in {codes}")
            self.assertTrue(any(c.startswith("SUB002") for c in codes), f"Missing SUB002 in {codes}")

            rc = paper_ingest.main(
                [
                    "submit-pack",
                    str(pdf_path),
                    "--venue",
                    "neurips",
                    "--out-dir",
                    str(root / "out_cli"),
                    "--terms",
                    "Alice Researcher,Acme University",
                    "--strict",
                ]
            )
            self.assertNotEqual(rc, 0)

    def test_cli_submit_pack_clean_exit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = _make_pdf(root / "clean_cvpr.pdf", pages=4)
            fig_path = _make_png(root / "fig_cvpr.png", width=2160, height=1200, dpi=300)
            rc = paper_ingest.main(
                [
                    "submit-pack",
                    str(pdf_path),
                    "--venue",
                    "cvpr",
                    "--figure",
                    str(fig_path),
                    "--out-dir",
                    str(root / "out_cvpr"),
                ]
            )
            self.assertEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
