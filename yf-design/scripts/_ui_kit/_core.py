"""ui_kit 核心共享内核：双模式 OKLCH 主题、多端令牌生成与共享基础样式。"""
from __future__ import annotations

import html
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import quote

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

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
    design_md_path: Path | str | None = None,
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
    fonts_override: dict[str, str] = {}

    if seed_hex:
        light_pal = palette.generate_theme_from_seed(seed_hex, scheme=seed_scheme, polarity="light")
        dark_pal = palette.generate_theme_from_seed(seed_hex, scheme=seed_scheme, polarity="dark")
        accent = palette.nudge_away_from_tailwind(light_pal["accent"])
        resolved_seed_hex = str(light_pal["seed_hex"])
        resolved_seed_scheme = str(light_pal["scheme"])
        source_label = f"seed:{resolved_seed_hex}:{resolved_seed_scheme}"
    else:
        if design_md_path is not None:
            from .design_md import parse_design_md

            md_file = Path(design_md_path)
            if not md_file.is_file():
                raise FileNotFoundError(f"找不到 DESIGN.md 文件：{md_file}")
            parsed_md = parse_design_md(md_file.read_text(encoding="utf-8"))
            md_colors = parsed_md.get("colors") if isinstance(parsed_md.get("colors"), dict) else {}
            md_typo = parsed_md.get("typography") if isinstance(parsed_md.get("typography"), dict) else {}

            def _try_hex(v: Any) -> str | None:
                if not isinstance(v, str) or not v.strip():
                    return None
                try:
                    return palette.format_hex(v.strip())
                except Exception:
                    return None

            primary_hx = _try_hex(md_colors.get("primary") or md_colors.get("accent") or md_colors.get("brand"))
            if primary_hx:
                accent = palette.nudge_away_from_tailwind(primary_hx)
            else:
                resolved = palette.resolve_theme(palette_name=palette_name, font_style=fs_key)
                assert resolved is not None
                accent = palette.nudge_away_from_tailwind(resolved["accent"])

            bg_hx = _try_hex(md_colors.get("background") or md_colors.get("bg"))
            ink_hx = _try_hex(md_colors.get("text") or md_colors.get("fg") or md_colors.get("ink"))
            is_dark_primary = False
            if bg_hx:
                bg_L, _, _ = palette.hex_to_oklch(bg_hx)
                is_dark_primary = bg_L < 0.5
            if is_dark_primary:
                if bg_hx:
                    dark_bg = palette.nudge_away_from_tailwind(bg_hx)
                if ink_hx:
                    dark_ink = palette.nudge_away_from_tailwind(ink_hx)
            else:
                if bg_hx:
                    light_bg = palette.nudge_away_from_tailwind(bg_hx)
                if ink_hx:
                    light_ink = palette.nudge_away_from_tailwind(ink_hx)

            heading_raw = md_typo.get("heading")
            if isinstance(heading_raw, str) and heading_raw.strip():
                fonts_override["display"] = heading_raw.strip()
            body_raw = md_typo.get("body")
            if isinstance(body_raw, str) and body_raw.strip():
                fonts_override["sans"] = body_raw.strip()
            source_label = f"design-md:{md_file.name}"
        elif reference_image is not None:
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
    fonts = dict(palette.FONT_PRESETS[fs_key])
    if fonts_override:
        if "display" in fonts_override:
            h_val = fonts_override["display"]
            if "," not in h_val and not (h_val.startswith('"') or h_val.startswith("'")):
                h_val = f'"{h_val}"'
            fonts["display"] = f"{h_val}, {fonts['display']}"
        if "sans" in fonts_override:
            b_val = fonts_override["sans"]
            if "," not in b_val and not (b_val.startswith('"') or b_val.startswith("'")):
                b_val = f'"{b_val}"'
            fonts["sans"] = f"{b_val}, {fonts['sans']}"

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
