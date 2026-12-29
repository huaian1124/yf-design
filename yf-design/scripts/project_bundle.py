"""yf-design v5.7.0 声明式一键全栈交付编排器（11 阶段全栈编排 + 跨资产 OKLCH 品牌 DNA 审计，零新增第三方依赖）。

支持从单个 `yf-project.json` 或 `yf-project.yaml` / `yf-project.yml` 声明式配置出发，
按依赖顺序自动编排 figures → editorial_charts → paper → audit → poster → graphical_abstract →
cards → ui_kit → brand → brand_collateral → review，
并自动执行跨资产 OKLCH 品牌 DNA 一致性审计，输出 `bundle_manifest.json`、`audits/brand_dna_audit.json` 与离线双模式交互式 `review.html`。
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import html as html_lib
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

    # 6. editorial_charts 校验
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

    # 7. cards 校验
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

    # 8. ui_kit 校验
    ui_cfg = config.get("ui_kit")
    if isinstance(ui_cfg, dict) and ui_cfg.get("enabled") is not False:
        ref_img = ui_cfg.get("reference_image")
        if isinstance(ref_img, str) and ref_img.strip():
            p = _resolve_rel(ref_img, project_root)
            if not p.is_file():
                errors.append(f"ui_kit.reference_image 文件不存在：{ref_img}")

    # 9. brand_collateral 校验
    bc_cfg = config.get("brand_collateral")
    if isinstance(bc_cfg, dict) and bc_cfg.get("enabled") is not False:
        brand_fb = config.get("brand") if isinstance(config.get("brand"), dict) else {}
        if not (bc_cfg.get("name") or brand_fb.get("name") or project_title):
            errors.append("brand_collateral 缺少品牌名称（请配置 name 或 brand.name）")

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
    if norm_mode not in ("academic", "brand", "full", "flagship"):
        raise ValueError(f"未知脚手架模式 {mode!r}，可选：academic, brand, full, flagship")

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
            "website": "https://qinghe-studio.cn/yf-design",
            "contact": "contact@qinghe-studio.cn",
            "export_pdf": True,
            "export_png": True,
        }

    if norm_mode == "flagship":
        import social_cards

        flagship_pal = clean_palette if clean_palette in social_cards.ALL_PALETTES else "warm-editorial"
        config["project"]["palette"] = flagship_pal

        ed_dir = root / "editorial_charts"
        ed_dir.mkdir(parents=True, exist_ok=True)
        ed_chart_path = ed_dir / "kpi_growth.chart.json"
        ed_chart_spec: dict[str, Any] = {
            "type": "bar_ranked",
            "title": "各业务线年度净留存与设计一致性表现",
            "subtitle": "全栈 OKLCH 令牌统一驱动后，核心产品线留存显著高于 110% 标杆线",
            "source": f"{clean_brand} 年度产品分析报告",
            "unit": "%",
            "labels": ["设计系统云平台", "数据叙事工作台", "社媒视觉工厂", "出版排版引擎"],
            "values": [126.4, 118.2, 113.5, 108.9],
            "reference_line": {"value": 110.0, "label": "行业标杆 110%"},
        }
        ed_chart_path.write_text(json.dumps(ed_chart_spec, ensure_ascii=False, indent=2), encoding="utf-8")
        created_files.append(ed_chart_path)

        cards_dir = root / "cards"
        cards_dir.mkdir(parents=True, exist_ok=True)
        cards_spec_path = cards_dir / "launch_cards.json"
        social_cards.init_cards_spec(
            cards_spec_path,
            style="editorial-magazine",
            fmt="xiaohongshu",
            palette_name=flagship_pal,
            title=clean_title,
        )
        created_files.append(cards_spec_path)

        config["editorial_charts"] = {
            "charts": [
                {
                    "spec": "editorial_charts/kpi_growth.chart.json",
                    "out_name": "kpi_growth",
                    "style": "editorial",
                    "palette": flagship_pal,
                    "formats": ["svg", "png", "html"],
                    "scale": 2,
                }
            ]
        }
        config["cards"] = {
            "spec": "cards/launch_cards.json",
            "format": "xiaohongshu",
            "style": "editorial-magazine",
            "palette": flagship_pal,
            "pdf": True,
            "psd": False,
        }
        config["ui_kit"] = {
            "palette": flagship_pal,
            "brand_name": clean_brand,
            "react": True,
            "scaffold": "landing",
        }
        config["brand"] = {
            "name": clean_brand,
            "style": "golden-spiral",
            "palette": flagship_pal,
            "subtitle": "Full-Stack Visual Identity & Design System",
            "tagline": f"以共享 OKLCH 感知色板构筑 {clean_brand} 全链路视觉秩序",
            "website": "https://qinghe-studio.cn/yf-design",
            "contact": "contact@qinghe-studio.cn",
            "export_pdf": True,
            "export_png": True,
        }
        config["brand_collateral"] = {
            "enabled": True,
            "style": "golden-spiral",
            "palette": flagship_pal,
            "person_name": clean_author,
            "person_title": "首席设计师 · Principal Designer",
            "include_icons": True,
            "export_docx": True,
            "export_pdf": True,
        }

    review_pal = config["project"]["palette"]
    config["review"] = {
        "enabled": True,
        "title": f"{clean_title} · 交付审阅看板",
        "palette": review_pal,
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


_DNA_HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_DNA_SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    "node_modules",
    ".yf-design-runtime",
    "audits",
    "ui_audit",
})


def _norm_hex6(raw: str) -> str | None:
    s = str(raw or "").strip().lstrip("#").upper()
    if len(s) == 3 and all(c in "0123456789ABCDEF" for c in s):
        return "".join(c * 2 for c in s)
    if len(s) == 6 and all(c in "0123456789ABCDEF" for c in s):
        return s
    return None


def audit_bundle_brand_dna(
    out_dir: Path,
    *,
    palette_name: str = "warm-editorial",
    expected_accent: str | None = None,
) -> dict[str, Any]:
    """跨资产 OKLCH 品牌 DNA 一致性审计：拦截禁止 Tailwind 色值并核对主题色家族覆盖率。"""
    import os
    import palette as palette_mod

    root = Path(out_dir).resolve()
    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    raw_accent = expected_accent or str(theme.get("accent") or "#B84A27")
    norm_acc = _norm_hex6(raw_accent) or "B84A27"
    accent_hex = f"#{norm_acc}"

    tokens = palette_mod.build_semantic_tokens(accent_hex)
    light_vars = palette_mod.build_mode_vars(tokens["light"], is_dark=False)
    dark_vars = palette_mod.build_mode_vars(tokens["dark"], is_dark=True)

    family_hexes: set[str] = {norm_acc}
    for k in ("accent", "bg", "ink", "muted", "surface", "border", "secondary"):
        v = theme.get(k)
        if isinstance(v, str):
            h = _norm_hex6(v)
            if h:
                family_hexes.add(h)
    acc_scale = theme.get("accent_scale")
    if isinstance(acc_scale, dict):
        for v in acc_scale.values():
            if isinstance(v, str):
                h = _norm_hex6(v)
                if h:
                    family_hexes.add(h)
    for mapping in (tokens.get("light") or {}, tokens.get("dark") or {}, light_vars, dark_vars):
        if isinstance(mapping, dict):
            for v in mapping.values():
                if isinstance(v, str):
                    h = _norm_hex6(v)
                    if h:
                        family_hexes.add(h)

    scanned_files = 0
    consistent_files = 0
    warning_count = 0
    tailwind_leaks: list[dict[str, Any]] = []
    issues: list[str] = []

    if root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _DNA_SKIP_DIRS and not d.lower().endswith("_ui_audit")
            )
            cur = Path(dirpath)
            for fname in sorted(filenames):
                low_name = fname.lower()
                if low_name == "review.html" or "before" in low_name:
                    continue
                ext = Path(fname).suffix.lower()
                if ext not in (".html", ".css", ".svg"):
                    continue
                fpath = cur / fname
                try:
                    text = fpath.read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue

                scanned_files += 1
                rel_path = fpath.relative_to(root).as_posix()
                found_hexes: set[str] = set()
                for m in _DNA_HEX_RE.finditer(text):
                    h = _norm_hex6(m.group(1))
                    if h:
                        found_hexes.add(h)

                leaks = palette_mod.detect_tailwind_hexes(found_hexes)
                if leaks:
                    leak_tags = [f"#{h}" for h in leaks]
                    tailwind_leaks.append({"file": rel_path, "hexes": leak_tags})
                    issues.append(f"[ERROR] {rel_path}: 检测到禁止 Tailwind 默认色值 {', '.join(leak_tags)}")
                    continue

                uses_vars = ("--yf-" in text) or ("--brand-" in text)
                uses_family = bool(found_hexes & family_hexes)
                if uses_family or uses_vars or not found_hexes:
                    consistent_files += 1
                else:
                    warning_count += 1
                    issues.append(f"[WARN] {rel_path}: 未检测到当前 OKLCH 主题色家族（{palette_name}）或语义变量")

    error_count = sum(len(item["hexes"]) for item in tailwind_leaks)
    consistency_ratio = round(consistent_files / scanned_files, 4) if scanned_files > 0 else 1.0
    consistency_score = int(round(consistency_ratio * 100))

    return {
        "ok": error_count == 0,
        "palette": palette_name,
        "expected_accent": accent_hex,
        "scanned_files": scanned_files,
        "consistent_files": consistent_files,
        "consistency_ratio": consistency_ratio,
        "consistency_score": consistency_score,
        "error_count": error_count,
        "warning_count": warning_count,
        "tailwind_leaks": tailwind_leaks,
        "issues": issues,
    }


_PREFLIGHT_SKIP_DIRS: frozenset[str] = frozenset({
    ".git",
    "__pycache__",
    "node_modules",
    ".yf-design-runtime",
    "audits",
    "_visual_diffs",
    "_tmp",
    "ui_audit",
})
_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_PLACEHOLDER_DOMAIN_RE = re.compile(r"\b(?:example\.org|example\.com|lorem\s+ipsum)\b", re.IGNORECASE)
_PLACEHOLDER_MARKER_RE = re.compile(r"\b(?:TODO|FIXME|TBD|PLACEHOLDER)\b")
_SIGNOFF_FILENAMES: frozenset[str] = frozenset({
    "delivery_signoff.html",
    "delivery_signoff.json",
})
_BRAND_COMPLIANCE_EXTS: frozenset[str] = frozenset({
    ".html",
    ".htm",
    ".css",
    ".svg",
    ".png",
    ".jpg",
    ".jpeg",
    ".pdf",
    ".docx",
})
from _common import VERSION as _YF_VERSION

_SIGNOFF_VERSION = f"v{_YF_VERSION}"


def _compute_artifact_manifest(dist_dir: Path | str) -> list[dict[str, Any]]:
    """计算交付目录所有正式产物的相对路径、字节数与 SHA-256 摘要（排除签发证明与临时文件）。"""
    import os

    root = Path(dist_dir).resolve()
    if not root.is_dir():
        return []

    manifest: list[dict[str, Any]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in _PREFLIGHT_SKIP_DIRS
            and not d.lower().endswith("_ui_audit")
            and not d.startswith("_tmp")
        )
        cur = Path(dirpath)
        for fname in sorted(filenames):
            low = fname.lower()
            if low in _SIGNOFF_FILENAMES or low.startswith("delivery_signoff.") or low.startswith("_tmp"):
                continue
            fpath = cur / fname
            if not fpath.is_file():
                continue
            try:
                digest = hashlib.sha256()
                size = 0
                with fpath.open("rb") as fh:
                    while True:
                        chunk = fh.read(65536)
                        if not chunk:
                            break
                        size += len(chunk)
                        digest.update(chunk)
            except OSError:
                continue
            rel = fpath.relative_to(root).as_posix()
            manifest.append({
                "path": rel,
                "bytes": size,
                "sha256": digest.hexdigest(),
            })
    manifest.sort(key=lambda item: item["path"])
    return manifest


def _format_byte_size(num_bytes: int) -> str:
    n = max(0, int(num_bytes))
    if n < 1024:
        return f"{n} B"
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.2f} MB"


def _render_delivery_signoff_html(
    signoff_data: dict[str, Any],
    *,
    palette_name: str = "warm-editorial",
) -> str:
    """生成零 CDN、浅/深双模式离线交付签发证明 delivery_signoff.html。"""
    import palette as palette_mod

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    acc_hex = str(theme.get("accent") or "#B84A27")
    sem_tokens = palette_mod.build_semantic_tokens(acc_hex)
    light_vars = palette_mod.build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = palette_mod.build_mode_vars(sem_tokens["dark"], is_dark=True)

    status = str(signoff_data.get("signoff_status") or "REJECTED").upper()
    stamp_map = {
        "APPROVED": ("APPROVED · 准予交付", "status-pass"),
        "INCOMPLETE": ("INCOMPLETE · 检查不完整", "status-warn"),
        "REJECTED": ("REJECTED · 阻断拦截", "status-fail"),
    }
    stamp_label, stamp_cls = stamp_map.get(status, ("REJECTED · 阻断拦截", "status-fail"))

    issued_at = html_lib.escape(str(signoff_data.get("issued_at_utc") or ""))
    version = html_lib.escape(str(signoff_data.get("version") or _SIGNOFF_VERSION))
    pal_esc = html_lib.escape(str(signoff_data.get("palette") or palette_name))
    score = int(signoff_data.get("score") or 0)
    passed_dims = int(signoff_data.get("passed_dimensions") or 0)
    total_dims = int(signoff_data.get("total_dimensions") or 6)
    target_dir = html_lib.escape(str(signoff_data.get("out_dir") or ""))

    checks = signoff_data.get("checks") or {}
    brand_dna = checks.get("brand_dna") or {}
    placeholder_ck = checks.get("placeholder_leaks") or {}
    ui_apca = checks.get("ui_apca") or {}
    ui_render = checks.get("ui_render") or {}
    brand_comp = checks.get("brand_compliance") or {}
    pdf_ck = checks.get("pdf_integrity") or {}
    img_ck = checks.get("image_resolution") or {}
    vr_ck = checks.get("visual_regression") or {}

    def _card_status(flag: str) -> tuple[str, str]:
        if flag == "PASS":
            return ("PASS · 通过", "badge-pass")
        if flag == "WARN":
            return ("WARN · 提示", "badge-warn")
        if flag == "INCOMPLETE":
            return ("INCOMPLETE · 待补全", "badge-warn")
        if flag == "SKIP":
            return ("SKIP · 未启用", "badge-skip")
        return ("FAIL · 阻断", "badge-fail")

    dna_flag = "PASS" if brand_dna.get("ok") else "FAIL"
    dna_summary = (
        f"扫描 {int(brand_dna.get('scanned_files', 0))} 个文件，"
        f"一致性 {int(brand_dna.get('consistency_score', 0))}%，"
        f"泄漏 {int(brand_dna.get('error_count', 0))} 处"
    )

    ph_flag = "PASS" if placeholder_ck.get("ok") else "FAIL"
    ph_summary = (
        f"扫描 {int(placeholder_ck.get('scanned_files', 0))} 个文本文件，"
        f"占位符泄漏 {int(placeholder_ck.get('leak_count', 0))} 处"
    )

    if ui_render.get("enabled"):
        if int(ui_render.get("rendered_pages", 0)) == 0 or ui_render.get("incomplete"):
            ui_flag = "INCOMPLETE"
        elif ui_apca.get("ok") and ui_render.get("ok"):
            ui_flag = "PASS"
        else:
            ui_flag = "FAIL"
        ui_summary = (
            f"静态 HTML {int(ui_apca.get('html_scanned', 0))} 份，"
            f"真渲染 {int(ui_render.get('rendered_pages', 0))} 页，"
            f"渲染错误 {int(ui_render.get('error_count', 0))}"
        )
    else:
        ui_flag = "PASS" if ui_apca.get("ok") else "FAIL"
        ui_summary = (
            f"静态 HTML {int(ui_apca.get('html_scanned', 0))} 份，"
            f"错误 {int(ui_apca.get('ui_error_count', 0))}，未启用真渲染"
        )

    if not brand_comp or not brand_comp.get("enabled", False):
        bc_flag = "SKIP"
        bc_summary = "已通过参数跳过多媒介品牌合规巡检"
    elif brand_comp.get("skipped"):
        bc_flag = "WARN"
        bc_summary = str(brand_comp.get("reason") or "无可检多媒介文件")
    elif brand_comp.get("incomplete"):
        bc_flag = "INCOMPLETE"
        bc_summary = (
            f"成功 {int(brand_comp.get('succeeded_files', 0))} / "
            f"失败 {int(brand_comp.get('failed_files', 0))}，"
            f"评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )
    elif int(brand_comp.get("p0_count", 0)) > 0:
        bc_flag = "FAIL"
        bc_summary = (
            f"P0 阻断 {int(brand_comp.get('p0_count', 0))} 项，"
            f"评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )
    else:
        bc_flag = "PASS" if brand_comp.get("deliverable", True) else "WARN"
        bc_summary = (
            f"成功 {int(brand_comp.get('succeeded_files', 0))} 份，"
            f"P0 0 项，评分 {int(brand_comp.get('score', 0))} ({brand_comp.get('grade', 'N/A')})"
        )

    media_ok = bool(pdf_ck.get("ok", True)) and bool(img_ck.get("ok", True))
    media_flag = "PASS" if media_ok else "FAIL"
    media_summary = (
        f"PDF {int(pdf_ck.get('valid_pdfs', 0))}/{int(pdf_ck.get('scanned_pdfs', 0))} 正常，"
        f"位图 {int(img_ck.get('valid_images', 0))}/{int(img_ck.get('scanned_images', 0))} 正常"
    )

    if not vr_ck:
        vr_flag = "SKIP"
        vr_summary = "未提供黄金基线目录（--baseline-dir）"
    else:
        vr_sum = vr_ck.get("summary") or {}
        vr_fail = int(vr_sum.get("failed", 0))
        vr_miss = int(vr_sum.get("missing", 0))
        vr_no_eff = int(vr_ck.get("no_effective_region_count", 0))
        if vr_fail > 0 or vr_miss > 0 or vr_no_eff > 0:
            vr_flag = "FAIL"
        else:
            vr_flag = "PASS"
        vr_summary = f"FAIL {vr_fail}，MISSING {vr_miss}，全遮罩无效区 {vr_no_eff}"

    dim_cards = [
        ("色彩与品牌 DNA", dna_flag, dna_summary),
        ("占位符清零", ph_flag, ph_summary),
        ("UI 审美与渲染", ui_flag, ui_summary),
        ("品牌多媒介合规", bc_flag, bc_summary),
        ("PDF / 位图完整度", media_flag, media_summary),
        ("视觉回归基线", vr_flag, vr_summary),
    ]
    skip_dims = sum(1 for _, fl, _ in dim_cards if fl == "SKIP")
    active_dims = len(dim_cards) - skip_dims
    active_passed = sum(1 for _, fl, _ in dim_cards if fl == "PASS")
    dims_display = (
        f"{active_passed} / {active_dims}（跳过 {skip_dims} 项）"
        if skip_dims > 0
        else f"{passed_dims} / {total_dims}"
    )
    cards_html_parts: list[str] = []
    for label, flag, desc in dim_cards:
        badge_text, badge_cls = _card_status(flag)
        cards_html_parts.append(
            f'<article class="dim-card">'
            f'<div class="dim-card-head">'
            f'<h3 class="dim-title">{html_lib.escape(label)}</h3>'
            f'<span class="badge {badge_cls}">{html_lib.escape(badge_text)}</span>'
            f'</div>'
            f'<p class="dim-desc">{html_lib.escape(desc)}</p>'
            f'</article>'
        )
    pdf_pub_ck = checks.get("pdf_pub_audit") or {}
    if pdf_pub_ck.get("enabled"):
        pp_err = int(pdf_pub_ck.get("error_count", 0))
        pp_warn = int(pdf_pub_ck.get("warning_count", 0))
        pp_audited = int(pdf_pub_ck.get("audited_pdfs", 0))
        pp_min_score = int(pdf_pub_ck.get("min_score", 0))
        pp_min_grade = str(pdf_pub_ck.get("min_grade") or "N/A")
        if pdf_pub_ck.get("incomplete") and pp_err == 0:
            pp_flag = "INCOMPLETE"
        elif pdf_pub_ck.get("ok"):
            pp_flag = "PASS"
        else:
            pp_flag = "FAIL"
        pp_summary_html = (
            f"检验 {pp_audited} 份，最低评分 {pp_min_score} ({html_lib.escape(pp_min_grade)})，"
            f'<span class="nowrap">Error {pp_err} / Warning {pp_warn}</span>'
        )
        pp_links_parts: list[str] = []
        for rep in pdf_pub_ck.get("reports") or []:
            rep_file = html_lib.escape(str(rep.get("file") or ""))
            rep_href_raw = str(rep.get("report_html") or "").strip()
            rep_score = int(rep.get("score", 0))
            rep_grade = html_lib.escape(str(rep.get("grade") or "N/A"))
            if rep_href_raw:
                rep_href = html_lib.escape(rep_href_raw)
                pp_links_parts.append(
                    f'<li><a href="{rep_href}">{rep_file}（{rep_score} / {rep_grade}）</a></li>'
                )
            else:
                pp_links_parts.append(f"<li>{rep_file}（未生成报告）</li>")
        pp_extra = f'<ul class="dim-links">{"".join(pp_links_parts)}</ul>' if pp_links_parts else ""
        pp_badge_text, pp_badge_cls = _card_status(pp_flag)
        cards_html_parts.append(
            f'<article class="dim-card">'
            f'<div class="dim-card-head">'
            f'<h3 class="dim-title">PDF 出版质量预检（7 维）</h3>'
            f'<span class="badge {pp_badge_cls}">{html_lib.escape(pp_badge_text)}</span>'
            f'</div>'
            f'<p class="dim-desc">{pp_summary_html}</p>'
            f'{pp_extra}'
            f'</article>'
        )
        active_dims += 1
        if pp_flag == "PASS":
            active_passed += 1
        dims_display = (
            f"{active_passed} / {active_dims}（跳过 {skip_dims} 项）"
            if skip_dims > 0
            else f"{passed_dims} / {total_dims}"
        )
    dims_matrix_heading = "七维核查卡片矩阵" if pdf_pub_ck.get("enabled") else "六维核查卡片矩阵"
    cards_html = "\n".join(cards_html_parts)

    manifest = signoff_data.get("artifact_manifest") or []
    rows_html_parts: list[str] = []
    for item in manifest:
        p_esc = html_lib.escape(str(item.get("path") or ""))
        sz_esc = html_lib.escape(_format_byte_size(int(item.get("bytes") or 0)))
        h_esc = html_lib.escape(str(item.get("sha256") or ""))
        rows_html_parts.append(
            f"<tr>"
            f'<td data-label="产物路径" class="col-path"><code>{p_esc}</code></td>'
            f'<td data-label="文件大小" class="col-size">{sz_esc}</td>'
            f'<td data-label="SHA-256 存证摘要" class="col-hash"><code>{h_esc}</code></td>'
            f"</tr>"
        )
    if not rows_html_parts:
        rows_html_parts.append(
            '<tr><td data-label="存证状态" colspan="3" class="empty-row">当前交付目录无正式产物文件可存证。</td></tr>'
        )
    rows_html = "\n".join(rows_html_parts)

    blocking_list = signoff_data.get("blocking_errors") or []
    warnings_list = signoff_data.get("warnings") or []
    issues_section = ""
    if blocking_list or warnings_list:
        b_items = "".join(f'<li class="issue-block">{html_lib.escape(str(x))}</li>' for x in blocking_list)
        w_items = "".join(f'<li class="issue-warn">{html_lib.escape(str(x))}</li>' for x in warnings_list)
        issues_section = (
            '<section class="section-block" aria-labelledby="issues-heading">'
            '<h2 id="issues-heading">阻断与提示明细</h2>'
            f'<ul class="issue-list">{b_items}{w_items}</ul>'
            '</section>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>交付签发证明 · {stamp_label}</title>
<style>
  :root {{
    color-scheme: light dark;
    --bg: {light_vars["--bg"]};
    --surface: {light_vars["--surface"]};
    --fg: {light_vars["--fg"]};
    --muted: {light_vars["--fg-sec"]};
    --border: {light_vars["--border"]};
    --accent: {light_vars["--accent"]};
    --pass-bg: {light_vars["--pass-bg"]};
    --pass-fg: {light_vars["--pass-fg"]};
    --pass-bd: {light_vars["--pass-fg"]};
    --warn-bg: {light_vars["--warn-bg"]};
    --warn-fg: {light_vars["--warn-fg"]};
    --warn-bd: {light_vars["--warn-fg"]};
    --fail-bg: {light_vars["--fail-bg"]};
    --fail-fg: {light_vars["--fail-fg"]};
    --fail-bd: {light_vars["--fail-fg"]};
    --skip-bg: {light_vars["--surface-alt"]};
    --skip-fg: {light_vars["--fg-sec"]};
    --skip-bd: {light_vars["--border-strong"]};
    --shadow: 0 2px 10px rgba(0, 0, 0, 0.05);
  }}
  @media (prefers-color-scheme: dark) {{
    :root:not([data-theme="light"]) {{
      --bg: {dark_vars["--bg"]};
      --surface: {dark_vars["--surface"]};
      --fg: {dark_vars["--fg"]};
      --muted: {dark_vars["--fg-sec"]};
      --border: {dark_vars["--border"]};
      --accent: {dark_vars["--accent"]};
      --pass-bg: {dark_vars["--pass-bg"]};
      --pass-fg: {dark_vars["--pass-fg"]};
      --pass-bd: {dark_vars["--pass-fg"]};
      --warn-bg: {dark_vars["--warn-bg"]};
      --warn-fg: {dark_vars["--warn-fg"]};
      --warn-bd: {dark_vars["--warn-fg"]};
      --fail-bg: {dark_vars["--fail-bg"]};
      --fail-fg: {dark_vars["--fail-fg"]};
      --fail-bd: {dark_vars["--fail-fg"]};
      --skip-bg: {dark_vars["--surface-alt"]};
      --skip-fg: {dark_vars["--fg-sec"]};
      --skip-bd: {dark_vars["--border-strong"]};
      --shadow: 0 4px 16px rgba(0, 0, 0, 0.28);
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
    --pass-bg: {dark_vars["--pass-bg"]};
    --pass-fg: {dark_vars["--pass-fg"]};
    --pass-bd: {dark_vars["--pass-fg"]};
    --warn-bg: {dark_vars["--warn-bg"]};
    --warn-fg: {dark_vars["--warn-fg"]};
    --warn-bd: {dark_vars["--warn-fg"]};
    --fail-bg: {dark_vars["--fail-bg"]};
    --fail-fg: {dark_vars["--fail-fg"]};
    --fail-bd: {dark_vars["--fail-fg"]};
    --skip-bg: {dark_vars["--surface-alt"]};
    --skip-fg: {dark_vars["--fg-sec"]};
    --skip-bd: {dark_vars["--border-strong"]};
    --shadow: 0 4px 16px rgba(0, 0, 0, 0.28);
  }}
  * {{
    box-sizing: border-box;
  }}
  body {{
    margin: 0;
    padding: 0;
    background: var(--bg);
    color: var(--fg);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
    overflow-x: clip;
  }}
  .nowrap {{
    white-space: nowrap;
  }}
  code {{
    overflow-wrap: anywhere;
    word-break: break-all;
  }}
  .page {{
    max-width: 1080px;
    margin: 0 auto;
    padding: 24px 16px 48px;
  }}
  .hero {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 24px 20px;
    box-shadow: var(--shadow);
  }}
  .hero-top {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 16px;
  }}
  .eyebrow {{
    font-size: 0.875rem;
    font-weight: 600;
    color: var(--muted);
    letter-spacing: 0.04em;
    margin: 0;
  }}
  .theme-btn {{
    appearance: none;
    background: var(--bg);
    color: var(--fg);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 14px;
    min-height: 36px;
    min-width: 88px;
    font-size: 0.875rem;
    font-weight: 600;
    cursor: pointer;
  }}
  .theme-btn:focus-visible {{
    outline: 3px solid var(--accent);
    outline-offset: 2px;
  }}
  .stamp {{
    display: inline-block;
    max-width: 100%;
    padding: 10px 18px;
    border-radius: 10px;
    border: 2px solid currentColor;
    font-size: 1.05rem;
    font-weight: 700;
    letter-spacing: 0.03em;
    margin-bottom: 14px;
    overflow-wrap: anywhere;
  }}
  .status-pass {{
    background: var(--pass-bg);
    color: var(--pass-fg);
    border-color: var(--pass-bd);
  }}
  .status-warn {{
    background: var(--warn-bg);
    color: var(--warn-fg);
    border-color: var(--warn-bd);
  }}
  .status-fail {{
    background: var(--fail-bg);
    color: var(--fail-fg);
    border-color: var(--fail-bd);
  }}
  h1 {{
    font-size: 1.75rem;
    line-height: 1.25;
    margin: 0 0 12px;
    letter-spacing: -0.01em;
  }}
  .meta-grid {{
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
    margin-top: 16px;
    padding-top: 16px;
    border-top: 1px solid var(--border);
  }}
  @media (max-width: 640px) {{
    .meta-grid {{
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }}
  }}
  .meta-item {{
    min-width: 0;
  }}
  .meta-label {{
    display: block;
    font-size: 0.8rem;
    color: var(--muted);
    margin-bottom: 2px;
  }}
  .meta-value {{
    font-size: 0.95rem;
    font-weight: 600;
    overflow-wrap: anywhere;
    word-break: break-all;
  }}
  .section-block {{
    margin-top: 28px;
  }}
  h2 {{
    font-size: 1.25rem;
    margin: 0 0 14px;
    line-height: 1.3;
  }}
  .dim-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
    gap: 14px;
  }}
  .dim-card {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 16px;
    box-shadow: var(--shadow);
  }}
  .dim-card-head {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 8px;
  }}
  .dim-title {{
    font-size: 1rem;
    margin: 0;
    line-height: 1.35;
  }}
  .dim-desc {{
    margin: 0;
    font-size: 0.9rem;
    color: var(--muted);
  }}
  .dim-links {{
    margin: 10px 0 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 0.85rem;
  }}
  .dim-links a {{
    color: var(--fg);
    text-decoration: underline;
    text-decoration-color: var(--accent);
    text-underline-offset: 2px;
    overflow-wrap: anywhere;
  }}
  .dim-links a:focus-visible {{
    outline: 3px solid var(--accent);
    outline-offset: 2px;
  }}
  .badge {{
    display: inline-block;
    padding: 3px 9px;
    border-radius: 999px;
    font-size: 0.78rem;
    font-weight: 700;
    border: 1px solid transparent;
    white-space: nowrap;
  }}
  .badge-pass {{
    background: var(--pass-bg);
    color: var(--pass-fg);
    border-color: var(--pass-bd);
  }}
  .badge-warn {{
    background: var(--warn-bg);
    color: var(--warn-fg);
    border-color: var(--warn-bd);
  }}
  .badge-fail {{
    background: var(--fail-bg);
    color: var(--fail-fg);
    border-color: var(--fail-bd);
  }}
  .badge-skip {{
    background: var(--skip-bg);
    color: var(--skip-fg);
    border-color: var(--skip-bd);
  }}
  .issue-list {{
    margin: 0;
    padding: 0;
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .issue-list li {{
    padding: 10px 14px;
    border-radius: 8px;
    border: 1px solid var(--border);
    font-size: 0.9rem;
    word-break: break-word;
  }}
  .issue-block {{
    background: var(--fail-bg);
    color: var(--fail-fg);
    border-color: var(--fail-bd);
  }}
  .issue-warn {{
    background: var(--warn-bg);
    color: var(--warn-fg);
    border-color: var(--warn-bd);
  }}
  .table-wrap {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    box-shadow: var(--shadow);
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
  }}
  th, td {{
    padding: 12px 14px;
    text-align: left;
    border-bottom: 1px solid var(--border);
    vertical-align: top;
    font-size: 0.88rem;
  }}
  thead th {{
    background: var(--bg);
    font-weight: 700;
    color: var(--fg);
  }}
  .col-path {{
    width: 34%;
    word-break: break-word;
  }}
  .col-size {{
    width: 14%;
    white-space: nowrap;
  }}
  .col-hash {{
    width: 52%;
    word-break: break-all;
  }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.83rem;
  }}
  tbody tr:last-child td {{
    border-bottom: none;
  }}
  .empty-row {{
    color: var(--muted);
    text-align: center;
  }}
  .signoff-footer {{
    margin-top: 28px;
    font-size: 0.85rem;
    color: var(--muted);
  }}
  @media (max-width: 640px) {{
    .page {{
      padding: 16px 12px 36px;
    }}
    .hero {{
      padding: 18px 14px;
    }}
    h1 {{
      font-size: 1.45rem;
    }}
    table, thead, tbody, tr, td {{
      display: block;
      width: 100%;
    }}
    thead {{
      display: none;
    }}
    tbody tr {{
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
    }}
    tbody tr:last-child {{
      border-bottom: none;
    }}
    td {{
      border-bottom: none;
      padding: 4px 0;
      width: 100%;
    }}
    .col-path, .col-size, .col-hash {{
      width: 100%;
      white-space: normal;
      word-break: break-all;
    }}
    td::before {{
      content: attr(data-label);
      display: block;
      font-size: 0.78rem;
      font-weight: 700;
      color: var(--muted);
      margin-bottom: 2px;
    }}
  }}
</style>
</head>
<body>
<main class="page">
  <header class="hero">
    <div class="hero-top">
      <p class="eyebrow">YF-DESIGN 企业级交付签发证明</p>
      <button type="button" class="theme-btn" id="themeToggle" aria-label="切换浅色或深色主题">切换主题</button>
    </div>
    <div class="stamp {stamp_cls}">{html_lib.escape(stamp_label)}</div>
    <h1>交付签发核验报告</h1>
    <div class="meta-grid">
      <div class="meta-item">
        <span class="meta-label">UTC 签发时间</span>
        <span class="meta-value">{issued_at}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">签发版本</span>
        <span class="meta-value">{version}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">通过维度</span>
        <span class="meta-value">{dims_display}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">综合评分</span>
        <span class="meta-value">{score} / 100</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">品牌色板</span>
        <span class="meta-value">{pal_esc}</span>
      </div>
      <div class="meta-item">
        <span class="meta-label">产物存证数</span>
        <span class="meta-value">{len(manifest)}</span>
      </div>
    </div>
  </header>

  <section class="section-block" aria-labelledby="dims-heading">
    <h2 id="dims-heading">{dims_matrix_heading}</h2>
    <div class="dim-grid">
      {cards_html}
    </div>
  </section>

  {issues_section}

  <section class="section-block" aria-labelledby="manifest-heading">
    <h2 id="manifest-heading">交付产物 SHA-256 存证清单</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th class="col-path">产物路径</th>
            <th class="col-size">文件大小</th>
            <th class="col-hash">SHA-256 存证摘要</th>
          </tr>
        </thead>
        <tbody>
          {rows_html}
        </tbody>
      </table>
    </div>
  </section>

  <footer class="signoff-footer">
    目标目录：<code>{target_dir}</code> · 本报告完全离线渲染，零外部 CDN 依赖。
  </footer>
</main>
<script>
(function () {{
  var root = document.documentElement;
  var btn = document.getElementById("themeToggle");
  if (!btn) return;
  btn.addEventListener("click", function () {{
    var cur = root.getAttribute("data-theme");
    if (cur === "dark") {{
      root.setAttribute("data-theme", "light");
    }} else if (cur === "light") {{
      root.setAttribute("data-theme", "dark");
    }} else {{
      var prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
      root.setAttribute("data-theme", prefersDark ? "light" : "dark");
    }}
  }});
}})();
</script>
</body>
</html>
"""


def preflight_bundle(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    expected_accent: str | None = None,
    min_image_dim: int = 120,
    write_report: bool = True,
    baseline_dir: Path | str | None = None,
    render_ui: bool = False,
    focus_audit: bool = False,
    brand_compliance: bool = True,
    audit_pdf_pub: bool = False,
    pdf_min_dpi: float = 150.0,
    pdf_margin_mm: float = 8.0,
    signoff_out_dir: str | Path | None = None,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """企业级交付前门禁：Brand DNA、占位符泄漏、UI 静态+APCA Lc、PDF 完整性与位图分辨率，并可选接入真渲染、品牌合规、视觉回归、7 维 PDF 出版预检（--audit-pdf-pub）与 OASIS SARIF 2.1.0 导出（--sarif）。"""
    import os
    from PIL import Image
    import _common
    import palette as palette_mod
    import _diagnostics
    import ui_audit

    root = Path(out_dir).resolve()
    blocking_errors: list[str] = []
    unified_findings: list[dict[str, Any]] = []
    warnings: list[str] = []

    # 1. Brand DNA & Tailwind 泄漏门禁
    brand_dna = audit_bundle_brand_dna(
        root,
        palette_name=palette_name,
        expected_accent=expected_accent,
    )
    for leak in brand_dna.get("tailwind_leaks") or []:
        blocking_errors.append(
            f"[brand_dna] {leak['file']}: 检测到禁止 Tailwind 默认色值 {', '.join(leak['hexes'])}"
        )
        unified_findings.append(
            _diagnostics.normalize_finding(
                {
                    "code": "BRAND_TAILWIND_LEAK",
                    "severity": "error",
                    "file": leak.get("file", ""),
                    "title": "检测到禁止 Tailwind 默认色值",
                    "detail": ", ".join(leak["hexes"]),
                    "fix": "替换为项目 OKLCH 语义令牌或品牌色板变量。",
                },
                source="brand_dna",
            )
        # closed by existing )
        )
    for issue in brand_dna.get("issues") or []:
        if str(issue).startswith("[WARN]"):
            warnings.append(f"[brand_dna] {issue}")

    # 2. 占位符与草稿文本泄漏门禁
    placeholder_scanned = 0
    placeholder_hits: list[dict[str, Any]] = []
    html_targets: list[Path] = []
    pdf_targets: list[Path] = []
    image_targets: list[Path] = []

    if root.is_dir():
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _PREFLIGHT_SKIP_DIRS and not d.lower().endswith("_ui_audit")
            )
            cur = Path(dirpath)
            for fname in sorted(filenames):
                low = fname.lower()
                ext = Path(fname).suffix.lower()
                fpath = cur / fname
                rel = fpath.relative_to(root).as_posix()

                if low in _SIGNOFF_FILENAMES or low.startswith("delivery_signoff.") or low.startswith("_tmp"):
                    continue

                if ext == ".pdf":
                    pdf_targets.append(fpath)
                    continue

                if ext in (".png", ".jpg", ".jpeg", ".webp"):
                    if not (low.startswith("favicon") or low.startswith("icon-") or low.startswith("apple-touch")):
                        image_targets.append(fpath)
                    continue

                if low == "review.html" or low.startswith("before"):
                    continue

                if ext == ".html":
                    html_targets.append(fpath)

                if ext in (".html", ".css", ".svg", ".md", ".tex"):
                    placeholder_scanned += 1
                    try:
                        raw_text = fpath.read_text(encoding="utf-8", errors="ignore")
                    except Exception:
                        continue
                    cleaned = _HTML_COMMENT_RE.sub(" ", raw_text)
                    cleaned = _CSS_COMMENT_RE.sub(" ", cleaned)
                    matched: list[str] = []
                    for m in _PLACEHOLDER_DOMAIN_RE.finditer(cleaned):
                        tok = m.group(0)
                        if tok not in matched:
                            matched.append(tok)
                    for m in _PLACEHOLDER_MARKER_RE.finditer(cleaned):
                        tok = m.group(0)
                        if tok not in matched:
                            matched.append(tok)
                    if matched:
                        placeholder_hits.append({"file": rel, "matches": matched})
                        blocking_errors.append(
                            f"[placeholder_leaks] {rel}: 检测到占位符/草稿文本泄漏 {', '.join(matched)}"
                        )
                        unified_findings.append(
                            _diagnostics.normalize_finding(
                                {
                                    "code": "PLACEHOLDER_LEAK",
                                    "severity": "error",
                                    "file": rel,
                                    "title": "检测到占位符/草稿文本泄漏",
                                    "detail": ", ".join(matched),
                                    "fix": "替换为真实交付文案或正式域名，清除 TODO/FIXME/占位标记。",
                                },
                                source="placeholder_leaks",
                            )
                        # closed by existing )
                        )

    placeholder_check: dict[str, Any] = {
        "ok": len(placeholder_hits) == 0,
        "scanned_files": placeholder_scanned,
        "leak_count": len(placeholder_hits),
        "leaks": placeholder_hits,
    }

    # 3. Web UI 静态门禁与 APCA Lc 核验
    if html_targets:
        ui_res = ui_audit.audit_paths(html_targets)
    else:
        ui_res = {"files_scanned": 0, "error_count": 0, "warning_count": 0, "ok": True, "findings": []}

    for finding in ui_res.get("findings") or []:
        norm_f = _diagnostics.normalize_finding(
            finding,
            source="ui_apca",
            default_file=str(finding.get("file") or ""),
        )
        unified_findings.append(norm_f)
        sev = norm_f["severity"]
        rel_f = str(norm_f.get("file") or "").strip()
        f_code = str(norm_f.get("code") or "").strip()
        f_msg = str(norm_f.get("message") or "").strip()
        f_desc = f"[{f_code}] {f_msg}" if f_code and f_code != "YF000" else f_msg
        loc_prefix = f" {rel_f}:" if rel_f else ""
        if sev == "error":
            blocking_errors.append(f"[ui_apca]{loc_prefix} {f_desc}")
        elif sev == "warning":
            warnings.append(f"[ui_apca]{loc_prefix} {f_desc}")

    theme = palette_mod.resolve_theme(palette_name=palette_name) or palette_mod.build_poster_palette()
    acc_hex = expected_accent or str(theme.get("accent") or "#B84A27")
    sem_tokens = palette_mod.build_semantic_tokens(acc_hex)
    light_vars = palette_mod.build_mode_vars(sem_tokens["light"], is_dark=False)
    dark_vars = palette_mod.build_mode_vars(sem_tokens["dark"], is_dark=True)
    apca_light = palette_mod.check_apca_contrast(light_vars["--fg"], light_vars["--bg"], min_lc=60.0)
    apca_dark = palette_mod.check_apca_contrast(dark_vars["--fg"], dark_vars["--bg"], min_lc=60.0)
    if not apca_light["ok"]:
        blocking_errors.append(f"[ui_apca] 浅色主题正文 APCA |Lc|={apca_light['abs_lc']} 未达 60 阈值")
        unified_findings.append(
            _diagnostics.normalize_finding(
                {
                    "code": "APCA_CONTRAST_LIGHT",
                    "severity": "error",
                    "title": f"浅色主题正文 APCA |Lc|={apca_light['abs_lc']} 未达 60 阈值",
                    "fix": "提升浅色模式正文与背景亮度对比，确保 |Lc| >= 60。",
                },
                source="ui_apca",
            )
        )
    if not apca_dark["ok"]:
        blocking_errors.append(f"[ui_apca] 深色主题正文 APCA |Lc|={apca_dark['abs_lc']} 未达 60 阈值")
        unified_findings.append(
            _diagnostics.normalize_finding(
                {
                    "code": "APCA_CONTRAST_DARK",
                    "severity": "error",
                    "title": f"深色主题正文 APCA |Lc|={apca_dark['abs_lc']} 未达 60 阈值",
                    "fix": "提升深色模式正文与背景亮度对比，确保 |Lc| >= 60。",
                },
                source="ui_apca",
            )
        )

    ui_apca_check: dict[str, Any] = {
        "ok": bool(ui_res.get("ok")) and bool(apca_light["ok"]) and bool(apca_dark["ok"]),
        "html_scanned": len(html_targets),
        "ui_error_count": int(ui_res.get("error_count", 0)),
        "ui_warning_count": int(ui_res.get("warning_count", 0)),
        "apca_light": apca_light,
        "apca_dark": apca_dark,
    }

    # 4. PDF 完整性门禁
    pymupdf_mod = _common.import_pymupdf()
    pdf_errors: list[dict[str, Any]] = []
    pdf_valid = 0
    for pdf_path in pdf_targets:
        rel = pdf_path.relative_to(root).as_posix()
        try:
            with pymupdf_mod.open(str(pdf_path)) as doc:
                if doc.page_count < 1:
                    raise ValueError("PDF 页数为 0")
                rect = doc[0].rect
                if rect.width <= 0 or rect.height <= 0:
                    raise ValueError(f"首页物理尺寸非法 ({rect.width}x{rect.height})")
                pdf_valid += 1
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            pdf_errors.append({"file": rel, "error": err_msg})
            blocking_errors.append(f"[pdf_integrity] {rel}: PDF 损坏或不可读取（{err_msg}）")
            unified_findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "PDF_INTEGRITY_ERROR",
                        "severity": "error",
                        "file": rel,
                        "title": "PDF 损坏或不可读取",
                        "detail": err_msg,
                        "fix": "重新导出有效 PDF 并确保页数 >= 1 且物理尺寸大于 0。",
                    },
                    source="pdf_integrity",
                )
            )

    pdf_check: dict[str, Any] = {
        "ok": len(pdf_errors) == 0,
        "scanned_pdfs": len(pdf_targets),
        "valid_pdfs": pdf_valid,
        "errors": pdf_errors,
    }

    # 5. 位图交付分辨率门禁
    img_errors: list[dict[str, Any]] = []
    img_low_res: list[dict[str, Any]] = []
    img_valid = 0
    for img_path in image_targets:
        rel = img_path.relative_to(root).as_posix()
        try:
            with Image.open(img_path) as im:
                im.load()
                w, h = im.size
                if w <= 0 or h <= 0:
                    raise ValueError(f"图像尺寸非法 ({w}x{h})")
                img_valid += 1
                if min(w, h) < min_image_dim:
                    img_low_res.append({"file": rel, "size": [w, h], "min_dim": min(w, h)})
                    warnings.append(
                        f"[image_resolution] {rel}: 位图短边 {min(w, h)}px 低于建议阈值 {min_image_dim}px"
                    )
                    unified_findings.append(
                        _diagnostics.normalize_finding(
                            {
                                "code": "IMAGE_LOW_RESOLUTION",
                                "severity": "warning",
                                "file": rel,
                                "title": f"位图短边低于建议阈值 {min_image_dim}px",
                                "detail": f"实际尺寸 {w}x{h}px（短边 {min(w, h)}px）",
                                "fix": f"替换为短边 >= {min_image_dim}px 的高清位图素材。",
                            },
                            source="image_resolution",
                        )
                    # closed by existing )
                    )
        except Exception as exc:
            err_msg = f"{type(exc).__name__}: {exc}"
            img_errors.append({"file": rel, "error": err_msg})
            blocking_errors.append(f"[image_resolution] {rel}: 位图损坏或无法解码（{err_msg}）")
            unified_findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "IMAGE_CORRUPT",
                        "severity": "error",
                        "file": rel,
                        "title": "位图损坏或无法解码",
                        "detail": err_msg,
                        "fix": "重新导出合法 PNG/JPEG/WebP 图像文件。",
                    },
                    source="image_resolution",
                )
            )

    image_check: dict[str, Any] = {
        "ok": len(img_errors) == 0,
        "scanned_images": len(image_targets),
        "valid_images": img_valid,
        "min_image_dim": int(min_image_dim),
        "errors": img_errors,
        "low_resolution": img_low_res,
    }

    checks: dict[str, Any] = {
        "brand_dna": brand_dna,
        "placeholder_leaks": placeholder_check,
        "ui_apca": ui_apca_check,
        "pdf_integrity": pdf_check,
        "image_resolution": image_check,
    }

    # 3b. 可选：目录级隔离真渲染 UI 门禁（跳过 delivery_signoff.html 自身）
    ui_render_check: dict[str, Any] | None = None
    render_incomplete = False
    incomplete_blocking_msgs: set[str] = set()
    if render_ui or focus_audit:
        _NON_RESPONSIVE_PRINT_HTML = {"poster-source.html", "poster_source.html"}
        render_targets = [
            p for p in html_targets
            if p.name.lower() != "delivery_signoff.html"
            and p.name.lower() not in _NON_RESPONSIVE_PRINT_HTML
        ]
        render_pages: list[dict[str, Any]] = []
        render_screenshots: list[str] = []
        render_error_count = 0
        render_warning_count = 0
        render_base = root / "audits" / "ui_render"
        if not render_targets:
            render_incomplete = True
            inc_msg = "[ui_render] 启用了真渲染门禁，但交付目录中无可供渲染的 HTML 页面"
            unified_findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "UI_RENDER_INCOMPLETE",
                        "severity": "error",
                        "title": "启用了真渲染门禁，但交付目录中无可供渲染的 HTML 页面",
                    },
                    source="ui_render",
                )
            )
            blocking_errors.append(inc_msg)
            incomplete_blocking_msgs.add(inc_msg)
        else:
            multi_page = len(render_targets) > 1
            for hp in render_targets:
                rel_hp = hp.relative_to(root).as_posix()
                page_out = ui_audit._resolve_render_out_dir(hp, render_base, [root], multi_page=multi_page)
                try:
                    rr = ui_audit.audit_rendered_html(
                        hp,
                        out_dir=page_out,
                        check_dark=True,
                        check_focus=bool(focus_audit),
                    )
                    p_err = int(rr.get("error_count", 0))
                    p_warn = int(rr.get("warning_count", 0))
                    p_shots = [str(s) for s in (rr.get("screenshots") or [])]
                    render_error_count += p_err
                    render_warning_count += p_warn
                    render_screenshots.extend(p_shots)
                    render_pages.append({
                        "file": rel_hp,
                        "ok": bool(rr.get("ok")),
                        "error_count": p_err,
                        "warning_count": p_warn,
                        "out_dir": str(rr.get("out_dir") or page_out),
                        "screenshots": p_shots,
                    })
                    for rf in rr.get("findings") or []:
                        unified_findings.append(_diagnostics.normalize_finding(rf, source="ui_render", default_file=rel_hp))
                        r_sev = rf.get("severity")
                        r_code = str(rf.get("code") or "").strip()
                        r_body = str(rf.get("evidence") or rf.get("message") or "").strip()
                        r_desc = f"[{r_code}] {r_body}" if r_code else r_body
                        if r_sev == "error":
                            blocking_errors.append(f"[ui_render] {rel_hp}: {r_desc}")
                        elif r_sev == "warn":
                            warnings.append(f"[ui_render] {rel_hp}: {r_desc}")
                except Exception as exc:
                    err_msg = f"{type(exc).__name__}: {exc}"
                    render_incomplete = True
                    render_pages.append({
                        "file": rel_hp,
                        "ok": False,
                        "error_count": 1,
                        "warning_count": 0,
                        "error": err_msg,
                        "screenshots": [],
                    })
                    inc_msg = f"[ui_render] {rel_hp}: 真渲染执行失败（{err_msg}）"
                    unified_findings.append(
                        _diagnostics.normalize_finding(
                            {
                                "code": "UI_RENDER_EXEC_ERROR",
                                "severity": "error",
                                "file": rel_hp,
                                "title": "真渲染执行失败",
                                "detail": err_msg,
                            },
                            source="ui_render",
                        )
                    )
                    blocking_errors.append(inc_msg)
                    incomplete_blocking_msgs.add(inc_msg)

        ui_render_check = {
            "enabled": True,
            "focus_audit": bool(focus_audit),
            "ok": (not render_incomplete) and (render_error_count == 0) and (len(render_targets) > 0),
            "incomplete": render_incomplete,
            "rendered_pages": len([p for p in render_pages if "error" not in p]),
            "error_count": render_error_count,
            "warning_count": render_warning_count,
            "screenshots": render_screenshots,
            "pages": render_pages,
        }
        checks["ui_render"] = ui_render_check

    # 5b. 可选：多媒介品牌合规巡检（必须在生成 delivery_signoff.html 前执行，避免自扫干扰）
    brand_comp_incomplete = False
    if brand_compliance:
        has_brand_checkable_files = any(
            (p.is_file() and p.suffix.lower() in _BRAND_COMPLIANCE_EXTS
             and p.name.lower() not in _SIGNOFF_FILENAMES
             and not p.name.lower().startswith("delivery_signoff.")
             and not p.name.lower().startswith("_tmp")
             and not any(part in _PREFLIGHT_SKIP_DIRS or part.lower().endswith("_ui_audit") or part.startswith("_tmp")
                         for part in p.relative_to(root).parts[:-1]))
            for p in root.rglob("*")
        ) if root.is_dir() else False
        if root.is_dir() and has_brand_checkable_files:
            import brand_guide

            bc_res = brand_guide.audit_brand_compliance(
                root,
                palette_name=palette_name,
                out_dir=None,
            )
            bc_summary: dict[str, Any] = {
                "enabled": True,
                "skipped": False,
                "deliverable": bool(bc_res.get("deliverable", False)),
                "incomplete": bool(bc_res.get("incomplete", False)),
                "succeeded_files": int(bc_res.get("succeeded_files", 0)),
                "failed_files": int(bc_res.get("failed_files", 0)),
                "p0_count": int(bc_res.get("p0_count", 0)),
                "score": int(bc_res.get("score", 0)),
                "grade": str(bc_res.get("grade") or "N/A"),
                "verdict": str(bc_res.get("verdict") or ""),
            }
            checks["brand_compliance"] = bc_summary
            if bc_summary["p0_count"] > 0:
                blocking_errors.append(
                    f"[brand_compliance] 多媒介品牌合规巡检存在 P0 阻断 {bc_summary['p0_count']} 项"
                    f"（评分 {bc_summary['score']} / {bc_summary['grade']}）"
                )
                unified_findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "BRAND_COMPLIANCE_P0",
                            "severity": "error",
                            "title": f"多媒介品牌合规巡检存在 P0 阻断 {bc_summary['p0_count']} 项（评分 {bc_summary['score']} / {bc_summary['grade']}）",
                            "fix": "运行 brand_guide.py compliance 排查并修复全部 P0 违规项。",
                        },
                        source="brand_compliance",
                    )
                )
            if bc_summary["incomplete"]:
                brand_comp_incomplete = True
                bc_inc_msg = (
                    f"[brand_compliance] 多媒介品牌合规巡检不完整"
                    f"（成功 {bc_summary['succeeded_files']}，失败 {bc_summary['failed_files']}）"
                )
                blocking_errors.append(bc_inc_msg)
                incomplete_blocking_msgs.add(bc_inc_msg)
                unified_findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "BRAND_COMPLIANCE_INCOMPLETE",
                            "severity": "error",
                            "title": "多媒介品牌合规巡检不完整",
                            "detail": f"成功 {bc_summary['succeeded_files']}，失败 {bc_summary['failed_files']}",
                        },
                        source="brand_compliance",
                    )
                )
        else:
            checks["brand_compliance"] = {
                "enabled": True,
                "skipped": True,
                "deliverable": False,
                "incomplete": False,
                "succeeded_files": 0,
                "failed_files": 0,
                "p0_count": 0,
                "score": 0,
                "grade": "N/A",
                "reason": "交付目录中无可检多媒介文件",
            }
            warnings.append("[brand_compliance] 交付目录中无可检多媒介文件，已跳过合规巡检")

    # 6. 可选：目录级黄金基线视觉回归门禁（仅当显式传入 baseline_dir 时启用，不改变原 5 维门禁结构）
    if baseline_dir is not None:
        import visual_diff

        vr_out_dir = root / "audits" / "visual_regression"
        vr_res = visual_diff.compare_directories(
            Path(baseline_dir),
            root,
            vr_out_dir,
            palette_name=palette_name,
        )
        checks["visual_regression"] = vr_res
        vr_sum = vr_res.get("summary") or {}
        vr_items = vr_res.get("items") or []
        no_eff_items = [str(it.get("rel_path") or "") for it in vr_items if it.get("no_effective_region")]
        vr_res["no_effective_region_count"] = len(no_eff_items)
        vr_failed = int(vr_sum.get("failed", 0))
        if no_eff_items:
            blocking_errors.append(
                f"[visual_regression] 检测到全遮罩无效比较区（no_effective_region）：{', '.join(no_eff_items)}"
            )
            for ne_file in no_eff_items:
                unified_findings.append(
                    _diagnostics.normalize_finding(
                        {
                            "code": "VISUAL_DIFF_NO_EFFECTIVE_REGION",
                            "severity": "error",
                            "file": ne_file,
                            "title": "检测到全遮罩无效比较区（no_effective_region）",
                            "fix": "缩减忽略遮罩范围，确保存在有效像素比对区域。",
                        },
                        source="visual_regression",
                    )
                # closed by existing )
            )
        vr_missing = int(vr_sum.get("missing", 0))
        if vr_failed > 0 or vr_missing > 0:
            blocking_errors.append(
                f"[visual_regression] 目录级视觉回归门禁未通过：FAIL={vr_failed}，MISSING={vr_missing}（报告：{vr_res.get('report_html', '')}）"
            )
            unified_findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "VISUAL_REGRESSION_FAILED",
                        "severity": "error",
                        "file": str(vr_res.get("report_html") or ""),
                        "title": f"目录级视觉回归门禁未通过：FAIL={vr_failed}，MISSING={vr_missing}",
                        "fix": "审阅视觉回归热力图报告，修复非预期差异或经评审后更新黄金基线。",
                    },
                    source="visual_regression",
                )
            # closed by existing )
            )

    # 7. 可选：7 维 PDF 出版质量预检（默认关闭，保持既有 5 维门禁与旧测试零变化）
    pdf_pub_incomplete = False
    if audit_pdf_pub:
        import pdf_builder

        pdf_pub_reports: list[dict[str, Any]] = []
        pdf_pub_error_count = 0
        pdf_pub_warning_count = 0
        pdf_pub_min_score: int | None = None
        pdf_pub_min_grade = "N/A"
        used_slugs: set[str] = set()

        if not pdf_targets:
            pdf_pub_incomplete = True
            inc_msg = "[pdf_pub_audit] 启用了 7 维 PDF 出版预检，但交付目录中无可供检验的 PDF 文件"
            unified_findings.append(
                _diagnostics.normalize_finding(
                    {
                        "code": "PDF_PUB_AUDIT_INCOMPLETE",
                        "severity": "error",
                        "title": "启用了 7 维 PDF 出版预检，但交付目录中无可供检验的 PDF 文件",
                    },
                    source="pdf_pub_audit",
                )
            )
            blocking_errors.append(inc_msg)
            incomplete_blocking_msgs.add(inc_msg)
        else:
            audit_pdf_dir = root / "audits" / "pdf_pub"
            for pdf_path in pdf_targets:
                rel = pdf_path.relative_to(root).as_posix()
                base_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", rel).strip("._-") or "document"
                if base_slug.lower().endswith(".pdf"):
                    base_slug = base_slug[:-4].strip("._-") or "document"
                slug = base_slug
                idx_suf = 2
                while slug in used_slugs:
                    slug = f"{base_slug}_{idx_suf}"
                    idx_suf += 1
                used_slugs.add(slug)
                report_html_path = audit_pdf_dir / f"{slug}_audit.html"
                try:
                    pr = pdf_builder.audit_publication_pdf(
                        pdf_path,
                        min_dpi=pdf_min_dpi,
                        margin_mm=pdf_margin_mm,
                        report_html=report_html_path,
                    )
                    p_incomplete = bool(pr.get("incomplete", False))
                    p_score = int(pr.get("score", 0))
                    p_grade = str(pr.get("grade") or "N/A")
                    p_err = int(pr.get("error_count", 0))
                    p_warn = int(pr.get("warning_count", 0))
                    pdf_pub_error_count += p_err
                    pdf_pub_warning_count += p_warn
                    if pdf_pub_min_score is None or p_score < pdf_pub_min_score:
                        pdf_pub_min_score = p_score
                        pdf_pub_min_grade = p_grade
                    signoff_base = Path(signoff_out_dir).resolve() if signoff_out_dir is not None else root
                    if report_html_path.is_file():
                        try:
                            report_rel = Path(os.path.relpath(report_html_path, signoff_base)).as_posix()
                        except ValueError:
                            report_rel = report_html_path.relative_to(root).as_posix()
                    else:
                        report_rel = None
                    pdf_pub_reports.append({
                        "file": rel,
                        "ok": bool(pr.get("ok")),
                        "incomplete": p_incomplete,
                        "score": p_score,
                        "grade": p_grade,
                        "error_count": p_err,
                        "warning_count": p_warn,
                        "report_html": report_rel,
                    })
                    if p_incomplete:
                        pdf_pub_incomplete = True
                        inc_msg = f"[pdf_pub_audit] {rel}: 7 维 PDF 出版预检不完整"
                        unified_findings.append(
                            _diagnostics.normalize_finding(
                                {
                                    "code": "PDF_PUB_AUDIT_INCOMPLETE",
                                    "severity": "error",
                                    "file": rel,
                                    "title": "7 维 PDF 出版预检不完整",
                                },
                                source="pdf_pub_audit",
                            )
                        )
                        blocking_errors.append(inc_msg)
                        incomplete_blocking_msgs.add(inc_msg)
                    for pf in pr.get("findings") or []:
                        norm_pf = _diagnostics.normalize_finding(pf, source="pdf_pub_audit", default_file=rel)
                        unified_findings.append(norm_pf)
                        f_sev = norm_pf["severity"]
                        f_code = str(norm_pf["code"]).strip()
                        f_msg = str(norm_pf["message"]).strip()
                        f_desc = f"[{f_code}] {f_msg}".strip() if f_code else f_msg
                        if f_sev == "error":
                            blocking_errors.append(f"[pdf_pub_audit] {rel}: {f_desc}")
                        elif f_sev == "warning":
                            warnings.append(f"[pdf_pub_audit] {rel}: {f_desc}")
                except Exception as exc:
                    err_msg = f"{type(exc).__name__}: {exc}"
                    pdf_pub_incomplete = True
                    pdf_pub_error_count += 1
                    if pdf_pub_min_score is None or 0 < pdf_pub_min_score:
                        pdf_pub_min_score = 0
                        pdf_pub_min_grade = "D"
                    pdf_pub_reports.append({
                        "file": rel,
                        "ok": False,
                        "incomplete": True,
                        "score": 0,
                        "grade": "D",
                        "error_count": 1,
                        "warning_count": 0,
                        "report_html": None,
                        "error": err_msg,
                    })
                    inc_msg = f"[pdf_pub_audit] {rel}: 7 维 PDF 出版预检执行失败（{err_msg}）"
                    unified_findings.append(
                        _diagnostics.normalize_finding(
                            {
                                "code": "PDF_PUB_AUDIT_EXEC_ERROR",
                                "severity": "error",
                                "file": rel,
                                "title": "7 维 PDF 出版预检执行失败",
                                "detail": err_msg,
                            },
                            source="pdf_pub_audit",
                        )
                    )
                    blocking_errors.append(inc_msg)
                    incomplete_blocking_msgs.add(inc_msg)

        checks["pdf_pub_audit"] = {
            "enabled": True,
            "ok": (not pdf_pub_incomplete) and (pdf_pub_error_count == 0) and (len(pdf_pub_reports) > 0),
            "incomplete": pdf_pub_incomplete,
            "audited_pdfs": len(pdf_pub_reports),
            "error_count": pdf_pub_error_count,
            "warning_count": pdf_pub_warning_count,
            "min_dpi": float(pdf_min_dpi),
            "margin_mm": float(pdf_margin_mm),
            "min_score": 0 if pdf_pub_min_score is None else pdf_pub_min_score,
            "min_grade": pdf_pub_min_grade,
            "reports": pdf_pub_reports,
        }

    ok = len(blocking_errors) == 0
    score = max(0, min(100, 100 - len(blocking_errors) * 20 - len(warnings) * 5))
    non_incomplete_errors = [e for e in blocking_errors if e not in incomplete_blocking_msgs]
    if non_incomplete_errors:
        signoff_status = "REJECTED"
    elif brand_comp_incomplete or render_incomplete or pdf_pub_incomplete:
        signoff_status = "INCOMPLETE"
    else:
        signoff_status = "APPROVED"

    sarif_path: str | None = None
    if sarif_out is not None:
        sp = _diagnostics.write_sarif_log(
            sarif_out,
            unified_findings,
            tool_name="yf-design-preflight",
            tool_version=_SIGNOFF_VERSION,
        )
        sarif_path = str(sp)
    report_path: str | None = None
    result: dict[str, Any] = {
        "ok": ok,
        "score": score,
        "palette": palette_name,
        "out_dir": str(root),
        "blocking_errors": blocking_errors,
        "warnings": warnings,
        "checks": checks,
        "report_path": None,
        "signoff_status": signoff_status,
        "signoff_json": None,
        "signoff_html": None,
        "artifact_manifest_count": 0,
        "diagnostics_count": len(unified_findings),
        "sarif_path": sarif_path,
    }
    if write_report:
        artifact_manifest = _compute_artifact_manifest(root)
        issued_at_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        dim_passed_flags = [
            bool(brand_dna.get("ok")),
            bool(placeholder_check.get("ok")),
            bool(ui_apca_check.get("ok")) and (ui_render_check is None or bool(ui_render_check.get("ok"))),
            bool(
                checks.get("brand_compliance", {}).get("skipped")
                or (
                    not checks.get("brand_compliance", {}).get("incomplete")
                    and int(checks.get("brand_compliance", {}).get("p0_count", 0)) == 0
                )
            ) if brand_compliance else True,
            bool(pdf_check.get("ok")) and bool(image_check.get("ok")),
            (
                baseline_dir is None
                or (
                    int((checks.get("visual_regression") or {}).get("no_effective_region_count", 0)) == 0
                    and int(((checks.get("visual_regression") or {}).get("summary") or {}).get("failed", 0)) == 0
                    and int(((checks.get("visual_regression") or {}).get("summary") or {}).get("missing", 0)) == 0
                )
            ),
        ]
        if audit_pdf_pub:
            dim_passed_flags.append(bool((checks.get("pdf_pub_audit") or {}).get("ok")))
        passed_dimensions = sum(1 for f in dim_passed_flags if f)
        total_dimensions = len(dim_passed_flags)

        result["signoff_status"] = signoff_status
        result["artifact_manifest_count"] = len(artifact_manifest)

        signoff_target = Path(signoff_out_dir).resolve() if signoff_out_dir is not None else root
        signoff_target.mkdir(parents=True, exist_ok=True)
        signoff_data: dict[str, Any] = {
            "version": _SIGNOFF_VERSION,
            "issued_at_utc": issued_at_utc,
            "signoff_status": signoff_status,
            "ok": ok,
            "score": score,
            "palette": palette_name,
            "out_dir": str(root),
            "passed_dimensions": passed_dimensions,
            "total_dimensions": total_dimensions,
            "blocking_errors": blocking_errors,
            "warnings": warnings,
            "checks": checks,
            "artifact_manifest_count": len(artifact_manifest),
            "artifact_manifest": artifact_manifest,
        }
        sj = _write_json(signoff_target / "delivery_signoff.json", signoff_data)
        sh = signoff_target / "delivery_signoff.html"
        sh.write_text(
            _render_delivery_signoff_html(signoff_data, palette_name=palette_name),
            encoding="utf-8",
        )
        result["signoff_json"] = str(sj)
        result["signoff_html"] = str(sh)

        rp = _write_json(root / "audits" / "preflight_audit.json", result)
        report_path = str(rp)
        result["report_path"] = report_path
        _write_json(rp, result)
    return result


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
    brand_dna_audit: dict[str, Any] | None = None
    preflight_audit: dict[str, Any] | None = None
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

            elif stage == "editorial_charts":
                import data_to_chart
                import viz_editorial
                import viz_storyboard

                ed_cfg = config["editorial_charts"]
                ed_dir = out_root / "editorial_charts"
                ed_dir.mkdir(parents=True, exist_ok=True)
                ed_artifacts: list[str] = []

                for idx, item in enumerate(ed_cfg.get("charts") or []):
                    spec_obj, _ = _load_spec_or_inline(item["spec"], project_root)
                    raw_out = item.get("out_name")
                    if not raw_out:
                        if isinstance(item.get("spec"), str):
                            raw_out = Path(item["spec"]).stem.replace(".chart", "")
                        else:
                            raw_out = f"editorial_chart_{idx + 1}"
                    fmts = tuple(str(f).lower() for f in (item.get("formats") or ["svg", "png", "html"]))
                    pal = str(item.get("palette") or spec_obj.get("palette") or default_palette)
                    st = item.get("style") or spec_obj.get("style") or "editorial"
                    res = viz_editorial.render_editorial_chart(
                        spec_obj,
                        ed_dir / str(raw_out),
                        style=str(st),
                        palette_name=pal,
                        theme_mode=str(item.get("theme_mode") or spec_obj.get("theme_mode") or "light"),
                        width=int(item.get("width") or 920),
                        height=int(item["height"]) if item.get("height") else None,
                        formats=fmts,
                        scale=int(item.get("scale") or 2),
                    )
                    for fmt_k, out_p in (res.get("outputs") or {}).items():
                        step_outputs.append(str(out_p))
                        ed_artifacts.append(str(out_p))
                        artifacts[f"editorial_chart_{raw_out}_{fmt_k}"] = str(out_p)

                for idx, item in enumerate(ed_cfg.get("data_files") or []):
                    entry = {"path": item} if isinstance(item, str) else dict(item)
                    data_p = _resolve_rel(str(entry.get("path") or entry.get("file") or entry.get("data")), project_root)
                    raw_out = str(entry.get("out_name") or data_p.stem)
                    fmts = tuple(str(f).lower() for f in entry["formats"]) if entry.get("formats") else None
                    pal = str(entry.get("palette") or default_palette)
                    res = data_to_chart.chart_from_data(
                        data_p,
                        ed_dir / raw_out,
                        mode=str(entry.get("mode") or "auto"),
                        chart_type=str(entry.get("chart_type") or "auto"),
                        style=str(entry.get("style") or "editorial"),
                        palette_name=pal,
                        theme_mode=str(entry.get("theme_mode") or "light"),
                        x_col=entry.get("x_col"),
                        y_cols=entry.get("y_cols"),
                        group_col=entry.get("group_col"),
                        sheet=entry.get("sheet"),
                        title=str(entry.get("title") or ""),
                        subtitle=str(entry.get("subtitle") or ""),
                        source=str(entry.get("source") or ""),
                        unit=str(entry.get("unit") or ""),
                        formats=fmts,
                        width=int(entry.get("width") or 920),
                        scale=int(entry.get("scale") or 2),
                        dpi=int(entry.get("dpi") or 300),
                    )
                    for fmt_k, out_p in (res.get("outputs") or {}).items():
                        step_outputs.append(str(out_p))
                        ed_artifacts.append(str(out_p))
                        artifacts[f"data_chart_{raw_out}_{fmt_k}"] = str(out_p)

                sb_cfg = ed_cfg.get("storyboard")
                if sb_cfg:
                    sb_fn = getattr(viz_storyboard, "build_storyboard", viz_storyboard.render_storyboard)
                    if isinstance(sb_cfg, str):
                        sb_spec, sb_base = _load_spec_or_inline(sb_cfg, project_root)
                        sb_out_name = Path(sb_cfg).stem
                        sb_opts: dict[str, Any] = {}
                    else:
                        sb_opts = dict(sb_cfg)
                        if sb_opts.get("spec"):
                            sb_spec, sb_base = _load_spec_or_inline(sb_opts["spec"], project_root)
                            sb_out_name = str(
                                sb_opts.get("out_name")
                                or (Path(sb_opts["spec"]).stem if isinstance(sb_opts["spec"], str) else "storyboard")
                            )
                        else:
                            sb_spec = {
                                k: v
                                for k, v in sb_opts.items()
                                if k not in ("out_name", "formats", "scale")
                            }
                            sb_base = project_root
                            sb_out_name = str(sb_opts.get("out_name") or "storyboard")
                    sb_fmts = tuple(str(f).lower() for f in (sb_opts.get("formats") or ["html", "png", "pdf"]))
                    sb_res = sb_fn(
                        sb_spec,
                        ed_dir / sb_out_name,
                        layout=str(sb_opts.get("layout") or sb_spec.get("layout") or "a4-portrait"),
                        style=str(sb_opts.get("style") or sb_spec.get("style") or "editorial"),
                        palette_name=str(sb_opts.get("palette") or sb_spec.get("palette") or default_palette),
                        theme_mode=str(sb_opts.get("theme_mode") or sb_spec.get("theme_mode") or "light"),
                        formats=sb_fmts,
                        scale=int(sb_opts.get("scale") or 2),
                        base_dir=sb_base,
                    )
                    for fmt_k, out_p in (sb_res.get("outputs") or {}).items():
                        step_outputs.append(str(out_p))
                        ed_artifacts.append(str(out_p))
                        artifacts[f"storyboard_{sb_out_name}_{fmt_k}"] = str(out_p)

                artifacts["editorial_charts"] = ed_artifacts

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

            elif stage == "cards":
                import social_cards

                cards_cfg = config["cards"]
                cards_dir = out_root / "cards"
                cards_dir.mkdir(parents=True, exist_ok=True)
                if cards_cfg.get("spec") is not None:
                    cards_spec, _ = _load_spec_or_inline(cards_cfg["spec"], project_root)
                else:
                    cards_spec = {
                        k: v
                        for k, v in cards_cfg.items()
                        if k not in (
                            "enabled", "format", "fmt", "style", "palette",
                            "theme", "reference_image", "scale", "pdf", "psd", "psd_grouped",
                        )
                    }
                cards_theme = _resolve_rel(str(cards_cfg["theme"]), project_root) if cards_cfg.get("theme") else None
                cards_ref = (
                    _resolve_rel(str(cards_cfg["reference_image"]), project_root)
                    if cards_cfg.get("reference_image")
                    else None
                )
                res = social_cards.build_social_cards(
                    cards_spec,
                    cards_dir,
                    fmt=cards_cfg.get("format") or cards_cfg.get("fmt"),
                    style=cards_cfg.get("style"),
                    palette_name=str(cards_cfg.get("palette") or default_palette),
                    theme_path=cards_theme,
                    reference_image=cards_ref,
                    scale=int(cards_cfg.get("scale") or 1),
                    pdf=bool(cards_cfg.get("pdf", True)),
                    psd=bool(cards_cfg.get("psd", False)),
                    psd_grouped=bool(cards_cfg.get("psd_grouped", False)),
                )
                for p_str in res.get("pngs") or []:
                    step_outputs.append(str(p_str))
                if res.get("pdf"):
                    artifacts["cards_pdf"] = str(res["pdf"])
                    step_outputs.append(str(res["pdf"]))
                if res.get("overview_grid"):
                    artifacts["cards_overview_grid"] = str(res["overview_grid"])
                    step_outputs.append(str(res["overview_grid"]))
                if res.get("psds"):
                    artifacts["cards_psds"] = [str(p) for p in res["psds"]]
                    step_outputs.extend(str(p) for p in res["psds"])
                if res.get("manifest"):
                    artifacts["cards_manifest"] = str(res["manifest"])
                    step_outputs.append(str(res["manifest"]))
                artifacts["cards_pngs"] = [str(p) for p in (res.get("pngs") or [])]
                if not res.get("ok"):
                    raise RuntimeError("social cards 生成失败")

            elif stage == "ui_kit":
                import ui_kit

                ui_cfg = config["ui_kit"]
                ui_dir = out_root / "ui_kit"
                ui_dir.mkdir(parents=True, exist_ok=True)
                ui_pal = str(ui_cfg.get("palette") or default_palette)
                brand_fb = config.get("brand") if isinstance(config.get("brand"), dict) else {}
                ui_brand = str(
                    ui_cfg.get("brand_name")
                    or ui_cfg.get("brand")
                    or brand_fb.get("name")
                    or project_title
                )
                ui_accent = ui_cfg.get("accent_hex") or ui_cfg.get("accent")
                ui_ref = (
                    _resolve_rel(str(ui_cfg["reference_image"]), project_root)
                    if ui_cfg.get("reference_image")
                    else None
                )
                ui_font = ui_cfg.get("font_style")

                export_tokens_fn = getattr(ui_kit, "export_tokens", ui_kit.export_design_tokens)
                tok_res = export_tokens_fn(
                    ui_dir,
                    palette_name=ui_pal,
                    accent_hex=ui_accent,
                    reference_image=ui_ref,
                    font_style=ui_font,
                    brand_name=ui_brand,
                )
                tok_files = tok_res.get("files") or {}
                artifacts["ui_kit_tokens"] = tok_files
                for fk, fp in tok_files.items():
                    artifacts[f"ui_kit_{fk}"] = str(fp)
                    step_outputs.append(str(fp))

                if ui_cfg.get("react"):
                    react_dir = ui_dir / "react"
                    react_res = ui_kit.export_react_kit(
                        react_dir,
                        palette_name=ui_pal,
                        accent_hex=ui_accent,
                        reference_image=ui_ref,
                        brand_name=ui_brand,
                    )
                    react_files = react_res.get("files") or {}
                    artifacts["ui_kit_react"] = react_files
                    for fp in react_files.values():
                        step_outputs.append(str(fp))

                raw_scaffold = ui_cfg.get("scaffold")
                if raw_scaffold:
                    scaffold_fn = getattr(ui_kit, "generate_scaffold", ui_kit.scaffold_ui_page)
                    if isinstance(raw_scaffold, str):
                        scaffold_items: list[dict[str, Any]] = [{"template": raw_scaffold}]
                    elif isinstance(raw_scaffold, dict):
                        scaffold_items = [raw_scaffold]
                    elif isinstance(raw_scaffold, list):
                        scaffold_items = [
                            {"template": it} if isinstance(it, str) else dict(it)
                            for it in raw_scaffold
                        ]
                    else:
                        scaffold_items = []
                    for sc in scaffold_items:
                        tpl = str(sc.get("template") or "landing").strip().lower()
                        sc_out = ui_dir / str(sc.get("out_name") or f"scaffold_{tpl}.html")
                        sc_res = scaffold_fn(
                            tpl,
                            sc_out,
                            title=str(sc.get("title") or ""),
                            subtitle=str(sc.get("subtitle") or ""),
                            brand=str(sc.get("brand") or ui_brand),
                            palette_name=str(sc.get("palette") or ui_pal),
                            accent_hex=sc.get("accent_hex") or ui_accent,
                            reference_image=ui_ref,
                            font_style=sc.get("font_style") or ui_font,
                            spec=sc.get("spec") if isinstance(sc.get("spec"), dict) else None,
                        )
                        if sc_res.get("output"):
                            artifacts[f"ui_kit_scaffold_{tpl}"] = str(sc_res["output"])
                            step_outputs.append(str(sc_res["output"]))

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
                    website=str(brand_cfg.get("website") or "https://qinghe-studio.cn"),
                    contact=str(brand_cfg.get("contact") or "contact@qinghe-studio.cn"),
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

            elif stage == "brand_collateral":
                import brand_guide

                bc_cfg = config["brand_collateral"]
                brand_fb = config.get("brand") if isinstance(config.get("brand"), dict) else {}
                bc_dir = out_root / "brand_collateral"
                bc_dir.mkdir(parents=True, exist_ok=True)
                bc_name = str(bc_cfg.get("name") or brand_fb.get("name") or project_title)
                bc_style = str(bc_cfg.get("style") or brand_fb.get("style") or "golden-spiral")
                bc_pal = str(bc_cfg.get("palette") or brand_fb.get("palette") or default_palette)
                bc_sub = str(bc_cfg.get("subtitle") or brand_fb.get("subtitle") or "")
                bc_tag = str(bc_cfg.get("tagline") or brand_fb.get("tagline") or "")
                bc_web = str(bc_cfg.get("website") or brand_fb.get("website") or "https://qinghe-studio.cn")
                bc_email = str(bc_cfg.get("email") or brand_fb.get("contact") or "contact@qinghe-studio.cn")
                bc_person = str(bc_cfg.get("person_name") or proj_meta.get("author") or "林知行")
                bc_person_title = str(bc_cfg.get("person_title") or "设计总监 · Design Director")
                bc_phone = str(bc_cfg.get("phone") or "+86 21 6800 2026")
                bc_addr = str(bc_cfg.get("address") or "上海市徐汇区淮海中路 1024 号 12F")
                res = brand_guide.build_brand_collateral(
                    bc_name,
                    bc_dir,
                    style=bc_style,
                    palette_name=bc_pal,
                    subtitle=bc_sub,
                    tagline=bc_tag,
                    person_name=bc_person,
                    person_title=bc_person_title,
                    phone=bc_phone,
                    email=bc_email,
                    website=bc_web,
                    address=bc_addr,
                    bleed_mm=float(bc_cfg.get("bleed_mm", 3.0)),
                    crop_marks=bool(bc_cfg.get("crop_marks", True)),
                    include_icons=bool(bc_cfg.get("include_icons", True)),
                    export_docx=bool(bc_cfg.get("export_docx", True)),
                    export_pdf=bool(bc_cfg.get("export_pdf", True)),
                )
                bc_card = res.get("business_card") or {}
                for ck in ("front_png", "back_png", "qr_svg", "prepress_pdf"):
                    if bc_card.get(ck):
                        artifacts[f"brand_collateral_card_{ck}"] = str(bc_card[ck])
                        step_outputs.append(str(bc_card[ck]))
                bc_lh = res.get("letterhead") or {}
                for lk in ("docx", "pdf"):
                    if bc_lh.get(lk):
                        artifacts[f"brand_collateral_letterhead_{lk}"] = str(bc_lh[lk])
                        step_outputs.append(str(bc_lh[lk]))
                bc_sig = (res.get("email_signature") or {}).get("html")
                if bc_sig:
                    artifacts["brand_collateral_email_signature"] = str(bc_sig)
                    step_outputs.append(str(bc_sig))
                bc_banner = (res.get("social_banner") or {}).get("png")
                if bc_banner:
                    artifacts["brand_collateral_social_banner"] = str(bc_banner)
                    step_outputs.append(str(bc_banner))
                if res.get("manifest"):
                    artifacts["brand_collateral_manifest"] = str(res["manifest"])
                    step_outputs.append(str(res["manifest"]))
                if not res.get("ok"):
                    raise RuntimeError("brand collateral 生成失败")

            elif stage == "review":
                import review_board

                # 在审阅看板扫描前自动执行跨资产 OKLCH 品牌 DNA 与 5 维企业交付前门禁并落盘至 audits/
                brand_dna_audit = audit_bundle_brand_dna(out_root, palette_name=default_palette)
                dna_audit_path = _write_json(out_root / "audits" / "brand_dna_audit.json", brand_dna_audit)
                artifacts["brand_dna_audit_json"] = str(dna_audit_path)
                step_outputs.append(str(dna_audit_path))

                preflight_audit = preflight_bundle(out_root, palette_name=default_palette, write_report=True)
                if preflight_audit.get("report_path"):
                    artifacts["preflight_audit_json"] = str(preflight_audit["report_path"])
                    step_outputs.append(str(preflight_audit["report_path"]))

                review_cfg = config.get("review") if isinstance(config.get("review"), dict) else {}
                review_out = out_root / "review.html"
                review_title = str(review_cfg.get("title") or f"{project_title} · 交付审阅看板")
                review_pal = str(review_cfg.get("palette") or default_palette)
                raw_comps = review_cfg.get("comparisons")
                resolved_comps: list[dict[str, Any]] | None = None
                if isinstance(raw_comps, list) and raw_comps:
                    resolved_comps = []
                    for item in raw_comps:
                        if not isinstance(item, dict):
                            continue
                        comp_entry = dict(item)
                        for img_k in ("before_img", "after_img"):
                            raw_img = comp_entry.get(img_k)
                            if isinstance(raw_img, (str, Path)) and str(raw_img).strip():
                                cand_proj = _resolve_rel(raw_img, project_root)
                                cand_out = _resolve_rel(raw_img, out_root)
                                comp_entry[img_k] = str(cand_proj if cand_proj.is_file() else cand_out)
                        resolved_comps.append(comp_entry)
                res = review_board.build_review_board(
                    out_root,
                    out_html=review_out,
                    title=review_title,
                    palette_name=review_pal,
                    comparisons=resolved_comps,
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

    if brand_dna_audit is None:
        brand_dna_audit = audit_bundle_brand_dna(out_root, palette_name=default_palette)
        dna_audit_path = _write_json(out_root / "audits" / "brand_dna_audit.json", brand_dna_audit)
        artifacts["brand_dna_audit_json"] = str(dna_audit_path)

    if preflight_audit is None:
        preflight_audit = preflight_bundle(out_root, palette_name=default_palette, write_report=True)
        if preflight_audit.get("report_path"):
            artifacts["preflight_audit_json"] = str(preflight_audit["report_path"])

    manifest: dict[str, Any] = {
        "ok": overall_ok,
        "project_title": project_title,
        "config_path": str(cfg_file),
        "out_dir": str(out_root),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
        "steps": steps,
        "artifacts": artifacts,
        "brand_dna_audit": brand_dna_audit,
        "preflight_audit": preflight_audit,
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
    p_init.add_argument("--mode", choices=("academic", "brand", "full", "flagship"), default="academic", help="工程模式")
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

    p_pre = sub.add_parser("preflight", help="执行企业级 5 维交付前门禁审计（Brand DNA / 占位符 / UI+APCA / PDF / 分辨率）")
    p_pre.add_argument("out_dir", type=Path, help="待审计的交付输出目录")
    p_pre.add_argument("--palette", default="warm-editorial", help="共享 OKLCH 色板名（默认 warm-editorial）")
    p_pre.add_argument("--baseline-dir", type=Path, default=None, help="可选：黄金基线图像目录，启用目录级视觉回归门禁")
    p_pre.add_argument("--render-ui", action="store_true", help="启用目录级隔离截图真浏览器 UI 渲染核验")
    p_pre.add_argument("--focus-audit", action="store_true", help="启用真渲染焦点环/遮挡/强制高对比度审计（隐含 --render-ui）")
    p_pre.add_argument("--no-brand-compliance", action="store_true", help="跳过多媒介品牌合规巡检")
    p_pre.add_argument("--audit-pdf-pub", action="store_true", help="启用 7 维 PDF 出版质量预检并输出独立 HTML 体检报告")
    p_pre.add_argument("--pdf-min-dpi", type=float, default=150.0, help="7 维 PDF 出版预检位图最低有效 DPI（默认 150）")
    p_pre.add_argument("--pdf-margin-mm", type=float, default=8.0, help="7 维 PDF 出版预检最小安全页边距 mm（默认 8）")
    p_pre.add_argument("--signoff-dir", type=Path, default=None, help="指定交付签发证明输出目录（默认写入 out_dir）")
    p_pre.add_argument("--sarif", type=Path, default=None, help="可选：导出标准 OASIS SARIF 2.1.0 诊断报告路径")
    p_pre.add_argument("--strict", action="store_true", help="严格模式：存在阻断项（ok=False）时返回退出码 1")
    p_pre.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 格式输出结构化结果")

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

    if args.command == "preflight":
        result = preflight_bundle(
            args.out_dir,
            palette_name=args.palette,
            write_report=True,
            baseline_dir=args.baseline_dir,
            render_ui=args.render_ui,
            focus_audit=args.focus_audit,
            brand_compliance=not args.no_brand_compliance,
            audit_pdf_pub=args.audit_pdf_pub,
            pdf_min_dpi=args.pdf_min_dpi,
            pdf_margin_mm=args.pdf_margin_mm,
            signoff_out_dir=args.signoff_dir,
            sarif_out=args.sarif,
        )
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            status = str(result.get("signoff_status") or ("APPROVED" if result["ok"] else "REJECTED"))
            print(
                f"[yf-design bundle preflight] {status} | 评分：{result['score']}/100 | "
                f"阻断：{len(result['blocking_errors'])} | 警告：{len(result['warnings'])}"
            )
            for err in result["blocking_errors"]:
                print(f"  - BLOCK: {err}", file=sys.stderr)
        return 1 if (args.strict and not result["ok"]) else 0

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
