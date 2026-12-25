"""v4.3.0 M2 & M3 综合验收测试：Sugiyama 分层 DAG 自动布局矢量架构图引擎与复合图统计附表联动。"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

try:
    import pymupdf
except ImportError:  # pragma: no cover
    import fitz as pymupdf  # type: ignore[no-redef]

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import diagram_layout  # noqa: E402
import figure_chart  # noqa: E402
import figure_composer  # noqa: E402


class V430DiagramAndComposerTests(unittest.TestCase):
    def test_layered_diagram_lr_groups_and_feedback_zero_overlap(self) -> None:
        """构造 8 节点、3 分组容器、含跨层跳边与反馈回路的深度学习架构图（LR），验证零重叠、分组包裹不越界及高清 PNG/PDF 输出。"""
        spec = {
            "type": "diagram",
            "title": "多模态深度学习架构图（自动分层布局）",
            "layout": "layered",
            "direction": "LR",
            "canvas": [11.0, 6.2],
            "figsize": [10.0, 5.6],
            "groups": [
                {"id": "enc", "label": "特征编码阶段", "nodes": ["img_in", "txt_in", "vit", "bert"]},
                {"id": "fuse", "label": "跨模态融合", "nodes": ["xattn", "gate"]},
                {"id": "head", "label": "推理与反馈", "nodes": ["cls", "loss"]},
            ],
            "nodes": [
                {"id": "img_in", "label": "影像输入", "subtitle": "224×224 RGB", "shape": "pill"},
                {"id": "txt_in", "label": "临床文本", "subtitle": "Token 序列", "shape": "pill"},
                {"id": "vit", "label": "视觉编码器", "subtitle": "ViT-B/16"},
                {"id": "bert", "label": "文本编码器", "subtitle": "BioBERT"},
                {"id": "xattn", "label": "交叉注意力", "subtitle": "Multi-Head", "accent": True},
                {"id": "gate", "label": "自适应门控", "subtitle": "残差融合", "shape": "diamond"},
                {"id": "cls", "label": "分类决策头", "subtitle": "Softmax"},
                {"id": "loss", "label": "联合损失", "subtitle": "CE + Contrastive", "shape": "rect"},
            ],
            "edges": [
                {"from": "img_in", "to": "vit", "label": "Patch"},
                {"from": "txt_in", "to": "bert", "label": "Embed"},
                {"from": "vit", "to": "xattn", "label": "Q/K"},
                {"from": "bert", "to": "xattn", "label": "V"},
                {"from": "vit", "to": "gate", "label": "跨层残差"},
                {"from": "xattn", "to": "gate", "label": "融合特征"},
                {"from": "gate", "to": "cls", "label": "Logits"},
                {"from": "cls", "to": "loss", "label": "预测分布"},
                {"from": "loss", "to": "vit", "label": "梯度回传", "feedback": True, "style": "dashed"},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(
                spec,
                Path(td) / "dl_arch_lr",
                formats=("png", "pdf"),
                dpi=220,
            )
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 15_000)
            self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 5_000)

            layouts = res.get("diagram_layouts") or []
            self.assertEqual(len(layouts), 1)
            meta = layouts[0]
            self.assertEqual(meta["node_overlap_count"], 0)
            self.assertEqual(meta["edge_node_collisions"], 0)
            self.assertEqual(meta["label_node_collisions"], 0)
            self.assertIsNotNone(meta["group_min_gap"])
            self.assertGreaterEqual(meta["group_min_gap"], 0.35)
            self.assertEqual(meta["direction"], "LR")
            self.assertEqual(len(meta["positions"]), 8)
            self.assertEqual(len(meta["groups"]), 3)

            w_c, h_c = meta["canvas"]
            pos = meta["positions"]
            for grp in meta["groups"]:
                gx0, gy0 = grp["x"], grp["y"]
                gx1, gy1 = gx0 + grp["w"], gy0 + grp["h"]
                self.assertGreaterEqual(gx0, 0.0)
                self.assertGreaterEqual(gy0, 0.0)
                self.assertLessEqual(gx1, w_c + 1e-6)
                self.assertLessEqual(gy1, h_c + 1e-6)
                for nid in grp["nodes"]:
                    p = pos[nid]
                    self.assertGreaterEqual(p["x"], gx0)
                    self.assertGreaterEqual(p["y"], gy0)
                    self.assertLessEqual(p["x"] + p["w"], gx1 + 1e-6)
                    self.assertLessEqual(p["y"] + p["h"], gy1 + 1e-6)

    def test_layered_diagram_complex_8node_3group_zero_collision_audit(self) -> None:
        """针对视觉复审等价的 8 节点 3 分组复杂架构图（含跨层跳边 ast->build 与同列顶部反馈 audit->layout），硬断言零穿模与分组盒净空。"""
        spec = {
            "type": "diagram",
            "title": "三端出版系统架构与视觉门禁闭环",
            "layout": "layered",
            "direction": "LR",
            "canvas": [12.0, 6.4],
            "figsize": [11.0, 5.8],
            "groups": [
                {"id": "parse", "label": "1. 解析与样式构建", "nodes": ["src", "style", "ast"]},
                {"id": "plan", "label": "2. 版式与图件规划", "nodes": ["layout", "fig", "stats"]},
                {"id": "pub", "label": "3. 编译与视觉门禁", "nodes": ["build", "audit"]},
            ],
            "nodes": [
                {"id": "src", "label": "Markdown 源稿", "subtitle": "结构化正文", "shape": "pill"},
                {"id": "style", "label": "品牌令牌", "subtitle": "Palette / Type", "shape": "pill"},
                {"id": "ast", "label": "文档 AST", "subtitle": "语义节点树"},
                {"id": "layout", "label": "版式规划引擎", "subtitle": "分栏与留白"},
                {"id": "fig", "label": "矢量图件引擎", "subtitle": "SVG / PDF"},
                {"id": "stats", "label": "统计附表引擎", "subtitle": "三线表"},
                {"id": "build", "label": "三端出版编译器", "subtitle": "HTML / DOCX / PDF", "accent": True},
                {"id": "audit", "label": "形式审查与视觉门禁", "subtitle": "像素级验收", "shape": "rect"},
            ],
            "edges": [
                {"from": "src", "to": "ast", "label": "解析"},
                {"from": "style", "to": "ast", "label": "样式树"},
                {"from": "ast", "to": "layout", "label": "章节流"},
                {"from": "ast", "to": "fig", "label": "图表规格"},
                {"from": "ast", "to": "stats", "label": "p 值 / CI"},
                {"from": "ast", "to": "build", "label": "跨层直通", "style": "dashed"},
                {"from": "layout", "to": "build", "label": "版式树"},
                {"from": "fig", "to": "build", "label": "矢量图件"},
                {"from": "stats", "to": "build", "label": "统计表"},
                {"from": "build", "to": "audit", "label": "出版成稿"},
                {"from": "audit", "to": "layout", "label": "视觉门禁回流", "feedback": True, "style": "dashed"},
            ],
        }

        layout_direct = diagram_layout.compute_layered_layout(
            spec["nodes"],
            spec["edges"],
            direction="LR",
            groups=spec["groups"],
            canvas=(12.0, 6.4),
        )
        self.assertEqual(layout_direct["node_overlap_count"], 0)
        self.assertEqual(layout_direct["edge_node_collisions"], 0)
        self.assertEqual(layout_direct["label_node_collisions"], 0)
        self.assertIsNotNone(layout_direct["group_min_gap"])
        self.assertGreaterEqual(layout_direct["group_min_gap"], 0.35)

        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(
                spec,
                Path(td) / "publish_arch_audit",
                formats=("png", "pdf"),
                dpi=220,
            )
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 15_000)
            layouts = res.get("diagram_layouts") or []
            self.assertEqual(len(layouts), 1)
            meta = layouts[0]
            self.assertEqual(meta["node_overlap_count"], 0)
            self.assertEqual(meta["edge_node_collisions"], 0)
            self.assertEqual(meta["label_node_collisions"], 0)
            self.assertIsNotNone(meta["group_min_gap"])
            self.assertGreaterEqual(meta["group_min_gap"], 0.35)

    def test_layered_diagram_tb_auto_layout_without_coords(self) -> None:
        """构造 6 节点上下流向（TB）无显式 x/y 坐标的实验流程图，验证自动触发分层布局、零重叠与 SVG/PNG 输出。"""
        spec = {
            "type": "diagram",
            "title": "临床试验样本筛选流程图",
            "direction": "TB",
            "nodes": [
                {"id": "recruit", "label": "初始入组筛选", "subtitle": "n = 320", "accent": True},
                {"id": "qc", "label": "质控与剔除", "subtitle": "排除 24 例"},
                {"id": "arm_a", "label": "干预组 A", "subtitle": "n = 148"},
                {"id": "arm_b", "label": "对照组 B", "subtitle": "n = 148"},
                {"id": "followup", "label": "12 周随访评估"},
                {"id": "analysis", "label": "终点统计分析", "shape": "pill"},
            ],
            "edges": [
                {"from": "recruit", "to": "qc"},
                {"from": "qc", "to": "arm_a", "label": "随机 1:1"},
                {"from": "qc", "to": "arm_b", "label": "随机 1:1"},
                {"from": "arm_a", "to": "followup"},
                {"from": "arm_b", "to": "followup"},
                {"from": "followup", "to": "analysis", "label": "ITT 分析"},
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            res = figure_chart.render_figure(
                spec,
                Path(td) / "clinical_tb",
                formats=("png", "svg"),
                dpi=200,
            )
            self.assertTrue(res["ok"])
            self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 10_000)
            svg_text = Path(res["outputs"]["svg"]).read_text(encoding="utf-8")
            self.assertIn("<svg", svg_text)

            layouts = res.get("diagram_layouts") or []
            self.assertEqual(len(layouts), 1)
            self.assertEqual(layouts[0]["node_overlap_count"], 0)
            self.assertEqual(layouts[0]["direction"], "TB")
            pos = layouts[0]["positions"]
            # 验证 TB 流向：上游 recruit 位于下游 analysis 之上
            self.assertGreater(pos["recruit"]["cy"], pos["analysis"]["cy"])

    def test_legacy_explicit_coords_diagram_unchanged(self) -> None:
        """验证带显式归一化 [0,1] 与绝对 (0..10, 0..6) 坐标的旧版 diagram 保持原逻辑零回归。"""
        spec_norm = {
            "type": "diagram",
            "title": "旧版归一化坐标图",
            "nodes": [
                {"id": "a", "label": "输入", "x": 0.08, "y": 0.40, "w": 0.22, "h": 0.20},
                {"id": "b", "label": "输出", "x": 0.65, "y": 0.40, "w": 0.22, "h": 0.20},
            ],
            "edges": [{"from": "a", "to": "b", "label": "处理"}],
        }
        spec_abs = {
            "type": "diagram",
            "title": "旧版绝对坐标图",
            "nodes": [
                {"id": "n1", "label": "阶段一", "x": 1.0, "y": 2.4, "w": 2.2, "h": 1.2},
                {"id": "n2", "label": "阶段二", "x": 6.2, "y": 2.4, "w": 2.2, "h": 1.2},
            ],
            "edges": [{"from": "n1", "to": "n2", "label": "传递"}],
        }
        with tempfile.TemporaryDirectory() as td:
            r_norm = figure_chart.render_figure(spec_norm, Path(td) / "legacy_norm", formats=("png",), dpi=150)
            self.assertTrue(r_norm["ok"])
            self.assertEqual(r_norm["diagram_layouts"], [])
            nodes_norm = r_norm["diagram_nodes"][0]
            self.assertAlmostEqual(nodes_norm["a"]["x"], 0.8, places=4)
            self.assertAlmostEqual(nodes_norm["b"]["x"], 6.5, places=4)

            r_abs = figure_chart.render_figure(spec_abs, Path(td) / "legacy_abs", formats=("png",), dpi=150)
            self.assertTrue(r_abs["ok"])
            self.assertEqual(r_abs["diagram_layouts"], [])
            nodes_abs = r_abs["diagram_nodes"][0]
            self.assertAlmostEqual(nodes_abs["n1"]["x"], 1.0, places=4)
            self.assertAlmostEqual(nodes_abs["n2"]["x"], 6.2, places=4)

    def test_composer_inline_advanced_panels_and_stats_tables(self) -> None:
        """在 nature-double (183mm) 2x2 复合图中内联分层架构图 + ROC + 4 类混淆矩阵 + 配对斜率图，同步导出 MD 与 LaTeX 统计附表。"""
        rng = np.random.default_rng(2026)
        y_true = np.r_[np.zeros(50, dtype=int), np.ones(50, dtype=int)].tolist()
        s_prop = np.r_[rng.normal(0.26, 0.17, 50), rng.normal(0.78, 0.17, 50)].tolist()
        s_base = np.r_[rng.normal(0.41, 0.21, 50), rng.normal(0.62, 0.21, 50)].tolist()

        spec = {
            "journal": "nature-double",
            "dpi": 300,
            "rows": 2,
            "cols": 2,
            "suptitle": "深度学习诊断系统综合验证",
            "panels": [
                {
                    "label": "a",
                    "title": "自动分层架构图",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "type": "diagram",
                        "layout": "layered",
                        "direction": "LR",
                        "nodes": [
                            {"id": "raw", "label": "原始信号"},
                            {"id": "fe", "label": "特征提取"},
                            {"id": "clf", "label": "分类输出", "accent": True},
                        ],
                        "edges": [
                            {"from": "raw", "to": "fe"},
                            {"from": "fe", "to": "clf"},
                            {"from": "clf", "to": "fe", "feedback": True},
                        ],
                    },
                },
                {
                    "label": "b",
                    "title": "多模型 ROC 对比",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "type": "roc",
                        "n_bootstrap": 80,
                        "series": [
                            {"label": "Proposed", "y_true": y_true, "y_score": s_prop},
                            {"label": "Baseline", "y_true": y_true, "y_score": s_base},
                        ],
                    },
                },
                {
                    "label": "c",
                    "title": "4 类混淆矩阵",
                    "row": 1,
                    "col": 0,
                    "chart_spec": {
                        "type": "confusion_matrix",
                        "labels": ["Normal", "Mild", "Mod", "Severe"],
                        "matrix": [
                            [45, 3, 2, 0],
                            [3, 41, 4, 2],
                            [1, 3, 42, 4],
                            [0, 1, 3, 46],
                        ],
                    },
                },
                {
                    "label": "d",
                    "title": "治疗前后配对评分",
                    "row": 1,
                    "col": 1,
                    "chart_spec": {
                        "type": "paired",
                        "style": "slope",
                        "before": [40.2, 43.1, 38.5, 45.0, 41.8, 39.6, 44.3, 42.0],
                        "after": [48.1, 50.4, 46.0, 52.3, 49.2, 47.5, 51.8, 49.6],
                        "group_names": ["Baseline", "Week 12"],
                    },
                },
            ],
        }

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            md_out = root / "tables" / "stats_summary.md"
            tex_out = root / "tables" / "stats_summary.tex"
            res = figure_composer.compose_figure(
                spec,
                root / "composite_v430",
                formats=("png", "pdf"),
                stats_table_md=md_out,
                stats_table_tex=tex_out,
            )
            self.assertTrue(res["ok"])
            self.assertAlmostEqual(res["width_mm"], 183.0, places=2)
            self.assertEqual(res["dpi"], 300)

            # 精确验证 183mm @ 300 DPI 物理与像素宽度
            expected_px_w = round(183.0 / 25.4 * 300)
            with Image.open(res["outputs"]["png"]) as im:
                self.assertLessEqual(abs(im.size[0] - expected_px_w), 2)
            doc = pymupdf.open(res["outputs"]["pdf"])
            try:
                pdf_w_mm = doc[0].rect.width * 25.4 / 72.0
            finally:
                doc.close()
            self.assertLess(abs(pdf_w_mm - 183.0), 0.5)

            # 校验统计汇总行数与 MD/LaTeX 三线表
            self.assertGreaterEqual(len(res["stats_summary"]), 4)
            self.assertEqual(res["stats_tables"]["md"], str(md_out))
            self.assertEqual(res["stats_tables"]["tex"], str(tex_out))
            md_text = md_out.read_text(encoding="utf-8")
            tex_text = tex_out.read_text(encoding="utf-8")
            self.assertIn("Proposed (ROC-AUC)", md_text)
            self.assertIn("Baseline (ROC-AUC)", md_text)
            self.assertIn("Macro-F1", md_text)
            self.assertIn(r"\begin{table}", tex_text)
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\midrule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertIn(r"\end{table}", tex_text)

    def test_composer_cli_stats_table_flags(self) -> None:
        """通过子进程 CLI 调用 figure_composer.py --stats-table-md 与 --stats-table-tex，验证退出码 0 与返回 JSON。"""
        spec = {
            "journal": "nature-single",
            "dpi": 200,
            "cols": 1,
            "panels": [
                {
                    "label": "a",
                    "title": "配对对比",
                    "chart_spec": {
                        "type": "paired",
                        "style": "slope",
                        "before": [10.0, 11.2, 9.8, 10.5, 11.0, 10.3],
                        "after": [13.5, 14.8, 13.1, 14.0, 14.4, 13.7],
                        "group_names": ["Pre", "Post"],
                    },
                },
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            spec_path = root / "spec.json"
            out_base = root / "cli_out"
            md_path = root / "cli_stats.md"
            tex_path = root / "cli_stats.tex"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")

            proc = subprocess.run(
                [
                    sys.executable,
                    "-X",
                    "utf8",
                    str(SCRIPTS / "figure_composer.py"),
                    str(spec_path),
                    "--out",
                    str(out_base),
                    "--formats",
                    "png",
                    "--stats-table-md",
                    str(md_path),
                    "--stats-table-tex",
                    str(tex_path),
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=f"stderr:\n{proc.stderr}")
            payload = json.loads(proc.stdout)
            self.assertTrue(payload["ok"])
            self.assertGreaterEqual(len(payload["stats_summary"]), 1)
            self.assertTrue(md_path.is_file() and md_path.stat().st_size > 40)
            self.assertTrue(tex_path.is_file() and tex_path.stat().st_size > 80)

    def test_export_stats_summary_table_covers_forest_and_volcano(self) -> None:
        """验证 forest 与 volcano 面板统计摘要可正确转换为规范 Markdown 与 LaTeX 三线表，并转义 %、_ 等特殊字符。"""
        panel_results = [
            {
                "label": "a",
                "stats_results": [
                    {
                        "measure": "OR",
                        "log_scale": True,
                        "null_value": 1.0,
                        "n_items": 8,
                        "summary": {
                            "label": "Overall_95%_Model",
                            "estimate": 1.44,
                            "ci_low": 1.28,
                            "ci_high": 1.62,
                            "p_value": 0.00004,
                        },
                    }
                ],
            },
            {
                "label": "b",
                "stats_results": [
                    {
                        "total": 200,
                        "up_count": 14,
                        "down_count": 11,
                        "ns_count": 175,
                        "fc_thresh": 1.0,
                        "p_thresh": 0.05,
                    }
                ],
            },
        ]
        with tempfile.TemporaryDirectory() as td:
            md_path = Path(td) / "fv.md"
            tex_path = Path(td) / "fv.tex"
            out = figure_composer.export_stats_summary_table(
                panel_results,
                out_md=md_path,
                out_tex=tex_path,
                caption="Forest_50% & Volcano 汇总",
            )
            self.assertEqual(len(out["rows"]), 2)
            md_text = out["markdown"]
            tex_text = out["latex"]

            self.assertIn("Overall_95%_Model (k=8)", md_text)
            self.assertIn("OR = 1.44 (1.28–1.62)", md_text)
            self.assertIn("上调 14, 下调 11, 不显著 175", md_text)

            # 校验 LaTeX 特殊字符正确转义（%、_、&）
            self.assertIn(r"Overall\_95\%\_Model", tex_text)
            self.assertIn(r"Forest\_50\% \& Volcano", tex_text)
            self.assertIn(r"\toprule", tex_text)
            self.assertIn(r"\bottomrule", tex_text)
            self.assertTrue(md_path.is_file())
            self.assertTrue(tex_path.is_file())


if __name__ == "__main__":
    unittest.main()
