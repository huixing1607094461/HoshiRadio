"""Install the pinned Windows wheels in a fresh, private CPython staging tree."""
import hashlib
import ntpath
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from urllib.parse import urlsplit
import zipfile


def long_path(path):
    """Allow long paths inside wheels, including the Qt headers and QML tree."""
    if os.name == 'nt' and not str(path).startswith('\\\\'):
        return Path('\\\\?\\' + str(path))
    return path


def wheels(manifest):
    lines = manifest.read_text(encoding='utf-8-sig').splitlines()
    if len(lines) < 2:
        raise ValueError('missing wheel list')
    # The launcher has already verified and extracted the first (CPython) row.
    for line in lines[1:]:
        digest, size, url = line.split('\t')
        parsed = urlsplit(url)
        name = parsed.path.rsplit('/', 1)[-1]
        if not (re.fullmatch('[0-9a-fA-F]{64}', digest) and size.isdecimal() and int(size) > 0
                and parsed.scheme == 'https' and parsed.netloc == 'files.pythonhosted.org'
                and not parsed.query and not parsed.fragment
                and re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.+-]*\.whl', name)
                and not ntpath.isreserved(name)):
            raise ValueError('invalid wheel entry')
        yield name, int(size), digest.lower()


def destination(entry):
    name = entry.orig_filename.removesuffix('/')
    parts = name.split('/')
    mode = stat.S_IFMT(entry.external_attr >> 16)
    if ('\\' in name or ':' in name
            or any(part in ('', '.', '..') or ntpath.isreserved(part) for part in parts)
            or mode not in (0, stat.S_IFREG, stat.S_IFDIR)
            or entry.external_attr & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError('unsafe wheel member')
    if entry.is_dir():
        return None
    # Wheels can move files outside the root package via their .data scheme.
    # We need the libraries and data, but no generated console entry points.
    base = Path('Lib/site-packages')
    if parts[0].endswith('.data'):
        folder, scheme, *parts = parts
        package = folder.removesuffix('.data').split('-')[0]
        roots = {'purelib': base, 'platlib': base, 'data': Path(),
                 'headers': Path('Include', package), 'scripts': Path('Scripts')}
        if (not parts or scheme not in roots or not re.fullmatch('[A-Za-z0-9_][A-Za-z0-9_.]*', package)
                or ntpath.isreserved(package)):
            raise ValueError('invalid wheel scheme')
        base = roots[scheme]
    return base.joinpath(*parts)


def extract(archive, runtime, directories, installed):
    for entry in archive.infolist():
        relative = destination(entry)
        if relative is None:
            continue
        path = runtime / relative
        if path.parent not in directories:
            for parent in reversed(relative.parents):
                folder = runtime / parent
                if folder not in directories:
                    folder.mkdir()
                    directories.add(folder)
        with archive.open(entry) as src:
            # Some split distributions share identical files. Never overwrite one.
            if path in installed:
                with path.open('rb') as prev:
                    if hashlib.file_digest(prev, 'sha256').digest() != hashlib.file_digest(src, 'sha256').digest():
                        raise ValueError('conflicting wheel files')
                continue
            with path.open('xb') as dst:
                shutil.copyfileobj(src, dst)
            installed.add(path)


def install(stage, cache):
    runtime = long_path(stage / 'runtime')
    cache = long_path(cache)
    if runtime.is_symlink() or runtime.is_junction():
        raise ValueError('invalid staging directory')
    lib = runtime / 'Lib'
    site = lib / 'site-packages'
    lib.mkdir()
    site.mkdir()
    directories = {runtime, lib, site}
    installed = set()
    for name, size, digest in wheels(stage / 'scripts' / 'runtime.tsv'):
        with (cache / name).open('rb') as stream:
            if os.fstat(stream.fileno()).st_size != size or hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
                raise ValueError('wheel integrity check failed')
            stream.seek(0)
            with zipfile.ZipFile(stream) as archive:
                extract(archive, runtime, directories, installed)
    # Keep the interpreter isolated from registry paths, PYTHONPATH and user site.
    config = runtime / 'python314._pth.new'
    with config.open('x', encoding='ascii') as output:
        output.write('python314.zip\n.\nLib/site-packages\n../src\n../scripts\n')
    config.replace(runtime / 'python314._pth')
    with (runtime / 'pythonw.exe').open('rb') as src, (runtime / 'HoshiRadio.exe').open('xb') as dst:
        shutil.copyfileobj(src, dst)


if __name__ == '__main__':
    install(Path(__file__).resolve().parents[1], Path(sys.argv[1]).resolve())
