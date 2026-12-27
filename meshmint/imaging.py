"""Optional Pillow-backed raster decoding and pure-Python height-field math.

Pillow is imported lazily/tolerantly: the text-to-3D side and every exporter
work without it. Image relief calls ``decode_heightfield`` and receives a
friendly ``ImagingUnavailableError`` when Pillow is missing.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

try:  # Pillow is the only optional dependency.
    from PIL import Image, ImageOps, UnidentifiedImageError

    HAS_PILLOW = True
except Exception:  # pragma: no cover - exercised only without Pillow
    Image = None  # type: ignore[assignment]
    ImageOps = None  # type: ignore[assignment]
    UnidentifiedImageError = Exception  # type: ignore[assignment,misc]
    HAS_PILLOW = False

ALLOWED_IMAGE_FORMATS = {"PNG", "JPEG", "WEBP", "BMP"}
RELIEF_MODES = ("luminance", "edges", "blend")


class ImageInputError(ValueError):
    """The uploaded bytes are not a usable raster image."""


class ImagingUnavailableError(RuntimeError):
    """Image relief was requested but Pillow is not installed."""


@dataclass
class HeightField:
    """Normalised 0..1 height samples, row-major with row 0 at the image top."""

    values: list[list[float]]
    rows: int
    cols: int
    source_width: int
    source_height: int
    image_format: str
    mode: str


def _box_blur(src: list[list[float]]) -> list[list[float]]:
    rows, cols = len(src), len(src[0])
    out = [[0.0] * cols for _ in range(rows)]
    for y in range(rows):
        y0, y1 = max(0, y - 1), min(rows - 1, y + 1)
        for x in range(cols):
            x0, x1 = max(0, x - 1), min(cols - 1, x + 1)
            total = 0.0
            count = 0
            for yy in range(y0, y1 + 1):
                row = src[yy]
                for xx in range(x0, x1 + 1):
                    total += row[xx]
                    count += 1
            out[y][x] = total / count
    return out


def _sobel_edges(lum: list[list[float]]) -> list[list[float]]:
    """Sobel gradient magnitude on a lightly blurred luminance grid."""

    blurred = _box_blur(lum)
    rows, cols = len(blurred), len(blurred[0])
    edges = [[0.0] * cols for _ in range(rows)]
    for y in range(rows):
        ym, yp = max(0, y - 1), min(rows - 1, y + 1)
        for x in range(cols):
            xm, xp = max(0, x - 1), min(cols - 1, x + 1)
            tl, tc, tr = blurred[ym][xm], blurred[ym][x], blurred[ym][xp]
            ml, mr = blurred[y][xm], blurred[y][xp]
            bl, bc, br = blurred[yp][xm], blurred[yp][x], blurred[yp][xp]
            gx = -tl - 2.0 * ml - bl + tr + 2.0 * mr + br
            gy = -tl - 2.0 * tc - tr + bl + 2.0 * bc + br
            edges[y][x] = min(1.0, math.hypot(gx, gy) / (4.0 * 255.0))
    return edges


def _normalise(grid: list[list[float]]) -> list[list[float]]:
    peak = max((max(row) for row in grid), default=0.0)
    if peak <= 1e-9:
        return [[0.0] * len(grid[0]) for _ in grid]
    return [[min(1.0, max(0.0, v / peak)) for v in row] for row in grid]


def decode_heightfield(image_bytes: bytes, max_grid: int = 96, mode: str = "blend") -> HeightField:
    """Decode PNG/JPG/WebP/BMP bytes into a luminance/edge height field.

    ``max_grid`` is the longest side in samples. The original aspect ratio is
    kept (rounded, at least 3 cells on the short side). The output is row-major
    with row 0 at the top of the source image.
    """

    if not HAS_PILLOW:
        raise ImagingUnavailableError(
            "图片浮雕需要 Pillow。请运行：pip install -r requirements.txt"
        )
    if mode not in RELIEF_MODES:
        raise ValueError(f"不支持的浮雕模式：{mode}（可选 luminance / edges / blend）")
    if not isinstance(image_bytes, (bytes, bytearray)) or not image_bytes:
        raise ImageInputError("图片内容为空。")
    if not isinstance(max_grid, int) or isinstance(max_grid, bool) or not 8 <= max_grid <= 192:
        raise ValueError("max_grid 应在 8–192 之间。")

    try:
        with Image.open(io.BytesIO(bytes(image_bytes))) as opened:
            opened.load()
            image_format = (opened.format or "").upper()
            if image_format not in ALLOWED_IMAGE_FORMATS:
                raise ImageInputError(
                    "仅支持 PNG / JPG / WebP / BMP 栅格图片，未处理该格式。"
                )
            oriented = ImageOps.exif_transpose(opened)
            gray = oriented.convert("L")
            source_width, source_height = gray.size
            if source_width < 1 or source_height < 1:
                raise ImageInputError("图片尺寸无效。")

            if source_width >= source_height:
                cols = max_grid
                rows = max(3, int(round(max_grid * source_height / source_width)))
            else:
                rows = max_grid
                cols = max(3, int(round(max_grid * source_width / source_height)))
            resampling = getattr(Image, "Resampling", Image)
            small = gray.resize((cols, rows), resampling.LANCZOS)
            pixels = list(small.getdata())
    except (ImageInputError, ImagingUnavailableError):
        raise
    except UnidentifiedImageError as exc:
        raise ImageInputError("无法识别图片，请上传完整的 PNG / JPG / WebP / BMP 文件。") from exc
    except Exception as exc:  # Pillow raises several decoder-specific classes.
        raise ImageInputError(
            "图片解码失败，请确认文件没有损坏且尺寸没有超出 Pillow 的安全限制。"
        ) from exc

    lum = [
        [pixels[y * cols + x] / 255.0 for x in range(cols)]
        for y in range(rows)
    ]

    if mode == "luminance":
        values = lum
    elif mode == "edges":
        values = _normalise(_sobel_edges(lum))
    else:
        edges = _normalise(_sobel_edges(lum))
        raw = [
            [0.65 * lum[y][x] + 0.35 * edges[y][x] for x in range(cols)]
            for y in range(rows)
        ]
        values = _normalise(raw)

    return HeightField(
        values=values,
        rows=rows,
        cols=cols,
        source_width=source_width,
        source_height=source_height,
        image_format=image_format,
        mode=mode,
    )
