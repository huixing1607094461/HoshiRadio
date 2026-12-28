"""Build a Windows portable ZIP from committed sources. No existing dist input."""
import argparse
import ast
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path, PureWindowsPath
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from prune_resources import VERSION, check_exe, ordinary, require

CHECKS = runpy.run_path(str(ROOT / 'scripts/check-release.py'))
OCR = {f'assets/ch_PP-OCRv4_{kind}_infer.onnx' for kind in ('det', 'rec')}
PUBLIC = {
    'LICENSE', 'notices/HoshiRadio.txt', 'src/RoseSI-LICENSE.txt',
    'scripts/models.json', 'scripts/gpu.json', 'assets/terms.json', 'assets/ja-zh.sqlite3',
    'assets/HoshiRadio.ico', 'assets/rainbow-feather.png', 'assets/LICENSE-DATA', 'assets/日中词典.txt',
}
GENERATED = {'HoshiRadio.exe', 'base_library.zip'}
BUILD_INPUTS = ('HoshiRadio.spec', 'scripts/windows-version.txt', 'scripts/migrate_install.py')
VAD = 'faster_whisper/assets/silero_vad_v6.onnx'
NODE = 'playwright/driver/node.exe'
REQUIRED = GENERATED | {VAD, NODE, 'ctranslate2/ctranslate2.dll', 'PySide6/Qt6Core.dll',
                        'PySide6/plugins/platforms/qwindows.dll'}
# PyInstaller collects this additional DLL from the CTranslate2 wheel even without gpu/.
OMIT = {'ctranslate2/cudnn64_9.dll'}


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def safe_name(name):
    path = PureWindowsPath(name)
    require(path.parts and not path.anchor and ':' not in name and '..' not in path.parts
            and path.as_posix() == name.replace('\\', '/')
            and all(part == part.rstrip(' .') for part in path.parts), '文件路径异常')
    name = path.as_posix()
    if name not in GENERATED | {NODE, 'assets/ja-zh.sqlite3'}:
        require(not CHECKS['PRIVATE'].search(name), '检测到非公开文件')
    return name


def snapshot(root, work):
    """Read an immutable Git tree, including neither the index nor untracked data."""
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0')
    git = ['git', '-C', str(root), '-c', 'core.autocrlf=false']
    revision = subprocess.check_output(git + ['rev-parse', '--verify', 'HEAD'], env=env).decode().strip()
    archive = work / 'source.zip'
    subprocess.run(git + ['archive', '--format=zip', '-0', f'--output={archive}', revision,
                          *BUILD_INPUTS, 'LICENSE', 'src', 'assets', 'notices',
                          'scripts/models.json', 'scripts/gpu.json'],
                   env=env, check=True)
    source = work / 'source'
    public = {}
    with zipfile.ZipFile(archive) as files:
        for item in files.infolist():
            if item.is_dir():
                continue
            name = safe_name(item.filename)
            require(not stat.S_ISLNK(item.external_attr >> 16), '快照中含链接')
            if name in PUBLIC or re.fullmatch(r'notices/[^/]+', name):
                public[name] = None
            elif name not in BUILD_INPUTS and not re.fullmatch(r'src/\w+\.py', name):
                continue
            path = source / name
            path.parent.mkdir(exist_ok=True, parents=True)
            with files.open(item) as src, path.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            if name in public:
                public[name] = digest(path)
            if path.suffix not in ('.sqlite3', '.ico', '.png'):
                require(not CHECKS['SENSITIVE'].search(path.read_bytes()), '快照含敏感模式，需先复核')
    require(PUBLIC <= public.keys(), '快照缺少公开资源或声明')
    text = (source / 'src/Hasu.py').read_text('utf-8')
    version, = re.findall(r'''^APP_VERSION\s*=\s*['"]([\d.]+)['"]''', text, re.M)
    require(VERSION.fullmatch(version), '版本号无效')
    models = json.loads((source / 'scripts/models.json').read_text('utf-8'))
    ordinary(root / 'assets', True)
    for name in sorted(OCR):
        ordinary(root / name)
        require(digest(root / name) == models[name], '本机 OCR 文件与提交清单不符')
        shutil.copyfile(root / name, source / name)
        require(digest(source / name) == models[name], 'OCR 副本校验失败')
        public[name] = models[name]
    return revision, version, public


def compile_app(work):
    # Avoid unrelated codecs and runtime DLLs from other applications on PATH.
    base = Path(sys.base_prefix)
    windows = Path(os.environ['SystemRoot'])
    search = (Path(sys.executable).parent, base, base / 'DLLs', windows / 'System32', windows)
    env = dict(os.environ, PATH=os.pathsep.join(map(str, search)),
               PYINSTALLER_CONFIG_DIR=str(work / 'config'), PYINSTALLER_STRICT_COLLECT_MODE='1')
    subprocess.run([sys.executable, '-I', '-B', '-m', 'PyInstaller', '--clean',
                    '--distpath', str(work / 'dist'), '--workpath', str(work / 'obj'),
                    'HoshiRadio.spec'], cwd=work / 'source', env=env, check=True)


def wheel_hashes(site):
    """Only allow package files covered by the installed distributions' RECORDs."""
    result = {}
    for package in importlib.metadata.distributions(path=[str(site)]):
        for file in package.files or ():
            if file.hash and file.hash.mode == 'sha256':
                result[str(file).casefold()] = base64.urlsafe_b64decode(file.hash.value + '=').hex()
            elif re.fullmatch(r'[^/]+\.dist-info/RECORD', str(file)):
                result[str(file).casefold()] = digest(site / file)
    return result


def verify(work, public, version):
    """Check PyInstaller 6.22.3's COLLECT list, provenance and exact flat onedir tree."""
    build = work / 'obj/HoshiRadio'
    app = work / 'dist/HoshiRadio'
    site = Path(sys.prefix) / 'Lib/site-packages'
    base = Path(sys.base_prefix)
    trusted = {base, base / 'DLLs', Path(os.environ['SystemRoot']) / 'System32'}
    wheels = wheel_hashes(site)
    entries, = ast.literal_eval((build / 'COLLECT-00.toc').read_text('utf-8'))
    expected = {}
    for destination, origin, kind in entries:
        name = safe_name(destination)
        path = Path(origin)
        require(name not in expected and kind in {'DATA', 'BINARY', 'EXTENSION', 'EXECUTABLE'},
                '打包清单含重复项或未知类型')
        if name in public:
            require(path == work / 'source' / name, '项目资源来源不符')
            expected[name] = public[name]
        elif name in GENERATED:
            require(path == build / name, '程序来源不符')
            expected[name] = digest(path)
        elif path == site / name and name.casefold() in wheels:
            expected[name] = wheels[name.casefold()]
        else:
            require(path.parent in trusted and path.name == name and path.suffix.lower() in ('.dll', '.pyd'),
                    '依赖不在受信任的运行库或 wheel 清单中')
            expected[name] = digest(path)
        if name not in OCR | OMIT | {VAD}:
            require(not re.search(r'(?i)(^|/)(model|gpu|nvidia)/|(^|/)(cu(?:blas|dnn|da)|nvrtc)[^/]*\.dll$'
                                  r'|\.(onnx|bin|safetensors|pt|pth)$', name), '含额外模型或 GPU 文件')
    require(REQUIRED | public.keys() <= expected.keys(), '打包清单缺项')
    require(len({n.casefold() for n in expected}) == len(expected), '文件名大小写冲突')
    directories = {p for name in expected for p in Path(name).parents}

    def inspect(folder):
        ordinary(folder, True)
        require(folder.relative_to(app) in directories, '输出含额外目录')
        for child in folder.iterdir():
            if child.is_dir():
                yield from inspect(child)
            else:
                ordinary(child)
                name = child.relative_to(app).as_posix()
                require(name in expected and digest(child) == expected[name], '输出文件与来源不符')
                yield name

    require(set(inspect(app)) == expected.keys(), '便携包未完整生成')
    check_exe(app / 'HoshiRadio.exe', version)
    return {name: value for name, value in expected.items() if name not in OMIT}


def portable(root, out):
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='hoshi-', dir=out) as tmp:
        work = Path(tmp)
        revision, version, public = snapshot(root, work)
        target = out / f'HoshiRadio-{version}-portable.zip'
        checksum = target.with_suffix('.zip.sha256')
        if os.path.lexists(target) or os.path.lexists(checksum):
            raise FileExistsError('请使用新的输出目录')
        compile_app(work)
        payload = verify(work, public, version)
        archive = work / target.name
        with zipfile.ZipFile(archive, 'x', zipfile.ZIP_DEFLATED, compresslevel=5) as files:
            for name in sorted(payload):
                files.write(work / 'dist/HoshiRadio' / name, 'HoshiRadio/' + name)
        with zipfile.ZipFile(archive) as files:
            for name, value in payload.items():
                with files.open('HoshiRadio/' + name) as f:
                    require(hashlib.file_digest(f, 'sha256').hexdigest() == value, '压缩包校验失败')
        sha = digest(archive)
        sidecar = work / checksum.name
        sidecar.write_text(f'{sha}  {target.name}\n', encoding='ascii', newline='\n')
        # Publish only complete files. Neither operation may replace an existing name.
        publish = os.rename if os.name == 'nt' else os.link
        publish(archive, target)
        try:
            publish(sidecar, checksum)
        except OSError:
            target.unlink()
            raise
        return revision, target.name, sha, len(payload)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', type=Path, default=ROOT / 'dist')
    args = parser.parse_args()
    try:
        require(os.name == 'nt' and Path(sys.prefix).resolve() == (ROOT / '.venv').resolve(),
                '请使用本仓库的 Windows 虚拟环境')
        revision, name, sha, count = portable(ROOT, args.out)
    except (ValueError, OSError, KeyError, SyntaxError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        raise SystemExit(f'构建停止，请核对提交、运行库与输出目录。{reason}') from None
    print(f'{name} · {revision} · {count} files · SHA-256 {sha}')
