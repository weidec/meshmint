"""Six hand-built parametric families. Every function returns a real closed mesh.

The geometry is deliberately procedural: radial/parametric profiles are sampled
into triangle strips, then caps, lips and interior walls close the surface.
There is no random triangle noise; the seed only shifts proportions and phases
inside these carefully bounded constructions.
"""

from __future__ import annotations

import bisect
import hashlib
import math
import random
from typing import Callable, Sequence

from .mesh import Mesh, make_ring_mesh, orient_outward

TWO_PI = math.tau
Profile = Sequence[tuple[float, float]]


# ---------------------------------------------------------------------------
# Family registry (also the single source for the web catalog and prompt parser)
# ---------------------------------------------------------------------------

FAMILY_SPECS: list[dict] = [
    {
        "id": "twisted_vase",
        "name": "扭转花瓶",
        "en": "Twisted Vase",
        "tagline": "旋转棱线沿着瓶身攀爬",
        "description": "双曲面瓶身、螺旋棱线与真实内壁的空心花瓶；尺寸、棱数、扭转和壁厚都可调。",
        "hollow": True,
        "icon": "vase",
        "ribs_label": "瓶身棱数",
        "twist_label": "螺旋圈数",
        "defaults": {"size_mm": 130.0, "detail": 80, "ribs": 8, "twist": 0.34, "wall_mm": 2.4},
        "keywords": ["花瓶", "花器", "瓶子", "vase", "bottle", "carafe", "amphora"],
        "weak_keywords": ["扭转", "扭曲", "螺旋", "twisted", "spiral", "twist"],
        "example_prompt": "扭转花瓶，螺旋棱线，高约 130 mm",
        "example_seed": 7,
    },
    {
        "id": "pleated_lantern",
        "name": "折纸灯笼",
        "en": "Pleated Lantern",
        "tagline": "深褶像纸，轮廓像灯",
        "description": "手工折纸般锋利的放射深褶，配上收腰、外翻的灯罩轮廓，内部保留空心壁厚。",
        "hollow": True,
        "icon": "lantern",
        "ribs_label": "灯身褶数",
        "twist_label": "旋转圈数",
        "defaults": {"size_mm": 130.0, "detail": 96, "ribs": 14, "twist": 0.10, "wall_mm": 2.2},
        "keywords": ["灯笼", "灯罩", "吊灯", "台灯", "纸灯", "灯", "lantern", "lamp", "lampshade"],
        "weak_keywords": ["折纸", "褶皱", "折褶", "褶裥", "pleated", "pleat", "pumpkin", "南瓜"],
        "example_prompt": "折纸灯笼，14 道褶，高约 130 mm",
        "example_seed": 12,
    },
    {
        "id": "twisted_ring",
        "name": "扭纹环饰",
        "en": "Twisted Ring",
        "tagline": "一圈被拧过的金属光泽",
        "description": "绕大圆旋转的扭纹截面与真实贯穿孔，可当戒指、手环或吊坠主体，实心封闭。",
        "hollow": False,
        "icon": "ring",
        "ribs_label": "截面环纹数",
        "twist_label": "扭绞圈数",
        "defaults": {"size_mm": 105.0, "detail": 96, "ribs": 8, "twist": 0.75, "wall_mm": 2.4},
        "keywords": ["戒指", "指环", "圆环", "吊坠", "手环", "环饰", "ring", "pendant", "torus"],
        "weak_keywords": ["珠宝", "扭结", "knotted", "jewelry", "jewellery"],
        "example_prompt": "扭转圆环吊坠，螺旋环纹，外径约 105 mm",
        "example_seed": 3,
    },
    {
        "id": "fluted_bowl",
        "name": "花瓣碗",
        "en": "Fluted Bowl",
        "tagline": "花瓣从碗沿向下收拢",
        "description": "外壁带放射花瓣起伏，内壁光顺，留出真实碗腔与加厚圈足；适合当果盘、首饰碗。",
        "hollow": True,
        "icon": "bowl",
        "ribs_label": "花瓣数量",
        "twist_label": "花瓣旋转圈数",
        "defaults": {"size_mm": 150.0, "detail": 96, "ribs": 12, "twist": 0.06, "wall_mm": 2.8},
        "keywords": ["碗", "杯", "果盘", "汤碗", "餐碗", "钵", "bowl", "cup", "mug", "dish"],
        "weak_keywords": ["花瓣", "fluted", "flute", "花瓣形"],
        "example_prompt": "花瓣碗，12 瓣外翻碗沿，宽约 150 mm",
        "example_seed": 21,
    },
    {
        "id": "gear_medal",
        "name": "齿轮勋章",
        "en": "Gear / Medal",
        "tagline": "把机械感压进一枚浮雕",
        "description": "同一家族两种表面：外缘带渐开式齿廓的齿轮，或扇贝边纪念章；顶部是真实的凹凸浮雕。",
        "hollow": False,
        "icon": "gear",
        "ribs_label": "齿数 / 花边数",
        "twist_label": "浮雕旋转圈数",
        "defaults": {"size_mm": 110.0, "detail": 80, "ribs": 16, "twist": 0.20, "wall_mm": 2.4},
        "keywords": ["齿轮", "勋章", "奖章", "徽章", "纪念币", "纪念章", "gear", "cog", "medal", "coin", "badge"],
        "weak_keywords": ["太阳", "星芒", "star", "机械", "mechanical", "花纹"],
        "example_prompt": "齿轮勋章，16 齿，外径约 110 mm",
        "example_seed": 16,
    },
    {
        "id": "fluted_column",
        "name": "罗马立柱",
        "en": "Fluted Column",
        "tagline": "柱础、凹槽、柱头一应俱全",
        "description": "方形柱础与柱顶、圆环线脚、带收分的凹槽柱身与卷杀曲线；用参数生成一根完整建筑立柱。",
        "hollow": False,
        "icon": "column",
        "ribs_label": "柱身凹槽数",
        "twist_label": "凹槽螺旋圈数",
        "defaults": {"size_mm": 140.0, "detail": 96, "ribs": 12, "twist": 0.0, "wall_mm": 2.4},
        "keywords": ["立柱", "罗马柱", "柱子", "石柱", "廊柱", "圆柱", "column", "pillar", "pedestal"],
        "weak_keywords": ["罗马", "建筑", "古典", "classical", "architectural", "capital", "fluted"],
        "example_prompt": "罗马立柱，12 道凹槽，高约 140 mm",
        "example_seed": 5,
    },
]

FAMILY_ORDER: list[str] = [spec["id"] for spec in FAMILY_SPECS]
FAMILIES: dict[str, dict] = {spec["id"]: spec for spec in FAMILY_SPECS}


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _round4_up(value: float) -> int:
    return int(4 * math.ceil(value / 4.0))


def _angular_count(detail: int, ribs: int, per_rib: int, cap: int = 256) -> int:
    return min(cap, max(_round4_up(detail), _round4_up(ribs * per_rib)))


def _smoothstep(edge0: float, edge1: float, x: float) -> float:
    if edge0 == edge1:
        return 0.0 if x < edge0 else 1.0
    t = max(0.0, min(1.0, (x - edge0) / (edge1 - edge0)))
    return t * t * (3.0 - 2.0 * t)


def _curve(points: Profile, t: float) -> float:
    """Cubic Hermite interpolation through ordered (t, value) control points."""

    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    if t <= xs[0]:
        return ys[0]
    if t >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, t) - 1
    h = xs[i + 1] - xs[i]
    u = (t - xs[i]) / h

    def slope(k: int) -> float:
        if k == 0:
            return (ys[1] - ys[0]) / (xs[1] - xs[0])
        if k == len(xs) - 1:
            return (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
        return (ys[k + 1] - ys[k - 1]) / (xs[k + 1] - xs[k - 1])

    m0, m1 = slope(i), slope(i + 1)
    u2, u3 = u * u, u * u * u
    h00 = 2 * u3 - 3 * u2 + 1
    h10 = u3 - 2 * u2 + u
    h01 = -2 * u3 + 3 * u2
    h11 = u3 - u2
    return h00 * ys[i] + h10 * h * m0 + h01 * ys[i + 1] + h11 * h * m1


def _seeded_rng(family: str, seed: int) -> random.Random:
    """Stable per-family RNG across Python versions and platforms."""

    digest = hashlib.sha256(f"meshmint:{family}:{seed}".encode("utf-8")).digest()
    return random.Random(int.from_bytes(digest[:8], "big"))


def _angles(n: int) -> list[float]:
    return [TWO_PI * j / n for j in range(n)]


# ---------------------------------------------------------------------------
# 1. Twisted vase — hollow, twisted sinusoidal flutes, smooth hourglass profile
# ---------------------------------------------------------------------------

def gen_twisted_vase(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("twisted_vase", seed)
    height = p.size_mm
    base_radius = height * 0.285 * (1.0 + rng.uniform(-0.025, 0.025))
    bulge = 1.0 + rng.uniform(-0.025, 0.025)
    control: list[tuple[float, float]] = [
        (0.0, 0.57),
        (0.07, 0.73),
        (0.23, 0.985 * bulge),
        (0.38, 0.965 * (1.0 + (bulge - 1.0) * 0.5)),
        (0.54, 0.77),
        (0.67, 0.625),
        (0.80, 0.61),
        (0.91, 0.74),
        (1.0, 0.86),
    ]
    phase = rng.uniform(0.0, TWO_PI)
    n_theta = _angular_count(p.detail, p.ribs, 8)
    n_z = max(24, min(72, int(round(p.detail * 0.55))))
    groove_amp = 0.082 + min(p.ribs, 16) * 0.0008
    angles = _angles(n_theta)

    def outer_radius(t: float, theta: float) -> float:
        base = base_radius * max(0.12, _curve(control, t))
        env = 0.42 + 0.58 * math.sin(math.pi * max(0.0, min(1.0, t))) ** 0.55
        lobe = math.cos(p.ribs * theta + p.twist * TWO_PI * t + phase)
        return base * (1.0 + groove_amp * env * lobe)

    ctrl_min = min(_curve(control, i / 200.0) for i in range(201))
    min_outer = base_radius * ctrl_min * (1.0 - groove_amp)
    wall = min(p.wall_mm, min_outer * 0.55)
    floor_z = max(wall * 1.08, height * 0.032)
    t_floor = min(0.45, floor_z / height)
    n_zi = max(12, n_z // 2)

    rows: list[tuple[float, Sequence[float] | None]] = [(0.0, None)]
    for i in range(n_z + 1):
        t = i / n_z
        rows.append((height * t, [outer_radius(t, a) for a in angles]))
    # The lip is a flat annulus at full height; the cavity then descends as a
    # second, inward-offset surface and closes at the inner floor.
    rows.append((height, [outer_radius(1.0, a) - wall for a in angles]))
    for k in range(1, n_zi + 1):
        t = 1.0 - (1.0 - t_floor) * k / n_zi
        rows.append((height * t, [max(outer_radius(t, a) - wall, base_radius * 0.12) for a in angles]))
    rows.append((floor_z, None))

    mesh = make_ring_mesh(rows, name="twisted_vase")
    mesh.meta.update(
        {
            "hollow": True,
            "min_thickness_mm": wall,
            "requested_wall_mm": p.wall_mm,
            "floor_mm": floor_z,
            "radius_mm": base_radius,
        }
    )
    return mesh


# ---------------------------------------------------------------------------
# 2. Pleated lantern — hollow, sharp folded pleats, cinched waist and flared lip
# ---------------------------------------------------------------------------

def gen_pleated_lantern(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("pleated_lantern", seed)
    height = p.size_mm
    base_radius = height * 0.315 * (1.0 + rng.uniform(-0.02, 0.02))
    control: list[tuple[float, float]] = [
        (0.0, 0.40),
        (0.06, 0.60),
        (0.17, 0.88),
        (0.33, 1.0),
        (0.48, 0.975),
        (0.61, 0.85),
        (0.71, 0.66),
        (0.79, 0.56),
        (0.88, 0.61),
        (0.95, 0.72),
        (1.0, 0.70),
    ]
    phase = rng.uniform(0.0, TWO_PI)
    n_theta = _angular_count(p.detail, p.ribs, 8)
    n_z = max(28, min(76, int(round(p.detail * 0.62))))
    pleat_amp = 0.088 + min(p.ribs, 20) * 0.0006
    angles = _angles(n_theta)

    def outer_radius(t: float, theta: float) -> float:
        base = base_radius * max(0.12, _curve(control, t))
        env = 0.62 + 0.38 * math.sin(math.pi * max(0.0, min(1.0, t))) ** 0.4
        a = p.ribs * theta + p.twist * TWO_PI * t + phase
        c = math.cos(a)
        # exponent < 1 keeps a rounded crest and pulls the fold into a crease
        lobe = math.copysign(abs(c) ** 0.72, c) if c != 0.0 else 0.0
        return base * (1.0 + pleat_amp * env * lobe)

    ctrl_min = min(_curve(control, i / 200.0) for i in range(201))
    min_outer = base_radius * ctrl_min * (1.0 - pleat_amp)
    wall = min(p.wall_mm, min_outer * 0.55)
    floor_z = max(wall * 1.08, height * 0.032)
    t_floor = min(0.45, floor_z / height)
    n_zi = max(14, n_z // 2)

    rows: list[tuple[float, Sequence[float] | None]] = [(0.0, None)]
    for i in range(n_z + 1):
        t = i / n_z
        rows.append((height * t, [outer_radius(t, a) for a in angles]))
    rows.append((height, [outer_radius(1.0, a) - wall for a in angles]))
    for k in range(1, n_zi + 1):
        t = 1.0 - (1.0 - t_floor) * k / n_zi
        rows.append((height * t, [max(outer_radius(t, a) - wall, base_radius * 0.10) for a in angles]))
    rows.append((floor_z, None))

    mesh = make_ring_mesh(rows, name="pleated_lantern")
    mesh.meta.update(
        {
            "hollow": True,
            "min_thickness_mm": wall,
            "requested_wall_mm": p.wall_mm,
            "floor_mm": floor_z,
            "radius_mm": base_radius,
        }
    )
    return mesh


# ---------------------------------------------------------------------------
# 3. Twisted ring — solid genus-1 torus with flutes twisting around the major circle
# ---------------------------------------------------------------------------

def gen_twisted_ring(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("twisted_ring", seed)
    major_radius = p.size_mm * 0.335 * (1.0 + rng.uniform(-0.012, 0.012))
    tube_radius = p.size_mm * 0.106 * (1.0 + rng.uniform(-0.02, 0.02))
    vertical_scale = 1.0 + rng.uniform(-0.05, 0.06)
    phase = rng.uniform(0.0, TWO_PI)
    flute_amp = 0.15 + min(p.ribs, 16) * 0.0015

    n_u = min(224, max(_round4_up(p.detail), _round4_up(min(p.ribs * 6, 192))))
    n_v = min(128, max(16, _round4_up(max(p.detail * 0.38, min(p.ribs * 4, 128)))))

    verts: list[tuple[float, float, float]] = []
    for iu in range(n_u):
        u = TWO_PI * iu / n_u
        cu, su = math.cos(u), math.sin(u)
        twist_angle = p.twist * TWO_PI * iu / n_u + phase
        for iv in range(n_v):
            v = TWO_PI * iv / n_v
            wave = math.cos(p.ribs * v + twist_angle)
            rho = tube_radius * (1.0 + flute_amp * wave)
            radial = major_radius + rho * math.cos(v)
            verts.append((radial * cu, radial * su, rho * math.sin(v) * vertical_scale))

    faces: list[tuple[int, int, int]] = []
    for iu in range(n_u):
        u1 = (iu + 1) % n_u
        for iv in range(n_v):
            v1 = (iv + 1) % n_v
            a = iu * n_v + iv
            b = u1 * n_v + iv
            c = u1 * n_v + v1
            d = iu * n_v + v1
            faces.append((a, b, c))
            faces.append((a, c, d))

    mesh = Mesh(verts, faces, name="twisted_ring")
    mesh.meta.update(
        {
            "hollow": False,
            "major_radius_mm": major_radius,
            "tube_radius_mm": tube_radius,
            "flute_amplitude": flute_amp,
        }
    )
    # The parametric orientation is already outward; keep the generic guard.
    return orient_outward(mesh)


# ---------------------------------------------------------------------------
# 4. Fluted bowl — hollow wide bowl with lobed outer petals and smooth interior
# ---------------------------------------------------------------------------

def gen_fluted_bowl(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("fluted_bowl", seed)
    diameter = p.size_mm
    radius = diameter / 2.0
    height = diameter * (0.47 + rng.uniform(-0.018, 0.018))
    control: list[tuple[float, float]] = [
        (0.0, 0.30),
        (0.022, 0.30),
        (0.045, 0.385),
        (0.11, 0.59),
        (0.27, 0.82),
        (0.48, 0.95),
        (0.72, 0.988),
        (0.92, 0.995),
        (1.0, 0.978),
    ]
    phase = rng.uniform(0.0, TWO_PI)
    n_theta = _angular_count(p.detail, p.ribs, 8)
    n_z = max(30, min(80, int(round(p.detail * 0.62))))
    flute_amp = 0.052
    angles = _angles(n_theta)

    def outer_radius(t: float, theta: float) -> float:
        base = radius * max(0.12, _curve(control, t))
        env = _smoothstep(0.045, 0.34, t)
        lobe = math.cos(p.ribs * theta + p.twist * TWO_PI * t + phase)
        return base * (1.0 + flute_amp * env * lobe)

    ctrl_min = min(_curve(control, i / 200.0) for i in range(201))
    min_outer = radius * ctrl_min * (1.0 - flute_amp)
    wall = min(p.wall_mm, min_outer * 0.55)
    floor_z = max(wall * 1.12, height * 0.065)
    t_floor = min(0.45, floor_z / height)
    n_zi = max(14, n_z // 2)

    rows: list[tuple[float, Sequence[float] | None]] = [(0.0, None)]
    for i in range(n_z + 1):
        t = i / n_z
        rows.append((height * t, [outer_radius(t, a) for a in angles]))
    rows.append((height, [outer_radius(1.0, a) - wall for a in angles]))
    for k in range(1, n_zi + 1):
        t = 1.0 - (1.0 - t_floor) * k / n_zi
        rows.append((height * t, [max(outer_radius(t, a) - wall, radius * 0.08) for a in angles]))
    rows.append((floor_z, None))

    mesh = make_ring_mesh(rows, name="fluted_bowl")
    mesh.meta.update(
        {
            "hollow": True,
            "min_thickness_mm": wall,
            "requested_wall_mm": p.wall_mm,
            "floor_mm": floor_z,
            "radius_mm": radius,
        }
    )
    return mesh


# ---------------------------------------------------------------------------
# 5. Gear / medal — solid puck, toothed/scalloped rim and raised top relief
# ---------------------------------------------------------------------------

def _gear_variant_from_text(text: str) -> str:
    """Choose gear vs medal from already-normalised prompt text."""

    gear_words = ("齿轮", "gear", "cog")
    medal_words = ("勋章", "奖章", "徽章", "纪念币", "纪念章", "medal", "coin", "badge")
    if any(w in text for w in gear_words):
        return "gear"
    if any(w in text for w in medal_words):
        return "medal"
    if any(w in text for w in ("机械", "mechanical", "machine")):
        return "gear"
    return "medal"


def gen_gear_medal(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("gear_medal", seed)
    mode = variant if variant in ("gear", "medal") else "gear"
    radius = p.size_mm / 2.0
    base_thickness = p.size_mm * (0.074 if mode == "gear" else 0.060) * (1.0 + rng.uniform(-0.03, 0.03))
    relief = p.size_mm * (0.038 if mode == "gear" else 0.032) * (1.0 + rng.uniform(-0.03, 0.03))
    phase = rng.uniform(0.0, TWO_PI)
    teeth = p.ribs
    n_theta = min(256, max(_round4_up(p.detail), _round4_up(teeth * 8)))
    n_r = max(8, min(22, int(round(p.detail / 6.0))))
    angles = _angles(n_theta)

    def edge_radius(theta: float) -> float:
        if mode == "gear":
            wave = 0.5 + 0.5 * math.tanh(3.4 * math.cos(teeth * theta))
            return radius * (0.93 + 0.068 * wave)
        return radius * (0.976 + 0.024 * math.cos(teeth * theta))

    edge = [edge_radius(a) for a in angles]

    def raw_height(rho: float, theta: float) -> float:
        envelope = math.sin(math.pi * rho) ** 0.42
        if mode == "gear":
            hub = 0.80 * math.exp(-((rho / 0.24) ** 2))
            rim = 0.36 * math.exp(-(((rho - 0.73) / 0.070) ** 2))
            pin = 0.5 + 0.5 * math.cos(teeth * theta - p.twist * TWO_PI * rho + phase)
            spokes = 0.28 * pin ** 3 * (math.sin(math.pi * rho) ** 0.7)
            return (hub + rim + spokes) * envelope
        boss = 0.58 * math.exp(-((rho / 0.27) ** 2))
        rays_wave = 0.5 + 0.5 * math.cos(teeth * theta - p.twist * TWO_PI * rho + phase)
        rays = 0.42 * rays_wave ** 3 * (math.sin(math.pi * rho) ** 0.8)
        outer_ring = 0.26 * math.exp(-(((rho - 0.78) / 0.055) ** 2))
        return (boss + rays + outer_ring) * envelope

    top_raw: dict[int, list[float]] = {}
    peak = 0.80 if mode == "gear" else 0.58
    for k in range(1, n_r):
        rho = k / n_r
        values = [raw_height(rho, a) for a in angles]
        top_raw[k] = values
        peak = max(peak, max(values))
    center_raw = 0.80 if mode == "gear" else 0.58

    # Dedicated per-vertex-height ring construction for the embossed face.
    # (The shared lathe helper assumes a constant z per ring; relief rings are
    # deliberately not flat, so the same winding rules are applied inline.)
    verts: list[tuple[float, float, float]] = [(0.0, 0.0, 0.0)]
    indexed: list[tuple[int, ...] | int] = [0]
    for k in range(1, n_r):
        start = len(verts)
        for j, a in enumerate(angles):
            r = edge[j] * k / n_r
            verts.append((r * math.cos(a), r * math.sin(a), 0.0))
        indexed.append(tuple(range(start, start + n_theta)))
    bottom_edge_start = len(verts)
    for j, a in enumerate(angles):
        verts.append((edge[j] * math.cos(a), edge[j] * math.sin(a), 0.0))
    indexed.append(tuple(range(bottom_edge_start, bottom_edge_start + n_theta)))
    top_edge_start = len(verts)
    for j, a in enumerate(angles):
        verts.append((edge[j] * math.cos(a), edge[j] * math.sin(a), base_thickness))
    indexed.append(tuple(range(top_edge_start, top_edge_start + n_theta)))
    for k in range(n_r - 1, 0, -1):
        start = len(verts)
        values = top_raw[k]
        for j, a in enumerate(angles):
            r = edge[j] * k / n_r
            z = base_thickness + relief * values[j] / peak
            verts.append((r * math.cos(a), r * math.sin(a), z))
        indexed.append(tuple(range(start, start + n_theta)))
    top_center = len(verts)
    verts.append((0.0, 0.0, base_thickness + relief * center_raw / peak))
    indexed.append(top_center)

    faces: list[tuple[int, int, int]] = []
    for prev, cur in zip(indexed, indexed[1:]):
        prev_axis = isinstance(prev, int)
        cur_axis = isinstance(cur, int)
        if prev_axis:
            c = int(prev)
            ring = cur  # type: ignore[assignment]
            for j in range(n_theta):
                faces.append((c, ring[(j + 1) % n_theta], ring[j]))  # type: ignore[index]
        elif cur_axis:
            c = int(cur)
            ring = prev  # type: ignore[assignment]
            for j in range(n_theta):
                faces.append((ring[j], ring[(j + 1) % n_theta], c))  # type: ignore[index]
        else:
            a_ring = prev  # type: ignore[assignment]
            b_ring = cur  # type: ignore[assignment]
            for j in range(n_theta):
                j1 = (j + 1) % n_theta
                faces.append((a_ring[j], a_ring[j1], b_ring[j1]))  # type: ignore[index]
                faces.append((a_ring[j], b_ring[j1], b_ring[j]))  # type: ignore[index]

    mesh = orient_outward(Mesh(verts, faces, name="gear_medal"))
    mesh.meta.update(
        {
            "hollow": False,
            "variant": mode,
            "base_thickness_mm": base_thickness,
            "relief_mm": relief,
            "relief_peak": peak,
        }
    )
    return mesh


# ---------------------------------------------------------------------------
# 6. Fluted column — plinth, torus mouldings, entasis shaft, echinus, abacus
# ---------------------------------------------------------------------------

def gen_fluted_column(params, seed: int, variant: str | None = None) -> Mesh:
    p = params
    rng = _seeded_rng("fluted_column", seed)
    height = p.size_mm
    phase = rng.uniform(0.0, TWO_PI)
    entasis = 0.008 + rng.uniform(0.0, 0.004)
    plinth = 0.29 * height * (1.0 + rng.uniform(-0.01, 0.01))
    abacus = 0.283 * height * (1.0 + rng.uniform(-0.01, 0.01))
    flute_depth = 0.115 + rng.uniform(-0.008, 0.008)

    n_theta = min(256, _round4_up(max(p.detail, min(p.ribs * 6, 256))))
    n_theta = max(24, n_theta - (n_theta % 4))
    angles = _angles(n_theta)

    def circle(r: float) -> list[float]:
        return [r] * n_theta

    def square(half: float) -> list[float]:
        return [half / max(abs(math.cos(a)), abs(math.sin(a))) for a in angles]

    rows: list[tuple[float, Sequence[float] | None]] = [
        (0.0, None),
        (0.0, square(plinth)),
        (0.050 * height, square(plinth)),
        (0.058 * height, circle(0.242 * height)),
        (0.070 * height, circle(0.268 * height)),
        (0.084 * height, circle(0.250 * height)),
        (0.092 * height, circle(0.214 * height)),
        (0.105 * height, circle(0.203 * height)),
        (0.125 * height, circle(0.198 * height)),
    ]

    n_shaft = max(16, min(40, int(round(p.detail / 3.6))))
    for j in range(n_shaft + 1):
        t = j / n_shaft
        z = height * (0.135 + (0.795 - 0.135) * t)
        base_r = height * (0.195 + (0.162 - 0.195) * t + entasis * math.sin(math.pi * t))
        env = max(0.0, math.sin(math.pi * t)) ** 0.38
        radii: list[float] = []
        for a in angles:
            groove = (0.5 + 0.5 * math.cos(p.ribs * a + p.twist * TWO_PI * t + phase)) ** 2
            radii.append(base_r * (1.0 - flute_depth * groove * env))
        rows.append((z, radii))

    rows.extend(
        [
            (0.805 * height, circle(0.166 * height)),
            (0.815 * height, circle(0.179 * height)),
            (0.825 * height, circle(0.173 * height)),
            (0.838 * height, circle(0.156 * height)),
            (0.855 * height, circle(0.164 * height)),
            (0.875 * height, circle(0.192 * height)),
            (0.892 * height, circle(0.222 * height)),
            (0.906 * height, circle(0.250 * height)),
            (0.914 * height, square(abacus)),
            (1.000 * height, square(abacus)),
            (1.000 * height, None),
        ]
    )

    mesh = make_ring_mesh(rows, name="fluted_column")
    mesh.meta.update(
        {
            "hollow": False,
            "plinth_half_mm": plinth,
            "abacus_half_mm": abacus,
            "shaft_bottom_radius_mm": 0.195 * height,
            "shaft_top_radius_mm": 0.162 * height,
        }
    )
    return mesh


GENERATORS: dict[str, Callable] = {
    "twisted_vase": gen_twisted_vase,
    "pleated_lantern": gen_pleated_lantern,
    "twisted_ring": gen_twisted_ring,
    "fluted_bowl": gen_fluted_bowl,
    "gear_medal": gen_gear_medal,
    "fluted_column": gen_fluted_column,
}


def generate_family_mesh(family: str, params, seed: int, variant: str | None = None) -> Mesh:
    """Dispatch to one family generator."""

    if family not in GENERATORS:
        raise ValueError(f"未知造型家族：{family}")
    return GENERATORS[family](params, seed, variant)
