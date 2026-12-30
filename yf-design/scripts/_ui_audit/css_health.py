"""CSS 设计系统健康度与令牌熵审计器（从 ui_audit.py 拆分，纯标准库）。"""
from __future__ import annotations

from collections import Counter
import colorsys
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from palette import delta_e_lab, detect_tailwind_hexes, oklch_to_hex

_CSS_HEALTH_EXTS = {".css", ".scss", ".html", ".htm", ".vue", ".svelte"}
_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>([\s\S]*?)</style>", re.IGNORECASE)
_CSS_COMMENT_RE = re.compile(r"/\*[\s\S]*?\*/")
_SCSS_LINE_COMMENT_RE = re.compile(r"(?<!:)//[^\n]*")
_COLOR_HEX_RE = re.compile(r"(?<![-\w])#([0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b")
_COLOR_RGB_RE = re.compile(
    r"rgba?\(\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)\s*[,\s]\s*([0-9.]+%?)(?:\s*[,/]\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_COLOR_HSL_RE = re.compile(
    r"hsla?\(\s*([0-9.]+)(?:deg)?\s*[,\s]\s*([0-9.]+)%\s*[,\s]\s*([0-9.]+)%(?:\s*[,/]\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_COLOR_OKLCH_RE = re.compile(
    r"oklch\(\s*([0-9.]+%?)\s+([0-9.]+)\s+([0-9.]+)(deg|rad|turn)?(?:\s*/\s*[0-9.%]+)?\s*\)",
    re.IGNORECASE,
)
_VAR_REF_RE = re.compile(r"var\(\s*(--[a-zA-Z0-9_-]+)\s*(,[^)]*)?\)")
_PX_LITERAL_RE = re.compile(r"(?<![-\w.])(-?\d+(?:\.\d+)?)px\b", re.IGNORECASE)
_IMPORTANT_RE = re.compile(r"!\s*important\b", re.IGNORECASE)
_Z_INDEX_INT_RE = re.compile(r"^\s*([+-]?\d+)\s*$")
_PSEUDO_ELEMS_SINGLE = frozenset({"before", "after", "first-line", "first-letter"})


def _collect_css_health_sources(targets: list[Path | str]) -> tuple[list[Path], list[tuple[Path, str]]]:
    """收集 .css/.scss 以及 .html/.htm/.vue/.svelte 中的 <style> 样式源码并剥离注释。"""
    files: list[Path] = []
    seen: set[Path] = set()
    for raw in targets:
        p = Path(raw)
        candidates: list[Path] = []
        if p.is_file() and p.suffix.lower() in _CSS_HEALTH_EXTS:
            candidates.append(p)
        elif p.is_dir():
            for child in sorted(p.rglob("*")):
                if child.is_file() and child.suffix.lower() in _CSS_HEALTH_EXTS:
                    if any(
                        part in {"node_modules", ".git", "dist", ".yf-design-runtime", "__pycache__"}
                        for part in child.parts
                    ):
                        continue
                    candidates.append(child)
        for c in candidates:
            rc = c.resolve()
            if rc not in seen:
                seen.add(rc)
                files.append(c)

    chunks: list[tuple[Path, str]] = []
    for f in files:
        raw_text = f.read_text(encoding="utf-8", errors="replace")
        ext = f.suffix.lower()
        if ext in {".html", ".htm", ".vue", ".svelte"}:
            blocks = _STYLE_BLOCK_RE.findall(raw_text)
            css = "\n".join(blocks)
        else:
            css = raw_text
        css = _CSS_COMMENT_RE.sub(" ", css)
        if ext == ".scss":
            css = _SCSS_LINE_COMMENT_RE.sub("", css)
        if css.strip():
            chunks.append((f, css))
    return files, chunks


def _extract_css_rules(css_text: str) -> list[tuple[str, str]]:
    """递归解析 CSS 规则块，解包 @media/@supports/@layer/@container，跳过 @keyframes 帧块。"""
    rules: list[tuple[str, str]] = []
    n = len(css_text)

    def _walk(start: int, end: int, skip_keyframes: bool = False) -> None:
        idx = start
        while idx < end:
            # 找到下一个 '{' 或 ';'
            brace_pos = css_text.find("{", idx, end)
            semi_pos = css_text.find(";", idx, end)
            if brace_pos == -1:
                break
            if semi_pos != -1 and semi_pos < brace_pos:
                idx = semi_pos + 1
                continue
            header = css_text[idx:brace_pos].strip()
            # 配对 '}'
            depth = 1
            j = brace_pos + 1
            while j < end and depth > 0:
                ch = css_text[j]
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                j += 1
            body_start = brace_pos + 1
            body_end = j - 1 if depth == 0 else end
            body = css_text[body_start:body_end]
            idx = j

            if not header:
                continue
            lower_h = header.lower()
            if lower_h.startswith("@"):
                if re.match(r"@(?:-webkit-)?keyframes\b", lower_h):
                    continue
                if re.match(r"@(?:media|supports|layer|container|document|scope)\b", lower_h):
                    _walk(body_start, body_end, skip_keyframes=skip_keyframes)
                elif lower_h.startswith("@font-face") or lower_h.startswith("@page"):
                    rules.append((header, body))
                continue

            if "{" in body:
                # SCSS 嵌套或混合块：提取当前层声明并递归子块
                direct_decls: list[str] = []
                sub_depth = 0
                seg_start = 0
                for k, ch in enumerate(body):
                    if ch == "{":
                        if sub_depth == 0:
                            direct_decls.append(body[seg_start:k])
                        sub_depth += 1
                    elif ch == "}":
                        sub_depth = max(0, sub_depth - 1)
                        if sub_depth == 0:
                            seg_start = k + 1
                if sub_depth == 0 and seg_start < len(body):
                    direct_decls.append(body[seg_start:])
                direct_text = " ".join(direct_decls).strip()
                if ":" in direct_text:
                    rules.append((header, direct_text))
                _walk(body_start, body_end, skip_keyframes=skip_keyframes)
            else:
                rules.append((header, body))

    _walk(0, n)
    return rules


def _split_selectors(selector_list: str) -> list[str]:
    """按顶层逗号拆分选择器列表（忽略括号与属性方括号内的逗号）。"""
    parts: list[str] = []
    buf: list[str] = []
    p_depth = 0
    b_depth = 0
    for ch in selector_list:
        if ch == "(":
            p_depth += 1
        elif ch == ")":
            p_depth = max(0, p_depth - 1)
        elif ch == "[":
            b_depth += 1
        elif ch == "]":
            b_depth = max(0, b_depth - 1)
        elif ch == "," and p_depth == 0 and b_depth == 0:
            s = "".join(buf).strip()
            if s:
                parts.append(s)
            buf = []
            continue
        buf.append(ch)
    tail = "".join(buf).strip()
    if tail:
        parts.append(tail)
    return parts


def _compute_selector_specificity(selector: str) -> tuple[int, int, int]:
    """计算单个 CSS 选择器的精确特异性 (ids, classes_attrs_pseudos, elements)。"""
    s = selector.strip()
    if not s or s.startswith("@"):
        return (0, 0, 0)

    ids = 0
    classes = 0
    elements = 0

    # 1. 处理 :where(...)（恒为 0）与 :is(...)/:not(...)/:has(...)（取参数列表最高特异性）
    func_re = re.compile(r":(where|is|not|has)\(([^()]*)\)", re.IGNORECASE)
    while True:
        m = func_re.search(s)
        if not m:
            break
        fn = m.group(1).lower()
        inner = m.group(2)
        if fn != "where":
            best = (0, 0, 0)
            for sub in _split_selectors(inner):
                sp = _compute_selector_specificity(sub)
                if sp > best:
                    best = sp
            ids += best[0]
            classes += best[1]
            elements += best[2]
        s = s[: m.start()] + " " + s[m.end() :]

    # 2. 属性选择器 [...] -> classes
    attr_matches = re.findall(r"\[[^\]]*\]", s)
    classes += len(attr_matches)
    s = re.sub(r"\[[^\]]*\]", " ", s)

    # 3. 双冒号伪元素 ::before / ::part(...) -> elements
    pe_matches = re.findall(r"::[a-zA-Z_-][a-zA-Z0-9_-]*(?:\([^)]*\))?", s)
    elements += len(pe_matches)
    s = re.sub(r"::[a-zA-Z_-][a-zA-Z0-9_-]*(?:\([^)]*\))?", " ", s)

    # 4. 单冒号伪类/旧伪元素 :hover / :nth-child(...) / :before
    def _count_pseudo(pm: re.Match[str]) -> str:
        nonlocal classes, elements
        pname = pm.group(1).lower()
        if pname in _PSEUDO_ELEMS_SINGLE:
            elements += 1
        else:
            classes += 1
        return " "

    s = re.sub(r":([a-zA-Z_-][a-zA-Z0-9_-]*)(?:\([^)]*\))?", _count_pseudo, s)

    # 5. ID 选择器 #id
    id_matches = re.findall(r"#[a-zA-Z_-][a-zA-Z0-9_-]*", s)
    ids += len(id_matches)
    s = re.sub(r"#[a-zA-Z_-][a-zA-Z0-9_-]*", " ", s)

    # 6. 类选择器 .cls
    cls_matches = re.findall(r"\.[a-zA-Z_-][a-zA-Z0-9_-]*", s)
    classes += len(cls_matches)
    s = re.sub(r"\.[a-zA-Z_-][a-zA-Z0-9_-]*", " ", s)

    # 7. 元素标签选择器（忽略通配符 * 与组合符 > + ~）
    s = re.sub(r"[>+~*]", " ", s)
    elem_matches = re.findall(r"\b[a-zA-Z][a-zA-Z0-9_-]*\b", s)
    elements += len(elem_matches)

    return (ids, classes, elements)


def _extract_colors_from_value(val: str) -> list[str]:
    """从 CSS 属性值提取所有 #hex / rgb() / rgba() / hsl() / hsla() / oklch() 并归一化为 #RRGGBB。"""
    found: list[str] = []

    for m in _COLOR_HEX_RE.finditer(val):
        raw = m.group(1).upper()
        if len(raw) == 3:
            found.append("#" + "".join(c * 2 for c in raw))
        elif len(raw) == 4:
            found.append("#" + "".join(c * 2 for c in raw[:3]))
        elif len(raw) in (6, 8):
            found.append("#" + raw[:6])

    for m in _COLOR_RGB_RE.finditer(val):
        rgb: list[int] = []
        for ch in m.groups():
            if ch.endswith("%"):
                rgb.append(max(0, min(255, round(float(ch[:-1]) * 2.55))))
            else:
                rgb.append(max(0, min(255, round(float(ch)))))
        found.append(f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}")

    for m in _COLOR_HSL_RE.finditer(val):
        h = (float(m.group(1)) % 360.0) / 360.0
        s = max(0.0, min(1.0, float(m.group(2)) / 100.0))
        l_val = max(0.0, min(1.0, float(m.group(3)) / 100.0))
        r, g, b = colorsys.hls_to_rgb(h, l_val, s)
        found.append(f"#{round(r * 255):02X}{round(g * 255):02X}{round(b * 255):02X}")

    for m in _COLOR_OKLCH_RE.finditer(val):
        l_raw = m.group(1)
        L = float(l_raw[:-1]) / 100.0 if l_raw.endswith("%") else float(l_raw)
        C = float(m.group(2))
        h_val = float(m.group(3))
        unit = (m.group(4) or "deg").lower()
        if unit == "rad":
            h_val = math.degrees(h_val)
        elif unit == "turn":
            h_val = h_val * 360.0
        found.append(oklch_to_hex(L, C, h_val % 360.0))

    return found


def _cluster_near_duplicate_colors(unique_hexes: list[str], threshold_de: float) -> list[dict[str, Any]]:
    """使用 CIE Lab ΔE 对唯一十六进制色进行单链聚类，检出 ΔE < threshold_de 的近似重复色簇。"""
    n = len(unique_hexes)
    if n < 2:
        return []
    parent = list(range(n))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    pair_de: dict[tuple[int, int], float] = {}
    for i in range(n):
        for j in range(i + 1, n):
            de = delta_e_lab(unique_hexes[i], unique_hexes[j])
            if de < threshold_de:
                _union(i, j)
                pair_de[(i, j)] = de

    groups: dict[int, list[int]] = {}
    for i in range(n):
        groups.setdefault(_find(i), []).append(i)

    clusters: list[dict[str, Any]] = []
    for idxs in groups.values():
        if len(idxs) < 2:
            continue
        des: list[float] = []
        for a_pos in range(len(idxs)):
            for b_pos in range(a_pos + 1, len(idxs)):
                i, j = idxs[a_pos], idxs[b_pos]
                key = (min(i, j), max(i, j))
                des.append(pair_de.get(key, delta_e_lab(unique_hexes[i], unique_hexes[j])))
        clusters.append({
            "colors": sorted(unique_hexes[i] for i in idxs),
            "count": len(idxs),
            "min_delta_e": round(min(des), 2),
            "max_delta_e": round(max(des), 2),
        })
    clusters.sort(key=lambda item: (-item["count"], item["min_delta_e"], item["colors"][0]))
    return clusters


def _infer_dtcg_type(val: str) -> str:
    v = val.strip()
    if _extract_colors_from_value(v):
        return "color"
    if re.fullmatch(r"-?\d+(?:\.\d+)?(?:px|rem|em|vw|vh|%|pt|ch)", v, re.IGNORECASE):
        return "dimension"
    if "," in v and any(k in v.lower() for k in ("sans", "serif", "mono", "yahei", "inter", "arial", "georgia")):
        return "fontFamily"
    return "other"


def audit_css_health(
    targets: list[Path | str],
    *,
    extract_tokens_out: Path | str | None = None,
    near_color_de: float = 5.0,
) -> dict[str, Any]:
    """CSS 设计系统健康度与令牌熵审计器（融合 Project Wallace & css-design-tokens，纯标准库）。"""
    target_list = [targets] if isinstance(targets, (str, Path)) else list(targets)
    files, chunks = _collect_css_health_sources(target_list)

    color_counter: Counter[str] = Counter()
    font_size_counter: Counter[str] = Counter()
    font_family_counter: Counter[str] = Counter()
    spacing_counter: Counter[str] = Counter()
    radius_counter: Counter[str] = Counter()
    shadow_counter: Counter[str] = Counter()

    defined_vars: dict[str, str] = {}
    referenced_vars: set[str] = set()
    undefined_var_candidates: set[str] = set()

    selector_specs: list[dict[str, Any]] = []
    important_count = 0
    total_declarations = 0
    z_indices: list[int] = []
    hardcoded_px_count = 0
    var_usage_count = 0

    spacing_props = {
        "margin", "margin-top", "margin-right", "margin-bottom", "margin-left",
        "margin-inline", "margin-block", "padding", "padding-top", "padding-right",
        "padding-bottom", "padding-left", "padding-inline", "padding-block",
        "gap", "row-gap", "column-gap",
    }
    radius_props = {
        "border-radius", "border-top-left-radius", "border-top-right-radius",
        "border-bottom-left-radius", "border-bottom-right-radius",
    }
    shadow_props = {"box-shadow", "text-shadow"}
    skip_keywords = {"inherit", "initial", "unset", "revert", "none", "auto", "normal", "0", "0px"}

    for _, css_text in chunks:
        for header, body in _extract_css_rules(css_text):
            if not header.startswith("@"):
                for sel in _split_selectors(header):
                    sp = _compute_selector_specificity(sel)
                    selector_specs.append({"selector": sel, "specificity": [sp[0], sp[1], sp[2]]})

            for raw_decl in body.split(";"):
                decl = raw_decl.strip()
                if not decl or ":" not in decl:
                    continue
                prop_raw, val_raw = decl.split(":", 1)
                prop = prop_raw.strip()
                val = val_raw.strip()
                if not prop or not val:
                    continue
                total_declarations += 1

                if _IMPORTANT_RE.search(val):
                    important_count += 1
                clean_val = _IMPORTANT_RE.sub("", val).strip()

                # 变量引用分析
                var_matches = list(_VAR_REF_RE.finditer(clean_val))
                for vm in var_matches:
                    vname = vm.group(1)
                    has_fallback = vm.group(2) is not None and bool(vm.group(2).strip(", "))
                    referenced_vars.add(vname)
                    if not has_fallback:
                        undefined_var_candidates.add(vname)

                # 自定义属性定义
                if prop.startswith("--"):
                    defined_vars[prop] = clean_val
                    for c in _extract_colors_from_value(clean_val):
                        color_counter[c] += 1
                    continue

                prop_l = prop.lower()
                # 非自定义属性中的 var(--...) 与硬编码非零 px 计数
                var_usage_count += len(var_matches)
                for pm in _PX_LITERAL_RE.finditer(clean_val):
                    if abs(float(pm.group(1))) > 0.0:
                        hardcoded_px_count += 1

                # 色彩提取
                for c in _extract_colors_from_value(clean_val):
                    color_counter[c] += 1

                # 排印与空间令牌统计
                if prop_l == "font-size" and clean_val.lower() not in skip_keywords:
                    font_size_counter[clean_val] += 1
                elif prop_l == "font-family" and clean_val.lower() not in skip_keywords:
                    norm_ff = re.sub(r"\s+", " ", clean_val)
                    font_family_counter[norm_ff] += 1
                elif prop_l in spacing_props:
                    for tok in clean_val.split():
                        if tok.lower() not in skip_keywords:
                            spacing_counter[tok] += 1
                elif prop_l in radius_props:
                    for tok in clean_val.split():
                        if tok != "/" and tok.lower() not in skip_keywords:
                            radius_counter[tok] += 1
                elif prop_l in shadow_props and clean_val.lower() not in skip_keywords:
                    norm_sh = re.sub(r"\s+", " ", clean_val)
                    shadow_counter[norm_sh] += 1
                elif prop_l == "z-index":
                    zm = _Z_INDEX_INT_RE.match(clean_val)
                    if zm:
                        z_indices.append(int(zm.group(1)))

    total_color_decls = sum(color_counter.values())
    unique_colors = sorted(color_counter.keys())
    tailwind_leaks = [f"#{h}" for h in detect_tailwind_hexes(unique_colors)]
    near_duplicate_clusters = _cluster_near_duplicate_colors(unique_colors, float(near_color_de))

    unique_font_sizes = sorted(font_size_counter.keys())
    unique_font_families = sorted(font_family_counter.keys())
    unique_spacings = sorted(spacing_counter.keys())
    unique_radii = sorted(radius_counter.keys())
    unique_shadows = sorted(shadow_counter.keys())

    denom_px = hardcoded_px_count + var_usage_count
    hardcoded_px_ratio = round(hardcoded_px_count / denom_px, 4) if denom_px > 0 else 0.0

    # 特异性汇总
    if selector_specs:
        sorted_specs = sorted(
            selector_specs,
            key=lambda x: (x["specificity"][0], x["specificity"][1], x["specificity"][2], x["selector"]),
            reverse=True,
        )
        max_specificity = list(sorted_specs[0]["specificity"])
        avg_specificity = [
            round(sum(x["specificity"][k] for x in selector_specs) / len(selector_specs), 2)
            for k in range(3)
        ]
        # 去重后取 Top-5 最重选择器
        seen_sels: set[str] = set()
        top_selectors: list[dict[str, Any]] = []
        for item in sorted_specs:
            if item["selector"] not in seen_sels:
                seen_sels.add(item["selector"])
                top_selectors.append(item)
            if len(top_selectors) >= 5:
                break
    else:
        max_specificity = [0, 0, 0]
        avg_specificity = [0.0, 0.0, 0.0]
        top_selectors = []

    important_ratio = round(important_count / max(1, total_declarations), 4) if total_declarations > 0 else 0.0
    magic_z_indices = sorted({z for z in z_indices if abs(z) >= 999})
    unique_z_indices = sorted(set(z_indices))

    defined_var_list = sorted(defined_vars.keys())
    referenced_var_list = sorted(referenced_vars)
    unused_vars = sorted(set(defined_vars.keys()) - referenced_vars)
    undefined_vars = sorted(undefined_var_candidates - set(defined_vars.keys()))

    # 健康分计算与问题诊断
    score = 100.0
    issues: list[dict[str, str]] = []

    if near_duplicate_clusters:
        penalty = min(24.0, 7.0 * len(near_duplicate_clusters))
        score -= penalty
        issues.append({
            "severity": "error" if len(near_duplicate_clusters) >= 3 else "warn",
            "code": "css-near-duplicate-colors",
            "message": f"检出 {len(near_duplicate_clusters)} 组 CIE Lab ΔE < {near_color_de:g} 的近似重复色簇，存在色板熵增失控风险。",
            "suggestion": "收敛近似色为统一语义令牌（var(--accent) / var(--surface)），消除相近硬编码色值。",
        })

    if tailwind_leaks:
        penalty = min(18.0, 5.0 * len(tailwind_leaks))
        score -= penalty
        issues.append({
            "severity": "error" if len(tailwind_leaks) >= 3 else "warn",
            "code": "css-tailwind-leaks",
            "message": f"检出 {len(tailwind_leaks)} 个 Tailwind 默认原值色泄漏：{', '.join(tailwind_leaks[:6])}。",
            "suggestion": "使用 palette.py 的 OKLCH 动态种子引擎与 nudge_away_from_tailwind 替换默认色。",
        })

    if important_count > 0:
        penalty = min(16.0, 4.0 * important_count)
        score -= penalty
        issues.append({
            "severity": "error" if important_count >= 3 or important_ratio > 0.1 else "warn",
            "code": "css-important-abuse",
            "message": f"检出 {important_count} 处 !important（占比 {important_ratio * 100:.1f}%），破坏样式层叠可维护性。",
            "suggestion": "移除 !important，改用 @layer 分层与扁平单类选择器管理优先级。",
        })

    if magic_z_indices or len(unique_z_indices) > 6:
        penalty = (8.0 if magic_z_indices else 0.0) + (6.0 if len(unique_z_indices) > 6 else 0.0)
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-z-index-chaos",
            "message": (
                f"z-index 层级失控：共 {len(unique_z_indices)} 个不同层值"
                + (f"，含魔术数 {', '.join(str(z) for z in magic_z_indices)}" if magic_z_indices else "")
                + "。"
            ),
            "suggestion": "收敛为 4–6 档语义层级令牌（如 --z-base / --z-dropdown / --z-modal / --z-toast）。",
        })

    if max_specificity[0] >= 2 or (max_specificity[0] >= 1 and sum(max_specificity) >= 4) or max_specificity[1] >= 5:
        penalty = 12.0 if max_specificity[0] >= 2 else 8.0
        score -= penalty
        heaviest = top_selectors[0] if top_selectors else {"selector": "", "specificity": max_specificity}
        issues.append({
            "severity": "warn",
            "code": "css-high-specificity",
            "message": f"选择器特异性过高：最高 {','.join(str(x) for x in heaviest['specificity'])}（{heaviest['selector']}）。",
            "suggestion": "避免多层 ID 与深层后代选择器，采用 BEM/单类扁平选择器或 :where() 降权。",
        })

    if undefined_vars:
        penalty = min(18.0, 6.0 * len(undefined_vars))
        score -= penalty
        issues.append({
            "severity": "error",
            "code": "css-undefined-vars",
            "message": f"检出 {len(undefined_vars)} 个未定义且无 fallback 的 CSS 变量：{', '.join(undefined_vars[:6])}。",
            "suggestion": "在 :root 中补齐对应变量定义，或为 var(--name, fallback) 补充安全回退值。",
        })

    if unused_vars:
        penalty = min(10.0, 3.0 * len(unused_vars))
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-unused-vars",
            "message": f"检出 {len(unused_vars)} 个已定义但从未被引用的冗余 CSS 变量：{', '.join(unused_vars[:6])}。",
            "suggestion": "清理死令牌或确认组件已正确消费该设计变量。",
        })

    if hardcoded_px_ratio > 0.6 and hardcoded_px_count >= 5:
        penalty = min(12.0, round((hardcoded_px_ratio - 0.5) * 20.0, 1))
        score -= penalty
        issues.append({
            "severity": "warn",
            "code": "css-hardcoded-px",
            "message": f"硬编码像素比例偏高（{hardcoded_px_ratio * 100:.1f}%，共 {hardcoded_px_count} 处非零 px）。",
            "suggestion": "将高频字号、间距与圆角抽离为 :root CSS 自定义属性令牌。",
        })

    health_score = round(max(0.0, min(100.0, score)), 1)
    if health_score >= 90.0:
        grade = "A"
    elif health_score >= 80.0:
        grade = "B"
    elif health_score >= 70.0:
        grade = "C"
    elif health_score >= 60.0:
        grade = "D"
    else:
        grade = "F"

    # 反向抽取 W3C DTCG 令牌
    dtcg_colors: dict[str, Any] = {"$type": "color"}
    for idx, (c_hex, cnt) in enumerate(color_counter.most_common(12), start=1):
        dtcg_colors[f"color-{idx}"] = {
            "$type": "color",
            "$value": c_hex,
            "$description": f"Extracted color (count={cnt})",
        }

    dtcg_font_sizes: dict[str, Any] = {"$type": "dimension"}
    for idx, (fs, cnt) in enumerate(font_size_counter.most_common(10), start=1):
        dtcg_font_sizes[f"size-{idx}"] = {
            "$type": "dimension",
            "$value": fs,
            "$description": f"Extracted font-size (count={cnt})",
        }

    dtcg_font_families: dict[str, Any] = {"$type": "fontFamily"}
    for idx, (ff, cnt) in enumerate(font_family_counter.most_common(6), start=1):
        dtcg_font_families[f"family-{idx}"] = {
            "$type": "fontFamily",
            "$value": ff,
            "$description": f"Extracted font-family (count={cnt})",
        }

    dtcg_spacings: dict[str, Any] = {"$type": "dimension"}
    for idx, (sp, cnt) in enumerate(spacing_counter.most_common(12), start=1):
        dtcg_spacings[f"space-{idx}"] = {
            "$type": "dimension",
            "$value": sp,
            "$description": f"Extracted spacing (count={cnt})",
        }

    dtcg_radii: dict[str, Any] = {"$type": "dimension"}
    for idx, (rd, cnt) in enumerate(radius_counter.most_common(8), start=1):
        dtcg_radii[f"radius-{idx}"] = {
            "$type": "dimension",
            "$value": rd,
            "$description": f"Extracted border-radius (count={cnt})",
        }

    dtcg_custom_vars: dict[str, Any] = {}
    for vname in defined_var_list:
        vval = defined_vars[vname]
        vtype = _infer_dtcg_type(vval)
        dtcg_custom_vars[vname.lstrip("-")] = {
            "$type": vtype,
            "$value": vval,
        }

    dtcg_tokens: dict[str, Any] = {
        "$schema": "https://design-tokens.github.io/community-group/format/",
        "color": dtcg_colors,
        "typography": {
            "fontSize": dtcg_font_sizes,
            "fontFamily": dtcg_font_families,
        },
        "spacing": dtcg_spacings,
        "borderRadius": dtcg_radii,
        "customProperties": dtcg_custom_vars,
    }

    extracted_tokens_path: str | None = None
    if extract_tokens_out is not None:
        out_p = Path(extract_tokens_out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(dtcg_tokens, ensure_ascii=False, indent=2), encoding="utf-8")
        extracted_tokens_path = str(out_p)

    return {
        "files_scanned": len(files),
        "health_score": health_score,
        "grade": grade,
        "issues": issues,
        "total_color_decls": total_color_decls,
        "unique_colors": unique_colors,
        "tailwind_leaks": tailwind_leaks,
        "near_duplicate_clusters": near_duplicate_clusters,
        "unique_font_sizes": unique_font_sizes,
        "unique_font_families": unique_font_families,
        "unique_spacings": unique_spacings,
        "unique_radii": unique_radii,
        "unique_shadows": unique_shadows,
        "hardcoded_px_ratio": hardcoded_px_ratio,
        "max_specificity": max_specificity,
        "avg_specificity": avg_specificity,
        "top_selectors": top_selectors,
        "important_count": important_count,
        "important_ratio": important_ratio,
        "total_declarations": total_declarations,
        "z_indices": z_indices,
        "magic_z_indices": magic_z_indices,
        "defined_vars": defined_var_list,
        "referenced_vars": referenced_var_list,
        "unused_vars": unused_vars,
        "undefined_vars": undefined_vars,
        "dtcg_tokens": dtcg_tokens,
        "extracted_tokens_path": extracted_tokens_path,
    }
