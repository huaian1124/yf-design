"""yf-design 架构 AST 守卫与冷启动性能审计模块（纯标准库 + _diagnostics，MIT）。

检查范围：
- ARCH001-SYNTAX-ERROR: 全量脚本 AST 语法校验
- ARCH002-HEAVY-TOPLEVEL-IMPORT: 总入口 yf_design.py 禁止顶层导入重依赖
- ARCH003-BRAND-ISOLATION-VIOLATION: brand_guide.py 与 _brand_guide/*.py 禁止导入 poster / thesis_audit
- ARCH004-FACADE-LINE-BUDGET: 门面文件行数预算约束
- ARCH005-BROKEN-INTERNAL-IMPORT: 内部包相对导入完整性校验
- ARCH006-CLI-HEAVY-TOPLEVEL-IMPORT: CLI 入口脚本禁止顶层导入重依赖（opt-in，经 check_cli_heavy_imports 启用）
- 可选冷启动耗时测量（measure_cold_start）与 OASIS SARIF 2.1.0 报告导出
"""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys
import time
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from _diagnostics import write_sarif_log

HEAVY_MODULES: frozenset[str] = frozenset(
    {
        "matplotlib",
        "numpy",
        "scipy",
        "cv2",
        "PIL",
        "playwright",
        "fitz",
        "pymupdf",
        "docx",
        "openpyxl",
        "onnxruntime",
        "psd_tools",
        "reportlab",
        "networkx",
    }
)

FACADE_LINE_BUDGETS: dict[str, int] = {
    "visual_diff.py": 350,
    "project_bundle.py": 2250,
    "yf_design.py": 700,
}

BRAND_ISOLATION_FORBIDDEN: frozenset[str] = frozenset({"poster", "thesis_audit"})


def _discover_cli_entry_scripts(scripts_dir: Path) -> frozenset[str]:
    """从 yf_design.py 的 COMMAND_GROUPS 中解析 CLI 入口脚本名（排除 __builtin__）。"""
    entry_path = scripts_dir / "yf_design.py"
    if not entry_path.is_file():
        return frozenset()
    try:
        tree = ast.parse(entry_path.read_text(encoding="utf-8"), filename="yf_design.py")
    except (OSError, SyntaxError):
        return frozenset()

    scripts: set[str] = set()
    for node in tree.body:
        target_name: str | None = None
        value: ast.expr | None = None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            target_name = node.target.id
            value = node.value
        elif isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            target_name = node.targets[0].id
            value = node.value
        if target_name != "COMMAND_GROUPS" or value is None:
            continue
        try:
            groups = ast.literal_eval(value)
        except (ValueError, TypeError):
            break
        if isinstance(groups, (tuple, list)):
            for group in groups:
                if not isinstance(group, (tuple, list)) or len(group) < 2:
                    continue
                items = group[1]
                if not isinstance(items, (tuple, list)):
                    continue
                for item in items:
                    if isinstance(item, (tuple, list)) and len(item) >= 2:
                        script = item[1]
                        if isinstance(script, str) and script and script != "__builtin__":
                            scripts.add(script)
        break
    return frozenset(scripts)


CLI_ENTRY_SCRIPTS: frozenset[str] = _discover_cli_entry_scripts(SCRIPT_DIR)


def _is_ignored_path(path: Path, root: Path) -> bool:
    rel_parts = path.relative_to(root).parts
    return any(part == "__pycache__" or part.startswith(".") for part in rel_parts)


def _is_type_checking_guard(test: ast.expr) -> bool:
    if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
        return True
    if isinstance(test, ast.Attribute) and test.attr == "TYPE_CHECKING":
        return True
    return False


def _iter_top_level_imports(tree: ast.Module) -> list[tuple[str, int]]:
    """收集模块顶层导入（跳过函数/类体与 TYPE_CHECKING 分支）。"""
    found: list[tuple[str, int]] = []

    def _visit(stmts: list[ast.stmt]) -> None:
        for stmt in stmts:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    found.append((alias.name.split(".", 1)[0], stmt.lineno))
            elif isinstance(stmt, ast.ImportFrom):
                if stmt.level == 0 and stmt.module:
                    found.append((stmt.module.split(".", 1)[0], stmt.lineno))
            elif isinstance(stmt, ast.If):
                if not _is_type_checking_guard(stmt.test):
                    _visit(stmt.body)
                _visit(stmt.orelse)
            elif isinstance(stmt, (ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith)):
                _visit(stmt.body)
                if hasattr(stmt, "orelse"):
                    _visit(stmt.orelse)  # type: ignore[arg-type]
            elif isinstance(stmt, ast.Try):
                _visit(stmt.body)
                for handler in stmt.handlers:
                    _visit(handler.body)
                _visit(stmt.orelse)
                _visit(stmt.finalbody)
            elif hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar):
                _visit(stmt.body)
                for handler in stmt.handlers:
                    _visit(handler.body)
                _visit(stmt.orelse)
                _visit(stmt.finalbody)

    _visit(tree.body)
    return found


def _iter_all_imports(tree: ast.Module) -> list[tuple[str, int]]:
    """收集 AST 中全部导入（含顶层与嵌套函数/类内导入）。"""
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((alias.name.split(".", 1)[0], node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append((node.module.split(".", 1)[0], node.lineno))
    return found


def _check_relative_import(
    py_file: Path,
    scripts_dir: Path,
    node: ast.ImportFrom,
) -> tuple[bool, str]:
    """校验包内相对导入是否解析到存在的同级模块或子包。"""
    base = py_file.parent.resolve()
    root = scripts_dir.resolve()
    for _ in range(node.level - 1):
        base = base.parent
    if base != root and root not in base.parents:
        return False, f"相对导入越出脚本根目录：{'.' * node.level}{node.module or ''}"

    if node.module:
        target = base.joinpath(*node.module.split("."))
        if target.with_suffix(".py").is_file() or (target / "__init__.py").is_file():
            return True, ""
        return False, f"相对导入目标不存在：{'.' * node.level}{node.module}"

    for alias in node.names:
        if alias.name == "*":
            continue
        cand = base / alias.name
        if not (cand.with_suffix(".py").is_file() or (cand / "__init__.py").is_file()):
            return False, f"相对导入符号模块不存在：{'.' * node.level} import {alias.name}"
    return True, ""


def measure_cold_start(
    scripts_dir: Path | str | None = None,
    python_exe: str | None = None,
) -> dict[str, Any]:
    """通过子进程测量 yf_design.py --version 与 --help 的冷启动壁钟耗时（毫秒）。"""
    root = Path(scripts_dir).resolve() if scripts_dir is not None else SCRIPT_DIR
    exe = python_exe or sys.executable
    entry = root / "yf_design.py"

    def _run_flag(flag: str) -> tuple[bool, float]:
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                [exe, "-X", "utf8", str(entry), flag],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=30,
                check=False,
            )
            ok = proc.returncode == 0
        except (OSError, subprocess.SubprocessError):
            ok = False
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        return ok, elapsed_ms

    version_ok, version_ms = _run_flag("--version")
    help_ok, help_ms = _run_flag("--help")
    return {
        "version_ms": version_ms,
        "help_ms": help_ms,
        "version_ok": version_ok,
        "help_ok": help_ok,
    }


def _make_finding(
    *,
    code: str,
    severity: str,
    file_path: str,
    title: str,
    detail: str,
    line: int | None = None,
    fix: str = "",
) -> dict[str, Any]:
    return {
        "code": code,
        "severity": severity,
        "source": "perf_audit",
        "file": file_path,
        "title": title,
        "detail": detail,
        "line": line,
        "fix": fix,
    }


def audit_cli_heavy_imports(
    scripts_dir: Path | str | None = None,
    *,
    entry_scripts: frozenset[str] | set[str] | None = None,
) -> dict[str, Any]:
    """扫描 CLI 入口脚本顶层导入中的重依赖，产出 ARCH006 报告。"""
    root = Path(scripts_dir).resolve() if scripts_dir is not None else SCRIPT_DIR
    if entry_scripts is not None:
        targets = frozenset(entry_scripts)
    else:
        discovered = _discover_cli_entry_scripts(root)
        targets = discovered if discovered else CLI_ENTRY_SCRIPTS

    cli_heavy_imports: dict[str, list[str]] = {}
    findings: list[dict[str, Any]] = []

    for script_name in sorted(targets):
        py_file = root / script_name
        if not py_file.is_file():
            continue
        try:
            source = py_file.read_text(encoding="utf-8")
            tree = ast.parse(source, filename=script_name)
        except (OSError, SyntaxError):
            continue

        mods_found: list[str] = []
        for mod_name, lineno in _iter_top_level_imports(tree):
            if mod_name in HEAVY_MODULES:
                if mod_name not in mods_found:
                    mods_found.append(mod_name)
                findings.append(
                    _make_finding(
                        code="ARCH006-CLI-HEAVY-TOPLEVEL-IMPORT",
                        severity="error",
                        file_path=script_name,
                        title="CLI 入口脚本存在顶层重依赖导入",
                        detail=f"{script_name} 第 {lineno} 行顶层导入了重模块 '{mod_name}'。",
                        line=lineno,
                        fix="将重依赖改为函数内懒加载，以缩短 CLI 冷启动耗时并降低常驻内存。",
                    )
                )
        if mods_found:
            cli_heavy_imports[script_name] = mods_found

    return {
        "ok": len(findings) == 0,
        "entry_scripts": sorted(targets),
        "cli_heavy_imports": cli_heavy_imports,
        "findings": findings,
        "error_count": len(findings),
    }


def audit_architecture(
    scripts_dir: Path | str | None = None,
    *,
    include_cold_start: bool = False,
    sarif_out: Path | str | None = None,
    check_cli_heavy_imports: bool = False,
) -> dict[str, Any]:
    """执行 yf-design 脚本目录全量 AST 架构守卫审计并可选导出 SARIF 2.1.0 报告。"""
    root = Path(scripts_dir).resolve() if scripts_dir is not None else SCRIPT_DIR
    py_files = sorted(
        p for p in root.rglob("*.py") if p.is_file() and not _is_ignored_path(p, root)
    )
    package_count = sum(
        1
        for p in root.iterdir()
        if p.is_dir()
        and not p.name.startswith(".")
        and p.name != "__pycache__"
        and (p / "__init__.py").is_file()
    )

    findings: list[dict[str, Any]] = []
    heavy_imports_in_entry: list[str] = []
    brand_isolation_ok = True
    facade_lines: dict[str, int] = {}

    for py_file in py_files:
        rel_posix = py_file.relative_to(root).as_posix()
        try:
            source = py_file.read_text(encoding="utf-8")
        except OSError as exc:
            findings.append(
                _make_finding(
                    code="ARCH001-SYNTAX-ERROR",
                    severity="error",
                    file_path=rel_posix,
                    title="无法读取脚本文件",
                    detail=str(exc),
                )
            )
            continue

        line_count = len(source.splitlines())
        if rel_posix in FACADE_LINE_BUDGETS:
            facade_lines[rel_posix] = line_count
            budget = FACADE_LINE_BUDGETS[rel_posix]
            if line_count > budget:
                findings.append(
                    _make_finding(
                        code="ARCH004-FACADE-LINE-BUDGET",
                        severity="error",
                        file_path=rel_posix,
                        title="门面文件超出代码行数预算",
                        detail=f"{rel_posix} 当前 {line_count} 行，超出预算上限 {budget} 行。",
                        line=budget + 1,
                        fix=f"将实现细节下沉至对应私有子包，使 {rel_posix} 保持在 {budget} 行以内。",
                    )
                )

        try:
            tree = ast.parse(source, filename=rel_posix)
        except SyntaxError as exc:
            findings.append(
                _make_finding(
                    code="ARCH001-SYNTAX-ERROR",
                    severity="error",
                    file_path=rel_posix,
                    title="Python 语法错误",
                    detail=exc.msg or str(exc),
                    line=exc.lineno,
                )
            )
            continue

        if rel_posix == "yf_design.py":
            for mod_name, lineno in _iter_top_level_imports(tree):
                if mod_name in HEAVY_MODULES:
                    if mod_name not in heavy_imports_in_entry:
                        heavy_imports_in_entry.append(mod_name)
                    findings.append(
                        _make_finding(
                            code="ARCH002-HEAVY-TOPLEVEL-IMPORT",
                            severity="error",
                            file_path=rel_posix,
                            title="总入口存在顶层重依赖导入",
                            detail=f"yf_design.py 第 {lineno} 行顶层导入了重模块 '{mod_name}'。",
                            line=lineno,
                            fix="将重依赖改为子命令进程隔离调用或函数内懒加载。",
                        )
                    )

        is_brand_file = rel_posix == "brand_guide.py" or rel_posix.startswith("_brand_guide/")
        if is_brand_file:
            for mod_name, lineno in _iter_all_imports(tree):
                if mod_name in BRAND_ISOLATION_FORBIDDEN:
                    brand_isolation_ok = False
                    findings.append(
                        _make_finding(
                            code="ARCH003-BRAND-ISOLATION-VIOLATION",
                            severity="error",
                            file_path=rel_posix,
                            title="品牌域隔离越界导入",
                            detail=f"{rel_posix} 第 {lineno} 行导入了禁止域模块 '{mod_name}'。",
                            line=lineno,
                            fix="移除跨品牌域对 poster / thesis_audit 的直接依赖。",
                        )
                    )

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.level > 0:
                ok_rel, err_msg = _check_relative_import(py_file, root, node)
                if not ok_rel:
                    findings.append(
                        _make_finding(
                            code="ARCH005-BROKEN-INTERNAL-IMPORT",
                            severity="error",
                            file_path=rel_posix,
                            title="内部相对导入失效",
                            detail=err_msg,
                            line=node.lineno,
                            fix="修正相对导入路径或补齐缺失的同级模块文件。",
                        )
                    )

    cli_heavy_report = audit_cli_heavy_imports(root)
    cli_heavy_imports = cli_heavy_report["cli_heavy_imports"]
    if check_cli_heavy_imports:
        findings.extend(cli_heavy_report["findings"])

    cold_start = measure_cold_start(root) if include_cold_start else None

    sarif_out_str: str | None = None
    if sarif_out is not None:
        sarif_path = write_sarif_log(
            sarif_out,
            findings,
            tool_name="yf-design-perf-audit",
        )
        sarif_out_str = str(sarif_path)

    error_count = sum(1 for item in findings if item.get("severity") == "error")
    warning_count = sum(1 for item in findings if item.get("severity") == "warning")
    return {
        "ok": error_count == 0,
        "script_count": len(py_files),
        "package_count": package_count,
        "facade_lines": facade_lines,
        "heavy_imports_in_entry": heavy_imports_in_entry,
        "cli_heavy_imports": cli_heavy_imports,
        "brand_isolation_ok": brand_isolation_ok,
        "cold_start": cold_start,
        "findings": findings,
        "error_count": error_count,
        "warning_count": warning_count,
        "sarif_out": sarif_out_str,
    }
