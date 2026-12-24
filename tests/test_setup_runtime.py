from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "yf-design" / "scripts"))

import setup_runtime


class SetupRuntimeTests(unittest.TestCase):
    def test_modes_prepare_browser_model_and_office_only_when_needed(self) -> None:
        modes = (
            ("poster", True, False, True, False),
            ("psd", False, False, True, False),
            ("cutout", False, True, True, False),
            ("office", False, False, False, True),
            (None, True, True, True, True),
        )
        for mode, browser, model, has_psd, has_office in modes:
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as folder:
                args = ["setup_runtime.py", folder] + (["--mode", mode] if mode else [])
                stdout = StringIO()
                with (patch.object(sys, "argv", args), patch.object(setup_runtime.venv, "create"),
                      patch.object(setup_runtime.subprocess, "run") as run, redirect_stdout(stdout)):
                    self.assertEqual(setup_runtime.main(), 0)

                commands = [call.args[0] for call in run.call_args_list]
                self.assertEqual("psd-tools>=1.27,<2" in commands[0], has_psd)
                self.assertEqual("playwright>=1.50,<2" in commands[0], browser)
                self.assertEqual("rembg[cpu]==2.0.88" in commands[0], model)
                self.assertEqual("python-docx>=1.1,<2" in commands[0], has_office)
                self.assertEqual(len(commands), 1 + browser + model)
                self.assertEqual(any("playwright" in cmd and "chromium" in cmd for cmd in commands), browser)
                if model:
                    cache = Path(folder) / ".yf-design-runtime" / "models"
                    self.assertEqual(Path(run.call_args.kwargs["env"]["U2NET_HOME"]), cache)
                self.assertEqual("抠图模型缓存" in stdout.getvalue(), model)

    def test_latex_mode_invokes_tectonic_installer(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            fake_bin = Path(folder) / ".yf-design-runtime" / "bin" / "tectonic"
            stdout = StringIO()
            with (patch.object(sys, "argv", ["setup_runtime.py", folder, "--mode", "latex"]),
                  patch.object(setup_runtime, "install_tectonic", return_value=fake_bin) as inst,
                  redirect_stdout(stdout)):
                self.assertEqual(setup_runtime.main(), 0)
            inst.assert_called_once()
            self.assertIn("Tectonic", stdout.getvalue())

    def test_poster_and_psd_modes_reject_python_310_before_install(self) -> None:
        for mode in ("poster", "psd", "office"):
            args = ["setup_runtime.py", "--mode", mode]
            with (self.subTest(mode=mode), patch.object(sys, "argv", args),
                  patch.object(sys, "version_info", (3, 10, 0)), patch.object(setup_runtime.venv, "create") as create,
                  patch.object(setup_runtime.subprocess, "run") as run, redirect_stderr(StringIO()),
                  redirect_stdout(StringIO())):
                with self.assertRaises(SystemExit) as error:
                    setup_runtime.main()
                self.assertEqual(error.exception.code, 2)
                create.assert_not_called()
                run.assert_not_called()

    def test_repeated_setup_reuses_success_and_refreshes_after_dependency_removal(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / ".yf-design-runtime"
            binary = path / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
            binary.parent.mkdir(parents=True)
            binary.touch()
            metadata = path / ("Lib/site-packages/fixture-1.dist-info" if sys.platform == "win32"
                               else "lib/python3.12/site-packages/fixture-1.dist-info")
            metadata.mkdir(parents=True)
            (metadata / "METADATA").write_text("Name: Fixture", encoding="utf-8")
            args = ["setup_runtime.py", folder, "--mode", "psd"]
            with (patch.object(sys, "argv", args), patch.object(setup_runtime.subprocess, "run") as run,
                  redirect_stdout(StringIO())):
                self.assertEqual(setup_runtime.main(), 0)
                self.assertEqual(setup_runtime.main(), 0)
                self.assertEqual(run.call_count, 1)
                (metadata / "METADATA").unlink()
                self.assertEqual(setup_runtime.main(), 0)
                self.assertEqual(run.call_count, 2)
                args.append("--refresh")
                self.assertEqual(setup_runtime.main(), 0)
                self.assertEqual(run.call_count, 3)


if __name__ == "__main__":
    unittest.main()
