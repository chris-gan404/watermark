import json
import io
from concurrent.futures import ThreadPoolExecutor
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageChops

from core.jinja2renders import exif_location
from core import geocoding
from core.configs import load_config
from core.util import get_exif, get_template, convert_heic_to_jpeg
from processor.core import PipelineContext, start_process
from processor.filters import CropFilter


class PipelineTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.enterContext(patch('core.util.EXIFTOOL_PATH', None))

    def test_metadata_fallback_and_preview_follow_rotation(self):
        photo = self.folder / 'photo.jpg'
        exif = Image.Exif()
        exif[274] = 6
        exif[272] = 'Camera'
        exif[36867] = '2025:05:04 12:34:56'
        Image.new('RGB', (80, 60)).save(photo, exif=exif)
        meta = get_exif(photo)
        self.assertEqual((meta['ImageWidth'], meta['ImageHeight']), ('60', '80'))
        self.assertEqual(meta['CameraModelName'], 'Camera')
        self.assertEqual(meta['DateTimeOriginal'], '2025-05-04 12:34:56')
        with Image.open(convert_heic_to_jpeg(photo)) as preview:
            self.assertEqual(preview.size, (60, 80))

    def test_template_escapes_metadata_and_handles_missing_fields(self):
        lens = 'Lens "35" \\ Test\nB'
        meta = dict(LensModel=lens, ApertureValue='2.8', FocalLength='35 mm')
        result = json.loads(get_template('标准水印').render(exif=meta))[0]
        self.assertEqual(result['left_bottom']['text'], lens)
        self.assertIn('35mm f/2.8', result['right_top']['text'])

    @patch('core.jinja2renders.reverse_geocode_state_city', return_value='')
    def test_offline_gps_falls_back_to_text(self, lookup):
        self.assertEqual(exif_location(dict(GPSPosition='10, 20', State='NY', City='New York')), 'NY New York')

    def test_gps_direction_range_and_cache(self):
        self.assertEqual(geocoding.extract_gps_coordinates(dict(GPSPosition='5.2S, 9.1W')), (-5.2, -9.1))
        self.assertIsNone(geocoding.extract_gps_coordinates(dict(GPSPosition='91, 185')))
        settings = load_config()
        settings['geocoding'].update(enabled='True', language='en')
        with patch.object(geocoding, '_cache', {}), patch.object(geocoding, '_last_request_at', 0), \
             patch.object(geocoding, '_CACHE_PATH', self.folder / 'cache.json'), \
             patch.object(geocoding, 'load_config', return_value=settings), \
             patch.object(geocoding, 'urlopen', side_effect=[
                 io.BytesIO(b'{"address":{"city":"City"}}'), io.BytesIO(b'{"address":{"city":"Ville"}}')
             ]) as lookup:
            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(lambda _: geocoding.reverse_geocode_state_city(1, 2), range(4)))
            self.assertEqual(results, ['City'] * 4)
            self.assertEqual(lookup.call_count, 1)
            settings['geocoding']['language'] = 'fr'
            geocoding._last_request_at = 0
            self.assertEqual(geocoding.reverse_geocode_state_city(1, 2), 'Ville')

    def test_heic_preview_and_export(self):
        source = self.folder / 'image.heic'
        output = self.folder / 'out.heic'
        Image.new('RGB', (200, 140), 'red').save(source)
        with Image.open(convert_heic_to_jpeg(source)) as jpeg:
            self.assertEqual((jpeg.format, jpeg.size), ('JPEG', (200, 140)))
        start_process([dict(processor_name='resize', width=100)], str(source), str(output))
        with Image.open(output) as result:
            self.assertEqual((result.format, result.size), ('HEIF', (100, 70)))

    def test_centered_logo_fills_original_footer(self):
        Image.new('RGB', (100, 100), 'red').save(self.folder / 'nikon.png')
        for width, height, footer in [(1500, 1000, 120), (1000, 1500, 112)]:
            with self.subTest(width=width), patch('core.jinja2renders.logos_dir', self.folder):
                exif = dict(ImageWidth=width, ImageHeight=height, Make='NIKON')
                recipe = json.loads(get_template('logo居中').render(exif=exif))
                result = start_process(recipe, initial_buffer=[Image.new('RGB', (width, height))])
                self.assertEqual(result.height - height, footer)
                x = (result.width - footer) // 2
                self.assertEqual(ImageChops.subtract(result.getchannel('R'), result.getchannel('G')).getbbox(),
                                 (x, height, x + footer, height + footer))

    def test_standard_watermark_scales_with_cropped_width(self):
        Image.new('RGB', (100, 100), 'red').save(self.folder / 'nikon.png')
        source = Image.new('RGB', (1500, 1500), 'gray')
        footers = {}
        for width, height in [(1500, 1000), (1000, 1000), (900, 1000), (1000, 1500), (1500, 600), (750, 500)]:
            with self.subTest(size=(width, height)), patch('core.jinja2renders.logos_dir', self.folder):
                exif = dict(ImageWidth=width, ImageHeight=height, Make='NIKON', CameraModelName='NIKON Z6_3',
                            LensModel='35mm', FNumber='2.8', ISO='100', ShutterSpeed='1/250')
                recipe = json.loads(get_template('标准水印').render(exif=exif))
                photo = source.crop((0, 0, width, height))
                result = start_process(recipe, initial_buffer=[photo])
                bar = result.crop((0, height, width, result.height)).convert('RGB')
                self.assertEqual(bar.height, int(width * 0.08))
                left, top, right, bottom = ImageChops.subtract(bar.getchannel('R'), bar.getchannel('G')).getbbox()
                self.assertEqual(right - left, bottom - top)
                self.assertAlmostEqual(right - left, width * 82 / 1500, delta=1.5)
                if width in footers:
                    self.assertIsNone(ImageChops.difference(bar, footers[width]).getbbox())
                footers[width] = bar

    def test_all_bundled_templates_on_non_exif_photo(self):
        photo = self.folder / 'photo.png'
        Image.new('RGB', (320, 240), 'blue').save(photo)
        meta = get_exif(photo)
        # Only execute the bundled recipes, never a user's custom templates.
        for name in ('标准时间加地点', '标准水印', '标准水印2', '背景模糊', '尼康专用背景模糊',
                     '文件夹名+右下角参数', '右下角参数', 'logo居中'):
            with self.subTest(name=name):
                rendered = get_template(name).render(exif=meta, file_path=photo.as_posix(),
                                                     file_dir=self.folder.as_posix(), filename='photo')
                result = start_process(json.loads(rendered), input_path=str(photo))
                if '模糊' in name:
                    self.assertEqual(result.size, (432, 324))
                else:
                    self.assertGreaterEqual(result.width, 320)

    def test_reused_pipeline_does_not_retain_old_source(self):
        steps = [dict(processor_name='resize', width=5)]
        for color in ('blue', 'red'):
            photo = self.folder / f'{color}.png'
            image = Image.new('RGB', (10, 5), color)
            image.save(photo)
            self.assertEqual(start_process(steps, str(photo)).getpixel((0, 0)), image.getpixel((0, 0)))
        self.assertEqual(steps, [dict(processor_name='resize', width=5)])

    def test_save_buffer_tracks_every_image_and_handles_empty(self):
        for count in (2, 0):
            ctx = PipelineContext(dict(output=str(self.folder), buffer=[Image.new('RGB', (2, 2))] * count))
            ctx.save_buffer('test', True)
            self.assertEqual(len(ctx['buffer_path']), count)
            self.assertTrue(all(Path(p).is_file() for p in ctx['buffer_path']))

    def test_ratio_padding_handles_odd_pixels_and_near_matches(self):
        for size, expected in [((7, 4), (7, 7)), ((4, 7), (7, 7)), ((505, 502), (505, 502))]:
            image = Image.new('RGB', size)
            result = start_process([dict(processor_name='margin_with_ratio', ratio='1:1')], initial_buffer=[image])
            self.assertEqual(result.size, expected)

    def test_crop_uses_each_images_own_default_dimensions(self):
        images = [Image.new('RGB', size) for size in ((5, 3), (8, 9))]
        context = PipelineContext(dict(buffer=images, offset=[0, 0]))
        CropFilter().process(context)
        self.assertEqual([img.size for img in context.get_buffer()], [(5, 3), (8, 9)])

    def test_explicit_merge_starts_a_new_group(self):
        steps = [dict(processor_name='concat', select=[0], spacing=0),
                 dict(processor_name='solid_color', width=2, height=2, color=[0, 0, 255]),
                 dict(processor_name='concat', spacing=0)]
        result = start_process(steps, initial_buffer=[Image.new('RGB', (5, 2))])
        self.assertEqual(result.size, (7, 2))

    def test_alpha_survives_rounding_merging_and_png_export(self):
        image = Image.new('RGBA', (10, 10), (255, 0, 0, 128))
        path = self.folder / 'merged.png'
        steps = [dict(processor_name='rounded_corner', border_radius=3),
                 dict(processor_name='alignment', select=[1], offsets=[[0, 0]]),
                 dict(processor_name='concat', select='[2]')]
        start_process(steps, initial_buffer=[image], output_path=path)
        with Image.open(path) as result:
            self.assertEqual(result.getpixel((5, 5)), (255, 0, 0, 128))
            self.assertEqual(result.getpixel((0, 0))[3], 0)

    def test_invisible_shadow_and_narrow_resize(self):
        image = Image.new('RGB', (1, 100), 'red')
        result = start_process([dict(processor_name='resize', height=5),
                                dict(processor_name='shadow', shadow_radius=2, shadow_color='#00000000')],
                               initial_buffer=[image])
        self.assertEqual(result.getbbox(), (4, 4, 5, 9))
