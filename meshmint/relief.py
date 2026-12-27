"""Image → watertight bas-relief slab.

The image becomes a height field (luminance and/or Sobel edges), which is
sampled on the top of a solid plaque. A one-sample flat rim, side walls, a
duplicated bottom boundary and a bottom fan close the mesh, so generated
reliefs report zero boundary edges and zero non-manifold edges.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from .imaging import RELIEF_MODES, decode_heightfield
from .mesh import Mesh

RELIEF_LIMITS: dict[str, tuple[float, float]] = {
    "width_mm": (20.0, 400.0),
    "depth_mm": (0.2, 40.0),
    "base_mm": (0.5, 30.0),
    "max_grid": (8.0, 192.0),
}


@dataclass
class ReliefParams:
    width_mm: float = 120.0
    depth_mm: float = 8.0
    base_mm: float = 3.0
    max_grid: int = 96
    mode: str = "blend"

    def __post_init__(self) -> None:
        raw_grid = self.max_grid
        if isinstance(raw_grid, bool) or not isinstance(raw_grid, (int, float)):
            raise ValueError("参数 max_grid 必须是整数。")
        if isinstance(raw_grid, float) and (raw_grid != raw_grid or not math.isfinite(raw_grid)):
            raise ValueError("参数 max_grid 必须是有限整数。")
        if raw_grid != int(raw_grid):
            raise ValueError("参数 max_grid 必须是整数。")
        object.__setattr__(self, "max_grid", int(raw_grid))
        for name in ("width_mm", "depth_mm", "base_mm"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"参数 {name} 必须是数字。")
            if not math.isfinite(float(value)):
                raise ValueError(f"参数 {name} 必须是有限数字。")
            setattr(self, name, float(value))
        if self.mode not in RELIEF_MODES:
            raise ValueError("浮雕模式应为 luminance / edges / blend。")
        self.validate()

    def validate(self) -> None:
        labels = {
            "width_mm": "浮雕宽度",
            "depth_mm": "浮雕深度",
            "base_mm": "底板厚度",
            "max_grid": "最大网格",
        }
        for name, (lo, hi) in RELIEF_LIMITS.items():
            value = getattr(self, name)
            if not (lo <= value <= hi):
                if name == "max_grid":
                    raise ValueError(f"{labels[name]} 应在 {int(lo)}–{int(hi)} 之间。")
                raise ValueError(f"{labels[name]} 应在 {lo:g}–{hi:g} mm 之间。")

    def to_dict(self) -> dict[str, Any]:
        return {
            "width_mm": round(self.width_mm, 3),
            "depth_mm": round(self.depth_mm, 3),
            "base_mm": round(self.base_mm, 3),
            "max_grid": int(self.max_grid),
            "mode": self.mode,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None, *, base: "ReliefParams | None" = None) -> "ReliefParams":
        values = (base or cls()).to_dict()
        if data is not None:
            if not isinstance(data, Mapping):
                raise ValueError("params 必须是对象。")
            for key, value in data.items():
                if key not in RELIEF_LIMITS and key != "mode":
                    raise ValueError(f"未知参数：{key}")
                values[key] = value
        return cls(**values)


def generate_relief(image_bytes: bytes, params: ReliefParams) -> tuple[Mesh, dict[str, Any]]:
    """Generate a closed relief slab. Deterministic for identical inputs."""

    if not isinstance(params, ReliefParams):
        raise ValueError("params 必须是 ReliefParams。")
    hf = decode_heightfield(image_bytes, max_grid=params.max_grid, mode=params.mode)
    rows, cols = hf.rows, hf.cols
    width = params.width_mm
    height_mm = width * rows / cols
    base = params.base_mm
    depth = params.depth_mm

    # Top grid: one flat boundary sample on each side acts as the plaque rim.
    verts: list[tuple[float, float, float]] = []
    for y in range(rows + 1):
        yw = (0.5 - y / rows) * height_mm
        for x in range(cols + 1):
            xw = (x / cols - 0.5) * width
            if 1 <= x <= cols - 1 and 1 <= y <= rows - 1:
                z = base + depth * hf.values[y - 1][x - 1]
            else:
                z = base
            verts.append((xw, yw, z))

    def top_index(y: int, x: int) -> int:
        return y * (cols + 1) + x

    faces: list[tuple[int, int, int]] = []
    for y in range(rows):
        for x in range(cols):
            a = top_index(y, x)
            b = top_index(y, x + 1)
            c = top_index(y + 1, x + 1)
            d = top_index(y + 1, x)
            faces.append((a, d, c))
            faces.append((a, c, b))

    # Boundary loop in counter-clockwise order when seen from +Z.
    loop: list[tuple[int, int]] = []
    loop.extend((rows, x) for x in range(cols + 1))
    loop.extend((y, cols) for y in range(rows - 1, -1, -1))
    loop.extend((0, x) for x in range(cols - 1, -1, -1))
    loop.extend((y, 0) for y in range(1, rows))
    boundary_top = [top_index(y, x) for y, x in loop]

    boundary_bottom: list[int] = []
    for idx in boundary_top:
        vx, vy, _ = verts[idx]
        boundary_bottom.append(len(verts))
        verts.append((vx, vy, 0.0))
    bottom_center = len(verts)
    verts.append((0.0, 0.0, 0.0))

    nb = len(boundary_top)
    for i in range(nb):
        j = (i + 1) % nb
        ti, tj = boundary_top[i], boundary_top[j]
        bi, bj = boundary_bottom[i], boundary_bottom[j]
        faces.append((ti, bi, bj))
        faces.append((ti, bj, tj))
    for i in range(nb):
        j = (i + 1) % nb
        faces.append((bottom_center, boundary_bottom[j], boundary_bottom[i]))

    mesh = Mesh(verts, faces, name="image_relief")
    mesh.meta.update(
        {
            "hollow": False,
            "min_thickness_mm": base,
            "mode": params.mode,
            "cols": cols,
            "rows": rows,
            "width_mm": width,
            "height_mm": height_mm,
            "depth_mm": depth,
            "base_mm": base,
        }
    )
    peak = max((max(row) for row in hf.values), default=0.0)
    design: dict[str, Any] = {
        "kind": "relief",
        "mode": params.mode,
        "width_mm": round(width, 3),
        "depth_mm": round(depth, 3),
        "base_mm": round(base, 3),
        "max_grid": params.max_grid,
        "cols": cols,
        "rows": rows,
        "height_mm": round(height_mm, 3),
        "max_height_mm": round(base + depth * peak, 3),
        "source": {
            "width": hf.source_width,
            "height": hf.source_height,
            "format": hf.image_format,
        },
    }
    return mesh, design
