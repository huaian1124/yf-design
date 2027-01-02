"""W3C DTCG 令牌左移无障碍门禁、OKLCH 色相保持自动修复、SARIF 2.1.0 报告与离线对比看板（零外部依赖）。"""
from __future__ import annotations

import copy
import html
from pathlib import Path
from typing import Any

from _common import read_json, write_json
import palette

from ._core import _THEME_TOGGLE_JS, _resolve_dual_theme, _shared_base_css
from .dtcg_compiler import _DTCG_ALIAS_RE, _flatten_dtcg_tree, _normalize_hex_str

SARIF_SCHEMA_URL = "https://json.schemastore.org/sarif-2.1.0.json"

_BODY_FG_ROLES: frozenset[str] = frozenset({
    "fg",
    "text",
    "ink",
    "foreground",
    "fg_secondary",
    "fg-secondary",
    "fg_sec",
    "fg-sec",
    "muted",
    "fg_muted",
    "fg-muted",
})

_ACCENT_STATUS_FG_ROLES: frozenset[str] = frozenset({
    "accent",
    "primary",
    "success",
    "warning",
    "danger",
})

_BG_ROLES: frozenset[str] = frozenset({
    "bg",
    "background",
    "surface",
    "card",
    "canvas",
})

_ON_BTN_PAIRS: tuple[tuple[str, str], ...] = (
    ("on_accent", "accent"),
    ("on-accent", "accent"),
    ("on_primary", "primary"),
    ("on-primary", "primary"),
)

_CVD_STATUS_ROLES: tuple[str, ...] = ("success", "warning", "danger", "accent")

_SARIF_RULES: tuple[dict[str, Any], ...] = (
    {
        "id": "DTCG001",
        "name": "WcagContrastFailure",
        "shortDescription": {"text": "DTCG 颜色令牌配对未满足 WCAG 2.1 对比度门槛"},
        "defaultConfiguration": {"level": "error"},
    },
    {
        "id": "DTCG002",
        "name": "ApcaContrastFailure",
        "shortDescription": {"text": "DTCG 颜色令牌配对未满足 WCAG 3.0 APCA |Lc| 感知对比度门槛"},
        "defaultConfiguration": {"level": "error"},
    },
    {
        "id": "DTCG003",
        "name": "TailwindDefaultColorBanned",
        "shortDescription": {"text": "DTCG 令牌解析值命中 Tailwind 默认禁用原色"},
        "defaultConfiguration": {"level": "warning"},
    },
    {
        "id": "DTCG004",
        "name": "CvdDistinguishabilityIssue",
        "shortDescription": {"text": "同模式状态色在色觉缺陷（CVD）仿真下 ΔE 区分度不足"},
        "defaultConfiguration": {"level": "warning"},
    },
    {
        "id": "DTCG005",
        "name": "IncompleteNoPairsDiscovered",
        "shortDescription": {"text": "未在 DTCG 文件中发现任何可检测的前景/背景色彩配对（反假通过门禁）"},
        "defaultConfiguration": {"level": "error"},
    },
)


def _resolve_color_tokens(
    flat: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]], list[dict[str, Any]]]:
    """解析扁平化 DTCG 树中的全部令牌别名引用，返回颜色元信息、缺失引用与环路列表。"""
    unresolved_refs: list[dict[str, str]] = []
    cycle_refs: list[dict[str, Any]] = []
    memo: dict[str, tuple[Any, str, bool]] = {}

    def _resolve(path: str, stack: list[str]) -> tuple[Any, str, bool]:
        if path in memo:
            return memo[path]
        entry = flat[path]
        raw_val = entry["raw_value"]
        if not isinstance(raw_val, str) or "{" not in raw_val:
            res = (raw_val, path, True)
            memo[path] = res
            return res

        stripped = raw_val.strip()
        exact_m = _DTCG_ALIAS_RE.fullmatch(stripped)
        if exact_m:
            target = exact_m.group(1)
            if target not in flat:
                unresolved_refs.append({"token": path, "ref": target})
                return raw_val, path, False
            if target in stack:
                cycle_refs.append({"token": path, "cycle": stack[stack.index(target):] + [target]})
                return raw_val, path, False
            val, leaf_path, ok_flag = _resolve(target, stack + [target])
            if ok_flag:
                memo[path] = (val, leaf_path, True)
            return val, leaf_path, ok_flag

        return raw_val, path, False

    color_info: dict[str, dict[str, Any]] = {}
    for tpath, entry in flat.items():
        val, leaf_path, ok_flag = _resolve(tpath, [tpath])
        hx = _normalize_hex_str(val) if ok_flag else None
        if hx and len(hx) == 7:
            color_info[tpath] = {
                "path": tpath,
                "raw_value": entry["raw_value"],
                "resolved_value": val,
                "hex": hx,
                "target_path": leaf_path,
                "is_alias": isinstance(entry["raw_value"], str) and bool(_DTCG_ALIAS_RE.search(entry["raw_value"])),
                "type": entry.get("type", ""),
                "description": entry.get("description", ""),
            }
    return color_info, unresolved_refs, cycle_refs


def _token_mode_and_role(tpath: str) -> tuple[str, str]:
    """根据令牌路径识别所属模式（light / dark / default）与叶子角色名。"""
    parts = tpath.split(".")
    lower_parts = [p.lower() for p in parts]
    leaf = lower_parts[-1]
    if "dark" in lower_parts:
        return "dark", leaf
    if "light" in lower_parts:
        return "light", leaf
    return "default", leaf


def _discover_pairs(
    color_info: dict[str, dict[str, Any]],
    custom_pairs_path: Path | str | None = None,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, str]]]:
    """自动发现多模式与扁平结构下的前景/背景/按钮反色配对，并合并 pairs_json 自定义配对。"""
    mode_roles: dict[str, dict[str, str]] = {"light": {}, "dark": {}, "default": {}}
    for tpath in color_info:
        mode, leaf = _token_mode_and_role(tpath)
        mode_roles.setdefault(mode, {})
        if leaf not in mode_roles[mode] or "semantic" in tpath.lower():
            mode_roles[mode][leaf] = tpath

    pairs: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()

    def _add_pair(fg_ref: str, bg_ref: str, *, mode: str, label: str, large: bool, source: str) -> None:
        key = (fg_ref, bg_ref)
        if key in seen:
            return
        seen.add(key)
        pairs.append({
            "fg": fg_ref,
            "bg": bg_ref,
            "mode": mode,
            "label": label,
            "large": bool(large),
            "source": source,
        })

    for mode in ("light", "dark", "default"):
        roles = mode_roles.get(mode) or {}
        if not roles:
            continue
        bgs = [roles[r] for r in roles if r in _BG_ROLES]
        body_fgs = [(r, roles[r]) for r in roles if r in _BODY_FG_ROLES]
        accent_fgs = [(r, roles[r]) for r in roles if r in _ACCENT_STATUS_FG_ROLES]

        for role_name, fg_path in body_fgs:
            for bg_path in bgs:
                bg_role = _token_mode_and_role(bg_path)[1]
                _add_pair(
                    fg_path,
                    bg_path,
                    mode=mode,
                    label=f"{mode}: {role_name} / {bg_role}",
                    large=False,
                    source="auto",
                )
        for role_name, fg_path in accent_fgs:
            for bg_path in bgs:
                bg_role = _token_mode_and_role(bg_path)[1]
                _add_pair(
                    fg_path,
                    bg_path,
                    mode=mode,
                    label=f"{mode}: {role_name} / {bg_role}",
                    large=True,
                    source="auto",
                )
        for on_role, base_role in _ON_BTN_PAIRS:
            if on_role in roles and base_role in roles:
                _add_pair(
                    roles[on_role],
                    roles[base_role],
                    mode=mode,
                    label=f"{mode}: {on_role} / {base_role}",
                    large=False,
                    source="auto-button",
                )

    if custom_pairs_path is not None:
        cp = Path(custom_pairs_path)
        if not cp.is_file():
            raise FileNotFoundError(f"找不到自定义配对文件：{cp}")
        raw_pairs = read_json(cp)
        if not isinstance(raw_pairs, list):
            raise ValueError("pairs_json 顶层必须是 JSON 数组。")
        for idx, item in enumerate(raw_pairs, start=1):
            if not isinstance(item, dict):
                continue
            fg_raw = str(item.get("fg") or "").strip()
            bg_raw = str(item.get("bg") or "").strip()
            if not fg_raw or not bg_raw:
                continue
            fg_norm = fg_raw if fg_raw in color_info else (_normalize_hex_str(fg_raw) or "")
            bg_norm = bg_raw if bg_raw in color_info else (_normalize_hex_str(bg_raw) or "")
            if not fg_norm or not bg_norm:
                continue
            lbl = str(item.get("label") or f"custom_{idx}: {fg_raw} / {bg_raw}").strip()
            mode = _token_mode_and_role(fg_raw)[0] if fg_raw in color_info else "custom"
            _add_pair(
                fg_norm,
                bg_norm,
                mode=mode,
                label=lbl,
                large=bool(item.get("large", False)),
                source="custom",
            )

    return pairs, mode_roles


def _evaluate_pair(
    fg_hex: str,
    bg_hex: str,
    *,
    large: bool,
    level: str,
    min_apca_body: float,
    min_apca_large: float,
) -> dict[str, Any]:
    """评估单对前景/背景色的 WCAG 2.1 与 APCA-W3 达标情况。"""
    wc = palette.check_wcag_contrast(fg_hex, bg_hex, large_text=large)
    ap = palette.check_apca_contrast(fg_hex, bg_hex)
    wcag_ratio = float(wc["ratio"])
    apca_lc = float(ap["lc"])
    abs_lc = abs(apca_lc)

    lvl = level.upper()
    wcag_req = (4.5 if large else 7.0) if lvl == "AAA" else (3.0 if large else 4.5)
    apca_req = float(min_apca_large if large else min_apca_body)

    wcag_ok = wcag_ratio >= wcag_req
    apca_ok = abs_lc >= apca_req
    return {
        "fg_hex": fg_hex,
        "bg_hex": bg_hex,
        "wcag_ratio": wcag_ratio,
        "wcag_required": wcag_req,
        "wcag_pass_aa": bool(wc["pass"]),
        "wcag_pass_aaa": bool(wc["aaa_pass"]),
        "wcag_pass": wcag_ok,
        "apca_lc": apca_lc,
        "apca_abs_lc": round(abs_lc, 2),
        "apca_required": apca_req,
        "apca_pass": apca_ok,
        "pass": wcag_ok and apca_ok,
    }


def _satisfies_all(
    cand_hex: str,
    constraints: list[tuple[str, float, float]],
    *,
    as_bg_reqs: list[tuple[float, float]] | None = None,
) -> bool:
    """检查候选色是否同时满足全部关联配对门槛、不命中 Tailwind 禁用原色，且若充当背景时存在达标反色文字。"""
    if cand_hex.lstrip("#").upper() in palette.TAILWIND_BANNED_HEXES:
        return False
    cand_rgb = palette.parse_hex(cand_hex)
    for bg_hex, wcag_req, apca_req in constraints:
        ratio = palette.contrast_ratio(cand_rgb, palette.parse_hex(bg_hex))
        if ratio < wcag_req:
            return False
        if abs(palette.apca_contrast(cand_hex, bg_hex)) < apca_req:
            return False
    if as_bg_reqs:
        # 若该令牌同时作为按钮/容器背景（如 accent），确保至少纯白或近黑文字在其上可满足目标对比度，避开 APCA 中间明度死区
        for wcag_req, apca_req in as_bg_reqs:
            solvable = False
            for pole in ("#FFFFFF", "#0A0A0A"):
                p_ratio = palette.contrast_ratio(palette.parse_hex(pole), cand_rgb)
                p_apca = abs(palette.apca_contrast(pole, cand_hex))
                if p_ratio >= wcag_req and p_apca >= apca_req:
                    solvable = True
                    break
            if not solvable:
                return False
    return True


def _find_oklch_fix(
    orig_hex: str,
    constraints: list[tuple[str, float, float]],
    *,
    as_bg_reqs: list[tuple[float, float]] | None = None,
) -> tuple[str, bool]:
    """在 OKLCH 空间保持色相 h，沿背景相反亮度方向二分搜索最小 |ΔL| 以满足全部约束。"""
    if _satisfies_all(orig_hex, constraints, as_bg_reqs=as_bg_reqs):
        return palette.format_hex(orig_hex), True

    orig_L, orig_C, orig_h = palette.hex_to_oklch(orig_hex)
    if not constraints and not as_bg_reqs:
        nudged = palette.nudge_away_from_tailwind(orig_hex)
        return nudged, True

    avg_bg_L = (
        sum(palette.hex_to_oklch(bg)[0] for bg, _, _ in constraints) / len(constraints)
        if constraints
        else orig_L
    )
    directions = (0.0, 1.0) if avg_bg_L >= 0.5 else (1.0, 0.0)
    chroma_scales = (1.0, 0.85, 0.70, 0.50, 0.25, 0.0)

    best_hex: str | None = None
    best_de: float | None = None

    for c_scale in chroma_scales:
        c_val = orig_C * c_scale
        for target_L in directions:
            far_cand = palette.oklch_to_hex(target_L, c_val, orig_h)
            if far_cand.lstrip("#").upper() in palette.TAILWIND_BANNED_HEXES:
                far_cand = palette.nudge_away_from_tailwind(far_cand)
            if not _satisfies_all(far_cand, constraints, as_bg_reqs=as_bg_reqs):
                continue
            lo = 0.0
            hi = 1.0
            found_cand = far_cand
            for _ in range(22):
                mid = (lo + hi) * 0.5
                cand_L = orig_L + (target_L - orig_L) * mid
                cand = palette.oklch_to_hex(cand_L, c_val, orig_h)
                if cand.lstrip("#").upper() in palette.TAILWIND_BANNED_HEXES:
                    cand = palette.nudge_away_from_tailwind(cand)
                if _satisfies_all(cand, constraints, as_bg_reqs=as_bg_reqs):
                    found_cand = cand
                    hi = mid
                else:
                    lo = mid
            de = palette.delta_e_lab(orig_hex, found_cand)
            if best_de is None or de < best_de:
                best_de = de
                best_hex = found_cand
        if best_hex is not None:
            break

    if best_hex is not None:
        return best_hex, True
    return palette.format_hex(orig_hex), False


def _set_dtcg_token_value(doc: dict[str, Any], path: str, new_value: str) -> bool:
    """按点分路径在深拷贝 DTCG 文档中就地更新目标令牌的 $value。"""
    cur: Any = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return False
        cur = cur[part]
    if isinstance(cur, dict) and "$value" in cur:
        old_val = cur["$value"]
        if isinstance(old_val, dict) and ("colorSpace" in old_val or "components" in old_val):
            from .dtcg_compiler import hex_to_dtcg_color_object

            orig_cs = str(old_val.get("colorSpace") or "oklch").strip().lower()
            try:
                updated_obj = hex_to_dtcg_color_object(new_value, color_space=orig_cs)
            except ValueError:
                # 仅当 orig_cs 不支持时安全回退至 oklch（且保持 colorSpace="oklch" 与 components 语义一致）
                updated_obj = hex_to_dtcg_color_object(new_value, color_space="oklch")
            if "alpha" in old_val:
                updated_obj["alpha"] = old_val["alpha"]
            merged = dict(old_val)
            merged.update(updated_obj)
            cur["$value"] = merged
        else:
            cur["$value"] = new_value
        return True
    return False


def _build_sarif_payload(
    input_path: Path,
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """构建标准 SARIF 2.1.0 报告载荷。"""
    uri = input_path.as_posix()
    sarif_results: list[dict[str, Any]] = []
    for item in results:
        sarif_results.append({
            "ruleId": item["ruleId"],
            "level": item["level"],
            "message": {"text": item["message"]},
            "locations": [
                {
                    "physicalLocation": {
                        "artifactLocation": {"uri": uri},
                    }
                }
            ],
            "properties": item.get("properties") or {},
        })
    return {
        "$schema": SARIF_SCHEMA_URL,
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "yf-design-dtcg-contrast",
                        "informationUri": "https://github.com/yf-design",
                        "rules": list(_SARIF_RULES),
                    }
                },
                "results": sarif_results,
            }
        ],
    }


def _render_report_html(report: dict[str, Any]) -> str:
    """生成浅/深双模式离线交互式对比度与自动修复对比看板（零 Tailwind 默认色）。"""
    bundle = _resolve_dual_theme(palette_name="warm-editorial")
    base_css = _shared_base_css(bundle)

    extra_css = """
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
  gap: 14px;
  margin: 24px 0;
}
.kpi-card {
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: 16px 18px;
}
.kpi-label {
  font-size: 0.8125rem;
  color: var(--fg-muted);
  margin-bottom: 6px;
}
.kpi-value {
  font-family: var(--font-mono);
  font-size: 1.5rem;
  font-weight: 700;
  color: var(--fg);
  font-variant-numeric: tabular-nums;
}
.swatch-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(260px, 1fr));
  gap: 16px;
  margin: 16px 0 28px;
}
.swatch-pair {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
  margin: 12px 0;
}
.swatch-fig {
  margin: 0;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-strong);
  background: var(--surface-alt, var(--surface));
  overflow: hidden;
}
.swatch-svg {
  display: block;
  width: 100%;
  height: auto;
}
.swatch-caption {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 6px;
  padding: 6px 8px;
  font-size: 0.75rem;
  color: var(--fg);
  border-top: 1px solid var(--border);
}
.swatch-caption code {
  font-family: var(--font-mono);
  font-size: 0.72rem;
  color: var(--fg-sec);
}
.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 8px;
}
.section-block {
  margin: 28px 0;
}
.artifact-list {
  margin: 10px 0 0;
  padding-left: 20px;
  color: var(--fg-sec);
}
.artifact-list li {
  margin-bottom: 6px;
  overflow-wrap: anywhere;
}
"""

    def _swatch_svg(bg_h: str, fg_h: str, tag: str) -> str:
        b_esc = html.escape(bg_h)
        f_esc = html.escape(fg_h)
        t_esc = html.escape(tag)
        return (
            '<svg class="swatch-svg" viewBox="0 0 180 68" aria-hidden="true" focusable="false">'
            f'<rect x="0" y="0" width="180" height="68" fill="{b_esc}"/>'
            f'<text x="14" y="34" fill="{f_esc}" font-size="20" font-weight="700" '
            'font-family="system-ui,-apple-system,Segoe UI,sans-serif">Aa</text>'
            f'<text x="50" y="33" fill="{f_esc}" font-size="13" font-weight="600" '
            f'font-family="system-ui,-apple-system,Segoe UI,sans-serif">{t_esc}</text>'
            f'<text x="14" y="54" fill="{f_esc}" font-size="11" '
            f'font-family="ui-monospace,Consolas,monospace">{f_esc} / {b_esc}</text>'
            "</svg>"
        )

    checked = int(report.get("checked_pairs", 0))
    passed = int(report.get("passed_pairs", 0))
    failed = int(report.get("failed_pairs", 0))
    fixes = report.get("fixes") or []
    post_fix_passed = report.get("post_fix_passed_pairs")
    post_fix_failed = report.get("post_fix_failed_pairs")
    has_fix_run = post_fix_passed is not None
    tw_hits = report.get("tailwind_hits") or []
    cvd_reports = report.get("cvd_reports") or {}
    cvd_ok = all(r.get("ok", True) for r in cvd_reports.values()) if cvd_reports else True
    if has_fix_run and report.get("post_fix_ok"):
        ok_badge = f'<span class="badge badge-pass">修复后已通过（{post_fix_passed}/{checked}）</span>'
    elif report.get("ok"):
        ok_badge = '<span class="badge badge-pass">通过</span>'
    else:
        ok_badge = '<span class="badge badge-fail">需修复</span>'
    cvd_badge_text = "全部通过" if cvd_ok else "存在混淆"

    fix_map = {f["token"]: f for f in fixes}
    pair_rows: list[str] = []
    swatch_cards: list[str] = []

    for p in report.get("pairs") or []:
        fg_tok = str(p.get("fg") or "")
        bg_tok = str(p.get("bg") or "")
        bg_hex = str(p.get("bg_hex") or "")
        fg_hex = str(p.get("fg_hex") or "")
        label = html.escape(str(p.get("label") or ""))
        wcag_r = float(p.get("wcag_ratio", 0.0))
        apca_lc = float(p.get("apca_lc", 0.0))
        p_ok = bool(p.get("pass"))
        status_html = '<span class="badge badge-pass">PASS</span>' if p_ok else '<span class="badge badge-fail">FAIL</span>'
        fix_entry = fix_map.get(fg_tok)
        bg_fix_entry = fix_map.get(bg_tok)

        wcag_req = float(p.get("wcag_required", 4.5))
        tier_tag = f"大字/UI ≥{wcag_req:.1f}" if bool(p.get("large")) else f"正文 ≥{wcag_req:.1f}"
        pair_rows.append(
            "<tr>"
            f'<td class="cell-desc">{label} <span class="badge badge-neutral">{tier_tag}</span></td>'
            f'<td class="num"><code>{html.escape(fg_hex)}</code></td>'
            f'<td class="num"><code>{html.escape(bg_hex)}</code></td>'
            f'<td class="num-cell">{wcag_r:.2f}:1</td>'
            f'<td class="num-cell">{apca_lc:+.1f}</td>'
            f"<td>{status_html}</td>"
            "</tr>"
        )

        if fix_entry or bg_fix_entry or not p_ok:
            after_hex = str(fix_entry["after_hex"]) if fix_entry else fg_hex
            after_bg = str(bg_fix_entry["after_hex"]) if bg_fix_entry else bg_hex
            after_eval = palette.check_wcag_contrast(after_hex, after_bg, large_text=bool(p.get("large")))
            after_apca = palette.apca_contrast(after_hex, after_bg)
            de_val = float(fix_entry["delta_e"]) if fix_entry else (float(bg_fix_entry["delta_e"]) if bg_fix_entry else 0.0)
            de_badge = f'<span class="badge badge-neutral">ΔE {de_val:.2f}</span>' if (fix_entry or bg_fix_entry) else ""
            swatch_cards.append(
                '<article class="card">'
                f'<h3>{label}</h3>'
                '<div class="swatch-pair">'
                '<figure class="swatch-fig">'
                f'{_swatch_svg(bg_hex, fg_hex, "修复前")}'
                f'<figcaption class="swatch-caption"><span>修复前</span><code>{html.escape(fg_hex)}</code></figcaption>'
                "</figure>"
                '<figure class="swatch-fig">'
                f'{_swatch_svg(after_bg, after_hex, "修复后")}'
                f'<figcaption class="swatch-caption"><span>修复后</span><code>{html.escape(after_hex)}</code></figcaption>'
                "</figure>"
                "</div>"
                '<div class="meta-row">'
                f'<span class="badge badge-neutral">WCAG {wcag_r:.2f} → {after_eval["ratio"]:.2f}（门槛 ≥{wcag_req:.1f}）</span>'
                f'<span class="badge badge-neutral">APCA {apca_lc:+.1f} → {after_apca:+.1f}</span>'
                f"{de_badge}"
                "</div>"
                "</article>"
            )

    if not swatch_cards:
        for p in (report.get("pairs") or [])[:6]:
            fg_hex = str(p.get("fg_hex") or "")
            bg_hex = str(p.get("bg_hex") or "")
            label = html.escape(str(p.get("label") or ""))
            wcag_r = float(p.get("wcag_ratio", 0.0))
            apca_lc = float(p.get("apca_lc", 0.0))
            swatch_cards.append(
                '<article class="card">'
                f'<h3>{label}</h3>'
                '<figure class="swatch-fig">'
                f'{_swatch_svg(bg_hex, fg_hex, "达标标本")}'
                f'<figcaption class="swatch-caption"><span>达标标本</span><code>{html.escape(fg_hex)} / {html.escape(bg_hex)}</code></figcaption>'
                "</figure>"
                '<div class="meta-row">'
                f'<span class="badge badge-pass">WCAG {wcag_r:.2f}:1</span>'
                f'<span class="badge badge-pass">APCA {apca_lc:+.1f}</span>'
                "</div>"
                "</article>"
            )

    tw_summary = (
        "未命中 Tailwind 默认禁用原色。"
        if not tw_hits
        else f"检出 {len(tw_hits)} 个 Tailwind 默认禁用原色：" + "、".join(f"<code>#{html.escape(h)}</code>" for h in tw_hits)
    )

    cvd_items_html = []
    for mode_name, cvd_res in cvd_reports.items():
        badge_cls = "badge-pass" if cvd_res.get("ok") else "badge-warn"
        state_lbl = "通过" if cvd_res.get("ok") else "需关注"
        cvd_items_html.append(
            f'<li><strong>{html.escape(mode_name)}</strong> '
            f'<span class="badge {badge_cls}">{state_lbl}</span></li>'
        )
    cvd_summary_html = (
        f'<ul class="artifact-list">{"".join(cvd_items_html)}</ul>'
        if cvd_items_html
        else "<p>当前模式未检测到至少 2 个状态色（success/warning/danger/accent），跳过 CVD 评估。</p>"
    )

    artifacts_html = [f"<li>输入令牌：<code>{html.escape(str(report.get('input_json') or ''))}</code></li>"]
    if report.get("fixed_tokens_json"):
        artifacts_html.append(f"<li>修复后令牌：<code>{html.escape(str(report['fixed_tokens_json']))}</code></li>")
    if report.get("sarif_json"):
        artifacts_html.append(f"<li>SARIF 2.1.0 报告：<code>{html.escape(str(report['sarif_json']))}</code></li>")

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>DTCG 令牌无障碍对比度审计报告</title>
<style>
{base_css}
{extra_css}
</style>
</head>
<body>
<header class="topbar">
  <div class="topbar-inner">
    <a class="brand-link" href="#top">
      <span class="brand-mark">A</span>
      <span>yf-design 令牌审计</span>
    </a>
    <nav class="nav-group" aria-label="快捷操作">
      <button id="yfThemeToggle" class="btn btn-ghost" type="button" aria-pressed="false">切换主题</button>
    </nav>
  </div>
</header>
<main id="top" class="container">
  <section class="section-block">
    <span class="eyebrow">W3C DTCG Accessibility Gate</span>
    <h1>令牌无障碍对比度与自动修复报告</h1>
    <p>等级门槛：{html.escape(str(report.get("level", "AA")))} · 状态：{ok_badge}</p>
    <div class="kpi-grid">
      <div class="kpi-card"><div class="kpi-label">总配对数</div><div class="kpi-value">{checked}</div></div>
      <div class="kpi-card"><div class="kpi-label">修复前失败</div><div class="kpi-value">{failed}</div></div>
      <div class="kpi-card"><div class="kpi-label">{"修复后通过" if has_fix_run else "当前通过"}</div><div class="kpi-value">{f"{post_fix_passed}/{checked}" if has_fix_run else passed}</div></div>
      <div class="kpi-card"><div class="kpi-label">自动修复令牌</div><div class="kpi-value">{len(fixes)}</div></div>
      <div class="kpi-card"><div class="kpi-label">修复前 Tailwind</div><div class="kpi-value">{len(tw_hits)}</div></div>
      <div class="kpi-card"><div class="kpi-label">CVD 状态（告警级）</div><div class="kpi-value" style="font-size:1.1rem;">{cvd_badge_text}</div></div>
    </div>
  </section>

  <section class="section-block">
    <h2>修复前后色卡渲染对比</h2>
    <div class="swatch-grid">
      {"".join(swatch_cards)}
    </div>
  </section>

  <section class="section-block">
    <h2>全部配对明细</h2>
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>配对角色</th>
            <th>前景</th>
            <th>背景</th>
            <th class="num-cell">WCAG 2.1</th>
            <th class="num-cell">APCA Lc</th>
            <th>结论</th>
          </tr>
        </thead>
        <tbody>
          {"".join(pair_rows) if pair_rows else '<tr><td colspan="6">未发现可检测色彩配对（DTCG005）。</td></tr>'}
        </tbody>
      </table>
    </div>
  </section>

  <section class="section-block card">
    <h2>Tailwind 原色与 CVD 色觉评估</h2>
    <p>{tw_summary}</p>
    {cvd_summary_html}
  </section>

  <section class="section-block card">
    <h2>产物路径</h2>
    <ul class="artifact-list">
      {"".join(artifacts_html)}
    </ul>
  </section>
</main>
<footer class="site-footer container">
  由 yf-design <code>dtcg_contrast.py</code> 生成（纯标准库，离线自包含）。
</footer>
<script>
{_THEME_TOGGLE_JS}
</script>
</body>
</html>
"""


def audit_dtcg_contrast(
    input_json: Path | str,
    *,
    out_dir: Path | str | None = None,
    level: str = "AA",
    min_apca_body: float = 60.0,
    min_apca_large: float = 45.0,
    fix: bool = False,
    sarif_out: Path | str | None = None,
    pairs_json: Path | str | None = None,
    report_html: bool = True,
    strict: bool = False,
) -> dict[str, Any]:
    """执行 W3C DTCG 令牌左移无障碍门禁、OKLCH 色相保持自动修复、SARIF 2.1.0 与离线 HTML 看板输出。"""
    in_path = Path(input_json)
    if not in_path.is_file():
        raise FileNotFoundError(f"找不到 DTCG 令牌文件：{in_path}")
    raw_doc = read_json(in_path)
    if not isinstance(raw_doc, dict):
        raise ValueError("DTCG 令牌文件顶层必须是 JSON 对象。")

    lvl = str(level or "AA").strip().upper()
    if lvl not in ("AA", "AAA"):
        raise ValueError(f"非法对比度等级 {level!r}，可选：AA、AAA")

    out_root = Path(out_dir) if out_dir is not None else None
    if out_root is not None:
        out_root.mkdir(parents=True, exist_ok=True)

    flat = _flatten_dtcg_tree(raw_doc)
    color_info, unresolved_refs, cycle_refs = _resolve_color_tokens(flat)
    raw_pairs, mode_roles = _discover_pairs(color_info, custom_pairs_path=pairs_json)

    findings: list[dict[str, Any]] = []
    pair_results: list[dict[str, Any]] = []
    passed_pairs = 0
    failed_pairs = 0

    for p in raw_pairs:
        fg_ref = p["fg"]
        bg_ref = p["bg"]
        fg_hex = color_info[fg_ref]["hex"] if fg_ref in color_info else fg_ref
        bg_hex = color_info[bg_ref]["hex"] if bg_ref in color_info else bg_ref
        ev = _evaluate_pair(
            fg_hex,
            bg_hex,
            large=bool(p["large"]),
            level=lvl,
            min_apca_body=min_apca_body,
            min_apca_large=min_apca_large,
        )
        merged = {**p, **ev}
        pair_results.append(merged)
        if ev["pass"]:
            passed_pairs += 1
        else:
            failed_pairs += 1
            if not ev["wcag_pass"]:
                findings.append({
                    "ruleId": "DTCG001",
                    "level": "error",
                    "message": (
                        f"{p['label']} WCAG 对比度不足：{ev['wcag_ratio']:.2f}:1 < {ev['wcag_required']:.1f}:1 "
                        f"({fg_hex} on {bg_hex})"
                    ),
                    "properties": {"pair": p["label"], "fg": fg_ref, "bg": bg_ref, "ratio": ev["wcag_ratio"]},
                })
            if not ev["apca_pass"]:
                findings.append({
                    "ruleId": "DTCG002",
                    "level": "error",
                    "message": (
                        f"{p['label']} APCA |Lc| 对比度不足：{ev['apca_abs_lc']:.2f} < {ev['apca_required']:.1f} "
                        f"({fg_hex} on {bg_hex})"
                    ),
                    "properties": {"pair": p["label"], "fg": fg_ref, "bg": bg_ref, "lc": ev["apca_lc"]},
                })

    all_hexes = {info["hex"] for info in color_info.values()}
    tailwind_hits = palette.detect_tailwind_hexes(all_hexes)
    tailwind_hit_set = set(tailwind_hits)
    for tpath, info in color_info.items():
        clean_hex = info["hex"].lstrip("#").upper()
        if clean_hex in tailwind_hit_set:
            findings.append({
                "ruleId": "DTCG003",
                "level": "warning",
                "message": f"令牌 {tpath} 使用了 Tailwind 默认禁用原色 #{clean_hex}",
                "properties": {"token": tpath, "hex": info["hex"]},
            })

    cvd_reports: dict[str, Any] = {}
    for mode, roles_map in mode_roles.items():
        status_colors = {
            r: color_info[roles_map[r]]["hex"]
            for r in _CVD_STATUS_ROLES
            if r in roles_map and roles_map[r] in color_info
        }
        if len(status_colors) >= 2:
            cvd_res = palette.audit_palette_cvd(status_colors)
            cvd_reports[mode] = cvd_res
            if not cvd_res["ok"]:
                findings.append({
                    "ruleId": "DTCG004",
                    "level": "warning",
                    "message": f"模式 {mode} 的状态色在 CVD 色觉缺陷仿真下存在 ΔE 不足的混淆对",
                    "properties": {"mode": mode, "colors": status_colors},
                })

    incomplete = len(pair_results) == 0
    if incomplete:
        findings.append({
            "ruleId": "DTCG005",
            "level": "error",
            "message": "未能从输入 DTCG 文件中解析出任何可检测的前景/背景色彩配对。",
            "properties": {"input": str(in_path)},
        })

    pre_fix_ok = (not incomplete) and (failed_pairs == 0) and (len(tailwind_hits) == 0)
    ok = pre_fix_ok

    fixes: list[dict[str, Any]] = []
    fixed_tokens_json: str | None = None
    post_fix_passed_pairs: int | None = None
    post_fix_failed_pairs: int | None = None
    post_fix_tailwind_hits: list[str] | None = None
    post_fix_ok: bool | None = None
    files_map: dict[str, str] = {}

    if fix:
        token_first_pair: dict[str, dict[str, Any]] = {}
        bg_token_reqs: dict[str, list[tuple[float, float]]] = {}
        for pr in pair_results:
            fg_ref = pr["fg"]
            bg_ref = pr["bg"]
            if fg_ref in color_info:
                token_first_pair.setdefault(fg_ref, pr)
            if bg_ref in color_info:
                bg_token_reqs.setdefault(bg_ref, []).append(
                    (float(pr["wcag_required"]), float(pr["apca_required"]))
                )

        # 两阶段拓扑修复：
        # 阶段 1 先修复充当其它配对背景的令牌（如 accent/primary）及基础失败/Tailwind 令牌；
        # 阶段 2 基于已更新的 updated_hex_map 动态重算前景约束并修复依赖它们的文字令牌（如 on_accent/on_primary）。
        fixed_doc = copy.deepcopy(raw_doc)
        updated_hex_map = {tpath: info["hex"] for tpath, info in color_info.items()}
        applied_fix_tokens: set[str] = set()

        def _constraints_for(tpath: str) -> list[tuple[str, float, float]]:
            out_c: list[tuple[str, float, float]] = []
            for pr in pair_results:
                if pr["fg"] == tpath:
                    cur_bg = updated_hex_map.get(pr["bg"], pr["bg_hex"])
                    out_c.append((cur_bg, float(pr["wcag_required"]), float(pr["apca_required"])))
            return out_c

        def _apply_fix_for(tpath: str) -> None:
            if tpath in applied_fix_tokens or tpath not in color_info:
                return
            orig_hex = color_info[tpath]["hex"]
            constraints = _constraints_for(tpath)
            as_bg = bg_token_reqs.get(tpath)
            new_hex, _ = _find_oklch_fix(orig_hex, constraints, as_bg_reqs=as_bg)
            if new_hex.upper() == orig_hex.upper():
                return
            # 直接写回目标语义令牌自身的 $value，避免修改公共基色误伤其他主题模式
            _set_dtcg_token_value(fixed_doc, tpath, new_hex)
            updated_hex_map[tpath] = new_hex
            applied_fix_tokens.add(tpath)

            ref_pair = token_first_pair.get(tpath)
            if ref_pair is not None:
                bg_h = updated_hex_map.get(ref_pair["bg"], ref_pair["bg_hex"])
                wc_before = round(float(ref_pair["wcag_ratio"]), 4)
                ap_before = round(float(ref_pair["apca_lc"]), 2)
                wc_after = round(palette.contrast_ratio(palette.parse_hex(new_hex), palette.parse_hex(bg_h)), 4)
                ap_after = round(palette.apca_contrast(new_hex, bg_h), 2)
            else:
                wc_before = wc_after = 0.0
                ap_before = ap_after = 0.0

            fixes.append({
                "token": tpath,
                "target_path": color_info[tpath].get("target_path", tpath),
                "write_strategy": "semantic_token_override",
                "before_hex": orig_hex,
                "after_hex": new_hex,
                "delta_e": palette.delta_e_lab(orig_hex, new_hex),
                "wcag_before": wc_before,
                "wcag_after": wc_after,
                "apca_before": ap_before,
                "apca_after": ap_after,
            })

        # 阶段 1：凡充当 bg 且自身未达标、命中 Tailwind、或使其上文字陷入 APCA 死区的令牌优先修复
        stage1_tokens: set[str] = set()
        for tpath, info in color_info.items():
            if info["hex"].lstrip("#").upper() in tailwind_hit_set:
                stage1_tokens.add(tpath)
        for pr in pair_results:
            if (not pr["pass"]) and (pr["fg"] in bg_token_reqs):
                stage1_tokens.add(pr["fg"])
            if (not pr["pass"]) and (pr["bg"] in bg_token_reqs):
                bg_t = pr["bg"]
                if not _satisfies_all(updated_hex_map[bg_t], _constraints_for(bg_t), as_bg_reqs=bg_token_reqs.get(bg_t)):
                    stage1_tokens.add(bg_t)
        for tpath in sorted(stage1_tokens):
            _apply_fix_for(tpath)

        # 阶段 2：按阶段 1 更新后的最新背景色，复检所有配对并修复全部未通过的前景令牌
        stage2_tokens: set[str] = set()
        for pr in pair_results:
            fg_ref = pr["fg"]
            bg_ref = pr["bg"]
            if fg_ref not in color_info:
                continue
            re_ev = _evaluate_pair(
                updated_hex_map.get(fg_ref, pr["fg_hex"]),
                updated_hex_map.get(bg_ref, pr["bg_hex"]),
                large=bool(pr["large"]),
                level=lvl,
                min_apca_body=min_apca_body,
                min_apca_large=min_apca_large,
            )
            if not re_ev["pass"]:
                stage2_tokens.add(fg_ref)
        for tpath in sorted(stage2_tokens):
            _apply_fix_for(tpath)

        fix_target = (out_root / "tokens.fixed.json") if out_root is not None else in_path.with_name(f"{in_path.stem}.fixed.json")
        fix_target.parent.mkdir(parents=True, exist_ok=True)
        write_json(fix_target, fixed_doc)
        fixed_tokens_json = str(fix_target)
        files_map["fixed_tokens"] = fixed_tokens_json

        pf_pass = 0
        pf_fail = 0
        for pr in pair_results:
            fg_ref = pr["fg"]
            bg_ref = pr["bg"]
            fg_h = updated_hex_map.get(fg_ref, pr["fg_hex"])
            bg_h = updated_hex_map.get(bg_ref, pr["bg_hex"])
            re_ev = _evaluate_pair(
                fg_h,
                bg_h,
                large=bool(pr["large"]),
                level=lvl,
                min_apca_body=min_apca_body,
                min_apca_large=min_apca_large,
            )
            if re_ev["pass"]:
                pf_pass += 1
            else:
                pf_fail += 1
        post_fix_passed_pairs = pf_pass
        post_fix_failed_pairs = pf_fail
        post_fix_tailwind_hits = palette.detect_tailwind_hexes(list(updated_hex_map.values()))
        post_fix_ok = (not incomplete) and (pf_fail == 0) and (len(post_fix_tailwind_hits) == 0)
        ok = post_fix_ok

    sarif_path_str: str | None = None
    target_sarif: Path | None = None
    if sarif_out is not None:
        target_sarif = Path(sarif_out)
    elif out_root is not None:
        target_sarif = out_root / "dtcg_contrast.sarif.json"
    if target_sarif is not None:
        target_sarif.parent.mkdir(parents=True, exist_ok=True)
        sarif_payload = _build_sarif_payload(in_path, findings)
        write_json(target_sarif, sarif_payload)
        sarif_path_str = str(target_sarif)
        files_map["sarif"] = sarif_path_str

    report: dict[str, Any] = {
        "ok": ok,
        "pre_fix_ok": pre_fix_ok,
        "incomplete": incomplete,
        "strict": bool(strict),
        "level": lvl,
        "input_json": str(in_path),
        "checked_pairs": len(pair_results),
        "passed_pairs": passed_pairs,
        "failed_pairs": failed_pairs,
        "pairs": pair_results,
        "tailwind_hits": tailwind_hits,
        "cvd_reports": cvd_reports,
        "unresolved_refs": unresolved_refs,
        "cycle_refs": cycle_refs,
        "findings": findings,
        "fixes": fixes,
        "fixed_tokens_json": fixed_tokens_json,
        "post_fix_passed_pairs": post_fix_passed_pairs,
        "post_fix_failed_pairs": post_fix_failed_pairs,
        "post_fix_tailwind_hits": post_fix_tailwind_hits,
        "post_fix_ok": post_fix_ok,
        "sarif_json": sarif_path_str,
        "report_html": None,
        "files": files_map,
    }

    if report_html and out_root is not None:
        html_path = out_root / "token_contrast_report.html"
        html_path.write_text(_render_report_html(report), encoding="utf-8")
        report["report_html"] = str(html_path)
        files_map["report_html"] = str(html_path)

    return report
