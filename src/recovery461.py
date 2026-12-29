"""Validated preview, same-volume replacement and restart-safe rollback of study files."""
from contextlib import contextmanager, ExitStack, suppress
from dataclasses import dataclass, field
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import tempfile
import zipfile


JOURNAL = '.recover461.json'


class ChangedError(ValueError):
    """The source or the restore targets have changed since preview."""


class SpaceError(ValueError):
    """The volume has too little free space for this restore."""


class BusyError(ValueError):
    """Another operation is using the current library."""


class PendingError(RuntimeError):
    """Do not reopen or write the library until recovery succeeds."""


@dataclass(frozen=True)
class Plan:
    names: tuple[str, ...]
    added: tuple[str, ...]
    replaced: tuple[str, ...]
    size: int
    _source: tuple = field(repr=False)
    _entries: tuple = field(repr=False)


@contextmanager
def _guard(home):
    import appearance450 as local
    from PySide6.QtCore import QLockFile
    # Same lock as automatic backups, independent of whether scheduling is configured.
    with local._directory(home) as (device, inode):
        lock = QLockFile(str(Path(tempfile.gettempdir()) / f'HoshiRadio-460-{device}-{inode}.lock'))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise BusyError
        try:
            yield
        finally:
            lock.unlock()


def _idle(home):
    import archive35 as a
    if any(os.path.lexists(home / (db + suffix)) for db in (a.DB, a.ACTIVITY, a.AI_USAGE)
           for suffix in ('-wal', '-shm', '-journal')):
        raise BusyError


def _digest(path):
    import appearance450 as local
    try:
        stamp = local._stamp(local._info(path))
    except FileNotFoundError:
        return None
    with path.open('rb') as stream:
        if stamp != local._stamp(os.fstat(stream.fileno())):
            raise ChangedError
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    if local._stamp(local._info(path)) != stamp:
        raise ChangedError
    return digest


def _publish(source, target):
    if os.name == 'nt':
        source.rename(target)  # Never clobber a name created by another process.
    else:
        os.link(source, target)
        source.unlink()


def _inspect(home, source, stage):
    import archive35 as a
    import rolling460 as rolling
    import appearance450 as local
    if os.path.lexists(home / JOURNAL):
        raise PendingError
    _idle(home)
    rolling.directory(home)
    current = rolling._inputs(home)
    entries, added, replaced = [], [], []
    with ExitStack() as pins:
        local._local(source)
        if source.parent.name:
            pins.enter_context(local._directory(source.parent))
        stamp = local._stamp(local._pin(source, pins))
        library = home.stat()
        signature = (home, library.st_dev, library.st_ino, source, stamp, _digest(source))
        with zipfile.ZipFile(source) as z:
            names = z.namelist()
            if (a.META not in names or len(names) < 2 or len(names) != len(set(names))
                    or z.getinfo(a.META).file_size != len(a.FORMAT) or z.read(a.META) != a.FORMAT
                    or any(i.orig_filename != i.filename or stat.S_ISLNK(i.external_attr >> 16)
                           or i.flag_bits & 1 for i in z.infolist())):
                raise ValueError('请选择本程序导出的学习备份')
            names.remove(a.META)
            if not all(a.allowed(n) for n in names):
                raise ValueError('备份包含未知条目')
            size = sum(z.getinfo(n).file_size for n in names)
            if size >= shutil.disk_usage(home).free:
                raise SpaceError
            for n in names:
                target = home / n
                old = _digest(target)
                if (old is not None) != (n in current):
                    raise ChangedError
                (replaced if old else added).append(n)
                path = stage / n
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open(n) as src, path.open('xb') as out:
                    shutil.copyfileobj(src, out)
                a.validate(path)
                entries.append((n, old, _digest(path)))
        if local._stamp(local._info(source)) != stamp:
            raise ChangedError
    return Plan(tuple(names), tuple(added), tuple(replaced), size, signature, tuple(entries))


def preview(home, source):
    home = Path(home)
    with _guard(home), tempfile.TemporaryDirectory(dir=home) as tmp:
        return _inspect(home, Path(source), Path(tmp))


def _rollback(home):
    import archive35 as a
    import appearance450 as local
    _idle(home)
    journal = home / JOURNAL
    data, stamp = local._read(journal, 32 * 1024 * 1024)
    token, entries = json.loads(data.decode('utf8'))
    if not re.fullmatch('[a-f0-9]{32}', token) or not isinstance(entries, list) or not entries:
        raise PendingError
    folder = home / ('.recover461-' + token)
    actions, seen = [], set()
    with local._directory(folder):
        for i, (name, old, new) in enumerate(entries):
            if (not a.allowed(name) or name in seen or not re.fullmatch('[a-f0-9]{64}', new)
                    or old is not None and not re.fullmatch('[a-f0-9]{64}', old)):
                raise PendingError
            seen.add(name)
            target, saved = home / name, folder / str(i)
            with local._directory(target.parent):
                actual, prior = _digest(target), _digest(saved)
            if prior is None and actual == old:
                continue
            if prior != old or actual not in (None, new):
                raise PendingError
            actions.append((target, saved, actual, prior))
        # Validate the complete interrupted transaction before changing any file.
        for target, saved, actual, prior in reversed(actions):
            with local._directory(target.parent):
                if _digest(target) != actual or _digest(saved) != prior:
                    raise PendingError
                if prior is None:
                    target.unlink()
                else:
                    saved.replace(target)
        if local._read(journal, 32 * 1024 * 1024) != (data, stamp):
            raise PendingError
        journal.unlink()
    with suppress(OSError):
        folder.rmdir()


def recover(home):
    """Call before opening any learning database, including after changing profiles."""
    home = Path(home)
    try:
        if not os.path.lexists(home / JOURNAL):
            return False
        with _guard(home):
            _rollback(home)
        return True
    except Exception as exc:
        raise PendingError('上次恢复未完成，请保留当前资料及恢复前快照。') from exc


def _install(home, stage, entries):
    import appearance450 as local
    for name, old, _ in entries:
        parent = (home / name).parent
        if parent != home:
            (home / 'lessons').mkdir(exist_ok=True)
            with local._directory(home / 'lessons'):
                parent.mkdir(exist_ok=True)
        with local._directory(parent):
            if _digest(home / name) != old:
                raise ChangedError
    token = secrets.token_hex(16)
    folder = home / ('.recover461-' + token)
    folder.mkdir()
    mark = stage / JOURNAL
    data = json.dumps([token, entries], ensure_ascii=False).encode('utf8')
    if len(data) > 32 * 1024 * 1024:
        raise ValueError('备份文件数过多')
    with mark.open('xb') as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    _publish(mark, home / JOURNAL)
    try:
        with local._directory(folder):
            for i, (name, old, new) in enumerate(entries):
                target = home / name
                with local._directory(target.parent):
                    if _digest(target) != old:
                        raise ChangedError
                    if old:
                        _publish(target, folder / str(i))
                    _publish(stage / name, target)
                    if _digest(target) != new:
                        raise ChangedError
            if local._read(home / JOURNAL, len(data))[0] != data:
                raise PendingError
            (home / JOURNAL).unlink()
    except Exception:
        try:
            _rollback(home)
        except Exception as exc:
            raise PendingError from exc
        raise
    with suppress(OSError, ValueError), local._directory(folder):
        for i, (_, old, _) in enumerate(entries):
            saved = folder / str(i)
            if old and _digest(saved) == old:
                saved.unlink()
    with suppress(OSError):
        folder.rmdir()


def restore(home, source, *, plan=None):
    import archive35 as a
    import appearance450 as local
    import rolling460 as rolling
    home, source = Path(home), Path(source)
    with _guard(home), tempfile.TemporaryDirectory(dir=home, ignore_cleanup_errors=True) as tmp:
        stage = Path(tmp)
        checked = _inspect(home, source, stage)
        if plan is not None and plan != checked:
            raise ChangedError
        dest = rolling.directory(home)
        dest.mkdir(exist_ok=True)
        safety = dest / datetime.now().strftime('恢复前-%Y%m%d-%H%M%S-%f.zip')
        with local._directory(dest), ExitStack() as pins:
            _idle(home)
            snapshot = stage / 'before.zip'
            a.backup(home, snapshot, allow_empty=True)
            with zipfile.ZipFile(snapshot) as z:
                if (set(z.namelist()) != rolling._inputs(home) | {a.META}
                        or z.read(a.META) != a.FORMAT or z.testzip()):
                    raise ChangedError
            _publish(snapshot, safety)
            local._stamp(local._pin(safety, pins))
            _idle(home)
            _install(home, stage, checked._entries)
    return safety
