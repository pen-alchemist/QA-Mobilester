from __future__ import annotations

import base64
import io

from PIL import Image, ImageDraw


def mask_screenshot(encoded: str, regions: list[tuple[int, int, int, int]]) -> str:
    if not regions:
        return encoded
    try:
        source = base64.b64decode(encoded, validate=True)
        image = Image.open(io.BytesIO(source)).convert("RGBA")
    except Exception as error:
        raise ValueError("Screenshot must be a valid base64-encoded image") from error
    draw = ImageDraw.Draw(image)
    for x, y, width, height in regions:
        if min(x, y, width, height) < 0 or width == 0 or height == 0:
            raise ValueError("Mask regions require non-negative x,y and positive width,height")
        if x >= image.width or y >= image.height:
            raise ValueError("Mask region starts outside the screenshot")
        draw.rectangle((x, y, min(x + width, image.width), min(y + height, image.height)), fill=(0, 0, 0, 255))
    output = io.BytesIO()
    image.save(output, format="PNG")
    return base64.b64encode(output.getvalue()).decode("ascii")
