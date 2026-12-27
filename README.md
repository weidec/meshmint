# MeshMint · 本地 3D 模型生成器

**把一句话或一张图片，变成真正能下载、能导入切片软件的 STL / OBJ / GLB 三角网格。**

MeshMint 是一个完全在本机运行的 3D 模型生成工作台：六种参数化造型家族，加上一条
「图片 → 浮雕」流水线；每个结果都在浏览器里用 WebGL 实时渲染，并附带真实的三角面、
顶点、包围盒、体积、边界边、非流形边与绕序检查。不调用任何在线模型，不上传，不需要账号，
页面没有 CDN、外链字体或 npm 构建步骤。

> **它是什么：** 参数化程序几何（parametric / procedural geometry）+ 图像高度场浮雕。
> **它不是什么：** 不是神经网络扩散模型，不是「随便写一句话就能生成任意物体」的 AI 生成器。
> 详见文末[局限](#局限坦白说)。

`Python 3.10+` · `标准库优先` · `纯原生 JS / WebGL` · `MIT`

---

## 目录

- [亮点](#亮点)
- [快速开始](#快速开始)
- [使用工作台](#使用工作台)
- [六个造型家族](#六个造型家族)
- [图片 → 浮雕](#图片--浮雕)
- [导出格式](#导出格式)
- [命令行 CLI](#命令行-cli)
- [HTTP API](#http-api)
- [示例模型](#示例模型)
- [架构](#架构)
- [测试](#测试)
- [局限（坦白说）](#局限坦白说)
- [许可](#许可)

## 亮点

- **真实网格，不是贴图预览**：所有导出都是可读回的三角网格；文本家族为闭合流形实体/空心壳，
  浮雕为封底、带侧壁的实心底板。
- **三种行业格式**：二进制 STL、带平滑顶点法线的 Wavefront OBJ、自包含单文件 glTF 2.0 二进制（GLB）。
  不需要任何第三方导出库。
- **可复现**：同一提示词 + 种子 + 参数 → 同一顶点/面列表 → 同一字节输出。
- **透明解析**：提示词用关键词 + 正则解析为家族与数值（支持 `mm`/`cm`、`%`、`圈`、`道 / 瓣 / 齿 / 槽`），
  不是黑盒语言模型。可随时手动指定家族或拖动参数覆盖。
- **几何体检**：三角形/顶点数、包围盒、有向体积、表面积、边界边、非流形边、绕序不一致边、
  退化面、连通分量、空心壁厚最小值的启发式检查，给出「通过 / 需留意」判定。
- **可交互 WebGL 预览**：轨道旋转、缩放、平移、自动旋转、线框叠加、视角复位、轴测方向标；
  触屏单指旋转、双指缩放。
- **中文、响应式、零构建**：桌面三栏、平板/手机单栏；HTML + CSS + 一个 `app.js` 即可运行。
- **本地优先**：HTTP 服务默认只监听 `127.0.0.1`；无遥测、无外链请求、无上传。
- **可脚本化**：同一个包同时提供 CLI、HTTP API 和导入用的 Python 函数。

## 快速开始

环境要求：**Python 3.10 或更新版本**，以及支持 WebGL 的现代浏览器。
文本生成、全部导出、CLI 与服务器只用标准库；**只有图片浮雕需要 Pillow**。

```bash
# Windows（在仓库根目录）
start.cmd

# macOS / Linux
./start.sh

# 或者直接
python -m meshmint serve
```

启动后终端会打印实际地址（默认 <http://127.0.0.1:8765/>，若端口被占用会自动尝试后续端口），
并尝试自动打开默认浏览器；加 `--no-browser` 可关闭自动打开：

```bash
python -m meshmint serve --port 8765 --no-browser
```

`start.cmd` 会依次寻找 `py -3` 与 `python`；系统里没有把 Python 加进 PATH 时，
可设置环境变量 `MESHMINT_PYTHON` 为其可执行文件的完整路径。`start.sh` 会依次寻找 `python3`、`python`，
也读取同一个 `MESHMINT_PYTHON`。

### 可选：启用图片浮雕

```bash
python -m pip install -r requirements.txt     # 只安装 Pillow
```

不安装 Pillow 时文本生成、预览、体检、导出和 API 全部照常；图片浮雕会返回带安装提示的错误
（HTTP 503，`dependency_missing`；CLI 退出码 2），不会让服务崩溃。无需 Node、npm、打包或编译步骤。

## 使用工作台

1. **文本 → 3D**：输入中文或英文提示词，或点一个「一键示例」。
   - **自动识别**家族按关键词匹配；点具体家族卡片则锁定该家族并载入它的默认参数。
   - 提示词里的显式数值（如「高约 130 mm」「14 道褶」「扭转 50%」）会覆盖家族默认值。
   - **优先级：本次改动过的滑块 > 提示词数值 > 家族默认值**。滑块只有在本次改动后才算覆盖，
     「重置」会恢复当前家族的默认值并释放覆盖。提示词超过滑块范围时会自动放宽滑块上限以如实显示。
   - 「随机种子」决定受控的家族内变化（瓶身胖瘦、棱线相位等），不改变拓扑；同种子同结果。
2. **三维预览**：左键拖动旋转，滚轮缩放，右键拖动（或 Shift + 左键）平移；工具条可切换自动旋转、
   线框与复位。聚焦画布后也可用方向键旋转、`+` / `-` 缩放、`R` 复位。
3. **网格体检**：显示可打印性判定、提示列表、拓扑/几何数值与设计信息。
4. **导出**：点击 `STL`、`OBJ` 或 `GLB` 下载当前模型；文件名字形如 `meshmint-twisted_vase-7.stl`。
5. **图片 → 浮雕**：切到「图片 → 浮雕」，点击/拖入 PNG、JPG、WebP 或 BMP（≤ 12 MB），
   或点「载入示例图 · 像素远山」。选择高度场模式后生成。

## 六个造型家族

| 家族 id | 名称 | 形态 | `size_mm` 的含义 | 空心 |
| --- | --- | --- | --- | --- |
| `twisted_vase` | 扭转花瓶 | 双曲面瓶身、螺旋棱线，带真实内壁与平面口沿 | 高度 | 是 |
| `pleated_lantern` | 折纸灯笼 | 深褶棱线、收腰轮廓、外翻口沿，带内壁 | 高度 | 是 |
| `twisted_ring` | 扭纹环饰 | 绕大圆扭转的截面与贯穿孔，实心闭合 | 外径 | 否 |
| `fluted_bowl` | 花瓣碗 | 花瓣外壁、光顺内腔与加厚圈足 | 外径 | 是 |
| `gear_medal` | 齿轮勋章 | 齿形（或扇贝形）圆盘加顶部真实凹凸浮雕；`gear` / `medal` 两个款式 | 外径 | 否 |
| `fluted_column` | 罗马立柱 | 方形柱础与顶板、圆线脚、收分凹槽柱身与柱头 | 高度 | 否 |

所有家族共享同一组参数（后端取值范围）：

| 参数 | 后端范围 | 说明 |
| --- | --- | --- |
| `size_mm` | 20–400 | 主尺寸（见上表），单位 mm |
| `detail` | 24–192（整数） | 细节密度，决定角向/纵向采样量 |
| `ribs` | 4–32（整数） | 棱 / 瓣 / 褶 / 齿 / 凹槽 / 环纹数量，按家族解释 |
| `twist` | 0–1 | 沿主轴扭转的圈数（浮雕家族里控制浮雕纹样旋转） |
| `wall_mm` | 0.8–20 | 空心家族的请求壁厚；生成器会为几何可行性再收窄，实际最小值写入体检信息 |

网页滑块使用更温和的 UI 范围；提示词/CLI/API 可触及上表的完整范围。`wall_mm` 只对三个空心家族
（花瓶、灯笼、碗）有几何效果。`gear_medal` 的款式由提示词决定：「齿轮 / gear / cog」→ `gear`，
「勋章 / 奖章 / 纪念币 / medal / coin / badge」→ `medal`。

输入的数值例子：`高约 200 mm`、`宽 15 cm`、`壁厚 2.4 mm`、`14 道褶`、`16 齿`、`12 瓣`、
`扭转 0.5 圈`、`扭转 50%`、`不要扭转`、`细节 120`、`resolution 96`。全角数字和单位会先做
NFKC 归一化。显式 `wall` 数值不会被误当成主尺寸。

## 图片 → 浮雕

- 输入：内存中的 PNG / JPG / WebP / BMP（Pillow 解码，最多 12 MB）；不支持 SVG、GIF、PDF。
- 灰度化并按 EXIF 方向摆正，`max_grid` 控制**最长边**的采样格数（8–192）；
  短边按原始宽高比取整并至少保留 3 格。
- 三种高度场：`luminance`（亮度越高越高）、`edges`（Sobel 梯度，线稿成峰）、
  `blend`（65% 亮度 + 35% 归一化边缘，网页默认）。
- 几何：顶部 `cols × rows` 高度场网格，外圈是一圈高度为零（即底板顶面）的平边，
  下面接侧壁，底部用扇形封底，得到**封闭的浮雕底板**。浮雕深度和底板厚度可调，
  `width_mm` 是底板宽度，高度随图片宽高比缩放。
- 浮雕是 2.5D 的：适合把徽标、线稿、明暗图压成一块有起伏的板，不是对图片内容的完整三维重建。

## 导出格式

| 格式 | 写入内容 | 单位与备注 |
| --- | --- | --- |
| `STL`（二进制） | 80 字节头（不以 `solid` 开头）、`uint32` 三角面数、每面 50 字节：法线 + 三个顶点 + 2 字节属性 | mm；三角面已带外法线 |
| `OBJ` | `v` 顶点、`vn` 面积加权平滑顶点法线、`f a//a b//b c//c` 三角面（1 起始） | mm；顶点/法线一一对应 |
| `GLB`（glTF 2.0） | `JSON` + `BIN` 两个 chunk；`POSITION` / `NORMAL` / `uint32` 索引、一个 PBR 材质、嵌入式单 buffer | 单位约定 mm 写在 `asset.extras`；无外部 URI |

GLB 的 `POSITION` accessor 含按 float32 实际存储值计算的 `min` / `max`，chunk 均按 4 字节对齐。
导出是确定性的：相同输入生成相同字节。STL / OBJ 没有标准单位字段，导入其他软件时以毫米为准；
glTF 规范默认按米理解长度，个别查看器可能需要自行把单位缩放为 mm。

## 命令行 CLI

```bash
# 文本 → 3D：默认 auto 识别家族；--out 后缀决定格式（也可显式 --format）
python -m meshmint generate "扭转花瓶，螺旋棱线，高约 130 mm" --seed 7 --family twisted_vase -o vase.stl
python -m meshmint generate "齿轮勋章，16 齿，外径约 110 mm" --seed 16 --format glb -o medal.glb
python -m meshmint generate "花瓣碗，宽约 150 mm" --size 160 --ribs 14 --twist 0.1 -o bowl.obj

# 图片 → 浮雕（需要 Pillow）
python -m meshmint relief meshmint/web/demo-relief.png --width 120 --depth 8 --base 3 --grid 96 --mode blend -o relief.stl

# 其他
python -m meshmint families
python -m meshmint serve --host 127.0.0.1 --port 8765 --no-browser
python -m meshmint --version
```

`generate` 的覆盖参数：`--size MM`、`--detail N`、`--ribs N`、`--twist T`、`--wall MM`，优先级为
**CLI 参数 > 提示词数值 > 家族默认值**。`relief` 参数：`--width`、`--depth`、`--base`、`--grid`、`--mode`。
参数越界、未知家族、找不到/读不了的图片等会打印 `MeshMint 错误: …` 并以退出码 2 结束。

## HTTP API

服务由标准库 `ThreadingHTTPServer` 实现，默认仅监听回环地址。响应为 UTF-8 JSON（导出除外）。

| 方法与路径 | 作用 |
| --- | --- |
| `GET /api/health` | 版本、Pillow 是否可用、格式列表、上传/提示词上限 |
| `GET /api/catalog` | 六个家族及默认参数、示例提示词、滑块范围、浮雕模式与默认值 |
| `POST /api/generate` | 文本 → 网格预览 JSON |
| `POST /api/relief` | 图片（Base64 / data URL）+ 浮雕参数 → 网格预览 JSON |
| `POST /api/export` | 用与生成相同的载荷导出 `stl` / `obj` / `glb` 二进制 |

```jsonc
// POST /api/generate
{
  "prompt": "扭转花瓶，高约 130 mm",
  "seed": 7,
  "family": "auto",                       // 或 twisted_vase / pleated_lantern / twisted_ring / fluted_bowl / gear_medal / fluted_column
  "params": { "size_mm": 120, "ribs": 10 } // 可选：仅覆盖列出的键
}
// → 200
{
  "ok": true,
  "design": { "kind": "text", "family": "twisted_vase", "params": {…}, "seed": 7, "filename_base": "meshmint-twisted_vase-7", … },
  "report": { "stats": { "triangles": 10880, "vertices": 5442, "bbox_mm": {…}, "volume_mm3": …, "watertight": true, … },
              "warnings": [], "print_ready": true },
  "mesh": { "vertices": [[x, y, z], …], "normals": [[x, y, z], …], "triangles": [[a, b, c], …],
            "vertex_count": 5442, "triangle_count": 10880 }
}
```

```jsonc
// POST /api/relief
{
  "image_base64": "data:image/png;base64,…",   // 也接受不带 data: 前缀的纯 Base64
  "params": { "width_mm": 120, "depth_mm": 8, "base_mm": 3, "max_grid": 96, "mode": "blend" }
}
// → 与 /api/generate 相同的 ok / design / report / mesh 结构，design.kind == "relief"

// POST /api/export
{ "kind": "text", "format": "glb", "prompt": "…", "seed": 7, "family": "auto" }
// 或 { "kind": "relief", "format": "stl", "image_base64": "…", "params": {…} }
// → 200 二进制；Content-Type 为 model/stl | text/plain; charset=utf-8 | model/gltf-binary
//   Content-Disposition: attachment; filename="meshmint-twisted_vase-7.glb"
//   X-MeshMint-Filename / X-MeshMint-Triangles 响应头
```

错误统一为 `{"ok": false, "error": {"code": "invalid_input", "message": "中文原因"}}`，状态码使用 400 / 404 /
411 / 413 / 415 / 503。`/api/generate` 请求体上限 64 KiB；`/api/relief`、`/api/export` 上限 24 MiB
（含 Base64 展开与 JSON 余量），原图上限 12 MB。响应带 CSP（`default-src 'self'`、`script-src 'self'`）、
`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY`、`Referrer-Policy: no-referrer`。

> 服务没有登录或鉴权，设计用途是本机使用。请不要把它直接暴露到不可信网络；如确需 `--host 0.0.0.0`，
> 请自行放在受控的反向代理/防火墙之后。

## 示例模型

[`examples/`](examples/) 里有三个由本仓库代码真实生成并通过几何体检的示例（共 6 个文件，约 2.5 MB），
覆盖全部三种导出格式：

| 示例 | 生成方式 | 三角面 / 顶点 | 文件 |
| --- | --- | ---: | --- |
| 扭转花瓶 | 提示词示例，`twisted_vase`，seed 7 | 10,880 / 5,442 | [STL](examples/twisted-vase.stl) · [GLB](examples/twisted-vase.glb) |
| 齿轮勋章 | 提示词示例，`gear_medal`（gear），seed 16 | 6,656 / 3,330 | [STL](examples/gear-medal.stl) · [OBJ](examples/gear-medal.obj) |
| 像素远山浮雕 | 内置示例图，120 × 8 × 3 mm，`grid=96`，`blend` | 14,238 / 7,121 | [STL](examples/pixel-mountains-relief.stl) · [GLB](examples/pixel-mountains-relief.glb) |

三者的 `watertight` 均为 `true`，边界边 / 非流形边 / 绕序不一致边 / 退化面均为 0，体积为正，
`print_ready` 为 `true`。来源命令与逐文件说明见 [`examples/README.md`](examples/README.md)。

## 架构

```text
meshmint/
├── __main__.py        python -m meshmint 入口
├── cli.py             generate / relief / families / serve
├── server.py          标准库 HTTP 服务、路由、限制、安全响应头、API 错误
├── catalog.py         给网页与 CLI 的家族/示例/浮雕目录（JSON 化）
├── prompt.py          提示词 → 家族、款式、参数；透明关键词 + 正则解析
├── params.py          GenerationParams 校验、范围、部分覆盖
├── families.py        六个参数化生成器 + 家族注册表
├── relief.py          图片 → 封闭浮雕板
├── imaging.py         可选 Pillow 解码 + 亮度/Sobel 高度场（纯 Python 卷积）
├── mesh.py            网格工具：校验、法线、体积/面积、边拓扑、体检、车削环网格
├── formats.py         二进制 STL / OBJ / GLB 写入器
└── web/               原生中文 SPA：index.html · styles.css · app.js · favicon.svg · demo-relief.png
tests/                 标准库 unittest 测试（Pillow 仅图片相关用例需要）
examples/              三个真实示例模型（STL / OBJ / GLB）与说明
tools/make_demo_image.py   可复现地绘制内置示例图「像素远山」
start.cmd / start.sh   一键启动脚本
```

数据流：

```text
文本 ──▶ prompt.py（关键词/正则）──▶ params.py 校验 ──▶ families.py 采样/车削/封口 ─┐
图片 ──▶ imaging.py（灰度/Sobel）──▶ relief.py（高度场 + 平边 + 侧壁 + 扇底）──────┤
                                                                                    ▼
                                                   mesh.py：水密 / 流形 / 绕序 / 体积 / 壁厚体检
                                                                                    ▼
                                             浏览器 WebGL 预览（app.js） + formats.py → STL / OBJ / GLB
```

- **几何**：家族生成器把连续的径向轮廓、扭转、褶皱或浮雕高度采样成共享顶点的三角形条带，
  再用底盖/顶盖、口沿与内壁封闭（空心壳的内外壁相连）。`mesh.make_ring_mesh` 负责把
  若干环（含轴点）连接成封闭旋转体；`mesh.orient_outward` 保证整体朝外。
- **拓扑检查**：按无向边计数与有向边平衡统计边界边、非流形边、绕序不一致边、退化面和连通分量；
  `watertight` 要求边界 / 非流形 / 绕序不一致三者同时为 0。
- **前端**：没有框架和打包器。`app.js` 内含一个约 400 行的 WebGL 1 渲染器：自己实现矩阵、
  透视相机、球面轨道相机、缓冲上传与两套 GLSL 着色器（网格 + 线条）；地面为带罗盘刻度的
  淡入网格，右下角是 2D canvas 绘制的方向标。界面使用纯 CSS 变量、CSS 网格与媒体查询适配窄屏。
- **安全与稳健**：静态资源路径解析后限定在 `web/` 内；上传大小在 Base64 解码前先限制；
  `Content-Type` / `Content-Length` 严格校验；错误统一 JSON；未读请求体的错误会关闭连接；
  图片经 Pillow 解码并以白名单格式约束。

## 测试

```bash
# 在仓库根目录
python -m unittest discover -s tests
# 想看每个用例名：
python -m unittest discover -s tests -v
```

**101 个测试全部通过**（实测：Python 3.12.14 / Windows，Pillow 12.3.0，10.6 秒；机器负载不同时约 10–35 秒）。
测试只用标准库 `unittest`，不依赖任何第三方测试框架；`tests/test_relief.py` 里依赖 Pillow 的用例在没有
Pillow 时会显式跳过。

覆盖范围：

- **网格核心**（`test_core.py`）：单位立方体的体积/面积/包围盒/水密性；非法索引、非有限坐标、
  空网格；开放网格、非流形边、退化面、翻转绕序、反向体的检测与纠正；环网格闭合性与解析体积；
  体检警告（最小尺寸、薄壁）；参数范围与覆盖校验；六个家族逐一验证确定性、有限顶点、
  索引合法、闭合边（边界边/非流形边/绕序不一致都为 0）、无退化面、正体积、期望三角面数、
  单连通分量；改变种子仅改变几何不改变拓扑；主尺寸/细节生效；极端参数（400 mm / detail 192 /
  ribs 32 / twist 1 / wall 0.8 与 20 mm / detail 24 / ribs 4 / twist 0 / wall 20）仍水密；
  齿轮与纪念章两款式；并在屏蔽 Pillow 的隔离子进程里验证文本生成与三格式导出照常工作。
- **导出**（`test_formats.py`）：STL 长度与逐记录解析（法线、三顶点、属性字）、头部清理；
  OBJ 的 `v`/`vn`/`f` 数量、法线单位长度、面索引回读；GLB 的魔数/版本/总长、JSON 与 BIN
  chunk 对齐、accessor 计数与类型、float32 位置/法线与 uint32 索引逐值回读、min/max 边界、
  无外部 URI；三格式分发、未知格式、MIME、写文件时后缀自动校正、空网格拒绝、确定性。
- **图片浮雕**（`test_relief.py`）：用 Pillow 现场生成的 12×8 渐变 / 竖条 / 棋盘 / 纯色小 PNG
  验证横竖图宽高比与 `max_grid`、亮度高度场单调性、Sobel/混合模式、无效图片与 GIF 拒绝、
  EXIF 方向、所有模式的封闭性、精确三角面数公式、确定性、平图、深度变化、参数校验、
  模拟 Pillow 缺失时的中文提示、内置示例图与已知尺寸。
- **提示词**（`test_prompt.py`）：中英文关键词路由、六个示例提示词各自归位、未知提示词按种子
  确定性回退、手动家族优先、mm/cm 与全角数字、上限截断、`壁厚` 不被当作尺寸的回归用例、
  道/瓣/齿/槽/英文 ribs 计数及截断、扭转的 圈 / % / 无单位 / 否定 / 形容词默认提升、
  细节、覆盖优先级、齿轮与纪念章款式、无效提示词/种子/家族、`generate_text` 的字段与字节级确定性。
- **HTTP 与 CLI**（`test_api.py`）：在随机端口启动真实 `ThreadingHTTPServer`——健康检查、
  目录、首页/静态资源与 HEAD、CSP 等安全头、`..` / 编码穿越 / 未知路由、OPTIONS；
  `/api/generate` 成功解析、确定性、种子敏感、自动家族与款式、参数覆盖、12 类非法输入、
  415/非法 JSON；`/api/export` 三格式字节与库调用逐字节一致、响应头、错误；`/api/relief`
  纯 Base64 与 data URL、三角面公式、确定性、7 类非法输入、默认缺省参数、Pillow 缺失 503；
  CLI 的 `generate`（STL/GLB/OBJ）、`relief`、`families`、`--version` 与退出码 2 的中文错误；
  最后还有静态资源自包含检查（无外链 `src`/`href`、无内联事件处理器、本地资源存在）。
- **无外部依赖**：`test_api.WebAssetTests` 与静态目录测试确保页面所需资源全部由本服务提供。

> 说明：测试覆盖的是几何与软件行为，不替代切片器验证或真实打印测试。

## 局限（坦白说）

- **不是 AI 扩散 / 神经生成**。MeshMint 不会理解任意物体描述并生成对应造型：只有六个参数化
  家族与图片高度场。提示词解析是透明的关键词/正则规则，不是大语言模型；无法识别的提示词会按
  种子回退到某个家族。
- **图片浮雕是 2.5D 高度场**：照片会变成一块有起伏的封底底板，不会重建遮挡关系、侧后方或内腔，
  也不会沿着主体轮廓裁切；低对比度图的浮雕会较浅。它适合徽标、线稿、明暗层次图。
- **几何体检是基础启发式**：检查边界边/非流形边/绕序/退化面/有向体积/包围盒/最小建模壁厚，
  **不检测自相交**，不模拟悬垂、桥接、支撑、收缩、层高或材料强度。`print_ready: true` 只表示
  「这些几何启发式都通过」，不代表能在你的打印机上成功打印或通过切片器验证。
- **没有绑定 / 动画 / UV 展开 / 贴图烘焙 / 多材质 / 布尔 CSG / 雕刻 / 自动修复**。
  GLB 只含单个 PBR 材质与顶点法线；OBJ 只有位置、法线与三角面。
- **空心家族**的壁厚是生成时沿径向收窄的一个建模值；参数极端时由生成器再收窄并写入体检值，
  并不保证每处局部壁厚或力学性能。
- **单位约定**：STL/OBJ 数值按 mm；GLB 在 `asset.extras` 标注 mm，但 glTF 默认单位是米，
  个别查看器可能显示为 0.001 倍大小，需要自行缩放。
- **确定性**限于同一实现与运行环境：随机数由 `sha256("meshmint:<family>:<seed>")` 派生，
  不依赖全局随机状态；跨 Python 版本/平台理论上不保证浮点末位完全一致，但拓扑与数值性质有测试兜底。
- **规模与性能**：生成是纯 Python 单线程；`detail=192` 或高 `grid` 时单次请求约需数百毫秒到一两秒，
  WebGL 预览的 JSON 载荷可达数 MB。UI 默认值较温和。
- **图片输入**限 Pillow 支持的 PNG/JPG/WebP/BMP、最大 12 MB；不处理 SVG/PDF/GIF；Pillow 需另外安装。
- **WebGL 1 预览**依赖浏览器；不可用时页面仍可生成、体检与导出（预览区会显示说明）。
- **本地工具，不是多用户服务**：没有账号、鉴权、HTTPS 或并发配额；默认监听 127.0.0.1，请勿直接暴露公网。
- **尚未提供**：本次仓库没有附上浏览器截图（无头 Chrome 截图在当前环境中不稳定，已放弃）；
  也没有针对真实切片软件/打印机的端到端验证。

## 许可

[MIT](LICENSE) © 2026 MeshMint contributors。

内置示例图「像素远山」由 [`tools/make_demo_image.py`](tools/make_demo_image.py) 用 Pillow 在本地绘制
（420 × 300 灰度 PNG），不是下载的素材；重新生成：`python tools/make_demo_image.py`。


---

<!-- series-index -->
## 同系列：7 个方向，7 个独立仓库

这是「AI 工具 · 7 个方向」系列之一。每个方向拆成独立项目，可以单独下载、运行、反馈：

- [创作 · BrandLoom](https://github.com/weidec/brandloom) — 本地品牌视觉生成工作台
- [营销 · RankLens](https://github.com/weidec/ranklens) — 本地 SEO / GEO 内容审计
- [广告 · AdLoom](https://github.com/weidec/adloom) — 付费投放预算与实验作战室
- [短视频 · ClipWright](https://github.com/weidec/clipwright) — 本地 9:16 短视频剪辑台
- [Agent 智能体 · AgentLoom](https://github.com/weidec/agentloom) — 通用本地 Agent Harness
- [游戏 · LowPoly Lab](https://github.com/weidec/lowpoly-lab) — 游戏低模 3D 资产生成器
- **3D · MeshMint**（本仓库）— 文本 / 图片 → 真实 3D 模型

每个仓库都有自己的 README、测试、许可证与可下载产物；没有把 21 个小工具揉进一个平台。
