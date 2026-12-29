"""Protect the one-folder-per-bot layout and the documented CLI."""
from importlib import import_module
from pathlib import Path
from unittest import TestCase
import re
import json


class LayoutTests(TestCase):
    def test_implementation_per_section(self):
        folders = sorted(Path('bots').glob('*/bot.py'))
        self.assertEqual(len(folders), 12)
        main_readme = Path('README.md').read_text(encoding='utf8')
        for file in folders:
            with self.subTest(folder=file.parent.name):
                package = file.parent.name
                self.assertIn(f'](bots/{package}/)', main_readme)
                doc = file.with_name('README.md').read_text(encoding='utf8')
                section = re.search(r'--only (\w+)', doc).group(1)
                name = 'learn' if section == 'learning' else section
                module = import_module(f'bots.{package}.bot')
                function = getattr(module, name)
                self.assertEqual(function.__module__, module.__name__)

    def test_relative_document_links(self):
        for readme in [Path('README.md'), *Path('bots').glob('*/README.md')]:
            for dest in re.findall(r'\]\(([^)]+)\)', readme.read_text(encoding='utf8')):
                if '://' not in dest:
                    self.assertTrue((readme.parent / dest).exists(), dest)

    def test_workflow_locations(self):
        for folder, filename in [('operations_manager','Bolcash-Daily-Review.json'),
                                 ('learning_manager','Bolcash-Learning.json')]:
            workflow = json.loads((Path('bots') / folder / filename).read_text(encoding='utf8'))
            self.assertTrue(workflow['nodes'])
            self.assertFalse(workflow['active'])
