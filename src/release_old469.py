"""Remove only a confirmed move's verified originals. No persistent deletion list."""
from contextlib import ExitStack
import ctypes
import hashlib
import os
from pathlib import Path
import stat

from storage_paths import CONFIG, EXTERNAL, OWNER, local_folder, relocation_lock, study_root


def _require(condition):
    if not condition:
        raise ValueError('无法核对迁移文件，已停止清理。')


def _regular(info):
    _require(not info.st_file_attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT |
             stat.FILE_ATTRIBUTE_OFFLINE | 0x40000 | 0x400000))  # No recall/cloud placeholders.


def _identity(info):
    if os.name == 'nt':
        _regular(info)
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(stream, before):
    _require(_identity(os.fstat(stream.fileno())) == before)
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    _require(_identity(os.fstat(stream.fileno())) == before)
    return (*before, digest)


def stamp(path):
    before = _identity(path.lstat())
    with path.open('rb') as stream:
        result = _read(stream, before)
    _require(_identity(path.lstat()) == before)
    return result


def _directory(pins, path, restricted, *, ancestor):
    import _winapi
    before = path.lstat()
    _regular(before)
    _require(stat.S_ISDIR(before.st_mode))
    # FILE_LIST_DIRECTORY without FILE_SHARE_DELETE pins the actual directory.
    try:
        handle = _winapi.CreateFile(str(path), 1, 3, 0, _winapi.OPEN_EXISTING, 0x02200000, 0)
    except PermissionError:
        # Some profile ancestors only permit traversal. Never relax this for
        # the installation, either library root or any directory inside them.
        if not ancestor:
            raise
        restricted[path] = before
    else:
        pins.callback(_winapi.CloseHandle, handle)
    after = path.lstat()
    _regular(after)
    _require(os.path.samestat(before, after))


def _hold(stack, path, *, delete=False):
    import _winapi
    _identity(path.lstat())
    # No write or delete sharing at either end. Open the source exclusively.
    access = _winapi.GENERIC_READ | (0x10000 if delete else 0)
    raw = _winapi.CreateFile(str(path), access, 0 if delete else 1, 0,
                             _winapi.OPEN_EXISTING, 0x00200000, 0)
    stack.callback(_winapi.CloseHandle, raw)
    handle = ctypes.c_void_p(raw)
    info = ctypes.create_string_buffer(1024)
    # FileStreamInfo. Fail closed on unsupported volumes or alternate data streams.
    _require(ctypes.windll.kernel32.GetFileInformationByHandleEx(handle, 7, info, len(info))
             and not any(info.raw[:4]))
    return handle


def _verify(handle, expected):
    import _winapi
    import msvcrt
    # Hold native handles throughout, but consume only one CRT descriptor even for
    # libraries with many thousands of subtitles, courses and downloaded videos.
    process = _winapi.GetCurrentProcess()
    copy = _winapi.DuplicateHandle(process, handle.value, process, 0, False, _winapi.DUPLICATE_SAME_ACCESS)
    try:
        fd = msvcrt.open_osfhandle(copy, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _winapi.CloseHandle(copy)
        raise
    with os.fdopen(fd, 'rb') as stream:
        _require(_read(stream, expected[:4]) == expected)


def _mark(handle, delete):
    flag = ctypes.c_ubyte(delete)
    if not ctypes.windll.kernel32.SetFileInformationByHandle(handle, 4, ctypes.byref(flag), 1):
        raise ctypes.WinError()


def _check_list(root, expected):
    from migrate_install import installed_files, releasable
    _, inventory, _ = installed_files(root, allow_empty=True, verify_archives=False)
    _require(expected == {p for p in inventory if releasable(p)})


def _release(program, source, target, files):
    _require(source != target and not source.is_relative_to(target) and not target.is_relative_to(source))
    _require(source == program or not source.is_relative_to(program) and not program.is_relative_to(source))
    roots = {program, source, target}
    directories = set()
    for root in roots:
        local_folder(root)
        _require(root.name)
        directories.update(p for p in root.parents if p.name)
        directories.add(root)
    _require(study_root(program) == target)
    old_paths = set()
    for path, (old, _) in files.items():
        _require(isinstance(path, Path) and path.parts and not path.anchor and '..' not in path.parts
                 and not os.path.isreserved(path))
        if old is None:
            _require(path.name == 'course35.json')  # Synthesized for a legacy recording.
        else:
            old_paths.add(path)
        for parent in path.parents:
            directories.update((source / parent, target / parent))

    with ExitStack() as pins, ExitStack() as originals:
        restricted = {}
        for folder in sorted(directories, key=lambda p: len(p.parts)):
            _directory(pins, folder, restricted, ancestor=not any(folder.is_relative_to(root) for root in roots))
        for marker in (program / CONFIG, program / EXTERNAL, target / OWNER):
            _hold(pins, marker)
        if source != program:
            _hold(pins, source / OWNER)
        _require(study_root(program) == target)
        _check_list(source, old_paths)
        _check_list(target, files.keys())
        handles = []
        for path, (old, new) in files.items():
            _verify(_hold(pins, target / path), new)
            if old is None:
                continue
            # Only the migration's validated path and checkpoint rewrites can differ.
            if path.name not in {'preferences353.json', 'course35.json', '收藏.sqlite3',
                                 'tasks465.json', 'ocr353.json'}:
                _require(old[4] == new[4])
            handle = _hold(originals, source / path, delete=True)
            _verify(handle, old)
            handles.append(handle)

        # Detect any unexpected additions, including journals, before marking.
        _check_list(source, old_paths)
        _check_list(target, files.keys())
        for root in roots:
            local_folder(root)
        for folder, before in restricted.items():
            _require(os.path.samestat(before, folder.lstat()))
        _require(study_root(program) == target)
        with ExitStack() as undo:
            for handle in handles:
                _mark(handle, True)
                undo.callback(_mark, handle, False)
            undo.pop_all()
        # Close the exact marked originals before releasing the target or ancestors.
        originals.close()
        removed = []
        for path in old_paths:
            try:
                (source / path).lstat()
            except FileNotFoundError:
                removed.append(files[path][0][2])
        return len(removed), sum(removed)


def release_files(program, source, target, files):
    """The caller has successfully reopened the new library. Never retry from disk."""
    if os.name != 'nt' or not files:
        return 0, 0
    try:
        with relocation_lock(program):
            return _release(program, source, target, dict(files))
    except (OSError, ValueError, TypeError, IndexError, KeyError, RuntimeError, OverflowError):
        return 0, 0
