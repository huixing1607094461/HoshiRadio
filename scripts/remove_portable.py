"""按原包预览或移走程序。需使用构建该包的 Windows 源码仓库和 .venv。"""
import argparse
from contextlib import ExitStack
import ctypes
import hashlib
import os
from pathlib import Path, PureWindowsPath
import re
import stat
import subprocess
import sys
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
from portable import GENERATED, OCR, OMIT, PUBLIC, REQUIRED, ROOT, VAD, safe_name, wheel_hashes
from prune_resources import VERSION, check_exe, directory, local_disk, opened, ordinary, require, stopped


EXE = 'HoshiRadio.exe'
RUNTIME = re.compile(
    r'(?:api-ms-win-(?:core|crt)-[a-z0-9-]+|python3\d*|libcrypto-3|libffi-8|libssl-3|sqlite3|'
    r'ucrtbase|(?:msvcp|vcruntime)140(?:_1)?)\.dll|(?:_(?:asyncio|bz2|ctypes|decimal|hashlib|lzma|'
    r'multiprocessing|overlapped|queue|socket|sqlite3|ssl|uuid|wmi|zstd)|pyexpat|select|unicodedata|winsound)\.pyd',
    re.I | re.ASCII)


def check_parts(parts):
    for part in parts:
        reserved = os.path.isreserved(part) if hasattr(os.path, 'isreserved') else PureWindowsPath(part).is_reserved()
        require(not reserved and not re.search(r'[<>:"|?*~\\\x00-\x1f]|[ .]$', part), '不安全的路径名')


def manifest(stream, sha256):
    require(re.fullmatch('[0-9a-fA-F]{64}', sha256)
            and hashlib.file_digest(stream, 'sha256').hexdigest() == sha256.lower(), '原包 SHA-256 不符')
    stream.seek(0)
    require(Path(sys.prefix).resolve() == (ROOT / '.venv').resolve(), '请使用构建该包的仓库虚拟环境')
    wheels = wheel_hashes(Path(sys.prefix) / 'Lib/site-packages')
    result, seen = {}, set()
    with zipfile.ZipFile(stream) as archive:
        entries = archive.infolist()
        require(len(entries) <= 4096 and sum(i.file_size for i in entries) <= 4 << 30, '原包规模异常')
        for item in entries:
            name = safe_name(item.filename.removeprefix('HoshiRadio/'))
            check_parts(name.split('/'))
            key = name.casefold()
            require(item.orig_filename == 'HoshiRadio/' + name and key not in seen
                    and not item.flag_bits & 1 and not item.external_attr & 0x410
                    and stat.S_IFMT(item.external_attr >> 16) in (0, stat.S_IFREG), '原包路径、类型或重复项异常')
            seen.add(key)
            if name not in OCR | {VAD}:
                require(name not in OMIT and not re.search(
                    r'(?i)(^|/)(model|gpu|nvidia)/|(^|/)(cu(?:blas|dnn|da)|nvrtc)[^/]*\.dll$'
                    r'|\.(onnx|bin|safetensors|pt|pth)$', name), '原包含独立资源')
            with archive.open(item) as member:
                value = hashlib.file_digest(member, 'sha256').hexdigest()
            if re.fullmatch('notices/[^/]+', name):
                ordinary(ROOT / name)
                # The build uses git archive with autocrlf=false. A Windows checkout may use CRLF.
                notice = (ROOT / name).read_bytes()
                require(any(hashlib.sha256(text).hexdigest() == value for text in
                            (notice, notice.replace(b'\r\n', b'\n'))), '声明文件与构建仓库不符')
            elif name not in PUBLIC | GENERATED | OCR and not RUNTIME.fullmatch(name):
                require(wheels.get(key) == value, '依赖文件与构建环境不符')
            result[name] = value
    require(REQUIRED | PUBLIC | OCR <= result.keys(), '原包缺少必要程序文件')
    return result


class RenameInfo(ctypes.Structure):
    _fields_ = [('replace', ctypes.c_ubyte), ('root', ctypes.c_void_p),
                ('size', ctypes.c_uint32), ('name', ctypes.c_wchar * 1)]


def move(stream, destination):
    # FileRenameInfo uses the verified handle. The zeroed ReplaceIfExists also
    # protects files created at either destination during a move or rollback.
    import msvcrt
    name = str(destination).encode('utf-16-le')
    data = ctypes.create_string_buffer(ctypes.sizeof(RenameInfo) + len(name))
    RenameInfo.from_buffer(data).size = len(name)
    ctypes.memmove(ctypes.addressof(data) + RenameInfo.name.offset, name, len(name))
    handle = ctypes.c_void_p(msvcrt.get_osfhandle(stream.fileno()))
    if not ctypes.windll.kernel32.SetFileInformationByHandle(handle, 3, data, len(data)):
        raise ctypes.WinError()


def remove(install, archive, sha256, recovery, *, apply=False):
    for path in (install, archive, recovery):
        require(path.is_absolute() and path != path.parent, '请使用非盘符根目录的绝对路径')
        local_disk(path)
        check_parts(path.parts[1:])
    require(install.drive.lower() == recovery.drive.lower(), '恢复目录必须与安装目录同盘')
    version = archive.name.removeprefix('HoshiRadio-').removesuffix('-portable.zip')
    require(VERSION.fullmatch(version) and archive.name == f'HoshiRadio-{version}-portable.zip', '原包文件名不符')
    stopped()
    with ExitStack() as keep:
        # Pin every ancestor before inspecting a child, including nested runtime directories.
        locked = set()

        def pin(folder, create=False):
            if folder in locked:
                return
            if folder.parent != folder:
                pin(folder.parent, create)
            if create:
                folder.mkdir()
            directory(keep, folder, apply)
            locked.add(folder)

        pin(install)
        pin(archive.parent)
        pin(recovery.parent)
        require(not os.path.lexists(recovery), '恢复目录必须尚未创建')
        ordinary(archive)
        paths = [p.resolve() for p in (install, archive, recovery)]
        require(all(not a.is_relative_to(b) for i, a in enumerate(paths)
                    for j, b in enumerate(paths) if i != j), '目录和原包必须相互独立')
        files = manifest(opened(keep, archive, apply), sha256)
        ordinary(install / EXE)
        check_exe(install / EXE, version)
        ready, changed, missing = {}, [], []
        for name, expected in files.items():
            path = install / name
            try:
                pin(path.parent)
                stream = opened(keep, path, apply, delete=True)
            except FileNotFoundError:
                missing.append(name)
                continue
            if hashlib.file_digest(stream, 'sha256').hexdigest() == expected:
                ready[name] = stream
            else:
                changed.append(name)
        require(EXE in ready, '主程序与原包不符')
        if apply:
            stopped()
            for name in ready:
                pin((recovery / name).parent, create=True)
            with ExitStack() as rollback:
                for name, stream in ready.items():
                    move(stream, recovery / name)
                    rollback.callback(move, stream, install / name)
                rollback.pop_all()
        return list(ready), changed, missing


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--install', type=Path, required=True, help='便携程序所在绝对目录')
    parser.add_argument('--zip', type=Path, required=True, help='原始便携 ZIP 绝对路径')
    parser.add_argument('--sha256', required=True, help='从可信发布记录取得的原包 SHA-256')
    parser.add_argument('--recovery', type=Path, required=True, help='同盘独立、尚未创建的恢复目录绝对路径')
    parser.add_argument('--apply', action='store_true', help='按原相对路径移入恢复目录')
    args = parser.parse_args(argv)
    try:
        ready, changed, missing = remove(args.install, args.zip, args.sha256, args.recovery, apply=args.apply)
    except (OSError, ValueError, KeyError, RuntimeError, zipfile.BadZipFile, zlib.error, subprocess.SubprocessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        print(f'处理停止，请核对原包、程序状态和恢复目录。{reason}')
        return 2
    print('已移动' if args.apply else '预览，拟移动', len(ready), '项，保留已修改', len(changed), '项，缺失', len(missing), '项')
    if not args.apply:
        print(*ready, sep='\n')
    else:
        print('恢复时请正常退出程序，按原相对路径放回缺失的文件，遇到冲突请先核对。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
