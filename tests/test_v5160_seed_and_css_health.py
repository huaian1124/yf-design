"""yf-design v5.16.0 M1 验收测试：单种子动态 OKLCH 主题引擎 + CSS 设计系统健康度与令牌熵审计器。"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import palette
import ui_audit


def _collect_all_theme_hexes(theme: dict) -> list[str]:
    """收集动态种子主题字典中所有生成的十六进制色值。"""
    hexes: list[str] = []
    for k in ("bg", "surface", "ink", "accent", "secondary", "tertiary", "shadow_tint"):
        if isinstance(theme.get(k), str) and theme[k].startswith("#"):
            hexes.append(theme[k])
    for map_key in ("accent_scale", "secondary_scale", "tertiary_scale", "neutral_scale", "surfaces", "semantic"):
        mapping = theme.get(map_key) or {}
        if isinstance(mapping, dict):
            for v in mapping.values():
                if isinstance(v, str) and v.startswith("#"):
                    hexes.append(v)
    for item in theme.get("series") or []:
        if isinstance(item, str) and item.startswith("#"):
            hexes.append(item)
    return hexes


class V5160SeedAndCssHealthTests(unittest.TestCase):
    def test_01_generate_theme_from_seed_all_schemes_and_polarities(self) -> None:
        """测试 1：4 种 scheme × light/dark 共 8 组合零 Tailwind、WCAG/APCA 达标、红绿盲 pass/fail ΔE >= 12.0。"""
        self.assertEqual(
            palette.SEED_SCHEMES,
            ("tonal", "analogous", "split-complementary", "monochrome"),
        )

        # 非法参数校验
        with self.assertRaises(ValueError):
            palette.generate_theme_from_seed("not-a-color")
        with self.assertRaises(ValueError):
            palette.generate_theme_from_seed("#2B5B4E", scheme="unknown-scheme")
        with self.assertRaises(ValueError):
            palette.generate_theme_from_seed("#2B5B4E", polarity="sepia")

        for scheme in palette.SEED_SCHEMES:
            for polarity in ("light", "dark"):
                theme = palette.generate_theme_from_seed(
                    "#2B5B4E",
                    scheme=scheme,
                    polarity=polarity,
                    target_body_lc=75.0,
                )
                # 核心键与扩展键完整性
                for key in (
                    "name", "polarity", "bg", "surface", "ink", "accent",
                    "accent_scale", "neutral_scale", "semantic", "series",
                    "seed_hex", "scheme", "secondary", "tertiary",
                    "secondary_scale", "tertiary_scale",
                    "apca_body_lc", "wcag_body_ratio", "cvd_audit",
                ):
                    self.assertIn(key, theme, f"{scheme}/{polarity} 缺少键 {key}")

                self.assertEqual(len(theme["accent_scale"]), 10)
                self.assertEqual(len(theme["secondary_scale"]), 10)
                self.assertEqual(len(theme["tertiary_scale"]), 10)

                # 零 Tailwind 泄漏
                all_hexes = _collect_all_theme_hexes(theme)
                tw_hits = palette.detect_tailwind_hexes(all_hexes)
                self.assertEqual(tw_hits, [], f"{scheme}/{polarity} 命中 Tailwind 默认色：{tw_hits}")

                # 正文与次要文本对比度（同时校验 bg 与 surface）
                for surface_bg in (theme["bg"], theme["surface"]):
                    body_wcag = palette.check_wcag_contrast(theme["ink"], surface_bg)
                    self.assertGreaterEqual(
                        body_wcag["ratio"], 4.5, f"{scheme}/{polarity} 正文 WCAG 不足：{body_wcag}"
                    )
                    body_lc = abs(palette.apca_contrast(theme["ink"], surface_bg))
                    self.assertGreaterEqual(
                        body_lc, 75.0, f"{scheme}/{polarity} 正文 APCA |Lc|={body_lc} < 75"
                    )

                    sec_wcag = palette.check_wcag_contrast(theme["semantic"]["text_secondary"], surface_bg)
                    self.assertGreaterEqual(
                        sec_wcag["ratio"], 4.5, f"{scheme}/{polarity} 次要文本 WCAG 不足：{sec_wcag}"
                    )
                    sec_lc = abs(palette.apca_contrast(theme["semantic"]["text_secondary"], surface_bg))
                    self.assertGreaterEqual(
                        sec_lc, 60.0, f"{scheme}/{polarity} 次要文本 APCA |Lc|={sec_lc} < 60"
                    )

                # 主强调色对 bg 满足 WCAG >= 4.5:1
                acc_wcag = palette.check_wcag_contrast(theme["accent"], theme["bg"])
                self.assertGreaterEqual(
                    acc_wcag["ratio"], 4.5, f"{scheme}/{polarity} 主强调色 WCAG 不足：{acc_wcag}"
                )

                # 红盲/绿盲下 pass 与 fail ΔE >= 12.0
                pass_hex = theme["semantic"]["pass"]
                fail_hex = theme["semantic"]["fail"]
                for cvd_mode in ("protanopia", "deuteranopia"):
                    de = palette.delta_e_lab(
                        palette.simulate_cvd(pass_hex, cvd_mode),
                        palette.simulate_cvd(fail_hex, cvd_mode),
                    )
                    self.assertGreaterEqual(
                        de, 12.0,
                        f"{scheme}/{polarity} 在 {cvd_mode} 下 pass({pass_hex})/fail({fail_hex}) ΔE={de} < 12.0",
                    )

    def test_02_extreme_light_and_dark_seeds_binary_search_safety(self) -> None:
        """测试 2：极端亮色（#FFF4A3）与极端暗色（#120A1E）在双极性下均通过二分反推生成可读安全色板。"""
        for seed in ("#FFF4A3", "#120A1E", "#FAF", "#050505"):
            for polarity in ("light", "dark"):
                theme = palette.generate_theme_from_seed(seed, scheme="tonal", polarity=polarity)
                self.assertEqual(palette.detect_tailwind_hexes(_collect_all_theme_hexes(theme)), [])
                self.assertGreaterEqual(
                    palette.check_wcag_contrast(theme["ink"], theme["bg"])["ratio"], 4.5
                )
                self.assertGreaterEqual(abs(palette.apca_contrast(theme["ink"], theme["bg"])), 75.0)
                self.assertGreaterEqual(
                    palette.check_wcag_contrast(theme["accent"], theme["bg"])["ratio"], 4.5
                )
                self.assertGreaterEqual(
                    palette.check_wcag_contrast(theme["semantic"]["text_secondary"], theme["surface"])["ratio"], 4.5
                )

    def test_03_resolve_theme_seed_passthrough_and_curated_compatibility(self) -> None:
        """测试 3：resolve_theme(seed_hex=...) 无缝透传且不破坏原有 10 套固定色板。"""
        seed_theme = palette.resolve_theme(seed_hex="#2B5B4E", scheme="analogous", polarity="light")
        self.assertIsNotNone(seed_theme)
        assert seed_theme is not None
        self.assertEqual(seed_theme["seed_hex"], "#2B5B4E")
        self.assertEqual(seed_theme["scheme"], "analogous")
        self.assertIn("fonts", seed_theme)
        self.assertIn("secondary_scale", seed_theme)

        # 验证原有 10 套固定色板 100% 零回归
        self.assertEqual(len(palette.ALL_PALETTES), 10)
        for name, spec in palette.ALL_PALETTES.items():
            fixed = palette.resolve_theme(palette_name=name)
            self.assertIsNotNone(fixed)
            assert fixed is not None
            self.assertEqual(fixed["palette_name"], name)
            self.assertEqual(fixed["polarity"], spec["polarity"])
            self.assertEqual(fixed["bg"].upper(), spec["bg"].upper())
            self.assertEqual(fixed["accent"].upper(), spec["accent"].upper())

        # 无参数时继续返回 None
        self.assertIsNone(palette.resolve_theme())

    def test_04_palette_cli_seed_split_complementary_cvd_json(self) -> None:
        """测试 4：CLI palette.py --seed #2B5B4E --scheme split-complementary --cvd --json 端到端验证。"""
        proc = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "palette.py"),
                "--seed", "#2B5B4E",
                "--scheme", "split-complementary",
                "--cvd",
                "--json",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        data = json.loads(proc.stdout)
        self.assertEqual(data["seed_hex"], "#2B5B4E")
        self.assertEqual(data["scheme"], "split-complementary")
        self.assertGreaterEqual(abs(data["apca_body_lc"]), 75.0)
        self.assertGreaterEqual(data["wcag_body_ratio"], 4.5)
        self.assertIn("cvd_audit", data)
        for mode in palette.CVD_MODES:
            self.assertIn(mode, data["cvd_audit"]["modes"])
        self.assertEqual(palette.detect_tailwind_hexes(_collect_all_theme_hexes(data)), [])

    def test_05_audit_css_health_clean_tokenized_css(self) -> None:
        """测试 5：健康令牌化 CSS 获 grade in ('A','B')、health_score >= 85、零 undefined_vars、零 tailwind_leaks。"""
        clean_css = """
        /* Healthy tokenized design system */
        :root {
          --bg: #FAF8F3;
          --surface: #EAE3D5;
          --ink: #1D1916;
          --accent: #B84A27;
          --fs-body: 16px;
          --fs-heading: 24px;
          --space-md: 16px;
          --radius-card: 12px;
          --font-sans: 'Noto Sans SC', 'Segoe UI', sans-serif;
        }
        body {
          background: var(--bg);
          color: var(--ink);
          font-family: var(--font-sans);
          font-size: var(--fs-body);
          margin: 0;
        }
        .card {
          background: var(--surface);
          padding: var(--space-md);
          border-radius: var(--radius-card);
          z-index: 10;
        }
        .card-title {
          color: var(--accent);
          font-size: var(--fs-heading);
        }
        """
        with tempfile.TemporaryDirectory() as td:
            css_file = Path(td) / "clean.css"
            css_file.write_text(clean_css, encoding="utf-8")
            report = ui_audit.audit_css_health([css_file])
            self.assertEqual(report["files_scanned"], 1)
            self.assertIn(report["grade"], ("A", "B"), report)
            self.assertGreaterEqual(report["health_score"], 85.0, report)
            self.assertEqual(report["undefined_vars"], [])
            self.assertEqual(report["unused_vars"], [])
            self.assertEqual(report["tailwind_leaks"], [])
            self.assertEqual(report["near_duplicate_clusters"], [])
            self.assertEqual(report["important_count"], 0)

    def test_06_audit_css_health_spaghetti_css_detects_all_issues(self) -> None:
        """测试 6：失控面条 CSS 精准检出 3 组近似色簇、Tailwind 裸色、!important、z-index:99999、高特异性、未使用与未定义变量，且 health_score < 65。"""
        spaghetti_css = """
        :root {
          --used-color: #1F5E51;
          --dead-unused-token: #C05621;
        }
        /* Cluster 1: near-duplicate blues (also Tailwind leaks) */
        .btn-a { background: #2563EB !important; color: var(--used-color); padding: 13px; border-radius: 7px; font-size: 15px; }
        .btn-b { background: #2461E8; margin: 17px; font-size: 17px; }

        /* Cluster 2: near-duplicate slates */
        .panel-a { color: #334155 !important; padding: 11px; }
        .panel-b { color: #354357; margin: 19px; }

        /* Cluster 3: near-duplicate warm reds */
        .tag-a { border-color: #B84A27; padding: 9px; }
        .tag-b { border-color: #BA4C29; padding: 21px; }

        /* High specificity + magic z-index + undefined var without fallback */
        #app #nav .item > a {
          color: var(--missing-brand-ink);
          background: var(--missing-fallback-ok, #F6F2EA);
          z-index: 99999;
          font-size: 13px !important;
        }
        """
        with tempfile.TemporaryDirectory() as td:
            css_file = Path(td) / "spaghetti.css"
            css_file.write_text(spaghetti_css, encoding="utf-8")
            report = ui_audit.audit_css_health([css_file])

            self.assertLess(report["health_score"], 65.0, report)
            self.assertGreaterEqual(len(report["near_duplicate_clusters"]), 3, report["near_duplicate_clusters"])
            self.assertTrue(len(report["tailwind_leaks"]) >= 2, report["tailwind_leaks"])
            self.assertEqual(report["important_count"], 3)
            self.assertIn(99999, report["z_indices"])
            self.assertIn(99999, report["magic_z_indices"])
            self.assertEqual(report["max_specificity"], [2, 1, 1])
            self.assertIn("--dead-unused-token", report["unused_vars"])
            self.assertIn("--missing-brand-ink", report["undefined_vars"])
            # 有 fallback 的未定义变量不应误报
            self.assertNotIn("--missing-fallback-ok", report["undefined_vars"])

            issue_codes = {item["code"] for item in report["issues"]}
            for expected_code in (
                "css-near-duplicate-colors",
                "css-tailwind-leaks",
                "css-important-abuse",
                "css-z-index-chaos",
                "css-high-specificity",
                "css-undefined-vars",
                "css-unused-vars",
            ):
                self.assertIn(expected_code, issue_codes, f"缺少诊断码 {expected_code}: {issue_codes}")

    def test_07_audit_css_health_extract_dtcg_from_html_style(self) -> None:
        """测试 7：支持 .html 内嵌 <style> 块并反向抽取合法 W3C DTCG JSON（含 $type/$value 颜色与字号令牌）。"""
        html_doc = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <title>Embedded Style Test</title>
  <style>
    /* comment with #3B82F6 should be ignored */
    :root {
      --bg: #F6F2EA;
      --ink: #1D1916;
      --accent: #1F5E51;
    }
    body {
      background: var(--bg);
      color: var(--ink);
      font-size: 16px;
      padding: 24px;
    }
    h1 {
      color: var(--accent);
      font-size: 32px;
      border-radius: 12px;
    }
  </style>
</head>
<body><main><h1>Hello</h1></main></body>
</html>
"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            html_file = root / "page.html"
            html_file.write_text(html_doc, encoding="utf-8")
            out_tokens = root / "out" / "extracted.dtcg.json"

            report = ui_audit.audit_css_health([html_file], extract_tokens_out=out_tokens)
            # 注释中的 Tailwind 色应被剥离忽略
            self.assertEqual(report["tailwind_leaks"], [])
            self.assertEqual(report["extracted_tokens_path"], str(out_tokens))
            self.assertTrue(out_tokens.is_file())

            dtcg = json.loads(out_tokens.read_text(encoding="utf-8"))
            self.assertEqual(dtcg["color"]["$type"], "color")
            self.assertIn("color-1", dtcg["color"])
            self.assertEqual(dtcg["color"]["color-1"]["$type"], "color")
            self.assertTrue(dtcg["color"]["color-1"]["$value"].startswith("#"))

            fs_group = dtcg["typography"]["fontSize"]
            self.assertEqual(fs_group["$type"], "dimension")
            self.assertIn("size-1", fs_group)
            self.assertEqual(fs_group["size-1"]["$type"], "dimension")
            self.assertIn(fs_group["size-1"]["$value"], ("16px", "32px"))

    def test_08_ui_audit_cli_css_health_and_extract_tokens(self) -> None:
        """测试 8：CLI ui_audit.py <dir> --css-health --extract-tokens ... --json 端到端命令行验收。"""
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            styles_dir = root / "styles"
            styles_dir.mkdir()
            (styles_dir / "theme.css").write_text(
                ":root { --bg: #F4F3EF; --ink: #182130; --accent: #234B8E; }\n"
                "body { background: var(--bg); color: var(--ink); font-size: 16px; }\n"
                ".badge { color: var(--accent); padding: 8px 12px; border-radius: 6px; }\n",
                encoding="utf-8",
            )
            tokens_out = root / "tokens.dtcg.json"

            proc = subprocess.run(
                [
                    sys.executable,
                    str(SCRIPTS / "ui_audit.py"),
                    str(styles_dir),
                    "--css-health",
                    "--extract-tokens",
                    str(tokens_out),
                    "--json",
                ],
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertEqual(data["files_scanned"], 1)
            self.assertIn(data["grade"], ("A", "B"))
            self.assertEqual(data["extracted_tokens_path"], str(tokens_out))
            self.assertTrue(tokens_out.is_file())
            tokens_json = json.loads(tokens_out.read_text(encoding="utf-8"))
            self.assertIn("color", tokens_json)
            self.assertIn("typography", tokens_json)


if __name__ == "__main__":
    unittest.main()
