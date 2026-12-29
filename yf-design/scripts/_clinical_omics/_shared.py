"""临床与组学科研图共享内核（文本清洗、配色解析、显著性格式化与发散色带）。"""
from __future__ import annotations

import math
from pathlib import Path
import re
import sys
from typing import Any

import numpy as np
from scipy.cluster.hierarchy import dendrogram, linkage
from scipy import stats as sp_stats

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import figure_advanced
import palette
import stats_engine

def _sanitize(text: Any) -> str:
    """复用 figure_advanced 文本清洗逻辑，避免中文字体下 Unicode 下标豆腐块。"""
    return figure_advanced.sanitize_mpl_text(text)


def _has_cjk(text: Any) -> bool:
    """检测文本中是否包含中文字符（用于自动切换中英文默认标注）。"""
    return bool(re.search(r"[\u4e00-\u9fff]", str(text or "")))


def _fmt_signed(val: float, decimals: int = 2) -> str:
    """格式化带正负号的数值，并将负号统一为 Unicode 真减号 U+2212。"""
    return f"{float(val):+.{decimals}f}".replace("-", "\u2212")


def _format_p_mathtext(p: float | None) -> str:
    """生成带斜体 p 的顶刊规范 mathtext 字符串（如 $p < 0.001$ 或 $p = 0.042$）。"""
    if p is None or not math.isfinite(float(p)):
        return "$p = \\mathrm{N/A}$"
    pv = float(p)
    if pv < 0.0001:
        return "$p < 0.0001$"
    if pv < 0.001:
        return "$p < 0.001$"
    if pv < 0.01:
        return f"$p = {pv:.4f}$"
    return f"$p = {pv:.3f}$"


def _build_diverging_cmap(low_hex: str, mid_hex: str, high_hex: str):
    """构建学术出版级对称发散色图（深海蓝 — 柔白 — 暖赤陶），杜绝默认刺眼 rainbow/jet。"""
    from matplotlib.colors import LinearSegmentedColormap

    def _to_unit(hx: str, fb: str) -> tuple[float, float, float]:
        r, g, b = palette._parse_hex(hx, fallback=fb)
        return (r / 255.0, g / 255.0, b / 255.0)

    c_lo = _to_unit(low_hex, "1F4E79")
    c_mid = _to_unit(mid_hex, "F8F9FA")
    c_hi = _to_unit(high_hex, "B83B2A")
    c_lo_soft = tuple(c_lo[i] * 0.48 + c_mid[i] * 0.52 for i in range(3))
    c_hi_soft = tuple(c_hi[i] * 0.48 + c_mid[i] * 0.52 for i in range(3))
    return LinearSegmentedColormap.from_list(
        "yf_academic_diverging",
        [c_lo, c_lo_soft, c_mid, c_hi_soft, c_hi],
        N=256,
    )


def _format_compact_num(val: float) -> str:
    """紧凑格式化刻度与流量数值。"""
    fv = float(val)
    if not math.isfinite(fv):
        return f"{fv:g}"
    if abs(fv - round(fv)) < 1e-6:
        return str(int(round(fv)))
    if abs(fv) >= 10.0:
        return f"{fv:.1f}"
    return f"{fv:.2f}"


def _mix_hex(hex_a: str, hex_b: str, weight_b: float = 0.85) -> str:
    """将两种十六进制颜色按线性权重混合（weight_b 为 hex_b 占比），返回标准 #RRGGBB。"""
    ra, ga, ba = palette._parse_hex(hex_a, fallback="1F4E79")
    rb, gb, bb = palette._parse_hex(hex_b, fallback="FFFFFF")
    wb = max(0.0, min(1.0, float(weight_b)))
    wa = 1.0 - wb
    r = int(round(ra * wa + rb * wb))
    g = int(round(ga * wa + gb * wb))
    b = int(round(ba * wa + bb * wb))
    return f"#{r:02X}{g:02X}{b:02X}"


def _char_display_units(ch: str) -> float:
    """估算单字符显示宽度（CJK 宽字符约 1.85，ASCII 约 1.0）。"""
    o = ord(ch)
    if (
        0x4E00 <= o <= 0x9FFF
        or 0x3400 <= o <= 0x4DBF
        or 0x3000 <= o <= 0x303F
        or 0xFF00 <= o <= 0xFFEF
    ):
        return 1.85
    return 1.0


def _resolve_colors_and_theme(
    pal: Any = None,
    theme: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, Any]]:
    """统一解析独立调用时的调色板参数（支持 list[str]、theme 字典、色板名称或 None）。"""
    resolved_theme = theme
    if resolved_theme is None:
        if isinstance(pal, dict) and "semantic" in pal and "ink" in pal:
            resolved_theme = pal
        elif isinstance(pal, str) and pal.strip():
            resolved_theme = palette.resolve_theme(palette_name=pal.strip())
        else:
            resolved_theme = palette.resolve_theme(palette_name="academic-paper")
    assert resolved_theme is not None

    if isinstance(pal, (list, tuple)) and pal:
        colors = [str(c) for c in pal]
    elif isinstance(pal, dict) and pal.get("series"):
        colors = [str(c) for c in pal["series"]]
    else:
        colors = list(
            resolved_theme.get("series")
            or resolved_theme.get("categorical")
            or ["#2B5B84", "#C0563E", "#3B7A57", "#8B5E83", "#C28B2E", "#4A7C9B", "#6D597A"]
        )
    return colors, resolved_theme


def plt_max_n_locator(nbins: int, *, integer: bool = False):
    """按需返回 matplotlib MaxNLocator，避免顶层重导入。"""
    from matplotlib.ticker import MaxNLocator
    return MaxNLocator(nbins=nbins, integer=integer)
