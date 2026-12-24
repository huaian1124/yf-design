"""yf-design 分能力项目运行环境初始化（poster / psd / cutout / office / ai / latex / all）。"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from tempfile import NamedTemporaryFile
import urllib.request
import venv
import zipfile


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
    urllib.request.urlretrieve(asset_url, archive)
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
    archive.unlink(missing_ok=True)
    if not target.is_file():
        raise RuntimeError("解压 Tectonic 失败，未找到可执行文件。")
    return target


def main(argv: list[str] | None = None) -> int:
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
    args = parser.parse_args(argv)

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
