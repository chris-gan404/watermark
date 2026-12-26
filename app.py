import json
import math
import os
import subprocess
import sys
import tempfile
import threading
import webbrowser
from functools import partial
from io import BytesIO
from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from jinja2 import Template, TemplateError
from urllib.parse import quote

from flask import render_template, jsonify, request, send_file, Flask, Response, stream_with_context
from PIL import Image, ImageEnhance, ImageOps

from core import BASE_DIR, CONFIG_PATH
from core.configs import load_config, load_project_info
from core.jinja2renders import time_with_location
from core.logger import logger, init_from_config
from core.util import (list_files, log_rt, get_exif, convert_heic_to_jpeg, get_template, get_template_content,
                       list_templates, get_template_path, create_template)
from processor.core import start_process

# Keep relative input/output settings anchored to the source root or the
# packaged executable directory, regardless of how the app was launched.
os.chdir(BASE_DIR)

# 加载配置
config = load_config()
project_info = load_project_info()

# 初始化日志系统（必须在创建 Flask app 之前）
init_from_config(config)

# 创建 Flask app
api = Flask(__name__)
WATERMARK_DIR = BASE_DIR / 'watermark'
WATERMARK_SUFFIXES = {'.png', '.jpg', '.jpeg', '.webp'}
WATERMARK_DIR.mkdir(exist_ok=True)


def _is_supported_watermark(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in WATERMARK_SUFFIXES


def _get_watermark_path(name: str) -> Path:
    watermark_path = (WATERMARK_DIR / name).resolve()
    watermark_path.relative_to(WATERMARK_DIR.resolve())
    if not _is_supported_watermark(watermark_path):
        raise FileNotFoundError(name)
    return watermark_path


def _unique_output_path(path: Path) -> Path:
    if config.getboolean('DEFAULT', 'override_existed') or not path.exists():
        return path

    for index in range(1, 1000):
        candidate = path.with_name(f"{path.stem}_{index}{path.suffix}")
        if not candidate.exists():
            return candidate
    raise RuntimeError(f"Unable to find available output filename for {path.name}")


_output_lock = threading.Lock()
_config_lock = threading.Lock()


def _output_path(source: Path, input_folder: Path, output_folder: Path) -> Path:
    try:
        relative = source.resolve().relative_to(input_folder.resolve())
    except ValueError:
        relative = Path(source.name)
    target = output_folder.resolve() / relative
    if not target.resolve().is_relative_to(output_folder.resolve()):
        raise ValueError("输出路径超出输出文件夹")
    return target


@contextmanager
def _staged_file(target: Path):
    """Keep unfinished files hidden from scans and leave old exports intact on failure."""
    target.parent.mkdir(parents=True, exist_ok=True)
    suffix = '.tmp' if target.suffix.lower() in {'.ini', '.json'} else target.suffix
    with tempfile.NamedTemporaryFile(dir=target.parent, prefix='.', suffix=suffix, delete=False) as f:
        temporary = Path(f.name)
    try:
        yield temporary
    finally:
        temporary.unlink(missing_ok=True)


def _overlay(image: Image.Image, name: str, x: float, y: float, scale: float, opacity: float, anchor=None):
    watermark_path = _get_watermark_path(name)
    base = image.convert("RGBA")
    with Image.open(watermark_path) as watermark_image:
        watermark = ImageOps.exif_transpose(watermark_image).convert("RGBA")

    scale = min(max(float(scale), 0.01), 1.0)
    opacity = min(max(float(opacity), 0.0), 1.0)
    x = min(max(float(x), 0.0), 1.0)
    y = min(max(float(y), 0.0), 1.0)

    factor = min(base.width * scale / watermark.width, base.height / watermark.height)
    watermark_width = max(1, round(watermark.width * factor))
    watermark_height = max(1, round(watermark.height * factor))
    watermark = watermark.resize((watermark_width, watermark_height), Image.Resampling.LANCZOS)

    if opacity < 1:
        alpha = watermark.getchannel("A")
        watermark.putalpha(ImageEnhance.Brightness(alpha).enhance(opacity))

    paste_x = min(max(0, int(base.width * x)), max(0, base.width - watermark.width))
    paste_y = min(max(0, int(base.height * y)), max(0, base.height - watermark.height))
    if anchor is not None:
        # Preserve the chosen anchor for mixed landscape and portrait batches.
        paste_x = (base.width - watermark.width) * (anchor % 3) // 2
        paste_y = (base.height - watermark.height) * (anchor // 3) // 2
    base.alpha_composite(watermark, (paste_x, paste_y))
    return base if 'A' in image.getbands() or 'transparency' in image.info else base.convert('RGB')


def _compose_watermark(image_path: Path, output_path: Path, watermark_name: str, x: float, y: float, scale: float, opacity: float) -> Path:
    with Image.open(image_path) as source_image:
        icc_profile = source_image.info.get("icc_profile")
        base = _overlay(ImageOps.exif_transpose(source_image), watermark_name, x, y, scale, opacity)
    save_image = base.convert("RGB") if output_path.suffix.lower() in {'.jpg', '.jpeg'} else base
    save_image.info.clear()
    save_kwargs = {}
    if output_path.suffix.lower() in {'.jpg', '.jpeg'}:
        save_kwargs["quality"] = config.getint('DEFAULT', 'quality')
        save_kwargs["subsampling"] = config.getint('DEFAULT', 'subsampling')
    if icc_profile:
        save_kwargs["icc_profile"] = icc_profile
    save_image.save(output_path, **save_kwargs)
    return output_path


def _apply_watermark(input_path: str, watermark_name: str, x: float, y: float, scale: float, opacity: float) -> Path:
    source_path = Path(os.path.abspath(input_path))
    input_folder = Path(config.get('DEFAULT', 'input_folder')).resolve()
    output_folder = Path(config.get('DEFAULT', 'output_folder')).resolve()

    output_path = _output_path(source_path, input_folder, output_folder)
    output_path = output_path.with_name(f"{output_path.stem}_watermark{output_path.suffix}")
    if output_path.suffix.lower() in {'.heic', '.heif'}:
        output_path = output_path.with_suffix('.jpg')
    with _staged_file(output_path) as temp:
        _compose_watermark(source_path, temp, watermark_name, x, y, scale, opacity)
        with _output_lock:
            output_path = _unique_output_path(output_path)
            temp.replace(output_path)
    return output_path


def _runtime_watermark_from_request(data: dict) -> dict | None:
    watermark = data.get('watermark')
    if watermark is not None and not isinstance(watermark, dict):
        raise ValueError('Invalid runtime watermark')
    if not watermark or watermark.get('enabled') is not True:
        return None

    watermark_name = watermark.get('name') or watermark.get('watermark_name')
    if not isinstance(watermark_name, str) or not watermark_name:
        raise ValueError('Missing runtime watermark name')

    _get_watermark_path(watermark_name)
    options = {'name': watermark_name}
    anchor = watermark.get('anchor')
    if anchor is not None:
        if type(anchor) is not int or not 0 <= anchor <= 8:
            raise ValueError('水印位置无效')
        options['anchor'] = anchor
    for key, default in (('x', 0.05), ('y', 0.05), ('scale', 0.2), ('opacity', 1)):
        try:
            value = float(watermark.get(key, default))
        except (ValueError, TypeError, OverflowError) as exc:
            raise ValueError(f'水印参数 {key} 无效') from exc
        if not math.isfinite(value):
            raise ValueError(f'水印参数 {key} 无效')
        options[key] = value
    return options


@api.route('/')
def index():
    return render_template('index.html', title='Semi-Utils Pro', version=project_info['project']['version'])


@api.route('/api/v1/config', methods=['GET'])
def get_config():
    with _config_lock:
        settings = config
        template_name = settings.get('render', 'template_name')
        templates = list_templates()
        template = get_template_content(template_name) if template_name in templates else '[]'

    return jsonify({
        'input_folder': settings.get('DEFAULT', 'input_folder'),
        'output_folder': settings.get('DEFAULT', 'output_folder'),
        'override_existed': settings.getboolean('DEFAULT', 'override_existed'),
        'template_name': template_name,
        'template': template,
        'quality': settings.get('DEFAULT', 'quality'),
        'templates': templates,
    })


def _write_settings(settings, path, content):
    with _staged_file(CONFIG_PATH) as temp:
        with temp.open('w', encoding='utf-8') as f:
            settings.write(f)
        if content is None or (path.is_file() and path.read_text(encoding='utf-8') == content):
            temp.replace(CONFIG_PATH)
            return
        previous = path.read_bytes() if path.is_file() else None
        with _staged_file(path) as draft:
            draft.write_text(content, encoding='utf-8')
            draft.replace(path)
            try:
                temp.replace(CONFIG_PATH)
            except OSError:
                if previous is None:
                    path.unlink(missing_ok=True)
                else:
                    draft.write_bytes(previous)
                    draft.replace(path)
                raise


@api.route('/api/v1/config', methods=['POST'])
def save_config():
    global config
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not data:
        return jsonify({'error': 'No data provided'}), 400
    try:
        with _config_lock:
            updated = deepcopy(config)
            for key in ('input_folder', 'output_folder'):
                if key in data:
                    if not isinstance(data[key], str) or not data[key].strip():
                        raise ValueError('输入和输出文件夹不能为空')
                    updated.set('DEFAULT', key, data[key])
            if Path(updated['DEFAULT']['input_folder']).resolve() == Path(updated['DEFAULT']['output_folder']).resolve():
                raise ValueError('输入和输出文件夹不能相同')
            if 'override_existed' in data:
                updated.set('DEFAULT', 'override_existed', str(data['override_existed']))
                updated.getboolean('DEFAULT', 'override_existed')
            if 'quality' in data:
                quality = int(str(data['quality']))
                if not 60 <= quality <= 100:
                    raise ValueError('输出质量应为 60 到 100 之间的整数')
                updated.set('DEFAULT', 'quality', str(quality))
            if 'template_name' in data:
                updated.set('render', 'template_name', data['template_name'])
            name = updated.get('render', 'template_name')
            path = get_template_path(name)
            if 'template' not in data and not path.is_file():
                raise ValueError('模板不存在')
            if 'template' in data or 'template_name' in data:
                content = data['template'] if 'template' in data else get_template_content(name)
                if not isinstance(content, str):
                    raise ValueError('模板内容必须是字符串')
                Template(content)
                steps = json.loads(content)
                if not isinstance(steps, list) or not steps or not all(
                    isinstance(step, dict) and step.get('processor_name') for step in steps
                ):
                    raise ValueError('请选择或填写有效的处理步骤')

            _write_settings(updated, path, data.get('template'))
            config = updated
        return jsonify({'message': 'Config saved successfully'}), 200
    except (TypeError, ValueError, TemplateError) as e:
        return jsonify({'error': str(e)}), 400
    except OSError as e:
        return jsonify({'error': str(e)}), 500


@api.route('/api/v1/file/tree', methods=['GET'])
@log_rt
def list_input_files():
    import time
    start = time.time()
    suffixes = {ext.strip().lower() for ext in config.get('DEFAULT', 'supported_file_suffixes').split(',')}

    input_folder = config.get('DEFAULT', 'input_folder')
    output_folder = config.get('DEFAULT', 'output_folder')

    logger.debug(f"开始扫描文件系统, input={input_folder}, output={output_folder}")

    # 扫描输入文件夹
    t1 = time.time()
    input_children = list_files(input_folder, suffixes, exclude=Path(output_folder).resolve())
    logger.debug(f"输入文件夹扫描完成, 耗时: {time.time() - t1:.2f}s, 文件数: {len(input_children)}")

    # 扫描输出文件夹
    t2 = time.time()
    output_children = list_files(output_folder, suffixes)
    logger.debug(f"输出文件夹扫描完成, 耗时: {time.time() - t2:.2f}s, 文件数: {len(output_children)}")

    logger.debug(f"文件扫描总耗时: {time.time() - start:.2f}s")

    return jsonify({
        'input_files': [{'children': input_children, 'label': 'Root'}],
        'output_files': [{'children': output_children, 'label': 'Root'}],
    })


@api.route('/api/v1/file', methods=['GET'])
def get_file():
    """
    获取文件内容
    GET /api/v1/file?path=xxx
    """
    file_path = request.args.get('path')

    # 参数验证
    if not file_path:
        return jsonify({'error': 'Missing path parameter'}), 400

    # 转为绝对路径
    abs_path = os.path.abspath(file_path)

    # 安全检查：确保路径存在
    if not os.path.exists(abs_path):
        return jsonify({'error': 'File not found'}), 404

    # 确保是文件而不是目录
    if os.path.isdir(abs_path):
        return jsonify({'error': 'Path is a directory, not a file'}), 400

    try:
        # HEIC 文件转换处理
        if Path(abs_path).suffix.lower() in {'.heic', '.heif'}:
            response = send_file(
                convert_heic_to_jpeg(abs_path),
                mimetype='image/jpeg',
                download_name=f"{Path(abs_path).stem}.jpg"
            )
            response.headers['Accept-Ranges'] = 'none'
        else:
            # 其他文件直接返回
            response = send_file(abs_path, as_attachment=False)
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        response.headers['Accept-Ranges'] = 'none'
        return response

    except PermissionError:
        return jsonify({'error': 'Permission denied'}), 403
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def _template_steps(template, source, exif, files):
    return json.loads(template.render(
        exif=exif, filename=source.stem, file_dir=source.absolute().parent.as_posix(),
        file_path=source.as_posix(), files=files,
    ))


def _preview_dimensions(step, ratio):
    # Render Jinja expressions at the original size first. This way fixed pixel
    # margins and relative vw/vh values are both scaled exactly once.
    lengths = {'width', 'height', 'left_margin', 'right_margin', 'top_margin', 'bottom_margin',
               'border_radius', 'blur_radius', 'shadow_radius', 'spacing', 'text_spacing',
               'middle_spacing', 'delimiter_width', 'center_logo_height', 'center_height'}

    def scale(value):
        if isinstance(value, list):
            return [scale(item) for item in value]
        number = int(value)
        return max(1, round(number * ratio)) if number > 0 else round(number * ratio)

    for key, value in step.items():
        if isinstance(value, dict):
            _preview_dimensions(value, ratio)
        elif key in lengths and value is not None:
            step[key] = scale(value)
        elif key in ('offset', 'offsets'):
            step[key] = scale(json.loads(value) if isinstance(value, str) else value)


def _render_preview(source, image, template):
    exif = get_exif(str(source))
    ratio = image.width / int(exif['ImageWidth'])
    # Browsing photos must not trigger a GPS lookup or write intermediate files.
    template.globals['time_with_location'] = partial(time_with_location, cache_only=True)
    steps = _template_steps(template, source, exif, [str(source)])
    exif.update(ImageWidth=image.width, ImageHeight=image.height)
    for step in steps:
        if ratio < 1:
            _preview_dimensions(step, ratio)
        step['save_buffer'] = False
        # Blur templates load the source a second time for the background.
        if step.get('buffer_path') == [source.as_posix()]:
            step.update(buffer=[image.copy()], buffer_loaded=True)
    return start_process(steps, str(source), initial_buffer=[image], exif=exif)


_preview_slots = threading.BoundedSemaphore(2)


@api.get('/api/v1/preview')
def image_preview():
    thumbnail = request.args.get('kind') == 'thumbnail'
    try:
        source = Path(request.args.get('path', '')).resolve()
        with _config_lock:
            settings = config['DEFAULT']
            roots = [Path(settings['input_folder']).resolve()]
            if thumbnail:
                roots.append(Path(settings['output_folder']).resolve())
            suffixes = {s.strip().lower() for s in settings['supported_file_suffixes'].split(',')}
            if (source.suffix.lower() not in suffixes or not any(source.is_relative_to(root) for root in roots)
                    or not source.is_file()):
                return jsonify(error='找不到照片'), 404
            if thumbnail:
                stamp = source.stat()
                etag = f'{stamp.st_mtime_ns}-{stamp.st_size}'
                if request.if_none_match.contains(etag):
                    return Response(status=304)
            else:
                template = get_template(config['render']['template_name'])

        with _preview_slots, Image.open(source) as original:
            size = 144 if thumbnail else 1600
            profile = original.info.get('icc_profile')
            original.thumbnail((size, size), Image.Resampling.LANCZOS)
            image = ImageOps.exif_transpose(original)
            if not thumbnail:
                image = _render_preview(source, image, template)
            image.thumbnail((size, size), Image.Resampling.LANCZOS)
            image = image.convert('RGBA' if not thumbnail and source.suffix.lower() == '.png' else 'RGB')
            image.info.clear()
            result = BytesIO()
            image.save(result, 'PNG' if image.mode == 'RGBA' else 'JPEG', quality=92, icc_profile=profile)
        response = Response(result.getvalue(), mimetype='image/png' if image.mode == 'RGBA' else 'image/jpeg')
        if thumbnail:
            response.set_etag(etag)
            response.headers['Cache-Control'] = 'private, no-cache'
        else:
            response.headers['Cache-Control'] = 'no-store'
        return response
    except Exception as exc:
        logger.warning(f'预览失败: {exc}')
        return jsonify(error=f'无法生成预览: {exc}'), 422


@api.post('/api/v1/open-output')
def open_output():
    # Only open the configured local directory from the local UI.
    if (request.remote_addr not in ('127.0.0.1', '::1') or not request.is_json
            or request.headers.get('Origin') != request.host_url.rstrip('/')):
        return jsonify(error='请在本机打开输出目录'), 403
    try:
        folder = Path(config['DEFAULT']['output_folder']).absolute()
        if str(folder).startswith(('\\\\', '//')) or not folder.is_dir():
            return jsonify(error='本地输出目录不存在，请先导出照片'), 404
        if sys.platform == 'win32':
            os.startfile(folder)
        else:
            subprocess.Popen(['open' if sys.platform == 'darwin' else 'xdg-open', str(folder)])
        return '', 204
    except OSError as exc:
        return jsonify(error=str(exc)), 400


@api.route('/api/v1/watermarks', methods=['GET'])
def list_watermarks():
    watermarks = [
        {
            'name': path.name,
            'url': f"/api/v1/watermark/{quote(path.name)}",
        }
        for path in sorted(WATERMARK_DIR.iterdir(), key=lambda item: item.name.lower())
        if _is_supported_watermark(path)
    ]
    return jsonify({'watermarks': watermarks})


@api.route('/api/v1/watermark/<path:name>', methods=['GET'])
def get_watermark(name):
    try:
        response = send_file(_get_watermark_path(name), as_attachment=False)
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
        return response
    except FileNotFoundError:
        return jsonify({'error': 'Watermark not found'}), 404
    except ValueError:
        return jsonify({'error': 'Invalid watermark path'}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api.route('/api/v1/watermark/export', methods=['POST'])
def export_watermark():
    try:
        data = request.get_json()
        if not data:
            return jsonify({'error': 'No data provided'}), 400

        required_fields = ['image_path', 'watermark_name', 'x', 'y', 'scale']
        missing_fields = [field for field in required_fields if field not in data]
        if missing_fields:
            return jsonify({'error': f"Missing fields: {', '.join(missing_fields)}"}), 400

        output_path = _apply_watermark(
            data['image_path'],
            data['watermark_name'],
            data['x'],
            data['y'],
            data['scale'],
            data.get('opacity', 1),
        )

        return jsonify({
            'message': 'Watermark exported successfully',
            'output_path': str(output_path),
            'output_name': output_path.name,
            'url': f"/api/v1/file?path={quote(str(output_path))}",
        })
    except FileNotFoundError as e:
        return jsonify({'error': f'File not found: {e}'}), 404
    except ValueError:
        return jsonify({'error': 'Invalid watermark path'}), 400
    except Exception as e:
        logger.error(f"Export watermark failed: {e}")
        return jsonify({'error': str(e)}), 500


@api.route('/api/v1/start_process', methods=['POST'])
@log_rt
def handle_process():
    data = request.get_json(silent=True)
    selected = data.get('selectedItems') if isinstance(data, dict) else None
    if not isinstance(selected, list) or not selected or not all(isinstance(p, str) and p.strip() for p in selected):
        return jsonify({'error': '请选择需要处理的图片'}), 400

    try:
        with _config_lock:
            settings = config
            template = get_template(settings.get('render', 'template_name'))
        runtime_watermark = _runtime_watermark_from_request(data)
        input_folder = Path(settings.get('DEFAULT', 'input_folder')).resolve()
        output_folder = Path(settings.get('DEFAULT', 'output_folder')).resolve()
        overwrite = settings.getboolean('DEFAULT', 'override_existed')
        input_files = list(dict.fromkeys(selected))
        sources = {Path(path).resolve() for path in input_files}
        targets = [_output_path(Path(path), input_folder, output_folder) for path in input_files]
        if any(target.resolve() in sources for target in targets):
            raise ValueError('输出路径与原图冲突，请选择其他输出文件夹')
        if len({target.resolve() for target in targets}) != len(targets):
            raise ValueError('多个文件对应同一个输出路径，请分批处理或更改文件名')
    except FileNotFoundError as e:
        return jsonify({'error': f'找不到模板或水印: {e}'}), 404
    except (ValueError, TemplateError, OSError) as e:
        return jsonify({'error': str(e)}), 400

    total_count = len(input_files)

    def process_single_file(input_path, output_path):
        source = Path(input_path)
        if not source.is_file():
            raise FileNotFoundError(f"文件不存在: {input_path}")
        if not overwrite and output_path.exists():
            return 'skipped'

        exif = get_exif(input_path)
        steps = _template_steps(template, source, exif, input_files)
        with _staged_file(output_path) as temp:
            start_process(steps, input_path, output_path=str(temp),
                          exif=exif, export_config=settings,
                          before_export=(lambda image: _overlay(image, **runtime_watermark)) if runtime_watermark else None)
            with _output_lock:
                if not overwrite and output_path.exists():
                    return 'skipped'
                temp.replace(output_path)
        logger.success(f"Generated new image: {output_path}")
        return 'success'

    def generate():
        def sse(event, **values):
            return f"event: {event}\ndata: {json.dumps(values, ensure_ascii=False)}\n\n"

        yield sse('start', total=total_count, message=f'开始处理 {total_count} 个文件...')
        counts = dict(success=0, failure=0, skipped=0)
        labels = {'success': '完成', 'failure': '失败', 'skipped': '跳过'}
        with ThreadPoolExecutor(max_workers=min(4, total_count)) as executor:
            futures = {executor.submit(process_single_file, src, dst): (src, dst)
                       for src, dst in zip(input_files, targets)}
            for processed, future in enumerate(as_completed(futures), 1):
                path, target = futures[future]
                name = Path(path).name
                try:
                    status = future.result()
                    error = None
                except Exception as exc:
                    status = 'failure'
                    error = str(exc)
                    logger.error(f"处理文件失败 {path}: {exc}")
                counts[status] += 1
                # Send only this file's branch so completing a batch needs no directory scan.
                output = []
                if status != 'failure':
                    folder = output_folder
                    for part in target.relative_to(output_folder).parts:
                        folder = folder / part
                        output.append({'label': part, 'value': str(folder)})
                yield sse('progress', total=total_count, processed=processed, **counts,
                          current=name, source=path, status=status, percent=processed * 100 // total_count,
                          error=error, output=output,
                          message=f'{labels[status]}: {name}')

        yield sse('complete', total=total_count, processed=total_count, percent=100, **counts,
                  message=f'处理完成! 成功: {counts["success"]}, 跳过: {counts["skipped"]}, 失败: {counts["failure"]}')

    return Response(
        stream_with_context(generate()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no',
        }
    )


@api.route('/api/v1/template/<template_name>', methods=['GET'])
def get_template_api(template_name):
    """获取指定模板的内容"""
    try:
        content = get_template_content(template_name)
        return jsonify({'template_name': template_name, 'content': content})
    except FileNotFoundError:
        return jsonify({'error': f'Template "{template_name}" not found'}), 404
    except ValueError as e:
        return jsonify({'error': str(e)}), 400


@api.route('/api/v1/template', methods=['POST'])
def create_template_api():
    """创建新模板"""
    try:
        data = request.get_json()
        if not data or 'template_name' not in data:
            return jsonify({'error': 'Missing template_name'}), 400

        if not isinstance(data['template_name'], str):
            raise ValueError('模板名称无效')
        template_name = data['template_name'].strip()
        if not template_name:
            return jsonify({'error': 'template_name cannot be empty'}), 400

        content = data.get('content', '[]')

        if not isinstance(content, str):
            raise ValueError('模板内容必须是字符串')
        Template(content)
        if not isinstance(json.loads(content), list):
            raise ValueError('模板必须是 JSON 数组')
        with _config_lock:
            create_template(template_name, content)
        return jsonify({'message': f'Template "{template_name}" created successfully'}), 201

    except (ValueError, TemplateError) as e:
        return jsonify({'error': str(e)}), 400
    except FileExistsError:
        return jsonify({'error': f'Template already exists'}), 409
    except Exception as e:
        return jsonify({'error': str(e)}), 500


@api.route('/api/v1/templates', methods=['GET'])
def list_templates_api():
    """获取所有可用模板列表"""
    with _config_lock:
        templates = list_templates()
    return jsonify({'templates': templates})


def start_server():
    logger.info('✅ Semi-Utils Pro 启动成功')
    logger.info(f'服务地址: http://{config.get("DEFAULT", "host")}:{config.getint("DEFAULT", "port")}')
    api.run(
        port=config.getint('DEFAULT', 'port'),
        host=config.get('DEFAULT', 'host'),
        debug=config.getboolean('DEFAULT', 'debug'),
    )


def open_browser(delay: int = 0):
    # 等待服务器启动
    import time
    time.sleep(delay)
    # 打开浏览器并访问指定的URL
    webbrowser.open(f"http://{config.get('DEFAULT', 'host')}:{config.get('DEFAULT', 'port')}")


if __name__ == '__main__':
    # 在单独的线程中打开浏览器
    debug = config.getboolean('DEFAULT', 'debug')
    open_browser_later = lambda: open_browser(1)

    if not debug:
        threading.Thread(target=open_browser_later).start()

    start_server()
