"""yf-design 一键测试、打包、多端同步与 GitHub Release 发布流水线。"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any
import urllib.request
import zipfile

REPO = Path(__file__).resolve().parents[1]
PKG_DIR = REPO / "yf-design"
SKILL_MD = PKG_DIR / "SKILL.md"
RELEASE_DIR = REPO / "release"


def _proxy_env() -> dict[str, str]:
    env = dict(os.environ)
    if not env.get("HTTPS_PROXY") and not env.get("https_proxy"):
        proxies = urllib.request.getproxies()
        https_p = proxies.get("https") or proxies.get("http")
        http_p = proxies.get("http") or https_p
        if https_p:
            env["HTTPS_PROXY"] = https_p
        if http_p:
            env["HTTP_PROXY"] = http_p
    return env


def read_skill_version() -> tuple[str, int]:
    text = SKILL_MD.read_text(encoding="utf-8")
    m = re.search(r'version:\s*"([^"]+)"', text)
    if not m:
        raise ValueError("SKILL.md 缺少 metadata.version 字段")
    return m.group(1), len(text.splitlines())


SKILL_MD_LINE_LIMIT = 50
SKILL_DESC_CHAR_LIMIT = 1024
REFERENCE_LINE_LIMIT = 90
DEFAULT_KEEP_RELEASES = 2


def read_skill_description(skill_text: str) -> str:
    """从 SKILL.md YAML frontmatter 解析 description 文本。"""
    fm = re.match(r"^---\s*\r?\n(.*?)\r?\n---", skill_text, re.DOTALL)
    if not fm:
        return ""
    body = fm.group(1)
    m = re.search(r"^description:\s*(.*)$", body, re.MULTILINE)
    if not m:
        return ""
    val = m.group(1).strip()
    if val in (">", "|", ">-", "|-"):
        lines = body[m.end():].splitlines()
        collected: list[str] = []
        for ln in lines:
            if not ln.strip():
                if collected:
                    collected.append("")
                continue
            if ln.startswith((" ", "\t")):
                collected.append(ln.strip())
            else:
                break
        return " ".join(x for x in collected if x).strip()
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        val = val[1:-1]
    return val.strip()
MD_LINK_RE = re.compile(r"\]\(([^)]+)\)")
SCRIPT_REF_RE = re.compile(r"scripts/([a-zA-Z0-9_]+\.py)")
SEMVER_DOTTED_RE = re.compile(r"v?(\d+)\.(\d+)\.(\d+)(?:[-+].*)?$")
VERIFY_DIR_RE = re.compile(r"^yf-design-v(\d+(?:\.\d+\.\d+)?)-(?:verify|dogfood)$", re.IGNORECASE)
VERIFY_SCRIPT_RE = re.compile(r"^run_v(\d+(?:\.\d+\.\d+)?)_(?:verify|dogfood)\.py$", re.IGNORECASE)


def parse_semver_key(raw: str) -> tuple[int, int, int] | None:
    """将标准标签（v5.11.0）或紧凑版本编号（5110/590/410）解析为可比较的三元组。"""
    s = str(raw or "").strip()
    m = SEMVER_DOTTED_RE.fullmatch(s)
    if m:
        return (int(m.group(1)), int(m.group(2)), int(m.group(3)))
    compact = s[1:] if s.lower().startswith("v") else s
    if compact.isdigit():
        if len(compact) == 3:
            return (int(compact[0]), int(compact[1]), int(compact[2]))
        if len(compact) >= 4:
            return (int(compact[0]), int(compact[1:-1]), int(compact[-1]))
    return None


def _dir_size_bytes(path: Path) -> int:
    total = 0
    for f in path.rglob("*"):
        if f.is_file():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def prune_local_verify_dirs(
    parent_dir: Path | None = None,
    *,
    keep: int = DEFAULT_KEEP_RELEASES,
    dry_run: bool = False,
) -> dict:
    """清理主仓库同级的旧版验证目录（yf-design-v*-verify / dogfood），仅保留最新 keep 个版本。"""
    root = Path(parent_dir) if parent_dir is not None else REPO.parent
    keep_n = max(1, int(keep))
    candidates: list[tuple[tuple[int, int, int], float, Path]] = []
    if root.is_dir():
        for entry in root.iterdir():
            if not entry.is_dir():
                continue
            m = VERIFY_DIR_RE.fullmatch(entry.name)
            if not m:
                continue
            ver_key = parse_semver_key(m.group(1))
            if ver_key is None:
                continue
            try:
                mtime = entry.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((ver_key, mtime, entry))

    candidates.sort(key=lambda item: (item[0], item[1], item[2].name), reverse=True)
    kept_items = candidates[:keep_n]
    stale_items = candidates[keep_n:]
    deleted: list[str] = []
    freed_bytes = 0
    for _, _, stale_dir in stale_items:
        freed_bytes += _dir_size_bytes(stale_dir)
        if not dry_run:
            shutil.rmtree(stale_dir, ignore_errors=False)
        deleted.append(str(stale_dir))

    return {
        "ok": True,
        "parent_dir": str(root),
        "keep": keep_n,
        "dry_run": bool(dry_run),
        "kept": [str(p) for _, _, p in kept_items],
        "deleted": deleted,
        "deleted_count": len(deleted),
        "freed_mb": round(freed_bytes / (1024 * 1024), 2),
    }


def prune_github_releases(
    repo: str,
    *,
    keep: int = DEFAULT_KEEP_RELEASES,
    dry_run: bool = False,
    env: dict[str, str] | None = None,
) -> dict:
    """清理旧版 GitHub Releases，仅保留最新 keep 个正式版；严格保留全部历史 Git Tags（绝不传 --cleanup-tag）。"""
    keep_n = max(1, int(keep))
    run_env = env if env is not None else _proxy_env()
    proc = subprocess.run(
        ["gh", "release", "list", "-R", repo, "--limit", "200", "--json", "tagName,publishedAt"],
        env=run_env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    rows = json.loads(proc.stdout or "[]")
    parsed: list[tuple[tuple[int, int, int], str, str]] = []
    for row in rows:
        tag = str(row.get("tagName") or "").strip()
        ver_key = parse_semver_key(tag)
        if ver_key is None:
            continue
        parsed.append((ver_key, str(row.get("publishedAt") or ""), tag))

    parsed.sort(key=lambda item: (item[0], item[1], item[2]), reverse=True)
    kept_tags = [tag for _, _, tag in parsed[:keep_n]]
    stale_tags = [tag for _, _, tag in parsed[keep_n:]]
    deleted_tags: list[str] = []
    for tag in stale_tags:
        if not dry_run:
            # 注意：严禁传 --cleanup-tag，确保本地与远端全部历史 Git Tags 完整保留以便回溯
            subprocess.run(
                ["gh", "release", "delete", tag, "-R", repo, "--yes"],
                env=run_env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
        deleted_tags.append(tag)

    return {
        "ok": True,
        "repo": repo,
        "keep": keep_n,
        "dry_run": bool(dry_run),
        "preserved_git_tags": True,
        "kept": kept_tags,
        "deleted": deleted_tags,
        "deleted_count": len(deleted_tags),
    }


def audit_skill_hygiene() -> dict:
    """检查 SKILL.md 与参考手册体积、估算 Token 预算、相对链接完整性与脚本引用一致性。"""
    ver, skill_lines = read_skill_version()
    skill_text = SKILL_MD.read_text(encoding="utf-8")
    skill_desc = read_skill_description(skill_text)
    skill_desc_chars = len(skill_desc)
    skill_chars = len(skill_text)
    skill_bytes = SKILL_MD.stat().st_size
    skill_est_tokens = round(skill_chars / 2.2)

    refs = sorted((PKG_DIR / "references").glob("*.md"))
    ref_stats: list[dict] = []
    docs_to_scan: list[tuple[Path, str]] = [(SKILL_MD, skill_text)]
    for p in refs:
        txt = p.read_text(encoding="utf-8")
        chars = len(txt)
        ref_stats.append({
            "file": p.name,
            "lines": len(txt.splitlines()),
            "chars": chars,
            "bytes": p.stat().st_size,
            "est_tokens": round(chars / 2.2),
        })
        docs_to_scan.append((p, txt))

    broken_links: list[dict] = []
    missing_scripts: list[dict] = []
    seen_missing: set[tuple[str, str]] = set()
    for doc_path, doc_text in docs_to_scan:
        rel_src = doc_path.relative_to(PKG_DIR).as_posix()
        for raw_target in MD_LINK_RE.findall(doc_text):
            target = raw_target.strip().split()[0].strip("<>")
            if not target or target.startswith(("#", "http://", "https://", "mailto:")):
                continue
            path_part = target.split("#", 1)[0]
            if not path_part:
                continue
            resolved = (doc_path.parent / path_part).resolve()
            if not resolved.exists():
                broken_links.append({"source": rel_src, "target": target})
        for script_name in SCRIPT_REF_RE.findall(doc_text):
            if not (PKG_DIR / "scripts" / script_name).is_file():
                key = (rel_src, script_name)
                if key not in seen_missing:
                    seen_missing.add(key)
                    missing_scripts.append({"source": rel_src, "script": f"scripts/{script_name}"})

    script_version: str | None = None
    for ver_file in (PKG_DIR / "scripts" / "_common.py", PKG_DIR / "scripts" / "yf_design.py"):
        if ver_file.is_file():
            m_ver = re.search(r'^VERSION\s*=\s*"([^"]+)"', ver_file.read_text(encoding="utf-8"), re.MULTILINE)
            if m_ver:
                script_version = m_ver.group(1)
                break
    version_mismatch = script_version is None or script_version != ver

    readme_version: str | None = None
    readme_path = REPO / "README.md"
    if readme_path.is_file():
        m_rm = re.search(r"^#\s+yf-design\s+v([0-9]+\.[0-9]+\.[0-9]+)\b", readme_path.read_text(encoding="utf-8"), re.MULTILINE)
        if m_rm:
            readme_version = m_rm.group(1)
    readme_version_mismatch = readme_path.is_file() and (readme_version is None or readme_version != ver)

    est_total_tokens = skill_est_tokens + sum(r["est_tokens"] for r in ref_stats)
    desc_ok = 0 < skill_desc_chars <= SKILL_DESC_CHAR_LIMIT
    ok = (
        skill_lines <= SKILL_MD_LINE_LIMIT
        and desc_ok
        and all(r["lines"] <= REFERENCE_LINE_LIMIT for r in ref_stats)
        and not broken_links
        and not missing_scripts
        and not version_mismatch
        and not readme_version_mismatch
    )
    return {
        "ok": ok,
        "version": ver,
        "script_version": script_version,
        "version_mismatch": version_mismatch,
        "readme_version": readme_version,
        "readme_version_mismatch": readme_version_mismatch,
        "skill_md_lines": skill_lines,
        "skill_md_limit": SKILL_MD_LINE_LIMIT,
        "description_chars": skill_desc_chars,
        "description_char_limit": SKILL_DESC_CHAR_LIMIT,
        "description_ok": desc_ok,
        "skill_md_chars": skill_chars,
        "skill_md_bytes": skill_bytes,
        "skill_md_est_tokens": skill_est_tokens,
        "token_estimator": "round(chars / 2.2)",
        "est_total_tokens": est_total_tokens,
        "broken_links": broken_links,
        "missing_scripts": missing_scripts,
        "reference_count": len(ref_stats),
        "reference_line_limit": REFERENCE_LINE_LIMIT,
        "references": ref_stats,
    }


def audit_context_budget() -> dict:
    """兼容旧接口：委托 audit_skill_hygiene() 检查 SKILL.md 路由行数、参考文档体积与链接/脚本卫生。"""
    return audit_skill_hygiene()


def build_zip(out_zip: Path) -> tuple[Path, str]:
    """清理 __pycache__ 后将 yf-design/ 打包为确定性 zip 并返回 SHA256。"""
    for cache_dir in PKG_DIR.rglob("__pycache__"):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir, ignore_errors=True)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for file_path in sorted(PKG_DIR.rglob("*")):
            if file_path.is_file() and "__pycache__" not in file_path.parts and file_path.suffix != ".pyc":
                arcname = Path("yf-design") / file_path.relative_to(PKG_DIR)
                info = zipfile.ZipInfo(arcname.as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                zf.writestr(info, file_path.read_bytes())
    digest = sha256(out_zip.read_bytes()).hexdigest()
    (out_zip.parent / "SHA256SUMS").write_text(f"{digest}  {out_zip.name}\n", encoding="ascii")
    return out_zip, digest


def sync_local_clients(dry_run: bool = False) -> list[str]:
    home = Path.home()
    targets = [
        home / ".gemini" / "config" / "skills" / "yf-design",
        home / ".codex" / "skills" / "yf-design",
    ]
    synced: list[str] = []
    for dst in targets:
        if not dst.parent.exists():
            continue
        if not dry_run:
            if dst.exists():
                shutil.rmtree(dst)
            shutil.copytree(PKG_DIR, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        synced.append(str(dst))
    return synced


def _default_python_exe() -> str:
    """优先返回仓库自带运行时 Python，否则回退当前解释器。"""
    rt_py = REPO / ".yf-design-runtime" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    return str(rt_py) if rt_py.is_file() else sys.executable


def run_stress_and_perf_gate(python_exe: str | None = None) -> dict[str, Any]:
    """执行发布前永久压力门禁：历史修正回归测试、5 维性能预算断言与修正语料库校验。"""
    py_exe = python_exe or _default_python_exe()
    t_total = time.perf_counter()
    errors: list[str] = []

    stress_test_file = REPO / "tests" / "test_stress_historical_corrections.py"
    stress_tests_ok = True
    stress_ms = 0.0
    if stress_test_file.is_file():
        t0 = time.perf_counter()
        proc = subprocess.run(
            [py_exe, "-X", "utf8", "-m", "unittest", stress_test_file.relative_to(REPO).as_posix()],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        stress_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        if proc.returncode != 0:
            stress_tests_ok = False
            detail = (proc.stderr or proc.stdout or "").strip()
            errors.append(f"stress_tests failed (rc={proc.returncode}): {detail[-400:]}")

    bench_script = REPO / "tools" / "bench_perf.py"
    perf_budgets_ok = True
    perf_ms = 0.0
    perf_summary: dict[str, Any] = {}
    if bench_script.is_file():
        t0 = time.perf_counter()
        proc = subprocess.run(
            [py_exe, "-X", "utf8", str(bench_script), "--quick", "--assert-budgets", "--json"],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        perf_ms = round((time.perf_counter() - t0) * 1000.0, 1)
        if proc.stdout and proc.stdout.strip():
            try:
                bench_data = json.loads(proc.stdout)
                bc = bench_data.get("budget_check") or {}
                perf_summary = {
                    "ok": bool(bc.get("ok", proc.returncode == 0)),
                    "violations": bc.get("violations", []),
                    "total_import_ms": bench_data.get("invocation", {}).get("total_import_ms"),
                    "max_py_peak_mb": bench_data.get("memory", {}).get("max_py_peak_mb"),
                    "total_est_tokens": bench_data.get("tokens", {}).get("total_est_tokens"),
                }
            except json.JSONDecodeError:
                perf_summary = {"parse_error": True}
        if proc.returncode != 0:
            perf_budgets_ok = False
            detail = (proc.stderr or proc.stdout or "").strip()
            errors.append(f"perf_budgets failed (rc={proc.returncode}): {detail[-400:]}")
        elif perf_summary and perf_summary.get("ok") is False:
            perf_budgets_ok = False
            errors.append(f"perf_budgets violations: {perf_summary.get('violations')}")

    corpus_script = REPO / "tools" / "record_correction.py"
    corpus_valid = True
    corpus_count = 0
    if corpus_script.is_file():
        proc = subprocess.run(
            [py_exe, "-X", "utf8", str(corpus_script), "validate", "--check-tests", "--json"],
            cwd=REPO,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        if proc.stdout and proc.stdout.strip():
            try:
                corpus_data = json.loads(proc.stdout)
                corpus_count = int(
                    corpus_data.get("count", corpus_data.get("total", len(corpus_data.get("entries", [])))) or 0
                )
                if "ok" in corpus_data and not corpus_data["ok"]:
                    corpus_valid = False
            except (json.JSONDecodeError, TypeError, ValueError):
                pass
        if proc.returncode != 0:
            corpus_valid = False
            detail = (proc.stderr or proc.stdout or "").strip()
            errors.append(f"corpus_validate failed (rc={proc.returncode}): {detail[-400:]}")

    all_ok = stress_tests_ok and perf_budgets_ok and corpus_valid
    return {
        "ok": bool(all_ok),
        "stress_tests_ok": stress_tests_ok,
        "stress_ms": stress_ms,
        "perf_budgets_ok": perf_budgets_ok,
        "perf_ms": perf_ms,
        "perf_summary": perf_summary,
        "corpus_valid": corpus_valid,
        "corpus_count": corpus_count,
        "elapsed_ms": round((time.perf_counter() - t_total) * 1000.0, 1),
        "errors": errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 一键验收、上下文审计、打包、多端同步与 GitHub Release 发布工具")
    parser.add_argument("--version", help="期望发布的版本号（须与 SKILL.md 一致，如 3.3.0）")
    parser.add_argument("--skip-tests", action="store_true", help="跳过测试（仅调试用，正式发布勿用）")
    parser.add_argument("--sync", action="store_true", help="同步至本地 .gemini 与 .codex 技能目录")
    parser.add_argument("--publish", action="store_true", help="推送 main/tag 至 GitHub 并创建 Release")
    parser.add_argument("--repo", default="huaian1124/yf-design", help="GitHub 仓库名")
    parser.add_argument("--title", help="GitHub Release 标题")
    parser.add_argument("--notes", help="GitHub Release 说明文本")
    parser.add_argument("--hygiene-only", action="store_true", help="仅执行技能卫生与上下文预算审计并输出 JSON")
    parser.add_argument("--stress-only", action="store_true", help="仅执行发布前永久压力门禁（历史修正回归、性能预算与语料库校验）并输出 JSON")
    parser.add_argument("--skip-stress", action="store_true", help="跳过发布前永久压力门禁（仅调试用，正式发布勿用）")
    parser.add_argument("--compact", action="store_true", help="与 --hygiene-only 或 --stress-only 搭配使用，输出单行精简 JSON 摘要")
    parser.add_argument("--keep-releases", type=int, default=DEFAULT_KEEP_RELEASES,
                        help=f"自动清理时保留的最新版本数量（默认 {DEFAULT_KEEP_RELEASES}；设为 0 禁用）")
    parser.add_argument("--no-prune", action="store_true", help="发布时不自动清理旧版验证目录与旧 GitHub Releases")
    parser.add_argument("--prune-only", action="store_true", help="仅执行旧版自动清理（默认清理本地验证目录；加 --prune-remote 同步清理旧 GitHub Releases，始终保留全部 Git Tags）")
    parser.add_argument("--prune-remote", action="store_true", help="与 --prune-only 搭配使用，同步清理旧版 GitHub Releases（不删 Git Tags）")
    parser.add_argument("--dry-run", action="store_true", help="仅做检查和演练，不写本地安装目录、不删除旧版也不推送远端")
    args = parser.parse_args(argv)

    if args.prune_only:
        keep_n = max(1, int(args.keep_releases or DEFAULT_KEEP_RELEASES))
        prune_out: dict = {
            "ok": True,
            "local_verify_dirs": prune_local_verify_dirs(REPO.parent, keep=keep_n, dry_run=args.dry_run),
        }
        if args.prune_remote or args.publish:
            prune_out["github_releases"] = prune_github_releases(args.repo, keep=keep_n, dry_run=args.dry_run)
        print(json.dumps(prune_out, ensure_ascii=False, indent=2))
        return 0

    if args.stress_only:
        stress_gate = run_stress_and_perf_gate()
        if args.compact:
            compact_out = {
                "ok": stress_gate["ok"],
                "stress_tests_ok": stress_gate["stress_tests_ok"],
                "perf_budgets_ok": stress_gate["perf_budgets_ok"],
                "corpus_valid": stress_gate["corpus_valid"],
                "corpus_count": stress_gate["corpus_count"],
                "elapsed_ms": stress_gate["elapsed_ms"],
                "error_count": len(stress_gate["errors"]),
            }
            print(json.dumps(compact_out, ensure_ascii=False, separators=(",", ":")))
        else:
            print(json.dumps(stress_gate, ensure_ascii=False, indent=2))
        return 0 if stress_gate["ok"] else 1

    budget = audit_skill_hygiene()
    if args.hygiene_only:
        if args.compact:
            summary = {
                "ok": budget["ok"],
                "version": budget["version"],
                "skill_md_lines": budget["skill_md_lines"],
                "skill_md_chars": budget["skill_md_chars"],
                "est_total_tokens": budget["est_total_tokens"],
                "broken_links_count": len(budget["broken_links"]),
                "missing_scripts_count": len(budget["missing_scripts"]),
            }
            print(json.dumps(summary, ensure_ascii=False, separators=(",", ":")))
        else:
            print(json.dumps(budget, ensure_ascii=False, indent=2))
        return 0 if budget["ok"] else 1
    ver = budget["version"]
    if args.version and args.version != ver:
        raise SystemExit(f"版本号不一致：参数 {args.version} != SKILL.md {ver}")
    if not budget["ok"]:
        raise SystemExit(f"上下文体积门禁未通过：{json.dumps(budget, ensure_ascii=False)}")

    stress_gate: dict[str, Any] | None = None
    if not args.skip_tests:
        py_exe = _default_python_exe()
        if not args.skip_stress:
            stress_gate = run_stress_and_perf_gate(py_exe)
            if not stress_gate["ok"]:
                raise SystemExit(f"压力门禁未通过：{json.dumps(stress_gate, ensure_ascii=False)}")
        # py_exe 已在上方通过 _default_python_exe() 解析
        # reuse py_exe
        proc = subprocess.run([py_exe, "-X", "utf8", str(REPO / "tests" / "run_all.py")], cwd=REPO)
        if proc.returncode != 0:
            raise SystemExit(proc.returncode)

    zip_path, digest = build_zip(RELEASE_DIR / "yf-design.zip")
    synced = sync_local_clients(dry_run=args.dry_run) if args.sync else []

    published_url = None
    if args.publish and not args.dry_run:
        env = _proxy_env()
        tag = f"v{ver}"
        subprocess.run(["git", "-C", str(REPO), "push", "-u", "origin", "main"], env=env, check=True)
        existing = subprocess.run(["git", "-C", str(REPO), "tag", "-l", tag], capture_output=True, text=True).stdout.strip()
        if not existing:
            subprocess.run(["git", "-C", str(REPO), "tag", "-a", tag, "-m", f"yf-design {tag}"], check=True)
        subprocess.run(["git", "-C", str(REPO), "push", "origin", tag], env=env, check=True)
        title = args.title or f"yf-design {tag}"
        notes = args.notes or f"yf-design {tag} 自动验收与发布。"
        rel_check = subprocess.run(["gh", "release", "view", tag, "-R", args.repo], env=env, capture_output=True)
        if rel_check.returncode == 0:
            subprocess.run(["gh", "release", "upload", tag, str(zip_path), str(RELEASE_DIR / "SHA256SUMS"), "--clobber", "-R", args.repo], env=env, check=True)
        else:
            subprocess.run(
                ["gh", "release", "create", tag, str(zip_path), str(RELEASE_DIR / "SHA256SUMS"), "-R", args.repo, "--title", title, "--notes", notes],
                env=env, check=True,
            )
        published_url = f"https://github.com/{args.repo}/releases/tag/{tag}"

    pruned: dict | None = None
    if args.publish and not args.no_prune and int(args.keep_releases) > 0:
        keep_n = int(args.keep_releases)
        pruned = {
            "local_verify_dirs": prune_local_verify_dirs(REPO.parent, keep=keep_n, dry_run=args.dry_run),
            "github_releases": prune_github_releases(args.repo, keep=keep_n, dry_run=args.dry_run, env=_proxy_env()),
        }

    print(json.dumps({
        "ok": True,
        "version": ver,
        "context_budget": budget,
        "stress_gate": stress_gate,
        "zip": str(zip_path),
        "zip_kb": round(zip_path.stat().st_size / 1024, 1),
        "sha256": digest,
        "synced_clients": synced,
        "release_url": published_url,
        "pruned": pruned,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
