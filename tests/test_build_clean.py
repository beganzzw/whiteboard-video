"""Run with python -B -m unittest discover -s tests -p test_build_clean.py -v."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


LIB = Path(__file__).resolve().parents[1] / 'lib'
if os.name == 'nt':
    git = shutil.which('git')
    BASH = git and shutil.which(str(Path(git).parents[1] / 'bin/bash.exe'))
else:
    BASH = shutil.which('bash')
# 运行真正的 render.js 和 paths.cjs，替身只负责截图、写编码输出和注入失败。
PLAYWRIGHT = r"""
const fs = require('node:fs');
const page = { goto() {}, evaluate() {}, waitForTimeout() {}, setViewportSize() {
  if (process.env.FAIL === 'cover') throw Error('cover failed');
}, screenshot({path}) {
  const data = Buffer.from('frame');
  if (path && process.env.FAIL !== 'no-cover') fs.writeFileSync(path, data);
  if (process.env.EDIT && path?.endsWith('-mid.png')) {
    fs.writeFileSync(path.replace(/-mid.png$/, '-beat1.png'), 'edited');
  }
  if (process.env.FAIL === 'still') throw Error('still failed');
  return data;
} };
exports.chromium = { launch: () => ({newPage: () => page, close() {}}) };
"""
FFMPEG = r"""
const fs = require('node:fs');
const { EventEmitter } = require('node:events');
if (process.env.FAIL === 'save') fs.renameSync = () => {throw Error('save failed');};
require('node:child_process').spawn = (cmd, args) => {
  if (cmd !== 'ffmpeg') throw Error(cmd);
  const child = new EventEmitter();
  const kind = args.includes('concat') ? 'concat' : 'segment';
  const finish = () => setImmediate(() => {
    if (!((process.env.FAIL === 'missing' && kind === 'segment') ||
          (process.env.FAIL === 'no-master' && kind === 'concat'))) fs.writeFileSync(args.at(-1), kind);
    if (process.env.EDIT && kind === 'concat') {
      const list = args[args.indexOf('-i') + 1];
      fs.writeFileSync(fs.readFileSync(list, 'utf8').split("'")[1], 'edited');
      fs.writeFileSync(list, 'edited');
    }
    child.emit('close', process.env.FAIL === kind ? 1 : 0);
  });
  if (kind === 'concat') finish();
  else child.stdin = {write: () => true, end: finish};
  return child;
};
"""


def put(file, text):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding='utf-8')
    return file


@unittest.skipUnless(shutil.which('node'), 'Node.js is required')
class BuildCleanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='wb-build-clean-')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = self.root / 'episodes' / '临时 工程'
        self.work = self.root / 'build' / self.project.name / 'work'
        self.frames, self.out = self.work / 'frames', self.work / 'out'
        self.manifest = self.work / '.wb-build-clean.json'
        self.key = self.work / '.wb-build-clean.key'
        self.script = self.project / 'scenes' / 'script.json'
        (self.root / 'lib').mkdir()
        for name in ('render.js', 'build-clean.cjs', 'paths.cjs', 'captions.cjs',
                     'scene-dsl.js', 'lecturer-performance.cjs'):
            shutil.copyfile(LIB / name, self.root / 'lib' / name)
        put(self.root / 'node_modules/playwright/index.js', PLAYWRIGHT)
        put(self.root / 'ffmpeg.cjs', FFMPEG)
        put(self.root / 'config.json', json.dumps({
            'dirs': {'projects': 'episodes', 'build': 'build'}, 'captions': {'enabled': False},
            'render': {'fps': 2, 'workers': 2, 'holdSeconds': 0, 'leadSeconds': 0},
            'brand': {'name': 'Test', 'endCard': {'enabled': True}},
        }))
        self.scenes('01-开场')

    def scenes(self, *names):
        put(self.script, json.dumps([{'name': n, 'segments': ['a', 'b'], 'beatOf': []} for n in names]))
        for name in names:
            put(self.script.parent / f'{name}.excalidraw.md', '```json\n{"elements":[]}\n```')
            put(self.work / 'audio' / f'{name}.json', '{"duration":1,"segmentStarts":[0,0.5]}')
            put(self.work / 'audio' / f'{name}.wav', 'voice')

    def render(self, *args, project=None, fail='', error=False, edit=False):
        env = dict(os.environ, FAIL=fail, EDIT='1' if edit else '')
        for name in ('WB_CALLER_DIR', 'NODE_OPTIONS', 'NODE_PATH'):
            env.pop(name, None)
        result = subprocess.run(
            ['node', '--require', './ffmpeg.cjs', 'lib/render.js', str(project or self.project), *args],
            cwd=self.root, env=env, capture_output=True, encoding='utf-8', errors='replace', timeout=15)
        self.assertEqual(result.returncode, 1 if error or fail else 0, result.stdout + result.stderr)
        return result.stdout + result.stderr

    @unittest.skipUnless(BASH, 'Bash or Git Bash is required for the CLI test')
    def test_build_cli_only_cleans_after_success_and_respects_keep(self):
        (self.root / 'bin').mkdir()
        shutil.copyfile(LIB.parent / 'bin/wb', self.root / 'bin/wb')
        put(self.project / 'scenes.js', '// test scenes already exist')
        put(self.root / 'lib/tts-mimo.mjs', '// use offline audio fixtures')
        put(self.root / 'lib/mix-bgm.mjs', '''
import fs from 'node:fs';
import paths from './paths.cjs';
const p = paths.projectPaths(process.argv[2]);
if (process.env.FAIL === 'mix') process.exit(1);
fs.mkdirSync(p.outputs, {recursive:true});
if (process.env.FAIL === 'empty') fs.writeFileSync(p.final, '');
else if (process.env.FAIL !== 'no-final') fs.copyFileSync(p.out + '/master.mp4', p.final);
''')
        put(self.script.parent / 'cover.json', '[{"name":"01-开场", "ratio":"4:3"}]')
        foreign = put(self.frames / '笔记.txt', 'keep this')
        self.render('--stills')
        frame = self.frames / '01-开场-mid.png'
        listing = self.out / 'list.txt'

        def cli(cmd, *args, fail='', expect=0):
            env = dict(os.environ, NODE_OPTIONS='--require=./ffmpeg.cjs', FAIL=fail, EDIT='')
            run = subprocess.run([BASH, 'bin/wb', cmd, self.project.name, *args], cwd=self.root, env=env,
                                 capture_output=True, encoding='utf8', errors='replace', timeout=45)
            self.assertEqual(run.returncode, expect, run.stdout + run.stderr)
            return run.stdout + run.stderr

        for failure, reason in [('missing', '缺少分段'), ('mix', ''), ('no-final', '未找到成片'), ('cover', 'cover failed')]:
            with self.subTest(failure=failure):
                self.assertIn(reason, cli('build', fail=failure, expect=1))
                self.assertTrue(frame.exists())
        cli('build', '--keep')
        self.assertTrue(frame.exists() and listing.exists())
        for failure, reason in [('missing', '分段未更新'), ('no-final', '成片未更新'),
                                ('no-cover', '封面未更新'), ('empty', '文件为空')]:
            with self.subTest(stale=failure):
                self.assertIn(reason, cli('build', fail=failure, expect=1))
                self.assertTrue(frame.exists() and listing.exists())
        cli('clean', '--typo', expect=2)
        cli('build', '--typo', expect=2)
        self.assertTrue(frame.exists() and listing.exists())
        cli('build')
        self.assertFalse(frame.exists() or listing.exists())
        self.assertEqual(foreign.read_bytes(), b'keep this')
        self.assertTrue((self.work.parent / 'outputs/final.mp4').exists())
        self.assertTrue((self.project / '封面-4x3.png').exists())
        cli('clean')
        self.assertEqual(foreign.read_bytes(), b'keep this')

        # 拼接未写出新母版，这次的清单是失败现场。下次成功只能删除自己的拼接清单。
        self.render('--stills')
        self.assertIn('母版未更新', cli('build', fail='no-master', expect=1))
        self.assertTrue(frame.exists() and listing.exists())
        failed_list = listing.stat().st_mtime_ns, listing.read_bytes()
        cli('build')
        self.assertFalse(frame.exists() or list(self.out.glob('.wb-concat-*.txt')))
        self.assertEqual(failed_list, (listing.stat().st_mtime_ns, listing.read_bytes()))

    def test_clean_keeps_outputs_unknown_files_and_directories(self):
        protected = [self.frames / '02-old-beat1.png', self.frames / 'notes.txt',
                     self.frames / 'sub' / 'other.png', self.out / '02-old.mp4',
                     self.out / 'final.mp4', self.out / 'misc' / 'notes.txt',
                     self.work.parent / 'outputs/final.mp4', self.work / 'raw/source.png']
        for file in protected:
            put(file, 'user')
        self.render('--clean')
        self.assertFalse(self.manifest.exists())
        self.render('--stills')
        self.render()
        frames = [self.frames / f'01-开场-{part}.png' for part in ('beat1', 'beat2', 'mid')]
        generated = [*frames, self.frames / '99-brand-beat1.png', self.out / 'list.txt']
        self.assertTrue(all(p.is_file() for p in generated))
        self.render('--clean')
        self.render('--clean')
        self.assertTrue(all(not p.exists() for p in generated))
        for file in protected:
            self.assertEqual(file.read_bytes(), b'user')
        for name in ('01-开场', '99-brand', 'master'):
            self.assertTrue((self.out / f'{name}.mp4').is_file())

    def test_targeted_render_never_adopts_cache_and_keeps_old_records(self):
        self.render()
        self.render('--clean')
        self.scenes('01-开场', '02-new', '03-缓存')
        cached = put(self.out / '03-缓存.mp4', 'untracked')
        self.render('02-new')
        self.render('--clean')
        self.assertTrue((self.out / '02-new.mp4').is_file())
        self.scenes('02-NEW', '04-尾声')
        self.render('--clean')
        self.assertFalse((self.out / '01-开场.mp4').exists())
        self.assertEqual(cached.read_bytes(), b'untracked')
        self.assertTrue((self.out / '02-new.mp4').is_file())
        self.scenes('04-尾声')
        self.render()
        self.render('--clean')
        self.assertFalse((self.out / '02-new.mp4').exists())
        self.assertTrue((self.out / '04-尾声.mp4').is_file())

    def test_edited_and_replaced_files_and_foreign_concat(self):
        self.render('--stills')
        self.render()
        frame = put(self.frames / '01-开场-mid.png', 'other')
        swapped = self.frames / '01-开场-beat1.png'
        put(self.root / 'replacement', 'frame').replace(swapped)
        segment = put(self.out / '01-开场.mp4', 'changed')
        listing = put(self.out / 'list.txt', 'notes')
        self.scenes('新场景')
        self.render()
        self.assertEqual(len(list(self.out.glob('.wb-concat-*.txt'))), 1)
        self.render('--clean')
        self.assertFalse(list(self.out.glob('.wb-concat-*.txt')))
        self.assertFalse((self.frames / '01-开场-beat2.png').exists())
        for file, data in [(frame, b'other'), (swapped, b'frame'), (segment, b'changed'), (listing, b'notes')]:
            self.assertEqual(file.read_bytes(), data)

    def test_edits_before_render_returns_are_not_adopted(self):
        self.render('--stills', edit=True)
        self.render(edit=True)
        self.scenes('02-next')
        self.render('--clean')
        for file in [self.frames / '01-开场-beat1.png', self.out / '01-开场.mp4', self.out / 'list.txt']:
            self.assertEqual(file.read_bytes(), b'edited')
        self.assertFalse((self.frames / '01-开场-mid.png').exists())

    def test_failed_overwrite_does_not_inherit_old_permission(self):
        self.render('--stills')
        self.render()
        original = self.manifest.read_bytes()
        self.render('--stills', fail='still')
        self.render(fail='concat')
        self.assertEqual(self.manifest.read_bytes(), original)
        self.scenes('02-next')
        self.render('--clean')
        for file in [self.frames / '01-开场-beat1.png', self.out / '01-开场.mp4', self.out / 'list.txt']:
            self.assertTrue(file.is_file(), file)

    def test_project_identity_bad_or_forged_manifest(self):
        self.render('--stills')
        frame = self.frames / '01-开场-mid.png'
        other = self.root / 'another' / self.project.name
        shutil.copytree(self.project, other)
        self.assertIn('校验失败', self.render('--clean', project=other, error=True))
        original = self.manifest.read_bytes()
        record = json.loads(original)
        # 保留原摘要和文件身份，只改清单候选项。
        record['files'][0]['name'] = 'user-mid.png'
        for bad in ['{', json.dumps(record)]:
            put(self.manifest, bad)
            self.render('--clean', error=True)
            self.assertTrue(frame.exists())
            self.assertEqual(self.manifest.read_text(encoding='utf-8'), bad)
        self.manifest.write_bytes(original)
        self.key.unlink()
        self.render('--clean', error=True)
        self.assertTrue(frame.exists())

    def sign_record(self, record):
        data = json.dumps(record, ensure_ascii=False, separators=(',', ':')).encode()
        mac = hmac.new(self.key.read_bytes(), data, hashlib.sha256).hexdigest()
        put(self.manifest, json.dumps(dict(record, mac=mac)))

    def test_digest_must_match_even_if_file_identity_matches(self):
        self.render('--stills')
        record = json.loads(self.manifest.read_bytes())
        del record['mac']
        entry = record['files'][0]
        file = self.frames / entry['name']
        self.assertEqual(entry['sha256'], hashlib.sha256(file.read_bytes()).hexdigest())
        entry['sha256'] = '0' * 64
        self.sign_record(record)
        self.render('--clean')
        self.assertEqual(file.read_bytes(), b'frame')

    def test_even_authenticated_entries_cannot_escape_or_change_type(self):
        self.render('--stills')
        record = json.loads(self.manifest.read_bytes())
        del record['mac']
        external = put(self.work / 'outside-mid.png', 'frame')
        for kind, name in [('still', '../outside-mid.png'), ('still', r'..\outside-mid.png'),
                           ('still', str(external)), ('concat', 'notes.txt'), ('still', 'user.png'),
                           ('segment', '99-brand.mp4'), ('segment', 'MASTER.mp4'), ('segment', 'final.mp4')]:
            with self.subTest(name=name):
                record['files'][-1].update(kind=kind, name=name)
                self.sign_record(record)
                self.assertIn('非法清理项', self.render('--clean', error=True))
                self.assertEqual(external.read_bytes(), b'frame')
                self.assertTrue((self.frames / '01-开场-beat1.png').exists())

    def test_invalid_scene_table_never_authorizes_cleanup_or_writes(self):
        self.render()
        for script in [[], {}, [{}], [{'name': '../outside'}], [{'name': r'..\escape'}], [{'name': 'X:stream'}]]:
            put(self.script, json.dumps(script))
            self.render('--clean', error=True)
            self.render('--stills', error=True)
            self.assertTrue((self.out / '01-开场.mp4').exists())
            self.assertTrue((self.out / 'list.txt').exists())

    def test_directory_link_and_hardlinks(self):
        self.render('--stills')
        frame = self.frames / '01-开场-mid.png'
        for linked in (self.manifest, self.key, frame):
            alias = self.root / 'alias'
            os.link(linked, alias)
            self.assertIn('拒绝链接', self.render('--clean', error=True))
            self.assertTrue((self.frames / '01-开场-beat1.png').exists())
            alias.unlink()
        real = self.root / 'elsewhere'
        self.work.rename(real)
        if os.name == 'nt':
            subprocess.run(['node', '-e', "require('fs').symlinkSync(process.argv[1],process.argv[2],'junction')",
                            str(real), str(self.work)], cwd=self.root, check=True, timeout=15)
        else:
            self.work.symlink_to(real, target_is_directory=True)
        self.assertIn('拒绝链接', self.render('--clean', error=True))
        self.assertIn('拒绝链接', self.render('--stills', error=True))
        self.assertTrue((real / 'frames' / frame.name).is_file())

    def test_file_symlink(self):
        self.render('--stills')
        frame = self.frames / '01-开场-mid.png'
        target = frame.rename(self.root / 'outside')
        try:
            frame.symlink_to(target)
        except OSError as exc:
            if getattr(exc, 'winerror', None) == 1314:
                self.skipTest('Windows 当前账户无创建文件符号链接的权限')
            raise
        self.assertIn('拒绝链接', self.render('--clean', error=True))
        self.assertIn('拒绝链接', self.render('--stills', error=True))
        self.assertTrue(frame.is_symlink())
        self.assertEqual(target.read_bytes(), b'frame')

    def test_manifest_save_failure_keeps_files_and_previous_record(self):
        self.render('--stills')
        original = self.manifest.read_bytes()
        self.assertIn('save failed', self.render('--clean', fail='save'))
        self.assertEqual(self.manifest.read_bytes(), original)
        frame = self.frames / '01-开场-mid.png'
        self.assertTrue(frame.exists())
        self.render('--clean')
        self.assertFalse(frame.exists())

    def test_failures_and_incomplete_render_do_not_commit(self):
        self.render('--stills', fail='still')
        self.assertFalse(self.manifest.exists())
        failed = self.frames / '01-开场-beat1.png'
        self.scenes('02-next', '03-later')
        self.render('--stills', '02-next')
        original = self.manifest.read_bytes()
        self.assertIn('缺少分段', self.render('02-next'))
        self.assertEqual(self.manifest.read_bytes(), original)
        for stage in ('segment', 'concat'):
            self.render(fail=stage)
            self.assertEqual(self.manifest.read_bytes(), original)
        self.scenes('04-new')
        self.render('--clean')
        for file in (failed, self.out / '02-next.mp4', self.out / '03-later.mp4', self.out / 'list.txt'):
            self.assertTrue(file.is_file(), file)


if __name__ == '__main__':
    unittest.main()
