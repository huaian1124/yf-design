"""yf-design 声明式 JSON Spec 契约注册表、黄金样例与非破坏性别名归一校验（纯标准库）。

为 Agent 与 CLI 提供零猜错调用契约：
- 支持目标：latex / pdf / docx（共享论文契约）、editorial-chart、figure、bundle、conference-poster、graphical-abstract、storyboard、poster；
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
    "conference-poster",
    "graphical-abstract",
    "storyboard",
    "poster",
    "pathway",
    "supplementary",
    "cover-letter",
    "star-methods",
    "multi-brand",
    "spot-prepress",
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
    "conference-poster": {
        "summary": "学术会议展板 Spec（由 academic_poster.py 渲染，支持 NeurIPS/CVPR/ICLR/A0/A1 预设）。",
        "required_fields": {
            "title": "string（非空）：展板主标题。",
            "sections": "list[object]（非空）：展板分栏内容块数组，每项含 title 与正文/指标/图表等字段。",
        },
        "optional_fields": {
            "preset": "string：展板尺寸预设（a0-landscape / a0-portrait / a1-landscape / neurips / cvpr / iclr）。",
            "width_mm": "number：自定义宽度（毫米）。",
            "height_mm": "number：自定义高度（毫米）。",
            "columns": "int：正文分栏数。",
            "palette": "string：OKLCH 色板名称。",
            "header_style": "string：页头样式（banner / editorial）。",
            "venue": "string：会议/期刊名称。",
            "subtitle": "string：副标题。",
            "authors": "list[string] | string：作者列表。",
            "affiliation": "string：单位信息。",
            "badge": "string：角标标签（如 Oral / Spotlight）。",
            "institution_badge": "string：机构角标。",
            "logo_svg": "string：机构徽标 SVG 路径或内联 SVG。",
            "references": "list[string | object]：参考文献。",
            "footnotes": "list[string]：脚注列表。",
            "contact": "string：联系邮箱或主页。",
            "funding": "string：基金致谢信息。",
            "qr_codes": "list[object]：二维码数组。",
        },
        "aliases": {
            "cols": "columns",
            "conference": "venue",
            "affiliations": "affiliation",
            "author": "authors",
            "sections[].heading": "sections[].title",
            "sections[].column": "sections[].col",
        },
        "nested_schemas": {
            "sections[]": {
                "num": "string（可选）：章节编号。",
                "title": "string：章节标题。",
                "col": "int（可选）：所属列索引。",
                "metrics": "list[object]（可选）：关键指标卡片。",
                "paragraphs": "list[string]（可选）：正文段落。",
                "bullets": "list[string]（可选）：要点列表。",
                "equations": "list[object]（可选）：公式块。",
                "code_blocks": "list[object]（可选）：代码块。",
                "tables": "list[object]（可选）：表格块。",
                "figures": "list[object]（可选）：插图块。",
                "content_blocks": "list[object]（可选）：通用混排块。",
                "takeaway": "string（可选）：本节核心结论。",
            },
        },
        "notes": [
            "预设尺寸由 academic_poster.CONFERENCE_PRESETS 提供；可通过 width_mm/height_mm 覆盖。",
            "sections[].heading 会自动归一为 title，sections[].column 自动归一为 col。",
        ],
    },
    "graphical-abstract": {
        "summary": "期刊图文摘要 Spec（由 academic_poster.py 渲染，支持 Elsevier/Cell/Nature/ACS 预设）。",
        "required_fields": {
            "title": "string（非空）：图文摘要标题。",
            "stages": "list[object]（非空）：流程阶段数组，每项含 title 与图表/要点/指标等字段。",
        },
        "optional_fields": {
            "preset": "string：期刊规范预设（elsevier / cell / nature / acs）。",
            "width_px": "int：画布宽度（像素）。",
            "height_px": "int：画布高度（像素）。",
            "dpi": "int：导出分辨率（如 300）。",
            "layout": "string：排布方向（horizontal / square）。",
            "palette": "string：OKLCH 色板名称。",
            "show_header": "bool：是否显示顶部标题区。",
            "subtitle": "string：副标题。",
            "flow_label": "string：流程连接说明。",
            "takeaway": "string：底部核心结论。",
        },
        "aliases": {
            "steps": "stages",
            "panels": "stages",
            "stages[].heading": "stages[].title",
            "stages[].label": "stages[].tag",
        },
        "nested_schemas": {
            "stages[]": {
                "tag": "string（可选）：阶段角标（如 Step 1）。",
                "title": "string：阶段标题。",
                "highlight": "bool（可选）：是否高亮该阶段。",
                "paragraphs": "list[string]（可选）：说明段落。",
                "bullets": "list[string]（可选）：要点列表。",
                "equation": "string | object（可选）：核心公式。",
                "chart_spec": "object（可选）：内嵌图表 Spec。",
                "figure": "string（可选）：内嵌图片路径。",
                "figure_caption": "string（可选）：图片图注。",
                "metrics": "list[object]（可选）：关键数值。",
                "arrow_label": "string（可选）：指向下一阶段的箭头说明。",
            },
        },
        "notes": [
            "预设规格由 academic_poster.GA_PRESETS 提供（elsevier 默认 1328×531 @300 DPI）。",
            "steps / panels 别名仅在 stages 缺失时生效。",
        ],
    },
    "storyboard": {
        "summary": "多面板商业数据故事板 Spec（由 viz_storyboard.py 渲染）。",
        "required_fields": {
            "panels": "list[object]（非空）：图表面板数组，每项包含 chart_spec 或 data_path。",
        },
        "optional_fields": {
            "layout": "string：画布版式预设（a4-portrait / widescreen-16x9）。",
            "style": "string：出版视觉风格（ft / economist / mckinsey / editorial）。",
            "palette": "string：色板名称。",
            "theme_mode": "string：主题模式（light / dark）。",
            "grid_cols": "int：网格列数（1–3）。",
            "kicker": "string：眉标。",
            "title": "string：主标题（建议结论先行）。",
            "subtitle": "string：副标题。",
            "date": "string：日期文本。",
            "issue": "string：期号/版本。",
            "kpis": "list[object]：顶部 KPI 卡片（最多 4 项，含 label/title、value、delta、positive）。",
            "takeaways": "list[object]：底部核心洞察（最多 3 项，含 title/body）。",
            "source": "string：数据来源标注。",
            "note": "string：补充口径说明。",
        },
        "aliases": {
            "cols": "grid_cols",
            "subpanels": "panels",
            "panels[].type": "panels[].chart_type",
            "panels[].x": "panels[].x_col",
            "panels[].y": "panels[].y_cols",
            "panels[].data": "panels[].data_path",
        },
        "nested_schemas": {
            "panels[]": {
                "chart_spec": "object（与 data_path 二选一）：内嵌 editorial-chart Spec。",
                "data_path": "string（与 chart_spec 二选一）：外部 CSV/Excel 数据路径。",
                "sheet": "string（可选）：Excel 工作表名称。",
                "chart_type": "string（可选）：图表类型。",
                "x_col": "string（可选）：X 轴列名。",
                "y_cols": "list[string] | string（可选）：Y 轴列名。",
                "title": "string（可选）：面板标题。",
                "subtitle": "string（可选）：面板副标题。",
                "source": "string（可选）：面板数据来源。",
                "unit": "string（可选）：数值单位。",
                "span": "int（可选）：面板跨列数。",
            },
        },
        "notes": [
            "layout 支持 a4-portrait（840×1188）与 widescreen-16x9（1280×720）。",
            "kpis 最多渲染 4 项，takeaways 最多渲染 3 项。",
        ],
    },
    "poster": {
        "summary": "商业与活动海报工厂 Spec（由 poster_factory.py 渲染）。",
        "required_fields": {
            "title": "string（非空）：海报主标题。",
        },
        "optional_fields": {
            "template": "string：模板名（event-poster / academic-poster / product-launch / social-cover / recruit-poster）。",
            "palette": "string：OKLCH 色板名称。",
            "font_style": "string：字体风格。",
            "theme_path": "string：自定义主题文件路径。",
            "reference_image": "string：参考图路径。",
            "academic": "bool：是否启用学术风排版。",
            "eyebrow": "string：眉标。",
            "kicker": "string：导语短标。",
            "subtitle": "string：副标题。",
            "cta": "string：行动号召文案。",
            "meta": "list[string] | object：时间/地点等元信息。",
            "metrics": "list[object]：关键指标数组。",
            "metric": "string | object：单一突出指标。",
            "features": "list[string | object]：核心卖点/特性列表。",
            "sections": "list[object]：内容分块数组。",
            "roles": "list[object]：招聘岗位列表（recruit-poster）。",
            "requirements": "list[string]：任职要求（recruit-poster）。",
            "deadline": "string：截止日期。",
            "qr_url": "string：二维码链接。",
            "qr_label": "string：二维码说明文案。",
            "brand": "string：品牌名称。",
            "brand_style": "string：品牌徽标风格。",
            "brand_subtitle": "string：品牌副标。",
            "hero_image": "string：主视觉图片路径。",
            "product_image": "string：产品主图路径。",
            "price_tag": "string：价格标签。",
            "authors": "list[string] | string：作者信息（academic-poster）。",
            "affiliation": "string：单位信息（academic-poster）。",
            "conference": "string：会议名称（academic-poster）。",
        },
        "aliases": {
            "heading": "title",
            "brand_name": "brand",
            "bg_image": "hero_image",
            "author": "authors",
            "venue": "conference",
        },
        "nested_schemas": {},
        "notes": [
            "template 可选：event-poster / academic-poster / product-launch / social-cover / recruit-poster。",
            "未指定 template 时由 poster_factory.py 采用默认模板。",
        ],
    },
    "pathway": {
        "summary": "生物信号通路与细胞机制矢量图 Spec（由 pathway_diagram.py 与 _bio_primitives.py 渲染）。",
        "required_fields": {
            "nodes": "list[object]（非空）：通路节点数组（蛋白、受体、配体、激酶、转录因子、复合体等）。",
        },
        "optional_fields": {
            "title": "string：通路图主标题。",
            "subtitle": "string：副标题或生物学背景说明。",
            "layout": "string：布局模式（layered / compartmental / cyclic / custom）。",
            "direction": "string：主信号流向（LR / TB）。",
            "palette": "string：OKLCH 科研色板名称（默认 academic-paper）。",
            "style": "string：出版风格预设（nature / cell / biorender / editorial）。",
            "width": "number：画布宽度。",
            "height": "number：画布高度。",
            "compartments": "list[object]：细胞区室/层级容器数组（如 extracellular / membrane / cytosol / nucleus）。",
            "edges": "list[object]：信号调控连边数组（activation / inhibition / phosphorylation / binding / transcription 等）。",
            "annotations": "list[object]：通路旁注与关键修饰说明数组。",
            "legend": "bool | object：是否显示图元与箭头图例。",
            "source": "string：文献或通路数据库来源标注。",
        },
        "aliases": {
            "layers": "compartments",
            "elements": "nodes",
            "links": "edges",
            "interactions": "edges",
            "edges[].from": "edges[].source",
            "edges[].to": "edges[].target",
        },
        "nested_schemas": {
            "compartments[]": {
                "id": "string：区室唯一标识。",
                "label": "string：区室展示名称。",
                "type": "string（可选）：区室类型（extracellular / membrane / cytosol / nucleus / mitochondria）。",
                "color": "string（可选）：十六进制背景色。",
                "order": "int（可选）：区室排布顺序。",
            },
            "nodes[]": {
                "id": "string：节点唯一标识。",
                "label": "string：节点展示名称。",
                "type": "string（可选）：生物图元类型（ligand / receptor / protein / kinase / tf / complex / gene / metabolite）。",
                "compartment": "string（可选）：所属区室 id。",
                "shape": "string（可选）：覆盖默认图元形状。",
                "state": "string（可选）：修饰或活性状态（如 phosphorylated / active）。",
                "color": "string（可选）：十六进制颜色。",
                "pos": "list[number]（可选）：自定义坐标 [x, y]。",
            },
            "edges[]": {
                "source": "string：起始节点 id。",
                "target": "string：目标节点 id。",
                "type": "string（可选）：作用类型（activation / inhibition / phosphorylation / binding / transcription / translocation）。",
                "label": "string（可选）：连边标签（如 +P）。",
                "style": "string（可选）：线型（solid / dashed）。",
                "color": "string（可选）：十六进制颜色。",
            },
        },
        "notes": [
            "顶层别名 layers→compartments、elements→nodes、links/interactions→edges 仅在规范键缺失时生效。",
            "edges[] 内 from/to 自动归一为 source/target（若已有 source/target 则保留原值）。",
            "可内嵌至 academic_poster.py 的 graphical-abstract 阶段或 figure_composer.py 复合图面板中。",
        ],
    },
    "supplementary": {
        "summary": "Supplementary Information (SI) 自动打包与正文交叉引用审计 Spec（由 _supplementary_builder.build_supplementary_pack 执行）。",
        "required_fields": {
            "title": "string（非空）：主稿件或补充材料标题。",
        },
        "optional_fields": {
            "authors": "list[string | object] | string：作者列表。",
            "venue": "string：投稿期刊或会议名称。",
            "notes": "list[object]：Supplementary Notes 数组（每项含 id/title/body）。",
            "figures": "list[object]：Supplementary Figures 数组（每项含 id/caption/path）。",
            "tables": "list[object]：Supplementary Tables 数组（每项含 id/caption/headers/rows/note）。",
            "equations": "list[object]：Supplementary Equations 数组（每项含 id/expr/where）。",
        },
        "aliases": {
            "si_figures": "figures",
            "si_tables": "tables",
            "si_notes": "notes",
            "si_equations": "equations",
            "author": "authors",
            "tables[].columns": "tables[].headers",
            "equations[].tex": "equations[].expr",
            "equations[].latex": "equations[].expr",
        },
        "nested_schemas": {
            "notes[]": {
                "id": "string（可选）：编号（如 S1）。",
                "title": "string（可选）：补充说明标题。",
                "body": "string：正文内容。",
            },
            "figures[]": {
                "id": "string（可选）：编号（如 S1）。",
                "caption": "string：图注。",
                "path": "string（可选）：图片文件路径。",
            },
            "tables[]": {
                "id": "string（可选）：编号（如 S1）。",
                "caption": "string：表题。",
                "headers": "list[string]：表头列名数组。",
                "rows": "list[list]：数据行二维数组。",
                "note": "string（可选）：表注。",
            },
            "equations[]": {
                "id": "string（可选）：编号（如 S1）。",
                "expr": "string：LaTeX 数学表达式。",
                "where": "string（可选）：符号释义说明。",
            },
        },
        "notes": [
            "顶层别名 si_figures→figures、si_tables→tables、si_notes→notes、si_equations→equations 仅在规范键缺失时生效。",
            "会自动输出 S 前缀编号的 supplementary.tex、supplementary.docx 与 si_manifest.json。",
        ],
    },
    "cover-letter": {
        "summary": "顶刊投稿 Cover Letter 生成 Spec（由 _submission_extras.build_cover_letter 执行）。",
        "required_fields": {
            "title": "string（非空）：投稿论文标题。",
        },
        "optional_fields": {
            "venue": "string：目标期刊/会议（nature / science / cell / nejm / lancet / neurips / cvpr）。",
            "article_type": "string：稿件类型（如 Article / Research Article / Original Article）。",
            "date": "string：信件日期（YYYY-MM-DD）。",
            "editor_name": "string：编辑姓名（可选）。",
            "novelty_pitch": "string：核心创新点与学术意义阐述。",
            "why_venue": "string：契合目标期刊的理由。",
            "key_findings": "list[string] | string：核心发现要点列表。",
            "suggested_reviewers": "list[object | string]：推荐审稿人列表。",
            "excluded_reviewers": "list[object | string]：回避审稿人列表。",
            "declarations": "object：投稿声明映射（originality / competing_interests / data_availability / code_availability / ethics）。",
            "corresponding_author": "object | string：通讯作者信息（name / affiliation / email / orcid / address）。",
            "authors": "list[object | string] | string：全部作者列表。",
        },
        "aliases": {
            "manuscript_title": "title",
            "manuscript_type": "article_type",
            "significance": "novelty_pitch",
            "pitch": "novelty_pitch",
            "author": "authors",
        },
        "nested_schemas": {},
        "notes": [
            "输出 cover_letter.md、cover_letter.tex 与 cover_letter.docx。",
            "manuscript_title→title、manuscript_type→article_type、significance/pitch→novelty_pitch 仅在规范键缺失时生效。",
        ],
    },
    "star-methods": {
        "summary": "Cell Press STAR Methods Key Resources Table (KRT) 生成 Spec（由 _submission_extras.build_star_methods_krt 执行）。",
        "required_fields": {
            "resources": "list[object]（非空，或提供非空 categories 对象）：关键实验资源条目数组。",
        },
        "optional_fields": {
            "title": "string：表格标题（默认 Key Resources Table）。",
            "categories": "object：按 STAR Methods 类别分组的资源字典（与 resources 可二选一或并用）。",
        },
        "aliases": {
            "items": "resources",
            "resources[].resource": "resources[].reagent",
            "resources[].name": "resources[].reagent",
            "resources[].vendor": "resources[].source",
            "resources[].id": "resources[].identifier",
        },
        "nested_schemas": {
            "resources[]": {
                "category": "string：资源类别（Antibodies / Experimental models: Cell lines / Deposited data / Software and algorithms 等）。",
                "reagent": "string：试剂或资源名称。",
                "source": "string：来源或供应商。",
                "identifier": "string：唯一标识（RRID / Cat# / CAS / DOI / Accession）。",
            },
        },
        "notes": [
            "输出 key_resources_table.md、.tex、.docx 与 .xlsx 四格式产物。",
            "顶层别名 items→resources 与条目级 resource/name→reagent、vendor→source、id→identifier 自动归一。",
        ],
    },
    "multi-brand": {
        "summary": "3 层多品牌 OKLCH 主题矩阵生成 Spec（由 _ui_kit.multi_brand.build_multi_brand_matrix 执行）。",
        "required_fields": {
            "brands": "list[object]（至少 2 项）：品牌主题条目数组，每项需指定 seed 或 palette。",
        },
        "optional_fields": {
            "title": "string：多品牌矩阵标题。",
            "description": "string：矩阵用途或设计体系说明。",
        },
        "aliases": {
            "themes": "brands",
        },
        "nested_schemas": {
            "brands[]": {
                "id": "string：品牌唯一标识（slug）。",
                "name": "string（可选）：品牌展示名称。",
                "seed": "string（与 palette 至少二选一）：品牌主色十六进制（#RRGGBB）。",
                "palette": "string（与 seed 至少二选一）：内置色板名称。",
                "seed_scheme": "string（可选）：派生方案（默认 tonal）。",
                "font_style": "string（可选）：字体风格预设。",
            },
        },
        "notes": [
            "build_multi_brand_matrix 要求至少 2 个品牌条目，且 brand id 不得重复。",
            "输出 multi-brand-tokens.css、brands/<id>.dtcg.json、contrast_matrix.json 与 multi-brand-preview.html。",
        ],
    },
    "spot-prepress": {
        "summary": "PDF/X-4 专色烫金/局部 UV 叠印印前通道 Spec（由 _poster_factory.spot_prepress.build_spot_overprint_pdf 执行）。",
        "required_fields": {
            "regions": "list[object]（非空）：专色叠印区域数组（rect / circle / frame）。",
        },
        "optional_fields": {
            "src": "string：输入底稿路径（PDF / PNG / JPG）。",
            "bleed_mm": "number：出血宽度（毫米，默认 3.0）。",
            "pdfx_intent": "string：PDF/X-4 OutputIntent（默认 FOGRA39）。",
            "proof_png": "string：双栏印前打样对照图输出路径。",
            "title": "string：印前作业标题。",
        },
        "aliases": {
            "spot_regions": "regions",
            "source": "src",
            "intent": "pdfx_intent",
            "regions[].spot": "regions[].channel",
            "regions[].type": "regions[].shape",
        },
        "nested_schemas": {
            "regions[]": {
                "channel": "string：专色通道名（如 Spot-Foil-Gold / Spot-Foil-Silver / Spot-UV / Spot-Emboss）。",
                "shape": "string（可选）：几何形状（rect / circle / frame，默认 rect）。",
                "units": "string（可选）：坐标单位（norm / pt / mm / px，缺省自动推断）。",
                "x": "number（可选）：左上角 X 坐标。",
                "y": "number（可选）：左上角 Y 坐标。",
                "w": "number（可选）：矩形宽度。",
                "h": "number（可选）：矩形高度。",
                "cx": "number（可选）：圆心 X 坐标（circle 模式）。",
                "cy": "number（可选）：圆心 Y 坐标（circle 模式）。",
                "r": "number（可选）：半径（circle 模式）。",
                "tint": "number（可选）：油墨网点浓度 [0.0, 1.0]，默认 1.0。",
            },
        },
        "notes": [
            "顶层别名 spot_regions→regions、source→src、intent→pdfx_intent 仅在规范键缺失时生效。",
            "regions[] 内所有数值位于 [0, 1] 时自动按归一化坐标（norm）解析。",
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


def get_spec_schema_compact(target: str) -> dict[str, Any]:
    """返回指定目标的极简机器可读 Schema（仅键名与别名映射），显著降低 Token 占用。"""
    full = get_spec_schema(target)
    return {
        "target": full["target"],
        "required": list(full["required_fields"].keys()),
        "optional": list(full["optional_fields"].keys()),
        "aliases": copy.deepcopy(full["aliases"]),
    }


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

    if key == "conference-poster":
        return {
            "preset": "neurips",
            "columns": 2,
            "palette": "academic-paper",
            "header_style": "banner",
            "venue": "NeurIPS 2025",
            "title": "轻量化契约校验在学术展板编排中的应用",
            "authors": ["张三", "李四"],
            "affiliation": "示例人工智能实验室",
            "badge": "Spotlight",
            "sections": [
                {
                    "num": "1",
                    "title": "研究背景与动机",
                    "col": 1,
                    "paragraphs": ["声明式 Spec 可显著降低多目标渲染的字段误写率。"],
                    "bullets": ["纯标准库实现", "向后兼容全部存量目标"],
                },
                {
                    "num": "2",
                    "title": "核心结果",
                    "col": 2,
                    "metrics": [{"label": "首次通过率", "value": "98.2%"}],
                    "takeaway": "零外部依赖即可实现强契约自省。",
                },
            ],
            "contact": "contact@example.edu",
        }

    if key == "graphical-abstract":
        return {
            "preset": "elsevier",
            "layout": "horizontal",
            "palette": "academic-paper",
            "show_header": True,
            "title": "从声明式 Spec 到出版级图形摘要的自动化流程",
            "stages": [
                {
                    "tag": "Stage 1",
                    "title": "结构化输入",
                    "bullets": ["JSON Spec 校验", "字段别名归一"],
                    "arrow_label": "验证通过",
                },
                {
                    "tag": "Stage 2",
                    "title": "高质量渲染",
                    "highlight": True,
                    "metrics": [{"label": "DPI", "value": "300"}],
                    "bullets": ["OKLCH 配色", "矢量排版"],
                },
            ],
            "takeaway": "一次声明即可输出符合期刊尺寸规范的图文摘要。",
        }

    if key == "storyboard":
        return {
            "layout": "widescreen-16x9",
            "style": "ft",
            "palette": "academic-paper",
            "theme_mode": "light",
            "grid_cols": 2,
            "kicker": "季度简报",
            "title": "自动化契约校验显著降低返工率",
            "subtitle": "2024–2025 研发效能追踪",
            "kpis": [
                {"label": "首次通过率", "value": "98.2%", "delta": "+14.1pp", "positive": True},
                {"label": "平均耗时", "value": "1.2s", "delta": "-35%", "positive": True},
            ],
            "panels": [
                {
                    "title": "通过率趋势",
                    "chart_spec": {
                        "type": "story_line",
                        "x": ["2024 Q1", "2024 Q2", "2025 Q1", "2025 Q2"],
                        "series": [{"name": "通过率", "values": [84.1, 89.5, 94.8, 98.2], "highlight": True}],
                    },
                },
                {
                    "title": "问题分布",
                    "chart_spec": {"type": "bar_ranked", "labels": ["字段拼写", "别名混用", "路径缺失"], "values": [42, 31, 18]},
                    # replaced by inline chart_spec
                    # replaced by inline chart_spec
                    # replaced by inline chart_spec
                },
            ],
            "takeaways": [{"title": "核心结论", "body": "别名归一消除 80% 以上的常见拼写错误。"}],
            "source": "内部效能示例数据",
        }

    if key == "poster":
        return {
            "template": "event-poster",
            "palette": "academic-paper",
            "eyebrow": "年度技术论坛",
            "title": "设计工程与自动化出版实践",
            "subtitle": "构建可验证、零依赖的全栈视觉工具链",
            "meta": ["2026-05-18 14:00", "北京 · 示例国际会议中心"],
            "features": ["OKLCH 审美内核", "跨端一致性门禁", "声明式 JSON Spec"],
            "cta": "扫码报名参会",
            "brand": "青禾设计工坊",
        }

    if key == "pathway":
        return {
            "title": "RTK–RAS–MAPK 信号转导通路",
            "subtitle": "从细胞外配体结合到核内转录激活的经典级联",
            "layout": "compartmental",
            "direction": "TB",
            "style": "nature",
            "palette": "academic-paper",
            "legend": True,
            "compartments": [
                {"id": "extracellular", "label": "胞外空间", "type": "extracellular", "order": 0},
                {"id": "membrane", "label": "细胞膜", "type": "membrane", "order": 1},
                {"id": "cytosol", "label": "细胞质", "type": "cytosol", "order": 2},
                {"id": "nucleus", "label": "细胞核", "type": "nucleus", "order": 3},
            ],
            "nodes": [
                {"id": "egf", "label": "EGF", "type": "ligand", "compartment": "extracellular"},
                {"id": "egfr", "label": "EGFR", "type": "receptor", "compartment": "membrane", "state": "active"},
                {"id": "ras", "label": "RAS-GTP", "type": "protein", "compartment": "cytosol"},
                {"id": "raf", "label": "RAF", "type": "kinase", "compartment": "cytosol"},
                {"id": "mek", "label": "MEK1/2", "type": "kinase", "compartment": "cytosol", "state": "phosphorylated"},
                {"id": "erk", "label": "ERK1/2", "type": "kinase", "compartment": "cytosol", "state": "phosphorylated"},
                {"id": "tf", "label": "c-FOS / ELK1", "type": "tf", "compartment": "nucleus"},
            ],
            "edges": [
                {"source": "egf", "target": "egfr", "type": "binding", "label": "二聚化"},
                {"source": "egfr", "target": "ras", "type": "activation"},
                {"source": "ras", "target": "raf", "type": "activation"},
                {"source": "raf", "target": "mek", "type": "phosphorylation", "label": "+P"},
                {"source": "mek", "target": "erk", "type": "phosphorylation", "label": "+P"},
                {"source": "erk", "target": "tf", "type": "transcription", "label": "核转位"},
                {"source": "erk", "target": "raf", "type": "inhibition", "style": "dashed", "label": "负反馈"},
            ],
            "annotations": [
                {"text": "磷酸化级联放大下游转录信号", "target": "mek"},
            ],
            "source": "KEGG MAPK Signaling Pathway 示例",
        }

    if key == "supplementary":
        return {
            "title": "Single-Cell Chromatin Remodeling During Cardiac Regeneration",
            "authors": ["Wei Chen", "Mei Lin"],
            "venue": "Nature Communications",
            "notes": [
                {
                    "id": "S1",
                    "title": "Quality Control and Batch Integration",
                    "body": "Nuclei with fewer than 500 detected fragments or TSS enrichment below 4.0 were excluded prior to Harmony batch integration.",
                },
            ],
            "tables": [
                {
                    "id": "S1",
                    "caption": "Summary statistics of snATAC-seq libraries across post-injury timepoints.",
                    "headers": ["Sample", "Timepoint", "Nuclei", "Median Fragments"],
                    "rows": [
                        ["CR-01", "Day 0 (Sham)", "6420", "14850"],
                        ["CR-02", "Day 7 Post-MI", "7115", "13920"],
                    ],
                    "note": "Values reflect post-filtering high-quality nuclei.",
                },
            ],
            "equations": [
                {
                    "id": "S1",
                    "expr": r"S_i = \frac{c_i - \mu_i}{\sigma_i}",
                    "where": r"$c_i$ denotes normalized accessibility and $\mu_i, \sigma_i$ are GC-matched background statistics.",
                },
            ],
        }

    if key == "cover-letter":
        return {
            "venue": "nature",
            "title": "Single-Cell Chromatin Remodeling Unlocks Adult Mammalian Cardiac Regeneration",
            "article_type": "Article",
            "date": "2026-06-15",
            "editor_name": "Chief Editor",
            "novelty_pitch": "We identify a transient chromatin state that reactivates cardiomyocyte proliferation after myocardial infarction without inducing fibrotic arrhythmias.",
            "why_venue": "This mechanistic advance bridges developmental epigenetics and translational cardiology, aligning directly with Nature's broad interdisciplinary readership.",
            "key_findings": [
                "Paired snRNA-seq and snATAC-seq across 42,000 cardiac nuclei resolves a regenerative enhancer switch.",
                "Targeted activation improves left-ventricular ejection fraction by 18.4% at week 8.",
            ],
            "suggested_reviewers": [
                {"name": "Dr. Elena Morales", "affiliation": "Harvard Medical School", "email": "em@example.edu"},
            ],
            "corresponding_author": {
                "name": "Prof. Wei Chen",
                "affiliation": "Institute of Molecular Cardiology",
                "email": "wchen@example.edu",
                "orcid": "0000-0002-1825-0097",
            },
            "authors": ["Wei Chen", "Mei Lin", "David Patel"],
        }

    if key == "star-methods":
        return {
            "title": "Key Resources Table",
            "resources": [
                {
                    "category": "Antibodies",
                    "reagent": "Rabbit monoclonal anti-cTnT",
                    "source": "Abcam",
                    "identifier": "Cat# ab209813; RRID:AB_2893142",
                },
                {
                    "category": "Experimental models: Cell lines",
                    "reagent": "HEK293T",
                    "source": "ATCC",
                    "identifier": "Cat# CRL-3216; RRID:CVCL_0063",
                },
                {
                    "category": "Deposited data",
                    "reagent": "Cardiac snATAC-seq raw and processed data",
                    "source": "NCBI GEO",
                    "identifier": "GSE248912",
                },
                {
                    "category": "Software and algorithms",
                    "reagent": "ArchR v1.0.2",
                    "source": "Greenleaf Lab",
                    "identifier": "RRID:SCR_020982",
                },
            ],
        }

    if key == "multi-brand":
        return {
            "title": "Multi-Brand OKLCH Token Matrix",
            "brands": [
                {"id": "celadon", "name": "Celadon Craft", "seed": "#1F5E51"},
                {"id": "amber", "name": "Amber Editorial", "seed": "#B45309"},
                {"id": "academic", "name": "Academic Paper", "palette": "academic-paper"},
            ],
        }

    if key == "spot-prepress":
        return {
            "title": "Annual Conference Poster Spot Finish",
            "bleed_mm": 3.0,
            "pdfx_intent": "FOGRA39",
            "regions": [
                {
                    "channel": "Spot-Foil-Gold",
                    "shape": "rect",
                    "units": "norm",
                    "x": 0.1,
                    "y": 0.08,
                    "w": 0.8,
                    "h": 0.12,
                    "tint": 1.0,
                },
                {
                    "channel": "Spot-UV",
                    "shape": "circle",
                    "units": "norm",
                    "cx": 0.5,
                    "cy": 0.55,
                    "r": 0.18,
                    "tint": 1.0,
                },
            ],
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

    # content / body / text -> paragraphs（仅当 paragraphs 缺失或为空时，绝不覆盖已有 paragraphs）
    if not sec.get("paragraphs"):
        for body_alias in ("content", "body", "text"):
            if body_alias not in sec:
                continue
            raw_body = sec[body_alias]
            if isinstance(raw_body, str):
                sec["paragraphs"] = [raw_body] if raw_body.strip() else []
                sec.pop(body_alias)
                _record_alias(aliases_applied, warnings, sec_path, body_alias, "paragraphs")
                break
            elif isinstance(raw_body, list):
                sec["paragraphs"] = [str(item) for item in raw_body if item is not None]
                sec.pop(body_alias)
                _record_alias(aliases_applied, warnings, sec_path, body_alias, "paragraphs")
                break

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
    if target == "conference-poster":
        return {"cols", "conference", "affiliations", "author"}
    if target == "graphical-abstract":
        return {"steps", "panels"}
    if target == "storyboard":
        return {"cols", "subpanels"}
    if target == "poster":
        return {"heading", "brand_name", "bg_image", "author", "venue"}
    if target == "pathway":
        return {"layers", "elements", "links", "interactions"}
    if target == "supplementary":
        return {"si_figures", "si_tables", "si_notes", "si_equations", "author"}
    if target == "cover-letter":
        return {"manuscript_title", "manuscript_type", "significance", "pitch", "author"}
    if target == "star-methods":
        return {"items"}
    if target == "multi-brand":
        return {"themes"}
    if target == "spot-prepress":
        return {"spot_regions", "source", "intent"}
    return set()


def prepare_runtime_spec(
    target: str,
    spec: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, str]], list[str]]:
    """深拷贝 Spec 并执行非破坏性别名归一与拼写建议校验，绝对保留所有未知高级扩展键。"""
    res = normalize_and_validate_spec(target, spec, strict=False)
    normalized = res["normalized"] if isinstance(res.get("normalized"), dict) else {}
    aliases_applied = list(res.get("aliases_applied") or [])
    warnings = list(res.get("warnings") or [])
    return normalized, aliases_applied, warnings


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
        if chart_type == "bar":
            warnings.append("图表类型 'bar' 在 editorial-chart 中不受支持，建议改用 'bar_ranked'。")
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

    elif key == "conference-poster":
        for src_k, dst_k in (("cols", "columns"), ("conference", "venue"), ("affiliations", "affiliation")):
            if dst_k not in normalized and src_k in normalized:
                normalized[dst_k] = normalized.pop(src_k)
                _record_alias(aliases_applied, warnings, "$", src_k, dst_k)
        if "authors" not in normalized and "author" in normalized:
            raw_author = normalized.pop("author")
            if isinstance(raw_author, str):
                normalized["authors"] = [raw_author.strip()] if raw_author.strip() else []
            else:
                normalized["authors"] = raw_author
            _record_alias(aliases_applied, warnings, "$", "author", "authors")
        sections = normalized.get("sections")
        if isinstance(sections, list):
            for idx, sec in enumerate(sections):
                if not isinstance(sec, dict):
                    continue
                sec_path = f"sections[{idx}]"
                if "title" not in sec and "heading" in sec:
                    sec["title"] = sec.pop("heading")
                    _record_alias(aliases_applied, warnings, sec_path, "heading", "title")
                if "col" not in sec and "column" in sec:
                    sec["col"] = sec.pop("column")
                    _record_alias(aliases_applied, warnings, sec_path, "column", "col")

    elif key == "graphical-abstract":
        if "stages" not in normalized:
            if "steps" in normalized:
                normalized["stages"] = normalized.pop("steps")
                _record_alias(aliases_applied, warnings, "$", "steps", "stages")
            elif "panels" in normalized:
                normalized["stages"] = normalized.pop("panels")
                _record_alias(aliases_applied, warnings, "$", "panels", "stages")
        stages = normalized.get("stages")
        if isinstance(stages, list):
            for idx, st in enumerate(stages):
                if not isinstance(st, dict):
                    continue
                st_path = f"stages[{idx}]"
                if "title" not in st and "heading" in st:
                    st["title"] = st.pop("heading")
                    _record_alias(aliases_applied, warnings, st_path, "heading", "title")
                if "tag" not in st and "label" in st:
                    st["tag"] = st.pop("label")
                    _record_alias(aliases_applied, warnings, st_path, "label", "tag")

    elif key == "storyboard":
        if "grid_cols" not in normalized and "cols" in normalized:
            normalized["grid_cols"] = normalized.pop("cols")
            _record_alias(aliases_applied, warnings, "$", "cols", "grid_cols")
        if "panels" not in normalized and "subpanels" in normalized:
            normalized["panels"] = normalized.pop("subpanels")
            _record_alias(aliases_applied, warnings, "$", "subpanels", "panels")
        panels = normalized.get("panels")
        if isinstance(panels, list):
            for idx, panel in enumerate(panels):
                if not isinstance(panel, dict):
                    continue
                p_path = f"panels[{idx}]"
                for src_k, dst_k in (
                    ("type", "chart_type"),
                    ("x", "x_col"),
                    ("y", "y_cols"),
                    ("data", "data_path"),
                ):
                    if dst_k not in panel and src_k in panel:
                        panel[dst_k] = panel.pop(src_k)
                        _record_alias(aliases_applied, warnings, p_path, src_k, dst_k)

    elif key == "poster":
        for src_k, dst_k in (
            ("heading", "title"),
            ("brand_name", "brand"),
            ("bg_image", "hero_image"),
            ("author", "authors"),
            ("venue", "conference"),
        ):
            if dst_k not in normalized and src_k in normalized:
                normalized[dst_k] = normalized.pop(src_k)
                _record_alias(aliases_applied, warnings, "$", src_k, dst_k)

    elif key == "pathway":
        if "compartments" not in normalized and "layers" in normalized:
            normalized["compartments"] = normalized.pop("layers")
            _record_alias(aliases_applied, warnings, "$", "layers", "compartments")
        if "nodes" not in normalized and "elements" in normalized:
            normalized["nodes"] = normalized.pop("elements")
            _record_alias(aliases_applied, warnings, "$", "elements", "nodes")
        if "edges" not in normalized:
            if "links" in normalized:
                normalized["edges"] = normalized.pop("links")
                _record_alias(aliases_applied, warnings, "$", "links", "edges")
            elif "interactions" in normalized:
                normalized["edges"] = normalized.pop("interactions")
                _record_alias(aliases_applied, warnings, "$", "interactions", "edges")
        edges = normalized.get("edges")
        if isinstance(edges, list):
            for idx, edge in enumerate(edges):
                if not isinstance(edge, dict):
                    continue
                edge_path = f"edges[{idx}]"
                if "source" not in edge and "from" in edge:
                    edge["source"] = edge.pop("from")
                    _record_alias(aliases_applied, warnings, edge_path, "from", "source")
                if "target" not in edge and "to" in edge:
                    edge["target"] = edge.pop("to")
                    _record_alias(aliases_applied, warnings, edge_path, "to", "target")

    elif key == "supplementary":
        for src_k, dst_k in (
            ("si_figures", "figures"),
            ("si_tables", "tables"),
            ("si_notes", "notes"),
            ("si_equations", "equations"),
        ):
            if dst_k not in normalized and src_k in normalized:
                normalized[dst_k] = normalized.pop(src_k)
                _record_alias(aliases_applied, warnings, "$", src_k, dst_k)
        if "authors" not in normalized and "author" in normalized:
            raw_author = normalized.pop("author")
            if isinstance(raw_author, str):
                normalized["authors"] = [raw_author.strip()] if raw_author.strip() else []
            else:
                normalized["authors"] = raw_author
            _record_alias(aliases_applied, warnings, "$", "author", "authors")
        tables = normalized.get("tables")
        if isinstance(tables, list):
            for idx, tbl in enumerate(tables):
                if isinstance(tbl, dict) and "headers" not in tbl and "columns" in tbl:
                    tbl["headers"] = tbl.pop("columns")
                    _record_alias(aliases_applied, warnings, f"tables[{idx}]", "columns", "headers")
        equations = normalized.get("equations")
        if isinstance(equations, list):
            for idx, eq in enumerate(equations):
                if not isinstance(eq, dict):
                    continue
                if eq.get("expr") in (None, ""):
                    if "tex" in eq:
                        eq["expr"] = eq.pop("tex")
                        _record_alias(aliases_applied, warnings, f"equations[{idx}]", "tex", "expr")
                    elif "latex" in eq:
                        eq["expr"] = eq.pop("latex")
                        _record_alias(aliases_applied, warnings, f"equations[{idx}]", "latex", "expr")

    elif key == "cover-letter":
        for src_k, dst_k in (
            ("manuscript_title", "title"),
            ("manuscript_type", "article_type"),
            ("significance", "novelty_pitch"),
            ("pitch", "novelty_pitch"),
        ):
            if dst_k not in normalized and src_k in normalized:
                normalized[dst_k] = normalized.pop(src_k)
                _record_alias(aliases_applied, warnings, "$", src_k, dst_k)
        if "authors" not in normalized and "author" in normalized:
            raw_author = normalized.pop("author")
            if isinstance(raw_author, str):
                normalized["authors"] = [raw_author.strip()] if raw_author.strip() else []
            else:
                normalized["authors"] = raw_author
            _record_alias(aliases_applied, warnings, "$", "author", "authors")

    elif key == "star-methods":
        if "resources" not in normalized and "items" in normalized:
            normalized["resources"] = normalized.pop("items")
            _record_alias(aliases_applied, warnings, "$", "items", "resources")
        resources = normalized.get("resources")
        if isinstance(resources, list):
            for idx, entry in enumerate(resources):
                if not isinstance(entry, dict):
                    continue
                r_path = f"resources[{idx}]"
                if "reagent" not in entry:
                    if "resource" in entry:
                        entry["reagent"] = entry.pop("resource")
                        _record_alias(aliases_applied, warnings, r_path, "resource", "reagent")
                    elif "name" in entry:
                        entry["reagent"] = entry.pop("name")
                        _record_alias(aliases_applied, warnings, r_path, "name", "reagent")
                if "source" not in entry and "vendor" in entry:
                    entry["source"] = entry.pop("vendor")
                    _record_alias(aliases_applied, warnings, r_path, "vendor", "source")
                if "identifier" not in entry and "id" in entry:
                    entry["identifier"] = entry.pop("id")
                    _record_alias(aliases_applied, warnings, r_path, "id", "identifier")

    elif key == "multi-brand":
        if "brands" not in normalized and "themes" in normalized:
            normalized["brands"] = normalized.pop("themes")
            _record_alias(aliases_applied, warnings, "$", "themes", "brands")

    elif key == "spot-prepress":
        for src_k, dst_k in (
            ("spot_regions", "regions"),
            ("source", "src"),
            ("intent", "pdfx_intent"),
        ):
            if dst_k not in normalized and src_k in normalized:
                normalized[dst_k] = normalized.pop(src_k)
                _record_alias(aliases_applied, warnings, "$", src_k, dst_k)
        regions = normalized.get("regions")
        if isinstance(regions, list):
            for idx, region in enumerate(regions):
                if not isinstance(region, dict):
                    continue
                r_path = f"regions[{idx}]"
                if "channel" not in region and "spot" in region:
                    region["channel"] = region.pop("spot")
                    _record_alias(aliases_applied, warnings, r_path, "spot", "channel")
                if "shape" not in region and "type" in region:
                    region["shape"] = region.pop("type")
                    _record_alias(aliases_applied, warnings, r_path, "type", "shape")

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

    elif key == "conference-poster":
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")
        sections = normalized.get("sections")
        if not isinstance(sections, list) or not sections:
            errors.append("缺少必填字段：sections（需为非空数组）。")

    elif key == "graphical-abstract":
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")
        stages = normalized.get("stages")
        if not isinstance(stages, list) or not stages:
            errors.append("缺少必填字段：stages（需为非空数组）。")

    elif key == "storyboard":
        panels = normalized.get("panels")
        if not isinstance(panels, list) or not panels:
            errors.append("缺少必填字段：panels（需为非空数组）。")

    elif key == "poster":
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")

    elif key == "pathway":
        nodes = normalized.get("nodes")
        if not isinstance(nodes, list) or not nodes:
            errors.append("缺少必填字段：nodes（需为非空数组）。")

    elif key == "supplementary":
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")

    elif key == "cover-letter":
        if not isinstance(normalized.get("title"), str) or not normalized["title"].strip():
            errors.append("缺少必填字段：title（需为非空字符串）。")

    elif key == "star-methods":
        resources = normalized.get("resources")
        categories = normalized.get("categories")
        has_resources = isinstance(resources, list) and len(resources) > 0
        has_categories = isinstance(categories, dict) and len(categories) > 0
        if not has_resources and not has_categories:
            errors.append("缺少必填字段：resources（非空数组）或 categories（非空对象）。")

    elif key == "multi-brand":
        brands = normalized.get("brands")
        if not isinstance(brands, list) or len(brands) < 2:
            errors.append("缺少必填字段：brands（需为至少包含 2 个品牌条目的数组）。")

    elif key == "spot-prepress":
        regions = normalized.get("regions")
        if not isinstance(regions, list) or not regions:
            errors.append("缺少必填字段：regions（需为非空数组）。")

    # 3. 未知顶层字段检查与拼写纠错建议
    allowed_set = set(allowed_top)
    for field_name in normalized:
        if field_name in allowed_set or field_name in known_aliases:
            continue
        if isinstance(field_name, str):
            matches = difflib.get_close_matches(field_name, allowed_top, n=1, cutoff=0.55)
        else:
            matches = []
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
