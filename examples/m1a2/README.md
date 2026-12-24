# M1A2 本地兼容实验

本目录只保存明确的材质槽与车型例外。它不能单独还原一辆坦克。已有白模请优先使用 [OBJ / GLB 路线](../../README.md)。

| 文件 | 用途 |
| --- | --- |
| [labels.json](labels.json) | 与当前几何版本绑定的 131 组部件、11 处局部例外、车轮轴向与共享 UV 优先级 |
| [recipe.json](recipe.json) | 17 页非重复图集的尺寸、面漆、温带干尘与日常服役车况 |
| [bindings.json](bindings.json) | 对应同一车型的 62 个材质槽，明确指定颜色、法线材质和 AO 的输出 |
| [单车适配器](../../tools/m1a2.py) | 从用户已有的几何入口读取静态顶点、UV 和辅助分组。为两种网罩、炮膛、远距履带、外漆与内壁生成六张辅助贴图页 |

观察窗分区按投射后的实际像素决定。车长八个观察窗共用两块 UV，左右斜向驾驶观察窗也有共用。履带使用一节代表性的履带板，其他链节复用同一页。少数零件不独占像素是这个模型的共享机制。几何变更后须核对指纹与标签。

## 本机重跑

此项需要单独提供前次 M1A2 几何实验目录、可信的本机几何读取工具、该工具依赖、Node.js 和本机游戏数据。程序会执行指定的本地 `tools/geo.cjs`，请只指向可信的旧工程。核心材质程序不依赖这些外部工具。

以下变量为用户手动设置的目录。`$V1` 指向几何实验根目录，`$Studio` 指向包含 `studio.cjs` 的读取工具目录。可选的 `WTM_EMBREE` 由运行者在本机指定。默认 192 条射线，建议首次测试先减半分辨率。

```powershell
python tools/m1a2.py "$V1" "$Studio" --divisor 2 --rays 24 --cache cache -o output/m1-study
python tools/m1a2.py "$V1" "$Studio" --cache cache -o output/m1-final
python tools/measure_m1a2.py "$V1" "$Studio" --cache cache --report output/comparison.json
```

`pbr` 目录包含非重复图集和校验信息。`skin` 目录包含新建的涂装目录、ZIP 和打包记录。测试包解压到游戏的 `UserSkins` 目录，预期层级为 `UserSkins/M1A2_Materials_Olive/us_m1a2_abrams.blk`。程序不会自动安装、替换或切换涂装。

## 其他地面模型

已具备目标游戏单位 ID、贴图名与通道约定时，可以为该模型单独写槽位表。单位 ID 与绑定名必须来自目标工程。下面是**格式示例**，标识符不对应实际游戏单位。

```json
{
  "unit": "example_vehicle",
  "folder": "Example_Study",
  "bindings": [
    {"page": "main", "name": "study_c.dds", "from": "example_body_c", "channel": "color", "alpha": "paint_mask"},
    {"page": "main", "name": "study_n.dds", "from": "example_body_n", "channel": "normal"},
    {"page": "main", "name": "study_ao.dds", "from": "example_body_ao", "channel": "ao"}
  ]
}
```

运行 `python -m wtmaterials pack output/vehicle-a bindings.json -o output/vehicle-skin`。打包前要先通过 PBR 文件检查。示例编码使用 BC3/DXT5 和完整缩小层。法线材质图从 R 到 A 依次为 1 减粗糙度、翻转的法线 Y、金属度和法线 X。颜色透明度可选 `opaque`、`texture`、`cutout`、`paint_mask`，分别表示不透明、保留透明度、网孔覆盖率保持以及全零重涂遮罩。需要其他着色器布局时先添加专用导出器。地面实验的通道组合不自动推及其他载具。

## 与旧结果对照

需要旧实验的专用程序、原始审计清单和 Embree 4 时，可单独运行隔离复算。只针对本机旧工程，执行前请检查旧工程和二进制文件来源。

```powershell
python tools/verify_v1.py "$V1" "$Studio" "$env:WTM_EMBREE" output/v1-replay.json
python tools/compare_dds.py "$V1/M1A2_FreshOlive_V1" output/m1-final/skin/M1A2_Materials_Olive output/file-diff.json
```

第一条命令验证旧程序能否重复产生之前的文件。第二条命令以 BLK 中的源材质槽对齐两个版本，检查尺寸、编码、缩小层数量，记录每个通道的平均绝对差和变化像素。通用版本有新的材质规则和编码器，文件内容会不同。
