"""Offline regression tests for the PSD generator's CLI output handling."""
import base64
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / 'psd_layer_generator.py'
PNG = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
    '/x8AAwMCAO+jf2sAAAAASUVORK5CYII='
)
PSD_STUB = """
import os
from pathlib import Path

class Image:
    def save(self, output, format=None):
        data = bytes.fromhex(os.environ['TEST_PNG'])
        if isinstance(output, str):
            Path(output).write_bytes(data)
        else:
            assert format == 'PNG'
            output.write(data)

class PSDImage:
    @staticmethod
    def open(_):
        return PSDImage()

    def composite(self, force=False):
        target = os.environ.get('TEST_LATE_COLLISION')
        if target:
            Path(target).write_bytes(b'created after preflight')
        return Image()
"""


class GeneratorOutputTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.output = self.root / 'out'
        self.output.mkdir()
        traits = self.root / 'traits.json'
        traits.write_text('[{"id": 0}, {"id": 1}]', encoding='utf-8')
        module = self.root / 'psd_tools'
        (module / 'psd').mkdir(parents=True)
        (module / '__init__.py').write_text(PSD_STUB, encoding='utf-8')
        (module / 'psd' / 'image_resources.py').write_text(
            'LayerGroupEnabledIDs = None\n', encoding='utf-8'
        )

    def run_cli(self, *args, **extra_environment):
        return subprocess.run(
            [sys.executable, str(SCRIPT), '-p', 'mock.psd', '-o', str(self.output),
             '-t', str(self.root / 'traits.json'), *args],
            env={**os.environ, 'PYTHONPATH': str(self.root), 'TEST_PNG': PNG.hex(),
                 **extra_environment},
            capture_output=True, text=True, check=False,
        )

    def test_invalid_offsets_fail_before_creating_output(self):
        for offset in ('-1', 'not-a-number'):
            with self.subTest(offset=offset):
                self.output = self.root / f'out-{offset}'
                result = self.run_cli('-n', offset)
                self.assertEqual(result.returncode, 2)
                self.assertIn('Expected a non-negative integer for -n.', result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse(self.output.exists())

    def test_invalid_later_trait_entry_fails_before_first_write(self):
        (self.root / 'traits.json').write_text('[{"id": 0}, null]', encoding='utf-8')
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn('entry at index 1 must be a JSON object', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('Starting to create image', result.stdout)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_malformed_or_wrong_top_level_json_does_not_create_directory(self):
        self.output = self.root / 'not-created'
        for data, message in (
            (b'[\n}', 'malformed JSON at line 2, column 1'),
            (b'{"id": 0}', 'expected a JSON array'),
            (b'[\xff]', 'could not decode'),
        ):
            with self.subTest(data=data):
                (self.root / 'traits.json').write_bytes(data)
                result = self.run_cli()
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse(self.output.exists())

    def test_missing_traits_file_is_reported_without_creating_output(self):
        self.output = self.root / 'not-created'
        (self.root / 'traits.json').unlink()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn('could not read the file', result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse(self.output.exists())

    def test_offset_only_validates_selected_entries(self):
        (self.root / 'traits.json').write_text('[null, {"id": 1}]', encoding='utf-8-sig')
        result = self.run_cli('-n', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse((self.output / '0.png').exists())
        self.assertEqual((self.output / '1.png').read_bytes(), PNG)

    def test_existing_later_image_blocks_batch_before_first_write(self):
        second = self.output / '1.png'
        second.write_bytes(b'keep this image')
        result = self.run_cli()
        self.assertEqual(result.returncode, 1)
        self.assertIn('Output already exists:', result.stderr)
        self.assertIn('1.png', result.stderr)
        self.assertFalse((self.output / '0.png').exists())
        self.assertEqual(second.read_bytes(), b'keep this image')

    def test_offset_leaves_earlier_image_alone(self):
        first = self.output / '0.png'
        first.write_bytes(b'earlier image')
        result = self.run_cli('-n', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(first.read_bytes(), b'earlier image')
        self.assertEqual((self.output / '1.png').read_bytes(), PNG)

    def test_collision_during_render_is_not_overwritten(self):
        first = self.output / '0.png'
        result = self.run_cli(TEST_LATE_COLLISION=str(first))
        self.assertEqual(result.returncode, 1)
        self.assertIn('0.png', result.stderr)
        self.assertEqual(first.read_bytes(), b'created after preflight')
        self.assertFalse((self.output / '1.png').exists())

    def test_fresh_output_keeps_numbering_and_png_bytes(self):
        result = self.run_cli()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.output / '0.png').read_bytes(), PNG)
        self.assertEqual((self.output / '1.png').read_bytes(), PNG)


if __name__ == '__main__':
    unittest.main()
