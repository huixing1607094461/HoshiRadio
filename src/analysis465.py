"""Recover local lesson work without storing transcript text or credentials."""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import wave

import appearance450 as local
from courses import content, read, valid_lines
from downloads455 import MEDIA, _permitted, _source_directory
import recording
from resume353 import stamp
import taskstore465 as store


BACKUPS = '中断任务备份'
_LIMIT = 32 * 1024 * 1024
_ERRORS = (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, EOFError, wave.Error)
_FILES = ('asr353.json', 'ocr353.json')
_OPTIONS = ('owner', 'source', 'device', 'force', 'vocals', 'top', 'audio', 'precise', 'redo', 'sidecar')


def _owner(home):
    # External originals may be visible to several accounts on the same computer.
    return stamp(['profile', home.name]) if home.parent.name.casefold() == 'profiles365' else 'guest'


def _key(data):
    return 'analysis-' + stamp([data[k] for k in _OPTIONS])[:24]


def _media(path):
    # Detect common in-place replacements without hashing an entire long recording on the UI thread.
    identity = local._stamp(local._info(path))
    size = identity[2]
    sample = hashlib.sha256()
    with path.open('rb') as stream:
        if not size or identity != local._stamp(os.fstat(stream.fileno())):
            raise ValueError
        for start in sorted({0, max(0, size // 2 - 32768), max(0, size - 65536)}):
            stream.seek(start)
            sample.update(stream.read(65536))
        if identity != local._stamp(os.fstat(stream.fileno())):
            raise ValueError
    return [*identity, sample.hexdigest()]


def _source(home, source):
    if source.startswith(('https://', 'http://')):
        # Keep only a public episode address. In particular, never retain a CDN URL.
        canonical = recording.public_url(source)
        if not re.fullmatch(r'https://www\.bilibili\.com/video/(?:BV[0-9A-Za-z]{10}|av[0-9]+)/(?:\?p=[0-9]+)?', canonical):
            raise ValueError
        return canonical, []
    path = Path(source)
    local._local(path)
    if path.suffix.lower() not in MEDIA or not _permitted(home, path):
        raise ValueError
    with _source_directory(path.parent), ExitStack() as stack:
        identity = local._stamp(local._pin(path, stack))
        path = path.resolve(strict=True)
        if not identity[2] or not _permitted(home, path):
            raise ValueError
        return str(path), _media(path)


def _checkpoint(path):
    try:
        raw, info = local._read(path, _LIMIT)
    except FileNotFoundError:
        return [], b''
    return [*info, hashlib.sha256(raw).hexdigest()], raw


def register(home, source, options, audio, precise, redo, subtitles=None, recovery=None):
    device, force, vocals, top = options
    try:
        source, identity = _source(home, source)
        lesson = recording.folder_for(source, vocals=vocals, home=home).name
        data = dict(owner=_owner(home), source=source, identity=identity, lesson=lesson, device=device, force=force,
                    vocals=vocals, top=top, audio=audio, precise=precise, redo=redo if force else 0,
                    sidecar=bool(subtitles), stage='', checkpoint=[], wav=[])
        key = _key(data)
        if recovery:
            action, previous = recovery
            if key != _key(previous) or store.records(home).get(key) != previous:
                return None
            if 'relocated' in previous:
                _check(previous, key)
                folder = _folder(home, previous, source)
                if identity != previous['identity'] or data['owner'] != previous['owner']:
                    return None
                lesson = data['lesson'] = folder.name
                data['relocated'] = previous['relocated']
            if action != 'redo':
                if identity != previous['identity'] or lesson != previous['lesson']:
                    return None
                return key, previous
        if store.put(home, key, data):
            return key, data
    except _ERRORS:
        pass  # A non-recoverable source must not break an existing import path.


def observer(home, task, emit):
    """Track only committed checkpoints. 'done' also fires on cancellation and error."""
    if not task:
        return emit
    key, data = task
    folder = home / 'lessons' / data['lesson']

    incomplete = False

    def forward(kind, value):
        nonlocal data, incomplete
        try:
            if kind == 'ocr_incomplete':
                incomplete = True
                return
            if kind == 'lesson' and value[0].parent == folder and not incomplete:
                if not store.drop(home, key, expected=data):
                    emit('status', '分析已完成，未能更新中断任务记录。')
            elif kind == 'analysis_progress':
                stage = {'日语识别': 'asr', '加载中文字幕模型': 'ocr', '中文字幕': 'ocr'}.get(value[0])
                if stage:
                    with local._directory(folder):
                        checkpoint, _ = _checkpoint(folder / (stage + '353.json'))
                        wav = data['wav'] or _media(folder / 'audio.wav')
                    new = dict(data, stage=stage, checkpoint=checkpoint, wav=wav)
                    if new != data and store.put(home, key, new):
                        data = new
        except _ERRORS:
            emit('status', '未能更新分析恢复记录。')
        emit(kind, value)

    return forward


def _check(data, key):
    if (set(data) - {'relocated'} != set(_OPTIONS) | {'identity', 'lesson', 'stage', 'checkpoint', 'wav'}
            or not isinstance(data['source'], str) or data['device'] not in ('cpu', 'cuda')
            or not re.fullmatch('[a-f0-9]{20}', data['lesson'])
            or data['stage'] not in ('', 'asr', 'ocr')
            or any(type(data[k]) is not bool for k in ('audio', 'precise', 'vocals', 'force', 'sidecar'))
            or data['top'] not in (None, 0, .5, .7) or type(data['top']) is bool
            or type(data['redo']) is not int or data['redo'] not in (0, 1, 2)
            or (data['redo'] and not data['force']) or _key(data) != key):
        raise ValueError
    for field in ('identity', 'wav', 'checkpoint'):
        row = data[field]
        if not isinstance(row, list) or row and (len(row) != 5 or any(type(n) is not int for n in row[:4])
                                                or not re.fullmatch('[a-f0-9]{64}', row[4])):
            raise ValueError


def _folder(home, data, source):
    derived = recording.folder_for(source, vocals=data['vocals'], home=home)
    if 'relocated' not in data:
        return derived
    # Only an explicitly resumed, verified local task may reuse its original lesson id.
    if (data['relocated'] != stamp([derived.name, data['lesson'], data['identity']])
            or not Path(source).is_relative_to(home / '下载视频') or derived.exists()):
        raise ValueError
    folder = home / 'lessons' / data['lesson']
    _check_folder(folder)
    if (_media(folder / 'audio.wav') != data['wav']
            or read(folder / 'course35.json', {}).get('source') not in (None, '', source)):
        raise ValueError
    return folder


def _check_folder(folder):
    # No links anywhere on the path or among the files reused by recording.run.
    if os.path.lexists(folder.parent):
        with local._directory(folder.parent):
            if os.path.lexists(folder):
                with local._directory(folder):
                    for path in folder.iterdir():
                        local._stamp(local._info(path))


def _progress(folder, data):
    stage = data['stage']
    wav = folder / 'audio.wav'
    if not stage or not data['wav'] or _media(wav) != data['wav']:
        raise ValueError
    with wave.open(str(wav), 'rb') as audio:
        frames = audio.getnframes()
        if not frames or (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (16000, 1, 2):
            raise ValueError
        audio.setpos(frames - 1)
        if len(audio.readframes(1)) != 2:
            raise ValueError
    current, raw = _checkpoint(folder / (stage + '353.json'))
    if current != data['checkpoint']:
        raise ValueError
    saved = json.loads(raw) if raw else {}
    wav_key = stamp([*data['wav'][2:4], 'turbo10'])
    if stage == 'asr':
        frame, rows = saved['frame'], saved['rows']
        if (saved.keys() != {'key', 'frame', 'rows'} or saved['key'] != wav_key
                or type(frame) is not int or not 0 < frame <= frames
                or frame == frames and not rows
                or not isinstance(rows, list) or rows and not valid_lines(rows)
                or any(not 0 <= a < b <= frame / 16000 + 1 or type(flag) is not bool
                       for a, b, _, flag in rows)):
            raise ValueError
        return f'日语转写已完成 {frame / 16000:.1f} / {frames / 16000:.1f} 秒'

    expected, rows = _ocr_key(folder, data, frames)
    hints = saved.get('hints', [])
    if (data['checkpoint'] and (saved.keys() != {'key', 'hints'} or saved['key'] != expected)
            or not isinstance(hints, list) or len(hints) > len(rows) or not all(isinstance(v, str) for v in hints)):
        raise ValueError
    return f'中文 OCR 已完成 {len(hints)} / {len(rows)} 句'


def _ocr_key(folder, data, frames):
    if data['top'] is None or data['audio'] or not data['identity']:
        raise ValueError
    if data['force'] and data['redo'] != 2 and (folder / 'asr353.json').exists():
        # During replacement recording defers publishing the new Japanese transcript.
        job = json.loads(local._read(folder / 'asr353.json', _LIMIT)[0])
        if job['frame'] != frames or job['key'] != stamp([*data['wav'][2:4], 'turbo10']):
            raise ValueError
        rows = job['rows']
    elif data['redo'] == 2 and (folder / 'timeline351.json').exists():
        rows = content(dict(read(folder / 'course35.json', {}), folder=folder))[0]
    else:
        rows = read(folder / 'turbo10.json', [])
    if not valid_lines(rows):
        raise ValueError
    size, mtime = data['identity'][2:4]
    return stamp([data['source'], mtime, size, rows, data['top'], data['precise']]), rows


def describe(w, key, data):
    try:
        _check(data, key)
        if data['owner'] != _owner(w.study_home):
            return '节目分析', '记录不属于当前学习库。', False, False
        source, identity = _source(w.study_home, data['source'])
        if source != data['source']:
            raise ValueError
        folder = _folder(w.study_home, data, source)
        _check_folder(folder)
    except _ERRORS:
        return '节目分析', '原片缺失、位置不可用或参数异常。请从节目库重新导入。', False, False
    title = '节目分析 · ' + (Path(source).name if identity else 'B 站 ' + source.split('/video/')[1].rstrip('/'))
    if data['sidecar']:
        return title, '配对字幕未保存到恢复记录。请重新选择原片与字幕。', False, False
    if identity != data['identity'] or folder.name != data['lesson']:
        safe = folder.name != data['lesson'] and not folder.exists() and not data['redo']
        return title, '原片已变化。不能续用旧断点，请核对来源后重新导入。', False, safe
    if data['vocals'] and not w.vocal_available:
        return title, '请先准备人声分离资源。', False, False
    settings = ['CPU' if data['device'] == 'cpu' else 'GPU', '人声分离' if data['vocals'] else '原声']
    if not identity:
        settings.append('公开节目，重做可能重新联网读取')
    if data['audio'] or data['top'] is None or not identity:
        settings.append('仅音频' if data['audio'] else '关闭 OCR')
    else:
        settings.append(f'OCR 底部 {round((1-data["top"])*100)}%' + (' 三帧' if data['precise'] else ''))
    settings.append(('全部步骤', '仅日语转写', '仅中文 OCR')[data['redo']])
    try:
        detail, ready = _progress(folder, data), True
    except _ERRORS + (AttributeError,):
        detail, ready = '无匹配的完整断点。请核对后重做。', False
    return title, ' · '.join(settings) + '\n' + detail + '\n重做前会另存已有断点。', ready, True


def _preserve(home, folder, names=_FILES):
    with local._directory(home):
        for name in names:
            path = folder / name
            if not os.path.lexists(path):
                continue
            with local._directory(folder):
                raw, _ = local._read(path, _LIMIT)
            root = home / BACKUPS
            root.mkdir(exist_ok=True)
            with local._directory(root):
                dest = root / f'{path.stem}-{hashlib.sha256(raw).hexdigest()}.json'
                if not os.path.lexists(dest):
                    with dest.open('xb') as out:
                        out.write(raw)
                        out.flush()
                        os.fsync(out.fileno())
                if local._read(dest, _LIMIT)[0] != raw:
                    raise ValueError


def resume(w, key, data, redo=False):
    if not w.available() or not w.allow_switch():
        return False
    home = w.study_home
    if store.records(home).get(key) != data or not describe(w, key, data)[3 if redo else 2]:
        return False
    source = data['source']
    folder = _folder(home, data, source)
    if redo:
        _preserve(home, folder)
    elif data['stage'] == 'asr' and data['top'] is not None and not data['audio'] and not data['redo']:
        # The final Japanese rows are not known yet. An older OCR checkpoint
        # may no longer match them and would otherwise be replaced silently.
        _preserve(home, folder, ('ocr353.json',))
    w.auto.setChecked(False)
    w.reader.auto.setChecked(False)
    w.source.setText(source)
    options = data['device'], data['force'], data['vocals'], data['top']
    return w.launch_analysis(source, int(data['audio']), options,
                             recovery=('redo' if redo else data['stage'], data))
