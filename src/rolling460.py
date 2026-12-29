"""Opt-in automatic learning archives, scoped to a single study library."""
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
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
import time
import zipfile

from PySide6.QtCore import QIODevice, QLockFile, QSaveFile

import appearance450 as local
import archive35


FILE = 'rolling460.json'
DIRECTORY = '学习备份'
_NAME = re.compile(r'自动-[0-9]{8}-[0-9]{6}-[0-9a-f]{32}\.zip')
_MARK = b'HoshiRadio:rolling460:'
_INVALID = '自动备份设置无效。'


@dataclass(frozen=True)
class Settings:
    days: int = 0
    keep: int = 3
    last: float = 0
    owned: tuple[tuple[str, str], ...] = field(default=(), repr=False)


def _check(days, keep):
    if type(days) is not int or days not in (0, 1, 3, 7) or type(keep) is not int or not 1 <= keep <= 10:
        raise ValueError(_INVALID)


def _read(home):
    try:
        data, _ = local._read(home / FILE, 8192)
    except FileNotFoundError:
        return Settings()
    try:
        raw = json.loads(data.decode('utf8'))
    except RecursionError as exc:
        raise ValueError(_INVALID) from exc
    if (type(raw) is not dict or raw.keys() != {'v', 'days', 'keep', 'last', 'owned'}
            or type(raw['v']) is not int or raw['v'] != 1
            or type(raw['last']) not in (float, int) or not 0 <= raw['last'] < 32503680000
            or type(raw['owned']) is not list or len(raw['owned']) > 10):
        raise ValueError(_INVALID)
    _check(raw['days'], raw['keep'])
    owned = {}
    for entry in raw['owned']:
        if (type(entry) is not list or len(entry) != 2 or not all(type(s) is str for s in entry)
                or not _NAME.fullmatch(entry[0]) or not re.fullmatch('[0-9a-f]{64}', entry[1])
                or entry[0] in owned):
            raise ValueError(_INVALID)
        owned[entry[0]] = entry[1]
    return Settings(raw['days'], raw['keep'], raw['last'], tuple(owned.items()))


def load(home):
    try:
        with local._directory(Path(home)):
            return _read(Path(home))
    except (OSError, ValueError):
        return Settings()


def directory(home):
    root = Path(home) / DIRECTORY
    with local._directory(root.parent):
        if os.path.lexists(root):
            with local._directory(root):
                pass
    return root


def due(settings, now):
    return settings.days > 0 and (not settings.last or now - settings.last >= settings.days * 86400)


@contextmanager
def _locked(home):
    # Serialize preference changes and rotation across windows/processes.
    # Keep the lock out of the library, including after an interrupted run.
    with local._directory(home) as (device, inode):
        path = Path(tempfile.gettempdir()) / f'HoshiRadio-460-{device}-{inode}.lock'
        lock = QLockFile(str(path))
        lock.setStaleLockTime(0)
        if not lock.tryLock(0):
            raise OSError('此学习库正在自动备份，请稍后再试。')
        try:
            yield _read(home)
        finally:
            lock.unlock()


def _write(home, previous, settings):
    if _read(home) != previous:
        raise ValueError('自动备份设置已变化，请重试。')
    data = json.dumps(dict(v=1, **asdict(settings)), ensure_ascii=False).encode('utf8')
    dest = QSaveFile(str(home / FILE))
    dest.setDirectWriteFallback(False)
    if not dest.open(QIODevice.WriteOnly) or dest.write(data) != len(data) or not dest.commit():
        raise OSError('无法保存自动备份设置。')


def save(home, days, keep):
    _check(days, keep)
    home = Path(home)
    with _locked(home) as previous:
        updated = replace(previous, days=days, keep=keep)
        _write(home, previous, updated)
        return updated


def _inputs(home):
    """Reject links before backup() traverses lessons or SQLite opens sidecars."""
    names = set()
    for name in (archive35.DB, archive35.ACTIVITY, archive35.AI_USAGE, archive35.VOCAB):
        try:
            local._stamp(local._info(home / name))
        except FileNotFoundError:
            continue
        names.add(name)
        if name != archive35.VOCAB:
            for suffix in ('-wal', '-shm', '-journal'):
                try:
                    local._stamp(local._info(home / (name + suffix)))
                except FileNotFoundError:
                    pass
    lessons = home / 'lessons'
    if os.path.lexists(lessons):
        with local._directory(lessons):
            for folder in lessons.iterdir():
                if stat.S_ISREG(local._info(folder).st_mode):
                    continue
                with local._directory(folder):
                    for path in folder.iterdir():
                        name = path.relative_to(home).as_posix()
                        if archive35.allowed(name):
                            local._stamp(local._info(path))
                            names.add(name)
    return names


def _validate(path, expected):
    """Check the newly written payload using restore's validators, one file at a time."""
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if (not expected or len(names) != len(expected) + 1 or set(names) != expected | {archive35.META}
                or archive.read(archive35.META) != archive35.FORMAT):
            raise ValueError('备份校验失败。')
        for name in names:
            if name == archive35.META:
                continue
            if archive.getinfo(name).file_size >= shutil.disk_usage(path.parent).free:
                raise OSError('磁盘空间不足，无法校验备份。')
            member = path.parent / Path(name).name
            with archive.open(name) as src, member.open('xb') as out:
                shutil.copyfileobj(src, out)
            archive35.validate(member)
            member.unlink()


def _discard(root, record):
    """Never infer ownership by scanning the directory or matching a prefix."""
    name, digest = record
    path = root / name
    try:
        stamp = local._stamp(local._info(path))
        if os.name == 'nt':
            import _winapi
            import ctypes
            import msvcrt
            # Deny concurrent writers and delete by the exact verified handle.
            handle = _winapi.CreateFile(str(path), _winapi.GENERIC_READ | 0x10000,
                                        0, 0, _winapi.OPEN_EXISTING, 0x00200000, 0)
            try:
                fd = msvcrt.open_osfhandle(handle, os.O_BINARY | os.O_RDONLY)
            except BaseException:
                _winapi.CloseHandle(handle)
                raise
            source = os.fdopen(fd, 'rb')
        else:
            source = path.open('rb')
        with source:
            if (local._stamp(os.fstat(source.fileno())) != stamp
                    or hashlib.file_digest(source, 'sha256').hexdigest() != digest):
                return
            with zipfile.ZipFile(source) as archive:
                if archive.comment != _MARK + name.encode('utf8'):
                    return
            if os.name == 'nt':
                kernel = ctypes.windll.kernel32
                handle = ctypes.c_void_p(handle)
                streams = ctypes.create_string_buffer(1024)
                if (kernel.GetFileInformationByHandleEx(handle, 7, streams, len(streams))
                        and not any(streams.raw[:4])):  # No additional NTFS data streams.
                    flag = ctypes.c_ubyte(1)
                    kernel.SetFileInformationByHandle(handle, 4, ctypes.byref(flag), 1)
            elif local._stamp(local._info(path)) == stamp:
                path.unlink()
    except (OSError, ValueError, zipfile.BadZipFile):
        pass  # A missing, busy or changed archive is no longer ours to rotate.


def run(home) -> Path:
    """Run now when enabled. The scheduler separately checks due()."""
    home = Path(home)
    with _locked(home) as settings:
        if not settings.days:
            raise ValueError('请先开启自动备份。')
        root = directory(home)
        root.mkdir(exist_ok=True)
        name = datetime.now().strftime('自动-%Y%m%d-%H%M%S-') + secrets.token_hex(16) + '.zip'
        target = root / name
        with local._directory(root), tempfile.TemporaryDirectory(dir=home) as tmp:
            staged = Path(tmp) / name
            expected = _inputs(home)
            archive35.backup(home, staged)
            with zipfile.ZipFile(staged, 'a') as archive:
                archive.comment = _MARK + name.encode('utf8')
            _validate(staged, expected)
            with staged.open('rb') as source:
                stamp = local._stamp(os.fstat(source.fileno()))
                digest = hashlib.file_digest(source, 'sha256').hexdigest()
            if os.name == 'nt':
                staged.rename(target)  # Unlike replace(), fails on collision.
            else:
                os.link(staged, target)
                staged.unlink()
            records = ((name, digest), *settings.owned)
            with ExitStack() as pins:
                try:
                    if local._stamp(local._pin(target, pins)) != stamp:
                        raise ValueError('备份文件已变化。')
                    updated = replace(settings, last=time.time(), owned=records[:settings.keep])
                    _write(home, settings, updated)
                except BaseException:
                    pins.close()
                    _discard(root, records[0])
                    raise
                if local._stamp(local._info(target)) == stamp:
                    for record in records[settings.keep:]:
                        _discard(root, record)
        return target
