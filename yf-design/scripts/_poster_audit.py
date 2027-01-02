"""yf-design v5.42.0 海报与社媒卡片 Playwright 几何防爆框自检、DOM 缩字自愈与 SARIF 2.1.0 导出。

纯标准库 + 传入的 Playwright `page` 对象，零新增第三方依赖：
- audit_poster_geometry: 检测 PST001-TEXT-CLIPPED（溢框/裁切）与 PST002-ELEMENT-OVERLAP（前景元素交叠）；
- auto_fit_poster_dom: 针对 PST001 溢出字段渐进/二分微调字号与行高并守住 min_font_px 底线；
- export_poster_sarif: 复用 _diagnostics.py 导出标准 OASIS SARIF 2.1.0 JSON。
"""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import _diagnostics

_AUDIT_JS = r"""(opts) => {
    const rootSelector = opts.rootSelector || '[data-yf-poster]';
    const fieldSelector = opts.fieldSelector || '[data-yf-edit]';
    const overlapSelector = opts.overlapSelector || null;
    const safeMargin = Math.max(0, Number(opts.safeMarginPx || 0));
    const overlapThreshold = Number(opts.overlapThreshold ?? 0.08);

    const root = document.querySelector(rootSelector) || document.body;
    const rootBox = root.getBoundingClientRect();
    const canvasW = Math.round(rootBox.width);
    const canvasH = Math.round(rootBox.height);
    const canvasArea = Math.max(1, rootBox.width * rootBox.height);

    const isVisible = (el) => {
        if (!el || el.nodeType !== 1) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        if (parseFloat(st.opacity || '1') <= 0.01) return false;
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
    };

    const getFieldLabel = (el, idx) => {
        const edit = el.dataset ? (el.dataset.yfEdit || el.dataset.yfLayer || '') : '';
        if (edit) return edit;
        if (el.id) return '#' + el.id;
        const cls = (typeof el.className === 'string' ? el.className.trim().split(/\s+/).filter(Boolean).slice(0, 2).join('.') : '');
        const tag = (el.tagName || 'el').toLowerCase();
        return cls ? `${tag}.${cls}#${idx}` : `${tag}#${idx}`;
    };

    const relBbox = (rect) => [
        Math.round(rect.left - rootBox.left),
        Math.round(rect.top - rootBox.top),
        Math.round(rect.width),
        Math.round(rect.height),
    ];

    const intersectArea = (a, b) => {
        const x1 = Math.max(a.left, b.left);
        const y1 = Math.max(a.top, b.top);
        const x2 = Math.min(a.right, b.right);
        const y2 = Math.min(a.bottom, b.bottom);
        if (x2 <= x1 || y2 <= y1) return 0;
        return (x2 - x1) * (y2 - y1);
    };

    const fields = [...root.querySelectorAll(fieldSelector)];
    const visibleFields = [];
    const issues = [];

    const boundLeft = rootBox.left + safeMargin - 1;
    const boundTop = rootBox.top + safeMargin - 1;
    const boundRight = rootBox.right - safeMargin + 1;
    const boundBottom = rootBox.bottom - safeMargin + 1;

    fields.forEach((el, idx) => {
        if (!isVisible(el)) return;
        const st = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        const label = getFieldLabel(el, idx);
        const bbox = relBbox(rect);

        visibleFields.push({ el, idx, label, rect, bbox, kind: 'field' });

        // PST001: check overflow clipping inside element box
        const clipY = st.overflowY !== 'visible' && el.clientHeight > 0 && (el.scrollHeight > el.clientHeight + 2);
        const clipX = st.overflowX !== 'visible' && el.clientWidth > 0 && (el.scrollWidth > el.clientWidth + 2);

        // PST001: check text Range rects outside canvas bounds (minus safeMargin)
        let outsideCanvas = false;
        let overflowReasons = [];
        if (clipY) overflowReasons.push(`垂直溢出(${Math.round(el.scrollHeight)}px>${Math.round(el.clientHeight)}px)`);
        if (clipX) overflowReasons.push(`水平溢出(${Math.round(el.scrollWidth)}px>${Math.round(el.clientWidth)}px)`);

        const text = (el.innerText || '').trim();
        if (text) {
            const range = document.createRange();
            range.selectNodeContents(el);
            const rects = [...range.getClientRects()].filter(r => r.width > 0.5 && r.height > 0.5);
            for (const r of rects) {
                if (r.left < boundLeft || r.top < boundTop || r.right > boundRight || r.bottom > boundBottom) {
                    outsideCanvas = true;
                    break;
                }
            }
            if (outsideCanvas) {
                overflowReasons.push('文本越出画布安全边界');
            }
        }

        if (clipY || clipX || outsideCanvas) {
            issues.push({
                code: 'PST001-TEXT-CLIPPED',
                severity: 'error',
                field: label,
                field_index: idx,
                bbox,
                message: `字段 "${label}" 发生文本裁切或越界：${overflowReasons.join('；')}`,
                suggestion: '精简文案、增大容器尺寸，或启用 auto_fit 自动微调字号与行高。',
            });
        }
    });

    // Collect foreground media / QR candidates for overlap check
    const mediaQuery = overlapSelector || 'img, svg[data-yf-qr], [data-yf-qr]';
    const mediaCandidates = [...root.querySelectorAll(mediaQuery)];
    const fgMedia = [];
    const seenMedia = new Set();

    mediaCandidates.forEach((el, mIdx) => {
        if (seenMedia.has(el)) return;
        seenMedia.add(el);
        if (!isVisible(el)) return;
        const st = getComputedStyle(el);
        if (st.pointerEvents === 'none') return;
        const zRaw = st.zIndex;
        if (zRaw !== 'auto') {
            const zNum = parseInt(zRaw, 10);
            if (!Number.isNaN(zNum) && zNum < 0) return;
        }
        const rect = el.getBoundingClientRect();
        const area = rect.width * rect.height;
        // Exclude full-canvas decorative background images (>55% of canvas area)
        if (area / canvasArea > 0.55) return;
        fgMedia.push({
            el,
            label: getFieldLabel(el, mIdx),
            rect,
            bbox: relBbox(rect),
            kind: 'media',
        });
    });

    // PST002: field <-> field overlap (non-ancestor/descendant)
    for (let i = 0; i < visibleFields.length; i++) {
        for (let j = i + 1; j < visibleFields.length; j++) {
            const a = visibleFields[i];
            const b = visibleFields[j];
            if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
            const inter = intersectArea(a.rect, b.rect);
            if (inter <= 0) continue;
            const minArea = Math.min(a.rect.width * a.rect.height, b.rect.width * b.rect.height);
            if (minArea <= 0) continue;
            const ratio = inter / minArea;
            if (ratio > overlapThreshold) {
                issues.push({
                    code: 'PST002-ELEMENT-OVERLAP',
                    severity: 'warning',
                    field: `${a.label} <-> ${b.label}`,
                    bbox: [
                        Math.round(Math.max(a.rect.left, b.rect.left) - rootBox.left),
                        Math.round(Math.max(a.rect.top, b.rect.top) - rootBox.top),
                        Math.round(Math.min(a.rect.right, b.rect.right) - Math.max(a.rect.left, b.rect.left)),
                        Math.round(Math.min(a.rect.bottom, b.rect.bottom) - Math.max(a.rect.top, b.rect.top)),
                    ],
                    overlap_ratio: Math.round(ratio * 1000) / 1000,
                    message: `文本元素 "${a.label}" 与 "${b.label}" 发生交叠（占比 ${(ratio * 100).toFixed(1)}%）`,
                    suggestion: '调整元素定位、外边距或容器高度以消除视觉遮挡。',
                });
            }
        }
    }

    // PST002: field <-> foreground media/QR overlap
    for (const f of visibleFields) {
        for (const m of fgMedia) {
            if (f.el === m.el || f.el.contains(m.el) || m.el.contains(f.el)) continue;
            const inter = intersectArea(f.rect, m.rect);
            if (inter <= 0) continue;
            const minArea = Math.min(f.rect.width * f.rect.height, m.rect.width * m.rect.height);
            if (minArea <= 0) continue;
            const ratio = inter / minArea;
            if (ratio > overlapThreshold) {
                issues.push({
                    code: 'PST002-ELEMENT-OVERLAP',
                    severity: 'warning',
                    field: `${f.label} <-> ${m.label}`,
                    bbox: [
                        Math.round(Math.max(f.rect.left, m.rect.left) - rootBox.left),
                        Math.round(Math.max(f.rect.top, m.rect.top) - rootBox.top),
                        Math.round(Math.min(f.rect.right, m.rect.right) - Math.max(f.rect.left, m.rect.left)),
                        Math.round(Math.min(f.rect.bottom, m.rect.bottom) - Math.max(f.rect.top, m.rect.top)),
                    ],
                    overlap_ratio: Math.round(ratio * 1000) / 1000,
                    message: `文本元素 "${f.label}" 与前景元素 "${m.label}" 发生交叠（占比 ${(ratio * 100).toFixed(1)}%）`,
                    suggestion: '拉开文本与图片/二维码间距，避免遮挡主体或扫码区域。',
                });
            }
        }
    }

    let errorCount = 0;
    let warningCount = 0;
    for (const item of issues) {
        if (item.severity === 'error') errorCount++;
        else if (item.severity === 'warning') warningCount++;
    }

    return {
        passed: errorCount === 0,
        error_count: errorCount,
        warning_count: warningCount,
        issues,
        canvas: { width: canvasW, height: canvasH },
    };
}"""

_SHRINK_FIELDS_JS = r"""(opts) => {
    const rootSelector = opts.rootSelector || '[data-yf-poster]';
    const fieldSelector = opts.fieldSelector || '[data-yf-edit]';
    const indices = opts.indices || [];
    const minFontPx = Number(opts.minFontPx ?? 12.0);
    const shrinkFactor = Number(opts.shrinkFactor ?? 0.90);

    const root = document.querySelector(rootSelector) || document.body;
    const fields = [...root.querySelectorAll(fieldSelector)];
    const changed = [];

    for (const idx of indices) {
        const el = fields[idx];
        if (!el) continue;
        const st = getComputedStyle(el);
        const curPx = parseFloat(st.fontSize || '16');
        if (!Number.isFinite(curPx) || curPx <= minFontPx + 0.05) continue;

        const nextPx = Math.max(minFontPx, Math.round(curPx * shrinkFactor * 100) / 100);
        if (nextPx >= curPx - 0.01) continue;

        el.style.fontSize = `${nextPx}px`;

        const curLh = parseFloat(st.lineHeight || '');
        if (Number.isFinite(curLh) && curPx > 0) {
            const curRatio = curLh / curPx;
            if (curRatio > 1.15) {
                const nextRatio = Math.max(1.15, curRatio - 0.05);
                el.style.lineHeight = nextRatio.toFixed(3);
            }
        }

        const label = (el.dataset && (el.dataset.yfEdit || el.dataset.yfLayer)) || el.id || `${el.tagName.toLowerCase()}#${idx}`;
        changed.push({
            field_index: idx,
            field: label,
            from_px: Math.round(curPx * 100) / 100,
            to_px: Math.round(nextPx * 100) / 100,
        });
    }
    return changed;
}"""


def audit_poster_geometry(
    page: Any,
    *,
    root_selector: str = "[data-yf-poster]",
    field_selector: str = "[data-yf-edit]",
    overlap_selector: str | None = None,
    safe_margin_px: float = 0.0,
    overlap_threshold: float = 0.08,
) -> dict[str, Any]:
    """在真实 Chromium DOM 中执行海报/卡片几何防爆框与前景元素交叠审计。"""
    return page.evaluate(
        _AUDIT_JS,
        {
            "rootSelector": root_selector,
            "fieldSelector": field_selector,
            "overlapSelector": overlap_selector,
            "safeMarginPx": float(safe_margin_px),
            "overlapThreshold": float(overlap_threshold),
        },
    )


def auto_fit_poster_dom(
    page: Any,
    *,
    root_selector: str = "[data-yf-poster]",
    field_selector: str = "[data-yf-edit]",
    min_font_px: float = 12.0,
    max_steps: int = 8,
    shrink_factor: float = 0.90,
) -> dict[str, Any]:
    """针对 PST001-TEXT-CLIPPED 溢出字段渐进微调字号与行高，守住 min_font_px 底线。"""
    before = audit_poster_geometry(
        page,
        root_selector=root_selector,
        field_selector=field_selector,
    )
    current = before
    tracked: dict[int, dict[str, Any]] = {}

    eff_min_px = max(6.0, float(min_font_px))
    eff_factor = min(0.98, max(0.50, float(shrink_factor)))
    eff_steps = max(1, int(max_steps))

    for _ in range(eff_steps):
        clipped_indices = sorted({
            int(item["field_index"])
            for item in current.get("issues", [])
            if item.get("code") == "PST001-TEXT-CLIPPED" and "field_index" in item
        })
        if not clipped_indices:
            break

        step_changes = page.evaluate(
            _SHRINK_FIELDS_JS,
            {
                "rootSelector": root_selector,
                "fieldSelector": field_selector,
                "indices": clipped_indices,
                "minFontPx": eff_min_px,
                "shrinkFactor": eff_factor,
            },
        )
        if not step_changes:
            break

        for ch in step_changes:
            idx = int(ch["field_index"])
            if idx not in tracked:
                tracked[idx] = {
                    "field": ch["field"],
                    "from_px": ch["from_px"],
                    "to_px": ch["to_px"],
                }
            else:
                tracked[idx]["to_px"] = ch["to_px"]

        current = audit_poster_geometry(
            page,
            root_selector=root_selector,
            field_selector=field_selector,
        )

    adjustments = list(tracked.values())
    return {
        "applied": bool(adjustments),
        "before": before,
        "after": current,
        "adjustments": adjustments,
    }


def export_poster_sarif(
    audit_or_issues: dict[str, Any] | list[dict[str, Any]],
    source_path: str | Path,
    sarif_path: str | Path,
    *,
    tool_name: str = "yf-design-poster-audit",
) -> Path:
    """将几何审计报告或 issues 列表导出为合法 OASIS SARIF 2.1.0 JSON 文件。"""
    if isinstance(audit_or_issues, dict):
        raw_issues = list(audit_or_issues.get("issues") or [])
    else:
        raw_issues = list(audit_or_issues or [])

    default_file = str(source_path)
    findings: list[dict[str, Any]] = []
    for raw in raw_issues:
        if not isinstance(raw, dict):
            continue
        item = dict(raw)
        item.setdefault("source", tool_name)
        if default_file and not item.get("file"):
            item["file"] = default_file
        findings.append(
            _diagnostics.normalize_finding(
                item,
                source=tool_name,
                default_file=default_file,
            )
        )

    return _diagnostics.write_sarif_log(
        sarif_path,
        findings,
        tool_name=tool_name,
        tool_version="5.42.0",
    )


def audit_poster_pixel_contrast(
    page: Any,
    screenshot_path: Path | str,
    *,
    root_selector: str = "[data-yf-poster]",
    max_luma_std: float = 0.22,
    worst_factor: float = 0.85,
    allow_busy_bg: bool = False,
) -> dict[str, Any]:
    """执行海报像素级复杂背景文字对比度审计，并映射为 PST003/PST004 诊断码。"""
    import _pixel_contrast

    result = _pixel_contrast.audit_page_pixel_contrast(
        page,
        screenshot_path,
        root_selector=root_selector,
        max_luma_std=max_luma_std,
        worst_factor=worst_factor,
        allow_busy_bg=allow_busy_bg,
        code_prefix="PST",
    )
    mapped_issues: list[dict[str, Any]] = []
    for raw_issue in result.get("issues") or []:
        if not isinstance(raw_issue, dict):
            continue
        item = dict(raw_issue)
        code = str(item.get("code", ""))
        if code.endswith("-PIXEL-CONTRAST"):
            item["code"] = "PST003-PIXEL-CONTRAST"
        elif code.endswith("-BUSY-BG"):
            item["code"] = "PST004-BUSY-BG"
        mapped_issues.append(item)
    result["issues"] = mapped_issues
    return result
