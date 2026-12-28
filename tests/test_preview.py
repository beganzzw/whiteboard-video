"""CLI tests with temporary Canvas stand-ins. Requires Node.js and Pillow."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from PIL import Image


PROGRAM = Path(__file__).resolve().parents[1] / 'lib' / 'preview.py'
RENDER = """
const fs = require('fs'), path = require('path')
const [mode, out, ...args] = process.argv.slice(2), dest = name => path.join(out, name)
if (mode === 'clock') {
  fs.writeFileSync(dest('time.json'), JSON.stringify({ id:'fixture', shots:['a','b','c'], cues:[0,60,120,180] }))
  process.exit(0)
}
const shots = args.length ? args.map(Number) : [0, 1, 2]
const rows = mode === 'board'
  ? shots.flatMap(shot => [4,18,30,43,57].map(f => ({shot, frame:shot*60+f, errors:[]})))
  : args.map(t => ({frame:Math.round(60*t), errors:[]}))
for (const {frame} of rows) fs.copyFileSync(`色${frame%3}.jpg`, dest(`${frame}.jpg`))
// fault
fs.writeFileSync(dest(mode+'.json'), JSON.stringify(rows))
"""
PREVIEW = """
from pathlib import Path
from PIL import Image
import sys
p = Path(sys.argv[1])
frames = sorted(p.glob('[0-9]*.jpg'), key=lambda f: int(f.stem))
for start in range(0, len(frames), 12):
    batch = frames[start:start+12]
    grid = Image.new('RGB', (1524, 6 + 309 * ((len(batch)+2)//3)), 'white')
    for i, path in enumerate(batch):
        with Image.open(path) as im:
            grid.paste(im.resize((500, 281), Image.Resampling.LANCZOS), (6+506*(i%3), 6+309*(i//3)))
    grid.save(p/f'看{start//12+1}.jpg', quality=93, subsampling=0)
"""


class PreviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / '合成 正片'
        self.root.mkdir()
        self.base = self.root / '检查调试' / '试镜'
        for i, color in enumerate(('red', 'green', 'blue')):
            image = Image.new('RGB', (32, 18), color)
            image.paste('white', (8, 8, 22, 10))
            image.save(self.root / f'色{i}.jpg')

    def cli(self, *args, render='', preview='', code=0):
        (self.root / '渲染.cjs').write_text(RENDER.replace('// fault', render), encoding='utf8')
        (self.root / '预看.py').write_text(PREVIEW + preview, encoding='utf8')
        run = subprocess.run([sys.executable, '-B', '-X', 'utf8', PROGRAM, self.root, *args],
                             cwd=self.root.parent, capture_output=True, encoding='utf8', timeout=30)
        self.assertEqual(run.returncode, code, run.stdout + run.stderr)
        if code != 2:
            return json.loads(run.stdout)

    def result(self, *args, status='cleaned', **kwargs):
        report = self.cli(*args, code=int(status not in ('cleaned', 'kept')), **kwargs)
        self.assertEqual(report['status'], status, report)
        folder = Path(report['directory'])
        self.assertEqual(folder.parent, self.base)
        self.assertEqual(json.loads((folder / 'run.json').read_text(encoding='utf8')), report)
        if status != 'cleaned':
            self.assertEqual(report['deleted'], 0)
            self.assertTrue(list(folder.glob('[0-9]*.jpg')))
        return folder, report

    def test_all_shots_two_sheets_and_only_current_frames_deleted(self):
        old = self.base / '历史' / '4.jpg'
        old.parent.mkdir(parents=True)
        old.write_bytes(b'untouched')
        folder, report = self.result('board')
        self.assertEqual((report['frames'], report['deleted']), (15, 15))
        self.assertGreater(report['frameBytes'], 0)
        self.assertEqual({p.name for p in folder.iterdir()},
                         {'time.json', 'board.json', '看1.jpg', '看2.jpg', 'run.json'})
        self.assertEqual((report['source'], report['shots']), ('fixture', 3))
        self.assertEqual(old.read_bytes(), b'untouched')

    def test_keep_then_still_rounding_and_duplicate_samples(self):
        kept, report = self.result('board', '2', '0', '--keep', status='kept')
        self.assertEqual(report['args'], ['2', '0'])
        folder, report = self.result('still', '1.5', '.075', '0.076', '0')
        self.assertNotEqual(kept, folder)
        self.assertEqual(len(list(kept.glob('[0-9]*.jpg'))), 10)
        self.assertEqual((report['samples'], report['frames'], report['deleted']), (4, 3, 3))
        self.assertEqual({p.name for p in folder.iterdir()}, {'time.json', 'still.json', '看1.jpg', 'run.json'})

    def test_wrong_shot_missing_tail_or_overwritten_clock_keeps_originals(self):
        for fault in ("delete rows[0].shot", "rows[0].shot = 1", "rows.splice(-5)",
                      "rows[0].frame = 64", "rows[1].frame = 17", "fs.writeFileSync(dest('time.json'), '{}')",
                      "[rows[1], rows[2]] = [rows[2], rows[1]]"):
            with self.subTest(fault=fault):
                self.result('board', render=';' + fault, status='failed')

    def test_errors_keep_frames_and_make_review_sheet(self):
        folder, report = self.result('still', '0', '1', render="rows[1].errors.push(['overlap'])",
                                     status='errors')
        self.assertEqual(report['errorFrames'], [60])
        for name in ('0.jpg', '60.jpg', '看1.jpg', 'still.json'):
            self.assertTrue((folder / name).is_file())

    def test_render_failure_or_invalid_manifest(self):
        for fault in ('process.exit(7)', 'rows.length=0', 'rows[0].frame=false',
                      'delete rows[0].errors', 'rows[0].errors={}', 'rows.reverse()',
                      "fs.unlinkSync(dest('60.jpg'))", "fs.copyFileSync('色0.jpg',dest('777.jpg'))",
                      "fs.unlinkSync(dest('0.jpg')); fs.linkSync('色0.jpg',dest('0.jpg'))",
                      "fs.mkdirSync(dest('extra'))"):
            with self.subTest(fault=fault):
                folder, report = self.result('still', '0', '1', render=fault, status='failed')
                self.assertTrue(report['reason'])
                self.assertTrue((folder / '0.jpg').exists())
                self.assertFalse((folder / '看1.jpg').exists())

    def test_incomplete_or_modified_preview_never_cleans(self):
        for fault in ('raise SystemExit(9)', "(p/'看2.jpg').unlink()", "(p/'看1.jpg').write_bytes(b'bad')",
                      "grid.save(p/'看1.jpg')", "(p/'surprise').touch()", "(p/'999.jpg').touch()",
                      "(p/'board.json').write_text('[]')", "(p/'4.jpg').write_bytes(b'bad')",
                      "grid.paste('black', (10, 10, 30, 30))\ngrid.save(p/'看2.jpg', quality=93, subsampling=0)"):
            with self.subTest(fault=fault):
                folder, report = self.result('board', preview=fault, status='failed')
                self.assertTrue(report['reason'])
                expected = {f'{i*60+f}.jpg' for i in range(3) for f in (4, 18, 30, 43, 57)}
                if '999.jpg' in fault:
                    expected.add('999.jpg')
                self.assertEqual({p.name for p in folder.glob('[0-9]*.jpg')}, expected)

    def test_read_only_last_frame_preserves_entire_run(self):
        folder, report = self.result('still', '0', '1', render="fs.chmodSync(dest('60.jpg'), 0o444)",
                                     status='failed')
        self.assertIn('只读', report['reason'])
        self.assertTrue((folder / '0.jpg').exists() and (folder / '60.jpg').exists())

    def test_record_collision_does_not_overwrite_or_clean(self):
        report = self.cli('board', '0', preview="(p/'run.json').write_bytes(b'existing')", code=1)
        folder = Path(report['directory'])
        self.assertEqual((folder / 'run.json').read_bytes(), b'existing')
        self.assertEqual(len(list(folder.glob('[0-9]*.jpg'))), 5)

    def test_linked_output_parent_refused_before_creating_children(self):
        external = self.root.parent / '外部'
        external.mkdir()
        link = self.base.parent
        if os.name == 'nt':
            subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', link, external],
                           capture_output=True, check=True)
        else:
            link.symlink_to(external, target_is_directory=True)
        report = self.cli('board', code=1)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(list(external.iterdir()), [])

    def test_replaced_run_directory_does_not_receive_record_or_cleanup(self):
        history = self.root / '历史'
        history.mkdir()
        (history / '0.jpg').write_bytes(b'untouched')
        fault = """
fs.renameSync(out, out+'-moved')
fs.symlinkSync(path.resolve('历史'), out, 'junction')
process.exit(0)
"""
        report = self.cli('still', '0', render=fault, code=1)
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(list(history.iterdir()), [history / '0.jpg'])
        self.assertEqual((history / '0.jpg').read_bytes(), b'untouched')

    def test_invalid_arguments_create_nothing(self):
        for args in [('still',), ('still', 'nan'), ('still', '1e999'), ('board', '-1'),
                     ('board', '0.1'), ('board', '../'), ('render', '0')]:
            with self.subTest(args=args):
                self.cli(*args, code=2)
        self.assertFalse(self.base.parent.exists())


if __name__ == '__main__':
    unittest.main()
