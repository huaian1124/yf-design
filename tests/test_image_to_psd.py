from io import BytesIO
from pathlib import Path
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageChops, ImageDraw
from psd_tools import PSDImage
from psd_tools.constants import Tag

SCRIPTS = Path(__file__).resolve().parents[1] / "yf-design" / "scripts"
sys.path.insert(0, str(SCRIPTS))

from image_to_psd import convert_image, main


class ImageToPsdTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def plan(self, layers):
        path = self.root / "分层.json"
        path.write_text(json.dumps(layers, ensure_ascii=False), encoding="utf-8")
        return path

    def test_review_never_overwrites_the_mask(self):
        source = self.root / "素材.png"
        mask = self.root / "素材-01-透明.png"
        Image.new("RGBA", (10, 10), (20, 50, 80, 128)).save(source)
        Image.new("L", (10, 10), 255).save(mask)
        before = mask.read_bytes()
        with self.assertRaisesRegex(ValueError, "核验图"):
            convert_image(source, mask_path=mask, review_dir=self.root)
        args = ["image_to_psd.py", str(source), str(mask), "--review-dir", str(self.root)]
        with patch.object(sys, "argv", args), self.assertRaises(SystemExit) as error:
            main()
        self.assertEqual(error.exception.code, 2)
        self.assertEqual(mask.read_bytes(), before)

    def test_transparent_png_preserves_holes_and_soft_edges(self):
        source = self.root / "透明素材.png"
        original = Image.new("RGBA", (100, 80))
        draw = ImageDraw.Draw(original)
        draw.ellipse((16, 10, 81, 69), fill=(150, 50, 90, 255))
        draw.ellipse((36, 25, 60, 51), fill=(0, 0, 0, 0))
        original.putpixel((15, 40), (150, 50, 90, 73))
        original.save(source)
        psd = PSDImage.open(BytesIO(convert_image(source)))
        self.assertEqual(psd.size, original.size)
        self.assertEqual([layer.name for layer in psd], ["原图备份", "主体"])
        self.assertFalse(psd[0].visible)
        composed = psd.composite(force=True).convert("RGBA")
        self.assertEqual(composed.getpixel((15, 40)), (150, 50, 90, 73))
        self.assertEqual(composed.getpixel((42, 37))[3], 0)
        self.assertTrue(psd[1].tagged_blocks.get_data(Tag.UNICODE_LAYER_NAME))

    def test_transparent_composite_preview_retains_alpha_with_or_without_mask(self):
        source = self.root / "透明预览.png"
        original = Image.new("RGBA", (30, 20), (150, 50, 90, 0))
        original.putpixel((9, 7), (150, 50, 90, 73))
        original.putpixel((15, 12), (35, 20, 105, 255))
        original.save(source)

        for editable_masks in (False, True):
            with self.subTest(editable_masks=editable_masks):
                result = PSDImage.open(BytesIO(convert_image(source, editable_masks=editable_masks)))
                preview = result.composite()
                self.assertEqual(preview.mode, "RGBA")
                self.assertEqual(preview.getchannel("A").tobytes(), original.getchannel("A").tobytes())
                self.assertEqual(preview.getpixel((15, 12)), original.getpixel((15, 12)))

    def test_named_rectangles_and_ink_keep_original_jpeg_appearance(self):
        source = self.root / "宣传海报.jpg"
        original = Image.new("RGB", (160, 116), "#172a24")
        draw = ImageDraw.Draw(original)
        draw.rectangle((20, 53, 140, 105), fill="#abc25a")
        draw.rectangle((36, 15, 54, 32), fill="#fdf5df")
        draw.rectangle((63, 15, 72, 32), fill="#fdf5df")
        original.save(source, quality=98, subsampling=0)
        plan = self.plan([
            {"name": "主视觉", "box": [20, 53, 141, 106], "background": "#172a24"},
            {"name": "标题𠮷", "box": [28, 8, 82, 43], "background": "#172a24", "ink": "#fdf5df"},
        ])
        psd = PSDImage.open(BytesIO(convert_image(source, plan=plan)))
        self.assertEqual([layer.name for layer in psd], ["原图备份", "背景", "主视觉", "标题𠮷"])
        self.assertEqual(psd[-1].tagged_blocks.get_data(Tag.UNICODE_LAYER_NAME), "标题𠮷")
        with Image.open(source) as decoded:
            diff = ImageChops.difference(decoded.convert("RGB"), psd.composite(force=True).convert("RGB"))
        self.assertLessEqual(max(high for _, high in diff.getextrema()), 2)
        self.assertLess(psd[-1].width, 54)

    def test_empty_and_misaligned_masks_are_rejected(self):
        source = self.root / "原图.png"
        Image.new("RGB", (80, 50), "red").save(source)
        for size in ((80, 50), (78, 50)):
            with self.subTest(size=size):
                mask = self.root / "遮罩.png"
                Image.new("L", size).save(mask)
                with self.assertRaises(ValueError):
                    convert_image(source, mask_path=mask)

    def test_editable_mask_preserves_position_soft_edges_and_composite(self):
        source = self.root / "带软边的标识.png"
        alpha = Image.new("L", (64, 48))
        ImageDraw.Draw(alpha).rectangle((22, 17, 37, 29), fill=255)
        alpha.putpixel((21, 20), 96)
        mask = self.root / "标识蒙版.png"
        alpha.save(mask)
        foreground = Image.new("RGBA", alpha.size, (190, 88, 60))
        foreground.putalpha(alpha)
        original = Image.alpha_composite(Image.new("RGBA", alpha.size, "black"), foreground)
        original.save(source)
        plan = self.plan([
            {"name": "标识", "box": [12, 8, 52, 38], "mask": mask.name, "background": "#000000"},
        ])

        psd = PSDImage.open(BytesIO(convert_image(source, plan=plan, editable_masks=True)))
        layer = psd[-1]
        self.assertEqual(layer.name, "标识")
        self.assertTrue(layer.has_mask())
        self.assertEqual(layer.mask.bbox, (12, 8, 52, 38))
        self.assertEqual(layer.mask.topil().getpixel((9, 12)), 96)
        composed = psd.composite(force=True).convert("RGB")
        diff = ImageChops.difference(original.convert("RGB"), composed)
        self.assertLessEqual(max(high for _, high in diff.getextrema()), 2)
        layer.mask.disabled = True
        self.assertGreater(psd.composite(force=True).getpixel((21, 20))[0], composed.getpixel((21, 20))[0])

    def test_high_bit_mask_retains_intermediate_opacity(self):
        source = self.root / "高位深测试素材.png"
        original = Image.new("RGBA", (12, 8), (170, 54, 83, 255))
        original.putpixel((0, 0), (0, 0, 0, 0))
        original.save(source)
        mask = self.root / "十六位灰度.png"
        levels = np.tile(np.array([0, 64, 128, 255] * 3, dtype=np.uint16) * 257, (8, 1))
        Image.fromarray(levels).save(mask)

        psd = PSDImage.open(BytesIO(convert_image(source, mask_path=mask, editable_masks=True)))
        matte = psd[-1].mask.topil()
        self.assertEqual([matte.getpixel((x, 2)) for x in range(4)], [0, 64, 128, 255])

    def test_high_bit_grayscale_source_retains_transparent_sample(self):
        source = self.root / "十六位源图.png"
        samples = np.array([[0, 4660, 32768, 65535]] * 4, dtype=np.uint16)
        Image.fromarray(samples).save(source, transparency=4660)

        with patch("image_to_psd.subject_mask", side_effect=AssertionError("透明源图不需要启动抠图模型")):
            psd = PSDImage.open(BytesIO(convert_image(source)))
        merged = psd.composite(force=True)
        self.assertEqual(merged.getpixel((1, 1))[3], 0)
        self.assertEqual(merged.getpixel((2, 1)), (128, 128, 128, 255))

    def test_plan_can_reveal_the_supplied_background_behind_a_cutout(self):
        box = (5, 4, 23, 16)
        source = self.root / "带字原图.png"
        clean = Image.new("RGB", (28, 22), "#314b5d")
        ImageDraw.Draw(clean).line((0, 10, 27, 10), fill="#7b9175", width=3)
        original = clean.copy()
        ImageDraw.Draw(original).rectangle((8, 7, 19, 12), fill="#faf0d5")
        original.save(source)
        mask = self.root / "字的蒙版.png"
        selection = Image.new("L", (28, 22))
        ImageDraw.Draw(selection).rectangle((8, 7, 19, 12), fill=255)
        selection.save(mask)

        for plate_pixels in (clean.copy(), clean.crop(box)):
            with self.subTest(plate_size=plate_pixels.size):
                plate = self.root / "干净底图.png"
                plate_pixels.putpixel((0, 0), (255, 0, 0))
                plate_pixels.save(plate)
                plan = self.plan([{"name": "字标", "box": list(box), "mask": mask.name, "background_image": plate.name}])
                psd = PSDImage.open(BytesIO(convert_image(source, plan=plan, editable_masks=True)))
                self.assertEqual([layer.name for layer in psd], ["原图备份", "背景", "字标"])
                self.assertIsNone(ImageChops.difference(original, psd.composite(force=True).convert("RGB")).getbbox())
                psd[-1].visible = False
                self.assertIsNone(ImageChops.difference(clean, psd.composite(force=True).convert("RGB")).getbbox())


    def test_model_batch_reuses_session_and_writes_distinct_psds(self):
        from types import SimpleNamespace
        from contextlib import redirect_stdout
        from io import StringIO
        from unittest.mock import Mock
        from image_to_psd import main

        sources = [self.root / name for name in ("产品甲.jpg", "产品乙.jpg")]
        for source in sources:
            Image.new("RGB", (30, 26), "#bf845f").save(source)
        alpha = Image.new("L", (30, 26))
        ImageDraw.Draw(alpha).rectangle((7, 6, 20, 18), fill=255)
        stub = SimpleNamespace(new_session=Mock(return_value=object()), remove=Mock(return_value=alpha))
        out = self.root / "PSD"
        with (patch.dict(sys.modules, {"rembg": stub}), patch.object(sys, "argv", [
            "image_to_psd.py", *map(str, sources), "--out-dir", str(out),
        ]), redirect_stdout(StringIO())):
            main()
        self.assertEqual(stub.new_session.call_count, 1)
        self.assertEqual(stub.remove.call_count, 2)
        for source in sources:
            psd = PSDImage.open(out / (source.stem + ".psd"))
            self.assertEqual(psd.size, (30, 26))
            self.assertEqual(psd[-1].name, "主体")


if __name__ == "__main__":
    unittest.main()
