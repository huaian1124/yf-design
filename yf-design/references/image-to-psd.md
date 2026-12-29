# 位图转分层 PSD、原生 ONNX 深度抠图、Reinhard Lab 光影融合、分层矢量化与调色（v5.26.0）

原图、背景、蒙版和方案与导出结果分开存放。批量导出前核对同名文件，核验图另选独立目录。

## 根据图片选择图层

| 输入 | 常见图层 |
| --- | --- |
| 透明 PNG 素材 | 直接保留原有透明度、半透明边缘和镂空，作为独立主体。多个真正独立的对象可用各自遮罩分层。 |
| 单主体的普通 JPG 或不透明 PNG | 背景修补、主体像素层，以及隐藏的原图备份。自动抠图使用本地模型。 |
| 合成海报或多主体图片 | 先观察版式，再按主视觉、标题、信息组、标识等实际用途指定区域或遮罩。文字与标识保留原图像素。 |

平面图层到 PSD 保留原图画布与位置。被挡住的背景使用周围像素推算，也可按已知纯色填补。复杂遮挡、透明反光、低对比度或重叠主体需要逐层看预览并修正蒙版。已合成的标题和说明以命名像素图层交付，改字需求单独从用户确认的文案排版。

## 直接转换

在实际转换时使用的 Python 环境安装依赖。核心 PSD 读写使用 `psd-tools`。自动抠图支持四档引擎（`--engine auto|onnx|rembg|grabcut`）：**无需安装重依赖 `rembg`/`numba`，可直接复用内置 `onnxruntime` 运行原生 ONNX 深度学习模型**（支持 `--model birefnet-general-lite` 213.6 MB 发丝旗舰 / `isnet-general-use` 170.4 MB / `u2netp` 4.4 MB 极速；`auto` 按 `rembg → 本地缓存 onnx → 离线 GrabCut+导向滤波` 顺序自动路由，与 `U2NET_HOME` / `.yf-design-runtime/models` / `~/.u2net` 缓存 100% 互通），背景修补使用 [OpenCV](https://docs.opencv.org/4.x/df/d3d/tutorial_py_inpainting.html)。

```sh
python -m pip install "psd-tools>=1.27,<2" opencv-python-headless onnxruntime
# 首次原子下载原生 ONNX 深度学习权重（存入 .yf-design-runtime/models，离线复用，绝不污染仓库）：
python -X utf8 "<技能目录>/scripts/image_to_psd.py" download-model --model birefnet-general-lite --json
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "产品照.jpg" --out "产品分层.psd" --engine onnx --model birefnet-general-lite --editable-masks --decontaminate --review-dir "边缘核验" --json
# 抠图去色溢并一步生成带近地接触影 + 环境投影 + 边缘光回渗的实景合成图：
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "产品照.jpg" --out "产品分层.psd" --decontaminate --composite-bg "#F5EFE6" --out-composite "实景合成.png" --json
# 独立执行内容感知智能裁切（smart_crop）、5 套工作室商业调色（grade）与位图分层矢量化转可编辑 SVG（vectorize）：
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "实拍图.jpg" --smart-crop 1080x1080 --out-crop "方图裁切.png" --json
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "暗灰照片.jpg" --grade editorial-film --palette warm-editorial --out-graded "杂志调色.png" --json
python -X utf8 "<技能目录>/scripts/image_to_psd.py" vectorize "标志位图.png" --out "矢量标志.svg" --colors 6 --mode color --smooth 0.25 --json
# Reinhard 2001 CIE Lab 色彩迁移 + 3-8px 边缘环境光包裹 + 双层物理阴影实景融合（可选左右对比图与多图层 PSD）：
python -X utf8 "<技能目录>/scripts/image_to_psd.py" harmonize "透明前景.png" "棚拍背景.jpg" --out "光影融合.png" --strength 0.6 --rim-light 0.35 --comparison "融合对比.png" --psd "光影融合.psd" --json
```

`--decontaminate` 基于 `PyMatting` 抠图方程（$I = \alpha F + (1-\alpha)B$）用纯 NumPy/OpenCV 执行多尺度前景去色溢；`--composite-bg` 自动叠加近地接触影、环境投影与边缘光回渗；`--smart-crop WxH` 对标 `smartcrop.js` 智能裁切；`--grade` 支持 5 套工作室离线调色；`vectorize` 子命令融合 `vtracer` 分层堆叠策略（CIE Lab K-Means 量化 + `RETR_CCOMP` 镂空 `evenodd` 保留 + 按面积排序保角三次贝塞尔拟合 + SSIM 自检），专注标志、图标、印章与扁平插画矢量化（不替代写实人像摄影）。

建议用 Python 3.11 或更新版本安装本地模型的依赖。首次自动抠图下载约 224 MB 模型，随后可复用缓存。模型在本机处理图片。需要限制缓存位置时，可在当前终端设置 `U2NET_HOME` 到项目内的模型缓存目录。透明源图、人工蒙版和矩形分层可跳过模型。背景已知为纯色时，分层方案可直接指定颜色。以上位图流程无需 Chromium。

多张同类照片可在同一条命令中依次写入路径，加 --out-dir dist 可用统一的输出目录。一次进程复用抠图模型会话，按图片分别合成与回读。需要自定义 --mask 或 --plan 的图片单独运行。每个完成的 PSD 独立写入，批次中途失败时可从失败图片续跑。

输出默认写到原图旁的 `dist/`，也可用 `--out` 指定名称。已有准确蒙版时使用 `--mask "主体遮罩.png"`。支持 8 位或 16 位灰度 PNG，也支持带透明通道的 PNG，尺寸应与按 EXIF 定向后的原图一致。灰度和 Alpha 的白色为保留、黑色为排除。16 位灰度会按比例映射到 PSD 的 8 位蒙版，保留中间灰度和软边。

## 在 Photoshop 里继续修蒙版

```sh
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "透明素材.png" --out "素材-带蒙版.psd" --editable-masks --review-dir "边缘核验"
```

加上 `--editable-masks` 后，前景层带独立的 Photoshop 像素蒙版，可与 `--mask` 或 `--plan` 一起使用。默认按原有方式导出。只为这项功能升级时，可安装已验证的 `psd-tools>=1.27,<2`。已有初始化环境可直接使用。

选中 Photoshop 的蒙版缩略图，用黑白和灰度调整显隐。图层会保留原选区大小，文件可能更大。重新绘制蒙版可找回选区内实际存在的像素。完全挡住的部分仍要从隐藏原图或修补版本判断。

## 按版式精拆

用 UTF-8 保存分层方案，数组按 Photoshop 里的**从下到上**顺序填写。坐标原点在画布左上角，`box` 是 `[左, 上, 右, 下]`，其中右、下是开区间。

```json
[
  {"name": "主视觉", "box": [80, 380, 1000, 1050], "mask": "蒙版/主视觉.png", "background_image": "底图/干净底图.png"},
  {"name": "主标题", "box": [70, 145, 800, 315], "background": "#13251E", "ink": "#FFF4D4"},
  {"name": "品牌标识", "mask": "蒙版/标识.png"}
]
```

```sh
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "原海报.png" --plan "分层方案.json" --out "原海报-精拆.psd" --review-dir "边缘核验"
```

- 用矩形框完整提取矩形主图。框选纯色底上的文字时再加 `background` 和 `ink`，保留字边的半透明像素。一组文字有多种颜色时，`ink` 可以填颜色数组。
- 非矩形或边缘复杂的内容用 `mask`，路径相对分层方案。遮罩可覆盖全画布，也可与显式的 `box` 同尺寸。相邻的图标、字线和装饰按实际用途成组，逐个预览确认。
- `background` 只在确知对应背景为纯色时填写。图层遮住的纹理或其他元素，由复核者决定是否接受修补结果。
- 不透明原图有对齐的干净底图时，用 `background_image` 指定方案目录内的 PNG 或 JPG。可提供与整张原图同尺寸的图，也可提供与 `box` 同尺寸的裁剪图。底图须为不透明图像，可与 `mask` 配合，仅在被遮罩的区域使用底图像素。每层在 `background_image` 和纯色 `background` 中选一种。

## 验收交付

打开棋盘底预览检查发梢、边线、孔洞和透明部位。边缘核验图裁到该层可见像素的范围，PSD 保留原图位置。有底图时临时隐藏主体，放大查看露出区域与附近纹理是否接得上。发现缺边、粘连或碎块时调整蒙版后重出稿。有可疑文字时同时对照原图和相应像素层。PSD 导出器会回读画布、中文名称和叠合结果，透明原图还会检查文件内的整图预览，并保留隐藏的原图备份。交付时说明哪些图层经过了边缘检查，以及哪些背景区域用到了底图或修补。
