"""An optional local study folder belonging to one installation only."""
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


def study_root(program):
    """A missing drive or broken binding must never look like a new guest."""
    program = Path(program)
    try:
        config = program / CONFIG
        if not _exists(config) and not _exists(program / EXTERNAL):
            return program
        data = json.loads(_read(config))
        if not isinstance(data, dict) or not isinstance(data.get('path'), str):
            raise ValueError
        token = _read(program / EXTERNAL)
        if not re.fullmatch('[0-9a-f]{32}', token) or data.get('id') != token:
            raise ValueError
        target = Path(data['path'])
        _separate(program, target)
        local_folder(target)
        if (_read(target / OWNER) != token or not isinstance(data.get('program'), str)
                or Path(data['program']) != program):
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
