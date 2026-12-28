"""yf-design 共享纯标准库基础设施（零顶层重导入，毫秒级加载）。"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
from typing import Any

VERSION = "5.23.0"

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]")

_CJK_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Light.ttc",
)

_LATIN_FONT_CANDIDATES: tuple[str, ...] = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
)


def configure_utf8_stdio() -> None:
    """安全将 stdout 与 stderr 切换为 UTF-8，忽略不支持 reconfigure 的流或异常。"""
    for stream in (sys.stdout, sys.stderr):
        reconfig = getattr(stream, "reconfigure", None)
        if callable(reconfig):
            try:
                reconfig(encoding="utf-8")
            except Exception:
                pass


def has_cjk(text: Any) -> bool:
    """检测文本中是否包含 CJK 汉字或全角标点。"""
    return bool(text) and bool(CJK_RE.search(str(text)))


def find_system_font(*, cjk: bool = False) -> Path | None:
    """跨 Windows / Linux / macOS 探测真实存在的字体文件。"""
    candidates = _CJK_FONT_CANDIDATES if cjk else (*_LATIN_FONT_CANDIDATES, *_CJK_FONT_CANDIDATES)
    for raw in candidates:
        p = Path(raw)
        if p.is_file():
            return p
    return None


def read_json(path: Path) -> Any:
    """以 utf-8-sig 安全读取 JSON 文件。"""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: Any) -> Path:
    """自动创建父目录并以 UTF-8 格式化写入 JSON 文件。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def import_pymupdf() -> Any:
    """懒加载 PyMuPDF（兼容 pymupdf 与 fitz 两种包名）。"""
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf
    return pymupdf


def count_pdf_pages(pdf_path: Path) -> int:
    """通过 PyMuPDF 安全读取 PDF 页数并释放句柄。"""
    pymupdf = import_pymupdf()
    doc = pymupdf.open(str(pdf_path))
    try:
        return int(doc.page_count)
    finally:
        doc.close()


@contextmanager
def open_browser() -> Iterator[Any]:
    """懒加载启动无头 Chromium（强制灰度抗锯齿以防透明叠合彩边）。"""
    from playwright.sync_api import Error, sync_playwright

    with sync_playwright() as playwright:
        errors = []
        browser = None
        for channel in (None, "chrome", "msedge"):
            try:
                # 透明图层和整张预览统一用灰度抗锯齿，避免叠合后字边出现彩边。
                browser = playwright.chromium.launch(channel=channel, args=["--disable-lcd-text"])
                break
            except Error as exc:
                errors.append(str(exc).split("\n", 1)[0])
        if browser is None:
            raise RuntimeError(f"Chromium 未能启动：{' / '.join(errors)}")
        try:
            yield browser
        except Error as exc:
            raise RuntimeError(str(exc)) from exc
        finally:
            browser.close()
