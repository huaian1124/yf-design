"""W3C DTCG 2025.10 Resolver Module (pure stdlib + repo helpers).

Implements the W3C Design Tokens Community Group 2025.10 Resolver Module:
  - Schema: https://www.designtokens.org/schemas/2025.10/resolver.json
  - Supports `sets`, `modifiers`, and `resolutionOrder` with last-wins deep merge
  - Supports JSON Pointer references (`#/sets/<name>`, `#/modifiers/<name>`)
  - Supports inline set/modifier objects and external `{"$ref": "path"}` files
    with strict path-traversal protection against escaping `base_dir`.
  - Exports multi-brand `design-system.resolver.json` manifests.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

from _common import read_json, write_json

RESOLVER_SCHEMA_URL = "https://www.designtokens.org/schemas/2025.10/resolver.json"


def is_dtcg_resolver_doc(doc: Any) -> bool:
    """Return True if *doc* looks like a W3C DTCG 2025.10 Resolver document."""
    return (
        isinstance(doc, dict)
        and isinstance(doc.get("resolutionOrder"), list)
        and ("sets" in doc or "modifiers" in doc)
    )


def _is_token_leaf(node: Any) -> bool:
    return isinstance(node, dict) and "$value" in node


def _deep_merge_tokens(dst: dict[str, Any], src: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge *src* token tree into *dst* in-place with last-wins semantics."""
    for key, val in src.items():
        if key in dst and isinstance(dst[key], dict) and isinstance(val, dict):
            if _is_token_leaf(dst[key]) or _is_token_leaf(val):
                dst[key] = copy.deepcopy(val)
            else:
                _deep_merge_tokens(dst[key], val)
        else:
            dst[key] = copy.deepcopy(val)
    return dst


def _resolve_json_pointer(doc: dict[str, Any], pointer: str) -> tuple[Any, str]:
    """Resolve an internal JSON Pointer like `#/sets/core` or `#/modifiers/theme`."""
    if not pointer.startswith("#/"):
        raise ValueError(f"Unsupported JSON Pointer reference: {pointer!r}")
    parts = [p.replace("~1", "/").replace("~0", "~") for p in pointer[2:].split("/")]
    cur: Any = doc
    for part in parts:
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            raise ValueError(f"Unresolvable JSON Pointer {pointer!r} (missing segment {part!r})")
    inferred_kind = ""
    if len(parts) >= 2:
        if parts[0] == "sets":
            inferred_kind = "set"
        elif parts[0] == "modifiers":
            inferred_kind = "modifier"
    return cur, inferred_kind


def _safe_resolve_file_ref(ref_str: str, *, anchor_dir: Path, root_dir: Path) -> Path:
    """Resolve a file `$ref` relative to *anchor_dir* and reject escapes outside *root_dir*."""
    raw = str(ref_str or "").strip()
    if not raw:
        raise ValueError("Empty $ref path in DTCG resolver.")
    candidate_raw = Path(raw)
    resolved = (candidate_raw if candidate_raw.is_absolute() else (anchor_dir / candidate_raw)).resolve()
    try:
        resolved.relative_to(root_dir)
    except ValueError as exc:
        raise ValueError(
            f"Path traversal blocked: $ref {raw!r} resolves to {resolved}, outside base_dir {root_dir}"
        ) from exc
    if not resolved.is_file():
        raise FileNotFoundError(f"Referenced token file not found: {resolved}")
    return resolved


def resolve_dtcg_resolver(
    resolver_path: Path | str,
    *,
    contexts: dict[str, str] | None = None,
    base_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Resolve a W3C DTCG 2025.10 `.resolver.json` document into a merged token tree."""
    rpath = Path(resolver_path).resolve()
    if not rpath.is_file():
        raise FileNotFoundError(f"Resolver file not found: {rpath}")

    doc = read_json(rpath)
    if not is_dtcg_resolver_doc(doc):
        raise ValueError(f"Invalid W3C DTCG 2025.10 resolver document: {rpath}")

    root_dir = Path(base_dir).resolve() if base_dir is not None else rpath.parent.resolve()
    anchor_dir = rpath.parent.resolve()
    req_contexts = dict(contexts or {})

    merged_tokens: dict[str, Any] = {}
    resolved_contexts: dict[str, str] = {}
    applied_sources: list[str] = []

    def _apply_sources(sources: Any, label: str) -> None:
        if not isinstance(sources, list):
            raise ValueError(f"Resolver sources for {label!r} must be a list.")
        for idx, src in enumerate(sources):
            if not isinstance(src, dict):
                raise ValueError(f"Resolver source #{idx} in {label!r} must be an object.")
            if "$ref" in src:
                ref_val = str(src["$ref"])
                if ref_val.startswith("#/"):
                    target, _ = _resolve_json_pointer(doc, ref_val)
                    if not isinstance(target, dict):
                        raise ValueError(f"Referenced source {ref_val!r} must be a JSON object.")
                    _deep_merge_tokens(merged_tokens, target)
                    applied_sources.append(ref_val)
                else:
                    target_path = _safe_resolve_file_ref(ref_val, anchor_dir=anchor_dir, root_dir=root_dir)
                    payload = read_json(target_path)
                    if not isinstance(payload, dict):
                        raise ValueError(f"Token source file must contain a JSON object: {target_path}")
                    _deep_merge_tokens(merged_tokens, payload)
                    try:
                        rel_label = target_path.relative_to(root_dir).as_posix()
                    except ValueError:
                        rel_label = target_path.name
                    applied_sources.append(rel_label)
            else:
                _deep_merge_tokens(merged_tokens, src)
                applied_sources.append(f"inline:{label}[{idx}]")

    for order_idx, item in enumerate(doc["resolutionOrder"]):
        if not isinstance(item, dict):
            raise ValueError(f"resolutionOrder[{order_idx}] must be a JSON object.")

        if "$ref" in item:
            pointer = str(item["$ref"])
            target, inferred_kind = _resolve_json_pointer(doc, pointer)
            if not isinstance(target, dict):
                raise ValueError(f"resolutionOrder[{order_idx}] pointer {pointer!r} must resolve to an object.")
            entry_type = str(target.get("type") or inferred_kind).strip().lower()
            entry_name = str(target.get("name") or pointer.rsplit("/", 1)[-1]).strip()
            entry_obj = target
        else:
            entry_type = str(item.get("type") or "").strip().lower()
            entry_name = str(item.get("name") or f"entry_{order_idx}").strip()
            entry_obj = item

        if entry_type == "set":
            _apply_sources(entry_obj.get("sources") or [], f"set:{entry_name}")
        elif entry_type == "modifier":
            mod_contexts = entry_obj.get("contexts")
            if not isinstance(mod_contexts, dict) or not mod_contexts:
                raise ValueError(f"Modifier {entry_name!r} must define a non-empty 'contexts' object.")
            if entry_name in req_contexts:
                chosen = str(req_contexts[entry_name])
                if chosen not in mod_contexts:
                    available = ", ".join(sorted(mod_contexts.keys()))
                    raise ValueError(
                        f"Unknown context {chosen!r} for modifier {entry_name!r}. Available: {available}"
                    )
            else:
                default_ctx = entry_obj.get("default")
                if isinstance(default_ctx, str) and default_ctx in mod_contexts:
                    chosen = default_ctx
                else:
                    chosen = next(iter(mod_contexts.keys()))
            resolved_contexts[entry_name] = chosen
            _apply_sources(mod_contexts[chosen], f"modifier:{entry_name}={chosen}")
        else:
            raise ValueError(
                f"Unsupported resolutionOrder entry type {entry_type!r} at index {order_idx}."
            )

    return {
        "ok": True,
        "schema": str(doc.get("$schema") or RESOLVER_SCHEMA_URL),
        "resolved_contexts": resolved_contexts,
        "applied_sources": applied_sources,
        "tokens": merged_tokens,
    }


def export_multi_brand_resolver(
    out_dir: Path | str,
    brand_token_files: dict[str, dict[str, str]],
    *,
    core_file: str,
    default_brand: str,
    dark_surface_file: str | None = None,
) -> Path:
    """Write a W3C DTCG 2025.10 `design-system.resolver.json` for a multi-brand matrix."""
    target_dir = Path(out_dir).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)

    if not brand_token_files:
        raise ValueError("brand_token_files must not be empty.")
    if default_brand not in brand_token_files:
        default_brand = next(iter(brand_token_files.keys()))

    default_modes = brand_token_files[default_brand]
    brand_contexts: dict[str, list[dict[str, Any]]] = {}
    variant_contexts: dict[str, list[dict[str, Any]]] = {"auto": [{}]}
    for bid, modes in brand_token_files.items():
        light_ref = modes.get("light")
        dark_ref = modes.get("dark")
        primary_ref = light_ref or dark_ref or next((v for v in modes.values() if v), None)
        if not primary_ref:
            raise ValueError(f"Brand {bid!r} has no token source files.")
        brand_contexts[bid] = [{"$ref": primary_ref}]
        if light_ref:
            variant_contexts[f"{bid}-light"] = [{"$ref": light_ref}]
        if dark_ref:
            variant_contexts[f"{bid}-dark"] = [{"$ref": dark_ref}]

    dark_ref_target = dark_surface_file or default_modes.get("dark")
    theme_contexts: dict[str, list[dict[str, Any]]] = {
        "light": [{"$extensions": {"yf-design": {"theme": "light"}}}],
        "dark": (
            [{"$ref": dark_ref_target}]
            if dark_ref_target
            else [{"$extensions": {"yf-design": {"theme": "dark"}}}]
        ),
    }

    resolver_doc: dict[str, Any] = {
        "$schema": RESOLVER_SCHEMA_URL,
        "version": "2025.10",
        "name": "yf-design Multi-Brand Design System Resolver",
        "sets": {
            "core": {
                "sources": [{"$ref": core_file}],
            }
        },
        "modifiers": {
            "brand": {
                "default": default_brand,
                "contexts": brand_contexts,
            },
            "theme": {
                "default": "light",
                "contexts": theme_contexts,
            },
            "variant": {
                "default": "auto",
                "contexts": variant_contexts,
            },
        },
        "resolutionOrder": [
            {"$ref": "#/sets/core"},
            {"$ref": "#/modifiers/brand"},
            {"$ref": "#/modifiers/theme"},
            {"$ref": "#/modifiers/variant"},
        ],
    }

    resolver_path = target_dir / "design-system.resolver.json"
    write_json(resolver_path, resolver_doc)
    return resolver_path
