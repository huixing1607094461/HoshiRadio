"""Inspect a trusted Windows release candidate without starting its programs."""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portable
import remove_portable
from prune_resources import require


def reference(work):
    # Capture Git's native diagnostics too. They can include private absolute paths.
    code = (
        "import json, sys; from pathlib import Path; sys.path.insert(0, 'scripts'); "
        "import portable; print(json.dumps(portable.snapshot(portable.ROOT, Path(sys.argv[1]))))"
    )
    result = subprocess.run([sys.executable, '-I', '-B', '-c', code, str(work)],
                            cwd=portable.ROOT, capture_output=True, check=True)
    return json.loads(result.stdout)


def checked_name(name):
    require(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.+-]*', name) and '..' not in name
            and not portable.CHECKS['SENSITIVE'].search(name.encode('ascii')), '非预期名称')
    return name


def modules(binary):
    from PyInstaller.archive import readers

    outer = readers.CArchiveReader(str(binary))
    names = set()
    inner = set()
    for name, entry in outer.toc.items():
        kind = entry[-1]
        if kind in (readers.PKG_ITEM_PYMODULE, readers.PKG_ITEM_PYPACKAGE, readers.PKG_ITEM_PYSOURCE):
            names.add(checked_name(name))
        elif kind == readers.PKG_ITEM_PYZ:
            # Read the index only. Never extract, import or evaluate the frozen modules.
            inner.update(checked_name(n) for n in outer.open_embedded_archive(name).toc)
    require('Hasu' in names and inner, '缺少程序入口或模块索引')
    return sorted(names | inner)


def check_version(image, version):
    parts = tuple(map(int, version.split('.')))
    expected = parts + (0,) * (4 - len(parts))
    fixed, = image.VS_FIXEDFILEINFO
    for ms, ls in ((fixed.ProductVersionMS, fixed.ProductVersionLS),
                   (fixed.FileVersionMS, fixed.FileVersionLS)):
        require((ms >> 16, ms & 0xffff, ls >> 16, ls & 0xffff) == expected, '程序版本不符')
    entries = [table.entries for group in image.FileInfo for item in group
               for table in getattr(item, 'StringTable', ())]
    require(entries and all(row[b'OriginalFilename'] == remove_portable.EXE.encode('ascii')
                            and row[b'ProductVersion'] == row[b'FileVersion'] == version.encode('ascii')
                            for row in entries), '程序标识不符')


def dependencies(binary, version=None):
    import pefile

    imports = ('IMPORT', 'DELAY_IMPORT')
    dirs = [pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_' + key] for key in imports]
    if version:
        dirs.append(pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE'])
    with pefile.PE(str(binary), fast_load=True) as image:
        image.parse_data_directories(directories=dirs, import_dllnames_only=True)
        if version:
            check_version(image, version)
        machine = pefile.MACHINE_TYPE[image.FILE_HEADER.Machine].removeprefix('IMAGE_FILE_MACHINE_')
        result = {'architecture': machine}
        for key in imports:
            entries = getattr(image, 'DIRECTORY_ENTRY_' + key, ())
            result[key.lower() + 's'] = sorted({checked_name(row.dll.decode('ascii')) for row in entries})
        return result


def audit(path, sha256):
    with path.open('rb') as stream, tempfile.TemporaryDirectory() as tmp:
        files = remove_portable.manifest(stream, sha256)
        work = Path(tmp)
        revision, version, public = reference(work)
        require(re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', revision)
                and portable.VERSION.fullmatch(version), '提交或版本号异常')
        project = {n: value for n, value in files.items()
                   if n == 'LICENSE' or n.startswith(('notices/', 'assets/', 'scripts/', 'src/'))}
        require(project == public, '公开文件与当前提交不符')
        # A single fixed scratch name keeps all package paths out of filesystem operations.
        binary = work / 'image.bin'
        pe = {}
        with zipfile.ZipFile(stream) as package:
            for name in sorted(files):
                if not name.lower().endswith(('.dll', '.pyd', '.exe')):
                    continue
                with package.open('HoshiRadio/' + name) as member, binary.open('wb') as output:
                    shutil.copyfileobj(member, output)
                require(portable.digest(binary) == files[name], '映像校验失败')
                main = name == remove_portable.EXE
                pe[name] = dependencies(binary, version if main else None)
                if main:
                    frozen = modules(binary)
        # The commit identifies the public reference snapshot, not the binary's build origin.
        return {'snapshot_commit': revision, 'version': version, 'zip_sha256': sha256.lower(),
                'files': files, 'pe': pe, 'modules': frozen}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '参数无效，请提供 --zip 和 --sha256。\n')


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--zip', required=True, type=Path)
    parser.add_argument('--sha256', required=True, help='从可信记录取得的 ZIP SHA-256')
    args = parser.parse_args(argv)
    try:
        with open(os.devnull, 'w') as quiet, redirect_stdout(quiet), redirect_stderr(quiet):
            report = audit(args.zip, args.sha256)
            text = json.dumps(report, sort_keys=True, indent=2)
    except Exception:
        print('审计失败，请核对原包摘要、当前提交、OCR 文件、程序版本和依赖环境。', file=sys.stderr)
        return 2
    print(text)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
