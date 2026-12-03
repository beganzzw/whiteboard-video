"""Project faster-whisper word timings onto the original narration text."""

import json
import sys
from difflib import SequenceMatcher
from pathlib import Path
from unicodedata import normalize

DIGITS = str.maketrans("零〇一二三四五六七八九", "00123456789")


def normalized(char):
    return normalize("NFKC", char).lower().translate(DIGITS)


def align(text, recognized, duration):
    positions = [index for index, char in enumerate(text) if char.isalnum()]
    expected = [normalized(text[index]) for index in positions]
    heard = [normalized(char) for char, _, _ in recognized]
    matches = {
        block.a + offset: recognized[block.b + offset][1:]
        for block in SequenceMatcher(None, expected, heard, autojunk=False).get_matching_blocks()
        for offset in range(block.size)
    }
    if not expected or len(matches) / len(expected) < 0.55:
        raise ValueError(f"原文与语音的匹配率过低（{len(matches)}/{len(expected)}），请听审读音或更换对齐模型")

    timings = []
    cursor = 0.0
    for index in range(len(positions)):
        if index in matches:
            start, end = matches[index]
        else:
            next_index = next((key for key in matches if key > index), len(positions))
            next_start = matches.get(next_index, (duration, duration))[0]
            start = cursor
            end = cursor + max(0, next_start - cursor) / (next_index - index)
        start = min(duration, max(cursor, start))
        end = min(duration, max(start, end))
        timings.append((start, end))
        cursor = end

    ends = positions[1:] + [len(text)]
    return [
        {"word": text[0 if index == 0 else start_pos:end_pos].strip(),
         "startTime": start, "endTime": end}
        for index, (start_pos, end_pos, (start, end)) in enumerate(zip(positions, ends, timings))
    ]


def main():
    from faster_whisper import WhisperModel
    from huggingface_hub.errors import LocalEntryNotFoundError

    wav, transcript, model_name, language, duration_arg = sys.argv[1:]
    duration = float(duration_arg)
    text = Path(transcript).read_text(encoding="utf-8")
    options = {"device": "cpu", "compute_type": "int8", "cpu_threads": 2}
    try:
        model = WhisperModel(model_name, local_files_only=True, **options)
    except LocalEntryNotFoundError:
        model = WhisperModel(model_name, **options)
    segments, _ = model.transcribe(
        wav, language=language, word_timestamps=True, beam_size=5,
        condition_on_previous_text=False,
        initial_prompt="以下是普通话，用简体中文。" if language == "zh" else None,
    )
    recognized = []
    for segment in segments:
        for word in segment.words or []:
            chars = [char for char in word.word if char.isalnum()]
            if not chars:
                continue
            step = max(0, word.end - word.start) / len(chars)
            recognized.extend((char, word.start + index * step, word.start + (index + 1) * step)
                              for index, char in enumerate(chars))
    print(json.dumps(align(text, recognized, duration)))


if __name__ == "__main__":
    try:
        main()
    except ModuleNotFoundError as error:
        if error.name != "faster_whisper":
            raise
        sys.exit("缺少 faster-whisper，请在当前 Python 环境安装该包。")
    except ValueError as error:
        sys.exit(str(error))
