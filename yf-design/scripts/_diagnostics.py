"""yf-design 统一诊断契约与 OASIS SARIF 2.1.0 导出模块（纯标准库，零第三方依赖）。

对标 OASIS SARIF 2.1.0（microsoft/sarif-tools），将各子模块（brand_dna、
placeholder_leaks、ui_audit、pdf_builder/pub_audit、brand_guide、poster_factory、
visual_diff）异构的告警/错误结构归一化为统一诊断对象，并支持导出标准 SARIF JSON，
便于接入 GitHub Code Scanning、CI/CD 质量门禁与自动化返工流水线。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

# SARIF 2.1.0 官方 JSON Schema 与版本常量
SARIF_SCHEMA_URL = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_VERSION = "2.1.0"
DEFAULT_INFO_URI = "https://github.com/huaian1124/yf-design"
DEFAULT_RULE_CODE = "YF000"

# 严重度归一化映射表（大小写不敏感）
_ERROR_TOKENS = frozenset({"error", "err", "p0", "fatal", "critical", "blocker", "block"})
_WARNING_TOKENS = frozenset({"warn", "warning", "p1", "major", "medium"})

# 统一严重度 -> SARIF level 映射
_SEVERITY_TO_SARIF_LEVEL = {
    "error": "error",
    "warning": "warning",
    "info": "note",
}


def normalize_severity(raw: Any) -> str:
    """将各模块历史严重度标签归一化为 ``error`` / ``warning`` / ``info``。

    映射规则（大小写不敏感）：
    - ``error`` / ``err`` / ``p0`` / ``fatal`` / ``critical`` -> ``error``
    - ``warn`` / ``warning`` / ``p1`` -> ``warning``
    - 其余（如 ``info`` / ``note`` / ``p2`` / ``pass`` / 空值）-> ``info``
    """
    if raw is None:
        return "info"
    token = str(raw).strip().lower()
    if token in _ERROR_TOKENS:
        return "error"
    if token in _WARNING_TOKENS:
        return "warning"
    return "info"


def _pick_first_text(mapping: dict[str, Any], keys: tuple[str, ...]) -> str:
    """按优先级从字典中提取首个非空字符串值。"""
    for key in keys:
        val = mapping.get(key)
        if val is None:
            continue
        text = str(val).strip()
        if text:
            return text
    return ""


def _parse_line_number(raw_line: Any) -> int | None:
    """尽量将行号字段解析为正整数；无法解析则返回 None。"""
    if raw_line is None or isinstance(raw_line, bool):
        return None
    if isinstance(raw_line, int):
        return raw_line if raw_line > 0 else None
    text = str(raw_line).strip()
    if not text:
        return None
    try:
        num = int(text)
    except ValueError:
        return None
    return num if num > 0 else None


def _compose_message(
    *,
    code: str,
    title: str,
    detail: str,
    raw_message: str,
    raw_evidence: str,
) -> str:
    """拼装永不为空的可读诊断文本（message）。

    优先级：
    1. ``title`` + ``detail`` 拼接（二者相同则自动去重）
    2. ``raw["message"]``
    3. ``raw["evidence"]``
    4. 兜底 ``f"[{code}] 检测到问题"``
    """
    if title and detail:
        if title == detail:
            return title
        return f"{title} — {detail}"
    if title:
        return title
    if detail:
        return detail
    if raw_message:
        return raw_message
    if raw_evidence:
        return raw_evidence
    return f"[{code}] 检测到问题"


def normalize_finding(
    raw: dict[str, Any] | str,
    *,
    source: str = "yf-design",
    default_file: str = "",
) -> dict[str, Any]:
    """将任意历史诊断记录（字典或纯字符串）归一化为统一诊断契约。

    返回字段：
    ``code``、``severity``、``source``、``file``、``title``、``detail``、
    ``fix``、``line``（可选整数或 None）、``message``（永不为空）。
    """
    default_source = str(source or "yf-design").strip() or "yf-design"
    fallback_file = str(default_file or "").strip()

    if isinstance(raw, str):
        text = raw.strip()
        code = DEFAULT_RULE_CODE
        message = text if text else f"[{code}] 检测到问题"
        return {
            "code": code,
            "severity": "info",
            "source": default_source,
            "file": fallback_file,
            "title": "",
            "detail": text,
            "fix": "",
            "line": None,
            "message": message,
        }

    data = raw if isinstance(raw, dict) else {"message": str(raw)}

    # 兼容各历史模块字段名
    code = _pick_first_text(data, ("code", "rule", "rule_id", "id")) or DEFAULT_RULE_CODE
    raw_sev = data.get("severity")
    if raw_sev is None or not str(raw_sev).strip():
        raw_sev = data.get("level")
    if raw_sev is None or not str(raw_sev).strip():
        raw_sev = data.get("priority")
    severity = normalize_severity(raw_sev)

    norm_source = _pick_first_text(data, ("source",)) or default_source
    file_path = _pick_first_text(data, ("file", "path", "artifact")) or fallback_file
    title = _pick_first_text(data, ("title", "summary"))
    detail = _pick_first_text(data, ("detail", "evidence", "reason"))
    fix = _pick_first_text(data, ("fix", "suggestion", "remediation"))
    line = _parse_line_number(data.get("line"))

    raw_message = _pick_first_text(data, ("message",))
    raw_evidence = _pick_first_text(data, ("evidence",))
    message = _compose_message(
        code=code,
        title=title,
        detail=detail,
        raw_message=raw_message,
        raw_evidence=raw_evidence,
    )

    return {
        "code": code,
        "severity": severity,
        "source": norm_source,
        "file": file_path,
        "title": title,
        "detail": detail,
        "fix": fix,
        "line": line,
        "message": message,
    }


def _normalize_artifact_uri(file_path: str) -> str:
    """将文件路径规范化为 POSIX 风格的 SARIF artifactLocation.uri。"""
    return file_path.replace("\\", "/").strip()


def _build_rule_entry(finding: dict[str, Any]) -> dict[str, Any]:
    """根据归一化诊断记录构建 SARIF reportingDescriptor 规则条目。"""
    rule_id = str(finding["code"])
    level = _SEVERITY_TO_SARIF_LEVEL.get(str(finding["severity"]), "note")
    short_text = str(finding.get("title") or finding.get("message") or f"[{rule_id}] 检测到问题")
    rule: dict[str, Any] = {
        "id": rule_id,
        "shortDescription": {"text": short_text},
        "defaultConfiguration": {"level": level},
    }
    detail = str(finding.get("detail") or "").strip()
    if detail:
        rule["fullDescription"] = {"text": detail}
    fix = str(finding.get("fix") or "").strip()
    if fix:
        rule["help"] = {"text": fix}
    source = str(finding.get("source") or "").strip()
    if source:
        rule["properties"] = {"source": source}
    return rule


def _build_result_entry(finding: dict[str, Any]) -> dict[str, Any]:
    """根据归一化诊断记录构建单条 SARIF result 对象。"""
    rule_id = str(finding["code"])
    level = _SEVERITY_TO_SARIF_LEVEL.get(str(finding["severity"]), "note")
    message_text = str(finding.get("message") or "").strip() or f"[{rule_id}] 检测到问题"

    result: dict[str, Any] = {
        "ruleId": rule_id,
        "level": level,
        "message": {"text": message_text},
    }

    file_path = str(finding.get("file") or "").strip()
    if file_path:
        phys_loc: dict[str, Any] = {
            "artifactLocation": {"uri": _normalize_artifact_uri(file_path)},
        }
        line_num = finding.get("line")
        if isinstance(line_num, int) and line_num > 0:
            phys_loc["region"] = {"startLine": line_num}
        result["locations"] = [{"physicalLocation": phys_loc}]

    props: dict[str, Any] = {
        "source": str(finding.get("source") or "yf-design"),
    }
    fix = str(finding.get("fix") or "").strip()
    if fix:
        props["fix"] = fix
    result["properties"] = props
    return result


def build_sarif_log(
    findings: list[dict[str, Any]],
    *,
    tool_name: str = "yf-design",
    tool_version: str = "",
    info_uri: str = DEFAULT_INFO_URI,
) -> dict[str, Any]:
    """将诊断列表构建为标准 OASIS SARIF 2.1.0 日志字典。

    自动对 ``tool.driver.rules`` 按 ``ruleId`` 去重，并保证每条 ``results``
    均包含合法的 ``ruleId``、``level``（``error`` / ``warning`` / ``note``）、
    非空 ``message.text`` 以及可选的 ``locations`` 与 ``properties``。
    """
    normalized = [
        normalize_finding(item)
        for item in (findings or [])
    ]

    rules_by_id: dict[str, dict[str, Any]] = {}
    results: list[dict[str, Any]] = []
    for item in normalized:
        rule_id = str(item["code"])
        if rule_id not in rules_by_id:
            rules_by_id[rule_id] = _build_rule_entry(item)
        results.append(_build_result_entry(item))

    driver: dict[str, Any] = {
        "name": str(tool_name or "yf-design"),
        "informationUri": str(info_uri or DEFAULT_INFO_URI),
        "rules": list(rules_by_id.values()),
    }
    if str(tool_version or "").strip():
        driver["version"] = str(tool_version).strip()

    return {
        "$schema": SARIF_SCHEMA_URL,
        "version": SARIF_VERSION,
        "runs": [
            {
                "tool": {"driver": driver},
                "results": results,
            }
        ],
    }


def write_sarif_log(
    out_path: Path | str,
    findings: list[dict[str, Any]],
    **kwargs: Any,
) -> Path:
    """将诊断结果导出为 UTF-8 缩进的 SARIF 2.1.0 JSON 文件并返回解析后的路径。"""
    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = build_sarif_log(findings, **kwargs)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return target
