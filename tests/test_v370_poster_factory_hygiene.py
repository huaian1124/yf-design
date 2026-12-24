"""yf-design v3.7.0 第二波单测：海报 5 模板工厂、多平台封面渲染、PSD 分层导出与技能卫生硬门禁。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from psd_tools import PSDImage

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
TOOLS = REPO / "tools"
for p in (SCRIPTS, TOOLS):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import poster_factory
import release


class V370PosterFactoryAndHygieneTests(unittest.TestCase):
    def test_four_poster_templates_pass_strict_aesthetic_and_grayscale(self) -> None:
        cases = [
            (
                "event-poster",
                {
                    "template": "event-poster",
                    "eyebrow": "秋季视觉排印论坛",
                    "title": "纸面秩序\n独立出版物设计展",
                    "subtitle": "聚焦中文字体排印、网格比例与印前工艺，邀请一线装帧设计师现场对谈。",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                    "brand": "青瓷工坊",
                    "brand_style": "hexagon",
                    "palette": "warm-editorial",
                },
            ),
            (
                "academic-poster",
                {
                    "template": "academic-poster",
                    "title": "基于多尺度时频注意力网络的非平稳微弱信号重构方法",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                    "palette": "cobalt-press",
                },
            ),
            (
                "product-launch",
                {
                    "template": "product-launch",
                    "title": "声场校准仪 S4\n桌面参考声学",
                    "brand": "声衡实验室",
                    "palette": "obsidian-brass",
                },
            ),
            (
                "recruit-poster",
                {
                    "template": "recruit-poster",
                    "title": "与我们共建\n开放视觉工具链",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                    "palette": "burgundy-folio",
                },
            ),
        ]
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for name, spec in cases:
                out_dir = root / name
                res = poster_factory.build_poster_package(
                    spec,
                    out_dir,
                    formats=("html", "png"),
                    strict_aesthetic=True,
                    audit_grayscale=True,
                )
                self.assertTrue(res["ok"], f"{name} failed: {res}")
                self.assertIsNotNone(res["grayscale_audit"])
                self.assertTrue(res["grayscale_audit"]["ok"], res["grayscale_audit"])
                self.assertGreaterEqual(res["grayscale_audit"]["min_span"], 110, res["grayscale_audit"])
                for r in res["renders"]:
                    self.assertTrue(r["aesthetic"]["ok"], r)
                    self.assertEqual(r["aesthetic"]["blocking_issues"], [], r)
                if name == "event-poster":
                    src_html = Path(res["source_html"]).read_text(encoding="utf-8")
                    self.assertIn("data-yf-poster", src_html)
                    self.assertIn("data-yf-layer=", src_html)
                    self.assertIn("data-yf-edit=", src_html)
                    self.assertNotIn("<?xml", src_html)
                    self.assertGreaterEqual(src_html.count("<svg"), 2)

    def test_social_cover_multi_platform_batch_render(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "social"
            res = poster_factory.build_poster_package(
                {
                    "template": "social-cover",
                    "eyebrow": "工程视觉专栏",
                    "title": "用容器查询与感知色板\n统一多端社媒封面",
                    "subtitle": "一份源稿同步输出公众号横幅、小红书竖图与开源仓库卡片。",
                    "palette": "celadon-craft",
                },
                out_dir,
                platforms=["wechat", "xiaohongshu", "github"],
                formats=("html", "png"),
                strict_aesthetic=True,
                audit_grayscale=True,
            )
            self.assertTrue(res["ok"], res)
            self.assertEqual(len(res["renders"]), 3)
            sizes = {r["platform"]: r["size"] for r in res["renders"]}
            self.assertEqual(
                sizes,
                {"wechat": "900x383", "xiaohongshu": "1080x1440", "github": "1280x640"},
            )
            for r in res["renders"]:
                self.assertTrue(r["aesthetic"]["ok"], r)
                self.assertEqual(r["aesthetic"]["blocking_issues"], [], r)
            self.assertTrue(res["grayscale_audit"]["ok"], res["grayscale_audit"])
            self.assertGreaterEqual(res["grayscale_audit"]["min_span"], 110)

    def test_event_poster_layered_psd_export(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / "psd-out"
            res = poster_factory.build_poster_package(
                {
                    "template": "event-poster",
                    "title": "平面秩序\n秋季设计工作坊",
                    "qr_url": "https://github.com/huaian1124/yf-design",
                    "brand": "清韵出版",
                    "palette": "warm-editorial",
                },
                out_dir,
                sizes=["800x1000"],
                formats=("png", "psd"),
                strict_aesthetic=True,
            )
            self.assertTrue(res["ok"], res)
            psd_paths = [Path(p) for p in res["outputs"] if p.endswith(".psd")]
            self.assertEqual(len(psd_paths), 1)
            self.assertTrue(psd_paths[0].is_file())
            psd = PSDImage.open(psd_paths[0])
            self.assertEqual((psd.width, psd.height), (800, 1000))
            self.assertGreaterEqual(len(list(psd)), 3)

    def test_release_skill_hygiene_api_and_cli(self) -> None:
        hygiene = release.audit_skill_hygiene()
        self.assertTrue(hygiene["ok"], hygiene)
        self.assertEqual(hygiene["broken_links"], [])
        self.assertEqual(hygiene["missing_scripts"], [])
        self.assertEqual(hygiene["skill_md_limit"], 50)
        self.assertLessEqual(hygiene["skill_md_lines"], 50)
        self.assertGreater(hygiene["est_total_tokens"], 0)
        for ref in hygiene["references"]:
            self.assertLessEqual(ref["lines"], 90, ref)
            self.assertIn("est_tokens", ref)

        compat = release.audit_context_budget()
        self.assertTrue(compat["ok"], compat)
        self.assertEqual(compat["skill_md_limit"], 50)
        self.assertEqual(compat["reference_count"], len(compat["references"]))

        proc = subprocess.run(
            [sys.executable, "-X", "utf8", str(REPO / "tools" / "release.py"), "--hygiene-only"],
            cwd=str(REPO),
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        payload = json.loads(proc.stdout)
        self.assertTrue(payload["ok"], payload)
        self.assertEqual(payload["broken_links"], [])
        self.assertEqual(payload["missing_scripts"], [])


if __name__ == "__main__":
    unittest.main()
