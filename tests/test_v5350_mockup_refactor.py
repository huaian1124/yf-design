"""yf-design v5.35.0 样机引擎子包拆分重构回归测试。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = ROOT / "yf-design" / "scripts"
MOCKUP_FILE = SCRIPTS_DIR / "mockup_engine.py"
SUBPKG_DIR = SCRIPTS_DIR / "_mockup_engine"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class TestV5350MockupRefactor(unittest.TestCase):
    """验证 mockup_engine.py 薄门面行数预算、子包结构、符号重导出一致性与轻量导入契约。"""

    def test_01_facade_line_budget_and_subpackage_files(self) -> None:
        self.assertTrue(MOCKUP_FILE.is_file(), "缺少 yf-design/scripts/mockup_engine.py")
        lines = MOCKUP_FILE.read_text(encoding="utf-8").splitlines()
        self.assertLessEqual(
            len(lines),
            450,
            f"mockup_engine.py 门面超出 450 行预算：当前 {len(lines)} 行",
        )
        expected_files = [
            "__init__.py",
            "barcode.py",
            "studio_3d.py",
            "dieline.py",
            "pattern.py",
        ]
        for fname in expected_files:
            self.assertTrue(
                (SUBPKG_DIR / fname).is_file(),
                f"缺少子包模块文件：_mockup_engine/{fname}",
            )

    def test_02_symbol_reexport_identity(self) -> None:
        import mockup_engine as me
        import _mockup_engine.barcode as me_barcode
        import _mockup_engine.dieline as me_dieline
        import _mockup_engine.pattern as me_pattern
        import _mockup_engine.studio_3d as me_studio

        self.assertIs(me.BARCODE_SYMBOLOGIES, me_barcode.BARCODE_SYMBOLOGIES)
        self.assertIs(me._CODE128_PATTERNS, me_barcode._CODE128_PATTERNS)
        self.assertIs(me.compute_ean13_check_digit, me_barcode.compute_ean13_check_digit)
        self.assertIs(me.generate_barcode_svg, me_barcode.generate_barcode_svg)

        self.assertIs(me.MOCKUP_SCENES, me_studio.MOCKUP_SCENES)
        self.assertIs(me.render_mockup, me_studio.render_mockup)

        self.assertIs(me.DIELINE_TYPES, me_dieline.DIELINE_TYPES)
        self.assertIs(me.build_packaging_dieline, me_dieline.build_packaging_dieline)

        self.assertIs(me.PATTERN_STYLES, me_pattern.PATTERN_STYLES)
        self.assertIs(me.generate_seamless_pattern, me_pattern.generate_seamless_pattern)

    def test_03_ast_no_forbidden_or_heavy_imports(self) -> None:
        forbidden = {"psd_tools", "poster", "thesis_audit"}
        targets = [MOCKUP_FILE] + sorted(SUBPKG_DIR.glob("*.py"))
        for path in targets:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertNotIn(top, forbidden, f"{path.name} 禁止导入 {top}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertNotIn(top, forbidden, f"{path.name} 禁止导入 {top}")

    def test_04_cli_help_and_list_json(self) -> None:
        proc_help = subprocess.run(
            [sys.executable, str(MOCKUP_FILE), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_help.returncode, 0, proc_help.stderr)

        proc_list = subprocess.run(
            [sys.executable, str(MOCKUP_FILE), "list", "--json"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc_list.returncode, 0, proc_list.stderr)
        payload = json.loads(proc_list.stdout)
        self.assertTrue(payload["ok"])
        self.assertEqual(len(payload["mockup_scenes"]), 7)
        self.assertEqual(len(payload["dieline_types"]), 5)
        self.assertEqual(len(payload["barcode_symbologies"]), 2)
        self.assertEqual(len(payload["pattern_styles"]), 4)

    def test_05_barcode_dieline_pattern_regressions(self) -> None:
        import mockup_engine as me

        # 条形码校验位与 SVG 生成
        check = me.compute_ean13_check_digit("690123456789")
        self.assertEqual(len(check), 1)
        self.assertEqual(len(me._CODE128_PATTERNS), 107)
        self.assertEqual(me._CODE128_PATTERNS[106], (2, 3, 3, 1, 1, 1, 2))

        bc_ean = me.generate_barcode_svg("690123456789", symbology="ean13")
        self.assertTrue(bc_ean["ok"])
        self.assertEqual(bc_ean["modules"], 95)
        self.assertIn("<svg", bc_ean["svg"])

        bc_128 = me.generate_barcode_svg("YF-2026", symbology="code128")
        self.assertTrue(bc_128["ok"])
        self.assertIn("<svg", bc_128["svg"])

        # 刀版图 SVG 生成（不依赖 Playwright/Chromium）
        with tempfile.TemporaryDirectory() as tmp:
            die_res = me.build_packaging_dieline("tuck-box", tmp, export_pdf=False)
            self.assertTrue(die_res["ok"])
            svg_path = Path(die_res["svg"])
            self.assertTrue(svg_path.is_file())
            self.assertIn("layer-cut", svg_path.read_text(encoding="utf-8"))

        # 底纹样式与纯 SVG 构造辅助函数
        self.assertEqual(len(me.PATTERN_STYLES), 4)
        _, tokens = me._resolve_pattern_tokens("celadon-craft")
        inner = me._build_celadon_wave_pattern_inner(256, 1.0, 42, tokens)
        self.assertIn("<circle", inner)


if __name__ == "__main__":
    unittest.main()
