from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from PIL import Image

from scripts.prepare_branding import ICON_SIZES, remove_edge_white_background, write_icon


class BrandingTests(unittest.TestCase):
    def test_edge_white_removal_and_icon_sizes(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            source = Image.new("RGB", (64, 64), "white")
            source.paste((20, 30, 45), (8, 8, 56, 56))
            source.paste((240, 100, 80), (28, 28, 36, 36))
            jpg = root / "logo.jpg"
            source.save(jpg, quality=95)
            transparent = root / "logo-transparent.png"
            result = remove_edge_white_background(jpg, transparent)
            self.assertEqual(result.size, (64, 64))
            self.assertEqual(result.getpixel((0, 0))[3], 0)
            self.assertGreater(result.getpixel((32, 32))[3], 250)

            icon_source = root / "icon.png"
            Image.new("RGBA", (256, 256), (0, 0, 0, 0)).save(icon_source)
            icon = root / "logo.ico"
            write_icon(icon_source, icon)
            with Image.open(icon) as opened:
                sizes = {size[0] for size in opened.ico.sizes()}
            self.assertTrue(set(ICON_SIZES).issubset(sizes))


if __name__ == "__main__":
    unittest.main()
