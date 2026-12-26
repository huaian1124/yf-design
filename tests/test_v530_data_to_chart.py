"""yf-design v5.3.0 M2 验收测试：CSV/Excel 智能推断双引擎成图与存量 Word OOXML 图表无损高清替换。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

from docx import Document
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from openpyxl import Workbook

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import data_to_chart
import yf_design

CHART_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.drawingml.chart+xml"
CHART_REL_TYPE = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart"


def _make_ooxml_line_chart_xml(title: str, cats: list[str], series: list[tuple[str, list[float]]]) -> bytes:
    ser_blocks: list[str] = []
    for idx, (name, vals) in enumerate(series):
        cat_pts = "".join(f'<c:pt idx="{i}"><c:v>{c}</c:v></c:pt>' for i, c in enumerate(cats))
        val_pts = "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(vals))
        ser_blocks.append(
            f"<c:ser>"
            f'<c:idx val="{idx}"/><c:order val="{idx}"/>'
            f"<c:tx><c:strRef><c:strCache><c:ptCount val=\"1\"/><c:pt idx=\"0\"><c:v>{name}</c:v></c:pt></c:strCache></c:strRef></c:tx>"
            f"<c:cat><c:strRef><c:strCache><c:ptCount val=\"{len(cats)}\"/>{cat_pts}</c:strCache></c:strRef></c:cat>"
            f"<c:val><c:numRef><c:numCache><c:ptCount val=\"{len(vals)}\"/>{val_pts}</c:numCache></c:numRef></c:val>"
            f"</c:ser>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<c:chart>"
        f"<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{title}</a:t></a:r></a:p></c:rich></c:tx></c:title>"
        "<c:plotArea><c:layout/><c:lineChart>"
        + "".join(ser_blocks)
        + "</c:lineChart></c:plotArea></c:chart></c:chartSpace>"
    )
    return xml.encode("utf-8")


def _make_ooxml_bar_chart_xml(title: str, cats: list[str], name: str, vals: list[float]) -> bytes:
    cat_pts = "".join(f'<c:pt idx="{i}"><c:v>{c}</c:v></c:pt>' for i, c in enumerate(cats))
    val_pts = "".join(f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>' for i, v in enumerate(vals))
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<c:chart>"
        f"<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{title}</a:t></a:r></a:p></c:rich></c:tx></c:title>"
        "<c:plotArea><c:layout/><c:barChart><c:barDir val=\"col\"/>"
        "<c:ser><c:idx val=\"0\"/><c:order val=\"0\"/>"
        f"<c:tx><c:strRef><c:strCache><c:ptCount val=\"1\"/><c:pt idx=\"0\"><c:v>{name}</c:v></c:pt></c:strCache></c:strRef></c:tx>"
        f"<c:cat><c:strRef><c:strCache><c:ptCount val=\"{len(cats)}\"/>{cat_pts}</c:strCache></c:strRef></c:cat>"
        f"<c:val><c:numRef><c:numCache><c:ptCount val=\"{len(vals)}\"/>{val_pts}</c:numCache></c:numRef></c:val>"
        "</c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    )
    return xml.encode("utf-8")


def _append_chart_to_paragraph(doc: Document, paragraph, chart_num: int, chart_xml: bytes) -> None:
    part = Part(
        PackURI(f"/word/charts/chart{chart_num}.xml"),
        CHART_CONTENT_TYPE,
        chart_xml,
        doc.part.package,
    )
    r_id = doc.part.relate_to(part, CHART_REL_TYPE)
    drawing_xml = (
        '<w:drawing xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<wp:inline distT="0" distB="0" distL="0" distR="0">'
        '<wp:extent cx="5486400" cy="3200400"/>'
        f'<wp:docPr id="{chart_num}" name="Chart {chart_num}"/>'
        "<a:graphic>"
        '<a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
        f'<c:chart r:id="{r_id}"/>'
        "</a:graphicData>"
        "</a:graphic>"
        "</wp:inline>"
        "</w:drawing>"
    )
    run = paragraph.add_run()
    run._r.append(parse_xml(drawing_xml))


def _build_legacy_docx_with_two_charts(path: Path) -> Path:
    doc = Document()
    doc.add_heading("2025 年度集团经营复盘报告", level=1)
    doc.add_paragraph("本报告梳理了过去五年核心业务增速及各区域年度净留存表现。")

    p_chart1 = doc.add_paragraph()
    line_xml = _make_ooxml_line_chart_xml(
        "核心业务营收增长率趋势",
        ["2021", "2022", "2023", "2024", "2025"],
        [
            ("云服务", [18.4, 22.1, 26.5, 29.8, 34.2]),
            ("传统软件", [12.0, 10.5, 9.8, 8.6, 7.9]),
        ],
    )
    _append_chart_to_paragraph(doc, p_chart1, 1, line_xml)

    doc.add_heading("区域绩效对比表", level=2)
    tbl = doc.add_table(rows=3, cols=2)
    tbl.cell(0, 0).text = "大区"
    tbl.cell(0, 1).text = "年度目标达成状态"
    tbl.cell(1, 0).text = "华东大区"
    tbl.cell(1, 1).text = "超额完成"
    tbl.cell(2, 0).text = "华南大区"
    tbl.cell(2, 1).text = "达成目标"

    p_chart2 = doc.add_paragraph()
    bar_xml = _make_ooxml_bar_chart_xml(
        "各大区年度净留存率对比",
        ["华东大区", "华南大区", "华北大区", "西南大区"],
        "净留存率",
        [124.5, 116.8, 108.2, 99.4],
    )
    _append_chart_to_paragraph(doc, p_chart2, 2, bar_xml)
    doc.add_paragraph("结语：下一财年将继续聚焦高毛利产品线。")
    doc.save(str(path))
    return path


class V530DataToChartTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    # 1. GBK 中文 CSV 时序表 + 多工作表 XLSX 对比表语义推断
    def test_inspect_csv_gbk_and_xlsx_multitype(self) -> None:
        csv_path = self.root / "gbk_trend.csv"
        csv_text = (
            "年份,毛利率(%),净利率(%)\n"
            "2021,42.5%,15.2%\n"
            "2022,45.1%,17.8%\n"
            "2023,48.0%,19.4%\n"
            "2024,51.3%,22.1%\n"
        )
        csv_path.write_bytes(csv_text.encode("gbk"))
        ins_csv = data_to_chart.inspect_tabular_data(csv_path)
        self.assertTrue(ins_csv["ok"])
        roles_csv = {c["name"]: c["role"] for c in ins_csv["columns"]}
        units_csv = {c["name"]: c["detected_unit"] for c in ins_csv["columns"]}
        self.assertEqual(roles_csv["年份"], "time")
        self.assertEqual(roles_csv["毛利率(%)"], "numeric")
        self.assertEqual(units_csv["毛利率(%)"], "%")
        self.assertEqual(ins_csv["recommendations"][0]["engine"], "editorial")
        self.assertEqual(ins_csv["recommendations"][0]["chart_type"], "story_line")
        self.assertEqual(len(ins_csv["recommendations"]), 3)

        xlsx_path = self.root / "multi_sheet.xlsx"
        wb = Workbook()
        ws1 = wb.active
        ws1.title = "概览"
        ws1.append(["部门", "满意度(%)"])
        ws1.append(["研发", 92.4])
        ws1.append(["产品", 88.1])
        ws2 = wb.create_sheet("改版对比")
        ws2.append(["流程节点", "改版前(%)", "改版后(%)"])
        ws2.append(["首页", 41.2, 49.5])
        ws2.append(["商详", 19.8, 28.4])
        ws2.append(["结算", 58.0, 64.2])
        wb.save(xlsx_path)

        ins_xlsx = data_to_chart.inspect_tabular_data(xlsx_path, sheet="改版对比")
        roles_xlsx = {c["name"]: c["role"] for c in ins_xlsx["columns"]}
        self.assertEqual(roles_xlsx["流程节点"], "category")
        self.assertEqual(roles_xlsx["改版前(%)"], "numeric")
        self.assertEqual(ins_xlsx["recommendations"][0]["chart_type"], "dumbbell_delta")

    # 2. 时序 CSV 零配置直出 FT 风格 story_line 四件套
    def test_auto_editorial_story_line_from_csv(self) -> None:
        csv_path = self.root / "macro_rd.csv"
        csv_path.write_text(
            "年份,中国大陆(%),欧盟均值(%),日本(%)\n"
            "2020,2.40,2.31,3.27\n"
            "2021,2.44,2.27,3.30\n"
            "2022,2.55,2.24,3.41\n"
            "2023,2.64,2.26,3.44\n"
            "2024,2.71,2.29,3.46\n",
            encoding="utf-8-sig",
        )
        res = data_to_chart.chart_from_data(csv_path, self.root / "ft_auto_line", style="ft")
        self.assertTrue(res["ok"])
        self.assertEqual(res["engine"], "editorial")
        self.assertEqual(res["chart_type"], "story_line")
        for fmt in ("svg", "png", "pdf", "html"):
            p = Path(res["outputs"][fmt])
            self.assertTrue(p.is_file(), f"缺少输出格式 {fmt}")
            self.assertGreater(p.stat().st_size, 200)

    # 3. 单指标排名、正负增量瀑布、改版前后双列 XLSX 自动路由并渲染 SVG + PNG
    def test_auto_editorial_bar_waterfall_and_dumbbell_from_xlsx(self) -> None:
        # 3a. bar_ranked
        p_bar = self.root / "ranked.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["城市", "新能源渗透率(%)"])
        for row in [("深圳", 64.2), ("上海", 57.8), ("杭州", 53.1), ("成都", 46.9)]:
            ws.append(list(row))
        wb.save(p_bar)
        res_bar = data_to_chart.chart_from_data(p_bar, self.root / "out_bar", formats=("svg", "png"), scale=2)
        self.assertEqual(res_bar["chart_type"], "bar_ranked")
        self.assertTrue(Path(res_bar["outputs"]["svg"]).is_file())
        self.assertTrue(Path(res_bar["outputs"]["png"]).is_file())

        # 3b. waterfall
        p_wf = self.root / "waterfall.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["项目", "利润变动（亿元）", "类型"])
        for row in [
            ("去年同期", 120.0, "起始"),
            ("高端放量", 28.6, "增量"),
            ("渠道让利", -9.8, "增量"),
            ("研发增投", -8.2, "增量"),
            ("本期利润", 130.6, "合计"),
        ]:
            ws.append(list(row))
        wb.save(p_wf)
        res_wf = data_to_chart.chart_from_data(
            p_wf, self.root / "out_wf", style="mckinsey", formats=("svg", "png"), scale=2
        )
        self.assertEqual(res_wf["chart_type"], "waterfall")
        self.assertTrue(Path(res_wf["outputs"]["svg"]).is_file())
        self.assertTrue(Path(res_wf["outputs"]["png"]).is_file())

        # 3c. dumbbell_delta
        p_db = self.root / "dumbbell.xlsx"
        wb = Workbook()
        ws = wb.active
        ws.append(["渠道", "改版前(%)", "改版后(%)"])
        for row in [("自然搜索", 18.2, 26.5), ("社媒种草", 24.0, 31.4), ("老客复购", 45.1, 43.8)]:
            ws.append(list(row))
        wb.save(p_db)
        res_db = data_to_chart.chart_from_data(p_db, self.root / "out_db", formats=("svg", "png"), scale=2)
        self.assertEqual(res_db["chart_type"], "dumbbell_delta")
        self.assertTrue(Path(res_db["outputs"]["svg"]).is_file())
        self.assertTrue(Path(res_db["outputs"]["png"]).is_file())

    # 4. 3 组 × 12 样本科研 CSV 自动路由 scientific / raincloud + 真实统计检验星号支架
    def test_auto_scientific_raincloud_with_significance_stars(self) -> None:
        csv_path = self.root / "exp_groups.csv"
        lines = ["group,expression"]
        ctrl = [10.1, 10.4, 9.8, 10.2, 10.5, 9.9, 10.3, 10.0, 10.6, 9.7, 10.2, 10.1]
        low = [13.2, 13.8, 12.9, 13.5, 14.0, 13.1, 13.6, 13.4, 13.9, 13.0, 13.7, 13.3]
        high = [18.5, 19.2, 18.8, 19.6, 18.9, 19.4, 18.7, 19.1, 19.5, 18.6, 19.3, 19.0]
        for v in ctrl:
            lines.append(f"Control,{v}")
        for v in low:
            lines.append(f"LowDose,{v}")
        for v in high:
            lines.append(f"HighDose,{v}")
        csv_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

        res = data_to_chart.chart_from_data(csv_path, self.root / "sci_raincloud", formats=("png", "svg"))
        self.assertEqual(res["engine"], "scientific")
        self.assertEqual(res["chart_type"], "raincloud")
        self.assertTrue(Path(res["outputs"]["png"]).is_file())
        self.assertTrue(Path(res["outputs"]["svg"]).is_file())

        render_res = res["render_result"]
        self.assertTrue(render_res["stats_results"], "应产生真实统计检验结果")
        st = render_res["stats_results"][0]
        self.assertIn("comparisons", st)
        self.assertTrue(any(c.get("p_adj", 1.0) < 0.01 and c.get("p_raw", 1.0) < 0.01 for c in st["comparisons"]))
        self.assertTrue(render_res["brackets"], "应生成显著性星号支架")
        self.assertTrue(any("*" in str(b.get("label", "")) for b in render_res["brackets"]))

    # 5. 临床 months,event,arm 生存分析 CSV 自动路由 scientific / kaplan_meier
    def test_auto_scientific_kaplan_meier_from_survival_csv(self) -> None:
        csv_path = self.root / "clinical_km.csv"
        rows = [
            "months,event,arm",
            "2,1,Control", "4,1,Control", "6,1,Control", "7,0,Control", "9,1,Control",
            "11,1,Control", "12,1,Control", "14,0,Control", "16,1,Control", "18,1,Control",
            "5,0,Treatment", "8,1,Treatment", "12,0,Treatment", "15,1,Treatment", "18,0,Treatment",
            "21,1,Treatment", "24,0,Treatment", "27,0,Treatment", "30,1,Treatment", "34,0,Treatment",
        ]
        csv_path.write_text("\n".join(rows) + "\n", encoding="utf-8")

        res = data_to_chart.chart_from_data(csv_path, self.root / "sci_km", formats=("png", "svg"))
        self.assertEqual(res["engine"], "scientific")
        self.assertEqual(res["chart_type"], "kaplan_meier")
        self.assertTrue(Path(res["outputs"]["png"]).is_file())
        self.assertTrue(Path(res["outputs"]["svg"]).is_file())
        self.assertGreater(Path(res["outputs"]["png"]).stat().st_size, 5000)

    # 6. 存量 Word .docx 双原生 OOXML <c:chart> 抽取与无损高清替换
    def test_extract_and_upgrade_docx_ooxml_charts(self) -> None:
        src_docx = _build_legacy_docx_with_two_charts(self.root / "legacy_report.docx")
        out_docx = self.root / "upgraded_report.docx"
        assets_dir = self.root / "chart_assets"

        extracted = data_to_chart.extract_docx_charts(src_docx)
        self.assertEqual(len(extracted), 2)
        self.assertEqual(extracted[0]["raw_chart_type"], "lineChart")
        self.assertEqual(extracted[0]["inferred_type"], "story_line")
        self.assertEqual(extracted[0]["title"], "核心业务营收增长率趋势")
        self.assertEqual(len(extracted[0]["series"]), 2)
        self.assertEqual(extracted[1]["raw_chart_type"], "barChart")
        self.assertEqual(extracted[1]["inferred_type"], "bar_ranked")
        self.assertEqual(extracted[1]["title"], "各大区年度净留存率对比")

        rep = data_to_chart.upgrade_docx_charts(
            src_docx,
            out_docx,
            style="economist",
            scale=2,
            assets_dir=assets_dir,
        )
        self.assertTrue(rep["ok"])
        self.assertEqual(rep["charts_found"], 2)
        self.assertEqual(rep["charts_upgraded"], 2)
        self.assertTrue(out_docx.is_file())

        # 检查源 DOCX 原封不动，新 DOCX <c:chart 归零且有 2 个高清 <a:blip
        with zipfile.ZipFile(src_docx, "r") as zsrc:
            src_doc_xml = zsrc.read("word/document.xml").decode("utf-8")
        self.assertEqual(src_doc_xml.count("<c:chart"), 2)

        with zipfile.ZipFile(out_docx, "r") as zout:
            out_doc_xml = zout.read("word/document.xml").decode("utf-8")
        self.assertEqual(out_doc_xml.count("<c:chart"), 0)
        self.assertEqual(out_doc_xml.count("<a:blip"), 2)

        # 验证所有中文标题、正文段落与表格文字 100% 完整保留
        new_doc = Document(str(out_docx))
        all_para_text = "\n".join(p.text for p in new_doc.paragraphs)
        for expected in (
            "2025 年度集团经营复盘报告",
            "本报告梳理了过去五年核心业务增速及各区域年度净留存表现。",
            "区域绩效对比表",
            "结语：下一财年将继续聚焦高毛利产品线。",
        ):
            self.assertIn(expected, all_para_text)
        tbl_texts = [c.text for row in new_doc.tables[0].rows for c in row.cells]
        for expected in ("大区", "年度目标达成状态", "华东大区", "超额完成", "华南大区", "达成目标"):
            self.assertIn(expected, tbl_texts)

        # 验证 assets_dir 下同步留存 2 组 PNG + SVG
        pngs = sorted(assets_dir.glob("*.png"))
        svgs = sorted(assets_dir.glob("*.svg"))
        self.assertEqual(len(pngs), 2)
        self.assertEqual(len(svgs), 2)
        for p in pngs + svgs:
            self.assertGreater(p.stat().st_size, 200)

    # 7. 防覆盖保护：src_docx == out_docx 严格抛 ValueError
    def test_upgrade_docx_rejects_in_place_overwrite(self) -> None:
        src_docx = _build_legacy_docx_with_two_charts(self.root / "same_path.docx")
        with self.assertRaises(ValueError):
            data_to_chart.upgrade_docx_charts(src_docx, src_docx)

    # 8. 通过 data_map 覆盖替换指定编号 Word 图表
    def test_upgrade_docx_with_external_data_map(self) -> None:
        src_docx = _build_legacy_docx_with_two_charts(self.root / "map_src.docx")
        out_docx = self.root / "map_out.docx"
        override_csv = self.root / "override_1.csv"
        override_csv.write_text(
            "年份,AI平台(%)\n2022,30.0\n2023,44.5\n2024,58.2\n2025,71.0\n",
            encoding="utf-8",
        )
        assets_dir = self.root / "map_assets"
        rep = data_to_chart.upgrade_docx_charts(
            src_docx,
            out_docx,
            data_map={1: override_csv},
            scale=2,
            assets_dir=assets_dir,
        )
        self.assertEqual(rep["charts_upgraded"], 2)
        self.assertEqual(Path(rep["upgraded"][0]["data_override"]), override_csv)
        svg1 = (assets_dir / "chart_01.svg").read_text(encoding="utf-8")
        self.assertIn("AI平台", svg1)

    # 9. CLI inspect / render / upgrade-docx 子进程实测
    def test_data_to_chart_cli_inspect_render_and_upgrade(self) -> None:
        csv_path = self.root / "cli_data.csv"
        csv_path.write_text(
            "年份,营收(亿元)\n2021,12.5\n2022,16.8\n2023,21.4\n2024,28.9\n",
            encoding="utf-8",
        )
        ins_proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "data_to_chart.py"), "inspect", str(csv_path), "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        ins_payload = json.loads(ins_proc.stdout)
        self.assertTrue(ins_payload["ok"])
        self.assertEqual(ins_payload["recommendations"][0]["chart_type"], "story_line")

        ren_proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "data_to_chart.py"),
                "render",
                str(csv_path),
                "--out",
                str(self.root / "cli_rendered"),
                "--formats",
                "svg,html",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        ren_payload = json.loads(ren_proc.stdout)
        self.assertTrue(ren_payload["ok"])
        self.assertTrue(Path(ren_payload["outputs"]["svg"]).is_file())
        self.assertTrue(Path(ren_payload["outputs"]["html"]).is_file())

        src_docx = _build_legacy_docx_with_two_charts(self.root / "cli_src.docx")
        up_out = self.root / "cli_up.docx"
        up_proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "data_to_chart.py"),
                "upgrade-docx",
                str(src_docx),
                "--out",
                str(up_out),
                "--scale",
                "2",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        up_payload = json.loads(up_proc.stdout)
        self.assertTrue(up_payload["ok"])
        self.assertEqual(up_payload["charts_upgraded"], 2)
        self.assertTrue(up_out.is_file())

    # 10. yf_design.py 路由注册与 from-data 透明透传验收
    def test_yf_design_from_data_passthrough(self) -> None:
        self.assertEqual(yf_design.ROUTES.get("from-data"), "data_to_chart.py")
        csv_path = self.root / "pass_data.csv"
        csv_path.write_text("产品,销量\nA款,120\nB款,95\nC款,80\n", encoding="utf-8")
        proc = subprocess.run(
            [sys.executable, str(SCRIPTS / "yf_design.py"), "from-data", "inspect", str(csv_path), "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["recommendations"][0]["chart_type"], "bar_ranked")


if __name__ == "__main__":
    unittest.main()
