"""yf-design v5.4.0 纯矢量 LaTeX PGFPlots 科研出图引擎（本地 Tectonic 真编译，与论文正文字体一致）。"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import subprocess
import sys
from typing import Any

class _LazyModule:
    def __init__(self, name: str): self._name, self._mod = name, None
    def _load(self):
        if self._mod is None: import importlib; self._mod = importlib.import_module(self._name)
        return self._mod
    def __getattr__(self, attr: str): return getattr(self._load(), attr)
np = _LazyModule("numpy")

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, count_pdf_pages, has_cjk, import_pymupdf, read_json
data_to_chart = _LazyModule("data_to_chart")
import latex_builder
from palette import ALL_PALETTES, colorblind_safe_series, resolve_theme

PGFPLOTS_TYPES: tuple[str, ...] = ("line", "bar", "scatter", "groupplot")

_MARKERS: tuple[str, ...] = (
    "*",
    "square*",
    "triangle*",
    "diamond*",
    "o",
    "square",
    "triangle",
    "diamond",
)

_INLINE_MATH_RE = re.compile(r"\$(?!\s)([^$\n]+?)(?<!\s)\$")


def _tex_text(val: Any) -> str:
    """将文本安全转义为 LaTeX，同时保留合法的 $...$ 行内数学公式。"""
    s = str(val if val is not None else "")
    if not s:
        return ""
    parts: list[str] = []
    pos = 0
    for m in _INLINE_MATH_RE.finditer(s):
        if m.start() > pos:
            parts.append(latex_builder._esc_tex(s[pos : m.start()]))
        inner = m.group(1)
        if latex_builder._is_currency_math_tex(inner):
            parts.append(latex_builder._esc_tex(m.group(0)))
        else:
            parts.append(m.group(0))
        pos = m.end()
    if pos < len(s):
        parts.append(latex_builder._esc_tex(s[pos:]))
    return "".join(parts)


def _hex6(color: str) -> str:
    return str(color).strip().lstrip("#").upper()[:6]


def _fmt_coord(v: float) -> str:
    if not math.isfinite(v):
        return "0"
    if abs(v - round(v)) < 1e-9:
        return str(int(round(v)))
    return f"{v:.6g}"


def _try_parse_numeric_list(vals: list[Any]) -> list[float] | None:
    out: list[float] = []
    for v in vals:
        if isinstance(v, bool):
            return None
        try:
            fv = float(v)
        except (TypeError, ValueError):
            return None
        if not math.isfinite(fv):
            return None
        out.append(fv)
    return out


def _color_defs_block(theme: dict[str, Any]) -> str:
    series_hexes = colorblind_safe_series(8, accent_hex=theme["accent"])
    lines = [
        "% yf-design PGFPlots colorblind-safe OKLCH palette",
        f"\\definecolor{{yfInk}}{{HTML}}{{{_hex6(theme['ink'])}}}",
        f"\\definecolor{{yfMuted}}{{HTML}}{{{_hex6(theme['semantic']['text_secondary'])}}}",
    ]
    for idx, hx in enumerate(series_hexes):
        lines.append(f"\\definecolor{{yfC{idx}}}{{HTML}}{{{_hex6(hx)}}}")
    return "\n".join(lines)


def _legend_pos_option(legend_pos: str | None, default: str = "north west") -> str:
    pos = str(legend_pos or default).strip()
    return f"legend pos={pos}"


def _auto_line_legend_pos(series_list: list[dict[str, Any]]) -> str:
    """按曲线首尾段垂直占空自动避让图例位置（下降收敛曲线自动置右上 north east，避免遮挡起点）。"""
    left_vals: list[float] = []
    right_vals: list[float] = []
    all_vals: list[float] = []
    for s in series_list:
        vals_raw = s.get("values") if s.get("values") is not None else s.get("y", [])
        ys = [float(v) for v in vals_raw if v is not None]
        if not ys:
            continue
        all_vals.extend(ys)
        k = max(1, int(math.ceil(len(ys) * 0.38)))
        left_vals.extend(ys[:k])
        right_vals.extend(ys[-k:])
        for extra_k in ("ci_high", "ci_low"):
            ev = s.get(extra_k)
            if ev:
                evs = [float(v) for v in ev[: len(ys)] if v is not None]
                all_vals.extend(evs)
                left_vals.extend(evs[:k])
                right_vals.extend(evs[-k:])
    if not all_vals or not left_vals or not right_vals:
        return "north west"
    y_lo, y_hi = min(all_vals), max(all_vals)
    span = max(1e-9, y_hi - y_lo)
    # 计算四角空隙净高度（越大越宽敞）
    clearances = {
        "north east": (y_hi - max(right_vals)) / span,
        "north west": (y_hi - max(left_vals)) / span,
        "south east": (min(right_vals) - y_lo) / span,
        "south west": (min(left_vals) - y_lo) / span,
    }
    # 优先选顶部较宽敞一侧；仅当顶部两侧均拥挤时再看底部
    top_best = "north east" if clearances["north east"] >= clearances["north west"] else "north west"
    if clearances[top_best] >= 0.22:
        return top_best
    return max(clearances, key=lambda k: clearances[k])


def _base_axis_options(
    spec: dict[str, Any],
    *,
    width_cm: float,
    height_cm: float,
    extra_opts: list[str] | None = None,
    panel_at: tuple[float, float] | None = None,
    panel_name: str | None = None,
) -> list[str]:
    opts: list[str] = []
    if panel_name:
        opts.append(f"name={panel_name}")
    if panel_at is not None:
        opts.append(f"at={{({panel_at[0]:.2f}cm,{panel_at[1]:.2f}cm)}}")
        opts.append("anchor=south west")
        opts.append("scale only axis")
    opts.append(f"width={width_cm:.2f}cm")
    opts.append(f"height={height_cm:.2f}cm")
    opts.append("axis x line*=bottom")
    opts.append("axis y line*=left")
    opts.append("axis line style={line width=0.65pt, draw=yfInk!80}")
    opts.append("tick align=outside")
    opts.append("tick style={line width=0.5pt, draw=yfInk!75}")
    opts.append("font=\\small")
    opts.append("ymajorgrids=true")
    opts.append("major grid style={dashed, line width=0.4pt, draw=black!18}")
    opts.append("legend style={draw=none, fill=none, font=\\footnotesize}")
    opts.append("legend cell align={left}")

    title = spec.get("title")
    if title:
        opts.append(f"title={{{_tex_text(title)}}}")
        opts.append("title style={font=\\bfseries\\small, yshift=2pt}")
    xlabel = spec.get("xlabel")
    if xlabel:
        opts.append(f"xlabel={{{_tex_text(xlabel)}}}")
    ylabel = spec.get("ylabel")
    if ylabel:
        opts.append(f"ylabel={{{_tex_text(ylabel)}}}")

    if extra_opts:
        opts.extend(extra_opts)
    return opts


def _render_line_axis(
    spec: dict[str, Any],
    *,
    width_cm: float,
    height_cm: float,
    panel_at: tuple[float, float] | None = None,
    panel_name: str | None = None,
) -> str:
    raw_x = list(spec.get("x") or [])
    series_list = list(spec.get("series") or [])
    if not series_list:
        raise ValueError("line 图型缺少 series 数据。")

    first_vals = series_list[0].get("values")
    if first_vals is None:
        first_vals = series_list[0].get("y", [])
    n_pts = len(raw_x) if raw_x else len(first_vals)
    if n_pts == 0:
        raise ValueError("line 图型数据点数为 0。")

    num_x = _try_parse_numeric_list(raw_x) if raw_x else None
    auto_leg_pos = _auto_line_legend_pos(series_list)
    extra_opts: list[str] = [_legend_pos_option(spec.get("legend_pos"), default=auto_leg_pos)]
    if num_x is not None:
        x_coords = num_x
    else:
        x_coords = [float(i) for i in range(n_pts)]
        x_labels = [str(v) for v in raw_x] if raw_x else [str(i + 1) for i in range(n_pts)]
        ticks = ",".join(str(i) for i in range(n_pts))
        tlabels = ",".join(f"{{{_tex_text(lbl)}}}" for lbl in x_labels)
        extra_opts.append(f"xtick={{{ticks}}}")
        extra_opts.append(f"xticklabels={{{tlabels}}}")
        extra_opts.append(f"xmin=-0.3, xmax={n_pts - 1 + 0.3:.2f}")

    if spec.get("ymin") is not None:
        extra_opts.append(f"ymin={_fmt_coord(float(spec['ymin']))}")
    if spec.get("ymax") is not None:
        extra_opts.append(f"ymax={_fmt_coord(float(spec['ymax']))}")

    opts = _base_axis_options(
        spec,
        width_cm=width_cm,
        height_cm=height_cm,
        extra_opts=extra_opts,
        panel_at=panel_at,
        panel_name=panel_name,
    )
    lines = ["\\begin{axis}[", ",\n".join(f"  {o}" for o in opts), "]"]

    show_legend = len(series_list) > 1 or bool(spec.get("show_legend"))
    for idx, s in enumerate(series_list):
        color = f"yfC{idx % 8}"
        vals_raw = s.get("values") if s.get("values") is not None else s.get("y", [])
        vals = [float(v) for v in vals_raw]
        m_len = min(len(x_coords), len(vals))
        xs = x_coords[:m_len]
        ys = vals[:m_len]

        ci_low = s.get("ci_low")
        ci_high = s.get("ci_high")
        if ci_low and ci_high and len(ci_low) >= m_len and len(ci_high) >= m_len:
            poly_pts: list[str] = []
            for x_v, lo_v in zip(xs, ci_low[:m_len]):
                poly_pts.append(f"({_fmt_coord(x_v)},{_fmt_coord(float(lo_v))})")
            for x_v, hi_v in zip(reversed(xs), reversed(ci_high[:m_len])):
                poly_pts.append(f"({_fmt_coord(x_v)},{_fmt_coord(float(hi_v))})")
            lines.append(
                f"  \\addplot [fill={color}, fill opacity=0.16, draw=none, forget plot] "
                f"coordinates {{ {' '.join(poly_pts)} }} \\closedcycle;"
            )

        marker = str(s.get("marker") or ("none" if m_len > 30 else _MARKERS[idx % len(_MARKERS)]))
        err_y = s.get("error_y")
        style_parts = [f"color={color}", "line width=1.4pt"]
        if marker != "none":
            style_parts.append(f"mark={marker}")
            style_parts.append("mark size=2pt")
        else:
            style_parts.append("no marks")

        if err_y and len(err_y) >= m_len:
            coord_str = " ".join(
                f"({_fmt_coord(x_v)},{_fmt_coord(y_v)}) +- (0,{_fmt_coord(float(e_v))})"
                for x_v, y_v, e_v in zip(xs, ys, err_y[:m_len])
            )
            lines.append(
                f"  \\addplot [{', '.join(style_parts)}, error bars/.cd, y dir=both, y explicit] "
                f"coordinates {{ {coord_str} }};"
            )
        else:
            coord_str = " ".join(
                f"({_fmt_coord(x_v)},{_fmt_coord(y_v)})" for x_v, y_v in zip(xs, ys)
            )
            lines.append(f"  \\addplot [{', '.join(style_parts)}] coordinates {{ {coord_str} }};")

        if show_legend and s.get("name"):
            lines.append(f"  \\addlegendentry{{{_tex_text(s['name'])}}}")

    lines.append("\\end{axis}")
    return "\n".join(lines)


def _render_bar_axis(
    spec: dict[str, Any],
    *,
    width_cm: float,
    height_cm: float,
    panel_at: tuple[float, float] | None = None,
    panel_name: str | None = None,
) -> str:
    categories = [str(c) for c in (spec.get("categories") or spec.get("x") or [])]
    series_list = list(spec.get("series") or [])
    if not series_list:
        raise ValueError("bar 图型缺少 series 数据。")
    if not categories:
        first_vals = series_list[0].get("values") or []
        categories = [f"C{i + 1}" for i in range(len(first_vals))]
    n_cat = len(categories)
    n_ser = len(series_list)

    all_lows: list[float] = []
    has_err = False
    for s in series_list:
        vals = [float(v) for v in (s.get("values") or [])]
        errs = [float(e) for e in (s.get("error_y") or [])]
        if errs:
            has_err = True
        for i, v in enumerate(vals):
            e = errs[i] if i < len(errs) else 0.0
            all_lows.append(v - e)

    bar_w_pt = max(6, min(22, int(round(width_cm * 13.0 / max(1, n_cat * n_ser)))))
    ticks = ",".join(str(i) for i in range(n_cat))
    tlabels = ",".join(f"{{{_tex_text(lbl)}}}" for lbl in categories)

    extra_opts: list[str] = [
        f"ybar={max(1, 4 - n_ser)}pt",
        f"bar width={bar_w_pt}pt",
        f"xtick={{{ticks}}}",
        f"xticklabels={{{tlabels}}}",
        "enlarge x limits=0.20",
        "enlarge y limits={upper, value=0.18}",
        _legend_pos_option(spec.get("legend_pos"), default="north east"),
    ]
    if all_lows and min(all_lows) >= 0 and spec.get("ymin") is None:
        extra_opts.append("ymin=0")
    elif spec.get("ymin") is not None:
        extra_opts.append(f"ymin={_fmt_coord(float(spec['ymin']))}")
    if spec.get("ymax") is not None:
        extra_opts.append(f"ymax={_fmt_coord(float(spec['ymax']))}")

    show_values = bool(spec.get("show_values", n_ser == 1))
    if show_values and not has_err:
        extra_opts.append("nodes near coords")
        extra_opts.append("nodes near coords style={font=\\scriptsize, yshift=2pt}")

    opts = _base_axis_options(
        spec,
        width_cm=width_cm,
        height_cm=height_cm,
        extra_opts=extra_opts,
        panel_at=panel_at,
        panel_name=panel_name,
    )
    lines = ["\\begin{axis}[", ",\n".join(f"  {o}" for o in opts), "]"]

    show_legend = n_ser > 1 or bool(spec.get("show_legend"))
    for idx, s in enumerate(series_list):
        color = f"yfC{idx % 8}"
        vals = [float(v) for v in (s.get("values") or [])]
        m_len = min(n_cat, len(vals))
        err_y = s.get("error_y")
        style = f"fill={color}!85, draw={color}, line width=0.5pt"
        if err_y and len(err_y) >= m_len:
            coord_str = " ".join(
                f"({i},{_fmt_coord(vals[i])}) +- (0,{_fmt_coord(float(err_y[i]))})"
                for i in range(m_len)
            )
            lines.append(
                f"  \\addplot [{style}, error bars/.cd, y dir=both, y explicit, "
                f"error bar style={{line width=0.7pt, color=yfInk!85}}] "
                f"coordinates {{ {coord_str} }};"
            )
        else:
            coord_str = " ".join(f"({i},{_fmt_coord(vals[i])})" for i in range(m_len))
            lines.append(f"  \\addplot [{style}] coordinates {{ {coord_str} }};")

        if show_legend and s.get("name"):
            lines.append(f"  \\addlegendentry{{{_tex_text(s['name'])}}}")

    lines.append("\\end{axis}")
    return "\n".join(lines)


def _render_scatter_axis(
    spec: dict[str, Any],
    *,
    width_cm: float,
    height_cm: float,
    panel_at: tuple[float, float] | None = None,
    panel_name: str | None = None,
) -> str:
    series_list = list(spec.get("series") or [])
    if not series_list:
        raise ValueError("scatter 图型缺少 series 数据。")

    extra_opts: list[str] = [
        "xmajorgrids=true",
        _legend_pos_option(spec.get("legend_pos"), default="south east"),
    ]
    if spec.get("xmin") is not None:
        extra_opts.append(f"xmin={_fmt_coord(float(spec['xmin']))}")
    if spec.get("xmax") is not None:
        extra_opts.append(f"xmax={_fmt_coord(float(spec['xmax']))}")
    if spec.get("ymin") is not None:
        extra_opts.append(f"ymin={_fmt_coord(float(spec['ymin']))}")
    if spec.get("ymax") is not None:
        extra_opts.append(f"ymax={_fmt_coord(float(spec['ymax']))}")

    opts = _base_axis_options(
        spec,
        width_cm=width_cm,
        height_cm=height_cm,
        extra_opts=extra_opts,
        panel_at=panel_at,
        panel_name=panel_name,
    )
    lines = ["\\begin{axis}[", ",\n".join(f"  {o}" for o in opts), "]"]

    all_x: list[float] = []
    all_y: list[float] = []
    show_legend = len(series_list) > 1 or bool(spec.get("show_legend"))
    for idx, s in enumerate(series_list):
        color = f"yfC{idx % 8}"
        xs = [float(v) for v in (s.get("x") or [])]
        ys = [float(v) for v in (s.get("y") or [])]
        m_len = min(len(xs), len(ys))
        xs, ys = xs[:m_len], ys[:m_len]
        all_x.extend(xs)
        all_y.extend(ys)
        marker = str(s.get("marker") or _MARKERS[idx % len(_MARKERS)])
        coord_str = " ".join(f"({_fmt_coord(x_v)},{_fmt_coord(y_v)})" for x_v, y_v in zip(xs, ys))
        lines.append(
            f"  \\addplot [only marks, mark={marker}, mark size=2.3pt, "
            f"color={color}, fill={color}, fill opacity=0.78] coordinates {{ {coord_str} }};"
        )
        if show_legend and s.get("name"):
            lines.append(f"  \\addlegendentry{{{_tex_text(s['name'])}}}")

    if bool(spec.get("regression", True)) and len(all_x) >= 2:
        x_arr = np.asarray(all_x, dtype=float)
        y_arr = np.asarray(all_y, dtype=float)
        if float(np.ptp(x_arr)) > 1e-12:
            slope, intercept = np.polyfit(x_arr, y_arr, 1)
            y_pred = slope * x_arr + intercept
            ss_res = float(np.sum((y_arr - y_pred) ** 2))
            ss_tot = float(np.sum((y_arr - float(np.mean(y_arr))) ** 2))
            r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-12 else 1.0
            r2 = max(0.0, min(1.0, r2))
            x0, x1 = float(np.min(x_arr)), float(np.max(x_arr))
            y0, y1 = float(slope * x0 + intercept), float(slope * x1 + intercept)
            lines.append(
                f"  \\addplot [color=yfInk!75, dashed, line width=1.05pt, forget plot] "
                f"coordinates {{ ({_fmt_coord(x0)},{_fmt_coord(y0)}) ({_fmt_coord(x1)},{_fmt_coord(y1)}) }};"
            )
            anchor = "north west" if slope >= 0 else "north east"
            rel_x = "0.03" if slope >= 0 else "0.97"
            lines.append(
                f"  \\node[anchor={anchor}, draw=black!20, fill=white, fill opacity=0.92, "
                f"text opacity=1, inner sep=3pt, rounded corners=1.5pt, font=\\footnotesize] "
                f"at (rel axis cs:{rel_x},0.96) {{$R^2 = {r2:.3f}$}};"
            )

    lines.append("\\end{axis}")
    return "\n".join(lines)


def _render_single_panel(
    spec: dict[str, Any],
    *,
    width_cm: float,
    height_cm: float,
    panel_at: tuple[float, float] | None = None,
    panel_name: str | None = None,
) -> str:
    ctype = str(spec.get("type") or "line").strip().lower()
    if ctype == "line":
        return _render_line_axis(spec, width_cm=width_cm, height_cm=height_cm, panel_at=panel_at, panel_name=panel_name)
    if ctype == "bar":
        return _render_bar_axis(spec, width_cm=width_cm, height_cm=height_cm, panel_at=panel_at, panel_name=panel_name)
    if ctype == "scatter":
        return _render_scatter_axis(spec, width_cm=width_cm, height_cm=height_cm, panel_at=panel_at, panel_name=panel_name)
    raise ValueError(f"不支持的子图类型：{ctype!r}（可选 line | bar | scatter）")


def _render_groupplot_body(spec: dict[str, Any], *, width_cm: float, height_cm: float) -> str:
    panels = list(spec.get("panels") or [])
    if not panels:
        raise ValueError("groupplot 图型缺少 panels 列表。")
    ncols = max(1, int(spec.get("ncols", 2)))
    hsep_cm = float(spec.get("hsep_cm", 2.2))
    vsep_cm = float(spec.get("vsep_cm", 2.2))
    nrows = int(math.ceil(len(panels) / ncols))
    panel_w = float(spec.get("panel_width_cm", max(6.2, min(8.0, width_cm * 0.68))))
    panel_h = float(spec.get("panel_height_cm", max(4.6, min(6.0, height_cm * 0.78))))

    blocks: list[str] = []
    for idx, pspec in enumerate(panels):
        row = idx // ncols
        col = idx % ncols
        x_cm = col * (panel_w + hsep_cm)
        y_cm = (nrows - 1 - row) * (panel_h + vsep_cm)
        pname = f"yfpanel{idx}"
        blocks.append(
            _render_single_panel(
                pspec,
                width_cm=panel_w,
                height_cm=panel_h,
                panel_at=(x_cm, y_cm),
                panel_name=pname,
            )
        )
        plabel = str(pspec.get("panel_label") or f"({chr(ord('a') + idx)})")
        blocks.append(
            f"\\node[anchor=south west, font=\\bfseries\\small] "
            f"at ([xshift=-0.55cm, yshift=0.32cm]{pname}.north west) {{{_tex_text(plabel)}}};"
        )
    return "\n\n".join(blocks)


def generate_pgfplots_tex(
    spec: dict[str, Any],
    *,
    palette_name: str = "academic-paper",
    width_cm: float = 11.0,
    height_cm: float = 6.8,
) -> dict[str, Any]:
    """根据结构化 spec 生成独立可编译的 standalone .tex 与可直接 \\input{} 嵌入论文的 _snippet.tex。"""
    chart_type = str(spec.get("type") or "line").strip().lower()
    if chart_type not in PGFPLOTS_TYPES:
        raise ValueError(f"不支持的 PGFPlots 图型：{chart_type!r}（可选：{', '.join(PGFPLOTS_TYPES)}）")

    theme = resolve_theme(palette_name=palette_name)
    assert theme is not None
    cjk_needed = has_cjk(json.dumps(spec, ensure_ascii=False))

    color_block = _color_defs_block(theme)
    if chart_type == "groupplot":
        body = _render_groupplot_body(spec, width_cm=width_cm, height_cm=height_cm)
    else:
        body = _render_single_panel(spec, width_cm=width_cm, height_cm=height_cm)

    snippet_tex = (
        f"{color_block}\n"
        "\\begin{tikzpicture}\n"
        f"{body}\n"
        "\\end{tikzpicture}\n"
    )

    cjk_preamble = ""
    if cjk_needed:
        cjk_preamble = (
            "\\usepackage{xeCJK}\n"
            "\\IfFontExistsTF{Microsoft YaHei}{\\setCJKmainfont{Microsoft YaHei}}{%\n"
            "  \\IfFontExistsTF{SimSun}{\\setCJKmainfont{SimSun}}{%\n"
            "    \\IfFontExistsTF{Noto Serif CJK SC}{\\setCJKmainfont{Noto Serif CJK SC}}{}}}\n"
        )

    standalone_tex = (
        "\\documentclass[tikz,border=5pt]{standalone}\n"
        "\\usepackage{pgfplots}\n"
        "\\pgfplotsset{compat=1.18}\n"
        "\\usepackage{amsmath}\n"
        f"{cjk_preamble}"
        "\\begin{document}\n"
        f"{snippet_tex}"
        "\\end{document}\n"
    )

    return {
        "standalone_tex": standalone_tex,
        "snippet_tex": snippet_tex,
        "chart_type": chart_type,
        "has_cjk": cjk_needed,
        "palette": palette_name,
    }


def _find_tex_engine(work_dir: Path) -> tuple[str | None, str | None]:
    engine, exe = latex_builder.detect_tex_engine(work_dir)
    if engine and exe:
        return engine, exe
    return latex_builder.detect_tex_engine(SCRIPT_DIR.parents[1])


def render_pgfplots(
    spec: dict[str, Any],
    out_base: Path | str,
    *,
    palette_name: str = "academic-paper",
    width_cm: float = 11.0,
    height_cm: float = 6.8,
    compile_pdf: bool = True,
    render_png: bool = True,
    dpi: int = 300,
) -> dict[str, Any]:
    """写出 .tex + _snippet.tex，可选调用本地 Tectonic/XeLaTeX 真编译为矢量 PDF 并光栅化 300 DPI PNG。"""
    base = Path(out_base)
    base.parent.mkdir(parents=True, exist_ok=True)

    gen = generate_pgfplots_tex(
        spec,
        palette_name=palette_name,
        width_cm=width_cm,
        height_cm=height_cm,
    )
    tex_path = base.with_suffix(".tex")
    snippet_path = base.with_name(f"{base.stem}_snippet.tex")
    tex_path.write_text(gen["standalone_tex"], encoding="utf-8")
    snippet_path.write_text(gen["snippet_tex"], encoding="utf-8")

    outputs: dict[str, str] = {
        "tex": str(tex_path),
        "snippet_tex": str(snippet_path),
    }

    if not compile_pdf:
        return {
            "ok": True,
            "chart_type": gen["chart_type"],
            "palette": palette_name,
            "has_cjk": gen["has_cjk"],
            "compiled": False,
            "engine": None,
            "pages": 0,
            "outputs": outputs,
        }

    engine, exe = _find_tex_engine(tex_path.parent)
    if not engine or not exe:
        return {
            "ok": False,
            "chart_type": gen["chart_type"],
            "palette": palette_name,
            "has_cjk": gen["has_cjk"],
            "compiled": False,
            "engine": "missing-tex-compiler",
            "pages": 0,
            "outputs": outputs,
            "error": "未检测到 tectonic/xelatex 编译器，请先安装 Tectonic 或加 --no-compile 仅输出 .tex。",
        }

    tex_env = latex_builder._build_tex_env()
    if engine == "tectonic":
        cmd = [exe, "--keep-logs", str(tex_path.name), "--outdir", str(tex_path.parent)]
    else:
        cmd = [exe, "-interaction=nonstopmode", "-halt-on-error", str(tex_path.name)]

    proc = subprocess.run(
        cmd,
        cwd=tex_path.parent,
        env=tex_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    pdf_path = tex_path.with_suffix(".pdf")
    if proc.returncode != 0 or not pdf_path.is_file():
        return {
            "ok": False,
            "chart_type": gen["chart_type"],
            "palette": palette_name,
            "has_cjk": gen["has_cjk"],
            "compiled": False,
            "engine": engine,
            "returncode": proc.returncode,
            "pages": 0,
            "outputs": outputs,
            "stdout": (proc.stdout or "")[-1500:],
            "stderr": (proc.stderr or "")[-1500:],
        }

    outputs["pdf"] = str(pdf_path)
    pages = count_pdf_pages(pdf_path)

    if render_png:
        png_path = tex_path.with_suffix(".png")
        pymupdf = import_pymupdf()
        doc = pymupdf.open(str(pdf_path))
        try:
            page = doc[0]
            pix = page.get_pixmap(dpi=int(dpi), alpha=False)
            pix.save(str(png_path))
        finally:
            doc.close()
        outputs["png"] = str(png_path)

    return {
        "ok": True,
        "chart_type": gen["chart_type"],
        "palette": palette_name,
        "has_cjk": gen["has_cjk"],
        "compiled": True,
        "engine": engine,
        "pages": pages,
        "outputs": outputs,
    }


def pgfplots_from_data(
    data_path: Path | str,
    out_base: Path | str,
    *,
    chart_type: str = "auto",
    sheet: str | None = None,
    title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    palette_name: str = "academic-paper",
    width_cm: float = 11.0,
    height_cm: float = 6.8,
    compile_pdf: bool = True,
    render_png: bool = True,
    dpi: int = 300,
) -> dict[str, Any]:
    """复用 data_to_chart 从原始 .csv/.tsv/.xlsx 直接推断并生成编译 PGFPlots 矢量科研图。"""
    raw = data_to_chart._load_tabular_raw(data_path, sheet=sheet)
    inspection = data_to_chart.inspect_tabular_data(data_path, sheet=sheet)
    headers: list[str] = raw["headers"]
    rows: list[list[Any]] = raw["rows"]
    cols = inspection["columns"]

    time_cols = [c["name"] for c in cols if c["role"] == "time"]
    cat_cols = [c["name"] for c in cols if c["role"] in ("category", "group")]
    num_cols = [c["name"] for c in cols if c["role"] == "numeric"]

    ctype = str(chart_type or "auto").strip().lower()
    if ctype == "auto":
        if time_cols and num_cols:
            ctype = "line"
        elif cat_cols and num_cols:
            ctype = "bar"
        elif len(num_cols) >= 2:
            ctype = "scatter"
        else:
            ctype = "bar"

    if ctype not in ("line", "bar", "scatter"):
        raise ValueError(f"表格直出不支持图型：{ctype!r}（可选 auto | line | bar | scatter）")

    eff_title = title or inspection.get("title") or Path(data_path).stem

    if ctype == "line":
        x_name = time_cols[0] if time_cols else (cat_cols[0] if cat_cols else (num_cols[0] if len(num_cols) >= 2 else None))
        y_names = [c for c in num_cols if c != x_name][:6]
        if not y_names:
            raise ValueError("未能找到可绘制折线图的数值列。")
        xi = data_to_chart._col_index(headers, x_name) if x_name else None
        x_vals = (
            [data_to_chart._clean_text(v) for v in data_to_chart._extract_col_values(rows, xi)]
            if xi is not None
            else [str(i + 1) for i in range(len(rows))]
        )
        series_out: list[dict[str, Any]] = []
        for yn in y_names:
            yi = data_to_chart._col_index(headers, yn)
            assert yi is not None
            vals = [0.0 if not math.isfinite(v) else float(v) for v in data_to_chart._extract_numeric_series(rows, yi)]
            series_out.append({"name": yn, "values": vals})
        spec: dict[str, Any] = {
            "type": "line",
            "title": eff_title,
            "xlabel": xlabel or (x_name or ""),
            "ylabel": ylabel or (y_names[0] if len(y_names) == 1 else ""),
            "x": x_vals,
            "series": series_out,
        }
    elif ctype == "bar":
        x_name = cat_cols[0] if cat_cols else (time_cols[0] if time_cols else None)
        y_names = num_cols[:4]
        if not y_names:
            raise ValueError("未能找到可绘制柱状图的数值列。")
        xi = data_to_chart._col_index(headers, x_name) if x_name else None
        cats = (
            [data_to_chart._clean_text(v) for v in data_to_chart._extract_col_values(rows, xi)]
            if xi is not None
            else [f"#{i + 1}" for i in range(len(rows))]
        )
        series_out = []
        for yn in y_names:
            yi = data_to_chart._col_index(headers, yn)
            assert yi is not None
            vals = [0.0 if not math.isfinite(v) else float(v) for v in data_to_chart._extract_numeric_series(rows, yi)]
            series_out.append({"name": yn, "values": vals})
        spec = {
            "type": "bar",
            "title": eff_title,
            "xlabel": xlabel or (x_name or ""),
            "ylabel": ylabel or (y_names[0] if len(y_names) == 1 else ""),
            "categories": cats,
            "series": series_out,
        }
    else:
        if len(num_cols) < 2:
            raise ValueError("scatter 图型需要至少 2 个数值列。")
        x_name, y_name = num_cols[0], num_cols[1]
        xi = data_to_chart._col_index(headers, x_name)
        yi = data_to_chart._col_index(headers, y_name)
        assert xi is not None and yi is not None
        xs_raw = data_to_chart._extract_numeric_series(rows, xi)
        ys_raw = data_to_chart._extract_numeric_series(rows, yi)
        xs, ys = [], []
        for xv, yv in zip(xs_raw, ys_raw):
            if math.isfinite(xv) and math.isfinite(yv):
                xs.append(float(xv))
                ys.append(float(yv))
        spec = {
            "type": "scatter",
            "title": eff_title,
            "xlabel": xlabel or x_name,
            "ylabel": ylabel or y_name,
            "regression": True,
            "series": [{"name": f"{y_name} vs {x_name}", "x": xs, "y": ys}],
        }

    res = render_pgfplots(
        spec,
        out_base,
        palette_name=palette_name,
        width_cm=width_cm,
        height_cm=height_cm,
        compile_pdf=compile_pdf,
        render_png=render_png,
        dpi=dpi,
    )
    res["source_data"] = str(Path(data_path))
    res["spec"] = spec
    return res


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design v5.4.0 纯矢量 LaTeX PGFPlots 科研出图引擎（本地 Tectonic 真编译）"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_list = sub.add_parser("list", help="列出支持的 PGFPlots 图型与推荐色板")
    p_list.add_argument("--json", action="store_true", help="输出标准 JSON")

    p_ren = sub.add_parser("render", help="从 JSON 规范或 CSV/TSV/XLSX 数据生成并编译 PGFPlots")
    p_ren.add_argument("spec_or_data", type=Path, help="输入 .json 规范或 .csv/.tsv/.xlsx 数据文件")
    p_ren.add_argument("--out", required=True, type=Path, help="输出文件基路径（不含扩展名）")
    p_ren.add_argument("--type", dest="chart_type", default="auto", choices=["auto", *PGFPLOTS_TYPES])
    p_ren.add_argument("--palette", default="academic-paper", choices=sorted(ALL_PALETTES.keys()))
    p_ren.add_argument("--width-cm", type=float, default=11.0)
    p_ren.add_argument("--height-cm", type=float, default=6.8)
    p_ren.add_argument("--no-compile", action="store_true", help="仅生成 .tex 与 _snippet.tex，跳过 PDF 编译")
    p_ren.add_argument("--no-png", action="store_true", help="跳过 300 DPI PNG 预览图导出")
    p_ren.add_argument("--dpi", type=int, default=300)
    p_ren.add_argument("--sheet", default=None, help="可选：Excel 工作表名称")
    p_ren.add_argument("--title", default="")
    p_ren.add_argument("--xlabel", default="")
    p_ren.add_argument("--ylabel", default="")
    p_ren.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)

    if args.cmd == "list":
        payload = {
            "ok": True,
            "chart_types": list(PGFPLOTS_TYPES),
            "default_palette": "academic-paper",
            "palettes": sorted(ALL_PALETTES.keys()),
        }
        if args.json:
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            print(f"支持 PGFPlots 图型：{', '.join(PGFPLOTS_TYPES)}")
        return 0

    if args.cmd == "render":
        src = Path(args.spec_or_data)
        suffix = src.suffix.lower()
        if suffix in (".csv", ".tsv", ".xlsx", ".xlsm"):
            res = pgfplots_from_data(
                src,
                args.out,
                chart_type=args.chart_type,
                sheet=args.sheet,
                title=args.title,
                xlabel=args.xlabel,
                ylabel=args.ylabel,
                palette_name=args.palette,
                width_cm=args.width_cm,
                height_cm=args.height_cm,
                compile_pdf=not args.no_compile,
                render_png=not args.no_png,
                dpi=args.dpi,
            )
        else:
            spec = read_json(src)
            if args.chart_type != "auto":
                spec["type"] = args.chart_type
            if args.title:
                spec["title"] = args.title
            if args.xlabel:
                spec["xlabel"] = args.xlabel
            if args.ylabel:
                spec["ylabel"] = args.ylabel
            res = render_pgfplots(
                spec,
                args.out,
                palette_name=args.palette,
                width_cm=args.width_cm,
                height_cm=args.height_cm,
                compile_pdf=not args.no_compile,
                render_png=not args.no_png,
                dpi=args.dpi,
            )
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"PGFPlots [{res.get('chart_type')}] -> {res.get('outputs')}")
        return 0 if res.get("ok") else 1

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
