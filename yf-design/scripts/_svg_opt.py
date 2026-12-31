#!/usr/bin/env python3
"""SVGO-grade pure-Python zero-dependency SVG optimizer (MIT, stdlib only).

Removes XML comments, editor metadata (Inkscape/Sodipodi/Adobe), empty
unreferenced containers, redundant default attributes, and excessive float
precision while preserving accessibility attributes/elements, ``url(#id)`` /
``href="#id"`` references, and ``<defs>`` children.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any
import xml.etree.ElementTree as ET

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

ET.register_namespace("", SVG_NS)
ET.register_namespace("xlink", XLINK_NS)

_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_URL_REF_RE = re.compile(r"url\(\s*['\"]?#([^)'\"\s]+)['\"]?\s*\)")
_NUM_RE = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?")
_WS_RE = re.compile(r"\s+")
_STYLE_SEP_RE = re.compile(r"\s*;\s*")
_STYLE_KV_RE = re.compile(r"\s*:\s*")

_EDITOR_NS_KEYWORDS = ("inkscape", "sodipodi", "adobe.com", "rdf", "purl.org/dc", "creativecommons.org")

_DEFS_PROTECTED_TAGS = frozenset({
    "lineargradient",
    "radialgradient",
    "clippath",
    "mask",
    "marker",
    "filter",
    "pattern",
    "symbol",
    "style",
    "font",
})

_TEXT_PRESERVE_TAGS = frozenset({
    "text",
    "tspan",
    "textpath",
    "style",
    "title",
    "desc",
    "script",
})

_NUMERIC_ATTRS = frozenset({
    "x", "y", "x1", "y1", "x2", "y2",
    "cx", "cy", "r", "rx", "ry", "dx", "dy",
    "fx", "fy", "fr",
    "width", "height",
    "stroke-width", "stroke-dashoffset", "stroke-miterlimit",
    "font-size", "letter-spacing", "word-spacing",
    "offset", "stdDeviation",
    "opacity", "fill-opacity", "stroke-opacity", "stop-opacity",
})

_COMPOUND_ATTRS = frozenset({
    "d", "points", "transform", "viewBox",
    "stroke-dasharray", "gradientTransform", "patternTransform",
})

_ALWAYS_DEFAULT_ATTRS = {
    "opacity": lambda v: _is_unit_float(v),
    "version": lambda v: v.strip() == "1.1",
}

_INHERITABLE_DEFAULT_ATTRS = {
    "fill-opacity": lambda v: _is_unit_float(v),
    "stroke-opacity": lambda v: _is_unit_float(v),
    "stroke-dasharray": lambda v: v.strip().lower() == "none",
    "fill-rule": lambda v: v.strip().lower() == "nonzero",
}


def _split_tag(tag: str) -> tuple[str, str]:
    if tag.startswith("{") and "}" in tag:
        ns, local = tag[1:].split("}", 1)
        return ns, local
    return "", tag


def _is_editor_ns(ns: str) -> bool:
    if not ns:
        return False
    low = ns.lower()
    return any(kw in low for kw in _EDITOR_NS_KEYWORDS)


def _is_unit_float(val: str) -> bool:
    try:
        return float(val.strip()) == 1.0
    except ValueError:
        return False


def _format_number(token: str, precision: int) -> tuple[str, bool]:
    # Never alter scientific notation or plain integers.
    if "e" in token or "E" in token or "." not in token:
        return token, False
    try:
        num = float(token)
    except ValueError:
        return token, False

    if precision <= 0:
        rounded = round(num)
        out = str(int(rounded)) if rounded != 0 else "0"
    else:
        fmt = f"{num:.{precision}f}"
        if "." in fmt:
            fmt = fmt.rstrip("0").rstrip(".")
        if fmt in ("-0", "+0", ""):
            fmt = "0"
        out = fmt

    return out, (out != token)


def _round_value_string(value: str, precision: int, *, collapse_ws: bool = False) -> tuple[str, int]:
    pieces: list[str] = []
    pos = 0
    rounded_count = 0
    last_was_num = False

    for match in _NUM_RE.finditer(value):
        gap = value[pos:match.start()]
        if collapse_ws:
            gap = _WS_RE.sub(" ", gap)
        tok = match.group(0)
        new_tok, changed = _format_number(tok, precision)
        if changed:
            rounded_count += 1

        if (
            not gap
            and last_was_num
            and new_tok
            and (new_tok[0].isdigit() or new_tok[0] == ".")
            and pieces
            and (pieces[-1][-1].isdigit() or pieces[-1][-1] == ".")
        ):
            pieces.append(" ")
        elif gap:
            pieces.append(gap)

        pieces.append(new_tok)
        pos = match.end()
        last_was_num = True

    tail = value[pos:]
    if collapse_ws:
        tail = _WS_RE.sub(" ", tail)
    pieces.append(tail)

    result = "".join(pieces)
    if collapse_ws:
        result = result.strip()
    return result, rounded_count


def _collect_referenced_ids(root: ET.Element, *, preserve_a11y: bool) -> set[str]:
    refs: set[str] = set()
    for elem in root.iter():
        for attr_name, attr_val in elem.attrib.items():
            if not attr_val:
                continue
            for m in _URL_REF_RE.finditer(attr_val):
                refs.add(m.group(1))
            _, local = _split_tag(attr_name)
            if local == "href" and attr_val.startswith("#") and len(attr_val) > 1:
                refs.add(attr_val[1:].strip())
            if preserve_a11y and local in ("aria-labelledby", "aria-describedby"):
                for ref_id in attr_val.split():
                    if ref_id:
                        refs.add(ref_id)
    return refs


def _minify_style(style_val: str) -> str:
    parts: list[str] = []
    for chunk in _STYLE_SEP_RE.split(style_val.strip()):
        if not chunk or ":" not in chunk:
            continue
        k, v = _STYLE_KV_RE.split(chunk, maxsplit=1)
        if k and v:
            parts.append(f"{k}:{v}")
    return ";".join(parts)


def _strip_editor_nodes_and_attrs(
    elem: ET.Element,
    *,
    strip_metadata: bool,
    preserve_a11y: bool,
) -> int:
    removed = 0

    for attr_name in list(elem.attrib.keys()):
        ns, local = _split_tag(attr_name)
        if strip_metadata and _is_editor_ns(ns):
            del elem.attrib[attr_name]
            continue
        if not preserve_a11y and (local == "role" or local.startswith("aria-")):
            del elem.attrib[attr_name]

    for child in list(elem):
        cns, clocal = _split_tag(child.tag)
        clocal_low = clocal.lower()
        drop = False
        if strip_metadata and (clocal_low in ("metadata", "namedview") or _is_editor_ns(cns)):
            drop = True
        elif not preserve_a11y and clocal_low == "title":
            drop = True
        if drop:
            removed += sum(1 for _ in child.iter())
            elem.remove(child)
        else:
            removed += _strip_editor_nodes_and_attrs(
                child,
                strip_metadata=strip_metadata,
                preserve_a11y=preserve_a11y,
            )
    return removed


def _clean_attrs_and_round(
    elem: ET.Element,
    *,
    precision: int,
    preserve_ids: bool,
    referenced_ids: set[str],
    in_defs: bool,
    inherited: dict[str, str],
) -> int:
    rounded = 0
    _, local_tag = _split_tag(elem.tag)
    local_tag_low = local_tag.lower()
    now_in_defs = in_defs or local_tag_low == "defs" or local_tag_low in _DEFS_PROTECTED_TAGS

    for attr_name in list(elem.attrib.keys()):
        ns, local = _split_tag(attr_name)
        val = elem.attrib[attr_name]

        if local == "id" and not preserve_ids:
            if val not in referenced_ids and not now_in_defs:
                del elem.attrib[attr_name]
                continue

        if not ns and local in _ALWAYS_DEFAULT_ATTRS:
            if _ALWAYS_DEFAULT_ATTRS[local](val):
                del elem.attrib[attr_name]
                continue

        if not ns and local in _INHERITABLE_DEFAULT_ATTRS:
            if _INHERITABLE_DEFAULT_ATTRS[local](val) and local not in inherited:
                del elem.attrib[attr_name]
                continue

        if not ns and local == "style":
            elem.attrib[attr_name] = _minify_style(val)
            continue

        if not ns and local in _NUMERIC_ATTRS:
            new_val, n = _round_value_string(val.strip(), precision, collapse_ws=True)
            elem.attrib[attr_name] = new_val
            rounded += n
        elif not ns and local in _COMPOUND_ATTRS:
            new_val, n = _round_value_string(val, precision, collapse_ws=True)
            elem.attrib[attr_name] = new_val
            rounded += n

    next_inherited = dict(inherited)
    for key in _INHERITABLE_DEFAULT_ATTRS:
        if key in elem.attrib:
            next_inherited[key] = elem.attrib[key]

    for child in elem:
        rounded += _clean_attrs_and_round(
            child,
            precision=precision,
            preserve_ids=preserve_ids,
            referenced_ids=referenced_ids,
            in_defs=now_in_defs,
            inherited=next_inherited,
        )
    return rounded


def _prune_and_collapse(
    elem: ET.Element,
    *,
    collapse_groups: bool,
    referenced_ids: set[str],
    preserve_text: bool = False,
) -> int:
    removed = 0
    _, local = _split_tag(elem.tag)
    local_low = local.lower()
    in_text = preserve_text or local_low in _TEXT_PRESERVE_TAGS

    if not in_text:
        if elem.text is not None and not elem.text.strip():
            elem.text = None
        for child in elem:
            if child.tail is not None and not child.tail.strip():
                child.tail = None

    idx = 0
    while idx < len(elem):
        child = elem[idx]
        removed += _prune_and_collapse(
            child,
            collapse_groups=collapse_groups,
            referenced_ids=referenced_ids,
            preserve_text=in_text,
        )
        _, clocal = _split_tag(child.tag)
        clocal_low = clocal.lower()
        cid = child.attrib.get("id", "")
        is_ref = bool(cid and cid in referenced_ids)

        # Remove empty unreferenced <g> / <defs>
        if clocal_low in ("g", "defs") and len(child) == 0 and not (child.text and child.text.strip()) and not is_ref:
            elem.remove(child)
            removed += 1
            continue

        # Collapse unattributed, unreferenced <g> wrapper into parent
        if collapse_groups and clocal_low == "g" and not child.attrib and not is_ref and len(child) > 0:
            elem.remove(child)
            for offset, grandchild in enumerate(list(child)):
                elem.insert(idx + offset, grandchild)
            removed += 1
            continue

        idx += 1

    return removed


def optimize_svg_string(
    svg_text: str,
    *,
    precision: int = 2,
    strip_metadata: bool = True,
    collapse_groups: bool = True,
    remove_comments: bool = True,
    preserve_ids: bool = False,
    preserve_a11y: bool = True,
) -> tuple[str, dict[str, Any]]:
    """Optimize an SVG string using Python stdlib only.

    Returns ``(optimized_svg, stats)`` where ``stats`` contains byte counts,
    reduction percentage, removed node count, rounded number count, and
    ``xml_valid``.
    """
    if not isinstance(svg_text, str) or not svg_text.strip():
        raise ValueError("svg_text must be a non-empty string")
    if precision < 0:
        raise ValueError("precision must be >= 0")

    original_bytes = len(svg_text.encode("utf-8"))
    comment_count = len(_COMMENT_RE.findall(svg_text))

    if remove_comments:
        root = ET.fromstring(svg_text)
        removed_nodes = comment_count
    else:
        parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
        root = ET.fromstring(svg_text, parser=parser)
        removed_nodes = 0

    removed_nodes += _strip_editor_nodes_and_attrs(
        root,
        strip_metadata=strip_metadata,
        preserve_a11y=preserve_a11y,
    )

    referenced_ids = _collect_referenced_ids(root, preserve_a11y=preserve_a11y)

    rounded_numbers = _clean_attrs_and_round(
        root,
        precision=precision,
        preserve_ids=preserve_ids,
        referenced_ids=referenced_ids,
        in_defs=False,
        inherited={},
    )

    removed_nodes += _prune_and_collapse(
        root,
        collapse_groups=collapse_groups,
        referenced_ids=referenced_ids,
    )

    out_svg = ET.tostring(root, encoding="unicode", short_empty_elements=True)
    # Strict XML round-trip validation
    ET.fromstring(out_svg)

    optimized_bytes = len(out_svg.encode("utf-8"))
    saved_bytes = original_bytes - optimized_bytes
    reduction_pct = round((saved_bytes / original_bytes) * 100.0, 2) if original_bytes > 0 else 0.0

    stats: dict[str, Any] = {
        "original_bytes": original_bytes,
        "optimized_bytes": optimized_bytes,
        "saved_bytes": saved_bytes,
        "reduction_pct": reduction_pct,
        "removed_nodes": removed_nodes,
        "rounded_numbers": rounded_numbers,
        "xml_valid": True,
    }
    return out_svg, stats


def optimize_svg_file(
    src: str | Path,
    out: str | Path | None = None,
    **kwargs: Any,
) -> dict[str, Any]:
    """Optimize an SVG file on disk and return stats dict."""
    src_path = Path(src)
    out_path = Path(out) if out is not None else src_path
    svg_text = src_path.read_text(encoding="utf-8")
    opt_svg, stats = optimize_svg_string(svg_text, **kwargs)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(opt_svg, encoding="utf-8")
    result = dict(stats)
    result["input"] = str(src_path)
    result["output"] = str(out_path)
    return result


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Zero-dependency pure-Python SVG optimizer (MIT, stdlib only)."
    )
    parser.add_argument("input", help="Input SVG file path")
    parser.add_argument("--out", "-o", default=None, help="Output SVG path (defaults to overwriting input)")
    parser.add_argument("--precision", type=int, default=2, help="Decimal places for float rounding (default: 2)")
    parser.add_argument("--no-strip-metadata", action="store_true", help="Keep editor metadata elements/attrs")
    parser.add_argument("--no-collapse-groups", action="store_true", help="Do not collapse unattributed <g> wrappers")
    parser.add_argument("--no-remove-comments", action="store_true", help="Keep XML comments")
    parser.add_argument("--preserve-ids", action="store_true", help="Keep unreferenced id attributes")
    parser.add_argument("--no-preserve-a11y", action="store_true", help="Do not explicitly preserve role/aria-*/title")
    parser.add_argument("--json", action="store_true", help="Print optimization stats as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        stats = optimize_svg_file(
            args.input,
            out=args.out,
            precision=args.precision,
            strip_metadata=not args.no_strip_metadata,
            collapse_groups=not args.no_collapse_groups,
            remove_comments=not args.no_remove_comments,
            preserve_ids=args.preserve_ids,
            preserve_a11y=not args.no_preserve_a11y,
        )
    except Exception as exc:  # pragma: no cover - CLI error path
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(stats, ensure_ascii=False))
    else:
        print(
            f"{stats['input']} -> {stats['output']} | "
            f"{stats['original_bytes']}B -> {stats['optimized_bytes']}B "
            f"(-{stats['reduction_pct']}%, removed={stats['removed_nodes']}, "
            f"rounded={stats['rounded_numbers']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
