# 示例模型 / Example outputs

这里的 6 个文件全部由本仓库的代码真实生成，没有手工编辑或外部下载。三个模型都通过了
`build_report` 的几何体检：**水密、0 条边界边、0 条非流形边、0 条绕序不一致边、0 个退化三角面、体积为正**。
单位均为 mm。

| 示例 | 来源 | 三角面 / 顶点 | 包围盒 (mm) | 体积 (cm³) | 文件 |
| --- | --- | ---: | --- | ---: | --- |
| 扭转花瓶 | 文本：`扭转花瓶，螺旋棱线，高约 130 mm` · `twisted_vase` · seed 7 | 10,880 / 5,442 | 78.23 × 78.23 × 130.00 | 59.07 | [twisted-vase.stl](twisted-vase.stl) · [twisted-vase.glb](twisted-vase.glb) |
| 齿轮勋章 | 文本：`齿轮勋章，16 齿，外径约 110 mm` · `gear_medal` (gear) · seed 16 | 6,656 / 3,330 | 109.77 × 109.77 × 12.35 | 78.56 | [gear-medal.stl](gear-medal.stl) · [gear-medal.obj](gear-medal.obj) |
| 像素远山浮雕 | 图片：[demo-relief.png](../meshmint/web/demo-relief.png) · `width_mm=120, depth_mm=8, base_mm=3, max_grid=96, mode=blend` | 14,238 / 7,121 | 120.00 × 86.25 × 11.00 | 54.58 | [pixel-mountains-relief.stl](pixel-mountains-relief.stl) · [pixel-mountains-relief.glb](pixel-mountains-relief.glb) |

三个示例合起来覆盖了 `STL`、`OBJ`、`GLB` 三种导出格式。STL 为二进制格式，可直接拖入常见切片软件；
GLB 可用 Windows「3D 查看器」、Blender 或任意 glTF 2.0 查看器打开；OBJ 含平滑顶点法线。

## 重新生成

在仓库根目录执行（`python` 为 Python 3.10+；图片浮雕需要 Pillow）：

```bash
python -m meshmint generate "扭转花瓶，螺旋棱线，高约 130 mm" --family twisted_vase --seed 7 --out examples/twisted-vase.stl
python -m meshmint generate "扭转花瓶，螺旋棱线，高约 130 mm" --family twisted_vase --seed 7 --out examples/twisted-vase.glb

python -m meshmint generate "齿轮勋章，16 齿，外径约 110 mm" --family gear_medal --seed 16 --out examples/gear-medal.stl
python -m meshmint generate "齿轮勋章，16 齿，外径约 110 mm" --family gear_medal --seed 16 --out examples/gear-medal.obj

python -m meshmint relief meshmint/web/demo-relief.png --width 120 --depth 8 --base 3 --grid 96 --mode blend --out examples/pixel-mountains-relief.stl
python -m meshmint relief meshmint/web/demo-relief.png --width 120 --depth 8 --base 3 --grid 96 --mode blend --out examples/pixel-mountains-relief.glb
```

`--out` 的后缀决定导出格式；也可以显式加 `--format stl|obj|glb`。同样的提示词、种子与参数
会得到相同的网格和字节序列，因此重新运行上面的命令会覆盖为完全相同的文件内容。

> 这些示例只经过 MeshMint 自带的基础几何体检，并未在真实打印机上切片或打印。
