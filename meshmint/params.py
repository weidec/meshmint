"""Validated generation parameters shared by the CLI, API and generators."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any, Mapping


class ParamError(ValueError):
    """Raised when a parameter is outside its documented range."""


# Hard limits. The web sliders use a friendly subset; the parser/CLI can use
# the full range. Keeping these in one place makes error messages consistent.
LIMITS: dict[str, tuple[float, float]] = {
    "size_mm": (20.0, 400.0),
    "detail": (24.0, 192.0),
    "ribs": (4.0, 32.0),
    "twist": (0.0, 1.0),
    "wall_mm": (0.8, 20.0),
}


def clamp_value(name: str, value: float) -> float:
    lo, hi = LIMITS[name]
    return max(lo, min(hi, value))


@dataclass
class GenerationParams:
    """User-facing controls for all parametric families.

    ``size_mm`` is the principal dimension: height for upright pieces, and
    overall diameter/width for ring, bowl and medal pieces. ``detail`` is a
    relative segment-density control; generators turn it into real vertex
    counts. ``ribs`` is interpreted per family (flutes, pleats, teeth, ...).
    ``twist`` is measured in turns (0..1) over the relevant axis. ``wall_mm``
    only applies to hollow shells.
    """

    size_mm: float = 120.0
    detail: int = 80
    ribs: int = 8
    twist: float = 0.25
    wall_mm: float = 2.4

    def __post_init__(self) -> None:
        for name in ("detail", "ribs"):
            raw = getattr(self, name)
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ParamError(f"参数 {name} 必须是整数。")
            if isinstance(raw, float) and (raw != raw or raw in (float("inf"), float("-inf"))):
                raise ParamError(f"参数 {name} 必须是有限整数。")
            if raw != int(raw):
                raise ParamError(f"参数 {name} 必须是整数。")
        object.__setattr__(self, "size_mm", float(self.size_mm))
        object.__setattr__(self, "detail", int(self.detail))
        object.__setattr__(self, "ribs", int(self.ribs))
        object.__setattr__(self, "twist", float(self.twist))
        object.__setattr__(self, "wall_mm", float(self.wall_mm))
        self.validate()

    def validate(self) -> None:
        for name, value in self.to_dict().items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ParamError(f"参数 {name} 必须是数字。")
            if value != value or value in (float("inf"), float("-inf")):
                raise ParamError(f"参数 {name} 必须是有限数字。")
            lo, hi = LIMITS[name]
            if not (lo <= value <= hi):
                if name in ("detail", "ribs"):
                    raise ParamError(f"参数 {name} 应在 {int(lo)}–{int(hi)} 之间。")
                raise ParamError(f"参数 {name} 应在 {lo:g}–{hi:g} 之间。")
        if self.detail != int(self.detail):
            raise ParamError("参数 detail 必须是整数。")
        if self.ribs != int(self.ribs):
            raise ParamError("参数 ribs 必须是整数。")

    def to_dict(self) -> dict[str, Any]:
        return {
            "size_mm": round(self.size_mm, 3),
            "detail": int(self.detail),
            "ribs": int(self.ribs),
            "twist": round(self.twist, 4),
            "wall_mm": round(self.wall_mm, 3),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None, *, base: "GenerationParams | None" = None) -> "GenerationParams":
        values = (base or cls()).to_dict()
        if data is not None:
            if not isinstance(data, Mapping):
                raise ParamError("params 必须是对象。")
            for key, value in data.items():
                if key not in LIMITS:
                    raise ParamError(f"未知参数：{key}")
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise ParamError(f"参数 {key} 必须是数字。")
                values[key] = value
        return cls(**values)

    @classmethod
    def field_names(cls) -> set[str]:
        return {f.name for f in fields(cls)}


def apply_overrides(base: GenerationParams, data: Mapping[str, Any] | None) -> GenerationParams:
    """Return a copy of ``base`` with a partial, validated override mapping."""

    if data is None:
        return GenerationParams(**base.to_dict())
    if not isinstance(data, Mapping):
        raise ParamError("params 必须是对象。")
    values = base.to_dict()
    for key, value in data.items():
        if key not in LIMITS:
            raise ParamError(f"未知参数：{key}")
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ParamError(f"参数 {key} 必须是数字。")
        if isinstance(value, float) and (value != value or value in (float("inf"), float("-inf"))):
            raise ParamError(f"参数 {key} 必须是有限数字。")
        values[key] = value
    return GenerationParams(**values)
