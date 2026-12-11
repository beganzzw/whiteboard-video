"""CLI regression tests. Run: python -m unittest discover -s tests -v.

Requires Python 3.11+, Pillow, ffmpeg and ffprobe on PATH. All media and
JSON fixtures are generated in temporary directories; no private assets needed.
"""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


CHECKER = Path(__file__).resolve().parents[1] / 'lib' / 'quality-check.py'


class QualityCheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            import PIL.Image  # noqa: F401
        except ImportError as exc:
            raise unittest.SkipTest('Pillow is required') from exc
        for executable in ('ffmpeg', 'ffprobe'):
            if shutil.which(executable) is None:
                raise unittest.SkipTest(f'{executable} is required on PATH')

        workspace = tempfile.TemporaryDirectory(prefix='quality-check-')
        cls.addClassCleanup(workspace.cleanup)
        cls.workspace = Path(workspace.name)
        cls.video = cls.workspace / 'fixture.mp4'
        result = subprocess.run(
            ['ffmpeg', '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
             '-f', 'lavfi', '-i', 'color=c=white:s=160x90:r=25',
             '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=48000',
             '-t', '2', '-c:v', 'mpeg4', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', str(cls.video)],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=60,
        )
        if result.returncode:
            raise RuntimeError(f'Could not generate test video: {result.stderr}')

    def setUp(self):
        case = tempfile.TemporaryDirectory(dir=self.workspace)
        self.addCleanup(case.cleanup)
        self.root = Path(case.name)
        self.config_path = self.root / 'config.json'
        self.report_path = self.root / 'output' / 'report.json'
        self.config = {
            'video': '../fixture.mp4',
            'timing': 'timing.json',
            'output': 'output',
            'wordToleranceSeconds': 0.1,
        }
        self.timing = {
            'duration': 2,
            'fps': 25,
            'totalFrames': 50,
            'captions': [
                {'text': 'Alpha', 'start': 0.2, 'end': 0.6},
                {'text': 'Beta', 'start': 1.1, 'end': 1.5},
            ],
            'scenes': [{
                'id': 'scene-1', 'start': 0, 'end': 2,
                'lines': [
                    {'text': 'Alpha', 'start': 0.2, 'end': 0.6},
                    {'text': 'Beta', 'start': 1.1, 'end': 1.5},
                ],
                'words': [
                    {'text': 'Alpha', 'start': 0.2, 'end': 0.6},
                    {'text': 'Beta', 'start': 1.1, 'end': 1.5},
                ],
            }],
        }

    @staticmethod
    def write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def write_inputs(self):
        self.write_json(self.config_path, self.config)
        self.write_json(self.root / self.config['timing'], self.timing)

    def run_checker(self):
        return subprocess.run(
            [sys.executable, str(CHECKER), '--config', str(self.config_path)],
            cwd=self.root, capture_output=True, text=True, encoding='utf-8',
            errors='replace', timeout=60,
        )

    def assert_exit(self, result, expected):
        self.assertEqual(result.returncode, expected,
                         f'stdout:\n{result.stdout}\nstderr:\n{result.stderr}')

    def report(self):
        return json.loads(self.report_path.read_text(encoding='utf-8'))

    def assert_check(self, report, check_id, status):
        matches = [check for check in report['checks'] if check['id'] == check_id]
        self.assertEqual(len(matches), 1, f'Missing or duplicate check: {check_id}')
        self.assertEqual(matches[0]['status'], status, matches[0])

    def test_valid_video_requires_manual_review(self):
        self.write_inputs()
        self.assert_exit(self.run_checker(), 0)
        report = self.report()
        self.assertEqual(report['overall'], 'needs_review')
        self.assertIs(report['machineChecksPassed'], True)
        self.assertIs(report['acceptancePassed'], False)
        self.assert_check(report, 'audio_non_silent', 'pass')
        self.assert_check(report, 'line_word_alignment', 'pass')

    def test_lines_shifted_within_scene_fail_word_alignment(self):
        for line in self.timing['scenes'][0]['lines']:
            line['start'] += 0.3
            line['end'] += 0.3
        self.write_inputs()
        self.assert_exit(self.run_checker(), 1)
        self.assert_check(self.report(), 'line_word_alignment', 'fail')

    def test_shifted_captions_fail_with_unchanged_lines_and_words(self):
        for caption in self.timing['captions']:
            caption['start'] += 0.3
            caption['end'] += 0.3
        self.write_inputs()
        self.assert_exit(self.run_checker(), 1)
        self.assertIs(self.report()['machineChecksPassed'], False)

    def test_missing_words_require_review(self):
        del self.timing['scenes'][0]['words']
        self.write_inputs()
        self.assert_exit(self.run_checker(), 0)
        report = self.report()
        self.assert_check(report, 'line_word_alignment', 'needs_review')
        self.assertEqual(report['overall'], 'needs_review')
        self.assertIs(report['acceptancePassed'], False)

    def test_missing_video_is_input_error(self):
        self.config['video'] = 'missing.mp4'
        self.write_inputs()
        self.assert_exit(self.run_checker(), 2)

    def test_report_cannot_overwrite_timing_input(self):
        self.config['timing'] = 'output/report.json'
        self.write_inputs()
        original = self.report_path.read_bytes()
        result = self.run_checker()
        with self.subTest('exit code'):
            self.assert_exit(result, 2)
        with self.subTest('input bytes preserved'):
            self.assertEqual(self.report_path.read_bytes(), original)

    def test_invalid_rerun_cannot_leave_successful_report(self):
        self.write_inputs()
        self.assert_exit(self.run_checker(), 0)
        self.assertIs(self.report()['machineChecksPassed'], True)
        (self.root / self.config['timing']).write_text('{', encoding='utf-8')
        self.assert_exit(self.run_checker(), 2)
        if self.report_path.exists():
            self.assertIsNot(self.report().get('machineChecksPassed'), True)

    def test_missing_video_field_rerun_cannot_leave_successful_report(self):
        self.write_inputs()
        self.assert_exit(self.run_checker(), 0)
        self.assertIs(self.report()['machineChecksPassed'], True)
        del self.config['video']
        self.write_json(self.config_path, self.config)
        self.assert_exit(self.run_checker(), 2)
        if self.report_path.exists():
            self.assertIsNot(self.report().get('machineChecksPassed'), True)

    def test_out_of_order_middle_word_is_input_error(self):
        self.timing['captions'] = [
            {'text': 'Alpha Beta Gamma', 'start': 0.2, 'end': 0.8},
        ]
        scene = self.timing['scenes'][0]
        scene['lines'] = [
            {'text': 'Alpha Beta Gamma', 'start': 0.2, 'end': 0.8},
        ]
        scene['words'] = [
            {'text': 'Alpha', 'start': 0.2, 'end': 0.4},
            {'text': 'Beta', 'start': 1.5, 'end': 1.6},
            {'text': 'Gamma', 'start': 0.6, 'end': 0.8},
        ]
        self.write_inputs()
        self.assert_exit(self.run_checker(), 2)

    def test_nan_tolerances_are_input_errors(self):
        # Valid JSON containing a string also exercises conversion to float NaN.
        for key in ('durationToleranceSeconds', 'wordToleranceSeconds'):
            with self.subTest(tolerance=key):
                self.config.pop('durationToleranceSeconds', None)
                self.config['wordToleranceSeconds'] = 0.1
                self.config[key] = 'NaN'
                self.write_inputs()
                self.assert_exit(self.run_checker(), 2)


if __name__ == '__main__':
    unittest.main()
