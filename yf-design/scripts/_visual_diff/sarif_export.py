"""visual_diff 的 OASIS SARIF 2.1.0 统一诊断导出模块（复用 _diagnostics.py）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from _diagnostics import normalize_finding, write_sarif_log


def compare_result_to_findings(res: dict[str, Any], target_file: str) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    if res.get("no_effective_region"):
        findings.append(
            normalize_finding(
                {
                    "code": "visual-diff-all-masked",
                    "severity": "error",
                    "detail": "忽略遮罩覆盖了全部有效像素，无有效比对区域。",
                    "fix": "请收窄 --ignore-regions 遮罩范围后重试。",
                },
                source="yf-design.visual_diff",
                default_file=target_file,
            )
        )
    elif not res.get("ok"):
        findings.append(
            normalize_finding(
                {
                    "code": "visual-diff-threshold-exceeded",
                    "severity": "error",
                    "detail": (
                        f"视觉回归超阈值：SSIM={res.get('ssim', 0):.4f}, "
                        f"差异={res.get('diff_pct', 0):.4f}%, "
                        f"ΔE_P95={res.get('delta_e_p95', 0):.2f} ({res.get('status_reason') or 'diff'})"
                    ),
                    "fix": "请检查差异热力图并确认是否为预期变更，预期变更可通过 approve 晋升基线。",
                },
                source="yf-design.visual_diff",
                default_file=target_file,
            )
        )
    for warn in res.get("legacy_fingerprint_warnings") or []:
        findings.append(
            normalize_finding(
                {
                    "code": "visual-diff-legacy-fingerprint",
                    "severity": "warning",
                    "detail": str(warn),
                    "fix": "请迁移为 v2 颜色+形状指纹。",
                },
                source="yf-design.visual_diff",
                default_file=target_file,
            )
        )
    if res.get("size_mismatch"):
        findings.append(
            normalize_finding(
                {
                    "code": "visual-diff-size-mismatch",
                    "severity": "warning",
                    "detail": f"图像尺寸不一致：{res.get('before_size')} vs {res.get('after_size')}",
                },
                source="yf-design.visual_diff",
                default_file=target_file,
            )
        )
    return findings


def export_compare_sarif(res: dict[str, Any], target_file: str, sarif_out: Path | str) -> str:
    findings = compare_result_to_findings(res, target_file)
    return str(write_sarif_log(sarif_out, findings, tool_name="yf-design-visual-diff"))


def export_suite_sarif(res: dict[str, Any], sarif_out: Path | str) -> str:
    findings: list[dict[str, Any]] = []
    for item in res.get("items") or []:
        rel = str(item.get("rel_path") or "")
        status = str(item.get("status") or "")
        if status == "MISSING":
            findings.append(
                normalize_finding(
                    {
                        "code": "visual-diff-missing",
                        "severity": "error",
                        "detail": f"当前目录缺失基线图像：{rel}",
                    },
                    source="yf-design.visual_diff",
                    default_file=rel,
                )
            )
        elif status == "FAIL":
            findings.extend(compare_result_to_findings(item, rel))
        else:
            for warn in item.get("legacy_fingerprint_warnings") or []:
                findings.append(
                    normalize_finding(
                        {
                            "code": "visual-diff-legacy-fingerprint",
                            "severity": "warning",
                            "detail": str(warn),
                        },
                        source="yf-design.visual_diff",
                        default_file=rel,
                    )
                )
    return str(write_sarif_log(sarif_out, findings, tool_name="yf-design-visual-diff-suite"))


def export_pdf_diff_sarif(res: dict[str, Any], current_pdf: str, sarif_out: Path | str) -> str:
    findings: list[dict[str, Any]] = []
    for page in res.get("pages") or []:
        pnum = page.get("page_num")
        status = str(page.get("status") or "")
        if status == "CHANGED":
            parts: list[str] = []
            if page.get("visual_changed"):
                parts.append(f"视觉差异 {page.get('diff_pct', 0):.4f}% (SSIM={page.get('ssim', 0):.4f})")
            if page.get("text_changed"):
                parts.append(
                    f"文本变更 (+{len(page.get('added_lines') or [])}/-{len(page.get('removed_lines') or [])})"
                )
            findings.append(
                normalize_finding(
                    {
                        "code": "pdf-diff-page-changed",
                        "severity": "error",
                        "detail": f"第 {pnum} 页发生变更：{'，'.join(parts) or '内容不一致'}",
                        "line": pnum,
                    },
                    source="yf-design.visual_diff",
                    default_file=current_pdf,
                )
            )
        elif status == "ADDED_PAGE":
            findings.append(
                normalize_finding(
                    {
                        "code": "pdf-diff-page-added",
                        "severity": "warning",
                        "detail": f"新增第 {pnum} 页（基线无此页）",
                        "line": pnum,
                    },
                    source="yf-design.visual_diff",
                    default_file=current_pdf,
                )
            )
        elif status == "REMOVED_PAGE":
            findings.append(
                normalize_finding(
                    {
                        "code": "pdf-diff-page-removed",
                        "severity": "error",
                        "detail": f"缺失基线第 {pnum} 页",
                        "line": pnum,
                    },
                    source="yf-design.visual_diff",
                    default_file=current_pdf,
                )
            )
    return str(write_sarif_log(sarif_out, findings, tool_name="yf-design-pdf-diff"))
