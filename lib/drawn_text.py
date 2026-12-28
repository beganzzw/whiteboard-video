"""Locate drawn labels and subtitle boxes in a Canvas render log. Read only."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import unicodedata


def normalize(text):
    return ''.join(unicodedata.normalize('NFKC', text).casefold().split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def frame_number(value):
    require(type(value) is int and value >= 0, f'Invalid frame or shot number: {value!r}')
    return value


def spans(part):
    if 'sourceIndex' in part:
        start, stop = part['frames']
        first, last = part['sourceFrames']
        shot, digest = part['sourceIndex'], part['layers']
    else:
        start = first = part['from']
        stop = last = part['to']
        shot, digest = part['i'], part['metadataSha256']
    for number in (start, stop, first, last, shot):
        frame_number(number)
    require(stop > start and stop - start == last - first, f'Inconsistent span at shot {shot}')
    return start, stop, first, shot, digest


def read_part(roots, shot, digest):
    for root in roots:
        path = Path(root) / f's{shot}.jsonl'
        if path.is_file():
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() == digest:
                return raw.decode('utf-8-sig').splitlines()
    raise ValueError(f'Missing or mismatched s{shot}.jsonl for SHA-256 {digest}')


def find_text(report_path, roots, terms):
    """Check all spans and source hashes before returning any locations. Ends are exclusive."""
    terms = list(terms)
    keys = [normalize(term) for term in terms]
    require(keys and all(keys), 'Specify at least one non-blank search term')
    data = Path(report_path).read_bytes()
    report = json.loads(data)
    count = frame_number(report['frames'])
    require(count > 0, 'Empty render')
    matches = []
    cursor = 0
    box_count = 0
    for part in report['parts']:
        start, stop, first, shot, digest = spans(part)
        require(start == cursor, f'Gap or overlap at frame {cursor}')
        lines = read_part(roots, shot, digest)
        require(len(lines) == stop - start, f'Wrong frame count at shot {shot}')
        previous = {}
        shot_boxes = 0
        for index, line in enumerate(lines):
            row = json.loads(line)
            require(frame_number(row['shot']) == shot and frame_number(row['frame']) == first + index,
                    f'Wrong source shot or frame at output frame {cursor}')
            require(isinstance(row['boxes'], list), f'Invalid boxes at frame {cursor}')
            shot_boxes += len(row['boxes'])
            current = {}
            for box in row['boxes']:
                require(isinstance(box, list) and len(box) >= 3 and isinstance(box[0], str)
                        and isinstance(box[2], str), f'Invalid text box at frame {cursor}')
                text, role = box[0], box[2]
                key = (role, text)
                if key in current:
                    continue
                if key in previous:
                    current[key] = previous[key]
                    current[key]['end'] = cursor + 1
                    continue
                label = normalize(text)
                if any(term in label for term in keys):
                    current[key] = dict(sourceShot=shot, role=role, text=text,
                                        start=cursor, end=cursor + 1)
                    matches.append(current[key])
            previous = current
            cursor += 1
        if 'textBoxes' in report and 'count' in part:
            require(shot_boxes == part['count'], f'Wrong box count at shot {shot}')
        box_count += shot_boxes
    require(cursor == count, f'Covered {cursor} of {count} frames')
    if 'textBoxes' in report:
        require(box_count == report['textBoxes'], 'Wrong total text box count')
    return dict(reportSha256=hashlib.sha256(data).hexdigest(), frames=cursor, boxes=box_count,
                terms=terms, scope='drawn text boxes only, zero-based [start, end)', matches=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report', type=Path, help='Canvas render report with frames and parts')
    parser.add_argument('roots', nargs='+', type=Path, help='Directories containing sN.jsonl')
    parser.add_argument('--term', required=True, action='append', help='Literal substring, repeatable')
    args = parser.parse_args()
    try:
        result = find_text(args.report, args.roots, args.term)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write((json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))


if __name__ == '__main__':
    main()
