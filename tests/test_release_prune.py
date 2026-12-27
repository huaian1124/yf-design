"""tools/release.py 自动清理机制单元测试（仅留最近 N 版验证目录与 GitHub Releases，严禁删 Git Tags）。"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import release  # noqa: E402


class ReleaseAutoPruneTests(unittest.TestCase):
    def test_01_parse_semver_key_handles_dotted_and_compact_names(self) -> None:
        self.assertEqual(release.parse_semver_key("v5.11.0"), (5, 11, 0))
        self.assertEqual(release.parse_semver_key("v5.10.0"), (5, 10, 0))
        self.assertEqual(release.parse_semver_key("v5.9.0"), (5, 9, 0))
        self.assertEqual(release.parse_semver_key("5110"), (5, 11, 0))
        self.assertEqual(release.parse_semver_key("5100"), (5, 10, 0))
        self.assertEqual(release.parse_semver_key("590"), (5, 9, 0))
        self.assertEqual(release.parse_semver_key("410"), (4, 1, 0))
        self.assertGreater(release.parse_semver_key("5100"), release.parse_semver_key("590"))
        self.assertGreater(release.parse_semver_key("5110"), release.parse_semver_key("5100"))
        self.assertIsNone(release.parse_semver_key("latest"))

    def test_02_prune_local_verify_dirs_keeps_latest_two_and_protects_repo(self) -> None:
        with tempfile.TemporaryDirectory(prefix="yf-prune-local-") as td:
            root = Path(td)
            # 模拟主仓库与无关目录 + 5 个版本验证目录
            (root / "yf-design").mkdir()
            (root / "yf-design" / "keep.txt").write_text("repo", encoding="utf-8")
            (root / "other-project").mkdir()
            for name in (
                "yf-design-v410-dogfood",
                "yf-design-v580-verify",
                "yf-design-v590-verify",
                "yf-design-v5100-verify",
                "yf-design-v5110-verify",
            ):
                d = root / name
                d.mkdir()
                (d / "sample.bin").write_bytes(b"0" * 4096)

            # Dry-run 不删除任何目录
            dry = release.prune_local_verify_dirs(root, keep=2, dry_run=True)
            self.assertEqual(dry["deleted_count"], 3)
            self.assertEqual([Path(p).name for p in dry["kept"]], ["yf-design-v5110-verify", "yf-design-v5100-verify"])
            self.assertTrue((root / "yf-design-v590-verify").is_dir())

            # 真实清理：仅留 v5110 与 v5100，保护主仓库与无关目录
            res = release.prune_local_verify_dirs(root, keep=2, dry_run=False)
            self.assertTrue(res["ok"])
            self.assertEqual(res["deleted_count"], 3)
            self.assertTrue((root / "yf-design").is_dir())
            self.assertTrue((root / "other-project").is_dir())
            self.assertTrue((root / "yf-design-v5110-verify").is_dir())
            self.assertTrue((root / "yf-design-v5100-verify").is_dir())
            self.assertFalse((root / "yf-design-v590-verify").exists())
            self.assertFalse((root / "yf-design-v580-verify").exists())
            self.assertFalse((root / "yf-design-v410-dogfood").exists())

    def test_03_prune_github_releases_keeps_latest_two_and_never_deletes_tags(self) -> None:
        fake_list = json.dumps([
            {"tagName": "v5.9.0", "publishedAt": "2026-12-26T15:00:00Z"},
            {"tagName": "v5.11.0", "publishedAt": "2026-12-26T16:40:00Z"},
            {"tagName": "v4.0.0", "publishedAt": "2026-12-25T05:30:00Z"},
            {"tagName": "v5.10.0", "publishedAt": "2026-12-26T16:00:00Z"},
        ])
        calls: list[list[str]] = []

        def _fake_run(cmd, **kwargs):
            calls.append(list(cmd))
            m = mock.Mock()
            m.returncode = 0
            m.stdout = fake_list if "list" in cmd else ""
            m.stderr = ""
            return m

        with mock.patch.object(release.subprocess, "run", side_effect=_fake_run):
            res = release.prune_github_releases("owner/repo", keep=2, dry_run=False, env={})

        self.assertTrue(res["ok"])
        self.assertTrue(res["preserved_git_tags"])
        self.assertEqual(res["kept"], ["v5.11.0", "v5.10.0"])
        self.assertEqual(res["deleted"], ["v5.9.0", "v4.0.0"])
        delete_cmds = [c for c in calls if "delete" in c]
        self.assertEqual(len(delete_cmds), 2)
        for cmd in delete_cmds:
            self.assertNotIn("--cleanup-tag", cmd, "严禁传 --cleanup-tag，必须保留全部历史 Git Tags")
            self.assertIn("--yes", cmd)


if __name__ == "__main__":
    unittest.main()
