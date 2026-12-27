"""Text prompt → family, variant and parameters. Deterministic and offline.

This is a transparent keyword-and-regex parser, not a language model: nouns
pick a family, adjectives can break ties, and explicit measurements override
family defaults. Callers may supply a manual family and/or parameter overrides;
overrides win over prompt text.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Mapping

from .families import (
    FAMILIES,
    FAMILY_ORDER,
    FAMILY_SPECS,
    _gear_variant_from_text,
    generate_family_mesh,
)
from .mesh import Mesh, build_report
from .params import (
    LIMITS,
    GenerationParams,
    ParamError,
    apply_overrides,
    clamp_value,
)

MAX_PROMPT_LENGTH = 500
MAX_SEED = 2_147_483_647

_NUM = r"(?P<num>\d+(?:\.\d+)?)"
_UNIT = r"(?P<unit>mm|毫米|cm|厘米|公分)"
_FILL = r"\s*(?:(?:约|为|是|有|is|of|about|approx\.?|approximately|:|=)\s*)*"

_SIZE_PATTERNS = [
    re.compile(r"(?:高度|高|height|tall)\s*" + _FILL + _NUM + r"\s*" + _UNIT),
    re.compile(r"(?:外径|直径|宽度|宽|diameter|width)\s*" + _FILL + _NUM + r"\s*" + _UNIT),
    re.compile(_NUM + r"\s*" + _UNIT),
]
_WALL_PATTERN = re.compile(
    r"(?:壁厚|墙厚|肉厚|wall(?:\s*thickness)?)\s*" + _FILL + _NUM
    + r"\s*(?P<unit>mm|毫米|cm|厘米|公分)?"
)
_RIB_PATTERNS = [
    re.compile(
        _NUM
        + r"\s*(?:条|道|个|片)?\s*(?:褶裥|褶皱|花瓣|凹槽|柱槽|环纹|辐条|棱|瓣|褶|齿|槽)"
    ),
    re.compile(_NUM + r"\s*(?:ribs?|flutes?|pleats?|teeth|tooth|lobes?|petals?)\b"),
    re.compile(
        r"(?:花瓣数量|花瓣数|凹槽数|柱槽数|环纹数|棱数|瓣数|齿数|褶数|槽数|"
        r"rib\s+count|flute\s+count|pleat\s+count|tooth\s+count|teeth\s+count|"
        r"ribs?|flutes?|pleats?|teeth|tooth|lobes?|petals?)\s*"
        + _FILL
        + _NUM
    ),
]
_TWIST_PATTERN = re.compile(
    r"(?:扭转|扭曲|螺旋|扭绞|twist|twisted|spiral)\s*"
    r"(?:程度|角度|圈数|turns?|ratio)?\s*"
    + _FILL
    + _NUM
    + r"\s*(?P<unit>%|％|圈|turns?)?"
)
_DETAIL_PATTERN = re.compile(
    r"(?:细节|精细度|细分|网格细节|detail|resolution)\s*"
    r"(?:程度|count|level)?\s*"
    + _FILL
    + _NUM
)
_NEGATIVE_TWIST = (
    "不扭转", "无扭转", "不要扭转", "不旋转", "无螺旋", "不要螺旋",
    "untwisted", "no twist", "without twist", "no spiral", "without spiral",
)
_TWIST_WORDS = ("扭转", "扭曲", "螺旋", "扭绞", "twisted", "twist", "spiral")


@dataclass
class TextPlan:
    family: str
    params: GenerationParams
    seed: int
    prompt: str
    variant: str | None = None
    matched_keywords: list[str] = field(default_factory=list)
    manual_family: bool = False
    normalized: str = ""


def validate_seed(seed: Any) -> int:
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed 必须是 0–2147483647 的整数。")
    if seed < 0 or seed > MAX_SEED:
        raise ValueError("seed 必须是 0–2147483647 的整数。")
    return seed


def normalise_text(text: str) -> str:
    """NFKC-fold full-width digits/units, lower-case, collapse whitespace."""

    return " ".join(unicodedata.normalize("NFKC", text).lower().split())


def normalise_family(family: str | None) -> str | None:
    if family is None:
        return None
    if not isinstance(family, str):
        raise ValueError("family 必须是字符串。")
    key = family.strip().lower()
    if key in ("", "auto"):
        return None
    if key not in FAMILIES:
        raise ValueError(
            "未知造型家族："
            + family
            + "（可选 auto / "
            + " / ".join(FAMILY_ORDER)
            + "）"
        )
    return key


def _keywords_found(spec: dict, text: str) -> list[str]:
    return [kw for kw in list(spec["keywords"]) + list(spec["weak_keywords"]) if kw in text]


def detect_family(text: str, seed: int = 0) -> tuple[str, list[str]]:
    """Score keywords (+3 nouns, +1 descriptors); fall back deterministically by seed."""

    scores: list[int] = []
    for spec in FAMILY_SPECS:
        score = 3 * sum(1 for kw in spec["keywords"] if kw in text)
        score += sum(1 for kw in spec["weak_keywords"] if kw in text)
        scores.append(score)
    top = max(scores)
    if top <= 0:
        return FAMILY_ORDER[seed % len(FAMILY_ORDER)], []
    best_index = max(range(len(scores)), key=lambda i: (scores[i], -i))
    chosen = FAMILY_ORDER[best_index]
    return chosen, _keywords_found(FAMILIES[chosen], text)


def _unit_is_cm(unit: str | None) -> bool:
    return bool(unit) and unit in ("cm", "厘米", "公分")


def _to_mm(value: float, unit: str | None) -> float:
    return value * 10.0 if _unit_is_cm(unit) else value


def _extract_explicit(text: str) -> dict[str, Any]:
    """Return validated/clamped values explicitly mentioned in the prompt."""

    found: dict[str, Any] = {}

    # Pull out wall thickness first and blank its span, otherwise the generic
    # "<number> mm" size fallback would mistake "壁厚 2.4 mm" for the size.
    wall_match = _WALL_PATTERN.search(text)
    size_text = text
    if wall_match:
        wall = _to_mm(float(wall_match.group("num")), wall_match.group("unit"))
        found["wall_mm"] = round(clamp_value("wall_mm", wall), 3)
        size_text = (
            text[: wall_match.start()]
            + " " * (wall_match.end() - wall_match.start())
            + text[wall_match.end():]
        )

    for pattern in _SIZE_PATTERNS:
        match = pattern.search(size_text)
        if match:
            size = _to_mm(float(match.group("num")), match.group("unit"))
            found["size_mm"] = round(clamp_value("size_mm", size), 3)
            break

    for pattern in _RIB_PATTERNS:
        match = pattern.search(text)
        if match:
            ribs = int(round(float(match.group("num"))))
            found["ribs"] = int(max(LIMITS["ribs"][0], min(LIMITS["ribs"][1], ribs)))
            break

    if any(phrase in text for phrase in _NEGATIVE_TWIST):
        found["twist"] = 0.0
    else:
        match = _TWIST_PATTERN.search(text)
        if match:
            value = float(match.group("num"))
            unit = match.group("unit")
            if unit in ("%", "％"):
                value /= 100.0
            elif unit is None and value > 1.0:
                # "扭转 45" reads naturally as 45 percent.
                value /= 100.0
            found["twist"] = round(max(0.0, min(1.0, value)), 4)

    match = _DETAIL_PATTERN.search(text)
    if match:
        detail = int(round(float(match.group("num"))))
        found["detail"] = int(max(LIMITS["detail"][0], min(LIMITS["detail"][1], detail)))

    return found


def resolve_text(
    prompt: str,
    seed: int = 0,
    family: str | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> TextPlan:
    """Parse a prompt and merge caller overrides into a complete generation plan."""

    if not isinstance(prompt, str):
        raise ValueError("prompt 必须是字符串。")
    clean_prompt = prompt.strip()
    if not clean_prompt:
        raise ValueError("请先输入提示词，例如「扭转花瓶」。")
    if len(clean_prompt) > MAX_PROMPT_LENGTH:
        raise ValueError(f"提示词过长：最多 {MAX_PROMPT_LENGTH} 个字符。")
    seed = validate_seed(seed)

    text = normalise_text(clean_prompt)
    manual_family = normalise_family(family)
    if manual_family is not None:
        chosen = manual_family
        matched = _keywords_found(FAMILIES[chosen], text)
    else:
        chosen, matched = detect_family(text, seed)

    spec = FAMILIES[chosen]
    base = GenerationParams(**spec["defaults"])
    explicit = _extract_explicit(text)

    # A bare twist adjective asks for visible twist; explicit numbers always win.
    if "twist" not in explicit and base.twist < 0.30 and any(w in text for w in _TWIST_WORDS):
        if not any(phrase in text for phrase in _NEGATIVE_TWIST):
            explicit["twist"] = 0.35

    merged = base.to_dict()
    merged.update(explicit)
    params = GenerationParams(**merged)
    params = apply_overrides(params, overrides)

    variant = _gear_variant_from_text(text) if chosen == "gear_medal" else None
    return TextPlan(
        family=chosen,
        params=params,
        seed=seed,
        prompt=clean_prompt,
        variant=variant,
        matched_keywords=matched,
        manual_family=manual_family is not None,
        normalized=text,
    )


def generate_text(
    prompt: str,
    seed: int = 0,
    family: str | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> tuple[Mesh, dict[str, Any], dict[str, Any]]:
    """Generate a mesh from text. Returns ``(mesh, design, report)``."""

    plan = resolve_text(prompt, seed=seed, family=family, overrides=overrides)
    spec = FAMILIES[plan.family]
    mesh = generate_family_mesh(plan.family, plan.params, plan.seed, plan.variant)
    report = build_report(mesh, thickness_mm=mesh.meta.get("min_thickness_mm"))

    details: dict[str, Any] = {}
    for key, value in mesh.meta.items():
        if key == "hollow":
            continue
        if isinstance(value, float):
            details[key] = round(value, 4)
        elif isinstance(value, (str, int, bool)):
            details[key] = value
    design: dict[str, Any] = {
        "kind": "text",
        "family": plan.family,
        "family_name": spec["name"],
        "family_en": spec["en"],
        "variant": mesh.meta.get("variant"),
        "prompt": plan.prompt,
        "seed": plan.seed,
        "params": plan.params.to_dict(),
        "hollow": bool(spec["hollow"]),
        "matched_keywords": plan.matched_keywords,
        "manual_family": plan.manual_family,
        "details": details,
        "filename_base": f"meshmint-{plan.family}-{plan.seed}",
    }
    return mesh, design, report


__all__ = [
    "MAX_PROMPT_LENGTH",
    "MAX_SEED",
    "TextPlan",
    "validate_seed",
    "normalise_text",
    "normalise_family",
    "detect_family",
    "resolve_text",
    "generate_text",
]
