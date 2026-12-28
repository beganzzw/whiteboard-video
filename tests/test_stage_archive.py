"""Offline staging, recovery and delivery tests. No production paths or network."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lib import stage_archive as archive


WORK = 'ai-99-test'
NAME = '第99期_样片'
MOVIE = '发布包/样片.mp4'
COVER = '发布包/cover_3x4.png'
CARD = '公众号纯图片/独立原图/01.png'
COPY = '发布包/发布.md'
CHECK = '发布包/验收'
SOURCE = {'cues': '定剪/cues.json', 'originalTiming': '定剪/timing.json',
          'subtitle': '定剪/字幕.srt', 'narration': '旁白.md'}
PACKAGE = {'cues': CHECK + '/cues.json', 'originalTiming': CHECK + '/逐字时标.json',
           'subtitle': '发布包/字幕.srt', 'narration': '发布包/正片旁白.md'}
COUNTS = {'pass': 9, 'needs_review': 1}
VIDEO = b'fixture video' * 6400
SHA = hashlib.sha256(VIDEO).hexdigest()


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')


def qa(root, directory, movie, files):
    folder = directory / '白板QA'
    put(directory / 'qa-config.json', {})
    put(directory / 'wb-timing.json', {'fps': 60})
    for name in ('first-480', 'middle-480', 'last-480', 'opening'):
        put(folder / 'evidence' / SHA[:16] / (name + '.png'), b'qa image' * 9000)
    inputs = {}
    paths = {'config': directory / 'qa-config.json', 'timing': directory / 'wb-timing.json', 'video': movie}
    for key, path in paths.items():
        inputs[key] = dict(path=str(path), sha256=archive.digest(path))
    checks = [dict(id=k, status='pass') for k in sorted(archive.REQUIRED)]
    checks.append(dict(id='opening_region_ink', status='needs_review'))
    put(folder / 'report.json', dict(machineChecksPassed=True, acceptancePassed=False, checkedAt='t',
                                     checks=checks, counts=COUNTS, inputs=inputs))
    put(folder / '黑帧检查.json', dict(ranges=[], frames=60, sha256=SHA))
    for key, name in files.items():
        inputs[key] = dict(path=str(root / name), sha256=archive.digest(root / name))
    put(folder / '本次核验.json', dict(inputs=inputs, checkedAt='t', filesSha256=archive.inventory(folder)))


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        delivery = Path(temp.name).resolve() / '测试 空间' / '交付'
        self.root = delivery / '策划' / '本期' / '正片'
        self.release = delivery / NAME
        self.home = self.root / '封装'
        self.trial = self.home / '试装'
        self.stage = self.trial / NAME
        self.ledger = self.home / archive.ARCHIVES
        self.review = self.root / '交付复查.py'
        self.script = """import json,sys,hashlib
from pathlib import Path
p = Path.cwd().parents[2] / '第99期_样片'
assert sys.argv[1:] == ['--work-id','ai-99-test']
h = hashlib.sha256((p / '发布包/验收/发布包验收.json').read_bytes()).hexdigest()
print(json.dumps(dict(result='PASS',workId=sys.argv[2],manifestSHA=h,root=str(p),sha256='%s')))
""" % SHA
        put(self.review, self.script.encode())
        for name in ('核对洞察.py', '交付终检.py'):
            put(self.home / name, b'import sys\nprint(sys.argv[1:])\n')
        for key, rel in SOURCE.items():
            put(self.root / rel, key.encode())
            put(self.stage / PACKAGE[key], key.encode())
        for key, data in [(MOVIE, VIDEO), (COVER, b'a' * 65536), (CARD, b'b' * 65535),
                          (CHECK + '/局部.jpg', b'c' * 66000), (COPY, b'text')]:
            put(self.stage / key, data)
            if archive.source_name(key):
                put(self.root / archive.source_name(key), data)
        put(self.stage / '发布包/保留.bin', b'other' * 20000)
        (self.stage / CHECK / '预留').mkdir()
        qa(self.root, self.home / '成片预检', self.root / '成片/样片.mp4', SOURCE)
        qa(self.stage, self.stage / CHECK, self.stage / MOVIE, PACKAGE)
        payload = {k: v for k, v in archive.inventory(self.stage).items() if not k.startswith(archive.QA)}
        plan = dict(series='AI 知识大赏', stage='仅备稿，未授权外发',
                    versions={'video': dict(type='video', file=MOVIE, subtitle=PACKAGE['subtitle']),
                              'gallery': dict(type='image_set', images=[CARD])},
                    channels={})
        channels = dict.fromkeys(archive.CHANNELS, 'prepared')
        desk = dict(workId=WORK, title='样片', channels=channels, materialKeys={}, copySha256=payload[COPY],
                    assets={k: payload[k] for k in [MOVIE, COVER]}, images=[dict(file=CARD, sha256=payload[CARD])])
        snap = dict(series=plan['series'], workId=WORK, stage='备稿核对', channels={})
        details = dict(width=1920, height=1080, durationSeconds=1)

        def entry(key):
            return dict(path=key, sha256=payload[key])

        for key in channels:
            gallery = key == 'wechat__image_set'
            item = dict(plan='发布', version='gallery' if gallery else 'video', text='稿', ai='声明')
            plan['channels'][key] = dict(item, covers=[] if gallery else [COVER])
            desk['materialKeys'][key] = 'key-' + key
            files = (dict(image=[entry(CARD)]) if gallery else
                     dict(video=[dict(entry(MOVIE), **details)], localSubtitle=entry(PACKAGE['subtitle']), cover=[entry(COVER)]))
            snap['channels'][key] = dict(item, blocked='', materialKey='key-' + key, files=files)
        build = dict(package=NAME, filesSha256=payload, inputHashes={'成片/样片.mp4': SHA},
                     media={'frames': 60}, directories=[CHECK + '/预留'], planWithoutWorkId=plan)
        put(self.trial / archive.BUILD, build)
        shutil.copytree(self.stage, self.release)
        shutil.rmtree(self.release / archive.QA)
        qa(self.release, self.release / CHECK, self.release / MOVIE, PACKAGE)
        put(self.release / archive.PLAN, dict(plan, workId=WORK))
        put(self.release / archive.DESK, desk)
        put(self.release / archive.SNAPSHOT, snap)
        files = archive.inventory(self.release)
        put(self.release / archive.MANIFEST, dict(filesSha256=files, fileCount=len(files), workId=WORK,
            machineChecksPassed=True, acceptancePassed=False, blackdetect=dict(sha256=SHA, frames=60, ranges=[]),
            sha256=SHA, frames=60, checks=COUNTS, pendingLinks=[], channels=channels,
            title='样片', bytes=len(VIDEO), images=1, **details))
        self.before = archive.inventory(self.trial)
        self.sealed = archive.inventory(self.release)

    def finish(self, **kwargs):
        return archive.run(self.root, WORK, finish=True, **kwargs)

    def restore(self, batch):
        return archive.run(self.root, WORK, restore_batch=batch)

    def test_default_read_only_auto_archive_idempotent_and_restorable(self):
        plan = archive.run(self.root, WORK)
        self.assertEqual((plan['result'], plan['eligible'], plan['reclaimedFiles']), ('plan', 3, 0))
        self.assertFalse(self.ledger.exists())
        self.assertEqual(archive.stage_evidence(self.root, self.release), self.stage / CHECK)
        done = self.finish()
        self.assertEqual((done['reclaimedFiles'], done['reclaimedBytes']), (3, len(VIDEO) + 65536 + 66000))
        self.assertFalse(self.trial.exists())
        folder = self.ledger / done['batch']
        info = archive.load(folder / archive.DONE)
        self.assertEqual(info['removed'][MOVIE], dict(sha256=SHA, bytes=len(VIDEO), source='成片/样片.mp4'))
        self.assertEqual(archive.stage_evidence(self.root, self.release), folder / '试装' / NAME / CHECK)
        self.assertTrue((folder / '试装' / NAME / CARD).is_file())
        again = self.finish()
        self.assertEqual((again['result'], again['reclaimedFiles']), ('already_archived', 0))
        self.assertEqual(archive.inventory(self.release), self.sealed)
        self.restore(done['batch'])
        self.assertEqual(archive.inventory(self.trial), self.before)
        self.assertTrue((self.stage / CHECK / '预留').is_dir())
        with self.assertRaisesRegex(ValueError, '禁止覆盖'):
            self.restore(done['batch'])
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_formal_replacement_and_missing_release_fall_back_to_original_sources(self):
        batch = self.finish()['batch']
        put(self.release / MOVIE, b'new version')
        (self.release / COVER).unlink()
        self.restore(batch)
        self.assertEqual(archive.inventory(self.trial), self.before)
        self.assertEqual((self.release / MOVIE).read_bytes(), b'new version')

    def test_no_matching_source_never_installs_a_partial_restore(self):
        batch = self.finish()['batch']
        put(self.release / MOVIE, b'new version')
        put(self.root / '成片/样片.mp4', b'other version')
        with self.assertRaises(ValueError):
            self.restore(batch)
        self.assertFalse(self.trial.exists())
        self.assertFalse(list(self.home.glob('.wb-restore-*')))

    def test_review_must_bind_work_manifest_root_and_video(self):
        for key in ("'PASS'", 'manifestSHA=h', 'root=str(p)', 'workId=sys.argv[2]', "sha256='" + SHA + "'"):
            with self.subTest(key=key):
                put(self.review, self.script.replace(key, key.split('=')[0] + "='bad'" if '=' in key else "'FAIL'").encode())
                with self.assertRaisesRegex(ValueError, '独立终检'):
                    self.finish()
                self.assertFalse(self.ledger.exists())
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_desk_stops_at_failed_readback_or_seal_and_then_runs_in_order(self):
        log = self.root / 'steps.txt'
        scripts = [self.home / '核对洞察.py', self.home / '交付终检.py', self.review]
        for failed in range(4):
            log.unlink(missing_ok=True)
            for i, path in enumerate(scripts):
                script = "import sys\nwith open('steps.txt','a') as log: print(' '.join(sys.argv[1:]), file=log)\n"
                if failed == i:
                    script += 'sys.exit(2)\n'
                put(path, (script + (self.script if i == 2 else '')).encode())
            if failed < 3:
                with self.assertRaises(subprocess.CalledProcessError):
                    archive.run(self.root, WORK, desk=True)
                self.assertFalse(self.ledger.exists())
                self.assertEqual(archive.inventory(self.trial), self.before)
            else:
                self.assertEqual(archive.run(self.root, WORK, desk=True)['result'], 'archived')
            self.assertEqual(log.read_text().splitlines(), [f'--live --formal --work-id {WORK}', '--formal',
                                                           f'--work-id {WORK}'][:failed + 1])

    def test_changed_source_package_stage_and_extra_entries(self):
        for path in [self.stage / MOVIE, self.release / COVER, self.root / '封面/cover_3x4.png',
                     self.stage / archive.QA / 'report.json', self.stage / '多出.txt', self.trial / '备忘录.txt']:
            with self.subTest(path=path):
                old = path.read_bytes() if path.exists() else None
                put(path, b'edited')
                with self.assertRaises((ValueError, OSError)):
                    self.finish()
                self.assertFalse(self.ledger.exists())
                self.assertEqual(path.read_bytes(), b'edited')
                path.unlink() if old is None else put(path, old)
        (self.stage / '新目录').mkdir()
        with self.assertRaisesRegex(ValueError, '额外目录'):
            self.finish()
        self.assertFalse(self.ledger.exists())

    def test_qa_or_desk_failure_even_with_rehashed_manifest(self):
        seal = self.release / archive.MANIFEST
        for rel, key, value in [(archive.DESK, 'assets', {}), (archive.DESK, 'images', []),
                                (archive.SNAPSHOT, 'channels', {}), (archive.QA + 'report.json', 'machineChecksPassed', False),
                                (archive.QA + '黑帧检查.json', 'ranges', [[0, 1]])]:
            with self.subTest(name=rel, key=key):
                path = self.release / rel
                saved = path.read_bytes()
                put(path, {**archive.load(path), key: value})
                manifest = archive.load(seal)
                manifest['filesSha256'][rel] = archive.digest(path)
                put(seal, manifest)
                with self.assertRaises(ValueError):
                    self.finish()
                put(path, saved)
                manifest['filesSha256'][rel] = archive.digest(path)
                put(seal, manifest)
                self.assertFalse(self.ledger.exists())

    def test_held_or_historical_stage_is_protected(self):
        marker = self.home / '保留试装'
        marker.touch()
        self.assertEqual(self.finish()['result'], 'protected')
        marker.unlink()
        index = self.root.parents[1] / '下期' / '往期核对' / '存档' / '基线.json'
        put(index, {'path': str(self.stage / MOVIE)})
        self.assertEqual(archive.run(self.root, WORK)['result'], 'protected')
        index.write_text(json.dumps({'path': str(self.stage / MOVIE)}, ensure_ascii=True), encoding='utf-8')
        self.assertIn('基线.json', self.finish()['references'][0])
        self.assertFalse(self.ledger.exists())
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_bad_identity_and_unsafe_paths(self):
        with self.assertRaises(ValueError):
            archive.run(self.root, 'different', finish=True)
        for part in ('../x', 'c:/two', '/x', 'a//b', 'link\\x', 'x.', 'x ', 'NUL.txt', 'x:stream', 'a/../file'):
            with self.subTest(part=part), self.assertRaises(ValueError):
                archive.relative(part)
        with self.assertRaises(ValueError):
            self.restore('../bad')
        with self.assertRaises(ValueError):
            archive.hashes({'one': SHA, 'ONE': SHA})
        put(self.trial / archive.BUILD, b'{"package":"a","package":"b"}')
        with self.assertRaisesRegex(ValueError, '重复字段'):
            self.finish()
        self.assertFalse(self.ledger.exists())

    def test_hardlink_and_junction_keep_external_files(self):
        outside = self.root.parent / '旁边'
        outside.mkdir()
        saved = outside / '原片.mp4'
        os.link(self.stage / MOVIE, saved)
        with self.assertRaises(ValueError):
            self.finish()
        saved.unlink()
        put(saved, b'keep')
        link = self.stage / '链接'
        if os.name == 'nt':
            subprocess.run(['cmd.exe', '/d', '/c', 'mklink', '/J', link, outside], capture_output=True, check=True)
        else:
            link.symlink_to(outside, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.finish()
        self.assertEqual(saved.read_bytes(), b'keep')
        self.assertFalse(self.ledger.exists())

    def test_interrupted_after_first_removal_can_resume_without_double_counting(self):
        real_unlink = Path.unlink
        deleted = []

        def interrupt(path, *args, **kwargs):
            if deleted:
                raise OSError('simulated interruption')
            deleted.append(path.stat().st_size)
            real_unlink(path, *args, **kwargs)

        with patch.object(Path, 'unlink', interrupt), self.assertRaises(OSError):
            self.finish()
        batch, = self.ledger.iterdir()
        self.assertTrue((batch / archive.PENDING).exists())
        self.assertFalse((batch / archive.DONE).exists())
        self.assertEqual(archive.inventory(self.release), self.sealed)
        done = self.finish()
        self.assertEqual(done['batch'], batch.name)
        self.assertEqual(done['reclaimedFiles'], 2)
        self.assertEqual(done['reclaimedBytes'] + deleted[0], done['eligibleBytes'])
        self.restore(batch.name)
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_interrupted_move_reuses_receipt_and_can_restore_mid_batch(self):
        with patch.object(Path, 'rename', side_effect=OSError('busy')), self.assertRaises(OSError):
            self.finish()
        batch, = self.ledger.iterdir()
        self.assertEqual(archive.inventory(self.trial), self.before)
        with patch.object(Path, 'unlink', side_effect=OSError('busy')), self.assertRaises(OSError):
            self.finish()
        self.assertEqual(list(self.ledger.iterdir()), [batch])
        self.restore(batch.name)
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_preserved_qa_is_verified_on_lookup_or_restore(self):
        batch = self.finish()['batch']
        folder = archive.stage_evidence(self.root, self.release)
        put(folder / '白板QA/report.json', {})
        with self.assertRaises(ValueError):
            archive.stage_evidence(self.root, self.release)
        with self.assertRaises(ValueError):
            self.restore(batch)
        self.assertFalse(self.trial.exists())

    def test_old_batch_matches_seal_after_reverting_a_later_delivery(self):
        first = self.finish()['batch']
        seal = self.release / archive.MANIFEST
        saved = seal.read_bytes()
        self.restore(first)
        put(seal, {**archive.load(seal), 'checkedAt': 'second'})
        second = self.finish()['batch']
        self.assertNotEqual(first, second)
        self.assertEqual(archive.run(self.root, WORK)['batch'], second)
        put(seal, saved)
        self.assertEqual(archive.run(self.root, WORK)['batch'], first)
        self.assertTrue(archive.stage_evidence(self.root, self.release).is_relative_to(self.ledger / first))
        put(self.stage / '下一轮.json', {})
        self.assertTrue(archive.stage_evidence(self.root, self.release).is_relative_to(self.ledger / first))
        with self.assertRaisesRegex(ValueError, '禁止覆盖'):
            self.restore(second)

    def test_pending_links_incomplete_trial_and_forged_source(self):
        seal = self.release / archive.MANIFEST
        saved = seal.read_bytes()
        put(seal, {**archive.load(seal), 'pendingLinks': [archive.MANIFEST]})
        self.assertEqual(archive.run(self.root, WORK)['result'], 'protected')
        put(seal, saved)
        (self.stage / COVER).unlink()
        with self.assertRaises(ValueError):
            self.finish()
        self.assertFalse(self.ledger.exists())
        shutil.copyfile(self.release / COVER, self.stage / COVER)
        batch = self.finish()['batch']
        path = self.ledger / batch / archive.DONE
        obj = archive.load(path)
        obj['removed'][MOVIE]['source'] = '../outside.mp4'
        put(path, obj)
        with self.assertRaisesRegex(ValueError, '来源记录'):
            self.restore(batch)
        self.assertFalse(self.trial.exists())

    def test_new_hold_during_review_leaves_live_stage(self):
        put(self.review, (self.script + "\nPath('封装/保留试装').touch()\n").encode())
        self.assertEqual(self.finish()['result'], 'protected')
        self.assertEqual(archive.inventory(self.trial), self.before)
        self.assertFalse(self.ledger.exists())

    def test_retry_sharing_violation_does_not_overwrite_new_destination(self):
        destination = self.home / '占用'
        busy = PermissionError('busy')
        busy.winerror = 5
        with patch.object(Path, 'rename', side_effect=busy) as rename, \
                patch.object(archive.time, 'sleep', side_effect=lambda _: destination.mkdir()):
            with self.assertRaisesRegex(ValueError, '已存在'):
                archive.move_new(self.trial, destination)
        self.assertEqual(rename.call_count, 1)
        self.assertEqual(archive.inventory(self.trial), self.before)

    def test_retry_of_temporary_sharing_violation_and_persistent_failure(self):
        destination = self.home / '测试移动'
        busy = PermissionError('sharing violation')
        busy.winerror = 32
        rename = Path.rename
        attempts = []

        def temporary(source, target):
            attempts.append(source)
            if len(attempts) == 1:
                raise busy
            return rename(source, target)

        with patch.object(Path, 'rename', temporary), patch.object(archive.time, 'sleep'):
            archive.move_new(self.trial, destination)
        self.assertEqual(len(attempts), 2)
        self.assertEqual(archive.inventory(destination), self.before)
        with patch.object(Path, 'rename', side_effect=busy) as attempt, patch.object(archive.time, 'sleep'):
            with self.assertRaises(PermissionError):
                archive.move_new(destination, self.trial)
        self.assertGreater(attempt.call_count, 1)
        self.assertFalse(self.trial.exists())
        self.assertEqual(archive.inventory(destination), self.before)

    def test_retry_never_moves_a_replacement_source(self):
        destination, original = self.home / '目标', self.home / '原试装'
        busy = PermissionError('busy')
        busy.winerror = 33

        def swap(_):
            os.rename(self.trial, original)
            self.trial.mkdir()
            put(self.trial / '手稿.txt', b'changed')

        with patch.object(Path, 'rename', side_effect=busy) as rename, patch.object(archive.time, 'sleep', swap):
            with self.assertRaisesRegex(ValueError, '替换'):
                archive.move_new(self.trial, destination)
        self.assertEqual(rename.call_count, 1)
        self.assertEqual(archive.inventory(original), self.before)
        self.assertFalse(destination.exists())
        self.assertEqual((self.trial / '手稿.txt').read_bytes(), b'changed')

    def test_snapshot_must_match_the_actual_channel_attachments(self):
        snap = self.release / archive.SNAPSHOT
        record, seal = archive.load(snap), self.release / archive.MANIFEST
        record['channels']['xhs']['files']['cover'][0]['sha256'] = SHA
        put(snap, record)
        manifest = archive.load(seal)
        manifest['filesSha256'][archive.SNAPSHOT] = archive.digest(snap)
        put(seal, manifest)
        with self.assertRaisesRegex(ValueError, '备稿附件'):
            self.finish()
        self.assertEqual(archive.inventory(self.trial), self.before)
        self.assertFalse(self.ledger.exists())

    def test_cli_default_and_bad_identifier(self):
        cmd = [sys.executable, '-B', '-X', 'utf8', archive.__file__, self.root, '--work-id']
        run = subprocess.run([*cmd, WORK], capture_output=True, check=True)
        self.assertEqual(json.loads(run.stdout)['result'], 'plan')
        run = subprocess.run([*cmd, 'wrong', '--finish'], capture_output=True)
        self.assertEqual(run.returncode, 1)
        self.assertFalse(self.ledger.exists())


if __name__ == '__main__':
    unittest.main()
