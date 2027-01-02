"""yf-design 5 维量化性能基准测试工具（纯 Python 标准库，零新依赖，MIT）。

测量维度：
1. invocation  — 核心入口模块冷启动 import 耗时与 --help 耗时（ms）
2. memory      — 单模块子进程常驻内存 RSS（MB）与 tracemalloc 峰值（MB）
3. generation  — 顺序 3 次 open_browser() 无头渲染耗时（--quick 时跳过）
4. tokens      — SKILL.md、references/*.md 与 yf_design.py --help 的字符与估算 Token 数
5. code_size   — yf-design/scripts/*.py 文件数、总行数、总 KB 与 release/yf-design.zip 体积
"""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
PKG_DIR = REPO_ROOT / "yf-design"
SCRIPTS_DIR = PKG_DIR / "scripts"
REFERENCES_DIR = PKG_DIR / "references"
SKILL_MD = PKG_DIR / "SKILL.md"
RELEASE_ZIP = REPO_ROOT / "release" / "yf-design.zip"

DEFAULT_ENTRYPOINTS: tuple[str, ...] = (
    "yf_design",
    "figure_chart",
    "figure_clinical_omics",
    "visual_diff",
    "image_to_psd",
    "poster",
    "docx_builder",
    "latex_builder",
    "ui_audit",
)

DEFAULT_BUDGETS: dict[str, float] = {
    "yf_design_import_ms": 600.0,
    "figure_chart_import_ms": 1200.0,
    "figure_chart_py_peak_mb": 10.0,
    "visual_diff_import_ms": 800.0,
    "skill_md_lines": 50.0,
}

_PROBE_SCRIPT = r"""
import ctypes
import importlib
import json
import sys
import time
import tracemalloc

scripts_dir, mod_name = sys.argv[1], sys.argv[2]
if scripts_dir not in sys.path:
    sys.path.insert(0, scripts_dir)

def _get_rss_mb() -> float | None:
    try:
        if sys.platform == "win32":
            class PROCESS_MEMORY_COUNTERS(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]
            from ctypes import wintypes
            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.GetCurrentProcess.restype = wintypes.HANDLE
            k32.K32GetProcessMemoryInfo.argtypes = [
                wintypes.HANDLE,
                ctypes.POINTER(PROCESS_MEMORY_COUNTERS),
                wintypes.DWORD,
            ]
            k32.K32GetProcessMemoryInfo.restype = wintypes.BOOL
            counters = PROCESS_MEMORY_COUNTERS()
            counters.cb = ctypes.sizeof(counters)
            ok = k32.K32GetProcessMemoryInfo(
                k32.GetCurrentProcess(), ctypes.byref(counters), counters.cb
            )
            if ok:
                return round(counters.WorkingSetSize / (1024 * 1024), 3)
            return None
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return round(rss / (1024 * 1024), 3)
        return round(rss / 1024.0, 3)
    except Exception:
        return None

tracemalloc.start()
t0 = time.perf_counter()
err = None
try:
    importlib.import_module(mod_name)
    ok = True
except Exception as exc:
    ok = False
    err = f"{type(exc).__name__}: {exc}"
elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
_, peak_bytes = tracemalloc.get_traced_memory()
tracemalloc.stop()
rss_mb = _get_rss_mb()

print(json.dumps({
    "ok": ok,
    "import_ms": elapsed_ms,
    "rss_mb": rss_mb,
    "py_peak_mb": round(peak_bytes / (1024 * 1024), 3),
    "error": err,
}))
"""


def _estimate_tokens(chars: int) -> int:
    return int(math.ceil(chars / 4.0)) if chars > 0 else 0


def _measure_help(script_path: Path, python_exe: str, timeout: int = 20) -> tuple[bool, float, str]:
    t0 = time.perf_counter()
    try:
        proc = subprocess.run(
            [python_exe, "-X", "utf8", str(script_path), "--help"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        ok = proc.returncode == 0
        stdout = proc.stdout or ""
    except (OSError, subprocess.SubprocessError):
        ok = False
        stdout = ""
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return ok, elapsed_ms, stdout


def _measure_import_and_memory(
    mod_name: str,
    scripts_dir: Path,
    python_exe: str,
    timeout: int = 30,
) -> dict[str, Any]:
    try:
        proc = subprocess.run(
            [python_exe, "-X", "utf8", "-c", _PROBE_SCRIPT, str(scripts_dir), mod_name],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {
            "ok": False,
            "import_ms": 0.0,
            "rss_mb": None,
            "py_peak_mb": 0.0,
            "error": str(exc),
        }

    if proc.returncode != 0 or not proc.stdout.strip():
        return {
            "ok": False,
            "import_ms": 0.0,
            "rss_mb": None,
            "py_peak_mb": 0.0,
            "error": (proc.stderr or "").strip() or f"exit_code={proc.returncode}",
        }
    last_line = proc.stdout.strip().splitlines()[-1]
    try:
        payload = json.loads(last_line)
        return {
            "ok": bool(payload.get("ok", False)),
            "import_ms": float(payload.get("import_ms", 0.0)),
            "rss_mb": payload.get("rss_mb"),
            "py_peak_mb": float(payload.get("py_peak_mb", 0.0)),
            "error": payload.get("error"),
        }
    except json.JSONDecodeError as exc:
        return {
            "ok": False,
            "import_ms": 0.0,
            "rss_mb": None,
            "py_peak_mb": 0.0,
            "error": f"invalid_probe_json: {exc}",
        }


def measure_invocation_and_memory(
    entrypoints: tuple[str, ...] = DEFAULT_ENTRYPOINTS,
    *,
    scripts_dir: Path = SCRIPTS_DIR,
    python_exe: str | None = None,
    quick: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """测量各入口模块的冷启动导入、--help 耗时及内存占用。"""
    exe = python_exe or sys.executable
    inv_items: dict[str, dict[str, Any]] = {}
    mem_items: dict[str, dict[str, Any]] = {}
    yf_help_text = ""

    for name in entrypoints:
        script_path = scripts_dir / f"{name}.py"
        if not script_path.is_file():
            inv_items[name] = {
                "exists": False,
                "import_ok": False,
                "import_ms": 0.0,
                "help_ok": False,
                "help_ms": 0.0,
            }
            mem_items[name] = {
                "exists": False,
                "ok": False,
                "rss_mb": None,
                "py_peak_mb": 0.0,
            }
            continue

        probe = _measure_import_and_memory(name, scripts_dir, exe)
        if quick and name != "yf_design":
            help_ok, help_ms, help_out = True, None, ""
        else:
            help_ok, help_ms, help_out = _measure_help(script_path, exe)
            if name == "yf_design":
                yf_help_text = help_out

        inv_items[name] = {
            "exists": True,
            "import_ok": probe["ok"],
            "import_ms": probe["import_ms"],
            "help_ok": help_ok,
            "help_ms": help_ms,
        }
        mem_items[name] = {
            "exists": True,
            "ok": probe["ok"],
            "rss_mb": probe["rss_mb"],
            "py_peak_mb": probe["py_peak_mb"],
        }

    total_import_ms = round(sum(v["import_ms"] for v in inv_items.values()), 2)
    help_vals = [v["help_ms"] for v in inv_items.values() if isinstance(v.get("help_ms"), (int, float))]
    total_help_ms = round(sum(help_vals), 2) if help_vals else None

    rss_vals = [v["rss_mb"] for v in mem_items.values() if isinstance(v.get("rss_mb"), (int, float))]
    peak_vals = [v["py_peak_mb"] for v in mem_items.values() if isinstance(v.get("py_peak_mb"), (int, float))]

    invocation = {
        "entrypoints": inv_items,
        "total_import_ms": total_import_ms,
        "total_help_ms": total_help_ms,
    }
    memory = {
        "modules": mem_items,
        "max_rss_mb": round(max(rss_vals), 3) if rss_vals else None,
        "max_py_peak_mb": round(max(peak_vals), 3) if peak_vals else 0.0,
    }
    return invocation, memory, yf_help_text


def measure_generation(
    *,
    scripts_dir: Path = SCRIPTS_DIR,
    quick: bool = False,
    runs: int = 3,
) -> dict[str, Any]:
    """测量顺序 N 次 open_browser() 无头渲染耗时（--quick 时跳过）。"""
    if quick:
        return {
            "skipped": True,
            "reason": "quick_mode",
            "runs_ms": [],
            "avg_ms": None,
            "ok": True,
        }

    if str(scripts_dir) not in sys.path:
        sys.path.insert(0, str(scripts_dir))
    runs_ms: list[float] = []
    err: str | None = None
    ok = True
    try:
        from _common import open_browser

        for _ in range(runs):
            t0 = time.perf_counter()
            with open_browser() as browser:
                page = browser.new_page(viewport={"width": 640, "height": 360})
                page.set_content("<!doctype html><html><body><h1>yf-design bench</h1></body></html>")
                page.close()
            runs_ms.append(round((time.perf_counter() - t0) * 1000.0, 2))
    except Exception as exc:
        ok = False
        err = f"{type(exc).__name__}: {exc}"

    avg_ms = round(sum(runs_ms) / len(runs_ms), 2) if runs_ms else None
    return {
        "skipped": False,
        "runs_ms": runs_ms,
        "avg_ms": avg_ms,
        "ok": ok,
        "error": err,
    }


def measure_tokens(
    *,
    skill_md: Path = SKILL_MD,
    references_dir: Path = REFERENCES_DIR,
    cli_help_text: str = "",
) -> dict[str, Any]:
    """统计 Agent 上下文相关的文档与 CLI --help 字符及估算 Token 数。"""
    if skill_md.is_file():
        skill_text = skill_md.read_text(encoding="utf-8", errors="replace")
        skill_chars = len(skill_text)
        skill_lines = len(skill_text.splitlines())
    else:
        skill_chars = 0
        skill_lines = 0

    ref_files = sorted(references_dir.glob("*.md")) if references_dir.is_dir() else []
    ref_chars = 0
    ref_lines = 0
    for rf in ref_files:
        text = rf.read_text(encoding="utf-8", errors="replace")
        ref_chars += len(text)
        ref_lines += len(text.splitlines())

    help_chars = len(cli_help_text)
    help_lines = len(cli_help_text.splitlines())
    total_chars = skill_chars + ref_chars + help_chars

    return {
        "skill_md": {
            "path": str(skill_md.name),
            "chars": skill_chars,
            "lines": skill_lines,
            "est_tokens": _estimate_tokens(skill_chars),
        },
        "references": {
            "file_count": len(ref_files),
            "chars": ref_chars,
            "lines": ref_lines,
            "est_tokens": _estimate_tokens(ref_chars),
        },
        "cli_help": {
            "chars": help_chars,
            "lines": help_lines,
            "est_tokens": _estimate_tokens(help_chars),
        },
        "total_chars": total_chars,
        "total_est_tokens": _estimate_tokens(total_chars),
    }


def measure_code_size(
    *,
    scripts_dir: Path = SCRIPTS_DIR,
    release_zip: Path = RELEASE_ZIP,
) -> dict[str, Any]:
    """统计脚本文件数、总行数、总 KB 与发布包体积。"""
    py_files = (
        sorted(p for p in scripts_dir.rglob("*.py") if p.is_file() and "__pycache__" not in p.parts)
        if scripts_dir.is_dir()
        else []
    )
    total_lines = 0
    total_bytes = 0
    for pf in py_files:
        raw = pf.read_bytes()
        total_bytes += len(raw)
        total_lines += len(raw.decode("utf-8", errors="replace").splitlines())

    zip_exists = release_zip.is_file()
    zip_bytes = release_zip.stat().st_size if zip_exists else 0

    return {
        "scripts": {
            "file_count": len(py_files),
            "total_lines": total_lines,
            "total_bytes": total_bytes,
            "total_kb": round(total_bytes / 1024.0, 2),
        },
        "release_zip": {
            "path": "release/yf-design.zip",
            "exists": zip_exists,
            "bytes": zip_bytes,
            "kb": round(zip_bytes / 1024.0, 2),
        },
    }


def _ratio(base_val: float | int | None, cur_val: float | int | None) -> float | None:
    if not isinstance(base_val, (int, float)) or not isinstance(cur_val, (int, float)):
        return None
    if cur_val <= 0 or base_val <= 0:
        return None
    return round(float(base_val) / float(cur_val), 3)


def _delta_pct(base_val: float | int | None, cur_val: float | int | None) -> float | None:
    if not isinstance(base_val, (int, float)) or not isinstance(cur_val, (int, float)):
        return None
    if base_val == 0:
        return None
    return round((float(cur_val) - float(base_val)) / float(base_val) * 100.0, 2)


def compare_with_baseline(current: dict[str, Any], baseline: dict[str, Any]) -> dict[str, Any]:
    """计算当前基准与基线 JSON 在 5 个维度上的 speedup_x / reduction_x 倍率。"""
    inv_cur = current.get("invocation", {})
    inv_base = baseline.get("invocation", {})
    inv_ep_comp: dict[str, dict[str, Any]] = {}
    for ep_name, cur_ep in inv_cur.get("entrypoints", {}).items():
        base_ep = inv_base.get("entrypoints", {}).get(ep_name, {})
        inv_ep_comp[ep_name] = {
            "import_speedup_x": _ratio(base_ep.get("import_ms"), cur_ep.get("import_ms")),
            "help_speedup_x": _ratio(base_ep.get("help_ms"), cur_ep.get("help_ms")),
            "import_delta_pct": _delta_pct(base_ep.get("import_ms"), cur_ep.get("import_ms")),
        }

    mem_cur = current.get("memory", {})
    mem_base = baseline.get("memory", {})
    gen_cur = current.get("generation", {})
    gen_base = baseline.get("generation", {})
    tok_cur = current.get("tokens", {})
    tok_base = baseline.get("tokens", {})
    code_cur = current.get("code_size", {})
    code_base = baseline.get("code_size", {})

    return {
        "invocation": {
            "speedup_x": _ratio(inv_base.get("total_import_ms"), inv_cur.get("total_import_ms")),
            "help_speedup_x": _ratio(inv_base.get("total_help_ms"), inv_cur.get("total_help_ms")),
            "delta_pct": _delta_pct(inv_base.get("total_import_ms"), inv_cur.get("total_import_ms")),
            "entrypoints": inv_ep_comp,
        },
        "memory": {
            "reduction_x": _ratio(mem_base.get("max_py_peak_mb"), mem_cur.get("max_py_peak_mb")),
            "rss_reduction_x": _ratio(mem_base.get("max_rss_mb"), mem_cur.get("max_rss_mb")),
            "delta_pct": _delta_pct(mem_base.get("max_py_peak_mb"), mem_cur.get("max_py_peak_mb")),
        },
        "generation": {
            "speedup_x": _ratio(gen_base.get("avg_ms"), gen_cur.get("avg_ms")),
            "delta_pct": _delta_pct(gen_base.get("avg_ms"), gen_cur.get("avg_ms")),
        },
        "tokens": {
            "reduction_x": _ratio(tok_base.get("total_est_tokens"), tok_cur.get("total_est_tokens")),
            "skill_md_reduction_x": _ratio(
                tok_base.get("skill_md", {}).get("chars"),
                tok_cur.get("skill_md", {}).get("chars"),
            ),
            "delta_pct": _delta_pct(tok_base.get("total_est_tokens"), tok_cur.get("total_est_tokens")),
        },
        "code_size": {
            "reduction_x": _ratio(
                code_base.get("scripts", {}).get("total_kb"),
                code_cur.get("scripts", {}).get("total_kb"),
            ),
            "zip_reduction_x": _ratio(
                code_base.get("release_zip", {}).get("kb"),
                code_cur.get("release_zip", {}).get("kb"),
            ),
            "delta_pct": _delta_pct(
                code_base.get("scripts", {}).get("total_kb"),
                code_cur.get("scripts", {}).get("total_kb"),
            ),
        },
    }


def check_budgets(
    report: dict[str, Any],
    budgets: dict[str, float] | None = None,
) -> dict[str, Any]:
    """校验关键性能、内存与 Token 预算门槛。"""
    limits = dict(DEFAULT_BUDGETS)
    if budgets:
        limits.update(budgets)

    inv_ep = report.get("invocation", {}).get("entrypoints", {})
    mem_ep = report.get("memory", {}).get("modules", {})
    skill_lines = report.get("tokens", {}).get("skill_md", {}).get("lines", 0)

    actuals: dict[str, float | int | None] = {
        "yf_design_import_ms": inv_ep.get("yf_design", {}).get("import_ms"),
        "figure_chart_import_ms": inv_ep.get("figure_chart", {}).get("import_ms"),
        "figure_chart_py_peak_mb": mem_ep.get("figure_chart", {}).get("py_peak_mb"),
        "visual_diff_import_ms": inv_ep.get("visual_diff", {}).get("import_ms"),
        "skill_md_lines": skill_lines,
    }

    violations: list[dict[str, Any]] = []
    for metric, limit in limits.items():
        actual = actuals.get(metric)
        if actual is None:
            continue
        if float(actual) > float(limit):
            violations.append(
                {
                    "metric": metric,
                    "actual": actual,
                    "budget": limit,
                }
            )

    return {
        "ok": len(violations) == 0,
        "budgets": limits,
        "actuals": actuals,
        "violations": violations,
    }


def run_benchmark(*, quick: bool = False) -> dict[str, Any]:
    """执行完整 5 维性能基准测试并返回结构化报告字典。"""
    invocation, memory, yf_help_text = measure_invocation_and_memory(quick=quick)
    generation = measure_generation(quick=quick)
    tokens = measure_tokens(cli_help_text=yf_help_text)
    code_size = measure_code_size()

    return {
        "schema_version": "1.0.0",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python_version": sys.version.split()[0],
        "quick": quick,
        "invocation": invocation,
        "memory": memory,
        "generation": generation,
        "tokens": tokens,
        "code_size": code_size,
    }


def _format_human_summary(report: dict[str, Any]) -> str:
    inv = report["invocation"]
    mem = report["memory"]
    gen = report["generation"]
    tok = report["tokens"]
    code = report["code_size"]

    lines = [
        f"yf-design 5-Axis Performance Benchmark (quick={report['quick']})",
        f"  1. Invocation : total_import={inv['total_import_ms']} ms, total_help={inv['total_help_ms']} ms",
        f"  2. Memory     : max_rss={mem['max_rss_mb']} MB, max_py_peak={mem['max_py_peak_mb']} MB",
        f"  3. Generation : avg={gen['avg_ms']} ms (skipped={gen['skipped']})",
        f"  4. Tokens     : total_chars={tok['total_chars']} (~{tok['total_est_tokens']} tokens), SKILL.md={tok['skill_md']['lines']} lines",
        f"  5. Code Size  : {code['scripts']['file_count']} scripts, {code['scripts']['total_lines']} lines, {code['scripts']['total_kb']} KB, zip={code['release_zip']['kb']} KB",
    ]
    if "comparison" in report:
        comp = report["comparison"]
        lines.append("  Baseline comparison:")
        lines.append(f"    invocation speedup_x : {comp['invocation']['speedup_x']}")
        lines.append(f"    memory reduction_x   : {comp['memory']['reduction_x']}")
        lines.append(f"    generation speedup_x : {comp['generation']['speedup_x']}")
        lines.append(f"    tokens reduction_x   : {comp['tokens']['reduction_x']}")
        lines.append(f"    code_size reduction_x: {comp['code_size']['reduction_x']}")
    if "budget_check" in report:
        bc = report["budget_check"]
        status = "PASS" if bc["ok"] else f"FAIL ({len(bc['violations'])} violations)"
        lines.append(f"  Budget check: {status}")
        for v in bc["violations"]:
            lines.append(f"    - {v['metric']}: actual={v['actual']} > budget={v['budget']}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="yf-design 5 维量化性能基准测试工具（纯标准库，MIT）。"
    )
    parser.add_argument("--json", action="store_true", help="输出 JSON 格式报告到标准输出")
    parser.add_argument("--out", type=Path, default=None, help="将 JSON 报告保存到指定文件路径")
    parser.add_argument("--baseline", type=Path, default=None, help="与基线 JSON 文件对比计算加速/缩减倍率")
    parser.add_argument("--quick", action="store_true", help="快速模式（跳过 Playwright 浏览器启动）")
    parser.add_argument("--assert-budgets", action="store_true", help="若超出关键性能/内存/Token 预算则返回退出码 1")
    args = parser.parse_args(argv)

    report = run_benchmark(quick=args.quick)

    if args.baseline is not None:
        baseline_payload = json.loads(args.baseline.read_text(encoding="utf-8"))
        report["comparison"] = compare_with_baseline(report, baseline_payload)

    if args.assert_budgets:
        report["budget_check"] = check_budgets(report)

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps(report, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(_format_human_summary(report))

    if args.assert_budgets and not report["budget_check"]["ok"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
