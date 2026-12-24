# 复核、批处理与返修

所有示例均在解压目录执行。从安装后的 Skill 调用时，把 `python -m wtmaterials` 换成 `python "<Skill 所在目录>/scripts/wtm.py"`，用项目内或绝对路径。

Windows 管道中若中文显示异常，在 PowerShell 执行 `$env:PYTHONIOENCODING = "utf-8"`，并确认读取端使用 UTF-8。双击启动器会自动设置 UTF-8。

## 初次处理一辆车

```powershell
python -m wtmaterials scan vehicle.glb --vehicle tracked --forward X -o check
```

先读 `check/proposals.json` 和 `check/review.md`，看 `parts.png` 与 `check-*.png`，进一步判断时可以打开离线 `review.html`。助手按实际观察记录待核对项。在 `check/feedback-template.json` 的副本中写入反馈。下例是结构示意，编号与指纹以本次扫描为准。

```json
{
  "geometry_id": "复制当前任务的完整指纹",
  "by": "复核者名称",
  "note": "侧面看第 3 组是独立胎面，第 6 组是座舱盖。",
  "accept": [1, 4],
  "parts": {
    "#003": {"material": "rubber"},
    "#006": {"material": "optic"}
  },
  "settings": {"paint": "us_olive", "environment": "temperate_dust", "condition": "service"}
}
```

- `accept` 仅列实际看过且无需更改的待审项。`parts` 使用 `"#003"` 或原分组名，可更改已确认部件。切换材质时清除旧材质专属参数，保留页、优先级、活动组。无需改动的部件不必重复填写。
- `apply` 重新读取模型，避免将旧版编号用于新几何。输出有 `decision.todo` 时，基于这份部分复核结果继续追加反馈，写入新的路径。最后一份已确认文件使用 `reviewed.json`。若已存在旧版则先保留到单独版本目录。
- 手动操作时，读者可在复核页选中部件，调整材质、特征或轴向，确认后导出任务。把 `reviewed.json` 放回页面旁，便于解析相对路径。离线网页只保存文件，不主动修改工程或联系 AI。

```powershell
python -m wtmaterials apply check/job.json check/feedback.json -o check/reviewed.json
python -m wtmaterials batch check/reviewed.json -o work --size 512 --rays 8
python -m wtmaterials batch check/reviewed.json -o work --size 2048 --rays 32
```

只有需要换几何采样的任务才重烘焙。可以随时从 `results/<任务>/job.json` 找回该次生成时的分配。

## 目录、CSV 和 JSON

```powershell
python -m wtmaterials batch models -o output/fleet --recursive --vehicle tracked
python -m wtmaterials batch examples/batch.csv -o output/looks --limit 3
python -m wtmaterials batch examples/batch.csv -o output/looks --workers 2 --memory-mb 4096
```

目录入口接收 `.obj` 和 `.glb`。默认扫描当前层。相邻的 `tank.glb.job.json` 或 `tank.glb.parts.json` 可提供已确认的任务或分配表。完整任务优先。首次见到陌生模型会建立 `reviews/<编号>/review.html`、提案、模板和特写。不同外观的同一模型共用一次复核。复核后的 `reviewed.json` 需要位于对应页旁，再执行原命令。模型内容、方向或类型发生变化会产生新的复核入口。

CSV 使用 UTF-8 编码，第一行为列名。JSON 使用由同名字段组成的对象数组，也可直接给一份含 `model` 的完整单车任务。清单中的相对路径基于清单本身。单车任务和其中的 `mapping` 基于任务文件。目录、模型、参数和输出保留在本机。

| 字段 | 使用方法 |
| --- | --- |
| `id` | 可选的方案名称。建议简短、稳定，便于断点恢复 |
| `job` 或 `model` | 每行只指定其一。`job` 为确认任务，`model` 为模型本身 |
| `mapping` | 配合 `model` 指向同一几何已确认的 `parts.json`，必须带确认状态 |
| `vehicle`、`units`、`up`、`forward` | 陌生几何的类型、单位、向上与前向。混合车种优先用清单逐车填写 |
| `paint`、`environment`、`condition`、`seed` | 替换外观。更换具名预设时原预设的自定义覆盖不再沿用 |
| `size`、`rays`、`threads`、`engine` | 单页尺寸、采样、线程、后端。整数尺寸按长边缩放有明确宽高比的页面 |
| `radius`、`gutter`、`weld`、`waterline_m` | 遮蔽半径、扩边、焊接精度、水线距底面高度。明确的页设置优先于默认值 |

JSON 任务可带 `adjust` 和矩形 `size`。命令行的覆盖值优先于各行参数。依赖表中的未确认项会阻止导出。清单可参考 [十套方案](../examples/batch.csv)。

- `index.html` 筛选预览、异常与待复核任务，`issues.csv` 列出问题和提示，`batch.json` 保留每行状态。`done` 已生成，`cached` 已验证复用，`review` 等复核，`queued` 尚未执行，`error` 表示失败。警告也可能出现在成功任务上。
- 退出码 0 表示全部生成或复用，3 表示待复核或还有排队项，2 表示至少一个错误或输入有误。报错后先看汇总，修正对应行，再运行同一个命令。程序校验缓存与输出，发现损坏会另建结果目录，原文件保留。
- `--workers` 限制同时工作的进程，`--threads` 控制每份任务的线程。`--memory-mb` 是预估的并行内存预算，并非操作系统上限。`--limit` 只限制本次新增任务。开启多进程前先以单进程低分辨率试跑。不要让两个独立命令同时写同一队列。
- 单张几何缓存约每像素 64 字节，1024² 约 64 MiB，4096² 约 1 GiB。默认保存在批次的 `cache`，可用 `--cache` 指定共享目录。不要把可复用结果文件夹当缓存清理。

## 检查一份批次成品

单车 `build` 直接把 `report.json` 写在指定目录。`batch` 则把任务快照保存在 `results/<编号>/job.json`，把贴图与回读报告放在同级的 `pbr` 子目录。`verify`、`proof`、`preview`、`pack` 可接收单个结果目录或其中的 `pbr`，不能把整批队列的根目录作为一辆车的结果。

下面用 PowerShell 从上面的十方案任务选第一辆已完成的车，回读并补看后侧。

```powershell
$q = "output/looks"
$rows = (Get-Content -LiteralPath "$q/batch.json" -Encoding UTF8 -Raw | ConvertFrom-Json).rows
$first = $rows | Where-Object { $_.status -in "done", "cached" } | Select-Object -First 1
$vehicle = Join-Path $q $first.folder
python -m wtmaterials verify "$vehicle"
python -m wtmaterials proof "$vehicle/job.json" "$vehicle/pbr" --view rear -o output/rear.png
```

## 收到贴图反馈

根据截图、方位或分组编号定位。整组材质错了，用 `parts`。同一组内只有一部分错了，参考 [局部范围示例](../docs/recipes.md) 用 `regions` 的米制包围盒与可选法向筛选。`remove_regions` 按旧任务中从 0 开始的区域序号删除。先确认朝向、UV 竞争者与有效区覆盖，避免把共享 UV 当成识别错误。

可直接运行的返修演示如下。

```powershell
python -m wtmaterials apply examples/surveyor/glb.json examples/surveyor/feedback.json -o output/revised.json
python -m wtmaterials batch output/revised.json -o output/rework
```

从原任务另存新版本。核对 `report.json` 中的 `regions` 像素数，固定相机比较前后。局部材质修改保留选区外的有效像素。边界外的扩边仍会按最近有效像素更新。需要比较时按 `coverage.png` 筛选。若变化源于尺度、UV、网格或坐标问题，先解释并修复源输入，再重新绑定。
