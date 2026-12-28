"""Exercise the locator with synthetic reports. No artwork or render dependencies."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from lib.drawn_text import find_text


class DrawnTextTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.report = self.root / '报告.json'
        self.box = ['示例 Ａb 1.5', [0, 0, 20, 10], 'type', 1, 1]
        self.rows = [[self.box, self.box], [self.box, ['示例 Ab', [], 'sub', 1]], [], [self.box]]
        self.master()

    def save(self, obj):
        self.report.write_text(json.dumps(obj), encoding='utf8')

    def log(self, root, shot, first, rows):
        data = '\r\n'.join(json.dumps(dict(shot=shot, frame=i, boxes=boxes), ensure_ascii=False)
                          for i, boxes in enumerate(rows, first)).encode('utf-8-sig')
        (root / f's{shot}.jsonl').write_bytes(data)
        return hashlib.sha256(data).hexdigest()

    def master(self):
        self.part = {'i': 0, 'from': 0, 'to': 4, 'metadataSha256': self.log(self.root, 0, 0, self.rows)}
        self.save({'frames': 4, 'parts': [self.part]})

    def query(self, term='ab'):
        return find_text(self.report, [self.root], [term])['matches']

    def test_subtitle_and_label_separate_disjoint_ranges(self):
        spans = [(m['role'], m['start'], m['end']) for m in self.query('示例a B')]
        self.assertEqual(spans, [('type', 0, 2), ('sub', 1, 2), ('type', 3, 4)])
        self.assertEqual(self.query('1.5')[0]['text'], self.box[0])
        self.assertEqual(self.query('1x5'), [])

    def test_recut_uses_digest_and_converts_source_to_output(self):
        redrawn = self.root / '新版'
        redrawn.mkdir()
        self.log(self.root, 7, 80, [[]])
        parts = [dict(sourceIndex=7, frames=[0, 1], sourceFrames=[80, 81],
                      layers=self.log(redrawn, 7, 80, [[self.box]])),
                 dict(sourceIndex=12, frames=[1, 3], sourceFrames=[520, 522],
                      layers=self.log(self.root, 12, 520, [[self.box], []]))]
        self.save(dict(frames=3, parts=parts))
        result = find_text(self.report, [self.root, redrawn], ['不存在', 'ＡＢ'])
        self.assertEqual([(m['sourceShot'], m['start'], m['end']) for m in result['matches']],
                         [(7, 0, 1), (12, 1, 2)])

    def test_empty_terms_rejected(self):
        for value in ([], ['　'], ['x', ' ']):
            with self.assertRaises(ValueError):
                find_text(self.report, [self.root], value)

    def test_missing_or_changed_log_cannot_produce_clean_report(self):
        path = self.root / 's0.jsonl'
        path.write_bytes(b'{}')
        with self.assertRaises(ValueError):
            self.query('absent')
        path.unlink()
        with self.assertRaises(ValueError):
            self.query('absent')

    def test_bad_timeline_or_metadata_rejected(self):
        for change in [{'from': 1}, {'to': 5}, {'to': 3}, {'i': True}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.save({'frames': 4, 'parts': [self.part | change]})
                self.query()
        for first, rows in [(1, self.rows), (0, [[['word']]] * 4)]:
            self.part['metadataSha256'] = self.log(self.root, 0, first, rows)
            self.save({'frames': 4, 'parts': [self.part]})
            with self.assertRaises(ValueError):
                self.query()
        self.save({'frames': 4, 'parts': []})
        with self.assertRaises(ValueError):
            self.query()

    def test_box_counts_include_duplicates_and_check_report(self):
        self.save({'frames': 4, 'parts': [self.part | {'count': 5}], 'textBoxes': 5})
        result = find_text(self.report, [self.root], ['absent'])
        self.assertEqual((result['boxes'], result['matches']), (5, []))
        for total, count in [(5, 4), (4, 5)]:
            self.save({'frames': 4, 'parts': [self.part | {'count': count}], 'textBoxes': total})
            with self.assertRaises(ValueError):
                self.query()

    def test_recut_length_and_missing_source_frames_rejected(self):
        for mapping in [[0, 3], [2, 6]]:
            part = dict(sourceIndex=0, frames=[0, 4], sourceFrames=mapping,
                        layers=self.part['metadataSha256'])
            self.save({'frames': 4, 'parts': [part]})
            with self.assertRaises(ValueError):
                self.query()

    def test_cli_utf8_output_and_invalid_input(self):
        program = Path(__file__).resolve().parents[1]/'lib'/'drawn_text.py'
        args = [sys.executable, '-B', str(program), str(self.report), str(self.root), '--term', '示例']
        run = subprocess.run(args, capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)['matches'], self.query('示例'))
        self.save({'frames': 4, 'parts': [{'i': 0}]})
        run = subprocess.run(args, capture_output=True)
        self.assertEqual((run.returncode, run.stdout), (2, b''))


if __name__ == '__main__':
    unittest.main()
