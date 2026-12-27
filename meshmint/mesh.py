"""Core triangle-mesh utilities. Standard library only.

All lengths are millimetres. A mesh is an indexed triangle soup:
``vertices`` holds finite (x, y, z) tuples and ``faces`` holds CCW triples
that point out of the solid.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

Vec3 = tuple[float, float, float]
Face = tuple[int, int, int]


@dataclass
class Mesh:
    """An indexed, oriented triangle mesh with optional design metadata."""

    vertices: list[Vec3]
    faces: list[Face]
    name: str = "meshmint"
    meta: dict[str, Any] = field(default_factory=dict)


def validate_mesh(mesh: Mesh) -> None:
    """Raise ``ValueError`` when indices are out of range or coordinates are bad."""

    n = len(mesh.vertices)
    if not mesh.vertices or not mesh.faces:
        raise ValueError("网格为空：至少需要一个顶点和一个三角面。")
    for i, v in enumerate(mesh.vertices):
        if len(v) != 3 or not all(math.isfinite(c) for c in v):
            raise ValueError(f"顶点 {i} 含非有限坐标。")
    for i, f in enumerate(mesh.faces):
        if len(f) != 3:
            raise ValueError(f"面 {i} 不是三角面。")
        for idx in f:
            if isinstance(idx, bool) or not isinstance(idx, int) or idx < 0 or idx >= n:
                raise ValueError(f"面 {i} 的索引 {idx!r} 超出 {n} 个顶点的范围。")


def mesh_bounds(mesh: Mesh) -> tuple[Vec3, Vec3, Vec3]:
    """Return (min, max, size) of the axis-aligned bounding box."""

    xs, ys, zs = zip(*mesh.vertices)
    lo = (min(xs), min(ys), min(zs))
    hi = (max(xs), max(ys), max(zs))
    return lo, hi, (hi[0] - lo[0], hi[1] - lo[1], hi[2] - lo[2])


def _cross(ax: float, ay: float, az: float, bx: float, by: float, bz: float) -> Vec3:
    return (ay * bz - az * by, az * bx - ax * bz, ax * by - ay * bx)


def triangle_normal(a: Vec3, b: Vec3, c: Vec3) -> Vec3:
    """Unit normal of a CCW triangle. Falls back to +Z for a zero-area face."""

    nx, ny, nz = _cross(b[0] - a[0], b[1] - a[1], b[2] - a[2],
                       c[0] - a[0], c[1] - a[1], c[2] - a[2])
    length = math.sqrt(nx * nx + ny * ny + nz * nz)
    if length < 1e-15:
        return (0.0, 0.0, 1.0)
    return (nx / length, ny / length, nz / length)


def compute_vertex_normals(mesh: Mesh) -> list[Vec3]:
    """Area-weighted smooth vertex normals for lighting and export."""

    acc: list[list[float]] = [[0.0, 0.0, 0.0] for _ in mesh.vertices]
    verts = mesh.vertices
    for a_i, b_i, c_i in mesh.faces:
        a, b, c = verts[a_i], verts[b_i], verts[c_i]
        nx, ny, nz = _cross(b[0] - a[0], b[1] - a[1], b[2] - a[2],
                            c[0] - a[0], c[1] - a[1], c[2] - a[2])
        for idx in (a_i, b_i, c_i):
            acc[idx][0] += nx
            acc[idx][1] += ny
            acc[idx][2] += nz
    normals: list[Vec3] = []
    for x, y, z in acc:
        length = math.sqrt(x * x + y * y + z * z)
        if length < 1e-15:
            normals.append((0.0, 0.0, 1.0))
        else:
            normals.append((x / length, y / length, z / length))
    return normals


def signed_volume(mesh: Mesh) -> float:
    """Signed volume in mm³ using the divergence theorem (origin at 0,0,0)."""

    total = 0.0
    verts = mesh.vertices
    for a_i, b_i, c_i in mesh.faces:
        a, b, c = verts[a_i], verts[b_i], verts[c_i]
        total += (a[0] * (b[1] * c[2] - b[2] * c[1])
                  - a[1] * (b[0] * c[2] - b[2] * c[0])
                  + a[2] * (b[0] * c[1] - b[1] * c[0]))
    return total / 6.0


def surface_area(mesh: Mesh) -> float:
    """Total triangle area in mm²."""

    total = 0.0
    verts = mesh.vertices
    for a_i, b_i, c_i in mesh.faces:
        a, b, c = verts[a_i], verts[b_i], verts[c_i]
        nx, ny, nz = _cross(b[0] - a[0], b[1] - a[1], b[2] - a[2],
                            c[0] - a[0], c[1] - a[1], c[2] - a[2])
        total += 0.5 * math.sqrt(nx * nx + ny * ny + nz * nz)
    return total


def orient_outward(mesh: Mesh) -> Mesh:
    """Flip every face when the signed volume is negative. Mutates and returns."""

    if signed_volume(mesh) < 0.0:
        mesh.faces = [(a, c, b) for a, b, c in mesh.faces]
    return mesh


def edge_analysis(mesh: Mesh) -> dict[str, int]:
    """Count boundary, non-manifold and inconsistently oriented edges."""

    counts: dict[tuple[int, int], int] = defaultdict(int)
    balance: dict[tuple[int, int], int] = defaultdict(int)
    for a, b, c in mesh.faces:
        for u, v in ((a, b), (b, c), (c, a)):
            key = (u, v) if u < v else (v, u)
            counts[key] += 1
            balance[key] += 1 if u < v else -1

    boundary = sum(1 for n in counts.values() if n == 1)
    nonmanifold = sum(1 for n in counts.values() if n > 2)
    inconsistent = sum(
        1 for key, n in counts.items() if n >= 2 and balance[key] != 0
    )
    degenerate = 0
    verts = mesh.vertices
    for a_i, b_i, c_i in mesh.faces:
        a, b, c = verts[a_i], verts[b_i], verts[c_i]
        nx, ny, nz = _cross(b[0] - a[0], b[1] - a[1], b[2] - a[2],
                            c[0] - a[0], c[1] - a[1], c[2] - a[2])
        if nx * nx + ny * ny + nz * nz <= 1e-24:
            degenerate += 1

    # Connected components over the edge graph (isolated vertices are ignored).
    parent = list(range(len(verts)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for u, v in counts:
        ru, rv = find(u), find(v)
        if ru != rv:
            parent[ru] = rv
    components = len({find(u) for u, _ in counts}) if counts else 0

    return {
        "boundary_edges": boundary,
        "nonmanifold_edges": nonmanifold,
        "inconsistent_edges": inconsistent,
        "degenerate_triangles": degenerate,
        "components": components,
    }


def mesh_stats(mesh: Mesh) -> dict[str, Any]:
    """Geometry and topology statistics computed from the actual mesh."""

    validate_mesh(mesh)
    lo, hi, size = mesh_bounds(mesh)
    edges = edge_analysis(mesh)
    volume = signed_volume(mesh)
    area = surface_area(mesh)
    watertight = (
        edges["boundary_edges"] == 0
        and edges["nonmanifold_edges"] == 0
        and edges["inconsistent_edges"] == 0
    )
    return {
        "vertices": len(mesh.vertices),
        "triangles": len(mesh.faces),
        "bbox_mm": {
            "min": [round(v, 4) for v in lo],
            "max": [round(v, 4) for v in hi],
            "size": [round(v, 4) for v in size],
        },
        "volume_mm3": round(volume, 3),
        "volume_cm3": round(volume / 1000.0, 3),
        "surface_area_mm2": round(area, 3),
        "surface_area_cm2": round(area / 100.0, 3),
        "boundary_edges": edges["boundary_edges"],
        "nonmanifold_edges": edges["nonmanifold_edges"],
        "inconsistent_edges": edges["inconsistent_edges"],
        "degenerate_triangles": edges["degenerate_triangles"],
        "components": edges["components"],
        "watertight": watertight,
    }


def build_report(mesh: Mesh, thickness_mm: float | None = None) -> dict[str, Any]:
    """Build a basic print-readiness report from the exported mesh.

    ``thickness_mm`` is passed only when a minimum wall/base thickness was
    actually modelled (hollow shells and relief slabs). For solid pieces it is
    ``None`` and no thin-wall claim is made.
    """

    stats = mesh_stats(mesh)
    size = stats["bbox_mm"]["size"]
    warnings: list[str] = []

    if stats["triangles"] == 0:
        warnings.append("网格没有三角面。")
    elif stats["watertight"]:
        pass
    else:
        if stats["boundary_edges"]:
            warnings.append(
                f"存在 {stats['boundary_edges']} 条开放边（边界边），网格未水密。"
            )
        if stats["nonmanifold_edges"]:
            warnings.append(
                f"存在 {stats['nonmanifold_edges']} 条非流形边（被 3 个以上面共享）。"
            )
        if stats["inconsistent_edges"]:
            warnings.append(
                f"存在 {stats['inconsistent_edges']} 条朝向不一致的边，面片绕序需要修复。"
            )

    if stats["degenerate_triangles"]:
        warnings.append(
            f"存在 {stats['degenerate_triangles']} 个零面积三角面。"
        )
    if stats["volume_mm3"] <= 0:
        warnings.append("有向体积不为正，面片可能整体翻转或网格未闭合。")
    if size[0] <= 0 or size[1] <= 0 or size[2] <= 0:
        warnings.append("包围盒存在零尺寸方向，无法形成实体。")
    elif min(size) < 2.0:
        warnings.append(
            f"最小包围盒尺寸仅 {min(size):.2f} mm，打印与拿取时可能过小。"
        )
    if thickness_mm is not None and thickness_mm < 1.2:
        warnings.append(
            f"已建模的最薄壁厚约 {thickness_mm:.2f} mm，低于 1.2 mm 经验值，"
            "打印时可能破损或翘曲。"
        )

    return {
        "stats": stats,
        "warnings": warnings,
        "print_ready": (
            not warnings
            and stats["triangles"] > 0
            and stats["watertight"]
            and stats["volume_mm3"] > 0
            and stats["degenerate_triangles"] == 0
        ),
    }


def mesh_payload(mesh: Mesh, digits: int = 6) -> dict[str, Any]:
    """JSON-friendly preview payload (vertices/normals/triangles)."""

    normals = compute_vertex_normals(mesh)
    return {
        "vertices": [[round(c, digits) for c in v] for v in mesh.vertices],
        "normals": [[round(c, digits) for c in n] for n in normals],
        "triangles": [[a, b, c] for a, b, c in mesh.faces],
        "vertex_count": len(mesh.vertices),
        "triangle_count": len(mesh.faces),
    }


def dedupe_vertices(vertices: Iterable[Vec3], faces: Iterable[Face]) -> Mesh:
    """Small helper for tests and future importers: weld coincident vertices."""

    ordered: list[Vec3] = []
    lookup: dict[Vec3, int] = {}
    remap: list[int] = []
    for v in vertices:
        key = (float(v[0]), float(v[1]), float(v[2]))
        idx = lookup.get(key)
        if idx is None:
            idx = len(ordered)
            lookup[key] = idx
            ordered.append(key)
        remap.append(idx)
    new_faces: list[Face] = []
    for a, b, c in faces:
        tri = (remap[a], remap[b], remap[c])
        if len(set(tri)) == 3:
            new_faces.append(tri)
    return Mesh(ordered, new_faces)


def make_ring_mesh(
    rings: Sequence[tuple[float, Sequence[float] | None]], name: str = "meshmint"
) -> Mesh:
    """Build a closed lathe-like solid from horizontal rings.

    Each ring is ``(z, radii)`` with one radius per angular sample, or
    ``(z, None)`` for an axis vertex. All rings share the same sample count.
    Consecutive rings are joined by quads; an axis vertex joins by a fan.
    Ring order runs from the bottom axis to the top axis, which keeps winding
    consistent; ``orient_outward`` is a final safety net.
    """

    if len(rings) < 2:
        raise ValueError("at least two rings are required")
    counts = [len(radii) for _, radii in rings if radii is not None]
    if not counts:
        raise ValueError("at least one ring must carry radial samples")
    n = counts[0]
    if any(c != n for c in counts):
        raise ValueError("all rings must share the same angular sample count")

    verts: list[Vec3] = []
    indexed: list[tuple[int, ...] | int] = []
    for z, radii in rings:
        if radii is None:
            indexed.append(len(verts))
            verts.append((0.0, 0.0, float(z)))
            continue
        start = len(verts)
        for j, r in enumerate(radii):
            a = 2.0 * math.pi * j / n
            verts.append((float(r) * math.cos(a), float(r) * math.sin(a), float(z)))
        indexed.append(tuple(range(start, start + n)))

    faces: list[Face] = []
    for prev, cur in zip(indexed, indexed[1:]):
        prev_axis = isinstance(prev, int)
        cur_axis = isinstance(cur, int)
        if prev_axis and cur_axis:
            continue
        if prev_axis:
            c = int(prev)  # type: ignore[arg-type]
            ring = cur  # type: ignore[assignment]
            for j in range(n):
                faces.append((c, ring[(j + 1) % n], ring[j]))  # type: ignore[index]
        elif cur_axis:
            c = int(cur)  # type: ignore[arg-type]
            ring = prev  # type: ignore[assignment]
            for j in range(n):
                faces.append((ring[j], ring[(j + 1) % n], c))  # type: ignore[index]
        else:
            a = prev  # type: ignore[assignment]
            b = cur  # type: ignore[assignment]
            for j in range(n):
                j1 = (j + 1) % n
                faces.append((a[j], a[j1], b[j1]))  # type: ignore[index]
                faces.append((a[j], b[j1], b[j]))  # type: ignore[index]

    mesh = Mesh(verts, faces, name=name)
    return orient_outward(mesh)
