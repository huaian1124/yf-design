"""yf-design v5.36.0 验收测试：统一诊断契约 `_diagnostics.py` 与 OASIS SARIF 2.1.0 导出。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _common import import_pymupdf  # noqa: E402
import _diagnostics  # noqa: E402
import project_bundle  # noqa: E402


def _create_clean_pdf(path: Path, tmp_dir: Path) -> None:
    """生成一份符合 7 维出版预检标准的高清 A4 PDF（完整元数据、安全边距、300 DPI 位图）。"""
    pymupdf = import_pymupdf()
    hi_img = tmp_dir / "hi300.png"
    Image.new("RGB", (600, 600), (42, 92, 128)).save(hi_img)
    doc = pymupdf.open()
    doc.set_metadata({"title": "Clean SARIF Sample", "author": "Dr. Lin"})
    pg = doc.new_page(width=595.0, height=842.0)
    pg.insert_text((72.0, 90.0), "Section 1: Clean publication document.", fontsize=12)
    pg.insert_image(pymupdf.Rect(72, 140, 216, 284), filename=str(hi_img))
    doc.save(str(path))
    doc.close()


def _create_low_dpi_pdf(path: Path, tmp_dir: Path) -> None:
    """生成一份含极低有效 DPI 位图且缺失元数据的 PDF。"""
    pymupdf = import_pymupdf()
    tiny_img = tmp_dir / "tiny40.png"
    Image.new("RGB", (40, 40), (160, 52, 42)).save(tiny_img)
    doc = pymupdf.open()
    pg = doc.new_page(width=595.0, height=842.0)
    pg.insert_text((72.0, 90.0), "Low DPI sample document for SARIF export test.", fontsize=12)
    pg.insert_image(pymupdf.Rect(72, 120, 360, 408), filename=str(tiny_img))
    doc.save(str(path))
    doc.close()


def _assert_valid_sarif_structure(tc: unittest.TestCase, data: dict) -> list[dict]:
    """校验 OASIS SARIF 2.1.0 核心字段合法性并返回 results 列表。"""
    tc.assertEqual(data.get("$schema"), "https://json.schemastore.org/sarif-2.1.0.json")
    tc.assertEqual(data.get("version"), "2.1.0")
    runs = data.get("runs")
    tc.assertIsInstance(runs, list)
    tc.assertEqual(len(runs), 1)
    driver = runs[0]["tool"]["driver"]
    tc.assertTrue(driver.get("name"))
    rules = driver.get("rules")
    tc.assertIsInstance(rules, list)
    rule_ids = [r["id"] for r in rules]
    tc.assertEqual(len(rule_ids), len(set(rule_ids)), "SARIF rules 必须按 id 去重")
    results = runs[0].get("results")
    tc.assertIsInstance(results, list)
    for res in results:
        tc.assertIn(res.get("level"), ("error", "warning", "note"))
        tc.assertTrue(res.get("ruleId"))
        tc.assertTrue(res.get("message", {}).get("text", "").strip(), "message.text 不得为空")
    return results


class V5360DiagnosticsSarifTests(unittest.TestCase):
    """v5.36.0 _diagnostics 统一契约与 SARIF 2.1.0 导出测试。"""

    def test_01_normalize_severity_variants(self) -> None:
        """验证大小写不敏感严重度归一化映射。"""
        for tok in ("error", "ERR", "P0", "Fatal", "CRITICAL"):
            self.assertEqual(_diagnostics.normalize_severity(tok), "error")
        for tok in ("warn", "WARNING", "p1"):
            self.assertEqual(_diagnostics.normalize_severity(tok), "warning")
        for tok in ("info", "note", "P2", "pass", "", None):
            self.assertEqual(_diagnostics.normalize_severity(tok), "info")

    def test_02_normalize_finding_five_legacy_shapes(self) -> None:
        """兼容 ui_audit / pub_audit / brand_guide P0-P2 / poster / 纯字符串 5 种历史形态且 message 永不为空。"""
        # 1. ui_audit 形态
        ui_f = _diagnostics.normalize_finding(
            {"code": "R04", "severity": "warn", "file": "index.html", "evidence": "字号偏小", "line": 42},
            source="ui_audit",
        )
        self.assertEqual(ui_f["code"], "R04")
        self.assertEqual(ui_f["severity"], "warning")
        self.assertEqual(ui_f["file"], "index.html")
        self.assertEqual(ui_f["line"], 42)
        self.assertIn("字号偏小", ui_f["message"])

        # 2. pub_audit 形态（title + detail，不含 message）
        pub_f = _diagnostics.normalize_finding(
            {
                "rule_id": "PDF_DPI_LOW",
                "severity": "error",
                "artifact": "report.pdf",
                "title": "位图有效 DPI 过低",
                "detail": "第 1 页图像仅 45 DPI",
                "remediation": "请替换 >= 150 DPI 图像",
            },
            source="pdf_pub_audit",
        )
        self.assertEqual(pub_f["code"], "PDF_DPI_LOW")
        self.assertEqual(pub_f["severity"], "error")
        self.assertEqual(pub_f["file"], "report.pdf")
        self.assertEqual(pub_f["fix"], "请替换 >= 150 DPI 图像")
        self.assertIn("位图有效 DPI 过低", pub_f["message"])
        self.assertIn("45 DPI", pub_f["message"])

        # 3. brand_guide P0-P2 形态
        bg_f = _diagnostics.normalize_finding(
            {"rule": "BG_COLOR_DRIFT", "severity": "P0", "path": "card.svg", "summary": "色值偏离", "suggestion": "改用品牌主色"},
            source="brand_guide",
        )
        self.assertEqual(bg_f["code"], "BG_COLOR_DRIFT")
        self.assertEqual(bg_f["severity"], "error")
        self.assertEqual(bg_f["file"], "card.svg")
        self.assertEqual(bg_f["fix"], "改用品牌主色")
        self.assertTrue(bg_f["message"])

        # 4. poster 形态（id + reason）
        post_f = _diagnostics.normalize_finding(
            {"id": "POSTER_SAFE_MARGIN", "severity": "P2", "reason": "标题接近裁切线"},
            source="poster",
            default_file="poster.html",
        )
        self.assertEqual(post_f["code"], "POSTER_SAFE_MARGIN")
        self.assertEqual(post_f["severity"], "info")
        self.assertEqual(post_f["file"], "poster.html")
        self.assertEqual(post_f["message"], "标题接近裁切线")

        # 5. 纯字符串与空字符串兜底
        str_f = _diagnostics.normalize_finding("检测到未闭合标签", source="legacy")
        self.assertEqual(str_f["message"], "检测到未闭合标签")
        empty_f = _diagnostics.normalize_finding("", source="legacy")
        self.assertTrue(empty_f["message"].strip())
        self.assertIn("YF000", empty_f["message"])

    def test_03_build_sarif_log_dedup_and_locations(self) -> None:
        """验证 SARIF 2.1.0 结构、rules 去重、level 映射与 artifactLocation.uri。"""
        findings = [
            {"code": "R1", "severity": "P0", "file": "a\\b.html", "title": "错误 A", "detail": "错误 A", "fix": "修复 A"},
            {"code": "R1", "severity": "error", "file": "c.html", "message": "错误 B"},
            {"code": "R2", "severity": "warn", "file": "d.css", "title": "警告 C", "line": 7},
            {"code": "R3", "severity": "P2", "title": "提示 D"},
        ]
        log = _diagnostics.build_sarif_log(findings, tool_name="yf-test", tool_version="5.36.0")
        results = _assert_valid_sarif_structure(self, log)
        driver = log["runs"][0]["tool"]["driver"]
        self.assertEqual(driver["name"], "yf-test")
        self.assertEqual(driver["version"], "5.36.0")
        self.assertEqual(len(driver["rules"]), 3)
        self.assertEqual(len(results), 4)
        self.assertEqual(results[0]["level"], "error")
        self.assertEqual(results[0]["message"]["text"], "错误 A")
        self.assertEqual(results[0]["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "a/b.html")
        self.assertEqual(results[0]["properties"]["fix"], "修复 A")
        self.assertEqual(results[2]["level"], "warning")
        self.assertEqual(results[2]["locations"][0]["physicalLocation"]["region"]["startLine"], 7)
        self.assertEqual(results[3]["level"], "note")
        self.assertNotIn("locations", results[3])

    def test_04_preflight_clean_and_failing_dirs_export_sarif(self) -> None:
        """端到端验证合规目录（0 results）与含低 DPI PDF + Tailwind 泄漏目录（>=2 results）导出 SARIF。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5360-sarif-") as td:
            root = Path(td)
            clean_dir = root / "clean_dist"
            clean_dir.mkdir(parents=True, exist_ok=True)
            _create_clean_pdf(clean_dir / "clean.pdf", root)
            clean_sarif = root / "clean.sarif.json"

            clean_res = project_bundle.preflight_bundle(
                clean_dir,
                palette_name="celadon-craft",
                brand_compliance=False,
                audit_pdf_pub=True,
                sarif_out=clean_sarif,
            )
            self.assertTrue(clean_res["ok"], clean_res)
            self.assertEqual(clean_res["diagnostics_count"], 0)
            self.assertEqual(clean_res["sarif_path"], str(clean_sarif.resolve()))
            clean_log = json.loads(clean_sarif.read_text(encoding="utf-8"))
            clean_results = _assert_valid_sarif_structure(self, clean_log)
            self.assertEqual(len(clean_results), 0)

            bad_dir = root / "bad_dist"
            bad_dir.mkdir(parents=True, exist_ok=True)
            _create_low_dpi_pdf(bad_dir / "low_dpi.pdf", root)
            (bad_dir / "leak.html").write_text(
                "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>Leak</title></head>"
                "<body style='color:#3b82f6;background:#0f172a'><h1>Test</h1></body></html>",
                encoding="utf-8",
            )
            bad_sarif = root / "bad.sarif.json"

            bad_res = project_bundle.preflight_bundle(
                bad_dir,
                palette_name="warm-editorial",
                brand_compliance=False,
                audit_pdf_pub=True,
                sarif_out=bad_sarif,
            )
            self.assertFalse(bad_res["ok"])
            self.assertGreaterEqual(bad_res["diagnostics_count"], 2)
            bad_log = json.loads(bad_sarif.read_text(encoding="utf-8"))
            bad_results = _assert_valid_sarif_structure(self, bad_log)
            self.assertGreaterEqual(len(bad_results), 2)
            sources = {r.get("properties", {}).get("source") for r in bad_results}
            self.assertIn("brand_dna", sources)
            self.assertIn("pdf_pub_audit", sources)

    def test_05_cli_preflight_sarif_json(self) -> None:
        """端到端验证 CLI preflight --audit-pdf-pub --sarif <file> --json。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5360-cli-") as td:
            root = Path(td)
            out_dir = root / "dist"
            out_dir.mkdir(parents=True, exist_ok=True)
            _create_low_dpi_pdf(out_dir / "doc.pdf", root)
            sarif_file = root / "reports" / "preflight.sarif"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = project_bundle.main([
                    "preflight",
                    str(out_dir),
                    "--no-brand-compliance",
                    "--audit-pdf-pub",
                    "--sarif",
                    str(sarif_file),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload.get("sarif_path"), str(sarif_file.resolve()))
            self.assertGreaterEqual(payload.get("diagnostics_count", 0), 1)
            self.assertTrue(sarif_file.is_file())
            sarif_data = json.loads(sarif_file.read_text(encoding="utf-8"))
            results = _assert_valid_sarif_structure(self, sarif_data)
            self.assertGreaterEqual(len(results), 1)


if __name__ == "__main__":
    unittest.main()
