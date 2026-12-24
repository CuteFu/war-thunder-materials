# 配方与部件修正

[返回使用说明](../README.md)　·　[材质小样](index.html)

## 一份最小任务

下面假定 OBJ 使用 `Chassis`、`Tread` 和 `Prism` 三个分组，三者在同一 UV 图集占用各自的区域。实际工作先运行 `scan`，使用生成的名称清单和几何指纹。JSON 路径相对于任务文件解析。

```json
{
  "version": 1,
  "model": "vehicle.obj",
  "units": "m",
  "up": "Z",
  "origin": "unknown",
  "operator": "us",
  "era": "modern",
  "vehicle": "tracked",
  "paint": "us_olive",
  "environment": "desert_dust",
  "condition": "service",
  "seed": 1042,
  "size": 1024,
  "rays": 32,
  "parts": {
    "Chassis": {"material": "armor_steel"},
    "Tread": {"material": "track_steel", "feature": "track", "assembly": "travel"},
    "Prism": {"material": "optic", "priority": 5}
  }
}
```

`origin` 记录设计来源，`operator` 记录实际使用方，`era` 记录时期，`vehicle` 记录载具类型。它们用于追踪来源。具体漆色由 `paint` 确定，程序不会由车型名称猜国籍或年代。若使用方或年代留空，结果记录选定漆面的分类。地面、固定翼、直升机与船艇的离线验证范围见 [测试说明](field-tests.md)。

## 可直接替换的参数

| 字段 | 格式与作用 |
| --- | --- |
| `model`、`units`、`up` | 本地 OBJ 或静态 GLB。单位支持 `m / cm / mm / in / ft`，向上轴支持 `X / Y / Z / auto`。默认 OBJ 为 Z，GLB 为 Y。烘焙时统一为米和 Z 向上 |
| `size` | 正方形边长或 `[宽, 高]`，每边 8 至 4096。需要 BC3 时两边均取 2 的幂 |
| `seed` | 0 到 4294967295 的整数。同一数值会复用各类噪声的确定性随机序列 |
| `rays`、`radius`、`weld` | 每像素 1 至 256 条射线。遮蔽搜索半径默认 0.68 米，接缝焊接量化步长默认 0.00015 米。比例过大或过小时先改模型单位 |
| `gutter` | UV 有效区外的最近像素扩边，0 至 64 像素。默认 8 |
| `threads`、`engine` | 线程数 1 至 32，填 0 时最多取 16。`auto` 支持可选 Embree，`cpu` 使用内置实现，`embree` 要求目标库可用 |
| `adjust` | 只覆盖本任务的漆层、环境或车况参数，不写回库 |
| `mapping` | 从已确认的 `parts.json` 加载选项。按几何、UV、部件名和面顺序进行指纹检查。再用当前任务内的同名字段修正 |
| `regions` | 对已烘焙的位置做小范围材质替换。先执行外部表的修正，再执行任务内的修正。后命中的规则覆盖前者 |

将下面片段并入任务，保留新漆，同时增加泥污。选用 `wet_mud` 时，`dirt` 决定附着量，`exposure` 影响湿润和积碳。必要时可以单独把 `damage` 降低。`damage` 导致露底时，钢锈与附着会随之变化。

```json
{
  "condition": "factory",
  "environment": "wet_mud",
  "adjust": {
    "condition": {"dirt": 1.4, "exposure": 1.0, "damage": 0.05},
    "environment": {"rain": 0.9, "splash_height": 0.95},
    "paint": {"colors": ["#505842"], "mode": "solid"}
  }
}
```

## 分件与局部修正

每个部件必须指定 `material`。`feature` 用来说明磨耗位置与表面效果。`assembly` 用来标注相对活动关系，同组可连续计算边缘，异组相互遮蔽的权重降低。一个整车级面漆只影响带涂层的基材。

| 特征 | 用法 |
| --- | --- |
| `plain` | 无专用处理。仍计算表面本身、边缘、缝隙和沉积 |
| `skirt`、`top` | 侧裙长刮痕和低处积尘，或顶部接触擦痕。防滑颗粒另选 `grip` 材质 |
| `roadwheel` | 一体式金属轮芯与橡胶轮缘。`axis` 表示车轴方向，默认 Y。`tire` 表示开始变成橡胶的半径比例，默认 0.786。每个轮子单独成组。已拆分的胶圈直接使用 `rubber` |
| `track` | 履带接地方向的磨亮。接地胶块单独使用 `track_pad` |
| `exhaust`、`weld` | 排气处积碳、沿轴向的焊道起伏 |
| `leading` | 按正向迎风轴给前缘增加磨耗。机头已朝 +X 时明确填写 `"axis": "X"` |
| `rotor` | 桨叶组外围磨耗。`axis` 取旋转轴，水平主桨一般为 Z |
| `waterline` | 在船壳水线下施加防污色，并在附近形成盐迹。任务需给出从最低点起算且低于模型总高的 `waterline_m` |
| `lens`、`wrap`、`connector` | 带细筋的灯罩、织物褶皱和接头油脂。光学窗口直接选 `optic` 即可 |

若某块侧裙与前部外壳混在同一网格，可按下例把一小块朝前的表面修正为光学玻璃。`box` 在本工具的车体坐标内给出最小角点与最大角点。水平中心归零，底面为 Z=0。以 `geometry.json` 的 `bounds_m` 为准。`normal` 是允许的表面朝向，`min_dot` 越高，要求越接近平行。二者可省略。

```json
{
  "regions": [{
    "part": "Chassis",
    "box": [[0.62, -0.14, 0.80], [0.65, 0.14, 0.88]],
    "normal": [1, 0, 0],
    "min_dot": 0.94,
    "set": {"material": "optic", "feature": "plain"}
  }]
}
```

修正只作用于已经赢得 UV 像素的面。`report.json` 的 `regions` 记录各项命中次数。命中为零时，检查是否选错区域、目标小于一个像素、法向相反或左右共用 UV。一次命中可能被后续规则覆盖。

## 多页与重复 UV

```json
{
  "pages": {
    "hull": {"size": 2048, "overlap": "error"},
    "wheels": {"size": [1024, 512], "overlap": "priority", "gutter": 6}
  },
  "parts": {
    "Chassis": {"material": "armor_steel", "page": "hull"},
    "Left": {"material": "armor_steel", "feature": "roadwheel", "page": "wheels", "priority": 10},
    "Right": {"material": "armor_steel", "feature": "roadwheel", "page": "wheels", "priority": 0}
  }
}
```

默认页名为 `main`。显式建立其他页时，给相应部件填写 `page`。默认发现内部重叠会停止出图。确认是有意共用时，将该页 `overlap` 设为 `priority`，较高值获得像素。优先级相同时按导入分组顺序保留第一项，同一分组内保留第一面。重叠报告每个像素最多记录一个竞争者。若需要左右图案不同，先拆 UV 或分图集。`uv` 默认为 `strict`，超过单位方格会提示。显式 `clip` 仅保留 0 至 1 的部分，不提供自动平铺或 UDIM 拆分。

## 扩展材质库

- **基材** 在 `catalog/materials` 中复制最接近的文件，换一个独立编号。`finish` 取 `steel`、`aluminium`、`composite` 或 `fixed`。前面三种允许换色，后者保留原色。`under` 指磨穿露出的基材颜色，`under_metal` 为对应金属度。`rust` 为铁锈响应。玻璃、胶料、铝基漆等必须保持为零。
- **国家和时代** 在 `catalog/paints/<使用方>` 新建 JSON。可组合 `solid` 单色、`organic` 有机斑块、`digital` 方格、`angular` 折线、`stripe` 曲线斑带。颜色是 sRGB 十六进制，单色使用一个色值，迷彩使用二至四个。`motif` 是以米表示的图案尺度，`softness` 是分色边缘的过渡量。`finish_offset` 会改变粗糙度，`aging` 控制褪色响应。钢质底漆由所选漆面提供，铝材和复合基材保留自己的底层。
- **环境** 在 `catalog/environments` 调整尘、泥、盐、锈的颜色与强度、风向、雨雪、潮湿、飞溅高度和颗粒。风向是长度不超过 1 的两维向量。油污属于车况。`indoor` 用于关闭气候沉积，机械油迹仍按车况保留。
- **车况** 在 `catalog/conditions` 分开设置 `damage`、`dirt`、`oxidation`、`grease`、`fade` 和 `exposure`。每项范围为 0 至 3。更换一档会同时改变多个参数。想隔离一个变量时用 `adjust`。
- 每个条目有 `id`、`version`、`label`、`note`、`source` 和 `confidence`。资料记录在 [sources.json](../catalog/sources.json)。历史名称、色系与装备照片只帮助选择风格。数值和图案是自行设计的近似值，没有使用官方图像纹理或标准色差测量。

编辑后运行 `python -m wtmaterials doctor` 做整库检查。重新生成离线索引使用 `python tools/build_gallery.py`。可选小样放在 `docs/samples/<id>.jpg`。新编号建议在四类中保持唯一，避免图片重名。若要添加现有算法无法表达的全新现象，再改动 `native/shade.c`，重新编译并执行测试。

## 缓存和复现

缓存键包括几何、三角面 UV、分配页、优先级、活动组、贴图尺寸、射线参数、加速路径和烘焙版本。颜色、环境、车况、局部修正和表面类型可复用缓存。载入缓存前先检查 SHA-256。几何模块有变动时应同步更新烘焙版本。

缓存每个像素使用 64 字节，一张 2048 × 2048 页约需 256 MiB。4096 页的几何缓存约 1 GiB，合成时还需工作内存。建议先用 512 或 1024 像素检查分件，最终再增大分辨率。缓存目录可以独立清理，保留输入白模、任务与分配表便能复算。
