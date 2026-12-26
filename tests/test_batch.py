import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from core.configs import load_config

with patch('core.logger.init_from_config'):
    import app


class BatchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.source = root / 'in'
        self.destination = root / 'out'
        self.source.mkdir()
        self.destination.mkdir()
        self.ini = root / 'config.ini'
        settings = load_config()
        settings['DEFAULT'].update(input_folder=str(self.source), output_folder=str(self.destination),
                                   override_existed='True')
        settings['render']['template_name'] = 'fixture'
        self.template = root / 'fixture.json'
        self.template.write_text('[{"processor_name":"resize","width":32}]', encoding='utf-8')
        self.enterContext(patch.multiple(app, config=settings, CONFIG_PATH=self.ini, WATERMARK_DIR=root))
        self.enterContext(patch('core.util.templates_dir', root))
        self.enterContext(patch('core.util.EXIFTOOL_PATH', None))
        self.client = app.api.test_client()

    def photo(self, name):
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.new('RGB', (64, 40), 'blue').save(path)
        return path

    def run_batch(self, paths, **kwargs):
        response = self.client.post('/api/v1/start_process',
                                    json=dict(selectedItems=list(map(str, paths)), **kwargs))
        self.assertEqual(response.status_code, 200)
        return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines()
                if line.startswith('data: ')]

    def test_external_source_stays_intact(self):
        path = self.photo('../outside.png').resolve()
        original = path.read_bytes()
        self.assertEqual(self.run_batch([path])[-1]['success'], 1)
        self.assertEqual(path.read_bytes(), original)
        with Image.open(self.destination / path.name) as result:
            self.assertEqual(result.size, (32, 20))

    def test_empty_invalid_and_conflicting_selections_are_rejected(self):
        photo = self.photo('a.png')
        external = self.photo('../a.png').resolve()
        for selected in [None, [], 'a.png', [''], [None], [str(photo), str(external)]]:
            response = self.client.post('/api/v1/start_process', json={'selectedItems': selected})
            self.assertEqual(response.status_code, 400)
        app.config['DEFAULT']['output_folder'] = str(self.source)
        original = photo.read_bytes()
        response = self.client.post('/api/v1/start_process', json={'selectedItems': [str(photo)]})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(photo.read_bytes(), original)

    def test_parallel_nested_outputs_and_progress(self):
        inputs = [self.photo(f'a/b/c/d/{i}.png') for i in range(5)]
        app.config['DEFAULT']['override_existed'] = 'False'
        old = self.destination / 'existing.png'
        old.write_bytes(b'keep')
        events = self.run_batch([*inputs, inputs[0], self.photo('existing.png'), self.source / 'missing.png'])
        self.assertEqual([e['processed'] for e in events[1:-1]], list(range(1, 8)))
        for event in events[1:]:
            self.assertEqual(event['processed'], event['success'] + event['failure'] + event['skipped'])
        self.assertEqual([events[-1][key] for key in ('success', 'failure', 'skipped')], [5, 1, 1])
        self.assertEqual(old.read_bytes(), b'keep')
        self.assertEqual(len(list((self.destination / 'a/b/c/d').glob('*.png'))), 5)
        branches = [event['output'] for event in events[1:-1]]
        self.assertEqual(branches.count([]), 1)
        self.assertIn(['a', 'b', 'c', 'd', '0.png'], [[node['label'] for node in b] for b in branches])
        self.assertIn(str(old), [branch[-1]['value'] for branch in branches if branch])

    def test_two_batches_publish_outputs_without_scanning(self):
        files = [self.photo('one.png'), self.photo('nested/two.png')]
        with patch('app.list_files', side_effect=AssertionError('unexpected directory scan')):
            for _ in range(2):
                events = self.run_batch(files)
                self.assertEqual(events[-1]['success'], 2)
                self.assertEqual({event['output'][-1]['value'] for event in events[1:-1]},
                                 {str(self.destination / source.relative_to(self.source)) for source in files})

    def test_failed_watermark_does_not_publish_partial_output(self):
        (app.WATERMARK_DIR / 'bad.png').write_bytes(b'broken')
        output = self.destination / 'a.jpg'
        output.write_bytes(b'previous')
        result = self.run_batch([self.photo('a.jpg')], watermark={'enabled': True, 'name': 'bad.png'})
        self.assertEqual(result[-1]['failure'], 1)
        self.assertEqual(output.read_bytes(), b'previous')
        self.assertEqual(list(self.destination.iterdir()), [output])

    def test_runtime_watermark_opt_in_and_bounds(self):
        path = self.photo('a.png')
        Image.new('RGBA', (10, 40), 'red').save(app.WATERMARK_DIR / 'mark.png')
        for enabled in (False, True):
            watermark = dict(enabled=enabled, name='mark.png', scale=1, x=1, y=1)
            self.assertEqual(self.run_batch([path], watermark=watermark)[-1]['success'], 1)
            with Image.open(self.destination / path.name) as image:
                self.assertEqual(image.getpixel((31, 19)), (255, 0, 0) if enabled else (0, 0, 255))
                self.assertEqual(image.getpixel((26, 0)), (0, 0, 255))

    def test_anchor_uses_each_final_image_size(self):
        landscape = self.photo('landscape.png')
        portrait = self.source / 'portrait.png'
        Image.new('RGB', (40, 64), 'blue').save(portrait)
        Image.new('RGBA', (10, 10), 'red').save(app.WATERMARK_DIR / 'mark.png')
        mark = dict(enabled=True, name='mark.png', anchor=8, scale=0.25)
        events = self.run_batch([landscape, portrait], watermark=mark)
        self.assertEqual({event['source'] for event in events[1:-1]}, {str(landscape), str(portrait)})
        for photo in (portrait, landscape):
            with Image.open(self.destination / photo.name) as result:
                self.assertEqual(result.getpixel((31, result.height - 1)), (255, 0, 0))
                self.assertEqual(result.getpixel((31, result.height - 9)), (0, 0, 255))
        for invalid in (True, -1, 4.5, '8', 9):
            response = self.client.post('/api/v1/start_process', json={
                'selectedItems': [str(landscape)], 'watermark': dict(mark, anchor=invalid)})
            self.assertEqual(response.status_code, 400)

    def test_preview_is_bounded_and_does_not_export_or_geocode(self):
        path = self.source / 'original.png'
        Image.new('RGB', (3200, 1600), 'blue').save(path, icc_profile=b'profile')
        self.template.write_text(json.dumps([{
            'processor_name': 'margin', 'left_margin': 200, 'right_margin': '{{vw(10)}}',
            'save_buffer': True, 'output': str(self.destination), 'caption': '{{time_with_location(exif)}}'
        }]), encoding='utf-8')
        metadata = dict(ImageWidth='3200', ImageHeight='1600', GPSLatitude='27', GPSLongitude='153')
        with patch('app.get_exif', return_value=metadata), patch('core.geocoding._cache', {}), \
                patch('core.geocoding.urlopen') as network:
            response = self.client.get('/api/v1/preview', query_string={'path': str(path)})
            network.assert_not_called()
        self.assertEqual(response.status_code, 200)
        with Image.open(BytesIO(response.data)) as preview:
            self.assertEqual(preview.width, 1600)
            self.assertAlmostEqual(preview.height, 1600 * 1600 / 3720, delta=1)
            self.assertEqual(preview.info.get('icc_profile'), b'profile')
        self.assertEqual(list(self.destination.iterdir()), [])
        with Image.open(path) as original:
            self.assertEqual(original.size, (3200, 1600))

    def test_thumbnail_rotates_and_only_reads_configured_directories(self):
        output = self.destination / 'rotated.jpg'
        metadata = Image.Exif()
        metadata[274] = 6
        Image.new('RGB', (480, 320), 'blue').save(output, exif=metadata)
        params = {'path': str(output), 'kind': 'thumbnail'}
        response = self.client.get('/api/v1/preview', query_string=params)
        with Image.open(BytesIO(response.data)) as thumb:
            self.assertEqual(thumb.size, (96, 144))
            self.assertFalse(thumb.getexif())
        cached = self.client.get('/api/v1/preview', query_string=params,
                                 headers={'If-None-Match': response.headers['ETag']})
        self.assertEqual(cached.status_code, 304)
        for query in ({'path': str(output)}, dict(params, path=str(self.photo('../outside.png')))):
            self.assertEqual(self.client.get('/api/v1/preview', query_string=query).status_code, 404)

    def test_open_output_only_opens_local_configured_folder(self):
        with patch('app.sys.platform', 'win32'), patch('app.os.startfile', create=True) as launch:
            for origin in ('https://example.org', ''):
                response = self.client.post('/api/v1/open-output', json={}, headers={'Origin': origin})
                self.assertEqual(response.status_code, 403)
            launch.assert_not_called()
            response = self.client.post('/api/v1/open-output', json={'path': str(self.source)},
                                        headers={'Origin': 'http://localhost'})
            self.assertEqual(response.status_code, 204)
            launch.assert_called_once_with(self.destination)

    def test_offline_studio_assets(self):
        page = self.client.get('/').get_data(as_text=True)
        self.assertNotIn('https://', page)
        for name in ('studio.css', 'studio.js', 'settings.js', 'viewer.js', 'icons.svg'):
            with self.client.get('/static/ui/' + name) as response:
                self.assertEqual(response.status_code, 200)
                if name.endswith('.js'):
                    self.assertIn('javascript', response.mimetype)

    def test_template_and_config_validation_preserves_previous_settings(self):
        before = self.template.read_bytes()
        for data in [{'template': '[]'}, {'template': '[{"processor_name":"{{"}]'},
                     {'template_name': '../other'}, {'quality': 101}, {'input_folder': ''}]:
            response = self.client.post('/api/v1/config', json=data)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(self.template.read_bytes(), before)
            self.assertFalse(self.ini.exists())
            self.assertEqual(app.config['render']['template_name'], 'fixture')
        data = {'quality': 95, 'output_folder': '100% photos'}
        self.assertEqual(self.client.post('/api/v1/config', json=data).status_code, 200)
        self.assertEqual(app.config.getint('DEFAULT', 'quality'), 95)
        self.assertIn('100% photos', self.ini.read_text(encoding='utf-8'))

    def test_template_creation_never_replaces_existing_file(self):
        before = self.template.read_bytes()
        for name, status in [('fixture', 409), ('../copy', 400), ('copy #1', 201)]:
            response = self.client.post('/api/v1/template', json={'template_name': name})
            self.assertEqual(response.status_code, status)
        self.assertEqual(self.template.read_bytes(), before)

    def test_config_write_failure_restores_template(self):
        original = self.template.read_bytes()
        self.ini.mkdir()  # Cannot replace a directory with the generated INI file.
        response = self.client.post('/api/v1/config', json={
            'template': '[{"processor_name":"blur"}]', 'quality': 76,
        })
        self.assertEqual(response.status_code, 500)
        self.assertEqual(self.template.read_bytes(), original)
        self.assertEqual(app.config['DEFAULT']['quality'], load_config()['DEFAULT']['quality'])

    def test_nested_output_is_excluded_from_inputs(self):
        self.photo('in.jpg')
        output = self.photo('output/out.jpg')
        app.config['DEFAULT']['output_folder'] = str(output.parent)
        tree = self.client.get('/api/v1/file/tree').get_json()
        self.assertEqual([c['label'] for c in tree['input_files'][0]['children']], ['in.jpg'])
        self.assertEqual([c['label'] for c in tree['output_files'][0]['children']], ['out.jpg'])

    def test_missing_active_template_can_be_recovered(self):
        app.config['render']['template_name'] = 'missing'
        settings = self.client.get('/api/v1/config').get_json()
        self.assertEqual(settings['template'], '[]')
        self.assertIn('fixture', settings['templates'])
        response = self.client.post('/api/v1/config', json={'template_name': 'fixture'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(app.config['render']['template_name'], 'fixture')

    def test_bad_watermark_options_fail_before_starting_workers(self):
        path = self.photo('a.png')
        Image.new('RGBA', (10, 10)).save(app.WATERMARK_DIR / 'mark.png')
        for value in (None, 'nan', 'inf', []):
            response = self.client.post('/api/v1/start_process', json={
                'selectedItems': [str(path)], 'watermark': dict(enabled=True, name='mark.png', scale=value)
            })
            self.assertEqual(response.status_code, 400)
        self.assertFalse(any(self.destination.iterdir()))

    def test_export_url_handles_special_characters(self):
        path = self.photo('a #1&2.png')
        Image.new('RGBA', (10, 10), 'red').save(app.WATERMARK_DIR / 'mark.png')
        response = self.client.post('/api/v1/watermark/export', json={
            'image_path': str(path), 'watermark_name': 'mark.png', 'x': 0, 'y': 0, 'scale': 0.2,
        })
        self.assertEqual(response.status_code, 200)
        with self.client.get(response.get_json()['url']) as preview:
            self.assertEqual(preview.status_code, 200)
            self.assertEqual(preview.mimetype, 'image/png')
