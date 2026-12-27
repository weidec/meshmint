"""Command line interface: generate, relief, families, serve."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .families import FAMILIES, FAMILY_ORDER, FAMILY_SPECS
from .formats import SUPPORTED_FORMATS, file_size_label, normalize_format, write_mesh
from .imaging import HAS_PILLOW, RELIEF_MODES, ImagingUnavailableError
from .mesh import build_report
from .params import apply_overrides
from .prompt import generate_text
from .relief import ReliefParams, generate_relief

_MAX_IMAGE_BYTES = 12 * 1024 * 1024


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m meshmint",
        description="MeshMint - 本地 3D 模型生成器：文本 / 图片 -> 真实 STL、OBJ、GLB 网格。",
    )
    parser.add_argument("--version", action="version", version=f"MeshMint {__version__}")
    sub = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    gen = sub.add_parser(
        "generate",
        help="文本 -> 参数化真实网格（STL / OBJ / GLB）",
        description="按提示词或手动家族生成真实三角网格。滑块参数优先级：CLI 参数 > 提示词数值 > 家族默认值。",
    )
    gen.add_argument("prompt", help="中文或英文提示词，例如 \"扭转花瓶，高约 130mm\"")
    gen.add_argument("-o", "--out", default=None, help="输出文件路径；省略时为 meshmint-<family>-<seed>.<format>")
    gen.add_argument("-f", "--format", choices=SUPPORTED_FORMATS, default=None, help="导出格式；省略时看 --out 后缀，否则 stl")
    gen.add_argument("--family", choices=["auto", *FAMILY_ORDER], default="auto", help="auto 按关键词判断，或强制指定家族")
    gen.add_argument("--seed", type=int, default=0, help="随机种子（非负整数）；同输入同输出")
    gen.add_argument("--size", type=float, default=None, metavar="MM", help="主尺寸（mm）：直立物为高度，环/碗/章为外径")
    gen.add_argument("--detail", type=int, default=None, help="网格细节 24-192")
    gen.add_argument("--ribs", type=int, default=None, help="棱 / 瓣 / 褶 / 齿 / 凹槽数量 4-32")
    gen.add_argument("--twist", type=float, default=None, help="扭转 / 螺旋圈数 0-1")
    gen.add_argument("--wall", type=float, default=None, metavar="MM", help="空心壳壁厚（mm），仅花瓶/灯笼/碗有效")

    relief = sub.add_parser(
        "relief",
        help="图片 -> 封闭浮雕底板（需要 Pillow）",
        description="读取 PNG / JPG / WebP / BMP，将亮度或 Sobel 边缘映射成高度，输出封闭的浮雕底板。",
    )
    relief.add_argument("image", help="输入图片路径")
    relief.add_argument("-o", "--out", default=None, help="输出文件路径；省略时为 meshmint-relief-<grid>-<mode>.<format>")
    relief.add_argument("-f", "--format", choices=SUPPORTED_FORMATS, default=None, help="导出格式；省略时看 --out 后缀，否则 stl")
    relief.add_argument("--width", type=float, default=120.0, metavar="MM", help="浮雕底板宽度（mm），默认 120")
    relief.add_argument("--depth", type=float, default=8.0, metavar="MM", help="最大浮雕深度（mm），默认 8")
    relief.add_argument("--base", type=float, default=3.0, metavar="MM", help="底板厚度（mm），默认 3")
    relief.add_argument("--grid", type=int, default=96, help="最长边采样格数 8-192，默认 96")
    relief.add_argument("--mode", choices=RELIEF_MODES, default="blend", help="高度场模式：blend / luminance / edges")

    sub.add_parser("families", help="列出 6 个参数化家族与示例")
    sub.add_parser("serve", help="启动本地中文工作台（默认 http://127.0.0.1:8765/）")
    # ``serve`` is configured separately so the main help stays compact and the
    # serve flags are discoverable through ``serve --help``.
    serve_parser = sub.choices["serve"]  # type: ignore[index]
    serve_parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认 127.0.0.1（仅本机）")
    serve_parser.add_argument("--port", type=int, default=8765, help="端口，默认 8765；默认端口被占用时自动尝试后 10 个")
    serve_parser.add_argument("--no-browser", action="store_true", help="启动后不自动打开浏览器")
    return parser


def _pick_format(fmt: str | None, out: str | None, default: str = "stl") -> str:
    if fmt:
        return normalize_format(fmt)
    if out:
        suffix = Path(out).suffix.lower().lstrip(".")
        if suffix in SUPPORTED_FORMATS:
            return suffix
    return default


def _overrides_from_args(args: argparse.Namespace) -> dict[str, Any] | None:
    pairs = {
        "size_mm": args.size,
        "detail": args.detail,
        "ribs": args.ribs,
        "twist": args.twist,
        "wall_mm": args.wall,
    }
    overrides = {key: value for key, value in pairs.items() if value is not None}
    return overrides or None


def _print_summary(design: dict[str, Any], report: dict[str, Any], path: Path, fmt: str) -> None:
    stats = report["stats"]
    size = stats["bbox_mm"]["size"]
    verdict = "通过" if report["print_ready"] else "需留意"
    water = "水密封闭" if stats["watertight"] else "不水密"
    print()
    print("  MeshMint 已生成真实网格")
    if design["kind"] == "relief":
        # Image relief designs have no family fields; only print what exists.
        print("  家族: 图片浮雕 / Bas-relief")
        print(
            f"  输入: {design['source']['width']}x{design['source']['height']} {design['source']['format']}"
            f" -> {design['cols']}x{design['rows']} 高度场 ({design['mode']})"
        )
    else:
        print(f"  家族: {design['family']} / {design['family_name']} ({design['family_en']})")
        if design.get("variant"):
            print(f"  款式: {design['variant']}")
    print(f"  网格: {stats['vertices']:,} 顶点 / {stats['triangles']:,} 三角面")
    print(f"  尺寸: {size[0]:.1f} x {size[1]:.1f} x {size[2]:.1f} mm")
    print(f"  体积: 约 {stats['volume_cm3']:.2f} cm3    表面积: {stats['surface_area_cm2']:.1f} cm2")
    print(f"  打印体检: {verdict}（{water}，非流形边 {stats['nonmanifold_edges']}，边界边 {stats['boundary_edges']}）")
    for warning in report["warnings"]:
        print(f"    ! {warning}")
    try:
        size_label = file_size_label(path.stat().st_size)
    except OSError:
        size_label = "?"
    print(f"  文件: {path}  [{fmt.upper()}, {size_label}]")
    print()


def _cmd_generate(args: argparse.Namespace) -> int:
    overrides = _overrides_from_args(args)
    mesh, design, report = generate_text(
        args.prompt, seed=args.seed, family=args.family, overrides=overrides
    )
    fmt = _pick_format(args.format, args.out)
    out_arg = args.out or f"{design['filename_base']}.{fmt}"
    path = write_mesh(mesh, out_arg, fmt)
    _print_summary(design, report, path, fmt)
    return 0


def _cmd_relief(args: argparse.Namespace) -> int:
    image_path = Path(args.image)
    if not image_path.is_file():
        raise ValueError(f"找不到图片文件：{args.image}")
    raw = image_path.read_bytes()
    if len(raw) > _MAX_IMAGE_BYTES:
        raise ValueError("图片过大：最大 12 MB。")
    params = ReliefParams(
        width_mm=args.width,
        depth_mm=args.depth,
        base_mm=args.base,
        max_grid=args.grid,
        mode=args.mode,
    )
    mesh, design = generate_relief(raw, params)
    report = build_report(mesh, thickness_mm=mesh.meta.get("min_thickness_mm"))
    design["filename_base"] = f"meshmint-relief-{params.max_grid}-{params.mode}"
    fmt = _pick_format(args.format, args.out)
    out_arg = args.out or f"{design['filename_base']}.{fmt}"
    path = write_mesh(mesh, out_arg, fmt)
    _print_summary(design, report, path, fmt)
    return 0


def _cmd_families() -> int:
    print()
    print("  MeshMint 造型家族 / parametric families")
    print()
    for spec in FAMILY_SPECS:
        kind = "空心壳" if spec["hollow"] else "实心"
        print(f"  {spec['id']:<16} {spec['name']} / {spec['en']}  [{kind}]")
        print(f"                   {spec['tagline']}")
        print(f"                   示例: {spec['example_prompt']}  --seed {spec['example_seed']}")
    print()
    print("  + 图片浮雕: python -m meshmint relief meshmint/web/demo-relief.png --out relief.stl")
    print("  提示: 提示词可选中文/英文；同提示词 + 同种子 + 同参数 = 同字节输出。")
    print()
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve

    serve(host=args.host, port=args.port, open_browser=not args.no_browser)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "generate":
            return _cmd_generate(args)
        if args.command == "relief":
            return _cmd_relief(args)
        if args.command == "families":
            return _cmd_families()
        if args.command == "serve":
            return _cmd_serve(args)
        parser.print_help()
        return 2
    except ImagingUnavailableError as exc:
        print(f"MeshMint 错误: {exc}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(f"MeshMint 错误: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\n已取消。", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
