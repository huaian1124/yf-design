"""yf-design v5.39.0 Pillar 1 单测：import_pdf_to_markdown 出版级反向导入升级。"""
from __future__ import annotations

import io
from pathlib import Path
import sys
import tempfile
import unittest

import pymupdf
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import paper_ingest


def _make_png_bytes(width: int = 120, height: int = 80, color: tuple[int, int, int] = (32, 96, 160)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _build_pro_test_pdf(dst: Path) -> Path:
    doc = pymupdf.open()
    page_w, page_h = 595, 842

    # --- Page 1: 重复页眉页脚 + 顶部通栏标题 + 双栏正文 + 嵌入式图片 + 英文连字符断词 ---
    p1 = doc.new_page(width=page_w, height=page_h)
    p1.insert_text((50, 35), "Journal of Adaptive Systems 2026 - 1", fontsize=9)
    p1.insert_text((50, 815), "Copyright Research Press Page 1", fontsize=9)

    # 居中跨中线标题（触发顶部通栏）
    p1.insert_text((135, 100), "Multimodal Optimization Study", fontsize=20)

    # 左栏（x: 50..270）
    p1.insert_textbox(
        pymupdf.Rect(50, 145, 270, 230),
        "Left column opening discusses adaptive optimiza-\ntion algorithms across complex environments.",
        fontsize=10.5,
    )
    p1.insert_image(pymupdf.Rect(50, 245, 170, 325), stream=_make_png_bytes(120, 80))
    p1.insert_textbox(
        pymupdf.Rect(50, 345, 270, 420),
        "Left column final sentence appears before right column.",
        fontsize=10.5,
    )

    # 右栏（x: 325..545）
    p1.insert_textbox(
        pymupdf.Rect(325, 145, 545, 220),
        "Right column first sentence starts after left column.",
        fontsize=10.5,
    )
    p1.insert_textbox(
        pymupdf.Rect(325, 240, 545, 320),
        "Right column second paragraph evaluates convergence stability.",
        fontsize=10.5,
    )

    # --- Page 2: 重复页眉页脚 + 带边框 3x3 表格 + 正文 ---
    p2 = doc.new_page(width=page_w, height=page_h)
    p2.insert_text((50, 35), "Journal of Adaptive Systems 2026 - 2", fontsize=9)
    p2.insert_text((50, 815), "Copyright Research Press Page 2", fontsize=9)

    p2.insert_text((50, 110), "2 Experimental Results", fontsize=15)
    p2.insert_textbox(
        pymupdf.Rect(50, 130, 540, 170),
        "Summary table reports baseline performance metrics below.",
        fontsize=10.5,
    )

    # 绘制清晰边框的 3x3 数据表
    col_xs = [60, 220, 380, 520]
    row_ys = [190, 225, 260, 295]
    for y in row_ys:
        p2.draw_line((col_xs[0], y), (col_xs[-1], y), color=(0, 0, 0), width=1)
    for x in col_xs:
        p2.draw_line((x, row_ys[0]), (x, row_ys[-1]), color=(0, 0, 0), width=1)

    cells = [
        ["Method", "Accuracy", "Latency"],
        ["BaselineA", "88.4", "42ms"],
        ["ProposedB", "95.2", "19ms"],
    ]
    for r_idx, row in enumerate(cells):
        for c_idx, val in enumerate(row):
            p2.insert_text((col_xs[c_idx] + 8, row_ys[r_idx] + 22), val, fontsize=10.5)

    p2.insert_textbox(
        pymupdf.Rect(50, 330, 540, 390),
        "Table comparison confirms consistent improvement across runs.",
        fontsize=10.5,
    )

    doc.save(dst)
    doc.close()
    return dst


class V5390PdfIngestProTests(unittest.TestCase):
    def test_import_pdf_to_markdown_pro_features(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            src_pdf = _build_pro_test_pdf(root / "sample_pro.pdf")
            out_md = root / "imported" / "out.md"

            res = paper_ingest.import_pdf_to_markdown(src_pdf, out_md)
            self.assertTrue(res["ok"], res)
            self.assertEqual(res["source"], str(src_pdf))
            self.assertEqual(res["output"], str(out_md))
            self.assertEqual(res["pages"], 2)
            self.assertGreater(res["body_size"], 8.0)
            self.assertGreaterEqual(res["stripped_headers_footers"], 2, res)
            self.assertGreaterEqual(res["tables"], 1, res)
            self.assertEqual(len(res["assets"]), 1, res)
            for asset_p in res["assets"]:
                self.assertTrue(Path(asset_p).is_file(), asset_p)

            md_text = out_md.read_text(encoding="utf-8")

            # 1. 页眉/页脚剥离
            self.assertNotIn("Journal of Adaptive Systems", md_text)
            self.assertNotIn("Copyright Research Press", md_text)

            # 2. 表格抽取为管道表且不重复输出为散文
            self.assertIn("| Method | Accuracy | Latency |", md_text)
            self.assertIn("| BaselineA | 88.4 | 42ms |", md_text)
            self.assertIn("| ProposedB | 95.2 | 19ms |", md_text)
            self.assertEqual(md_text.count("BaselineA"), 1, md_text)
            self.assertEqual(md_text.count("ProposedB"), 1, md_text)

            # 3. 双栏阅读顺序：左栏最后一句早于右栏第一句
            pos_left_last = md_text.index("Left column final sentence appears before right column.")
            pos_right_first = md_text.index("Right column first sentence starts after left column.")
            self.assertLess(pos_left_last, pos_right_first)

            # 4. 图片按真实坐标穿插在左栏两段之间（而非堆到页尾）
            pos_left_open = md_text.index("Left column opening discusses adaptive")
            pos_fig = md_text.index("![图 1](assets/")
            self.assertTrue(pos_left_open < pos_fig < pos_left_last, md_text)

            # 5. 英文跨行连字符缝合
            self.assertIn("optimization", md_text)
            self.assertNotIn("optimiza-", md_text)

            # 6. 产出 Markdown 可被 parse_markdown_paper 正常解析无报错
            parsed = paper_ingest.parse_markdown_paper(md_text)
            self.assertIn("title", parsed)
            self.assertGreaterEqual(len(parsed.get("sections", [])), 1)


if __name__ == "__main__":
    unittest.main()
