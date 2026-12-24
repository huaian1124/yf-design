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


def audit_context_budget() -> dict:
    """检查 SKILL.md 路由行数与各参考文档体积，防上下文膨胀。"""
    ver, skill_lines = read_skill_version()
    refs = sorted((PKG_DIR / "references").glob("*.md"))
    ref_stats = [{"file": p.name, "lines": len(p.read_text(encoding="utf-8").splitlines()), "bytes": p.stat().st_size} for p in refs]
    ok = skill_lines <= 60 and all(r["lines"] <= 90 for r in ref_stats)
    return {
        "ok": ok,
        "version": ver,
        "skill_md_lines": skill_lines,
        "skill_md_limit": 60,
        "reference_count": len(ref_stats),
        "references": ref_stats,
    }


def build_zip(out_zip: Path) -> tuple[Path, str]:
    """清理 __pycache__ 后将 yf-design/ 打包为确定性 zip 并返回 SHA256。"""
    for cache_dir in PKG_DIR.rglob("__pycache__"):
        if cache_dir.is_dir():
            shutil.rmtree(cache_dir, ignore_errors=True)
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    if out_zip.exists():
        out_zip.unlink()
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for file_path in sorted(PKG_DIR.rglob("*")):
            if file_path.is_file() and "__pycache__" not in file_path.parts and file_path.suffix != ".pyc":
                arcname = Path("yf-design") / file_path.relative_to(PKG_DIR)
                zf.write(file_path, arcname.as_posix())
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="yf-design 一键验收、上下文审计、打包、多端同步与 GitHub Release 发布工具")
    parser.add_argument("--version", help="期望发布的版本号（须与 SKILL.md 一致，如 3.3.0）")
    parser.add_argument("--skip-tests", action="store_true", help="跳过测试（仅调试用，正式发布勿用）")
    parser.add_argument("--sync", action="store_true", help="同步至本地 .gemini 与 .codex 技能目录")
    parser.add_argument("--publish", action="store_true", help="推送 main/tag 至 GitHub 并创建 Release")
    parser.add_argument("--repo", default="huaian1124/yf-design", help="GitHub 仓库名")
    parser.add_argument("--title", help="GitHub Release 标题")
    parser.add_argument("--notes", help="GitHub Release 说明文本")
    parser.add_argument("--dry-run", action="store_true", help="仅做检查和演练，不写本地安装目录也不推送远端")
    args = parser.parse_args(argv)

    budget = audit_context_budget()
    ver = budget["version"]
    if args.version and args.version != ver:
        raise SystemExit(f"版本号不一致：参数 {args.version} != SKILL.md {ver}")
    if not budget["ok"]:
        raise SystemExit(f"上下文体积门禁未通过：{json.dumps(budget, ensure_ascii=False)}")

    if not args.skip_tests:
        rt_py = REPO / ".yf-design-runtime" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        py_exe = str(rt_py) if rt_py.is_file() else sys.executable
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

    print(json.dumps({
        "ok": True,
        "version": ver,
        "context_budget": budget,
        "zip": str(zip_path),
        "sha256": digest,
        "synced_clients": synced,
        "release_url": published_url,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
