"""Preview and remove only completed, redundant lesson JSON in one library."""
from contextlib import ExitStack
from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path
import re
import wave

import appearance450 as local
from courses import valid_lines
import recovery461
from resume353 import stamp


_OCR = re.compile(r'ocr-(precise-)?(0|0\.5|0\.7)\.json')
_LIMIT = 32 * 1024 * 1024
_ERRORS = (OSError, ValueError, RecursionError, wave.Error, EOFError)


@dataclass(frozen=True)
class Item:
    lesson: str
    title: str
    kind: str
    name: str
    size: int
    _identity: tuple = field(repr=False)


@dataclass(frozen=True)
class Result:
    removed: int
    size: int
    skipped: int


def _open(path, stack, *, delete=False):
    """Hold proof files read-only. A Windows delete applies to the checked handle."""
    before = local._stamp(local._info(path))
    if os.name == 'nt':
        import _winapi
        import msvcrt
        import ctypes
        access = _winapi.GENERIC_READ | (0x10000 if delete else 0)
        handle = _winapi.CreateFile(str(path), access, 0 if delete else 1, 0,
                                    _winapi.OPEN_EXISTING, local._OPEN_LOCAL, 0)
        try:
            fd = msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_RDONLY)
        except BaseException:
            _winapi.CloseHandle(handle)
            raise
        stream = stack.enter_context(os.fdopen(fd, 'rb'))
        streams = ctypes.create_string_buffer(1024)
        if (not ctypes.windll.kernel32.GetFileInformationByHandleEx(
                ctypes.c_void_p(handle), 7, streams, len(streams)) or any(streams.raw[:4])):
            raise ValueError('文件包含额外数据流。')
    else:
        stream = stack.enter_context(path.open('rb'))
    if local._stamp(os.fstat(stream.fileno())) != before:
        raise ValueError('文件已变化。')
    return stream, before


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('重复字段。')
    return obj


def _json(path, stack):
    stream, identity = _open(path, stack)
    if not 0 < identity[2] <= _LIMIT:
        raise ValueError('文件大小异常。')
    raw = stream.read(identity[2] + 1)
    if len(raw) != identity[2]:
        raise ValueError('文件已变化。')
    return (json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_unique),
            (identity, hashlib.sha256(raw).digest()))


def _delete(path, evidence):
    with ExitStack() as stack:
        stream, identity = _open(path, stack, delete=True)
        if identity != evidence[0] or hashlib.file_digest(stream, 'sha256').digest() != evidence[1]:
            return False
        if os.name == 'nt':
            import ctypes
            import msvcrt
            handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
            flag = ctypes.c_ubyte(1)
            if not ctypes.windll.kernel32.SetFileInformationByHandle(handle, 4, ctypes.byref(flag), 1):
                return False
        elif local._stamp(local._info(path)) == identity:
            path.unlink()
        else:
            return False
    return not os.path.lexists(path)


def _metadata(folder, stack):
    try:
        data, _ = _json(folder / 'course35.json', stack)
    except FileNotFoundError:
        return {}
    if not isinstance(data, dict) or not isinstance(data.get('source', ''), str):
        raise ValueError('节目资料异常。')
    return data


def _ocr_key(home, source, match, lines, stack):
    path = Path(source)
    if (path.parent != home / '下载视频' or path.suffix.lower() not in
            {'.mp4', '.mkv', '.avi', '.mov', '.webm'} or local._reserved(path.name)):
        return None
    stack.enter_context(local._directory(path.parent))
    _, identity = _open(path, stack)
    top = json.loads(match[2])
    return stamp([str(path.resolve()), identity[3], identity[2], lines, top, bool(match[1])]), identity


def _candidates(home, folder, cancel):
    """Keep the folder and authoritative results pinned until each yield resumes."""
    with ExitStack() as stack:
        library = stack.enter_context(local._directory(home))
        lesson = stack.enter_context(local._directory(folder))
        info = _metadata(folder, stack)
        title = info.get('title')
        if not isinstance(title, str) or not title.strip():
            title = '未命名节目'
        files = {p.name for p in folder.iterdir()}
        variants = [p.name for p in sorted(folder.glob('ocr-*.json'))]
        if not ({'asr353.json', 'ocr353.json'} & files) and len(variants) < 2:
            return
        lines, transcript = _json(folder / 'turbo10.json', stack)
        if (not isinstance(lines, list) or not valid_lines(lines)
                or any(type(start) is bool or type(end) is bool or start >= end
                       or type(uncertain) is not bool for start, end, _, uncertain in lines)):
            return
        stream, sound = _open(folder / 'audio.wav', stack)
        with wave.open(stream, 'rb') as wav:
            frames = wav.getnframes()
            if (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) != (1, 2, 16000) or not frames:
                return
            wav.setpos(frames - 1)
            if len(wav.readframes(1)) != 2:
                return
        identity = (home, library, lesson, transcript, sound, info.get('source'))

        def candidate(name, kind, evidence, proof):
            item = Item(folder.name, title, kind, name, evidence[0][2], (identity, evidence, proof))
            return item, folder / name, evidence

        if 'asr353.json' in files:
            try:
                with ExitStack() as temp:
                    data, evidence = _json(folder / 'asr353.json', temp)
                key = stamp([sound[2], sound[3], 'turbo10'])
                if (isinstance(data, dict) and data.keys() == {'key', 'frame', 'rows'}
                        and data['key'] == key and type(data['frame']) is int
                        and data['frame'] == frames and stamp(data['rows']) == stamp(lines)):
                    yield candidate('asr353.json', '已完成的日语转写断点', evidence, key)
            except _ERRORS:
                pass

        main = info.get('ocr')
        if main is None and variants:
            main = variants[0]  # Same fallback as courses.content().
        match = _OCR.fullmatch(main) if isinstance(main, str) else None
        if not match or main not in variants:
            return
        hints, final = _json(folder / main, stack)
        if not isinstance(hints, list) or len(hints) != len(lines) or not all(isinstance(x, str) for x in hints):
            return
        for name in variants:
            _check(cancel)
            if name == main or not _OCR.fullmatch(name):
                continue
            try:
                with ExitStack() as temp:
                    _, evidence = _json(folder / name, temp)
                if evidence[1] == final[1]:
                    yield candidate(name, '重复的中文字幕缓存', evidence, (main, final))
            except _ERRORS:
                continue
        if 'ocr353.json' in files:
            source = _ocr_key(home, info.get('source', ''), match, lines, stack)
            if source:
                with ExitStack() as temp:
                    data, evidence = _json(folder / 'ocr353.json', temp)
                if data == {'key': source[0], 'hints': hints}:
                    yield candidate('ocr353.json', '已完成的中文字幕断点', evidence, (main, final, source))


def _check(cancel):
    if cancel is not None and cancel.is_set():
        raise InterruptedError


def _walk(home, cancel, selected=None):
    _check(cancel)
    with recovery461._guard(home), ExitStack() as stack:
        if os.path.lexists(home / recovery461.JOURNAL):
            raise ValueError('请先完成学习库恢复。')
        lessons = home / 'lessons'
        if not os.path.lexists(lessons):
            return ()
        stack.enter_context(local._directory(lessons))
        folders = sorted(p for p in lessons.iterdir() if re.fullmatch('[a-f0-9]{20}', p.name))
        references = set()
        for folder in folders:
            _check(cancel)
            try:
                with local._directory(folder), ExitStack() as temp:
                    info = _metadata(folder, temp)
                    for key in ('source', 'ocr'):
                        value = info.get(key)
                        if isinstance(value, str) and value:
                            references.add(Path(os.path.normpath(folder / value)))
            except _ERRORS:
                continue
        result = []
        for folder in folders:
            _check(cancel)
            try:
                for item, path, evidence in _candidates(home, folder, cancel):
                    if path in references:
                        continue
                    if selected is None or (item in selected and _delete(path, evidence)):
                        result.append(item)
            except InterruptedError:
                raise
            except _ERRORS:
                continue
        _check(cancel)
        return tuple(result)


def scan(home, cancel=None) -> tuple[Item, ...]:
    return _walk(Path(home), cancel)


def clean(home, items) -> Result:
    # Rebuild from this library only. Never take deletion paths from the caller.
    selected = set(items)
    if not selected:
        return Result(0, 0, 0)
    removed = _walk(Path(home), None, selected)
    return Result(len(removed), sum(item.size for item in removed), len(selected) - len(removed))
