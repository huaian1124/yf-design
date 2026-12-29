"""poster_factory 可变数据印刷（VDP）批量数据合并与 A4 N-up 拼版模块。"""
from __future__ import annotations

import base64
from contextlib import nullcontext
import html
import json
import mimetypes
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

_SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import aesthetic_audit
import brand_kit
import extract_palette
import palette
import poster
import qr_svg
from ._core import (
    PLATFORM_ALIASES,
    TEMPLATES,
    VDP_TEMPLATES,
    _XML_DECL_RE,
    _strip_xml_decl,
    _set_svg_dimensions,
    _ensure_contrast,
    resolve_poster_theme,
    _build_inline_qr_svg,
    _pick_accent_button_colors,
    _build_inline_brand_svg,
    _esc,
    _image_to_data_uri,
    _namespace_chart_svg,
    _render_embedded_editorial_chart,
    _collect_prepress_swatches,
    _normalize_meta,
    _normalize_metric_item,
    _normalize_metrics,
    _base_document,
    _build_studio_backdrop,
    _adapt_cta_without_qr,
    _split_highlight_item,
)

_VDP_SPECS: dict[str, dict[str, Any]] = {
    "conference-badge": {
        "mm": (85.0, 120.0),
        "px": (850, 1200),
        "a4_mm": (210.0, 297.0),
        "layout": (2, 2),
        "label": "会议胸卡",
    },
    "certificate": {
        "mm": (297.0, 210.0),
        "px": (1684, 1190),
        "a4_mm": (297.0, 210.0),
        "layout": (1, 1),
        "label": "荣誉证书",
    },
    "sku-price-tag": {
        "mm": (70.0, 100.0),
        "px": (700, 1000),
        "a4_mm": (210.0, 297.0),
        "layout": (2, 2),
        "label": "商品价格吊牌",
    },
    "vip-invite": {
        "mm": (148.0, 210.0),
        "px": (992, 1408),
        "a4_mm": (297.0, 210.0),
        "layout": (2, 1),
        "label": "贵宾邀请函",
    },
}


def _default_vdp_records(template: str) -> list[dict[str, Any]]:
    """返回 4 条高质感中文默认样本（严禁占位词）。"""
    if template == "sku-price-tag":
        return [
            {
                "id": "CC-2026-8801",
                "sku": "CC-2026-8801",
                "name": "龙泉影青手冲壶",
                "subtitle": "原矿青瓷 · 380mL · 手工拉坯",
                "price": "¥468",
                "original_price": "¥580",
                "origin": "浙江龙泉",
            },
            {
                "id": "CC-2026-8802",
                "sku": "CC-2026-8802",
                "name": "天青釉品茗杯组",
                "subtitle": "柴窑开片 · 一壶二杯礼盒装",
                "price": "¥328",
                "original_price": "¥398",
                "origin": "浙江龙泉",
            },
            {
                "id": "CC-2026-8803",
                "sku": "CC-2026-8803",
                "name": "松烟墨韵线香座",
                "subtitle": "粗陶窑变 · 精工黄铜插芯",
                "price": "¥188",
                "original_price": "¥240",
                "origin": "江西景德镇",
            },
            {
                "id": "CC-2026-8804",
                "sku": "CC-2026-8804",
                "name": "素白宣纸活页册",
                "subtitle": "120g 无酸竹浆 · 传统手工线装",
                "price": "¥128",
                "original_price": "¥168",
                "origin": "安徽泾县",
            },
        ]
    return [
        {
            "id": "YF-2026-001",
            "name": "林清晏",
            "role": "特邀嘉宾",
            "title": "视觉系统总监",
            "org": "江南数字造物研究院",
            "award": "年度东方视觉设计金奖",
            "citation": "在当代东方出版排印与开源视觉系统建设中作出卓越贡献，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 01排 06座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-001",
        },
        {
            "id": "YF-2026-002",
            "name": "沈知行",
            "role": "核心讲者",
            "title": "开源字体架构师",
            "org": "西湖排印实验室",
            "award": "开源排印工程卓越奖",
            "citation": "在可变中文字体排印引擎与高保真印前管线领域取得突破性成果，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 01排 08座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-002",
        },
        {
            "id": "YF-2026-003",
            "name": "周明徽",
            "role": "核心讲者",
            "title": "首席色彩科学家",
            "org": "青瓷光学色彩工坊",
            "award": "感知色彩体系创新奖",
            "citation": "在 OKLCH 感知色板构建与印刷油墨色彩管理中展现出杰出专业水准，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 A区 02排 02座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-003",
        },
        {
            "id": "YF-2026-004",
            "name": "顾言汐",
            "role": "参会代表",
            "title": "高级品牌设计师",
            "org": "澄观出版工作室",
            "award": "优秀视觉出版实践奖",
            "citation": "在品牌触点系统化与高品质视觉出版物落地中表现优异，特颁此证。",
            "issuer": "峰会学术委员会",
            "date": "2026年10月18日",
            "venue": "杭州国际博览中心 · 观潮厅",
            "seat": "主会场 B区 03排 12座",
            "qr_url": "https://yf-design.cn/verify/YF-2026-004",
        },
    ]


def _load_vdp_records(
    template: str,
    data_path: str | Path | None = None,
    records: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """加载 CSV / JSON 或内存记录列表，未提供时自动回退 4 条高质感中文默认样本。"""
    import csv

    if records is not None:
        cleaned = [dict(r) for r in records if isinstance(r, dict)]
        if cleaned:
            return cleaned
    if data_path is not None:
        dp = Path(data_path)
        if not dp.is_file():
            raise FileNotFoundError(f"找不到 VDP 数据文件：{dp}")
        suffix = dp.suffix.lower()
        if suffix == ".csv":
            with dp.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                rows = [
                    {str(k).strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k is not None}
                    for row in reader
                ]
            if not rows:
                raise ValueError(f"CSV 数据文件为空：{dp}")
            return rows
        if suffix == ".json":
            raw = json.loads(dp.read_text(encoding="utf-8-sig"))
            if isinstance(raw, dict) and isinstance(raw.get("records"), list):
                rows = [dict(r) for r in raw["records"] if isinstance(r, dict)]
            elif isinstance(raw, list):
                rows = [dict(r) for r in raw if isinstance(r, dict)]
            else:
                raise ValueError("JSON 数据文件须为对象数组或包含 records 数组。")
            if not rows:
                raise ValueError(f"JSON 数据文件未包含任何记录：{dp}")
            return rows
        raise ValueError(f"暂不支持的数据文件格式 {suffix!r}，请使用 .csv 或 .json。")
    return _default_vdp_records(template)


def _vdp_pick(rec: dict[str, Any], *keys: str, default: str = "") -> str:
    for k in keys:
        v = rec.get(k)
        if v is not None and str(v).strip():
            return str(v).strip()
    return default


def _build_vdp_qr_svg(qr_data: str, fg_hex: str, *, px: int = 210) -> str:
    """生成高对比度 EC-H 矢量二维码，确保 OpenCV 与实体扫码枪 100% 稳定识读。"""
    with tempfile.TemporaryDirectory(prefix="yf-vdp-qr-") as td:
        tmp_svg = Path(td) / "vdp_qr.svg"
        qr_svg.generate_qr_svg(
            qr_data,
            tmp_svg,
            fg=fg_hex,
            bg="#FFFFFF",
            palette_name="celadon-craft",
            ec_level="H",
            quiet_zone=4,
            module_px=8,
        )
        raw = _strip_xml_decl(tmp_svg.read_text(encoding="utf-8"))
    return _set_svg_dimensions(raw, px, px)


def _vdp_common_css(theme: dict[str, Any], vw: int, vh: int) -> str:
    bg = palette.nudge_away_from_tailwind(theme["bg"])
    ink = palette.nudge_away_from_tailwind(theme["ink"])
    accent = palette.nudge_away_from_tailwind(theme["accent"])
    accent_dark = palette.nudge_away_from_tailwind(theme["accent_scale"]["700"])
    accent_soft = palette.nudge_away_from_tailwind(theme["accent_scale"]["100"])
    border = palette.nudge_away_from_tailwind(theme["semantic"]["border_subtle"])
    muted = _ensure_contrast(theme["semantic"]["text_muted"], bg, dark_bg=False, min_ratio=4.6)
    return f"""
    :root {{
      --bg: {bg};
      --ink: {ink};
      --accent: {accent};
      --accent-dark: {accent_dark};
      --accent-soft: {accent_soft};
      --border: {border};
      --muted: {muted};
      --font-sans: 'Noto Sans SC','Source Han Sans SC','Microsoft YaHei','PingFang SC',sans-serif;
      --font-serif: 'Noto Serif SC','Source Han Serif SC','Songti SC','SimSun',Georgia,serif;
      --font-mono: 'JetBrains Mono','Consolas','SFMono-Regular',monospace;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    html, body {{
      width: {vw}px;
      height: {vh}px;
      overflow: hidden;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      -webkit-font-smoothing: antialiased;
    }}
    .vdp-root {{
      position: relative;
      width: {vw}px;
      height: {vh}px;
      overflow: hidden;
      display: flex;
      flex-direction: column;
    }}
    .num {{ font-variant-numeric: tabular-nums; font-family: var(--font-mono); }}
    """


def _render_vdp_card_html(
    template: str,
    rec: dict[str, Any],
    index: int,
    *,
    theme: dict[str, Any],
    brand_name: str,
    event_title: str,
) -> tuple[str, str]:
    """按 4 套出版级模板渲染单张卡片 HTML，返回 (html_str, record_id)。"""
    import mockup_engine

    spec = _VDP_SPECS[template]
    vw, vh = spec["px"]
    rec_id = _vdp_pick(rec, "id", "sku", "code", "badge_id", "cert_no", default=f"YF-{index:03d}")
    name = _vdp_pick(rec, "name", "recipient", "guest", "product_name", default=f"受邀嘉宾 {index:02d}")
    accent_bg, on_accent = _pick_accent_button_colors(theme["accent"], min_ratio=4.6)
    qr_fg = palette.nudge_away_from_tailwind(theme["ink"])
    if float(palette.check_wcag_contrast(qr_fg, "#FFFFFF")["ratio"]) < 7.0:
        qr_fg = "#16181A"
    css_base = _vdp_common_css(theme, vw, vh)

    if template == "conference-badge":
        role = _vdp_pick(rec, "role", "category", "badge_type", default="特邀嘉宾")
        title = _vdp_pick(rec, "title", "position", "job_title", default="视觉系统设计师")
        org = _vdp_pick(rec, "org", "organization", "company", "affiliation", default=brand_name)
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/badge/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=220)
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 42px 54px 48px; justify-content: space-between; border: 2px solid var(--border); }}
          .slot-wrap {{ display: flex; flex-direction: column; align-items: center; gap: 18px; }}
          .lanyard-slot {{ width: 126px; height: 22px; border-radius: 999px; border: 3px solid var(--border); background: #FFFFFF; }}
          .top-meta {{ width: 100%; display: flex; justify-content: space-between; align-items: center; border-top: 2px solid var(--accent); padding-top: 18px; }}
          .brand-en {{ font-size: 16px; letter-spacing: 0.16em; text-transform: uppercase; color: var(--muted); font-weight: 600; }}
          .event-title {{ margin-top: 14px; font-size: 26px; font-weight: 700; line-height: 1.35; color: var(--ink); }}
          .role-pill {{ display: inline-flex; align-items: center; padding: 10px 26px; border-radius: 999px; background: {accent_bg}; color: {on_accent}; font-size: 22px; font-weight: 700; letter-spacing: 0.14em; }}
          .person-block {{ margin: 24px 0; padding: 34px 0; border-top: 1px solid var(--border); border-bottom: 1px solid var(--border); }}
          .person-name {{ font-family: var(--font-serif); font-size: 76px; font-weight: 700; letter-spacing: 0.08em; line-height: 1.15; color: var(--ink); }}
          .person-title {{ margin-top: 20px; font-size: 28px; font-weight: 600; color: var(--accent-dark); }}
          .person-org {{ margin-top: 10px; font-size: 24px; color: var(--muted); }}
          .footer-bar {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }}
          .code-col {{ display: flex; flex-direction: column; gap: 10px; }}
          .code-lbl {{ font-size: 15px; letter-spacing: 0.14em; color: var(--muted); text-transform: uppercase; }}
          .code-val {{ font-size: 28px; font-weight: 700; color: var(--ink); }}
          .qr-box {{ padding: 12px; background: #FFFFFF; border: 1.5px solid var(--border); border-radius: 14px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="slot-wrap">
            <div class="lanyard-slot"></div>
            <div class="top-meta">
              <span class="brand-en">{_esc(brand_name)}</span>
              <span class="brand-en">OFFICIAL PASS</span>
            </div>
            <div class="event-title">{_esc(event_title)}</div>
          </div>
          <div>
            <div class="role-pill">{_esc(role)}</div>
            <div class="person-block">
              <div class="person-name">{_esc(name)}</div>
              <div class="person-title">{_esc(title)}</div>
              <div class="person-org">{_esc(org)}</div>
            </div>
          </div>
          <div class="footer-bar">
            <div class="code-col">
              <span class="code-lbl">CREDENTIAL ID · 专属签到码</span>
              <span class="code-val num">{_esc(rec_id)}</span>
            </div>
            <div class="qr-box">{qr_inline}</div>
          </div>
        </div>
        """
    elif template == "certificate":
        award = _vdp_pick(rec, "award", "honor", "title", default="年度视觉设计荣誉证书")
        citation = _vdp_pick(
            rec,
            "citation",
            "description",
            "reason",
            default=f"在「{event_title}」中展现出卓越的专业素养与创新贡献，特颁此证，以资鼓励。",
        )
        org = _vdp_pick(rec, "org", "organization", "company", default="")
        issuer = _vdp_pick(rec, "issuer", "signer", default=f"{brand_name}评审委员会")
        date_str = _vdp_pick(rec, "date", "issue_date", default="2026年10月18日")
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/cert/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=190)
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 48px; }}
          .outer-frame {{ flex: 1; border: 4px solid var(--accent-dark); padding: 14px; display: flex; position: relative; }}
          .inner-frame {{ flex: 1; border: 1.5px solid var(--accent); padding: 54px 86px 46px; display: flex; flex-direction: column; justify-content: space-between; position: relative; background: #FFFDF9; }}
          .corner {{ position: absolute; width: 32px; height: 32px; border-color: var(--accent-dark); border-style: solid; }}
          .c-tl {{ top: 14px; left: 14px; border-width: 4px 0 0 4px; }}
          .c-tr {{ top: 14px; right: 14px; border-width: 4px 4px 0 0; }}
          .c-bl {{ bottom: 14px; left: 14px; border-width: 0 0 4px 4px; }}
          .c-br {{ bottom: 14px; right: 14px; border-width: 0 4px 4px 0; }}
          .cert-head {{ text-align: center; }}
          .cert-kicker {{ font-size: 18px; letter-spacing: 0.28em; color: var(--accent-dark); font-weight: 600; }}
          .cert-title {{ margin-top: 16px; font-family: var(--font-serif); font-size: 56px; font-weight: 700; letter-spacing: 0.22em; color: var(--ink); }}
          .cert-event {{ margin-top: 12px; font-size: 22px; color: var(--muted); }}
          .cert-body {{ text-align: center; padding: 18px 40px; }}
          .cert-lead {{ font-size: 22px; color: var(--muted); letter-spacing: 0.12em; }}
          .cert-name {{ margin: 22px 0 14px; font-family: var(--font-serif); font-size: 74px; font-weight: 700; color: var(--ink); letter-spacing: 0.12em; }}
          .cert-org {{ font-size: 22px; color: var(--accent-dark); margin-bottom: 18px; }}
          .cert-award {{ display: inline-block; padding: 10px 30px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-size: 24px; font-weight: 700; letter-spacing: 0.08em; }}
          .cert-desc {{ margin: 24px auto 0; max-width: 1140px; font-size: 23px; line-height: 1.7; color: var(--ink); text-wrap: balance; }}
          .cert-foot {{ display: flex; align-items: flex-end; justify-content: space-between; border-top: 1px solid var(--border); padding-top: 24px; }}
          .sig-col {{ display: flex; align-items: center; gap: 28px; }}
          .seal {{ width: 112px; height: 112px; border-radius: 50%; border: 3px double var(--accent-dark); display: flex; align-items: center; justify-content: center; text-align: center; font-family: var(--font-serif); font-size: 18px; font-weight: 700; color: var(--accent-dark); line-height: 1.3; padding: 8px; }}
          .sig-meta {{ display: flex; flex-direction: column; gap: 8px; }}
          .sig-issuer {{ font-size: 24px; font-weight: 700; color: var(--ink); }}
          .sig-date {{ font-size: 19px; color: var(--muted); }}
          .qr-wrap {{ display: flex; align-items: center; gap: 18px; }}
          .qr-meta {{ text-align: right; display: flex; flex-direction: column; gap: 6px; }}
          .qr-lbl {{ font-size: 15px; letter-spacing: 0.1em; color: var(--muted); }}
          .qr-id {{ font-size: 22px; font-weight: 700; color: var(--ink); }}
          .qr-box {{ padding: 8px; background: #FFFFFF; border: 1px solid var(--border); border-radius: 10px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="outer-frame">
            <div class="inner-frame">
              <span class="corner c-tl"></span><span class="corner c-tr"></span>
              <span class="corner c-bl"></span><span class="corner c-br"></span>
              <div class="cert-head">
                <div class="cert-kicker">CERTIFICATE OF HONOR · {_esc(brand_name)}</div>
                <div class="cert-title">荣 誉 证 书</div>
                <div class="cert-event">{_esc(event_title)}</div>
              </div>
              <div class="cert-body">
                <div class="cert-lead">兹 授 予</div>
                <div class="cert-name">{_esc(name)}</div>
                {f'<div class="cert-org">{_esc(org)}</div>' if org else ''}
                <div class="cert-award">{_esc(award)}</div>
                <p class="cert-desc">{_esc(citation)}</p>
              </div>
              <div class="cert-foot">
                <div class="sig-col">
                  <div class="seal">{_esc(brand_name)}<br/>官方印鉴</div>
                  <div class="sig-meta">
                    <div class="sig-issuer">{_esc(issuer)}</div>
                    <div class="sig-date">签发日期：{_esc(date_str)}</div>
                  </div>
                </div>
                <div class="qr-wrap">
                  <div class="qr-meta">
                    <span class="qr-lbl">防伪核验编号</span>
                    <span class="qr-id num">{_esc(rec_id)}</span>
                  </div>
                  <div class="qr-box">{qr_inline}</div>
                </div>
              </div>
            </div>
          </div>
        </div>
        """
    elif template == "sku-price-tag":
        sku_code = _vdp_pick(rec, "sku", "id", "code", default=f"SKU-{index:04d}")
        subtitle = _vdp_pick(rec, "subtitle", "material", "spec", default="原矿精工 · 限量发售")
        price = _vdp_pick(rec, "price", "retail_price", default="¥298")
        orig_price = _vdp_pick(rec, "original_price", "msrp", default="")
        origin = _vdp_pick(rec, "origin", "category", default="匠心手作")
        # Code 128B 仅支持可见 ASCII 32–126
        safe_sku = "".join(ch for ch in sku_code if 32 <= ord(ch) <= 126)[:32] or f"SKU-{index:04d}"
        bc_res = mockup_engine.generate_barcode_svg(
            safe_sku,
            symbology="code128",
            fg_hex=qr_fg,
            bg_hex="#FFFFFF",
            module_px=2.6,
            bar_height=82.0,
            show_text=False,
        )
        bc_svg = _strip_xml_decl(bc_res["svg"])
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); padding: 38px 46px 42px; justify-content: space-between; border: 2px solid var(--border); }}
          .hole-wrap {{ display: flex; flex-direction: column; align-items: center; gap: 20px; }}
          .eyelet {{ width: 42px; height: 42px; border-radius: 50%; border: 4px solid var(--accent-dark); background: #FFFFFF; box-shadow: inset 0 0 0 4px var(--accent-soft); }}
          .brand-row {{ width: 100%; display: flex; justify-content: space-between; align-items: center; border-bottom: 1.5px solid var(--border); padding-bottom: 16px; }}
          .brand-name {{ font-size: 22px; font-weight: 700; letter-spacing: 0.14em; color: var(--accent-dark); }}
          .origin-pill {{ font-size: 16px; padding: 6px 14px; border-radius: 999px; background: var(--accent-soft); color: var(--accent-dark); font-weight: 600; }}
          .prod-block {{ padding: 24px 0; }}
          .prod-name {{ font-family: var(--font-serif); font-size: 46px; font-weight: 700; line-height: 1.25; color: var(--ink); }}
          .prod-spec {{ margin-top: 14px; font-size: 22px; line-height: 1.5; color: var(--muted); }}
          .price-panel {{ margin-top: 28px; padding: 24px 28px; border-radius: 16px; background: #FFFFFF; border: 1.5px solid var(--border); display: flex; align-items: baseline; justify-content: space-between; gap: 16px; }}
          .price-now {{ font-size: 62px; font-weight: 800; color: var(--accent-dark); letter-spacing: -0.02em; }}
          .price-orig {{ font-size: 24px; color: var(--muted); text-decoration: line-through; }}
          .bc-panel {{ background: #FFFFFF; border: 1.5px solid var(--border); border-radius: 14px; padding: 18px 20px 14px; text-align: center; }}
          .bc-panel svg {{ width: 100%; max-height: 148px; height: auto; display: block; margin: 0 auto; }}
          .sku-foot {{ margin-top: 10px; font-size: 15px; letter-spacing: 0.14em; color: var(--muted); }}
        </style>
        <div class="vdp-root">
          <div class="hole-wrap">
            <div class="eyelet"></div>
            <div class="brand-row">
              <span class="brand-name">{_esc(brand_name)}</span>
              <span class="origin-pill">{_esc(origin)}</span>
            </div>
          </div>
          <div class="prod-block">
            <div class="prod-name">{_esc(name)}</div>
            <div class="prod-spec">{_esc(subtitle)}</div>
            <div class="price-panel">
              <span class="price-now num">{_esc(price)}</span>
              {f'<span class="price-orig num">{_esc(orig_price)}</span>' if orig_price else ''}
            </div>
          </div>
          <div class="bc-panel">
            {bc_svg}
            <div class="sku-foot num">SKU · {_esc(safe_sku)}</div>
          </div>
        </div>
        """
    else:  # vip-invite
        role = _vdp_pick(rec, "role", "salutation", default="尊贵贵宾")
        org = _vdp_pick(rec, "org", "organization", "company", default="")
        date_str = _vdp_pick(rec, "date", "time", default="2026年10月18日 19:00")
        venue = _vdp_pick(rec, "venue", "location", default="杭州国际博览中心 · 观潮厅")
        seat = _vdp_pick(rec, "seat", "table", default=f"贵宾席 A-{index:02d}")
        qr_url = _vdp_pick(rec, "qr_url", "url", "verify_url", default=f"https://yf-design.cn/vip/{rec_id}")
        qr_inline = _build_vdp_qr_svg(qr_url, qr_fg, px=210)
        hero_bg = palette.nudge_away_from_tailwind(theme["accent_scale"]["700"])
        hero_ink = "#FAF8F5"
        is_dark_theme = palette.relative_luminance(palette.parse_hex(theme["bg"])) < 0.25
        if is_dark_theme:
            info_bg = "#211E1A"
            info_border = "rgba(218, 188, 128, 0.34)"
            info_row_border = "rgba(218, 188, 128, 0.20)"
            info_k_color = "#C8BDA8"
            info_v_color = "#FAF7F0"
            vip_accent_text = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(theme["accent_scale"]["300"], theme["bg"], dark_bg=True, min_ratio=5.5)
            )
        else:
            info_bg = "#FFFFFF"
            info_border = "var(--border)"
            info_row_border = "var(--border)"
            info_k_color = "var(--muted)"
            info_v_color = palette.nudge_away_from_tailwind(
                palette.ensure_contrast(theme["ink"], "#FFFFFF", dark_bg=False, min_ratio=7.0)
            )
            vip_accent_text = "var(--accent-dark)"
        body_html = f"""
        <style>{css_base}
          .vdp-root {{ background: var(--bg); border: 2px solid var(--border); }}
          .vip-hero {{ background: {hero_bg}; color: {hero_ink}; padding: 56px 64px 52px; }}
          .vip-kicker {{ font-size: 18px; letter-spacing: 0.28em; opacity: 0.84; text-transform: uppercase; }}
          .vip-title {{ margin-top: 20px; font-family: var(--font-serif); font-size: 46px; font-weight: 700; line-height: 1.3; }}
          .vip-brand {{ margin-top: 18px; font-size: 20px; letter-spacing: 0.16em; opacity: 0.88; }}
          .vip-body {{ flex: 1; padding: 52px 64px 48px; display: flex; flex-direction: column; justify-content: space-between; }}
          .salute {{ font-size: 22px; color: {vip_accent_text}; letter-spacing: 0.14em; font-weight: 600; }}
          .guest-name {{ margin-top: 16px; font-family: var(--font-serif); font-size: 68px; font-weight: 700; color: var(--ink); letter-spacing: 0.08em; }}
          .guest-org {{ margin-top: 12px; font-size: 24px; color: var(--muted); }}
          .info-grid {{ margin: 32px 0; padding: 28px 32px; background: {info_bg}; border: 1.5px solid {info_border}; border-radius: 16px; display: flex; flex-direction: column; gap: 18px; }}
          .info-row {{ display: flex; justify-content: space-between; align-items: baseline; gap: 20px; border-bottom: 1px solid {info_row_border}; padding-bottom: 14px; }}
          .info-row:last-child {{ border-bottom: none; padding-bottom: 0; }}
          .info-k {{ font-size: 18px; letter-spacing: 0.12em; color: {info_k_color}; }}
          .info-v {{ font-size: 23px; font-weight: 700; color: {info_v_color}; text-align: right; }}
          .vip-foot {{ display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }}
          .pass-meta {{ display: flex; flex-direction: column; gap: 10px; }}
          .pass-lbl {{ font-size: 16px; letter-spacing: 0.14em; color: var(--muted); }}
          .pass-id {{ font-size: 28px; font-weight: 700; color: {vip_accent_text}; }}
          .qr-box {{ padding: 10px; background: #FFFFFF; border: 1.5px solid {info_border}; border-radius: 12px; }}
          .qr-box svg {{ display: block; shape-rendering: crispEdges; }}
        </style>
        <div class="vdp-root">
          <div class="vip-hero">
            <div class="vip-kicker">VIP INVITATION · 贵宾专属邀约</div>
            <div class="vip-title">{_esc(event_title)}</div>
            <div class="vip-brand">{_esc(brand_name)} 敬邀</div>
          </div>
          <div class="vip-body">
            <div>
              <div class="salute">致尊敬的 {_esc(role)}</div>
              <div class="guest-name">{_esc(name)}</div>
              {f'<div class="guest-org">{_esc(org)}</div>' if org else ''}
              <div class="info-grid">
                <div class="info-row"><span class="info-k">时间 DATE</span><span class="info-v num">{_esc(date_str)}</span></div>
                <div class="info-row"><span class="info-k">地点 VENUE</span><span class="info-v">{_esc(venue)}</span></div>
                <div class="info-row"><span class="info-k">席位 SEAT</span><span class="info-v num">{_esc(seat)}</span></div>
              </div>
            </div>
            <div class="vip-foot">
              <div class="pass-meta">
                <span class="pass-lbl">INVITATION CODE · 专属入场核验</span>
                <span class="pass-id num">{_esc(rec_id)}</span>
              </div>
              <div class="qr-box">{qr_inline}</div>
            </div>
          </div>
        </div>
        """

    full_html = (
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        f"<title>{_esc(name)} - {_esc(rec_id)}</title></head><body>{body_html}</body></html>"
    )
    return full_html, rec_id


def _draw_crop_marks_on_page(
    page: Any,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    *,
    mark_len: float = 10.0,
    offset: float = 3.0,
) -> None:
    """在 PyMuPDF 页面卡片四角绘制清晰印前裁切十字线。"""
    color = (0.18, 0.18, 0.20)
    w = 0.45
    corners = (
        (x0, y0, -1, -1),
        (x1, y0, 1, -1),
        (x0, y1, -1, 1),
        (x1, y1, 1, 1),
    )
    for cx, cy, sx, sy in corners:
        page.draw_line((cx + sx * offset, cy), (cx + sx * (offset + mark_len), cy), color=color, width=w)
        page.draw_line((cx, cy + sy * offset), (cx, cy + sy * (offset + mark_len)), color=color, width=w)


def _export_vdp_pdfs(
    png_paths: list[Path],
    template: str,
    out_root: Path,
    *,
    impose_a4: bool,
    palette_name: str,
) -> tuple[Path, Path | None]:
    """用 PyMuPDF 写出逐张物理毫米 PDF 与 A4 N-up 印刷拼版 PDF（含裁切线与页眉批号）。"""
    from _common import import_pymupdf

    pymupdf = import_pymupdf()
    mm_to_pt = 72.0 / 25.4
    spec = _VDP_SPECS[template]
    card_w_mm, card_h_mm = spec["mm"]
    card_w_pt = card_w_mm * mm_to_pt
    card_h_pt = card_h_mm * mm_to_pt

    # 1. 逐张物理尺寸 PDF
    cards_pdf = out_root / "vdp_cards.pdf"
    doc_cards = pymupdf.open()
    try:
        for p in png_paths:
            pg = doc_cards.new_page(width=card_w_pt, height=card_h_pt)
            pg.insert_image(pymupdf.Rect(0, 0, card_w_pt, card_h_pt), filename=str(p))
        doc_cards.save(str(cards_pdf))
    finally:
        doc_cards.close()

    if not impose_a4:
        return cards_pdf, None

    # 2. A4 N-up 拼版印刷大版 PDF
    imposed_pdf = out_root / "vdp_imposed_a4.pdf"
    a4_w_mm, a4_h_mm = spec["a4_mm"]
    a4_w_pt = a4_w_mm * mm_to_pt
    a4_h_pt = a4_h_mm * mm_to_pt
    cols, rows = spec["layout"]
    per_sheet = cols * rows

    header_h_mm = 10.0
    margin_x_mm = 10.0
    margin_bottom_mm = 10.0
    gap_x_mm = 10.0 if cols > 1 else 0.0
    gap_y_mm = 10.0 if rows > 1 else 0.0

    avail_w_mm = a4_w_mm - 2.0 * margin_x_mm - gap_x_mm * (cols - 1)
    avail_h_mm = a4_h_mm - header_h_mm - margin_bottom_mm - gap_y_mm * (rows - 1)
    fit_scale = min(1.0, avail_w_mm / (cols * card_w_mm), avail_h_mm / (rows * card_h_mm))
    slot_w_mm = card_w_mm * fit_scale
    slot_h_mm = card_h_mm * fit_scale

    total_grid_w = cols * slot_w_mm + (cols - 1) * gap_x_mm
    total_grid_h = rows * slot_h_mm + (rows - 1) * gap_y_mm
    start_x_mm = (a4_w_mm - total_grid_w) * 0.5
    start_y_mm = header_h_mm + (a4_h_mm - header_h_mm - margin_bottom_mm - total_grid_h) * 0.5

    doc_imp = pymupdf.open()
    try:
        total_sheets = max(1, (len(png_paths) + per_sheet - 1) // per_sheet)
        for sheet_idx in range(total_sheets):
            pg = doc_imp.new_page(width=a4_w_pt, height=a4_h_pt)
            header_text = (
                f"VDP IMPOSE A4 | TPL: {template} | PALETTE: {palette_name} | "
                f"SHEET {sheet_idx + 1}/{total_sheets} | {per_sheet}-UP ({len(png_paths)} ITEMS)"
            )
            pg.insert_text(
                (margin_x_mm * mm_to_pt, 6.8 * mm_to_pt),
                header_text,
                fontsize=7.5,
                color=(0.30, 0.30, 0.34),
            )
            batch_slice = png_paths[sheet_idx * per_sheet : (sheet_idx + 1) * per_sheet]
            for local_i, p in enumerate(batch_slice):
                r_i = local_i // cols
                c_i = local_i % cols
                x0_pt = (start_x_mm + c_i * (slot_w_mm + gap_x_mm)) * mm_to_pt
                y0_pt = (start_y_mm + r_i * (slot_h_mm + gap_y_mm)) * mm_to_pt
                x1_pt = x0_pt + slot_w_mm * mm_to_pt
                y1_pt = y0_pt + slot_h_mm * mm_to_pt
                pg.insert_image(pymupdf.Rect(x0_pt, y0_pt, x1_pt, y1_pt), filename=str(p))
                _draw_crop_marks_on_page(pg, x0_pt, y0_pt, x1_pt, y1_pt, mark_len=3.0 * mm_to_pt, offset=1.2 * mm_to_pt)
        doc_imp.save(str(imposed_pdf))
    finally:
        doc_imp.close()

    return cards_pdf, imposed_pdf


def build_vdp_batch(
    out_dir: str | Path,
    *,
    template: str = "conference-badge",
    data_path: str | Path | None = None,
    records: list[dict[str, Any]] | None = None,
    palette_name: str = "celadon-craft",
    brand_name: str = "青瓷工坊",
    event_title: str = "2026 东方视觉与开源设计峰会",
    impose_a4: bool = True,
) -> dict[str, Any]:
    """CSV/JSON 数据合并批量印前引擎：单浏览器上下文批量渲染卡片 PNG、物理毫米 PDF 与 A4 N-up 拼版 PDF。"""
    from _common import open_browser

    tpl_key = str(template or "conference-badge").strip().lower()
    if tpl_key not in VDP_TEMPLATES:
        raise ValueError(f"未知 VDP 模板 {template!r}，可选：{', '.join(VDP_TEMPLATES)}")

    pal_key = str(palette_name or "celadon-craft").strip().lower()
    if pal_key not in palette.ALL_PALETTES:
        pal_key = "celadon-craft"
    theme, _, _ = resolve_poster_theme(palette_name=pal_key)

    loaded_records = _load_vdp_records(tpl_key, data_path=data_path, records=records)
    out_root = Path(out_dir)
    items_dir = out_root / "items"
    items_dir.mkdir(parents=True, exist_ok=True)

    spec = _VDP_SPECS[tpl_key]
    vw, vh = spec["px"]

    rendered_items: list[dict[str, Any]] = []
    png_paths: list[Path] = []

    with open_browser() as browser:
        context = browser.new_context(viewport={"width": vw, "height": vh}, device_scale_factor=1, offline=True)
        page = context.new_page()
        try:
            for idx, rec in enumerate(loaded_records, start=1):
                html_str, rec_id = _render_vdp_card_html(
                    tpl_key,
                    rec,
                    idx,
                    theme=theme,
                    brand_name=brand_name,
                    event_title=event_title,
                )
                safe_id = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fff]+", "_", rec_id).strip("_") or f"item_{idx:02d}"
                png_path = items_dir / f"{idx:02d}_{safe_id}.png"
                page.set_content(html_str, wait_until="load")
                page.evaluate("() => document.fonts ? document.fonts.ready : true")
                page.screenshot(
                    path=str(png_path),
                    type="png",
                    clip={"x": 0, "y": 0, "width": vw, "height": vh},
                )
                png_paths.append(png_path)
                rendered_items.append(
                    {
                        "index": idx,
                        "id": rec_id,
                        "png": str(png_path.resolve()),
                        "record": rec,
                    }
                )
        finally:
            page.close()
            context.close()

    cards_pdf, imposed_pdf = _export_vdp_pdfs(
        png_paths,
        tpl_key,
        out_root,
        impose_a4=bool(impose_a4),
        palette_name=pal_key,
    )

    manifest_path = out_root / "vdp_manifest.json"
    result: dict[str, Any] = {
        "ok": True,
        "template": tpl_key,
        "palette": pal_key,
        "brand_name": brand_name,
        "event_title": event_title,
        "count": len(rendered_items),
        "card_mm": list(spec["mm"]),
        "render_px": [vw, vh],
        "cards_pdf": str(cards_pdf.resolve()),
        "imposed_a4_pdf": str(imposed_pdf.resolve()) if imposed_pdf is not None else None,
        "manifest": str(manifest_path.resolve()),
        "items": rendered_items,
    }
    manifest_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return result
