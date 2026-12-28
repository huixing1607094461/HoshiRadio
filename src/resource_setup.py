"""Offline checks and explicit installation of known HoshiRadio resources."""
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, build_opener


_HOME = Path(sys.executable).parent if getattr(sys, 'frozen', False) else Path(__file__).resolve().parents[1]
_MANIFESTS = _HOME / 'scripts'
_BASE = ('https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo/'
         'resolve/0a363e9161cbc7ed1431c9597a8ceaf0c4f78fcf/')
# The installer, never the selected source directory, defines paths and sizes.
_SIZES = {
    'model/config.json': 2263,
    'model/model.bin': 1617884929,
    'model/preprocessor_config.json': 340,
    'model/tokenizer.json': 2710337,
    'model/vocabulary.json': 1068114,
    'assets/ch_PP-OCRv4_det_infer.onnx': 4745517,
    'assets/ch_PP-OCRv4_rec_infer.onnx': 10857958,
    'assets/Kim_Vocal_2.onnx': 66759214,
    'gpu/cublas64_12.dll': 102518272,
    'gpu/cublasLt64_12.dll': 668673536,
    'gpu/cudnn64_9.dll': 275056,
    'gpu/cudnn_adv64_9.dll': 229649008,
    'gpu/cudnn_cnn64_9.dll': 2873456,
    'gpu/cudnn_engines_precompiled64_9.dll': 524801136,
    'gpu/cudnn_engines_runtime_compiled64_9.dll': 41131632,
    'gpu/cudnn_engines_tensor_ir64_9.dll': 156784,
    'gpu/cudnn_ext64_9.dll': 130672,
    'gpu/cudnn_graph64_9.dll': 100056688,
    'gpu/cudnn_heuristic64_9.dll': 97306224,
    'gpu/cudnn_ops64_9.dll': 89940080,
}
_GROUPS = {
    'asr': tuple(k for k in _SIZES if k.startswith('model/')),
    'ocr': tuple(k for k in _SIZES if k.startswith('assets/ch_')),
    'vocal': ('assets/Kim_Vocal_2.onnx',),
    'gpu': tuple(k for k in _SIZES if k.startswith('gpu/')),
}
ASR_BYTES = sum(_SIZES[k] for k in _GROUPS['asr'])
GPU_BYTES = sum(_SIZES[k] for k in _GROUPS['gpu'])
# Keep at most one successful identity per ASR file, only for this process.
_verified = {}


class ResourceError(Exception):
    """Safe to show without exposing signed download URLs or private paths."""


@dataclass(frozen=True)
class Report:
    missing: tuple[str, ...]
    invalid: tuple[str, ...]
    free_bytes: int
    warnings: tuple[str, ...] = ()

    def issues(self, group):
        return tuple(k for k in _GROUPS[group] if k in self.missing or k in self.invalid)

    @property
    def asr_issues(self):
        return self.issues('asr')

    @property
    def asr_ready(self):
        return not self.asr_issues

    @property
    def ocr_ready(self):
        return not self.issues('ocr')

    @property
    def vocal_ready(self):
        return not self.issues('vocal')

    @property
    def gpu_ready(self):
        return not self.issues('gpu')

    @property
    def download_bytes(self):
        return sum(_SIZES[k] for k in self.asr_issues)

    @property
    def required_bytes(self):
        # Keep the existing file until its replacement has been verified.
        return self.download_bytes


def _manifest(name, keys):
    try:
        data = json.loads((_MANIFESTS / name).read_bytes())
        if (isinstance(data, dict) and data.keys() == set(keys)
                and all(isinstance(v, str) and re.fullmatch('[0-9a-f]{64}', v) for v in data.values())):
            return data
    except (OSError, ValueError):
        pass
    raise ResourceError(f'资源清单 {name} 缺失或内容不符，请从完整程序包恢复。')


def _safe(path):
    # The three allowlisted directories must not redirect to e.g. a user library.
    return not any(p.is_symlink() or p.is_junction() for p in (path.parent, path))


def _sized(path, key):
    return _safe(path) and path.is_file() and path.stat().st_size == _SIZES[key]


def present(root, group='asr'):
    """Fast presence check for the UI. Use check() to verify actual bytes."""
    try:
        return all(_sized(Path(root) / key, key) for key in _GROUPS[group])
    except OSError:
        return False


def _free(root):
    try:
        while not root.exists() and root != root.parent:
            root = root.parent
        return shutil.disk_usage(root).free
    except OSError:
        raise ResourceError('无法检查可用空间，请确认程序目录可访问。') from None


def _cancel(stop):
    if stop is not None and stop.is_set():
        raise InterruptedError('已停止准备。已校验的资源会在下次复用。')


def _stream(reader, key, phase, progress, stop, output=None):
    size = _SIZES[key]
    digest = hashlib.sha256()
    done = 0
    last = 0
    while True:
        if progress and (not done or done == size or time.monotonic() - last >= .1):
            progress(phase, key, done, size)
            last = time.monotonic()
        _cancel(stop)
        block = reader.read(min(1024 * 1024, size - done + 1))
        if not block:
            return digest.hexdigest() if done == size else None
        done += len(block)
        if done > size:
            return None
        if output is not None:
            output.write(block)
        digest.update(block)


def _identity(path, digest):
    info = path.stat()
    return (path.absolute(), digest, info.st_dev, info.st_ino, info.st_size,
            info.st_mtime_ns, info.st_ctime_ns)


def _matches(path, key, digest, progress, stop, *, reuse=False):
    if not _sized(path, key):
        _verified.pop(key, None)
        return False
    identity = _identity(path, digest)
    if reuse and _verified.get(key) == identity:
        return True
    _verified.pop(key, None)
    with path.open('rb') as f:
        actual = _stream(f, key, '校验', progress, stop)
    _cancel(stop)
    if actual != digest or identity != _identity(path, digest):
        return False
    if key in _GROUPS['asr']:
        _verified[key] = identity
    return True


def _model_hashes():
    return _manifest('models.json', _GROUPS['asr'] + _GROUPS['ocr'] + _GROUPS['vocal'])


def verify_asr(root, *, stop=None):
    """Guard both full and single-line transcription against implicit downloads."""
    _cancel(stop)
    hashes = _model_hashes()
    for key in _GROUPS['asr']:
        _cancel(stop)
        path = Path(root) / key
        try:
            if _matches(path, key, hashes[key], None, stop, reuse=True):
                continue
            problem = '校验未通过' if path.exists() else '缺失'
        except InterruptedError:
            raise
        except OSError:
            problem = '无法读取'
        raise ResourceError(f'{key} {problem}，请前往「设置 → 识别资源」重新准备。')
    _cancel(stop)


def _inspect(root, progress, stop):
    _cancel(stop)
    hashes = _model_hashes()
    warnings = []
    try:
        hashes.update(_manifest('gpu.json', _GROUPS['gpu']))
    except ResourceError as exc:
        warnings.append(str(exc))
    missing, invalid = [], []
    for key in _SIZES:
        _cancel(stop)
        path = root / key
        try:
            if _safe(path) and not path.exists():
                missing.append(key)
                continue
            if key in hashes and _matches(path, key, hashes[key], progress, stop):
                continue
        except InterruptedError:
            raise
        except OSError:
            pass
        invalid.append(key)
    return hashes, Report(tuple(missing), tuple(invalid), _free(root), tuple(warnings))


def check(root, *, progress=None, stop=None):
    """Read only. progress(phase, relative_path, bytes_done, file_size)."""
    return _inspect(Path(root), progress, stop)[1]


class _HubRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        host = target.hostname or ''
        if (target.scheme != 'https' or target.username is not None or target.port not in (None, 443)
                or not (host == 'huggingface.co' or host.endswith(('.huggingface.co', '.hf.co')))):
            raise ResourceError('模型下载地址异常，请检查网络后重试。')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(key):
    return build_opener(_HubRedirect()).open(_BASE + Path(key).name, timeout=20)


def _install(root, key, digest, source, progress, stop):
    dest = root / key
    phase = '导入' if source is not None else '下载'
    try:
        if not _safe(dest) or (dest.exists() and not dest.is_file()):
            raise ResourceError(f'{key} 的目标路径异常，请检查程序目录。')
        dest.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=dest.parent, prefix='.hoshi-part-') as tmp:
            staged = Path(tmp) / dest.name
            _cancel(stop)
            with staged.open('xb') as output:
                with (source.open('rb') if source is not None else _download(key)) as reader:
                    actual = _stream(reader, key, phase, progress, stop, output)
            _cancel(stop)
            if actual != digest:
                raise ResourceError(f'{key} 大小或校验值不符，原文件已保留。请检查来源后重试。')
            staged.replace(dest)
    except InterruptedError:
        raise
    except (OSError, ValueError, HTTPException):
        hint = '网络与程序目录写入权限' if source is None else '来源目录与程序目录写入权限'
        raise ResourceError(f'{phase} {key} 失败，请检查{hint}后重试。') from None


def prepare(root, *, source=None, gpu=False, progress=None, stop=None):
    """Download only missing/invalid ASR files, or import locally with no network.

    A local directory can be incomplete. Return the remaining issues so the user
    can choose another directory or explicitly request an ASR download.
    """
    root = Path(root)
    if source is None and gpu:
        raise ResourceError('GPU 组件仅支持从旧版程序目录导入。')
    if source is not None:
        source = Path(source)
        if not source.is_dir():
            raise ResourceError('请选择包含 model、assets 或 gpu 的旧版程序目录。')
    hashes, report = _inspect(root, progress, stop)
    installed = set()
    warnings = list(report.warnings)
    groups = ['asr']
    if source is not None:
        groups.extend(('ocr', 'vocal'))
        if gpu:
            groups.append('gpu')
    for group in groups:
        pending = []
        for key in report.issues(group):
            _cancel(stop)
            if key not in hashes:
                continue
            if source is not None:
                src = source / key
                try:
                    if not src.exists():
                        continue
                    if not _sized(src, key):
                        warnings.append(f'{key} 来源文件大小或路径不符，已跳过。')
                        continue
                except OSError:
                    warnings.append(f'无法读取 {key}，已跳过。')
                    continue
            pending.append(key)
        if not pending:
            continue
        if sum(_SIZES[k] for k in pending) > _free(root):
            message = f'可用空间不足，无法准备 {pending[0]} 等资源。'
            if group == 'asr':
                raise ResourceError(message)
            warnings.append(message)
            continue
        for key in pending:
            try:
                _install(root, key, hashes[key], source / key if source is not None else None,
                         progress, stop)
                installed.add(key)
            except ResourceError as exc:
                if source is None:
                    raise
                warnings.append(str(exc))
    return Report(tuple(k for k in report.missing if k not in installed),
                  tuple(k for k in report.invalid if k not in installed),
                  _free(root), tuple(warnings))
