"""yf-design v5.37.0 真实世界端到端黄金压测基准套件（W4 轨道）。

覆盖四大实战场景：
1. 三端（LaTeX / DOCX / PDF）含行内公式、多行推导、分段函数、矩阵、三线表与中英参考文献的同源无损基准；
2. 品牌着陆页（production_mode）+ 出版级 PDF 联动走通 preflight_bundle 与 SARIF 2.1.0 交付门禁；
3. 典型 AI 味存量页面（Tailwind 默认色 + Emoji + 低对比度）经 ui_audit 拦截 → ui_refiner 自动改版 → 清零闭环；
4. ridgeline 山脊图不透明底色遮罩 ridge-occlude 防穿透且保留既有 ridge-path / ridge-mean-line 类名契约。
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

import numpy as np

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import docx_builder  # noqa: E402
import latex_builder  # noqa: E402
import pdf_builder  # noqa: E402
import project_bundle  # noqa: E402
import thesis_audit  # noqa: E402
import ui_audit  # noqa: E402
import ui_kit  # noqa: E402
import ui_refiner  # noqa: E402
import viz_editorial  # noqa: E402


def _build_math_academic_spec() -> dict:
    """构造跨版本稳定的多节数学学术文稿 Spec（仅使用标准字段）。"""
    return {
        "title": "自适应正则化变分推断与收敛界分析",
        "subtitle": "三端同源排版黄金基准稿",
        "author": "林致远",
        "affiliation": "计算与统计科学实验室",
        "date": "2026年12月",
        "abstract": (
            "本文研究带自适应阻尼因子 $\\lambda_t > 0$ 的变分推断迭代算法，"
            "给出多步证据下界推导、分段步长调度、协方差矩阵更新与数值实验对比表。"
        ),
        "keywords": ["变分推断", "收敛速率", "三线表", "原生公式排版"],
        "sections": [
            {
                "heading": "问题建模与多行推导",
                "paragraphs": [
                    (
                        "设观测数据为 $\\mathbf{x} \\in \\mathbb{R}^d$，隐变量为 $\\mathbf{z}$，"
                        "目标是在变分族 $\\mathcal{Q}$ 中最大化证据下界（ELBO）。"
                        "记 $\\mathrm{KL}(q \\| p)$ 为 KL 散度，则第 $t$ 步迭代满足如下多行恒等推导。"
                    ),
                ],
                "equations": [
                    {
                        "label": "eq:elbo_aligned",
                        "expr": (
                            r"\begin{aligned}"
                            r"\mathcal{L}(q) &= \mathbb{E}_q[\log p(\mathbf{x}, \mathbf{z})] - \mathbb{E}_q[\log q(\mathbf{z})] \\"
                            r"&= \log p(\mathbf{x}) - \mathrm{KL}\!\left(q(\mathbf{z}) \,\|\, p(\mathbf{z} \mid \mathbf{x})\right)"
                            r"\end{aligned}"
                        ),
                    },
                    {
                        "label": "eq:piecewise_lr",
                        "expr": (
                            r"\eta_t = \begin{cases}"
                            r"\eta_0, & t < T_0 \\"
                            r"\dfrac{\eta_0}{\sqrt{1 + \gamma (t - T_0)}}, & t \ge T_0"
                            r"\end{cases}"
                        ),
                    },
                ],
            },
            {
                "heading": "二阶协方差矩阵与数值基准",
                "paragraphs": [
                    (
                        "在局部二次近似下，精度矩阵 $\\mathbf{\\Lambda}$ 的二维分块形式如下所示。"
                        "表中汇总了三种优化策略在收敛迭代数、目标函数残差与墙钟耗时上的实测均值。"
                    ),
                ],
                "equations": [
                    {
                        "label": "eq:cov_matrix",
                        "expr": (
                            r"\mathbf{\Lambda} = \begin{bmatrix}"
                            r"1 + \lambda_t & \rho \\"
                            r"\rho & 1 + \alpha \lambda_t"
                            r"\end{bmatrix}"
                        ),
                    },
                ],
                "tables": [
                    {
                        "caption": "不同步长调度策略在合成高斯混合基准上的收敛表现",
                        "headers": ["算法策略", "收敛步数", "ELBO 残差", "耗时 (ms)"],
                        "rows": [
                            ["固定步长 SGD", "420", "1.82e-3", "184.6"],
                            ["余弦退火 VI", "265", "6.40e-4", "121.3"],
                            ["自适应正则 VI", "148", "1.95e-4", "74.8"],
                        ],
                    }
                ],
            },
        ],
        "references": [
            {
                "key": "blei2017vi",
                "authors": "Blei D M, Kucukelbir A, McAuliffe J D",
                "title": "Variational inference: A review for statisticians",
                "journal": "Journal of the American Statistical Association",
                "year": "2017",
                "volume": "112",
                "issue": "518",
                "pages": "859-877",
            },
            {
                "key": "zhang2025adaptive",
                "authors": "张明远, 陈思琪",
                "title": "面向高维概率图模型的自适应阻尼变分优化",
                "journal": "计算机学报",
                "year": "2025",
                "volume": "48",
                "issue": "3",
                "pages": "512-528",
            },
        ],
    }


def _build_ridgeline_sample_spec() -> dict:
    """构造多组分布山脊图 Spec 用于验证遮罩层级。"""
    rng = np.random.default_rng(2026)
    return {
        "type": "ridgeline",
        "title": "多节点推理延迟核密度分布",
        "subtitle": "前景高亮山脊须完整遮挡后方水平基线，避免视觉割裂",
        "unit": "ms",
        "groups": [
            {"name": "节点 A", "values": rng.normal(42, 7, 120).tolist()},
            {"name": "节点 B", "values": rng.normal(55, 9, 120).tolist()},
            {"name": "节点 C", "values": rng.normal(49, 6, 120).tolist(), "highlight": True},
            {"name": "节点 D", "values": rng.normal(63, 8, 120).tolist()},
        ],
    }


class V5370RealworldBenchmarkTests(unittest.TestCase):
    def test_01_realworld_math_trichannel_benchmark(self) -> None:
        """1. 真实学术数学文稿同步走通 LaTeX / DOCX / PDF 三端同源无损基准。"""
        spec = _build_math_academic_spec()
        with tempfile.TemporaryDirectory(prefix="yf-v5370-math-") as td:
            root = Path(td)

            # (a) LaTeX 工程生成 + 可选 Tectonic 真编译
            tex_dir = root / "tex_out"
            tex_res = latex_builder.generate_latex_project(spec, tex_dir, template="cn-article")
            main_tex = tex_dir / "main.tex"
            self.assertTrue(main_tex.is_file(), f"未生成 main.tex：{tex_res}")
            tex_text = main_tex.read_text(encoding="utf-8")
            self.assertIn(r"\begin{aligned}", tex_text)
            self.assertIn(r"\begin{cases}", tex_text)
            self.assertIn(r"\begin{bmatrix}", tex_text)
            self.assertTrue((tex_dir / "references.bib").is_file())

            tectonic_bin = shutil.which("tectonic")
            if tectonic_bin:
                proc = subprocess.run(
                    [tectonic_bin, str(main_tex)],
                    cwd=str(tex_dir),
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
                self.assertEqual(proc.returncode, 0, f"Tectonic 编译失败：{proc.stderr[-600:]}")
                self.assertTrue((tex_dir / "main.pdf").is_file())

            # (b) DOCX 原生 OMML 公式生成 + thesis_audit 0 公式源码泄漏
            docx_path = root / "paper.docx"
            docx_res = docx_builder.build_docx(spec, docx_path)
            self.assertTrue(docx_path.is_file(), f"未生成 DOCX：{docx_res}")
            with zipfile.ZipFile(docx_path, "r") as zf:
                doc_xml = zf.read("word/document.xml").decode("utf-8", errors="ignore")
            self.assertIn("<m:oMath", doc_xml, "DOCX 缺少原生可编辑 OMML 公式 (<m:oMath>)")
            d_audit = thesis_audit.audit_docx(docx_path)
            leak_findings = [
                f for f in (d_audit.get("findings") or [])
                if "formula" in str(f.get("rule", "")).lower() or "latex" in str(f.get("rule", "")).lower()
            ]
            self.assertEqual(leak_findings, [], f"DOCX 存在公式源码泄漏：{leak_findings}")

            # (c) 出版级 PDF 生成 + 7 维出版预检 0 Error
            pdf_path = root / "paper.pdf"
            pdf_res = pdf_builder.build_paper_pdf(spec, pdf_path)
            self.assertTrue(pdf_path.is_file(), f"未生成 PDF：{pdf_res}")
            p_audit = pdf_builder.audit_publication_pdf(pdf_path)
            error_count = int((p_audit.get("summary") or p_audit).get("error_count", 0))
            self.assertEqual(error_count, 0, f"PDF 出版预检存在 Error：{p_audit}")

    def test_02_realworld_brand_site_pdf_sarif_pipeline(self) -> None:
        """2. 真实品牌着陆页 + 出版级 PDF 联动 preflight_bundle 签发 APPROVED 与 SARIF 2.1.0。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5370-bundle-") as td:
            dist = Path(td) / "dist"
            dist.mkdir()
            site_html = dist / "index.html"
            ui_kit.scaffold_ui_page(
                "landing",
                site_html,
                brand="清禾工坊",
                title="面向出版级文档与设计系统的统一工作台",
                subtitle="离线可用的色彩令牌、排版门禁与多端视觉校验闭环。",
                palette_name="warm-editorial",
                production_mode=True,
            )
            self.assertTrue(site_html.is_file())

            report_pdf = dist / "handbook.pdf"
            pdf_builder.build_paper_pdf(_build_math_academic_spec(), report_pdf, palette_name="warm-editorial")
            self.assertTrue(report_pdf.is_file())

            sarif_path = Path(td) / "gate.sarif"
            res = project_bundle.preflight_bundle(
                dist,
                palette_name="warm-editorial",
                render_ui=True,
                audit_pdf_pub=True,
                sarif_out=sarif_path,
            )
            self.assertTrue(res.get("ok"), f"preflight_bundle 未通过：{res}")
            self.assertEqual(res.get("signoff_status"), "APPROVED")
            self.assertTrue(sarif_path.is_file())

            sarif = json.loads(sarif_path.read_text(encoding="utf-8"))
            self.assertEqual(sarif.get("version"), "2.1.0")
            sarif_errors = [
                item
                for run in (sarif.get("runs") or [])
                for item in (run.get("results") or [])
                if item.get("level") == "error"
            ]
            self.assertEqual(sarif_errors, [], f"SARIF 存在 error 级告警：{sarif_errors}")

            # 验证生成的交付证明 HTML 本身亦可通过 ui_audit 静态门禁
            proof_html = dist / "delivery_proof.html"
            if proof_html.is_file():
                proof_audit = ui_audit.audit_paths([proof_html])
                self.assertEqual(proof_audit["error_count"], 0, f"交付证明 HTML 未过 ui_audit：{proof_audit}")

    def test_03_realworld_ai_slop_refiner_closed_loop(self) -> None:
        """3. 典型 AI 味存量页面（Tailwind 默认色 + Emoji 刷屏 + 低对比度）自动改版清零闭环。"""
        with tempfile.TemporaryDirectory(prefix="yf-v5370-refine-") as td:
            root = Path(td)
            dirty = root / "ai_slop.html"
            dirty.write_text(
                "<!DOCTYPE html><html lang='zh-CN'><head><meta charset='utf-8'>"
                "<title>AI 模板着陆页</title>"
                "<style>"
                "body{background:#ffffff;color:#d1d5db;font-family:sans-serif;margin:0;padding:24px;}"
                "h1{color:#3b82f6;}button{background:#6366f1;color:#e5e7eb;border:none;padding:10px 18px;}"
                "</style></head><body><main>"
                "<h1>🚀🔥 超级智能平台 ✨💡</h1>"
                "<p>🌟🎯 一键开启效率革命，体验前沿体验 🚀</p>"
                "<button>立即开始 🎉</button>"
                "</main></body></html>",
                encoding="utf-8",
            )
            before = ui_audit.audit_paths([dirty])
            self.assertGreater(before["error_count"], 0, "未检出 AI 味存量页面的阻断错误")

            cleaned = root / "refined.html"
            refine_res = ui_refiner.refine_ui_file(dirty, cleaned, palette_name="warm-editorial")
            self.assertTrue(cleaned.is_file(), f"未输出改版文件：{refine_res}")

            after = ui_audit.audit_paths([cleaned])
            self.assertEqual(after["error_count"], 0, f"自动改版后仍存在阻断错误：{after['findings']}")

    def test_04_ridgeline_occlude_mask_preserves_classes(self) -> None:
        """4. ridgeline 输出必须包含不透明底色遮罩 ridge-occlude 并保留既有类名。"""
        res = viz_editorial.render_editorial_svg(
            _build_ridgeline_sample_spec(),
            style="editorial",
            palette_name="obsidian-brass",
            theme_mode="dark",
        )
        svg = res["svg"]
        self.assertEqual(svg.count('class="ridge-occlude"'), 4)
        self.assertEqual(svg.count('class="ed-mark ridge-path"'), 4)
        self.assertEqual(svg.count('class="ridge-mean-line"'), 4)
        # 确保遮罩层位于半透明山脊填充路径之前，避免基线穿透波峰
        self.assertLess(svg.index('class="ridge-occlude"'), svg.index('class="ed-mark ridge-path"'))


if __name__ == "__main__":
    unittest.main()
