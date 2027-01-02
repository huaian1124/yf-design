"""yf-design v5.3.0 原始表格智能推断出图（商业/科研双引擎）与存量 Word OOXML 图表无损高清替换引擎。"""
from __future__ import annotations

import argparse
import csv
from io import BytesIO
import json
import math
from pathlib import Path
import re
import sys
import tempfile
from typing import Any
import xml.etree.ElementTree as ET
import zipfile

class _LazyModule:
    def __init__(self, name: str, attr: str | None = None): self._name, self._attr, self._mod = name, attr, None
    def _load(self):
        if self._mod is None:
            import importlib
            mod = importlib.import_module(self._name)
            self._mod = getattr(mod, self._attr) if self._attr else mod
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
np = _LazyModule("numpy")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, has_cjk
figure_chart = _LazyModule("figure_chart")
import table_builder
viz_editorial = _LazyModule("viz_editorial")

EDITORIAL_TYPES: frozenset[str] = frozenset({
    "story_line", "bar_ranked", "waterfall", "lollipop", "dumbbell_delta", "bump",
    "slope_story", "kpi_sparkgrid", "small_multiples", "marimekko", "fan_forecast",
    "bullet_target", "cohort_heatmap", "stacked_bar_100", "sparkline_table",
    "hex_tile_map", "treemap", "ridgeline",
})
SCIENTIFIC_TYPES: frozenset[str] = frozenset({
    "raincloud",
    "box",
    "violin",
    "bar",
    "scatter",
    "kaplan_meier",
    "line",
    "heatmap",
    "radar",
})

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
C_NS = "http://schemas.openxmlformats.org/drawingml/2006/chart"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

_MISSING_TOKENS = frozenset({"", "na", "n/a", "nan", "null", "none", "-", "—", "--", "无"})

_SURV_TIME_COL_RE = re.compile(
    r"(?i)(^|[_\-\s])(time|months?|days?|years?|weeks?|os_time|pfs_time|dfs_time|survival_time|followup|follow_up)($|[_\-\s])"
    r"|(随访|生存时间|生存期|生存月|月数|天数)"
)
_SURV_EVENT_COL_RE = re.compile(
    r"(?i)(^|[_\-\s])(event|status|death|censored|os_event|pfs_event|dfs_event|outcome)($|[_\-\s])"
    r"|(结局|事件|状态|死亡|删失)"
)
_TIME_COL_RE = re.compile(
    r"(?i)(^|[_\-\s])(year|date|month|quarter|period|week|day|time)($|[_\-\s])"
    r"|(年份|日期|月份|季度|时间|周期|年度)"
)
_YEAR_VAL_RE = re.compile(r"^(19\d{2}|20[0-4]\d)(\.0+)?$")
_QUARTER_VAL_RE = re.compile(r"(?i)^(20\d{2}[-/\s]?Q[1-4]|Q[1-4]|第?[一二三四1-4]季度)$")
_DATE_VAL_RE = re.compile(r"^\d{4}[-/\.]\d{1,2}([-/\.]\d{1,2})?$")
_CN_TIME_VAL_RE = re.compile(r"^(\d{4}年(\d{1,2}月)?|\d{1,2}月|第?[一二三四1-4]季度|上半年|下半年)$")
_EN_MONTH_VAL_RE = re.compile(r"(?i)^(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*(\s+\d{2,4})?$")

_WATERFALL_START_TOKENS = frozenset({"start", "initial", "base", "begin", "opening", "起始", "期初", "基期", "去年", "去年同期"})
_WATERFALL_DELTA_TOKENS = frozenset({"delta", "change", "diff", "step", "inc", "dec", "增量", "变化", "变动", "减量", "调整"})
_WATERFALL_TOTAL_TOKENS = frozenset({"total", "subtotal", "end", "final", "closing", "net", "小计", "合计", "总计", "终值", "期末", "本期"})
_WATERFALL_ALL_TOKENS = _WATERFALL_START_TOKENS | _WATERFALL_DELTA_TOKENS | _WATERFALL_TOTAL_TOKENS

_EVENT_ONE_TOKENS = frozenset({"1", "1.0", "true", "yes", "y", "event", "dead", "death", "是", "死亡", "发生"})
_EVENT_ZERO_TOKENS = frozenset({"0", "0.0", "false", "no", "n", "censored", "alive", "否", "删失", "存活", "未发生"})

_UNIT_PAREN_RE = re.compile(r"[（(]\s*([^()（）]{1,12}?)\s*[)）]")


def _is_empty_cell(val: Any) -> bool:
    return val is None or (isinstance(val, str) and val.strip() == "")


def _clean_text(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _parse_numeric_cell(val: Any) -> tuple[float | None, str]:
    """解析数值单元格，自动清洗千分位、百分号与常见货币符号并提取单位线索。"""
    if val is None or isinstance(val, bool):
        return None, ""
    if isinstance(val, (int, float)):
        fv = float(val)
        return (fv, "") if math.isfinite(fv) else (None, "")
    s = str(val).strip()
    if not s or s.lower() in _MISSING_TOKENS:
        return None, ""

    unit_hint = ""
    if "%" in s or "％" in s:
        unit_hint = "%"
    elif s.startswith(("¥", "￥")):
        unit_hint = "元"
    elif s.startswith("$"):
        unit_hint = "$"
    elif s.startswith("€"):
        unit_hint = "€"
    elif s.endswith("亿元"):
        unit_hint = "亿元"
        s = s[:-2]
    elif s.endswith("万元"):
        unit_hint = "万元"
        s = s[:-2]
    elif s.endswith("pp"):
        unit_hint = "pp"
        s = s[:-2]

    cleaned = (
        s.replace(",", "")
        .replace("，", "")
        .replace("%", "")
        .replace("％", "")
        .replace("¥", "")
        .replace("￥", "")
        .replace("$", "")
        .replace("€", "")
        .replace("\u2212", "-")
        .replace(" ", "")
    )
    try:
        fv = float(cleaned)
    except ValueError:
        return None, ""
    if not math.isfinite(fv):
        return None, ""
    return fv, unit_hint


def _extract_unit_from_header(header: str) -> str:
    h = str(header or "").strip()
    if not h:
        return ""
    m = _UNIT_PAREN_RE.search(h)
    if m:
        candidate = m.group(1).strip()
        if candidate in {"%", "％"}:
            return "%"
        if candidate and not candidate.isdigit():
            return candidate
    if "%" in h or "％" in h:
        return "%"
    for kw in ("亿元", "万元", "亿美元", "万美元"):
        if kw in h:
            return kw
    if any(h.endswith(suf) for suf in ("率", "占比", "比重", "比例", "渗透率", "留存率", "转化率", "增长率")):
        return "%"
    return ""


def _strip_unit_suffix(header: str, unit: str = "") -> str:
    """剥离列名末尾括号内的共享单位（如 `AI 算力云(亿元)` -> `AI 算力云`），避免直标重复单位。"""
    h = str(header or "").strip()
    if not h:
        return h
    if unit:
        u_pat = r"[%％]" if unit == "%" else re.escape(unit)
        cleaned = re.sub(rf"\s*[\(（]\s*{u_pat}\s*[\)）]\s*$", "", h).strip()
        if cleaned:
            return cleaned
    return h


def _parse_event_value(val: Any) -> int | None:
    if val is None:
        return None
    if isinstance(val, bool):
        return 1 if val else 0
    if isinstance(val, (int, float)):
        if math.isfinite(float(val)):
            if abs(float(val) - 1.0) < 1e-9:
                return 1
            if abs(float(val)) < 1e-9:
                return 0
        return None
    low = str(val).strip().lower()
    if low in _EVENT_ONE_TOKENS:
        return 1
    if low in _EVENT_ZERO_TOKENS:
        return 0
    return None


def _is_time_like_value(val: Any) -> bool:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fv = float(val)
        if math.isfinite(fv) and abs(fv - round(fv)) < 1e-9 and 1900 <= int(round(fv)) <= 2049:
            return True
        return False
    s = _clean_text(val)
    if not s:
        return False
    return bool(
        _YEAR_VAL_RE.match(s)
        or _QUARTER_VAL_RE.match(s)
        or _DATE_VAL_RE.match(s)
        or _CN_TIME_VAL_RE.match(s)
        or _EN_MONTH_VAL_RE.match(s)
    )


def _normalize_waterfall_kind(val: Any) -> str | None:
    s = _clean_text(val).lower()
    if not s:
        return None
    if s in _WATERFALL_START_TOKENS:
        return "start"
    if s in _WATERFALL_TOTAL_TOKENS:
        return "total"
    if s in _WATERFALL_DELTA_TOKENS:
        return "delta"
    return None


def _detect_delimiter(sample_lines: list[str], default: str = ",") -> str:
    if not sample_lines:
        return default
    candidates = ("\t", ",", ";")
    best_delim = default
    best_score = -1.0
    for d in candidates:
        counts = [line.count(d) for line in sample_lines if line.strip()]
        if not counts or max(counts) == 0:
            continue
        consistent = sum(1 for c in counts if c == counts[0]) / len(counts)
        score = counts[0] * (0.5 + consistent)
        if score > best_score:
            best_score = score
            best_delim = d
    return best_delim


def _read_csv_or_tsv(path: Path) -> dict[str, Any]:
    raw_bytes = path.read_bytes()
    decoded: str | None = None
    used_encoding = "utf-8"
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            decoded = raw_bytes.decode(enc)
            used_encoding = enc
            break
        except UnicodeDecodeError:
            continue
    if decoded is None:
        decoded = raw_bytes.decode("utf-8", errors="replace")
        used_encoding = "utf-8-replace"

    non_empty_lines = [ln for ln in decoded.splitlines() if ln.strip()][:12]
    default_delim = "\t" if path.suffix.lower() == ".tsv" else ","
    delim = "\t" if path.suffix.lower() == ".tsv" else _detect_delimiter(non_empty_lines, default=default_delim)

    grid = list(csv.reader(decoded.splitlines(), delimiter=delim))
    while grid and all(_is_empty_cell(v) for v in grid[0]):
        grid.pop(0)
    while grid and all(_is_empty_cell(v) for v in grid[-1]):
        grid.pop()
    if not grid:
        return {
            "format": "tsv" if delim == "\t" else "csv",
            "sheet": None,
            "encoding": used_encoding,
            "title": "",
            "headers": [],
            "rows": [],
        }

    max_cols = max(len(r) for r in grid)
    grid = [list(r) + [""] * (max_cols - len(r)) for r in grid]

    left = 0
    while left < max_cols and all(_is_empty_cell(r[left]) for r in grid):
        left += 1
    right = max_cols - 1
    while right >= left and all(_is_empty_cell(r[right]) for r in grid):
        right -= 1
    grid = [r[left : right + 1] for r in grid]

    title = ""
    non_empty_0 = [v for v in grid[0] if not _is_empty_cell(v)]
    if len(grid) >= 2 and len(non_empty_0) == 1 and len([v for v in grid[1] if not _is_empty_cell(v)]) >= 2:
        title = _clean_text(non_empty_0[0])
        header_raw = grid[1]
        data_raw = grid[2:]
    else:
        header_raw = grid[0]
        data_raw = grid[1:]

    headers = [_clean_text(v) or f"Col_{i + 1}" for i, v in enumerate(header_raw)]
    rows = [[_clean_text(v) for v in r] for r in data_raw if any(not _is_empty_cell(v) for v in r)]
    return {
        "format": "tsv" if delim == "\t" else "csv",
        "sheet": None,
        "encoding": used_encoding,
        "title": title,
        "headers": headers,
        "rows": rows,
    }


def _load_tabular_raw(path: Path | str, *, sheet: str | None = None) -> dict[str, Any]:
    p = Path(path)
    if not p.is_file():
        raise FileNotFoundError(f"数据文件不存在：{p}")
    suffix = p.suffix.lower()
    if suffix in (".xlsx", ".xlsm"):
        loaded = table_builder._load_xlsx_sheet(p, sheet_name=sheet)
        headers = [_clean_text(h) or f"Col_{i + 1}" for i, h in enumerate(loaded.get("headers", []))]
        rows = [
            list(r[: len(headers)]) + [""] * max(0, len(headers) - len(r))
            for r in loaded.get("rows", [])
            if any(not _is_empty_cell(v) for v in r)
        ]
        return {
            "format": "xlsx",
            "sheet": loaded.get("name"),
            "encoding": "xlsx",
            "title": _clean_text(loaded.get("title")),
            "headers": headers,
            "rows": rows,
        }
    if suffix in (".csv", ".tsv", ".txt"):
        return _read_csv_or_tsv(p)
    raise ValueError(f"不支持的数据文件格式：{suffix}（仅支持 .csv/.tsv/.xlsx）")


def _fmt_num(val: float, unit: str = "") -> str:
    if not math.isfinite(val):
        return "N/A"
    if abs(val - round(val)) < 1e-6:
        s = f"{int(round(val))}"
    elif abs(val) >= 100:
        s = f"{val:.1f}"
    else:
        s = f"{val:.2f}".rstrip("0").rstrip(".")
    return f"{s}{unit}" if unit else s


def inspect_tabular_data(path: Path | str, *, sheet: str | None = None) -> dict[str, Any]:
    """智能读取 CSV/TSV/XLSX 并推断各列语义角色、单位及 Top-3 推荐图型。"""
    raw = _load_tabular_raw(path, sheet=sheet)
    headers: list[str] = raw["headers"]
    rows: list[list[Any]] = raw["rows"]
    row_count = len(rows)

    col_profiles: list[dict[str, Any]] = []
    surv_time_candidates: list[int] = []
    surv_event_candidates: list[int] = []

    for ci, col_name in enumerate(headers):
        col_vals = [r[ci] if ci < len(r) else "" for r in rows]
        non_empty = [v for v in col_vals if not _is_empty_cell(v)]
        n_non_empty = len(non_empty)

        num_vals: list[float] = []
        val_unit_counts: dict[str, int] = {}
        for v in non_empty:
            fv, uh = _parse_numeric_cell(v)
            if fv is not None:
                num_vals.append(fv)
                if uh:
                    val_unit_counts[uh] = val_unit_counts.get(uh, 0) + 1

        is_numeric = n_non_empty > 0 and (len(num_vals) / n_non_empty) >= 0.8
        header_unit = _extract_unit_from_header(col_name)
        val_unit = max(val_unit_counts.items(), key=lambda kv: kv[1])[0] if val_unit_counts else ""
        detected_unit = header_unit or val_unit

        event_parsed = [_parse_event_value(v) for v in non_empty]
        is_binary_event = (
            n_non_empty > 0
            and all(ep is not None for ep in event_parsed)
            and bool(_SURV_EVENT_COL_RE.search(col_name))
        )
        if is_binary_event:
            surv_event_candidates.append(ci)

        is_surv_time = (
            is_numeric
            and bool(num_vals)
            and min(num_vals) >= 0.0
            and bool(_SURV_TIME_COL_RE.search(col_name))
        )
        if is_surv_time:
            surv_time_candidates.append(ci)

        time_hits = sum(1 for v in non_empty if _is_time_like_value(v))
        is_time_val = n_non_empty > 0 and (time_hits / n_non_empty) >= 0.8
        is_time_name = bool(_TIME_COL_RE.search(col_name))

        wf_hits = sum(1 for v in non_empty if _normalize_waterfall_kind(v) is not None)
        is_waterfall_kind = (not is_numeric) and n_non_empty > 0 and (wf_hits / n_non_empty) >= 0.8

        str_counts: dict[str, int] = {}
        for v in non_empty:
            s = _clean_text(v)
            str_counts[s] = str_counts.get(s, 0) + 1
        n_unique = len(str_counts)

        profile: dict[str, Any] = {
            "name": col_name,
            "role": "category",
            "detected_unit": detected_unit,
            "n_valid": len(num_vals) if is_numeric else n_non_empty,
            "n_non_empty": n_non_empty,
            "n_unique": n_unique,
            "min": float(min(num_vals)) if num_vals else None,
            "max": float(max(num_vals)) if num_vals else None,
            "mean": float(sum(num_vals) / len(num_vals)) if num_vals else None,
            "has_negative": any(v < 0 for v in num_vals),
            "sample_values": [_clean_text(v) for v in non_empty[:5]],
            "_is_numeric": is_numeric,
            "_is_time_val": is_time_val,
            "_is_time_name": is_time_name,
            "_is_waterfall_kind": is_waterfall_kind,
            "_str_counts": str_counts,
        }
        col_profiles.append(profile)

    has_survival = bool(surv_time_candidates and surv_event_candidates)
    surv_time_idx = surv_time_candidates[0] if has_survival else -1
    surv_event_idx = surv_event_candidates[0] if has_survival else -1
    if has_survival and surv_time_idx == surv_event_idx:
        has_survival = False

    for ci, prof in enumerate(col_profiles):
        if has_survival and ci == surv_time_idx:
            prof["role"] = "survival_time"
        elif has_survival and ci == surv_event_idx:
            prof["role"] = "survival_event"
        elif prof["_is_waterfall_kind"]:
            prof["role"] = "waterfall_kind"
        elif prof["_is_time_val"] or (prof["_is_time_name"] and not prof["_is_numeric"]):
            prof["role"] = "time"
        elif prof["_is_numeric"]:
            prof["role"] = "numeric"
        else:
            counts = prof["_str_counts"]
            n_u = prof["n_unique"]
            ge3 = sum(1 for c in counts.values() if c >= 3)
            if 2 <= n_u <= 8 and row_count >= n_u * 3 and ge3 >= max(1, (n_u + 1) // 2):
                prof["role"] = "group"
            else:
                prof["role"] = "category"

    surv_time_cols = [p["name"] for p in col_profiles if p["role"] == "survival_time"]
    surv_event_cols = [p["name"] for p in col_profiles if p["role"] == "survival_event"]
    time_cols = [p["name"] for p in col_profiles if p["role"] == "time"]
    wf_kind_cols = [p["name"] for p in col_profiles if p["role"] == "waterfall_kind"]
    group_cols = [p["name"] for p in col_profiles if p["role"] == "group"]
    cat_cols = [p["name"] for p in col_profiles if p["role"] == "category"]
    num_cols = [p["name"] for p in col_profiles if p["role"] == "numeric"]
    prof_by_name = {p["name"]: p for p in col_profiles}

    recommendations: list[dict[str, Any]] = []

    def _add_rec(
        engine: str,
        chart_type: str,
        score: float,
        reason: str,
        x_col: str | None,
        y_cols: list[str],
        group_col: str | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        recommendations.append({
            "engine": engine,
            "chart_type": chart_type,
            "score": round(score, 3),
            "reason": reason,
            "x_col": x_col,
            "y_cols": list(y_cols),
            "group_col": group_col,
            "extra": dict(extra or {}),
        })

    # 1. 临床生存数据
    if surv_time_cols and surv_event_cols:
        g_col = group_cols[0] if group_cols else (cat_cols[0] if cat_cols else None)
        _add_rec(
            "scientific",
            "kaplan_meier",
            0.98,
            f"检测到生存时间列「{surv_time_cols[0]}」与二值结局列「{surv_event_cols[0]}」，推荐 Kaplan-Meier 生存曲线与在险人数表",
            surv_time_cols[0],
            [surv_event_cols[0]],
            g_col,
            {"time_col": surv_time_cols[0], "event_col": surv_event_cols[0]},
        )
        if g_col:
            _add_rec(
                "scientific",
                "raincloud",
                0.78,
                f"按「{g_col}」对比各组随访时长分布与统计检验",
                None,
                [surv_time_cols[0]],
                g_col,
                {"auto_stats": True},
            )
            _add_rec(
                "scientific",
                "box",
                0.72,
                f"按「{g_col}」展示随访时间箱线图与组间差异",
                None,
                [surv_time_cols[0]],
                g_col,
                {"auto_stats": True},
            )
    # 2. 重复分组 + 数值列（科研原始实验数据）
    elif group_cols and num_cols:
        g_col = group_cols[0]
        y_col = num_cols[0]
        _add_rec(
            "scientific",
            "raincloud",
            0.96,
            f"检测到重复分组列「{g_col}」（{prof_by_name[g_col]['n_unique']} 组，共 {row_count} 条样本），推荐科研云雨图并自动执行假设检验",
            None,
            [y_col],
            g_col,
            {"auto_stats": True},
        )
        _add_rec(
            "scientific",
            "box",
            0.90,
            f"按「{g_col}」绘制科研箱线图并叠加显著性星号支架",
            None,
            [y_col],
            g_col,
            {"auto_stats": True},
        )
        _add_rec(
            "editorial",
            "bar_ranked",
            0.78,
            f"按「{g_col}」汇总「{y_col}」均值并做商业排名对比",
            g_col,
            [y_col],
            None,
            {"aggregate": "mean"},
        )
    # 3. 时间序列 + 1..6 数值列且行数 >= 3
    elif time_cols and 1 <= len(num_cols) <= 6 and row_count >= 3:
        t_col = time_cols[0]
        y_list = num_cols[:6]
        _add_rec(
            "editorial",
            "story_line",
            0.95,
            f"检测到时间列「{t_col}」与 {len(y_list)} 个指标序列，推荐编辑级趋势故事折线图",
            t_col,
            y_list,
        )
        _add_rec(
            "editorial",
            "slope_story",
            0.82,
            f"对比「{t_col}」首末两期各指标斜率变化",
            t_col,
            y_list,
        )
        _add_rec(
            "editorial",
            "bar_ranked",
            0.74,
            f"按「{t_col}」展示主指标「{y_list[0]}」各期排名柱状图",
            t_col,
            [y_list[0]],
        )
    else:
        # 检查瀑布图特征
        is_waterfall = False
        wf_cat = cat_cols[0] if cat_cols else (group_cols[0] if group_cols else None)
        wf_kind = wf_kind_cols[0] if wf_kind_cols else None
        if wf_cat and num_cols:
            if wf_kind:
                is_waterfall = True
            elif len(num_cols) == 1 and prof_by_name[num_cols[0]]["has_negative"] and row_count >= 3:
                ci_cat = headers.index(wf_cat)
                first_lbl = _clean_text(rows[0][ci_cat]).lower()
                last_lbl = _clean_text(rows[-1][ci_cat]).lower()
                has_start_hint = any(tok in first_lbl for tok in _WATERFALL_START_TOKENS)
                has_total_hint = any(tok in last_lbl for tok in _WATERFALL_TOTAL_TOKENS)
                if has_start_hint or has_total_hint:
                    is_waterfall = True

        # 4. 瀑布图
        if is_waterfall and wf_cat and num_cols:
            _add_rec(
                "editorial",
                "waterfall",
                0.95,
                f"检测到起止/正负增量结构，推荐 McKinsey/商业级瀑布拆解图",
                wf_cat,
                [num_cols[0]],
                None,
                {"kind_col": wf_kind},
            )
            _add_rec(
                "editorial",
                "bar_ranked",
                0.80,
                f"按「{wf_cat}」对「{num_cols[0]}」进行横向柱状对比",
                wf_cat,
                [num_cols[0]],
            )
            _add_rec(
                "editorial",
                "lollipop",
                0.72,
                f"以棒棒糖图呈现各拆解项「{num_cols[0]}」幅度",
                wf_cat,
                [num_cols[0]],
            )
        # 5. 分类 + 恰好 2 数值列（前后对比）
        elif cat_cols and len(num_cols) == 2:
            c_col = cat_cols[0]
            _add_rec(
                "editorial",
                "dumbbell_delta",
                0.94,
                f"检测到分类「{c_col}」与双指标「{num_cols[0]}」vs「{num_cols[1]}」，推荐哑铃差值对比图",
                c_col,
                num_cols[:2],
            )
            _add_rec(
                "editorial",
                "slope_story",
                0.88,
                f"以斜率图直观呈现「{num_cols[0]}」到「{num_cols[1]}」的升降路径",
                c_col,
                num_cols[:2],
            )
            _add_rec(
                "editorial",
                "bar_ranked",
                0.76,
                f"聚焦「{num_cols[1]}」做分类排名条形图",
                c_col,
                [num_cols[1]],
            )
        # 6. 分类 + 1（或多）数值列
        elif cat_cols and num_cols:
            c_col = cat_cols[0]
            _add_rec(
                "editorial",
                "bar_ranked",
                0.93,
                f"检测到分类「{c_col}」与指标「{num_cols[0]}」，推荐编辑级横向排名条形图",
                c_col,
                [num_cols[0]],
            )
            _add_rec(
                "editorial",
                "lollipop",
                0.86,
                f"以棒棒糖图清晰展示「{c_col}」各实体「{num_cols[0]}」对比",
                c_col,
                [num_cols[0]],
            )
            _add_rec(
                "scientific",
                "bar",
                0.75,
                f"以科研柱状图输出「{c_col}」指标统计结果",
                c_col,
                [num_cols[0]],
            )
        # 7. >= 2 数值列（无分类/时间）
        elif len(num_cols) >= 2:
            _add_rec(
                "scientific",
                "scatter",
                0.92,
                f"检测到双数值列「{num_cols[0]}」与「{num_cols[1]}」，推荐科研散点回归图（含 R²）",
                num_cols[0],
                [num_cols[1]],
                None,
                {"regression": True},
            )
            _add_rec(
                "editorial",
                "story_line",
                0.76,
                f"按「{num_cols[0]}」顺序绘制多指标折线趋势",
                num_cols[0],
                num_cols[1:6],
            )
            _add_rec(
                "editorial",
                "bar_ranked",
                0.65,
                f"将首数值列「{num_cols[0]}」按行次展示为条形图",
                None,
                [num_cols[0]],
            )
        elif num_cols:
            _add_rec(
                "editorial",
                "bar_ranked",
                0.70,
                f"单数值列「{num_cols[0]}」按序号展示为条形图",
                None,
                [num_cols[0]],
            )

    clean_profiles = [
        {k: v for k, v in p.items() if not k.startswith("_")}
        for p in col_profiles
    ]

    return {
        "ok": True,
        "path": str(Path(path)),
        "format": raw["format"],
        "sheet": raw["sheet"],
        "encoding": raw["encoding"],
        "title": raw["title"],
        "row_count": row_count,
        "col_count": len(headers),
        "headers": headers,
        "columns": clean_profiles,
        "recommendations": recommendations[:3],
        "sample_rows": [[_clean_text(v) for v in r] for r in rows[:5]],
    }


def _col_index(headers: list[str], name: str | None) -> int | None:
    if not name:
        return None
    if name in headers:
        return headers.index(name)
    raise ValueError(f"找不到指定列：{name!r}（实际列：{headers}）")


def _extract_col_values(rows: list[list[Any]], idx: int) -> list[Any]:
    return [r[idx] if idx < len(r) else "" for r in rows]


def _extract_numeric_series(rows: list[list[Any]], idx: int) -> list[float]:
    out: list[float] = []
    for r in rows:
        fv, _ = _parse_numeric_cell(r[idx] if idx < len(r) else None)
        out.append(fv if fv is not None else float("nan"))
    return out


def _resolve_engine_and_type(
    inspection: dict[str, Any],
    *,
    mode: str,
    chart_type: str,
) -> tuple[str, str, dict[str, Any]]:
    recs = inspection.get("recommendations") or []
    mode_norm = str(mode or "auto").strip().lower()
    ctype_norm = str(chart_type or "auto").strip().lower()

    if ctype_norm != "auto":
        if mode_norm in ("editorial", "scientific"):
            engine = mode_norm
        elif ctype_norm in EDITORIAL_TYPES:
            engine = "editorial"
        elif ctype_norm in SCIENTIFIC_TYPES:
            engine = "scientific"
        else:
            raise ValueError(f"不支持的图表类型：{chart_type}")
        matched_rec = next((r for r in recs if r["chart_type"] == ctype_norm), recs[0] if recs else {})
        return engine, ctype_norm, matched_rec

    if mode_norm == "auto":
        if not recs:
            raise ValueError("未能从表格中识别出可绘制的数值列，请检查数据内容。")
        top = recs[0]
        return top["engine"], top["chart_type"], top

    if mode_norm in ("editorial", "scientific"):
        for r in recs:
            if r["engine"] == mode_norm:
                return r["engine"], r["chart_type"], r
        fallback_type = "bar_ranked" if mode_norm == "editorial" else "raincloud"
        return mode_norm, fallback_type, recs[0] if recs else {}

    raise ValueError(f"不支持的 mode 参数：{mode}（可选 auto | editorial | scientific）")


def _build_editorial_spec(
    resolved_type: str,
    headers: list[str],
    rows: list[list[Any]],
    inspection: dict[str, Any],
    *,
    x_col: str | None,
    y_cols: list[str],
    extra: dict[str, Any],
    title: str,
    subtitle: str,
    source: str,
    unit: str,
) -> dict[str, Any]:
    base_title = title or inspection.get("title") or ""
    src_text = source or Path(inspection["path"]).name
    x_idx = _col_index(headers, x_col) if x_col else None
    x_labels = (
        [_clean_text(v) or f"#{i + 1}" for i, v in enumerate(_extract_col_values(rows, x_idx))]
        if x_idx is not None
        else [f"项目 {i + 1}" for i in range(len(rows))]
    )

    if resolved_type == "story_line":
        series_list: list[dict[str, Any]] = []
        for idx, yc in enumerate(y_cols):
            yi = _col_index(headers, yc)
            assert yi is not None
            vals = _extract_numeric_series(rows, yi)
            clean_vals = [0.0 if not math.isfinite(v) else float(v) for v in vals]
            disp_name = _strip_unit_suffix(yc, unit)
            series_list.append({"name": disp_name, "values": clean_vals, "highlight": idx == 0})
        if not base_title:
            if len(series_list) == 1:
                s0 = series_list[0]
                delta = s0["values"][-1] - s0["values"][0]
                trend_word = "上升" if delta >= 0 else "回落"
                base_title = f"{s0['name']}呈现{trend_word}趋势（{_fmt_num(s0['values'][0], unit)} → {_fmt_num(s0['values'][-1], unit)}）"
            else:
                leader = max(series_list, key=lambda s: s["values"][-1])
                base_title = f"{leader['name']}期末领跑，多指标时序走势对比"
        if not subtitle and x_labels:
            subtitle = f"{x_labels[0]}—{x_labels[-1]} 共 {len(x_labels)} 期变化趋势" + (f"（单位：{unit}）" if unit else "")
        return {
            "type": "story_line",
            "title": base_title,
            "subtitle": subtitle,
            "source": src_text,
            "unit": unit,
            "x": x_labels,
            "series": series_list,
        }

    if resolved_type in ("bar_ranked", "lollipop"):
        yc = y_cols[0]
        yc_disp = _strip_unit_suffix(yc, unit)
        yi = _col_index(headers, yc)
        assert yi is not None
        raw_vals = _extract_numeric_series(rows, yi)
        # 若标签存在重复则按分组取均值
        grouped: dict[str, list[float]] = {}
        for lbl, fv in zip(x_labels, raw_vals):
            if math.isfinite(fv):
                grouped.setdefault(lbl, []).append(float(fv))
        labels_out = list(grouped.keys())
        vals_out = [sum(vs) / len(vs) for vs in grouped.values()]
        if not labels_out:
            raise ValueError(f"指标列 {yc!r} 没有有效数值。")
        top_i = max(range(len(vals_out)), key=lambda i: vals_out[i])
        if not base_title:
            base_title = f"{labels_out[top_i]}在「{yc_disp}」中位居首位（{_fmt_num(vals_out[top_i], unit)}）"
        if not subtitle:
            avg_v = sum(vals_out) / len(vals_out)
            subtitle = f"共 {len(labels_out)} 项对比，整体均值 {_fmt_num(avg_v, unit)}"
        return {
            "type": resolved_type,
            "title": base_title,
            "subtitle": subtitle,
            "source": src_text,
            "unit": unit,
            "labels": labels_out,
            "values": vals_out,
        }

    if resolved_type == "waterfall":
        yc = y_cols[0]
        yc_disp = _strip_unit_suffix(yc, unit)
        yi = _col_index(headers, yc)
        assert yi is not None
        vals = _extract_numeric_series(rows, yi)
        kind_col = extra.get("kind_col")
        ki = _col_index(headers, kind_col) if kind_col else None
        steps: list[dict[str, Any]] = []
        n = len(rows)
        for i in range(n):
            fv = vals[i]
            if not math.isfinite(fv):
                continue
            lbl = x_labels[i]
            kind = _normalize_waterfall_kind(rows[i][ki]) if ki is not None else None
            if kind is None:
                low_lbl = lbl.lower()
                if i == 0 and (fv >= 0 or any(t in low_lbl for t in _WATERFALL_START_TOKENS)):
                    kind = "start"
                elif i == n - 1 and any(t in low_lbl for t in _WATERFALL_TOTAL_TOKENS):
                    kind = "total"
                else:
                    kind = "delta"
            steps.append({"label": lbl, "value": float(fv), "kind": kind})
        if not steps:
            raise ValueError("瀑布图缺少有效步骤数据。")
        if not base_title:
            base_title = f"{yc_disp}变动拆解（{_fmt_num(steps[0]['value'], unit)} → {_fmt_num(steps[-1]['value'], unit)}）"
        if not subtitle:
            pos_sum = sum(s["value"] for s in steps if s["kind"] == "delta" and s["value"] > 0)
            neg_sum = sum(s["value"] for s in steps if s["kind"] == "delta" and s["value"] < 0)
            subtitle = f"正向拉动 +{_fmt_num(pos_sum, unit)}，负向拖累 {_fmt_num(neg_sum, unit)}"
        return {
            "type": "waterfall",
            "title": base_title,
            "subtitle": subtitle,
            "source": src_text,
            "unit": unit,
            "steps": steps,
        }

    if resolved_type == "dumbbell_delta":
        if len(y_cols) < 2:
            raise ValueError("dumbbell_delta 需要至少 2 个数值列。")
        y0_i = _col_index(headers, y_cols[0])
        y1_i = _col_index(headers, y_cols[1])
        assert y0_i is not None and y1_i is not None
        v0 = _extract_numeric_series(rows, y0_i)
        v1 = _extract_numeric_series(rows, y1_i)
        y0_disp = _strip_unit_suffix(y_cols[0], unit)
        y1_disp = _strip_unit_suffix(y_cols[1], unit)
        delta_u = "pp" if unit == "%" else unit
        items: list[dict[str, Any]] = []
        for lbl, a, b in zip(x_labels, v0, v1):
            if math.isfinite(a) and math.isfinite(b):
                items.append({"label": lbl, "before": float(a), "after": float(b)})
        if not items:
            raise ValueError("dumbbell_delta 缺少有效成对数值。")
        best_gain = max(items, key=lambda it: it["after"] - it["before"])
        if not base_title:
            diff = best_gain["after"] - best_gain["before"]
            sign = "+" if diff >= 0 else ""
            base_title = f"{best_gain['label']}增幅领先（{sign}{_fmt_num(diff, delta_u)}）：{y0_disp} vs {y1_disp}"
        if not subtitle:
            subtitle = f"对比 {len(items)} 项指标在「{y0_disp}」与「{y1_disp}」之间的净变化"
        return {
            "type": "dumbbell_delta",
            "title": base_title,
            "subtitle": subtitle,
            "source": src_text,
            "unit": unit,
            "before_label": y0_disp,
            "after_label": y1_disp,
            "items": items,
        }

    if resolved_type == "slope_story":
        if len(y_cols) == 2 and x_col and not any(c["name"] == x_col and c["role"] == "time" for c in inspection["columns"]):
            y0_i = _col_index(headers, y_cols[0])
            y1_i = _col_index(headers, y_cols[1])
            assert y0_i is not None and y1_i is not None
            v0 = _extract_numeric_series(rows, y0_i)
            v1 = _extract_numeric_series(rows, y1_i)
            items = [
                {"label": lbl, "left": float(a), "right": float(b), "highlight": idx == 0}
                for idx, (lbl, a, b) in enumerate(zip(x_labels, v0, v1))
                if math.isfinite(a) and math.isfinite(b)
            ]
            left_p, right_p = _strip_unit_suffix(y_cols[0], unit), _strip_unit_suffix(y_cols[1], unit)
        else:
            items = []
            for idx, yc in enumerate(y_cols):
                yi = _col_index(headers, yc)
                assert yi is not None
                vals = [v for v in _extract_numeric_series(rows, yi) if math.isfinite(v)]
                if len(vals) >= 2:
                    items.append({"label": _strip_unit_suffix(yc, unit), "left": float(vals[0]), "right": float(vals[-1]), "highlight": idx == 0})
            left_p = x_labels[0] if x_labels else "期初"
            right_p = x_labels[-1] if x_labels else "期末"
        if not base_title:
            base_title = f"{left_p} 至 {right_p} 指标斜率对比"
        if not subtitle:
            subtitle = f"共 {len(items)} 项核心序列首末变化"
        return {
            "type": "slope_story",
            "title": base_title,
            "subtitle": subtitle,
            "source": src_text,
            "unit": unit,
            "left_period": left_p,
            "right_period": right_p,
            "items": items,
        }

    if resolved_type == "bump":
        mat: list[list[float]] = []
        for yc in y_cols:
            yi = _col_index(headers, yc)
            assert yi is not None
            mat.append([0.0 if not math.isfinite(v) else float(v) for v in _extract_numeric_series(rows, yi)])
        n_periods = len(x_labels)
        n_series = len(y_cols)
        ranks_by_series: list[list[int]] = [[] for _ in range(n_series)]
        for t in range(n_periods):
            col_vals = [mat[s][t] for s in range(n_series)]
            # 若本身就是 1..n_series 的整数排名则直接沿用，否则按值降序计算排名
            as_ints = [int(round(v)) for v in col_vals]
            if sorted(as_ints) == list(range(1, n_series + 1)) and all(abs(v - round(v)) < 1e-6 for v in col_vals):
                period_ranks = as_ints
            else:
                order = sorted(range(n_series), key=lambda s: col_vals[s], reverse=True)
                period_ranks = [0] * n_series
                for rk, s_idx in enumerate(order, start=1):
                    period_ranks[s_idx] = rk
            for s in range(n_series):
                ranks_by_series[s].append(period_ranks[s])
        series_out = [
            {"name": _strip_unit_suffix(yc, unit), "ranks": ranks_by_series[i], "highlight": i == 0}
            for i, yc in enumerate(y_cols)
        ]
        if not base_title:
            base_title = f"{x_labels[0]}—{x_labels[-1]} 各指标排名演变"
        return {
            "type": "bump",
            "title": base_title,
            "subtitle": subtitle or f"覆盖 {n_series} 项指标与 {n_periods} 个周期",
            "source": src_text,
            "periods": x_labels,
            "series": series_out,
        }

    if resolved_type == "kpi_sparkgrid":
        cards: list[dict[str, Any]] = []
        for yc in y_cols:
            yi = _col_index(headers, yc)
            assert yi is not None
            vals = [float(v) for v in _extract_numeric_series(rows, yi) if math.isfinite(v)]
            if not vals:
                continue
            delta = vals[-1] - vals[0]
            sign = "+" if delta >= 0 else "\u2212"
            cards.append({
                "title": _strip_unit_suffix(yc, unit),
                "value": _fmt_num(vals[-1], unit),
                "delta": f"{sign}{_fmt_num(abs(delta), 'pp' if unit == '%' else unit)}",
                "positive": delta >= 0,
                "trend": vals,
            })
        if not base_title:
            base_title = f"核心指标脉冲看板（共 {len(cards)} 项）"
        return {
            "type": "kpi_sparkgrid",
            "title": base_title,
            "subtitle": subtitle or "各项核心指标最新值与趋势变化",
            "source": src_text,
            "cols": min(2, max(1, len(cards))),
            "cards": cards,
        }

    raise ValueError(f"未实现的商业图表类型：{resolved_type}")


def _build_scientific_spec(
    resolved_type: str,
    headers: list[str],
    rows: list[list[Any]],
    inspection: dict[str, Any],
    *,
    x_col: str | None,
    y_cols: list[str],
    group_col: str | None,
    extra: dict[str, Any],
    title: str,
    unit: str,
) -> dict[str, Any]:
    base_title = title or inspection.get("title") or ""
    cols_by_role = {c["role"]: c["name"] for c in inspection["columns"]}

    if resolved_type == "kaplan_meier":
        time_col = extra.get("time_col") or x_col or cols_by_role.get("survival_time")
        event_col = extra.get("event_col") or (y_cols[0] if y_cols else None) or cols_by_role.get("survival_event")
        if not time_col or not event_col:
            raise ValueError("kaplan_meier 需要生存时间列与二值结局列。")
        ti = _col_index(headers, time_col)
        ei = _col_index(headers, event_col)
        gi = _col_index(headers, group_col) if group_col else None
        assert ti is not None and ei is not None

        grouped_km: dict[str, tuple[list[float], list[int]]] = {}
        default_grp = "全队列" if has_cjk(time_col) else "All Patients"
        for r in rows:
            tv, _ = _parse_numeric_cell(r[ti] if ti < len(r) else None)
            ev = _parse_event_value(r[ei] if ei < len(r) else None)
            if tv is None or tv < 0 or ev is None:
                continue
            gname = _clean_text(r[gi]) if gi is not None and gi < len(r) else default_grp
            if not gname:
                gname = default_grp
            t_list, e_list = grouped_km.setdefault(gname, ([], []))
            t_list.append(float(tv))
            e_list.append(int(ev))

        if not grouped_km:
            raise ValueError("未能从生存数据中提取出有效的 (time, event) 记录。")

        km_groups = [
            {"name": g, "label": g, "times": ts, "events": es}
            for g, (ts, es) in grouped_km.items()
        ]
        total_n = sum(len(g["times"]) for g in km_groups)
        if not base_title:
            base_title = (
                f"Kaplan-Meier 生存分析（{len(km_groups)} 组，N = {total_n}）"
                if any(has_cjk(g["name"]) for g in km_groups) or has_cjk(time_col)
                else f"Kaplan-Meier Survival Analysis ({len(km_groups)} Arms, N = {total_n})"
            )
        return {
            "type": "kaplan_meier",
            "title": base_title,
            "xlabel": time_col,
            "ylabel": "生存概率" if has_cjk(base_title) else "Survival Probability",
            "show_ci": True,
            "show_censored": True,
            "show_risk_table": True,
            "show_median": True,
            "groups": km_groups,
        }

    if resolved_type in ("raincloud", "box", "violin", "bar"):
        g_name = group_col or x_col
        y_name = y_cols[0] if y_cols else None
        if not g_name or not y_name:
            raise ValueError(f"{resolved_type} 需要分组列与数值列。")
        gi = _col_index(headers, g_name)
        yi = _col_index(headers, y_name)
        assert gi is not None and yi is not None

        grouped_vals: dict[str, list[float]] = {}
        for r in rows:
            gv = _clean_text(r[gi] if gi < len(r) else "")
            fv, _ = _parse_numeric_cell(r[yi] if yi < len(r) else None)
            if not gv or fv is None:
                continue
            grouped_vals.setdefault(gv, []).append(float(fv))
        if not grouped_vals:
            raise ValueError(f"未能从 ({g_name}, {y_name}) 提取有效分组数值。")

        groups_payload = [{"label": k, "values": vs} for k, vs in grouped_vals.items()]
        total_n = sum(len(vs) for vs in grouped_vals.values())
        can_stats = len(groups_payload) >= 2 and all(len(g["values"]) >= 2 for g in groups_payload)
        y_clean = _strip_unit_suffix(y_name, unit)
        ylabel = f"{y_clean}（{unit}）" if (unit and has_cjk(y_clean)) else (f"{y_clean} ({unit})" if unit else y_clean)
        if not base_title:
            base_title = f"{y_clean}组间分布与统计检验（{len(groups_payload)} 组，N = {total_n}）"

        spec: dict[str, Any] = {
            "type": resolved_type,
            "title": base_title,
            "xlabel": "",
            "ylabel": ylabel,
            "show_points": True if resolved_type == "raincloud" else False,
        }
        if can_stats:
            spec["stats"] = {
                "method": "auto",
                "pairs": "all",
                "correction": "holm",
                "label_format": "stars",
            }
        if resolved_type == "bar":
            if can_stats:
                spec["raw_groups"] = groups_payload
                spec["error_bar"] = "sd"
            else:
                spec["categories"] = [g["label"] for g in groups_payload]
                spec["series"] = [{"name": y_name, "values": [sum(g["values"]) / len(g["values"]) for g in groups_payload]}]
        else:
            spec["groups"] = groups_payload
        return spec

    if resolved_type == "scatter":
        if not x_col or not y_cols:
            raise ValueError("scatter 需要 x_col 与至少 1 个 y_col。")
        xi = _col_index(headers, x_col)
        yi = _col_index(headers, y_cols[0])
        gi = _col_index(headers, group_col) if group_col else None
        assert xi is not None and yi is not None

        series_map: dict[str, tuple[list[float], list[float]]] = {}
        default_name = f"{y_cols[0]} vs {x_col}"
        for r in rows:
            xv, _ = _parse_numeric_cell(r[xi] if xi < len(r) else None)
            yv, _ = _parse_numeric_cell(r[yi] if yi < len(r) else None)
            if xv is None or yv is None:
                continue
            sname = _clean_text(r[gi]) if gi is not None and gi < len(r) else default_name
            xs, ys = series_map.setdefault(sname or default_name, ([], []))
            xs.append(float(xv))
            ys.append(float(yv))
        if not series_map:
            raise ValueError("scatter 缺少有效 (x, y) 数值对。")
        series_payload = [{"name": name, "x": xs, "y": ys} for name, (xs, ys) in series_map.items()]
        total_n = sum(len(s["x"]) for s in series_payload)
        if not base_title:
            base_title = f"{y_cols[0]} 与 {x_col} 相关性回归分析（N = {total_n}）"
        return {
            "type": "scatter",
            "title": base_title,
            "xlabel": x_col,
            "ylabel": f"{y_cols[0]} ({unit})" if unit and unit not in y_cols[0] else y_cols[0],
            "regression": True,
            "series": series_payload,
        }

    raise ValueError(f"未实现的科研图表类型：{resolved_type}")


def chart_from_data(
    data_path: Path | str,
    out_base: Path | str,
    *,
    mode: str = "auto",
    chart_type: str = "auto",
    style: str = "economist",
    palette_name: str | None = None,
    theme_mode: str = "light",
    x_col: str | None = None,
    y_cols: list[str] | None = None,
    group_col: str | None = None,
    sheet: str | None = None,
    title: str = "",
    subtitle: str = "",
    source: str = "",
    unit: str = "",
    formats: tuple[str, ...] | None = None,
    width: int = 920,
    scale: int = 3,
    dpi: int = 300,
) -> dict[str, Any]:
    """一键从原始 CSV/TSV/XLSX 自动推断并直出商业数据新闻图或科研顶刊图。"""
    raw = _load_tabular_raw(data_path, sheet=sheet)
    inspection = inspect_tabular_data(data_path, sheet=sheet)
    engine, resolved_type, rec = _resolve_engine_and_type(inspection, mode=mode, chart_type=chart_type)

    col_by_name = {c["name"]: c for c in inspection["columns"]}
    num_cols_all = [c["name"] for c in inspection["columns"] if c["role"] == "numeric"]

    eff_x = x_col if x_col is not None else rec.get("x_col")
    eff_y = list(y_cols) if y_cols else list(rec.get("y_cols") or num_cols_all[:1])
    eff_g = group_col if group_col is not None else rec.get("group_col")
    eff_extra = dict(rec.get("extra") or {})

    eff_unit = unit
    if not eff_unit and eff_y:
        eff_unit = str(col_by_name.get(eff_y[0], {}).get("detected_unit") or "")

    out_path = Path(out_base)
    if engine == "editorial":
        spec = _build_editorial_spec(
            resolved_type,
            raw["headers"],
            raw["rows"],
            inspection,
            x_col=eff_x,
            y_cols=eff_y,
            extra=eff_extra,
            title=title,
            subtitle=subtitle,
            source=source,
            unit=eff_unit,
        )
        eff_formats = formats if formats is not None else ("svg", "png", "pdf", "html")
        render_result = viz_editorial.render_editorial_chart(
            spec,
            out_path,
            style=style,
            palette_name=palette_name,
            theme_mode=theme_mode,
            width=width,
            formats=eff_formats,
            scale=scale,
        )
    else:
        spec = _build_scientific_spec(
            resolved_type,
            raw["headers"],
            raw["rows"],
            inspection,
            x_col=eff_x,
            y_cols=eff_y,
            group_col=eff_g,
            extra=eff_extra,
            title=title,
            unit=eff_unit,
        )
        eff_formats = formats if formats is not None else ("png", "svg", "pdf")
        render_result = figure_chart.render_figure(
            spec,
            out_path,
            formats=eff_formats,
            dpi=dpi,
            palette_name=palette_name,
        )

    return {
        "ok": True,
        "engine": engine,
        "chart_type": resolved_type,
        "style": style if engine == "editorial" else None,
        "palette": palette_name or render_result.get("palette"),
        "outputs": render_result.get("outputs", {}),
        "spec": spec,
        "inspection": inspection,
        "render_result": render_result,
    }


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_ooxml_pts(parent: ET.Element | None) -> list[str]:
    if parent is None:
        return []
    pts: list[tuple[int, str]] = []
    for pt in parent.findall(f".//{{{C_NS}}}pt"):
        idx_raw = pt.attrib.get("idx", str(len(pts)))
        try:
            idx = int(idx_raw)
        except ValueError:
            idx = len(pts)
        v_el = pt.find(f"{{{C_NS}}}v")
        pts.append((idx, (v_el.text or "").strip() if v_el is not None else ""))
    pts.sort(key=lambda item: item[0])
    return [val for _, val in pts]


def _extract_embedded_xlsx_data(chart_part: Any, chart_root: ET.Element) -> tuple[list[str], list[dict[str, Any]]]:
    ext = chart_root.find(f".//{{{C_NS}}}externalData")
    if ext is None:
        return [], []
    rid = ext.attrib.get(f"{{{R_NS}}}id")
    if not rid or rid not in chart_part.related_parts:
        return [], []
    emb_part = chart_part.related_parts[rid]
    blob = getattr(emb_part, "blob", None)
    if not blob:
        return [], []
    from openpyxl import load_workbook

    wb = load_workbook(BytesIO(blob), data_only=True)
    try:
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
    finally:
        wb.close()
    if len(rows) < 2 or len(rows[0]) < 2:
        return [], []
    headers = [_clean_text(h) or f"Series {i}" for i, h in enumerate(rows[0][1:], start=1)]
    categories: list[str] = []
    series_vals: list[list[float]] = [[] for _ in headers]
    for r in rows[1:]:
        if all(_is_empty_cell(c) for c in r):
            continue
        categories.append(_clean_text(r[0]))
        for si in range(len(headers)):
            fv, _ = _parse_numeric_cell(r[si + 1] if si + 1 < len(r) else None)
            series_vals[si].append(float(fv) if fv is not None else 0.0)
    series_out = [{"name": headers[i], "values": series_vals[i]} for i in range(len(headers))]
    return categories, series_out


def _parse_chart_xml(chart_part: Any) -> dict[str, Any]:
    root = ET.fromstring(chart_part.blob)
    title_el = root.find(f".//{{{C_NS}}}title")
    title_parts = [
        (t.text or "").strip()
        for t in (title_el.findall(f".//{{{A_NS}}}t") if title_el is not None else [])
        if (t.text or "").strip()
    ]
    title_text = "".join(title_parts)

    plot_area = root.find(f".//{{{C_NS}}}plotArea")
    chart_node: ET.Element | None = None
    raw_chart_type = "unknown"
    if plot_area is not None:
        for child in plot_area:
            lt = _local_tag(child.tag)
            if lt.endswith("Chart"):
                chart_node = child
                raw_chart_type = lt
                break

    categories: list[str] = []
    series_list: list[dict[str, Any]] = []
    if chart_node is not None:
        for si, ser in enumerate(chart_node.findall(f"{{{C_NS}}}ser")):
            tx_el = ser.find(f"{{{C_NS}}}tx")
            ser_name = ""
            if tx_el is not None:
                v_el = tx_el.find(f".//{{{C_NS}}}v")
                if v_el is not None and v_el.text:
                    ser_name = v_el.text.strip()
            if not ser_name:
                ser_name = f"系列 {si + 1}"

            if raw_chart_type == "scatterChart":
                xs_raw = _read_ooxml_pts(ser.find(f"{{{C_NS}}}xVal"))
                ys_raw = _read_ooxml_pts(ser.find(f"{{{C_NS}}}yVal"))
                xs = [v for v in (_parse_numeric_cell(s)[0] for s in xs_raw) if v is not None]
                ys = [v for v in (_parse_numeric_cell(s)[0] for s in ys_raw) if v is not None]
                series_list.append({"name": ser_name, "x": xs, "y": ys, "values": ys})
            else:
                cats = _read_ooxml_pts(ser.find(f"{{{C_NS}}}cat"))
                if cats and not categories:
                    categories = cats
                vals_raw = _read_ooxml_pts(ser.find(f"{{{C_NS}}}val"))
                vals: list[float] = []
                for s in vals_raw:
                    fv, _ = _parse_numeric_cell(s)
                    vals.append(float(fv) if fv is not None else 0.0)
                series_list.append({"name": ser_name, "values": vals})

    # 若 XML 缓存为空，回退解析内嵌 Excel
    if (not series_list or all(not s.get("values") for s in series_list)) and chart_part is not None:
        emb_cats, emb_series = _extract_embedded_xlsx_data(chart_part, root)
        if emb_series:
            categories = emb_cats
            series_list = emb_series

    if not categories and series_list and series_list[0].get("values"):
        categories = [f"项目 {i + 1}" for i in range(len(series_list[0]["values"]))]

    low_raw = raw_chart_type.lower()
    if "line" in low_raw or "area" in low_raw:
        inferred_type = "story_line"
    elif "scatter" in low_raw:
        inferred_type = "scatter"
    elif "bar" in low_raw:
        if len(series_list) <= 1:
            inferred_type = "bar_ranked"
        elif len(series_list) == 2:
            inferred_type = "dumbbell_delta"
        else:
            inferred_type = "story_line"
    else:
        inferred_type = "bar_ranked" if len(series_list) <= 1 else "story_line"

    return {
        "raw_chart_type": raw_chart_type,
        "inferred_type": inferred_type,
        "title": title_text,
        "categories": categories,
        "series": series_list,
    }


def _iter_docx_paragraphs(doc: Any) -> list[tuple[str, Any]]:
    items: list[tuple[str, Any]] = []
    for pi, p in enumerate(doc.paragraphs):
        items.append((f"body:p{pi}", p))
    seen_tcs: set[int] = set()
    for ti, tbl in enumerate(doc.tables):
        for ri, row in enumerate(tbl.rows):
            for ci, cell in enumerate(row.cells):
                tc_id = id(cell._tc)
                if tc_id in seen_tcs:
                    continue
                seen_tcs.add(tc_id)
                for pi, p in enumerate(cell.paragraphs):
                    items.append((f"table{ti}:r{ri}c{ci}:p{pi}", p))
    return items


def extract_docx_charts(src_docx: Path | str) -> list[dict[str, Any]]:
    """扫描存量 Word .docx 中的所有原生 OOXML <c:chart> 并抽取标题、图型与完整数据系列。"""
    from docx import Document

    src = Path(src_docx)
    if not src.is_file():
        raise FileNotFoundError(f"源 DOCX 文件不存在：{src}")
    doc = Document(str(src))
    extracted: list[dict[str, Any]] = []
    chart_idx = 0
    for loc, para in _iter_docx_paragraphs(doc):
        drawings = para._p.findall(f".//{{{W_NS}}}drawing")
        for drawing in drawings:
            chart_el = drawing.find(f".//{{{C_NS}}}chart")
            if chart_el is None:
                continue
            r_id = chart_el.attrib.get(f"{{{R_NS}}}id")
            if not r_id or r_id not in doc.part.related_parts:
                continue
            chart_idx += 1
            chart_part = doc.part.related_parts[r_id]
            parsed = _parse_chart_xml(chart_part)
            extracted.append({
                "chart_index": chart_idx,
                "r_id": r_id,
                "chart_part": str(getattr(chart_part, "partname", "")),
                "location": loc,
                **parsed,
            })
    return extracted


def _build_spec_from_ooxml_chart(
    info: dict[str, Any],
    *,
    chart_type_override: str = "auto",
    source: str = "",
) -> tuple[str, dict[str, Any]]:
    inferred = info["inferred_type"] if chart_type_override == "auto" else chart_type_override.strip().lower()
    title = info.get("title") or f"图表 {info['chart_index']}"
    title_unit = _extract_unit_from_header(title)
    cats: list[str] = list(info.get("categories") or [])
    series: list[dict[str, Any]] = list(info.get("series") or [])
    src_text = source or "原文档嵌入式图表无损升级"

    if inferred == "scatter":
        return "scientific", {
            "type": "scatter",
            "title": title,
            "regression": True,
            "series": [
                {"name": _strip_unit_suffix(s["name"], title_unit), "x": s.get("x", []), "y": s.get("y", s.get("values", []))}
                for s in series
            ],
        }

    if inferred == "dumbbell_delta" and len(series) >= 2:
        s0, s1 = series[0], series[1]
        n = min(len(cats), len(s0["values"]), len(s1["values"]))
        n0 = _strip_unit_suffix(s0["name"], title_unit)
        n1 = _strip_unit_suffix(s1["name"], title_unit)
        items = [
            {"label": cats[i], "before": float(s0["values"][i]), "after": float(s1["values"][i])}
            for i in range(n)
        ]
        return "editorial", {
            "type": "dumbbell_delta",
            "title": title,
            "subtitle": f"{n0} vs {n1} 对比（共 {n} 项）",
            "source": src_text,
            "unit": title_unit,
            "before_label": n0,
            "after_label": n1,
            "items": items,
        }

    if inferred in ("bar_ranked", "lollipop") and series:
        s0 = series[0]
        n = min(len(cats), len(s0["values"]))
        n0 = _strip_unit_suffix(s0["name"], title_unit)
        return "editorial", {
            "type": inferred,
            "title": title,
            "subtitle": f"{n0}（共 {n} 项对比）",
            "source": src_text,
            "unit": title_unit,
            "labels": cats[:n],
            "values": [float(v) for v in s0["values"][:n]],
        }

    # 默认 story_line
    return "editorial", {
        "type": "story_line",
        "title": title,
        "subtitle": f"共 {len(series)} 个系列 · {len(cats)} 个数据节点",
        "source": src_text,
        "unit": title_unit,
        "x": cats,
        "series": [
            {"name": _strip_unit_suffix(s["name"], title_unit), "values": [float(v) for v in s["values"]], "highlight": idx == 0}
            for idx, s in enumerate(series)
        ],
    }


def upgrade_docx_charts(
    src_docx: Path | str,
    out_docx: Path | str,
    *,
    data_map: dict[int, Path | str] | None = None,
    style: str = "economist",
    palette_name: str | None = None,
    theme_mode: str = "light",
    width_cm: float = 15.0,
    width_px: int = 760,
    scale: int = 3,
    chart_type: str = "auto",
    source: str = "",
    assets_dir: Path | str | None = None,
) -> dict[str, Any]:
    """将存量 Word .docx 中的原生 OOXML <c:chart> 无损原位替换为 300 DPI 高清商业/科研图。"""
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.shared import Cm

    src = Path(src_docx)
    out = Path(out_docx)
    if not src.is_file():
        raise FileNotFoundError(f"源 DOCX 文件不存在：{src}")
    if src.resolve() == out.resolve():
        raise ValueError("输出路径不能与源 DOCX 相同，请指定新的 --out 路径以保护原稿。")

    doc = Document(str(src))
    normalized_map: dict[int, Path] = {int(k): Path(v) for k, v in (data_map or {}).items()}

    save_assets = assets_dir is not None
    tmp_ctx = None if save_assets else tempfile.TemporaryDirectory()
    work_dir = Path(assets_dir) if save_assets else Path(tmp_ctx.name)
    work_dir.mkdir(parents=True, exist_ok=True)

    upgraded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    chart_idx = 0

    try:
        for loc, para in _iter_docx_paragraphs(doc):
            drawings = list(para._p.findall(f".//{{{W_NS}}}drawing"))
            for drawing in drawings:
                chart_el = drawing.find(f".//{{{C_NS}}}chart")
                if chart_el is None:
                    continue
                r_id = chart_el.attrib.get(f"{{{R_NS}}}id")
                if not r_id or r_id not in doc.part.related_parts:
                    continue
                chart_idx += 1
                chart_part = doc.part.related_parts[r_id]
                parsed = _parse_chart_xml(chart_part)
                info = {
                    "chart_index": chart_idx,
                    "r_id": r_id,
                    "chart_part": str(getattr(chart_part, "partname", "")),
                    "location": loc,
                    **parsed,
                }

                asset_base = work_dir / f"chart_{chart_idx:02d}"
                target_formats = ("png", "svg") if save_assets else ("png",)

                if chart_idx in normalized_map:
                    res = chart_from_data(
                        normalized_map[chart_idx],
                        asset_base,
                        style=style,
                        palette_name=palette_name,
                        theme_mode=theme_mode,
                        chart_type=chart_type,
                        source=source,
                        width=width_px,
                        scale=scale,
                        formats=target_formats,
                    )
                    png_path = Path(res["outputs"]["png"])
                    used_engine = res["engine"]
                    used_type = res["chart_type"]
                    used_outputs = res["outputs"]
                else:
                    if not info["series"]:
                        skipped.append({"chart_index": chart_idx, "reason": "未能解析出有效系列数据"})
                        continue
                    eng, spec = _build_spec_from_ooxml_chart(
                        info,
                        chart_type_override=chart_type,
                        source=source,
                    )
                    if eng == "editorial":
                        r_res = viz_editorial.render_editorial_chart(
                            spec,
                            asset_base,
                            style=style,
                            palette_name=palette_name,
                            theme_mode=theme_mode,
                            width=width_px,
                            formats=target_formats,
                            scale=scale,
                        )
                    else:
                        r_res = figure_chart.render_figure(
                            spec,
                            asset_base,
                            formats=target_formats,
                            dpi=300,
                            palette_name=palette_name,
                        )
                    png_path = Path(r_res["outputs"]["png"])
                    used_engine = eng
                    used_type = spec["type"]
                    used_outputs = r_res["outputs"]

                # 精准移除当前 <w:drawing> 并在原位插入高清图，严禁影响同段其他文字
                parent_r = drawing.getparent()
                if parent_r is not None:
                    parent_r.remove(drawing)

                pic_run = para.add_run()
                pic_run.add_picture(str(png_path), width=Cm(float(width_cm)))
                if parent_r is not None and parent_r.getparent() is para._p:
                    parent_r.addnext(pic_run._r)
                    # 若原 run 已完全清空则移除空壳，保留任何含文本或其他内容的 run
                    if len(parent_r) == 0:
                        para._p.remove(parent_r)

                if not para.text.strip():
                    para.alignment = WD_ALIGN_PARAGRAPH.CENTER

                upgraded.append({
                    "chart_index": chart_idx,
                    "location": loc,
                    "title": info["title"],
                    "raw_chart_type": info["raw_chart_type"],
                    "engine": used_engine,
                    "chart_type": used_type,
                    "data_override": str(normalized_map[chart_idx]) if chart_idx in normalized_map else None,
                    "assets": used_outputs if save_assets else {},
                })

        out.parent.mkdir(parents=True, exist_ok=True)
        doc.save(str(out))
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()

    return {
        "ok": True,
        "src_docx": str(src),
        "out_docx": str(out),
        "charts_found": chart_idx,
        "charts_upgraded": len(upgraded),
        "upgraded": upgraded,
        "skipped": skipped,
    }


_PKG_REL_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_MAIN_SS_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_CELL_REF_RE = re.compile(r"\$?([A-Za-z]{1,3})\$?(\d+)")


def _norm_zip_target(base_dir: str, target: str) -> str:
    tgt = str(target or "").replace("\\", "/")
    if tgt.startswith("/"):
        return tgt.lstrip("/")
    parts = [p for p in f"{base_dir}/{tgt}".split("/") if p and p != "."]
    stack: list[str] = []
    for p in parts:
        if p == "..":
            if stack:
                stack.pop()
        else:
            stack.append(p)
    return "/".join(stack)


def _read_zip_rels(zf: zipfile.ZipFile, rels_path: str) -> dict[str, tuple[str, str]]:
    if rels_path not in zf.namelist():
        return {}
    root = ET.fromstring(zf.read(rels_path))
    out: dict[str, tuple[str, str]] = {}
    for rel in root.findall(f"{{{_PKG_REL_NS}}}Relationship"):
        rid = rel.attrib.get("Id", "")
        rtype = rel.attrib.get("Type", "")
        target = rel.attrib.get("Target", "")
        if rid and target:
            out[rid] = (rtype, target)
    return out


def _eval_simple_excel_formula(
    formula: str,
    ws_val: Any,
    ws_raw: Any,
    _depth: int = 0,
) -> float | None:
    """对 openpyxl 编程生成且尚未被 Excel 缓存求值的简单公式进行安全数值回退求值。"""
    if _depth > 6:
        return None
    expr = str(formula or "").strip()
    if not expr.startswith("="):
        return None
    body = expr[1:].strip()

    from openpyxl.utils import column_index_from_string

    def _cell_num(col_letters: str, row_num: int) -> float:
        ci = column_index_from_string(col_letters.upper())
        v = ws_val.cell(row=row_num, column=ci).value
        if v is None:
            raw_v = ws_raw.cell(row=row_num, column=ci).value
            if isinstance(raw_v, str) and raw_v.strip().startswith("="):
                ev = _eval_simple_excel_formula(raw_v, ws_val, ws_raw, _depth + 1)
                return float(ev) if ev is not None else 0.0
            v = raw_v
        fv, _ = _parse_numeric_cell(v)
        return float(fv) if fv is not None else 0.0

    m_agg = re.fullmatch(
        r"(?i)(SUM|AVERAGE|AVG|MIN|MAX)\(\s*\$?([A-Za-z]{1,3})\$?(\d+)\s*:\s*\$?([A-Za-z]{1,3})\$?(\d+)\s*\)",
        body,
    )
    if m_agg:
        fn = m_agg.group(1).upper()
        c1 = column_index_from_string(m_agg.group(2).upper())
        r1 = int(m_agg.group(3))
        c2 = column_index_from_string(m_agg.group(4).upper())
        r2 = int(m_agg.group(5))
        vals = [
            _cell_num(
                f"{chr(64 + c)}" if c <= 26 else m_agg.group(2).upper(),
                r,
            )
            for r in range(min(r1, r2), max(r1, r2) + 1)
            for c in range(min(c1, c2), max(c1, c2) + 1)
        ]
        if not vals:
            return 0.0
        if fn == "SUM":
            return float(sum(vals))
        if fn in ("AVERAGE", "AVG"):
            return float(sum(vals) / len(vals))
        if fn == "MIN":
            return float(min(vals))
        if fn == "MAX":
            return float(max(vals))

    # 简单四则运算表达式（仅允许单元格引用、数字、+-*/()）
    replaced = _CELL_REF_RE.sub(
        lambda m: repr(_cell_num(m.group(1), int(m.group(2)))),
        body,
    )
    if re.fullmatch(r"[0-9eE.+\-*/()\s]+", replaced):
        try:
            res = eval(replaced, {"__builtins__": {}}, {})  # noqa: S307
            if isinstance(res, (int, float)) and math.isfinite(float(res)):
                return float(res)
        except Exception:
            return None
    return None


def _resolve_excel_formula_values(
    formula: str,
    wb_val: Any,
    wb_raw: Any,
    *,
    default_sheet: str = "",
) -> list[Any]:
    """解析 Excel 图表引用公式（如 '表名'!$A$2:$A$6 或 Sheet1!$B$2:$B$6）并读取真实单元格值。"""
    f = str(formula or "").strip()
    if not f:
        return []
    if "!" in f:
        sheet_part, ref_part = f.rsplit("!", 1)
        sheet_part = sheet_part.strip()
        if sheet_part.startswith("'") and sheet_part.endswith("'"):
            sheet_name = sheet_part[1:-1].replace("''", "'")
        else:
            sheet_name = sheet_part
    else:
        sheet_name = default_sheet
        ref_part = f

    if not sheet_name or sheet_name not in wb_val.sheetnames:
        return []

    from openpyxl.utils import range_boundaries

    clean_ref = ref_part.replace("$", "").strip()
    if ":" not in clean_ref:
        clean_ref = f"{clean_ref}:{clean_ref}"
    try:
        min_col, min_row, max_col, max_row = range_boundaries(clean_ref)
    except Exception:
        return []

    ws_val = wb_val[sheet_name]
    ws_raw = wb_raw[sheet_name]
    values: list[Any] = []
    for r in range(min_row, max_row + 1):
        for c in range(min_col, max_col + 1):
            v = ws_val.cell(row=r, column=c).value
            if v is None:
                raw_v = ws_raw.cell(row=r, column=c).value
                if isinstance(raw_v, str) and raw_v.strip().startswith("="):
                    ev = _eval_simple_excel_formula(raw_v, ws_val, ws_raw)
                    v = ev if ev is not None else raw_v
                else:
                    v = raw_v
            values.append(v)
    return values


def _extract_chart_ref_formula(parent: ET.Element | None) -> str:
    if parent is None:
        return ""
    f_el = parent.find(f".//{{{C_NS}}}f")
    return (f_el.text or "").strip() if f_el is not None else ""


def _parse_xlsx_chart_xml(
    chart_blob: bytes,
    wb_val: Any,
    wb_raw: Any,
    *,
    default_sheet: str = "",
) -> dict[str, Any]:
    root = ET.fromstring(chart_blob)
    title_text = ""
    title_el = root.find(f".//{{{C_NS}}}title")
    if title_el is not None:
        title_parts = [
            (t.text or "").strip()
            for t in title_el.findall(f".//{{{A_NS}}}t")
            if (t.text or "").strip()
        ]
        title_text = "".join(title_parts)
        if not title_text:
            t_formula = _extract_chart_ref_formula(title_el)
            if t_formula:
                t_vals = _resolve_excel_formula_values(t_formula, wb_val, wb_raw, default_sheet=default_sheet)
                title_text = " ".join(_clean_text(v) for v in t_vals if not _is_empty_cell(v))
        if not title_text:
            v_el = title_el.find(f".//{{{C_NS}}}v")
            if v_el is not None and v_el.text:
                title_text = v_el.text.strip()

    plot_area = root.find(f".//{{{C_NS}}}plotArea")
    chart_node: ET.Element | None = None
    raw_chart_type = "unknown"
    if plot_area is not None:
        for child in plot_area:
            lt = _local_tag(child.tag)
            if lt.endswith("Chart"):
                chart_node = child
                raw_chart_type = lt
                break

    categories: list[str] = []
    series_list: list[dict[str, Any]] = []
    if chart_node is not None:
        for si, ser in enumerate(chart_node.findall(f"{{{C_NS}}}ser")):
            tx_el = ser.find(f"{{{C_NS}}}tx")
            ser_name = ""
            if tx_el is not None:
                tx_formula = _extract_chart_ref_formula(tx_el)
                if tx_formula:
                    tx_vals = _resolve_excel_formula_values(tx_formula, wb_val, wb_raw, default_sheet=default_sheet)
                    ser_name = " ".join(_clean_text(v) for v in tx_vals if not _is_empty_cell(v))
                if not ser_name:
                    v_el = tx_el.find(f".//{{{C_NS}}}v")
                    if v_el is not None and v_el.text:
                        ser_name = v_el.text.strip()
            if not ser_name:
                ser_name = f"系列 {si + 1}"

            if raw_chart_type == "scatterChart":
                x_el = ser.find(f"{{{C_NS}}}xVal")
                y_el = ser.find(f"{{{C_NS}}}yVal")
                x_f = _extract_chart_ref_formula(x_el)
                y_f = _extract_chart_ref_formula(y_el)
                xs_src = _resolve_excel_formula_values(x_f, wb_val, wb_raw, default_sheet=default_sheet) if x_f else []
                ys_src = _resolve_excel_formula_values(y_f, wb_val, wb_raw, default_sheet=default_sheet) if y_f else []
                if not xs_src:
                    xs_src = _read_ooxml_pts(x_el)
                if not ys_src:
                    ys_src = _read_ooxml_pts(y_el)
                xs = [float(v) for v in (_parse_numeric_cell(s)[0] for s in xs_src) if v is not None]
                ys = [float(v) for v in (_parse_numeric_cell(s)[0] for s in ys_src) if v is not None]
                series_list.append({"name": ser_name, "x": xs, "y": ys, "values": ys})
            else:
                cat_el = ser.find(f"{{{C_NS}}}cat")
                val_el = ser.find(f"{{{C_NS}}}val")
                cat_f = _extract_chart_ref_formula(cat_el)
                val_f = _extract_chart_ref_formula(val_el)
                cat_src = _resolve_excel_formula_values(cat_f, wb_val, wb_raw, default_sheet=default_sheet) if cat_f else []
                if not cat_src:
                    cat_src = _read_ooxml_pts(cat_el)
                cats = [_clean_text(v) for v in cat_src]
                if cats and not categories:
                    categories = cats

                val_src = _resolve_excel_formula_values(val_f, wb_val, wb_raw, default_sheet=default_sheet) if val_f else []
                if not val_src:
                    val_src = _read_ooxml_pts(val_el)
                vals: list[float] = []
                for s in val_src:
                    fv, _ = _parse_numeric_cell(s)
                    vals.append(float(fv) if fv is not None else 0.0)
                series_list.append({"name": ser_name, "values": vals})

    if not categories and series_list and series_list[0].get("values"):
        categories = [f"项目 {i + 1}" for i in range(len(series_list[0]["values"]))]

    low_raw = raw_chart_type.lower()
    if "line" in low_raw or "area" in low_raw:
        inferred_type = "story_line"
    elif "scatter" in low_raw:
        inferred_type = "scatter"
    elif "bar" in low_raw:
        if len(series_list) <= 1:
            inferred_type = "bar_ranked"
        elif len(series_list) == 2:
            inferred_type = "dumbbell_delta"
        else:
            inferred_type = "story_line"
    else:
        inferred_type = "bar_ranked" if len(series_list) <= 1 else "story_line"

    return {
        "raw_chart_type": raw_chart_type,
        "inferred_type": inferred_type,
        "title": title_text,
        "categories": categories,
        "series": series_list,
    }


def extract_xlsx_charts(src_xlsx: Path | str) -> list[dict[str, Any]]:
    """扫描存量 Excel .xlsx 中的全部原生图表，通过 sheet->drawing->chart 关系链精准定位并从单元格引用抽取真值。"""
    from openpyxl import load_workbook

    src = Path(src_xlsx)
    if not src.is_file():
        raise FileNotFoundError(f"源 XLSX 文件不存在：{src}")

    wb_val = load_workbook(str(src), data_only=True)
    wb_raw = load_workbook(str(src), data_only=False)
    extracted: list[dict[str, Any]] = []
    seen_charts: set[str] = set()

    try:
        with zipfile.ZipFile(str(src), "r") as zf:
            names_set = set(zf.namelist())
            wb_rels = _read_zip_rels(zf, "xl/_rels/workbook.xml.rels")
            sheet_entries: list[tuple[str, str]] = []

            if "xl/workbook.xml" in names_set:
                wb_xml = ET.fromstring(zf.read("xl/workbook.xml"))
                for sh in wb_xml.findall(f".//{{{_MAIN_SS_NS}}}sheet"):
                    sname = sh.attrib.get("name", "")
                    rid = sh.attrib.get(f"{{{R_NS}}}id", "")
                    if rid in wb_rels:
                        _, tgt = wb_rels[rid]
                        sheet_entries.append((sname, _norm_zip_target("xl", tgt)))

            chart_pairs: list[tuple[str, str]] = []
            for sname, spath in sheet_entries:
                s_dir, s_file = spath.rsplit("/", 1) if "/" in spath else ("", spath)
                s_rels = _read_zip_rels(zf, f"{s_dir}/_rels/{s_file}.rels")
                for _, (rtype, tgt) in s_rels.items():
                    if not rtype.endswith("/drawing"):
                        continue
                    dpath = _norm_zip_target(s_dir, tgt)
                    d_dir, d_file = dpath.rsplit("/", 1) if "/" in dpath else ("", dpath)
                    d_rels = _read_zip_rels(zf, f"{d_dir}/_rels/{d_file}.rels")
                    for _, (crtype, ctgt) in d_rels.items():
                        if not crtype.endswith("/chart"):
                            continue
                        cpath = _norm_zip_target(d_dir, ctgt)
                        if cpath in names_set and cpath not in seen_charts:
                            seen_charts.add(cpath)
                            chart_pairs.append((sname, cpath))

            # 兜底扫描未通过关系链挂接的 xl/charts/chart*.xml
            default_sh = wb_val.sheetnames[0] if wb_val.sheetnames else ""
            for name in sorted(names_set):
                if re.fullmatch(r"xl/charts/chart\d+\.xml", name) and name not in seen_charts:
                    seen_charts.add(name)
                    chart_pairs.append((default_sh, name))

            for idx, (sname, cpath) in enumerate(chart_pairs, start=1):
                parsed = _parse_xlsx_chart_xml(
                    zf.read(cpath),
                    wb_val,
                    wb_raw,
                    default_sheet=sname,
                )
                extracted.append({
                    "chart_index": idx,
                    "sheet_name": sname,
                    "chart_part": cpath,
                    **parsed,
                })
    finally:
        wb_val.close()
        wb_raw.close()

    return extracted


def upgrade_xlsx_charts(
    src_xlsx: Path | str,
    out_xlsx: Path | str,
    *,
    style: str = "economist",
    palette_name: str | None = None,
    theme_mode: str = "light",
    mode: str = "sheet",
    strip_legacy_charts: bool = True,
    width_px: int = 820,
    scale: int = 3,
    display_width_px: int = 660,
    chart_type: str = "auto",
    source: str = "",
    assets_dir: Path | str | None = None,
) -> dict[str, Any]:
    """将存量 Excel .xlsx 中的原生丑图无损升级为 300 DPI 出版级图表，完整保留全部原始数据与公式。"""
    from openpyxl import load_workbook
    from openpyxl.drawing.image import Image as XLImage
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from PIL import Image as PILImage

    src = Path(src_xlsx)
    out = Path(out_xlsx)
    if not src.is_file():
        raise FileNotFoundError(f"源 XLSX 文件不存在：{src}")
    if src.resolve() == out.resolve():
        raise ValueError("输出路径不能与源 XLSX 相同，请指定新的 --out 路径以保护原稿。")
    mode_norm = str(mode or "sheet").strip().lower()
    if mode_norm not in ("sheet", "inplace"):
        raise ValueError(f"不支持的 mode 参数：{mode!r}（可选 sheet | inplace）")

    extracted = extract_xlsx_charts(src)
    wb = load_workbook(str(src))

    save_assets = assets_dir is not None
    tmp_ctx = None if save_assets else tempfile.TemporaryDirectory()
    work_dir = Path(assets_dir) if save_assets else Path(tmp_ctx.name)
    work_dir.mkdir(parents=True, exist_ok=True)

    upgraded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    upgraded_sheets: set[str] = set()
    rendered_items: list[tuple[dict[str, Any], Path, int, int, str, str, dict[str, Any]]] = []

    try:
        for info in extracted:
            chart_idx = int(info["chart_index"])
            if not info.get("series"):
                skipped.append({"chart_index": chart_idx, "sheet_name": info.get("sheet_name"), "reason": "未能解析出有效系列数据"})
                continue

            asset_base = work_dir / f"chart_{chart_idx:02d}"
            target_formats = ("png", "svg") if save_assets else ("png",)
            eng, spec = _build_spec_from_ooxml_chart(
                info,
                chart_type_override=chart_type,
                source=source or f"来源：{src.name}（{info.get('sheet_name') or '工作表'}）",
            )
            if eng == "editorial":
                r_res = viz_editorial.render_editorial_chart(
                    spec,
                    asset_base,
                    style=style,
                    palette_name=palette_name,
                    theme_mode=theme_mode,
                    width=width_px,
                    formats=target_formats,
                    scale=scale,
                )
            else:
                r_res = figure_chart.render_figure(
                    spec,
                    asset_base,
                    formats=target_formats,
                    dpi=300,
                    palette_name=palette_name,
                )

            png_path = Path(r_res["outputs"]["png"])
            with PILImage.open(png_path) as im:
                iw, ih = im.size
            disp_w = int(display_width_px)
            disp_h = max(120, int(round(disp_w * ih / max(1, iw))))

            rendered_items.append((info, png_path, disp_w, disp_h, eng, spec["type"], r_res["outputs"]))
            if info.get("sheet_name"):
                upgraded_sheets.add(str(info["sheet_name"]))

        if strip_legacy_charts:
            for sname in upgraded_sheets:
                if sname in wb.sheetnames:
                    wb[sname]._charts.clear()

        if mode_norm == "sheet":
            gallery_name = "出版级图表"
            if gallery_name in wb.sheetnames:
                del wb[gallery_name]
            ws_gal = wb.create_sheet(title=gallery_name)
            ws_gal.views.sheetView[0].showGridLines = False
            ws_gal.column_dimensions["A"].width = 4
            ws_gal.column_dimensions["B"].width = 96
            ws_gal["B1"] = f"出版级高清图表汇总（共 {len(rendered_items)} 张）"
            ws_gal["B1"].font = Font(name="Microsoft YaHei", size=14, bold=True)
            ws_gal["B1"].alignment = Alignment(vertical="center")
            style_labels = {
                "ft": "Financial Times 出版风格",
                "economist": "The Economist 出版风格",
                "mckinsey": "McKinsey 咨询风格",
                "editorial": "OKLCH 编辑出版风格",
            }
            style_disp = style_labels.get(str(style).lower(), str(style))
            ws_gal["B2"] = f"源文件：{src.name} · 视觉风格：{style_disp} · 300 DPI 无损升级"
            ws_gal["B2"].font = Font(name="Microsoft YaHei", size=10, color="595959")
            ws_gal.row_dimensions[1].height = 28
            ws_gal.row_dimensions[2].height = 20
            ws_gal.page_setup.fitToWidth = 1
            ws_gal.page_setup.fitToHeight = 0
            ws_gal.sheet_properties.pageSetUpPr.fitToPage = True

            cur_row = 4
            for info, png_path, disp_w, disp_h, eng, used_type, used_outputs in rendered_items:
                anchor_cell = f"B{cur_row}"
                xl_img = XLImage(str(png_path))
                xl_img.width = disp_w
                xl_img.height = disp_h
                ws_gal.add_image(xl_img, anchor_cell)
                upgraded.append({
                    "chart_index": info["chart_index"],
                    "sheet_name": info["sheet_name"],
                    "target_sheet": gallery_name,
                    "anchor": anchor_cell,
                    "title": info["title"],
                    "raw_chart_type": info["raw_chart_type"],
                    "engine": eng,
                    "chart_type": used_type,
                    "assets": used_outputs if save_assets else {},
                })
                cur_row += max(18, int(math.ceil(disp_h / 19.0)) + 3)
        else:
            sheet_next_row: dict[str, int] = {}
            for info, png_path, disp_w, disp_h, eng, used_type, used_outputs in rendered_items:
                sname = info["sheet_name"] if info["sheet_name"] in wb.sheetnames else wb.active.title
                ws_t = wb[sname]
                anchor_col_idx = max(ws_t.max_column + 2, 4)
                anchor_col = get_column_letter(anchor_col_idx)
                cur_row = sheet_next_row.get(sname, 2)
                anchor_cell = f"{anchor_col}{cur_row}"
                xl_img = XLImage(str(png_path))
                xl_img.width = disp_w
                xl_img.height = disp_h
                ws_t.add_image(xl_img, anchor_cell)
                upgraded.append({
                    "chart_index": info["chart_index"],
                    "sheet_name": info["sheet_name"],
                    "target_sheet": sname,
                    "anchor": anchor_cell,
                    "title": info["title"],
                    "raw_chart_type": info["raw_chart_type"],
                    "engine": eng,
                    "chart_type": used_type,
                    "assets": used_outputs if save_assets else {},
                })
                sheet_next_row[sname] = cur_row + max(18, int(math.ceil(disp_h / 19.0)) + 3)

        out.parent.mkdir(parents=True, exist_ok=True)
        wb.save(str(out))
        wb.close()
    finally:
        if tmp_ctx is not None:
            tmp_ctx.cleanup()

    return {
        "ok": True,
        "src_xlsx": str(src),
        "out_xlsx": str(out),
        "mode": mode_norm,
        "charts_found": len(extracted),
        "charts_upgraded": len(upgraded),
        "upgraded": upgraded,
        "skipped": skipped,
    }


def _parse_data_map_arg(raw: str | None) -> dict[int, Path]:
    if not raw or not raw.strip():
        return {}
    mapping: dict[int, Path] = {}
    for token in raw.split(","):
        token = token.strip()
        if not token:
            continue
        if "=" not in token:
            raise ValueError(f"--data-map 格式错误：{token!r}，应为 1=a.csv,2=b.xlsx")
        k_str, v_str = token.split("=", 1)
        mapping[int(k_str.strip())] = Path(v_str.strip())
    return mapping


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design v5.3.0 原始表格智能推断出图（商业/科研双引擎）与存量 Word OOXML 丑图无损高清替换"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="智能读取 CSV/TSV/XLSX 并输出列语义与 Top-3 推荐图型")
    p_ins.add_argument("data_path", type=Path, help="输入 CSV/TSV/XLSX 文件路径")
    p_ins.add_argument("--sheet", default=None, help="可选：Excel 工作表名称")
    p_ins.add_argument("--json", action="store_true", help="输出标准 JSON")

    p_ren = sub.add_parser("render", help="一键从原始表格直出顶刊/数据新闻图")
    p_ren.add_argument("data_path", type=Path, help="输入 CSV/TSV/XLSX 文件路径")
    p_ren.add_argument("--out", required=True, type=Path, help="输出文件基路径（不含扩展名）")
    p_ren.add_argument("--mode", default="auto", choices=["auto", "editorial", "scientific"])
    p_ren.add_argument("--type", dest="chart_type", default="auto", help="图型（auto 或具体图型名）")
    p_ren.add_argument("--style", default="economist", choices=["ft", "economist", "mckinsey", "editorial"])
    p_ren.add_argument("--palette", default=None, help="可选：覆盖色板名")
    p_ren.add_argument("--theme-mode", default="light", choices=["light", "dark"])
    p_ren.add_argument("--x-col", default=None)
    p_ren.add_argument("--y-cols", default=None, help="逗号分隔的数值列名")
    p_ren.add_argument("--group-col", default=None)
    p_ren.add_argument("--sheet", default=None)
    p_ren.add_argument("--title", default="")
    p_ren.add_argument("--subtitle", default="")
    p_ren.add_argument("--source", default="")
    p_ren.add_argument("--unit", default="")
    p_ren.add_argument("--formats", default=None, help="逗号分隔格式，如 svg,png,pdf,html")
    p_ren.add_argument("--width", type=int, default=920)
    p_ren.add_argument("--scale", type=int, default=3)
    p_ren.add_argument("--dpi", type=int, default=300)
    p_ren.add_argument("--json", action="store_true")

    p_up = sub.add_parser("upgrade-docx", help="存量 Word .docx 原生 OOXML 图表无损高清替换")
    p_up.add_argument("src_docx", type=Path, help="源 .docx 文件路径")
    p_up.add_argument("--out", required=True, type=Path, help="输出新 .docx 路径（禁止与源文件相同）")
    p_up.add_argument("--style", default="economist", choices=["ft", "economist", "mckinsey", "editorial"])
    p_up.add_argument("--palette", default=None)
    p_up.add_argument("--theme-mode", default="light", choices=["light", "dark"])
    p_up.add_argument("--width-cm", type=float, default=15.0)
    p_up.add_argument("--width-px", type=int, default=760)
    p_up.add_argument("--scale", type=int, default=3)
    p_up.add_argument("--type", dest="chart_type", default="auto")
    p_up.add_argument("--data-map", default=None, help="覆盖指定图表编号的数据文件，如 1=a.csv,2=b.xlsx")
    p_up.add_argument("--assets-dir", type=Path, default=None, help="可选：同步留存高清 PNG 与 SVG 资产目录")
    p_up.add_argument("--source", default="")
    p_up.add_argument("--json", action="store_true")

    p_ux = sub.add_parser("upgrade-xlsx", help="存量 Excel .xlsx 原生图表无损升级为 300 DPI 出版级高清图")
    p_ux.add_argument("src_xlsx", type=Path, help="源 .xlsx 文件路径")
    p_ux.add_argument("--out", required=True, type=Path, help="输出新 .xlsx 路径（禁止与源文件相同）")
    p_ux.add_argument("--style", default="economist", choices=["ft", "economist", "mckinsey", "editorial"])
    p_ux.add_argument("--palette", default=None)
    p_ux.add_argument("--theme-mode", default="light", choices=["light", "dark"])
    p_ux.add_argument("--mode", default="sheet", choices=["sheet", "inplace"])
    p_ux.add_argument("--keep-legacy", action="store_true", help="保留原工作表中的旧原生图表")
    p_ux.add_argument("--width-px", type=int, default=820)
    p_ux.add_argument("--scale", type=int, default=3)
    p_ux.add_argument("--display-width-px", type=int, default=660)
    p_ux.add_argument("--type", dest="chart_type", default="auto")
    p_ux.add_argument("--assets-dir", type=Path, default=None, help="可选：同步留存高清 PNG 与 SVG 资产目录")
    p_ux.add_argument("--source", default="")
    p_ux.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "inspect":
        res = inspect_tabular_data(args.data_path, sheet=args.sheet)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"文件：{res['path']}（{res['row_count']} 行 × {res['col_count']} 列）")
            for idx, r in enumerate(res["recommendations"], start=1):
                print(f"  Top-{idx}: [{r['engine']}] {r['chart_type']} (score={r['score']}) — {r['reason']}")
        return 0

    if args.cmd == "render":
        y_list = [s.strip() for s in args.y_cols.split(",") if s.strip()] if args.y_cols else None
        fmts = tuple(s.strip() for s in args.formats.split(",") if s.strip()) if args.formats else None
        res = chart_from_data(
            args.data_path,
            args.out,
            mode=args.mode,
            chart_type=args.chart_type,
            style=args.style,
            palette_name=args.palette,
            theme_mode=args.theme_mode,
            x_col=args.x_col,
            y_cols=y_list,
            group_col=args.group_col,
            sheet=args.sheet,
            title=args.title,
            subtitle=args.subtitle,
            source=args.source,
            unit=args.unit,
            formats=fmts,
            width=args.width,
            scale=args.scale,
            dpi=args.dpi,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"已生成 [{res['engine']}/{res['chart_type']}]：{res['outputs']}")
        return 0

    if args.cmd == "upgrade-docx":
        dmap = _parse_data_map_arg(args.data_map)
        res = upgrade_docx_charts(
            args.src_docx,
            args.out,
            data_map=dmap,
            style=args.style,
            palette_name=args.palette,
            theme_mode=args.theme_mode,
            width_cm=args.width_cm,
            width_px=args.width_px,
            scale=args.scale,
            chart_type=args.chart_type,
            source=args.source,
            assets_dir=args.assets_dir,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"升级完成：{res['charts_upgraded']}/{res['charts_found']} 张图表 -> {res['out_docx']}")
        return 0

    if args.cmd == "upgrade-xlsx":
        res = upgrade_xlsx_charts(
            args.src_xlsx,
            args.out,
            style=args.style,
            palette_name=args.palette,
            theme_mode=args.theme_mode,
            mode=args.mode,
            strip_legacy_charts=not args.keep_legacy,
            width_px=args.width_px,
            scale=args.scale,
            display_width_px=args.display_width_px,
            chart_type=args.chart_type,
            source=args.source,
            assets_dir=args.assets_dir,
        )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"升级完成：{res['charts_upgraded']}/{res['charts_found']} 张 Excel 图表 -> {res['out_xlsx']}")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
