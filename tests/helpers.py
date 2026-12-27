"""Shared test helpers — a hand-built unit cube and a generated tiny PNG."""

from __future__ import annotations

import io
from pathlib import Path

from meshmint.mesh import Mesh

ROOT = Path(__file__).resolve().parents[1]


def cube_mesh(side: float = 1.0) -> Mesh:
    """Axis-aligned cube with outward-facing CCW triangles."""

    s = float(side)
    v = [
        (0.0, 0.0, 0.0), (s, 0.0, 0.0), (s, s, 0.0), (0.0, s, 0.0),
        (0.0, 0.0, s), (s, 0.0, s), (s, s, s), (0.0, s, s),
    ]
    f = [
        (0, 2, 1), (0, 3, 2),          # bottom -Z
        (4, 5, 6), (4, 6, 7),          # top +Z
        (0, 1, 5), (0, 5, 4),          # front -Y
        (1, 2, 6), (1, 6, 5),          # right +X
        (2, 3, 7), (2, 7, 6),          # back +Y
        (3, 0, 4), (3, 4, 7),          # left -X
    ]
    return Mesh(v, f, name="cube")


def tiny_png(width: int = 12, height: int = 8, kind: str = "gradient") -> bytes:
    """Create a small grayscale PNG in memory with Pillow."""

    from PIL import Image

    img = Image.new("L", (width, height), 0)
    px = img.load()
    for y in range(height):
        for x in range(width):
            if kind == "gradient":
                value = round(255 * x / max(1, width - 1))
            elif kind == "split":
                value = 255 if x >= width // 2 else 0
            elif kind == "checker":
                value = 255 if (x // 2 + y // 2) % 2 == 0 else 0
            else:
                value = 128
            px[x, y] = value
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()
