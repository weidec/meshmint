"""Hands-on validation of the STL, OBJ and GLB writers (read the bytes back)."""

from __future__ import annotations

import json
import math
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.helpers import cube_mesh  # noqa: E402

from meshmint.families import FAMILIES, generate_family_mesh  # noqa: E402
from meshmint.formats import (  # noqa: E402
    MIME_TYPES,
    SUPPORTED_FORMATS,
    export_mesh,
    normalize_format,
    to_glb,
    to_obj,
    to_stl_binary,
    write_mesh,
)
from meshmint.mesh import Mesh, compute_vertex_normals, triangle_normal  # noqa: E402
from meshmint.params import GenerationParams  # noqa: E402


def sample_mesh() -> Mesh:
    """A non-trivial watertight vase used for all three exporters."""

    return generate_family_mesh("twisted_vase", GenerationParams(**FAMILIES["twisted_vase"]["defaults"]), 7)


class StlTests(unittest.TestCase):
    def test_binary_stl_layout_and_contents(self) -> None:
        mesh = sample_mesh()
        data = to_stl_binary(mesh)
        self.assertEqual(len(data), 84 + 50 * len(mesh.faces))
        self.assertNotIn(b"\r\nsolid", data[:80].lower())
        self.assertFalse(data[:5].lower() == b"solid")
        count = struct.unpack_from("<I", data, 80)[0]
        self.assertEqual(count, len(mesh.faces))
        for i in (0, 1, len(mesh.faces) // 2, len(mesh.faces) - 1):
            rec = struct.unpack_from("<12fH", data, 84 + 50 * i)
            normal = rec[0:3]
            a, b, c = rec[3:6], rec[6:9], rec[9:12]
            self.assertEqual(rec[12], 0)
            face = mesh.faces[i]
            for got, want in zip((a, b, c), (mesh.vertices[face[0]], mesh.vertices[face[1]], mesh.vertices[face[2]])):
                for g, w in zip(got, want):
                    self.assertAlmostEqual(g, w, places=4)
            expected = triangle_normal(mesh.vertices[face[0]], mesh.vertices[face[1]], mesh.vertices[face[2]])
            for g, w in zip(normal, expected):
                self.assertAlmostEqual(g, w, places=5)
            self.assertAlmostEqual(sum(v * v for v in normal), 1.0, places=5)

    def test_stl_header_is_sanitised(self) -> None:
        data = to_stl_binary(cube_mesh(), header="solid tricky ascii header")
        self.assertFalse(data[:5].lower() == b"solid")
        self.assertEqual(len(data), 84 + 50 * 12)

    def test_stl_is_deterministic(self) -> None:
        mesh = cube_mesh()
        self.assertEqual(to_stl_binary(mesh), to_stl_binary(mesh))

    def test_stl_rejects_empty_mesh(self) -> None:
        with self.assertRaises(ValueError):
            to_stl_binary(Mesh([], []))


class ObjTests(unittest.TestCase):
    def test_obj_structure(self) -> None:
        mesh = cube_mesh(2.0)
        text = to_obj(mesh)
        lines = text.splitlines()
        self.assertTrue(lines[0].startswith("# MeshMint OBJ"))
        verts = [ln for ln in lines if ln.startswith("v ")]
        normals = [ln for ln in lines if ln.startswith("vn ")]
        faces = [ln for ln in lines if ln.startswith("f ")]
        self.assertEqual(len(verts), len(mesh.vertices))
        self.assertEqual(len(normals), len(mesh.vertices))
        self.assertEqual(len(faces), len(mesh.faces))
        self.assertIn("o cube", lines)
        for line, original in zip(verts, mesh.vertices):
            nums = [float(x) for x in line.split()[1:]]
            self.assertEqual(len(nums), 3)
            for g, w in zip(nums, original):
                self.assertAlmostEqual(g, w, places=5)
        for line, original in zip(normals, compute_vertex_normals(mesh)):
            nums = [float(x) for x in line.split()[1:]]
            self.assertAlmostEqual(math.sqrt(sum(x * x for x in nums)), 1.0, places=4)
            for g, w in zip(nums, original):
                self.assertAlmostEqual(g, w, places=5)
        for line, face in zip(faces, mesh.faces):
            parts = line.split()[1:]
            self.assertEqual(len(parts), 3)
            indices = []
            for part in parts:
                pieces = part.split("/")
                self.assertEqual(len(pieces), 3)
                self.assertEqual(pieces[0], pieces[2], "normal index mirrors vertex index")
                self.assertEqual(pieces[1], "", "OBJ has no UVs")
                indices.append(int(pieces[0]) - 1)
            self.assertEqual(tuple(indices), face)
            self.assertTrue(all(0 <= i < len(mesh.vertices) for i in indices))

    def test_obj_vase_round_trip(self) -> None:
        mesh = sample_mesh()
        text = to_obj(mesh)
        n_v = sum(1 for ln in text.splitlines() if ln.startswith("v "))
        n_vn = sum(1 for ln in text.splitlines() if ln.startswith("vn "))
        n_f = sum(1 for ln in text.splitlines() if ln.startswith("f "))
        self.assertEqual((n_v, n_vn, n_f), (len(mesh.vertices), len(mesh.vertices), len(mesh.faces)))
        self.assertNotIn("nan", text.lower())
        self.assertNotIn("inf", text.lower())
        self.assertTrue(text.endswith("\n"))

    def test_obj_rejects_empty_mesh(self) -> None:
        with self.assertRaises(ValueError):
            to_obj(Mesh([], []))


class GlbTests(unittest.TestCase):
    def parse_glb(self, data: bytes):
        magic, version, length = struct.unpack_from("<4sII", data, 0)
        self.assertEqual(magic, b"glTF")
        self.assertEqual(version, 2)
        self.assertEqual(length, len(data))
        json_len, json_type = struct.unpack_from("<I4s", data, 12)
        self.assertEqual(json_type, b"JSON")
        self.assertEqual(json_len % 4, 0)
        gltf = json.loads(data[20:20 + json_len].decode("utf-8"))
        bin_off = 20 + json_len
        bin_len, bin_type = struct.unpack_from("<I4s", data, bin_off)
        self.assertEqual(bin_type, b"BIN\x00")
        self.assertEqual(bin_len % 4, 0)
        self.assertEqual(bin_off + 8 + bin_len, len(data))
        blob = data[bin_off + 8:bin_off + 8 + bin_len]
        return gltf, blob

    def test_glb_header_chunks_and_asset(self) -> None:
        mesh = sample_mesh()
        data = to_glb(mesh)
        gltf, blob = self.parse_glb(data)
        self.assertEqual(gltf["asset"]["version"], "2.0")
        self.assertIn("MeshMint", gltf["asset"]["generator"])
        self.assertEqual(len(gltf["buffers"]), 1)
        self.assertEqual(gltf["buffers"][0]["byteLength"], len(blob))
        self.assertNotIn("uri", gltf["buffers"][0])
        self.assertEqual(gltf["scene"], 0)
        self.assertEqual(gltf["scenes"][0]["nodes"], [0])
        primitive = gltf["meshes"][0]["primitives"][0]
        self.assertEqual(primitive["mode"], 4)
        self.assertEqual(primitive["attributes"], {"POSITION": 0, "NORMAL": 1})
        self.assertEqual(primitive["indices"], 2)
        self.assertEqual(gltf["materials"][0]["pbrMetallicRoughness"]["roughnessFactor"], 0.52)
        for view in gltf["bufferViews"]:
            self.assertEqual(view["buffer"], 0)
            self.assertEqual(view["byteOffset"] % 4, 0)
            self.assertLessEqual(view["byteOffset"] + view["byteLength"], len(blob))
        for acc in gltf["accessors"]:
            self.assertEqual(acc["bufferView"] in range(len(gltf["bufferViews"])), True)

    def test_glb_accessor_data_matches_mesh(self) -> None:
        mesh = sample_mesh()
        data = to_glb(mesh)
        gltf, blob = self.parse_glb(data)
        n = len(mesh.vertices)
        m = len(mesh.faces)
        pos_acc, nor_acc, idx_acc = gltf["accessors"]
        self.assertEqual((pos_acc["componentType"], pos_acc["type"], pos_acc["count"]), (5126, "VEC3", n))
        self.assertEqual((nor_acc["componentType"], nor_acc["type"], nor_acc["count"]), (5126, "VEC3", n))
        self.assertEqual((idx_acc["componentType"], idx_acc["type"], idx_acc["count"]), (5125, "SCALAR", m * 3))
        pos_view = gltf["bufferViews"][pos_acc["bufferView"]]
        nor_view = gltf["bufferViews"][nor_acc["bufferView"]]
        idx_view = gltf["bufferViews"][idx_acc["bufferView"]]
        positions = struct.unpack_from(f"<{n * 3}f", blob, pos_view["byteOffset"])
        normals = struct.unpack_from(f"<{n * 3}f", blob, nor_view["byteOffset"])
        indices = struct.unpack_from(f"<{m * 3}I", blob, idx_view["byteOffset"])
        for i, v in enumerate(mesh.vertices):
            for k in range(3):
                self.assertAlmostEqual(positions[i * 3 + k], v[k], delta=2e-3)
        expected_normals = compute_vertex_normals(mesh)
        for i, v in enumerate(expected_normals):
            for k in range(3):
                self.assertAlmostEqual(normals[i * 3 + k], v[k], delta=2e-3)
            length = math.sqrt(sum(normals[i * 3 + k] ** 2 for k in range(3)))
            self.assertAlmostEqual(length, 1.0, delta=2e-3)
        expected_indices = [idx for face in mesh.faces for idx in face]
        self.assertEqual(list(indices), expected_indices)
        self.assertTrue(all(0 <= idx < n for idx in indices))
        stored_pos = [positions[k::3] for k in range(3)]
        stored_min = [min(axis) for axis in stored_pos]
        stored_max = [max(axis) for axis in stored_pos]
        for k in range(3):
            self.assertAlmostEqual(pos_acc["min"][k], stored_min[k], delta=1e-6)
            self.assertAlmostEqual(pos_acc["max"][k], stored_max[k], delta=1e-6)

    def test_glb_cube_and_empty(self) -> None:
        gltf, blob = self.parse_glb(to_glb(cube_mesh(3.0)))
        self.assertEqual(gltf["accessors"][0]["count"], 8)
        self.assertEqual(gltf["accessors"][2]["count"], 36)
        self.assertEqual(gltf["accessors"][0]["min"], [0.0, 0.0, 0.0])
        self.assertEqual(gltf["accessors"][0]["max"], [3.0, 3.0, 3.0])
        self.assertEqual(gltf["buffers"][0]["byteLength"], 8 * 24 + 36 * 4)
        with self.assertRaises(ValueError):
            to_glb(Mesh([], []))

    def test_glb_is_deterministic(self) -> None:
        mesh = cube_mesh()
        self.assertEqual(to_glb(mesh), to_glb(mesh))


class ExportDispatchTests(unittest.TestCase):
    def test_export_mesh_formats(self) -> None:
        mesh = cube_mesh()
        for fmt in SUPPORTED_FORMATS:
            data, mime, ext = export_mesh(mesh, fmt)
            self.assertEqual(ext, fmt)
            self.assertEqual(mime, MIME_TYPES[fmt])
            self.assertGreater(len(data), 100)
        self.assertEqual(export_mesh(mesh, ".STL")[2], "stl")
        self.assertEqual(normalize_format(" GLB "), "glb")
        with self.assertRaises(ValueError):
            normalize_format("step")
        with self.assertRaises(ValueError):
            export_mesh(mesh, "fbx")

    def test_write_mesh_uses_suffix_and_creates_folder(self) -> None:
        mesh = cube_mesh()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "nested" / "out.obj"
            written = write_mesh(mesh, target)
            self.assertEqual(written, target)
            self.assertTrue(written.is_file())
            self.assertTrue(written.read_text(encoding="utf-8").startswith("# MeshMint OBJ"))
            auto = write_mesh(mesh, Path(tmp) / "model.glb")
            self.assertEqual(auto.suffix, ".glb")
            self.assertEqual(auto.read_bytes()[:4], b"glTF")
            # Explicit format wins, and the suffix is corrected to match it.
            fixed = write_mesh(mesh, Path(tmp) / "wrong.stl", fmt="glb")
            self.assertEqual(fixed.name, "wrong.glb")
            self.assertEqual(fixed.read_bytes()[:4], b"glTF")


if __name__ == "__main__":
    unittest.main()
