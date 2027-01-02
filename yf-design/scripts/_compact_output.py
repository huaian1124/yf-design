"""yf-design Agent 精简输出协议（纯标准库，零第三方依赖，MIT License）。

为 CLI / 审计 / 批处理场景提供 10x–25x 的 stdout Token 压缩能力：
- ``is_compact_env()``：通过 ``YF_COMPACT_OUTPUT`` 环境变量启用精简模式；
- ``compact_payload()``：保留核心状态标量与输出路径，汇总 findings 并剥离内联大字段；
- ``format_agent_json()``：可选将无损完整 JSON 落盘至 ``full_report``，同时输出单行压缩摘要。
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# 与 _diagnostics.py 保持一致的严重度映射
_ERROR_TOKENS = frozenset({"error", "err", "p0", "fatal", "critical", "blocker", "block"})
_WARNING_TOKENS = frozenset({"warn", "warning", "p1", "major", "medium"})
_SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}

_TRUTHY_ENV = frozenset({"1", "true", "yes", "on"})

STATUS_SCALAR_KEYS: tuple[str, ...] = (
    "ok",
    "version",
    "target",
    "score",
    "readiness_score",
    "desk_reject_risk",
    "grade",
    "total",
    "succeeded",
    "failed",
    "cross_ref_ok",
    "passed",
    "rc",
)

FILE_PATH_KEYS: tuple[str, ...] = (
    "outputs",
    "files",
    "html_out",
    "sarif_out",
    "pdf_path",
    "docx_path",
    "tex_path",
    "portal_html",
)

FINDING_LIST_KEYS: tuple[str, ...] = (
    "findings",
    "issues",
    "violations",
    "action_items",
)

BULKY_BLOB_KEYS: tuple[str, ...] = (
    "svg",
    "html",
    "raw_html",
    "css",
    "tex_source",
    "raw_text",
    "symbols",
    "acronyms",
    "pages",
    "elements",
)


def is_compact_env() -> bool:
    """Return True when ``YF_COMPACT_OUTPUT`` requests compact Agent output."""
    return os.environ.get("YF_COMPACT_OUTPUT", "").strip().lower() in _TRUTHY_ENV


def _normalize_severity(raw: Any) -> str:
    if raw is None:
        return "info"
    token = str(raw).strip().lower()
    if token in _ERROR_TOKENS:
        return "error"
    if token in _WARNING_TOKENS:
        return "warning"
    return "info"


def _pick_first(mapping: dict[str, Any], keys: tuple[str, ...], default: Any = None) -> Any:
    for key in keys:
        if key in mapping and mapping[key] is not None:
            return mapping[key]
    return default


def _compact_finding(item: Any, max_str_len: int) -> dict[str, Any]:
    if isinstance(item, dict):
        severity = _normalize_severity(_pick_first(item, ("severity", "level", "priority")))
        code = _pick_first(item, ("code", "rule_id", "rule", "id"), "")
        line = _pick_first(item, ("line", "lineno", "line_no"))
        raw_msg = _pick_first(item, ("message", "msg", "text", "description"), "")
        message = str(raw_msg)[:max_str_len]
        return {
            "code": str(code) if code is not None else "",
            "severity": severity,
            "line": line,
            "message": message,
        }
    return {
        "code": "",
        "severity": "info",
        "line": None,
        "message": str(item)[:max_str_len],
    }


def _blob_telemetry(key: str, value: Any) -> tuple[str, int] | None:
    if isinstance(value, (str, bytes)):
        return (f"{key}_chars", len(value))
    if isinstance(value, (list, tuple, set, dict)):
        return (f"{key}_count", len(value))
    return None


def compact_payload(
    payload: Any,
    *,
    max_findings: int = 5,
    max_str_len: int = 160,
) -> Any:
    """Compress verbose CLI/audit/generation JSON dicts for Agent consumption."""
    if not isinstance(payload, dict):
        return payload

    limit_findings = max(0, int(max_findings))
    limit_str = max(1, int(max_str_len))

    out: dict[str, Any] = {}

    for key in STATUS_SCALAR_KEYS:
        if key in payload:
            out[key] = payload[key]

    for key in FILE_PATH_KEYS:
        if key in payload:
            out[key] = payload[key]

    all_findings: list[dict[str, Any]] = []
    has_finding_key = False
    for key in FINDING_LIST_KEYS:
        val = payload.get(key)
        if isinstance(val, list):
            has_finding_key = True
            for item in val:
                all_findings.append(_compact_finding(item, limit_str))

    if has_finding_key:
        counts = {"error": 0, "warning": 0, "info": 0, "total": len(all_findings)}
        for entry in all_findings:
            sev = entry["severity"]
            if sev in ("error", "warning"):
                counts[sev] += 1
            else:
                counts["info"] += 1
        prioritized = sorted(
            all_findings,
            key=lambda e: _SEVERITY_RANK.get(e["severity"], 2),
        )
        out["counts"] = counts
        out["top_findings"] = prioritized[:limit_findings]

    for key in BULKY_BLOB_KEYS:
        if key not in payload:
            continue
        telemetry = _blob_telemetry(key, payload[key])
        if telemetry is not None:
            t_key, t_val = telemetry
            out[t_key] = t_val

    return out


def format_agent_json(
    payload: Any,
    *,
    compact: bool | None = None,
    full_out: str | Path | None = None,
    max_findings: int = 5,
) -> str:
    """Serialize *payload* as compact minified JSON or pretty-printed JSON.

    When *full_out* is given, the complete lossless JSON payload is written to
    that path (UTF-8) and ``"full_report": str(full_out)`` is injected into the
    compact summary.
    """
    use_compact = is_compact_env() if compact is None else bool(compact)

    if full_out is not None:
        out_path = Path(full_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if use_compact:
        summary = compact_payload(payload, max_findings=max_findings)
        if full_out is not None and isinstance(summary, dict):
            summary["full_report"] = str(full_out)
        return json.dumps(summary, ensure_ascii=False, separators=(",", ":"))

    return json.dumps(payload, ensure_ascii=False, indent=2)
