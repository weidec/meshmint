"""Core mesh math, parameter validation, and every parametric family."""

from __future__ import annotations

import math
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.helpers import cube_mesh  # noqa: E402

from meshmint.families import (  # noqa: E402
    FAMILIES,
    FAMILY_ORDER,
    FAMILY_SPECS,
    GENERATORS,
    generate_family_mesh,
)
from meshmint.mesh import (  # noqa: E402
    build_report,
    compute_vertex_normals,
    dedupe_vertices,
    edge_analysis,
    make_ring_mesh,
    mesh_bounds,
    mesh_payload,
    mesh_stats,
    orient_outward,
    signed_volume,
    surface_area,
    triangle_normal,
    validate_mesh,
)
from meshmint.params import (  # noqa: E402
    GenerationParams,
    ParamError,
    apply_overrides,
    clamp_value,
)
from meshmint.prompt import generate_text  # noqa: E402

EXPECTED_TRIANGLES = {
    "twisted_vase": 10880,
    "pleated_lantern": 20608,
    "twisted_ring": 7680,
    "fluted_bowl": 17664,
    "gear_medal": 6656,
    "fluted_column": 8832,
}


def family_defaults(family: str) -> GenerationParams:
    return GenerationParams(**FAMILIES[family]["defaults"])


class MeshMathTests(unittest.TestCase):
    def test_unit_cube_stats(self) -> None:
        mesh = cube_mesh(2.0)
        stats = mesh_stats(mesh)
        self.assertEqual(stats["vertices"], 8)
        self.assertEqual(stats["triangles"], 12)
        self.assertAlmostEqual(stats["volume_mm3"], 8.0, places=6)
        self.assertAlmostEqual(stats["surface_area_mm2"], 24.0, places=6)
        self.assertEqual(stats["bbox_mm"]["size"], [2.0, 2.0, 2.0])
        self.assertTrue(stats["watertight"])
        self.assertEqual(stats["boundary_edges"], 0)
        self.assertEqual(stats["nonmanifold_edges"], 0)
        self.assertEqual(stats["inconsistent_edges"], 0)
        self.assertEqual(stats["degenerate_triangles"], 0)
        self.assertEqual(stats["components"], 1)

    def test_cube_helpers(self) -> None:
        mesh = cube_mesh(1.5)
        self.assertAlmostEqual(signed_volume(mesh), 3.375, places=9)
        self.assertAlmostEqual(surface_area(mesh), 13.5, places=9)
        lo, hi, size = mesh_bounds(mesh)
        self.assertEqual(lo, (0.0, 0.0, 0.0))
        self.assertEqual(hi, (1.5, 1.5, 1.5))
        self.assertEqual(size, (1.5, 1.5, 1.5))
        normals = compute_vertex_normals(mesh)
        self.assertEqual(len(normals), 8)
        for n in normals:
            self.assertAlmostEqual(math.sqrt(sum(c * c for c in n)), 1.0, places=9)
        self.assertEqual(triangle_normal((0, 0, 0), (1, 0, 0), (0, 1, 0)), (0.0, 0.0, 1.0))
        self.assertEqual(triangle_normal((0, 0, 0), (1, 0, 0), (2, 0, 0)), (0.0, 0.0, 1.0))

    def test_validate_mesh_rejects_bad_input(self) -> None:
        with self.assertRaises(ValueError):
            validate_mesh(type(cube_mesh())([], []))
        with self.assertRaises(ValueError):
            validate_mesh(type(cube_mesh())([(0.0, 0.0, 0.0)], [(0, 1, 2)]))
        with self.assertRaises(ValueError):
            validate_mesh(type(cube_mesh())([(0.0, float("nan"), 0.0)], [(0, 0, 0)]))
        with self.assertRaises(ValueError):
            validate_mesh(type(cube_mesh())([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1)]))
        with self.assertRaises(ValueError):
            validate_mesh(type(cube_mesh())([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1, 3)]))

    def test_open_mesh_is_not_watertight(self) -> None:
        mesh = type(cube_mesh())([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)], [(0, 1, 2)], name="tri")
        edges = edge_analysis(mesh)
        self.assertEqual(edges["boundary_edges"], 3)
        self.assertFalse(mesh_stats(mesh)["watertight"])

    def test_inconsistent_winding_is_detected(self) -> None:
        mesh = cube_mesh()
        a, b, c = mesh.faces[0]
        mesh.faces[0] = (a, c, b)
        edges = edge_analysis(mesh)
        self.assertGreater(edges["inconsistent_edges"], 0)
        self.assertFalse(mesh_stats(mesh)["watertight"])

    def test_nonmanifold_and_degenerate(self) -> None:
        verts = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.5, 1.0, 0.0), (0.5, 0.0, 1.0), (0.5, -1.0, 0.0)]
        fan = type(cube_mesh())(verts, [(0, 1, 2), (1, 0, 3), (0, 1, 4)], name="fan")
        self.assertEqual(edge_analysis(fan)["nonmanifold_edges"], 1)
        self.assertFalse(mesh_stats(fan)["watertight"])
        flat = type(cube_mesh())([(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)], [(0, 1, 2)], name="flat")
        self.assertEqual(edge_analysis(flat)["degenerate_triangles"], 1)
        self.assertEqual(mesh_stats(flat)["degenerate_triangles"], 1)

    def test_orient_outward_flips_inverted_cube(self) -> None:
        mesh = cube_mesh()
        mesh.faces = [(a, c, b) for a, b, c in mesh.faces]
        self.assertLess(signed_volume(mesh), 0.0)
        orient_outward(mesh)
        self.assertGreater(signed_volume(mesh), 0.0)
        self.assertTrue(mesh_stats(mesh)["watertight"])

    def test_make_ring_mesh_is_closed(self) -> None:
        n = 16
        rings = [(0.0, None), (0.0, [1.0] * n), (1.0, [1.0] * n), (1.0, None)]
        mesh = make_ring_mesh(rings, name="cylinder")
        stats = mesh_stats(mesh)
        self.assertTrue(stats["watertight"])
        self.assertEqual(stats["components"], 1)
        expected = 0.5 * n * math.sin(2.0 * math.pi / n)  # area of the regular n-gon
        self.assertAlmostEqual(signed_volume(mesh), expected, places=6)
        with self.assertRaises(ValueError):
            make_ring_mesh([(0.0, None)], name="broken")
        with self.assertRaises(ValueError):
            make_ring_mesh([(0.0, [1.0] * 8), (1.0, [1.0] * 12)], name="broken")

    def test_report_and_payload(self) -> None:
        report = build_report(cube_mesh(1.0), thickness_mm=1.0)
        self.assertFalse(report["print_ready"])
        joined = " ".join(report["warnings"])
        self.assertIn("最小包围盒尺寸", joined)
        self.assertIn("1.2 mm", joined)
        big = build_report(cube_mesh(20.0))
        self.assertTrue(big["print_ready"])
        self.assertEqual(big["warnings"], [])
        payload = mesh_payload(cube_mesh(), digits=3)
        self.assertEqual(payload["vertex_count"], 8)
        self.assertEqual(payload["triangle_count"], 12)
        self.assertEqual(len(payload["vertices"]), 8)
        self.assertEqual(len(payload["normals"]), 8)
        self.assertEqual(len(payload["triangles"]), 12)

    def test_dedupe_vertices(self) -> None:
        mesh = dedupe_vertices(
            [(0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 0)],
            [(0, 1, 2), (3, 1, 2), (0, 0, 1)],
        )
        self.assertEqual(len(mesh.vertices), 3)
        self.assertEqual(len(mesh.faces), 2)


class ParamTests(unittest.TestCase):
    def test_defaults_and_round_trip(self) -> None:
        p = GenerationParams()
        self.assertEqual(p.to_dict(), {"size_mm": 120.0, "detail": 80, "ribs": 8, "twist": 0.25, "wall_mm": 2.4})
        self.assertEqual(GenerationParams.from_dict(p.to_dict()).to_dict(), p.to_dict())
        self.assertEqual(GenerationParams.from_dict({"detail": 64}).detail, 64)
        self.assertEqual(GenerationParams.from_dict({"detail": 64.0}).detail, 64)
        self.assertEqual(clamp_value("size_mm", 9999), 400.0)

    def test_invalid_params(self) -> None:
        for bad in (
            {"size_mm": 1}, {"size_mm": 500}, {"detail": 23}, {"detail": 193},
            {"detail": 40.5}, {"ribs": 2}, {"twist": 1.5}, {"wall_mm": 0.1},
            {"size_mm": float("nan")}, {"size_mm": float("inf")},
            {"size_mm": "big"}, {"detail": True},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ParamError):
                    GenerationParams.from_dict(bad)
        with self.assertRaises(ParamError):
            GenerationParams.from_dict({"unknown": 1})
        with self.assertRaises(ParamError):
            GenerationParams.from_dict([("size_mm", 100)])  # type: ignore[arg-type]

    def test_apply_overrides_is_partial(self) -> None:
        base = GenerationParams(size_mm=130.0, detail=96)
        changed = apply_overrides(base, {"ribs": 12, "twist": 0.5})
        self.assertEqual(changed.ribs, 12)
        self.assertEqual(changed.twist, 0.5)
        self.assertEqual(changed.size_mm, 130.0)
        self.assertEqual(base.ribs, 8)
        self.assertEqual(apply_overrides(base, None).to_dict(), base.to_dict())
        with self.assertRaises(ParamError):
            apply_overrides(base, {"unknown": 1})


class FamilyTests(unittest.TestCase):
    def test_registry_matches_specs(self) -> None:
        self.assertEqual(FAMILY_ORDER, [s["id"] for s in FAMILY_SPECS])
        self.assertEqual(set(GENERATORS), set(FAMILY_ORDER))
        self.assertEqual(len(FAMILY_ORDER), 6)
        for spec in FAMILY_SPECS:
            self.assertTrue(spec["example_prompt"])
            self.assertIn("hollow", spec)
            self.assertTrue(spec["keywords"])

    def test_every_family_is_closed_deterministic_and_finite(self) -> None:
        for spec in FAMILY_SPECS:
            family = spec["id"]
            variant = "gear" if family == "gear_medal" else None
            p = family_defaults(family)
            with self.subTest(family=family):
                a = generate_family_mesh(family, p, seed=spec["example_seed"], variant=variant)
                b = generate_family_mesh(family, p, seed=spec["example_seed"], variant=variant)
                validate_mesh(a)
                self.assertEqual(a.vertices, b.vertices, "same seed must reproduce vertices")
                self.assertEqual(a.faces, b.faces, "same seed must reproduce faces")
                self.assertEqual(a.faces[:0], [])
                for v in a.vertices:
                    self.assertEqual(len(v), 3)
                    self.assertTrue(all(math.isfinite(c) for c in v))
                n = len(a.vertices)
                for face in a.faces:
                    self.assertEqual(len(face), 3)
                    self.assertTrue(all(isinstance(i, int) and 0 <= i < n for i in face))
                stats = mesh_stats(a)
                self.assertTrue(stats["watertight"], f"{family} must be watertight")
                self.assertEqual(stats["boundary_edges"], 0)
                self.assertEqual(stats["nonmanifold_edges"], 0)
                self.assertEqual(stats["inconsistent_edges"], 0)
                self.assertEqual(stats["degenerate_triangles"], 0)
                self.assertGreater(stats["volume_mm3"], 0.0)
                self.assertGreater(stats["surface_area_mm2"], 0.0)
                self.assertEqual(stats["triangles"], EXPECTED_TRIANGLES[family])
                self.assertEqual(stats["vertices"], len(a.vertices))
                self.assertEqual(stats["components"], 1)
                self.assertEqual(a.name, family)

    def test_different_seeds_change_geometry_but_keep_topology(self) -> None:
        for spec in FAMILY_SPECS:
            family = spec["id"]
            variant = "gear" if family == "gear_medal" else None
            p = family_defaults(family)
            with self.subTest(family=family):
                a = generate_family_mesh(family, p, seed=1, variant=variant)
                b = generate_family_mesh(family, p, seed=2, variant=variant)
                self.assertNotEqual(a.vertices, b.vertices)
                self.assertEqual(len(a.faces), len(b.faces))
                self.assertTrue(mesh_stats(b)["watertight"])

    def test_primary_dimension_and_detail_have_effect(self) -> None:
        for spec in FAMILY_SPECS:
            family = spec["id"]
            variant = "gear" if family == "gear_medal" else None
            defaults = dict(spec["defaults"])
            with self.subTest(family=family):
                small = generate_family_mesh(
                    family, GenerationParams(**{**defaults, "size_mm": 60.0}), 3, variant
                )
                big = generate_family_mesh(
                    family, GenerationParams(**{**defaults, "size_mm": 180.0}), 3, variant
                )
                self.assertGreater(max(mesh_bounds(big)[2]), 2.2 * max(mesh_bounds(small)[2]) - 1)
                lo_detail = generate_family_mesh(
                    family, GenerationParams(**{**defaults, "detail": 24}), 3, variant
                )
                hi_detail = generate_family_mesh(
                    family, GenerationParams(**{**defaults, "detail": 192}), 3, variant
                )
                self.assertGreater(len(hi_detail.faces), len(lo_detail.faces))
                self.assertTrue(mesh_stats(hi_detail)["watertight"])

    def test_hollow_families_report_wall_thickness(self) -> None:
        for spec in FAMILY_SPECS:
            if not spec["hollow"]:
                continue
            with self.subTest(family=spec["id"]):
                mesh = generate_family_mesh(spec["id"], family_defaults(spec["id"]), 5)
                self.assertTrue(mesh.meta["hollow"])
                self.assertLessEqual(mesh.meta["min_thickness_mm"], mesh.meta["requested_wall_mm"])
                self.assertGreater(mesh.meta["min_thickness_mm"], 0.0)
                self.assertGreater(mesh.meta["floor_mm"], 0.0)

    def test_gear_and_medal_variants_differ(self) -> None:
        p = family_defaults("gear_medal")
        gear = generate_family_mesh("gear_medal", p, 9, "gear")
        medal = generate_family_mesh("gear_medal", p, 9, "medal")
        self.assertEqual(gear.meta["variant"], "gear")
        self.assertEqual(medal.meta["variant"], "medal")
        self.assertNotEqual(gear.vertices, medal.vertices)
        self.assertGreater(gear.meta["base_thickness_mm"], medal.meta["base_thickness_mm"])
        for mesh in (gear, medal):
            self.assertTrue(mesh_stats(mesh)["watertight"])

    def test_extreme_parameters_stay_watertight(self) -> None:
        cases = [
            {"size_mm": 400.0, "detail": 192, "ribs": 32, "twist": 1.0, "wall_mm": 0.8},
            {"size_mm": 20.0, "detail": 24, "ribs": 4, "twist": 0.0, "wall_mm": 20.0},
        ]
        for spec in FAMILY_SPECS:
            family = spec["id"]
            for raw in cases:
                with self.subTest(family=family, size=raw["size_mm"], detail=raw["detail"]):
                    mesh = generate_family_mesh(family, GenerationParams(**raw), 0, "medal" if family == "gear_medal" else None)
                    stats = mesh_stats(mesh)
                    self.assertTrue(stats["watertight"])
                    self.assertGreater(stats["volume_mm3"], 0.0)
                    self.assertEqual(stats["degenerate_triangles"], 0)

    def test_rejects_unknown_family(self) -> None:
        with self.assertRaises(ValueError):
            generate_family_mesh("teapot", GenerationParams(), 0)


class StdlibOnlyTests(unittest.TestCase):
    def test_text_generation_works_without_pillow(self) -> None:
        code = (
            "import sys\n"
            "sys.modules['PIL'] = None\n"
            "from meshmint import imaging\n"
            "assert imaging.HAS_PILLOW is False, 'Pillow should look unavailable'\n"
            "from meshmint.prompt import generate_text\n"
            "mesh, design, report = generate_text('扭转花瓶，高约 130 mm', seed=3, family='twisted_vase')\n"
            "assert report['stats']['watertight'] is True\n"
            "assert report['print_ready'] is True\n"
            "from meshmint.formats import export_mesh\n"
            "for fmt in ('stl', 'obj', 'glb'):\n"
            "    data, mime, ext = export_mesh(mesh, fmt)\n"
            "    assert len(data) > 1000 and ext == fmt and mime\n"
            "from meshmint.imaging import decode_heightfield, ImagingUnavailableError\n"
            "try:\n"
            "    decode_heightfield(b'not-an-image')\n"
            "except ImagingUnavailableError as exc:\n"
            "    assert 'Pillow' in str(exc)\n"
            "else:\n"
            "    raise AssertionError('image mode should need Pillow')\n"
            "print('stdlib-only-ok', design['family'])\n"
        )
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(ROOT), capture_output=True, text=True, timeout=180,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stdlib-only-ok twisted_vase", result.stdout)


if __name__ == "__main__":
    unittest.main()
