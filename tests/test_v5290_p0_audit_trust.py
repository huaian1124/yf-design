"""yf-design v5.29.0 P0 验收可信度根治测试：
1. ui_audit 目录真渲染与多页/同名 index.html 独立截图隔离 + 0 渲染页 --strict 拦截；
2. brand_guide compliance 区分完成态/可交付态/分数 + 空目录/损坏 PDF/中英文 TODO·DEMO/Word 首页与偶数页页眉页脚 + 正常英文防误报 + --strict 退出码；
3. visual_diff v2 颜色+形状+基准摘要指纹（同位换色必拦截、旧版 v1 指纹拒绝静默告警）+ 半图遮罩双口径比例 + 全图 100% 遮罩强制拦截。
"""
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
import ui_audit  # noqa: E402
import visual_diff  # noqa: E402


def _run_cli_json(mod, argv: list[str]) -> tuple[int, dict]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = mod.main(argv)
    out = buf.getvalue().strip()
    return rc, json.loads(out)


def _clean_html(title: str, body: str = "正式中文交付文案") -> str:
    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{title}</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>"
        ":root{--bg:#F7F5F0;--ink:#1D2421;--accent:#2B5B4E;color-scheme:light dark;}"
        "@media (prefers-color-scheme: dark){:root{--bg:#121716;--ink:#F2F0EB;--accent:#7EC4B2;}}"
        "body{margin:0;padding:20px;background:var(--bg);color:var(--ink);font-family:'Microsoft YaHei',sans-serif;line-height:1.6;}"
        "main{max-width:68ch;margin:0 auto;}"
        "button{min-height:36px;padding:8px 14px;border:1px solid var(--accent);background:var(--bg);color:var(--ink);}"
        "button:focus-visible{outline:3px solid var(--accent);outline-offset:2px;}"
        "</style></head><body><main><h1>"
        f"{title}</h1><p>{body}</p><button type='button'>确认操作</button></main></body></html>"
    )


def _overflow_html() -> str:
    return (
        "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<title>宽屏溢出反例</title>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<style>body{margin:0;background:#F7F5F0;color:#1D2421;}main{width:900px;padding:16px;}</style>"
        "</head><body><main><h1>固定宽 900px 页面</h1><p>窄屏应触发横向溢出报错。</p></main></body></html>"
    )


class V5290P0AuditTrustTests(unittest.TestCase):
    def test_01_ui_audit_dir_render_matches_single_file_overflow(self) -> None:
        """1. P0-1: 传入目录与单文件均执行真浏览器渲染，固定宽 900px 溢出反例两者均拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-ui-dir-") as td:
            root = Path(td)
            site = root / "site"
            site.mkdir()
            page = site / "width.html"
            page.write_text(_overflow_html(), encoding="utf-8")

            rc_file, rep_file = _run_cli_json(
                ui_audit,
                [str(page), "--render", "--focus-audit", "--strict", "--out-dir", str(root / "out_file"), "--json"],
            )
            rc_dir, rep_dir = _run_cli_json(
                ui_audit,
                [str(site), "--render", "--focus-audit", "--strict", "--out-dir", str(root / "out_dir"), "--json"],
            )
            self.assertEqual(rc_file, 1)
            self.assertEqual(rc_dir, 1)
            self.assertEqual(rep_file["rendered_count"], 1)
            self.assertEqual(rep_dir["rendered_count"], 1)
            self.assertTrue(any(f["code"] == "horizontal-overflow" for f in rep_dir["findings"]))

    def test_02_ui_audit_multi_page_and_same_basename_screenshots_isolated(self) -> None:
        """2. P0-1: 两个不同子目录下的同名 index.html 共用 --out-dir 时截图完全隔离互不覆盖。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-ui-iso-") as td:
            root = Path(td)
            site = root / "site"
            (site / "home").mkdir(parents=True)
            (site / "docs").mkdir(parents=True)
            (site / "home" / "index.html").write_text(_clean_html("首页工作台", "青瓷工坊首页"), encoding="utf-8")
            (site / "docs" / "index.html").write_text(_clean_html("文档中心", "青瓷工坊技术文档说明"), encoding="utf-8")
            out_dir = root / "shots"

            rc, rep = _run_cli_json(
                ui_audit,
                [str(site), "--render", "--out-dir", str(out_dir), "--json"],
            )
            self.assertEqual(rc, 0)
            self.assertEqual(rep["rendered_count"], 2)
            out_dirs = [r.get("out_dir") for r in rep["rendered"]]
            self.assertEqual(len(set(out_dirs)), 2)
            pngs = sorted(out_dir.rglob("*.png"))
            # 每页 4 张视口图 + 1 张 overview-aesthetic.png = 5 张，2 页共 10 张且互不覆盖
            self.assertGreaterEqual(len(pngs), 10)

    def test_03_ui_audit_render_with_zero_html_fails_in_strict(self) -> None:
        """3. P0-1: 显式传入 --render 但目录无任何 HTML 时，--strict 模式返回非零并报告 no-html-rendered。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-ui-nohtml-") as td:
            root = Path(td)
            css_dir = root / "styles"
            css_dir.mkdir()
            (css_dir / "tokens.css").write_text(":root{--bg:#F7F5F0;--ink:#1D2421;}\n", encoding="utf-8")

            rc, rep = _run_cli_json(ui_audit, [str(css_dir), "--render", "--strict", "--json"])
            self.assertEqual(rc, 1)
            self.assertEqual(rep["rendered_count"], 0)
            self.assertTrue(any(f["code"] == "no-html-rendered" for f in rep["findings"]))

    def test_04_brand_compliance_empty_and_broken_pdf_never_pass(self) -> None:
        """4. P0-2: 空目录与唯一 PDF 损坏均标 incomplete=True / deliverable=False / passed=False，绝不给 A 级放行。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-comp-edge-") as td:
            root = Path(td)
            empty_d = root / "empty"
            empty_d.mkdir()
            rc_e, rep_e = _run_cli_json(brand_guide, ["compliance", str(empty_d), "--strict", "--json"])
            self.assertEqual(rc_e, 1)
            self.assertFalse(rep_e["passed"])
            self.assertFalse(rep_e["deliverable"])
            self.assertTrue(rep_e["incomplete"])
            self.assertEqual(rep_e["succeeded_files"], 0)
            self.assertEqual(rep_e["grade"], "N/A")
            self.assertTrue(any(f["rule"] == "no-checkable-files" for f in rep_e["findings"]))

            broken_d = root / "broken"
            broken_d.mkdir()
            (broken_d / "draft.pdf").write_bytes(b"not a PDF at all")
            rc_b, rep_b = _run_cli_json(brand_guide, ["compliance", str(broken_d), "--strict", "--json"])
            self.assertEqual(rc_b, 1)
            self.assertFalse(rep_b["passed"])
            self.assertFalse(rep_b["deliverable"])
            self.assertTrue(rep_b["incomplete"])
            self.assertEqual(rep_b["failed_files"], 1)
            self.assertEqual(rep_b["succeeded_files"], 0)
            self.assertIn("draft.pdf", rep_b["failed_file_paths"])

    def test_05_brand_compliance_cjk_placeholders_demo_and_word_first_even_headers(self) -> None:
        """5. P0-2: 精准拦截 DEMO、中文紧贴 TODO、Word 首页/偶数页页眉页脚占位符，同时对正常英文单词零误报。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-comp-ph-") as td:
            root = Path(td)

            # DEMO
            d_demo = root / "demo"
            d_demo.mkdir()
            (d_demo / "index.html").write_text("<h1>DEMO 预览版</h1>", encoding="utf-8")
            rc_demo, r_demo = _run_cli_json(brand_guide, ["compliance", str(d_demo), "--strict", "--json"])
            self.assertEqual(rc_demo, 1)
            self.assertFalse(r_demo["passed"])
            self.assertTrue(any(f["rule"] == "placeholder-leak" for f in r_demo["findings"]))

            # 中文紧贴 TODO
            d_cn = root / "cn_todo"
            d_cn.mkdir()
            (d_cn / "index.html").write_text("<h1>标题TODO待替换</h1>", encoding="utf-8")
            rc_cn, r_cn = _run_cli_json(brand_guide, ["compliance", str(d_cn), "--strict", "--json"])
            self.assertEqual(rc_cn, 1)
            self.assertFalse(r_cn["passed"])
            self.assertTrue(any(f["rule"] == "placeholder-leak" for f in r_cn["findings"]))

            # Word 首页独立页脚 TODO
            d_docx = root / "word_first_footer"
            d_docx.mkdir()
            doc = docx.Document()
            doc.add_paragraph("正式稿正文内容")
            sec = doc.sections[0]
            sec.different_first_page_header_footer = True
            sec.first_page_footer.paragraphs[0].text = "首页页脚TODO标记"
            doc.save(d_docx / "sample.docx")
            rc_w, r_w = _run_cli_json(brand_guide, ["compliance", str(d_docx), "--strict", "--json"])
            self.assertEqual(rc_w, 1)
            self.assertFalse(r_w["passed"])
            self.assertTrue(any(f["rule"] == "docx-placeholder-leak" for f in r_w["findings"]))

            # 正常英文单词防误报（democracy / demonstrate / methodology）
            d_ok = root / "clean_en"
            d_ok.mkdir()
            (d_ok / "index.html").write_text(
                "<!DOCTYPE html><html lang='en'><body><main>"
                "<h1>Methodology and Democracy Demonstration</h1>"
                "<p>We demonstrate an autonomous design workflow with clean terminology.</p>"
                "</main></body></html>",
                encoding="utf-8",
            )
            rc_ok, r_ok = _run_cli_json(brand_guide, ["compliance", str(d_ok), "--strict", "--json"])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(r_ok["passed"])
            self.assertTrue(r_ok["deliverable"])
            self.assertEqual(r_ok["p0_count"], 0)

    def test_06_brand_compliance_html_report_verdict_first_and_dual_mode_audit(self) -> None:
        """6. P0-2: 合规报告 HTML 首屏突出结论状态且严格过浅/深/320px ui_audit 0E/0W。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-comp-html-") as td:
            root = Path(td)
            src = root / "mixed"
            src.mkdir()
            (src / "ok.html").write_text(_clean_html("合规正式页"), encoding="utf-8")
            (src / "bad.pdf").write_bytes(b"corrupt")
            out_dir = root / "report_out"

            res = brand_guide.audit_brand_compliance(src, out_dir=out_dir)
            self.assertTrue(res["incomplete"])
            self.assertFalse(res["deliverable"])
            self.assertEqual(res["verdict"], "检查不完整")
            html_path = Path(res["report_html"])
            html_text = html_path.read_text(encoding="utf-8")
            self.assertIn("检查不完整", html_text)
            static_rep = ui_audit.audit_paths([html_path])
            render_rep = ui_audit.audit_rendered_html(html_path, out_dir=root / "shots", check_dark=True)
            self.assertEqual(static_rep["error_count"], 0)
            self.assertEqual(render_rep["error_count"], 0)
            self.assertEqual(render_rep["warning_count"], 0)

    def test_07_visual_diff_v2_fingerprint_blocks_same_pos_color_swap(self) -> None:
        """7. P0-3: 同位置 60×60 红块与蓝块生成不同 v2 指纹；忽略红块后复现红块通过，换蓝块必拦截，新增变化也拦截。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-vdiff-v2-") as td:
            root = Path(td)
            base = Image.new("RGB", (200, 200), "white")
            red_im = base.copy()
            ImageDraw.Draw(red_im).rectangle((50, 50, 109, 109), fill=(220, 30, 30))
            blue_im = base.copy()
            ImageDraw.Draw(blue_im).rectangle((50, 50, 109, 109), fill=(30, 60, 225))
            red_plus_im = red_im.copy()
            ImageDraw.Draw(red_plus_im).rectangle((130, 130, 180, 180), fill=(20, 160, 70))

            p_base, p_red, p_blue, p_plus = root / "base.png", root / "red.png", root / "blue.png", root / "red_plus.png"
            base.save(p_base)
            red_im.save(p_red)
            blue_im.save(p_blue)
            red_plus_im.save(p_plus)

            r_red = visual_diff.compare_images(p_base, p_red)
            r_blue = visual_diff.compare_images(p_base, p_blue)
            self.assertFalse(r_red["passed"])
            self.assertFalse(r_blue["passed"])
            fp_red = r_red["active_fingerprints"][0]
            fp_blue = r_blue["active_fingerprints"][0]
            self.assertTrue(fp_red.startswith("v2:"))
            self.assertTrue(fp_blue.startswith("v2:"))
            self.assertNotEqual(fp_red, fp_blue)

            # 忽略红块指纹 -> 复现红块通过
            r_red_ok = visual_diff.compare_images(p_base, p_red, ignore_fingerprints=[fp_red])
            self.assertTrue(r_red_ok["passed"])
            self.assertTrue(r_red_ok["silenced_by_fingerprint"])

            # 用红块指纹去跑蓝块 -> 必须拦截！
            r_blue_blocked = visual_diff.compare_images(p_base, p_blue, ignore_fingerprints=[fp_red])
            self.assertFalse(r_blue_blocked["passed"])
            self.assertEqual(r_blue_blocked["active_fingerprints"], [fp_blue])

            # 用红块指纹去跑红块+新增绿块 -> 必须拦截新差异！
            r_plus_blocked = visual_diff.compare_images(p_base, p_plus, ignore_fingerprints=[fp_red])
            self.assertFalse(r_plus_blocked["passed"])
            self.assertEqual(len(r_plus_blocked["active_fingerprints"]), 1)

    def test_08_visual_diff_legacy_v1_fingerprint_rejected_with_warning(self) -> None:
        """8. P0-3: 旧版无 v2: 前缀指纹绝不静默放行颜色变化，并输出明确 legacy_fingerprint_warnings。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-vdiff-legacy-") as td:
            root = Path(td)
            base = Image.new("RGB", (200, 200), "white")
            blue_im = base.copy()
            ImageDraw.Draw(blue_im).rectangle((50, 50, 109, 109), fill=(30, 60, 225))
            p_base, p_blue = root / "base.png", root / "blue.png"
            base.save(p_base)
            blue_im.save(p_blue)

            res = visual_diff.compare_images(p_base, p_blue, ignore_fingerprints=["abcdef123456"])
            self.assertFalse(res["passed"])
            self.assertGreaterEqual(len(res["legacy_fingerprint_warnings"]), 1)
            self.assertIn("abcdef123456", res["legacy_fingerprint_warnings"][0])

    def test_09_visual_diff_full_mask_blocked_and_half_mask_dual_ratios(self) -> None:
        """9. P0-3: 全图 100% 遮罩报告无有效比较区域并拦截；半图遮罩同时准确输出整图与有效区双口径差异比例。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-vdiff-mask-") as td:
            root = Path(td)
            base = Image.new("RGB", (200, 200), "white")
            changed = base.copy()
            # 右半区加入 40×50 = 2000 像素差异（整图占 5%，有效右半区占 10%）
            ImageDraw.Draw(changed).rectangle((120, 50, 159, 99), fill=(210, 30, 50))
            p_base, p_chg = root / "base.png", root / "chg.png"
            base.save(p_base)
            changed.save(p_chg)

            # 全图遮罩 -> 强制拦截
            r_full = visual_diff.compare_images(
                p_base,
                p_chg,
                ignore_regions=["0,0,200,200"],
                out_heatmap=root / "hm_full.png",
            )
            self.assertTrue(r_full["no_effective_region"])
            self.assertEqual(r_full["effective_pixels"], 0)
            self.assertIsNone(r_full["effective_diff_ratio"])
            self.assertFalse(r_full["passed"])
            self.assertFalse(r_full["ok"])
            self.assertIn("无有效比较区域", r_full["status_reason"])

            # 遮罩左半幅图（100×200 = 20000 像素）-> 整图 5%，有效区 10%
            r_half = visual_diff.compare_images(
                p_base,
                p_chg,
                ignore_regions=["0,0,100,200"],
                out_heatmap=root / "hm_half.png",
            )
            self.assertFalse(r_half["no_effective_region"])
            self.assertEqual(r_half["masked_pixels"], 20000)
            self.assertEqual(r_half["effective_pixels"], 20000)
            self.assertAlmostEqual(r_half["masked_ratio"], 0.5, places=3)
            self.assertAlmostEqual(r_half["diff_ratio"], 0.05, delta=0.005)
            self.assertAlmostEqual(r_half["effective_diff_ratio"], 0.10, delta=0.01)
            self.assertTrue((root / "hm_half.png").is_file())

    def test_10_visual_diff_baseline_change_invalidates_v2_fingerprint(self) -> None:
        """10. P0-3: 基准图版本变化后 baseline_digest 自动变更，旧版 v2 指纹自动失效不跨基准误放行。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5290-vdiff-bver-") as td:
            root = Path(td)
            base_v1 = Image.new("RGB", (200, 200), "white")
            red_v1 = base_v1.copy()
            ImageDraw.Draw(red_v1).rectangle((50, 50, 109, 109), fill=(220, 30, 30))

            base_v2 = base_v1.copy()
            ImageDraw.Draw(base_v2).rectangle((0, 0, 20, 20), fill=(40, 80, 70))
            red_v2 = base_v2.copy()
            ImageDraw.Draw(red_v2).rectangle((50, 50, 109, 109), fill=(220, 30, 30))

            p_b1, p_r1, p_b2, p_r2 = root / "b1.png", root / "r1.png", root / "b2.png", root / "r2.png"
            base_v1.save(p_b1)
            red_v1.save(p_r1)
            base_v2.save(p_b2)
            red_v2.save(p_r2)

            fp_v1 = visual_diff.compare_images(p_b1, p_r1)["active_fingerprints"][0]
            r_v2_check = visual_diff.compare_images(p_b2, p_r2, ignore_fingerprints=[fp_v1])
            self.assertFalse(r_v2_check["passed"])
            self.assertNotEqual(r_v2_check["active_fingerprints"][0], fp_v1)


if __name__ == "__main__":
    unittest.main()
