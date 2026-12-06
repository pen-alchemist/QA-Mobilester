import base64
import io

import pytest
from PIL import Image

from qa_mobilester.privacy import mask_screenshot

pytestmark = pytest.mark.unit


def _sample_png(width: int = 10, height: int = 10, color: str = "white") -> str:
    image = Image.new("RGB", (width, height), color)
    source = io.BytesIO()
    image.save(source, format="PNG")
    return base64.b64encode(source.getvalue()).decode()


def test_sensitive_regions_are_permanently_masked():
    encoded = _sample_png()
    assert mask_screenshot(encoded, []) == encoded

    masked = base64.b64decode(mask_screenshot(encoded, [(2, 3, 4, 5), (8, 8, 10, 10)]))
    result = Image.open(io.BytesIO(masked)).convert("RGB")
    assert result.getpixel((3, 4)) == (0, 0, 0)
    assert result.getpixel((9, 9)) == (0, 0, 0)
    assert result.getpixel((0, 0)) == (255, 255, 255)


def test_invalid_mask_and_invalid_image_raise_visible_errors():
    encoded = _sample_png(2, 2, "black")
    with pytest.raises(ValueError, match="positive"):
        mask_screenshot(encoded, [(0, 0, 0, 1)])
    with pytest.raises(ValueError, match="outside"):
        mask_screenshot(encoded, [(2, 0, 1, 1)])
    with pytest.raises(ValueError, match="outside"):
        mask_screenshot(encoded, [(0, 2, 1, 1)])
    with pytest.raises(ValueError, match="valid base64-encoded image"):
        mask_screenshot("not-base64!", [(0, 0, 1, 1)])
    with pytest.raises(ValueError, match="valid base64-encoded image"):
        mask_screenshot(base64.b64encode(b"not-an-image").decode(), [(0, 0, 1, 1)])
