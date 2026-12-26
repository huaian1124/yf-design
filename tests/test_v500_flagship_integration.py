"""yf-design v5.0.0 M2 旗舰架构解耦与端到端集成验收测试（10 项核心断言）。"""
from __future__ import annotations

import ast
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import warnings

import numpy as np
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _common  # noqa: E402
import aesthetic_audit  # noqa: E402
import figure_composer  # noqa: E402
import palette  # noqa: E402
import pdf_builder  # noqa: E402
import poster  # noqa: E402
import project_bundle  # noqa: E402
import review_board  # noqa: E402
import setup_runtime  # noqa: E402
import ui_audit  # noqa: E402
import yf_design  # noqa: E402


def _collect_imported_modules(py_path: Path) -> set[str]:
    """解析脚本 AST，收集所有顶层及函数内 import / from-import 的根模块名。"""
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    return imported


def _make_contrast_image(path: Path, size: tuple[int, int]) -> Path:
    """生成具有清晰明暗层次（SPAN >= 180）的测试 PNG 图像。"""
    w, h = size
    img = Image.new("RGB", (w, h), (242, 240, 234))
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, w, max(20, h // 5)], fill=(20, 26, 36))
    draw.rectangle([w // 8, h // 3, w * 7 // 8, h * 2 // 3], fill=(42, 92, 130))
    draw.ellipse([w // 5, h * 3 // 4, w * 4 // 5, min(h - 10, h * 9 // 10)], fill=(184, 74, 39))
    img.save(path, format="PNG")
    return path


class V500FlagshipIntegrationTests(unittest.TestCase):
    def test_common_zero_heavy_imports_and_primitives(self) -> None:
        """1. 验证 _common.py 零顶层重依赖及核心纯标准库原语。"""
        probe_code = (
            "import json, sys; "
            f"sys.path.insert(0, {str(SCRIPTS)!r}); "
            "import _common; "
            "heavy = ['playwright', 'pymupdf', 'fitz', 'matplotlib', 'PIL', 'docx']; "
            "loaded = [m for m in heavy if m in sys.modules]; "
            "print(json.dumps({'version': _common.VERSION, 'loaded': loaded}))"
        )
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-c", probe_code],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=True,
        )
        info = json.loads(proc.stdout.strip())
        ver_tuple = tuple(int(p) for p in info["version"].split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (5, 0, 0))
        self.assertEqual(info["loaded"], [], f"_common 拉入了重依赖：{info['loaded']}")

        self.assertEqual(_common.VERSION, info["version"])
        self.assertTrue(_common.has_cjk("复旦大学论文排版"))
        self.assertTrue(_common.has_cjk("测试，全角标点"))
        self.assertFalse(_common.has_cjk("Hello yf-design 5.0.0"))
        self.assertFalse(_common.has_cjk(""))
        self.assertFalse(_common.has_cjk(None))

        with tempfile.TemporaryDirectory(prefix="yf-common-") as td:
            json_path = Path(td) / "sub" / "meta.json"
            payload = {"version": _common.VERSION, "title": "纯标准库基石", "items": [1, 2, 3]}
            written = _common.write_json(json_path, payload)
            self.assertEqual(written, json_path)
            self.assertTrue(json_path.is_file())
            self.assertEqual(_common.read_json(json_path), payload)

            # 验证 utf-8-sig BOM 兼容读取
            bom_path = Path(td) / "bom.json"
            bom_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8-sig")
            self.assertEqual(_common.read_json(bom_path), payload)

        latin_font = _common.find_system_font(cjk=False)
        cjk_font = _common.find_system_font(cjk=True)
        for font_p in (latin_font, cjk_font):
            if font_p is not None:
                self.assertIsInstance(font_p, Path)
                self.assertTrue(font_p.is_file())

    def test_palette_shared_contrast_and_mode_vars_decoupled(self) -> None:
        """2. 验证 palette 共享对比度/双模式变量 API 及跨脚本倒挂依赖彻底解除。"""
        # 对比度保证与零 Tailwind
        light_fg = palette.ensure_contrast("#9A9A9A", "#FAF9F6", dark_bg=False, min_ratio=4.85)
        self.assertGreaterEqual(
            palette.contrast_ratio(palette.parse_hex(light_fg), palette.parse_hex("#FAF9F6")),
            4.85,
        )
        self.assertEqual(palette.detect_tailwind_hexes([light_fg]), [])

        dark_fg = palette.ensure_contrast_all(
            "#555555",
            ("#13161B", "#1E2228", "#272C33"),
            dark_bg=True,
            min_ratio=4.85,
        )
        for bg in ("#13161B", "#1E2228", "#272C33"):
            self.assertGreaterEqual(
                palette.contrast_ratio(palette.parse_hex(dark_fg), palette.parse_hex(bg)),
                4.85,
            )

        # 浅/深双模式完整令牌集
        tokens = palette.build_semantic_tokens("#1F5E51")
        for is_dark, mode_key in ((False, "light"), (True, "dark")):
            mv = palette.build_mode_vars(tokens[mode_key], is_dark=is_dark)
            for req_key in (
                "--bg", "--surface", "--surface-alt", "--fg", "--fg-sec", "--fg-muted",
                "--accent", "--accent-btn-bg", "--accent-btn-fg", "--border", "--border-strong",
                "--focus-ring", "--pass-bg", "--pass-fg", "--warn-bg", "--warn-fg",
                "--fail-bg", "--fail-fg", "--info-bg", "--info-fg", "--shadow",
            ):
                self.assertIn(req_key, mv, f"{mode_key} 缺少令牌 {req_key}")
            for surf_key in ("--bg", "--surface", "--surface-alt"):
                ratio = palette.contrast_ratio(palette.parse_hex(mv["--fg"]), palette.parse_hex(mv[surf_key]))
                self.assertGreaterEqual(ratio, 7.0, f"{mode_key} --fg vs {surf_key} 对比度不足：{ratio}")

        # 兼容符号绑定
        self.assertIs(review_board._ensure_contrast, palette.ensure_contrast)
        self.assertIs(review_board._ensure_contrast_all, palette.ensure_contrast_all)
        self.assertIs(review_board._build_mode_vars, palette.build_mode_vars)
        self.assertIs(poster.open_browser, _common.open_browser)

        # AST 依赖解耦核验
        bg_imports = _collect_imported_modules(SCRIPTS / "brand_guide.py")
        self.assertNotIn("thesis_audit", bg_imports, "brand_guide.py 仍倒挂导入 thesis_audit")
        self.assertNotIn("poster", bg_imports, "brand_guide.py 仍倒挂导入 poster")

        for script_name in ("academic_poster.py", "pdf_builder.py", "ui_audit.py"):
            mods = _collect_imported_modules(SCRIPTS / script_name)
            self.assertNotIn("poster", mods, f"{script_name} 仍依赖 poster")

    def test_doctor_v500_full_matrix_and_tectonic_cache(self) -> None:
        """3. 验证 setup_runtime.run_doctor() v5.0.0 全矩阵（16 项能力、依赖与 Tectonic 缓存字段）。"""
        report = setup_runtime.run_doctor(REPO)
        self.assertEqual(report["version"], _common.VERSION)
        for pkg in ("numpy", "scipy", "networkx"):
            self.assertIn(pkg, report["packages"], f"doctor packages 缺少 {pkg}")

        expected_caps = {
            "poster_2k_psd",
            "docx_omml",
            "xlsx_tables",
            "pdf_publish",
            "latex_compile",
            "scientific_figures",
            "ui_render_audit",
            "cutout_psd",
            "ai_api",
            "stats_engine",
            "diagram_layout",
            "figure_composer",
            "academic_poster",
            "brand_guide",
            "thesis_audit_fix",
            "project_bundle",
        }
        self.assertEqual(set(report["capabilities"].keys()), expected_caps)
        self.assertEqual(len(report["capabilities"]), 16)

        tec = report["binaries"]["tectonic"]
        self.assertIn("cache_dir", tec)
        self.assertIn("cache_ready", tec)
        self.assertIsInstance(tec["cache_ready"], bool)
        self.assertEqual(set(report["env"].keys()), {"GEMINI_API_KEY_configured"})

    def test_aesthetic_audit_narrow_and_cjk_overview_no_clip(self) -> None:
        """4. 验证极窄长图与中文文件名生成双层顶栏 overview-aesthetic.png 宽度充足无裁切。"""
        with tempfile.TemporaryDirectory(prefix="yf-audit-narrow-") as td:
            root = Path(td)
            narrow_p = _make_contrast_image(root / "narrow_mobile_320x2000.png", (320, 2000))
            cjk_p = _make_contrast_image(root / "测试页面_对比.png", (800, 1600))
            out_sheet = root / "overview-aesthetic.png"

            res = aesthetic_audit.audit_targets([narrow_p, cjk_p], out_sheet=out_sheet)
            self.assertTrue(out_sheet.is_file() and out_sheet.stat().st_size > 1000)
            self.assertEqual(res["count"], 2)
            self.assertEqual(Path(res["compare_sheet"]).resolve(), out_sheet.resolve())

            with Image.open(out_sheet) as sheet_im:
                sw, sh = sheet_im.size
            # 800x1600 缩至 h=540 后 tw=270，双图并排宽 270*2+24=564；含双层标头与左右 pad 后画布应足够宽不裁切
            self.assertGreaterEqual(sw, 564 + 48, f"画布过窄可能导致标头裁切：width={sw}")
            # 2 行 × (thumb_h=540 + label_h=54 + pad=24) + pad=24 = 1260
            self.assertEqual(sh, 24 + 2 * (540 + 54 + 24))

    def test_all_29_subcommands_help_and_version_contract(self) -> None:
        """5. 验证 yf_design v5.0.0 版本契约、28 条路由 + builtin showcase 共 29 项子命令与 --help 输出。"""
        ver_tuple = tuple(int(p) for p in yf_design.VERSION.split(".")[:3])
        self.assertGreaterEqual(ver_tuple, (5, 0, 0))
        self.assertEqual(yf_design.VERSION, _common.VERSION)
        self.assertGreaterEqual(len(yf_design.ROUTES), 28)

        all_cmds = [cmd for _, items in yf_design.COMMAND_GROUPS for cmd, _, _ in items]
        self.assertGreaterEqual(len(all_cmds), 29)
        self.assertIn("showcase", all_cmds)

        cli = SCRIPTS / "yf_design.py"
        proc_ver = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=True,
        )
        self.assertEqual(proc_ver.stdout.strip(), f"yf-design {_common.VERSION}")

        proc_help = subprocess.run(
            [sys.executable, "-X", "utf8", str(cli), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
            check=True,
        )
        help_out = proc_help.stdout
        self.assertIn("-V | --version", help_out)
        self.assertIn("bundle init|validate|run", help_out)
        for cmd in all_cmds:
            self.assertIn(cmd, help_out, f"--help 输出缺少子命令 {cmd}")

    def test_standalone_refactored_scripts_cli_help(self) -> None:
        """6. 验证重精炼后的 7 个核心脚本各自独立运行 --help 均返回 exit=0。"""
        targets = (
            "poster.py",
            "pdf_builder.py",
            "academic_poster.py",
            "ui_audit.py",
            "brand_guide.py",
            "review_board.py",
            "project_bundle.py",
        )
        for name in targets:
            script = SCRIPTS / name
            proc = subprocess.run(
                [sys.executable, "-X", "utf8", str(script), "--help"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=20,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"{name} --help 失败 (rc={proc.returncode})\nSTDERR:\n{proc.stderr}",
            )
            self.assertTrue(proc.stdout.strip(), f"{name} --help 无输出")

    def test_review_board_wbr_soft_breaks_and_ui_audit(self) -> None:
        """7. 验证 review_board 标题 <wbr> 软断点（属性纯文本无 <wbr>）、透明图棋盘格与 ui_audit 0 Error/0 Warning。"""
        with tempfile.TemporaryDirectory(prefix="yf-rb-wbr-") as td:
            root = Path(td)
            (root / "graphical_abstract_elsevier.html").write_text(
                "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>GA</title></head>"
                "<body><h1>Graphical Abstract</h1></body></html>",
                encoding="utf-8",
            )
            (root / "logo-horizontal.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 96">'
                '<circle cx="48" cy="48" r="28" fill="#1F5E51"/>'
                '<text x="92" y="58" font-size="28" fill="#18221D">Celadon</text>'
                "</svg>",
                encoding="utf-8",
            )

            out_html = root / "review_board.html"
            res = review_board.build_review_board(
                root,
                out_html,
                title="yf-design v5.0.0 审阅看板",
                palette_name="celadon-craft",
            )
            self.assertTrue(res["ok"], res)
            html_text = out_html.read_text(encoding="utf-8")

            # 标题内含 <wbr> 软断点
            self.assertIn("graphical_<wbr>abstract_<wbr>elsevier.<wbr>html", html_text)
            self.assertIn("logo-<wbr>horizontal.<wbr>svg", html_text)
            # 属性保持纯转义文本不含 <wbr>
            self.assertIn('data-name="logo-horizontal.svg"', html_text)
            self.assertIn('alt="logo-horizontal.svg"', html_text)
            self.assertNotIn('data-name="logo-<wbr>', html_text)
            # 透明 SVG 使用浅色棋盘格底衬
            self.assertIn("thumb-checker-light", html_text)

            audit_res = ui_audit.audit_paths([out_html])
            self.assertTrue(audit_res["ok"], audit_res)
            self.assertEqual(audit_res["error_count"], 0, audit_res)
            self.assertEqual(audit_res["warning_count"], 0, audit_res)

    def test_zero_pillow_getdata_deprecation_warning(self) -> None:
        """8. 验证 figure_composer 缩放与比例尺自动反色检测路径零 Pillow getdata DeprecationWarning。"""
        with tempfile.TemporaryDirectory(prefix="yf-fc-warn-") as td:
            root = Path(td)
            dark_p = root / "dark_micro.png"
            bright_p = root / "bright_micro.png"
            Image.new("RGB", (800, 600), (14, 18, 24)).save(dark_p, format="PNG")
            Image.new("RGB", (800, 600), (244, 245, 247)).save(bright_p, format="PNG")

            spec = {
                "journal": "nature-double",
                "dpi": 300,
                "cols": 2,
                "panels": [
                    {
                        "path": str(dark_p),
                        "label": "a",
                        "title": "暗底荧光显微",
                        "scale_bar": {"um_per_px": 0.25, "length": 50, "unit": "µm", "color": "auto"},
                    },
                    {
                        "path": str(bright_p),
                        "label": "b",
                        "title": "亮底明场显微",
                        "scale_bar": {"um_per_px": 0.25, "length": 50, "unit": "µm", "color": "auto"},
                    },
                ],
            }
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                res = figure_composer.compose_figure(
                    spec,
                    root / "out_composite",
                    formats=("png",),
                    base_dir=root,
                )
            self.assertTrue(res["ok"], res)
            getdata_warns = [
                str(w.message)
                for w in caught
                if issubclass(w.category, DeprecationWarning) and "getdata" in str(w.message).lower()
            ]
            self.assertEqual(getdata_warns, [], f"检测到 Pillow getdata 弃用警告：{getdata_warns}")

    def test_v500_flagship_bundle_e2e_clinical_km_and_true_roman_pdf(self) -> None:
        """9. 端到端全栈旗舰 bundle：v4.7 临床 KM 生存图 + v4.8 复旦真罗马页码 PDF + 全 7 阶段 OK。"""
        pymupdf = _common.import_pymupdf()
        with tempfile.TemporaryDirectory(prefix="yf-v500-flagship-") as td:
            proj_dir = Path(td) / "flagship_proj"
            init_res = project_bundle.init_bundle_project(
                proj_dir,
                mode="full",
                title="基于单源出版与临床生存分析的智能科研交付系统研究",
                author="张明远",
                preset="cn-thesis-fudan",
                palette="academic-paper",
                brand_name="清禾临床实验室",
                as_yaml=False,
            )
            self.assertTrue(init_res["ok"], init_res)

            # 注入 v4.7 临床 Kaplan-Meier 生存曲线图规格
            rng = np.random.default_rng(2026)
            km_spec = {
                "type": "kaplan_meier",
                "title": "不同治疗方案患者总生存率 Kaplan-Meier 曲线",
                "xlabel": "随访时间 (月)",
                "ylabel": "生存概率",
                "figsize": [6.4, 5.0],
                "groups": [
                    {
                        "label": "标准治疗组",
                        "times": np.round(rng.exponential(9.0, 36), 2).tolist(),
                        "events": [1] * 28 + [0] * 8,
                    },
                    {
                        "label": "联合靶向组",
                        "times": np.round(rng.exponential(22.0, 36), 2).tolist(),
                        "events": [1] * 16 + [0] * 20,
                    },
                ],
            }
            km_spec_path = proj_dir / "figures" / "km_survival.chart.json"
            _common.write_json(km_spec_path, km_spec)

            cfg_path = proj_dir / "yf-project.json"
            cfg = _common.read_json(cfg_path)
            cfg.setdefault("figures", {}).setdefault("charts", []).append({
                "spec": "figures/km_survival.chart.json",
                "out_name": "km_survival",
                "formats": ["png", "pdf"],
                "dpi": 300,
            })
            _common.write_json(cfg_path, cfg)

            out_dir = proj_dir / "dist"
            manifest = project_bundle.run_bundle(
                proj_dir,
                out_dir=out_dir,
                skip_latex_compile=True,
            )
            self.assertTrue(manifest["ok"], manifest)

            manifest_file = out_dir / "bundle_manifest.json"
            self.assertTrue(manifest_file.is_file())
            disk_manifest = _common.read_json(manifest_file)
            step_status = {s["name"]: s["status"] for s in disk_manifest["steps"]}
            for stage in ("figures", "paper", "audit", "poster", "graphical_abstract", "brand", "review"):
                self.assertEqual(step_status.get(stage), "ok", f"阶段 {stage} 未通过：{disk_manifest['steps']}")

            artifacts = disk_manifest["artifacts"]
            for key in (
                "figure_km_survival_png",
                "figure_km_survival_pdf",
                "paper_pdf",
                "paper_docx",
                "paper_audit_html",
                "poster_pdf",
                "graphical_abstract_png",
                "brand_guidelines_pdf",
                "review_html",
            ):
                self.assertIn(key, artifacts, f"缺少旗舰产物 {key}")
                self.assertTrue(Path(artifacts[key]).is_file(), f"产物不存在：{artifacts[key]}")

            # PyMuPDF 核验复旦学位论文 PDF：封面零页码、前置页精确 "I" 起编、正文精确 "1" 起编
            paper_pdf = Path(artifacts["paper_pdf"])
            with pymupdf.open(str(paper_pdf)) as doc:
                self.assertGreaterEqual(len(doc), 4)
                footers: list[str] = []
                for idx, page in enumerate(doc, start=1):
                    full_txt = page.get_text("text")
                    self.assertNotIn("YF-PG-FRONT", full_txt, f"第 {idx} 页残留 YF-PG-FRONT")
                    self.assertNotIn("YF-PG-BODY", full_txt, f"第 {idx} 页残留 YF-PG-BODY")
                    clip = pymupdf.Rect(0, page.rect.height - 62.0, page.rect.width, page.rect.height)
                    footers.append(page.get_text("text", clip=clip).strip())

                # 封面（第 1 页）零页码
                self.assertEqual(footers[0], "", f"封面页不应出现页码：{footers}")
                # 找到首个非空前置页与正文页
                self.assertIn("I", footers, f"未检测到前置真罗马页码 I：{footers}")
                first_roman_idx = footers.index("I")
                self.assertGreaterEqual(first_roman_idx, 1)
                self.assertIn("1", footers, f"未检测到正文真阿拉伯页码 1：{footers}")
                first_body_idx = footers.index("1")
                self.assertGreater(first_body_idx, first_roman_idx)
                # 连续性校验：前置页 I, II, ...；正文页 1, 2, ...
                for offset, f_txt in enumerate(footers[first_roman_idx:first_body_idx], start=1):
                    self.assertEqual(f_txt, pdf_builder._int_to_roman(offset))
                for offset, b_txt in enumerate(footers[first_body_idx:], start=1):
                    self.assertEqual(b_txt, str(offset))

    def test_palette_format_hex_and_parse_hex_compat(self) -> None:
        """10. 验证 palette.parse_hex / _parse_hex / format_hex 边界行为与兼容性。"""
        self.assertEqual(palette.parse_hex("#1f4e79"), (31, 78, 121))
        self.assertEqual(palette.parse_hex("1F4E79"), (31, 78, 121))
        self.assertEqual(palette.parse_hex("#abc"), (170, 187, 204))
        self.assertEqual(palette.parse_hex("0f8"), (0, 255, 136))
        self.assertEqual(palette._parse_hex("#B84A27"), palette.parse_hex("#B84A27"))

        # 非法输入安全回退至 fallback
        self.assertEqual(palette.parse_hex(""), (184, 74, 39))
        self.assertEqual(palette.parse_hex("not-a-color", fallback="#112233"), (17, 34, 51))
        self.assertEqual(palette.parse_hex("#12", fallback="00FF00"), (0, 255, 0))
        self.assertEqual(palette.parse_hex("#ZZZZZZ", fallback="#0A0B0C"), (10, 11, 12))

        # format_hex 大小写与 # 前缀控制
        self.assertEqual(palette.format_hex("1f4e79"), "#1F4E79")
        self.assertEqual(palette.format_hex("#abc"), "#AABBCC")
        self.assertEqual(palette.format_hex("#1f4e79", hash_prefix=False), "1F4E79")
        self.assertEqual(palette.format_hex("invalid"), "#B84A27")
        self.assertEqual(palette.format_hex("invalid", hash_prefix=False), "B84A27")


if __name__ == "__main__":
    unittest.main()
