"""yf-design v5.8.0 M1 验收测试：可二次拖拽编辑 .drawio 系统架构图 + PlotNeuralNet 2.5D 神经网络架构图引擎。"""
from __future__ import annotations

import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import arch_diagram  # noqa: E402
from _common import count_pdf_pages  # noqa: E402
import palette  # noqa: E402

_HEX_RE = re.compile(r"#[0-9A-Fa-f]{6}\b")


def _sample_system_spec_lr() -> dict:
    return {
        "mode": "system",
        "title": "Grounded RAG Verification System",
        "subtitle": "Three-stage pipeline with cross-layer skip and guardrail feedback loop",
        "direction": "LR",
        "palette": "academic-paper",
        "groups": [
            {"id": "ingest", "label": "1. Retrieval Stage", "color": "primary"},
            {"id": "reason", "label": "2. Reasoning Stage", "color": "secondary"},
            {"id": "verify", "label": "3. Verification Stage", "color": "tertiary"},
        ],
        "nodes": [
            {"id": "q", "label": "User Query", "sublabel": "Intent Router", "group": "ingest", "shape": "stadium", "role": "input"},
            {"id": "kb", "label": "Vector DB", "sublabel": "Dense + BM25", "group": "ingest", "shape": "cylinder", "role": "storage"},
            {"id": "ret", "label": "Hybrid Retriever", "sublabel": "Top-K Rerank", "group": "ingest", "shape": "rounded", "role": "process"},
            {"id": "llm", "label": "Synthesis Core", "sublabel": "Grounded LLM", "group": "reason", "shape": "hexagon", "role": "highlight"},
            {"id": "guard", "label": "Factuality Gate", "sublabel": "Citation Check", "group": "verify", "shape": "diamond", "role": "decision"},
            {"id": "out", "label": "Final Report", "sublabel": "Verified Output", "group": "verify", "shape": "document", "role": "output"},
        ],
        "edges": [
            {"from": "q", "to": "ret", "label": "Query"},
            {"from": "kb", "to": "ret", "label": "Chunks"},
            {"from": "ret", "to": "llm", "label": "Evidence"},
            {"from": "q", "to": "llm", "label": "Constraints", "style": "dashed"},
            {"from": "llm", "to": "guard", "label": "Draft"},
            {"from": "guard", "to": "out", "label": "Approved"},
            {"from": "guard", "to": "ret", "label": "Re-retrieve", "style": "dashed"},
        ],
    }


def _sample_neural_spec() -> dict:
    return {
        "mode": "neural",
        "title": "Hybrid U-Net + ViT Tensor Architecture",
        "subtitle": "2.5D Isometric Prisms with Multi-Block Stacking and Skip Bridges",
        "palette": "academic-paper",
        "legend": True,
        "layers": [
            {"id": "in", "type": "input", "label": "Input Image", "dim": "224×224×3", "h": 96, "d": 54, "w": 18, "blocks": 1},
            {"id": "c1", "type": "conv", "label": "Conv Stem", "dim": "112×112×64", "h": 84, "d": 48, "w": 28, "blocks": 2},
            {"id": "p1", "type": "pool", "label": "MaxPool", "dim": "56×56×128", "h": 70, "d": 42, "w": 18, "blocks": 1},
            {"id": "tr", "type": "transformer", "label": "MHSA×4", "dim": "28×28×256", "h": 60, "d": 40, "w": 40, "blocks": 4},
            {"id": "att", "type": "attention", "label": "Cross-Attn", "dim": "28×28×256", "h": 60, "d": 40, "w": 24, "blocks": 2},
            {"id": "up", "type": "upconv", "label": "UpConv", "dim": "112×112×64", "h": 84, "d": 48, "w": 26, "blocks": 2},
            {"id": "cat", "type": "concat", "label": "Fuse", "dim": "112×112×128", "h": 84, "d": 48, "w": 20, "blocks": 1},
            {"id": "out", "type": "output", "label": "Seg Head", "dim": "224×224×K", "h": 96, "d": 54, "w": 18, "blocks": 1},
        ],
        "connections": [
            {"from": "in", "to": "c1", "type": "forward"},
            {"from": "c1", "to": "p1", "type": "forward"},
            {"from": "p1", "to": "tr", "type": "forward"},
            {"from": "tr", "to": "att", "type": "forward"},
            {"from": "att", "to": "up", "type": "forward"},
            {"from": "up", "to": "cat", "type": "forward"},
            {"from": "cat", "to": "out", "type": "forward"},
            {"from": "tr", "to": "up", "type": "residual", "label": "Residual"},
            {"from": "c1", "to": "cat", "type": "skip", "label": "Skip Concat"},
        ],
    }


class V580ArchDiagramTests(unittest.TestCase):
    def test_01_system_mode_end_to_end_zero_collision(self) -> None:
        """1. system 模式端到端导出 .svg/.png/.pdf/.drawio，硬断言零重叠、零穿模与 300 DPI / 单页 PDF。"""
        spec = _sample_system_spec_lr()
        with tempfile.TemporaryDirectory() as td:
            res = arch_diagram.build_arch_diagram(
                spec,
                Path(td) / "rag_system",
                formats=("svg", "png", "pdf", "drawio"),
                scale=3,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "system")
            metrics = res["layout_metrics"]
            self.assertEqual(metrics["node_overlaps"], 0)
            self.assertEqual(metrics["group_overlaps"], 0)
            self.assertEqual(metrics["edge_node_hits"], 0)
            self.assertGreater(metrics["width"], 400)
            self.assertGreater(metrics["height"], 200)

            for key in ("svg", "png", "pdf", "drawio"):
                p = Path(res["outputs"][key])
                self.assertTrue(p.is_file(), f"缺少输出文件 {key}")
                self.assertGreater(p.stat().st_size, 500, f"输出文件 {key} 过小")

            with Image.open(res["outputs"]["png"]) as im:
                dpi = im.info.get("dpi")
                self.assertIsNotNone(dpi)
                self.assertAlmostEqual(float(dpi[0]), 300.0, delta=1.5)
                self.assertGreaterEqual(im.width, metrics["width"] * 2)

            self.assertEqual(count_pdf_pages(Path(res["outputs"]["pdf"])), 1)

    def test_02_drawio_xml_strict_structure_and_waypoints(self) -> None:
        """2. .drawio XML 严格校验：可解析且包含 <mxfile>/<mxGraphModel>/全部 groups/nodes/edges 及回边 waypoints。"""
        spec = _sample_system_spec_lr()
        rendered = arch_diagram.render_system_svg(spec)
        root = ET.fromstring(rendered["drawio"])
        self.assertEqual(root.tag, "mxfile")
        model = root.find(".//mxGraphModel")
        self.assertIsNotNone(model)

        cells = root.findall(".//mxCell")
        cell_ids = {c.attrib.get("id", "") for c in cells}

        for g in spec["groups"]:
            self.assertIn(f"grp_{g['id']}", cell_ids)
        for n in spec["nodes"]:
            self.assertIn(f"node_{n['id']}", cell_ids)

        edge_cells = [c for c in cells if c.attrib.get("edge") == "1"]
        self.assertEqual(len(edge_cells), len(spec["edges"]))

        # 验证反馈回边 guard -> ret 具备正交拐点 Array[as="points"]
        fb_edges = [
            c for c in edge_cells
            if c.attrib.get("source") == "node_guard" and c.attrib.get("target") == "node_ret"
        ]
        self.assertEqual(len(fb_edges), 1)
        points = fb_edges[0].findall(".//Array[@as='points']/mxPoint")
        self.assertGreaterEqual(len(points), 4)

    def test_03_system_tb_direction_all_6_shapes_and_cjk(self) -> None:
        """3. system 模式支持 TB 纵向布局、全部 6 种节点形状与中文标签，零碰撞。"""
        spec = {
            "mode": "system",
            "title": "临床多模态推理与质量门禁架构",
            "subtitle": "纵向分层布局（TB）与六种语义节点形态全覆盖",
            "direction": "TB",
            "palette": "editorial-slate",
            "groups": [
                {"id": "g_in", "label": "阶段一：数据接入与存储", "color": "primary"},
                {"id": "g_core", "label": "阶段二：核心推理与决策", "color": "secondary"},
                {"id": "g_out", "label": "阶段三：出版成稿", "color": "tertiary"},
            ],
            "nodes": [
                {"id": "n1", "label": "病例入口", "sublabel": "起止端点", "group": "g_in", "shape": "stadium", "role": "input"},
                {"id": "n2", "label": "影像档案库", "sublabel": "DICOM 存储", "group": "g_in", "shape": "cylinder", "role": "storage"},
                {"id": "n3", "label": "特征提取器", "sublabel": "预处理流水线", "group": "g_core", "shape": "rounded", "role": "process"},
                {"id": "n4", "label": "多模态融合核", "sublabel": "关键计算模块", "group": "g_core", "shape": "hexagon", "role": "highlight"},
                {"id": "n5", "label": "置信度门禁", "sublabel": "阈值判定", "group": "g_core", "shape": "diamond", "role": "decision"},
                {"id": "n6", "label": "结构化报告", "sublabel": "双栏 PDF", "group": "g_out", "shape": "document", "role": "output"},
            ],
            "edges": [
                {"from": "n1", "to": "n3", "label": "元数据"},
                {"from": "n2", "to": "n3", "label": "切片序列"},
                {"from": "n3", "to": "n4", "label": "对齐向量"},
                {"from": "n4", "to": "n5", "label": "推理结果"},
                {"from": "n5", "to": "n6", "label": "通过"},
                {"from": "n5", "to": "n3", "label": "复检回流", "style": "dashed"},
            ],
        }
        rendered = arch_diagram.render_system_svg(spec)
        metrics = rendered["layout_metrics"]
        self.assertEqual(rendered["direction"], "TB")
        self.assertEqual(metrics["node_overlaps"], 0)
        self.assertEqual(metrics["group_overlaps"], 0)
        self.assertEqual(metrics["edge_node_hits"], 0)

        for shape in ("rounded", "cylinder", "hexagon", "diamond", "document", "stadium"):
            self.assertIn(f'data-shape="{shape}"', rendered["svg"])
        self.assertIn("临床多模态推理与质量门禁架构", rendered["svg"])
        self.assertIn("结构化报告", rendered["drawio"])

    def test_04_neural_mode_25d_prisms_blocks_skips_and_exports(self) -> None:
        """4. neural 模式端到端导出 2.5D 等轴测张量堆叠图（含 blocks>=2 多叠板、skip 拱桥、底部图例、300 DPI PNG、单页 PDF）。"""
        spec = _sample_neural_spec()
        with tempfile.TemporaryDirectory() as td:
            res = arch_diagram.build_arch_diagram(
                spec,
                Path(td) / "unet_vit",
                formats=("svg", "png", "pdf", "drawio", "tex"),
                scale=3,
                compile_tex=False,
            )
            self.assertTrue(res["ok"])
            self.assertEqual(res["mode"], "neural")
            self.assertEqual(res["layout_metrics"]["layer_count"], len(spec["layers"]))
            self.assertEqual(res["layout_metrics"]["skip_count"], 2)

            svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
            self.assertIn('id="yf-nn-prisms"', svg_text)
            self.assertIn('id="yf-nn-skips"', svg_text)
            self.assertIn('id="yf-nn-legend"', svg_text)
            self.assertIn('data-blocks="4"', svg_text)
            self.assertIn("Skip Concat", svg_text)

            # .drawio 合法 XML
            drawio_root = ET.fromstring(Path(res["outputs"]["drawio"]).read_text(encoding="utf-8"))
            self.assertEqual(drawio_root.tag, "mxfile")

            # 300 DPI PNG + 单页 PDF
            with Image.open(res["outputs"]["png"]) as im:
                dpi = im.info.get("dpi")
                self.assertIsNotNone(dpi)
                self.assertAlmostEqual(float(dpi[0]), 300.0, delta=1.5)
            self.assertEqual(count_pdf_pages(Path(res["outputs"]["pdf"])), 1)

    def test_05_neural_tikz_tex_and_real_tectonic_compile(self) -> None:
        """5. neural 模式原生 TikZ .tex 导出与本地 tectonic 真编译验收（生成单页非空 *_tikz.pdf）。"""
        spec = _sample_neural_spec()
        tectonic_exe = arch_diagram._find_tectonic_binary(REPO)
        with tempfile.TemporaryDirectory() as td:
            res = arch_diagram.build_arch_diagram(
                spec,
                Path(td) / "neural_tikz_demo",
                formats=("svg", "tex"),
                compile_tex=bool(tectonic_exe),
            )
            self.assertTrue(res["ok"])
            tex_path = Path(res["outputs"]["tex"])
            self.assertTrue(tex_path.is_file())
            tex_text = tex_path.read_text(encoding="utf-8")
            self.assertIn("\\documentclass[tikz,border=10pt]{standalone}", tex_text)
            self.assertIn("\\begin{tikzpicture}", tex_text)
            self.assertIn("\\definecolor{", tex_text)
            self.assertIn("Skip Concat", tex_text)

            if tectonic_exe:
                comp = res.get("tex_compile") or {}
                self.assertTrue(comp.get("compiled"), f"Tectonic 编译失败：{comp}")
                tikz_pdf = Path(res["outputs"]["tikz_pdf"])
                self.assertTrue(tikz_pdf.name.endswith("_tikz.pdf"))
                self.assertTrue(tikz_pdf.is_file())
                self.assertGreater(tikz_pdf.stat().st_size, 1500)
                self.assertEqual(count_pdf_pages(tikz_pdf), 1)

    def test_06_zero_tailwind_banned_hexes_across_svg_and_drawio(self) -> None:
        """6. 零 Tailwind 禁止色校验：system 与 neural 产出的 SVG 与 .drawio 均不含任何 Tailwind 禁用色。"""
        sys_res = arch_diagram.render_system_svg(_sample_system_spec_lr())
        nn_res = arch_diagram.render_neural_svg(_sample_neural_spec())

        for label, payload in (("system", sys_res), ("neural", nn_res)):
            svg_hexes = _HEX_RE.findall(payload["svg"])
            drawio_hexes = _HEX_RE.findall(payload["drawio"])
            self.assertGreater(len(svg_hexes), 3, f"{label} SVG 应含有效色值")
            self.assertGreater(len(drawio_hexes), 3, f"{label} drawio 应含有效色值")
            self.assertEqual(
                palette.detect_tailwind_hexes(svg_hexes),
                [],
                f"{label} SVG 命中 Tailwind 禁止色",
            )
            self.assertEqual(
                palette.detect_tailwind_hexes(drawio_hexes),
                [],
                f"{label} drawio 命中 Tailwind 禁止色",
            )

    def test_07_cli_render_and_presets_json(self) -> None:
        """7. CLI render --json 与 presets --json 正常退出 0 且输出结构合法 JSON。"""
        script_path = SCRIPTS / "arch_diagram.py"
        p_pre = subprocess.run(
            [sys.executable, "-X", "utf8", str(script_path), "presets", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(p_pre.returncode, 0, p_pre.stderr)
        presets_data = json.loads(p_pre.stdout)
        self.assertIn("system", presets_data["modes"])
        self.assertIn("neural", presets_data["modes"])
        self.assertIn("academic-paper", presets_data["palettes"])

        with tempfile.TemporaryDirectory() as td:
            spec_file = Path(td) / "spec.json"
            spec_file.write_text(json.dumps(_sample_system_spec_lr(), ensure_ascii=False), encoding="utf-8")
            out_base = Path(td) / "cli_arch"
            p_ren = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(script_path),
                    "render",
                    str(spec_file),
                    "--out",
                    str(out_base),
                    "--formats",
                    "svg,drawio",
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(p_ren.returncode, 0, p_ren.stderr)
            ren_data = json.loads(p_ren.stdout)
            self.assertTrue(ren_data["ok"])
            self.assertEqual(ren_data["layout_metrics"]["node_overlaps"], 0)
            self.assertTrue(Path(ren_data["outputs"]["svg"]).is_file())
            self.assertTrue(Path(ren_data["outputs"]["drawio"]).is_file())

    def test_08_invalid_input_raises_value_error(self) -> None:
        """8. 异常输入保护：空 nodes / 空 layers / 未知 mode 显式抛出 ValueError。"""
        with self.assertRaises(ValueError):
            arch_diagram.render_system_svg({"mode": "system", "nodes": []})
        with self.assertRaises(ValueError):
            arch_diagram.render_neural_svg({"mode": "neural", "layers": []})
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                arch_diagram.build_arch_diagram({"mode": "unknown", "nodes": []}, Path(td) / "bad")


if __name__ == "__main__":
    unittest.main()
