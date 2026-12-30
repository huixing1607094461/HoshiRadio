"""Rebind verified recovery records after copying a library, before publishing it."""
import hashlib
import json
from pathlib import Path
import re
from types import SimpleNamespace
import wave

import analysis465 as analysis
import appearance450 as local
import courses
import recording
import resume_ai465 as ai
from resume353 import stamp
import taskstore465 as store


def _ai(old, new, key, data):
    if not re.fullmatch('[a-f0-9]{20}', data['lesson']):
        raise ValueError
    source = old / 'lessons' / data['lesson']
    target = new / 'lessons' / data['lesson']
    for folder in (source, target):
        analysis._check_folder(folder)
    if analysis._media(source / 'audio.wav')[2:] != analysis._media(target / 'audio.wav')[2:]:
        raise ValueError
    identity = ai._check(SimpleNamespace(study_home=old, lesson_dir=None), key, data, copied_folder=target)
    updated = dict(data, source=identity)
    new_key = 'ai-' + ai._digest(updated)
    ai._check(SimpleNamespace(study_home=new, lesson_dir=None), new_key, updated)
    return new_key, updated


def _rewrite(path, data, rewrites):
    courses.write(path, data)
    if rewrites is not None:
        # Bind the receipt to the exact JSON we generated, not arbitrary later file contents.
        rewrites[path] = hashlib.sha256(json.dumps(data, ensure_ascii=False).encode('utf-8')).hexdigest()


def _analysis(old, new, key, data, rewrites):
    analysis._check(data, key)
    if data['owner'] != analysis._owner(old) or data['sidecar']:
        raise ValueError
    source, identity = analysis._source(old, data['source'])
    original = analysis._folder(old, data, source)
    analysis._check_folder(original)
    if identity != data['identity'] or source != data['source'] or original.name != data['lesson']:
        raise ValueError
    analysis._progress(original, data)

    target = new / 'lessons' / original.name
    analysis._check_folder(target)
    wav = analysis._media(target / 'audio.wav')
    if wav[2:] != data['wav'][2:]:
        raise ValueError
    updated = dict(data, wav=wav)
    if identity and Path(source).is_relative_to(old):
        relative = Path(source).relative_to(old)
        if not relative.is_relative_to('下载视频'):
            raise ValueError
        moved, copied = analysis._source(new, str(new / relative))
        if copied[2:] != identity[2:]:
            raise ValueError
        derived = recording.folder_for(moved, vocals=data['vocals'], home=new)
        updated.update(source=moved, identity=copied,
                       relocated=stamp([derived.name, target.name, copied]))
    if analysis._folder(new, updated, updated['source']) != target:
        raise ValueError

    name = data['stage'] + '353.json'
    checkpoint, raw = analysis._checkpoint(target / name)
    if checkpoint and data['stage'] == 'ocr' and source != updated['source']:
        # OCR includes the absolute source in its key. Only rewrite a matching copy.
        saved = json.loads(analysis._checkpoint(original / name)[1])
        with wave.open(str(target / 'audio.wav'), 'rb') as audio:
            expected, _ = analysis._ocr_key(target, updated, audio.getnframes())
        migrated = dict(saved, key=expected)
        if json.loads(raw) == saved:
            _rewrite(target / name, migrated, rewrites)
            checkpoint, raw = analysis._checkpoint(target / name)
        if json.loads(raw) != migrated:
            raise ValueError
    elif checkpoint[2:] != data['checkpoint'][2:]:
        raise ValueError
    updated['checkpoint'] = checkpoint
    new_key = analysis._key(updated)
    analysis._check(updated, new_key)
    analysis._progress(target, updated)
    return new_key, updated


def adapt_tasks(old: Path, new: Path, *, rewrites=None):
    """Only the destination changes. Downloads already use relative filenames."""
    if (old.is_relative_to(new) or new.is_relative_to(old)
            or analysis._owner(old) != analysis._owner(new)):
        raise ValueError('请核对所选学习库和账号。')
    with local._directory(old), local._directory(new):
        entries, original = store._load(old)
        copied, current = store._load(new)
        if copied != entries:
            raise ValueError('迁移期间中断任务记录已变化。')
        result = {}
        for key, data in entries.items():
            before = key
            try:
                if key.startswith('analysis-'):
                    key, data = _analysis(old, new, key, data, rewrites)
                elif key.startswith('ai-'):
                    key, data = _ai(old, new, key, data)
            except analysis._ERRORS + (AttributeError, IndexError):
                # Keep unverified records disabled. Never resume a local task from the old drive.
                source = data.get('source')
                if (key.startswith('analysis-') and isinstance(source, str)
                        and Path(source).is_relative_to(old)):
                    data = dict(data, source='')
            if key in result or key != before and key in entries:
                raise ValueError('迁移后的中断任务互相冲突。')
            result[key] = data
        if result == entries:
            return
        payload = dict(version=1, items=result)
        if (not store._valid(result) or len(store._bytes(payload)) > store._LIMIT
                or store._load(old)[1] != original or store._load(new)[1] != current):
            raise ValueError('中断任务记录过大或发生变化。')
        _rewrite(new / store.FILE, payload, rewrites)
        if store._load(new)[0] != result:
            raise ValueError('迁移后中断任务核对失败。')
