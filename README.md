# semi-utils / Watermark

> A photo watermarking utility for batch watermark generation, EXIF rendering, image layout processing, and export quality control.
>
> 一个用于批量添加照片水印、渲染 EXIF 信息、处理图片版式以及控制导出质量的工具。

## Features / 功能

- Batch-generate photo watermarks from reusable JSON templates.
- Render camera model, lens, focal length, aperture, shutter speed, ISO, shooting time, and brand logos from EXIF data.
- Preserve source ICC color profiles during preview conversion and final export, keeping Display P3, sRGB, and other color spaces mapped consistently.
- Parse GPS coordinates from EXIF metadata and reverse-geocode them into readable state, city, or locality text for location-aware watermarks.
- Support multiple layout styles, including classic EXIF watermarks, centered logo watermarks, blurred backgrounds, rounded corners, shadows, and social-media-friendly margins.
- Keep template files editable so custom text, logos, and styles can be adjusted without changing code.
- Provide a Flask-based local web interface for previewing and processing images.
- Choose runtime watermark images from the root `watermark/` folder, drag them anywhere on the preview image, and export the positioned result.

- 支持通过可复用的 JSON 模板批量生成照片水印。
- 可从 EXIF 信息中渲染相机型号、镜头、焦距、光圈、快门、ISO、拍摄时间和品牌 Logo。
- 在预览转换和最终导出时保留源图 ICC 色彩配置，避免 Display P3、sRGB 等色彩空间映射不一致造成偏色。
- 可从 EXIF GPS 信息中解析经纬度，并反向解析为州、城市或街区等可读地点，用于带地点信息的时间水印。
- 支持多种版式：经典 EXIF 水印、居中 Logo 水印、背景模糊、圆角、阴影和适合社交媒体分享的留白样式。
- 模板文件可直接编辑，方便在不改代码的情况下调整文字、Logo 和视觉样式。
- 提供基于 Flask 的本地网页界面，用于预览和处理图片。
- 支持从项目根目录 `watermark/` 文件夹选择运行时水印，在预览图上拖拽到任意位置，并导出带水印图片。

## Installation / 安装

Requires Python 3.13 or newer.

需要 Python 3.13 或更高版本。

```bash
pip install -r requirements.txt
```

## Usage / 使用

Start the local web app:

启动本地网页应用：

```bash
python app.py
```

Then open the local address printed in the terminal and process images through the web interface.

随后打开终端中显示的本地地址，即可在网页界面中处理图片。

Location reverse-geocoding can be configured in `config/config.ini`. Results are cached locally in `config/geocoding_cache.json` to reduce repeated network lookups.

反向解析位置信息可在 `config/config.ini` 中配置，解析结果会缓存在 `config/geocoding_cache.json`，减少重复网络查询。

### Runtime watermark / 运行时水印

Put PNG, JPG, JPEG or WebP files in `watermark/`. Click an input photo to preview it and check the photos you want to export. Choose a template at the top. Enable “启用图片水印” to add an optional overlay. In “效果”, drag the watermark or select a grid position, adjust its size and opacity, then click “开始导出”. The output tab is read-only. Exports retain the source ICC profile when available.

将 PNG、JPG、JPEG 或 WebP 素材放入 `watermark/`。点击输入照片可预览，勾选要导出的照片，在顶部选择模板。如需叠加图片水印，打开右侧“启用图片水印”，在“效果”视图拖动水印或选择九宫格位置，调整大小和透明度，点击“开始导出”。关闭图片水印时仅应用模板。输出页只读，导出文件保留可用的原图 ICC 色彩配置。

## Templates / 模板

| Template / 模板 | Description / 描述 | Preview / 效果 |
| --- | --- | --- |
| [standard1](./static/standard1.json) | Classic EXIF watermark with camera model, lens, focal length, aperture, shutter speed, ISO, shooting time, and camera brand logo.<br>经典 EXIF 水印，包含相机型号、镜头、焦距、光圈、快门、ISO、拍摄时间和相机品牌 Logo。 | ![standard1](./static/standard1.jpeg) |
| [standard2](./static/standard2.json) | Adds rounded corners, shadows, and margins on top of `standard1`, suitable for social media sharing.<br>在 `standard1` 基础上添加圆角、阴影和留白，适合社交媒体分享。 | ![standard2](./static/standard2.jpeg) |
| [nikon_blur](./static/nikon_blur.json) | Nikon-style watermark with a highlighted red `Z` in the camera model and a blurred background.<br>尼康风格水印，相机型号中的红色 `Z` 高亮，并配合背景模糊效果。 | ![nikon_blur](./static/nikon_blur.jpeg) |
| [blur](./static/blur.json) | Minimal centered layout with camera model and shooting parameters over a blurred background.<br>简洁居中版式，相机型号和参数垂直居中展示，并配合背景模糊效果。 | ![blur](./static/blur.jpeg) |
| [normal1](./static/normal1.json) | Minimal lower-right shooting-parameter watermark.<br>极简风格，在右下角显示拍摄参数，低调不抢眼。 | ![normal1](./static/normal1.jpeg) |
| [normal2](./static/normal2.json) | Folder name plus shooting time with simple orange text.<br>文件夹名称加拍摄时间，橙色文字，简洁实用。 | ![normal2](./static/normal2.jpeg) |
| [center_logo](./static/center_logo.json) | Center logo watermark with customizable text around it.<br>中心 Logo 水印，可自定义四周文字内容。 | ![center_logo](./static/center_logo.jpeg) |

## Release notes / 更新日志

### v2.2.0

- 桌面三栏工作区支持浅色、深色和跟随系统。界面素材随程序打包，可离线加载。
- 文件列表支持搜索、缩略图、全选、反选和取消全选。搜索时批量选择仅作用于匹配项。双击照片放大，按 Esc 退出。
- 顶部选择模板立即保存并应用。通过“设置 → 高级设置”编辑、新建或另存 JSON 模板。
- “效果”和“对比”使用单张照片渲染，预览长边最多 1600 像素，100% 显示当前预览像素。预览只使用已有地点信息和本地缓存。正式导出使用原始分辨率和原有位置查询配置，细节、地点文字与预览可能有差异。
- 九宫格按每张成图的宽高定位。拖动时自动吸附中心和边缘，按住 Alt 取消吸附。选中水印后可用方向键微调，Shift 加大步长，滚轮调整大小。

### v2.1.11 - Windows x64

- “logo居中”恢复原有大小，Logo 高度与底栏一致。
- “标准水印”的底栏和文字按照片宽度缩放，裁切为正方形或竖图时保持比例。
- 输出图片以只读方式预览，不再叠加可拖动水印。切回输入图片可继续调整位置。
- 其余内置模板保持 v2.1.10 的效果。

### v2.1.10 - Windows x64

- 导出完成即恢复操作，可以直接点击“开始下一轮”。保留当前勾选和目录展开状态。
- 输出列表按本轮结果更新，导出后不再重新扫描目录。若在应用外添加或删除了文件，可点击文件列表右上角的刷新按钮。
- 此版沿用 v2.1.9 的模板和图像处理逻辑。

### v2.1.9 - Windows x64

请完整解压到新文件夹，双击 semi-utils.exe 启动。请保留同级的 config、exiftool 和 pyproject.toml。
把照片放入 input，将自定义水印放入 watermark，处理结果会保存到 output。
默认启用 GPS 地点查询。如需离线处理位置数据，可在 config/config.ini 的 [geocoding] 中设置 enabled = False。

- 批处理增加原图保护、重名检测和失败回滚，改进并发导出与进度统计。
- 修复空目录图标、深层目录选择和模板切换、另存为时的状态同步。
- 修正旋转照片尺寸、拍摄参数、GPS 地点回退和模板中特殊字符的处理。
- 改进运行时水印缩放与边界控制，修复透明度、裁剪和补边问题。

### v2.1.8 - 2026-06-28

- Enlarged the image preview area and moved runtime controls into the lower workflow row.
- Made runtime watermark export strictly opt-in: unchecked means no preview overlay and no exported runtime watermark.
- Removed the separate runtime "export watermarked image" action; runtime watermarks now follow the main batch process.
- Improved portrait EXIF watermark sizing to better match mobile-style bottom metadata bars.
- Added width-aware text truncation with `...` to avoid overlapping long address/location strings.
- Preserved output behavior for files outside the configured input folder by exporting them safely by filename.

## Build / 打包

Build scripts and CI workflows are included under `.github/workflows`.

打包脚本和 CI 工作流位于 `.github/workflows` 目录。

## License / 许可证

This project is released under the [PolyForm Noncommercial License 1.0.0](LICENSE).

本项目基于 [PolyForm Noncommercial License 1.0.0](LICENSE) 发布。

Commercial use is prohibited unless you obtain prior written permission from the copyright holder.

未经版权方事先书面许可，禁止将本项目用于商业用途。

Permitted uses include personal study, research, testing, hobby projects, education, and other noncommercial purposes allowed by the license.

许可证允许个人学习、研究、测试、兴趣项目、教育以及其他非商业用途。

### Third-party license / 第三方协议

This project may work with [ExifTool](https://exiftool.org/). ExifTool is distributed under its own [GPL v1 + Artistic License 2.0](https://exiftool.org/#license), and its license terms are not changed by this repository's license.

本项目可能配合 [ExifTool](https://exiftool.org/) 使用。ExifTool 基于其自身的 [GPL v1 + Artistic License 2.0](https://exiftool.org/#license) 发布，本仓库的许可证不会改变 ExifTool 的原始授权条款。

## Attribution / 致谢

This repository is based on the original [`leslievan/semi-utils`](https://github.com/leslievan/semi-utils) project and keeps the original project attribution and license terms. This fork extends it with local workflow fixes plus the runtime draggable watermark feature.

本仓库基于原项目 [`leslievan/semi-utils`](https://github.com/leslievan/semi-utils)，并保留原项目作者署名和许可证条款；本分支在此基础上扩展了本地工作流修复以及运行时可拖拽水印功能。
