"""yf-design v4.1.1 统一薄总入口（零重依赖、毫秒级启动、子命令透明透传 + 全链路 showcase 演练）。"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

VERSION = "4.1.1"
SCRIPT_DIR = Path(__file__).resolve().parent

COMMAND_GROUPS: tuple[tuple[str, tuple[tuple[str, str, str], ...]], ...] = (
    (
        "学术出版",
        (
            ("paper", "paper_ingest.py", "Markdown 单源论文脚手架、反向导入与多端编排"),
            ("docx", "docx_builder.py", "出版级 Word (.docx) / 高校学位论文排版、批注修订与母版审计"),
            ("pdf", "pdf_builder.py", "出版级 HTML/CSS Paged Media PDF 与拆合/水印"),
            ("latex", "latex_builder.py", "LaTeX 8 模板（含清华/北大/浙大）校验与 Tectonic/XeLaTeX 编译"),
            ("bib", "gbt7714.py", "GB/T 7714-2015 参考文献解析、双体制格式化与字段审计"),
        ),
    ),
    (
        "表格与图表",
        (
            ("table", "table_builder.py", "动态公式 XLSX 工作簿与学术三线表双向转换"),
            ("figure", "figure_chart.py", "300/600 DPI 科研统计图（自动显著性标注）与矢量架构图"),
            ("stats", "stats_engine.py", "科研统计自动假设检验、多重校正与效应量摘要"),
        ),
    ),
    (
        "海报与抠图",
        (
            ("poster", "poster.py", "响应式海报构建、2K 导出、分层 PSD 与审美审计"),
            ("factory", "poster_factory.py", "5 模板海报、参考图一键套色与多平台社媒封面工厂"),
            ("studio", "poster_studio.py", "单文件离线海报可视化调参工作台与参考图抽色闭环"),
            ("cutout", "image_to_psd.py", "位图主体抠图、语义分层与 16 位蒙版 PSD"),
        ),
    ),
    (
        "品牌与生图",
        (
            ("brand", "brand_kit.py", "品牌简报 BM25 检索、零 API 几何 SVG 与离线画廊"),
            ("qr", "qr_svg.py", "纯标准库 ISO/IEC 18004 V1–V10 矢量 QR Code SVG"),
            ("image-gen", "image_gen.py", "AI 生图提示词编排与生成接口"),
        ),
    ),
    (
        "审美与审阅",
        (
            ("palette", "palette.py", "OKLCH 策展色板、十阶色阶与 WCAG 对比度令牌"),
            ("extract-palette", "extract_palette.py", "从标杆参考图抽取 OKLCH 配色方案"),
            ("audit-image", "aesthetic_audit.py", "图像灰度层次与视觉对比审计"),
            ("ui-audit", "ui_audit.py", "网页/应用 UI 静态 + 浅/深色真浏览器 16 条门禁"),
            ("review", "review_board.py", "单文件离线交互式双模式交付审阅看板"),
        ),
    ),
    (
        "工具与演练",
        (
            ("doctor", "setup_runtime.py", "只读环境与能力就绪自检（无参数默认 --doctor）"),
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
    lines.append("提示：对任意子命令追加 -h / --help 可查看该子命令的完整参数说明。")
    return "\n".join(lines)


def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_showcase(
    out_dir: Path,
    *,
    palette_name: str = "academic-paper",
    skip_latex_compile: bool = False,
) -> dict[str, Any]:
    """一键真实串联论文、表格、品牌/QR、海报与交付审阅看板全套核心子引擎。"""
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))

    import brand_kit
    import latex_builder
    import paper_ingest
    import poster_factory
    import qr_svg
    import review_board
    import table_builder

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
    )

    # 5. 写入各阶段门禁报告 JSON 并生成单文件离线交互式交付审阅看板
    paper_rep = _write_json(reports_dir / "paper_report.json", paper_res)
    table_rep = _write_json(
        reports_dir / "table_report.json",
        {"ok": bool(xlsx_res.get("ok")), "xlsx": xlsx_res, "booktabs_tex": str(booktabs_tex)},
    )
    brand_rep = _write_json(
        reports_dir / "brand_report.json",
        {
            "ok": bool(brand_svg_res.get("ok") and qr_svg_res.get("ok")),
            "brand_svg": brand_svg_res,
            "qr_svg": qr_svg_res,
        },
    )
    poster_rep = _write_json(reports_dir / "poster_report.json", poster_res)

    review_html = out_root / "review.html"
    board_res = review_board.build_review_board(
        out_root,
        review_html,
        title="yf-design v4.0.0 全链路交付审阅看板",
        palette_name=palette_name,
    )

    docx_path = paper_res.get("outputs", {}).get("docx", {}).get("output")
    pdf_path = paper_res.get("outputs", {}).get("pdf", {}).get("output")
    latex_tex_path = paper_res.get("outputs", {}).get("latex", {}).get("generate", {}).get("tex")
    figure_pngs = sorted(str(p) for p in paper_dir.rglob("*.png"))
    poster_htmls = [p for p in poster_res.get("outputs", []) if p.endswith(".html")]
    poster_pngs = [p for p in poster_res.get("outputs", []) if p.endswith(".png")]

    overall_ok = bool(
        paper_res.get("ok")
        and xlsx_res.get("ok")
        and brand_svg_res.get("ok")
        and qr_svg_res.get("ok")
        and poster_res.get("ok")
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
            "xlsx": str(xlsx_path),
            "booktabs_tex": str(booktabs_tex),
            "brand_svg": str(brand_svg_path),
            "qr_svg": str(qr_svg_path),
            "poster_html": poster_htmls[0] if poster_htmls else None,
            "poster_png": poster_pngs[0] if poster_pngs else None,
        },
        "reports": {
            "paper": str(paper_rep),
            "table": str(table_rep),
            "brand": str(brand_rep),
            "poster": str(poster_rep),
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
    parser.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化汇总")
    args = parser.parse_args(rest)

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
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(format_help())
        return 0
    if args[0] in ("-V", "--version"):
        print(f"yf-design {VERSION}")
        return 0

    cmd, rest = args[0], args[1:]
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

    proc = subprocess.run([sys.executable, "-X", "utf8", str(SCRIPT_DIR / target_script), *rest])
    return int(proc.returncode)


if __name__ == "__main__":
    raise SystemExit(main())
