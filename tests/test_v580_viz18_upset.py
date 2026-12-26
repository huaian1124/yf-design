"""yf-design v5.8.0 M2 验收测试：18 类顶刊商业 SVG 图谱（新增 4 类）+ Nature Methods 级 UpSet 多集合交集矩阵图。"""
from __future__ import annotations

from pathlib import Path
import re
import sys
import tempfile
import unittest

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import figure_chart  # noqa: E402
import figure_clinical_omics  # noqa: E402
import figure_composer  # noqa: E402
import palette  # noqa: E402
import viz_editorial  # noqa: E402


def _sample_sparkline_table_spec() -> dict:
    return {
        "type": "sparkline_table",
        "title": "全球云厂商 Q4 高管评分卡",
        "subtitle": "核心云收入、近 6 季增长曲线、同比增量与经营利润率全景对比",
        "source": "公开财报与行业监测",
        "columns": [
            {"key": "vendor", "label": "厂商", "type": "text", "width_weight": 1.6},
            {"key": "rev", "label": "季度营收", "type": "number", "unit": "亿$", "decimals": 1},
            {"key": "trend", "label": "近 6 季走势", "type": "sparkline", "unit": "亿$", "decimals": 1},
            {"key": "share", "label": "市场份额", "type": "bar", "unit": "%", "decimals": 1},
            {"key": "yoy", "label": "同比变动", "type": "delta", "unit": "pp", "decimals": 1},
            {"key": "margin", "label": "利润率", "type": "heatmap", "unit": "%", "decimals": 1},
        ],
        "rows": [
            {
                "vendor": "CloudAlpha",
                "rev": 288.4,
                "trend": [210.2, 224.8, 241.0, 255.6, 272.1, 288.4],
                "share": 31.4,
                "yoy": 4.8,
                "margin": 36.2,
                "highlight": True,
            },
            {
                "vendor": "AzurePeak",
                "rev": 241.5,
                "trend": [182.0, 194.5, 206.1, 219.4, 230.2, 241.5],
                "share": 25.1,
                "yoy": 3.2,
                "margin": 31.8,
            },
            {
                "vendor": "GigaCloud",
                "rev": 122.7,
                "trend": [84.5, 91.2, 98.4, 106.5, 114.3, 122.7],
                "share": 13.8,
                "yoy": 6.4,
                "margin": 19.5,
            },
            {
                "vendor": "LegacyHost",
                "rev": 64.2,
                "trend": [72.0, 70.4, 68.9, 67.1, 65.8, 64.2],
                "share": 6.9,
                "yoy": -2.7,
                "margin": 14.1,
            },
        ],
    }


def _sample_china_hex_spec() -> dict:
    return {
        "type": "hex_tile_map",
        "map": "china",
        "title": "中国 34 个省级行政区数字经济活跃度指数",
        "subtitle": "等面积六边形瓦片消除地域面积失真，珠三角与长三角稳居第一梯队",
        "source": "数字经济研究院年度指数",
        "unit": "",
        "data": {
            "北京市": 95.4,
            "上海市": 94.8,
            "广东省": 96.2,
            "浙": 92.6,
            "苏": 91.5,
            "福建": 84.3,
            "山东省": 85.1,
            "天津市": 81.2,
            "重庆市": 82.6,
            "四川省": 83.4,
            "湖北": 80.8,
            "湖南": 78.9,
            "安徽": 79.4,
            "河南": 76.2,
            "河北": 74.8,
            "陕西省": 77.5,
            "辽宁": 72.1,
            "吉林": 67.4,
            "黑龙江省": 66.8,
            "江西": 73.5,
            "广西壮族自治区": 70.2,
            "云南": 69.8,
            "贵州": 71.6,
            "山西": 68.5,
            "内蒙古自治区": 69.1,
            "新疆维吾尔自治区": 65.4,
            "甘肃": 62.3,
            "宁夏回族自治区": 64.7,
            "青海": 60.8,
            "西藏自治区": 58.9,
            "海南": 75.2,
            "香港特别行政区": 93.1,
            "澳门特别行政区": 86.5,
            "台湾省": 90.4,
        },
    }


def _sample_nested_treemap_spec() -> dict:
    return {
        "type": "treemap",
        "title": "年度研发预算结构（Squarified 矩形树图）",
        "subtitle": "大模型与算力基础设施占总预算 58%，端侧智能增速最快",
        "source": "财务与战略规划部",
        "unit": "亿元",
        "show_percent": True,
        "groups": [
            {
                "name": "基础模型与算力",
                "items": [
                    {"name": "预训练集群", "value": 42.0, "highlight": True},
                    {"name": "推理优化", "value": 18.5},
                    {"name": "数据工程", "value": 12.0},
                ],
            },
            {
                "name": "行业应用生态",
                "items": [
                    {"name": "企业协作套件", "value": 24.0},
                    {"name": "金融风控引擎", "value": 14.5},
                    {"name": "医疗影像辅助", "value": 9.0},
                ],
            },
            {
                "name": "端侧与安全",
                "items": [
                    {"name": "端侧芯片适配", "value": 11.0},
                    {"name": "红队安全评测", "value": 6.5},
                ],
            },
        ],
    }


def _sample_ridgeline_spec() -> dict:
    rng = np.random.default_rng(2026)
    return {
        "type": "ridgeline",
        "title": "各季度 API 端到端响应延迟分布演进",
        "subtitle": "架构升级后 P50 与均值持续左移，尾部长尾显著收敛",
        "source": "可观测性平台采样（n=120/季）",
        "unit": "ms",
        "x_label": "端到端延迟 (ms)",
        "overlap": 0.45,
        "show_mean": True,
        "groups": [
            {"name": "2025 Q1", "values": rng.normal(148.0, 22.0, size=120).tolist()},
            {"name": "2025 Q2", "values": rng.normal(126.0, 19.0, size=120).tolist()},
            {"name": "2025 Q3", "values": rng.normal(104.0, 15.0, size=120).tolist()},
            {"name": "2025 Q4", "values": rng.normal(86.0, 12.0, size=120).tolist(), "highlight": True},
        ],
    }


class V580Viz18UpsetTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. 验证 EDITORIAL_CHART_TYPES 扩充至 18 类且 list_catalog() 完整返回
    def test_editorial_catalog_has_18_chart_types(self) -> None:
        self.assertEqual(len(viz_editorial.EDITORIAL_CHART_TYPES), 18)
        cat = viz_editorial.list_catalog()
        ids = [item["id"] for item in cat["chart_types"]]
        self.assertEqual(len(ids), 18)
        self.assertEqual(tuple(ids), viz_editorial.EDITORIAL_CHART_TYPES)
        for new_type in ("sparkline_table", "hex_tile_map", "treemap", "ridgeline"):
            self.assertIn(new_type, ids)
        self.assertIn("upset", figure_clinical_omics.CLINICAL_OMICS_PANEL_TYPES)

    # 2. sparkline_table：FT 与 McKinsey 风格全列型 + PNG/PDF 导出
    def test_sparkline_table_ft_and_mckinsey_full_columns_and_exports(self) -> None:
        spec = _sample_sparkline_table_spec()
        res_ft = viz_editorial.render_editorial_chart(
            spec,
            self.root / "ft_spark_table",
            style="ft",
            formats=("svg", "png", "pdf"),
            scale=2,
        )
        self.assertTrue(res_ft["ok"])
        self.assertGreater(Path(res_ft["outputs"]["png"]).stat().st_size, 5000)
        self.assertGreater(Path(res_ft["outputs"]["pdf"]).stat().st_size, 2000)
        svg_ft = Path(res_ft["outputs"]["svg"]).read_text(encoding="utf-8")
        # 4 行 × 6 列 = 24 个单元格
        self.assertEqual(svg_ft.count('class="ed-mark spark-cell"'), 24)
        self.assertEqual(svg_ft.count('class="spark-line"'), 4)
        self.assertEqual(svg_ft.count('class="spark-bar"'), 4)
        self.assertEqual(svg_ft.count('class="spark-delta"'), 4)
        self.assertEqual(svg_ft.count('class="spark-heat"'), 4)
        self.assertIn("CloudAlpha", svg_ft)

        res_mck = viz_editorial.render_editorial_svg(spec, style="mckinsey")
        self.assertIn("#0B3954", res_mck["svg"])
        self.assertEqual(res_mck["svg"].count('class="spark-line"'), 4)

    # 3. hex_tile_map：中国 34 省全称/简称自动映射 + 34 块瓦片零漏省 + 拓扑坐标零重叠
    def test_hex_tile_map_china_34_provinces_zero_missing(self) -> None:
        coords = [(c, r) for _, _, _, c, r in viz_editorial._CHINA_HEX_TILES]
        self.assertEqual(len(viz_editorial._CHINA_HEX_TILES), 34)
        self.assertEqual(len(set(coords)), 34, "中国 34 省六边形坐标存在重叠")

        res = viz_editorial.render_editorial_svg(_sample_china_hex_spec(), style="ft")
        svg = res["svg"]
        self.assertEqual(svg.count('class="ed-mark hex-tile"'), 34)
        # 全部 34 省均有数据，不应出现「暂无数据」
        self.assertNotIn("暂无数据", svg)
        for abbr in ("京", "沪", "粤", "蒙", "新", "藏", "港", "澳", "台", "黑", "琼"):
            self.assertIn(f">{abbr}<", svg)
        self.assertIn('class="hex-legend-seg"', svg)

    # 4. hex_tile_map：全球 24 经济体 world 模式（发散色阶）与自定义 custom 模式
    def test_hex_tile_map_world_and_custom_modes(self) -> None:
        world_coords = [(c, r) for _, _, _, c, r in viz_editorial._WORLD_HEX_TILES]
        self.assertEqual(len(viz_editorial._WORLD_HEX_TILES), 24)
        self.assertEqual(len(set(world_coords)), 24, "全球 24 经济体六边形坐标存在重叠")

        world_spec = {
            "type": "hex_tile_map",
            "map": "world",
            "color_mode": "diverging",
            "title": "主要经济体制造业 PMI 环比变动",
            "unit": "pt",
            "data": [
                {"region": "US", "value": 1.4},
                {"region": "CN", "value": 2.1},
                {"region": "DE", "value": -1.8},
                {"region": "JP", "value": 0.6},
                {"region": "UK", "value": -0.9},
                {"region": "IN", "value": 2.8},
            ],
        }
        res_w = viz_editorial.render_editorial_svg(world_spec, style="economist")
        self.assertEqual(res_w["svg"].count('class="ed-mark hex-tile"'), 24)
        self.assertIn("暂无数据", res_w["svg"])

        custom_spec = {
            "type": "hex_tile_map",
            "map": "custom",
            "title": "自定义六边形蜂窝指标",
            "tiles": [
                {"id": "A", "label": "华东", "col": 0, "row": 0, "value": 88.0},
                {"id": "B", "label": "华南", "col": 1, "row": 0, "value": 74.5},
                {"id": "C", "label": "华北", "col": 0, "row": 1, "value": 62.0},
            ],
        }
        res_c = viz_editorial.render_editorial_svg(custom_spec, style="mckinsey")
        self.assertEqual(res_c["svg"].count('class="ed-mark hex-tile"'), 3)

    # 5. treemap：嵌套分组 + Squarified 黄金纵横比布局
    def test_treemap_nested_groups_squarified_layout(self) -> None:
        res = viz_editorial.render_editorial_svg(_sample_nested_treemap_spec(), style="mckinsey")
        svg = res["svg"]
        self.assertEqual(svg.count('class="treemap-group"'), 3)
        self.assertEqual(svg.count('class="ed-mark treemap-tile"'), 8)
        self.assertIn("基础模型与算力", svg)
        self.assertIn("预训练集群", svg)
        # 检查所有块宽高为正且最大纵横比合理（Squarified 杜绝极端细长条）
        dims = re.findall(
            r'class="ed-mark treemap-tile"[^>]*?\swidth="([0-9.]+)"\s+height="([0-9.]+)"',
            svg,
        )
        self.assertEqual(len(dims), 8)
        for w_s, h_s in dims:
            w, h = float(w_s), float(h_s)
            self.assertGreater(w, 10.0)
            self.assertGreater(h, 10.0)
            self.assertLess(max(w / h, h / w), 6.0)

    # 6. treemap：扁平模式 + 极小块自动隐藏内部文字与底部脚注防溢出保护
    def test_treemap_flat_and_small_tile_overflow_protection(self) -> None:
        flat_spec = {
            "type": "treemap",
            "title": "长尾品类成交占比",
            "unit": "万",
            "items": [
                {"name": "核心旗舰", "value": 520, "group": "主营", "highlight": True},
                {"name": "标准系列", "value": 310, "group": "主营"},
                {"name": "增值配件", "value": 140, "group": "生态"},
                {"name": "极微长尾A", "value": 2.5, "group": "长尾"},
                {"name": "极微长尾B", "value": 1.8, "group": "长尾"},
            ],
        }
        res = viz_editorial.render_editorial_svg(flat_spec, style="ft")
        svg = res["svg"]
        self.assertEqual(svg.count('class="ed-mark treemap-tile"'), 5)
        self.assertIn('class="treemap-footnote"', svg)
        self.assertIn("小面积项：", svg)

    # 7. ridgeline：原始样本 NumPy KDE + 均值竖标 + 深色模式 obsidian-brass 对比度 >= 7.0
    def test_ridgeline_raw_kde_mean_markers_and_obsidian_dark_contrast(self) -> None:
        res = viz_editorial.render_editorial_svg(
            _sample_ridgeline_spec(),
            style="editorial",
            palette_name="obsidian-brass",
            theme_mode="dark",
        )
        svg = res["svg"]
        self.assertEqual(svg.count('class="ed-mark ridge-path"'), 4)
        self.assertEqual(svg.count('class="ridge-mean-line"'), 4)
        self.assertEqual(svg.count('class="ridge-mean-pill"'), 4)
        self.assertIn("端到端延迟 (ms)", svg)
        self.assertEqual(res["meta"]["theme_mode"], "dark")
        self.assertGreaterEqual(res["meta"]["contrast_ratio"], 7.0)

    # 8. ridgeline：预计算 x/y 曲线支持（Economist 风格）
    def test_ridgeline_precomputed_xy_economist(self) -> None:
        xs = np.linspace(0.0, 10.0, 40).tolist()
        spec = {
            "type": "ridgeline",
            "title": "预计算密度分布对比",
            "groups": [
                {"name": "对照组", "x": xs, "y": [float(np.exp(-0.5 * ((v - 3.5) / 1.1) ** 2)) for v in xs]},
                {"name": "实验组", "x": xs, "y": [float(np.exp(-0.5 * ((v - 6.5) / 1.0) ** 2)) for v in xs], "highlight": True},
            ],
        }
        res = viz_editorial.render_editorial_svg(spec, style="economist")
        self.assertEqual(res["svg"].count('class="ed-mark ridge-path"'), 2)
        self.assertIn("#E3120B", res["svg"])

    # 9. upset：显式汇总模式 + figure_chart.render_figure 导出 PNG / SVG / PDF
    def test_upset_explicit_summary_and_figure_chart_exports(self) -> None:
        spec = {
            "type": "upset",
            "title": "Multi-Omics Peak Overlap (Explicit Summary)",
            "figsize": [6.8, 4.8],
            "sets": [
                {"name": "ATAC-seq", "size": 320},
                {"name": "RNA-seq", "size": 280},
                {"name": "ChIP-seq", "size": 195},
                {"name": "Proteomics", "size": 140},
            ],
            "intersections": [
                {"sets": ["ATAC-seq", "RNA-seq"], "size": 85, "highlight": True},
                {"sets": ["ATAC-seq"], "size": 110},
                {"sets": ["RNA-seq"], "size": 92},
                {"sets": ["ATAC-seq", "RNA-seq", "ChIP-seq"], "size": 48, "highlight": True},
                {"sets": ["ChIP-seq", "Proteomics"], "size": 36},
                {"sets": ["ATAC-seq", "RNA-seq", "ChIP-seq", "Proteomics"], "size": 24},
            ],
        }
        out_base = self.root / "upset_explicit"
        res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=150)
        self.assertTrue(res["ok"])
        self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)
        self.assertGreater(Path(res["outputs"]["svg"]).stat().st_size, 2000)
        self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 2000)
        st = res["stats_results"][0]
        self.assertEqual(st["n_sets"], 4)
        self.assertEqual(st["n_intersections"], 6)
        self.assertEqual(st["max_intersection"], 110)
        self.assertEqual(st["total_elements"], 85 + 110 + 92 + 48 + 36 + 24)

    # 10. upset：原始 memberships 模式自动精确计算互斥交集
    def test_upset_memberships_exact_mutually_exclusive_stats(self) -> None:
        # 精确构造互斥区域：
        # 仅 A: 4 个 (A1..A4)
        # 仅 B: 3 个 (B1..B3)
        # 仅 A∩B: 5 个 (AB1..AB5)
        # 仅 A∩B∩C: 2 个 (ABC1..ABC2)
        # 仅 C: 1 个 (C1)
        # 总计 15 个唯一元素，5 个互斥交集，最大交集基数 = 5
        only_a = [f"A{i}" for i in range(4)]
        only_b = [f"B{i}" for i in range(3)]
        ab = [f"AB{i}" for i in range(5)]
        abc = [f"ABC{i}" for i in range(2)]
        only_c = ["C0"]
        spec = {
            "type": "upset",
            "title": "Gene Signature Overlap (Memberships)",
            "figsize": [6.5, 4.6],
            "memberships": {
                "ATAC-seq": only_a + ab + abc + ["A0"],  # 含重复元素测试去重
                "RNA-seq": only_b + ab + abc,
                "ChIP-seq": only_c + abc,
            },
            "highlight_sets": [["ATAC-seq", "RNA-seq"]],
        }
        out_base = self.root / "upset_memberships"
        res = figure_chart.render_figure(spec, out_base, formats=("png", "svg", "pdf"), dpi=150)
        self.assertTrue(res["ok"])
        st = res["stats_results"][0]
        self.assertEqual(st["n_sets"], 3)
        self.assertEqual(st["n_intersections"], 5)
        self.assertEqual(st["max_intersection"], 5)
        self.assertEqual(st["total_elements"], 15)

    # 11. upset 内嵌 figure_composer.compose_figure 多子图复合图验收
    def test_upset_inside_figure_composer_multipanel(self) -> None:
        rng = np.random.default_rng(11)
        ref = rng.uniform(40.0, 120.0, size=36)
        meas = ref + rng.normal(0.3, 1.5, size=36)
        comp_spec = {
            "journal": "nature-double",
            "dpi": 150,
            "rows": 1,
            "cols": 2,
            "gap_mm": 7.0,
            "panels": [
                {
                    "label": "a",
                    "row": 0,
                    "col": 0,
                    "chart_spec": {
                        "panels": [{
                            "type": "upset",
                            "title": "Multi-Omics Intersection",
                            "memberships": {
                                "ATAC-seq": [f"G{i}" for i in range(1, 25)],
                                "RNA-seq": [f"G{i}" for i in range(10, 38)],
                                "H3K27ac": [f"G{i}" for i in range(15, 32)],
                            },
                        }],
                    },
                },
                {
                    "label": "b",
                    "row": 0,
                    "col": 1,
                    "chart_spec": {
                        "panels": [{
                            "type": "bland_altman",
                            "title": "Assay Concordance",
                            "method_a": meas.tolist(),
                            "method_b": ref.tolist(),
                            "method_names": ["New Assay", "Gold Std"],
                        }],
                    },
                },
            ],
        }
        out_base = self.root / "composite_upset"
        res = figure_composer.compose_figure(comp_spec, out_base, formats=("png", "pdf"))
        self.assertTrue(res["ok"], res)
        self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 8000)
        self.assertGreater(Path(res["outputs"]["pdf"]).stat().st_size, 3000)

    # 12. 零 Tailwind 禁止色校验（覆盖全部 4 类新图型 × 浅/深双模式）
    def test_zero_forbidden_tailwind_colors_in_new_editorial_charts(self) -> None:
        specs_and_modes = [
            (_sample_sparkline_table_spec(), "ft", None, "light"),
            (_sample_china_hex_spec(), "editorial", "editorial-slate", "light"),
            (_sample_nested_treemap_spec(), "mckinsey", None, "light"),
            (_sample_ridgeline_spec(), "editorial", "obsidian-brass", "dark"),
        ]
        for spec, st, pal, mode in specs_and_modes:
            res = viz_editorial.render_editorial_svg(
                spec,
                style=st,
                palette_name=pal,
                theme_mode=mode,
            )
            found_hexes = {m.upper() for m in re.findall(r"#([0-9A-Fa-f]{6})\b", res["svg"])}
            banned = found_hexes & set(palette.TAILWIND_BANNED_HEXES)
            self.assertEqual(
                banned,
                set(),
                f"图表 {spec['type']} ({st}/{mode}) 出现 Tailwind 禁止原值色: {banned}",
            )


if __name__ == "__main__":
    unittest.main()
