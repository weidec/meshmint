"""Programmatically draw MeshMint's tiny bundled relief demo ("远山与日").

Usage:  python tools/make_demo_image.py
Output: meshmint/web/demo-relief.png  (grayscale, ~420x300, generated locally)

Only Pillow is used, and only while regenerating this asset. The committed PNG
is what the running app serves; no binary source image was downloaded.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "meshmint" / "web" / "demo-relief.png"

WIDTH, HEIGHT = 420, 300


def _clamp(value: float) -> int:
    return max(0, min(255, int(round(value))))


def _ridge_y(points: list[tuple[int, int]], x: int) -> float:
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x0 <= x <= x1:
            t = (x - x0) / (x1 - x0)
            return y0 + (y1 - y0) * t
    return float(points[-1][1])


def build_image() -> Image.Image:
    img = Image.new("L", (WIDTH, HEIGHT))
    px = img.load()

    sun_x, sun_y, sun_r = 294.0, 86.0, 34.0
    far = [(0, 152), (48, 126), (92, 146), (146, 105), (192, 138), (236, 115), (292, 148), (350, 119), (420, 143)]
    mid = [(0, 186), (58, 164), (112, 188), (154, 146), (216, 178), (260, 155), (318, 186), (370, 153), (420, 175)]
    near = [(0, 246), (52, 216), (102, 239), (160, 198), (224, 236), (288, 208), (346, 243), (420, 214)]
    layers = [
        (far, 246.0, 138.0, 13.0),   # ridge value, base value, snow-rim strength
        (mid, 172.0, 56.0, 0.0),
        (near, 86.0, 8.0, 0.0),
    ]
    stars = [(38, 34, 3), (92, 26, 2), (164, 40, 2), (226, 24, 3), (342, 28, 2), (380, 48, 3), (56, 72, 2), (206, 62, 2)]

    for y in range(HEIGHT):
        # Deep evening sky that brightens toward the horizon.
        sky_t = min(1.0, y / 166.0) ** 1.35
        sky = 13.0 + 108.0 * sky_t
        for x in range(WIDTH):
            dx, dy = x - sun_x, y - sun_y
            dist = math.hypot(dx, dy)
            value = sky + 16.0 * max(0.0, 1.0 - dist / 150.0) ** 2  # soft halo
            angle = math.atan2(dy, dx)

            # Broad eight-ray star burst, kept subtle so the sun disc stays king.
            if sun_r + 4.0 < dist < sun_r * 2.05:
                ray = 0.5 + 0.5 * math.cos(angle * 8.0 + 0.38)
                if ray > 0.82:
                    fade = 1.0 - (dist - sun_r - 4.0) / (sun_r * 2.05 - sun_r - 4.0)
                    value += 76.0 * ((ray - 0.82) / 0.18) * max(0.0, fade)
                halo_ray = 0.5 + 0.5 * math.cos(angle * 16.0 + 0.75)
                value += 18.0 * halo_ray * max(0.0, 1.0 - (dist - sun_r) / (sun_r * 1.4))

            if dist <= sun_r:
                disc = 255.0 - 18.0 * (dist / sun_r) ** 2.2
                value = max(value, disc)
            px[x, y] = _clamp(value)

    # Stars: small four-point crosses, bright enough to survive downsampling.
    for sx, sy, arm in stars:
        for d in range(-arm, arm + 1):
            for xx, yy in ((sx + d, sy), (sx, sy + d)):
                if 0 <= xx < WIDTH and 0 <= yy < HEIGHT:
                    px[xx, yy] = max(px[xx, yy], 238)

    # Mountains, back to front. Each layer has a bright snow/rim line at its
    # ridge that fades into a dark base, so mid-grey is not a flat plateau.
    for points, ridge_value, base_value, rim_bonus in layers:
        ridge_ys = [_ridge_y(points, x) for x in range(WIDTH)]
        for x in range(WIDTH):
            top = ridge_ys[x]
            for y in range(max(0, int(math.floor(top))), HEIGHT):
                depth = max(0.0, y - top)
                t = min(1.0, depth / 105.0)
                value = ridge_value + (base_value - ridge_value) * (t ** 0.72)
                if depth < 2.2:
                    value += 22.0 * (1.0 - depth / 2.2)
                # A crisp lit edge adds definition to the top contour.
                if depth < 1.0:
                    value += 34.0
                # Add soft snow patches on the far peaks (only back layer).
                if rim_bonus > 0.0:
                    snow = math.exp(-((x - 148) / 27.0) ** 2) * math.exp(-((y - top) / 19.0) ** 2)
                    snow += math.exp(-((x - 237) / 16.0) ** 2) * math.exp(-((y - top) / 14.0) ** 2)
                    snow += math.exp(-((x - 351) / 21.0) ** 2) * math.exp(-((y - top) / 16.0) ** 2)
                    value += rim_bonus * 2.0 * snow
                px[x, y] = _clamp(value)

    return img


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    img = build_image()
    img.save(OUT, format="PNG", optimize=True)
    print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size:,} bytes, {WIDTH}x{HEIGHT})")


if __name__ == "__main__":
    main()
