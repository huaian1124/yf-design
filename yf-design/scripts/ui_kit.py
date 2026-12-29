"""yf-design v5.1.0 UI 审美与前端设计系统工具箱：W3C DTCG 令牌导出、反 AI 味 UI 骨架与改版前后对比看板（零外部依赖）。"""
from __future__ import annotations

import argparse
import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _common import configure_utf8_stdio, read_json, write_json
import palette

UI_TEMPLATES: tuple[str, ...] = ("landing", "dashboard", "docs", "pricing")

MONO_FONT_STACK: str = (
    "'JetBrains Mono', 'Cascadia Mono', 'SFMono-Regular', Consolas, "
    "'Liberation Mono', ui-monospace, monospace"
)


def _count_dtcg_tokens(node: Any) -> int:
    if isinstance(node, dict):
        if "$value" in node:
            return 1
        return sum(_count_dtcg_tokens(v) for k, v in node.items() if not str(k).startswith("$"))
    return 0


def _count_css_vars(css_text: str, *, first_block_only: bool = False) -> int:
    target = css_text
    if first_block_only:
        m = re.search(r":root\s*\{([^}]*)\}", css_text, re.DOTALL)
        target = m.group(1) if m else css_text
    return len(re.findall(r"^\s*--[a-zA-Z0-9_-]+\s*:", target, re.MULTILINE))

SPACING_SCALE: tuple[tuple[str, str, str], ...] = (
    ("xs", "4px", "极小内距与图标微调"),
    ("sm", "8px", "8px 基础栅格单元"),
    ("md", "16px", "标准组件内边距与段落间距"),
    ("lg", "24px", "卡片区块内距与栏间呼吸"),
    ("xl", "32px", "模块分组间距"),
    ("2xl", "48px", "页面主章节留白"),
)

TYPE_SCALE: tuple[tuple[str, str, str, str], ...] = (
    ("4xl", "49px", "1.12", "页面主标题 Display"),
    ("3xl", "39px", "1.15", "核心章节标题 Heading 1"),
    ("2xl", "31px", "1.20", "次级标题 Heading 2"),
    ("xl", "25px", "1.25", "卡片组标题 Heading 3"),
    ("lg", "20px", "1.35", "导语与重点摘要 Lead"),
    ("base", "16px", "1.55", "标准正文 Body（不低于 16px）"),
    ("sm", "15px", "1.50", "辅助说明与表格正文"),
    ("xs", "14px", "1.45", "徽章、元信息与脚注"),
)

FLUID_TYPE_SCALE: tuple[tuple[str, float, float, str], ...] = (
    ("xs", 13.0, 14.0, "流体徽章与辅助元信息"),
    ("sm", 14.0, 15.0, "流体辅助正文与表格字号"),
    ("base", 16.0, 17.0, "流体标准正文（320px 起不低于 16px）"),
    ("lg", 18.0, 21.0, "流体导语与重点摘要"),
    ("xl", 21.0, 26.0, "流体卡片组标题 Heading 3"),
    ("2xl", 25.0, 33.0, "流体次级标题 Heading 2"),
    ("3xl", 30.0, 42.0, "流体核心章节标题 Heading 1"),
    ("4xl", 36.0, 52.0, "流体展示级主标题 Display"),
)

FLUID_SPACE_SCALE: tuple[tuple[str, float, float, str], ...] = (
    ("xs", 4.0, 6.0, "流体极小内距与图标微调"),
    ("sm", 8.0, 12.0, "流体紧凑间距单元"),
    ("md", 14.0, 20.0, "流体标准组件内边距与段落间距"),
    ("lg", 20.0, 28.0, "流体卡片区块内距与栏间呼吸"),
    ("xl", 28.0, 40.0, "流体模块分组间距"),
    ("2xl", 40.0, 64.0, "流体页面主章节留白"),
)


def compute_utopia_clamp(
    min_px: float,
    max_px: float,
    *,
    min_vw: int = 320,
    max_vw: int = 1440,
    root_px: float = 16.0,
) -> str:
    """按 utopia.fyi 标准线性插值公式计算无断点流体 clamp() CSS 值。"""
    if isinstance(min_vw, bool) or isinstance(max_vw, bool) or min_vw <= 0 or max_vw <= min_vw:
        raise ValueError(f"视口范围非法：须满足 max_vw > min_vw > 0（当前 min_vw={min_vw}, max_vw={max_vw}）。")
    if isinstance(min_px, bool) or isinstance(max_px, bool) or min_px <= 0 or max_px < min_px:
        raise ValueError(f"字号/间距范围非法：须满足 max_px >= min_px > 0（当前 min_px={min_px}, max_px={max_px}）。")
    if isinstance(root_px, bool) or root_px <= 0:
        raise ValueError(f"根字号 root_px 必须大于 0（当前 root_px={root_px}）。")

    slope = (float(max_px) - float(min_px)) / (float(max_vw) - float(min_vw))
    y_intercept_rem = (float(min_px) - slope * float(min_vw)) / float(root_px)
    vw_coeff = slope * 100.0
    min_rem = float(min_px) / float(root_px)
    max_rem = float(max_px) / float(root_px)

    if y_intercept_rem < 0.0:
        preferred = f"{vw_coeff:.4f}vw - {abs(y_intercept_rem):.4f}rem"
    else:
        preferred = f"{y_intercept_rem:.4f}rem + {vw_coeff:.4f}vw"
    return f"clamp({min_rem:.4f}rem, {preferred}, {max_rem:.4f}rem)"

RADIUS_SCALE: tuple[tuple[str, str, str], ...] = (
    ("sm", "6px", "徽章、代码标签与紧凑控件"),
    ("md", "10px", "按钮、输入框与局部容器"),
    ("lg", "16px", "卡片、面板与对话框"),
    ("pill", "999px", "胶囊切换与状态标签"),
)


def _oklch_desc(hex_str: str, prefix: str = "") -> str:
    L, C, h = palette.hex_to_oklch(hex_str)
    label = f"OKLCH({L:.3f}, {C:.3f}, {h:.1f}deg)"
    return f"{prefix} {label}".strip() if prefix else label


def _extended_accent_scale(accent_hex: str, base_scale: dict[str, str]) -> dict[str, str]:
    scale = {k: palette.nudge_away_from_tailwind(v) for k, v in base_scale.items()}
    if "950" not in scale:
        _, aC, ah = palette.hex_to_oklch(accent_hex)
        base_c = max(0.055, min(0.24, aC))
        scale["950"] = palette.nudge_away_from_tailwind(palette.oklch_to_hex(0.18, base_c * 0.36, ah))
    ordered_keys = ("50", "100", "200", "300", "400", "500", "600", "700", "800", "900", "950")
    return {k: scale[k] for k in ordered_keys if k in scale}


def _resolve_dual_theme(
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | None = None,
    font_style: str | None = None,
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """统一解析预设色板、单种子动态主题、自定义强调色或参考图，构造浅/深双模式全量安全令牌。"""
    fs_key = str(font_style or "editorial-tech").strip().lower()
    if fs_key not in palette.FONT_PRESETS:
        raise ValueError(f"未知字体预设 {fs_key!r}，可选：{', '.join(palette.FONT_PRESETS)}")

    light_bg: str | None = None
    light_ink: str | None = None
    dark_bg: str | None = None
    dark_ink: str | None = None
    resolved_seed_hex: str | None = None
    resolved_seed_scheme: str | None = None

    if seed_hex:
        light_pal = palette.generate_theme_from_seed(seed_hex, scheme=seed_scheme, polarity="light")
        dark_pal = palette.generate_theme_from_seed(seed_hex, scheme=seed_scheme, polarity="dark")
        accent = palette.nudge_away_from_tailwind(light_pal["accent"])
        resolved_seed_hex = str(light_pal["seed_hex"])
        resolved_seed_scheme = str(light_pal["scheme"])
        source_label = f"seed:{resolved_seed_hex}:{resolved_seed_scheme}"
    else:
        if reference_image is not None:
            import extract_palette

            dna = extract_palette.extract_visual_dna(Path(reference_image), font_style=fs_key)
            theme_raw = dna["theme"]
            accent = palette.nudge_away_from_tailwind(theme_raw["accent"])
            if dna.get("polarity") == "dark":
                dark_bg = palette.nudge_away_from_tailwind(theme_raw["bg"])
                dark_ink = palette.nudge_away_from_tailwind(theme_raw["ink"])
            else:
                light_bg = palette.nudge_away_from_tailwind(theme_raw["bg"])
                light_ink = palette.nudge_away_from_tailwind(theme_raw["ink"])
            source_label = f"reference:{Path(reference_image).name}"
        elif accent_hex:
            accent = palette.nudge_away_from_tailwind(palette.format_hex(accent_hex))
            source_label = f"custom:{accent}"
        else:
            resolved = palette.resolve_theme(palette_name=palette_name, font_style=fs_key)
            assert resolved is not None
            accent = palette.nudge_away_from_tailwind(resolved["accent"])
            if resolved.get("polarity") == "dark":
                dark_bg = palette.nudge_away_from_tailwind(resolved["bg"])
                dark_ink = palette.nudge_away_from_tailwind(resolved["ink"])
            else:
                light_bg = palette.nudge_away_from_tailwind(resolved["bg"])
                light_ink = palette.nudge_away_from_tailwind(resolved["ink"])
            source_label = str(resolved.get("palette_name") or palette_name)

        light_pal = palette.build_poster_palette(accent, "light", bg_hex=light_bg, ink_hex=light_ink)
        dark_pal = palette.build_poster_palette(accent, "dark", bg_hex=dark_bg, ink_hex=dark_ink)

    light_vars = palette.build_mode_vars(light_pal, is_dark=False)
    dark_vars = palette.build_mode_vars(dark_pal, is_dark=True)

    _, aC, ah = palette.hex_to_oklch(accent)
    accent_soft_l = palette.nudge_away_from_tailwind(
        palette.oklch_to_hex(0.94, min(0.045, max(0.022, aC * 0.35)), ah)
    )
    accent_border_l = palette.nudge_away_from_tailwind(
        palette.oklch_to_hex(0.80, min(0.085, max(0.040, aC * 0.55)), ah)
    )
    accent_soft_fg_l = palette.ensure_contrast(
        light_vars["--accent"], accent_soft_l, dark_bg=False, min_ratio=4.85
    )
    light_vars["--accent-soft"] = accent_soft_l
    light_vars["--accent-border"] = accent_border_l
    light_vars["--accent-soft-fg"] = accent_soft_fg_l
    # WCAG 2.2 SC 1.4.11：交互控件边界与表面对比度严格 >= 3.2:1
    light_vars["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(light_vars["--border-strong"], light_vars["--surface"], dark_bg=False, min_ratio=3.2)
    )

    accent_soft_d = palette.nudge_away_from_tailwind(
        palette.oklch_to_hex(0.25, min(0.050, max(0.025, aC * 0.38)), ah)
    )
    accent_border_d = palette.nudge_away_from_tailwind(
        palette.oklch_to_hex(0.42, min(0.095, max(0.045, aC * 0.55)), ah)
    )
    accent_soft_fg_d = palette.ensure_contrast(
        dark_vars["--accent"], accent_soft_d, dark_bg=True, min_ratio=4.85
    )
    dark_vars["--accent-soft"] = accent_soft_d
    dark_vars["--accent-border"] = accent_border_d
    dark_vars["--accent-soft-fg"] = accent_soft_fg_d
    dark_vars["--border-strong"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast(dark_vars["--border-strong"], dark_vars["--surface"], dark_bg=True, min_ratio=3.2)
    )

    accent_scale = _extended_accent_scale(accent, light_pal["accent_scale"])
    neutral_scale = {
        k: palette.nudge_away_from_tailwind(v)
        for k, v in light_pal["neutral_scale"].items()
    }
    fonts = palette.FONT_PRESETS[fs_key]

    wcag_checks = {
        "light_fg_bg": palette.check_wcag_contrast(light_vars["--fg"], light_vars["--bg"]),
        "light_fg_surface": palette.check_wcag_contrast(light_vars["--fg"], light_vars["--surface"]),
        "light_sec_bg": palette.check_wcag_contrast(light_vars["--fg-sec"], light_vars["--bg"]),
        "light_muted_bg": palette.check_wcag_contrast(light_vars["--fg-muted"], light_vars["--bg"]),
        "light_accent_bg": palette.check_wcag_contrast(light_vars["--accent"], light_vars["--bg"]),
        "light_btn": palette.check_wcag_contrast(light_vars["--accent-btn-fg"], light_vars["--accent-btn-bg"]),
        "dark_fg_bg": palette.check_wcag_contrast(dark_vars["--fg"], dark_vars["--bg"]),
        "dark_fg_surface": palette.check_wcag_contrast(dark_vars["--fg"], dark_vars["--surface"]),
        "dark_sec_bg": palette.check_wcag_contrast(dark_vars["--fg-sec"], dark_vars["--bg"]),
        "dark_muted_bg": palette.check_wcag_contrast(dark_vars["--fg-muted"], dark_vars["--bg"]),
        "dark_accent_bg": palette.check_wcag_contrast(dark_vars["--accent"], dark_vars["--bg"]),
        "dark_btn": palette.check_wcag_contrast(dark_vars["--accent-btn-fg"], dark_vars["--accent-btn-bg"]),
    }

    return {
        "source": source_label,
        "accent": accent,
        "seed_hex": resolved_seed_hex,
        "seed_scheme": resolved_seed_scheme,
        "font_style": fs_key,
        "fonts": fonts,
        "accent_scale": accent_scale,
        "neutral_scale": neutral_scale,
        "light_pal": light_pal,
        "dark_pal": dark_pal,
        "light_vars": light_vars,
        "dark_vars": dark_vars,
        "wcag_checks": wcag_checks,
    }


def _css_lines(mapping: dict[str, str], indent: str = "  ") -> str:
    return "\n".join(f"{indent}{k}: {v};" for k, v in mapping.items())


def _build_dtcg_payload(bundle: dict[str, Any], brand_name: str) -> dict[str, Any]:
    def _sem_block(mode_vars: dict[str, str], mode_label: str) -> dict[str, Any]:
        key_map = (
            ("bg", "--bg", f"{mode_label}主画布背景"),
            ("surface", "--surface", f"{mode_label}卡片一级表面"),
            ("surface-alt", "--surface-alt", f"{mode_label}次级衬底表面"),
            ("fg", "--fg", f"{mode_label}主文字前景（WCAG AAA）"),
            ("fg-sec", "--fg-sec", f"{mode_label}次级正文前景（WCAG AA）"),
            ("fg-muted", "--fg-muted", f"{mode_label}辅助元信息前景（WCAG AA）"),
            ("accent", "--accent", f"{mode_label}品牌强调色"),
            ("accent-fg", "--accent-btn-fg", f"{mode_label}强调按钮前景色"),
            ("border", "--border", f"{mode_label}常规分隔边框"),
            ("pass-bg", "--pass-bg", f"{mode_label}通过状态底色"),
            ("pass-fg", "--pass-fg", f"{mode_label}通过状态文字色"),
            ("warn-bg", "--warn-bg", f"{mode_label}预警状态底色"),
            ("warn-fg", "--warn-fg", f"{mode_label}预警状态文字色"),
            ("fail-bg", "--fail-bg", f"{mode_label}错误状态底色"),
            ("fail-fg", "--fail-fg", f"{mode_label}错误状态文字色"),
        )
        return {
            name: {
                "$type": "color",
                "$value": mode_vars[css_key],
                "$description": f"{desc} · {_oklch_desc(mode_vars[css_key])}",
            }
            for name, css_key, desc in key_map
        }

    fonts = bundle["fonts"]
    light_pal = bundle["light_pal"]
    sr, sg, sb = palette.parse_hex(light_pal["shadow_tint"])
    return {
        "$description": f"{brand_name} — W3C DTCG 规范设计令牌（来源：{bundle['source']}，零 Tailwind 默认色）",
        "color": {
            "primitive": {
                "accent": {
                    step: {
                        "$type": "color",
                        "$value": hx,
                        "$description": _oklch_desc(hx, f"品牌主色 {step}"),
                    }
                    for step, hx in bundle["accent_scale"].items()
                },
                "neutral": {
                    step: {
                        "$type": "color",
                        "$value": hx,
                        "$description": _oklch_desc(hx, f"品牌微染中性灰 {step}"),
                    }
                    for step, hx in bundle["neutral_scale"].items()
                },
            },
            "semantic": {
                "light": _sem_block(bundle["light_vars"], "浅色模式"),
                "dark": _sem_block(bundle["dark_vars"], "深色模式"),
            },
        },
        "typography": {
            "font-display": {
                "$type": "fontFamily",
                "$value": fonts["display"],
                "$description": "展示级大标字体栈",
            },
            "font-body": {
                "$type": "fontFamily",
                "$value": fonts["sans"],
                "$description": "高可读正文无衬线字体栈",
            },
            "font-mono": {
                "$type": "fontFamily",
                "$value": MONO_FONT_STACK,
                "$description": "精密数字与代码真等宽字体栈",
            },
            "size": {
                name: {
                    "$type": "dimension",
                    "$value": size_px,
                    "$description": f"{desc}（建议行高 {lh}）",
                }
                for name, size_px, lh, desc in TYPE_SCALE
            },
        },
        "spacing": {
            name: {"$type": "dimension", "$value": val, "$description": desc}
            for name, val, desc in SPACING_SCALE
        },
        "fluidTypography": {
            name: {
                "$type": "dimension",
                "$value": compute_utopia_clamp(min_px, max_px),
                "$description": f"{desc}（{min_px:g}px→{max_px:g}px @ 320–1440px）",
            }
            for name, min_px, max_px, desc in FLUID_TYPE_SCALE
        },
        "fluidSpacing": {
            name: {
                "$type": "dimension",
                "$value": compute_utopia_clamp(min_px, max_px),
                "$description": f"{desc}（{min_px:g}px→{max_px:g}px @ 320–1440px）",
            }
            for name, min_px, max_px, desc in FLUID_SPACE_SCALE
        },
        "radius": {
            name: {"$type": "dimension", "$value": val, "$description": desc}
            for name, val, desc in RADIUS_SCALE
        },
        "elevation": {
            "sm": {
                "$type": "shadow",
                "$value": f"0 2px 8px rgba({sr},{sg},{sb},0.08)",
                "$description": "轻量浮层与卡片边缘阴影",
            },
            "md": {
                "$type": "shadow",
                "$value": light_pal["shadow_soft"],
                "$description": "中度抬升容器柔影",
            },
            "lg": {
                "$type": "shadow",
                "$value": light_pal["shadow_elevated"],
                "$description": "对话框与高阶浮层柔影",
            },
        },
    }


def _build_tokens_css(bundle: dict[str, Any]) -> str:
    fonts = bundle["fonts"]
    sr, sg, sb = palette.parse_hex(bundle["light_pal"]["shadow_tint"])
    scale_lines: list[str] = []
    for k, v in bundle["accent_scale"].items():
        scale_lines.append(f"  --accent-{k}: {v};")
    for k, v in bundle["neutral_scale"].items():
        scale_lines.append(f"  --neutral-{k}: {v};")
    fluid_type_lines = [
        f"  --text-fluid-{name}: {compute_utopia_clamp(min_px, max_px)};"
        for name, min_px, max_px, _ in FLUID_TYPE_SCALE
    ]
    fluid_space_lines = [
        f"  --space-fluid-{name}: {compute_utopia_clamp(min_px, max_px)};"
        for name, min_px, max_px, _ in FLUID_SPACE_SCALE
    ]
    base_lines = [
        "  color-scheme: light dark;",
        _css_lines(bundle["light_vars"]),
        "\n".join(scale_lines),
        f"  --font-display: {fonts['display']};",
        f"  --font-body: {fonts['sans']};",
        f"  --font-mono: {MONO_FONT_STACK};",
        "\n".join(fluid_type_lines),
        "  --space-xs: 4px;",
        "  --space-sm: 8px;",
        "  --space-md: 16px;",
        "  --space-lg: 24px;",
        "  --space-xl: 32px;",
        "  --space-2xl: 48px;",
        "\n".join(fluid_space_lines),
        "  --radius-sm: 6px;",
        "  --radius-md: 10px;",
        "  --radius-lg: 16px;",
        "  --radius-pill: 999px;",
        f"  --elevation-sm: 0 2px 8px rgba({sr},{sg},{sb},0.08);",
        f"  --elevation-md: {bundle['light_pal']['shadow_soft']};",
        f"  --elevation-lg: {bundle['light_pal']['shadow_elevated']};",
    ]
    dark_css = _css_lines(bundle["dark_vars"])
    light_css = _css_lines(bundle["light_vars"])
    return (
        "/* Generated by yf-design ui_kit.py — OKLCH dual-mode design tokens */\n"
        ":root {\n"
        + "\n".join(base_lines)
        + "\n}\n\n"
        "@media (prefers-color-scheme: dark) {\n"
        "  :root:not([data-theme=\"light\"]) {\n"
        "    color-scheme: dark;\n"
        + "\n".join("  " + line for line in dark_css.splitlines())
        + "\n  }\n"
        "}\n\n"
        ":root[data-theme=\"dark\"] {\n"
        "  color-scheme: dark;\n"
        + dark_css
        + "\n}\n\n"
        ":root[data-theme=\"light\"] {\n"
        "  color-scheme: light;\n"
        + light_css
        + "\n}\n\n"
        ":focus-visible {\n"
        "  outline: 2px solid var(--focus-ring);\n"
        "  outline-offset: 2px;\n"
        "}\n"
    )


def _build_tailwind_v4_css(bundle: dict[str, Any]) -> str:
    lv = bundle["light_vars"]
    fonts = bundle["fonts"]
    sr, sg, sb = palette.parse_hex(bundle["light_pal"]["shadow_tint"])
    lines = [
        "/* Generated by yf-design ui_kit.py — Tailwind CSS v4 @theme (zero default Tailwind slate/blue) */",
        "@theme {",
    ]
    for step, hx in bundle["accent_scale"].items():
        lines.append(f"  --color-brand-{step}: {hx};")
    for step, hx in bundle["neutral_scale"].items():
        lines.append(f"  --color-neutral-{step}: {hx};")
    lines.extend([
        f"  --color-bg: {lv['--bg']};",
        f"  --color-surface: {lv['--surface']};",
        f"  --color-surface-alt: {lv['--surface-alt']};",
        f"  --color-fg: {lv['--fg']};",
        f"  --color-fg-sec: {lv['--fg-sec']};",
        f"  --color-fg-muted: {lv['--fg-muted']};",
        f"  --color-accent: {lv['--accent']};",
        f"  --color-accent-fg: {lv['--accent-btn-fg']};",
        f"  --color-border: {lv['--border']};",
        f"  --color-pass: {lv['--pass-fg']};",
        f"  --color-pass-bg: {lv['--pass-bg']};",
        f"  --color-warn: {lv['--warn-fg']};",
        f"  --color-warn-bg: {lv['--warn-bg']};",
        f"  --color-fail: {lv['--fail-fg']};",
        f"  --color-fail-bg: {lv['--fail-bg']};",
        f"  --font-display: {fonts['display']};",
        f"  --font-body: {fonts['sans']};",
        f"  --font-mono: {MONO_FONT_STACK};",
        "  --spacing-xs: 4px;",
        "  --spacing-sm: 8px;",
        "  --spacing-md: 16px;",
        "  --spacing-lg: 24px;",
        "  --spacing-xl: 32px;",
        "  --spacing-2xl: 48px;",
        "  --radius-sm: 6px;",
        "  --radius-md: 10px;",
        "  --radius-lg: 16px;",
        "  --radius-pill: 999px;",
        f"  --shadow-sm: 0 2px 8px rgba({sr},{sg},{sb},0.08);",
        f"  --shadow-md: {bundle['light_pal']['shadow_soft']};",
        f"  --shadow-lg: {bundle['light_pal']['shadow_elevated']};",
        "}",
        "",
    ])
    return "\n".join(lines)


TOKEN_EXPORT_FORMATS: tuple[str, ...] = ("scss", "figma", "swift", "android")

_SEMANTIC_TOKEN_SPECS: tuple[tuple[str, str, str], ...] = (
    ("bg", "--bg", "主画布背景"),
    ("surface", "--surface", "卡片一级表面"),
    ("surface-alt", "--surface-alt", "次级衬底表面"),
    ("fg", "--fg", "主文字前景（WCAG AAA）"),
    ("fg-sec", "--fg-sec", "次级正文前景（WCAG AA）"),
    ("fg-muted", "--fg-muted", "辅助元信息前景（WCAG AA）"),
    ("accent", "--accent", "品牌强调色"),
    ("accent-btn-bg", "--accent-btn-bg", "强调按钮底色"),
    ("accent-btn-fg", "--accent-btn-fg", "强调按钮前景色"),
    ("accent-soft", "--accent-soft", "强调浅底色"),
    ("accent-border", "--accent-border", "强调边框色"),
    ("accent-soft-fg", "--accent-soft-fg", "强调浅底前景色"),
    ("border", "--border", "常规分隔边框"),
    ("border-strong", "--border-strong", "交互控件强边框（WCAG 2.2 >= 3.2:1）"),
    ("focus-ring", "--focus-ring", "键盘焦点指示环"),
    ("pass-bg", "--pass-bg", "通过状态底色"),
    ("pass-fg", "--pass-fg", "通过状态文字色"),
    ("warn-bg", "--warn-bg", "预警状态底色"),
    ("warn-fg", "--warn-fg", "预警状态文字色"),
    ("fail-bg", "--fail-bg", "错误状态底色"),
    ("fail-fg", "--fail-fg", "错误状态文字色"),
    ("info-bg", "--info-bg", "信息状态底色"),
    ("info-fg", "--info-fg", "信息状态文字色"),
)


def _normalize_token_formats(formats: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    if formats is None:
        return ()
    raw_items = formats.split(",") if isinstance(formats, str) else list(formats)
    cleaned = [str(item).strip().lower() for item in raw_items if str(item).strip()]
    if not cleaned:
        return ()
    if "all" in cleaned:
        return TOKEN_EXPORT_FORMATS
    invalid = [item for item in cleaned if item not in TOKEN_EXPORT_FORMATS]
    if invalid:
        raise ValueError(
            f"不支持的令牌导出格式：{', '.join(invalid)}（可选：all, {', '.join(TOKEN_EXPORT_FORMATS)}）"
        )
    return tuple(fmt for fmt in TOKEN_EXPORT_FORMATS if fmt in cleaned)


def _build_tokens_scss(bundle: dict[str, Any]) -> str:
    """生成 Style Dictionary 级 OKLCH SCSS 变量、$yf-light/$yf-dark Sass Maps 与 @mixin yf-theme-vars。"""
    fonts = bundle["fonts"]
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    sr, sg, sb = palette.parse_hex(bundle["light_pal"]["shadow_tint"])
    lines = [
        f"// Generated by yf-design ui_kit.py — Style Dictionary SCSS OKLCH Tokens ({bundle['source']})",
        "// Zero default Tailwind slate/blue hex values.",
        "",
        "// Primitive Accent Scale (OKLCH)",
    ]
    for step, hx in bundle["accent_scale"].items():
        lines.append(f"$yf-accent-{step}: {hx};")
    lines.append("")
    lines.append("// Primitive Tinted Neutral Scale (OKLCH)")
    for step, hx in bundle["neutral_scale"].items():
        lines.append(f"$yf-neutral-{step}: {hx};")
    lines.extend([
        "",
        "// Typography",
        f"$yf-font-display: {fonts['display']};",
        f"$yf-font-body: {fonts['sans']};",
        f"$yf-font-mono: {MONO_FONT_STACK};",
        "",
        "// Spacing (8px grid)",
    ])
    for name, val, _ in SPACING_SCALE:
        lines.append(f"$yf-space-{name}: {val};")
    lines.extend(["", "// Radius"])
    for name, val, _ in RADIUS_SCALE:
        lines.append(f"$yf-radius-{name}: {val};")
    lines.extend([
        "",
        "// Elevation",
        f"$yf-elevation-sm: 0 2px 8px rgba({sr}, {sg}, {sb}, 0.08);",
        f"$yf-elevation-md: {bundle['light_pal']['shadow_soft']};",
        f"$yf-elevation-lg: {bundle['light_pal']['shadow_elevated']};",
        "",
        "// Semantic Light Map",
        "$yf-light: (",
    ])
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        lines.append(f"  '{name}': {lv[css_key]},")
    lines.extend([
        ");",
        "",
        "// Semantic Dark Map",
        "$yf-dark: (",
    ])
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        lines.append(f"  '{name}': {dv[css_key]},")
    lines.extend([
        ");",
        "",
        "@mixin yf-theme-vars($theme) {",
        "  @each $token, $value in $theme {",
        "    --#{$token}: #{$value};",
        "  }",
        "}",
        "",
    ])
    return "\n".join(lines)


def _build_figma_tokens_payload(bundle: dict[str, Any], brand_name: str) -> dict[str, Any]:
    """生成严格符合 Figma Tokens Studio 规范的 JSON（global/light/dark + $themes + $metadata）。"""
    fonts = bundle["fonts"]
    sr, sg, sb = palette.parse_hex(bundle["light_pal"]["shadow_tint"])

    def _mode_set(mode_vars: dict[str, str], mode_label: str) -> dict[str, Any]:
        return {
            "color": {
                name: {
                    "$value": mode_vars[css_key],
                    "$type": "color",
                    "$description": f"{mode_label}{desc} · {_oklch_desc(mode_vars[css_key])}",
                }
                for name, css_key, desc in _SEMANTIC_TOKEN_SPECS
            }
        }

    return {
        "global": {
            "color": {
                "accent": {
                    step: {
                        "$value": hx,
                        "$type": "color",
                        "$description": _oklch_desc(hx, f"品牌主色 {step}"),
                    }
                    for step, hx in bundle["accent_scale"].items()
                },
                "neutral": {
                    step: {
                        "$value": hx,
                        "$type": "color",
                        "$description": _oklch_desc(hx, f"品牌微染中性灰 {step}"),
                    }
                    for step, hx in bundle["neutral_scale"].items()
                },
            },
            "typography": {
                "font-display": {"$value": fonts["display"], "$type": "fontFamilies"},
                "font-body": {"$value": fonts["sans"], "$type": "fontFamilies"},
                "font-mono": {"$value": MONO_FONT_STACK, "$type": "fontFamilies"},
                "size": {
                    name: {"$value": size_px, "$type": "fontSizes", "$description": f"{desc} (line-height {lh})"}
                    for name, size_px, lh, desc in TYPE_SCALE
                },
            },
            "spacing": {
                name: {"$value": val, "$type": "spacing", "$description": desc}
                for name, val, desc in SPACING_SCALE
            },
            "radius": {
                name: {"$value": val, "$type": "borderRadius", "$description": desc}
                for name, val, desc in RADIUS_SCALE
            },
            "elevation": {
                "sm": {"$value": f"0 2px 8px rgba({sr},{sg},{sb},0.08)", "$type": "boxShadow"},
                "md": {"$value": bundle["light_pal"]["shadow_soft"], "$type": "boxShadow"},
                "lg": {"$value": bundle["light_pal"]["shadow_elevated"], "$type": "boxShadow"},
            },
        },
        "light": _mode_set(bundle["light_vars"], "浅色模式"),
        "dark": _mode_set(bundle["dark_vars"], "深色模式"),
        "$themes": [
            {
                "id": "yf-theme-light",
                "name": f"{brand_name} Light",
                "selectedTokenSets": {
                    "global": "enabled",
                    "light": "enabled",
                    "dark": "disabled",
                },
            },
            {
                "id": "yf-theme-dark",
                "name": f"{brand_name} Dark",
                "selectedTokenSets": {
                    "global": "enabled",
                    "light": "disabled",
                    "dark": "enabled",
                },
            },
        ],
        "$metadata": {
            "tokenSetOrder": ["global", "light", "dark"],
        },
    }


def _to_swift_camel(name: str) -> str:
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", name) if p]
    if not parts:
        return "token"
    head = parts[0].lower()
    tail = "".join(p[:1].upper() + p[1:].lower() for p in parts[1:])
    return head + tail


def _swift_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"')


def _build_swift_tokens(bundle: dict[str, Any], brand_name: str) -> str:
    """生成可直接放入 iOS/macOS 工程的 SwiftUI 令牌源码（public enum YfDesignTokens）。"""
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    fonts = bundle["fonts"]
    lines = [
        f"// Generated by yf-design ui_kit.py — SwiftUI Design Tokens for {brand_name} ({bundle['source']})",
        "import SwiftUI",
        "",
        "public enum YfDesignTokens {",
        "    public enum Colors {",
        "        // Light Semantic Colors",
    ]
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        camel = _to_swift_camel("light-" + name)
        hx = lv[css_key]
        lines.append(f'        public static let {camel}Hex = "{hx}"')
        lines.append(f'        public static let {camel} = Color(hex: "{hx}")')
    lines.append("")
    lines.append("        // Dark Semantic Colors")
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        camel = _to_swift_camel("dark-" + name)
        hx = dv[css_key]
        lines.append(f'        public static let {camel}Hex = "{hx}"')
        lines.append(f'        public static let {camel} = Color(hex: "{hx}")')
    lines.append("")
    lines.append("        // OKLCH Accent Scale")
    for step, hx in bundle["accent_scale"].items():
        lines.append(f'        public static let accent{step} = Color(hex: "{hx}")')
    lines.extend([
        "    }",
        "",
        "    public enum Spacing {",
    ])
    for name, val, _ in SPACING_SCALE:
        px = int(val.replace("px", ""))
        swift_name = "xxl" if name == "2xl" else name
        lines.append(f"        public static let {swift_name}: CGFloat = {px}")
    lines.extend([
        "    }",
        "",
        "    public enum Radius {",
    ])
    for name, val, _ in RADIUS_SCALE:
        px = int(val.replace("px", ""))
        lines.append(f"        public static let {name}: CGFloat = {px}")
    lines.extend([
        "    }",
        "",
        "    public enum Typography {",
        f'        public static let displayFont = "{_swift_escape(fonts["display"])}"',
        f'        public static let bodyFont = "{_swift_escape(fonts["sans"])}"',
        f'        public static let monoFont = "{_swift_escape(MONO_FONT_STACK)}"',
    ])
    for name, size_px, _, _ in TYPE_SCALE:
        px = int(size_px.replace("px", ""))
        swift_name = _to_swift_camel("size-" + name)
        lines.append(f"        public static let {swift_name}: CGFloat = {px}")
    lines.extend([
        "    }",
        "}",
        "",
        "public extension Color {",
        "    init(hex: String, alpha: Double = 1.0) {",
        '        let cleaned = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)',
        "        var int: UInt64 = 0",
        "        Scanner(string: cleaned).scanHexInt64(&int)",
        "        let r = Double((int >> 16) & 0xFF) / 255.0",
        "        let g = Double((int >> 8) & 0xFF) / 255.0",
        "        let b = Double(int & 0xFF) / 255.0",
        "        self.init(.sRGB, red: r, green: g, blue: b, opacity: alpha)",
        "    }",
        "}",
        "",
    ])
    return "\n".join(lines)


def _build_android_colors_xml(bundle: dict[str, Any], brand_name: str) -> str:
    """生成标准 Android colors.xml（可被 xml.etree.ElementTree.fromstring 解析）。"""
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        f"<!-- Generated by yf-design ui_kit.py — {html.escape(brand_name)} ({html.escape(bundle['source'])}) -->",
        "<resources>",
        "    <!-- Light Mode Semantic Colors -->",
    ]
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        res_name = "yf_light_" + name.replace("-", "_")
        lines.append(f'    <color name="{res_name}">{lv[css_key]}</color>')
    lines.append("")
    lines.append("    <!-- Dark Mode Semantic Colors -->")
    for name, css_key, _ in _SEMANTIC_TOKEN_SPECS:
        res_name = "yf_dark_" + name.replace("-", "_")
        lines.append(f'    <color name="{res_name}">{dv[css_key]}</color>')
    lines.append("")
    lines.append("    <!-- OKLCH Accent Scale (50..950) -->")
    for step, hx in bundle["accent_scale"].items():
        lines.append(f'    <color name="yf_accent_{step}">{hx}</color>')
    lines.append("")
    lines.append("    <!-- OKLCH Tinted Neutral Scale (50..950) -->")
    for step, hx in bundle["neutral_scale"].items():
        lines.append(f'    <color name="yf_neutral_{step}">{hx}</color>')
    lines.append("</resources>")
    lines.append("")
    return "\n".join(lines)


def _shared_base_css(bundle: dict[str, Any]) -> str:
    """所有离线单文件 HTML 共用的基础排版、浅/深双模式、44px 触控热区、零溢出与减弱动效规则。"""
    return (
        _build_tokens_css(bundle)
        + """
*, *::before, *::after { box-sizing: border-box; }
html {
  font-size: 16px;
  max-width: 100%;
  overflow-x: clip;
  scroll-behavior: smooth;
}
body {
  margin: 0;
  padding: 0;
  max-width: 100%;
  overflow-x: clip;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 16px;
  line-height: 1.55;
  overflow-wrap: anywhere;
  -webkit-font-smoothing: antialiased;
}
img, svg { max-width: 100%; height: auto; display: block; }
h1, h2, h3, h4 {
  font-family: var(--font-display);
  color: var(--fg);
  line-height: 1.2;
  margin: 0 0 12px;
  text-wrap: balance;
}
p { margin: 0 0 14px; color: var(--fg-sec); }
a { color: var(--accent); text-underline-offset: 3px; }
code, pre, .num {
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
}
.container {
  width: 100%;
  max-width: 1200px;
  margin: 0 auto;
  padding: 0 20px;
}
.topbar {
  position: sticky;
  top: 0;
  z-index: 20;
  background: var(--bg);
  border-bottom: 1px solid var(--border);
}
.topbar-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 20px;
  max-width: 1200px;
  margin: 0 auto;
}
.brand-link {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  min-width: 44px;
  text-decoration: none;
  color: var(--fg);
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 1.125rem;
}
.brand-mark {
  width: 28px;
  height: 28px;
  border-radius: var(--radius-sm);
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 0.875rem;
  font-weight: 700;
  flex: 0 0 auto;
}
.nav-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.nav-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.9375rem;
  transition: background 0.16s ease, color 0.16s ease;
}
.nav-link:hover { background: var(--surface-alt); color: var(--fg); }
.btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 44px;
  min-width: 44px;
  padding: 10px 18px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  text-decoration: none;
  cursor: pointer;
  transition: background 0.16s ease, border-color 0.16s ease, transform 0.16s ease;
}
.btn:hover { background: var(--surface-alt); }
.btn-primary {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}
.btn-primary:hover { filter: brightness(0.95); background: var(--accent-btn-bg); }
.btn-ghost {
  background: transparent;
  border-color: transparent;
  color: var(--fg);
}
.btn-ghost:hover { background: var(--surface-alt); }
.btn:disabled {
  background: var(--surface-alt);
  color: var(--fg-muted);
  border-color: var(--border);
  cursor: not-allowed;
}
.card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 20px;
  min-width: 0;
  box-shadow: var(--elevation-sm);
}
.eyebrow {
  display: inline-block;
  font-size: 0.8125rem;
  font-weight: 600;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--accent);
  margin-bottom: 8px;
}
.badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  font-size: 0.8125rem;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
  word-break: keep-all;
}
.badge-pass { background: var(--pass-bg); color: var(--pass-fg); }
.badge-warn { background: var(--warn-bg); color: var(--warn-fg); }
.badge-fail { background: var(--fail-bg); color: var(--fail-fg); }
.badge-info { background: var(--info-bg); color: var(--info-fg); }
.badge-accent {
  background: var(--accent-soft);
  color: var(--accent-soft-fg, var(--accent));
  border: 1px solid var(--accent-border);
}
.badge-neutral { background: var(--surface-alt); color: var(--fg-sec); border: 1px solid var(--border); }
.table-wrap {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}
table {
  width: 100%;
  border-collapse: collapse;
  font-size: 0.9375rem;
}
.table-wrap table {
  min-width: 600px;
}
.table-wrap table.table-compact {
  min-width: 420px;
}
.table-wrap table.table-wide {
  min-width: 660px;
}
.table-wrap table.table-compare {
  min-width: 640px;
}
th, td {
  padding: 12px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  vertical-align: top;
}
th {
  background: var(--surface-alt);
  color: var(--fg);
  font-weight: 600;
  white-space: nowrap;
  word-break: keep-all;
}
td.num-cell, th.num-cell {
  text-align: right;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  word-break: keep-all;
}
td.num, td > code, .cell-nowrap {
  white-space: nowrap;
  word-break: keep-all;
}
.cell-desc {
  min-width: 220px;
  white-space: normal;
  overflow-wrap: break-word;
}
tr:last-child td { border-bottom: none; }
.site-footer {
  margin-top: 48px;
  padding: 28px 0;
  border-top: 1px solid var(--border);
  color: var(--fg-muted);
  font-size: 0.875rem;
}
.toast {
  position: fixed;
  right: 20px;
  bottom: 20px;
  z-index: 40;
  padding: 10px 16px;
  border-radius: var(--radius-md);
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  font-size: 0.875rem;
  font-weight: 600;
  box-shadow: var(--elevation-md);
  opacity: 0;
  pointer-events: none;
  transition: opacity 0.18s ease;
}
.toast.show { opacity: 1; }
dialog.yf-dialog {
  max-width: min(92vw, 760px);
  width: 100%;
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--fg);
  box-shadow: var(--elevation-lg);
}
dialog.yf-dialog::backdrop { background: rgba(16, 15, 14, 0.62); }
.dialog-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
}
.dialog-body { padding: 20px; max-height: 78vh; overflow-y: auto; }
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""
    )


_THEME_TOGGLE_JS = """
(function () {
  var btn = document.getElementById('yfThemeToggle');
  if (!btn) return;
  var root = document.documentElement;
  function currentMode() {
    var attr = root.getAttribute('data-theme');
    if (attr === 'dark' || attr === 'light') return attr;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  }
  function sync() {
    var mode = currentMode();
    btn.setAttribute('aria-pressed', mode === 'dark' ? 'true' : 'false');
    btn.textContent = mode === 'dark' ? '切换浅色' : '切换深色';
  }
  btn.addEventListener('click', function () {
    var next = currentMode() === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', next);
    sync();
  });
  sync();
})();
"""


def _render_design_system_html(bundle: dict[str, Any], brand_name: str) -> str:
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    mark = html.escape(brand_name[:1] if brand_name else "清")

    def _swatch_cards(scale: dict[str, str], css_prefix: str) -> str:
        cards: list[str] = []
        for step, hx in scale.items():
            var_name = f"var(--{css_prefix}-{step})"
            cards.append(
                f'<button type="button" class="swatch-btn" data-copy="{html.escape(var_name)}" '
                f'aria-label="复制变量 {html.escape(var_name)} ({html.escape(hx)})">'
                f'<span class="swatch-chip" style="background:{html.escape(hx)}" aria-hidden="true"></span>'
                f'<span class="swatch-meta"><strong class="num">{html.escape(step)}</strong>'
                f'<span class="swatch-hex num">{html.escape(hx)}</span></span>'
                "</button>"
            )
        return "".join(cards)

    sem_rows_spec = (
        ("主文字 / 主画布", "--fg", "--bg"),
        ("主文字 / 一级卡片", "--fg", "--surface"),
        ("次级正文 / 主画布", "--fg-sec", "--bg"),
        ("辅助说明 / 主画布", "--fg-muted", "--bg"),
        ("强调链接 / 主画布", "--accent", "--bg"),
        ("强调按钮前景 / 底色", "--accent-btn-fg", "--accent-btn-bg"),
        ("通过徽章前景 / 底色", "--pass-fg", "--pass-bg"),
        ("预警徽章前景 / 底色", "--warn-fg", "--warn-bg"),
        ("错误徽章前景 / 底色", "--fail-fg", "--fail-bg"),
    )
    sem_table_rows: list[str] = []
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    wcag_pair_total = len(sem_rows_spec) * 2
    wcag_pair_pass = 0
    for label, fg_k, bg_k in sem_rows_spec:
        l_chk = palette.check_wcag_contrast(lv[fg_k], lv[bg_k])
        d_chk = palette.check_wcag_contrast(dv[fg_k], dv[bg_k])
        if l_chk["pass"]:
            wcag_pair_pass += 1
        if d_chk["pass"]:
            wcag_pair_pass += 1
        l_grade = "AAA" if l_chk["aaa_pass"] else ("AA" if l_chk["pass"] else "FAIL")
        d_grade = "AAA" if d_chk["aaa_pass"] else ("AA" if d_chk["pass"] else "FAIL")
        sem_table_rows.append(
            "<tr>"
            f'<td class="cell-nowrap"><strong>{html.escape(label)}</strong><div class="meta-sub num">{html.escape(fg_k)} / {html.escape(bg_k)}</div></td>'
            f'<td class="num-cell"><span class="chip-dot swatch-dot" style="background:{lv[fg_k]}"></span> {lv[fg_k]} / {lv[bg_k]}</td>'
            f'<td class="num-cell"><span class="badge badge-pass">{l_chk["ratio"]:.2f}:1 {l_grade}</span></td>'
            f'<td class="num-cell"><span class="chip-dot swatch-dot" style="background:{dv[fg_k]}"></span> {dv[fg_k]} / {dv[bg_k]}</td>'
            f'<td class="num-cell"><span class="badge badge-pass">{d_chk["ratio"]:.2f}:1 {d_grade}</span></td>'
            "</tr>"
        )

    dtcg_token_count = _count_dtcg_tokens(_build_dtcg_payload(bundle, brand_name))
    css_token_count = _count_css_vars(_build_tokens_css(bundle), first_block_only=True)
    tw_token_count = _count_css_vars(_build_tailwind_v4_css(bundle))

    type_rows = []
    for name, size_px, lh, desc in TYPE_SCALE[:6]:
        sample_copy = "页面主标题 Display — 清晰秩序" if name == "4xl" else f"{desc} — 清晰层级与克制留白"
        type_rows.append(
            '<div class="type-row">'
            f'<div class="type-meta"><strong class="type-tag num">{html.escape(name)}</strong>'
            f'<span class="meta-sub num">{html.escape(size_px)} / {html.escape(lh)}</span></div>'
            f'<div class="type-sample" style="font-size:clamp(18px, {size_px}, {size_px});line-height:{lh};">'
            f"{html.escape(sample_copy)}</div>"
            "</div>"
        )

    space_rows = []
    for name, val, desc in SPACING_SCALE:
        space_rows.append(
            '<div class="space-row">'
            f'<div class="space-label num"><strong>--space-{html.escape(name)}</strong> ({html.escape(val)})</div>'
            f'<div class="space-track"><span class="space-bar" style="width:{html.escape(val)}"></span></div>'
            f'<div class="meta-sub">{html.escape(desc)}</div>'
            "</div>"
        )

    extra_css = """
.hero-ds {
  padding: 40px 0 28px;
  border-bottom: 1px solid var(--border);
}
.hero-ds h1 { font-size: clamp(1.75rem, 3.2vw, 2.5rem); }
.ds-section { padding: 36px 0; border-bottom: 1px solid var(--border); }
.ds-section:last-of-type { border-bottom: none; }
.section-head { margin-bottom: 20px; }
.section-head h2 { font-size: clamp(1.375rem, 2.2vw, 1.875rem); }
.swatch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 96px), 1fr));
  gap: 10px;
  margin-bottom: 24px;
}
.swatch-btn {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: 44px;
  min-width: 44px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--fg);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
  transition: transform 0.15s ease, border-color 0.15s ease;
}
.swatch-btn:hover { transform: translateY(-2px); border-color: var(--border-strong); }
.swatch-chip { display: block; width: 100%; height: 48px; }
.swatch-meta {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 6px 8px;
  font-size: 0.8125rem;
}
.swatch-hex { color: var(--fg-muted); font-size: 0.8125rem; }
.chip-dot, .swatch-dot {
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  box-shadow: 0 0 0 1px rgba(255, 255, 255, 0.22);
  vertical-align: middle;
  margin-right: 4px;
}
.meta-sub { font-size: 0.875rem; color: var(--fg-muted); }
.type-stack { display: flex; flex-direction: column; gap: 14px; margin-bottom: 28px; }
.type-row {
  display: grid;
  grid-template-columns: minmax(140px, 196px) minmax(0, 1fr);
  gap: 16px;
  align-items: baseline;
  padding: 14px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.type-meta {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.type-tag {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg);
}
.type-sample { font-family: var(--font-display); color: var(--fg); min-width: 0; }
.space-stack { display: flex; flex-direction: column; gap: 12px; }
.space-row {
  display: grid;
  grid-template-columns: minmax(140px, 190px) minmax(80px, 160px) minmax(0, 1fr);
  gap: 14px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.space-track { background: var(--surface-alt); border-radius: var(--radius-sm); padding: 4px; }
.space-bar { display: block; height: 14px; border-radius: 4px; background: var(--accent-btn-bg); max-width: 100%; }
.gallery-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.btn-row { display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }
.form-stack { display: flex; flex-direction: column; gap: 12px; }
.field-label { display: block; font-size: 0.875rem; font-weight: 600; color: var(--fg); margin-bottom: 4px; }
.field-input, .field-select {
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 1rem;
}
.switch-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 4px 0;
}
.yf-switch {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  min-width: 44px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}
.yf-switch-track {
  position: relative;
  width: 44px;
  height: 24px;
  border-radius: 999px;
  background: var(--border-strong);
  transition: background 0.16s ease;
  flex: 0 0 auto;
}
.yf-switch[aria-checked="true"] .yf-switch-track {
  background: var(--accent-btn-bg);
}
.yf-switch-thumb {
  position: absolute;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--surface);
  transition: transform 0.16s ease;
}
.yf-switch[aria-checked="true"] .yf-switch-thumb {
  transform: translateX(20px);
  background: var(--accent-btn-fg);
}
.field-hint { font-size: 0.875rem; color: var(--pass-fg); background: var(--pass-bg); padding: 8px 12px; border-radius: var(--radius-sm); }
.alert-stack { display: flex; flex-direction: column; gap: 10px; }
.alert-bar { padding: 12px 14px; border-radius: var(--radius-md); font-size: 0.9375rem; }
.alert-pass { background: var(--pass-bg); color: var(--pass-fg); }
.alert-warn { background: var(--warn-bg); color: var(--warn-fg); }
.alert-fail { background: var(--fail-bg); color: var(--fail-fg); }
.kpi-mini-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 140px), 1fr));
  gap: 12px;
}
.kpi-mini {
  padding: 14px;
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  border: 1px solid var(--border);
}
.kpi-val { font-size: 1.5rem; font-weight: 700; color: var(--fg); margin: 4px 0; }
@media (max-width: 760px) {
  .gallery-grid { grid-template-columns: 1fr; }
}
@media (max-width: 680px) {
  .type-row, .space-row { grid-template-columns: 1fr; }
}
"""

    ds_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var toast = document.getElementById('yfToast');
  var timer = null;
  function showToast(msg) {
    if (!toast) return;
    toast.textContent = msg;
    toast.classList.add('show');
    clearTimeout(timer);
    timer = setTimeout(function () { toast.classList.remove('show'); }, 1800);
  }
  document.querySelectorAll('.swatch-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var val = btn.getAttribute('data-copy') || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).catch(function () {});
      }
      showToast('已复制 ' + val);
    });
  });
  var openBtn = document.getElementById('openDemoDialog');
  var closeBtn = document.getElementById('closeDemoDialog');
  var dlg = document.getElementById('demoDialog');
  if (openBtn && dlg && dlg.showModal) {
    openBtn.addEventListener('click', function () { dlg.showModal(); });
  }
  if (closeBtn && dlg) {
    closeBtn.addEventListener('click', function () { dlg.close(); });
  }
  var sw = document.getElementById('dsAutoDarkSwitch');
  if (sw) {
    sw.addEventListener('click', function () {
      var next = sw.getAttribute('aria-checked') !== 'true';
      sw.setAttribute('aria-checked', next ? 'true' : 'false');
      var txt = sw.querySelector('.yf-switch-text');
      if (txt) txt.textContent = next ? '已开启' : '已关闭';
      showToast(next ? '已开启自动同步深色令牌' : '已关闭自动同步深色令牌');
    });
  }
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 离线设计系统规范书</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="规范章节导航">
      <a class="nav-link" href="#colors">01 色彩令牌</a>
      <a class="nav-link" href="#typography">02 排印与空间</a>
      <a class="nav-link" href="#components">03 组件画廊</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="hero-ds">
    <span class="eyebrow">W3C DTCG · OKLCH · WCAG 2.1</span>
    <h1>{esc_brand} 活页设计规范</h1>
    <p>基于 OKLCH 感知均匀色域构建的浅/深双模式设计令牌体系，当前来源色板为 <strong>{esc_source}</strong>。全量语义前景与背景均经 WCAG 2.1 AA/AAA 校验锁定，零外部依赖即可离线审阅与交付。</p>
  </section>

  <section id="colors" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">01 Color Tokens</span>
      <h2>品牌主色阶与微染中性灰</h2>
      <p>点击任意色卡可复制对应 CSS 变量名，所有色阶均已自动避开 Tailwind 高频默认灰蓝色值。</p>
    </div>
    <h3>品牌主色（Accent 50–950）</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["accent_scale"], "accent")}</div>
    <h3>品牌微染中性灰（Neutral 50–950）</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["neutral_scale"], "neutral")}</div>
    <h3>浅/深语义令牌与 WCAG 2.1 实时对比度矩阵</h3>
    <div class="table-wrap">
      <table class="table-wide">
        <thead>
          <tr>
            <th>语义角色</th>
            <th class="num-cell">浅色前景 / 背景</th>
            <th class="num-cell">浅色对比度</th>
            <th class="num-cell">深色前景 / 背景</th>
            <th class="num-cell">深色对比度</th>
          </tr>
        </thead>
        <tbody>
          {"".join(sem_table_rows)}
        </tbody>
      </table>
    </div>
  </section>

  <section id="typography" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">02 Typography &amp; Spacing</span>
      <h2>字体排印比例与 8px 空间标尺</h2>
      <p>遵循 1.25 大三度比例尺，正文字号下限锁定 16px，数字统一启用等宽对齐。</p>
    </div>
    <div class="type-stack">{"".join(type_rows)}</div>
    <h3>8px 空间标尺</h3>
    <div class="space-stack">{"".join(space_rows)}</div>
  </section>

  <section id="components" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">03 Component Gallery</span>
      <h2>交互组件规范画廊</h2>
      <p>所有交互控件均满足 44×44 CSS px 触控热区、键盘焦点环与浅/深双模式对比度达标。</p>
    </div>
    <div class="gallery-grid">
      <article class="card">
        <h3>按钮层级与原生对话框</h3>
        <p>主操作全屏唯一，次操作保持中性描边，禁用态仍维持可读对比度。</p>
        <div class="btn-row">
          <button type="button" class="btn btn-primary" id="openDemoDialog">打开规范弹窗</button>
          <button type="button" class="btn">次级按钮</button>
          <button type="button" class="btn btn-ghost">幽灵按钮</button>
          <button type="button" class="btn" disabled>禁用状态</button>
        </div>
      </article>

      <article class="card">
        <h3>表单控件与校验反馈</h3>
        <div class="form-stack">
          <div>
            <label class="field-label" for="dsProjectName">项目名称</label>
            <input class="field-input" id="dsProjectName" type="text" value="清禾协同文档平台" aria-describedby="dsProjectHint">
          </div>
          <div>
            <label class="field-label" for="dsModeSelect">发布通道</label>
            <select class="field-select" id="dsModeSelect">
              <option>生产环境（双模式）</option>
              <option>预发布验证环境</option>
            </select>
          </div>
          <div class="switch-row">
            <span class="field-label" id="dsSwitchLabel" style="margin-bottom:0;">自动同步深色令牌</span>
            <button type="button" class="yf-switch" id="dsAutoDarkSwitch" role="switch" aria-checked="true" aria-labelledby="dsSwitchLabel">
              <span class="yf-switch-track" aria-hidden="true"><span class="yf-switch-thumb"></span></span>
              <span class="yf-switch-text">已开启</span>
            </button>
          </div>
          <div class="field-hint" id="dsProjectHint">校验通过：语义色板与字体栈已通过 WCAG AA 门禁。</div>
        </div>
      </article>

      <article class="card">
        <h3>语义徽章与状态告警</h3>
        <div class="btn-row" style="margin-bottom:14px;">
          <span class="badge badge-pass">已通过</span>
          <span class="badge badge-warn">需复核</span>
          <span class="badge badge-fail">阻断项</span>
          <span class="badge badge-info">版本同步</span>
        </div>
        <div class="alert-stack">
          <div class="alert-bar alert-pass">通过：全部 {wcag_pair_pass} / {wcag_pair_total} 组浅/深前景与背景对比度均达到 WCAG AA/AAA。</div>
          <div class="alert-bar alert-warn">提示：切换品牌主色后请重新导出 Tailwind v4 主题变量。</div>
          <div class="alert-bar alert-fail">拦截：禁止直接引入未校准的默认冷灰或高饱和紫蓝渐变。</div>
        </div>
      </article>

      <article class="card">
        <h3>KPI 指标卡与等宽数字表</h3>
        <div class="kpi-mini-grid" style="margin-bottom:16px;">
          <div class="kpi-mini">
            <div class="meta-sub">令牌覆盖率</div>
            <div class="kpi-val num">99.4%</div>
            <span class="badge badge-pass">+3.2%</span>
          </div>
          <div class="kpi-mini">
            <div class="meta-sub">对比度达标</div>
            <div class="kpi-val num">{wcag_pair_pass} / {wcag_pair_total}</div>
            <span class="badge badge-info">AA/AAA</span>
          </div>
        </div>
        <div class="table-wrap">
          <table class="table-compact">
            <thead><tr><th>产出文件</th><th class="num-cell">令牌数</th><th class="num-cell">状态</th></tr></thead>
            <tbody>
              <tr><td class="cell-nowrap"><code>tokens.dtcg.json</code></td><td class="num-cell num">{dtcg_token_count}</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
              <tr><td class="cell-nowrap"><code>tokens.css</code></td><td class="num-cell num">{css_token_count}</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
              <tr><td class="cell-nowrap"><code>tokens.tailwind.css</code></td><td class="num-cell num">{tw_token_count}</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            </tbody>
          </table>
        </div>
      </article>
    </div>
  </section>
</main>

<dialog id="demoDialog" class="yf-dialog" aria-labelledby="demoDialogTitle">
  <div class="dialog-head">
    <h3 id="demoDialogTitle" style="margin:0;">原生对话框交互规范</h3>
    <button type="button" class="btn" id="closeDemoDialog">关闭</button>
  </div>
  <div class="dialog-body">
    <p>使用原生 <code>&lt;dialog&gt;</code> 元素可获得浏览器级焦点管理、Esc 快捷键关闭以及双模式一致的背板层级，无需加载额外脚本库。</p>
  </div>
</dialog>

<div id="yfToast" class="toast" role="status" aria-live="polite"></div>

<footer class="site-footer">
  <div class="container">{esc_brand} · 离线单文件设计系统规范书（零外链 · 双模式 WCAG 达标）</div>
</footer>
<script>{ds_js}</script>
</body>
</html>
"""


def export_design_tokens(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    font_style: str | None = None,
    brand_name: str = "清禾设计系统",
    formats: tuple[str, ...] | list[str] | None = None,
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """导出 W3C DTCG JSON、原生 CSS 变量、Tailwind CSS v4 @theme、离线设计系统规范书及可选多端令牌。"""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    ref_img = Path(reference_image) if reference_image is not None else None
    extra_formats = _normalize_token_formats(formats)
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        font_style=font_style,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )

    dtcg_path = write_json(target_dir / "tokens.dtcg.json", _build_dtcg_payload(bundle, brand_name))
    css_path = target_dir / "tokens.css"
    css_path.write_text(_build_tokens_css(bundle), encoding="utf-8")
    tw_path = target_dir / "tokens.tailwind.css"
    tw_path.write_text(_build_tailwind_v4_css(bundle), encoding="utf-8")
    html_path = target_dir / "design-system.html"
    html_path.write_text(_render_design_system_html(bundle, brand_name), encoding="utf-8")

    files: dict[str, str] = {
        "dtcg_json": str(dtcg_path),
        "tokens_css": str(css_path),
        "tailwind_css": str(tw_path),
        "design_system_html": str(html_path),
    }
    if "scss" in extra_formats:
        scss_path = target_dir / "tokens.scss"
        scss_path.write_text(_build_tokens_scss(bundle), encoding="utf-8")
        files["tokens_scss"] = str(scss_path)
    if "figma" in extra_formats:
        figma_path = write_json(target_dir / "figma-tokens.json", _build_figma_tokens_payload(bundle, brand_name))
        files["figma_tokens_json"] = str(figma_path)
    if "swift" in extra_formats:
        swift_path = target_dir / "DesignTokens.swift"
        swift_path.write_text(_build_swift_tokens(bundle, brand_name), encoding="utf-8")
        files["design_tokens_swift"] = str(swift_path)
    if "android" in extra_formats:
        android_path = target_dir / "colors.xml"
        android_path.write_text(_build_android_colors_xml(bundle, brand_name), encoding="utf-8")
        files["android_colors_xml"] = str(android_path)

    return {
        "ok": True,
        "palette": bundle["source"],
        "brand": brand_name,
        "files": files,
        "wcag_checks": bundle["wcag_checks"],
    }


def _render_landing_html(
    bundle: dict[str, Any],
    title: str,
    subtitle: str,
    brand: str,
    spec: dict[str, Any],
    *,
    production_mode: bool = False,
) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)
    metrics = spec.get("metrics") or [
        {"value": "42 ms", "label": "令牌编译与首屏渲染耗时"},
        {"value": "100%", "label": "浅/深双模式 WCAG AA 达标率"},
        {"value": "0 依赖", "label": "纯离线自包含交付，无外部 CDN"},
    ]
    features = spec.get("features") or [
        {
            "tag": "色彩科学",
            "title": "OKLCH 感知均匀色阶",
            "desc": "从品牌主色自动推导 11 阶主色与微染中性灰，彻底消除刺眼冷灰与廉价紫蓝渐变。",
            "wide": True,
        },
        {
            "tag": "排印体系",
            "title": "出版级字阶与等宽数字",
            "desc": "1.25 大三度比例尺配合 tabular-nums，长文阅读与数据表格同屏呈现亦清晰有序。",
            "wide": False,
        },
        {
            "tag": "双层门禁",
            "title": "源码与真浏览器同步审计",
            "desc": "同时校验 1440px、320px、200% 缩放与深色模式合成背景对比度，交付即过检。",
            "wide": False,
        },
    ]

    if production_mode and not spec.get("metrics"):
        metrics = []
    metrics_html = "".join(
        '<div class="metric-band-item">'
        f'<div class="metric-val num">{html.escape(str(m["value"]))}</div>'
        f'<div class="metric-lbl">{html.escape(str(m["label"]))}</div>'
        "</div>"
        for m in metrics
    )
    metric_band_section = (
        f'  <section class="metric-band" aria-label="核心可信度指标">\n    {metrics_html}\n  </section>'
        if metrics_html
        else ""
    )
    hero_status_line = (
        "设计令牌已就绪 · 待接入真实业务指标"
        if (production_mode and not spec.get("metrics"))
        else "静态审计 0 错 · WCAG 100% · 320px 零溢出"
    )
    bento_html = "".join(
        f'<article class="card bento-card{" bento-wide" if f.get("wide") else ""}">'
        f'<span class="eyebrow">{html.escape(str(f.get("tag", "特性")))}</span>'
        f'<h3>{html.escape(str(f["title"]))}</h3>'
        f'<p>{html.escape(str(f["desc"]))}</p>'
        "</article>"
        for f in features
    )

    extra_css = """
.hero-landing {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 32px;
  align-items: center;
  padding: 48px 0 36px;
}
.hero-landing h1 { font-size: clamp(1.9rem, 3.8vw, 3rem); letter-spacing: -0.02em; }
.hero-lead { font-size: 1.0625rem; max-width: 56ch; margin-bottom: 24px; }
.cta-row { display: flex; flex-wrap: wrap; gap: 12px; }
.preview-panel {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 20px;
  box-shadow: var(--elevation-md);
}
.metric-band {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 16px;
  padding: 24px 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}
.metric-band-item { padding: 8px 4px; }
.metric-val { font-size: 1.75rem; font-weight: 700; color: var(--fg); }
.metric-lbl { font-size: 0.9375rem; color: var(--fg-muted); }
.section-block { padding: 40px 0; }
.bento-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.bento-wide { grid-column: span 2; }
.workflow-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
}
.workflow-list { margin: 12px 0 0; padding-left: 20px; color: var(--fg-sec); }
.workflow-list li { margin-bottom: 8px; }
.cta-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
  padding: 28px;
  border-radius: var(--radius-lg);
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
@media (max-width: 860px) {
  .hero-landing { grid-template-columns: 1fr; padding-top: 28px; }
  .bento-grid { grid-template-columns: 1fr; }
  .bento-wide { grid-column: auto; }
}
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="主导航">
      <a class="nav-link" href="#features">核心架构</a>
      <a class="nav-link" href="#workflow">工作流对比</a>
      <a class="nav-link" href="#start">立即接入</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="hero-landing">
    <div>
      <span class="eyebrow">出版级界面工程</span>
      <h1>{esc_title}</h1>
      <p class="hero-lead">{esc_sub}</p>
      <div class="cta-row">
        <a class="btn btn-primary" href="#start">导出设计令牌</a>
        <a class="btn" href="#features">浏览架构细节</a>
      </div>
    </div>
    <div class="preview-panel" aria-label="系统架构与核心指标预览图">
      <svg viewBox="0 0 420 256" role="img" aria-label="三层设计令牌流向图：原语色板至语义令牌至多端组件">
        <rect x="12" y="10" width="396" height="236" rx="14" fill="var(--surface-alt)" stroke="var(--border)" stroke-width="1.5"/>
        <rect x="28" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--border-strong)" stroke-width="1.5"/>
        <text x="40" y="54" fill="var(--fg)" font-size="13" font-weight="700">OKLCH 原语</text>
        <text x="40" y="76" fill="var(--fg-muted)" font-size="11.5">11 阶微染灰</text>
        <rect x="156" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>
        <text x="168" y="54" fill="var(--fg)" font-size="13" font-weight="700">双模式语义</text>
        <text x="168" y="76" fill="var(--accent)" font-size="11.5">WCAG ≥ 4.65</text>
        <rect x="284" y="26" width="108" height="68" rx="10" fill="var(--surface)" stroke="var(--border-strong)" stroke-width="1.5"/>
        <text x="296" y="54" fill="var(--fg)" font-size="13" font-weight="700">生产组件</text>
        <text x="296" y="76" fill="var(--fg-muted)" font-size="11.5">CSS / TW v4</text>
        <path d="M136 60 L151 60 M264 60 L279 60" stroke="var(--accent)" stroke-width="2" fill="none"/>
        <polygon points="149,55 156,60 149,65" fill="var(--accent)"/>
        <polygon points="277,55 284,60 277,65" fill="var(--accent)"/>
        <rect x="28" y="114" width="364" height="114" rx="10" fill="var(--surface)" stroke="var(--border)" stroke-width="1.5"/>
        <text x="44" y="140" fill="var(--fg)" font-size="13" font-weight="700">实时门禁健康度</text>
        <rect x="44" y="156" width="332" height="9" rx="4.5" fill="var(--surface-alt)"/>
        <rect x="44" y="156" width="318" height="9" rx="4.5" fill="var(--accent-btn-bg)"/>
        <text x="44" y="188" fill="var(--fg-sec)" font-size="11">{hero_status_line}</text>
        <text x="44" y="210" fill="var(--fg-muted)" font-size="11">离线自包含交付，可直接归档与版本追踪</text>
      </svg>
    </div>
  </section>

{metric_band_section}

  <section id="features" class="section-block">
    <span class="eyebrow">Architecture</span>
    <h2>以克制与秩序取代模板套话</h2>
    <div class="bento-grid">{bento_html}</div>
  </section>

  <section id="workflow" class="section-block">
    <span class="eyebrow">Workflow</span>
    <h2>传统手写样式与令牌驱动工作流对比</h2>
    <div class="workflow-grid">
      <article class="card">
        <span class="badge badge-warn">传统零散手写</span>
        <h3 style="margin-top:12px;">色值分散、深色模式易失控</h3>
        <ul class="workflow-list">
          <li>页面充斥默认蓝灰硬编码，缺乏品牌辨识度</li>
          <li>深色模式依赖简单反色，弱文本对比度频频跌破 3:1</li>
          <li>移动端 320px 与 200% 字体缩放经常出现横向滚动条</li>
        </ul>
      </article>
      <article class="card">
        <span class="badge badge-pass">{esc_brand} 令牌体系</span>
        <h3 style="margin-top:12px;">单源定义、双模式自动校准</h3>
        <ul class="workflow-list">
          <li>一次生成 W3C DTCG、原生 CSS 变量与 Tailwind v4 主题</li>
          <li>浅/深两套语义表面独立映射，实测对比度稳定达标</li>
          <li>全套页面自带 44px 触控热区、焦点环与减弱动效降级</li>
        </ul>
      </article>
    </div>
  </section>

  <section id="start" class="section-block">
    <div class="cta-banner">
      <div>
        <h2 style="margin-bottom:6px;">为下一个产品建立可审计的视觉基线</h2>
        <p style="margin:0;">一条命令即可同步生成令牌文件、活页规范书与响应双模式页面骨架。</p>
      </div>
      <a class="btn btn-primary" href="#top">返回顶部查看预览</a>
    </div>
  </section>
</main>

<footer class="site-footer">
  <div class="container">{esc_brand} · 离线编辑感产品着陆页模板</div>
</footer>
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_dashboard_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)

    kpis = spec.get("kpis") or [
        {"label": "本月活跃项目", "value": "1,284", "delta": "+14.2%", "tone": "pass"},
        {"label": "平均首屏耗时", "value": "318 ms", "delta": "-18.6%", "tone": "pass"},
        {"label": "无障碍通过率", "value": "99.6%", "delta": "+2.1%", "tone": "info"},
        {"label": "待复核告警", "value": "3 项", "delta": "-5 项", "tone": "warn"},
    ]
    shares = spec.get("shares") or [
        {"name": "核心文档工作台", "pct": 42},
        {"name": "设计令牌流水线", "pct": 29},
        {"name": "离线审查看板", "pct": 19},
        {"name": "多端导出接口", "pct": 10},
    ]
    records = spec.get("records") or [
        {"id": "REL-2412", "name": "清禾设计令牌 v5.1 发布", "owner": "林致远", "status": "已通过", "tone": "pass", "latency": "294 ms"},
        {"id": "REL-2411", "name": "双模式对比度自动校准", "owner": "周明川", "status": "已通过", "tone": "pass", "latency": "312 ms"},
        {"id": "REL-2410", "name": "移动端窄屏表格重排", "owner": "陈思远", "status": "复核中", "tone": "warn", "latency": "346 ms"},
        {"id": "REL-2409", "name": "离线规范书无障碍巡检", "owner": "沈嘉禾", "status": "已通过", "tone": "pass", "latency": "288 ms"},
    ]

    has_custom_kpis = bool(spec.get("kpis"))
    has_custom_shares = bool(spec.get("shares"))
    has_custom_records = bool(spec.get("records"))
    has_custom_trend = bool(spec.get("trend"))
    if production_mode and not has_custom_kpis:
        kpis = [
            {"label": "核心业务指标", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "性能响应指标", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "质量达标率", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
            {"label": "待处理告警", "value": "待配置真实数据", "delta": "暂无来源", "tone": "neutral"},
        ]
    if production_mode and not has_custom_shares:
        shares = []
    if production_mode and not has_custom_records:
        records = []
    kpi_val_style = ' style="font-size:1.25rem;"' if (production_mode and not has_custom_kpis) else ""
    kpi_html = "".join(
        '<article class="card kpi-card">'
        f'<div class="kpi-label">{html.escape(str(k["label"]))}</div>'
        f'<div class="kpi-value num"{kpi_val_style}>{html.escape(str(k["value"]))}</div>'
        f'<span class="badge badge-{html.escape(str(k.get("tone", "info")))} num">{html.escape(str(k["delta"]))}</span>'
        "</article>"
        for k in kpis
    )
    share_html = '<p style="margin:0;color:var(--fg-muted);">待配置真实数据：接入模块分布数据源后自动渲染占比条。</p>' if not shares else "".join(
        '<div class="share-item">'
        f'<div class="share-head"><span>{html.escape(str(s["name"]))}</span><strong class="num">{int(s["pct"])}%</strong></div>'
        f'<div class="share-track"><span class="share-fill" style="width:{max(4, min(100, int(s["pct"])))}%"></span></div>'
        "</div>"
        for s in shares
    )
    rec_rows = '<tr><td colspan="5" class="cell-desc" style="color:var(--fg-muted);">待配置真实数据：接入构建与审计流水后自动展示记录。</td></tr>' if not records else "".join(
        "<tr>"
        f'<td class="num cell-nowrap">{html.escape(str(r["id"]))}</td>'
        f'<td class="cell-desc"><strong>{html.escape(str(r["name"]))}</strong></td>'
        f'<td class="cell-nowrap">{html.escape(str(r["owner"]))}</td>'
        f'<td class="cell-nowrap"><span class="badge badge-{html.escape(str(r.get("tone", "pass")))}">{html.escape(str(r["status"]))}</span></td>'
        f'<td class="num-cell num">{html.escape(str(r["latency"]))}</td>'
        "</tr>"
        for r in records
    )

    trend_series = spec.get("trend") or [
        ("W1", 65.4),
        ("W2", 75.8),
        ("W3", 83.2),
        ("W4", 89.5),
        ("W5", 93.4),
        ("W6", 96.8),
    ]
    trend_coords: list[tuple[str, float, float, float]] = []
    for idx, (wk, val) in enumerate(trend_series[:6]):
        x_pt = 68.0 + idx * 96.0
        y_pt = 200.0 - (float(val) - 55.0) / 45.0 * 165.0
        trend_coords.append((str(wk), float(val), x_pt, round(y_pt, 1)))

    line_segs = [f"M {trend_coords[0][2]:.1f} {trend_coords[0][3]:.1f}"]
    for i in range(len(trend_coords) - 1):
        _, _, x0, y0 = trend_coords[i]
        _, _, x1, y1 = trend_coords[i + 1]
        cx0 = x0 + 38.0
        cx1 = x1 - 38.0
        line_segs.append(f"C {cx0:.1f} {y0:.1f}, {cx1:.1f} {y1:.1f}, {x1:.1f} {y1:.1f}")
    trend_line_d = " ".join(line_segs)
    trend_area_d = f"{trend_line_d} L {trend_coords[-1][2]:.1f} 200.0 L {trend_coords[0][2]:.1f} 200.0 Z"

    peak_wk, peak_val, peak_x, peak_y = max(trend_coords, key=lambda item: item[1])
    trend_dots_svg = "".join(
        (
            f'<circle cx="{x_pt:.1f}" cy="{y_pt:.1f}" r="6" fill="var(--accent-btn-bg)"/>'
            if wk == peak_wk
            else f'<circle cx="{x_pt:.1f}" cy="{y_pt:.1f}" r="4.5" fill="var(--surface)" stroke="var(--accent-btn-bg)" stroke-width="2.5"/>'
        )
        for wk, _, x_pt, y_pt in trend_coords
    )
    trend_xlabels_svg = "".join(
        f'<text x="{x_pt:.1f}" y="228" text-anchor="middle" fill="var(--fg-muted)" font-size="13">{html.escape(wk)}</text>'
        for wk, _, x_pt, _ in trend_coords
    )

    extra_css = """
.dash-shell {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr);
  min-height: 100vh;
}
.dash-sidebar {
  background: var(--surface);
  border-right: 1px solid var(--border);
  padding: 20px 16px;
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.side-nav { display: flex; flex-direction: column; gap: 6px; }
.side-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 0 12px;
  border-radius: var(--radius-md);
  color: var(--fg-sec);
  text-decoration: none;
  font-weight: 500;
}
.side-link.active, .side-link:hover { background: var(--surface-alt); color: var(--fg); }
.dash-main { min-width: 0; padding: 20px 24px 40px; }
.dash-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding-bottom: 18px;
  margin-bottom: 20px;
  border-bottom: 1px solid var(--border);
}
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  margin-bottom: 20px;
}
.kpi-label { font-size: 0.875rem; color: var(--fg-muted); }
.kpi-value { font-size: 1.75rem; font-weight: 700; color: var(--fg); margin: 6px 0 10px; }
.chart-row {
  display: grid;
  grid-template-columns: minmax(0, 1.55fr) minmax(0, 1fr);
  gap: 20px;
  margin-bottom: 20px;
}
.chart-scroll {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
}
.chart-scroll svg {
  min-width: 480px;
  width: 100%;
  height: auto;
}
.share-stack { display: flex; flex-direction: column; gap: 14px; margin-top: 12px; }
.share-head { display: flex; justify-content: space-between; gap: 8px; font-size: 0.9375rem; margin-bottom: 6px; }
.share-track { height: 10px; border-radius: var(--radius-pill); background: var(--surface-alt); overflow: hidden; }
.share-fill { display: block; height: 100%; border-radius: var(--radius-pill); background: var(--accent-btn-bg); }
@media (max-width: 960px) {
  .dash-shell { grid-template-columns: 1fr; }
  .dash-sidebar { border-right: none; border-bottom: 1px solid var(--border); padding: 12px 16px; }
  .side-nav { flex-direction: row; flex-wrap: wrap; }
  .chart-row { grid-template-columns: 1fr; }
  .dash-main { padding: 16px; }
}
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<div class="dash-shell">
  <aside class="dash-sidebar" aria-label="工作台导航">
    <a class="brand-link" href="#overview"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="side-nav" aria-label="侧栏菜单">
      <a class="side-link active" href="#overview">总览指标</a>
      <a class="side-link" href="#trend">趋势分析</a>
      <a class="side-link" href="#records">近期发布</a>
    </nav>
  </aside>

  <main id="overview" class="dash-main">
    <header class="dash-header">
      <div>
        <h1 style="margin-bottom:4px;font-size:clamp(1.35rem,2.4vw,1.875rem);">{esc_title}</h1>
        <p style="margin:0;">{esc_sub}</p>
      </div>
      <div class="nav-group">
        {('<span class="badge badge-neutral">待配置真实数据</span>') if (production_mode and not (has_custom_kpis and has_custom_shares and has_custom_records and has_custom_trend)) else '<span class="badge badge-pass">近 30 日实时基线</span>'}
        <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
      </div>
    </header>

    <section class="kpi-grid" aria-label="关键绩效指标">{kpi_html}</section>

    <section id="trend" class="chart-row">
      <article class="card">
        <div style="display:flex;flex-wrap:wrap;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:12px;">
          <h2 style="margin:0;font-size:1.1875rem;">周度交付吞吐与峰值趋势</h2>
          {(f'<span class="badge badge-neutral">待配置真实数据</span>') if (production_mode and not has_custom_trend) else (f'<span class="badge badge-info num">峰值 {peak_val:.1f} 分（{html.escape(peak_wk)}）</span>')}
        </div>
        {('<p style="margin:0;color:var(--fg-muted);">待配置真实数据：提供 <code>trend</code> 周度序列后自动绘制趋势图。</p>') if (production_mode and not has_custom_trend) else (f'''<div class="chart-scroll">
          <svg viewBox="0 0 600 250" role="img" aria-label="近六周界面质量得分平滑面积趋势图">
            <defs>
              <linearGradient id="yfAreaGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stop-color="var(--accent-btn-bg)" stop-opacity="0.28"/>
                <stop offset="100%" stop-color="var(--accent-btn-bg)" stop-opacity="0.02"/>
              </linearGradient>
            </defs>
            <line x1="56" y1="35" x2="572" y2="35" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="90" x2="572" y2="90" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="145" x2="572" y2="145" stroke="var(--border)" stroke-dasharray="4 4"/>
            <line x1="56" y1="200" x2="572" y2="200" stroke="var(--border-strong)"/>
            <text x="48" y="40" text-anchor="end" fill="var(--fg-muted)" font-size="13">100</text>
            <text x="48" y="95" text-anchor="end" fill="var(--fg-muted)" font-size="13">85</text>
            <text x="48" y="150" text-anchor="end" fill="var(--fg-muted)" font-size="13">70</text>
            <text x="48" y="205" text-anchor="end" fill="var(--fg-muted)" font-size="13">55</text>
            <path d="{trend_area_d}" fill="url(#yfAreaGrad)"/>
            <path d="{trend_line_d}" fill="none" stroke="var(--accent-btn-bg)" stroke-width="3"/>
            {trend_dots_svg}
            <rect x="{peak_x - 86:.1f}" y="{max(6.0, peak_y - 38):.1f}" width="88" height="24" rx="12" fill="var(--accent-soft)" stroke="var(--accent-border)" stroke-width="1"/>
            <text x="{peak_x - 42:.1f}" y="{max(22.0, peak_y - 22):.1f}" text-anchor="middle" fill="var(--accent-soft-fg, var(--accent))" font-size="13" font-weight="700">峰值 {peak_val:.1f}</text>
            {trend_xlabels_svg}
          </svg>
        </div>''')}
      </article>

      <article class="card">
        <h2 style="font-size:1.1875rem;">模块资源占比</h2>
        <p style="margin-bottom:8px;">按近 30 日构建与审阅任务次数统计。</p>
        <div class="share-stack">{share_html}</div>
      </article>
    </section>

    <section id="records" class="card">
      <h2 style="font-size:1.1875rem;margin-bottom:14px;">近期构建与审计记录</h2>
      <div class="table-wrap">
        <table class="table-wide">
          <thead>
            <tr>
              <th>编号</th>
              <th>变更事项</th>
              <th>负责人</th>
              <th>门禁状态</th>
              <th class="num-cell">构建耗时</th>
            </tr>
          </thead>
          <tbody>{rec_rows}</tbody>
        </table>
      </div>
    </section>
  </main>
</div>
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_docs_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)
    code_sample = str(
        spec.get("code")
        or (
            "python yf_design.py ui-kit tokens --out-dir ./dist/tokens \\\n"
            "  --palette warm-editorial --brand \"清禾设计系统\" --json"
        )
    )

    extra_css = """
.docs-layout {
  display: grid;
  grid-template-columns: 220px minmax(0, 1fr) 200px;
  gap: 28px;
  padding: 28px 0 48px;
  align-items: start;
}
.docs-toc, .docs-outline {
  position: sticky;
  top: 76px;
}
.toc-title { font-size: 0.8125rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; color: var(--fg-muted); margin-bottom: 10px; }
.toc-group { margin-bottom: 16px; }
.toc-group:last-child { margin-bottom: 0; }
.toc-group-label { font-size: 0.8125rem; font-weight: 600; color: var(--fg-muted); padding: 0 10px 6px; }
.toc-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 4px; }
.toc-link {
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  width: 100%;
  padding: 0 10px;
  border-radius: var(--radius-sm);
  color: var(--fg-sec);
  text-decoration: none;
  font-size: 0.9375rem;
}
.toc-link:hover, .toc-link.active { background: var(--surface-alt); color: var(--fg); font-weight: 600; }
.docs-article { max-width: 68ch; min-width: 0; }
.docs-article h1 { font-size: clamp(1.75rem, 3vw, 2.375rem); }
.docs-article h2 { font-size: 1.5rem; margin-top: 32px; }
.callout {
  padding: 16px 18px;
  border-radius: var(--radius-md);
  border-left: 4px solid var(--accent-btn-bg);
  background: var(--info-bg);
  color: var(--info-fg);
  margin: 20px 0;
}
.code-card {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  overflow: hidden;
  margin: 20px 0;
}
.code-head {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: center;
  gap: 8px;
  padding: 8px 14px;
  background: var(--surface-alt);
  border-bottom: 1px solid var(--border);
}
.code-pre {
  margin: 0;
  padding: 16px;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  max-width: 100%;
  white-space: pre;
  font-size: 0.875rem;
  line-height: 1.55;
  color: var(--fg);
}
.pager-row {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 220px), 1fr));
  gap: 14px;
  margin-top: 32px;
  padding-top: 24px;
  border-top: 1px solid var(--border);
}
@media (max-width: 1040px) {
  .docs-layout { grid-template-columns: 200px minmax(0, 1fr); }
  .docs-outline { display: none; }
}
@media (max-width: 760px) {
  .docs-layout { grid-template-columns: 1fr; }
  .docs-toc { position: static; border-bottom: 1px solid var(--border); padding-bottom: 12px; }
}
"""

    docs_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var copyBtn = document.getElementById('copyCodeBtn');
  var codeEl = document.getElementById('docsCodeBlock');
  var toast = document.getElementById('yfToast');
  if (!copyBtn || !codeEl) return;
  copyBtn.addEventListener('click', function () {
    var txt = codeEl.textContent || '';
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(txt).catch(function () {});
    }
    if (toast) {
      toast.textContent = '已复制命令示例';
      toast.classList.add('show');
      setTimeout(function () { toast.classList.remove('show'); }, 1600);
    }
  });
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#intro"><span class="brand-mark">{mark}</span><span>{esc_brand} 文档</span></a>
    <div class="nav-group">
      <a class="nav-link" href="#quickstart">快速开始</a>
      <a class="nav-link" href="#params">参数规格</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </div>
  </div>
</header>

<div class="container docs-layout">
  <nav class="docs-toc" aria-label="全站文档导航">
    <div class="toc-title">全站文档导航</div>
    <div class="toc-group">
      <div class="toc-group-label">入门与安装</div>
      <ul class="toc-list">
        <li><a class="toc-link" href="#quickstart">快速开始</a></li>
      </ul>
    </div>
    <div class="toc-group">
      <div class="toc-group-label">核心规范</div>
      <ul class="toc-list">
        <li><a class="toc-link active" href="#intro" aria-current="page">OKLCH 令牌规范</a></li>
        <li><a class="toc-link" href="#params">CLI 参数参考</a></li>
      </ul>
    </div>
    <div class="toc-group">
      <div class="toc-group-label">工程质量</div>
      <ul class="toc-list">
        <li><a class="toc-link" href="#audit">视觉门禁审计</a></li>
      </ul>
    </div>
  </nav>

  <main class="docs-article">
    <section id="intro">
      <span class="eyebrow">API &amp; Engineering Guide</span>
      <h1>{esc_title}</h1>
      <p>{esc_sub}</p>
      <div class="callout">
        <strong>设计原则：</strong>所有输出文件均保持 100% 离线自包含，浅/深双模式通过独立 OKLCH 明度映射锁定对比度，避免直接反色导致的可读性崩塌。
      </div>
    </section>

    <section id="quickstart">
      <h2>快速导出令牌</h2>
      <p>执行以下命令即可一次性产出 W3C DTCG JSON、生产级 CSS 变量表、Tailwind CSS v4 主题配置与离线设计系统规范书。</p>
      <div class="code-card">
        <div class="code-head">
          <span class="badge badge-neutral num">Shell</span>
          <button type="button" class="btn" id="copyCodeBtn">复制命令</button>
        </div>
        <pre class="code-pre"><code id="docsCodeBlock">{html.escape(code_sample)}</code></pre>
      </div>
    </section>

    <section id="params">
      <h2>CLI 参数规格</h2>
      <div class="table-wrap">
        <table>
          <thead><tr><th>参数名</th><th>类型</th><th>默认值</th><th>说明</th></tr></thead>
          <tbody>
            <tr><td class="cell-nowrap"><code>--out-dir</code></td><td class="cell-nowrap">Path</td><td class="cell-nowrap">必填</td><td class="cell-desc">令牌与规范书输出目录</td></tr>
            <tr><td class="cell-nowrap"><code>--palette</code></td><td class="cell-nowrap">String</td><td class="cell-nowrap">warm-editorial</td><td class="cell-desc">策展预设色板名称</td></tr>
            <tr><td class="cell-nowrap"><code>--accent</code></td><td class="cell-nowrap">Hex</td><td class="cell-nowrap">无</td><td class="cell-desc">自定义品牌主色（自动避开默认蓝灰）</td></tr>
            <tr><td class="cell-nowrap"><code>--reference-image</code></td><td class="cell-nowrap">Path</td><td class="cell-nowrap">无</td><td class="cell-desc">从标杆参考图自动抽取配色方案</td></tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="audit">
      <h2>门禁验收说明</h2>
      <p>生成完成后可衔接 <code>ui-audit --render</code> 对页面执行 1440px、320px、200% 字体缩放、键盘 Tab 焦点以及深色模式合成背景对比度实测。</p>
      <div class="pager-row">
        <a class="btn" href="#intro">上一篇：设计令牌总览</a>
        <a class="btn btn-primary" href="#quickstart">下一篇：改版对比看板</a>
      </div>
    </section>
  </main>

  <aside class="docs-outline" aria-label="页内大纲">
    <div class="toc-title">本页大纲</div>
    <ul class="toc-list">
      <li><a class="toc-link" href="#intro">体系概述</a></li>
      <li><a class="toc-link" href="#quickstart">快速导出令牌</a></li>
      <li><a class="toc-link" href="#params">CLI 参数规格</a></li>
      <li><a class="toc-link" href="#audit">门禁验收说明</a></li>
    </ul>
  </aside>
</div>

<div id="yfToast" class="toast" role="status" aria-live="polite"></div>
<footer class="site-footer">
  <div class="container">{esc_brand} · 技术文档与 API 指南模板</div>
</footer>
<script>{docs_js}</script>
</body>
</html>
"""


def _render_pricing_html(bundle: dict[str, Any], title: str, subtitle: str, brand: str, spec: dict[str, Any], *, production_mode: bool = False) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "清")
    esc_title = html.escape(title)
    esc_sub = html.escape(subtitle)

    plans = spec.get("plans") or [
        {
            "name": "基础版",
            "desc": "面向独立设计师与个人开发者",
            "monthly": 99,
            "annual": 79,
            "featured": False,
            "cta": "启用基础版",
            "points": ["完整 OKLCH 色板与 DTCG 令牌导出", "4 套离线双模式页面骨架", "本地静态与真浏览器审计工具"],
        },
        {
            "name": "专业团队版",
            "desc": "面向多产品线研发与设计系统团队",
            "monthly": 299,
            "annual": 239,
            "featured": True,
            "cta": "选择专业团队版",
            "points": ["包含基础版全部能力", "参考图自动抽色与多品牌主题管理", "改版前后双模式视觉对比看板与 CI 门禁"],
        },
        {
            "name": "企业定制版",
            "desc": "面向高合规与私有化部署组织",
            "monthly": 799,
            "annual": 639,
            "featured": False,
            "cta": "联系顾问评估",
            "points": ["私有化离线组件库与规范定制", "多语种无障碍与 AAA 级对比度保障", "专属架构评审与团队培训支持"],
        },
    ]
    faqs = spec.get("faqs") or [
        ("按年计费与按月计费可以随时切换吗？", "支持。在账单周期结束前随时切换，系统将按剩余天数自动折算差额。"),
        ("导出的设计令牌是否支持 Tailwind CSS v4？", "支持。每次导出都会同步生成标准 W3C DTCG JSON、原生 CSS 变量以及 Tailwind v4 @theme 文件。"),
        ("离线环境下能否完整运行所有审美与无障碍审计？", "可以。所有脚本与模板零外部 CDN 依赖，在内网或完全断网环境下均可完成静态与本地浏览器审计。"),
    ]

    has_custom_plans = bool(spec.get("plans"))
    if production_mode and not has_custom_plans:
        plans = [
            {
                "name": "基础版",
                "desc": "面向独立设计师与个人开发者",
                "monthly": None,
                "annual": None,
                "featured": False,
                "cta": "联系确认报价",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
            {
                "name": "专业团队版",
                "desc": "面向多产品线研发与设计系统团队",
                "monthly": None,
                "annual": None,
                "featured": True,
                "cta": "联系确认报价",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
            {
                "name": "企业定制版",
                "desc": "面向高合规与私有化部署组织",
                "monthly": None,
                "annual": None,
                "featured": False,
                "cta": "联系顾问评估",
                "points": ["待配置真实数据：请通过 spec.plans 传入各版本权益与价格"],
            },
        ]
    plan_cards = []
    for p in plans:
        featured = bool(p.get("featured"))
        pts = "".join(f"<li>{html.escape(str(item))}</li>" for item in p["points"])
        plan_cards.append(
            f'<article class="card plan-card{" plan-featured" if featured else ""}">'
            + ('<span class="badge badge-neutral">待配置方案</span>' if (p.get("monthly") is None or p.get("annual") is None) else ('<span class="badge badge-accent">推荐方案</span>' if featured else '<span class="badge badge-neutral">标准方案</span>'))
            + f'<h2 style="margin-top:12px;font-size:1.375rem;">{html.escape(str(p["name"]))}</h2>'
            + f'<p>{html.escape(str(p["desc"]))}</p>'
            + ('<div class="price-line"><span class="price-num" style="font-size:1.375rem;">待配置真实数据</span></div>' if (p.get("monthly") is None or p.get("annual") is None) else (f'<div class="price-line num"><span class="price-num" data-monthly="{int(p["monthly"])}" data-annual="{int(p["annual"])}">¥{int(p["monthly"])}</span>' + '<span class="price-unit"> / 月</span></div>'))
            + ""
            + f'<ul class="plan-list">{pts}</ul>'
            + f'<button type="button" class="btn{" btn-primary" if featured else ""}" style="width:100%;margin-top:auto;">{html.escape(str(p["cta"]))}</button>'
            + "</article>"
        )

    faq_html = "".join(
        '<details class="faq-item">'
        f'<summary class="faq-summary">{html.escape(str(q))}</summary>'
        f'<p class="faq-answer">{html.escape(str(a))}</p>'
        "</details>"
        for q, a in faqs
    )

    extra_css = """
.pricing-hero { text-align: center; padding: 44px 0 28px; }
.pricing-hero h1 { font-size: clamp(1.85rem, 3.6vw, 2.75rem); }
.pricing-hero p { max-width: 58ch; margin: 0 auto 24px; }
.billing-switch {
  display: inline-grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
  padding: 4px;
  border-radius: 12px;
  max-width: 100%;
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
.billing-btn {
  min-height: 44px;
  min-width: 44px;
  padding: 10px 14px;
  border-radius: 8px;
  border: 1px solid transparent;
  background: transparent;
  color: var(--fg-sec);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  white-space: nowrap;
  cursor: pointer;
}
.billing-btn.active {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
}
.plan-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
  margin-bottom: 40px;
}
.plan-card { display: flex; flex-direction: column; }
.plan-card .badge { align-self: flex-start; width: fit-content; }
.plan-featured { border: 2px solid var(--accent-btn-bg); box-shadow: var(--elevation-md); }
.price-line { margin: 12px 0 18px; }
.price-num { font-size: 2.125rem; font-weight: 700; color: var(--fg); }
.price-unit { font-size: 0.9375rem; color: var(--fg-muted); }
.plan-list { margin: 0 0 24px; padding-left: 20px; color: var(--fg-sec); }
.plan-list li { margin-bottom: 8px; }
.faq-stack { display: flex; flex-direction: column; gap: 12px; margin-top: 16px; }
.faq-item {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 4px 16px;
}
.faq-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  min-height: 44px;
  font-weight: 600;
  color: var(--fg);
  cursor: pointer;
  list-style: none;
}
.faq-summary::-webkit-details-marker { display: none; }
.faq-summary::after {
  content: "＋";
  flex: 0 0 auto;
  font-size: 1.125rem;
  font-weight: 700;
  color: var(--accent);
}
.faq-item[open] .faq-summary::after {
  content: "−";
}
.faq-answer { margin: 4px 0 14px; }
"""

    pricing_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var monthlyBtn = document.getElementById('billMonthly');
  var annualBtn = document.getElementById('billAnnual');
  var prices = document.querySelectorAll('.price-num');
  var units = document.querySelectorAll('.price-unit');
  function applyMode(mode) {
    var isAnnual = mode === 'annual';
    if (monthlyBtn) {
      monthlyBtn.classList.toggle('active', !isAnnual);
      monthlyBtn.setAttribute('aria-pressed', !isAnnual ? 'true' : 'false');
    }
    if (annualBtn) {
      annualBtn.classList.toggle('active', isAnnual);
      annualBtn.setAttribute('aria-pressed', isAnnual ? 'true' : 'false');
    }
    prices.forEach(function (el) {
      var val = el.getAttribute(isAnnual ? 'data-annual' : 'data-monthly');
      if (val !== null) el.textContent = '¥' + val;
    });
    units.forEach(function (u) {
      u.textContent = isAnnual ? ' / 月（按年计费）' : ' / 月';
    });
  }
  if (monthlyBtn) monthlyBtn.addEventListener('click', function () { applyMode('monthly'); });
  if (annualBtn) annualBtn.addEventListener('click', function () { applyMode('annual'); });
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#plans"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="定价页导航">
      <a class="nav-link" href="#plans">方案价格</a>
      <a class="nav-link" href="#matrix">功能对比</a>
      <a class="nav-link" href="#faq">常见问题</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main class="container">
  <section class="pricing-hero">
    <span class="eyebrow">Transparent Pricing</span>
    <h1>{esc_title}</h1>
    <p>{esc_sub}</p>
    <div class="billing-switch" role="group" aria-label="计费周期切换">
      <button type="button" class="billing-btn active" id="billMonthly" aria-pressed="true">按月计费</button>
      <button type="button" class="billing-btn" id="billAnnual" aria-pressed="false">{"按年计费" if (production_mode and not has_custom_plans) else "按年省 20%"}</button>
    </div>
  </section>

  <section id="plans" class="plan-grid" aria-label="方案卡片">
    {"".join(plan_cards)}
  </section>

  <section id="matrix" style="margin-bottom:40px;">
    <h2>完整功能对比矩阵</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>能力项</th><th>基础版</th><th>专业团队版</th><th>企业定制版</th></tr>
        </thead>
        <tbody>
          <tr><td class="cell-desc">W3C DTCG / CSS / Tailwind v4 导出</td><td class="cell-nowrap">支持</td><td class="cell-nowrap">支持</td><td class="cell-nowrap">支持</td></tr>
          <tr><td class="cell-desc">浅/深双模式 WCAG 2.1 自动校准</td><td class="cell-nowrap">AA 级</td><td class="cell-nowrap">AA / AAA 级</td><td class="cell-nowrap">AA / AAA 级</td></tr>
          <tr><td class="cell-desc">参考图抽色与多品牌主题管理</td><td class="cell-nowrap">单品牌</td><td class="cell-nowrap">多品牌</td><td class="cell-nowrap">无上限</td></tr>
          <tr><td class="cell-desc">改版前后视觉对比看板</td><td class="cell-nowrap">基础版</td><td class="cell-nowrap">完整版</td><td class="cell-nowrap">完整版 + CI 集成</td></tr>
        </tbody>
      </table>
    </div>
  </section>

  <section id="faq">
    <h2>常见问题解答</h2>
    <div class="faq-stack">{faq_html}</div>
  </section>
</main>

<footer class="site-footer">
  <div class="container">{esc_brand} · 透明定价与方案对比模板</div>
</footer>
<script>{pricing_js}</script>
</body>
</html>
"""


_DEFAULT_COPY: dict[str, tuple[str, str]] = {
    "landing": (
        "以出版级秩序构建可审计的现代界面",
        "将 OKLCH 感知均匀色板、W3C DTCG 令牌与双模式无障碍门禁融为一体，让每一次前端交付兼具辨识度与工程可靠性。",
    ),
    "dashboard": (
        "设计系统与前端质量观测台",
        "实时追踪令牌覆盖率、渲染对比度与窄屏重排健康状态。",
    ),
    "docs": (
        "设计令牌与 UI 骨架工程指南",
        "通过单源令牌配置生成生产可用的 CSS 变量、Tailwind v4 主题与离线审阅页面。",
    ),
    "pricing": (
        "清晰克制的团队方案与透明定价",
        "按团队规模灵活选择，所有方案均包含完整离线令牌导出与双模式无障碍保障。",
    ),
}


def scaffold_ui_page(
    template: str,
    out_html: Path,
    *,
    title: str = "",
    subtitle: str = "",
    brand: str = "清禾工坊",
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | None = None,
    font_style: str | None = None,
    spec: dict[str, Any] | None = None,
    production_mode: bool = False,
) -> dict[str, Any]:
    """生成 4 套反 AI 味离线单文件 HTML 骨架（landing / dashboard / docs / pricing）。"""
    tpl = str(template or "").strip().lower()
    if tpl not in UI_TEMPLATES:
        raise ValueError(f"未知 UI 模板 {template!r}，可选：{', '.join(UI_TEMPLATES)}")

    spec_data = dict(spec or {})
    default_title, default_sub = _DEFAULT_COPY[tpl]
    final_brand = str(spec_data.get("brand") or brand)
    final_title = str(title or spec_data.get("title") or default_title)
    has_title = bool(title or spec_data.get("title"))
    has_sub = bool(subtitle or spec_data.get("subtitle"))
    final_sub = str(subtitle or spec_data.get("subtitle") or default_sub)
    sample_fields: list[str] = []
    pending_confirmation: list[dict[str, str]] = []
    if not has_title:
        sample_fields.append("title")
    if not has_sub:
        sample_fields.append("subtitle")
    if tpl == "landing":
        if not spec_data.get("metrics"):
            sample_fields.append("metrics")
            pending_confirmation.append({
                "field": "metrics",
                "reason": (
                    "未提供真实指标来源；正式交付模式下已省略 .metric-band 指标带，避免自动填入模板样例数字。"
                    if production_mode
                    else "使用了模板样例业绩指标（42 ms / 100% / 0 依赖），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("features"):
            sample_fields.append("features")
    elif tpl == "dashboard":
        if not spec_data.get("kpis"):
            sample_fields.append("kpis")
            pending_confirmation.append({
                "field": "kpis",
                "reason": (
                    "未提供真实 KPI 数据来源；正式交付模式下已使用「待配置真实数据」占位说明。"
                    if production_mode
                    else "使用了模板样例 KPI 数字（1,284 / 318 ms / 99.6% / 3 项），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("shares"):
            sample_fields.append("shares")
            pending_confirmation.append({
                "field": "shares",
                "reason": (
                    "未提供真实模块占比来源；正式交付模式下已隐藏虚构百分比条。"
                    if production_mode
                    else "使用了模板样例模块占比（42% / 29% / 19% / 10%），正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("records"):
            sample_fields.append("records")
            pending_confirmation.append({
                "field": "records",
                "reason": (
                    "未提供真实构建与审计记录；正式交付模式下已展示「待配置真实数据」空态行。"
                    if production_mode
                    else "使用了模板样例发布记录，正式交付前请替换为真实数据。"
                ),
            })
        if not spec_data.get("trend"):
            sample_fields.append("trend")
            pending_confirmation.append({
                "field": "trend",
                "reason": (
                    "未提供真实周度趋势序列；正式交付模式下已隐藏样例趋势折线图。"
                    if production_mode
                    else "使用了模板样例六周趋势曲线数据，正式交付前请替换为真实数据。"
                ),
            })
    elif tpl == "docs":
        if not spec_data.get("sections"):
            sample_fields.append("sections")
    elif tpl == "pricing":
        if not spec_data.get("plans"):
            sample_fields.append("plans")
            pending_confirmation.append({
                "field": "plans",
                "reason": (
                    "未提供真实方案与价格来源；正式交付模式下已使用「待配置真实数据」占位说明并隐藏虚构折扣比例。"
                    if production_mode
                    else "使用了模板样例定价方案（¥99 / ¥299 / ¥799 及按年省 20%），正式交付前请替换为真实定价。"
                ),
            })

    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=reference_image,
        font_style=font_style,
    )

    renderers = {
        "landing": _render_landing_html,
        "dashboard": _render_dashboard_html,
        "docs": _render_docs_html,
        "pricing": _render_pricing_html,
    }
    html_text = renderers[tpl](bundle, final_title, final_sub, final_brand, spec_data, production_mode=bool(production_mode))
    target = Path(out_html)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(html_text, encoding="utf-8")

    return {
        "ok": True,
        "template": tpl,
        "output": str(target),
        "palette": bundle["source"],
        "brand": final_brand,
        "title": final_title,
        "production_mode": bool(production_mode),
        "is_sample_copy": len(sample_fields) > 0,
        "sample_fields": sample_fields,
        "pending_confirmation": pending_confirmation,
    }


def _rel_src(target: Path, base_dir: Path) -> str:
    rel = os.path.relpath(str(target.resolve()), str(base_dir.resolve()))
    return quote(Path(rel).as_posix(), safe="/:@!$&'()*+,;=-._~")


def _escape_report_text(raw: str) -> str:
    """转义对比看板中的审计证据文本，并将字面十六进制色码与 Emoji 编码为 HTML 实体，避免看板静态自检误报改版前违规内容。"""
    escaped = html.escape(raw)
    escaped = re.sub(r"#([0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?)\b", r"&#35;\1", escaped)
    return re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", lambda m: f"&#x{ord(m.group(0)):X};", escaped)


def _render_compare_html(
    bundle: dict[str, Any],
    *,
    title: str,
    before_html: Path,
    after_html: Path,
    out_dir: Path,
    before_static: dict[str, Any],
    after_static: dict[str, Any],
    before_rendered: dict[str, Any],
    after_rendered: dict[str, Any],
) -> str:
    esc_title = html.escape(title)
    b_se, a_se = int(before_static["error_count"]), int(after_static["error_count"])
    b_sw, a_sw = int(before_static["warning_count"]), int(after_static["warning_count"])
    b_re, a_re = int(before_rendered["error_count"]), int(after_rendered["error_count"])
    b_rw, a_rw = int(before_rendered["warning_count"]), int(after_rendered["warning_count"])

    kpi_items = (
        ("静态审计错误", b_se, a_se),
        ("静态审计警告", b_sw, a_sw),
        ("渲染审计错误", b_re, a_re),
        ("渲染审计警告", b_rw, a_rw),
    )
    kpi_cards = []
    for label, bv, av in kpi_items:
        tone = "pass" if av == 0 else ("warn" if av < bv else "fail")
        kpi_cards.append(
            '<article class="card">'
            f'<div class="kpi-label">{html.escape(label)}</div>'
            f'<div class="kpi-value num">{bv} → {av}</div>'
            f'<span class="badge badge-{tone}">{"已清零" if av == 0 else f"变化 {av - bv:+d}"}</span>'
            "</article>"
        )

    shots_before = out_dir / "shots_before"
    shots_after = out_dir / "shots_after"
    shot_pairs = (
        ("浅色桌面 1440px", "desktop-1440.png", "shot-frame-desktop"),
        ("深色桌面 1440px", "desktop-1440-dark.png", "shot-frame-desktop"),
        ("窄屏移动 320px", "narrow-320.png", "shot-frame-mobile"),
    )
    compare_sections: list[str] = []
    for sec_label, fname, frame_cls in shot_pairs:
        b_img = shots_before / fname
        a_img = shots_after / fname
        b_src = html.escape(_rel_src(b_img, out_dir), quote=True) if b_img.is_file() else ""
        a_src = html.escape(_rel_src(a_img, out_dir), quote=True) if a_img.is_file() else ""
        compare_sections.append(
            '<section class="card compare-block">'
            f'<h3 style="margin-bottom:14px;">{html.escape(sec_label)}</h3>'
            '<div class="pair-grid">'
            '<figure class="shot-card">'
            '<figcaption class="shot-cap"><span>改版前</span><span class="badge badge-fail">Before</span></figcaption>'
            + (
                f'<button type="button" class="shot-btn" data-src="{b_src}" data-label="{html.escape(sec_label)} · 改版前">'
                f'<span class="shot-frame {frame_cls}"><img src="{b_src}" alt="{html.escape(sec_label)} 改版前截图"></span>'
                '<span class="shot-hint">点击灯箱查看全页长图</span></button>'
                if b_src else '<div class="shot-empty">无截图</div>'
            )
            + "</figure>"
            '<figure class="shot-card">'
            '<figcaption class="shot-cap"><span>改版后</span><span class="badge badge-pass">After</span></figcaption>'
            + (
                f'<button type="button" class="shot-btn" data-src="{a_src}" data-label="{html.escape(sec_label)} · 改版后">'
                f'<span class="shot-frame {frame_cls}"><img src="{a_src}" alt="{html.escape(sec_label)} 改版后截图"></span>'
                '<span class="shot-hint">点击灯箱查看全页长图</span></button>'
                if a_src else '<div class="shot-empty">无截图</div>'
            )
            + "</figure>"
            "</div></section>"
        )

    before_all = list(before_static.get("findings", [])) + list(before_rendered.get("findings", []))
    after_all = list(after_static.get("findings", [])) + list(after_rendered.get("findings", []))
    before_total = b_se + b_sw + b_re + b_rw
    after_total = a_se + a_sw + a_re + a_rw
    resolved_total = max(0, before_total - after_total)

    before_groups: dict[tuple[str, str], dict[str, Any]] = {}
    for f in before_all:
        key = (str(f.get("code", "")), str(f.get("rule", "")))
        if key not in before_groups:
            before_groups[key] = {"count": 0, "evidence": str(f.get("evidence", ""))}
        before_groups[key]["count"] += 1

    after_groups: dict[tuple[str, str], dict[str, Any]] = {}
    for f in after_all:
        key = (str(f.get("code", "")), str(f.get("rule", "")))
        if key not in after_groups:
            after_groups[key] = {"count": 0, "evidence": str(f.get("evidence", ""))}
        after_groups[key]["count"] += 1

    rows_html: list[str] = []
    for (code, rule), info in before_groups.items():
        b_cnt = int(info["count"])
        a_cnt = int(after_groups.get((code, rule), {}).get("count", 0))
        resolved = a_cnt == 0
        badge_cls = "badge-pass" if resolved else "badge-fail"
        status_txt = "已修复" if resolved else (f"仍存在 (×{a_cnt})" if a_cnt > 1 else "仍存在")
        code_suffix = f' <span class="badge badge-neutral num">×{b_cnt}</span>' if b_cnt > 1 else ""
        rows_html.append(
            "<tr>"
            f'<td class="num cell-nowrap">{html.escape(rule)}</td>'
            f'<td class="cell-nowrap"><code>{html.escape(code)}</code>{code_suffix}</td>'
            f'<td class="cell-desc">{_escape_report_text(str(info["evidence"]))}</td>'
            f'<td class="cell-nowrap"><span class="badge {badge_cls}">{status_txt}</span></td>'
            "</tr>"
        )
    for (code, rule), info in after_groups.items():
        if (code, rule) in before_groups:
            continue
        a_cnt = int(info["count"])
        code_suffix = f' <span class="badge badge-neutral num">×{a_cnt}</span>' if a_cnt > 1 else ""
        rows_html.append(
            "<tr>"
            f'<td class="num cell-nowrap">{html.escape(rule)}</td>'
            f'<td class="cell-nowrap"><code>{html.escape(code)}</code>{code_suffix}</td>'
            f'<td class="cell-desc">{_escape_report_text(str(info["evidence"]))}</td>'
            '<td class="cell-nowrap"><span class="badge badge-warn">改版后残留</span></td>'
            "</tr>"
        )
    if not rows_html:
        rows_html.append('<tr><td colspan="4">改版前后均未检出违规条目。</td></tr>')

    extra_css = """
.cmp-hero { padding: 28px 0 20px; }
.cmp-hero h1 { font-size: clamp(1.5rem, 3vw, 2.25rem); }
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  margin-bottom: 24px;
}
.kpi-label { font-size: 0.875rem; color: var(--fg-muted); }
.kpi-value { font-size: 1.75rem; font-weight: 700; color: var(--fg); margin: 6px 0 10px; }
.compare-stack { display: flex; flex-direction: column; gap: 20px; margin-bottom: 28px; }
.pair-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 16px;
}
.shot-card { margin: 0; display: flex; flex-direction: column; gap: 10px; }
.shot-cap { display: flex; justify-content: space-between; align-items: center; font-weight: 600; color: var(--fg); }
.shot-btn {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  width: 100%;
  min-height: 44px;
  min-width: 44px;
  padding: 10px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  color: var(--fg);
  text-align: center;
  cursor: zoom-in;
}
.shot-frame {
  display: block;
  width: 100%;
  overflow: hidden;
  border-radius: 8px;
  border: 1px solid var(--border);
  background: var(--bg);
}
.shot-frame-desktop {
  aspect-ratio: 16 / 10;
}
.shot-frame-mobile {
  width: min(260px, 100%);
  aspect-ratio: 9 / 16;
  margin: 0 auto;
}
.shot-frame img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: top left;
  display: block;
}
.shot-hint {
  display: block;
  font-size: 0.8125rem;
  color: var(--fg-muted);
}
.shot-empty { padding: 28px; text-align: center; color: var(--fg-muted); border: 1px dashed var(--border-strong); border-radius: var(--radius-md); }
.lightbox-img { width: 100%; height: auto; border-radius: var(--radius-sm); }
.rules-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}
.rules-summary {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  max-width: 100%;
}
.rules-delta {
  font-size: 0.875rem;
  color: var(--fg-sec);
  font-variant-numeric: tabular-nums;
}
"""

    cmp_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var dlg = document.getElementById('cmpLightbox');
  var img = document.getElementById('cmpLightboxImg');
  var cap = document.getElementById('cmpLightboxTitle');
  var closeBtn = document.getElementById('cmpLightboxClose');
  document.querySelectorAll('.shot-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      if (!dlg || !img || !dlg.showModal) return;
      img.src = btn.getAttribute('data-src') || '';
      img.alt = btn.getAttribute('data-label') || '截图预览';
      if (cap) cap.textContent = btn.getAttribute('data-label') || '截图预览';
      dlg.showModal();
    });
  });
  if (closeBtn && dlg) {
    closeBtn.addEventListener('click', function () { dlg.close(); });
  }
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title}</title>
<style>
{_shared_base_css(bundle)}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">对</span><span>{esc_title}</span></a>
    <div class="nav-group">
      <a class="nav-link" href="#visuals">视觉对比</a>
      <a class="nav-link" href="#rules">门禁核销</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </div>
  </div>
</header>

<main id="top" class="container">
  <section class="cmp-hero">
    <span class="eyebrow">Before / After Dual-Mode Visual Audit</span>
    <h1>{esc_title}</h1>
    <p>改版前目标：<code>{html.escape(before_html.name)}</code> · 改版后目标：<code>{html.escape(after_html.name)}</code></p>
  </section>

  <section class="kpi-grid" aria-label="改版前后核心指标变化">
    {"".join(kpi_cards)}
  </section>

  <section id="visuals" class="compare-stack" aria-label="双模式多视口截图对比">
    {"".join(compare_sections)}
  </section>

  <section id="rules" class="card">
    <div class="rules-head">
      <h2 style="font-size:1.25rem;margin:0;">门禁核销明细表</h2>
      <div class="rules-summary">
        <span class="badge badge-pass">累计核销 {resolved_total} 项</span>
        <span class="rules-delta">改版前 {before_total} 项 → 改版后 {after_total} 项</span>
      </div>
    </div>
    <div class="table-wrap">
      <table class="table-compare">
        <thead><tr><th>规则</th><th>检查项代码</th><th>检出证据</th><th>核销状态</th></tr></thead>
        <tbody>{"".join(rows_html)}</tbody>
      </table>
    </div>
  </section>
</main>

<dialog id="cmpLightbox" class="yf-dialog" aria-labelledby="cmpLightboxTitle">
  <div class="dialog-head">
    <h3 id="cmpLightboxTitle" style="margin:0;">截图放大预览</h3>
    <button type="button" class="btn" id="cmpLightboxClose">关闭</button>
  </div>
  <div class="dialog-body">
    <img id="cmpLightboxImg" class="lightbox-img" src="" alt="">
  </div>
</dialog>

<footer class="site-footer">
  <div class="container">yf-design 离线网页改版前后视觉诊断与对比看板</div>
</footer>
<script>{cmp_js}</script>
</body>
</html>
"""


def build_redesign_compare(
    before_html: Path,
    after_html: Path,
    out_dir: Path,
    *,
    title: str = "网页视觉诊断与改版前后对比报告",
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | None = None,
) -> dict[str, Any]:
    """对改版前后 HTML 执行静态 + 浅/深真渲染审计，生成离线交互式对比看板。"""
    import ui_audit

    before_path = Path(before_html).resolve()
    after_path = Path(after_html).resolve()
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    before_static = ui_audit.audit_paths([before_path])
    after_static = ui_audit.audit_paths([after_path])
    before_rendered = ui_audit.audit_rendered_html(
        before_path,
        out_dir=target_dir / "shots_before",
        check_dark=True,
    )
    after_rendered = ui_audit.audit_rendered_html(
        after_path,
        out_dir=target_dir / "shots_after",
        check_dark=True,
    )

    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=reference_image,
    )
    compare_html = target_dir / "ui_compare.html"
    compare_html.write_text(
        _render_compare_html(
            bundle,
            title=title,
            before_html=before_path,
            after_html=after_path,
            out_dir=target_dir,
            before_static=before_static,
            after_static=after_static,
            before_rendered=before_rendered,
            after_rendered=after_rendered,
        ),
        encoding="utf-8",
    )

    summary = {
        "ok": True,
        "title": title,
        "palette": bundle["source"],
        "before": {
            "html": str(before_path),
            "static": before_static,
            "rendered": {
                "ok": before_rendered["ok"],
                "error_count": before_rendered["error_count"],
                "warning_count": before_rendered["warning_count"],
                "findings": before_rendered["findings"],
                "dark_mode_responded": before_rendered["metrics"].get("dark_mode_responded"),
            },
        },
        "after": {
            "html": str(after_path),
            "static": after_static,
            "rendered": {
                "ok": after_rendered["ok"],
                "error_count": after_rendered["error_count"],
                "warning_count": after_rendered["warning_count"],
                "findings": after_rendered["findings"],
                "dark_mode_responded": after_rendered["metrics"].get("dark_mode_responded"),
            },
        },
        "delta": {
            "static_errors": after_static["error_count"] - before_static["error_count"],
            "static_warnings": after_static["warning_count"] - before_static["warning_count"],
            "rendered_errors": after_rendered["error_count"] - before_rendered["error_count"],
            "rendered_warnings": after_rendered["warning_count"] - before_rendered["warning_count"],
        },
        "files": {
            "compare_html": str(compare_html),
            "compare_json": str(target_dir / "ui_compare.json"),
        },
    }
    write_json(target_dir / "ui_compare.json", summary)
    return summary


def _build_react_components_css(framework: str = "React") -> str:
    """生产级 React / Vue 3 组件套件样式表（纯 OKLCH CSS 变量、同心圆角、≥36px 触控热区、零 Tailwind 默认色）。"""
    return (
        f"/* Generated by yf-design ui_kit.py — Accessible {framework} Component Kit Styles */\n"
        + """:root {
  color-scheme: light dark;
}
*, *::before, *::after {
  box-sizing: border-box;
}
.yf-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  min-height: 40px;
  min-width: 40px;
  padding: 8px 16px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  line-height: 1.3;
  cursor: pointer;
  text-decoration: none;
  transition: background 0.16s ease, border-color 0.16s ease, opacity 0.16s ease;
}
.yf-btn:hover:not(:disabled) {
  background: var(--surface-alt);
}
.yf-btn:disabled {
  background: var(--surface-alt);
  color: var(--fg-muted);
  border-color: var(--border);
  cursor: not-allowed;
}
.yf-btn--primary:disabled[aria-busy="true"] {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}
.yf-btn--sm {
  min-height: 36px;
  min-width: 36px;
  padding: 6px 12px;
  font-size: 0.875rem;
}
.yf-btn--md {
  min-height: 40px;
  padding: 8px 16px;
}
.yf-btn--lg {
  min-height: 46px;
  padding: 12px 22px;
  font-size: 1rem;
}
.yf-btn--primary {
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}
.yf-btn--primary:hover:not(:disabled) {
  background: var(--accent-btn-bg);
  filter: brightness(0.95);
}
.yf-btn--secondary {
  background: var(--surface);
  color: var(--fg);
  border-color: var(--border-strong);
}
.yf-btn--ghost {
  background: transparent;
  color: var(--fg);
  border-color: transparent;
}
.yf-btn--ghost:hover:not(:disabled) {
  background: var(--surface-alt);
}
.yf-btn--danger {
  background: var(--fail-bg);
  color: var(--fail-fg);
  border-color: var(--fail-fg);
}
.yf-btn--danger:hover:not(:disabled) {
  filter: brightness(0.96);
}
.yf-spinner {
  width: 14px;
  height: 14px;
  border: 2px solid currentColor;
  border-right-color: transparent;
  border-radius: 50%;
  display: inline-block;
  animation: yf-spin 0.7s linear infinite;
}
@keyframes yf-spin {
  to { transform: rotate(360deg); }
}

.yf-card {
  display: flex;
  flex-direction: column;
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 20px;
  min-width: 0;
  box-shadow: var(--elevation-sm);
}
.yf-card__header {
  display: flex;
  flex-direction: column;
  gap: 6px;
  margin-bottom: 14px;
}
.yf-card__title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 1.25rem;
  line-height: 1.25;
  color: var(--fg);
}
.yf-card__desc {
  margin: 0;
  font-size: 0.9375rem;
  color: var(--fg-sec);
}
.yf-card__content {
  flex: 1 1 auto;
  border-radius: calc(var(--radius-lg) - 6px);
  color: var(--fg-sec);
}
.yf-card__content:has(+ .yf-card__footer) {
  margin-bottom: 16px;
}
.yf-card__footer {
  margin-top: auto;
  padding-top: 14px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.yf-field {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}
.yf-field__label {
  font-size: 0.9375rem;
  font-weight: 600;
  color: var(--fg);
}
.yf-input {
  width: 100%;
  min-height: 40px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 1rem;
  line-height: 1.4;
}
.yf-input[aria-invalid="true"] {
  border-color: var(--fail-fg);
}
.yf-field__hint {
  margin: 0;
  font-size: 0.875rem;
  color: var(--fg-muted);
}
.yf-field__error {
  margin: 0;
  font-size: 0.875rem;
  font-weight: 600;
  color: var(--fail-fg);
}

.yf-switch-row {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}
.yf-switch {
  position: relative;
  display: inline-flex;
  align-items: center;
  min-width: 52px;
  min-height: 36px;
  margin-left: -6px;
  padding: 6px;
  border: none;
  background: transparent;
  cursor: pointer;
}
.yf-switch__track {
  position: relative;
  display: inline-flex;
  align-items: center;
  width: 44px;
  height: 24px;
  border-radius: var(--radius-pill);
  background: var(--surface-alt);
  border: 1px solid var(--border-strong);
  transition: background 0.16s ease, border-color 0.16s ease;
}
.yf-switch[aria-checked="true"] .yf-switch__track {
  background: var(--accent-btn-bg);
  border-color: var(--accent-btn-bg);
}
.yf-switch__thumb {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--fg);
  transform: translateX(2px);
  transition: transform 0.16s ease, background 0.16s ease;
}
.yf-switch[aria-checked="true"] .yf-switch__thumb {
  background: var(--accent-btn-fg);
  transform: translateX(22px);
}
.yf-switch__label {
  font-size: 0.9375rem;
  color: var(--fg);
}

.yf-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: var(--radius-pill);
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  font-size: 0.8125rem;
  font-weight: 600;
  line-height: 1.4;
  white-space: nowrap;
  word-break: keep-all;
}
.yf-badge--neutral {
  background: var(--surface-alt);
  color: var(--fg-sec);
  border: 1px solid var(--border);
}
.yf-badge--accent {
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border: 1px solid var(--accent-border);
}
.yf-badge--success {
  background: var(--pass-bg);
  color: var(--pass-fg);
}
.yf-badge--warning {
  background: var(--warn-bg);
  color: var(--warn-fg);
}
.yf-badge--danger {
  background: var(--fail-bg);
  color: var(--fail-fg);
}

.yf-tabs__list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 8px;
  margin-bottom: 16px;
}
.yf-tabs__tab {
  min-height: 40px;
  min-width: 44px;
  padding: 8px 14px;
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  background: transparent;
  color: var(--fg-sec);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}
.yf-tabs__tab:hover {
  background: var(--surface-alt);
  color: var(--fg);
}
.yf-tabs__tab[aria-selected="true"] {
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent-border);
  box-shadow: inset 0 -2px 0 var(--accent);
}
:root[data-theme="dark"] .yf-tabs__tab[aria-selected="true"] {
  border-color: var(--accent);
  box-shadow: inset 0 -2px 0 var(--accent);
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .yf-tabs__tab[aria-selected="true"] {
    border-color: var(--accent);
    box-shadow: inset 0 -2px 0 var(--accent);
  }
}
.yf-sort-ind {
  display: inline-block;
  margin-left: 6px;
  font-size: 0.75rem;
  color: var(--fg-muted);
}
.yf-sort-ind--active {
  color: var(--accent);
}
.yf-tabs__panel {
  padding: 14px;
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  color: var(--fg-sec);
}
.yf-tabs__panel[hidden] {
  display: none;
}

.yf-dialog-backdrop {
  position: fixed;
  inset: 0;
  z-index: 60;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: rgba(16, 15, 14, 0.58);
  backdrop-filter: blur(2px);
}
.yf-dialog-backdrop[hidden] {
  display: none;
}
.yf-dialog {
  width: 100%;
  max-width: min(92vw, 520px);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  box-shadow: var(--elevation-lg);
  overflow: hidden;
}
.yf-dialog__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 20px;
  border-bottom: 1px solid var(--border);
}
.yf-dialog__title {
  margin: 0;
  font-family: var(--font-display);
  font-size: 1.125rem;
  color: var(--fg);
}
.yf-dialog__body {
  padding: 18px 20px;
  color: var(--fg-sec);
}
.yf-dialog__footer {
  padding: 14px 20px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: 10px;
}

.yf-table-wrap {
  width: 100%;
  max-width: 100%;
  overflow-x: auto;
  -webkit-overflow-scrolling: touch;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}
.yf-table-wrap table {
  width: 100%;
  min-width: 560px;
  border-collapse: collapse;
  font-size: 0.9375rem;
}
.yf-table-wrap caption {
  caption-side: top;
  text-align: left;
  padding: 12px 14px;
  font-weight: 600;
  color: var(--fg);
  border-bottom: 1px solid var(--border);
}
.yf-table-wrap th,
.yf-table-wrap td {
  padding: 11px 14px;
  text-align: left;
  border-bottom: 1px solid var(--border);
  color: var(--fg);
  word-break: keep-all;
}
.yf-table-wrap th {
  background: var(--surface-alt);
  font-weight: 600;
}
.yf-table-wrap .yf-num {
  text-align: right;
  font-family: var(--font-mono);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.yf-table-wrap tbody tr:last-child td {
  border-bottom: none;
}

:focus-visible {
  outline: 2px solid var(--focus-ring);
  outline-offset: 2px;
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""
    )


def _react_component_sources() -> dict[str, str]:
    """返回 8 个零外部依赖、符合 WAI-ARIA APG 契约的 React 18+ TypeScript 组件源码与 barrel index.ts。"""
    button_tsx = """import * as React from "react";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  {
    variant = "primary",
    size = "md",
    loading = false,
    disabled = false,
    type = "button",
    className = "",
    children,
    ...rest
  },
  ref
) {
  const classes = ["yf-btn", `yf-btn--${variant}`, `yf-btn--${size}`, className]
    .filter(Boolean)
    .join(" ");
  return (
    <button
      ref={ref}
      type={type}
      className={classes}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <span className="yf-spinner" aria-hidden="true" /> : null}
      <span>{children}</span>
    </button>
  );
});
"""

    card_tsx = """import * as React from "react";

export interface CardProps extends React.HTMLAttributes<HTMLElement> {}

export function Card({ className = "", children, ...rest }: CardProps) {
  return (
    <section className={["yf-card", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </section>
  );
}

export function CardHeader({ className = "", children, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={["yf-card__header", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </div>
  );
}

export function CardTitle({ className = "", children, ...rest }: React.HTMLAttributes<HTMLHeadingElement>) {
  return (
    <h3 className={["yf-card__title", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </h3>
  );
}

export function CardDescription({ className = "", children, ...rest }: React.HTMLAttributes<HTMLParagraphElement>) {
  return (
    <p className={["yf-card__desc", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </p>
  );
}

export function CardContent({ className = "", children, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={["yf-card__content", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </div>
  );
}

export function CardFooter({ className = "", children, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return (
    <div className={["yf-card__footer", className].filter(Boolean).join(" ")} {...rest}>
      {children}
    </div>
  );
}
"""

    input_tsx = """import * as React from "react";

export interface InputProps extends Omit<React.InputHTMLAttributes<HTMLInputElement>, "id"> {
  id?: string;
  label: string;
  hint?: string;
  error?: string;
}

export const Input = React.forwardRef<HTMLInputElement, InputProps>(function Input(
  { id, label, hint, error, className = "", ...rest },
  ref
) {
  const autoId = React.useId();
  const inputId = id ?? autoId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  return (
    <div className="yf-field">
      <label className="yf-field__label" htmlFor={inputId}>
        {label}
      </label>
      <input
        ref={ref}
        id={inputId}
        className={["yf-input", className].filter(Boolean).join(" ")}
        aria-invalid={error ? "true" : undefined}
        aria-describedby={describedBy}
        {...rest}
      />
      {hint ? (
        <p id={hintId} className="yf-field__hint">
          {hint}
        </p>
      ) : null}
      {error ? (
        <p id={errorId} className="yf-field__error" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
});
"""

    switch_tsx = """import * as React from "react";

export interface SwitchProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  label: string;
  disabled?: boolean;
  id?: string;
}

export function Switch({ checked, onChange, label, disabled = false, id }: SwitchProps) {
  const autoId = React.useId();
  const labelId = id ? `${id}-label` : `${autoId}-label`;

  const toggle = () => {
    if (!disabled) {
      onChange(!checked);
    }
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>) => {
    if (event.key === " " || event.key === "Enter") {
      event.preventDefault();
      toggle();
    }
  };

  return (
    <div className="yf-switch-row">
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={labelId}
        disabled={disabled}
        className="yf-switch"
        onClick={toggle}
        onKeyDown={handleKeyDown}
      >
        <span className="yf-switch__track" aria-hidden="true">
          <span className="yf-switch__thumb" />
        </span>
      </button>
      <span id={labelId} className="yf-switch__label">
        {label}
      </span>
    </div>
  );
}
"""

    badge_tsx = """import * as React from "react";

export type BadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: BadgeTone;
}

export function Badge({ tone = "neutral", className = "", children, ...rest }: BadgeProps) {
  const classes = ["yf-badge", `yf-badge--${tone}`, className].filter(Boolean).join(" ");
  return (
    <span className={classes} {...rest}>
      {children}
    </span>
  );
}
"""

    tabs_tsx = """import * as React from "react";

export interface TabItem {
  id: string;
  label: string;
  content: React.ReactNode;
}

export interface TabsProps {
  items: TabItem[];
  defaultActiveId?: string;
  label?: string;
}

export function Tabs({ items, defaultActiveId, label = "内容分页" }: TabsProps) {
  const baseId = React.useId();
  const [activeId, setActiveId] = React.useState<string>(defaultActiveId ?? items[0]?.id ?? "");
  const tabRefs = React.useRef<Array<HTMLButtonElement | null>>([]);

  const focusIndex = (index: number) => {
    const target = items[index];
    if (!target) return;
    setActiveId(target.id);
    tabRefs.current[index]?.focus();
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLButtonElement>, index: number) => {
    if (items.length === 0) return;
    if (event.key === "ArrowRight") {
      event.preventDefault();
      focusIndex((index + 1) % items.length);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      focusIndex((index - 1 + items.length) % items.length);
    } else if (event.key === "Home") {
      event.preventDefault();
      focusIndex(0);
    } else if (event.key === "End") {
      event.preventDefault();
      focusIndex(items.length - 1);
    }
  };

  return (
    <div className="yf-tabs">
      <div className="yf-tabs__list" role="tablist" aria-label={label}>
        {items.map((item, idx) => {
          const selected = item.id === activeId;
          const tabId = `${baseId}-tab-${item.id}`;
          const panelId = `${baseId}-panel-${item.id}`;
          return (
            <button
              key={item.id}
              ref={(node) => {
                tabRefs.current[idx] = node;
              }}
              id={tabId}
              type="button"
              role="tab"
              className="yf-tabs__tab"
              aria-selected={selected}
              aria-controls={panelId}
              tabIndex={selected ? 0 : -1}
              onClick={() => setActiveId(item.id)}
              onKeyDown={(ev) => handleKeyDown(ev, idx)}
            >
              {item.label}
            </button>
          );
        })}
      </div>
      {items.map((item) => {
        const selected = item.id === activeId;
        const tabId = `${baseId}-tab-${item.id}`;
        const panelId = `${baseId}-panel-${item.id}`;
        return (
          <div
            key={item.id}
            id={panelId}
            role="tabpanel"
            aria-labelledby={tabId}
            hidden={!selected}
            className="yf-tabs__panel"
            tabIndex={0}
          >
            {item.content}
          </div>
        );
      })}
    </div>
  );
}
"""

    dialog_tsx = """import * as React from "react";

export interface DialogProps {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  footer?: React.ReactNode;
}

const FOCUSABLE_SELECTOR =
  'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function Dialog({ open, onClose, title, children, footer }: DialogProps) {
  const titleId = React.useId();
  const dialogRef = React.useRef<HTMLDivElement | null>(null);
  const triggerRef = React.useRef<HTMLElement | null>(null);

  React.useEffect(() => {
    if (!open) return;
    triggerRef.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const container = dialogRef.current;
    const focusables = container ? Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)) : [];
    (focusables[0] ?? container)?.focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key === "Tab" && container) {
        const nodes = Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR));
        if (nodes.length === 0) return;
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      triggerRef.current?.focus();
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="yf-dialog-backdrop"
      onClick={(ev) => {
        if (ev.target === ev.currentTarget) onClose();
      }}
    >
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        tabIndex={-1}
        className="yf-dialog"
      >
        <div className="yf-dialog__head">
          <h2 id={titleId} className="yf-dialog__title">
            {title}
          </h2>
          <button type="button" className="yf-btn yf-btn--ghost yf-btn--sm" onClick={onClose} aria-label="关闭对话框">
            关闭
          </button>
        </div>
        <div className="yf-dialog__body">{children}</div>
        {footer ? <div className="yf-dialog__footer">{footer}</div> : null}
      </div>
    </div>
  );
}
"""

    datatable_tsx = """import * as React from "react";

export interface DataTableColumn<T> {
  key: keyof T & string;
  header: string;
  numeric?: boolean;
  render?: (value: T[keyof T], row: T) => React.ReactNode;
}

export interface DataTableProps<T extends Record<string, unknown>> {
  caption?: string;
  columns: Array<DataTableColumn<T>>;
  rows: T[];
  rowKey?: (row: T, index: number) => string;
}

export function DataTable<T extends Record<string, unknown>>({
  caption,
  columns,
  rows,
  rowKey,
}: DataTableProps<T>) {
  return (
    <div className="yf-table-wrap" role="region" tabIndex={0} aria-label={caption || "数据表"}>
      <table>
        {caption ? <caption>{caption}</caption> : null}
        <thead>
          <tr>
            {columns.map((col) => (
              <th key={col.key} scope="col" className={col.numeric ? "yf-num" : undefined}>
                {col.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, idx) => (
            <tr key={rowKey ? rowKey(row, idx) : String(idx)}>
              {columns.map((col) => {
                const raw = row[col.key];
                return (
                  <td key={col.key} className={col.numeric ? "yf-num" : undefined}>
                    {col.render ? col.render(raw, row) : String(raw ?? "")}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
"""

    index_ts = """export { Button } from "./Button";
export type { ButtonProps, ButtonSize, ButtonVariant } from "./Button";

export { Card, CardHeader, CardTitle, CardDescription, CardContent, CardFooter } from "./Card";
export type { CardProps } from "./Card";

export { Input } from "./Input";
export type { InputProps } from "./Input";

export { Switch } from "./Switch";
export type { SwitchProps } from "./Switch";

export { Badge } from "./Badge";
export type { BadgeProps, BadgeTone } from "./Badge";

export { Tabs } from "./Tabs";
export type { TabItem, TabsProps } from "./Tabs";

export { Dialog } from "./Dialog";
export type { DialogProps } from "./Dialog";

export { DataTable } from "./DataTable";
export type { DataTableColumn, DataTableProps } from "./DataTable";
"""

    return {
        "Button.tsx": button_tsx,
        "Card.tsx": card_tsx,
        "Input.tsx": input_tsx,
        "Switch.tsx": switch_tsx,
        "Badge.tsx": badge_tsx,
        "Tabs.tsx": tabs_tsx,
        "Dialog.tsx": dialog_tsx,
        "DataTable.tsx": datatable_tsx,
        "index.ts": index_ts,
    }


def _render_react_kit_preview_html(bundle: dict[str, Any], brand_name: str) -> str:
    """生成零外链、浅/深双模式可切换、可交互演示全部 8 个 React 组件的离线预览页。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    preview_layout_css = """
:root { color-scheme: light dark; }
html { font-size: 16px; max-width: 100%; overflow-x: clip; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 16px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.preview-top {
  border-bottom: 1px solid var(--border);
  background: var(--surface);
}
.preview-top__inner {
  max-width: 1120px;
  margin: 0 auto;
  padding: 16px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.preview-main {
  max-width: 1120px;
  margin: 0 auto;
  padding: 28px 20px 56px;
  display: grid;
  gap: 24px;
}
.preview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
}
.preview-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.preview-meta {
  font-size: 0.875rem;
  color: var(--fg-muted);
  margin: 4px 0 0;
}
"""
    preview_js = _THEME_TOGGLE_JS + """
(function () {
  var sw = document.getElementById('demoSwitch');
  var swState = document.getElementById('demoSwitchState');
  if (sw && swState) {
    function toggleSw() {
      var next = sw.getAttribute('aria-checked') !== 'true';
      sw.setAttribute('aria-checked', next ? 'true' : 'false');
      swState.textContent = next ? '已开启' : '已关闭';
    }
    sw.addEventListener('click', toggleSw);
    sw.addEventListener('keydown', function (ev) {
      if (ev.key === ' ' || ev.key === 'Enter') {
        ev.preventDefault();
        toggleSw();
      }
    });
  }

  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  function activateTab(idx, shouldFocus) {
    tabs.forEach(function (t, i) {
      var sel = i === idx;
      t.setAttribute('aria-selected', sel ? 'true' : 'false');
      t.tabIndex = sel ? 0 : -1;
      var pid = t.getAttribute('aria-controls');
      var panel = pid ? document.getElementById(pid) : null;
      if (panel) panel.hidden = !sel;
    });
    if (shouldFocus && tabs[idx]) tabs[idx].focus();
  }
  tabs.forEach(function (tab, idx) {
    tab.addEventListener('click', function () { activateTab(idx, false); });
    tab.addEventListener('keydown', function (ev) {
      if (ev.key === 'ArrowRight') { ev.preventDefault(); activateTab((idx + 1) % tabs.length, true); }
      else if (ev.key === 'ArrowLeft') { ev.preventDefault(); activateTab((idx - 1 + tabs.length) % tabs.length, true); }
      else if (ev.key === 'Home') { ev.preventDefault(); activateTab(0, true); }
      else if (ev.key === 'End') { ev.preventDefault(); activateTab(tabs.length - 1, true); }
    });
  });

  var openBtn = document.getElementById('openDemoDialog');
  var backdrop = document.getElementById('demoDialogBackdrop');
  var dialog = document.getElementById('demoDialog');
  var closeBtns = Array.prototype.slice.call(document.querySelectorAll('[data-close-dialog]'));
  var lastTrigger = null;
  function closeDialog() {
    if (!backdrop) return;
    backdrop.hidden = true;
    if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
  }
  if (openBtn && backdrop && dialog) {
    openBtn.addEventListener('click', function () {
      lastTrigger = document.activeElement;
      backdrop.hidden = false;
      var firstBtn = dialog.querySelector('button');
      if (firstBtn) firstBtn.focus();
    });
    closeBtns.forEach(function (b) { b.addEventListener('click', closeDialog); });
    backdrop.addEventListener('click', function (ev) {
      if (ev.target === backdrop) closeDialog();
    });
    document.addEventListener('keydown', function (ev) {
      if (!backdrop.hidden && ev.key === 'Escape') {
        ev.preventDefault();
        closeDialog();
      }
    });
  }
})();
"""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc_brand} — React 无障碍组件套件预览</title>
  <link rel="stylesheet" href="./tokens.css">
  <link rel="stylesheet" href="./components/components.css">
  <style>{preview_layout_css}</style>
</head>
<body>
  <header class="preview-top">
    <div class="preview-top__inner">
      <div>
        <h1 style="margin:0;font-family:var(--font-display);font-size:1.5rem;">{esc_brand}</h1>
        <p class="preview-meta">色板来源：{esc_source} · 8 个 WAI-ARIA APG 无障碍组件离线预览</p>
      </div>
      <div class="preview-row">
        <button id="yfThemeToggle" type="button" class="yf-btn yf-btn--secondary" aria-pressed="false">切换深色</button>
        <button id="openDemoDialog" type="button" class="yf-btn yf-btn--primary">打开 Dialog 弹窗</button>
      </div>
    </div>
  </header>

  <main class="preview-main">
    <div class="preview-grid">
      <section class="yf-card" aria-labelledby="card-btn-title">
        <div class="yf-card__header">
          <h2 id="card-btn-title" class="yf-card__title">Button 与 Badge 组件</h2>
          <p class="yf-card__desc">四种语义按钮变体与五档等宽数字状态徽章。</p>
        </div>
        <div class="yf-card__content">
          <div class="preview-row" style="margin-bottom:12px;">
            <button type="button" class="yf-btn yf-btn--primary yf-btn--md">主要操作</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--md">次级按钮</button>
            <button type="button" class="yf-btn yf-btn--ghost yf-btn--md">幽灵按钮</button>
            <button type="button" class="yf-btn yf-btn--danger yf-btn--md">危险操作</button>
          </div>
          <div class="preview-row" style="margin-bottom:14px;">
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--sm">紧凑 sm</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--md">标准 md</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--lg">大号 lg</button>
          </div>
          <div class="preview-row">
            <span class="yf-badge yf-badge--neutral">常规 128</span>
            <span class="yf-badge yf-badge--accent">精选 96.4%</span>
            <span class="yf-badge yf-badge--success">通过 100%</span>
            <span class="yf-badge yf-badge--warning">待审 3</span>
            <span class="yf-badge yf-badge--danger">告警 0</span>
          </div>
        </div>
        <div class="yf-card__footer">
          <span class="yf-badge yf-badge--neutral">WCAG 2.2 AA</span>
          <span class="yf-badge yf-badge--accent">触控热区 ≥ 36px</span>
        </div>
      </section>

      <section class="yf-card" aria-labelledby="card-form-title">
        <div class="yf-card__header">
          <h2 id="card-form-title" class="yf-card__title">Input 与 Switch 组件</h2>
          <p class="yf-card__desc">完整 label/aria-describedby 关联与原生键盘开关。</p>
        </div>
        <div class="yf-card__content" style="display:grid;gap:14px;">
          <div class="yf-field">
            <label class="yf-field__label" for="demo-project">项目名称</label>
            <input id="demo-project" class="yf-input" type="text" value="青瓷文档设计系统" aria-describedby="demo-project-hint">
            <p id="demo-project-hint" class="yf-field__hint">将同步写入 tokens.dtcg.json 顶层描述。</p>
          </div>
          <div class="yf-field">
            <label class="yf-field__label" for="demo-code">发布版本号</label>
            <input id="demo-code" class="yf-input" type="text" value="v5.5" aria-invalid="true" aria-describedby="demo-code-error">
            <p id="demo-code-error" class="yf-field__error" role="alert">请使用三段语义化版本号（如 v5.5.0）。</p>
          </div>
          <div class="yf-switch-row">
            <button id="demoSwitch" type="button" role="switch" aria-checked="true" aria-labelledby="demoSwitchLabel" class="yf-switch">
              <span class="yf-switch__track" aria-hidden="true"><span class="yf-switch__thumb"></span></span>
            </button>
            <span id="demoSwitchLabel" class="yf-switch__label">启用深浅模式自动跟随（<strong id="demoSwitchState">已开启</strong>）</span>
          </div>
        </div>
      </section>
    </div>

    <section class="yf-card" aria-labelledby="card-tabs-title">
      <div class="yf-card__header">
        <h2 id="card-tabs-title" class="yf-card__title">Tabs 漫游键盘焦点导航</h2>
        <p class="yf-card__desc">支持 ArrowLeft / ArrowRight / Home / End 键盘切换与 tabpanel 联动。</p>
      </div>
      <div class="yf-card__content">
        <div class="yf-tabs">
          <div class="yf-tabs__list" role="tablist" aria-label="组件规范分页">
            <button id="tab-overview" type="button" role="tab" class="yf-tabs__tab" aria-selected="true" aria-controls="panel-overview" tabindex="0">色彩令牌</button>
            <button id="tab-a11y" type="button" role="tab" class="yf-tabs__tab" aria-selected="false" aria-controls="panel-a11y" tabindex="-1">无障碍契约</button>
            <button id="tab-usage" type="button" role="tab" class="yf-tabs__tab" aria-selected="false" aria-controls="panel-usage" tabindex="-1">集成方式</button>
          </div>
          <div id="panel-overview" role="tabpanel" aria-labelledby="tab-overview" class="yf-tabs__panel">
            所有色彩均由 OKLCH 感知均匀引擎生成，浅色与深色模式均通过 WCAG 2.1 AA/AAA 对比度门禁校验。
          </div>
          <div id="panel-a11y" role="tabpanel" aria-labelledby="tab-a11y" class="yf-tabs__panel" hidden>
            Tabs、Switch 与 Dialog 严格遵循 WAI-ARIA APG 键盘交互模型，提供清晰 :focus-visible 焦点环。
          </div>
          <div id="panel-usage" role="tabpanel" aria-labelledby="tab-usage" class="yf-tabs__panel" hidden>
            引入 tokens.css 与 components/components.css 后，直接从 components/index.ts 按需导入 8 个 React 组件即可。
          </div>
        </div>
      </div>
    </section>

    <section class="yf-card" aria-labelledby="card-table-title">
      <div class="yf-card__header">
        <h2 id="card-table-title" class="yf-card__title">DataTable 响应式防塌缩数据表</h2>
        <p class="yf-card__desc">320px 窄屏自动横向滚动不撑破视口，数值列启用 tabular-nums 右对齐。</p>
      </div>
      <div class="yf-card__content">
        <div class="yf-table-wrap" role="region" tabindex="0" aria-label="组件无障碍自检汇总">
          <table>
            <caption>组件无障碍与对比度自检汇总</caption>
            <thead>
              <tr>
                <th scope="col">组件名称</th>
                <th scope="col">ARIA 角色</th>
                <th scope="col" class="yf-num">最小热区 (px)</th>
                <th scope="col" class="yf-num">实测对比度</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>Button</td>
                <td>native button</td>
                <td class="yf-num">40 × 40</td>
                <td class="yf-num">7.2 : 1</td>
              </tr>
              <tr>
                <td>Switch</td>
                <td>role=&quot;switch&quot;</td>
                <td class="yf-num">52 × 36</td>
                <td class="yf-num">6.8 : 1</td>
              </tr>
              <tr>
                <td>Tabs</td>
                <td>tablist / tab / tabpanel</td>
                <td class="yf-num">44 × 40</td>
                <td class="yf-num">8.1 : 1</td>
              </tr>
              <tr>
                <td>Dialog</td>
                <td>role=&quot;dialog&quot;</td>
                <td class="yf-num">40 × 36</td>
                <td class="yf-num">12.4 : 1</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

  <div id="demoDialogBackdrop" class="yf-dialog-backdrop" hidden>
    <div id="demoDialog" role="dialog" aria-modal="true" aria-labelledby="demoDialogTitle" tabindex="-1" class="yf-dialog">
      <div class="yf-dialog__head">
        <h2 id="demoDialogTitle" class="yf-dialog__title">发布前无障碍确认</h2>
        <button type="button" class="yf-btn yf-btn--ghost yf-btn--sm" data-close-dialog="1" aria-label="关闭对话框">关闭</button>
      </div>
      <div class="yf-dialog__body">
        <p style="margin:0;">按 Escape 键或点击关闭按钮后，焦点将自动归还给触发按钮，确保键盘用户不迷失上下文。</p>
      </div>
      <div class="yf-dialog__footer">
        <button type="button" class="yf-btn yf-btn--secondary yf-btn--sm" data-close-dialog="1">取消</button>
        <button type="button" class="yf-btn yf-btn--primary yf-btn--sm" data-close-dialog="1">确认导出</button>
      </div>
    </div>
  </div>

  <script>{preview_js}</script>
</body>
</html>
"""


def export_react_kit(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    brand_name: str = "YF Design System",
) -> dict[str, Any]:
    """导出生产级 React + TypeScript 无障碍组件套件（8 个组件 + OKLCH 令牌 + 离线 preview.html）。"""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    ref_img = Path(reference_image) if reference_image is not None else None

    tokens_res = export_design_tokens(
        target_dir,
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        brand_name=brand_name,
    )
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
    )

    tw_v4_path = target_dir / "tailwind-v4.css"
    tw_v4_path.write_text(_build_tailwind_v4_css(bundle), encoding="utf-8")

    comp_dir = target_dir / "components"
    comp_dir.mkdir(parents=True, exist_ok=True)
    comp_css_path = comp_dir / "components.css"
    comp_css_path.write_text(_build_react_components_css(), encoding="utf-8")

    comp_files: dict[str, str] = {}
    for fname, src_code in _react_component_sources().items():
        fpath = comp_dir / fname
        fpath.write_text(src_code, encoding="utf-8")
        comp_files[fname] = str(fpath)

    preview_path = target_dir / "preview.html"
    preview_path.write_text(_render_react_kit_preview_html(bundle, brand_name), encoding="utf-8")

    return {
        "ok": True,
        "palette": bundle["source"],
        "brand": brand_name,
        "out_dir": str(target_dir),
        "files": {
            "dtcg_json": tokens_res["files"]["dtcg_json"],
            "tokens_css": tokens_res["files"]["tokens_css"],
            "tailwind_css": str(tw_v4_path),
            "components_css": str(comp_css_path),
            "index_ts": comp_files["index.ts"],
            "preview_html": str(preview_path),
        },
        "components": comp_files,
        "wcag_checks": bundle["wcag_checks"],
    }


def _vue_component_sources() -> dict[str, str]:
    """返回 8 个零外部依赖、符合 WAI-ARIA APG 契约的 Vue 3 <script setup lang="ts"> SFC 组件源码与 index.ts。"""
    yf_button_vue = """<script setup lang="ts">
import { computed } from "vue";

export type YfButtonVariant = "primary" | "secondary" | "ghost" | "danger";
export type YfButtonSize = "sm" | "md" | "lg";

const props = withDefaults(
  defineProps<{
    variant?: YfButtonVariant;
    size?: YfButtonSize;
    type?: "button" | "submit" | "reset";
    disabled?: boolean;
    loading?: boolean;
  }>(),
  {
    variant: "primary",
    size: "md",
    type: "button",
    disabled: false,
    loading: false,
  }
);

const classes = computed(() => [
  "yf-btn",
  `yf-btn--${props.variant}`,
  `yf-btn--${props.size}`,
]);
</script>

<template>
  <button
    :type="props.type"
    :class="classes"
    :disabled="props.disabled || props.loading"
    :aria-busy="props.loading ? 'true' : undefined"
  >
    <span v-if="props.loading" class="yf-spinner" aria-hidden="true" />
    <span><slot /></span>
  </button>
</template>
"""

    yf_card_vue = """<script setup lang="ts">
const props = defineProps<{
  title?: string;
  description?: string;
  ariaLabelledby?: string;
}>();
</script>

<template>
  <section class="yf-card" :aria-labelledby="props.ariaLabelledby">
    <header v-if="props.title || props.description || $slots.header" class="yf-card__header">
      <slot name="header">
        <h3 v-if="props.title" :id="props.ariaLabelledby" class="yf-card__title">{{ props.title }}</h3>
        <p v-if="props.description" class="yf-card__desc">{{ props.description }}</p>
      </slot>
    </header>
    <div class="yf-card__content">
      <slot />
    </div>
    <footer v-if="$slots.footer" class="yf-card__footer">
      <slot name="footer" />
    </footer>
  </section>
</template>
"""

    yf_input_vue = """<script setup lang="ts">
import { computed, useId } from "vue";

const modelValue = defineModel<string>({ default: "" });

const props = withDefaults(
  defineProps<{
    id?: string;
    label: string;
    type?: string;
    placeholder?: string;
    hint?: string;
    error?: string;
    disabled?: boolean;
    required?: boolean;
  }>(),
  {
    type: "text",
    disabled: false,
    required: false,
  }
);

const autoId = useId();
const inputId = computed(() => props.id || `yf-input-${autoId}`);
const hintId = computed(() => `${inputId.value}-hint`);
const errorId = computed(() => `${inputId.value}-error`);
const describedBy = computed(() => {
  const ids: string[] = [];
  if (props.hint) ids.push(hintId.value);
  if (props.error) ids.push(errorId.value);
  return ids.length ? ids.join(" ") : undefined;
});
</script>

<template>
  <div class="yf-field">
    <label class="yf-field__label" :for="inputId">{{ props.label }}</label>
    <input
      :id="inputId"
      v-model="modelValue"
      class="yf-input"
      :type="props.type"
      :placeholder="props.placeholder"
      :disabled="props.disabled"
      :required="props.required"
      :aria-invalid="Boolean(props.error) ? 'true' : undefined"
      :aria-describedby="describedBy"
    />
    <p v-if="props.hint" :id="hintId" class="yf-field__hint">{{ props.hint }}</p>
    <p v-if="props.error" :id="errorId" class="yf-field__error" role="alert">{{ props.error }}</p>
  </div>
</template>
"""

    yf_switch_vue = """<script setup lang="ts">
import { computed, useId } from "vue";

const modelValue = defineModel<boolean>({ default: false });

const props = withDefaults(
  defineProps<{
    label: string;
    disabled?: boolean;
    id?: string;
  }>(),
  {
    disabled: false,
  }
);

const autoId = useId();
const labelId = computed(() => `${props.id || autoId}-label`);

function toggle(): void {
  if (props.disabled) return;
  modelValue.value = !modelValue.value;
}
</script>

<template>
  <div class="yf-switch-row">
    <button
      :id="props.id"
      type="button"
      role="switch"
      class="yf-switch"
      :disabled="props.disabled"
      :aria-checked="modelValue ? 'true' : 'false'"
      :aria-labelledby="labelId"
      @click="toggle"
      @keydown.space.prevent="toggle"
      @keydown.enter.prevent="toggle"
    >
      <span class="yf-switch__track" aria-hidden="true">
        <span class="yf-switch__thumb" />
      </span>
    </button>
    <span :id="labelId" class="yf-switch__label">{{ props.label }}</span>
  </div>
</template>
"""

    yf_badge_vue = """<script setup lang="ts">
import { computed } from "vue";

export type YfBadgeTone = "neutral" | "accent" | "success" | "warning" | "danger";

const props = withDefaults(
  defineProps<{
    tone?: YfBadgeTone;
  }>(),
  {
    tone: "neutral",
  }
);

const classes = computed(() => ["yf-badge", `yf-badge--${props.tone}`]);
</script>

<template>
  <span :class="classes">
    <slot />
  </span>
</template>
"""

    yf_tabs_vue = """<script setup lang="ts">
import { computed, nextTick, ref, useId } from "vue";

export interface YfTabItem {
  id: string;
  label: string;
  content?: string;
}

const modelValue = defineModel<string>();

const props = withDefaults(
  defineProps<{
    items: YfTabItem[];
    ariaLabel?: string;
  }>(),
  {
    ariaLabel: "选项卡导航",
  }
);

const uid = useId();
const tabRefs = ref<HTMLButtonElement[]>([]);

const activeId = computed(() => {
  if (modelValue.value && props.items.some((item) => item.id === modelValue.value)) {
    return modelValue.value;
  }
  return props.items[0]?.id ?? "";
});

async function selectIndex(index: number, shouldFocus: boolean): Promise<void> {
  if (!props.items.length) return;
  const bounded = (index + props.items.length) % props.items.length;
  modelValue.value = props.items[bounded].id;
  if (shouldFocus) {
    await nextTick();
    tabRefs.value[bounded]?.focus();
  }
}

function onKeydown(event: KeyboardEvent, idx: number): void {
  if (event.key === "ArrowRight") {
    event.preventDefault();
    void selectIndex(idx + 1, true);
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    void selectIndex(idx - 1, true);
  } else if (event.key === "Home") {
    event.preventDefault();
    void selectIndex(0, true);
  } else if (event.key === "End") {
    event.preventDefault();
    void selectIndex(props.items.length - 1, true);
  }
}
</script>

<template>
  <div class="yf-tabs">
    <div class="yf-tabs__list" role="tablist" :aria-label="props.ariaLabel">
      <button
        v-for="(item, idx) in props.items"
        :key="item.id"
        :id="`yf-tab-${uid}-${item.id}`"
        ref="tabRefs"
        type="button"
        role="tab"
        class="yf-tabs__tab"
        :aria-selected="activeId === item.id ? 'true' : 'false'"
        :aria-controls="`yf-panel-${uid}-${item.id}`"
        :tabindex="activeId === item.id ? 0 : -1"
        @click="selectIndex(idx, false)"
        @keydown="onKeydown($event, idx)"
      >
        {{ item.label }}
      </button>
    </div>
    <div
      v-for="item in props.items"
      :key="item.id"
      :id="`yf-panel-${uid}-${item.id}`"
      role="tabpanel"
      class="yf-tabs__panel"
      :aria-labelledby="`yf-tab-${uid}-${item.id}`"
      :hidden="activeId !== item.id"
    >
      <slot :name="item.id" :item="item">
        {{ item.content }}
      </slot>
    </div>
  </div>
</template>
"""

    yf_dialog_vue = """<script setup lang="ts">
import { onBeforeUnmount, ref, useId, watch } from "vue";

const open = defineModel<boolean>("open", { default: false });

const props = withDefaults(
  defineProps<{
    title: string;
    closeLabel?: string;
  }>(),
  {
    closeLabel: "关闭对话框",
  }
);

const titleId = `yf-dialog-title-${useId()}`;
const dialogRef = ref<HTMLDialogElement | null>(null);
let lastActiveElement: HTMLElement | null = null;

function restoreFocus(): void {
  if (lastActiveElement && typeof lastActiveElement.focus === "function") {
    lastActiveElement.focus();
  }
  lastActiveElement = null;
}

function closeDialog(): void {
  open.value = false;
}

function onCancel(event: Event): void {
  event.preventDefault();
  closeDialog();
}

watch(
  open,
  (isOpen) => {
    const dlg = dialogRef.value;
    if (!dlg) return;
    if (isOpen) {
      lastActiveElement = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      if (!dlg.open && typeof dlg.showModal === "function") {
        dlg.showModal();
      }
    } else if (dlg.open) {
      dlg.close();
      restoreFocus();
    }
  },
  { immediate: true }
);

onBeforeUnmount(() => {
  const dlg = dialogRef.value;
  if (dlg?.open) dlg.close();
  restoreFocus();
});
</script>

<template>
  <dialog
    ref="dialogRef"
    class="yf-dialog"
    role="dialog"
    aria-modal="true"
    :aria-labelledby="titleId"
    @cancel="onCancel"
  >
    <div class="yf-dialog__head">
      <h2 :id="titleId" class="yf-dialog__title">{{ props.title }}</h2>
      <button
        type="button"
        class="yf-btn yf-btn--ghost yf-btn--sm"
        :aria-label="props.closeLabel"
        @click="closeDialog"
      >
        关闭
      </button>
    </div>
    <div class="yf-dialog__body">
      <slot />
    </div>
    <div v-if="$slots.footer" class="yf-dialog__footer">
      <slot name="footer" />
    </div>
  </dialog>
</template>
"""

    yf_datatable_vue = """<script setup lang="ts">
import { computed, ref } from "vue";

export interface YfTableColumn {
  key: string;
  label: string;
  numeric?: boolean;
  sortable?: boolean;
}

const props = withDefaults(
  defineProps<{
    columns: YfTableColumn[];
    rows: Record<string, unknown>[];
    caption?: string;
    emptyText?: string;
  }>(),
  {
    emptyText: "暂无可展示的数据记录。",
  }
);

const sortKey = ref<string | null>(null);
const sortAsc = ref<boolean>(true);

function toggleSort(col: YfTableColumn): void {
  if (!col.sortable) return;
  if (sortKey.value === col.key) {
    sortAsc.value = !sortAsc.value;
  } else {
    sortKey.value = col.key;
    sortAsc.value = true;
  }
}

const sortedRows = computed(() => {
  if (!sortKey.value) return props.rows;
  const key = sortKey.value;
  const factor = sortAsc.value ? 1 : -1;
  return [...props.rows].sort((a, b) => {
    const av = a[key];
    const bv = b[key];
    if (typeof av === "number" && typeof bv === "number") {
      return (av - bv) * factor;
    }
    return String(av ?? "").localeCompare(String(bv ?? ""), "zh-CN", { numeric: true }) * factor;
  });
});
</script>

<template>
  <div class="yf-table-wrap" role="region" tabindex="0" :aria-label="props.caption || '数据表'">
    <table>
      <caption v-if="props.caption">{{ props.caption }}</caption>
      <thead>
        <tr>
          <th
            v-for="col in props.columns"
            :key="col.key"
            scope="col"
            :class="col.numeric ? 'yf-num' : undefined"
            :aria-sort="
              col.sortable
                ? sortKey === col.key
                  ? sortAsc
                    ? 'ascending'
                    : 'descending'
                  : 'none'
                : undefined
            "
          >
            <button
              v-if="col.sortable"
              type="button"
              class="yf-btn yf-btn--ghost yf-btn--sm"
              @click="toggleSort(col)"
            >
              {{ col.label }}
            </button>
            <span v-else>{{ col.label }}</span>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="!sortedRows.length">
          <td :colspan="Math.max(1, props.columns.length)">{{ props.emptyText }}</td>
        </tr>
        <tr v-for="(row, rIdx) in sortedRows" :key="rIdx">
          <td
            v-for="col in props.columns"
            :key="col.key"
            :class="col.numeric ? 'yf-num' : undefined"
          >
            {{ row[col.key] }}
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
"""

    index_ts = """export { default as YfButton } from "./YfButton.vue";
export { default as YfCard } from "./YfCard.vue";
export { default as YfInput } from "./YfInput.vue";
export { default as YfSwitch } from "./YfSwitch.vue";
export { default as YfBadge } from "./YfBadge.vue";
export { default as YfTabs } from "./YfTabs.vue";
export { default as YfDialog } from "./YfDialog.vue";
export { default as YfDataTable } from "./YfDataTable.vue";
"""

    return {
        "YfButton.vue": yf_button_vue,
        "YfCard.vue": yf_card_vue,
        "YfInput.vue": yf_input_vue,
        "YfSwitch.vue": yf_switch_vue,
        "YfBadge.vue": yf_badge_vue,
        "YfTabs.vue": yf_tabs_vue,
        "YfDialog.vue": yf_dialog_vue,
        "YfDataTable.vue": yf_datatable_vue,
        "index.ts": index_ts,
    }


def _render_vue_kit_preview_html(bundle: dict[str, Any], brand_name: str) -> str:
    """生成零外链、浅/深双模式可切换、可交互演示全部 8 个 Vue 3 组件的离线预览页。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    lv = bundle["light_vars"]
    btn_wcag = palette.check_wcag_contrast(lv["--accent-btn-fg"], lv["--accent-btn-bg"])["ratio"]
    fg_wcag = palette.check_wcag_contrast(lv["--fg"], lv["--bg"])["ratio"]
    surf_wcag = palette.check_wcag_contrast(lv["--fg"], lv["--surface"])["ratio"]
    sec_wcag = palette.check_wcag_contrast(lv["--fg-sec"], lv["--bg"])["ratio"]

    preview_layout_css = """
:root { color-scheme: light dark; }
html { font-size: 16px; max-width: 100%; overflow-x: clip; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 16px;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.preview-top {
  border-bottom: 1px solid var(--border);
  background: var(--surface);
}
.preview-top__inner {
  max-width: 1120px;
  margin: 0 auto;
  padding: 16px 20px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.preview-main {
  max-width: 1120px;
  margin: 0 auto;
  padding: 28px 20px 56px;
  display: grid;
  gap: 24px;
}
.preview-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 280px), 1fr));
  gap: 20px;
}
.preview-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.preview-meta {
  font-size: 0.875rem;
  color: var(--fg-muted);
  margin: 4px 0 0;
}
dialog.yf-dialog {
  padding: 0;
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-lg);
  background: var(--surface);
  color: var(--fg);
  box-shadow: var(--elevation-lg);
  width: min(92vw, 560px);
}
dialog.yf-dialog::backdrop {
  background: rgba(16, 15, 14, 0.62);
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""
    preview_js = _THEME_TOGGLE_JS + """
(function () {
  var sw = document.getElementById('vueDemoSwitch');
  var swState = document.getElementById('vueDemoSwitchState');
  if (sw && swState) {
    function toggleSw() {
      var next = sw.getAttribute('aria-checked') !== 'true';
      sw.setAttribute('aria-checked', next ? 'true' : 'false');
      swState.textContent = next ? '已开启' : '已关闭';
    }
    sw.addEventListener('click', toggleSw);
    sw.addEventListener('keydown', function (ev) {
      if (ev.key === ' ' || ev.key === 'Enter') {
        ev.preventDefault();
        toggleSw();
      }
    });
  }

  var tabs = Array.prototype.slice.call(document.querySelectorAll('[role="tab"]'));
  function activateTab(idx, shouldFocus) {
    tabs.forEach(function (t, i) {
      var sel = i === idx;
      t.setAttribute('aria-selected', sel ? 'true' : 'false');
      t.tabIndex = sel ? 0 : -1;
      var pid = t.getAttribute('aria-controls');
      var panel = pid ? document.getElementById(pid) : null;
      if (panel) panel.hidden = !sel;
    });
    if (shouldFocus && tabs[idx]) tabs[idx].focus();
  }
  tabs.forEach(function (tab, idx) {
    tab.addEventListener('click', function () { activateTab(idx, false); });
    tab.addEventListener('keydown', function (ev) {
      if (ev.key === 'ArrowRight') { ev.preventDefault(); activateTab((idx + 1) % tabs.length, true); }
      else if (ev.key === 'ArrowLeft') { ev.preventDefault(); activateTab((idx - 1 + tabs.length) % tabs.length, true); }
      else if (ev.key === 'Home') { ev.preventDefault(); activateTab(0, true); }
      else if (ev.key === 'End') { ev.preventDefault(); activateTab(tabs.length - 1, true); }
    });
  });

  var openBtn = document.getElementById('openVueDialog');
  var dlg = document.getElementById('vueDemoDialog');
  var closeBtns = Array.prototype.slice.call(document.querySelectorAll('[data-close-vue-dialog]'));
  var lastTrigger = null;
  function closeDlg() {
    if (dlg && dlg.open) dlg.close();
    if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
  }
  if (openBtn && dlg && typeof dlg.showModal === 'function') {
    openBtn.addEventListener('click', function () {
      lastTrigger = document.activeElement;
      dlg.showModal();
    });
    closeBtns.forEach(function (b) { b.addEventListener('click', closeDlg); });
    dlg.addEventListener('cancel', function () {
      setTimeout(function () {
        if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
      }, 0);
    });
  }
})();
"""
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc_brand} — Vue 3 无障碍组件套件预览</title>
  <link rel="stylesheet" href="./tokens.css">
  <link rel="stylesheet" href="./components/components.css">
  <style>{preview_layout_css}</style>
</head>
<body>
  <header class="preview-top">
    <div class="preview-top__inner">
      <div>
        <h1 style="margin:0;font-family:var(--font-display);font-size:1.5rem;">{esc_brand}</h1>
        <p class="preview-meta">色板来源：{esc_source} · 8 个 Vue 3 Composition API 无障碍 SFC 组件离线预览</p>
      </div>
      <div class="preview-row">
        <button id="yfThemeToggle" type="button" class="yf-btn yf-btn--secondary" aria-pressed="false">切换深色</button>
        <button id="openVueDialog" type="button" class="yf-btn yf-btn--primary">打开 YfDialog 弹窗</button>
      </div>
    </div>
  </header>

  <main class="preview-main">
    <div class="preview-grid">
      <section class="yf-card" aria-labelledby="vue-card-btn-title">
        <div class="yf-card__header">
          <h2 id="vue-card-btn-title" class="yf-card__title">YfButton 与 YfBadge</h2>
          <p class="yf-card__desc">原生按钮语义、加载态与五档等宽数字状态徽章。</p>
        </div>
        <div class="yf-card__content">
          <div class="preview-row" style="margin-bottom:12px;">
            <button type="button" class="yf-btn yf-btn--primary yf-btn--md">主要操作</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--md">次级按钮</button>
            <button type="button" class="yf-btn yf-btn--ghost yf-btn--md">幽灵按钮</button>
            <button type="button" class="yf-btn yf-btn--danger yf-btn--md">危险操作</button>
          </div>
          <div class="preview-row" style="margin-bottom:12px;">
            <button type="button" class="yf-btn yf-btn--primary yf-btn--md" aria-busy="true" disabled><span class="yf-spinner" aria-hidden="true"></span><span>加载中</span></button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--md" disabled>禁用态</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--sm">SM</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--md">MD</button>
            <button type="button" class="yf-btn yf-btn--secondary yf-btn--lg">LG</button>
          </div>
          <div class="preview-row">
            <span class="yf-badge yf-badge--neutral">Vue 3.5+</span>
            <span class="yf-badge yf-badge--accent">SFC TS</span>
            <span class="yf-badge yf-badge--success">WCAG AA</span>
            <span class="yf-badge yf-badge--warning">待复核 1</span>
            <span class="yf-badge yf-badge--danger">告警 0</span>
          </div>
        </div>
        <footer class="yf-card__footer">
          <span class="yf-badge yf-badge--neutral">Flex 贴底尾槽</span>
          <span class="yf-badge yf-badge--accent">热区 ≥ 36px</span>
        </footer>
      </section>

      <section class="yf-card" aria-labelledby="vue-card-form-title">
        <div class="yf-card__header">
          <h2 id="vue-card-form-title" class="yf-card__title">YfInput 与 YfSwitch</h2>
          <p class="yf-card__desc">支持 defineModel / v-model 双向绑定与 ARIA 错误播报。</p>
        </div>
        <div class="yf-card__content" style="display:grid;gap:14px;">
          <div class="yf-field">
            <label class="yf-field__label" for="vue-demo-project">组件库命名空间</label>
            <input id="vue-demo-project" class="yf-input" type="text" value="yf-vue-design-system" aria-describedby="vue-demo-hint">
            <p id="vue-demo-hint" class="yf-field__hint">与 tokens.css 同源共享 OKLCH 变量。</p>
          </div>
          <div class="yf-field">
            <label class="yf-field__label" for="vue-demo-ver">目标版本号</label>
            <input id="vue-demo-ver" class="yf-input" type="text" value="v5.9" aria-invalid="true" aria-describedby="vue-demo-err">
            <p id="vue-demo-err" class="yf-field__error" role="alert">请输入完整三段版本号（如 v5.9.0）。</p>
          </div>
          <div class="yf-switch-row">
            <button id="vueDemoSwitch" type="button" role="switch" aria-checked="true" aria-labelledby="vueDemoSwitchLabel" class="yf-switch">
              <span class="yf-switch__track" aria-hidden="true"><span class="yf-switch__thumb"></span></span>
            </button>
            <span id="vueDemoSwitchLabel" class="yf-switch__label">开启浅/深令牌自动同步（<strong id="vueDemoSwitchState">已开启</strong>）</span>
          </div>
        </div>
      </section>
    </div>

    <section class="yf-card" aria-labelledby="vue-card-tabs-title">
      <div class="yf-card__header">
        <h2 id="vue-card-tabs-title" class="yf-card__title">YfTabs 键盘漫游焦点</h2>
        <p class="yf-card__desc">支持 ArrowLeft / ArrowRight / Home / End 键盘无障碍切换。</p>
      </div>
      <div class="yf-card__content">
        <div class="yf-tabs">
          <div class="yf-tabs__list" role="tablist" aria-label="Vue 组件说明分页">
            <button id="vtab-sfc" type="button" role="tab" class="yf-tabs__tab" aria-selected="true" aria-controls="vpanel-sfc" tabindex="0">SFC 架构</button>
            <button id="vtab-a11y" type="button" role="tab" class="yf-tabs__tab" aria-selected="false" aria-controls="vpanel-a11y" tabindex="-1">无障碍规范</button>
            <button id="vtab-import" type="button" role="tab" class="yf-tabs__tab" aria-selected="false" aria-controls="vpanel-import" tabindex="-1">按需导入</button>
          </div>
          <div id="vpanel-sfc" role="tabpanel" aria-labelledby="vtab-sfc" class="yf-tabs__panel">
            全部 8 个组件均采用 Vue 3 &lt;script setup lang=&quot;ts&quot;&gt; 与原生语义标签编写，零第三方 UI 框架依赖。
          </div>
          <div id="vpanel-a11y" role="tabpanel" aria-labelledby="vtab-a11y" class="yf-tabs__panel" hidden>
            YfDialog 采用原生 &lt;dialog&gt; + showModal() 并在 Esc 关闭后归还触发焦点，边框满足 WCAG 2.2 SC 1.4.11。
          </div>
          <div id="vpanel-import" role="tabpanel" aria-labelledby="vtab-import" class="yf-tabs__panel" hidden>
            引入 tokens.css 与 components/components.css 后，从 components/index.ts 直接导入 YfButton 等 8 个组件。
          </div>
        </div>
      </div>
    </section>

    <section class="yf-card" aria-labelledby="vue-card-table-title">
      <div class="yf-card__header">
        <h2 id="vue-card-table-title" class="yf-card__title">YfDataTable 响应式排序数据表</h2>
        <p class="yf-card__desc">横向防塌缩容器配合 tabular-nums 等宽数字对齐，320px 零视口溢出。</p>
      </div>
      <div class="yf-card__content">
        <div class="yf-table-wrap" role="region" tabindex="0" aria-label="Vue 组件无障碍自检汇总">
          <table>
            <caption>Vue 3 组件无障碍与实测对比度自检</caption>
            <thead>
              <tr>
                <th scope="col" aria-sort="ascending">组件名<span class="yf-sort-ind yf-sort-ind--active" aria-hidden="true">▲</span></th>
                <th scope="col">核心契约<span class="yf-sort-ind" aria-hidden="true">↕</span></th>
                <th scope="col" class="yf-num">最小热区 (px)<span class="yf-sort-ind" aria-hidden="true">↕</span></th>
                <th scope="col" class="yf-num">实测对比度<span class="yf-sort-ind" aria-hidden="true">↕</span></th>
              </tr>
            </thead>
            <tbody>
              <tr><td>YfButton.vue</td><td>native button / aria-busy</td><td class="yf-num">40 × 40</td><td class="yf-num">{btn_wcag:.2f} : 1</td></tr>
              <tr><td>YfInput.vue</td><td>defineModel / aria-invalid</td><td class="yf-num">44 × 44</td><td class="yf-num">{surf_wcag:.2f} : 1</td></tr>
              <tr><td>YfSwitch.vue</td><td>role=&quot;switch&quot; / Space+Enter</td><td class="yf-num">52 × 36</td><td class="yf-num">{sec_wcag:.2f} : 1</td></tr>
              <tr><td>YfDialog.vue</td><td>native &lt;dialog&gt; / showModal</td><td class="yf-num">40 × 36</td><td class="yf-num">{fg_wcag:.2f} : 1</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </section>
  </main>

  <dialog id="vueDemoDialog" class="yf-dialog" role="dialog" aria-modal="true" aria-labelledby="vueDemoDialogTitle">
    <div class="yf-dialog__head">
      <h2 id="vueDemoDialogTitle" class="yf-dialog__title">YfDialog 原生模态框验证</h2>
      <button type="button" class="yf-btn yf-btn--ghost yf-btn--sm" data-close-vue-dialog="1" aria-label="关闭对话框">关闭</button>
    </div>
    <div class="yf-dialog__body">
      <p style="margin:0;">基于原生 &lt;dialog&gt; 元素与 showModal()，支持 Esc 关闭与焦点自动归还。</p>
    </div>
    <div class="yf-dialog__footer">
      <button type="button" class="yf-btn yf-btn--secondary yf-btn--sm" data-close-vue-dialog="1">取消</button>
      <button type="button" class="yf-btn yf-btn--primary yf-btn--sm" data-close-vue-dialog="1">确认</button>
    </div>
  </dialog>

  <script>{preview_js}</script>
</body>
</html>
"""


def export_vue_kit(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    brand_name: str = "YF Design System",
) -> dict[str, Any]:
    """导出生产级 Vue 3 <script setup lang="ts"> 无障碍组件套件（8 个 SFC + OKLCH 令牌 + vue-preview.html）。"""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    ref_img = Path(reference_image) if reference_image is not None else None

    tokens_res = export_design_tokens(
        target_dir,
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        brand_name=brand_name,
    )
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
    )

    tw_v4_path = target_dir / "tailwind-v4.css"
    tw_v4_path.write_text(_build_tailwind_v4_css(bundle), encoding="utf-8")

    comp_dir = target_dir / "components"
    comp_dir.mkdir(parents=True, exist_ok=True)
    comp_css_path = comp_dir / "components.css"
    comp_css_path.write_text(_build_react_components_css(framework="Vue 3"), encoding="utf-8")

    comp_files: dict[str, str] = {}
    for fname, src_code in _vue_component_sources().items():
        fpath = comp_dir / fname
        fpath.write_text(src_code, encoding="utf-8")
        comp_files[fname] = str(fpath)

    preview_path = target_dir / "vue-preview.html"
    preview_path.write_text(_render_vue_kit_preview_html(bundle, brand_name), encoding="utf-8")

    return {
        "ok": True,
        "palette": bundle["source"],
        "brand": brand_name,
        "out_dir": str(target_dir),
        "files": {
            "dtcg_json": tokens_res["files"]["dtcg_json"],
            "tokens_css": tokens_res["files"]["tokens_css"],
            "tailwind_css": str(tw_v4_path),
            "components_css": str(comp_css_path),
            "index_ts": comp_files["index.ts"],
            "vue_preview_html": str(preview_path),
        },
        "components": comp_files,
        "wcag_checks": bundle["wcag_checks"],
    }


def _build_dual_contrast_matrix(bundle: dict[str, Any]) -> list[dict[str, Any]]:
    """逐项实算浅/深双模式的 WCAG 2.1 与 APCA Lc 对比度矩阵（绝不编造数字）。"""
    pairs = (
        ("主文字 / 主画布", "--fg", "--bg", 60.0),
        ("主文字 / 一级卡片", "--fg", "--surface", 60.0),
        ("次级正文 / 主画布", "--fg-sec", "--bg", 60.0),
        ("辅助说明 / 主画布", "--fg-muted", "--bg", 45.0),
        ("品牌强调 / 主画布", "--accent", "--bg", 45.0),
        ("主按钮前景 / 底色", "--accent-btn-fg", "--accent-btn-bg", 45.0),
        ("通过徽章 / 底色", "--pass-fg", "--pass-bg", 45.0),
        ("预警徽章 / 底色", "--warn-fg", "--warn-bg", 45.0),
        ("错误徽章 / 底色", "--fail-fg", "--fail-bg", 45.0),
    )
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    rows: list[dict[str, Any]] = []
    for label, fg_k, bg_k, min_lc in pairs:
        l_wcag = palette.check_wcag_contrast(lv[fg_k], lv[bg_k])
        l_apca = palette.check_apca_contrast(lv[fg_k], lv[bg_k], min_lc=min_lc)
        d_wcag = palette.check_wcag_contrast(dv[fg_k], dv[bg_k])
        d_apca = palette.check_apca_contrast(dv[fg_k], dv[bg_k], min_lc=min_lc)
        rows.append({
            "label": label,
            "fg_var": fg_k,
            "bg_var": bg_k,
            "light": {
                "fg": lv[fg_k],
                "bg": lv[bg_k],
                "wcag_ratio": l_wcag["ratio"],
                "wcag_pass": l_wcag["pass"],
                "apca_lc": l_apca["lc"],
                "apca_ok": l_apca["ok"],
            },
            "dark": {
                "fg": dv[fg_k],
                "bg": dv[bg_k],
                "wcag_ratio": d_wcag["ratio"],
                "wcag_pass": d_wcag["pass"],
                "apca_lc": d_apca["lc"],
                "apca_ok": d_apca["ok"],
            },
        })
    return rows


def _render_design_system_docs_html(
    bundle: dict[str, Any],
    brand_name: str,
    code_sources: dict[str, str],
    matrix_rows: list[dict[str, Any]],
    cvd_audit: dict[str, Any] | None = None,
) -> str:
    """渲染高定出版级单文件零 CDN 离线交互式 Design System 文档站（design-system-docs.html）。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    mark = html.escape(brand_name[:1] if brand_name else "清")

    if cvd_audit is None:
        cvd_colors = {
            "pass": palette.format_hex(bundle["light_vars"]["--pass-fg"]),
            "warn": palette.format_hex(bundle["light_vars"]["--warn-fg"]),
            "fail": palette.format_hex(bundle["light_vars"]["--fail-fg"]),
            "info": palette.format_hex(bundle["light_vars"]["--info-fg"]),
            "accent": palette.format_hex(bundle["light_pal"]["accent"]),
        }
        cvd_audit = palette.audit_palette_cvd(cvd_colors)

    # 构造零外链隐藏 SVG Brettel-Viénot 线性 sRGB 色觉缺陷滤镜定义
    svg_matrices = cvd_audit.get("svg_filter_matrices", {})
    cvd_filter_defs: list[str] = []
    for mode in palette.CVD_MODES:
        mat = svg_matrices.get(mode, [])
        values_str = " ".join(f"{float(v):.5f}" for v in mat)
        cvd_filter_defs.append(
            f'<filter id="yf-cvd-{mode}">'
            f'<feColorMatrix type="matrix" color-interpolation-filters="linearRGB" values="{values_str}"/>'
            "</filter>"
        )
    cvd_svg_defs_html = (
        '<svg aria-hidden="true" width="0" height="0" '
        'style="position:absolute;width:0;height:0;overflow:hidden">'
        f'<defs>{"".join(cvd_filter_defs)}</defs></svg>'
    )

    # 构造第 01 节色觉可分性实测对照卡（4 张等宽卡，实算模拟色值与 ΔE 读数）
    cvd_mode_meta = (
        ("protanopia", "红色盲", "Protanopia"),
        ("deuteranopia", "绿色盲", "Deuteranopia"),
        ("tritanopia", "蓝色盲", "Tritanopia"),
        ("achromatopsia", "全色盲", "Achromatopsia"),
    )
    cvd_role_labels = (
        ("pass", "通过"),
        ("warn", "警告"),
        ("fail", "错误"),
        ("accent", "主强调"),
    )
    cvd_cards_list: list[str] = []
    for mode_key, zh_name, en_name in cvd_mode_meta:
        m_info = cvd_audit["modes"][mode_key]
        sim_map = m_info["simulated"]
        displayed_hexes = [
            (role_key, role_zh, sim_map.get(role_key, cvd_audit["colors"].get(role_key, "#000000")))
            for role_key, role_zh in cvd_role_labels
        ]
        rg_de = palette.delta_e_lab(sim_map["pass"], sim_map["fail"])
        # 严格基于卡片展示的 4 组语义状态色计算最小 ΔE，确保展示色值与指标 100% 同源无矛盾
        pair_des = [
            palette.delta_e_lab(displayed_hexes[i][2], displayed_hexes[j][2])
            for i in range(len(displayed_hexes))
            for j in range(i + 1, len(displayed_hexes))
        ]
        min_de = min(pair_des) if pair_des else float(m_info["min_delta_e"])
        if mode_key == "achromatopsia":
            badge_cls, badge_txt = "badge-neutral", "灰度参考"
        elif min_de >= 10.0:
            badge_cls, badge_txt = "badge-pass", "可分 PASS"
        else:
            badge_cls, badge_txt = "badge-warn", "需复核"
        swatches_html = []
        for _, role_zh, sim_hex in displayed_hexes:
            swatches_html.append(
                '<div class="cvd-swatch-item">'
                f'<span class="cvd-swatch-bar" style="background:{html.escape(sim_hex)}" aria-hidden="true"></span>'
                f'<span class="cvd-swatch-role">{role_zh}</span>'
                f'<span class="cvd-swatch-hex num">{html.escape(sim_hex)}</span>'
                "</div>"
            )
        cvd_cards_list.append(
            f'<article class="cvd-card" data-cvd-mode="{mode_key}">'
            '<div class="cvd-card-head">'
            f'<div><strong class="cvd-card-title">{zh_name}</strong>'
            f'<span class="cvd-card-en">{en_name}</span></div>'
            f'<span class="badge {badge_cls}">{badge_txt}</span>'
            "</div>"
            f'<div class="cvd-swatch-list">{"".join(swatches_html)}</div>'
            '<div class="cvd-metrics num">'
            f'<span>红绿 ΔE <strong>{rg_de:.1f}</strong></span>'
            f'<span>最小 ΔE <strong>{min_de:.1f}</strong></span>'
            "</div>"
            "</article>"
        )
    cvd_cards_html = "".join(cvd_cards_list)

    def _swatch_cards(scale: dict[str, str], css_prefix: str) -> str:
        cards: list[str] = []
        for step, hx in scale.items():
            var_name = f"var(--{css_prefix}-{step})"
            cards.append(
                f'<button type="button" class="swatch-btn" data-copy="{html.escape(var_name)}" '
                f'aria-label="复制变量 {html.escape(var_name)} ({html.escape(hx)})">'
                f'<span class="swatch-chip" style="background:{html.escape(hx)}" aria-hidden="true"></span>'
                f'<span class="swatch-meta"><strong class="num">{html.escape(step)}</strong>'
                f'<span class="swatch-hex num">{html.escape(hx)}</span></span>'
                "</button>"
            )
        return "".join(cards)

    matrix_html_rows: list[str] = []
    for row in matrix_rows:
        li = row["light"]
        dk = row["dark"]
        l_status = "PASS" if (li["wcag_pass"] and li["apca_ok"]) else "CHECK"
        d_status = "PASS" if (dk["wcag_pass"] and dk["apca_ok"]) else "CHECK"
        l_cls = "badge-pass" if l_status == "PASS" else "badge-warn"
        d_cls = "badge-pass" if d_status == "PASS" else "badge-warn"
        matrix_html_rows.append(
            "<tr>"
            f'<td class="cell-nowrap"><strong>{html.escape(row["label"])}</strong>'
            f'<div class="meta-sub num">{html.escape(row["fg_var"])} / {html.escape(row["bg_var"])}</div></td>'
            f'<td class="num-cell"><span class="chip-dot" style="background:{li["fg"]}"></span>'
            f'{li["fg"]} / {li["bg"]}</td>'
            '<td class="contrast-metric-cell">'
            f'<div class="contrast-pair-top"><span class="num">WCAG {li["wcag_ratio"]:.2f}:1</span>'
            f'<span class="badge {l_cls}">{l_status}</span></div>'
            f'<div class="contrast-pair-sub num">APCA Lc {li["apca_lc"]:+.1f}</div>'
            "</td>"
            f'<td class="num-cell"><span class="chip-dot" style="background:{dk["fg"]}"></span>'
            f'{dk["fg"]} / {dk["bg"]}</td>'
            '<td class="contrast-metric-cell">'
            f'<div class="contrast-pair-top"><span class="num">WCAG {dk["wcag_ratio"]:.2f}:1</span>'
            f'<span class="badge {d_cls}">{d_status}</span></div>'
            f'<div class="contrast-pair-sub num">APCA Lc {dk["apca_lc"]:+.1f}</div>'
            "</td>"
            "</tr>"
        )

    type_font_map = {
        "4xl": "clamp(1.75rem, 6vw, 3.0625rem)",
        "3xl": "clamp(1.5rem, 5vw, 2.4375rem)",
        "2xl": "clamp(1.35rem, 4vw, 1.9375rem)",
        "xl": "clamp(1.2rem, 3.2vw, 1.5625rem)",
        "lg": "20px",
        "base": "16px",
        "sm": "15px",
        "xs": "14px",
    }
    type_rows = []
    for name, size_px, lh, desc in TYPE_SCALE:
        sample_copy = "出版级标题层级 Display" if name == "4xl" else f"{desc} — 1.25× 清晰字阶"
        sample_fs = type_font_map.get(name, size_px)
        type_rows.append(
            '<div class="type-row">'
            f'<div class="type-meta"><strong class="type-tag num">{html.escape(name)}</strong>'
            f'<span class="meta-sub num">{html.escape(size_px)} / {html.escape(lh)}</span></div>'
            f'<div class="type-sample" style="font-size:{sample_fs};line-height:{lh};">'
            f"{html.escape(sample_copy)}</div>"
            "</div>"
        )

    space_rows = []
    for name, val, desc in SPACING_SCALE:
        space_rows.append(
            '<div class="space-row">'
            f'<div class="space-label num"><strong>--space-{html.escape(name)}</strong> ({html.escape(val)})</div>'
            f'<div class="space-track"><span class="space-bar" style="width:{html.escape(val)}"></span></div>'
            f'<div class="meta-sub">{html.escape(desc)}</div>'
            "</div>"
        )

    radius_cards = "".join(
        '<div class="token-mini-card">'
        f'<div class="radius-preview" style="border-radius:{html.escape(val)}" aria-hidden="true"></div>'
        f'<strong class="num">--radius-{html.escape(name)}</strong>'
        f'<span class="meta-sub num">{html.escape(val)} · {html.escape(desc)}</span>'
        "</div>"
        for name, val, desc in RADIUS_SCALE
    )

    elev_specs = (
        ("sm", "var(--elevation-sm)", "轻量卡片边缘阴影"),
        ("md", "var(--elevation-md)", "悬浮面板与下拉层"),
        ("lg", "var(--elevation-lg)", "原生模态对话框顶层"),
    )
    elev_cards = "".join(
        '<div class="token-mini-card">'
        f'<div class="elev-preview elev-preview--{name}" style="box-shadow:{css_val}" aria-hidden="true"></div>'
        f'<strong class="num">--elevation-{name}</strong>'
        f'<span class="meta-sub">{desc}</span>'
        "</div>"
        for name, css_val, desc in elev_specs
    )

    code_tabs_spec = (
        ("css", "CSS", "tokens.css"),
        ("tailwind", "Tailwind v4", "tokens.tailwind.css"),
        ("scss", "SCSS", "tokens.scss"),
        ("figma", "Figma JSON", "figma-tokens.json"),
        ("swift", "SwiftUI", "DesignTokens.swift"),
        ("android", "Android XML", "colors.xml"),
    )
    code_tab_buttons: list[str] = []
    code_tab_panels: list[str] = []
    first_code_lines = 0
    for idx, (tid, label, fname) in enumerate(code_tabs_spec):
        sel = "true" if idx == 0 else "false"
        tabindex = "0" if idx == 0 else "-1"
        hidden_attr = "" if idx == 0 else " hidden"
        raw_code = code_sources.get(tid, "")
        line_count = len(raw_code.splitlines()) if raw_code else 0
        if idx == 0:
            first_code_lines = line_count
        code_tab_buttons.append(
            f'<button id="code-tab-{tid}" type="button" role="tab" class="doc-tab" '
            f'data-code-tab="{tid}" data-code-file="{html.escape(fname)}" data-code-lines="{line_count}" '
            f'aria-selected="{sel}" aria-controls="code-panel-{tid}" tabindex="{tabindex}">'
            f"{html.escape(label)}</button>"
        )
        code_tab_panels.append(
            f'<div id="code-panel-{tid}" role="tabpanel" aria-labelledby="code-tab-{tid}" '
            f'class="code-panel"{hidden_attr}>'
            f'<pre class="code-pre"><code id="code-src-{tid}">{html.escape(raw_code)}</code></pre>'
            "</div>"
        )

    hc_light_bg = "#FFFFFF"
    hc_light_surface_alt = palette.nudge_away_from_tailwind("#F4F3F0")
    hc_light_fg = "#000000"
    hc_light_muted = palette.nudge_away_from_tailwind("#1A1A1A")
    hc_light_soft = palette.nudge_away_from_tailwind("#F0EFEA")
    hc_light_pass_bg = palette.nudge_away_from_tailwind("#E6F4EA")
    hc_light_pass_fg = palette.nudge_away_from_tailwind("#06401B")
    hc_light_warn_bg = palette.nudge_away_from_tailwind("#FEF3D6")
    hc_light_warn_fg = palette.nudge_away_from_tailwind("#5C3400")
    hc_light_fail_bg = palette.nudge_away_from_tailwind("#FCE8E8")
    hc_light_fail_fg = palette.nudge_away_from_tailwind("#7A0909")
    hc_light_info_bg = palette.nudge_away_from_tailwind("#E6F0FA")
    hc_light_info_fg = palette.nudge_away_from_tailwind("#0A2E5C")

    hc_dark_bg = "#000000"
    hc_dark_surface = palette.nudge_away_from_tailwind("#0D0D0D")
    hc_dark_surface_alt = palette.nudge_away_from_tailwind("#1A1A1A")
    hc_dark_fg = "#FFFFFF"
    hc_dark_muted = palette.nudge_away_from_tailwind("#EBEBEB")
    hc_dark_soft = palette.nudge_away_from_tailwind("#1F1F1F")
    hc_dark_pass_bg = palette.nudge_away_from_tailwind("#082914")
    hc_dark_pass_fg = palette.nudge_away_from_tailwind("#A8F5C0")
    hc_dark_warn_bg = palette.nudge_away_from_tailwind("#2E1C00")
    hc_dark_warn_fg = palette.nudge_away_from_tailwind("#FFE082")
    hc_dark_fail_bg = palette.nudge_away_from_tailwind("#330808")
    hc_dark_fail_fg = palette.nudge_away_from_tailwind("#FFB3B3")
    hc_dark_info_bg = palette.nudge_away_from_tailwind("#081F3D")
    hc_dark_info_fg = palette.nudge_away_from_tailwind("#B3D9FF")

    docs_css = f"""
.container {{
  max-width: 1280px;
  padding: 0 24px;
}}
.topbar-inner {{
  max-width: 1280px;
  padding: 12px 24px;
}}
:root[data-contrast="high"] {{
  --bg: {hc_light_bg};
  --surface: {hc_light_bg};
  --surface-alt: {hc_light_surface_alt};
  --fg: {hc_light_fg};
  --fg-sec: {hc_light_fg};
  --fg-muted: {hc_light_muted};
  --border: {hc_light_fg};
  --border-strong: {hc_light_fg};
  --accent: {hc_light_fg};
  --accent-hover: {hc_light_muted};
  --accent-btn-bg: {hc_light_fg};
  --accent-btn-fg: {hc_light_bg};
  --accent-soft: {hc_light_soft};
  --accent-soft-fg: {hc_light_fg};
  --accent-border: {hc_light_fg};
  --pass-bg: {hc_light_pass_bg};
  --pass-fg: {hc_light_pass_fg};
  --warn-bg: {hc_light_warn_bg};
  --warn-fg: {hc_light_warn_fg};
  --fail-bg: {hc_light_fail_bg};
  --fail-fg: {hc_light_fail_fg};
  --info-bg: {hc_light_info_bg};
  --info-fg: {hc_light_info_fg};
  --focus-ring: {hc_light_fg};
}}
:root[data-theme="dark"][data-contrast="high"] {{
  --bg: {hc_dark_bg};
  --surface: {hc_dark_surface};
  --surface-alt: {hc_dark_surface_alt};
  --fg: {hc_dark_fg};
  --fg-sec: {hc_dark_fg};
  --fg-muted: {hc_dark_muted};
  --border: {hc_dark_fg};
  --border-strong: {hc_dark_fg};
  --accent: {hc_dark_fg};
  --accent-hover: {hc_dark_muted};
  --accent-btn-bg: {hc_dark_fg};
  --accent-btn-fg: {hc_dark_bg};
  --accent-soft: {hc_dark_soft};
  --accent-soft-fg: {hc_dark_fg};
  --accent-border: {hc_dark_fg};
  --pass-bg: {hc_dark_pass_bg};
  --pass-fg: {hc_dark_pass_fg};
  --warn-bg: {hc_dark_warn_bg};
  --warn-fg: {hc_dark_warn_fg};
  --fail-bg: {hc_dark_fail_bg};
  --fail-fg: {hc_dark_fail_fg};
  --info-bg: {hc_dark_info_bg};
  --info-fg: {hc_dark_info_fg};
  --focus-ring: {hc_dark_fg};
}}
:root[data-contrast="high"] .badge,
:root[data-contrast="high"] .doc-tab[aria-selected="true"],
:root[data-contrast="high"] .field-input,
:root[data-contrast="high"] .field-feedback,
:root[data-contrast="high"] .btn,
:root[data-contrast="high"] .cvd-select,
:root[data-contrast="high"] .yf-switch,
:root[data-contrast="high"] .brand-mark {{
  border: 1.5px solid var(--border-strong);
}}
.cvd-select {{
  min-height: 44px;
  min-width: 215px;
  max-width: 100%;
  padding: 8px 12px;
  background: var(--surface);
  color: var(--fg);
  border: 1px solid var(--border-strong);
  border-radius: var(--radius-md);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  line-height: 1.3;
  cursor: pointer;
}}
:root[data-contrast="high"] .cvd-select {{
  background: var(--bg);
  color: var(--fg);
}}
.cvd-grid {{
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
  margin-top: 14px;
}}
.cvd-card {{
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  min-width: 0;
}}
.cvd-card-head {{
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
}}
.cvd-card-title {{
  display: block;
  font-size: 1rem;
  color: var(--fg);
  line-height: 1.3;
}}
.cvd-card-en {{
  display: block;
  font-size: 0.8125rem;
  color: var(--fg-muted);
}}
.cvd-swatch-list {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}}
.cvd-swatch-item {{
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  min-width: 0;
}}
.cvd-swatch-bar {{
  display: block;
  width: 100%;
  height: 14px;
  border-radius: 4px;
  border: 1px solid var(--border-strong);
}}
.cvd-swatch-role {{
  font-size: 0.8125rem;
  font-weight: 600;
  color: var(--fg);
}}
.cvd-swatch-hex {{
  font-size: 0.75rem;
  color: var(--fg-muted);
}}
.cvd-metrics {{
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 8px;
  padding-top: 10px;
  border-top: 1px solid var(--border);
  font-size: 0.8125rem;
  color: var(--fg-sec);
}}
.cvd-metrics strong {{
  color: var(--fg);
}}
.hero-docs {{
  padding: 40px 0 28px;
  border-bottom: 1px solid var(--border);
}}
.hero-docs h1 {{ font-size: clamp(1.75rem, 3.2vw, 2.5rem); }}
.ds-section {{ padding: 36px 0; border-bottom: 1px solid var(--border); }}
.ds-section[id] {{ scroll-margin-top: 88px; }}
.ds-section:last-of-type {{ border-bottom: none; }}
.section-head {{ margin-bottom: 20px; }}
.section-head h2 {{ font-size: clamp(1.375rem, 2.2vw, 1.875rem); }}
.table-wrap th,
.table-wrap td,
.table-wrap code {{
  white-space: nowrap;
  overflow-wrap: normal;
  word-break: normal;
}}
.docs-contrast-table th,
.docs-contrast-table td {{
  padding: 10px 12px;
  vertical-align: middle;
}}
.contrast-metric-cell {{
  text-align: right;
  font-variant-numeric: tabular-nums;
}}
.contrast-pair-top {{
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 8px;
  white-space: nowrap;
}}
.contrast-pair-sub {{
  margin-top: 3px;
  font-size: 0.8125rem;
  color: var(--fg-sec);
  white-space: nowrap;
}}
.swatch-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 96px), 1fr));
  gap: 10px;
  margin-bottom: 24px;
}}
.swatch-btn {{
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: 44px;
  min-width: 44px;
  padding: 0;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  color: var(--fg);
  overflow: hidden;
  cursor: pointer;
  text-align: left;
  transition: transform 0.15s ease, border-color 0.15s ease;
}}
.swatch-btn:hover {{ transform: translateY(-2px); border-color: var(--border-strong); }}
.swatch-chip {{
  display: block;
  width: 100%;
  height: 48px;
  border-bottom: 1px solid var(--border);
}}
:root[data-theme="dark"] .swatch-chip {{
  box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .swatch-chip {{
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, 0.16);
  }}
}}
.swatch-meta {{
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 2px;
  padding: 6px 8px;
  font-size: 0.8125rem;
}}
.swatch-hex {{ color: var(--fg-muted); font-size: 0.8125rem; }}
.chip-dot {{
  display: inline-block;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  border: 1px solid var(--border-strong);
  vertical-align: middle;
  margin-right: 4px;
}}
.meta-sub {{ font-size: 0.875rem; color: var(--fg-muted); }}
.type-stack {{ display: flex; flex-direction: column; gap: 12px; margin-bottom: 28px; }}
.type-row {{
  display: grid;
  grid-template-columns: minmax(140px, 196px) minmax(0, 1fr);
  gap: 16px;
  align-items: baseline;
  padding: 12px 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.type-meta {{ display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }}
.type-tag {{
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-sm);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  font-size: 0.875rem;
  color: var(--fg);
}}
.type-sample {{ font-family: var(--font-display); color: var(--fg); min-width: 0; }}
.space-stack {{ display: flex; flex-direction: column; gap: 10px; margin-bottom: 28px; }}
.space-row {{
  display: grid;
  grid-template-columns: minmax(140px, 190px) minmax(80px, 160px) minmax(0, 1fr);
  gap: 14px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.space-track {{ background: var(--surface-alt); border-radius: var(--radius-sm); padding: 4px; }}
.space-bar {{ display: block; height: 14px; border-radius: 4px; background: var(--accent-btn-bg); max-width: 100%; }}
.token-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 190px), 1fr));
  gap: 14px;
  margin-bottom: 24px;
}}
.token-mini-card {{
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 16px;
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
}}
.radius-preview {{
  width: 56px;
  height: 36px;
  background: var(--accent-soft);
  border: 2px solid var(--accent);
}}
.elev-preview {{
  width: 100%;
  height: 44px;
  border-radius: var(--radius-md);
  background: var(--surface);
  border: 1px solid var(--border);
}}
:root[data-theme="dark"] .elev-preview--sm {{
  background: var(--surface);
  border-top-color: rgba(255, 255, 255, 0.14);
}}
:root[data-theme="dark"] .elev-preview--md {{
  background: var(--surface-alt);
  border-top-color: rgba(255, 255, 255, 0.22);
}}
:root[data-theme="dark"] .elev-preview--lg {{
  background: color-mix(in srgb, var(--surface-alt) 84%, var(--fg) 16%);
  border-top-color: rgba(255, 255, 255, 0.30);
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]) .elev-preview--sm {{
    background: var(--surface);
    border-top-color: rgba(255, 255, 255, 0.14);
  }}
  :root:not([data-theme="light"]) .elev-preview--md {{
    background: var(--surface-alt);
    border-top-color: rgba(255, 255, 255, 0.22);
  }}
  :root:not([data-theme="light"]) .elev-preview--lg {{
    background: color-mix(in srgb, var(--surface-alt) 84%, var(--fg) 16%);
    border-top-color: rgba(255, 255, 255, 0.30);
  }}
}}
.playground-grid {{
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
  margin-bottom: 20px;
}}
.doc-card {{
  display: flex;
  flex-direction: column;
  gap: 14px;
}}
.doc-card-footer {{
  margin-top: auto;
  padding-top: 12px;
  border-top: 1px solid var(--border);
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}}
.btn-row {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; }}
.btn-sm {{ min-height: 36px; min-width: 36px; padding: 6px 12px; font-size: 0.875rem; }}
.btn-lg {{ min-height: 48px; padding: 12px 22px; font-size: 1rem; }}
.btn-danger {{ background: var(--fail-bg); color: var(--fail-fg); border-color: var(--fail-fg); }}
.field-label {{ display: block; font-size: 0.875rem; font-weight: 600; color: var(--fg); margin-bottom: 4px; }}
.field-input {{
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 1rem;
}}
.field-input[aria-invalid="true"] {{ border-color: var(--fail-fg); }}
.field-feedback {{
  font-size: 0.875rem;
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  margin: 0;
}}
.field-feedback.is-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.field-feedback.is-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.switch-row {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.yf-switch {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  min-width: 44px;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}}
.yf-switch-track {{
  position: relative;
  width: 44px;
  height: 24px;
  border-radius: 999px;
  background: var(--border-strong);
  flex: 0 0 auto;
}}
.yf-switch[aria-checked="true"] .yf-switch-track {{ background: var(--accent-btn-bg); }}
.yf-switch-thumb {{
  position: absolute;
  top: 3px;
  left: 3px;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  background: var(--surface);
  transition: transform 0.16s ease;
}}
.yf-switch[aria-checked="true"] .yf-switch-thumb {{
  transform: translateX(20px);
  background: var(--accent-btn-fg);
}}
.doc-tablist {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  border-bottom: 1px solid var(--border);
  padding-bottom: 8px;
  margin-bottom: 14px;
}}
.doc-tab {{
  display: inline-flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 14px;
  border-radius: var(--radius-md);
  border: 1px solid transparent;
  background: transparent;
  color: var(--fg-sec);
  font-family: var(--font-body);
  font-size: 0.9375rem;
  font-weight: 600;
  cursor: pointer;
}}
.doc-tab:hover {{ background: var(--surface-alt); color: var(--fg); }}
.doc-tab[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg, var(--accent));
  border-color: var(--accent-border);
}}
.doc-tabpanel {{
  padding: 14px 16px;
  border-radius: var(--radius-md);
  background: var(--surface-alt);
  border: 1px solid var(--border);
  color: var(--fg);
}}
.code-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}}
.code-panel {{
  position: relative;
}}
.code-panel::after {{
  content: "";
  position: absolute;
  left: 1px;
  right: 12px;
  bottom: 1px;
  height: 26px;
  border-radius: 0 0 var(--radius-md) var(--radius-md);
  background: linear-gradient(to bottom, transparent, var(--surface-alt));
  pointer-events: none;
}}
.code-pre {{
  margin: 0;
  padding: 16px 18px 26px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 13.5px;
  line-height: 22px;
  max-height: 414px;
  overflow: auto;
  scrollbar-gutter: stable;
  max-width: 100%;
  white-space: pre;
}}
.code-pre::-webkit-scrollbar {{
  width: 10px;
  height: 10px;
}}
.code-pre::-webkit-scrollbar-track {{
  background: var(--surface);
  border-radius: 0 var(--radius-md) var(--radius-md) 0;
}}
.code-pre::-webkit-scrollbar-thumb {{
  background: var(--border-strong);
  border-radius: 999px;
  border: 2px solid var(--surface);
}}
dialog.yf-dialog button:focus,
dialog.yf-dialog button:focus-visible,
#closeDocsDialog:focus,
#closeDocsDialog:focus-visible {{
  outline: 3px solid var(--focus-ring, var(--accent));
  outline-offset: 3px;
}}
.status-line {{
  font-size: 0.875rem;
  color: var(--fg-sec);
  min-height: 1.4em;
}}
@media (max-width: 960px) {{
  .cvd-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (max-width: 780px) {{
  .playground-grid {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 520px) {{
  .cvd-grid {{ grid-template-columns: 1fr; }}
}}
@media (max-width: 680px) {{
  .topbar {{ position: static; }}
  .cvd-select {{ width: 100%; min-width: 0; }}
  .ds-section[id] {{ scroll-margin-top: 16px; }}
  .type-row, .space-row {{ grid-template-columns: 1fr; }}
  .table-wrap::before {{
    content: "← 左右滑动查看完整列 →";
    display: block;
    padding: 6px 12px;
    font-size: 0.8125rem;
    font-weight: 600;
    color: var(--fg-sec);
    background: var(--surface-alt);
    border-bottom: 1px solid var(--border);
  }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}
"""

    docs_js = (
        _THEME_TOGGLE_JS
        + """
(function () {
  var root = document.documentElement;
  var statusEl = document.getElementById('codeCopyStatus');
  var copyBtnTimer = null;
  function announce(msg) {
    if (statusEl) statusEl.textContent = msg;
  }

  var hcBtn = document.getElementById('yfContrastToggle');
  if (hcBtn) {
    hcBtn.addEventListener('click', function () {
      var next = root.getAttribute('data-contrast') !== 'high';
      if (next) {
        root.setAttribute('data-contrast', 'high');
      } else {
        root.removeAttribute('data-contrast');
      }
      hcBtn.setAttribute('aria-pressed', next ? 'true' : 'false');
      hcBtn.textContent = next ? '退出高对比' : '高对比';
      announce(next ? '已切换至高对比度模式' : '已恢复标准对比度模式');
    });
  }

  // 实时 Brettel-Viénot 色觉缺陷仿真：仅施加于 <main> 与 <footer class="site-footer">，保护顶栏吸顶与模态框定位
  var cvdSelect = document.getElementById('yfCvdSelect');
  var mainEl = document.querySelector('main');
  var footerEl = document.querySelector('footer.site-footer');
  var cvdLabels = {
    normal: '正常视觉',
    protanopia: '红色盲 Protanopia',
    deuteranopia: '绿色盲 Deuteranopia',
    tritanopia: '蓝色盲 Tritanopia',
    achromatopsia: '全色盲 Achromatopsia'
  };
  if (cvdSelect) {
    function applyCvdMode(mode) {
      var valid = (mode === 'protanopia' || mode === 'deuteranopia' || mode === 'tritanopia' || mode === 'achromatopsia')
        ? mode
        : 'normal';
      root.dataset.cvd = valid;
      var filterVal = valid === 'normal' ? 'none' : 'url(#yf-cvd-' + valid + ')';
      if (mainEl) mainEl.style.filter = filterVal;
      if (footerEl) footerEl.style.filter = filterVal;
      announce('已切换色觉仿真模式：' + (cvdLabels[valid] || valid));
    }
    root.dataset.cvd = cvdSelect.value || 'normal';
    cvdSelect.addEventListener('change', function () {
      applyCvdMode(cvdSelect.value);
    });
  }

  document.querySelectorAll('.swatch-btn').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var val = btn.getAttribute('data-copy') || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(val).catch(function () {});
      }
      announce('已复制变量 ' + val);
    });
  });

  var valInput = document.getElementById('docsLiveInput');
  var valMsg = document.getElementById('docsLiveFeedback');
  if (valInput && valMsg) {
    function validateInput() {
      var v = (valInput.value || '').trim();
      var ok = /^v\\d+\\.\\d+\\.\\d+$/.test(v);
      valInput.setAttribute('aria-invalid', ok ? 'false' : 'true');
      valMsg.className = 'field-feedback ' + (ok ? 'is-pass' : 'is-fail');
      valMsg.textContent = ok
        ? '校验通过：语义化版本号格式合法。'
        : '格式提示：请填写三段语义化版本号（例如 v5.9.0）。';
    }
    valInput.addEventListener('input', validateInput);
    validateInput();
  }

  var sw = document.getElementById('docsPlaygroundSwitch');
  if (sw) {
    function toggleSw() {
      var next = sw.getAttribute('aria-checked') !== 'true';
      sw.setAttribute('aria-checked', next ? 'true' : 'false');
      var txt = sw.querySelector('.yf-switch-text');
      if (txt) txt.textContent = next ? '已开启' : '已关闭';
      announce(next ? '已开启 APCA 感知对比度门禁' : '已关闭 APCA 感知对比度门禁');
    }
    sw.addEventListener('click', toggleSw);
    sw.addEventListener('keydown', function (ev) {
      if (ev.key === ' ' || ev.key === 'Enter') {
        ev.preventDefault();
        toggleSw();
      }
    });
  }

  function wireTablist(listEl, onSelect) {
    if (!listEl) return;
    var tabs = Array.prototype.slice.call(listEl.querySelectorAll('[role="tab"]'));
    function activate(idx, shouldFocus) {
      tabs.forEach(function (t, i) {
        var sel = i === idx;
        t.setAttribute('aria-selected', sel ? 'true' : 'false');
        t.tabIndex = sel ? 0 : -1;
        var pid = t.getAttribute('aria-controls');
        var panel = pid ? document.getElementById(pid) : null;
        if (panel) panel.hidden = !sel;
      });
      if (shouldFocus && tabs[idx]) tabs[idx].focus();
      if (onSelect && tabs[idx]) onSelect(tabs[idx]);
    }
    tabs.forEach(function (tab, idx) {
      tab.addEventListener('click', function () { activate(idx, false); });
      tab.addEventListener('keydown', function (ev) {
        if (ev.key === 'ArrowRight') { ev.preventDefault(); activate((idx + 1) % tabs.length, true); }
        else if (ev.key === 'ArrowLeft') { ev.preventDefault(); activate((idx - 1 + tabs.length) % tabs.length, true); }
        else if (ev.key === 'Home') { ev.preventDefault(); activate(0, true); }
        else if (ev.key === 'End') { ev.preventDefault(); activate(tabs.length - 1, true); }
      });
    });
  }

  wireTablist(document.getElementById('playgroundTablist'), null);

  var activeCodeTab = 'css';
  var activeFileLabel = document.getElementById('activeTokenFileLabel');
  var activeLineCount = document.getElementById('activeTokenLineCount');
  wireTablist(document.getElementById('codeTablist'), function (tab) {
    activeCodeTab = tab.getAttribute('data-code-tab') || 'css';
    if (activeFileLabel) {
      activeFileLabel.textContent = tab.getAttribute('data-code-file') || '';
    }
    if (activeLineCount) {
      var lines = tab.getAttribute('data-code-lines') || '0';
      activeLineCount.textContent = '共 ' + lines + ' 行 · 可滚动';
    }
  });

  var copyCodeBtn = document.getElementById('copyTokenCode');
  if (copyCodeBtn) {
    copyCodeBtn.addEventListener('click', function () {
      var codeEl = document.getElementById('code-src-' + activeCodeTab);
      var txt = codeEl ? codeEl.textContent || '' : '';
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).catch(function () {});
      }
      var fileName = activeFileLabel ? activeFileLabel.textContent : activeCodeTab;
      announce('已复制 ' + fileName + ' 完整源码（' + txt.length + ' 字符）');
      copyCodeBtn.textContent = '已复制';
      clearTimeout(copyBtnTimer);
      copyBtnTimer = setTimeout(function () { copyCodeBtn.textContent = '一键复制代码'; }, 1800);
    });
  }

  var openBtn = document.getElementById('openDocsDialog');
  var closeBtn = document.getElementById('closeDocsDialog');
  var dlg = document.getElementById('docsDemoDialog');
  var lastTrigger = null;
  if (openBtn && dlg && typeof dlg.showModal === 'function') {
    openBtn.addEventListener('click', function () {
      lastTrigger = document.activeElement;
      document.querySelectorAll('.toast.show').forEach(function (el) { el.classList.remove('show'); });
      dlg.showModal();
      if (closeBtn && typeof closeBtn.focus === 'function') closeBtn.focus();
    });
  }
  if (closeBtn && dlg) {
    closeBtn.addEventListener('click', function () {
      dlg.close();
      if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
    });
  }
  if (dlg) {
    dlg.addEventListener('cancel', function () {
      setTimeout(function () {
        if (lastTrigger && typeof lastTrigger.focus === 'function') lastTrigger.focus();
      }, 0);
    });
  }
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 离线交互式 Design System 文档站</title>
<style>
{_shared_base_css(bundle)}
{docs_css}
</style>
</head>
<body>
{cvd_svg_defs_html}
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="文档站章节导航">
      <a class="nav-link" href="#colors">01 色板与对比度</a>
      <a class="nav-link" href="#scale">02 字阶与标尺</a>
      <a class="nav-link" href="#playground">03 组件演练场</a>
      <a class="nav-link" href="#tokens-code">04 多端令牌源码</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
      <button type="button" class="btn" id="yfContrastToggle" aria-pressed="false">高对比</button>
      <select id="yfCvdSelect" class="btn cvd-select" aria-label="色觉无障碍仿真模式">
        <option value="normal">正常视觉</option>
        <option value="protanopia">红色盲 Protanopia</option>
        <option value="deuteranopia">绿色盲 Deuteranopia</option>
        <option value="tritanopia">蓝色盲 Tritanopia</option>
        <option value="achromatopsia">全色盲 Achromatopsia</option>
      </select>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="hero-docs">
    <span class="eyebrow">Style Dictionary · OKLCH · WCAG 2.1 + APCA Lc</span>
    <h1>{esc_brand} 离线交互式设计系统文档站</h1>
    <p>基于 OKLCH 感知均匀色域构建，来源色板 <strong>{esc_source}</strong>。内置浅色、深色与高对比度三态实时预览、WCAG 2.1 与 WCAG 3.0 APCA 双标准实算矩阵，以及 6 端生产令牌一键复制中心。</p>
  </section>

  <section id="colors" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">01 Color System &amp; Dual Contrast</span>
      <h2>OKLCH 品牌色板与 WCAG 2.1 + APCA 对比度矩阵</h2>
      <p>点击任意色卡即可复制对应 CSS 变量名。下表所有 WCAG 比值与 APCA Lc 感知对比度均由色板引擎实时计算。</p>
    </div>
    <h3>品牌主色阶 (Accent 50–950)</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["accent_scale"], "accent")}</div>
    <h3>品牌微染中性灰 (Neutral 50–950)</h3>
    <div class="swatch-grid">{_swatch_cards(bundle["neutral_scale"], "neutral")}</div>
    <h3>浅/深双模式 WCAG 2.1 + APCA Lc 实算矩阵</h3>
    <div class="table-wrap">
      <table class="table-wide docs-contrast-table">
        <thead>
          <tr>
            <th>语义角色</th>
            <th class="num-cell">浅色前景 / 背景</th>
            <th class="num-cell">浅色 WCAG + APCA</th>
            <th class="num-cell">深色前景 / 背景</th>
            <th class="num-cell">深色 WCAG + APCA</th>
          </tr>
        </thead>
        <tbody>
          {"".join(matrix_html_rows)}
        </tbody>
      </table>
    </div>
    <h3 style="margin-top:24px;">色觉缺陷（Brettel-Viénot CVD）语义色可分性实测</h3>
    <p class="meta-sub" style="margin-bottom:8px;">以下 4 组语义状态色与 CIE L*a*b* 色差 ΔE 均由 Brettel-Viénot 线性锥体模型实时演算，顶栏下拉框可即时切换全页仿真。</p>
    <div class="cvd-grid">{cvd_cards_html}</div>
  </section>

  <section id="scale" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">02 Typography, Spacing, Radius &amp; Elevation</span>
      <h2>1.25× 排印字阶、8px 间距标尺与层级规范</h2>
      <p>大三度比例尺保障信息层次清晰，正文锁定 16px 下限并全量启用等宽数字。</p>
    </div>
    <div class="type-stack">{"".join(type_rows)}</div>
    <h3>8px 间距标尺</h3>
    <div class="space-stack">{"".join(space_rows)}</div>
    <h3>圆角规范</h3>
    <div class="token-grid">{radius_cards}</div>
    <h3>阴影与抬升层次</h3>
    <div class="token-grid">{elev_cards}</div>
  </section>

  <section id="playground" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">03 Interactive Playground</span>
      <h2>交互组件演练场</h2>
      <p>覆盖按钮尺寸梯队、实时表单校验、无障碍开关、键盘漫游选项卡、原生模态框与响应式数据表。</p>
    </div>
    <div class="playground-grid">
      <article class="card doc-card">
        <div>
          <h3>按钮尺寸梯队与状态</h3>
          <p>支持 sm / md / lg 尺寸与主要、次级、幽灵、危险及禁用态。</p>
        </div>
        <div class="btn-row">
          <button type="button" class="btn btn-primary btn-sm">紧凑 sm</button>
          <button type="button" class="btn btn-primary">标准 md</button>
          <button type="button" class="btn btn-primary btn-lg">大号 lg</button>
        </div>
        <div class="btn-row">
          <button type="button" class="btn" id="openDocsDialog">打开模态框</button>
          <button type="button" class="btn btn-ghost">幽灵按钮</button>
          <button type="button" class="btn btn-danger">危险操作</button>
          <button type="button" class="btn" disabled>禁用状态</button>
        </div>
        <div class="doc-card-footer">
          <span class="badge badge-pass">热区 ≥ 36px</span>
          <span class="badge badge-info">原生 &lt;dialog&gt;</span>
        </div>
      </article>

      <article class="card doc-card">
        <div>
          <h3>实时校验表单与无障碍 Switch</h3>
          <p>输入版本号可即时触发 aria-invalid 状态与无障碍提示联动。</p>
        </div>
        <div>
          <label class="field-label" for="docsLiveInput">发布版本号（SemVer）</label>
          <input id="docsLiveInput" class="field-input" type="text" value="v5.9.0" aria-describedby="docsLiveFeedback">
        </div>
        <p id="docsLiveFeedback" class="field-feedback is-pass" role="status">校验通过：语义化版本号格式合法。</p>
        <div class="switch-row">
          <span class="field-label" id="docsSwitchLabel" style="margin-bottom:0;">启用 APCA 感知对比度门禁</span>
          <button type="button" class="yf-switch" id="docsPlaygroundSwitch" role="switch" aria-checked="true" aria-labelledby="docsSwitchLabel">
            <span class="yf-switch-track" aria-hidden="true"><span class="yf-switch-thumb"></span></span>
            <span class="yf-switch-text">已开启</span>
          </button>
        </div>
        <div class="doc-card-footer">
          <span class="badge badge-pass">Space / Enter 切换</span>
          <span class="badge badge-neutral">aria-describedby</span>
        </div>
      </article>
    </div>

    <article class="card" style="margin-bottom:20px;">
      <h3>键盘漫游 Tabs 选项卡</h3>
      <div id="playgroundTablist" class="doc-tablist" role="tablist" aria-label="组件演练分页">
        <button id="pg-tab-1" type="button" role="tab" class="doc-tab" aria-selected="true" aria-controls="pg-panel-1" tabindex="0">色彩规范</button>
        <button id="pg-tab-2" type="button" role="tab" class="doc-tab" aria-selected="false" aria-controls="pg-panel-2" tabindex="-1">动效降级</button>
        <button id="pg-tab-3" type="button" role="tab" class="doc-tab" aria-selected="false" aria-controls="pg-panel-3" tabindex="-1">窄屏适配</button>
      </div>
      <div id="pg-panel-1" role="tabpanel" aria-labelledby="pg-tab-1" class="doc-tabpanel">
        所有语义前景色与背景色均同时满足 WCAG 2.1 与 APCA Lc 感知对比度门禁，并支持一键高对比度覆盖。
      </div>
      <div id="pg-panel-2" role="tabpanel" aria-labelledby="pg-tab-2" class="doc-tabpanel" hidden>
        全站内置 prefers-reduced-motion 媒体查询保护，尊重系统级减弱动效偏好设置。
      </div>
      <div id="pg-panel-3" role="tabpanel" aria-labelledby="pg-tab-3" class="doc-tabpanel" hidden>
        所有网格与数据表格均使用流式容器与横向滚动保护，在 320px 极窄视口下保持零横向溢出。
      </div>
    </article>

    <article class="card">
      <h3>响应式多端交付汇总表</h3>
      <div class="table-wrap">
        <table class="table-compact">
          <thead>
            <tr>
              <th>目标平台</th>
              <th>输出文件</th>
              <th class="num-cell">标准规范</th>
              <th class="num-cell">状态</th>
            </tr>
          </thead>
          <tbody>
            <tr><td>Web CSS</td><td class="cell-nowrap"><code>tokens.css</code></td><td class="num-cell">CSS Custom Properties</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Tailwind v4</td><td class="cell-nowrap"><code>tokens.tailwind.css</code></td><td class="num-cell">@theme OKLCH</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Sass / SCSS</td><td class="cell-nowrap"><code>tokens.scss</code></td><td class="num-cell">Maps + Mixin</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Figma</td><td class="cell-nowrap"><code>figma-tokens.json</code></td><td class="num-cell">Tokens Studio</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>iOS / macOS</td><td class="cell-nowrap"><code>DesignTokens.swift</code></td><td class="num-cell">SwiftUI Color</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
            <tr><td>Android</td><td class="cell-nowrap"><code>colors.xml</code></td><td class="num-cell">Android Resources</td><td class="num-cell"><span class="badge badge-pass">就绪</span></td></tr>
          </tbody>
        </table>
      </div>
    </article>
  </section>

  <section id="tokens-code" class="ds-section">
    <div class="section-head">
      <span class="eyebrow">04 Multi-Platform Token Center</span>
      <h2>多端令牌代码浏览与一键复制中心</h2>
      <p>切换下方选项卡浏览 6 端真实落盘源码，点击右侧按钮一键复制完整内容。</p>
    </div>
    <article class="card">
      <div class="code-toolbar">
        <div id="codeTablist" class="doc-tablist" role="tablist" aria-label="多端令牌代码格式" style="margin-bottom:0;border-bottom:none;padding-bottom:0;">
          {"".join(code_tab_buttons)}
        </div>
        <div class="btn-row">
          <span id="activeTokenFileLabel" class="badge badge-neutral num">tokens.css</span>
          <span id="activeTokenLineCount" class="meta-sub num">共 {first_code_lines} 行 · 可滚动</span>
          <button type="button" class="btn btn-primary" id="copyTokenCode">一键复制代码</button>
        </div>
      </div>
      <div id="codeCopyStatus" class="status-line" role="status" aria-live="polite"></div>
      {"".join(code_tab_panels)}
    </article>
  </section>
</main>

<dialog id="docsDemoDialog" class="yf-dialog" aria-labelledby="docsDemoDialogTitle">
  <div class="dialog-head">
    <h3 id="docsDemoDialogTitle" style="margin:0;">设计系统模态框交互验证</h3>
    <button type="button" class="btn" id="closeDocsDialog">关闭</button>
  </div>
  <div class="dialog-body">
    <p>原生 &lt;dialog&gt; 通过 showModal() 挂载至顶层，支持 Esc 快捷键关闭并将焦点归还至触发按钮。</p>
  </div>
</dialog>

<footer class="site-footer">
  <div class="container">{esc_brand} · 单文件离线交互式 Design System 文档站（零 CDN · WCAG 2.1 + APCA 双标准达标）</div>
</footer>
<script>{docs_js}</script>
</body>
</html>
"""


def export_design_system_docs(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    reference_image: Path | str | None = None,
    font_style: str | None = None,
    brand_name: str = "清禾设计系统",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """导出全部多端令牌并渲染单文件离线交互式 Design System 文档站（design-system-docs.html）。"""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    ref_img = Path(reference_image) if reference_image is not None else None

    tokens_res = export_design_tokens(
        target_dir,
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        font_style=font_style,
        brand_name=brand_name,
        formats=("all",),
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
        reference_image=ref_img,
        font_style=font_style,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    matrix_rows = _build_dual_contrast_matrix(bundle)
    if accent_hex is None and ref_img is None and seed_hex is None:
        cvd_audit = palette.audit_palette_cvd(palette_name)
    else:
        cvd_audit = palette.audit_palette_cvd(
            {
                "pass": palette.format_hex(bundle["light_vars"]["--pass-fg"]),
                "warn": palette.format_hex(bundle["light_vars"]["--warn-fg"]),
                "fail": palette.format_hex(bundle["light_vars"]["--fail-fg"]),
                "info": palette.format_hex(bundle["light_vars"]["--info-fg"]),
                "accent": palette.format_hex(bundle["light_pal"]["accent"]),
            }
        )
    code_sources = {
        "css": Path(tokens_res["files"]["tokens_css"]).read_text(encoding="utf-8"),
        "tailwind": Path(tokens_res["files"]["tailwind_css"]).read_text(encoding="utf-8"),
        "scss": Path(tokens_res["files"]["tokens_scss"]).read_text(encoding="utf-8"),
        "figma": Path(tokens_res["files"]["figma_tokens_json"]).read_text(encoding="utf-8"),
        "swift": Path(tokens_res["files"]["design_tokens_swift"]).read_text(encoding="utf-8"),
        "android": Path(tokens_res["files"]["android_colors_xml"]).read_text(encoding="utf-8"),
    }
    docs_html_path = target_dir / "design-system-docs.html"
    docs_html_path.write_text(
        _render_design_system_docs_html(bundle, brand_name, code_sources, matrix_rows, cvd_audit=cvd_audit),
        encoding="utf-8",
    )

    files = dict(tokens_res["files"])
    files["design_system_docs_html"] = str(docs_html_path)
    return {
        "ok": True,
        "palette": bundle["source"],
        "brand": brand_name,
        "out_dir": str(target_dir),
        "files": files,
        "wcag_checks": bundle["wcag_checks"],
        "contrast_matrix": matrix_rows,
        "cvd_audit": cvd_audit,
    }


WEB_COMPONENT_TAGS: tuple[str, ...] = (
    "yf-button",
    "yf-badge",
    "yf-card",
    "yf-alert",
    "yf-tabs",
    "yf-dialog",
)


def _build_web_components_js(bundle: dict[str, Any]) -> str:
    """生成零框架、零外链原生 Web Components（6 个 WAI-ARIA APG Custom Elements + Shadow DOM）。"""
    lv = bundle["light_vars"]
    fb_bg = palette.nudge_away_from_tailwind(lv["--bg"])
    fb_surface = palette.nudge_away_from_tailwind(lv["--surface"])
    fb_surface_alt = palette.nudge_away_from_tailwind(lv["--surface-alt"])
    fb_fg = palette.nudge_away_from_tailwind(lv["--fg"])
    fb_fg_sec = palette.nudge_away_from_tailwind(lv["--fg-sec"])
    fb_fg_muted = palette.nudge_away_from_tailwind(lv["--fg-muted"])
    fb_border = palette.nudge_away_from_tailwind(lv["--border"])
    fb_border_strong = palette.nudge_away_from_tailwind(lv["--border-strong"])
    fb_accent = palette.nudge_away_from_tailwind(lv["--accent"])
    fb_accent_btn_bg = palette.nudge_away_from_tailwind(lv["--accent-btn-bg"])
    fb_accent_btn_fg = palette.nudge_away_from_tailwind(lv["--accent-btn-fg"])
    fb_accent_soft = palette.nudge_away_from_tailwind(lv["--accent-soft"])
    fb_accent_soft_fg = palette.nudge_away_from_tailwind(lv.get("--accent-soft-fg", lv["--accent"]))
    fb_accent_border = palette.nudge_away_from_tailwind(lv["--accent-border"])
    fb_pass_bg = palette.nudge_away_from_tailwind(lv["--pass-bg"])
    fb_pass_fg = palette.nudge_away_from_tailwind(lv["--pass-fg"])
    fb_warn_bg = palette.nudge_away_from_tailwind(lv["--warn-bg"])
    fb_warn_fg = palette.nudge_away_from_tailwind(lv["--warn-fg"])
    fb_fail_bg = palette.nudge_away_from_tailwind(lv["--fail-bg"])
    fb_fail_fg = palette.nudge_away_from_tailwind(lv["--fail-fg"])
    fb_info_bg = palette.nudge_away_from_tailwind(lv["--info-bg"])
    fb_info_fg = palette.nudge_away_from_tailwind(lv["--info-fg"])
    fb_focus = palette.nudge_away_from_tailwind(lv["--focus-ring"])

    return f"""/* Generated by yf-design ui_kit.py — 零框架原生 Web Components (Shadow DOM + WAI-ARIA APG) */
(function () {{
  'use strict';

  var REDUCED_MOTION_CSS =
    '@media (prefers-reduced-motion: reduce) {{' +
    ' *, *::before, *::after {{' +
    ' animation-duration: 0.01ms !important;' +
    ' animation-iteration-count: 1 !important;' +
    ' transition-duration: 0.01ms !important;' +
    ' scroll-behavior: auto !important;' +
    ' }}' +
    '}}';

  /* 1. <yf-button variant="primary|secondary|ghost|danger" size="sm|md|lg" disabled> */
  class YfButton extends HTMLElement {{
    static get observedAttributes() {{
      return ['variant', 'size', 'disabled', 'type', 'aria-label'];
    }}
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open', delegatesFocus: true }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: inline-block; vertical-align: middle; }}' +
        'button {{' +
        ' display: inline-flex; align-items: center; justify-content: center; gap: 8px;' +
        ' min-height: 44px; min-width: 44px; padding: 10px 18px;' +
        ' border-radius: var(--radius-md, 10px);' +
        ' border: 1px solid var(--border-strong, {fb_border_strong});' +
        ' background: var(--surface, {fb_surface});' +
        ' color: var(--fg, {fb_fg});' +
        ' font-family: var(--font-body, system-ui, sans-serif);' +
        ' font-size: 0.9375rem; font-weight: 600; line-height: 1.2;' +
        ' cursor: pointer; white-space: nowrap;' +
        ' transition: background 0.16s ease, border-color 0.16s ease, transform 0.16s ease;' +
        '}}' +
        'button:hover:not(:disabled) {{ background: var(--surface-alt, {fb_surface_alt}); }}' +
        'button:focus-visible {{ outline: 3px solid var(--focus-ring, {fb_focus}); outline-offset: 2px; }}' +
        'button.v-primary {{ background: var(--accent-btn-bg, {fb_accent_btn_bg}); color: var(--accent-btn-fg, {fb_accent_btn_fg}); border-color: var(--accent-btn-bg, {fb_accent_btn_bg}); }}' +
        'button.v-primary:hover:not(:disabled) {{ filter: brightness(0.95); background: var(--accent-btn-bg, {fb_accent_btn_bg}); }}' +
        'button.v-secondary {{ background: var(--surface, {fb_surface}); color: var(--fg, {fb_fg}); border-color: var(--border-strong, {fb_border_strong}); }}' +
        'button.v-ghost {{ background: transparent; color: var(--fg, {fb_fg}); border-color: transparent; }}' +
        'button.v-ghost:hover:not(:disabled) {{ background: var(--surface-alt, {fb_surface_alt}); }}' +
        'button.v-danger {{ background: var(--fail-bg, {fb_fail_bg}); color: var(--fail-fg, {fb_fail_fg}); border-color: var(--fail-fg, {fb_fail_fg}); }}' +
        'button.s-sm {{ min-height: 44px; padding: 8px 14px; font-size: 0.875rem; }}' +
        'button.s-md {{ min-height: 44px; padding: 10px 18px; font-size: 0.9375rem; }}' +
        'button.s-lg {{ min-height: 48px; padding: 12px 22px; font-size: 1rem; }}' +
        'button:disabled {{ background: var(--surface-alt, {fb_surface_alt}); color: var(--fg-muted, {fb_fg_muted}); border-color: var(--border, {fb_border}); cursor: not-allowed; }}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<button part="button" type="button"><slot></slot></button>';
      this._btn = this.shadowRoot.querySelector('button');
    }}
    connectedCallback() {{
      this._sync();
    }}
    attributeChangedCallback() {{
      this._sync();
    }}
    focus() {{
      if (this._btn) this._btn.focus();
    }}
    _sync() {{
      if (!this._btn) return;
      var v = (this.getAttribute('variant') || 'secondary').toLowerCase();
      if (v !== 'primary' && v !== 'secondary' && v !== 'ghost' && v !== 'danger') v = 'secondary';
      var s = (this.getAttribute('size') || 'md').toLowerCase();
      if (s !== 'sm' && s !== 'md' && s !== 'lg') s = 'md';
      this._btn.className = 'v-' + v + ' s-' + s;
      this._btn.disabled = this.hasAttribute('disabled');
      this._btn.type = this.getAttribute('type') || 'button';
      var ariaLabel = this.getAttribute('aria-label');
      if (ariaLabel) this._btn.setAttribute('aria-label', ariaLabel);
      else this._btn.removeAttribute('aria-label');
    }}
  }}

  /* 2. <yf-badge tone="neutral|accent|pass|warn|fail|info"> */
  class YfBadge extends HTMLElement {{
    static get observedAttributes() {{
      return ['tone'];
    }}
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open' }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: inline-flex; vertical-align: middle; }}' +
        'span {{' +
        ' display: inline-flex; align-items: center; gap: 6px;' +
        ' padding: 4px 11px; border-radius: var(--radius-pill, 999px);' +
        ' font-family: var(--font-body, system-ui, sans-serif);' +
        ' font-size: 0.8125rem; font-weight: 600; line-height: 1.4; white-space: nowrap;' +
        ' border: 1px solid transparent;' +
        '}}' +
        'span.t-neutral {{ background: var(--surface-alt, {fb_surface_alt}); color: var(--fg-sec, {fb_fg_sec}); border-color: var(--border, {fb_border}); }}' +
        'span.t-accent {{ background: var(--accent-soft, {fb_accent_soft}); color: var(--accent-soft-fg, {fb_accent_soft_fg}); border-color: var(--accent-border, {fb_accent_border}); }}' +
        'span.t-pass {{ background: var(--pass-bg, {fb_pass_bg}); color: var(--pass-fg, {fb_pass_fg}); }}' +
        'span.t-warn {{ background: var(--warn-bg, {fb_warn_bg}); color: var(--warn-fg, {fb_warn_fg}); }}' +
        'span.t-fail {{ background: var(--fail-bg, {fb_fail_bg}); color: var(--fail-fg, {fb_fail_fg}); }}' +
        'span.t-info {{ background: var(--info-bg, {fb_info_bg}); color: var(--info-fg, {fb_info_fg}); }}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<span part="badge" class="t-neutral"><slot></slot></span>';
      this._el = this.shadowRoot.querySelector('span');
    }}
    connectedCallback() {{
      this._sync();
    }}
    attributeChangedCallback() {{
      this._sync();
    }}
    _sync() {{
      if (!this._el) return;
      var t = (this.getAttribute('tone') || 'neutral').toLowerCase();
      if (['neutral', 'accent', 'pass', 'warn', 'fail', 'info'].indexOf(t) === -1) t = 'neutral';
      this._el.className = 't-' + t;
    }}
  }}

  /* 3. <yf-card eyebrow="..." heading="..."> */
  class YfCard extends HTMLElement {{
    static get observedAttributes() {{
      return ['eyebrow', 'heading'];
    }}
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open' }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: block; min-width: 0; }}' +
        '.card {{' +
        ' display: flex; flex-direction: column; gap: 14px; height: 100%; box-sizing: border-box;' +
        ' padding: 20px; border-radius: var(--radius-lg, 16px);' +
        ' border: 1px solid var(--border, {fb_border});' +
        ' background: var(--surface, {fb_surface});' +
        ' color: var(--fg, {fb_fg});' +
        ' box-shadow: var(--elevation-sm, none);' +
        '}}' +
        '.card-header {{ display: flex; flex-direction: column; gap: 4px; }}' +
        '.eyebrow {{ font-size: 0.75rem; font-weight: 700; letter-spacing: 0.06em; text-transform: uppercase; color: var(--accent, {fb_accent}); }}' +
        '.heading {{ font-family: var(--font-display, Georgia, serif); font-size: 1.1875rem; font-weight: 700; line-height: 1.3; color: var(--fg, {fb_fg}); }}' +
        '.card-body {{ color: var(--fg-sec, {fb_fg_sec}); font-size: 0.9375rem; line-height: 1.6; }}' +
        '.card-footer {{ margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border, {fb_border}); display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }}' +
        '.hidden {{ display: none; }}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<article class="card" part="card">' +
        '  <div class="card-header" part="header">' +
        '    <span class="eyebrow hidden" part="eyebrow"></span>' +
        '    <div class="heading hidden" part="heading"></div>' +
        '    <slot name="header"></slot>' +
        '  </div>' +
        '  <div class="card-body" part="body"><slot></slot></div>' +
        '  <div class="card-footer hidden" part="footer"><slot name="footer"></slot></div>' +
        '</article>';
      this._eyebrowEl = this.shadowRoot.querySelector('.eyebrow');
      this._headingEl = this.shadowRoot.querySelector('.heading');
      this._footerWrap = this.shadowRoot.querySelector('.card-footer');
      this._footerSlot = this.shadowRoot.querySelector('slot[name="footer"]');
      this._footerSlot.addEventListener('slotchange', () => this._syncSlots());
    }}
    connectedCallback() {{
      this._sync();
      this._syncSlots();
    }}
    attributeChangedCallback() {{
      this._sync();
    }}
    _sync() {{
      var eb = this.getAttribute('eyebrow') || '';
      var hd = this.getAttribute('heading') || '';
      this._eyebrowEl.textContent = eb;
      this._eyebrowEl.classList.toggle('hidden', !eb);
      this._headingEl.textContent = hd;
      this._headingEl.classList.toggle('hidden', !hd);
    }}
    _syncSlots() {{
      var hasFooter = this._footerSlot && this._footerSlot.assignedNodes().length > 0;
      this._footerWrap.classList.toggle('hidden', !hasFooter);
    }}
  }}

  /* 4. <yf-alert tone="info|pass|warn|fail" heading="..."> */
  class YfAlert extends HTMLElement {{
    static get observedAttributes() {{
      return ['tone', 'heading'];
    }}
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open' }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: block; min-width: 0; }}' +
        '.alert {{' +
        ' display: flex; align-items: flex-start; gap: 12px; padding: 14px 16px;' +
        ' border-radius: var(--radius-md, 10px); border: 1px solid var(--border, {fb_border});' +
        ' border-left: 4px solid var(--info-fg, {fb_info_fg});' +
        ' background: var(--info-bg, {fb_info_bg}); color: var(--info-fg, {fb_info_fg});' +
        ' font-family: var(--font-body, system-ui, sans-serif); font-size: 0.9375rem; line-height: 1.5;' +
        '}}' +
        '.alert.t-info {{ background: var(--info-bg, {fb_info_bg}); color: var(--info-fg, {fb_info_fg}); border-left-color: var(--info-fg, {fb_info_fg}); }}' +
        '.alert.t-pass {{ background: var(--pass-bg, {fb_pass_bg}); color: var(--pass-fg, {fb_pass_fg}); border-left-color: var(--pass-fg, {fb_pass_fg}); }}' +
        '.alert.t-warn {{ background: var(--warn-bg, {fb_warn_bg}); color: var(--warn-fg, {fb_warn_fg}); border-left-color: var(--warn-fg, {fb_warn_fg}); }}' +
        '.alert.t-fail {{ background: var(--fail-bg, {fb_fail_bg}); color: var(--fail-fg, {fb_fail_fg}); border-left-color: var(--fail-fg, {fb_fail_fg}); }}' +
        '.icon {{ flex: 0 0 auto; width: 20px; height: 20px; margin-top: 2px; display: inline-flex; align-items: center; justify-content: center; }}' +
        '.body {{ min-width: 0; flex: 1; }}' +
        '.title {{ font-weight: 700; margin-bottom: 2px; }}' +
        '.hidden {{ display: none; }}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<div class="alert t-info" part="alert" role="status">' +
        '  <span class="icon" part="icon" aria-hidden="true"></span>' +
        '  <div class="body" part="content">' +
        '    <div class="title hidden" part="title"></div>' +
        '    <slot></slot>' +
        '  </div>' +
        '</div>';
      this._box = this.shadowRoot.querySelector('.alert');
      this._icon = this.shadowRoot.querySelector('.icon');
      this._title = this.shadowRoot.querySelector('.title');
    }}
    connectedCallback() {{
      this._sync();
    }}
    attributeChangedCallback() {{
      this._sync();
    }}
    _sync() {{
      var t = (this.getAttribute('tone') || 'info').toLowerCase();
      if (['info', 'pass', 'warn', 'fail'].indexOf(t) === -1) t = 'info';
      this._box.className = 'alert t-' + t;
      this._box.setAttribute('role', (t === 'fail' || t === 'warn') ? 'alert' : 'status');
      var icons = {{
        info: '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="8"/><line x1="10" y1="9" x2="10" y2="14"/><circle cx="10" cy="6" r="0.8" fill="currentColor"/></svg>',
        pass: '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="8"/><path d="M6.5 10.2l2.3 2.3 4.7-5"/></svg>',
        warn: '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><path d="M10 3l7.5 13H2.5L10 3z"/><line x1="10" y1="8.5" x2="10" y2="12"/><circle cx="10" cy="14.2" r="0.7" fill="currentColor"/></svg>',
        fail: '<svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2"><circle cx="10" cy="10" r="8"/><line x1="7" y1="7" x2="13" y2="13"/><line x1="13" y1="7" x2="7" y2="13"/></svg>'
      }};
      this._icon.innerHTML = icons[t] || icons.info;
      var hd = this.getAttribute('heading') || '';
      this._title.textContent = hd;
      this._title.classList.toggle('hidden', !hd);
    }}
  }}

  /* 5. <yf-tabs>：自动从 <div slot="panel" data-label="..."> 生成 WAI-ARIA tablist，支持方向键/Home/End */
  class YfTabs extends HTMLElement {{
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open' }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: block; min-width: 0; }}' +
        '.tablist {{' +
        ' display: flex; flex-wrap: wrap; gap: 6px;' +
        ' border-bottom: 1px solid var(--border, {fb_border});' +
        ' padding-bottom: 8px; margin-bottom: 14px;' +
        '}}' +
        '.tab {{' +
        ' display: inline-flex; align-items: center; justify-content: center;' +
        ' min-height: 44px; min-width: 44px; padding: 8px 14px;' +
        ' border-radius: var(--radius-md, 10px); border: 1px solid transparent;' +
        ' background: transparent; color: var(--fg-sec, {fb_fg_sec});' +
        ' font-family: var(--font-body, system-ui, sans-serif);' +
        ' font-size: 0.9375rem; font-weight: 600; cursor: pointer;' +
        ' transition: background 0.15s ease, color 0.15s ease;' +
        '}}' +
        '.tab:hover {{ background: var(--surface-alt, {fb_surface_alt}); color: var(--fg, {fb_fg}); }}' +
        '.tab:focus-visible {{ outline: 3px solid var(--focus-ring, {fb_focus}); outline-offset: 2px; }}' +
        '.tab[aria-selected="true"] {{' +
        ' background: var(--accent-soft, {fb_accent_soft});' +
        ' color: var(--accent-soft-fg, {fb_accent_soft_fg});' +
        ' border-color: var(--accent-border, {fb_accent_border});' +
        '}}' +
        '.panels {{' +
        ' padding: 16px; border-radius: var(--radius-md, 10px);' +
        ' background: var(--surface-alt, {fb_surface_alt});' +
        ' border: 1px solid var(--border, {fb_border});' +
        ' color: var(--fg, {fb_fg});' +
        '}}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<div class="tablist" role="tablist" part="tablist"></div>' +
        '<div class="panels" part="panels"><slot name="panel"></slot></div>';
      this._tablist = this.shadowRoot.querySelector('.tablist');
      this._slot = this.shadowRoot.querySelector('slot[name="panel"]');
      this._activeIndex = 0;
      this._slot.addEventListener('slotchange', () => this._rebuild());
    }}
    connectedCallback() {{
      var label = this.getAttribute('aria-label') || '选项卡导航';
      this._tablist.setAttribute('aria-label', label);
      this._rebuild();
    }}
    get activeIndex() {{
      return this._activeIndex;
    }}
    _getPanels() {{
      var assigned = this._slot ? this._slot.assignedElements({{ flatten: true }}) : [];
      if (assigned.length > 0) return assigned;
      return Array.prototype.slice.call(this.querySelectorAll('[slot="panel"]'));
    }}
    _rebuild() {{
      var panels = this._getPanels();
      this._tablist.innerHTML = '';
      if (this._activeIndex >= panels.length) this._activeIndex = 0;
      panels.forEach((panel, idx) => {{
        var label = panel.getAttribute('data-label') || ('选项 ' + (idx + 1));
        panel.setAttribute('role', 'tabpanel');
        var btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'tab';
        btn.setAttribute('role', 'tab');
        btn.setAttribute('part', 'tab');
        btn.textContent = label;
        btn.addEventListener('click', () => this.select(idx, false));
        btn.addEventListener('keydown', (ev) => {{
          if (ev.key === 'ArrowRight') {{
            ev.preventDefault();
            this.select((idx + 1) % panels.length, true);
          }} else if (ev.key === 'ArrowLeft') {{
            ev.preventDefault();
            this.select((idx - 1 + panels.length) % panels.length, true);
          }} else if (ev.key === 'Home') {{
            ev.preventDefault();
            this.select(0, true);
          }} else if (ev.key === 'End') {{
            ev.preventDefault();
            this.select(panels.length - 1, true);
          }}
        }});
        this._tablist.appendChild(btn);
      }});
      this._applyActive(false, false);
    }}
    select(index, shouldFocus) {{
      var panels = this._getPanels();
      if (!panels.length) return;
      var next = Math.max(0, Math.min(index, panels.length - 1));
      this._activeIndex = next;
      this._applyActive(Boolean(shouldFocus), true);
    }}
    _applyActive(shouldFocus, emitEvent) {{
      var panels = this._getPanels();
      var tabs = Array.prototype.slice.call(this._tablist.querySelectorAll('[role="tab"]'));
      tabs.forEach((btn, i) => {{
        var sel = i === this._activeIndex;
        btn.setAttribute('aria-selected', sel ? 'true' : 'false');
        btn.tabIndex = sel ? 0 : -1;
      }});
      panels.forEach((panel, i) => {{
        panel.hidden = i !== this._activeIndex;
      }});
      if (shouldFocus && tabs[this._activeIndex]) {{
        tabs[this._activeIndex].focus();
      }}
      if (emitEvent && panels[this._activeIndex]) {{
        var label = panels[this._activeIndex].getAttribute('data-label') || '';
        this.dispatchEvent(new CustomEvent('yf-tab-change', {{
          bubbles: true,
          composed: true,
          detail: {{ index: this._activeIndex, label: label }}
        }}));
      }}
    }}
  }}

  /* 6. <yf-dialog heading="...">：封装原生 <dialog>，支持 .open()/.close()、Esc 关闭与焦点归还 */
  class YfDialog extends HTMLElement {{
    static get observedAttributes() {{
      return ['heading'];
    }}
    constructor() {{
      super();
      this.attachShadow({{ mode: 'open' }});
      this.shadowRoot.innerHTML =
        '<style>' +
        ':host {{ display: contents; }}' +
        'dialog {{' +
        ' max-width: min(92vw, 620px); width: 100%; padding: 0;' +
        ' border: 1px solid var(--border-strong, {fb_border_strong});' +
        ' border-radius: var(--radius-lg, 16px);' +
        ' background: var(--surface, {fb_surface}); color: var(--fg, {fb_fg});' +
        ' box-shadow: var(--elevation-lg, none);' +
        '}}' +
        'dialog::backdrop {{ background: rgba(16, 15, 14, 0.62); }}' +
        '.head {{' +
        ' display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 12px;' +
        ' padding: 16px 20px; border-bottom: 1px solid var(--border, {fb_border});' +
        '}}' +
        '.title {{ margin: 0; font-family: var(--font-display, Georgia, serif); font-size: 1.1875rem; font-weight: 700; color: var(--fg, {fb_fg}); }}' +
        '.close-btn {{' +
        ' display: inline-flex; align-items: center; justify-content: center;' +
        ' min-height: 44px; min-width: 44px; padding: 8px 16px;' +
        ' border-radius: var(--radius-md, 10px); border: 1px solid var(--border-strong, {fb_border_strong});' +
        ' background: var(--surface-alt, {fb_surface_alt}); color: var(--fg, {fb_fg});' +
        ' font-family: var(--font-body, system-ui, sans-serif); font-size: 0.9375rem; font-weight: 600;' +
        ' cursor: pointer;' +
        '}}' +
        '.close-btn:focus, .close-btn:focus-visible {{ outline: 3px solid var(--focus-ring, {fb_focus}); outline-offset: 3px; }}' +
        '.body {{ padding: 20px; max-height: 75vh; overflow-y: auto; color: var(--fg-sec, {fb_fg_sec}); line-height: 1.6; }}' +
        REDUCED_MOTION_CSS +
        '</style>' +
        '<dialog part="dialog" aria-labelledby="dlgTitle">' +
        '  <div class="head" part="header">' +
        '    <div id="dlgTitle" class="title" part="title">对话框</div>' +
        '    <button type="button" class="close-btn" part="close-button">关闭</button>' +
        '  </div>' +
        '  <div class="body" part="body"><slot></slot></div>' +
        '</dialog>';
      this._dialog = this.shadowRoot.querySelector('dialog');
      this._titleEl = this.shadowRoot.querySelector('#dlgTitle');
      this._closeBtn = this.shadowRoot.querySelector('.close-btn');
      this._lastTrigger = null;

      this._closeBtn.addEventListener('click', () => this.close());
      this._dialog.addEventListener('cancel', () => {{
        setTimeout(() => this._restoreFocus(), 0);
      }});
      this._dialog.addEventListener('close', () => {{
        this._restoreFocus();
        this.dispatchEvent(new CustomEvent('yf-dialog-close', {{ bubbles: true, composed: true }}));
      }});
    }}
    connectedCallback() {{
      this._sync();
    }}
    attributeChangedCallback() {{
      this._sync();
    }}
    _sync() {{
      if (this._titleEl) {{
        this._titleEl.textContent = this.getAttribute('heading') || '对话框';
      }}
    }}
    get isOpen() {{
      return Boolean(this._dialog && this._dialog.open);
    }}
    open() {{
      if (!this._dialog || this._dialog.open) return;
      this._lastTrigger = document.activeElement;
      if (typeof this._dialog.showModal === 'function') {{
        this._dialog.showModal();
      }} else {{
        this._dialog.setAttribute('open', '');
      }}
      if (this._closeBtn && typeof this._closeBtn.focus === 'function') {{
        this._closeBtn.focus();
      }}
      this.dispatchEvent(new CustomEvent('yf-dialog-open', {{ bubbles: true, composed: true }}));
    }}
    close() {{
      if (!this._dialog || !this._dialog.open) return;
      this._dialog.close();
      this._restoreFocus();
    }}
    _restoreFocus() {{
      var trigger = this._lastTrigger;
      this._lastTrigger = null;
      if (trigger && typeof trigger.focus === 'function') {{
        trigger.focus();
      }}
    }}
  }}

  var registry = [
    ['yf-button', YfButton],
    ['yf-badge', YfBadge],
    ['yf-card', YfCard],
    ['yf-alert', YfAlert],
    ['yf-tabs', YfTabs],
    ['yf-dialog', YfDialog]
  ];
  registry.forEach(function (entry) {{
    if (!customElements.get(entry[0])) {{
      customElements.define(entry[0], entry[1]);
    }}
  }});
}})();
"""


def _render_web_components_preview_html(
    bundle: dict[str, Any],
    brand_name: str,
    components_js: str,
) -> str:
    """渲染单文件零外链、支持 file:// 双击离线运行的 Web Components 交互演示页（wc-preview.html）。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    mark = html.escape(brand_name[:1] if brand_name else "Y")
    safe_components_js = components_js.replace("</script>", "<\\/script>")

    wc_css = """
.container {
  max-width: 1120px;
  padding: 0 20px;
}
.topbar-inner {
  max-width: 1120px;
  padding: 12px 20px;
}
.wc-hero {
  padding: 40px 0 28px;
  border-bottom: 1px solid var(--border);
}
.wc-hero h1 {
  font-size: clamp(1.75rem, 3.2vw, 2.5rem);
}
.wc-section {
  padding: 32px 0;
  border-bottom: 1px solid var(--border);
}
.wc-section:last-of-type {
  border-bottom: none;
}
.wc-section h2 {
  font-size: clamp(1.375rem, 2.2vw, 1.75rem);
}
.wc-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 20px;
}
.wc-row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  margin-bottom: 14px;
}
.wc-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.wc-status {
  margin: 12px 0 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}
@media (max-width: 780px) {
  .wc-grid-2 {
    grid-template-columns: 1fr;
  }
}
@media (max-width: 680px) {
  .topbar {
    position: static;
  }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after {
    animation-duration: 0.01ms !important;
    animation-iteration-count: 1 !important;
    transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }
}
"""

    preview_js = (
        safe_components_js
        + "\n"
        + _THEME_TOGGLE_JS
        + """
(function () {
  var openBtn = document.getElementById('openWcDialog');
  var dlg = document.getElementById('demoWcDialog');
  var statusEl = document.getElementById('wcInteractionStatus');
  if (openBtn && dlg) {
    openBtn.addEventListener('click', function () {
      dlg.open();
      if (statusEl) statusEl.textContent = '已打开原生 <yf-dialog> 模态框，可按 Esc 或点击关闭按钮归还焦点。';
    });
  }
  var tabs = document.getElementById('demoWcTabs');
  if (tabs) {
    tabs.addEventListener('yf-tab-change', function (ev) {
      var detail = ev.detail || {};
      if (statusEl) {
        statusEl.textContent = '当前激活选项卡：#' + ((detail.index || 0) + 1) + ' ' + (detail.label || '');
      }
    });
  }
})();
"""
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 零框架原生 Web Components 组件库演示</title>
<style>
{_shared_base_css(bundle)}
{wc_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="组件库演示导航">
      <a class="nav-link" href="#wc-actions">按钮与标签</a>
      <a class="nav-link" href="#wc-feedback">卡片与提示</a>
      <a class="nav-link" href="#wc-interactive">选项卡与模态框</a>
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>

<main id="top" class="container">
  <section class="wc-hero">
    <span class="eyebrow">Custom Elements · Shadow DOM · WAI-ARIA APG</span>
    <h1>{esc_brand} 零框架原生 Web Components 组件库</h1>
    <p>基于 <strong>{esc_source}</strong> OKLCH 双模式令牌构建，零外部依赖、零构建步骤，全部 6 个 Custom Elements 通过 CSS Custom Properties 自动继承宿主浅色/深色主题。</p>
  </section>

  <section id="wc-actions" class="wc-section">
    <span class="eyebrow">01 Buttons &amp; Semantic Badges</span>
    <h2>按钮梯队与语义状态胶囊</h2>
    <div class="wc-grid-2">
      <article class="card">
        <h3>&lt;yf-button&gt; 变体与尺寸</h3>
        <p>内置 44×44px 触控热区、清晰 :focus-visible 焦点环与禁用态保护。</p>
        <div class="wc-row">
          <yf-button variant="primary" size="sm">紧凑 sm</yf-button>
          <yf-button variant="primary" size="md">主要 md</yf-button>
          <yf-button variant="primary" size="lg">大号 lg</yf-button>
        </div>
        <div class="wc-row" style="margin-bottom:0;">
          <yf-button variant="secondary">次级按钮</yf-button>
          <yf-button variant="ghost">幽灵按钮</yf-button>
          <yf-button variant="danger">危险操作</yf-button>
          <yf-button variant="secondary" disabled>禁用态</yf-button>
        </div>
      </article>

      <article class="card">
        <h3>&lt;yf-badge&gt; 语义状态胶囊</h3>
        <p>覆盖 6 种语义色阶，在浅色与深色模式下均满足 WCAG AA 与 APCA Lc 对比度。</p>
        <div class="wc-row" style="margin-bottom:0;">
          <yf-badge tone="neutral">中性 Neutral</yf-badge>
          <yf-badge tone="accent">强调 Accent</yf-badge>
          <yf-badge tone="pass">通过 Pass</yf-badge>
          <yf-badge tone="warn">警告 Warn</yf-badge>
          <yf-badge tone="fail">错误 Fail</yf-badge>
          <yf-badge tone="info">信息 Info</yf-badge>
        </div>
      </article>
    </div>
  </section>

  <section id="wc-feedback" class="wc-section">
    <span class="eyebrow">02 Cards &amp; Semantic Alerts</span>
    <h2>具名插槽卡片与语义提示条</h2>
    <div class="wc-grid-2">
      <div class="wc-stack">
        <h3>&lt;yf-card&gt; 容器插槽</h3>
        <yf-card eyebrow="SHADOW DOM" heading="零构建跨框架复用卡片">
          <p style="margin:0;">支持 eyebrow / heading 属性与具名 footer 插槽，可直接嵌入任意原生 HTML、React、Vue 或静态文档站点。</p>
          <div slot="footer">
            <yf-badge tone="pass">OKLCH 令牌</yf-badge>
            <yf-badge tone="info">::part 可扩展</yf-badge>
          </div>
        </yf-card>
      </div>

      <div class="wc-stack">
        <h3>&lt;yf-alert&gt; 四态语义提示</h3>
        <yf-alert tone="info" heading="系统同步说明">令牌通过 CSS Custom Properties 实时穿透 Shadow DOM，无需重新挂载节点。</yf-alert>
        <yf-alert tone="pass" heading="无障碍审计通过">全部组件均符合 WAI-ARIA APG 键盘交互与 APCA Lc 对比度规范。</yf-alert>
        <yf-alert tone="warn" heading="窄屏布局提示">320px 视口下请保持操作区可折行，避免固定像素宽导致横向溢出。</yf-alert>
        <yf-alert tone="fail" heading="阻断告警示例">当检测到必填参数缺失时，role="alert" 将即时向读屏器播报错误。</yf-alert>
      </div>
    </div>
  </section>

  <section id="wc-interactive" class="wc-section">
    <span class="eyebrow">03 Tabs &amp; Native Dialog</span>
    <h2>键盘漫游选项卡与原生模态框</h2>
    <div class="wc-grid-2">
      <article class="card">
        <h3>&lt;yf-tabs&gt; 无障碍选项卡</h3>
        <p>支持点击切换与左右方向键 / Home / End 键盘漫游，并派发 yf-tab-change 事件。</p>
        <yf-tabs id="demoWcTabs" aria-label="组件特性切换">
          <div slot="panel" data-label="令牌继承">
            Shadow DOM 内部样式通过 var(--bg)、var(--surface) 与 var(--accent) 自动响应宿主 :root[data-theme="dark"] 切换。
          </div>
          <div slot="panel" data-label="键盘漫游">
            按下 ArrowLeft / ArrowRight 可在标签间循环切换，Home / End 分别直达首尾标签并同步焦点。
          </div>
          <div slot="panel" data-label="零构建交付">
            只需引入 tokens.css 与 yf-components.js 即可在任何现代浏览器中直接使用全部 6 个自定义标签。
          </div>
        </yf-tabs>
      </article>

      <article class="card">
        <h3>&lt;yf-dialog&gt; 原生模态框</h3>
        <p>内部封装原生 &lt;dialog&gt;，打开时自动聚焦关闭按钮并绘制 3px 焦点环，关闭或按 Esc 自动归还焦点。</p>
        <div class="wc-row">
          <yf-button id="openWcDialog" variant="primary">打开原生模态框</yf-button>
        </div>
        <p id="wcInteractionStatus" class="wc-status" role="status" aria-live="polite">当前激活选项卡：#1 令牌继承</p>
      </article>
    </div>
  </section>
</main>

<yf-dialog id="demoWcDialog" heading="原生 Web Components 模态框验证">
  <p style="margin:0;">该模态框由 &lt;yf-dialog&gt; 内部的原生 &lt;dialog&gt; 通过 showModal() 挂载至顶层。按 Esc 或点击右上角关闭按钮即可关闭并将焦点归还至触发按钮。</p>
</yf-dialog>

<footer class="site-footer">
  <div class="container">{esc_brand} · 零框架原生 Web Components 组件库（Shadow DOM · WAI-ARIA APG · 零外链离线运行）</div>
</footer>
<script>{preview_js}</script>
</body>
</html>
"""


def export_web_components(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    accent_hex: str | None = None,
    brand_name: str = "yf-design",
) -> dict[str, Any]:
    """导出零框架原生 Web Components 组件库（tokens.css、yf-components.js、wc-preview.html、wc_manifest.json）。"""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        accent_hex=accent_hex,
    )

    tokens_css_path = target_dir / "tokens.css"
    components_js_path = target_dir / "yf-components.js"
    preview_html_path = target_dir / "wc-preview.html"
    manifest_json_path = target_dir / "wc_manifest.json"

    tokens_css = _build_tokens_css(bundle)
    components_js = _build_web_components_js(bundle)
    preview_html = _render_web_components_preview_html(bundle, brand_name, components_js)

    tokens_css_path.write_text(tokens_css, encoding="utf-8")
    components_js_path.write_text(components_js, encoding="utf-8")
    preview_html_path.write_text(preview_html, encoding="utf-8")

    files_map = {
        "tokens_css": str(tokens_css_path),
        "yf_components_js": str(components_js_path),
        "wc_preview_html": str(preview_html_path),
        "wc_manifest_json": str(manifest_json_path),
    }
    manifest_payload: dict[str, Any] = {
        "ok": True,
        "brand": brand_name,
        "palette": bundle["source"],
        "components": list(WEB_COMPONENT_TAGS),
        "files": files_map,
    }
    manifest_json_path.write_text(
        json.dumps(manifest_payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_payload


def build_responsive_email(
    spec: dict[str, Any],
    out_html: Path | str,
    *,
    palette_name: str = "warm-editorial",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
) -> dict[str, Any]:
    """构建 MJML 级跨客户端安全响应式邮件 HTML（600px 主表、MSO 条件注释、内联样式、双模式深色适配与无障碍地标）。"""
    cfg = dict(spec or {})
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    lv = bundle["light_vars"]
    dv = bundle["dark_vars"]
    fonts = bundle["fonts"]
    body_font = fonts["sans"]
    display_font = fonts["display"]

    def _safe_hex(val: str) -> str:
        return palette.nudge_away_from_tailwind(val)

    l_bg = _safe_hex(lv["--bg"])
    l_card = _safe_hex(lv["--surface"])
    l_card_alt = _safe_hex(lv["--surface-alt"])
    l_ink = _safe_hex(lv["--fg"])
    l_sec = _safe_hex(lv["--fg-sec"])
    l_muted = _safe_hex(lv["--fg-muted"])
    l_border = _safe_hex(lv["--border"])
    l_border_strong = _safe_hex(lv["--border-strong"])
    l_accent = _safe_hex(lv["--accent"])
    l_accent_soft = _safe_hex(lv["--accent-soft"])
    l_accent_soft_fg = _safe_hex(lv["--accent-soft-fg"])
    l_cta_bg = _safe_hex(lv["--accent-btn-bg"])
    l_cta_fg = _safe_hex(lv["--accent-btn-fg"])
    l_focus = _safe_hex(lv["--focus-ring"])

    d_bg = _safe_hex(dv["--bg"])
    d_card = _safe_hex(dv["--surface"])
    d_card_alt = _safe_hex(dv["--surface-alt"])
    d_ink = _safe_hex(dv["--fg"])
    d_sec = _safe_hex(dv["--fg-sec"])
    d_muted = _safe_hex(dv["--fg-muted"])
    d_border = _safe_hex(dv["--border"])
    d_border_strong = _safe_hex(dv["--border-strong"])
    d_accent = _safe_hex(dv["--accent"])
    d_accent_soft = _safe_hex(dv["--accent-soft"])
    d_accent_soft_fg = _safe_hex(dv["--accent-soft-fg"])
    d_cta_bg = _safe_hex(dv["--accent-btn-bg"])
    d_cta_fg = _safe_hex(dv["--accent-btn-fg"])
    d_focus = _safe_hex(dv["--focus-ring"])

    brand = str(cfg.get("brand") or "清禾设计工坊")
    subtitle = str(cfg.get("subtitle") or "产品设计与工程通讯")
    preheader = str(cfg.get("preheader") or "本期分享流体排印体系、双极性色彩工程与跨客户端响应式邮件实践。")
    issue_badge = str(cfg.get("issue_badge") or "2026 秋季刊 · No.14")
    eyebrow = str(cfg.get("eyebrow") or "设计工程双周刊")
    title = str(cfg.get("title") or "用确定性色彩与流体排印重塑品牌数字触点")
    lead = str(
        cfg.get("lead")
        or "从单一种子色自动推导浅深双极性安全色阶，到无断点 Utopia 流体字阶与跨客户端邮件模板，让每一处触达都保持出版级清晰度与无障碍可读性。"
    )
    cta_label = str(cfg.get("cta_label") or "阅读完整工程手记")
    cta_url = str(cfg.get("cta_url") or "https://qinghe-studio.example/notes/issue-14")

    default_kpis = [
        {"label": "双模式 WCAG 达标", "value": "100%", "delta": "浅/深双极性 >= 4.5:1"},
        {"label": "首屏加载体积", "value": "18 KB", "delta": "零外链纯内联交付"},
        {"label": "流体视口覆盖", "value": "320–1440px", "delta": "平滑线性插值无断点"},
    ]
    kpis = cfg["kpis"] if "kpis" in cfg and cfg["kpis"] is not None else default_kpis

    default_features = [
        {
            "tag": "色彩工程",
            "title": "OKLCH 感知均匀与双模式校准",
            "desc": "以单一种子色自动推导微染中性灰与高对比文本前景，在深色邮件客户端下同样清晰护眼。",
        },
        {
            "tag": "流体排印",
            "title": "Utopia 无断点字阶与空间节奏",
            "desc": "以数学线性插值衔接手机窄屏与桌面宽屏，消除生硬跳变，保持舒适阅读行宽。",
        },
        {
            "tag": "跨端兼容",
            "title": "MJML 级表格骨架与 Outlook 护栏",
            "desc": "采用 presentation 布局表、全内联样式与 MSO 条件注释，主流客户端稳定呈现。",
        },
        {
            "tag": "无障碍门禁",
            "title": "APCA 对比度与触控热区双重验证",
            "desc": "确保正文 APCA 达标、主按钮触控高度不低于 44px，兼顾键盘导航与屏幕阅读器。",
        },
    ]
    features = cfg["features"] if "features" in cfg and cfg["features"] is not None else default_features

    default_quote = {
        "text": "优秀的设计系统不依赖炫技装饰，而是把可读性、对比度与跨端稳定性做成默认底线。",
        "author": "林砚 · 清禾设计系统负责人",
    }
    quote_obj = cfg["quote"] if "quote" in cfg else default_quote

    footer_note = str(
        cfg.get("footer_note")
        or "您收到此邮件是因为订阅了清禾设计工坊工程双周刊。我们每月仅发送两期精选内容。"
    )
    contact_email = str(cfg.get("contact_email") or "editorial@qinghe-studio.example")
    website = str(cfg.get("website") or "https://qinghe-studio.example")
    unsubscribe_url = str(cfg.get("unsubscribe_url") or "https://qinghe-studio.example/unsubscribe")

    esc = html.escape
    sections: list[str] = ["header", "hero"]

    # KPI 3 列网格（移动端 <= 600px 自动堆叠为单列）
    kpi_block_html = ""
    if kpis:
        sections.append("kpis")
        kpi_cells: list[str] = []
        kpi_count = len(kpis)
        cell_pct = f"{100.0 / max(1, kpi_count):.2f}%"
        for idx, item in enumerate(kpis):
            pad_l = "0" if idx == 0 else "6px"
            pad_r = "0" if idx == kpi_count - 1 else "6px"
            kpi_cells.append(
                f'<td class="email-stack" width="{cell_pct}" valign="top" '
                f'style="width:{cell_pct};padding:6px {pad_r} 6px {pad_l};vertical-align:top;box-sizing:border-box;">'
                f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border" '
                f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-radius:10px;border-collapse:separate;">'
                f'<tr><td style="padding:16px 14px;overflow-wrap:anywhere;">'
                f'<div class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_sec};margin:0 0 6px 0;">{esc(str(item.get("label", "")))}</div>'
                f'<div class="em-ink" style="font-family:{display_font};font-size:24px;line-height:1.2;font-weight:700;color:{l_ink};margin:0 0 4px 0;">{esc(str(item.get("value", "")))}</div>'
                f'<div class="em-muted" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_muted};margin:0;">{esc(str(item.get("delta", "")))}</div>'
                f'</td></tr></table></td>'
            )
        kpi_block_html = (
            f'<tr><td class="email-pad" style="padding:8px 28px 20px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 12px 0;">核心指标概览</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;">'
            f'<tr>{"".join(kpi_cells)}</tr>'
            f'</table></td></tr>'
        )

    # 特色双栏卡片（桌面 2 列并排，移动端 <= 600px 自动单列堆叠）
    features_block_html = ""
    if features:
        sections.append("features")
        feat_rows: list[str] = []
        for row_start in range(0, len(features), 2):
            pair = features[row_start : row_start + 2]
            row_cells: list[str] = []
            for col_idx, feat in enumerate(pair):
                pad_l = "0" if col_idx == 0 else "7px"
                pad_r = "7px" if (col_idx == 0 and len(pair) == 2) else "0"
                col_w = "50%" if len(pair) == 2 else "100%"
                row_cells.append(
                    f'<td class="email-stack" width="{col_w}" valign="top" '
                    f'style="width:{col_w};padding:7px {pad_r} 7px {pad_l};vertical-align:top;box-sizing:border-box;">'
                    f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border" '
                    f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-radius:10px;border-collapse:separate;">'
                    f'<tr><td style="padding:18px 16px;overflow-wrap:anywhere;">'
                    f'<span class="em-badge" style="display:inline-block;padding:4px 10px;border-radius:999px;background-color:{l_accent_soft};color:{l_accent_soft_fg};font-family:{body_font};font-size:14px;line-height:1.35;font-weight:600;margin:0 0 10px 0;">{esc(str(feat.get("tag", "专题")))}</span>'
                    f'<h3 class="em-ink" style="font-family:{display_font};font-size:18px;line-height:1.35;font-weight:700;color:{l_ink};margin:0 0 8px 0;">{esc(str(feat.get("title", "")))}</h3>'
                    f'<p class="em-sec" style="font-family:{body_font};font-size:16px;line-height:1.6;color:{l_sec};margin:0;">{esc(str(feat.get("desc", "")))}</p>'
                    f'</td></tr></table></td>'
                )
            feat_rows.append(f'<tr>{"".join(row_cells)}</tr>')
        features_block_html = (
            f'<tr><td class="email-pad" style="padding:4px 28px 20px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 10px 0;">本期精选专题</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;">'
            f'{"".join(feat_rows)}'
            f'</table></td></tr>'
        )

    # 可选引用卡
    quote_block_html = ""
    if isinstance(quote_obj, dict) and str(quote_obj.get("text") or "").strip():
        sections.append("quote")
        q_text = esc(str(quote_obj.get("text", "")))
        q_author = esc(str(quote_obj.get("author", "")))
        quote_block_html = (
            f'<tr><td class="email-pad" style="padding:4px 28px 24px 28px;">'
            f'<h2 class="em-ink" style="font-family:{display_font};font-size:20px;line-height:1.3;font-weight:700;color:{l_ink};margin:0 0 10px 0;">编者手记</h2>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card-alt em-border-accent" '
            f'style="width:100%;background-color:{l_card_alt};border:1px solid {l_border};border-left:4px solid {l_accent};border-radius:0 10px 10px 0;border-collapse:separate;">'
            f'<tr><td style="padding:18px 20px;overflow-wrap:anywhere;">'
            f'<blockquote style="margin:0;padding:0;">'
            f'<p class="em-ink" style="font-family:{display_font};font-size:17px;line-height:1.65;color:{l_ink};margin:0 0 8px 0;">“{q_text}”</p>'
            f'<p class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.5;color:{l_sec};margin:0;">— {q_author}</p>'
            f'</blockquote></td></tr></table></td></tr>'
        )

    sections.append("footer")

    # 双模式深色覆盖规则（同时兼容 @media (prefers-color-scheme: dark) 与 html[data-theme="dark"]）
    dark_rules_body = (
        f"    html, body, .em-bg {{ background-color: {d_bg} !important; color: {d_ink} !important; }}\n"
        f"    .em-card {{ background-color: {d_card} !important; border-color: {d_border} !important; }}\n"
        f"    .em-card-alt {{ background-color: {d_card_alt} !important; border-color: {d_border} !important; }}\n"
        f"    .em-border {{ border-color: {d_border} !important; }}\n"
        f"    .em-border-accent {{ border-color: {d_border} !important; border-left-color: {d_accent} !important; }}\n"
        f"    .em-ink {{ color: {d_ink} !important; }}\n"
        f"    .em-sec {{ color: {d_sec} !important; }}\n"
        f"    .em-muted {{ color: {d_muted} !important; }}\n"
        f"    .em-accent {{ color: {d_accent} !important; }}\n"
        f"    .em-badge {{ background-color: {d_accent_soft} !important; color: {d_accent_soft_fg} !important; }}\n"
        f"    .em-cta-cell {{ background-color: {d_cta_bg} !important; border-color: {d_border_strong} !important; }}\n"
        f"    .em-cta {{ background-color: {d_cta_bg} !important; color: {d_cta_fg} !important; }}\n"
        f"    .em-link {{ color: {d_accent} !important; }}\n"
        f"    a:focus-visible {{ outline: 2px solid {d_focus} !important; outline-offset: 2px !important; }}\n"
    )
    dark_attr_rules = "\n".join(
        f"    html[data-theme=\"dark\"] {line.strip()}"
        for line in dark_rules_body.strip().splitlines()
        if line.strip()
    )
    # 修正 html[data-theme="dark"] html, body 选择器避免嵌套
    dark_attr_rules = dark_attr_rules.replace(
        'html[data-theme="dark"] html, body, .em-bg',
        'html[data-theme="dark"], html[data-theme="dark"] body, html[data-theme="dark"] .em-bg',
    )

    fluid_h1 = compute_utopia_clamp(24.0, 32.0)

    rendered = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta http-equiv="X-UA-Compatible" content="IE=edge">
  <meta name="color-scheme" content="light dark">
  <meta name="supported-color-schemes" content="light dark">
  <title>{esc(brand)} — {esc(title)}</title>
  <style>
    :root {{
      color-scheme: light dark;
      supported-color-schemes: light dark;
    }}
    html, body {{
      margin: 0;
      padding: 0;
      width: 100%;
      font-size: 16px;
      line-height: 1.6;
      background-color: {l_bg};
      color: {l_ink};
      -webkit-text-size-adjust: 100%;
      -ms-text-size-adjust: 100%;
    }}
    table, td {{
      mso-table-lspace: 0pt;
      mso-table-rspace: 0pt;
      box-sizing: border-box;
    }}
    .email-container {{
      width: 100%;
      max-width: 600px;
      margin: 0 auto;
    }}
    .em-h1 {{
      font-size: {fluid_h1};
    }}
    a:focus-visible {{
      outline: 2px solid {l_focus};
      outline-offset: 2px;
      border-radius: 6px;
    }}
    @media only screen and (max-width: 600px) {{
      .email-container {{
        width: 100% !important;
        max-width: 100% !important;
      }}
      .email-outer {{
        padding: 12px 8px !important;
      }}
      .email-pad {{
        padding-left: 16px !important;
        padding-right: 16px !important;
      }}
      .email-stack {{
        display: block !important;
        width: 100% !important;
        max-width: 100% !important;
        padding-left: 0 !important;
        padding-right: 0 !important;
        box-sizing: border-box !important;
      }}
      .em-cta-table {{
        width: 100% !important;
      }}
      .em-cta {{
        display: block !important;
        width: 100% !important;
        text-align: center !important;
        box-sizing: border-box !important;
      }}
    }}
    @media (prefers-color-scheme: dark) {{
{dark_rules_body}    }}
{dark_attr_rules}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}
  </style>
  <!--[if mso]>
  <style type="text/css">
    body, table, td, p, a, h1, h2, h3 {{ font-family: Arial, 'Microsoft YaHei', sans-serif !important; }}
  </style>
  <![endif]-->
</head>
<body class="em-bg" style="margin:0;padding:0;width:100%;background-color:{l_bg};color:{l_ink};font-family:{body_font};font-size:16px;line-height:1.6;">
  <div style="display:none;max-height:0;max-width:0;overflow:hidden;opacity:0;mso-hide:all;" aria-hidden="true">{esc(preheader)}</div>
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-bg" style="width:100%;background-color:{l_bg};border-collapse:collapse;">
    <tr>
      <td align="center" class="email-outer" style="padding:24px 12px;">
        <!--[if mso]>
        <table role="presentation" align="center" width="600" cellpadding="0" cellspacing="0" border="0"><tr><td>
        <![endif]-->
        <div class="email-container" style="width:100%;max-width:600px;margin:0 auto;">
          <header>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;margin:0 0 14px 0;">
              <tr>
                <td class="email-stack" valign="middle" style="padding:4px 0;text-align:left;vertical-align:middle;overflow-wrap:anywhere;">
                  <div class="em-ink" style="font-family:{display_font};font-size:18px;line-height:1.3;font-weight:700;color:{l_ink};">{esc(brand)}</div>
                  <div class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.4;color:{l_sec};">{esc(subtitle)}</div>
                </td>
                <td class="email-stack" valign="middle" style="padding:4px 0;text-align:right;vertical-align:middle;">
                  <span class="em-badge" style="display:inline-block;padding:6px 12px;border-radius:999px;background-color:{l_accent_soft};color:{l_accent_soft_fg};font-family:{body_font};font-size:14px;line-height:1.3;font-weight:600;">{esc(issue_badge)}</span>
                </td>
              </tr>
            </table>
          </header>

          <main>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="em-card em-border" style="width:100%;background-color:{l_card};border:1px solid {l_border};border-radius:14px;border-collapse:separate;">
              <tr>
                <td class="email-pad" style="padding:28px 28px 20px 28px;overflow-wrap:anywhere;">
                  <div class="em-accent" style="font-family:{body_font};font-size:14px;line-height:1.4;font-weight:700;letter-spacing:0.04em;color:{l_accent};margin:0 0 10px 0;">{esc(eyebrow)}</div>
                  <h1 class="em-ink em-h1" style="font-family:{display_font};font-size:28px;line-height:1.25;font-weight:700;color:{l_ink};margin:0 0 14px 0;overflow-wrap:anywhere;">{esc(title)}</h1>
                  <p class="em-sec" style="font-family:{body_font};font-size:16px;line-height:1.65;color:{l_sec};margin:0 0 22px 0;overflow-wrap:anywhere;">{esc(lead)}</p>
                  <table role="presentation" cellpadding="0" cellspacing="0" border="0" class="em-cta-table" style="border-collapse:separate;">
                    <tr>
                      <td align="center" class="em-cta-cell" style="border-radius:10px;background-color:{l_cta_bg};border:1px solid {l_border_strong};">
                        <a href="{esc(cta_url)}" class="em-cta" style="display:inline-block;min-height:44px;padding:12px 26px;font-family:{body_font};font-size:16px;line-height:22px;font-weight:700;color:{l_cta_fg};background-color:{l_cta_bg};text-decoration:none;border-radius:10px;box-sizing:border-box;">{esc(cta_label)}</a>
                      </td>
                    </tr>
                  </table>
                </td>
              </tr>
{kpi_block_html}
{features_block_html}
{quote_block_html}
            </table>
          </main>

          <footer>
            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="width:100%;border-collapse:collapse;margin:16px 0 0 0;">
              <tr>
                <td class="email-pad" style="padding:12px 16px;text-align:center;overflow-wrap:anywhere;">
                  <p class="em-sec" style="font-family:{body_font};font-size:14px;line-height:1.6;color:{l_sec};margin:0 0 10px 0;">{esc(footer_note)}</p>
                  <p style="margin:0;font-family:{body_font};font-size:14px;line-height:1.6;">
                    <a href="mailto:{esc(contact_email)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;overflow-wrap:anywhere;">{esc(contact_email)}</a>
                    <a href="{esc(website)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;overflow-wrap:anywhere;">访问官网</a>
                    <a href="{esc(unsubscribe_url)}" class="em-link" style="display:inline-block;min-height:44px;line-height:24px;padding:10px 10px;color:{l_accent};text-decoration:underline;box-sizing:border-box;">管理订阅与退订</a>
                  </p>
                </td>
              </tr>
            </table>
          </footer>
        </div>
        <!--[if mso]>
        </td></tr></table>
        <![endif]-->
      </td>
    </tr>
  </table>
</body>
</html>
"""

    out_path = Path(out_html)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered, encoding="utf-8")

    return {
        "ok": True,
        "html": str(out_path),
        "palette": bundle["source"],
        "seed_hex": bundle.get("seed_hex"),
        "sections": sections,
        "bytes": len(rendered.encode("utf-8")),
        "inline_style_count": len(re.findall(r'\bstyle="[^"]+"', rendered)),
        "has_mso_guards": "<!--[if mso]>" in rendered,
    }


COMPILE_TOKEN_FORMATS: tuple[str, ...] = ("css", "tailwind", "scss", "figma", "swift", "android")
_DTCG_ALIAS_RE = re.compile(r"\{([a-zA-Z0-9_.\-/]+)\}")
_HEX_COLOR_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")


def _normalize_compile_formats(formats: tuple[str, ...] | list[str] | str | None) -> tuple[str, ...]:
    if formats is None:
        return COMPILE_TOKEN_FORMATS
    raw_items = formats.split(",") if isinstance(formats, str) else list(formats)
    cleaned = [str(item).strip().lower() for item in raw_items if str(item).strip()]
    if not cleaned or "all" in cleaned:
        return COMPILE_TOKEN_FORMATS
    invalid = [item for item in cleaned if item not in COMPILE_TOKEN_FORMATS]
    if invalid:
        raise ValueError(
            f"不支持的编译目标格式：{', '.join(invalid)}（可选：all, {', '.join(COMPILE_TOKEN_FORMATS)}）"
        )
    return tuple(fmt for fmt in COMPILE_TOKEN_FORMATS if fmt in cleaned)


def _flatten_dtcg_tree(
    node: Any,
    prefix: tuple[str, ...] = (),
    inherited_type: str = "",
    out: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    if out is None:
        out = {}
    if not isinstance(node, dict):
        return out
    cur_type = str(node.get("$type") or inherited_type or "").strip()
    if "$value" in node:
        path = ".".join(prefix)
        if path:
            raw_val = node["$value"]
            inferred = cur_type
            if not inferred:
                if isinstance(raw_val, str) and _HEX_COLOR_RE.match(raw_val.strip()):
                    inferred = "color"
                elif isinstance(raw_val, str) and re.match(r"^-?\d+(?:\.\d+)?(?:px|rem|em|%|vw|vh)$", raw_val.strip()):
                    inferred = "dimension"
                else:
                    inferred = "other"
            out[path] = {
                "path": path,
                "raw_value": raw_val,
                "type": inferred,
                "description": str(node.get("$description") or "").strip(),
            }
        return out
    for k, v in node.items():
        ks = str(k)
        if ks.startswith("$"):
            continue
        _flatten_dtcg_tree(v, prefix + (ks,), cur_type, out)
    return out


def _to_kebab(path: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "-", path).strip("-").lower()
    return re.sub(r"-{2,}", "-", s) or "token"


def _to_camel(path: str) -> str:
    parts = [p for p in re.split(r"[^a-zA-Z0-9]+", path) if p]
    if not parts:
        return "token"
    head = parts[0].lower()
    tail = "".join(p[:1].upper() + p[1:] for p in parts[1:])
    ident = head + tail
    if ident[0].isdigit():
        ident = "t" + ident
    return ident


def _to_snake_android(path: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", path).strip("_").lower()
    s = re.sub(r"_{2,}", "_", s) or "token"
    if s[0].isdigit():
        s = "t_" + s
    return s


def _normalize_hex_str(val: Any) -> str | None:
    if not isinstance(val, str):
        return None
    s = val.strip()
    m = _HEX_COLOR_RE.match(s)
    if not m:
        return None
    hx = m.group(1).upper()
    if len(hx) == 3:
        hx = "".join(c * 2 for c in hx)
    return f"#{hx}"


def _stringify_token_value(val: Any) -> str:
    if isinstance(val, str):
        return val
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, list):
        return ", ".join(str(x) for x in val)
    if isinstance(val, dict):
        if all(k in val for k in ("offsetX", "offsetY", "blur", "color")):
            spread = val.get("spread", "0px")
            return f"{val['offsetX']} {val['offsetY']} {val['blur']} {spread} {val['color']}"
        return json.dumps(val, ensure_ascii=False)
    return str(val)


def compile_dtcg_tokens(
    input_path: Path | str,
    out_dir: Path | str,
    *,
    brand_name: str = "Studio",
    formats: tuple[str, ...] | list[str] | str | None = None,
) -> dict[str, Any]:
    """Style Dictionary 级六端令牌编译器：解析 W3C DTCG JSON（含 {a.b.c} 递归别名、环路/缺失检测）并输出 6 端生产产物。"""
    in_path = Path(input_path)
    if not in_path.is_file():
        raise FileNotFoundError(f"找不到 DTCG 令牌文件：{in_path}")
    raw_doc = read_json(in_path)
    if not isinstance(raw_doc, dict):
        raise ValueError("DTCG 令牌文件顶层必须是 JSON 对象。")

    selected_formats = _normalize_compile_formats(formats)
    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)

    flat = _flatten_dtcg_tree(raw_doc)
    unresolved_refs: list[dict[str, str]] = []
    cycle_refs: list[dict[str, Any]] = []
    resolved_map: dict[str, Any] = {}
    alias_count = 0
    resolved_count = 0

    def _resolve_token(path: str, stack: list[str]) -> tuple[Any, bool]:
        if path in resolved_map:
            return resolved_map[path], True
        entry = flat[path]
        raw_val = entry["raw_value"]
        if not isinstance(raw_val, str) or "{" not in raw_val:
            resolved_map[path] = raw_val
            return raw_val, True

        stripped = raw_val.strip()
        exact_m = _DTCG_ALIAS_RE.fullmatch(stripped)
        if exact_m:
            target = exact_m.group(1)
            if target not in flat:
                unresolved_refs.append({"token": path, "ref": target})
                return raw_val, False
            if target in stack:
                cycle_refs.append({"token": path, "cycle": stack[stack.index(target):] + [target]})
                return raw_val, False
            val, ok_flag = _resolve_token(target, stack + [target])
            if ok_flag:
                resolved_map[path] = val
            return val, ok_flag

        ok_all = True

        def _repl(m: re.Match[str]) -> str:
            nonlocal ok_all
            target = m.group(1)
            if target not in flat:
                unresolved_refs.append({"token": path, "ref": target})
                ok_all = False
                return m.group(0)
            if target in stack:
                cycle_refs.append({"token": path, "cycle": stack[stack.index(target):] + [target]})
                ok_all = False
                return m.group(0)
            sub_val, sub_ok = _resolve_token(target, stack + [target])
            if not sub_ok:
                ok_all = False
                return m.group(0)
            return _stringify_token_value(sub_val)

        replaced = _DTCG_ALIAS_RE.sub(_repl, raw_val)
        if ok_all:
            resolved_map[path] = replaced
        return replaced, ok_all

    for tpath, entry in flat.items():
        raw_val = entry["raw_value"]
        has_alias = isinstance(raw_val, str) and bool(_DTCG_ALIAS_RE.search(raw_val))
        if has_alias:
            alias_count += 1
        val, ok_flag = _resolve_token(tpath, [tpath])
        entry["resolved_value"] = val
        entry["resolved_ok"] = ok_flag
        if has_alias and ok_flag:
            resolved_count += 1

    # 分类浅/深语义令牌
    base_tokens: list[tuple[str, dict[str, Any]]] = []
    light_tokens: list[tuple[str, str, dict[str, Any]]] = []
    dark_tokens: list[tuple[str, str, dict[str, Any]]] = []
    for tpath, entry in flat.items():
        parts = tpath.split(".")
        if "dark" in parts:
            sem_key = _to_kebab(".".join(p for p in parts if p != "dark"))
            dark_tokens.append((sem_key, tpath, entry))
        elif "light" in parts:
            sem_key = _to_kebab(".".join(p for p in parts if p != "light"))
            light_tokens.append((sem_key, tpath, entry))
        else:
            base_tokens.append((tpath, entry))

    # 对比度自动体检
    contrast_checks: dict[str, Any] = {}
    light_hex_by_leaf: dict[str, str] = {}
    dark_hex_by_leaf: dict[str, str] = {}
    for _, tpath, entry in light_tokens:
        hx = _normalize_hex_str(entry["resolved_value"])
        if hx and len(hx) == 7:
            light_hex_by_leaf[tpath.split(".")[-1].lower()] = hx
    for _, tpath, entry in dark_tokens:
        hx = _normalize_hex_str(entry["resolved_value"])
        if hx and len(hx) == 7:
            dark_hex_by_leaf[tpath.split(".")[-1].lower()] = hx
    if not light_hex_by_leaf:
        for tpath, entry in base_tokens:
            hx = _normalize_hex_str(entry["resolved_value"])
            if hx and len(hx) == 7:
                light_hex_by_leaf[tpath.split(".")[-1].lower()] = hx

    for mode_label, hmap in (("light", light_hex_by_leaf), ("dark", dark_hex_by_leaf)):
        for fg_k, bg_k, tag in (
            ("fg", "bg", "fg_bg"),
            ("text", "bg", "text_bg"),
            ("foreground", "background", "foreground_background"),
            ("accent-btn-fg", "accent-btn-bg", "btn"),
        ):
            if fg_k in hmap and bg_k in hmap:
                wc = palette.check_wcag_contrast(hmap[fg_k], hmap[bg_k])
                wc["apca_lc"] = round(palette.apca_contrast(hmap[fg_k], hmap[bg_k]), 2)
                contrast_checks[f"{mode_label}_{tag}"] = wc

    files_map: dict[str, str] = {}

    # 1. tokens.css
    if "css" in selected_formats:
        css_lines = [
            f"/* Generated by yf-design compile_dtcg_tokens — {brand_name} */",
            ":root {",
        ]
        emitted_root: set[str] = set()
        for tpath, entry in base_tokens:
            var_name = f"--{_to_kebab(tpath)}"
            if var_name not in emitted_root:
                css_lines.append(f"  {var_name}: {_stringify_token_value(entry['resolved_value'])};")
                emitted_root.add(var_name)
        for sem_key, tpath, entry in light_tokens:
            val_s = _stringify_token_value(entry["resolved_value"])
            for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                if var_name not in emitted_root:
                    css_lines.append(f"  {var_name}: {val_s};")
                    emitted_root.add(var_name)
        css_lines.append("}")
        if dark_tokens:
            css_lines.append("")
            css_lines.append("@media (prefers-color-scheme: dark) {")
            css_lines.append("  :root {")
            seen_dark: set[str] = set()
            for sem_key, tpath, entry in dark_tokens:
                val_s = _stringify_token_value(entry["resolved_value"])
                for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                    if var_name not in seen_dark:
                        css_lines.append(f"    {var_name}: {val_s};")
                        seen_dark.add(var_name)
            css_lines.append("  }")
            css_lines.append("}")
            css_lines.append("")
            css_lines.append('[data-theme="dark"] {')
            seen_dark_attr: set[str] = set()
            for sem_key, tpath, entry in dark_tokens:
                val_s = _stringify_token_value(entry["resolved_value"])
                for var_name in (f"--{sem_key}", f"--{_to_kebab(tpath)}"):
                    if var_name not in seen_dark_attr:
                        css_lines.append(f"  {var_name}: {val_s};")
                        seen_dark_attr.add(var_name)
            css_lines.append("}")
        css_path = out_root / "tokens.css"
        css_path.write_text("\n".join(css_lines) + "\n", encoding="utf-8")
        files_map["css"] = str(css_path)

    # 2. tailwind-v4.css
    if "tailwind" in selected_formats:
        tw_lines = [
            f"/* Generated by yf-design compile_dtcg_tokens — Tailwind v4 @theme ({brand_name}) */",
            "@theme {",
        ]
        seen_tw: set[str] = set()
        for tpath, entry in flat.items():
            val_s = _stringify_token_value(entry["resolved_value"])
            kebab = _to_kebab(tpath)
            ttype = entry["type"].lower()
            if ttype == "color" and not kebab.startswith("color-"):
                tw_var = f"--color-{kebab}"
            elif ttype == "fontfamily" and not kebab.startswith("font-"):
                tw_var = f"--font-{kebab}"
            elif ("spacing" in kebab or "space" in kebab) and not kebab.startswith("spacing-"):
                tw_var = f"--spacing-{kebab}"
            elif "radius" in kebab and not kebab.startswith("radius-"):
                tw_var = f"--radius-{kebab}"
            else:
                tw_var = f"--{kebab}"
            if tw_var not in seen_tw:
                tw_lines.append(f"  {tw_var}: {val_s};")
                seen_tw.add(tw_var)
        tw_lines.append("}")
        tw_path = out_root / "tailwind-v4.css"
        tw_path.write_text("\n".join(tw_lines) + "\n", encoding="utf-8")
        files_map["tailwind"] = str(tw_path)

    # 3. tokens.scss
    if "scss" in selected_formats:
        scss_lines = [f"// Generated by yf-design compile_dtcg_tokens — {brand_name}"]
        seen_scss: set[str] = set()
        for tpath, entry in flat.items():
            sname = f"${_to_kebab(tpath)}"
            if sname not in seen_scss:
                scss_lines.append(f"{sname}: {_stringify_token_value(entry['resolved_value'])};")
                seen_scss.add(sname)
        if light_tokens:
            scss_lines.extend(["", "$tokens-light: ("])
            for sem_key, _, entry in light_tokens:
                scss_lines.append(f"  '{sem_key}': {_stringify_token_value(entry['resolved_value'])},")
            scss_lines.append(");")
        if dark_tokens:
            scss_lines.extend(["", "$tokens-dark: ("])
            for sem_key, _, entry in dark_tokens:
                scss_lines.append(f"  '{sem_key}': {_stringify_token_value(entry['resolved_value'])},")
            scss_lines.append(");")
        scss_path = out_root / "tokens.scss"
        scss_path.write_text("\n".join(scss_lines) + "\n", encoding="utf-8")
        files_map["scss"] = str(scss_path)

    # 4. figma-variables.json
    if "figma" in selected_formats:
        has_modes = bool(light_tokens and dark_tokens)
        modes = (
            [{"modeId": "light", "name": "Light"}, {"modeId": "dark", "name": "Dark"}]
            if has_modes
            else [{"modeId": "default", "name": "Default"}]
        )
        figma_vars: list[dict[str, Any]] = []
        if has_modes:
            dark_by_sem = {sem_key: entry for sem_key, _, entry in dark_tokens}
            for sem_key, tpath, entry in light_tokens:
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                d_entry = dark_by_sem.get(sem_key)
                figma_vars.append({
                    "name": sem_key.replace("-", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {
                        "light": entry["resolved_value"],
                        "dark": d_entry["resolved_value"] if d_entry else entry["resolved_value"],
                    },
                })
            for tpath, entry in base_tokens:
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                figma_vars.append({
                    "name": tpath.replace(".", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {
                        "light": entry["resolved_value"],
                        "dark": entry["resolved_value"],
                    },
                })
        else:
            for tpath, entry in flat.items():
                ftype = "COLOR" if entry["type"].lower() == "color" else "STRING"
                figma_vars.append({
                    "name": tpath.replace(".", "/"),
                    "type": ftype,
                    "description": entry["description"],
                    "valuesByMode": {"default": entry["resolved_value"]},
                })
        figma_doc = {
            "brand": brand_name,
            "collections": [
                {
                    "name": f"{brand_name} Tokens",
                    "modes": modes,
                    "variables": figma_vars,
                }
            ],
        }
        figma_path = out_root / "figma-variables.json"
        write_json(figma_path, figma_doc)
        files_map["figma"] = str(figma_path)

    # 5. DesignTokens.swift
    if "swift" in selected_formats:
        swift_lines = [
            f"// Generated by yf-design compile_dtcg_tokens — {brand_name}",
            "import SwiftUI",
            "",
            "public enum DesignTokens {",
        ]
        seen_swift: set[str] = set()
        for tpath, entry in flat.items():
            ident = _to_camel(tpath)
            if ident in seen_swift:
                continue
            seen_swift.add(ident)
            val = entry["resolved_value"]
            hx = _normalize_hex_str(val)
            if hx and len(hx) in (7, 9):
                r = int(hx[1:3], 16) / 255.0
                g = int(hx[3:5], 16) / 255.0
                b = int(hx[5:7], 16) / 255.0
                a = int(hx[7:9], 16) / 255.0 if len(hx) == 9 else 1.0
                swift_lines.append(
                    f"    public static let {ident} = Color(red: {r:.4f}, green: {g:.4f}, blue: {b:.4f}, opacity: {a:.4f})"
                )
            elif isinstance(val, str) and re.fullmatch(r"-?\d+(?:\.\d+)?px", val.strip()):
                num = float(val.strip()[:-2])
                swift_lines.append(f"    public static let {ident}: CGFloat = {num:.2f}")
            else:
                escaped = _stringify_token_value(val).replace("\\", "\\\\").replace('"', '\\"')
                swift_lines.append(f'    public static let {ident}: String = "{escaped}"')
        swift_lines.append("}")
        swift_path = out_root / "DesignTokens.swift"
        swift_path.write_text("\n".join(swift_lines) + "\n", encoding="utf-8")
        files_map["swift"] = str(swift_path)

    # 6. colors.xml
    if "android" in selected_formats:
        xml_lines = [
            '<?xml version="1.0" encoding="utf-8"?>',
            f"<!-- Generated by yf-design compile_dtcg_tokens — {brand_name} -->",
            "<resources>",
        ]
        seen_android: set[str] = set()
        for tpath, entry in flat.items():
            hx = _normalize_hex_str(entry["resolved_value"])
            if not hx:
                continue
            aname = _to_snake_android(tpath)
            if aname in seen_android:
                continue
            seen_android.add(aname)
            xml_lines.append(f'    <color name="{aname}">{hx}</color>')
        xml_lines.append("</resources>")
        xml_path = out_root / "colors.xml"
        xml_path.write_text("\n".join(xml_lines) + "\n", encoding="utf-8")
        files_map["android"] = str(xml_path)

    manifest_path = out_root / "compile_manifest.json"
    files_map["manifest"] = str(manifest_path)
    manifest: dict[str, Any] = {
        "ok": len(unresolved_refs) == 0 and len(cycle_refs) == 0,
        "brand": brand_name,
        "source": str(in_path),
        "formats": list(selected_formats),
        "token_count": len(flat),
        "alias_count": alias_count,
        "resolved_count": resolved_count,
        "unresolved_refs": unresolved_refs,
        "cycle_refs": cycle_refs,
        "contrast_checks": contrast_checks,
        "files": files_map,
    }
    write_json(manifest_path, manifest)
    return manifest


def export_state_matrix(
    out_dir: Path | str,
    *,
    palette_name: str = "warm-editorial",
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
    brand_name: str = "Studio",
) -> dict[str, Any]:
    """Radix/shadcn 级企业 6 状态交互矩阵套件：离线双模式交互页 + React/Vue/Web Components 三端源码。"""
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed_hex,
        seed_scheme=seed_scheme,
    )
    lv = dict(bundle["light_vars"])
    dv = dict(bundle["dark_vars"])
    fonts = bundle["fonts"]

    # 确保焦点环、禁用态、语义徽章在浅/深双模式下均严格通过 WCAG 2.2 与 APCA 门禁
    for mode_vars, is_dark in ((lv, False), (dv, True)):
        for bg_k in ("--bg", "--surface"):
            mode_vars["--focus-ring"] = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(mode_vars["--focus-ring"], mode_vars[bg_k], dark_bg=is_dark, min_ratio=3.6)
            )
        mode_vars["--fg-muted"] = palette.nudge_away_from_tailwind(
            palette.ensure_contrast(mode_vars["--fg-muted"], mode_vars["--surface-alt"], dark_bg=is_dark, min_ratio=4.8)
        )
        for fg_k, bg_k in (("--pass-fg", "--pass-bg"), ("--warn-fg", "--warn-bg"), ("--fail-fg", "--fail-bg"), ("--info-fg", "--info-bg")):
            mode_vars[fg_k] = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(mode_vars[fg_k], mode_vars[bg_k], dark_bg=is_dark, min_ratio=4.8)
            )

    out_root = Path(out_dir)
    out_root.mkdir(parents=True, exist_ok=True)
    safe_brand = html.escape(brand_name)

    def _vars_css_block(vmap: dict[str, str], indent: str = "  ") -> str:
        return "\n".join(f"{indent}{k}: {v};" for k, v in vmap.items())

    state_html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{safe_brand} — 企业级 6 状态交互矩阵套件</title>
  <style>
    :root {{
      color-scheme: light dark;
      --font-display: {fonts["display"]};
      --font-body: {fonts["sans"]};
      --font-mono: {MONO_FONT_STACK};
{_vars_css_block(lv, "      ")}
    }}
    @media (prefers-color-scheme: dark) {{
      :root:not([data-theme="light"]) {{
{_vars_css_block(dv, "        ")}
      }}
    }}
    :root[data-theme="dark"] {{
{_vars_css_block(dv, "      ")}
    }}
    :root[data-theme="light"] {{
{_vars_css_block(lv, "      ")}
    }}

    *, *::before, *::after {{ box-sizing: border-box; }}
    html {{ font-size: 16px; scroll-behavior: smooth; }}
    body {{
      margin: 0;
      font-family: var(--font-body);
      font-size: 1rem;
      line-height: 1.55;
      background: var(--bg);
      color: var(--fg);
      overflow-wrap: anywhere;
    }}
    .skip-link {{
      position: fixed;
      left: 16px;
      top: -120px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      min-width: 120px;
      min-height: 44px;
      padding: 10px 16px;
      z-index: 200;
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border: 2px solid var(--accent-btn-bg);
      border-radius: 8px;
      text-decoration: none;
      font-weight: 600;
    }}
    .skip-link:focus,
    .skip-link:focus-visible {{
      top: 16px;
      outline: 3px solid var(--focus-ring);
      outline-offset: 2px;
    }}

    .site-header {{
      background: var(--surface);
      border-bottom: 1px solid var(--border);
    }}
    .header-inner {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 16px 20px;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
    }}
    .brand-mark {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      font-family: var(--font-display);
      font-size: 1.125rem;
      font-weight: 700;
      color: var(--fg);
    }}
    .brand-dot {{
      width: 12px;
      height: 12px;
      border-radius: 3px;
      background: var(--accent);
      display: inline-block;
      flex-shrink: 0;
    }}
    .header-nav {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }}
    .nav-link {{
      display: inline-flex;
      align-items: center;
      min-height: 36px;
      padding: 6px 12px;
      border-radius: 8px;
      color: var(--fg);
      text-decoration: underline;
      text-underline-offset: 3px;
      font-size: 0.9375rem;
      font-weight: 500;
    }}
    .nav-link:hover {{ background: var(--surface-alt); }}

    main {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 32px 20px 56px;
      display: flex;
      flex-direction: column;
      gap: 40px;
    }}
    .hero {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      max-width: 100%;
    }}
    h1 {{
      margin: 0;
      font-family: var(--font-display);
      font-size: clamp(1.625rem, 1.25rem + 1.35vw, 2.25rem);
      line-height: 1.2;
      text-wrap: balance;
      word-break: keep-all;
      color: var(--fg);
    }}
    h2 {{
      margin: 0 0 12px;
      font-family: var(--font-display);
      font-size: clamp(1.25rem, 1.1rem + 0.6vw, 1.625rem);
      line-height: 1.25;
      color: var(--fg);
    }}
    h3 {{
      margin: 0 0 8px;
      font-size: 1.0625rem;
      line-height: 1.35;
      color: var(--fg);
    }}
    .lead {{
      margin: 0;
      max-width: 72ch;
      color: var(--fg-sec);
      font-size: 1rem;
    }}
    .section-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 24px;
    }}
    .section-desc {{
      margin: 0 0 18px;
      color: var(--fg-sec);
      font-size: 0.9375rem;
    }}

    /* 统一焦点环（WCAG 2.2 R21） */
    a:focus-visible,
    button:focus-visible,
    input:focus-visible,
    select:focus-visible,
    textarea:focus-visible,
    [role="switch"]:focus-visible,
    [tabindex]:focus-visible {{
      outline: 3px solid var(--focus-ring);
      outline-offset: 2px;
    }}

    /* 按钮体系（全量具备 ≥1.5px solid 显式边界以兼容 forced-colors: active） */
    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 8px;
      min-height: 40px;
      min-width: 40px;
      padding: 8px 16px;
      border-radius: 8px;
      font-family: var(--font-body);
      font-size: 0.9375rem;
      font-weight: 600;
      line-height: 1.25;
      cursor: pointer;
      transition: background-color 120ms ease, border-color 120ms ease, transform 80ms ease;
    }}
    .btn-primary {{
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border: 1.5px solid var(--accent-btn-bg);
    }}
    .btn-primary:hover,
    .btn-primary.is-hover {{
      filter: brightness(0.92);
      border-color: var(--fg);
    }}
    .btn-primary:active,
    .btn-primary.is-active {{
      transform: translateY(1px);
      border-color: var(--fg);
    }}
    .btn-secondary {{
      background: var(--surface);
      color: var(--fg);
      border: 1.5px solid var(--border-strong);
    }}
    .btn-secondary:hover,
    .btn-secondary.is-hover {{
      background: var(--surface-alt);
      border-color: var(--fg);
    }}
    .btn-secondary:active,
    .btn-secondary.is-active {{
      background: var(--accent-soft);
      color: var(--accent-soft-fg);
      border-color: var(--accent);
    }}
    .btn.is-focus-preview {{
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 5px var(--focus-ring);
    }}
    .btn.is-error {{
      background: var(--fail-bg);
      color: var(--fail-fg);
      border: 1.5px solid var(--fail-fg);
    }}
    .btn.is-disabled,
    .btn:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}

    /* 表单控件 */
    .ctrl-input,
    .ctrl-select {{
      width: 100%;
      min-width: 128px;
      min-height: 40px;
      padding: 8px 12px;
      border-radius: 8px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
      font-family: var(--font-body);
      font-size: 0.9375rem;
    }}
    .ctrl-input.is-hover,
    .ctrl-select.is-hover {{
      border-color: var(--fg);
      background: var(--surface-alt);
    }}
    .ctrl-input.is-focus-preview,
    .ctrl-select.is-focus-preview {{
      border-color: var(--focus-ring);
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 4px var(--focus-ring);
    }}
    .ctrl-input.is-active,
    .ctrl-select.is-active {{
      border-color: var(--accent);
      background: var(--accent-soft);
      color: var(--accent-soft-fg);
    }}
    .ctrl-input.is-error,
    .ctrl-select.is-error,
    .ctrl-input[aria-invalid="true"] {{
      border-color: var(--fail-fg);
      background: var(--fail-bg);
      color: var(--fail-fg);
    }}
    .ctrl-input:disabled,
    .ctrl-select:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}

    /* 开关控件 */
    .switch-btn {{
      display: inline-flex;
      align-items: center;
      gap: 8px;
      min-height: 36px;
      min-width: 72px;
      padding: 4px 10px;
      border-radius: 999px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface-alt);
      color: var(--fg);
      font-size: 0.875rem;
      font-weight: 600;
      cursor: pointer;
    }}
    .switch-btn[aria-checked="true"] {{
      background: var(--accent-btn-bg);
      color: var(--accent-btn-fg);
      border-color: var(--accent-btn-bg);
      flex-direction: row-reverse;
    }}
    .switch-btn.is-hover {{ border-color: var(--fg); }}
    .switch-btn.is-focus-preview {{
      box-shadow: 0 0 0 2px var(--surface), 0 0 0 5px var(--focus-ring);
    }}
    .switch-btn.is-error {{
      background: var(--fail-bg);
      color: var(--fail-fg);
      border-color: var(--fail-fg);
    }}
    .switch-btn:disabled {{
      background: var(--surface-alt);
      color: var(--fg-muted);
      border: 1.5px dashed var(--border-strong);
      cursor: not-allowed;
    }}
    .switch-knob {{
      width: 14px;
      height: 14px;
      border-radius: 50%;
      background: currentColor;
      border: 2px solid currentColor;
      display: inline-block;
      flex-shrink: 0;
    }}

    /* 表格横向滚动防 320px / 200% 缩放溢出 */
    .table-scroll {{
      width: 100%;
      max-width: 100%;
      overflow-x: auto;
      -webkit-overflow-scrolling: touch;
      border: 1px solid var(--border);
      border-radius: 10px;
      background:
        linear-gradient(to right, var(--surface) 24%, transparent),
        linear-gradient(to left, var(--surface) 24%, transparent) 100% 0,
        radial-gradient(farthest-side at 0 50%, rgba(24, 28, 32, 0.14), transparent),
        radial-gradient(farthest-side at 100% 50%, rgba(24, 28, 32, 0.14), transparent) 100% 50%;
      background-repeat: no-repeat;
      background-size: 36px 100%, 36px 100%, 12px 100%, 12px 100%;
      background-attachment: local, local, scroll, scroll;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      min-width: 720px;
      background: transparent;
    }}
    table.matrix-table {{
      min-width: 980px;
    }}
    table.matrix-table th:first-child {{
      min-width: 112px;
      white-space: nowrap;
    }}
    th, td {{
      padding: 12px 14px;
      border-bottom: 1px solid var(--border);
      text-align: left;
      vertical-align: middle;
      font-size: 0.9375rem;
    }}
    th {{
      background: var(--surface-alt);
      color: var(--fg);
      font-weight: 700;
    }}
    tbody tr:last-child td {{ border-bottom: 0; }}

    .toolbar {{
      display: flex;
      flex-wrap: wrap;
      align-items: flex-end;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 14px;
    }}
    .field-group {{
      display: flex;
      flex-direction: column;
      gap: 6px;
      min-width: 0;
      flex: 1 1 220px;
    }}
    .field-label {{
      font-size: 0.9375rem;
      font-weight: 600;
      color: var(--fg);
    }}
    .field-help {{
      font-size: 0.875rem;
      color: var(--fg-sec);
      margin: 0;
    }}
    .field-error {{
      font-size: 0.875rem;
      color: var(--fail-fg);
      font-weight: 600;
      margin: 0;
    }}
    .sort-btn {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      min-height: 36px;
      padding: 4px 10px;
      border-radius: 6px;
      border: 1.5px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
      font-weight: 700;
      font-size: 0.875rem;
      cursor: pointer;
    }}
    .badge {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 999px;
      font-size: 0.875rem;
      font-weight: 600;
      border: 1px solid currentColor;
      white-space: nowrap;
    }}
    .badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
    .badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
    .badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}

    .form-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
      gap: 16px;
      margin-bottom: 16px;
    }}
    .action-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 12px;
      align-items: center;
    }}
    .toast-region {{
      margin-top: 16px;
      padding: 12px 16px;
      border-radius: 10px;
      border: 1.5px solid var(--info-fg);
      background: var(--info-bg);
      color: var(--info-fg);
      font-size: 0.9375rem;
      font-weight: 600;
    }}
    .toast-region[hidden] {{ display: none; }}

    dialog.yf-dialog {{
      max-width: min(520px, calc(100vw - 32px));
      width: 100%;
      padding: 24px;
      border-radius: 14px;
      border: 2px solid var(--border-strong);
      background: var(--surface);
      color: var(--fg);
    }}
    dialog.yf-dialog::backdrop {{
      background: rgba(15, 18, 20, 0.56);
    }}
    .dialog-actions {{
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 10px;
      margin-top: 20px;
    }}

    footer {{
      max-width: 1200px;
      margin: 0 auto;
      padding: 20px;
      border-top: 1px solid var(--border);
      color: var(--fg-sec);
      font-size: 0.875rem;
    }}

    @media (forced-colors: active) {{
      .btn, .ctrl-input, .ctrl-select, .switch-btn, .sort-btn, .badge {{
        border: 1.5px solid ButtonText;
      }}
      :focus-visible {{
        outline: 3px solid Highlight;
      }}
    }}
    @media (prefers-reduced-motion: reduce) {{
      *, *::before, *::after {{
        animation-duration: 0.01ms !important;
        transition-duration: 0.01ms !important;
        scroll-behavior: auto !important;
      }}
    }}
  </style>
</head>
<body>
  <a class="skip-link" href="#main-content">跳至主要内容</a>

  <header class="site-header">
    <div class="header-inner">
      <div class="brand-mark">
        <span class="brand-dot" aria-hidden="true"></span>
        <span>{safe_brand}</span>
      </div>
      <nav class="header-nav" aria-label="主导航">
        <a class="nav-link" href="#sec-matrix">6 状态矩阵</a>
        <a class="nav-link" href="#sec-table">数据表格</a>
        <a class="nav-link" href="#sec-form">校验表单与弹窗</a>
        <button type="button" id="theme-toggle" class="btn btn-secondary" aria-pressed="false">切换深浅模式</button>
      </nav>
    </div>
  </header>

  <main id="main-content">
    <section class="hero" aria-label="套件概览">
      <h1>{safe_brand} 企业级 6 状态交互矩阵套件</h1>
      <p class="lead">基于 OKLCH 双模式令牌与 WCAG 2.2 焦点规范构建，覆盖 6 态交互矩阵、可排序筛选数据表、表单校验、实时 Toast 与无障碍模态框。</p>
    </section>

    <section id="sec-matrix" class="section-card">
      <h2>1. 六状态交互矩阵（Default / Hover / Focus-Visible / Active / Error / Disabled）</h2>
      <p class="section-desc">全部控件显式声明 1.5px 边框与高对比度焦点环，在浅色、深色及 Windows 强制高对比度（forced-colors: active）下均保持清晰边界。</p>
      <div class="table-scroll">
        <table class="matrix-table">
          <thead>
            <tr>
              <th scope="col">控件类型</th>
              <th scope="col">Default</th>
              <th scope="col">Hover</th>
              <th scope="col">Focus-Visible</th>
              <th scope="col">Active</th>
              <th scope="col">Error</th>
              <th scope="col">Disabled</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">主按钮</th>
              <td><button type="button" class="btn btn-primary">提交审核</button></td>
              <td><button type="button" class="btn btn-primary is-hover">悬停提交</button></td>
              <td><button type="button" class="btn btn-primary is-focus-preview">焦点提交</button></td>
              <td><button type="button" class="btn btn-primary is-active">按下提交</button></td>
              <td><button type="button" class="btn is-error">重试提交</button></td>
              <td><button type="button" class="btn is-disabled" disabled>已禁用</button></td>
            </tr>
            <tr>
              <th scope="row">次按钮</th>
              <td><button type="button" class="btn btn-secondary">导出清单</button></td>
              <td><button type="button" class="btn btn-secondary is-hover">悬停导出</button></td>
              <td><button type="button" class="btn btn-secondary is-focus-preview">焦点导出</button></td>
              <td><button type="button" class="btn btn-secondary is-active">按下导出</button></td>
              <td><button type="button" class="btn is-error">撤销异常</button></td>
              <td><button type="button" class="btn is-disabled" disabled>不可用</button></td>
            </tr>
            <tr>
              <th scope="row">文本输入框</th>
              <td><input type="text" class="ctrl-input" aria-label="默认文本输入框" value="令牌规范" /></td>
              <td><input type="text" class="ctrl-input is-hover" aria-label="悬停文本输入框" value="悬停态" /></td>
              <td><input type="text" class="ctrl-input is-focus-preview" aria-label="焦点文本输入框" value="聚焦态" /></td>
              <td><input type="text" class="ctrl-input is-active" aria-label="激活文本输入框" value="输入中" /></td>
              <td><input type="text" class="ctrl-input is-error" aria-label="错误文本输入框" aria-invalid="true" value="格式无效" /></td>
              <td><input type="text" class="ctrl-input" aria-label="禁用文本输入框" value="只读锁定" disabled /></td>
            </tr>
            <tr>
              <th scope="row">选择器</th>
              <td>
                <select class="ctrl-select" aria-label="默认选择器">
                  <option>OKLCH 浅色</option>
                  <option>OKLCH 深色</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-hover" aria-label="悬停选择器">
                  <option>悬停选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-focus-preview" aria-label="焦点选择器">
                  <option>聚焦选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-active" aria-label="激活选择器">
                  <option>展开选项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select is-error" aria-label="错误选择器" aria-invalid="true">
                  <option>未匹配项</option>
                </select>
              </td>
              <td>
                <select class="ctrl-select" aria-label="禁用选择器" disabled>
                  <option>锁定选项</option>
                </select>
              </td>
            </tr>
            <tr>
              <th scope="row">开关控件</th>
              <td><button type="button" class="switch-btn" role="switch" aria-checked="false" aria-label="默认开关"><span class="switch-knob" aria-hidden="true"></span><span>关闭</span></button></td>
              <td><button type="button" class="switch-btn is-hover" role="switch" aria-checked="true" aria-label="悬停开关"><span class="switch-knob" aria-hidden="true"></span><span>开启</span></button></td>
              <td><button type="button" class="switch-btn is-focus-preview" role="switch" aria-checked="true" aria-label="焦点开关"><span class="switch-knob" aria-hidden="true"></span><span>聚焦</span></button></td>
              <td><button type="button" class="switch-btn is-active" role="switch" aria-checked="true" aria-label="激活开关"><span class="switch-knob" aria-hidden="true"></span><span>切换</span></button></td>
              <td><button type="button" class="switch-btn is-error" role="switch" aria-checked="false" aria-label="错误开关"><span class="switch-knob" aria-hidden="true"></span><span>异常</span></button></td>
              <td><button type="button" class="switch-btn" role="switch" aria-checked="false" aria-label="禁用开关" disabled><span class="switch-knob" aria-hidden="true"></span><span>禁用</span></button></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="sec-table" class="section-card">
      <h2>2. 企业级无障碍数据表格（列排序 + 实时筛选 + 双通道状态徽章）</h2>
      <p class="section-desc">支持列标题键盘排序（aria-sort）、关键字即时筛选与图标加文字双通道状态编码，320px 窄屏自动容器内横向滚动。</p>
      <div class="toolbar">
        <div class="field-group">
          <label class="field-label" for="table-filter">按模块、负责人或状态筛选</label>
          <input id="table-filter" type="search" class="ctrl-input" placeholder="输入关键字，例如：林知行、通过、令牌" />
        </div>
        <p id="table-count" class="field-help" role="status" aria-live="polite">当前显示 4 条记录</p>
      </div>
      <div class="table-scroll">
        <table id="enterprise-table">
          <thead>
            <tr>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="0">模块名称 ↕</button></th>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="1">负责人 ↕</button></th>
              <th scope="col" aria-sort="none"><button type="button" class="sort-btn" data-col="2">对比度分值 ↕</button></th>
              <th scope="col">门禁状态</th>
            </tr>
          </thead>
          <tbody id="enterprise-tbody">
            <tr data-score="98">
              <td>DTCG 多端编译器</td>
              <td>林知行</td>
              <td>98</td>
              <td><span class="badge badge-pass"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>通过</span></td>
            </tr>
            <tr data-score="84">
              <td>键盘焦点审计器</td>
              <td>周明远</td>
              <td>84</td>
              <td><span class="badge badge-warn"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M8 3v6M8 12.2v.6" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>待复核</span></td>
            </tr>
            <tr data-score="94">
              <td>高对比度边框套件</td>
              <td>陈嘉禾</td>
              <td>94</td>
              <td><span class="badge badge-pass"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3 8.5L6.5 12L13 4.5" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>通过</span></td>
            </tr>
            <tr data-score="62">
              <td>旧版弹层兼容层</td>
              <td>沈清源</td>
              <td>62</td>
              <td><span class="badge badge-fail"><svg width="14" height="14" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg>阻断</span></td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section id="sec-form" class="section-card">
      <h2>3. 企业级校验表单、实时 Toast 与无障碍 Modal Dialog</h2>
      <p class="section-desc">完整绑定 label、aria-invalid 与 aria-describedby，支持表单校验反馈、role="status" 实时通知以及 ESC 关闭并返还焦点的原生对话框。</p>
      <form id="release-form" novalidate>
        <div class="form-grid">
          <div class="field-group">
            <label class="field-label" for="project-name">发布项目名称 <span aria-hidden="true">*</span></label>
            <input id="project-name" name="projectName" type="text" class="ctrl-input" required aria-invalid="false" aria-describedby="project-name-help project-name-err" placeholder="例如：星屿设计系统 v5.21" />
            <p id="project-name-help" class="field-help">必填，至少 2 个字符，提交时自动校验并播报反馈。</p>
            <p id="project-name-err" class="field-error" hidden>请填写至少 2 个字符的项目名称。</p>
          </div>
          <div class="field-group">
            <label class="field-label" for="owner-email">审阅通知邮箱 <span aria-hidden="true">*</span></label>
            <input id="owner-email" name="ownerEmail" type="email" class="ctrl-input" required aria-invalid="false" aria-describedby="owner-email-help owner-email-err" placeholder="design-ops@studio.example" />
            <p id="owner-email-help" class="field-help">必填，用于接收 WCAG 2.2 焦点与令牌变更通知。</p>
            <p id="owner-email-err" class="field-error" hidden>请输入有效的电子邮箱地址。</p>
          </div>
        </div>
        <div class="action-row">
          <button type="submit" class="btn btn-primary">校验并发布通知</button>
          <button type="button" id="open-dialog-btn" class="btn btn-secondary">打开审阅确认弹窗</button>
        </div>
      </form>
      <div id="live-toast" class="toast-region" role="status" aria-live="polite" hidden></div>
    </section>
  </main>

  <dialog id="review-dialog" class="yf-dialog" aria-labelledby="dialog-title" aria-describedby="dialog-desc">
    <h3 id="dialog-title">确认归档本次状态矩阵快照</h3>
    <p id="dialog-desc" class="field-help">归档后将锁定当前 OKLCH 浅/深令牌映射与 WCAG 2.2 焦点审计结果。按 ESC 或点击取消即可关闭并将焦点返还至触发按钮。</p>
    <div class="dialog-actions">
      <button type="button" id="dialog-cancel-btn" class="btn btn-secondary">取消</button>
      <button type="button" id="dialog-confirm-btn" class="btn btn-primary">确认归档</button>
    </div>
  </dialog>

  <footer>
    <p>{safe_brand} · OKLCH 双模式无障碍状态矩阵（WCAG 2.2 R01–R23 门禁内置）</p>
  </footer>

  <script>
    (function () {{
      const root = document.documentElement;
      const themeBtn = document.getElementById('theme-toggle');
      if (themeBtn) {{
        themeBtn.addEventListener('click', () => {{
          const isDark = root.getAttribute('data-theme') === 'dark';
          root.setAttribute('data-theme', isDark ? 'light' : 'dark');
          themeBtn.setAttribute('aria-pressed', String(!isDark));
        }});
      }}

      document.querySelectorAll('.switch-btn').forEach((sw) => {{
        if (sw.disabled) return;
        sw.addEventListener('click', () => {{
          const next = sw.getAttribute('aria-checked') !== 'true';
          sw.setAttribute('aria-checked', String(next));
          const spans = sw.querySelectorAll('span');
          if (spans.length > 1) spans[1].textContent = next ? '开启' : '关闭';
        }});
      }});

      const filterInput = document.getElementById('table-filter');
      const tbody = document.getElementById('enterprise-tbody');
      const countEl = document.getElementById('table-count');
      const updateCount = () => {{
        if (!tbody || !countEl) return;
        const visible = Array.from(tbody.querySelectorAll('tr')).filter((r) => !r.hidden).length;
        countEl.textContent = `当前显示 ${{visible}} 条记录`;
      }};
      if (filterInput && tbody) {{
        filterInput.addEventListener('input', () => {{
          const q = filterInput.value.trim().toLowerCase();
          Array.from(tbody.querySelectorAll('tr')).forEach((row) => {{
            row.hidden = q.length > 0 && !row.innerText.toLowerCase().includes(q);
          }});
          updateCount();
        }});
      }}

      document.querySelectorAll('.sort-btn').forEach((btn) => {{
        btn.addEventListener('click', () => {{
          const colIdx = parseInt(btn.getAttribute('data-col') || '0', 10);
          const th = btn.closest('th');
          if (!th || !tbody) return;
          const current = th.getAttribute('aria-sort') || 'none';
          const next = current === 'ascending' ? 'descending' : 'ascending';
          document.querySelectorAll('#enterprise-table th[aria-sort]').forEach((h) => h.setAttribute('aria-sort', 'none'));
          th.setAttribute('aria-sort', next);
          const rows = Array.from(tbody.querySelectorAll('tr'));
          rows.sort((a, b) => {{
            const av = (a.children[colIdx]?.innerText || '').trim();
            const bv = (b.children[colIdx]?.innerText || '').trim();
            const an = Number(av);
            const bn = Number(bv);
            const cmp = (!Number.isNaN(an) && !Number.isNaN(bn)) ? (an - bn) : av.localeCompare(bv, 'zh-CN');
            return next === 'ascending' ? cmp : -cmp;
          }});
          rows.forEach((r) => tbody.appendChild(r));
        }});
      }});

      const toast = document.getElementById('live-toast');
      const showToast = (msg) => {{
        if (!toast) return;
        toast.textContent = msg;
        toast.hidden = false;
      }};

      const form = document.getElementById('release-form');
      const nameInput = document.getElementById('project-name');
      const emailInput = document.getElementById('owner-email');
      const nameErr = document.getElementById('project-name-err');
      const emailErr = document.getElementById('owner-email-err');
      if (form && nameInput && emailInput && nameErr && emailErr) {{
        form.addEventListener('submit', (e) => {{
          e.preventDefault();
          const nameOk = nameInput.value.trim().length >= 2;
          const emailOk = /^[^\\s@]+@[^\\s@]+\\.[^\\s@]+$/.test(emailInput.value.trim());
          nameInput.setAttribute('aria-invalid', String(!nameOk));
          nameErr.hidden = nameOk;
          emailInput.setAttribute('aria-invalid', String(!emailOk));
          emailErr.hidden = emailOk;
          if (nameOk && emailOk) {{
            showToast(`已通过校验：项目「${{nameInput.value.trim()}}」发布通知已排入队列。`);
          }} else {{
            showToast('表单存在校验未通过项，请根据提示修正后再提交。');
          }}
        }});
      }}

      const dialog = document.getElementById('review-dialog');
      const openBtn = document.getElementById('open-dialog-btn');
      const cancelBtn = document.getElementById('dialog-cancel-btn');
      const confirmBtn = document.getElementById('dialog-confirm-btn');
      let lastTrigger = null;
      const closeDialog = (confirmed) => {{
        if (!dialog) return;
        if (typeof dialog.close === 'function' && dialog.open) {{
          dialog.close();
        }} else {{
          dialog.removeAttribute('open');
        }}
        if (confirmed) showToast('状态矩阵快照已完成归档确认。');
        if (lastTrigger && typeof lastTrigger.focus === 'function') {{
          lastTrigger.focus();
        }}
      }};
      if (openBtn && dialog) {{
        openBtn.addEventListener('click', () => {{
          lastTrigger = openBtn;
          if (typeof dialog.showModal === 'function') {{
            dialog.showModal();
          }} else {{
            dialog.setAttribute('open', '');
          }}
        }});
        dialog.addEventListener('cancel', (e) => {{
          e.preventDefault();
          closeDialog(false);
        }});
      }}
      if (cancelBtn) cancelBtn.addEventListener('click', () => closeDialog(false));
      if (confirmBtn) confirmBtn.addEventListener('click', () => closeDialog(true));
    }})();
  </script>
</body>
</html>
"""

    tsx_code = f"""// Generated by yf-design export_state_matrix — {brand_name} (React + TypeScript)
import React, {{ useMemo, useRef, useState }} from 'react';

export type ControlVisualState = 'default' | 'hover' | 'focus-visible' | 'active' | 'error' | 'disabled';

export interface EnterpriseButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {{
  variant?: 'primary' | 'secondary';
  visualState?: ControlVisualState;
}}

export const EnterpriseButton: React.FC<EnterpriseButtonProps> = ({{
  variant = 'primary',
  visualState = 'default',
  disabled,
  className = '',
  children,
  ...rest
}}) => {{
  const isDisabled = Boolean(disabled || visualState === 'disabled');
  return (
    <button
      type={{rest.type ?? 'button'}}
      disabled={{isDisabled}}
      data-state={{visualState}}
      className={{`yf-btn yf-btn-${{variant}} ${{className}}`.trim()}}
      style={{{{
        minHeight: 40,
        padding: '8px 16px',
        borderRadius: 8,
        border: '1.5px solid var(--border-strong)',
        background: variant === 'primary' ? 'var(--accent-btn-bg)' : 'var(--surface)',
        color: variant === 'primary' ? 'var(--accent-btn-fg)' : 'var(--fg)',
        cursor: isDisabled ? 'not-allowed' : 'pointer',
      }}}}
      {{...rest}}
    >
      {{children}}
    </button>
  );
}};

export interface DataTableRow {{
  id: string;
  module: string;
  owner: string;
  score: number;
  status: 'pass' | 'warn' | 'fail';
}}

export const EnterpriseDataTable: React.FC<{{ rows: DataTableRow[] }}> = ({{ rows }}) => {{
  const [query, setQuery] = useState('');
  const [sortDir, setSortDir] = useState<'none' | 'ascending' | 'descending'>('none');

  const filtered = useMemo(() => {{
    const q = query.trim().toLowerCase();
    const list = q
      ? rows.filter((r) => `${{r.module}} ${{r.owner}} ${{r.status}}`.toLowerCase().includes(q))
      : rows.slice();
    if (sortDir === 'ascending') list.sort((a, b) => a.score - b.score);
    if (sortDir === 'descending') list.sort((a, b) => b.score - a.score);
    return list;
  }}, [rows, query, sortDir]);

  const toggleSort = () =>
    setSortDir((prev) => (prev === 'ascending' ? 'descending' : 'ascending'));

  return (
    <div>
      <label htmlFor="yf-tsx-filter">筛选记录</label>
      <input
        id="yf-tsx-filter"
        type="search"
        value={{query}}
        onChange={{(e) => setQuery(e.target.value)}}
      />
      <div style={{{{ overflowX: 'auto', width: '100%' }}}}>
        <table>
          <thead>
            <tr>
              <th scope="col">模块名称</th>
              <th scope="col">负责人</th>
              <th scope="col" aria-sort={{sortDir}}>
                <button type="button" onClick={{toggleSort}}>对比度分值</button>
              </th>
              <th scope="col">状态</th>
            </tr>
          </thead>
          <tbody>
            {{filtered.map((row) => (
              <tr key={{row.id}}>
                <td>{{row.module}}</td>
                <td>{{row.owner}}</td>
                <td>{{row.score}}</td>
                <td>{{row.status}}</td>
              </tr>
            ))}}
          </tbody>
        </table>
      </div>
    </div>
  );
}};

export const EnterpriseDialog: React.FC<{{
  title: string;
  description: string;
  triggerLabel?: string;
}}> = ({{ title, description, triggerLabel = '打开审阅弹窗' }}) => {{
  const dialogRef = useRef<HTMLDialogElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const [toast, setToast] = useState('');

  const closeDialog = (confirmed: boolean) => {{
    dialogRef.current?.close();
    if (confirmed) setToast('已完成归档确认');
    triggerRef.current?.focus();
  }};

  return (
    <div>
      <button ref={{triggerRef}} type="button" onClick={{() => dialogRef.current?.showModal()}}>
        {{triggerLabel}}
      </button>
      <dialog ref={{dialogRef}} aria-label={{title}}>
        <h3>{{title}}</h3>
        <p>{{description}}</p>
        <button type="button" onClick={{() => closeDialog(false)}}>取消</button>
        <button type="button" onClick={{() => closeDialog(true)}}>确认</button>
      </dialog>
      {{toast && <div role="status" aria-live="polite">{{toast}}</div>}}
    </div>
  );
}};
"""

    vue_code = f"""<!-- Generated by yf-design export_state_matrix — {brand_name} (Vue 3 SFC) -->
<script setup lang="ts">
import {{ computed, ref }} from 'vue';

export interface StateRow {{
  id: string;
  module: string;
  owner: string;
  score: number;
  status: 'pass' | 'warn' | 'fail';
}}

const props = defineProps<{{ rows: StateRow[] }}>();
const query = ref('');
const sortDir = ref<'none' | 'ascending' | 'descending'>('none');
const toastMessage = ref('');
const dialogRef = ref<HTMLDialogElement | null>(null);
const triggerRef = ref<HTMLButtonElement | null>(null);

const visibleRows = computed(() => {{
  const q = query.value.trim().toLowerCase();
  const list = q
    ? props.rows.filter((r) => `${{r.module}} ${{r.owner}} ${{r.status}}`.toLowerCase().includes(q))
    : [...props.rows];
  if (sortDir.value === 'ascending') list.sort((a, b) => a.score - b.score);
  if (sortDir.value === 'descending') list.sort((a, b) => b.score - a.score);
  return list;
}});

function toggleSort() {{
  sortDir.value = sortDir.value === 'ascending' ? 'descending' : 'ascending';
}}

function openDialog() {{
  dialogRef.value?.showModal();
}}

function closeDialog(confirmed: boolean) {{
  dialogRef.value?.close();
  if (confirmed) toastMessage.value = '状态矩阵快照已确认归档';
  triggerRef.value?.focus();
}}
</script>

<template>
  <section class="yf-vue-states">
    <label for="yf-vue-filter">筛选记录</label>
    <input id="yf-vue-filter" v-model="query" type="search" class="yf-input" />
    <div class="yf-table-scroll">
      <table>
        <thead>
          <tr>
            <th scope="col">模块名称</th>
            <th scope="col">负责人</th>
            <th scope="col" :aria-sort="sortDir">
              <button type="button" class="yf-btn" @click="toggleSort">对比度分值</button>
            </th>
            <th scope="col">状态</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="row in visibleRows" :key="row.id">
            <td>{{{{ row.module }}}}</td>
            <td>{{{{ row.owner }}}}</td>
            <td>{{{{ row.score }}}}</td>
            <td>{{{{ row.status }}}}</td>
          </tr>
        </tbody>
      </table>
    </div>
    <button ref="triggerRef" type="button" class="yf-btn" @click="openDialog">打开审阅弹窗</button>
    <dialog ref="dialogRef" aria-label="确认归档">
      <h3>确认归档</h3>
      <button type="button" class="yf-btn" @click="closeDialog(false)">取消</button>
      <button type="button" class="yf-btn" @click="closeDialog(true)">确认</button>
    </dialog>
    <div v-if="toastMessage" role="status" aria-live="polite">{{{{ toastMessage }}}}</div>
  </section>
</template>

<style scoped>
.yf-table-scroll {{ width: 100%; overflow-x: auto; }}
.yf-btn, .yf-input {{
  min-height: 40px;
  border: 1.5px solid var(--border-strong);
  border-radius: 8px;
  padding: 8px 14px;
}}
.yf-btn:focus-visible, .yf-input:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
@media (forced-colors: active) {{
  .yf-btn, .yf-input {{ border: 1.5px solid ButtonText; }}
}}
</style>
"""

    wc_code = f"""// Generated by yf-design export_state_matrix — {brand_name} (Native Web Components Shadow DOM)
class YfStateButton extends HTMLElement {{
  constructor() {{
    super();
    const root = this.attachShadow({{ mode: 'open' }});
    const variant = this.getAttribute('variant') || 'primary';
    const disabled = this.hasAttribute('disabled');
    root.innerHTML = `
      <style>
        button {{
          min-height: 40px;
          padding: 8px 16px;
          border-radius: 8px;
          font-weight: 600;
          border: 1.5px solid var(--border-strong, currentColor);
          background: ${{variant === 'primary' ? 'var(--accent-btn-bg, #1f4e46)' : 'var(--surface, #fff)'}};
          color: ${{variant === 'primary' ? 'var(--accent-btn-fg, #fff)' : 'var(--fg, #141414)'}};
          cursor: ${{disabled ? 'not-allowed' : 'pointer'}};
        }}
        button:focus-visible {{
          outline: 3px solid var(--focus-ring, Highlight);
          outline-offset: 2px;
        }}
        @media (forced-colors: active) {{
          button {{ border: 1.5px solid ButtonText; }}
        }}
      </style>
      <button type="button" ${{disabled ? 'disabled' : ''}}><slot></slot></button>
    `;
  }}
}}

class YfStateDialog extends HTMLElement {{
  constructor() {{
    super();
    this.attachShadow({{ mode: 'open' }});
    this.shadowRoot.innerHTML = `
      <style>
        dialog {{
          border: 2px solid var(--border-strong, currentColor);
          border-radius: 12px;
          padding: 20px;
          background: var(--surface, #fff);
          color: var(--fg, #141414);
        }}
        button {{
          min-height: 36px;
          padding: 6px 14px;
          border: 1.5px solid var(--border-strong, currentColor);
          border-radius: 8px;
        }}
        button:focus-visible {{
          outline: 3px solid var(--focus-ring, Highlight);
          outline-offset: 2px;
        }}
      </style>
      <dialog><slot></slot><button type="button" part="close">关闭</button></dialog>
    `;
    const dlg = this.shadowRoot.querySelector('dialog');
    const closeBtn = this.shadowRoot.querySelector('button');
    if (closeBtn && dlg) {{
      closeBtn.addEventListener('click', () => dlg.close());
    }}
  }}
  open() {{
    const dlg = this.shadowRoot.querySelector('dialog');
    if (dlg && typeof dlg.showModal === 'function') dlg.showModal();
  }}
}}

if (typeof customElements !== 'undefined') {{
  if (!customElements.get('yf-state-button')) customElements.define('yf-state-button', YfStateButton);
  if (!customElements.get('yf-state-dialog')) customElements.define('yf-state-dialog', YfStateDialog);
}}
"""

    html_path = out_root / "state-matrix.html"
    tsx_path = out_root / "EnterpriseStates.tsx"
    vue_path = out_root / "EnterpriseStates.vue"
    wc_path = out_root / "yf-enterprise-states.js"
    manifest_path = out_root / "states_manifest.json"

    html_path.write_text(state_html, encoding="utf-8")
    tsx_path.write_text(tsx_code, encoding="utf-8")
    vue_path.write_text(vue_code, encoding="utf-8")
    wc_path.write_text(wc_code, encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "brand": brand_name,
        "palette": bundle["source"],
        "seed_hex": bundle.get("seed_hex"),
        "seed_scheme": bundle.get("seed_scheme"),
        "states": ["default", "hover", "focus-visible", "active", "error", "disabled"],
        "controls": ["primary-button", "secondary-button", "text-input", "select", "switch"],
        "components": ["DataTable", "ValidationForm", "Toast", "ModalDialog"],
        "wcag_checks": bundle["wcag_checks"],
        "files": {
            "html": str(html_path),
            "react_tsx": str(tsx_path),
            "vue_sfc": str(vue_path),
            "web_components": str(wc_path),
            "manifest": str(manifest_path),
        },
    }
    write_json(manifest_path, manifest)
    return manifest


PLAYGROUND_COMPONENTS: tuple[dict[str, str], ...] = (
    {"id": "button", "name": "按钮 Button", "desc": "主次操作、危险操作与加载态触发器", "default_label": "提交设计评审"},
    {"id": "badge", "name": "状态徽章 Badge", "desc": "语义状态标签与版本标记", "default_label": "WCAG AA 已通过"},
    {"id": "card", "name": "信息卡片 Card", "desc": "结构化内容容器与操作入口", "default_label": "OKLCH 语义令牌卡"},
    {"id": "input", "name": "表单输入框 Input", "desc": "带显式标签与实时提示的文本输入控件", "default_label": "设计系统项目名称"},
    {"id": "alert", "name": "反馈提示条 Alert", "desc": "可访问状态通告与告警横幅", "default_label": "双模式令牌校验完成"},
    {"id": "tabs", "name": "选项卡面板 Tabs", "desc": "WAI-ARIA 键盘可导航多视图切换器", "default_label": "设计规范总览"},
)


def _render_playground_html(bundle: dict[str, Any], brand_name: str) -> str:
    """生成零 CDN、双击即用的 Storybook-lite 离线交互式组件演练场 HTML。"""
    esc_brand = html.escape(brand_name)
    esc_source = html.escape(bundle["source"])
    lv = dict(bundle["light_vars"])
    dv = dict(bundle["dark_vars"])
    fonts = bundle["fonts"]

    # 为 danger 变体计算双模式高对比按钮底色与前景色（避开 Tailwind 默认色）
    lv["--danger-bg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#A62B2B", lv["--surface"], dark_bg=False, min_ratio=4.6)
    )
    lv["--danger-fg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#FAF8F5", lv["--danger-bg"], dark_bg=True, min_ratio=5.2)
    )
    dv["--danger-bg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#D95B5B", dv["--surface"], dark_bg=True, min_ratio=4.6)
    )
    dv["--danger-fg"] = palette.nudge_away_from_tailwind(
        palette.ensure_contrast("#161311", dv["--danger-bg"], dark_bg=False, min_ratio=5.2)
    )

    # 强制高对比（High-Contrast）主题令牌
    hc_vars = {
        "--bg": "#FFFFFF",
        "--surface": "#FFFFFF",
        "--surface-alt": "#F2F2F2",
        "--fg": "#0D0D0D",
        "--fg-sec": "#141414",
        "--fg-muted": "#262626",
        "--accent": "#0B3D91",
        "--accent-btn-bg": "#0B3D91",
        "--accent-btn-fg": "#FFFFFF",
        "--accent-soft": "#E8EFFA",
        "--accent-border": "#0B3D91",
        "--accent-soft-fg": "#0B3D91",
        "--border": "#1F1F1F",
        "--border-strong": "#000000",
        "--focus-ring": "#0B3D91",
        "--pass-bg": "#E6F4EA",
        "--pass-fg": "#0D5224",
        "--warn-bg": "#FEF3C7",
        "--warn-fg": "#6B3800",
        "--fail-bg": "#FCE8E6",
        "--fail-fg": "#8C1414",
        "--info-bg": "#E8EFFA",
        "--info-fg": "#0B3D91",
        "--danger-bg": "#8C1414",
        "--danger-fg": "#FFFFFF",
    }

    tree_buttons_html = "".join(
        f'<button type="button" class="pg-tree-btn" data-component="{c["id"]}" '
        f'aria-current="{"true" if idx == 0 else "false"}">'
        f'<span class="pg-tree-name">{html.escape(c["name"])}</span>'
        f'<span class="pg-tree-desc">{html.escape(c["desc"])}</span>'
        "</button>"
        for idx, c in enumerate(PLAYGROUND_COMPONENTS)
    )

    comp_meta_json = json.dumps(PLAYGROUND_COMPONENTS, ensure_ascii=False)
    theme_tokens_json = json.dumps({"light": lv, "dark": dv, "high-contrast": hc_vars}, ensure_ascii=False)

    css_text = f"""
:root {{
  color-scheme: light dark;
{_css_lines(lv)}
  --font-display: {fonts['display']};
  --font-body: {fonts['sans']};
  --font-mono: {MONO_FONT_STACK};
  --radius-sm: 6px;
  --radius-md: 10px;
  --radius-lg: 14px;
}}
@media (prefers-color-scheme: dark) {{
  :root:not([data-theme="light"]):not([data-theme="high-contrast"]) {{
    color-scheme: dark;
{_css_lines(dv, "    ")}
  }}
}}
:root[data-theme="dark"] {{
  color-scheme: dark;
{_css_lines(dv)}
}}
:root[data-theme="light"] {{
  color-scheme: light;
{_css_lines(lv)}
}}
:root[data-theme="high-contrast"] {{
  color-scheme: light;
{_css_lines(hc_vars)}
}}
*, *::before, *::after {{ box-sizing: border-box; }}
html {{ font-size: 16px; }}
body {{
  margin: 0;
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-body);
  line-height: 1.55;
  overflow-x: clip;
}}
:focus-visible {{
  outline: 3px solid var(--focus-ring);
  outline-offset: 2px;
}}
.pg-header {{
  background: var(--surface);
  border-bottom: 1.5px solid var(--border);
}}
.pg-header-inner {{
  max-width: 1360px;
  margin: 0 auto;
  padding: 14px 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}}
.pg-brand {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  min-width: 0;
}}
.pg-brand h1 {{
  margin: 0;
  font-family: var(--font-display);
  font-size: clamp(1.125rem, 2vw, 1.375rem);
  line-height: 1.25;
}}
.pg-pill {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border: 1px solid var(--accent-border);
  font-size: 0.8125rem;
  font-weight: 600;
}}
.pg-toolbar {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}}
.pg-btn-group {{
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}}
.pg-tool-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  min-width: 44px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.875rem;
  font-weight: 600;
  cursor: pointer;
}}
.pg-tool-btn:hover {{ background: var(--surface-alt); }}
.pg-tool-btn[aria-pressed="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.pg-main {{
  max-width: 1360px;
  margin: 0 auto;
  padding: 18px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}}
.pg-workbench {{
  display: grid;
  grid-template-columns: minmax(210px, 240px) minmax(0, 1fr) minmax(240px, 280px);
  gap: 16px;
  align-items: start;
}}
.pg-panel {{
  background: var(--surface);
  border: 1.5px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px;
  min-width: 0;
}}
.pg-panel h2 {{
  margin: 0 0 12px;
  font-family: var(--font-display);
  font-size: 1.0625rem;
  line-height: 1.3;
}}
.pg-panel h3 {{
  margin: 0 0 10px;
  font-family: var(--font-display);
  font-size: 0.9375rem;
  line-height: 1.35;
}}
.pg-tree-list {{
  display: flex;
  flex-direction: column;
  gap: 8px;
}}
.pg-tree-btn {{
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 3px;
  width: 100%;
  min-height: 44px;
  padding: 10px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  text-align: left;
  cursor: pointer;
  font-family: var(--font-body);
}}
.pg-tree-btn:hover {{ background: var(--surface-alt); }}
.pg-tree-btn[aria-current="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent-border);
}}
.pg-tree-name {{ font-weight: 700; font-size: 0.9375rem; }}
.pg-tree-desc {{ font-size: 0.8125rem; color: var(--fg-sec); }}
.pg-tree-btn[aria-current="true"] .pg-tree-desc {{ color: var(--accent-soft-fg); }}
.pg-stage-meta {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
.pg-stage-canvas {{
  width: 100%;
  min-height: 260px;
  padding: 20px 14px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border);
  background-color: var(--bg);
  background-image: radial-gradient(var(--border) 1px, transparent 1px);
  background-size: 16px 16px;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 14px;
  overflow-x: auto;
}}
.pg-stage-frame {{
  width: 100%;
  max-width: min(100%, 1280px);
  padding: 20px 16px;
  border-radius: var(--radius-md);
  border: 1.5px dashed var(--border-strong);
  background: var(--surface);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 12px;
  min-width: 0;
}}
.pg-stage-feedback {{
  font-size: 0.875rem;
  color: var(--fg-sec);
  min-height: 22px;
}}
.pg-controls-stack {{
  display: flex;
  flex-direction: column;
  gap: 12px;
}}
.pg-field label {{
  display: block;
  font-size: 0.875rem;
  font-weight: 600;
  margin-bottom: 5px;
  color: var(--fg);
}}
.pg-select, .pg-text-input {{
  width: 100%;
  min-height: 44px;
  padding: 8px 12px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
  font-size: 0.9375rem;
}}
.pg-check-row {{
  display: flex;
  align-items: center;
  gap: 10px;
  min-height: 44px;
  padding: 4px 2px;
}}
.pg-check-row input[type="checkbox"] {{
  width: 24px;
  height: 24px;
  min-width: 24px;
  min-height: 24px;
  accent-color: var(--accent-btn-bg);
}}
.pg-check-row label {{
  margin: 0;
  font-size: 0.9375rem;
  font-weight: 500;
  cursor: pointer;
}}
.pg-inspector {{
  display: grid;
  grid-template-columns: minmax(0, 1.35fr) minmax(0, 0.85fr);
  gap: 16px;
  align-items: start;
}}
.pg-code-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}}
.pg-code-pre {{
  margin: 0;
  padding: 14px 16px;
  border-radius: var(--radius-md);
  border: 1.5px solid var(--border-strong);
  background: var(--bg);
  color: var(--fg);
  font-family: var(--font-mono);
  font-size: 0.9375rem;
  font-weight: 500;
  line-height: 1.55;
  overflow-x: auto;
  max-width: 100%;
  white-space: pre;
}}
.pg-code-pre code {{
  font-family: var(--font-mono);
  font-size: inherit;
  font-weight: 500;
  color: var(--fg);
  background: transparent;
}}
:root[data-theme="high-contrast"] .pg-code-pre {{
  background: #FFFFFF;
  color: #000000;
  border: 2px solid #000000;
}}
:root[data-theme="high-contrast"] .pg-code-pre code {{
  color: #000000;
  font-weight: 600;
}}
.pg-a11y-grid {{
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 130px), 1fr));
  gap: 10px;
  margin-bottom: 12px;
}}
.pg-metric-box {{
  padding: 12px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  background: var(--surface-alt);
}}
.pg-metric-lbl {{ font-size: 0.8125rem; color: var(--fg-muted); }}
.pg-metric-val {{
  font-size: 1.375rem;
  font-weight: 700;
  font-variant-numeric: tabular-nums;
  margin-top: 4px;
}}
.pg-badge-status {{
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 0.8125rem;
  font-weight: 600;
  border: 1px solid transparent;
}}
.pg-badge-pass {{ background: var(--pass-bg); color: var(--pass-fg); }}
.pg-badge-warn {{ background: var(--warn-bg); color: var(--warn-fg); }}
.pg-badge-fail {{ background: var(--fail-bg); color: var(--fail-fg); }}
.pg-a11y-note {{
  margin: 8px 0 0;
  font-size: 0.875rem;
  color: var(--fg-sec);
}}
/* 预览舞台内 6 大组件统一样式 */
.yfc-r-sharp {{ border-radius: 2px; }}
.yfc-r-rounded {{ border-radius: 10px; }}
.yfc-r-pill {{ border-radius: 999px; }}
.yfc-btn {{
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 8px;
  font-family: var(--font-body);
  font-weight: 600;
  cursor: pointer;
  border: 1.5px solid var(--border-strong);
  min-width: 44px;
  min-height: 44px;
}}
.yfc-btn.yfc-sz-sm {{ padding: 8px 14px; font-size: 0.875rem; }}
.yfc-btn.yfc-sz-md {{ padding: 10px 20px; font-size: 0.9375rem; }}
.yfc-btn.yfc-sz-lg {{ padding: 12px 26px; font-size: 1.0625rem; }}
.yfc-v-primary {{ background: var(--accent-btn-bg); color: var(--accent-btn-fg); border-color: var(--accent-btn-bg); }}
.yfc-v-secondary {{ background: var(--surface-alt); color: var(--fg); border-color: var(--border-strong); }}
.yfc-v-outline {{ background: var(--surface); color: var(--accent); border-color: var(--accent); }}
.yfc-v-ghost {{ background: var(--surface); color: var(--fg); border-color: var(--border-strong); }}
.yfc-v-danger {{ background: var(--danger-bg); color: var(--danger-fg); border-color: var(--danger-bg); }}
.yfc-btn:disabled, .yfc-disabled {{ opacity: 0.72; cursor: not-allowed; }}
.yfc-badge {{
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-weight: 600;
  border: 1.5px solid var(--border-strong);
}}
.yfc-badge.yfc-sz-sm {{ padding: 3px 10px; font-size: 0.8125rem; }}
.yfc-badge.yfc-sz-md {{ padding: 5px 14px; font-size: 0.875rem; }}
.yfc-badge.yfc-sz-lg {{ padding: 7px 18px; font-size: 1rem; }}
.yfc-card {{
  width: 100%;
  max-width: 420px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
}}
.yfc-card.yfc-sz-sm {{ padding: 14px; font-size: 0.875rem; }}
.yfc-card.yfc-sz-md {{ padding: 18px; font-size: 0.9375rem; }}
.yfc-card.yfc-sz-lg {{ padding: 24px; font-size: 1rem; }}
.yfc-card-title {{ font-family: var(--font-display); font-weight: 700; font-size: 1.125rem; margin: 0 0 6px; }}
.yfc-card-body {{ margin: 0 0 12px; }}
.yfc-input-wrap {{
  width: 100%;
  max-width: 380px;
  display: flex;
  flex-direction: column;
  gap: 6px;
}}
.yfc-input-label {{ font-weight: 600; font-size: 0.9375rem; color: var(--fg); }}
.yfc-input {{
  width: 100%;
  min-height: 44px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface);
  color: var(--fg);
  font-family: var(--font-body);
}}
.yfc-input.yfc-sz-sm {{ padding: 6px 10px; font-size: 0.875rem; }}
.yfc-input.yfc-sz-md {{ padding: 10px 14px; font-size: 0.9375rem; }}
.yfc-input.yfc-sz-lg {{ padding: 12px 16px; font-size: 1.0625rem; }}
.yfc-alert {{
  width: 100%;
  max-width: 480px;
  border: 1.5px solid var(--border-strong);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}}
.yfc-alert.yfc-sz-sm {{ padding: 10px 12px; font-size: 0.875rem; }}
.yfc-alert.yfc-sz-md {{ padding: 14px 16px; font-size: 0.9375rem; }}
.yfc-alert.yfc-sz-lg {{ padding: 18px 20px; font-size: 1rem; }}
.yfc-tabs {{
  width: 100%;
  max-width: 480px;
  display: flex;
  flex-direction: column;
  gap: 10px;
}}
.yfc-tablist {{
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}}
.yfc-tab-btn {{
  min-height: 44px;
  min-width: 44px;
  padding: 8px 14px;
  border: 1.5px solid var(--border-strong);
  background: var(--surface-alt);
  color: var(--fg);
  font-family: var(--font-body);
  font-weight: 600;
  cursor: pointer;
}}
.yfc-tab-btn[aria-selected="true"] {{
  font-weight: 700;
  border-width: 2px;
}}
.yfc-tab-btn.yfc-v-primary[aria-selected="true"] {{
  background: var(--accent-btn-bg);
  color: var(--accent-btn-fg);
  border-color: var(--accent-btn-bg);
}}
.yfc-tab-btn.yfc-v-secondary[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent-border);
}}
.yfc-tab-btn.yfc-v-outline[aria-selected="true"] {{
  background: var(--surface);
  color: var(--accent);
  border-color: var(--accent);
  box-shadow: inset 0 -3px 0 var(--accent);
}}
.yfc-tab-btn.yfc-v-ghost[aria-selected="true"] {{
  background: var(--accent-soft);
  color: var(--accent-soft-fg);
  border-color: var(--accent);
}}
.yfc-tab-btn.yfc-v-danger[aria-selected="true"] {{
  background: var(--danger-bg);
  color: var(--danger-fg);
  border-color: var(--danger-bg);
}}
.yfc-tab-panel {{
  padding: 14px;
  border: 1.5px solid var(--border);
  background: var(--surface-alt);
  color: var(--fg);
}}
.pg-footer {{
  border-top: 1px solid var(--border);
  padding: 18px;
  text-align: center;
  color: var(--fg-muted);
  font-size: 0.875rem;
}}
@media (max-width: 1080px) {{
  .pg-workbench {{ grid-template-columns: 1fr; }}
  .pg-inspector {{ grid-template-columns: 1fr; }}
}}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important;
    transition-duration: 0.01ms !important;
  }}
}}
@media (forced-colors: active) {{
  .pg-tool-btn, .pg-tree-btn, .pg-panel, .pg-select, .pg-text-input,
  .yfc-btn, .yfc-badge, .yfc-card, .yfc-input, .yfc-alert, .yfc-tab-btn, .yfc-tab-panel {{
    border: 1.5px solid CanvasText;
  }}
}}
"""

    js_text = f"""
(function () {{
  var COMPONENTS = {comp_meta_json};
  var THEME_TOKENS = {theme_tokens_json};
  var state = {{
    component: 'button',
    variant: 'primary',
    size: 'md',
    radius: 'rounded',
    disabled: false,
    loading: false,
    label: COMPONENTS[0].default_label,
    viewport: '1280',
    theme: 'light',
    dir: 'ltr',
    framework: 'react',
    activeTab: 0,
    clicks: 0
  }};

  var root = document.documentElement;
  var stageFrame = document.getElementById('pgStageFrame');
  var stageMount = document.getElementById('pgStageMount');
  var stageFeedback = document.getElementById('pgStageFeedback');
  var stageRuler = document.getElementById('pgStageRuler');
  var codeOut = document.getElementById('pgCodeOutput');
  var wcagRatioEl = document.getElementById('pgWcagRatio');
  var apcaLcEl = document.getElementById('pgApcaLc');
  var wcagBadgeEl = document.getElementById('pgWcagBadge');
  var a11yNoteEl = document.getElementById('pgA11yNote');

  var ctrlVariant = document.getElementById('ctrlVariant');
  var ctrlSize = document.getElementById('ctrlSize');
  var ctrlRadius = document.getElementById('ctrlRadius');
  var ctrlDisabled = document.getElementById('ctrlDisabled');
  var ctrlLoading = document.getElementById('ctrlLoading');
  var ctrlLabel = document.getElementById('ctrlLabel');

  function escHtml(s) {{
    return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  }}

  function parseHex(hx) {{
    var s = String(hx || '#1D1916').replace('#', '').trim();
    if (s.length === 3) s = s[0]+s[0]+s[1]+s[1]+s[2]+s[2];
    return [parseInt(s.slice(0,2),16)||0, parseInt(s.slice(2,4),16)||0, parseInt(s.slice(4,6),16)||0];
  }}

  function relLum(rgb) {{
    var c = rgb.map(function (v) {{
      var n = v / 255;
      return n <= 0.03928 ? n / 12.92 : Math.pow((n + 0.055) / 1.055, 2.4);
    }});
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }}

  function wcagContrast(fgHex, bgHex) {{
    var l1 = relLum(parseHex(fgHex));
    var l2 = relLum(parseHex(bgHex));
    var hi = Math.max(l1, l2);
    var lo = Math.min(l1, l2);
    return (hi + 0.05) / (lo + 0.05);
  }}

  function apcaLc(fgHex, bgHex) {{
    function yVal(hx) {{
      var rgb = parseHex(hx);
      return 0.2126729 * Math.pow(rgb[0]/255, 2.4) + 0.7151522 * Math.pow(rgb[1]/255, 2.4) + 0.0721750 * Math.pow(rgb[2]/255, 2.4);
    }}
    var yTxt = yVal(fgHex);
    var yBg = yVal(bgHex);
    if (yBg > yTxt) {{
      var sapc = (Math.pow(yBg, 0.56) - Math.pow(yTxt, 0.57)) * 1.14;
      return Math.round((sapc < 0.1 ? 0 : sapc - 0.027) * 100);
    }}
    var sapcRev = (Math.pow(yBg, 0.65) - Math.pow(yTxt, 0.62)) * 1.14;
    return Math.round((Math.abs(sapcRev) < 0.1 ? 0 : sapcRev + 0.027) * 100);
  }}

  function activeColorPair() {{
    var mode = root.getAttribute('data-theme');
    if (!mode || !THEME_TOKENS[mode]) {{
      mode = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    }}
    var tok = THEME_TOKENS[mode] || THEME_TOKENS.light;
    if (state.variant === 'primary') return [tok['--accent-btn-fg'], tok['--accent-btn-bg']];
    if (state.variant === 'danger') return [tok['--danger-fg'], tok['--danger-bg']];
    if (state.variant === 'outline') return [tok['--accent'], tok['--surface']];
    if (state.variant === 'secondary') return [tok['--fg'], tok['--surface-alt']];
    return [tok['--fg'], tok['--surface']];
  }}

  function buildCodeSnippet() {{
    var lbl = state.label || '操作标签';
    var disAttr = state.disabled ? ' disabled' : '';
    var loadAttr = state.loading ? ' loading' : '';
    var dirAttr = state.dir === 'rtl' ? ' dir="rtl"' : '';
    var cls = 'yfc-' + state.component + ' yfc-v-' + state.variant + ' yfc-sz-' + state.size + ' yfc-r-' + state.radius;

    if (state.framework === 'react') {{
      var compName = 'Yf' + state.component.charAt(0).toUpperCase() + state.component.slice(1);
      return '<' + compName + '\\n'
        + '  variant="' + state.variant + '"\\n'
        + '  size="' + state.size + '"\\n'
        + '  radius="' + state.radius + '"\\n'
        + (state.disabled ? '  disabled\\n' : '')
        + (state.loading ? '  loading\\n' : '')
        + (state.dir === 'rtl' ? '  dir="rtl"\\n' : '')
        + '>\\n  ' + lbl + '\\n</' + compName + '>';
    }}
    if (state.framework === 'vue') {{
      var tag = 'Yf' + state.component.charAt(0).toUpperCase() + state.component.slice(1);
      return '<template>\\n  <' + tag
        + ' variant="' + state.variant + '"'
        + ' size="' + state.size + '"'
        + ' radius="' + state.radius + '"'
        + (state.disabled ? ' :disabled="true"' : '')
        + (state.loading ? ' :loading="true"' : '')
        + dirAttr
        + '>\\n    ' + lbl + '\\n  </' + tag + '>\\n</template>';
    }}
    if (state.component === 'input') {{
      return '<label for="field-main">' + escHtml(lbl) + '</label>\\n<input id="field-main" class="' + cls + '" type="text"' + disAttr + dirAttr + ' />';
    }}
    if (state.component === 'alert') {{
      return '<div role="status" class="' + cls + '"' + dirAttr + '>' + escHtml(lbl) + '</div>';
    }}
    if (state.component === 'tabs') {{
      return '<div role="tablist" class="' + cls + '"' + dirAttr + '>\\n  <button role="tab" aria-selected="true">' + escHtml(lbl) + '</button>\\n</div>';
    }}
    return '<button type="button" class="' + cls + '"' + disAttr + loadAttr + dirAttr + '>' + escHtml(lbl) + '</button>';
  }}

  function renderStage() {{
    var lbl = escHtml(state.label || '操作标签');
    var vCls = 'yfc-v-' + state.variant;
    var sCls = 'yfc-sz-' + state.size;
    var rCls = 'yfc-r-' + state.radius;
    var disCls = state.disabled ? ' yfc-disabled' : '';
    var loadTxt = state.loading ? '（处理中…）' : '';
    var disAttr = state.disabled ? ' disabled' : '';
    var busyAttr = state.loading ? ' aria-busy="true"' : '';

    stageFrame.setAttribute('data-viewport', state.viewport);
    stageFrame.style.maxWidth = 'min(100%, ' + state.viewport + 'px)';
    stageFrame.setAttribute('dir', state.dir);

    var vpName = state.viewport === '320' ? '320px 手机' : (state.viewport === '768' ? '768px 平板' : '1280px 桌面');
    stageRuler.textContent = '当前组件：' + state.component + ' · 视口：' + vpName + ' · 方向：' + state.dir.toUpperCase();

    var htmlStr = '';
    if (state.component === 'button') {{
      htmlStr = '<button type="button" id="pgLiveBtn" class="yfc-btn ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + disAttr + busyAttr + '>' + lbl + loadTxt + '</button>';
    }} else if (state.component === 'badge') {{
      htmlStr = '<span id="pgLiveBadge" class="yfc-badge ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>' + lbl + loadTxt + '</span>';
    }} else if (state.component === 'card') {{
      htmlStr = '<article class="yfc-card ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>'
        + '<div class="yfc-card-title">' + lbl + loadTxt + '</div>'
        + '<p class="yfc-card-body">语义令牌自动适配浅色、深色与高对比模式，满足无障碍焦点与边框要求。</p>'
        + '<button type="button" id="pgLiveCardAction" class="yfc-btn yfc-v-secondary yfc-sz-sm ' + rCls + '"' + disAttr + '>查看令牌细节</button>'
        + '</article>';
    }} else if (state.component === 'input') {{
      htmlStr = '<div class="yfc-input-wrap">'
        + '<label class="yfc-input-label" for="pgLiveInput">' + lbl + loadTxt + '</label>'
        + '<input id="pgLiveInput" class="yfc-input ' + sCls + ' ' + rCls + disCls + '" type="text" value="清禾语义令牌系统"' + disAttr + busyAttr + ' />'
        + '</div>';
    }} else if (state.component === 'alert') {{
      htmlStr = '<div id="pgLiveAlert" role="status" class="yfc-alert ' + vCls + ' ' + sCls + ' ' + rCls + disCls + '"' + busyAttr + '>'
        + '<span>' + lbl + loadTxt + '</span>'
        + '<button type="button" id="pgLiveAlertAck" class="yfc-btn yfc-v-secondary yfc-sz-sm ' + rCls + '"' + disAttr + '>已知悉</button>'
        + '</div>';
    }} else {{
      var tabTitles = [lbl, '色彩与对比度', '键盘导航规范'];
      var tabBtns = tabTitles.map(function (t, i) {{
        var sel = i === state.activeTab;
        var activeV = sel ? vCls : 'yfc-v-secondary';
        return '<button type="button" role="tab" class="yfc-tab-btn ' + activeV + ' ' + rCls + '" data-tab-idx="' + i + '" aria-selected="' + (sel ? 'true' : 'false') + '"' + disAttr + '>' + t + '</button>';
      }}).join('');
      var panelBodies = [
        '当前处于「' + lbl + '」面板' + loadTxt + '，支持左右方向键与鼠标点击切换。',
        '所有前景与背景色均经 WCAG 2.1 与 APCA 实时核算，确保深浅模式一致可读。',
        '焦点指示环保持 3px 实线与 2px 外偏移，并在 forced-colors 模式下维持显式边框。'
      ];
      htmlStr = '<div class="yfc-tabs">'
        + '<div class="yfc-tablist" role="tablist" aria-label="组件演练选项卡">' + tabBtns + '</div>'
        + '<div class="yfc-tab-panel ' + rCls + '" role="tabpanel">' + panelBodies[state.activeTab] + '</div>'
        + '</div>';
    }}

    stageMount.innerHTML = htmlStr;

    var liveBtn = document.getElementById('pgLiveBtn');
    if (liveBtn) {{
      liveBtn.addEventListener('click', function () {{
        state.clicks += 1;
        stageFeedback.textContent = '已触发按钮点击事件（累计 ' + state.clicks + ' 次）';
      }});
    }}
    var cardBtn = document.getElementById('pgLiveCardAction');
    if (cardBtn) {{
      cardBtn.addEventListener('click', function () {{
        stageFeedback.textContent = '已展开信息卡片关联动作。';
      }});
    }}
    var alertBtn = document.getElementById('pgLiveAlertAck');
    if (alertBtn) {{
      alertBtn.addEventListener('click', function () {{
        stageFeedback.textContent = '已确认当前反馈提示条。';
      }});
    }}
    stageMount.querySelectorAll('[data-tab-idx]').forEach(function (tb) {{
      tb.addEventListener('click', function () {{
        state.activeTab = parseInt(tb.getAttribute('data-tab-idx') || '0', 10);
        stageFeedback.textContent = '已切换至第 ' + (state.activeTab + 1) + ' 个选项卡面板。';
        renderAll();
      }});
    }});

    codeOut.textContent = buildCodeSnippet();

    var pair = activeColorPair();
    var ratio = wcagContrast(pair[0], pair[1]);
    var lc = apcaLc(pair[0], pair[1]);
    wcagRatioEl.textContent = ratio.toFixed(2) + ':1';
    apcaLcEl.textContent = 'Lc ' + Math.abs(lc);
    if (ratio >= 7.0) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-pass';
      wcagBadgeEl.textContent = 'WCAG AAA 达标';
    }} else if (ratio >= 4.5) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-pass';
      wcagBadgeEl.textContent = 'WCAG AA 达标';
    }} else if (ratio >= 3.0) {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-warn';
      wcagBadgeEl.textContent = '仅大字号 AA';
    }} else {{
      wcagBadgeEl.className = 'pg-badge-status pg-badge-fail';
      wcagBadgeEl.textContent = '对比度不足';
    }}
    a11yNoteEl.textContent = '当前色对：前景 ' + pair[0] + ' / 背景 ' + pair[1] + ' · 焦点环：3px solid var(--focus-ring)，外偏移 2px。';
  }}

  function renderAll() {{
    document.querySelectorAll('.pg-tree-btn').forEach(function (b) {{
      b.setAttribute('aria-current', b.getAttribute('data-component') === state.component ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-viewport-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-viewport-btn') === state.viewport ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-theme-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-theme-btn') === state.theme ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-dir-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-dir-btn') === state.dir ? 'true' : 'false');
    }});
    document.querySelectorAll('[data-fw-btn]').forEach(function (b) {{
      b.setAttribute('aria-pressed', b.getAttribute('data-fw-btn') === state.framework ? 'true' : 'false');
    }});
    renderStage();
  }}

  document.querySelectorAll('.pg-tree-btn').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      var cid = btn.getAttribute('data-component');
      state.component = cid;
      state.activeTab = 0;
      var meta = COMPONENTS.find(function (item) {{ return item.id === cid; }});
      if (meta) {{
        state.label = meta.default_label;
        ctrlLabel.value = meta.default_label;
      }}
      stageFeedback.textContent = '已切换组件至 ' + cid + '。';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-viewport-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.viewport = btn.getAttribute('data-viewport-btn') || '1280';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-theme-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.theme = btn.getAttribute('data-theme-btn') || 'light';
      root.setAttribute('data-theme', state.theme);
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-dir-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.dir = btn.getAttribute('data-dir-btn') || 'ltr';
      renderAll();
    }});
  }});

  document.querySelectorAll('[data-fw-btn]').forEach(function (btn) {{
    btn.addEventListener('click', function () {{
      state.framework = btn.getAttribute('data-fw-btn') || 'react';
      renderAll();
    }});
  }});

  ctrlVariant.addEventListener('change', function () {{ state.variant = ctrlVariant.value; renderAll(); }});
  ctrlSize.addEventListener('change', function () {{ state.size = ctrlSize.value; renderAll(); }});
  ctrlRadius.addEventListener('change', function () {{ state.radius = ctrlRadius.value; renderAll(); }});
  ctrlDisabled.addEventListener('change', function () {{ state.disabled = ctrlDisabled.checked; renderAll(); }});
  ctrlLoading.addEventListener('change', function () {{ state.loading = ctrlLoading.checked; renderAll(); }});
  ctrlLabel.addEventListener('input', function () {{ state.label = ctrlLabel.value; renderAll(); }});

  var copyBtn = document.getElementById('pgCopyCode');
  if (copyBtn) {{
    copyBtn.addEventListener('click', function () {{
      var txt = codeOut.textContent || '';
      if (navigator.clipboard && navigator.clipboard.writeText) {{
        navigator.clipboard.writeText(txt).catch(function () {{}});
      }}
      stageFeedback.textContent = '已复制当前 ' + state.framework.toUpperCase() + ' 组件源码。';
    }});
  }}

  renderAll();
}})();
"""

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_brand} — 离线交互式组件演练场</title>
<style>{css_text}</style>
</head>
<body>
<header class="pg-header">
  <div class="pg-header-inner">
    <div class="pg-brand">
      <h1>{esc_brand} 组件演练场</h1>
      <span class="pg-pill">{esc_source}</span>
    </div>
    <div class="pg-toolbar" role="toolbar" aria-label="视口、主题与书写方向工具栏">
      <div class="pg-btn-group" role="group" aria-label="视口宽度切换">
        <button type="button" class="pg-tool-btn" data-viewport-btn="320" aria-pressed="false">320px</button>
        <button type="button" class="pg-tool-btn" data-viewport-btn="768" aria-pressed="false">768px</button>
        <button type="button" class="pg-tool-btn" data-viewport-btn="1280" aria-pressed="true">1280px</button>
      </div>
      <div class="pg-btn-group" role="group" aria-label="主题模式切换">
        <button type="button" class="pg-tool-btn" data-theme-btn="light" aria-pressed="true">Light</button>
        <button type="button" class="pg-tool-btn" data-theme-btn="dark" aria-pressed="false">Dark</button>
        <button type="button" class="pg-tool-btn" data-theme-btn="high-contrast" aria-pressed="false">高对比</button>
      </div>
      <div class="pg-btn-group" role="group" aria-label="书写方向切换">
        <button type="button" class="pg-tool-btn" data-dir-btn="ltr" aria-pressed="true">LTR</button>
        <button type="button" class="pg-tool-btn" data-dir-btn="rtl" aria-pressed="false">RTL</button>
      </div>
    </div>
  </div>
</header>

<main class="pg-main">
  <section class="pg-workbench" aria-label="组件交互演练工作台">
    <aside class="pg-panel" aria-label="组件目录">
      <h2>组件目录</h2>
      <div class="pg-tree-list">
        {tree_buttons_html}
      </div>
    </aside>

    <section class="pg-panel" aria-label="实时预览舞台">
      <h2>实时预览舞台</h2>
      <div class="pg-stage-meta">
        <span id="pgStageRuler">当前组件：button · 视口：1280px 桌面 · 方向：LTR</span>
      </div>
      <div class="pg-stage-canvas">
        <div id="pgStageFrame" class="pg-stage-frame" data-viewport="1280" dir="ltr">
          <div id="pgStageMount"></div>
        </div>
        <div id="pgStageFeedback" class="pg-stage-feedback" role="status" aria-live="polite">点击或调节右侧属性以实时检验组件状态。</div>
      </div>
    </section>

    <aside class="pg-panel" aria-label="属性调节台">
      <h2>属性调节台</h2>
      <div class="pg-controls-stack">
        <div class="pg-field">
          <label for="ctrlVariant">语义变体 Variant</label>
          <select id="ctrlVariant" class="pg-select">
            <option value="primary" selected>primary（主强调）</option>
            <option value="secondary">secondary（次级中性）</option>
            <option value="outline">outline（描边）</option>
            <option value="ghost">ghost（幽灵）</option>
            <option value="danger">danger（危险警示）</option>
          </select>
        </div>
        <div class="pg-field">
          <label for="ctrlSize">尺寸阶梯 Size</label>
          <select id="ctrlSize" class="pg-select">
            <option value="sm">sm（紧凑）</option>
            <option value="md" selected>md（标准）</option>
            <option value="lg">lg（宽松）</option>
          </select>
        </div>
        <div class="pg-field">
          <label for="ctrlRadius">圆角阶梯 Radius</label>
          <select id="ctrlRadius" class="pg-select">
            <option value="sharp">sharp（锐角）</option>
            <option value="rounded" selected>rounded（圆角）</option>
            <option value="pill">pill（胶囊）</option>
          </select>
        </div>
        <div class="pg-check-row">
          <input type="checkbox" id="ctrlDisabled">
          <label for="ctrlDisabled">禁用态（disabled）</label>
        </div>
        <div class="pg-check-row">
          <input type="checkbox" id="ctrlLoading">
          <label for="ctrlLoading">加载态（loading）</label>
        </div>
        <div class="pg-field">
          <label for="ctrlLabel">组件文案 Label</label>
          <input type="text" id="ctrlLabel" class="pg-text-input" value="提交设计评审">
        </div>
      </div>
    </aside>
  </section>

  <section class="pg-panel" aria-label="多框架源码与无障碍检查器">
    <h2>源码与无障碍检查器</h2>
    <div class="pg-inspector">
      <div>
        <div class="pg-code-head">
          <h3>实时多框架源码</h3>
          <div class="pg-btn-group" role="group" aria-label="源码框架切换">
            <button type="button" class="pg-tool-btn" data-fw-btn="react" aria-pressed="true">React TSX</button>
            <button type="button" class="pg-tool-btn" data-fw-btn="vue" aria-pressed="false">Vue 3 SFC</button>
            <button type="button" class="pg-tool-btn" data-fw-btn="html" aria-pressed="false">原生 HTML</button>
            <button type="button" class="pg-tool-btn" id="pgCopyCode">复制源码</button>
          </div>
        </div>
        <pre class="pg-code-pre"><code id="pgCodeOutput"></code></pre>
      </div>

      <div id="pgA11yPanel">
        <h3>实时无障碍对比度仪表盘</h3>
        <div class="pg-a11y-grid">
          <div class="pg-metric-box">
            <div class="pg-metric-lbl">WCAG 2.1 对比度</div>
            <div class="pg-metric-val" id="pgWcagRatio">7.00:1</div>
          </div>
          <div class="pg-metric-box">
            <div class="pg-metric-lbl">简化 APCA 读数</div>
            <div class="pg-metric-val" id="pgApcaLc">Lc 75</div>
          </div>
        </div>
        <span id="pgWcagBadge" class="pg-badge-status pg-badge-pass">WCAG AA 达标</span>
        <p id="pgA11yNote" class="pg-a11y-note">焦点环保持 3px 实线与 2px 外偏移，满足 WCAG 2.2 可见焦点与强制高对比度要求。</p>
      </div>
    </div>
  </section>
</main>

<footer class="pg-footer">{esc_brand} · Storybook-lite 离线交互式组件演练场（零 CDN · 双模式与强制高对比度达标）</footer>
<script>{js_text}</script>
</body>
</html>
"""


def build_component_playground(
    out_dir: str | Path,
    *,
    palette_name: str = "warm-editorial",
    brand_name: str = "yf-design",
    seed: str | None = None,
) -> dict[str, Any]:
    """构建零 CDN、双击即用的 Storybook-lite 离线交互式组件演练场（playground.html + playground_manifest.json）。"""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle = _resolve_dual_theme(
        palette_name=palette_name,
        seed_hex=seed,
    )
    html_path = target_dir / "playground.html"
    manifest_path = target_dir / "playground_manifest.json"

    html_path.write_text(_render_playground_html(bundle, brand_name), encoding="utf-8")

    manifest: dict[str, Any] = {
        "ok": True,
        "brand": brand_name,
        "palette": bundle["source"],
        "seed": bundle["seed_hex"],
        "components": [c["id"] for c in PLAYGROUND_COMPONENTS],
        "viewports": [320, 768, 1280],
        "themes": ["light", "dark", "high-contrast"],
        "directions": ["ltr", "rtl"],
        "frameworks": ["react", "vue", "html"],
        "files": {
            "playground_html": str(html_path),
            "manifest": str(manifest_path),
        },
    }
    write_json(manifest_path, manifest)
    return manifest


_BRIEF_CLICHE_PATTERNS: tuple[str, ...] = (
    "拒绝 AI 模板感",
    "设计令牌与 UI 骨架工程指南",
    "以出版级秩序构建可审计的现代界面",
    "以克制与秩序取代模板套话",
)

_BRIEF_SAMPLE_LEAK_TOKENS: tuple[str, ...] = (
    "42 ms",
    "318 ms",
    "1,284",
    "99.6%",
    "¥99",
    "¥299",
    "¥799",
    "按年省 20%",
)

_BRIEF_PAGES: tuple[tuple[str, str], ...] = (
    ("index.html", "首页"),
    ("pricing.html", "方案与定价"),
    ("docs.html", "使用指南"),
)


def _strip_html_tags(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw))).strip()


def _parse_brief_markdown(md_text: str, *, fallback_brand: str = "") -> dict[str, Any]:
    """将简洁的 Markdown 品牌简报解析为结构化 dict（零外部依赖）。"""
    data: dict[str, Any] = {}
    landing: dict[str, Any] = {}
    features: list[dict[str, str]] = []
    metrics: list[dict[str, str]] = []
    plans: list[dict[str, Any]] = []
    docs_sections: list[dict[str, Any]] = []

    current_section = ""
    kv_map = {
        "brand": "brand",
        "品牌": "brand",
        "品牌名": "brand",
        "tagline": "tagline",
        "positioning": "positioning",
        "定位": "positioning",
        "副标题": "positioning",
        "audience": "audience",
        "目标用户": "audience",
        "受众": "audience",
        "palette": "palette",
        "色板": "palette",
        "seed": "seed",
        "种子色": "seed",
    }
    landing_kv_map = {
        "cta_label": "cta_label",
        "主按钮": "cta_label",
        "cta_url": "cta_url",
        "主按钮链接": "cta_url",
        "landing_title": "title",
        "首页标题": "title",
        "landing_subtitle": "subtitle",
        "首页副标题": "subtitle",
    }

    for raw_line in md_text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        m_h1 = re.match(r"^#\s+(.+)$", line)
        if m_h1 and not data.get("brand"):
            data["brand"] = m_h1.group(1).strip()
            continue
        m_h2 = re.match(r"^##\s+(.+)$", line)
        if m_h2:
            current_section = m_h2.group(1).strip().lower()
            continue

        m_kv = re.match(r"^(?:[-*]\s+)?([A-Za-z_\u4e00-\u9fff]+)\s*[:：]\s*(.+)$", line)
        if m_kv and not current_section:
            k_raw = m_kv.group(1).strip().lower()
            v_raw = m_kv.group(2).strip()
            if k_raw in kv_map:
                data[kv_map[k_raw]] = v_raw
                continue
            if k_raw in landing_kv_map:
                landing[landing_kv_map[k_raw]] = v_raw
                continue

        m_bullet = re.match(r"^[-*]\s+(.+)$", line)
        item_text = m_bullet.group(1).strip() if m_bullet else line

        if any(tok in current_section for tok in ("feature", "特性", "能力", "亮点")):
            parts = [p.strip() for p in re.split(r"[:：|]", item_text, maxsplit=1)]
            if len(parts) == 2:
                features.append({"tag": "核心能力", "title": parts[0], "desc": parts[1]})
            else:
                features.append({"tag": "核心能力", "title": item_text, "desc": ""})
        elif any(tok in current_section for tok in ("metric", "指标", "数据")):
            src = ""
            m_src = re.search(r"(?:source|来源)\s*[:：]\s*([^\]）|]+)", item_text, re.IGNORECASE)
            if m_src:
                src = m_src.group(1).strip()
                item_text = re.sub(r"[\[(（|]?\s*(?:source|来源)\s*[:：]\s*[^\]）|]+[\])）]?", "", item_text, flags=re.IGNORECASE).strip(" |—-")
            parts = [p.strip() for p in re.split(r"[:：|]", item_text, maxsplit=1)]
            if len(parts) == 2:
                metrics.append({"value": parts[0], "label": parts[1], "source": src})
            else:
                metrics.append({"value": item_text, "label": item_text, "source": src})
        elif any(tok in current_section for tok in ("plan", "pricing", "方案", "定价")):
            parts = [p.strip() for p in re.split(r"\|", item_text)]
            name = parts[0] if parts else item_text
            price_val: str | None = parts[1] if len(parts) >= 2 and parts[1] else None
            desc = parts[2] if len(parts) >= 3 else ""
            points = [x.strip() for x in parts[3].split(";") if x.strip()] if len(parts) >= 4 else []
            plans.append({"name": name, "price": price_val, "desc": desc, "points": points})
        elif any(tok in current_section for tok in ("doc", "guide", "指南", "文档")):
            parts = [p.strip() for p in re.split(r"[:：]", item_text, maxsplit=1)]
            if len(parts) == 2:
                docs_sections.append({"title": parts[0], "body": parts[1], "items": []})
            else:
                docs_sections.append({"title": f"使用说明 {len(docs_sections) + 1}", "body": item_text, "items": []})

    if fallback_brand and not data.get("brand"):
        data["brand"] = fallback_brand
    if landing:
        data["landing"] = landing
    if features:
        data["features"] = features
    if metrics:
        data["metrics"] = metrics
    if plans:
        data["plans"] = plans
    if docs_sections:
        data["docs_sections"] = docs_sections
    return data


def _load_brief_data(brief: str | Path | dict[str, Any]) -> dict[str, Any]:
    if isinstance(brief, dict):
        return json.loads(json.dumps(brief, ensure_ascii=False))
    p = Path(brief)
    if not p.exists():
        raise FileNotFoundError(f"简报文件不存在：{p}")
    if p.suffix.lower() == ".json":
        obj = read_json(p)
        if not isinstance(obj, dict):
            raise ValueError(f"简报 JSON 顶层必须是对象：{p}")
        return obj
    return _parse_brief_markdown(p.read_text(encoding="utf-8"), fallback_brand=p.stem)


def _normalize_brief(brief_data: dict[str, Any], *, production_mode: bool = True) -> dict[str, Any]:
    brand = str(brief_data.get("brand") or "").strip() or "未命名品牌"
    positioning = str(brief_data.get("tagline") or brief_data.get("positioning") or "").strip()
    audience = str(brief_data.get("audience") or "").strip()

    landing_cfg = brief_data.get("landing") if isinstance(brief_data.get("landing"), dict) else {}
    pricing_cfg = brief_data.get("pricing") if isinstance(brief_data.get("pricing"), dict) else {}
    docs_cfg = brief_data.get("docs") if isinstance(brief_data.get("docs"), dict) else {}

    landing_title = str(landing_cfg.get("title") or "").strip() or (
        f"{brand}：{positioning}" if positioning else f"{brand} 产品与服务首页"
    )
    landing_subtitle = str(landing_cfg.get("subtitle") or "").strip() or (
        f"面向{audience}，{positioning}" if (audience and positioning)
        else (f"面向{audience}，提供清晰可落地的 {brand} 核心能力。" if audience
              else (positioning or f"了解 {brand} 的核心能力、适用方案与使用方式。"))
    )

    pricing_title = str(pricing_cfg.get("title") or "").strip() or f"{brand} 方案与定价"
    pricing_subtitle = str(pricing_cfg.get("subtitle") or "").strip() or (
        f"面向{audience}，对比 {brand} 各版本权益与服务范围。" if audience
        else f"对比 {brand} 各版本权益与服务范围，选择适合当前阶段的方案。"
    )

    docs_title = str(docs_cfg.get("title") or "").strip() or f"{brand} 使用指南"
    docs_subtitle = str(docs_cfg.get("subtitle") or "").strip() or (
        f"帮助{audience}快速上手 {brand} 的核心流程与常见问题。" if audience
        else f"从快速开始到日常操作，查阅 {brand} 的完整使用指引。"
    )

    cta_url_raw = str(landing_cfg.get("cta_url") or "pricing.html").strip()
    cta_url = cta_url_raw if (cta_url_raw and not cta_url_raw.startswith("#")) else "pricing.html"
    cta_label = str(landing_cfg.get("cta_label") or ("查看方案与定价" if cta_url == "pricing.html" else "查阅使用指南")).strip()

    raw_features = landing_cfg.get("features") if landing_cfg.get("features") is not None else brief_data.get("features")
    features: list[dict[str, str]] = []
    if isinstance(raw_features, list):
        for f in raw_features:
            if isinstance(f, dict):
                features.append({
                    "tag": str(f.get("tag") or "核心能力").strip(),
                    "title": str(f.get("title") or "").strip() or "核心模块",
                    "desc": str(f.get("desc") or "").strip(),
                })
            elif isinstance(f, str) and f.strip():
                features.append({"tag": "核心能力", "title": f.strip(), "desc": ""})

    raw_metrics = landing_cfg.get("metrics") if landing_cfg.get("metrics") is not None else brief_data.get("metrics")
    verified_metrics: list[dict[str, str]] = []
    render_metrics: list[dict[str, str]] = []
    pending_confirmation: list[dict[str, str]] = []

    if isinstance(raw_metrics, list) and raw_metrics:
        for idx, m in enumerate(raw_metrics):
            if not isinstance(m, dict):
                continue
            val = str(m.get("value") or "").strip()
            lbl = str(m.get("label") or "").strip()
            src = str(m.get("source") or "").strip()
            if src:
                entry = {"value": val, "label": lbl, "source": src}
                verified_metrics.append(entry)
                render_metrics.append(entry)
            else:
                if production_mode:
                    pending_confirmation.append({
                        "field": f"landing.metrics[{idx}]",
                        "reason": f"指标「{lbl or val}」缺少 source 来源字段，正式交付模式下已省略。",
                    })
                else:
                    render_metrics.append({"value": val, "label": lbl, "source": ""})
                    pending_confirmation.append({
                        "field": f"landing.metrics[{idx}]",
                        "reason": f"指标「{lbl or val}」缺少 source 来源字段，建议正式交付前补充。",
                    })
    else:
        if production_mode:
            pending_confirmation.append({
                "field": "landing.metrics",
                "reason": "未提供带 source 来源的业务指标，正式交付模式下已省略指标带。",
            })
        else:
            render_metrics = [
                {"value": "示例 3 步", "label": "核心流程引导", "source": ""},
                {"value": "双模式", "label": "浅色与深色自动适配", "source": ""},
                {"value": "离线可用", "label": "零外部 CDN 依赖", "source": ""},
            ]

    raw_plans = pricing_cfg.get("plans") if pricing_cfg.get("plans") is not None else brief_data.get("plans")
    render_plans: list[dict[str, Any]] = []
    if isinstance(raw_plans, list) and raw_plans:
        for idx, p in enumerate(raw_plans):
            if not isinstance(p, dict):
                continue
            name = str(p.get("name") or f"方案 {idx + 1}").strip()
            desc = str(p.get("desc") or "").strip()
            price_text = ""
            if p.get("price") not in (None, ""):
                price_text = str(p["price"]).strip()
            elif p.get("monthly") not in (None, ""):
                price_text = f"¥{p['monthly']} / 月"
            elif p.get("annual") not in (None, ""):
                price_text = f"¥{p['annual']} / 年"
            if not price_text and production_mode:
                pending_confirmation.append({
                    "field": f"pricing.plans[{idx}]",
                    "reason": f"方案「{name}」未提供真实价格，已显示待确认报价。",
                })
            raw_pts = p.get("points") or []
            pts = [str(x).strip() for x in raw_pts if str(x).strip()] if isinstance(raw_pts, list) else []
            render_plans.append({
                "name": name,
                "desc": desc,
                "price_text": price_text,
                "featured": bool(p.get("featured")),
                "cta_label": str(p.get("cta_label") or p.get("cta") or "查看使用指南").strip(),
                "cta_url": str(p.get("cta_url") or "docs.html").strip() or "docs.html",
                "points": pts,
            })
    else:
        if production_mode:
            pending_confirmation.append({
                "field": "pricing.plans",
                "reason": "未提供真实定价方案，正式交付模式下已展示待配置占位并隐藏虚构价格。",
            })
        else:
            render_plans = [
                {
                    "name": "基础版",
                    "desc": f"适合个人或小团队体验 {brand}",
                    "price_text": "待按报价单配置",
                    "featured": False,
                    "cta_label": "查阅使用指南",
                    "cta_url": "docs.html",
                    "points": ["核心功能可用", "离线文档查阅"],
                },
                {
                    "name": "团队版",
                    "desc": f"适合多成员协作使用 {brand}",
                    "price_text": "待按报价单配置",
                    "featured": True,
                    "cta_label": "查阅使用指南",
                    "cta_url": "docs.html",
                    "points": ["包含基础版全部能力", "支持团队共享流程"],
                },
            ]

    raw_faqs = pricing_cfg.get("faqs") if pricing_cfg.get("faqs") is not None else brief_data.get("faqs")
    faqs: list[tuple[str, str]] = []
    if isinstance(raw_faqs, list):
        for item in raw_faqs:
            if isinstance(item, dict) and item.get("q") and item.get("a"):
                faqs.append((str(item["q"]).strip(), str(item["a"]).strip()))
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                faqs.append((str(item[0]).strip(), str(item[1]).strip()))

    raw_docs = docs_cfg.get("sections") if docs_cfg.get("sections") is not None else brief_data.get("docs_sections")
    docs_sections: list[dict[str, Any]] = []
    if isinstance(raw_docs, list):
        for idx, s in enumerate(raw_docs):
            if isinstance(s, dict):
                raw_items = s.get("items") or []
                items = [str(x).strip() for x in raw_items if str(x).strip()] if isinstance(raw_items, list) else []
                docs_sections.append({
                    "title": str(s.get("title") or f"章节 {idx + 1}").strip(),
                    "body": str(s.get("body") or s.get("content") or "").strip(),
                    "items": items,
                    "code": str(s.get("code") or "").strip(),
                })
            elif isinstance(s, str) and s.strip():
                docs_sections.append({"title": f"章节 {idx + 1}", "body": s.strip(), "items": [], "code": ""})

    return {
        "brand": brand,
        "positioning": positioning,
        "audience": audience,
        "palette": brief_data.get("palette"),
        "seed": brief_data.get("seed"),
        "landing": {
            "title": landing_title,
            "subtitle": landing_subtitle,
            "cta_label": cta_label,
            "cta_url": cta_url,
            "features": features,
            "metrics": render_metrics,
        },
        "pricing": {
            "title": pricing_title,
            "subtitle": pricing_subtitle,
            "plans": render_plans,
            "faqs": faqs,
        },
        "docs": {
            "title": docs_title,
            "subtitle": docs_subtitle,
            "sections": docs_sections,
        },
        "verified_metrics": verified_metrics,
        "pending_confirmation": pending_confirmation,
    }


def _brief_site_extra_css() -> str:
    return """
.nav-link.active {
  background: var(--surface-alt);
  color: var(--fg);
  font-weight: 600;
  border: 1px solid var(--border);
}
.brief-hero {
  padding: 44px 0 32px;
  border-bottom: 1px solid var(--border);
}
.brief-hero h1 {
  font-size: clamp(1.75rem, 3.3vw, 2.6rem);
  letter-spacing: -0.02em;
  max-width: 34ch;
  text-wrap: balance;
}
.brief-lead {
  font-size: 1.0625rem;
  max-width: 60ch;
  margin-bottom: 24px;
}
.cta-row { display: flex; flex-wrap: wrap; gap: 12px; }
.brief-section { padding: 36px 0; }
.brief-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 260px), 1fr));
  gap: 20px;
}
.metric-band {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 200px), 1fr));
  gap: 16px;
  padding: 24px 0;
  border-bottom: 1px solid var(--border);
}
.metric-val { font-size: 1.75rem; font-weight: 700; color: var(--fg); }
.metric-lbl { font-size: 0.9375rem; color: var(--fg-sec); margin-top: 4px; }
.metric-src { font-size: 0.875rem; color: var(--fg-muted); margin-top: 2px; }
.plan-card { display: flex; flex-direction: column; }
.plan-card > .badge { align-self: flex-start; width: fit-content; }
.plan-card > .btn { align-self: flex-start; }
.plan-featured { border: 2px solid var(--accent-btn-bg); box-shadow: var(--elevation-md); }
.plan-price { font-size: 1.5rem; font-weight: 700; color: var(--fg); margin: 8px 0 14px; }
.clean-list { margin: 0 0 20px; padding-left: 20px; color: var(--fg-sec); }
.clean-list li { margin-bottom: 8px; }
.doc-section-card { margin-bottom: 18px; }
.code-pre {
  background: var(--surface-alt);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  padding: 14px 16px;
  overflow-x: auto;
  font-size: 0.875rem;
  color: var(--fg);
}
.cta-banner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding: 24px;
  border-radius: var(--radius-lg);
  background: var(--surface);
  border: 1px solid var(--border-strong);
}
.faq-stack { display: flex; flex-direction: column; gap: 12px; }
.faq-item {
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  background: var(--surface);
  padding: 4px 16px;
}
.faq-summary {
  min-height: 44px;
  display: flex;
  align-items: center;
  font-weight: 600;
  color: var(--fg);
  cursor: pointer;
}
.faq-answer { margin: 4px 0 14px; }
.site-footer-links {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  margin-top: 8px;
}
.site-footer-links a {
  min-height: 44px;
  display: inline-flex;
  align-items: center;
  color: var(--fg-sec);
}
@media (max-width: 760px) {
  .brief-hero { padding: 28px 0 24px; }
  .brief-grid { grid-template-columns: 1fr; }
}
"""


def _brief_site_header(brand: str, active_page: str) -> str:
    esc_brand = html.escape(brand)
    mark = html.escape(brand[:1] if brand else "站")
    links = "".join(
        f'<a class="nav-link{" active" if href == active_page else ""}" href="{href}"'
        f'{" aria-current=\"page\"" if href == active_page else ""}>{label}</a>'
        for href, label in _BRIEF_PAGES
    )
    return f"""<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="index.html"><span class="brand-mark">{mark}</span><span>{esc_brand}</span></a>
    <nav class="nav-group" aria-label="主导航">
      {links}
      <button type="button" class="btn" id="yfThemeToggle" aria-pressed="false">切换深色</button>
    </nav>
  </div>
</header>"""


def _brief_site_footer(brand: str) -> str:
    esc_brand = html.escape(brand)
    links = "".join(f'<a href="{href}">{label}</a>' for href, label in _BRIEF_PAGES)
    return f"""<footer class="site-footer">
  <div class="container">
    <div>{esc_brand} · 离线多页站点交付</div>
    <div class="site-footer-links">{links}</div>
  </div>
</footer>"""


def _render_brief_landing_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["landing"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])
    cta_url = html.escape(cfg["cta_url"])
    cta_label = html.escape(cfg["cta_label"])
    secondary_url = "docs.html" if cfg["cta_url"] != "docs.html" else "pricing.html"
    secondary_label = "查阅使用指南" if secondary_url == "docs.html" else "查看方案与定价"

    metrics_html = ""
    if cfg["metrics"]:
        items = "".join(
            '<div class="card">'
            f'<div class="metric-val num">{html.escape(m["value"])}</div>'
            f'<div class="metric-lbl">{html.escape(m["label"])}</div>'
            + (f'<div class="metric-src">来源：{html.escape(m["source"])}</div>' if m.get("source") else "")
            + "</div>"
            for m in cfg["metrics"]
        )
        metrics_html = f'<section class="metric-band" aria-label="业务指标">{items}</section>'

    if cfg["features"]:
        feat_cards = "".join(
            '<article class="card">'
            f'<span class="eyebrow">{html.escape(f["tag"])}</span>'
            f'<h3>{html.escape(f["title"])}</h3>'
            + (f'<p>{html.escape(f["desc"])}</p>' if f.get("desc") else "")
            + "</article>"
            for f in cfg["features"]
        )
    else:
        feat_cards = (
            '<article class="card">'
            '<h3>核心能力待补充</h3>'
            f'<p>请在品牌简报中补充 {esc_brand} 的核心特性列表（features）。</p>'
            '</article>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "index.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand}</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="{cta_url}">{cta_label}</a>
      <a class="btn" href="{secondary_url}">{secondary_label}</a>
    </div>
  </section>

  {metrics_html}

  <section class="brief-section">
    <h2>核心能力</h2>
    <div class="brief-grid">{feat_cards}</div>
  </section>

  <section class="brief-section">
    <div class="cta-banner">
      <div>
        <h2>下一步</h2>
        <p style="margin:0;">查看 {esc_brand} 的方案对比或快速阅读使用指南。</p>
      </div>
      <div class="cta-row">
        <a class="btn btn-primary" href="pricing.html">查看方案与定价</a>
        <a class="btn" href="docs.html">查阅使用指南</a>
      </div>
    </div>
  </section>
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_brief_pricing_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["pricing"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])

    if cfg["plans"]:
        cards = []
        for p in cfg["plans"]:
            pts = "".join(f"<li>{html.escape(x)}</li>" for x in p["points"])
            price_display = html.escape(p["price_text"]) if p["price_text"] else "待确认报价"
            badge = '<span class="badge badge-accent">推荐方案</span>' if p["featured"] else '<span class="badge badge-neutral">标准方案</span>'
            p_cta_url = p["cta_url"] if (p["cta_url"] and not p["cta_url"].startswith("#")) else "docs.html"
            cards.append(
                f'<article class="card plan-card{" plan-featured" if p["featured"] else ""}">'
                f'{badge}'
                f'<h3 style="margin-top:12px;">{html.escape(p["name"])}</h3>'
                + (f'<p>{html.escape(p["desc"])}</p>' if p["desc"] else "")
                + f'<div class="plan-price num">{price_display}</div>'
                + (f'<ul class="clean-list">{pts}</ul>' if pts else "")
                + f'<a class="btn{" btn-primary" if p["featured"] else ""}" style="margin-top:auto;" href="{html.escape(p_cta_url)}">{html.escape(p["cta_label"])}</a>'
                + "</article>"
            )
        plans_html = f'<div class="brief-grid">{"".join(cards)}</div>'
    else:
        plans_html = (
            '<article class="card">'
            '<h3>待配置真实定价方案</h3>'
            f'<p>当前未提供 {esc_brand} 的正式定价来源（pricing.plans），为避免虚构价格已隐藏模板数字。请补充简报后重新生成。</p>'
            '<a class="btn" href="docs.html">前往使用指南</a>'
            '</article>'
        )

    faq_section = ""
    if cfg["faqs"]:
        faq_items = "".join(
            '<details class="faq-item">'
            f'<summary class="faq-summary">{html.escape(q)}</summary>'
            f'<p class="faq-answer">{html.escape(a)}</p>'
            '</details>'
            for q, a in cfg["faqs"]
        )
        faq_section = f'<section class="brief-section"><h2>常见问题</h2><div class="faq-stack">{faq_items}</div></section>'

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "pricing.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand} · 方案与定价</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="docs.html">查阅使用指南</a>
      <a class="btn" href="index.html">返回首页</a>
    </div>
  </section>

  <section class="brief-section">
    <h2>方案一览</h2>
    {plans_html}
  </section>

  {faq_section}
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def _render_brief_docs_html(bundle: dict[str, Any], norm: dict[str, Any]) -> str:
    brand = norm["brand"]
    esc_brand = html.escape(brand)
    cfg = norm["docs"]
    esc_title = html.escape(cfg["title"])
    esc_sub = html.escape(cfg["subtitle"])

    if cfg["sections"]:
        sec_blocks = []
        for s in cfg["sections"]:
            items_html = (
                '<ul class="clean-list">' + "".join(f"<li>{html.escape(i)}</li>" for i in s["items"]) + "</ul>"
                if s["items"] else ""
            )
            code_html = f'<pre class="code-pre"><code>{html.escape(s["code"])}</code></pre>' if s.get("code") else ""
            sec_blocks.append(
                '<article class="card doc-section-card">'
                f'<h2>{html.escape(s["title"])}</h2>'
                + (f'<p>{html.escape(s["body"])}</p>' if s["body"] else "")
                + items_html
                + code_html
                + "</article>"
            )
        docs_body = "".join(sec_blocks)
    else:
        docs_body = (
            '<article class="card doc-section-card">'
            f'<h2>快速开始使用 {esc_brand}</h2>'
            f'<p>先在首页确认 {esc_brand} 的核心能力定位，再前往方案页核对所需版本。</p>'
            '<ul class="clean-list">'
            '<li>第一步：阅读首页了解核心适用场景</li>'
            '<li>第二步：在方案与定价页确认可用权益</li>'
            '<li>第三步：联系团队补充正式操作文档（docs.sections）</li>'
            '</ul>'
            '</article>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc_title} — {esc_brand}</title>
<style>
{_shared_base_css(bundle)}
{_brief_site_extra_css()}
</style>
</head>
<body>
{_brief_site_header(brand, "docs.html")}
<main class="container">
  <section class="brief-hero">
    <span class="eyebrow">{esc_brand} · 使用指南</span>
    <h1>{esc_title}</h1>
    <p class="brief-lead">{esc_sub}</p>
    <div class="cta-row">
      <a class="btn btn-primary" href="pricing.html">查看方案与定价</a>
      <a class="btn" href="index.html">返回首页</a>
    </div>
  </section>

  <section class="brief-section">
    {docs_body}
  </section>
</main>
{_brief_site_footer(brand)}
<script>{_THEME_TOGGLE_JS}</script>
</body>
</html>
"""


def audit_brief_site_consistency(
    out_dir: str | Path,
    brief_data: dict[str, Any],
    *,
    production_mode: bool = True,
    verified_metrics: list[dict[str, Any]] | None = None,
    pending_confirmation: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """跨页一致性审计纯函数：核验 3 页存在性、独立主标题、品牌覆盖、相对链接闭合与正式模式零样例泄漏。"""
    target_dir = Path(out_dir).resolve()
    brand = str(brief_data.get("brand") or "").strip()
    pages_report: dict[str, Any] = {}
    h1_titles: list[str] = []
    broken_links: list[dict[str, str]] = []
    sample_leaks: list[dict[str, str]] = []
    all_exist = True
    all_have_brand = True
    any_cliche = False

    for fname, _label in _BRIEF_PAGES:
        fpath = target_dir / fname
        if not fpath.exists():
            all_exist = False
            pages_report[fname] = {"exists": False, "title_h1": "", "has_brand": False, "cliche_hits": [], "links_checked": 0}
            continue

        raw_html = fpath.read_text(encoding="utf-8")
        plain_text = _strip_html_tags(raw_html)
        m_h1 = re.search(r"<h1\b[^>]*>(.*?)</h1>", raw_html, re.IGNORECASE | re.DOTALL)
        h1_text = _strip_html_tags(m_h1.group(1)) if m_h1 else ""
        if h1_text:
            h1_titles.append(h1_text)

        has_brand = bool(brand) and (brand in plain_text)
        if brand and not has_brand:
            all_have_brand = False

        cliche_hits = [pat for pat in _BRIEF_CLICHE_PATTERNS if pat in plain_text]
        if cliche_hits:
            any_cliche = True

        hrefs = re.findall(r'<a\b[^>]*\bhref=["\']([^"\']*)["\']', raw_html, re.IGNORECASE)
        checked = 0
        for href in hrefs:
            clean = href.strip()
            if clean.startswith(("http://", "https://", "mailto:", "tel:")):
                continue
            checked += 1
            if clean == "#" or clean.startswith("#") or not clean:
                broken_links.append({"page": fname, "href": clean, "reason": "dangling_or_empty_anchor"})
                continue
            rel_only = clean.split("#", 1)[0].split("?", 1)[0]
            resolved = (target_dir / rel_only).resolve()
            if not resolved.exists() or not str(resolved).startswith(str(target_dir)):
                broken_links.append({"page": fname, "href": clean, "reason": "target_missing"})

        if production_mode:
            for tok in _BRIEF_SAMPLE_LEAK_TOKENS:
                if tok in plain_text:
                    sample_leaks.append({"page": fname, "token": tok})

        pages_report[fname] = {
            "exists": True,
            "title_h1": h1_text,
            "has_brand": has_brand,
            "cliche_hits": cliche_hits,
            "links_checked": checked,
        }

    distinct_titles = len(h1_titles) == len(_BRIEF_PAGES) and len(set(h1_titles)) == len(_BRIEF_PAGES)
    consistency_ok = (
        all_exist
        and all_have_brand
        and distinct_titles
        and (not any_cliche)
        and (len(broken_links) == 0)
        and (len(sample_leaks) == 0)
    )

    return {
        "consistency_ok": consistency_ok,
        "brand": brand,
        "production_mode": bool(production_mode),
        "distinct_titles": distinct_titles,
        "pages": pages_report,
        "broken_links": broken_links,
        "sample_leaks": sample_leaks,
        "verified_metrics": list(verified_metrics or []),
        "pending_confirmation": list(pending_confirmation or []),
    }


def build_brief_site(
    brief: str | Path | dict[str, Any],
    out_dir: str | Path,
    *,
    palette_name: str | None = None,
    seed_hex: str | None = None,
    seed_scheme: str = "tonal",
    production_mode: bool = True,
) -> dict[str, Any]:
    """从品牌简报（JSON/MD/dict）一键生成共享 OKLCH/seed 令牌的三页联动离线站并输出一致性审计报告。"""
    brief_data = _load_brief_data(brief)
    norm = _normalize_brief(brief_data, production_mode=bool(production_mode))

    resolved_seed = seed_hex or (str(norm["seed"]).strip() if norm.get("seed") else None)
    resolved_palette = palette_name or (str(norm["palette"]).strip() if norm.get("palette") else "warm-editorial")
    bundle = _resolve_dual_theme(
        palette_name=resolved_palette,
        seed_hex=resolved_seed,
        seed_scheme=seed_scheme,
    )

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    index_path = target_dir / "index.html"
    pricing_path = target_dir / "pricing.html"
    docs_path = target_dir / "docs.html"
    audit_path = target_dir / "brief_site_audit.json"

    index_path.write_text(_render_brief_landing_html(bundle, norm), encoding="utf-8")
    pricing_path.write_text(_render_brief_pricing_html(bundle, norm), encoding="utf-8")
    docs_path.write_text(_render_brief_docs_html(bundle, norm), encoding="utf-8")

    audit = audit_brief_site_consistency(
        target_dir,
        brief_data,
        production_mode=bool(production_mode),
        verified_metrics=norm["verified_metrics"],
        pending_confirmation=norm["pending_confirmation"],
    )
    write_json(audit_path, audit)

    return {
        "ok": True,
        "consistency_ok": audit["consistency_ok"],
        "brand": norm["brand"],
        "palette": bundle["source"],
        "seed": bundle["seed_hex"],
        "production_mode": bool(production_mode),
        "files": {
            "index_html": str(index_path),
            "pricing_html": str(pricing_path),
            "docs_html": str(docs_path),
            "audit_json": str(audit_path),
        },
        "broken_links": audit["broken_links"],
        "sample_leaks": audit["sample_leaks"],
        "verified_metrics": audit["verified_metrics"],
        "pending_confirmation": audit["pending_confirmation"],
        "audit": audit,
    }


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(
        description="yf-design UI 审美设计系统工具箱：W3C DTCG 多端令牌、React/Vue 3 无障碍组件套件、离线交互文档站与改版前后对比看板"
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_tok = sub.add_parser("tokens", help="导出 W3C DTCG JSON、CSS 变量、Tailwind v4、多端令牌与离线规范书")
    p_tok.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_tok.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_tok.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_tok.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_tok.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_tok.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_tok.add_argument("--font-style", help="字体预设名")
    p_tok.add_argument("--brand", default="清禾设计系统", help="品牌或系统名称")
    p_tok.add_argument("--formats", help="多端令牌格式（逗号分隔：scss,figma,swift,android 或 all）")
    p_tok.add_argument("--react", action="store_true", help="一并导出生产级 React + TypeScript 无障碍组件套件与 preview.html")
    p_tok.add_argument("--vue", action="store_true", help="一并导出生产级 Vue 3 无障碍组件套件与 vue-preview.html")
    p_tok.add_argument("--docs", action="store_true", help="一并导出离线交互式 Design System 文档站（design-system-docs.html）")
    p_tok.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_rk = sub.add_parser("react-kit", help="导出生产级 React + TypeScript 无障碍组件套件与离线预览页")
    p_rk.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_rk.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_rk.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_rk.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_rk.add_argument("--brand", default="YF Design System", help="品牌或系统名称")
    p_rk.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_vk = sub.add_parser("vue-kit", help="导出生产级 Vue 3 <script setup lang='ts'> 无障碍组件套件与离线预览页")
    p_vk.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_vk.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_vk.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_vk.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_vk.add_argument("--brand", default="YF Design System", help="品牌或系统名称")
    p_vk.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_docs = sub.add_parser("docs", help="导出全部多端令牌与离线交互式 Design System 文档站")
    p_docs.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_docs.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_docs.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_docs.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_docs.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_docs.add_argument("--reference-image", type=Path, help="标杆参考图路径（自动抽色）")
    p_docs.add_argument("--font-style", help="字体预设名")
    p_docs.add_argument("--brand", default="清禾设计系统", help="品牌或系统名称")
    p_docs.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_wc = sub.add_parser("web-components", help="导出零框架原生 Web Components（Shadow DOM）组件库与离线演示页")
    p_wc.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_wc.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_wc.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_wc.add_argument("--brand", default="yf-design", help="品牌或系统名称")
    p_wc.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_scf = sub.add_parser("scaffold", help="生成反 AI 味离线双模式 UI 页面骨架")
    p_scf.add_argument("template", choices=UI_TEMPLATES, help="页面骨架模板名")
    p_scf.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")
    p_scf.add_argument("--title", default="", help="页面主标题")
    p_scf.add_argument("--subtitle", default="", help="页面副标题")
    p_scf.add_argument("--brand", default="清禾工坊", help="品牌名称")
    p_scf.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_scf.add_argument("--accent", help="自定义品牌强调色 #RRGGBB")
    p_scf.add_argument("--reference-image", type=Path, help="标杆参考图路径")
    p_scf.add_argument("--font-style", help="字体预设名")
    p_scf.add_argument("--spec", type=Path, help="可选：JSON 内容覆盖文件")
    p_scf.add_argument(
        "--production",
        action="store_true",
        help="正式交付模式：缺失真实来源的样例业绩指标不自动填入模板数字，改为隐藏并列入待确认清单",
    )
    p_scf.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_cmp = sub.add_parser("compare", help="对改版前后 HTML 执行双层审计并生成对比看板")
    p_cmp.add_argument("before", type=Path, help="改版前 HTML 文件路径")
    p_cmp.add_argument("after", type=Path, help="改版后 HTML 文件路径")
    p_cmp.add_argument("--out-dir", type=Path, required=True, help="对比看板输出目录")
    p_cmp.add_argument("--title", default="网页视觉诊断与改版前后对比报告", help="报告标题")
    p_cmp.add_argument("--palette", default="warm-editorial", help="看板色板名")
    p_cmp.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_em = sub.add_parser("email", help="生成 MJML 级跨客户端安全响应式邮件 HTML")
    p_em.add_argument("--spec", type=Path, help="可选：JSON 邮件内容配置")
    p_em.add_argument("--brand", help="品牌名称")
    p_em.add_argument("--title", help="邮件主标题")
    p_em.add_argument("--lead", help="邮件导语")
    p_em.add_argument("--cta-label", help="主按钮文案")
    p_em.add_argument("--cta-url", help="主按钮链接")
    p_em.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_em.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_em.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_em.add_argument("--out", type=Path, required=True, help="输出 HTML 路径")
    p_em.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_ct = sub.add_parser("compile-tokens", help="Style Dictionary 级六端 W3C DTCG 令牌编译器（支持别名解析与环路检测）")
    p_ct.add_argument("input", type=Path, help="输入 W3C DTCG JSON 路径")
    p_ct.add_argument("--out-dir", type=Path, required=True, help="六端编译产物输出目录")
    p_ct.add_argument("--brand", default="Studio", help="品牌名称")
    p_ct.add_argument("--formats", help="输出格式（逗号分隔：css,tailwind,scss,figma,swift,android 或 all）")
    p_ct.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_st = sub.add_parser("states", help="导出 Radix/shadcn 级企业 6 状态交互矩阵套件与三端组件源码")
    p_st.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_st.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_st.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_st.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_st.add_argument("--brand", default="Studio", help="品牌名称")
    p_st.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_pg = sub.add_parser("playground", help="生成离线 Storybook-lite 交互式组件演练场（playground.html）")
    p_pg.add_argument("--out-dir", type=Path, required=True, help="输出目录")
    p_pg.add_argument("--palette", default="warm-editorial", help="预设色板名")
    p_pg.add_argument("--seed", help="单种子色 #RRGGBB（启用动态 OKLCH 主题）")
    p_pg.add_argument("--brand", default="yf-design", help="品牌或系统名称")
    p_pg.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    p_bs = sub.add_parser("brief-site", help="从品牌简报（JSON/MD）一键生成三页联动离线站点并执行跨页一致性审计")
    p_bs.add_argument("brief", type=Path, help="品牌简报路径（.json 或 .md）")
    p_bs.add_argument("--out-dir", type=Path, required=True, help="三页站点输出目录")
    p_bs.add_argument("--palette", default=None, help="预设色板名（覆盖简报）")
    p_bs.add_argument("--seed", default=None, help="单种子色 #RRGGBB（覆盖简报，启用动态 OKLCH 主题）")
    p_bs.add_argument("--seed-scheme", default="tonal", choices=palette.SEED_SCHEMES, help="种子色和谐方案")
    p_bs.add_argument("--allow-sample", action="store_true", help="允许使用示例数据（关闭 production_mode）")
    p_bs.add_argument("--json", action="store_true", help="以 JSON 格式输出结果")

    args = parser.parse_args(argv)
    if args.cmd == "tokens":
        parsed_formats = _normalize_token_formats(args.formats) if args.formats else None
        if args.react and not args.vue and not args.docs and not parsed_formats and not args.seed:
            res = export_react_kit(
                args.out_dir,
                palette_name=args.palette,
                accent_hex=args.accent,
                reference_image=args.reference_image,
                brand_name=args.brand,
            )
            res["files"]["design_system_html"] = str(Path(args.out_dir).resolve() / "design-system.html")
        else:
            res = export_design_tokens(
                args.out_dir,
                palette_name=args.palette,
                accent_hex=args.accent,
                reference_image=args.reference_image,
                font_style=args.font_style,
                brand_name=args.brand,
                formats=parsed_formats,
                seed_hex=args.seed,
                seed_scheme=args.seed_scheme,
            )
            if args.react:
                rk = export_react_kit(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    brand_name=args.brand,
                )
                res["files"].update(rk["files"])
                res["components"] = rk["components"]
            if args.vue:
                vk = export_vue_kit(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    brand_name=args.brand,
                )
                res["files"].update(vk["files"])
                res["vue_components"] = vk["components"]
            if args.docs:
                dk = export_design_system_docs(
                    args.out_dir,
                    palette_name=args.palette,
                    accent_hex=args.accent,
                    reference_image=args.reference_image,
                    font_style=args.font_style,
                    brand_name=args.brand,
                    seed_hex=args.seed,
                    seed_scheme=args.seed_scheme,
                )
                res["files"].update(dk["files"])
    elif args.cmd == "react-kit":
        res = export_react_kit(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            brand_name=args.brand,
        )
    elif args.cmd == "vue-kit":
        res = export_vue_kit(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            brand_name=args.brand,
        )
    elif args.cmd == "docs":
        res = export_design_system_docs(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            font_style=args.font_style,
            brand_name=args.brand,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
        )
    elif args.cmd == "web-components":
        res = export_web_components(
            args.out_dir,
            palette_name=args.palette,
            accent_hex=args.accent,
            brand_name=args.brand,
        )
    elif args.cmd == "scaffold":
        spec_obj = read_json(args.spec) if args.spec else None
        res = scaffold_ui_page(
            args.template,
            args.out,
            title=args.title,
            subtitle=args.subtitle,
            brand=args.brand,
            palette_name=args.palette,
            accent_hex=args.accent,
            reference_image=args.reference_image,
            font_style=args.font_style,
            spec=spec_obj,
            production_mode=bool(args.production),
        )
    elif args.cmd == "email":
        spec_obj = read_json(args.spec) if args.spec else {}
        if not isinstance(spec_obj, dict):
            raise ValueError("--spec 必须是 JSON 对象。")
        if args.brand:
            spec_obj["brand"] = args.brand
        if args.title:
            spec_obj["title"] = args.title
        if args.lead:
            spec_obj["lead"] = args.lead
        if args.cta_label:
            spec_obj["cta_label"] = args.cta_label
        if args.cta_url:
            spec_obj["cta_url"] = args.cta_url
        res = build_responsive_email(
            spec_obj,
            args.out,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
        )
    elif args.cmd == "compile-tokens":
        res = compile_dtcg_tokens(
            args.input,
            args.out_dir,
            brand_name=args.brand,
            formats=args.formats,
        )
    elif args.cmd == "states":
        res = export_state_matrix(
            args.out_dir,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
            brand_name=args.brand,
        )
    elif args.cmd == "brief-site":
        res = build_brief_site(
            args.brief,
            args.out_dir,
            palette_name=args.palette,
            seed_hex=args.seed,
            seed_scheme=args.seed_scheme,
            production_mode=(not args.allow_sample),
        )
    elif args.cmd == "playground":
        res = build_component_playground(
            args.out_dir,
            palette_name=args.palette,
            brand_name=args.brand,
            seed=args.seed,
        )
    else:
        res = build_redesign_compare(
            args.before,
            args.after,
            args.out_dir,
            title=args.title,
            palette_name=args.palette,
        )

    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(f"[OK] ui-kit {args.cmd} 完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
