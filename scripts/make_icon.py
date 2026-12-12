"""Create a simple navy/blue application icon."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def write_icon(dest: Path | None = None) -> Path:
    root = Path(__file__).resolve().parents[1]
    dest = dest or (root / "assets" / "icons" / "app.ico")
    dest.parent.mkdir(parents=True, exist_ok=True)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    images = [_tile(size) for size in sizes]
    images[0].save(dest, format="ICO", sizes=[(s, s) for s in sizes], append_images=images[1:])
    png = dest.with_suffix(".png")
    images[-1].save(png)
    return dest


def _tile(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (15, 39, 68, 255))
    draw = ImageDraw.Draw(img)
    margin = max(2, size // 10)
    draw.rounded_rectangle(
        (margin, margin, size - margin - 1, size - margin - 1),
        radius=max(3, size // 8),
        fill=(37, 99, 235, 255),
    )
    bar_w = max(2, size // 12)
    gap = max(2, size // 16)
    heights = [0.35, 0.6, 0.85, 0.5]
    total = len(heights) * bar_w + (len(heights) - 1) * gap
    x0 = (size - total) // 2
    base = size - margin * 2
    for i, h in enumerate(heights):
        x = x0 + i * (bar_w + gap)
        y1 = size - margin - 2
        y0 = int(y1 - base * h)
        draw.rectangle((x, y0, x + bar_w, y1), fill=(255, 255, 255, 255))
    if size >= 64:
        try:
            font = ImageFont.truetype("segoeui.ttf", max(10, size // 7))
        except OSError:
            font = ImageFont.load_default()
        draw.text((size * 0.18, size * 0.08), "SDA", fill=(255, 255, 255, 255), font=font)
    return img


if __name__ == "__main__":
    print(write_icon())
