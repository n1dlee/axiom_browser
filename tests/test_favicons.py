import base64

from PyQt6.QtCore import QBuffer, QIODeviceBase
from PyQt6.QtGui import QColor, QImage

from system.favicon_manager import favicon_url_for_page, normalise_favicon


def _png_bytes(size: int = 64) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(QColor("#4f7cff"))
    buffer = QBuffer()
    assert buffer.open(QIODeviceBase.OpenModeFlag.WriteOnly)
    assert image.save(buffer, "PNG")
    return bytes(buffer.data())


def test_favicon_url_uses_origin_and_strips_credentials() -> None:
    assert favicon_url_for_page(
        "https://user:secret@example.com:8443/some/page?q=1"
    ) == "https://example.com:8443/favicon.ico"
    assert favicon_url_for_page("javascript:alert(1)") == ""


def test_normalise_favicon_outputs_bounded_png() -> None:
    encoded = normalise_favicon(_png_bytes())

    assert encoded
    decoded = base64.b64decode(encoded, validate=True)
    image = QImage.fromData(decoded)
    assert not image.isNull()
    assert image.width() <= 32
    assert image.height() <= 32


def test_normalise_favicon_rejects_invalid_or_oversize_data() -> None:
    assert normalise_favicon(b"not an image") == ""
    assert normalise_favicon(b"x" * (512 * 1024 + 1)) == ""
