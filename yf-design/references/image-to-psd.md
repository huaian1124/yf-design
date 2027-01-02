# 位图转分层 PSD、ONNX 抠图、融合与矢量化

原图、背景、蒙版和方案与导出结果分开存放。批量导出前核对同名文件，核验图另选独立目录。

## 根据图片选择图层

| 输入 | 常见图层 |
| --- | --- |
| 透明 PNG 素材 | 直接保留原有透明度、半透明边缘和镂空，作为独立主体。多个真正独立的对象可用各自遮罩分层。 |
| 单主体的普通 JPG 或不透明 PNG | 背景修补、主体像素层，以及隐藏的原图备份。自动抠图使用本地模型。 |
| 合成海报或多主体图片 | 先观察版式，再按主视觉、标题、信息组、标识等实际用途指定区域或遮罩。文字与标识保留原图像素。 |

平面图保留原画布；遮挡背景用周围像素或纯色修补；文字改字须基于确认文案重排。

## 直接转换

核心用 `psd-tools` 与 [OpenCV](https://docs.opencv.org/4.x/df/d3d/tutorial_py_inpainting.html)。抠图 `--engine auto|onnx|rembg|grabcut`：`auto` 按 `rembg → 本地 onnx → GrabCut` 路由；免 `rembg` 直跑 `onnxruntime`（`birefnet-general-lite`/`isnet-general-use`/`u2netp`），共享 `U2NET_HOME`/`.yf-design-runtime/models` 缓存。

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

`--decontaminate` 去色溢（$I=\alpha F+(1-\alpha)B$）；`--composite-bg` 叠接触影/投影/边缘光；`--smart-crop` 智能裁切；`--grade` 调色；`vectorize` 分层贝塞尔转 SVG；`harmonize` Reinhard Lab 色彩迁移融合。

建议 Python 3.11+；无需 Chromium。缓存可通过 `U2NET_HOME` 指定。

多图批量传路径加 `--out-dir dist` 复用模型会话。

默认输出至 `dist/`；`--mask` 支持 8/16 位灰度或 Alpha PNG（EXIF 定向后同尺寸）。

## 在 Photoshop 里继续修蒙版

```sh
python -X utf8 "<技能目录>/scripts/image_to_psd.py" "透明素材.png" --out "素材-带蒙版.psd" --editable-masks --review-dir "边缘核验"
```

`--editable-masks` 生成独立像素蒙版（需 `psd-tools>=1.27,<2`），可配合 `--mask`/`--plan`。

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

棋盘底查发梢/孔洞/透明边；隐藏主体查底图接缝；核对回读画布/中文层名/原图备份。
