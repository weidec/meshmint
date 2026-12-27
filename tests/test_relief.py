"""Image → bas-relief: tiny generated PNGs, height fields, and Pillow edge cases."""

from __future__ import annotations

import io
import math
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.helpers import ROOT, tiny_png  # noqa: E402

from meshmint import imaging  # noqa: E402
from meshmint.formats import export_mesh  # noqa: E402
from meshmint.imaging import (  # noqa: E402
    HAS_PILLOW,
    ImageInputError,
    ImagingUnavailableError,
    RELIEF_MODES,
    decode_heightfield,
)
from meshmint.mesh import build_report, mesh_stats  # noqa: E402
from meshmint.relief import ReliefParams, generate_relief  # noqa: E402

DEMO = ROOT / "meshmint" / "web" / "demo-relief.png"


class ReliefParamTests(unittest.TestCase):
    def test_defaults_round_trip(self) -> None:
        params = ReliefParams()
        self.assertEqual(
            params.to_dict(),
            {"width_mm": 120.0, "depth_mm": 8.0, "base_mm": 3.0, "max_grid": 96, "mode": "blend"},
        )
        self.assertEqual(ReliefParams.from_dict(params.to_dict()).to_dict(), params.to_dict())
        self.assertEqual(ReliefParams.from_dict({"max_grid": 32.0}).max_grid, 32)
        self.assertEqual(ReliefParams.from_dict({"mode": "edges"}).mode, "edges")

    def test_invalid_params(self) -> None:
        bad_values = [
            {"mode": "neural"},
            {"max_grid": 4}, {"max_grid": 193}, {"max_grid": 96.5}, {"max_grid": True},
            {"width_mm": 5}, {"width_mm": 999}, {"depth_mm": 0.0}, {"depth_mm": 50},
            {"base_mm": 0.0}, {"base_mm": 40}, {"width_mm": float("nan")},
            {"width_mm": "120"}, {"unknown": 1},
        ]
        for bad in bad_values:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    ReliefParams.from_dict(bad)
        with self.assertRaises(ValueError):
            ReliefParams.from_dict([("width_mm", 80)])  # type: ignore[arg-type]

    def test_mode_list(self) -> None:
        self.assertEqual(set(RELIEF_MODES), {"luminance", "edges", "blend"})


@unittest.skipUnless(HAS_PILLOW, "Pillow is required for raster image tests")
class HeightFieldTests(unittest.TestCase):
    def test_gradient_png_becomes_ordered_height_field(self) -> None:
        png = tiny_png(12, 8, "gradient")
        hf = decode_heightfield(png, max_grid=24, mode="luminance")
        self.assertEqual((hf.cols, hf.rows), (24, 16))
        self.assertEqual((hf.source_width, hf.source_height), (12, 8))
        self.assertEqual(hf.image_format, "PNG")
        self.assertEqual(hf.mode, "luminance")
        flat = [v for row in hf.values for v in row]
        self.assertTrue(all(0.0 <= v <= 1.0 for v in flat))
        self.assertLess(hf.values[0][0], 0.05)
        self.assertGreater(hf.values[0][-1], 0.95)
        for row in hf.values:
            for a, b in zip(row, row[1:]):
                self.assertLessEqual(a, b + 1e-9)
        # each row is the same vertical slice of a horizontal gradient
        for row in hf.values[1:]:
            self.assertEqual(row, hf.values[0])

    def test_portrait_aspect_and_grid_limit(self) -> None:
        png = tiny_png(8, 12, "gradient")
        hf = decode_heightfield(png, max_grid=24, mode="blend")
        self.assertEqual((hf.cols, hf.rows), (16, 24))
        self.assertTrue(all(len(row) == hf.cols for row in hf.values))
        self.assertEqual(len(hf.values), hf.rows)
        wide = decode_heightfield(tiny_png(40, 2, "split"), max_grid=32, mode="luminance")
        self.assertEqual(wide.cols, 32)
        self.assertGreaterEqual(wide.rows, 3, "short side is never below 3 cells")

    def test_edges_and_blend_modes(self) -> None:
        png = tiny_png(24, 16, "checker")
        edges = decode_heightfield(png, max_grid=32, mode="edges")
        blend = decode_heightfield(png, max_grid=32, mode="blend")
        for hf in (edges, blend):
            values = [v for row in hf.values for v in row]
            self.assertTrue(all(0.0 <= v <= 1.0 for v in values))
            self.assertGreater(max(values), 0.2)
        edge_values = [v for row in edges.values for v in row]
        luminance = decode_heightfield(png, max_grid=32, mode="luminance")
        lum_flat = [v for row in luminance.values for v in row]
        # edges response is normalised separately from raw luminance
        self.assertNotEqual(edge_values, lum_flat)
        self.assertNotEqual(
            [v for row in blend.values for v in row],
            [v for row in luminance.values for v in row],
        )

    def test_flat_image_does_not_crash_edges(self) -> None:
        png = tiny_png(10, 10, "flat")
        edges = decode_heightfield(png, max_grid=16, mode="edges")
        self.assertTrue(all(v == 0.0 for row in edges.values for v in row))

    def test_invalid_image_bytes_and_options(self) -> None:
        with self.assertRaises(ImageInputError):
            decode_heightfield(b"definitely not an image")
        with self.assertRaises(ImageInputError):
            decode_heightfield(b"")
        with self.assertRaises(ValueError):
            decode_heightfield(tiny_png(), max_grid=4)
        with self.assertRaises(ValueError):
            decode_heightfield(tiny_png(), max_grid=96, mode="hologram")
        with self.assertRaises(ValueError):
            decode_heightfield(tiny_png(), max_grid=True)  # type: ignore[arg-type]

    def test_only_raster_formats_are_accepted(self) -> None:
        from PIL import Image

        gif = io.BytesIO()
        Image.new("L", (8, 8), 128).save(gif, format="GIF")
        with self.assertRaises(ImageInputError) as ctx:
            decode_heightfield(gif.getvalue(), max_grid=16)
        self.assertIn("PNG", str(ctx.exception))

    def test_exif_transpose_bug_regression(self) -> None:
        # A normal, unrotated PNG must load with its documented orientation.
        hf = decode_heightfield(tiny_png(10, 6, "gradient"), max_grid=20, mode="luminance")
        self.assertEqual((hf.source_width, hf.source_height), (10, 6))
        self.assertEqual((hf.cols, hf.rows), (20, 12))

    def test_missing_pillow_gives_helpful_error(self) -> None:
        with mock.patch.object(imaging, "HAS_PILLOW", False):
            with self.assertRaises(ImagingUnavailableError) as ctx:
                imaging.decode_heightfield(tiny_png(), max_grid=16)
        self.assertIn("Pillow", str(ctx.exception))
        self.assertIn("requirements.txt", str(ctx.exception))


@unittest.skipUnless(HAS_PILLOW, "Pillow is required for raster image tests")
class ReliefMeshTests(unittest.TestCase):
    def test_beautiful_tiny_png_produces_closed_mesh(self) -> None:
        png = tiny_png(12, 8, "gradient")
        for mode in RELIEF_MODES:
            for grid in (8, 24):
                with self.subTest(mode=mode, grid=grid):
                    params = ReliefParams(width_mm=80.0, depth_mm=6.0, base_mm=2.5, max_grid=grid, mode=mode)
                    mesh, design = generate_relief(png, params)
                    stats = mesh_stats(mesh)
                    self.assertTrue(stats["watertight"])
                    self.assertEqual(stats["boundary_edges"], 0)
                    self.assertEqual(stats["nonmanifold_edges"], 0)
                    self.assertEqual(stats["inconsistent_edges"], 0)
                    self.assertEqual(stats["degenerate_triangles"], 0)
                    self.assertGreater(stats["volume_mm3"], 0.0)
                    self.assertEqual(stats["components"], 1)
                    cols, rows = grid, round(grid * 8 / 12)
                    boundary = 2 * (cols + rows)
                    self.assertEqual(stats["triangles"], 2 * cols * rows + 3 * boundary)
                    self.assertEqual(stats["bbox_mm"]["size"][0], 80.0)
                    z_extent = stats["bbox_mm"]["size"][2]
                    self.assertGreaterEqual(z_extent, 2.5 - 1e-6)
                    self.assertLessEqual(z_extent, 2.5 + 6.0 + 1e-6)
                    self.assertEqual(mesh.meta["min_thickness_mm"], 2.5)
                    self.assertEqual(mesh.name, "image_relief")
                    self.assertEqual(design["kind"], "relief")
                    self.assertEqual(design["mode"], mode)
                    self.assertEqual(design["source"], {"width": 12, "height": 8, "format": "PNG"})
                    self.assertEqual((design["cols"], design["rows"]), (grid, round(grid * 8 / 12)))
                    self.assertAlmostEqual(design["width_mm"], 80.0)
                    self.assertAlmostEqual(design["height_mm"], 80.0 * design["rows"] / design["cols"], places=2)
                    report = build_report(mesh, thickness_mm=mesh.meta["min_thickness_mm"])
                    self.assertTrue(report["print_ready"])
                    self.assertEqual(report["warnings"], [])

    def test_relief_is_deterministic(self) -> None:
        png = tiny_png(20, 14, "split")
        params = ReliefParams(width_mm=100.0, depth_mm=5.0, base_mm=3.0, max_grid=32, mode="edges")
        a_mesh, a_design = generate_relief(png, params)
        b_mesh, b_design = generate_relief(png, params)
        self.assertEqual(a_mesh.vertices, b_mesh.vertices)
        self.assertEqual(a_mesh.faces, b_mesh.faces)
        self.assertEqual(a_design, b_design)
        self.assertEqual(export_mesh(a_mesh, "stl")[0], export_mesh(b_mesh, "stl")[0])
        other_mesh, _ = generate_relief(tiny_png(20, 14, "checker"), params)
        self.assertNotEqual(a_mesh.vertices, other_mesh.vertices)

    def test_flat_image_gives_flat_watertight_slab(self) -> None:
        mesh, design = generate_relief(
            tiny_png(9, 9, "flat"), ReliefParams(max_grid=16, base_mm=3.0, depth_mm=4.0, mode="edges")
        )
        stats = mesh_stats(mesh)
        self.assertTrue(stats["watertight"])
        self.assertAlmostEqual(stats["bbox_mm"]["size"][2], 3.0, places=4)
        self.assertAlmostEqual(design["max_height_mm"], 3.0, places=2)
        self.assertGreater(stats["volume_mm3"], 0.0)

    def test_dimensions_follow_width(self) -> None:
        png = tiny_png(16, 8, "gradient")
        mesh, design = generate_relief(png, ReliefParams(width_mm=200.0, max_grid=32, mode="luminance"))
        size = mesh_stats(mesh)["bbox_mm"]["size"]
        self.assertAlmostEqual(size[0], 200.0, places=3)
        self.assertAlmostEqual(size[1], 100.0, places=2)
        self.assertAlmostEqual(design["height_mm"], 100.0, places=2)

    def test_relief_rejects_non_params_and_bad_image(self) -> None:
        with self.assertRaises(ValueError):
            generate_relief(tiny_png(), None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            generate_relief(b"broken", ReliefParams())

    def test_bundled_demo_image(self) -> None:
        self.assertTrue(DEMO.is_file())
        raw = DEMO.read_bytes()
        self.assertEqual(raw[:8], b"\x89PNG\r\n\x1a\n")
        self.assertGreater(len(raw), 1000)
        mesh, design = generate_relief(raw, ReliefParams(max_grid=48, mode="blend"))
        stats = mesh_stats(mesh)
        self.assertTrue(stats["watertight"])
        self.assertEqual(design["source"]["width"], 420)
        self.assertEqual(design["source"]["height"], 300)
        self.assertEqual((design["cols"], design["rows"]), (48, 34))
        self.assertGreater(stats["volume_mm3"], 0.0)

    def test_depth_is_visible_in_z_extent(self) -> None:
        png = tiny_png(24, 16, "split")
        shallow, _ = generate_relief(png, ReliefParams(depth_mm=2.0, base_mm=3.0, max_grid=32, mode="luminance"))
        deep, _ = generate_relief(png, ReliefParams(depth_mm=12.0, base_mm=3.0, max_grid=32, mode="luminance"))
        zs = mesh_stats(shallow)["bbox_mm"]["size"][2]
        zd = mesh_stats(deep)["bbox_mm"]["size"][2]
        self.assertAlmostEqual(zs, 5.0, places=3)
        self.assertAlmostEqual(zd, 15.0, places=3)


if __name__ == "__main__":
    unittest.main()
