"""Biomedical & Clinical AI Reporting Guidelines Checklist Auditor (MIT).

Zero new dependencies (stdlib + existing optional repo deps `pymupdf` and
`python-docx` loaded lazily; SARIF 2.1.0 via `_diagnostics.write_sarif_log`).

Supported guidelines:
- ``tripod-ai``    : TRIPOD+AI 2024
- ``strobe``       : STROBE (Observational Studies)
- ``arrive``       : ARRIVE 2.0 (Animal Research)
- ``consort-2025`` : CONSORT 2025 (Randomized Trials)
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

from _common import configure_utf8_stdio, import_pymupdf
from _diagnostics import write_sarif_log

SUPPORTED_EXTENSIONS = frozenset({".pdf", ".docx", ".tex", ".md", ".txt"})

REPORTING_CHECKLISTS: dict[str, dict[str, Any]] = {
    "tripod-ai": {
        "title": "TRIPOD+AI 2024",
        "version": "2024",
        "items": [
            {
                "id": "1",
                "section": "Title",
                "item": "Identify the study as developing or evaluating a prediction model (including AI/ML).",
                "required": True,
                "patterns": (r"\bprediction\s+model\b", r"\bpredictive\s+model\b", r"\bprognostic\s+model\b", r"\bmachine\s+learning\b", r"\bdeep\s+learning\b", r"预测模型", r"机器学习", r"深度学习"),
            },
            {
                "id": "2",
                "section": "Abstract",
                "item": "Provide structured abstract covering objectives, data, methods, performance, and limitations.",
                "required": True,
                "patterns": (r"\babstract\b", r"\bstructured\s+abstract\b", r"摘要"),
            },
            {
                "id": "3",
                "section": "Background",
                "item": "Explain healthcare context, intended use, and clinical rationale for the model.",
                "required": True,
                "patterns": (r"\bintended\s+use\b", r"\bclinical\s+(?:rationale|utility|need|context)\b", r"\bbackground\b", r"临床背景", r"预期用途", r"临床价值"),
            },
            {
                "id": "4",
                "section": "Data Sources",
                "item": "Describe data source, study design, setting, dates, and recruitment sites.",
                "required": True,
                "patterns": (r"\bdata\s+source", r"\bstudy\s+design\b", r"\bcohort\b", r"\bmulti-?cent(?:er|re)\b", r"数据来源", r"研究设计", r"队列"),
            },
            {
                "id": "5",
                "section": "Participants",
                "item": "Specify eligibility criteria, participant characteristics, and sample representativeness.",
                "required": True,
                "patterns": (r"\beligibility\b", r"\binclusion\s+criteria\b", r"\bexclusion\s+criteria\b", r"纳入标准", r"排除标准", r"入组"),
            },
            {
                "id": "6",
                "section": "Data Preparation",
                "item": "Detail preprocessing, feature engineering, and handling of missing data.",
                "required": True,
                "patterns": (r"\bmissing\s+data\b", r"\bimput(?:e|ation|ed)\b", r"\bpreprocess", r"\bfeature\s+(?:engineering|selection)\b", r"缺失值", r"插补", r"预处理", r"特征工程"),
            },
            {
                "id": "7",
                "section": "Outcome",
                "item": "Clearly define the outcome predicted, measurement timing, and blind assessment.",
                "required": True,
                "patterns": (r"\boutcome\s+(?:definition|was\s+defined|assessment)\b", r"\bprimary\s+outcome\b", r"\bground\s+truth\b", r"结局定义", r"主要结局", r"金标准"),
            },
            {
                "id": "8",
                "section": "Sample Size",
                "item": "Explain how study sample size was determined or justified (e.g., events per parameter).",
                "required": True,
                "patterns": (r"\bsample\s+size\b", r"\bevents?\s+per\s+(?:variable|parameter)\b", r"\bpower\s+calculation\b", r"样本量", r"功效分析"),
            },
            {
                "id": "9",
                "section": "Model Development",
                "item": "Specify model architecture, hyperparameter tuning, and internal validation strategy.",
                "required": True,
                "patterns": (r"\bhyperparameter", r"\bcross-?validation\b", r"\binternal\s+validation\b", r"\btrain(?:ing)?[\s/-]+(?:val|test)\b", r"超参数", r"交叉验证", r"内部验证"),
            },
            {
                "id": "10",
                "section": "Fairness & Bias",
                "item": "Report fairness/subgroup evaluation across demographic or clinical subgroups.",
                "required": False,
                "patterns": (r"\bfairness\b", r"\bsubgroup\s+analys", r"\balgorithmic\s+bias\b", r"\bdisparit(?:y|ies)\b", r"公平性", r"亚组分析", r"偏倚"),
            },
            {
                "id": "11",
                "section": "Performance Metrics",
                "item": "Report discrimination (AUC/C-index), calibration, and clinical utility (DCA) with 95% CIs.",
                "required": True,
                "patterns": (r"\bauc\b|\bauroc\b|\bc-?index\b", r"\bcalibration\b", r"\bdecision\s+curve\b", r"曲线下面积", r"校准曲线", r"决策曲线"),
            },
            {
                "id": "12",
                "section": "External Validation",
                "item": "Describe external/temporal/geographic validation or explain why not performed.",
                "required": True,
                "patterns": (r"\bexternal\s+validation\b", r"\btemporal\s+validation\b", r"\bindependent\s+cohort\b", r"外部验证", r"独立队列", r"时间验证"),
            },
            {
                "id": "13",
                "section": "Explainability & Open Science",
                "item": "Provide model explainability (e.g., SHAP) and code/data availability statement.",
                "required": False,
                "patterns": (r"\bshap\b|\bexplainab|\binterpretab", r"\bcode\s+availability\b", r"\bdata\s+availability\b", r"\bgithub\b", r"可解释性", r"代码可用性", r"数据可用性"),
            },
            {
                "id": "14",
                "section": "Ethics & Limitations",
                "item": "Report IRB/ethics approval, funding, conflicts of interest, and key limitations.",
                "required": True,
                "patterns": (r"\bethic(?:s|al)\s+approv|\birb\b|\binstitutional\s+review\b", r"\blimitations\b", r"\bconflict\s+of\s+interest\b", r"伦理审查", r"局限性", r"利益冲突"),
            },
        ],
    },
    "strobe": {
        "title": "STROBE",
        "version": "2007/2024",
        "items": [
            {
                "id": "1",
                "section": "Title & Abstract",
                "item": "Indicate the observational study design (cohort, case-control, or cross-sectional).",
                "required": True,
                "patterns": (r"\bcohort\s+study\b", r"\bcase-?control\b", r"\bcross-?sectional\b", r"\bobservational\s+study\b", r"队列研究", r"病例对照", r"横断面研究", r"观察性研究"),
            },
            {
                "id": "2",
                "section": "Background",
                "item": "Explain scientific background, rationale, and prespecified objectives/hypotheses.",
                "required": True,
                "patterns": (r"\bobjective(?:s)?\b", r"\bhypothes(?:is|es)\b", r"\brationale\b", r"研究目的", r"研究假设", r"背景"),
            },
            {
                "id": "3",
                "section": "Setting",
                "item": "Describe setting, locations, and relevant dates (recruitment, exposure, follow-up).",
                "required": True,
                "patterns": (r"\bsetting\b", r"\bfollow-?up\b", r"\brecruit(?:ed|ment)\b", r"随访", r"招募", r"研究场所"),
            },
            {
                "id": "4",
                "section": "Participants",
                "item": "Give eligibility criteria, sources, and methods of participant selection.",
                "required": True,
                "patterns": (r"\beligibility\b", r"\binclusion\b", r"\bexclusion\b", r"\bparticipant(?:s)?\b", r"纳入标准", r"排除标准", r"研究对象"),
            },
            {
                "id": "5",
                "section": "Variables",
                "item": "Clearly define outcomes, exposures, predictors, confounders, and effect modifiers.",
                "required": True,
                "patterns": (r"\bconfounder(?:s|ing)?\b", r"\bexposure(?:s)?\b", r"\bcovariate(?:s)?\b", r"\beffect\s+modifier\b", r"混杂因素", r"暴露因素", r"协变量"),
            },
            {
                "id": "6",
                "section": "Data Sources",
                "item": "Describe measurement methods and comparability of assessment across groups.",
                "required": True,
                "patterns": (r"\bdata\s+source", r"\bmeasurement\b", r"\bassessment\s+method", r"数据来源", r"测量方法"),
            },
            {
                "id": "7",
                "section": "Bias",
                "item": "Describe efforts to address potential sources of bias (selection, recall, information).",
                "required": True,
                "patterns": (r"\bselection\s+bias\b", r"\brecall\s+bias\b", r"\bpotential\s+bias\b", r"\bpropensity\s+score\b", r"选择偏倚", r"回忆偏倚", r"倾向性评分"),
            },
            {
                "id": "8",
                "section": "Study Size",
                "item": "Explain how the study size was arrived at.",
                "required": True,
                "patterns": (r"\bstudy\s+size\b", r"\bsample\s+size\b", r"\bpower\b", r"样本量", r"研究规模"),
            },
            {
                "id": "9",
                "section": "Statistical Methods",
                "item": "Describe statistical methods including control for confounding, subgroups, and missing data.",
                "required": True,
                "patterns": (r"\bmultivariable\b|\bmultivariate\b", r"\bregression\b", r"\bmissing\s+data\b", r"\bsensitivity\s+analys", r"多因素", r"回归模型", r"敏感性分析", r"缺失值"),
            },
            {
                "id": "10",
                "section": "Participant Flow",
                "item": "Report numbers at each stage (eligible, included, analyzed) and reasons for non-participation.",
                "required": True,
                "patterns": (r"\bflow\s+diagram\b|\bparticipant\s+flow\b", r"\banalyzed\b|\banalysed\b", r"\bexcluded\b", r"流程图", r"排除原因", r"纳入分析"),
            },
            {
                "id": "11",
                "section": "Descriptive Data",
                "item": "Give baseline characteristics of study participants and missing-data counts per variable.",
                "required": True,
                "patterns": (r"\bbaseline\s+characteristics\b", r"\btable\s*1\b", r"\bmedian\b|\biqr\b", r"基线特征", r"表\s*1"),
            },
            {
                "id": "12",
                "section": "Main Results",
                "item": "Report unadjusted and confounder-adjusted estimates with 95% confidence intervals.",
                "required": True,
                "patterns": (r"\badjusted\s+(?:odds\s+ratio|hazard\s+ratio|risk\s+ratio|or|hr|rr)\b", r"\b95%\s*ci\b|\bconfidence\s+interval\b", r"置信区间", r"校正后", r"风险比", r"比值比"),
            },
            {
                "id": "13",
                "section": "Limitations & Bias",
                "item": "Discuss limitations, direction/magnitude of potential bias, and generalizability.",
                "required": True,
                "patterns": (r"\blimitations\b", r"\bgeneralizab|\bgeneralisab", r"\bexternal\s+validity\b", r"局限性", r"外推性", r"普适性"),
            },
            {
                "id": "14",
                "section": "Funding & Ethics",
                "item": "State funding sources, role of funders, and ethics approval.",
                "required": False,
                "patterns": (r"\bfunding\b|\bgrant\b", r"\bethic(?:s|al)\b|\birb\b", r"基金", r"资助", r"伦理"),
            },
        ],
    },
    "arrive": {
        "title": "ARRIVE 2.0",
        "version": "2.0",
        "items": [
            {
                "id": "1",
                "section": "Study Design",
                "item": "Specify groups being compared, control groups, and experimental unit.",
                "required": True,
                "patterns": (r"\bexperimental\s+unit\b", r"\bcontrol\s+group\b", r"\bstudy\s+design\b", r"\bvehicle\s+control\b", r"实验单元", r"对照组", r"实验设计"),
            },
            {
                "id": "2",
                "section": "Sample Size",
                "item": "State exact number of animals/units per group and sample-size justification.",
                "required": True,
                "patterns": (r"\bsample\s+size\b", r"\bper\s+group\b", r"\bpower\s+(?:analysis|calculation)\b", r"\bn\s*=\s*\d+", r"每组", r"样本量", r"功效分析"),
            },
            {
                "id": "3",
                "section": "Inclusion & Exclusion",
                "item": "Specify any criteria used to include/exclude animals or data points and report exclusions.",
                "required": True,
                "patterns": (r"\binclusion\s+criteria\b", r"\bexclusion\s+criteria\b", r"\bno\s+animals\s+were\s+excluded\b", r"纳入标准", r"排除标准", r"剔除"),
            },
            {
                "id": "4",
                "section": "Randomisation",
                "item": "State whether randomisation was used to allocate experimental units and method used.",
                "required": True,
                "patterns": (r"\brandomi[sz](?:ed|ation|ing)\b", r"\brandomly\s+(?:assigned|allocated)\b", r"随机分组", r"随机分配", r"随机化"),
            },
            {
                "id": "5",
                "section": "Blinding",
                "item": "Describe who was aware of group allocation during allocation, conduct, assessment, and analysis.",
                "required": True,
                "patterns": (r"\bblind(?:ed|ing)?\b", r"\bmasked\b", r"\binvestigator(?:s)?\s+were\s+unaware\b", r"盲法", r"双盲", r"单盲"),
            },
            {
                "id": "6",
                "section": "Outcome Measures",
                "item": "Clearly define all outcome measures assessed and identify the primary outcome.",
                "required": True,
                "patterns": (r"\bprimary\s+outcome\b", r"\boutcome\s+measure(?:s)?\b", r"\bendpoint(?:s)?\b", r"主要结局", r"观测指标", r"终点指标"),
            },
            {
                "id": "7",
                "section": "Statistical Methods",
                "item": "Provide details of statistical methods, software, and assumption checks.",
                "required": True,
                "patterns": (r"\bstatistical\s+(?:method|analysis)\b", r"\banova\b|\bmann-?whitney\b|\bt-?test\b", r"\bnormality\b", r"统计方法", r"统计分析", r"方差分析"),
            },
            {
                "id": "8",
                "section": "Experimental Animals",
                "item": "Provide species, strain, sex, age/developmental stage, and weight/health status.",
                "required": True,
                "patterns": (r"\bspecies\b|\bstrain\b|\bmice\b|\bmous(?:e)?\b|\brats?\b|\bc57bl\b", r"\bweeks?\s+old\b", r"\bmale\b|\bfemale\b", r"品系", r"小鼠", r"大鼠", r"周龄"),
            },
            {
                "id": "9",
                "section": "Experimental Procedures",
                "item": "Describe procedures in enough detail to replicate (dose, route, timing, anesthesia, analgesia).",
                "required": True,
                "patterns": (r"\banesthesi?a\b|\banalgesi?a\b|\bisoflurane\b", r"\bintraperitoneal\b|\bintravenous\b|\bgavage\b", r"\bmg/kg\b", r"麻醉", r"镇痛", r"给药", r"腹腔注射"),
            },
            {
                "id": "10",
                "section": "Results",
                "item": "Report summary/descriptive statistics and effect sizes with confidence intervals for each group.",
                "required": True,
                "patterns": (r"\bmean\s*(?:±|\+/-|sd|sem)\b", r"\beffect\s+size\b", r"\bconfidence\s+interval\b", r"\bp\s*[<=>]\s*0?\.\d+", r"均值", r"标准差", r"效应量", r"置信区间"),
            },
            {
                "id": "11",
                "section": "Housing & Husbandry",
                "item": "Provide housing conditions, light/dark cycle, temperature, diet, and enrichment.",
                "required": False,
                "patterns": (r"\bhousing\b", r"\blight/dark\b|\b12\s*h\s*light\b", r"\bad\s+libitum\b", r"\bspf\b", r"饲养条件", r"昼夜节律", r"自由饮水"),
            },
            {
                "id": "12",
                "section": "Protocol Registration",
                "item": "State whether a study protocol was registered before the study began.",
                "required": False,
                "patterns": (r"\bprotocol\s+(?:was\s+)?registered\b", r"\bpreclinicaltrials\b", r"方案注册", r"预注册"),
            },
            {
                "id": "13",
                "section": "Ethical Statement",
                "item": "Identify institutional animal ethics committee approval (IACUC) and protocol number.",
                "required": True,
                "patterns": (r"\biacuc\b", r"\banimal\s+(?:care|ethics|welfare)\b", r"\bethics\s+committee\b", r"动物伦理", r"伦理委员会"),
            },
            {
                "id": "14",
                "section": "Data Access & Conflicts",
                "item": "Provide data availability, funding, and competing interest disclosures.",
                "required": False,
                "patterns": (r"\bdata\s+availability\b", r"\bconflict\s+of\s+interest\b", r"\bfunding\b", r"数据可用性", r"利益冲突", r"资助"),
            },
        ],
    },
    "consort-2025": {
        "title": "CONSORT 2025",
        "version": "2025",
        "items": [
            {
                "id": "1",
                "section": "Title & Abstract",
                "item": "Identify the trial as randomized in the title and provide a structured abstract.",
                "required": True,
                "patterns": (r"\brandomi[sz]ed\s+(?:controlled\s+)?trial\b", r"\brct\b", r"\bstructured\s+abstract\b", r"随机对照试验", r"摘要"),
            },
            {
                "id": "2",
                "section": "Trial Registration",
                "item": "Provide trial registry name, registration number (e.g., NCT/ChiCTR), and protocol access.",
                "required": True,
                "patterns": (r"\bclinicaltrials\.gov\b", r"\bnct\d{6,}\b", r"\bchictr\b", r"\btrial\s+registration\b", r"试验注册", r"临床试验注册"),
            },
            {
                "id": "3",
                "section": "Open Science",
                "item": "State availability of statistical analysis plan (SAP), data sharing, and analysis code.",
                "required": False,
                "patterns": (r"\bstatistical\s+analysis\s+plan\b", r"\bdata\s+sharing\b", r"\bcode\s+availability\b", r"统计分析计划", r"数据共享", r"代码可用性"),
            },
            {
                "id": "4",
                "section": "Trial Design",
                "item": "Describe trial design (parallel, crossover, cluster, factorial) and allocation ratio.",
                "required": True,
                "patterns": (r"\bparallel-?group\b", r"\bcrossover\b", r"\ballocation\s+ratio\b|\b1:1\b", r"\bphase\s+(?:i|ii|iii|iv|1|2|3|4)\b", r"平行对照", r"分配比例", r"交叉设计"),
            },
            {
                "id": "5",
                "section": "Participants",
                "item": "Specify eligibility criteria, settings, and locations where data were collected.",
                "required": True,
                "patterns": (r"\beligibility\b", r"\binclusion\s+criteria\b", r"\bexclusion\s+criteria\b", r"\bmulti-?cent(?:er|re)\b", r"纳入标准", r"排除标准", r"多中心"),
            },
            {
                "id": "6",
                "section": "Interventions",
                "item": "Describe experimental and comparator interventions with sufficient detail for replication.",
                "required": True,
                "patterns": (r"\bintervention(?:s)?\b", r"\bplacebo\b|\bstandard\s+of\s+care\b|\bcomparator\b", r"\bdose\b|\bdosing\b", r"干预措施", r"安慰剂", r"标准治疗", r"对照组"),
            },
            {
                "id": "7",
                "section": "Outcomes",
                "item": "Prespecify primary and secondary outcomes including measurement timing.",
                "required": True,
                "patterns": (r"\bprimary\s+outcome\b", r"\bsecondary\s+outcome(?:s)?\b", r"\bendpoint\b", r"主要结局", r"次要结局", r"主要终点"),
            },
            {
                "id": "8",
                "section": "Sample Size",
                "item": "Explain how sample size was determined including assumptions (alpha, power, dropout).",
                "required": True,
                "patterns": (r"\bsample\s+size\b", r"\bpower\b", r"\balpha\b|\bsignificance\s+level\b", r"\bdropout\b|\battrition\b", r"样本量", r"检验效能", r"脱落率"),
            },
            {
                "id": "9",
                "section": "Randomisation & Concealment",
                "item": "Describe sequence generation, allocation concealment mechanism, and implementation.",
                "required": True,
                "patterns": (r"\ballocation\s+concealment\b", r"\brandom(?:ization)?\s+sequence\b", r"\bpermuted\s+block\b", r"\bsealed\b.*envelope", r"分配隐藏", r"随机序列", r"区组随机"),
            },
            {
                "id": "10",
                "section": "Blinding",
                "item": "Specify who was blinded (participants, care providers, outcome assessors) after assignment.",
                "required": True,
                "patterns": (r"\bdouble-?blind\b|\bsingle-?blind\b|\bopen-?label\b|\boutcome\s+assessors?\b.*blind", r"双盲", r"单盲", r"开放标签", r"盲法"),
            },
            {
                "id": "11",
                "section": "Statistical Methods",
                "item": "Specify intention-to-treat / per-protocol analysis, primary model, and missing data handling.",
                "required": True,
                "patterns": (r"\bintention-?to-?treat\b|\bitt\b", r"\bper-?protocol\b", r"\bmissing\s+data\b", r"意向性治疗", r"符合方案集", r"缺失值"),
            },
            {
                "id": "12",
                "section": "Participant Flow",
                "item": "Report numbers screened, randomized, receiving treatment, lost to follow-up, and analyzed (CONSORT diagram).",
                "required": True,
                "patterns": (r"\bconsort\s+(?:flow\s+)?diagram\b|\bparticipant\s+flow\b", r"\blost\s+to\s+follow-?up\b", r"\bscreened\b", r"失访", r"筛选", r"流程图"),
            },
            {
                "id": "13",
                "section": "Outcomes & Estimation",
                "item": "Report results for primary/secondary outcomes with effect size and 95% confidence interval.",
                "required": True,
                "patterns": (r"\b95%\s*ci\b|\bconfidence\s+interval\b", r"\bhazard\s+ratio\b|\bodds\s+ratio\b|\brisk\s+difference\b", r"置信区间", r"风险比", r"效应量"),
            },
            {
                "id": "14",
                "section": "Harms & Adverse Events",
                "item": "Report all important harms, adverse events (AEs/SAEs), and discontinuations per group.",
                "required": True,
                "patterns": (r"\badverse\s+event(?:s)?\b|\bsae(?:s)?\b|\bharms?\b|\btoxicity\b", r"不良事件", r"严重不良事件", r"毒性", r"安全性"),
            },
        ],
    },
}

_LATEX_ESCAPES = (
    ("\\", r"\textbackslash{}"),
    ("&", r"\&"),
    ("%", r"\%"),
    ("$", r"\$"),
    ("#", r"\#"),
    ("_", r"\_"),
    ("{", r"\{"),
    ("}", r"\}"),
    ("~", r"\textasciitilde{}"),
    ("^", r"\textasciicircum{}"),
    ("<", r"\textless{}"),
    (">", r"\textgreater{}"),
)


def _escape_latex(text: str) -> str:
    """Escape plain text for safe LaTeX booktabs table cells."""
    out = str(text)
    for src, dst in _LATEX_ESCAPES:
        out = out.replace(src, dst)
    return " ".join(out.split())


def _escape_md(text: str) -> str:
    """Escape plain text for safe Markdown table cells."""
    return " ".join(str(text).replace("|", r"\|").split())


def _extract_snippet(text: str, start: int, end: int, radius: int = 50) -> str:
    """Extract a concise single-line evidence snippet around a regex match."""
    lo = max(0, start - radius)
    hi = min(len(text), end + radius)
    snippet = " ".join(text[lo:hi].split())
    if lo > 0:
        snippet = "…" + snippet
    if hi < len(text):
        snippet = snippet + "…"
    return snippet


def _extract_segments(source_path: Path) -> list[dict[str, Any]]:
    """Extract text segments with page/line locations from PDF, DOCX, TeX, MD, or TXT."""
    suffix = source_path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '{suffix}'. Supported: {sorted(SUPPORTED_EXTENSIONS)}"
        )

    segments: list[dict[str, Any]] = []
    if suffix == ".pdf":
        pymupdf = import_pymupdf()
        with pymupdf.open(str(source_path)) as doc:
            for page_idx, page in enumerate(doc, start=1):
                raw_text = page.get_text("text") or ""
                for line_text in raw_text.splitlines():
                    cleaned = line_text.strip()
                    if cleaned:
                        segments.append(
                            {
                                "location": f"p.{page_idx}",
                                "page": page_idx,
                                "line": None,
                                "text": cleaned,
                            }
                        )
    elif suffix == ".docx":
        import docx as _docx

        doc = _docx.Document(str(source_path))
        line_no = 0
        for para in doc.paragraphs:
            cleaned = (para.text or "").strip()
            if cleaned:
                line_no += 1
                segments.append(
                    {
                        "location": f"L{line_no}",
                        "page": None,
                        "line": line_no,
                        "text": cleaned,
                    }
                )
        for table in doc.tables:
            for row in table.rows:
                row_text = " | ".join(
                    (cell.text or "").strip() for cell in row.cells if (cell.text or "").strip()
                ).strip()
                if row_text:
                    line_no += 1
                    segments.append(
                        {
                            "location": f"L{line_no}",
                            "page": None,
                            "line": line_no,
                            "text": row_text,
                        }
                    )
    else:
        raw_text = source_path.read_text(encoding="utf-8-sig", errors="replace")
        for line_no, line_text in enumerate(raw_text.splitlines(), start=1):
            cleaned = line_text.strip()
            if cleaned:
                segments.append(
                    {
                        "location": f"L{line_no}",
                        "page": None,
                        "line": line_no,
                        "text": cleaned,
                    }
                )
    return segments


def _match_item(item: dict[str, Any], segments: list[dict[str, Any]]) -> dict[str, Any]:
    """Find the first evidence snippet matching any EN/ZH regex pattern for an item."""
    compiled = [re.compile(pat, re.IGNORECASE) for pat in item["patterns"]]
    for seg in segments:
        text = seg["text"]
        for rx in compiled:
            m = rx.search(text)
            if m:
                return {
                    "id": item["id"],
                    "code": f"CHK001-{item['id']}",
                    "section": item["section"],
                    "item": item["item"],
                    "required": bool(item["required"]),
                    "reported": True,
                    "status": "Reported",
                    "location": seg["location"],
                    "page": seg["page"],
                    "line": seg["line"],
                    "evidence": _extract_snippet(text, m.start(), m.end()),
                }
    return {
        "id": item["id"],
        "code": f"CHK001-{item['id']}",
        "section": item["section"],
        "item": item["item"],
        "required": bool(item["required"]),
        "reported": False,
        "status": "Missing",
        "location": "",
        "page": None,
        "line": None,
        "evidence": "",
    }


def _export_markdown(report: dict[str, Any], out_path: Path) -> Path:
    """Write a clean Markdown submission checklist table."""
    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f"# {report['guideline_title']} Reporting Checklist Audit",
        "",
        f"- **Source**: `{report['source']}`",
        f"- **Coverage**: {report['coverage_pct']}% ({report['reported_items']}/{report['total_items']} items reported)",
        f"- **Required**: {report['required_reported']}/{report['required_total']} reported ({report['required_coverage_pct']}%)",
        "",
        "| ID | Section | Item | Req | Status | Location | Evidence |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in report["items"]:
        req_flag = "Yes" if row["required"] else "Opt"
        lines.append(
            f"| {_escape_md(row['id'])} | {_escape_md(row['section'])} "
            f"| {_escape_md(row['item'])} | {req_flag} | {row['status']} "
            f"| {_escape_md(row['location'])} | {_escape_md(row['evidence'])} |"
        )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _export_latex(report: dict[str, Any], out_path: Path) -> Path:
    """Write a clean LaTeX booktabs submission checklist table."""
    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    title_esc = _escape_latex(report["guideline_title"])
    lines = [
        r"\begin{table}[htbp]",
        r"\centering",
        rf"\caption{{{title_esc} Reporting Checklist ({report['reported_items']}/{report['total_items']} reported, {report['coverage_pct']}\%)}}",
        r"\small",
        r"\begin{tabular}{llp{5.5cm}lllp{3.5cm}}",
        r"\toprule",
        r"ID & Section & Checklist Item & Req & Status & Loc & Evidence \\",
        r"\midrule",
    ]
    for row in report["items"]:
        req_flag = "Yes" if row["required"] else "Opt"
        lines.append(
            f"{_escape_latex(row['id'])} & {_escape_latex(row['section'])} & "
            f"{_escape_latex(row['item'])} & {req_flag} & {_escape_latex(row['status'])} & "
            f"{_escape_latex(row['location'])} & {_escape_latex(row['evidence'])} \\\\"
        )
    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular}",
            r"\end{table}",
        ]
    )
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def _export_docx(report: dict[str, Any], out_path: Path) -> Path:
    """Write a clean Word .docx submission checklist table."""
    import docx as _docx

    target = Path(out_path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    doc = _docx.Document()
    doc.add_heading(f"{report['guideline_title']} Reporting Checklist Audit", level=1)
    doc.add_paragraph(
        f"Source: {report['source']} | "
        f"Coverage: {report['coverage_pct']}% ({report['reported_items']}/{report['total_items']}) | "
        f"Required: {report['required_reported']}/{report['required_total']} "
        f"({report['required_coverage_pct']}%)"
    )

    headers = ("ID", "Section", "Item", "Req", "Status", "Location", "Evidence")
    table = doc.add_table(rows=1, cols=len(headers))
    for col_idx, label in enumerate(headers):
        cell = table.rows[0].cells[col_idx]
        cell.text = label
        if cell.paragraphs and cell.paragraphs[0].runs:
            cell.paragraphs[0].runs[0].bold = True

    for row in report["items"]:
        cells = table.add_row().cells
        values = (
            row["id"],
            row["section"],
            row["item"],
            "Yes" if row["required"] else "Opt",
            row["status"],
            row["location"],
            row["evidence"],
        )
        for col_idx, val in enumerate(values):
            cells[col_idx].text = str(val)

    doc.save(str(target))
    return target


def _export_sarif(report: dict[str, Any], out_path: Path) -> Path:
    """Export missing checklist items as OASIS SARIF 2.1.0 via `_diagnostics.write_sarif_log`."""
    findings: list[dict[str, Any]] = []
    guideline_key = report["guideline"]
    guideline_title = report["guideline_title"]
    for row in report["items"]:
        if row["reported"]:
            continue
        findings.append(
            {
                "code": row["code"],
                "severity": "error" if row["required"] else "warning",
                "source": f"reporting-checklist:{guideline_key}",
                "file": report["source"],
                "title": f"{guideline_title} item {row['id']} missing ({row['section']})",
                "detail": row["item"],
                "fix": f"Add evidence for {guideline_title} item {row['id']} ({row['section']}): {row['item']}",
                "line": 1,
            }
        )
    return write_sarif_log(
        out_path,
        findings,
        tool_name=f"yf-design-reporting-checklist-{guideline_key}",
    )


def audit_reporting_checklist(
    source: str | Path,
    *,
    guideline: str,
    out_md: str | Path | None = None,
    out_tex: str | Path | None = None,
    out_docx: str | Path | None = None,
    sarif_out: str | Path | None = None,
) -> dict[str, Any]:
    """Audit a manuscript against a biomedical/clinical AI reporting guideline."""
    guideline_key = str(guideline or "").strip().lower()
    if guideline_key not in REPORTING_CHECKLISTS:
        raise ValueError(
            f"Unknown guideline '{guideline}'. Supported: {sorted(REPORTING_CHECKLISTS)}"
        )

    source_path = Path(source)
    if not source_path.is_file():
        raise FileNotFoundError(f"Manuscript file not found: {source_path}")

    spec = REPORTING_CHECKLISTS[guideline_key]
    segments = _extract_segments(source_path)
    results = [_match_item(item, segments) for item in spec["items"]]

    total_items = len(results)
    reported_items = sum(1 for r in results if r["reported"])
    required_total = sum(1 for r in results if r["required"])
    required_reported = sum(1 for r in results if r["required"] and r["reported"])
    coverage_pct = round(100.0 * reported_items / total_items, 1) if total_items else 0.0
    required_coverage_pct = (
        round(100.0 * required_reported / required_total, 1) if required_total else 0.0
    )

    report: dict[str, Any] = {
        "guideline": guideline_key,
        "guideline_title": spec["title"],
        "source": str(source_path),
        "total_items": total_items,
        "reported_items": reported_items,
        "required_total": required_total,
        "required_reported": required_reported,
        "missing_required": required_total - required_reported,
        "coverage_pct": coverage_pct,
        "required_coverage_pct": required_coverage_pct,
        "items": results,
        "exports": {},
    }

    if out_md is not None:
        report["exports"]["md"] = str(_export_markdown(report, Path(out_md)))
    if out_tex is not None:
        report["exports"]["tex"] = str(_export_latex(report, Path(out_tex)))
    if out_docx is not None:
        report["exports"]["docx"] = str(_export_docx(report, Path(out_docx)))
    if sarif_out is not None:
        report["exports"]["sarif"] = str(_export_sarif(report, Path(sarif_out)))

    return report


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Audit a manuscript against TRIPOD+AI, STROBE, ARRIVE 2.0, or CONSORT 2025."
    )
    parser.add_argument("file", help="Input manuscript (.pdf, .docx, .tex, .md, .txt)")
    parser.add_argument(
        "--guideline",
        required=True,
        choices=sorted(REPORTING_CHECKLISTS),
        help="Reporting guideline checklist identifier",
    )
    parser.add_argument("--md", dest="out_md", help="Output Markdown checklist path")
    parser.add_argument("--tex", dest="out_tex", help="Output LaTeX booktabs table path")
    parser.add_argument("--docx", dest="out_docx", help="Output Word .docx checklist path")
    parser.add_argument("--sarif", dest="sarif_out", help="Output SARIF 2.1.0 JSON path")
    return parser


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()
    args = _build_parser().parse_args(argv)
    report = audit_reporting_checklist(
        args.file,
        guideline=args.guideline,
        out_md=args.out_md,
        out_tex=args.out_tex,
        out_docx=args.out_docx,
        sarif_out=args.sarif_out,
    )
    summary = {
        "guideline": report["guideline"],
        "guideline_title": report["guideline_title"],
        "source": report["source"],
        "coverage_pct": report["coverage_pct"],
        "reported_items": report["reported_items"],
        "total_items": report["total_items"],
        "required_reported": report["required_reported"],
        "required_total": report["required_total"],
        "exports": report["exports"],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
