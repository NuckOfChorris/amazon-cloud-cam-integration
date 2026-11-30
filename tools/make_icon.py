"""Draws the integration's icon: a plain front view of the camera.

    python tools/make_icon.py

Writes custom_components/cloud_cam/brand/icon.png (256 x 256) and
icon@2x.png (512 x 512), with a transparent background. Home Assistant
(2026.3 and later) shows what is in that folder as the integration's icon.
Needs Pillow. The drawing is our own; it uses nothing of Amazon's.
"""
from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 512          # the drawing's own units
SCALE = 4           # drawn this much larger, then reduced, for smooth edges
OUT = Path(__file__).resolve().parent.parent / "custom_components" / "cloud_cam" / "brand"

BODY = (244, 245, 247, 255)
BODY_EDGE = (176, 183, 192, 255)
BODY_SHADE = (214, 218, 224, 255)
FACE = (22, 24, 28, 255)
LENS_RING = (46, 50, 57, 255)
LENS_DARK = (8, 9, 11, 255)
LENS_GLASS = (27, 42, 62, 255)
GLINT = (126, 160, 204, 255)
LED = (58, 160, 255, 255)
HOLE = (52, 56, 63, 255)

HEAD = (256, 214)   # centre of the camera's round head


def draw() -> Image.Image:
    image = Image.new("RGBA", (SIZE * SCALE, SIZE * SCALE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)

    def box(cx, cy, rx, ry):
        return [(cx - rx) * SCALE, (cy - ry) * SCALE, (cx + rx) * SCALE, (cy + ry) * SCALE]

    def disc(cx, cy, r, fill, ry=None, outline=None, width=0):
        pen.ellipse(box(cx, cy, r, ry or r), fill=fill, outline=outline, width=width * SCALE)

    # the stand: a foot, seen slightly from above, and a short neck
    disc(256, 462, 128, BODY_SHADE, ry=36, outline=BODY_EDGE, width=5)
    disc(256, 452, 128, BODY, ry=36, outline=BODY_EDGE, width=5)
    pen.rounded_rectangle(box(256, 418, 30, 44), radius=12 * SCALE, fill=BODY_SHADE, outline=BODY_EDGE, width=5 * SCALE)

    # the head: white rim, black face
    disc(*HEAD, 192, BODY, outline=BODY_EDGE, width=5)
    disc(*HEAD, 152, FACE)

    # the lens
    disc(*HEAD, 68, LENS_RING)
    disc(*HEAD, 52, LENS_DARK)
    disc(*HEAD, 32, LENS_GLASS)
    disc(HEAD[0] - 13, HEAD[1] - 13, 9, GLINT)

    # the light above the lens, the microphone's hole below it
    disc(HEAD[0], HEAD[1] - 112, 9, LED)
    disc(HEAD[0], HEAD[1] + 114, 5, HOLE)
    return image


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    big = draw()
    for name, side in (("icon@2x.png", 512), ("icon.png", 256)):
        big.resize((side, side), Image.LANCZOS).save(OUT / name, optimize=True)
        print(OUT / name)


if __name__ == "__main__":
    main()
