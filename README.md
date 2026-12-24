# WT Materials · 载具白模材质库

从 OBJ 或 GLB 白模生成写实的载具贴图。程序先检查几何与 UV，再提出部件分配建议。**当前助手看图复核一次，后续换漆、换环境、批量烘焙都能沿用这份分配。** 适合制作战争雷霆风格的陌生载具、Mod 模型和同系列涂装。

[下载 Windows x64 安装包](https://github.com/CuteFu/war-thunder-materials/releases/download/v0.5.0/WT-Materials-0.5.0-win64.zip)　·　[版本与校验值](https://github.com/CuteFu/war-thunder-materials/releases/tag/v0.5.0)　·　[查看实测](docs/field-tests.md)　·　[报告贴图问题](https://github.com/CuteFu/war-thunder-materials/issues/new?template=texture-report.md)

| 林地迷彩 | 沙色漆 | 冬季积雪 |
| :---: | :---: | :---: |
| ![巡检车林地漆](docs/samples/us_woodland.jpg) | ![巡检车沙色漆](docs/samples/us_sand.jpg) | ![巡检车冬季积雪](docs/samples/winter_snow.jpg) |

同一台原创巡检车的离线渲染。库内有 **27 种基材、23 套面漆、8 种环境和 5 档车况**。解压后可直接打开 [离线目录](docs/index.html) 看 63 张小样，按使用方、年代和表面用途检索。

## 先跑通示例

使用 64 位 Python 3.10 或更高版本。Windows 发行包附带编译好的 CPU 核心。解压后进入内含 `SKILL.md` 的文件夹，在终端执行以下命令。

```powershell
python -m pip install -r requirements.txt
python -m wtmaterials doctor
python -m wtmaterials batch examples/batch.csv -o output/demo
```

打开 `output/demo/index.html`，查看同一白模的 10 套方案、材质配置和警告。也可以直接双击 `demo.cmd` 生成一辆示例车，或把模型、目录、CSV、JSON 拖到它上面。单纯使用命令行无需安装 Skill。

**安装 Codex Skill** 时，双击 `install.cmd` 或执行 `python tools/install_skill.py`。安装器先检查文件和 Python 环境，再写入 `$CODEX_HOME/skills/war-thunder-materials`，默认在 `~/.codex/skills/`。它不会覆盖同名目录。更新前请把旧版移到技能目录之外备份。新开会话后可以这样说。

> $war-thunder-materials 给这个目录中的白模做一批温带服役涂装。程序初判后请看图复核，优先检查轮胎、履带、镜片和排气。先给我预览，确认过的同一辆车再做沙尘和冬季两版。

如已有确认好的模型和分配表，直接交给程序处理，无需模型调用。命令行、离线页面和烘焙器都不自带在线 AI 服务。使用助手看图时，所选助手的文件访问与数据处理方式适用。

## 自己的车怎么做

1. **扫描。** 用 `python -m wtmaterials scan vehicle.glb --vehicle tracked -o check`，或直接把模型交给 Skill。可选 `ground`、`tracked`、`wheeled`、`fixed_wing`、`helicopter`、`ship`。
2. **看图。** 助手根据四视图、部件特写和待审列表做判断。也可手动打开 `check/review.html`，点选部件、调整材质，确认后把 `reviewed.json` 放回 `check`。可在 [示例复核页](examples/review/review.html) 试操作。
3. **生成。** 运行 `python -m wtmaterials batch check/reviewed.json -o output/vehicle --size 512 --rays 8`。看过预览后，再把边长和采样提高到 `2048` 和 `32`。不同配方的结果会分开保存。
4. **返修。** 指出部位和期望效果，助手可按分组或空间选区修改。原件、历史和缓存保留。`apply` 使用几何指纹复查。若模型或 UV 已变化，需要重新核对分配。

| 遇到的问题 | 对应入口 |
| --- | --- |
| 没有 UV、车头朝向不对、整车合成一组 | [准备白模与检查部件](references/geometry.md) |
| 需要改漆色、车况、车轮轴向、桨尖磨损或水线 | [配方与材质特征](docs/recipes.md) |
| 一百辆车、多个外观或中途停机 | [批处理与恢复](references/workflow.md) |
| 只改错分部件或一块贴图 | [反馈示例](examples/surveyor/feedback.json) 和 [返修流程](references/workflow.md) |
| 需要按游戏槽位制作 DDS 和 BLK | [M1A2 适配实验](examples/m1a2/README.md) |
| 有现成游戏载具，想设计角色图案或宣传风格涂装 | [另一项 Skill · war-thunder-skin](https://github.com/CuteFu/war-thunder-skin) |

## 直接用命令行

以下命令从同一组部件制作两个方案，回读成品，再单独修改一处护板。`build`、`apply`、`proof` 和 `preview` 使用新输出路径，`batch` 可反复指向同一队列。

```powershell
python -m wtmaterials build examples/surveyor/glb.json -o output/woodland --cache output/cache
python -m wtmaterials build examples/surveyor/override.json -o output/red-clay --cache output/cache
python -m wtmaterials verify output/red-clay
python -m wtmaterials proof examples/surveyor/glb.json output/woodland -o output/woodland.png
python -m wtmaterials apply examples/surveyor/glb.json examples/surveyor/feedback.json -o output/revised.json
python -m wtmaterials batch output/revised.json -o output/repair --cache output/cache
python -m wtmaterials list paints --operator cn --era modern
```

在已确认的模型目录上使用 `batch` 时，`tank.glb.job.json` 或 `tank.glb.parts.json` 会与 `tank.glb` 配对。缺分配表的任务进入待审队列，其他任务照常生成。`issues.csv` 列出异常与警告。复核后重跑原命令，已通过回读的成品会直接复用。

## 输出

每个图集输出 11 张 PNG。`basecolor` 的 RGB 以 sRGB 读取，其余贴图与透明度均按线性数据读取。

| 文件 | 内容 |
| --- | --- |
| `basecolor.png` | RGBA 基础色，A 为材质透明度 |
| `normal.png` | 切线空间 OpenGL 法线，绿色通道朝 +Y |
| `roughness.png`、`metallic.png`、`ao.png` | 粗糙度、金属度和环境遮蔽 |
| `wear.png`、`dirt.png`、`snow.png`、`wet.png`、`rust.png` | 独立磨损、污迹、积雪、湿润与铁锈遮罩 |
| `coverage.png` | 实际覆盖区域，排除 UV 外扩边 |
| `parts.json`、`geometry.json` | 可复用分配、局部修正、几何边界和 UV 统计 |
| `resolved.json`、`report.json` | 完整参数、来源、覆盖率、重叠、局部命中数、耗时、警告和文件校验值 |

## 可选依赖与源码

- 常规贴图与 `proof` 使用内置 CPU 核心。可选的 `WTM_EMBREE` 指向可信的本机 Embree 4 动态库。`--engine cpu` 可强制使用内置后端。
- `prepare --unwrap` 需要额外执行 `python -m pip install xatlas`。`EXT_meshopt_compression` 格式的 GLB 需要 Node.js。重建 UV 后只能搭配生成的静态副本使用。
- `prepare --freeze` 通过独立 Blender 进程处理带骨骼、动画或 Draco 压缩的 GLB，取默认姿态。`preview` 可在 Blender Cycles 下做离线效果图。支持 `--blender` 或 `WTM_BLENDER` 指定可执行文件。在 Windows 和 Blender 5.2.1 下验证。
- Git 源码不含动态库。安装 Python 依赖后运行 `python tools/compile_native.py --cc zig`，或选择 GCC / Clang。测试用 `python -m unittest discover -s tests -v` 和 `python tools/test_matrix.py`。维护者在干净的 Windows x64 Git 工作树执行 `python tools/bundle.py -o dist` 可生成安装包。其他系统的编译路径尚未实测。

## 验证边界与许可

陆地、固定翼、直升机、船艇都经过独立白模的离线 PBR 导出与渲染测试。强合并、特殊装置和匿名模型可能需要逐组判断。**通用 PBR 不能直接作为游戏用户涂装加载。** 地面适配器需要准确的单位与槽位表，空海样例没有经过游戏通道打包或客户端验证。外部模型只用于本地测试。详细数字见 [阶段实测](docs/field-tests.md)。

本项目采用 [GPL-3.0-only](LICENSE)。第三方解码器和素材范围见 [NOTICE](NOTICE.md)。公开反馈可附裁剪后的截图、分组编号和警告，注意隐去私有路径。
