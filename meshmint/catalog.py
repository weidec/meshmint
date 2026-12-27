"""JSON-serialisable catalog consumed by the web UI and CLI ``families``."""

from __future__ import annotations

from typing import Any

from .families import FAMILY_SPECS
from .imaging import RELIEF_MODES
from .relief import ReliefParams

TEXT_UI_LIMITS = {
    "size_mm": [40.0, 260.0],
    "detail": [24, 192],
    "ribs": [4, 32],
    "twist": [0.0, 1.0],
    "wall_mm": [1.2, 8.0],
}

RELIEF_UI_LIMITS = {
    "width_mm": [40.0, 240.0],
    "depth_mm": [1.0, 20.0],
    "base_mm": [1.0, 10.0],
    "max_grid": [32, 160],
}

RELIEF_MODE_INFO = [
    {
        "id": "blend",
        "label": "混合",
        "hint": "65% 亮度 + 35% 边缘；层次最丰富，适合大多数图片。",
    },
    {
        "id": "luminance",
        "label": "亮度",
        "hint": "亮处更高、暗处更低；直接使用灰度，像压印一张黑白照片。",
    },
    {
        "id": "edges",
        "label": "边缘",
        "hint": "Sobel 轮廓 → 高度；像一枚线稿压印的浮雕章。",
    },
]


def build_catalog() -> dict[str, Any]:
    families: list[dict[str, Any]] = []
    examples: list[dict[str, Any]] = []
    for spec in FAMILY_SPECS:
        families.append(
            {
                "id": spec["id"],
                "name": spec["name"],
                "en": spec["en"],
                "tagline": spec["tagline"],
                "description": spec["description"],
                "hollow": spec["hollow"],
                "icon": spec["icon"],
                "ribs_label": spec["ribs_label"],
                "twist_label": spec["twist_label"],
                "defaults": dict(spec["defaults"]),
            }
        )
        examples.append(
            {
                "id": spec["id"].replace("_", "-"),
                "label": spec["name"],
                "prompt": spec["example_prompt"],
                "seed": spec["example_seed"],
                "family_hint": spec["id"],
                "tagline": spec["tagline"],
                "icon": spec["icon"],
            }
        )
    return {
        "families": families,
        "examples": examples,
        "text_limits": TEXT_UI_LIMITS,
        "relief": {
            "modes": RELIEF_MODE_INFO,
            "mode_ids": list(RELIEF_MODES),
            "defaults": ReliefParams().to_dict(),
            "limits": RELIEF_UI_LIMITS,
            "demo": "demo-relief.png",
            "demo_label": "像素远山",
            "max_upload_mb": 12,
        },
    }


__all__ = [
    "TEXT_UI_LIMITS",
    "RELIEF_UI_LIMITS",
    "RELIEF_MODE_INFO",
    "build_catalog",
]
