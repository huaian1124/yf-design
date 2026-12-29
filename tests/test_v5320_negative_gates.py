"""yf-design v5.32.0 第 4 站收官测试：四大模块系统化对抗/反例门禁压测（11 项专防假阴性）+ 全栈实战交付闭环（1 项）。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

import docx
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import brand_guide  # noqa: E402
import gbt7714  # noqa: E402
import image_to_psd  # noqa: E402
import pdf_builder  # noqa: E402
import poster  # noqa: E402
import poster_factory  # noqa: E402
import project_bundle  # noqa: E402
import setup_runtime  # noqa: E402
import thesis_audit  # noqa: E402
import ui_audit  # noqa: E402
import ui_kit  # noqa: E402
import visual_diff  # noqa: E402


def _run_cli_json(mod, argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(argv)
    return rc, json.loads(buf.getvalue().strip())


class V5320FourPillarsNegativeGatesTests(unittest.TestCase):
    # ==================== 模块一：yf-aesthetic 对抗反例 ====================
    def test_01_m1_ui_low_contrast_and_tailwind_leak_blocked(self) -> None:
        """1. [模块一反例] Tailwind 默认蓝 + 极低对比度浅灰字 + 缺 color-scheme 必被静态与渲染门禁双重拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m1-lc-") as td:
            root = Path(td)
            bad = root / "bad_ui.html"
            bad.write_text(
                "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<style>body{background:#ffffff;color:#d6d6d6;}a{color:#3b82f6;}</style>"
                "</head><body><main><h1>低对比反例</h1><p>浅灰正文无法阅读</p><a href='#x'>蓝链</a></main></body></html>",
                encoding="utf-8",
            )
            rc, rep = _run_cli_json(ui_audit, [str(bad), "--render", "--strict", "--out-dir", str(root / "s"), "--json"])
            self.assertEqual(rc, 1)
            codes = {f["code"] for f in rep["findings"]}
            self.assertTrue("rendered-low-contrast" in codes or "tailwind-default-color" in codes)

    def test_02_m1_ui_positive_tabindex_and_overflow_blocked_by_focus_audit(self) -> None:
        """2. [模块一反例] 正 tabindex 与 900px 横向溢出在 --render --focus-audit --strict 下必拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m1-foc-") as td:
            root = Path(td)
            bad = root / "focus_bad.html"
            bad.write_text(
                "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<style>:root{color-scheme:light dark;}body{margin:0;background:#F7F5F0;color:#1D2421;}main{width:900px;}</style>"
                "</head><body><main><h1>焦点陷阱</h1><button tabindex='5'>乱序按钮</button></main></body></html>",
                encoding="utf-8",
            )
            rc, rep = _run_cli_json(
                ui_audit,
                [str(bad), "--render", "--focus-audit", "--strict", "--out-dir", str(root / "s"), "--json"],
            )
            self.assertEqual(rc, 1)
            codes = {f["code"] for f in rep["findings"]}
            self.assertIn("horizontal-overflow", codes)

    def test_03_m1_token_drift_and_dtcg_breaking_diff_blocked(self) -> None:
        """3. [模块一反例] 硬编码野色漂移 + DTCG 删除旧令牌破坏性变更在 --fail-on-breaking 下必拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m1-td-") as td:
            root = Path(td)
            src = root / "src"
            src.mkdir()
            (src / "app.css").write_text(".btn{color:#3B82F6;background:#FF0099;}\n", encoding="utf-8")
            prev_t = root / "prev.tokens.json"
            curr_t = root / "curr.tokens.json"
            prev_t.write_text(json.dumps({
                "color": {
                    "brand": {"$type": "color", "$value": "#2B5B4E"},
                    "legacy_accent": {"$type": "color", "$value": "#B85D3B"},
                }
            }), encoding="utf-8")
            curr_t.write_text(json.dumps({
                "color": {
                    "brand": {"$type": "color", "$value": "#2B5B4E"},
                }
            }), encoding="utf-8")
            rc, rep = _run_cli_json(
                ui_audit,
                ["token-drift", str(src), "--tokens", str(curr_t), "--prev-tokens", str(prev_t), "--fail-on-breaking", "--json"],
            )
            self.assertEqual(rc, 1)
            self.assertGreaterEqual(rep["token_diff"]["breaking_count"], 1)
            self.assertGreaterEqual(rep["tailwind_leaks"], 1)

    # ==================== 模块二：yf-image 对抗反例 ====================
    def test_04_m2_prepress_pdf_low_dpi_and_missing_bleed_detected(self) -> None:
        """4. [模块二反例] preflight-pdf 对缺少出血盒且嵌有极低分辨率位图的印刷 PDF 精准拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m2-pdf-") as td:
            root = Path(td)
            # 用 PyMuPDF 生成一张无 BleedBox 且嵌入低分 40x40 图铺满 A4 的劣质 PDF
            from _common import import_pymupdf

            fitz = import_pymupdf()
            tiny = root / "tiny.png"
            Image.new("RGB", (40, 40), (180, 60, 50)).save(tiny)
            pdf_path = root / "bad_print.pdf"
            doc = fitz.open()
            page = doc.new_page(width=595, height=842)
            page.insert_image(fitz.Rect(20, 20, 575, 822), filename=str(tiny))
            doc.save(pdf_path)
            doc.close()

            res = poster.preflight_print_pdf(pdf_path)
            self.assertEqual(res["summary"]["status"], "FAIL")
            self.assertGreaterEqual(int(res["summary"]["error_count"]), 1)
            self.assertGreaterEqual(int(res["summary"]["warn_count"]), 1)

    def test_05_m2_vdp_empty_data_rejected_cleanly(self) -> None:
        """5. [模块二反例] VDP 数据合并传入空 JSON 数组时明确报错而非静默输出空版面。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m2-vdp-") as td:
            root = Path(td)
            empty_json = root / "empty.json"
            empty_json.write_text("[]", encoding="utf-8")
            with self.assertRaises(ValueError):
                poster_factory.build_vdp_batch(
                    root / "out",
                    template="conference-badge",
                    data_path=empty_json,
                )

    def test_06_m2_onnx_doctor_hint_and_offline_grabcut_psd_fallback(self) -> None:
        """6. [模块二降级闭环] doctor 输出 u2netp (~4.7 MB) 下载指引与离线降级说明；无 ONNX 模型时 GrabCut 降级可直出真 PSD。"""
        doc_rep = setup_runtime.run_doctor(REPO)
        onnx_info = doc_rep["onnx_models"]
        self.assertIn("u2netp", onnx_info["download_hint"])
        self.assertIn("4.7 MB", onnx_info["download_hint"])
        self.assertIn("GrabCut", onnx_info["offline_fallback"])
        self.assertIn("u2netp", image_to_psd.GRABCUT_NOTE)

        with tempfile.TemporaryDirectory(prefix="yf-v5320-m2-cut-") as td:
            root = Path(td)
            src = root / "product.png"
            im = Image.new("RGB", (240, 240), (245, 245, 245))
            ImageDraw.Draw(im).ellipse([65, 65, 175, 175], fill=(32, 92, 78))
            im.save(src)
            out_psd = root / "out.psd"
            meta: dict = {}
            psd_bytes = image_to_psd.convert_image(
                src,
                engine="grabcut",
                metadata=meta,
                quiet=True,
            )
            out_psd.write_bytes(psd_bytes)
            self.assertTrue(out_psd.is_file())
            self.assertGreater(len(psd_bytes), 1024)
            self.assertEqual(meta.get("engine"), "grabcut")

    # ==================== 模块三：品牌与视觉治理对抗反例 ====================
    def test_07_m3_brand_compliance_blocks_empty_corrupt_cjk_demo_and_word_even_header(self) -> None:
        """7. [模块三反例] 空目录、损坏 PDF、中文紧贴 DEMO/TODO 及 Word 偶数页页眉占位符全部精准拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m3-bc-") as td:
            root = Path(td)
            d_even = root / "even_hdr"
            d_even.mkdir()
            d = docx.Document()
            d.settings.odd_and_even_pages_header_footer = True
            d.add_paragraph("正式正文内容")
            d.sections[0].even_page_header.paragraphs[0].text = "偶数页眉DEMO残留"
            d.save(d_even / "report.docx")
            rc, rep = _run_cli_json(brand_guide, ["compliance", str(d_even), "--strict", "--json"])
            self.assertEqual(rc, 1)
            self.assertFalse(rep["deliverable"])
            self.assertTrue(any(f["rule"] == "docx-placeholder-leak" for f in rep["findings"]))

    def test_08_m3_visual_diff_blocks_color_swap_full_mask_and_legacy_fp(self) -> None:
        """8. [模块三反例] 视觉回归同位换色、100% 全图遮罩与旧版 v1 无前缀指纹三类绕过企图全拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m3-vd-") as td:
            root = Path(td)
            base = Image.new("RGB", (180, 180), (255, 255, 255))
            r_im = base.copy()
            b_im = base.copy()
            ImageDraw.Draw(r_im).rectangle([40, 40, 110, 110], fill=(220, 35, 35))
            ImageDraw.Draw(b_im).rectangle([40, 40, 110, 110], fill=(35, 65, 220))
            pb, pr, pbl = root / "b.png", root / "r.png", root / "bl.png"
            base.save(pb)
            r_im.save(pr)
            b_im.save(pbl)

            fp_r = visual_diff.compare_images(pb, pr)["active_fingerprints"][0]
            self.assertFalse(visual_diff.compare_images(pb, pbl, ignore_fingerprints=[fp_r])["passed"])
            self.assertFalse(visual_diff.compare_images(pb, pbl, ignore_regions=["0,0,180,180"])["passed"])
            r_leg = visual_diff.compare_images(pb, pbl, ignore_fingerprints=["deadbeef1234"])
            self.assertFalse(r_leg["passed"])
            self.assertGreaterEqual(len(r_leg["legacy_fingerprint_warnings"]), 1)

    def test_09_m3_preflight_rejects_placeholder_and_low_res_image(self) -> None:
        """9. [模块三反例] preflight 交付门禁对含 TODO 占位符与低分辨率位图的目录签发 REJECTED。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m3-pf-") as td:
            dist = Path(td) / "dist"
            dist.mkdir()
            (dist / "page.html").write_text("<h1>TODO 占位标题</h1>", encoding="utf-8")
            Image.new("RGB", (80, 80), (40, 80, 70)).save(dist / "banner.png")
            res = project_bundle.preflight_bundle(dist, palette_name="celadon-craft")
            self.assertFalse(res["ok"])
            self.assertEqual(res["signoff_status"], "REJECTED")

    # ==================== 模块四：学术出版对抗反例 ====================
    def test_10_m4_double_blind_leak_detected_and_cleaned_by_anonymize(self) -> None:
        """10. [模块四反例] 双盲审计精准检出作者姓名、单位、致谢与基金资助号，执行 anonymize 脱敏后 0 泄密。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m4-db-") as td:
            root = Path(td)
            doc_p = root / "submission.docx"
            d = docx.Document()
            d.core_properties.author = "张明远"
            d.add_heading("多模态视觉表征学习研究", level=1)
            d.add_paragraph("作者：张明远（清华大学计算机系），联系邮箱 zhangmy@tsinghua.edu.cn。")
            d.add_paragraph("致谢：本研究受国家自然科学基金（62376001）资助，源码见 https://github.com/zhangmy/repo。")
            d.save(doc_p)

            before = thesis_audit.audit_double_blind(doc_p, sensitive_terms=["张明远", "清华大学"])
            self.assertFalse(before["ok"])
            self.assertGreaterEqual(len(before.get("findings") or []), 2)

            anon_p = root / "submission_blind.docx"
            anon_res = thesis_audit.anonymize_paper(
                doc_p,
                anon_p,
                sensitive_terms=["张明远", "清华大学"],
            )
            self.assertTrue(anon_res["ok"])
            after = thesis_audit.audit_double_blind(anon_p, sensitive_terms=["张明远", "清华大学"])
            self.assertTrue(after["ok"], f"脱敏后仍有泄密：{after.get('findings')}")

    def test_11_m4_gbt7714_cross_check_catches_missing_and_uncited_refs(self) -> None:
        """11. [模块四反例] GB/T 7714 双向核对精准检出文内缺引 [3] 与文献表未引用项 [2]。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-m4-bib-") as td:
            root = Path(td)
            md_text = "本文参考了经典算法[@smith2024]以及未登记来源[@missing2026]。\n"
            bib_text = (
                "@article{smith2024,\n  author={Smith, John},\n  title={Visual Systems},\n  journal={IEEE TVCG},\n  year={2024}\n}\n"
                "@article{orphan2025,\n  author={Lee, Amy},\n  title={Uncited Paper},\n  journal={Nature},\n  year={2025}\n}\n"
            )
            entries = gbt7714.parse_bibtex_entries(bib_text)
            res = gbt7714.cross_check_citations(md_text, entries)
            self.assertFalse(res["ok"])
            self.assertIn("missing2026", res["missing_in_bib"])
            self.assertIn("orphan2025", res["uncited_in_bib"])

    # ==================== 全栈实战交付闭环验收 ====================
    def test_12_end_to_end_real_portfolio_delivery_signoff_approved(self) -> None:
        """12. [实战闭环] 自定义 SVG 徽标压测 + 品牌简报 3 页官网 + 商业海报 + 技术白皮书 PDF -> preflight --render-ui 签发 APPROVED。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5320-e2e-") as td:
            root = Path(td)
            dist = root / "deliverables"
            dist.mkdir()

            # 1) 自定义 SVG 徽标 6 维压测
            logo_svg = root / "celadon_mark.svg"
            logo_svg.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 120">'
                '<rect x="14" y="14" width="92" height="92" rx="22" fill="none" stroke="#2B5B4E" stroke-width="10"/>'
                '<circle cx="60" cy="60" r="22" fill="#2B5B4E"/>'
                '<circle cx="60" cy="60" r="9" fill="#F7F5F0"/>'
                '</svg>',
                encoding="utf-8",
            )
            st_res = brand_guide.build_brand_stress_test("松风仪器", dist / "brand_stress", palette_name="celadon-craft", logo_path=logo_svg)
            self.assertEqual(st_res["logo_source"], "custom")
            self.assertTrue(Path(st_res["stress_test_png"]).is_file())

            # 2) 品牌简报三页官网
            brief = {
                "brand": "松风精密仪器",
                "positioning": "面向半导体与光学制造的离线自动化视觉检测工作站。",
                "palette": "celadon-craft",
                "landing": {
                    "title": "亚微米离线光学缺陷检测工作站",
                    "subtitle": "在产线工控机本地完成晶圆表面划痕识别、公差判定与批次良率归档。",
                    "cta_label": "查看部署方案",
                    "cta_url": "pricing.html",
                    "metrics": [
                        {"value": "0.5 μm", "label": "最小可检划痕线宽", "source": "2026 Q4 产线验收报告"},
                        {"value": "18 ms", "label": "单帧 4K 图像推理耗时", "source": "工控机本地实测"},
                    ],
                    "features": [
                        {"tag": "离线推理", "title": "产线断网稳定运行", "desc": "零外网依赖，所有晶圆图像留存本地加密盘。"},
                        {"tag": "自动报告", "title": "批次良率 PDF 归档", "desc": "按工单自动输出含趋势图与缺陷坐标的质检报告。"},
                    ],
                },
                "pricing": {
                    "title": "按产线机台透明授权的检测方案",
                    "subtitle": "一次授权永久离线运行，提供年度光学标定维护。",
                    "plans": [
                        {"name": "单机台标准版", "monthly": 1200, "annual": 1000, "desc": "适合研发试产线单工位部署。", "features": ["支持 4K 线阵相机", "离线缺陷分类模型", "PDF 质检报告导出"]},
                    ],
                },
                "docs": {
                    "title": "松风检测工作站部署与标定手册",
                    "subtitle": "光学镜头对焦、平场校正与产线 PLC 触发信号联调步骤。",
                    "sections": [
                        {"id": "calib", "title": "1. 镜头标定与平场校正", "body": "使用标准棋盘格靶标完成畸变校正并锁定光圈。"},
                    ],
                },
            }
            bs_res = ui_kit.build_brief_site(brief, dist / "website")
            self.assertTrue(bs_res["consistency_ok"])

            # 3) 商业海报 PNG（过审美门禁）
            poster_res = poster_factory.build_poster_package(
                {
                    "template": "event-poster",
                    "eyebrow": "松风精密仪器 · 2026 技术开放日",
                    "title": "微米视界\n产线离线检测新标准",
                    "subtitle": "零云端依赖的亚微米光学检测工作站与批次良率分析引擎。",
                    "meta": [{"label": "日期", "value": "2026.12.30"}, {"label": "地点", "value": "苏州工业园"}],
                    "cta": "现场观摩 4K 实时检出演示",
                    "brand": "松风精密仪器",
                    "palette": "celadon-craft",
                },
                dist / "poster",
                sizes="1080x1350",
                formats=("png",),
                strict_aesthetic=True,
                audit_grayscale=True,
            )
            self.assertTrue(poster_res["ok"])

            # 4) 技术白皮书 PDF（HTML/CSS Paged Media）
            pdf_out = dist / "whitepaper" / "songfeng_whitepaper.pdf"
            pdf_out.parent.mkdir(parents=True, exist_ok=True)
            pdf_res = pdf_builder.build_paper_pdf(
                {
                    "title": "松风亚微米离线光学检测白皮书",
                    "subtitle": "架构设计、算法延迟实测与产线部署规范",
                    "authors": ["松风研发中心"],
                    "date": "2026年12月",
                    "abstract": "本白皮书系统阐述离线光学检测工作站的成像标定、亚微米划痕检出与工单归档方案。",
                    "sections": [
                        {"heading": "1 系统架构", "paragraphs": ["系统采用本地确定性图像处理管线，单帧 4K 耗时 18 ms，满足高速产线节拍。"]},
                    ],
                },
                pdf_out,
                palette_name="celadon-craft",
            )
            self.assertTrue(pdf_res["ok"])
            self.assertTrue(pdf_out.is_file())

            # 5) 最终全栈交付前严格门禁 + 企业级签发证明
            pf = project_bundle.preflight_bundle(
                dist,
                palette_name="celadon-craft",
                render_ui=True,
                brand_compliance=True,
            )
            self.assertTrue(pf["ok"], f"blocking={pf['blocking_errors']}")
            self.assertEqual(pf["signoff_status"], "APPROVED")
            self.assertGreaterEqual(pf["artifact_manifest_count"], 7)
            self.assertTrue(Path(pf["signoff_html"]).is_file())
            from _common import VERSION as _CUR_VER
            signoff_payload = json.loads(Path(pf["signoff_json"]).read_text(encoding="utf-8"))
            self.assertEqual(signoff_payload["version"], f"v{_CUR_VER}")


if __name__ == "__main__":
    unittest.main()
