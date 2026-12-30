"""yf-design v5.36.0 零猜错调用契约层测试（_spec_schema + yf_design CLI 内建入口）。"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _spec_schema
import latex_builder
import viz_editorial
import yf_design


class TestV5360SpecSchema(unittest.TestCase):
    def test_01_all_six_targets_schema_and_example_complete(self) -> None:
        core_six = ("latex", "pdf", "docx", "editorial-chart", "figure", "bundle")
        for core_t in core_six:
            self.assertIn(core_t, _spec_schema.SUPPORTED_TARGETS)
        for target in _spec_schema.SUPPORTED_TARGETS:
            schema = _spec_schema.get_spec_schema(target)
            for key in ("target", "summary", "required_fields", "optional_fields", "aliases", "nested_schemas", "notes"):
                self.assertIn(key, schema, f"{target} schema 缺少 {key}")
            example = _spec_schema.get_spec_example(target)
            self.assertIsInstance(example, dict)
            res = _spec_schema.normalize_and_validate_spec(target, example)
            self.assertTrue(res["ok"], f"{target} 黄金样例校验失败：{res['errors']}")
            self.assertEqual(res["aliases_applied"], [])

    def test_02_golden_examples_run_directly_in_engines(self) -> None:
        # editorial-chart 黄金样例直接送入 render_editorial_svg
        chart_spec = _spec_schema.get_spec_example("editorial-chart")
        svg_res = viz_editorial.render_editorial_svg(chart_spec)
        self.assertIn("<svg", svg_res["svg"])
        self.assertEqual(svg_res["chart_type"], "story_line")

        # latex 黄金样例直接送入 generate_latex_project
        latex_spec = _spec_schema.get_spec_example("latex")
        with tempfile.TemporaryDirectory(prefix="yf-v5360-latex-") as td:
            out_dir = Path(td)
            gen_res = latex_builder.generate_latex_project(latex_spec, out_dir)
            self.assertTrue((out_dir / "main.tex").is_file())
            self.assertTrue((out_dir / "references.bib").is_file())
            self.assertTrue((out_dir / "yf-colors.tex").is_file())
            self.assertIn("tex", gen_res)

    def test_03_non_destructive_alias_normalization_paper_and_conflicts(self) -> None:
        raw = {
            "title": "测试论文",
            "author": "王五",
            "refs": [{"key": "r1", "title": "Ref 1", "year": 2024}],
            "sections": [
                {
                    "title": "第一章",
                    "equations": [{"tex": "E = mc^2"}],
                    "tables": [{"columns": ["A", "B"], "rows": [[1, 2]]}],
                    "subsections": [
                        {
                            "heading": "保留标准标题",
                            "title": "不应覆盖的别名标题",
                            "equations": [{"latex": "a^2 + b^2 = c^2"}],
                        },
                    ],
                },
            ],
        }
        snapshot = copy.deepcopy(raw)
        res = _spec_schema.normalize_and_validate_spec("latex", raw)
        # 绝不原地篡改入参
        self.assertEqual(raw, snapshot)
        self.assertTrue(res["ok"])
        norm = res["normalized"]
        self.assertEqual(norm["authors"], ["王五"])
        self.assertEqual(norm["references"][0]["key"], "r1")
        sec0 = norm["sections"][0]
        self.assertEqual(sec0["heading"], "第一章")
        self.assertEqual(sec0["equations"][0]["expr"], "E = mc^2")
        self.assertEqual(sec0["tables"][0]["headers"], ["A", "B"])
        sub0 = sec0["subsections"][0]
        # heading 与 title 同时存在时必须保留 heading 不覆盖
        self.assertEqual(sub0["heading"], "保留标准标题")
        self.assertEqual(sub0["equations"][0]["expr"], "a^2 + b^2 = c^2")
        self.assertGreaterEqual(len(res["aliases_applied"]), 6)
        self.assertTrue(any("→" in w for w in res["warnings"]))

    def test_04_alias_normalization_chart_figure_bundle(self) -> None:
        chart_res = _spec_schema.normalize_and_validate_spec(
            "editorial-chart",
            {
                "chart_type": "story_line",
                "x_labels": ["2024", "2025"],
                "data": [{"name": "A", "values": [1, 2]}],
            },
        )
        self.assertTrue(chart_res["ok"])
        self.assertEqual(chart_res["normalized"]["type"], "story_line")
        self.assertEqual(chart_res["normalized"]["x"], ["2024", "2025"])
        self.assertEqual(len(chart_res["normalized"]["series"]), 1)

        fig_res = _spec_schema.normalize_and_validate_spec(
            "figure",
            {"subpanels": [{"chart_type": "line", "x": [1, 2]}]},
        )
        self.assertTrue(fig_res["ok"])
        self.assertEqual(fig_res["normalized"]["panels"][0]["type"], "line")

        bundle_res = _spec_schema.normalize_and_validate_spec("bundle", {"name": "demo-proj"})
        self.assertTrue(bundle_res["ok"])
        self.assertEqual(bundle_res["normalized"]["project"]["name"], "demo-proj")

    def test_05_unknown_fields_did_you_mean_and_missing_required(self) -> None:
        res = _spec_schema.normalize_and_validate_spec(
            "latex",
            {"tittel": "拼写错误", "sections": []},
        )
        self.assertFalse(res["ok"])
        self.assertTrue(any("title" in e for e in res["errors"]))
        self.assertTrue(any("sections" in e for e in res["errors"]))
        self.assertTrue(any("did you mean 'title'" in w for w in res["warnings"]))

        strict_res = _spec_schema.normalize_and_validate_spec(
            "bundle",
            {"project": {"name": "ok"}, "barnd": {}},
            strict=True,
        )
        self.assertFalse(strict_res["ok"])
        self.assertTrue(any("did you mean 'brand'" in e for e in strict_res["errors"]))

    def test_06_cli_schema_example_validate_without_psd_tools(self) -> None:
        cli = SCRIPTS / "yf_design.py"
        with tempfile.TemporaryDirectory(prefix="yf-v5360-cli-") as td:
            blocker_dir = Path(td)
            (blocker_dir / "psd_tools.py").write_text(
                "raise ModuleNotFoundError(\"No module named 'psd_tools' (simulated)\")\n",
                encoding="utf-8",
            )
            env = dict(os.environ)
            prev_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = str(blocker_dir) + (os.pathsep + prev_pp if prev_pp else "")

            # --schema list
            p_list = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), "--schema", "list"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(p_list.returncode, 0, p_list.stderr)
            self.assertIn("latex", json.loads(p_list.stdout)["supported_targets"])

            # --schema latex
            p_schema = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), "--schema", "latex"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(p_schema.returncode, 0, p_schema.stderr)
            self.assertEqual(json.loads(p_schema.stdout)["target"], "latex")

            # --example editorial-chart
            p_ex = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), "--example", "editorial-chart"],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(p_ex.returncode, 0, p_ex.stderr)
            self.assertEqual(json.loads(p_ex.stdout)["type"], "story_line")

            # --validate latex <tmp.json>
            tmp_json = blocker_dir / "latex_spec.json"
            tmp_json.write_text(
                json.dumps(_spec_schema.get_spec_example("latex"), ensure_ascii=False),
                encoding="utf-8",
            )
            p_val = subprocess.run(
                [sys.executable, "-X", "utf8", str(cli), "--validate", "latex", str(tmp_json)],
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(p_val.returncode, 0, p_val.stderr)
            self.assertTrue(json.loads(p_val.stdout)["ok"])

        # 确认 COMMAND_GROUPS 仍为精确 39 项
        all_cmds = [cmd for _, items in yf_design.COMMAND_GROUPS for cmd, _, _ in items]
        self.assertEqual(len(all_cmds), 39)
        self.assertIn("--schema", yf_design.format_help())


if __name__ == "__main__":
    unittest.main()
