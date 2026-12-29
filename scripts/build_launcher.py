"""Build a Windows x64 launcher from a committed tree and two pinned OCR models."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from portable import CHECKS, OCR, PUBLIC, VERSION, digest, ordinary, require, safe_name

LAUNCHER = 'scripts/Launcher.cs'
RUNTIME = 'scripts/runtime.tsv'
REQUIRED = PUBLIC | {LAUNCHER, RUNTIME, 'scripts/install_runtime.py', 'scripts/start_desktop.py',
                     'scripts/migrate_install.py', 'src/Hasu.py'}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(root, ocr):
    """Read raw blobs at one revision, bypassing the working tree and checkout filters."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0')

    def git(*args, data=None):
        return subprocess.check_output(['git', '-C', str(root), *args], input=data, env=env)

    revision = git('rev-parse', '--verify', 'HEAD').strip().decode('ascii')
    objects = {}
    for entry in git('ls-tree', '-rz', '--full-tree', revision).split(b'\0'):
        if not entry:
            continue
        metadata, raw = entry.split(b'\t', 1)
        name = raw.decode('utf-8')
        if name not in REQUIRED and not re.fullmatch(r'src/\w+\.py|notices/[\w.-]+', name):
            continue
        mode, kind, oid = metadata.split()
        require(mode in (b'100644', b'100755') and kind == b'blob', '快照中含链接或特殊文件')
        objects[safe_name(name)] = oid
    require(REQUIRED <= objects.keys(), '提交缺少启动器、程序或公开资源')
    require(len(set(map(str.casefold, objects))) == len(objects), '快照文件名在 Windows 下重复')
    batch = io.BytesIO(git('cat-file', '--batch', data=b''.join(oid + b'\n' for oid in objects.values())))
    files = {}
    for name, oid in objects.items():
        actual, kind, size = batch.readline().split()
        require(actual == oid and kind == b'blob', '提交对象读取失败')
        data = batch.read(int(size))
        require(len(data) == int(size) and batch.read(1) == b'\n', '提交对象不完整')
        if not name.endswith(('.png', '.ico', '.sqlite3')):
            require(not CHECKS['SENSITIVE'].search(data), '快照含敏感模式，请先复核')
        files[name] = data
    version, = re.findall(r"""^APP_VERSION\s*=\s*['"]([\d.]+)['"]""", files['src/Hasu.py'].decode(), re.M)
    require(VERSION.fullmatch(version), '应用版本无效')
    models = json.loads(files['scripts/models.json'])
    ordinary(ocr, True)
    for name in sorted(OCR):
        path = ocr / Path(name).name
        ordinary(path)
        data = path.read_bytes()
        require(sha(data) == models[name], 'OCR 文件与提交清单不符')
        files[name] = data
    return revision, version, files


def compile_launcher(work, files):
    payload = work / 'payload.zip'
    with zipfile.ZipFile(payload, 'x') as archive:
        for name in sorted(files.keys() - {LAUNCHER}):
            # Fixed metadata, no local filenames or timestamps in the embedded ZIP.
            archive.writestr(zipfile.ZipInfo(name), files[name], compress_type=zipfile.ZIP_DEFLATED)
    for name in (LAUNCHER, RUNTIME, 'assets/HoshiRadio.ico'):
        (work / Path(name).name).write_bytes(files[name])
    framework = Path(os.environ['SystemRoot']) / 'Microsoft.NET/Framework64/v4.0.30319'
    csc = framework / 'csc.exe'
    refs = ('System', 'System.Core', 'System.IO.Compression', 'System.IO.Compression.FileSystem',
            'System.Net.Http', 'System.Windows.Forms', 'System.Drawing')
    subprocess.run([csc, '/noconfig', '/nologo', '/target:winexe', '/platform:x64', '/codepage:65001',
                    '/optimize+', '/debug-', '/out:HoshiRadio.exe', '/win32icon:HoshiRadio.ico',
                    '/resource:payload.zip,payload.zip', '/resource:runtime.tsv,runtime.tsv',
                    *(f'/reference:{framework / name}.dll' for name in refs), 'Launcher.cs'],
                   cwd=work, check=True)
    return work / 'HoshiRadio.exe', digest(payload), digest(csc)


def build(root, ocr, output, manifest=None):
    require(os.name == 'nt' and output.suffix.lower() == '.exe', '请指定 Windows EXE 输出文件')
    require(not manifest or output.absolute() != manifest.absolute(), '清单与程序请使用不同路径')
    for path in (output, manifest):
        if path:
            require(not os.path.lexists(path), '输出文件已存在，请另选路径')
            path.parent.mkdir(parents=True, exist_ok=True)
    revision, version, files = snapshot(root, ocr)
    with tempfile.TemporaryDirectory(prefix='hoshi-launcher-', dir=output.parent) as tmp:
        exe, payload_sha, compiler_sha = compile_launcher(Path(tmp), files)
        result = dict(revision=revision, version=version, sha256=digest(exe), bytes=exe.stat().st_size,
                      payload_sha256=payload_sha, compiler_sha256=compiler_sha,
                      inputs={name: sha(data) for name, data in sorted(files.items())})
        # Windows rename publishes complete files and never replaces an existing path.
        if manifest:
            with tempfile.TemporaryDirectory(prefix='hoshi-manifest-', dir=manifest.parent) as aux:
                sidecar = Path(aux) / 'inputs.json'
                sidecar.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n',
                                   encoding='utf-8', newline='\n')
                sidecar.rename(manifest)
        exe.rename(output)
        return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--ocr', required=True, type=Path, help='含两份 OCR 模型的 assets 目录')
    parser.add_argument('--manifest', type=Path)
    args = parser.parse_args()
    try:
        result = build(ROOT, args.ocr, args.output, args.manifest)
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise SystemExit(f'构建停止，请核对提交、OCR 和输出路径。{reason}') from None
    print(f"{result['version']} · {result['revision']} · {result['bytes']} bytes · SHA-256 {result['sha256']}")
