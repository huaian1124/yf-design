"""yf-design v5.53.0 Pillar 1 验收测试：进程级预热浏览器池、渠道缓存与内存回收。"""
from __future__ import annotations

import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import _common  # noqa: E402


class BrowserPoolAndMemTests(unittest.TestCase):
    @classmethod
    def tearDownClass(cls) -> None:
        _common.close_pooled_browser()

    def test_01_find_system_font_cached_latin_and_cjk(self) -> None:
        _common.find_system_font.cache_clear()
        latin_1 = _common.find_system_font(cjk=False)
        latin_2 = _common.find_system_font(cjk=False)
        cjk_1 = _common.find_system_font(cjk=True)
        cjk_2 = _common.find_system_font(cjk=True)
        self.assertEqual(latin_1, latin_2)
        self.assertEqual(cjk_1, cjk_2)
        info = _common.find_system_font.cache_info()
        self.assertGreaterEqual(info.hits, 2)
        self.assertLessEqual(info.misses, 2)
        if latin_1 is not None:
            self.assertTrue(latin_1.is_file())
        if cjk_1 is not None:
            self.assertTrue(cjk_1.is_file())

    def test_02_release_memory_runs_cleanly(self) -> None:
        collected = _common.release_memory()
        self.assertIsInstance(collected, int)
        self.assertGreaterEqual(collected, 0)

    def test_03_pooled_browser_reuses_instance_and_isolates_contexts(self) -> None:
        origin = "http://pool-test.local/"
        html = "<!doctype html><html><body>ok</body></html>"

        with _common.open_browser() as b1:
            raw_1 = b1._browser
            self.assertTrue(b1.is_connected())
            ctx1 = b1.new_context()
            page1 = ctx1.new_page()
            page1.route(origin, lambda route: route.fulfill(status=200, content_type="text/html", body=html))
            page1.goto(origin)
            page1.evaluate("() => { localStorage.setItem('k', 'v1'); document.cookie = 'c=1; path=/'; }")
            self.assertEqual(page1.evaluate("() => localStorage.getItem('k')"), "v1")
            ctx1.close()

        with _common.open_browser() as b2:
            raw_2 = b2._browser
            self.assertIs(raw_1, raw_2)
            self.assertTrue(b2.is_connected())
            ctx2 = b2.new_context()
            page2 = ctx2.new_page()
            page2.route(origin, lambda route: route.fulfill(status=200, content_type="text/html", body=html))
            page2.goto(origin)
            self.assertIsNone(page2.evaluate("() => localStorage.getItem('k')"))
            self.assertEqual(page2.evaluate("() => document.cookie"), "")
            ctx2.close()

    def test_04_proxy_close_is_noop_and_preserves_pool(self) -> None:
        with _common.open_browser() as b1:
            raw_1 = b1._browser
            self.assertIsNone(b1.close())
            self.assertTrue(raw_1.is_connected())

        with _common.open_browser() as b2:
            self.assertIs(b2._browser, raw_1)
            self.assertTrue(b2.is_connected())

    def test_05_close_pooled_browser_tears_down_and_relaunches(self) -> None:
        with _common.open_browser() as b1:
            raw_1 = b1._browser
            self.assertTrue(raw_1.is_connected())

        _common.close_pooled_browser()
        self.assertIsNone(_common._POOL_BROWSER)
        self.assertFalse(raw_1.is_connected())

        with _common.open_browser() as b2:
            raw_2 = b2._browser
            self.assertIsNot(raw_2, raw_1)
            self.assertTrue(raw_2.is_connected())

    def test_06_open_browser_pooled_false_closes_on_exit(self) -> None:
        with _common.open_browser(pooled=False) as isolated:
            self.assertFalse(isinstance(isolated, _common._PooledBrowserProxy))
            self.assertTrue(isolated.is_connected())
        self.assertFalse(isolated.is_connected())

    def test_07_env_var_yf_browser_pool_zero_opts_out(self) -> None:
        with mock.patch.dict(os.environ, {"YF_BROWSER_POOL": "0"}):
            with _common.open_browser() as isolated:
                self.assertFalse(isinstance(isolated, _common._PooledBrowserProxy))
                self.assertTrue(isolated.is_connected())
        self.assertFalse(isolated.is_connected())

    def test_08_self_healing_relaunches_disconnected_browser(self) -> None:
        with _common.open_browser() as b1:
            raw_1 = b1._browser
            self.assertTrue(raw_1.is_connected())

        raw_1.close()
        self.assertFalse(raw_1.is_connected())

        with _common.open_browser() as b2:
            raw_2 = b2._browser
            self.assertIsNot(raw_2, raw_1)
            self.assertTrue(raw_2.is_connected())

    def test_09_channel_cache_and_env_override(self) -> None:
        with _common.open_browser() as b:
            self.assertTrue(b.is_connected())
        self.assertIsNot(_common._RESOLVED_CHROMIUM_CHANNEL, _common._CHANNEL_UNSET)

        with mock.patch.dict(os.environ, {"YF_CHROMIUM_CHANNEL": "chrome"}):
            candidates = _common._candidate_chromium_channels()
            self.assertEqual(candidates[0], "chrome")

        with mock.patch.dict(os.environ, {"YF_CHROMIUM_CHANNEL": "none"}):
            candidates = _common._candidate_chromium_channels()
            self.assertIsNone(candidates[0])

    def test_10_three_sequential_pooled_renders_under_8s(self) -> None:
        with _common.open_browser() as warm:
            self.assertTrue(warm.is_connected())

        start = time.perf_counter()
        for idx in range(3):
            with _common.open_browser() as b:
                page = b.new_page(viewport={"width": 320, "height": 180})
                page.set_content(f"<!doctype html><html><body><h1>Render {idx}</h1></body></html>")
                text = page.locator("h1").inner_text()
                self.assertEqual(text, f"Render {idx}")
        elapsed_ms = (time.perf_counter() - start) * 1000.0
        self.assertLess(elapsed_ms, 8000.0, f"3 sequential pooled renders took {elapsed_ms:.1f}ms")


if __name__ == "__main__":
    unittest.main()
