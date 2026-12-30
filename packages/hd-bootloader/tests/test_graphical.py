# Tests for graphical.py: to_bin gives the same bytes as the round trip through a PNG and convert
# of png2bin.py that it replaced, for the background, the banner and a label, and the fingerprint
# of the frontend follows the theme of the system and the background it picks. Skipped without
# python3-pil; the banner and the label also need fontconfig and the font of the theme default.

import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.dont_write_bytecode = True

try:
    from PIL import Image

    import graphical
    import png2bin
except ImportError:
    graphical = None


def has_font():
    if graphical is None or shutil.which("fc-match") is None:
        return False
    found = subprocess.run(["fc-match", "-f", "%{family}", graphical.THEME_DEFAULTS["font"]],
                           capture_output=True, text=True).stdout
    return "JetBrainsMono" in found


def old_to_bin(image):
    """to_bin as it was: the image saved as a PNG, converted by png2bin.py and compressed."""
    png = io.BytesIO()
    image.save(png, "PNG")
    return png2bin.compress(png2bin.convert(png.getvalue()))


@unittest.skipIf(graphical is None, "needs python3-pil")
class TestToBin(unittest.TestCase):
    def test_background(self):
        background = Image.new("RGB", (320, 180))
        background.putdata([((x * 7) & 0xFF, (y * 3) & 0xFF, (x ^ y) & 0xFF) for y in range(180) for x in range(320)])
        self.assertEqual(graphical.to_bin(background), old_to_bin(background))

    def test_transparent_pixels_keep_their_colour(self):
        image = Image.new("RGBA", (16, 8), (10, 20, 30, 0))
        image.putpixel((3, 4), (200, 100, 50, 128))
        self.assertEqual(graphical.to_bin(image), old_to_bin(image))

    @unittest.skipUnless(has_font(), "needs fontconfig and the font of the theme default")
    def test_banner_and_label(self):
        theme = dict(graphical.THEME_DEFAULTS)
        banner = graphical.text2png.render("HyprDebian Bootloader", theme["light"], theme["font"], 43)
        self.assertEqual(graphical.to_bin(banner), old_to_bin(banner))
        for selected in (False, True):
            label = graphical.label("HyprDebian-Kernel-6.12.122-hdvm-6adb5f-7a6e (recovery)", theme, (900, 54),
                                    43, 5, selected)
            self.assertEqual(graphical.to_bin(label), old_to_bin(label))


@unittest.skipIf(graphical is None, "needs python3-pil")
class TestFingerprint(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.theme_file = self.dir / "config.json"
        self.backgrounds = self.dir / "backgrounds"
        self.backgrounds.mkdir()
        self.font = self.dir / "font.ttf"
        self.font.write_bytes(b"a font")
        for patcher in (mock.patch.object(graphical, "THEME_FILE", str(self.theme_file)),
                        mock.patch.object(graphical, "BACKGROUNDS", str(self.backgrounds))):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.config = dict(graphical.DEFAULTS)

    def tearDown(self):
        self.tmp.cleanup()

    def theme(self, **members):
        self.theme_file.write_text(json.dumps({"hd-theme": {"font": str(self.font), **members}}))

    def test_theme(self):
        self.theme(highlight="#ff6600")
        first = graphical.fingerprint(self.config)
        self.assertEqual(graphical.fingerprint(self.config), first)
        self.theme(highlight="#00ff66")
        self.assertNotEqual(graphical.fingerprint(self.config), first)

    def test_background(self):
        self.theme(background="emerald")
        none = graphical.fingerprint(self.config)
        self.assertIsNone(none["background"])
        image = self.backgrounds / "emerald-1920x1080.png"
        image.write_bytes(b"an image")
        found = graphical.fingerprint(self.config)
        self.assertEqual(found["background"][0], str(image))
        image.write_bytes(b"another image")
        self.assertNotEqual(graphical.fingerprint(self.config), found)

    def test_font_file(self):
        self.theme()
        first = graphical.fingerprint(self.config)
        self.assertEqual(first["font"][0], str(self.font))
        self.font.write_bytes(b"another font")
        self.assertNotEqual(graphical.fingerprint(self.config), first)


if __name__ == "__main__":
    unittest.main()
