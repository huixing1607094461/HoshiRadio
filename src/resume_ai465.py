"""A request plan contains no credentials, endpoint, transcript or explanation."""
from dataclasses import dataclass
from hashlib import sha256
import json
import re
from urllib.parse import urlsplit

import courses
from knowledge430 import source
from notes355 import DEPTHS, valid_record
import taskstore465 as store


_ERRORS = (ValueError, TypeError, OSError, KeyError, AttributeError, IndexError, OverflowError, RecursionError)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _identity(folder, rows):
    # Include context lines, translations and the identity of this library's audio.
    audio = courses.file_stamp(folder/'audio.wav')
    if not audio:
        raise ValueError()
    return _digest([audio, rows])


def _live(w):
    return _identity(w.lesson_dir, [(w.key_at(i), w.rows[i][1], w.zh[i], bool(w.cues[i][-1]))
                                   for i in w.cues])


@dataclass
class Pending:
    home: object
    key: str
    data: dict
    left: set

    def finish(self, i):
        if i in self.left:
            self.left.remove(i)
            if not self.left:
                store.drop(self.home, self.key, self.data)


def begin(w, feature, indices):
    """One bounded checkpoint per confirmed group. Saved notes are the progress log."""
    folder = w.lesson_dir
    if not folder or folder.parent != w.study_home/'lessons' or not re.fullmatch('[a-f0-9]{20}', folder.name):
        return
    wanted = {i for i in indices if i in w.cues and not w.cues[i][-1] and not w.note_for(i)}
    if not wanted or max(wanted) >= 60000:
        return
    # One bit per sentence keeps even a long, sparse selection under 16 KiB.
    bits = bytearray(max(wanted)//8+1)
    for i in wanted:
        bits[i//8] |= 1 << (i%8)
    try:
        data = dict(lesson=folder.name, feature=feature, depth=w.depth.currentText(),
                    params=_digest(w.reader.cfg()[:2]), rows=bits.hex(), source=_live(w))
        key = 'ai-' + _digest(data)
        if store.put(w.study_home, key, data):
            return Pending(w.study_home, key, data, wanted)
    except _ERRORS:
        pass
    w.status.setText('讲解任务记录未保存，退出后可能无法续接。')


def _check(w, key, data, *, copied_folder=None):
    if (set(data) != {'lesson','feature','depth','params','rows','source'}
            or data['feature'] not in ('单句','批量','自动逐句') or data['depth'] not in DEPTHS
            or not re.fullmatch('[a-f0-9]{20}', data['lesson'])
            or not re.fullmatch('[a-f0-9]{64}', data['params'])
            or not 2 <= len(data['rows']) <= 15000 or key != 'ai-' + _digest(data)):
        raise ValueError()
    folder = w.study_home/'lessons'/data['lesson']
    entry = {'folder':folder}
    stamp = source(entry)
    courses.file_stamp(folder/'course35.json')
    courses.file_stamp(folder/'context35.json')
    info = courses.read(folder/'course35.json', {})
    entry.update({k:info[k] for k in ('title','audio','clean','source','ocr') if k in info})
    edits = courses.read(folder/'edits.json', {})
    book = courses.read(folder/'notebook35.json', {})
    if not all(valid_record(v) for v in book.values()):
        raise ValueError()
    rows = [(k, edits.get(k, line), book.get(k, {}).get('zh', zh), bool(flag and k not in edits))
            for _, _, line, flag, zh, k in courses.content(entry, with_keys=True)]
    bits = bytes.fromhex(data['rows'])
    ids = [i for i in range(len(bits)*8) if bits[i//8] & (1 << (i%8))]
    if (not ids or ids[-1] >= len(rows) or data['feature'] == '单句' and len(ids) != 1
            or any(rows[i][-1] for i in ids)
            or data['source'] != _identity(folder, rows) or stamp != source({'folder':folder})):
        raise ValueError()
    pending = [i for i in ids if not book.get(rows[i][0], {}).get('notes', {}).get(rows[i][1])]
    if w.lesson_dir == folder and (_live(w) != data['source'] or w.book != book):
        raise ValueError()
    if copied_folder is not None:
        return _identity(copied_folder, rows)
    return entry, pending


def _clear(w):
    i = w.lines.currentRow()
    return (not w.retired and not w.archiving and not w.account_page.frozen and not w.account_page.expiring
            and not getattr(w, 'book_dirty', False) and not w.streaming and not w.analyzing and not w.desk.ticket
            and len(w.rows) == len(w.cues) and (i < 0 or w.edit.text().strip() == w.rows[i][1]))


def describe(w, key, data):
    try:
        entry, ids = _check(w, key, data)
        title = data['feature'] + '讲解 · ' + (entry.get('title') or '本地节目')
        if not ids:
            return title, '所选台词的讲解都已保存，无需再次请求。', False, False
        if not _clear(w):
            return title, '请先保存编辑、结束其他任务后再核对。', False, False
        cfg = w.reader.cfg()
        url = urlsplit(cfg[0])
        host = url.hostname
        if (not host or not cfg[1] or url.username or host == 'api.deepseek.com' and not cfg[2]
                or not (url.scheme == 'https' or url.scheme == 'http' and host in ('localhost','127.0.0.1','::1'))):
            return title, '请先检查讲解设置中的接口、模型和密钥。', False, False
        depth = w.depth.currentText()
        same = data['params'] == _digest(cfg[:2]) and depth == data['depth']
        detail = ('' if same else '讲解参数已变化，仅可按当前设置重做。')
        numbers = '、'.join(str(i+1) for i in ids[:8])
        if len(ids) > 8:
            numbers += '…' + str(ids[-1]+1)
        detail += f'第 {numbers} 句，向 {host} 发出 {len(ids)} 次请求（{depth}）。'
        detail += '仅请求原选区内未保存的句子，可能重复计费。'
        return title, detail, same, True
    except _ERRORS:
        return '逐句讲解', '节目、台词或任务记录有变化，请回到精听室重新核对。', False, False


def resume(w, key, data, redo=False):
    """Called only after the user confirms the scope and possible duplicate billing."""
    try:
        if not _clear(w) or not w.available() or store.records(w.study_home).get(key) != data:
            return False
        before = describe(w, key, data)
        if not before[3 if redo else 2]:
            return False
        entry, ids = _check(w, key, data)
        cfg = w.reader.cfg()
        if w.lesson_dir != entry['folder']:
            w.open_entry(entry)
        if (not _clear(w) or w.lesson_dir != entry['folder'] or cfg != w.reader.cfg()
                or before != describe(w, key, data) or store.records(w.study_home).get(key) != data
                or any(w.note_for(i) or w.can_retry(i) for i in ids) or not w.available()):
            return False
        w.desk.send_jobs([(i, w.rows[i][1]) for i in ids], {}, data['feature'])
        if not w.desk.ticket:
            return False
        if w.desk.pending and w.desk.pending.key != key:
            store.drop(w.study_home, key, data)
        return True
    except _ERRORS:
        return False
