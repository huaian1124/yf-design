"""yf-design 共享纯标准库基础设施（零顶层重导入，毫秒级加载）。"""
from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sys
import atexit
from functools import lru_cache
import gc
import os
import threading
from typing import Any

VERSION = "5.56.0"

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


@lru_cache(maxsize=8)
def find_system_font(*, cjk: bool = False) -> Path | None:
    """跨 Windows / Linux / macOS 探测真实存在的字体文件。"""
    candidates = _CJK_FONT_CANDIDATES if cjk else (*_LATIN_FONT_CANDIDATES, *_CJK_FONT_CANDIDATES)
    for raw in candidates:
        p = Path(raw)
        if p.is_file():
            return p
    return None


def release_memory() -> int:
    """触发垃圾回收，供批处理管线在任务间释放内存。"""
    return gc.collect()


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


_CHANNEL_UNSET: object = object()
_RESOLVED_CHROMIUM_CHANNEL: Any = _CHANNEL_UNSET
_POOL_LOCK = threading.RLock()
_POOL_PW: Any = None
_POOL_BROWSER: Any = None
_POOL_ATEXIT_REGISTERED = False


def _normalize_channel(value: str) -> str | None:
    cleaned = value.strip()
    if not cleaned or cleaned.lower() in ("none", "default", "chromium"):
        return None
    return cleaned


def _candidate_chromium_channels() -> list[str | None]:
    candidates: list[str | None] = []
    env_raw = os.environ.get("YF_CHROMIUM_CHANNEL")
    if env_raw is not None and env_raw.strip():
        candidates.append(_normalize_channel(env_raw))
    if _RESOLVED_CHROMIUM_CHANNEL is not _CHANNEL_UNSET:
        cached = _RESOLVED_CHROMIUM_CHANNEL
        if cached not in candidates:
            candidates.append(cached)
    for ch in (None, "chrome", "msedge"):
        if ch not in candidates:
            candidates.append(ch)
    return candidates


def _launch_chromium(playwright: Any) -> Any:
    """启动无头 Chromium（强制灰度抗锯齿），并缓存首个可用 channel。"""
    global _RESOLVED_CHROMIUM_CHANNEL
    from playwright.sync_api import Error

    errors: list[str] = []
    for channel in _candidate_chromium_channels():
        try:
            # 透明图层和整张预览统一用灰度抗锯齿，避免叠合后字边出现彩边。
            browser = playwright.chromium.launch(channel=channel, args=["--disable-lcd-text"])
            _RESOLVED_CHROMIUM_CHANNEL = channel
            return browser
        except Error as exc:
            errors.append(str(exc).split("\n", 1)[0])
    raise RuntimeError(f"Chromium 未能启动：{' / '.join(errors)}")


def _is_browser_connected(browser: Any) -> bool:
    if browser is None:
        return False
    try:
        return bool(browser.is_connected())
    except Exception:
        return False


def _close_pool_unlocked() -> None:
    global _POOL_PW, _POOL_BROWSER
    browser = _POOL_BROWSER
    pw = _POOL_PW
    _POOL_BROWSER = None
    _POOL_PW = None
    if browser is not None:
        try:
            browser.close()
        except Exception:
            pass
    if pw is not None:
        try:
            pw.stop()
        except Exception:
            pass


def close_pooled_browser() -> None:
    """显式关闭并释放进程级预热 Chromium 浏览器池。"""
    with _POOL_LOCK:
        _close_pool_unlocked()


def _should_use_pool(pooled: bool | None) -> bool:
    if pooled is not None:
        return bool(pooled)
    raw = os.environ.get("YF_BROWSER_POOL", "").strip().lower()
    return raw not in ("0", "false", "no", "off")


class _PooledBrowserProxy:
    """进程级共享 Chromium 代理：透传全部属性/方法，但 .close() 为安全空操作。"""

    def __init__(self, browser: Any) -> None:
        self._browser = browser
        self._tracked_contexts: list[Any] = []
        self._tracked_pages: list[Any] = []

    def new_context(self, *args: Any, **kwargs: Any) -> Any:
        ctx = self._browser.new_context(*args, **kwargs)
        self._tracked_contexts.append(ctx)
        return ctx

    def new_page(self, *args: Any, **kwargs: Any) -> Any:
        page = self._browser.new_page(*args, **kwargs)
        self._tracked_pages.append(page)
        return page

    def close(self) -> None:
        # 禁止调用方提前关闭共享浏览器；由 close_pooled_browser() / atexit 统一回收。
        return None

    def _close_tracked(self) -> None:
        while self._tracked_pages:
            page = self._tracked_pages.pop()
            try:
                page.close()
            except Exception:
                pass
        while self._tracked_contexts:
            ctx = self._tracked_contexts.pop()
            try:
                ctx.close()
            except Exception:
                pass

    def __getattr__(self, name: str) -> Any:
        return getattr(self._browser, name)

    def __repr__(self) -> str:
        return f"<_PooledBrowserProxy {self._browser!r}>"


def _ensure_pooled_browser() -> Any:
    global _POOL_PW, _POOL_BROWSER, _POOL_ATEXIT_REGISTERED
    from playwright.sync_api import sync_playwright

    with _POOL_LOCK:
        if _POOL_BROWSER is not None and _is_browser_connected(_POOL_BROWSER):
            return _POOL_BROWSER
        _close_pool_unlocked()
        pw = sync_playwright().start()
        try:
            browser = _launch_chromium(pw)
        except Exception:
            try:
                pw.stop()
            except Exception:
                pass
            raise
        _POOL_PW = pw
        _POOL_BROWSER = browser
        if not _POOL_ATEXIT_REGISTERED:
            atexit.register(close_pooled_browser)
            _POOL_ATEXIT_REGISTERED = True
        return _POOL_BROWSER


@contextmanager
def open_browser(pooled: bool | None = None) -> Iterator[Any]:
    """懒加载启动无头 Chromium（强制灰度抗锯齿以防透明叠合彩边）。

    默认启用进程级预热浏览器池以消除重复冷启动开销；可通过 ``pooled=False``
    或环境变量 ``YF_BROWSER_POOL=0`` 切换为每次独立启停。
    """
    from playwright.sync_api import Error, sync_playwright

    if _should_use_pool(pooled):
        browser = _ensure_pooled_browser()
        proxy = _PooledBrowserProxy(browser)
        try:
            yield proxy
        except Error as exc:
            raise RuntimeError(str(exc)) from exc
        finally:
            proxy._close_tracked()
        return

    with _POOL_LOCK:
        existing_pw = _POOL_PW
    if existing_pw is not None:
        browser = _launch_chromium(existing_pw)
        try:
            yield browser
        except Error as exc:
            raise RuntimeError(str(exc)) from exc
        finally:
            try:
                browser.close()
            except Exception:
                pass
        return

    with sync_playwright() as playwright:
        browser = _launch_chromium(playwright)
        try:
            yield browser
        except Error as exc:
            raise RuntimeError(str(exc)) from exc
        finally:
            try:
                browser.close()
            except Exception:
                pass
