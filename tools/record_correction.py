"""yf-design Historical-Correction Stress Corpus Recorder CLI (stdlib only, MIT).

Subcommands:
  list     List entries from the stress corpus (optionally filtered by category).
  validate Validate corpus schema, uniqueness, categories, and optional AST test coverage.
  add      Atomically append a new correction entry (rejects duplicates; optional test scaffold).
"""
from __future__ import annotations

import argparse
import ast
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CORPUS = REPO_ROOT / "tests" / "stress_corpus.json"
DEFAULT_TEST_FILE = REPO_ROOT / "tests" / "test_stress_historical_corrections.py"

SCHEMA_VERSION = "1.0.0"
VALID_CATEGORIES: tuple[str, ...] = (
    "academic_math",
    "prereview_audit",
    "ui_a11y",
    "media_compliance",
    "perf_arch_runtime",
)
VALID_SEVERITIES: tuple[str, ...] = ("P0", "P1", "P2")
REQUIRED_FIELDS: tuple[str, ...] = (
    "id",
    "version",
    "category",
    "symptom",
    "root_cause",
    "fix_summary",
    "test_id",
    "severity",
)

_ID_RE = re.compile(r"^COR-\d{3,}$")
_VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
_TEST_ID_RE = re.compile(r"^test_[A-Za-z0-9_]+$")


def _normalize_version(raw: str) -> str:
    value = raw.strip()
    if value.startswith(("v", "V")):
        value = value[1:]
    return value


def _load_corpus(corpus_path: Path) -> dict[str, Any]:
    raw = corpus_path.read_text(encoding="utf-8")
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError(f"Corpus root must be a JSON object: {corpus_path}")
    return data


def _write_corpus_atomic(corpus_path: Path, data: dict[str, Any]) -> None:
    corpus_path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=".stress_corpus_",
        suffix=".tmp",
        dir=str(corpus_path.parent),
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(tmp_path, corpus_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _count_by_category(entries: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {cat: 0 for cat in VALID_CATEGORIES}
    for entry in entries:
        if isinstance(entry, dict):
            cat = entry.get("category")
            if isinstance(cat, str):
                counts[cat] = counts.get(cat, 0) + 1
    return counts


def _collect_ast_test_names(test_file: Path) -> set[str]:
    source = test_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(test_file))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name.startswith("test_"):
                found.add(node.name)
    return found


def _validate_entry_fields(entry: dict[str, Any], index: int) -> list[str]:
    errors: list[str] = []
    prefix = f"entries[{index}]"
    for field in REQUIRED_FIELDS:
        if field not in entry:
            errors.append(f"{prefix}: missing required field '{field}'")
            continue
        val = entry[field]
        if not isinstance(val, str) or not val.strip():
            errors.append(f"{prefix}: field '{field}' must be a non-empty string")

    entry_id = entry.get("id")
    if isinstance(entry_id, str) and entry_id.strip():
        if not _ID_RE.match(entry_id):
            errors.append(f"{prefix}: invalid id '{entry_id}' (expected COR-XXX)")
        prefix = entry_id

    version = entry.get("version")
    if isinstance(version, str) and version.strip() and not _VERSION_RE.match(version):
        errors.append(f"{prefix}: invalid version '{version}' (expected X.Y.Z)")

    category = entry.get("category")
    if isinstance(category, str) and category.strip() and category not in VALID_CATEGORIES:
        errors.append(
            f"{prefix}: invalid category '{category}' (expected one of {', '.join(VALID_CATEGORIES)})"
        )

    severity = entry.get("severity")
    if isinstance(severity, str) and severity.strip() and severity not in VALID_SEVERITIES:
        errors.append(
            f"{prefix}: invalid severity '{severity}' (expected one of {', '.join(VALID_SEVERITIES)})"
        )

    test_id = entry.get("test_id")
    if isinstance(test_id, str) and test_id.strip() and not _TEST_ID_RE.match(test_id):
        errors.append(f"{prefix}: invalid test_id '{test_id}' (expected test_<identifier>)")

    return errors


def validate_corpus_data(
    data: dict[str, Any],
    *,
    check_tests: bool = False,
    test_file: Path = DEFAULT_TEST_FILE,
) -> dict[str, Any]:
    errors: list[str] = []

    schema_version = data.get("schema_version")
    if not isinstance(schema_version, str) or not _VERSION_RE.match(schema_version):
        errors.append(
            f"Invalid or missing schema_version: {schema_version!r} (expected X.Y.Z)"
        )

    entries = data.get("entries")
    if not isinstance(entries, list):
        errors.append("Missing or non-list 'entries' field")
        return {
            "ok": False,
            "schema_version": schema_version,
            "total": 0,
            "categories": {},
            "errors": errors,
            "missing_tests": [],
        }

    seen_ids: set[str] = set()
    seen_test_ids: set[str] = set()
    dict_entries: list[dict[str, Any]] = []

    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"entries[{idx}]: entry must be a JSON object")
            continue
        dict_entries.append(entry)
        errors.extend(_validate_entry_fields(entry, idx))

        entry_id = entry.get("id")
        if isinstance(entry_id, str) and entry_id.strip():
            if entry_id in seen_ids:
                errors.append(f"Duplicate id: {entry_id}")
            seen_ids.add(entry_id)

        test_id = entry.get("test_id")
        if isinstance(test_id, str) and test_id.strip():
            if test_id in seen_test_ids:
                errors.append(f"Duplicate test_id: {test_id}")
            seen_test_ids.add(test_id)

    missing_tests: list[str] = []
    if check_tests:
        if not test_file.is_file():
            errors.append(f"Test file not found for --check-tests: {test_file}")
        else:
            try:
                defined_tests = _collect_ast_test_names(test_file)
            except (OSError, SyntaxError) as exc:
                errors.append(f"Failed to parse test file {test_file}: {exc}")
                defined_tests = set()
            for entry in dict_entries:
                tid = entry.get("test_id")
                if isinstance(tid, str) and tid.strip() and tid not in defined_tests:
                    missing_tests.append(tid)
                    errors.append(
                        f"{entry.get('id', '?')}: test_id '{tid}' not found in {test_file}"
                    )

    return {
        "ok": len(errors) == 0,
        "schema_version": schema_version,
        "total": len(entries),
        "categories": _count_by_category(dict_entries),
        "errors": errors,
        "missing_tests": missing_tests,
    }


def _scaffold_unittest_method(entry: dict[str, Any]) -> str:
    doc = f"{entry['id']} (v{entry['version']}, {entry['category']}, {entry['severity']}): {entry['symptom']}"
    return (
        f"    def {entry['test_id']}(self) -> None:\n"
        f'        """{doc}"""\n'
        f"        # Root cause: {entry['root_cause']}\n"
        f"        # Fix: {entry['fix_summary']}\n"
        f'        self.fail("TODO: implement regression stress test for {entry["id"]}")\n'
    )


def _cmd_list(args: argparse.Namespace) -> int:
    corpus_path = Path(args.corpus)
    try:
        data = _load_corpus(corpus_path)
    except (OSError, ValueError) as exc:
        print(f"Error loading corpus: {exc}", file=sys.stderr)
        return 1

    raw_entries = data.get("entries", [])
    if not isinstance(raw_entries, list):
        print("Error: corpus 'entries' field is not a list.", file=sys.stderr)
        return 1

    entries = [e for e in raw_entries if isinstance(e, dict)]
    if args.category:
        if args.category not in VALID_CATEGORIES:
            print(
                f"Invalid category '{args.category}'. Expected one of: {', '.join(VALID_CATEGORIES)}",
                file=sys.stderr,
            )
            return 1
        entries = [e for e in entries if e.get("category") == args.category]

    categories = _count_by_category(entries)
    result = {
        "ok": True,
        "schema_version": data.get("schema_version", SCHEMA_VERSION),
        "total": len(entries),
        "categories": categories,
        "entries": entries,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"Stress Corpus v{result['schema_version']} ({result['total']} entries)")
    for entry in entries:
        print(
            f"  {entry.get('id', '?'):<8} v{entry.get('version', '?'):<7} "
            f"[{entry.get('severity', '?')}] {entry.get('category', '?'):<18} "
            f"{entry.get('test_id', '?')}"
        )
    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    corpus_path = Path(args.corpus)
    try:
        data = _load_corpus(corpus_path)
    except (OSError, ValueError) as exc:
        err_result = {"ok": False, "errors": [str(exc)], "missing_tests": []}
        if args.json:
            print(json.dumps(err_result, ensure_ascii=False, indent=2))
        else:
            print(f"VALIDATION FAILED: {exc}", file=sys.stderr)
        return 1

    report = validate_corpus_data(
        data,
        check_tests=bool(args.check_tests),
        test_file=Path(args.test_file),
    )
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        status = "OK" if report["ok"] else "FAILED"
        print(
            f"Validation {status}: {report['total']} entries "
            f"(schema {report['schema_version']})"
        )
        for cat, count in report["categories"].items():
            print(f"  {cat}: {count}")
        for err in report["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)
    return 0 if report["ok"] else 1


def _cmd_add(args: argparse.Namespace) -> int:
    corpus_path = Path(args.corpus)
    try:
        data = _load_corpus(corpus_path)
    except (OSError, ValueError) as exc:
        if args.json:
            print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        else:
            print(f"Error loading corpus: {exc}", file=sys.stderr)
        return 1

    entries = data.get("entries")
    if not isinstance(entries, list):
        msg = "Corpus 'entries' field must be a list."
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False))
        else:
            print(f"Error: {msg}", file=sys.stderr)
        return 1

    entry: dict[str, Any] = {
        "id": args.id.strip(),
        "version": _normalize_version(args.version),
        "category": args.category.strip(),
        "symptom": args.symptom.strip(),
        "root_cause": args.root_cause.strip(),
        "fix_summary": args.fix.strip(),
        "test_id": args.test_id.strip(),
        "severity": args.severity.strip(),
    }

    field_errors = _validate_entry_fields(entry, len(entries))
    if field_errors:
        if args.json:
            print(
                json.dumps({"ok": False, "errors": field_errors}, ensure_ascii=False, indent=2)
            )
        else:
            for err in field_errors:
                print(f"Error: {err}", file=sys.stderr)
        return 1

    existing_ids = {
        e.get("id") for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)
    }
    if entry["id"] in existing_ids:
        msg = f"Duplicate correction id: {entry['id']} already exists in {corpus_path}"
        if args.json:
            print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False, indent=2))
        else:
            print(f"Error: {msg}", file=sys.stderr)
        return 1

    entries.append(entry)
    data.setdefault("schema_version", SCHEMA_VERSION)
    _write_corpus_atomic(corpus_path, data)

    result: dict[str, Any] = {
        "ok": True,
        "corpus": str(corpus_path),
        "total": len(entries),
        "entry": entry,
    }
    scaffold = _scaffold_unittest_method(entry) if args.scaffold_test else None
    if scaffold is not None:
        result["scaffold_test"] = scaffold

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Added {entry['id']} ({entry['category']}) to {corpus_path} (total: {len(entries)})")
        if scaffold is not None:
            print("\n# Suggested unittest.TestCase method:")
            print(scaffold)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Permanent Historical-Correction Stress Corpus recorder and validator."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="List stress corpus entries")
    p_list.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="Path to stress_corpus.json")
    p_list.add_argument("--category", choices=VALID_CATEGORIES, help="Filter by category")
    p_list.add_argument("--json", action="store_true", help="Emit JSON output")
    p_list.set_defaults(func=_cmd_list)

    p_val = sub.add_parser("validate", help="Validate stress corpus schema and test coverage")
    p_val.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="Path to stress_corpus.json")
    p_val.add_argument(
        "--check-tests",
        action="store_true",
        help="Verify every entry's test_id exists in the target test file via AST",
    )
    p_val.add_argument(
        "--test-file",
        default=str(DEFAULT_TEST_FILE),
        help="Path to historical-correction stress test file for --check-tests",
    )
    p_val.add_argument("--json", action="store_true", help="Emit JSON output")
    p_val.set_defaults(func=_cmd_validate)

    p_add = sub.add_parser("add", help="Atomically append a new correction entry")
    p_add.add_argument("--id", required=True, help="Correction ID (e.g., COR-027)")
    p_add.add_argument("--version", required=True, help="Version where fixed (e.g., 5.55.0)")
    p_add.add_argument("--category", required=True, choices=VALID_CATEGORIES)
    p_add.add_argument("--symptom", required=True, help="Observed bug symptom")
    p_add.add_argument("--root-cause", required=True, help="Underlying root cause")
    p_add.add_argument("--fix", required=True, help="Summary of the fix applied")
    p_add.add_argument("--test-id", required=True, help="Regression test method name (test_cor_...)")
    p_add.add_argument("--severity", default="P1", choices=VALID_SEVERITIES)
    p_add.add_argument("--corpus", default=str(DEFAULT_CORPUS), help="Path to stress_corpus.json")
    p_add.add_argument(
        "--scaffold-test",
        action="store_true",
        help="Emit a ready-to-paste unittest.TestCase method template",
    )
    p_add.add_argument("--json", action="store_true", help="Emit JSON output")
    p_add.set_defaults(func=_cmd_add)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
