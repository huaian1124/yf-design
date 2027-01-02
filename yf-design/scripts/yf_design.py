"""yf-design 统一薄总入口（零重依赖、毫秒级启动、39 项子命令透明透传 + 一键 11 阶段全栈 bundle 与 showcase）。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import VERSION, configure_utf8_stdio, write_json

COMMAND_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "学术出版",
        (
            ("paper", "paper_ingest.py", "Markdown 单源论文脚手架、DOCX/PDF/LaTeX 三端无损反向导入、多端编排、CRediT 14 角色贡献矩阵（credit）与 9 大顶刊投稿打包（submit-pack）"),
            ("docx", "docx_builder.py", "出版级 Word (.docx) / 高校学位论文排版、原生修订比对（diff）、批注修订与母版审计"),
            ("pdf", "pdf_builder.py", "出版级 HTML/CSS Paged Media PDF（自动写入元数据）、Distill 网页论文、7 维出版预检与无损修复（audit-pub/fix-pub）及拆合/水印"),
            ("latex", "latex_builder.py", "LaTeX 25 模板（含 10 校学位论文、国际顶刊/顶会、Rebuttal 2.0 与 Beamer）、零 Perl 修订比对（diff）、arXiv 洁净打包（arxiv-pack）与 Tectonic 编译"),
            ("bib", "gbt7714.py", "GB/T 7714-2015 参考文献解析、双向交叉核对（cross-check）与 BibTeX↔RIS↔CSL-JSON 互转去重（convert/dedupe）"),
            ("paper-audit", "thesis_audit.py", "论文形式审查、双盲防泄密（blind-audit/anonymize）、statcheck 统计一致性审计与 4 大医学/AI 报告清单核查（checklist）"),
            ("paper-fix", "thesis_fixer.py", "存量 Word 论文无损自动修复（含裸 LaTeX→原生 OMML 公式自愈）、原位审阅批注与双模式前后对比报告"),
            ("conference-poster", "academic_poster.py", "顶会 A0/A1 学术会议展板（NeurIPS/CVPR/ICLR 含离线公式、三线表、科研图与矢量 QR）"),
            ("graphical-abstract", "academic_poster.py", "顶刊图形摘要引擎（Elsevier/Cell/Nature/ACS 精准像素 300 DPI PNG + 矢量 PDF）"),
        ),
    ),
    (
        "表格与图表",
        (
            ("table", "table_builder.py", "动态公式 XLSX 工作簿、学术三线表双向转换与顶会实验主表四端引擎（benchmark）"),
            ("figure", "figure_chart.py", "300/600 DPI 顶刊 44 类全科与临床组学配图（含 SHAP 蜂群/瀑布、空间组学切片、marsilea 跨轨矩阵、多轨热图、Pareto/Scaling Law 与 --source-data）"),
            ("stats", "stats_engine.py", "科研统计自动假设检验、多重校正、效应量摘要与临床 Table 1（含 NEJM/JAMA --rct-mode SMD）"),
            ("compose", "figure_composer.py", "期刊复合图组图器（Nature/Science/IEEE 栏宽、--zoom-grid 局部放大网格、7 大顶刊 --journal-preflight 与 --sarif）"),
            ("editorial-chart", "viz_editorial.py", "FT/Economist/McKinsey/Editorial 级零 CDN 商业 SVG 图表引擎（18 类数据故事图四件套导出）"),
            ("from-data", "data_to_chart.py", "原始 CSV/Excel 智能推断一键出图（商业/科研双引擎）与存量 Word/Excel 丑图无损高清替换"),
            ("storyboard", "viz_storyboard.py", "一页纸高管多图数据简报编排器（A4 打印 / 16:9 汇报，多图网格 + KPI 条 + 结论卡）"),
            ("pgfplots", "figure_pgfplots.py", "纯矢量 LaTeX PGFPlots 科研出图引擎（本地 Tectonic 真编译，与论文正文字体一致）"),
            ("arch-diagram", "arch_diagram.py", "可二次拖拽编辑 .drawio 系统架构图 + PlotNeuralNet 2.5D 神经网络张量图（含 TikZ 真编译）"),
        ),
    ),
    (
        "海报与抠图",
        (
            ("poster", "poster.py", "响应式海报构建、2K 导出、几何防爆框 --auto-fit/--sarif、3mm 出血、N-up 拼版、CMYK 分版/半调、PDF 体检、分层 PSD 与审美审计"),
            ("factory", "poster_factory.py", "5 模板海报、商品实拍直出（product-flow）、6 渠道传播套件（campaign）与 CSV/JSON 数据合并批量印前（vdp-merge）"),
            ("studio", "poster_studio.py", "单文件离线海报可视化调参工作台与参考图抽色闭环"),
            ("cutout", "image_to_psd.py", "原生 ONNX/离线抠图去色溢、Reinhard 光影融合（harmonize）、位图矢量化（vectorize）、智能裁切、调色与 16 位蒙版 PSD"),
            ("mockup", "mockup_engine.py", "7 套 3D 透视与曲面棚拍样机（render）、4 套无缝矢量品牌底纹（pattern）、5 套 FEFCO 包装刀版图（dieline）与矢量条形码"),
            ("cards", "social_cards.py", "商业社媒多页视觉卡片套组（小红书/IG/方卡/长信息图 4 风格 + 默认防切字 --auto-fit/--sarif + PNG/PDF/分层 PSD）"),
        ),
    ),
    (
        "品牌与生图",
        (
            ("brand", "brand_kit.py", "品牌简报 BM25 检索、12 套结构化徽标、全端图标包（icon-pack）与 24 枚 SVG 图标工程化编译（icon-pipeline）"),
            ("brand-guide", "brand_guide.py", "Logo 套件、VI 规范书、物料包、8 页品牌提案 .pptx、门户站、动态微标、触点墙、合规巡检（compliance）与 6 维压测（stress-test）"),
            ("qr", "qr_svg.py", "纯标准库 ISO/IEC 18004 V1–V10 矢量 QR Code SVG"),
            ("image-gen", "image_gen.py", "AI 生图提示词编排与生成接口"),
        ),
    ),
    (
        "审美与审阅",
        (
            ("palette", "palette.py", "OKLCH 策展色板、十阶/Radix 12 阶色阶（--radix12）、Leonardo 对比度反解、WCAG 2.1 + APCA-W3 与 Brettel-Viénot CVD 仿真"),
            ("extract-palette", "extract_palette.py", "从标杆参考图抽取 OKLCH 配色方案"),
            ("audit-image", "aesthetic_audit.py", "图像灰度层次与视觉对比审计"),
            ("visual-diff", "visual_diff.py", "感知像素/目录/多页 PDF 视觉回归比对、动态遮罩与 v2 颜色指纹静默、跨版本趋势（history）与原子基线审批（approve）"),
            ("ui-audit", "ui_audit.py", "网页/应用 UI 静态 + 浅/深色真浏览器 28 条门禁（R01–R28 含 --focus-audit、WCAG 2.2 触控目标/焦点外观/CLS 与 WAI-ARIA 1.2）、CSS 健康度、令牌漂移与 --sarif"),
            ("ui-kit", "ui_kit.py", "6 端令牌编译（compile-tokens --output-references）、DTCG 左移对比度修复与 SARIF（audit-tokens）、三端组件库、6 状态矩阵、演练场、文档站与简报站"),
            ("ui-fix", "ui_refiner.py", "存量 AI 味网页/目录一键无损自动改版（R01–R25 语义与无障碍全闭环、APCA 护栏、320px 修复、--sarif 与批改对比报告）"),
            ("review", "review_board.py", "单文件离线交互式双模式图钉批注交付审阅看板 v4（三视图切换 + 坐标落针批注 + review_annotations.json 闭环）"),
        ),
    ),
    (
        "工具与演练",
        (
            ("doctor", "setup_runtime.py", "只读环境与按任务能力就绪自检（无参数默认 --doctor，支持 --task <任务名>）"),
            ("bundle", "project_bundle.py", "声明式 yf-project.json/yaml 11 阶段全栈交付编排器与企业级 5 维交付前门禁（preflight）"),
            ("showcase", "__builtin__", "一键端到端串联全套核心子引擎并生成交付审阅看板"),
        ),
    ),
)

ROUTES: dict[str, str] = {
    cmd: script
    for _, items in COMMAND_GROUPS
    for cmd, script, _ in items
    if script != "__builtin__"
}


def format_help() -> str:
    lines = [
        f"yf-design v{VERSION} — 统一视觉设计与学术文档出版总入口",
        "",
        "用法：",
        "  python yf_design.py <子命令> [子命令参数...]",
        "  python yf_design.py -V | --version",
        "  python yf_design.py bundle init|validate|run ...",
        "  python yf_design.py showcase <out_dir> [--palette academic-paper] [--skip-latex-compile] [--json]",
        "",
        "可用子命令目录：",
    ]
    for group_name, items in COMMAND_GROUPS:
        lines.append(f"  [{group_name}]")
        for cmd, script, desc in items:
            suffix = "" if script == "__builtin__" else f" ({script})"
            lines.append(f"    {cmd:<16} {desc}{suffix}")
    lines.append("")
    lines.append("契约查询：python yf_design.py --schema <target|list> [--compact] | --example <target> | --validate <target> <spec.json> [--strict]")
    lines.append("批处理：python yf_design.py --batch <jobs.json> [--compact] [--out <report.json>] [--continue-on-error]")
    lines.append("提示：追加 --brief 查看紧凑目录；对任意子命令追加 -h / --help 可查看完整参数说明。")
    return "\n".join(lines)


def format_help_brief() -> str:
    lines = [f"yf-design v{VERSION} (39 cmds | --batch <jobs.json> --compact | --schema <t> --compact)"]
    for group_name, items in COMMAND_GROUPS:
        lines.append(f"[{group_name}] " + ", ".join(cmd for cmd, _, _ in items))
    return "\n".join(lines)


_write_json = write_json


def run_showcase(
    out_dir: Path,
    *,
    palette_name: str = "academic-paper",
    skip_latex_compile: bool = False,
) -> dict[str, Any]:
    """一键真实串联论文、表格、品牌/QR、海报与交付审阅看板全套核心子引擎。"""
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))

    import academic_poster
    import brand_guide
    import brand_kit
    import figure_chart
    import figure_composer
    import latex_builder
    import paper_ingest
    import poster_factory
    import qr_svg
    import review_board
    import table_builder
    import thesis_audit

    out_root = Path(out_dir).resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    reports_dir = out_root / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)

    # 1. 学术论文三端管线（init + compile：DOCX + PDF + LaTeX + 科研图）
    paper_dir = out_root / "paper"
    paper_dist = paper_dir / "dist"
    init_res = paper_ingest.init_paper_project(paper_dir, template="cn-article")
    md_path = Path(init_res["manuscript"])
    if skip_latex_compile:
        paper_res = paper_ingest.compile_markdown_paper(
            md_path,
            paper_dist,
            targets=("docx", "pdf"),
            palette_name=palette_name,
        )
        spec_obj = json.loads(Path(paper_res["spec"]).read_text(encoding="utf-8-sig"))
        tex_dir = paper_dist / "latex"
        gen_res = latex_builder.generate_latex_project(
            spec_obj,
            tex_dir,
            template=spec_obj.get("latex_template", "cn-article"),
            palette_name=palette_name,
        )
        paper_res["outputs"]["latex"] = {"generate": gen_res, "build": {"ok": True, "skipped": True}}
        paper_res["ok"] = bool(paper_res["ok"] and gen_res["ok"])
    else:
        paper_res = paper_ingest.compile_markdown_paper(
            md_path,
            paper_dist,
            targets=("docx", "latex", "pdf"),
            palette_name=palette_name,
        )

    # 2. 动态公式 XLSX 与学术三线表 booktabs .tex
    table_dir = out_root / "tables"
    table_dir.mkdir(parents=True, exist_ok=True)
    headers = ["模型方案", "准确率 (%)", "F1 分数 (%)", "推理耗时 (ms)"]
    rows = [
        ["Baseline-CNN", 89.4, 88.9, 6.2],
        ["MultiScale-Net", 93.1, 92.7, 4.9],
        ["YF-Attn (Ours)", 96.8, 96.5, 3.8],
    ]
    table_spec: dict[str, Any] = {
        "sheet_name": "实验指标汇总",
        "title": "不同模型在测试集上的综合性能对比",
        "headers": headers,
        "rows": rows,
        "summary_row": {
            "label": "均值 / 最优",
            "columns": {"B": "AVERAGE", "C": "AVERAGE", "D": "MIN"},
        },
        "number_formats": {"B": "0.0", "C": "0.0", "D": "0.0"},
        "color_scale_cols": ["B", "C"],
    }
    xlsx_path = table_dir / "metrics.xlsx"
    xlsx_res = table_builder.build_xlsx(table_spec, xlsx_path, palette_name=palette_name)
    booktabs_tex = table_dir / "table_booktabs.tex"
    booktabs_tex.write_text(
        table_builder.export_academic_table(
            headers,
            rows,
            caption="不同模型在测试集上的综合性能对比",
            label="tab:showcase_metrics",
            note="加粗项为最优结果，全部指标在统一离线基准上实测获得。",
            fmt="latex",
        ),
        encoding="utf-8",
    )

    # 2.5 顶刊风格科研图（Nature 平滑折线 + Raincloud 云雨图）与 Nature 双栏复合图组图
    figures_dir = out_root / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    line_fig_res = figure_chart.render_figure(
        {
            "type": "line",
            "title": "训练轮次与验证集准确率演进",
            "xlabel": "Epoch",
            "ylabel": "Accuracy (%)",
            "smooth": True,
            "direct_labels": True,
            "x": [1, 5, 10, 15, 20, 25],
            "series": [
                {"name": "Baseline-CNN", "y": [74.2, 81.5, 85.4, 87.8, 88.9, 89.4]},
                {"name": "MultiScale-Net", "y": [76.8, 84.9, 89.1, 91.4, 92.5, 93.1]},
                {"name": "YF-Attn (Ours)", "y": [79.5, 88.6, 92.8, 95.1, 96.3, 96.8]},
            ],
        },
        figures_dir / "fig_a_trend",
        palette_name=palette_name,
        dpi=300,
        formats=("png",),
    )
    raincloud_fig_res = figure_chart.render_figure(
        {
            "type": "raincloud",
            "title": "不同模型多折推理精度分布与显著性检验",
            "ylabel": "F1 Score (%)",
            "show_points": True,
            "groups": [
                {"name": "Baseline", "values": [88.1, 88.6, 89.0, 88.7, 89.2, 88.8, 89.1, 88.5]},
                {"name": "MultiScale", "values": [92.1, 92.6, 93.0, 92.4, 92.9, 92.7, 93.1, 92.5]},
                {"name": "YF-Attn", "values": [96.1, 96.5, 96.9, 96.3, 96.7, 96.4, 96.8, 96.6]},
            ],
            "stats": {"method": "auto", "pairs": "vs_control"},
        },
        figures_dir / "fig_b_raincloud",
        palette_name=palette_name,
        dpi=300,
        formats=("png",),
    )
    composite_res = figure_composer.compose_figure(
        {
            "journal": "nature-double",
            "palette": palette_name,
            "rows": 1,
            "cols": 2,
            "dpi": 300,
            "gap_mm": 4.0,
            "margin_mm": 3.5,
            "panels": [
                {"path": line_fig_res["outputs"]["png"], "label": "a"},
                {"path": raincloud_fig_res["outputs"]["png"], "label": "b"},
            ],
        },
        figures_dir / "composite_nature_double",
        formats=("png", "pdf"),
    )
    composite_png_path = composite_res.get("outputs", {}).get("png")
    composite_pdf_path = composite_res.get("outputs", {}).get("pdf")

    # 2.6 顶刊图形摘要（Elsevier 1328×531 px 300 DPI PNG + 矢量 PDF）
    ga_spec: dict[str, Any] = {
        "title": "Unified OKLCH Visual & Academic Publishing Pipeline",
        "subtitle": "Elsevier 1328×531 Graphical Abstract",
        "stages": [
            {
                "tag": "01 Single Source",
                "title": "Markdown & Data Spec",
                "bullets": [
                    "Shared OKLCH tokens across paper, figures & brand",
                    "Zero external CDN or remote font dependencies",
                ],
                "arrow_label": "Compile",
            },
            {
                "tag": "02 Multi-Engine",
                "title": "Publication Builders",
                "bullets": [
                    "DOCX / PDF / LaTeX / 300 DPI Nature Figures",
                    "Automated WCAG & formal thesis audit gates",
                ],
                "arrow_label": "Deliver",
            },
            {
                "tag": "03 Verified Output",
                "title": "Print & Web Ready",
                "highlight": True,
                "metrics": [
                    {"value": "96.8%", "label": "Accuracy"},
                    {"value": "0 Err", "label": "Audit Gate"},
                ],
            },
        ],
        "takeaway": "Key Outcome: One coherent design system drives academic publishing, posters, and brand VI delivery.",
    }
    ga_res = academic_poster.build_graphical_abstract(
        ga_spec,
        figures_dir / "graphical_abstract_elsevier",
        preset="elsevier",
        palette_name=palette_name,
        formats=("png", "pdf", "html"),
    )
    ga_png_path = ga_res.get("outputs", {}).get("png")
    ga_pdf_path = ga_res.get("outputs", {}).get("pdf")

    # 3. 零 API 矢量品牌徽标 SVG 与 ISO 矢量 QR Code SVG
    brand_dir = out_root / "brand"
    brand_dir.mkdir(parents=True, exist_ok=True)
    brand_svg_path = brand_dir / "brand-logo.svg"
    brand_svg_res = brand_kit.generate_brand_svg(
        "YF-Design Lab",
        brand_svg_path,
        style="hexagon",
        palette_name=palette_name,
        subtitle="Unified Visual & Publishing Suite",
    )
    qr_svg_path = brand_dir / "brand-qr.svg"
    qr_svg_res = qr_svg.generate_qr_svg(
        "https://github.com/huaian1124/yf-design",
        qr_svg_path,
        palette_name=palette_name,
        ec_level="M",
    )
    brand_guide_dir = brand_dir / "guidelines"
    brand_guide_res = brand_guide.build_brand_guidelines(
        "YF-Design Lab",
        brand_guide_dir,
        query="unified academic publishing and editorial visual design studio",
        tagline="以共享 OKLCH 色板与离线出版内核贯通科研与品牌视觉交付",
        style="hexagon",
        palette_name=palette_name,
        subtitle="Unified Visual & Publishing Suite",
        website="https://github.com/huaian1124/yf-design",
        contact="lab@yf-design.org",
        export_pdf=True,
        export_png=True,
    )

    # 4. 活动海报（严格审美门禁 + 灰度层次审计）
    poster_dir = out_root / "poster"
    poster_spec: dict[str, Any] = {
        "template": "event-poster",
        "eyebrow": "当代视觉与出版系统年度展",
        "title": "秩序与清晰\n统一设计出版引擎",
        "subtitle": "以共享感知色板贯通学术论文、动态表格、品牌矢量与响应式海报交付。",
        "meta": [
            {"label": "时间", "value": "12.28 周一 14:00–17:30"},
            {"label": "地点", "value": "西岸设计中心 · 报告厅"},
            {"label": "席位", "value": "限额 180 席 · 预约入场"},
        ],
        "cta": "扫码浏览完整审阅看板与文档",
        "brand": "清禾出版实验室",
        "brand_style": "hexagon",
        "qr_url": "https://github.com/huaian1124/yf-design",
        "qr_label": "扫码访问项目",
        "palette": palette_name,
    }
    poster_res = poster_factory.build_poster_package(
        poster_spec,
        poster_dir,
        sizes="1080x1350",
        formats=("html", "png"),
        strict_aesthetic=True,
        audit_grayscale=True,
        with_studio=True,
    )

    # 4.5 论文 DOCX 形式审查与双模式离线审计报告
    docx_path = paper_res.get("outputs", {}).get("docx", {}).get("output")
    pdf_path = paper_res.get("outputs", {}).get("pdf", {}).get("output")
    latex_tex_path = paper_res.get("outputs", {}).get("latex", {}).get("generate", {}).get("tex")
    paper_audit_res = thesis_audit.audit_paper(Path(docx_path)) if docx_path else {"ok": False, "error_count": 1}
    paper_audit_json = _write_json(reports_dir / "paper_audit.json", paper_audit_res)
    paper_audit_html = reports_dir / "paper_audit.html"
    paper_audit_html_res = thesis_audit.render_audit_html(
        paper_audit_res,
        paper_audit_html,
        palette_name=palette_name,
    )

    # 5. 写入各阶段门禁报告 JSON 并生成单文件离线交互式交付审阅看板
    paper_rep = _write_json(reports_dir / "paper_report.json", paper_res)
    table_rep = _write_json(
        reports_dir / "table_report.json",
        {"ok": bool(xlsx_res.get("ok")), "xlsx": xlsx_res, "booktabs_tex": str(booktabs_tex)},
    )
    composite_rep = _write_json(
        reports_dir / "composite_report.json",
        {
            "ok": bool(line_fig_res.get("ok") and raincloud_fig_res.get("ok") and composite_res.get("ok")),
            "line_figure": line_fig_res,
            "raincloud_figure": raincloud_fig_res,
            "composite": composite_res,
        },
    )
    brand_rep = _write_json(
        reports_dir / "brand_report.json",
        {
            "ok": bool(brand_svg_res.get("ok") and qr_svg_res.get("ok") and brand_guide_res.get("ok")),
            "brand_svg": brand_svg_res,
            "qr_svg": qr_svg_res,
            "brand_guide": brand_guide_res,
        },
    )
    ga_rep = _write_json(reports_dir / "graphical_abstract_report.json", ga_res)
    poster_rep = _write_json(reports_dir / "poster_report.json", poster_res)

    review_html = out_root / "review.html"
    board_res = review_board.build_review_board(
        out_root,
        review_html,
        title=f"yf-design v{VERSION} 全链路交付审阅看板",
        palette_name=palette_name,
    )

    figure_pngs = sorted(
        {
            *(str(p) for p in paper_dir.rglob("*.png")),
            *(str(p) for p in figures_dir.glob("*.png")),
        }
    )
    poster_htmls = [p for p in poster_res.get("outputs", []) if p.endswith(".html")]
    poster_pngs = [p for p in poster_res.get("outputs", []) if p.endswith(".png")]
    poster_studio_html = poster_res.get("studio_html")

    overall_ok = bool(
        paper_res.get("ok")
        and xlsx_res.get("ok")
        and line_fig_res.get("ok")
        and raincloud_fig_res.get("ok")
        and composite_res.get("ok")
        and ga_res.get("ok")
        and brand_svg_res.get("ok")
        and qr_svg_res.get("ok")
        and brand_guide_res.get("ok")
        and poster_res.get("ok")
        and paper_audit_res.get("ok")
        and int(paper_audit_res.get("error_count", 1)) == 0
        and paper_audit_html_res.get("ok", True)
        and board_res.get("ok")
    )
    return {
        "ok": overall_ok,
        "out_dir": str(out_root),
        "palette": palette_name,
        "review_html": str(review_html),
        "artifacts": {
            "docx": docx_path,
            "pdf": pdf_path,
            "latex_tex": latex_tex_path,
            "figures": figure_pngs,
            "composite_png": composite_png_path,
            "composite_pdf": composite_pdf_path,
            "graphical_abstract_png": ga_png_path,
            "graphical_abstract_pdf": ga_pdf_path,
            "xlsx": str(xlsx_path),
            "booktabs_tex": str(booktabs_tex),
            "brand_svg": str(brand_svg_path),
            "qr_svg": str(qr_svg_path),
            "brand_guidelines_html": brand_guide_res.get("html"),
            "brand_guidelines_pdf": brand_guide_res.get("pdf"),
            "brand_logo_suite": brand_guide_res.get("logo_suite"),
            "poster_html": poster_htmls[0] if poster_htmls else None,
            "poster_png": poster_pngs[0] if poster_pngs else None,
            "poster_studio_html": poster_studio_html,
            "paper_audit_html": str(paper_audit_html),
            "paper_audit_json": str(paper_audit_json),
        },
        "reports": {
            "paper": str(paper_rep),
            "table": str(table_rep),
            "composite": str(composite_rep),
            "graphical_abstract": str(ga_rep),
            "brand": str(brand_rep),
            "poster": str(poster_rep),
            "paper_audit": str(paper_audit_json),
            "review_board": board_res,
        },
    }


def _run_showcase_cli(rest: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="yf_design.py showcase",
        description="一键在指定目录端到端串联论文、表格、品牌/QR、海报与交付审阅看板。",
    )
    parser.add_argument("out_dir", type=Path, help="演练交付输出目录")
    parser.add_argument("--palette", default="academic-paper", help="共享 OKLCH 色板名（默认 academic-paper）")
    parser.add_argument("--skip-latex-compile", action="store_true", help="跳过 LaTeX 外部编译器调用（仅生成 .tex 工程）")
    parser.add_argument("--full", action="store_true", help="生成覆盖四大模块与 16 项旗舰能力的离线交互式全景门户 flagship_showcase.html")
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化汇总")
    args = parser.parse_args(rest)

    if args.full:
        from _ui_kit.full_showcase import build_full_showcase_portal

        result = build_full_showcase_portal(
            args.out_dir,
            palette_name=args.palette,
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            status = "PASS" if result["ok"] else "FAIL"
            print(f"[yf-design showcase --full] {status} | 全景门户：{result['portal_html']}")
        return 0 if result["ok"] else 1

    result = run_showcase(
        args.out_dir,
        palette_name=args.palette,
        skip_latex_compile=args.skip_latex_compile,
    )
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if result["ok"] else "FAIL"
        print(f"[yf-design showcase] {status} | 审阅看板：{result['review_html']}")
    return 0 if result["ok"] else 1


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "--brief"):
        print(format_help_brief() if "--brief" in args else format_help())
        return 0
    if args[0] in ("-V", "--version"):
        print(f"yf-design {VERSION}")
        return 0

    cmd, rest = args[0], args[1:]
    if cmd == "--batch":
        from _batch_runner import run_batch_cli
        return run_batch_cli(rest)

    if cmd in ("--schema", "--example", "--validate"):
        import _spec_schema
        from _spec_schema import (
            SUPPORTED_TARGETS,
            get_spec_example,
            get_spec_schema,
            normalize_and_validate_spec,
        )

        if cmd == "--schema":
            if not rest:
                print("用法：python yf_design.py --schema <target|list> [--compact]", file=sys.stderr)
                return 2
            compact = "--compact" in rest[1:]
            target = rest[0].strip().lower()
            dump_kw = {"ensure_ascii": False, "separators": (",", ":")} if compact else {"ensure_ascii": False, "indent": 2}
            if target == "list":
                print(json.dumps({"supported_targets": list(SUPPORTED_TARGETS)}, **dump_kw))
                return 0
            try:
                fn = getattr(_spec_schema, "get_spec_schema_compact", get_spec_schema) if compact else get_spec_schema
                print(json.dumps(fn(target), **dump_kw))
                return 0
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 1

        if cmd == "--example":
            if not rest:
                print("用法：python yf_design.py --example <target>", file=sys.stderr)
                return 2
            try:
                print(json.dumps(get_spec_example(rest[0]), ensure_ascii=False, indent=2))
                return 0
            except ValueError as exc:
                print(str(exc), file=sys.stderr)
                return 1

        # --validate <target> <json_path> [--strict]
        if len(rest) < 2:
            print("用法：python yf_design.py --validate <target> <spec.json> [--strict]", file=sys.stderr)
            return 2
        target, json_path = rest[0], Path(rest[1])
        strict_mode = "--strict" in rest[2:]
        try:
            raw_data = json.loads(json_path.read_text(encoding="utf-8"))
            result = normalize_and_validate_spec(target, raw_data, strict=strict_mode)
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            print(json.dumps({"ok": False, "target": target, "errors": [str(exc)]}, ensure_ascii=False, indent=2))
            return 1
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if cmd == "showcase":
        return _run_showcase_cli(rest)

    target_script = ROUTES.get(cmd)
    if target_script is None:
        print(f"未知子命令：{cmd!r}\n\n{format_help()}", file=sys.stderr)
        return 2

    if cmd == "doctor":
        if not rest:
            rest = ["--doctor"]
        elif "-h" not in rest and "--help" not in rest and "--doctor" not in rest:
            rest = ["--doctor", *rest]
    elif cmd == "conference-poster":
        if not rest or rest[0] not in ("poster", "ga", "-h", "--help", "--list-presets"):
            rest = ["poster", *rest]
    elif cmd == "graphical-abstract":
        if not rest or rest[0] not in ("poster", "ga", "-h", "--help", "--list-presets"):
            rest = ["ga", *rest]

    proc = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT_DIR / target_script), *rest])
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
