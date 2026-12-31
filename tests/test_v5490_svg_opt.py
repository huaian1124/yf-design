#!/usr/bin/env python3
"""Tests for yf-design v5.49.0 zero-dependency SVG optimizer (_svg_opt.py)."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = ROOT / "yf-design" / "scripts"
DOC_PATH = ROOT / "yf-design" / "references" / "poster-build.md"

if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _svg_opt import optimize_svg_file, optimize_svg_string  # noqa: E402

VERBOSE_SVG = """<?xml version="1.0" encoding="UTF-8"?>
<!-- Generator: Inkscape 1.3.2 (exported verbose test asset) -->
<!-- Extra editorial comment to ensure realistic editor bloat -->
<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:xlink="http://www.w3.org/1999/xlink"
     xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
     xmlns:i="http://ns.adobe.com/AdobeIllustrator/10.0/"
     version="1.1"
     role="img"
     aria-labelledby="chart-title"
     viewBox="0.0000 0.0000 400.0000 300.0000"
     width="400.0000"
     height="300.0000"
     inkscape:version="1.3.2"
     sodipodi:docname="verbose_sample.svg">
  <title id="chart-title">Quarterly Revenue Vector</title>
  <metadata id="metadata1">
    <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"
             xmlns:dc="http://purl.org/dc/elements/1.1/">
      <dc:title>Verbose Editor Metadata Block</dc:title>
      <dc:creator>Vector Editor Pro v99.0</dc:creator>
    </rdf:RDF>
  </metadata>
  <sodipodi:namedview id="namedview1" pagecolor="#ffffff" bordercolor="#000000" />
  <defs id="defs1">
    <linearGradient id="brand-grad" x1="0.0000" y1="0.0000" x2="1.0000" y2="1.0000">
      <stop offset="0.0000" stop-color="#1B4D5C" stop-opacity="1.0000" />
      <stop offset="1.0000" stop-color="#D64933" stop-opacity="0.856789" />
    </linearGradient>
    <clipPath id="clip-box">
      <rect x="10.0000" y="10.0000" width="380.0000" height="280.0000" rx="8.123456" />
    </clipPath>
    <filter id="soft-blur">
      <feGaussianBlur stdDeviation="2.34567" />
    </filter>
    <marker id="arrow-head" markerWidth="10" markerHeight="10" refX="5" refY="5" orient="auto">
      <path d="M 0 0 L 10 5 L 0 10 z" fill="#1B4D5C" />
    </marker>
  </defs>
  <g id="empty-wrapper"></g>
  <g id="redundant-wrapper">
    <g>
      <path id="unused-shape-id"
            d="M 12.34567 45.67891 L 120.0000 88.50000 C 150.1234 90.0000 180.9876 110.2500 220.0000 150.0000 Z"
            fill="url(#brand-grad)"
            clip-path="url(#clip-box)"
            filter="url(#soft-blur)"
            marker-end="url(#arrow-head)"
            fill-opacity="1"
            stroke-opacity="1"
            opacity="1"
            stroke-dasharray="none"
            fill-rule="nonzero"
            transform="translate(10.0000, 20.5000)"
            inkscape:label="main-path" />
    </g>
    <polygon id="poly-unused"
             points="10.12345,20.98765 100.0000,40.5000 200.3333,80.0000"
             fill="#1B4D5C"
             opacity="1"
             fill-rule="nonzero" />
    <circle cx="1.23e-4" cy="50.0000" r="12.3456" fill="#D64933" />
    <use xlink:href="#brand-grad" />
  </g>
</svg>
"""


class TestSvgOptimizer(unittest.TestCase):
    def test_reduction_validity_and_preservation(self) -> None:
        out_svg, stats = optimize_svg_string(VERBOSE_SVG, precision=2)
        self.assertTrue(stats["xml_valid"])
        self.assertGreaterEqual(stats["reduction_pct"], 25.0)
        self.assertGreater(stats["removed_nodes"], 0)
        self.assertGreater(stats["rounded_numbers"], 0)
        self.assertEqual(stats["saved_bytes"], stats["original_bytes"] - stats["optimized_bytes"])

        # Strict XML parse
        root = ET.fromstring(out_svg)

        # Accessibility preserved
        self.assertEqual(root.attrib.get("role"), "img")
        self.assertEqual(root.attrib.get("aria-labelledby"), "chart-title")
        titles = [el for el in root.iter() if el.tag.endswith("title")]
        self.assertEqual(len(titles), 1)
        self.assertEqual(titles[0].attrib.get("id"), "chart-title")
        self.assertEqual(titles[0].text, "Quarterly Revenue Vector")

        # Editor metadata / comments stripped
        self.assertNotIn("<!--", out_svg)
        self.assertNotIn("inkscape", out_svg.lower())
        self.assertNotIn("sodipodi", out_svg.lower())
        self.assertNotIn("<metadata", out_svg.lower())

        # Referenced defs & url(#id) intact
        for expected in (
            'id="brand-grad"',
            'id="clip-box"',
            'id="soft-blur"',
            'id="arrow-head"',
            "url(#brand-grad)",
            "url(#clip-box)",
            "url(#soft-blur)",
            "url(#arrow-head)",
            'href="#brand-grad"',
        ):
            self.assertIn(expected, out_svg)

        # Scientific notation not corrupted
        self.assertIn("1.23e-4", out_svg)
        # Path commands & rounded trailing zeros cleaned
        self.assertIn("M 12.35 45.68 L 120 88.5", out_svg)
        # Redundant default attrs stripped
        self.assertNotIn('fill-opacity="1"', out_svg)
        self.assertNotIn('stroke-opacity="1"', out_svg)
        self.assertNotIn('stroke-dasharray="none"', out_svg)
        self.assertNotIn('fill-rule="nonzero"', out_svg)
        self.assertNotIn('version="1.1"', out_svg)
        # Unreferenced ids stripped when preserve_ids=False
        self.assertNotIn('id="unused-shape-id"', out_svg)
        self.assertNotIn('id="poly-unused"', out_svg)

    def test_file_api_and_cli_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "in.svg"
            dst = Path(tmp) / "out.svg"
            src.write_text(VERBOSE_SVG, encoding="utf-8")

            api_stats = optimize_svg_file(src, dst, precision=2)
            self.assertTrue(dst.exists())
            self.assertTrue(api_stats["xml_valid"])
            self.assertGreaterEqual(api_stats["reduction_pct"], 25.0)

            cli_dst = Path(tmp) / "cli_out.svg"
            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPT_DIR / "_svg_opt.py"),
                    str(src),
                    "--out",
                    str(cli_dst),
                    "--precision",
                    "2",
                    "--json",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["xml_valid"])
            self.assertGreaterEqual(payload["reduction_pct"], 25.0)
            self.assertTrue(cli_dst.exists())
            ET.fromstring(cli_dst.read_text(encoding="utf-8"))

    def test_poster_build_doc_line_budget(self) -> None:
        lines = DOC_PATH.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(
            len(lines),
            90,
            f"poster-build.md must be <= 90 lines, got {len(lines)}",
        )


if __name__ == "__main__":
    unittest.main()
