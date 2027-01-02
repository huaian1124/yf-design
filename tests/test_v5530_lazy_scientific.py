"""v5.53.0 Pillar 2: Zero top-level heavy imports across scientific chart & stats scripts."""
from __future__ import annotations

import json
import subprocess
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

HEAVY_MODULES = frozenset({"numpy", "scipy", "matplotlib", "PIL", "networkx"})

TARGET_MODULES = (
    "figure_chart",
    "figure_advanced",
    "figure_clinical_omics",
    "diagram_layout",
    "stats_engine",
    "data_to_chart",
    "figure_composer",
    "figure_pgfplots",
    "_zoom_inset",
)


def _import_in_fresh_subprocess(mod_name: str) -> list[str]:
    code = (
        f"import json, sys; "
        f"sys.path.insert(0, {str(SCRIPTS_DIR)!r}); "
        f"import {mod_name}; "
        f"heavy = sorted({sorted(HEAVY_MODULES)!r}); "
        f"loaded = [m for m in heavy if m in sys.modules or any(k.startswith(m + '.') for k in sys.modules)]; "
        f"print(json.dumps(loaded))"
    )
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", "-c", code],
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )
    return json.loads(proc.stdout.strip().splitlines()[-1])


class TestLazyScientificImports(unittest.TestCase):
    def test_01_figure_chart_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("figure_chart"), [])

    def test_02_figure_advanced_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("figure_advanced"), [])

    def test_03_figure_clinical_omics_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("figure_clinical_omics"), [])

    def test_04_diagram_layout_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("diagram_layout"), [])

    def test_05_stats_engine_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("stats_engine"), [])

    def test_06_data_to_chart_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("data_to_chart"), [])

    def test_07_figure_composer_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("figure_composer"), [])

    def test_08_figure_pgfplots_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("figure_pgfplots"), [])

    def test_09_zoom_inset_zero_heavy_imports(self) -> None:
        self.assertEqual(_import_in_fresh_subprocess("_zoom_inset"), [])

    def test_10_figure_chart_cli_help_fast(self) -> None:
        t0 = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(SCRIPTS_DIR / "figure_chart.py"), "--help"],
            capture_output=True,
            text=True,
            timeout=15,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)
        self.assertLess(elapsed_ms, 1500.0, msg=f"figure_chart.py --help took {elapsed_ms:.1f}ms")

    def test_11_clinical_omics_pep562_exports_and_dir(self) -> None:
        import figure_clinical_omics as fco

        self.assertIn("kaplan_meier", fco.CLINICAL_OMICS_PANEL_TYPES)
        self.assertIn("shap_beeswarm", fco.CLINICAL_OMICS_PANEL_TYPES)
        listing = dir(fco)
        for name in (
            "_draw_kaplan_meier",
            "_draw_clustermap",
            "draw_superplot_panel",
            "draw_shap_beeswarm_panel",
            "draw_spatial_tissue_panel",
            "draw_cross_layout_panel",
        ):
            self.assertIn(name, listing)
            self.assertTrue(callable(getattr(fco, name)))
        with self.assertRaises(AttributeError):
            _ = fco.nonexistent_symbol_v5530

    def test_12_functional_sanity_across_lazy_modules(self) -> None:
        import data_to_chart
        import diagram_layout
        import figure_advanced
        import figure_chart
        import figure_pgfplots
        import stats_engine

        self.assertIn("academic-paper", figure_chart.ALL_PALETTES)
        self.assertTrue(callable(figure_chart.colorblind_safe_series))
        self.assertTrue(callable(figure_chart.resolve_theme))
        self.assertIn("story_line", data_to_chart.EDITORIAL_TYPES)
        self.assertEqual(len(data_to_chart.EDITORIAL_TYPES), 18)
        self.assertEqual(figure_advanced.sanitize_mpl_text("H\u2082O"), "H$_2$O")
        self.assertGreater(diagram_layout._visual_text_width("ABC"), 0.0)
        self.assertEqual(figure_pgfplots._hex6("#1f4e79"), "1F4E79")
        summary = stats_engine.summarize_group([1.0, 2.0, 3.0, 4.0], name="g1")
        self.assertEqual(summary["n"], 4)
        self.assertAlmostEqual(summary["mean"], 2.5, places=6)


if __name__ == "__main__":
    unittest.main()
