"""Preview a trusted 60 fps Canvas project. Requires Node.js and Pillow."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile

from PIL import Image


def require(ok, message):
    if not ok:
        raise ValueError(message)


def checked_stat(path, directory=False):
    s = path.lstat()
    # Python 3.11 has no Path.is_junction(). A Windows junction can look like a directory.
    reparse = getattr(s, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    valid = stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1
    require(valid and not reparse and (not directory or path.resolve(strict=True) == path),
            f'拒绝链接或异常路径 {path}')
    return s


def new_run(root, mode):
    checked_stat(root, directory=True)
    for script in ('渲染.cjs', '预看.py'):
        checked_stat(root / script)
    parent = root
    for name in ('检查调试', '试镜'):
        parent /= name
        parent.mkdir(exist_ok=True)
        checked_stat(parent, directory=True)
    return Path(tempfile.mkdtemp(dir=parent, prefix=mode + '-'))


def check_run(folder, original):
    require(os.path.samestat(checked_stat(folder, directory=True), original), '试镜目录被替换')


def signature(path):
    s = checked_stat(path)
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def inventory(folder, original):
    check_run(folder, original)
    return {path.name: signature(path) for path in folder.iterdir()}


def metadata(path, mode, values, report, cuts):
    rows = json.loads(path.read_text(encoding='utf-8-sig'))
    require(isinstance(rows, list) and rows, f'{path.name} 缺少帧记录')
    frames, issues = [], []
    for i, row in enumerate(rows):
        require(isinstance(row, dict) and type(row.get('frame')) is int and row['frame'] >= 0
                and isinstance(row.get('errors'), list), f'{path.name} 第 {i+1} 条帧记录无效')
        frames.append(row['frame'])
        if row['errors']:
            issues.append(row['frame'])
    report.update(samples=len(rows), frames=len(set(frames)), errorFrames=issues)
    if mode == 'board':
        shots = list(map(int, values)) if values else range(len(cuts) - 1)
        fractions = (.08, .31, .5, .73, .951)
        require(len(rows) == len(fractions) * len(shots), 'board 每镜应有 5 条记录')
        for i, row in enumerate(rows):
            index, sample = divmod(i, len(fractions))
            shot = shots[index]
            require(shot < len(cuts) - 1 and type(row.get('shot')) is int and row['shot'] == shot,
                    '镜号与请求或时间表不符')
            start, end = cuts[shot:shot + 2]
            require(frames[i] == int(start + fractions[sample] * (end - start)), '帧号或采样次序与时间表不符')
    else:
        # Match Math.round for nonnegative times, including half frames.
        wanted = [int(f) + (f % 1 >= .5) for f in (float(v) * 60 for v in values)]
        require(frames == wanted and max(frames) < cuts[-1], 'still 帧号与请求时间不符')
    return [f'{n}.jpg' for n in sorted(set(frames))]


def check_pages(folder, frames, pages):
    # 预看.py defaults: 3 columns, 12 frames per sheet, 6 px gap, 22 px label.
    for page, name in enumerate(pages):
        batch = frames[page * 12:page * 12 + 12]
        with Image.open(folder / name, formats=['JPEG']) as grid:
            require(grid.size == (1524, 6 + 309 * ((len(batch) + 2) // 3)), f'{name} 拼图尺寸不符')
            grid.load()
            for i, frame in enumerate(batch):
                x, y = 6 + i % 3 * 506, 6 + i // 3 * 309
                tile = grid.crop((x, y, x + 500, y + 281))
                with Image.open(folder / frame, formats=['JPEG']) as image:
                    thumb = image.resize(tile.size, Image.Resampling.LANCZOS)
                # With 4:4:4 JPEG, complete 8x8 blocks inside the tile are independent
                # of page margins and labels. Re-encode with 预看.py's settings.
                box = (-x % 8, -y % 8, 500 - (x+500) % 8, 281 - (y+281) % 8)
                encoded = BytesIO()
                thumb.crop(box).save(encoded, 'JPEG', quality=93, subsampling=0)
                with Image.open(encoded) as reference:
                    require(tile.crop(box).tobytes() == reference.tobytes(), f'{name} 的缩图与 {frame} 不符')


def generate(root, folder, original, mode, values, report):
    def invoke(*args):
        subprocess.run(args, cwd=root, check=True, stdout=sys.stderr)

    invoke('node', '渲染.cjs', 'clock', folder)
    timing = inventory(folder, original)
    require(timing.keys() == {'time.json'}, 'clock 应只生成 time.json')
    clock = json.loads((folder / 'time.json').read_text(encoding='utf-8-sig'))
    cuts = clock['cues']
    require(isinstance(clock['id'], str) and clock['id'] and isinstance(clock['shots'], list)
            and clock['shots'] and isinstance(cuts, list)
            and len(cuts) == len(clock['shots']) + 1 and cuts[0] == 0
            and all(type(n) is int for n in cuts) and all(a < b for a, b in zip(cuts, cuts[1:])),
            'clock 镜头或切点无效')
    report.update(shots=len(clock['shots']), source=clock['id'])
    invoke('node', '渲染.cjs', mode, folder, *values)
    before = inventory(folder, original)
    require(before.get('time.json') == timing['time.json'], '试镜期间时间表变化')
    data = mode + '.json'
    require(data in before, f'缺少 {data}')
    frames = metadata(folder / data, mode, values, report, cuts)
    unexpected = before.keys() ^ {'time.json', data, *frames}
    require(not unexpected, f'渲染输出多出或缺少 {sorted(unexpected)}')
    report['frameBytes'] = sum(before[name][2] for name in frames)

    checked_stat(root / '预看.py')
    invoke(sys.executable, '-B', '-X', 'utf8', '预看.py', folder)
    after = inventory(folder, original)
    pages = [f'看{i+1}.jpg' for i in range((len(frames) + 11) // 12)]
    unexpected = after.keys() ^ (before.keys() | set(pages))
    require(not unexpected, f'拼图输出多出或缺少 {sorted(unexpected)}')
    require(all(after[k] == v for k, v in before.items()), '拼图期间渲染输出发生变化')
    check_pages(folder, frames, pages)
    require(inventory(folder, original) == after, '核对期间试镜输出发生变化')
    report['pages'] = pages
    return {folder / name: before[name] for name in frames}


def remove_frames(folder, original, frames, report):
    require(all(checked_stat(p).st_mode & stat.S_IWUSR for p in frames), '原帧只读，停止清理')
    for path, saved in frames.items():
        check_run(folder, original)
        require(signature(path) == saved, f'清理前文件发生变化 {path.name}')
        path.unlink()
        report['deleted'] += 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('project', type=Path, metavar='正片目录')
    parser.add_argument('mode', choices=('board', 'still'))
    parser.add_argument('values', nargs='*', metavar='镜号或秒数',
                        help='board 镜号从 0 开始，省略则抽取全部镜头。still 需要至少一个非负秒数。')
    parser.add_argument('--keep', action='store_true', help='保留本次数字 JPG 原帧')
    args = parser.parse_intermixed_args()
    pattern = r'[0-9]+' if args.mode == 'board' else r'(?:[0-9]*\.)?[0-9]+'
    if args.mode == 'still' and not args.values:
        parser.error('still 至少需要一个秒数')
    scale = 1 if args.mode == 'board' else 60
    if any(not re.fullmatch(pattern, v) or float(v) * scale >= 2**53 for v in args.values):
        parser.error('镜号须为从 0 开始的整数，秒数须为非负数，且不能超出安全整数范围')

    report = dict(mode=args.mode, args=args.values, keep=args.keep, status='failed', deleted=0)
    try:
        root = Path(os.path.abspath(args.project))
        folder = new_run(root, args.mode)
        report['directory'] = str(folder)
        original = checked_stat(folder, directory=True)
        try:
            frames = generate(root, folder, original, args.mode, args.values, report)
            report['status'] = 'errors' if report['errorFrames'] else 'kept' if args.keep else 'ready'
        except Exception as exc:
            report['reason'] = str(exc)

        check_run(folder, original)
        with (folder / 'run.json').open('x', encoding='utf-8') as record:
            def save():
                record.seek(0)
                json.dump(report, record, ensure_ascii=False, indent=2)
                record.truncate()
                record.flush()

            save()
            if report['status'] == 'ready':
                try:
                    remove_frames(folder, original, frames, report)
                    report['status'] = 'cleaned'
                except (OSError, ValueError, RuntimeError) as exc:
                    report.update(status='failed', reason=str(exc))
                save()
    except Exception as exc:
        report.update(status='failed', reason=str(exc))
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report['status'] in ('cleaned', 'kept') else 1


if __name__ == '__main__':
    sys.exit(main())
