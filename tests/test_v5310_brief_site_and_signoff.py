"""yf-design v5.31.0 第 3 站验收测试：品牌简报一键驱动多页站（brief-site）与企业级交付签发证明（delivery_signoff）。"""
from __future__ import annotations

import contextlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest

from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import project_bundle  # noqa: E402
import ui_audit  # noqa: E402
import ui_kit  # noqa: E402


def _sample_brief() -> dict:
    return {
        "brand": "山岚光学实验室",
        "positioning": "面向精密光学仪器研发团队的离线光学仿真与公差验证平台。",
        "audience": "光学工程师与仪器研发主管",
        "palette": "celadon-craft",
        "landing": {
            "title": "用确定性光线追踪缩短镜头试产周期",
            "subtitle": "在本地工作站完成非球面公差分析、热漂移仿真与量产良率评估。",
            "cta_label": "查看方案与报价",
            "cta_url": "pricing.html",
            "metrics": [
                {"value": "12.4 ms", "label": "单组 6 片镜头光线追迹耗时", "source": "2026 Q3 内部基准报告 v2.1"},
                {"value": "±0.8 μm", "label": "热漂移仿真与实测误差范围", "source": "上海光学实验室对比实测"},
            ],
            "features": [
                {"tag": "公差仿真", "title": "蒙特卡洛良率预测", "desc": "自动导入玻璃库折射率偏差，输出加工公差敏感度排行。", "wide": True},
                {"tag": "热分析", "title": "全温区像质稳定评估", "desc": "一键覆盖 -40℃ 至 +85℃ 环境温度下的焦点漂移曲线。", "wide": False},
                {"tag": "本地部署", "title": "零外网研发数据隔离", "desc": "全部镜头配方与 Zemax 转换结果均保留在企业内网。", "wide": False},
            ],
        },
        "pricing": {
            "title": "按研发席位透明授权的光学仿真方案",
            "subtitle": "支持单机离线授权与企业浮动许可，无隐藏云端调用费用。",
            "plans": [
                {"name": "单席位专业版", "monthly": 680, "annual": 580, "desc": "适合独立光学工程师日常设计与公差评估。", "features": ["无限镜头片数建模", "蒙特卡洛良率报告导出", "本地玻璃库自定义"]},
                {"name": "实验室团队版", "monthly": 2400, "annual": 2000, "featured": True, "desc": "适合 5–15 人光学研发团队共享配方与基准。", "features": ["最多 10 浮动许可", "全温区热漂移批量计算", "Git 配方版本差异审阅"]},
            ],
        },
        "docs": {
            "title": "山岚光学仿真与公差验证快速手册",
            "subtitle": "从镜头表面表导入到蒙特卡洛良率报告导出的完整操作流程。",
            "sections": [
                {"id": "quickstart", "title": "1. 导入镜头参数表", "body": "支持标准 CSV 与玻璃目录文件导入，系统自动校验曲率半径与厚度单位。"},
                {"id": "tolerance", "title": "2. 运行蒙特卡洛公差分析", "body": "设置偏心、倾斜与折射率分布后，在本地多核并行执行 1,000 次样本仿真。"},
            ],
        },
    }


class V5310BriefSiteAndSignoffTests(unittest.TestCase):
    def test_01_brief_site_generates_three_linked_pages_and_passes_consistency_audit(self) -> None:
        """1. 单份品牌简报一键生成 index/pricing/docs 三页联动站并通过跨页一致性与零样稿泄漏审计。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-brief-") as td:
            out_dir = Path(td) / "site"
            res = ui_kit.build_brief_site(_sample_brief(), out_dir)
            self.assertTrue(res["ok"])
            self.assertTrue(res["consistency_ok"])
            self.assertEqual(res["broken_links"], [])
            self.assertEqual(res["sample_leaks"], [])
            self.assertEqual(len(res["verified_metrics"]), 2)
            for fname in ("index.html", "pricing.html", "docs.html", "brief_site_audit.json"):
                self.assertTrue((out_dir / fname).is_file(), f"缺少产物 {fname}")
            idx_txt = (out_dir / "index.html").read_text(encoding="utf-8")
            self.assertIn("山岚光学实验室", idx_txt)
            self.assertIn("12.4 ms", idx_txt)
            self.assertNotIn("42 ms", idx_txt)

    def test_02_brief_site_all_three_pages_pass_strict_rendered_ui_audit(self) -> None:
        """2. brief-site 三页全部通过 ui_audit 目录级真渲染（浅/深双模式 + 320px 零溢出 0E/0W）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-brief-ui-") as td:
            root = Path(td)
            site = root / "site"
            ui_kit.build_brief_site(_sample_brief(), site)
            shots = root / "shots"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_audit.main([str(site), "--render", "--strict", "--out-dir", str(shots), "--json"])
            rep = json.loads(buf.getvalue())
            self.assertEqual(rc, 0, f"ui_audit 拦截：{rep.get('findings')}")
            self.assertEqual(rep["rendered_count"], 3)
            self.assertEqual(rep["error_count"], 0)
            self.assertEqual(rep["warning_count"], 0)

    def test_03_brief_site_minimal_markdown_brief_no_sample_numbers_leak(self) -> None:
        """3. 仅提供精简 Markdown 简报（无指标/无报价）时，三页标题自动业务化且正式模式零虚构数字泄漏。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-brief-md-") as td:
            root = Path(td)
            md_path = root / "brief.md"
            md_path.write_text(
                "# 墨韵古籍修复所\n\n"
                "- 定位：面向高校图书馆与博物馆的古籍纸张纤维检测与数字化归档服务。\n"
                "- 受众：古籍保护专家与馆藏管理员\n",
                encoding="utf-8",
            )
            out_dir = root / "site"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = ui_kit.main(["brief-site", str(md_path), "--out-dir", str(out_dir), "--json"])
            self.assertEqual(rc, 0)
            res = json.loads(buf.getvalue())
            self.assertTrue(res["ok"])
            self.assertTrue(res["consistency_ok"])
            self.assertEqual(res["sample_leaks"], [])
            self.assertGreaterEqual(len(res["pending_confirmation"]), 1)
            for fname in ("index.html", "pricing.html", "docs.html"):
                txt = (out_dir / fname).read_text(encoding="utf-8")
                self.assertIn("墨韵古籍修复所", txt)
                self.assertNotIn("42 ms", txt)
                self.assertNotIn("拒绝 AI 模板感", txt)

    def test_04_audit_brief_site_consistency_catches_broken_link(self) -> None:
        """4. 跨页一致性审计能精准拦截被篡改的死链 href。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-brief-brk-") as td:
            out_dir = Path(td) / "site"
            brief = _sample_brief()
            ui_kit.build_brief_site(brief, out_dir)
            idx = out_dir / "index.html"
            idx.write_text(idx.read_text(encoding="utf-8").replace("pricing.html", "missing-page.html", 1), encoding="utf-8")
            aud = ui_kit.audit_brief_site_consistency(out_dir, brief)
            self.assertFalse(aud["consistency_ok"])
            self.assertGreaterEqual(len(aud["broken_links"]), 1)

    def test_05_preflight_approved_generates_signoff_certificate_and_sha256_manifest(self) -> None:
        """5. 合规交付目录运行 preflight --render-ui 签发 APPROVED 证书与全产物 SHA-256 存证，证书本身过双模式 ui_audit。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-sign-ok-") as td:
            root = Path(td)
            dist = root / "dist"
            ui_kit.build_brief_site(_sample_brief(), dist)
            # 补充一张高清 PNG 产物
            img = Image.new("RGB", (600, 400), (247, 245, 240))
            ImageDraw.Draw(img).rectangle([40, 40, 560, 360], fill=(43, 91, 78))
            img.save(dist / "hero.png", format="PNG")

            res = project_bundle.preflight_bundle(
                dist,
                palette_name="celadon-craft",
                render_ui=True,
                brand_compliance=True,
            )
            self.assertTrue(res["ok"], f"blocking={res['blocking_errors']}")
            self.assertEqual(res["signoff_status"], "APPROVED")
            self.assertGreaterEqual(res["artifact_manifest_count"], 4)
            signoff_html = Path(res["signoff_html"])
            signoff_json = Path(res["signoff_json"])
            self.assertTrue(signoff_html.is_file())
            self.assertTrue(signoff_json.is_file())

            # 签发证明 HTML 自身必须严格通过 ui_audit 静态+浅/深双模式 0E/0W
            static_rep = ui_audit.audit_paths([signoff_html])
            render_rep = ui_audit.audit_rendered_html(signoff_html, out_dir=root / "cert_shots", check_dark=True)
            self.assertEqual(static_rep["error_count"], 0, static_rep["findings"])
            self.assertEqual(render_rep["error_count"], 0, render_rep["findings"])
            self.assertEqual(render_rep["warning_count"], 0, render_rep["findings"])

    def test_06_preflight_repeated_run_does_not_self_scan_previous_signoff(self) -> None:
        """6. 同一交付目录连续跑两次 preflight_bundle，第二次仍保持 APPROVED 不自扫旧签发证明或截图目录。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-sign-repeat-") as td:
            dist = Path(td) / "dist"
            ui_kit.build_brief_site(_sample_brief(), dist)
            r1 = project_bundle.preflight_bundle(dist, palette_name="celadon-craft", render_ui=True, brand_compliance=True)
            r2 = project_bundle.preflight_bundle(dist, palette_name="celadon-craft", render_ui=True, brand_compliance=True)
            self.assertEqual(r1["signoff_status"], "APPROVED")
            self.assertEqual(r2["signoff_status"], "APPROVED")
            self.assertTrue(r2["ok"])

    def test_07_preflight_incomplete_on_corrupted_pdf_or_missing_html_render(self) -> None:
        """7. 交付目录存在损坏 PDF 时 brand_compliance 检出不完整并签发 INCOMPLETE；无 HTML 但启用 --render-ui 亦签发 INCOMPLETE。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-sign-inc-") as td:
            root = Path(td)
            d1 = root / "d1"
            d1.mkdir()
            (d1 / "broken.pdf").write_bytes(b"not a real pdf")
            r1 = project_bundle.preflight_bundle(d1, palette_name="celadon-craft", brand_compliance=True)
            self.assertFalse(r1["ok"])
            self.assertIn(r1["signoff_status"], ("INCOMPLETE", "REJECTED"))
            self.assertTrue(r1["checks"]["brand_compliance"]["incomplete"])

            d2 = root / "d2"
            d2.mkdir()
            img = Image.new("RGB", (600, 400), (247, 245, 240))
            img.save(d2 / "only_img.png")
            r2 = project_bundle.preflight_bundle(d2, palette_name="celadon-craft", render_ui=True, brand_compliance=True)
            self.assertFalse(r2["ok"])
            self.assertEqual(r2["signoff_status"], "INCOMPLETE")

    def test_08_preflight_rejected_on_ui_render_overflow_with_clear_evidence(self) -> None:
        """8. 交付目录含 900px 窄屏溢出 HTML 时，preflight --render-ui 拦截为 REJECTED 且 blocking_errors 含完整证据文案（非空白）。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-sign-rej-") as td:
            dist = Path(td) / "dist"
            dist.mkdir()
            (dist / "bad.html").write_text(
                "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<style>:root{color-scheme:light dark;}body{margin:0;background:#F7F5F0;color:#1D2421;}main{width:900px;}</style>"
                "</head><body><main><h1>固定宽溢出页</h1></main></body></html>",
                encoding="utf-8",
            )
            res = project_bundle.preflight_bundle(dist, palette_name="celadon-craft", render_ui=True)
            self.assertFalse(res["ok"])
            self.assertEqual(res["signoff_status"], "REJECTED")
            ui_errs = [e for e in res["blocking_errors"] if e.startswith("[ui_render]")]
            self.assertGreaterEqual(len(ui_errs), 1)
            self.assertIn("horizontal-overflow", ui_errs[0])

    def test_09_preflight_cli_with_signoff_dir_and_strict(self) -> None:
        """9. CLI preflight --render-ui --signoff-dir --strict --json 端到端返回 0 并将证书写入指定目录。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-cli-pf-") as td:
            root = Path(td)
            dist = root / "dist"
            cert_dir = root / "certs"
            ui_kit.build_brief_site(_sample_brief(), dist)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = project_bundle.main([
                    "preflight", str(dist),
                    "--palette", "celadon-craft",
                    "--render-ui",
                    "--signoff-dir", str(cert_dir),
                    "--strict",
                    "--json",
                ])
            self.assertEqual(rc, 0)
            rep = json.loads(buf.getvalue())
            self.assertEqual(rep["signoff_status"], "APPROVED")
            self.assertTrue((cert_dir / "delivery_signoff.html").is_file())
            self.assertTrue((cert_dir / "delivery_signoff.json").is_file())

    def test_10_preflight_visual_regression_blocks_diff_and_records_signoff(self) -> None:
        """10. preflight 接入 baseline_dir 视觉回归存在显著变更时拦截为 REJECTED 并记录视觉回归维度。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5310-pf-vdiff-") as td:
            root = Path(td)
            base_d = root / "base"
            dist = root / "dist"
            base_d.mkdir()
            dist.mkdir()
            im1 = Image.new("RGB", (400, 320), (247, 245, 240))
            im2 = im1.copy()
            ImageDraw.Draw(im2).rectangle([60, 60, 300, 240], fill=(210, 40, 60))
            im1.save(base_d / "shot.png")
            im2.save(dist / "shot.png")

            res = project_bundle.preflight_bundle(dist, palette_name="celadon-craft", baseline_dir=base_d)
            self.assertFalse(res["ok"])
            self.assertEqual(res["signoff_status"], "REJECTED")
            self.assertIn("visual_regression", res["checks"])


if __name__ == "__main__":
    unittest.main()
