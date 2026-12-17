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

class Layer:
    def __init__(self, name, children=None):
        self.name = name
        self.children = children
        self.visible = False

    def is_group(self):
        return self.children is not None

    def __iter__(self):
        return iter(self.children)

class PSDImage:
    def __init__(self):
        self.layers = [Layer('Eyes', [Layer('Blue')]), Layer('Effects', [Layer('Glow')])]

        kind = os.environ.get('TEST_DUPLICATE_LAYER')
        if kind == 'top':
            self.layers.extend([Layer('Mouth'), Layer('Mouth')])
        elif kind == 'child':
            self.layers[0].children.extend([Layer('Green'), Layer('Green')])
        elif kind == 'effect':
            self.layers.append(Layer('Effects', [Layer('Spark')]))

    def __iter__(self):
        return iter(self.layers)

    @staticmethod
    def open(_):
        return PSDImage()

    def composite(self, force=False):
        if os.environ.get('TEST_SELECTED_LAYERS'):
            assert all(group.visible and group.children[0].visible for group in self.layers)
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

    def test_duplicate_later_trait_key_fails_before_first_write(self):
        (self.root / 'traits.json').write_text(
            '[{"Eyes":"Blue"},{"Eyes":"Missing","Eyes":"Blue"}]', encoding='utf-8'
        )
        self.output.rmdir()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate field 'Eyes'", result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse(self.output.exists())

    def test_duplicate_trait_key_before_offset_does_not_block_resume(self):
        (self.root / 'traits.json').write_text(
            '[{"Eyes":"Missing","Eyes":"Blue"},{"Eyes":"Blue"}]', encoding='utf-8'
        )
        result = self.run_cli('-n', '1')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(sorted(p.name for p in self.output.iterdir()), ['1.png'])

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

    def test_missing_later_layer_or_sub_layer_leaves_no_partial_batch(self):
        self.output = self.root / 'not-created'
        for entry, message in (
            ('{"Mouth": "Smile"}', "layer 'Mouth' was not found"),
            ('{"Eyes": "Green"}', "layer 'Eyes' has no sub-layer 'Green'"),
        ):
            with self.subTest(entry=entry):
                (self.root / 'traits.json').write_text(
                    '[{"Eyes": "Blue"}, ' + entry + ']', encoding='utf-8'
                )
                result = self.run_cli()
                self.assertEqual(result.returncode, 2)
                self.assertIn('entry at index 1', result.stderr)
                self.assertIn(message, result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse(self.output.exists())

    def test_ambiguous_names_fail_before_any_output_is_created(self):
        self.output = self.root / 'not-created'
        for kind, selection, args, expected in (
            ('top', '{"Mouth": "Smile"}', (), "entry at index 1: layer 'Mouth' is ambiguous"),
            ('child', '{"Eyes": "Green"}', (), "entry at index 1: sub-layer 'Green' in layer 'Eyes' is ambiguous"),
            ('effect', '{"Eyes": "Blue"}', ('-e', 'Effects'), "effects selection: layer 'Effects' is ambiguous"),
        ):
            with self.subTest(kind=kind):
                self.output = self.root / f'not-created-{kind}'
                (self.root / 'traits.json').write_text(
                    '[{"Eyes": "Blue"}, ' + selection + ']', encoding='utf-8'
                )
                result = self.run_cli(*args, TEST_DUPLICATE_LAYER=kind)
                self.assertEqual(result.returncode, 2)
                self.assertIn(expected, result.stderr)
                self.assertNotIn('Traceback', result.stderr)
                self.assertFalse(self.output.exists())

    def test_missing_effects_selection_does_not_create_directory(self):
        self.output = self.root / 'not-created'
        result = self.run_cli('-e', 'Missing effects')
        self.assertEqual(result.returncode, 2)
        self.assertIn("effects selection: layer 'Missing effects' was not found", result.stderr)
        self.assertNotIn('Traceback', result.stderr)
        self.assertFalse(self.output.exists())

    def test_known_layers_effects_and_resume_render_unchanged(self):
        (self.root / 'traits.json').write_text(
            '[{"Missing": "Skipped"}, {"Eyes": "Blue"}]', encoding='utf-8'
        )
        result = self.run_cli('-n', '1', '-e', 'Effects', TEST_SELECTED_LAYERS='1')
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
