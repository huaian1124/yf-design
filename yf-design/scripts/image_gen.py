"""统一 AI 生图、Logo、CIP 样机与 SVG 图标生成工具（支持提示词包模式与 Gemini API 模式）。"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from palette import build_poster_palette, resolve_theme


def build_prompt_spec(
    *,
    mode: str,
    prompt: str,
    brand: str | None = None,
    style: str = "minimalist",
    aspect: str = "1:1",
    palette_name: str | None = None,
    theme_path: Path | None = None,
    no_text: bool = True,
    safe_zone: str = "留出标题叠加低细节安全区，无水印",
) -> dict[str, Any]:
    """按 yf-design 反 AI 味与构图裁切纪律组装高保真生图提示词包。"""
    theme = resolve_theme(palette_name=palette_name, theme_path=theme_path)
    color_clause = ""
    if theme:
        color_clause = (
            f"配色锚点：背景 {theme['bg']}，主墨色 {theme['ink']}，点缀色 {theme['accent']}（严禁 Tailwind 默认蓝灰与廉价紫蓝科技渐变）。"
        )
    if mode == "logo":
        full_prompt = (
            f"Clean vector-style brand logo mark for '{brand or 'Brand'}', style: {style}. "
            f"Concept: {prompt}. Pure solid white background (#FFFFFF), centered with generous 20% margin, "
            f"sharp geometric silhouette, scalable down to 24px favicon, no mockups, no drop shadows, no watermarks. {color_clause}"
        )
    elif mode == "cip":
        full_prompt = (
            f"Photorealistic corporate identity mockup for '{brand or 'Brand'}': {prompt}. "
            f"Style: {style}, natural soft studio lighting, realistic paper/material grain, clean composition, "
            f"no random garbled text, no watermarks. {color_clause}"
        )
    elif mode == "icon":
        full_prompt = (
            f"Design a single clean SVG icon (viewBox='0 0 24 24', 2px optical stroke, crisp geometry) for: {prompt}. "
            f"Style: {style}. Output ONLY valid standalone <svg>...</svg> markup with no markdown fences."
        )
    else:
        text_guard = "严格无文字、无水印、无边框、无签名；" if no_text else ""
        full_prompt = (
            f"{prompt}。风格：{style}；画幅比例：{aspect}；{text_guard}{safe_zone}。{color_clause}"
        ).strip()

    return {
        "mode": mode,
        "brand": brand,
        "style": style,
        "aspect": aspect,
        "no_text": no_text,
        "palette": {k: theme[k] for k in ("bg", "ink", "accent", "polarity")} if theme else None,
        "prompt": full_prompt,
    }


def _generate_via_gemini(spec: dict[str, Any], out_path: Path, model: str | None = None) -> Path:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError("未检测到 GEMINI_API_KEY / GOOGLE_API_KEY 环境变量；请使用 --brief-only 生成提示词包后交由工作台生图工具执行，或配置 API Key。")
    try:
        from google import genai  # type: ignore
        from google.genai import types  # type: ignore
    except ImportError as exc:
        raise RuntimeError("缺少 google-genai 依赖，请先运行 setup_runtime.py --mode ai 安装。") from exc

    client = genai.Client(api_key=api_key)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if spec["mode"] == "icon":
        chosen_model = model or "gemini-2.5-pro"
        resp = client.models.generate_content(model=chosen_model, contents=spec["prompt"])
        raw = (resp.text or "").strip()
        m = re.search(r"<svg[\s\S]*?</svg>", raw, re.IGNORECASE)
        if not m:
            raise RuntimeError("模型未返回有效 <svg> 片段。")
        out_path.write_text(m.group(0), encoding="utf-8")
        return out_path

    chosen_model = model or "gemini-2.5-flash-image"
    resp = client.models.generate_content(
        model=chosen_model,
        contents=spec["prompt"],
        config=types.GenerateContentConfig(response_modalities=["IMAGE"]),
    )
    for part in resp.candidates[0].content.parts:
        inline = getattr(part, "inline_data", None)
        if inline and getattr(inline, "data", None):
            out_path.write_bytes(inline.data)
            return out_path
    raise RuntimeError("Gemini API 未返回图像二进制数据。")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 统一 AI 生图 / Logo / CIP / SVG 图标生成工具")
    parser.add_argument("--mode", choices=("visual", "logo", "cip", "icon"), default="visual")
    parser.add_argument("--prompt", required=True, help="画面或图标核心描述")
    parser.add_argument("--brand", help="品牌名称（logo/cip 模式建议填写）")
    parser.add_argument("--style", default="editorial", help="视觉风格")
    parser.add_argument("--aspect", default="4:5", help="画幅比例，如 4:5 / 16:9 / 1:1")
    parser.add_argument("--palette", help="策展色板名")
    parser.add_argument("--theme", type=Path, help="外部 theme.json")
    parser.add_argument("--allow-text", action="store_true", help="允许画面包含文字（默认无字底图）")
    parser.add_argument("--safe-zone", default="为标题叠放预留低细节稳定底色安全区")
    parser.add_argument("--model", help="可选指定 Gemini 模型名")
    parser.add_argument("--out", type=Path, help="输出图片或 SVG 路径（不传或加 --brief-only 则仅输出提示词规范 JSON）")
    parser.add_argument("--brief-only", action="store_true", help="仅组装结构化提示词包，不调用远端 API")
    args = parser.parse_args(argv)

    spec = build_prompt_spec(
        mode=args.mode,
        prompt=args.prompt,
        brand=args.brand,
        style=args.style,
        aspect=args.aspect,
        palette_name=args.palette,
        theme_path=args.theme,
        no_text=not args.allow_text,
        safe_zone=args.safe_zone,
    )
    if args.brief_only or args.out is None:
        print(json.dumps(spec, ensure_ascii=False, indent=2))
        return 0
    try:
        saved = _generate_via_gemini(spec, args.out, model=args.model)
    except RuntimeError as exc:
        print(json.dumps({"ok": False, "error": str(exc), "brief": spec}, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({"ok": True, "output": str(saved), "brief": spec}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
