# Semi-Utils Pro · 照片水印

Semi-Utils 从照片的 EXIF 里读取相机、镜头和拍摄参数，按你选的版式批量加水印。你也可以把自己的签名放到照片上，拖到合适的位置，再整批导出。

[下载 Windows 版](https://github.com/chris-gan404/watermark/releases/latest) · [查看模板](#内置模板) · [从源码运行](#从源码运行)

<details>
<summary>English quick start</summary>

Semi-Utils runs locally in your browser. It reads EXIF data to add camera settings, a brand logo or a timestamp to your photos. You can also drag a signature or another image onto the preview.

Extract the entire [Windows x64 release](https://github.com/chris-gan404/watermark/releases/latest) and launch `semi-utils.exe`. To run from source with Python 3.13+, run `python -m pip install -r requirements.txt` and then `python app.py`. The default address is [http://localhost:15050](http://localhost:15050).

1. Put JPEG, PNG or HEIC photos in `input/`. Click a photo to preview it and **check** the photos you want to export.
2. Choose a template under **模板**. For an optional overlay, put a PNG, JPEG or WebP file in `watermark/`, enable **启用图片水印** and position it in **效果**.
3. Click **开始导出** to save the results in `output/`. By default, existing files at the same output paths are overwritten.

The default template can send GPS coordinates to OpenStreetMap's Nominatim service during export. To disable online lookups, set `enabled = False` under `[geocoding]` in `config/config.ini`. Choose **标准水印** to omit location text altogether.

</details>

## 第一次导出

Windows x64 用户完整解压下载的 ZIP，双击 `semi-utils.exe`。请保留同目录下的 `config/`、`exiftool/` 和 `pyproject.toml`。启动后浏览器会自动打开，默认地址是 [http://localhost:15050](http://localhost:15050)。

首次导出前，请留意这两项设置。

- **覆盖已有文件** 默认开启。想保留上一次的成片，可以换一个输出文件夹，或在 **设置** 里取消勾选。取消后，程序会跳过已有的同名文件。
- **地点查询** 默认开启。使用默认模板导出时，程序可能会把照片的 GPS 坐标发给 OpenStreetMap 的 Nominatim 服务。不想在照片上显示地点，可以选「标准水印」。也可以[关闭联网查询](#拍摄地点与隐私)。

1. 把 JPG、JPEG、PNG 或 HEIC 照片放进 `input/`，点文件列表右上角的刷新按钮。也可以在 **设置** 里填入已有的相册路径。
2. 在 **输入** 页点一张照片，打开顶部的 **模板**，选好版式后切到 **效果**。想看看加水印前后的区别，可以在 **对比** 里左右拖动分界线。
3. **勾选要导出的照片**。单击照片只会预览。搜索文件名后，点 **全选** 只会选中匹配的照片。
4. 在底部确认 **输出质量**，点 **开始导出**。在 **输出** 页查看成片，或点 **打开输出目录**。默认保留原来的子目录结构，例如 `input/京都/DSC_0012.jpg` 会导出到 `output/京都/DSC_0012.jpg`。

「效果」和「对比」的预览图长边最多 1600 像素。点 **100%** 看到的是预览图的实际大小。导出时会从原图重新渲染。

## 内置模板

点模板名可以查看程序实际读取的 JSON。网页会记住上次选的模板。

| [标准水印](./config/templates/标准水印.json) | [标准水印2](./config/templates/标准水印2.json) |
| --- | --- |
| <img src="./static/standard1.jpeg" width="440" alt="标准水印，照片下方是白色参数栏"> | <img src="./static/standard2.jpeg" width="440" alt="标准水印2，照片周围有白边、圆角和阴影"> |
| 白色底栏左边是机身和镜头，右边是品牌 Logo、拍摄参数和时间。 | 保留底栏，给照片加上圆角、阴影和白边。 |

| [标准时间加地点](./config/templates/标准时间加地点.json)（默认） | [logo居中](./config/templates/logo居中.json) |
| --- | --- |
| <img src="./static/standard1.jpeg" width="440" alt="标准时间加地点的底栏布局，借用标准水印示例，图中未显示地名"> | <img src="./static/center_logo.jpeg" width="440" alt="logo居中，品牌 Logo 位于白色底栏正中"> |
| 拍摄时间后会加上地名。示例图与「标准水印」共用，展示的是没有地名时的布局。 | 相机品牌 Logo 放在白色底栏正中，两侧默认留空。 |

| [背景模糊](./config/templates/背景模糊.json) | [尼康专用背景模糊](./config/templates/尼康专用背景模糊.json) |
| --- | --- |
| <img src="./static/blur.jpeg" width="440" alt="背景模糊，机型和拍摄参数居中显示在照片下方"> | <img src="./static/nikon_blur.jpeg" width="440" alt="尼康专用背景模糊，机型中的 Z 用红色标出"> |
| 用原图的模糊副本铺满背景，照片下方用两行居中的白字显示机型和拍摄参数。 | 机型中的 Z 用红色标出，适合尼康 Z 系列。 |

| [右下角参数](./config/templates/右下角参数.json) | [文件夹名+右下角参数](./config/templates/文件夹名+右下角参数.json) |
| --- | --- |
| <img src="./static/normal1.jpeg" width="440" alt="右下角参数，白色拍摄参数直接叠在照片上"> | <img src="./static/normal2.jpeg" width="440" alt="文件夹名和时间以橙色显示在照片右下角"> |
| 右下角的白字依次是焦距、光圈、快门和 ISO。 | 右下角的橙色文字是照片所在的文件夹名和时间，例如 `京都  2026-01-10 15:56`。 |

「尼康专用背景模糊」里的红色 Z 使用 `SpecialAlphabets P04 Regular.otf`。仓库没有附带这款字体，程序找不到它时会用默认字体，字形可能与示例不同。

## 加自己的签名

把签名图片放进 `watermark/`，支持 PNG、JPG、JPEG 和 WebP。手写签名建议用透明背景的 PNG，避免遮住照片。

在 **输入** 页点一张照片，打开右侧的 **启用图片水印**，选择签名。列表里找不到刚放进去的文件时，点水印面板右上角的刷新按钮。

在 **效果** 里拖动签名，调整大小和透明度。关闭图片水印后，导出时只应用所选模板。

- 横图和竖图一起导出时，用九宫格选位置，程序会按每张成片的尺寸分别定位。
- 拖动时会自动吸附到边缘或中心，按住 `Alt` 可暂时取消吸附。选中签名后，用方向键微调，按住 `Shift` 加大步长，滚轮调整大小。

## 自定义模板

在 **设置 → 高级设置 · JSON 模板** 里，可以新建模板，也可以选一份现有模板，点 **另存为** 后再改。改完点 **保存配置** 就能启用。

例如，想把「标准水印」左下角的镜头型号换成自己的署名，只需把副本里 `left_bottom` 的 `text` 改成 `"Photo by Lin"`。模板文件在 [config/templates/](./config/templates/)，字体在 [config/fonts/](./config/fonts/)，自动匹配的品牌 Logo 在 [config/logos/](./config/logos/)。

## 拍摄地点与隐私

「标准时间加地点」在预览时只读取照片里已有的地点和本地缓存。正式导出时，如果需要根据 GPS 坐标查询地名，程序才会联网。所以即使预览里只有时间，导出后时间旁边也可能多出地名。

要关闭联网查询，在 [config/config.ini](./config/config.ini) 的 `[geocoding]` 段将 `enabled` 改为 `False`。已有查询结果保存在本机的 `config/geocoding_cache.json`。关闭查询后，照片本身记录的地名仍可能显示。

批量导出会保留原图可用的 ICC 色彩配置，不复制原始 EXIF、XMP 和 IPTC 元数据。**印在画面里的地名仍然可见**，分享前可以在 **输出** 页检查。

## 从源码运行

需要 Python 3.13 或更高版本。在项目根目录运行以下命令。

```bash
python -m pip install -r requirements.txt
python app.py
```

没有安装 [ExifTool](https://exiftool.org/) 也能读取基本拍摄信息。需要读取更多字段时，可把 `exiftool` 加到系统的 `PATH`，或放在项目的 `exiftool/` 目录下（Windows 用 `exiftool.exe`，其他系统用 `exiftool`）。

打包流程见 GitHub Actions 的 [Windows 工作流](./.github/workflows/build_win_pkg.yml) 和 [macOS 工作流](./.github/workflows/build_macos_pkg.yml)。

## 更新记录

### v2.2.0

- 新增三栏工作区，支持浅色、深色和跟随系统。文件列表可切换缩略图和列表，双击照片放大，按 `Esc` 退出。
- 顶部可直接切换模板。新增「效果」和「对比」视图，可拖动分界线查看原图和成片的差别。
- 图片水印支持九宫格定位、边缘和中心吸附、键盘微调及滚轮缩放。

<details>
<summary>v2.1.8 至 v2.1.11</summary>

- **v2.1.11** 恢复「logo居中」的 Logo 高度，按照片宽度缩放「标准水印」的底栏和文字。输出页改为只读预览。
- **v2.1.10** 导出后可直接开始下一轮，保留勾选和目录展开状态。输出列表按本轮结果更新。
- **v2.1.9** 增加原图保护、重名检测和失败回滚。修复目录选择、模板切换、照片旋转、地点回退和水印边界等问题。
- **v2.1.8** 将可选的图片水印并入批量导出，调整竖图底栏和长地名的显示，修正输入目录外照片的导出路径。

</details>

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
