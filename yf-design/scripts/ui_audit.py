"""网页与应用 UI 静态审美、配色与无障碍门禁审计工具（融合 yf-aesthetic v1.4.0）。"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import (
    AI_PURPLE_BLUE_HEXES,
    TAILWIND_BANNED_HEXES,
    _parse_hex,
    contrast_ratio,
    detect_tailwind_hexes,
)

HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
EMOJI_SPAM_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
CLICHE_NAME_RE = re.compile(
    r"\b(Sarah Chen|Marcus Chen|Elena Vance|Alex Rivera|Acme Corp|QuantumTech|NexaFlow)\b|某某科技|示例公司",
    re.IGNORECASE,
)
OUTLINE_NONE_RE = re.compile(r"outline\s*:\s*(none|0)\b", re.IGNORECASE)
FOCUS_VISIBLE_RE = re.compile(r":focus-visible\b")
REDUCED_MOTION_RE = re.compile(r"prefers-reduced-motion\b")
ANIMATION_RE = re.compile(r"\b(animation|transition)\s*:", re.IGNORECASE)
TABULAR_NUMS_RE = re.compile(r"tabular-nums\b")
COLOR_SCHEME_RE = re.compile(r"color-scheme\s*:", re.IGNORECASE)
DARK_MEDIA_RE = re.compile(r"prefers-color-scheme\s*:\s*dark|data-theme\s*=\s*['\"]dark['\"]|\.dark\b", re.IGNORECASE)
BODY_FONT_SIZE_RE = re.compile(r"(?:body|html)\s*\{[^}]*font-size\s*:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE | re.DOTALL)
SMALL_TARGET_RE = re.compile(r"(?:button|a|\.btn|input)\s*\{[^}]*(?:width|height)\s*:\s*(\d+(?:\.\d+)?)px", re.IGNORECASE | re.DOTALL)
TEXT_EXTS = {".html", ".htm", ".css", ".scss", ".less", ".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte"}


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _normalize_hex(raw: str) -> str:
    s = raw.strip().lstrip("#").upper()
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    return s


def audit_file(path: Path) -> list[dict[str, Any]]:
    """对单个前端源文件执行 yf-aesthetic 16 条规则的静态可测项核查。"""
    text = path.read_text(encoding="utf-8", errors="replace")
    findings: list[dict[str, Any]] = []
    rel = str(path)

    # 1. Tailwind 默认原值 & AI 紫蓝默认配色（规则 08/09/10 + 反 AI 味）
    raw_hexes = [_normalize_hex(m.group(1)) for m in HEX_RE.finditer(text)]
    tw_hits = detect_tailwind_hexes(raw_hexes)
    if len(tw_hits) >= 3:
        first_hit = tw_hits[0]
        m = re.search(rf"#{first_hit}\b", text, re.IGNORECASE)
        line = _line_of_offset(text, m.start()) if m else 1
        findings.append({
            "rule": "08/09/10",
            "code": "tailwind-default-palette",
            "severity": "warn",
            "location": f"{rel}:{line}",
            "evidence": f"命中 {len(tw_hits)} 个 Tailwind 高频原值色：{', '.join('#' + h for h in tw_hits[:6])}",
            "fix": "用 palette.py 按 OKLCH 生成品牌十阶色板与微染中性灰，替换裸用 Tailwind 灰/蓝/橙色。",
            "retest": "重新运行 ui_audit.py，确认 tailwind-default-palette 命中数 < 3。",
        })
    purple_hits = sorted(set(raw_hexes) & AI_PURPLE_BLUE_HEXES)
    if len(purple_hits) >= 2:
        findings.append({
            "rule": "08",
            "code": "ai-purple-gradient",
            "severity": "warn",
            "location": f"{rel}:1",
            "evidence": f"同时出现 {len(purple_hits)} 个紫蓝科技默认色：{', '.join('#' + h for h in purple_hits[:4])}",
            "fix": "改用贴合题材的 60/30/10 策展色板，避免默认紫蓝渐变。",
            "retest": "复核主视觉与按钮色值，确保无默认紫蓝渐变。",
        })

    # 2. 正文字号下限 ≥16px（规则 03）
    for m in BODY_FONT_SIZE_RE.finditer(text):
        px = float(m.group(1))
        if px < 16.0:
            findings.append({
                "rule": "03",
                "code": "body-font-too-small",
                "severity": "error",
                "location": f"{rel}:{_line_of_offset(text, m.start())}",
                "evidence": f"body/html 正文字号为 {px:g}px，低于 16px 下限",
                "fix": "将正文字号提升至至少 16px，行高设在 1.4–1.6。",
                "retest": "检查计算样式 font-size >= 16px 且 200% 放大无截断。",
            })

    # 3. 焦点轮廓与无障碍交互（规则 13）
    if OUTLINE_NONE_RE.search(text) and not FOCUS_VISIBLE_RE.search(text):
        m = OUTLINE_NONE_RE.search(text)
        findings.append({
            "rule": "13",
            "code": "focus-outline-removed",
            "severity": "error",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "存在 outline: none/0 且未提供 :focus-visible 替代样式",
            "fix": "保留默认焦点轮廓或补充清晰高对比的 :focus-visible 边框/阴影。",
            "retest": "用 Tab / Shift+Tab 走查所有交互控件，确认焦点清晰且无遮挡。",
        })

    # 4. 动效尊重 prefers-reduced-motion（规则 16）
    if ANIMATION_RE.search(text) and not REDUCED_MOTION_RE.search(text):
        m = ANIMATION_RE.search(text)
        findings.append({
            "rule": "16",
            "code": "missing-reduced-motion",
            "severity": "warn",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "定义了 transition/animation 但缺少 @media (prefers-reduced-motion: reduce)",
            "fix": "增加 prefers-reduced-motion 降级媒体查询，高频操作取消非必要动画。",
            "retest": "在系统或 DevTools 启用减少动态效果后复测页面交互。",
        })

    # 5. 深色模式与 color-scheme（规则 12）
    if DARK_MEDIA_RE.search(text) and not COLOR_SCHEME_RE.search(text):
        m = DARK_MEDIA_RE.search(text)
        findings.append({
            "rule": "12",
            "code": "missing-color-scheme",
            "severity": "warn",
            "location": f"{rel}:{_line_of_offset(text, m.start()) if m else 1}",
            "evidence": "存在深色主题样式但未声明 color-scheme",
            "fix": "在根元素声明 color-scheme: light dark（或随主题切换），保证原生滚动条与表单控件同步。",
            "retest": "切换深浅模式核对原生输入框、滚动条、边框与焦点对比度。",
        })

    # 6. 触控区过小预警（规则 13：<24px）
    for m in SMALL_TARGET_RE.finditer(text):
        px = float(m.group(1))
        if 0 < px < 24.0:
            findings.append({
                "rule": "13",
                "code": "small-touch-target",
                "severity": "warn",
                "location": f"{rel}:{_line_of_offset(text, m.start())}",
                "evidence": f"交互控件声明尺寸 {px:g}px < 24×24 CSS px",
                "fix": "将触控区扩至至少 24×24 CSS px，或确认满足行内/间距例外。",
                "retest": "在 320px 窄屏与触控设备上复测点击热区。",
            })

    # 7. 反 AI 味：模板假名 / Emoji 堆砌
    cliche_m = CLICHE_NAME_RE.search(text)
    if cliche_m:
        findings.append({
            "rule": "workflow",
            "code": "ai-cliche-placeholder",
            "severity": "error",
            "location": f"{rel}:{_line_of_offset(text, cliche_m.start())}",
            "evidence": f"命中 AI 模板假名/假公司：{cliche_m.group(0)!r}",
            "fix": "替换为真实业务内容或用户确认的数据，勿编造占位名。",
            "retest": "全文检索确认无模板占位词残留。",
        })
    emojis = EMOJI_SPAM_RE.findall(text)
    if len(emojis) >= 4:
        findings.append({
            "rule": "workflow",
            "code": "emoji-spam",
            "severity": "warn",
            "location": f"{rel}:1",
            "evidence": f"检测到 {len(emojis)} 枚 Emoji 符号，疑似装饰性堆砌",
            "fix": "删除装饰性 Emoji，必要状态改用轮廓对齐的语义图标与文字。",
            "retest": "核对界面信息层级，确认无冗余装饰符号。",
        })

    # 8. 内联前背景色对 WCAG 精确核查（规则 14，不舍入）
    block_re = re.compile(r"\{([^{}]+)\}")
    for bm in block_re.finditer(text):
        body = bm.group(1)
        fg_m = re.search(r"(?<![-\w])color\s*:\s*(#[0-9a-fA-F]{3,6})\b", body, re.IGNORECASE)
        bg_m = re.search(r"background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6})\b", body, re.IGNORECASE)
        if fg_m and bg_m:
            fg_hex, bg_hex = fg_m.group(1), bg_m.group(1)
            ratio = contrast_ratio(_parse_hex(fg_hex), _parse_hex(bg_hex))
            if ratio < 4.5:
                findings.append({
                    "rule": "14",
                    "code": "low-contrast-pair",
                    "severity": "error" if ratio < 3.0 else "warn",
                    "location": f"{rel}:{_line_of_offset(text, bm.start())}",
                    "evidence": f"前景 {fg_hex} / 背景 {bg_hex} 实测对比度 {ratio:.2f}:1（普通文字门槛 ≥4.5:1，大字/控件 ≥3:1，不舍入）",
                    "fix": "拉大前景与背景 OKLCH 明度差，使普通文字 ≥4.5:1、大字及控件 ≥3:1。",
                    "retest": "用 palette.py 或渲染态工具复测合成背景后的精确对比度。",
                })

    return findings


def collect_targets(paths: list[Path]) -> list[Path]:
    files: list[Path] = []
    for p in paths:
        if p.is_file() and p.suffix.lower() in TEXT_EXTS:
            files.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in TEXT_EXTS:
                    if any(part in {"node_modules", ".git", "dist", ".yf-design-runtime", "__pycache__"} for part in child.parts):
                        continue
                    files.append(child)
    return files


def audit_paths(paths: list[Path]) -> dict[str, Any]:
    files = collect_targets(paths)
    findings: list[dict[str, Any]] = []
    for f in files:
        findings.extend(audit_file(f))
    errors = [item for item in findings if item["severity"] == "error"]
    warns = [item for item in findings if item["severity"] == "warn"]
    return {
        "files_scanned": len(files),
        "error_count": len(errors),
        "warning_count": len(warns),
        "ok": len(errors) == 0,
        "findings": findings,
        "notes": "静态源码核查不替代渲染态验证；透明度合成、渐变背景、320px 重排、200% 放大与焦点陷阱须结合浏览器实测（待实测项请另行确认）。",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design UI 审美、配色与无障碍静态门禁审计（yf-aesthetic 规则引擎）")
    parser.add_argument("targets", nargs="+", type=Path, help="要审计的 HTML/CSS/JS/TS/Vue 文件或目录")
    parser.add_argument("--strict", action="store_true", help="出现 error 或 warn 时返回非零退出码")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出审计报告")
    args = parser.parse_args(argv)

    missing = [str(p) for p in args.targets if not p.exists()]
    if missing:
        parser.exit(1, f"路径不存在：{', '.join(missing)}\n")

    report = audit_paths(args.targets)
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"已扫描 {report['files_scanned']} 个文件 | 错误 {report['error_count']} | 预警 {report['warning_count']}")
        for item in report["findings"]:
            print(f"[{item['severity'].upper()}][规则 {item['rule']}] {item['location']} — {item['evidence']} | 改法：{item['fix']}")
        print(report["notes"])

    if report["error_count"] > 0 or (args.strict and report["warning_count"] > 0):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
