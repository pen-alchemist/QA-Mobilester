import base64
import io

import pytest
from PIL import Image

from qa_mobilester.privacy import mask_screenshot


def test_sensitive_regions_are_permanently_masked():
    image = Image.new("RGB", (10, 10), "white")
    source = io.BytesIO()
    image.save(source, format="PNG")
    encoded = base64.b64encode(source.getvalue()).decode()
    masked = base64.b64decode(mask_screenshot(encoded, [(2, 3, 4, 5)]))
    result = Image.open(io.BytesIO(masked)).convert("RGB")
    assert result.getpixel((3, 4)) == (0, 0, 0)
    assert result.getpixel((0, 0)) == (255, 255, 255)


def test_invalid_mask_is_visible_error():
    image = Image.new("RGB", (2, 2))
    source = io.BytesIO()
    image.save(source, format="PNG")
    encoded = base64.b64encode(source.getvalue()).decode()
    with pytest.raises(ValueError, match="positive"):
        mask_screenshot(encoded, [(0, 0, 0, 1)])
