"""yf-design v5.54.0 Pillar 3: SKILL.md & references/*.md token budget regression guards."""
from __future__ import annotations

from pathlib import Path
import sys
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO / "yf-design"
SKILL_MD = SKILL_DIR / "SKILL.md"
REFS_DIR = SKILL_DIR / "references"
TOOLS_DIR = REPO / "tools"

if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import release as release_tool  # noqa: E402


class TestV5540DocTokenBudget(unittest.TestCase):
    def _load_refs(self) -> list[tuple[Path, str]]:
        refs = sorted(REFS_DIR.glob("*.md"))
        return [(p, p.read_text(encoding="utf-8")) for p in refs]

    def test_01_skill_md_line_and_char_budget(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 40, f"SKILL.md lines {len(lines)} > 40")
        self.assertLessEqual(len(text), 3000, f"SKILL.md chars {len(text)} > 3000")

    def test_02_references_combined_char_budget(self) -> None:
        refs = self._load_refs()
        self.assertEqual(len(refs), 11, f"Expected 11 reference docs, got {len(refs)}")
        total_ref_chars = sum(len(text) for _, text in refs)
        self.assertLessEqual(
            total_ref_chars,
            30000,
            f"references/*.md combined chars {total_ref_chars} > 30000",
        )

    def test_03_each_reference_line_limit(self) -> None:
        for path, text in self._load_refs():
            with self.subTest(file=path.name):
                lines = text.splitlines()
                self.assertLessEqual(
                    len(lines),
                    75,
                    f"{path.name} lines {len(lines)} > 75",
                )

    def test_04_total_docs_char_budget(self) -> None:
        skill_chars = len(SKILL_MD.read_text(encoding="utf-8"))
        ref_chars = sum(len(text) for _, text in self._load_refs())
        total_chars = skill_chars + ref_chars
        self.assertLessEqual(
            total_chars,
            33000,
            f"total_docs_chars {total_chars} > 33000 (SKILL={skill_chars}, refs={ref_chars})",
        )

    def test_05_release_hygiene_gate_passes(self) -> None:
        hyg = release_tool.audit_skill_hygiene()
        self.assertTrue(hyg["ok"], hyg)
        self.assertEqual(hyg["broken_links"], [])
        self.assertEqual(hyg["missing_scripts"], [])
        self.assertTrue(hyg["description_ok"])

    def test_06_skill_md_retains_core_iron_rules_and_slim_flags(self) -> None:
        text = SKILL_MD.read_text(encoding="utf-8")
        for required in ("OKLCH", "OMML", "MathML", "渐进加载", "--batch", "--compact"):
            with self.subTest(required=required):
                self.assertIn(required, text)


if __name__ == "__main__":
    unittest.main()
