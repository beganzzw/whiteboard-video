"""Check a delivered video using an explicit JSON config. Requires FFmpeg/ffprobe and Pillow.

Paths are relative to the config. Exit 0: machine checks passed (manual review may remain);
1: check failed; 2: invalid/missing inputs. Never treats image heuristics as full acceptance.
"""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import unicodedata

from PIL import Image, ImageChops


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def norm(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum())


def command(args):
    return subprocess.run(args, capture_output=True, check=True)


def run(config_path):
    cfg = load(config_path)
    root = config_path.parent
    resolve = lambda value: (root / value).resolve()
    output = resolve(cfg.get('output', 'qa'))
    protected = {config_path}
    for key in ('video', 'timing'):
        if key in cfg:
            protected.add(resolve(cfg[key]))
    if output in protected or (output / 'report.json').resolve() in protected:
        raise ValueError('输出目录或报告与输入文件冲突')
    output.mkdir(parents=True, exist_ok=True)
    # A failed rerun must not leave the previous run's successful report in place.
    (output / 'report.json').unlink(missing_ok=True)
    video, timing_path = resolve(cfg['video']), resolve(cfg['timing'])
    for path in protected:
        if not path.is_file():
            raise ValueError(f'输入不存在：{path}')
    inputs = {k: {'path': str(p), 'sha256': digest(p)} for k, p in
              [('config', config_path), ('video', video), ('timing', timing_path)]}
    profile = cfg.get('profile', {})
    safe = profile.get('subtitleSafeTop')
    if safe is not None:
        profile['subtitleSafeTop'] = float(safe)
        if not 0 <= profile['subtitleSafeTop'] <= 1:
            raise ValueError('subtitleSafeTop 应为 0..1 的归一化坐标')
    evidence = output / 'evidence' / inputs['video']['sha256'][:16]
    evidence.mkdir(parents=True, exist_ok=True)
    checks = []

    def add(key, status, detail, **extra):
        checks.append({'id': key, 'status': status, 'detail': detail, **extra})

    raw = command(['ffprobe', '-v', 'error', '-show_streams', '-show_format', '-of', 'json', str(video)])
    probe = json.loads(raw.stdout)
    stream = next(s for s in probe['streams'] if s['codec_type'] == 'video')
    width, height = stream['width'], stream['height']
    duration = float(stream.get('duration') or probe['format']['duration'])
    fps_a, fps_b = map(int, stream['r_frame_rate'].split('/'))
    fps = fps_a / fps_b
    if not math.isfinite(duration) or duration <= 0 or fps <= 0:
        raise ValueError('无效的视频时长或帧率')
    audio = next((s for s in probe['streams'] if s['codec_type'] == 'audio'), None)
    add('audio_stream', 'pass' if audio else 'fail', '实际 MP4 音轨存在' if audio else '实际 MP4 无音轨')
    try:
        command(['ffmpeg', '-v', 'error', '-xerror', '-i', str(video), '-f', 'null', '-'])
        add('full_decode', 'pass', '实际交付 MP4 全片解码完成，无解码错误')
    except subprocess.CalledProcessError as err:
        add('full_decode', 'fail', err.stderr.decode('utf-8', 'replace')[-1600:])

    timing = load(timing_path)
    expected_duration = float(timing['duration'])
    tolerance = float(cfg.get('durationToleranceSeconds', 1 / fps + 0.001))
    word_tolerance = float(cfg.get('wordToleranceSeconds', 0.25))
    if not all(math.isfinite(t) and t >= 0 for t in (tolerance, word_tolerance)):
        raise ValueError('时间容差必须为非负有限数')
    actual_frames = int(stream['nb_frames']) if stream.get('nb_frames', '').isdigit() else None
    frame_ok = actual_frames is None or actual_frames == int(timing['totalFrames'])
    match = abs(duration - expected_duration) <= tolerance and abs(fps - float(timing['fps'])) < 0.001 and frame_ok
    add('timeline_matches_media', 'pass' if match else 'fail',
        '实测时长/帧率/可用帧数与时间轴对照；不证明画面和音轨的语义归属',
        actual={'duration': duration, 'fps': fps, 'frames': actual_frames},
        expected={'duration': expected_duration, 'fps': timing['fps'], 'frames': timing['totalFrames']})

    if audio:
        measured = command(['ffmpeg', '-hide_banner', '-nostdin', '-i', str(video), '-vn', '-af',
                            'loudnorm=I=-15:TP=-2:LRA=9:print_format=json', '-f', 'null', '-'])
        log = measured.stderr.decode('utf-8', 'replace')
        loudness = json.loads(log[log.rindex('{'):log.rindex('}') + 1])
        level, peak = float(loudness['input_i']), float(loudness['input_tp'])
        add('audio_non_silent', 'pass' if math.isfinite(level) and math.isfinite(peak) else 'fail',
            '实际 MP4 的综合响度与真峰值；不代替口播回读/试听', integratedLUFS=str(level), truePeakDBTP=str(peak))

    captions = timing.get('captions', [])
    problems = []
    previous_end = 0
    for i, caption in enumerate(captions):
        start, end = float(caption['start']), float(caption['end'])
        if not (math.isfinite(start) and math.isfinite(end) and 0 <= start < end <= duration + tolerance):
            problems.append({'caption': i, 'issue': '字幕区间超出实际媒体或无效'})
        if start < previous_end - 0.001:
            problems.append({'caption': i, 'issue': '字幕重叠/逆序'})
        previous_end = end
    add('caption_intervals', 'fail' if problems else ('pass' if captions else 'needs_review'),
        '检查时间轴字幕的时段范围/顺序/重叠；不证明烧录字幕的实际位置', count=len(captions), problems=problems)

    # Compare each complete line to its own matched word window, not a whole-scene envelope.
    offset_local = cfg.get('sceneTimesAreLocal', False)
    if not isinstance(offset_local, bool):
        raise ValueError('sceneTimesAreLocal 必须为 JSON 布尔值')
    rows, unmatched, timing_errors = [], [], []
    for scene in timing.get('scenes', []):
        words, lines = scene.get('words', []), scene.get('lines', [])
        sid = scene['id']
        if not words or not lines:
            unmatched.append({'scene': sid, 'reason': '缺少逐词时标或分句'})
            continue
        letters = []
        shift = float(scene['start']) if offset_local else 0
        previous_start, previous_end = -math.inf, -math.inf
        scene_a, scene_b = float(scene['start']), float(scene['end'])
        for word in words:
            units = norm(word['text'])
            a, b = float(word['start']) + shift, float(word['end']) + shift
            if not (math.isfinite(a) and math.isfinite(b) and a <= b
                    and a >= previous_start and b >= previous_end
                    and max(0, scene_a) - 0.001 <= a <= b <= min(scene_b, duration) + 0.001):
                raise ValueError(f'{sid} 词时标无效、逆序或超出场景/媒体范围')
            previous_start, previous_end = a, b
            for i, char in enumerate(units):
                letters.append((char, a + (b-a)*i/len(units), a + (b-a)*(i+1)/len(units)))
        text = ''.join(c for c, _, _ in letters)
        wanted = ''.join(norm(line['text']) for line in lines)
        if text != wanted:
            unmatched.append({'scene': sid, 'reason': '分句正文与词时标文字不完全一致；未猜测字符归属'})
            continue
        cursor = 0
        for line in lines:
            n = len(norm(line['text']))
            if not n:
                continue
            a, b = float(line['start']) + shift, float(line['end']) + shift
            matched = letters[cursor:cursor+n]
            word_a = min(char[1] for char in matched)
            word_b = max(char[2] for char in matched)
            cursor += n
            inside_scene = scene_a - 0.001 <= a < b <= scene_b + 0.001
            error = max(abs(a-word_a), abs(b-word_b))
            row = {'scene': sid, 'text': line['text'], 'caption': [a, b],
                   'matchedWordWindow': [word_a, word_b], 'maxBoundaryError': round(error, 6),
                   'insideScene': inside_scene}
            rows.append(row)
            if error > word_tolerance or not inside_scene:
                timing_errors.append(row)
    add('line_word_alignment', 'fail' if timing_errors else ('needs_review' if unmatched or not rows else 'pass'),
        '逐句匹配正文后比较该句首末词边界；字幕对齐不等于动态图形词点正确',
        tolerance=word_tolerance, matchedLines=len(rows), unmatched=unmatched, problems=timing_errors, rows=rows)

    if captions and timing.get('scenes'):
        expected_lines = []
        for scene in timing['scenes']:
            shift = float(scene['start']) if offset_local else 0
            expected_lines.extend((norm(line['text']), float(line['start']) + shift, float(line['end']) + shift)
                                  for line in scene.get('lines', []))
        caption_lines = [(norm(c['text']), float(c['start']), float(c['end'])) for c in captions]
        text_match = [t[0] for t in expected_lines] == [t[0] for t in caption_lines]
        time_match = len(expected_lines) == len(caption_lines) and all(
            abs(a[1]-b[1]) <= 0.001 and abs(a[2]-b[2]) <= 0.001
            for a, b in zip(expected_lines, caption_lines))
        add('caption_text_matches_lines', 'pass' if text_match and time_match else 'fail',
            '时间轴 captions 与 scenes.lines 的文本、顺序及起止时标一致性',
            textMatches=text_match, timesMatch=time_match)

    # Always decode frames from current video; never reuse an old image on filename alone.
    def capture(seconds, name, thumb=False):
        dest = evidence / name
        if dest.resolve() in protected:
            raise ValueError(f'抽帧输出与输入文件冲突：{dest}')
        dest.unlink(missing_ok=True)
        command(['ffmpeg', '-v', 'error', '-y', '-ss', str(seconds), '-i', str(video), '-frames:v', '1', str(dest)])
        with Image.open(dest) as opened:
            img = opened.convert('RGB')
        if thumb:
            img = img.resize((480, round(height*480/width)), Image.Resampling.LANCZOS)
            img.save(dest)
        return img, str(dest.relative_to(output))

    # Normalized boxes allow the same checker to support horizontal and vertical exports.
    paper = tuple(profile.get('paperRGB', [251, 249, 242]))
    boxes = {k: profile[k] for k in ('brandBox', 'actorBox') if k in profile}
    if boxes:
        img, file = capture(min(0.5, duration/2), 'opening.png')
        ratios = {}
        for name, box in boxes.items():
            x, y, w, h = map(float, box)
            if not (0 <= x < 1 and 0 <= y < 1 and w > 0 and h > 0 and x+w <= 1 and y+h <= 1):
                raise ValueError(f'归一化矩形无效：{name}')
            crop = img.crop((round(x*width), round(y*height), round((x+w)*width), round((y+h)*height)))
            diff = ImageChops.difference(crop, Image.new('RGB', crop.size, paper))
            pixels = list(diff.get_flattened_data() if hasattr(diff, 'get_flattened_data') else diff.getdata())
            ratios[name] = sum(sum(p) > 36 for p in pixels) / len(pixels)
        add('opening_region_ink', 'needs_review', '仅统计指定区域与纸底的差异；图案存在不能证明品牌可辨',
            ratios=ratios, evidence=file)
    else:
        add('opening_region_ink', 'skipped', '未配置 brandBox / actorBox')
    if 'actorBox' in profile and 'subtitleSafeTop' in profile:
        _, y, _, h = profile['actorBox']
        safe = profile['subtitleSafeTop']
        add('declared_slot_separation', 'pass' if y+h <= safe else 'fail',
            '仅配置几何关系；未检查实际字幕/讲师/图形的绘制边界', actorBottom=y+h, subtitleSafeTop=safe)
    else:
        add('declared_slot_separation', 'skipped', '未配置讲师区和字幕安全线')

    evidence_files = []
    for label, second in [('first', min(0.5, duration/2)), ('middle', duration/2), ('last', max(0, duration-0.1))]:
        _, file = capture(second, label+'-480.png', thumb=True)
        evidence_files.append({'time': second, 'file': file})
    add('thumbnail_readability', 'needs_review', '已从实际 MP4 导出 480px 宽全幅；逐字可读性需目视，不能仅按墨迹行数通过', evidence=evidence_files)
    add('motion_word_cues', 'needs_review', '按实际录音逐处连续回看图形初/中/终；本工具没有图形实际入场帧取证，未自动判通过')
    add('actual_layout_bounds', 'needs_review', '实际卡片文字/字幕/讲师重叠需绘制边界或 DOM 取证；配置槽位无法代替')
    add('outro_speech_and_picture', 'needs_review', '从本期审定片尾原文核对实际 MP4 口播、字幕、系列名、告别和自然淡出')

    # Input mutation during a run invalidates the report.
    changed = [key for key, entry in inputs.items() if digest(Path(entry['path'])) != entry['sha256']]
    add('inputs_unchanged', 'fail' if changed else 'pass', '核对前后输入 SHA-256 一致', changed=changed)
    counts = dict(Counter(c['status'] for c in checks))
    failed = counts.get('fail', 0) > 0
    report = {'schemaVersion': 1, 'checkedAt': datetime.now().astimezone().isoformat(timespec='seconds'),
              'inputs': inputs, 'media': {'width': width, 'height': height, 'duration': duration, 'fps': fps},
              'checks': checks, 'counts': counts, 'machineChecksPassed': not failed,
              'overall': 'failed' if failed else 'needs_review',
              'acceptancePassed': False,
              'scope': '机器检查与取证。未将目视、试听、动态图形词点或阅读理解判为自动通过。'}
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    for check in checks:
        print(f"[{check['status']}] {check['id']}: {check['detail']}")
    print('报告：', output / 'report.json')
    print('机器项完成，人工项待核对。' if not failed else '存在机器检查失败项。')
    return 1 if failed else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', required=True, type=Path)
    args = parser.parse_args()
    try:
        return run(args.config.resolve())
    except (ValueError, KeyError, TypeError, OSError, StopIteration, subprocess.CalledProcessError) as err:
        print(f'输入或执行错误：{type(err).__name__}: {err}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
