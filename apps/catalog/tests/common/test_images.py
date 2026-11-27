from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase
from PIL import Image

from apps.catalog.common.images import MAX_SIDE_PIXELS, clean_image
from apps.catalog.exceptions import CatalogValidationError

MAX_BYTES = 1024 * 1024


def _bytes(image_format="PNG", size=(10, 10)):
    buffer = BytesIO()
    Image.new("RGB", size, "red").save(buffer, format=image_format)
    return buffer.getvalue()


def _upload(content, name="logo.png"):
    return SimpleUploadedFile(name, content)


def _clean(file, max_bytes=MAX_BYTES):
    return clean_image(file, max_bytes=max_bytes, label="لوگو")


class CleanImageTests(SimpleTestCase):
    def test_png_is_accepted(self):
        cleaned = _clean(_upload(_bytes("PNG")))
        self.assertRegex(cleaned.name, r"^[0-9a-f]{32}\.png$")

    def test_jpeg_gets_jpg_extension(self):
        cleaned = _clean(_upload(_bytes("JPEG"), "photo.jpeg"))
        self.assertRegex(cleaned.name, r"^[0-9a-f]{32}\.jpg$")

    def test_webp_is_accepted(self):
        cleaned = _clean(_upload(_bytes("WEBP"), "logo.webp"))
        self.assertRegex(cleaned.name, r"^[0-9a-f]{32}\.webp$")

    def test_extension_comes_from_content_not_name(self):
        cleaned = _clean(_upload(_bytes("PNG"), "evil.jpg"))
        self.assertTrue(cleaned.name.endswith(".png"))

    def test_original_name_is_not_kept(self):
        cleaned = _clean(_upload(_bytes("PNG"), "my-secret-name.png"))
        self.assertNotIn("secret", cleaned.name)

    def test_two_calls_give_different_names(self):
        first = _clean(_upload(_bytes("PNG")))
        second = _clean(_upload(_bytes("PNG")))
        self.assertNotEqual(first.name, second.name)

    def test_file_is_rewound(self):
        cleaned = _clean(_upload(_bytes("PNG")))
        self.assertEqual(cleaned.read(4), b"\x89PNG")

    def test_text_file_named_png_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(b"hello, I am not an image", "logo.png"))

    def test_svg_is_rejected(self):
        svg = b'<svg xmlns="http://www.w3.org/2000/svg"></svg>'
        for name in ("logo.svg", "logo.png"):
            with self.subTest(name=name):
                with self.assertRaises(CatalogValidationError):
                    _clean(_upload(svg, name))

    def test_gif_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(_bytes("GIF"), "logo.gif"))

    def test_empty_file_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(b""))

    def test_none_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            _clean(None)

    def test_too_big_is_rejected(self):
        content = _bytes("PNG")
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(content), max_bytes=len(content) - 1)

    def test_exactly_max_bytes_is_accepted(self):
        content = _bytes("PNG")
        cleaned = _clean(_upload(content), max_bytes=len(content))
        self.assertTrue(cleaned.name.endswith(".png"))

    def test_too_many_pixels_is_rejected(self):
        content = _bytes("PNG", size=(MAX_SIDE_PIXELS + 1, 1))
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(content))

    def test_max_side_is_accepted(self):
        content = _bytes("PNG", size=(MAX_SIDE_PIXELS, 1))
        cleaned = _clean(_upload(content))
        self.assertTrue(cleaned.name.endswith(".png"))

    def test_truncated_image_is_rejected(self):
        buffer = BytesIO()
        noise = Image.effect_noise((100, 100), 80).convert("RGB")
        noise.save(buffer, format="PNG")
        content = buffer.getvalue()
        with self.assertRaises(CatalogValidationError):
            _clean(_upload(content[: len(content) // 2]))