"""国内高校学位论文模板预设与章节/图表公式编号工具（纯标准库，单一真相源）。"""
from __future__ import annotations

import copy
import re
from typing import Any

DEFAULT_DECLARATION_ORIGINALITY = (
    "本人郑重声明：所呈交的学位论文，是本人在导师指导下，独立进行研究工作所取得的成果。"
    "除文中已经注明引用的内容外，本论文不含任何其他个人或集体已经发表或撰写过的作品成果。"
    "对本文的研究做出重要贡献的个人和集体，均已在文中以明确方式标明。"
    "本人完全意识到本声明的法律结果由本人承担。"
)

DEFAULT_DECLARATION_COPYRIGHT = (
    "本学位论文作者完全了解学校有关保留、使用学位论文的规定，同意学校保留并向国家有关部门或机构送交论文的复印件和电子版，"
    "允许论文被查阅和借阅。本人授权学校可以将本学位论文的全部或部分内容编入有关数据库进行检索，"
    "可以采用影印、缩印或扫描等复制手段保存和汇编本学位论文。"
)

THESIS_PRESETS: dict[str, dict[str, Any]] = {
    "cn-thesis": {
        "name": "cn-thesis",
        "label": "GB/T 7713.1-2006 通用高校学位论文",
        "university": "",
        "degree": "硕士学位论文",
        "header_text": "",
        "chapter_style": "arabic",
        "chapter_numbering": False,
        "number_sep": "-",
        "chapter_page_break": False,
        "chapter_align": "center",
        "margins_cm": {"top": 2.54, "bottom": 2.54, "left": 2.8, "right": 2.8},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": False,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": False,
        "default_declaration": False,
    },
    "cn-thesis-tsinghua": {
        "name": "cn-thesis-tsinghua",
        "label": "清华大学学位论文风格",
        "university": "清华大学",
        "degree": "硕士学位论文",
        "header_text": "清华大学硕士学位论文",
        "chapter_style": "arabic",
        "chapter_numbering": True,
        "number_sep": "-",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.5, "bottom": 2.5, "left": 2.5, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": False,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-pku": {
        "name": "cn-thesis-pku",
        "label": "北京大学学位论文风格",
        "university": "北京大学",
        "degree": "硕士学位论文",
        "header_text": "北京大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.54, "bottom": 2.54, "left": 2.8, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": False,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-zju": {
        "name": "cn-thesis-zju",
        "label": "浙江大学学位论文风格",
        "university": "浙江大学",
        "degree": "硕士学位论文",
        "header_text": "浙江大学学位论文",
        "chapter_style": "arabic",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.54, "bottom": 2.54, "left": 2.6, "right": 2.6},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-fudan": {
        "name": "cn-thesis-fudan",
        "label": "复旦大学学位论文风格",
        "university": "复旦大学",
        "degree": "硕士学位论文",
        "header_text": "复旦大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.54, "bottom": 2.54, "left": 3.0, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-sjtu": {
        "name": "cn-thesis-sjtu",
        "label": "上海交通大学学位论文风格",
        "university": "上海交通大学",
        "degree": "硕士学位论文",
        "header_text": "上海交通大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": "-",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.5, "bottom": 2.5, "left": 3.0, "right": 3.0},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-nju": {
        "name": "cn-thesis-nju",
        "label": "南京大学学位论文风格",
        "university": "南京大学",
        "degree": "硕士学位论文",
        "header_text": "南京大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.5, "bottom": 2.5, "left": 2.5, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-hit": {
        "name": "cn-thesis-hit",
        "label": "哈尔滨工业大学学位论文风格",
        "university": "哈尔滨工业大学",
        "degree": "硕士学位论文",
        "header_text": "哈尔滨工业大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": "-",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 3.0, "bottom": 2.5, "left": 2.8, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-xjtu": {
        "name": "cn-thesis-xjtu",
        "label": "西安交通大学学位论文风格",
        "university": "西安交通大学",
        "degree": "硕士学位论文",
        "header_text": "西安交通大学硕士学位论文",
        "chapter_style": "arabic",
        "chapter_numbering": True,
        "number_sep": "-",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.6, "bottom": 2.6, "left": 2.5, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-whu": {
        "name": "cn-thesis-whu",
        "label": "武汉大学学位论文风格",
        "university": "武汉大学",
        "degree": "硕士学位论文",
        "header_text": "武汉大学硕士学位论文",
        "chapter_style": "chinese",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.5, "bottom": 2.5, "left": 2.5, "right": 2.5},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
    "cn-thesis-ustc": {
        "name": "cn-thesis-ustc",
        "label": "中国科学技术大学学位论文风格",
        "university": "中国科学技术大学",
        "degree": "硕士学位论文",
        "header_text": "中国科学技术大学硕士学位论文",
        "chapter_style": "arabic",
        "chapter_numbering": True,
        "number_sep": ".",
        "chapter_page_break": True,
        "chapter_align": "center",
        "margins_cm": {"top": 2.54, "bottom": 2.54, "left": 2.8, "right": 2.8},
        "body_font_cn": "SimSun",
        "body_font_en": "Times New Roman",
        "heading_font_cn": "SimHei",
        "body_size_pt": 12.0,
        "line_spacing": 1.5,
        "bilingual_cover": True,
        "bib_style": "gbt7714-numerical",
        "cite_superscript": True,
        "default_declaration": True,
    },
}

THESIS_TEMPLATE_NAMES: tuple[str, ...] = tuple(THESIS_PRESETS.keys())
UNIVERSITY_THESIS_TEMPLATES: tuple[str, ...] = (
    "cn-thesis-tsinghua",
    "cn-thesis-pku",
    "cn-thesis-zju",
    "cn-thesis-fudan",
    "cn-thesis-sjtu",
    "cn-thesis-ustc",
    "cn-thesis-nju",
    "cn-thesis-hit",
    "cn-thesis-xjtu",
    "cn-thesis-whu",
)

THESIS_META_KEYS: tuple[str, ...] = (
    "university",
    "degree",
    "school",
    "department",
    "major",
    "student_id",
    "advisor",
    "co_advisor",
    "date",
    "title_en",
    "classification",
    "udc",
    "declaration",
    "acknowledgements",
    "chapter_numbering",
    "bib_style",
    "cite_superscript",
    "header_text",
    "running_header",
    "chapter_style",
    "chapter_heading_style",
    "number_sep",
)

_CN_DIGITS = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九")
_CHAPTER_PREFIX_RE = re.compile(
    r"^(?:第\s*(?:\d+|[一二三四五六七八九十百]+)\s*章|Chapter\s+\d+|\d+(?:\.\d+)*)\s*[.:：、\s]*",
    re.IGNORECASE,
)


def is_thesis_template(name: str | None) -> bool:
    return str(name or "").strip().lower() in THESIS_PRESETS


def is_university_thesis_template(name: str | None) -> bool:
    return str(name or "").strip().lower() in UNIVERSITY_THESIS_TEMPLATES


def get_thesis_preset(name: str | None) -> dict[str, Any]:
    key = str(name or "cn-thesis").strip().lower()
    if key not in THESIS_PRESETS:
        key = "cn-thesis"
    return copy.deepcopy(THESIS_PRESETS[key])


def int_to_chinese(n: int) -> str:
    """将正整数（1..99）转为规范中文数字（如 1->一、10->十、12->十二、20->二十）。"""
    if n <= 0:
        return str(n)
    if n < 10:
        return _CN_DIGITS[n]
    if n < 20:
        return "十" + ("" if n == 10 else _CN_DIGITS[n - 10])
    if n < 100:
        tens, ones = divmod(n, 10)
        return _CN_DIGITS[tens] + "十" + ("" if ones == 0 else _CN_DIGITS[ones])
    return str(n)


def strip_chapter_prefix(title: str) -> str:
    """剥离已有章号前缀（如 '1 引言' / '第 1 章 引言' / '第一章 引言'），返回纯章题。"""
    cleaned = _CHAPTER_PREFIX_RE.sub("", str(title or "").strip()).strip()
    return cleaned or str(title or "").strip()


def format_chapter_heading(idx: int, title: str, style: str = "arabic") -> str:
    """按预设样式格式化一级章标题：'chinese' -> '第一章 绪论'，'arabic' -> '第 1 章 绪论'。"""
    clean_title = strip_chapter_prefix(title)
    st = str(style or "arabic").strip().lower()
    if st == "chinese":
        prefix = f"第{int_to_chinese(idx)}章"
    else:
        prefix = f"第 {idx} 章"
    return f"{prefix} {clean_title}" if clean_title else prefix


def format_numbered_label(
    kind: str,
    chapter_idx: int,
    item_idx: int,
    *,
    chapter_numbering: bool,
    sep: str = "-",
) -> str:
    """生成图/表/公式/学术框编号标签（支持按章编号 '图 1-1'/'表 2.1'/'(3-1)' 与全文连续编号）。"""
    k = str(kind or "").strip().lower()
    num = f"{chapter_idx}{sep}{item_idx}" if (chapter_numbering and chapter_idx > 0) else str(item_idx)
    if k in ("fig", "figure"):
        return f"图 {num}"
    if k in ("tab", "table"):
        return f"表 {num}"
    if k in ("eq", "equation"):
        return f"({num})"
    cn_map = {
        "theorem": "定理",
        "thm": "定理",
        "lemma": "引理",
        "lem": "引理",
        "algorithm": "算法",
        "alg": "算法",
        "note": "说明",
    }
    return f"{cn_map.get(k, '说明')} {num}"


def resolve_thesis_meta(spec: dict[str, Any], template_name: str | None = None) -> dict[str, Any]:
    """合并预设参数、spec 顶层字段与 spec['thesis_meta']，返回完整学位论文排版配置。"""
    tpl = str(template_name or spec.get("template") or spec.get("latex_template") or "cn-thesis").strip().lower()
    preset = get_thesis_preset(tpl)
    tm_raw = spec.get("thesis_meta")
    tm = tm_raw if isinstance(tm_raw, dict) else {}

    merged: dict[str, Any] = copy.deepcopy(preset)
    merged["template"] = tpl
    merged["is_thesis"] = is_thesis_template(tpl)
    merged["is_university_preset"] = is_university_thesis_template(tpl)

    # 依次应用顶层字段与 thesis_meta 覆盖
    for key in THESIS_META_KEYS:
        if key in spec and spec[key] is not None and spec[key] != "":
            merged[key] = spec[key]
        if key in tm and tm[key] is not None and tm[key] != "":
            merged[key] = tm[key]

    # 判断是否启用正式高校学位论文排版（高校预设或显式给出学位论文元数据/声明/按章编号）
    has_explicit_thesis_fields = bool(
        tm
        or any(
            spec.get(k) not in (None, "", False)
            for k in ("university", "degree", "school", "department", "major", "student_id", "advisor", "co_advisor", "classification", "udc", "declaration", "chapter_numbering")
        )
    )
    merged["formal_thesis_mode"] = bool(merged["is_university_preset"] or has_explicit_thesis_fields)

    # 若显式开启了 formal_thesis_mode 但预设未设 header_text，根据 university + degree 合成页眉
    if not merged.get("header_text") and merged.get("running_header"):
        merged["header_text"] = str(merged["running_header"])
    if not merged.get("header_text") and merged.get("university"):
        deg = str(merged.get("degree") or "学位论文").strip()
        merged["header_text"] = f"{merged['university']}{deg}"
    merged["running_header"] = str(merged.get("running_header") or merged.get("header_text") or "")
    merged["header_text"] = merged["running_header"]
    ch_style = str(merged.get("chapter_heading_style") or merged.get("chapter_style") or "arabic")
    merged["chapter_style"] = ch_style
    merged["chapter_heading_style"] = ch_style

    # 处理 declaration 开关：布尔 True 或非空字符串 -> 启用；显式 False -> 关闭；未指定则按 preset['default_declaration']
    if "declaration" in tm:
        decl_val = tm["declaration"]
    elif "declaration" in spec:
        decl_val = spec["declaration"]
    else:
        decl_val = merged["default_declaration"]
    merged["declaration_enabled"] = bool(decl_val)
    if isinstance(decl_val, str) and decl_val.strip():
        merged["declaration_text"] = decl_val.strip()
    else:
        merged["declaration_text"] = DEFAULT_DECLARATION_ORIGINALITY
    merged["copyright_text"] = DEFAULT_DECLARATION_COPYRIGHT

    # bib_style 与 cite_superscript 规范化
    raw_bib_style = str(merged.get("bib_style") or "").strip().lower()
    if raw_bib_style in ("author-year", "gbt7714-author-year"):
        merged["bib_style"] = "gbt7714-author-year"
        merged["cite_superscript"] = False
    elif raw_bib_style in ("numeric", "numerical", "gbt7714", "gbt7714-numerical"):
        merged["bib_style"] = "gbt7714-numerical"

    if "cite_superscript" not in spec and "cite_superscript" not in tm:
        if merged["bib_style"] == "gbt7714-author-year":
            merged["cite_superscript"] = False
        elif not merged["formal_thesis_mode"]:
            merged["cite_superscript"] = False

    return merged
