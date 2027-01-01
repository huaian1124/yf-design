"""yf-design v5.50.0 Design System Governance Scorecard (zero new third-party deps).

Scans a project or design-system directory across five weighted governance pillars:
- token_governance (25%)
- accessibility_wcag22 (25%, delegating to ui_audit.audit_paths)
- multi_brand_dark_parity (15%)
- component_registry_readiness (20%)
- asset_svg_hygiene (15%)

Outputs:
- ``ds_scorecard.json`` (structured machine-readable report)
- ``ds_scorecard.html`` (zero-CDN dual-mode executive dashboard with pure-SVG 5-axis radar chart)
- Optional OASIS SARIF 2.1.0 diagnostic report via ``_diagnostics.write_sarif_log``
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as html_lib
import json
import math
import os
from pathlib import Path
import re
from typing import Any

from _common import VERSION as _YF_VERSION
from _diagnostics import write_sarif_log
import ui_audit

DIMENSION_WEIGHTS: dict[str, float] = {
    "token_governance": 0.25,
    "accessibility_wcag22": 0.25,
    "multi_brand_dark_parity": 0.15,
    "component_registry_readiness": 0.20,
    "asset_svg_hygiene": 0.15,
}

DIMENSION_LABELS: dict[str, str] = {
    "token_governance": "令牌治理",
    "accessibility_wcag22": "无障碍 WCAG 2.2",
    "multi_brand_dark_parity": "多品牌与深色对等",
    "component_registry_readiness": "组件注册表就绪度",
    "asset_svg_hygiene": "资产与 SVG 卫生",
}

DIMENSION_SHORT_LABELS: dict[str, str] = {
    "token_governance": "令牌治理",
    "accessibility_wcag22": "WCAG 2.2",
    "multi_brand_dark_parity": "多品牌/深色",
    "component_registry_readiness": "组件注册表",
    "asset_svg_hygiene": "SVG 卫生",
}

_SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    "node_modules",
    ".yf-design-runtime",
    ".venv",
    "venv",
    "_tmp",
    "_visual_diffs",
    "ds_scorecard",
})

_GENERATED_FILENAMES: frozenset[str] = frozenset({
    "ds_scorecard.html",
    "ds_scorecard.json",
    "ds_scorecard.sarif.json",
})

_TW_UTILITY_RE = re.compile(
    r"\b(?:bg|text|border|from|via|to)-(?:blue|indigo|purple|pink|violet|slate|gray|zinc|neutral|sky|emerald|rose|amber|cyan)-\d{2,3}\b"
)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_CSS_VAR_DEF_RE = re.compile(r"--[a-zA-Z0-9_-]+\s*:")
_CSS_VAR_USE_RE = re.compile(r"var\(\s*--[a-zA-Z0-9_-]+")
_SVG_SCRIPT_RE = re.compile(r"<script\b", re.IGNORECASE)
_SVG_EVENT_RE = re.compile(r"\bon[a-z]+\s*=", re.IGNORECASE)
_SVG_VIEWBOX_RE = re.compile(r"\bviewBox\s*=", re.IGNORECASE)
_SVG_BLOAT_RE = re.compile(
    r"(?:xmlns:inkscape|xmlns:sodipodi|xmlns:sketch|inkscape:|sodipodi:|<metadata\b|adobe illustrator)",
    re.IGNORECASE,
)
_SVG_A11Y_RE = re.compile(r"(?:\baria-label\s*=|\baria-hidden\s*=|\brole\s*=\s*['\"]img['\"]|<title\b)", re.IGNORECASE)
_DARK_MODE_RE = re.compile(
    r"(?:prefers-color-scheme\s*:\s*dark|data-theme\s*=\s*['\"]dark['\"]|\[data-theme=['\"]dark['\"]\]|\.dark\b|\"dark\"\s*:)",
    re.IGNORECASE,
)
_LIGHT_DARK_RE = re.compile(
    r"(?:color-scheme\s*:\s*light\s+dark|data-theme\s*=\s*['\"]light['\"]|theme-toggle|toggleTheme)",
    re.IGNORECASE,
)
_MULTI_BRAND_RE = re.compile(
    r"(?:data-brand\s*=|\[data-brand|\"brands\"\s*:|\"themes\"\s*:|multi-brand|brand-theme)",
    re.IGNORECASE,
)
_SEMANTIC_A11Y_RE = re.compile(r"(?:\baria-label\b|\brole\s*=|<main\b|<header\b|<nav\b)", re.IGNORECASE)
_FOCUS_VISIBLE_RE = re.compile(r":focus-visible\b", re.IGNORECASE)
_REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion", re.IGNORECASE)


def _clamp_score(value: float) -> float:
    return round(max(0.0, min(100.0, float(value))), 1)


def _score_to_grade(score: float) -> str:
    if score >= 93.0:
        return "A+"
    if score >= 88.0:
        return "A"
    if score >= 83.0:
        return "A-"
    if score >= 78.0:
        return "B+"
    if score >= 73.0:
        return "B"
    if score >= 68.0:
        return "B-"
    if score >= 60.0:
        return "C"
    return "D"


def _read_text_safe(path: Path, max_bytes: int = 512_000) -> str:
    try:
        with path.open("rb") as fh:
            raw = fh.read(max_bytes)
        return raw.decode("utf-8", errors="ignore")
    except OSError:
        return ""


def _collect_project_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _SKIP_DIRS and not d.lower().endswith("_ui_audit")
        )
        cur = Path(dirpath)
        for fname in sorted(filenames):
            if fname.lower() in _GENERATED_FILENAMES:
                continue
            fpath = cur / fname
            if fpath.is_file():
                files.append(fpath)
    return files


def _rel_str(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _has_dtcg_entries(obj: Any, depth: int = 0) -> bool:
    if depth > 6:
        return False
    if isinstance(obj, dict):
        if "$value" in obj or "$type" in obj:
            return True
        return any(_has_dtcg_entries(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        return any(_has_dtcg_entries(item, depth + 1) for item in obj[:20])
    return False


def _count_dtcg_aliases(text: str) -> int:
    return len(re.findall(r'"\{[a-zA-Z0-9_.-]+\}"', text))


def _score_token_governance(
    root: Path,
    files: list[Path],
    explicit_tokens: Path | None,
) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    score = 0.0

    json_candidates: list[Path] = []
    if explicit_tokens is not None and explicit_tokens.is_file():
        json_candidates.append(explicit_tokens.resolve())
    for f in files:
        low = f.name.lower()
        if low.endswith(".json") and any(k in low for k in ("token", "dtcg", "theme", "brand")):
            if f.resolve() not in {c.resolve() for c in json_candidates}:
                json_candidates.append(f)

    dtcg_files: list[str] = []
    alias_count = 0
    for jf in json_candidates:
        raw = _read_text_safe(jf)
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            findings.append({
                "code": "DS-TOK-INVALID-JSON",
                "severity": "warning",
                "message": f"令牌 JSON 无法解析：{_rel_str(jf, root)}",
                "location": _rel_str(jf, root),
            })
            continue
        if _has_dtcg_entries(data):
            dtcg_files.append(_rel_str(jf, root))
            alias_count += _count_dtcg_aliases(raw)

    if dtcg_files:
        score += 35.0
    else:
        findings.append({
            "code": "DS-TOK-NO-DTCG",
            "severity": "warning",
            "message": "未检测到包含 $value/$type 的 DTCG 设计令牌文件。",
            "location": root.name,
        })

    if alias_count > 0:
        score += 20.0
    elif dtcg_files:
        score += 8.0
        findings.append({
            "code": "DS-TOK-NO-ALIAS",
            "severity": "info",
            "message": "DTCG 令牌未使用语义别名引用（例如 \"{color.brand.primary}\"）。",
            "location": dtcg_files[0],
        })

    css_var_defs = 0
    css_var_uses = 0
    tw_hits = 0
    hex_literals = 0
    for f in files:
        ext = f.suffix.lower()
        if ext not in (".css", ".html", ".htm", ".tsx", ".jsx", ".vue", ".scss"):
            continue
        txt = _read_text_safe(f)
        css_var_defs += len(_CSS_VAR_DEF_RE.findall(txt))
        css_var_uses += len(_CSS_VAR_USE_RE.findall(txt))
        tw_hits += len(_TW_UTILITY_RE.findall(txt))
        hex_literals += len(_HEX_RE.findall(txt))

    if css_var_defs >= 4:
        score += 20.0
    elif css_var_defs > 0:
        score += 10.0
    else:
        findings.append({
            "code": "DS-TOK-NO-CSS-VARS",
            "severity": "warning",
            "message": "样式与页面中未定义 CSS 自定义属性（--token-*）。",
            "location": root.name,
        })

    hygiene_pts = 25.0
    if tw_hits > 0:
        penalty = min(20.0, tw_hits * 3.0)
        hygiene_pts -= penalty
        findings.append({
            "code": "DS-TOK-TAILWIND-DRIFT",
            "severity": "error" if tw_hits >= 5 else "warning",
            "message": f"检测到 {tw_hits} 处疑似 Tailwind 默认色阶类名，建议收敛为语义令牌。",
            "location": root.name,
        })
    if css_var_uses == 0 and hex_literals >= 4:
        hygiene_pts -= min(10.0, hex_literals * 1.2)
        findings.append({
            "code": "DS-TOK-HARDCODED-HEX",
            "severity": "warning",
            "message": f"检测到 {hex_literals} 处硬编码 HEX 颜色且未使用 var(--*) 令牌引用。",
            "location": root.name,
        })
    score += max(0.0, hygiene_pts)

    final_score = _clamp_score(score)
    return {
        "key": "token_governance",
        "label": DIMENSION_LABELS["token_governance"],
        "weight": DIMENSION_WEIGHTS["token_governance"],
        "score": final_score,
        "summary": f"DTCG 文件 {len(dtcg_files)} 个，CSS 变量 {css_var_defs} 个，别名 {alias_count} 处，Tailwind 原色 {tw_hits} 处。",
        "metrics": {
            "dtcg_files": len(dtcg_files),
            "dtcg_aliases": alias_count,
            "css_var_defs": css_var_defs,
            "css_var_uses": css_var_uses,
            "tailwind_default_hits": tw_hits,
            "hex_literals": hex_literals,
        },
        "findings": findings,
    }


def _score_accessibility_wcag22(root: Path, files: list[Path]) -> dict[str, Any]:
    targets = [
        f for f in files
        if f.suffix.lower() in (".html", ".htm", ".css", ".json")
        and f.name.lower() not in _GENERATED_FILENAMES
    ]
    findings: list[dict[str, Any]] = []

    if not targets:
        findings.append({
            "code": "DS-A11Y-NO-TARGETS",
            "severity": "warning",
            "message": "目录中未找到可供 WCAG 2.2 静态核验的 HTML/CSS/JSON 文件。",
            "location": root.name,
        })
        return {
            "key": "accessibility_wcag22",
            "label": DIMENSION_LABELS["accessibility_wcag22"],
            "weight": DIMENSION_WEIGHTS["accessibility_wcag22"],
            "score": 45.0,
            "summary": "无可扫描的 HTML/CSS/JSON 文件。",
            "metrics": {"files_scanned": 0, "error_count": 0, "warning_count": 0},
            "findings": findings,
        }

    audit_res = ui_audit.audit_paths(targets)
    err_cnt = int(audit_res.get("error_count") or 0)
    warn_cnt = int(audit_res.get("warning_count") or 0)

    for item in (audit_res.get("findings") or [])[:12]:
        sev = str(item.get("severity") or "info").lower()
        norm_sev = "error" if sev == "error" else ("warning" if sev in ("warn", "warning") else "info")
        findings.append({
            "code": f"DS-A11Y-{item.get('code') or 'CHECK'}",
            "severity": norm_sev,
            "message": str(item.get("evidence") or item.get("message") or "无障碍静态检查项"),
            "location": str(item.get("location") or root.name),
        })

    base = 100.0 - err_cnt * 18.0 - warn_cnt * 6.0

    # Check progressive WCAG 2.2 signals on HTML/CSS
    html_css = [f for f in targets if f.suffix.lower() in (".html", ".htm", ".css")]
    has_focus = False
    has_motion = False
    for f in html_css:
        txt = _read_text_safe(f)
        if _FOCUS_VISIBLE_RE.search(txt):
            has_focus = True
        if _REDUCED_MOTION_RE.search(txt):
            has_motion = True
    if html_css and not has_focus:
        base -= 6.0
        findings.append({
            "code": "DS-A11Y-NO-FOCUS-VISIBLE",
            "severity": "info",
            "message": "未检测到 :focus-visible 键盘焦点环规则，建议补全。",
            "location": root.name,
        })
    if html_css and not has_motion:
        base -= 4.0
        findings.append({
            "code": "DS-A11Y-NO-REDUCED-MOTION",
            "severity": "info",
            "message": "未检测到 prefers-reduced-motion 减动效媒体查询。",
            "location": root.name,
        })

    final_score = _clamp_score(base)
    return {
        "key": "accessibility_wcag22",
        "label": DIMENSION_LABELS["accessibility_wcag22"],
        "weight": DIMENSION_WEIGHTS["accessibility_wcag22"],
        "score": final_score,
        "summary": f"扫描 {audit_res.get('files_scanned', 0)} 个文件：{err_cnt} 错误 / {warn_cnt} 警告。",
        "metrics": {
            "files_scanned": int(audit_res.get("files_scanned") or 0),
            "error_count": err_cnt,
            "warning_count": warn_cnt,
            "has_focus_visible": has_focus,
            "has_reduced_motion": has_motion,
        },
        "findings": findings,
    }


def _score_multi_brand_dark_parity(root: Path, files: list[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    has_dark = False
    has_color_scheme_toggle = False
    has_multi_brand_syntax = False
    brand_files: list[str] = []

    for f in files:
        ext = f.suffix.lower()
        rel = _rel_str(f, root)
        low_rel = rel.lower()
        if any(seg in low_rel for seg in ("brands/", "themes/", "multi-brand", "multi_brand")):
            brand_files.append(rel)
        if ext not in (".css", ".html", ".htm", ".json", ".scss", ".tsx", ".jsx", ".vue"):
            continue
        txt = _read_text_safe(f)
        if _DARK_MODE_RE.search(txt):
            has_dark = True
        if _LIGHT_DARK_RE.search(txt):
            has_color_scheme_toggle = True
        if _MULTI_BRAND_RE.search(txt):
            has_multi_brand_syntax = True

    score = 0.0
    if has_dark:
        score += 45.0
    else:
        findings.append({
            "code": "DS-THEME-NO-DARK",
            "severity": "warning",
            "message": "未检测到深色模式规则（prefers-color-scheme: dark 或 data-theme=\"dark\"）。",
            "location": root.name,
        })

    if has_color_scheme_toggle:
        score += 20.0
    else:
        findings.append({
            "code": "DS-THEME-NO-SWITCHER",
            "severity": "info",
            "message": "未检测到显式 color-scheme: light dark 或主题切换入口。",
            "location": root.name,
        })

    if brand_files or has_multi_brand_syntax:
        score += 35.0
    else:
        findings.append({
            "code": "DS-THEME-NO-MULTIBRAND",
            "severity": "info",
            "message": "未检测到多品牌主题覆盖层（brands/、themes/ 或 data-brand 规则）。",
            "location": root.name,
        })

    final_score = _clamp_score(score)
    return {
        "key": "multi_brand_dark_parity",
        "label": DIMENSION_LABELS["multi_brand_dark_parity"],
        "weight": DIMENSION_WEIGHTS["multi_brand_dark_parity"],
        "score": final_score,
        "summary": (
            f"深色模式：{'有' if has_dark else '缺'}；"
            f"主题切换：{'有' if has_color_scheme_toggle else '缺'}；"
            f"多品牌层：{len(brand_files)} 文件{'（含语义选择器）' if has_multi_brand_syntax else ''}。"
        ),
        "metrics": {
            "has_dark_mode": has_dark,
            "has_color_scheme_toggle": has_color_scheme_toggle,
            "has_multi_brand_syntax": has_multi_brand_syntax,
            "brand_theme_files": len(brand_files),
        },
        "findings": findings,
    }


def _score_component_registry_readiness(root: Path, files: list[Path]) -> dict[str, Any]:
    findings: list[dict[str, Any]] = []
    registry_files: list[str] = []
    component_files: list[str] = []
    doc_files: list[str] = []
    has_governance_meta = False
    has_tests_or_a11y = False

    for f in files:
        rel = _rel_str(f, root)
        low_name = f.name.lower()
        low_rel = rel.lower()
        ext = f.suffix.lower()

        if ext == ".json" and any(k in low_name for k in ("registry", "manifest", "components", "catalog")):
            registry_files.append(rel)
            txt = _read_text_safe(f)
            if any(k in txt for k in ('"version"', '"schema"', '"$schema"', '"license"', '"description"')):
                has_governance_meta = True

        if ext in (".tsx", ".jsx", ".vue", ".astro", ".d.ts") or "components/" in low_rel:
            component_files.append(rel)

        if ext == ".md" or any(k in low_name for k in ("catalog.html", "guidelines", "index.html", "portal")):
            doc_files.append(rel)

        if "test" in low_rel:
            has_tests_or_a11y = True
        elif ext in (".html", ".htm", ".tsx", ".jsx", ".vue"):
            if _SEMANTIC_A11Y_RE.search(_read_text_safe(f, max_bytes=64_000)):
                has_tests_or_a11y = True

    score = 0.0
    if registry_files:
        score += 30.0
    else:
        findings.append({
            "code": "DS-REG-NO-MANIFEST",
            "severity": "warning",
            "message": "缺少组件注册表或清单文件（如 registry.json / components.json / icons_manifest.json）。",
            "location": root.name,
        })

    if component_files:
        score += 25.0
    else:
        findings.append({
            "code": "DS-REG-NO-COMPONENTS",
            "severity": "warning",
            "message": "未检测到可复用组件源码或 components/ 目录。",
            "location": root.name,
        })

    if doc_files:
        score += 20.0
    else:
        findings.append({
            "code": "DS-REG-NO-DOCS",
            "severity": "info",
            "message": "未检测到组件目录、规范书 HTML 或 README.md 说明文档。",
            "location": root.name,
        })

    if has_governance_meta:
        score += 15.0
    else:
        findings.append({
            "code": "DS-REG-NO-META",
            "severity": "info",
            "message": "注册表/清单缺少 version / $schema / license 等治理元数据。",
            "location": root.name,
        })

    if has_tests_or_a11y:
        score += 10.0

    final_score = _clamp_score(score)
    return {
        "key": "component_registry_readiness",
        "label": DIMENSION_LABELS["component_registry_readiness"],
        "weight": DIMENSION_WEIGHTS["component_registry_readiness"],
        "score": final_score,
        "summary": (
            f"清单 {len(registry_files)} 个，组件文件 {len(component_files)} 个，"
            f"文档 {len(doc_files)} 个。"
        ),
        "metrics": {
            "registry_files": len(registry_files),
            "component_files": len(component_files),
            "doc_files": len(doc_files),
            "has_governance_meta": has_governance_meta,
            "has_tests_or_a11y": has_tests_or_a11y,
        },
        "findings": findings,
    }


def _score_asset_svg_hygiene(root: Path, files: list[Path]) -> dict[str, Any]:
    svg_files = [f for f in files if f.suffix.lower() == ".svg"]
    findings: list[dict[str, Any]] = []

    if not svg_files:
        findings.append({
            "code": "DS-SVG-NONE",
            "severity": "info",
            "message": "目录中未检测到 SVG 矢量资产，SVG 卫生分按基准 55 计。",
            "location": root.name,
        })
        return {
            "key": "asset_svg_hygiene",
            "label": DIMENSION_LABELS["asset_svg_hygiene"],
            "weight": DIMENSION_WEIGHTS["asset_svg_hygiene"],
            "score": 55.0,
            "summary": "未检测到 SVG 矢量资产。",
            "metrics": {
                "svg_count": 0,
                "unsafe_count": 0,
                "missing_viewbox_count": 0,
                "bloat_count": 0,
                "missing_a11y_count": 0,
            },
            "findings": findings,
        }

    score = 100.0
    unsafe_cnt = 0
    missing_vb_cnt = 0
    bloat_cnt = 0
    missing_a11y_cnt = 0

    for sf in svg_files:
        txt = _read_text_safe(sf)
        rel = _rel_str(sf, root)
        if _SVG_SCRIPT_RE.search(txt) or _SVG_EVENT_RE.search(txt):
            unsafe_cnt += 1
            score -= 30.0
            findings.append({
                "code": "DS-SVG-UNSAFE",
                "severity": "error",
                "message": f"SVG 含危险脚本或内联事件处理器：{rel}",
                "location": rel,
            })
        if not _SVG_VIEWBOX_RE.search(txt):
            missing_vb_cnt += 1
            score -= 15.0
            findings.append({
                "code": "DS-SVG-NO-VIEWBOX",
                "severity": "warning",
                "message": f"SVG 缺少 viewBox 属性，影响响应式缩放：{rel}",
                "location": rel,
            })
        if _SVG_BLOAT_RE.search(txt):
            bloat_cnt += 1
            score -= 8.0
            findings.append({
                "code": "DS-SVG-BLOAT",
                "severity": "warning",
                "message": f"SVG 包含编辑器冗余命名空间或元数据：{rel}",
                "location": rel,
            })
        if not _SVG_A11Y_RE.search(txt):
            missing_a11y_cnt += 1
            findings.append({
                "code": "DS-SVG-NO-A11Y",
                "severity": "info",
                "message": f"SVG 建议补充 role=\"img\"、aria-label 或 <title>：{rel}",
                "location": rel,
            })

    if missing_a11y_cnt > 0:
        score -= min(15.0, missing_a11y_cnt * 4.0)

    final_score = _clamp_score(score)
    return {
        "key": "asset_svg_hygiene",
        "label": DIMENSION_LABELS["asset_svg_hygiene"],
        "weight": DIMENSION_WEIGHTS["asset_svg_hygiene"],
        "score": final_score,
        "summary": (
            f"SVG 共 {len(svg_files)} 个：危险 {unsafe_cnt}，缺 viewBox {missing_vb_cnt}，"
            f"冗余 {bloat_cnt}，缺语义标签 {missing_a11y_cnt}。"
        ),
        "metrics": {
            "svg_count": len(svg_files),
            "unsafe_count": unsafe_cnt,
            "missing_viewbox_count": missing_vb_cnt,
            "bloat_count": bloat_cnt,
            "missing_a11y_count": missing_a11y_cnt,
        },
        "findings": findings,
    }


def _build_recommendations(dimensions: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    recs: list[dict[str, Any]] = []
    for key, dim in dimensions.items():
        score = float(dim["score"])
        if score >= 95.0 and not dim["findings"]:
            continue
        priority = "P0" if score < 60.0 else ("P1" if score < 80.0 else "P2")
        for f in dim["findings"][:3]:
            sev = str(f.get("severity") or "info")
            item_pri = "P0" if sev == "error" else priority
            recs.append({
                "dimension": key,
                "dimension_label": dim["label"],
                "priority": item_pri,
                "code": f["code"],
                "action": f["message"],
                "location": f.get("location") or "",
            })
    order = {"P0": 0, "P1": 1, "P2": 2}
    recs.sort(key=lambda r: (order.get(r["priority"], 3), r["dimension"]))
    return recs[:20]


def _render_radar_svg(dimensions: dict[str, dict[str, Any]]) -> str:
    keys = [
        "token_governance",
        "accessibility_wcag22",
        "multi_brand_dark_parity",
        "component_registry_readiness",
        "asset_svg_hygiene",
    ]
    cx, cy, radius = 210.0, 174.0, 102.0
    n = len(keys)

    def pt(angle_idx: int, frac: float) -> tuple[float, float]:
        theta = -math.pi / 2.0 + (2.0 * math.pi * angle_idx) / n
        return (cx + math.cos(theta) * radius * frac, cy + math.sin(theta) * radius * frac)

    rings_svg: list[str] = []
    for frac in (0.25, 0.5, 0.75, 1.0):
        pts = " ".join(f"{pt(i, frac)[0]:.1f},{pt(i, frac)[1]:.1f}" for i in range(n))
        rings_svg.append(
            f'<polygon points="{pts}" fill="none" stroke="var(--border)" stroke-width="1" />'
        )

    axes_svg: list[str] = []
    labels_svg: list[str] = []
    data_pts: list[str] = []
    dots_svg: list[str] = []

    for i, key in enumerate(keys):
        ex, ey = pt(i, 1.0)
        axes_svg.append(
            f'<line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}" '
            'stroke="var(--border)" stroke-width="1" stroke-dasharray="3 3" />'
        )
        lx, ly = pt(i, 1.30)
        anchor = "middle"
        if lx < cx - 20:
            anchor = "end"
        elif lx > cx + 20:
            anchor = "start"
        score_val = float(dimensions[key]["score"])
        short = html_lib.escape(DIMENSION_SHORT_LABELS[key])
        labels_svg.append(
            f'<text x="{lx:.1f}" y="{ly - 4:.1f}" text-anchor="{anchor}" '
            'fill="var(--fg)" font-size="12" font-weight="600">'
            f'{short}</text>'
            f'<text x="{lx:.1f}" y="{ly + 12:.1f}" text-anchor="{anchor}" '
            'fill="var(--muted)" font-size="11">'
            f'{score_val:.0f}/100</text>'
        )

        frac = max(0.06, min(1.0, score_val / 100.0))
        dx, dy = pt(i, frac)
        data_pts.append(f"{dx:.1f},{dy:.1f}")
        dots_svg.append(
            f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="4.5" '
            'fill="var(--accent)" stroke="var(--surface)" stroke-width="1.5" />'
        )

    poly_points = " ".join(data_pts)
    return (
        '<svg viewBox="0 0 420 340" class="radar-svg" role="img" '
        'aria-labelledby="radar-title radar-desc">'
        '<title id="radar-title">设计系统 5 维治理雷达图</title>'
        '<desc id="radar-desc">展示令牌治理、WCAG 2.2、多品牌与深色对等、组件注册表就绪度及 SVG 卫生五项评分。</desc>'
        + "".join(rings_svg)
        + "".join(axes_svg)
        + f'<polygon points="{poly_points}" fill="var(--accent-soft)" stroke="var(--accent)" stroke-width="2.2" />'
        + "".join(dots_svg)
        + "".join(labels_svg)
        + "</svg>"
    )


def _render_scorecard_html(payload: dict[str, Any], *, palette_name: str = "warm-editorial") -> str:
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    acc_hex = str(theme.get("accent") or "#B84A27")
    sem_tokens = palette_mod.build_semantic_tokens(acc_hex)
    light_vars = palette_mod.build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = palette_mod.build_mode_vars(sem_tokens["dark"], is_dark=True)

    brand = html_lib.escape(str(payload.get("brand_name") or "yf-design"))
    overall = float(payload.get("overall_score") or 0.0)
    grade = html_lib.escape(str(payload.get("grade") or "D"))
    proj_dir = html_lib.escape(str(payload.get("project_dir") or ""))
    generated_at = html_lib.escape(str(payload.get("generated_at_utc") or ""))
    version = html_lib.escape(str(payload.get("version") or f"v{_YF_VERSION}"))
    dimensions: dict[str, dict[str, Any]] = payload.get("dimensions") or {}
    recs: list[dict[str, Any]] = payload.get("recommendations") or []

    grade_cls = "status-pass" if overall >= 80 else ("status-warn" if overall >= 60 else "status-fail")
    radar_svg = _render_radar_svg(dimensions)

    pillar_cards: list[str] = []
    for key in (
        "token_governance",
        "accessibility_wcag22",
        "multi_brand_dark_parity",
        "component_registry_readiness",
        "asset_svg_hygiene",
    ):
        dim = dimensions[key]
        d_score = float(dim["score"])
        d_weight = int(round(float(dim["weight"]) * 100))
        d_cls = "status-pass" if d_score >= 80 else ("status-warn" if d_score >= 60 else "status-fail")
        d_label = html_lib.escape(str(dim["label"]))
        d_sum = html_lib.escape(str(dim["summary"]))
        pillar_cards.append(
            f'<article class="pillar-card">'
            f'<div class="pillar-head">'
            f'<h3 class="pillar-title">{d_label}</h3>'
            f'<span class="badge {d_cls}">权重 {d_weight}%</span>'
            f'</div>'
            f'<p class="pillar-score">{d_score:.1f}<span>/100</span></p>'
            f'<div class="bar-track" aria-hidden="true"><div class="bar-fill" style="width:{d_score:.1f}%"></div></div>'
            f'<p class="pillar-summary">{d_sum}</p>'
            f'</article>'
        )

    if recs:
        rec_items = "".join(
            f'<li class="rec-item">'
            f'<span class="rec-pri pri-{html_lib.escape(str(r["priority"]).lower())}">{html_lib.escape(str(r["priority"]))}</span>'
            f'<div class="rec-body">'
            f'<strong>{html_lib.escape(str(r["dimension_label"]))} · {html_lib.escape(str(r["code"]))}</strong>'
            f'<p>{html_lib.escape(str(r["action"]))}</p>'
            f'</div>'
            f'</li>'
            for r in recs
        )
        rec_html = f'<ul class="rec-list">{rec_items}</ul>'
    else:
        rec_html = '<p class="empty-pass">所有 5 维治理检查均无待整改项，设计系统处于高成熟度状态。</p>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{brand} · 设计系统治理评分卡</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: {light_vars["--bg"]};
    --surface: {light_vars["--surface"]};
    --fg: {light_vars["--fg"]};
    --muted: {light_vars["--fg-sec"]};
    --border: {light_vars["--border"]};
    --accent: {light_vars["--accent"]};
    --accent-soft: color-mix(in srgb, {light_vars["--accent"]} 18%, transparent);
    --pass-bg: {light_vars["--pass-bg"]};
    --pass-fg: {light_vars["--pass-fg"]};
    --warn-bg: {light_vars["--warn-bg"]};
    --warn-fg: {light_vars["--warn-fg"]};
    --fail-bg: {light_vars["--fail-bg"]};
    --fail-fg: {light_vars["--fail-fg"]};
    --shadow: 0 2px 12px rgba(0, 0, 0, 0.06);
  }}
  @media (prefers-color-scheme: dark) {{
    :root:not([data-theme="light"]) {{
      --bg: {dark_vars["--bg"]};
      --surface: {dark_vars["--surface"]};
      --fg: {dark_vars["--fg"]};
      --muted: {dark_vars["--fg-sec"]};
      --border: {dark_vars["--border"]};
      --accent: {dark_vars["--accent"]};
      --accent-soft: color-mix(in srgb, {dark_vars["--accent"]} 26%, transparent);
      --pass-bg: {dark_vars["--pass-bg"]};
      --pass-fg: {dark_vars["--pass-fg"]};
      --warn-bg: {dark_vars["--warn-bg"]};
      --warn-fg: {dark_vars["--warn-fg"]};
      --fail-bg: {dark_vars["--fail-bg"]};
      --fail-fg: {dark_vars["--fail-fg"]};
      --shadow: 0 4px 18px rgba(0, 0, 0, 0.30);
    }}
  }}
  :root[data-theme="dark"] {{
    color-scheme: dark;
    --bg: {dark_vars["--bg"]};
    --surface: {dark_vars["--surface"]};
    --fg: {dark_vars["--fg"]};
    --muted: {dark_vars["--fg-sec"]};
    --border: {dark_vars["--border"]};
    --accent: {dark_vars["--accent"]};
    --accent-soft: color-mix(in srgb, {dark_vars["--accent"]} 26%, transparent);
    --pass-bg: {dark_vars["--pass-bg"]};
    --pass-fg: {dark_vars["--pass-fg"]};
    --warn-bg: {dark_vars["--warn-bg"]};
    --warn-fg: {dark_vars["--warn-fg"]};
    --fail-bg: {dark_vars["--fail-bg"]};
    --fail-fg: {dark_vars["--fail-fg"]};
    --shadow: 0 4px 18px rgba(0, 0, 0, 0.30);
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    font-size: 16px;
    line-height: 1.55;
    overflow-x: clip;
  }}
  .page {{ max-width: 1080px; margin: 0 auto; padding: 24px 16px 48px; }}
  .hero {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 24px 20px;
    box-shadow: var(--shadow);
  }}
  .hero-top {{ display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px; }}
  .eyebrow {{ margin: 0; font-size: 0.875rem; font-weight: 600; color: var(--muted); }}
  .theme-btn {{
    appearance: none;
    background: var(--bg);
    color: var(--fg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 14px;
    min-height: 36px;
    font-size: 0.875rem;
    font-weight: 600;
    cursor: pointer;
  }}
  .theme-btn:focus-visible {{ outline: 3px solid var(--accent); outline-offset: 2px; }}
  h1 {{ margin: 12px 0 8px; font-size: 1.75rem; line-height: 1.25; }}
  h2 {{ margin: 0 0 14px; font-size: 1.25rem; line-height: 1.3; }}
  .hero-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
    gap: 20px;
    align-items: center;
    margin-top: 16px;
  }}
  .score-box {{ display: flex; flex-direction: column; gap: 10px; }}
  .score-line {{ display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; }}
  .score-num {{ font-size: 3rem; font-weight: 800; line-height: 1; }}
  .grade-pill {{
    display: inline-block;
    padding: 6px 14px;
    border-radius: 999px;
    font-size: 1.05rem;
    font-weight: 700;
    border: 1px solid currentColor;
  }}
  .status-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
  .status-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .status-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
  .meta-text {{ margin: 0; font-size: 0.875rem; color: var(--muted); overflow-wrap: anywhere; }}
  .radar-wrap {{
    display: flex;
    justify-content: center;
    background: var(--bg);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 8px;
  }}
  .radar-svg {{ width: 100%; max-width: 420px; height: auto; display: block; }}
  .section-block {{ margin-top: 28px; }}
  .pillar-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 14px;
  }}
  .pillar-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    box-shadow: var(--shadow);
  }}
  .pillar-head {{ display: flex; justify-content: space-between; align-items: center; gap: 8px; }}
  .pillar-title {{ margin: 0; font-size: 1rem; }}
  .badge {{ font-size: 0.75rem; font-weight: 700; padding: 3px 8px; border-radius: 999px; white-space: nowrap; }}
  .pillar-score {{ margin: 10px 0 8px; font-size: 1.8rem; font-weight: 800; line-height: 1.1; }}
  .pillar-score span {{ font-size: 0.95rem; color: var(--muted); font-weight: 600; margin-left: 2px; }}
  .bar-track {{ width: 100%; height: 8px; border-radius: 999px; background: var(--bg); border: 1px solid var(--border); overflow: hidden; }}
  .bar-fill {{ height: 100%; background: var(--accent); border-radius: 999px; }}
  .pillar-summary {{ margin: 10px 0 0; font-size: 0.875rem; color: var(--muted); }}
  .rec-list {{ list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }}
  .rec-item {{
    display: flex;
    gap: 12px;
    align-items: flex-start;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
  }}
  .rec-pri {{
    font-size: 0.75rem;
    font-weight: 800;
    padding: 3px 8px;
    border-radius: 6px;
    white-space: nowrap;
  }}
  .pri-p0 {{ background: var(--fail-bg); color: var(--fail-fg); }}
  .pri-p1 {{ background: var(--warn-bg); color: var(--warn-fg); }}
  .pri-p2 {{ background: var(--pass-bg); color: var(--pass-fg); }}
  .rec-body strong {{ display: block; font-size: 0.92rem; margin-bottom: 4px; }}
  .rec-body p {{ margin: 0; font-size: 0.875rem; color: var(--muted); overflow-wrap: anywhere; }}
  .empty-pass {{
    background: var(--pass-bg);
    color: var(--pass-fg);
    border: 1px solid currentColor;
    border-radius: 10px;
    padding: 14px 16px;
    margin: 0;
    font-weight: 600;
  }}
  @media (prefers-reduced-motion: reduce) {{
    * {{ transition: none !important; animation: none !important; }}
  }}
</style>
</head>
<body>
<div class="page">
  <header class="hero">
    <div class="hero-top">
      <p class="eyebrow">YF-DESIGN · DESIGN SYSTEM GOVERNANCE SCORECARD · {version}</p>
      <button type="button" class="theme-btn" id="themeBtn" aria-label="切换浅色或深色主题">切换主题</button>
    </div>
    <h1>{brand} 设计系统治理评分卡</h1>
    <div class="hero-grid">
      <div class="score-box">
        <div class="score-line">
          <span class="score-num">{overall:.1f}</span>
          <span class="grade-pill {grade_cls}">等级 {grade}</span>
        </div>
        <p class="meta-text">目标目录：{proj_dir}</p>
        <p class="meta-text">生成时间（UTC）：{generated_at}</p>
      </div>
      <div class="radar-wrap">
        {radar_svg}
      </div>
    </div>
  </header>

  <main>
    <section class="section-block" aria-labelledby="pillars-heading">
      <h2 id="pillars-heading">五大治理支柱</h2>
      <div class="pillar-grid">
        {"".join(pillar_cards)}
      </div>
    </section>

    <section class="section-block" aria-labelledby="recs-heading">
      <h2 id="recs-heading">优先整改清单</h2>
      {rec_html}
    </section>
  </main>
</div>
<script>
  (function () {{
    var btn = document.getElementById("themeBtn");
    if (!btn) return;
    btn.addEventListener("click", function () {{
      var root = document.documentElement;
      var cur = root.getAttribute("data-theme");
      var isDark = cur === "dark" || (!cur && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
      root.setAttribute("data-theme", isDark ? "light" : "dark");
    }});
  }})();
</script>
</body>
</html>
"""


def build_ds_scorecard(
    project_dir: Path | str,
    *,
    out_dir: Path | str | None = None,
    tokens_path: Path | str | None = None,
    brand_name: str = "yf-design",
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """Scan ``project_dir`` and generate the 5-axis Design System Governance Scorecard."""
    root = Path(project_dir).resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"项目目录不存在：{root}")

    target_out = Path(out_dir).resolve() if out_dir is not None else (root / "ds_scorecard")
    target_out.mkdir(parents=True, exist_ok=True)
    explicit_tokens = Path(tokens_path).resolve() if tokens_path is not None else None

    files = _collect_project_files(root)

    dimensions: dict[str, dict[str, Any]] = {
        "token_governance": _score_token_governance(root, files, explicit_tokens),
        "accessibility_wcag22": _score_accessibility_wcag22(root, files),
        "multi_brand_dark_parity": _score_multi_brand_dark_parity(root, files),
        "component_registry_readiness": _score_component_registry_readiness(root, files),
        "asset_svg_hygiene": _score_asset_svg_hygiene(root, files),
    }

    overall_score = round(
        sum(float(dimensions[k]["score"]) * DIMENSION_WEIGHTS[k] for k in DIMENSION_WEIGHTS),
        1,
    )
    grade = _score_to_grade(overall_score)
    recommendations = _build_recommendations(dimensions)

    all_findings: list[dict[str, Any]] = []
    for dim in dimensions.values():
        for item in dim["findings"]:
            all_findings.append({
                "code": item["code"],
                "severity": item["severity"],
                "message": item["message"],
                "location": item.get("location") or "",
                "rule": dim["key"],
            })

    payload: dict[str, Any] = {
        "schema": "yf-design.ds-scorecard.v1",
        "version": f"v{_YF_VERSION}",
        "brand_name": str(brand_name or "yf-design").strip() or "yf-design",
        "project_dir": str(root),
        "out_dir": str(target_out),
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "files_scanned": len(files),
        "overall_score": overall_score,
        "grade": grade,
        "weights": dict(DIMENSION_WEIGHTS),
        "dimensions": dimensions,
        "recommendations": recommendations,
        "finding_count": len(all_findings),
    }

    json_path = target_out / "ds_scorecard.json"
    html_path = target_out / "ds_scorecard.html"
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    html_path.write_text(_render_scorecard_html(payload), encoding="utf-8")

    payload["json_path"] = str(json_path)
    payload["html_path"] = str(html_path)

    if sarif_out is not None:
        sarif_path = write_sarif_log(
            sarif_out,
            all_findings,
            tool_name="yf-design-ds-scorecard",
            tool_version=_YF_VERSION,
        )
        payload["sarif_path"] = str(sarif_path)
    else:
        payload["sarif_path"] = None

    return payload


def register_ds_scorecard_subparser(sub: Any) -> Any:
    """在 project_bundle CLI 上注册 ds-scorecard 子命令。"""
    p_ds = sub.add_parser("ds-scorecard", help="生成设计系统 5 维治理评分卡（JSON / SARIF / 双模式雷达图 HTML）")
    p_ds.add_argument("project_dir", type=Path, help="待评估的项目或设计系统目录")
    p_ds.add_argument("--out-dir", type=Path, default=None, help="评分卡输出目录（默认写入 project_dir/ds_scorecard）")
    p_ds.add_argument("--tokens", type=Path, default=None, help="可选：显式指定 DTCG 令牌 JSON 文件路径")
    p_ds.add_argument("--brand", default="yf-design", help="品牌名称（默认 yf-design）")
    p_ds.add_argument("--sarif", type=Path, default=None, help="可选：导出 OASIS SARIF 2.1.0 诊断报告路径")
    p_ds.add_argument("--min-score", type=float, default=80.0, help="最低通过总分门禁（默认 80）")
    p_ds.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")
    return p_ds


def run_ds_scorecard_cli(args: Any) -> int:
    """执行 project_bundle ds-scorecard CLI 分发。"""
    result = build_ds_scorecard(
        args.project_dir,
        out_dir=args.out_dir,
        tokens_path=args.tokens,
        brand_name=args.brand,
        sarif_out=args.sarif,
    )
    passed = float(result["overall_score"]) >= float(args.min_score)
    result["min_score"] = float(args.min_score)
    result["passed_gate"] = passed
    if args.as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        status = "PASS" if passed else "FAIL"
        print(
            f"[yf-design ds-scorecard] {status} | 总分：{result['overall_score']}/100 ({result['grade']}) | "
            f"看板：{result['html_path']}"
        )
    return 0 if passed else 1


__all__ = [
    "DIMENSION_LABELS",
    "DIMENSION_WEIGHTS",
    "build_ds_scorecard",
]
