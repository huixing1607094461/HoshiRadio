"""Windows login vault and on-device study libraries. No network calls here."""
from contextlib import closing
from datetime import datetime
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import zipfile

import archive35
from auth365 import AccountError, EXPIRED, Expired, valid_token, valid_uid
from courses import previous_sources, read, write
from teaching_settings import protect

PROFILES = 'profiles365'
DOWNLOADS = '下载视频'
AVATAR = 'avatar365.png'
MEDIA = {'.mp4', '.mkv', '.mov', '.webm', '.avi', '.mp3', '.wav', '.m4a', '.ogg', '.aac', '.flac'}
CHECKPOINTS = ('asr353.json', 'ocr353.json', 'lines.json')


def _contained(home, path):
    if path.resolve() != home.resolve() / path.relative_to(home):
        raise ValueError('学习库中存在外部链接，操作已停止。')
    return path


def library(home, host, uid):
    """Only a canonical id returned by the configured Auth project is a library key."""
    if not host or not valid_uid(uid):
        raise Expired(EXPIRED)
    key = hashlib.sha256((host.lower() + '\0' + uid).encode()).hexdigest()[:32]
    return _contained(home, home / PROFILES / key)


class LoginStore:
    """One opt-in login per installation. Neither email nor access token is persisted."""
    def __init__(self, home):
        self.home = home
        self.path = home / PROFILES / 'account365.dpapi'
        self.method_path = home / PROFILES / 'login-method365.txt'

    def _write(self, path, data):
        _contained(self.home, path)
        path.parent.mkdir(exist_ok=True)
        stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        tmp = Path(stream.name)
        try:
            with stream:
                stream.write(data)
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)

    def last_method(self):
        """This preference contains only an enum, independent of saved credentials."""
        try:
            with _contained(self.home, self.method_path).open('rb') as stream:
                if stream.read(6) == b'phone':
                    return 'phone'
        except (OSError, ValueError):
            pass
        return 'email'

    def save_method(self, method):
        if method not in ('email', 'phone'):
            return False
        try:
            self._write(self.method_path, method.encode('ascii'))
            return True
        except (OSError, ValueError):
            return False

    def load(self, host):
        try:
            _contained(self.home, self.path)
            with self.path.open('rb') as stream:
                encrypted = stream.read(65537)
            if len(encrypted) > 65536:
                raise ValueError
            data = json.loads(protect(encrypted, decrypt=True))
            if (isinstance(data, dict) and data.get('host') == host
                    and valid_uid(data.get('uid')) and valid_token(data.get('refresh'))):
                return data['uid'], data['refresh']
        except FileNotFoundError:
            return None
        except (AttributeError, OSError, TypeError, ValueError, RecursionError):
            pass
        raise Expired('已保存的登录无法验证，请重新登录。')

    def save(self, host, session):
        if not valid_uid(session.uid) or not valid_token(session.refresh_token):
            raise AccountError('本次会话无法记住，请下次重新登录。')
        try:
            data = dict(host=host, uid=session.uid, refresh=session.refresh_token)
            encrypted = protect(json.dumps(data).encode())
            self._write(self.path, encrypted)
        except (OSError, AttributeError, ValueError):
            raise AccountError('无法加密保存登录，本次关闭后需重新验证。') from None

    def forget(self):
        try:
            _contained(self.home, self.path).unlink(missing_ok=True)
        except (OSError, ValueError):
            raise AccountError('无法清除已记住的登录，请检查目录权限后重试。') from None


def has_guest_data(home):
    if any((home / name).is_file() for name in (archive35.DB, archive35.ACTIVITY,
                                                archive35.AI_USAGE, archive35.VOCAB)):
        return True
    return (any((home / 'lessons').glob('*/audio.wav')) or
            any(p.suffix.lower() in MEDIA for p in (home / DOWNLOADS).glob('*')))


def _copy_media(home, stage, target):
    moved = {}
    for path in _contained(home, home / DOWNLOADS).rglob('*'):
        if path.suffix.lower() not in MEDIA or not path.is_file():
            continue
        _contained(home, path)
        relative = path.relative_to(home)
        dest = stage / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)
        if dest.stat().st_size != path.stat().st_size:
            raise ValueError('视频副本不完整。')
        moved[path] = target / relative
    return moved


def _relocate(home, stage, moved):
    old_sources = previous_sources(home)
    for folder in (stage / 'lessons').glob('*'):
        source, clean = old_sources.get(folder.name, ('', False))
        path = folder / 'course35.json'
        info = read(path, {})
        if not info.get('source') and source:
            info.update(source=source, clean=clean)
        original = Path(info.get('source', ''))
        if original in moved:
            info['source'] = str(moved[original])
            if (folder / 'turbo10.json').exists():
                info.setdefault('updated', (folder / 'turbo10.json').stat().st_mtime)
            write(path, info)
    if (stage / archive35.DB).is_file():
        with closing(sqlite3.connect(stage / archive35.DB)) as db, db:
            db.execute('PRAGMA trusted_schema=OFF')
            for source, in db.execute('SELECT DISTINCT source FROM cards WHERE source IS NOT NULL').fetchall():
                dest = moved.get(Path(source))
                if dest:
                    db.execute('UPDATE cards SET source=? WHERE source=?', (str(dest), source))


def _copy_checkpoints(home, stage):
    # Sidecars are temporary and deliberately excluded from portable ZIP backups.
    for folder in (stage / 'lessons').glob('*'):
        original = home / 'lessons' / folder.name
        if (folder / 'audio.wav').is_file():
            shutil.copystat(original / 'audio.wav', folder / 'audio.wav')
        if (folder / 'turbo10.json').is_file():
            shutil.copystat(original / 'turbo10.json', folder / 'turbo10.json')
        for name in CHECKPOINTS:
            source = _contained(home, original / name)
            if source.is_file():
                shutil.copy2(source, folder / name)


def import_guest(home, host, uid):
    """Install a verified copy only after the snapshot, media and references succeed."""
    target = library(home, host, uid)
    if target.exists():
        raise AccountError('此账号已有本机学习库，已停止导入以保护原有进度。')
    backups = _contained(home, home / '学习备份')
    backups.mkdir(exist_ok=True)
    snapshot = backups / datetime.now().strftime('访客导入前-%Y%m%d-%H%M%S-%f.zip')
    archive35.backup(home, snapshot, allow_empty=True)
    target.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / 'library'
        stage.mkdir()
        with zipfile.ZipFile(snapshot) as files:
            has_entries = len(files.namelist()) > 1
        if has_entries:
            empty_snapshot = archive35.restore(stage, snapshot)
            empty_snapshot.unlink()
            _copy_checkpoints(home, stage)
        moved = _copy_media(home, stage, target)
        _relocate(home, stage, moved)
        if library(home, host, uid).exists():
            raise AccountError('目标库已存在，未覆盖任何学习资料。')
        stage.rename(target)
    return snapshot
