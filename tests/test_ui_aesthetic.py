"""yf-aesthetic v1.4.0 完整 16 条规则（29 项反例门禁）与 ui_audit.py / palette.py 语义令牌单测。"""
from __future__ import annotations

from pathlib import Path
import sys
import tempfile
import unittest

REPO = Path(__file__).resolve().parents[1]
SKILL_DIR = REPO / "yf-design"
SCRIPTS = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS))

import palette
import ui_audit

UI_DOC = SKILL_DIR / "references" / "ui-aesthetic.md"
SKILL_ENTRY = SKILL_DIR / "SKILL.md"

WORKFLOW = (
    "不重读", "不重复调用", "组件", "主任务", "参考", "真实内容", "阅读页", "工具页", "遮住品牌",
    "仅按需出多案", "换构图", "窄屏", "阅读和键盘顺序", "不改文件", "同因合报", "file:line", "证据", "推算", "待实测",
)
RULES = (
    ("衬线或无衬线", "2–3", "小写字高", "汉字", "Display", "Text", "font-optical-sizing:auto"),
    ("1.25 倍", "16/20/25/31/39/49px", "留白"),
    ("至少 16px", "1.4–1.6", "1.1–1.2", "45–75", "52ch", "中文", "左对齐", "限宽", "孤字", "孤行",
     "按组换行", "独立编号块", "word-break:break-all", "text-wrap:balance"),
    ("Kerning", "AV/To/Ty", "字距", "末行"),
    ("基线", "轮廓", "升部", "降部", "引号", "项目符号"),
    ("font-variant-numeric:tabular-nums", "位数", "同列", "单位", "overflow-wrap:anywhere"),
    ("字体家族", "字号", "字重", "行高", "字距", "Sentence case", "letter-spacing"),
    ("60/30/10", "饱和", "关键操作"),
    ("50、100 至 900，步长 100", "OKLCH", "感知亮度"),
    ("品牌色相", "暖灰", "冷灰"),
    ("环境色", "明度", "透明度", "阴影", "同心"),
    ("深灰", "独立", "color-scheme", "边框", "焦点", "降饱和"),
    ("原生控件", "无障碍名称", "触控区", "24×24 CSS px", "间距、行内等例外", "默认、悬停、按下、聚焦、禁用", ":focus-visible", "Shift+Tab",
     "遮挡", "移入焦点", "双向 Tab 留在框内", "Esc 关闭", "归还焦点", "红色", "绿色", "文字、图标或形状", "保留输入",
     "aria-invalid", "aria-describedby", "定位首错", "清除过期错误"),
    ("实际背景", "透明", "渐变", "前景", "比值", "门槛", "不舍入", "普通文字 ≥4.5:1，", "18pt", "14pt", "≥3:1。", "图表"),
    ("text-secondary", "error", "success", "映射", "主题"),
    ("复用同版本", "只补缺项", "只复测受影响项", "灰度", "换行", "光学对齐", "视口", "320 CSS px",
     "200%", "空态", "位移", "高频操作免动画", "prefers-reduced-motion", "role=status", "不抢焦点"),
)


def _check_rules(text: str) -> None:
    intro_and_rules = text.split("## 配套可执行工具")[0]
    intro, *rules = intro_and_rules.split("\n- ")
    if len(rules) != 16:
        raise ValueError(f"规则应覆盖 01–16，实得 {len(rules)}")
    for term in WORKFLOW:
        if term not in intro:
            raise ValueError(f"流程缺少 {term}")
    for index, (rule, terms) in enumerate(zip(rules, RULES), 1):
        if not rule.startswith(f"{index:02d} "):
            raise ValueError(f"第 {index} 条编号错误")
        for term in terms:
            if term not in rule:
                raise ValueError(f"第 {index} 条缺少 {term}")


NEGATIVE_CASES = (
    ("- 01 ", ""),
    ("- 03 ", "- 02 "),
    ("主任务", ""),
    ("仅按需出多案", "默认出三案"),
    ("推算", ""),
    ("待实测", ""),
    ("52ch", "100ch"),
    ("按组换行", "截断"),
    ("独立编号块", "全部正文"),
    ("tabular-nums", "proportional-nums"),
    ("overflow-wrap:anywhere", "white-space:nowrap"),
    ("24×24 CSS px", "12×12 CSS px"),
    ("间距、行内等例外", "统一判失败"),
    ("双向 Tab 留在框内", "允许焦点逃逸"),
    ("归还焦点", "丢弃焦点"),
    ("保留输入", "清空输入"),
    ("aria-describedby", "仅靠红框"),
    ("清除过期错误", "保留旧错误"),
    ("不抢焦点", "移动焦点到每条更新"),
    ("阅读和键盘顺序", "截图"),
    ("4.5:1", "4.0:1"),
    ("4.5:1", "4.5:10"),
    ("≥3:1", "≥2:1"),
    ("不重复调用", "叠加调用"),
    ("只复测受影响项", "全量重跑"),
    ("prefers-reduced-motion", "motion"),
)


class UiAestheticAndPaletteTests(unittest.TestCase):
    def test_skill_entry_is_thin_and_valid(self) -> None:
        text = SKILL_ENTRY.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\nname: yf-design\n"))
        self.assertLessEqual(len(text.splitlines()), 80, "SKILL.md 须保持薄路由 ≤80 行以防上下文膨胀")
        for keyword in ("ui-aesthetic.md", "poster-build.md", "docx-paper.md", "tables-xlsx.md", "pdf-publish.md", "latex-paper.md", "image-and-figures.md"):
            self.assertIn(keyword, text)

    def test_yf_aesthetic_16_rules_and_negative_cases(self) -> None:
        text = UI_DOC.read_text(encoding="utf-8")
        _check_rules(text)
        for original, replacement in NEGATIVE_CASES:
            with self.subTest(original=original):
                bad = text.replace(original, replacement, 1)
                self.assertNotEqual(bad, text)
                with self.assertRaises(ValueError):
                    _check_rules(bad)

    def test_palette_tonal_scale_semantic_tokens_wcag_and_latex(self) -> None:
        tokens = palette.build_semantic_tokens("#1F5E51")
        self.assertEqual(set(tokens["light"]["accent_scale"].keys()), {"50", "100", "200", "300", "400", "500", "600", "700", "800", "900"})
        self.assertTrue(tokens["contrast_checks"]["light_body"]["pass"])
        self.assertTrue(tokens["contrast_checks"]["dark_body"]["pass"])
        self.assertIn("error", tokens["light"]["semantic"])
        self.assertIn("success", tokens["dark"]["semantic"])
        self.assertFalse(palette.check_wcag_contrast("#767776", "#FFFFFF")["pass"])
        self.assertTrue(palette.check_wcag_contrast("#767776", "#FFFFFF", large_text=True)["pass"])
        tex = palette.export_latex_xcolor(tokens["light"])
        self.assertIn(r"\definecolor{yfAccent}{HTML}", tex)
        series = palette.colorblind_safe_series(6, "#1F5E51")
        self.assertEqual(len(series), 6)
        self.assertEqual(palette.detect_tailwind_hexes(series), [])

    def test_ui_audit_catches_bad_css_and_passes_clean_html(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bad = root / "bad.html"
            bad.write_text(
                """<style>
                body { font-size: 13px; color: #777777; background: #999999; }
                .a { color: #0F172A; background: #1E293B; border-color: #EA580C; }
                .b { color: #6366F1; background: #A855F7; transition: all 0.3s; }
                button { outline: none; height: 18px; }
                .dark { background: #111; }
                </style><div>🚀💡🎯🔥 Sarah Chen</div>""",
                encoding="utf-8",
            )
            rep = ui_audit.audit_paths([bad])
            codes = {f["code"] for f in rep["findings"]}
            for expected in (
                "tailwind-default-palette",
                "ai-purple-gradient",
                "body-font-too-small",
                "focus-outline-removed",
                "missing-reduced-motion",
                "missing-color-scheme",
                "small-touch-target",
                "ai-cliche-placeholder",
                "emoji-spam",
                "low-contrast-pair",
            ):
                self.assertIn(expected, codes)
            self.assertFalse(rep["ok"])

            clean = root / "clean.html"
            clean.write_text(
                """<style>
                :root { color-scheme: light dark; }
                body { font-size: 16px; color: #1D1916; background: #F6F2EA; }
                button { min-height: 36px; transition: opacity 0.2s; }
                button:focus-visible { outline: 2px solid #B84A27; }
                @media (prefers-reduced-motion: reduce) { button { transition: none; } }
                </style><main><h1>真实产品标题</h1></main>""",
                encoding="utf-8",
            )
            clean_rep = ui_audit.audit_paths([clean])
            self.assertTrue(clean_rep["ok"])
            self.assertEqual(clean_rep["findings"], [])


if __name__ == "__main__":
    unittest.main()
