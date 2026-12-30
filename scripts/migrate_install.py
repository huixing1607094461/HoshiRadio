"""Copy an offline study snapshot into an unused install. Never open the old library for writing."""
import argparse
from collections import Counter
from contextlib import closing, ExitStack, suppress
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import zipfile

if not getattr(sys, 'frozen', False):
    # The standalone migration command runs from scripts/ without the desktop's ._pth.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from storage_paths import (OWNER, check_relocation, local_folder, relocation_busy, relocation_lock,
                           retained_library, stage_owner, study_root, switch_study_root)


CARDS = '收藏.sqlite3'
DATABASES = {CARDS, 'today360.sqlite3', 'ai_usage362.sqlite3'}
FILES = DATABASES | {'自定义词库.tsv', 'preferences353.json', 'avatar365.png',
                     'appearance450.json', 'rolling460.json', 'tasks465.json'}
TREES = {'lessons', '下载视频', '学习备份', '中断任务备份'}
PROFILES = 'profiles365'
MIGRATING = '.hoshi-migrating'
LEARNING_NAMES = {name.casefold(): name for name in TREES | FILES | {PROFILES}}
EXCLUDE = {'account365.dpapi', 'login-method365.txt', 'account-service.json', 'teaching.dpapi',
           'Browser', 'Edge', 'BiliSession', 'HoshiRadio.exe', 'assets', 'gpu', 'model', 'notices'}
LESSON = re.compile(r'(?:audio\.wav|new\.wav|stream\.m4s|offset32\.txt|'
                    r'(?:course35|turbo10|timeline351|edits|notebook35|questions362|context35|'
                    r'asr353|ocr353|lines|ocr-(?:precise-)?[0-9.]+)\.json)')
MEDIA = {'.mp4', '.mkv', '.mov', '.webm', '.avi', '.mp3', '.wav', '.m4a', '.ogg', '.aac', '.flac'}
PARTS = {'video.m4s', 'audio.m4s', 'video.resume', 'audio.resume', 'ready.mp4', 'ready.resume'}


class Unsafe(ValueError):
    """Messages never contain a personal filename or database value."""


def check(ok, message):
    if not ok:
        raise Unsafe(message)


def ordinary(path):
    info = path.lstat()
    check(not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
          and (stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode) and info.st_nlink == 1),
          '发现链接或特殊文件')
    return stat.S_ISDIR(info.st_mode)


def backup_zip(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        check(len(names) == len(set(names)) and 'HoshiRadio.txt' in names
              and archive.getinfo('HoshiRadio.txt').file_size < 64
              and archive.read('HoshiRadio.txt') == b'HoshiRadio-learning-3.5', '无法识别学习备份')
        for name in names:
            if name in DATABASES | {'自定义词库.tsv', 'HoshiRadio.txt'}:
                continue
            match = re.fullmatch(r'lessons/[a-f0-9]{20}/([^/]+)', name)
            check(match and LESSON.fullmatch(match[1]), '学习备份包含范围外的资料')
        check(archive.testzip() is None, '学习备份校验失败')


def inventory(home, *, guest, installed=False, verify_archives=True):
    """Never recurse through an install, a browser profile or the login vault."""
    check(not os.path.lexists(home / '.recover461.json'), '学习库恢复未完成，请先用原版打开并核对后再迁移')
    dirs, files = set(), set()

    def visit(relative):
        for child in (home / relative).iterdir():
            name = child.name
            if not relative.parts:
                check(LEARNING_NAMES.get(name.casefold(), name) == name,
                      '学习文件或目录的大小写与旧版约定不符，请核对后重试')
            if not relative.parts and (name in EXCLUDE or name == PROFILES and guest):
                continue
            if installed and guest and not relative.parts and name not in FILES | TREES:
                # Only inspect learning data. Never follow unrelated program or browser directories.
                check(not name.lower().endswith(('.sqlite3', '-wal', '-shm', '-journal')),
                      '有未知或未正常关闭的学习数据库，请先核对旧版')
                if child.suffix.lower() != '.zip' or name == 'base_library.zip':
                    continue
            path = relative / name
            folder = ordinary(child)
            if not relative.parts:
                allowed = name in TREES if folder else name in FILES or child.suffix.lower() == '.zip'
            elif relative.parts[0] == 'lessons':
                allowed = (len(relative.parts) == 1 and re.fullmatch('[a-f0-9]{20}', name)
                           if folder else len(relative.parts) == 2 and LESSON.fullmatch(name))
            elif relative.parts[0] == '学习备份':
                allowed = not folder and child.suffix.lower() == '.zip'
            elif relative.parts[0] == '中断任务备份':
                allowed = not folder and re.fullmatch(r'(?:asr353|ocr353)-[a-f0-9]{64}\.json', name)
            elif re.fullmatch(r'\.hoshi-part-[a-f0-9]{24}', relative.name):
                allowed = not folder and name in PARTS
            else:
                allowed = (name not in EXCLUDE | {PROFILES} if folder else
                           child.suffix.lower() in MEDIA | {'.srt', '.ass', '.vtt'})
            check(allowed, '含未知学习文件、未关闭的数据库或非预期目录，请先核对备份范围')
            if folder:
                dirs.add(path)
                visit(path)
            else:
                if verify_archives and child.suffix.lower() == '.zip':
                    backup_zip(child)
                files.add(path)

    visit(Path())
    return dirs, files


def libraries(backup):
    yield Path()
    profiles = backup / PROFILES
    if not os.path.lexists(profiles):
        return
    check(ordinary(profiles), '账号目录异常')
    for item in profiles.iterdir():
        if item.name in {'account365.dpapi', 'login-method365.txt'}:
            continue
        check(re.fullmatch('[a-f0-9]{32}', item.name) and ordinary(item), '存在未知账号目录')
        yield item.relative_to(backup)


def database(path, *, write=False):
    uri = path.as_uri() + ('?mode=rw' if write else '?mode=ro&immutable=1')
    db = sqlite3.connect(uri, uri=True)
    db.execute('PRAGMA trusted_schema=OFF')
    return db


def schema(db):
    check(db.execute('PRAGMA integrity_check').fetchall() == [('ok',)], '数据库完整性检查失败')
    entries = db.execute('SELECT type,name,sql FROM sqlite_schema ORDER BY type,name').fetchall()
    check(all(kind in ('table', 'index') and not (sql or '').upper().startswith('CREATE VIRTUAL')
              for kind, _, sql in entries), '非预期数据库对象')
    return entries


def compare_rows(source, dest, entries, updates):
    check(schema(dest) == entries, '数据库结构不同')
    for kind, name, _ in entries:
        if kind != 'table':
            continue
        check(re.fullmatch('[a-zA-Z0-9_]+', name), '未知数据表名')
        query = f'SELECT rowid,* FROM "{name}" ORDER BY rowid'
        old = source.execute(query)
        new = dest.execute(query)
        column = [field[0] for field in old.description].index('source') if name == 'cards' else None
        for row in old:
            expected = list(row)
            if column is not None:
                expected[column] = updates.get(row[column], row[column])
            check(tuple(expected) == new.fetchone(), '学习记录比对失败')
        check(new.fetchone() is None, '学习记录数量不同')


def releasable(relative):
    """Filter validated inventory entries. Never retire any kind of backup."""
    if relative.parts[:1] == (PROFILES,):
        relative = Path(*relative.parts[2:])
    return ((len(relative.parts) == 1 and relative.name in FILES)
            or (len(relative.parts) > 1 and relative.parts[0] in ('lessons', '下载视频')))


def copy_checked(source, destination, *, sync=False):
    digest = hashlib.sha256()
    with source.open('rb') as src, destination.open('xb') as dst:
        while chunk := src.read(1024 * 1024):
            digest.update(chunk)
            dst.write(chunk)
        if sync:
            dst.flush()
            os.fsync(dst.fileno())
    with destination.open('rb') as dst:
        check(hashlib.file_digest(dst, 'sha256').digest() == digest.digest(), '文件副本校验失败')
    return digest.hexdigest()


def library(backup, original, target, stage, key, counts, *, installed=False, digests=None):
    home = backup / key
    dirs, files = inventory(home, guest=not key.parts, installed=installed)
    old, new = original / key, target / key
    output = stage / key if stage else None
    counts['libraries'] += 1
    counts['files'] += len(files)
    counts['bytes'] += sum((home / p).stat().st_size for p in files)

    def relocate(value, directory=False):
        if not value:
            return value
        check(isinstance(value, str) and not value.startswith(('\\', '//')), '拒绝网络媒体路径')
        path = Path(value)
        check(path.is_absolute() and '..' not in path.parts, '无效的媒体路径')
        if not path.is_relative_to(original):
            # tasks353 falls back to the default when a preferred external folder vanishes.
            check(directory or path.is_file(), '外部原片缺失')
            return value
        check(path.is_relative_to(old) and not path.is_relative_to(old / PROFILES), '媒体指向其他账号')
        relative = path.relative_to(old)
        if directory and relative not in dirs:
            return str(new / '下载视频')
        check(relative in (dirs if directory else files)
              and (directory or relative.suffix.lower() in MEDIA), '库内媒体或下载目录不在本库备份中')
        return str(new / relative)

    # courses.previous_sources historically derived a key from path, timestamp and size.
    legacy = {}
    for path in files:
        if path.parent == Path('下载视频') and path.suffix.lower() == '.mp4':
            info = (home / path).stat()
            prefix = f'{old / path}{info.st_mtime_ns}{info.st_size}0'
            for mode in ('v2', 'v3voc'):
                digest = hashlib.sha256((prefix + mode).encode()).hexdigest()[:20]
                legacy[digest] = (str(new / path), mode == 'v3voc')

    changed = {}
    original_json = {}

    def read_json(path):
        raw = (home / path).read_bytes()
        if digests is not None:
            original_json[path] = hashlib.sha256(raw).hexdigest()
        return json.loads(raw.decode('utf-8-sig'))

    for folder in dirs:
        if folder.parent != Path('lessons'):
            continue
        path = folder / 'course35.json'
        data = read_json(path) if path in files else {}
        check(isinstance(data, dict), '课程信息格式异常')
        current = data.get('source')
        if current:
            data['source'] = relocate(current)
        elif not data.get('audio') and folder.name in legacy and folder / 'turbo10.json' in files:
            data['source'], data['clean'] = legacy[folder.name]
        if data.get('source') != current:
            changed[path] = data
    prefs = Path('preferences353.json')
    if prefs in files:
        data = read_json(prefs)
        check(isinstance(data, dict) and data.keys() <= {'directory', 'quality'}, '下载设置格式异常')
        directory = relocate(data.get('directory'), True)
        if directory != data.get('directory'):
            changed[prefs] = dict(data, directory=directory)
    counts['relocated_json'] += len(changed)

    if output:
        output.mkdir(parents=True, exist_ok=True)
        for path in sorted(dirs):
            (output / path).mkdir()
        for path in files - changed.keys():
            if digests is not None and releasable(path):
                digest = copy_checked(home / path, output / path, sync=True)
                digests[key / path] = digest, digest
            else:
                copy_checked(home / path, output / path)
        for path, data in changed.items():
            with (output / path).open('x', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, allow_nan=False)
                if digests is not None:
                    f.flush()
                    os.fsync(f.fileno())
            raw = (output / path).read_bytes()
            check(json.loads(raw) == data, '迁移后路径核验失败')
            if digests is not None:
                # A missing legacy course record may have been synthesized at the destination.
                digests[key / path] = original_json.get(path), hashlib.sha256(raw).hexdigest()

    for path in files:
        if path.name not in DATABASES:
            continue
        with closing(database(home / path)) as source:
            entries = schema(source)
            updates = {}
            if path.name == CARDS:
                for value, in source.execute('SELECT DISTINCT source FROM cards'):
                    moved = relocate(value)
                    if moved != value:
                        updates[value] = moved
            if output:
                if updates:
                    with closing(database(output / path, write=True)) as db, db:
                        db.executemany('UPDATE cards SET source=? WHERE source=?',
                                       [(after, before) for before, after in updates.items()])
                    if digests is not None:
                        with (output / path).open('rb') as f:
                            digests[key / path] = digests[key / path][0], hashlib.file_digest(f, 'sha256').hexdigest()
                with closing(database(output / path)) as dest:
                    compare_rows(source, dest, entries, updates)
            counts['databases'] += 1
            counts['relocated_card_paths'] += len(updates)
    if output:
        for path in files:
            shutil.copystat(home / path, output / path)
        for path in sorted(dirs, reverse=True):
            shutil.copystat(home / path, output / path)


def no_library(program):
    for p in program.iterdir():
        check(p.name.casefold() not in LEARNING_NAMES
              and p.name.casefold() != '.recover461.json'
              and (p.suffix.lower() != '.zip' or p.name == 'base_library.zip')
              and not p.name.lower().endswith(('.sqlite3', '-wal', '-shm', '-journal')), '程序目录已有学习资料，拒绝覆盖')


def empty_target(target, destination, stage=None):
    check(not ordinary(target / 'HoshiRadio.exe'), '缺少新版程序')
    no_library(target)
    if destination != target:
        check(all(p.name in {OWNER, MIGRATING} or p == stage for p in destination.iterdir()),
              '目标已有学习资料，拒绝覆盖')


def study_roots(original, target):
    try:
        return study_root(original), study_root(target)
    except (OSError, ValueError, RuntimeError):
        raise Unsafe('无法核对学习资料位置，请检查磁盘、目录与位置设置') from None


def validate_roots(backup, original, target, *, creating=False):
    roots = []

    def validate(root):
        check(all(not root.is_relative_to(other) and not other.is_relative_to(root)
                  for other in roots), '目录重叠')
        check(root.is_absolute() and not str(root).startswith(('\\', '//')) and '..' not in root.parts
              and root.parent != root and all(':' not in p and not p.endswith((' ', '.')) for p in root.parts[1:]),
              '请选择独立的本机绝对路径')
        if os.name == 'nt':
            import ctypes
            check(ctypes.windll.kernel32.GetDriveTypeW(root.anchor) in (2, 3), '请使用本机磁盘')
        folder = root.parent if creating and root == backup else root
        for parent in [*reversed(folder.parents), folder]:
            check(ordinary(parent), '目录异常')
        check(folder.resolve(strict=True) == folder, '目录别名无效')
        roots.append(root)

    for root in (backup, original, target):
        validate(root)
    source, destination = study_roots(original, target)
    if source != original:
        validate(source)
        if not retained_library(original):
            no_library(original)
    if destination != target:
        validate(destination)
    if creating:
        check(not os.path.lexists(backup), '备份目录已存在，拒绝覆盖')
    check(not any(os.path.lexists(p / MIGRATING) or relocation_busy(p) for p in roots[1:]),
          '正在迁移，请稍后重试')
    empty_target(target, destination)
    return source, destination


def check_processes():
    check(os.name == 'nt', '创建安装备份需要 Windows 进程检查')
    command = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
    try:
        output = subprocess.check_output([str(command), '/FO', 'CSV', '/NH'], timeout=15,
                                         stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        raise Unsafe('无法确认旧版已经退出') from None
    check_listing(output)


def check_listing(output):
    # Only the image name and PID matter. The rest of tasklist is localized.
    rows = output.splitlines()
    check(rows, '无法确认旧版已经退出')
    for row in rows:
        match = re.match(rb'^"([^"]+)","([0-9]+)",', row)
        check(match, '无法确认旧版已经退出')
        check(match[1].lower() != b'hoshiradio.exe' or int(match[2]) == os.getpid(),
              '请先退出其他 HoshiRadio 程序')


def installed_files(original, *, allow_empty=False, verify_archives=True):
    dirs, files = set(), {}
    count = 0
    # Check the guest root, including the spelling of profiles365, before opening any profile.
    for key in libraries(original):
        count += 1
        if key.parts:
            dirs.update((key.parent, key))
        folders, items = inventory(original / key, guest=not key.parts, installed=True,
                                   verify_archives=verify_archives)
        dirs.update(key / p for p in folders)
        for item in items:
            path = key / item
            info = (original / path).lstat()
            files[path] = (info.st_size, info.st_mtime_ns, info.st_ino)
    check(files or allow_empty, '旧版目录没有可迁移的学习资料')
    return dirs, files, count


def _copy_state(root):
    """Only roll a published directory back into scratch space if still ours."""
    state = {}

    def visit(folder):
        for child in folder.iterdir():
            directory = ordinary(child)
            info = child.lstat()
            state[child.relative_to(root)] = ((info.st_dev, info.st_ino) if directory else
                                              (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns))
            if directory:
                visit(child)

    visit(root)
    return state


def relocate_study(program, source, target, progress=None, *, receipt=None):
    """Optionally publish an in-memory receipt, only after the location switch succeeds."""
    program, source, target = map(Path, (program, source, target))
    check(receipt is None or (type(receipt) is dict and not receipt), '需要本次迁移的空白清单。')
    digests = {} if receipt is not None else None
    report = progress or (lambda message: None)
    counts = Counter()
    with relocation_lock(program):
        report('正在检查学习资料、原片和目标磁盘…')
        check_relocation(program, source, target)
        check(not any(os.path.lexists(p / MIGRATING) for p in {program, source}), '正在迁移，请稍后重试')
        if source != program and not retained_library(program):
            no_library(program)
        # library() verifies the contents of every archive while copying.
        before = installed_files(source, allow_empty=True, verify_archives=False)
        dirs, files, count = before
        size = sum(info[0] for info in files.values())
        journal = max((info[0] for p, info in files.items() if p.name == CARDS), default=0)
        needed = size + journal + 4096 * (len(dirs) + len(files) + 4)
        check(shutil.disk_usage(target.parent).free >= needed, '学习资料目标磁盘空间不足，请另选位置。')
        keys = list(libraries(source))
        with tempfile.TemporaryDirectory(dir=target.parent, prefix='.study-', suffix='.tmp',
                                         ignore_cleanup_errors=True) as scratch:
            stage = Path(scratch) / 'library'
            stage.mkdir()
            for index, key in enumerate(keys, 1):
                report(f'正在复制和核对学习库 {index} / {count}，共 {len(files)} 个文件…')
                library(source, source, target, stage, key, counts, installed=True, digests=digests)
            report('正在核对原库、下载视频和收藏引用…')
            check_relocation(program, source, target)
            owner = stage_owner(stage)
            identity = stage.lstat()
            copied = _copy_state(stage)
            stage.rename(target)
            try:
                local_folder(target)
                check(os.path.samestat(identity, target.lstat()), '目标目录发生变化，请重新选择。')
                rewrites = {}
                for key in keys:
                    if key / 'tasks465.json' in files:
                        # GUI-only dependencies stay out of standalone upgrade checks.
                        from relocate_tasks import adapt_tasks
                        adapt_tasks(source / key, target / key, rewrites=rewrites)
                for path, digest in rewrites.items():
                    relative = path.relative_to(target)
                    check(relative in files and not ordinary(path), '中断任务文件已变化。')
                    if digests is not None:
                        with path.open('r+b') as f:
                            os.fsync(f.fileno())
                            check(hashlib.file_digest(f, 'sha256').hexdigest() == digest, '中断任务文件校验失败。')
                        digests[relative] = digests[relative][0], digest
                # Only the recovery manifest and OCR identity may have been rebound.
                adapted = _copy_state(target)
                check(adapted.keys() == copied.keys() and all(
                    adapted[p] == copied[p] or target / p in rewrites for p in copied),
                    '核对期间目标资料发生变化，请重新选择。')
                copied = adapted
                report('正在确认新的学习资料位置…')
                check(installed_files(source, allow_empty=True, verify_archives=False) == before,
                      '复制期间学习资料有变化，请重试。')
                check(os.path.samestat(identity, target.lstat()) and _copy_state(target) == copied,
                      '目标目录发生变化，请重新选择。')
                if receipt is not None:
                    # Bind original identities to the bytes that were actually copied or converted.
                    # Keep large media hashes from copy_checked, never trust a later rescan alone.
                    device = source.lstat().st_dev
                    verified = {}
                    for path, (before_hash, after_hash) in digests.items():
                        old = None
                        if before_hash is not None:
                            size, mtime, ino = files[path]
                            old = device, ino, size, mtime, before_hash
                        verified[path] = old, (*copied[path], after_hash)
                    check({p for p, (old, _) in verified.items() if old} ==
                          {p for p in files if releasable(p)}, '旧库清单核验失败。')
                switch_study_root(program, source, target, owner)
            except BaseException:
                with suppress(OSError, ValueError):
                    if (study_root(program) == source and os.path.samestat(identity, target.lstat())
                            and _copy_state(target) == copied):
                        target.rename(stage)
                raise
    if receipt is not None:
        receipt.update(verified)
    return dict(counts)


def create_backup(original, backup, target):
    """Write a new, unmodified study tree. Leave the target and original untouched."""
    source, destination = validate_roots(backup, original, target, creating=True)
    program = original / 'HoshiRadio.exe'
    check(os.path.lexists(program) and not ordinary(program), '请选择包含 HoshiRadio.exe 的旧版目录')
    check_processes()
    with ExitStack() as stack:
        if os.name == 'nt':
            import _winapi
            try:
                handle = _winapi.CreateFile(str(program), _winapi.GENERIC_READ, 0, 0,
                                            _winapi.OPEN_EXISTING, 0x00200000, 0)
            except OSError:
                raise Unsafe('请确认旧版已退出且程序文件可读') from None
            stack.callback(_winapi.CloseHandle, handle)
        dirs, files, count = installed_files(source)
        total = sum(info[0] for info in files.values())
        # Reserve space for both copies, directory entries and a SQLite rollback journal.
        needed = total + 4096 * (len(dirs) + len(files) + 1)
        journal = max((info[0] for p, info in files.items() if p.name == CARDS), default=0)
        shared = backup.parent.stat().st_dev == destination.stat().st_dev
        check(shutil.disk_usage(backup.parent).free >= needed, '备份磁盘空间不足')
        check(shutil.disk_usage(destination).free >= needed * (2 if shared else 1) + journal,
              '独立备份和新版学习库所需空间不足')
        stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=backup.parent))) / 'study'
        stage.mkdir()
        for folder in sorted(dirs):
            (stage / folder).mkdir()
        for path in files:
            src, dest = source / path, stage / path
            check(not ordinary(src), '旧库文件发生变化')
            copy_checked(src, dest)
            if path.name in DATABASES:
                with closing(database(dest)) as db:
                    schema(db)
            shutil.copystat(src, dest)
        for folder in sorted(dirs, reverse=True):
            shutil.copystat(source / folder, stage / folder)
        check(installed_files(source) == (dirs, files, count), '备份期间旧库发生变化，请退出旧版后重试')
        check_processes()
        check(validate_roots(backup, original, target, creating=True) == (source, destination),
              '备份期间学习资料位置发生变化，请重新选择')
        stage.rename(backup)
    return dict(libraries=count, files=len(files), bytes=total)


def hold_target(stack, target):
    marker = target / MIGRATING
    # A crash during publication must not make a partially installed library look complete.
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY
    try:
        fd = os.open(marker, flags, 0o600)
    except OSError:
        raise Unsafe('目标正在迁移或无法创建迁移标记') from None
    def release(identity):
        if os.path.samestat(identity, marker.lstat()):
            marker.unlink()
    stack.callback(release, os.fstat(fd))
    stack.callback(os.close, fd)


def migrate(backup, original, target, *, apply=False):
    source, destination = validate_roots(backup, original, target)
    counts = Counter()
    with ExitStack() as stack:
        stage = None
        if apply:
            if os.name == 'nt':
                check_processes()
            hold_target(stack, target)
            if destination != target:
                hold_target(stack, destination)
            stage = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=destination)))
        for key in libraries(backup):
            library(backup, source, destination, stage, key, counts)
        if stage:
            if os.name == 'nt':
                check_processes()
            check(study_roots(original, target) == (source, destination),
                  '迁移期间学习资料位置发生变化，请重新选择')
            empty_target(target, destination, stage)
            with ExitStack() as undo:
                for item in list(stage.iterdir()):
                    dest = destination / item.name
                    check(not dest.exists() and not dest.is_symlink(), '目标文件已存在')
                    item.rename(dest)
                    undo.callback(dest.rename, item)
                undo.pop_all()
    return dict(counts)


def main(argv=None):
    parser = argparse.ArgumentParser(description='从已确认的离线学习副本迁移到新安装，默认仅预检。', allow_abbrev=False)
    parser.add_argument('--backup', type=Path, required=True, help='独立备份中的学习树根目录')
    parser.add_argument('--original', type=Path, required=True, help='原程序根目录，用于解释旧绝对路径')
    parser.add_argument('--target', type=Path, required=True, help='尚未创建学习库的新程序根目录')
    parser.add_argument('--apply', action='store_true', help='确认已退出程序并核对备份后写入新副本')
    parser.add_argument('--create-backup', action='store_true', help='先从已退出的旧版创建独立备份，须同时指定 --apply')
    args = parser.parse_args(argv)
    if args.create_backup and not args.apply:
        parser.error('--create-backup 需要 --apply')
    try:
        if args.create_backup:
            print('独立备份已完成', create_backup(args.original, args.backup, args.target))
        print('迁移完成' if args.apply else '仅预检', migrate(args.backup, args.original, args.target, apply=args.apply))
    except Unsafe as exc:
        print('已停止。', exc)
        return 2
    except (OSError, ValueError, sqlite3.Error, zipfile.BadZipFile, RuntimeError):
        print('已停止，请核对文件、数据库、备份与空闲空间。未切换入口。')
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
