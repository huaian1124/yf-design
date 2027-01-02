"""yf-design 分能力项目运行环境初始化（poster / psd / cutout / office / ai / latex / all）。"""
from __future__ import annotations

import argparse
from hashlib import sha256
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any

from _common import VERSION, configure_utf8_stdio

_LAZY_MODULES: dict[str, str] = {
    "urllib": "urllib.request",
    "venv": "venv",
    "zipfile": "zipfile",
    "platform": "platform",
}


def __getattr__(name: str) -> Any:
    if name == "urllib":
        import urllib.request
        globals()["urllib"] = urllib
        return urllib
    if name in _LAZY_MODULES:
        mod = importlib.import_module(_LAZY_MODULES[name])
        globals()[name] = mod
        return mod
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


PSD_PACKAGE = "psd-tools>=1.27,<2"
BROWSER_PACKAGE = "playwright>=1.50,<2"
INPAINT_PACKAGE = "opencv-python-headless>=4.8,<6"
MODEL_PACKAGE = "rembg[cpu]==2.0.88"
OFFICE_PACKAGES = (
    "python-docx>=1.1,<2",
    "openpyxl>=3.1,<4",
    "PyMuPDF>=1.24,<2",
    "reportlab>=4.0,<5",
    "matplotlib>=3.8,<4",
    "Pillow>=10.0,<13",
    "numpy>=1.26,<3",
    "scipy>=1.11,<2",
    "networkx>=3.0,<4",
)
AI_PACKAGES = ("google-genai>=1.0,<2", "Pillow>=10.0,<13")


def install_signature(python: Path, packages: tuple[str, ...], mode: str) -> str:
    runtime = python.parent.parent
    pattern = "Lib/site-packages" if sys.platform == "win32" else "lib/python*/site-packages"
    installed = sorted(path.parent.name for site in runtime.glob(pattern)
                       for path in site.glob("*.dist-info/METADATA") if path.is_file())
    identity = (sys.executable, sys.version_info[:3], mode, packages, repr(os.environ.get("PLAYWRIGHT_BROWSERS_PATH")),
                installed)
    return sha256(repr(identity).encode("utf-8")).hexdigest()


def save_stamp(path: Path, signature: str) -> None:
    from tempfile import NamedTemporaryFile

    staged = None
    try:
        with NamedTemporaryFile(dir=path.parent, mode="w", encoding="ascii", delete=False) as stream:
            staged = Path(stream.name)
            stream.write(signature)
        staged.replace(path)
    finally:
        if staged is not None:
            staged.unlink(missing_ok=True)


def install_tectonic(bin_dir: Path) -> Path:
    """从 Tectonic GitHub Release 按平台下载轻量单文件 LaTeX 编译器至 bin_dir。"""
    bin_dir.mkdir(parents=True, exist_ok=True)
    target = bin_dir / ("tectonic.exe" if sys.platform == "win32" else "tectonic")
    if target.is_file():
        return target
    existing = shutil.which("tectonic")
    if existing:
        return Path(existing)

    import platform
    import urllib.request
    import zipfile

    req = urllib.request.Request(
        "https://api.github.com/repos/tectonic-typesetting/tectonic/releases/latest",
        headers={"User-Agent": "yf-design-setup"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        rel = json.loads(resp.read().decode("utf-8"))
    arch = platform.machine().lower()
    if sys.platform == "win32":
        needle = "x86_64-pc-windows-msvc.zip"
    elif sys.platform == "darwin":
        needle = "aarch64-apple-darwin.tar.gz" if "arm" in arch or "aarch" in arch else "x86_64-apple-darwin.tar.gz"
    else:
        needle = "x86_64-unknown-linux-gnu.tar.gz"

    asset_url = None
    for asset in rel.get("assets", []):
        if needle in asset.get("name", ""):
            asset_url = asset["browser_download_url"]
            break
    if not asset_url:
        raise RuntimeError(f"未在 Tectonic Release 找到适配资产：{needle}")

    archive = bin_dir / Path(asset_url).name
    dl_req = urllib.request.Request(asset_url, headers={"User-Agent": "yf-design-setup"})
    try:
        with urllib.request.urlopen(dl_req, timeout=60) as resp, archive.open("wb") as out_f:
            shutil.copyfileobj(resp, out_f)
        if archive.suffix == ".zip":
            with zipfile.ZipFile(archive, "r") as zf:
                for name in zf.namelist():
                    if name.endswith("tectonic.exe"):
                        target.write_bytes(zf.read(name))
                        break
        else:
            import tarfile
            with tarfile.open(archive, "r:gz") as tf:
                for member in tf.getmembers():
                    if member.name.endswith("tectonic") and member.isfile():
                        extracted = tf.extractfile(member)
                        if extracted is not None:
                            target.write_bytes(extracted.read())
                            target.chmod(0o755)
                            break
    finally:
        archive.unlink(missing_ok=True)
    if not target.is_file():
        raise RuntimeError("解压 Tectonic 失败，未找到可执行文件。")
    return target


DOCTOR_PACKAGES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("playwright", ("playwright",)),
    ("python-docx", ("docx",)),
    ("openpyxl", ("openpyxl",)),
    ("PyMuPDF", ("fitz", "pymupdf")),
    ("matplotlib", ("matplotlib",)),
    ("psd-tools", ("psd_tools",)),
    ("opencv-python-headless", ("cv2",)),
    ("rembg", ("rembg",)),
    ("onnxruntime", ("onnxruntime",)),
    ("reportlab", ("reportlab",)),
    ("Pillow", ("PIL",)),
    ("google-genai", ("google.genai",)),
    ("numpy", ("numpy",)),
    ("scipy", ("scipy",)),
    ("networkx", ("networkx",)),
)


def _probe_package(dist_name: str, import_names: tuple[str, ...]) -> dict[str, Any]:
    """轻量探测已安装包版本或模块规范（不 import 重模块）。"""
    version: str | None = None
    import importlib.metadata

    try:
        version = importlib.metadata.version(dist_name)
    except importlib.metadata.PackageNotFoundError:
        pass
    installed = version is not None
    if not installed:
        for mod in import_names:
            try:
                if importlib.util.find_spec(mod) is not None:
                    installed = True
                    break
            except (ImportError, ModuleNotFoundError, ValueError):
                pass
    return {"installed": installed, "version": version}


def _find_binary(candidates: list[Path], names: tuple[str, ...]) -> str | None:
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    for name in names:
        hit = shutil.which(name)
        if hit:
            return hit
    return None


_KNOWN_ONNX_MODEL_ALIASES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("birefnet-general-lite", ("birefnet-general-lite.onnx", "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx")),
    ("isnet-general-use", ("isnet-general-use.onnx",)),
    ("u2netp", ("u2netp.onnx",)),
)


def _probe_onnx_models(project: Path) -> dict[str, Any]:
    """纯只读探测本地缓存的原生 ONNX 抠图权重（绝不触发网络或 import 重模块）。"""
    raw_dirs: list[Path] = []
    env_home = (os.environ.get("U2NET_HOME") or "").strip()
    if env_home:
        raw_dirs.append(Path(env_home))
    raw_dirs.append(project / ".yf-design-runtime" / "models")
    raw_dirs.append(Path(sys.prefix) / "models")
    raw_dirs.append(Path.home() / ".u2net")

    search_dirs: list[Path] = []
    seen: set[str] = set()
    for d in raw_dirs:
        key = os.path.normcase(os.path.abspath(str(d)))
        if key not in seen:
            seen.add(key)
            search_dirs.append(d)

    found: dict[str, str] = {}
    for model_name, aliases in _KNOWN_ONNX_MODEL_ALIASES:
        for base_dir in search_dirs:
            hit_path: Path | None = None
            for alias in aliases:
                for cand in (base_dir / alias, base_dir / "models" / model_name / alias):
                    try:
                        if cand.is_file() and cand.stat().st_size >= 1024:
                            hit_path = cand
                            break
                    except OSError:
                        continue
                if hit_path is not None:
                    break
            if hit_path is not None:
                found[model_name] = str(hit_path)
                break

    return {
        "ready": bool(found),
        "models": found,
        "search_dirs": [str(d) for d in search_dirs],
        "download_hint": (
            "原生 ONNX 轻量模型（u2netp 约 4.7 MB）："
            "python -X utf8 yf-design/scripts/image_to_psd.py download-model --model u2netp；"
            "发丝级旗舰模型（birefnet-general-lite 约 213.6 MB）：--model birefnet-general-lite"
        ),
        "offline_fallback": (
            "未缓存 ONNX 权重时，cutout 仍可离线降级使用 OpenCV GrabCut + 导向滤波（适合清晰背景主体）或搭配 --mask 蒙版直出 16 位分层 PSD"
        ),
    }


_DOCTOR_TASK_CHOICES = ("all", "poster", "psd", "cutout", "office", "latex", "ui", "brand")
_TASK_REQUIREMENTS: dict[str, dict[str, Any]] = {
    "all": {
        "capabilities": (
            "poster_2k_psd",
            "docx_omml",
            "xlsx_tables",
            "pdf_publish",
            "latex_compile",
            "scientific_figures",
            "ui_render_audit",
            "cutout_psd",
        ),
        "packages": (),
        "mode": "all",
    },
    "poster": {"capabilities": ("poster_2k_psd", "pdf_publish"), "packages": (), "mode": "poster"},
    "psd": {"capabilities": (), "packages": ("psd-tools", "opencv-python-headless", "Pillow", "numpy"), "mode": "psd"},
    "cutout": {"capabilities": ("cutout_psd",), "packages": (), "mode": "cutout"},
    "office": {
        "capabilities": ("docx_omml", "xlsx_tables", "pdf_publish", "scientific_figures"),
        "packages": (),
        "mode": "office",
    },
    "latex": {"capabilities": ("latex_compile",), "packages": (), "mode": "latex"},
    "ui": {"capabilities": ("ui_render_audit",), "packages": (), "mode": "poster"},
    "brand": {"capabilities": ("brand_guide",), "packages": (), "mode": "poster"},
}


def run_doctor(project: Path | None = None, *, task: str | None = None) -> dict[str, Any]:
    """纯只读、零副作用环境与能力就绪自检（绝不触发安装，绝不输出任何密钥明文）。"""
    proj = (project or Path.cwd()).resolve()
    runtime_bin = proj / ".yf-design-runtime" / "bin"

    python_info = {
        "version": sys.version.split()[0],
        "executable": sys.executable,
        "ok": sys.version_info >= (3, 11),
    }

    packages: dict[str, dict[str, Any]] = {
        dist_name: _probe_package(dist_name, mod_names)
        for dist_name, mod_names in DOCTOR_PACKAGES
    }

    soffice_candidates = [
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
    ]
    tectonic_candidates: list[Path] = []
    env_tectonic = (os.environ.get("TECTONIC_BIN") or "").strip()
    if env_tectonic:
        tectonic_candidates.append(Path(env_tectonic))
    tectonic_candidates.extend([
        runtime_bin / ("tectonic.exe" if sys.platform == "win32" else "tectonic"),
        runtime_bin / "tectonic.exe",
        runtime_bin / "tectonic",
        Path(r"D:\Tectonic\tectonic.exe"),
        Path(r"C:\Tectonic\tectonic.exe"),
    ])
    binaries_raw = {
        "pandoc": _find_binary([], ("pandoc",)),
        "soffice": _find_binary(soffice_candidates, ("soffice", "libreoffice")),
        "tectonic": _find_binary(tectonic_candidates, ("tectonic",)),
        "xelatex": _find_binary([], ("xelatex",)),
    }
    binaries: dict[str, dict[str, Any]] = {
        name: {"available": path is not None, "path": path}
        for name, path in binaries_raw.items()
    }
    env_cache = (os.environ.get("TECTONIC_CACHE_DIR") or "").strip()
    fallback_cache = Path(r"D:\Tectonic\cache")
    if env_cache:
        tectonic_cache_dir: str | None = env_cache
    elif fallback_cache.is_dir():
        tectonic_cache_dir = str(fallback_cache)
    else:
        tectonic_cache_dir = None
    binaries["tectonic"]["cache_dir"] = tectonic_cache_dir
    binaries["tectonic"]["cache_ready"] = bool(tectonic_cache_dir and Path(tectonic_cache_dir).is_dir())

    env_info = {
        "GEMINI_API_KEY_configured": bool(
            os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        ),
    }

    onnx_models = _probe_onnx_models(proj)

    pkg_ok = lambda name: bool(packages[name]["installed"])
    bin_ok = lambda name: bool(binaries[name]["available"])
    capabilities = {
        "poster_2k_psd": pkg_ok("playwright") and pkg_ok("psd-tools"),
        "docx_omml": pkg_ok("python-docx") and bin_ok("pandoc"),
        "xlsx_tables": pkg_ok("openpyxl"),
        "pdf_publish": pkg_ok("playwright") and pkg_ok("PyMuPDF"),
        "latex_compile": bin_ok("tectonic") or bin_ok("xelatex"),
        "scientific_figures": pkg_ok("matplotlib"),
        "ui_render_audit": pkg_ok("playwright") and pkg_ok("Pillow"),
        "cutout_psd": pkg_ok("psd-tools") and pkg_ok("opencv-python-headless") and (
            pkg_ok("rembg") or (pkg_ok("onnxruntime") and bool(onnx_models["ready"]))
        ),
        "ai_api": pkg_ok("google-genai") and env_info["GEMINI_API_KEY_configured"],
        "stats_engine": pkg_ok("scipy") and pkg_ok("numpy"),
        "diagram_layout": pkg_ok("networkx") and pkg_ok("matplotlib") and pkg_ok("numpy"),
        "figure_composer": pkg_ok("matplotlib") and pkg_ok("PyMuPDF") and pkg_ok("Pillow") and pkg_ok("numpy"),
        "academic_poster": pkg_ok("playwright") and pkg_ok("PyMuPDF") and pkg_ok("Pillow"),
        "brand_guide": pkg_ok("playwright") and pkg_ok("PyMuPDF"),
        "thesis_audit_fix": pkg_ok("python-docx") and pkg_ok("PyMuPDF"),
        "project_bundle": pkg_ok("playwright") and pkg_ok("python-docx") and pkg_ok("PyMuPDF") and pkg_ok("matplotlib"),
    }

    report: dict[str, Any] = {
        "ok": python_info["ok"],
        "version": VERSION,
        "project": str(proj),
        "python": python_info,
        "packages": packages,
        "binaries": binaries,
        "env": env_info,
        "onnx_models": onnx_models,
        "capabilities": capabilities,
    }
    if task is not None:
        task_key = str(task).strip().lower()
        if task_key not in _TASK_REQUIREMENTS:
            raise ValueError(
                f"未知任务：{task!r}，可选：{', '.join(_DOCTOR_TASK_CHOICES)}。"
            )
        req = _TASK_REQUIREMENTS[task_key]
        missing_for_task: list[str] = []
        if not python_info["ok"]:
            missing_for_task.append("python>=3.11")
        for cap_name in req["capabilities"]:
            if not capabilities.get(cap_name, False):
                missing_for_task.append(cap_name)
        for pkg_name in req["packages"]:
            if not packages.get(pkg_name, {}).get("installed", False):
                missing_for_task.append(pkg_name)
        task_ready = not missing_for_task
        report["task"] = task_key
        report["task_ready"] = task_ready
        report["missing_for_task"] = missing_for_task
        report["install_hint"] = (
            ""
            if task_ready
            else f'"{python_info["executable"]}" "{Path(__file__).resolve()}" --mode {req["mode"]}'
        )
    return report


def main(argv: list[str] | None = None) -> int:
    configure_utf8_stdio()

    parser = argparse.ArgumentParser(description="在项目内准备 yf-design 海报、PSD、抠图、Office/PDF、科研配图与 LaTeX 运行环境。")
    parser.add_argument("project", type=Path, nargs="?", default=Path.cwd(), help="项目目录")
    parser.add_argument(
        "--mode",
        choices=("all", "poster", "psd", "cutout", "office", "ai", "latex"),
        default="all",
        help="poster 海报/PDF渲染，psd 已有蒙版分层，cutout 自动抠图，office DOCX/XLSX/PDF/图表，ai Gemini生图，latex 单文件Tectonic，all 全部Python能力",
    )
    parser.add_argument("--refresh", action="store_true", help="重新检查并安装当前模式的依赖")
    parser.add_argument("--system-site-packages", action="store_true", help="复用宿主 Python 已安装的第三方包以加速初始化")
    parser.add_argument("--doctor", action="store_true", help="纯只读检查 Python、依赖包、外部工具、密钥配置与能力就绪度（不执行任何安装）")
    parser.add_argument(
        "--task",
        choices=_DOCTOR_TASK_CHOICES,
        default=None,
        help="配合 --doctor 按任务检查就绪状态并按 task_ready 返回退出码（0 就绪 / 1 缺失）",
    )
    parser.add_argument("--json", action="store_true", help="配合 --doctor 以 JSON 格式输出环境自检报告")
    parser.add_argument(
        "--audit-arch",
        action="store_true",
        help="配合 --doctor 执行 AST 架构守卫与冷启动性能审计（未开启时不改变既有输出）",
    )
    args = parser.parse_args(argv)

    if args.doctor:
        report = run_doctor(args.project, task=args.task)
        if args.audit_arch:
            import _perf_audit

            report["architecture_audit"] = _perf_audit.audit_architecture(include_cold_start=True)
        if args.json:
            print(json.dumps(report, ensure_ascii=False, indent=2))
        else:
            py = report["python"]
            print(f"yf-design v{report['version']}")
            print(f"Python：{py['version']} ({'OK' if py['ok'] else 'LOW'}) - {py['executable']}")
            ready = [k for k, v in report["capabilities"].items() if v]
            missing = [k for k, v in report["capabilities"].items() if not v]
            print(f"已就绪能力 ({len(ready)})：{', '.join(ready) or '无'}")
            print(f"待安装能力 ({len(missing)})：{', '.join(missing) or '无'}")
            onnx_info = report.get("onnx_models") or {}
            if onnx_info.get("ready"):
                print(f"原生 ONNX 抠图模型：{', '.join(onnx_info['models'].keys())}")
            elif onnx_info.get("download_hint"):
                print(f"原生 ONNX 抠图指引：{onnx_info['download_hint']}")
                print(f"离线降级说明：{onnx_info.get('offline_fallback', '')}")
            if "architecture_audit" in report:
                arch = report["architecture_audit"]
                arch_status = "OK" if arch["ok"] else "FAIL"
                print(
                    f"架构审计：{arch_status} "
                    f"(scripts={arch['script_count']}, errors={arch['error_count']})"
                )
            print(f"GEMINI_API_KEY_configured：{report['env']['GEMINI_API_KEY_configured']}")
            if args.task is not None:
                status = "READY" if report["task_ready"] else "MISSING"
                print(f"任务 {report['task']}：{status}")
                if report["missing_for_task"]:
                    print(f"缺失项：{', '.join(report['missing_for_task'])}")
                    print(f"安装建议：{report['install_hint']}")
        if args.task is not None:
            return 0 if report["task_ready"] else 1
        return 0 if report["python"]["ok"] else 1

    if sys.version_info < (3, 11):
        parser.error("初始化需要 Python 3.11 或更新版本。")
    project = args.project.resolve()
    runtime = (project / ".yf-design-runtime").resolve()
    if not runtime.is_relative_to(project):
        parser.error("运行环境须留在当前项目内。")

    if args.mode == "latex":
        try:
            tectonic_bin = install_tectonic(runtime / "bin")
        except (OSError, RuntimeError) as exc:
            parser.exit(1, f"yf-design LaTeX(Tectonic) 初始化失败：{exc}\n")
        print(f"Tectonic：{tectonic_bin}")
        return 0

    browser = args.mode in ("all", "poster")
    model = args.mode in ("all", "cutout")
    python = runtime / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    cache = runtime / "models"

    packages_list: list[str] = []
    if args.mode in ("all", "poster", "psd", "cutout"):
        packages_list.append(PSD_PACKAGE)
    if browser:
        packages_list.append(BROWSER_PACKAGE)
    if args.mode in ("all", "psd", "cutout"):
        packages_list.append(INPAINT_PACKAGE)
    if model:
        packages_list.append(MODEL_PACKAGE)
    if args.mode in ("all", "office"):
        packages_list.extend(OFFICE_PACKAGES)
    if args.mode == "ai":
        packages_list.extend(AI_PACKAGES)
    packages = tuple(dict.fromkeys(packages_list))

    stamp = runtime / ".stamp"
    model_path = cache / "models/birefnet-general-lite/birefnet-general-lite.onnx"
    try:
        runtime.mkdir(parents=True, exist_ok=True)
        cached = (not args.refresh and python.is_file() and stamp.is_file()
                  and (not model or model_path.is_file())
                  and stamp.read_bytes() == install_signature(python, packages, args.mode).encode("ascii"))
        if not cached:
            stamp.unlink(missing_ok=True)
            if not python.is_file():
                import venv
                venv.create(runtime, with_pip=True, system_site_packages=args.system_site_packages)
            if packages:
                subprocess.run([str(python), "-m", "pip", "install", "--disable-pip-version-check", *packages], check=True)
            if browser:
                subprocess.run([str(python), "-m", "playwright", "install", "chromium"], check=True)
            if model:
                download_model = (
                    "from rembg.sessions.birefnet_general_lite import BiRefNetSessionGeneralLite; "
                    "print(BiRefNetSessionGeneralLite.download_models())"
                )
                subprocess.run([str(python), "-c", download_model], env={**os.environ, "U2NET_HOME": str(cache)}, check=True)
            save_stamp(stamp, install_signature(python, packages, args.mode))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"yf-design 初始化失败：{exc}\n")
    print(f"Python：{python}")
    if model:
        print(f"抠图模型缓存：{cache}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
