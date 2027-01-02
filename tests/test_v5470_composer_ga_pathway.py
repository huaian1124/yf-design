"""v5.47.0 Pillar 3 验收测试：pathway SVG/spec 无缝嵌入 Graphical Abstract 与复合图组图器。"""
from __future__ import annotations

from contextlib import contextmanager
import sys
import tempfile
import types
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import academic_poster  # noqa: E402
import figure_composer  # noqa: E402


_SAMPLE_SVG = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 600 220" width="600" height="220">\n'
    '  <rect x="20" y="60" width="140" height="80" rx="12" fill="#E8F1FA" stroke="#2B5B84" stroke-width="2"/>\n'
    '  <text x="90" y="106" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#18324A">Ligand</text>\n'
    '  <line x1="160" y1="100" x2="225" y2="100" stroke="#2B5B84" stroke-width="3"/>\n'
    '  <rect x="230" y="60" width="140" height="80" rx="12" fill="#EAF7F1" stroke="#1E7D5A" stroke-width="2"/>\n'
    '  <text x="300" y="106" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#134A36">Receptor</text>\n'
    '  <line x1="370" y1="100" x2="435" y2="100" stroke="#1E7D5A" stroke-width="3"/>\n'
    '  <rect x="440" y="60" width="140" height="80" rx="12" fill="#FDF2E9" stroke="#C06C2B" stroke-width="2"/>\n'
    '  <text x="510" y="106" text-anchor="middle" font-family="sans-serif" font-size="16" fill="#6E3B14">Response</text>\n'
    '</svg>'
)


@contextmanager
def _patch_single_module(name: str, mod: types.ModuleType):
    """仅替换单个 sys.modules 条目，避免 mock.patch.dict 退出时误删懒加载的 numpy/matplotlib C 扩展。"""
    sentinel = object()
    prev = sys.modules.get(name, sentinel)
    sys.modules[name] = mod
    try:
        yield
    finally:
        if prev is sentinel:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = prev


def _write_png(path: Path, size: tuple[int, int] = (600, 300), color: tuple[int, int, int] = (232, 241, 250)) -> Path:
    img = Image.new("RGB", size, color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([20, 20, size[0] - 20, size[1] - 20], outline=(43, 91, 132), width=4)
    img.save(path, format="PNG")
    return path


class V5470ComposerGaPathwayTests(unittest.TestCase):
    def test_ga_inline_pathway_svg_png_and_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec = {
                "preset": "elsevier",
                "title": "Signaling Pathway Summary",
                "pathway_svg": _SAMPLE_SVG,
                "pathway_caption": "Canonical ligand-receptor cascade",
            }
            res = academic_poster.build_graphical_abstract(
                spec,
                root / "ga_inline",
                formats=("png", "pdf", "html"),
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["layout_audit"].get("pathway_count"), 1)
            self.assertEqual(res["layout_audit"].get("pdf_pages"), 1)

            html_text = Path(res["outputs"]["html"]).read_text(encoding="utf-8")
            self.assertIn('class="ga-pathway-frame"', html_text)
            self.assertIn("Receptor", html_text)
            self.assertNotIn("<?xml", html_text)

            png_path = Path(res["outputs"]["png"])
            pdf_path = Path(res["outputs"]["pdf"])
            self.assertTrue(png_path.is_file() and png_path.stat().st_size > 0)
            self.assertTrue(pdf_path.is_file() and pdf_path.stat().st_size > 0)
            with Image.open(png_path) as im:
                self.assertEqual(im.size, (res["width_px"], res["height_px"]))

    def test_ga_pathway_svg_file_path_with_stages(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            svg_file = root / "cascade.svg"
            svg_file.write_text(_SAMPLE_SVG, encoding="utf-8")

            spec = {
                "preset": "elsevier",
                "title": "Pathway With Stage Strip",
                "pathway_svg": str(svg_file),
                "stages": [
                    {"tag": "1", "title": "Activation", "paragraphs": ["Ligand binds receptor."]},
                    {"tag": "2", "title": "Outcome", "paragraphs": ["Gene expression rises."], "highlight": True},
                ],
            }
            res = academic_poster.build_graphical_abstract(
                spec,
                root / "ga_file",
                formats=("png", "pdf", "html"),
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["layout_audit"].get("pathway_count"), 1)
            self.assertEqual(res["layout_audit"].get("stage_count"), 2)
            html_text = Path(res["outputs"]["html"]).read_text(encoding="utf-8")
            self.assertIn('class="ga-pathway-frame"', html_text)
            self.assertIn('class="ga-body ga-body-with-pathway"', html_text)
            self.assertIn("Ligand", html_text)

    def test_ga_pathway_spec_lazy_import(self) -> None:
        called: dict[str, object] = {}
        fake_mod = types.ModuleType("pathway_diagram")

        def _fake_render_pathway_svg(pw_spec: dict, *, palette_name: str | None = None) -> str:
            called["spec"] = pw_spec
            called["palette_name"] = palette_name
            return _SAMPLE_SVG

        fake_mod.render_pathway_svg = _fake_render_pathway_svg  # type: ignore[attr-defined]

        with tempfile.TemporaryDirectory() as td, _patch_single_module("pathway_diagram", fake_mod):
            root = Path(td)
            pw_spec = {"nodes": [{"id": "A"}, {"id": "B"}], "edges": [{"src": "A", "dst": "B"}]}
            html_str, counts = academic_poster._build_ga_html(
                {"title": "Lazy GA Pathway", "pathway_spec": pw_spec},
                preset_key="elsevier",
                width_px=1328,
                height_px=531,
                dpi=300,
                layout="horizontal",
                theme=academic_poster.palette_mod.resolve_theme(palette_name="academic-paper", font_style="academic"),
                palette_name="academic-paper",
                tmp_dir=root,
            )
            self.assertEqual(called.get("spec"), pw_spec)
            self.assertEqual(called.get("palette_name"), "academic-paper")
            self.assertEqual(counts.get("pathway_count"), 1)
            self.assertIn('class="ga-pathway-frame"', html_str)
            self.assertIn("Response", html_str)

    def test_composer_svg_panel_and_pathway_spec_dispatch(self) -> None:
        calls: list[dict[str, object]] = []
        fake_mod = types.ModuleType("pathway_diagram")

        def _fake_render_pathway_diagram(
            pw_spec: dict,
            out_base: Path,
            *,
            formats: tuple[str, ...] = ("svg", "png"),
            dpi: int = 300,
        ) -> dict:
            calls.append({"spec": pw_spec, "formats": formats, "dpi": dpi})
            out_base = Path(out_base)
            svg_p = out_base.with_suffix(".svg")
            png_p = out_base.with_suffix(".png")
            svg_p.write_text(_SAMPLE_SVG, encoding="utf-8")
            _write_png(png_p, size=(600, 220))
            return {
                "ok": True,
                "outputs": {"svg": str(svg_p), "png": str(png_p)},
                "diagram_layouts": [{"kind": "pathway"}],
            }

        fake_mod.render_pathway_diagram = _fake_render_pathway_diagram  # type: ignore[attr-defined]

        with tempfile.TemporaryDirectory() as td, _patch_single_module("pathway_diagram", fake_mod):
            root = Path(td)
            svg_file = root / "direct_pathway.svg"
            svg_file.write_text(_SAMPLE_SVG, encoding="utf-8")

            spec = {
                "journal": "nature-double",
                "cols": 2,
                "dpi": 300,
                "panels": [
                    {"path": str(svg_file), "title": "Direct SVG Pathway"},
                    {
                        "pathway_spec": {"nodes": [{"id": "X"}, {"id": "Y"}]},
                        "title": "Rendered Pathway Spec",
                    },
                ],
            }
            res = figure_composer.compose_figure(
                spec,
                root / "composite_pathway",
                formats=("png", "pdf"),
                base_dir=root,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["formats"], ("svg", "png"))
            self.assertEqual(calls[0]["dpi"], 300)

            panel_kinds = [p["source_kind"] for p in res["panels"]]
            self.assertEqual(panel_kinds, ["vector", "pathway"])
            self.assertEqual(res["panels"][1].get("chart_type"), "pathway")
            self.assertTrue(Path(res["outputs"]["png"]).is_file())
            self.assertTrue(Path(res["outputs"]["pdf"]).is_file())

    def test_composer_type_pathway_dispatch(self) -> None:
        calls: list[dict[str, object]] = []
        fake_mod = types.ModuleType("pathway_diagram")

        def _fake_render_pathway_diagram(
            pw_spec: dict,
            out_base: Path,
            *,
            formats: tuple[str, ...] = ("svg", "png"),
            dpi: int = 300,
        ) -> dict:
            calls.append({"spec": pw_spec, "formats": formats, "dpi": dpi})
            out_base = Path(out_base)
            svg_p = out_base.with_suffix(".svg")
            svg_p.write_text(_SAMPLE_SVG, encoding="utf-8")
            return {"ok": True, "outputs": {"svg": str(svg_p)}}

        fake_mod.render_pathway_diagram = _fake_render_pathway_diagram  # type: ignore[attr-defined]

        with tempfile.TemporaryDirectory() as td, _patch_single_module("pathway_diagram", fake_mod):
            root = Path(td)
            spec = {
                "journal": "nature-single",
                "dpi": 300,
                "panels": [
                    {"type": "pathway", "title": "SVG Fallback Pathway", "nodes": [{"id": "N1"}]},
                ],
            }
            res = figure_composer.compose_figure(
                spec,
                root / "composite_pathway_type",
                formats=("png",),
                base_dir=root,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(calls), 1)
            self.assertEqual(calls[0]["formats"], ("svg", "png"))
            self.assertEqual(res["panels"][0]["source_kind"], "pathway")


if __name__ == "__main__":
    unittest.main()
