"""Verify and archive a standard Canvas trial. Only --desk invokes first-delivery writers."""
import argparse
import gc
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


BUILD = '构建记录.json'
MANIFEST = '发布包/验收/发布包验收.json'
PLAN = '交付版本.json'
SNAPSHOT = '备稿核对-v1.json'
DESK = '发布包/验收/工作台素材回读.json'
QA = '发布包/验收/白板QA/'
ARCHIVES = '试装归档'
PENDING = '回收中.json'
DONE = '归档.json'
MEDIA = {'.mp4', '.wav', '.jpg', '.jpeg', '.png', '.webp', '.zip', '.npz', '.ttf', '.onnx', '.pdf', '.html'}
MIN_BYTES = 64 * 1024
CHANNELS = {'xhs', 'channels', 'wechat', 'wechat__image_set'}
REQUIRED = {'audio_stream', 'full_decode', 'timeline_matches_media', 'audio_non_silent',
            'caption_intervals', 'line_word_alignment', 'caption_text_matches_lines',
            'declared_slot_separation', 'inputs_unchanged'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def plain(path, *, directory=False):
    info = path.lstat()
    require(not (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT), f'重解析点 {path}')
    if directory:
        require(stat.S_ISDIR(info.st_mode), f'需要普通目录 {path}')
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1, f'需要独立普通文件 {path}')
    return info


def relative(name):
    require(isinstance(name, str) and name and name.isprintable() and not any(c in name for c in '\\:*?<>"|') and
            all(part and not part.endswith(('.', ' ')) and
                not re.fullmatch(r'(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?', part)
                for part in name.split('/')), f'非法相对路径 {name!r}')
    return name


def checked(root, name):
    path = root
    plain(path, directory=True)
    for part in relative(name).split('/')[:-1]:
        path /= part
        plain(path, directory=True)
    return root / name


def digest(path):
    before = plain(path)
    with path.open('rb') as stream:
        result = hashlib.file_digest(stream, 'sha256').hexdigest()
    after = plain(path)
    require((before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns),
            f'核对时文件变化 {path}')
    return result


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs), 'JSON 重复字段')
    return obj


def load(path, expected=None):
    plain(path)
    data = path.read_bytes()
    if expected is not None:
        require(hashlib.sha256(data).hexdigest() == expected, f'记录已变更 {path}')
    return json.loads(data, object_pairs_hook=unique)


def inventory(root, *, directories=None):
    files = {}

    def visit(folder):
        plain(folder, directory=True)
        for path in folder.iterdir():
            if stat.S_ISDIR(path.lstat().st_mode):
                if directories is not None:
                    directories.add(relative(path.relative_to(root).as_posix()))
                visit(path)
            else:
                files[relative(path.relative_to(root).as_posix())] = digest(path)

    visit(root)
    return files


def hashes(mapping):
    require(isinstance(mapping, dict) and mapping, '空文件清单')
    for name, value in mapping.items():
        relative(name)
        require(re.fullmatch('[0-9a-f]{64}', value), f'摘要无效 {name}')
    require(len({k.casefold() for k in mapping}) == len(mapping), '文件名大小写冲突')
    return mapping


def project_root(value):
    root = Path(os.path.abspath(value))
    require(len(root.parents) >= 3 and root.name == '正片' and root.parents[1].name == '策划' and
            root.parents[2].name == '交付', '仅支持 交付/策划/<工程>/正片')
    for path in [*reversed(root.parents), root, root / '封装']:
        plain(path, directory=True)
    return root


def source_name(name):
    """Only known, independent copies. Never infer a source by searching for a matching basename."""
    if Path(name).suffix.lower() not in MEDIA or name.startswith(QA):
        return None
    if name.startswith('发布包/验收/'):
        return name.removeprefix('发布包/')
    if name.startswith('公众号纯图片/'):
        return '卡片/' + name
    if re.fullmatch(r'发布包/[^/]+\.mp4', name):
        return '成片/' + Path(name).name
    if re.fullmatch(r'发布包/(cover_(16x9|4x3|3x4)\.png|封面一览\.jpg)', name):
        return '封面/' + Path(name).name
    return None


def check_qa(directory, video, movie_hash, frames, expected, counts_expected, *, original=None, source=None):
    """QA reports retain their original input paths even after the trial has moved."""
    plain(directory, directory=True)
    qa = directory / '白板QA'
    plain(qa, directory=True)
    files = inventory(qa)
    report = load(qa / 'report.json', files['report.json'])
    black = load(qa / '黑帧检查.json', files['黑帧检查.json'])
    counts = Counter(item['status'] for item in report['checks'])
    checks = {item['id']: item['status'] for item in report['checks']}
    require(len(checks) == len(report['checks']) and all(checks.get(k) == 'pass' for k in REQUIRED) and
            report['machineChecksPassed'] is True and dict(counts) == report['counts'] == counts_expected and
            set(counts) <= {'pass', 'needs_review'} and black['ranges'] == [] and
            black['sha256'] == movie_hash and black['frames'] == frames, f'机器检查未通过 {qa}')
    locations = {'config': 'qa-config.json', 'timing': 'wb-timing.json'}
    for key, file in locations.items():
        info = report['inputs'][key]
        require(Path(info['path']) == (original or directory) / file and info['sha256'] == digest(directory / file),
                f'QA 输入不符 {key}')
    entry = report['inputs']['video']
    require(Path(entry['path']) == video and entry['sha256'] == movie_hash and
            report['inputs']['timing']['sha256'] == expected, f'QA 视频或时标不符 {qa}')
    require(set(report['inputs']) == {'config', 'timing', 'video'}, f'QA 输入不完整 {qa}')
    images = {f'evidence/{movie_hash[:16]}/{name}.png' for name in ('opening', 'first-480', 'middle-480', 'last-480')}
    require(set(files) - {'本次核验.json'} == images | {'report.json', '黑帧检查.json'}, f'QA 证据目录异常 {qa}')
    if '本次核验.json' in files:
        receipt = load(qa / '本次核验.json', files['本次核验.json'])
        extra = {'cues': '定剪/cues.json', 'originalTiming': '定剪/timing.json',
                 'subtitle': '定剪/字幕.srt', 'narration': '旁白.md'} if source else {
                     'cues': '验收/cues.json', 'originalTiming': '验收/逐字时标.json',
                     'subtitle': '字幕.srt', 'narration': '正片旁白.md'}
        inputs = dict(report['inputs'])
        for slot, rel in extra.items():
            inputs[slot] = dict(path=str((source or (original or directory).parent) / rel),
                                sha256=digest(checked(source or directory.parent, rel)))
        require(receipt['checkedAt'] == report['checkedAt'] and receipt['inputs'] == inputs and
                receipt['filesSha256'] == {k: v for k, v in files.items() if k != '本次核验.json'}, f'QA 回执不符 {qa}')
    return files


def check_release(root, build, work_id):
    name = relative(build['package'])
    require(re.fullmatch('第[0-9]+期_[^/]+', name), '正式目录名称无效')
    release = root.parents[2] / name
    files = inventory(release)
    seal = files.pop(MANIFEST)
    report = load(release / MANIFEST, seal)
    expected = hashes(report['filesSha256'])
    require(files == expected and len(files) == report['fileCount'], '正式包增删或摘要变化')
    require(report['machineChecksPassed'] is True and report['blackdetect']['ranges'] == [] and
            report['blackdetect']['sha256'] == report['sha256'] and report['blackdetect']['frames'] == report['frames'] and
            report.get('pendingLinks') in ([], [MANIFEST]), '正式终检未完成')
    for key in ('inputHashes', 'evidenceSha256', 'directories', 'paragraphs', 'captions', 'measurements'):
        if key in report:
            require(build[key] == report[key], f'正式验收与构建记录不符 {key}')
    require(build['media']['frames'] == report['frames'] and all(report[k] == v for k, v in build['media'].items()),
            '构建媒体参数不符')
    plan, desk, snap = [load(release / k, files[k]) for k in (PLAN, DESK, SNAPSHOT)]
    require(work_id and work_id == report['workId'] == desk['workId'] == snap['workId'] == plan.pop('workId'),
            '作品 ID 不符')
    require(plan['series'] == snap['series'] == 'AI 知识大赏' and plan == build['planWithoutWorkId'] and
            plan['stage'] == '仅备稿，未授权外发', '正式版本计划与构建记录不同')
    require(snap['stage'] == '备稿核对' and report['title'] == desk['title'], '备稿阶段或标题不符')
    if 'catalogWork' in desk:
        catalog = desk['catalogWork']
        require(catalog['id'] == work_id and catalog['series'] == plan['series'] and
                catalog['title'] == report['title'] and f"第{catalog['episode']}期_{catalog['topic']}" == name,
                '工作台目录身份不符')
    require(desk['channels'] == report['channels'] == dict.fromkeys(CHANNELS, 'prepared') and
            set(plan['channels']) == set(snap['channels']) == set(desk['materialKeys']) == CHANNELS,
            '渠道集合或回读状态不同')
    for key, want in plan['channels'].items():
        got = snap['channels'][key]
        require(want['plan'] == '发布' and got['blocked'] == '' and got['materialKey'] and
                got['materialKey'] == desk['materialKeys'][key] and
                all(got[k] == want[k] for k in ('plan', 'version', 'text', 'ai')), f'备稿记录不符 {key}')
    payload = hashes(build['filesSha256'])
    require(payload == {k: v for k, v in files.items() if k not in (PLAN, DESK, SNAPSHOT) and not k.startswith(QA)},
            '构建记录与正式包不一致')
    versions = plan['versions']
    require(len(versions) == 2 and {x['type'] for x in versions.values()} == {'video', 'image_set'} and
            all(versions[v['version']]['type'] == ('image_set' if k == 'wechat__image_set' else 'video')
                for k, v in plan['channels'].items()), '只处理单视频母版和一套图组的标准试装')
    video = versions[plan['channels']['xhs']['version']]
    movie = video['file']
    images = versions[plan['channels']['wechat__image_set']['version']]['images']
    require([k for k in payload if k.lower().endswith('.mp4')] == [movie] and
            report['bytes'] == plain(release / relative(movie)).st_size and
            report['images'] == len(images) == len(set(images)) and
            ('versions' not in report or report['versions'] == list(versions)), '额外视频或版本信息不符')
    covers = {x for v in plan['channels'].values() for x in v['covers']}
    require(re.fullmatch(r'发布包/[^/]+\.mp4', movie) and payload[movie] == report['sha256'] and
            covers and images and desk['assets'] == {k: payload[k] for k in covers | {movie}} and
            payload['发布包/发布.md'] == desk['copySha256'] and
            desk['images'] == [dict(file=k, sha256=payload[k]) for k in images], '工作台素材回读不符')
    def asset(path):
        return dict(path=path, sha256=payload[path])

    details = {k: report[k] for k in ('width', 'height', 'durationSeconds')}
    for key, want in plan['channels'].items():
        if key == 'wechat__image_set':
            expected_files = dict(image=[asset(k) for k in images])
        else:
            expected_files = dict(video=[dict(asset(movie), **details)], localSubtitle=asset(video['subtitle']),
                                  cover=[asset(k) for k in want['covers']])
        require(snap['channels'][key]['files'] == expected_files, f'备稿附件摘要不符 {key}')
    if 'assetBytes' in desk:
        assets = covers | {movie, '发布包/发布.md', *images}
        require(desk['assetBytes'] == {k: plain(release / k).st_size for k in assets}, '回读材料字节数不符')
    if 'evidenceSha256' in build:
        evidence = hashes(build['evidenceSha256'])
        require(evidence == inventory(root / '验收') and all(payload['发布包/验收/' + k] == v for k, v in evidence.items()),
                '验收原件变化')
    for key, expected_hash in hashes(build['inputHashes']).items():
        require(not key.startswith('封装/') and digest(checked(root, key)) == expected_hash, f'构建原件变更 {key}')
    original = root / '成片' / Path(movie).name
    require(digest(checked(root, source_name(movie))) == report['sha256'], '原片已变动')
    args = (report['sha256'], report['frames'], payload['发布包/验收/wb-timing.json'], report['checks'])
    formal_qa = check_qa(release / '发布包/验收', release / movie, *args)
    source_qa = check_qa(root / '封装/成片预检', original, *args, source=root)
    require(set(source_qa) == set(formal_qa) and all(source_qa[k] == v for k, v in formal_qa.items()
            if k.startswith('evidence/')), '原片与正式包 QA 证据不齐或抽帧有差异')
    return release, seal, movie, args, formal_qa, report['pendingLinks']


def stage_directories(build, expected):
    declared = [relative(d) for d in build['directories']]
    require(len({k.casefold() for k in declared}) == len(declared) and
            all(k.startswith(('公众号纯图片/', '发布包/验收/')) and not k.startswith(QA) for k in declared),
            '构建记录中的目录超出试装范围')
    parents = {p.as_posix() for k in [*expected, *declared] for p in Path(k).parents if p != Path('.')}
    return parents.union(declared)


def inspect(root, work_id, trial, *, receipt=None):
    plain(trial, directory=True)
    marker = trial / BUILD
    build_hash = digest(marker)
    build = load(marker, build_hash)
    release, seal, movie, qa_args, formal_qa, pending = check_release(root, build, work_id)
    package = release.name
    stage = trial / package
    live = root / '封装/试装' / package
    require({x.name for x in trial.iterdir()} == {BUILD, package}, '试装中有额外项目')
    directories = set()
    observed = inventory(stage, directories=directories)
    evidence = check_qa(stage / '发布包/验收', live / movie, *qa_args, original=live / '发布包/验收')
    require(set(evidence) == set(formal_qa) and all(evidence[k] == v for k, v in formal_qa.items()
            if k.startswith('evidence/')), '试装 QA 证据不齐或抽帧有差异')
    payload = build['filesSha256']
    expected = {**payload, **{QA + k: v for k, v in evidence.items()}}
    require(directories == stage_directories(build, expected), '试装目录缺失或出现额外目录')
    removed = {}
    for key, value in payload.items():
        src = source_name(key)
        size = plain(release / key).st_size
        if src and size >= MIN_BYTES:
            source = checked(root, src)
            require(digest(source) == value, f'源副本不符 {src}')
            if key in observed:
                require(plain(stage / key).st_mode & stat.S_IWUSR, f'试装文件只读 {key}')
            removed[key] = dict(bytes=size, sha256=value, source=src)
    info = dict(schema=1, workId=work_id, package=package, manifestSHA=seal, buildSHA=build_hash,
                movieSHA=payload[movie], qaSha256=evidence, removed=removed,
                bytes=sum(item['bytes'] for item in removed.values()))
    if receipt is not None:
        require(info == receipt, '归档记录与当前版本、来源或试装证据不一致')
    missing = set(expected) - set(observed)
    require((not missing or receipt is not None and missing <= set(removed)) and
            all(expected.get(k) == v for k, v in observed.items()), '试装被修改、有额外文件或缺件')
    holds = []
    if pending:
        holds.append('正式清单仍有 pendingLinks')
    if '本次核验.json' not in evidence:
        holds.append('缺少白板 QA 输入回执')
    return info, release, observed, holds


def move_new(source, destination):
    """Retry short Windows sharing violations without overwriting an occupied path."""
    original = plain(source, directory=True)
    for wait in (0, .15, .3, .5, 1, 1.5, 2, 3, 4):
        if wait:
            gc.collect()
            time.sleep(wait)
        require(source.resolve(strict=True) == source and os.path.samestat(original, plain(source, directory=True))
                and destination.parent.resolve(strict=True) == destination.parent and not os.path.lexists(destination),
                '目录被替换或目标已存在，保留现场')
        try:
            source.rename(destination)
            return
        except PermissionError as error:
            if wait == 4 or getattr(error, 'winerror', None) not in (5, 32, 33):
                raise


def archive_folder(home, batch):
    require(re.fullmatch('[0-9]{8}T[0-9]{12}Z-[0-9a-f]{8}', batch), '无效归档批次')
    folder = home / ARCHIVES / batch
    plain(folder.parent, directory=True)
    plain(folder, directory=True)
    return folder


def batches(home):
    ledger = home / ARCHIVES
    if not os.path.lexists(ledger):
        return
    plain(ledger, directory=True)
    for name in sorted((f.name for f in ledger.iterdir()), reverse=True):
        yield archive_folder(home, name)


def stage_evidence(project, release):
    """Find the trial QA for a sealed release, even if a later trial occupies its old path."""
    root = project_root(project)
    require(release.parent == root.parents[2], '正式包位置不符')
    seal = digest(checked(release, MANIFEST))
    manifest = load(release / MANIFEST, seal)
    home = root / '封装'
    for folder in batches(home):
        if not os.path.lexists(folder / DONE):
            continue
        info = load(folder / DONE)
        if info['manifestSHA'] == seal and info['workId'] == manifest['workId'] and info['package'] == release.name:
            trial = folder / '试装'
            plain(trial, directory=True)
            load(trial / BUILD, info['buildSHA'])
            qa = checked(trial, release.name + '/' + QA + 'report.json').parent
            require(inventory(qa) == hashes(info['qaSha256']), '归档 QA 被改动')
            return qa.parent
    live = home / '试装'
    build = load(checked(live, BUILD))
    expected = {k: v for k, v in hashes(manifest['filesSha256']).items()
                if k not in (PLAN, DESK, SNAPSHOT) and not k.startswith(QA)}
    require(build['package'] == release.name and hashes(build['filesSha256']) == expected,
            '当前试装与正式清单不同')
    return checked(live, release.name + '/' + QA + 'report.json').parent.parent


def restore(root, work_id, batch):
    home = root / '封装'
    folder = archive_folder(home, batch)
    trial = home / '试装'
    require(not os.path.lexists(trial), '当前有试装，禁止覆盖')
    info = load(folder / (DONE if (folder / DONE).exists() else PENDING))
    require(info['workId'] == work_id and info['schema'] == 1, '归档作品不符')
    old = folder / '试装'
    plain(old, directory=True)
    build = load(old / BUILD, info['buildSHA'])
    name = relative(build['package'])
    require(name == info['package'] and re.fullmatch('第[0-9]+期_[^/]+', name), '归档目录无效')
    kept = old / name
    expected = {**hashes(build['filesSha256']), **{QA + k: v for k, v in hashes(info['qaSha256']).items()}}
    dirs = stage_directories(build, expected)
    actual_dirs = set()
    actual = inventory(kept, directories=actual_dirs)
    require(actual_dirs == dirs and all(expected.get(k) == v for k, v in actual.items()), '保留的试装文件变更')
    require({entry.name for entry in old.iterdir()} == {BUILD, name}, '归档中有额外项目')
    require(info['bytes'] == sum(item['bytes'] for item in info['removed'].values()), '回收字节数不符')
    for key, item in info['removed'].items():
        require(key in expected and item['sha256'] == expected[key] and item['source'] == source_name(key)
                and item['source'] and item['bytes'] >= MIN_BYTES, f'恢复来源记录无效 {key}')
    with tempfile.TemporaryDirectory(dir=home, prefix='.wb-restore-') as tmp:
        new = Path(tmp) / '试装'
        new.mkdir()
        shutil.copyfile(old / BUILD, new / BUILD)
        for directory in dirs:
            (new / name / directory).mkdir(parents=True, exist_ok=True)
        for key, wanted in expected.items():
            source = kept / key
            if key not in actual:
                require(key in info['removed'], f'缺少归档证据 {key}')
                src = info['removed'][key]['source']
                try:
                    source = checked(root.parents[2] / name, key)
                    if digest(source) != wanted:
                        source = checked(root, src)
                except FileNotFoundError:
                    source = checked(root, src)
                require(plain(source).st_size == info['removed'][key]['bytes'], f'恢复来源大小不符 {key}')
            target = new / name / key
            with source.open('rb') as data, target.open('xb') as out:
                shutil.copyfileobj(data, out)
        rebuilt = set()
        require(inventory(new / name, directories=rebuilt) == expected and rebuilt == dirs and
                digest(new / BUILD) == info['buildSHA'], '未能按原摘要恢复')
        require(not os.path.lexists(trial), '出现新试装，保留现场')
        move_new(new, trial)
    return dict(result='restored', workId=work_id, batch=batch, files=len(expected) + 1)


def dependencies(root):
    """Known historical inventories and explicit project holds pin the original staging paths."""
    if os.path.lexists(root / '封装/保留试装'):
        yield '封装/保留试装'
    planning = root.parents[1]
    prefix = f'{root.parent.name}/正片/封装/试装/'
    for project in planning.iterdir():
        if not project.is_dir():
            continue
        plain(project, directory=True)
        index = project / '往期核对'
        if not os.path.lexists(index):
            continue
        plain(index, directory=True)
        for directory, children, files in os.walk(index, onerror=raise_scan_error):
            for child in children:
                plain(Path(directory) / child, directory=True)
            for name in files:
                doc = Path(directory) / name
                if doc.suffix.lower() not in {'.json', '.md', '.txt', '.jsonl', '.csv', '.tsv'}:
                    continue
                plain(doc)
                data = doc.read_text('utf-8-sig')
                if doc.suffix.lower() in {'.json', '.jsonl'} and '\\u' in data:
                    data = re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m[1], 16)), data)
                data = re.sub(r'[/\\]+', '/', data)
                if prefix.casefold() in data.casefold():
                    yield doc.relative_to(planning).as_posix()


def raise_scan_error(exc):
    raise exc


def finish_desk(root, work_id):
    """Use the project's existing local readback and sealing commands. Both must succeed."""
    commands = [('封装/核对洞察.py', '--live', '--formal', '--work-id', work_id),
                ('封装/交付终检.py', '--formal')]
    for script in ('交付复查.py', *(cmd[0] for cmd in commands)):
        plain(checked(root, script))
    for script, *args in commands:
        subprocess.run([sys.executable, '-B', '-X', 'utf8', str(root / script), *args],
                       cwd=root, stdout=sys.stderr, check=True)


def find_batch(root, work_id):
    """Look up the current seal even if a later delivery was rolled back."""
    for folder in batches(root / '封装'):
        info = load(folder / (DONE if (folder / DONE).exists() else PENDING))
        name = relative(info['package'])
        require(re.fullmatch('第[0-9]+期_[^/]+', name), '归档目录无效')
        if info['workId'] != work_id:
            continue
        try:
            seal = digest(checked(root.parents[2] / name, MANIFEST))
        except FileNotFoundError:
            continue
        if info['manifestSHA'] == seal:
            return folder, info
    raise ValueError('无标准试装或匹配当前正式清单的归档，保留工程')


def run(project, work_id, *, desk=False, finish=False, restore_batch=None):
    require(isinstance(work_id, str) and work_id.isprintable() and work_id.strip() == work_id and work_id,
            '需要真实作品 ID')
    require(sum([desk, finish, restore_batch is not None]) <= 1, '操作互斥')
    root = project_root(project)
    home = root / '封装'
    trial = home / '试装'
    if restore_batch is not None:
        return restore(root, work_id, restore_batch)
    if desk:
        finish_desk(root, work_id)
        finish = True
    receipt = None
    if os.path.lexists(trial):
        folder = next(batches(home), None)
    else:
        folder, receipt = find_batch(root, work_id)
        trial = folder / '试装'
    info, release, observed, holds = inspect(root, work_id, trial, receipt=receipt)
    summary = dict(workId=work_id, manifestSHA=info['manifestSHA'], eligible=len(info['removed']),
                   eligibleBytes=info['bytes'], reclaimedFiles=0, reclaimedBytes=0)
    if finish:
        script = root / '交付复查.py'
        plain(script)
        proc = subprocess.run([sys.executable, '-B', '-X', 'utf8', str(script), '--work-id', work_id],
                              cwd=root, stdout=subprocess.PIPE, check=True)
        proof = json.loads(proc.stdout, object_pairs_hook=unique)
        require(proof['result'] == 'PASS' and proof['workId'] == work_id and proof['manifestSHA'] == info['manifestSHA']
                and proof['root'] == str(release) and proof['sha256'] == info['movieSHA'],
                '独立终检没有通过或未绑定当前正式清单')
        summary['review'] = proof
    if receipt and (folder / DONE).exists():
        require(not (set(observed) & set(info['removed'])), '已归档目录中出现新副本')
        return dict(summary, result='already_archived', batch=folder.name)
    if folder is not None and os.path.lexists(folder / PENDING):
        summary['batch'] = folder.name
    holds.extend(dependencies(root))
    if holds or not info['removed']:
        return dict(summary, result='protected' if holds else 'nothing_to_archive', references=holds)
    if not finish:
        return dict(summary, result='plan', files=info['removed'])
    if receipt is None:
        require(digest(release / MANIFEST) == info['manifestSHA'] and not list(dependencies(root)),
                '归档前正式清单或试装依赖变化')
        ledger = home / ARCHIVES
        ledger.mkdir(exist_ok=True)
        plain(ledger, directory=True)
        if folder and not os.path.lexists(folder / '试装') and os.path.lexists(folder / PENDING):
            require(load(folder / PENDING) == info, '未移动的试装与中断批次不符')
        else:
            batch = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ-') + uuid4().hex[:8]
            folder = ledger / batch
            folder.mkdir()
            with (folder / PENDING).open('x', encoding='utf-8') as out:
                json.dump(info, out, ensure_ascii=False, indent=2)
                out.flush()
                os.fsync(out.fileno())
        require(digest(trial / BUILD) == info['buildSHA'] and load(folder / PENDING) == info,
                '归档前构建记录或回收清单已变更')
        move_new(trial, folder / '试装')
        trial = folder / '试装'
    # Recheck after the rename. A failed or interrupted batch retains a receipt and can be restored.
    _, _, current, holds = inspect(root, work_id, trial, receipt=info)
    require((receipt is not None or current == observed) and not holds and not list(dependencies(root))
            and load(folder / PENDING) == info and not os.path.lexists(folder / DONE),
            '试装、依赖或回收记录变化，保留现场')
    marker = trial / BUILD
    stage = trial / release.name
    for key, item in info['removed'].items():
        if key not in current:
            continue
        src = checked(root, item['source'])
        dest = checked(release, key)
        candidate = checked(stage, key)
        require(candidate.resolve(strict=True) == candidate and digest(src) == digest(dest) == digest(candidate) == item['sha256'],
                f'回收前路径或内容变化 {key}')
        candidate.unlink()
        summary['reclaimedFiles'] += 1
        summary['reclaimedBytes'] += item['bytes']
    require(inventory(stage) == {k: v for k, v in current.items() if k not in info['removed']} and
            digest(marker) == info['buildSHA'] and digest(release / MANIFEST) == info['manifestSHA'] and
            load(folder / PENDING) == info, '回收后核对失败，保留批次')
    (folder / PENDING).rename(folder / DONE)
    return dict(summary, result='archived', batch=folder.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('project', type=Path, help='本期正片目录')
    parser.add_argument('--work-id', required=True)
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--desk', action='store_true', help='首次交付时执行本机回读、正式终检和独立复查，成功后自动归档')
    group.add_argument('--finish', action='store_true', help='已有正式清单时，运行可信工程的交付复查.py 并自动归档')
    group.add_argument('--restore', metavar='BATCH', help='按批次还原试装，不覆盖已有目录')
    args = parser.parse_args()
    try:
        result = run(args.project, args.work_id, desk=args.desk, finish=args.finish, restore_batch=args.restore)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, subprocess.CalledProcessError) as exc:
        print(f'保留现场，检查 封装/试装 和 封装/试装归档 里的记录。{exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
