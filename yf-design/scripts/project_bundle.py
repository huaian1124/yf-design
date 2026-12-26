"""yf-design v4.8.0 声明式一键全栈交付编排器（零新增第三方依赖）。

支持从单个 `yf-project.json` 或 `yf-project.yaml` / `yf-project.yml` 声明式配置出发，
按依赖顺序自动编排 figures → paper → audit → poster → graphical_abstract → brand → review，
并输出结构化 `bundle_manifest.json` 与离线双模式交互式 `review.html`。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

CONFIG_FILENAMES: tuple[str, ...] = ("yf-project.json", "yf-project.yaml", "yf-project.yml")

STAGE_ORDER: tuple[str, ...] = (
    "figures",
    "paper",
    "audit",
    "poster",
    "graphical_abstract",
    "brand",
    "review",
)

STAGE_ALIASES: dict[str, str] = {
    "figures": "figures",
    "figure": "figures",
    "paper": "paper",
    "audit": "audit",
    "poster": "poster",
    "graphical_abstract": "graphical_abstract",
    "graphical-abstract": "graphical_abstract",
    "ga": "graphical_abstract",
    "brand": "brand",
    "review": "review",
}

_HEX_COLOR_RE = re.compile(
    r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})(?=$|[\s,\]\}])"
)
_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9]*)$")
_FLOAT_RE = re.compile(r"^[+-]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+)$")
_BLOCK_HEADER_RE = re.compile(r"^([|>])([+-]?)(?:\d*)$")


# ---------------------------------------------------------------------------
# 一、零依赖 YAML 子集解析器与序列化器
# ---------------------------------------------------------------------------

def _strip_yaml_comment(line: str) -> str:
    """移除 YAML 注释，同时完整保护单/双引号字符串与 #HEX 颜色值。"""
    in_single = False
    in_double = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if in_single:
            if ch == "'":
                if i + 1 < n and line[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            i += 1
            continue
        if ch == '"':
            in_double = True
            i += 1
            continue
        if ch == "#":
            # 行首（仅前导空白）必为注释
            if not line[:i].strip():
                return ""
            # 空白之后的 #：若为合法 #HEX 颜色字面量则保留，否则视作行内注释
            if i > 0 and line[i - 1] in (" ", "\t"):
                m_hex = _HEX_COLOR_RE.match(line[i:])
                if m_hex:
                    i += m_hex.end()
                    continue
                return line[:i].rstrip()
        i += 1
    return line.rstrip()


def _split_flow_items(text: str) -> list[str]:
    """按顶层逗号切分行内数组或对象元素，忽略引号与嵌套括号内的逗号。"""
    items: list[str] = []
    buf: list[str] = []
    in_single = False
    in_double = False
    depth_bracket = 0
    depth_brace = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_single:
            buf.append(ch)
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    buf.append("'")
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            buf.append(ch)
            if ch == "\\" and i + 1 < n:
                buf.append(text[i + 1])
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
            buf.append(ch)
        elif ch == '"':
            in_double = True
            buf.append(ch)
        elif ch == "[":
            depth_bracket += 1
            buf.append(ch)
        elif ch == "]":
            depth_bracket = max(0, depth_bracket - 1)
            buf.append(ch)
        elif ch == "{":
            depth_brace += 1
            buf.append(ch)
        elif ch == "}":
            depth_brace = max(0, depth_brace - 1)
            buf.append(ch)
        elif ch == "," and depth_bracket == 0 and depth_brace == 0:
            items.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        items.append(tail)
    return items


def _find_mapping_colon(text: str) -> int:
    """查找键值对分隔冒号（引号/嵌套括号外，且冒号后为空白或行尾）。未找到返回 -1。"""
    in_single = False
    in_double = False
    depth_bracket = 0
    depth_brace = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if in_single:
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":
                    i += 2
                    continue
                in_single = False
            i += 1
            continue
        if in_double:
            if ch == "\\" and i + 1 < n:
                i += 2
                continue
            if ch == '"':
                in_double = False
            i += 1
            continue
        if ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        elif ch == "[":
            depth_bracket += 1
        elif ch == "]":
            depth_bracket = max(0, depth_bracket - 1)
        elif ch == "{":
            depth_brace += 1
        elif ch == "}":
            depth_brace = max(0, depth_brace - 1)
        elif ch == ":" and depth_bracket == 0 and depth_brace == 0:
            if i + 1 == n or text[i + 1] in (" ", "\t"):
                return i
        i += 1
    return -1


def _unquote_key(raw_key: str) -> str:
    k = raw_key.strip()
    if len(k) >= 2 and k[0] == '"' and k[-1] == '"':
        return json.loads(k)
    if len(k) >= 2 and k[0] == "'" and k[-1] == "'":
        return k[1:-1].replace("''", "'")
    return k


def _parse_yaml_scalar(raw: str) -> Any:
    """解析 YAML 标量、行内数组 `[...]` 与行内对象 `{...}`。"""
    val = raw.strip()
    if not val:
        return None

    # 双引号字符串
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return val[1:-1]

    # 单引号字符串
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")

    # 行内数组
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_flow_items(inner)]

    # 行内对象
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for entry in _split_flow_items(inner):
            cpos = _find_mapping_colon(entry)
            if cpos < 0:
                # 兜底支持紧凑 {k:v}
                cpos = entry.find(":")
            if cpos < 0:
                raise ValueError(f"无效行内 YAML 对象项：{entry!r}")
            k = _unquote_key(entry[:cpos])
            v_str = entry[cpos + 1 :].strip()
            out[k] = _parse_yaml_scalar(v_str) if v_str else None
        return out

    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None

    if _INT_RE.match(val):
        return int(val)
    if _FLOAT_RE.match(val):
        return float(val)

    return val


def _consume_block_scalar(
    raw_lines: list[str],
    start_idx: int,
    parent_indent: int,
    style: str,
    chomp: str,
) -> tuple[str, int]:
    """解析 `|` / `>` 块标量，返回 `(文本, 下一个行索引)`。"""
    n = len(raw_lines)
    collected: list[str] = []
    block_indent: int | None = None
    idx = start_idx

    while idx < n:
        raw = raw_lines[idx]
        if not raw.strip():
            collected.append("")
            idx += 1
            continue
        cur_indent = len(raw) - len(raw.lstrip(" "))
        if cur_indent <= parent_indent:
            break
        if block_indent is None:
            block_indent = cur_indent
        if cur_indent < block_indent:
            break
        collected.append(raw[block_indent:])
        idx += 1

    # 统计并裁剪尾部空行
    trailing_blanks = 0
    while collected and collected[-1] == "":
        collected.pop()
        trailing_blanks += 1

    if not collected:
        return ("", idx)

    if style == "|":
        text = "\n".join(collected)
    else:
        # Folded `>`: 连续非空行以空格折叠，空行保留为换行
        parts: list[str] = []
        para: list[str] = []
        for ln in collected:
            if ln == "":
                if para:
                    parts.append(" ".join(para))
                    para = []
                parts.append("")
            else:
                para.append(ln.strip())
        if para:
            parts.append(" ".join(para))
        text = "\n".join(parts)

    if chomp == "-":
        return (text, idx)
    if chomp == "+":
        return (text + "\n" * (trailing_blanks + 1), idx)
    return (text + "\n", idx)


def parse_simple_yaml(text: str) -> dict[str, Any]:
    """零第三方依赖 YAML 子集解析器，支持嵌套 dict/list、#HEX 颜色、行内集合与块标量。"""
    raw_lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    n = len(raw_lines)

    def _next_significant(idx: int) -> int:
        while idx < n:
            cleaned = _strip_yaml_comment(raw_lines[idx])
            if cleaned.strip() and cleaned.strip() not in ("---", "..."):
                return idx
            idx += 1
        return n

    def _line_info(idx: int) -> tuple[int, str]:
        cleaned = _strip_yaml_comment(raw_lines[idx])
        stripped = cleaned.lstrip(" ")
        indent = len(cleaned) - len(stripped)
        return indent, stripped

    def _parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        idx = _next_significant(idx)
        if idx >= n:
            return {}, idx
        indent, stripped = _line_info(idx)
        if indent < min_indent:
            return None, idx
        if stripped == "-" or stripped.startswith("- "):
            return _parse_list(idx, indent)
        return _parse_mapping(idx, indent)

    def _parse_list(idx: int, list_indent: int) -> tuple[list[Any], int]:
        items: list[Any] = []
        while True:
            idx = _next_significant(idx)
            if idx >= n:
                break
            indent, stripped = _line_info(idx)
            if indent < list_indent:
                break
            if indent > list_indent:
                raise ValueError(f"YAML 列表缩进异常（第 {idx + 1} 行）：{raw_lines[idx]!r}")
            if not (stripped == "-" or stripped.startswith("- ")):
                break

            rest = stripped[1:].lstrip(" ") if len(stripped) > 1 else ""
            if not rest:
                # 嵌套块位于下一行
                nxt = _next_significant(idx + 1)
                if nxt < n:
                    nxt_indent, _ = _line_info(nxt)
                    if nxt_indent > list_indent:
                        val, idx = _parse_block(nxt, nxt_indent)
                        items.append(val)
                        continue
                items.append(None)
                idx += 1
                continue

            # 列表项内嵌块标量：`- |` 或 `- >`
            m_blk = _BLOCK_HEADER_RE.match(rest)
            if m_blk:
                val, idx = _consume_block_scalar(raw_lines, idx + 1, list_indent, m_blk.group(1), m_blk.group(2))
                items.append(val)
                continue

            # 列表项为嵌套映射：`- key: value`
            cpos = _find_mapping_colon(rest)
            if cpos >= 0 and not rest.startswith("{") and not rest.startswith("["):
                item_dict: dict[str, Any] = {}
                key = _unquote_key(rest[:cpos])
                val_str = rest[cpos + 1 :].strip()
                item_content_indent = list_indent + 2
                idx += 1
                if val_str:
                    m_blk2 = _BLOCK_HEADER_RE.match(val_str)
                    if m_blk2:
                        item_dict[key], idx = _consume_block_scalar(
                            raw_lines, idx, item_content_indent - 1, m_blk2.group(1), m_blk2.group(2)
                        )
                    else:
                        item_dict[key] = _parse_yaml_scalar(val_str)
                else:
                    nxt = _next_significant(idx)
                    if nxt < n:
                        nxt_indent, nxt_stripped = _line_info(nxt)
                        if nxt_indent > item_content_indent or (
                            nxt_indent == item_content_indent and (nxt_stripped == "-" or nxt_stripped.startswith("- "))
                        ):
                            item_dict[key], idx = _parse_block(nxt, nxt_indent)
                        else:
                            item_dict[key] = None
                    else:
                        item_dict[key] = None

                # 读取同一列表映射项的后续键
                nxt = _next_significant(idx)
                if nxt < n:
                    nxt_indent, nxt_stripped = _line_info(nxt)
                    if nxt_indent > list_indent and not (nxt_stripped == "-" or nxt_stripped.startswith("- ")):
                        more, idx = _parse_mapping(nxt, nxt_indent)
                        item_dict.update(more)
                items.append(item_dict)
                continue

            # 普通标量或行内集合
            items.append(_parse_yaml_scalar(rest))
            idx += 1

        return items, idx

    def _parse_mapping(idx: int, map_indent: int) -> tuple[dict[str, Any], int]:
        mapping: dict[str, Any] = {}
        while True:
            idx = _next_significant(idx)
            if idx >= n:
                break
            indent, stripped = _line_info(idx)
            if indent < map_indent:
                break
            if indent > map_indent:
                raise ValueError(f"YAML 映射缩进异常（第 {idx + 1} 行）：{raw_lines[idx]!r}")
            if stripped == "-" or stripped.startswith("- "):
                break

            cpos = _find_mapping_colon(stripped)
            if cpos < 0:
                raise ValueError(f"YAML 缺少键值冒号（第 {idx + 1} 行）：{raw_lines[idx]!r}")

            key = _unquote_key(stripped[:cpos])
            val_str = stripped[cpos + 1 :].strip()
            idx += 1

            if val_str:
                m_blk = _BLOCK_HEADER_RE.match(val_str)
                if m_blk:
                    mapping[key], idx = _consume_block_scalar(
                        raw_lines, idx, map_indent, m_blk.group(1), m_blk.group(2)
                    )
                else:
                    mapping[key] = _parse_yaml_scalar(val_str)
            else:
                nxt = _next_significant(idx)
                if nxt < n:
                    nxt_indent, nxt_stripped = _line_info(nxt)
                    if nxt_indent > map_indent:
                        mapping[key], idx = _parse_block(nxt, nxt_indent)
                    elif nxt_indent == map_indent and (nxt_stripped == "-" or nxt_stripped.startswith("- ")):
                        # YAML 允许序列与父键同缩进
                        mapping[key], idx = _parse_list(nxt, nxt_indent)
                    else:
                        mapping[key] = None
                else:
                    mapping[key] = None

        return mapping, idx

    first = _next_significant(0)
    if first >= n:
        return {}
    result, _ = _parse_block(first, 0)
    if not isinstance(result, dict):
        raise ValueError("顶层 YAML 配置必须为键值对映射（dict）。")
    return result


def _yaml_quote_str(s: str) -> str:
    if s == "":
        return '""'
    low = s.lower()
    needs_quote = (
        low in ("true", "false", "null", "~")
        or bool(_INT_RE.match(s))
        or bool(_FLOAT_RE.match(s))
        or s[0] in (" ", "\t", "-", "?", ":", "[", "]", "{", "}", ",", "&", "*", "!", "|", ">", "'", '"', "%", "@", "`")
        or s[-1] in (" ", "\t")
        or ": " in s
        or " #" in s
        or "\n" in s
    )
    if needs_quote:
        return json.dumps(s, ensure_ascii=False)
    return s


def dump_simple_yaml(obj: Any, indent: int = 0) -> str:
    """将 Python 字典/列表序列化为整洁可读、可被 `parse_simple_yaml` 无损回读的 YAML。"""
    prefix = " " * indent
    if isinstance(obj, dict):
        if not obj:
            return f"{prefix}{{}}"
        lines: list[str] = []
        for k, v in obj.items():
            key_s = _yaml_quote_str(str(k))
            if isinstance(v, dict) and v:
                lines.append(f"{prefix}{key_s}:")
                lines.append(dump_simple_yaml(v, indent + 2))
            elif isinstance(v, list) and v:
                if all(not isinstance(it, (dict, list)) for it in v) and len(v) <= 5:
                    inline = ", ".join(dump_simple_yaml(it, 0).strip() for it in v)
                    lines.append(f"{prefix}{key_s}: [{inline}]")
                else:
                    lines.append(f"{prefix}{key_s}:")
                    lines.append(dump_simple_yaml(v, indent + 2))
            else:
                lines.append(f"{prefix}{key_s}: {dump_simple_yaml(v, 0).strip()}")
        return "\n".join(lines)
    if isinstance(obj, list):
        if not obj:
            return f"{prefix}[]"
        lines = []
        for item in obj:
            if isinstance(item, dict) and item:
                sub = dump_simple_yaml(item, indent + 2).splitlines()
                first_line = sub[0].lstrip(" ")
                lines.append(f"{prefix}- {first_line}")
                lines.extend(sub[1:])
            elif isinstance(item, list) and item:
                lines.append(f"{prefix}-")
                lines.append(dump_simple_yaml(item, indent + 2))
            else:
                lines.append(f"{prefix}- {dump_simple_yaml(item, 0).strip()}")
        return "\n".join(lines)
    if isinstance(obj, bool):
        return "true" if obj else "false"
    if obj is None:
        return "null"
    if isinstance(obj, (int, float)):
        return str(obj)
    return _yaml_quote_str(str(obj))


# ---------------------------------------------------------------------------
# 二、配置加载与静态校验
# ---------------------------------------------------------------------------

def resolve_config_path(path: Path) -> Path:
    """将文件或目录路径解析为具体的 `yf-project.json/.yaml/.yml` 配置文件路径。"""
    p = Path(path).resolve()
    if p.is_dir():
        for name in CONFIG_FILENAMES:
            cand = p / name
            if cand.is_file():
                return cand
        raise FileNotFoundError(
            f"目录 {p} 下未找到配置文件（依次查找：{', '.join(CONFIG_FILENAMES)}）。"
        )
    if not p.is_file():
        raise FileNotFoundError(f"配置文件不存在：{p}")
    return p


def load_project_config(path: Path) -> tuple[dict[str, Any], Path]:
    """加载 `yf-project.json` 或 `yf-project.yaml/.yml`，返回 `(config_dict, project_root_dir)`。"""
    cfg_path = resolve_config_path(path)
    raw_text = cfg_path.read_text(encoding="utf-8-sig")
    suffix = cfg_path.suffix.lower()

    if suffix == ".json":
        data = json.loads(raw_text)
    elif suffix in (".yaml", ".yml"):
        data = parse_simple_yaml(raw_text)
    else:
        # 尝试先按 JSON 再按 YAML 解析
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError:
            data = parse_simple_yaml(raw_text)

    if not isinstance(data, dict):
        raise ValueError(f"配置文件顶层结构必须为对象（dict）：{cfg_path}")
    return data, cfg_path.parent.resolve()


def _resolve_rel(raw: str | Path, base_dir: Path) -> Path:
    p = Path(raw)
    if not p.is_absolute():
        return (base_dir / p).resolve()
    return p.resolve()


def _load_spec_or_inline(spec_or_path: Any, base_dir: Path) -> tuple[dict[str, Any], Path]:
    if isinstance(spec_or_path, dict):
        return dict(spec_or_path), base_dir
    if isinstance(spec_or_path, (str, Path)):
        sp = _resolve_rel(spec_or_path, base_dir)
        if not sp.is_file():
            raise FileNotFoundError(f"规格文件不存在：{sp}")
        txt = sp.read_text(encoding="utf-8-sig")
        if sp.suffix.lower() in (".yaml", ".yml"):
            parsed = parse_simple_yaml(txt)
        else:
            parsed = json.loads(txt)
        if not isinstance(parsed, dict):
            raise ValueError(f"规格文件必须为对象（dict）：{sp}")
        return parsed, sp.parent.resolve()
    raise ValueError(f"不支持的 spec 类型：{type(spec_or_path).__name__}")


def _normalize_only_filter(only: set[str] | list[str] | tuple[str, ...] | None) -> set[str] | None:
    if only is None:
        return None
    normalized: set[str] = set()
    for item in only:
        key = str(item).strip().lower()
        if not key:
            continue
        if key not in STAGE_ALIASES:
            raise ValueError(f"未知阶段名 {item!r}，可选：{', '.join(STAGE_ORDER)}（及别名 ga）")
        normalized.add(STAGE_ALIASES[key])
    return normalized


def _get_ga_cfg(config: dict[str, Any]) -> Any:
    if "graphical_abstract" in config:
        return config.get("graphical_abstract")
    return config.get("ga")


def _stage_is_configured(stage: str, config: dict[str, Any]) -> bool:
    if stage == "figures":
        fc = config.get("figures")
        if not isinstance(fc, dict) or fc.get("enabled") is False:
            return False
        return bool(fc.get("charts") or fc.get("composites"))
    if stage == "paper":
        pc = config.get("paper")
        return isinstance(pc, dict) and pc.get("enabled") is not False and bool(pc.get("markdown"))
    if stage == "audit":
        ac = config.get("audit")
        if ac is False or (isinstance(ac, dict) and ac.get("enabled") is False):
            return False
        if isinstance(ac, dict) and (ac.get("docx") or ac.get("pdf") or ac.get("enabled") is True):
            return True
        return _stage_is_configured("paper", config)
    if stage == "poster":
        pc = config.get("poster")
        if not isinstance(pc, dict) or pc.get("enabled") is False:
            return False
        return bool(pc.get("from_md") or pc.get("spec") or pc.get("title") or pc.get("sections"))
    if stage == "graphical_abstract":
        gc = _get_ga_cfg(config)
        if not isinstance(gc, dict) or gc.get("enabled") is False:
            return False
        return bool(gc.get("spec") or gc.get("stages") or gc.get("title"))
    if stage == "brand":
        bc = config.get("brand")
        return isinstance(bc, dict) and bc.get("enabled") is not False and bool(bc.get("name"))
    if stage == "review":
        rc = config.get("review")
        if rc is False:
            return False
        if isinstance(rc, dict) and rc.get("enabled") is False:
            return False
        return True
    return False


def validate_bundle_config(config_path: Path) -> dict[str, Any]:
    """静态校验 `yf-project.json/.yaml` 配置合法性、相对路径存在性与阶段清单（不执行渲染）。"""
    cfg_file = resolve_config_path(config_path)
    config, project_root = load_project_config(cfg_file)
    proj_meta = config.get("project") if isinstance(config.get("project"), dict) else {}
    project_title = str(proj_meta.get("title") or config.get("title") or project_root.name)

    errors: list[str] = []
    warnings: list[str] = []
    enabled_stages: list[str] = []
    skipped_stages: list[str] = []

    for stage in STAGE_ORDER:
        if _stage_is_configured(stage, config):
            enabled_stages.append(stage)
        else:
            skipped_stages.append(stage)

    # 1. figures 路径校验
    fig_cfg = config.get("figures")
    if isinstance(fig_cfg, dict):
        for idx, item in enumerate(fig_cfg.get("charts") or []):
            if not isinstance(item, dict):
                errors.append(f"figures.charts[{idx}] 必须为对象")
                continue
            spec_ref = item.get("spec")
            if isinstance(spec_ref, str):
                p = _resolve_rel(spec_ref, project_root)
                if not p.is_file():
                    errors.append(f"figures.charts[{idx}].spec 文件不存在：{spec_ref}")
            elif not isinstance(spec_ref, dict):
                errors.append(f"figures.charts[{idx}] 缺少有效 spec（文件路径或内联对象）")
        for idx, item in enumerate(fig_cfg.get("composites") or []):
            if not isinstance(item, dict):
                errors.append(f"figures.composites[{idx}] 必须为对象")
                continue
            spec_ref = item.get("spec")
            if isinstance(spec_ref, str):
                p = _resolve_rel(spec_ref, project_root)
                if not p.is_file():
                    errors.append(f"figures.composites[{idx}].spec 文件不存在：{spec_ref}")
            elif not isinstance(spec_ref, dict):
                errors.append(f"figures.composites[{idx}] 缺少有效 spec（文件路径或内联对象）")

    # 2. paper 路径校验
    paper_cfg = config.get("paper")
    if isinstance(paper_cfg, dict) and paper_cfg.get("enabled") is not False:
        md_ref = paper_cfg.get("markdown")
        if not md_ref:
            errors.append("paper.markdown 不能为空")
        else:
            p = _resolve_rel(str(md_ref), project_root)
            if not p.is_file():
                errors.append(f"paper.markdown 文件不存在：{md_ref}")
        for opt_key in ("bib", "template_docx"):
            opt_val = paper_cfg.get(opt_key)
            if opt_val:
                p = _resolve_rel(str(opt_val), project_root)
                if not p.is_file():
                    errors.append(f"paper.{opt_key} 文件不存在：{opt_val}")

    # 3. audit 显式路径校验
    audit_cfg = config.get("audit")
    if isinstance(audit_cfg, dict) and audit_cfg.get("enabled") is not False:
        for opt_key in ("docx", "pdf"):
            opt_val = audit_cfg.get(opt_key)
            if opt_val:
                p = _resolve_rel(str(opt_val), project_root)
                if not p.is_file():
                    errors.append(f"audit.{opt_key} 文件不存在：{opt_val}")

    # 4. poster 校验
    poster_cfg = config.get("poster")
    if isinstance(poster_cfg, dict) and poster_cfg.get("enabled") is not False:
        if poster_cfg.get("from_md"):
            md_src = poster_cfg.get("markdown") or (paper_cfg.get("markdown") if isinstance(paper_cfg, dict) else None)
            if not md_src:
                errors.append("poster.from_md 为 true 但未配置 poster.markdown 或 paper.markdown")
            else:
                p = _resolve_rel(str(md_src), project_root)
                if not p.is_file():
                    errors.append(f"poster 绑定的 Markdown 文件不存在：{md_src}")
        elif isinstance(poster_cfg.get("spec"), str):
            p = _resolve_rel(poster_cfg["spec"], project_root)
            if not p.is_file():
                errors.append(f"poster.spec 文件不存在：{poster_cfg['spec']}")

    # 5. graphical_abstract 校验
    ga_cfg = _get_ga_cfg(config)
    if isinstance(ga_cfg, dict) and ga_cfg.get("enabled") is not False:
        if isinstance(ga_cfg.get("spec"), str):
            p = _resolve_rel(ga_cfg["spec"], project_root)
            if not p.is_file():
                errors.append(f"graphical_abstract.spec 文件不存在：{ga_cfg['spec']}")

    if not any(s != "review" for s in enabled_stages):
        warnings.append("配置中未启用任何内容生成阶段，仅启用了 review 看板阶段。")

    return {
        "ok": len(errors) == 0,
        "config_path": str(cfg_file),
        "project_root": str(project_root),
        "project_title": project_title,
        "stages": enabled_stages,
        "skipped_stages": skipped_stages,
        "errors": errors,
        "warnings": warnings,
    }


# ---------------------------------------------------------------------------
# 三、标准工程脚手架初始化
# ---------------------------------------------------------------------------

def init_bundle_project(
    target_dir: Path,
    *,
    mode: str = "academic",
    title: str = "基于感知均匀色板的单源学术出版与视觉交付研究",
    author: str = "张明远",
    preset: str = "cn-thesis-fudan",
    palette: str = "academic-paper",
    brand_name: str = "",
    as_yaml: bool = False,
) -> dict[str, Any]:
    """在 `target_dir` 创建可一键运行的声明式全栈示范工程脚手架。"""
    norm_mode = mode.strip().lower()
    if norm_mode not in ("academic", "brand", "full"):
        raise ValueError(f"未知脚手架模式 {mode!r}，可选：academic, brand, full")

    root = Path(target_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    created_files: list[Path] = []

    clean_title = (title or "基于感知均匀色板的单源学术出版与视觉交付研究").strip()
    clean_author = (author or "张明远").strip()
    clean_palette = (palette or "academic-paper").strip()
    clean_preset = (preset or "cn-thesis-fudan").strip()
    clean_brand = (brand_name or "").strip() or "清禾学术设计实验室"

    config: dict[str, Any] = {
        "project": {
            "title": clean_title,
            "author": clean_author,
            "palette": clean_palette,
            "out_dir": "dist",
        }
    }

    if norm_mode in ("academic", "full"):
        import thesis_presets

        fig_dir = root / "figures"
        fig_dir.mkdir(parents=True, exist_ok=True)
        chart_path = fig_dir / "exp_bar.chart.json"
        chart_spec: dict[str, Any] = {
            "type": "bar",
            "title": "不同模型方案验证集准确率对比",
            "xlabel": "模型方案",
            "ylabel": "准确率 (%)",
            "error_bar": "sd",
            "show_points": True,
            "figsize": [6.8, 4.2],
            "raw_groups": [
                {"name": "Baseline", "values": [87.8, 88.4, 88.9, 88.1, 88.6, 88.2]},
                {"name": "MultiScale", "values": [91.4, 91.9, 92.3, 91.7, 92.1, 91.8]},
                {"name": "YF-Ours", "values": [95.8, 96.3, 96.7, 96.1, 96.5, 96.2]},
            ],
            "stats": {"method": "auto", "pairs": "vs_control"},
        }
        chart_path.write_text(json.dumps(chart_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        created_files.append(chart_path)

        bib_path = root / "refs.bib"
        bib_text = (
            "@inproceedings{vaswani2017,\n"
            "  author = {Vaswani, Ashish and Shazeer, Noam and Parmar, Niki},\n"
            "  title = {Attention Is {All} You {Need}},\n"
            "  booktitle = {Advances in Neural Information Processing Systems (NeurIPS)},\n"
            "  year = {2017}\n"
            "}\n\n"
            "@inproceedings{he2016,\n"
            "  author = {He, Kaiming and Zhang, Xiangyu and Ren, Shaoqing and Sun, Jian},\n"
            "  title = {Deep Residual Learning for Image Recognition},\n"
            "  booktitle = {IEEE Conference on Computer Vision and Pattern Recognition (CVPR)},\n"
            "  year = {2016}\n"
            "}\n"
        )
        bib_path.write_text(bib_text, encoding="utf-8")
        created_files.append(bib_path)

        docx_tpl = clean_preset if thesis_presets.is_thesis_template(clean_preset) else "cn-paper"
        extra_fm = ""
        chapter_numbering = False
        if thesis_presets.is_thesis_template(clean_preset):
            tp = thesis_presets.get_thesis_preset(clean_preset)
            chapter_numbering = bool(tp.get("chapter_numbering", False))
            extra_fm = (
                "toc: true\n"
                "bib_style: gbt7714-numerical\n"
                "abstract_en: This paper presents a declarative single-source academic publishing "
                "and visual delivery workflow with unified OKLCH tokens, automated statistical "
                "figures, and publication-grade formal audit gates.\n"
                "keywords_en:\n"
                "  - Single-Source Publishing\n"
                "  - Automated Typesetting\n"
                "  - Visual Consistency\n"
            )
            if thesis_presets.is_university_thesis_template(clean_preset):
                extra_fm += (
                    "title_en: Declarative Single-Source Academic Publishing and Visual Delivery\n"
                    "thesis_meta:\n"
                    f"  university: {tp['university']}\n"
                    f"  degree: {tp['degree']}\n"
                    "  school: 信息科学与工程学院\n"
                    "  major: 计算机科学与技术\n"
                    "  student_id: 2026210088\n"
                    "  advisor: 王建国 教授\n"
                    "declaration: true\n"
                    "acknowledgements: 感谢导师与实验室同仁在单源出版流水线构建过程中的指导与帮助。\n"
                )

        fig_caption = "不同模型方案验证集准确率对比" if chapter_numbering else "图 1 不同模型方案验证集准确率对比"
        tab_caption = "不同模型在测试集上的综合指标对比" if chapter_numbering else "表 1 不同模型在测试集上的综合指标对比"

        paper_md = root / "paper.md"
        paper_text = f"""---
title: {clean_title}
authors:
  - {clean_author}
affiliation: 智能出版与视觉系统实验室
date: 2026年12月
template: {docx_tpl}
latex_template: {clean_preset}
palette: {clean_palette}
columns: 1
bibliography: refs.bib
abstract: 本文构建基于声明式项目配置的单源学术出版与全栈视觉交付流水线，在同一份配置与共享 OKLCH 色板驱动下同步产出高分辨率科研统计图、多端论文成品、形式审查报告、顶会展板与图形摘要。
keywords:
  - 单源出版
  - 科研可视化
  - 自动化排版
{extra_fm}---

## 1 引言

现代科研成果往往需要同时提交学位论文 Word 终稿、LaTeX 源码、顶会展板与期刊图形摘要[@vaswani2017]。通过在单一声明式工程配置中统一管理文献索引[@vaswani2017; @he2016]、统计图表与版式预设，可显著提升多端交付一致性并降低人工校对成本[^1]。

## 2 核心方法与目标函数

系统采用联合约束目标函数如@eq:obj 所示，其中正则权重设定为 $\\lambda = 0.05$：

$$
\\mathcal{{L}}(\\theta) = \\frac{{1}}{{N}} \\sum_{{i=1}}^{{N}} \\ell(f_\\theta(x_i), y_i) + \\lambda \\|\\theta\\|_2^2 \\label{{eq:obj}}
$$

## 3 实验结果与分析

如@fig:exp 所示，本文方案在多折验证集上显著优于基线方案；详细性能指标汇总见@tab:metrics。

![{fig_caption}](figures/exp_bar.chart.json){{#fig:exp}}

<!-- caption: {tab_caption} {{#tab:metrics}} -->
| 模型方案 | 准确率(%) | 宏平均F1(%) | 推理延迟(ms) |
| :--- | ---: | ---: | ---: |
| Baseline | 88.3 | 87.9 | 14.2 |
| MultiScale | 91.9 | 91.5 | 12.1 |
| YF-Ours | 96.3 | 96.0 | 9.8 |

- 相较 Baseline，YF-Ours 在@tab:metrics 中实现了 8.0 个百分点的准确率提升。
- 统计显著性检验结果与@fig:exp 保持一致，验证了联合优化目标@eq:obj 的有效性。

[^1]: 本示范论文由 `project_bundle.py init` 自动生成，可直接执行 `bundle run` 一键产出全套交付物。
"""
        paper_md.write_text(paper_text, encoding="utf-8")
        created_files.append(paper_md)

        config["figures"] = {
            "charts": [
                {
                    "spec": "figures/exp_bar.chart.json",
                    "out_name": "exp_bar",
                    "formats": ["png", "pdf"],
                    "dpi": 300,
                }
            ]
        }
        config["paper"] = {
            "markdown": "paper.md",
            "targets": ["docx", "pdf", "latex"],
            "preset": clean_preset,
            "latex_template": clean_preset,
            "palette": clean_palette,
            "compile_latex": True,
        }
        config["audit"] = {
            "enabled": True,
            "preset": clean_preset,
        }
        config["poster"] = {
            "from_md": True,
            "preset": "neurips",
            "venue": "NeurIPS 2026 Workshop",
            "palette": clean_palette,
            "formats": ["png", "pdf", "html"],
        }
        config["graphical_abstract"] = {
            "preset": "elsevier",
            "palette": clean_palette,
            "title": clean_title,
            "subtitle": "Elsevier 1328x531 Graphical Abstract",
            "stages": [
                {
                    "tag": "01 Single Source",
                    "title": "Declarative Config",
                    "bullets": [
                        "Unified yf-project spec for paper, figures & visual assets",
                        "Shared OKLCH palette with WCAG contrast guarantees",
                    ],
                    "arrow_label": "Orchestrate",
                },
                {
                    "tag": "02 Multi-Engine",
                    "title": "Publication Pipeline",
                    "bullets": [
                        "DOCX / PDF / LaTeX / 300 DPI statistical charts",
                        "Automated thesis audit & conference poster generation",
                    ],
                    "arrow_label": "Deliver",
                },
                {
                    "tag": "03 Verified Bundle",
                    "title": "Review Ready",
                    "highlight": True,
                    "metrics": [
                        {"value": "96.3%", "label": "Accuracy"},
                        {"value": "300 DPI", "label": "Print Ready"},
                    ],
                },
            ],
            "takeaway": "One declarative project manifest drives end-to-end academic publishing and offline review.",
        }

    if norm_mode in ("brand", "full"):
        config["brand"] = {
            "name": clean_brand,
            "style": "hexagon",
            "palette": clean_palette,
            "subtitle": "Visual Identity & Publishing System",
            "tagline": f"以共享感知色板与清晰秩序构筑 {clean_brand} 长期品牌识别",
            "website": "https://example.org/yf-design",
            "contact": "hello@example.org",
            "export_pdf": True,
            "export_png": True,
        }

    config["review"] = {
        "enabled": True,
        "title": f"{clean_title} · 交付审阅看板",
        "palette": clean_palette,
    }

    if as_yaml:
        cfg_path = root / "yf-project.yaml"
        cfg_path.write_text(dump_simple_yaml(config) + "\n", encoding="utf-8")
    else:
        cfg_path = root / "yf-project.json"
        cfg_path.write_text(json.dumps(config, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    created_files.insert(0, cfg_path)

    return {
        "ok": True,
        "mode": norm_mode,
        "project_dir": str(root),
        "config_path": str(cfg_path),
        "files": [str(p) for p in created_files],
    }


# ---------------------------------------------------------------------------
# 四、声明式全栈编排执行器
# ---------------------------------------------------------------------------

def _write_json(path: Path, payload: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def run_bundle(
    config_path: Path,
    *,
    out_dir: Path | None = None,
    only: set[str] | None = None,
    skip_latex_compile: bool = False,
    continue_on_error: bool = False,
) -> dict[str, Any]:
    """按依赖顺序编排执行声明式全栈交付流水线并写入 `bundle_manifest.json`。"""
    t0 = time.perf_counter()
    cfg_file = resolve_config_path(config_path)
    config, project_root = load_project_config(cfg_file)
    only_set = _normalize_only_filter(only)

    proj_meta = config.get("project") if isinstance(config.get("project"), dict) else {}
    project_title = str(proj_meta.get("title") or config.get("title") or project_root.name)
    default_palette = str(proj_meta.get("palette") or config.get("palette") or "academic-paper")

    if out_dir is not None:
        out_root = Path(out_dir).resolve()
    else:
        cfg_out = proj_meta.get("out_dir") or config.get("out_dir") or "dist"
        out_root = _resolve_rel(str(cfg_out), project_root)
    out_root.mkdir(parents=True, exist_ok=True)

    steps: list[dict[str, Any]] = []
    artifacts: dict[str, Any] = {}
    review_html_path: str | None = None
    produced_docx: Path | None = None
    produced_pdf: Path | None = None
    overall_ok = True
    aborted = False

    paper_cfg = config.get("paper") if isinstance(config.get("paper"), dict) else {}

    def _should_run(stage: str) -> bool:
        if only_set is not None and stage not in only_set:
            return False
        return _stage_is_configured(stage, config)

    for stage in STAGE_ORDER:
        if aborted or not _should_run(stage):
            steps.append(
                {
                    "name": stage,
                    "status": "skipped",
                    "seconds": 0.0,
                    "outputs": [],
                    "error": None,
                }
            )
            continue

        s_start = time.perf_counter()
        step_outputs: list[str] = []
        try:
            if stage == "figures":
                import figure_chart
                import figure_composer

                fig_cfg = config["figures"]
                fig_dir = out_root / "figures"
                fig_dir.mkdir(parents=True, exist_ok=True)
                fig_artifacts: list[str] = []

                for idx, item in enumerate(fig_cfg.get("charts") or []):
                    spec_obj, _ = _load_spec_or_inline(item["spec"], project_root)
                    raw_out = item.get("out_name")
                    if not raw_out:
                        if isinstance(item.get("spec"), str):
                            raw_out = Path(item["spec"]).stem.replace(".chart", "")
                        else:
                            raw_out = f"chart_{idx + 1}"
                    fmts = tuple(str(f).lower() for f in (item.get("formats") or ["png", "pdf"]))
                    dpi = int(item.get("dpi") or 300)
                    pal = str(item.get("palette") or spec_obj.get("palette") or default_palette)
                    res = figure_chart.render_figure(
                        spec_obj,
                        fig_dir / str(raw_out),
                        formats=fmts,
                        dpi=dpi,
                        palette_name=pal,
                    )
                    for fmt_k, out_p in (res.get("outputs") or {}).items():
                        step_outputs.append(str(out_p))
                        fig_artifacts.append(str(out_p))
                        artifacts[f"figure_{raw_out}_{fmt_k}"] = str(out_p)

                for idx, item in enumerate(fig_cfg.get("composites") or []):
                    spec_obj, spec_dir = _load_spec_or_inline(item["spec"], project_root)
                    raw_out = item.get("out_name")
                    if not raw_out:
                        if isinstance(item.get("spec"), str):
                            raw_out = Path(item["spec"]).stem
                        else:
                            raw_out = f"composite_{idx + 1}"
                    fmts = tuple(str(f).lower() for f in (item.get("formats") or ["png", "pdf"]))
                    want_stats = bool(item.get("stats_table", False))
                    stats_md = (fig_dir / f"{raw_out}_stats.md") if want_stats else None
                    stats_tex = (fig_dir / f"{raw_out}_stats.tex") if want_stats else None
                    res = figure_composer.compose_figure(
                        spec_obj,
                        fig_dir / str(raw_out),
                        journal=item.get("journal"),
                        width_mm=item.get("width_mm"),
                        dpi=item.get("dpi"),
                        formats=fmts,
                        base_dir=spec_dir,
                        stats_table_md=stats_md,
                        stats_table_tex=stats_tex,
                    )
                    for fmt_k, out_p in (res.get("outputs") or {}).items():
                        step_outputs.append(str(out_p))
                        fig_artifacts.append(str(out_p))
                        artifacts[f"composite_{raw_out}_{fmt_k}"] = str(out_p)
                    if stats_md and stats_md.is_file():
                        step_outputs.append(str(stats_md))
                        artifacts[f"composite_{raw_out}_stats_md"] = str(stats_md)
                    if stats_tex and stats_tex.is_file():
                        step_outputs.append(str(stats_tex))
                        artifacts[f"composite_{raw_out}_stats_tex"] = str(stats_tex)

                artifacts["figures"] = fig_artifacts

            elif stage == "paper":
                import paper_ingest

                md_path = _resolve_rel(str(paper_cfg["markdown"]), project_root)
                targets = tuple(str(t).lower() for t in (paper_cfg.get("targets") or ["docx", "pdf", "latex"]))
                latex_tpl = paper_cfg.get("latex_template") or paper_cfg.get("preset")
                pal = str(paper_cfg.get("palette") or default_palette)
                compile_tex = bool(paper_cfg.get("compile_latex", True)) and (not skip_latex_compile)
                bib_path = _resolve_rel(str(paper_cfg["bib"]), project_root) if paper_cfg.get("bib") else None
                tpl_docx = (
                    _resolve_rel(str(paper_cfg["template_docx"]), project_root)
                    if paper_cfg.get("template_docx")
                    else None
                )
                paper_out = out_root / "paper"
                res = paper_ingest.compile_markdown_paper(
                    md_path,
                    paper_out,
                    targets=targets,
                    latex_template=str(latex_tpl) if latex_tpl else None,
                    palette_name=pal,
                    template_docx=tpl_docx,
                    bib_path=bib_path,
                    compile_tex=compile_tex,
                    visual_audit=bool(paper_cfg.get("visual_audit", False)),
                )
                outputs_map = res.get("outputs") or {}
                if res.get("spec"):
                    artifacts["paper_spec"] = str(res["spec"])
                    step_outputs.append(str(res["spec"]))
                docx_out = (outputs_map.get("docx") or {}).get("output")
                if docx_out:
                    produced_docx = Path(docx_out)
                    artifacts["paper_docx"] = str(docx_out)
                    step_outputs.append(str(docx_out))
                pdf_out = (outputs_map.get("pdf") or {}).get("output")
                if pdf_out:
                    produced_pdf = Path(pdf_out)
                    artifacts["paper_pdf"] = str(pdf_out)
                    step_outputs.append(str(pdf_out))
                latex_out = outputs_map.get("latex") or {}
                tex_out = (latex_out.get("generate") or {}).get("tex")
                if tex_out:
                    artifacts["paper_tex"] = str(tex_out)
                    step_outputs.append(str(tex_out))
                latex_pdf = (latex_out.get("build") or {}).get("pdf")
                if latex_pdf:
                    artifacts["paper_latex_pdf"] = str(latex_pdf)
                    step_outputs.append(str(latex_pdf))
                if not res.get("ok"):
                    raise RuntimeError(f"paper 编译未通过：{res.get('warnings') or '请检查输出详情'}")

            elif stage == "audit":
                import thesis_audit

                audit_cfg = config.get("audit") if isinstance(config.get("audit"), dict) else {}
                explicit_docx = _resolve_rel(str(audit_cfg["docx"]), project_root) if audit_cfg.get("docx") else None
                explicit_pdf = _resolve_rel(str(audit_cfg["pdf"]), project_root) if audit_cfg.get("pdf") else None
                target_docx = explicit_docx or produced_docx
                target_pdf = explicit_pdf or (None if target_docx else produced_pdf)
                audit_preset = audit_cfg.get("preset") or paper_cfg.get("preset")
                audit_pal = str(audit_cfg.get("palette") or default_palette)
                reports_dir = out_root / "reports"
                reports_dir.mkdir(parents=True, exist_ok=True)

                if target_docx is not None and target_docx.is_file():
                    audit_res = thesis_audit.audit_docx(target_docx, preset=audit_preset)
                elif target_pdf is not None and target_pdf.is_file():
                    audit_res = thesis_audit.audit_pdf(target_pdf, preset=audit_preset)
                else:
                    raise FileNotFoundError("audit 阶段未找到可审查的 DOCX 或 PDF 文件。")

                audit_json = _write_json(reports_dir / "paper_audit.json", audit_res)
                audit_html = reports_dir / "paper_audit.html"
                thesis_audit.render_audit_html(
                    audit_res,
                    audit_html,
                    palette_name=audit_pal,
                    title=str(audit_cfg.get("title") or f"{project_title} · 学术形式审查报告"),
                )
                artifacts["paper_audit_json"] = str(audit_json)
                artifacts["paper_audit_html"] = str(audit_html)
                step_outputs.extend([str(audit_json), str(audit_html)])

                if bool(audit_cfg.get("strict", False)) and int(audit_res.get("error_count", 0)) > 0:
                    raise RuntimeError(f"paper 形式审查存在 {audit_res.get('error_count')} 项错误（strict=true）")

            elif stage == "poster":
                import academic_poster

                poster_cfg = config["poster"]
                poster_dir = out_root / "poster"
                poster_dir.mkdir(parents=True, exist_ok=True)
                poster_preset = str(poster_cfg.get("preset") or "neurips")
                poster_pal = str(poster_cfg.get("palette") or default_palette)
                fmts = tuple(str(f).lower() for f in (poster_cfg.get("formats") or ["png", "pdf", "html"]))
                out_name = str(poster_cfg.get("out_name") or "conference_poster")

                if poster_cfg.get("from_md"):
                    md_src = poster_cfg.get("markdown") or paper_cfg.get("markdown")
                    if not md_src:
                        raise ValueError("poster.from_md=true 但未指定 markdown 路径。")
                    md_path = _resolve_rel(str(md_src), project_root)
                    poster_spec = academic_poster.spec_from_markdown(
                        md_path,
                        venue=str(poster_cfg.get("venue") or ""),
                        preset=poster_preset,
                    )
                    for ov_k in ("title", "subtitle", "venue", "qr_url", "qr_label"):
                        if poster_cfg.get(ov_k):
                            poster_spec[ov_k] = poster_cfg[ov_k]
                elif poster_cfg.get("spec"):
                    poster_spec, _ = _load_spec_or_inline(poster_cfg["spec"], project_root)
                else:
                    poster_spec = {
                        k: v
                        for k, v in poster_cfg.items()
                        if k not in ("enabled", "from_md", "formats", "out_name", "preview_width", "visual_audit")
                    }

                res = academic_poster.build_conference_poster(
                    poster_spec,
                    poster_dir / out_name,
                    preset=poster_preset,
                    palette_name=poster_pal,
                    formats=fmts,
                    preview_width=int(poster_cfg.get("preview_width") or 2400),
                    visual_audit=bool(poster_cfg.get("visual_audit", False)),
                )
                for fmt_k, out_p in (res.get("outputs") or {}).items():
                    artifacts[f"poster_{fmt_k}"] = str(out_p)
                    step_outputs.append(str(out_p))
                if not res.get("ok"):
                    raise RuntimeError("conference poster 生成失败")

            elif stage == "graphical_abstract":
                import academic_poster

                ga_cfg = _get_ga_cfg(config)
                assert isinstance(ga_cfg, dict)
                ga_dir = out_root / "graphical_abstract"
                ga_dir.mkdir(parents=True, exist_ok=True)
                ga_preset = str(ga_cfg.get("preset") or "elsevier")
                ga_pal = str(ga_cfg.get("palette") or default_palette)
                fmts = tuple(str(f).lower() for f in (ga_cfg.get("formats") or ["png", "pdf", "html"]))
                out_name = str(ga_cfg.get("out_name") or f"graphical_abstract_{ga_preset}")

                if ga_cfg.get("spec"):
                    ga_spec, _ = _load_spec_or_inline(ga_cfg["spec"], project_root)
                else:
                    ga_spec = {
                        k: v
                        for k, v in ga_cfg.items()
                        if k not in ("enabled", "preset", "palette", "formats", "out_name", "visual_audit")
                    }

                res = academic_poster.build_graphical_abstract(
                    ga_spec,
                    ga_dir / out_name,
                    preset=ga_preset,
                    palette_name=ga_pal,
                    formats=fmts,
                    visual_audit=bool(ga_cfg.get("visual_audit", False)),
                )
                for fmt_k, out_p in (res.get("outputs") or {}).items():
                    artifacts[f"graphical_abstract_{fmt_k}"] = str(out_p)
                    step_outputs.append(str(out_p))
                if not res.get("ok"):
                    raise RuntimeError("graphical abstract 生成失败")

            elif stage == "brand":
                import brand_guide

                brand_cfg = config["brand"]
                brand_dir = out_root / "brand"
                brand_dir.mkdir(parents=True, exist_ok=True)
                res = brand_guide.build_brand_guidelines(
                    str(brand_cfg.get("name") or project_title),
                    brand_dir,
                    query=str(brand_cfg.get("query") or ""),
                    tagline=str(brand_cfg.get("tagline") or ""),
                    style=str(brand_cfg.get("style") or "hexagon"),
                    palette_name=str(brand_cfg.get("palette") or default_palette),
                    subtitle=str(brand_cfg.get("subtitle") or ""),
                    website=str(brand_cfg.get("website") or "https://example.org"),
                    contact=str(brand_cfg.get("contact") or "hello@example.org"),
                    export_pdf=bool(brand_cfg.get("export_pdf", True)),
                    export_png=bool(brand_cfg.get("export_png", True)),
                )
                if res.get("html"):
                    artifacts["brand_guidelines_html"] = str(res["html"])
                    step_outputs.append(str(res["html"]))
                if res.get("pdf"):
                    artifacts["brand_guidelines_pdf"] = str(res["pdf"])
                    step_outputs.append(str(res["pdf"]))
                if res.get("logo_suite"):
                    artifacts["brand_logo_suite"] = res["logo_suite"]
                if not res.get("ok"):
                    raise RuntimeError("brand guidelines 生成失败")

            elif stage == "review":
                import review_board

                review_cfg = config.get("review") if isinstance(config.get("review"), dict) else {}
                review_out = out_root / "review.html"
                review_title = str(review_cfg.get("title") or f"{project_title} · 交付审阅看板")
                review_pal = str(review_cfg.get("palette") or default_palette)
                res = review_board.build_review_board(
                    out_root,
                    out_html=review_out,
                    title=review_title,
                    palette_name=review_pal,
                )
                review_html_path = str(review_out)
                artifacts["review_html"] = review_html_path
                step_outputs.append(review_html_path)
                if not res.get("ok"):
                    raise RuntimeError("review board 生成失败")

            steps.append(
                {
                    "name": stage,
                    "status": "ok",
                    "seconds": round(time.perf_counter() - s_start, 3),
                    "outputs": step_outputs,
                    "error": None,
                }
            )
        except Exception as exc:
            overall_ok = False
            steps.append(
                {
                    "name": stage,
                    "status": "failed",
                    "seconds": round(time.perf_counter() - s_start, 3),
                    "outputs": step_outputs,
                    "error": f"{type(exc).__name__}: {exc}",
                }
            )
            if not continue_on_error:
                aborted = True

    manifest: dict[str, Any] = {
        "ok": overall_ok,
        "project_title": project_title,
        "config_path": str(cfg_file),
        "out_dir": str(out_root),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "steps": steps,
        "artifacts": artifacts,
        "review_html": review_html_path,
    }
    _write_json(out_root / "bundle_manifest.json", manifest)
    return manifest


# ---------------------------------------------------------------------------
# 五、CLI 接口
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="project_bundle.py",
        description="yf-design 声明式一键全栈交付编排器（yf-project.json / yf-project.yaml）。",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="创建可一键运行的声明式示范工程脚手架")
    p_init.add_argument("dir", type=Path, help="目标工程目录")
    p_init.add_argument("--mode", choices=("academic", "brand", "full"), default="academic", help="工程模式")
    p_init.add_argument("--title", default="基于感知均匀色板的单源学术出版与视觉交付研究", help="项目标题")
    p_init.add_argument("--author", default="张明远", help="作者姓名")
    p_init.add_argument("--preset", default="cn-thesis-fudan", help="论文/高校模板预设")
    p_init.add_argument("--palette", default="academic-paper", help="共享 OKLCH 色板名")
    p_init.add_argument("--brand-name", default="", help="品牌名称（brand/full 模式生效）")
    p_init.add_argument("--yaml", dest="as_yaml", action="store_true", help="写出 yf-project.yaml（默认 JSON）")
    p_init.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")

    p_run = sub.add_parser("run", help="执行声明式全栈交付编排并生成 bundle_manifest.json 与 review.html")
    p_run.add_argument("config_or_dir", type=Path, help="yf-project.json/.yaml 文件或所在工程目录")
    p_run.add_argument("--out-dir", type=Path, default=None, help="覆盖配置中的交付输出目录")
    p_run.add_argument(
        "--only",
        default="",
        help="仅执行指定阶段（逗号分隔，如 figures,paper,audit,poster,ga,brand,review）",
    )
    p_run.add_argument("--skip-latex-compile", action="store_true", help="跳过外部 LaTeX 编译器调用")
    p_run.add_argument("--continue-on-error", action="store_true", help="单阶段失败后继续执行其余阶段")
    p_run.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")

    p_val = sub.add_parser("validate", help="静态校验项目配置合法性与引用路径（不执行渲染）")
    p_val.add_argument("config_or_dir", type=Path, help="yf-project.json/.yaml 文件或所在工程目录")
    p_val.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")

    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.command == "init":
        result = init_bundle_project(
            args.dir,
            mode=args.mode,
            title=args.title,
            author=args.author,
            preset=args.preset,
            palette=args.palette,
            brand_name=args.brand_name,
            as_yaml=args.as_yaml,
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"[yf-design bundle init] OK | 配置：{result['config_path']}（共 {len(result['files'])} 个文件）")
        return 0 if result["ok"] else 1

    if args.command == "validate":
        result = validate_bundle_config(args.config_or_dir)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            status = "PASS" if result["ok"] else "FAIL"
            print(
                f"[yf-design bundle validate] {status} | 启用阶段：{', '.join(result['stages'])} | "
                f"错误：{len(result['errors'])}"
            )
            for err in result["errors"]:
                print(f"  - ERROR: {err}", file=sys.stderr)
        return 0 if result["ok"] else 1

    if args.command == "run":
        only_set = (
            {s.strip() for s in args.only.split(",") if s.strip()}
            if args.only.strip()
            else None
        )
        result = run_bundle(
            args.config_or_dir,
            out_dir=args.out_dir,
            only=only_set,
            skip_latex_compile=args.skip_latex_compile,
            continue_on_error=args.continue_on_error,
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            status = "PASS" if result["ok"] else "FAIL"
            print(
                f"[yf-design bundle run] {status} | 用时 {result['elapsed_sec']}s | "
                f"输出：{result['out_dir']} | 审阅看板：{result.get('review_html') or '-'}"
            )
        return 0 if result["ok"] else 1

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
