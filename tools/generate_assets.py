#!/usr/bin/env python3
"""Generate the TMX Control icon and CDN banner with Pillow.

Run from the repository root: python3 tools/generate_assets.py
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
FONT_BOLD = "/usr/share/fonts/TTF/DejaVuSans-Bold.ttf"
FONT_REGULAR = "/usr/share/fonts/TTF/DejaVuSans.ttf"
ACCENT = (90, 167, 255)
INK = (232, 238, 252)
DARK = (11, 15, 22)


def font(path: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, size)


def gradient(size: tuple[int, int], top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", size)
    draw = ImageDraw.Draw(image)
    width, height = size
    for y in range(height):
        t = y / max(1, height - 1)
        color = tuple(int(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
        draw.line((0, y, width, y), fill=color)
    return image


def rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius, fill=255)
    return mask


def draw_wheel(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, width: int, color, hole=None):
    draw.ellipse(
        (cx - radius, cy - radius, cx + radius, cy + radius),
        outline=color,
        width=width,
    )
    inner = radius - width * 0.55
    for angle in (180, 0, 90):
        rad = math.radians(angle)
        draw.line(
            (cx, cy, cx + math.cos(rad) * inner, cy + math.sin(rad) * inner),
            fill=color,
            width=max(3, int(width * 0.72)),
        )
    hub = radius * 0.28
    draw.ellipse((cx - hub, cy - hub, cx + hub, cy + hub), fill=color)
    if hole is not None:
        h = hub * 0.42
        draw.ellipse((cx - h, cy - h, cx + h, cy + h), fill=hole)


def make_icon(size: int = 512) -> Image.Image:
    image = gradient((size, size), (26, 36, 54), (10, 14, 21)).convert("RGBA")
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse(
        (size * 0.14, size * 0.14, size * 0.86, size * 0.86),
        fill=(*ACCENT, 38),
    )
    image = Image.alpha_composite(image, glow)
    draw = ImageDraw.Draw(image)
    draw_wheel(draw, size / 2, size / 2, size * 0.34, max(8, size // 15), INK, hole=DARK)
    # A small accent arc makes the icon recognisable at 16 px.
    draw.arc(
        (size * 0.16, size * 0.16, size * 0.84, size * 0.84),
        start=205,
        end=335,
        fill=(*ACCENT, 230),
        width=max(5, size // 32),
    )
    image.putalpha(rounded_mask(size, int(size * 0.22)))
    return image


def make_banner(width: int = 1600, height: int = 500) -> Image.Image:
    image = gradient((width, height), (22, 31, 47), (9, 13, 20)).convert("RGBA")
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    # subtle concentric rings on the right
    for r in range(180, 760, 90):
        od.ellipse(
            (width - r, height / 2 - r, width + r, height / 2 + r),
            outline=(*ACCENT, 28),
            width=2,
        )
    image = Image.alpha_composite(image, overlay)

    # wheel mark
    wheel = make_icon(340)
    image.alpha_composite(wheel, (100, 80))
    draw = ImageDraw.Draw(image)
    title_font = font(FONT_BOLD, 82)
    subtitle_font = font(FONT_REGULAR, 30)
    chip_font = font(FONT_BOLD, 22)
    draw.text((520, 112), "TMX Control", font=title_font, fill=INK)
    draw.text(
        (524, 212),
        "Thrustmaster TMX Force Feedback Linux Driver",
        font=subtitle_font,
        fill=(190, 205, 226),
    )
    draw.text(
        (524, 300),
        f"v{VERSION}  ·  GPL-3.0  ·  CodeRebelsAlliance",
        font=chip_font,
        fill=(120, 136, 158),
    )
    return image


def main() -> None:
    icon = make_icon(512)
    banner = make_banner()
    packaging = ROOT / "packaging" / "icons"
    packaging.mkdir(parents=True, exist_ok=True)
    icon.save(packaging / "tmx-gui.png")
    cdn = ROOT.parent / "cdn" / "app" / "static" / "apps" / "tmx-force-feedback-driver"
    cdn.mkdir(parents=True, exist_ok=True)
    icon.save(cdn / "icon.png")
    banner.save(cdn / "banner.png")
    print("wrote", packaging / "tmx-gui.png")
    print("wrote", cdn / "icon.png")
    print("wrote", cdn / "banner.png")


if __name__ == "__main__":
    main()
