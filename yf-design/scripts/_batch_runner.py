"""yf-design v5.54.0 单进程预热批处理执行器（纯标准库 + _common，零重顶层导入）。

MIT License
"""
from __future__ import annotations

from collections import deque
import contextlib
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

from _common import release_memory

SCRIPT_DIR = Path(__file__).resolve().parent
_PLAIN_STDOUT_CAP = 240
_STDERR_COMPACT_CAP = 300
_STDERR_FULL_CAP = 1000
_COMPACT_KEEP_KEYS = (
    "ok",
    "status",
    "error",
    "output",
    "out",
    "path",
    "paths",
    "files",
    "artifacts",
    "outputs",
    "score",
    "grade",
    "passed",
    "failed",
    "skipped",
    "count",
    "total",
    "version",
    "ec_level",
    "contrast_ratio",
    "style",
    "chart_type",
    "palette",
    "width",
    "height",
    "summary",
    "warnings",
    "errors",
    "review_html",
)
_MODULE_CACHE: dict[str, Any] = {}


def _is_compact_env() -> bool:
    return os.environ.get("YF_COMPACT_OUTPUT", "").strip().lower() in ("1", "true", "yes", "on")


def _truncate_text(text: str, limit: int) -> str:
    cleaned = text.strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 3)] + "..."


def _summarize_stdout(raw_stdout: str, *, compact: bool) -> Any:
    text = raw_stdout.strip()
    if not text:
        return ""
    if not compact:
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text if len(text) <= 4000 else _truncate_text(text, 4000)

    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return _truncate_text(" ".join(text.splitlines()), _PLAIN_STDOUT_CAP)

    if isinstance(parsed, dict):
        summary: dict[str, Any] = {}
        for key in _COMPACT_KEEP_KEYS:
            if key in parsed:
                val = parsed[key]
                if isinstance(val, list) and len(val) > 5:
                    summary[key] = f"list({len(val)})"
                elif isinstance(val, dict) and len(val) > 6:
                    summary[key] = f"dict({len(val)})"
                else:
                    summary[key] = val
        if not summary:
            summary["keys"] = list(parsed.keys())[:8]
        encoded = json.dumps(summary, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) <= _PLAIN_STDOUT_CAP:
            return summary
        return _truncate_text(encoded, _PLAIN_STDOUT_CAP)

    if isinstance(parsed, list):
        item_summary = {"count": len(parsed), "sample": parsed[:2]}
        encoded = json.dumps(item_summary, ensure_ascii=False, separators=(",", ":"))
        if len(encoded) <= _PLAIN_STDOUT_CAP:
            return item_summary
        return _truncate_text(encoded, _PLAIN_STDOUT_CAP)

    return _truncate_text(str(parsed), _PLAIN_STDOUT_CAP)


def _normalize_cmd_args(cmd: str, args: list[str]) -> list[str]:
    rest = [str(a) for a in args]
    if cmd == "doctor":
        if not rest:
            return ["--doctor"]
        if "-h" not in rest and "--help" not in rest and "--doctor" not in rest:
            return ["--doctor", *rest]
    elif cmd == "conference-poster":
        if not rest or rest[0] not in ("poster", "ga", "-h", "--help", "--list-presets"):
            return ["poster", *rest]
    elif cmd == "graphical-abstract":
        if not rest or rest[0] not in ("poster", "ga", "-h", "--help", "--list-presets"):
            return ["ga", *rest]
    return rest


def _topo_sort_jobs(jobs: list[dict[str, Any]]) -> tuple[list[dict[str, Any]] | None, str | None]:
    if not isinstance(jobs, list):
        return None, "manifest['jobs'] 必须为列表"

    by_id: dict[str, dict[str, Any]] = {}
    order_index: dict[str, int] = {}
    for idx, job in enumerate(jobs):
        if not isinstance(job, dict):
            return None, f"job[{idx}] 必须为对象"
        job_id = str(job.get("id", "")).strip()
        cmd = str(job.get("cmd", "")).strip()
        if not job_id:
            return None, f"job[{idx}] 缺少非空 id"
        if not cmd:
            return None, f"job {job_id!r} 缺少非空 cmd"
        if job_id in by_id:
            return None, f"存在重复的 job id: {job_id!r}"
        raw_args = job.get("args", [])
        if raw_args is None:
            raw_args = []
        if not isinstance(raw_args, list):
            return None, f"job {job_id!r} 的 args 必须为列表"
        raw_deps = job.get("depends_on", [])
        if raw_deps is None:
            raw_deps = []
        if not isinstance(raw_deps, list):
            return None, f"job {job_id!r} 的 depends_on 必须为列表"
        by_id[job_id] = job
        order_index[job_id] = idx

    in_degree: dict[str, int] = {jid: 0 for jid in by_id}
    dependents: dict[str, list[str]] = {jid: [] for jid in by_id}
    for jid, job in by_id.items():
        seen_deps: set[str] = set()
        for raw_dep in job.get("depends_on") or []:
            dep = str(raw_dep).strip()
            if dep == jid:
                return None, f"检测到自依赖环: {jid!r} -> {jid!r}"
            if dep not in by_id:
                return None, f"job {jid!r} 依赖不存在的前置任务: {dep!r}"
            if dep not in seen_deps:
                seen_deps.add(dep)
                dependents[dep].append(jid)
                in_degree[jid] += 1

    ready = deque(sorted((jid for jid, deg in in_degree.items() if deg == 0), key=order_index.__getitem__))
    ordered: list[dict[str, Any]] = []
    while ready:
        current = ready.popleft()
        ordered.append(by_id[current])
        next_ready: list[str] = []
        for nxt in dependents[current]:
            in_degree[nxt] -= 1
            if in_degree[nxt] == 0:
                next_ready.append(nxt)
        if next_ready:
            combined = sorted([*ready, *next_ready], key=order_index.__getitem__)
            ready = deque(combined)

    if len(ordered) != len(by_id):
        cyclic = [jid for jid, deg in in_degree.items() if deg > 0]
        return None, f"检测到依赖环：{', '.join(cyclic)}"
    return ordered, None


def _load_script_module(script_path: Path) -> Any:
    cache_key = str(script_path.resolve())
    cached = _MODULE_CACHE.get(cache_key)
    if cached is not None:
        return cached
    if str(SCRIPT_DIR) not in sys.path:
        sys.path.insert(0, str(SCRIPT_DIR))
    mod_name = f"_yf_warm_{script_path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, str(script_path))
    if spec is None or spec.loader is None:
        raise ImportError(f"无法加载模块：{script_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    _MODULE_CACHE[cache_key] = module
    return module


def _main_accepts_argv(fn: Any) -> bool:
    if not callable(fn):
        return False
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    params = list(sig.parameters.values())
    if not params:
        return False
    first = params[0]
    return first.kind in (
        inspect.Parameter.POSITIONAL_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
        inspect.Parameter.VAR_POSITIONAL,
    )


def _extract_rc_from_exit(exc: SystemExit) -> tuple[int, str]:
    code = exc.code
    if code is None:
        return 0, ""
    if isinstance(code, int):
        return int(code), ""
    return 1, str(code)


def _invoke_in_process(fn: Any, prog: str, argv: list[str]) -> tuple[int, str, str]:
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    prev_argv = sys.argv
    rc = 0
    try:
        sys.argv = [prog, *argv]
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            ret = fn(argv)
            if isinstance(ret, int):
                rc = int(ret)
            elif ret is None:
                rc = 0
            else:
                rc = 0 if ret else 1
    except SystemExit as exc:
        rc, msg = _extract_rc_from_exit(exc)
        if msg:
            err_buf.write(msg)
    except Exception as exc:
        rc = 1
        err_buf.write(f"{type(exc).__name__}: {exc}")
    finally:
        sys.argv = prev_argv
    return rc, out_buf.getvalue(), err_buf.getvalue()


def _invoke_subprocess(script_path: Path, argv: list[str]) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(script_path), *argv],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    return int(proc.returncode), proc.stdout or "", proc.stderr or ""


def _skipped_entry(job_id: str, cmd: str, reason: str) -> dict[str, Any]:
    return {
        "id": job_id,
        "cmd": cmd,
        "ok": False,
        "status": "skipped",
        "rc": None,
        "ms": 0.0,
        "dispatch": "skipped",
        "stdout_summary": "",
        "stderr_excerpt": reason,
    }


def run_batch_manifest(
    manifest: dict[str, Any],
    *,
    stop_on_error: bool | None = None,
    compact: bool = True,
) -> dict[str, Any]:
    """在单一预热 Python 进程内按依赖顺序执行 manifest['jobs']。"""
    t_wall_start = time.perf_counter()
    effective_compact = bool(compact or _is_compact_env())
    stderr_cap = _STDERR_COMPACT_CAP if effective_compact else _STDERR_FULL_CAP

    if not isinstance(manifest, dict):
        return {
            "ok": False,
            "mode": "in_process_warm",
            "error": "manifest 必须为 JSON 对象",
            "total": 0,
            "succeeded": 0,
            "failed": 0,
            "skipped": 0,
            "wall_ms": round((time.perf_counter() - t_wall_start) * 1000.0, 2),
            "results": [],
        }

    jobs_raw = manifest.get("jobs", [])
    ordered_jobs, err = _topo_sort_jobs(jobs_raw)
    if err is not None or ordered_jobs is None:
        total = len(jobs_raw) if isinstance(jobs_raw, list) else 0
        return {
            "ok": False,
            "mode": "in_process_warm",
            "error": err or "manifest 校验失败",
            "total": total,
            "succeeded": 0,
            "failed": 0,
            "skipped": total,
            "wall_ms": round((time.perf_counter() - t_wall_start) * 1000.0, 2),
            "results": [],
        }

    effective_stop = bool(manifest.get("stop_on_error", True)) if stop_on_error is None else bool(stop_on_error)

    import yf_design

    results: list[dict[str, Any]] = []
    succeeded = 0
    failed = 0
    skipped = 0
    halted = False
    failed_or_skipped_ids: set[str] = set()

    for job in ordered_jobs:
        job_id = str(job["id"]).strip()
        cmd = str(job["cmd"]).strip()
        raw_args = [str(a) for a in (job.get("args") or [])]
        deps = [str(d).strip() for d in (job.get("depends_on") or [])]

        if halted:
            skipped += 1
            failed_or_skipped_ids.add(job_id)
            results.append(_skipped_entry(job_id, cmd, "skipped due to stop_on_error"))
            continue

        blocked_by = [d for d in deps if d in failed_or_skipped_ids]
        if blocked_by:
            skipped += 1
            failed_or_skipped_ids.add(job_id)
            results.append(_skipped_entry(job_id, cmd, f"skipped due to failed dependency: {', '.join(blocked_by)}"))
            continue

        norm_args = _normalize_cmd_args(cmd, raw_args)
        t0 = time.perf_counter()
        dispatch = "in_process"
        rc = 0
        raw_out = ""
        raw_err = ""

        if cmd == "showcase":
            rc, raw_out, raw_err = _invoke_in_process(yf_design._run_showcase_cli, f"yf_design.py {cmd}", norm_args)
        else:
            target_script = yf_design.ROUTES.get(cmd)
            if target_script is None:
                dispatch = "unknown"
                rc = 2
                raw_err = f"未知子命令：{cmd!r}"
            else:
                script_path = SCRIPT_DIR / target_script
                try:
                    module = _load_script_module(script_path)
                    main_fn = getattr(module, "main", None)
                except Exception as exc:
                    module = None
                    main_fn = None
                    raw_err = f"{type(exc).__name__}: {exc}"

                if main_fn is not None and _main_accepts_argv(main_fn):
                    rc, raw_out, raw_err = _invoke_in_process(main_fn, str(script_path), norm_args)
                elif module is None and raw_err:
                    rc = 1
                else:
                    dispatch = "subprocess_fallback"
                    rc, raw_out, raw_err = _invoke_subprocess(script_path, norm_args)

        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        job_ok = rc == 0
        if job_ok:
            succeeded += 1
        else:
            failed += 1
            failed_or_skipped_ids.add(job_id)
            if effective_stop:
                halted = True

        results.append(
            {
                "id": job_id,
                "cmd": cmd,
                "ok": job_ok,
                "rc": rc,
                "ms": elapsed_ms,
                "dispatch": dispatch,
                "stdout_summary": _summarize_stdout(raw_out, compact=effective_compact),
                "stderr_excerpt": _truncate_text(raw_err, stderr_cap),
            }
        )
        release_memory()

    return {
        "ok": failed == 0 and skipped == 0,
        "mode": "in_process_warm",
        "total": len(ordered_jobs),
        "succeeded": succeeded,
        "failed": failed,
        "skipped": skipped,
        "wall_ms": round((time.perf_counter() - t_wall_start) * 1000.0, 2),
        "results": results,
    }


def run_batch_cli(rest: list[str]) -> int:
    """yf_design.py --batch CLI 入口（下沉至此以守住门面行数预算）。"""
    import argparse
    import os
    from _common import write_json

    if not rest or rest[0].startswith("-"):
        print("用法：python yf_design.py --batch <jobs.json> [--compact] [--out <report.json>] [--continue-on-error]", file=sys.stderr)
        return 2
    bp = argparse.ArgumentParser(prog="yf_design.py --batch", add_help=False)
    bp.add_argument("manifest", type=Path)
    bp.add_argument("--compact", action="store_true")
    bp.add_argument("--out", type=Path, default=None)
    bp.add_argument("--continue-on-error", action="store_true")
    bargs = bp.parse_args(rest)
    compact = bargs.compact or os.environ.get("YF_COMPACT_OUTPUT", "").strip().lower() in ("1", "true", "yes", "on")
    try:
        manifest = json.loads(bargs.manifest.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc:
        err_rep = {"ok": False, "mode": "in_process_warm", "error": str(exc), "total": 0, "succeeded": 0, "failed": 0, "skipped": 0, "results": []}
        print(json.dumps(err_rep, ensure_ascii=False, separators=(",", ":") if compact else None, indent=None if compact else 2))
        return 1
    report = run_batch_manifest(manifest, stop_on_error=False if bargs.continue_on_error else None, compact=compact)
    if bargs.out is not None:
        write_json(bargs.out, report)
    print(json.dumps(report, ensure_ascii=False, separators=(",", ":") if compact else None, indent=None if compact else 2))
    return 0 if report["ok"] else 1
