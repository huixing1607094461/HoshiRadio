"""Preview redundant local resources. Only maintain Windows installs after a verified handoff."""
import argparse
from contextlib import ExitStack
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess


PREFIX = 'HoshiRadio-'
VERSION = re.compile(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2,3}')
MODEL = {'config.json', 'model.bin', 'preprocessor_config.json', 'tokenizer.json', 'vocabulary.json'}
GPU = {'cublas64_12.dll', 'cublasLt64_12.dll'} | {
    f'cudnn{part}64_9.dll' for part in (
        '', '_adv', '_cnn', '_engines_precompiled', '_engines_runtime_compiled',
        '_engines_tensor_ir', '_ext', '_graph', '_heuristic', '_ops')
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def manifests():
    result = {}
    for group, allow, name in [('model', MODEL, 'models.json'), ('gpu', GPU, 'gpu.json')]:
        data = json.loads(Path(__file__).with_name(name).read_text('utf-8'))
        keys = {f'{group}/{file}' for file in allow}
        require({k for k in data if k.startswith(group + '/')} == keys, '资源清单与白名单不一致')
        require(all(re.fullmatch('[0-9a-f]{64}', str(data[k])) for k in keys), '资源摘要无效')
        result[group] = {file: data[f'{group}/{file}'] for file in sorted(allow)}
    return result


def versions(root, current, previous):
    found = {}
    for path in root.iterdir():
        version = path.name.removeprefix(PREFIX)
        if not path.name.startswith(PREFIX) or not VERSION.fullmatch(version):
            continue
        numbers = tuple(map(int, version.split('.')))
        key = numbers + (0,) * (4 - len(numbers))
        require(key not in found, '存在等价版本目录，需人工核对')
        found[key] = version
    ordered = [found[key] for key in sorted(found, reverse=True)]
    require(ordered[:2] == [current, previous], '请明确指定已验证的最新两版，当前版在前')
    return ordered


def local_disk(root):
    require(os.name == 'nt' and re.fullmatch('[A-Za-z]:', root.drive)
            and ctypes.windll.kernel32.GetDriveTypeW(root.anchor) == 3, '仅支持本机 Windows 固定磁盘')


def stopped():
    # Require a successful process listing even when the filtered result would be empty.
    command = Path(os.environ['SystemRoot']) / 'System32/tasklist.exe'
    data = subprocess.check_output([str(command), '/FO', 'CSV', '/NH'], timeout=15,
                                   stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
    require(data.lstrip().startswith(b'"') and b'"hoshiradio.exe",' not in data.lower(),
            '请先退出所有 HoshiRadio 程序，并确认可以检查进程')


def check_exe(path, version):
    api = ctypes.windll.version
    size = api.GetFileVersionInfoSizeW(str(path), None)
    require(0 < size < 1024 * 1024, '缺少程序版本信息')
    info = ctypes.create_string_buffer(size)
    require(api.GetFileVersionInfoW(str(path), 0, size, info), '程序版本信息读取失败')
    for field, expected in [('OriginalFilename', 'HoshiRadio.exe'), ('ProductVersion', version)]:
        value, length = ctypes.c_wchar_p(), ctypes.c_uint()
        key = '\\StringFileInfo\\080404B0\\' + field
        require(api.VerQueryValueW(info, key, ctypes.byref(value), ctypes.byref(length))
                and value.value == expected, '程序身份或版本与目录不符')


def ordinary(path, directory=False):
    info = path.lstat()
    valid = stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    require(valid and not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
            '不是独立普通文件或目录')
    return info


def directory(stack, path, apply):
    before = ordinary(path, True)
    if apply:
        import _winapi
        # Open the directory itself without FILE_SHARE_DELETE. Keep ancestors in place.
        handle = _winapi.CreateFile(str(path), 0, 3, 0, _winapi.OPEN_EXISTING, 0x02200000, 0)
        stack.callback(_winapi.CloseHandle, handle)
        require(os.path.samestat(before, ordinary(path, True)), '目录已更换')


def opened(stack, path, apply, *, delete=False, program=False):
    before = ordinary(path)
    if not apply:
        return stack.enter_context(path.open('rb'))
    import _winapi
    import msvcrt
    # Never share write/delete access. Exclusively open the EXE and each candidate.
    access = _winapi.GENERIC_READ | (0x10000 if delete else 0)  # DELETE
    handle = _winapi.CreateFile(str(path), access, 0 if delete or program else 1,
                                0, _winapi.OPEN_EXISTING, 0x00200000, 0)  # OPEN_REPARSE_POINT
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY)
    except BaseException:
        _winapi.CloseHandle(handle)
        raise
    stream = stack.enter_context(os.fdopen(fd, 'rb'))
    actual = os.fstat(fd)
    require(os.path.samestat(before, actual) and actual.st_nlink == 1, '文件已换或存在硬链接')
    if delete:
        # FileStreamInfo. Extra NTFS streams could contain unrelated data.
        info = ctypes.create_string_buffer(1024)
        require(ctypes.windll.kernel32.GetFileInformationByHandleEx(
            ctypes.c_void_p(handle), 7, info, len(info)) and not any(info.raw[:4]), '无法排除附加数据流')
    return stream


def installation(stack, root, version, apply):
    folder = root / (PREFIX + version)
    directory(stack, folder, apply)
    exe = folder / 'HoshiRadio.exe'
    ordinary(exe)
    check_exe(exe, version)
    opened(stack, exe, apply, program=True)
    return folder


def verify(stack, folder, group, expected, apply, *, old=False):
    path = folder / group
    try:
        directory(stack, path, apply)
    except FileNotFoundError:
        if old:
            return []
        raise
    entries = {entry.name for entry in path.iterdir()}
    if old and not entries:
        return []
    require(entries == expected.keys(), '资源缺失或存在额外项目')
    files = []
    for name, digest in expected.items():
        stream = opened(stack, path / name, apply, delete=old)
        require(hashlib.file_digest(stream, 'sha256').hexdigest() == digest, '内容与清单不同')
        files.append(stream)
    return files


def mark(stream, delete):
    import msvcrt
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    flag = ctypes.c_ubyte(delete)
    if not ctypes.windll.kernel32.SetFileInformationByHandle(handle, 4, ctypes.byref(flag), 1):
        raise ctypes.WinError()


def remove_verified(files):
    # Mark the exact verified handles, never unlink by pathname. Cancel pending
    # deletions on a partial failure while every handle in this group is still open.
    with ExitStack() as rollback:
        for stream in files:
            mark(stream, True)
            rollback.callback(mark, stream, False)
        rollback.pop_all()


def maintain(root, current, previous, apply=False):
    require(root.is_absolute() and root.parent != root and '..' not in root.parts, '需指定非盘符根目录的绝对路径')
    local_disk(root)
    if apply:
        stopped()
    groups = manifests()
    skipped = False
    with ExitStack() as keep:
        for parent in reversed(root.parents):
            ordinary(parent, True)
        directory(keep, root, apply)
        ordered = versions(root, current, previous)
        for version in ordered[:2]:
            folder = installation(keep, root, version, apply)
            for group, expected in groups.items():
                verify(keep, folder, group, expected, apply)
            print(version, '两组校验通过，保留')
        if apply:
            stopped()
        for version in ordered[2:]:
            with ExitStack() as install:
                try:
                    folder = installation(install, root, version, apply)
                except (OSError, ValueError):
                    print(version, '跳过，程序缺失、占用、身份或路径异常')
                    skipped = True
                    continue
                for group, expected in groups.items():
                    with ExitStack() as handles:
                        try:
                            files = verify(handles, folder, group, expected, apply, old=True)
                        except (OSError, ValueError):
                            print(version, group, '跳过，资源不完整、不一致或无法安全读取')
                            skipped = True
                            continue
                        if not files:
                            print(version, group, '无资源，无需处理')
                            continue
                        size = sum(os.fstat(f.fileno()).st_size for f in files)
                        if apply:
                            remove_verified(files)
                    print(version, group, '已清理' if apply else '可清理', len(files), '个文件', size, '字节')
    return int(skipped)


def main(argv=None):
    parser = argparse.ArgumentParser(description='预览旧版重复资源。只在升级与回退均已验证后执行。', allow_abbrev=False)
    parser.add_argument('--root', type=Path, required=True, help='各版安装目录的共同父目录，使用绝对路径')
    parser.add_argument('--current', required=True, help='当前已验收的版号，如 3.6.5.2')
    parser.add_argument('--previous', required=True, help='保留的上一版号，如 3.6.5.1')
    parser.add_argument('--apply', action='store_true', help='实际移除已校验的旧版重复文件')
    parser.add_argument('--confirm-handoff', action='store_true', help='确认备份、升级、重启续学和上一版回退均已验证')
    args = parser.parse_args(argv)
    if args.apply != args.confirm_handoff:
        parser.error('执行需同时指定 --apply 和 --confirm-handoff')
    try:
        return maintain(args.root, args.current, args.previous, args.apply)
    except (OSError, subprocess.SubprocessError, KeyError, ValueError):
        print('检查或处理失败，已停止。请核对版本、目录、资源清单和使用状态。')
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
