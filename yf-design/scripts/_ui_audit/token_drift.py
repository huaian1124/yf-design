"""设计令牌漂移审计、W3C DTCG Diff 与离线双模式 HTML / SARIF 报告（从 ui_audit.py 拆分）。"""
from __future__ import annotations

import html as _html
import json
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import _diagnostics
import palette
from palette import _parse_hex, delta_e_lab

from .css_health import (
    _CSS_COMMENT_RE,
    _PX_LITERAL_RE,
    _VAR_REF_RE,
    _extract_colors_from_value,
)

_DRIFT_SCAN_EXTS = {".html", ".htm", ".css", ".scss", ".tsx", ".jsx", ".vue"}
_DRIFT_SKIP_DIRS = {"node_modules", ".git", "__pycache__", ".yf-design-runtime", "dist"}
_DTCG_REF_RE = re.compile(r"^\{([a-zA-Z0-9_.-]+)\}$")
_TOKEN_DEF_SELECTOR_RE = re.compile(r"(?::root\b|\[data-theme\b)", re.IGNORECASE)
_CSS_CUSTOM_PROP_DEF_RE = re.compile(r"^\s*--[a-zA-Z0-9_-]+\s*:")
_DRIFT_SPACING_TYPE_PROP_RE = re.compile(
    r"(?:^|[;{\s])(font-size|padding(?:-(?:top|right|bottom|left|inline|block))?|"
    r"margin(?:-(?:top|right|bottom|left|inline|block))?|"
    r"(?:row-|column-)?gap)\s*:\s*([^;}\n]+)",
    re.IGNORECASE,
)
_DRIFT_COLOR_TOKEN_RE = re.compile(
    r"(?P<hex>(?<![-\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b)"
    r"|(?P<rgb>rgba?\(\s*[0-9.]+%?\s*[,\s]\s*[0-9.]+%?\s*[,\s]\s*[0-9.]+%?(?:\s*[,/]\s*[0-9.%]+)?\s*\))"
    r"|(?P<hsl>hsla?\(\s*[0-9.]+(?:deg)?\s*[,\s]\s*[0-9.]+%\s*[,\s]\s*[0-9.]+%(?:\s*[,/]\s*[0-9.%]+)?\s*\))"
    r"|(?P<oklch>oklch\(\s*[0-9.]+%?\s+[0-9.]+\s+[0-9.]+(?:deg|rad|turn)?(?:\s*/\s*[0-9.%]+)?\s*\))",
    re.IGNORECASE,
)


def _flatten_dtcg_tokens(data: Any, prefix: str = "") -> dict[str, dict[str, Any]]:
    """递归展平 W3C DTCG JSON 为 {dot.path: {'value': ..., 'type': ...}}。"""
    out: dict[str, dict[str, Any]] = {}
    if not isinstance(data, dict):
        return out
    inherited_type = data.get("$type") if isinstance(data.get("$type"), str) else None

    def _walk(node: Any, cur_path: str, cur_type: str | None) -> None:
        if not isinstance(node, dict):
            return
        node_type = node.get("$type") if isinstance(node.get("$type"), str) else cur_type
        if "$value" in node:
            if cur_path:
                out[cur_path] = {"value": node["$value"], "type": node_type or ""}
            return
        for k, v in node.items():
            if str(k).startswith("$"):
                continue
            nxt = f"{cur_path}.{k}" if cur_path else str(k)
            _walk(v, nxt, node_type)

    _walk(data, prefix, inherited_type)
    return out


def _resolve_dtcg_aliases(flat: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """解析 W3C DTCG `{group.token}` 引用别名（带环路保护）。"""
    resolved: dict[str, dict[str, Any]] = {}

    def _resolve_one(path: str, seen: set[str]) -> Any:
        entry = flat[path]
        val = entry["value"]
        if not isinstance(val, str):
            return val
        m = _DTCG_REF_RE.match(val.strip())
        if not m:
            return val
        ref_path = m.group(1)
        if ref_path in seen or ref_path not in flat:
            return val
        return _resolve_one(ref_path, seen | {ref_path})

    for path, entry in flat.items():
        resolved[path] = {
            "raw_value": entry["value"],
            "value": _resolve_one(path, {path}),
            "type": entry["type"],
        }
    return resolved


def _dtcg_path_to_css_var(token_path: str) -> str:
    """将 DTCG 令牌路径映射为简洁可读的 CSS 变量名（如 --accent、--neutral-200）。"""
    parts = [p.strip().lower() for p in token_path.split(".") if p.strip()]
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "semantic" and parts[2] == "light":
        return "--" + "-".join(parts[3:])
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "semantic" and parts[2] == "dark":
        return "--dark-" + "-".join(parts[3:])
    if len(parts) >= 4 and parts[0] == "color" and parts[1] == "primitive":
        return "--" + "-".join(parts[2:])
    if len(parts) >= 2 and parts[0] == "color":
        return "--" + "-".join(parts[1:])
    return "--" + "-".join(parts)


def _load_baseline_color_tokens(
    *,
    tokens_path: str | Path | None = None,
    palette_name: str = "warm-editorial",
) -> tuple[dict[str, str], dict[str, dict[str, Any]]]:
    """加载基准合法颜色令牌表（css_var -> #RRGGBB）及可选展平后的 DTCG 字典。"""
    baseline: dict[str, str] = {}
    flat_dtcg: dict[str, dict[str, Any]] = {}

    if tokens_path is not None:
        raw_obj = json.loads(Path(tokens_path).read_text(encoding="utf-8-sig"))
        flat_dtcg = _resolve_dtcg_aliases(_flatten_dtcg_tokens(raw_obj))
        for tpath, info in flat_dtcg.items():
            val = info["value"]
            if not isinstance(val, str):
                continue
            colors = _extract_colors_from_value(val)
            if colors:
                var_name = _dtcg_path_to_css_var(tpath)
                if var_name not in baseline:
                    baseline[var_name] = colors[0]
        if baseline:
            return baseline, flat_dtcg

    theme = palette.resolve_theme(palette_name=palette_name)
    assert theme is not None
    sem = palette.build_semantic_tokens(theme["accent"])
    light_vars = palette.build_mode_vars(sem["light"], is_dark=False)
    dark_vars = palette.build_mode_vars(sem["dark"], is_dark=True)
    for k, v in light_vars.items():
        colors = _extract_colors_from_value(str(v))
        if colors:
            baseline[k] = colors[0]
    for step, hx in sem["light"]["accent_scale"].items():
        baseline[f"--accent-{step}"] = hx.upper()
    for step, hx in sem["light"]["neutral_scale"].items():
        baseline[f"--neutral-{step}"] = hx.upper()
    for k, v in dark_vars.items():
        dk = f"--dark-{k.lstrip('-')}"
        colors = _extract_colors_from_value(str(v))
        if colors and dk not in baseline:
            baseline[dk] = colors[0]
    return baseline, flat_dtcg


def _collect_drift_targets(targets: list[str | Path]) -> list[Path]:
    """递归收集待执行令牌漂移审计的前端源码文件。"""
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        p = Path(raw)
        candidates: list[Path] = []
        if p.is_file() and p.suffix.lower() in _DRIFT_SCAN_EXTS:
            candidates.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in _DRIFT_SCAN_EXTS:
                    if any(part in _DRIFT_SKIP_DIRS for part in child.parts):
                        continue
                    candidates.append(child)
        for c in candidates:
            rc = c.resolve()
            if rc not in seen:
                seen.add(rc)
                files.append(c)
    return files


def _nearest_baseline_token(hex_norm: str, baseline: dict[str, str]) -> tuple[str, str, float]:
    """使用纯标准库 CIE Lab ΔE76 在基准令牌集合中匹配距离最近的合法令牌。"""
    best_tok = "--accent"
    best_hex = "#B84A27"
    best_de = float("inf")
    for tok_name, tok_hex in baseline.items():
        de = delta_e_lab(hex_norm, tok_hex)
        if de < best_de:
            best_de = de
            best_tok = tok_name
            best_hex = tok_hex
    return best_tok, best_hex, round(best_de, 2)


def _compute_dtcg_diff(
    prev_tokens_path: str | Path,
    curr_tokens_path: str | Path,
) -> dict[str, Any]:
    """比对新旧 W3C DTCG JSON 令牌树，输出 added/removed/changed 与破坏性变更计数。"""
    prev_raw = json.loads(Path(prev_tokens_path).read_text(encoding="utf-8-sig"))
    curr_raw = json.loads(Path(curr_tokens_path).read_text(encoding="utf-8-sig"))
    prev_flat = _resolve_dtcg_aliases(_flatten_dtcg_tokens(prev_raw))
    curr_flat = _resolve_dtcg_aliases(_flatten_dtcg_tokens(curr_raw))

    prev_keys = set(prev_flat.keys())
    curr_keys = set(curr_flat.keys())

    added = sorted(curr_keys - prev_keys)
    removed = sorted(prev_keys - curr_keys)
    changed: list[dict[str, Any]] = []
    for k in sorted(prev_keys & curr_keys):
        old_v = prev_flat[k]["value"]
        new_v = curr_flat[k]["value"]
        if old_v != new_v:
            changed.append({"path": k, "old": old_v, "new": new_v})

    return {
        "added": added,
        "removed": removed,
        "changed": changed,
        "breaking_count": len(removed),
        "has_breaking": bool(removed),
    }


def _hex_to_rgb_css(hex_norm: str) -> str:
    """将 #RRGGBB 转为 rgb(r, g, b) 以在审计报告色块中安全渲染而不触发静态十六进制误报。"""
    r, g, b = _parse_hex(hex_norm)
    return f"rgb({r}, {g}, {b})"


def _escape_hex_display(hex_norm: str) -> str:
    """将色值前缀 # 编码为 HTML 实体 &#35;，浏览器显示与原色值一致且避免报告自身被误判。"""
    s = _html.escape(hex_norm)
    return s.replace("#", "&#35;")


def _render_token_drift_html(report: dict[str, Any], palette_name: str) -> str:
    """生成离线双模式 OKLCH 令牌漂移审计报告 HTML（严格满足 R01–R23 全 0E/0W + 320px 零溢出）。"""
    theme = palette.resolve_theme(palette_name=palette_name) or palette.resolve_theme(palette_name="warm-editorial")
    assert theme is not None
    sem = palette.build_semantic_tokens(theme["accent"])
    lv = palette.build_mode_vars(sem["light"], is_dark=False)
    dv = palette.build_mode_vars(sem["dark"], is_dark=True)
    lv["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(lv["--border-strong"], lv["--surface"], dark_bg=False, min_ratio=3.2)
    )
    dv["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(dv["--border-strong"], dv["--surface"], dark_bg=True, min_ratio=3.2)
    )
    fonts = theme["fonts"]

    def _var_lines(mapping: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())

    cov_pct = report["token_coverage_pct"]
    drift_count = len(report["color_drifts"])
    tw_leaks = report["tailwind_leaks"]
    diff_obj = report["token_diff"]
    breaking_count = diff_obj["breaking_count"] if diff_obj else 0
    files_scanned = report["files_scanned"]

    cov_tone = "pass" if cov_pct >= 85.0 else ("warn" if cov_pct >= 60.0 else "fail")
    drift_tone = "pass" if drift_count == 0 else ("warn" if drift_count <= 5 else "fail")
    tw_tone = "pass" if tw_leaks == 0 else "fail"
    brk_tone = "pass" if breaking_count == 0 else "fail"

    # DTCG Diff 区块
    if diff_obj and (diff_obj["added"] or diff_obj["removed"] or diff_obj["changed"]):
        diff_rows: list[str] = []
        for p in diff_obj["removed"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-fail">删除（破坏性）</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(p)}</code></td>'
                f'<td data-label="变更说明">已从新版令牌移除</td></tr>'
            )
        for ch in diff_obj["changed"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-warn">变更</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(str(ch["path"]))}</code></td>'
                f'<td data-label="变更说明"><code>{_escape_hex_display(str(ch["old"]))}</code> → <code>{_escape_hex_display(str(ch["new"]))}</code></td></tr>'
            )
        for p in diff_obj["added"]:
            diff_rows.append(
                f'<tr><td data-label="类型"><span class="badge badge-pass">新增</span></td>'
                f'<td data-label="DTCG 令牌路径"><code>{_html.escape(p)}</code></td>'
                f'<td data-label="变更说明">已纳入令牌体系</td></tr>'
            )
        diff_section_html = (
            '<div class="table-wrap">'
            '<table><thead><tr><th>类型</th><th>DTCG 令牌路径</th><th>变更说明</th></tr></thead>'
            f'<tbody>{"".join(diff_rows)}</tbody></table></div>'
        )
    else:
        diff_section_html = '<p class="muted-note">本次未检测到 W3C DTCG 令牌结构变更（或未提供旧版基线文件）。</p>'

    # 硬编码颜色漂移明细表
    if report["color_drifts"]:
        drift_rows: list[str] = []
        for item in report["color_drifts"]:
            short_file = Path(item["file"]).name
            tw_badge = ' <span class="badge badge-fail">Tailwind 泄漏</span>' if item["is_tailwind_default"] else ""
            drift_rows.append(
                "<tr>"
                f'<td class="cell-nowrap" data-label="位置"><code>{_html.escape(short_file)}:{int(item["line"])}</code></td>'
                f'<td class="cell-nowrap" data-label="硬编码原色">'
                f'<span class="swatch-chip" style="background:{_hex_to_rgb_css(item["hex"])}" aria-hidden="true"></span>'
                f'<code>{_escape_hex_display(item["hex"])}</code>{tw_badge}</td>'
                f'<td class="cell-nowrap" data-label="最近合法令牌">'
                f'<span class="swatch-chip" style="background:{_hex_to_rgb_css(item["nearest_hex"])}" aria-hidden="true"></span>'
                f'<code>{_html.escape(item["nearest_token"])}</code>'
                f' <span class="meta-sub">({_escape_hex_display(item["nearest_hex"])})</span></td>'
                f'<td class="num-cell" data-label="ΔE76">{item["delta_e"]:.2f}</td>'
                f'<td class="cell-nowrap" data-label="一键替换片段"><code>{_html.escape(item["suggested_replacement"])}</code></td>'
                "</tr>"
            )
        drift_table_html = (
            '<div class="table-wrap">'
            '<table><thead><tr><th>位置</th><th>硬编码原色</th><th>最近合法令牌</th>'
            '<th class="num-cell">ΔE76</th><th>一键替换片段</th></tr></thead>'
            f'<tbody>{"".join(drift_rows)}</tbody></table></div>'
        )
    else:
        drift_table_html = '<p class="muted-note">所有扫描文件均已通过语义令牌消费校验，未发现硬编码颜色漂移。</p>'

    # 文件覆盖率进度条表
    file_rows: list[str] = []
    for fs in report["file_summary"]:
        short_file = Path(fs["file"]).name
        pct = float(fs["token_coverage_pct"])
        pct_clamped = max(0.0, min(100.0, pct))
        is_def_only = int(fs["token_usages"]) == 0 and int(fs["color_drifts"]) == 0 and int(fs["spacing_type_drifts"]) == 0
        def_tag = ' <span class="badge badge-info">基准令牌文件</span>' if is_def_only else ""
        cov_display = '<span class="meta-sub">仅含令牌定义</span>' if is_def_only else (
            f'<div class="cov-track" aria-hidden="true"><span class="cov-fill" style="width:{pct_clamped:.1f}%"></span></div>'
            f'<span class="num-inline">{pct:.1f}%</span>'
        )
        file_rows.append(
            "<tr>"
            f'<td class="cell-nowrap" data-label="文件"><code>{_html.escape(short_file)}</code>{def_tag}</td>'
            f'<td class="num-cell" data-label="令牌消费">{int(fs["token_usages"])}</td>'
            f'<td class="num-cell" data-label="颜色漂移">{int(fs["color_drifts"])}</td>'
            f'<td class="num-cell" data-label="裸 px 漂移">{int(fs["spacing_type_drifts"])}</td>'
            f'<td class="cell-bar" data-label="令牌覆盖率">{cov_display}</td>'
            "</tr>"
        )
    file_table_html = (
        '<div class="table-wrap">'
        '<table><thead><tr><th>文件</th><th class="num-cell">令牌消费</th>'
        '<th class="num-cell">颜色漂移</th><th class="num-cell">裸 px 漂移</th>'
        '<th>令牌覆盖率</th></tr></thead>'
        f'<tbody>{"".join(file_rows)}</tbody></table></div>'
        if file_rows
        else '<p class="muted-note">未扫描到符合后缀的前端源码文件。</p>'
    )

    css_text = f"""
:root {{
  color-scheme: light dark;
{_var_lines(lv)}
  --font-display: {fonts['display']};
  --font-body: {fonts['sans']};
  --font-mono: 'JetBrains Mono', 'Cascadia Mono', Consolas, ui-monospace, monospace;
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) {{
    color-scheme: dark;
{_var_lines(dv, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_var_lines(dv)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_var_lines(lv)}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ font-size: 16px; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  line-height: 1.6;
  overflow-x: clip;
}}
.topbar {{
  background: var(--surface);
  border-bottom: 1px solid var(--border);
}}
.topbar-inner {{
  max-width: 1120px;
  margin: 0 auto;
  padding: 14px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.brand-title {{
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 1.0625rem;
  color: var(--fg);
}}
.top-nav {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}}
.nav-link {{
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.9375rem;
  border: 1px solid transparent;
}}
.nav-link:hover {{ background: var(--surface-alt); color: var(--fg); }}
.btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 16px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.btn:hover {{ background: var(--surface-alt); }}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.container {{
  max-width: 1120px;
  margin: 0 auto;
  padding: 24px 20px 48px;
}}
.hero {{
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border);
  margin-bottom: 24px;
}}
.eyebrow {{
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.05em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 6px;
}}
h1 {{
  margin: 0 0 8px;
  font-family: var(--font-display);
  font-size: clamp(1.625rem, 3vw, 2.25rem);
  line-height: 1.2;
}}
h2 {{
  margin: 0 0 14px;
  font-family: var(--font-display);
  font-size: clamp(1.25rem, 2vw, 1.5rem);
  line-height: 1.3;
}}
.hero-lead {{ margin: 0; color: var(--fg-sec); max-width: 68ch; }}
.kpi-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 180px), 1fr));
  gap: 14px;
  margin-bottom: 28px;
}}
.kpi-card {{
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  min-width: 0;
}}
.kpi-label {{ font-size: 0.875rem; color: var(--fg-muted); margin-bottom: 6px; }}
.kpi-value {{
  font-size: 1.625rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  margin-bottom: 8px;
}}
.section-block {{ margin-bottom: 32px; }}
.badge {{
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 600;
  white-space: nowrap;
  border: 1px solid transparent;
}}
.badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
.badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.badge-info {{ background: var(--info-bg); color: var(--info-fg); }}
.table-wrap {{
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
table {{
  width: 100%;
  min-width: 560px;
  border-collapse: collapse;
  font-size: 0.9375rem;
}}
th, td {{
  padding: 11px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  vertical-align: middle;
}}
th {{
  background: var(--surface-alt);
  color: var(--fg);
  font-weight: 600;
  white-space: nowrap;
}}
tr:last-child td {{ border-bottom: none; }}
.num-cell {{
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}}
.cell-nowrap {{ white-space: nowrap; }}
.swatch-chip {{
  display: inline-block;
  width: 14px;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 6px;
}}
.meta-sub {{ font-size: 0.8125rem; color: var(--fg-muted); }}
.muted-note {{ color: var(--fg-sec); margin: 0; }}
.cell-bar {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 150px;
}}
.cov-track {{
  flex: 1 1 auto;
  height: 10px;
  border-radius: 999px;
  background: var(--surface-alt);
  border: 1px solid var(--border);
  overflow: hidden;
}}
.cov-fill {{
  display: block;
  height: 100%;
  background: var(--accent-btn-bg);
}}
.num-inline {{ font-variant-numeric: tabular-nums; font-weight: 600; font-size: 0.875rem; }}
code {{
  font-family: var(--font-mono);
  font-size: 0.875rem;
  background: var(--surface-alt);
  padding: 1px 6px;
  border-radius: 4px;
  overflow-wrap: anywhere;
  word-break: break-word;
}}
@media (max-width: 640px) {{
  .table-wrap {{
    border: none;
    background: transparent;
    overflow-x: visible;
  }}
  table {{
    min-width: 0;
    display: block;
  }}
  thead {{
    display: none;
  }}
  tbody {{
    display: flex;
    flex-direction: column;
    gap: 12px;
  }}
  tr {{
    display: block;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius-md);
    padding: 10px 12px;
  }}
  td, td.cell-nowrap, td.num-cell, td.cell-bar {{
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 6px 10px;
    padding: 6px 0;
    border-bottom: 1px dashed var(--border);
    white-space: normal;
    text-align: left;
    min-width: 0;
    max-width: 100%;
  }}
  tr td:last-child {{
    border-bottom: none;
  }}
  td[data-label]::before {{
    content: attr(data-label);
    font-size: 0.8125rem;
    font-weight: 600;
    color: var(--fg-muted);
    flex-shrink: 0;
  }}
  td code {{
    white-space: normal;
    max-width: 100%;
  }}
}}
.site-footer {{
  border-top: 1px solid var(--border);
  padding: 20px;
  color: var(--fg-muted);
  font-size: 0.875rem;
  text-align: center;
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }}
}}
@media (forced-colors: active) {{
  .btn, .kpi-card, .badge, .table-wrap, .cov-track {{
    border: 1px solid CanvasText;
  }}
}}
"""

    theme_js = """
(function () {
  var btn = document.getElementById('driftThemeToggle');
  if (!btn) return;
  var root = document.documentElement;
  function getMode() {
    var attr = root.getAttribute('data-theme');
    if (attr === 'dark' || attr === 'light') return attr;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function sync() {
    var m = getMode();
    btn.setAttribute('aria-pressed', m === 'dark' ? 'true' : 'false');
    btn.textContent = m === 'dark' ? '切换浅色' : '切换深色';
  }
  btn.addEventListener('click', function () {
    root.setAttribute('data-theme', getMode() === 'dark' ? 'light' : 'dark');
    sync();
  });
  sync();
})();
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>设计令牌漂移审计报告 — yf-design</title>
<style>{css_text}</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <span class="brand-title">yf-design · 设计令牌漂移审计</span>
    <nav class="top-nav" aria-label="报告分区导航">
      <a class="nav-link" href="#dtcg-diff">DTCG 变更</a>
      <a class="nav-link" href="#color-drifts">颜色漂移</a>
      <a class="nav-link" href="#file-coverage">文件覆盖率</a>
      <button type="button" class="btn" id="driftThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>
<main class="container">
  <section class="hero">
    <span class="eyebrow">W3C DTCG · CIE Lab ΔE76 · Dual Mode</span>
    <h1>设计令牌漂移审计报告</h1>
    <p class="hero-lead">基于基准令牌集对前端样式进行全量扫描，自动排除令牌定义块，精准定位硬编码色值、Tailwind 默认色泄漏与 W3C DTCG 破坏性删除。</p>
  </section>

  <section class="kpi-grid" aria-label="核心审计指标">
    <article class="kpi-card">
      <div class="kpi-label">令牌覆盖率</div>
      <div class="kpi-value">{cov_pct:.1f}%</div>
      <span class="badge badge-{cov_tone}">已纳管 {int(report["token_usages"])} 处</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">硬编码颜色漂移</div>
      <div class="kpi-value">{drift_count}</div>
      <span class="badge badge-{drift_tone}">含 ΔE76 替换建议</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">Tailwind 默认色泄漏</div>
      <div class="kpi-value">{tw_leaks}</div>
      <span class="badge badge-{tw_tone}">{"零泄漏" if tw_leaks == 0 else "需替换为语义令牌"}</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">DTCG 破坏性变更</div>
      <div class="kpi-value">{breaking_count}</div>
      <span class="badge badge-{brk_tone}">{"无破坏性删除" if breaking_count == 0 else "存在令牌删除"}</span>
    </article>
    <article class="kpi-card">
      <div class="kpi-label">纳管扫描文件数</div>
      <div class="kpi-value">{files_scanned}</div>
      <span class="badge badge-info">裸 px 漂移 {len(report["spacing_type_drifts"])} 处</span>
    </article>
  </section>

  <section id="dtcg-diff" class="section-block">
    <h2>W3C DTCG 令牌变更比对</h2>
    {diff_section_html}
  </section>

  <section id="color-drifts" class="section-block">
    <h2>硬编码颜色漂移明细与推荐替换</h2>
    {drift_table_html}
  </section>

  <section id="file-coverage" class="section-block">
    <h2>文件级令牌覆盖率分布</h2>
    {file_table_html}
  </section>
</main>
<footer class="site-footer">yf-design 令牌漂移审计报告 · 离线单文件 · OKLCH 双模式无障碍达标</footer>
<script>{theme_js}</script>
</body>
</html>
"""


def _build_token_drift_diagnostics(
    color_drifts: list[dict[str, Any]],
    spacing_type_drifts: list[dict[str, Any]],
    token_diff: dict[str, Any],
    tokens_path: str | Path | None,
) -> list[dict[str, Any]]:
    """将令牌漂移与 DTCG 破坏性变更归一化为统一诊断列表，供 SARIF 2.1.0 导出。"""
    diags: list[dict[str, Any]] = []
    for item in color_drifts:
        is_tw = bool(item.get("is_tailwind_default"))
        diags.append(
            _diagnostics.normalize_finding(
                {
                    "code": "token-drift-tailwind-default" if is_tw else "token-drift-hardcoded-color",
                    "severity": "error" if is_tw else "warning",
                    "source": "ui_audit.token_drift",
                    "file": item["file"],
                    "line": item["line"],
                    "title": "Tailwind 默认色泄漏" if is_tw else "硬编码颜色漂移",
                    "detail": (
                        f"硬编码色值 {item['raw_value']} ({item['hex']})，"
                        f"最近合法令牌 {item['nearest_token']} ({item['nearest_hex']}, ΔE76={item['delta_e']:.2f})"
                    ),
                    "fix": f"替换为 {item['suggested_replacement']}",
                },
                source="ui_audit.token_drift",
            )
        )
    for item in spacing_type_drifts:
        diags.append(
            _diagnostics.normalize_finding(
                {
                    "code": "token-drift-hardcoded-px",
                    "severity": "warning",
                    "source": "ui_audit.token_drift",
                    "file": item["file"],
                    "line": item["line"],
                    "title": "裸像素字号/间距漂移",
                    "detail": f"属性 {item['property']}: {item['raw_value']} 使用了硬编码 px",
                    "fix": f"替换为 {item['suggested_replacement']}",
                },
                source="ui_audit.token_drift",
            )
        )
    for removed_path in token_diff.get("removed", []):
        diags.append(
            _diagnostics.normalize_finding(
                {
                    "code": "dtcg-breaking-removal",
                    "severity": "error",
                    "source": "ui_audit.token_drift",
                    "file": str(tokens_path or ""),
                    "title": "W3C DTCG 破坏性令牌删除",
                    "detail": f"令牌 {removed_path} 已从新版 DTCG 令牌树中移除",
                    "fix": "恢复该令牌或通过弃用别名保持向后兼容。",
                },
                source="ui_audit.token_drift",
            )
        )
    return diags


def audit_token_drift(
    targets: list[str | Path],
    *,
    tokens_path: str | Path | None = None,
    palette_name: str = "warm-editorial",
    prev_tokens_path: str | Path | None = None,
    out_dir: str | Path | None = None,
    fail_on_breaking: bool = False,
    sarif_out: Path | str | None = None,
) -> dict[str, Any]:
    """扫描前端源码的设计令牌覆盖率、硬编码颜色/间距漂移与 W3C DTCG 破坏性变更。"""
    target_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    files = _collect_drift_targets(target_list)
    baseline, _ = _load_baseline_color_tokens(tokens_path=tokens_path, palette_name=palette_name)
    tw_set = getattr(palette, "TAILWIND_DEFAULT_HEXES", palette.TAILWIND_BANNED_HEXES)

    total_token_usages = 0
    color_drifts: list[dict[str, Any]] = []
    spacing_type_drifts: list[dict[str, Any]] = []
    file_summary: list[dict[str, Any]] = []

    for f in files:
        raw_text = f.read_text(encoding="utf-8", errors="replace")
        # 屏蔽 CSS /*...*/ 与 HTML <!--...--> 注释同时保留换行以维持精确行号
        clean_text = _CSS_COMMENT_RE.sub(lambda m: re.sub(r"[^\n]", " ", m.group(0)), raw_text)
        clean_text = re.sub(r"<!--[\s\S]*?-->", lambda m: re.sub(r"[^\n]", " ", m.group(0)), clean_text)

        f_usages = 0
        f_color_drifts = 0
        f_spacing_drifts = 0
        f_tw_leaks = 0

        in_token_def_block = False
        token_def_depth = 0
        brace_depth = 0
        pending_selector_buf = ""

        for line_no, line in enumerate(clean_text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped:
                continue

            # 追踪 :root / [data-theme=...] 令牌定义块边界
            if not in_token_def_block:
                if "{" in stripped:
                    header_part = (pending_selector_buf + " " + stripped.split("{", 1)[0]).strip()
                    pending_selector_buf = ""
                    if _TOKEN_DEF_SELECTOR_RE.search(header_part):
                        in_token_def_block = True
                        token_def_depth = brace_depth + stripped.count("{") - stripped.count("}")
                        if token_def_depth <= brace_depth:
                            in_token_def_block = False
                            token_def_depth = 0
                else:
                    if stripped.endswith(",") or _TOKEN_DEF_SELECTOR_RE.search(stripped):
                        pending_selector_buf = (pending_selector_buf + " " + stripped).strip()
                    elif ";" in stripped or "}" in stripped:
                        pending_selector_buf = ""
            else:
                delta_b = stripped.count("{") - stripped.count("}")
                token_def_depth += delta_b
                if token_def_depth <= brace_depth:
                    in_token_def_block = False
                    token_def_depth = 0

            brace_depth = max(0, brace_depth + stripped.count("{") - stripped.count("}"))

            # 跳过令牌定义块内的 --token: ... 声明本身（避免将令牌定义误报成漂移）
            is_custom_prop_def = bool(_CSS_CUSTOM_PROP_DEF_RE.match(line))
            if in_token_def_block and is_custom_prop_def:
                continue
            if is_custom_prop_def:
                continue

            # 统计已纳管令牌消费 var(--...)
            var_hits = _VAR_REF_RE.findall(line)
            if var_hits:
                f_usages += len(var_hits)

            # 扫描未纳管硬编码颜色（跳过 href="#..." / id="#..." 与纯选择器行）
            scan_line = re.sub(r"""\b(?:href|id|for|aria-labelledby|aria-describedby)\s*=\s*['"][^'"]*['"]""", " ", line, flags=re.IGNORECASE)
            # 跳过独立 CSS ID 选择器前缀（如 "#app {"）
            if not ":" in scan_line and "{" in scan_line and "style=" not in scan_line.lower():
                scan_line = ""
            for cm in _DRIFT_COLOR_TOKEN_RE.finditer(scan_line):
                raw_val = cm.group(0)
                if cm.group("hex"):
                    # 排除紧跟 { 或非值上下文的 ID 选择器
                    tail = scan_line[cm.end():].lstrip()
                    if tail.startswith("{"):
                        continue
                extracted = _extract_colors_from_value(raw_val)
                if not extracted:
                    continue
                hex_norm = extracted[0].upper()
                is_tw = hex_norm.lstrip("#") in tw_set
                nearest_tok, nearest_hex, de = _nearest_baseline_token(hex_norm, baseline)
                color_drifts.append({
                    "file": str(f),
                    "line": line_no,
                    "raw_value": raw_val,
                    "hex": hex_norm,
                    "is_tailwind_default": is_tw,
                    "nearest_token": nearest_tok,
                    "nearest_hex": nearest_hex,
                    "delta_e": de,
                    "suggested_replacement": f"var({nearest_tok})",
                })
                f_color_drifts += 1
                if is_tw:
                    f_tw_leaks += 1

            # 扫描裸像素字号与间距漂移（排除 var(...) / clamp(...)）
            for sm in _DRIFT_SPACING_TYPE_PROP_RE.finditer(line):
                prop_name = sm.group(1).lower()
                val_part = sm.group(2).strip()
                if "var(" in val_part.lower() or "clamp(" in val_part.lower():
                    continue
                px_hits = [pm.group(0) for pm in _PX_LITERAL_RE.finditer(val_part) if abs(float(pm.group(1))) > 0.0]
                if px_hits:
                    sugg = "var(--text-fluid-base)" if prop_name == "font-size" else "var(--space-md)"
                    spacing_type_drifts.append({
                        "file": str(f),
                        "line": line_no,
                        "property": prop_name,
                        "raw_value": val_part,
                        "suggested_replacement": sugg,
                    })
                    f_spacing_drifts += 1

        total_token_usages += f_usages
        f_total_color = f_usages + f_color_drifts
        f_cov = 100.0 if f_total_color == 0 else round(f_usages / max(1, f_total_color) * 100.0, 2)
        file_summary.append({
            "file": str(f),
            "token_usages": f_usages,
            "color_drifts": f_color_drifts,
            "spacing_type_drifts": f_spacing_drifts,
            "tailwind_leaks": f_tw_leaks,
            "token_coverage_pct": f_cov,
        })

    total_color_events = total_token_usages + len(color_drifts)
    token_coverage_pct = (
        100.0
        if total_color_events == 0
        else round(total_token_usages / max(1, total_color_events) * 100.0, 2)
    )
    tailwind_leaks = sum(1 for item in color_drifts if item["is_tailwind_default"])

    if prev_tokens_path is not None and tokens_path is not None:
        token_diff = _compute_dtcg_diff(prev_tokens_path, tokens_path)
    else:
        token_diff = {
            "added": [],
            "removed": [],
            "changed": [],
            "breaking_count": 0,
            "has_breaking": False,
        }

    ok = not (fail_on_breaking and bool(token_diff["has_breaking"]))

    sarif_written: str | None = None
    if sarif_out is not None:
        sarif_diags = _build_token_drift_diagnostics(color_drifts, spacing_type_drifts, token_diff, tokens_path)
        sarif_path = _diagnostics.write_sarif_log(
            sarif_out,
            sarif_diags,
            tool_name="yf-design-token-drift",
        )
        sarif_written = str(sarif_path)

    report: dict[str, Any] = {
        "ok": ok,
        "files_scanned": len(files),
        "baseline_token_count": len(baseline),
        "token_usages": total_token_usages,
        "token_coverage_pct": token_coverage_pct,
        "tailwind_leaks": tailwind_leaks,
        "color_drifts": color_drifts,
        "spacing_type_drifts": spacing_type_drifts,
        "file_summary": file_summary,
        "token_diff": token_diff,
        "files": {},
        "sarif_out": sarif_written,
    }

    if out_dir is not None:
        out_p = Path(out_dir)
        out_p.mkdir(parents=True, exist_ok=True)
        json_path = out_p / "token_drift_report.json"
        html_path = out_p / "token_drift_report.html"
        report["files"] = {
            "json_report": str(json_path),
            "html_report": str(html_path),
        }
        json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        html_path.write_text(_render_token_drift_html(report, palette_name), encoding="utf-8")

    return report
