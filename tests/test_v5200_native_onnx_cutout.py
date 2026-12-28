"""yf-design v5.20.0 单元测试：零新增重依赖原生 ONNX 深度学习抠图引擎与 setup_runtime --doctor 探测。"""
from __future__ import annotations

from contextlib import redirect_stdout
import hashlib
from io import BytesIO, StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw
from psd_tools import PSDImage

REPO = Path(__file__).resolve().parents[1]
SCRIPTS = REPO / "yf-design" / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import image_to_psd
import setup_runtime


class _FakeResponse:
    def __init__(self, data: bytes, content_length: int | None = None) -> None:
        self._stream = BytesIO(data)
        self.headers = {}
        if content_length is not None:
            self.headers["Content-Length"] = str(content_length)

    def read(self, n: int = -1) -> bytes:
        return self._stream.read(n)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._stream.close()


def _make_fake_ort(captured: list[dict[str, object]], *, multi_output: bool = False):
    class _FakeSessionOptions:
        def __init__(self) -> None:
            self.intra_op_num_threads = 0
            self.inter_op_num_threads = 0
            self.graph_optimization_level = None

    class _FakeGraphOpt:
        ORT_ENABLE_ALL = "ORT_ENABLE_ALL"

    class _FakeSession:
        def __init__(self, model_path: str, sess_options=None, providers=None) -> None:
            self.model_path = model_path
            self.sess_options = sess_options
            self.providers = providers

        def get_inputs(self):
            return [SimpleNamespace(name="input_image")]

        def run(self, output_names, feed_dict):
            tensor = feed_dict["input_image"]
            _, _, h, w = tensor.shape
            captured.append({
                "model_path": self.model_path,
                "shape": tuple(tensor.shape),
                "dtype": str(tensor.dtype),
                "min": float(tensor.min()),
                "max": float(tensor.max()),
                "mean_c0": float(tensor[0, 0].mean()),
                "mean_c1": float(tensor[0, 1].mean()),
                "mean_c2": float(tensor[0, 2].mean()),
            })
            # 中心前景高值、四角背景低值
            if multi_output:
                # BiRefNet 输出 logits（供 sigmoid 激活）并取 output_index=-1
                logits = np.full((1, 1, h, w), -6.0, dtype=np.float32)
                logits[:, :, h // 4 : 3 * h // 4, w // 4 : 3 * w // 4] = 6.0
                dummy = np.zeros((1, 1, h, w), dtype=np.float32)
                return [dummy, logits]
            prob = np.zeros((1, 1, h, w), dtype=np.float32)
            prob[:, :, h // 4 : 3 * h // 4, w // 4 : 3 * w // 4] = 1.0
            return [prob]

    session_factory = Mock(side_effect=_FakeSession)
    ort_stub = SimpleNamespace(
        SessionOptions=_FakeSessionOptions,
        GraphOptimizationLevel=_FakeGraphOpt,
        InferenceSession=session_factory,
    )
    return ort_stub, session_factory


def _make_subject_image(path: Path, size: tuple[int, int] = (120, 80)) -> Image.Image:
    im = Image.new("RGB", size, (240, 240, 240))
    draw = ImageDraw.Draw(im)
    w, h = size
    draw.rectangle((w // 4, h // 4, 3 * w // 4, 3 * h // 4), fill=(210, 60, 45))
    im.save(path)
    return im


class V5200NativeOnnxCutoutTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="yf-v5200-onnx-")
        self.root = Path(self._tmp.name)
        image_to_psd._load_onnx_session.cache_clear()

    def tearDown(self) -> None:
        image_to_psd._load_onnx_session.cache_clear()
        self._tmp.cleanup()

    # 1. 模型注册表与 VALID_ENGINES 完整性
    def test_01_onnx_models_registry_and_valid_engines(self) -> None:
        self.assertIn("onnx", image_to_psd.VALID_ENGINES)
        self.assertEqual(image_to_psd.VALID_ENGINES, ("auto", "onnx", "rembg", "grabcut"))
        self.assertEqual(image_to_psd.DEFAULT_ONNX_MODEL, "birefnet-general-lite")
        self.assertEqual(
            image_to_psd.ONNX_MODEL_PRIORITY,
            ("birefnet-general-lite", "isnet-general-use", "u2netp"),
        )
        required_keys = {
            "filename",
            "aliases",
            "url",
            "input_size",
            "mean",
            "std",
            "apply_sigmoid",
            "output_index",
            "approx_mb",
            "desc",
        }
        for name in image_to_psd.ONNX_MODEL_PRIORITY:
            spec = image_to_psd.ONNX_MODELS[name]
            self.assertTrue(required_keys.issubset(spec.keys()), msg=name)
            self.assertTrue(spec["url"].startswith("https://"))
            self.assertEqual(len(spec["input_size"]), 2)
            self.assertEqual(len(spec["mean"]), 3)
            self.assertEqual(len(spec["std"]), 3)

        self.assertTrue(image_to_psd.ONNX_MODELS["birefnet-general-lite"]["apply_sigmoid"])
        self.assertEqual(image_to_psd.ONNX_MODELS["birefnet-general-lite"]["output_index"], -1)
        self.assertEqual(image_to_psd.ONNX_MODELS["birefnet-general-lite"]["input_size"], (1024, 1024))
        self.assertFalse(image_to_psd.ONNX_MODELS["isnet-general-use"]["apply_sigmoid"])
        self.assertEqual(image_to_psd.ONNX_MODELS["isnet-general-use"]["mean"], (0.5, 0.5, 0.5))
        self.assertEqual(image_to_psd.ONNX_MODELS["u2netp"]["input_size"], (320, 320))

    # 2. find_onnx_model 优先级、别名匹配与跳过 <1024B 空占位
    def test_02_find_onnx_model_priority_aliases_and_placeholder_skip(self) -> None:
        dir_a = self.root / "cache_a"
        dir_b = self.root / "cache_b"
        dir_a.mkdir()
        dir_b.mkdir()

        # <1024B 占位文件应被忽略
        tiny = dir_a / "birefnet-general-lite.onnx"
        tiny.write_bytes(b"x" * 128)
        with patch.object(image_to_psd, "onnx_search_dirs", return_value=[dir_a, dir_b]):
            self.assertIsNone(image_to_psd.find_onnx_model("birefnet-general-lite"))

            # 别名匹配：BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx
            alias_file = dir_b / "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx"
            alias_file.write_bytes(b"M" * 2048)
            self.assertEqual(image_to_psd.find_onnx_model("birefnet-general-lite"), alias_file)

            # models/<name>/<name>.onnx 子目录结构匹配
            nested = dir_a / "models" / "u2netp" / "u2netp.onnx"
            nested.parent.mkdir(parents=True, exist_ok=True)
            nested.write_bytes(b"U" * 2048)
            self.assertEqual(image_to_psd.find_onnx_model("u2netp"), nested)

            # list_cached_onnx_models 返回所有已发现模型
            cached = image_to_psd.list_cached_onnx_models()
            self.assertEqual(cached["birefnet-general-lite"], str(alias_file))
            self.assertEqual(cached["u2netp"], str(nested))
            self.assertNotIn("isnet-general-use", cached)

        # 显式 model_path 优先命中
        explicit = self.root / "custom_model.onnx"
        explicit.write_bytes(b"E" * 64)
        self.assertEqual(image_to_psd.find_onnx_model("u2netp", model_path=explicit), explicit)

        # 非法模型名抛 ValueError
        with self.assertRaises(ValueError):
            image_to_psd.find_onnx_model("nonexistent-model")

    # 3. download_onnx_model 原子 .part 落盘、SHA-256 校验、缓存复用与截断清理
    def test_03_download_onnx_model_atomic_cache_and_truncated_cleanup(self) -> None:
        dest = self.root / "dl_cache"
        payload = b"ONNX_WEIGHT_DATA" * 70_000  # 1,120,000 bytes >= 1_000_000
        expected_sha = hashlib.sha256(payload).hexdigest()

        with patch.object(
            image_to_psd.urllib.request,
            "urlopen",
            return_value=_FakeResponse(payload, content_length=len(payload)),
        ) as mock_open:
            res1 = image_to_psd.download_onnx_model("u2netp", dest_dir=dest)
            self.assertTrue(res1["ok"])
            self.assertFalse(res1["cached"])
            self.assertEqual(res1["bytes"], len(payload))
            self.assertEqual(res1["sha256"], expected_sha)
            self.assertTrue(Path(res1["path"]).is_file())
            self.assertFalse((dest / "u2netp.onnx.part").exists())
            self.assertEqual(mock_open.call_count, 1)

            # 第二次调用复用缓存，不重新联网
            res2 = image_to_psd.download_onnx_model("u2netp", dest_dir=dest)
            self.assertTrue(res2["cached"])
            self.assertEqual(res2["sha256"], expected_sha)
            self.assertEqual(mock_open.call_count, 1)

        # 截断损坏响应：Content-Length 不匹配，抛错并清理 .part
        dest_bad = self.root / "dl_bad"
        truncated = b"Z" * 1_050_000
        with patch.object(
            image_to_psd.urllib.request,
            "urlopen",
            return_value=_FakeResponse(truncated, content_length=len(truncated) + 500),
        ):
            with self.assertRaises(ValueError):
                image_to_psd.download_onnx_model("isnet-general-use", dest_dir=dest_bad)
        self.assertFalse((dest_bad / "isnet-general-use.onnx").exists())
        self.assertFalse((dest_bad / "isnet-general-use.onnx.part").exists())

    # 4. onnx_subject_mask 验证三模型输入张量形状、归一化数值与软边尺寸还原
    def test_04_onnx_subject_mask_three_models_preprocessing_and_postprocessing(self) -> None:
        img = Image.new("RGB", (120, 80), (128, 128, 128))
        models_dir = self.root / "models"
        models_dir.mkdir()
        for name, spec in image_to_psd.ONNX_MODELS.items():
            (models_dir / spec["filename"]).write_bytes(b"O" * 2048)

        cases = [
            ("birefnet-general-lite", (1, 3, 1024, 1024), True, (128.0 / 255.0 - 0.485) / 0.229),
            ("isnet-general-use", (1, 3, 1024, 1024), False, (128.0 / 255.0 - 0.5) / 1.0),
            ("u2netp", (1, 3, 320, 320), False, (128.0 / 255.0 - 0.485) / 0.229),
        ]
        for model_name, expected_shape, multi_out, expected_c0 in cases:
            with self.subTest(model=model_name):
                image_to_psd._load_onnx_session.cache_clear()
                captured: list[dict[str, object]] = []
                ort_stub, _ = _make_fake_ort(captured, multi_output=multi_out)
                with (
                    patch.dict(sys.modules, {"onnxruntime": ort_stub}),
                    patch.object(image_to_psd, "onnx_search_dirs", return_value=[models_dir]),
                ):
                    mask = image_to_psd.onnx_subject_mask(img, model_name=model_name)

                self.assertEqual(mask.mode, "L")
                self.assertEqual(mask.size, (120, 80))
                self.assertEqual(len(captured), 1)
                self.assertEqual(captured[0]["shape"], expected_shape)
                self.assertEqual(captured[0]["dtype"], "float32")
                self.assertAlmostEqual(float(captured[0]["mean_c0"]), expected_c0, places=3)
                # 中心前景高值，角落背景低值
                self.assertGreater(mask.getpixel((60, 40)), 220)
                self.assertLess(mask.getpixel((5, 5)), 30)

    # 5. 无模型时显式 --engine onnx 抛清晰异常且不联网；auto 安全降级 grabcut
    def test_05_missing_model_explicit_onnx_error_and_auto_fallback_grabcut(self) -> None:
        empty_dir = self.root / "empty_models"
        empty_dir.mkdir()
        src = self.root / "subject.png"
        img = _make_subject_image(src)
        ort_stub, _ = _make_fake_ort([])

        with (
            patch.dict(sys.modules, {"rembg": None, "onnxruntime": ort_stub}),
            patch.object(image_to_psd, "onnx_search_dirs", return_value=[empty_dir]),
            patch.object(image_to_psd.urllib.request, "urlopen") as mock_open,
        ):
            with self.assertRaises(ValueError) as ctx:
                image_to_psd.subject_mask(img, engine="onnx")
            self.assertIn("download-model", str(ctx.exception))
            self.assertIn("grabcut", str(ctx.exception))
            mock_open.assert_not_called()

            self.assertEqual(image_to_psd.resolve_auto_engine(), ("grabcut", None))
            meta: dict[str, object] = {}
            psd_bytes = image_to_psd.convert_image(src, engine="auto", metadata=meta)
            self.assertEqual(meta["engine"], "grabcut")
            self.assertIn("GrabCut", str(meta.get("note", "")))
            psd = PSDImage.open(BytesIO(psd_bytes))
            self.assertEqual(psd.size, (120, 80))

    # 6. 有本地 ONNX 模型时 auto 自动优先走 onnx，产出 3 层可回读 PSD 且批量复用会话
    def test_06_convert_image_auto_prefers_onnx_and_reuses_session(self) -> None:
        models_dir = self.root / "onnx_ready"
        models_dir.mkdir()
        (models_dir / "u2netp.onnx").write_bytes(b"U" * 2048)

        src1 = self.root / "item1.png"
        src2 = self.root / "item2.png"
        _make_subject_image(src1, (100, 80))
        _make_subject_image(src2, (100, 80))

        captured: list[dict[str, object]] = []
        ort_stub, session_factory = _make_fake_ort(captured, multi_output=False)

        with (
            patch.dict(sys.modules, {"rembg": None, "onnxruntime": ort_stub}),
            patch.object(image_to_psd, "onnx_search_dirs", return_value=[models_dir]),
        ):
            self.assertEqual(image_to_psd.resolve_auto_engine(), ("onnx", "u2netp"))
            meta1: dict[str, object] = {}
            meta2: dict[str, object] = {}
            psd_bytes_1 = image_to_psd.convert_image(src1, engine="auto", metadata=meta1)
            psd_bytes_2 = image_to_psd.convert_image(src2, engine="auto", metadata=meta2)

        self.assertEqual(session_factory.call_count, 1)
        self.assertEqual(len(captured), 2)
        self.assertEqual(meta1["engine"], "onnx")
        self.assertEqual(meta1["onnx_model"], "u2netp")
        self.assertEqual(meta2["engine"], "onnx")
        self.assertEqual(meta2["onnx_model"], "u2netp")

        for raw in (psd_bytes_1, psd_bytes_2):
            psd = PSDImage.open(BytesIO(raw))
            self.assertEqual([layer.name for layer in psd], ["原图备份", "背景（修补）", "主体"])
            self.assertEqual(psd.size, (100, 80))

    # 7. setup_runtime.run_doctor() 探测 onnxruntime + 本地模型解锁 cutout_psd 且严守 16 键与 1 env 键契约
    def test_07_setup_runtime_doctor_onnx_probe_and_strict_contract(self) -> None:
        proj = self.root / "proj_doctor"
        proj.mkdir()
        fake_prefix = self.root / "fake_prefix"
        fake_home = self.root / "fake_home"
        fake_prefix.mkdir()
        fake_home.mkdir()

        def fake_probe_pkg(dist_name: str, import_names: tuple[str, ...]) -> dict[str, object]:
            installed = dist_name in {"psd-tools", "opencv-python-headless", "onnxruntime"}
            return {"installed": installed, "version": "1.0.0" if installed else None}

        env_clean = {k: v for k, v in os.environ.items() if k != "U2NET_HOME"}
        with (
            patch.dict(os.environ, env_clean, clear=True),
            patch.object(setup_runtime, "_probe_package", side_effect=fake_probe_pkg),
            patch.object(setup_runtime.sys, "prefix", str(fake_prefix)),
            patch.object(setup_runtime.Path, "home", return_value=fake_home),
        ):
            before = setup_runtime.run_doctor(proj)
            self.assertIn("onnxruntime", before["packages"])
            self.assertTrue(before["packages"]["onnxruntime"]["installed"])
            self.assertFalse(before["onnx_models"]["ready"])
            self.assertFalse(before["capabilities"]["cutout_psd"])
            self.assertEqual(len(before["capabilities"]), 16)
            self.assertEqual(set(before["env"].keys()), {"GEMINI_API_KEY_configured"})

            # 写入项目本地 .yf-design-runtime/models 权重后，cutout_psd 转为 True
            model_file = proj / ".yf-design-runtime" / "models" / "birefnet-general-lite.onnx"
            model_file.parent.mkdir(parents=True, exist_ok=True)
            model_file.write_bytes(b"B" * 2048)

            after = setup_runtime.run_doctor(proj)
            self.assertTrue(after["onnx_models"]["ready"])
            self.assertIn("birefnet-general-lite", after["onnx_models"]["models"])
            self.assertTrue(after["capabilities"]["cutout_psd"])
            self.assertEqual(len(after["capabilities"]), 16)
            self.assertEqual(set(after["env"].keys()), {"GEMINI_API_KEY_configured"})

            stdout = StringIO()
            with redirect_stdout(stdout):
                rc = setup_runtime.main([str(proj), "--doctor"])
            self.assertEqual(rc, 0)
            self.assertIn("birefnet-general-lite", stdout.getvalue())

    # 8. CLI download-model --help 与 --engine onnx 错误路径端到端验证
    def test_08_cli_download_model_help_and_engine_onnx_error_e2e(self) -> None:
        proc_help = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SCRIPTS / "image_to_psd.py"),
                "download-model",
                "--help",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        self.assertEqual(proc_help.returncode, 0, msg=proc_help.stderr)
        self.assertIn("--model", proc_help.stdout)
        self.assertIn("birefnet-general-lite", proc_help.stdout)
        self.assertIn("--dest", proc_help.stdout)
        self.assertIn("--force", proc_help.stdout)
        self.assertIn("--json", proc_help.stdout)

        # CLI --engine onnx 在无本地模型时退出并输出清晰提示（进程内与子进程均校验）
        src = self.root / "cli_src.png"
        out_psd = self.root / "cli_out.psd"
        empty_dir = self.root / "cli_empty"
        empty_dir.mkdir()
        _make_subject_image(src)
        ort_stub, _ = _make_fake_ort([])

        with (
            patch.dict(sys.modules, {"onnxruntime": ort_stub}),
            patch.object(image_to_psd, "onnx_search_dirs", return_value=[empty_dir]),
        ):
            with self.assertRaises(ValueError) as ctx:
                image_to_psd.main([str(src), "--out", str(out_psd), "--engine", "onnx", "--model", "u2netp"])
            self.assertIn("download-model", str(ctx.exception))
            self.assertFalse(out_psd.exists())


if __name__ == "__main__":
    unittest.main()
