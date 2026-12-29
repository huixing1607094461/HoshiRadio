"""An optional local study folder belonging to one installation only."""
from contextlib import contextmanager, suppress
import json
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile


CONFIG = '.study-location.json'
EXTERNAL = '.study-external'
OWNER = '.study-owner'
RELOCATING = '.study-relocate.lock'


class StudyLocationError(ValueError):
    pass


def _exists(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def _normal(path, directory):
    info = path.lstat()
    if (getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else
                    stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 4096)):
        raise StudyLocationError('请选择普通本地目录，不能使用链接或特殊文件。')


def local_folder(path):
    if not path.is_absolute() or '..' in path.parts or path.anchor.startswith(('\\', '//')):
        raise StudyLocationError('请选择本机磁盘上的完整路径。')
    if os.name == 'nt':
        import ctypes
        device = ctypes.create_unicode_buffer(32768)
        if (not re.fullmatch('[A-Za-z]:', path.drive)
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3)
                or not ctypes.windll.kernel32.QueryDosDeviceW(path.drive, device, len(device))
                or not device.value.startswith('\\Device\\') or device.value.count('\\') != 2
                or any(':' in part or part.rstrip(' .') != part for part in path.parts[1:])):
            raise StudyLocationError('请选择可用的本地磁盘，不能使用网络目录。')
    for folder in (*reversed(path.parents), path):
        _normal(folder, True)
    if path.resolve(strict=True) != path:
        raise StudyLocationError('请从实际磁盘位置选择目录。')


def _separate(program, target):
    if program.is_relative_to(target) or target.is_relative_to(program):
        raise StudyLocationError('请选择程序目录以外的独立位置，或使用「跟随程序」。')


def _read(path):
    _normal(path, False)
    return path.read_text('utf-8')


def _pending(program, token):
    return program / f'.study-{token}.tmp'


def study_root(program):
    """A missing drive or broken binding must never look like a new guest."""
    program = Path(program)
    try:
        config = program / CONFIG
        if not _exists(config) and not _exists(program / EXTERNAL):
            return program
        token = _read(program / EXTERNAL)
        if not re.fullmatch('[0-9a-f]{32}', token):
            raise ValueError
        # For the first move the pending file becomes CONFIG by one rename.
        # Only a verified interrupted move may still use the combined library.
        pending = not _exists(config)
        data = json.loads(_read(_pending(program, token) if pending else config))
        if not isinstance(data, dict) or not isinstance(data.get('path'), str):
            raise ValueError
        if (data.get('id') != token or not isinstance(data.get('program'), str)
                or Path(data['program']) != program):
            raise ValueError
        if pending:
            if data.get('retained') is True:
                return program
            raise ValueError
        target = Path(data['path'])
        _separate(program, target)
        local_folder(target)
        owner = data.get('owner', token)  # 4.6.7 shared the installation token with the initial library.
        if not isinstance(owner, str) or not re.fullmatch('[0-9a-f]{32}', owner) or _read(target / OWNER) != owner:
            raise ValueError
        return target
    except (OSError, ValueError, RuntimeError) as exc:
        raise StudyLocationError('未能核对学习资料位置。请接回原磁盘并确认盘符、目录和位置记录完整，'
                                 '再重新打开程序。原资料会保留。') from exc


def check_destination(program, target):
    """Preview without making directories or writing a preference."""
    _separate(program, target)
    local_folder(target.parent)
    if os.name == 'nt' and (len(str(target)) > 160 or ':' in target.name
                            or target.name.rstrip(' .') != target.name):
        raise StudyLocationError('请使用较短的有效目录名。')
    for parent in target.parents:
        if (parent.name.casefold() == 'profiles365'
                or _exists(parent / OWNER) or _exists(parent / 'HoshiRadio.exe')
                or _exists(parent / '.desktop-ready')):
            raise StudyLocationError('请勿把新资料放进其他学习库或程序目录。')
    if _exists(target):
        local_folder(target)
        if any(target.iterdir()):
            raise StudyLocationError('目标资料目录已有内容。请另选位置，原资料不会被覆盖。')


def bind_study_root(program, target):
    """Reserve an empty destination only after the user confirms the choice."""
    current = study_root(program)
    if current == target:
        return current
    if current != program:
        raise StudyLocationError('此安装已有独立学习库，请保留原目录。')
    check_destination(program, target)
    target.mkdir(exist_ok=True)
    local_folder(target)
    with tempfile.TemporaryFile(dir=target):
        pass
    token = secrets.token_hex(16)
    data = json.dumps(dict(id=token, path=str(target), program=str(program)), ensure_ascii=False)
    created = []
    try:
        for path, text in ((target / OWNER, token), (program / EXTERNAL, token), (program / CONFIG, data)):
            with path.open('x', encoding='utf-8') as f:
                created.append((path, os.fstat(f.fileno())))
                f.write(text)
        if set(target.iterdir()) != {target / OWNER}:
            raise StudyLocationError('资料目录在选择后发生变化，请另选空目录。')
        return study_root(program)
    except Exception:
        for path, info in reversed(created):
            if _exists(path) and os.path.samestat(info, path.lstat()):
                path.unlink()
        raise


def release_empty_binding(program, target):
    """After a failed migration only, let the learner choose a different disk."""
    if (target != program and study_root(program) == target
            and set(target.iterdir()) == {target / OWNER}):
        (program / CONFIG).unlink()
        (program / EXTERNAL).unlink()
        (target / OWNER).unlink()


def retained_library(program):
    """Called only after verifying the active external binding with study_root."""
    return json.loads(_read(program / CONFIG)).get('retained') is True


def relocation_busy(program):
    return _exists(program / RELOCATING)


@contextmanager
def relocation_lock(program):
    local_folder(program)
    # Windows closes and removes the marker even on process termination.
    path = program / RELOCATING
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_TEMPORARY', 0)
    try:
        fd = os.open(path, flags, 0o600)
    except OSError:
        raise StudyLocationError('有其他窗口正在迁移，或程序目录无法写入。') from None
    try:
        yield
    finally:
        with suppress(OSError):
            if os.name != 'nt' and os.path.samestat(os.fstat(fd), path.lstat()):
                path.unlink()
        os.close(fd)


def check_relocation(program, source, target):
    """Check the confirmed locations again before copying or publishing."""
    local_folder(program)
    if study_root(program) != source:
        raise StudyLocationError('学习位置已经改变，请重新打开软件后核对。')
    if source.is_relative_to(target) or target.is_relative_to(source):
        raise StudyLocationError('请在原学习库之外选择独立的新目录。')
    check_destination(program, target)
    if _exists(target):
        raise StudyLocationError('目标目录已存在。请另选位置，原文件不会被覆盖。')


def _write_synced(f, text):
    f.write(text)
    f.flush()
    os.fsync(f.fileno())


def _write_temp(program, text):
    f = tempfile.NamedTemporaryFile(dir=program, prefix='.study-', suffix='.tmp',
                                    mode='w', encoding='utf-8', delete=False)
    path = Path(f.name)
    try:
        with f:
            _write_synced(f, text)
        return path
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def stage_owner(stage):
    owner = secrets.token_hex(16)
    with (stage / OWNER).open('x', encoding='ascii') as f:
        _write_synced(f, owner)
    return owner


def switch_study_root(program, source, target, owner):
    """Commit only after the caller has verified and published a complete new directory."""
    local_folder(target)
    marker, config = program / EXTERNAL, program / CONFIG
    if study_root(program) != source:
        raise StudyLocationError('学习资料位置在迁移中发生变化。')
    first = source == program
    new_marker = not _exists(marker)
    token = secrets.token_hex(16) if new_marker else _read(marker)
    data = dict(id=token, owner=owner, program=str(program), path=str(target),
                retained=first or retained_library(program))
    if _read(target / OWNER) != owner:
        raise StudyLocationError('迁移目录的标记未能通过校验。')
    pending = _pending(program, token)
    prepared = False
    temp = _write_temp(program, json.dumps(data, ensure_ascii=False))
    try:
        if not first:
            # Keep the existing marker. The new owner is unique to the new copy.
            temp.replace(config)
            return
        # On a retry after a crash only the matching pending record may exist.
        if new_marker:
            temp.rename(pending)
            prepared = True
            temp = _write_temp(program, token)
            temp.rename(marker)
        else:
            temp.replace(pending)
        pending.rename(config)
    except BaseException:
        with suppress(OSError, ValueError):
            temp.unlink(missing_ok=True)
            if prepared and not _exists(config):
                if _exists(marker) and _read(marker) == token:
                    marker.unlink()
                if not _exists(marker):
                    pending.unlink(missing_ok=True)
        raise
