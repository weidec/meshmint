"""STL (binary), OBJ and GLB (glTF 2.0 binary) writers — stdlib only."""

from __future__ import annotations

import json
import struct
import sys
from array import array
from pathlib import Path

from .mesh import Mesh, compute_vertex_normals, triangle_normal

SUPPORTED_FORMATS = ("stl", "obj", "glb")
MIME_TYPES = {
    "stl": "model/stl",
    "obj": "text/plain; charset=utf-8",
    "glb": "model/gltf-binary",
}

_STL_RECORD = struct.Struct("<12fH")
_GLB_HEADER = struct.Struct("<4sII")
_GLB_CHUNK = struct.Struct("<I4s")
_GLB_MAGIC = b"glTF"
_GLB_VERSION = 2
_GLB_JSON = b"JSON"
_GLB_BIN = b"BIN\x00"


# ---------------------------------------------------------------------------
# STL
# ---------------------------------------------------------------------------

def to_stl_binary(mesh: Mesh, header: str | None = None) -> bytes:
    """Binary STL: 80-byte header, uint32 triangle count, 50-byte records."""

    if not mesh.vertices or not mesh.faces:
        raise ValueError("cannot export an empty mesh")
    title = header or f"MeshMint binary STL | {mesh.name} | units: mm"
    ascii_title = title.encode("ascii", "replace")[:80].ljust(80, b"\0")
    if ascii_title[:5].lower() == b"solid":
        # An ASCII-looking header confuses some importers; our default never
        # starts with "solid", but a caller-provided header might.
        ascii_title = (b"MeshMint " + ascii_title[9:])[:80].ljust(80, b"\0")
    parts = [ascii_title, struct.pack("<I", len(mesh.faces))]
    verts = mesh.vertices
    for a_i, b_i, c_i in mesh.faces:
        a, b, c = verts[a_i], verts[b_i], verts[c_i]
        nx, ny, nz = triangle_normal(a, b, c)
        parts.append(
            _STL_RECORD.pack(
                nx, ny, nz,
                a[0], a[1], a[2],
                b[0], b[1], b[2],
                c[0], c[1], c[2],
                0,
            )
        )
    return b"".join(parts)


# ---------------------------------------------------------------------------
# OBJ
# ---------------------------------------------------------------------------

def _fmt(value: float) -> str:
    if value == 0.0:
        return "0"
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def to_obj(mesh: Mesh) -> str:
    """Wavefront OBJ with positions, smooth vertex normals and triangle faces."""

    if not mesh.vertices or not mesh.faces:
        raise ValueError("cannot export an empty mesh")
    normals = compute_vertex_normals(mesh)
    safe_name = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in mesh.name)
    lines = [
        "# MeshMint OBJ | units: mm",
        f"# vertices: {len(mesh.vertices)} | triangles: {len(mesh.faces)}",
        f"o {safe_name or 'meshmint'}",
    ]
    lines.extend(f"v {_fmt(x)} {_fmt(y)} {_fmt(z)}" for x, y, z in mesh.vertices)
    lines.extend(f"vn {_fmt(x)} {_fmt(y)} {_fmt(z)}" for x, y, z in normals)
    lines.append("s 1")
    lines.extend(
        f"f {a + 1}//{a + 1} {b + 1}//{b + 1} {c + 1}//{c + 1}"
        for a, b, c in mesh.faces
    )
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# GLB / glTF 2.0
# ---------------------------------------------------------------------------

def _float32_bytes(values: list[float]) -> bytes:
    arr = array("f", values)
    if arr.itemsize != 4:
        return struct.pack(f"<{len(values)}f", *values)
    if sys.byteorder != "little":
        arr.byteswap()
    return arr.tobytes()


def _uint32_bytes(values: list[int]) -> bytes:
    for code in ("I", "L"):
        arr = array(code, values)
        if arr.itemsize == 4:
            if sys.byteorder != "little":
                arr.byteswap()
            return arr.tobytes()
    return struct.pack(f"<{len(values)}I", *values)


def to_glb(mesh: Mesh) -> bytes:
    """Self-contained binary glTF 2.0: JSON chunk + BIN chunk, no external URIs."""

    if not mesh.vertices or not mesh.faces:
        raise ValueError("cannot export an empty mesh")
    normals = compute_vertex_normals(mesh)
    n = len(mesh.vertices)
    m = len(mesh.faces)

    positions_flat = [c for v in mesh.vertices for c in v]
    normals_flat = [c for n in normals for c in n]
    indices_flat = [idx for face in mesh.faces for idx in face]
    pos_bytes = _float32_bytes(positions_flat)
    normal_bytes = _float32_bytes(normals_flat)
    index_bytes = _uint32_bytes(indices_flat)

    normals_offset = len(pos_bytes)
    indices_offset = normals_offset + len(normal_bytes)
    bin_blob = pos_bytes + normal_bytes + index_bytes
    bin_length = len(bin_blob)

    # Declare min/max from the float32 values actually stored, so glTF
    # validators comparing against accessor data see exact bounds.
    pos32 = array("f", positions_flat)
    lo = [min(pos32[axis::3]) for axis in range(3)]
    hi = [max(pos32[axis::3]) for axis in range(3)]
    gltf: dict = {
        "asset": {
            "version": "2.0",
            "generator": "MeshMint 1.0",
            "extras": {"units": "mm", "source": "local procedural geometry"},
        },
        "scene": 0,
        "scenes": [{"name": "MeshMint scene", "nodes": [0]}],
        "nodes": [{"name": mesh.name, "mesh": 0}],
        "meshes": [
            {
                "name": mesh.name,
                "primitives": [
                    {
                        "attributes": {"POSITION": 0, "NORMAL": 1},
                        "indices": 2,
                        "material": 0,
                        "mode": 4,
                    }
                ],
            }
        ],
        "materials": [
            {
                "name": "MeshMint mint ceramic",
                "pbrMetallicRoughness": {
                    "baseColorFactor": [0.56, 0.84, 0.70, 1.0],
                    "metallicFactor": 0.08,
                    "roughnessFactor": 0.52,
                },
                "doubleSided": False,
            }
        ],
        "buffers": [{"byteLength": bin_length}],
        "bufferViews": [
            {"buffer": 0, "byteOffset": 0, "byteLength": len(pos_bytes), "target": 34962},
            {
                "buffer": 0,
                "byteOffset": normals_offset,
                "byteLength": len(normal_bytes),
                "target": 34962,
            },
            {
                "buffer": 0,
                "byteOffset": indices_offset,
                "byteLength": len(index_bytes),
                "target": 34963,
            },
        ],
        "accessors": [
            {
                "bufferView": 0,
                "byteOffset": 0,
                "componentType": 5126,
                "count": n,
                "type": "VEC3",
                "min": [float(lo[0]), float(lo[1]), float(lo[2])],
                "max": [float(hi[0]), float(hi[1]), float(hi[2])],
            },
            {
                "bufferView": 1,
                "byteOffset": 0,
                "componentType": 5126,
                "count": n,
                "type": "VEC3",
            },
            {
                "bufferView": 2,
                "byteOffset": 0,
                "componentType": 5125,
                "count": m * 3,
                "type": "SCALAR",
            },
        ],
    }
    json_bytes = json.dumps(gltf, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    json_pad = (-len(json_bytes)) % 4
    json_chunk = json_bytes + b" " * json_pad
    bin_pad = (-bin_length) % 4
    bin_chunk = bin_blob + b"\x00" * bin_pad
    total_length = 12 + 8 + len(json_chunk) + 8 + len(bin_chunk)
    out = bytearray()
    out.extend(_GLB_HEADER.pack(_GLB_MAGIC, _GLB_VERSION, total_length))
    out.extend(_GLB_CHUNK.pack(len(json_chunk), _GLB_JSON))
    out.extend(json_chunk)
    out.extend(_GLB_CHUNK.pack(len(bin_chunk), _GLB_BIN))
    out.extend(bin_chunk)
    return bytes(out)


# ---------------------------------------------------------------------------
# Public dispatch helpers
# ---------------------------------------------------------------------------

def normalize_format(fmt: str) -> str:
    key = (fmt or "").strip().lower().lstrip(".")
    if key not in SUPPORTED_FORMATS:
        raise ValueError(f"不支持的导出格式：{fmt!r}（可选 stl / obj / glb）")
    return key


def export_mesh(mesh: Mesh, fmt: str) -> tuple[bytes, str, str]:
    """Return ``(data, mime_type, extension)`` for ``stl``, ``obj`` or ``glb``."""

    key = normalize_format(fmt)
    if key == "stl":
        return to_stl_binary(mesh), MIME_TYPES[key], key
    if key == "obj":
        return to_obj(mesh).encode("utf-8"), MIME_TYPES[key], key
    return to_glb(mesh), MIME_TYPES[key], key


def write_mesh(mesh: Mesh, path: str | Path, fmt: str | None = None) -> Path:
    """Write one mesh file; format defaults to the path suffix (or STL)."""

    target = Path(path)
    key = normalize_format(fmt if fmt else (target.suffix or "stl"))
    data, _, extension = export_mesh(mesh, key)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.suffix.lower() != "." + extension:
        target = target.with_suffix("." + extension)
    target.write_bytes(data)
    return target


def file_size_label(byte_count: int) -> str:
    if byte_count >= 1024 * 1024:
        return f"{byte_count / (1024 * 1024):.1f} MB"
    if byte_count >= 1024:
        return f"{byte_count / 1024:.0f} KB"
    return f"{byte_count} B"


__all__ = [
    "SUPPORTED_FORMATS",
    "MIME_TYPES",
    "to_stl_binary",
    "to_obj",
    "to_glb",
    "export_mesh",
    "write_mesh",
    "normalize_format",
    "file_size_label",
]
