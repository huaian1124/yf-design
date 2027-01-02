"""yf-design 感知视觉回归比对引擎（薄门面 + CLI）。

核心实现已拆分至同目录内部子包 `_visual_diff/`：
- `metrics.py`: CIE Lab ΔE76、窗口 SSIM、抗锯齿掩码、动态忽略区、`v2:` 颜色指纹与热力图
- `report_html.py`: 目录回归、多页 PDF 双层回归与跨版本趋势历史三大离线 HTML 报告
- `workflows.py`: 目录套件比对、多页 PDF 双层比对、趋势归档与受控基线审批
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio
import importlib
_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "compare_dom_pages": ("_visual_diff.dom_diff", "compare_dom_pages"),
    "_compare_result_to_findings": ("_visual_diff.sarif_export", "compare_result_to_findings"),
    "export_compare_sarif": ("_visual_diff.sarif_export", "export_compare_sarif"),
    "export_pdf_diff_sarif": ("_visual_diff.sarif_export", "export_pdf_diff_sarif"),
    "export_suite_sarif": ("_visual_diff.sarif_export", "export_suite_sarif"),
    "_AA_AMBER_RGB": ("_visual_diff.metrics", "_AA_AMBER_RGB"),
    "_DIFF_MAGENTA_RGB": ("_visual_diff.metrics", "_DIFF_MAGENTA_RGB"),
    "_NEIGHBOR_OFFSETS": ("_visual_diff.metrics", "_NEIGHBOR_OFFSETS"),
    "_PAD_CANVAS_RGB": ("_visual_diff.metrics", "_PAD_CANVAS_RGB"),
    "_RASTER_EXTS": ("_visual_diff.metrics", "_RASTER_EXTS"),
    "_SILENCED_TEAL_RGB": ("_visual_diff.metrics", "_SILENCED_TEAL_RGB"),
    "_SKIP_DIR_NAMES": ("_visual_diff.metrics", "_SKIP_DIR_NAMES"),
    "_align_images": ("_visual_diff.metrics", "_align_images"),
    "_compute_delta_e76": ("_visual_diff.metrics", "_compute_delta_e76"),
    "_compute_diff_fingerprints": ("_visual_diff.metrics", "_compute_diff_fingerprints"),
    "_compute_luminance": ("_visual_diff.metrics", "_compute_luminance"),
    "_compute_windowed_ssim": ("_visual_diff.metrics", "_compute_windowed_ssim"),
    "_detect_aa_in_single_image": ("_visual_diff.metrics", "_detect_aa_in_single_image"),
    "_detect_antialiasing_mask": ("_visual_diff.metrics", "_detect_antialiasing_mask"),
    "_format_diff_pct_label": ("_visual_diff.metrics", "_format_diff_pct_label"),
    "_load_ignore_file_rules": ("_visual_diff.metrics", "_load_ignore_file_rules"),
    "_load_latin_font": ("_visual_diff.metrics", "_load_latin_font"),
    "_load_rgb_image": ("_visual_diff.metrics", "_load_rgb_image"),
    "_parse_ignore_fingerprints": ("_visual_diff.metrics", "_parse_ignore_fingerprints"),
    "_parse_ignore_regions": ("_visual_diff.metrics", "_parse_ignore_regions"),
    "_render_heatmap_png": ("_visual_diff.metrics", "_render_heatmap_png"),
    "_rgb_slice_to_lab": ("_visual_diff.metrics", "_rgb_slice_to_lab"),
    "_css_var_lines": ("_visual_diff.report_html", "_css_var_lines"),
    "_format_run_axis_label": ("_visual_diff.report_html", "_format_run_axis_label"),
    "_render_pdf_diff_report_html": ("_visual_diff.report_html", "_render_pdf_diff_report_html"),
    "_render_regression_history_html": ("_visual_diff.report_html", "_render_regression_history_html"),
    "_render_regression_report_html": ("_visual_diff.report_html", "_render_regression_report_html"),
    "_render_trend_svg": ("_visual_diff.report_html", "_render_trend_svg"),
    "_extract_normalized_page_lines": ("_visual_diff.workflows", "_extract_normalized_page_lines"),
    "_safe_item_slug": ("_visual_diff.workflows", "_safe_item_slug"),
    "_scan_raster_tree": ("_visual_diff.workflows", "_scan_raster_tree"),
    "approve_visual_baseline": ("_visual_diff.workflows", "approve_visual_baseline"),
    "build_regression_history": ("_visual_diff.workflows", "build_regression_history"),
}
def __getattr__(name: str) -> Any:
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    value = getattr(importlib.import_module(mod_name), attr_name)
    globals()[name] = value
    return value


def compare_images(
    before_path: Path | str,
    after_path: Path | str,
    *,
    sarif_out: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """感知像素级比对封装（100% 兼容原返回结构，支持可选 sarif_out 导出 SARIF 2.1.0）。"""
    from _visual_diff.metrics import compare_images as _compare_images_impl
    res = _compare_images_impl(before_path, after_path, **kwargs)
    if sarif_out is not None:
        from _visual_diff.sarif_export import export_compare_sarif
        res["sarif_out"] = export_compare_sarif(res, str(after_path), sarif_out)
    return res


def compare_directories(
    baseline_dir: Path | str,
    current_dir: Path | str,
    out_dir: Path | str,
    *,
    sarif_out: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """目录级视觉回归套件封装（支持可选 sarif_out 导出 SARIF 2.1.0）。"""
    from _visual_diff.workflows import compare_directories as _compare_directories_impl
    res = _compare_directories_impl(baseline_dir, current_dir, out_dir, **kwargs)
    if sarif_out is not None:
        from _visual_diff.sarif_export import export_suite_sarif
        res["sarif_out"] = export_suite_sarif(res, sarif_out)
    return res


def compare_pdfs(
    baseline_pdf: Path | str,
    current_pdf: Path | str,
    out_dir: Path | str,
    *,
    sarif_out: Path | str | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """多页 PDF 视觉与文本双层回归封装（支持可选 sarif_out 导出 SARIF 2.1.0）。"""
    from _visual_diff.workflows import compare_pdfs as _compare_pdfs_impl
    res = _compare_pdfs_impl(baseline_pdf, current_pdf, out_dir, **kwargs)
    if sarif_out is not None:
        from _visual_diff.sarif_export import export_pdf_diff_sarif
        res["sarif_out"] = export_pdf_diff_sarif(res, str(current_pdf), sarif_out)
    return res


def main(argv: list[str] | None = None) -> int:
    """visual_diff 命令行入口。"""
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design 感知视觉回归比对引擎（CIE Lab ΔE76 + 抗锯齿滤波 + 窗口 SSIM + 差异热力图 + 目录级套件）"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_cmp = sub.add_parser("compare", help="对比两张图像并计算 SSIM / ΔE / 差异像素占比")
    p_cmp.add_argument("before", type=Path, help="基准图像路径（改版前）")
    p_cmp.add_argument("after", type=Path, help="对比图像路径（改版后）")
    p_cmp.add_argument("--out-heatmap", type=Path, default=None, help="输出高辨识差异热力图 PNG 路径")
    p_cmp.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_cmp.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_cmp.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_cmp.add_argument("--resize-mode", choices=("pad", "resize"), default="pad", help="尺寸不一致时的对齐策略")
    p_cmp.add_argument("--ignore-regions", action="append", default=None, help="忽略区域（可重复），支持像素 x,y,w,h 或百分比 0..1")
    p_cmp.add_argument("--ignore-fingerprints", action="append", default=None, help="静默已知变更指纹（逗号分隔或 JSON 文件路径，可重复）")
    p_cmp.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_cmp.add_argument("--fail-on-diff", action="store_true", help="当差异超出阈值（ok=False）时返回退出码 1")
    p_cmp.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_suite = sub.add_parser("suite", help="目录级黄金基线视觉回归测试套件（生成热力图 + JSON + 交互式双模式 HTML 看板）")
    p_suite.add_argument("baseline_dir", type=Path, help="黄金基线图像目录")
    p_suite.add_argument("current_dir", type=Path, help="当前交付图像目录")
    p_suite.add_argument("--out-dir", type=Path, required=True, help="回归报告输出目录")
    p_suite.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_suite.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_suite.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_suite.add_argument("--resize-mode", choices=("pad", "resize"), default="pad", help="尺寸不一致时的对齐策略")
    p_suite.add_argument("--ignore-regions", action="append", default=None, help="全局忽略区域（可重复），支持像素或百分比")
    p_suite.add_argument("--ignore-file", type=Path, default=None, help="JSON 忽略规则配置文件（按 glob 映射区域与指纹）")
    p_suite.add_argument("--ignore-fingerprints", action="append", default=None, help="全局静默已知变更指纹（可重复）")
    p_suite.add_argument("--update-baseline", action="store_true", help="将 FAIL 与 ADDED 图像写回基线目录（不删除 MISSING）")
    p_suite.add_argument("--palette", default="warm-editorial", help="报告看板 OKLCH 预设色板名")
    p_suite.add_argument("--title", default="视觉回归测试套件报告", help="HTML 报告主标题")
    p_suite.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_suite.add_argument("--fail-on-diff", action="store_true", help="存在 FAIL 或 MISSING（ok=False）时返回退出码 1")
    p_suite.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_pdf = sub.add_parser("pdf-diff", help="多页 PDF 视觉与文本双层回归比对（生成逐页热力图 + JSON + 离线双模式 HTML 报告）")
    p_pdf.add_argument("baseline_pdf", type=Path, help="基线 PDF 路径")
    p_pdf.add_argument("current_pdf", type=Path, help="当前 PDF 路径")
    p_pdf.add_argument("--out-dir", type=Path, required=True, help="PDF 回归报告输出目录")
    p_pdf.add_argument("--dpi", type=int, default=150, help="PDF 栅格化分辨率 DPI（默认 150）")
    p_pdf.add_argument("--delta-e-threshold", type=float, default=2.3, help="ΔE76 感知色差阈值（默认 2.3 JND）")
    p_pdf.add_argument("--max-diff-ratio", type=float, default=0.01, help="允许最大差异像素占比（默认 0.01 即 1%%）")
    p_pdf.add_argument("--include-aa", action="store_true", help="将抗锯齿边缘像素计入硬差异（默认自动忽略）")
    p_pdf.add_argument("--palette", default="warm-editorial", help="报告看板 OKLCH 预设色板名")
    p_pdf.add_argument("--title", default="多页 PDF 视觉与文本回归报告", help="HTML 报告主标题")
    p_pdf.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_pdf.add_argument("--fail-on-diff", action="store_true", help="存在任意页面视觉或文本变更（ok=False）时返回退出码 1")
    p_pdf.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_hist = sub.add_parser("history", help="跨版本视觉回归趋势治理看板（聚合 suite/pdf-diff JSON + 双折线 SVG + 抖动排行）")
    p_hist.add_argument("--history-dir", type=Path, required=True, help="历史回归 JSON 归档目录")
    p_hist.add_argument("--out-dir", type=Path, required=True, help="趋势看板与清单输出目录")
    p_hist.add_argument("--add-report", action="append", default=None, help="可选：归档并纳入统计的 suite/pdf-diff 报告 JSON 路径（可重复指定）")
    p_hist.add_argument("--title", default="视觉回归跨版本趋势治理看板", help="看板主标题")
    p_hist.add_argument("--palette", default="warm-editorial", help="OKLCH 预设色板名")
    p_hist.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    p_appr = sub.add_parser("approve", help="受控晋升视觉基线（自动归档旧基线并追加审批日志）")
    p_appr.add_argument("current_dir", type=Path, help="待晋升的当前图像目录")
    p_appr.add_argument("baseline_dir", type=Path, help="黄金基线目标目录")
    p_appr.add_argument("--items", default=None, help="可选：逗号分隔的指定相对路径列表（省略则晋升全部）")
    p_appr.add_argument("--reviewer", default="design-lead", help="审批人标识")
    p_appr.add_argument("--note", default="", help="审批备注说明")
    p_appr.add_argument("--json", dest="as_json", action="store_true", help="输出 JSON 格式结果")

    from _visual_diff.dom_diff import register_dom_diff_subparser, run_dom_diff_cli

    register_dom_diff_subparser(sub)

    args = parser.parse_args(argv)

    if args.command == "compare":
        res = compare_images(
            args.before,
            args.after,
            out_heatmap=args.out_heatmap,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            resize_mode=args.resize_mode,
            ignore_regions=args.ignore_regions,
            ignore_fingerprints=args.ignore_fingerprints,
            sarif_out=args.sarif,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            status_zh = "通过" if res["ok"] else "超限"
            from _visual_diff.metrics import _format_diff_pct_label
            pct_str = _format_diff_pct_label(res["diff_pixels"], res["diff_pct"])
            print(
                f"[visual_diff] {status_zh} | SSIM={res['ssim']:.4f} | "
                f"差异={pct_str} ({res['diff_pixels']:,}/{res['total_pixels']:,} px) | "
                f"ΔE均值={res['delta_e_mean']:.2f} / P95={res['delta_e_p95']:.2f} / 最大={res['delta_e_max']:.2f} | "
                f"抗锯齿={res['aa_pixels']:,} px"
            )
            if res["size_mismatch"]:
                print(f"  尺寸不一致（{args.resize_mode} 对齐）：{res['before_size']} vs {res['after_size']}")
            if res["heatmap_path"]:
                print(f"  差异热力图：{res['heatmap_path']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    if args.command == "suite":
        res = compare_directories(
            args.baseline_dir,
            args.current_dir,
            args.out_dir,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            resize_mode=args.resize_mode,
            update_baseline=args.update_baseline,
            palette_name=args.palette,
            title=args.title,
            ignore_regions=args.ignore_regions,
            ignore_fingerprints=args.ignore_fingerprints,
            sarif_out=args.sarif,
            ignore_file=args.ignore_file,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            s = res["summary"]
            status_zh = "PASS" if res["ok"] else "FAIL"
            print(
                f"[visual_diff suite] {status_zh} | 总计={s['total']} | "
                f"PASS={s['passed']} | FAIL={s['failed']} | ADDED={s['added']} | MISSING={s['missing']} | "
                f"平均SSIM={s['avg_ssim']:.4f}"
            )
            print(f"  HTML 报告：{res['report_html']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    if args.command == "pdf-diff":
        res = compare_pdfs(
            args.baseline_pdf,
            args.current_pdf,
            args.out_dir,
            dpi=args.dpi,
            sarif_out=args.sarif,
            delta_e_threshold=args.delta_e_threshold,
            max_diff_ratio=args.max_diff_ratio,
            ignore_antialiasing=not args.include_aa,
            palette_name=args.palette,
            title=args.title,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            s = res["summary"]
            status_zh = "PASS" if res["ok"] else "DIFF"
            print(
                f"[visual_diff pdf-diff] {status_zh} | 基线={s['baseline_pages']}页 / 当前={s['current_pages']}页 | "
                f"CHANGED={s['changed']} | ADDED={s['added']} | REMOVED={s['removed']} | IDENTICAL={s['identical']} | "
                f"平均SSIM={s['avg_ssim']:.4f}"
            )
            print(f"  HTML 报告：{res['report_html']}")
        if args.fail_on_diff and not res["ok"]:
            return 1
        return 0

    if args.command == "history":
        from _visual_diff.workflows import build_regression_history
        res = build_regression_history(
            args.history_dir,
            args.out_dir,
            suite_reports=args.add_report,
            title=args.title,
            palette_name=args.palette,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[visual_diff history] 累计 {res['run_count']} 轮 | "
                f"ΔSSIM={res['delta_ssim']:+.4f} | Δ通过率={res['delta_pass_rate']:+.2f}% | "
                f"看板：{res['dashboard_html']}"
            )
        return 0

    if args.command == "dom-diff":
        return run_dom_diff_cli(args)

    if args.command == "approve":
        item_list = (
            [x.strip() for x in str(args.items).split(",") if x.strip()]
            if args.items
            else None
        )
        from _visual_diff.workflows import approve_visual_baseline
        res = approve_visual_baseline(
            args.current_dir,
            args.baseline_dir,
            items=item_list,
            reviewer=args.reviewer,
            note=args.note,
        )
        if args.as_json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(
                f"[visual_diff approve] 已晋升 {res['approved_count']} 个文件（归档旧基线 {res['archived_count']} 个）| "
                f"审批日志：{res['audit_log']}"
            )
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
