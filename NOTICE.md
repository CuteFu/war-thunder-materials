# 许可与素材说明

WT Materials 和本仓库作者制作的代码、材质参数、巡检车示例、文档及示例渲染采用 [GNU GPL 第 3 版](LICENSE)（SPDX `GPL-3.0-only`）。Windows 发布包中的烘焙核心由本仓库 `native/` 源码编译。编译和制作发行包的方法见 [使用说明](README.md)。

## 随包第三方文件

`tools/vendor/meshoptimizer/decoder.mjs` 为 [meshoptimizer](https://github.com/zeux/meshoptimizer/tree/v0.25) 0.25.0 的 JavaScript 参考解码器，由 Jasper St. Pierre 编写。文件来自发布包 `meshoptimizer@0.25.0` 的 `meshopt_decoder_reference.js`，随包保存上游 [MIT 许可和著作权声明](tools/vendor/meshoptimizer/LICENSE.md)。该文件按 MIT 许可使用。

Python、NumPy、Pillow、Node.js、Blender、Embree、xatlas 及编译器由使用者另行安装，安装包不含这些运行时或依赖。各组件采用各自的许可。普通静态 GLB / OBJ 的基础工作流只需要 Python、NumPy、Pillow 和编译好的本地核心。

## 资源边界

仓库不含战争雷霆游戏资源、官方贴图或外部模型。`examples/surveyor` 是通过 [生成脚本](tools/make_sample.py) 制作的原创测试件。`examples/m1a2` 只有本地兼容测试所需的分组、配置和槽位记录。测试用外部模型的来源见 [测试说明](docs/field-tests.md)，未作为发行内容。

国家和年代用于检索风格。预设颜色、纹样与材质参数由本项目设计。历史背景参考和用途分别列于 [来源表](catalog/sources.json)。本项目为独立社区工具，与游戏开发商及模型来源机构没有隶属或背书关系。导入或发布外部模型与素材时，请核对其各自的使用条件。
