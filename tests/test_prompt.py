"""Prompt parsing: keyword routing, numeric extraction, overrides and variants."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from meshmint.families import FAMILY_ORDER, FAMILY_SPECS  # noqa: E402
from meshmint.formats import to_stl_binary  # noqa: E402
from meshmint.params import GenerationParams, ParamError  # noqa: E402
from meshmint.prompt import (  # noqa: E402
    MAX_PROMPT_LENGTH,
    MAX_SEED,
    detect_family,
    generate_text,
    normalise_family,
    normalise_text,
    resolve_text,
    validate_seed,
)


class RoutingTests(unittest.TestCase):
    def test_chinese_and_english_keywords(self) -> None:
        cases = {
            "扭转花瓶，螺旋棱线，高约 130 mm": "twisted_vase",
            "a twisted spiral vase": "twisted_vase",
            "折纸灯笼，14 道褶": "pleated_lantern",
            "paper lantern lampshade": "pleated_lantern",
            "扭转圆环吊坠": "twisted_ring",
            "a chunky torus ring": "twisted_ring",
            "花瓣碗，12 瓣外翻碗沿": "fluted_bowl",
            "a fluted bowl": "fluted_bowl",
            "齿轮勋章，16 齿": "gear_medal",
            "commemorative coin badge": "gear_medal",
            "罗马立柱，12 道凹槽": "fluted_column",
            "classical fluted column": "fluted_column",
        }
        for prompt, expected in cases.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(detect_family(normalise_text(prompt))[0], expected)

    def test_unknown_prompt_falls_back_by_seed(self) -> None:
        for seed in range(0, 13):
            family, keywords = detect_family("something entirely abstract", seed=seed)
            self.assertEqual(family, FAMILY_ORDER[seed % len(FAMILY_ORDER)])
            self.assertEqual(keywords, [])

    def test_examples_route_to_their_family(self) -> None:
        for spec in FAMILY_SPECS:
            with self.subTest(family=spec["id"]):
                family, matched = detect_family(normalise_text(spec["example_prompt"]), seed=spec["example_seed"])
                self.assertEqual(family, spec["id"])
                self.assertTrue(matched)

    def test_manual_family_wins(self) -> None:
        plan = resolve_text("这个提示词没什么关键词", family="fluted_column")
        self.assertEqual(plan.family, "fluted_column")
        self.assertTrue(plan.manual_family)
        plan = resolve_text("扭转花瓶", family="fluted_column")
        self.assertEqual(plan.family, "fluted_column")
        plan = resolve_text("齿轮勋章", family="auto")
        self.assertEqual(plan.family, "gear_medal")
        self.assertFalse(plan.manual_family)

    def test_normalise_text_and_family(self) -> None:
        self.assertEqual(normalise_text("  扭转花瓶，  高约１３０ＭＭ "), "扭转花瓶, 高约130mm")
        self.assertIsNone(normalise_family("AUTO"))
        self.assertIsNone(normalise_family(""))
        self.assertEqual(normalise_family(" Twisted_Vase "), "twisted_vase")
        with self.assertRaises(ValueError):
            normalise_family("teapot")


class ExtractionTests(unittest.TestCase):
    def params(self, prompt: str, **kwargs) -> GenerationParams:
        return resolve_text(prompt, **kwargs).params

    def test_explicit_size_in_mm_and_cm(self) -> None:
        self.assertEqual(self.params("扭转花瓶，高约 200 mm").size_mm, 200.0)
        self.assertEqual(self.params("扭转花瓶，高约 15 cm").size_mm, 150.0)
        self.assertEqual(self.params("a vase, height 88mm").size_mm, 88.0)
        self.assertEqual(self.params("花瓣碗，宽约 150 mm").size_mm, 150.0)
        self.assertEqual(self.params("花瓶 18 厘米").size_mm, 180.0)

    def test_size_is_clamped(self) -> None:
        self.assertEqual(self.params("扭转花瓶，高 9999 mm").size_mm, 400.0)
        self.assertEqual(self.params("扭转花瓶，高 1 mm").size_mm, 20.0)

    def test_wall_thickness_does_not_become_size(self) -> None:
        # Regression: "壁厚 2.4 mm" used to be swallowed by the generic "<n> mm" size pattern.
        parsed = self.params("扭转花瓶，壁厚 2.4 mm")
        self.assertEqual(parsed.wall_mm, 2.4)
        self.assertEqual(parsed.size_mm, 130.0)
        parsed = self.params("扭转花瓶，壁厚 3.2 mm，高约 180 mm")
        self.assertEqual(parsed.wall_mm, 3.2)
        self.assertEqual(parsed.size_mm, 180.0)
        self.assertEqual(self.params("折纸灯笼，wall thickness 3 mm").wall_mm, 3.0)
        self.assertEqual(self.params("折纸灯笼，壁厚 2.5 厘米").wall_mm, 20.0)

    def test_rib_counts(self) -> None:
        self.assertEqual(self.params("折纸灯笼，14 道褶").ribs, 14)
        self.assertEqual(self.params("花瓣碗，12 瓣").ribs, 12)
        self.assertEqual(self.params("齿轮勋章，16 齿").ribs, 16)
        self.assertEqual(self.params("罗马立柱，12 道凹槽").ribs, 12)
        self.assertEqual(self.params("vase with 10 ribs").ribs, 10)
        self.assertEqual(self.params("折纸灯笼，999 道褶").ribs, 32)
        self.assertEqual(self.params("折纸灯笼，1 道褶").ribs, 4)

    def test_twist_forms(self) -> None:
        self.assertAlmostEqual(self.params("扭转花瓶，扭转 0.5 圈").twist, 0.5)
        self.assertAlmostEqual(self.params("扭转花瓶，扭转 50%").twist, 0.5)
        self.assertAlmostEqual(self.params("扭转花瓶，扭转 80").twist, 0.8)
        self.assertAlmostEqual(self.params("twisted vase, twist 0.3").twist, 0.3)
        self.assertEqual(self.params("扭转花瓶，不要扭转").twist, 0.0)
        self.assertEqual(self.params("twisted vase, no twist").twist, 0.0)
        # bare twist adjectives nudge a low-twist family above the visible threshold
        self.assertAlmostEqual(self.params("罗马立柱，螺旋凹槽").twist, 0.35)
        # an explicit number always wins over the adjective nudge
        self.assertAlmostEqual(self.params("罗马立柱，螺旋 0.2 圈").twist, 0.2)

    def test_detail(self) -> None:
        self.assertEqual(self.params("扭转花瓶，细节 120").detail, 120)
        self.assertEqual(self.params("vase, resolution 48").detail, 48)
        self.assertEqual(self.params("扭转花瓶，细节 999").detail, 192)
        self.assertEqual(self.params("扭转花瓶，细节 2").detail, 24)

    def test_full_width_digits_are_folded(self) -> None:
        parsed = self.params("扭转花瓶，高约１３０ｍｍ，细节１００")
        self.assertEqual(parsed.size_mm, 130.0)
        self.assertEqual(parsed.detail, 100)

    def test_family_defaults_apply_when_nothing_is_mentioned(self) -> None:
        plan = resolve_text("花瓶", family="twisted_vase")
        self.assertEqual(plan.params.to_dict(), FAMILY_SPECS[0]["defaults"])

    def test_overrides_beat_prompt(self) -> None:
        plan = resolve_text("扭转花瓶，高约 200 mm，12 道棱", overrides={"size_mm": 95.0, "ribs": 6})
        self.assertEqual(plan.params.size_mm, 95.0)
        self.assertEqual(plan.params.ribs, 6)
        with self.assertRaises(ParamError):
            resolve_text("扭转花瓶", overrides={"nope": 1})
        with self.assertRaises(ParamError):
            resolve_text("扭转花瓶", overrides={"size_mm": 9999})
        with self.assertRaises(ParamError):
            resolve_text("扭转花瓶", overrides={"detail": 40.5})


class VariantAndGenerateTests(unittest.TestCase):
    def test_gear_medal_variant_from_text(self) -> None:
        self.assertEqual(resolve_text("齿轮勋章，16 齿").variant, "gear")
        self.assertEqual(resolve_text("一枚纪念章").variant, "medal")
        self.assertEqual(resolve_text("a medal with stars").variant, "medal")
        self.assertIsNone(resolve_text("扭转花瓶").variant)

    def test_generate_text_returns_consistent_triplet(self) -> None:
        mesh, design, report = generate_text(
            "扭转花瓶，螺旋棱线，高约 130 mm", seed=7, family="twisted_vase"
        )
        self.assertEqual(design["kind"], "text")
        self.assertEqual(design["family"], "twisted_vase")
        self.assertEqual(design["family_name"], "扭转花瓶")
        self.assertEqual(design["family_en"], "Twisted Vase")
        self.assertEqual(design["seed"], 7)
        self.assertEqual(design["params"]["size_mm"], 130.0)
        self.assertEqual(design["filename_base"], "meshmint-twisted_vase-7")
        self.assertTrue(design["hollow"])
        self.assertEqual(design["prompt"], "扭转花瓶，螺旋棱线，高约 130 mm")
        self.assertEqual(report["stats"]["triangles"], len(mesh.faces))
        self.assertEqual(report["stats"]["vertices"], len(mesh.vertices))
        self.assertTrue(report["print_ready"])
        self.assertEqual(report["warnings"], [])
        self.assertEqual(report["stats"]["bbox_mm"]["size"][2], 130.0)

    def test_generate_text_is_byte_deterministic(self) -> None:
        a = generate_text("齿轮勋章，16 齿，外径约 110 mm", seed=16, family="gear_medal")
        b = generate_text("齿轮勋章，16 齿，外径约 110 mm", seed=16, family="gear_medal")
        c = generate_text("齿轮勋章，16 齿，外径约 110 mm", seed=17, family="gear_medal")
        self.assertEqual(to_stl_binary(a[0]), to_stl_binary(b[0]))
        self.assertEqual(a[1], b[1])
        self.assertNotEqual(to_stl_binary(a[0]), to_stl_binary(c[0]))
        self.assertEqual(a[1]["variant"], "gear")

    def test_all_example_prompts_generate(self) -> None:
        for spec in FAMILY_SPECS:
            with self.subTest(family=spec["id"]):
                mesh, design, report = generate_text(
                    spec["example_prompt"], seed=spec["example_seed"], family=spec["id"]
                )
                self.assertEqual(design["family"], spec["id"])
                self.assertEqual(report["stats"]["triangles"], len(mesh.faces))
                self.assertTrue(report["stats"]["watertight"])
                self.assertGreater(report["stats"]["volume_mm3"], 0.0)


class ValidationTests(unittest.TestCase):
    def test_prompt_validation(self) -> None:
        for bad in ("", "   ", "\n\t"):
            with self.assertRaises(ValueError):
                resolve_text(bad)
        with self.assertRaises(ValueError):
            resolve_text("x" * (MAX_PROMPT_LENGTH + 1))
        self.assertEqual(resolve_text("x" * MAX_PROMPT_LENGTH).prompt, "x" * MAX_PROMPT_LENGTH)
        with self.assertRaises(ValueError):
            resolve_text(None)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            resolve_text("花瓶", family="spaceship")

    def test_seed_validation(self) -> None:
        self.assertEqual(validate_seed(0), 0)
        self.assertEqual(validate_seed(MAX_SEED), MAX_SEED)
        for bad in (-1, MAX_SEED + 1, 1.0, "3", True, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_seed(bad)

    def test_seed_affects_default_fallback(self) -> None:
        plan = resolve_text("abstract object", seed=5)
        self.assertEqual(plan.family, FAMILY_ORDER[5 % len(FAMILY_ORDER)])
        self.assertEqual(plan.params.to_dict(), FAMILY_SPECS[5 % len(FAMILY_ORDER)]["defaults"])
        with self.assertRaises(ValueError):
            resolve_text("花瓶", seed=-3)


if __name__ == "__main__":
    unittest.main()
