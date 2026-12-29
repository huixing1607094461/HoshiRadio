"""Read public HoshiRadio releases and stage a Windows launcher. Never run it."""
from dataclasses import dataclass
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


_REPO = 'huixing1607094461/HoshiRadio'
_API = f'https://api.github.com/repos/{_REPO}/releases?per_page=30'
_RELEASES = f'https://github.com/{_REPO}/releases'
_MAX_JSON = 2 * 1024 * 1024
_MAX_EXE = 256 * 1024 * 1024
_BLOCK = 256 * 1024
_VERSION = re.compile(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2,3}')
_BAD_ASSET = '新版缺少可核验的 Windows x64 安装包，请稍后重试。'


class UpdateError(Exception):
    """A message suitable for display, without local paths or signed URLs."""


def version_key(text):
    """Numeric Windows version tuple, or None for noncanonical input."""
    if isinstance(text, str) and _VERSION.fullmatch(text):
        parts = tuple(map(int, text.split('.')))
        if max(parts) <= 65535:
            return parts + (0,) * (4 - len(parts))
    return None


def _filename(version):
    return f'HoshiRadio-{version}-Windows-x64.exe'


@dataclass(frozen=True)
class Release:
    version: str
    size: int
    sha256: str
    notes: str = ''  # Untrusted release text. Display as plain text only.
    prerelease: bool = False

    @property
    def filename(self):
        return _filename(self.version)

    @property
    def url(self):
        return f'{_RELEASES}/download/v{self.version}/{self.filename}'

    @property
    def page(self):
        return f'{_RELEASES}/tag/v{self.version}'

    def valid(self):
        return (version_key(self.version) is not None
                and type(self.size) is int and 0 < self.size <= _MAX_EXE
                and isinstance(self.sha256, str)
                and re.fullmatch('[0-9a-f]{64}', self.sha256) is not None)


def _select(rows, current, include_prereleases):
    base = version_key(current)
    if base is None:
        raise UpdateError('无法识别当前版本，请核对程序版本。')
    if not isinstance(rows, list):
        raise UpdateError('未能读取版本列表，请稍后重试。')
    latest = None
    for row in rows:
        if not isinstance(row, dict) or row.get('draft') is not False:
            continue
        pre = row.get('prerelease')
        tag = row.get('tag_name')
        if type(pre) is not bool or (pre and not include_prereleases):
            continue
        if not isinstance(tag, str) or not tag.startswith('v'):
            continue
        version = version_key(tag[1:])
        if version is not None and version > base:
            latest, base = row, version
    if latest is None:
        return None

    # Do not offer an older build if the newest applicable release is incomplete.
    version = latest['tag_name'][1:]
    name = _filename(version)
    assets = latest.get('assets')
    if not isinstance(assets, list):
        raise UpdateError(_BAD_ASSET)
    matches = [a for a in assets if isinstance(a, dict) and a.get('name') == name]
    if len(matches) != 1 or matches[0].get('state') != 'uploaded':
        raise UpdateError(_BAD_ASSET)
    asset = matches[0]
    digest = asset.get('digest')
    if not isinstance(digest, str) or not digest.startswith('sha256:'):
        raise UpdateError(_BAD_ASSET)
    notes = latest.get('body')
    release = Release(version, asset.get('size'), digest[7:],
                      notes[:5000] if isinstance(notes, str) else '', latest['prerelease'])
    if not release.valid() or asset.get('browser_download_url') != release.url:
        raise UpdateError(_BAD_ASSET)
    return release


def _cdn(url):
    parsed = urlsplit(url)
    return (parsed.scheme == 'https' and not parsed.fragment
            and parsed.netloc in ('release-assets.githubusercontent.com', 'objects.githubusercontent.com'))


class _Redirect(HTTPRedirectHandler):
    max_redirections = 3
    max_repeats = 1

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.full_url == _API or not _cdn(newurl):
            if fp is not None:
                fp.close()
            raise UpdateError('更新地址异常，已停止连接。')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open(url):
    headers = {'User-Agent': 'HoshiRadio-Updater',
               'Accept': 'application/vnd.github+json' if url == _API else 'application/octet-stream'}
    return build_opener(_Redirect()).open(Request(url, headers=headers), timeout=15)


def _cancel(stop):
    if stop is not None and stop.is_set():
        raise InterruptedError('已取消更新。')


def check(current, *, include_prereleases=True, stop=None):
    """Check metadata only. Numeric test releases follow the same vX.Y.Z[.N] convention."""
    _cancel(stop)
    try:
        with _open(_API) as response:
            if response.status != 200 or response.geturl() != _API:
                raise UpdateError('版本列表来源异常，请稍后重试。')
            data = response.read(_MAX_JSON + 1)
        _cancel(stop)
        if len(data) > _MAX_JSON:
            raise UpdateError('版本列表过大，请稍后重试。')
        return _select(json.loads(data.decode('utf-8')), current, include_prereleases)
    except InterruptedError:
        raise
    except (OSError, HTTPException, ValueError, RecursionError) as error:
        if isinstance(error, HTTPError):
            error.close()
        _cancel(stop)
        if isinstance(error, HTTPError) and error.code in (403, 429):
            raise UpdateError('GitHub 暂时限制了请求，请稍后再检查。') from None
        raise UpdateError('检查更新失败，请确认能访问 GitHub 后重试。') from None


def safe_path(path):
    """Allow missing cache nodes, but never follow a link or reparse point."""
    path = Path(path).absolute()
    # Never follow a junction out of the update cache, or reuse a linked executable.
    for item in (path, *path.parents):
        try:
            info = item.lstat()
        except FileNotFoundError:
            continue
        except OSError:
            return False
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            return False
    return True


def _stream(source, release, stop, progress=None, output=None):
    digest = hashlib.sha256()
    done = 0
    while True:
        _cancel(stop)
        block = source.read(min(_BLOCK, release.size - done + 1))
        if not block:
            _cancel(stop)
            return done == release.size and digest.hexdigest() == release.sha256
        done += len(block)
        if done > release.size:
            return False
        if output is not None:
            output.write(block)
        digest.update(block)
        if progress:
            progress(done, release.size)


def verify(release, path, *, stop=None):
    """Rehash the actual executable immediately before handoff, even after a cache hit."""
    _cancel(stop)
    path = Path(path).absolute()
    try:
        if not release.valid() or path.name != release.filename or not safe_path(path):
            return False
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size != release.size:
            return False
        with path.open('rb') as source:
            if not os.path.samestat(info, os.fstat(source.fileno())) or not _stream(source, release, stop):
                return False
        after = path.lstat()
        return (os.path.samestat(info, after) and info.st_mtime_ns == after.st_mtime_ns
                and after.st_size == release.size and safe_path(path))
    except InterruptedError:
        raise
    except OSError:
        return False


def download(release, directory, *, progress=None, stop=None):
    """Stage only a complete, verified asset. Progress receives byte counts."""
    _cancel(stop)
    if not release.valid():
        raise UpdateError(_BAD_ASSET)
    target = Path(directory).absolute() / release.filename
    try:
        if not safe_path(target):
            raise UpdateError('更新目录包含链接，请检查后重试。')
        if verify(release, target, stop=stop):
            if progress:
                progress(release.size, release.size)
            _cancel(stop)
            return target
        target.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=target.parent, prefix='.hoshi-part-') as temp:
            part = Path(temp) / release.filename
            if progress:
                progress(0, release.size)
            _cancel(stop)
            with _open(release.url) as response, part.open('xb') as out:
                final = response.geturl()
                if response.status != 200 or (final != release.url and not _cdn(final)):
                    raise UpdateError('更新地址异常，已停止下载。')
                length = response.headers.get('Content-Length')
                if ((length is not None and length != str(release.size))
                        or not _stream(response, release, stop, progress, out)):
                    raise UpdateError('更新包大小或 SHA-256 校验不符，已停止安装。')
            _cancel(stop)
            if not safe_path(target) or not verify(release, part, stop=stop):
                raise UpdateError('更新包校验失败，请重新下载。')
            _cancel(stop)
            part.replace(target)
        return target
    except InterruptedError:
        raise
    except (OSError, HTTPException, ValueError) as error:
        if isinstance(error, HTTPError):
            error.close()
        _cancel(stop)
        raise UpdateError('下载更新失败，请检查 GitHub 连接、磁盘空间和写入权限。') from None
