"""yf-design 声明式 JSON Spec 契约注册表、黄金样例与非破坏性别名归一校验（纯标准库）。

为 Agent 与 CLI 提供零猜错调用契约：
- 支持目标：latex / pdf / docx（共享论文契约）、editorial-chart、figure、bundle；
- 提供精炼机器可读 Schema（get_spec_schema）与可直接运行的最小黄金样例（get_spec_example）；
- 提供深拷贝、非破坏性的别名归一与必填/拼写校验（normalize_and_validate_spec）。
"""
from __future__ import annotations

import copy
import difflib
from typing import Any

SUPPORTED_TARGETS: tuple[str, ...] = (
    "latex",
    "pdf",
    "docx",
    "editorial-chart",
    "figure",
    "bundle",
)

_PAPER_TARGETS: tuple[str, ...] = ("latex", "pdf", "docx")
_X_SERIES_CHART_TYPES: tuple[str, ...] = ("story_line", "bump", "fan_forecast")

_PAPER_REQUIRED_FIELDS: dict[str, str] = {
    "title": "string（非空）：论文或文档标题。",
    "sections": "list[object]（非空）：正文章节数组，每项含 heading 与正文块。",
}

_PAPER_OPTIONAL_FIELDS: dict[str, str] = {
    "authors": "list[string]：作者姓名列表。",
    "affiliations": "list[string] | string：作者单位信息。",
    "abstract": "string：摘要文本。",
    "keywords": "list[string]：关键词列表。",
    "date": "string：日期文本。",
    "palette": "string：OKLCH 配色板名称（默认 academic-paper）。",
    "references": "list[object]：参考文献数组（每项支持 key/type/author/title/journal/year 等）。",
    "bibtex": "string：原始 BibTeX 字符串（与 references 二选一）。",
    "bib_style": "string：引文风格（numeric 或 author-year）。",
    "bib_format": "string：文献格式（如 gbt7714）。",
    "cite_superscript": "bool：数字引文是否上标。",
    "footnotes": "object：脚注键值映射。",
    "metadata": "object：扩展元数据（学位论文、基金号等）。",
}

_PAPER_TARGET_EXTRA_FIELDS: dict[str, dict[str, str]] = {
    "latex": {
        "latex_template": "string：LaTeX 模板名（默认 cn-article，如 ieee/acl/cvpr/iclr/beamer 等）。",
        "guide_prompts": "object：NSFC 申请书等模板的撰写提纲映射。",
    },
    "pdf": {
        "template": "string：HTML/CSS Paged Media PDF 版式模板名。",
        "layout": "string：版面风格（如 print / distill）。",
        "watermark": "string：可选水印文本。",
    },
    "docx": {
        "template_docx": "string：参考 Word (.docx) 母版路径。",
        "header_text": "string：自定义页眉文本。",
        "footer_text": "string：自定义页脚文本。",
    },
}

_PAPER_NOTES: dict[str, list[str]] = {
    "latex": [
        "与 pdf/docx 共享论文 Spec 主干，区别在于使用 latex_template 选择 25 套 LaTeX 模板。",
        "章节支持嵌套 subsections，递归执行 heading/expr/headers 别名归一。",
    ],
    "pdf": [
        "与 latex/docx 共享论文 Spec 主干，额外支持 template/layout/watermark 字段。",
        "章节支持嵌套 subsections，递归执行 heading/expr/headers 别名归一。",
    ],
    "docx": [
        "与 latex/pdf 共享论文 Spec 主干，额外支持 template_docx/header_text/footer_text 字段。",
        "章节支持嵌套 subsections，递归执行 heading/expr/headers 别名归一。",
    ],
}

_SCHEMAS: dict[str, dict[str, Any]] = {
    "editorial-chart": {
        "summary": "零 CDN 商业矢量 SVG 图表 Spec（由 viz_editorial.py 渲染）。",
        "required_fields": {
            "type": "string：图表类型（如 story_line / bar_ranked / waterfall / bump / fan_forecast 等 18 类）。",
        },
        "optional_fields": {
            "title": "string：主标题（建议结论先行）。",
            "subtitle": "string：副标题与口径说明。",
            "source": "string：数据来源标注。",
            "style": "string：出版视觉风格（ft / economist / mckinsey / editorial）。",
            "palette": "string：色板名称。",
            "theme_mode": "string：主题模式（light / dark）。",
            "x": "list[string]：横轴标签序列（story_line/bump/fan_forecast 必填）。",
            "series": "list[object]：数据系列数组（每项含 name、values、可选 highlight/color）。",
            "unit": "string：数值单位后缀（如 % / 亿元）。",
            "y_zero": "bool：纵轴是否强制从 0 开始。",
            "annotations": "list[object]：关键拐点批注数组。",
            "items": "list[object]：排名/瀑布/棒棒糖等单序列类图表的数据项。",
            "rows": "list[object]：表格/热力图/子弹图等结构化行数据。",
        },
        "aliases": {
            "chart_type": "type",
            "x_labels": "x（仅 type 为 story_line/bump/fan_forecast 且缺 x 时生效）",
            "labels": "x（仅 type 为 story_line/bump/fan_forecast 且缺 x 时生效）",
            "data": "series（仅缺 series 且 data 为 list[dict] 时生效）",
        },
        "nested_schemas": {
            "series[]": {
                "name": "string：系列名称。",
                "values": "list[number]：与 x 等长的数值序列。",
                "highlight": "bool（可选）：是否作为高亮主线。",
                "color": "string（可选）：十六进制颜色。",
            },
        },
        "notes": [
            "story_line、bump、fan_forecast 三类图表必须同时提供非空 x 与 series。",
            "series[].values 长度应与 x 长度严格一致。",
        ],
    },
    "figure": {
        "summary": "科研多子图与临床组学图表 Spec（由 figure_chart.py 渲染）。",
        "required_fields": {
            "panels": "list[object]：子图面板数组（也可省略 panels 直接在顶层提供单图 type 与数据）。",
        },
        "optional_fields": {
            "suptitle": "string：多子图总标题。",
            "palette": "string：OKLCH 科研色板名称（默认 academic-paper）。",
            "ncols": "int：子图网格列数。",
            "figsize": "list[number]：画布宽高 [width_in, height_in]。",
            "type": "string：单图模式下的面板图表类型。",
            "title": "string：单图模式下的标题。",
            "xlabel": "string：单图模式下 X 轴标签。",
            "ylabel": "string：单图模式下 Y 轴标签。",
            "x": "list：单图模式下横轴数据。",
            "series": "list[object]：单图模式下数据系列。",
            "groups": "list[object]：单图模式下分组数据。",
        },
        "aliases": {
            "subpanels": "panels",
            "panels[].chart_type": "panels[].type",
            "chart_type": "type（单图模式）",
        },
        "nested_schemas": {
            "panels[]": {
                "type": "string：面板类型（line / bar / scatter / radar / forest 等）。",
                "title": "string（可选）：子图标题。",
                "panel_tag": "string（可选）：角标字母（默认自动 a/b/c...）。",
                "xlabel": "string（可选）：X 轴标签。",
                "ylabel": "string（可选）：Y 轴标签。",
                "x": "list（可选）：横轴坐标。",
                "series": "list[object]（可选）：每项含 label 与 y（及可选 yerr）。",
            },
        },
        "notes": [
            "多子图推荐统一使用 panels 数组；若顶层直接传 type 亦视为合法单图 Spec。",
            "panel 级 chart_type 会自动归一为 type（若 type 已存在则保留 type）。",
        ],
    },
    "bundle": {
        "summary": "声明式 11 阶段全栈交付编排配置（yf-project.json/yaml，由 project_bundle.py 执行）。",
        "required_fields": {
            "project": "object：项目元信息对象，至少包含非空 name 字段。",
        },
        "optional_fields": {
            "title": "string：顶层兼容标题（推荐写在 project.title）。",
            "brand": "object：品牌视觉配置（name / tagline / palette 等）。",
            "palette": "string：全局默认配色板。",
            "stages": "object：按阶段开关配置（如 paper / figures / poster / review 等）。",
            "paper": "object：论文构建阶段配置（markdown / bib / template_docx 等）。",
            "figures": "object：科研图表与复合图阶段配置（charts / composites）。",
            "poster": "object：海报生成阶段配置。",
            "audit": "object：形式审查与预检阶段配置。",
            "review": "object：交互审阅看板阶段配置。",
        },
        "aliases": {
            "name": "project.name",
        },
        "nested_schemas": {
            "project": {
                "name": "string（必填）：项目短名称（用于输出目录与清单标识）。",
                "title": "string（可选）：项目展示标题。",
                "palette": "string（可选）：项目默认色板名称。",
            },
            "brand": {
                "name": "string（可选）：品牌名称。",
                "tagline": "string（可选）：品牌标语。",
            },
        },
        "notes": [
            "仅做轻量结构与别名契约校验；文件路径存在性检查请使用 yf_design.py bundle validate。",
            "若顶层同时存在 name 与 project.name，始终保留 project.name。",
        ],
    },
}

_PAPER_EXAMPLE: dict[str, Any] = {
    "title": "面向多模态协同的轻量化契约校验研究",
    "authors": ["张三", "李四"],
    "abstract": "本文提出一种零依赖声明式 JSON Spec 契约层，用于降低自动化文档编排中的字段误写率。",
    "keywords": ["契约校验", "学术排版", "自动化编排"],
    "palette": "academic-paper",
    "sections": [
        {
            "heading": "1 引言",
            "paragraphs": [
                "结构化文档工程依赖稳定、可预测的输入规范 [zhang2025contract]。",
            ],
            "equations": [
                {
                    "env": "equation",
                    "expr": r"\mathcal{L} = \sum_{i=1}^{n} \mathbb{I}(\hat{k}_i \neq k_i)",
                    "label": "eq:loss",
                    "numbered": True,
                    "where": [
                        r"$n$ 为样本总数",
                        r"$\hat{k}_i$ 为模型预测键，$k_i$ 为真实字段键",
                    ],
                },
                {
                    "env": "align",
                    "lines": [
                        r"\text{Precision} &= \frac{TP}{TP + FP}",
                        r"\text{Recall} &= \frac{TP}{TP + FN}",
                    ],
                    "label": "eq:metrics",
                    "numbered": False,
                },
            ],
            "tables": [
                {
                    "caption": "核心指标对比",
                    "headers": ["方法", "首次通过率", "外部依赖"],
                    "rows": [
                        ["无契约直调", "62.5%", "无"],
                        ["本文契约层", "98.2%", "零依赖"],
                    ],
                },
            ],
        },
    ],
    "references": [
        {
            "key": "zhang2025contract",
            "type": "article",
            "author": "张三 and 李四",
            "title": "面向自动化编排的声明式契约设计",
            "journal": "软件工程学报",
            "year": 2025,
        },
    ],
}


def _check_target(target: str) -> str:
    """校验并返回规范化的目标名称。"""
    key = str(target or "").strip().lower()
    if key not in SUPPORTED_TARGETS:
        raise ValueError(
            f"未知契约目标 {target!r}，可选：{', '.join(SUPPORTED_TARGETS)}"
        )
    return key


def get_spec_schema(target: str) -> dict[str, Any]:
    """返回指定目标的精炼机器可读 Schema（深拷贝，避免外部篡改）。"""
    key = _check_target(target)
    if key in _PAPER_TARGETS:
        optional = dict(_PAPER_OPTIONAL_FIELDS)
        optional.update(_PAPER_TARGET_EXTRA_FIELDS[key])
        return copy.deepcopy(
            {
                "target": key,
                "summary": f"共享论文 Spec 契约（目标：{key}，字段差异已标注）。",
                "required_fields": dict(_PAPER_REQUIRED_FIELDS),
                "optional_fields": optional,
                "aliases": {
                    "refs": "references",
                    "author": "authors（字符串自动包装为 list[str]）",
                    "sections[].title": "sections[].heading（递归支持 subsections）",
                    "sections[].equations[].tex": "sections[].equations[].expr",
                    "sections[].equations[].latex": "sections[].equations[].expr",
                    "sections[].equations[].legend": "sections[].equations[].where",
                    "sections[].tables[].columns": "sections[].tables[].headers",
                },
                "nested_schemas": {
                    "sections[]": {
                        "heading": "string：章节标题。",
                        "paragraphs": "list[string]（可选）：段落数组。",
                        "equations": "list[object]（可选）：每项支持 expr / lines、env（equation|align|aligned|gather|cases）、numbered（bool）、label 与 where（list[str]|str，变量释义）。",
                        "tables": "list[object]（可选）：每项含 headers、rows 与可选 caption。",
                        "subsections": "list[object]（可选）：递归子章节，结构同 sections[]。",
                    },
                },
                "notes": list(_PAPER_NOTES[key]),
            }
        )

    raw = _SCHEMAS[key]
    return copy.deepcopy(
        {
            "target": key,
            "summary": raw["summary"],
            "required_fields": raw["required_fields"],
            "optional_fields": raw["optional_fields"],
            "aliases": raw["aliases"],
            "nested_schemas": raw["nested_schemas"],
            "notes": raw["notes"],
        }
    )


def get_spec_example(target: str) -> dict[str, Any]:
    """返回指定目标可直接运行的最小黄金 JSON 样例。"""
    key = _check_target(target)
    if key in _PAPER_TARGETS:
        example = copy.deepcopy(_PAPER_EXAMPLE)
        if key == "latex":
            example["latex_template"] = "cn-article"
        elif key == "pdf":
            example["layout"] = "print"
        elif key == "docx":
            example["header_text"] = "轻量化契约校验研究"
        return example

    if key == "editorial-chart":
        return {
            "type": "story_line",
            "title": "契约校验上线后首次调用成功率显著提升",
            "subtitle": "2022–2025 年自动化编排任务统计（%）",
            "unit": "%",
            "x": ["2022", "2023", "2024", "2025"],
            "series": [
                {"name": "契约校验方案", "values": [74.0, 82.5, 91.0, 98.2], "highlight": True},
                {"name": "传统直调基线", "values": [61.2, 62.8, 63.5, 64.1]},
            ],
            "source": "内部基准测试示例数据",
        }

    if key == "figure":
        return {
            "palette": "academic-paper",
            "ncols": 1,
            "panels": [
                {
                    "type": "line",
                    "title": "不同配置下收敛误差对比",
                    "xlabel": "迭代轮次",
                    "ylabel": "误差",
                    "x": [1, 2, 3, 4, 5],
                    "series": [
                        {"label": "Baseline", "y": [0.90, 0.65, 0.48, 0.41, 0.38]},
                        {"label": "Ours", "y": [0.85, 0.42, 0.21, 0.12, 0.08]},
                    ],
                },
            ],
        }

    return {
        "project": {
            "name": "yf-demo-bundle",
            "title": "全栈交付演示项目",
            "palette": "academic-paper",
        },
        "brand": {
            "name": "青禾数字工坊",
            "tagline": "简洁克制的视觉工程体系",
        },
        "stages": {
            "paper": {"enabled": True},
            "figures": {"enabled": True},
        },
    }


def _record_alias(
    aliases_applied: list[dict[str, str]],
    warnings: list[str],
    path: str,
    src_key: str,
    dst_key: str,
) -> None:
    """记录一次已应用的别名归一转换。"""
    aliases_applied.append({"path": path, "from": src_key, "to": dst_key})
    warnings.append(f"字段别名已自动归一：{path} ({src_key} → {dst_key})")


def _normalize_paper_section(
    sec: dict[str, Any],
    sec_path: str,
    aliases_applied: list[dict[str, str]],
    warnings: list[str],
) -> None:
    """递归归一论文章节（含 subsections、equations、tables）。"""
    # title -> heading（仅当 heading 缺失时）
    if "title" in sec and not sec.get("heading"):
        sec["heading"] = sec.pop("title")
        _record_alias(aliases_applied, warnings, sec_path, "title", "heading")

    # equations[].tex / latex -> expr
    equations = sec.get("equations")
    if isinstance(equations, list):
        for eq_idx, eq in enumerate(equations):
            if not isinstance(eq, dict):
                continue
            eq_path = f"{sec_path}.equations[{eq_idx}]"
            if eq.get("expr") in (None, ""):
                if "tex" in eq:
                    eq["expr"] = eq.pop("tex")
                    _record_alias(aliases_applied, warnings, eq_path, "tex", "expr")
                elif "latex" in eq:
                    eq["expr"] = eq.pop("latex")
                    _record_alias(aliases_applied, warnings, eq_path, "latex", "expr")
            if eq.get("where") in (None, "", []) and "legend" in eq:
                eq["where"] = eq.pop("legend")
                _record_alias(aliases_applied, warnings, eq_path, "legend", "where")

    # tables[].columns -> headers
    tables = sec.get("tables")
    if isinstance(tables, list):
        for tbl_idx, tbl in enumerate(tables):
            if not isinstance(tbl, dict):
                continue
            tbl_path = f"{sec_path}.tables[{tbl_idx}]"
            if "headers" not in tbl and "columns" in tbl:
                tbl["headers"] = tbl.pop("columns")
                _record_alias(aliases_applied, warnings, tbl_path, "columns", "headers")

    # 递归处理 subsections
    subsections = sec.get("subsections")
    if isinstance(subsections, list):
        for sub_idx, sub in enumerate(subsections):
            if isinstance(sub, dict):
                _normalize_paper_section(
                    sub,
                    f"{sec_path}.subsections[{sub_idx}]",
                    aliases_applied,
                    warnings,
                )


def _known_top_aliases(target: str) -> set[str]:
    """返回各目标在顶层已知但不报未知字段警告的别名集合。"""
    if target in _PAPER_TARGETS:
        return {"refs", "author"}
    if target == "editorial-chart":
        return {"chart_type", "x_labels", "labels", "data"}
    if target == "figure":
        return {"subpanels", "chart_type"}
    if target == "bundle":
        return {"name"}
    return set()


def normalize_and_validate_spec(
    target: str,
    spec: dict[str, Any],
    *,
    strict: bool = False,
) -> dict[str, Any]:
    """深拷贝 Spec，执行非破坏性别名归一、必填校验与未知字段拼写建议。"""
    key = _check_target(target)
    errors: list[str] = []
    warnings: list[str] = []
    aliases_applied: list[dict[str, str]] = []

    if not isinstance(spec, dict):
        return {
            "ok": False,
            "target": key,
            "normalized": {},
            "errors": ["输入 Spec 必须是 JSON 对象（dict）。"],
            "warnings": [],
            "aliases_applied": [],
        }

    normalized: dict[str, Any] = copy.deepcopy(spec)
    schema = get_spec_schema(key)
    allowed_top = list(schema["required_fields"].keys()) + list(schema["optional_fields"].keys())
    known_aliases = _known_top_aliases(key)

    # 1. 按目标执行非破坏性别名归一
    if key in _PAPER_TARGETS:
        if "references" not in normalized and "refs" in normalized:
            normalized["references"] = normalized.pop("refs")
            _record_alias(aliases_applied, warnings, "$", "refs", "references")
        if "authors" not in normalized and "author" in normalized:
            raw_author = normalized.pop("author")
            if isinstance(raw_author, str):
                normalized["authors"] = [raw_author.strip()] if raw_author.strip() else []
            elif isinstance(raw_author, list):
                normalized["authors"] = [str(a).strip() for a in raw_author if str(a).strip()]
            else:
                normalized["authors"] = raw_author
            _record_alias(aliases_applied, warnings, "$", "author", "authors")
        sections = normalized.get("sections")
        if isinstance(sections, list):
            for idx, sec in enumerate(sections):
                if isinstance(sec, dict):
                    _normalize_paper_section(sec, f"sections[{idx}]", aliases_applied, warnings)

    elif key == "editorial-chart":
        if not normalized.get("type") and "chart_type" in normalized:
            normalized["type"] = normalized.pop("chart_type")
            _record_alias(aliases_applied, warnings, "$", "chart_type", "type")
        chart_type = str(normalized.get("type") or "").strip().lower()
        if chart_type in _X_SERIES_CHART_TYPES and not normalized.get("x"):
            if "x_labels" in normalized:
                normalized["x"] = normalized.pop("x_labels")
                _record_alias(aliases_applied, warnings, "$", "x_labels", "x")
            elif "labels" in normalized:
                normalized["x"] = normalized.pop("labels")
                _record_alias(aliases_applied, warnings, "$", "labels", "x")
        if (
            "series" not in normalized
            and isinstance(normalized.get("data"), list)
            and normalized["data"]
            and all(isinstance(item, dict) for item in normalized["data"])
        ):
            normalized["series"] = normalized.pop("data")
            _record_alias(aliases_applied, warnings, "$", "data", "series")

    elif key == "figure":
        if "panels" not in normalized and "subpanels" in normalized:
            normalized["panels"] = normalized.pop("subpanels")
            _record_alias(aliases_applied, warnings, "$", "subpanels", "panels")
        panels = normalized.get("panels")
        if isinstance(panels, list):
            for idx, panel in enumerate(panels):
                if isinstance(panel, dict) and not panel.get("type") and "chart_type" in panel:
                    panel["type"] = panel.pop("chart_type")
                    _record_alias(aliases_applied, warnings, f"panels[{idx}]", "chart_type", "type")
        elif not normalized.get("type") and "chart_type" in normalized:
            normalized["type"] = normalized.pop("chart_type")
            _record_alias(aliases_applied, warnings, "$", "chart_type", "type")

    elif key == "bundle":
        project_obj = normalized.get("project")
        if "name" in normalized:
            if not isinstance(project_obj, dict):
                project_obj = {}
                normalized["project"] = project_obj
            if not project_obj.get("name"):
                project_obj["name"] = normalized.pop("name")
                _record_alias(aliases_applied, warnings, "$", "name", "project.name")

    # 2. 必填字段检查
    if key in _PAPER_TARGETS:
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")
        sections = normalized.get("sections")
        if not isinstance(sections, list) or not sections:
            errors.append("缺少必填字段：sections（需为非空数组）。")

    elif key == "editorial-chart":
        chart_type = str(normalized.get("type") or "").strip().lower()
        if not chart_type:
            errors.append("缺少必填字段：type（例如 story_line / bar_ranked / waterfall）。")
        elif chart_type in _X_SERIES_CHART_TYPES:
            if not isinstance(normalized.get("x"), list) or not normalized["x"]:
                errors.append(f"图表类型 {chart_type!r} 缺少必填字段：x（非空横轴标签数组）。")
            if not isinstance(normalized.get("series"), list) or not normalized["series"]:
                errors.append(f"图表类型 {chart_type!r} 缺少必填字段：series（非空数据系列数组）。")

    elif key == "figure":
        panels = normalized.get("panels")
        has_panels = isinstance(panels, list) and len(panels) > 0
        has_single_type = isinstance(normalized.get("type"), str) and bool(normalized["type"].strip())
        if not has_panels and not has_single_type:
            errors.append("缺少必填字段：panels（非空数组）或单图顶层 type。")

    elif key == "bundle":
        proj = normalized.get("project")
        if not isinstance(proj, dict) or not str(proj.get("name") or "").strip():
            errors.append("缺少必填字段：project.name（非空项目名称）。")

    # 3. 未知顶层字段检查与拼写纠错建议
    allowed_set = set(allowed_top)
    for field_name in normalized:
        if field_name in allowed_set or field_name in known_aliases:
            continue
        matches = difflib.get_close_matches(field_name, allowed_top, n=1, cutoff=0.55)
        if matches:
            msg = f"未知顶层字段 {field_name!r}，did you mean '{matches[0]}'?"
        else:
            msg = f"未知顶层字段 {field_name!r}。"
        warnings.append(msg)
        if strict:
            errors.append(msg)

    return {
        "ok": len(errors) == 0,
        "target": key,
        "normalized": normalized,
        "errors": errors,
        "warnings": warnings,
        "aliases_applied": aliases_applied,
    }
