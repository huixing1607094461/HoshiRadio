"""Local background preferences, bounded previews and single-directory rotation."""
from bisect import bisect_right
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
import json
import os
from pathlib import Path, PureWindowsPath
import random
import stat

from PySide6.QtCore import QBuffer, QIODevice, QSaveFile, QSize, Qt
from PySide6.QtGui import QImage, QImageReader
from themes454 import THEMES


FILE = 'appearance450.json'
MINUTES = (0, 1, 5, 10, 15, 30, 60)
_FORMATS = {'.jpg': b'jpeg', '.jpeg': b'jpeg', '.png': b'png', '.webp': b'webp', '.bmp': b'bmp'}
_LIMIT = 32 * 1024 * 1024
_CONFIG_LIMIT = 64 * 1024
_EDGE = 2560
_INVALID = '请选择本机普通图片文件夹。'
_CHANGED = '背景图片已变化，请重新预览。'


@dataclass(frozen=True)
class Settings:
    folder: str = ''
    name: str = ''
    shuffle: bool = False
    startup: bool = False
    minutes: int = 0
    brightness: int = 0
    mask: int = 0
    blur: int = 0
    font: str = 'auto'
    size: int = 0
    # Preserve these fields for older releases. The current player always uses its full layout.
    compact: bool = False
    simple: bool = False
    theme: str = 'system'


@dataclass(frozen=True)
class Slide:
    settings: Settings
    image: QImage
    names: tuple[str, ...]
    _stamp: tuple = field(repr=False)


if os.name == 'nt':
    import ctypes
    _win = ctypes.WinDLL('kernel32', use_last_error=True)
    _win.CreateFileW.restype = ctypes.c_void_p
    # BACKUP_SEMANTICS opens directories. OPEN_REPARSE_POINT and OPEN_NO_RECALL
    # prevent following a link or asking an offline provider for the file.
    _OPEN_LOCAL = 0x02000000 | 0x00200000 | 0x00100000


def _reserved(name):
    if hasattr(os.path, 'isreserved'):
        return os.path.isreserved(name)
    return (name.endswith((' ', '.')) or PureWindowsPath(name).is_reserved()
            or any(c in '<>:"|?*' or ord(c) < 32 for c in name))


def _local(path):
    if (not path.is_absolute() or not path.name or str(path).startswith(('\\\\', '//'))
            or '..' in path.parts or ':' in str(path)[len(path.drive):]):
        raise ValueError(_INVALID)
    if os.name == 'nt':
        target = ctypes.create_unicode_buffer(32768)
        if (not _win.QueryDosDeviceW(path.drive, target, len(target))
                or not target.value.startswith('\\Device\\') or target.value.count('\\') != 2
                or _win.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6)
                or any(_reserved(part) for part in path.parts[1:])):
            raise ValueError(_INVALID)


def _supported(name):
    return (not any(c in name for c in '\\/:\0') and Path(name).suffix.lower() in _FORMATS
            and (os.name != 'nt' or not _reserved(name)))


def _check(settings, *, preview=False):
    if (not isinstance(settings, Settings) or not isinstance(settings.folder, str)
            or not isinstance(settings.name, str) or type(settings.shuffle) is not bool
            or type(settings.startup) is not bool or type(settings.minutes) is not int
            or settings.minutes not in MINUTES or type(settings.brightness) is not int
            or not -50 <= settings.brightness <= 50 or type(settings.mask) is not int
            or not 0 <= settings.mask <= 80 or type(settings.blur) is not int
            or not 0 <= settings.blur <= 20
            or settings.font not in ('auto', 'gothic', 'serif')
            or type(settings.size) is not int or settings.size not in (0, 2, 4)
            or type(settings.compact) is not bool or type(settings.simple) is not bool
            or type(settings.theme) is not str or settings.theme not in THEMES):
        raise ValueError(_INVALID)
    if not settings.folder:
        if preview or settings.name or settings.shuffle or settings.startup or settings.minutes:
            raise ValueError(_INVALID)
        return
    _local(Path(settings.folder))
    if (settings.name or not preview) and not _supported(settings.name):
        raise ValueError(_INVALID)


def _info(path):
    if os.name == 'nt':
        attributes = _win.GetFileAttributesW(str(path))
        if attributes == -1:
            raise ctypes.WinError(ctypes.get_last_error())
        if attributes & (stat.FILE_ATTRIBUTE_REPARSE_POINT | stat.FILE_ATTRIBUTE_OFFLINE
                         | 0x00040000 | 0x00400000):  # Recall on open or on data access
            raise ValueError(_INVALID)
    return path.lstat()


def _pin(path, stack):
    if os.name == 'nt':
        # FILE_READ_DATA with read/write sharing denies rename until we finish.
        # Merely opening an attributes-only handle would not hold the name.
        handle = _win.CreateFileW(str(path), 1, 3, None, 3, _OPEN_LOCAL, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        stack.callback(_win.CloseHandle, ctypes.c_void_p(handle))
    return _info(path)


@contextmanager
def _directory(path):
    _local(path)
    with ExitStack() as stack:
        for part in (*reversed(path.parents), path):
            if not part.name:
                continue
            try:
                info = _pin(part, stack)
            except PermissionError:
                if part == path:
                    raise
                # Some traversable profile ancestors allow only metadata checks.
                info = _info(part)
            if not stat.S_ISDIR(info.st_mode):
                raise ValueError(_INVALID)
        yield info.st_dev, info.st_ino


def _stamp(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError(_INVALID)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _read(path, limit):
    with ExitStack() as stack:
        info = _pin(path, stack)
        stamp = _stamp(info)
        if not 0 < info.st_size <= limit:
            raise ValueError(_INVALID)
        with path.open('rb') as f:
            if stamp != _stamp(os.fstat(f.fileno())):
                raise ValueError(_CHANGED)
            data = f.read(info.st_size + 1)
        if len(data) != info.st_size or stamp != _stamp(_info(path)):
            raise ValueError(_CHANGED)
        return data, stamp


def load(home):
    try:
        home = Path(home)
        with _directory(home):
            raw, _ = _read(home / FILE, _CONFIG_LIMIT)
        obj = json.loads(raw.decode('utf-8'))
        if not isinstance(obj, dict):
            return Settings()
        version = obj.pop('v', None)
        original = {'folder', 'name'}
        rotation = original | {'shuffle', 'startup', 'minutes'}
        effects = rotation | {'brightness', 'mask', 'blur'}
        layout = effects | {'font', 'size', 'compact', 'simple'}
        if (type(version) is not int or version != 1
                or set(obj) not in (original, rotation, effects, layout, layout | {'theme'})):
            return Settings()
        # 4.5.4 persisted the individual reading, layout and background choices.
        if obj.get('theme') in ('rainbow', 'sakura', 'sky', 'lotus', 'star', 'midnight'):
            obj['theme'] = 'system'
        settings = Settings(**obj)
        _check(settings)
        return settings
    except (OSError, ValueError, TypeError, RecursionError):
        return Settings()


def save(home, settings):
    _check(settings)
    raw = json.dumps(dict(v=1, **asdict(settings)), ensure_ascii=False).encode()
    if len(raw) > _CONFIG_LIMIT:
        raise ValueError(_INVALID)
    home = Path(home)
    path = home / FILE
    with _directory(home):
        with ExitStack() as stack:
            try:
                _stamp(_pin(path, stack))
            except FileNotFoundError:
                pass
            file = QSaveFile(str(path))
            file.setDirectWriteFallback(False)
            if not file.open(QIODevice.WriteOnly) or file.write(raw) != len(raw):
                raise OSError('未能写入背景设置。')
        if not file.commit():
            raise OSError('未能保存背景设置。')


def _decode(data, fmt):
    # Give Qt only the verified bytes and the one permitted decoder for this suffix.
    buffer = QBuffer()
    buffer.setData(data)
    buffer.open(QIODevice.ReadOnly)
    reader = QImageReader(buffer, fmt)
    reader.setAutoDetectImageFormat(False)
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isEmpty() or size.width() * size.height() > 32_000_000:
        raise ValueError('图片尺寸无效或超过 3200 万像素。')
    if max(size.width(), size.height()) > _EDGE:
        reader.setScaledSize(size.scaled(_EDGE, _EDGE, Qt.KeepAspectRatio).expandedTo(QSize(1, 1)))
    image = reader.read()
    if image.isNull() or max(image.width(), image.height()) > _EDGE:
        raise ValueError('无法解码背景图片。')
    return image


def valid(slide):
    if not isinstance(slide, Slide):
        return False
    try:
        _check(slide.settings)
        folder = Path(slide.settings.folder)
        with _directory(folder) as directory:
            return slide._stamp == (directory, _stamp(_info(folder / slide.settings.name)))
    except (OSError, ValueError, TypeError):
        return False


def load_slide(settings, cancel=None):
    return _load(settings, cancel, advance=False)


def next_slide(settings, cancel=None):
    return _load(settings, cancel, advance=True)


def _order(name):
    return name.casefold(), name


def _rotation(names, settings):
    if settings.shuffle:
        others = [name for name in names if name != settings.name]
        random.shuffle(others)
        if settings.name in names:
            others.append(settings.name)
        return others
    # Start at the successor even when the current file has been removed.
    start = bisect_right(names, _order(settings.name), key=_order)
    return names[start:] + names[:start]


def _load(settings, cancel, *, advance):
    if cancel and cancel.is_set():
        return None
    _check(settings, preview=True)
    folder = Path(settings.folder)
    names = []
    with _directory(folder) as directory, os.scandir(folder) as entries:
        for entry in entries:
            if cancel and cancel.is_set():
                return None
            if not _supported(entry.name):
                continue
            try:
                _stamp(_info(folder / entry.name))
            except (OSError, ValueError):
                continue
            names.append(entry.name)
    names = tuple(sorted(names, key=_order))
    explicit = not advance and bool(settings.name)
    if explicit and settings.name not in names:
        raise ValueError(_CHANGED)
    candidates = _rotation(names, settings) if advance else names
    for name in (settings.name,) if explicit else candidates:
        if cancel and cancel.is_set():
            return None
        try:
            with _directory(folder) as current:
                if current != directory:
                    raise ValueError(_CHANGED)
                data, stamp = _read(folder / name, _LIMIT)
            image = _decode(data, _FORMATS[Path(name).suffix.lower()])
            selected = replace(settings, folder=str(folder), name=name)
            slide = Slide(selected, image, names, (directory, stamp))
            if cancel and cancel.is_set():
                return None
            if valid(slide):
                return slide
        except (OSError, ValueError):
            if explicit:
                raise
    raise ValueError('文件夹中没有可用的 JPG、PNG、WebP 或 BMP 图片。')
