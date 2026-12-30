"""Zero-dependency YAML subset parser/serializer and project bundle config loader/validator."""
from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

CONFIG_FILENAMES: tuple[str, ...] = ("yf-project.json", "yf-project.yaml", "yf-project.yml")

STAGE_ORDER: tuple[str, ...] = (
    "figures",
    "editorial_charts",
    "paper",
    "audit",
    "poster",
    "graphical_abstract",
    "cards",
    "ui_kit",
    "brand",
    "brand_collateral",
    "review",
)

STAGE_ALIASES: dict[str, str] = {
    "figures": "figures",
    "figure": "figures",
    "editorial_charts": "editorial_charts",
    "editorial-charts": "editorial_charts",
    "editorial": "editorial_charts",
    "charts": "editorial_charts",
    "storyboard": "editorial_charts",
    "paper": "paper",
    "audit": "audit",
    "poster": "poster",
    "graphical_abstract": "graphical_abstract",
    "graphical-abstract": "graphical_abstract",
    "ga": "graphical_abstract",
    "cards": "cards",
    "social-cards": "cards",
    "social_cards": "cards",
    "ui_kit": "ui_kit",
    "ui-kit": "ui_kit",
    "ui": "ui_kit",
    "brand": "brand",
    "brand_collateral": "brand_collateral",
    "brand-collateral": "brand_collateral",
    "collateral": "brand_collateral",
    "review": "review",
}

_HEX_COLOR_RE = re.compile(
    r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})(?=$|[\s,\]\}])"
)
_INT_RE = re.compile(r"^[+-]?(?:0|[1-9][0-9]*)$")
_FLOAT_RE = re.compile(r"^[+-]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?|[0-9]+[eE][+-]?[0-9]+)$")
_BLOCK_HEADER_RE = re.compile(r"^([|>])([+-]?)(?:\d*)$")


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
            if not line[:i].strip():
                return ""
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
    if len(val) >= 2 and val[0] == '"' and val[-1] == '"':
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return val[1:-1]
    if len(val) >= 2 and val[0] == "'" and val[-1] == "'":
        return val[1:-1].replace("''", "'")
    if val.startswith("[") and val.endswith("]"):
        inner = val[1:-1].strip()
        if not inner:
            return []
        return [_parse_yaml_scalar(item) for item in _split_flow_items(inner)]
    if val.startswith("{") and val.endswith("}"):
        inner = val[1:-1].strip()
        if not inner:
            return {}
        out: dict[str, Any] = {}
        for entry in _split_flow_items(inner):
            cpos = _find_mapping_colon(entry)
            if cpos < 0:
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

    trailing_blanks = 0
    while collected and collected[-1] == "":
        collected.pop()
        trailing_blanks += 1

    if not collected:
        return ("", idx)

    if style == "|":
        text = "\n".join(collected)
    else:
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

            m_blk = _BLOCK_HEADER_RE.match(rest)
            if m_blk:
                val, idx = _consume_block_scalar(raw_lines, idx + 1, list_indent, m_blk.group(1), m_blk.group(2))
                items.append(val)
                continue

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

                nxt = _next_significant(idx)
                if nxt < n:
                    nxt_indent, nxt_stripped = _line_info(nxt)
                    if nxt_indent > list_indent and not (nxt_stripped == "-" or nxt_stripped.startswith("- ")):
                        more, idx = _parse_mapping(nxt, nxt_indent)
                        item_dict.update(more)
                items.append(item_dict)
                continue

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
    if stage == "editorial_charts":
        ec = config.get("editorial_charts")
        if not isinstance(ec, dict) or ec.get("enabled") is False:
            return False
        return bool(ec.get("charts") or ec.get("data_files") or ec.get("storyboard"))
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
    if stage == "cards":
        cc = config.get("cards")
        if not isinstance(cc, dict) or cc.get("enabled") is False:
            return False
        return bool(cc.get("spec") or cc.get("slides"))
    if stage == "ui_kit":
        uc = config.get("ui_kit")
        if not isinstance(uc, dict) or uc.get("enabled") is False:
            return False
        return bool(
            uc.get("enabled") is True
            or uc.get("tokens") is not False
            or uc.get("react")
            or uc.get("scaffold")
            or uc.get("palette")
            or uc.get("brand")
            or uc.get("brand_name")
        )
    if stage == "brand":
        bc = config.get("brand")
        return isinstance(bc, dict) and bc.get("enabled") is not False and bool(bc.get("name"))
    if stage == "brand_collateral":
        bcc = config.get("brand_collateral")
        if not isinstance(bcc, dict) or bcc.get("enabled") is False:
            return False
        brand_cfg = config.get("brand") if isinstance(config.get("brand"), dict) else {}
        proj_cfg = config.get("project") if isinstance(config.get("project"), dict) else {}
        return bool(bcc.get("name") or brand_cfg.get("name") or proj_cfg.get("title") or config.get("title"))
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

    audit_cfg = config.get("audit")
    if isinstance(audit_cfg, dict) and audit_cfg.get("enabled") is not False:
        for opt_key in ("docx", "pdf"):
            opt_val = audit_cfg.get(opt_key)
            if opt_val:
                p = _resolve_rel(str(opt_val), project_root)
                if not p.is_file():
                    errors.append(f"audit.{opt_key} 文件不存在：{opt_val}")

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

    ga_cfg = _get_ga_cfg(config)
    if isinstance(ga_cfg, dict) and ga_cfg.get("enabled") is not False:
        if isinstance(ga_cfg.get("spec"), str):
            p = _resolve_rel(ga_cfg["spec"], project_root)
            if not p.is_file():
                errors.append(f"graphical_abstract.spec 文件不存在：{ga_cfg['spec']}")

    ed_cfg = config.get("editorial_charts")
    if isinstance(ed_cfg, dict) and ed_cfg.get("enabled") is not False:
        for idx, item in enumerate(ed_cfg.get("charts") or []):
            if not isinstance(item, dict):
                errors.append(f"editorial_charts.charts[{idx}] 必须为对象")
                continue
            spec_ref = item.get("spec")
            if isinstance(spec_ref, str):
                p = _resolve_rel(spec_ref, project_root)
                if not p.is_file():
                    errors.append(f"editorial_charts.charts[{idx}].spec 文件不存在：{spec_ref}")
            elif not isinstance(spec_ref, dict):
                errors.append(f"editorial_charts.charts[{idx}] 缺少有效 spec（文件路径或内联对象）")
        for idx, item in enumerate(ed_cfg.get("data_files") or []):
            if isinstance(item, str):
                raw_data_ref = item
            elif isinstance(item, dict):
                raw_data_ref = item.get("path") or item.get("file") or item.get("data")
            else:
                errors.append(f"editorial_charts.data_files[{idx}] 必须为路径或对象")
                continue
            if not raw_data_ref:
                errors.append(f"editorial_charts.data_files[{idx}] 缺少数据文件路径")
            else:
                p = _resolve_rel(str(raw_data_ref), project_root)
                if not p.is_file():
                    errors.append(f"editorial_charts.data_files[{idx}] 数据文件不存在：{raw_data_ref}")
        sb_ref = ed_cfg.get("storyboard")
        if isinstance(sb_ref, str):
            p = _resolve_rel(sb_ref, project_root)
            if not p.is_file():
                errors.append(f"editorial_charts.storyboard 文件不存在：{sb_ref}")
        elif isinstance(sb_ref, dict) and isinstance(sb_ref.get("spec"), str):
            p = _resolve_rel(sb_ref["spec"], project_root)
            if not p.is_file():
                errors.append(f"editorial_charts.storyboard.spec 文件不存在：{sb_ref['spec']}")

    cards_cfg = config.get("cards")
    if isinstance(cards_cfg, dict) and cards_cfg.get("enabled") is not False:
        if isinstance(cards_cfg.get("spec"), str):
            p = _resolve_rel(cards_cfg["spec"], project_root)
            if not p.is_file():
                errors.append(f"cards.spec 文件不存在：{cards_cfg['spec']}")
        for opt_key in ("theme", "reference_image"):
            opt_val = cards_cfg.get(opt_key)
            if isinstance(opt_val, str) and opt_val.strip():
                p = _resolve_rel(opt_val, project_root)
                if not p.is_file():
                    errors.append(f"cards.{opt_key} 文件不存在：{opt_val}")

    ui_cfg = config.get("ui_kit")
    if isinstance(ui_cfg, dict) and ui_cfg.get("enabled") is not False:
        ref_img = ui_cfg.get("reference_image")
        if isinstance(ref_img, str) and ref_img.strip():
            p = _resolve_rel(ref_img, project_root)
            if not p.is_file():
                errors.append(f"ui_kit.reference_image 文件不存在：{ref_img}")

    bc_cfg = config.get("brand_collateral")
    if isinstance(bc_cfg, dict) and bc_cfg.get("enabled") is not False:
        brand_fb = config.get("brand") if isinstance(config.get("brand"), dict) else {}
        if not (bc_cfg.get("name") or brand_fb.get("name") or project_title):
            errors.append("brand_collateral 缺少品牌名称（请配置 name 或 brand.name）")

    if not any(s != "review" for s in enabled_stages):
        warnings.append("配置中未启用任何内容生成阶段，仅启用了 review 看板阶段。")

    try:
        from _spec_schema import normalize_and_validate_spec
        if isinstance(config, dict):
            spec_res = normalize_and_validate_spec("bundle", config, strict=False)
            seen = set(warnings)
            for w in spec_res.get("warnings") or []:
                if w not in seen:
                    warnings.append(w)
                    seen.add(w)
    except Exception:
        pass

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
