"""v5.49.0 Pillar 1: Hou & Zhang (CVPR 2007) 视觉显著性热力图与焦点层级审计单测。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "yf-design" / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _saliency_audit  # noqa: E402
import aesthetic_audit  # noqa: E402


def _make_hero_poster(path: Path, size: tuple[int, int] = (320, 480)) -> Path:
    """Create a dark clean poster with a bold bright focal hero emblem in the upper half."""
    w, h = size
    im = Image.new("RGB", (w, h), (16, 18, 24))
    draw = ImageDraw.Draw(im)
    cx, cy = w // 2, int(h * 0.22)
    draw.ellipse((cx - 56, cy - 56, cx + 56, cy + 56), fill=(255, 224, 92))
    draw.rectangle((cx - 28, cy - 28, cx + 28, cy + 28), fill=(28, 12, 48))
    draw.rectangle((cx - 72, cy + 72, cx + 72, cy + 88), fill=(242, 240, 235))
    im.save(path, format="PNG")
    return path


def _make_noisy_canvas(path: Path, size: tuple[int, int] = (320, 480), seed: int = 7) -> Path:
    """Create a uniformly noisy image with no dominant focal point."""
    rng = np.random.default_rng(seed)
    w, h = size
    noise = rng.integers(0, 256, size=(h, w, 3), dtype=np.uint8)
    Image.fromarray(noise, mode="RGB").save(path, format="PNG")
    return path


class TestSaliencyAuditV5490(unittest.TestCase):
    def test_hero_poster_localization_and_hierarchy_vs_noise(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-sal-") as td:
            root = Path(td)
            hero_path = _make_hero_poster(root / "hero.png")
            noise_path = _make_noisy_canvas(root / "noise.png")

            sal_map, meta = _saliency_audit.compute_saliency_map(hero_path)
            self.assertEqual(sal_map.shape, (480, 320))
            self.assertGreaterEqual(float(sal_map.min()), 0.0)
            self.assertLessEqual(float(sal_map.max()), 1.0)
            self.assertEqual(meta["file"], "hero.png")

            hero_res = _saliency_audit.audit_visual_saliency(hero_path)
            noise_res = _saliency_audit.audit_visual_saliency(noise_path)

            self.assertGreater(hero_res["above_fold_ratio"], 0.55, hero_res)
            self.assertGreater(
                hero_res["hierarchy_score"],
                noise_res["hierarchy_score"],
                {"hero": hero_res, "noise": noise_res},
            )
            self.assertIn(hero_res["verdict"], {"clear-focal", "balanced"})
            self.assertGreaterEqual(len(hero_res["top_focal_points"]), 1)
            self.assertLess(hero_res["top_focal_points"][0]["y_norm"], 0.55)
            self.assertIn("center_of_mass", hero_res)
            self.assertIn("focal_concentration", hero_res)

    def test_heatmap_overlay_png_export(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-sal-hm-") as td:
            root = Path(td)
            hero_path = _make_hero_poster(root / "hero.png")
            hm_path = root / "heatmaps" / "hero-saliency.png"

            res = _saliency_audit.audit_visual_saliency(hero_path, out_heatmap=hm_path, alpha=0.5)
            self.assertEqual(res["heatmap_path"], str(hm_path))
            self.assertTrue(hm_path.is_file())
            self.assertGreater(hm_path.stat().st_size, 1000)

            with Image.open(hm_path) as out_im:
                self.assertGreaterEqual(out_im.width, 320)
                self.assertEqual(out_im.height, 480 + 56)

    def test_cli_saliency_and_json_flag(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-sal-cli-") as td:
            root = Path(td)
            hero_path = _make_hero_poster(root / "hero.png")
            out_sheet = root / "cmp.png"
            sal_dir = root / "sal_out"

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = aesthetic_audit.main(
                    [
                        str(hero_path),
                        "--out",
                        str(out_sheet),
                        "--saliency",
                        "--saliency-dir",
                        str(sal_dir),
                        "--json",
                    ]
                )
            self.assertEqual(rc, 0, buf.getvalue())
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload["ok"])
            self.assertIn("saliency", payload)
            self.assertEqual(payload["saliency"]["count"], 1)
            item_sal = payload["items"][0]["saliency"]
            self.assertGreater(item_sal["above_fold_ratio"], 0.55)
            self.assertTrue(Path(item_sal["heatmap_path"]).is_file())


if __name__ == "__main__":
    unittest.main()
