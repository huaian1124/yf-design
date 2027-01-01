"""Tests for yf-design v5.50.0 Pillar 4: Design System Governance Scorecard."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from _project_bundle.ds_scorecard import DIMENSION_WEIGHTS, build_ds_scorecard  # noqa: E402
import ui_audit  # noqa: E402


def _make_rich_ds(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "tokens.dtcg.json").write_text(
        json.dumps(
            {
                "color": {
                    "brand": {
                        "primary": {"$type": "color", "$value": "#B84A27"},
                    },
                    "semantic": {
                        "light": {
                            "bg": {"$type": "color", "$value": "#FAF7F2"},
                            "fg": {"$type": "color", "$value": "#1F1D1A"},
                        },
                        "dark": {
                            "bg": {"$type": "color", "$value": "#171512"},
                            "fg": {"$type": "color", "$value": "#F5F2EC"},
                        },
                        "accent": {"$type": "color", "$value": "{color.brand.primary}"},
                    },
                },
                "brands": {"alpha": "#B84A27", "beta": "#2D5A4A"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / "tokens.css").write_text(
        """:root {
  color-scheme: light dark;
  --ds-bg: #FAF7F2;
  --ds-fg: #1F1D1A;
  --ds-accent: #B84A27;
  --ds-border: #D9D2C5;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --ds-bg: #171512;
    --ds-fg: #F5F2EC;
  }
}
:root[data-brand="beta"] {
  --ds-accent: #2D5A4A;
}
:focus-visible { outline: 3px solid var(--ds-accent); outline-offset: 2px; }
@media (prefers-reduced-motion: reduce) { * { transition: none; } }
body { font-size: 16px; background: var(--ds-bg); color: var(--ds-fg); }
""",
        encoding="utf-8",
    )
    (root / "registry.json").write_text(
        json.dumps(
            {
                "version": "1.0.0",
                "$schema": "https://example.invalid/registry.schema.json",
                "license": "MIT",
                "components": [{"name": "Button", "path": "components/Button.tsx"}],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    comp_dir = root / "components"
    comp_dir.mkdir(exist_ok=True)
    (comp_dir / "Button.tsx").write_text(
        'export function Button({ label }: { label: string }) { return <button aria-label={label}>{label}</button>; }\n',
        encoding="utf-8",
    )
    (root / "index.html").write_text(
        """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>设计系统目录</title>
<link rel="stylesheet" href="tokens.css">
</head>
<body>
<header><h1>设计系统目录</h1></header>
<main><p>规范化令牌与组件示例。</p></main>
</body>
</html>
""",
        encoding="utf-8",
    )
    (root / "README.md").write_text("# Design System\n\nGovernance docs.\n", encoding="utf-8")
    (root / "logo.svg").write_text(
        '<svg viewBox="0 0 24 24" role="img" aria-label="Logo"><title>Logo</title><circle cx="12" cy="12" r="8"/></svg>\n',
        encoding="utf-8",
    )
    return root


def _make_slop_dir(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "index.html").write_text(
        """<html><body>
<div class="bg-blue-500 text-gray-100 from-purple-500 via-pink-500 bg-indigo-600">
<p style="font-size:11px; color:#cccccc; background:#dddddd">John Doe</p>
<img src="banner.png">
<input type="text">
</div>
</body></html>
""",
        encoding="utf-8",
    )
    (root / "dirty.svg").write_text(
        '<svg xmlns:inkscape="http://www.inkscape.org"><script>alert(1)</script><rect width="10" height="10"/></svg>',
        encoding="utf-8",
    )
    return root


class TestV5500DsScorecard(unittest.TestCase):
    def test_rich_ds_scores_higher_than_slop_and_html_passes_ui_audit(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5500-ds-") as td:
            tmp_path = Path(td)
            rich_dir = _make_rich_ds(tmp_path / "rich")
            slop_dir = _make_slop_dir(tmp_path / "slop")

            sarif_path = tmp_path / "rich_out" / "scorecard.sarif.json"
            rich_res = build_ds_scorecard(
                rich_dir,
                out_dir=tmp_path / "rich_out",
                brand_name="Celadon Studio",
                sarif_out=sarif_path,
            )
            slop_res = build_ds_scorecard(
                slop_dir,
                out_dir=tmp_path / "slop_out",
                brand_name="Slop App",
            )

            self.assertAlmostEqual(sum(DIMENSION_WEIGHTS.values()), 1.0, places=6)
            self.assertGreater(rich_res["overall_score"], slop_res["overall_score"])
            self.assertGreaterEqual(rich_res["overall_score"], 85.0)
            self.assertLess(slop_res["overall_score"], 60.0)

            html_path = Path(rich_res["html_path"])
            self.assertTrue(html_path.is_file())
            audit_res = ui_audit.audit_paths([html_path])
            self.assertEqual(audit_res["error_count"], 0, f"Unexpected ui_audit errors: {audit_res['findings']}")
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("viewBox=", html_text)
            self.assertIn("radar-svg", html_text)

            json_path = Path(rich_res["json_path"])
            self.assertTrue(json_path.is_file())
            saved = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["grade"], rich_res["grade"])

            self.assertTrue(sarif_path.is_file())
            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif["version"], "2.1.0")
            self.assertEqual(len(sarif["runs"]), 1)

    def test_brand_identity_reference_line_budget(self) -> None:
        ref_path = REPO_ROOT / "yf-design" / "references" / "brand-identity.md"
        lines = ref_path.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(len(lines), 90, f"brand-identity.md exceeds 90-line budget: {len(lines)} lines")
        text = "\n".join(lines)
        for token in ("ui_kit.py multi-brand", "brand_guide.py lottie", "visual_diff.py dom-diff", "project_bundle.py ds-scorecard"):
            self.assertIn(token, text)

    def test_cli_ds_scorecard_json(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-v5500-ds-cli-") as td:
            tmp_path = Path(td)
            rich_dir = _make_rich_ds(tmp_path / "cli_rich")
            out_dir = tmp_path / "cli_out"
            sarif_path = out_dir / "ds.sarif.json"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS_DIR / "project_bundle.py"),
                    "ds-scorecard",
                    str(rich_dir),
                    "--out-dir",
                    str(out_dir),
                    "--tokens",
                    str(rich_dir / "tokens.dtcg.json"),
                    "--brand",
                    "CLI Brand",
                    "--sarif",
                    str(sarif_path),
                    "--min-score",
                    "80",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, f"CLI failed: {proc.stderr}\n{proc.stdout}")
            data = json.loads(proc.stdout)
            self.assertTrue(data["passed_gate"])
            self.assertGreaterEqual(data["overall_score"], 80.0)
            self.assertTrue(Path(data["sarif_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
